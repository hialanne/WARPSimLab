"""You/Spouse terminology end to end: real pipeline -> report data -> HTML/CSV presentation.

Display labels change only at the presentation boundary. Results keys, report-data keys, ownership
identifiers, mortality events, and numeric values remain those of the internal husband/wife model.
The two people always have different ages and balances so that a reversed association is detected.
"""

import copy
import csv

import numpy as np
import pytest

from src.warpsimlab.reports import tax_report
from src.warpsimlab.reports import year_by_year_report
from src.warpsimlab.reports.report_data import TaxReportData
from src.warpsimlab.sim.run_sim_tax_report import build_tax_report_data_from_pipeline
from src.warpsimlab.sim.run_sim_year_by_year_report import build_year_by_year_report_data_from_pipeline
from src.warpsimlab.sim.simulation import run_pipeline
from tests.architectural_helpers import make_execution_case

PERSON_RESULT_KEYS = ("rmd_husband", "rmd_wife", "qcd_husband", "qcd_wife", "taxable_rmd_husband", "taxable_rmd_wife",
                      "irmaa_husband", "irmaa_wife", "medicare_cost_husband", "medicare_cost_wife", "husband_alive",
                      "wife_alive", "husband_death_event", "wife_death_event", "qcd_rmd_offset_husband",
                      "qcd_rmd_offset_wife")


def _case_with_deaths(husband_death_age, wife_death_age):
    case = make_execution_case()
    case["husband"].modeled_death_age = husband_death_age
    case["wife"].modeled_death_age = wife_death_age
    return case


def _rmd_case():
    # Both people are past RMD age, have different balances, and have different QCD settings.
    case = make_execution_case(years_to_simulate=4)
    case["husband"].age, case["husband"].retire_age, case["husband"].modeled_death_age = 75, 75, None
    case["wife"].age, case["wife"].retire_age, case["wife"].modeled_death_age = 73, 73, None
    qcd = case["sim_config"].qcd_settings
    qcd["husband"].update(enabled=True, mode="Fixed Amount", amount=1000.0, start_age=73.0)
    qcd["wife"].update(enabled=True, mode="Fixed Amount", amount=3000.0, start_age=73.0)
    return case


def test_results_keep_internal_person_keys_and_no_display_names():
    case = make_execution_case()
    owners_before = copy.deepcopy(case["sim_config"].special_income_streams)
    summary = run_pipeline(**case)["summary_results"]

    for key in PERSON_RESULT_KEYS:
        assert key in summary, key
    for key in summary:
        lowered = key.lower()
        assert "you" not in lowered and "spouse" not in lowered, key
    # Running the pipeline never rewrites ownership identifiers in the input configuration.
    assert case["sim_config"].special_income_streams == owners_before
    assert case["sim_config"].special_income_streams[0]["owner"] == "wife"
    assert case["sim_config"].roth_flows[0]["owner"] == "husband"


def test_wife_owned_special_income_follows_spouse_age():
    # The stream is owned by "wife" (age 66) for ages 67-69, so it pays in years 1-3 only.
    summary = run_pipeline(**make_execution_case())["summary_results"]

    paying_years = []
    for index, amount in enumerate(summary["special_income"]):
        if amount > 0.0:
            paying_years.append(index)
    assert paying_years == [1, 2, 3]


@pytest.mark.parametrize("husband_death_age,wife_death_age,expected_events", [
    (None, None, {}),
    (72, None, {4: "Your Death"}),
    (None, 70, {4: "Spouse's Death"}),
    (71, 70, {3: "Your Death", 4: "Spouse's Death"}),
    (72, 70, {4: "Both Died"}),
])
def test_year_by_year_life_events_match_modeled_deaths(husband_death_age, wife_death_age, expected_events):
    case = _case_with_deaths(husband_death_age, wife_death_age)
    summary = run_pipeline(**case)["summary_results"]
    report = build_year_by_year_report_data_from_pipeline(**case)

    assert len(report.year_rows) == len(summary["year"])
    for index, row in enumerate(report.year_rows):
        assert row["Life Event"] == expected_events.get(index, ""), index
        assert bool(summary["husband_death_event"][index]) is (expected_events.get(index) in ("Your Death", "Both Died"))
        assert bool(summary["wife_death_event"][index]) is (expected_events.get(index) in ("Spouse's Death", "Both Died"))
        assert row["Age 1"] == case["husband"].age + index
        assert row["Age 2"] == case["wife"].age + index
        assert "Your Age" not in row and "Age" not in row


def test_year_by_year_csv_person_columns_carry_the_matching_persons_values(tmp_path):
    case = _case_with_deaths(71, 70)
    summary = run_pipeline(**case)["summary_results"]
    report = build_year_by_year_report_data_from_pipeline(**case)
    report.report_options["table_detail"] = "Detailed"

    csv_path = year_by_year_report._write_csv(report, str(tmp_path), "terminology")
    with open(csv_path, newline="", encoding="utf-8") as f:
        records = list(csv.DictReader(f))

    assert len(records) == len(summary["year"])
    # Gross Income is earned outside the portfolio, before employee contributions. RMDs and investment income are excluded.
    sources = ("wages", "employee_401k_contributions", "hsa_employee_contributions", "social_security", "pensions", "annuities", "special_income")
    external_income = sum(summary[name] for name in sources)
    assert not np.allclose(external_income, summary["gross_income"])
    events = []
    for index, record in enumerate(records):
        assert record["Your Age"] == str(68 + index)
        assert record["Spouse's Age"] == str(66 + index)
        assert float(record["Gross Income"]) == pytest.approx(float(external_income[index]), rel=1e-12, abs=1e-8)
        if record["Life Event"]:
            events.append((index, record["Life Event"]))
    assert events == [(3, "Your Death"), (4, "Spouse's Death")]


def test_tax_report_person_columns_carry_the_matching_persons_values(tmp_path):
    case = _rmd_case()
    summary = run_pipeline(**case)["summary_results"]
    report = TaxReportData(**build_tax_report_data_from_pipeline(**case))

    # Guard that the data can expose a reversal: the two people's values differ.
    assert not np.allclose(summary["rmd_husband"][1:], summary["rmd_wife"][1:])
    assert not np.allclose(summary["qcd_husband"][1:], summary["qcd_wife"][1:])

    tax_report._write_yearly_tax_csv(report, str(tmp_path), "terminology")
    with open(tmp_path / "tax_year_by_year_terminology.csv", newline="", encoding="utf-8") as f:
        records = list(csv.DictReader(f))

    assert len(records) == len(report.yearly_tax_rows)
    for record, row in zip(records, report.yearly_tax_rows):
        index = row["Year"] - 2026
        assert record["Your Age"] == str(75 + index)
        assert record["Spouse's Age"] == str(73 + index)
        assert float(record["Your Required RMD"]) == pytest.approx(float(summary["rmd_husband"][index]), rel=1e-12)
        assert float(record["Spouse's Required RMD"]) == pytest.approx(float(summary["rmd_wife"][index]), rel=1e-12)
        assert float(record["Your QCD"]) == pytest.approx(float(summary["qcd_husband"][index]), rel=1e-12)
        assert float(record["Spouse's QCD"]) == pytest.approx(float(summary["qcd_wife"][index]), rel=1e-12)
        assert row["Husband Required RMD"] == pytest.approx(float(summary["rmd_husband"][index]), rel=1e-12)
        assert row["Wife QCD"] == pytest.approx(float(summary["qcd_wife"][index]), rel=1e-12)

    rmd = report.rmd_summary
    assert rmd["Husband First RMD Year"] == 2027
    assert rmd["Wife First RMD Year"] == 2027
    assert rmd["Husband Lifetime Required RMD"] == pytest.approx(float(np.sum(summary["rmd_husband"])), rel=1e-12)
    assert rmd["Wife Lifetime QCD"] == pytest.approx(float(np.sum(summary["qcd_wife"])), rel=1e-12)
    html = tax_report._render_rmd_analysis(report)
    assert f"<tr><th>Your Lifetime Required RMD</th><td>${rmd['Husband Lifetime Required RMD']:,.0f}</td></tr>" in html
    assert f"<tr><th>Spouse&#x27;s Lifetime QCD</th><td>${rmd['Wife Lifetime QCD']:,.0f}</td></tr>" in html
    assert "Required Minimum Distributions begin for both you and your spouse in 2027." in tax_report._render_tax_insights(report)


def test_single_person_reports_use_neutral_age_and_no_spouse_labels(tmp_path):
    case = make_execution_case(second_person_enabled=False, tax_filing_status="Single", special_income_streams=[],
                               roth_flows=[])
    case["husband"].modeled_death_age = 72
    year_report = build_year_by_year_report_data_from_pipeline(**case)
    tax_data = TaxReportData(**build_tax_report_data_from_pipeline(**case))

    assert "Age" in year_report.year_rows[0]
    assert "Age 1" not in year_report.year_rows[0]
    life_events = []
    for row in year_report.year_rows:
        if row["Life Event"]:
            life_events.append(row["Life Event"])
    assert life_events == ["Your Death"]
    assert "Age" in tax_data.yearly_tax_rows[0] and "Husband Age" not in tax_data.yearly_tax_rows[0]
    assert "First RMD Year" in tax_data.rmd_summary

    tax_report._write_yearly_tax_csv(tax_data, str(tmp_path), "single")
    with open(tmp_path / "tax_year_by_year_single.csv", newline="", encoding="utf-8") as f:
        header = next(csv.reader(f))
    assert header == list(tax_data.yearly_tax_rows[0].keys())
    html = tax_report._render_yearly_tax_table(tax_data) + tax_report._render_rmd_analysis(tax_data)
    assert "Your" not in html and "Spouse" not in html
