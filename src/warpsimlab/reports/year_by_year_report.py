# year_by_year_report.py

import csv
import os

from src.warpsimlab.reports.report_data import ReportResult, YearByYearReportData
from src.warpsimlab.reports.report_common import (
    safe as _safe,
    get_report_output_folder as _get_output_folder,
    safe_report_id as _safe_report_id,
    render_report_header,
    render_footer,
    render_base_css,
    open_html_report_in_browser,
)

CSV_HEADER_LABELS = {"Age 1": "Your Age", "Age 2": "Spouse's Age"}

COMPACT_COLUMNS = [
    "Year",
    "Age",
    "Age 1",
    "Age 2",
    "Gross Income",
    "Taxes",
    "Household Expenses",
    "Cash from Portfolio",
    "Cash from Assets",
    "Net Cash Flow",
    "Total Portfolio",
    "Total Assets",
]

DETAILED_INCOME_COLUMNS = [
    "Year",
    "Age",
    "Age 1",
    "Age 2",
    "Life Event",

    "Gross Wages",
    "Social Security",
    "Pensions and Annuities",
    "Special Income",
    "Gross Income",

    "Required RMD",
    "QCD",
    "Taxable RMD",

    "Bond Interest",
    "Cash Interest",
    "Qualified Equity Distribution",

    "Filing Status",
    "MAGI",
    "Tax Bracket",
]


DETAILED_CASH_FLOW_COLUMNS = [
    "Year",
    "Age",
    "Age 1",
    "Age 2",
    "Scheduled Withdrawal",

    "Gross Income",
    "Employee 401(k) / IRA",
    "Employee HSA Contribution",
    "RMDs",
    "Taxes",
    "Net Household Income",

    "HSA Payments",
    "Other Cash from Portfolio",
    "Other Cash from Assets",

    "Roth IRA Contributions",
    "Workplace Roth Contributions",
    "Medicare Cost",
    "IRMAA",

    "Household Expenses",
    "Net Cash Flow",
    "Returned to Savings",
    "Funding Gap",
]


DETAILED_PORTFOLIO_COLUMNS = [
    "Year",
    "Age",
    "Age 1",
    "Age 2",

    "Gains/Losses",
    "Fund Expenses",
    "Deposits",
    "Withdrawals",

    "Pre-Tax Equity",
    "Pre-Tax Bonds",
    "Pre-Tax Cash",
    "Pre-Tax Assets",

    "Post-Tax Equity",
    "Post-Tax Bonds",
    "Post-Tax Cash",
    "Post-Tax Assets",

    "Roth Equity",
    "Roth Bonds",
    "Roth Cash",
    "Roth Assets",

    "HSA Equity",
    "HSA Bonds",
    "HSA Cash",
    "HSA Assets",

    "Real Estate",
    "Total Portfolio",
    "Total Assets",
]

DETAILED_COLUMNS = DETAILED_INCOME_COLUMNS + [
    column for column in DETAILED_CASH_FLOW_COLUMNS
    if column not in {"Year", "Age", "Age 1", "Age 2", "Gross Income"}
] + [
    column for column in DETAILED_PORTFOLIO_COLUMNS
    if column not in {"Year", "Age", "Age 1", "Age 2"}
]

YEAR_KEYS = {"Year"}
AGE_KEYS = {"Age", "Age 1", "Age 2"}


def _fmt_value(value, key=None):
    if value is None:
        return ""

    if key == "Tax Bracket":
        return f"{float(value) * 100:.0f}%"

    if key in YEAR_KEYS or key in AGE_KEYS:
        try:
            return str(int(value))
        except (TypeError, ValueError):
            return str(value)

    if isinstance(value, bool):
        return "Yes" if value else "No"

    if isinstance(value, int):
        return f"{value:,}"

    if isinstance(value, float):
        if value < 0:
            return f"-${abs(value):,.0f}"
        return f"${value:,.0f}"

    return str(value)


def _selected_columns(report_data):
    detail = report_data.report_options.get("table_detail", "Compact")

    if detail == "Detailed":
        candidates = DETAILED_COLUMNS
    else:
        candidates = COMPACT_COLUMNS

    available = set()
    for row in report_data.year_rows:
        available.update(row.keys())

    return [column for column in candidates if column in available]


def _calculate_summary_statistics(report_data):
    rows = report_data.year_rows

    if not rows:
        return {}

    def total(column):
        return sum(
            float(row.get(column, 0.0) or 0.0)
            for row in rows
        )

    def maximum(column):
        return max(
            float(row.get(column, 0.0) or 0.0)
            for row in rows
        )

    last = rows[-1]

    stats = {
        "Years Simulated": report_data.report_options["_years_simulated"],
        "Total Gross Income": total("Gross Income"),
        "Total Taxes Paid": total("Taxes"),
        "Total Household Expenses": total("Household Expenses"),
        "Lifetime Funding Gap": total("Funding Gap"),
    }

    cash_source = "Cash from Portfolio"
    if "Cash from Assets" in rows[0]:
        cash_source = "Cash from Assets"

    stats[f"Total {cash_source}"] = total(cash_source)
    stats[f"Largest Annual {cash_source}"] = maximum(cash_source)

    stats["Ending Portfolio"] = last.get("Total Portfolio", 0.0)
    stats["Ending Total Assets"] = last.get("Total Assets", 0.0)

    return stats


def _render_summary_statistics(report_data):
    stats = _calculate_summary_statistics(report_data)

    if not stats:
        return ""

    items = list(stats.items())

    left_items = items[:4]
    right_items = items[4:]

    def build_side(side_items):
        rows = []

        for label, value in side_items:

            if isinstance(value, (int, float)):
                if label == "Years Simulated":
                    formatted = f"{int(value)}"
                else:
                    formatted = _fmt_value(value)
            else:
                formatted = str(value)

            value_class = "summary-value"
            if label == "Ending Portfolio" and value == 0:
                value_class += " negative"
            elif label == "Lifetime Funding Gap" and value > 0:
                value_class += " negative"

            rows.append(f"""
<tr>
    <td class="summary-label">{_safe(label)}</td>
    <td class="{value_class}">{_safe(formatted)}</td>
</tr>
""")

        return f"""
<table class="summary-table">
<tbody>
{''.join(rows)}
</tbody>
</table>
"""

    return f"""
<section>

<h2>Summary Statistics</h2>

<div class="summary-grid">

{build_side(left_items)}

{build_side(right_items)}

</div>

</section>
"""


def _render_year_table(report_data):
    detail = report_data.report_options.get("table_detail", "Compact")
    insert_breaks = report_data.report_options.get(
        "insert_5_year_breaks",
        True,
    )

    header_labels = {
        "Age 1": "Your<br>Age",
        "Age 2": "Spouse's<br>Age",
        "Life Event": "Life<br>Event",
        "Filing Status": "Filing<br>Status",
        "Tax Bracket": "Tax<br>Bracket",

        "Gross Wages": "Gross<br>Wages",
        "Social Security": "Social<br>Security",
        "Pensions and Annuities": "Pensions<br>and<br>Annuities",
        "Special Income": "Special<br>Income",
        "Gross Income": "Gross<br>Income",

        "Required RMD": "Required<br>RMD",
        "Taxable RMD": "Taxable<br>RMD",
        "Bond Interest": "Bond<br>Interest",
        "Cash Interest": "Cash<br>Interest",
        "Qualified Equity Distribution": "Qualified<br>Equity<br>Distribution",

        "Scheduled Withdrawal": "Scheduled<br>Withdrawal",
        "Employee 401(k) / IRA": "Employee<br>401(k) /<br>IRA",
        "Employee HSA Contribution": "Employee<br>HSA<br>Contribution",
        "Gains/Losses": "Gains/<br>Losses",
        "Net Household Income": "Net<br>Household<br>Income",

        "HSA Payments": "HSA<br>Payments",
        "Cash from Portfolio": "Cash<br>from<br>Portfolio",
        "Cash from Assets": "Cash<br>from<br>Assets",
        "Other Cash from Portfolio": "Other Cash<br>from<br>Portfolio",
        "Other Cash from Assets": "Other Cash<br>from<br>Assets",

        "Roth IRA Contributions": "Roth<br>IRA<br>Contributions",
        "Workplace Roth Contributions": "Workplace<br>Roth<br>Contributions",
        "Medicare Cost": "Medicare<br>Cost",
        "Household Expenses": "Household<br>Expenses",
        "Net Cash Flow": "Net<br>Cash<br>Flow",
        "Returned to Savings": "Returned<br>to<br>Savings",
        "Funding Gap": "Funding<br>Gap",
        "Fund Expenses": "Fund<br>Expenses",

        "Pre-Tax Equity": "Tax-Deferred<br>Equity",
        "Pre-Tax Bonds": "Tax-Deferred<br>Bonds",
        "Pre-Tax Cash": "Tax-Deferred<br>Cash",
        "Pre-Tax Assets": "Tax-Deferred<br>Total",

        "Post-Tax Equity": "Taxable<br>Equity",
        "Post-Tax Bonds": "Taxable<br>Bonds",
        "Post-Tax Cash": "Taxable<br>Cash",
        "Post-Tax Assets": "Taxable<br>Total",

        "Roth Equity": "Roth<br>Equity",
        "Roth Bonds": "Roth<br>Bonds",
        "Roth Cash": "Roth<br>Cash",
        "Roth Assets": "Roth<br>Total",

        "HSA Equity": "HSA<br>Equity",
        "HSA Bonds": "HSA<br>Bonds",
        "HSA Cash": "HSA<br>Cash",
        "HSA Assets": "HSA<br>Total",

        "Real Estate": "Real<br>Estate",
        "Total Portfolio": "Total<br>Portfolio",
        "Total Assets": "Total<br>Assets",
    }

    available = set()
    for row in report_data.year_rows:
        available.update(row.keys())

    def build_table(candidate_columns, divider_columns):
        columns = [
            column
            for column in candidate_columns
            if column in available
        ]

        header_html = "".join(
            (
                f"<th class='section-divider'>"
                f"{header_labels.get(column, _safe(column))}</th>"
                if column in divider_columns
                else
                f"<th>{header_labels.get(column, _safe(column))}</th>"
            )
            for column in columns
        )

        body_rows = []

        for index, row in enumerate(report_data.year_rows):
            row_class = ""

            if insert_breaks and index > 0 and index % 5 == 0:
                row_class = " class='five-year-break'"

            cells = []

            for column in columns:
                value = row.get(column)
                css_classes = []

                if column in divider_columns:
                    css_classes.append("section-divider")

                if isinstance(value, (int, float)) and value < 0:
                    css_classes.append("negative")
                elif column == "Total Portfolio" and value == 0:
                    css_classes.append("negative")
                elif column == "Funding Gap" and value > 0:
                    css_classes.append("negative")
                class_attr = ""

                if css_classes:
                    class_attr = f" class='{' '.join(css_classes)}'"

                cells.append(
                    f"<td{class_attr}>"
                    f"{_safe(_fmt_value(value, key=column))}</td>"
                )

            body_rows.append(
                f"<tr{row_class}>"
                + "".join(cells)
                + "</tr>"
            )

        return f"""
    <div class="table-scroll">
        <table class="wide-table year-table">
            <thead>
                <tr>{header_html}</tr>
            </thead>
            <tbody>
                {''.join(body_rows)}
            </tbody>
        </table>
    </div>
"""

    if detail != "Detailed":
        return f"""
<section>
    <h2>Year-by-Year Details</h2>
    <p class="section-intro">
        This table shows a single deterministic simulation. Gross Income includes household
        income from outside the investment portfolio, before taxes. Cash from Portfolio
        includes RMDs, HSA payments and other withdrawals. When real estate is enabled,
        Cash from Assets also includes proceeds from real estate sales.
        Total Assets includes the portfolio and real estate, regardless of whether
        real estate is available to fund expenses.
    </p>
    <p class="section-intro">
        In Expense Mode, Net Cash Flow shows the annual household surplus or deficit.
        A negative value indicates a need for additional funding and does not necessarily
        mean the household has run out of money. In Withdrawal Mode, once all living
        household members have retired, Household Expenses are set to zero and Net Cash
        Flow shows the money available for spending.
    </p>
    {build_table(COMPACT_COLUMNS, set())}
</section>
"""

    income_table = build_table(
        DETAILED_INCOME_COLUMNS,
        {
            "Gross Wages",
            "Required RMD",
            "Bond Interest",
            "Filing Status",
        },
    )

    cash_flow_table = build_table(
        DETAILED_CASH_FLOW_COLUMNS,
        {
            "Scheduled Withdrawal",
            "Gross Income",
            "HSA Payments",
            "Roth IRA Contributions",
            "Household Expenses",
        },
    )

    portfolio_table = build_table(
        DETAILED_PORTFOLIO_COLUMNS,
        {
            "Gains/Losses",
            "Pre-Tax Equity",
            "Post-Tax Equity",
            "Roth Equity",
            "HSA Equity",
            "Real Estate",
        },
    )

    return f"""
<section>
    <h2>Year-by-Year Income</h2>
    <p class="section-intro">
        Gross Income includes wages before employee contributions, Social Security,
        pensions, annuities and special income. Required Minimum Distributions (RMDs)
        and other portfolio withdrawals are transfers from existing assets and are
        excluded from Gross Income. Qualified Charitable Distributions (QCDs) can
        satisfy part or all of an RMD.
    </p>
    <p class="section-intro">
        Investment interest and equity distributions are reinvested and may generate
        taxable income. Modified Adjusted Gross Income (MAGI) is shown separately.
        Life Event identifies modeled deaths. The final death row records the
        remaining estate without an additional year of financial activity.
    </p>
    {income_table}
</section>

<section>
    <h2>Year-by-Year Cash Flow</h2>
    <p class="section-intro">
        Net Household Income includes gross household income and RMDs, less employee
        retirement and HSA contributions and taxes. HSA Payments and other withdrawals
        are shown separately. Medicare and IRMAA are household costs and are excluded
        from Taxes.
    </p>
    <p class="section-intro">
        In Expense Mode, Net Cash Flow shows the household surplus or deficit before
        additional asset funding and HSA payments. In Withdrawal Mode, Scheduled
        Withdrawal shows the requested gross withdrawal once all living household
        members have retired. Net Cash Flow then represents money available for
        spending after mandatory costs and reinvestment of excess RMDs.
    </p>
    <p class="section-intro">
        Returned to Savings includes household surpluses or reinvested RMDs.
        Funding Gap shows the amount that could not be funded after available
        assets were exhausted.
    </p>
    {cash_flow_table}
</section>

<section>
    <h2>Year-by-Year Portfolio</h2>
    <p class="section-intro">
        This table shows annual investment gains and losses, fund expenses,
        deposits, withdrawals and year-end account balances. Investment gains
        and losses are calculated before fund expenses. Deposits include
        employee and employer contributions and money returned to savings.
        Withdrawals include distributions from financial accounts.
    </p>
    <p class="section-intro">
        Total Portfolio includes tax-deferred, taxable, Roth and HSA accounts.
        Total Assets also includes real estate. Real estate appreciation and
        sales are excluded from portfolio gains and withdrawals.
    </p>
    <p class="section-intro">
        When amounts are displayed in Real Dollars, inflation also changes
        the purchasing power of the opening portfolio balance. Consequently,
        adding annual activity to the previous year's displayed balance may
        not reproduce the current year's displayed balance.
    </p>
    {portfolio_table}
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
    overflow: visible;
}}

.year-table {{
    font-size: 12px;
}}

.year-table th,
.year-table td {{
    text-align: right;
    white-space: nowrap;
}}

.year-table th:first-child,
.year-table td:first-child {{
    text-align: left;
}}

.year-table th.section-divider,
.year-table td.section-divider {{
    border-left: 4px solid #555;
}}

.year-table tbody tr:nth-child(even) {{
    background: #f8f8f8;
}}

.year-table thead th {{
    position: sticky;
    top: 0;
    z-index: 2;
    background: #f0f0f0;
}}

.five-year-break td {{
    border-top: 3px solid #2e7d32;
}}

.summary-grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 40px;
    margin-top: 10px;
    margin-bottom: 20px;
}}

.summary-table {{
    border-collapse: collapse;
    width: 100%;
}}

.summary-table td {{
    border: 1px solid #ddd;
    padding: 8px;
}}

.summary-label {{
    font-weight: bold;
    width: 65%;
}}

.summary-value {{
    text-align: right;
    white-space: nowrap;
}}

@media print {{

    .table-scroll {{
        overflow-x: visible;
    }}

    .year-table {{
        font-size: 10px;
    }}

    .year-table thead {{
        display: table-header-group;
    }}

    .year-table thead th {{
        position: static;
    }}

}}

</style>
"""


def _build_html_document(report_data):
    title = report_data.report_metadata.get(
        "Report Title",
        "Year-by-Year Details Report",
    )

    return f"""<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>{_safe(title)}</title>
{_render_css()}
</head>
<body>
<main class="report-page">

{render_report_header(
    report_data,
    title="Year-by-Year Details Report",
    market_wording="simulated market conditions",
)}

{_render_summary_statistics(report_data)}
{_render_year_table(report_data)}
{_render_warnings(report_data)}

{render_footer()}

</main>
</body>
</html>
"""


def _write_csv(report_data, output_folder, safe_report_id):
    columns = _selected_columns(report_data)
    csv_path = os.path.join(
        output_folder,
        f"year_by_year_details_{safe_report_id}.csv",
    )

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=columns,
            extrasaction="ignore",
        )

        header_row = {}
        for column in columns:
            header_row[column] = CSV_HEADER_LABELS.get(column, column)

        writer.writerow(header_row)

        for row in report_data.year_rows:
            writer.writerow({
                column: row.get(column, "")
                for column in columns
            })

    return csv_path


def _write_html(report_data, output_folder, safe_report_id):
    html_path = os.path.join(
        output_folder,
        f"year_by_year_details_{safe_report_id}.html",
    )

    html_text = _build_html_document(report_data)

    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html_text)

    return html_path


def generate_year_by_year_report(
    report_data: YearByYearReportData,
) -> ReportResult:
    output_folder = _get_output_folder()
    os.makedirs(output_folder, exist_ok=True)

    report_id = report_data.report_metadata.get(
        "Report ID",
        "year_by_year_report",
    )
    safe_report_id = _safe_report_id(report_id)

    generate_html = report_data.report_options.get("generate_html", True)
    generate_csv = report_data.report_options.get("generate_csv", True)

    if not generate_html and not generate_csv:
        return ReportResult(
            success=False,
            output_folder=output_folder,
            warnings=report_data.warnings,
            errors=["No Year-by-Year report output format was selected."],
        )

    html_path = None
    csv_path = None

    try:
        if generate_html:
            html_path = _write_html(
                report_data,
                output_folder,
                safe_report_id,
            )

        if generate_csv:
            csv_path = _write_csv(
                report_data,
                output_folder,
                safe_report_id,
            )

        if (
            html_path
            and report_data.report_options.get(
                "open_report_in_browser",
                False,
            )
        ):
            open_html_report_in_browser(html_path)

        return ReportResult(
            success=True,
            report_path=html_path or csv_path,
            output_folder=output_folder,
            warnings=report_data.warnings,
            errors=[],
        )

    except Exception as exc:
        return ReportResult(
            success=False,
            report_path=html_path or csv_path,
            output_folder=output_folder,
            warnings=report_data.warnings,
            errors=[str(exc)],
        )