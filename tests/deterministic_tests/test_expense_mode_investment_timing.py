"""Independent dollar oracles for the expense-mode annual transaction order.

Approved sequence: opening balances set RMD requirements and reportable distributions; total returns and then fund
expenses apply to every account; only afterwards do distributions, contributions, spending and taxes move cash.
Distributions stay invested, so they are taxed and reported but are never household cash.

Every expected value is plain arithmetic on the scenario inputs, never a production investment function. Withdrawal
mode keeps its earlier order until its own conversion, so these tests run expense mode only.
"""

import numpy as np
import pytest

from tests.architectural_helpers import make_market_period_selection, make_simulation


ACCOUNT_FIELDS = {"taxable": "post_tax_assets", "pre_tax": "pre_tax_assets", "roth": "roth_assets", "hsa": "hsa_assets"}
HOLDING_NAMES = {"taxable": "{}_post", "pre_tax": "{}_pre", "roth": "{}_roth", "hsa": "hsa_{}"}
MARKET_NAMES = {"equity": "equities", "bond": "bonds", "cash": "cash"}
DISTRIBUTION_FIELDS = {"equity": "qualified_equity_distributions", "bond": "bond_interest", "cash": "cash_interest"}
IN_RATE = .029


def _money(value):
    return pytest.approx(value, rel=0, abs=1e-6)


def _market(**percent):
    return make_market_period_selection(**percent)


def _uniform_market(percent, **others):
    return make_market_period_selection(equities=percent, bonds=percent, cash=percent, **others)


def _spending(cost):
    return [dict(start_year=2027, cost=cost)]


# Group 1: account equivalence.

@pytest.mark.parametrize("percent, closing", [(5.0, 1_010_000.0), (0.0, 960_000.0), (-20.0, 760_000.0)])
@pytest.mark.parametrize("asset", ["equity", "bond", "cash"])
@pytest.mark.parametrize("account", ["taxable", "pre_tax", "roth", "hsa"])
def test_every_account_and_asset_earns_the_same_return_before_the_same_spending(run_financial_case, account, asset, percent, closing):
    # 1,000,000 * (1 + return) - 40,000, e.g. 1,000,000 * 1.05 - 40,000 = 1,010,000. The 1.5% dividend yield is active
    # but must not matter: with taxes off, reportable income has no economic effect.
    result = run_financial_case(h_assets={HOLDING_NAMES[account].format(asset): 1_000_000}, expenses=_spending(40_000),
                                market_period_selection=_market(**{MARKET_NAMES[asset]: percent}), post_tax_equity_dividend_yield=.015)
    assert result["total_assets"][0] == _money([1_000_000, closing])
    for name, field in ACCOUNT_FIELDS.items():
        if name == account:
            assert result[field][0, 1] == _money(closing)
        else:
            assert result[field][0, 1] == 0.0
    assert result["cash_flow_shortfall"][0, 1] == _money(40_000)
    assert result["net_profit"][0, 1] == _money(-40_000)
    assert result["taxes"][0, 1] == 0.0
    assert result["funding_gap"][0, 1] == 0.0


# Group 2: multiyear equivalence.

@pytest.mark.parametrize("asset", ["equity", "bond", "cash"])
@pytest.mark.parametrize("account", ["taxable", "pre_tax", "roth", "hsa"])
def test_every_account_follows_the_same_thirty_year_recurrence(run_financial_case, account, asset):
    result = run_financial_case(h_assets={HOLDING_NAMES[account].format(asset): 1_000_000}, expenses=_spending(40_000), years_to_simulate=30,
                                market_period_selection=_market(**{MARKET_NAMES[asset]: 5.0}), post_tax_equity_dividend_yield=.015)
    expected = [1_000_000.0]
    for _ in range(30):
        expected.append(expected[-1] * 1.05 - 40_000)
    assert expected[-1] == pytest.approx(1_664_388.48, rel=0, abs=.005)
    assert result[ACCOUNT_FIELDS[account]][0] == _money(expected)
    assert result["total_assets"][0] == _money(expected)


# Group 3: dividend reinvestment.

def test_reinvested_dividend_is_part_of_the_total_return_not_an_extra_deposit(run_financial_case):
    # Depositing the 1,500 dividend and growing it at the 8.5% price return produced the former 110,127.50.
    result = run_financial_case(h_assets=dict(equity_post=100_000), market_period_selection=_market(equities=10.0),
                                post_tax_equity_dividend_yield=.015)
    assert result["total_assets"][0] == _money([100_000, 110_000])
    assert result["post_tax_equity"][0, 1] == _money(110_000)
    assert result["post_tax_cash"][0, 1] == 0.0
    assert result["qualified_equity_distributions"][0, 1] == _money(1_500)
    assert result["gross_income"][0, 1] == _money(1_500)
    assert result["net_profit"][0, 1] == _money(0)


@pytest.mark.parametrize("percent, reported", [(10.0, 1_500.0), (-50.0, 1_500.0), (-99.0, 1_000.0), (-100.0, 0.0)])
def test_reported_dividend_never_exceeds_what_a_loss_leaves(run_financial_case, percent, reported):
    # After a 99% loss 1,000 remains, so at most 1,000 can have been distributed. The balance is the total return alone.
    result = run_financial_case(h_assets=dict(equity_post=100_000), market_period_selection=_market(equities=percent),
                                post_tax_equity_dividend_yield=.015)
    assert result["qualified_equity_distributions"][0, 1] == _money(reported)
    assert result["total_assets"][0, 1] == _money(100_000 * (1 + percent / 100))
    assert result["net_profit"][0, 1] == _money(0)


# Group 4: preservation of asset allocation.

@pytest.mark.parametrize("spending, equities, bonds", [(0, 550_000, 525_000), (43_000, 528_000, 504_000)])
@pytest.mark.parametrize("couple", [False, True], ids=["single", "couple"])
def test_returns_stay_in_the_asset_that_earned_them_and_spending_is_drawn_pro_rata(run_financial_case, couple, spending, equities, bonds):
    # 500,000 at 10% and 500,000 at 5% give 1,075,000. Spending 43,000 is 4% of it, so each holding falls by 4%.
    holdings = dict(h_assets=dict(equity_post=500_000, bond_post=500_000))
    if couple:
        holdings = dict(h_assets=dict(equity_post=500_000), w_assets=dict(bond_post=500_000))
    result = run_financial_case(**holdings, expenses=_spending(spending), second_person_enabled=couple,
                                market_period_selection=_market(equities=10.0, bonds=5.0), post_tax_equity_dividend_yield=.015)
    assert result["post_tax_equity"][0, 1] == _money(equities)
    assert result["post_tax_bonds"][0, 1] == _money(bonds)
    assert result["post_tax_cash"][0, 1] == 0.0
    assert result["total_assets"][0, 1] == _money(equities + bonds)
    assert result["bond_interest"][0, 1] == _money(25_000)
    assert result["qualified_equity_distributions"][0, 1] == _money(7_500)


# Group 5: contributions and surplus income.

def test_contributions_and_surplus_earn_nothing_in_their_deposit_year_and_a_full_return_afterwards(run_financial_case):
    # Each year adds 14,000 to pre-tax, 4,000 to HSA, 5,000 to Roth and a cash surplus to savings:
    # 60,000 wages - 10,000 employee 401(k) - 3,000 employee HSA - 5,000 Roth - 30,000 spending = 12,000.
    # The 10,000 of taxable interest in year 1 stays in its account and must not enlarge the 12,000.
    result = run_financial_case(
        husband=dict(income=60_000, annual_401k_contribution=10_000, annual_employer_match=4_000, annual_hsa_contribution=3_000,
                     annual_hsa_employer_contribution=1_000),
        h_assets=dict(cash_pre=100_000, cash_post=100_000, cash_roth=100_000, hsa_cash=100_000), years_to_simulate=3,
        market_period_selection=_uniform_market(10.0), expenses=_spending(30_000),
        roth_flows=[dict(name="Annual Roth IRA", owner="husband", type="roth_ira_contribution", enabled=True, amount=5_000, start_age=41,
                         end_age=50, inflation_adjustment_pct=0)])
    for account, deposit in [("pre_tax", 14_000), ("hsa", 4_000), ("roth", 5_000), ("taxable", 12_000)]:
        expected = [100_000.0]
        for _ in range(3):
            expected.append(expected[-1] * 1.10 + deposit)
        assert expected[1] == _money(110_000 + deposit)
        assert result[ACCOUNT_FIELDS[account]][0] == _money(expected), account
    assert result["cash_interest"][0, 1] == _money(10_000)
    assert result["net_profit"][0, 1:] == _money([12_000] * 3)
    assert result["cash_flow_shortfall"][0] == _money([0] * 4)


def test_first_surplus_deposit_into_an_empty_household_earns_from_the_next_year(run_financial_case):
    # Year 1 deposits 10,000 with no growth; afterwards 10,000 * 1.10 + 10,000 = 21,000, then 33,100. The interest
    # reported each year is the return on the opening balance only.
    result = run_financial_case(husband=dict(income=10_000), years_to_simulate=3, market_period_selection=_uniform_market(10.0))
    assert result["post_tax_assets"][0] == _money([0, 10_000, 21_000, 33_100])
    assert result["cash_interest"][0] == _money([0, 0, 1_000, 2_100])


# Group 6: RMD and QCD timing. Age 75 uses the uniform lifetime divisor 24.6, so 246,000 requires 10,000.

def _qcd_settings(**amounts):
    settings = make_simulation().qcd_settings
    for owner, amount in amounts.items():
        settings[owner].update(enabled=True, amount=amount)
    return settings


@pytest.mark.parametrize("percent, qcd, given, taxable, closing", [
    # Gains and losses never change the 10,000 requirement; 246,000 * 1.10 - 10,000 = 260,600.
    (10.0, 0, 0, 10_000, 260_600),
    (-50.0, 0, 0, 10_000, 113_000),
    # A QCD offsets the requirement dollar for dollar, and one above it leaves nothing taxable.
    (10.0, 4_000, 4_000, 6_000, 260_600),
    (10.0, 15_000, 15_000, 0, 255_600),
    # 246,000 * .03 = 7,380 survives a 97% loss: the charity is paid first and the RMD takes only what remains.
    (-97.0, 0, 0, 7_380, 0),
    (-97.0, 5_000, 5_000, 2_380, 0),
    (-97.0, 9_000, 7_380, 0, 0),
    (-100.0, 5_000, 0, 0, 0),
])
def test_rmd_requirement_uses_opening_balance_but_distributions_follow_the_return(run_financial_case, percent, qcd, given, taxable, closing):
    result = run_financial_case(husband=dict(age=74, retire_age=60), h_assets=dict(equity_pre=246_000), include_rmd=True,
                                qcd_settings=_qcd_settings(husband=qcd), market_period_selection=_market(equities=percent))
    assert result["rmd_husband"][0, 1] == _money(10_000)
    assert result["qcd_husband"][0, 1] == _money(given)
    assert result["qcd_rmd_offset_husband"][0, 1] == _money(min(given, 10_000))
    assert result["taxable_rmd_husband"][0, 1] == _money(taxable)
    assert result["breakdown_by_class"]["rmd"][0, 1] == _money(taxable)
    assert result["magi"][0, 1] == _money(taxable)
    assert result["pre_tax_assets"][0, 1] == _money(closing)
    # The distribution reaches savings at year end, after the annual return.
    assert result["post_tax_assets"][0, 1] == _money(taxable)


def test_next_rmd_requirement_uses_the_actual_closing_balance_after_a_loss(run_financial_case):
    # The age-76 divisor is 23.7. A 50% loss leaves 123,000 - 10,000 = 113,000, which sets the second requirement.
    result = run_financial_case(husband=dict(age=74, retire_age=60), h_assets=dict(equity_pre=246_000), include_rmd=True, years_to_simulate=2,
                                market_period_selection=_market(equities=-50.0))
    second = 113_000 / 23.7
    assert result["rmd_husband"][0] == _money([0, 10_000, second])
    assert result["pre_tax_assets"][0] == _money([246_000, 113_000, 113_000 * .5 - second])
    assert result["post_tax_assets"][0] == _money([0, 10_000, 10_000 + second])


def test_each_spouse_is_capped_by_their_own_account_and_only_actual_distributions_are_taxed(run_financial_case):
    # You lose 97% of equities, leaving 7,380 for a 2,000 QCD and a 5,380 RMD. The Spouse's 492,000 of bonds gain 5%:
    # requirement 20,000, QCD 5,000, taxable 15,000. The Spouse's assets never cover the other account's shortfall.
    result = run_financial_case(husband=dict(age=74, retire_age=60), wife=dict(age=74, retire_age=60), second_person_enabled=True,
                                h_assets=dict(equity_pre=246_000), w_assets=dict(bond_pre=492_000), include_rmd=True,
                                qcd_settings=_qcd_settings(husband=2_000, wife=5_000), calculate_state_taxes=True, state_of_residence="IN",
                                market_period_selection=_market(equities=-97.0, bonds=5.0))
    assert (result["rmd_husband"][0, 1], result["rmd_wife"][0, 1]) == (_money(10_000), _money(20_000))
    assert (result["qcd_husband"][0, 1], result["qcd_wife"][0, 1]) == (_money(2_000), _money(5_000))
    assert (result["taxable_rmd_husband"][0, 1], result["taxable_rmd_wife"][0, 1]) == (_money(5_380), _money(15_000))
    assert result["pre_tax_equity"][0, 1] == _money(0)
    assert result["pre_tax_bonds"][0, 1] == _money(492_000 * 1.05 - 20_000)
    # Indiana taxes the 20,380 actually received less the joint exemption of 2,000, not the 23,000 still required.
    state = (20_380 - 2_000) * IN_RATE
    assert result["magi"][0, 1] == _money(20_380)
    assert result["state_income_tax"][0, 1] == _money(state)
    assert result["post_tax_assets"][0, 1] == _money(20_380 - state)


# Group 7: taxes and investment income. 2027 Single values at 0% inflation: deduction 16,600; 10% to 12,800, 12% to
# 52,025, 22% above. Indiana is 2.9% of federal AGI after a 1,000 exemption.

def test_tax_on_reinvested_interest_is_paid_by_a_portfolio_withdrawal(run_financial_case):
    # 80,000 of interest is taxable but supplies no cash, so the whole tax is drawn from savings.
    federal = 1_280 + (52_025 - 12_800) * .12 + (80_000 - 16_600 - 52_025) * .22
    state = (80_000 - 1_000) * IN_RATE
    case = dict(h_assets=dict(bond_post=1_000_000, cash_roth=50_000), market_period_selection=_market(bonds=8.0))
    result = run_financial_case(**case, calculate_income_taxes=True, calculate_state_taxes=True, state_of_residence="IN")
    assert federal == _money(8_489.5)
    assert result["bond_interest"][0, 1] == _money(80_000)
    assert result["magi"][0, 1] == _money(80_000)
    assert result["federal_ordinary_tax"][0, 1] == _money(federal)
    assert result["state_income_tax"][0, 1] == _money(state)
    assert result["cash_flow_shortfall"][0, 1] == _money(federal + state)
    assert result["net_profit"][0, 1] == _money(-federal - state)
    assert result["post_tax_bonds"][0, 1] == _money(1_080_000 - federal - state)
    assert result["roth_assets"][0, 1] == _money(50_000)
    # A savings draw is not taxable, so it creates no further tax to fund.
    assert result["final_tax_delta"][0, 1] == 0.0

    untaxed = run_financial_case(**case)
    for field in ("taxes", "federal_ordinary_tax", "federal_qualified_dividend_tax", "state_income_tax", "payroll_tax", "cash_flow_shortfall"):
        assert untaxed[field][0, 1] == 0.0, field
    assert untaxed["post_tax_assets"][0, 1] == _money(1_080_000)


def test_reinvested_dividends_are_taxed_once_and_never_deposited_beside_a_pension(run_financial_case):
    # The 100,000 pension fills the ordinary bands to 83,400, above the 0% dividend band, so 15,000 of dividends is taxed
    # at 15%. Only the pension less tax is deposited: 1,000,000 * 1.10 + 100,000 - taxes.
    result = run_financial_case(husband=dict(pension=100_000, pension_age=40), h_assets=dict(equity_post=1_000_000),
                                market_period_selection=_market(equities=10.0), post_tax_equity_dividend_yield=.015,
                                calculate_income_taxes=True, calculate_state_taxes=True, state_of_residence="IN")
    ordinary = 1_280 + (52_025 - 12_800) * .12 + (83_400 - 52_025) * .22
    taxes = ordinary + 15_000 * .15 + (115_000 - 1_000) * IN_RATE
    assert result["federal_ordinary_tax"][0, 1] == _money(ordinary)
    assert result["federal_qualified_dividend_tax"][0, 1] == _money(2_250)
    assert result["taxes"][0, 1] == _money(taxes)
    assert result["magi"][0, 1] == _money(115_000)
    assert result["net_profit"][0, 1] == _money(100_000 - taxes)
    assert result["total_assets"][0, 1] == _money(1_200_000 - taxes)


def test_taxable_draw_after_reinvested_interest_is_grossed_up_by_the_tax_funding_closure(run_financial_case):
    # Savings of 100,000 grow to 108,000; the 8,000 of interest is taxable but not cash. Spending 150,000 empties savings
    # and needs a pre-tax draw W that also pays its own tax:
    #   W = 150,000 - 108,000 + federal + state, with taxable income 8,000 + W - 16,600 in the 12% band
    #   federal = 1,280 + .12 * (8,000 + W - 16,600 - 12,800), state = .029 * (8,000 + W - 1,000)
    draw = (42_000 + 1_280 - .12 * 21_400 + IN_RATE * 7_000) / (1 - .12 - IN_RATE)
    federal = 1_280 + .12 * (draw - 21_400)
    state = IN_RATE * (draw + 7_000)
    assert 12_800 < draw - 8_600 < 52_025
    result = run_financial_case(h_assets=dict(bond_post=100_000, cash_pre=1_000_000), expenses=_spending(150_000),
                                market_period_selection=_market(bonds=8.0), calculate_income_taxes=True, calculate_state_taxes=True,
                                state_of_residence="IN")
    # CF-01 funds the tax to within its 1 USD tolerance; at this constant marginal rate the solution is exact.
    assert result["emergency_pre_tax_used"][0, 1] == _money(draw)
    assert result["magi"][0, 1] == _money(8_000 + draw)
    assert result["federal_ordinary_tax"][0, 1] == _money(federal)
    assert result["state_income_tax"][0, 1] == _money(state)
    # Before the draw only the 203 of state tax on the interest is due; the closure funds the rest.
    assert result["final_tax_delta_deducted"][0, 1] == _money(federal + state - 7_000 * IN_RATE)
    assert result["final_tax_delta_uncovered"][0, 1] == 0.0
    assert result["funding_gap"][0, 1] == 0.0
    assert result["post_tax_assets"][0, 1] == _money(0)
    assert result["pre_tax_assets"][0, 1] == _money(1_000_000 - draw)
    assert result["cash_flow_shortfall"][0, 1] == _money(108_000 + draw)
    assert result["total_assets"][0, 1] == _money(1_108_000 - 150_000 - federal - state)


# Group 8: fund expenses.

@pytest.mark.parametrize("percent", [5.0, 0.0, -20.0])
@pytest.mark.parametrize("asset", ["equity", "bond", "cash"])
@pytest.mark.parametrize("account", ["taxable", "pre_tax", "roth", "hsa"])
def test_fund_expense_follows_growth_and_precedes_spending_in_every_account(run_financial_case, account, asset, percent):
    # The fee is charged on the grown balance before 40,000 leaves; real estate grows by 4% and is never charged.
    result = run_financial_case(h_assets={HOLDING_NAMES[account].format(asset): 1_000_000, "real_estate": 500_000}, years_to_simulate=3,
                                expenses=_spending(40_000), use_fund_expenses=True, fund_expense=.01, include_realestate=True,
                                post_tax_equity_dividend_yield=.015,
                                market_period_selection=_market(**{MARKET_NAMES[asset]: percent}, real_estate=4.0))
    growth = 1 + percent / 100
    balances, fees, estate = [1_000_000.0], [0.0], [500_000.0]
    for _ in range(3):
        fees.append(balances[-1] * growth * .01)
        balances.append(balances[-1] * growth * .99 - 40_000)
        estate.append(estate[-1] * 1.04)
    assert result[ACCOUNT_FIELDS[account]][0] == _money(balances)
    assert result["fund_expenses"][0] == _money(fees)
    assert result["real_estate"][0] == _money(estate)
    assert result["total_assets"][0] == _money(np.add(balances, estate))
    # The first-year distribution of the opening 1,000,000 is reported less its own fee, and never below zero. At 5% growth the
    # fee is 10,500, so the 15,000 dividend becomes 4,500 and 50,000 of interest becomes 39,500.
    if account == "taxable":
        distributed = percent / 100 * 1_000_000
        if asset == "equity":
            distributed = 15_000
        assert result[DISTRIBUTION_FIELDS[asset]][0, 1] == _money(max(distributed - fees[1], 0))


def test_couple_fees_cover_both_portfolios_once(run_financial_case):
    result = run_financial_case(h_assets=dict(equity_pre=300_000, real_estate=200_000), w_assets=dict(bond_roth=200_000, real_estate=100_000),
                                second_person_enabled=True, use_fund_expenses=True, fund_expense=.01, include_realestate=True,
                                market_period_selection=_market(equities=10.0, bonds=5.0))
    assert result["fund_expenses"][0, 1] == _money(3_300 + 2_100)
    assert result["pre_tax_assets"][0, 1] == _money(326_700)
    assert result["roth_assets"][0, 1] == _money(207_900)
    assert result["real_estate"][0, 1] == _money(300_000)
