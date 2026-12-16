# test_gui_portfolioSimulation.py

from __future__ import annotations

import tkinter as tk

import pytest

#pytest.skip("Skipping GUI tests for now", allow_module_level=True)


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
def mod_no_tooltip(monkeypatch):
    from src.warpsimlab.gui import gui_portfolioSimulation as mod

    class DummyTooltip:
        def __init__(self, *args, **kwargs):
            pass

    monkeypatch.setattr(mod, "Tooltip", DummyTooltip, raising=True)
    return mod


def _base_settings():
    return {
        "start_year": 2025,
        "num_sims": 500,
        "use_fund_expenses": True,
        "rebalance_every_year": True,
        "fund_expense": 0.75,
        "initial_allocation_mode": "dont-rebalance",
        "custom_stock": 60.0,
        "custom_bonds": 30.0,
        "custom_cash": 10.0,
    }


def _edit(frame, field, raw):
    """Type into a settings field, then validate it as focus-out would."""
    var = frame.sims_var if field == "num_sims" else getattr(frame, f"{field}_var")
    var.set(raw)
    return frame._validate_sim_field(var.get(), field)


def test_init_sets_stringvars_from_settings(tk_root, mod_no_tooltip):
    mod = mod_no_tooltip

    settings = _base_settings()
    sim_vars = {"_settings_dict": settings}

    frame = mod.PortfolioSimulationEditFrame(tk_root, sim_vars)
    frame.pack()

    assert frame.start_year_var.get() == frame._format_sim_field("start_year", settings["start_year"])
    assert frame.sims_var.get() == frame._format_sim_field("num_sims", settings["num_sims"])
    assert frame.use_fund_expenses_var.get() is True
    assert frame.fund_expense_var.get() == frame._format_sim_field("fund_expense", settings["fund_expense"])
    assert frame.initial_allocation_mode_var.get() == settings["initial_allocation_mode"]


def test_rebalance_checkbox_updates_existing_settings(tk_root, mod_no_tooltip):
    settings = _base_settings()
    frame = mod_no_tooltip.PortfolioSimulationEditFrame(tk_root, {"_settings_dict": settings})
    assert frame.rebalance_every_year_var.get() is True
    frame.rebalance_every_year_cb.invoke()
    assert settings["rebalance_every_year"] is False
    frame.rebalance_every_year_cb.invoke()
    assert settings["rebalance_every_year"] is True

def test_bind_var_updates_settings_and_ignores_invalid(monkeypatch, tk_root, mod_no_tooltip):
    mod = mod_no_tooltip

    settings = _base_settings()
    sim_vars = {"_settings_dict": settings}

    frame = mod.PortfolioSimulationEditFrame(tk_root, sim_vars)
    frame.pack()

    shown_errors = []
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: shown_errors.append((args, kwargs)))

    assert _edit(frame, "start_year", "2030") is True
    tk_root.update()
    tk_root.update_idletasks()
    assert settings["start_year"] == 2030
    assert frame.start_year_var.get() == frame._format_sim_field("start_year", 2030)

    assert _edit(frame, "num_sims", "1500") is True
    tk_root.update()
    tk_root.update_idletasks()
    assert settings["num_sims"] == 1500
    assert frame.sims_var.get() == frame._format_sim_field("num_sims", 1500)

    assert _edit(frame, "fund_expense", "1.25") is True
    tk_root.update()
    tk_root.update_idletasks()
    assert settings["fund_expense"] == pytest.approx(1.25)
    assert frame.fund_expense_var.get() == frame._format_sim_field("fund_expense", 1.25)

    prev_f = settings["fund_expense"]
    assert _edit(frame, "fund_expense", "bad") is True
    tk_root.update()
    tk_root.update_idletasks()
    assert settings["fund_expense"] == prev_f
    assert frame.fund_expense_var.get() == frame._format_sim_field("fund_expense", prev_f)
    assert len(shown_errors) == 1
    assert all(args[0] == "Invalid Input" for args, _kwargs in shown_errors)

def test_toggle_fund_expense_entry_enables_and_disables(tk_root, mod_no_tooltip):
    mod = mod_no_tooltip

    settings = _base_settings()
    sim_vars = {"_settings_dict": settings}

    frame = mod.PortfolioSimulationEditFrame(tk_root, sim_vars)
    frame.pack()

    # Starts enabled because use_fund_expenses True
    assert str(frame.fund_expense_entry.cget("state")) == "normal"

    frame.use_fund_expenses_var.set(False)
    frame._toggle_fund_expense_entry()
    assert str(frame.fund_expense_entry.cget("state")) == "disabled"

    frame.use_fund_expenses_var.set(True)
    frame._toggle_fund_expense_entry()
    assert str(frame.fund_expense_entry.cget("state")) == "normal"


def test_toggle_custom_entries_shows_and_hides_custom_block(tk_root, mod_no_tooltip):
    mod = mod_no_tooltip

    settings = _base_settings()
    settings["initial_allocation_mode"] = "dont-rebalance"
    sim_vars = {"_settings_dict": settings}

    frame = mod.PortfolioSimulationEditFrame(tk_root, sim_vars)
    frame.pack()

    # Not custom => widgets should not be mapped
    assert frame.custom_stock_label.winfo_manager() == ""
    assert frame.custom_stock_entry.winfo_manager() == ""
    assert frame.custom_bonds_label.winfo_manager() == ""
    assert frame.custom_cash_entry.winfo_manager() == ""
    # Switch to custom => widgets should be gridded/mapped
    frame.initial_allocation_mode_var.set("custom")
    frame.toggle_custom_entries()

    print("root ismapped:", tk_root.winfo_ismapped())
    print("label manager:", frame.custom_stock_label.winfo_manager())
    print("label grid_info:", frame.custom_stock_label.grid_info())
    print("label ismapped:", frame.custom_stock_label.winfo_ismapped())



    assert frame.custom_stock_label.winfo_manager() == "grid"
    assert frame.custom_stock_entry.winfo_manager() == "grid"

    assert frame.custom_bonds_label.winfo_manager() == "grid"
    assert frame.custom_bonds_entry.winfo_manager() == "grid"

    assert frame.custom_cash_label.winfo_manager() == "grid"
    assert frame.custom_cash_entry.winfo_manager() == "grid"

    # Switch away from custom => widgets should be hidden again
    frame.initial_allocation_mode_var.set("70-20-10")
    frame.toggle_custom_entries()

    assert frame.custom_stock_label.winfo_manager() == ""
    assert frame.custom_stock_entry.winfo_manager() == ""
    assert frame.custom_bonds_label.winfo_manager() == ""
    assert frame.custom_cash_entry.winfo_manager() == ""


def test_custom_percent_vars_update_settings_when_custom_selected(monkeypatch, tk_root, mod_no_tooltip):
    mod = mod_no_tooltip

    settings = _base_settings()
    settings["initial_allocation_mode"] = "custom"
    sim_vars = {"_settings_dict": settings}

    frame = mod.PortfolioSimulationEditFrame(tk_root, sim_vars)
    frame.pack()

    shown_errors = []
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: shown_errors.append((args, kwargs)))

    frame.initial_allocation_mode_var.set("custom")
    frame.toggle_custom_entries()

    # Intermediate totals are not reported while the allocation is being edited.
    assert _edit(frame, "custom_stock", "55.5") is True
    assert _edit(frame, "custom_bonds", "33.0") is True
    assert _edit(frame, "custom_cash", "11.5") is True
    tk_root.update()
    tk_root.update_idletasks()
    assert shown_errors == []

    assert settings["custom_stock"] == pytest.approx(55.5)
    assert settings["custom_bonds"] == pytest.approx(33.0)
    assert settings["custom_cash"] == pytest.approx(11.5)

    assert frame.custom_stock_var.get() == frame._format_sim_field("custom_stock", 55.5)
    assert frame.custom_bonds_var.get() == frame._format_sim_field("custom_bonds", 33.0)
    assert frame.custom_cash_var.get() == frame._format_sim_field("custom_cash", 11.5)



def test_untouched_settings_retain_original_precision(monkeypatch, tk_root, mod_no_tooltip):
    mod = mod_no_tooltip
    settings = _base_settings()
    settings["fund_expense"] = 0.755
    frame = mod.PortfolioSimulationEditFrame(tk_root, {"_settings_dict": settings})
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: pytest.fail("no error expected"))

    assert frame.fund_expense_var.get() == "0.76"
    assert frame._validate_sim_field(frame.fund_expense_var.get(), "fund_expense") is True
    tk_root.update_idletasks()

    assert settings["fund_expense"] == 0.755


@pytest.mark.parametrize("mode,stock,valid", [
    ("custom", 60.0, True),
    ("custom", 50.0, False),
    ("70-20-10", 50.0, True),
])
def test_validate_editor_checks_custom_allocation_total(monkeypatch, tk_root, mod_no_tooltip, mode, stock, valid):
    mod = mod_no_tooltip
    settings = _base_settings()
    settings.update(initial_allocation_mode=mode, custom_stock=stock)
    frame = mod.PortfolioSimulationEditFrame(tk_root, {"_settings_dict": settings})
    shown_errors = []
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: shown_errors.append(args))

    # commit_pending_gui_edits() clears the failure flag before validating editors.
    tk_root._warpsimlab_validation_failed = False
    frame.validate_editor()

    assert tk_root._warpsimlab_validation_failed is not valid
    assert len(shown_errors) == (0 if valid else 1)
    if not valid:
        assert "must total 100%" in shown_errors[0][1]


def test_validate_editor_skips_total_after_field_validation_failure(monkeypatch, tk_root, mod_no_tooltip):
    mod = mod_no_tooltip
    settings = _base_settings()
    settings.update(initial_allocation_mode="custom", custom_stock=50.0)
    frame = mod.PortfolioSimulationEditFrame(tk_root, {"_settings_dict": settings})
    shown_errors = []
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: shown_errors.append(args))

    tk_root._warpsimlab_validation_failed = True
    frame.validate_editor()

    assert shown_errors == []
