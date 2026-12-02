"""Historical Windows replay installed annual observations; real estate is excluded from risk simulations."""

import json
from pathlib import Path

import numpy as np
import pytest

from src.warpsimlab.sim.engines import monteCarloEngine
from src.warpsimlab.sim.run_sim_core import simulate_yearly_portfolios
from src.warpsimlab.sim.simulationObject import RunContext
from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
from tests.architectural_helpers import make_market_period_selection, make_person, make_portfolio, make_simulation

DATA_FILES = Path(__file__).resolve().parents[3] / "src" / "warpsimlab" / "dataFiles"


def raw_rows(filename):
    with open(DATA_FILES / filename, encoding="utf-8") as source:
        rows = {}
        for row in json.load(source)["data"]:
            rows[row[0]] = row[1:]
        return rows


def historical_config(**overrides):
    values = dict(results_mode="risk_analysis", risk_analysis_mode="historical_windows", years_to_simulate=3,
                  historical_window_start_year=1929, historical_window_stop_year=1931)
    values.update(overrides)
    return make_simulation(**values)


@pytest.mark.parametrize("stride,starts", [(1, (1929, 1930, 1931)), (2, (1929, 1931))])
def test_historical_windows_replay_installed_annual_observations(stride, starts):
    config = historical_config(historical_window_stride=stride)
    run_context = RunContext()
    monteCarloEngine.prepare_market_path_sampling(config, run_context=run_context)
    assets = raw_rows("us_asset_returns.json")
    inflation = raw_rows("us_inflation.json")

    assert run_context.hist_num_windows == len(starts)
    for window, start_year in enumerate(starts):
        path = monteCarloEngine.generate_market_path(config, 3, sim_index=window, run_context=run_context)
        rates = monteCarloEngine.build_historical_inflation_rate_path(config, 3, window, run_context=run_context)
        for offset in range(3):
            equities, bonds, cash, _ = assets[start_year + offset]
            assert path["eq"][offset + 1] == equities / 100.0
            assert path["bd"][offset + 1] == bonds / 100.0
            assert path["cs"][offset + 1] == cash / 100.0
            assert rates[offset + 1] == inflation[start_year + offset][0] / 100.0
        # Historical real estate observations are never used by Historical Windows.
        np.testing.assert_array_equal(path["re"], np.zeros(4))


def test_historical_windows_apply_adjustments_and_scenario_delta_to_used_observations_only():
    selection = make_market_period_selection()
    selection["adjustments"].update(equities=1.0, bonds=-0.5, cash=0.25, real_estate=5.0, inflation=-0.5)
    config = historical_config(market_period_selection=selection, inflation_delta=0.01)
    run_context = RunContext()
    monteCarloEngine.prepare_market_path_sampling(config, run_context=run_context)
    assets = raw_rows("us_asset_returns.json")
    inflation = raw_rows("us_inflation.json")
    years = list(run_context.hist_years)

    for year in range(1929, 1934):
        index = years.index(year)
        equities, bonds, cash, _ = assets[year]
        # Hypothetical history: each annual percentage shifted by the adjustment, in percentage points.
        assert run_context.hist_eq[index] == pytest.approx((equities + 1.0) / 100.0, abs=1e-15)
        assert run_context.hist_bd[index] == pytest.approx((bonds - 0.5) / 100.0, abs=1e-15)
        assert run_context.hist_cs[index] == pytest.approx((cash + 0.25) / 100.0, abs=1e-15)
        assert run_context.hist_inflation[index] == pytest.approx((inflation[year][0] - 0.5 + 1.0) / 100.0, abs=1e-15)
    for year in (1872, 1928, 1934, 2025):
        index = years.index(year)
        assert run_context.hist_eq[index] == assets[year][0] / 100.0
        assert run_context.hist_inflation[index] == inflation[year][0] / 100.0
    assert config.market_period_selection["adjustments"]["equities"] == 1.0


def run_with_real_estate(results_mode, risk_analysis_mode="monte_carlo"):
    config = make_simulation(results_mode=results_mode, risk_analysis_mode=risk_analysis_mode, include_realestate=True,
                             years_to_simulate=3, num_sims=2, historical_window_start_year=1990, historical_window_stop_year=1991,
                             market_period_selection=make_market_period_selection(cash=2.0, real_estate=5.0,
                                                                                  standard_deviations={"cash": 1.0}),
                             use_correlated_returns=False)
    portfolio = make_portfolio(cash_post=100_000.0, real_estate=200_000.0)
    core = simulate_yearly_portfolios(portfolio, make_portfolio(), make_person(), make_person(), DynamicExpenses(), config, num_sims=2)
    return core, config


def test_deterministic_runs_include_real_estate_growth():
    core, config = run_with_real_estate("fill")
    assert config.include_realestate is True
    np.testing.assert_allclose(core["real_estate"][0], [200_000.0, 210_000.0, 220_500.0, 231_525.0], rtol=1e-12)
    np.testing.assert_allclose(core["total_assets"][0], core["real_estate"][0] + core["cash"][0], rtol=1e-12)


@pytest.mark.parametrize("risk_analysis_mode", ["monte_carlo", "historical_windows"])
def test_risk_simulations_exclude_real_estate_even_when_configured(risk_analysis_mode):
    core, config = run_with_real_estate("risk_analysis", risk_analysis_mode)
    assert config.include_realestate is True
    np.testing.assert_array_equal(core["real_estate"], np.zeros_like(core["real_estate"]))
    np.testing.assert_allclose(core["total_assets"], core["cash"], rtol=1e-12)
    assert core["total_assets"][0, 0] == 100_000.0
