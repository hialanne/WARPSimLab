"""Real-pipeline regressions for the standard Monte Carlo portfolio depletion policy."""

from dataclasses import replace
import json

import numpy as np
import pytest

from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
from src.warpsimlab.sim import simulation
from src.warpsimlab.sim.engines.statsCollector import compute_depletion_statistics
from src.warpsimlab.utils.constants import MONTE_CARLO_COMPARISON_RUNS, MONTE_CARLO_DEPLETION_RUNS
from tests.architectural_helpers import make_execution_case, make_person, make_portfolio, make_simulation


# A 16% Percentage + Inflation withdrawal depletes a substantial minority of paths within the
# eight-year execution case, so depletion counts and years are meaningful rather than all-or-none.
DEPLETING_WITHDRAWAL_PCT = 16.0


def _depleting_case():
    case = make_execution_case(retirement_withdraw_pct=DEPLETING_WITHDRAWAL_PCT)
    args = (case["husband_portfolio"], case["wife_portfolio"], case["husband"], case["wife"], case["expenses"])
    return args, case["sim_config"]


def _monte_carlo_config(sim_config, num_sims):
    return replace(sim_config, results_mode="risk_analysis", risk_analysis_mode="monte_carlo",
                   include_realestate=False, calculate_simulated_shortfall_rate=True, num_sims=num_sims)


@pytest.fixture
def core_calls(monkeypatch):
    """Record each real core execution without changing its results."""
    calls = []
    real_core = simulation.simulate_yearly_portfolios

    def recording_core(*args, **kwargs):
        calls.append({"sim_config": args[5], "num_sims": kwargs["num_sims"]})
        return real_core(*args, **kwargs)

    monkeypatch.setattr(simulation, "simulate_yearly_portfolios", recording_core)
    return calls


def test_standard_depletion_is_independent_of_selected_plot_count(core_calls):
    args, base_config = _depleting_case()

    results = {}
    for num_sims in (40, MONTE_CARLO_DEPLETION_RUNS, 600):
        core_calls.clear()
        results[num_sims] = simulation.run_pipeline(*args, _monte_carlo_config(base_config, num_sims))

        # One core execution supplies both the displayed paths and standard depletion.
        assert len(core_calls) == 1
        expected_core_sims = num_sims
        if num_sims < MONTE_CARLO_DEPLETION_RUNS:
            expected_core_sims = MONTE_CARLO_DEPLETION_RUNS
        assert core_calls[0]["num_sims"] == expected_core_sims

    standard = results[MONTE_CARLO_DEPLETION_RUNS]["depletion_statistics"]
    assert standard["scenario_count"] == MONTE_CARLO_DEPLETION_RUNS
    assert 0 < standard["depleted_count"] < MONTE_CARLO_DEPLETION_RUNS
    assert results[40]["depletion_statistics"] == standard
    assert results[600]["depletion_statistics"] == standard

    # The standard statistics come from the first 250 paths of the larger run.
    first_paths = results[600]["core"]["total_assets"][:MONTE_CARLO_DEPLETION_RUNS]
    assert compute_depletion_statistics(first_paths, results[600]["core"]["year"][0]) == standard

    for num_sims in (40, MONTE_CARLO_DEPLETION_RUNS, 600):
        result = results[num_sims]
        assert result["summary_results"]["simulated_shortfall_rate"] == standard["depletion_percent"]
        assert result["portfolio_plot_data"].simulated_shortfall_rate == standard["depletion_percent"]


def test_requests_below_depletion_count_keep_requested_projection_paths(core_calls):
    args, base_config = _depleting_case()

    small = simulation.run_pipeline(*args, _monte_carlo_config(base_config, 40))
    full = simulation.run_pipeline(*args, _monte_carlo_config(base_config, MONTE_CARLO_DEPLETION_RUNS))

    for key, value in small["core"].items():
        if key == "breakdown_by_class":
            for name, series in value.items():
                np.testing.assert_array_equal(series, full["core"][key][name][:40])
        elif isinstance(value, np.ndarray) and value.ndim > 0:
            assert value.shape[0] == 40, key
            np.testing.assert_array_equal(value, full["core"][key][:40])

    np.testing.assert_array_equal(small["portfolio_plot_data"].raw_total_assets, full["core"]["total_assets"][:40])


def test_deterministic_projection_depletion_matches_standard_monte_carlo_depletion(core_calls):
    args, base_config = _depleting_case()

    monte_carlo = simulation.run_pipeline(*args, _monte_carlo_config(base_config, MONTE_CARLO_DEPLETION_RUNS))

    core_calls.clear()
    deterministic_config = replace(base_config, results_mode="fill", sim_type="summary_sim", include_realestate=True,
                                   calculate_simulated_shortfall_rate=True, num_sims=5000)
    deterministic = simulation.run_pipeline(*args, deterministic_config)

    # One deterministic execution plus one supplementary Monte Carlo execution without real estate.
    assert len(core_calls) == 2
    assert core_calls[0]["num_sims"] == 1
    assert core_calls[1]["num_sims"] == MONTE_CARLO_DEPLETION_RUNS
    assert core_calls[1]["sim_config"].results_mode == "risk_analysis"
    assert core_calls[1]["sim_config"].risk_analysis_mode == "monte_carlo"
    assert core_calls[1]["sim_config"].include_realestate is False

    assert deterministic["depletion_statistics"] == monte_carlo["depletion_statistics"]
    assert deterministic["core"]["total_assets"].shape[0] == 1
    assert deterministic_config.num_sims == 5000


def test_comparison_alternatives_use_first_market_paths_of_standard_calculation():
    args, base_config = _depleting_case()
    deterministic_config = replace(base_config, results_mode="fill", include_realestate=False,
                                   calculate_simulated_shortfall_rate=False)

    current_config = simulation.build_comparison_mc_config(deterministic_config, True)
    alternative_config = simulation.build_comparison_mc_config(deterministic_config, False)
    assert current_config.num_sims == MONTE_CARLO_DEPLETION_RUNS
    assert alternative_config.num_sims == MONTE_CARLO_COMPARISON_RUNS

    current = simulation.run_pipeline(*args, current_config, depletion_num_sims=current_config.num_sims)
    alternative = simulation.run_pipeline(*args, alternative_config, depletion_num_sims=alternative_config.num_sims)

    current_assets = current["core"]["total_assets"]
    alternative_assets = alternative["core"]["total_assets"]
    assert current_assets.shape[0] == MONTE_CARLO_DEPLETION_RUNS
    assert alternative_assets.shape[0] == MONTE_CARLO_COMPARISON_RUNS
    np.testing.assert_array_equal(alternative_assets, current_assets[:MONTE_CARLO_COMPARISON_RUNS])

    years = current["core"]["year"][0]
    first_paths = compute_depletion_statistics(current_assets[:MONTE_CARLO_COMPARISON_RUNS], years)
    assert alternative["depletion_statistics"] == first_paths
    assert current["depletion_statistics"]["scenario_count"] == MONTE_CARLO_DEPLETION_RUNS


def test_historical_windows_depletion_uses_every_window_independently(tmp_path, core_calls):
    assets_file = tmp_path / "returns.json"
    inflation_file = tmp_path / "inflation.json"
    years = (2000, 2001, 2002)
    # One-year windows: 2000 loses everything, 2001 is flat and 2002 doubles.
    asset_rows = []
    inflation_rows = []
    for year, equity_return in zip(years, (-100, 0, 100)):
        asset_rows.append([year, equity_return, 0, 0, 0])
        inflation_rows.append([year, 0])
    assets_file.write_text(json.dumps({"metadata": {}, "data": asset_rows}))
    inflation_file.write_text(json.dumps({"metadata": {}, "data": inflation_rows}))
    config = make_simulation(results_mode="risk_analysis", risk_analysis_mode="historical_windows",
                             historical_asset_returns_file=str(assets_file),
                             historical_inflation_file=str(inflation_file),
                             calculate_simulated_shortfall_rate=True, num_sims=5000)
    inputs = (make_portfolio(equity_pre=100), make_portfolio(), make_person(), make_person(), DynamicExpenses())

    result = simulation.run_pipeline(*inputs, config)

    # No supplementary Monte Carlo execution; every historical window is counted.
    assert len(core_calls) == 1
    assert core_calls[0]["sim_config"].risk_analysis_mode == "historical_windows"
    np.testing.assert_array_equal(result["core"]["historical_window_start_year"], years)
    stats = result["depletion_statistics"]
    assert stats["scenario_count"] == 3
    assert stats["depleted_count"] == 1
    assert stats["depletion_percent"] == pytest.approx(100.0 / 3.0)
    assert stats["earliest_depletion_year"] == 2027
    assert result["summary_results"]["simulated_shortfall_rate"] == pytest.approx(100.0 / 3.0)
