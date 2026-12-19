
from src.warpsimlab.sim.simulationObject import PathContext

from src.warpsimlab.sim.simulationObject import RunContext
import numpy as np
import pytest
from types import SimpleNamespace

from src.warpsimlab.sim.engines import monteCarloEngine
from src.warpsimlab.sim import run_sim_core
from src.warpsimlab.sim.run_sim_core import simulate_yearly_portfolios
from tests.architectural_helpers import make_market_period_selection, make_simulation

# pytest.skip("Skipping test_06_emergency_pre_tax_draw_with_taxes_enabled tests for now", allow_module_level=True)


from src.warpsimlab.sim.engines import taxEngine


class FlatExpenses:
    def __init__(self, annual_amount: float):
        self.annual_amount = annual_amount

    def get_expense_breakdown_for_year(self, year: int):
        return {"total": self.annual_amount, "hsa_eligible": 0.0, "non_hsa": self.annual_amount}


def make_person(*, age, retire_age, income=0.0, medicare_start_age=65, medicare_annual_cost=0.0, modeled_death_age=None):
    return SimpleNamespace(
        age=age,
        retire_age=retire_age,
        income=income,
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


def make_portfolio(*, equity_pre=0.0, equity_post=0.0):
    return SimpleNamespace(
        equity_pre=equity_pre,
        equity_post=equity_post,
        bond_pre=0.0,
        bond_post=0.0,
        cash_pre=0.0,
        cash_post=0.0,
        real_estate=0.0,
    )


def make_sim(*, years, inflation_rate=0.0, inflation_mode="nominal"):
    return SimpleNamespace(
        start_year=2026,
        years_to_simulate=years,
        market_period_selection=make_market_period_selection(inflation=inflation_rate * 100.0),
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
        calculate_income_taxes=True,
        calculate_payroll_taxes=False,
        tax_filing_status="Married Filing Jointly",
        calculate_state_taxes=True,
        state_of_residence="NM",
        irmaa_enabled=False,
        historical_magi={
            "two_years_prior": None,
            "one_year_prior": None,
        },
        second_person_enabled=True,
        post_tax_equity_dividend_yield=0.0,
        sim_type="portfolio_sim",
        sim_initial_allocation_mode="dont-rebalance",
        rebalance_every_year=False,
        include_realestate=False,
        retirement_withdraw_mode="Off",
        retirement_withdraw_pct=4.0,
        retirement_withdraw_dollars=0.0,
        always_use_expense_mode=True,
        scenario_expense_multiplier=1.0,
        household_eq_target=None,
        household_bd_target=None,
        household_cs_target=None,
        roth_flows=[],
    )


def run_sim(cfg, husband, wife, expenses, husband_portfolio, wife_portfolio):
    return simulate_yearly_portfolios(
        husband_portfolio,
        wife_portfolio,
        husband,
        wife,
        expenses,
        cfg,
        num_sims=1,
    )


def row(results, key):
    return results[key][0]


def assert_discounted(raw_results, real_results, key, inflation_rate):
    discount = np.array([(1.0 + inflation_rate) ** t for t in range(raw_results[key].shape[1])])
    assert row(real_results, key) == pytest.approx(row(raw_results, key) / discount)


def test_emergency_pre_tax_draw_with_taxes_enabled_nominal():
    path_context = PathContext()
    run_context = RunContext()
    husband = make_person(age=45, retire_age=100, income=20_000.0)
    wife = make_person(age=43, retire_age=100, income=20_000.0)
    expenses = FlatExpenses(100_000.0)
    husband_portfolio = make_portfolio(equity_pre=100_000.0, equity_post=20_000.0)
    wife_portfolio = make_portfolio()
    cfg = make_sim(years=1, inflation_rate=0.0, inflation_mode="nominal")

    # Run preparation supplies the constant inflation used by the tax anchor, as in the core.
    monteCarloEngine.prepare_market_path_sampling(cfg, run_context=run_context)
    taxEngine.initialize_tax_engine_for_simulation(cfg, run_context=run_context, path_context=path_context)
    schedule_row = run_sim_core._build_household_schedule(cfg, husband, wife, cfg.years_to_simulate)[0]
    year_cache = taxEngine.prepare_tax_year_cache(0, cfg, schedule_row, run_context=run_context, path_context=path_context)

    results = run_sim(cfg, husband, wife, expenses, husband_portfolio, wife_portfolio)

    def total_tax(ordinary_income):
        return taxEngine.calculate_total_income_tax_split(ordinary_income, 0.0, year_cache, cfg, run_context=run_context,
                                                          gross_social_security=0.0, tax_exempt_interest=0.0)[3]

    baseline_tax = total_tax(40_000.0)
    expense_draw = 100_000.0 - 40_000.0 + baseline_tax - 20_000.0

    # CF-01: the additional draw X funds the incremental tax on the whole emergency draw, including its own:
    # X = T(40,000 + expense_draw + X) - T(40,000). Iterate the fixed point to well below a cent.
    closure = 0.0
    for _ in range(200):
        closure = total_tax(40_000.0 + expense_draw + closure) - baseline_tax
    assert closure == pytest.approx(total_tax(40_000.0 + expense_draw + closure) - baseline_tax, rel=0, abs=1e-6)

    assert expense_draw > 0.0
    assert closure > total_tax(40_000.0 + expense_draw) - baseline_tax

    emergency = row(results, "emergency_pre_tax_used")[1]
    # The solver closes within its 1.00 tolerance; the marginal rate here is below 50%, bounding the draw error by 2.00.
    assert row(results, "emergency_pre_tax_used") == pytest.approx([0.0, expense_draw + closure], rel=0, abs=2.0)
    # Taxes are reported on the actual draw, and the closure withdrawal pays them within the tolerance.
    assert row(results, "final_tax_delta") == pytest.approx([0.0, total_tax(40_000.0 + emergency) - baseline_tax], rel=0, abs=1e-7)
    assert row(results, "final_tax_delta")[1] == pytest.approx(emergency - expense_draw, rel=0, abs=1.0)
    assert row(results, "final_tax_delta_deducted") == pytest.approx(row(results, "final_tax_delta"), rel=0, abs=1e-9)
    assert row(results, "final_tax_delta_uncovered") == pytest.approx([0.0, 0.0], rel=0, abs=0.0)
    assert row(results, "funding_gap") == pytest.approx([0.0, 0.0], rel=0, abs=0.0)
    assert row(results, "pre_tax_assets")[1] == pytest.approx(100_000.0 - emergency, rel=0, abs=1e-7)


def test_emergency_pre_tax_draw_with_taxes_enabled_real_mode_deflates_correctly():
    husband = make_person(age=45, retire_age=100, income=20_000.0)
    wife = make_person(age=43, retire_age=100, income=20_000.0)
    expenses = FlatExpenses(100_000.0)
    husband_portfolio = make_portfolio(equity_pre=100_000.0, equity_post=20_000.0)
    wife_portfolio = make_portfolio()
    infl = 0.03

    raw_cfg = make_sim(years=1, inflation_rate=infl, inflation_mode="nominal")
    real_cfg = make_sim(years=1, inflation_rate=infl, inflation_mode="real")

    raw_results = run_sim(raw_cfg, husband, wife, expenses, husband_portfolio, wife_portfolio)
    real_results = run_sim(real_cfg, husband, wife, expenses, husband_portfolio, wife_portfolio)

    for key in [
        "taxes",
        "emergency_pre_tax_used",
        "final_tax_delta",
        "final_tax_delta_deducted",
        "final_tax_delta_uncovered",
        "pre_tax_assets",
        "post_tax_assets",
    ]:
        assert_discounted(raw_results, real_results, key, infl)