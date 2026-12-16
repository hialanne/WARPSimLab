"""CF-02: a delayed Percentage + Inflation first withdrawal keeps one year of inflation, through the real pipeline.

The retiree withdraws 4% of a 1,000,000 taxable cash portfolio from simulation year 3 (age 63). Returns, taxes and fees
are zero, so the portfolio is unchanged when the base is captured. Inflation accumulated in years 1 and 2 is removed,
so the first withdrawal is 40,000 times that year's inflation alone, and later withdrawals index from it. The approved
pre-CF-02 rule would have withdrawn 40,000 times all three years of inflation.
"""

import numpy as np
import pytest

from src.warpsimlab.sim.engines import monteCarloEngine
from tests.architectural_helpers import make_market_period_selection


def delayed_retiree(**settings):
    return dict(husband=dict(age=60, retire_age=63), h_assets=dict(cash_post=1_000_000), years_to_simulate=4,
                always_use_expense_mode=False, retirement_withdraw_mode="Percentage + Inflation",
                retirement_withdraw_pct=4.0, **settings)


@pytest.mark.parametrize("dollar_mode", ["nominal", "real"])
def test_delayed_first_withdrawal_keeps_one_year_of_constant_inflation(run_financial_case, dollar_mode):
    result = run_financial_case(**delayed_retiree(market_period_selection=make_market_period_selection(inflation=10.0),
                                                  inflation_mode=dollar_mode))
    # Year 3: 40,000 * 1.1 = 44,000 (not 40,000 * 1.1 ** 3 = 53,240); year 4: 44,000 * 1.1 = 48,400.
    withdrawals = np.array([0, 0, 0, 44_000, 48_400])
    assets = 1_000_000 - np.cumsum(withdrawals)
    factors = 1.1 ** np.arange(5) if dollar_mode == "real" else np.ones(5)
    assert result["breakdown_by_class"]["withdrawal"][0] == pytest.approx(withdrawals / factors, rel=1e-12, abs=1e-9)
    assert result["gross_income"][0] == pytest.approx(withdrawals / factors, rel=1e-12, abs=1e-9)
    assert result["post_tax_assets"][0] == pytest.approx(assets / factors, rel=1e-12, abs=1e-9)
    assert result["total_assets"][0] == pytest.approx(assets / factors, rel=1e-12, abs=1e-9)


def test_delayed_first_withdrawal_removes_each_historical_window_own_prior_inflation(run_financial_case, monkeypatch):
    years = np.array([2010, 2011, 2012, 2013, 2014])
    monkeypatch.setattr(monteCarloEngine, "load_historical_asset_returns_json", lambda filename: {
        "years": years, "eq": np.zeros(5), "bd": np.zeros(5), "cs": np.zeros(5), "re": np.zeros(5)})
    monkeypatch.setattr(monteCarloEngine, "load_historical_inflation_json", lambda filename: {
        "years": years, "inflation": np.array([0.10, 0.20, -0.05, 0.03, 0.08])})
    # The configured 99% constant inflation must not enter either window's withdrawals.
    result = run_financial_case(**delayed_retiree(
        market_period_selection=make_market_period_selection(inflation=99.0), results_mode="risk_analysis",
        risk_analysis_mode="historical_windows", historical_asset_returns_file="returns.json",
        historical_inflation_file="inflation.json"))
    assert result["historical_window_start_year"].tolist() == [2010, 2011]
    # Window 2010 inflation 10%, 20%, -5%, 3%: year 3 keeps only -5%, year 4 adds 3%.
    # Window 2011 inflation 20%, -5%, 3%, 8%: year 3 keeps only 3%, year 4 adds 8%.
    withdrawals = np.array([[0, 0, 0, 38_000, 39_140], [0, 0, 0, 41_200, 44_496]])
    assert result["breakdown_by_class"]["withdrawal"] == pytest.approx(withdrawals, rel=1e-12, abs=1e-9)
    assert result["post_tax_assets"] == pytest.approx(1_000_000 - np.cumsum(withdrawals, axis=1), rel=1e-12, abs=1e-9)
