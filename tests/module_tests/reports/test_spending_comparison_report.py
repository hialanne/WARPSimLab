from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.warpsimlab.reports import spending_comparison_report as mod
from src.warpsimlab.reports.report_common import COMPARISON_SAMPLE_NOTE


def make_case(
    spending_percentage,
    *,
    current=False,
    ending_portfolio=100000.0,
    depletion_percent=10.0,
    first_year_expenses=40000.0,
    lifetime_expenses=1000000.0,
    lifetime_taxes=100000.0,
    cash_flow_shortfall=200000.0,
    funding_gap=0.0,
):
    return {
        "spending_percentage": float(spending_percentage),
        "is_current_spending": current,
        "deterministic_ending_portfolio": ending_portfolio,
        "deterministic_first_year_expenses": first_year_expenses,
        "deterministic_lifetime_expenses": lifetime_expenses,
        "deterministic_lifetime_taxes": lifetime_taxes,
        "deterministic_lifetime_cash_flow_shortfall": cash_flow_shortfall,
        "deterministic_lifetime_funding_gap": funding_gap,
        "depletion": {
            "depletion_percent": depletion_percent,
        },
        "ending_portfolio": {
            "minimum": 0.0,
            "10th_percentile": 10000.0,
            "25th_percentile": 25000.0,
            "median": 50000.0,
            "75th_percentile": 75000.0,
            "90th_percentile": 90000.0,
            "maximum": 100000.0,
        },
    }


def make_report_data(cases):
    return SimpleNamespace(
        baseline_percentage=100.0,
        comparison_cases=cases,
        report_metadata={},
        warnings=[],
    )


def test_format_helpers():
    assert mod._fmt_currency(None) == "N/A"
    assert mod._fmt_currency(1234.0) == "$1,234"
    assert mod._fmt_currency(-1234.0) == "-$1,234"

    assert mod._fmt_percent(None) == "N/A"
    assert mod._fmt_percent(12.34) == "12%"

    assert mod._fmt_spending_percent(80.0) == "80%"
    assert mod._fmt_spending_percent(87.5) == "87.5%"


def test_find_baseline_case():
    report_data = make_report_data(
        [
            make_case(80.0),
            make_case(100.0, current=True),
            make_case(120.0),
        ]
    )

    assert mod._find_baseline_case(report_data)["spending_percentage"] == 100.0
    assert mod._find_baseline_case(make_report_data([make_case(80.0), make_case(120.0)])) is None


@pytest.mark.parametrize("levels,shown", [
    ((130, 70, 110, 90, 100), (90, 100, 110)),      # The nearest level on each side, in increasing order.
    ((100, 110, 120, 130), (100, 110, 120)),        # Current spending is the lowest level.
    ((70, 80, 90, 100), (80, 90, 100)),             # Current spending is the highest level.
    ((100, 150), (100, 150)),                       # Only two levels.
    ((80, 120), ()),                                # Nothing to compare with.
])
def test_render_highlights_selects_current_spending_and_its_nearest_levels(levels, shown):
    cases = [make_case(level, current=level == 100) for level in levels]
    html = "".join(mod._render_highlights(make_report_data(cases)).split())
    labels = []
    for level in shown:
        label = f'<divclass="highlight-label">{level}%' + ("-CurrentSpending" if level == 100 else "") + "</div>"
        assert html.count(label) == 1
        labels.append(html.index(label))
    assert labels == sorted(labels)
    assert html.count("First-YearSpending") == len(shown)
    assert html.count("spending-highlight-rowbaseline-row") == (1 if shown else 0)


def test_render_highlights_marks_current_spending_and_zero_portfolio():
    report_data = make_report_data(
        [
            make_case(80.0),
            make_case(
                100.0,
                current=True,
                ending_portfolio=0.0,
            ),
            make_case(120.0),
        ]
    )

    html = mod._render_highlights(report_data)

    assert "80%" in html
    assert "100% - Current Spending" in html
    assert "120%" in html
    assert "ending-portfolio-zero" in html
    assert "$0" in html


def test_render_portfolio_durability_marks_baseline_row():
    report_data = make_report_data(
        [
            make_case(80.0, depletion_percent=4.0, first_year_expenses=32000.0),
            make_case(100.0, current=True, depletion_percent=12.6),
            make_case(120.0, depletion_percent=37.25, first_year_expenses=48000.0),
        ]
    )

    html = mod._render_portfolio_durability(report_data)

    # Each row shows its Monte Carlo depletion percentage.
    for depletion in ("4%", "13%", "37%"):
        assert f">{depletion}<" in "".join(html.split())
    assert "N/A" not in html
    # The change column compares first-year spending with current spending.
    for change in ("-$8,000", "$0", "+$8,000"):
        assert f"<td>{change}</td>" in html

    assert "Spending and Portfolio Health" in html
    assert "Lower depletion percentages are better." in html
    assert "baseline-row" in html
    assert "100% - Current Spending" in html


def test_render_portfolio_outcomes_has_market_condition_headers():
    report_data = make_report_data(
        [
            make_case(100.0, current=True),
        ]
    )

    html = mod._render_portfolio_outcomes(report_data)

    assert "Portfolio Risk by Spending Level" in html
    assert "Less Favorable Market" in html
    assert "Median" in html
    assert "More Favorable Market" in html
    assert "10th Percentile" in html
    assert "90th Percentile" in html


def test_render_portfolio_outcomes_marks_zero_values_red():
    case = make_case(100.0, current=True)

    case["ending_portfolio"] = {
        "minimum": 0.0,
        "10th_percentile": 0.0,
        "25th_percentile": 10000.0,
        "median": 50000.0,
        "75th_percentile": 75000.0,
        "90th_percentile": 90000.0,
        "maximum": 100000.0,
    }

    html = mod._render_portfolio_outcomes(
        make_report_data([case])
    )

    assert html.count("ending-portfolio-zero") == 2


def test_financial_effects_show_the_gap_column_for_every_case_when_any_case_has_a_gap():
    report_data = make_report_data(
        [
            make_case(80.0, funding_gap=0.0),
            make_case(100.0, funding_gap=1.0),
        ]
    )

    html = mod._render_financial_effects(report_data)

    assert html.count("<th>Lifetime Funding Gap</th>") == 1
    # Only the case with a gap is highlighted.
    assert '<td class="">$0</td>' in html
    assert '<td class="funding-gap">$1</td>' in html


def test_financial_effects_omit_the_gap_column_when_every_gap_is_zero():
    report_data = make_report_data(
        [
            make_case(80.0, funding_gap=0.0),
            make_case(100.0, funding_gap=0.0),
        ]
    )

    html = mod._render_financial_effects(report_data)

    assert "<th>Lifetime Funding Gap</th>" not in html
    assert "funding-gap" not in html


def test_financial_effects_only_shows_funding_gap_column_when_needed():
    no_gap = make_report_data(
        [
            make_case(100.0, current=True),
        ]
    )

    html = mod._render_financial_effects(no_gap)

    assert "<th>Lifetime Funding Gap</th>" not in html

    with_gap = make_report_data(
        [
            make_case(
                100.0,
                current=True,
                funding_gap=5000.0,
            ),
        ]
    )

    html = mod._render_financial_effects(with_gap)

    assert "<th>Lifetime Funding Gap</th>" in html
    assert "funding-gap" in html
    assert "$5,000" in html


def test_render_warnings_escapes_html():
    report_data = SimpleNamespace(
        warnings=["Bad <value>"],
    )

    html = mod._render_warnings(report_data)

    assert "Warnings" in html
    assert "Bad &lt;value&gt;" in html


def test_method_note_describes_monte_carlo_comparison():
    html = mod._render_method_note(SimpleNamespace())

    assert COMPARISON_SAMPLE_NOTE in html
    assert "Deterministic projections are used to calculate household expenses" in html
    assert "evaluated using Monte Carlo simulations" in html
    assert "historical" not in html.lower()


def test_comparison_sample_note_states_monte_carlo_simulation_counts():
    assert "uses 250 Monte Carlo simulations" in COMPARISON_SAMPLE_NOTE
    assert "the first 100 simulated market paths" in COMPARISON_SAMPLE_NOTE


def test_financial_effects_describe_a_selected_downturn():
    report_data = make_report_data([make_case(100.0, current=True)])
    report_data.report_metadata = {"Sequence Risk Note": "Sequence Risk: Late downturn."}
    html = " ".join(mod._render_financial_effects(report_data).split())
    assert "steady annual investment returns except during any selected market downturn" in html
    assert "Sequence Risk: Late downturn." in html
