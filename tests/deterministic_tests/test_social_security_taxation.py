"""Federal Social Security benefit taxation through the real pipeline, with independent dollar oracles.

2027 Single values at 0% inflation (start 2026): standard deduction 16,600 plus 2,100 for a filer age 65 or older
(18,700 for the 66-year-old retirees below); ordinary bands 10% to 12,800, 12% to
52,025 and 22% to 109,125 of taxable income; qualified dividend 0% band to 51,050. Provisional income is ordinary
income excluding benefits, plus qualified distributions, tax-exempt interest and half the gross benefits. Taxable
benefits follow IRS Publication 915 with fixed nominal thresholds (Single 25,000 / 34,000, joint 32,000 / 44,000).
Federal AGI is federal ordinary income plus qualified distributions; MAGI adds tax-exempt interest, which the core
does not model.
"""

import numpy as np
import pytest

from tests.architectural_helpers import make_market_period_selection
from tests.invariant_helpers import reference_taxable_social_security
from tests.legacy_financial_data import legacy_full_social_security_inclusion


def retiree(**values):
    person = dict(age=65, retire_age=65, ss_age=65)
    person.update(values)
    return person


def withdrawal_mode(**settings):
    values = dict(always_use_expense_mode=False, retirement_withdraw_mode="Fixed Dollar Amount",
                  retirement_withdraw_dollars=1_000.0, sim_initial_allocation_mode="dont-rebalance")
    values.update(settings)
    return values


def conversion(amount):
    return [dict(name="Conversion", owner="husband", enabled=True, type="roth_conversion", amount=amount,
                 start_age=66, end_age=66, inflation_adjustment_pct=0)]


@pytest.mark.parametrize("income_taxes", [True, False], ids=["federal-on", "federal-off"])
def test_expense_mode_taxes_only_the_taxable_portion_of_benefits(run_financial_case, income_taxes):
    # Pension 18,000 and benefits 24,000: provisional income 30,000, taxable SS 0.5 * 5,000 = 2,500, federal
    # ordinary income and AGI 20,500, taxable income 1,800 and tax 180. AGI and MAGI do not depend on the tax flag.
    result = run_financial_case(husband=retiree(ss=24_000.0, pension=18_000.0, pension_age=65),
                                calculate_income_taxes=income_taxes)
    tax = 180.0 if income_taxes else 0.0
    assert result["breakdown_by_class"]["ss"][0, 1] == 24_000.0
    assert result["gross_income"][0, 1] == pytest.approx(42_000.0, rel=0, abs=1e-9)
    assert result["taxable_social_security"][0, 1] == pytest.approx(2_500.0, rel=0, abs=1e-9)
    assert result["federal_agi"][0, 1] == pytest.approx(20_500.0, rel=0, abs=1e-9)
    assert result["magi"][0, 1] == pytest.approx(20_500.0, rel=0, abs=1e-9)
    assert result["federal_ordinary_tax"][0, 1] == pytest.approx(tax, rel=0, abs=1e-9)
    assert result["taxes"][0, 1] == pytest.approx(tax, rel=0, abs=1e-9)
    assert result["taxable_ordinary_income"][0, 1] == pytest.approx(1_800.0 if income_taxes else 0.0, rel=0, abs=1e-9)
    # Gross benefits remain household cash.
    assert result["post_tax_assets"][0, 1] == pytest.approx(42_000.0 - tax, rel=0, abs=1e-9)


@pytest.mark.parametrize("income_taxes", [True, False], ids=["federal-on", "federal-off"])
def test_withdrawal_mode_taxes_only_the_taxable_portion_of_benefits(run_financial_case, income_taxes):
    # Pension 18,000, a 1,000 pre-tax withdrawal and benefits 24,000: provisional income 31,000, taxable SS 3,000,
    # federal ordinary income and AGI 22,000, taxable income 3,300 and tax 330.
    result = run_financial_case(husband=retiree(ss=24_000.0, pension=18_000.0, pension_age=65),
                                h_assets=dict(cash_pre=1_000_000.0), calculate_income_taxes=income_taxes, **withdrawal_mode())
    tax = 330.0 if income_taxes else 0.0
    assert result["breakdown_by_class"]["ss"][0, 1] == 24_000.0
    assert result["pre_tax_withdrawals"][0, 1] == pytest.approx(1_000.0, rel=0, abs=1e-9)
    assert result["gross_income"][0, 1] == pytest.approx(43_000.0, rel=0, abs=1e-9)
    assert result["taxable_social_security"][0, 1] == pytest.approx(3_000.0, rel=0, abs=1e-9)
    assert result["federal_agi"][0, 1] == pytest.approx(22_000.0, rel=0, abs=1e-9)
    assert result["magi"][0, 1] == pytest.approx(22_000.0, rel=0, abs=1e-9)
    assert result["taxes"][0, 1] == pytest.approx(tax, rel=0, abs=1e-9)


def test_maximum_inclusion_with_qualified_dividends_stacked_on_corrected_ordinary_income(run_financial_case):
    # Pension 60,000, benefits 30,000 and 10,000 of dividends (2% yield on 500,000, zero price return): provisional
    # income 85,000 taxes the maximum 0.85 * 30,000 = 25,500. Federal ordinary income 85,500, taxable 66,800:
    # 1,280 + 4,707 + 0.22 * 14,775 = 9,237.50. All dividends lie above the 51,050 0% band: 1,500 at 15%.
    result = run_financial_case(husband=retiree(ss=30_000.0, pension=60_000.0, pension_age=65),
                                h_assets=dict(equity_post=500_000.0), market_period_selection=make_market_period_selection(equities=2.0),
                                post_tax_equity_dividend_yield=0.02, calculate_income_taxes=True)
    assert result["qualified_equity_distributions"][0, 1] == pytest.approx(10_000.0, rel=0, abs=1e-7)
    assert result["taxable_social_security"][0, 1] == pytest.approx(25_500.0, rel=0, abs=1e-7)
    assert result["federal_ordinary_tax"][0, 1] == pytest.approx(9_237.5, rel=0, abs=1e-7)
    assert result["federal_qualified_dividend_tax"][0, 1] == pytest.approx(1_500.0, rel=0, abs=1e-7)
    assert result["federal_agi"][0, 1] == pytest.approx(95_500.0, rel=0, abs=1e-7)
    assert result["magi"][0, 1] == pytest.approx(95_500.0, rel=0, abs=1e-7)


def test_expense_mode_closure_withdrawal_raises_taxable_benefits_and_final_agi(run_financial_case, diagnostic_home):
    # Benefits 20,000 against 40,000 of spending: a 20,000 emergency pre-tax draw. With E of pre-tax income below
    # 24,000, provisional income is E + 10,000, taxable SS 0.5 * E - 7,500 and federal ordinary income 1.5 * E - 7,500,
    # less the 18,700 deduction all taxed at 10%: tax 0.15 * E - 2,620. Every closure dollar therefore costs 0.15, not
    # 0.10: E = 20,000 + tax gives E = 17,380 / 0.85 = 20,447.06, tax 447.06 and taxable SS 2,723.53. A 10% closure
    # would stop at 422.22.
    result = run_financial_case(husband=retiree(ss=20_000.0), h_assets=dict(cash_pre=1_000_000.0), calculate_income_taxes=True,
                                expenses=[dict(start_year=2027, cost=40_000.0)])
    emergency = 17_380.0 / 0.85
    tax = 0.15 * emergency - 2_620.0
    taxable_ss = 0.5 * emergency - 7_500.0
    assert tax == pytest.approx(emergency - 20_000.0, rel=0, abs=1e-9)
    assert result["emergency_pre_tax_used"][0, 1] == pytest.approx(emergency, rel=0, abs=1e-6)
    assert result["taxes"][0, 1] == pytest.approx(tax, rel=0, abs=1e-6)
    assert result["final_tax_delta"][0, 1] == pytest.approx(tax, rel=0, abs=1e-6)
    assert result["final_tax_delta_deducted"][0, 1] == pytest.approx(tax, rel=0, abs=1e-6)
    assert result["final_tax_delta_uncovered"][0, 1] == 0.0
    assert result["funding_gap"][0, 1] == 0.0
    assert result["taxable_social_security"][0, 1] == pytest.approx(taxable_ss, rel=0, abs=1e-6)
    assert result["federal_agi"][0, 1] == pytest.approx(emergency + taxable_ss, rel=0, abs=1e-6)
    assert result["magi"][0, 1] == pytest.approx(emergency + taxable_ss, rel=0, abs=1e-6)
    assert result["gross_income"][0, 1] == pytest.approx(20_000.0 + emergency, rel=0, abs=1e-6)


def test_withdrawal_mode_closure_is_included_in_final_agi_with_benefits_capped(run_financial_case, diagnostic_home):
    # Benefits 6,000, a 1,000 withdrawal and a 100,000 conversion leave 7,000 of cash. Taxable SS is capped at
    # 0.85 * 6,000 = 5,100 for any closure X, so federal ordinary income is 106,100 + X (taxable 87,400 + X, 22%):
    # tax 13,769.50 + 0.22 * X. X = tax - 7,000 gives X = 6,769.50 / 0.78 = 8,678.85.
    result = run_financial_case(husband=retiree(ss=6_000.0), h_assets=dict(cash_pre=1_000_000.0), calculate_income_taxes=True,
                                roth_flows=conversion(100_000.0), **withdrawal_mode())
    closure = 6_769.5 / 0.78
    tax = 13_769.5 + 0.22 * closure
    assert result["breakdown_by_class"]["tax_funding_withdrawal"][0, 1] == pytest.approx(closure, rel=0, abs=1e-6)
    assert result["taxes"][0, 1] == pytest.approx(tax, rel=0, abs=1e-6)
    assert result["final_tax_delta_uncovered"][0, 1] == 0.0
    assert result["funding_gap"][0, 1] == 0.0
    assert result["taxable_social_security"][0, 1] == pytest.approx(5_100.0, rel=0, abs=1e-9)
    assert result["federal_agi"][0, 1] == pytest.approx(101_000.0 + closure + 5_100.0, rel=0, abs=1e-6)
    assert result["magi"][0, 1] == pytest.approx(101_000.0 + closure + 5_100.0, rel=0, abs=1e-6)


def test_filing_status_change_after_a_death_applies_single_thresholds_to_the_survivor(run_financial_case):
    # Benefits 20,000 and 10,000 with the Spouse's 30,000 pension. Jointly: provisional income 45,000 and taxable SS
    # 6,000 + 0.85 * 1,000 = 6,850. The survivor files Single with the 20,000 survivor benefit: provisional income
    # 40,000 and taxable SS 4,500 + 0.85 * 6,000 = 9,600 (only 4,000 under the joint thresholds).
    result = run_financial_case(husband=dict(age=70, retire_age=65, ss=20_000.0, ss_age=67, modeled_death_age=72),
                                wife=dict(age=70, retire_age=65, ss=10_000.0, ss_age=67, pension=30_000.0, pension_age=70),
                                years_to_simulate=3, second_person_enabled=True, tax_filing_status="Married filing jointly",
                                calculate_income_taxes=True)
    gross_ss = result["breakdown_by_class"]["ss"][0]
    single = result["filing_status_single"][0]
    assert single.tolist() == [False, False, False, True]
    assert gross_ss[1] == 30_000.0 and gross_ss[3] == 20_000.0
    assert result["taxable_social_security"][0, 1] == pytest.approx(6_850.0, rel=0, abs=1e-9)
    assert result["taxable_social_security"][0, 3] == pytest.approx(9_600.0, rel=0, abs=1e-9)
    assert result["federal_agi"][0, 3] == pytest.approx(39_600.0, rel=0, abs=1e-9)
    # The death year: joint filing with whatever benefit the household received.
    expected = reference_taxable_social_security(30_000.0 + 0.5 * gross_ss[2], gross_ss[2], single[2])
    assert result["taxable_social_security"][0, 2] == pytest.approx(expected, rel=0, abs=1e-9)


@pytest.mark.parametrize("dollar_mode", ["nominal", "real"])
def test_fixed_nominal_thresholds_and_real_dollar_conversion_of_taxable_benefits_and_agi(run_financial_case, dollar_mode):
    # With 10% inflation benefits receive a COLA but the thresholds stay fixed, so the taxable share rises each year.
    # The pension has no COLA. Real results are the nominal results divided by 1.1 ** year.
    settings = dict(husband=retiree(ss=24_000.0, pension=18_000.0, pension_age=65), years_to_simulate=4,
                    market_period_selection=make_market_period_selection(inflation=10.0), calculate_income_taxes=True)
    nominal = run_financial_case(inflation_mode="nominal", **settings)
    result = run_financial_case(inflation_mode=dollar_mode, **settings)
    gross_ss = nominal["breakdown_by_class"]["ss"][0]
    taxable_ss = nominal["taxable_social_security"][0]
    expected = reference_taxable_social_security(18_000.0 + 0.5 * gross_ss, gross_ss, np.ones(5, dtype=bool))
    np.testing.assert_allclose(taxable_ss, expected, rtol=0, atol=1e-7)
    # Year 0 is the opening state, with no income.
    np.testing.assert_allclose(nominal["federal_agi"][0, 1:], 18_000.0 + taxable_ss[1:], rtol=0, atol=1e-7)
    shares = taxable_ss[1:] / gross_ss[1:]
    assert np.all(np.diff(shares) > 0.0)
    discount = 1.1 ** np.arange(5)
    for key in ("taxable_social_security", "federal_agi", "magi"):
        if dollar_mode == "real":
            np.testing.assert_allclose(result[key][0], nominal[key][0] / discount, rtol=1e-12, atol=1e-9, err_msg=key)
        else:
            np.testing.assert_array_equal(result[key][0], nominal[key][0], err_msg=key)


def test_irmaa_two_year_lookback_uses_magi_with_only_taxable_benefits(run_financial_case):
    # Pension 75,000 and benefits 40,000: provisional income 95,000 taxes 34,000, so MAGI is 109,000, below the
    # 112,000 Single tier 1 threshold. Fully including the gross benefits (the approved pre-4.7.0 treatment) would
    # give 115,000 and tier 1. The year-3 lookback reads year 1.
    settings = dict(husband=retiree(age=66, ss=40_000.0, pension=75_000.0, pension_age=65), years_to_simulate=3,
                    calculate_income_taxes=True, irmaa_enabled=True)
    result = run_financial_case(**settings)
    assert result["magi"][0, 1] == pytest.approx(109_000.0, rel=0, abs=1e-9)
    assert result["irmaa_lookback_magi"][0, 3] == result["magi"][0, 1]
    assert result["irmaa_level"][0, 3] == 0
    assert result["irmaa"][0, 3] == 0.0
    with legacy_full_social_security_inclusion():
        full_inclusion = run_financial_case(**settings)
    assert full_inclusion["irmaa_lookback_magi"][0, 3] == pytest.approx(115_000.0, rel=0, abs=1e-9)
    assert full_inclusion["irmaa_level"][0, 3] == 1
    assert full_inclusion["irmaa"][0, 3] > 0.0
