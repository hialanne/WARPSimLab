from __future__ import annotations

from types import SimpleNamespace

import pytest
from matplotlib.figure import Figure

from src.warpsimlab.reports import asset_allocation_comparison_report as mod
from src.warpsimlab.reports.report_common import COMPARISON_SAMPLE_NOTE
from tests.architectural_helpers import make_market_period_selection


def make_case(
    equity_percentage,
    *,
    bonds=30.0,
    cash=10.0,
    current=False,
    ending_portfolio=100000.0,
    depletion_percent=10.0,
    highlight_only=False,
):
    return {
        "equity_percentage": float(equity_percentage),
        "bond_percentage": float(bonds),
        "cash_percentage": float(cash),
        "is_current_allocation": current,
        "highlight_only": highlight_only,
        "deterministic_ending_portfolio": ending_portfolio,
        "depletion": {
            "depletion_percent": depletion_percent,
        },
        "ending_portfolio": {
            "10th_percentile": 10000.0,
            "25th_percentile": 25000.0,
            "median": 50000.0,
            "75th_percentile": 75000.0,
            "90th_percentile": 90000.0,
        },
    }


def make_report_data(cases):
    return SimpleNamespace(
        comparison_cases=cases,
        report_metadata={},
        plot_assets={},
        warnings=[],
    )


def test_format_helpers():
    assert mod._fmt_currency(None) == "N/A"
    assert mod._fmt_currency(1234.0) == "$1,234"
    assert mod._fmt_currency(-1234.0) == "-$1,234"

    assert mod._fmt_percent(12.34) == "12%"

    assert mod._fmt_allocation_percent(60.0) == "60%"
    assert mod._fmt_allocation_percent(62.5) == "62.5%"


def test_find_current_case():
    current = make_case(
        60.0,
        current=True,
    )

    report_data = make_report_data(
        [
            make_case(40.0),
            current,
            make_case(80.0),
        ]
    )

    assert mod._find_current_case(report_data) is current


def test_find_equity_case():
    report_data = make_report_data(
        [
            make_case(40.0),
            make_case(60.0),
            make_case(80.0),
        ]
    )

    assert mod._find_equity_case(
        report_data,
        60.0,
    )["equity_percentage"] == 60.0

    assert mod._find_equity_case(
        report_data,
        99.0,
    ) is None


def test_table_cases_excludes_highlight_only_cases():
    report_data = make_report_data(
        [
            make_case(40.0),
            make_case(
                60.0,
                highlight_only=True,
            ),
            make_case(80.0),
        ]
    )

    result = mod._table_cases(report_data)

    assert len(result) == 2
    assert [case["equity_percentage"] for case in result] == [
        40.0,
        80.0,
    ]


def test_allocation_label_marks_current_case():
    assert (
        mod._allocation_label(
            make_case(
                60.0,
                current=True,
            )
        )
        == "60% - Current"
    )

    assert mod._allocation_label(
        make_case(40.0)
    ) == "40%"


def test_render_highlights_marks_zero_ending_portfolio():
    report_data = make_report_data(
        [
            make_case(40.0),
            make_case(
                60.0,
                current=True,
                ending_portfolio=0.0,
            ),
            make_case(80.0),
        ]
    )

    html = mod._render_current_allocation_highlights(
        report_data
    )

    assert "Allocation Highlights" in html
    assert "60% Equity - Current" in html
    assert html.count("current-allocation") == 1
    # The comparison shows 20 percentage points less and more in stocks.
    assert html.index("40% Equity") < html.index("60% Equity - Current") < html.index("80% Equity")
    assert "ending-portfolio-zero" in html
    assert "$0" in html


def test_render_portfolio_results_marks_current_and_zero():
    report_data = make_report_data(
        [
            make_case(40.0, depletion_percent=3.0),
            make_case(
                60.0,
                current=True,
                ending_portfolio=0.0,
                depletion_percent=12.6,
            ),
            make_case(80.0, depletion_percent=20.0),
        ]
    )

    html = mod._render_portfolio_durability(
        report_data
    )

    # Each row shows its Monte Carlo depletion percentage.
    for depletion in ("3%", "13%", "20%"):
        assert f">{depletion}<" in "".join(html.split())

    assert "Portfolio Results by Allocation" in html
    assert "60% - Current" in html
    assert "baseline-row" in html
    assert "ending-portfolio-zero" in html
    assert "$0" in html


def test_render_portfolio_outcomes_has_market_condition_headers():
    report_data = make_report_data(
        [
            make_case(60.0, current=True),
        ]
    )

    html = mod._render_portfolio_outcomes(
        report_data
    )

    assert "Portfolio Risk by Allocation" in html
    assert "Less Favorable Market" in html
    assert "Median" in html
    assert "More Favorable Market" in html
    assert "10th Percentile" in html
    assert "25th Percentile" in html
    assert "75th Percentile" in html
    assert "90th Percentile" in html


def test_render_portfolio_outcomes_marks_zero_percentiles():
    case = make_case(
        60.0,
        current=True,
    )

    case["ending_portfolio"] = {
        "10th_percentile": 0.0,
        "25th_percentile": 0.0,
        "median": 50000.0,
        "75th_percentile": 75000.0,
        "90th_percentile": 90000.0,
    }

    html = mod._render_portfolio_outcomes(
        make_report_data([case])
    )

    assert html.count("ending-portfolio-zero") == 2


@pytest.mark.parametrize("keys,headings", [
    (("minus_20", "plus_20"), ()),                              # The current allocation is required.
    (("current",), ()),                                         # So is something to compare it with.
    (("current", "minus_20"), ("60% Equity", "40% Equity")),
    (("current", "plus_20"), ("60% Equity", "80% Equity")),     # A household without stocks has no lower allocation.
])
def test_monte_carlo_visualization_requires_the_current_plot_and_an_alternative(tmp_path, keys, headings):
    equity = dict(current=60.0, minus_20=40.0, plus_20=80.0)
    plot_assets = {key: {"path": str(tmp_path / f"{key}.png"), "equity_percentage": equity[key]} for key in keys}

    html = mod._render_allocation_risk_visualization(SimpleNamespace(plot_assets=plot_assets), str(tmp_path))

    assert html.count("<img ") == len(headings)
    for heading in headings:
        assert f"{heading}</div>" in html
    assert (html == "") is (not headings)


def test_method_note_describes_allocation_rules():
    html = mod._render_method_note(
        SimpleNamespace(report_metadata={})
    )
    # Compare text independently of the HTML source line wrapping.
    html = " ".join(html.split())

    assert COMPARISON_SAMPLE_NOTE in html
    assert "shifts investments within accounts while preserving each account's starting balance" in html
    assert "Each allocation uses the same household, tax and market assumptions" in html
    assert "between bonds and cash in the same proportions as your current holdings" in html
    assert "pre-tax, taxable, Roth and HSA accounts" in html
    assert "It excludes real estate" in html
    assert "historical" not in html.lower()


def _method_metadata(**overrides):
    selection = make_market_period_selection(equities=6, bonds=3, cash=1, inflation=2, arithmetic_means=dict(equities=7.5),
                                             standard_deviations=dict(equities=15.25))
    values = {"Market Statistics": selection["statistics"], "Market Adjustments": selection["adjustments"], "Inflation Delta": 0.0,
              "Annual Rebalancing": True, "Fund Expenses Enabled": True, "Fund Expense Rate": 0.0025, "Spending Mode": "Expense Mode"}
    values.update(overrides)
    return values


def _method_text(metadata):
    return " ".join(mod._render_method_note(SimpleNamespace(report_metadata=metadata)).split())


@pytest.mark.parametrize("rebalancing,fees,sentences", [
    (True, True, ("Annual rebalancing restores the starting investment mix within each account.", "The annual fund expense rate is 0.25%.")),
    (False, False, ("Annual rebalancing is off.", "Fund expenses are disabled.")),
])
def test_method_note_states_the_simulation_settings(rebalancing, fees, sentences):
    html = _method_text(_method_metadata(**{"Annual Rebalancing": rebalancing, "Fund Expenses Enabled": fees}))
    assert "<p>Expense Mode. " in html
    for sentence in sentences:
        assert sentence in html


def test_method_note_shows_the_market_assumptions():
    html = _method_text(_method_metadata())
    for row in (("Stocks", "7.50%", "6.00%", "15.25%"), ("Bonds", "3.00%", "3.00%", "0.00%"), ("Cash", "1.00%", "1.00%", "0.00%")):
        assert "<td>" + "</td> <td>".join(row) + "</td>" in html
    assert "Historical data from 2001 to 2025 (25 annual observations)." in html
    assert "annual inflation of 2.00%" in html
    assert "adjustments are included" not in html


def test_method_note_includes_adjustments_and_scenario_inflation():
    metadata = _method_metadata(**{"Inflation Delta": 0.01})
    # The statistics already contain the saved adjustments. The Scenario Explorer change is added to inflation.
    metadata["Market Adjustments"].update(equities=-1.5, inflation=0.5)
    metadata["Market Statistics"]["cash"].update(first_year=2011, observations=15)
    html = _method_text(metadata)
    assert "(percentage points) &mdash; Stocks -1.50, Inflation +1.50." in html
    assert "annual inflation of 3.00%" in html
    assert "Bonds 2001-2025 (25 observations). Cash 2011-2025 (15 observations)." in html


def test_plot_formats_keep_the_legend_only_on_the_current_allocation():
    for apply, kept in ((mod.format_current_plot, True), (mod.format_alternative_plot, False)):
        ax = Figure().subplots()
        ax.plot([0, 1], [0, 1], label="Median")
        ax.set_title("Portfolio")
        ax.legend()
        apply(ax)
        assert ax.get_title() == ""
        assert (ax.get_legend() is not None) is kept


def test_monte_carlo_visualization_renders_three_projections(tmp_path):
    report_data = SimpleNamespace(
        plot_assets={
            "current": {"path": str(tmp_path / "assets" / "current.png"), "equity_percentage": 60.0},
            "minus_20": {"path": str(tmp_path / "assets" / "minus.png"), "equity_percentage": 40.0},
            "plus_20": {"path": str(tmp_path / "assets" / "plus.png"), "equity_percentage": 80.0},
        }
    )

    html = mod._render_allocation_risk_visualization(report_data, str(tmp_path))

    assert "Monte Carlo Portfolio Projections by Allocation" in html
    assert "assets/current.png" in html
    assert "assets/minus.png" in html
    assert "assets/plus.png" in html
    assert "Current Allocation - 60% Equity" in html
    assert "Monte Carlo projection at 40% equity" in html
    assert "Monte Carlo projection at 80% equity" in html


@pytest.mark.parametrize("current,others", [(0.0, (20.0,)), (100.0, (80.0,)), (10.0, (0.0, 30.0))])
def test_highlights_show_each_allocation_once_at_the_ends_of_the_range(current, others):
    cases = [make_case(current, current=True)]
    for equity in others:
        cases.append(make_case(equity))
    html = mod._render_current_allocation_highlights(make_report_data(cases))
    assert html.count(f"{current:.0f}% Equity - Current") == 1
    assert html.count("Ending Portfolio</div>") == len(cases)
    for equity in others:
        assert html.count(f">{equity:.0f}% Equity</div>") == 1


def test_highlights_and_method_describe_a_selected_downturn():
    report_data = make_report_data([make_case(60.0, current=True)])
    report_data.report_metadata = {"Sequence Risk Note": "Sequence Risk: Early downturn."}
    html = " ".join(mod._render_current_allocation_highlights(report_data).split())
    assert "steady annual return for each asset class except during any selected market downturn" in html
    assert "Sequence Risk: Early downturn." in html
    assert "geometric mean except during any selected market downturn" in _method_text(_method_metadata())
