from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
from src.warpsimlab.sim import run_sim_retirement_ss_comparison_report as mod
from src.warpsimlab.utils.constants import MONTE_CARLO_COMPARISON_RUNS, MONTE_CARLO_DEPLETION_RUNS
from tests.architectural_helpers import make_market_period_selection, make_person, make_portfolio, make_simulation


def test_clamp_social_security_age_limits_range():
    assert mod._clamp_social_security_age(50) == 62
    assert mod._clamp_social_security_age(62) == 62
    assert mod._clamp_social_security_age(67) == 67
    assert mod._clamp_social_security_age(70) == 70
    assert mod._clamp_social_security_age(80) == 70


def test_years_until_event_uses_current_age():
    person = SimpleNamespace(
        age=60,
        retire_age=67,
    )

    assert mod._years_until_event(
        person,
        "retire_age",
    ) == 7


def test_household_event_age_single_person_returns_husband_age():
    husband = SimpleNamespace(
        age=60,
        retire_age=67,
    )

    wife = SimpleNamespace(
        age=50,
        retire_age=70,
    )

    result = mod._household_event_age(
        husband,
        wife,
        False,
        "retire_age",
    )

    assert result == 67


def test_household_event_age_uses_person_whose_event_occurs_last():
    husband = SimpleNamespace(
        age=60,
        retire_age=67,
    )

    wife = SimpleNamespace(
        age=50,
        retire_age=60,
    )

    result = mod._household_event_age(
        husband,
        wife,
        True,
        "retire_age",
    )

    # Husband retires in 7 years.
    # Wife retires in 10 years.
    assert result == 60


def test_household_event_age_tie_uses_larger_event_age():
    husband = SimpleNamespace(
        age=60,
        retire_age=67,
    )

    wife = SimpleNamespace(
        age=55,
        retire_age=62,
    )

    result = mod._household_event_age(
        husband,
        wife,
        True,
        "retire_age",
    )

    assert result == 67


def test_adjust_social_security_from_full_retirement_age_to_age_70():
    baseline = SimpleNamespace(
        ss_age=67,
        ss=12000.0,
    )

    person = SimpleNamespace(
        ss_age=67,
        ss=12000.0,
    )

    mod._adjust_social_security(
        person,
        baseline,
        year_shift=3,
    )

    assert person.ss_age == 70
    assert person.ss == pytest.approx(14880.0)


def test_adjust_social_security_clamps_to_age_62():
    baseline = SimpleNamespace(
        ss_age=67,
        ss=12000.0,
    )

    person = SimpleNamespace(
        ss_age=67,
        ss=12000.0,
    )

    mod._adjust_social_security(
        person,
        baseline,
        year_shift=-20,
    )

    assert person.ss_age == 62
    assert person.ss == pytest.approx(8400.0)


def test_adjust_social_security_zero_shift_leaves_values_unchanged():
    baseline = SimpleNamespace(
        ss_age=67,
        ss=12000.0,
    )

    person = SimpleNamespace(
        ss_age=67,
        ss=12000.0,
    )

    mod._adjust_social_security(
        person,
        baseline,
        year_shift=0,
    )

    assert person.ss_age == 67
    assert person.ss == pytest.approx(12000.0)


def test_build_case_persons_shifts_couple_without_modifying_originals():
    husband = SimpleNamespace(
        age=60,
        retire_age=67,
        ss_age=67,
        ss=12000.0,
    )

    wife = SimpleNamespace(
        age=58,
        retire_age=65,
        ss_age=65,
        ss=10000.0,
    )

    case_husband, case_wife = mod._build_case_persons(
        husband,
        wife,
        True,
        retirement_shift=2,
        social_security_shift=1,
    )

    assert case_husband.retire_age == 69
    assert case_husband.ss_age == 68

    assert case_wife.retire_age == 67
    assert case_wife.ss_age == 66

    assert husband.retire_age == 67
    assert husband.ss_age == 67

    assert wife.retire_age == 65
    assert wife.ss_age == 65

    assert case_husband is not husband
    assert case_wife is not wife


def test_build_case_persons_single_person_does_not_create_wife():
    husband = SimpleNamespace(
        age=60,
        retire_age=67,
        ss_age=67,
        ss=12000.0,
    )

    wife = SimpleNamespace(
        age=58,
        retire_age=65,
        ss_age=65,
        ss=10000.0,
    )

    case_husband, case_wife = mod._build_case_persons(
        husband,
        wife,
        False,
        retirement_shift=1,
        social_security_shift=1,
    )

    assert case_husband.retire_age == 68
    assert case_husband.ss_age == 68
    assert case_wife is None


def _portfolio_core(balances, husband_dies=None, wife_dies=None, terminal_year=-1):
    """A one-path core with the year index in which each person is first absent, or None for a survivor."""
    years = np.arange(len(balances))
    alive = []
    for death in (husband_dies, wife_dies):
        if death is None:
            death = len(balances)
        alive.append((years < death).reshape(1, -1))
    return {"total_assets": np.array([balances], dtype=float), "husband_alive": alive[0], "wife_alive": alive[1],
            "terminal_year": np.array([terminal_year])}


def test_deterministic_portfolio_at_retirement_single_person():
    core = _portfolio_core([100.0, 110.0, 120.0, 130.0, 140.0])
    husband = make_person(age=60, retire_age=63)

    assert mod._deterministic_portfolio_at_retirement(core, husband, None, False) == pytest.approx(130.0)


@pytest.mark.parametrize("husband,wife", [((60, 63), (50, 55)), ((50, 55), (60, 63))])
def test_deterministic_portfolio_at_retirement_couple_uses_later_retirement(husband, wife):
    core = _portfolio_core([100.0, 110.0, 120.0, 130.0, 140.0, 150.0])
    people = [make_person(age=age, retire_age=retire_age) for age, retire_age in (husband, wife)]

    assert mod._deterministic_portfolio_at_retirement(core, *people, True) == pytest.approx(150.0)
    # A disabled second person is ignored.
    assert mod._deterministic_portfolio_at_retirement(core, *people, False) == 100.0 + 10.0 * (husband[1] - husband[0])


@pytest.mark.parametrize("retire_age,expected", [(59, None), (60, 100.0), (62, 120.0), (63, None)])
def test_portfolio_at_retirement_is_unavailable_outside_the_projection(retire_age, expected):
    core = _portfolio_core([100.0, 110.0, 120.0])
    person = make_person(age=60, retire_age=retire_age)

    # Ages 60 through 62 are modeled. Another year's balance must not stand in for a missing one.
    assert mod._deterministic_portfolio_at_retirement(core, person, None, False) == expected


@pytest.mark.parametrize("husband_years,wife_years,husband_dies,wife_dies,expected", [
    (5, 2, 3, None, 130.0),         # The husband dies while working. His wife has already retired.
    (2, 5, None, 3, 130.0),
    (5, 4, 3, None, 140.0),         # The survivor still has a year to work.
    (5, 2, 5, None, 150.0),         # Death in the scheduled retirement year changes nothing.
    (-3, 5, None, 2, 120.0),        # Retired before the simulation, then widowed by a working spouse.
    (0, -2, None, None, 100.0),     # The last retirement is at the start.
    (-1, -2, None, None, None),     # Both retirements are in the past.
    (0, -2, 0, None, None),         # Only the survivor counts, and that retirement is in the past.
    (9, 9, None, None, None),
])
def test_portfolio_at_retirement_follows_surviving_household_members(husband_years, wife_years, husband_dies, wife_dies, expected):
    core = _portfolio_core([100.0, 110.0, 120.0, 130.0, 140.0, 150.0], husband_dies, wife_dies)
    husband = make_person(age=60, retire_age=60 + husband_years)
    wife = make_person(age=55, retire_age=55 + wife_years)
    assert mod._deterministic_portfolio_at_retirement(core, husband, wife, True) == expected


@pytest.mark.parametrize("retire_age,expected", [(62, 120.0), (63, None)])
def test_portfolio_at_retirement_excludes_the_final_death_snapshot(retire_age, expected):
    core = _portfolio_core([100.0, 110.0, 120.0, 130.0], husband_dies=3, terminal_year=2029)
    person = make_person(age=60, retire_age=retire_age)
    assert mod._deterministic_portfolio_at_retirement(core, person, None, False) == expected


def test_deterministic_portfolio_at_retirement_rejects_non_2d_array():
    core = _portfolio_core([100.0, 90.0])
    core["total_assets"] = core["total_assets"][0]

    with pytest.raises(IndexError):
        mod._deterministic_portfolio_at_retirement(core, make_person(age=60, retire_age=60), None, False)


def test_deterministic_lifetime_total_sums_first_deterministic_path():
    values = np.array(
        [
            [0.0, 100.0, 200.0, 300.0],
        ]
    )

    assert mod._deterministic_lifetime_total(
        values
    ) == pytest.approx(600.0)


def test_deterministic_lifetime_total_rejects_non_2d_array():
    with pytest.raises(
        ValueError,
        match="Expected a 2D deterministic array",
    ):
        mod._deterministic_lifetime_total(
            np.array([1.0, 2.0, 3.0])
        )


def test_run_report_uses_one_deterministic_and_one_monte_carlo_execution_per_timing_case(monkeypatch, scenario_builders):
    calls = []

    def fake_run_pipeline(*args, **kwargs):
        sim_config = args[5]
        calls.append({"husband": args[2], "wife": args[3], "sim_config": sim_config, "kwargs": kwargs})
        series = np.array([[0.0, 1200.0, 1200.0, 1200.0, 1200.0, 1200.0, 1200.0, 1200.0, 1200.0, 1200.0, 1200.0, 1200.0]])
        zeros = np.zeros_like(series)
        core = {
            "total_assets": np.array([[100.0] * 12]),
            "husband_alive": np.ones((1, 12), dtype=bool),
            "wife_alive": np.zeros((1, 12), dtype=bool),
            "breakdown_by_class": {"ss": series, "pension": zeros, "annuity": zeros},
            "taxes": np.array([[0.0] + [50.0] * 11]),
            "funding_gap": zeros,
            "terminal_year": np.array([-1]),
        }
        depletion_statistics = None
        if sim_config.results_mode == "risk_analysis":
            depletion_statistics = {"scenario_count": sim_config.num_sims, "depletion_percent": 12.0}
        return {"years": 11, "core": core, "depletion_statistics": depletion_statistics}

    captured = {}

    def fake_generate(report_data):
        captured["report_data"] = report_data
        return "timing.html"

    monkeypatch.setattr(mod, "run_pipeline", fake_run_pipeline)
    monkeypatch.setattr(mod, "generate_retirement_ss_comparison_report", fake_generate)

    husband = make_person(age=60, retire_age=65, ss=24000.0, ss_age=67)
    config = scenario_builders.make_config(start_year=2026, years_to_simulate=11, num_sims=5000,
        include_realestate=True, report_options={"retirement_ages": [63], "social_security_ages": [70]})

    assert mod.run_sim_retirement_ss_comparison_report(None, None, husband, None, None, config) == "timing.html"

    # Retirement ages 63 and 65 crossed with claiming ages 67 and 70.
    expected_timing = [(63, 67), (63, 70), (65, 67), (65, 70)]
    assert len(calls) == 8
    for index in range(4):
        deterministic = calls[2 * index]
        monte_carlo = calls[2 * index + 1]
        is_current = expected_timing[index] == (65, 67)

        # Deterministic results remain full because the report uses income, tax and expense detail.
        assert deterministic["kwargs"] == {"force_num_sims": 1, "build_plot_data": False}
        assert deterministic["sim_config"].results_mode == "fill"
        assert deterministic["sim_config"].calculate_simulated_shortfall_rate is False
        assert deterministic["husband"].retire_age == expected_timing[index][0]
        assert deterministic["husband"].ss_age == expected_timing[index][1]

        expected_sims = MONTE_CARLO_COMPARISON_RUNS
        if is_current:
            expected_sims = MONTE_CARLO_DEPLETION_RUNS

        mc_config = monte_carlo["sim_config"]
        assert monte_carlo["kwargs"] == {"depletion_num_sims": expected_sims, "balances_only": True, "build_plot_data": False}
        assert monte_carlo["husband"] is deterministic["husband"]
        assert monte_carlo["wife"] is None
        assert mc_config.num_sims == expected_sims
        assert mc_config.results_mode == "risk_analysis"
        assert mc_config.risk_analysis_mode == "monte_carlo"
        assert mc_config.calculate_simulated_shortfall_rate is True
        assert mc_config.include_realestate is False

    cases = captured["report_data"].comparison_cases
    current_flags = []
    depletion_counts = []
    for case in cases:
        current_flags.append(case["is_current_timing"])
        depletion_counts.append(case["depletion"]["scenario_count"])
    assert current_flags == [False, False, True, False]
    assert depletion_counts == [100, 100, 250, 100]
    assert cases[2]["depletion"]["depletion_percent"] == pytest.approx(12.0)
    assert cases[2]["deterministic_lifetime_taxes"] == pytest.approx(550.0)
    assert captured["report_data"].report_metadata["Projection Period"] == "2026-2037"

    # The caller's person and configuration are unchanged.
    assert husband.retire_age == 65
    assert husband.ss_age == 67
    assert config.num_sims == 5000
    assert config.include_realestate is True


@pytest.mark.parametrize("husband,wife,expected", [
    (dict(age=60, retire_age=67), None, 10),
    (dict(age=60, retire_age=67), dict(age=50, retire_age=60), 20),    # The spouse retires last and turns 70 in 20 years.
    (dict(age=50, retire_age=60), dict(age=60, retire_age=67), 20),
    (dict(age=60, retire_age=67), dict(age=55, retire_age=62), 10),    # Same year: the older person's age is used.
    (dict(age=55, retire_age=62), dict(age=60, retire_age=67), 10),
    (dict(age=70, retire_age=65), None, None),                         # Already 70 in the opening balance.
    (dict(age=44, retire_age=65), None, None),                         # Reaches 70 a year after the projection.
    (dict(age=45, retire_age=65), None, 25),
])
def test_age_70_income_follows_the_last_person_to_retire(husband, wife, expected):
    # Income of 12 per elapsed year makes the monthly amount equal to the year it was taken from.
    series = 12.0 * np.arange(26.0).reshape(1, 26)
    zeros = np.zeros_like(series)
    core = {"total_assets": zeros, "terminal_year": np.array([-1]), "breakdown_by_class": dict(ss=series, pension=zeros, annuity=zeros)}
    spouse = None
    if wife is not None:
        spouse = make_person(**wife)
    assert mod._deterministic_monthly_retirement_income(core, make_person(**husband), spouse, spouse is not None) == expected


def _run_cases(monkeypatch, husband, expenses=None, portfolio=None, **config):
    captured = []
    monkeypatch.setattr(mod, "generate_retirement_ss_comparison_report", captured.append)
    mod.run_sim_retirement_ss_comparison_report(portfolio or make_portfolio(), make_portfolio(), husband, make_person(),
                                                expenses or DynamicExpenses(), make_simulation(**config))
    return {(case["requested_retirement_age"], case["requested_social_security_age"]): case for case in captured[0].comparison_cases}


def test_age_70_and_final_income_come_from_the_simulated_years(monkeypatch):
    """Pension starts at 70 and the annuity at 71, so a one-year shift in either direction changes the age-70 amount."""
    husband = make_person(age=66, retire_age=67, ss=24000.0, ss_age=67, pension=12000.0, pension_age=70, annuity=6000.0, annuity_age=71)
    options = {"retirement_ages": [67], "social_security_ages": [67, 70]}
    cases = _run_cases(monkeypatch, husband, years_to_simulate=6, report_options=options)
    for claiming_age, benefit, years in ((67, 24000.0, 6), (70, 24000.0 * 1.24, 3)):
        case = cases[67, claiming_age]
        assert case["deterministic_monthly_retirement_income"] == pytest.approx((benefit + 12000.0) / 12.0)
        assert case["deterministic_final_monthly_retirement_income"] == pytest.approx((benefit + 18000.0) / 12.0)
        assert case["deterministic_total_social_security"] == pytest.approx(benefit * years)


@pytest.mark.parametrize("death_age,age_70_income", [(70, None), (71, 2000.0)])
def test_final_death_snapshot_supplies_no_income_or_retirement_balance(monkeypatch, death_age, age_70_income):
    husband = make_person(age=66, retire_age=68, ss=24000.0, ss_age=67, modeled_death_age=death_age)
    options = {"retirement_ages": [68, 70], "social_security_ages": [67]}
    cases = _run_cases(monkeypatch, husband, years_to_simulate=10, report_options=options)
    assert cases[68, 67]["deterministic_monthly_retirement_income"] == age_70_income
    # The last living year pays a full benefit. The snapshot after it pays nothing.
    assert cases[68, 67]["deterministic_final_monthly_retirement_income"] == pytest.approx(2000.0)
    assert cases[68, 67]["deterministic_portfolio_at_retirement"] == pytest.approx(2 * 24000.0)
    expected = None
    if death_age == 71:
        expected = pytest.approx(4 * 24000.0)
    assert cases[70, 67]["deterministic_portfolio_at_retirement"] == expected


def test_lifetime_taxes_and_portfolio_follow_the_years_worked(monkeypatch):
    """Payroll tax of 7.65% on 100,000 is the only cost, and take-home pay is the only saving."""
    husband = make_person(age=60, retire_age=63, income=100000.0)
    options = {"retirement_ages": [63, 65], "social_security_ages": [67]}
    cases = _run_cases(monkeypatch, husband, years_to_simulate=8, calculate_payroll_taxes=True, report_options=options)
    for retirement_age, years_worked in ((63, 2), (65, 4)):
        case = cases[retirement_age, 99]
        assert case["deterministic_lifetime_taxes"] == pytest.approx(7650.0 * years_worked)
        assert case["deterministic_portfolio_at_retirement"] == pytest.approx(92350.0 * years_worked)
        assert case["deterministic_ending_portfolio"] == pytest.approx(92350.0 * years_worked)


def test_real_dollar_income_keeps_the_entered_benefit(monkeypatch):
    husband = make_person(age=65, retire_age=65, ss=24000.0, ss_age=67)
    options = {"retirement_ages": [65], "social_security_ages": [67]}
    settings = dict(years_to_simulate=8, market_period_selection=make_market_period_selection(inflation=3.0), report_options=options)
    real = _run_cases(monkeypatch, husband, inflation_mode="real", **settings)[65, 67]
    nominal = _run_cases(monkeypatch, husband, inflation_mode="nominal", **settings)[65, 67]
    assert real["deterministic_monthly_retirement_income"] == pytest.approx(2000.0)
    assert real["deterministic_final_monthly_retirement_income"] == pytest.approx(2000.0)
    assert real["deterministic_total_social_security"] == pytest.approx(7 * 24000.0)
    assert nominal["deterministic_monthly_retirement_income"] == pytest.approx(2000.0 * 1.03 ** 5)
    assert nominal["deterministic_final_monthly_retirement_income"] == pytest.approx(2000.0 * 1.03 ** 8)


@pytest.mark.parametrize("husband_age,wife_age,shift,expected", [
    (67, 65, -5, (62, 60)),
    (67, 3, -5, (62, 0)),       # An adjusted age stops at zero.
    (67, 0, -5, (62, 0)),
    (67, 0, 3, (70, 0)),        # Zero means no working years, and a later household retirement does not add any.
    (0, 67, 3, (0, 70)),
])
def test_retirement_shift_never_produces_a_negative_age(husband_age, wife_age, shift, expected):
    husband, wife = make_person(age=60, retire_age=husband_age), make_person(age=58, retire_age=wife_age)
    case_husband, case_wife = mod._build_case_persons(husband, wife, True, shift, 0)
    assert (case_husband.retire_age, case_wife.retire_age) == expected


def _run_couple(monkeypatch, husband, wife, retirement_ages, **config):
    captured = []
    monkeypatch.setattr(mod, "generate_retirement_ss_comparison_report", captured.append)
    mod.run_sim_retirement_ss_comparison_report(make_portfolio(), make_portfolio(), husband, wife, DynamicExpenses(),
        make_simulation(second_person_enabled=True, report_options={"retirement_ages": retirement_ages, "social_security_ages": [67]}, **config))
    return {case["requested_retirement_age"]: case for case in captured[0].comparison_cases if case["is_current_social_security_timing"]}


def test_report_completes_when_a_spouse_has_a_retirement_age_of_zero(monkeypatch):
    """The husband saves 50,000 a year. The spouse's entered income must never be earned."""
    husband = make_person(age=60, retire_age=67, income=50000.0, ss_age=67)
    wife = make_person(age=58, retire_age=0, income=30000.0, ss_age=67)
    cases = _run_couple(monkeypatch, husband, wife, [62, 67, 70], years_to_simulate=12)
    for retirement_age, years_worked in ((62, 1), (67, 6), (70, 9)):
        assert cases[retirement_age]["deterministic_portfolio_at_retirement"] == pytest.approx(50000.0 * years_worked)
        assert cases[retirement_age]["deterministic_ending_portfolio"] == pytest.approx(50000.0 * years_worked)


def test_retirement_balance_follows_the_survivor_in_the_simulator(monkeypatch):
    """The husband earns 50,000 for three years and dies at 64. The wife's 10,000 pension starts that year."""
    husband = make_person(age=60, retire_age=67, income=50000.0, ss_age=67, modeled_death_age=64)
    wife = make_person(age=58, retire_age=60, pension=10000.0, pension_age=62, ss_age=65)
    cases = _run_couple(monkeypatch, husband, wife, [62, 67, 70], years_to_simulate=12)
    # At 62 the husband retires while alive, in year 2, after one year of work.
    assert cases[62]["deterministic_portfolio_at_retirement"] == pytest.approx(50000.0)
    # Otherwise the household retires when he dies, in year 4, not in his scheduled year 7.
    assert cases[67]["deterministic_portfolio_at_retirement"] == pytest.approx(150000.0 + 10000.0)
    # The three-year shift also moves the wife's own retirement to year 5.
    assert cases[70]["deterministic_portfolio_at_retirement"] == pytest.approx(150000.0 + 2 * 10000.0)
    assert cases[67]["deterministic_ending_portfolio"] == pytest.approx(150000.0 + 9 * 10000.0)


@pytest.mark.parametrize("enabled,timing,described", [(True, "Early downturn", True), (True, "None", False), (False, "Early downturn", False)])
def test_metadata_describes_a_downturn_exactly_when_it_changes_the_ending_portfolio(monkeypatch, enabled, timing, described):
    captured = []
    monkeypatch.setattr(mod, "generate_retirement_ss_comparison_report", captured.append)
    market = make_market_period_selection(equities=6, bonds=3)
    config = make_simulation(years_to_simulate=3, market_period_selection=market, rebalance_every_year=False, sequence_risk_enabled=enabled,
                             sequence_risk_timing=timing, sequence_risk_length="Medium", sequence_risk_depth="Moderate",
                             report_options={"retirement_ages": [70], "social_security_ages": [70]})
    mod.run_sim_retirement_ss_comparison_report(make_portfolio(equity_post=500, bond_post=500), make_portfolio(),
        make_person(age=70, retire_age=70, ss_age=70), make_person(), DynamicExpenses(), config)
    note = captured[0].report_metadata["Sequence Risk Note"]
    ending = captured[0].comparison_cases[0]["deterministic_ending_portfolio"]
    steady = 500 * 1.06 ** 3 + 500 * 1.03 ** 3
    if described:
        assert note.startswith("Sequence Risk: Early downturn, moderate severity, medium duration.")
        assert ending < 0.9 * steady
    else:
        assert note == ""
        assert ending == pytest.approx(steady, rel=1e-12)
