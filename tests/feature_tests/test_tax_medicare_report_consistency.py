"""Tax and Medicare Report agreement with the modeled core and the published 2027 datasets.

Real pipeline, real report-data builder and real HTML renderer. Expected dollars are independent 2027 arithmetic:
IRS Rev. Proc. 2026-35 federal tables and CMS 2027 Part B and Part D IRMAA amounts, at 0% inflation.
"""

import csv

import numpy as np
import pytest

from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
from src.warpsimlab.reports import tax_report
from src.warpsimlab.reports.report_data import TaxReportData
from src.warpsimlab.sim.run_sim_tax_report import _build_irmaa_reference_rows, build_tax_report_data_from_pipeline
from src.warpsimlab.sim.simulation import run_pipeline
from tests.architectural_helpers import make_execution_case, make_person, make_portfolio, make_simulation


# Annual surcharge per person: 12 * (209.40 * Part B multiplier + Part D amount). As published by CMS, the highest tier
# starts at the top threshold, so tier 4 ends below it.
PUBLISHED_2027_REFERENCE = [
    ("No IRMAA", "Up to $112,000", "Up to $224,000", 0.0),
    ("Tier 1", "Over $112,000 to $141,000", "Over $224,000 to $282,000", 1_189.92),
    ("Tier 2", "Over $141,000 to $177,000", "Over $282,000 to $354,000", 2_989.20),
    ("Tier 3", "Over $177,000 to $212,000", "Over $354,000 to $424,000", 4_788.48),
    ("Tier 4", "Over $212,000 and under $500,000", "Over $424,000 and under $750,000", 6_587.76),
    ("Tier 5", "$500,000 or more", "$750,000 or more", 7_187.52),
]


def test_irmaa_reference_rows_match_published_2027_medicare_data():
    rows = _build_irmaa_reference_rows()
    assert len(rows) == 6
    previous = 0.0
    for row, (tier, single_range, joint_range, annual) in zip(rows, PUBLISHED_2027_REFERENCE):
        assert row["Tier"] == tier
        assert row["Single MAGI Range"] == single_range
        assert row["Married Filing Jointly MAGI Range"] == joint_range
        assert row["Annual IRMAA / Person"] == pytest.approx(annual, rel=0, abs=1e-9)
        assert row["Annual IRMAA / Two People"] == pytest.approx(2 * annual, rel=0, abs=1e-9)
        assert row["Increase / Person"] == pytest.approx(annual - previous, rel=0, abs=1e-9)
        previous = annual


def make_case():
    # Single retiree from 2027: 60,000 pension, 2,400 entered Medicare cost, lookback MAGI in tiers 2 and 1.
    config = make_simulation(start_year=2027, years_to_simulate=3, calculate_income_taxes=True, irmaa_enabled=True,
                             historical_magi=dict(two_years_prior=160_000, one_year_prior=120_000))
    husband = make_person(age=70, retire_age=65, pension=60_000, pension_age=65, medicare_annual_cost=2_400)
    return dict(husband_portfolio=make_portfolio(cash_post=100_000), wife_portfolio=make_portfolio(), husband=husband,
                wife=make_person(), expenses=DynamicExpenses(), sim_config=config)


def test_tax_report_rows_reconcile_to_core_and_2027_parameters(tmp_path, monkeypatch):
    core = run_pipeline(**make_case(), force_num_sims=1)["core"]
    report = TaxReportData(**build_tax_report_data_from_pipeline(**make_case()))
    assert report.report_metadata["IRMAA Reference Year"] == 2027
    assert report.irmaa_reference_rows == _build_irmaa_reference_rows()

    # Federal: (60,000 - 16,600 - 2,100 additional deduction at 71 or older) taxable = 1,280 + 28,500 * 12%. IRMAA:
    # 2028 uses 2026 MAGI 160,000 (tier 2), 2029 uses 2027 MAGI 120,000 (tier 1), 2030 uses the simulated 2028 MAGI
    # of 60,000 (no IRMAA).
    federal = 1_280 + 28_500 * 0.12
    irmaa_by_year = {2028: 2_989.20, 2029: 1_189.92, 2030: 0.0}
    tax_rows = {}
    for row in report.yearly_tax_rows:
        tax_rows[row["Year"]] = row
    irmaa_rows = {}
    for row in report.irmaa_yearly_rows:
        irmaa_rows[row["IRMAA Year"]] = row
    assert sorted(tax_rows) == sorted(irmaa_rows) == [2028, 2029, 2030]
    for index, year in enumerate((2028, 2029, 2030), start=1):
        assert core["year"][0, index] == year
        assert core["federal_ordinary_tax"][0, index] == pytest.approx(federal, rel=0, abs=1e-9)
        assert core["irmaa"][0, index] == pytest.approx(irmaa_by_year[year], rel=0, abs=1e-9)
        assert core["medicare_cost"][0, index] == pytest.approx(2_400.0, rel=0, abs=1e-9)
        assert tax_rows[year]["Federal Income Tax"] == pytest.approx(federal, rel=0, abs=1e-9)
        assert tax_rows[year]["Total Taxes"] == pytest.approx(core["taxes"][0, index], rel=0, abs=1e-9)
        assert tax_rows[year]["IRMAA"] == pytest.approx(irmaa_by_year[year], rel=0, abs=1e-9)
        assert tax_rows[year]["Medicare Cost"] == pytest.approx(2_400.0, rel=0, abs=1e-9)
        assert irmaa_rows[year]["Annual IRMAA"] == pytest.approx(irmaa_by_year[year], rel=0, abs=1e-9)
        assert irmaa_rows[year]["MAGI Year"] == year - 2
    assert irmaa_rows[2028]["IRMAA Tier"] == "Tier 2"
    assert irmaa_rows[2029]["IRMAA Tier"] == "Tier 1"
    assert (irmaa_rows[2028]["Lower Threshold"], irmaa_rows[2028]["Upper Threshold"]) == (141_000, 177_000)
    assert report.medicare_summary["Lifetime IRMAA"] == pytest.approx(2_989.20 + 1_189.92, rel=0, abs=1e-9)

    monkeypatch.setattr(tax_report, "get_report_output_folder", lambda: str(tmp_path))
    result = tax_report.generate_tax_report(report)
    assert result.success, result.errors
    html = (tmp_path / result.report_path).read_text(encoding="utf-8")
    assert "<h3>2027 IRMAA Threshold and Cost Reference</h3>" in html
    assert "These are the 2027 base MAGI ranges" in html
    assert "2026 IRMAA" not in html
    for tier, single_range, joint_range, annual in PUBLISHED_2027_REFERENCE:
        assert single_range in html and joint_range in html


# Only an available enabled lookback reports its tier range: 60,000 is below the published 112,000.
@pytest.mark.parametrize("irmaa_enabled,historical,expected_tiers,expected_basis,expected_upper", [
    (False, dict(two_years_prior=160_000, one_year_prior=120_000), ["Not Enabled"] * 3, [160_000, 120_000, 60_000],
     [None, None, None]),
    (False, dict(two_years_prior=None, one_year_prior=None), ["Not Enabled"] * 3, [None, None, 60_000], [None, None, None]),
    (True, dict(two_years_prior=None, one_year_prior=None), ["Unavailable", "Unavailable", "No IRMAA"], [None, None, 60_000],
     [None, None, 112_000]),
])
def test_disabled_irmaa_and_missing_lookback_magi_are_reported_distinctly(irmaa_enabled, historical, expected_tiers,
                                                                          expected_basis, expected_upper):
    """Disabled IRMAA is reported as Not Enabled whether or not historical MAGI exists; enabled IRMAA without
    historical MAGI is Unavailable until simulated MAGI from 2028 reaches the 2030 lookback. Neither charges IRMAA."""
    case = make_case()
    case["sim_config"].irmaa_enabled = irmaa_enabled
    case["sim_config"].historical_magi = historical
    report = TaxReportData(**build_tax_report_data_from_pipeline(**case))
    rows = report.irmaa_yearly_rows
    assert [row["IRMAA Year"] for row in rows] == [2028, 2029, 2030]
    assert [row["IRMAA Tier"] for row in rows] == expected_tiers
    assert [row["IRMAA MAGI Basis"] for row in rows] == expected_basis
    for row in rows:
        assert row["Medicare Active"] and row["Annual IRMAA"] == 0.0 and row["Lower Threshold"] is None
    assert [row["Upper Threshold"] for row in rows] == expected_upper
    assert report.irmaa_milestones["First Medicare Year"]["IRMAA Tier"] == expected_tiers[0]
    assert "Status" in report.irmaa_milestones["First IRMAA Year"]


def test_effective_federal_rate_and_gross_household_income_reach_html_and_csv(tmp_path, monkeypatch):
    # A 60,000 pension plus 10,000 a year withdrawn from a tax-deferred account: AGI is 70,000, but household income is only
    # the pension. Taxable 70,000 - 18,700 = 51,300; tax 1,280 + 38,500 * 12% = 5,900; rate 5,900 / 70,000 = 8.43%.
    config = make_simulation(start_year=2027, years_to_simulate=3, calculate_income_taxes=True, always_use_expense_mode=False,
                             retirement_withdraw_mode="Fixed Dollar Amount", retirement_withdraw_dollars=10_000.0)
    husband = make_person(age=70, retire_age=65, pension=60_000, pension_age=65)
    report = TaxReportData(**build_tax_report_data_from_pipeline(make_portfolio(cash_pre=500_000), make_portfolio(), husband,
                                                                 make_person(), DynamicExpenses(), config))
    monkeypatch.setattr(tax_report, "get_report_output_folder", lambda: str(tmp_path))
    result = tax_report.generate_tax_report(report)
    assert result.success, result.errors

    with open(next(tmp_path.glob("tax_year_by_year_*.csv")), newline="", encoding="utf-8") as f:
        records = list(csv.DictReader(f))
    assert [record["Year"] for record in records] == ["2028", "2029", "2030"]
    for record in records:
        assert float(record["Gross Household Income"]) == pytest.approx(60_000, rel=0, abs=1e-9)
        assert float(record["Federal AGI"]) == pytest.approx(70_000, rel=0, abs=1e-9)
        assert float(record["Traditional Withdrawals"]) == pytest.approx(10_000, rel=0, abs=1e-9)
        assert float(record["Federal Income Tax"]) == pytest.approx(5_900, rel=0, abs=1e-9)
        assert float(record["Effective Federal Income Tax Rate"]) == pytest.approx(5_900 / 70_000, rel=0, abs=1e-12)

    with open(next(tmp_path.glob("tax_lifetime_summary_*.csv")), newline="", encoding="utf-8") as f:
        lifetime = dict(row for row in csv.reader(f) if row)
    assert float(lifetime["Lifetime Gross Household Income"]) == pytest.approx(180_000, rel=0, abs=1e-9)
    assert float(lifetime["Lifetime Federal AGI"]) == pytest.approx(210_000, rel=0, abs=1e-9)
    assert float(lifetime["Lifetime Effective Federal Income Tax Rate"]) == pytest.approx(5_900 / 70_000, rel=0, abs=1e-12)

    html = (tmp_path / result.report_path).read_text(encoding="utf-8")
    for label, shown in (("Gross Household Income", "$180,000"), ("Federal AGI", "$210,000"),
                         ("Effective Federal Income Tax Rate", "8.43%"), ("Highest Federal Marginal Tax Rate", "12.00%")):
        assert f"<th>{label}</th><td>{shown}</td>" in html
    # Annual table cells in column order, from filing status to federal income tax.
    assert html.count("<td>Single</td><td>$60,000</td><td>$70,000</td><td>$70,000</td>") == 3
    assert "The lifetime effective federal income tax rate is 8.43%." in html


@pytest.mark.parametrize("expense_mode", [True, False])
@pytest.mark.parametrize("inflation_mode", ["nominal", "real"])
def test_tax_sources_add_up_to_federal_agi_and_annual_rows_to_lifetime_totals(expense_mode, inflation_mode):
    # Wages, pensions, Social Security, special income, conversions, investment income and both deaths in one household.
    case = make_execution_case(inflation_mode=inflation_mode, always_use_expense_mode=expense_mode, calculate_income_taxes=True)
    core = run_pipeline(**case, force_num_sims=1)["core"]
    report = build_tax_report_data_from_pipeline(**case)
    sources = dict(report["tax_source_summary"])
    agi = sources.pop("Federal AGI")
    assert agi > 0.0 and agi == pytest.approx(core["federal_agi"][0].sum(), rel=1e-12)
    for source in ("Taxable Wages", "Taxable Social Security", "Pensions", "Annuities", "Taxable Special Income",
                   "Roth Conversions", "Bond Interest", "Qualified Equity Distributions"):
        assert sources[source] > 0.0, source
    assert sum(sources.values()) == pytest.approx(agi, rel=0, abs=0.01)

    rows, lifetime = report["yearly_tax_rows"], report["lifetime_tax_summary"]
    federal = core["federal_ordinary_tax"][0] + core["federal_qualified_dividend_tax"][0]
    for index, row in enumerate(rows, start=1):
        assert row["Year"] == core["year"][0, index]
        assert row["Effective Federal Income Tax Rate"] == pytest.approx(federal[index] / core["federal_agi"][0, index], rel=1e-12)
    for column, total in (("Federal AGI", "Lifetime Federal AGI"), ("Federal Income Tax", "Lifetime Federal Income Tax"),
                          ("Gross Household Income", "Lifetime Gross Household Income"), ("Total Taxes", "Lifetime Total Tax")):
        assert np.sum([row[column] for row in rows]) == pytest.approx(lifetime[total], rel=1e-12), column


def test_rmd_emergency_and_hsa_withdrawals_add_up_to_federal_agi_without_double_counting():
    # Spending exhausts the tax-deferred account after its RMDs, then continues from the HSA. There is no other income.
    config = make_simulation(years_to_simulate=4, calculate_income_taxes=True, include_rmd=True)
    expenses = DynamicExpenses()
    expenses.add_expense(start_year=2027, cost=90_000)
    report = build_tax_report_data_from_pipeline(make_portfolio(cash_pre=300_000, hsa_cash=900_000), make_portfolio(),
                                                 make_person(age=75, retire_age=65), make_person(), expenses, config)
    sources = dict(report["tax_source_summary"])
    agi = sources.pop("Federal AGI")
    used = {name: amount for name, amount in sources.items() if amount != 0.0}
    assert set(used) == {"Taxable RMDs", "Other Tax-Deferred Withdrawals", "Taxable HSA Withdrawals"}
    # At 0% return the whole 300,000 account is distributed once, as RMDs or as other withdrawals.
    assert used["Taxable RMDs"] + used["Other Tax-Deferred Withdrawals"] == pytest.approx(300_000, rel=0, abs=1e-6)
    assert sum(used.values()) == pytest.approx(agi, rel=0, abs=1e-6)
    assert report["lifetime_tax_summary"]["Lifetime Gross Household Income"] == 0.0
