from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from src.warpsimlab.sim import run_sim_retirement_ss_comparison_report as mod
from src.warpsimlab.utils.constants import MONTE_CARLO_COMPARISON_RUNS, MONTE_CARLO_DEPLETION_RUNS
from tests.architectural_helpers import make_person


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


def test_deterministic_portfolio_at_retirement_single_person():
    total_assets = np.array(
        [
            [100.0, 110.0, 120.0, 130.0, 140.0],
        ]
    )

    husband = SimpleNamespace(
        age=60,
        retire_age=63,
    )

    result = mod._deterministic_portfolio_at_retirement(
        total_assets,
        husband,
        None,
        False,
    )

    assert result == pytest.approx(130.0)


def test_deterministic_portfolio_at_retirement_couple_uses_later_retirement():
    total_assets = np.array(
        [
            [100.0, 110.0, 120.0, 130.0, 140.0, 150.0],
        ]
    )

    husband = SimpleNamespace(
        age=60,
        retire_age=63,
    )

    wife = SimpleNamespace(
        age=50,
        retire_age=55,
    )

    result = mod._deterministic_portfolio_at_retirement(
        total_assets,
        husband,
        wife,
        True,
    )

    assert result == pytest.approx(150.0)


def test_deterministic_portfolio_at_retirement_clamps_to_simulation_end():
    total_assets = np.array(
        [
            [100.0, 110.0, 120.0],
        ]
    )

    husband = SimpleNamespace(
        age=60,
        retire_age=80,
    )

    result = mod._deterministic_portfolio_at_retirement(
        total_assets,
        husband,
        None,
        False,
    )

    assert result == pytest.approx(120.0)


def test_deterministic_portfolio_at_retirement_rejects_non_2d_array():
    husband = SimpleNamespace(
        age=60,
        retire_age=65,
    )

    with pytest.raises(
        ValueError,
        match="Expected a 2D deterministic portfolio array",
    ):
        mod._deterministic_portfolio_at_retirement(
            np.array([100.0, 90.0]),
            husband,
            None,
            False,
        )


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
            "breakdown_by_class": {"ss": series, "pension": zeros, "annuity": zeros},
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

    # The caller's person and configuration are unchanged.
    assert husband.retire_age == 65
    assert husband.ss_age == 67
    assert config.num_sims == 5000
    assert config.include_realestate is True
