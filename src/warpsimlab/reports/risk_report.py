# risk_report.py

import csv
import os
from datetime import datetime

from src.warpsimlab.reports.report_data import ReportResult

from src.warpsimlab.reports.report_common import (
    safe as _safe,
    safe_report_id as _safe_report_id,
    get_report_output_folder as _get_output_folder,
    relative_asset_path as _relative_asset_path,
    render_report_header,
    render_footer,
    render_base_css,
    open_html_report_in_browser,
)

YEAR_KEYS = {
    "Year",
    "Start Year",
    "End Year",
    "Retirement Start Year",
    "Historical Window Start Year",
    "Historical Window End Year",
    "Earliest Simulation Start Year",
    "Latest Simulation Start Year",
    "Earliest Portfolio Depletion Year",
    "Median Portfolio Depletion Year",
    "Latest Portfolio Depletion Year",
    "Best Historical Retirement Start Year",
    "Worst Historical Retirement Start Year",}

PERCENT_KEY_HINTS = {
    "Rate",
    "Percent",
    "Probability",
    "Shortfall",
}

COUNT_KEY_HINTS = {
    "Count",
    "Scenarios",
    "Windows",
    "Simulations",
}


def _is_percent_key(key):
    key = str(key)
    return any(hint in key for hint in PERCENT_KEY_HINTS)


def _is_year_key(key):
    return str(key) in YEAR_KEYS


def _is_count_key(key):
    key = str(key)
    return any(hint in key for hint in COUNT_KEY_HINTS)


def _fmt_value(value, key=None):
    if value is None:
        return "N/A"

    if isinstance(value, bool):
        return "Yes" if value else "No"

    if isinstance(value, str):
        return value

    if key is not None and _is_year_key(key):
        try:
            return str(int(value))
        except (TypeError, ValueError):
            return str(value)

    if key is not None and _is_percent_key(key):
        key_text = str(key)

        if "Percentile" not in key_text:
            try:
                if key_text in ("Simulated Shortfall Rate", "Portfolio Depletion Rate", "Portfolio Survival Rate",
                                "Standard Portfolio Depletion Rate"):
                    return f"{float(value):.0f}%"
                return f"{float(value):.2f}%"
            except (TypeError, ValueError):
                return str(value)

    if key is not None and _is_count_key(key):
        try:
            return f"{int(value):,}"
        except (TypeError, ValueError):
            return str(value)

    if isinstance(value, int):
        return f"{value:,}"

    if isinstance(value, float):
        if value < 0:
            return f"-${abs(value):,.0f}"
        return f"${value:,.0f}"

    return str(value)


def _get_report_option(report_options, path, default=False):
    target = report_options

    for key in path:
        if not isinstance(target, dict) or key not in target:
            return default
        target = target[key]

    return target


def _render_kv_table(data, emphasize_keys=None):
    emphasize_keys = set(emphasize_keys or [])
    rows = []

    for key, value in data.items():
        row_class = " class='emphasis-row'" if key in emphasize_keys else ""
        value_class = ""

        try:
            if isinstance(value, (int, float)) and value < 0:
                value_class = " class='negative'"
        except TypeError:
            pass

        rows.append(
            f"<tr{row_class}>"
            f"<th>{_safe(key)}</th>"
            f"<td{value_class}>{_safe(_fmt_value(value, key=key))}</td>"
            "</tr>"
        )

    return "<table class='kv-table'><tbody>" + "\n".join(rows) + "</tbody></table>"


def _portfolio_cell(value):
    css = " class='negative'" if value is not None and value <= 0 else ""
    return f"<td{css}>{_safe(_fmt_value(value))}</td>"


def _render_percentile_table_rows(rows, ages=None):
    ages = ages or {}
    columns = ("10th Percentile", "25th Percentile", "Median", "75th Percentile", "90th Percentile")
    headers = "<th>Year</th>"
    for label in ages:
        headers += f"<th>{_safe(label)}</th>"
    for column in columns:
        headers += f"<th>{column.split()[0]}</th>"

    body = []
    for index, row in enumerate(rows):
        cells = f"<td>{_safe(row['Year'])}</td>"
        for values in ages.values():
            cells += f"<td>{_safe(values[index])}</td>"
        for column in columns:
            cells += _portfolio_cell(row[column])
        body.append(f"<tr>{cells}</tr>")

    return f'<table class="wide-table"><thead><tr>{headers}</tr></thead><tbody>{"".join(body)}</tbody></table>'


def _render_risk_cards(summary, keys=None):
    """Render a group of executive summary cards."""
    if keys is None:
        keys = summary

    cards = []
    for key in keys:
        if key not in summary:
            continue

        value = summary.get(key)
        negative_class = ""

        if key.endswith("Ending Portfolio"):
            try:
                if float(value) <= 0.0:
                    negative_class = " negative-risk"
            except (TypeError, ValueError):
                pass

        cards.append(
            f"""
            <div class="highlight-card{negative_class}">
                <div class="highlight-label">{_safe(key)}</div>
                <div class="highlight-value">{_safe(_fmt_value(value, key=key))}</div>
            </div>
            """
        )

    return "".join(cards)


def _render_executive_summary(report_data):
    if not _get_report_option(
        report_data.report_options,
        ["general", "include_executive_summary"],
        True,
    ):
        return ""

    summary = report_data.analysis_summary or {}

    method = str(
        summary.get("Analysis Method", "")
    ).lower()

    count_label = "Historical Windows" if "historical" in method else "Simulations"
    cards = {
        count_label: summary["Scenario Count"],
        "Years Simulated": summary["Years Simulated"],
        "Portfolio Depletion Rate": summary["Simulated Shortfall Rate"],
        "10th Percentile Ending Portfolio": summary["10th Percentile Ending Portfolio"],
        "Median Ending Portfolio": summary["Median Ending Portfolio"],
        "90th Percentile Ending Portfolio": summary["90th Percentile Ending Portfolio"],
    }
    note = ""
    snapshot = report_data.simulation_snapshot or {}
    if snapshot.get("Final Death Snapshot"):
        note = ("<p>Years Simulated excludes the final estate snapshot. "
                "The snapshot carries forward the preceding balance without additional returns or inflation.</p>")
    if "Standard Simulation Count" in summary:
        count = summary["Standard Simulation Count"]
        rate = summary["Standard Portfolio Depletion Rate"]
        note += f"""
        <p>WARPSimLab's standard calculation used {count:,} simulations and produced a portfolio
        depletion rate of {rate:.0f}%. Rates can differ because the samples differ in size.</p>
        """

    return f"""
<section>
    <h2>Executive Summary</h2>
    <div class="highlight-grid">{_render_risk_cards(cards)}</div>
    {note}
</section>
"""


def _render_method_explanation(report_data):
    if not _get_report_option(
        report_data.report_options,
        ["general", "include_method_explanation"],
        True,
    ):
        return ""

    method = report_data.analysis_summary["Analysis Method"].lower()
    if "historical" in method:
        explanation = """
        <p>Each window applies historical returns and inflation in chronological order, including
        any selected adjustments. The first historical year corresponds to the first year of the plan,
        which may precede retirement. Overlapping windows share observations, so the depletion rate
        describes these windows and does not estimate the probability of future depletion.</p>
        """
    elif "monte" in method:
        explanation = """
        <p>
            Monte Carlo Analysis evaluates your financial plan across many
            simulated market paths. Investment returns are generated from your
            selected market assumptions rather than replaying one specific
            historical period.
        </p>
        <p>
            This method helps illustrate how your financial plan may perform
            across a broad range of possible future market conditions, including
            return sequences that have not occurred in the historical record.
        </p>
        """
    else:
        raise ValueError(f"Unknown risk analysis method: {method}")

    return f"""
<section>
    <h2>Method Explanation</h2>
    <div class="explanation-card">
        {explanation}
        <p>
            Real estate is excluded from portfolio risk analysis.
        </p>
    </div>
</section>
"""


def _render_failure_statistics(report_data):
    if not _get_report_option(report_data.report_options, ["analysis", "include_portfolio_sustainability"], True):
        return ""

    stats = report_data.failure_statistics or {}
    if not stats:
        return ""

    historical = report_data.analysis_summary["Analysis Method"] == "Historical Windows"
    count_label = "Historical Windows" if historical else "Simulations"
    rows = {
        count_label: stats["Scenario Count"],
        "Portfolios Depleted": stats["Portfolio Depleted Count"],
        "Portfolio Depletion Rate": stats["Simulated Shortfall Rate"],
    }
    note = ""
    if stats["Portfolio Depleted Count"]:
        for label in ("Earliest", "Median", "Latest"):
            rows[f"{label} Depletion Year"] = str(stats[f"{label} Portfolio Depletion Year"])
        note = "<p>Only portfolios that depleted are included in these dates. Each contributes its first depletion year.</p>"

    return f"""
<section>
    <h2>Portfolio Depletion Analysis</h2>
    <p>Each portfolio counts once when its balance first falls from a positive amount to zero or below.
    Real estate is excluded.</p>
    <div class="summary-card">{_render_kv_table(rows, {"Portfolio Depletion Rate"})}</div>
    {note}
</section>
"""


def _render_percentile_table(report_data):
    if not _get_report_option(
        report_data.report_options,
        ["analysis", "include_percentile_table"],
        True,
    ):
        return ""

    rows = report_data.percentile_table or []

    if not rows:
        return ""

    ages = (report_data.simulation_snapshot or {}).get("Ages", {})
    return f"""
<section>
    <h2>Portfolio Percentiles by Year</h2>
    <p>The first row shows the opening balance. The median is the middle portfolio value each year.
    The 10th and 90th percentiles show the lower and upper ends of the middle 80% of outcomes.</p>
    <p>Percentiles are calculated independently each year. Following a column down the table
    does not trace a single simulation or historical window.</p>
    <div class="table-scroll">{_render_percentile_table_rows(rows, ages)}</div>
</section>
"""


def _window_table(rows, title):
    if not rows:
        return ""

    body = []
    for row in rows:
        start = row["Retirement Start Year"]
        end = row["Historical Window End Year"]
        window = f"{start}&ndash;{end}" if end >= start else "N/A"
        offset = row["Depletion Offset"]
        result = "<td>No</td>"
        if offset is not None:
            result = f"<td class='negative'>Year {offset}</td>"
        value = _portfolio_cell(row["Ending Portfolio"])
        body.append(f"<tr><td>{window}</td>{value}{result}</tr>")

    return f"""
    <div class="summary-card">
        <h3>{title} Historical Windows</h3>
        <div class="table-scroll">
            <table class="wide-table">
                <thead><tr><th>Historical<br>Window</th><th>Ending<br>Portfolio</th>
                <th>Portfolio<br>Depleted</th></tr></thead>
                <tbody>{"".join(body)}</tbody>
            </table>
        </div>
    </div>
    """


def _adjustment_note(snapshot):
    adjustments = snapshot.get("Adjustments", {})
    changes = []
    for key, label in (("equities", "stocks"), ("bonds", "bonds"), ("cash", "cash"), ("inflation", "inflation")):
        amount = adjustments.get(key, 0.0)
        if amount:
            changes.append(f"{label} {amount:+.2f}")

    if not changes:
        return ""
    return f"<p>The figures include these adjustments in percentage points ({', '.join(changes)}).</p>"


def _historical_statistics_table(stats, snapshot):
    if not stats:
        return ""

    body = []
    for label, values in stats["Rows"].items():
        cells = ""
        for value in values:
            text = "N/A" if value is None else f"{value:.2%}"
            cells += f"<td>{text}</td>"
        body.append(f"<tr><td>{_safe(label)}</td>{cells}</tr>")

    coverage = f'{stats["First Year"]}&ndash;{stats["Last Year"]} ({stats["Observations"]} annual observations)'
    if stats["Observations"] == 1:
        coverage = f'{stats["First Year"]} (one observation, so sample standard deviation is unavailable)'

    return f"""
<section>
    <h2>Historical Market Statistics</h2>
    <p>{coverage}.
    Each year used by the selected windows counts once, even when windows overlap.</p>
    <div class="table-scroll">
        <table class="wide-table">
            <thead><tr><th>Series</th><th>Arithmetic Mean</th><th>Geometric Mean</th>
            <th>Sample Standard Deviation</th></tr></thead>
            <tbody>{"".join(body)}</tbody>
        </table>
    </div>
    {_adjustment_note(snapshot)}
    <p>The arithmetic mean averages annual rates. The geometric mean measures compound growth.
    Standard deviation measures how much annual rates varied.</p>
</section>
"""


def _render_historical_insights(report_data):
    method = str(
        report_data.analysis_summary.get("Analysis Method", "")
    ).lower()

    if "historical" not in method:
        return ""

    if not _get_report_option(
        report_data.report_options,
        ["analysis", "include_historical_window_insights"],
        True,
    ):
        return ""

    insights = report_data.historical_insights or {}

    if not isinstance(insights, dict):
        return ""

    plot = (report_data.plot_assets or {}).get("historical_window_highlights")
    plot_html = ""

    if plot:
        image_path = _relative_asset_path(
            str(plot.get("path", "")),
            _get_output_folder(),
        )

        if image_path:
            alt = plot.get(
                "alt",
                "Historical portfolio paths with strongest and weakest historical windows highlighted",
            )

            plot_html = f"""
            <div class="plot-card historical-window-plot">
                <img src="{_safe(image_path)}" alt="{_safe(alt)}">
            </div>
            """

    best_rows = insights.get("Best Retirement Years", [])
    worst_rows = insights.get("Worst Retirement Years", [])
    snapshot = report_data.simulation_snapshot
    caption = ""
    if plot_html:
        caption = """
        <p>Blue lines highlight the strongest historical windows and red lines the weakest.
        Each label gives the historical window start year.</p>
        """

    return f"""
<section>
    <h2>Historical Window Insights</h2>
    {plot_html}
    {caption}
    <div class="card-grid two-col historical-year-lists">
        {_window_table(best_rows, "Strongest")}
        {_window_table(worst_rows, "Weakest")}
    </div>
    <p>Year 1 is the first year after the opening balance. The tables show when the portfolio
    first depleted, even if it later recovered. The strongest windows rank by ending portfolio.
    The weakest rank first by earliest depletion, then by the sum of annual balances.</p>
    <div class="summary-card">
        <h3>Sequence-of-Returns Risk</h3>
        <p>When withdrawals continue during a downturn, fewer assets remain to benefit
        from a recovery. Windows with similar average returns can produce very different outcomes.</p>
    </div>
</section>
{_historical_statistics_table(insights.get("Market Statistics"), snapshot)}
"""


def _monte_carlo_market_table(snapshot):
    statistics = snapshot.get("Market Statistics")
    if not statistics:
        return ""

    body = []
    coverage = []
    for key, label in (("equities", "Stocks"), ("bonds", "Bonds"), ("cash", "Cash")):
        series = statistics[key]
        span = f"{series['first_year']}&ndash;{series['last_year']} ({series['observations']} years)"
        coverage.append(span)
        body.append(f"<tr><td>{label}</td><td>{series['arithmetic_mean']:.2f}%</td>"
                    f"<td>{series['standard_deviation']:.2f}%</td></tr>")

    period = coverage[0]
    if len(set(coverage)) > 1:
        period = f"Stocks {coverage[0]}, bonds {coverage[1]}, cash {coverage[2]}"

    return f"""
    <h3>Monte Carlo Market Assumptions</h3>
    <p>Historical market data covering {period}.</p>
    <div class="table-scroll">
        <table class="wide-table">
            <thead><tr><th>Asset</th><th>Average Annual Return</th><th>Standard Deviation</th></tr></thead>
            <tbody>{"".join(body)}</tbody>
        </table>
    </div>
    <p>Constant annual inflation: {snapshot["Inflation Rate"]:.2%}.</p>
    {_adjustment_note(snapshot)}
    <p>Monte Carlo uses arithmetic means to sample individual annual returns. Each path compounds
    those returns over time. Deterministic projections use geometric means to represent compound
    growth with a constant rate.</p>
    """


def _render_monte_carlo_insights(report_data):
    method = str(
        report_data.analysis_summary.get("Analysis Method", "")
    ).lower()

    if "monte" not in method:
        return ""

    if not _get_report_option(
        report_data.report_options,
        ["analysis", "include_monte_carlo_insights"],
        True,
    ):
        return ""

    snapshot = report_data.simulation_snapshot or {}

    settings = {
        "Correlated Returns": snapshot.get("Correlated Returns"),
        "Sequence Risk": snapshot.get("Sequence Risk"),
        "Random Seed": str(snapshot.get("Random Seed")),
    }

    if snapshot.get("Sequence Risk"):
        settings["Sequence Risk Timing"] = snapshot.get(
            "Sequence Risk Timing"
        )
        settings["Sequence Risk Length"] = snapshot.get(
            "Sequence Risk Length"
        )
        settings["Sequence Risk Depth"] = snapshot.get(
            "Sequence Risk Depth"
        )

    downturn = ""
    if settings["Sequence Risk"]:
        downturn = """
        <p>The selected downturn replaces sampled stock and bond returns during the
        affected years. Cash returns remain unchanged.</p>
        """

    return f"""
<section>
    <h2>Monte Carlo Insights</h2>
    {_monte_carlo_market_table(snapshot)}
    <div class="summary-card">
        <h3>Monte Carlo Run Settings</h3>
        {_render_kv_table(settings)}
    </div>
    <div class="summary-card interpretation-card">
        <h3>Sequence-of-Returns Risk</h3>
        <p>Even with the same average return, early losses during withdrawals can leave
        a smaller portfolio to participate in later recoveries.</p>
        {downturn}
    </div>
</section>
"""


def _render_plot_assets(report_data):
    assets = report_data.plot_assets or {}

    plot = assets.get("portfolio_range_projection")
    if not plot:
        return ""

    image_path = _relative_asset_path(
        str(plot.get("path", "")),
        _get_output_folder(),
    )
    if not image_path:
        return ""

    if not _get_report_option(
        report_data.report_options,
        ["analysis", "include_portfolio_projection"],
        True,
    ):
        return ""

    method = str(
        report_data.analysis_summary.get("Analysis Method", "")
    ).lower()

    if "historical" in method:
        title = "Portfolio Projection Across Historical Market Periods"
        intro = (
            "This chart summarizes portfolio outcomes produced using historical "
            "market returns and inflation, including any configured market adjustments. "
            "Each scenario begins in a different historical year. "
            "Nonzero market adjustments represent hypothetical variations "
            "of the original historical conditions."
        )
    elif "monte" in method:
        title = "Portfolio Projection Across Simulated Market Scenarios"
        intro = (
            "This chart summarizes portfolio outcomes generated from simulated market "
            "paths. Each scenario represents one possible sequence of investment returns "
            "using the configured inflation assumption, illustrating a range of potential "
            "outcomes rather than replaying actual market history."
        )
    else:
        raise ValueError(f"Unknown risk analysis method: {method}")
    alt = plot.get("alt", title)

    return f"""
<section>
    <h2>{_safe(title)}</h2>
    <p class="section-intro">
        {_safe(intro)}
    </p>
    <div class="plot-card">
        <img src="{_safe(image_path)}" alt="{_safe(alt)}">
    </div>
</section>
"""


def _render_warnings(report_data):
    if not report_data.warnings:
        return ""

    items = "\n".join(
        f"<li>{_safe(warning)}</li>"
        for warning in report_data.warnings
    )

    return f"""
<section>
    <h2>Warnings</h2>
    <ul class="warnings">
        {items}
    </ul>
</section>
"""


def _render_css():
    return f"""
<style>
{render_base_css()}

.table-scroll {{
    overflow-x: auto;
}}

.wide-table th:not(:first-child),
.wide-table td:not(:first-child) {{
    text-align: right;
}}

.highlight-card.negative-risk .highlight-value {{
    color: #b00020;
}}

.historical-window-plot img {{
    width: 88%;
    max-width: 900px;
}}

.kv-table tr:not(.emphasis-row) th {{
    font-weight: normal;
}}

.interpretation-card {{
    margin-top: 16px;
}}

.historical-year-lists {{
    margin-top: 16px;
}}

.historical-year-lists td {{
    white-space: nowrap;
}}

@media screen and (max-width: 850px) {{
    .historical-year-lists, .highlight-grid {{
        grid-template-columns: 1fr;
    }}
}}

@media print {{
    .historical-year-lists .wide-table {{
        font-size: 11px;
    }}
    .historical-year-lists th, .historical-year-lists td {{
        padding: 5px 3px;
    }}
}}
</style>
"""

def _build_html_document(report_data):
    title = report_data.report_metadata.get(
        "Report Title",
        "Risk Analysis Report",
    )
    document_title = f"WARPSimLab {title}"

    return f"""<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>{_safe(document_title)}</title>
{_render_css()}
</head>
<body>
<main class="report-page">

{render_report_header(
    report_data,
    title=title,
    market_wording="simulated or historical market conditions",
)}

{_render_executive_summary(report_data)}
{_render_method_explanation(report_data)}
{_render_plot_assets(report_data)}
{_render_failure_statistics(report_data)}
{_render_historical_insights(report_data)}
{_render_monte_carlo_insights(report_data)}
{_render_percentile_table(report_data)}
{_render_warnings(report_data)}

{render_footer()}

</main>
</body>
</html>
"""


def _write_html(report_data, output_folder, safe_report_id):
    method = str(
        report_data.analysis_summary.get("Analysis Method", "risk")
    ).lower()

    if "historical" in method:
        prefix = "historical_window_risk"
    elif "monte" in method:
        prefix = "monte_carlo_risk"

    html_path = os.path.join(
        output_folder,
        f"{prefix}_{safe_report_id}.html",
    )

    html_text = _build_html_document(report_data)

    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html_text)

    return html_path


def _write_percentile_csv(report_data, output_folder, safe_report_id):
    rows = report_data.percentile_table or []

    if not rows:
        return None

    csv_path = os.path.join(
        output_folder,
        f"risk_percentiles_{safe_report_id}.csv",
    )

    headers = []
    for row in rows:
        for key in row.keys():
            if key not in headers:
                headers.append(key)

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=headers,
            extrasaction="ignore",
        )
        writer.writeheader()

        for row in rows:
            writer.writerow(row)

    return csv_path


def _write_failure_csv(report_data, output_folder, safe_report_id):
    stats = report_data.failure_statistics or {}

    if not stats:
        return None

    csv_path = os.path.join(
        output_folder,
        f"risk_failure_statistics_{safe_report_id}.csv",
    )

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Metric", "Value"])

        for key, value in stats.items():
            writer.writerow([key, value])

    return csv_path


def _write_summary_csv(report_data, output_folder, safe_report_id):
    summary = report_data.analysis_summary or {}

    if not summary:
        return None

    csv_path = os.path.join(
        output_folder,
        f"risk_summary_{safe_report_id}.csv",
    )

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Metric", "Value"])

        for key, value in summary.items():
            if isinstance(value, (dict, list)):
                continue
            writer.writerow([key, value])

    return csv_path


def _write_csv_outputs(report_data, output_folder, safe_report_id):
    paths = []

    for path in [
        _write_summary_csv(report_data, output_folder, safe_report_id),
        _write_failure_csv(report_data, output_folder, safe_report_id),
        _write_percentile_csv(report_data, output_folder, safe_report_id),
    ]:
        if path:
            paths.append(path)

    return paths


def generate_risk_report(report_data) -> ReportResult:
    output_folder = _get_output_folder()
    os.makedirs(output_folder, exist_ok=True)

    report_id = report_data.report_metadata.get(
        "Report ID",
        "risk_report",
    )
    safe_report_id = _safe_report_id(report_id)

    generate_html = _get_report_option(
        report_data.report_options,
        ["output", "generate_html"],
        True,
    )
    generate_csv = _get_report_option(
        report_data.report_options,
        ["output", "generate_csv"],
        True,
    )

    if not generate_html and not generate_csv:
        return ReportResult(
            success=False,
            output_folder=output_folder,
            warnings=list(report_data.warnings),
            errors=["No Risk Report output format was selected."],
        )

    html_path = None
    csv_paths = []

    try:
        if generate_html:
            html_path = _write_html(
                report_data,
                output_folder,
                safe_report_id,
            )

        if generate_csv:
            csv_paths = _write_csv_outputs(
                report_data,
                output_folder,
                safe_report_id,
            )

        open_report_in_browser = _get_report_option(
            report_data.report_options,
            ["output", "open_report_in_browser"],
            False,
        )

        if html_path and open_report_in_browser:
            open_html_report_in_browser(html_path)

        return ReportResult(
            success=True,
            report_path=html_path or (csv_paths[0] if csv_paths else None),
            output_folder=output_folder,
            warnings=list(report_data.warnings),
            errors=[],
        )

    except Exception as exc:
        return ReportResult(
            success=False,
            report_path=html_path,
            output_folder=output_folder,
            warnings=list(report_data.warnings),
            errors=[str(exc)],
        )