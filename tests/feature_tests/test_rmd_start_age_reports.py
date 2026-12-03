"""Tax Report modeled RMD starting ages and first RMD years, from the real pipeline to rendered HTML.

Report-data keys keep the internal husband/wife names; the renderer shows You/Spouse labels. Each person's
starting age is 73 for an estimated birth year (start_year - initial_age) before 1960 and 75 otherwise.
"""

import numpy as np
import pytest

from src.warpsimlab.reports import tax_report
from src.warpsimlab.reports.report_data import TaxReportData
from src.warpsimlab.sim.run_sim_tax_report import build_tax_report_data_from_pipeline
from src.warpsimlab.sim.simulation import run_pipeline
from tests.architectural_helpers import make_execution_case


def couple_case(husband_age, wife_age):
    case = make_execution_case(years_to_simulate=10)
    case["husband"].age, case["husband"].modeled_death_age = husband_age, None
    case["wife"].age, case["wife"].modeled_death_age = wife_age, None
    return case


def single_case(age):
    case = make_execution_case(years_to_simulate=10, second_person_enabled=False, tax_filing_status="Single",
                               special_income_streams=[])
    case["husband"].age, case["husband"].modeled_death_age = age, None
    # The inactive spouse would be in the age-73 cohort; she must not appear in the report.
    case["wife"].age = 72
    return case


def first_positive_year(summary, field):
    for year, value in zip(summary["year"], summary[field]):
        if value > 0:
            return int(year)
    return None


def report_for(case):
    return TaxReportData(**build_tax_report_data_from_pipeline(**case))


@pytest.mark.parametrize("husband_age, wife_age, husband_start, wife_start, husband_first, wife_first", [
    (67, 66, 73, 75, 2032, 2035),
    (66, 67, 75, 73, 2035, 2032),
])
def test_couple_report_shows_each_persons_starting_age_and_first_rmd_year(husband_age, wife_age, husband_start,
                                                                           wife_start, husband_first, wife_first):
    case = couple_case(husband_age, wife_age)
    summary = run_pipeline(**case)["summary_results"]
    report = report_for(case)
    rmd = report.rmd_summary

    assert rmd["Husband RMD Starting Age"] == husband_start
    assert rmd["Wife RMD Starting Age"] == wife_start
    assert rmd["Husband First RMD Year"] == husband_first == first_positive_year(summary, "rmd_husband")
    assert rmd["Wife First RMD Year"] == wife_first == first_positive_year(summary, "rmd_wife")
    assert "RMD Starting Age" not in rmd

    html = tax_report._render_rmd_analysis(report)
    assert f"<tr><th>Your RMD Starting Age</th><td>{husband_start}</td></tr>" in html
    assert f"<tr><th>Spouse&#x27;s RMD Starting Age</th><td>{wife_start}</td></tr>" in html
    assert f"<tr><th>Your First RMD Year</th><td>{husband_first}</td></tr>" in html
    assert f"<tr><th>Spouse&#x27;s First RMD Year</th><td>{wife_first}</td></tr>" in html
    insight = (f"Required Minimum Distributions begin for you in {husband_first} "
               f"and for your spouse in {wife_first}.")
    assert insight in tax_report._render_tax_insights(report)


@pytest.mark.parametrize("age, start_age, first_year", [(65, 75, 2036), (66, 75, 2035), (67, 73, 2032),
                                                        (73, 73, 2027)])
def test_single_person_report_shows_one_neutral_starting_age(age, start_age, first_year):
    case = single_case(age)
    summary = run_pipeline(**case)["summary_results"]
    report = report_for(case)
    rmd = report.rmd_summary

    assert rmd["RMD Starting Age"] == start_age
    assert rmd["First RMD Year"] == first_year == first_positive_year(summary, "rmd")
    assert not any("Husband" in key or "Wife" in key for key in rmd)

    html = tax_report._render_rmd_analysis(report)
    assert f"<tr><th>RMD Starting Age</th><td>{start_age}</td></tr>" in html
    assert f"<tr><th>First RMD Year</th><td>{first_year}</td></tr>" in html
    assert "Spouse" not in html and "Your" not in html


def test_starting_age_is_reported_when_no_rmd_occurs_within_the_horizon():
    # The Spouse is 60 in 2026 (1966, starting age 75) and reaches only 70 by 2036.
    case = couple_case(67, 60)
    report = report_for(case)
    rmd = report.rmd_summary

    assert rmd["Wife RMD Starting Age"] == 75
    assert rmd["Wife First RMD Year"] is None
    assert rmd["Wife Lifetime Required RMD"] == 0.0
    html = tax_report._render_rmd_analysis(report)
    assert "<tr><th>Spouse&#x27;s RMD Starting Age</th><td>75</td></tr>" in html
    assert "<tr><th>Spouse&#x27;s First RMD Year</th><td>No RMD</td></tr>" in html
    insights = tax_report._render_tax_insights(report)
    assert "Required Minimum Distributions begin for you in 2032." in insights
    assert "for your spouse" not in insights


def test_report_documents_the_birth_year_estimation_limitation():
    report = report_for(couple_case(67, 66))
    limitations = " ".join(tax_report._render_tax_model_limitations(report).split())
    analysis = " ".join(tax_report._render_rmd_analysis(report).split())

    assert ("use a modeled starting age of 73 for estimated birth years before 1960 and 75 for estimated birth "
            "years of 1960 or later") in limitations
    assert "subtracting the individual's initial age from the simulation start year" in limitations
    assert "1959/1960 birth year boundary" in limitations
    assert "RMD starting ages are determined independently for each individual." in analysis


def test_report_rmd_totals_match_pipeline_results_for_mixed_cohorts():
    case = couple_case(67, 66)
    summary = run_pipeline(**case)["summary_results"]
    rmd = report_for(case).rmd_summary

    assert rmd["Husband Lifetime Required RMD"] == pytest.approx(float(np.sum(summary["rmd_husband"])), rel=1e-12)
    assert rmd["Wife Lifetime Required RMD"] == pytest.approx(float(np.sum(summary["rmd_wife"])), rel=1e-12)
    # The Spouse (1960 cohort) has nothing before 2035, when she is 75.
    for year, value in zip(summary["year"], summary["rmd_wife"]):
        if year < 2035:
            assert value == 0.0
