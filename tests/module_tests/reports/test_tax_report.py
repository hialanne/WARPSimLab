from __future__ import annotations

import csv
from pathlib import Path

import pytest

from src.warpsimlab.reports import tax_report as mod
from src.warpsimlab.reports.report_data import TaxReportData


def make_report_data(**overrides):
    base = dict(
        report_options={
            "sections": {
                "include_roth_analysis": True,
                "include_hsa_analysis": True,
                "include_rmd_analysis": True,
            },
            "output": {
                "generate_html": True,
                "generate_csv": True,
            },
        },
        report_metadata={
            "Generated Timestamp": "2026-01-01 12:00:00",
            "Projection Period": "2026-2031 (5 Years)",
            "Report Basis": "Raw Dollars",
            "Report ID": "test-report",
            "IRMAA Reference Year": 2027,
        },
        tax_settings={
            "Calculate Income Taxes": True,
            "Calculate Payroll Taxes": True,
            "Calculate State Taxes": False,
            "Initial Tax Filing Status": "Married Filing Jointly",
            "State of Residence": "None",
        },
        lifetime_tax_summary={
            "Lifetime Total Tax": 10000.0,
            "Lifetime Federal Income Tax": 7000.0,
            "Lifetime State Income Tax": 1000.0,
            "Lifetime Payroll Tax": 2000.0,
            "Lifetime Effective Federal Income Tax Rate": 0.125,
            "Highest Federal Marginal Tax Rate": 0.24,
        },
        medicare_summary={
            "Lifetime Medicare Cost": 12000.0,
            "Lifetime IRMAA": 3000.0,
            "Lifetime Medicare and IRMAA Outlays": 15000.0,
        },
        tax_source_summary={
            "Wages": 50000.0,
            "Social Security": 10000.0,
            "RMD": 5000.0,
            "Withdrawals": 3000.0,
            "Qualified Dividends": 1000.0,
        },
        roth_summary={
            "Starting Roth Assets": 5000.0,
            "Ending Roth Assets": 6000.0,
            "Total Roth Withdrawals": 1000.0,
        },
        hsa_summary={
            "Starting HSA Assets": 2000.0,
            "Ending HSA Assets": 2500.0,
            "Total HSA Withdrawals": 500.0,
            "Qualified HSA Withdrawals": 500.0,
            "Taxable HSA Withdrawals": 0.0,
        },
        rmd_summary={
            "First RMD Year": 2035,
            "Total RMDs": 5000.0,
        },
        yearly_tax_rows=[
            {
                "Year": 2026,
                "Age": 60,
                "Gross Household Income": 1000.0,
                "Federal Income Tax": 70.0,
                "State Income Tax": 10.0,
                "Payroll Tax": 20.0,
                "Total Taxes": 100.0,
                "Effective Federal Income Tax Rate": 0.10,
                "Federal Marginal Tax Rate": 0.12,
                "RMD": 0.0,
                "Roth Withdrawals": 0.0,
                "HSA Withdrawals": 0.0,
            },
            {
                "Year": 2027,
                "Age": 61,
                "Gross Household Income": 2000.0,
                "Federal Income Tax": 140.0,
                "State Income Tax": 20.0,
                "Payroll Tax": 40.0,
                "Total Taxes": 200.0,
                "Effective Federal Income Tax Rate": 0.10,
                "Federal Marginal Tax Rate": 0.12,
                "RMD": 100.0,
                "Roth Withdrawals": 1000.0,
                "HSA Withdrawals": 500.0,
            },
        ],
        warnings=[],
    )

    base.update(overrides)
    return TaxReportData(**base)


def test_is_percent_key_detects_rate_percent_and_bracket():
    assert mod._is_percent_key("Average Effective Tax Rate") is True
    assert mod._is_percent_key("Percent of Income") is True
    assert mod._is_percent_key("Highest Marginal Tax Bracket") is True
    assert mod._is_percent_key("Lifetime Total Tax") is False


def test_fmt_value_handles_none_bool_string_percent_currency_and_int():
    assert mod._fmt_value(None) == "N/A"
    assert mod._fmt_value(True) == "Yes"
    assert mod._fmt_value(False) == "No"
    assert mod._fmt_value("Raw Dollars") == "Raw Dollars"

    assert mod._fmt_value(0.125, key="Average Effective Tax Rate") == "12.50%"
    assert mod._fmt_value(12.5, key="Average Effective Tax Rate") == "12.50%"
    assert mod._fmt_value(0.24, key="Highest Marginal Tax Bracket") == "24.00%"

    assert mod._fmt_value(1234.0) == "$1,234"
    assert mod._fmt_value(-1234.0) == "-$1,234"
    assert mod._fmt_value(1234) == "1,234"


def test_render_kv_table_escapes_text_marks_negative_and_emphasizes():
    html = mod._render_kv_table(
        {
            "Unsafe": "<bad>",
            "Lifetime Total Tax": 10000.0,
            "Adjustment": -50.0,
        },
        emphasize_keys={"Lifetime Total Tax"},
    )

    assert "&lt;bad&gt;" in html
    assert "class='emphasis-row'" in html
    assert "class='negative'" in html
    assert "-$50" in html


def test_render_highlights_contains_core_tax_cards():
    report_data = make_report_data()

    html = mod._render_highlights(report_data)

    assert "Tax Highlights" in html
    assert "Lifetime Total Tax" in html
    assert "$10,000" in html
    assert "Lifetime Effective Federal Income Tax Rate" in html
    assert "12.50%" in html
    assert "Highest Federal Marginal Tax Rate" in html
    assert "24.00%" in html


def test_render_tax_overview_contains_tax_advice_warning():
    html = mod._render_tax_overview(make_report_data())

    assert "Tax Overview" in html
    assert "not a tax return" in html
    assert "professional tax advice" in html


def test_render_tax_model_limitations_mentions_roth_hsa_and_state_taxes():
    html = mod._render_tax_model_limitations(make_report_data())

    assert "Tax Model Limitations" in html
    assert "Roth accounts" in html
    assert "HSA accounts" in html
    assert "State income taxes" in html


def test_render_medicare_summary_contains_outlays():
    report_data = make_report_data()

    html = mod._render_medicare_summary(report_data)

    assert "Medicare and IRMAA" in html
    assert "Lifetime Medicare Cost" in html
    assert "$12,000" in html
    assert "Lifetime IRMAA" in html
    assert "$3,000" in html
    assert "Lifetime Medicare and IRMAA Outlays" in html
    assert "$15,000" in html


@pytest.mark.parametrize("reference_year", [2027, 2031])
def test_irmaa_reference_heading_uses_report_metadata_year(reference_year):
    # 2031 is not a dataset year, so only a heading that reads the metadata can produce it.
    metadata = dict(make_report_data().report_metadata)
    metadata["IRMAA Reference Year"] = reference_year
    html = mod._render_irmaa_analysis(make_report_data(report_metadata=metadata))

    assert f"<h3>{reference_year} IRMAA Threshold and Cost Reference</h3>" in html
    assert f"These are the {reference_year} base MAGI ranges" in html
    for stale_year in (2026, 2027, 2031):
        if stale_year != reference_year:
            assert f"{stale_year} IRMAA" not in html
            assert f"These are the {stale_year} base" not in html


def test_render_tax_settings_escapes_values():
    report_data = make_report_data(
        tax_settings={
            "Initial Tax Filing Status": "<bad>",
            "Calculate Income Taxes": True,
        }
    )

    html = mod._render_tax_settings(report_data)

    assert "Tax Settings Used" in html
    assert "&lt;bad&gt;" in html
    assert "Yes" in html


def test_render_lifetime_tax_summary_emphasizes_key_rows():
    report_data = make_report_data()

    html = mod._render_lifetime_tax_summary(report_data)

    assert "Lifetime Tax Summary" in html
    # The section heading says lifetime, so the row labels do not repeat it.
    assert "<tr class='emphasis-row'><th>Total Tax</th><td>$10,000</td></tr>" in html
    assert "<tr class='emphasis-row'><th>Effective Federal Income Tax Rate</th><td>12.50%</td></tr>" in html
    assert "<tr class='emphasis-row'><th>Highest Federal Marginal Tax Rate</th><td>24.00%</td></tr>" in html
    assert "<tr class='tax-subtotal'><th>Federal Income Tax</th><td>$7,000</td></tr>" in html
    assert "<tr class='tax-subtotal'><th>State Income Tax</th><td>$1,000</td></tr>" in html
    assert "<tr class='tax-subtotal'><th>Payroll Tax</th><td>$2,000</td></tr>" in html


def test_render_tax_source_summary_contains_sources():
    report_data = make_report_data()

    html = mod._render_tax_source_summary(report_data)

    assert "Tax Source Breakdown" in html
    assert "Wages" in html
    assert "Social Security" in html
    assert "Qualified Dividends" in html


def test_render_roth_hsa_and_rmd_sections():
    report_data = make_report_data()

    roth_html = mod._render_roth_analysis(report_data)
    hsa_html = mod._render_hsa_analysis(report_data)
    rmd_html = mod._render_rmd_analysis(report_data)

    assert "Roth Analysis" in roth_html
    assert "Total Roth Withdrawals" in roth_html

    assert "HSA Analysis" in hsa_html
    assert "Total HSA Withdrawals" in hsa_html

    assert "Required Minimum Distribution Analysis" in rmd_html
    assert "First RMD Year" in rmd_html


def test_render_yearly_tax_table_returns_empty_without_rows():
    report_data = make_report_data(yearly_tax_rows=[])

    assert mod._render_yearly_tax_table(report_data) == ""


def test_render_yearly_tax_table_contains_columns_and_formats_percentages():
    report_data = make_report_data()

    html = mod._render_yearly_tax_table(report_data)

    assert "Year-by-Year Tax Details" in html
    assert "Federal Income Tax" in html
    assert "State Income Tax" in html
    assert "Payroll Tax" in html
    assert "<th>Gross Household Income</th>" in html
    assert "<th>Effective Federal Income Tax Rate</th>" in html
    assert "<th>Federal Marginal Tax Rate</th>" in html
    assert "Roth Withdrawals" in html
    assert "HSA Withdrawals" in html
    assert "10.00%" in html
    assert "12.00%" in html


def test_render_yearly_tax_table_escapes_text_and_marks_negative_values():
    report_data = make_report_data(
        yearly_tax_rows=[
            {
                "Year": 2026,
                "Age": 60,
                "Gross Household Income": "<bad>",
                "Federal Income Tax": -70.0,
                "State Income Tax": 0.0,
                "Payroll Tax": 0.0,
                "Total Taxes": -70.0,
                "Effective Federal Income Tax Rate": 0.0,
                "Federal Marginal Tax Rate": 0.0,
                "RMD": 0.0,
                "Roth Withdrawals": 0.0,
                "HSA Withdrawals": 0.0,
            }
        ]
    )

    html = mod._render_yearly_tax_table(report_data)

    assert "&lt;bad&gt;" in html
    assert "-$70" in html
    assert "class='negative'" in html


def test_render_tax_insights_generates_expected_observations():
    report_data = make_report_data()

    html = mod._render_tax_insights(report_data)

    assert "Tax Insights" in html
    assert "Federal income taxes account for 70.0% of lifetime taxes." in html
    assert "State income taxes account for 10.0% of lifetime taxes." in html
    assert "Payroll taxes account for 20.0% of lifetime taxes." in html
    assert "The lifetime effective federal income tax rate is 12.50%." in html
    assert "Required Minimum Distributions begin in 2035." in html
    assert "The largest annual tax bill occurs in 2027" in html
    assert "Roth withdrawals provide tax-free retirement income" in html
    assert "Qualified HSA withdrawals fund modeled HSA-eligible medical expenses without increasing ordinary taxable income." in html


def test_render_tax_insights_handles_zero_tax_and_empty_rows():
    report_data = make_report_data(
        lifetime_tax_summary={
            "Lifetime Total Tax": 0.0,
            "Lifetime Federal Income Tax": 0.0,
            "Lifetime State Income Tax": 0.0,
            "Lifetime Payroll Tax": 0.0,
            "Lifetime Effective Federal Income Tax Rate": None,
            "Highest Federal Marginal Tax Rate": None,
        },
        rmd_summary={},
        roth_summary={"Total Roth Withdrawals": 0.0},
        hsa_summary={"Total HSA Withdrawals": 0.0},
        yearly_tax_rows=[],
    )

    html = mod._render_tax_insights(report_data)

    assert "Tax Insights" in html
    assert "Federal income taxes account" not in html
    assert "effective federal income tax rate" not in html
    assert "The largest annual tax bill" not in html


def test_render_warnings_returns_empty_without_warnings():
    report_data = make_report_data(warnings=[])

    assert mod._render_warnings(report_data) == ""


def test_render_warnings_escapes_warning_text():
    report_data = make_report_data(warnings=["<bad warning>"])

    html = mod._render_warnings(report_data)

    assert "Warnings" in html
    assert "&lt;bad warning&gt;" in html


def test_build_tax_plot_assets_returns_empty_without_rows(tmp_path):
    report_data = make_report_data(yearly_tax_rows=[])

    assert mod._build_tax_plot_assets(report_data, str(tmp_path), "abc") == {}


def test_build_tax_plot_assets_calls_plot_helpers(tmp_path, monkeypatch):
    report_data = make_report_data()

    calls = []

    def fake_plot(output_folder, filename, rows, *, root=None):
        calls.append((output_folder, filename, rows))
        return str(tmp_path / filename)

    monkeypatch.setattr(mod, "save_tax_by_year_report_plot", fake_plot)
    monkeypatch.setattr(mod, "save_effective_tax_rate_report_plot", fake_plot)
    monkeypatch.setattr(mod, "save_taxable_income_source_report_plot", fake_plot)

    assets = mod._build_tax_plot_assets(report_data, str(tmp_path), "abc")

    assert set(assets.keys()) == {
        "tax_by_year",
        "effective_tax_rate",
        "taxable_retirement_income_sources",
    }

    assert len(calls) == 3
    assert calls[0][1] == "tax_by_year.png"
    assert calls[1][1] == "effective_tax_rate.png"
    assert calls[2][1] == "taxable_retirement_income_sources.png"


def test_render_tax_plots_returns_empty_without_assets(tmp_path):
    assert mod._render_tax_plots({}, str(tmp_path)) == ""


def test_render_tax_plots_uses_relative_asset_paths(tmp_path):
    asset_folder = tmp_path / "assets"
    asset_folder.mkdir()
    image = asset_folder / "tax_by_year.png"
    image.write_text("fake", encoding="utf-8")

    html = mod._render_tax_plots(
        {
            "tax_by_year": {
                "path": str(image),
                "title": "Taxes by Year",
                "alt": "Taxes by year alt",
            }
        },
        output_folder=str(tmp_path),
    )

    assert "Tax Visuals" in html
    assert "Taxes by Year" in html
    assert 'src="assets' in html
    assert 'alt="Taxes by year alt"' in html


def test_write_yearly_tax_csv_returns_none_without_rows(tmp_path):
    report_data = make_report_data(yearly_tax_rows=[])

    result = mod._write_yearly_tax_csv(report_data, str(tmp_path), "abc")

    assert result is None
    assert not (tmp_path / "tax_year_by_year_abc.csv").exists()


def test_write_yearly_tax_csv_writes_rows(tmp_path):
    report_data = make_report_data()

    mod._write_yearly_tax_csv(report_data, str(tmp_path), "abc")

    csv_path = tmp_path / "tax_year_by_year_abc.csv"
    assert csv_path.exists()

    with open(csv_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    assert len(rows) == 2
    assert rows[0]["Year"] == "2026"
    assert rows[0]["Total Taxes"] == "100.0"


def test_write_summary_csv_writes_lifetime_summary(tmp_path):
    report_data = make_report_data()

    mod._write_summary_csv(report_data, str(tmp_path), "abc")

    csv_path = tmp_path / "tax_lifetime_summary_abc.csv"
    assert csv_path.exists()

    with open(csv_path, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))

    assert rows[0] == ["Statistic", "Value"]
    assert ["Lifetime Total Tax", "10000.0"] in rows


def test_write_tax_source_csv_writes_source_summary(tmp_path):
    report_data = make_report_data()

    mod._write_tax_source_csv(report_data, str(tmp_path), "abc")

    csv_path = tmp_path / "tax_source_breakdown_abc.csv"
    assert csv_path.exists()

    with open(csv_path, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))

    assert rows[0] == ["Income Source", "Amount"]
    assert ["Wages", "50000.0"] in rows


def test_generate_tax_report_returns_success_without_html_when_html_disabled(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "get_report_output_folder", lambda: str(tmp_path))
    monkeypatch.setattr(mod, "safe_report_id", lambda report_id: "safe-id")

    report_data = make_report_data(
        report_options={
            "output": {
                "generate_html": False,
                "generate_csv": True,
            },
            "sections": {},
        },
        yearly_tax_rows=[],
    )

    result = mod.generate_tax_report(report_data)

    assert result.success is True
    assert result.report_path is None
    assert result.output_folder == str(tmp_path)
    assert result.errors == []


def test_generate_tax_report_writes_html_and_csvs(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "get_report_output_folder", lambda: str(tmp_path))
    monkeypatch.setattr(mod, "safe_report_id", lambda report_id: "safe-id")
    monkeypatch.setattr(mod, "_build_tax_plot_assets", lambda report_data, output_folder, safe_id: {})

    report_data = make_report_data(
        report_options={
            "output": {
                "generate_html": True,
                "generate_csv": True,
            },
            "sections": {
                "include_roth_analysis": True,
                "include_hsa_analysis": True,
                "include_rmd_analysis": True,
            },
        }
    )

    result = mod.generate_tax_report(report_data)

    assert result.success is True
    assert result.errors == []
    assert result.report_path == str(tmp_path / "tax_report_safe-id.html")
    assert result.output_folder == str(tmp_path)

    assert (tmp_path / "tax_report_safe-id.html").exists()
    assert (tmp_path / "tax_year_by_year_safe-id.csv").exists()
    assert (tmp_path / "tax_lifetime_summary_safe-id.csv").exists()
    assert (tmp_path / "tax_source_breakdown_safe-id.csv").exists()

    html = (tmp_path / "tax_report_safe-id.html").read_text(encoding="utf-8")
    assert "WARPSimLab Tax and Medicare Report" in html
    assert "Tax Highlights" in html
    assert "Tax Overview" in html
    assert "Tax Model Limitations" in html
    assert "Roth Analysis" in html
    assert "HSA Analysis" in html
    assert "Required Minimum Distribution Analysis" in html
    assert "Year-by-Year Tax Details" in html


def test_generate_tax_report_can_disable_optional_analysis_sections(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "get_report_output_folder", lambda: str(tmp_path))
    monkeypatch.setattr(mod, "safe_report_id", lambda report_id: "safe-id")
    monkeypatch.setattr(mod, "_build_tax_plot_assets", lambda report_data, output_folder, safe_id: {})

    report_data = make_report_data(
        report_options={
            "output": {
                "generate_html": True,
                "generate_csv": False,
            },
            "sections": {
                "include_roth_analysis": False,
                "include_hsa_analysis": False,
                "include_rmd_analysis": False,
            },
        }
    )

    result = mod.generate_tax_report(report_data)

    assert result.success is True

    html = (tmp_path / "tax_report_safe-id.html").read_text(encoding="utf-8")

    assert "Roth Analysis" not in html
    assert "HSA Analysis" not in html
    assert "Required Minimum Distribution Analysis" not in html

    assert not (tmp_path / "tax_year_by_year_safe-id.csv").exists()
    assert not (tmp_path / "tax_lifetime_summary_safe-id.csv").exists()
    assert not (tmp_path / "tax_source_breakdown_safe-id.csv").exists()


def test_generate_tax_report_accepts_dict_input(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "get_report_output_folder", lambda: str(tmp_path))
    monkeypatch.setattr(mod, "safe_report_id", lambda report_id: "safe-id")
    monkeypatch.setattr(mod, "_build_tax_plot_assets", lambda report_data, output_folder, safe_id: {})

    report_data = make_report_data(
        report_options={
            "output": {
                "generate_html": True,
                "generate_csv": False,
            },
            "sections": {},
        }
    )

    result = mod.generate_tax_report(report_data.__dict__)

    assert result.success is True
    assert result.report_path == str(tmp_path / "tax_report_safe-id.html")
    assert (tmp_path / "tax_report_safe-id.html").exists()


def test_generate_tax_report_returns_error_when_write_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "get_report_output_folder", lambda: str(tmp_path))
    monkeypatch.setattr(mod, "safe_report_id", lambda report_id: "safe-id")
    monkeypatch.setattr(mod, "_build_tax_plot_assets", lambda report_data, output_folder, safe_id: {})

    def raise_on_open(*args, **kwargs):
        raise OSError("cannot write")

    monkeypatch.setattr("builtins.open", raise_on_open)

    report_data = make_report_data(
        report_options={
            "output": {
                "generate_html": True,
                "generate_csv": True,
            },
            "sections": {},
        }
    )

    result = mod.generate_tax_report(report_data)

    assert result.success is False
    assert result.report_path is None
    assert result.output_folder == str(tmp_path)
    assert result.errors == ["cannot write"]


def _couple_tax_rows():
    # Deliberately different values for the two people, so a reversed column is detected.
    rows = []
    for year, husband_age, wife_age, husband_rmd, wife_rmd, husband_qcd, wife_qcd in (
            (2031, 72, 68, 11000.0, 0.0, 2000.0, 500.0), (2032, 73, 69, 11500.0, 250.0, 2100.0, 600.0)):
        rows.append({
            "Year": year, "Husband Age": husband_age, "Wife Age": wife_age, "Filing Status": "Married Filing Jointly",
            "Gross Household Income": 90000.0 + year, "MAGI": 80000.0, "IRMAA Lookback MAGI": 75000.0,
            "Federal Income Tax": 7000.0, "State Income Tax": 1000.0, "Payroll Tax": 0.0, "Total Taxes": 8000.0,
            "Effective Federal Income Tax Rate": 0.08, "Federal Marginal Tax Rate": 0.12, "Medicare Cost": 5000.0, "IRMAA": 0.0,
            "Qualified Equity Distributions": 300.0, "Husband Required RMD": husband_rmd, "Wife Required RMD": wife_rmd,
            "Husband QCD": husband_qcd, "Wife QCD": wife_qcd, "Required RMD": husband_rmd + wife_rmd,
            "QCD": husband_qcd + wife_qcd, "Taxable RMD": husband_rmd + wife_rmd - husband_qcd - wife_qcd,
        })
    return rows


def _html_tables(html):
    import re
    tables = []
    for table in re.findall(r"<table class=\"wide-table\">(.*?)</table>", html, re.S):
        headers = re.findall(r"<th>(.*?)</th>", table, re.S)
        body_rows = []
        for body_row in re.findall(r"<tr>(.*?)</tr>", table.split("<tbody>")[1], re.S):
            body_rows.append(re.findall(r"<td[^>]*>(.*?)</td>", body_row, re.S))
        tables.append((headers, body_rows))
    return tables


def _cell(table, header, row_index):
    headers, body_rows = table
    return body_rows[row_index][headers.index(header)]


def test_yearly_tax_tables_label_person_columns_and_keep_their_values():
    html = mod._render_yearly_tax_table(make_report_data(yearly_tax_rows=_couple_tax_rows()))
    summary_table, bracket_table, distribution_table, account_table = _html_tables(html)

    assert summary_table[0][:4] == ["Year", "Your Age", "Spouse&#x27;s Age", "Filing Status"]
    assert _cell(summary_table, "Your Age", 0) == "72"
    assert _cell(summary_table, "Spouse&#x27;s Age", 0) == "68"
    assert _cell(summary_table, "Spouse&#x27;s Age", 1) == "69"
    assert "2-Year Lookback MAGI" in summary_table[0]

    expected_distribution_headers = ["Year", "Medicare Cost", "IRMAA", "Qualified Equity Distributions",
                                     "Your Required RMD", "Spouse&#x27;s Required RMD", "Your QCD", "Spouse&#x27;s QCD",
                                     "Required RMD", "QCD", "Taxable RMD"]
    assert distribution_table[0] == expected_distribution_headers
    assert distribution_table[1][1][4:8] == ["$11,500", "$250", "$2,100", "$600"]
    assert distribution_table[1][0][4:8] == ["$11,000", "$0", "$2,000", "$500"]
    assert "Husband" not in html and "Wife" not in html


def test_single_person_yearly_tax_table_keeps_plain_age_column():
    html = mod._render_yearly_tax_table(make_report_data())
    summary_table = _html_tables(html)[0]

    assert summary_table[0][:2] == ["Year", "Age"]
    assert _cell(summary_table, "Age", 1) == "61"
    assert "Your" not in html and "Spouse" not in html


def test_rmd_summary_card_labels_people_and_formats_by_internal_key():
    rmd_summary = {"Husband First RMD Year": 2031, "Wife First RMD Year": None, "Largest Total Required RMD": 11750.0,
                   "Husband Lifetime Required RMD": 22500.0, "Wife Lifetime Required RMD": 250.0,
                   "Husband Lifetime QCD": 4100.0, "Wife Lifetime QCD": 1100.0, "Lifetime Required RMD": 22750.0}
    html = mod._render_rmd_analysis(make_report_data(rmd_summary=rmd_summary))

    assert "<tr><th>Your First RMD Year</th><td>2031</td></tr>" in html
    assert "<tr><th>Spouse&#x27;s First RMD Year</th><td>No RMD</td></tr>" in html
    assert "<tr><th>Your Lifetime Required RMD</th><td>$22,500</td></tr>" in html
    assert "<tr><th>Spouse&#x27;s Lifetime Required RMD</th><td>$250</td></tr>" in html
    assert "<tr><th>Your Lifetime QCD</th><td>$4,100</td></tr>" in html
    assert "<tr><th>Spouse&#x27;s Lifetime QCD</th><td>$1,100</td></tr>" in html
    assert "Husband" not in html and "Wife" not in html
    # The report data keeps its internal keys.
    assert list(rmd_summary)[:2] == ["Husband First RMD Year", "Wife First RMD Year"]


def test_rmd_summary_card_formats_spouse_year_and_missing_primary_year():
    rmd_summary = {"Husband First RMD Year": None, "Wife First RMD Year": 2033}
    html = mod._render_rmd_analysis(make_report_data(rmd_summary=rmd_summary))

    assert "<tr><th>Your First RMD Year</th><td>No RMD</td></tr>" in html
    assert "<tr><th>Spouse&#x27;s First RMD Year</th><td>2033</td></tr>" in html


RMD_SENTENCES = (
    "Required Minimum Distributions begin for both you and your spouse in 2031.",
    "Required Minimum Distributions begin for you in 2031 and for your spouse in 2034.",
    "Required Minimum Distributions begin for you in 2031.",
    "Required Minimum Distributions begin for your spouse in 2034.",
    "Required Minimum Distributions begin in 2035.",
)


@pytest.mark.parametrize("rmd_summary,expected", [
    ({"Husband First RMD Year": 2031, "Wife First RMD Year": 2031}, RMD_SENTENCES[0]),
    ({"Husband First RMD Year": 2031, "Wife First RMD Year": 2034}, RMD_SENTENCES[1]),
    ({"Husband First RMD Year": 2031, "Wife First RMD Year": None}, RMD_SENTENCES[2]),
    ({"Husband First RMD Year": None, "Wife First RMD Year": 2034}, RMD_SENTENCES[3]),
    ({"First RMD Year": 2035}, RMD_SENTENCES[4]),
])
def test_rmd_insight_sentence_names_the_correct_person(rmd_summary, expected):
    html = mod._render_tax_insights(make_report_data(rmd_summary=rmd_summary))

    assert expected in html
    for sentence in RMD_SENTENCES:
        if sentence != expected:
            assert sentence not in html
    assert "husband" not in html.lower() and "wife" not in html.lower()


def test_rmd_insight_sentence_omitted_without_rmds():
    html = mod._render_tax_insights(make_report_data(rmd_summary={"Husband First RMD Year": None,
                                                                  "Wife First RMD Year": None}))

    assert "Required Minimum Distributions begin" not in html


def test_yearly_tax_csv_maps_person_headers_and_preserves_columns_and_values(tmp_path):
    rows = _couple_tax_rows()
    report_data = make_report_data(yearly_tax_rows=rows)

    mod._write_yearly_tax_csv(report_data, str(tmp_path), "couple")

    with open(tmp_path / "tax_year_by_year_couple.csv", newline="", encoding="utf-8") as f:
        written = list(csv.reader(f))

    internal_columns = list(rows[0].keys())
    expected_header = []
    for column in internal_columns:
        expected_header.append(mod.PERSON_LABELS.get(column, column))
    assert written[0] == expected_header
    assert written[0][1:3] == ["Your Age", "Spouse's Age"]
    assert written[0][16:20] == ["Your Required RMD", "Spouse's Required RMD", "Your QCD", "Spouse's QCD"]
    # D8: only person labels are mapped in CSV.
    assert "IRMAA Lookback MAGI" in written[0]
    assert len(written) == 3
    for index, row in enumerate(rows):
        expected_values = []
        for column in internal_columns:
            expected_values.append(str(row[column]))
        assert written[index + 1] == expected_values
    assert "Husband Age" in report_data.yearly_tax_rows[0]
    assert "Your Age" not in report_data.yearly_tax_rows[0]


def test_yearly_tax_csv_consumers_see_display_column_names_with_matching_values(tmp_path):
    mod._write_yearly_tax_csv(make_report_data(yearly_tax_rows=_couple_tax_rows()), str(tmp_path), "couple")

    with open(tmp_path / "tax_year_by_year_couple.csv", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        records = list(reader)

    assert "Husband Age" not in reader.fieldnames
    assert records[1]["Your Age"] == "73"
    assert records[1]["Spouse's Age"] == "69"
    assert records[1]["Your Required RMD"] == "11500.0"
    assert records[1]["Spouse's Required RMD"] == "250.0"
    assert records[1]["Your QCD"] == "2100.0"
    assert records[1]["Spouse's QCD"] == "600.0"


def test_single_person_yearly_tax_csv_header_is_unchanged(tmp_path):
    report_data = make_report_data()

    mod._write_yearly_tax_csv(report_data, str(tmp_path), "single")

    with open(tmp_path / "tax_year_by_year_single.csv", newline="", encoding="utf-8") as f:
        header = next(csv.reader(f))

    assert header == list(report_data.yearly_tax_rows[0].keys())
