"""HSA/IRMAA cliffs and final-year asset accounting with nonzero market flows."""

import numpy as np
import pytest
from tests.architectural_helpers import make_market_period_selection


@pytest.mark.parametrize("taxable,irmaa", [(111_999.99, 0), (112_000.01, 1_189.92)])
def test_hsa_qualified_split_controls_tax_and_two_year_irmaa_cliff(run_financial_case, taxable, irmaa):
    # Qualified spending is excluded from MAGI. The rest uses taxable HSA cash, and the CF-01 closure draws more
    # taxable HSA cash to pay the tax, so final MAGI = nonqualified spending + federal tax. Choose the spending
    # that puts final MAGI one cent either side of the 2027 Single tier 1 IRMAA threshold of 112,000 (0% inflation
    # leaves it unadjusted); tier 1 is 12 * (209.40 * 0.4 + 15.40).
    # 2027 model: taxable ordinary income = MAGI - 18,700 (16,600 plus 2,100 at age 66), in the 22% band above
    # 52,025, where the closure's constant marginal rate is solved exactly.
    federal = 1_280 + (52_025 - 12_800) * .12 + (taxable - 18_700 - 52_025) * .22
    qualified = 8_000
    nonqualified = taxable - federal
    result = run_financial_case(
        husband=dict(age=65, retire_age=65), h_assets=dict(hsa_cash=200_000),
        years_to_simulate=3, calculate_income_taxes=True, irmaa_enabled=True,
        historical_magi=dict(two_years_prior=0, one_year_prior=0),
        expenses=[dict(start_year=2027, end_year=2027, cost=qualified, is_hsa_eligible=True),
                  dict(start_year=2027, end_year=2027, cost=nonqualified)],
    )
    closing = 200_000 - qualified - taxable
    assert result["hsa_qualified_withdrawals"][0] == pytest.approx([0, qualified, 0, 0], rel=0, abs=1e-7)
    assert result["hsa_taxable_withdrawals"][0] == pytest.approx([0, taxable, 0, irmaa], rel=0, abs=1e-6)
    assert result["federal_ordinary_tax"][0] == pytest.approx([0, federal, 0, 0], rel=0, abs=1e-6)
    assert result["final_tax_delta_deducted"][0] == pytest.approx([0, federal, 0, 0], rel=0, abs=1e-6)
    assert result["final_tax_delta_uncovered"][0] == pytest.approx([0, 0, 0, 0], rel=0, abs=0)
    assert result["funding_gap"][0] == pytest.approx([0, 0, 0, 0], rel=0, abs=0)
    assert result["magi"][0] == pytest.approx([0, taxable, 0, irmaa], rel=0, abs=1e-6)
    assert result["irmaa_lookback_magi"][0, 3] == pytest.approx(taxable, rel=0, abs=1e-6)
    assert result["irmaa"][0] == pytest.approx([0, 0, 0, irmaa], rel=0, abs=1e-7)
    assert result["hsa_assets"][0] == pytest.approx([200_000, closing, closing, closing - irmaa], rel=0, abs=1e-6)


@pytest.mark.parametrize("annual_return,post,other,estate,fee,interest", [
    (.10, 7_789, 1_089, 1_100, 44, 89),
    (-.20, 7_492, 792, 800, 32, 0),
])
@pytest.mark.parametrize("dollar_mode", ["nominal", "real"])
def test_terminal_year_freezes_all_buckets_before_returns_fees_and_scheduled_flows(
    run_financial_case, annual_return, post, other, estate, fee, interest, dollar_mode,
):
    result = run_financial_case(
        husband=dict(age=60, retire_age=60, modeled_death_age=62, pension=10_000,
                     pension_age=60, medicare_start_age=60, medicare_annual_cost=1_000),
        h_assets=dict(cash_post=1_000, cash_pre=1_000, cash_roth=1_000,
                      hsa_cash=1_000, real_estate=1_000),
        years_to_simulate=4, inflation_mode=dollar_mode,
        market_period_selection=make_market_period_selection(cash=annual_return * 100.0, real_estate=annual_return * 100.0, inflation=10.0),
        include_realestate=True, use_fund_expenses=True, fund_expense=.01,
        expenses=[dict(start_year=2027, cost=2_000)],
        roth_flows=[dict(name="Not after death", owner="husband", enabled=True,
                         type="roth_conversion", amount=500, start_age=62, end_age=62,
                         inflation_adjustment_pct=0)],
    )
    # The death snapshot carries the preceding balance forward without another year of inflation.
    factors = np.array([1, 1.1, 1.1]) if dollar_mode == "real" else np.ones(3)
    # First year: each opening 1,000 earns the return and then pays the 1% fee, e.g. 1,000 * 1.10 * .99 = 1,089. Only
    # then does the year-end surplus 10,000 pension - 2,200 expense - 1,100 Medicare = 6,700 reach taxable cash, so it
    # earns no return and pays no fee. The taxable interest of 100 is reported less its 11 fee and is
    # already in the 1,089. A loss reports no interest.
    # Fees cover the four investment buckets after returns, excluding RE: 4 * 1,100 * .01 = 44.
    for key, expected in [("post_tax_assets", post), ("pre_tax_assets", other),
                          ("roth_assets", other), ("hsa_assets", other), ("real_estate", estate)]:
        assert result[key][0] == pytest.approx(np.array([1_000, expected, expected]) / factors, rel=0, abs=1e-7), key
    total = post + 3 * other + estate
    assert result["total_assets"][0] == pytest.approx(np.array([5_000, total, total]) / factors, rel=0, abs=1e-7)
    assert result["gross_income"][0] == pytest.approx(np.array([0, 10_000 + interest, 0]) / factors, rel=0, abs=1e-7)
    assert result["medicare_cost"][0] == pytest.approx(np.array([0, 1_100, 0]) / factors, rel=0, abs=1e-7)
    assert result["expense_amt"][0] == pytest.approx(np.array([0, 2_200, 0]) / factors, rel=0, abs=1e-7)
    assert result["fund_expenses"][0] == pytest.approx(np.array([0, fee, 0]) / factors, rel=0, abs=1e-7)
    assert result["roth_conversions"][0] == pytest.approx([0, 0, 0], rel=0, abs=1e-7)
    assert result["terminal_year"].tolist() == [2028]
    assert result["year"].tolist() == [[2026, 2027, 2028]]


@pytest.mark.parametrize("premium,remaining_roth,roth_spent,gap", [
    (4_031, 49_858.08, 141.92, 0),
    (70_000, 0, 50_000, 16_110.92),
])
def test_retirement_conversion_tax_funding_competes_with_medicare_and_irmaa(
    run_financial_case, premium, remaining_roth, roth_spent, gap,
):
    result = run_financial_case(
        husband=dict(age=65, retire_age=65, medicare_annual_cost=premium),
        h_assets=dict(cash_pre=50_000, cash_post=10_000),
        always_use_expense_mode=False, retirement_withdraw_mode="Off",
        calculate_income_taxes=True, calculate_state_taxes=True, state_of_residence="IN",
        irmaa_enabled=True, historical_magi=dict(two_years_prior=120_000, one_year_prior=0),
        roth_flows=[dict(name="Conversion with health costs", owner="husband", enabled=True,
                         type="roth_conversion", amount=50_000, start_age=66, end_age=66,
                         inflation_adjustment_pct=0)],
    )
    # 2027 values, 0% inflation. The 120,000 lookback is Single tier 1 (over 112,000):
    # IRMAA 12 * (209.40 * 0.4 + 15.40) = 1,189.92.
    # Conversion: 50k - 18,700 deduction (16,600 plus 2,100 at age 66); federal 1,280 + 18,500*.12 = 3,500,
    # R6 Indiana state (50k - 1,000 exemption) * 2.9% = 1,421. Neither Roth nor taxable cash
    # withdrawals add MAGI.
    # Health costs draw first. In the affordable case, 4,779.08 taxable cash
    # remains for 4,921 tax; the remaining 141.92 tax comes from Roth. (Before C1 the premium was 3,252 against a
    # 2,200 Colorado tax; it rises by the 779 tax difference to keep the same partial Roth funding.)
    # At 70k premium all 60k assets deplete, leaving 11,189.92 health costs
    # plus the 4,921 tax unpaid.
    assert result["medicare_cost"][0, 1] == premium
    assert result["irmaa"][0, 1] == pytest.approx(1_189.92, rel=0, abs=1e-7)
    assert result["federal_ordinary_tax"][0, 1] == pytest.approx(3_500, rel=0, abs=1e-9)
    assert result["state_income_tax"][0, 1] == pytest.approx((50_000 - 1_000) * .029, rel=0, abs=1e-9)
    assert result["magi"][0, 1] == 50_000
    assert result["roth_withdrawals"][0, 1] == pytest.approx(roth_spent, rel=0, abs=1e-7)
    assert result["roth_assets"][0, 1] == pytest.approx(remaining_roth, rel=0, abs=1e-7)
    assert result["pre_tax_assets"][0, 1] == 0
    assert result["post_tax_assets"][0, 1] == 0
    assert result["funding_gap"][0, 1] == pytest.approx(gap, rel=0, abs=1e-7)
    assert result["total_assets"][0, 1] == pytest.approx(remaining_roth, rel=0, abs=1e-7)
