from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from types import SimpleNamespace

import numpy as np
import pytest

from src.warpsimlab.gui.gui_settings import SUMMARY_DIALOG_AUTOMATIC, SUMMARY_DIALOG_MAXIMIZED
from src.warpsimlab.outputDialogs.summaryDialog import summaryDialog as mod
from src.warpsimlab.outputDialogs.summaryDialog.summaryCashFlow import build_cash_flow_tab
from src.warpsimlab.outputDialogs.summaryDialog.summaryIncome import build_income_tab
from src.warpsimlab.outputDialogs.summaryDialog.summaryOverview import build_summary_tab
from src.warpsimlab.outputDialogs.summaryDialog.summaryPortfolio import build_portfolio_tab
from src.warpsimlab.outputDialogs.summaryDialog.summaryTaxes import build_taxes_tab
from tests.architectural_helpers import make_market_period_selection
from tests.summary_dialog_helpers import build_tab, headers, make_dialog


@pytest.fixture
def tk_root():
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk not available")

    root.withdraw()
    yield root
    root.destroy()


def _make_summary_settings(**overrides):
    settings = {
        "sizing_mode": SUMMARY_DIALOG_AUTOMATIC,
        "remember_geometry": False,
        "last_geometry": None,
        "last_maximized": False,
    }
    settings.update(overrides)
    return {"summary_dialog": settings}


def _make_results():
    years = np.array([2025, 2026, 2027, 2028])

    def values(*items):
        return np.array(items, dtype=float)

    return {
        "year": years,
        "pre_tax_assets": values(100000, 90000, 80000, 70000),
        "post_tax_assets": values(50000, 48000, 46000, 44000),
        "roth_assets": values(10000, 12000, 14000, 16000),
        "hsa_assets": values(5000, 5500, 6000, 6500),
        "real_estate": values(200000, 205000, 210000, 215000),
        "total_assets": values(365000, 360500, 356000, 351500),
        "medicare_cost": values(0, 0, 2400, 2500),
        "irmaa": values(0, 0, 300, 350),

        "wages": values(80000, 80000, 0, 0),
        "employee_401k_contributions": values(10000, 10000, 0, 0),
        "hsa_employee_contributions": values(2000, 2000, 0, 0),
        "rmd": values(0, 0, 0, 5000),
        "qcd_husband": values(0, 0, 0, 0),
        "qcd_wife": values(0, 0, 0, 0),
        "social_security": values(0, 0, 30000, 30000),
        "pensions": values(0, 0, 12000, 12000),
        "annuities": values(0, 0, 6000, 6000),
        "special_income": values(0, 1000, 0, 0),
        "bond_interest": values(1000, 1000, 1000, 1000),
        "cash_interest": values(500, 500, 500, 500),
        "qualified_equity_distributions": values(750, 750, 750, 750),
        "withdrawal": values(0, 0, 10000, 10000),
        "emergency_pre_tax_used": values(0, 0, 0, 0),
        "gross_income": values(94250, 95250, 59750, 64750),

        "taxes": values(15000, 15000, 8000, 9000),
        "tax_bracket": values(0.22, 0.22, 0.12, 0.12),
        "net_income": values(67250, 68250, 51750, 55750),
        "hsa_employer_contributions": values(1000, 1000, 0, 0),
        "roth_ira_contributions": values(0, 0, 0, 0),
        "roth_workplace_contributions": values(0, 0, 0, 0),
        "hsa_qualified_withdrawals": values(0, 0, 1000, 1000),
        "hsa_taxable_withdrawals": values(0, 0, 0, 0),
        "expenses": values(50000, 50000, 50000, 50000),
        "net_cash_flow": values(18250, 19250, 2750, 6750),
        "fund_expenses": values(1000, 950, 900, 850),
        "funding_gap": values(0, 0, 0, 0),
        "cash_flow_shortfall": values(0, 0, 0, 0),
        "terminal_year": -1,
        "husband_alive": np.ones(4, dtype=bool),
        "wife_alive": np.ones(4, dtype=bool),
        "investment_gains": values(0, -12000, 9000, 8000),
        "portfolio_deposits": values(0, 32250, 4000, 7750),
        "portfolio_withdrawals": values(0, 0, 11000, 6000),
        "taxable_social_security": values(0, 0, 25500, 25500),
        "taxable_rmd_husband": values(0, 0, 0, 5000),
        "taxable_rmd_wife": values(0, 0, 0, 0),
        "pre_tax_withdrawals": values(0, 0, 0, 0),
        "roth_conversions": values(0, 0, 0, 0),
        "taxable_special_income": values(0, 1000, 0, 0),
        "federal_agi": values(0, 83250, 45750, 50750),
        "federal_ordinary_tax": values(0, 8000, 6500, 7000),
        "federal_qualified_dividend_tax": values(0, 100, 0, 100),
        "state_income_tax": values(0, 780, 1500, 1900),
        "payroll_tax": values(0, 6120, 0, 0),
        "simulated_shortfall_rate": 0.0,
    }


def _make_tab_dialog():
    results = _make_results()

    dialog = SimpleNamespace(
        results=results,
        husband=SimpleNamespace(age=60, retire_age=62),
        wife=SimpleNamespace(age=59, retire_age=63),
        sim_config=SimpleNamespace(
            second_person_enabled=True,
            always_use_expense_mode=True,
            include_realestate=False,
            calculate_income_taxes=True,
            inflation_mode="nominal",
            market_period_selection=make_market_period_selection(equities=7.0, bonds=3.0, cash=2.0, inflation=2.5),
            inflation_delta=0.0,
            fund_expense=0.001,
        ),
        _report_header_font=("Arial", 14, "bold"),
        _report_body_font=("Courier New", 12),
        _report_body_bold_font=("Courier New", 12, "bold"),
    )

    def get_display_indices():
        return [1, 1, 3, 3]

    def add_year_headers(tab, column_indices, header_font):
        for col in range(5):
            tk.Label(tab, text=str(col), font=header_font).grid(row=0, column=col)

    dialog.last_operating_index = 3
    dialog.compare_retirement = False
    dialog._get_display_indices = get_display_indices
    dialog._add_year_headers = add_year_headers

    return dialog


def _make_overview_person(age, retire_age):
    return SimpleNamespace(age=age, retire_age=retire_age, sex="female", modeled_death_age=None)


def _make_bare_dialog(tk_root, summary_settings):
    dialog = mod.SummaryDialog.__new__(mod.SummaryDialog)
    dialog.master = tk_root
    dialog.parent_root = tk_root
    dialog._scaling_root = dialog
    dialog._warpsimlab_gui_scale = 1.0

    dialog.winfo_screenwidth = tk_root.winfo_screenwidth
    dialog.winfo_screenheight = tk_root.winfo_screenheight

    tk_root._warpsimlab_display_settings = summary_settings

    return dialog


START, END = "Start Simulation", "End Simulation"
BEFORE, AFTER, LAST = "Year Before Retirement", "Year After Retirement", "Last Operating Year"


def _make_year_dialog(years, you, spouse=None, died=False, deaths=(999, 999)):
    """A simulation starting in 2025. people are (age, retirement age) pairs and deaths are their first years not alive."""
    terminal_year = -1
    if died:
        terminal_year = 2025 + years
    index = np.arange(years + 1)
    results = dict(year=2025 + index, terminal_year=terminal_year, husband_alive=index < deaths[0], wife_alive=index < deaths[1])
    people = [SimpleNamespace(age=age, retire_age=retire_age) for age, retire_age in (you, spouse or (30, 99))]
    return make_dialog(results, *people, SimpleNamespace(second_person_enabled=spouse is not None))


def _year_headings(monkeypatch, years, you, spouse=None, died=False, deaths=(999, 999)):
    dialog = _make_year_dialog(years, you, spouse, died, deaths)

    def build(dialog, notebook):
        tab = mod.ttk.Frame(notebook)
        dialog._add_year_headers(tab, dialog._get_display_indices(), "header")
        return tab

    return headers(build_tab(monkeypatch, build, dialog))


@pytest.mark.parametrize("years, you, spouse, died, expected", [
    # A single household, and couples whose later retirement counts.
    (10, (60, 65), None, False, [(START, 2026), (BEFORE, 2029), (AFTER, 2031), (END, 2035)]),
    (15, (60, 65), (58, 66), False, [(START, 2026), (BEFORE, 2032), (AFTER, 2034), (END, 2040)]),
    (15, (60, 68), (58, 60), False, [(START, 2026), (BEFORE, 2032), (AFTER, 2034), (END, 2040)]),
    # A disabled spouse is ignored. The unused person here would retire later.
    (10, (60, 65), None, True, [(START, 2026), (BEFORE, 2029), (AFTER, 2031), (LAST, 2034)]),
    # Already retired, retiring in the first year, and retiring in or after the last operating year.
    (10, (70, 60), None, False, [(START, 2026), ("Simulation Year 3", 2028), ("Simulation Year 7", 2032), (END, 2035)]),
    (10, (60, 61), None, False, [(START, 2026), ("Simulation Year 3", 2028), ("Simulation Year 7", 2032), (END, 2035)]),
    (10, (60, 70), None, False, [(START, 2026), ("Simulation Year 3", 2028), ("Simulation Year 7", 2032), (END, 2035)]),
    (10, (60, 69), None, True, [(START, 2026), ("Simulation Year 3", 2028), ("Simulation Year 6", 2031), (LAST, 2034)]),
    (30, (30, 65), None, False, [(START, 2026), ("Simulation Year 10", 2035), ("Simulation Year 20", 2045), (END, 2055)]),
    (12, (60, 62), (30, 65), False, [(START, 2026), ("Simulation Year 4", 2029), ("Simulation Year 8", 2033), (END, 2037)]),
    # The first and last retirements with distinct years on both sides, and their neighbors.
    (10, (60, 62), None, False, [(START, 2026), ("Simulation Year 3", 2028), ("Simulation Year 7", 2032), (END, 2035)]),
    (10, (60, 63), None, False, [(START, 2026), (BEFORE, 2027), (AFTER, 2029), (END, 2035)]),
    (10, (60, 68), None, False, [(START, 2026), (BEFORE, 2032), (AFTER, 2034), (END, 2035)]),
    (10, (60, 67), None, True, [(START, 2026), (BEFORE, 2031), (AFTER, 2033), (LAST, 2034)]),
    (10, (60, 68), None, True, [(START, 2026), ("Simulation Year 3", 2028), ("Simulation Year 6", 2031), (LAST, 2034)]),
    (5, (60, 62), None, False, [(START, 2026), ("Simulation Year 2", 2027), ("Simulation Year 3", 2028), (END, 2030)]),
    (5, (60, 63), None, False, [(START, 2026), (BEFORE, 2027), (AFTER, 2029), (END, 2030)]),
    (5, (60, 64), None, False, [(START, 2026), ("Simulation Year 2", 2027), ("Simulation Year 3", 2028), (END, 2030)]),
    (4, (60, 62), None, False, [(START, 2026), ("Simulation Year 2", 2027), ("Simulation Year 3", 2028), (END, 2029)]),
    # Short simulations show every operating year. The year of death is not one of them.
    (1, (70, 60), None, False, [(START, 2026)]),
    (2, (70, 60), None, False, [(START, 2026), (END, 2027)]),
    (4, (70, 60), None, False, [(START, 2026), ("Simulation Year 2", 2027), ("Simulation Year 3", 2028), (END, 2029)]),
    (5, (70, 60), None, True, [(START, 2026), ("Simulation Year 2", 2027), ("Simulation Year 3", 2028), (LAST, 2029)]),
    (5, (70, 60), None, False, [(START, 2026), ("Simulation Year 2", 2027), ("Simulation Year 3", 2028), (END, 2030)]),
])
def test_displayed_years_and_headings(monkeypatch, years, you, spouse, died, expected):
    assert _year_headings(monkeypatch, years, you, spouse, died) == [f"{label} ({year})" for label, year in expected]


@pytest.mark.parametrize("swap", [False, True], ids=["spouse-dies", "you-die"])
@pytest.mark.parametrize("survivor, deceased, death, retirement", [
    # The deceased person planned to retire after the survivor, and died before or after the survivor's retirement.
    ((60, 65), (58, 70), 3, 5), ((60, 65), (58, 70), 8, 8),
    # The survivor was already retired, so the death of the last worker begins household retirement.
    ((70, 60), (50, 70), 6, 6),
    # The deceased person had already retired, before or after the survivor.
    ((60, 65), (60, 63), 10, 5), ((60, 63), (60, 65), 10, 5),
    # The survivor retires after both the death and the deceased person's planned retirement.
    ((60, 70), (60, 65), 3, 10),
])
def test_only_surviving_members_determine_retirement(monkeypatch, survivor, deceased, death, retirement, swap):
    people, deaths = (survivor, deceased), (999, death)
    if swap:
        people, deaths = (deceased, survivor), (death, 999)
    start = 2025 + retirement
    expected = [(START, 2026), (BEFORE, start - 1), (AFTER, start + 1), (END, 2040)]
    assert _year_headings(monkeypatch, 15, *people, deaths=deaths) == [f"{label} ({year})" for label, year in expected]


@pytest.mark.parametrize("died", [False, True])
def test_displayed_years_never_repeat(died):
    # A death in the first year leaves no operating years and is tested below.
    for years in range(1 + died, 41):
        last = years - died
        for wait in range(-1, years + 3):
            dialog = _make_year_dialog(years, (60, 60 + wait), died=died)
            indices = dialog._get_display_indices()
            assert indices == sorted(set(indices)), (years, wait)
            assert len(indices) == min(4, last), (years, wait)
            assert (indices[0], indices[-1]) == (1, last), (years, wait)
            # Retirement is compared whenever its neighbors differ from both ends.
            assert dialog.compare_retirement == (1 < wait - 1 and wait + 1 < last), (years, wait)


def test_death_in_the_first_year_leaves_no_operating_years(monkeypatch):
    assert _year_headings(monkeypatch, 1, (70, 60), died=True) == ["No Operating Years"]


def test_complete_dialog_shows_five_tabs_with_the_value_basis_and_mode(tk_root):
    tk_root._warpsimlab_display_settings = _make_summary_settings()
    source = _make_tab_dialog()
    dialog = mod.SummaryDialog(source.results, _make_overview_person(60, 62), _make_overview_person(59, 63), source.sim_config, root=tk_root)
    try:
        notebook = next(widget for frame in dialog.winfo_children() for widget in frame.winfo_children() if isinstance(widget, ttk.Notebook))
        assert [notebook.tab(tab, "text") for tab in notebook.tabs()] == ["Portfolio", "Income", "Cash Flow", "Taxes", "Summary"]
        assert dialog.title() == "Simulation Summary (Nominal - Expense Mode)"
    finally:
        dialog.destroy()


def test_summary_startup_maximized(monkeypatch, tk_root):
    settings = _make_summary_settings(sizing_mode=SUMMARY_DIALOG_MAXIMIZED)
    dialog = _make_bare_dialog(tk_root, settings)

    calls = []
    monkeypatch.setattr(mod, "set_window_maximized", lambda window: calls.append("maximized"))

    dialog._apply_summary_startup_settings(1100, 750)

    assert calls == ["maximized"]


def test_remembered_maximized_geometry_has_priority(monkeypatch, tk_root):
    settings = _make_summary_settings(
        sizing_mode=SUMMARY_DIALOG_AUTOMATIC,
        remember_geometry=True,
        last_maximized=True,
    )
    dialog = _make_bare_dialog(tk_root, settings)

    calls = []
    monkeypatch.setattr(mod, "set_window_maximized", lambda window: calls.append("maximized"))

    dialog._apply_summary_startup_settings(1100, 750)

    assert calls == ["maximized"]


def test_remembered_normal_geometry_has_priority(monkeypatch, tk_root):
    settings = _make_summary_settings(
        sizing_mode=SUMMARY_DIALOG_MAXIMIZED,
        remember_geometry=True,
        last_geometry="1000x700+20+30",
        last_maximized=False,
    )
    dialog = _make_bare_dialog(tk_root, settings)

    normal_calls = []
    geometry_calls = []

    monkeypatch.setattr(mod, "geometry_is_visible", lambda *args: True)
    monkeypatch.setattr(mod, "set_window_normal", lambda window: normal_calls.append(True))
    dialog.geometry = geometry_calls.append

    dialog._apply_summary_startup_settings(1100, 750)

    assert normal_calls == [True]
    assert geometry_calls == ["1000x700+20+30"]


def test_invalid_remembered_geometry_falls_back_to_selected_mode(monkeypatch, tk_root):
    settings = _make_summary_settings(
        sizing_mode=SUMMARY_DIALOG_MAXIMIZED,
        remember_geometry=True,
        last_geometry="1000x700+20+30",
        last_maximized=False,
    )
    dialog = _make_bare_dialog(tk_root, settings)

    calls = []

    monkeypatch.setattr(mod, "geometry_is_visible", lambda *args: False)
    monkeypatch.setattr(mod, "set_window_maximized", lambda window: calls.append("maximized"))

    dialog._apply_summary_startup_settings(1100, 750)

    assert calls == ["maximized"]


def test_save_summary_geometry_does_nothing_when_disabled(monkeypatch, tk_root):
    settings = _make_summary_settings(remember_geometry=False)
    dialog = _make_bare_dialog(tk_root, settings)

    saved = []
    monkeypatch.setattr(mod, "save_display_settings", lambda value: saved.append(value))

    dialog._save_summary_geometry()

    assert saved == []


def test_save_summary_geometry_records_normal_geometry(monkeypatch, tk_root):
    settings = _make_summary_settings(remember_geometry=True)
    dialog = _make_bare_dialog(tk_root, settings)

    dialog.update_idletasks = lambda: None
    dialog.winfo_geometry = lambda: "1200x800+40+50"

    monkeypatch.setattr(mod, "window_is_maximized", lambda window: False)

    saved = []
    monkeypatch.setattr(mod, "save_display_settings", lambda value: saved.append(value))

    dialog._save_summary_geometry()

    summary = settings["summary_dialog"]

    assert summary["last_maximized"] is False
    assert summary["last_geometry"] == "1200x800+40+50"
    assert saved == [settings]


def test_save_summary_geometry_records_maximized_state(monkeypatch, tk_root):
    settings = _make_summary_settings(
        remember_geometry=True,
        last_geometry="1000x700+10+20",
    )
    dialog = _make_bare_dialog(tk_root, settings)

    dialog.update_idletasks = lambda: None
    monkeypatch.setattr(mod, "window_is_maximized", lambda window: True)
    monkeypatch.setattr(mod, "save_display_settings", lambda value: None)

    dialog._save_summary_geometry()

    assert settings["summary_dialog"]["last_maximized"] is True
    assert settings["summary_dialog"]["last_geometry"] == "1000x700+10+20"


def test_summary_configure_debounces_resize_events():
    dialog = mod.SummaryDialog.__new__(mod.SummaryDialog)
    dialog._summary_scale_after_id = None

    scheduled = []
    cancelled = []

    dialog.after = lambda delay, callback: scheduled.append((delay, callback)) or "after-id"
    dialog.after_cancel = cancelled.append

    event = SimpleNamespace(widget=dialog)

    dialog._on_summary_configure(event)

    assert dialog._summary_scale_after_id == "after-id"
    assert scheduled[0][0] == 50
    assert cancelled == []

    dialog._on_summary_configure(event)

    assert cancelled == ["after-id"]
    assert len(scheduled) == 2


def test_update_summary_scale_changes_scale_and_generates_event():
    dialog = mod.SummaryDialog.__new__(mod.SummaryDialog)

    dialog._summary_scale_after_id = "after-id"
    dialog._summary_reference_width = 1000
    dialog._summary_reference_height = 500
    dialog._warpsimlab_gui_scale = 1.0
    dialog._scaling_root = dialog

    dialog.winfo_width = lambda: 1500
    dialog.winfo_height = lambda: 750

    events = []
    dialog.event_generate = lambda name, **kwargs: events.append((name, kwargs))

    dialog._update_summary_scale()

    assert dialog._summary_scale_after_id is None
    assert dialog._warpsimlab_gui_scale == 1.5
    assert events == [("<<WARPSimLabScaleChanged>>", {"when": "tail"})]


def test_update_summary_scale_ignores_insignificant_change():
    dialog = mod.SummaryDialog.__new__(mod.SummaryDialog)

    dialog._summary_scale_after_id = "after-id"
    dialog._summary_reference_width = 1000
    dialog._summary_reference_height = 500
    dialog._warpsimlab_gui_scale = 1.0
    dialog._scaling_root = dialog

    dialog.winfo_width = lambda: 1005
    dialog.winfo_height = lambda: 502

    events = []
    dialog.event_generate = lambda name, **kwargs: events.append(name)

    dialog._update_summary_scale()

    assert dialog._summary_scale_after_id is None
    assert dialog._warpsimlab_gui_scale == 1.0
    assert events == []


def test_close_dialog_saves_before_destroy():
    dialog = mod.SummaryDialog.__new__(mod.SummaryDialog)

    calls = []
    dialog._save_summary_geometry = lambda: calls.append("save")
    dialog.destroy = lambda: calls.append("destroy")

    dialog._close_dialog()

    assert calls == ["save", "destroy"]


def test_portfolio_tab_builds(tk_root):
    notebook = ttk.Notebook(tk_root)
    dialog = _make_tab_dialog()

    tab = build_portfolio_tab(dialog, notebook)

    assert tab.winfo_exists()
    assert len(notebook.tabs()) == 1


def test_income_tab_builds(tk_root):
    notebook = ttk.Notebook(tk_root)
    dialog = _make_tab_dialog()

    tab = build_income_tab(dialog, notebook)

    assert tab.winfo_exists()
    assert len(notebook.tabs()) == 1


def test_cash_flow_tab_builds(tk_root):
    notebook = ttk.Notebook(tk_root)
    dialog = _make_tab_dialog()

    tab = build_cash_flow_tab(dialog, notebook)

    assert tab.winfo_exists()
    assert len(notebook.tabs()) == 1


def test_taxes_tab_builds(tk_root):
    notebook = ttk.Notebook(tk_root)
    dialog = _make_tab_dialog()

    tab = build_taxes_tab(dialog, notebook)

    assert tab.winfo_exists()
    assert len(notebook.tabs()) == 1


def test_summary_tab_builds(tk_root):
    notebook = ttk.Notebook(tk_root)
    dialog = _make_tab_dialog()

    tab = build_summary_tab(dialog, notebook)

    assert tab.winfo_exists()
    assert len(notebook.tabs()) == 1