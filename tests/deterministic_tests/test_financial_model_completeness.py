"""Financial events the simulator must recognize, with expected amounts derived by hand.

Investments are bought inside the simulation, so their cost is known under any basis method. Tests whose docstring starts
with an FA identifier demonstrate an omission reported in codex_reports/financial_model_completeness_audit_20261229.md
and fail until production recognizes that event. The remaining tests protect behavior that is already correct.
"""

import numpy as np
import pytest

from tests.architectural_helpers import install_market_path_generator


PURCHASE = 1_000_000
STOCK = dict(sim_initial_allocation_mode="custom", custom_stock=1.0, custom_bonds=0.0, custom_cash=0.0, rebalance_every_year=True)


@pytest.fixture
def run_market(run_financial_case, monkeypatch):
    """Run the full simulation on stated annual (stock, bond, cash) returns with no inflation or fees."""
    def run(returns, **settings):
        def generate(sim_config, years_to_simulate, sim_index=None, run_context=None):
            path = {name: np.zeros(years_to_simulate + 1) for name in ("eq", "bd", "cs", "re")}
            for year, annual in enumerate(returns, start=1):
                for name, value in zip(("eq", "bd", "cs"), annual):
                    path[name][year] = value
            return path

        install_market_path_generator(monkeypatch, generate)
        settings.setdefault("calculate_income_taxes", True)
        return run_financial_case(years_to_simulate=len(returns), **settings)

    return run


@pytest.fixture
def run_purchase(run_market):
    """Invest $1,000,000 of untaxed cash at the end of year 1. Year 2 is the first year of returns."""
    def run(returns, **settings):
        purchase = dict(owner="husband", name="Purchase", amount=PURCHASE, start_age=41, end_age=41, taxable=False,
                        enabled=True, inflation_adjustment_pct=0.0)
        settings.setdefault("husband", dict(age=40))
        core = run_market([(0, 0, 0)] + returns, special_income_streams=[purchase], **{**STOCK, **settings})
        assert core["post_tax_assets"][0, 1] == pytest.approx(PURCHASE)
        return core

    return run


def sell_in_year_3(amount):
    return [dict(start_year=2029, end_year=2029, cost=amount)]


@pytest.mark.parametrize("expense_mode", [True, False])
def test_liquidating_an_appreciated_taxable_investment_recognizes_the_gain(run_purchase, expense_mode):
    """FA-01: stock bought for $1,000,000 and sold two years later for $2,000,000 has a $1,000,000 gain."""
    settings = dict(expenses=sell_in_year_3(2 * PURCHASE))
    if not expense_mode:
        settings = dict(husband=dict(age=40, retire_age=43), always_use_expense_mode=False,
                        retirement_withdraw_mode="Fixed Dollar Amount", retirement_withdraw_dollars=2 * PURCHASE)
    core = run_purchase([(1.0, 0, 0), (0, 0, 0)], **settings)
    assert core["post_tax_assets"][0, 3] == pytest.approx(0.0, abs=1e-6)
    assert core["federal_agi"][0, 2] == pytest.approx(0.0)
    assert core["federal_agi"][0, 3] == pytest.approx(1_000_000)


def test_rebalancing_out_of_appreciated_stock_recognizes_the_gain(run_purchase):
    """FA-01: $500,000 of stock gains 50% beside $500,000 of bonds. Restoring 50/50 sells $125,000, one third of it gain.

    The gain is small enough to owe no tax, so paying tax cannot change the balances being checked.
    """
    core = run_purchase([(0.5, 0, 0)], custom_stock=0.5, custom_bonds=0.5)
    assert core["post_tax_equity"][0, 2] == pytest.approx(625_000)
    assert core["federal_agi"][0, 2] == pytest.approx(125_000 / 3)


def test_stock_sold_to_pay_tax_recognizes_its_own_gain(run_purchase):
    """FA-01: tax on a Roth conversion is paid from stock that has doubled, so half of whatever is sold is gain."""
    conversion = dict(owner="husband", name="Conversion", type="roth_conversion", amount=500_000, start_age=43, end_age=43,
                      enabled=True, inflation_adjustment_pct=0.0)
    core = run_purchase([(1.0, 0, 0), (0, 0, 0)], h_assets=dict(equity_pre=500_000), roth_flows=[conversion])
    sold = 2 * PURCHASE - core["post_tax_assets"][0, 3]
    assert sold == pytest.approx(core["taxes"][0, 3], abs=1.0)
    assert sold > 100_000
    assert core["federal_agi"][0, 3] == pytest.approx(500_000 + sold / 2, abs=1.0)


@pytest.mark.parametrize("couple,bonds,ordinary_tax,investment_tax", [
    # Single, 2027: 500,000 - 16,600 = 483,400 taxable. 3.8% applies to 500,000 - 200,000.
    (False, 10_000_000, 1_280 + 4_707 + 12_562 + 23_808 + 17_992 + 76_597.50, 11_400),
    # Joint, 2027: 500,000 - 33,200 = 466,800 taxable. 3.8% applies to 500,000 - 250,000.
    (True, 10_000_000, 2_560 + 9_414 + 25_124 + 47_616 + 16_048, 9_500),
    # Joint income of 250,000 is at the threshold: 216,800 taxable, 112,750 of it at 22%, and nothing extra.
    (True, 5_000_000, 2_560 + 9_414 + 24_805, 0),
])
def test_high_investment_income_owes_net_investment_income_tax(run_market, couple, bonds, ordinary_tax, investment_tax):
    """FA-02: 26 U.S.C. 1411 adds 3.8% of investment income above fixed $200,000 and $250,000 thresholds."""
    people = dict(husband=dict(age=60), wife=dict(age=60), second_person_enabled=couple)
    core = run_market([(0, 0.05, 0)], h_assets=dict(bond_post=bonds), **people)
    assert core["federal_agi"][0, 1] == pytest.approx(0.05 * bonds)
    assert core["taxes"][0, 1] == pytest.approx(ordinary_tax + investment_tax)


@pytest.mark.parametrize("age,additional_rate", [(50, 0.10), (60, 0.0)])
def test_early_traditional_withdrawal_owes_the_additional_tax(run_market, age, additional_rate):
    """FA-03: 26 U.S.C. 72(t) adds 10% before age 59 1/2. Age 50 precedes the age 55 separation exception."""
    core = run_market([(0, 0, 0)], husband=dict(age=age - 1), h_assets=dict(cash_pre=1_000_000),
                      expenses=[dict(start_year=2027, cost=50_000)])
    drawn = core["pre_tax_withdrawals"][0, 1]
    # 2027 single brackets: 10% of the first 12,800 above the 16,600 deduction, then 12% up to a draw of 68,625.
    assert drawn < 68_625
    income_tax = 1_280 + 0.12 * (drawn - 16_600 - 12_800)
    assert drawn == pytest.approx(50_000 + core["taxes"][0, 1], abs=1.0)
    assert core["taxes"][0, 1] == pytest.approx(income_tax + additional_rate * drawn, abs=1.0)


def test_return_of_principal_is_not_income(run_purchase):
    core = run_purchase([(0, 0, 0), (0, 0, 0)], expenses=sell_in_year_3(PURCHASE))
    assert core["post_tax_assets"][0, 3] == pytest.approx(0.0, abs=1e-6)
    assert core["federal_agi"][0].tolist() == [0.0] * 4
    assert core["funding_gap"][0, 3] == pytest.approx(0.0, abs=1e-6)


def test_reinvested_distributions_are_taxed_once(run_purchase):
    """The whole 1.5% return is distributed and reinvested, so liquidation adds no gain to the two distributions."""
    core = run_purchase([(0.015, 0, 0), (0.015, 0, 0)], post_tax_equity_dividend_yield=0.015, expenses=sell_in_year_3(1_030_225))
    assert core["post_tax_assets"][0, 3] == pytest.approx(0.0, abs=1e-6)
    np.testing.assert_allclose(core["federal_agi"][0], [0, 0, 15_000, 15_225], atol=1e-6)


@pytest.mark.parametrize("annual_return", [1.0, -0.4])
def test_unsold_price_changes_are_not_income(run_purchase, annual_return):
    core = run_purchase([(annual_return, 0, 0)])
    assert core["post_tax_assets"][0, 2] == pytest.approx(PURCHASE * (1 + annual_return))
    assert core["federal_agi"][0, 2] == 0.0


@pytest.mark.parametrize("account", ["equity_post", "equity_pre", "equity_roth", "hsa_equity"])
def test_every_account_type_has_the_same_economics_without_tax(run_market, account):
    """$1,000,000 gains 50%, loses 0.4% to fees, pays $200,000, loses 20%, then loses 0.4% to fees."""
    core = run_market([(0.5, 0, 0), (-0.2, 0, 0)], h_assets={account: 1_000_000}, calculate_income_taxes=False,
                      post_tax_equity_dividend_yield=0.015, use_fund_expenses=True, fund_expense=0.004,
                      expenses=[dict(start_year=2027, end_year=2027, cost=200_000)])
    first = 1_500_000 * 0.996 - 200_000
    np.testing.assert_allclose(core["total_assets"][0], [1_000_000, first, first * 0.8 * 0.996])
