"""Sprint 1 configuration ownership and construction contracts."""

from dataclasses import MISSING, fields, replace
import inspect

import numpy as np
import pytest

from src.warpsimlab.sim.simulationObject import PathContext, RunContext, SimData, SimulationConfig
from src.warpsimlab.sim.validation import SimulationValidationError, validate_simulation_inputs
from tests.architectural_helpers import assert_tree_equal
from tests.feature_tests.workflow_helpers import inputs_from_gui, make_gui


def test_schema_and_required_inputs_match_approved_design(scenario_builders):
    initial = scenario_builders.make_config()
    required = {name for name, p in inspect.signature(SimulationConfig).parameters.items() if p.default is p.empty}
    declared = {f.name for f in fields(SimulationConfig) if f.default is MISSING and f.default_factory is MISSING}
    assert required == {
        "start_year", "years_to_simulate", "num_sims", "fund_expense", "use_fund_expenses",
        "inflation_mode", "results_mode", "include_rmd", "calculate_income_taxes", "calculate_payroll_taxes",
        "tax_filing_status", "calculate_state_taxes", "state_of_residence", "second_person_enabled",
        "market_period_selection"}
    assert declared == required
    # 4.7.0: 77 former fields, less 13 legacy market inputs, plus market_period_selection.
    removed = {"inflation_rate", "eq_mean", "bd_mean", "cs_mean", "re_mean", "eq_std", "bd_std", "cs_std", "re_std",
               "return_correlation_matrix", "return_asset_order", "post_tax_bond_interest_yield", "post_tax_cash_interest_yield"}
    # CSV export became a reporting feature, so the simulation no longer carries its settings.
    removed |= {"output_csv", "csv_output_dir"}
    assert len(fields(SimulationConfig)) == 77 - len(removed) + 1
    for config_field in fields(SimulationConfig):
        assert config_field.name not in removed
    run_fields = set()
    for run_field in fields(RunContext):
        run_fields.add(run_field.name)
    assert {"deterministic_eq_return", "deterministic_bd_return", "deterministic_cs_return", "deterministic_re_return",
            "constant_inflation_rate"} <= run_fields
    assert not {"post_tax_bond_interest_yield_normalized", "post_tax_cash_interest_yield_normalized", "hist_re"} & run_fields
    # 4.7.0: per-person modeled RMD starting ages, determined once per run by the core.
    assert {"husband_rmd_start_age", "wife_rmd_start_age"} <= run_fields
    assert RunContext().husband_rmd_start_age is None
    assert RunContext().wife_rmd_start_age is None
    # 4.7.0 performance work: shared constant-inflation tax preparation and scheduled Roth activity.
    assert {"constant_tax_inflation_factors", "constant_tax_year_cache", "roth_flows_active", "zero_funded_roth_contributions"} <= run_fields
    # 4.7.0 performance work: run-wide year caches shared only by constant-inflation paths; each run starts without them.
    shared_year_caches = {"constant_expense_year_cache", "constant_contribution_year_cache", "constant_medicare_cost_year_cache",
                          "constant_irmaa_threshold_cache", "constant_income_year_cache"}
    assert shared_year_caches <= run_fields
    for name in shared_year_caches:
        assert getattr(RunContext(), name) is None
    # State tax A1: owner income detail is opt-in per run and disabled by default.
    assert "state_income_required" in run_fields
    assert RunContext().state_income_required is False
    # C1: one state_tax_selection replaces the three schema 1 fields.
    assert "state_tax_selection" in run_fields
    assert RunContext().state_tax_selection is None
    assert not {"state_tax_enabled", "state_tax_type", "state_tax_rate"} & run_fields
    assert len(run_fields) == 34
    path_fields = {f.name for f in fields(PathContext)}
    assert "roth_active_years" in path_fields
    # Per-path year caches, replaced by the shared run-wide caches on constant-inflation paths.
    path_year_caches = {"expense_year_cache", "contribution_year_cache", "medicare_cost_year_cache", "irmaa_threshold_cache",
                        "income_year_cache"}
    assert path_year_caches <= path_fields
    first, second = PathContext(), PathContext()
    for name in path_year_caches:
        assert not getattr(first, name) and getattr(first, name) is not getattr(second, name)
    assert len(path_fields) == 17
    assert [f.name for f in fields(SimData)] == ["config", "run", "path"]
    inputs = {name: getattr(initial, name) for name in required}
    config = SimulationConfig(**inputs)
    assert set(vars(config)) == {field.name for field in fields(SimulationConfig)}
    assert config.sim_initial_allocation_mode == "original-allocation"
    assert config.rebalance_every_year is False
    assert config.include_realestate is False
    assert config.post_tax_equity_dividend_yield == 0.015
    assert config.historical_window_stride == 1
    assert config.risk_analysis_mode == "monte_carlo"
    assert config.historical_asset_returns_file == "us_asset_returns.json"
    assert config.historical_inflation_file == "us_inflation.json"
    assert all(p.kind is p.KEYWORD_ONLY for p in inspect.signature(SimulationConfig).parameters.values())
    assert not {"root", "husband_portfolio", "wife_portfolio"} & vars(config).keys()
    assert not any(name.startswith("_") for name in vars(config))
    with pytest.raises(TypeError):
        SimulationConfig()
    with pytest.raises(TypeError):
        SimulationConfig(*inputs.values())


@pytest.mark.parametrize("mode", ["none", "dont-rebalance", "maintain-current-allocation", "original-allocation"])
def test_legacy_allocation_modes_normalize_without_enabling_rebalancing(scenario_builders, mode):
    config = replace(scenario_builders.make_config(), sim_initial_allocation_mode=mode, rebalance_every_year=False)
    assert config.sim_initial_allocation_mode == "original-allocation"
    assert config.rebalance_every_year is False


@pytest.mark.parametrize("show,calculate,expected", [(False, None, False), (True, None, True), (False, True, True), (True, False, False)])
def test_shortfall_controls_are_independent(scenario_builders, show, calculate, expected):
    initial = scenario_builders.make_config()
    required = {name: getattr(initial, name) for name, p in inspect.signature(SimulationConfig).parameters.items() if p.default is p.empty}
    config = SimulationConfig(**required, show_simulated_shortfall_rate=show, calculate_simulated_shortfall_rate=calculate)
    assert config.show_simulated_shortfall_rate is show
    assert config.calculate_simulated_shortfall_rate is expected
    snapshot = replace(config, show_simulated_shortfall_rate=not show)
    assert snapshot.calculate_simulated_shortfall_rate is expected


@pytest.mark.parametrize("name", ["historical_magi", "special_income_streams", "roth_flows", "qcd_settings", "report_options",
    "user_annotation_strings", "scenario_explorer_annotations"])
def test_nested_inputs_and_replacements_are_independent(tmp_path, name):
    config = make_gui(tmp_path).build_simulation_from_gui("portfolio_sim")
    payload = [{"nested": [1]}]
    if name in {"historical_magi", "qcd_settings", "report_options"}:
        payload = {"nested": [1]}
    first = replace(config, **{name: payload})
    second = replace(first)
    assert_tree_equal(getattr(first, name), payload)
    assert_tree_equal(getattr(second, name), payload)
    nested = payload
    if isinstance(payload, list):
        nested = payload[0]
    nested["nested"].append(2)
    first_nested = getattr(first, name)
    second_nested = getattr(second, name)
    if isinstance(first_nested, list):
        first_nested = first_nested[0]
        second_nested = second_nested[0]
    assert first_nested["nested"] == [1]
    first_nested["nested"].append(3)
    assert second_nested["nested"] == [1]


def test_market_selection_copy_and_resolved_yield_survive_replacement(tmp_path):
    config = make_gui(tmp_path).build_simulation_from_gui("portfolio_sim")
    selection = config.market_period_selection
    first = replace(config, market_period_selection=selection, post_tax_equity_dividend_yield=None)
    second = replace(first)
    assert first.post_tax_equity_dividend_yield == 0.015
    assert second.post_tax_equity_dividend_yield == 0.015
    assert_tree_equal(second.market_period_selection, selection)
    selection["correlation"]["matrix"][0][0] = 9
    selection["statistics"]["equities"]["geometric_mean"] = 50.0
    assert first.market_period_selection["correlation"]["matrix"][0][0] == 1
    assert first.market_period_selection["statistics"]["equities"]["geometric_mean"] == 7.0
    first.market_period_selection["correlation"]["matrix"][0][0] = 8
    assert second.market_period_selection["correlation"]["matrix"][0][0] == 1


def test_path_cache_defaults_are_independent_and_wrapper_keeps_references(tmp_path):
    config = make_gui(tmp_path).build_simulation_from_gui("portfolio_sim")
    first, second = PathContext(), PathContext()
    first.tax_year_cache.append({"Single": {"value": 1}})
    first.roth_scheduled_flows.append({"conversion": 2})
    first.roth_inflation_factor_cache["factor"] = [1.0]
    assert second.tax_year_cache == []
    assert second.roth_scheduled_flows == []
    assert second.roth_inflation_factor_cache == {}
    run = RunContext()
    data = SimData(config, run, first)
    assert data.config is config
    assert data.run is run
    assert data.path is first
    assert run.hist_num_windows == 0
    # Roth processing defaults to active; only run_sim_core may disable it after inspecting the configured flows.
    assert run.roth_flows_active is True
    assert run.state_income_required is False
    non_none = ("hist_num_windows", "roth_flows_active", "state_income_required")
    assert all(getattr(run, f.name) is None for f in fields(run) if f.name not in non_none)


def test_config_defaults_are_independent(scenario_builders):
    initial = scenario_builders.make_config()
    required = {name: getattr(initial, name) for name, p in inspect.signature(SimulationConfig).parameters.items() if p.default is p.empty}
    first, second = SimulationConfig(**required), SimulationConfig(**required)
    first.historical_magi["one_year_prior"] = 12
    first.special_income_streams.append({"amount": 1})
    first.roth_flows.append({"amount": 2})
    first.report_options["output"] = {}
    first.user_annotation_strings.append("user")
    first.scenario_explorer_annotations.append("scenario")
    first.market_period_selection["correlation"]["matrix"][0][0] = 8
    first.market_period_selection["statistics"]["inflation"]["geometric_mean"] = 50.0
    assert second.historical_magi == {"two_years_prior": None, "one_year_prior": None}
    assert second.special_income_streams == []
    assert second.roth_flows == []
    assert second.report_options == {}
    assert second.user_annotation_strings == []
    assert second.scenario_explorer_annotations == []
    assert second.market_period_selection["correlation"]["matrix"][0][0] == 1
    assert second.market_period_selection["statistics"]["inflation"]["geometric_mean"] == 0.0


def test_gui_assembly_does_not_require_presentation_or_portfolios(tmp_path):
    gui = make_gui(tmp_path)
    del gui.root
    del gui.husband_portfolio
    del gui.wife_portfolio
    config = gui.build_simulation_from_gui("portfolio_sim")
    assert isinstance(config, SimulationConfig)


@pytest.mark.parametrize("rebalance", [False, True])
def test_gui_rebalance_setting_reaches_config_independently_of_stale_controls(tmp_path, rebalance):
    gui = make_gui(tmp_path)
    gui.simulation_settings["rebalance_every_year"] = rebalance
    gui.simulation_controls["rebalance_every_year"] = not rebalance
    config = gui.build_simulation_from_gui("portfolio_sim")
    assert config.rebalance_every_year is rebalance


def test_gui_config_snapshots_match_and_detach_inputs(tmp_path):
    gui = make_gui(tmp_path)
    initial = gui.build_simulation_from_gui("portfolio_sim")
    config = gui.build_simulation_from_gui("portfolio_sim")
    assert isinstance(initial, SimulationConfig)
    assert isinstance(config, SimulationConfig)
    for field in fields(SimulationConfig):
        assert_tree_equal(getattr(config, field.name), getattr(initial, field.name))
    assert not {"root", "husband_portfolio", "wife_portfolio"} & vars(config).keys()
    gui.special_income_streams[0]["amount"] += 123
    assert config.special_income_streams[0]["amount"] != gui.special_income_streams[0]["amount"]


@pytest.mark.parametrize("override", [{}, {"num_sims": 0}, {"inflation_delta": -2.0}, {"calculate_income_taxes": "yes"},
    {"historical_window_stride": 0}, {"historical_magi": {"wrong": 1}}, {"special_income_streams": [{}]},
    {"roth_flows": [{}]}, {"sim_initial_allocation_mode": "custom", "custom_stock": 0.9, "custom_cash": 0.9}])
def test_validation_results_match_independent_snapshots(tmp_path, override):
    gui = make_gui(tmp_path)
    case = inputs_from_gui(gui)
    initial = case["sim_config"]
    config = gui.build_simulation_from_gui("portfolio_sim")
    errors = []
    for candidate in (initial, config):
        for name, value in override.items():
            setattr(candidate, name, value)
        case["sim_config"] = candidate
        try:
            validate_simulation_inputs(**case)
        except SimulationValidationError as exc:
            errors.append(str(exc))
        else:
            errors.append(None)
    assert errors[0] == errors[1]
    if override:
        assert errors[0] is not None
    else:
        assert errors[0] is None
