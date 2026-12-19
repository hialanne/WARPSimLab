"""4.7.0 performance optimizations must reproduce the unoptimized financial sequence exactly.

Each optimization is compared with an in-test emulation of the behavior it replaced, using identical inputs and the
reference Monte Carlo seed: the Roth bypass against Roth processing in every year, the reused YearResult against a
result poisoned before every yearly call, and the run-wide constant-inflation tax cache against per-path tax
preparation. Every core array is compared exactly; no tolerance is needed because the calculation order is unchanged.
"""

from dataclasses import fields
from unittest.mock import patch

import numpy as np
import pytest

from src.warpsimlab.dataClasses.portfolioState import PortfolioState
from src.warpsimlab.sim import run_sim_core
from src.warpsimlab.sim.engines import expenseEngine, incomeEngine, medicareEngine, monteCarloEngine, rothEngine, taxEngine
from src.warpsimlab.sim.simulation import run_pipeline
from src.warpsimlab.sim.simulationObject import PathContext, RunContext, YearResult
from tests.architectural_helpers import assert_tree_equal, make_simulation
from tests.numerical_reference_scenarios import SEED, build_case, flow

# Expense and withdrawal modes, single and couple, deaths, depletion and emergency draws, taxes, RMDs, QCDs, HSA,
# IRMAA, deterministic, Monte Carlo and Historical Windows; scheduled Roth flows start and stop inside each horizon.
CASES = ("s1_single", "s2_married_nominal", "s2_married_real", "s2_qcd", "s3_expenses", "s3_withdrawals",
         "s3_tax_funding", "s4_correlated", "s5_historical_nominal")
POISON = 987654321.25


def make_case(name, roth_flows=None):
    """Fresh reference-scenario inputs; s2_qcd adds a husband QCD that offsets part of his RMDs."""
    if name == "s2_qcd":
        case = build_case("s2_married_nominal")
        case["sim_config"].qcd_settings["husband"].update(enabled=True, amount=6_000.0, start_age=71.0)
    else:
        case = build_case(name)
    if roth_flows is not None:
        case["sim_config"].roth_flows = roth_flows
    return case


def run(case):
    with patch.object(monteCarloEngine, "MONTE_CARLO_SEED", SEED):
        result, run_context = run_pipeline(**case, return_run_context=True)
    return result["core"], run_context


class AlwaysActiveRothRunContext(RunContext):
    """Pre-optimization behavior: the core cannot switch off scheduled Roth processing."""

    @property
    def roth_flows_active(self):
        return True

    @roth_flows_active.setter
    def roth_flows_active(self, value):
        pass


def force_roth_processing_every_year(monkeypatch):
    """Initialize Roth schedules for every path and process Roth flows in every year, as before 4.7.0."""
    original = rothEngine.initialize_roth_engine_for_simulation

    def initialize(*args, **kwargs):
        path_context = original(*args, **kwargs)
        path_context.roth_active_years = [True] * len(path_context.roth_active_years)
        return path_context

    monkeypatch.setattr(run_sim_core, "RunContext", AlwaysActiveRothRunContext)
    monkeypatch.setattr(rothEngine, "initialize_roth_engine_for_simulation", initialize)


def count_roth_preparations(monkeypatch):
    calls = []
    original = rothEngine.prepare_requested_roth_flows

    def prepare(**kwargs):
        calls.append(kwargs["year"])
        return original(**kwargs)

    monkeypatch.setattr(rothEngine, "prepare_requested_roth_flows", prepare)
    return calls


@pytest.mark.parametrize("name", CASES)
def test_scheduled_roth_bypass_matches_roth_processing_in_every_year(monkeypatch, name):
    calls = count_roth_preparations(monkeypatch)
    optimized, optimized_run = run(make_case(name))
    bypassed_calls = len(calls)
    assert optimized_run.roth_flows_active is True
    force_roth_processing_every_year(monkeypatch)
    calls.clear()
    reference, _ = run(make_case(name))
    # Inactive years were bypassed, and active years transition to and from inactive years inside the horizon.
    assert 0 < bypassed_calls < len(calls)
    assert_tree_equal(optimized, reference, name)


@pytest.mark.parametrize("name", CASES)
def test_roth_bypass_without_flows_matches_roth_processing_in_every_year(monkeypatch, name):
    calls = count_roth_preparations(monkeypatch)
    optimized, optimized_run = run(make_case(name, roth_flows=[]))
    assert optimized_run.roth_flows_active is False
    assert calls == []
    force_roth_processing_every_year(monkeypatch)
    reference, _ = run(make_case(name, roth_flows=[]))
    assert calls
    assert_tree_equal(optimized, reference, name)
    for key in ("roth_ira_contributions", "roth_workplace_contributions", "roth_conversions", "roth_total_flows"):
        assert np.all(optimized[key] == 0.0), key


@pytest.mark.parametrize("roth_flows", [
    [dict(flow("roth_ira_contribution", 3_000, 61, 64), enabled=False)],
    [flow("roth_conversion", 0.0, 61, 70), flow("roth_workplace_contribution", 0.0, 61, 64)],
    [dict(flow("roth_conversion", 20_000, 61, 70), owner="wife")],
], ids=["disabled", "zero_dollar", "spouse_flow_for_single_household"])
def test_inapplicable_roth_flows_disable_processing_and_match_no_flows(roth_flows):
    expected, _ = run(make_case("s1_single", roth_flows=[]))
    actual, run_context = run(make_case("s1_single", roth_flows=roth_flows))
    assert run_context.roth_flows_active is False
    assert_tree_equal(actual, expected, "s1_single")


def test_contribution_only_and_conversion_only_flows_are_processed_in_their_scheduled_years():
    # s1: husband 60 in 2026, contributions at ages 61-64. s3: husband 72 in 2026, one conversion at age 73.
    core, _ = run(make_case("s1_single"))
    np.testing.assert_array_equal(core["roth_ira_contributions"][0, 1:5], np.full(4, 3_000.0))
    np.testing.assert_array_equal(core["roth_workplace_contributions"][0, 1:5], np.full(4, 4_000.0))
    assert np.all(core["roth_ira_contributions"][0, 5:] == 0.0)
    assert np.all(core["roth_conversions"] == 0.0)
    core, _ = run(make_case("s3_withdrawals"))
    assert core["roth_conversions"][0, 1] == pytest.approx(30_000.0)
    assert np.all(core["roth_conversions"][0, 2:] == 0.0)
    assert np.all(core["roth_ira_contributions"] == 0.0)
    assert np.all(core["roth_workplace_contributions"] == 0.0)


def test_combined_contributions_and_conversions_match_roth_processing_in_every_year(monkeypatch):
    # Conversions at 63-66 overlap the last contribution years (61-64) and continue after them.
    flows = [flow("roth_ira_contribution", 3_000, 61, 64), flow("roth_workplace_contribution", 4_000, 61, 64),
             flow("roth_conversion", 20_000, 63, 66)]
    optimized, _ = run(make_case("s1_single", roth_flows=flows))
    np.testing.assert_array_equal(optimized["roth_conversions"][0, 3:7], np.full(4, 20_000.0))
    assert np.all(optimized["roth_conversions"][0, 7:] == 0.0)
    np.testing.assert_array_equal(optimized["roth_total_flows"][0, 3:5], np.full(2, 27_000.0))
    force_roth_processing_every_year(monkeypatch)
    reference, _ = run(make_case("s1_single", roth_flows=flows))
    assert_tree_equal(optimized, reference, "s1_single combined Roth flows")


@pytest.mark.parametrize("name", ["s3_expenses", "s3_withdrawals"])
def test_existing_roth_balances_are_still_spent_without_scheduled_flows(name):
    core, run_context = run(make_case(name, roth_flows=[]))
    assert run_context.roth_flows_active is False
    assert core["roth_withdrawals"].sum() > 0.0
    assert np.all(core["roth_assets"] >= 0.0)


def test_existing_roth_balances_still_earn_returns_and_rebalance_without_scheduled_flows():
    core, _ = run(make_case("s2_married_nominal", roth_flows=[]))
    assert np.all(core["roth_assets"][0, 1:4] > core["roth_assets"][0, 0:3])
    with_flows, _ = run(make_case("s2_married_nominal"))
    np.testing.assert_array_equal(core["roth_assets"][0, 0], with_flows["roth_assets"][0, 0])


@pytest.mark.parametrize("name", CASES)
def test_reused_year_result_matches_result_poisoned_before_every_year(monkeypatch, name):
    expected, _ = run(make_case(name))
    instances = []
    names = []
    for result_field in fields(YearResult):
        names.append(result_field.name)

    def poisoned(original):
        def simulate(*args):
            year_result = args[-1]
            instances.append(year_result)
            for field_name in names:
                setattr(year_result, field_name, POISON)
            return original(*args)
        return simulate

    monkeypatch.setattr(run_sim_core, "simulate_expense_year", poisoned(run_sim_core.simulate_expense_year))
    monkeypatch.setattr(run_sim_core, "simulate_withdrawal_year", poisoned(run_sim_core.simulate_withdrawal_year))
    actual, _ = run(make_case(name))
    assert_tree_equal(actual, expected, name)
    # One result object serves every year of every path.
    assert len(instances) > 1
    for instance in instances:
        assert instance is instances[0]


@pytest.mark.parametrize("name", CASES)
def test_shared_constant_inflation_tax_cache_matches_per_path_preparation(monkeypatch, name):
    expected, run_context = run(make_case(name))
    if name.startswith("s5_"):
        assert run_context.constant_tax_year_cache is None
    else:
        assert run_context.constant_tax_year_cache is not None
    original = taxEngine.initialize_tax_engine_for_simulation
    caches = []

    def initialize_per_path(sim_config, run_context=None, path_context=None):
        run_context.constant_tax_year_cache = None
        run_context.constant_tax_inflation_factors = None
        result = original(sim_config, run_context=run_context, path_context=path_context)
        caches.append(path_context.tax_year_cache)
        return result

    monkeypatch.setattr(taxEngine, "initialize_tax_engine_for_simulation", initialize_per_path)
    actual, _ = run(make_case(name))
    assert len({id(cache) for cache in caches}) == len(caches)
    assert_tree_equal(actual, expected, name)


# Run-wide year caches shared by constant-inflation paths, keyed by the per-path cache each one replaces.
SHARED_YEAR_CACHES = (
    (expenseEngine, "initialize_expense_engine_for_simulation", {"constant_expense_year_cache": "expense_year_cache"}),
    (incomeEngine, "initialize_income_engine_for_simulation",
     {"constant_contribution_year_cache": "contribution_year_cache", "constant_income_year_cache": "income_year_cache"}),
    (medicareEngine, "initialize_medicare_engine_for_simulation",
     {"constant_medicare_cost_year_cache": "medicare_cost_year_cache", "constant_irmaa_threshold_cache": "irmaa_threshold_cache"}),
)


@pytest.mark.parametrize("name", CASES)
def test_shared_constant_inflation_year_caches_match_per_path_preparation(monkeypatch, name):
    expected, run_context = run(make_case(name))
    path_caches = {}
    for engine, initializer_name, cache_names in SHARED_YEAR_CACHES:
        for run_name, path_name in cache_names.items():
            # Historical Windows inflation is path-specific, so those runs must never share year caches.
            assert (getattr(run_context, run_name) is None) == name.startswith("s5_"), run_name
            path_caches[path_name] = []
        original = getattr(engine, initializer_name)

        def initialize_per_path(*args, original=original, cache_names=cache_names, **kwargs):
            for run_name in cache_names:
                setattr(kwargs["run_context"], run_name, None)
            result = original(*args, **kwargs)
            for path_name in cache_names.values():
                path_caches[path_name].append(getattr(kwargs["path_context"], path_name))
            return result

        monkeypatch.setattr(engine, initializer_name, initialize_per_path)
    actual, _ = run(make_case(name))
    for path_name, caches in path_caches.items():
        assert caches and len({id(cache) for cache in caches}) == len(caches), path_name
    assert_tree_equal(actual, expected, name)


def test_shared_tax_cache_entries_match_fresh_preparation_after_multi_path_run():
    # s4 has three Monte Carlo paths with both deaths, so joint and single entries are filled from different paths.
    case = make_case("s4_correlated")
    core, run_context = run(case)
    assert np.any(core["filing_status_single"]) and not np.all(core["filing_status_single"])
    config = case["sim_config"]
    fresh_run = RunContext(constant_inflation_rate=run_context.constant_inflation_rate)
    fresh_path = PathContext()
    taxEngine.initialize_tax_engine_for_simulation(config, run_context=fresh_run, path_context=fresh_path)
    # Both spouses are 65 or older from the start, so joint entries carry two additional age 65 deductions and the
    # survivor's single entries one. Fresh entries are prepared from the core's own household schedule rows.
    assert case["husband"].age >= 65 and case["wife"].age >= 65
    schedule = run_sim_core._build_household_schedule(config, case["husband"], case["wife"], config.years_to_simulate)
    filled = set()
    memoized = 0
    for year, entries in enumerate(run_context.constant_tax_year_cache):
        for filing_key, shared in entries.items():
            assert schedule[year][4] == (filing_key == "Single")
            assert schedule[year][7] == {"Other": 2, "Single": 1}[filing_key]
            fresh = taxEngine.prepare_tax_year_cache(year, config, schedule[year], run_context=fresh_run, path_context=fresh_path)
            # Prepared tax tables match exactly; the payroll memo is filled by the first path using the entry.
            assert fresh["payroll_tax_result"] is None
            payroll = shared["payroll_tax_result"]
            assert {**shared, "payroll_tax_result": None} == fresh, (year, filing_key)
            filled.add(filing_key)
            if payroll is None:
                continue
            # Wages are path-independent, so every path using this entry must report the memoized payroll taxes.
            # Payroll wages are work income less employee HSA contributions, both from the shared year caches.
            husband_work, wife_work = run_context.constant_income_year_cache[year][4:6]
            husband_hsa, wife_hsa = run_context.constant_contribution_year_cache[year][4:6]
            husband_wages = max(0.0, husband_work - husband_hsa["employee"])
            wife_wages = max(0.0, wife_work - wife_hsa["employee"])
            assert payroll == taxEngine.calculate_employee_payroll_tax_split(husband_wages, wife_wages, shared, config), (year, filing_key)
            paths = np.flatnonzero(core["filing_status_single"][:, year] == (filing_key == "Single"))
            assert paths.size
            assert np.all(core["social_security_payroll_tax"][paths, year] == payroll[0]), (year, filing_key)
            assert np.all(core["payroll_tax"][paths, year] == payroll[3]), (year, filing_key)
            memoized += 1
    assert filled == {"Other", "Single"}
    assert memoized


@pytest.mark.parametrize("uncovered", [0.0, 1_234.5])
def test_skipped_shortfall_resolution_and_deposit_equal_zero_contribution_processing(uncovered):
    config = make_simulation(years_to_simulate=2)
    path_context = PathContext()
    rothEngine.initialize_roth_engine_for_simulation(config, None, None, run_context=RunContext(constant_inflation_rate=0.0),
                                                     path_context=path_context)
    requested = rothEngine.prepare_requested_roth_flows(curr_husband_age=60, curr_wife_age=58, year=1,
        payroll_wages_husband=50_000.0, payroll_wages_wife=0.0, second_person_enabled=True, husband_alive=True,
        wife_alive=True, sim_config=config, path_context=path_context)
    assert requested["requested_contribution_total"] == 0.0
    _, run_context = run(make_case("s1_single", roth_flows=[]))
    resolved = rothEngine.resolve_contribution_shortfall(requested_flows=requested, uncovered_amount=uncovered)
    # The core now uses the shared zero result and the unreduced shortfall instead of calling the resolver.
    assert resolved["funded_contributions"] == run_context.zero_funded_roth_contributions
    assert resolved["remaining_uncovered"] == uncovered
    husband, wife = PortfolioState(1, 2, 3, 4, 5, 6, 0, 7, 8, 9), PortfolioState(1, 2, 3, 4, 5, 6, 0)
    before = (dict(vars(husband)), dict(vars(wife)))
    deposited = rothEngine.deposit_funded_roth_contributions(husband_portfolio=husband, wife_portfolio=wife,
        funded_contributions=resolved["funded_contributions"], second_person_enabled=True)
    assert deposited == {"husband": 0.0, "wife": 0.0, "total": 0.0}
    assert (vars(husband), vars(wife)) == before
