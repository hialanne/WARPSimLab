"""Estate Report HTML: currency formatting, composition chart guards, end-condition wording and file output."""

import copy
import re

import pytest

from src.warpsimlab.reports import estate_report as mod
from src.warpsimlab.reports.report_data import EstateReportData


def make_report_data(**overrides):
    base = dict(
        report_options={"output": {"generate_html": True, "open_report_in_browser": False}},
        report_metadata={"Report Title": "WARPSimLab Estate Report", "Generated Timestamp": "2026-01-01 12:00:00",
                         "Report ID": "2026-01-01 12:00:00", "Report Type": "estate_report", "Projection Start Year": 2026,
                         "Projection End Year": 2040, "End Condition": "Final modeled death",
                         "Report Basis": "Raw Dollars (Future Nominal Values)", "Projection Period": "2026 - 2040"},
        estate_summary={"Pre-Tax Assets": 400_000.0, "Post-Tax Assets": 250_000.0, "Roth Assets": 100_000.0,
                        "HSA Assets": 50_000.0, "Portfolio Value": 800_000.0, "Real Estate Included": True,
                        "Real Estate": 200_000.0, "Total Assets": 1_000_000.0},
        lifetime_financial_summary={
            "Portfolio and Spending": {"Initial Portfolio Value": 600_000.0, "Modeled Household Expenses": 900_000.0,
                                       "Ending Portfolio Value": 800_000.0, "Ending Real Estate": 200_000.0},
            "Lifetime Taxes": {"Federal Income Tax": 120_000.0, "State Income Tax": 30_000.0, "Payroll Tax": 10_000.0,
                               "Total Taxes": 160_000.0},
            "Retirement Account Activity": {"Required Minimum Distributions": 90_000.0, "Taxable RMDs": 80_000.0,
                                            "Roth Conversions": 40_000.0, "Roth Withdrawals": 0.0,
                                            "Qualified Charitable Distributions": 10_000.0},
            "Medicare Costs": {"Medicare Costs excluding IRMAA": 70_000.0, "IRMAA Surcharges": 5_000.0,
                               "Total Medicare Costs": 75_000.0},
        },
    )
    base.update(overrides)
    return copy.deepcopy(base)


@pytest.fixture
def report_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "get_report_output_folder", lambda: str(tmp_path))
    monkeypatch.setattr(mod, "open_html_report_in_browser", lambda path: pytest.fail("browser opened unexpectedly"))
    return tmp_path


def _entries(**values):
    colors = dict(pre="#1", post="#2", roth="#3", hsa="#4", re="#5")
    return [(name, values.get(name), color) for name, color in colors.items()]


@pytest.mark.parametrize("value, text", [(None, "Not included"), (0.0, "$0"), (1234.5, "$1,234"), (1235.5, "$1,236"),
                                         (-2500.0, "-$2,500")])
def test_currency_formatting(value, text):
    assert mod._fmt_currency(value) == text


def test_composition_chart_draws_one_segment_per_positive_category_covering_the_whole_estate():
    chart = mod._render_estate_composition_chart(_entries(pre=600.0, post=300.0, roth=0.0, hsa=None, re=100.0), 1000.0)
    dashes = [float(value) for value in re.findall(r'stroke-dasharray="([0-9.]+) ', chart)]

    # Zero and excluded categories draw nothing; the drawn segments exactly cover the circle.
    assert dashes == pytest.approx([60.0, 30.0, 10.0])
    assert sum(dashes) == pytest.approx(100.0)
    assert re.findall(r'stroke-dashoffset="(-?[0-9.]+)"', chart) == ["-0.00000000", "-60.00000000", "-90.00000000"]


@pytest.mark.parametrize("values, total, message", [
    (dict(pre=0.0), 0.0, "No positive estate balance to display."),
    (dict(pre=-50.0, post=150.0), 100.0, "unavailable for negative balances"),
    (dict(pre=600.0, post=300.0), 1000.0, "unavailable because asset totals do not reconcile"),
])
def test_composition_chart_refuses_misleading_charts(values, total, message):
    chart = mod._render_estate_composition_chart(_entries(**values), total)

    assert message in chart
    assert "<circle" not in chart


@pytest.mark.parametrize("condition, wording", [
    ("Final modeled death", "Projected estate value at the final modeled death in 2040."),
    ("End of projection", "The simulation ends in 2040 without reaching the final modeled death."),
])
def test_overview_wording_follows_end_condition(condition, wording):
    data = make_report_data()
    data["report_metadata"]["End Condition"] = condition

    html = mod._render_estate_overview(EstateReportData(**data))

    assert wording in html
    assert "$1,000,000" in html


def test_composition_table_reports_shares_of_total_modeled_assets():
    html = mod._render_estate_summary(EstateReportData(**make_report_data()))

    for label, value, share in [("Tax-Deferred Assets", "$400,000", "40.0%"), ("Taxable Assets", "$250,000", "25.0%"),
                                ("Roth Assets", "$100,000", "10.0%"), ("Health Savings Accounts", "$50,000", "5.0%"),
                                ("Total Portfolio Value", "$800,000", "80.0%"), ("Real Estate", "$200,000", "20.0%"),
                                ("Total Modeled Assets", "$1,000,000", "100.0%")]:
        assert re.search(rf"{re.escape(label)}</th><td>{re.escape(value)}</td><td>{re.escape(share)}</td>", html), label


def test_generate_writes_complete_html_report(report_folder):
    result = mod.generate_estate_report(make_report_data())

    assert result.success and result.errors == []
    assert result.output_folder == str(report_folder)
    assert result.report_path.startswith(str(report_folder))
    assert result.report_path.endswith(".html")
    html = open(result.report_path, encoding="utf-8").read()
    for heading in ("Estate Overview", "Estate Composition", "Lifetime Financial Summary"):
        assert f"<h2>{heading}</h2>" in html
    for row in ("<th>Total Taxes</th>", "<td>$160,000</td>", "<th>Qualified Charitable Distributions</th>",
                "<td>$75,000</td>", "Raw Dollars (Future Nominal Values)"):
        assert row in html


def test_generate_accepts_dataclass_and_marks_excluded_real_estate(report_folder):
    data = make_report_data()
    data["estate_summary"].update({"Real Estate Included": False, "Real Estate": None, "Total Assets": 800_000.0})
    data["lifetime_financial_summary"]["Portfolio and Spending"]["Ending Real Estate"] = None

    result = mod.generate_estate_report(EstateReportData(**data))
    html = open(result.report_path, encoding="utf-8").read()

    assert result.success
    assert "Not included" in html
    assert "<circle" in html


def test_metadata_is_html_escaped(report_folder):
    data = make_report_data()
    data["report_metadata"]["Report Basis"] = "<script>alert(1)</script>"

    html = open(mod.generate_estate_report(data).report_path, encoding="utf-8").read()

    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_html_disabled_writes_nothing(report_folder):
    data = make_report_data(report_options={"output": {"generate_html": False, "open_report_in_browser": True}})

    result = mod.generate_estate_report(data)

    assert result.success and result.report_path is None
    assert list(report_folder.iterdir()) == []


def test_browser_opens_only_when_requested(report_folder, monkeypatch):
    opened = []
    monkeypatch.setattr(mod, "open_html_report_in_browser", opened.append)
    data = make_report_data(report_options={"output": {"generate_html": True, "open_report_in_browser": True}})

    result = mod.generate_estate_report(data)

    assert opened == [result.report_path]


def test_write_failure_is_reported_without_raising(report_folder, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(mod.os, "makedirs", fail)
    data = make_report_data()
    data["warnings"] = ["check inputs"]

    result = mod.generate_estate_report(data)

    assert not result.success
    assert result.errors == ["disk full"]
    assert result.warnings == ["check inputs"]
