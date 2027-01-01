from __future__ import annotations

import csv
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.warpsimlab.reports import risk_report as mod


def make_report_data(**overrides):
    base = dict(
        simulation_snapshot={
            "Sampling Method": "Path-Based Annual Sampling",
            "Correlated Returns": True,
            "Sequence Risk": False,
            "Random Seed": 12345,
        },
        report_options={
            "general": {
                "include_executive_summary": True,
                "include_method_explanation": True,
            },
            "analysis": {
                "include_portfolio_sustainability": True,
                "include_percentile_table": True,
                "include_historical_window_insights": True,
                "include_monte_carlo_insights": True,
                "include_portfolio_projection": True,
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
            "Report Title": "Risk Analysis Report",
        },
        analysis_summary={
            "Analysis Method": "Monte Carlo",
            "Scenario Count": 100,
            "Years Simulated": 5,
            "Simulated Shortfall Rate": 10.0,
            "Worst Ending Portfolio": 0.0,
            "Median Ending Portfolio": 100000.0,
            "Best Ending Portfolio": 250000.0,
            "10th Percentile Ending Portfolio": 0.0,
            "90th Percentile Ending Portfolio": 250000.0,
            "Risk Observations": [
                "Some scenarios depleted the portfolio.",
                "<unsafe observation>",
            ],
        },
        failure_statistics={
            "Simulated Shortfall Rate": 10.0,
            "Scenario Count": 100,
            "Portfolio Survived Count": 90,
            "Portfolio Depleted Count": 10,
            "Portfolio Survival Rate": 90.0,
            "Earliest Portfolio Depletion Year": 2030,
            "Median Portfolio Depletion Year": 2032,
            "Latest Portfolio Depletion Year": 2035,
        },
        percentile_table=[
            {
                "Year": 2026,
                "10th Percentile": 90000.0,
                "25th Percentile": 95000.0,
                "Median": 100000.0,
                "75th Percentile": 110000.0,
                "90th Percentile": 120000.0,
            },
            {
                "Year": 2027,
                "10th Percentile": 0.0,
                "25th Percentile": 85000.0,
                "Median": 105000.0,
                "75th Percentile": 115000.0,
                "90th Percentile": 130000.0,
            },
        ],
        historical_insights={
            "Best Retirement Years": [
                {
                    "Retirement Start Year": 1982,
                    "Historical Window End Year": 1986,
                    "Depletion Offset": None,
                    "Result": "Best",
                    "Ending Portfolio": 250000.0,
                }
            ],
            "Worst Retirement Years": [
                {
                    "Retirement Start Year": 1966,
                    "Historical Window End Year": 1970,
                    "Depletion Offset": 4,
                    "Result": "Worst",
                    "Ending Portfolio": 0.0,
                }
            ],
            "Commentary": [
                "Historical commentary.",
                "<unsafe commentary>",
            ],
        },
        plot_assets={},
        warnings=[],
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def make_historical_report_data(**overrides):
    data = make_report_data(
        analysis_summary={
            "Analysis Method": "Historical Windows",
            "Scenario Count": 25,
            "Years Simulated": 5,
            "Simulated Shortfall Rate": 0.0,
            "Worst Ending Portfolio": 50000.0,
            "Median Ending Portfolio": 100000.0,
            "Best Ending Portfolio": 250000.0,
            "10th Percentile Ending Portfolio": 60000.0,
            "90th Percentile Ending Portfolio": 200000.0,
            "Risk Observations": ["Historical observations."],
        },
        failure_statistics={
            "Simulated Shortfall Rate": 0.0,
            "Scenario Count": 25,
            "Portfolio Survived Count": 25,
            "Portfolio Depleted Count": 0,
            "Portfolio Survival Rate": 100.0,
            "Earliest Portfolio Depletion Year": None,
            "Median Portfolio Depletion Year": None,
            "Latest Portfolio Depletion Year": None,
        },
    )

    for key, value in overrides.items():
        setattr(data, key, value)

    return data


def test_is_percent_year_and_count_keys():
    assert mod._is_percent_key("Simulated Shortfall Rate") is True
    assert mod._is_percent_key("Probability of Depletion") is True
    assert mod._is_percent_key("Worst Ending Portfolio") is False

    assert mod._is_year_key("Year") is True
    assert mod._is_year_key("Historical Window Start Year") is True
    assert mod._is_year_key("Ending Portfolio") is False

    assert mod._is_count_key("Scenario Count") is True
    assert mod._is_count_key("Historical Windows") is True
    assert mod._is_count_key("Years Simulated") is False


def test_fmt_value_handles_none_bool_string_year_percent_count_currency_and_int():
    assert mod._fmt_value(None) == "N/A"
    assert mod._fmt_value(True) == "Yes"
    assert mod._fmt_value(False) == "No"
    assert mod._fmt_value("Raw") == "Raw"

    assert mod._fmt_value(2026.9, key="Year") == "2026"
    assert mod._fmt_value(12.345, key="Simulated Shortfall Rate") == "12%"
    assert mod._fmt_value(1000, key="Scenario Count") == "1,000"

    assert mod._fmt_value(1234) == "1,234"
    assert mod._fmt_value(1234.0) == "$1,234"
    assert mod._fmt_value(-1234.0) == "-$1,234"


def test_fmt_value_does_not_format_percentile_as_percent():
    assert mod._fmt_value(90000.0, key="10th Percentile") == "$90,000"


def test_get_report_option_reads_nested_value_and_default():
    options = {
        "analysis": {
            "include_percentile_table": True,
        }
    }

    assert (
        mod._get_report_option(
            options,
            ["analysis", "include_percentile_table"],
            default=False,
        )
        is True
    )

    assert (
        mod._get_report_option(
            options,
            ["analysis", "missing"],
            default="missing",
        )
        == "missing"
    )


def test_render_kv_table_escapes_emphasizes_and_marks_negative():
    html = mod._render_kv_table(
        {
            "Unsafe": "<bad>",
            "Simulated Shortfall Rate": 12.5,
            "Adjustment": -100.0,
        },
        emphasize_keys={"Simulated Shortfall Rate"},
    )

    assert "&lt;bad&gt;" in html
    assert "class='emphasis-row'" in html
    assert "class='negative'" in html
    assert "-$100" in html


def test_render_executive_summary_can_be_disabled():
    report_data = make_report_data(
        report_options={
            "general": {
                "include_executive_summary": False,
            }
        }
    )

    assert mod._render_executive_summary(report_data) == ""


def test_render_executive_summary_contains_cards_and_negative_risk_class():
    report_data = make_report_data()

    html = mod._render_executive_summary(report_data)

    assert "Executive Summary" in html
    assert '<div class="highlight-label">Simulations</div>' in html
    assert '<div class="highlight-value">100</div>' in html
    assert "Portfolio Depletion Rate" in html
    assert '<div class="highlight-value">10%</div>' in html
    assert "10th Percentile Ending Portfolio" in html
    assert html.count("highlight-card negative-risk") == 1
    # The standard calculation is mentioned only when the path counts differ.
    assert "standard calculation" not in html


def test_render_executive_summary_shows_standard_depletion_separately():
    summary = dict(make_report_data().analysis_summary)
    summary["Scenario Count"] = 1000
    summary["Simulated Shortfall Rate"] = 12.0
    summary["Standard Simulation Count"] = 250
    summary["Standard Portfolio Depletion Rate"] = 14.4
    report_data = make_report_data(analysis_summary=summary)

    html = mod._render_executive_summary(report_data)

    # The cards show the selected simulations; the note shows the standard sample.
    selected, standard = html.split("WARPSimLab's standard calculation")
    assert '<div class="highlight-value">1,000</div>' in selected
    assert '<div class="highlight-value">12%</div>' in selected
    standard = " ".join(standard.split())
    assert "used 250 simulations and produced a portfolio depletion rate of 14%." in standard
    assert "12%" not in standard and '>250<' not in selected and "14%" not in selected


@pytest.mark.parametrize("final_snapshot,shown", [(True, True), (False, False)])
def test_render_executive_summary_explains_a_final_year_without_returns(final_snapshot, shown):
    snapshot = dict(make_report_data().simulation_snapshot)
    snapshot["Final Death Snapshot"] = final_snapshot
    html = " ".join(mod._render_executive_summary(make_report_data(simulation_snapshot=snapshot)).split())

    assert ("Years Simulated excludes the final estate snapshot." in html) is shown
    assert ("carries forward the preceding balance without additional returns or inflation" in html) is shown


def test_render_method_explanation_historical_and_monte_carlo():
    historical_html = mod._render_method_explanation(make_historical_report_data())
    monte_html = mod._render_method_explanation(make_report_data())

    assert "Method Explanation" in historical_html
    historical_text = " ".join(historical_html.split())
    assert "historical returns and inflation in chronological order, including any selected adjustments" in historical_text
    assert "does not estimate the probability of future depletion" in historical_text

    assert "Method Explanation" in monte_html
    assert "Monte Carlo Analysis" in monte_html
    assert "simulated market paths" in monte_html
    for html in (historical_html, monte_html):
        assert "Real estate is excluded from portfolio risk analysis." in html


def test_render_method_explanation_can_be_disabled():
    report_data = make_report_data(
        report_options={
            "general": {
                "include_method_explanation": False,
            }
        }
    )

    assert mod._render_method_explanation(report_data) == ""


def test_render_method_explanation_raises_for_unknown_method():
    report_data = make_report_data(
        analysis_summary={
            "Analysis Method": "Unknown Method",
        }
    )

    with pytest.raises(ValueError, match="Unknown risk analysis method"):
        mod._render_method_explanation(report_data)


@pytest.mark.parametrize(
    "shortfall_rate",
    [0.0, 2.0, 10.0, 30.0, 60.0],
)
def test_render_depletion_analysis_rates_and_counts(shortfall_rate):
    # 100 simulations, so the rate and the count of depleted portfolios are the same number.
    count = int(shortfall_rate)
    stats = dict(make_report_data().failure_statistics)
    stats.update({"Simulated Shortfall Rate": shortfall_rate, "Portfolio Depleted Count": count})

    html = mod._render_failure_statistics(make_report_data(failure_statistics=stats))

    assert "<th>Simulations</th><td>100</td>" in html
    assert f"<th>Portfolios Depleted</th><td>{count}</td>" in html
    assert f"<tr class='emphasis-row'><th>Portfolio Depletion Rate</th><td>{count}%</td></tr>" in html


def test_render_depletion_analysis_historical_label():
    html = mod._render_failure_statistics(make_historical_report_data())

    assert "<th>Historical Windows</th><td>25</td>" in html
    assert "Simulations" not in html


def test_render_depletion_analysis_shows_dates_only_when_a_portfolio_depleted():
    depleted = mod._render_failure_statistics(make_report_data())
    sustained = mod._render_failure_statistics(make_historical_report_data())

    for label, year in (("Earliest", 2030), ("Median", 2032), ("Latest", 2035)):
        assert f"<th>{label} Depletion Year</th><td>{year}</td>" in depleted
    assert "Only portfolios that depleted are included in these dates" in depleted
    assert "Depletion Year" not in sustained and "N/A" not in sustained


def test_render_failure_statistics_can_be_disabled_or_empty():
    disabled = make_report_data(
        report_options={
            "analysis": {
                "include_portfolio_sustainability": False,
            }
        }
    )
    empty = make_report_data(failure_statistics={})

    assert mod._render_failure_statistics(disabled) == ""
    assert mod._render_failure_statistics(empty) == ""


def test_render_failure_statistics_historical_and_monte_text():
    historical_html = mod._render_failure_statistics(make_historical_report_data())
    monte_html = mod._render_failure_statistics(make_report_data())

    for html in (historical_html, monte_html):
        assert "Portfolio Depletion Analysis" in html
        assert "Each portfolio counts once" in html
        assert "Real estate is excluded" in " ".join(html.split())


def test_build_html_document_raises_for_unknown_method():
    summary = dict(make_report_data().analysis_summary)
    summary["Analysis Method"] = "Unknown Method"

    with pytest.raises(ValueError, match="Unknown risk analysis method"):
        mod._build_html_document(make_report_data(analysis_summary=summary))


def test_render_percentile_table_can_be_disabled_or_empty():
    disabled = make_report_data(
        report_options={
            "analysis": {
                "include_percentile_table": False,
            }
        }
    )
    empty = make_report_data(percentile_table=[])

    assert mod._render_percentile_table(disabled) == ""
    assert mod._render_percentile_table(empty) == ""


def test_render_percentile_table_contains_rows_and_explanation():
    snapshot = {"Ages": {"Your Age": [65, 66], "Spouse Age": [70, ""]}}
    html = mod._render_percentile_table(make_report_data(simulation_snapshot=snapshot))

    assert "Portfolio Percentiles by Year" in html
    assert ("<th>Year</th><th>Your Age</th><th>Spouse Age</th><th>10th</th><th>25th</th><th>Median</th><th>75th</th>"
            "<th>90th</th>") in html
    assert ("<tr><td>2026</td><td>65</td><td>70</td><td>$90,000</td><td>$95,000</td><td>$100,000</td><td>$110,000</td>"
            "<td>$120,000</td></tr>") in html
    # A deceased person has no age, and a depleted balance is marked.
    assert "<tr><td>2027</td><td>66</td><td></td><td class='negative'>$0</td><td>$85,000</td>" in html
    assert "middle 80% of outcomes" in html


def test_window_table_empty_and_populated():
    assert mod._window_table([], "Strongest") == ""

    rows = [
        {"Retirement Start Year": 1966, "Historical Window End Year": 1970, "Depletion Offset": 4, "Ending Portfolio": 0.0},
        {"Retirement Start Year": 1982, "Historical Window End Year": 1986, "Depletion Offset": None, "Ending Portfolio": 5000.0},
        # Everyone dies in the first projected year, so no historical year is used.
        {"Retirement Start Year": 1990, "Historical Window End Year": 1989, "Depletion Offset": None, "Ending Portfolio": 100.0},
    ]
    html = mod._window_table(rows, "Weakest")

    assert "Weakest Historical Windows" in html
    assert "<tr><td>1966&ndash;1970</td><td class='negative'>$0</td><td class='negative'>Year 4</td></tr>" in html
    assert "<tr><td>1982&ndash;1986</td><td>$5,000</td><td>No</td></tr>" in html
    assert "<tr><td>N/A</td><td>$100</td><td>No</td></tr>" in html


def test_render_historical_insights_only_for_historical_method():
    assert mod._render_historical_insights(make_report_data()) == ""

    html = mod._render_historical_insights(make_historical_report_data())

    assert "Historical Window Insights" in html
    strongest, weakest = html.split("Weakest Historical Windows")
    assert "Strongest Historical Windows" in strongest
    assert "1982&ndash;1986" in strongest and "1966" not in strongest
    assert "1966&ndash;1970" in weakest and "Year 4" in weakest and "1982" not in weakest
    assert "Sequence-of-Returns Risk" in html
    # Statistics appear only when the run supplied them.
    assert "Historical Market Statistics" not in html


def test_render_historical_insights_can_be_disabled():
    report_data = make_historical_report_data(
        report_options={
            "analysis": {
                "include_historical_window_insights": False,
            }
        }
    )

    assert mod._render_historical_insights(report_data) == ""


def test_render_historical_insights_returns_empty_for_non_dict_insights():
    report_data = make_historical_report_data()
    report_data.historical_insights = "not-a-dict"

    assert mod._render_historical_insights(report_data) == ""


def test_render_historical_insights_includes_plot_when_present(tmp_path, monkeypatch):
    image = tmp_path / "historical.png"
    image.write_text("fake", encoding="utf-8")

    monkeypatch.setattr(mod, "_get_output_folder", lambda: str(tmp_path))

    report_data = make_historical_report_data(
        plot_assets={
            "historical_window_highlights": {
                "path": str(image),
                "alt": "Historical <alt> text",
            }
        }
    )

    html = mod._render_historical_insights(report_data)

    assert "historical-window-plot" in html
    assert 'alt="Historical &lt;alt&gt; text"' in html


def test_render_monte_carlo_insights_only_for_monte_method():
    assert mod._render_monte_carlo_insights(make_historical_report_data()) == ""

    html = mod._render_monte_carlo_insights(make_report_data())

    assert "Monte Carlo Insights" in html
    assert "Sequence-of-Returns Risk" in html
    assert "Monte Carlo Run Settings" in html
    # The seed is an identifier, not a formatted number.
    assert "<th>Random Seed</th><td>12345</td>" in html


def test_render_monte_carlo_insights_can_be_disabled():
    report_data = make_report_data(
        report_options={
            "analysis": {
                "include_monte_carlo_insights": False,
            }
        }
    )

    assert mod._render_monte_carlo_insights(report_data) == ""


def test_render_plot_assets_returns_empty_without_asset_or_when_disabled(tmp_path):
    no_asset = make_report_data(plot_assets={})
    disabled = make_report_data(
        report_options={
            "analysis": {
                "include_portfolio_projection": False,
            }
        },
        plot_assets={
            "portfolio_range_projection": {
                "path": str(tmp_path / "plot.png"),
            }
        },
    )

    assert mod._render_plot_assets(no_asset) == ""
    assert mod._render_plot_assets(disabled) == ""


def test_render_plot_assets_historical_and_monte_carlo_text(tmp_path, monkeypatch):
    image = tmp_path / "plot.png"
    image.write_text("fake", encoding="utf-8")
    monkeypatch.setattr(mod, "_get_output_folder", lambda: str(tmp_path))

    historical = make_historical_report_data(
        plot_assets={
            "portfolio_range_projection": {
                "path": str(image),
                "alt": "Historical projection",
            }
        }
    )
    monte = make_report_data(
        plot_assets={
            "portfolio_range_projection": {
                "path": str(image),
                "alt": "Monte projection",
            }
        }
    )

    historical_html = mod._render_plot_assets(historical)
    monte_html = mod._render_plot_assets(monte)

    assert "Portfolio Projection Across Historical Market Periods" in historical_html
    assert 'alt="Historical projection"' in historical_html

    assert "Portfolio Projection Across Simulated Market Scenarios" in monte_html
    assert 'alt="Monte projection"' in monte_html


def test_render_plot_assets_raises_for_unknown_method(tmp_path, monkeypatch):
    image = tmp_path / "plot.png"
    image.write_text("fake", encoding="utf-8")
    monkeypatch.setattr(mod, "_get_output_folder", lambda: str(tmp_path))

    report_data = make_report_data(
        analysis_summary={
            "Analysis Method": "Unknown Method",
        },
        plot_assets={
            "portfolio_range_projection": {
                "path": str(image),
            }
        },
    )

    with pytest.raises(ValueError, match="Unknown risk analysis method"):
        mod._render_plot_assets(report_data)


def test_render_warnings_returns_empty_without_warnings():
    assert mod._render_warnings(make_report_data(warnings=[])) == ""


def test_render_warnings_escapes_text():
    html = mod._render_warnings(make_report_data(warnings=["<bad warning>"]))

    assert "Warnings" in html
    assert "&lt;bad warning&gt;" in html


def test_build_html_document_contains_core_sections():
    report_data = make_report_data()

    html = mod._build_html_document(report_data)

    assert "<title>WARPSimLab Risk Analysis Report</title>" in html
    assert "Executive Summary" in html
    assert "Method Explanation" in html
    assert "Portfolio Depletion Analysis" in html
    assert "Monte Carlo Insights" in html
    assert "Portfolio Percentiles by Year" in html
    assert "WARPSimLab" in html


def test_build_html_document_escapes_title():
    report_data = make_report_data(
        report_metadata={
            "Report Title": "<Unsafe Risk Report>",
        }
    )

    html = mod._build_html_document(report_data)

    assert "<title>WARPSimLab &lt;Unsafe Risk Report&gt;</title>" in html


def test_write_html_uses_method_specific_prefix(tmp_path):
    monte = make_report_data()
    historical = make_historical_report_data()

    monte_path = mod._write_html(monte, str(tmp_path), "abc")
    historical_path = mod._write_html(historical, str(tmp_path), "abc")

    assert Path(monte_path).name == "monte_carlo_risk_abc.html"
    assert Path(historical_path).name == "historical_window_risk_abc.html"

    assert Path(monte_path).exists()
    assert Path(historical_path).exists()


def test_write_percentile_csv_returns_none_without_rows(tmp_path):
    report_data = make_report_data(percentile_table=[])

    assert mod._write_percentile_csv(report_data, str(tmp_path), "abc") is None


def test_write_percentile_csv_writes_union_of_headers(tmp_path):
    report_data = make_report_data(
        percentile_table=[
            {"Year": 2026, "Median": 100000.0},
            {"Year": 2027, "10th Percentile": 90000.0},
        ]
    )

    path = mod._write_percentile_csv(report_data, str(tmp_path), "abc")

    assert Path(path).name == "risk_percentiles_abc.csv"

    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    assert rows[0]["Year"] == "2026"
    assert "Median" in rows[0]
    assert "10th Percentile" in rows[0]


def test_write_failure_csv_returns_none_without_stats(tmp_path):
    report_data = make_report_data(failure_statistics={})

    assert mod._write_failure_csv(report_data, str(tmp_path), "abc") is None


def test_write_failure_csv_writes_metric_value_rows(tmp_path):
    report_data = make_report_data()

    path = mod._write_failure_csv(report_data, str(tmp_path), "abc")

    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))

    assert rows[0] == ["Metric", "Value"]
    assert ["Simulated Shortfall Rate", "10.0"] in rows


def test_write_summary_csv_skips_dict_and_list_values(tmp_path):
    report_data = make_report_data(
        analysis_summary={
            "Analysis Method": "Monte Carlo Analysis",
            "Scenario Count": 100,
            "Risk Observations": ["skip me"],
            "Nested": {"skip": True},
        }
    )

    path = mod._write_summary_csv(report_data, str(tmp_path), "abc")

    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))

    assert rows[0] == ["Metric", "Value"]
    assert ["Analysis Method", "Monte Carlo Analysis"] in rows
    assert ["Scenario Count", "100"] in rows
    assert not any(row[0] == "Risk Observations" for row in rows[1:])
    assert not any(row[0] == "Nested" for row in rows[1:])


def test_write_summary_csv_returns_none_without_summary(tmp_path):
    report_data = make_report_data(analysis_summary={})

    assert mod._write_summary_csv(report_data, str(tmp_path), "abc") is None


def test_write_csv_outputs_returns_existing_paths(tmp_path):
    report_data = make_report_data()

    paths = mod._write_csv_outputs(report_data, str(tmp_path), "abc")

    assert len(paths) == 3
    assert (tmp_path / "risk_summary_abc.csv").exists()
    assert (tmp_path / "risk_failure_statistics_abc.csv").exists()
    assert (tmp_path / "risk_percentiles_abc.csv").exists()


def test_generate_risk_report_returns_error_when_no_outputs_selected(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "_get_output_folder", lambda: str(tmp_path))

    report_data = make_report_data(
        report_options={
            "output": {
                "generate_html": False,
                "generate_csv": False,
            }
        }
    )

    result = mod.generate_risk_report(report_data)

    assert result.success is False
    assert result.report_path is None
    assert result.output_folder == str(tmp_path)
    assert result.errors == ["No Risk Report output format was selected."]


def test_generate_risk_report_writes_html_and_csv(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "_get_output_folder", lambda: str(tmp_path))
    monkeypatch.setattr(mod, "_safe_report_id", lambda report_id: "safe-id")

    report_data = make_report_data()

    result = mod.generate_risk_report(report_data)

    assert result.success is True
    assert result.errors == []
    assert result.output_folder == str(tmp_path)
    assert result.report_path == str(tmp_path / "monte_carlo_risk_safe-id.html")

    assert (tmp_path / "monte_carlo_risk_safe-id.html").exists()
    assert (tmp_path / "risk_summary_safe-id.csv").exists()
    assert (tmp_path / "risk_failure_statistics_safe-id.csv").exists()
    assert (tmp_path / "risk_percentiles_safe-id.csv").exists()


def test_generate_risk_report_writes_csv_only_when_html_disabled(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "_get_output_folder", lambda: str(tmp_path))
    monkeypatch.setattr(mod, "_safe_report_id", lambda report_id: "safe-id")

    report_data = make_report_data(
        report_options={
            "output": {
                "generate_html": False,
                "generate_csv": True,
            }
        }
    )

    result = mod.generate_risk_report(report_data)

    assert result.success is True
    assert result.errors == []
    assert result.report_path == str(tmp_path / "risk_summary_safe-id.csv")

    assert not (tmp_path / "monte_carlo_risk_safe-id.html").exists()
    assert (tmp_path / "risk_summary_safe-id.csv").exists()


def test_generate_risk_report_returns_error_when_write_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "_get_output_folder", lambda: str(tmp_path))
    monkeypatch.setattr(mod, "_safe_report_id", lambda report_id: "safe-id")

    def raise_on_write(*args, **kwargs):
        raise OSError("cannot write")

    monkeypatch.setattr(mod, "_write_html", raise_on_write)

    report_data = make_report_data()

    result = mod.generate_risk_report(report_data)

    assert result.success is False
    assert result.report_path is None
    assert result.output_folder == str(tmp_path)
    assert result.errors == ["cannot write"]
