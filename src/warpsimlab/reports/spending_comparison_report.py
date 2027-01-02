# spending_comparison_report.py

import os

from src.warpsimlab.reports.report_data import (
    ReportResult,
    SpendingComparisonReportData,
)

from src.warpsimlab.reports.report_common import (
    safe as _safe,
    get_report_output_folder,
    safe_report_id,
    render_report_header,
    render_footer,
    render_base_css,
    open_html_report_in_browser,
    COMPARISON_SAMPLE_NOTE,
)


def _fmt_currency(value):
    if value is None:
        return "N/A"

    value = float(value)

    if value < 0:
        return f"-${abs(value):,.0f}"

    return f"${value:,.0f}"


def _fmt_percent(value):
    if value is None:
        return "N/A"

    return f"{float(value):.0f}%"


def _fmt_spending_percent(value):
    if value is None:
        return "N/A"

    value = float(value)

    if value.is_integer():
        return f"{int(value)}%"

    return f"{value:g}%"


def _find_baseline_case(report_data):
    baseline_percentage = float(
        report_data.baseline_percentage
    )

    for case in report_data.comparison_cases:
        if float(case.get("spending_percentage", 0.0)) == baseline_percentage:
            return case

    return None


def _render_highlights(report_data):
    cases = sorted(report_data.comparison_cases, key=lambda case: case["spending_percentage"])
    baseline = _find_baseline_case(report_data)
    if baseline is None:
        return ""

    # At either end of the range, use the two nearest alternatives on the same side.
    start = cases.index(baseline) - 1
    if start + 3 > len(cases):
        start = len(cases) - 3
    if start < 0:
        start = 0

    rows = []
    for case in cases[start:start + 3]:
        depletion = case.get(
            "depletion",
            {},
        )

        ending_portfolio = case.get(
            "deterministic_ending_portfolio"
        )

        if float(ending_portfolio or 0.0) <= 0.0:
            ending_class = "ending-portfolio-zero"
        else:
            ending_class = ""

        first_year_expenses = case.get(
            "deterministic_first_year_expenses"
        )

        spending_label = _fmt_spending_percent(
            case.get("spending_percentage")
        )

        row_class = "highlight-grid spending-highlight-row"
        if case.get("is_current_spending", False):
            row_class += " baseline-row"
            spending_label += " - Current Spending"

        rows.append(
            f"""
            <div class="{row_class}">

                <div class="highlight-card">
                    <div class="highlight-label">
                        {_safe(spending_label)}
                    </div>
                    <div class="highlight-value">
                        {_safe(_fmt_currency(
                            first_year_expenses
                        ))}
                    </div>
                    <div class="highlight-note">
                        First-Year Spending
                    </div>
                </div>

                <div class="highlight-card">
                    <div class="highlight-label">
                        Ending Portfolio
                    </div>
                    <div class="highlight-value {ending_class}">
                        {_safe(_fmt_currency(
                            ending_portfolio
                        ))}
                    </div>
                </div>

                <div class="highlight-card">
                    <div class="highlight-label">
                        Scenarios That Depleted Portfolio
                    </div>
                    <div class="highlight-value">
                        {_safe(_fmt_percent(
                            depletion.get(
                                "depletion_percent"
                            )
                        ))}
                    </div>
                </div>

            </div>
            """
        )

    if not rows:
        return ""

    return f"""
<section>
    <h2>Spending Highlights</h2>

    {''.join(rows)}

</section>
"""


def _baseline_row_class(case, baseline_percentage):
    if (
        float(case.get("spending_percentage", 0.0))
        == float(baseline_percentage)
    ):
        return " class='baseline-row'"

    return ""


def _render_portfolio_durability(report_data):
    rows = []

    baseline = _find_baseline_case(report_data)

    baseline_first_year_spending = None

    if baseline is not None:
        baseline_first_year_spending = baseline.get(
            "deterministic_first_year_expenses"
        )

    for case in report_data.comparison_cases:
        depletion = case.get(
            "depletion",
            {},
        )

        row_class = _baseline_row_class(
            case,
            report_data.baseline_percentage,
        )

        spending_text = _fmt_spending_percent(
            case.get("spending_percentage")
        )

        if case.get("is_current_spending", False):
            spending_text += " - Current Spending"

        first_year_spending = case.get(
            "deterministic_first_year_expenses"
        )

        spending_delta = None

        if (
            first_year_spending is not None
            and baseline_first_year_spending is not None
        ):
            spending_delta = (
                float(first_year_spending)
                - float(baseline_first_year_spending)
            )

        delta_text = _fmt_currency(spending_delta)
        if spending_delta is not None and spending_delta > 0.0:
            delta_text = "+" + delta_text

        rows.append(
            f"""
            <tr{row_class}>
                <td>{_safe(spending_text)}</td>
                <td>{_safe(_fmt_currency(first_year_spending))}</td>
                <td>{_safe(delta_text)}</td>
                <td>{_safe(_fmt_percent(
                    depletion.get(
                        "depletion_percent"
                    )
                ))}</td>
            </tr>
            """
        )

    return f"""
<section>
    <h2>Spending and Portfolio Health</h2>

    <p class="section-intro">
        This table compares modeled first-year spending and how often
        Monte Carlo scenarios depleted the portfolio at each spending level.
        Lower depletion percentages are better. The 100% row represents
        current modeled household spending.
    </p>

    <table class="wide-table comparison-table">
        <thead>
            <tr>
                <th>Spending Level</th>
                <th>First-Year Spending</th>
                <th>Change from Current Spending</th>
                <th>Scenarios That Depleted Portfolio</th>
            </tr>
        </thead>
        <tbody>
            {''.join(rows)}
        </tbody>
    </table>
</section>
"""


def _render_portfolio_outcomes(report_data):
    rows = []

    def outcome_cell(value):
        cell_class = "ending-portfolio-zero" if float(value or 0.0) <= 0.0 else ""
        return f'<td class="{cell_class}">{_safe(_fmt_currency(value))}</td>'

    for case in report_data.comparison_cases:
        outcomes = case.get(
            "ending_portfolio",
            {},
        )

        row_class = _baseline_row_class(
            case,
            report_data.baseline_percentage,
        )

        spending_text = _fmt_spending_percent(
            case.get("spending_percentage")
        )

        if case.get("is_current_spending", False):
            spending_text += " - Current"

        rows.append(
            f"""
            <tr{row_class}>
                <td>{_safe(spending_text)}</td>
                {outcome_cell(outcomes.get("minimum"))}
                {outcome_cell(outcomes.get("10th_percentile"))}
                {outcome_cell(outcomes.get("25th_percentile"))}
                {outcome_cell(outcomes.get("median"))}
                {outcome_cell(outcomes.get("75th_percentile"))}
                {outcome_cell(outcomes.get("90th_percentile"))}
                {outcome_cell(outcomes.get("maximum"))}
            </tr>
            """
        )

    return f"""
<section>
    <h2>Portfolio Risk by Spending Level</h2>

    <p class="section-intro">
        These results show how different spending levels affect the range of
        possible ending portfolio values. Lower-percentile results represent
        less favorable market conditions, while higher-percentile results
        represent more favorable conditions. The table
        shows how spending levels depend on market performance
        and how much financial cushion remains for down markets.
    </p>

    <div class="table-scroll">
        <table class="wide-table comparison-table outcome-table">
            <thead>
                <tr>
                    <th rowspan="2">Spending</th>
                    <th colspan="3" class="market-left">Less Favorable Market</th>
                    <th>Median</th>
                    <th colspan="3">More Favorable Market</th>
                </tr>
                <tr>
                    <th>Lowest</th>
                    <th>10th Percentile</th>
                    <th>25th Percentile</th>
                    <th></th>
                    <th>75th Percentile</th>
                    <th>90th Percentile</th>
                    <th>Highest</th>
                </tr>
            </thead>
            <tbody>
                {''.join(rows)}
            </tbody>
        </table>
    </div>
</section>
"""


def _render_financial_effects(report_data):
    include_gap = any(case["deterministic_lifetime_funding_gap"] > 0.0 for case in report_data.comparison_cases)
    rows = []

    for case in report_data.comparison_cases:
        row_class = _baseline_row_class(
            case,
            report_data.baseline_percentage,
        )

        spending_text = _fmt_spending_percent(
            case.get("spending_percentage")
        )

        if case.get("is_current_spending", False):
            spending_text += " - Current"

        expenses = case.get(
            "deterministic_lifetime_expenses"
        )

        taxes = case.get(
            "deterministic_lifetime_taxes"
        )

        cash_flow_shortfall = case.get(
            "deterministic_lifetime_cash_flow_shortfall"
        )

        gap_cell = ""
        if include_gap:
            funding_gap = case["deterministic_lifetime_funding_gap"]
            gap_class = ""
            if funding_gap > 0.0:
                gap_class = "funding-gap"
            gap_cell = f'<td class="{gap_class}">{_safe(_fmt_currency(funding_gap))}</td>'

        rows.append(
            f"""
            <tr{row_class}>
                <td>{_safe(spending_text)}</td>
                <td>{_safe(_fmt_currency(
                    expenses
                ))}</td>
                <td>{_safe(_fmt_currency(
                    taxes
                ))}</td>
                <td>{_safe(_fmt_currency(
                    cash_flow_shortfall
                ))}</td>
                {gap_cell}
            </tr>
            """
        )

    gap_header = ""
    if include_gap:
        gap_header = "<th>Lifetime Funding Gap</th>"

    return f"""
<section>
    <h2>Lifetime Financial Effects</h2>

    <p class="section-intro">
        These results show the lifetime financial effects of each spending level using steady annual
        investment returns except during any selected market downturn.
        Cash from Portfolio represents additional withdrawals needed to cover expenses and taxes
        after other available cash sources are applied. Lifetime Funding Gap represents expenses
        and taxes that could not be paid even after exhausting available portfolio assets.
        {_safe(report_data.report_metadata.get("Sequence Risk Note", ""))}
    </p>

    <table class="wide-table comparison-table lifetime-effects-table">
        <thead>
            <tr>
                <th>Spending Level</th>
                <th>Household Expenses</th>
                <th>Taxes</th>
                <th>Cash from Portfolio</th>
                {gap_header}
            </tr>
        </thead>
        <tbody>
            {''.join(rows)}
        </tbody>
    </table>
</section>
"""


def _render_method_note(report_data):
    return f"""
<section>
    <h2>Comparison Method</h2>
    <p class="section-intro">{COMPARISON_SAMPLE_NOTE}</p>

    <p class="section-intro">
        Each spending case uses the same household and market assumptions.
        Only the modeled household spending level is changed.
        Deterministic projections are used to calculate household expenses,
        taxes and other financial quantities.
    </p>

    <p class="section-intro">
        Portfolio depletion risk and ending portfolio distributions are
        evaluated using Monte Carlo simulations.
    </p>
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


def generate_spending_comparison_report(
    report_data: SpendingComparisonReportData,
) -> ReportResult:
    output_folder = get_report_output_folder()
    os.makedirs(output_folder, exist_ok=True)

    report_id = report_data.report_metadata.get(
        "Report ID",
        "spending_comparison",
    )

    safe_id = safe_report_id(report_id)

    report_path = os.path.join(
        output_folder,
        f"spending_comparison_{safe_id}.html",
    )

    html_text = f"""<!doctype html>
<html>
<head>
    <meta charset="utf-8">
    <title>WARPSimLab Spending Comparison Report</title>

    <style>

    {render_base_css()}

    .comparison-table th:not(:first-child),
    .comparison-table td:not(:first-child) {{
        text-align: right;
    }}

    .baseline-row .highlight-card {{
        background: #eef6ee;
    }}

    .baseline-row td {{
        font-weight: bold;
        background: #eef6ee;
    }}

    .ending-portfolio-zero {{
        color: #b00020;
    }}

    .funding-gap {{
        color: #b00020;
    }}

    .highlight-note {{
        margin-top: 4px;
        color: #666;
        font-size: 13px;
    }}

    .baseline-row td:first-child {{
        border-left: 4px solid #2e7d32;
    }}

    .outcome-table {{
        font-size: 12px;
    }}

    .outcome-table th,
    .outcome-table td {{
        white-space: nowrap;
    }}

    .lifetime-effects-table {{
        table-layout: fixed;
    }}

    .lifetime-effects-table thead th {{
        height: 54px;
        white-space: normal;
        line-height: 1.25;
        vertical-align: middle;
    }}

    .market-left {{
        text-align: left !important;
    }}

    .table-scroll {{
        overflow-x: auto;
    }}

    </style>
</head>

<body>
    <main class="report-page">

        {render_report_header(
            report_data,
            title="Spending Comparison Report",
            market_wording="simulated market conditions",
        )}

        {_render_highlights(report_data)}

        {_render_portfolio_durability(report_data)}

        {_render_portfolio_outcomes(report_data)}

        {_render_financial_effects(report_data)}

        {_render_method_note(report_data)}

        {_render_warnings(report_data)}

        {render_footer()}

    </main>
</body>
</html>
"""

    try:
        with open(
            report_path,
            "w",
            encoding="utf-8",
        ) as f:
            f.write(html_text)

        output_options = report_data.report_options.get(
            "output",
            {},
        )

        if output_options.get(
            "open_report_in_browser",
            False,
        ):
            open_html_report_in_browser(
                report_path
            )

        return ReportResult(
            success=True,
            report_path=report_path,
            output_folder=output_folder,
            warnings=list(report_data.warnings),
            errors=[],
        )

    except Exception as exc:
        return ReportResult(
            success=False,
            report_path=None,
            output_folder=output_folder,
            warnings=list(report_data.warnings),
            errors=[str(exc)],
        )