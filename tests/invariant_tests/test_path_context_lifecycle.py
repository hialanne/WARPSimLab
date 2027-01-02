"""Path state is isolated while preserving financial initialization dependencies."""

from copy import deepcopy
from dataclasses import fields, replace
import weakref

import numpy as np
import pytest

from src.warpsimlab.sim import run_sim_core
from src.warpsimlab.sim.engines import diagnosticEngine, expenseEngine, incomeEngine, medicareEngine
from src.warpsimlab.sim.engines import monteCarloEngine, rothEngine, taxEngine, withdrawalEngine
from src.warpsimlab.sim.simulation import run_pipeline
from src.warpsimlab.sim.simulationObject import PathContext, RunContext, SimData, SimulationConfig
from tests.architectural_helpers import assert_tree_equal, household_schedule_row, make_execution_case, prepare_run_context


def config_case(**overrides):
    case = make_execution_case(**overrides)
    legacy = case["sim_config"]
    case["sim_config"] = SimulationConfig(**{field.name: getattr(legacy, field.name) for field in fields(SimulationConfig)})
    return case


@pytest.mark.parametrize("historical", [False, True])
def test_path_identity_initialization_order_and_nested_cache_isolation(monkeypatch, historical):
    options = dict(results_mode="risk_analysis", years_to_simulate=3)
    loads = []
    if historical:
        years = np.arange(2000, 2006)
        returns = dict(years=years, eq=np.full(6, 0.04), bd=np.full(6, 0.02),
            cs=np.full(6, 0.01), re=np.full(6, 0.03))
        inflation = dict(years=years.copy(), inflation=np.array([0.01, 0.03, -0.01, 0.07, 0.02, 0.04]))

        def load_returns(filename):
            loads.append("returns")
            return returns

        def load_inflation(filename):
            loads.append("inflation")
            return inflation

        monkeypatch.setattr(monteCarloEngine, "load_historical_asset_returns_json", load_returns)
        monkeypatch.setattr(monteCarloEngine, "load_historical_inflation_json", load_inflation)
        options.update(risk_analysis_mode="historical_windows", historical_window_start_year=2001,
            historical_window_stop_year=2003, historical_window_stride=2)
    case = config_case(**options)
    config = case["sim_config"]
    before = deepcopy(vars(config))
    wrappers, calls, prepared = [], [], []
    original_wrapper = run_sim_core.SimData

    def wrap(actual_config, run, path):
        data = original_wrapper(actual_config, run, path)
        wrappers.append(data)
        return data

    def observe(module, name, label):
        original = getattr(module, name)

        def initialize(*args, **kwargs):
            path = kwargs["path_context"]
            calls.append((label, path))
            assert_tree_equal(vars(config), before)
            if historical:
                assert path.active_historical_sim_index == len(wrappers) - 1
            else:
                assert path.active_historical_sim_index is None
            if label == "tax":
                assert path.inflation_factors is None
                assert path.tax_year_cache == []
            if label == "medicare":
                assert path.expense_inflation_factors is not None
                assert path.medicare_inflation_factors is None
            if label == "roth":
                assert path.roth_scheduled_flows == []
                assert path.roth_inflation_factor_cache == {}
            result = original(*args, **kwargs)
            if label == "roth":
                # Snapshot each prepared schedule, its nested rows and their identities before any year runs.
                schedule = (path.roth_scheduled_flows, path.roth_active_years, path.roth_inflation_factor_cache)
                rows = []
                for row in path.roth_scheduled_flows:
                    rows.append((id(row), [id(row[flow_type]) for flow_type in sorted(rothEngine.ROTH_FLOW_TYPES)]))
                prepared.append((schedule, deepcopy(schedule), rows))
            return result

        monkeypatch.setattr(module, name, initialize)

    monkeypatch.setattr(run_sim_core, "SimData", wrap)
    observe(taxEngine, "initialize_tax_engine_for_simulation", "tax")
    observe(incomeEngine, "initialize_income_engine_for_simulation", "income")
    observe(expenseEngine, "initialize_expense_engine_for_simulation", "expense")
    observe(medicareEngine, "initialize_medicare_engine_for_simulation", "medicare")
    observe(rothEngine, "initialize_roth_engine_for_simulation", "roth")
    result, run = run_pipeline(**case, return_run_context=True)
    count = case["sim_config"].num_sims
    if historical:
        count = 2
        assert loads == ["returns", "inflation"]
        np.testing.assert_array_equal(run.hist_window_start_indices, [1, 3])
        np.testing.assert_array_equal(result["core"]["historical_window_start_year"], [2001, 2003])
    assert len(wrappers) == count
    assert len({id(data) for data in wrappers}) == count
    assert len({id(data.path) for data in wrappers}) == count
    # Risk analysis runs on one shared copy of the caller's config with real estate excluded (4.7.0).
    for data in wrappers:
        assert data.config is wrappers[0].config
    assert wrappers[0].config == replace(config, include_realestate=False)
    assert all(data.run is run for data in wrappers)
    expected_calls = ["tax", "income", "expense", "medicare", "roth"] * count
    if not historical:
        # Constant-inflation paths share the Roth schedule prepared once, for the first path.
        expected_calls = ["tax", "income", "expense", "medicare", "roth"] + ["tax", "income", "expense", "medicare"] * (count - 1)
    assert [name for name, _ in calls] == expected_calls
    assert len(prepared) == len([name for name, _ in calls if name == "roth"])
    # No path changed a prepared schedule or replaced any of its nested rows during the simulation.
    for schedule, snapshot, rows in prepared:
        assert_tree_equal(schedule, snapshot, "roth_schedule")
        current_rows = []
        for row in schedule[0]:
            current_rows.append((id(row), [id(row[flow_type]) for flow_type in sorted(rothEngine.ROTH_FLOW_TYPES)]))
        assert current_rows == rows
    for data in wrappers:
        path = data.path
        assert path.medicare_inflation_factors == path.expense_inflation_factors
        assert path.medicare_inflation_factors is not path.expense_inflation_factors
        assert len({id(row) for row in path.tax_year_cache}) == config.years_to_simulate + 1
        assert len({id(row) for row in path.roth_scheduled_flows}) == config.years_to_simulate + 1
        for flow_type in rothEngine.ROTH_FLOW_TYPES:
            assert len({id(row[flow_type]) for row in path.roth_scheduled_flows}) == config.years_to_simulate + 1
    first, second = wrappers[0].path, wrappers[1].path
    assert first.income_inflation_factors is not second.income_inflation_factors
    if historical:
        assert run.constant_tax_year_cache is None
        assert first.tax_year_cache is not second.tax_year_cache
        assert first.inflation_factors is not second.inflation_factors
        first.tax_year_cache[1]["test-only"] = {"marker": True}
        assert "test-only" not in second.tax_year_cache[1]
    else:
        # 4.7.0: constant-inflation tax preparation is path-independent and shared run-wide.
        assert first.tax_year_cache is second.tax_year_cache is run.constant_tax_year_cache
        assert first.inflation_factors is second.inflation_factors is run.constant_tax_inflation_factors
    if historical:
        # Each window prepares its own inflation-dependent schedule; a change to one cannot reach another.
        assert first.roth_scheduled_flows is not second.roth_scheduled_flows
        assert first.roth_active_years is not second.roth_active_years
        assert first.roth_inflation_factor_cache is not second.roth_inflation_factor_cache
        second_schedule = deepcopy(second.roth_scheduled_flows)
        first.roth_scheduled_flows[1][rothEngine.ROTH_CONVERSION]["husband"] += 1
        assert second.roth_scheduled_flows == second_schedule
    else:
        # 4.7.x: the constant-inflation Roth schedule is path-independent and shared run-wide.
        for data in wrappers:
            assert data.path.roth_scheduled_flows is first.roth_scheduled_flows
            assert data.path.roth_active_years is first.roth_active_years
            assert data.path.roth_inflation_factor_cache is first.roth_inflation_factor_cache
    if historical:
        assert first.income_inflation_factors != second.income_inflation_factors
    assert_tree_equal(vars(config), before)


def test_tax_year_cache_keeps_both_filing_statuses_and_reuses_entries():
    config = config_case()["sim_config"]
    run, first, second = prepare_run_context(config), PathContext(), PathContext()
    taxEngine.prepare_tax_run_context(config, run)
    for path in (first, second):
        taxEngine.initialize_tax_engine_for_simulation(config, run_context=run, path_context=path)
    joint_row = household_schedule_row(51, 51, single=False)
    single_row = household_schedule_row(51, 51, single=True, wife_alive=False)
    joint = taxEngine.prepare_tax_year_cache(1, config, joint_row, run_context=run, path_context=first)
    single = taxEngine.prepare_tax_year_cache(1, config, single_row, run_context=run, path_context=first)
    assert first.tax_year_cache[1] == {"Other": joint, "Single": single}
    assert joint is not single
    assert joint["ordinary_standard_deduction"] != single["ordinary_standard_deduction"]
    assert taxEngine.prepare_tax_year_cache(1, config, joint_row, run_context=run, path_context=first) is joint
    assert taxEngine.prepare_tax_year_cache(1, config, single_row, run_context=run, path_context=first) is single
    # 4.7.0: constant-inflation paths share the run-wide cache, so the second path reuses both entries.
    assert second.tax_year_cache is first.tax_year_cache is run.constant_tax_year_cache
    assert taxEngine.prepare_tax_year_cache(1, config, joint_row, run_context=run, path_context=second) is joint
    assert taxEngine.prepare_tax_year_cache(1, config, single_row, run_context=run, path_context=second) is single


def test_retirement_base_is_captured_on_first_withdrawal_for_each_path(monkeypatch):
    observations = []
    original = withdrawalEngine.calculate_retirement_withdrawal

    def withdraw(*args, **kwargs):
        path = kwargs["path_context"]
        before = path.ret_withdraw_base_dollars
        result = original(*args, **kwargs)
        observations.append((path, args[4], before, path.ret_withdraw_base_dollars))
        return result

    monkeypatch.setattr(withdrawalEngine, "calculate_retirement_withdrawal", withdraw)
    case = config_case(results_mode="risk_analysis")
    core = run_pipeline(**case)["core"]
    first_calls = [row for row in observations if row[2] is None]
    config = case["sim_config"]
    assert len(first_calls) == config.num_sims
    assert all(year == 2 for _, year, _, _ in first_calls)
    # CF-02: the year 2 portfolio already reflects one year of the constant 2.5% inflation, which the base removes so
    # that the first withdrawal keeps only one year of inflation.
    assert config.retirement_withdraw_mode == "Percentage + Inflation"
    assert config.market_period_selection["statistics"]["inflation"]["geometric_mean"] == 2.5
    assert config.inflation_delta == 0.0
    # The base is a share of the financial portfolio at the start of year 2: the reported year 1 closing balance, before
    # any year 2 growth. Real estate is excluded.
    opening = core["total_assets"][:, 1] - core["real_estate"][:, 1]
    for (path, _, _, captured), portfolio in zip(first_calls, opening):
        assert captured == pytest.approx(portfolio * config.retirement_withdraw_pct / 100.0 / 1.025, rel=1e-12, abs=0)
        assert path.ret_withdraw_base_dollars == captured
    assert all(before == after for _, _, before, after in observations if before is not None)


def test_completed_core_does_not_retain_path_or_wrapper_objects(monkeypatch):
    paths, wrappers = [], []

    def new_path():
        path = PathContext()
        paths.append(weakref.ref(path))
        return path

    def new_data(config, run, path):
        data = SimData(config, run, path)
        wrappers.append(weakref.ref(data))
        return data

    monkeypatch.setattr(run_sim_core, "PathContext", new_path)
    monkeypatch.setattr(run_sim_core, "SimData", new_data)
    case = config_case(results_mode="risk_analysis")
    run_pipeline(**case)
    run_pipeline(**case)
    assert len(paths) == len(wrappers) == 2 * case["sim_config"].num_sims
    assert all(reference() is None for reference in paths + wrappers)


@pytest.mark.parametrize("historical", [False, True])
def test_failed_path_preparation_cannot_contaminate_a_later_execution(monkeypatch, historical):
    options = dict(results_mode="risk_analysis")
    # Constant inflation prepares the shared Roth schedule once, so the first preparation fails; Historical Windows
    # prepare every window, so the second window fails after the first has been simulated.
    failing_call = 1
    if historical:
        years = np.arange(2000, 2012)
        returns = dict(years=years, eq=np.full(12, 0.04), bd=np.full(12, 0.02), cs=np.full(12, 0.01), re=np.full(12, 0.03))
        inflation = dict(years=years.copy(), inflation=np.array([0.01, 0.03, -0.01, 0.07, 0.02, 0.04, 0.0, 0.05, 0.01,
                                                                 0.02, 0.03, 0.06]))
        monkeypatch.setattr(monteCarloEngine, "load_historical_asset_returns_json", lambda filename: returns)
        monkeypatch.setattr(monteCarloEngine, "load_historical_inflation_json", lambda filename: inflation)
        options.update(risk_analysis_mode="historical_windows", historical_window_start_year=2001,
                       historical_window_stop_year=2003, historical_window_stride=1)
        failing_call = 2
    case = config_case(**options)
    expected = run_pipeline(**case)["core"]
    before = deepcopy(vars(case["sim_config"]))
    paths = []
    original = rothEngine.initialize_roth_engine_for_simulation

    def initialize(config, husband, wife, run_context=None, path_context=None):
        paths.append(path_context)
        result = original(config, husband, wife, run_context=run_context, path_context=path_context)
        if len(paths) == failing_call:
            path_context.roth_scheduled_flows[1][rothEngine.ROTH_CONVERSION]["total"] = 999999
            raise RuntimeError("failed path preparation")
        return result

    monkeypatch.setattr(rothEngine, "initialize_roth_engine_for_simulation", initialize)
    with pytest.raises(RuntimeError, match="failed path preparation"):
        run_pipeline(**case)
    contaminated = paths[-1]
    recovered = run_pipeline(**case)["core"]
    assert_tree_equal(recovered, expected)
    assert_tree_equal(vars(case["sim_config"]), before)
    later = paths[failing_call:]
    assert later
    for path in later:
        # The recovered execution prepares fresh schedules and never reuses the contaminated one.
        assert path is not contaminated
        assert path.roth_scheduled_flows is not contaminated.roth_scheduled_flows


def test_path_diagnostics_keep_selection_and_exclude_financial_caches(diagnostic_home):
    path = PathContext(active_historical_sim_index=2, ret_withdraw_base_dollars=123.0,
        tax_year_cache=[{"secret": 1}], roth_scheduled_flows=[{"secret": 2}])
    filename = diagnosticEngine._write_diagnostic_report("test", None, {}, [], path_context=path)
    assert filename is not None
    report = filename.read_text(encoding="utf-8")
    assert "Path Context" in report
    assert "active_historical_sim_index: 2" in report
    assert "ret_withdraw_base_dollars: 123.0" in report
    assert "tax_year_cache:" not in report
    assert "roth_scheduled_flows:" not in report
