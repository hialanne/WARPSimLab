# test_gui_expenses.py

from __future__ import annotations

import tkinter as tk
from types import SimpleNamespace

import pytest

TEST_START_YEAR = 2025

@pytest.fixture
def tk_root():
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk not available")
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def no_tooltip(monkeypatch):
    from src.warpsimlab.gui import gui_expenses as mod

    class DummyTooltip:
        def __init__(self, *args, **kwargs):
            pass

    monkeypatch.setattr(mod, "Tooltip", DummyTooltip, raising=True)
    return mod


def _make_expense(start=2025, end=None, cost=1000.0, comment="test", is_hsa_eligible=False):
    return {
        "start_year": start,
        "end_year": end,
        "cost": cost,
        "comment": comment,
        "is_hsa_eligible": is_hsa_eligible,
    }


def test_initial_rows_created_from_model(tk_root, no_tooltip):
    mod = no_tooltip

    expenses = [_make_expense(), _make_expense(2030, 2040, 2000)]
    model = SimpleNamespace(expenses=expenses)

    frame = mod.ExpensesEditFrame(tk_root, model, start_year=TEST_START_YEAR)
    frame.pack()

    assert frame.expensesDict is model
    assert len(frame.row_vars) == 2

    # rows start at grid row 2
    assert frame.row_vars[0]["row"] == 2
    assert frame.row_vars[1]["row"] == 3

    # add button positioned after rows
    assert int(frame.add_button.grid_info()["row"]) == frame.next_row


def test_add_new_expense_updates_model_and_ui(tk_root, no_tooltip):
    mod = no_tooltip

    model = SimpleNamespace(expenses=[])
    frame = mod.ExpensesEditFrame(tk_root, model, start_year=TEST_START_YEAR)
    frame.pack()

    frame._add_new_expense()

    assert len(model.expenses) == 1
    assert len(frame.row_vars) == 1

    new_exp = model.expenses[0]
    assert new_exp["start_year"] == TEST_START_YEAR
    assert new_exp["end_year"] == TEST_START_YEAR
    assert new_exp["cost"] == 0.0
    assert new_exp["comment"] == ""
    assert new_exp["is_hsa_eligible"] is False


def test_stringvar_updates_model_values(tk_root, no_tooltip):
    mod = no_tooltip

    exp = _make_expense()
    model = SimpleNamespace(expenses=[exp])

    frame = mod.ExpensesEditFrame(tk_root, model, start_year=TEST_START_YEAR)
    frame.pack()

    expense_id_str = str(id(exp))
    row = frame.row_vars[0]

    # Type the new values, then validate them as focus-out would.
    row["start_var"].set("2030")
    row["cost_var"].set("1500")
    assert frame._validate_expense_field_on_focusout("2030", expense_id_str, "start_year") is True
    assert frame._validate_expense_field_on_focusout("1500", expense_id_str, "cost") is True

    tk_root.update()
    tk_root.update_idletasks()

    comment_entry = row["widgets"][4]

    comment_entry.delete(0, "end")
    comment_entry.insert(0, "updated")
    comment_entry.event_generate("<KeyRelease>")

    tk_root.update()
    tk_root.update_idletasks()

    assert exp["start_year"] == 2030
    assert exp["cost"] == 1500.0
    assert exp["comment"] == "updated"


def test_untouched_expense_cost_retains_original_precision(tk_root, no_tooltip, monkeypatch):
    mod = no_tooltip
    exp = _make_expense()
    exp["cost"] = 1234.567
    frame = mod.ExpensesEditFrame(tk_root, SimpleNamespace(expenses=[exp]), start_year=TEST_START_YEAR)
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: pytest.fail("no error expected"))
    cost_var = frame.row_vars[0]["cost_var"]

    assert frame._validate_expense_field_on_focusout(cost_var.get(), str(id(exp)), "cost") is True
    tk_root.update_idletasks()

    assert exp["cost"] == 1234.567


def test_rejected_end_year_preserves_expense_and_marks_failure(tk_root, no_tooltip, monkeypatch):
    mod = no_tooltip
    exp = _make_expense(2030)
    frame = mod.ExpensesEditFrame(tk_root, SimpleNamespace(expenses=[exp]), start_year=TEST_START_YEAR)
    errors = []
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: errors.append(args))
    end_var = frame.row_vars[0]["end_var"]
    before = dict(exp)

    end_var.set("2029")
    assert frame._validate_expense_field_on_focusout("2029", str(id(exp)), "end_year") is True
    tk_root.update_idletasks()

    assert exp == before
    assert end_var.get() == ("" if before["end_year"] is None else str(before["end_year"]))
    assert len(errors) == 1
    assert tk_root._warpsimlab_validation_failed is True


def test_delete_row_removes_model_and_widgets(tk_root, no_tooltip):
    mod = no_tooltip

    e1 = _make_expense()
    e2 = _make_expense(2030)

    model = SimpleNamespace(expenses=[e1, e2])

    frame = mod.ExpensesEditFrame(tk_root, model, start_year=TEST_START_YEAR)
    frame.pack()

    assert len(frame.row_vars) == 2

    frame._delete_row(e1)

    assert e1 not in model.expenses
    assert len(frame.row_vars) == 1


def test_regrid_rows_after_delete(tk_root, no_tooltip):
    mod = no_tooltip

    expenses = [_make_expense(), _make_expense(), _make_expense()]
    model = SimpleNamespace(expenses=expenses)

    frame = mod.ExpensesEditFrame(tk_root, model, start_year=TEST_START_YEAR)
    frame.pack()

    frame._delete_row(expenses[1])

    assert len(frame.row_vars) == 2

    # rows should compact to 2 and 3
    assert frame.row_vars[0]["row"] == 2
    assert frame.row_vars[1]["row"] == 3

    # add button should follow
    assert int(frame.add_button.grid_info()["row"]) == frame.next_row