"""RMD/conversion and mixed-account funding oracles with all engines active.

State tax uses R6 Indiana, still a simple flat state: 2.9% of federal AGI after a fixed 1,000 Single or 2,000 joint
exemption (anchor 1 for these 2026 starts without inflation). Schema 1 Colorado (4.4% of all income), which these
oracles used before C1, is graduated with owner-based retirement exclusions under R6.
"""

IN_RATE = .029

import pytest
from tests.architectural_helpers import make_market_period_selection, make_simulation


@pytest.mark.parametrize("expense_mode", [True, False], ids=["expenses", "retirement"])
@pytest.mark.parametrize("requested,converted,remaining_pre,federal,state", [
    (25_000, 25_000, 500, 730, (26_000 - 1_000) * IN_RATE),
    (30_000, 25_500, 0, 780, (26_500 - 1_000) * IN_RATE),
])
def test_rmd_reserved_before_conversion_and_taxes_paid_from_cash(
    run_financial_case, expense_mode, requested, converted, remaining_pre, federal, state,
):
    # At age 73, 26,500 / 26.5 = 1,000 RMD. Conversions cannot consume it.
    # Ordinary income is RMD + actual conversion; conversion itself supplies no cash.
    # Federal: (ordinary - 18,700) * 10%, at 0% inflation: the 2027 Single deduction 16,600 plus 2,100 at age 73.
    result = run_financial_case(
        husband=dict(age=72, retire_age=65),
        h_assets=dict(cash_pre=26_500, cash_post=10_000), include_rmd=True,
        always_use_expense_mode=expense_mode, calculate_income_taxes=True,
        calculate_state_taxes=True, state_of_residence="IN",
        roth_flows=[dict(name="Conversion after RMD", owner="husband", enabled=True,
                         type="roth_conversion", amount=requested, start_age=73, end_age=73,
                         inflation_adjustment_pct=0)],
    )
    taxes = federal + state
    assert result["rmd_husband"][0, 1] == pytest.approx(1_000, rel=0, abs=1e-7)
    assert result["roth_conversions"][0, 1] == pytest.approx(converted, rel=0, abs=1e-7)
    assert result["pre_tax_assets"][0, 1] == pytest.approx(remaining_pre, rel=0, abs=1e-7)
    assert result["roth_assets"][0, 1] == pytest.approx(converted, rel=0, abs=1e-7)
    assert result["magi"][0, 1] == pytest.approx(1_000 + converted, rel=0, abs=1e-7)
    assert result["federal_ordinary_tax"][0, 1] == pytest.approx(federal, rel=0, abs=1e-7)
    assert result["state_income_tax"][0, 1] == pytest.approx(state, rel=0, abs=1e-7)
    assert result["post_tax_assets"][0, 1] == pytest.approx(11_000 - taxes, rel=0, abs=1e-7)
    assert result["total_assets"][0, 1] == pytest.approx(36_500 - taxes, rel=0, abs=1e-7)
    assert result["funding_gap"][0, 1] == 0


def test_next_rmd_uses_prior_year_balance_after_returns_and_fees(run_financial_case):
    result = run_financial_case(
        husband=dict(age=72, retire_age=65), h_assets=dict(equity_pre=26_500),
        include_rmd=True, years_to_simulate=2, market_period_selection=make_market_period_selection(equities=10.0), 
        use_fund_expenses=True, fund_expense=.01,
    )
    # Year 1: the RMD uses the opening balance, 26,500 / 26.5 = 1,000, and leaves after the return and the fee:
    # 26,500 * 1.10 * .99 - 1,000 = 27,858.50.
    # Year 2 RMD: 27,858.50 / 25.5. The first distribution was deposited at year end, so its first fee is in year 2.
    pre_first = 26_500 * 1.10 * .99 - 1_000
    second_rmd = pre_first / 25.5
    pre_second = pre_first * 1.10 * .99 - second_rmd
    post_second = 1_000 * .99 + second_rmd
    assert pre_first == pytest.approx(27_858.5, rel=0, abs=1e-9)
    assert result["rmd_husband"][0] == pytest.approx([0, 1_000, second_rmd], rel=0, abs=1e-7)
    assert result["pre_tax_assets"][0] == pytest.approx([26_500, pre_first, pre_second], rel=0, abs=1e-7)
    assert result["post_tax_assets"][0] == pytest.approx([0, 1_000, post_second], rel=0, abs=1e-7)
    assert result["fund_expenses"][0] == pytest.approx([
        0, 26_500 * 1.10 * .01, (pre_first * 1.10 + 1_000) * .01], rel=0, abs=1e-7)
    assert result["total_assets"][0, 2] == pytest.approx(pre_second + post_second, rel=0, abs=1e-7)


def test_qualified_hsa_then_all_account_types_then_real_estate_fund_spending_and_tax(run_financial_case):
    result = run_financial_case(
        husband=dict(age=70, retire_age=65),
        h_assets=dict(cash_post=10_000, cash_pre=20_000, cash_roth=30_000,
                      hsa_cash=40_000, real_estate=50_000), include_realestate=True,
        expenses=[dict(start_year=2027, cost=10_000, is_hsa_eligible=True),
                  dict(start_year=2027, cost=90_000)],
        calculate_income_taxes=True, calculate_state_taxes=True, state_of_residence="IN",
    )
    # HSA pays 10k qualified first. Remaining 90k uses taxable 10k, deferred
    # 20k, Roth 30k, then taxable HSA 30k. Ordinary income = 50k; no payroll.
    # CF-01: every financial account is now empty, so the closure funds the
    # additional tax from real estate, the last withdrawal class. Real estate
    # withdrawals are not taxable, so the tax does not grow.
    # The 2027 Single deduction is 16,600 plus 2,100 at age 71.
    federal = 1_280 + (50_000 - 18_700 - 12_800) * .12
    state = (50_000 - 1_000) * IN_RATE
    assert result["hsa_qualified_withdrawals"][0, 1] == 10_000
    assert result["hsa_taxable_withdrawals"][0, 1] == 30_000
    assert result["hsa_withdrawals"][0, 1] == 40_000
    assert result["roth_withdrawals"][0, 1] == 30_000
    assert result["emergency_pre_tax_used"][0, 1] == 20_000
    assert result["magi"][0, 1] == 50_000
    assert result["federal_ordinary_tax"][0, 1] == pytest.approx(federal, rel=0, abs=1e-7)
    assert result["state_income_tax"][0, 1] == pytest.approx(state, rel=0, abs=1e-7)
    for key in ("post_tax_assets", "pre_tax_assets", "roth_assets", "hsa_assets", "uncovered_expense", "payroll_tax"):
        assert result[key][0, 1] == 0, key
    assert result["cash_flow_shortfall"][0, 1] == pytest.approx(90_000 + federal + state, rel=0, abs=1e-7)
    assert result["final_tax_delta"][0, 1] == pytest.approx(federal + state, rel=0, abs=1e-7)
    assert result["final_tax_delta_deducted"][0, 1] == pytest.approx(federal + state, rel=0, abs=1e-7)
    assert result["final_tax_delta_uncovered"][0, 1] == 0
    assert result["funding_gap"][0, 1] == 0
    assert result["real_estate"][0, 1] == pytest.approx(50_000 - federal - state, rel=0, abs=1e-7)
    assert result["total_assets"][0, 1] == pytest.approx(50_000 - federal - state, rel=0, abs=1e-7)


@pytest.mark.parametrize("deceased", ["husband", "wife"])
def test_inherited_assets_use_survivor_rmd_age_and_only_survivor_conversion_schedule(
    run_financial_case, deceased,
):
    survivor = "wife" if deceased == "husband" else "husband"
    people = {deceased: dict(age=70, modeled_death_age=71),
              survivor: dict(age=72, retire_age=65)}
    assets = {"h_assets" if deceased == "husband" else "w_assets":
              dict(cash_pre=26_500, cash_post=10_000)}
    result = run_financial_case(
        **people, **assets, years_to_simulate=2, second_person_enabled=True,
        tax_filing_status="Married filing jointly", include_rmd=True,
        calculate_income_taxes=True, calculate_state_taxes=True, state_of_residence="IN",
        roth_flows=[dict(name="Owner conversion", owner=owner, enabled=True,
                         type="roth_conversion", amount=amount, start_age=0, end_age=120,
                         inflation_adjustment_pct=0)
                    for owner, amount in [(deceased, 80_000), (survivor, 10_000)]],
    )
    # All assets transfer before the survivor reaches 73: 26,500 / 26.5 = 1k.
    # RMD then conversion leave 15,500; next year uses age-74 divisor 25.5.
    # The death year still files jointly (2,000 exemption); the survivor then files Single (1,000).
    second_rmd = 15_500 / 25.5
    state_first = (11_000 - 2_000) * IN_RATE
    state_second = (10_000 + second_rmd - 1_000) * IN_RATE
    assert result[f"rmd_{deceased}"][0] == pytest.approx([0, 0, 0], rel=0, abs=1e-7)
    assert result[f"rmd_{survivor}"][0] == pytest.approx([0, 1_000, second_rmd], rel=0, abs=1e-7)
    assert result["roth_conversions"][0] == pytest.approx([0, 10_000, 10_000], rel=0, abs=1e-7)
    assert result["pre_tax_assets"][0] == pytest.approx([26_500, 15_500, 5_500 - second_rmd], rel=0, abs=1e-7)
    assert result["roth_assets"][0] == pytest.approx([0, 10_000, 20_000], rel=0, abs=1e-7)
    assert result["magi"][0] == pytest.approx([0, 11_000, 10_000 + second_rmd], rel=0, abs=1e-7)
    assert result["federal_ordinary_tax"][0] == pytest.approx([0, 0, 0], rel=0, abs=1e-7)
    assert result["state_income_tax"][0] == pytest.approx([0, state_first, state_second], rel=0, abs=1e-7)
    assert result["post_tax_assets"][0] == pytest.approx([
        10_000, 11_000 - state_first, 11_000 + second_rmd - state_first - state_second], rel=0, abs=1e-7)
    assert result["total_assets"][0] == pytest.approx([
        36_500, 36_500 - state_first, 36_500 - state_first - state_second], rel=0, abs=1e-7)
    assert result["filing_status_single"][0].tolist() == [False, False, True]


def test_survivor_ledger_reconciles_charity_conversion_spending_and_closure_funded_tax(run_financial_case):
    settings = make_simulation().qcd_settings
    settings["wife"].update(enabled=True, amount=400)
    result = run_financial_case(
        husband=dict(age=70, modeled_death_age=71), wife=dict(age=72, retire_age=65),
        h_assets=dict(cash_pre=26_500), w_assets=dict(cash_post=100),
        years_to_simulate=2, second_person_enabled=True, tax_filing_status="Married filing jointly",
        include_rmd=True, qcd_settings=settings, calculate_income_taxes=True,
        calculate_state_taxes=True, state_of_residence="IN",
        expenses=[dict(start_year=2027, end_year=2027, cost=2_000 / .75), dict(start_year=2028, cost=20_000 / .75)],
        roth_flows=[dict(name="Survivor conversion", owner="wife", enabled=True, type="roth_conversion",
                         amount=10_000, start_age=73, end_age=73, inflation_adjustment_pct=0)],
    )
    # Inherit 26,500. The age-73 RMD is 1,000, of which 400 goes to charity.
    # The joint federal deduction covers all income. The final joint year taxes 10,600 less the 2,000 exemption.
    # A 100 cash balance and 600 spendable RMD leave an emergency draw of the remainder.
    # CF-01: its 2.9% state tax is funded by a further pre-tax draw that pays
    # its own tax too, so the whole draw is the remainder / (1 - 0.029).
    # The first-year spending is 2,000 (1,000 before C1): at 2.9% a first closure trial on the smaller draw already
    # falls inside the 1 USD funding tolerance, which would leave its residual unreconciled in this exact ledger.
    first_tax = (10_600 - 2_000) * IN_RATE
    first_draw = (2_000 + first_tax - 600 - 100) / (1 - IN_RATE)
    assert (first_draw - first_draw * IN_RATE) * IN_RATE * IN_RATE > 1.0
    first_closure_tax = first_draw * IN_RATE
    closing_pre = 26_500 - 1_000 - 10_000 - first_draw

    # At age 74, use the actual prior year closing balance and divisor 25.5.
    # The survivor spends the remaining pretax funds and part of the Roth.
    # The tax on that last pre-tax draw is funded tax free from the Roth.
    # Filing Single, the 1,000 exemption exceeds the taxable 600-odd RMD, so only the draw is taxed above it.
    second_rmd = closing_pre / 25.5
    second_baseline_tax = max(0.0, second_rmd - 400 - 1_000) * IN_RATE
    second_draw = closing_pre - second_rmd
    second_closure_tax = (second_rmd - 400 + second_draw - 1_000) * IN_RATE - second_baseline_tax
    second_roth_draw = 20_000 + second_baseline_tax - (closing_pre - 400) + second_closure_tax
    closing_roth = 10_000 - second_roth_draw
    expected = {
        "rmd_husband": [0, 0, 0],
        "rmd_wife": [0, 1_000, second_rmd],
        "qcd_wife": [0, 400, 400],
        "roth_conversions": [0, 10_000, 0],
        "emergency_pre_tax_used": [0, first_draw, second_draw],
        "roth_withdrawals": [0, 0, second_roth_draw],
        "state_income_tax": [0, first_tax + first_closure_tax, second_baseline_tax + second_closure_tax],
        "federal_ordinary_tax": [0, 0, 0],
        "final_tax_delta": [0, first_closure_tax, second_closure_tax],
        "final_tax_delta_deducted": [0, first_closure_tax, second_closure_tax],
        "final_tax_delta_uncovered": [0, 0, 0],
        "funding_gap": [0, 0, 0],
        "pre_tax_assets": [26_500, closing_pre, 0],
        "post_tax_assets": [100, 0, 0],
        "roth_assets": [0, 10_000, closing_roth],
        "total_assets": [26_600, 26_600 - 400 - 2_000 - first_tax - first_closure_tax, closing_roth],
    }
    for key, values in expected.items():
        assert result[key][0] == pytest.approx(values, rel=0, abs=1e-7), key
    assert result["filing_status_single"][0].tolist() == [False, False, True]

