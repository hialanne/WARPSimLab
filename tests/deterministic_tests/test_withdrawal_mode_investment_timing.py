"""Independent dollar oracles for the Withdrawal Mode annual transaction order.

Approved sequence: opening balances set RMD requirements, reportable distributions and the percentage-withdrawal base;
total returns and then fund expenses apply to every account; only afterwards do conversions, distributions, scheduled
withdrawals, Medicare, taxes and Roth contributions move cash. A scheduled withdrawal is a gross portfolio amount:
taxes and Medicare reduce spending, and assets are drawn beyond the schedule only for obligations cash cannot cover.

Every expected value is plain arithmetic on the scenario inputs, never a production investment function.
"""

import numpy as np
import pytest

from tests.architectural_helpers import make_market_period_selection, make_simulation


ACCOUNT_FIELDS = {"taxable": "post_tax_assets", "pre_tax": "pre_tax_assets", "roth": "roth_assets", "hsa": "hsa_assets"}
HOLDING_NAMES = {"taxable": "{}_post", "pre_tax": "{}_pre", "roth": "{}_roth", "hsa": "hsa_{}"}
MARKET_NAMES = {"equity": "equities", "bond": "bonds", "cash": "cash"}
STRATEGIES = {
    "percentage": dict(retirement_withdraw_mode="Percentage", retirement_withdraw_pct=4.0),
    "percentage-inflation": dict(retirement_withdraw_mode="Percentage + Inflation", retirement_withdraw_pct=4.0),
    "fixed": dict(retirement_withdraw_mode="Fixed Dollar Amount", retirement_withdraw_dollars=40_000),
    "fixed-inflation": dict(retirement_withdraw_mode="Fixed Dollar Amount + Inflation", retirement_withdraw_dollars=40_000),
}
IN_RATE = .029
UNUSED_BUDGET = 123_456


def _money(value):
    return pytest.approx(value, rel=0, abs=1e-6)


def _uniform_market(percent, **others):
    return make_market_period_selection(equities=percent, bonds=percent, cash=percent, **others)


def _spending(cost):
    return [dict(start_year=2027, cost=cost)]


def _flow(kind, amount):
    return [dict(name="Annual flow", owner="husband", type=kind, enabled=True, amount=amount, start_age=1, end_age=120, inflation_adjustment_pct=0)]


def _qcd_settings(**amounts):
    settings = make_simulation().qcd_settings
    for owner, amount in amounts.items():
        settings[owner].update(enabled=True, amount=amount)
    return settings


@pytest.fixture
def run_retired(run_financial_case):
    """Run a retired household. An expense budget is always supplied: only Expense Mode would spend it, so zero reported
    expenses prove that every year ran in Withdrawal Mode."""
    def run(*, withdrawal=0, husband=None, wife=None, **settings):
        people = dict(husband=dict(age=62, retire_age=60), wife=dict(age=62, retire_age=60))
        people["husband"].update(husband or {})
        people["wife"].update(wife or {})
        settings.setdefault("retirement_withdraw_mode", "Fixed Dollar Amount")
        result = run_financial_case(**people, expenses=_spending(UNUSED_BUDGET), always_use_expense_mode=False,
                                    **dict(dict(retirement_withdraw_dollars=withdrawal), **settings))
        assert np.all(result["expense_amt"] == 0)
        return result

    return run


def _assert_spending(result, amount, gap=0, year=1):
    assert result["net_profit"][0, year] == _money(amount)
    assert result["funding_gap"][0, year] == _money(gap)


# Group 1: account equivalence.

@pytest.mark.parametrize("strategy", STRATEGIES)
@pytest.mark.parametrize("percent, closing", [(5.0, 1_010_000.0), (0.0, 960_000.0), (-20.0, 760_000.0)])
@pytest.mark.parametrize("asset", ["equity", "bond", "cash"])
@pytest.mark.parametrize("account", ["taxable", "pre_tax", "roth", "hsa"])
def test_every_account_and_asset_earns_the_same_return_before_the_same_withdrawal(run_retired, account, asset, percent, closing, strategy):
    # 1,000,000 * (1 + return) - 40,000. All strategies request 40,000 when inflation is zero.
    result = run_retired(h_assets={HOLDING_NAMES[account].format(asset): 1_000_000}, **STRATEGIES[strategy],
                         market_period_selection=make_market_period_selection(**{MARKET_NAMES[asset]: percent}), post_tax_equity_dividend_yield=.015)
    assert result["total_assets"][0] == _money([1_000_000, closing])
    for name, field in ACCOUNT_FIELDS.items():
        if name == account:
            assert result[field][0, 1] == _money(closing)
        else:
            assert result[field][0, 1] == 0.0
    assert result["breakdown_by_class"]["withdrawal"][0, 1] == _money(40_000)
    assert result["taxes"][0, 1] == 0.0
    _assert_spending(result, 40_000)


# Group 2: multiyear equivalence, within Withdrawal Mode and against Expense Mode.

@pytest.mark.parametrize("asset", ["equity", "bond", "cash"])
@pytest.mark.parametrize("account", ["taxable", "pre_tax", "roth", "hsa"])
def test_every_account_follows_the_thirty_year_recurrence_in_both_modes(run_retired, run_financial_case, account, asset):
    case = dict(h_assets={HOLDING_NAMES[account].format(asset): 1_000_000}, years_to_simulate=30, post_tax_equity_dividend_yield=.015,
                market_period_selection=make_market_period_selection(**{MARKET_NAMES[asset]: 5.0}))
    withdrawals = run_retired(withdrawal=40_000, **case)
    expenses = run_financial_case(husband=dict(age=62, retire_age=60), expenses=_spending(40_000), **case)
    expected = [1_000_000.0]
    for _ in range(30):
        expected.append(expected[-1] * 1.05 - 40_000)
    assert expected[-1] == pytest.approx(1_664_388.48, rel=0, abs=.005)
    for result in (withdrawals, expenses):
        assert result[ACCOUNT_FIELDS[account]][0] == _money(expected)
        assert result["total_assets"][0] == _money(expected)
    assert np.all(expenses["expense_amt"][0, 1:] == 40_000)


@pytest.mark.parametrize("percent", [6.0, -6.0])
def test_expense_mode_reproduces_withdrawal_mode_when_it_spends_the_same_cash(run_retired, run_financial_case, percent):
    # The two engines are separate implementations. Withdrawal Mode turns a 60,000 gross withdrawal into spending after
    # taxes, Medicare and RMDs; budgeting that spending in Expense Mode must move the same dollars from the same accounts.
    case = dict(husband=dict(age=72, retire_age=60, pension=12_000, pension_age=60, ss=20_000, ss_age=60, medicare_annual_cost=3_000),
                wife=dict(age=72, retire_age=60, medicare_annual_cost=2_500), second_person_enabled=True, include_rmd=True, years_to_simulate=6,
                h_assets=dict(equity_pre=400_000, bond_post=250_000, cash_roth=60_000), w_assets=dict(bond_pre=200_000, equity_post=250_000),
                calculate_income_taxes=True, calculate_state_taxes=True, state_of_residence="IN", post_tax_equity_dividend_yield=.015,
                use_fund_expenses=True, fund_expense=.004, market_period_selection=_uniform_market(percent))
    withdrawals = run_retired(withdrawal=60_000, **case)
    spending = withdrawals["net_profit"][0]
    assert np.all(withdrawals["funding_gap"] == 0) and np.all(withdrawals["taxes"][0, 1:] > 0) and np.all(spending[1:] > 60_000)
    budget = []
    for year in range(1, 7):
        budget.append(dict(start_year=2026 + year, end_year=2026 + year, cost=spending[year]))
    expenses = run_financial_case(expenses=budget, **case)
    assert expenses["expense_amt"][0, 1:] == _money(spending[1:])
    for field in (*ACCOUNT_FIELDS.values(), "taxes", "magi", "rmd_husband", "rmd_wife", "medicare_cost", "fund_expenses", "bond_interest"):
        assert expenses[field][0] == _money(withdrawals[field][0]), field


# Group 3: no scheduled withdrawal.

@pytest.mark.parametrize("strategy", [
    dict(retirement_withdraw_mode="Fixed Dollar Amount"), dict(retirement_withdraw_mode="Percentage", retirement_withdraw_pct=0.0),
    dict(retirement_withdraw_mode="Percentage + Inflation", retirement_withdraw_pct=0.0), dict(retirement_withdraw_mode="Off"),
], ids=["fixed", "percentage", "percentage-inflation", "off"])
@pytest.mark.parametrize("asset, field, reported", [
    ("bond", "bond_interest", 50_000), ("cash", "cash_interest", 50_000), ("equity", "qualified_equity_distributions", 15_000)])
def test_zero_withdrawal_reinvests_all_investment_income(run_retired, asset, field, reported, strategy):
    # The unused expense budget also proves that a zero withdrawal does not fall back to Expense Mode.
    result = run_retired(h_assets={HOLDING_NAMES["taxable"].format(asset): 1_000_000}, market_period_selection=_uniform_market(5.0),
                         post_tax_equity_dividend_yield=.015, **strategy)
    assert result["total_assets"][0, 1] == _money(1_050_000)
    assert result[field][0, 1] == _money(reported)
    assert result["magi"][0, 1] == _money(reported)
    assert result["breakdown_by_class"]["withdrawal"][0, 1] == 0.0
    _assert_spending(result, 0)


# Group 4: percentage-withdrawal initialization.

@pytest.mark.parametrize("percent", [5.0, 0.0, -30.0])
@pytest.mark.parametrize("strategy, first, second", [
    # 10% inflation: indexed strategies pay 44,000 and then 48,400; the others stay at 40,000. Growth never enters.
    ("percentage", 40_000, 40_000), ("fixed", 40_000, 40_000), ("percentage-inflation", 44_000, 48_400), ("fixed-inflation", 44_000, 48_400)])
def test_withdrawal_amount_never_depends_on_the_first_year_return(run_retired, strategy, first, second, percent):
    result = run_retired(h_assets=dict(bond_roth=600_000), w_assets=dict(bond_pre=400_000), second_person_enabled=True, years_to_simulate=2,
                         market_period_selection=_uniform_market(percent, inflation=10.0), **STRATEGIES[strategy])
    growth = 1 + percent / 100
    assert result["breakdown_by_class"]["withdrawal"][0] == _money([0, first, second])
    assert result["total_assets"][0] == _money([1_000_000, 1_000_000 * growth - first, (1_000_000 * growth - first) * growth - second])


def test_percentage_base_excludes_real_estate(run_retired):
    result = run_retired(h_assets=dict(bond_post=1_000_000, real_estate=500_000), include_realestate=True, **STRATEGIES["percentage"],
                         market_period_selection=_uniform_market(5.0, real_estate=8.0))
    assert result["breakdown_by_class"]["withdrawal"][0, 1] == _money(40_000)
    assert result["total_assets"][0, 1] == _money(1_010_000 + 540_000)


@pytest.mark.parametrize("couple", [False, True], ids=["single", "couple"])
@pytest.mark.parametrize("strategy, inflation, withdrawals", [
    # Three Expense Mode years at 5% spending 40,000 leave 1,010,000, 1,020,500 and 1,031,525, the first withdrawal base.
    ("percentage", 0.0, [41_261, 41_261]),
    ("percentage-inflation", 0.0, [41_261, 41_261]),
    # The portfolio already reflects three years of inflation, so the first withdrawal is indexed for its own year only.
    ("percentage-inflation", 10.0, [41_261 * 1.10, 41_261 * 1.21]),
    ("percentage", 10.0, [41_261, 41_261]),
    # A dollar amount is stated in starting dollars and is indexed for all elapsed years.
    ("fixed", 10.0, [40_000, 40_000]),
    ("fixed-inflation", 10.0, [40_000 * 1.10 ** 4, 40_000 * 1.10 ** 5])])
def test_transition_after_three_expense_years_uses_the_opening_balance_of_the_first_withdrawal_year(
    run_financial_case, couple, strategy, inflation, withdrawals,
):
    # A spouse retiring at 40 does not end Expense Mode while You still work until age 44.
    expenses = []
    for year in (1, 2, 3):
        # Budgets are indexed from the starting year, so this one spends 40,000 nominal dollars every year.
        expenses.append(dict(start_year=2026 + year, end_year=2026 + year, cost=40_000 / (1 + inflation / 100) ** year))
    holdings = dict(h_assets=dict(bond_post=1_000_000))
    if couple:
        holdings = dict(h_assets=dict(bond_post=300_000), w_assets=dict(bond_pre=700_000))
    result = run_financial_case(husband=dict(age=40, retire_age=44), wife=dict(age=40, retire_age=40), second_person_enabled=couple, **holdings,
                                expenses=expenses, years_to_simulate=5, always_use_expense_mode=False, **STRATEGIES[strategy],
                                market_period_selection=_uniform_market(5.0, inflation=inflation))
    balances = [1_000_000.0]
    for amount in (40_000, 40_000, 40_000, *withdrawals):
        balances.append(balances[-1] * 1.05 - amount)
    assert balances[3] == _money(1_031_525)
    assert result["expense_amt"][0] == _money([0, 40_000, 40_000, 40_000, 0, 0])
    assert result["breakdown_by_class"]["withdrawal"][0] == _money([0, 0, 0, 0, *withdrawals])
    assert result["total_assets"][0] == _money(balances)


# Group 5: external income supplements a scheduled withdrawal and reinvested income never does.

@pytest.mark.parametrize("percent, interest", [(5.0, 50_000), (0.0, 0), (-10.0, 0)])
def test_spending_is_external_income_plus_the_withdrawal_but_not_reinvested_interest(run_retired, percent, interest):
    result = run_retired(husband=dict(pension=20_000, pension_age=60, ss=30_000, ss_age=60), h_assets=dict(bond_post=1_000_000),
                         withdrawal=40_000, market_period_selection=_uniform_market(percent))
    assert result["bond_interest"][0, 1] == _money(interest)
    assert result["total_assets"][0, 1] == _money(1_000_000 * (1 + percent / 100) - 40_000)
    assert result["gross_income"][0, 1] == _money(90_000 + interest)
    _assert_spending(result, 90_000)
    if percent == 5.0:
        # 85% of the 30,000 benefit is taxable: 20,000 + 50,000 + 25,500. A loss is not deducted from income.
        assert result["magi"][0, 1] == _money(95_500)


# Group 6: Medicare and IRMAA.

@pytest.mark.parametrize("pension, withdrawal, medicare, drawn, closing, spending", [
    (50_000, 40_000, 5_000, 40_000, 1_010_000, 85_000),
    (5_000, 10_000, 20_000, 15_000, 1_035_000, 0),
    # The boundary: cash and the scheduled withdrawal exactly pay Medicare, so nothing more is drawn.
    (10_000, 10_000, 20_000, 10_000, 1_040_000, 0),
    # External income alone pays Medicare.
    (50_000, 0, 20_000, 0, 1_050_000, 30_000),
])
def test_medicare_reduces_spending_and_extends_the_withdrawal_only_when_cash_is_short(
    run_retired, pension, withdrawal, medicare, drawn, closing, spending,
):
    result = run_retired(husband=dict(age=66, pension=pension, pension_age=60, medicare_annual_cost=medicare), h_assets=dict(bond_roth=1_000_000),
                         withdrawal=withdrawal, market_period_selection=_uniform_market(5.0))
    assert result["medicare_cost"][0, 1] == _money(medicare)
    assert result["breakdown_by_class"]["withdrawal"][0, 1] == _money(drawn)
    assert result["roth_withdrawals"][0, 1] == _money(drawn)
    assert result["total_assets"][0, 1] == _money(closing)
    _assert_spending(result, spending)


@pytest.mark.parametrize("percent, available", [(0.0, 8_000), (50.0, 12_000), (-50.0, 4_000)])
def test_exhausted_assets_leave_only_the_unpaid_part_of_medicare_unfunded(run_retired, percent, available):
    # 5,000 of pension and every remaining asset go to the 20,000 of Medicare: 20,000 - 5,000 - 8,000 = 7,000.
    result = run_retired(husband=dict(age=66, pension=5_000, pension_age=60, medicare_annual_cost=20_000), h_assets=dict(bond_roth=8_000),
                         withdrawal=10_000, market_period_selection=_uniform_market(percent))
    assert result["funding_gap"][0, 1] == _money(15_000 - available)
    assert result["uncovered_expense"][0, 1] == _money(15_000 - available)
    assert result["breakdown_by_class"]["withdrawal"][0, 1] == _money(available)
    for field in ("total_assets", *ACCOUNT_FIELDS.values()):
        assert result[field][0, 1] == 0.0


def test_irmaa_joins_medicare_as_a_mandatory_cost(run_retired):
    # A 120,000 lookback MAGI is in the first Single tier above 112,000: 12 * (209.40 * 0.4 + 15.40) = 1,189.92.
    result = run_retired(husband=dict(age=66, medicare_annual_cost=3_000), h_assets=dict(bond_roth=1_000_000), withdrawal=1_000,
                         irmaa_enabled=True, historical_magi=dict(two_years_prior=120_000, one_year_prior=120_000),
                         market_period_selection=_uniform_market(5.0))
    assert result["irmaa"][0, 1] == _money(1_189.92)
    assert result["total_assets"][0, 1] == _money(1_050_000 - 4_189.92)
    _assert_spending(result, 0)


def test_medicare_follows_both_spouses_and_then_the_survivor(run_retired):
    # You die at 69, year 3. Medicare is 5,500 for two and then 2,500, above the 2,000 scheduled each year.
    result = run_retired(husband=dict(age=66, medicare_annual_cost=3_000, modeled_death_age=69), wife=dict(age=66, medicare_annual_cost=2_500),
                         second_person_enabled=True, h_assets=dict(bond_roth=80_000), w_assets=dict(bond_roth=20_000), withdrawal=2_000,
                         years_to_simulate=4, market_period_selection=_uniform_market(5.0))
    balances = [100_000.0]
    for cost in (5_500, 5_500, 2_500, 2_500):
        balances.append(balances[-1] * 1.05 - cost)
    assert result["husband_alive"][0].tolist() == [True, True, True, False, False]
    assert result["total_assets"][0] == _money(balances)
    assert result["net_profit"][0] == _money([0] * 5)
    assert result["funding_gap"][0] == _money([0] * 5)


# Group 7: taxes. 2027 Single values at 0% inflation: deduction 16,600 (18,700 from age 65); 10% to 12,800, 12% to 52,025,
# 22% above. Indiana is 2.9% of federal AGI after a 1,000 exemption.

@pytest.mark.parametrize("withdrawal", [0, 5_000, 40_000])
def test_tax_on_reinvested_interest_reduces_spending_before_it_draws_more_assets(run_retired, withdrawal):
    # 80,000 of interest is taxed but supplies no cash. 5,000 pays part of the tax and the closure draws the rest.
    tax = 1_280 + (52_025 - 12_800) * .12 + (80_000 - 16_600 - 52_025) * .22 + 79_000 * IN_RATE
    result = run_retired(h_assets=dict(bond_post=1_000_000, cash_roth=50_000), withdrawal=withdrawal, calculate_income_taxes=True,
                         calculate_state_taxes=True, state_of_residence="IN", market_period_selection=make_market_period_selection(bonds=8.0))
    assert result["magi"][0, 1] == _money(80_000)
    assert result["taxes"][0, 1] == _money(tax)
    assert result["breakdown_by_class"]["withdrawal"][0, 1] == _money(withdrawal)
    assert result["breakdown_by_class"]["tax_funding_withdrawal"][0, 1] == _money(max(tax - withdrawal, 0))
    assert result["post_tax_assets"][0, 1] == _money(1_080_000 - max(withdrawal, tax))
    assert result["roth_assets"][0, 1] == _money(50_000)
    assert result["final_tax_delta"][0, 1] == 0.0
    _assert_spending(result, max(withdrawal - tax, 0))


def test_reinvested_dividends_are_taxed_once_beside_a_pension(run_retired):
    # The 100,000 pension fills ordinary income to 83,400, above the 0% dividend band, so 15,000 is taxed at 15%.
    ordinary = 1_280 + (52_025 - 12_800) * .12 + (83_400 - 52_025) * .22
    taxes = ordinary + 15_000 * .15 + (115_000 - 1_000) * IN_RATE
    result = run_retired(husband=dict(pension=100_000, pension_age=60), h_assets=dict(equity_post=1_000_000), withdrawal=40_000,
                         market_period_selection=_uniform_market(10.0), post_tax_equity_dividend_yield=.015, calculate_income_taxes=True,
                         calculate_state_taxes=True, state_of_residence="IN")
    assert result["federal_qualified_dividend_tax"][0, 1] == _money(2_250)
    assert result["taxes"][0, 1] == _money(taxes)
    assert result["magi"][0, 1] == _money(115_000)
    assert result["total_assets"][0, 1] == _money(1_060_000)
    _assert_spending(result, 140_000 - taxes)


@pytest.mark.parametrize("account, taxable", [("taxable", 0), ("roth", 0), ("pre_tax", 40_000), ("hsa", 40_000)])
def test_gross_withdrawal_leaves_the_portfolio_unchanged_by_its_own_tax(run_retired, account, taxable):
    # The household spends 40,000 less its tax; the portfolio always closes at 1,000,000 * 1.05 - 40,000. Equities with no
    # dividend yield keep the taxable account free of reportable income.
    tax = 0.0
    if taxable:
        tax = 1_280 + (40_000 - 16_600 - 12_800) * .12 + 39_000 * IN_RATE
    result = run_retired(h_assets={HOLDING_NAMES[account].format("equity"): 1_000_000}, withdrawal=40_000, calculate_income_taxes=True,
                         calculate_state_taxes=True, state_of_residence="IN", market_period_selection=_uniform_market(5.0))
    assert result["magi"][0, 1] == _money(taxable)
    assert result["taxes"][0, 1] == _money(tax)
    assert result["total_assets"][0, 1] == _money(1_010_000)
    assert result["breakdown_by_class"]["tax_funding_withdrawal"][0, 1] == 0.0
    _assert_spending(result, 40_000 - tax)


@pytest.mark.parametrize("account", ["pre_tax", "hsa"])
def test_mandatory_draw_from_a_taxable_source_is_grossed_up_for_its_own_tax(run_retired, account):
    # Medicare needs 40,000 against 10,000 scheduled, and the draw D must also pay its own tax:
    #   D = 40,000 + 1,280 + .12 * (D - 18,700 - 12,800), so D = 37,500 / .88.
    draw = 37_500 / .88
    result = run_retired(husband=dict(age=66, medicare_annual_cost=40_000), h_assets={HOLDING_NAMES[account].format("bond"): 1_000_000},
                         withdrawal=10_000, calculate_income_taxes=True, market_period_selection=_uniform_market(5.0))
    assert result["breakdown_by_class"]["withdrawal"][0, 1] == _money(40_000)
    assert result["breakdown_by_class"]["tax_funding_withdrawal"][0, 1] == _money(draw - 40_000)
    assert result["taxes"][0, 1] == _money(draw - 40_000)
    assert result["magi"][0, 1] == _money(draw)
    assert result["total_assets"][0, 1] == _money(1_050_000 - draw)
    _assert_spending(result, 0)


def test_mixed_accounts_fund_mandatory_costs_in_order_and_tax_only_the_pre_tax_part(run_retired):
    # Medicare of 50,000 takes 5,000 of savings, all 40,000 pre-tax and 5,000 of Roth. The tax on 40,000 is
    # 1,280 + .12 * (40,000 - 18,700 - 12,800) = 2,300, also from the Roth that grew to 110,000.
    result = run_retired(husband=dict(age=66, medicare_annual_cost=50_000), h_assets=dict(cash_post=5_000, cash_pre=40_000, bond_roth=100_000),
                         withdrawal=20_000, calculate_income_taxes=True, market_period_selection=make_market_period_selection(bonds=10.0))
    assert result["taxes"][0, 1] == _money(2_300)
    assert result["magi"][0, 1] == _money(40_000)
    assert (result["post_tax_assets"][0, 1], result["pre_tax_assets"][0, 1]) == (_money(0), _money(0))
    assert result["roth_assets"][0, 1] == _money(110_000 - 7_300)
    assert result["final_tax_delta"][0, 1] == 0.0
    _assert_spending(result, 0)


def test_asset_exhaustion_reports_the_unpaid_tax_exactly_once(run_retired):
    # 41,000 pre-tax pays 40,000 of Medicare; the last 1,000 pays part of 1,280 + .12 * (41,000 - 31,500) = 2,420 of tax.
    result = run_retired(husband=dict(age=66, medicare_annual_cost=40_000), h_assets=dict(cash_pre=41_000), calculate_income_taxes=True)
    assert result["taxes"][0, 1] == _money(2_420)
    assert result["magi"][0, 1] == _money(41_000)
    assert result["uncovered_expense"][0, 1] == 0.0
    assert result["funding_gap"][0, 1] == _money(1_420)
    assert result["total_assets"][0, 1] == _money(0)


def test_funding_gap_does_not_exceed_the_cash_that_would_close_it(run_retired):
    # A 60,000 pension pays 58,000 of Medicare and 2,000 of the 4,700 tax: 1,280 + .12 * (60,000 - 18,700 - 12,800). With
    # 5,000 of savings the scheduled 5,000 is paid in full, covers the remaining 2,700 of tax and leaves no gap. Without
    # savings the household is therefore short by 5,000: the unpaid tax is part of the missing withdrawal, not additional.
    case = dict(husband=dict(age=66, pension=60_000, pension_age=60, medicare_annual_cost=58_000), withdrawal=5_000, calculate_income_taxes=True)
    funded = run_retired(h_assets=dict(cash_post=5_000), **case)
    assert funded["taxes"][0, 1] == _money(4_700)
    _assert_spending(funded, 2_300)
    assert run_retired(**case)["funding_gap"][0, 1] == _money(5_000)


# Funding gap: the household cash that would satisfy both the scheduled withdrawal and the mandatory costs. A missing
# scheduled dollar can also pay Medicare or tax, so the gap is the larger of the two shortfalls, never their sum.
# Single tax from age 65: 1,280 + .12 * (income - 31,500) up to 70,725 of income, then 5,987 + .22 * (income - 70,725).

PENSION_TAXED_4000 = 31_500 + 2_720 / .12


@pytest.mark.parametrize("saved_share", [0, .5, 1])
@pytest.mark.parametrize("pension, medicare, scheduled, tax, unpaid_medicare, unpaid_tax, gap", [
    (60_000, 58_000, 5_000, 4_700, 0, 2_700, 5_000),
    # Every mandatory cost is paid, but the household still misses the income it planned.
    (40_000, 10_000, 32_000, 2_300, 0, 0, 32_000),
    (100_000, 95_572.50, 5_000, 12_427.50, 0, 8_000, 8_000),
    (PENSION_TAXED_4000, PENSION_TAXED_4000 + 3_000, 5_000, 4_000, 3_000, 4_000, 7_000),
    (PENSION_TAXED_4000, PENSION_TAXED_4000 + 3_000, 0, 4_000, 3_000, 4_000, 7_000),
    (60_000, 50_000, 0, 4_700, 0, 0, 0),
])
def test_funding_gap_is_the_larger_shortfall_and_exactly_that_much_savings_closes_it(
    run_retired, pension, medicare, scheduled, tax, unpaid_medicare, unpaid_tax, gap, saved_share,
):
    # Untaxed savings are worth one dollar of gap each, whichever obligation they reach first.
    savings = gap * saved_share
    result = run_retired(husband=dict(age=66, pension=pension, pension_age=60, medicare_annual_cost=medicare), withdrawal=scheduled,
                         h_assets=dict(cash_post=savings), calculate_income_taxes=True)
    assert result["taxes"][0, 1] == _money(tax)
    assert result["medicare_cost"][0, 1] == _money(medicare)
    assert result["total_assets"][0, 1] == _money(0)
    drawn = result["breakdown_by_class"]["withdrawal"][0, 1] + result["breakdown_by_class"]["tax_funding_withdrawal"][0, 1]
    assert drawn == _money(savings)
    if savings == 0:
        assert result["uncovered_expense"][0, 1] == _money(max(scheduled, unpaid_medicare))
        assert max(-result["net_profit"][0, 1], 0) == _money(unpaid_medicare + unpaid_tax)
    _assert_spending(result, pension - medicare - tax + savings, gap - savings)


@pytest.mark.parametrize("deceased", ["husband", "wife"])
@pytest.mark.parametrize("scheduled, couple_gap, survivor_gap", [(5_000, 5_000, 5_000), (1_000, 1_422, 1_000), (500, 1_422, 682), (0, 1_422, 682)])
def test_couple_and_survivor_use_the_same_funding_gap(run_retired, deceased, scheduled, couple_gap, survivor_gap):
    # Each spouse has a 60,000 pension and 59,000 of Medicare. Indiana taxes income above 2,000 on a joint return, which the
    # survivor still files in year 2, the year of death: 3,422 against 2,000 of cash, then 1,682 against 1,000.
    people = dict(husband=dict(age=65), wife=dict(age=65))
    for person in people.values():
        person.update(pension=60_000, pension_age=60, medicare_annual_cost=59_000)
    people[deceased]["modeled_death_age"] = 67
    result = run_retired(**people, second_person_enabled=True, withdrawal=scheduled, years_to_simulate=2,
                         calculate_state_taxes=True, state_of_residence="IN")
    assert result[f"{deceased}_alive"][0].tolist() == [True, True, False]
    assert result["taxes"][0] == _money([0, 3_422, 1_682])
    assert result["net_profit"][0] == _money([0, -1_422, -682])
    assert result["funding_gap"][0] == _money([0, couple_gap, survivor_gap])


@pytest.mark.parametrize("scheduled, medicare", [(12_000, 0), (0, 12_000), (12_000, 12_000)])
def test_reinvested_interest_reduces_the_funding_gap_only_as_part_of_the_portfolio(run_retired, scheduled, medicare):
    # 10,000 of bonds grow to 10,500. The 500 of interest is already in that balance: 12,000 - 10,500 = 1,500, not 1,000.
    result = run_retired(husband=dict(age=66, medicare_annual_cost=medicare), h_assets=dict(bond_post=10_000), withdrawal=scheduled,
                         market_period_selection=_uniform_market(5.0))
    assert result["breakdown_by_class"]["bond_interest"][0, 1] == _money(500)
    _assert_spending(result, 10_500 - medicare, 1_500)


@pytest.mark.parametrize("assets, contributed, gap", [(20_000, 6_000, 0), (8_000, 3_000, 0), (5_000, 0, 0), (4_000, 0, 1_000), (0, 0, 5_000)])
def test_reduced_roth_contribution_is_never_part_of_the_funding_gap(run_retired, assets, contributed, gap):
    # The scheduled 5,000 also pays the 2,700 of unpaid tax. Only what is left funds the 6,000 contribution.
    result = run_retired(husband=dict(age=66, pension=60_000, pension_age=60, medicare_annual_cost=58_000), h_assets=dict(cash_post=assets),
                         withdrawal=5_000, calculate_income_taxes=True, roth_flows=_flow("roth_ira_contribution", 6_000))
    assert result["roth_ira_contributions"][0, 1] == _money(contributed)
    _assert_spending(result, 2_300 - gap, gap)


@pytest.mark.parametrize("scheduled, gap", [(12_000, 4_620), (8_000, 2_620), (0, 2_620)])
def test_rmd_and_qcd_reduce_each_shortfall_once(run_retired, scheduled, gap):
    # A 97% loss leaves 7,380: a 2,000 QCD and a 5,380 RMD. Both count toward the schedule, only the RMD pays Medicare:
    # 18,000 - 10,000 of pension - 5,380 = 2,620 unpaid.
    result = run_retired(husband=dict(age=74, pension=10_000, pension_age=60, medicare_annual_cost=18_000), h_assets=dict(equity_pre=246_000),
                         include_rmd=True, qcd_settings=_qcd_settings(husband=2_000), withdrawal=scheduled, market_period_selection=_uniform_market(-97.0))
    assert result["taxable_rmd_husband"][0, 1] == _money(5_380)
    _assert_spending(result, -2_620, gap)


def test_fully_funded_household_reports_exactly_no_funding_gap(run_retired):
    # 100,000 of savings pays 2,435.40 of Medicare and a 7,000.10 contribution. The Summary and the retirement comparison
    # report show any positive gap in red, so a rounding residue would flag a fully funded plan.
    result = run_retired(husband=dict(age=66, medicare_annual_cost=2_435.40), h_assets=dict(cash_post=100_000),
                         roth_flows=_flow("roth_ira_contribution", 7_000.10))
    assert result["total_assets"][0, 1] == _money(97_564.60)
    assert result["roth_ira_contributions"][0, 1] == _money(7_000.10)
    assert result["uncovered_expense"][0, 1] == 0.0
    assert result["funding_gap"][0, 1] == 0.0


@pytest.mark.parametrize("scheduled, medicare", [(0, 5_000), (5_000, 0), (5_000, 5_000)])
@pytest.mark.parametrize("missing", [.01, 1, 1_000])
def test_rounding_cleanup_never_hides_a_shortfall_of_a_cent(run_retired, scheduled, medicare, missing):
    # The savings fall short of the 5,000 needed for the schedule, for Medicare, or for both from the same cash.
    result = run_retired(withdrawal=scheduled, husband=dict(age=66, medicare_annual_cost=medicare), h_assets=dict(cash_post=5_000 - missing))
    assert result["total_assets"][0, 1] == _money(0)
    assert result["funding_gap"][0, 1] == _money(missing)


# Group 8: RMD and QCD timing. Age 75 uses the uniform lifetime divisor 24.6, so 246,000 requires 10,000.

@pytest.mark.parametrize("percent, qcd, given, taxable, scheduled, spending, closing, gap", [
    # An RMD above the schedule returns to taxable assets; below it, it counts toward the scheduled 25,000.
    (10.0, 0, 0, 10_000, 4_000, 4_000, 266_600, 0),
    (10.0, 0, 0, 10_000, 25_000, 25_000, 245_600, 0),
    (-50.0, 0, 0, 10_000, 25_000, 25_000, 98_000, 0),
    # A QCD also counts toward the schedule but is never spending.
    (10.0, 4_000, 4_000, 6_000, 25_000, 21_000, 245_600, 0),
    (10.0, 15_000, 15_000, 0, 25_000, 10_000, 245_600, 0),
    (10.0, 15_000, 15_000, 0, 4_000, 0, 255_600, 0),
    # A 97% loss leaves 7,380: the charity is paid first and the RMD takes only what remains.
    (-97.0, 0, 0, 7_380, 4_000, 4_000, 3_380, 0),
    (-97.0, 0, 0, 7_380, 25_000, 7_380, 0, 17_620),
    (-97.0, 5_000, 5_000, 2_380, 4_000, 0, 2_380, 0),
    (-97.0, 9_000, 7_380, 0, 4_000, 0, 0, 0),
    (-100.0, 5_000, 0, 0, 0, 0, 0, 0),
])
def test_rmd_and_qcd_follow_the_return_and_count_toward_the_scheduled_withdrawal(
    run_retired, percent, qcd, given, taxable, scheduled, spending, closing, gap,
):
    result = run_retired(husband=dict(age=74), h_assets=dict(equity_pre=246_000), include_rmd=True, withdrawal=scheduled,
                         qcd_settings=_qcd_settings(husband=qcd), market_period_selection=_uniform_market(percent))
    assert result["rmd_husband"][0, 1] == _money(10_000)
    assert result["qcd_husband"][0, 1] == _money(given)
    assert result["qcd_rmd_offset_husband"][0, 1] == _money(min(given, 10_000))
    assert result["taxable_rmd_husband"][0, 1] == _money(taxable)
    # Spending and reinvested cash both left the IRA, so both are taxable. Only the reinvested part is held as taxable assets.
    reinvested = max(taxable - max(scheduled - given, 0), 0)
    assert result["scheduled_withdrawal"][0] == _money([0, scheduled])
    assert result["reinvested_rmd"][0] == _money([0, reinvested])
    assert result["post_tax_assets"][0, 1] == _money(reinvested)
    assert result["magi"][0, 1] == _money(spending + reinvested)
    assert result["total_assets"][0, 1] == _money(closing)
    _assert_spending(result, spending, gap)


@pytest.mark.parametrize("loser, gainer", [("husband", "wife"), ("wife", "husband")])
def test_each_spouse_is_capped_by_their_own_account_and_only_actual_distributions_are_taxed(run_retired, loser, gainer):
    # One spouse loses 97% of equities: 7,380 pays a 2,000 QCD and a 5,380 RMD. The other's bonds gain 5%: requirement
    # 20,000, QCD 5,000, taxable 15,000. Indiana taxes the 20,380 received less the joint exemption of 2,000.
    holdings = {loser: dict(equity_pre=246_000), gainer: dict(bond_pre=492_000)}
    result = run_retired(husband=dict(age=74), wife=dict(age=74), second_person_enabled=True, h_assets=holdings["husband"],
                         w_assets=holdings["wife"], include_rmd=True, qcd_settings=_qcd_settings(**{loser: 2_000, gainer: 5_000}),
                         calculate_state_taxes=True, state_of_residence="IN", market_period_selection=make_market_period_selection(equities=-97.0, bonds=5.0))
    assert (result[f"rmd_{loser}"][0, 1], result[f"rmd_{gainer}"][0, 1]) == (_money(10_000), _money(20_000))
    assert (result[f"taxable_rmd_{loser}"][0, 1], result[f"taxable_rmd_{gainer}"][0, 1]) == (_money(5_380), _money(15_000))
    assert result["pre_tax_equity"][0, 1] == _money(0)
    assert result["pre_tax_bonds"][0, 1] == _money(492_000 * 1.05 - 20_000)
    assert result["magi"][0, 1] == _money(20_380)
    assert result["taxes"][0, 1] == _money(18_380 * IN_RATE)
    # Nothing is scheduled, so what the tax leaves is reinvested rather than spent.
    assert result["reinvested_rmd"][0, 1] == _money(20_380 - 18_380 * IN_RATE)
    assert result["post_tax_assets"][0, 1] == _money(20_380 - 18_380 * IN_RATE)
    _assert_spending(result, 0)


def test_survivor_rmd_uses_the_combined_opening_balance_before_growth(run_retired):
    # Both are 75 in year 1 and 76 in year 2, when You die. The Spouse's age-76 divisor of 23.7 applies to all pre-tax assets.
    result = run_retired(husband=dict(age=74, modeled_death_age=76), wife=dict(age=74), second_person_enabled=True, years_to_simulate=2,
                         h_assets=dict(bond_pre=246_000), w_assets=dict(bond_pre=246_000), include_rmd=True, market_period_selection=_uniform_market(5.0))
    combined = 492_000 * 1.05 - 20_000
    assert result["husband_alive"][0].tolist() == [True, True, False]
    assert result["rmd_husband"][0] == _money([0, 10_000, 0])
    assert result["rmd_wife"][0] == _money([0, 10_000, combined / 23.7])
    assert result["pre_tax_assets"][0] == _money([492_000, combined, combined * 1.05 - combined / 23.7])
    # Nothing is scheduled: the survivor inherits the reinvested 20,000, which earns 5% before the next deposit.
    assert result["reinvested_rmd"][0] == _money([0, 20_000, combined / 23.7])
    assert result["post_tax_assets"][0] == _money([0, 20_000, 21_000 + combined / 23.7])
    assert result["net_profit"][0] == _money([0, 0, 0])


# Group 9: Roth contributions and conversions.

@pytest.mark.parametrize("percent, qcd, converted", [
    # 246,000 * 1.10 - 10,000. The conversion takes only what the funded RMD, or a larger QCD, leaves.
    (10.0, 0, 260_600), (10.0, 4_000, 260_600), (10.0, 15_000, 255_600), (-97.0, 0, 0), (-97.0, 5_000, 0), (-95.0, 0, 2_300)])
def test_conversion_follows_growth_and_leaves_mandatory_distributions_funded(run_retired, percent, qcd, converted):
    result = run_retired(husband=dict(age=74), h_assets=dict(equity_pre=246_000), include_rmd=True, qcd_settings=_qcd_settings(husband=qcd),
                         roth_flows=_flow("roth_conversion", 1_000_000), market_period_selection=_uniform_market(percent))
    distributed = min(max(10_000, qcd), 246_000 * (1 + percent / 100))
    assert result["roth_conversions"][0, 1] == _money(converted)
    assert result["roth_assets"][0, 1] == _money(converted)
    assert result["pre_tax_assets"][0, 1] == _money(0)
    assert result["taxable_rmd_husband"][0, 1] == _money(max(distributed - qcd, 0))
    assert result["magi"][0, 1] == _money(converted + max(distributed - qcd, 0))
    assert result["post_tax_assets"][0, 1] == _money(max(distributed - qcd, 0))
    _assert_spending(result, 0)


def test_conversion_changes_wealth_only_by_its_tax(run_retired):
    # Converting 50,000 costs 1,280 + .12 * (50,000 - 16,600 - 12,800) = 3,752, which reduces spending, not assets.
    result = run_retired(h_assets=dict(bond_pre=100_000, bond_post=100_000), withdrawal=10_000, calculate_income_taxes=True,
                         roth_flows=_flow("roth_conversion", 50_000), market_period_selection=_uniform_market(0.0))
    assert result["taxes"][0, 1] == _money(3_752)
    assert result["total_assets"][0, 1] == _money(190_000)
    assert result["roth_assets"][0, 1] == _money(50_000)
    _assert_spending(result, 6_248)


def test_roth_contribution_is_drawn_beside_the_schedule_and_earns_from_the_next_year(run_retired):
    result = run_retired(h_assets=dict(cash_post=100_000), withdrawal=10_000, years_to_simulate=3, roth_flows=_flow("roth_ira_contribution", 6_000),
                         market_period_selection=_uniform_market(5.0))
    savings, roth = [100_000.0], [0.0]
    for _ in range(3):
        savings.append(savings[-1] * 1.05 - 16_000)
        roth.append(roth[-1] * 1.05 + 6_000)
    assert result["post_tax_assets"][0] == _money(savings)
    assert result["roth_assets"][0] == _money(roth)
    assert result["net_profit"][0] == _money([0, 10_000, 10_000, 10_000])
    assert result["breakdown_by_class"]["withdrawal"][0] == _money([0, 10_000, 10_000, 10_000])


@pytest.mark.parametrize("assets, contributed, gap", [(18_000, 3_000, 0), (12_000, 0, 3_000), (40_000, 6_000, 0)])
def test_medicare_is_funded_before_a_roth_contribution(run_retired, assets, contributed, gap):
    # Medicare needs 15,000; the 6,000 contribution receives only what is left.
    result = run_retired(husband=dict(age=66, medicare_annual_cost=15_000), h_assets=dict(cash_post=assets), withdrawal=10_000,
                         roth_flows=_flow("roth_ira_contribution", 6_000))
    assert result["roth_ira_contributions"][0, 1] == _money(contributed)
    assert result["roth_assets"][0, 1] == _money(contributed)
    assert result["total_assets"][0, 1] == _money(max(assets - 15_000, 0))
    assert result["funding_gap"][0, 1] == _money(gap)


@pytest.mark.parametrize("assets", [6_000, 60_000])
def test_contribution_cash_released_for_taxes_replaces_another_withdrawal(run_retired, assets):
    # The pension leaves 2,000 after Medicare against 4,700 of tax (see the funding gap test). 2,700 of the contribution
    # pays the rest, so the household gives up exactly 2,700 of wealth and no closure withdrawal is made.
    result = run_retired(husband=dict(age=66, pension=60_000, pension_age=60, medicare_annual_cost=58_000), h_assets=dict(cash_post=assets),
                         calculate_income_taxes=True, roth_flows=_flow("roth_ira_contribution", 6_000))
    assert result["taxes"][0, 1] == _money(4_700)
    assert result["roth_ira_contributions"][0, 1] == _money(3_300)
    assert result["roth_assets"][0, 1] == _money(3_300)
    assert result["post_tax_assets"][0, 1] == _money(assets - 6_000)
    assert result["breakdown_by_class"]["withdrawal"][0, 1] == _money(2_700)
    assert result["breakdown_by_class"]["tax_funding_withdrawal"][0, 1] == 0.0
    _assert_spending(result, 0)


# Fund expenses and rebalancing.

@pytest.mark.parametrize("percent", [5.0, 0.0, -20.0])
@pytest.mark.parametrize("asset", ["equity", "bond", "cash"])
@pytest.mark.parametrize("account", ["taxable", "pre_tax", "roth", "hsa"])
def test_fund_expense_follows_growth_and_precedes_the_withdrawal(run_retired, account, asset, percent):
    # The fee is charged on the grown balance before 40,000 leaves; real estate grows by 4% and is never charged.
    result = run_retired(h_assets={HOLDING_NAMES[account].format(asset): 1_000_000, "real_estate": 500_000}, years_to_simulate=3, withdrawal=40_000,
                         use_fund_expenses=True, fund_expense=.01, include_realestate=True, post_tax_equity_dividend_yield=.015,
                         market_period_selection=make_market_period_selection(**{MARKET_NAMES[asset]: percent}, real_estate=4.0))
    growth = 1 + percent / 100
    balances, fees, estate = [1_000_000.0], [0.0], [500_000.0]
    for _ in range(3):
        fees.append(balances[-1] * growth * .01)
        balances.append(balances[-1] * growth * .99 - 40_000)
        estate.append(estate[-1] * 1.04)
    assert result[ACCOUNT_FIELDS[account]][0] == _money(balances)
    assert result["fund_expenses"][0] == _money(fees)
    assert result["real_estate"][0] == _money(estate)


def test_both_spouses_grow_pay_fees_and_fund_the_withdrawal_by_balance(run_retired):
    # 330,000 * .99 = 326,700 and 210,000 * .99 = 207,900; 53,460 is 10% of their 534,600 total.
    result = run_retired(h_assets=dict(equity_post=300_000), w_assets=dict(bond_post=200_000), second_person_enabled=True, withdrawal=53_460,
                         use_fund_expenses=True, fund_expense=.01, market_period_selection=make_market_period_selection(equities=10.0, bonds=5.0))
    assert result["fund_expenses"][0, 1] == _money(5_400)
    assert result["post_tax_equity"][0, 1] == _money(326_700 * .9)
    assert result["post_tax_bonds"][0, 1] == _money(207_900 * .9)


def test_annual_rebalancing_follows_growth_and_the_withdrawal(run_retired):
    # 50,000 * 1.20 + 50,000 - 10,000 = 100,000, restored to the opening half-and-half mix.
    result = run_retired(h_assets=dict(equity_roth=50_000, bond_roth=50_000), withdrawal=10_000, rebalance_every_year=True,
                         market_period_selection=make_market_period_selection(equities=20.0))
    assert (result["roth_equity"][0, 1], result["roth_bonds"][0, 1]) == (_money(50_000), _money(50_000))
