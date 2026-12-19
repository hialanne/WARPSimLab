"""OH-1 and OH-2: acknowledged C1 production defects at the Ohio retirement income credit step, awaiting C2.

Reproduced from WARPSimLab_C1_Verification.md. The R6 Ohio retirement income credit rises from 0 to 25 once
retirement income exceeds 500, so an additional traditional draw that crosses the bound lowers the combined tax. The
CF-01 closure assumes tax rises with the draw:

- OH-1: no withdrawal satisfies the symmetric 1 USD funding tolerance, the fixed-point iteration alternates between
  the shortfall and zero, and after 100 trials the run fails with an internal simulation error.
- OH-2: the emergency draw itself crosses the bound; the negative tax change is clamped to zero, the solver is
  skipped and the cash the lower tax leaves over disappears from the household's assets.

The two defect tests below assert only policy-neutral financial properties: the run completes, the posted tax is the
tax on the posted income, and the zero-return ledger reconciles. They fail until C2 corrects production. They are not
marked xfail and assert none of the defective behavior; the passing tests pin the correct R6 tax values that create
each case and the convergent control. These defects are kept separate from the remaining C1 pytest repairs.
"""

import numpy as np
import pytest

from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
from src.warpsimlab.sim.engines import taxEngine, taxFundingEngine
from src.warpsimlab.sim.simulation import run_pipeline
from src.warpsimlab.sim.simulationObject import StateTaxIncome
from tests.architectural_helpers import make_person, make_portfolio, make_simulation
from tests.module_tests.sim.engines.tax_test_helpers import coordinated_tax, household_year

WAGES = 60_000.0
PENSION = 400.0
TRADITIONAL = 100_100.0
OH1_EXPENSE = 54_584.50
OH2_EXPENSE = 54_585.50


def ohio_tax(retirement_income, draw=0.0):
    """Combined 2027 tax for the Ohio Single filer, age 70, with wages, retirement income and a traditional draw."""
    detail = StateTaxIncome(husband_adjusted_wages=WAGES, husband_pension=retirement_income,
                            husband_traditional_distributions=draw)
    return coordinated_tax(household_year("OH", 70), WAGES + retirement_income + draw, detail=detail)


def run_ohio_year(expense):
    """2026 start, one projected year at zero inflation and returns, nominal deterministic Expense mode."""
    config = make_simulation(calculate_income_taxes=True, calculate_state_taxes=True, state_of_residence="OH")
    spending = DynamicExpenses()
    spending.add_expense(start_year=2027, cost=expense)
    husband = make_person(age=69, retire_age=75, income=WAGES, pension=PENSION, pension_age=60)
    return run_pipeline(make_portfolio(equity_pre=TRADITIONAL), make_portfolio(), husband, make_person(), spending,
                        config, force_num_sims=1)["core"]


def assert_posted_year_reconciles(core, expense):
    draw = core["emergency_pre_tax_used"][0, 1]
    # The posted liability is the tax on the posted income, the draw included.
    assert core["taxes"][0, 1] == pytest.approx(ohio_tax(PENSION + draw)[3], rel=0, abs=1e-6)
    assert core["gross_income"][0, 1] == pytest.approx(WAGES + PENSION + draw, rel=0, abs=1e-6)
    # With zero returns and fees every dollar is spent, paid in tax, left unpaid or still held.
    paid_tax = core["taxes"][0, 1] - core["final_tax_delta_uncovered"][0, 1]
    spent = expense - core["uncovered_expense"][0, 1]
    expected_assets = TRADITIONAL + WAGES + PENSION - spent - paid_tax
    assert core["total_assets"][0, 1] == pytest.approx(expected_assets, rel=0, abs=1e-6)
    assert core["pre_tax_assets"][0, 1] == pytest.approx(TRADITIONAL - draw, rel=0, abs=1e-6)
    assert core["funding_gap"][0, 1] == 0.0


def test_ohio_combined_tax_falls_when_retirement_income_crosses_the_500_credit_bound():
    # Verification report values at 2027 unit scale. The bound is inclusive: exactly 500 earns no credit.
    assert ohio_tax(PENSION)[2:4] == pytest.approx((1_167.5, 5_915.5), rel=0, abs=1e-9)
    assert ohio_tax(PENSION, 100.0)[2:4] == pytest.approx((1_170.25, 5_930.25), rel=0, abs=1e-9)
    assert ohio_tax(PENSION, 114.75)[2:4] == pytest.approx((1_145.655625, 5_907.425625), rel=0, abs=1e-9)
    assert ohio_tax(PENSION, 101.0)[2:4] == pytest.approx((1_145.2775, 5_905.3975), rel=0, abs=1e-9)
    # Solver-only household: 500 pension, then a 10 trial.
    assert ohio_tax(500.0)[3] == pytest.approx(5_930.25, rel=0, abs=1e-9)
    assert ohio_tax(500.0, 10.0)[3] == pytest.approx(5_906.725, rel=0, abs=1e-9)


@pytest.mark.parametrize("shortfall", [14.75, 10.0])
def test_oh1_no_closure_withdrawal_meets_the_funding_tolerance_at_the_credit_step(shortfall):
    # After the initial draw retirement income is exactly 500. Residual = shortfall + T(I + W) - T(I) - W.
    initial = ohio_tax(500.0)[3]
    assert shortfall > taxFundingEngine.TAX_FUNDING_TOLERANCE
    for cents in range(1, int(round(shortfall * 100)) + 1):
        withdrawal = cents / 100.0
        residual = shortfall + ohio_tax(500.0, withdrawal)[3] - initial - withdrawal
        assert residual < -taxFundingEngine.TAX_FUNDING_TOLERANCE, withdrawal
    # Report residuals at the two alternating trials, zero and the shortfall.
    assert shortfall + ohio_tax(500.0, shortfall)[3] - initial - shortfall == pytest.approx(
        {14.75: -22.824375, 10.0: -23.525}[shortfall], rel=0, abs=1e-9)


def test_ohio_closure_converges_when_the_shortfall_clears_the_credit_step(monkeypatch):
    # Control from the report: a 100 shortfall at the same baseline converges in three trials.
    detail = StateTaxIncome(husband_adjusted_wages=WAGES, husband_pension=500.0)
    cfg, run_context, year_cache = household_year("OH", 70)
    initial = taxEngine.calculate_total_income_tax_split(WAGES + 500.0, 0.0, year_cache, cfg, run_context,
                                                         gross_social_security=0.0, tax_exempt_interest=0.0,
                                                         state_income=detail)
    calls = []
    real = taxEngine.calculate_total_income_tax_split

    def record(*args, **kwargs):
        calls.append(args[0])
        return real(*args, **kwargs)

    monkeypatch.setattr(taxEngine, "calculate_total_income_tax_split", record)
    ownership = taxFundingEngine.FundingOwnership(100_000.0, 0.0, True, False)
    result = taxFundingEngine.solve_tax_funding(100.0, (0.0, 100_000.0, 0.0, 0.0, 0.0), initial, WAGES + 500.0, 0.0,
                                                year_cache, cfg, run_context, 0.0, 0.0, state_income=detail,
                                                ownership=ownership)
    monkeypatch.undo()
    assert len(calls) == 3
    assert not result.insufficient_assets
    assert result.taxable_withdrawal == result.withdrawal
    # Independent recomputation of the accepted residual.
    residual = 100.0 + ohio_tax(500.0, result.withdrawal)[3] - initial[3] - result.withdrawal
    assert result.residual == pytest.approx(residual, rel=0, abs=1e-9)
    assert abs(residual) <= taxFundingEngine.TAX_FUNDING_TOLERANCE
    assert result.withdrawal == pytest.approx(88.238125, rel=0, abs=1e-6)


def test_oh1_expense_mode_closure_completes_and_reconciles_cash(diagnostic_home):
    """OH-1 (C2): currently fails with 'Tax funding did not converge: shortfall=14.75, last residual=14.75'."""
    core = run_ohio_year(OH1_EXPENSE)
    assert_posted_year_reconciles(core, OH1_EXPENSE)
    assert np.all(np.isfinite(core["total_assets"]))


def test_oh2_cash_left_by_a_tax_reducing_draw_is_retained(diagnostic_home):
    """OH-2 (C2): currently posts tax 5,905.3975 on a 101 draw and leaves total assets 99,999.00; the reconciled
    ledger holds 100,009.1025, so the 10.1025 surplus is unaccounted for."""
    core = run_ohio_year(OH2_EXPENSE)
    # Policy-neutral preconditions that hold today: the draw crosses the bound and the posted tax falls.
    assert core["taxes"][0, 1] < ohio_tax(PENSION)[3]
    assert_posted_year_reconciles(core, OH2_EXPENSE)
