"""Real-core interactions of the 2027 federal, QCD and Medicare parameters, with independently calculated dollars.

Published 2027 inputs: Single deduction 16,600 plus 2,100 for a filer age 65 or older, 10% band 12,800, 12% band to
52,025 (Rev. Proc. 2026-35); QCD limit 114,000 (Notice 2026-66); CMS Part B 209.40 and Part D surcharges. Returns are
zero throughout.
"""

import numpy as np
import pytest

from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
from src.warpsimlab.dataClasses.person import Person
from src.warpsimlab.dataClasses.portfolio import Portfolio
from src.warpsimlab.sim.engines import monteCarloEngine
from src.warpsimlab.sim.run_sim_core import simulate_yearly_portfolios
from tests.architectural_helpers import make_market_period_selection, make_simulation


@pytest.mark.parametrize("inflation", [0.0, 0.03])
def test_qcd_limit_rmd_federal_state_tax_and_irmaa_reconcile_in_one_year(run_financial_case, inflation):
    settings = make_simulation().qcd_settings
    settings["husband"].update(enabled=True, mode="Percent of RMD", percent=100)
    result = run_financial_case(
        husband=dict(age=74, retire_age=65, medicare_annual_cost=2_000), h_assets=dict(cash_pre=3_690_000),
        start_year=2027, market_period_selection=make_market_period_selection(inflation=inflation * 100.0),
        include_rmd=True, qcd_settings=settings, calculate_income_taxes=True, calculate_state_taxes=True,
        state_of_residence="IN", irmaa_enabled=True, historical_magi=dict(two_years_prior=160_000, one_year_prior=0),
    )
    # Simulation year 1 is 2028: one year of modeled inflation from the 2027 base values.
    factor = 1.0 + inflation
    # Age 75 RMD: 3,690,000 / 24.6. The whole RMD is directed to charity, capped at the inflated 114,000 limit.
    rmd = 150_000.0
    qcd = 114_000.0 * factor
    taxable_rmd = rmd - qcd
    # The QCD is excluded from income; the taxable remainder sits in the 12% band. At 75 the Single filer's deduction
    # is 16,600 + 2,100 = 18,700, so the 10% band ends at 31,500 of income.
    assert 12_800.0 * factor < taxable_rmd - 18_700.0 * factor <= 52_025.0 * factor
    federal = 1_280.0 * factor + (taxable_rmd - 31_500.0 * factor) * 0.12
    # R6 Indiana: 2.9% of federal AGI after the 1,000 Single exemption, scaled like every state dollar.
    state = (taxable_rmd - 1_000.0 * factor) * 0.029
    # Lookback 160,000 is Single tier 2 (over 141,000 through 177,000, also after rounding the inflated thresholds).
    irmaa = 12 * (209.40 * 1.0 + 39.70) * factor
    medicare = 2_000.0 * factor
    expected = {
        "rmd_husband": rmd, "qcd_husband": qcd, "qcd_rmd_offset_husband": qcd, "taxable_rmd_husband": taxable_rmd,
        "magi": taxable_rmd, "federal_ordinary_tax": federal, "state_income_tax": state, "irmaa": irmaa,
        "medicare_cost": medicare, "pre_tax_assets": 3_690_000.0 - rmd,
        "post_tax_assets": taxable_rmd - federal - state - medicare - irmaa,
        "funding_gap": 0.0,
    }
    for key, value in expected.items():
        assert result[key][0, 1] == pytest.approx(value, rel=0, abs=1e-7), key
    assert result["irmaa_level"][0, 1] == 2
    assert result["total_assets"][0, 1] == pytest.approx(3_690_000.0 - qcd - federal - state - medicare - irmaa,
                                                        rel=0, abs=1e-7)


def test_historical_windows_apply_their_own_inflation_to_federal_tax_and_irmaa_tiers(scenario_builders, monkeypatch):
    years = np.array([2010, 2011, 2012])
    monkeypatch.setattr(monteCarloEngine, "load_historical_asset_returns_json", lambda filename: {
        "years": years, "eq": np.zeros(3), "bd": np.zeros(3), "cs": np.zeros(3), "re": np.zeros(3)})
    monkeypatch.setattr(monteCarloEngine, "load_historical_inflation_json", lambda filename: {
        "years": years, "inflation": np.array([0.10, 0.20, 0.0])})
    # Starting in the 2027 base year, the configured constant inflation does not enter the start-year anchor.
    config = scenario_builders.make_config(
        start_year=2027, years_to_simulate=2, results_mode="risk_analysis", risk_analysis_mode="historical_windows",
        historical_asset_returns_file="returns.json", historical_inflation_file="inflation.json",
        market_period_selection=make_market_period_selection(inflation=99.0), calculate_income_taxes=True,
        irmaa_enabled=True, historical_magi=dict(two_years_prior=160_000, one_year_prior=0))
    person_values = dict(age=70, retire_age=65, income=0, ss=0, ss_age=70, pension=50_000, pension_age=65, annuity=0,
                         annuity_age=65)
    portfolio_values = dict(equity_pre=0, equity_post=0, bond_pre=0, bond_post=0, cash_pre=0, cash_post=50_000,
                            real_estate=0)
    result = simulate_yearly_portfolios(Portfolio(**portfolio_values), Portfolio(**portfolio_values),
                                        Person(**person_values), Person(**person_values), DynamicExpenses(), config,
                                        num_sims=config.num_sims)
    assert result["historical_window_start_year"].tolist() == [2010, 2011]
    factors = np.array([[1.0, 1.10, 1.32], [1.0, 1.20, 1.20]])
    # The fixed 50,000 pension stays in the 12% band as the window inflates the deduction and brackets. The Single
    # filer is over 65, so the 10% band ends at 16,600 + 2,100 + 12,800 = 31,500 before inflation.
    federal = 1_280.0 * factors[:, 1:] + (50_000.0 - 31_500.0 * factors[:, 1:]) * 0.12
    np.testing.assert_allclose(result["federal_ordinary_tax"][:, 1:], federal, rtol=0, atol=1e-7)
    # 2028 thresholds: window 2010 (x1.1) 123,000 / 155,000 / 195,000 puts 160,000 in tier 2; window 2011 (x1.2)
    # 134,000 / 169,000 puts it in tier 1. Surcharges inflate along the same window paths.
    assert result["irmaa_level"][:, 1].tolist() == [2, 1]
    np.testing.assert_allclose(result["irmaa"][:, 1], [2_989.20 * 1.1, 1_189.92 * 1.2], rtol=0, atol=1e-7)
