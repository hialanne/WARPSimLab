"""Risk report window dates, depletion denominators and market statistics through the real pipeline.

Every expected value is calculated here from a small synthetic history, never from the production statistics code.
"""

import json
import math
import statistics
from dataclasses import replace

import numpy as np
import pytest

from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
from src.warpsimlab.reports import risk_report
from src.warpsimlab.sim import run_sim_risk_reports as mod
from src.warpsimlab.sim.simulation import run_pipeline
from src.warpsimlab.utils.constants import MONTE_CARLO_DEPLETION_RUNS
from tests.architectural_helpers import make_market_period_selection, make_person, make_portfolio, make_simulation


# Percent, 2000 to 2009. Every inflation rate differs, so a shifted or extra year changes its statistics.
STOCKS = (10, -20, 30, 5, -10, 15, 25, -5, 8, 12)
BONDS = (1, 2, 3, 4, 5, 4, 3, 2, 1, 0)
CASH = (1, 1, 2, 2, 3, 3, 2, 2, 1, 1)
INFLATION = (2, 3, 4, 5, 6, 7, 8, 9, 10, 11)


@pytest.fixture
def captured(monkeypatch):
    """Capture the finished report data; plots and files are covered elsewhere."""
    reports = []
    monkeypatch.setattr(mod, "generate_risk_report", reports.append)
    monkeypatch.setattr(mod, "_build_risk_plot_assets", lambda **kwargs: {})
    return reports


@pytest.fixture
def history(tmp_path):
    def write(stocks=STOCKS):
        returns, inflation = [], []
        for offset, rates in enumerate(zip(stocks, BONDS, CASH, INFLATION)):
            returns.append([2000 + offset, rates[0], rates[1], rates[2], 0])
            inflation.append([2000 + offset, rates[3]])
        files = (tmp_path / "returns.json", tmp_path / "inflation.json")
        files[0].write_text(json.dumps({"metadata": {}, "data": returns}))
        files[1].write_text(json.dumps({"metadata": {}, "data": inflation}))
        return dict(historical_asset_returns_file=str(files[0]), historical_inflation_file=str(files[1]))
    return write


def run_historical(captured, files, husband=None, wife=None, adjustments=None, **settings):
    selection = make_market_period_selection()
    selection["adjustments"].update(adjustments or {})
    config = make_simulation(market_period_selection=selection, second_person_enabled=wife is not None, **files, **settings)
    mod.run_sim_historical_window_risk_report(make_portfolio(equity_post=1_000), make_portfolio(), husband or make_person(age=70),
                                              wife or make_person(), DynamicExpenses(), config)
    return captured.pop()


def expected_row(rates):
    """Arithmetic mean, geometric mean and sample standard deviation of annual percent rates, as fractions."""
    growth = math.prod(1 + rate / 100 for rate in rates)
    return statistics.fmean(rates) / 100, growth ** (1 / len(rates)) - 1, statistics.stdev(rates) / 100


def assert_statistics(actual, offsets, stocks=STOCKS, stock_adjustment=0.0, inflation_adjustment=0.0):
    assert (actual["First Year"], actual["Last Year"]) == (2000 + offsets[0], 2000 + offsets[-1])
    assert actual["Observations"] == len(offsets)
    series = {"Stocks": (stocks, stock_adjustment), "Bonds": (BONDS, 0.0), "Cash": (CASH, 0.0),
              "Inflation": (INFLATION, inflation_adjustment)}
    assert list(actual["Rows"]) == list(series)
    for label, (rates, adjustment) in series.items():
        used = [rates[offset] + adjustment for offset in offsets]
        assert actual["Rows"][label] == pytest.approx(expected_row(used), rel=0, abs=1e-12), label


@pytest.mark.parametrize("husband_death,wife_death,rows,return_years", [
    (None, "none", 5, 5),       # Alive throughout: five annual returns.
    (74, "none", 4, 3),         # Death in year 4: returns in years 1 to 3, then the snapshot.
    (75, "none", 5, 4),         # Death in the last configured year.
    (72, 71, 3, 2),             # Couple: the later death (year 3) ends the plan.
    (72, None, 5, 5),           # A surviving spouse keeps the full horizon.
], ids=["alive", "dies_early", "dies_last_year", "both_die", "spouse_survives"])
def test_window_end_year_is_the_last_year_whose_returns_were_applied(captured, history, husband_death, wife_death, rows, return_years):
    wife = None
    if wife_death != "none":
        wife = make_person(age=68, modeled_death_age=wife_death)
    report = run_historical(captured, history(), make_person(age=70, modeled_death_age=husband_death), wife, years_to_simulate=5)

    assert len(report.percentile_table) == rows + 1
    assert report.simulation_snapshot["Return Years"] == return_years
    # The final death snapshot is not a simulated year.
    assert report.analysis_summary["Years Simulated"] == report.simulation_snapshot["Years Simulated"] == return_years
    assert report.simulation_snapshot["Final Death Snapshot"] is (return_years < rows)
    # Windows are selected for the five configured years, so the starts are 2000 to 2005.
    windows = report.historical_insights["Best Retirement Years"] + report.historical_insights["Worst Retirement Years"]
    assert {row["Retirement Start Year"] for row in windows} == set(range(2000, 2006))
    for row in windows:
        start = row["Retirement Start Year"] - 2000
        assert row["Historical Window End Year"] == row["Retirement Start Year"] + return_years - 1
        # The balance proves which returns were applied: exactly those from the start year to the end year.
        growth = math.prod(1 + rate / 100 for rate in STOCKS[start:start + return_years])
        assert row["Ending Portfolio"] == pytest.approx(1_000 * growth, rel=1e-12)
    assert_statistics(report.historical_insights["Market Statistics"], range(5 + return_years))


@pytest.mark.parametrize("death,return_years", [(None, 5), (74, 3)], ids=["alive", "dies_early"])
def test_real_dollar_windows_use_the_same_years_for_returns_and_inflation(captured, history, death, return_years):
    report = run_historical(captured, history(), make_person(age=70, modeled_death_age=death), years_to_simulate=5, inflation_mode="real")
    windows = report.historical_insights["Best Retirement Years"] + report.historical_insights["Worst Retirement Years"]
    assert {row["Retirement Start Year"] for row in windows} == set(range(2000, 2006))
    for row in windows:
        start = row["Retirement Start Year"] - 2000
        # Both factors cover the reported window, so a death snapshot adds neither a return nor inflation.
        assert row["Historical Window End Year"] == 2000 + start + return_years - 1
        growth = math.prod(1 + rate / 100 for rate in STOCKS[start:start + return_years])
        prices = math.prod(1 + rate / 100 for rate in INFLATION[start:start + return_years])
        assert row["Ending Portfolio"] == pytest.approx(1_000 * growth / prices, rel=1e-12)
    last, previous = dict(report.percentile_table[-1]), dict(report.percentile_table[-2])
    assert last.pop("Year") == previous.pop("Year") + 1
    assert (last == pytest.approx(previous, rel=1e-12)) is (death is not None)


@pytest.mark.parametrize("death,prices", [(None, 1.03 ** 5), (74, 1.03 ** 3), (71, 1.0)], ids=["alive", "dies_early", "dies_first_year"])
def test_real_dollar_monte_carlo_death_snapshot_adds_no_inflation(captured, death, prices):
    # Nothing earns a return, so the balance changes only by the inflation of the simulated years.
    config = make_simulation(years_to_simulate=5, num_sims=3, inflation_mode="real", market_period_selection=make_market_period_selection(inflation=3.0))
    mod.run_sim_monte_carlo_risk_report(make_portfolio(cash_post=1_000), make_portfolio(), make_person(age=70, modeled_death_age=death),
                                        make_person(), DynamicExpenses(), config)
    assert captured.pop().analysis_summary["Median Ending Portfolio"] == pytest.approx(1_000 / prices, rel=1e-12)


def test_death_in_the_first_year_uses_no_historical_year(captured, history):
    report = run_historical(captured, history(), make_person(age=70, modeled_death_age=71), years_to_simulate=5)
    insights = report.historical_insights
    assert report.simulation_snapshot["Return Years"] == 0 and insights["Market Statistics"] == {}
    html = risk_report._render_historical_insights(report)
    assert html.count("<tr><td>N/A</td><td>$1,000</td><td>No</td></tr>") == 10
    assert "Historical Market Statistics" not in html


def test_market_statistics_count_overlapping_years_once_and_skip_unused_years(captured, history):
    # Overlapping three-year windows use every year once, although most years belong to three windows.
    report = run_historical(captured, history(), years_to_simulate=3)
    assert_statistics(report.historical_insights["Market Statistics"], range(10))
    # Two-year windows starting every third year (2000, 2003, 2006) never use 2002, 2005, 2008 or 2009.
    report = run_historical(captured, history(), years_to_simulate=2, historical_window_stride=3)
    assert_statistics(report.historical_insights["Market Statistics"], (0, 1, 3, 4, 6, 7))
    html = risk_report._render_historical_insights(report)
    assert "2000&ndash;2007 (6 annual observations)" in html


def test_market_statistics_include_adjustments_and_scenario_inflation(captured, history):
    # 0.5 points of saved inflation adjustment plus a 1.0 point Scenario Explorer change.
    report = run_historical(captured, history(), adjustments=dict(equities=1.5, inflation=0.5), inflation_delta=0.01, years_to_simulate=5)
    assert_statistics(report.historical_insights["Market Statistics"], range(10), stock_adjustment=1.5, inflation_adjustment=1.5)
    html = risk_report._render_historical_insights(report)
    assert "adjustments in percentage points (stocks +1.50, inflation +1.50)" in html
    # Stocks: mean 7.00% + 1.50%, and an adjustment does not change the 15.34% deviation.
    assert "<tr><td>Stocks</td><td>8.50%</td><td>7.49%</td><td>15.34%</td></tr>" in html


def test_market_statistics_handle_a_total_loss_and_a_single_observation(captured, history):
    stocks = (-100,) + STOCKS[1:]
    report = run_historical(captured, history(stocks), years_to_simulate=5)
    mean, geometric, deviation = report.historical_insights["Market Statistics"]["Rows"]["Stocks"]
    assert (mean, deviation) == pytest.approx((statistics.fmean(stocks) / 100, statistics.stdev(stocks) / 100))
    # One total loss leaves nothing to compound.
    assert geometric == -1.0

    report = run_historical(captured, history(), years_to_simulate=1, historical_window_stop_year=2000)
    actual = report.historical_insights["Market Statistics"]
    assert (actual["First Year"], actual["Last Year"], actual["Observations"]) == (2000, 2000, 1)
    assert actual["Rows"]["Stocks"] == (pytest.approx(0.10), pytest.approx(0.10), None)
    html = risk_report._render_historical_insights(report)
    assert "<tr><td>Stocks</td><td>10.00%</td><td>10.00%</td><td>N/A</td></tr>" in html
    assert "one observation, so sample standard deviation is unavailable" in html


def test_historical_depletion_rate_divides_by_every_window(captured, history):
    # Starts 2000 to 2008. Only the windows from 2000 (year 1) and those containing 2005 lose everything.
    stocks = (-100, 5, 5, 5, 5, -100, 5, 5, 5, 5)
    report = run_historical(captured, history(stocks), years_to_simulate=2)
    stats = report.failure_statistics
    assert (stats["Scenario Count"], stats["Portfolio Depleted Count"], stats["Portfolio Survived Count"]) == (9, 3, 6)
    assert stats["Simulated Shortfall Rate"] == pytest.approx(100 * 3 / 9)
    assert stats["Portfolio Survival Rate"] == pytest.approx(100 * 6 / 9)
    # Depletion years are plan years: 2000 and 2005 deplete in 2027, 2004 in 2028.
    assert (stats["Earliest Portfolio Depletion Year"], stats["Latest Portfolio Depletion Year"]) == (2027, 2028)
    offsets = {}
    for row in report.historical_insights["Worst Retirement Years"]:
        offsets[row["Retirement Start Year"]] = row["Depletion Offset"]
    assert (offsets[2000], offsets[2005], offsets[2004]) == (1, 1, 2)
    html = risk_report._render_failure_statistics(report)
    assert "<th>Historical Windows</th><td>9</td>" in html and "<th>Portfolio Depletion Rate</th><td>33%</td>" in html


@pytest.mark.parametrize("num_sims", [40, MONTE_CARLO_DEPLETION_RUNS, 400])
def test_monte_carlo_depletion_rate_divides_by_the_selected_simulations(captured, num_sims):
    # Volatile stocks and a 150 yearly withdrawal from 1,000 deplete some, but not all, paths.
    selection = make_market_period_selection(equities=5.0, standard_deviations=dict(equities=20.0))
    config = make_simulation(years_to_simulate=8, num_sims=num_sims, market_period_selection=selection)
    expenses = DynamicExpenses()
    expenses.add_expense(start_year=2027, cost=150)
    inputs = (make_portfolio(equity_post=1_000), make_portfolio(), make_person(age=70, retire_age=65), make_person(), expenses)
    mod.run_sim_monte_carlo_risk_report(*inputs, config)
    report = captured.pop()

    wanted = max(num_sims, MONTE_CARLO_DEPLETION_RUNS)
    paths = run_pipeline(*inputs, replace(config, results_mode="risk_analysis", risk_analysis_mode="monte_carlo",
                                          num_sims=wanted), balances_only=True)["core"]["total_assets"]
    depleted = [bool(np.any(path[1:] <= 0.0)) for path in paths]
    selected, standard = sum(depleted[:num_sims]), sum(depleted[:MONTE_CARLO_DEPLETION_RUNS])
    assert 0 < selected < num_sims
    assert report.failure_statistics["Scenario Count"] == num_sims
    assert report.failure_statistics["Portfolio Depleted Count"] == selected
    assert report.failure_statistics["Simulated Shortfall Rate"] == pytest.approx(100 * selected / num_sims)

    if num_sims == MONTE_CARLO_DEPLETION_RUNS:
        assert "Standard Simulation Count" not in report.analysis_summary
    else:
        assert report.analysis_summary["Standard Simulation Count"] == MONTE_CARLO_DEPLETION_RUNS
        assert report.analysis_summary["Standard Portfolio Depletion Rate"] == pytest.approx(
            100 * standard / MONTE_CARLO_DEPLETION_RUNS)


def test_monte_carlo_market_table_shows_the_sampled_assumptions(captured):
    selection = make_market_period_selection(equities=6.0, bonds=3.0, cash=1.0, inflation=2.5, arithmetic_means=dict(equities=7.5),
                                             standard_deviations=dict(equities=16.25, bonds=4.0))
    config = make_simulation(years_to_simulate=2, num_sims=5, market_period_selection=selection, inflation_delta=0.005)
    mod.run_sim_monte_carlo_risk_report(make_portfolio(equity_post=1_000), make_portfolio(), make_person(), make_person(),
                                        DynamicExpenses(), config)
    html = risk_report._render_monte_carlo_insights(captured.pop())
    # Sampling uses the arithmetic mean (7.50%), not the geometric mean (6.00%).
    assert "<tr><td>Stocks</td><td>7.50%</td><td>16.25%</td></tr>" in html
    assert "<tr><td>Bonds</td><td>3.00%</td><td>4.00%</td></tr>" in html
    assert "<tr><td>Cash</td><td>1.00%</td><td>0.00%</td></tr>" in html
    assert "Historical market data covering 2001&ndash;2025 (25 years)." in html
    assert "Constant annual inflation: 3.00%." in html
    assert "(inflation +0.50)" in html
