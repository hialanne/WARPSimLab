"""Balances-only collection must retain exactly the full-collection balances, horizons and risk statistics."""

import copy
from dataclasses import replace
from unittest.mock import patch

import numpy as np
import pytest

from src.warpsimlab.sim import simulation
from src.warpsimlab.sim.engines import medicareEngine, monteCarloEngine
from src.warpsimlab.sim.engines.statsCollector import compute_depletion_statistics
from src.warpsimlab.sim.run_sim_core import simulate_yearly_portfolios
from src.warpsimlab.sim.simulationObject import RunContext
from tests.architectural_helpers import make_execution_case, make_person, make_portfolio
from tests.numerical_reference_scenarios import CASES, SEED, build_case

REDUCED_CORE_KEYS = {"year", "total_assets", "effective_end_index"}
HISTORICAL_KEYS = {"historical_window_start_year", "historical_window_end_year"}
REDUCED_PIPELINE_NONE = {"net_income", "net_profit", "breakdown_by_class", "taxes", "expense_amt", "summary_results"}
# Reference cases whose paths contain IRMAA charges and survivor years when IRMAA is enabled.
IRMAA_SURVIVOR_CASES = {"s2_married_nominal", "s2_married_real", "s2_married_raw", "s4_correlated", "s4_uncorrelated",
                        "s5_historical_nominal", "s5_historical_real"}
DEPLETION_SIMS = 5


def seeded(function, case, **kwargs):
    with patch.object(monteCarloEngine, "MONTE_CARLO_SEED", SEED):
        return function(**copy.deepcopy(case), **kwargs)


def depletion_case(name):
    case = build_case(name)
    case["sim_config"] = replace(case["sim_config"], calculate_simulated_shortfall_rate=True)
    return case


@pytest.mark.parametrize("irmaa_enabled", [True, False])
@pytest.mark.parametrize("name", [name for name in CASES if not name.startswith("s6_")])
def test_core_balances_only_retains_identical_balances_and_horizons(name, irmaa_enabled):
    # Covers single, married and survivor households, expense and withdrawal modes, nominal and real dollars,
    # seeded Monte Carlo trajectories and historical windows.
    case = build_case(name)
    case["sim_config"] = replace(case["sim_config"], irmaa_enabled=irmaa_enabled)
    num_sims = case["sim_config"].num_sims
    full = seeded(simulate_yearly_portfolios, case, num_sims=num_sims)
    reduced = seeded(simulate_yearly_portfolios, case, num_sims=num_sims, balances_only=True)

    expected_keys = REDUCED_CORE_KEYS | HISTORICAL_KEYS if name.startswith("s5_") else REDUCED_CORE_KEYS
    assert set(reduced) == expected_keys
    for key in reduced:
        np.testing.assert_array_equal(reduced[key], full[key], err_msg=key)
    if irmaa_enabled and name in IRMAA_SURVIVOR_CASES:
        assert full["irmaa"].sum() > 0.0
        assert full["survivor_state"].any()


@pytest.mark.parametrize("name", ["s2_married_real", "s3_withdrawals", "s4_correlated", "s5_historical_real"])
def test_pipeline_balances_only_preserves_risk_results_and_result_structure(name):
    case = depletion_case(name)
    full = seeded(simulation.run_pipeline, case, depletion_num_sims=DEPLETION_SIMS)
    reduced, run_context = seeded(simulation.run_pipeline, case, depletion_num_sims=DEPLETION_SIMS, balances_only=True,
                                  return_run_context=True)

    assert isinstance(run_context, RunContext)
    assert set(reduced) == set(full)
    assert {key for key, value in reduced.items() if value is None} == REDUCED_PIPELINE_NONE
    # Existing consumers of full collection still receive full financial results.
    assert all(full[key] is not None for key in REDUCED_PIPELINE_NONE)
    assert "taxes" in full["core"] and "taxes" not in reduced["core"]

    assert reduced["years"] == full["years"]
    np.testing.assert_array_equal(reduced["years_list"], full["years_list"])
    for key in reduced["core"]:
        np.testing.assert_array_equal(reduced["core"][key], full["core"][key], err_msg=key)
    assert reduced["depletion_statistics"] is not None
    np.testing.assert_equal(reduced["depletion_statistics"], full["depletion_statistics"])

    full_plot, reduced_plot = full["portfolio_plot_data"], reduced["portfolio_plot_data"]
    np.testing.assert_equal(reduced_plot.percentiles, full_plot.percentiles)
    np.testing.assert_array_equal(reduced_plot.raw_total_assets, full_plot.raw_total_assets)
    assert reduced_plot.simulated_shortfall_rate == full_plot.simulated_shortfall_rate


@pytest.mark.parametrize("name", ["s4_correlated", "s5_historical_real"])
def test_risk_plots_reuse_their_paths_for_depletion_statistics(monkeypatch, name):
    case = depletion_case(name)
    requested = case["sim_config"].num_sims
    num_sims = DEPLETION_SIMS if name.startswith("s4_") else requested
    expected = seeded(simulate_yearly_portfolios, case, num_sims=num_sims)
    end = int(expected["effective_end_index"][0]) + 1
    expected_assets = expected["total_assets"][:, :end]

    calls = []

    def counting_core(*args, num_sims, balances_only=False, **kwargs):
        calls.append((num_sims, balances_only))
        return simulate_yearly_portfolios(*args, num_sims=num_sims, balances_only=balances_only, **kwargs)

    monkeypatch.setattr(simulation, "simulate_yearly_portfolios", counting_core)
    result = seeded(simulation.run_pipeline, case, depletion_num_sims=DEPLETION_SIMS, balances_only=True)

    # One core execution supplies both the plotted paths and the depletion statistics.
    assert calls == [(num_sims, True)]
    np.testing.assert_equal(result["depletion_statistics"], compute_depletion_statistics(expected_assets, expected["year"][0, :end]))
    np.testing.assert_array_equal(result["core"]["total_assets"], expected_assets[:requested])
    if name.startswith("s5_"):
        np.testing.assert_array_equal(result["core"]["historical_window_start_year"], expected["historical_window_start_year"])
        np.testing.assert_array_equal(result["core"]["historical_window_end_year"], expected["historical_window_end_year"])


def test_deterministic_projection_adds_one_reduced_depletion_run(monkeypatch):
    calls = []

    def counting_core(*args, num_sims, balances_only=False, **kwargs):
        calls.append((num_sims, balances_only))
        return simulate_yearly_portfolios(*args, num_sims=num_sims, balances_only=balances_only, **kwargs)

    monkeypatch.setattr(simulation, "simulate_yearly_portfolios", counting_core)
    result = seeded(simulation.run_pipeline, depletion_case("s2_married_real"), depletion_num_sims=DEPLETION_SIMS)

    assert calls == [(1, False), (DEPLETION_SIMS, True)]
    assert result["depletion_statistics"]["scenario_count"] == DEPLETION_SIMS
    assert result["summary_results"] is not None


# Each execution case spans the first death in 2030 and the last in 2034, the projection's final year.
MARKET_MODES = {
    "deterministic": dict(num_sims=1),
    "correlated": dict(num_sims=20, results_mode="risk_analysis", risk_analysis_mode="monte_carlo", use_correlated_returns=True),
    "uncorrelated": dict(num_sims=20, results_mode="risk_analysis", risk_analysis_mode="monte_carlo", use_correlated_returns=False),
    "historical": dict(num_sims=1, results_mode="risk_analysis", risk_analysis_mode="historical_windows")}


def household_case(market, expense_mode, dollars, married, irmaa, sequence_risk):
    case = make_execution_case(
        **MARKET_MODES[market], always_use_expense_mode=expense_mode, inflation_mode=dollars, second_person_enabled=married,
        irmaa_enabled=irmaa, sequence_risk_enabled=sequence_risk, sequence_risk_timing="Early downturn", sequence_risk_depth="Severe")
    if not married:
        case["wife"], case["wife_portfolio"] = make_person(), make_portfolio()
        case["sim_config"] = replace(case["sim_config"], special_income_streams=[])
    return case


@pytest.mark.parametrize("market,expense_mode,dollars,married,irmaa,sequence_risk", [
    ("deterministic", True, "nominal", True, True, True), ("deterministic", False, "real", True, True, False),
    ("deterministic", True, "real", False, False, False), ("correlated", False, "real", True, True, True),
    ("correlated", True, "nominal", False, True, False), ("uncorrelated", False, "nominal", True, True, False),
    ("uncorrelated", True, "real", True, False, True), ("historical", False, "real", True, True, False),
    ("historical", True, "nominal", False, True, False)])
def test_reduced_collection_preserves_every_balance_through_deaths_and_downturns(market, expense_mode, dollars, married, irmaa,
                                                                                 sequence_risk):
    case = household_case(market, expense_mode, dollars, married, irmaa, sequence_risk)
    num_sims = case["sim_config"].num_sims
    full = seeded(simulate_yearly_portfolios, case, num_sims=num_sims)
    reduced = seeded(simulate_yearly_portfolios, case, num_sims=num_sims, balances_only=True)

    for key in reduced:
        np.testing.assert_array_equal(reduced[key], full[key], err_msg=key, strict=True)
    # Every path keeps its initial and terminal balances.
    assert reduced["total_assets"].shape == (full["total_assets"].shape[0], 9)
    assert np.all(reduced["total_assets"][:, 0] > 0)

    # The compared paths exercise the behavior that the case names.
    assert np.any(full["husband_death_event"]) and np.any(full["wife_death_event"]) == married
    assert np.any(full["survivor_state"]) == married
    assert np.all(full["terminal_year"] >= 0)
    assert np.any(full["irmaa"] > 0) == irmaa
    assert np.all(full["sequence_risk_active"] == sequence_risk)
    if market == "historical":
        assert set(reduced) == REDUCED_CORE_KEYS | HISTORICAL_KEYS
        assert np.all(np.diff(reduced["historical_window_start_year"]) == 1)
    else:
        assert set(reduced) == REDUCED_CORE_KEYS


def test_reduced_collection_keeps_the_magi_history_without_the_reporting_arrays(monkeypatch):
    # Spending above household income makes every IRMAA surcharge reduce the balances.
    case = household_case("correlated", True, "nominal", True, True, False)
    case["expenses"].add_expense(2027, 150_000)
    real_lookback = medicareEngine.get_irmaa_lookback_magi
    expected = seeded(simulate_yearly_portfolios, case, num_sims=20, balances_only=True)["total_assets"]
    allocated = []

    def recorded_lookback(year, sim_index, results, sim_config):
        allocated.append(frozenset(results))
        return real_lookback(year, sim_index, results, sim_config)

    monkeypatch.setattr(medicareEngine, "get_irmaa_lookback_magi", recorded_lookback)
    seeded(simulate_yearly_portfolios, case, num_sims=20, balances_only=True)
    # MAGI is the only working array beyond the returned balances.
    assert set(allocated) == {frozenset(REDUCED_CORE_KEYS | {"magi"})}

    def forgotten_history(year, sim_index, results, sim_config):
        if year > 2:
            return 0.0, True
        return real_lookback(year, sim_index, results, sim_config)

    monkeypatch.setattr(medicareEngine, "get_irmaa_lookback_magi", forgotten_history)
    changed = seeded(simulate_yearly_portfolios, case, num_sims=20, balances_only=True)["total_assets"]
    # Losing the simulated MAGI would remove surcharges from the third year, so the equality above depends on it.
    np.testing.assert_array_equal(changed[:, :3], expected[:, :3])
    assert np.any(changed[:, 3:] > expected[:, 3:])
