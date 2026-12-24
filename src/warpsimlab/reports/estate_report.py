# estate_report.py

import os

from src.warpsimlab.reports.report_data import ReportResult, EstateReportData
from src.warpsimlab.reports.report_common import (
    safe as _safe, get_report_output_folder, safe_report_id, render_report_header,
    render_footer, render_base_css, open_html_report_in_browser
)

from src.warpsimlab.reports.estate_planning_reference import (
    ESTATE_PLANNING_REFERENCE_FILENAME, generate_estate_planning_reference
)


def _fmt_currency(value):
    if value is None:
        return "Not included"

    if value < 0.0:
        return f"-${abs(value):,.0f}"

    return f"${value:,.0f}"


def _render_household_assumptions(metadata):
    if "Longevity Mode" not in metadata:
        return ""

    headers = []
    age_cells = []
    sex_cells = []
    death_age_cells = []

    for label in ("You", "Spouse"):
        if f"{label} Starting Age" not in metadata:
            continue

        death_age = metadata[f"{label} Modeled Death Age"]

        if death_age is None:
            death_age = "Not modeled"

        headers.append(f"<th>{label}</th>")
        age_cells.append(f'<td>{metadata[f"{label} Starting Age"]}</td>')
        sex_cells.append(f'<td>{_safe(metadata[f"{label} Sex"])}</td>')
        death_age_cells.append(f"<td>{_safe(str(death_age))}</td>")

    return f"""
    <h3>Household Assumptions</h3>

    <p>
        <strong>Simulation Horizon:</strong> {_safe(metadata["Longevity Mode"])}<br>
        <strong>Years to Simulate:</strong> {metadata["Years to Simulate"]}
    </p>

    <table class="wide-table">
        <thead>
            <tr>
                <th></th>
                {"".join(headers)}
            </tr>
        </thead>
        <tbody>
            <tr>
                <th>Starting Age</th>
                {"".join(age_cells)}
            </tr>
            <tr>
                <th>Sex</th>
                {"".join(sex_cells)}
            </tr>
            <tr>
                <th>Modeled Death Age</th>
                {"".join(death_age_cells)}
            </tr>
        </tbody>
    </table>
    """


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

    {_render_household_assumptions(metadata)}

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
        and any taxes payable by beneficiaries.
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
    composition = report_data.estate_composition
    total_assets = summary["Total Assets"]

    entries = [
        ("Tax-Deferred Assets", "Pre-Tax Assets", "#4e79a7"),
        ("Taxable Assets", "Post-Tax Assets", "#e0ad4f"),
        ("Roth Assets", "Roth Assets", "#59a14f"),
        ("Health Savings Accounts", "HSA Assets", "#76b7b2"),
        ("Real Estate", "Real Estate", "#9c82b5"),
    ]

    chart_entries = []

    for label, key, color in entries:
        chart_entries.append((label, summary[key], color))

    chart = _render_estate_composition_chart(chart_entries, total_assets)

    table_entries = entries.copy()
    table_entries.insert(4, ("Total Portfolio Value", "Portfolio Value", None))
    table_entries.append(("Total Modeled Assets", "Total Assets", None))

    if composition:
        value_headers = "<th>Real Dollars</th><th>Nominal Dollars</th>"
    else:
        value_headers = "<th>Value</th>"

    rows = []

    for label, key, color in table_entries:
        value = summary[key]
        percentage_text = "N/A"

        if value is not None and total_assets > 0.0:
            percentage_text = f"{100.0 * value / total_assets:.1f}%"

        row_class = ""

        if label in {"Total Portfolio Value", "Total Modeled Assets"}:
            row_class = " class='emphasis-row'"

        color_marker = ""

        if color is not None:
            color_marker = f'<span class="estate-color-marker" style="background-color: {color};"></span>'

        if composition:
            real_value = composition["real"][key]
            nominal_value = composition["nominal"][key]

            value_cells = (
                f"<td>{_safe(_fmt_currency(real_value))}</td>"
                f"<td>{_safe(_fmt_currency(nominal_value))}</td>"
            )
        else:
            value_cells = f"<td>{_safe(_fmt_currency(value))}</td>"

        rows.append(
            f"<tr{row_class}>"
            f"<th>{color_marker}{_safe(label)}</th>"
            f"{value_cells}"
            f"<td>{_safe(percentage_text)}</td>"
            "</tr>"
        )

    table_rows = "\n".join(rows)

    if composition:
        dollar_basis_text = (
            "Real dollars express projected asset values in starting-year purchasing power. "
            "Nominal dollars represent their future monetary values. "
            "Both columns describe the same simulated financial outcome."
        )
    else:
        dollar_basis_text = ""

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
                        {value_headers}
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
        {_safe(dollar_basis_text)}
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
        <strong>Dollar Basis:</strong> {_safe(report_basis)}
    </p>

    <div class="card-grid two-col">
        {card_html}
    </div>

    <p class="section-intro">
        Household expenses represent modeled expenses, not necessarily funded expenses.
        Required Minimum Distributions are shown before Qualified Charitable Distribution offsets.
    </p>
</section>
"""


def _render_monte_carlo_chart(analysis):
    counts = analysis["histogram_counts"]
    edges = analysis["histogram_edges"]
    percentiles = analysis["percentiles"]

    plot_left = 80
    plot_right = 800
    plot_top = 20
    plot_bottom = 230

    plot_width = plot_right - plot_left
    plot_height = plot_bottom - plot_top

    lower = edges[0]
    upper = edges[-1]

    peak_count = 0

    for count in counts:
        if count > peak_count:
            peak_count = count

    if peak_count == 0:
        return "<p>No Monte Carlo results available.</p>"

    y_limit = ((peak_count + 9) // 10) * 10

    def x_position(value):
        return plot_left + plot_width * (value - lower) / (upper - lower)

    elements = []

    # Horizontal grid lines and frequency labels.
    for count in (0, y_limit // 2, y_limit):
        y = plot_bottom - plot_height * count / y_limit

        elements.append(f"""
            <line x1="{plot_left}" y1="{y:.2f}"
                  x2="{plot_right}" y2="{y:.2f}"
                  stroke="#ddd" stroke-width="1"/>
            <text x="{plot_left - 10}" y="{y + 5:.2f}"
                  text-anchor="end" font-size="13" fill="#555">{count}</text>
        """)

    # Histogram bars.
    for index, count in enumerate(counts):
        if count == 0:
            continue

        x = x_position(edges[index])
        width = x_position(edges[index + 1]) - x - 1
        height = plot_height * count / y_limit
        y = plot_bottom - height

        range_text = (
            f"{_fmt_currency(edges[index])} to "
            f"{_fmt_currency(edges[index + 1])}: {count} simulations"
        )

        elements.append(f"""
            <rect x="{x:.2f}" y="{y:.2f}"
                  width="{width:.2f}" height="{height:.2f}"
                  fill="#4e79a7" opacity="0.85">
                <title>{_safe(range_text)}</title>
            </rect>
        """)

    # Percentile and deterministic reference markers.
    markers = (
        ("10th Percentile", percentiles["10th Percentile"], "#c65b55", "6 4"),
        ("90th Percentile", percentiles["90th Percentile"], "#c65b55", "6 4"),
        ("Median", percentiles["Median"], "#2e7d32", ""),
        ("Financial Projection", analysis["deterministic_value"], "#d49b21", ""),
    )

    for label, value, color, dash in markers:
        if value < lower or value > upper:
            continue

        x = x_position(value)
        marker_text = f"{label}: {_fmt_currency(value)}"

        elements.append(f"""
            <line x1="{x:.2f}" y1="{plot_top}"
                  x2="{x:.2f}" y2="{plot_bottom}"
                  stroke="{color}" stroke-width="2.5"
                  stroke-dasharray="{dash}">
                <title>{_safe(marker_text)}</title>
            </line>
        """)

    # Horizontal dollar axis.
    for index in range(5):
        value = lower + (upper - lower) * index / 4
        x = x_position(value)

        elements.append(f"""
            <line x1="{x:.2f}" y1="{plot_bottom}"
                  x2="{x:.2f}" y2="{plot_bottom + 6}"
                  stroke="#555"/>
            <text x="{x:.2f}" y="{plot_bottom + 23}"
                  text-anchor="middle" font-size="13" fill="#555">
                {_safe(_fmt_currency(value))}
            </text>
        """)

    chart_elements = "\n".join(elements)

    return f"""
    <svg viewBox="0 0 880 300" class="estate-mc-chart"
         role="img" aria-label="Distribution of ending portfolio values">

        {chart_elements}

        <line x1="{plot_left}" y1="{plot_bottom}"
              x2="{plot_right}" y2="{plot_bottom}" stroke="#555"/>

        <line x1="{plot_left}" y1="{plot_top}"
              x2="{plot_left}" y2="{plot_bottom}" stroke="#555"/>

        <text x="440" y="285" text-anchor="middle"
              font-size="15" fill="#333">Ending Portfolio Value</text>

        <text x="20" y="125" text-anchor="middle"
              transform="rotate(-90 20 125)"
              font-size="15" fill="#333">Number of Simulations</text>
    </svg>
    """


def _render_sequence_risk_chart(analysis, colors):
    years = analysis["years"]
    cases = analysis["cases"]

    plot_left = 125
    plot_right = 810
    plot_top = 20
    plot_bottom = 240

    plot_width = plot_right - plot_left
    plot_height = plot_bottom - plot_top

    lower = 0.0
    upper = 0.0

    for case in cases:
        for value in case["asset_values"]:
            if value < lower:
                lower = value

            if value > upper:
                upper = value

    if upper == lower:
        upper = lower + 1000.0

    year_span = years[-1] - years[0]

    if year_span == 0:
        year_span = 1

    def x_position(year):
        return plot_left + plot_width * (year - years[0]) / year_span

    def y_position(value):
        return plot_bottom - plot_height * (value - lower) / (upper - lower)

    elements = []

    # Horizontal grid lines and dollar labels.
    for index in range(5):
        value = lower + (upper - lower) * index / 4
        y = y_position(value)

        elements.append(f"""
            <line x1="{plot_left}" y1="{y:.2f}"
                  x2="{plot_right}" y2="{y:.2f}"
                  stroke="#ddd" stroke-width="1"/>
            <text x="{plot_left - 10}" y="{y + 5:.2f}"
                  text-anchor="end" font-size="13" fill="#555">
                {_safe(_fmt_currency(value))}
            </text>
        """)

    # Vertical grid lines and calendar-year labels.
    last_index = len(years) - 1
    previous_index = -1

    for index in range(5):
        year_index = round(last_index * index / 4)

        if year_index == previous_index:
            continue

        previous_index = year_index
        year = years[year_index]
        x = x_position(year)

        elements.append(f"""
            <line x1="{x:.2f}" y1="{plot_top}"
                  x2="{x:.2f}" y2="{plot_bottom}"
                  stroke="#eee" stroke-width="1"/>
            <text x="{x:.2f}" y="{plot_bottom + 23}"
                  text-anchor="middle" font-size="13" fill="#555">
                {year}
            </text>
        """)

    # Plot each deterministic trajectory.
    for case, color in zip(cases, colors):
        points = []

        for year, value in zip(years, case["asset_values"]):
            points.append(f"{x_position(year):.2f},{y_position(value):.2f}")

        point_text = " ".join(points)
        dash = ""

        if not case["downturn_enabled"]:
            dash = "8 4"

        elements.append(f"""
            <polyline points="{point_text}"
                      fill="none" stroke="{color}" stroke-width="2.5"
                      stroke-linejoin="round" stroke-dasharray="{dash}">
                <title>{_safe(case["label"])}</title>
            </polyline>
        """)

        # Mark the final modeled balance.
        x = x_position(years[-1])
        y = y_position(case["ending_value"])
        marker_text = f'{case["label"]}: {_fmt_currency(case["ending_value"])}'

        elements.append(f"""
            <circle cx="{x:.2f}" cy="{y:.2f}" r="4" fill="{color}">
                <title>{_safe(marker_text)}</title>
            </circle>
        """)

    chart_elements = "\n".join(elements)

    asset_label = "Investment Portfolio Value"

    if analysis["include_realestate"]:
        asset_label = "Total Modeled Asset Value"

    return f"""
    <svg viewBox="0 0 880 310" class="estate-sequence-chart"
         role="img" aria-label="Asset trajectories under different downturn timings">

        {chart_elements}

        <line x1="{plot_left}" y1="{plot_bottom}"
              x2="{plot_right}" y2="{plot_bottom}" stroke="#555"/>

        <line x1="{plot_left}" y1="{plot_top}"
              x2="{plot_left}" y2="{plot_bottom}" stroke="#555"/>

        <text x="467" y="292" text-anchor="middle"
              font-size="15" fill="#333">Calendar Year</text>

        <text x="20" y="130" text-anchor="middle"
              transform="rotate(-90 20 130)"
              font-size="15" fill="#333">{_safe(asset_label)}</text>
    </svg>
    """


def _render_sequence_risk_analysis(report_data):
    analysis = report_data.sequence_risk_analysis

    if not analysis:
        return ""

    colors = ("#4e79a7", "#c65b55", "#e0ad4f", "#9467bd")

    chart = _render_sequence_risk_chart(analysis, colors)
    report_basis = report_data.report_metadata["Report Basis"]

    asset_description = "Investment portfolio only"

    if analysis["include_realestate"]:
        asset_description = "Investment portfolio and real estate"

    rows = []

    for case, color in zip(analysis["cases"], colors):
        start_year = case["downturn_start_year"]
        end_year = case["downturn_end_year"]

        if not case["downturn_enabled"]:
            downturn_period = "None"
        elif start_year is None:
            downturn_period = "Outside projection"
        elif start_year == end_year:
            downturn_period = str(start_year)
        else:
            downturn_period = f"{start_year} - {end_year}"

        difference_text = _fmt_currency(case["difference_from_baseline"])

        if case["difference_from_baseline"] > 0.0:
            difference_text = "+" + difference_text

        row_class = ""

        if not case["downturn_enabled"]:
            row_class = " class='emphasis-row'"
            difference_text = "-"

        color_marker = f'<span class="estate-color-marker" style="background-color: {color};"></span>'

        rows.append(
            f"<tr{row_class}>"
            f"<th>{color_marker}{_safe(case['label'])}</th>"
            f"<td>{_safe(downturn_period)}</td>"
            f"<td>{_safe(_fmt_currency(case['ending_value']))}</td>"
            f"<td>{_safe(difference_text)}</td>"
            "</tr>"
        )

    table_rows = "\n".join(rows)

    return f"""
<section>
    <h2>Sequence Risk Analysis</h2>

    <p class="section-intro">
        The timing of market downturns can substantially affect retirement
        portfolios. A downturn occurring early in retirement may have more
        severe consequences than a similar downturn occurring later in life.
    </p>

    <p>
        This analysis compares the baseline financial projection with three
        alternative projections in which market downturns occur at different
        times during retirement. Each downturn has the same severity and
        duration; only the timing differs.
    </p>

    <p>
        <strong>Downturn Severity:</strong> {_safe(analysis["severity"])}<br>
        <strong>Configured Duration:</strong> {analysis["duration_years"]} years<br>
        <strong>Dollar Basis:</strong> {_safe(report_basis)}<br>
        <strong>Assets Included:</strong> {_safe(asset_description)}
    </p>

    <div class="estate-sequence-chart-container">
        {chart}
    </div>

    <h3>Comparison of Ending Asset Values</h3>

    <table class="wide-table estate-sequence-table">
        <thead>
            <tr>
                <th>Scenario</th>
                <th>Modeled Downturn</th>
                <th>Ending Assets</th>
                <th>Difference from Baseline</th>
            </tr>
        </thead>
        <tbody>
            {table_rows}
        </tbody>
    </table>

    <p>
        For each downturn, first-year equity returns are -20%, bond returns
        are -5%, and real estate returns are -10% (when real estate is included).
        Downturns become progressively less severe over the following two years.
        Cash returns remain unchanged.
    </p>

    <p>
        Early downturns can be particularly damaging because withdrawals
        during a market decline leave fewer assets available for subsequent
        recovery and compounded growth. The relative impact of each downturn
        depends on household income, spending, withdrawals, taxes and
        portfolio composition.
    </p>
</section>
"""


def _render_actuarial_longevity_chart(analysis, colors):
    years = analysis["years"]
    curves = analysis["survival_curves"]

    plot_left = 80
    plot_right = 810
    plot_top = 20
    plot_bottom = 240

    plot_width = plot_right - plot_left
    plot_height = plot_bottom - plot_top
    year_span = years[-1]

    def x_position(year):
        return plot_left + plot_width * year / year_span

    def y_position(probability):
        return plot_bottom - plot_height * probability

    elements = []

    # Horizontal probability grid lines.
    for percentage in (0, 25, 50, 75, 100):
        y = y_position(percentage / 100.0)

        elements.append(f"""
            <line x1="{plot_left}" y1="{y:.2f}"
                  x2="{plot_right}" y2="{y:.2f}"
                  stroke="#ddd" stroke-width="1"/>
            <text x="{plot_left - 10}" y="{y + 5:.2f}"
                  text-anchor="end" font-size="13" fill="#555">
                {percentage}%
            </text>
        """)

    # Vertical grid lines and year labels.
    previous_year = -1

    for index in range(5):
        year = round(year_span * index / 4)

        if year == previous_year:
            continue

        previous_year = year
        x = x_position(year)

        elements.append(f"""
            <line x1="{x:.2f}" y1="{plot_top}"
                  x2="{x:.2f}" y2="{plot_bottom}"
                  stroke="#eee" stroke-width="1"/>
            <text x="{x:.2f}" y="{plot_bottom + 23}"
                  text-anchor="middle" font-size="13" fill="#555">
                {year}
            </text>
        """)

    # Individual and household survival curves.
    for label, values in curves.items():
        points = []

        for year, probability in zip(years, values):
            points.append(f"{x_position(year):.2f},{y_position(probability):.2f}")

        point_text = " ".join(points)
        color = colors[label]
        dash = ""

        if label in {"You Alive", "Spouse Alive"}:
            dash = "6 4"

        elements.append(f"""
            <polyline points="{point_text}"
                      fill="none" stroke="{color}" stroke-width="2.5"
                      stroke-linejoin="round" stroke-dasharray="{dash}">
                <title>{_safe(label)}</title>
            </polyline>
        """)

    chart_elements = "\n".join(elements)

    return f"""
    <svg viewBox="0 0 880 310" class="estate-longevity-chart"
         role="img" aria-label="Actuarial survival probability curves">

        {chart_elements}

        <line x1="{plot_left}" y1="{plot_bottom}"
              x2="{plot_right}" y2="{plot_bottom}" stroke="#555"/>

        <line x1="{plot_left}" y1="{plot_top}"
              x2="{plot_left}" y2="{plot_bottom}" stroke="#555"/>

        <text x="445" y="292" text-anchor="middle"
              font-size="15" fill="#333">Years from Simulation Start</text>

        <text x="18" y="130" text-anchor="middle"
              transform="rotate(-90 18 130)"
              font-size="15" fill="#333">Survival Probability</text>
    </svg>
    """


def _render_actuarial_longevity_analysis(report_data):
    analysis = report_data.actuarial_longevity_analysis

    if not analysis:
        return ""

    if "unavailable_reason" in analysis:
        return f"""
        <section>
            <h2>Actuarial Longevity Analysis</h2>
            <p>{_safe(analysis["unavailable_reason"])}</p>
        </section>
        """

    second_person_enabled = analysis["second_person_enabled"]
    start_year = analysis["start_year"]

    colors = {
        "You Alive": "#4e79a7",
        "Spouse Alive": "#e0ad4f",
        "Both Alive": "#9467bd",
        "At Least One Alive": "#59a14f",
    }

    chart = _render_actuarial_longevity_chart(analysis, colors)

    legend_entries = []

    for label in analysis["survival_curves"]:
        color = colors[label]

        legend_entries.append(
            f'<span><span class="estate-color-marker" '
            f'style="background-color: {color};"></span>{_safe(label)}</span>'
        )

    legend = "\n".join(legend_entries)

    extra_headers = ""
    household_explanation = ""

    if second_person_enabled:
        extra_headers = """
            <th>Spouse</th>
            <th>First Death</th>
            <th>Last Death</th>
        """

        household_explanation = """
        <p>
            The First Death and Last Death columns show when the first
            and second deaths are likely to occur, based on the combined
            survival probabilities of both individuals.
            These calculations assume independent lifetimes.
        </p>
        """

    rows = []

    for row in analysis["percentile_rows"]:
        percentile = row["percentile"]
        you_year = start_year + row["you_year"]
        you_age = row["you_death_age"]

        row_class = ""

        if percentile == 50:
            row_class = " class='emphasis-row'"

        extra_cells = ""

        if second_person_enabled:
            spouse_year = start_year + row["spouse_year"]
            spouse_age = row["spouse_death_age"]
            first_death_year = start_year + row["first_death_year"]
            last_death_year = start_year + row["last_death_year"]

            extra_cells = f"""
                <td>{spouse_year} (Age {spouse_age})</td>
                <td>{first_death_year}</td>
                <td>{last_death_year}</td>
            """

        rows.append(f"""
            <tr{row_class}>
                <th>{percentile}th Percentile</th>
                <td>{you_year} (Age {you_age})</td>
                {extra_cells}
            </tr>
        """)

    table_rows = "\n".join(rows)

    return f"""
<section>
    <h2>Actuarial Longevity Analysis</h2>

    <p class="section-intro">
        How long we live can have a significant impact on the assets
        remaining at death. Actuarial data provides insight into the
        probability of living to different ages.
    </p>

    <div class="estate-longevity-chart-container">
        {chart}

        <div class="estate-longevity-legend">
            {legend}
        </div>
    </div>

    <h3>Lifetime Percentiles</h3>

    <table class="wide-table estate-longevity-table">
        <thead>
            <tr>
                <th>Lifetime Percentile</th>
                <th>You</th>
                {extra_headers}
            </tr>
        </thead>
        <tbody>
            {table_rows}
        </tbody>
    </table>

    {household_explanation}

    <p class="section-intro">
        <strong>Source:</strong> U.S. Social Security Administration,
        Annual Statistical Supplement, 2025, Table 4.C6,
        2022 period life table.
    </p>
</section>
"""


def _render_longevity_estate_chart(analysis):
    scenarios = analysis["scenarios"]

    plot_left = 145
    plot_right = 660
    plot_top = 20
    plot_bottom = 230

    plot_width = plot_right - plot_left
    row_height = 40
    bar_height = 26

    lower = 0.0
    upper = 0.0

    for scenario in scenarios:
        value = scenario["total_real"]

        if value < lower:
            lower = value

        if value > upper:
            upper = value

    if upper == lower:
        upper = lower + 1000.0

    def x_position(value):
        return plot_left + plot_width * (value - lower) / (upper - lower)

    zero_x = x_position(0.0)
    elements = []

    # Vertical grid lines and dollar labels.
    for index in range(5):
        value = lower + (upper - lower) * index / 4
        x = x_position(value)

        elements.append(f"""
            <line x1="{x:.2f}" y1="{plot_top}"
                  x2="{x:.2f}" y2="{plot_bottom}"
                  stroke="#ddd" stroke-width="1"/>

            <text x="{x:.2f}" y="{plot_bottom + 20}"
                  text-anchor="middle" font-size="12" fill="#555">
                {_safe(_fmt_currency(value))}
            </text>
        """)

    # Horizontal bars.
    for index, scenario in enumerate(scenarios):
        percentile = scenario["percentile"]
        value = scenario["total_real"]

        y = plot_top + index * row_height + 20
        value_x = x_position(value)

        bar_x = zero_x
        bar_width = value_x - zero_x

        if value < 0.0:
            bar_x = value_x
            bar_width = zero_x - value_x

        color = "#4e79a7"

        if percentile == 50:
            color = "#59a14f"

        elements.append(f"""
            <text x="{plot_left - 12}" y="{y + 5}"
                  text-anchor="end" font-size="14" fill="#333">
                {percentile}th Percentile
            </text>

            <rect x="{bar_x:.2f}" y="{y - bar_height / 2:.2f}"
                  width="{bar_width:.2f}" height="{bar_height}"
                  rx="3" fill="{color}">
                <title>{_safe(_fmt_currency(value))}</title>
            </rect>

            <text x="850" y="{y + 5}"
                  text-anchor="end" font-size="14"
                  font-weight="600" fill="#333">
                {_safe(_fmt_currency(value))}
            </text>
        """)

    chart_elements = "\n".join(elements)

    return f"""
    <svg viewBox="0 0 880 290" class="estate-longevity-chart"
         role="img" aria-label="Estate values under alternative lifetimes">

        {chart_elements}

        <line x1="{zero_x:.2f}" y1="{plot_top}"
              x2="{zero_x:.2f}" y2="{plot_bottom}"
              stroke="#777" stroke-width="1"/>

        <text x="402" y="280" text-anchor="middle"
              font-size="15" fill="#333">
            Ending Modeled Assets (Real Dollars)
        </text>
    </svg>
    """


def _render_longevity_estate_analysis(report_data):
    analysis = report_data.longevity_estate_analysis

    if not analysis:
        return ""

    second_person_enabled = analysis["second_person_enabled"]
    include_realestate = analysis["include_realestate"]

    chart = _render_longevity_estate_chart(analysis)

    household_headers = ""
    real_estate_header = ""
    household_explanation = ""
    asset_description = "Investment portfolio only."

    if second_person_enabled:
        household_headers = """
            <th>Spouse Death Age</th>
            <th>Years Together</th>
            <th>Survivor Years</th>
        """

        household_explanation = """
        <p>
            For couples, the 50th percentile projection assumes that each
            spouse lives to their respective median lifetime. Other
            projections, such as the 10th or 25th percentile, are calculated
            in the same manner. When one spouse dies before the other,
            the projection accounts for changes in household income,
            expenses and taxes following the first death.
        </p>
        """

    if include_realestate:
        real_estate_header = "<th>Real Estate<br>(Real)</th>"
        asset_description = "Investment portfolio and real estate."

    lifetime_rows = []
    financial_rows = []

    for scenario in analysis["scenarios"]:
        percentile = scenario["percentile"]

        row_class = ""

        if percentile == 50:
            row_class = " class='emphasis-row'"

        household_cells = ""

        if second_person_enabled:
            household_cells = f"""
                <td>{scenario["spouse_death_age"]}</td>
                <td>{scenario["years_together"]}</td>
                <td>{scenario["survivor_years"]}</td>
            """

        lifetime_rows.append(f"""
            <tr{row_class}>
                <th>{percentile}th Percentile</th>
                <td>{scenario["you_death_age"]}</td>
                {household_cells}
                <td>{scenario["years_simulated"]}</td>
                <td>{scenario["end_year"]}</td>
            </tr>
        """)

        real_estate_cell = ""

        if include_realestate:
            real_estate_cell = (
                f'<td>{_safe(_fmt_currency(scenario["real_estate"]))}</td>'
            )

        financial_rows.append(f"""
            <tr{row_class}>
                <th>{percentile}th Percentile</th>
                <td>{_safe(_fmt_currency(scenario["portfolio_real"]))}</td>
                {real_estate_cell}
                <td>{_safe(_fmt_currency(scenario["total_real"]))}</td>
                <td>{_safe(_fmt_currency(scenario["total_nominal"]))}</td>
            </tr>
        """)

    lifetime_table_rows = "\n".join(lifetime_rows)
    financial_table_rows = "\n".join(financial_rows)

    return f"""
<section>
    <h2>Estate Values Under Alternative Lifetimes</h2>

    <p class="section-intro">
        The assets remaining at the end of our lives can vary considerably
        depending on how long we live. This analysis compares projected
        estate values at the final household death for five alternative
        lifetimes based on the actuarial percentiles presented in the
        preceding section.
    </p>

    <div class="estate-longevity-chart-container">
        {chart}
    </div>

    <h3>Modeled Lifetime Scenarios</h3>

    <table class="wide-table estate-longevity-table">
        <thead>
            <tr>
                <th>Lifetime Percentile</th>
                <th>Your Death Age</th>
                {household_headers}
                <th>Projection Years</th>
                <th>Final Death Year</th>
            </tr>
        </thead>
        <tbody>
            {lifetime_table_rows}
        </tbody>
    </table>

    <h3>Projected Estate Values</h3>

    <p>
        <strong>Assets Included:</strong> {_safe(asset_description)}
    </p>

    <table class="wide-table estate-longevity-table">
        <thead>
            <tr>
                <th>Lifetime Percentile</th>
                <th>Portfolio<br>(Real)</th>
                {real_estate_header}
                <th>Total Assets<br>(Real)</th>
                <th>Total Assets<br>(Nominal)</th>
            </tr>
        </thead>
        <tbody>
            {financial_table_rows}
        </tbody>
    </table>

    <p>
        Each projection uses the same financial and market assumptions
        but varies the ages at which household members die, ending at
        the death of the last surviving member.
    </p>

    {household_explanation}

    <p>
        The percentiles represent the probability of dying by a given age,
        not the probability of leaving a particular estate value.
    </p>

    <p>
        Living longer does not necessarily result in a smaller estate.
        Additional years of income and investment growth may outweigh
        additional expenses and taxes.
    </p>
</section>
"""


def _render_monte_carlo_analysis(report_data):
    analysis = report_data.monte_carlo_analysis

    if not analysis:
        return ""

    chart = _render_monte_carlo_chart(analysis)
    report_basis = report_data.report_metadata["Report Basis"]

    rows = []

    for label, value in analysis["percentiles"].items():
        row_class = ""

        if label == "Median":
            row_class = " class='emphasis-row'"

        rows.append(
            f"<tr{row_class}><th>{_safe(label)}</th>"
            f"<td>{_safe(_fmt_currency(value))}</td></tr>"
        )

    rows.append(
        "<tr class='emphasis-row'><th>Financial Projection</th>"
        f"<td>{_safe(_fmt_currency(analysis['deterministic_value']))}</td></tr>"
    )

    table_rows = "\n".join(rows)

    sequence_note = ""

    if analysis["sequence_risk_enabled"]:
        sequence_note = (
            "The configured sequence risk settings are retained "
            "in both the financial projection and Monte Carlo simulations."
        )

    return f"""
<section>
    <h2>Monte Carlo Analysis</h2>

    <p class="section-intro">
        Monte Carlo analysis explores how different market returns affect
        the investment portfolio remaining at the end of the projection.
        The histogram displays outcomes from the 1st through the 99th
        percentile. Summary statistics include all simulations.
    </p>

    <p>
        <strong>Simulations:</strong> {analysis["scenario_count"]}<br>
        <strong>Projection End Year:</strong> {analysis["projection_end_year"]}<br>
        <strong>Dollar Basis:</strong> {_safe(report_basis)}<br>
        <strong>Assets Included:</strong> Investment portfolio only
    </p>

    <div class="estate-mc-chart-container">
        {chart}

        <div class="estate-mc-legend">
            <span>
                <span class="estate-color-marker"
                      style="background-color: #4e79a7;"></span>
                Monte Carlo Distribution
            </span>
            <span>
                <span class="estate-color-marker"
                      style="background-color: #c65b55;"></span>
                10th and 90th Percentiles
            </span>
            <span>
                <span class="estate-color-marker"
                      style="background-color: #2e7d32;"></span>
                Median
            </span>
            <span>
                <span class="estate-color-marker"
                      style="background-color: #d49b21;"></span>
                Financial Projection
            </span>
        </div>
    </div>

    <h3>Ending Portfolio Distribution</h3>

    <table class="wide-table estate-mc-table">
        <thead>
            <tr>
                <th>Outcome</th>
                <th>Ending Portfolio Value</th>
            </tr>
        </thead>
        <tbody>
            {table_rows}
        </tbody>
    </table>

    <p>
        Real estate is excluded from both the Monte Carlo analysis and its
        corresponding financial projection. Consequently, the Financial
        Projection value may differ from the investment portfolio value
        shown in the Estate Overview when real estate is included there.
    </p>

    <p>{_safe(sequence_note)}</p>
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
    grid-template-columns: 1fr 2.4fr;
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

.estate-mc-chart-container {
    margin: 24px 0;
    text-align: center;
    page-break-inside: avoid;
    break-inside: avoid;
}

.estate-mc-chart {
    display: block;
    width: 100%;
    height: auto;
    margin: 0 auto;
}

.estate-mc-legend {
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    gap: 10px 24px;
    font-size: 13px;
    margin: 12px 0 20px;
}

.estate-mc-legend > span {
    display: inline-flex;
    align-items: center;
}

.estate-mc-table {
    max-width: 650px;
    margin: 16px auto;
}

.estate-mc-table td {
    text-align: right;
    white-space: nowrap;
}

.estate-sequence-chart-container {
    margin: 24px 0;
    text-align: center;
    page-break-inside: avoid;
    break-inside: avoid;
}

.estate-sequence-chart {
    display: block;
    width: 100%;
    height: auto;
    margin: 0 auto;
}

.estate-sequence-table {
    margin: 16px auto;
}

.estate-sequence-table td:nth-child(3),
.estate-sequence-table td:nth-child(4) {
    text-align: right;
    white-space: nowrap;
}

.estate-longevity-chart-container {
    margin: 24px 0;
    text-align: center;
    page-break-inside: avoid;
    break-inside: avoid;
}

.estate-longevity-chart {
    display: block;
    width: 100%;
    height: auto;
    margin: 0 auto;
}

.estate-longevity-legend {
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    gap: 10px 24px;
    font-size: 13px;
    margin: 12px 0 20px;
}

.estate-longevity-legend > span {
    display: inline-flex;
    align-items: center;
}

.estate-longevity-table {
    margin: 16px auto;
}

.estate-longevity-table td {
    text-align: right;
    white-space: nowrap;
}

@media screen and (max-width: 850px) {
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

        {_render_monte_carlo_analysis(report_data)}

        {_render_sequence_risk_analysis(report_data)}

        {_render_actuarial_longevity_analysis(report_data)}

        {_render_longevity_estate_analysis(report_data)}

        <section>
            <h2>Additional Resources</h2>
            <p><a href="{ESTATE_PLANNING_REFERENCE_FILENAME}">Estate Planning Reference</a></p>
            <!--
            <p><a href="estate_planning_tutorials.html">Estate Planning Tutorials</a></p>
            -->
        </section>

        {render_footer()}

    </main>
</body>
</html>
"""

    try:
        os.makedirs(output_folder, exist_ok=True)

        generate_estate_planning_reference(output_folder)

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