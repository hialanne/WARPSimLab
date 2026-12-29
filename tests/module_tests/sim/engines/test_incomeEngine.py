
from src.warpsimlab.sim.simulationObject import PathContext

from src.warpsimlab.sim.simulationObject import RunContext
import types
import pytest

from src.warpsimlab.sim.engines.incomeEngine import (
    initialize_income_engine_for_simulation,
    calculate_income_breakdown,
    calculate_pre_tax_401k_contributions,
    apply_employee_401k_to_income,
)
from src.warpsimlab.sim.engines import monteCarloEngine
from tests.architectural_helpers import make_market_period_selection


def make_person(
    *,
    age=40,
    retire_age=65,
    income=100000.0,
    ss_age=67,
    ss=20000.0,
    pension_age=65,
    pension=12000.0,
    pension_inflation_adjustment_pct=0.0,
    annuity_age=70,
    annuity=5000.0,
    annual_401k_contribution=10000.0,
    annual_employer_match=5000.0,
):
    return types.SimpleNamespace(
        age=age,
        retire_age=retire_age,
        income=income,
        ss_age=ss_age,
        ss=ss,
        pension_age=pension_age,
        pension=pension,
        pension_inflation_adjustment_pct=pension_inflation_adjustment_pct,
        annuity_age=annuity_age,
        annuity=annuity,
        annual_401k_contribution=annual_401k_contribution,
        annual_employer_match=annual_employer_match,
    )


def make_config(
    *,
    inflation_rate=0.0,
    inflation_delta=0.0,
    second_person_enabled=False,
    years_to_simulate=10,
):
    return types.SimpleNamespace(
        market_period_selection=make_market_period_selection(inflation=inflation_rate * 100.0),
        inflation_delta=inflation_delta,
        second_person_enabled=second_person_enabled,
        years_to_simulate=years_to_simulate,
        results_mode="standard",
        sim_type="cashflow_sim",
        monte_carlo_mode="pathBasedAnnualSampling",
    )


def init_income(husband, wife, sim_config, *, path_context=None, run_context=None):
    if path_context is None:
        path_context = PathContext()
    if run_context is None:
        run_context = RunContext()
    # Run preparation supplies the constant inflation consumed by the income engine.
    monteCarloEngine.prepare_market_path_sampling(sim_config, run_context=run_context)
    initialize_income_engine_for_simulation(husband, wife, sim_config, run_context=run_context, path_context=path_context)
    return sim_config




def test_income_breakdown_inflation_applies_to_work_ss_and_configured_pension():
    path_context = PathContext()
    run_context = RunContext()
    husband = make_person(
        age=68,
        income=100.0,
        retire_age=75,
        ss_age=67,
        ss=20.0,
        pension_age=60,
        pension=30.0,
        pension_inflation_adjustment_pct=50.0,
        annuity_age=70,
        annuity=40.0,
    )
    wife = make_person(
        income=0.0,
        ss=0.0,
        pension=0.0,
        annuity=0.0,
    )
    sim_config = make_config(
        inflation_rate=0.1,
        second_person_enabled=False,
        years_to_simulate=10,
    )
    init_income(husband, wife, sim_config, path_context=path_context, run_context=run_context)

    out = calculate_income_breakdown(
        husband,
        wife,
        curr_husband_age=70,
        curr_wife_age=0,
        rmd_h=5.0,
        rmd_w=0.0,
        year=2,
        husband_alive=True,
        wife_alive=False,
        sim_config=sim_config, run_context=run_context, path_context=path_context)

    assert out["by_class"]["work"] == pytest.approx(100.0 * (1.10 ** 2))
    assert out["by_class"]["ss"] == pytest.approx(20.0 * (1.10 ** 2))
    assert out["by_class"]["pension"] == pytest.approx(30.0 * (1.05 ** 2))
    assert out["by_class"]["annuity"] == pytest.approx(40.0)
    assert out["by_class"]["rmd"] == pytest.approx(5.0)

    expected_husband = (
        100.0 * (1.10 ** 2)
        + 20.0 * (1.10 ** 2)
        + 30.0 * (1.05 ** 2)
        + 40.0
        + 5.0
    )
    assert out["by_person"]["husband"] == pytest.approx(expected_husband)
    assert out["by_person"]["wife"] == pytest.approx(0.0)
    assert out["total"] == pytest.approx(sum(out["by_class"].values()))


def test_income_breakdown_second_person_disabled_should_ignore_wife_rmd_everywhere():
    path_context = PathContext()
    run_context = RunContext()
    husband = make_person(income=0.0, ss=0.0, pension=0.0, annuity=0.0)
    wife = make_person(income=0.0, ss=0.0, pension=0.0, annuity=0.0)
    sim_config = make_config(
        second_person_enabled=False,
        years_to_simulate=10,
    )
    init_income(husband, wife, sim_config, path_context=path_context, run_context=run_context)

    out = calculate_income_breakdown(
        husband,
        wife,
        curr_husband_age=80,
        curr_wife_age=80,
        rmd_h=100.0,
        rmd_w=200.0,
        year=0,
        husband_alive=True,
        wife_alive=False,
        sim_config=sim_config, run_context=run_context, path_context=path_context)
    assert out["by_person"]["husband"] == pytest.approx(100.0)
    assert out["by_person"]["wife"] == pytest.approx(0.0)
    assert out["by_class"]["rmd"] == pytest.approx(100.0)
    assert out["total"] == pytest.approx(100.0)


# -------------------------
# Social Security through calculate_income_breakdown
# -------------------------

def test_social_security_caps_the_start_age_at_70_and_follows_inflation():
    path_context = PathContext()
    run_context = RunContext()
    husband = make_person(
        age=68,
        ss_age=67,
        ss=100.0,
        income=0.0,
        pension=0.0,
        annuity=0.0,
        retire_age=0,
    )
    wife = make_person(
        age=69,
        ss_age=75,
        ss=200.0,
        income=0.0,
        pension=0.0,
        annuity=0.0,
        retire_age=0,
    )
    sim_config = make_config(inflation_rate=0.1, second_person_enabled=True)
    init_income(husband, wife, sim_config, path_context=path_context, run_context=run_context)

    out = calculate_income_breakdown(husband, wife, 69, 70, 0.0, 0.0, 1, True, True, sim_config, run_context=run_context, path_context=path_context)

    assert out["by_person"]["husband"] == pytest.approx(100.0 * 1.10)
    assert out["by_person"]["wife"] == pytest.approx(200.0 * 1.10)
    assert out["by_class"]["ss"] == pytest.approx(300.0 * 1.10)
    # A year younger, the spouse has not reached the age-70 cap.
    out = calculate_income_breakdown(husband, wife, 69, 69, 0.0, 0.0, 1, True, True, sim_config, run_context=run_context, path_context=path_context)
    assert out["by_person"]["wife"] == 0.0


def test_social_security_is_zero_for_a_disabled_second_person():
    path_context = PathContext()
    run_context = RunContext()
    husband = make_person(
        age=70, ss_age=67, ss=100.0, income=0.0, pension=0.0, annuity=0.0, retire_age=0
    )
    wife = make_person(
        age=90, ss_age=60, ss=999.0, income=0.0, pension=0.0, annuity=0.0, retire_age=0
    )
    sim_config = make_config(second_person_enabled=False)
    init_income(husband, wife, sim_config, path_context=path_context, run_context=run_context)

    out = calculate_income_breakdown(husband, wife, 70, 90, 0.0, 0.0, 0, True, True, sim_config, run_context=run_context, path_context=path_context)

    assert out["by_person"]["husband"] == pytest.approx(100.0)
    assert out["by_person"]["wife"] == pytest.approx(0.0)
    assert out["by_class"]["ss"] == pytest.approx(100.0)


@pytest.mark.parametrize("survivor", ["husband", "wife"])
@pytest.mark.parametrize("survivor_age,expected", [(66, 0.0), (67, 220.0)])
def test_survivor_receives_the_larger_benefit_from_their_own_start_age(survivor, survivor_age, expected):
    path_context = PathContext()
    run_context = RunContext()
    people = {"husband": make_person(ss=100.0, pension=0.0, annuity=0.0, retire_age=0), "wife": make_person(ss=200.0, pension=0.0, annuity=0.0, retire_age=0)}
    sim_config = make_config(inflation_rate=0.1, second_person_enabled=True)
    init_income(people["husband"], people["wife"], sim_config, path_context=path_context, run_context=run_context)

    ages = {"husband": 80, "wife": 80, survivor: survivor_age}
    out = calculate_income_breakdown(people["husband"], people["wife"], ages["husband"], ages["wife"], 0.0, 0.0, 1, survivor == "husband",
                                     survivor == "wife", sim_config, run_context=run_context, path_context=path_context)

    # The larger benefit is 200 * 1.10, whichever spouse earned it.
    assert out["by_person"].pop(survivor) == pytest.approx(expected)
    assert list(out["by_person"].values()) == [0.0]


# -------------------------
# calculate_pre_tax_401k_contributions
# -------------------------

def test_calculate_pre_tax_401k_contributions_inflated_until_retirement():
    path_context = PathContext()
    person = make_person(
        age=40,
        retire_age=65,
        annual_401k_contribution=100.0,
        annual_employer_match=50.0,
        income=1000.0,
        ss=0.0,
        pension=0.0,
        annuity=0.0,
    )
    husband = person
    wife = make_person(income=0.0, ss=0.0, pension=0.0, annuity=0.0)
    sim_config = make_config(inflation_rate=0.1, second_person_enabled=False)
    init_income(husband, wife, sim_config, path_context=path_context)

    employee, employer = calculate_pre_tax_401k_contributions(
        person, current_age=50, year=2, alive=True, sim_config=sim_config, path_context=path_context)
    assert employee == pytest.approx(100.0 * (1.10 ** 2))
    assert employer == pytest.approx(50.0 * (1.10 ** 2))

    employee2, employer2 = calculate_pre_tax_401k_contributions(
        person, current_age=65, year=2, alive=True, sim_config=sim_config, path_context=path_context)
    assert employee2 == pytest.approx(0.0)
    assert employer2 == pytest.approx(0.0)


def test_calculate_pre_tax_401k_contributions_zero_when_retired():
    path_context = PathContext()
    person = make_person(
        retire_age=60,
        annual_401k_contribution=123.0,
        annual_employer_match=45.0,
    )
    husband = person
    wife = make_person(income=0.0, ss=0.0, pension=0.0, annuity=0.0)
    sim_config = make_config(inflation_rate=0.1)
    init_income(husband, wife, sim_config, path_context=path_context)

    employee, employer = calculate_pre_tax_401k_contributions(
        person, current_age=75, year=10, alive=True, sim_config=sim_config, path_context=path_context)

    assert employee == pytest.approx(0.0)
    assert employer == pytest.approx(0.0)


def test_calculate_pre_tax_401k_contributions_employee_capped_by_current_work_income():
    path_context = PathContext()
    person = make_person(
        retire_age=65,
        income=100.0,
        annual_401k_contribution=250.0,
        annual_employer_match=50.0,
        ss=0.0,
        pension=0.0,
        annuity=0.0,
    )
    husband = person
    wife = make_person(income=0.0, ss=0.0, pension=0.0, annuity=0.0)
    sim_config = make_config()
    init_income(husband, wife, sim_config, path_context=path_context)

    employee, employer = calculate_pre_tax_401k_contributions(
        person, current_age=50, year=0, alive=True, sim_config=sim_config, path_context=path_context)

    assert employee == pytest.approx(100.0)
    assert employer == pytest.approx(50.0)


def test_calculate_pre_tax_401k_contributions_employer_zero_when_employee_zero():
    path_context = PathContext()
    person = make_person(
        retire_age=65,
        income=0.0,
        annual_401k_contribution=100.0,
        annual_employer_match=50.0,
        ss=0.0,
        pension=0.0,
        annuity=0.0,
    )
    husband = person
    wife = make_person(income=0.0, ss=0.0, pension=0.0, annuity=0.0)
    sim_config = make_config()
    init_income(husband, wife, sim_config, path_context=path_context)

    employee, employer = calculate_pre_tax_401k_contributions(
        person, current_age=50, year=0, alive=True, sim_config=sim_config, path_context=path_context)

    assert employee == pytest.approx(0.0)
    assert employer == pytest.approx(0.0)


# -------------------------
# apply_employee_401k_to_income
# -------------------------

def test_apply_employee_401k_to_income_mutates_expected_fields():
    gross_income = {
        "total": 1000.0,
        "by_person": {"husband": 600.0, "wife": 400.0},
        "by_class": {
            "work": 1000.0,
            "pension": 0.0,
            "annuity": 0.0,
            "ss": 0.0,
            "rmd": 0.0,
            "withdrawal": 0.0,
            "bond_interest": 0.0,
            "cash_interest": 0.0,
            "qualified_equity_distributions": 0.0,
        },
    }

    apply_employee_401k_to_income(
        gross_income, employee_contribution=100.0, person_key="husband"
    )

    assert gross_income["total"] == pytest.approx(900.0)
    assert gross_income["by_person"]["husband"] == pytest.approx(500.0)
    assert gross_income["by_person"]["wife"] == pytest.approx(400.0)
    assert gross_income["by_class"]["work"] == pytest.approx(900.0)

    assert gross_income["by_class"]["pension"] == pytest.approx(0.0)
    assert gross_income["by_class"]["annuity"] == pytest.approx(0.0)
    assert gross_income["by_class"]["ss"] == pytest.approx(0.0)
    assert gross_income["by_class"]["rmd"] == pytest.approx(0.0)
    assert gross_income["by_class"]["withdrawal"] == pytest.approx(0.0)
    assert gross_income["by_class"]["bond_interest"] == pytest.approx(0.0)
    assert gross_income["by_class"]["cash_interest"] == pytest.approx(0.0)
    assert gross_income["by_class"]["qualified_equity_distributions"] == pytest.approx(0.0)


def test_apply_employee_401k_to_income_noop_when_nonpositive():
    gross_income = {
        "total": 1000.0,
        "by_person": {"husband": 600.0, "wife": 400.0},
        "by_class": {
            "work": 1000.0,
            "pension": 0.0,
            "annuity": 0.0,
            "ss": 0.0,
            "rmd": 0.0,
            "withdrawal": 0.0,
            "bond_interest": 0.0,
            "cash_interest": 0.0,
            "qualified_equity_distributions": 0.0,
        },
    }

    apply_employee_401k_to_income(
        gross_income, employee_contribution=0.0, person_key="husband"
    )

    assert gross_income["total"] == pytest.approx(1000.0)
    assert gross_income["by_person"]["husband"] == pytest.approx(600.0)
    assert gross_income["by_person"]["wife"] == pytest.approx(400.0)
    assert gross_income["by_class"]["work"] == pytest.approx(1000.0)
    assert gross_income["by_class"]["pension"] == pytest.approx(0.0)
    assert gross_income["by_class"]["annuity"] == pytest.approx(0.0)
    assert gross_income["by_class"]["ss"] == pytest.approx(0.0)
    assert gross_income["by_class"]["rmd"] == pytest.approx(0.0)
    assert gross_income["by_class"]["withdrawal"] == pytest.approx(0.0)
    assert gross_income["by_class"]["bond_interest"] == pytest.approx(0.0)
    assert gross_income["by_class"]["cash_interest"] == pytest.approx(0.0)
    assert gross_income["by_class"]["qualified_equity_distributions"] == pytest.approx(0.0)