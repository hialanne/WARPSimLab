"""C1 state tax thresholds, CF-01 closure across them, and run isolation between states.

Threshold and closure values are the WARPSimLab_C1_Verification.md table at 2027 unit scale with federal tax on. "At"
is the stated household; "below" is one dollar less wages or pension; "above" adds one traditional dollar. WI cannot
have a negative claim, so its lower wage control stays on the no-claim side. Closure funds a 1 or 100 shortfall from
100,000 traditional savings only; trials count the coordinator evaluations the solver makes.
"""

import pytest

from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
from src.warpsimlab.sim.engines import taxEngine, taxFundingEngine
from src.warpsimlab.sim.simulation import run_pipeline
from src.warpsimlab.sim.simulationObject import StateTaxDraw, StateTaxIncome
from tests.architectural_helpers import assert_tree_equal, make_person, make_portfolio, make_simulation
from tests.module_tests.sim.engines.tax_test_helpers import coordinated_tax, household_year


# state, ages, owner income, the field lowered for "below", state tax below / at / above,
# and for shortfalls 1 and 100: final draw, residual, trials.
THRESHOLDS = {
    "WI": ((68, 68), dict(husband_adjusted_wages=35_000.0, wife_adjusted_wages=35_000.0), "wife_adjusted_wages",
           (1_554.501730, 1_554.554432, 2_034.554432),
           {1.0: (545.648128, 0.829647, 4), 100.0: (658.124800, 0.850176, 4)}),
    "NY": ((50, None), dict(husband_adjusted_wages=223_400.0), "husband_adjusted_wages",
           (12_492.892000, 12_492.950000, 12_854.823720),
           {1.0: (560.207255, 0.709255, 7), 100.0: (713.285505, 0.777844, 7)}),
    "NJ": ((70, None), dict(husband_pension=100_000.0), "husband_pension",
           (332.482500, 332.500000, 1_850.159531),
           {1.0: (2_036.587386, 0.412747, 7), 100.0: (2_169.380542, 0.419599, 7)}),
}


def threshold_household(state):
    ages, income, lowered, taxes, closures = THRESHOLDS[state]
    return household_year(state, ages[0], ages[1]), income


def state_tax(parts, income, extra=None):
    values = dict(income)
    if extra:
        for key, amount in extra.items():
            values[key] = values.get(key, 0.0) + amount
    total = 0.0
    for amount in values.values():
        total += amount
    return coordinated_tax(parts, total, detail=StateTaxIncome(**values))


@pytest.mark.parametrize("state", THRESHOLDS)
def test_state_tax_jumps_by_the_full_amount_at_the_exact_boundary(state):
    parts, income = threshold_household(state)
    lowered = THRESHOLDS[state][2]
    below, at, above = THRESHOLDS[state][3]
    assert state_tax(parts, income, {lowered: -1.0})[2] == pytest.approx(below, rel=0, abs=1e-6)
    assert state_tax(parts, income)[2] == pytest.approx(at, rel=0, abs=1e-6)
    assert state_tax(parts, income, {"husband_traditional_distributions": 1.0})[2] == pytest.approx(above, rel=0, abs=1e-6)
    # One dollar below changes the tax by a marginal rate; one dollar above loses the whole benefit at once.
    assert at - below < 0.1
    assert above - at > 300.0


def test_new_york_boundary_jump_is_the_recapture_step_plus_one_marginal_dollar():
    # Methodology R6: the NY Single recapture adjustment is 568 at 223,400 and 929.80522 at 223,401 of AGI; the dollar
    # itself is taxed at 6.85%.
    parts, income = threshold_household("NY")
    jump = state_tax(parts, income, {"husband_traditional_distributions": 1.0})[2] - state_tax(parts, income)[2]
    assert jump == pytest.approx(929.80522 - 568.0 + 0.0685, rel=0, abs=1e-9)


@pytest.mark.parametrize("shortfall", [1.0, 100.0])
@pytest.mark.parametrize("state", THRESHOLDS)
def test_closure_converges_across_the_boundary_from_traditional_savings(monkeypatch, state, shortfall):
    parts, income = threshold_household(state)
    cfg, run_context, year_cache = parts
    detail = StateTaxIncome(**income)
    before = StateTaxIncome(**income)
    total = sum(income.values())
    initial = coordinated_tax(parts, total, detail=detail)
    calls = []
    real = taxEngine.calculate_total_income_tax_split

    def record(*args, **kwargs):
        calls.append(kwargs["trial_draw"])
        return real(*args, **kwargs)

    monkeypatch.setattr(taxEngine, "calculate_total_income_tax_split", record)
    ownership = taxFundingEngine.FundingOwnership(100_000.0, 0.0, True, state == "WI")
    result = taxFundingEngine.solve_tax_funding(shortfall, (0.0, 100_000.0, 0.0, 0.0, 0.0), initial, total, 0.0,
                                                year_cache, cfg, run_context, 0.0, 0.0, state_income=detail,
                                                ownership=ownership)
    monkeypatch.undo()
    draw, residual, trials = THRESHOLDS[state][4][shortfall]
    assert result.withdrawal == pytest.approx(draw, rel=0, abs=1e-6)
    assert result.residual == pytest.approx(residual, rel=0, abs=1e-6)
    assert len(calls) == trials
    assert not result.insufficient_assets
    assert detail == before
    # The traditional draw is the husband's: his account holds all 100,000.
    for trial in calls:
        assert trial.wife_traditional == 0.0
        assert trial.husband_hsa == 0.0
    # Independent recomputation: the accepted draw funds the shortfall plus the tax it creates.
    funded = state_tax(parts, income, {"husband_traditional_distributions": result.withdrawal})
    recomputed = shortfall + funded[3] - initial[3] - result.withdrawal
    assert result.residual == pytest.approx(recomputed, rel=0, abs=1e-9)
    assert abs(recomputed) <= taxFundingEngine.TAX_FUNDING_TOLERANCE


@pytest.mark.parametrize("state", THRESHOLDS)
def test_repeated_zero_trials_restore_the_exact_baseline(state):
    parts, income = threshold_household(state)
    detail = StateTaxIncome(**income)
    total = sum(income.values())
    baseline = coordinated_tax(parts, total, detail=detail)
    positive = coordinated_tax(parts, total + 50.0, detail=detail, trial_draw=StateTaxDraw(husband_traditional=50.0))
    assert positive[3] > baseline[3]
    for repeat in range(3):
        assert coordinated_tax(parts, total, detail=detail, trial_draw=StateTaxDraw()) == baseline
        assert coordinated_tax(parts, total, detail=detail) == baseline
    assert detail == StateTaxIncome(**income)


def run_state(state):
    config = make_simulation(years_to_simulate=3, calculate_income_taxes=True, calculate_state_taxes=True,
                             state_of_residence=state, second_person_enabled=True, always_use_expense_mode=True)
    spending = DynamicExpenses()
    spending.add_expense(start_year=2027, cost=90_000.0)
    husband = make_person(age=68, retire_age=65, pension=40_000.0, pension_age=65, ss=30_000.0, ss_age=67)
    wife = make_person(age=66, retire_age=70, income=35_000.0)
    return run_pipeline(make_portfolio(equity_pre=200_000.0, cash_post=20_000.0), make_portfolio(hsa_cash=10_000.0),
                        husband, wife, spending, config, force_num_sims=1)["core"]


def test_state_changes_between_runs_leave_no_run_state_behind():
    fresh = {}
    for state in ("WI", "NY", "NJ", "OH"):
        fresh[state] = run_state(state)
    # The same states in another order, after one another, reproduce each fresh run exactly.
    for state in ("NJ", "OH", "NY", "WI", "NJ"):
        assert_tree_equal(run_state(state), fresh[state], state)
    totals = set()
    for state, core in fresh.items():
        totals.add(float(core["state_income_tax"][0, 1:].sum()))
    assert len(totals) == 4
