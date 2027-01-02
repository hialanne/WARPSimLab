# retirement_ss_comparison_report.py

import os

from src.warpsimlab.reports.report_data import (
    ReportResult,
    RetirementSSComparisonReportData,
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

    if value < 0.0:
        return f"-${abs(value):,.0f}"

    return f"${value:,.0f}"


def _fmt_percent(value):
    if value is None:
        return "N/A"

    return f"{float(value):.0f}%"


def _fmt_age(value):
    if value is None:
        return "N/A"

    return str(int(value))


def _find_case(
    report_data,
    retirement_age,
    social_security_age,
):
    for case in report_data.comparison_cases:
        if (
            int(case["requested_retirement_age"])
            == int(retirement_age)
            and
            int(case["requested_social_security_age"])
            == int(social_security_age)
        ):
            return case

    return None


def _current_row_class(case):
    if case.get("is_current_timing", False):
        return " class='current-row'"

    return ""


def _timing_label(age, is_current):
    label = str(int(age))

    if is_current:
        label += " - Current"

    return label


def _render_current_timing(report_data):
    baseline = report_data.baseline

    husband = baseline["husband"]
    wife = baseline.get("wife")

    person_rows = [
        f"""
        <tr>
            <th>You</th>
            <td>{_safe(_fmt_age(husband["current_age"]))}</td>
            <td>{_safe(_fmt_age(husband["retirement_age"]))}</td>
            <td>{_safe(_fmt_age(husband["social_security_age"]))}</td>
            <td>{_safe(_fmt_currency(husband["social_security_amount"]))}</td>
        </tr>
        """
    ]

    if wife is not None:
        person_rows.append(
            f"""
            <tr>
                <th>Spouse</th>
                <td>{_safe(_fmt_age(wife["current_age"]))}</td>
                <td>{_safe(_fmt_age(wife["retirement_age"]))}</td>
                <td>{_safe(_fmt_age(wife["social_security_age"]))}</td>
                <td>{_safe(_fmt_currency(wife["social_security_amount"]))}</td>
            </tr>
            """
        )

    return f"""
<section>
    <h2>Current Household and Comparison Method</h2>
    <table class="wide-table compact-timing-table">
        <thead>
            <tr>
                <th>Person</th>
                <th>Age at Start</th>
                <th>Retirement Age</th>
                <th>Social Security Age</th>
                <th>Annual Social Security<br>(Starting-Year Dollars)</th>
            </tr>
        </thead>
        <tbody>
            {''.join(person_rows)}
        </tbody>
    </table>
</section>
"""


def _highlight_ages(ages, current):
    # Keep one alternative on each side where possible.
    index = ages.index(current)
    start = max(0, min(index - 1, len(ages) - 3))
    return ages[start:start + 3]


def _portfolio_cell(value):
    if value is not None and value <= 0.0:
        return f'<td class="ending-portfolio-zero">{_fmt_currency(value)}</td>'
    return f"<td>{_fmt_currency(value)}</td>"


def _gap_cell(value):
    if value is not None and value > 0.0:
        return f'<td class="funding-gap">{_fmt_currency(value)}</td>'
    return f"<td>{_fmt_currency(value)}</td>"


def _render_retirement_comparison(report_data, highlights=False):
    ss_age = report_data.baseline["household_social_security_age"]
    ages = report_data.retirement_ages
    title = "Retirement Timing Comparison"
    if highlights:
        title = "What if I retire earlier or later?"
        ages = _highlight_ages(ages, report_data.baseline["household_retirement_age"])

    rows = []
    for age in ages:
        case = _find_case(report_data, age, ss_age)
        if case is None:
            continue
        label = _timing_label(age, case["is_current_timing"])
        rows.append(f"""
        <tr{_current_row_class(case)}>
            <td>{label}</td>
            {_portfolio_cell(case["deterministic_portfolio_at_retirement"])}
            {_portfolio_cell(case["deterministic_ending_portfolio"])}
            <td>{_fmt_percent(case["depletion"]["depletion_percent"])}</td>
        </tr>
        """)

    return f"""
    <section>
        <h2>{title}</h2>
        <p>Household Social Security claiming age stays at {int(ss_age)}.</p>
        <table class="wide-table timing-table">
            <thead><tr>
                <th>Retirement Age</th><th>Portfolio in Retirement Year</th><th>Ending Portfolio</th>
                <th>Scenarios That Depleted Portfolio</th>
            </tr></thead>
            <tbody>{''.join(rows)}</tbody>
        </table>
    </section>
    """


def _render_social_security_comparison(report_data, highlights=False):
    retirement_age = report_data.baseline["household_retirement_age"]
    ages = report_data.social_security_ages
    couple = report_data.baseline["wife"] is not None
    spouse_header = ""
    if couple:
        spouse_header = "<th>Spouse's Monthly SS</th>"

    title = "Social Security Timing Comparison"
    table_class = "benefits-table"
    headings = f"""
        <th>Claiming Age</th><th>Your Monthly SS</th>{spouse_header}<th>Total SS Received</th>
        <th>Monthly Income at Age 70</th><th>Monthly Income in Final Year</th>
        <th>Lifetime Taxes</th><th>Lifetime Funding Gap</th>
    """
    if highlights:
        title = "What if I claim Social Security earlier or later?"
        ages = _highlight_ages(ages, report_data.baseline["household_social_security_age"])
        table_class = "timing-table"
        headings = """
            <th>Claiming Age</th><th>Monthly Retirement Income at Age 70</th>
            <th>Lifetime Funding Gap</th><th>Scenarios That Depleted Portfolio</th>
        """

    rows = []
    for age in ages:
        case = _find_case(report_data, retirement_age, age)
        if case is None:
            continue
        label = _timing_label(age, case["is_current_timing"])
        income = _fmt_currency(case["deterministic_monthly_retirement_income"])
        gap = _gap_cell(case["deterministic_lifetime_funding_gap"])
        if highlights:
            rate = _fmt_percent(case["depletion"]["depletion_percent"])
            cells = f"<td>{income}</td>{gap}<td>{rate}</td>"
        else:
            spouse_cell = ""
            if couple:
                spouse_cell = f'<td>{_fmt_currency(case["wife"]["social_security_amount"] / 12.0)}</td>'
            cells = f"""
                <td>{_fmt_currency(case["husband"]["social_security_amount"] / 12.0)}</td>
                {spouse_cell}
                <td>{_fmt_currency(case["deterministic_total_social_security"])}</td>
                <td>{income}</td>
                <td>{_fmt_currency(case["deterministic_final_monthly_retirement_income"])}</td>
                <td>{_fmt_currency(case["deterministic_lifetime_taxes"])}</td>
                {gap}
            """
        rows.append(f"<tr{_current_row_class(case)}><td>{label}</td>{cells}</tr>")

    return f"""
    <section>
        <h2>{title}</h2>
        <p>Household retirement age stays at {int(retirement_age)}.</p>
        <table class="wide-table {table_class}">
            <thead><tr>{headings}</tr></thead>
            <tbody>{''.join(rows)}</tbody>
        </table>
    </section>
    """


def _render_methodology(report_data):
    couple_text = ""
    if report_data.baseline["wife"] is not None:
        couple_text = """
        <p>Each change shifts both spouses' ages together for that decision. Household ages refer to the last
        person to retire or claim, respectively. If both retire in the same year, the older person's age
        defines household retirement.</p>

        <p>Monthly Retirement Income at Age 70 is the household retirement income in the year the last
        person scheduled to retire turns 70, or would have turned 70. If both are scheduled to retire
        in the same year, the older person's age is used.</p>
        """

    past_age_note = ""
    for case in report_data.comparison_cases:
        for person in (case["husband"], case["wife"]):
            if person is None:
                continue

            if person["retirement_age"] < person["current_age"] or person["social_security_age"] < person["current_age"]:
                past_age_note = (
                    "<p>Comparisons involving past retirement or Social Security claiming ages are hypothetical. "
                    "All scenarios begin with your current portfolio balance. "
                    "WARPSimLab does not reconstruct your prior financial history.</p>"
                )
                break

        if past_age_note:
            break

    sequence_risk_note = report_data.report_metadata.get("Sequence Risk Note", "")
    if sequence_risk_note:
        sequence_risk_note = f"<p>{_safe(sequence_risk_note)}</p>"

    return f"""
    <section class="method">
        {couple_text}
        <p>Claiming ages in the tables are household targets. Each person's adjusted claiming age is limited to 62 through
        70. Benefits reflect the resulting ages. Pension and annuity start dates stay fixed.</p>
        <p>Dollar amounts come from a single projection per combination. Depletion measures how often a positive
        portfolio reached zero or below. Real estate is excluded. A 0% result does not guarantee success.</p>
        {past_age_note}
        {sequence_risk_note}
        <p>{_safe(COMPARISON_SAMPLE_NOTE)}</p>
    </section>
    """


def _render_interaction_matrix(report_data):
    header_cells = [
        "<th>Retirement Age</th>"
    ]

    for ss_age in report_data.social_security_ages:
        header_cells.append(
            f"<th>SS {int(ss_age)}</th>"
        )

    rows = []

    baseline_retirement_age = int(
        report_data.baseline[
            "household_retirement_age"
        ]
    )

    baseline_ss_age = int(
        report_data.baseline[
            "household_social_security_age"
        ]
    )

    for retirement_age in report_data.retirement_ages:
        cells = [
            f"<th>{int(retirement_age)}</th>"
        ]

        for ss_age in report_data.social_security_ages:
            case = _find_case(
                report_data,
                retirement_age,
                ss_age,
            )

            if case is None:
                cells.append("<td>N/A</td>")
                continue

            value = _fmt_percent(
                case["depletion"][
                    "depletion_percent"
                ]
            )

            monthly_income = _fmt_currency(
                case[
                    "deterministic_monthly_retirement_income"
                ]
            )

            if case["deterministic_monthly_retirement_income"] is not None:
                monthly_income += "/mo"

            ending_value = case[
                "deterministic_ending_portfolio"
            ]

            ending_text = _fmt_currency(
                ending_value
            )

            ending_class = (
                "matrix-portfolio-zero"
                if float(ending_value) <= 0.0
                else "matrix-portfolio-positive"
            )

            current_class = ""

            if (
                int(retirement_age)
                == baseline_retirement_age
                and int(ss_age)
                == baseline_ss_age
            ):
                current_class = (
                    " class='current-cell'"
                )

            cells.append(
                f"<td{current_class}>"
                f"<div class='matrix-depletion'>"
                f"{_safe(value)}"
                "</div>"
                f"<div class='matrix-income'>"
                f"{_safe(monthly_income)}"
                "</div>"
                f"<div class='{ending_class}'>"
                f"{_safe(ending_text)}"
                "</div>"
                "</td>"
            )

        rows.append(
            "<tr>"
            + "".join(cells)
            + "</tr>"
        )

    return f"""
<section>
    <h2>Retirement and Social Security Interaction</h2>
    <p class="section-intro">
        Find the retirement age on the left and the Social Security (SS) claiming age across the top.
        Read each cell from top to bottom. The outlined cell shows the current plan.
    </p>

    <div class="matrix-legend">
        <span class="matrix-depletion">
            Scenarios That Depleted Portfolio
        </span>
        <span class="matrix-income">
            Monthly Retirement Income at Age 70
        </span>
        <span class="matrix-portfolio-positive">
            Ending Portfolio
        </span>
        <span class="matrix-portfolio-zero">
            $0 Ending Portfolio
        </span>
    </div>

    <table class="wide-table matrix-table">
        <thead>
            <tr>
                {''.join(header_cells)}
            </tr>
        </thead>
        <tbody>
            {''.join(rows)}
        </tbody>
    </table>
</section>
"""


def generate_retirement_ss_comparison_report(
    report_data: RetirementSSComparisonReportData,
):
    output_folder = (
        get_report_output_folder()
    )

    os.makedirs(
        output_folder,
        exist_ok=True,
    )

    report_id = (
        report_data.report_metadata.get(
            "Report ID",
            "retirement_ss_comparison",
        )
    )

    filename = (
        "retirement_ss_timing_comparison_"
        f"{safe_report_id(report_id)}.html"
    )

    report_path = os.path.join(
        output_folder,
        filename,
    )

    extra_css = """
    .report-page {color: #172d3d;}
    .report-page h2 {margin: 22px 0 8px; font-size: 21px;}
    .report-page p {margin: 6px 0;}
    .report-page .wide-table {margin-top: 10px;}
    .wide-table td, .wide-table th {text-align: right; vertical-align: middle; padding: 9px 6px;}
    .wide-table th:first-child, .wide-table td:first-child {text-align: left;}
    .wide-table thead th {background: #edf2f5;}
    .wide-table td {white-space: nowrap;}
    .timing-table {table-layout: fixed;}
    .report-header ~ section .timing-table td {font-size: 15px; padding: 11px 6px;}
    .timing-table th:first-child {width: 19%;}
    .timing-table th:last-child {width: 27%;}
    .current-row td, .current-cell {background: #e8f5e9; font-weight: bold;}
    .current-row td:first-child {border-left: 4px solid #2e7d32;}
    .current-cell {outline: 2px solid #2e7d32; outline-offset: -2px;}
    .benefits-table {font-size: 13px;}
    .benefits-table td, .benefits-table th {padding: 8px 4px;}
    .benefits-table td:first-child {white-space: normal;}
    .matrix-legend {display: flex; justify-content: space-between; gap: 6px; font-size: 12px; margin-top: 14px;}
    .matrix-table th, .matrix-table td {text-align: center; padding: 6px 2px; line-height: 1.3;}
    .matrix-table tbody tr:nth-child(even) {background: #f6f8fa;}
    .matrix-table th:first-child {text-align: center; width: 10%;}
    .matrix-depletion {font-weight: bold; color: #222;}
    .matrix-table .matrix-depletion {font-size: 16px;}
    .matrix-income {color: #1565c0;}
    .matrix-portfolio-positive {color: #23673c;}
    .matrix-portfolio-zero, .funding-gap, .ending-portfolio-zero {color: #b00020;}
    .matrix-table .matrix-income, .matrix-table .matrix-portfolio-positive,
    .matrix-table .matrix-portfolio-zero {font-size: 13px;}
    .method {font-size: 14px;}
    .compact-timing-table td, .compact-timing-table th {padding: 5px;}
    @media screen and (max-width: 800px) {
        .report-page section {overflow-x: auto;}
        .timing-table {min-width: 570px;}
    }
    @media print {
        .report-page {margin: 0; font-size: 14px; print-color-adjust: exact; -webkit-print-color-adjust: exact;}
        .details, .interaction {break-before: page;}
        .report-page h1 {font-size: 23px;}
        .report-page h2 {margin: 14px 0 6px; font-size: 18px;}
        .report-page section {margin-bottom: 16px;}
        .wide-table {font-size: 13px;}
        .benefits-table, .matrix-legend {font-size: 12px;}
        .benefits-table td, .benefits-table th {padding: 8px 3px;}
        .interaction, .method, .compact-timing-table {font-size: 12px;}
        .interaction section {margin-bottom: 10px;}
        .matrix-table td, .matrix-table th {padding: 5px 2px;}
        .compact-timing-table td, .compact-timing-table th {padding: 4px;}
        .interaction {line-height: 1.2;}
        .interaction .matrix-table td {padding: 2px; line-height: 1.15;}
        .report-page .footer {margin-top: 8px;}
    }
    """

    availability_note = ""
    for case in report_data.comparison_cases:
        missing_balance = case["is_current_social_security_timing"] and case["deterministic_portfolio_at_retirement"] is None
        missing_final_income = case["is_current_retirement_timing"] and case["deterministic_final_monthly_retirement_income"] is None

        if missing_balance or missing_final_income or case["deterministic_monthly_retirement_income"] is None:
            availability_note = " N/A indicates that the event falls outside the modeled years."
            break

    html_text = f"""

<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <title>WARPSimLab Retirement &amp; Social Security Comparison Report</title>

    <style>
        {render_base_css()}
        {extra_css}
    </style>
</head>

<body>
    <main class="report-page">

        {render_report_header(report_data, title="Retirement & Social Security Comparison Report")}

        {_render_retirement_comparison(report_data, highlights=True)}
        {_render_social_security_comparison(report_data, highlights=True)}

        <p><strong>Retiring later generally helps preserve your portfolio.</strong>
        Additional years of employment can increase savings and reduce the number of years
        your portfolio must support retirement spending.</p>

        <p><strong>Claiming Social Security later generally increases your monthly retirement income.</strong>
        Larger monthly benefits provide additional inflation-adjusted income for the
        remainder of your life.</p>

        <p>The next two sections compare all selected ages, first separately and then together.</p>

        <div class="details">
            {_render_retirement_comparison(report_data)}
            {_render_social_security_comparison(report_data)}
            <p>Monthly Social Security (SS) benefits are shown in today's dollars so you can
            easily compare claiming ages. Monthly retirement income includes Social Security,
            pensions and annuities. Final year refers to the last full year of the simulation.</p>
            <p>Totals cover the projection period. Lifetime taxes include modeled federal and state income
            taxes and payroll taxes. Medicare premiums and IRMAA surcharges are separate. A funding gap
            is an amount the household could not cover with available resources.</p>
            <p>Portfolio in Retirement Year shows the year-end balance when all surviving
            household members have retired. Retirement at the start of the simulation
            uses the initial portfolio balance.{availability_note}</p>
        </div>

        <div class="interaction">
            {_render_interaction_matrix(report_data)}
            {_render_current_timing(report_data)}
            {_render_methodology(report_data)}
        </div>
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
        ) as file:
            file.write(
                html_text
            )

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
            errors=[
                str(exc)
            ],
        )