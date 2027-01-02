# tests/gui/test_gui_retirement.py

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import pytest


# Internal identifier and display label, in menu order.
WITHDRAWAL_STRATEGIES = [
    ("Off", "Off"), ("Percentage", "Initial Percentage"), ("Percentage + Inflation", "Initial Percentage + Inflation"),
    ("Fixed Dollar Amount", "Fixed Dollar Amount"), ("Fixed Dollar Amount + Inflation", "Fixed Dollar Amount + Inflation")]


@pytest.fixture
def tk_root():
    """
    Withdrawn root for CI/headless friendliness.
    Avoid winfo_ismapped(); use winfo_manager()/state instead.
    """
    try:
        root = tk.Tk()
    except tk.TclError as e:
        pytest.skip(f"Tk not available: {e}")
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def mod_no_tooltip(monkeypatch):
    from src.warpsimlab.gui import gui_withdrawals as mod

    monkeypatch.setattr(mod, "Tooltip", lambda *args, **kwargs: None)
    return mod


@pytest.fixture
def sequence_mod(monkeypatch):
    from src.warpsimlab.gui import gui_sequenceRisk as mod

    monkeypatch.setattr(mod, "Tooltip", lambda *args, **kwargs: None)
    return mod


@pytest.fixture
def rmd_mod(monkeypatch):
    from src.warpsimlab.gui import gui_rmdQcd as mod

    monkeypatch.setattr(mod, "Tooltip", lambda *args, **kwargs: None)
    return mod


def _all_texts(widget: tk.Misc) -> list[str]:
    """
    Recursively collect text strings from common text-bearing ttk widgets.
    """
    out: list[str] = []

    def visit(node: tk.Misc):
        for child in node.winfo_children():
            if isinstance(
                child,
                (ttk.Label, ttk.Checkbutton, ttk.Button, ttk.Radiobutton),
            ):
                try:
                    out.append(child.cget("text"))
                except tk.TclError:
                    pass

            visit(child)

    visit(widget)
    return out


def _find_child_checkbutton_texts(widget: tk.Misc) -> list[str]:
    """
    Scan both direct children and children of child frames to find
    checkbutton texts (since gui_retirement nests inside frames).
    """
    out: list[str] = []

    def visit(node: tk.Misc):
        for c in node.winfo_children():
            if isinstance(c, ttk.Checkbutton):
                try:
                    out.append(c.cget("text"))
                except tk.TclError:
                    pass
            visit(c)

    visit(widget)
    return out


def _menu_values(option_menu: ttk.OptionMenu) -> tuple[str, ...]:
    """
    Read the menu entries from a ttk.OptionMenu.
    """
    menu = option_menu["menu"]
    end = menu.index("end")
    if end is None:
        return ()
    return tuple(menu.entrycget(i, "label") for i in range(end + 1))


def _state(widget: tk.Misc) -> str:
    """
    ttk widgets expose state differently; most support cget('state').
    """
    try:
        return str(widget.cget("state"))
    except tk.TclError:
        # Some containers (Frame) don't have 'state'
        return ""


def test_builds_intro_and_mode_checkboxes(mod_no_tooltip, tk_root):
    mod = mod_no_tooltip

    control_vars = {"_controls_dict": {}}
    frame = mod.WithdrawalsEditFrame(tk_root, control_vars=control_vars, title="Retirement")
    frame.pack()

    texts = _all_texts(frame)

    # Top description label exists
    assert any("Choose how to calculate withdrawals" in t for t in texts)

    # Mode checkboxes exist (nested in frame, so scan recursively)
    cb_texts = _find_child_checkbutton_texts(frame)
    assert "Use Manually Entered Expenses" in cb_texts
    assert "Use Automatically Calculated Withdrawals" in cb_texts

    # Defaults: if use_mode missing, should set to "expenses"
    assert frame.controls["use_mode"] == "expenses"
    assert frame.use_expenses_var.get() is True
    assert frame.use_retirement_var.get() is False


def test_withdrawal_mode_menu_has_expected_options(mod_no_tooltip, tk_root):
    mod = mod_no_tooltip

    control_vars = {"_controls_dict": {}}
    frame = mod.WithdrawalsEditFrame(tk_root, control_vars=control_vars)
    frame.pack()

    values = _menu_values(frame.ret_mode_menu)
    assert values == tuple(label for _, label in WITHDRAWAL_STRATEGIES)

    # The default keeps its internal identifier and shows its display label.
    assert frame.controls["retirement_withdraw_mode"] == "Percentage + Inflation"
    assert frame.ret_mode_var.get() == "Initial Percentage + Inflation"


def test_controls_disabled_when_using_expenses_enabled_when_using_retirement(mod_no_tooltip, tk_root):
    mod = mod_no_tooltip

    control_vars = {"_controls_dict": {}}
    frame = mod.WithdrawalsEditFrame(tk_root, control_vars=control_vars)
    frame.pack()

    # Default is use_mode == "expenses" => controls disabled
    assert frame.controls["use_mode"] == "expenses"
    assert _state(frame.ret_mode_menu) == "disabled" or _state(frame.ret_mode_menu) == ""  # menu is a Menubutton
    assert _state(frame.pct_entry) == "disabled"
    assert _state(frame.dollars_entry) == "disabled"

    # Switch to retirement via UI var and invoke callback through the checkbutton
    frame.use_retirement_cb.invoke()

    assert frame.controls["use_mode"] == "retirement"
    assert frame.controls["always_use_expense_mode"] is False
    assert frame.use_expenses_var.get() is False
    assert frame.use_retirement_var.get() is True

    # Now controls enabled
    assert _state(frame.pct_entry) == "normal"
    assert _state(frame.dollars_entry) == "normal"
    # OptionMenu is a composite; the menubutton typically reports state
    assert _state(frame.ret_mode_menu) in ("normal", "")


def test_pct_and_dollars_write_back_to_controls_and_ignore_invalid(monkeypatch, mod_no_tooltip, tk_root):
    mod = mod_no_tooltip

    control_vars = {"_controls_dict": {}}
    frame = mod.WithdrawalsEditFrame(tk_root, control_vars=control_vars)
    frame.pack()

    shown_errors = []
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: shown_errors.append((args, kwargs)))

    assert frame.controls["retirement_withdraw_pct"] == 4.0
    assert frame.controls["retirement_withdraw_dollars"] == 0.0

    assert frame._validate_retirement_field("5.5", "retirement_withdraw_pct") is True
    tk_root.update()
    tk_root.update_idletasks()
    assert frame.controls["retirement_withdraw_pct"] == pytest.approx(5.5)
    assert frame.pct_var.get() == frame._format_retirement_field(5.5)

    assert frame._validate_retirement_field("12000", "retirement_withdraw_dollars") is True
    tk_root.update()
    tk_root.update_idletasks()
    assert frame.controls["retirement_withdraw_dollars"] == pytest.approx(12000.0)
    assert frame.dollars_var.get() == frame._format_retirement_dollars(12000.0)

    prev_pct = frame.controls["retirement_withdraw_pct"]
    assert frame._validate_retirement_field("bad", "retirement_withdraw_pct") is True
    tk_root.update()
    tk_root.update_idletasks()
    assert frame.controls["retirement_withdraw_pct"] == pytest.approx(prev_pct)
    assert frame.pct_var.get() == frame._format_retirement_field(prev_pct)

    prev_dollars = frame.controls["retirement_withdraw_dollars"]
    assert frame._validate_retirement_field("bad", "retirement_withdraw_dollars") is True
    tk_root.update()
    tk_root.update_idletasks()
    assert frame.controls["retirement_withdraw_dollars"] == pytest.approx(prev_dollars)
    assert frame.dollars_var.get() == frame._format_retirement_dollars(prev_dollars)

    assert len(shown_errors) == 2
    assert all(args[0] == "Invalid Input" for args, _kwargs in shown_errors)


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("retirement_withdraw_pct", "-1"),
        ("retirement_withdraw_pct", "NaN"),
        ("retirement_withdraw_pct", "inf"),
        ("retirement_withdraw_dollars", "-1"),
        ("retirement_withdraw_dollars", "NaN"),
        ("retirement_withdraw_dollars", "inf"),
    ],
)
def test_retirement_withdrawal_fields_reject_negative_and_nonfinite_values(
    monkeypatch,
    mod_no_tooltip,
    tk_root,
    field,
    bad_value,
):
    mod = mod_no_tooltip

    control_vars = {"_controls_dict": {}}
    frame = mod.WithdrawalsEditFrame(tk_root, control_vars=control_vars)
    frame.pack()

    shown_errors = []
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: shown_errors.append((args, kwargs)))

    original_value = frame.controls[field]

    assert frame._validate_retirement_field(bad_value, field) is True
    tk_root.update()
    tk_root.update_idletasks()

    assert frame.controls[field] == pytest.approx(original_value)
    assert len(shown_errors) == 1


@pytest.mark.parametrize(
    "field",
    [
        "retirement_withdraw_pct",
        "retirement_withdraw_dollars",
    ],
)
def test_retirement_withdrawal_zero_is_valid(monkeypatch, mod_no_tooltip, tk_root, field):
    mod = mod_no_tooltip

    control_vars = {"_controls_dict": {}}
    frame = mod.WithdrawalsEditFrame(tk_root, control_vars=control_vars)
    frame.pack()

    shown_errors = []
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: shown_errors.append((args, kwargs)))

    assert frame._validate_retirement_field("0", field) is True
    tk_root.update()
    tk_root.update_idletasks()

    assert frame.controls[field] == pytest.approx(0.0)
    assert shown_errors == []


def test_sequence_start_year_offset_accepts_nonnegative_integer(monkeypatch, sequence_mod, tk_root):
    mod = sequence_mod

    control_vars = {"_controls_dict": {}}
    frame = mod.SequenceRiskEditFrame(tk_root, control_vars=control_vars)
    frame.pack()

    shown_errors = []
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: shown_errors.append((args, kwargs)))

    assert frame._validate_sequence_start_year_offset("150") is True
    tk_root.update()
    tk_root.update_idletasks()

    assert frame.controls["sequence_risk_start_year_offset"] == 150
    assert frame.sequence_risk_start_year_offset_var.get() == "150"
    assert shown_errors == []


@pytest.mark.parametrize("bad_value", ["-1", "1.5", "bad", ""])
def test_sequence_start_year_offset_rejects_invalid_values(
    monkeypatch,
    sequence_mod,
    tk_root,
    bad_value,
):
    mod = sequence_mod

    control_vars = {"_controls_dict": {}}
    frame = mod.SequenceRiskEditFrame(tk_root, control_vars=control_vars)
    frame.pack()

    shown_errors = []
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: shown_errors.append((args, kwargs)))

    original_value = frame.controls["sequence_risk_start_year_offset"]

    assert frame._validate_sequence_start_year_offset(bad_value) is True
    tk_root.update()
    tk_root.update_idletasks()

    assert frame.controls["sequence_risk_start_year_offset"] == original_value
    assert frame.sequence_risk_start_year_offset_var.get() == str(original_value)
    assert len(shown_errors) == 1


def test_include_rmd_checkbox_default_and_writeback(rmd_mod, tk_root):
    mod = rmd_mod

    control_vars = {"_controls_dict": {}}
    settings = {"husband": dict(enabled=False, mode="Fixed Amount", amount=0.0,
                                percent=0.0, start_age=70.5, end_age=None)}
    frame = mod.RmdQcdEditFrame(tk_root, control_vars=control_vars, qcd_settings=settings)
    frame.pack()

    # Default include_rmd True if missing
    assert frame.rmd_var.get() is True

    # The checkbutton lives in rmd_frame
    assert isinstance(frame.rmd_cb, ttk.Checkbutton)
    assert frame.rmd_cb.cget("text") == "Include RMDs"

    # Toggle via invoke() and verify writeback
    frame.rmd_cb.invoke()
    assert frame.controls["include_rmd"] is False

    frame.rmd_cb.invoke()
    assert frame.controls["include_rmd"] is True


def test_mode_change_updates_controls_retirement_withdraw_mode(mod_no_tooltip, tk_root):
    mod = mod_no_tooltip

    # The amounts apply only to automatic withdrawals, so the entries need that mode as well as a strategy.
    control_vars = {"_controls_dict": {"use_mode": "retirement"}}
    frame = mod.WithdrawalsEditFrame(tk_root, control_vars=control_vars)
    frame.pack()

    # Set to "Off" should update controls and disable entries (via trace)
    frame.ret_mode_var.set("Off")
    assert frame.controls["retirement_withdraw_mode"] == "Off"
    assert _state(frame.pct_entry) == "disabled"
    assert _state(frame.dollars_entry) == "disabled"

    # Set to "Initial Percentage" should enable entries
    frame.ret_mode_var.set("Initial Percentage")
    assert frame.controls["retirement_withdraw_mode"] == "Percentage"
    assert _state(frame.pct_entry) == "normal"
    assert _state(frame.dollars_entry) == "normal"


def _withdrawal_frame(mod, tk_root, mode):
    controls = {"use_mode": "retirement", "retirement_withdraw_mode": mode, "retirement_withdraw_pct": 4.25,
                "retirement_withdraw_dollars": 40000.0}
    return mod.WithdrawalsEditFrame(tk_root, control_vars={"_controls_dict": controls})


def test_withdrawal_strategy_identifiers_are_the_ones_the_simulation_accepts():
    from src.warpsimlab.gui.gui_utils import WITHDRAWAL_MODE_LABELS
    from src.warpsimlab.sim.validation.simulationValidation import RETIREMENT_WITHDRAW_MODES

    assert list(WITHDRAWAL_MODE_LABELS.items()) == WITHDRAWAL_STRATEGIES
    assert set(WITHDRAWAL_MODE_LABELS) == RETIREMENT_WITHDRAW_MODES


@pytest.mark.parametrize("mode, label", WITHDRAWAL_STRATEGIES)
def test_saved_withdrawal_strategy_opens_with_its_display_label(mod_no_tooltip, tk_root, mode, label):
    frame = _withdrawal_frame(mod_no_tooltip, tk_root, mode)
    assert frame.ret_mode_var.get() == label
    assert frame.ret_mode_menu.cget("text") == label
    assert frame.controls["retirement_withdraw_mode"] == mode
    assert (frame.pct_var.get(), frame.dollars_var.get()) == ("4.25", "40,000")


@pytest.mark.parametrize("start", [mode for mode, _ in WITHDRAWAL_STRATEGIES])
def test_choosing_a_displayed_strategy_stores_its_internal_identifier(mod_no_tooltip, tk_root, start):
    """Reach every strategy from every other one through the real menu, leaving the entered amounts alone."""
    for index, (mode, label) in enumerate(WITHDRAWAL_STRATEGIES):
        frame = _withdrawal_frame(mod_no_tooltip, tk_root, start)
        frame.ret_mode_menu["menu"].invoke(index)
        assert frame.controls == {"use_mode": "retirement", "retirement_withdraw_mode": mode, "retirement_withdraw_pct": 4.25,
                                  "retirement_withdraw_dollars": 40000.0}
        assert frame.ret_mode_var.get() == label
        state = "normal"
        if mode == "Off":
            state = "disabled"
        # Every transition is a real menu command, so choosing the current strategy again also sets the entry states.
        assert (_state(frame.pct_entry), _state(frame.dollars_entry)) == (state, state)
        reopened = mod_no_tooltip.WithdrawalsEditFrame(tk_root, control_vars={"_controls_dict": frame.controls})
        assert reopened.ret_mode_var.get() == label


def _amount_states(frame):
    """States of the percentage and dollar rows, labels included."""
    states = set()
    for row in (frame.pct_frame, frame.dollars_frame):
        for widget in row.winfo_children():
            states.add(_state(widget))
    return states


@pytest.mark.parametrize("mode", [mode for mode, _ in WITHDRAWAL_STRATEGIES])
def test_amount_rows_are_enabled_only_for_an_automatic_strategy_other_than_off(mod_no_tooltip, tk_root, mode):
    """The rule holds when a saved plan opens and after each switch between expenses and automatic withdrawals."""
    frame = _withdrawal_frame(mod_no_tooltip, tk_root, mode)
    expected = {"normal"}
    if mode == "Off":
        expected = {"disabled"}
    for _ in range(2):
        assert _amount_states(frame) == expected
        # Off must stay selectable away from, so the strategy menu follows only the withdrawal mode.
        assert _state(frame.ret_mode_menu) == "normal"
        frame.use_expenses_cb.invoke()
        assert (frame.controls["use_mode"], _amount_states(frame), _state(frame.ret_mode_menu)) == ("expenses", {"disabled"}, "disabled")
        frame.use_retirement_cb.invoke()
        assert frame.controls["use_mode"] == "retirement"
    assert (frame.controls["retirement_withdraw_pct"], frame.controls["retirement_withdraw_dollars"]) == (4.25, 40000.0)


def test_strategy_change_while_using_expenses_leaves_the_amounts_disabled(mod_no_tooltip, tk_root):
    frame = mod_no_tooltip.WithdrawalsEditFrame(tk_root, control_vars={"_controls_dict": {"use_mode": "expenses"}})
    for _, label in WITHDRAWAL_STRATEGIES:
        frame.ret_mode_var.set(label)
        assert _amount_states(frame) == {"disabled"}, label


def test_consecutive_strategy_changes_keep_the_entries_usable(mod_no_tooltip, tk_root):
    frame = _withdrawal_frame(mod_no_tooltip, tk_root, "Percentage + Inflation")
    menu = frame.ret_mode_menu["menu"]
    for index in (0, 1, 3, 0, 4, 2):
        menu.invoke(index)
        assert frame.controls["retirement_withdraw_mode"] == WITHDRAWAL_STRATEGIES[index][0]
        assert (_state(frame.pct_entry) == "disabled") == (_state(frame.dollars_entry) == "disabled") == (index == 0)
    frame._validate_retirement_field("3.5", "retirement_withdraw_pct")
    frame._validate_retirement_field("55,000", "retirement_withdraw_dollars")
    assert (frame.controls["retirement_withdraw_pct"], frame.controls["retirement_withdraw_dollars"]) == (3.5, 55000.0)
