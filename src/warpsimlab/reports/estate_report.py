# estate_report.py

import os

from src.warpsimlab.reports.report_data import ReportResult, EstateReportData
from src.warpsimlab.reports.report_common import (
    safe as _safe, get_report_output_folder, safe_report_id, render_report_header,
    render_footer, render_base_css, open_html_report_in_browser
)


def _fmt_currency(value):
    if value is None:
        return "Not included"

    if value < 0.0:
        return f"-${abs(value):,.0f}"

    return f"${value:,.0f}"


def _render_estate_overview(report_data):
    metadata = report_data.report_metadata
    summary = report_data.estate_summary
    end_year = metadata["Projection End Year"]
    end_condition = metadata["End Condition"]

    if end_condition == "Final modeled death":
        description = f"Projected estate value at the final modeled death in {end_year}."
    else:
        description = (
            f"The simulation ends in {end_year} without reaching the final modeled death. "
            "These values represent remaining assets rather than an estate at death."
        )

    return f"""
<section>
    <h2>Estate Overview</h2>

    <div class="estate-total">
        <div class="estate-total-label">Total Modeled Assets</div>
        <div class="estate-total-value">{_safe(_fmt_currency(summary["Total Assets"]))}</div>
        <p>{_safe(description)}</p>
        <p>{_safe(metadata["Report Basis"])}</p>
    </div>

    <div class="card-grid two-col">
        <div class="highlight-card">
            <div class="highlight-label">Investment Portfolio</div>
            <div class="highlight-value">{_safe(_fmt_currency(summary["Portfolio Value"]))}</div>
        </div>
        <div class="highlight-card">
            <div class="highlight-label">Real Estate</div>
            <div class="highlight-value">{_safe(_fmt_currency(summary["Real Estate"]))}</div>
        </div>
    </div>

    <p class="section-intro">
        All asset values are presented before estate taxes, inheritance taxes,
        and any taxes payable by beneficiaries. Only assets modeled by
        WARPSimLab are included. These values do not necessarily represent
        the complete legal estate.
    </p>
</section>
"""


def _render_estate_composition_chart(entries, total_assets):
    if total_assets <= 0.0:
        return """
        <div class="estate-chart-empty">
            No positive estate balance to display.
        </div>
        """

    component_total = 0.0

    for label, value, color in entries:
        if value is not None:
            if value < 0.0:
                return "<p>Asset composition chart unavailable for negative balances.</p>"

            component_total += value

    if abs(component_total - total_assets) > 0.01:
        return "<p>Asset composition chart unavailable because asset totals do not reconcile.</p>"

    segments = []
    offset = 0.0

    for label, value, color in entries:
        if value is None or value <= 0.0:
            continue

        percentage = 100.0 * value / total_assets
        remaining = 100.0 - percentage

        segments.append(f"""
            <circle cx="150" cy="150" r="105"
                pathLength="100"
                fill="none"
                stroke="{color}"
                stroke-width="55"
                stroke-dasharray="{percentage:.8f} {remaining:.8f}"
                stroke-dashoffset="{-offset:.8f}"
                transform="rotate(-90 150 150)">
                <title>{_safe(label)}: {_safe(_fmt_currency(value))} ({percentage:.1f}%)</title>
            </circle>
        """)

        offset += percentage

    chart_segments = "\n".join(segments)

    return f"""
    <svg viewBox="0 0 300 300" class="estate-chart"
         role="img" aria-label="Estate composition by asset category">

        {chart_segments}

        <text x="150" y="143" text-anchor="middle"
              font-size="20" font-weight="bold" fill="#333">
            Estate
        </text>

        <text x="150" y="166" text-anchor="middle"
              font-size="14" fill="#666">
            Composition
        </text>
    </svg>
    """


def _render_estate_summary(report_data):
    summary = report_data.estate_summary
    total_assets = summary["Total Assets"]

    entries = [
        ("Tax-Deferred Assets", summary["Pre-Tax Assets"], "#4e79a7"),
        ("Taxable Assets", summary["Post-Tax Assets"], "#e0ad4f"),
        ("Roth Assets", summary["Roth Assets"], "#59a14f"),
        ("Health Savings Accounts", summary["HSA Assets"], "#76b7b2"),
        ("Real Estate", summary["Real Estate"], "#9c82b5"),
    ]

    chart = _render_estate_composition_chart(entries, total_assets)

    table_entries = entries.copy()
    table_entries.insert(4, ("Total Portfolio Value", summary["Portfolio Value"], None))
    table_entries.append(("Total Modeled Assets", total_assets, None))

    rows = []

    for label, value, color in table_entries:
        percentage_text = "N/A"

        if value is not None and total_assets > 0.0:
            percentage_text = f"{100.0 * value / total_assets:.1f}%"

        row_class = ""

        if label in {"Total Portfolio Value", "Total Modeled Assets"}:
            row_class = " class='emphasis-row'"

        color_marker = ""

        if color is not None:
            color_marker = f'<span class="estate-color-marker" style="background-color: {color};"></span>'

        rows.append(
            f"<tr{row_class}>"
            f"<th>{color_marker}{_safe(label)}</th>"
            f"<td>{_safe(_fmt_currency(value))}</td>"
            f"<td>{_safe(percentage_text)}</td>"
            "</tr>"
        )

    table_rows = "\n".join(rows)

    return f"""
<section>
    <h2>Estate Composition</h2>

    <p class="section-intro">
        The composition of an estate can be as important as its total value.
        Different account types may have substantially different tax consequences
        for beneficiaries.
    </p>

    <div class="estate-composition-grid">
        <div class="estate-chart-container">
            {chart}
        </div>

        <div>
            <table class="wide-table estate-composition-table">
                <thead>
                    <tr>
                        <th>Asset Category</th>
                        <th>Value</th>
                        <th>Percentage</th>
                    </tr>
                </thead>
                <tbody>
                    {table_rows}
                </tbody>
            </table>
        </div>
    </div>

    <p class="section-intro">
        Percentages represent each asset category's share of total modeled assets.
        Portfolio and estate totals are shown separately.
        Percentages may not sum to exactly 100% due to rounding.
    </p>
</section>
"""


def _render_lifetime_financial_summary(report_data):
    summary = report_data.lifetime_financial_summary
    report_basis = report_data.report_metadata["Report Basis"]

    cards = []

    for title, statistics in summary.items():
        rows = []

        for label, value in statistics.items():
            row_class = ""

            if label in {"Total Taxes", "Total Medicare Costs"}:
                row_class = " class='emphasis-row'"

            rows.append(
                f"<tr{row_class}><th>{_safe(label)}</th>"
                f"<td>{_safe(_fmt_currency(value))}</td></tr>"
            )

        table_rows = "\n".join(rows)

        cards.append(f"""
        <div class="summary-card">
            <h3>{_safe(title)}</h3>
            <table class="kv-table">
                <tbody>
                    {table_rows}
                </tbody>
            </table>
        </div>
        """)

    card_html = "\n".join(cards)

    return f"""
<section>
    <h2>Lifetime Financial Summary</h2>

    <p class="section-intro">
        This section summarizes financial activity over the modeled projection period.
        These statistics provide context for understanding the projected estate
        and comparing alternative financial scenarios.
    </p>

    <p class="section-intro">
        <strong>Dollar Basis:</strong> {_safe(report_basis)}.
        When nominal dollars are selected, lifetime totals are sums of
        undiscounted annual amounts.
    </p>

    <div class="card-grid two-col">
        {card_html}
    </div>

    <h3>Understanding These Statistics</h3>

    <ul>
        <li>
            Household expenses represent modeled expenses, not necessarily
            amounts successfully funded. Expenses are not explicitly modeled
            during years using retirement withdrawal mode.
        </li>
        <li>
            Total taxes include modeled federal income, state income and
            payroll taxes. Medicare costs and IRMAA are reported separately.
        </li>
        <li>
            Required Minimum Distributions are shown before Qualified
            Charitable Distribution offsets. QCDs may satisfy part or all
            of an RMD and should not be added to required RMDs to determine
            total distributions.
        </li>
        <li>
            Qualified Charitable Distributions are reported separately.
            Other charitable contributions entered as household expenses
            are not separately identified.
        </li>
        <li>
            Roth conversions transfer assets between account types.
            They are not household spending or spendable income.
        </li>
        <li>
            These statistics summarize selected financial activities.
            They are not intended to constitute a complete reconciliation
            of the initial portfolio with the projected estate.
        </li>
    </ul>
</section>
"""


def _render_inherited_assets():
    return """
<section class="estate-education">
    <h2>Understanding Inherited Assets</h2>

    <p class="section-intro">
        Equal asset balances do not necessarily provide equal after-tax inheritances.
        The account type, beneficiary and applicable tax rules all matter.
    </p>

    <div class="estate-education-topic">
        <h3>Tax-Deferred Retirement Accounts</h3>
        <p>
            Previously untaxed amounts in traditional IRAs and 401(k)s are generally taxable as
            ordinary income when distributed to individual beneficiaries. Many non-spouse
            beneficiaries must empty inherited accounts within ten years, and annual required
            distributions may also apply; this can concentrate taxable income during working years.
            Surviving spouses and certain other beneficiaries have additional options.
        </p>
    </div>

    <div class="estate-education-topic">
        <h3>Taxable Investment Accounts</h3>
        <p>
            Inherited stocks, bonds and other taxable investments often receive a cost basis
            adjustment to their fair market value at death (a step-up or step-down in basis).
            This can eliminate tax on unrealized gains accumulated during the original owner's
            lifetime, although ownership arrangements and exceptions affect the adjustment.
        </p>

        <div class="summary-card estate-basis-example">
            <h3>Example: Understanding a Step-Up in Basis</h3>

            <p>
                Assume an investment originally purchased for $100,000 is
                worth $400,000 when its owner dies.
            </p>

            <div class="estate-basis-label">
                Investment value immediately before inheritance
            </div>

            <div class="estate-basis-bar">
                <div class="estate-basis-original">
                    $100,000
                </div>
                <div class="estate-basis-gain">
                    $300,000 Appreciation
                </div>
            </div>

            <div class="estate-basis-label">
                Investment value after the assumed basis adjustment
            </div>

            <div class="estate-basis-bar">
                <div class="estate-basis-adjusted">
                    $400,000 Adjusted Cost Basis
                </div>
            </div>

            <table class="kv-table">
                <tbody>
                    <tr>
                        <th>Inherited Investment Value</th>
                        <td>$400,000</td>
                    </tr>
                    <tr>
                        <th>Adjusted Cost Basis</th>
                        <td>$400,000</td>
                    </tr>
                    <tr>
                        <th>Immediate Sale Price</th>
                        <td>$400,000</td>
                    </tr>
                    <tr class="emphasis-row">
                        <th>Taxable Capital Gain</th>
                        <td>$0</td>
                    </tr>
                </tbody>
            </table>

            <p class="section-intro">
                This simplified example assumes the entire investment qualifies
                for the basis adjustment and is sold without transaction costs.
                It is independent of your WARPSimLab simulation results.
            </p>
        </div>
    </div>

    <div class="estate-education-topic">
        <h3>Roth Retirement Accounts</h3>
        <p>
            Qualified withdrawals from inherited Roth accounts are generally free of federal
            income tax, although distribution deadlines and five-year rules may apply.
            Roth assets can be valuable to individual beneficiaries, but the taxes paid on
            lifetime conversions must also be considered.
        </p>
    </div>

    <div class="estate-education-topic">
        <h3>Health Savings Accounts (HSAs)</h3>
        <p>
            A designated surviving spouse can continue an inherited HSA as their own. For other
            individual beneficiaries the account generally ceases to be an HSA and its value
            becomes taxable in the year of death; if the estate is the beneficiary, the value
            is generally included on the owner's final income tax return.
            Certain medical expenses of the deceased paid within one year can reduce the taxable
            amount for a non-estate beneficiary.
        </p>
    </div>

    <div class="estate-education-topic">
        <h3>Real Estate</h3>
        <p>
            Inherited real estate generally receives a basis adjustment like taxable investments.
            Market value is not necessarily the cash a beneficiary will receive, because mortgages,
            selling expenses, ownership arrangements and the time required to sell may matter.
        </p>
    </div>

    <div class="estate-education-topic">
        <h3>Further Reading</h3>
        <ul>
            <li><a href="https://www.irs.gov/publications/p590b">IRS Publication 590-B - IRA Distributions</a></li>
            <li><a href="https://www.irs.gov/retirement-plans/plan-participant-employee/retirement-topics-beneficiary">IRS - Retirement Account Beneficiaries</a></li>
            <li><a href="https://www.irs.gov/publications/p551">IRS Publication 551 - Basis of Assets</a></li>
            <li><a href="https://www.irs.gov/publications/p969">IRS Publication 969 - Health Savings Accounts</a></li>
        </ul>
    </div>
</section>
"""


def _render_taxes_and_beneficiaries():
    return """
<section class="estate-education">
    <h2>Understanding Taxes and Beneficiaries</h2>

    <p class="section-intro">
        The projected estate is the value of modeled assets before taxes and settlement costs,
        not an estimate of the inheritance ultimately received by beneficiaries.
    </p>

    <div class="estate-education-topic">
        <h3>Taxes at and After Death</h3>
        <table class="wide-table">
            <thead>
                <tr><th>Tax</th><th>Why It Matters</th></tr>
            </thead>
            <tbody>
                <tr>
                    <th>Estate Tax</th>
                    <td>Federal and some state taxes on transfers at death, generally paid by the estate.</td>
                </tr>
                <tr>
                    <th>Inheritance Tax</th>
                    <td>Taxes imposed by certain states on inheritances, often depending on the beneficiary's relationship to the deceased. There is no general federal inheritance tax.</td>
                </tr>
                <tr>
                    <th>Income Tax</th>
                    <td>Previously untaxed retirement distributions and other taxable income may generate taxes even when no estate or inheritance tax is owed. Most inherited property itself is not federal taxable income.</td>
                </tr>
                <tr>
                    <th>Gift Tax</th>
                    <td>Federal rules on lifetime transfers can require reporting and use part of the available estate and gift tax exemption, even when no immediate tax is due.</td>
                </tr>
            </tbody>
        </table>
        <p>
            Taxable estate values depend on legal ownership, prior taxable gifts, deductions,
            credits and applicable law. See <a href="https://www.irs.gov/businesses/small-businesses-self-employed/estate-tax">IRS estate tax guidance</a>
            and <a href="https://www.irs.gov/publications/p559">Publication 559</a>.
        </p>
    </div>

    <div class="estate-education-topic">
        <h3>Who Will Inherit the Assets?</h3>
        <p>
            <strong>Surviving spouse:</strong> Transfers to a U.S. citizen spouse generally qualify
            for the federal estate tax marital deduction when requirements are met, and spouses
            have special retirement account and HSA options. Income, expenses and filing status
            may change after the first death, affecting the eventual household estate.
        </p>
        <p>
            <strong>Other individuals:</strong> Income tax rates, inherited-account distribution
            deadlines and state inheritance taxes can differ among beneficiaries. An equal division
            of account balances may therefore produce unequal after-tax inheritances.
        </p>
        <p>
            <strong>Charities:</strong> A qualifying tax-exempt charity receiving traditional IRA
            assets directly can generally receive previously untaxed dollars without the federal
            income tax an individual beneficiary would face. Qualifying charitable transfers at
            death may also reduce the taxable estate.
        </p>
        <p>
            <strong>Roth conversions and beneficiaries:</strong> Paying conversion taxes during
            life may benefit an individual who inherits Roth assets, but that particular benefit
            is generally absent for a tax-exempt charity. Conversions can still affect the owner's
            RMDs, taxes, Medicare surcharges and lifetime financial security.
        </p>
    </div>

    <div class="estate-education-topic">
        <h3>Charitable Giving and Estate Planning Tools</h3>
        <p class="section-intro">
            These are tools worth knowing about, not recommendations to use them. Each has
            eligibility, tax or administrative requirements that should be investigated separately.
        </p>
        <p>
            <strong>Qualified Charitable Distribution (QCD):</strong> An eligible direct IRA
            transfer to a qualifying charity that can exclude otherwise taxable income and satisfy
            RMD requirements. For eligible IRA owners age 70.5 or older, this may support lifetime
            giving without the taxable income associated with an ordinary withdrawal.
            <a href="https://www.irs.gov/publications/p590b">Learn more (IRS)</a>.
        </p>
        <p>
            <strong>Donor-Advised Fund (DAF):</strong> A charitable account owned by a sponsoring
            organization, funded by irrevocable gifts, from which donors may recommend grants to
            eligible charities over time. Naming the sponsoring organization as an IRA beneficiary
            can allow previously untaxed retirement assets to support multiple charities after death,
            including through successor grant advisers where permitted by the sponsor.
            QCDs cannot fund a DAF.
            <a href="https://www.irs.gov/charities-non-profits/charitable-organizations/donor-advised-funds">Learn more (IRS)</a>;
            <a href="https://www.fidelitycharitable.org/guidance/philanthropy/donating-retirement-assets-to-charity.html">retirement account beneficiary example (Fidelity Charitable)</a>.
        </p>
        <p>
            <strong>Donation of appreciated securities:</strong> Transferring appreciated investments
            directly to an eligible charity or DAF rather than selling them first. Qualifying gifts
            can avoid realization of capital gains and may qualify for a charitable deduction.
            <a href="https://www.irs.gov/publications/p526">Learn more (IRS)</a>.
        </p>
        <p>
            <strong>Charitable beneficiary designation:</strong> Naming a charity directly as the
            recipient of all or part of a retirement account or other designated asset. This can
            direct previously untaxed assets to charity without the ordinary income taxation
            generally faced by individual beneficiaries.
            <a href="https://plannedgiving.yale.edu/what-you-can-give/retirement-assets">Learn more (Yale University)</a>.
        </p>
        <p>
            <strong>Charitable bequest:</strong> A gift of a specified amount, asset or share of an
            estate through a will or trust. This can preserve access to assets during life while
            providing a future gift, though the transfer structure affects tax treatment.
        </p>
        <p>
            <strong>Charitable Remainder Trust (CRT):</strong> An irrevocable trust that pays income
            to designated non-charitable beneficiaries before the remaining assets go to charity.
            It can combine a future charitable gift with lifetime or term-limited income.
            <a href="https://www.irs.gov/charities-non-profits/charitable-remainder-trusts">Learn more (IRS)</a>.
        </p>
        <p>
            <strong>Charitable Gift Annuity (CGA):</strong> A contribution to a charity in exchange
            for contractual payments, typically for life. It can combine charitable giving with
            predictable income, subject to the issuing charity's ability to meet its obligations.
        </p>
        <p>
            <strong>Charitable Lead Trust (CLT):</strong> A trust that makes payments to charity for
            a specified period before transferring the remaining assets to non-charitable beneficiaries.
            It can combine current charitable support with a future transfer to family or others.
            <a href="https://www.irs.gov/statistics/soi-tax-stats-split-interest-trust-study-metadata">Learn more (IRS)</a>.
        </p>
    </div>

    <div class="estate-education-topic">
        <h3>Other Estate Planning Concepts</h3>
        <p>
            <strong>Lifetime gifts versus inheritance:</strong> Assets given during life generally
            carry the donor's basis for gain purposes, whereas many inherited assets receive a basis
            adjustment. The timing of gifts can affect both the recipient's taxes and the donor's
            remaining resources. <a href="https://www.irs.gov/publications/p551">Learn more (IRS)</a>.
        </p>
        <p>
            <strong>Beneficiary designations and transfer-on-death arrangements:</strong> These name
            recipients directly for eligible accounts or property, often outside probate. They can
            operate independently of a will, making coordination with other estate documents important.
        </p>
        <p>
            <strong>Wills, trusts and probate:</strong> A will directs distribution of probate assets;
            a properly funded revocable living trust can manage and transfer assets outside probate.
            These arrangements can affect administration, timing and costs, but a revocable trust
            does not by itself eliminate estate taxes.
            <a href="https://www.americanbar.org/groups/public_education/resources/law_issues_for_consumers/wills/estate-planning-information/">Learn more (American Bar Association)</a>.
        </p>
        <p>
            <strong>Estate tax portability:</strong> A timely federal estate tax return and election
            can generally preserve a deceased spouse's unused federal estate and gift tax exclusion
            for the surviving spouse. This can matter even if the first estate owes no federal estate
            tax. <a href="https://www.irs.gov/businesses/small-businesses-self-employed/frequently-asked-questions-on-estate-taxes">Learn more (IRS)</a>.
        </p>
        <p>
            <strong>Life insurance:</strong> A death benefit can provide funds to dependents or other
            beneficiaries and help meet estate settlement expenses. Proceeds are generally free of
            federal income tax, but may be included in the taxable estate depending on ownership and
            other circumstances.
            <a href="https://www.irs.gov/publications/p559">Learn more (IRS)</a>.
        </p>
        <p>
            <strong>Estate liquidity:</strong> An estate with substantial real estate or other illiquid
            assets may have insufficient cash to cover debts, taxes or settlement costs without selling
            property. Total estate value and available cash are different measures.
        </p>
        <p>
            <strong>Long-term care:</strong> Extended home care, assisted living or nursing care can
            consume a substantial portion of assets intended for beneficiaries. Exploring additional
            late-life expenses can reveal how sensitive a projected estate is to these costs.
            <a href="https://www.nia.nih.gov/health/long-term-care/paying-long-term-care">Learn more (National Institute on Aging)</a>.
        </p>
    </div>

    <div class="estate-education-topic">
        <h3>Scope and Limitations</h3>
        <p>
            WARPSimLab models household finances, including QCDs when enabled. It does not model
            DAF grantmaking, charitable trusts, legal ownership, estate settlement, beneficiary
            distributions or estate, inheritance and beneficiary taxes. The other tools described
            here are educational concepts, not additional simulation features.
        </p>
        <p class="section-intro">
            These explanations summarize general U.S. rules as of December 2026. Laws, eligibility
            and individual circumstances may differ at death. Consult the linked resources and
            appropriate tax or legal professionals for specific arrangements.
        </p>
    </div>
</section>
"""


def _render_exploring_estate_outcomes():
    return """
<section class="estate-education">
    <h2>Exploring Estate Outcomes with WARPSimLab</h2>

    <p class="section-intro">
        Use alternative simulations to investigate how lifetime financial decisions affect taxes,
        spending, financial security and the assets remaining at death. These experiments are
        intended to reveal tradeoffs, not identify an optimal strategy.
    </p>

    <div class="estate-education-topic">
        <h3>How to Compare Scenarios</h3>
        <p>
            Save the original financial inputs and generate a baseline report. Change one assumption
            or related group of inputs, generate another report and retain both sets of inputs and
            results. Keep unrelated settings unchanged, including real estate inclusion, and use
            real dollars when comparing purchasing power across different inflation assumptions or
            projection lengths.
        </p>
    </div>

    <div class="estate-education-topic">
        <h3>Experiments to Try</h3>
        <table class="wide-table">
            <thead>
                <tr><th>Experiment</th><th>What to Change and Examine</th></tr>
            </thead>
            <tbody>
                <tr>
                    <th>Roth Conversions</th>
                    <td>Compare no conversions with different conversion amounts or schedules. Keep spending and giving unchanged; examine lifetime taxes, RMDs, IRMAA and ending account composition in light of intended beneficiaries.</td>
                </tr>
                <tr>
                    <th>Qualified Charitable Distributions</th>
                    <td>In expense mode, compare ordinary charitable expenses with equivalent QCDs. Remove the replaced gifts from expenses and verify that actual modeled QCDs match the intended giving before comparing taxable RMDs, taxes, IRMAA and ending assets.</td>
                </tr>
                <tr>
                    <th>Lifetime Spending and Giving</th>
                    <td>Vary discretionary spending, planned purchases or lifetime gifts represented as expenses. Compare funded spending, financial shortfalls and ending assets rather than treating the largest estate as inherently best.</td>
                </tr>
                <tr>
                    <th>Long-Term Care</th>
                    <td>Add a period of higher late-life expenses in expense mode. Vary their timing, amount and duration to examine estate erosion and the household's ability to fund care.</td>
                </tr>
                <tr>
                    <th>Longevity and the Surviving Spouse</th>
                    <td>Vary modeled ages at death and the length of the surviving-spouse period. Use a sufficient projection horizon and compare income, expenses, taxes and estate values, recognizing that lifetime totals may cover different numbers of years.</td>
                </tr>
                <tr>
                    <th>Retirement Withdrawal Strategies</th>
                    <td>Compare available withdrawal strategies under consistent market assumptions. Examine available income, taxes, portfolio depletion and ending assets; withdrawal mode does not explicitly measure actual household spending.</td>
                </tr>
                <tr>
                    <th>Asset Allocation and Market Assumptions</th>
                    <td>Change allocation, historical assumption periods, returns or inflation one factor at a time. Compare ending assets and use portfolio risk analyses to explore uncertainty under their stated assumptions.</td>
                </tr>
                <tr>
                    <th>Sequence of Returns</th>
                    <td>Compare projections with adverse market conditions at different points in retirement using the sequence risk controls. Examine portfolio depletion, available income or shortfalls, and the final estate.</td>
                </tr>
            </tbody>
        </table>
        <p>
            Ordinary charitable contributions and lifetime gifts entered as expenses are not separately
            identified in the report. The QCD comparison does not independently calculate charitable
            deductions or other tax benefits outside the simulator's tax model.
        </p>
    </div>

    <div class="estate-education-topic">
        <h3>Interpreting the Results</h3>
        <p>
            Compare total ending assets and their composition, lifetime taxes, Medicare and IRMAA,
            retirement distributions, modeled expenses or available income, and financial shortfalls.
            Use the Tax and Medicare Report, Year-by-Year Details Report, and portfolio and income
            plots for additional detail. The current Estate Report is deterministic; separate risk
            analyses examine market uncertainty and may exclude real estate.
        </p>
        <p>
            A larger estate, lower taxes, greater lifetime spending and lower financial risk can be
            competing objectives. The projected estate is neither a guarantee of future wealth nor
            an estimate of any beneficiary's after-tax inheritance.
        </p>
    </div>
</section>
"""


def _render_estate_css():
    return """
.estate-total {
    border: 1px solid #bbb;
    border-top: 5px solid #2e7d32;
    border-radius: 7px;
    background: #f5f7fa;
    padding: 24px;
    text-align: center;
}

.estate-total-label {
    font-size: 20px;
    font-weight: 600;
    color: #2e7d32;
}

.estate-total-value {
    font-size: 44px;
    font-weight: bold;
    margin: 8px 0;
    color: #222;
}

.estate-total p {
    margin: 5px 0;
    color: #444;
}

.estate-composition-grid {
    display: grid;
    grid-template-columns: 1fr 1.6fr;
    align-items: center;
    gap: 20px;
    margin: 20px 0;
}

.estate-chart-container {
    text-align: center;
}

.estate-chart {
    width: 100%;
    max-width: 320px;
    height: auto;
}

.estate-chart-empty {
    padding: 30px;
    color: #666;
    text-align: center;
}

.estate-color-marker {
    display: inline-block;
    width: 12px;
    height: 12px;
    margin-right: 8px;
    border-radius: 2px;
}

.estate-composition-table {
    margin-top: 0;
}

.estate-composition-table td {
    text-align: right;
    white-space: nowrap;
}

.estate-education {
    page-break-inside: auto;
    break-inside: auto;
}

.estate-education-topic {
    margin-top: 24px;
    margin-bottom: 24px;
}

.estate-education-topic h3 {
    padding-bottom: 5px;
    border-bottom: 1px solid #ddd;
}

.estate-education-topic li {
    margin-bottom: 6px;
}

.estate-basis-example {
    margin: 20px 0;
    page-break-inside: avoid;
    break-inside: avoid;
}

.estate-basis-label {
    font-weight: 600;
    margin-top: 16px;
    margin-bottom: 6px;
}

.estate-basis-bar {
    display: flex;
    min-height: 42px;
    margin-bottom: 14px;
    border-radius: 4px;
    overflow: hidden;
    color: white;
    font-size: 14px;
    font-weight: 600;
}

.estate-basis-original,
.estate-basis-gain,
.estate-basis-adjusted {
    display: flex;
    align-items: center;
    justify-content: center;
    text-align: center;
    padding: 6px;
    box-sizing: border-box;
}

.estate-basis-original {
    width: 25%;
    background: #4e79a7;
}

.estate-basis-gain {
    width: 75%;
    background: #59a14f;
}

.estate-basis-adjusted {
    width: 100%;
    background: #4e79a7;
}

.estate-basis-example table {
    margin-top: 20px;
}

.estate-basis-example .section-intro {
    margin-top: 14px;
    margin-bottom: 0;
}

@media screen and (max-width: 700px) {
    .estate-composition-grid {
        grid-template-columns: 1fr;
    }

    .estate-total-value {
        font-size: 34px;
    }
}
"""


def generate_estate_report(report_data) -> ReportResult:
    if isinstance(report_data, dict):
        report_data = EstateReportData(**report_data)

    output_folder = get_report_output_folder()
    report_id = report_data.report_metadata["Report ID"]
    safe_id = safe_report_id(report_id)
    report_path = os.path.join(output_folder, f"estate_report_{safe_id}.html")

    output = report_data.report_options["output"]

    if not output["generate_html"]:
        return ReportResult(success=True, output_folder=output_folder)

    html_text = f"""<!doctype html>
<html>
<head>
    <meta charset="utf-8">
    <title>WARPSimLab Estate Report</title>

    <style>
    {render_base_css()}
    {_render_estate_css()}
    </style>
</head>
<body>
    <main class="report-page">

        {render_report_header(report_data, title="Estate Report")}

        {_render_estate_overview(report_data)}

        {_render_estate_summary(report_data)}

        {_render_lifetime_financial_summary(report_data)}

        {_render_inherited_assets()}

        {_render_taxes_and_beneficiaries()}

        {_render_exploring_estate_outcomes()}

        {render_footer()}

    </main>
</body>
</html>
"""

    try:
        os.makedirs(output_folder, exist_ok=True)

        with open(report_path, "w", encoding="utf-8") as f:
            f.write(html_text)

        if output["open_report_in_browser"]:
            open_html_report_in_browser(report_path)

        return ReportResult(
            success=True, report_path=report_path, output_folder=output_folder,
            warnings=list(report_data.warnings)
        )

    except OSError as exc:
        return ReportResult(
            success=False, output_folder=output_folder,
            warnings=list(report_data.warnings), errors=[str(exc)]
        )