# estate_planning_reference.py

import os

from src.warpsimlab.reports.report_common import render_base_css, render_footer


ESTATE_PLANNING_REFERENCE_FILENAME = "estate_planning_reference.html"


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
        <p>
            <strong>Federal estate and gift tax exclusions:</strong> The annual gift tax exclusion
            allows a person to give qualifying gifts up to a specified amount to each recipient
            each year without using their lifetime estate and gift tax exclusion. Gifts above
            the annual exclusion may require a gift tax return and reduce the exclusion available
            at death, even when no gift tax is immediately due. Both amounts can change over time.
            <a href="https://www.irs.gov/businesses/small-businesses-self-employed/whats-new-estate-and-gift-tax">Current exclusion amounts (IRS)</a>.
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
            Primary beneficiaries are first in line to inherit; contingent beneficiaries generally
            inherit if no primary beneficiary can receive the assets.
            <a href="https://www.investor.gov/additional-resources/information/seniors/transferring-assets">Learn more (SEC)</a>.
        </p>
        <p>
            <strong>Joint ownership:</strong> Property held jointly with rights of survivorship
            generally passes to the surviving owner outside probate. A share held as a tenant in
            common generally passes through the deceased owner's estate unless another transfer
            arrangement applies. Ownership and state law can also affect how much of the property
            receives a cost basis adjustment at death.
            <a href="https://www.irs.gov/publications/p551">Cost basis rules (IRS)</a>.
        </p>
        <p>
            <strong>Wills:</strong> A will directs how probate assets are distributed after death,
            nominates an executor to administer the estate and can nominate guardians for minor
            children. Without a valid will, state law generally determines who inherits probate assets.
            A will does not override valid beneficiary designations or survivorship arrangements.
            <a href="https://www.americanbar.org/groups/real_property_trust_estate/resources/estate-planning/">Learn more (American Bar Association)</a>.
        </p>
        <p>
            <strong>Revocable living trusts:</strong> A revocable living trust allows its creator to
            retain control over trust assets and change or revoke the trust during life. A successor
            trustee can manage trust assets during incapacity and distribute them after death. Assets
            properly transferred into the trust generally avoid probate. A revocable trust does not
            by itself eliminate estate taxes.
            <a href="https://www.americanbar.org/groups/real_property_trust_estate/resources/estate-planning/revocable-trusts/">Learn more (American Bar Association)</a>.
        </p>
        <p>
            <strong>Irrevocable trusts:</strong> An irrevocable trust generally cannot be changed or
            revoked unilaterally by its creator. These trusts can be used to manage assets for
            beneficiaries, provide for special needs or accomplish certain tax and asset protection
            objectives. Depending on the trust terms and powers retained by the creator, transferred
            assets may be excluded from the taxable estate.
        </p>
        <p>
            <strong>Probate:</strong> Probate is the legal process for administering assets that pass
            through a deceased person's estate. It may include validating a will, appointing an estate
            representative, identifying assets, paying debts and taxes, and distributing remaining
            property. The process, costs and time required vary by state and estate complexity.
        </p>
        <p>
            <strong>Durable financial power of attorney:</strong> This document authorizes another
            person to manage specified financial affairs, such as paying bills, managing investments
            and handling property. A durable power of attorney remains effective during incapacity
            but generally ends at death.
        </p>
        <p>
            <strong>Advance healthcare directives:</strong> A living will records preferences for
            medical treatment, while a healthcare power of attorney names someone to make healthcare
            decisions when the individual cannot do so. These documents can help family members and
            medical providers understand and carry out the individual's wishes.
            <a href="https://www.americanbar.org/groups/real_property_trust_estate/resources/estate-planning/">Learn more (American Bar Association)</a>.
        </p>
        <p>
            <strong>Estate tax portability:</strong> A timely federal estate tax return and election
            can generally preserve a deceased spouse's unused federal estate and gift tax exclusion
            for the surviving spouse. This can matter even if the first estate owes no federal estate
            tax. <a href="https://www.irs.gov/businesses/small-businesses-self-employed/frequently-asked-questions-on-estate-taxes">Learn more (IRS)</a>.
        </p>
        <p>
            <strong>Life insurance:</strong> Life insurance can replace lost income for a surviving
            spouse or dependents, provide an inheritance, or provide cash for debts, taxes and estate
            settlement costs without requiring the sale of other assets. Death benefits are generally
            free of federal income tax but may be included in the insured person's taxable estate,
            depending on policy ownership, the beneficiary and other circumstances.
            <a href="https://www.irs.gov/publications/p559">Tax information (IRS)</a>.
        </p>
        <p>
            Term life insurance provides coverage for a specified period. Permanent life insurance,
            including whole life and universal life, is designed to provide longer-term coverage and
            may accumulate cash value. Premiums, policy guarantees and the cost of maintaining coverage
            differ among policy types.
            <a href="https://content.naic.org/consumer/life-insurance.htm">Learn more (National Association of Insurance Commissioners)</a>.
        </p>
        <p>
            <strong>Estate liquidity:</strong> An estate with substantial real estate or other illiquid
            assets may have insufficient cash to cover debts, taxes or settlement costs without selling
            property. Total estate value and available cash are different measures.
        </p>
        <p>
            <strong>Long-term care:</strong> In-home care, assisted living, memory care and nursing
            homes can provide assistance when people can no longer live independently. Extended care
            can consume a substantial portion of retirement savings and reduce assets available to
            a surviving spouse or other beneficiaries. Care may be funded through savings, income,
            traditional long-term care insurance or life insurance policies with long-term care benefits.
            <a href="https://acl.gov/ltc/costs-and-who-pays/what-is-long-term-care-insurance">Insurance information (Administration for Community Living)</a>.
        </p>
        <p>
            Medicare may cover qualifying short-term skilled nursing or rehabilitation but generally
            does not cover ongoing custodial long-term care. Medicaid may cover long-term care for
            people who meet state eligibility requirements. After a recipient dies, Medicaid estate
            recovery may apply to certain benefits, subject to protections and exceptions.
            <a href="https://www.medicare.gov/coverage/long-term-care">Medicare coverage</a>;
            <a href="https://www.medicaid.gov/medicaid/eligibility-policy/estate-recovery">Medicaid estate recovery</a>.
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


def _render_reference_css():
    return """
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
"""


def _render_reference_header():
    return """
<section class="report-header">
    <h1>
        <span class="brand-name">WARPSimLab</span> Estate Planning Reference
    </h1>
    <div class="brand-website">warpsimlab.org</div>
    <div class="disclaimer">
        <p>This document is intended solely for educational purposes.</p>
        <p>It is not financial, investment, tax, legal, retirement, or other professional advice.</p>
    </div>
</section>
"""


def generate_estate_planning_reference(output_folder):
    reference_path = os.path.join(output_folder, ESTATE_PLANNING_REFERENCE_FILENAME)

    html_text = f"""<!doctype html>
<html>
<head>
    <meta charset="utf-8">
    <title>WARPSimLab Estate Planning Reference</title>

    <style>
    {render_base_css()}
    {_render_reference_css()}
    </style>
</head>
<body>
    <main class="report-page">

        {_render_reference_header()}

        {_render_inherited_assets()}

        {_render_taxes_and_beneficiaries()}

        {render_footer()}

    </main>
</body>
</html>
"""

    with open(reference_path, "w", encoding="utf-8") as f:
        f.write(html_text)
