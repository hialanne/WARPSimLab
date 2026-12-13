import copy
import tkinter as tk
from tkinter import ttk

import pytest

from src.warpsimlab.gui.reports import gui_reportEstate as mod
from src.warpsimlab.gui.reports.gui_reportEstate import EstateReportFrame
from tests.architectural_helpers import make_person

# Production default Estate Report options from gui_init, with a fixed horizon of 30 years.
DEFAULT_OPTIONS = {
    "simulation_overrides": {"include_realestate": None, "inflation_mode": None, "longevity_mode": "longer_life", "fixed_years_to_simulate": 30},
    "analysis": {"include_monte_carlo_analysis": True, "include_longevity_analysis": True, "include_sequence_risk_analysis": True},
    "output": {"generate_html": True, "open_report_in_browser": False},
}


class DummyParentGUI:
    def __init__(self, root, second_person_enabled=True):
        self.root = root
        self.simulation_controls = {"include_realestate": True, "inflation_mode": "real", "second_person_enabled": second_person_enabled}
        self.simulation_settings = {"years_to_simulate": 25}
        self.husband = make_person(age=60, sex="male", modeled_death_age=90)
        self.wife = make_person(age=58, sex="female", modeled_death_age=92)
        self.edit_blank_calls = 0
        self.run_calls = []

    def edit_blank(self):
        self.edit_blank_calls += 1

    def run_simulation_from_gui(self, *, sim_type):
        self.run_calls.append(sim_type)


@pytest.fixture
def tk_root():
    try:
        root = tk.Tk()
    except tk.TclError as e:
        pytest.skip(f"Tk not available: {e}")

    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def errors(monkeypatch):
    shown = []
    monkeypatch.setattr(mod.messagebox, "showerror", lambda title, message, parent=None: shown.append((title, message, parent)))
    return shown


def _make_frame(tk_root, options=None, second_person_enabled=True):
    if options is None:
        options = copy.deepcopy(DEFAULT_OPTIONS)
    parent_gui = DummyParentGUI(tk_root, second_person_enabled)
    return EstateReportFrame(tk_root, report_options=options, parent_gui=parent_gui), options, parent_gui


def _widget_texts(widget, widget_type):
    out = []
    for child in widget.winfo_children():
        if isinstance(child, widget_type):
            out.append(child.cget("text"))
        out.extend(_widget_texts(child, widget_type))
    return out


def test_frame_shows_title_and_choices_and_defers_unset_overrides_to_household_settings(tk_root):
    frame, options, _ = _make_frame(tk_root)

    assert "Reports > Estate Report" in _widget_texts(frame, ttk.Label)
    assert _widget_texts(frame, ttk.Checkbutton) == ["Monte Carlo Analysis", "Sequence Risk Analysis", "Longevity Analysis", "HTML Report", "Open HTML report in web browser when complete", "Include Real Estate"]
    assert frame.options is options
    # None overrides fall back to the household's own simulation controls.
    assert frame.include_realestate_var.get() is True
    assert frame.inflation_mode_var.get() == "real"
    assert frame.longevity_mode_var.get() == "longer_life"
    assert frame.include_monte_carlo_analysis_var.get() is True
    assert frame.generate_html_var.get() is True
    assert frame.open_report_in_browser_var.get() is False


def test_explicit_overrides_take_precedence_over_household_settings(tk_root):
    options = copy.deepcopy(DEFAULT_OPTIONS)
    options["simulation_overrides"].update(include_realestate=False, inflation_mode="nominal", longevity_mode="average")
    options["analysis"]["include_sequence_risk_analysis"] = False

    frame, _, _ = _make_frame(tk_root, options)

    assert frame.include_realestate_var.get() is False
    assert frame.inflation_mode_var.get() == "nominal"
    assert frame.longevity_mode_var.get() == "average"
    assert frame.include_sequence_risk_analysis_var.get() is False


@pytest.mark.parametrize("mode, summary, you, spouse", [
    ("longer_life", "Years to Simulate: 34", "89", "92"),
    ("average", "Years to Simulate: 28", "83", "86"),
    ("household", "Years to Simulate: 25", "90", "92"),
    ("fixed_years", "Years to Simulate: 30", "-", "-"),
])
def test_horizon_preview_follows_the_selected_longevity_mode(tk_root, mode, summary, you, spouse):
    frame, _, _ = _make_frame(tk_root)

    frame.longevity_mode_var.set(mode)
    frame._update_horizon_preview()

    assert frame.horizon_summary_var.get() == summary
    assert (frame.you_death_age_var.get(), frame.spouse_death_age_var.get()) == (you, spouse)
    assert (str(frame.fixed_years_entry.cget("state")) == "normal") is (mode == "fixed_years")


def test_single_person_household_has_no_spouse_column(tk_root):
    frame, _, _ = _make_frame(tk_root, second_person_enabled=False)

    assert "Spouse" not in _widget_texts(frame, ttk.Label)
    assert frame.horizon_summary_var.get() == "Years to Simulate: 29"
    assert frame.spouse_death_age_var.get() == "-"


def test_apply_saves_options_and_runs_estate_report(tk_root):
    frame, options, parent_gui = _make_frame(tk_root)
    frame.open_report_in_browser_var.set(True)
    frame.include_longevity_analysis_var.set(False)

    frame.apply_changes()

    # The resolved household values are saved, and a non-fixed mode keeps the stored fixed horizon.
    assert options["simulation_overrides"] == {"include_realestate": True, "inflation_mode": "real", "longevity_mode": "longer_life", "fixed_years_to_simulate": 30}
    assert options["analysis"] == {"include_monte_carlo_analysis": True, "include_longevity_analysis": False, "include_sequence_risk_analysis": True}
    assert options["output"] == {"generate_html": True, "open_report_in_browser": True}
    assert parent_gui.edit_blank_calls == 1
    assert parent_gui.run_calls == ["estate_report"]


def test_apply_saves_a_parsed_fixed_horizon(tk_root):
    frame, options, parent_gui = _make_frame(tk_root)
    frame.longevity_mode_var.set("fixed_years")
    frame.fixed_years_var.set("1,000")

    frame.apply_changes()

    assert options["simulation_overrides"]["longevity_mode"] == "fixed_years"
    assert options["simulation_overrides"]["fixed_years_to_simulate"] == 1000
    assert parent_gui.run_calls == ["estate_report"]


@pytest.mark.parametrize("fixed_years", ["0", "abc", ""])
def test_apply_with_invalid_fixed_horizon_shows_error_and_neither_saves_nor_runs(tk_root, errors, fixed_years):
    frame, options, parent_gui = _make_frame(tk_root)
    frame.longevity_mode_var.set("fixed_years")
    frame.fixed_years_var.set(fixed_years)

    frame.apply_changes()

    assert [(title, parent) for title, _, parent in errors] == [("Estate Report", tk_root)]
    assert options == DEFAULT_OPTIONS
    assert parent_gui.run_calls == []


def test_apply_without_html_shows_error_and_neither_saves_nor_runs(tk_root, errors):
    frame, options, parent_gui = _make_frame(tk_root)
    frame.generate_html_var.set(False)
    frame.open_report_in_browser_var.set(True)

    frame.apply_changes()

    assert errors == [("Estate Report", "Select HTML Report to generate the Estate Report.", tk_root)]
    assert options == DEFAULT_OPTIONS
    assert parent_gui.edit_blank_calls == 0
    assert parent_gui.run_calls == []


def test_cancel_discards_changes(tk_root):
    frame, options, parent_gui = _make_frame(tk_root)
    frame.open_report_in_browser_var.set(True)
    frame.inflation_mode_var.set("nominal")

    frame.cancel_changes()

    assert options == DEFAULT_OPTIONS
    assert parent_gui.edit_blank_calls == 1
    assert parent_gui.run_calls == []
