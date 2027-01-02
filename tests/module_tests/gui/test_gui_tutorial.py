# test_gui_tutorial.py

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import pytest


@pytest.fixture
def tk_root():
    try:
        root = tk.Tk()
    except tk.TclError as e:
        pytest.skip(f"Tk unavailable: {e}")
    root.withdraw()
    yield root
    root.destroy()


def _iter_descendants(widget):
    """Yield all descendants of a widget (depth-first)."""
    for child in widget.winfo_children():
        yield child
        yield from _iter_descendants(child)


def test_frame_builds_successfully(tk_root):
    from src.warpsimlab.gui import gui_tutorial as mod

    frame = mod.TutorialFrame(tk_root)
    frame.pack()

    assert frame.title == "Tutorials"
    assert len(frame.winfo_children()) > 0


def _buttons(frame):
    return [widget for widget in _iter_descendants(frame) if isinstance(widget, ttk.Button)]


def test_each_tutorial_button_starts_its_own_tutorial(tk_root):
    from src.warpsimlab.gui import gui_tutorial as mod

    started = []
    frame = mod.TutorialFrame(tk_root, start_basic_tutorial_callback=lambda: started.append("basic"),
                              start_advanced_building_tutorial_callback=lambda: started.append("building"),
                              start_advanced_analysis_tutorial_callback=lambda: started.append("analysis"))
    # The three tutorials are the only buttons. The retired PDF guides have none.
    buttons = {button.cget("text"): button for button in _buttons(frame)}
    assert list(buttons) == ["Start Basic Tutorial", "Start Building Tutorial", "Start Analysis Tutorial"]
    assert len(_buttons(frame)) == 3
    sections = []
    for button, tutorial in zip(buttons.values(), ("basic", "building", "analysis")):
        sections.append(button.master.cget("text"))
        started.clear()
        button.invoke()
        assert started == [tutorial]
    assert sections == ["Basic Tutorial", "Advanced Tutorial 1: Build the Simulation", "Advanced Tutorial 2: Analyze Results"]


def test_tutorial_without_a_callback_has_no_button(tk_root):
    from src.warpsimlab.gui import gui_tutorial as mod

    assert _buttons(mod.TutorialFrame(tk_root)) == []
    frame = mod.TutorialFrame(tk_root, start_advanced_building_tutorial_callback=lambda: None)
    assert [button.cget("text") for button in _buttons(frame)] == ["Start Building Tutorial"]
