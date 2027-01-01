# asset_allocation_comparison_report.py

import os

from src.warpsimlab.reports.report_data import (
    AssetAllocationComparisonReportData,
    ReportResult,
)

from src.warpsimlab.reports.report_common import (
    safe as _safe,
    get_report_output_folder,
    safe_report_id,
    relative_asset_path,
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


def _fmt_allocation_percent(value):
    if value is None:
        return "N/A"

    value = float(value)

    value = round(value, 1)
    if value.is_integer():
        return f"{int(value)}%"

    return f"{value:.1f}%"


def _find_current_case(report_data):
    for case in report_data.comparison_cases:
        if case.get(
            "is_current_allocation",
            False,
        ):
            return case

    return None


def _find_equity_case(
    report_data,
    equity_percentage,
):
    target = float(equity_percentage)

    for case in report_data.comparison_cases:
        if abs(
            float(
                case.get(
                    "equity_percentage",
                    0.0,
                )
            )
            - target
        ) < 1e-6:
            return case

    return None


def _table_cases(report_data):
    return [
        case
        for case in report_data.comparison_cases
        if not case.get(
            "highlight_only",
            False,
        )
    ]


def _current_row_class(case):
    if case.get(
        "is_current_allocation",
        False,
    ):
        return " class='baseline-row'"

    return ""


def _allocation_label(case):
    equity = _fmt_allocation_percent(
        case.get("equity_percentage")
    )

    if case.get(
        "is_current_allocation",
        False,
    ):
        return f"{equity} - Current"

    return equity


def _render_current_allocation_highlights(report_data):
    current = _find_current_case(report_data)
    if current is None:
        return ""

    equity = current["equity_percentage"]
    targets = (max(0.0, equity - 20.0), equity, min(100.0, equity + 20.0))
    rows = []
    for target in targets:
        case = _find_equity_case(report_data, target)
        if case is None:
            continue

        grid_class = "highlight-grid"
        label = _fmt_allocation_percent(case["equity_percentage"]) + " Equity"
        if case["is_current_allocation"]:
            label += " - Current"
            grid_class += " current-allocation"

        bonds = _fmt_allocation_percent(case["bond_percentage"])
        cash = _fmt_allocation_percent(case["cash_percentage"])
        ending = case["deterministic_ending_portfolio"]
        ending_class = "ending-portfolio-zero" if ending is not None and ending <= 0 else ""
        rate = _fmt_percent(case["depletion"]["depletion_percent"])

        rows.append(f"""
        <div class="{grid_class}">
            <div class="highlight-card">
                <div class="highlight-label">{_safe(label)}</div>
                <div class="highlight-value allocation-components">{bonds} Bonds / {cash} Cash</div>
            </div>
            <div class="highlight-card">
                <div class="highlight-label">Ending Portfolio</div>
                <div class="highlight-value {ending_class}">{_fmt_currency(ending)}</div>
            </div>
            <div class="highlight-card">
                <div class="highlight-label">Scenarios That Depleted Portfolio</div>
                <div class="highlight-value">{rate}</div>
            </div>
        </div>
        """)

    return f"""
<section>
    <h2>Allocation Highlights</h2>
    <p class="section-intro">
        How does changing the mix of stocks, bonds and cash affect portfolio growth and the risk of
        running out of money? Compare your current allocation with up to 20 percentage points
        less or more in stocks.
    </p>
    {''.join(rows)}
    <p class="section-intro allocation-note">
        The ending portfolio assumes a steady annual return for each asset class.
        The percentage shows how often the portfolio ran out of money in Monte Carlo simulations.
    </p>
</section>
"""


def _render_portfolio_durability(
    report_data,
):
    rows = []

    for case in _table_cases(report_data):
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

        rows.append(
            f"""
            <tr{_current_row_class(case)}>
                <td>{_safe(_allocation_label(case))}</td>
                <td>{_safe(_fmt_allocation_percent(
                    case.get("bond_percentage")
                ))}</td>
                <td>{_safe(_fmt_allocation_percent(
                    case.get("cash_percentage")
                ))}</td>
                <td>{_safe(_fmt_percent(
                    depletion.get(
                        "depletion_percent"
                    )
                ))}</td>

                <td class="{ending_class}">
                    {_safe(_fmt_currency(ending_portfolio))}
                </td>
            </tr>
            """
        )

    return f"""
<section class="allocation-results">
    <h2>Portfolio Results by Allocation</h2>

    <p class="section-intro">
        The Current row shows your starting allocation. The other rows show your selected
        alternatives. Each one keeps the same starting portfolio value and household assumptions.
    </p>

    <table class="wide-table comparison-table allocation-results-table">
        <thead>
            <tr>
                <th>Equity Allocation</th>
                <th>Bonds</th>
                <th>Cash</th>
                <th>Scenarios That Depleted Portfolio</th>
                <th>Ending Portfolio</th>
            </tr>
        </thead>
        <tbody>
            {''.join(rows)}
        </tbody>
    </table>
</section>
"""


def _render_portfolio_outcomes(
    report_data,
):
    rows = []

    def outcome_cell(value):
        cell_class = "ending-portfolio-zero" if float(value or 0.0) <= 0.0 else ""
        return f'<td class="{cell_class}">{_safe(_fmt_currency(value))}</td>'

    for case in _table_cases(report_data):
        outcomes = case.get(
            "ending_portfolio",
            {},
        )

        rows.append(
            f"""
            <tr{_current_row_class(case)}>
                <td>{_safe(_allocation_label(case))}</td>
                {outcome_cell(outcomes.get("10th_percentile"))}
                {outcome_cell(outcomes.get("25th_percentile"))}
                {outcome_cell(outcomes.get("median"))}
                {outcome_cell(outcomes.get("75th_percentile"))}
                {outcome_cell(outcomes.get("90th_percentile"))}
            </tr>
            """
        )

    return f"""
<section>
    <h2>Portfolio Risk by Allocation</h2>

    <p class="section-intro">
        Each row shows ending portfolio values across Monte Carlo simulations. The median is the
        middle outcome. The 10th and 90th percentiles mark the lower and upper ends of the middle
        80% of outcomes for that allocation.
    </p>

    <div class="table-scroll">
        <table class="wide-table comparison-table outcome-table">
            <thead>
                <tr>
                    <th rowspan="2">Equity Allocation</th>
                    <th colspan="2" class="market-left">Less Favorable Market</th>
                    <th rowspan="2">Median</th>
                    <th colspan="2">More Favorable Market</th>
                </tr>
                <tr>
                    <th>10th Percentile</th>
                    <th>25th Percentile</th>
                    <th>75th Percentile</th>
                    <th>90th Percentile</th>
                </tr>
            </thead>
            <tbody>
                {''.join(rows)}
            </tbody>
        </table>
    </div>
</section>
"""


def format_current_plot(ax):
    """Keep the legend on the large chart. The report supplies the title."""
    ax.set_title("")
    legend = ax.get_legend()
    if legend is not None:
        for text in legend.get_texts():
            text.set_fontsize(12)
    ax.tick_params(labelsize=14)
    ax.xaxis.label.set_size(14)
    ax.yaxis.label.set_size(14)
    ax.figure.subplots_adjust(left=0.17, right=0.975, bottom=0.12, top=0.97)


def format_alternative_plot(ax):
    """Use the same data limits with larger text for the half-width charts."""
    ax.set_title("")
    legend = ax.get_legend()
    if legend is not None:
        legend.remove()
    ax.tick_params(labelsize=20)
    ax.xaxis.label.set_size(22)
    ax.yaxis.label.set_size(22)
    ax.figure.subplots_adjust(left=0.245, right=0.965, bottom=0.16, top=0.96)


def _render_allocation_risk_visualization(
    report_data,
    output_folder,
):
    plot_assets = report_data.plot_assets

    current = plot_assets.get("current")
    minus_20 = plot_assets.get("minus_20")
    plus_20 = plot_assets.get("plus_20")

    if (
        current is None
        or minus_20 is None
        or plus_20 is None
    ):
        return ""

    def image_src(asset):
        path = relative_asset_path(
            asset["path"],
            output_folder,
        )

        return path.replace(
            os.sep,
            "/",
        )

    current_src = image_src(current)
    minus_20_src = image_src(minus_20)
    plus_20_src = image_src(plus_20)

    current_equity = _fmt_allocation_percent(
        current["equity_percentage"]
    )

    minus_20_equity = _fmt_allocation_percent(
        minus_20["equity_percentage"]
    )

    plus_20_equity = _fmt_allocation_percent(
        plus_20["equity_percentage"]
    )

    return f"""
<section class="allocation-risk">
    <h2>Monte Carlo Portfolio Projections by Allocation</h2>

    <p class="section-intro">
        All three charts use the same scales and color bands. The dark line shows the median
        portfolio value each year. The legend in the top chart applies to all three allocations.
    </p>

    <div class="allocation-risk-primary">
        <div class="allocation-risk-heading">Current Allocation - {_safe(current_equity)} Equity</div>
        <img src="{_safe(current_src)}" alt="Current Monte Carlo projection at {_safe(current_equity)} equity">
    </div>

    <div class="allocation-risk-comparisons">
        <div class="allocation-risk-secondary">
            <div class="allocation-risk-heading">{_safe(minus_20_equity)} Equity</div>
            <img src="{_safe(minus_20_src)}" alt="Monte Carlo projection at {_safe(minus_20_equity)} equity">
        </div>

        <div class="allocation-risk-secondary">
            <div class="allocation-risk-heading">{_safe(plus_20_equity)} Equity</div>
            <img src="{_safe(plus_20_src)}" alt="Monte Carlo projection at {_safe(plus_20_equity)} equity">
        </div>
    </div>
</section>
"""


def _render_market_assumptions(metadata):
    statistics = metadata.get("Market Statistics")
    if not statistics:
        return ""

    adjustments = metadata["Market Adjustments"]
    rows = []
    periods = []
    changes = []
    for key, label in (("equities", "Stocks"), ("bonds", "Bonds"), ("cash", "Cash")):
        series = statistics[key]
        periods.append((series["first_year"], series["last_year"], series["observations"]))
        if adjustments[key]:
            changes.append(f"{label} {adjustments[key]:+.2f}")
        rows.append(f"""
            <tr>
                <td>{label}</td>
                <td>{series["arithmetic_mean"]:.2f}%</td>
                <td>{series["geometric_mean"]:.2f}%</td>
                <td>{series["standard_deviation"]:.2f}%</td>
            </tr>""")

    inflation = statistics["inflation"]["geometric_mean"] + 100.0 * metadata["Inflation Delta"]
    inflation_change = adjustments["inflation"] + 100.0 * metadata["Inflation Delta"]
    if inflation_change:
        changes.append(f"Inflation {inflation_change:+.2f}")
    series = statistics["inflation"]
    periods.append((series["first_year"], series["last_year"], series["observations"]))

    first, last, count = periods[0]
    coverage = f"Historical data from {first} to {last} ({count} annual observations)."
    if len(set(periods)) > 1:
        spans = []
        for label, (first, last, count) in zip(("Stocks", "Bonds", "Cash", "Inflation"), periods):
            spans.append(f"{label} {first}-{last} ({count} observations)")
        coverage = ". ".join(spans) + "."

    adjustment_note = ""
    if changes:
        adjustment_note = f"<p>The following adjustments are included (percentage points) &mdash; {', '.join(changes)}.</p>"

    return f"""
    <h3>Market Assumptions</h3>
    <p>{coverage}</p>
    {adjustment_note}
    <table class="wide-table comparison-table">
        <thead><tr><th>Asset</th><th>Arithmetic Mean</th><th>Geometric Mean</th>
            <th>Standard Deviation</th></tr></thead>
        <tbody>{''.join(rows)}</tbody>
    </table>
    <p>Monte Carlo simulations use arithmetic means and standard deviations to generate annual
    returns. For the ending portfolio, the model uses each asset class's geometric
    mean as its return every year. Both calculations assume annual inflation of {inflation:.2f}%.</p>
    """


def _render_method_note(report_data):
    metadata = report_data.report_metadata
    settings = ""
    if "Annual Rebalancing" in metadata:
        if metadata["Annual Rebalancing"]:
            rebalance = "Annual rebalancing restores the starting investment mix within each account."
        else:
            rebalance = "Annual rebalancing is off. The investment mix can change over time."
        fees = "Fund expenses are disabled."
        if metadata["Fund Expenses Enabled"]:
            fees = f'The annual fund expense rate is {metadata["Fund Expense Rate"]:.2%}.'
        settings = f'<p>{_safe(metadata["Spending Mode"])}. {rebalance} {fees}</p>'

    return f"""
<section class="allocation-method">
    <h2>Comparison Method</h2>
    <p>Each allocation uses the same household, tax and market assumptions. The comparison includes
    pre-tax, taxable, Roth and HSA accounts. It excludes real estate.</p>
    <p>For each alternative, the model shifts investments within accounts while preserving each
    account's starting balance. It divides the amount outside stocks between bonds and cash
    in the same proportions as your current holdings.</p>
    {settings}
    {_render_market_assumptions(metadata)}
    <h3>Monte Carlo Simulations</h3>
    <p>{COMPARISON_SAMPLE_NOTE}</p>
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


def generate_asset_allocation_comparison_report(
    report_data: AssetAllocationComparisonReportData,
) -> ReportResult:
    output_folder = get_report_output_folder()

    os.makedirs(
        output_folder,
        exist_ok=True,
    )

    report_id = (
        report_data.report_metadata.get(
            "Report ID",
            "asset_allocation_comparison",
        )
    )

    safe_id = safe_report_id(
        report_id
    )

    report_path = os.path.join(
        output_folder,
        (
            "asset_allocation_comparison_"
            f"{safe_id}.html"
        ),
    )

    html_text = f"""<!doctype html>
<html>
<head>
    <meta charset="utf-8">

    <title>
        WARPSimLab Asset Allocation Comparison Report
    </title>

    <style>

    {render_base_css()}

    .comparison-table th:not(:first-child),
    .comparison-table td:not(:first-child) {{
        text-align: right;
    }}

    .baseline-row td {{
        font-weight: bold;
        background: #eef6ee;
    }}

    .baseline-row td:first-child {{
        border-left: 4px solid #2e7d32;
    }}

    .current-allocation .highlight-card {{
        background: #eef6ee;
    }}

    .allocation-note {{
        margin-top: 24px;
    }}

    .allocation-method h3 {{
        margin-top: 24px;
    }}

    .allocation-method p {{
        margin: 10px 0;
    }}

    .highlight-card {{
        display: flex;
        flex-direction: column;
        justify-content: space-between;
    }}

    .allocation-components {{
        font-size: 16px;
    }}

    .outcome-table {{
        font-size: 12px;
    }}

    .outcome-table th,
    .outcome-table td {{
        white-space: nowrap;
    }}

    .allocation-results-table {{
        table-layout: fixed;
    }}

    .allocation-results-table thead th {{
        height: 54px;
        white-space: normal;
        line-height: 1.25;
        vertical-align: middle;
    }}

    .table-scroll {{
        overflow-x: auto;
    }}

    .allocation-risk {{
        margin-top: 34px;
    }}

    .allocation-risk-primary,
    .allocation-risk-secondary {{
        border: 1px solid #ccc;
        background: #fafafa;
        border-radius: 6px;
        padding: 14px;
    }}

    .allocation-risk-primary {{
        margin-top: 14px;
    }}

    .allocation-risk-primary img {{
        display: block;
        width: 88%;
        height: auto;
        margin: 10px auto 0 auto;
    }}

    .allocation-risk-comparisons {{
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 16px;
        margin-top: 16px;
    }}

    .allocation-risk-secondary img {{
        display: block;
        width: 100%;
        height: auto;
        margin: 10px auto 0 auto;
    }}

    .allocation-risk-heading {{
        font-size: 16px;
        font-weight: bold;
        color: #333;
        text-align: center;
    }}

    .ending-portfolio-zero {{
        color: #b00020;
    }}

    .outcome-table thead tr:first-child th {{
        vertical-align: middle;
    }}

    .outcome-table thead tr:first-child th[colspan] {{
        text-align: center;
    }}

    .outcome-table thead tr:nth-child(2) th {{
        text-align: right;
    }}

    @media print {{
        .current-allocation .highlight-card, .baseline-row td {{
            print-color-adjust: exact;
            -webkit-print-color-adjust: exact;
        }}

        .allocation-risk, .allocation-method, .allocation-results {{
            break-before: page;
        }}

        .allocation-risk-primary img {{
            max-height: 39vh;
            object-fit: contain;
        }}

        .allocation-risk-secondary img {{
            max-height: 23vh;
            object-fit: contain;
        }}

        .allocation-risk-primary,
        .allocation-risk-secondary {{
            page-break-inside: avoid;
            break-inside: avoid;
        }}

        .allocation-risk-comparisons {{
            grid-template-columns: repeat(2, minmax(0, 1fr));
        }}
    }}

    </style>
</head>

<body>
    <main class="report-page">

        {render_report_header(report_data, title="Asset Allocation Comparison Report")}

        {_render_current_allocation_highlights(
            report_data
        )}

        {_render_portfolio_durability(
            report_data
        )}

        {_render_portfolio_outcomes(
            report_data
        )}

        {_render_allocation_risk_visualization(
            report_data,
            output_folder,
        )}

        {_render_method_note(
            report_data
        )}

        {_render_warnings(
            report_data
        )}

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

        output_options = (
            report_data.report_options.get(
                "output",
                {},
            )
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
            warnings=list(
                report_data.warnings
            ),
            errors=[],
        )

    except Exception as exc:
        return ReportResult(
            success=False,
            report_path=None,
            output_folder=output_folder,
            warnings=list(
                report_data.warnings
            ),
            errors=[str(exc)],
        )