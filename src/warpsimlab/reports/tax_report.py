# tax_report.py

import os
import csv

from src.warpsimlab.reports.report_data import ReportResult, TaxReportData

from src.warpsimlab.reports.report_plot_helpers import (
    save_tax_by_year_report_plot,
    save_effective_tax_rate_report_plot,
    save_taxable_income_source_report_plot,
)

from src.warpsimlab.reports.report_common import (
    safe as _safe,
    get_report_output_folder,
    safe_report_id,
    render_report_header,
    render_footer,
    render_base_css,
    open_html_report_in_browser,
)


PERCENT_KEY_HINTS = {
    "Rate",
    "Percent",
    "Bracket",
}

YEAR_KEYS = {
    "Year",
    "IRMAA Year",
    "MAGI Year",
    "First RMD Year",
    "Husband First RMD Year",
    "Wife First RMD Year",
}

PERSON_LABELS = {
    "Husband Age": "Your Age",
    "Wife Age": "Spouse's Age",
    "Husband Required RMD": "Your Required RMD",
    "Wife Required RMD": "Spouse's Required RMD",
    "Husband QCD": "Your QCD",
    "Wife QCD": "Spouse's QCD",
    "Husband First RMD Year": "Your First RMD Year",
    "Wife First RMD Year": "Spouse's First RMD Year",
    "Husband Lifetime Required RMD": "Your Lifetime Required RMD",
    "Wife Lifetime Required RMD": "Spouse's Lifetime Required RMD",
    "Husband RMD Starting Age": "Your RMD Starting Age",
    "Wife RMD Starting Age": "Spouse's RMD Starting Age",
    "Husband Lifetime QCD": "Your Lifetime QCD",
    "Wife Lifetime QCD": "Spouse's Lifetime QCD",
}


def _is_percent_key(key):
    if key in {"Lower Bracket Limit", "Upper Bracket Limit"}:
        return False

    return any(hint in str(key) for hint in PERCENT_KEY_HINTS)


def _fmt_value(value, key=None):
    if value is None:
        if key in {
            "First RMD Year",
            "Husband First RMD Year",
            "Wife First RMD Year",
        }:
            return "No RMD"

        return "N/A"

    if isinstance(value, bool):
        return "Yes" if value else "No"

    if isinstance(value, str):
        return value

    if key in YEAR_KEYS and isinstance(value, (int, float)):
        return str(int(value))

    if key is not None and _is_percent_key(key):
        if isinstance(value, (int, float)):
            if 0 <= value <= 1:
                return f"{value * 100:.2f}%"
            return f"{value:.2f}%"
        return str(value)

    if isinstance(value, float):
        if value < 0:
            return f"-${abs(value):,.0f}"
        return f"${value:,.0f}"

    if isinstance(value, int):
        return f"{value:,}"

    return str(value)


def _render_kv_table(data, emphasize_keys=None, *, component_keys=(), subtotal_keys=(), space_before=None):
    emphasize_keys = set(emphasize_keys or [])
    rows = []

    for key, value in data.items():
        row_class = " class='emphasis-row'" if key in emphasize_keys else ""
        if key in subtotal_keys:
            row_class = " class='tax-subtotal'"
        if key in component_keys:
            row_class = " class='tax-component'"
        if key == space_before:
            rows.append("<tr class='tax-spacer' aria-hidden='true'><td colspan='2'></td></tr>")

        value_class = " class='negative'" if isinstance(value, (int, float)) and value < 0 else ""

        rows.append(
            f"<tr{row_class}>"
            f"<th>{_safe(PERSON_LABELS.get(key, key))}</th>"
            f"<td{value_class}>{_safe(_fmt_value(value, key=key))}</td>"
            "</tr>"
        )

    return "<table class='kv-table'><tbody>" + "\n".join(rows) + "</tbody></table>"


def _render_highlights(report_data):
    summary = report_data.lifetime_tax_summary

    highlights = {
        "Lifetime Total Tax": summary.get("Lifetime Total Tax"),
        "Lifetime Federal Income Tax": summary.get("Lifetime Federal Income Tax"),
        "Lifetime State Income Tax": summary.get("Lifetime State Income Tax"),
        "Lifetime Payroll Tax": summary.get("Lifetime Payroll Tax"),
        "Lifetime Effective Federal Income Tax Rate": summary.get("Lifetime Effective Federal Income Tax Rate"),
        "Highest Federal Marginal Tax Rate": summary.get("Highest Federal Marginal Tax Rate"),
    }

    cards = []

    for label, value in highlights.items():
        cards.append(
            f"""
            <div class="highlight-card">
                <div class="highlight-label">{_safe(label)}</div>
                <div class="highlight-value">{_safe(_fmt_value(value, key=label))}</div>
            </div>
            """
        )

    return f"""
<section>
    <h2>Tax Highlights</h2>
    <div class="highlight-grid">
        {''.join(cards)}
    </div>
</section>
"""


def _render_tax_overview(report_data):
    return """
<section>
    <h2>Tax Overview</h2>
    <p class="section-intro">
        This report summarizes the taxes estimated by WARPSimLab over the simulation period
        and shows Medicare and IRMAA information relevant to the modeled tax path.
        Medicare costs and IRMAA are modeled cash outflows and are not included in Total Taxes.
    </p>
    <p class="section-intro">
        This report is not a tax return, does not replace tax software, and should not be
        interpreted as professional tax advice.
    </p>
</section>
"""


def _render_tax_model_limitations(report_data):
    return """
<section>
    <h2>Tax Model Limitations</h2>
    <p class="section-intro">
        WARPSimLab uses simplified tax calculations intended to model broad retirement
        tax behavior rather than reproduce an individual tax return.
    </p>
    <ul>
        <li>
            Federal Social Security taxation uses provisional income methodology.
            Depending on household income and filing status, up to 85% of Social
            Security benefits may be included in federal taxable income.
            Provisional income thresholds are not adjusted for inflation.
            State taxation uses a separate simplified methodology.
        </li>
        <li>
            WARPSimLab groups estimated qualified dividends and long-term capital gain
            distributions from taxable equity funds together. The model assumes the
            holding period requirements are met and applies federal preferential rates.
            Reinvested distributions can generate tax without providing spending cash.
        </li>
        <li>
            WARPSimLab does not track investment cost basis or recognize capital gains and
            losses from selling individual holdings. It also excludes the Net Investment
            Income Tax (NIIT). These limitations can affect projected taxes.
        </li>
        <li>
            Additional portfolio withdrawals required to fund taxes are calculated
            iteratively, accounting for the additional taxes generated by those
            withdrawals. Available portfolio assets may limit the amount of tax
            that can be funded.
        </li>
        <li>
            Roth accounts are modeled as tax-free retirement buckets. The simulator does not currently
            optimize Roth withdrawal timing or Roth conversions.
        </li>
        <li>
            HSA accounts are modeled using simplified tax treatment. Qualified HSA withdrawals used
            for modeled HSA-eligible medical expenses are tax-free. HSA withdrawals used for general
            household funding are treated as ordinary taxable income. WARPSimLab does not model the
            real-world additional penalty that may apply to some non-qualified HSA withdrawals.
        </li>
        <li>
            State income taxes are planning-grade approximations and may omit deductions, credits,
            local taxes, and state-specific retirement income rules.
        </li>

        <li>
            Required Minimum Distributions (RMDs) use a modeled starting age of 73
            for estimated birth years before 1960 and 75 for estimated birth years
            of 1960 or later. Birth year is estimated by subtracting the individual's
            initial age from the simulation start year. This approximation may
            assign an incorrect RMD starting age near the 1959/1960 birth year
            boundary. Earlier statutory starting ages of 70.5 and 72 are not modeled.
            WARPSimLab does not reconstruct historical RMD legislation.
        </li>

    </ul>
</section>
"""


def _render_tax_settings(report_data):
    return f"""
<section>
    <h2>Tax Settings Used</h2>
    <p class="section-intro">
        These are the tax calculation settings used when the simulation was run.
    </p>
    <div class="card-grid two-col">
        <div class="summary-card">
            {_render_kv_table(report_data.tax_settings)}
        </div>
    </div>
</section>
"""


def _render_lifetime_tax_summary(report_data):
    summary = report_data.lifetime_tax_summary
    rows = {
        "Federal Ordinary Income Tax": summary.get("Lifetime Federal Ordinary Tax"),
        "Federal Qualified Distribution Tax": summary.get("Lifetime Federal Qualified Distribution Tax"),
        "Federal Income Tax": summary.get("Lifetime Federal Income Tax"),
        "State Income Tax": summary.get("Lifetime State Income Tax"),
        "Social Security Payroll Tax": summary.get("Lifetime Social Security Payroll Tax"),
        "Medicare Payroll Tax": summary.get("Lifetime Medicare Payroll Tax"),
        "Additional Medicare Payroll Tax": summary.get("Lifetime Additional Medicare Payroll Tax"),
        "Payroll Tax": summary.get("Lifetime Payroll Tax"),
        "Total Tax": summary.get("Lifetime Total Tax"),
        "Gross Household Income": summary.get("Lifetime Gross Household Income"),
        "Federal AGI": summary.get("Lifetime Federal AGI"),
        "Effective Federal Income Tax Rate": summary.get("Lifetime Effective Federal Income Tax Rate"),
        "Highest Annual Tax Bill": summary.get("Highest Annual Tax Bill"),
        "Lowest Annual Tax Bill": summary.get("Lowest Annual Tax Bill"),
        "Highest Federal Marginal Tax Rate": summary.get("Highest Federal Marginal Tax Rate"),
    }

    return f"""
<section>
    <h2>Lifetime Tax Summary</h2>
    <p class="section-intro">
        The lifetime effective federal income tax rate is total federal income tax divided by
        cumulative federal adjusted gross income (AGI). It excludes state income and payroll taxes.
        N/A means cumulative federal AGI is zero or negative.
    </p>
    <div class="card-grid two-col">
        <div class="summary-card tax-breakdown">
            {_render_kv_table(
                rows,
                component_keys={
                    "Federal Ordinary Income Tax",
                    "Federal Qualified Distribution Tax",
                    "Social Security Payroll Tax",
                    "Medicare Payroll Tax",
                    "Additional Medicare Payroll Tax",
                },
                subtotal_keys={"Federal Income Tax", "State Income Tax", "Payroll Tax"},
                emphasize_keys={
                    "Total Tax",
                    "Effective Federal Income Tax Rate",
                    "Highest Federal Marginal Tax Rate",
                },
                space_before="Gross Household Income",
            )}
        </div>
    </div>
</section>
"""


def _render_medicare_summary(report_data):
    return f"""
<section>
    <h2>Medicare and IRMAA Summary</h2>
    <p class="section-intro">
        Medicare costs and IRMAA are modeled household cash outflows. They are shown here
        for tax-planning context but are not included in Lifetime Total Tax.
    </p>
    <div class="card-grid two-col">
        <div class="summary-card tax-breakdown">
            {_render_kv_table(report_data.medicare_summary)}
        </div>
    </div>
</section>
"""


def _render_irmaa_analysis(report_data):
    milestones = report_data.irmaa_milestones or {}
    rows = report_data.irmaa_yearly_rows or []
    reference_rows = report_data.irmaa_reference_rows or []
    reference_year = report_data.report_metadata["IRMAA Reference Year"]
    cards = []

    for title in ["First Medicare Year", "First IRMAA Year"]:
        card_data = milestones.get(title, {})

        card_class = "summary-card tax-breakdown"
        if "Status" in card_data:
            card_class += " irmaa-status"

        cards.append(f"""
        <div class="{card_class}">
            <h3>{_safe(title)}</h3>
            {_render_kv_table(card_data)}
        </div>
        """)

    projection_columns = [
        "IRMAA Year",
        "MAGI Year",
        "IRMAA MAGI Basis",
        "Filing Status",
        "IRMAA Tier",
        "Lower Threshold",
        "Upper Threshold",
        "Annual IRMAA",
    ]

    projection_headers = "".join(
        f"<th>{_safe(column)}</th>"
        for column in projection_columns
    )

    projection_body = []

    for row in rows:
        cells = []

        for column in projection_columns:
            cells.append(
                f"<td>{_safe(_fmt_value(row.get(column), key=column))}</td>"
            )

        projection_body.append("<tr>" + "".join(cells) + "</tr>")

    reference_columns = [
        "Tier",
        "Single MAGI Range",
        "Married Filing Jointly MAGI Range",
        "Annual IRMAA / Person",
        "Annual IRMAA / Two People",
        "Increase / Person",
    ]

    reference_headers = "".join(
        f"<th>{_safe(column)}</th>"
        for column in reference_columns
    )

    reference_body = []

    for row in reference_rows:
        cells = []

        for column in reference_columns:
            cells.append(
                f"<td>{_safe(_fmt_value(row.get(column), key=column))}</td>"
            )

        reference_body.append("<tr>" + "".join(cells) + "</tr>")

    projection_table = ""

    if projection_body:
        projection_table = f"""
        <table class="wide-table">
            <thead>
                <tr>{projection_headers}</tr>
            </thead>
            <tbody>
                {''.join(projection_body)}
            </tbody>
        </table>
        """

    reference_table = ""

    if reference_body:
        reference_table = f"""
        <table class="wide-table">
            <thead>
                <tr>{reference_headers}</tr>
            </thead>
            <tbody>
                {''.join(reference_body)}
            </tbody>
        </table>
        """

    return f"""
<section>
    <h2>IRMAA Analysis</h2>
    <p class="section-intro">
        Medicare Modified Adjusted Gross Income (MAGI) is modeled as federal
        Adjusted Gross Income (AGI) plus tax-exempt interest.
        IRMAA uses MAGI from two years earlier. The cards below identify the
        first modeled Medicare year and the first year in which the simulation
        produces an IRMAA surcharge.
    </p>

    <div class="card-grid two-col">
        {''.join(cards)}
    </div>

    <h3 class="irmaa-projection">IRMAA Projection by Year</h3>
    <p class="section-intro">
        IRMAA Year is the year in which the surcharge applies. MAGI Year identifies the
        two-year lookback year whose MAGI is used for that determination. Lower and upper
        thresholds are the boundaries of the applicable modeled IRMAA tier.
    </p>
    {projection_table}

    <br>
    <br>

    <h3>{reference_year} IRMAA Threshold and Cost Reference</h3>
    <p class="section-intro">
        These are the {reference_year} base MAGI ranges and annual IRMAA surcharges used by WARPSimLab.
        Annual IRMAA / Person shows the additional annual Part B and Part D surcharge for one
        Medicare-covered person. Increase / Person shows the additional annual cost of moving
        from the preceding tier into that tier. The simulator adjusts applicable thresholds and
        surcharge amounts for future modeled years; the projection table above shows the actual
        tier boundaries used for each year.
    </p>
    {reference_table}
</section>
"""


def _render_tax_source_summary(report_data):
    return f"""
<section>
    <h2>Tax Source Breakdown</h2>
    <p class="section-intro">
        These amounts show the sources of federal adjusted gross income (AGI) over the
        projection period. The Other Tax-Deferred Withdrawals row includes emergency withdrawals.
        Taxable RMDs are shown separately. Rounding can cause small differences in the totals.
    </p>
    <div class="card-grid two-col">
        <div class="summary-card tax-breakdown">
            {_render_kv_table(report_data.tax_source_summary, emphasize_keys={"Federal AGI"})}
        </div>
    </div>
</section>
"""


def _render_roth_analysis(report_data):
    return f"""
<section>
    <h2>Roth Analysis</h2>
    <p class="section-intro">
        WARPSimLab treats Roth accounts as tax-free retirement buckets. When additional
        portfolio funding is needed for expenses, the simulator uses Taxable assets first,
        then Tax-Deferred assets, and then Roth assets. Roth withdrawals do not increase ordinary
        taxable income. Roth conversions move assets from Tax-Deferred accounts to Roth accounts
        and increase ordinary taxable income, but the converted amount is not treated as
        spendable household cash.
    </p>
    <div class="card-grid two-col">
        <div class="summary-card tax-breakdown">
            {_render_kv_table(report_data.roth_summary)}
        </div>
    </div>
</section>
"""


def _render_hsa_analysis(report_data):
    return f"""
<section>
    <h2>HSA Analysis</h2>
    <p class="section-intro">
        WARPSimLab distinguishes qualified HSA withdrawals from HSA withdrawals used for
        general household funding. Qualified withdrawals used for modeled HSA-eligible medical
        expenses are tax-free. When additional general portfolio funding is needed, the simulator
        uses Taxable assets first, then Tax-Deferred assets, then Roth assets, and finally HSA assets.
        General-purpose HSA withdrawals are treated as ordinary taxable income.
    </p>
    <div class="card-grid two-col">
        <div class="summary-card tax-breakdown">
            {_render_kv_table(report_data.hsa_summary)}
        </div>
    </div>
</section>
"""


def _render_rmd_analysis(report_data):
    return f"""
<section>
    <h2>Required Minimum Distribution Analysis</h2>

    <p class="section-intro">
        RMD starting ages are determined independently for each individual.
        The first RMD year shown below is the first year in which a positive
        required distribution occurs within the simulation, which may be later
        than the individual's applicable RMD starting age.
    </p>

    <p class="section-intro">
        Required RMDs are shown before Qualified Charitable Distribution (QCD) offsets.
        QCDs satisfy RMD requirements up to the required amount, reducing taxable RMDs.
        QCDs exceeding the RMD are included in total QCDs but not taxable income.
    </p>
    <div class="card-grid two-col">
        <div class="summary-card tax-breakdown">
            {_render_kv_table(report_data.rmd_summary)}
        </div>
    </div>
</section>
"""


def _render_yearly_tax_table(report_data):
    rows = report_data.yearly_tax_rows or []

    if not rows:
        return ""

    first_row = rows[0]

    tax_columns = [
        "Year",
    ]

    bracket_columns = [
        "Year",
        "Filing Status",
        "Gross Social Security",
        "Taxable Social Security",
        "Taxable Ordinary Income",
        "Federal Marginal Tax Rate",
        "Lower Bracket Limit",
        "Upper Bracket Limit",
    ]

    if "Husband Age" in first_row:
        tax_columns.extend([
            "Husband Age",
            "Wife Age",
        ])
    else:
        tax_columns.append("Age")

    tax_columns.extend([
        "Filing Status",
        "Gross Household Income",
        "Federal AGI",
        "MAGI",
        "IRMAA Lookback MAGI",
        "Federal Income Tax",
        "State Income Tax",
        "Payroll Tax",
        "Total Taxes",
        "Effective Federal Income Tax Rate",
        "Federal Marginal Tax Rate",
    ])

    distribution_columns = [
        "Year",
        "Medicare Cost",
        "IRMAA",
        "Qualified Equity Distributions",
    ]

    if "Husband Required RMD" in first_row:
        distribution_columns.extend([
            "Husband Required RMD",
            "Wife Required RMD",
            "Husband QCD",
            "Wife QCD",
        ])

    distribution_columns.extend([
        "Required RMD",
        "QCD",
        "Taxable RMD",
    ])

    account_flow_columns = [
        "Year",
        "Traditional Withdrawals",
        "Emergency Tax-Deferred Withdrawal",
        "Roth Conversions",
        "Roth Withdrawals",
        "Qualified HSA Withdrawals",
        "Taxable HSA Withdrawals",
    ]

    header_labels = dict(PERSON_LABELS)
    header_labels["MAGI"] = "Medicare MAGI"
    header_labels["IRMAA Lookback MAGI"] = "2-Year Lookback MAGI"

    def render_table(columns):
        header_html = "".join(
            f"<th>{_safe(header_labels.get(column, column))}</th>"
            for column in columns
        )

        body_rows = []

        for row in rows:
            cells = []

            for column in columns:
                value = row.get(column)

                css_class = ""
                if isinstance(value, (int, float)) and value < 0:
                    css_class = " class='negative'"

                cells.append(
                    f"<td{css_class}>{_safe(_fmt_value(value, key=column))}</td>"
                )

            body_rows.append("<tr>" + "".join(cells) + "</tr>")

        return f"""
        <table class="wide-table">
            <thead>
                <tr>{header_html}</tr>
            </thead>
            <tbody>
                {''.join(body_rows)}
            </tbody>
        </table>
        """

    return f"""
<section>
    <h2>Year-by-Year Tax Details</h2>
    <p class="section-intro">
        These tables show annual taxes, filing status, MAGI, IRMAA lookback values,
        Medicare and IRMAA outlays, and taxable or retirement flows that affect the simulation.
        Total Taxes includes federal income tax, state income tax and payroll taxes.
        Medicare premiums and IRMAA are excluded.
    </p>
    <p class="section-intro">
        The effective federal income tax rate is federal income tax divided by federal AGI.
        N/A means federal AGI is zero or negative. The federal marginal tax rate identifies
        the applicable federal ordinary income tax bracket.
    </p>

    <h3>Annual Tax Summary</h3>
    {render_table(tax_columns)}

    <br>
    <br>

    <h3>Federal Ordinary Income Tax Bracket Context</h3>
    <p class="section-intro">
        This table shows gross and federally taxable Social Security benefits,
        taxable ordinary income after the modeled standard deduction, the
        resulting marginal tax rate, and the applicable tax bracket limits.
        Qualified equity distributions are taxed separately using the federal
        preferential rate structure.
        Bracket limits reflect the filing status and inflation-adjusted
        tax assumptions used by the simulation.
    </p>
    {render_table(bracket_columns)}

    <br>
    <br>

    <h3>Annual Medicare and Required Distributions</h3>
    {render_table(distribution_columns)}

    <br>
    <br>

    <h3>Annual Retirement Account Flows</h3>
    {render_table(account_flow_columns)}
</section>
"""


def _render_tax_insights(report_data):
    summary = report_data.lifetime_tax_summary
    rmd = report_data.rmd_summary
    rows = report_data.yearly_tax_rows

    observations = []

    lifetime_total = float(summary.get("Lifetime Total Tax") or 0.0)
    federal = float(summary.get("Lifetime Federal Income Tax") or 0.0)
    state = float(summary.get("Lifetime State Income Tax") or 0.0)
    payroll = float(summary.get("Lifetime Payroll Tax") or 0.0)

    #
    # Overall tax burden
    #

    if lifetime_total > 0:
        observations.append(
            f"Federal income taxes account for {100.0 * federal / lifetime_total:.1f}% of lifetime taxes."
        )

        observations.append(
            f"State income taxes account for {100.0 * state / lifetime_total:.1f}% of lifetime taxes."
        )

        observations.append(
            f"Payroll taxes account for {100.0 * payroll / lifetime_total:.1f}% of lifetime taxes."
        )

    effective_rate = summary.get("Lifetime Effective Federal Income Tax Rate")

    if effective_rate is not None:
        observations.append(
            f"The lifetime effective federal income tax rate is {effective_rate * 100.0:.2f}%."
        )

    #
    # Payroll taxes
    #

    if payroll > 0.0:
        observations.append(
            "Payroll taxes decline and eventually disappear once earned employment income ends."
        )

    #
    # Required Minimum Distributions
    #

    first_rmd = rmd.get("First RMD Year")
    husband_first_rmd = rmd.get("Husband First RMD Year")
    wife_first_rmd = rmd.get("Wife First RMD Year")

    if first_rmd:
        observations.append(
            f"Required Minimum Distributions begin in {first_rmd}."
        )

    elif husband_first_rmd and wife_first_rmd:
        if husband_first_rmd == wife_first_rmd:
            observations.append(
                f"Required Minimum Distributions begin for both you and your spouse "
                f"in {husband_first_rmd}."
            )
        else:
            observations.append(
                f"Required Minimum Distributions begin for you in "
                f"{husband_first_rmd} and for your spouse in {wife_first_rmd}."
            )

    elif husband_first_rmd:
        observations.append(
            f"Required Minimum Distributions begin for you in "
            f"{husband_first_rmd}."
        )

    elif wife_first_rmd:
        observations.append(
            f"Required Minimum Distributions begin for your spouse in "
            f"{wife_first_rmd}."
        )

    if first_rmd or husband_first_rmd or wife_first_rmd:
        observations.append(
            "RMDs increase taxable retirement income to the extent they are not satisfied by QCDs."
        )

    #
    # Annual characteristics
    #

    if rows:
        highest = max(rows, key=lambda r: r["Total Taxes"])

        observations.append(
            f"The largest annual tax bill occurs in {highest['Year']} "
            f"(${highest['Total Taxes']:,.0f})."
        )

    #
    # Tax-free and taxable retirement assets
    #

    if float(report_data.roth_summary.get("Total Roth Withdrawals") or 0.0) > 0.0:
        observations.append(
            "Roth withdrawals provide tax-free retirement income under the current simulation model."
        )

    if float(report_data.hsa_summary.get("Qualified HSA Withdrawals") or 0.0) > 0.0:
        observations.append(
            "Qualified HSA withdrawals fund modeled HSA-eligible medical expenses without increasing ordinary taxable income."
        )

    if float(report_data.hsa_summary.get("Taxable HSA Withdrawals") or 0.0) > 0.0:
        observations.append(
            "HSA withdrawals used for general household funding increase ordinary taxable income under the current simulation model."
        )

    html = "\n".join(
        f"<li>{_safe(item)}</li>"
        for item in observations
    )

    return f"""
<section>
    <h2>Tax Insights</h2>
    <p class="section-intro">
        This section summarizes the most important tax characteristics of the
        simulation and explains why they occurred. These observations are
        generated directly from the simulation results.
    </p>

    <ul>
        {html}
    </ul>

</section>
"""


def _render_warnings(report_data):
    if not report_data.warnings:
        return ""

    items = "\n".join(f"<li>{_safe(w)}</li>" for w in report_data.warnings)

    return f"""
<section>
    <h2>Warnings</h2>
    <ul class="warnings">
        {items}
    </ul>
</section>
"""


def _build_tax_plot_assets(report_data, output_folder, safe_id):
    rows = report_data.yearly_tax_rows or []

    if not rows:
        return {}

    return {
        "tax_by_year": {
            "path": save_tax_by_year_report_plot(
                output_folder,
                "tax_by_year.png",
                rows,
            ),
            "title": "Taxes by Year",
            "alt": "Taxes by year",
        },
        "effective_tax_rate": {
            "path": save_effective_tax_rate_report_plot(
                output_folder,
                "effective_tax_rate.png",
                rows,
            ),
            "title": "Effective Federal Income Tax Rate by Year",
            "alt": "Effective federal income tax rate by year",
        },
        "taxable_retirement_income_sources": {
            "path": save_taxable_income_source_report_plot(
                output_folder,
                "taxable_retirement_income_sources.png",
                rows,
            ),
            "title": "Taxable Retirement Income Sources by Year",
            "alt": "Taxable retirement income sources by year",
        },
    }


def _render_tax_plots(plot_assets, output_folder):
    if not plot_assets:
        return ""

    cards = []

    for key in [
        "tax_by_year",
        "effective_tax_rate",
        "taxable_retirement_income_sources",
    ]:
        asset = plot_assets.get(key)

        if not asset or not asset.get("path"):
            continue

        image_src = os.path.relpath(asset["path"], start=output_folder)

        cards.append(f"""
        <div class="plot-card">
            <h3>{_safe(asset.get("title", "Tax Plot"))}</h3>
            <img src="{_safe(image_src)}" alt="{_safe(asset.get("alt", "Tax plot"))}">
        </div>
        """)

    if not cards:
        return ""

    return f"""
<section>
    <h2>Tax Visuals</h2>
    <p class="section-intro">
        These charts show how estimated taxes and taxable retirement income sources change over time.
    </p>
    <div class="plot-stack">
        {''.join(cards)}
    </div>
</section>
"""


def _write_yearly_tax_csv(report_data, output_folder, safe_id):
    filename = os.path.join(
        output_folder,
        f"tax_year_by_year_{safe_id}.csv",
    )

    rows = report_data.yearly_tax_rows

    if not rows:
        return

    columns = list(rows[0].keys())

    with open(filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=columns,
        )

        header_row = {}
        for column in columns:
            header_row[column] = PERSON_LABELS.get(column, column)

        writer.writerow(header_row)

        for row in rows:
            writer.writerow(row)


def _write_summary_csv(report_data, output_folder, safe_id):
    filename = os.path.join(
        output_folder,
        f"tax_lifetime_summary_{safe_id}.csv",
    )

    with open(filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)

        writer.writerow(["Statistic", "Value"])

        for key, value in report_data.lifetime_tax_summary.items():
            writer.writerow([key, value])

        writer.writerow([])
        writer.writerow(["Medicare / IRMAA", "Value"])

        for key, value in report_data.medicare_summary.items():
            writer.writerow([key, value])


def _write_tax_source_csv(report_data, output_folder, safe_id):
    filename = os.path.join(
        output_folder,
        f"tax_source_breakdown_{safe_id}.csv",
    )

    with open(filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)

        writer.writerow(["Income Source", "Amount"])

        for key, value in report_data.tax_source_summary.items():
            writer.writerow([key, value])

def generate_tax_report(report_data) -> ReportResult:
    if isinstance(report_data, dict):
        report_data = TaxReportData(**report_data)

    output_folder = get_report_output_folder()
    os.makedirs(output_folder, exist_ok=True)

    report_id = report_data.report_metadata.get("Report ID", "tax_report")
    safe_id = safe_report_id(report_id)

    report_path = os.path.join(
        output_folder,
        f"tax_report_{safe_id}.html",
    )

    asset_folder = os.path.join(
        output_folder,
        f"tax_report_{safe_id}_assets",
    )

    report_options = report_data.report_options or {}

    sections = report_options.get("sections", {})
    output = report_options.get("output", {})

    if output.get("generate_csv", True):
        try:
            _write_yearly_tax_csv(report_data, output_folder, safe_id)
            _write_summary_csv(report_data, output_folder, safe_id)
            _write_tax_source_csv(report_data, output_folder, safe_id)
        except OSError as exc:
            return ReportResult(
                success=False, report_path=None, output_folder=output_folder,
                warnings=list(report_data.warnings), errors=[str(exc)],
            )

    if not output.get("generate_html", True):
        return ReportResult(
            success=True,
            report_path=None,
            output_folder=output_folder,
            warnings=list(report_data.warnings),
            errors=[],
        )

    plot_assets = _build_tax_plot_assets(
        report_data,
        asset_folder,
        safe_id,
    )

    roth_html = ""
    if sections.get("include_roth_analysis", True):
        roth_html = _render_roth_analysis(report_data)

    hsa_html = ""
    if sections.get("include_hsa_analysis", True):
        hsa_html = _render_hsa_analysis(report_data)

    rmd_html = ""
    if sections.get("include_rmd_analysis", True):
        rmd_html = _render_rmd_analysis(report_data)

    insights_html = _render_tax_insights(report_data)

    html_text = f"""<!doctype html>
<html>
<head>
    <meta charset="utf-8">
    <title>WARPSimLab Tax and Medicare Report</title>

    <style>
    {render_base_css()}

    .summary-card .kv-table th {{
        width: auto;
        white-space: nowrap;
        padding-right: 16px;
    }}

    .summary-card .kv-table td {{
        width: 1%;
        white-space: nowrap;
        text-align: right;
    }}

    .tax-breakdown .kv-table tr:not(.emphasis-row) th {{
        font-weight: normal;
    }}

    .tax-subtotal th,
    .tax-subtotal td {{
        background: #f2f2f2;
    }}

    .kv-table .tax-component th {{
        padding-left: 24px;
    }}

    .kv-table .tax-spacer td {{
        height: 14px;
        padding: 0;
        border: none;
    }}

    @media screen {{
        .irmaa-status .kv-table td {{
            width: auto;
            white-space: normal;
            overflow-wrap: anywhere;
        }}
    }}

    h3.irmaa-projection {{
        margin-top: 28px;
    }}

    .wide-table {{
        font-size: 13px;
    }}

    .wide-table td:not(:first-child),
    .wide-table th:not(:first-child) {{
        text-align: right;
    }}

    .wide-table thead th {{
        position: sticky;
        top: 0;
        z-index: 2;
        background: #f0f0f0;
    }}

    </style>
</head>
<body>
    <main class="report-page">

        {render_report_header(
            report_data,
            title="Tax and Medicare Report",
            market_wording="simulated market conditions",
        )}

        {_render_highlights(report_data)}

        {_render_tax_overview(report_data)}

        {_render_tax_model_limitations(report_data)}

        {_render_tax_settings(report_data)}

        {_render_lifetime_tax_summary(report_data)}

        {_render_medicare_summary(report_data)}

        {_render_irmaa_analysis(report_data)}

        {insights_html}

        {_render_tax_plots(plot_assets, output_folder)}

        {_render_tax_source_summary(report_data)}

        {rmd_html}

        {roth_html}

        {hsa_html}

        {_render_yearly_tax_table(report_data)}

        {_render_warnings(report_data)}

        {render_footer()}

    </main>
</body>
</html>
"""

    try:
        with open(report_path, "w", encoding="utf-8") as f:
            f.write(html_text)

        if output.get("open_report_in_browser", False):
            open_html_report_in_browser(report_path)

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