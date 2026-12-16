# tests/gui/test_gui_portfolio.py

from __future__ import annotations

from dataclasses import dataclass
import tkinter as tk
from tkinter import ttk

import pytest


@dataclass
class DummyPortfolio:
    equity_pre: float = 0.0
    equity_post: float = 0.0
    equity_roth: float = 0.0

    bond_pre: float = 0.0
    bond_post: float = 0.0
    bond_roth: float = 0.0

    cash_pre: float = 0.0
    cash_post: float = 0.0
    cash_roth: float = 0.0

    hsa_cash: float = 0.0
    hsa_equity: float = 0.0
    hsa_bond: float = 0.0

    real_estate: float = 0.0


@pytest.fixture
def tk_root():
    """
    Use a withdrawn root for reliability on CI/headless-ish setups.
    Do not assert winfo_ismapped(); use winfo_manager() instead.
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
    """
    gui_portfolioDollars imports Tooltip. Patch it to a no-op so tests don't
    depend on tooltip behavior or Tk timing details.
    """
    from src.warpsimlab.gui import gui_portfolioDollars as mod

    class DummyTooltip:
        def __init__(self, *args, **kwargs):
            pass

    monkeypatch.setattr(mod, "Tooltip", DummyTooltip, raising=True)
    return mod

def _all_texts(widget: tk.Misc) -> list[str]:
    out: list[str] = []

    for w in widget.winfo_children():
        if isinstance(w, (ttk.Label, ttk.LabelFrame, ttk.Checkbutton, ttk.Button, ttk.Radiobutton)):
            try:
                out.append(w.cget("text"))
            except tk.TclError:
                pass

        out.extend(_all_texts(w))

    return out


def _count_entries(widget: tk.Misc) -> int:
    return sum(isinstance(w, ttk.Entry) for w in widget.winfo_children())


def _is_gridded(widget: tk.Misc) -> bool:
    """
    Works even when the root window is withdrawn.
    If managed by grid => "grid"; if removed => "".
    """
    return widget.winfo_manager() == "grid"


def test_basic_mode_builds_only_savings_row(mod_no_tooltip, tk_root):
    mod = mod_no_tooltip

    h = DummyPortfolio(cash_post=1234)
    w = DummyPortfolio(cash_post=999)

    frame = mod.PortfolioDollarsEditFrame(tk_root, husband_portfolio=h, wife_portfolio=w, mode="Basic")
    frame.pack()

    texts = _all_texts(frame)
    assert "Savings ($)" in texts

    # In Basic mode, only husband + wife savings entries
    assert _count_entries(frame) == 6

    # Derived toggle is not added in Basic mode (build_fields returns early)
    assert "Derived Statistics" not in texts


def test_bind_var_sets_portfolio_value_and_ignores_invalid(mod_no_tooltip, tk_root, monkeypatch):
    mod = mod_no_tooltip

    h = DummyPortfolio()
    frame = mod.PortfolioDollarsEditFrame(tk_root, husband_portfolio=h, wife_portfolio=None, mode="Advanced")
    frame.pack()
    shown_errors = []
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: shown_errors.append((args, kwargs)))

    scheduled = {"idle_calls": 0, "cancel_calls": 0}

    def fake_after_idle(fn):
        scheduled["idle_calls"] += 1
        fn()  # run immediately for determinism
        return "ID1"

    def fake_after_cancel(_id):
        scheduled["cancel_calls"] += 1

    monkeypatch.setattr(frame, "after_idle", fake_after_idle, raising=True)
    monkeypatch.setattr(frame, "after_cancel", fake_after_cancel, raising=True)

    called = {"totals": 0}

    monkeypatch.setattr(
        frame,
        "_update_totals",
        lambda: called.__setitem__("totals", called["totals"] + 1),
        raising=True,
    )

    var = frame.h_vars["equity_pre"]

    # A typed value with commas should parse and set the portfolio value.
    var.set("1,234.5")
    assert var.dirty is True
    assert frame._validate_portfolio_field_on_focusout(var.get(), "husband", "equity_pre") is True

    assert h.equity_pre == pytest.approx(1234.5)
    assert var.dirty is False

    # Formatting is deferred to the toplevel idle queue; totals are scheduled on the frame.
    assert var.get() == "1,234.5"
    tk_root.update_idletasks()
    assert var.get() == "1,234"
    assert var.dirty is False
    assert scheduled["idle_calls"] == 1
    assert called["totals"] == 1

    prev = h.equity_pre

    # Invalid input should be rejected: no portfolio value change.
    var.set("not a number")
    assert frame._validate_portfolio_field_on_focusout(var.get(), "husband", "equity_pre") is True
    tk_root.update_idletasks()

    assert h.equity_pre == prev
    assert var.get() == "1,234"

    # The invalid path also restores the formatted current value and updates totals.
    assert scheduled["idle_calls"] == 2
    assert called["totals"] == 2
    assert len(shown_errors) == 1
    assert shown_errors[0][0][0] == "Invalid Input"
    assert tk_root._warpsimlab_validation_failed is True


def test_untouched_portfolio_field_retains_original_precision(mod_no_tooltip, tk_root, monkeypatch):
    mod = mod_no_tooltip

    h = DummyPortfolio(equity_pre=1234.56)
    frame = mod.PortfolioDollarsEditFrame(tk_root, husband_portfolio=h, wife_portfolio=None, mode="Advanced")
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: pytest.fail("no error expected"))
    var = frame.h_vars["equity_pre"]

    assert var.get() == "1,235"
    assert frame._validate_portfolio_field_on_focusout(var.get(), "husband", "equity_pre") is True
    tk_root.update_idletasks()

    assert h.equity_pre == 1234.56


def test_advanced_mode_builds_roth_hsa_and_total_rows(mod_no_tooltip, tk_root):
    mod = mod_no_tooltip

    h = DummyPortfolio(
        equity_pre=100,
        equity_post=200,
        equity_roth=300,
        bond_pre=400,
        bond_post=500,
        bond_roth=600,
        cash_pre=700,
        cash_post=800,
        cash_roth=900,
        hsa_cash=1000,
    )

    frame = mod.PortfolioDollarsEditFrame(
        tk_root,
        husband_portfolio=h,
        wife_portfolio=None,
        mode="Advanced",
    )
    frame.pack()

    texts = _all_texts(frame)

    assert "Tax-Deferred" in texts
    assert "Taxable" in texts
    assert "Roth" in texts
    assert "HSA" in texts

    assert texts.count("Stocks") == 4
    assert texts.count("Bonds") == 4
    assert texts.count("Cash") == 4
    assert texts.count("Total") == 4

    assert "Portfolio Total" in texts

    assert frame.h_vars["equity_roth"].get() == "300"
    assert frame.h_vars["bond_roth"].get() == "600"
    assert frame.h_vars["cash_roth"].get() == "900"
    assert frame.h_vars["hsa_equity"].get() == "0"
    assert frame.h_vars["hsa_bond"].get() == "0"
    assert frame.h_vars["hsa_cash"].get() == "1,000"

    assert frame.column_total_vars["husband"].get().replace(",", "") == "5500"
    assert frame.column_total_vars["wife"].get() == "--"
    assert frame.column_total_vars["total"].get().replace(",", "") == "5500"


def test_update_totals_populates_row_and_column_totals_for_couple(mod_no_tooltip, tk_root):
    mod = mod_no_tooltip

    h = DummyPortfolio(equity_pre=100, cash_post=50, equity_roth=25)
    w = DummyPortfolio(equity_pre=200, cash_post=75, hsa_cash=10)

    frame = mod.PortfolioDollarsEditFrame(
        tk_root,
        husband_portfolio=h,
        wife_portfolio=w,
        mode="Advanced",
    )
    frame.pack()

    frame.h_vars["equity_pre"].set("100")
    frame.w_vars["equity_pre"].set("200")
    frame.h_vars["cash_post"].set("50")
    frame.w_vars["cash_post"].set("75")
    frame.h_vars["equity_roth"].set("25")
    frame.w_vars["hsa_cash"].set("10")

    frame._update_totals()

    assert frame.row_total_vars["equity_pre"].get() == "300"
    assert frame.row_total_vars["cash_post"].get() == "125"
    assert frame.row_total_vars["equity_roth"].get() == "25"
    assert frame.row_total_vars["hsa_cash"].get() == "10"

    assert frame.column_total_vars["husband"].get() == "175"
    assert frame.column_total_vars["wife"].get() == "285"
    assert frame.column_total_vars["total"].get() == "460"


