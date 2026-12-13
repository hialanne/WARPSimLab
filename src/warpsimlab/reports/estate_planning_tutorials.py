# estate_planning_tutorials.py

# Reserved for future estate planning tutorials. Not currently generated.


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
        </p>
        <p>
            Use the Tax and Medicare Report, Year-by-Year Details Report, and portfolio and income
            plots for additional detail. The primary estate projection is deterministic.
            Optional Monte Carlo analysis and separate risk reports examine market uncertainty
            using investment portfolio assets.
        </p>
        <p>
            A larger estate, lower taxes, greater lifetime spending and lower financial risk can be
            competing objectives. The projected estate is neither a guarantee of future wealth nor
            an estimate of any beneficiary's after-tax inheritance.
        </p>
    </div>
</section>
"""


def _render_tutorial_css():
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
"""
