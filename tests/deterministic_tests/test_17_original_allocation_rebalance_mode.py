
import numpy as np
import pytest
from types import SimpleNamespace

from src.warpsimlab.sim.run_sim_core import simulate_yearly_portfolios
from tests.architectural_helpers import make_person as real_person, make_simulation, make_portfolio as real_portfolio
from tests.architectural_helpers import make_market_period_selection


class FlatExpenses:
    def __init__(self, annual_amount: float):
        self.annual_amount = annual_amount

    def get_expense_breakdown_for_year(self, year: int):
        return {"total": self.annual_amount, "hsa_eligible": 0.0, "non_hsa": self.annual_amount}


def make_person(*, age, retire_age, income=0.0, medicare_start_age=65, medicare_annual_cost=0.0, modeled_death_age=None):
    return SimpleNamespace(
        age=age,
        retire_age=retire_age,
        income=0.0,
        ss=0.0,
        ss_age=99,
        pension=0.0,
        pension_age=99,
        annuity=0.0,
        annuity_age=99,
        annual_401k_contribution=0.0,
        annual_employer_match=0.0,
        annual_hsa_contribution=0.0,
        annual_hsa_employer_contribution=0.0,
        pension_inflation_adjustment_pct=0.0,
        medicare_start_age=medicare_start_age,
        medicare_annual_cost=medicare_annual_cost,
        modeled_death_age=modeled_death_age,
    )


def make_portfolio(
    *,
    equity_pre=0.0,
    equity_post=0.0,
    bond_pre=0.0,
    bond_post=0.0,
    cash_pre=0.0,
    cash_post=0.0,
):
    return SimpleNamespace(
        equity_pre=equity_pre,
        equity_post=equity_post,
        bond_pre=bond_pre,
        bond_post=bond_post,
        cash_pre=cash_pre,
        cash_post=cash_post,
        real_estate=0.0,
    )


def make_sim(*, years, inflation_rate=0.0, inflation_mode="nominal"):
    return SimpleNamespace(
        start_year=2026,
        years_to_simulate=years,
        market_period_selection=make_market_period_selection(equities=10.0, inflation=inflation_rate * 100.0),
        sequence_risk_enabled=False,
        sequence_risk_timing="None",
        sequence_risk_depth="Moderate",
        inflation_delta=0.0,
        num_sims=1,
        fund_expense=0.0,
        use_fund_expenses=False,
        inflation_mode=inflation_mode,
        results_mode="fixed",
        monte_carlo_mode="pathBasedAnnualSampling",
        monte_carlo_plot_style="fill",
        use_correlated_returns=True,

        qcd_settings=make_simulation().qcd_settings,
        include_rmd=False,
        calculate_income_taxes=False,
        calculate_payroll_taxes=False,
        tax_filing_status="Married Filing Jointly",
        calculate_state_taxes=False,
        state_of_residence="NM",
        irmaa_enabled=False,
        historical_magi={
            "two_years_prior": None,
            "one_year_prior": None,
        },
        second_person_enabled=True,
        post_tax_equity_dividend_yield=0.0,
        sim_type="portfolio_sim",
        sim_initial_allocation_mode="original-allocation",
        rebalance_every_year=True,
        include_realestate=False,
        retirement_withdraw_mode="Off",
        retirement_withdraw_pct=4.0,
        retirement_withdraw_dollars=0.0,
        always_use_expense_mode=True,
        scenario_expense_multiplier=1.0,
        custom_stock=0.0,
        custom_bonds=0.0,
        custom_cash=1.0,
        roth_flows=[],
    )


def run_sim(cfg):
    husband = make_person(age=40, retire_age=100)
    wife = make_person(age=38, retire_age=100)

    # Different asset locations by spouse:
    # husband has only pre-tax equity, wife has only post-tax cash.
    husband_portfolio = make_portfolio(equity_pre=100.0)
    wife_portfolio = make_portfolio(cash_post=100.0)
    expenses = FlatExpenses(0.0)

    results, run_context = simulate_yearly_portfolios(
        husband_portfolio,
        wife_portfolio,
        husband,
        wife,
        expenses,
        cfg,
        num_sims=1, return_run_context=True,
    )
    return results, run_context


def row(results, key):
    return results[key][0]


def assert_discounted(raw_results, real_results, key, inflation_rate):
    discount = (1.0 + inflation_rate) ** np.arange(raw_results[key].shape[1])
    assert row(real_results, key) == pytest.approx(row(raw_results, key) / discount)


def test_original_allocation_preserves_spouse_and_category_holdings_nominal():
    results, _ = run_sim(make_sim(years=1, inflation_rate=0.0, inflation_mode="nominal"))
    assert row(results, "total_assets") == pytest.approx([200.0, 210.0])
    assert row(results, "pre_tax_assets") == pytest.approx([100.0, 110.0])
    assert row(results, "post_tax_assets") == pytest.approx([100.0, 100.0])
    assert row(results, "bonds") == pytest.approx([0.0, 0.0])
    assert row(results, "cash") == pytest.approx([100.0, 100.0])


def test_original_allocation_real_mode_deflates_correctly():
    infl = 0.03
    raw_results, _ = run_sim(make_sim(years=1, inflation_rate=infl, inflation_mode="nominal"))
    real_results, _ = run_sim(make_sim(years=1, inflation_rate=infl, inflation_mode="real"))

    for key in ["total_assets", "cash", "bonds", "pre_tax_assets", "post_tax_assets"]:
        assert_discounted(raw_results, real_results, key, infl)


@pytest.mark.parametrize("rebalance,expected_cash", [(True, [50, 52.5, 55.125]), (False, [50, 50, 50])])
def test_annual_rebalance_restores_original_targets_or_allows_drift(rebalance, expected_cash):
    cfg = make_simulation(years_to_simulate=2, market_period_selection=make_market_period_selection(equities=10.0), 
        sim_initial_allocation_mode="original-allocation", rebalance_every_year=rebalance)
    portfolio = real_portfolio(equity_pre=50, cash_pre=50)
    results = simulate_yearly_portfolios(portfolio, real_portfolio(), real_person(), real_person(),
        FlatExpenses(0), cfg, num_sims=1)
    assert row(results, "cash") == pytest.approx(expected_cash)
    assert row(results, "post_tax_assets") == pytest.approx([0, 0, 0])
    assert row(results, "pre_tax_assets")[:2] == pytest.approx([100, 105])
    expected_total = 110.25
    if not rebalance:
        expected_total = 110.5

    assert row(results, "total_assets")[2] == pytest.approx(expected_total)
