"""Dollar oracles for WARPSimLab's documented planning-grade tax model.

Constants below deliberately stand apart from production tax functions/tables.
These are simulator regression expectations, not a claim of full tax-law fidelity.
"""

import numpy as np
import pytest
from tests.architectural_helpers import make_market_period_selection


# 2027 Single values (Rev. Proc. 2026-35) at 0% inflation: deduction 16,600 plus the 2,100 additional deduction for
# age 65 or older, ordinary bands 12,800 / 52,025 / 109,125 / 208,325 / 264,550 / 661,375, qualified dividend 0% band
# to 51,050 and 15% band to 563,200. The husband is 66 in the checked year, so his deduction is 18,700.
@pytest.mark.parametrize("pension,dividend,federal,qualified", [
    # Unused ordinary deduction shelters dividends before the 0% band.
    (0, 70_000, 0, (70_000 - 18_700 - 51_050) * .15),
    # Ordinary taxable income 41,300 leaves 9,750 of the 0% dividend band.
    (60_000, 10_000, 1_280 + 28_500 * .12, (10_000 - 9_750) * .15),
    # Ordinary taxable income 581,300 is above the top qualified-dividend threshold.
    (600_000, 20_000,
     1_280 + 4_707 + 12_562 + 23_808 + 17_992 + 316_750 * .35, 20_000 * .20),
])
def test_dividend_stacking_state_tax_and_cash_deposit_have_independent_dollar_oracles(
    run_financial_case, pension, dividend, federal, qualified,
):
    # A 2% total equity return equals the dividend yield: price return is zero.
    starting_equity = dividend / .02
    result = run_financial_case(
        husband=dict(age=65, retire_age=65, pension=pension, pension_age=65),
        h_assets=dict(equity_post=starting_equity), market_period_selection=make_market_period_selection(equities=2.0), 
        post_tax_equity_dividend_yield=.02, calculate_income_taxes=True,
        calculate_state_taxes=True, state_of_residence="IN",
    )
    # R6 Indiana: 2.9% of federal AGI (pension plus dividends) after the 1,000 Single exemption, anchor 1.
    state_tax = (pension + dividend - 1_000) * .029
    total_tax = federal + qualified + state_tax
    assert result["qualified_equity_distributions"][0, 1] == pytest.approx(dividend, rel=0, abs=1e-7)
    assert result["federal_ordinary_tax"][0, 1] == pytest.approx(federal, rel=0, abs=1e-7)
    assert result["federal_qualified_dividend_tax"][0, 1] == pytest.approx(qualified, rel=0, abs=1e-7)
    assert result["state_income_tax"][0, 1] == pytest.approx(state_tax, rel=0, abs=1e-7)
    assert result["taxes"][0, 1] == pytest.approx(total_tax, rel=0, abs=1e-7)
    assert result["magi"][0, 1] == pytest.approx(pension + dividend, rel=0, abs=1e-7)
    assert result["net_income"][0, 1] == pytest.approx(pension + dividend - total_tax, rel=0, abs=1e-7)
    assert result["post_tax_assets"][0, 1] == pytest.approx(starting_equity + pension + dividend - total_tax, rel=0, abs=1e-7)
    assert result["payroll_tax"][0, 1] == 0


# Tax due exactly at each upper taxable-income boundary of the published 2027 schedules, independently summed.
# Only the husband (66 in the checked year) is 65 or older, so one additional deduction applies: 16,600 + 2,100
# single and 33,200 + 1,700 joint (the default spouse is 40).
@pytest.mark.parametrize("status,deduction,boundary,tax_at_boundary,rate_below,rate_above", [
    ("Single", 18_700, 109_125, 18_549, .22, .24),
    ("Single", 18_700, 208_325, 42_357, .24, .32),
    ("Single", 18_700, 264_550, 60_349, .32, .35),
    ("Single", 18_700, 661_375, 199_237.75, .35, .37),
    ("Married filing jointly", 34_900, 218_250, 37_098, .22, .24),
    ("Married filing jointly", 34_900, 416_650, 84_714, .24, .32),
    ("Married filing jointly", 34_900, 529_100, 120_698, .32, .35),
    ("Married filing jointly", 34_900, 793_650, 213_290.5, .35, .37),
])
@pytest.mark.parametrize("offset", [0, .01], ids=["at-boundary", "one-cent-over"])
def test_conversion_crosses_high_federal_brackets_without_creating_spendable_cash(
    run_financial_case, status, deduction, boundary, tax_at_boundary, rate_below, rate_above, offset,
):
    ordinary = deduction + boundary + offset
    pension = ordinary - 1_000
    federal = tax_at_boundary + offset * rate_above
    result = run_financial_case(
        husband=dict(age=65, retire_age=65, pension=pension, pension_age=65),
        h_assets=dict(cash_pre=1_000), second_person_enabled=status != "Single",
        tax_filing_status=status, calculate_income_taxes=True,
        roth_flows=[dict(name="Bracket crossing", owner="husband", enabled=True, type="roth_conversion", amount=1_000,
                         start_age=66, end_age=66, inflation_adjustment_pct=0)],
    )
    assert result["federal_ordinary_tax"][0, 1] == pytest.approx(federal, rel=0, abs=1e-7)
    assert result["tax_bracket"][0, 1] == (rate_above if offset else rate_below)
    assert result["magi"][0, 1] == pytest.approx(ordinary, rel=0, abs=1e-7)
    assert result["gross_income"][0, 1] == pytest.approx(pension, rel=0, abs=1e-7)
    assert result["pre_tax_assets"][0, 1] == 0
    assert result["roth_assets"][0, 1] == 1_000
    assert result["post_tax_assets"][0, 1] == pytest.approx(pension - federal, rel=0, abs=1e-7)
    assert result["total_assets"][0, 1] == pytest.approx(1_000 + pension - federal, rel=0, abs=1e-7)


# Joint 2027 deduction 33,200 plus 1,700 for each spouse 65 or older in the checked year (ages advance one year).
# 60,000 of pension: 25,600 at 10% then 12%.
@pytest.mark.parametrize("husband_age,wife_age,federal", [
    (63, 63, 2_560 + (60_000 - 33_200 - 25_600) * .12),
    (64, 40, (60_000 - 34_900) * .10),
    (40, 64, (60_000 - 34_900) * .10),
    (64, 64, (60_000 - 36_600) * .10),
], ids=["both-64", "husband-65", "wife-65", "both-65"])
def test_joint_additional_deduction_counts_each_spouse_from_age_65(run_financial_case, husband_age, wife_age, federal):
    result = run_financial_case(
        husband=dict(age=husband_age, retire_age=husband_age, pension=60_000, pension_age=husband_age),
        wife=dict(age=wife_age, retire_age=wife_age), second_person_enabled=True,
        tax_filing_status="Married filing jointly", calculate_income_taxes=True,
    )
    assert not result["filing_status_single"][0, 1]
    assert result["federal_ordinary_tax"][0, 1] == pytest.approx(federal, rel=0, abs=1e-7)
    assert result["post_tax_assets"][0, 1] == pytest.approx(60_000 - federal, rel=0, abs=1e-7)


@pytest.mark.parametrize("deceased", ["husband", "wife"])
@pytest.mark.parametrize("dollar_mode", ["nominal", "real"])
def test_survivor_progressive_state_brackets_change_after_death_year_with_inflation(
    run_financial_case, deceased, dollar_mode,
):
    survivor = "wife" if deceased == "husband" else "husband"
    people = {deceased: dict(age=70, modeled_death_age=72),
              survivor: dict(age=70, pension=60_000, pension_age=70)}
    result = run_financial_case(
        **people, years_to_simulate=3, market_period_selection=make_market_period_selection(inflation=10.0), inflation_mode=dollar_mode,
        second_person_enabled=True, tax_filing_status="Married filing jointly",
        calculate_income_taxes=False, calculate_state_taxes=True, state_of_residence="KS",
    )
    # R6 Kansas (schema 1 Alabama brackets no longer exist and R6 Alabama excludes the pension). State dollars scale by
    # the 2026-to-2027 anchor 1 / 1.1 times path inflation: 1, 1.1 and 1.21 in the three years. The final joint year
    # keeps both filers. Joint: standard 8,240 + 700 per senior and exemption 18,320, all below the 46,000 bracket.
    # Single: standard 3,605 + 850 and exemption 9,160 with the 23,000 bracket. The pension has no COLA.
    joint_allowance = 8_240 + 2 * 700 + 18_320
    single_allowance = 3_605 + 850 + 9_160
    single_taxable = 60_000 - single_allowance * 1.21
    state = np.array([0, (60_000 - joint_allowance) * .052, (60_000 - joint_allowance * 1.1) * .052,
                      23_000 * 1.21 * .052 + (single_taxable - 23_000 * 1.21) * .0558])
    factors = np.array([1, 1.1, 1.21, 1.331]) if dollar_mode == "real" else np.ones(4)
    income = np.array([0, 60_000, 60_000, 60_000])
    assert result["filing_status_single"][0].tolist() == [False, False, False, True]
    assert result["state_income_tax"][0] == pytest.approx(state / factors, rel=0, abs=1e-7)
    assert result["federal_ordinary_tax"][0] == pytest.approx(np.zeros(4), rel=0, abs=1e-7)
    assert result["total_assets"][0] == pytest.approx(np.cumsum(income - state) / factors, rel=0, abs=1e-7)
    assert result[f"net_income_{deceased}"][0] == pytest.approx(np.zeros(4), rel=0, abs=1e-7)


def test_survivor_additional_medicare_threshold_uses_hsa_adjusted_wages(run_financial_case):
    result = run_financial_case(
        husband=dict(age=40, modeled_death_age=42),
        wife=dict(age=40, retire_age=65, income=225_000, annual_hsa_contribution=5_000),
        second_person_enabled=True, tax_filing_status="Married filing jointly",
        calculate_payroll_taxes=True, years_to_simulate=3,
    )
    # HSA salary reduction gives 220,000 payroll wages. The 2027 192,300 wage
    # base is per worker; Additional Medicare switches from 250k to 200k.
    payroll = np.array([0, 192_300 * .062 + 220_000 * .0145,
                        192_300 * .062 + 220_000 * .0145,
                        192_300 * .062 + 220_000 * .0145 + 20_000 * .009])
    assert result["additional_medicare_tax"][0] == pytest.approx([0, 0, 0, 180], rel=0, abs=1e-7)
    assert result["payroll_tax"][0] == pytest.approx(payroll, rel=0, abs=1e-7)
    assert result["hsa_assets"][0] == pytest.approx([0, 5_000, 10_000, 15_000], rel=0, abs=1e-7)
    assert result["magi"][0] == pytest.approx([0, 220_000, 220_000, 220_000], rel=0, abs=1e-7)
    assert result["post_tax_assets"][0] == pytest.approx(np.cumsum([0, 220_000, 220_000, 220_000]) - np.cumsum(payroll), rel=0, abs=1e-7)
    assert result["total_assets"][0] == pytest.approx(np.cumsum([0, 225_000, 225_000, 225_000]) - np.cumsum(payroll), rel=0, abs=1e-7)
