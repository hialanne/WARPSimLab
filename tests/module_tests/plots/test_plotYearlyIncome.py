# test_plotYearlyIncome.py

import types
import matplotlib
matplotlib.use("Agg")  # safety if conftest.py not set yet

import matplotlib.pyplot as plt
import matplotlib.collections as mcoll
import numpy as np
import pytest

from src.warpsimlab.plots.plotYearlyIncome import draw_yearly_income
from tests.architectural_helpers import make_market_period_selection
from tests.plot_layout_helpers import text_layout_problems


def make_person(age, retire_age):
    return types.SimpleNamespace(age=age, retire_age=retire_age)


def make_config(
    *,
    start_year=2025,
    inflation_rate=0.02,
    inflation_mode="nominal",
    results_mode="total",
    sim_type="income_sim",
    annotate_plots=False,
    always_use_expense_mode=True,
    overlay_household_expenses=False,
    overlay_profit_loss=False,
    overlay_retirement_age=False,
    second_person_enabled=False,
    include_realestate=False,
    use_snapshot_annotations=False,
    annotation_strings=None,
):
    if annotation_strings is None:
        annotation_strings = []

    return types.SimpleNamespace(
        start_year=start_year,
        market_period_selection=make_market_period_selection(inflation=inflation_rate * 100.0),
        inflation_delta=0.0,
        inflation_mode=inflation_mode,
        results_mode=results_mode,
        sim_type=sim_type,
        annotate_plots=annotate_plots,
        always_use_expense_mode=always_use_expense_mode,
        overlay_household_expenses=overlay_household_expenses,
        overlay_profit_loss=overlay_profit_loss,
        overlay_retirement_age=overlay_retirement_age,
        second_person_enabled=second_person_enabled,
        include_realestate=include_realestate,
        use_snapshot_annotations=use_snapshot_annotations,
        annotation_strings=annotation_strings,
    )

def _vertical_lines(ax):
    out = []
    for ln in ax.lines:
        x = ln.get_xdata()
        if len(x) >= 2 and x[0] == x[1]:
            out.append(ln)
    return out


def test_draw_yearly_income_total_mode_draws_one_bar_series():
    years_to_simulate = 3
    xlen = years_to_simulate + 1

    breakdown = {
        "work": [0] * xlen,
        "pension": [0] * xlen,
        "annuity": [0] * xlen,
        "ss": [0] * xlen,
        "rmd": [0] * xlen,
        "withdrawal": [0] * xlen,
    }

    net_income = np.array([10, 20, 30, 40], dtype=float)

    fig, ax = plt.subplots()
    draw_yearly_income(
        ax=ax,
        years_to_simulate=years_to_simulate,
        net_profit=[0] * xlen,
        net_income=net_income,
        breakdown=breakdown,
        taxes=[0] * xlen,
        expenses=[0] * xlen,
        husband=make_person(age=40, retire_age=65),
        wife=None,
        sim_config=make_config(results_mode="total", always_use_expense_mode=True),
    )

    bars = [p for p in ax.patches if p.get_width() > 0]
    assert len(bars) == xlen


def test_draw_yearly_income_sub_categories_draws_stacked_bars():
    years_to_simulate = 2
    xlen = years_to_simulate + 1

    breakdown = {
        "work": [10, 10, 10],
        "pension": [1, 1, 1],
        "annuity": [2, 2, 2],
        "ss": [3, 3, 3],
        "special_income": [4, 4, 4],
    }

    fig, ax = plt.subplots()
    draw_yearly_income(
        ax=ax,
        years_to_simulate=years_to_simulate,
        net_profit=[0] * xlen,
        net_income=None,
        breakdown=breakdown,
        taxes=[0] * xlen,
        expenses=[0] * xlen,
        husband=make_person(age=40, retire_age=65),
        wife=None,
        sim_config=make_config(results_mode="sub_categories", always_use_expense_mode=True),
    )

    # Stacked: 6 categories * 3 years = 18 bars
    bars = [p for p in ax.patches if p.get_width() > 0]
    assert len(bars) == 5 * xlen


def test_draw_yearly_income_expense_overlay_draws_hlines():
    years_to_simulate = 2
    xlen = years_to_simulate + 1

    breakdown = {
        "work": [0] * xlen,
        "pension": [0] * xlen,
        "annuity": [0] * xlen,
        "ss": [0] * xlen,
        "rmd": [0] * xlen,
        "withdrawal": [0] * xlen,
    }

    expenses = [0, 100, 200]

    fig, ax = plt.subplots()
    draw_yearly_income(
        ax=ax,
        years_to_simulate=years_to_simulate,
        net_profit=[0] * xlen,
        net_income=np.array([0, 0, 0], dtype=float),
        breakdown=breakdown,
        taxes=[0] * xlen,
        expenses=expenses,
        husband=make_person(age=40, retire_age=65),
        wife=None,
        sim_config=make_config(
            always_use_expense_mode=True,
            overlay_household_expenses=True,
            results_mode="total",
        ),
    )

    # plt.hlines creates LineCollections
    hline_collections = [c for c in ax.collections if isinstance(c, mcoll.LineCollection)]
    assert hline_collections, "Expected LineCollection(s) from expense overlay"


def test_draw_yearly_income_profit_loss_overlay_adds_lines():
    years_to_simulate = 3
    xlen = years_to_simulate + 1

    breakdown = {
        "work": [0] * xlen,
        "pension": [0] * xlen,
        "annuity": [0] * xlen,
        "ss": [0] * xlen,
        "rmd": [0] * xlen,
        "withdrawal": [0] * xlen,
    }

    # year0 ignored by overlay; remaining include a zero crossing
    net_profit = [0, 10, -10, 5]

    fig, ax = plt.subplots()
    draw_yearly_income(
        ax=ax,
        years_to_simulate=years_to_simulate,
        net_profit=net_profit,
        net_income=np.array([0, 0, 0, 0], dtype=float),
        breakdown=breakdown,
        taxes=[0] * xlen,
        expenses=[0] * xlen,
        husband=make_person(age=40, retire_age=65),
        wife=None,
        sim_config=make_config(
            always_use_expense_mode=True,
            overlay_profit_loss=True,
            results_mode="total",
            sim_type="cashflow_sim",
        ),
    )

    # Overlay draws multiple line segments + two empty legend helper lines
    assert len(ax.lines) >= 2


def test_draw_yearly_income_retirement_overlay_single_person():
    years_to_simulate = 10
    xlen = years_to_simulate + 1

    breakdown = {
        "work": [0] * xlen,
        "pension": [0] * xlen,
        "annuity": [0] * xlen,
        "ss": [0] * xlen,
        "rmd": [0] * xlen,
        "withdrawal": [0] * xlen,
    }

    husband = make_person(age=60, retire_age=65)  # index 5
    cfg = make_config(
        always_use_expense_mode=True,
        overlay_retirement_age=True,
        results_mode="total",
    )

    fig, ax = plt.subplots()
    draw_yearly_income(
        ax=ax,
        years_to_simulate=years_to_simulate,
        net_profit=[0] * xlen,
        net_income=np.array([0] * xlen, dtype=float),
        breakdown=breakdown,
        taxes=[0] * xlen,
        expenses=[0] * xlen,
        husband=husband,
        wife=None,
        sim_config=cfg,
    )

    vlines = _vertical_lines(ax)
    assert vlines
    assert any(line.get_xdata()[0] == 5 for line in vlines)


def test_draw_yearly_income_retirement_overlay_couple_uses_later_retirement():
    years_to_simulate = 20
    xlen = years_to_simulate + 1

    breakdown = {
        "work": [0] * xlen,
        "pension": [0] * xlen,
        "annuity": [0] * xlen,
        "ss": [0] * xlen,
        "rmd": [0] * xlen,
        "withdrawal": [0] * xlen,
    }

    husband = make_person(age=50, retire_age=60)  # 10
    wife = make_person(age=50, retire_age=65)     # 15
    cfg = make_config(
        always_use_expense_mode=True,
        overlay_retirement_age=True,
        results_mode="total",
        second_person_enabled=True,
    )

    fig, ax = plt.subplots()
    draw_yearly_income(
        ax=ax,
        years_to_simulate=years_to_simulate,
        net_profit=[0] * xlen,
        net_income=np.array([0] * xlen, dtype=float),
        breakdown=breakdown,
        taxes=[0] * xlen,
        expenses=[0] * xlen,
        husband=husband,
        wife=wife,
        sim_config=cfg,
    )

    vlines = _vertical_lines(ax)
    assert vlines
    assert any(line.get_xdata()[0] == 15 for line in vlines)


@pytest.mark.parametrize("sim_type,starts", [
    ("income_sim", {"ss": 3, "pension": 2, "annuity": 0}),
    ("cashflow_sim", {"rmd": 4, "withdrawal": 1}),
])
def test_draw_yearly_income_annotates_first_year_of_each_supplied_source(sim_type, starts):
    # The income and cash flow runners supply only the sources that they plot.
    breakdown = {"never_annotated": np.full(6, 5.0)}
    for offset, (key, start) in enumerate(starts.items()):
        breakdown[key] = np.where(np.arange(6) >= start, 100.0 + offset, 0.0)

    fig, ax = plt.subplots()
    try:
        cfg = make_config(sim_type=sim_type, annotate_plots=True)
        draw_yearly_income(ax, 5, np.zeros(6), np.full(6, 200.0), breakdown, np.zeros(6), np.zeros(6), None, None, cfg)

        labels = {"ss": "SS", "pension": "Pension", "annuity": "Annuity", "rmd": "RMD", "withdrawal": "Cash from Portfolio"}
        expected = {}
        for offset, (key, start) in enumerate(starts.items()):
            expected[f"Start {labels[key]}"] = (start, 100.0 + offset)
        assert {text.get_text(): text.xy for text in ax.texts} == expected
    finally:
        plt.close(fig)


@pytest.mark.parametrize("include_realestate, label", [(False, "Cash from Portfolio"), (True, "Cash from Assets")])
def test_cash_flow_plot_names_real_estate_as_a_source_only_when_it_can_be_spent(include_realestate, label):
    breakdown = {name: np.full(4, 10.0) for name in ("income", "rmd", "hsa_qualified_withdrawals", "withdrawal")}
    fig, ax = plt.subplots()
    try:
        cfg = make_config(sim_type="cashflow_sim", results_mode="sub_categories", annotate_plots=True, include_realestate=include_realestate)
        draw_yearly_income(ax, 3, np.zeros(4), np.full(4, 40.0), breakdown, np.zeros(4), np.zeros(4), None, None, cfg)
        legend = [text.get_text() for text in ax.get_legend().get_texts()]
        assert legend == ["Income After Payroll Contributions", "RMDs", "HSA Payments", label]
        assert [text.get_text() for text in ax.texts] == ["Start RMD", f"Start {label}"]
    finally:
        plt.close(fig)


def test_draw_yearly_income_does_not_annotate_a_source_that_never_starts():
    breakdown = {"ss": np.zeros(4), "pension": np.array([0.0, 0.0, 7.0, 7.0])}
    fig, ax = plt.subplots()
    try:
        cfg = make_config(annotate_plots=True)
        draw_yearly_income(ax, 3, np.zeros(4), np.ones(4), breakdown, np.zeros(4), np.zeros(4), None, None, cfg)
        assert [text.get_text() for text in ax.texts] == ["Start Pension"]
    finally:
        plt.close(fig)


@pytest.mark.parametrize("sim_type", ["income_sim", "cashflow_sim"])
@pytest.mark.parametrize("options,shown", [({}, True), ({"show_subtitle": True}, True), ({"show_subtitle": False}, False)])
def test_draw_yearly_income_shows_subtitle_unless_disabled(sim_type, options, shown):
    # Standalone income and cash flow windows open at 12 x 6 inches.
    fig, ax = plt.subplots(figsize=(12, 6))
    try:
        cfg = make_config(sim_type=sim_type)
        draw_yearly_income(ax, 3, np.zeros(4), np.ones(4), {}, np.zeros(4), np.zeros(4), None, None, cfg, **options)
        assert [text.get_text() for text in fig.texts] == ["Start Year: 2025 | Inflation: 2.0%"] * shown
        assert text_layout_problems(fig) == []
    finally:
        plt.close(fig)
