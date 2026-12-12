import tkinter as tk
from tkinter import ttk

import pytest

from src.warpsimlab.gui.reports import gui_reportEstate as mod
from src.warpsimlab.gui.reports.gui_reportEstate import EstateReportFrame


class DummyParentGUI:
    def __init__(self, root):
        self.root = root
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


def _make_frame(tk_root, generate_html=True, open_browser=False):
    options = {"output": {"generate_html": generate_html, "open_report_in_browser": open_browser}}
    parent_gui = DummyParentGUI(tk_root)
    return EstateReportFrame(tk_root, report_options=options, parent_gui=parent_gui), options, parent_gui


def _widget_texts(widget, widget_type):
    out = []
    for child in widget.winfo_children():
        if isinstance(child, widget_type):
            out.append(child.cget("text"))
        out.extend(_widget_texts(child, widget_type))
    return out


def test_frame_shows_title_and_output_choices_from_options(tk_root):
    frame, options, _ = _make_frame(tk_root, generate_html=True, open_browser=True)

    assert "Reports > Estate Report" in _widget_texts(frame, ttk.Label)
    assert _widget_texts(frame, ttk.Checkbutton) == ["HTML Report", "Open HTML report in web browser when complete"]
    assert frame.generate_html_var.get() is True
    assert frame.open_report_in_browser_var.get() is True
    assert frame.options is options


def test_apply_saves_options_and_runs_estate_report(tk_root):
    frame, options, parent_gui = _make_frame(tk_root)
    frame.open_report_in_browser_var.set(True)

    frame.apply_changes()

    assert options == {"output": {"generate_html": True, "open_report_in_browser": True}}
    assert parent_gui.edit_blank_calls == 1
    assert parent_gui.run_calls == ["estate_report"]


def test_apply_without_html_shows_error_and_neither_saves_nor_runs(tk_root, monkeypatch):
    errors = []
    monkeypatch.setattr(mod.messagebox, "showerror", lambda title, message, parent=None: errors.append((title, parent)))
    frame, options, parent_gui = _make_frame(tk_root, open_browser=False)
    frame.generate_html_var.set(False)
    frame.open_report_in_browser_var.set(True)

    frame.apply_changes()

    assert errors == [("Estate Report", tk_root)]
    assert options == {"output": {"generate_html": True, "open_report_in_browser": False}}
    assert parent_gui.edit_blank_calls == 0
    assert parent_gui.run_calls == []


def test_cancel_discards_changes(tk_root):
    frame, options, parent_gui = _make_frame(tk_root)
    frame.open_report_in_browser_var.set(True)

    frame.cancel_changes()

    assert options == {"output": {"generate_html": True, "open_report_in_browser": False}}
    assert parent_gui.edit_blank_calls == 1
    assert parent_gui.run_calls == []
