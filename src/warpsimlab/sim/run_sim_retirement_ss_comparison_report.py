# run_sim_retirement_ss_comparison_report.py

from dataclasses import replace

import copy
import cProfile
import pstats
import numpy as np
from datetime import datetime

from .simulation import run_pipeline, build_comparison_mc_config
from src.warpsimlab.reports.report_data import RetirementSSComparisonReportData
from src.warpsimlab.reports.retirement_ss_comparison_report import generate_retirement_ss_comparison_report


PROFILE_RETIREMENT_SS_REPORT = False


SS_FACTORS = {
    62: 0.70,
    63: 0.75,
    64: 0.80,
    65: 0.867,
    66: 0.933,
    67: 1.00,
    68: 1.08,
    69: 1.16,
    70: 1.24,
}


def _years_until_event(person, age_attribute):
    return int(getattr(person, age_attribute)) - int(person.age)


def _household_event_age(husband, wife, second_person_enabled, age_attribute):
    husband_event_age = int(getattr(husband, age_attribute))

    if not second_person_enabled or wife is None:
        return husband_event_age

    wife_event_age = int(getattr(wife, age_attribute))
    husband_years = _years_until_event(husband, age_attribute)
    wife_years = _years_until_event(wife, age_attribute)

    if husband_years > wife_years:
        return husband_event_age

    if wife_years > husband_years:
        return wife_event_age

    return max(husband_event_age, wife_event_age)


def _clamp_social_security_age(age):
    return max(62, min(70, int(age)))


def _adjust_social_security(person, baseline_person, year_shift):
    if year_shift == 0:
        return

    baseline_ss_age = int(baseline_person.ss_age)
    requested_ss_age = baseline_ss_age + int(year_shift)
    actual_ss_age = _clamp_social_security_age(requested_ss_age)
    baseline_factor_age = _clamp_social_security_age(baseline_ss_age)

    baseline_factor = SS_FACTORS[baseline_factor_age]
    new_factor = SS_FACTORS[actual_ss_age]
    baseline_ss = float(baseline_person.ss)

    if baseline_factor > 0.0:
        baseline_pia = baseline_ss / baseline_factor
    else:
        baseline_pia = baseline_ss

    person.ss_age = actual_ss_age
    person.ss = round(baseline_pia * new_factor, 2)


def _build_case_persons(husband, wife, second_person_enabled, retirement_shift, social_security_shift):
    case_husband = copy.deepcopy(husband)
    case_wife = None

    if second_person_enabled and wife is not None:
        case_wife = copy.deepcopy(wife)

    # Preserve a retirement age of zero and prevent negative comparison ages.
    if husband.retire_age != 0:
        case_husband.retire_age = max(0, int(husband.retire_age) + int(retirement_shift))

    _adjust_social_security(case_husband, husband, social_security_shift)

    if case_wife is not None:
        if wife.retire_age != 0:
            case_wife.retire_age = max(0, int(wife.retire_age) + int(retirement_shift))

        _adjust_social_security(case_wife, wife, social_security_shift)

    return case_husband, case_wife


def _deterministic_portfolio_at_retirement(core, case_husband, case_wife, second_person_enabled):
    husband_year = _years_until_event(case_husband, "retire_age")
    wife_year = -1
    if second_person_enabled and case_wife is not None:
        wife_year = _years_until_event(case_wife, "retire_age")

    # Retirement begins when all surviving household members have retired.
    for year in range(_last_operating_index(core) + 1):
        husband_alive = core["husband_alive"][0, year]
        wife_alive = second_person_enabled and core["wife_alive"][0, year]

        if husband_alive and year < husband_year:
            continue
        if wife_alive and year < wife_year:
            continue

        # Distinguish retirement at simulation start from retirement in the past.
        if year == 0:
            if not ((husband_alive and husband_year == 0) or (wife_alive and wife_year == 0)):
                return None

        return float(core["total_assets"][0, year])

    return None


def _last_operating_index(core):
    last = core["total_assets"].shape[1] - 1
    if core["terminal_year"][0] >= 0:
        last -= 1
    return last


def _monthly_retirement_income(core, index):
    # Index zero is the opening balance. The final death snapshot has no income.
    if index < 1 or index > _last_operating_index(core):
        return None

    income = core["breakdown_by_class"]
    return float((income["ss"][0, index] + income["pension"][0, index] + income["annuity"][0, index]) / 12.0)


def _deterministic_monthly_retirement_income(core, case_husband, case_wife, second_person_enabled):
    retirement_age = _household_event_age(case_husband, case_wife, second_person_enabled, "retire_age")
    retirement_index = _years_until_event(case_husband, "retire_age")
    if second_person_enabled and case_wife is not None:
        retirement_index = max(retirement_index, _years_until_event(case_wife, "retire_age"))

    # Use the same reference person as the household retirement label, including tied dates.
    return _monthly_retirement_income(core, retirement_index + 70 - retirement_age)


def _deterministic_final_monthly_retirement_income(core):
    return _monthly_retirement_income(core, _last_operating_index(core))


def _deterministic_lifetime_total(values):
    values = np.asarray(values, dtype=float)

    if values.ndim != 2:
        raise ValueError("Expected a 2D deterministic array, " f"got shape {values.shape}")

    return float(np.sum(values[0]))


def _build_case_result(deterministic_pipeline_result, depletion_statistics, case_husband, case_wife,
    second_person_enabled, requested_retirement_age, requested_ss_age, baseline_retirement_age, baseline_ss_age):

    deterministic_core = deterministic_pipeline_result["core"]
    actual_retirement_age = _household_event_age(case_husband, case_wife, second_person_enabled, "retire_age")
    actual_ss_age = _household_event_age(case_husband, case_wife, second_person_enabled, "ss_age")

    husband_timing = {
        "current_age": int(case_husband.age),
        "retirement_age": int(case_husband.retire_age),
        "social_security_age": int(case_husband.ss_age),
        "social_security_amount": float(case_husband.ss),
    }

    wife_timing = None

    if second_person_enabled and case_wife is not None:
        wife_timing = {
            "current_age": int(case_wife.age),
            "retirement_age": int(case_wife.retire_age),
            "social_security_age": int(case_wife.ss_age),
            "social_security_amount": float(case_wife.ss),
        }

    deterministic_total_assets = np.asarray(deterministic_core["total_assets"], dtype=float)
    deterministic_ending_portfolio = float(deterministic_total_assets[0, -1])

    return {
        "requested_retirement_age": int(requested_retirement_age),
        "requested_social_security_age": int(requested_ss_age),
        "actual_household_retirement_age": int(actual_retirement_age),
        "actual_household_social_security_age": int(actual_ss_age),

        "is_current_retirement_timing": int(requested_retirement_age) == int(baseline_retirement_age),
        "is_current_social_security_timing": int(requested_ss_age) == int(baseline_ss_age),
        "is_current_timing": (
            int(requested_retirement_age) == int(baseline_retirement_age)
            and int(requested_ss_age) == int(baseline_ss_age)
        ),

        "husband": husband_timing,
        "wife": wife_timing,

        # -----------------------------------------------------
        # Deterministic financial quantities
        # -----------------------------------------------------

        "deterministic_ending_portfolio": deterministic_ending_portfolio,
        
        "deterministic_portfolio_at_retirement": _deterministic_portfolio_at_retirement(
            deterministic_core, case_husband, case_wife, second_person_enabled),

        "deterministic_total_social_security": _deterministic_lifetime_total(
            deterministic_core["breakdown_by_class"]["ss"]),

        "deterministic_monthly_retirement_income": _deterministic_monthly_retirement_income(
            deterministic_core, case_husband, case_wife, second_person_enabled),

        "deterministic_final_monthly_retirement_income": _deterministic_final_monthly_retirement_income(
            deterministic_core),

        "deterministic_lifetime_taxes": _deterministic_lifetime_total(deterministic_core["taxes"]),

        "deterministic_lifetime_funding_gap": _deterministic_lifetime_total(
            deterministic_core["funding_gap"]),

        "depletion": depletion_statistics,
    }


def run_sim_retirement_ss_comparison_report(
    husband_portfolio,
    wife_portfolio,
    husband,
    wife,
    expenses,
    sim_config,
):
    report_options = getattr(sim_config, "report_options", {}) or {}

    retirement_ages = sorted({int(value) for value in report_options.get("retirement_ages", [])})
    social_security_ages = sorted({int(value) for value in report_options.get("social_security_ages", [])})

    second_person_enabled = bool(getattr(sim_config, "second_person_enabled", False) and wife is not None)

    baseline_retirement_age = _household_event_age(husband, wife, second_person_enabled, "retire_age")
    baseline_ss_age = _household_event_age(husband, wife, second_person_enabled, "ss_age")

    retirement_ages = sorted(set(retirement_ages + [int(baseline_retirement_age)]))
    social_security_ages = sorted(set(social_security_ages + [int(baseline_ss_age)]))

    baseline = {
        "household_retirement_age": int(baseline_retirement_age),
        "household_social_security_age": int(baseline_ss_age),
        "husband": {
            "current_age": int(husband.age),
            "retirement_age": int(husband.retire_age),
            "social_security_age": int(husband.ss_age),
            "social_security_amount": float(husband.ss),
        },
        "wife": None,
    }

    if second_person_enabled:
        baseline["wife"] = {
            "current_age": int(wife.age),
            "retirement_age": int(wife.retire_age),
            "social_security_age": int(wife.ss_age),
            "social_security_amount": float(wife.ss),
        }


    cases = []
    effective_years = None

    # Compare investable portfolios without supplementary simulations or overlays.
    deterministic_config = replace(sim_config, sim_type="portfolio_sim", results_mode="fill",
        include_realestate=False, show_simulated_shortfall_rate=False, calculate_simulated_shortfall_rate=False,
        overlay_tax_impacts=False, overlay_fund_expense_impacts=False)

    if PROFILE_RETIREMENT_SS_REPORT:
        profiler = cProfile.Profile()
        profiler.enable()

    for retirement_age in retirement_ages:
        retirement_shift = retirement_age - baseline_retirement_age

        for ss_age in social_security_ages:
            ss_shift = ss_age - baseline_ss_age

            case_husband, case_wife = _build_case_persons(husband, wife, second_person_enabled,
                retirement_shift, ss_shift)

            deterministic_result = run_pipeline(husband_portfolio, wife_portfolio, case_husband, case_wife,
                expenses, deterministic_config, force_num_sims=1, build_plot_data=False)

            is_current = retirement_shift == 0 and ss_shift == 0

            if is_current:
                effective_years = deterministic_result["years"]

            mc_config = build_comparison_mc_config(deterministic_config, is_current)

            mc_result = run_pipeline(husband_portfolio, wife_portfolio, case_husband, case_wife,
                expenses, mc_config, depletion_num_sims=mc_config.num_sims, balances_only=True, build_plot_data=False)

            cases.append(_build_case_result(deterministic_result, mc_result["depletion_statistics"],
                case_husband, case_wife, second_person_enabled, retirement_age, ss_age,
                baseline_retirement_age, baseline_ss_age))

    if PROFILE_RETIREMENT_SS_REPORT:
        profiler.disable()

        stats = pstats.Stats(profiler)
        stats.strip_dirs()
        stats.sort_stats("cumulative")
        stats.print_stats(40)
        stats.print_stats("monteCarloEngine")

    generated_timestamp = datetime.now()
    visible_report_id = generated_timestamp.strftime("%Y-%m-%d %H:%M:%S")
    
    if effective_years is None:
        effective_years = int(sim_config.years_to_simulate)

    projection_end_year = int(sim_config.start_year) + int(effective_years)

    sequence_risk_note = ""
    if sim_config.sequence_risk_enabled and sim_config.sequence_risk_timing != "None":
        sequence_risk_note = (
            f"Sequence Risk: {sim_config.sequence_risk_timing}, "
            f"{sim_config.sequence_risk_depth.lower()} severity, "
            f"{sim_config.sequence_risk_length.lower()} duration. "
            "The downturn applies to both the portfolio projections and Monte Carlo simulations."
        )

    report_data = RetirementSSComparisonReportData(
        report_options=report_options,
        report_metadata={
            "Report Title": "WARPSimLab Retirement & Social Security Timing Comparison Report",
            "Generated Timestamp": visible_report_id,
            "Report ID": visible_report_id,
            "Report Type": "retirement_ss_comparison_report",
            "Sequence Risk Note": sequence_risk_note,
            "Output Format": "HTML",
            "Projection Period": f"{int(sim_config.start_year)}-{projection_end_year}",
            "Report Basis": (
                "Real Dollars (Inflation Adjusted)"
                if getattr(sim_config, "inflation_mode", None) == "real"
                else "Raw Dollars (Future Nominal Values)"
            ),
        },
        baseline=baseline,
        retirement_ages=retirement_ages,
        social_security_ages=social_security_ages,
        comparison_cases=cases,
        warnings=[],
    )

    return generate_retirement_ss_comparison_report(report_data)