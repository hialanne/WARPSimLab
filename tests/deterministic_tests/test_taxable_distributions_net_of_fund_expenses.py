"""Hand-calculated dollars for taxable distributions net of fund expenses, through the complete simulation.

Each asset's fee, charged on its grown balance, reduces only that asset's taxable distribution and never below zero. Bond
interest is the average bond return of the market period, whatever bonds return in a particular year. Paths of every
simulation method are checked in tests/invariant_tests/test_mixed_account_ledgers.py.
"""

import pytest

from tests.architectural_helpers import make_market_period_selection


# 2027 Single values at 0% inflation: deduction 16,600; 10% to 12,800, 12% to 52,025, 22% above. Indiana takes 2.9% of
# federal AGI above 1,000.
TAXED = dict(calculate_income_taxes=True, calculate_state_taxes=True, state_of_residence="IN")
IN_RATE = .029


def _money(value):
    return pytest.approx(value, rel=0, abs=1e-6)


@pytest.mark.parametrize("fees, interest, fee, federal", [
    (False, 80_000, 0, 1_280 + 39_225 * .12 + (80_000 - 68_625) * .22),
    # 1% of the grown 1,080,000 is 10,800, which leaves 69,200 of interest to tax.
    (True, 69_200, 10_800, 1_280 + 39_225 * .12 + (69_200 - 68_625) * .22),
], ids=["no-fees", "fees"])
@pytest.mark.parametrize("expense_mode", [True, False])
def test_bond_interest_is_taxed_after_its_fund_expense(run_financial_case, expense_mode, fees, interest, fee, federal):
    settings = dict(expenses=[dict(start_year=2027, cost=40_000)])
    if not expense_mode:
        settings = dict(husband=dict(age=60, retire_age=60), always_use_expense_mode=False, retirement_withdraw_mode="Fixed Dollar Amount",
                        retirement_withdraw_dollars=40_000)
    result = run_financial_case(h_assets=dict(bond_post=1_000_000), market_period_selection=make_market_period_selection(bonds=8.0),
                                use_fund_expenses=fees, fund_expense=.01, **TAXED, **settings)
    state = (interest - 1_000) * IN_RATE
    assert result["bond_interest"][0, 1] == _money(interest)
    assert result["federal_agi"][0, 1] == result["magi"][0, 1] == _money(interest)
    assert result["fund_expenses"][0, 1] == _money(fee)
    assert result["federal_ordinary_tax"][0, 1] == _money(federal)
    assert result["state_income_tax"][0, 1] == _money(state)
    # Expense Mode draws the tax beside the spending. The scheduled withdrawal already includes it.
    closing = 1_080_000 - fee - 40_000
    if expense_mode:
        closing -= federal + state
    else:
        assert result["net_profit"][0, 1] == _money(40_000 - federal - state)
    assert result["post_tax_assets"][0, 1] == _money(closing)


def test_dividend_is_taxed_after_its_fund_expense(run_financial_case):
    # Fee 1% of 1,100,000 = 11,000, so 4,000 of the 15,000 dividend is taxed, at 15% beside a 100,000 pension.
    result = run_financial_case(husband=dict(pension=100_000, pension_age=40), h_assets=dict(equity_post=1_000_000), use_fund_expenses=True,
                                fund_expense=.01, market_period_selection=make_market_period_selection(equities=10.0),
                                post_tax_equity_dividend_yield=.015, **TAXED)
    assert result["qualified_equity_distributions"][0, 1] == _money(4_000)
    assert result["federal_qualified_dividend_tax"][0, 1] == _money(600)
    assert result["federal_ordinary_tax"][0, 1] == _money(1_280 + 39_225 * .12 + (83_400 - 52_025) * .22)
    assert result["state_income_tax"][0, 1] == _money(103_000 * IN_RATE)
    assert result["post_tax_assets"][0, 1] == _money(1_089_000 + 100_000 - result["taxes"][0, 1])


def test_a_fee_above_one_yield_does_not_reduce_another_distribution(run_financial_case):
    # A 2% fee takes 22,000 of stock, 20,800 of bonds and 20,200 of cash. Only bond interest exceeds its own fee.
    result = run_financial_case(h_assets=dict(equity_post=1_000_000, bond_post=1_000_000, cash_post=1_000_000), use_fund_expenses=True,
                                fund_expense=.02, market_period_selection=make_market_period_selection(equities=10.0, bonds=4.0, cash=1.0),
                                post_tax_equity_dividend_yield=.015, **TAXED)
    assert result["fund_expenses"][0, 1] == _money(63_000)
    assert result["qualified_equity_distributions"][0, 1] == 0
    assert result["cash_interest"][0, 1] == 0
    assert result["bond_interest"][0, 1] == _money(19_200)
    assert result["federal_agi"][0, 1] == _money(19_200)


@pytest.mark.parametrize("fees", [False, True])
def test_bond_interest_continues_through_a_market_downturn(run_financial_case, fees):
    # The downturn replaces the annual bond return of a deterministic run. The 3% interest assumption stays, less the actual fee.
    result = run_financial_case(husband=dict(age=60, retire_age=60), h_assets=dict(bond_post=1_000_000), years_to_simulate=6,
                                market_period_selection=make_market_period_selection(bonds=3.0), use_fund_expenses=fees, fund_expense=.01,
                                sequence_risk_enabled=True, sequence_risk_timing="Early downturn", sequence_risk_length="Medium",
                                sequence_risk_depth="Moderate")
    balances = result["post_tax_bonds"][0]
    charged = result["fund_expenses"][0]
    grown = balances + charged
    losses = 0
    for year in range(1, 7):
        losses += grown[year] < balances[year - 1]
        assert result["bond_interest"][0, year] == _money(.03 * balances[year - 1] - charged[year])
    assert result["sequence_risk_active"][0]
    assert 0 < losses < 6
    assert (charged[1:] > 0).all() == fees
