from __future__ import annotations

import csv
from pathlib import Path

import pytest

from src.warpsimlab.reports import year_by_year_report as mod
from src.warpsimlab.reports.report_data import YearByYearReportData


def make_report_data(**overrides):
    base = dict(
        report_options={
            "table_detail": "Compact",
            "insert_5_year_breaks": True,
            "generate_html": True,
            "generate_csv": True,
            "_years_simulated": 1,
        },
        report_metadata={
            "Generated Timestamp": "2026-01-01 12:00:00",
            "Projection Period": "2026-2031 (5 Years)",
            "Report Basis": "Raw Dollars",
            "Report ID": "test-report",
        },
        year_rows=[
            {
                "Year": 2026,
                "Age": 60,
                "Age 1": 60,
                "Age 2": 58,
                "Gross Wages": 1000.0,
                "Social Security": 0.0,
                "Pensions and Annuities": 0.0,
                "Required RMD": 0.0,
                "Cash from Portfolio": 0.0,
                "Gross Income": 1000.0,
                "Taxes": 100.0,
                "Household Expenses": 500.0,
                "Net Cash Flow": 400.0,
                "Funding Gap": 0.0,
                "Fund Expenses": 10.0,
                "Pre-Tax Assets": 60000.0,
                "Post-Tax Assets": 40000.0,
                "Roth Assets": 5000.0,
                "HSA Assets": 2000.0,
                "Real Estate": 0.0,
                "Total Portfolio": 107000.0,
                "Total Assets": 107000.0,
            },
            {
                "Year": 2027,
                "Age": 61,
                "Age 1": 61,
                "Age 2": 59,
                "Gross Wages": 1200.0,
                "Social Security": 0.0,
                "Pensions and Annuities": 0.0,
                "Required RMD": 0.0,
                "Cash from Portfolio": 100.0,
                "Gross Income": 1200.0,
                "Taxes": 120.0,
                "Household Expenses": 600.0,
                "Net Cash Flow": 480.0,
                "Funding Gap": 35.0,
                "Fund Expenses": 12.0,
                "Pre-Tax Assets": 61000.0,
                "Post-Tax Assets": 41000.0,
                "Roth Assets": 5200.0,
                "HSA Assets": 2100.0,
                "Real Estate": 0.0,
                "Total Portfolio": 109300.0,
                "Total Assets": 109300.0,
            },
        ],
        warnings=[],
    )
    base.update(overrides)
    return YearByYearReportData(**base)


def test_fmt_value_handles_none_bool_year_age_currency_and_strings():
    assert mod._fmt_value(None) == ""
    assert mod._fmt_value(True) == "Yes"
    assert mod._fmt_value(False) == "No"

    assert mod._fmt_value(2026.9, key="Year") == "2026"
    assert mod._fmt_value(60.8, key="Age") == "60"
    assert mod._fmt_value(61.2, key="Age 1") == "61"
    assert mod._fmt_value(59.9, key="Age 2") == "59"

    assert mod._fmt_value(1234) == "1,234"
    assert mod._fmt_value(1234.0) == "$1,234"
    assert mod._fmt_value(-1234.0) == "-$1,234"

    assert mod._fmt_value("<unsafe>") == "<unsafe>"


def test_selected_columns_uses_compact_columns_and_only_available_fields():
    report_data = make_report_data(
        report_options={
            "table_detail": "Compact",
        },
        year_rows=[
            {
                "Year": 2026,
                "Age": 60,
                "Gross Income": 1000.0,
                "Taxes": 100.0,
                "Unknown Extra": 999.0,
            }
        ],
    )

    columns = mod._selected_columns(report_data)

    assert columns == [
        "Year",
        "Age",
        "Gross Income",
        "Taxes",
    ]


def test_selected_columns_uses_detailed_columns_and_includes_roth_hsa():
    report_data = make_report_data(
        report_options={
            "table_detail": "Detailed",
        }
    )

    columns = mod._selected_columns(report_data)

    assert "Gross Wages" in columns
    assert "Roth Assets" in columns
    assert "HSA Assets" in columns
    assert "Total Assets" in columns


def test_calculate_summary_statistics_empty_rows_returns_empty_dict():
    report_data = make_report_data(year_rows=[])

    assert mod._calculate_summary_statistics(report_data) == {}


def test_calculate_summary_statistics_uses_totals_maximum_and_last_row():
    report_data = make_report_data()

    stats = mod._calculate_summary_statistics(report_data)

    assert stats["Years Simulated"] == 1
    assert stats["Total Gross Income"] == pytest.approx(2200.0)
    assert stats["Total Taxes Paid"] == pytest.approx(220.0)
    assert stats["Total Household Expenses"] == pytest.approx(1100.0)
    assert stats["Lifetime Funding Gap"] == pytest.approx(35.0)
    assert stats["Total Cash from Portfolio"] == pytest.approx(100.0)
    assert stats["Largest Annual Cash from Portfolio"] == pytest.approx(100.0)
    assert stats["Ending Portfolio"] == pytest.approx(109300.0)
    assert stats["Ending Total Assets"] == pytest.approx(109300.0)


def test_render_summary_statistics_returns_empty_without_rows():
    report_data = make_report_data(year_rows=[])

    assert mod._render_summary_statistics(report_data) == ""


def test_render_summary_statistics_contains_formatted_values():
    report_data = make_report_data()

    html = mod._render_summary_statistics(report_data)

    assert "Summary Statistics" in html
    assert "Years Simulated" in html
    assert "1" in html
    assert "Total Gross Income" in html
    assert "$2,200" in html
    assert "Ending Portfolio" in html
    assert "$109,300" in html


def test_render_year_table_escapes_headers_values_and_marks_negative_values():
    report_data = make_report_data(
        year_rows=[
            {
                "Year": 2026,
                "Age": 60,
                "Gross Income": "<bad>",
                "Taxes": -100.0,
                "Household Expenses": 500.0,
                "Cash from Portfolio": 0.0,
                "Net Cash Flow": -400.0,
                "Total Portfolio": 100000.0,
                "Total Assets": 100000.0,
            }
        ]
    )

    html = mod._render_year_table(report_data)

    assert "Year-by-Year Details" in html
    assert "&lt;bad&gt;" in html
    assert "-$100" in html
    assert "-$400" in html
    assert "class='negative'" in html


def test_render_year_table_inserts_five_year_break_when_enabled():
    rows = []
    for i in range(6):
        rows.append(
            {
                "Year": 2026 + i,
                "Gross Income": 100.0,
            }
        )

    report_data = make_report_data(
        report_options={
            "table_detail": "Compact",
            "insert_5_year_breaks": True,
        },
        year_rows=rows,
    )

    html = mod._render_year_table(report_data)

    assert "class='five-year-break'" in html


def test_render_year_table_omits_five_year_break_when_disabled():
    rows = []
    for i in range(6):
        rows.append(
            {
                "Year": 2026 + i,
                "Gross Income": 100.0,
            }
        )

    report_data = make_report_data(
        report_options={
            "table_detail": "Compact",
            "insert_5_year_breaks": False,
        },
        year_rows=rows,
    )

    html = mod._render_year_table(report_data)

    assert "class='five-year-break'" not in html


def test_render_warnings_returns_empty_without_warnings():
    report_data = make_report_data(warnings=[])

    assert mod._render_warnings(report_data) == ""


def test_render_warnings_escapes_warning_text():
    report_data = make_report_data(warnings=["<bad warning>"])

    html = mod._render_warnings(report_data)

    assert "Warnings" in html
    assert "&lt;bad warning&gt;" in html


def test_build_html_document_contains_header_sections_and_footer():
    report_data = make_report_data(
        report_metadata={
            "Generated Timestamp": "2026-01-01",
            "Projection Period": "2026-2031",
            "Report Basis": "Raw Dollars",
            "Report ID": "abc",
            "Report Title": "<Unsafe Title>",
        }
    )

    html = mod._build_html_document(report_data)

    assert "<title>&lt;Unsafe Title&gt;</title>" in html
    assert "Year-by-Year Details Report" in html
    assert "Summary Statistics" in html
    assert "Year-by-Year Details" in html
    assert "WARPSimLab" in html


def test_write_csv_writes_selected_columns_and_rows(tmp_path):
    report_data = make_report_data(
        report_options={
            "table_detail": "Compact",
        }
    )

    csv_path = mod._write_csv(
        report_data,
        output_folder=str(tmp_path),
        safe_report_id="abc",
    )

    assert Path(csv_path).name == "year_by_year_details_abc.csv"

    with open(csv_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    assert len(rows) == 2
    assert "Year" in rows[0]
    assert "Gross Income" in rows[0]
    assert "Gross Wages" not in rows[0]
    assert rows[0]["Year"] == "2026"
    assert rows[0]["Gross Income"] == "1000.0"


def test_write_html_writes_html_document(tmp_path):
    report_data = make_report_data()

    html_path = mod._write_html(
        report_data,
        output_folder=str(tmp_path),
        safe_report_id="abc",
    )

    text = Path(html_path).read_text(encoding="utf-8")

    assert Path(html_path).name == "year_by_year_details_abc.html"
    assert "Year-by-Year Details Report" in text
    assert "Summary Statistics" in text


def test_generate_year_by_year_report_returns_error_when_no_outputs_selected(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "_get_output_folder", lambda: str(tmp_path))

    report_data = make_report_data(
        report_options={
            "generate_html": False,
            "generate_csv": False,
        }
    )

    result = mod.generate_year_by_year_report(report_data)

    assert result.success is False
    assert result.output_folder == str(tmp_path)
    assert result.report_path is None
    assert result.errors == ["No Year-by-Year report output format was selected."]


def test_generate_year_by_year_report_writes_html_and_csv(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "_get_output_folder", lambda: str(tmp_path))
    monkeypatch.setattr(mod, "_safe_report_id", lambda report_id: "safe-id")

    report_data = make_report_data(
        report_options={
            "generate_html": True,
            "generate_csv": True,
            "_years_simulated": 1,
        },
        report_metadata={
            "Generated Timestamp": "2026-01-01",
            "Projection Period": "2026-2031",
            "Report Basis": "Raw Dollars",
            "Report ID": "unsafe/id",
        },
    )

    result = mod.generate_year_by_year_report(report_data)

    assert result.success is True
    assert result.errors == []
    assert result.output_folder == str(tmp_path)
    assert result.report_path == str(tmp_path / "year_by_year_details_safe-id.html")

    assert (tmp_path / "year_by_year_details_safe-id.html").exists()
    assert (tmp_path / "year_by_year_details_safe-id.csv").exists()


def test_generate_year_by_year_report_writes_csv_only_when_html_disabled(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "_get_output_folder", lambda: str(tmp_path))
    monkeypatch.setattr(mod, "_safe_report_id", lambda report_id: "safe-id")

    report_data = make_report_data(
        report_options={
            "generate_html": False,
            "generate_csv": True,
        }
    )

    result = mod.generate_year_by_year_report(report_data)

    assert result.success is True
    assert result.report_path == str(tmp_path / "year_by_year_details_safe-id.csv")

    assert not (tmp_path / "year_by_year_details_safe-id.html").exists()
    assert (tmp_path / "year_by_year_details_safe-id.csv").exists()


def test_generate_year_by_year_report_returns_error_when_write_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "_get_output_folder", lambda: str(tmp_path))
    monkeypatch.setattr(mod, "_safe_report_id", lambda report_id: "safe-id")

    def raise_on_write(*args, **kwargs):
        raise OSError("cannot write")

    monkeypatch.setattr(mod, "_write_html", raise_on_write)

    report_data = make_report_data(
        report_options={
            "generate_html": True,
            "generate_csv": True,
        }
    )

    result = mod.generate_year_by_year_report(report_data)

    assert result.success is False
    assert result.report_path is None
    assert result.output_folder == str(tmp_path)
    assert result.errors == ["cannot write"]


def _couple_year_rows():
    # Ages and life events differ by person so a reversed column is detected.
    rows = []
    for year, age_1, age_2, event, gross_income in ((2026, 66, 59, "", 1000.0), (2027, 67, 60, "Spouse's Death", 2000.0),
                                                    (2028, 68, 61, "Your Death", 3000.0), (2029, 69, 62, "Both Died", 4000.0)):
        rows.append({"Year": year, "Age 1": age_1, "Age 2": age_2, "Life Event": event, "Filing Status": "Single",
                     "Gross Income": gross_income, "Taxes": 10.0, "Household Expenses": 20.0,
                     "Cash from Portfolio": 0.0, "Net Cash Flow": 30.0, "Total Portfolio": 400.0, "Total Assets": 500.0})
    return rows


def _single_year_rows():
    return [{"Year": 2026, "Age": 66, "Life Event": "", "Gross Income": 1000.0, "Taxes": 10.0,
             "Household Expenses": 20.0, "Cash from Portfolio": 0.0, "Net Cash Flow": 30.0,
             "Total Portfolio": 400.0, "Total Assets": 500.0}]


@pytest.mark.parametrize("detail", ["Compact", "Detailed"])
def test_couple_year_table_labels_person_age_columns(detail):
    html = mod._render_year_table(make_report_data(report_options={"table_detail": detail}, year_rows=_couple_year_rows()))

    assert "<th>Your<br>Age</th>" in html
    assert "<th>Spouse's<br>Age</th>" in html
    assert html.index("Your<br>Age") < html.index("Spouse's<br>Age")
    assert "<td>66</td><td>59</td>" in html.replace("\n", "").replace(" ", "")
    assert "Age 1" not in html and "Age 2" not in html


def test_year_table_shows_life_events_for_each_person():
    html = mod._render_year_table(make_report_data(report_options={"table_detail": "Detailed"},
                                                   year_rows=_couple_year_rows()))

    assert "Spouse&#x27;s Death" in html
    assert "Your Death" in html
    assert "Both Died" in html
    assert "Husband" not in html and "Wife" not in html


def test_single_person_year_table_keeps_plain_age_heading():
    html = mod._render_year_table(make_report_data(report_options={"table_detail": "Detailed"},
                                                   year_rows=_single_year_rows()))

    assert "<th>Age</th>" in html
    assert "Your" not in html and "Spouse" not in html


@pytest.mark.parametrize("detail", ["Compact", "Detailed"])
def test_couple_csv_maps_age_headers_and_keeps_column_order_and_values(tmp_path, detail):
    report_data = make_report_data(report_options={"table_detail": detail}, year_rows=_couple_year_rows())
    internal_columns = mod._selected_columns(report_data)

    csv_path = mod._write_csv(report_data, output_folder=str(tmp_path), safe_report_id="couple")

    with open(csv_path, newline="", encoding="utf-8") as f:
        written = list(csv.reader(f))

    expected_header = []
    for column in internal_columns:
        expected_header.append(mod.CSV_HEADER_LABELS.get(column, column))
    assert written[0] == expected_header
    assert written[0][:3] == ["Year", "Your Age", "Spouse's Age"]
    for index, row in enumerate(report_data.year_rows):
        expected_values = []
        for column in internal_columns:
            expected_values.append(str(row[column]))
        assert written[index + 1] == expected_values
    assert "Age 1" in report_data.year_rows[0]


def test_couple_csv_life_events_round_trip_under_unchanged_life_event_column(tmp_path):
    report_data = make_report_data(report_options={"table_detail": "Detailed"}, year_rows=_couple_year_rows())

    csv_path = mod._write_csv(report_data, output_folder=str(tmp_path), safe_report_id="events")

    with open(csv_path, newline="", encoding="utf-8") as f:
        records = list(csv.DictReader(f))

    events = []
    for record in records:
        events.append((record["Year"], record["Your Age"], record["Spouse's Age"], record["Life Event"]))
    assert events == [("2026", "66", "59", ""), ("2027", "67", "60", "Spouse's Death"),
                      ("2028", "68", "61", "Your Death"), ("2029", "69", "62", "Both Died")]


def test_single_person_csv_header_is_unchanged(tmp_path):
    report_data = make_report_data(report_options={"table_detail": "Detailed"}, year_rows=_single_year_rows())

    csv_path = mod._write_csv(report_data, output_folder=str(tmp_path), safe_report_id="single")

    with open(csv_path, newline="", encoding="utf-8") as f:
        header = next(csv.reader(f))

    assert header == mod._selected_columns(report_data)
    assert header[:2] == ["Year", "Age"]
