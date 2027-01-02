"""Simulation Summary dollars from complete simulations, compared with hand calculations.

Simulations start in 2026 and unless stated otherwise have no inflation, so 2027 (simulation year 1) uses the published
2027 federal parameters unscaled. A Single return deducts 16,600, plus 2,100 at age 65, and is taxed at 10% up to 12,800, 12%
up to 52,025 and 22% up to 109,125. Qualified distributions are taxed at 15% above 51,050. Indiana taxes AGI above 1,000 at 2.9%.
At age 75 the uniform lifetime divisor is 24.6, so an IRA of 24.6 times an amount requires exactly that amount.
"""

from types import SimpleNamespace

import numpy as np
import pytest

from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
from src.warpsimlab.sim.simulation import run_pipeline
from tests.architectural_helpers import make_execution_case, make_market_period_selection, make_person, make_portfolio, make_simulation
from tests.summary_dialog_helpers import dollars, read_summary_tabs


DIVISOR_75 = 24.6
TO_12, TO_22 = 1_280, 1_280 + (52_025 - 12_800) * .12
ACCOUNTS = ("pre_tax_assets", "post_tax_assets", "roth_assets", "hsa_assets")
INCOME_SOURCES = ("Taxable Wages", "Taxable Social Security", "Pensions and Annuities", "Taxable RMDs", "Other Tax-Deferred Withdrawals",
                  "Roth Conversions", "Interest Income", "Qualified Equity Distributions", "Other Taxable Income")
OBLIGATIONS = ("Federal Ordinary Income Tax", "Federal Qualified Distribution Tax", "State Income Tax", "Payroll Taxes")
WITHDRAWAL_MODE = dict(always_use_expense_mode=False, retirement_withdraw_mode="Fixed Dollar Amount")


def _flow(kind, amount, owner="husband"):
    return dict(name=kind, owner=owner, type=kind, enabled=True, amount=amount, start_age=1, end_age=120, inflation_adjustment_pct=0)


def _special(amount, taxable):
    return dict(name="Special", owner="husband", amount=amount, start_age=1, end_age=120, taxable=taxable, enabled=True,
                adjustment_mode="inflation", adjustment_pct=0.0)


def _charity(amount):
    settings = make_simulation().qcd_settings
    settings["husband"].update(enabled=True, amount=amount)
    return settings


def _shown(value, abs=.5):
    return pytest.approx(value, rel=0, abs=abs)


def _amounts(rows, column=0):
    """Displayed dollars by label for one column, without rows that do not apply or are percentages."""
    return {label: dollars(texts[column]) for label, texts in rows.items() if texts[column].startswith("$")}


@pytest.fixture
def run_summary(monkeypatch):
    def run(assets, *, person=None, spouse=None, spouse_assets=None, expenses=0, health_expenses=0, **settings):
        budget = DynamicExpenses()
        budget.add_expense(2026, expenses)
        budget.add_expense(2026, health_expenses, is_hsa_eligible=True)
        people = [make_person(**dict(dict(age=60, retire_age=50), **(values or {}))) for values in (person, spouse)]
        config = make_simulation(sim_type="summary_sim", second_person_enabled=spouse is not None, **settings)
        portfolios = [make_portfolio(**assets), make_portfolio(**(spouse_assets or {}))]
        results = run_pipeline(*portfolios, *people, budget, config, force_num_sims=1)["summary_results"]
        return SimpleNamespace(results=results, **vars(read_summary_tabs(monkeypatch, results, *people, config)))

    return run


def _assert_reconciled(results):
    """Every nominal year: opening + gains - fees + deposits - withdrawals = closing. A final snapshot has no activity."""
    balances = sum(results[name] for name in ACCOUNTS)
    activity = results["investment_gains"] - results["fund_expenses"] + results["portfolio_deposits"] - results["portfolio_withdrawals"]
    np.testing.assert_allclose(balances[:-1] + activity[1:], balances[1:], rtol=0, atol=1e-6 + 1e-12 * balances.max())
    if results["terminal_year"] >= 0:
        for name in ("investment_gains", "fund_expenses", "portfolio_deposits", "portfolio_withdrawals", "taxes", "expenses"):
            assert results[name][-1] == 0, name


def _asset_cash(cash):
    """The asset funding row is named for the portfolio, or for all assets when real estate can also be spent."""
    label, = {"Cash from Portfolio", "Cash from Assets"} & cash.keys()
    return cash[label]


def _assert_tabs_agree(summary):
    """Relationships between displayed amounts, allowing half a dollar of rounding for each amount involved."""
    for column in range(len(summary.years)):
        income, cash, taxes = (_amounts(rows, column) for rows in (summary.income, summary.cash, summary.taxes))
        assert sum(taxes[label] for label in INCOME_SOURCES) == _shown(taxes["Federal AGI"], 5)
        assert sum(taxes[label] for label in OBLIGATIONS) == _shown(taxes["Total Taxes"], 2.5)
        assert cash["Taxes"] == taxes["Total Taxes"]
        assert cash["Gross Household Income"] == income["Gross Household Income"]
        assert cash["RMDs"] == taxes["Taxable RMDs"]
        assert income["Pensions and Annuities"] == taxes["Pensions and Annuities"]
        assert taxes["Taxable Social Security"] <= .85 * income["Social Security"] + 1
        sources = cash["Gross Household Income"] + cash["RMDs"]
        if "Net Cash Flow" in cash:
            contributions = cash["Employee 401(k) / IRA Contributions"] + cash["Employee HSA Contributions"]
            uses = contributions + cash["Taxes"] + cash["Roth IRA Contributions"] + cash["Workplace Roth Contributions"]
            uses += cash["Medicare"] + cash["IRMAA"] + cash["Household Expenses"]
            assert sources - uses == _shown(cash["Net Cash Flow"], 5.5)
            funding = cash["HSA Payments"] + _asset_cash(cash) + cash["Funding Gap"]
            assert cash["Net Cash Flow"] + funding == _shown(cash["Returned to Savings"], 2.5)
        else:
            contributions = cash["Employee 401(k) / IRA and HSA"]
            uses = contributions + cash["Roth Contributions"] + cash["Taxes"] + cash["Medicare and IRMAA"]
            if "Available for Spending" in cash:
                sources += _asset_cash(cash)
                returned = cash.get("Returned to Savings", cash.get("Reinvested RMDs"))
                # A gap can come from the schedule as well as from mandatory costs, so it is excluded where cash remains.
                if cash["Available for Spending"] > 0:
                    assert sources - uses - returned == _shown(cash["Available for Spending"], 5)
                else:
                    assert sources - uses - returned + cash["Funding Gap"] >= -5
            else:
                net = cash["Net Cash Flow Before Retirement"]
                assert sources - uses - cash["Household Expenses"] == _shown(net, 5)
                assert net + cash["HSA Payments"] + _asset_cash(cash) + cash["Funding Gap"] == _shown(cash["Returned to Savings"], 2.5)
        assert income["Gross Wages"] - contributions == _shown(taxes["Taxable Wages"], 1.5)


# Taxable income sources and tax obligations.

@pytest.mark.parametrize("pension, taxable_benefits", [
    (5_000, 0),
    # Half of 32,000 - 25,000 provisional income.
    (20_000, 3_500),
    # The 85% maximum.
    (100_000, 20_400)])
def test_partially_taxable_social_security(run_summary, pension, taxable_benefits):
    retiree = dict(age=66, ss=24_000, ss_age=67, pension=pension, pension_age=60)
    summary = run_summary({}, person=retiree, calculate_income_taxes=True)
    taxes = _amounts(summary.taxes)
    assert taxes["Taxable Social Security"] == taxable_benefits
    assert (taxes["Pensions and Annuities"], taxes["Federal AGI"]) == (pension, pension + taxable_benefits)
    income = max(0, pension + taxable_benefits - 16_600 - 2_100)
    tax = income * .10
    if income > 52_025:
        tax = TO_22 + (income - 52_025) * .22
    assert taxes["Total Taxes"] == taxes["Federal Ordinary Income Tax"] == _shown(tax)
    # The household receives the whole benefit.
    assert _amounts(summary.income)["Social Security"] == 24_000
    _assert_tabs_agree(summary)
    _assert_reconciled(summary.results)


def test_wages_are_gross_as_income_and_net_of_contributions_as_taxable_income(run_summary):
    worker = dict(retire_age=70, income=100_000, annual_401k_contribution=10_000, annual_employer_match=4_000,
                  annual_hsa_contribution=3_000, annual_hsa_employer_contribution=1_000)
    market = make_market_period_selection(equities=-20.0)
    summary = run_summary(dict(equity_pre=100_000), person=worker, expenses=50_000, calculate_income_taxes=True, calculate_payroll_taxes=True,
                          market_period_selection=market, use_fund_expenses=True, fund_expense=.005,
                          roth_flows=[_flow("roth_ira_contribution", 5_000)])
    # The 401(k) deferral is subject to payroll tax and the HSA contribution is not.
    federal = TO_22 + (87_000 - 16_600 - 52_025) * .22
    payroll = 97_000 * .0765
    assert (federal, payroll) == (pytest.approx(10_029.50), pytest.approx(7_420.50))
    surplus = 87_000 - federal - payroll - 5_000 - 50_000
    taxes = _amounts(summary.taxes)
    assert (taxes["Taxable Wages"], taxes["Federal AGI"]) == (87_000, 87_000)
    assert (taxes["Federal Ordinary Income Tax"], taxes["Payroll Taxes"]) == (_shown(federal), _shown(payroll))
    assert summary.taxes["Federal Marginal Tax Rate"] == ["22%"]
    assert _amounts(summary.income) == {"Gross Wages": 100_000, "Social Security": 0, "Pensions and Annuities": 0, "Special Income": 0,
                                        "Gross Household Income": 100_000}
    cash = _amounts(summary.cash)
    assert cash["Gross Household Income"] == 100_000
    assert (cash["Employee 401(k) / IRA Contributions"], cash["Employee HSA Contributions"], cash["Roth IRA Contributions"]) == (10_000, 3_000, 5_000)
    assert cash["Net Household Income"] == _shown(87_000 - federal - payroll)
    assert cash["Net Cash Flow"] == cash["Returned to Savings"] == _shown(surplus)
    # Employer deposits reach the portfolio without passing through household income.
    activity = summary.portfolio[0].rows
    assert (activity["Gains/Losses"], activity["Fund Expenses"], activity["Withdrawals"]) == ("$-20,000", "$400", "$0")
    assert dollars(activity["Deposits"]) == _shown(14_000 + 4_000 + 5_000 + surplus)
    assert dollars(summary.portfolio[2].rows["Total Portfolio"]) == _shown(100_000 - 20_000 - 400 + 23_000 + surplus)
    _assert_tabs_agree(summary)
    _assert_reconciled(summary.results)


@pytest.mark.parametrize("charity, taxable, tax", [
    (0, 60_000, TO_12 + (60_000 - 18_700 - 12_800) * .12), (25_000, 35_000, TO_12 + (35_000 - 18_700 - 12_800) * .12),
    (60_000, 0, 0), (80_000, 0, 0)])
def test_charity_reduces_taxable_and_cash_distributions(run_summary, charity, taxable, tax):
    summary = run_summary(dict(cash_pre=60_000 * DIVISOR_75), person=dict(age=74), include_rmd=True, calculate_income_taxes=True,
                          qcd_settings=_charity(charity))
    taxes = _amounts(summary.taxes)
    assert (taxes["Taxable RMDs"], taxes["Other Tax-Deferred Withdrawals"], taxes["Federal AGI"]) == (taxable, 0, taxable)
    assert taxes["Total Taxes"] == _shown(tax)
    cash = _amounts(summary.cash)
    assert (cash["Gross Household Income"], cash["RMDs"], cash["Returned to Savings"]) == (0, taxable, _shown(taxable - tax))
    # Charity leaves the portfolio although it never reaches the household.
    activity = _amounts({label: [value] for label, value in summary.portfolio[0].rows.items()})
    assert (activity["Withdrawals"], activity["Deposits"]) == (max(60_000, charity), _shown(taxable - tax))
    _assert_tabs_agree(summary)
    _assert_reconciled(summary.results)


def test_conversion_is_taxable_but_is_neither_income_nor_portfolio_activity(run_summary):
    summary = run_summary(dict(cash_pre=200_000, cash_post=100_000), calculate_income_taxes=True, roth_flows=[_flow("roth_conversion", 50_000)])
    tax = TO_12 + (50_000 - 16_600 - 12_800) * .12
    assert tax == 3_752
    taxes = _amounts(summary.taxes)
    assert (taxes["Roth Conversions"], taxes["Other Tax-Deferred Withdrawals"]) == (50_000, 0)
    assert (taxes["Federal AGI"], taxes["Total Taxes"]) == (50_000, tax)
    assert summary.taxes["Federal Marginal Tax Rate"] == ["12%"]
    assert _amounts(summary.income)["Gross Household Income"] == 0
    cash = _amounts(summary.cash)
    assert (cash["Gross Household Income"], cash["Net Cash Flow"], cash["Cash from Portfolio"], cash["Funding Gap"]) == (0, -tax, tax, 0)
    assert (summary.portfolio[0].rows["Deposits"], summary.portfolio[0].rows["Withdrawals"]) == ("$0", f"${tax:,.0f}")
    end = summary.portfolio[2].rows
    assert (end["Tax-Deferred Assets"], end["Taxable Assets"], end["Roth Assets"]) == ("$150,000", "$96,248", "$50,000")
    _assert_tabs_agree(summary)
    _assert_reconciled(summary.results)


@pytest.mark.parametrize("health, other, tax", [
    (5_000, 0, 0),
    # The tax T is itself paid by a taxable HSA withdrawal: T = (17,000 + T - 16,600) * .10.
    (0, 10_000, 400 * .10 / .90),
    # T = 1,280 + (37,000 + T - 16,600 - 12,800) * .12.
    (5_000, 30_000, (TO_12 + 7_600 * .12) / .88)])
def test_only_nonqualified_hsa_withdrawals_are_taxable(run_summary, health, other, tax):
    streams = [_special(7_000, True), _special(4_000, False)]
    summary = run_summary(dict(hsa_cash=100_000), health_expenses=health, expenses=other + 11_000, calculate_income_taxes=True,
                          special_income_streams=streams)
    taxable = other + tax
    taxes = _amounts(summary.taxes)
    assert taxes["Other Taxable Income"] == taxes["Federal AGI"] == _shown(7_000 + taxable, 1.5)
    assert taxes["Total Taxes"] == _shown(tax, 1.5)
    cash = _amounts(summary.cash)
    assert (cash["HSA Payments"], cash["Cash from Portfolio"]) == (health, _shown(taxable, 1.5))
    assert dollars(summary.portfolio[0].rows["Withdrawals"]) == _shown(health + taxable, 1.5)
    _assert_tabs_agree(summary)
    _assert_reconciled(summary.results)


def test_only_taxable_special_income_enters_agi(run_summary):
    summary = run_summary({}, calculate_income_taxes=True, special_income_streams=[_special(30_000, True), _special(12_000, False)])
    assert _amounts(summary.income)["Special Income"] == _amounts(summary.cash)["Gross Household Income"] == 42_000
    taxes = _amounts(summary.taxes)
    assert (taxes["Other Taxable Income"], taxes["Federal AGI"]) == (30_000, 30_000)
    assert taxes["Total Taxes"] == _shown(TO_12 + 600 * .12)
    _assert_tabs_agree(summary)


@pytest.mark.parametrize("mode", [dict(), dict(WITHDRAWAL_MODE, retirement_withdraw_dollars=0)], ids=["expense", "withdrawal"])
def test_reinvested_distributions_are_taxable_but_are_not_household_income(run_summary, mode):
    market = make_market_period_selection(equities=5, bonds=4, cash=2)
    assets = dict(equity_post=2_000_000, bond_post=1_000_000, cash_post=500_000)
    summary = run_summary(assets, market_period_selection=market, post_tax_equity_dividend_yield=.02, calculate_income_taxes=True, **mode)
    ordinary = TO_12 + (50_000 - 16_600 - 12_800) * .12
    qualified = (33_400 + 40_000 - 51_050) * .15
    taxes = _amounts(summary.taxes)
    assert (taxes["Interest Income"], taxes["Qualified Equity Distributions"], taxes["Federal AGI"]) == (50_000, 40_000, 90_000)
    assert (taxes["Federal Ordinary Income Tax"], taxes["Federal Qualified Distribution Tax"]) == (_shown(ordinary), _shown(qualified))
    assert _amounts(summary.income)["Gross Household Income"] == _amounts(summary.cash)["Gross Household Income"] == 0
    activity = summary.portfolio[0].rows
    # Interest and dividends are part of the total return, not additional deposits.
    assert (activity["Gains/Losses"], activity["Deposits"]) == ("$150,000", "$0")
    assert dollars(activity["Withdrawals"]) == _shown(ordinary + qualified)
    _assert_tabs_agree(summary)
    _assert_reconciled(summary.results)


def test_extra_withdrawals_fund_a_conversions_taxes(run_summary):
    summary = run_summary(dict(cash_pre=1_000_000), calculate_income_taxes=True, roth_flows=[_flow("roth_conversion", 100_000)],
                          **dict(WITHDRAWAL_MODE, retirement_withdraw_mode="Off"))
    # Each withdrawn dollar is taxed at 22%: W = 12,889.50 + .22 W.
    drawn = (TO_22 + (100_000 - 16_600 - 52_025) * .22) / .78
    assert drawn == pytest.approx(16_525)
    taxes = _amounts(summary.taxes)
    assert (taxes["Roth Conversions"], taxes["Taxable RMDs"]) == (100_000, 0)
    assert taxes["Other Tax-Deferred Withdrawals"] == _shown(drawn, 1.5)
    assert taxes["Federal AGI"] == _shown(100_000 + drawn, 1.5)
    cash = _amounts(summary.cash)
    assert (cash["Scheduled Withdrawal"], cash["Available for Spending"], cash["Funding Gap"]) == (0, 0, 0)
    assert cash["Cash from Portfolio"] == _shown(cash["Taxes"], 1) == _shown(drawn, 1.5)
    assert dollars(summary.portfolio[2].rows["Total Portfolio"]) == _shown(1_000_000 - drawn, 1.5)
    _assert_tabs_agree(summary)
    _assert_reconciled(summary.results)


@pytest.mark.parametrize("payroll", [True, False])
@pytest.mark.parametrize("state", [True, False])
@pytest.mark.parametrize("federal", [True, False])
def test_tax_components_are_independent(run_summary, federal, state, payroll):
    summary = run_summary({}, person=dict(retire_age=70, income=100_000), calculate_income_taxes=federal, calculate_state_taxes=state,
                          calculate_payroll_taxes=payroll, state_of_residence="IN")
    expected = {"Federal Ordinary Income Tax": federal * (TO_22 + (83_400 - 52_025) * .22), "Federal Qualified Distribution Tax": 0,
                "State Income Tax": state * 99_000 * .029, "Payroll Taxes": payroll * 100_000 * .0765}
    taxes = _amounts(summary.taxes)
    for label, amount in expected.items():
        assert taxes[label] == _shown(amount), label
    assert taxes["Total Taxes"] == _shown(sum(expected.values()))
    rate = "N/A"
    if federal:
        rate = "22%"
    assert summary.taxes["Federal Marginal Tax Rate"] == [rate]
    # AGI describes the income whether or not it is taxed.
    assert taxes["Federal AGI"] == 100_000
    assert _amounts(summary.cash)["Net Cash Flow"] == _shown(100_000 - sum(expected.values()))
    _assert_tabs_agree(summary)
    _assert_reconciled(summary.results)


@pytest.mark.parametrize("income, rate", [(0, "0%"), (16_600, "0%"), (16_610, "10%"), (30_000, "12%"), (700_000, "37%")])
def test_marginal_rate_follows_taxable_income(run_summary, income, rate):
    summary = run_summary({}, calculate_income_taxes=True, special_income_streams=[_special(income, True)])
    assert summary.taxes["Federal Marginal Tax Rate"] == [rate]


def test_medicare_and_irmaa_are_cash_obligations_outside_total_taxes(run_summary):
    retiree = dict(age=70, pension=200_000, pension_age=60, medicare_annual_cost=6_000)
    settings = dict(irmaa_enabled=True, historical_magi=dict(two_years_prior=200_000, one_year_prior=200_000), calculate_income_taxes=True)
    with_medicare = run_summary({}, person=retiree, **settings)
    without = run_summary({}, person=dict(retiree, medicare_annual_cost=0), **dict(settings, irmaa_enabled=False))
    assert with_medicare.taxes == without.taxes
    cash = _amounts(with_medicare.cash)
    assert cash["Medicare"] == 6_000 and cash["IRMAA"] > 1_000
    assert _amounts(without.cash)["Net Cash Flow"] - cash["Net Cash Flow"] == _shown(6_000 + cash["IRMAA"], 1)
    assert dollars(with_medicare.summary["Medicare and IRMAA"]) == _shown(6_000 + cash["IRMAA"])
    assert with_medicare.summary["Taxes"] == without.summary["Taxes"]
    _assert_tabs_agree(with_medicare)


# Portfolio and cash flow.

def test_excess_distribution_is_reinvested_and_charity_uses_the_schedule(run_summary):
    summary = run_summary(dict(cash_pre=60_000 * DIVISOR_75), person=dict(age=74), include_rmd=True, qcd_settings=_charity(15_000),
                          retirement_withdraw_dollars=40_000, **WITHDRAWAL_MODE)
    assert _amounts(summary.cash) == {
        "Scheduled Withdrawal": 40_000, "Qualified Charitable Distributions": 15_000, "Gross Household Income": 0, "RMDs": 45_000,
        "Cash from Portfolio": 0, "Employee 401(k) / IRA and HSA": 0, "Roth Contributions": 0,
        "Taxes": 0, "Medicare and IRMAA": 0, "Reinvested RMDs": 20_000, "Available for Spending": 25_000, "Funding Gap": 0}
    activity = summary.portfolio[0].rows
    assert (activity["Withdrawals"], activity["Deposits"]) == ("$60,000", "$20,000")
    end = summary.portfolio[2].rows
    assert (end["Tax-Deferred Assets"], end["Taxable Assets"]) == ("$1,416,000", "$20,000")
    # A reinvested distribution stays taxable.
    assert _amounts(summary.taxes)["Federal AGI"] == 45_000
    _assert_tabs_agree(summary)
    _assert_reconciled(summary.results)


def test_withdrawal_mode_roth_contribution_leaves_and_returns_to_the_portfolio(run_summary):
    summary = run_summary(dict(cash_post=500_000), retirement_withdraw_dollars=40_000, roth_flows=[_flow("roth_ira_contribution", 6_000)],
                          **WITHDRAWAL_MODE)
    cash = _amounts(summary.cash)
    assert (cash["Scheduled Withdrawal"], cash["Cash from Portfolio"], cash["Roth Contributions"], cash["Available for Spending"]) == (
        40_000, 46_000, 6_000, 40_000)
    activity = summary.portfolio[0].rows
    assert (activity["Withdrawals"], activity["Deposits"]) == ("$46,000", "$6,000")
    _assert_tabs_agree(summary)
    _assert_reconciled(summary.results)


def test_funded_deficit_and_funding_gap_are_different_outcomes(run_summary):
    summary = run_summary(dict(cash_post=80_000), expenses=50_000, years_to_simulate=3)
    assert summary.years == [2027, 2028, 2029]
    assert summary.cash["Net Cash Flow"] == ["$-50,000"] * 3
    assert summary.cash["Cash from Portfolio"] == ["$50,000", "$30,000", "$0"]
    assert summary.cash["Funding Gap"] == ["$0", "$20,000", "$50,000"]
    assert (summary.summary["Funding Gap"], summary.summary["First Funding Gap Year"]) == ("$70,000", "2028")
    # No Monte Carlo risk calculation was requested.
    assert summary.summary["Portfolio Depletion"] == "N/A"
    assert "Expenses" not in summary.summary
    _assert_tabs_agree(summary)
    _assert_reconciled(summary.results)


def test_home_sale_funds_the_household_without_portfolio_withdrawals(run_summary):
    summary = run_summary(dict(cash_post=10_000, real_estate=200_000), expenses=50_000, include_realestate=True)
    assert _amounts(summary.cash)["Cash from Assets"] == 50_000
    assert summary.portfolio[0].rows["Withdrawals"] == "$10,000"
    end = summary.portfolio[2].rows
    assert (end["Total Portfolio"], end["Real Estate"], end["Total Assets"]) == ("$0", "$160,000", "$160,000")
    _assert_reconciled(summary.results)


def test_home_sale_funds_scheduled_withdrawals_without_portfolio_withdrawals(run_summary):
    summary = run_summary(dict(cash_post=10_000, real_estate=200_000), include_realestate=True, retirement_withdraw_dollars=40_000, **WITHDRAWAL_MODE)
    cash = _amounts(summary.cash)
    assert (cash["Scheduled Withdrawal"], cash["Cash from Assets"], cash["Available for Spending"], cash["Funding Gap"]) == (
        40_000, 40_000, 40_000, 0)
    assert summary.portfolio[0].rows["Withdrawals"] == "$10,000"
    end = summary.portfolio[2].rows
    assert (end["Total Portfolio"], end["Real Estate"], end["Total Assets"]) == ("$0", "$170,000", "$170,000")
    _assert_tabs_agree(summary)
    _assert_reconciled(summary.results)


def test_one_simulation_shows_expenses_before_retirement_and_withdrawals_after(run_summary):
    worker = dict(age=60, retire_age=63, income=80_000)
    summary = run_summary(dict(cash_post=1_000_000), person=worker, expenses=100_000, years_to_simulate=6, retirement_withdraw_dollars=40_000,
                          **WITHDRAWAL_MODE)
    assert summary.headers == ["Start Simulation (2027)", "Year Before Retirement (2028)", "Year After Retirement (2030)", "End Simulation (2032)"]
    assert summary.income["Gross Wages"] == ["$80,000", "$80,000", "$0", "$0"]
    assert summary.cash["Household Expenses"] == ["$100,000", "$100,000", "-", "-"]
    assert summary.cash["Net Cash Flow Before Retirement"] == ["$-20,000", "$-20,000", "-", "-"]
    assert summary.cash["Cash from Portfolio"] == ["$20,000", "$20,000", "$40,000", "$40,000"]
    assert summary.cash["HSA Payments"] == ["$0", "$0", "-", "-"]
    assert summary.cash["Scheduled Withdrawal"] == ["-", "-", "$40,000", "$40,000"]
    assert summary.cash["Available for Spending"] == ["-", "-", "$40,000", "$40,000"]
    start, retirement, end = summary.portfolio
    # Two working years and the first withdrawal year.
    assert (retirement.title, retirement.balance_year, retirement.activity_year) == ("Retirement", 2029, 2029)
    assert (start.rows["Withdrawals"], retirement.rows["Total Portfolio"], retirement.rows["Withdrawals"]) == ("$20,000", "$920,000", "$40,000")
    assert end.rows["Total Portfolio"] == "$800,000"
    _assert_tabs_agree(summary)
    _assert_reconciled(summary.results)


def test_transfer_to_the_survivor_and_the_final_snapshot_are_not_activity(run_summary):
    summary = run_summary(dict(cash_pre=300_000), person=dict(age=70, modeled_death_age=73), spouse=dict(age=70, modeled_death_age=76),
                          spouse_assets=dict(cash_post=100_000), expenses=20_000, years_to_simulate=10)
    results = summary.results
    # You die in 2029. The Spouse needs 75% of the expenses until 2031 and dies in 2032.
    assert results["terminal_year"] == 2032 and results["year"][-1] == 2032
    assert results["portfolio_withdrawals"].tolist() == [0, 20_000, 20_000, 15_000, 15_000, 15_000, 0]
    assert not np.any(results["portfolio_deposits"])
    assert summary.headers[-1] == "Last Operating Year (2031)"
    end = summary.portfolio[2]
    assert (end.balance_year, end.activity_year, end.rows["Total Portfolio"], end.rows["Withdrawals"]) == (2032, 2031, "$315,000", "$15,000")
    _assert_tabs_agree(summary)
    _assert_reconciled(results)


# Complete households with state taxes, HSA expenses, employer deposits, homes, special income and IRMAA.

@pytest.fixture
def run_household(monkeypatch):
    def run(**settings):
        case = make_execution_case(sim_type="summary_sim", num_sims=1, years_to_simulate=10, **settings)
        results = run_pipeline(*case.values(), force_num_sims=1)["summary_results"]
        return SimpleNamespace(results=results, **vars(read_summary_tabs(monkeypatch, results, case["husband"], case["wife"], case["sim_config"])))

    return run


@pytest.mark.parametrize("state", ["CO", "NY", "IL"])
@pytest.mark.parametrize("mode", [
    dict(always_use_expense_mode=True), dict(retirement_withdraw_mode="Percentage + Inflation"), dict(retirement_withdraw_mode="Off")],
    ids=["expense", "percentage", "off"])
def test_complete_household_reconciles_within_and_across_tabs(run_household, mode, state):
    summary = run_household(state_of_residence=state, **mode)
    results = summary.results
    assert results["terminal_year"] == 2034 and np.any(results["hsa_qualified_withdrawals"] > 0) and np.any(results["state_income_tax"] > 0)
    _assert_reconciled(results)
    _assert_tabs_agree(summary)
    assert dollars(summary.summary["Taxes"]) == _shown(sum(results["taxes"][1:-1]))
    assert dollars(summary.summary["Fund Expenses"]) == _shown(sum(results["fund_expenses"][1:-1]))


@pytest.mark.parametrize("always_expenses", [True, False])
def test_real_dollars_deflate_every_displayed_amount_by_its_own_year(run_household, always_expenses):
    settings = dict(always_use_expense_mode=always_expenses, state_of_residence="CO")
    nominal = run_household(inflation_mode="nominal", **settings)
    real = run_household(inflation_mode="real", **settings)
    _assert_tabs_agree(real)
    assert real.headers == nominal.headers
    compared = 0
    terminal_year = nominal.results["terminal_year"]
    assert terminal_year == 2034

    def check(shown, value, year, label):
        nonlocal compared
        if not value.startswith("$"):
            # Percentages and rows that do not apply are the same in both bases.
            assert shown == value, label
            return
        # The final death snapshot has no additional year of inflation.
        if year == terminal_year:
            year -= 1
        factor = 1.025 ** (year - 2026)
        assert dollars(shown) == _shown(dollars(value) / factor, .5 + .5 / factor + 1e-6), f"{year} {label}"
        compared += dollars(value) != 0

    for actual, expected in ((real.income, nominal.income), (real.cash, nominal.cash), (real.taxes, nominal.taxes)):
        assert actual.keys() == expected.keys()
        for label, texts in expected.items():
            for column, year in enumerate(nominal.years):
                check(actual[label][column], texts[column], year, label)
    activity = ("Gains/Losses", "Fund Expenses", "Deposits", "Withdrawals")
    for actual, expected in zip(real.portfolio, nominal.portfolio):
        for label, value in expected.rows.items():
            year = expected.balance_year
            if label in activity:
                year = expected.activity_year
            check(actual.rows[label], value, year, label)
    assert compared > 60
    # A lifetime total adds each year in the starting year's purchasing power.
    years = np.arange(len(nominal.results["year"]))
    for label, names in {"Taxes": ("taxes",), "Medicare and IRMAA": ("medicare_cost", "irmaa"), "Fund Expenses": ("fund_expenses",)}.items():
        expected = sum(np.sum(nominal.results[name] / 1.025 ** years) for name in names)
        assert dollars(real.summary[label]) == _shown(expected), label


def test_real_investment_gain_is_a_deflated_amount_and_not_a_real_return(run_summary):
    market = make_market_period_selection(bonds=5, inflation=3)
    summary = run_summary(dict(bond_pre=1_000_000), market_period_selection=market, inflation_mode="real")
    # 50,000 / 1.03. A real return would be 1.94%, or 19,417.
    assert summary.portfolio[0].rows["Gains/Losses"] == "$48,544"
    assert summary.portfolio[2].rows["Total Portfolio"] == "$1,019,417"


# SS-1: household retirement begins when all surviving members have retired, which is also how the core chooses the mode.

@pytest.mark.parametrize("deceased", ["you", "spouse"])
def test_displayed_retirement_is_when_the_living_household_retired(run_summary, deceased):
    """One person retires in 2031. The other dies in 2029, long before a planned retirement in 2041."""
    retiring = dict(age=60, retire_age=65, income=50_000)
    dying = dict(age=55, retire_age=70, modeled_death_age=58, income=50_000)
    people = dict(person=retiring, spouse=dying)
    if deceased == "you":
        people = dict(person=dying, spouse=retiring)
    summary = run_summary(dict(cash_post=2_000_000), expenses=60_000, years_to_simulate=20, retirement_withdraw_dollars=40_000, **people,
                          **WITHDRAWAL_MODE)
    assert np.flatnonzero(summary.results["scheduled_withdrawal"])[0] == 5
    assert summary.headers[1:3] == ["Year Before Retirement (2030)", "Year After Retirement (2032)"]
    assert (summary.portfolio[1].title, summary.portfolio[1].balance_year) == ("Retirement", 2031)
    assert summary.cash["Household Expenses"][1] == "$45,000"


@pytest.mark.parametrize("deceased", ["you", "spouse"])
def test_death_of_the_last_worker_begins_household_retirement(run_summary, deceased):
    """One person is already retired. The other works until dying in 2031, long before a planned retirement in 2046."""
    retired = dict(age=70, retire_age=60)
    working = dict(age=50, retire_age=70, modeled_death_age=55, income=50_000)
    people = dict(person=retired, spouse=working)
    if deceased == "you":
        people = dict(person=working, spouse=retired)
    summary = run_summary(dict(cash_post=2_000_000), expenses=60_000, years_to_simulate=20, retirement_withdraw_dollars=40_000, **people,
                          **WITHDRAWAL_MODE)
    assert np.flatnonzero(summary.results["scheduled_withdrawal"])[0] == 5
    assert summary.headers[1:3] == ["Year Before Retirement (2030)", "Year After Retirement (2032)"]
    assert (summary.portfolio[1].title, summary.portfolio[1].balance_year) == ("Retirement", 2031)
    assert summary.income["Gross Wages"][1:3] == ["$50,000", "$0"]
