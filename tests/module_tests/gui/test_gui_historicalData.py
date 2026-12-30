# test_gui_historicalData.py

from __future__ import annotations

import copy
import json
import math
from pathlib import Path
import tkinter as tk
from types import SimpleNamespace

import pytest

from src.warpsimlab.utils.market_statistics import MarketStatistics

DATA_FILES = Path(__file__).resolve().parents[3] / "src" / "warpsimlab" / "dataFiles"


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
def patched_module(monkeypatch):
    from src.warpsimlab.gui import gui_historicalData as mod

    # Disable tooltips during testing
    class DummyTooltip:
        def __init__(self, *args, **kwargs):
            pass

    monkeypatch.setattr(mod, "Tooltip", DummyTooltip, raising=True)

    return mod


def _make_data():
    statistics = MarketStatistics()
    selection = statistics.calculate_effective_statistics(statistics.default_preset)
    return SimpleNamespace(market_statistics=statistics, market_period_selection=selection, commit_pending_gui_edits=lambda: True)


def _raw_equity_returns(first_year, last_year):
    """Annual equity returns in percent, read directly from the distributed JSON dataset."""
    with open(DATA_FILES / "us_asset_returns.json", encoding="utf-8") as source:
        rows = json.load(source)["data"]
    returns = []
    for row in rows:
        if first_year <= row[0] <= last_year:
            returns.append(row[1])
    return returns


def test_initial_fields_display_selected_preset_statistics(tk_root, patched_module):
    data = _make_data()
    frame = patched_module.HistoricalEditFrame(tk_root, data)
    frame.pack()

    statistics = data.market_period_selection["statistics"]
    assert frame._preset_var.get() == "25_year_data"
    assert frame._stat_labels[("equities", "geometric_mean")].cget("text") == f"{statistics['equities']['geometric_mean']:.2f}"
    assert frame._stat_labels[("equities", "arithmetic_mean")].cget("text") == f"{statistics['equities']['arithmetic_mean']:.2f}"
    assert frame._stat_labels[("bonds", "standard_deviation")].cget("text") == f"{statistics['bonds']['standard_deviation']:.2f}"
    assert frame._stat_labels[("inflation", "geometric_mean")].cget("text") == f"{statistics['inflation']['geometric_mean']:.2f}"
    # Real estate and inflation dispersion are not simulation inputs.
    for series in ("real_estate", "inflation"):
        assert frame._stat_labels[(series, "arithmetic_mean")].cget("text") == "-"
        assert frame._stat_labels[(series, "standard_deviation")].cget("text") == "-"
    for series in ("equities", "bonds", "cash", "real_estate", "inflation"):
        assert frame._adjustment_vars[series].get() == "0.00"
    assert frame._market_editing_locked is False
    assert "2001-2025 (25 years)" in frame._coverage_label.cget("text")


def test_adjustment_recalculates_means_from_adjusted_observations_and_keeps_volatility(tk_root, patched_module):
    data = _make_data()
    before = copy.deepcopy(data.market_period_selection)
    frame = patched_module.HistoricalEditFrame(tk_root, data)
    frame.pack()

    assert frame._validate_adjustment_on_focusout("-2", "equities") is True
    tk_root.update()

    selection = data.market_period_selection
    assert selection["adjustments"]["equities"] == -2.0
    # Documented method: 100 * expm1(mean(log1p(r / 100))) over the adjusted annual observations.
    log_growth = 0.0
    returns = _raw_equity_returns(2001, 2025)
    for value in returns:
        log_growth += math.log1p((value - 2.0) / 100.0)
    expected_geometric = math.expm1(log_growth / len(returns)) * 100.0
    equities = selection["statistics"]["equities"]
    assert equities["geometric_mean"] == pytest.approx(expected_geometric, abs=1e-9)
    assert equities["arithmetic_mean"] == pytest.approx(before["statistics"]["equities"]["arithmetic_mean"] - 2.0, abs=1e-9)
    assert equities["standard_deviation"] == before["statistics"]["equities"]["standard_deviation"]
    assert selection["correlation"] == before["correlation"]
    assert selection["statistics"]["bonds"] == before["statistics"]["bonds"]
    assert frame._adjustment_vars["equities"].get() == "-2.00"
    assert frame._stat_labels[("equities", "geometric_mean")].cget("text") == f"{expected_geometric:.2f}"


@pytest.mark.parametrize("value", ["invalid", "nan", "-200"])
def test_invalid_adjustment_is_rejected_without_changing_selection(monkeypatch, tk_root, patched_module, value):
    data = _make_data()
    before = copy.deepcopy(data.market_period_selection)
    frame = patched_module.HistoricalEditFrame(tk_root, data)
    frame.pack()
    shown_errors = []
    monkeypatch.setattr(patched_module.messagebox, "showerror", lambda *args, **kwargs: shown_errors.append(args))

    assert frame._validate_adjustment_on_focusout(value, "equities") is True
    tk_root.update()

    assert data.market_period_selection == before
    assert frame._adjustment_vars["equities"].get() == "0.00"
    assert len(shown_errors) == 1
    assert shown_errors[0][0] == "Invalid Adjustment"


def test_preset_selection_retains_adjustments_and_reset_clears_them(tk_root, patched_module):
    data = _make_data()
    frame = patched_module.HistoricalEditFrame(tk_root, data)
    frame.pack()
    frame._validate_adjustment_on_focusout("1.5", "inflation")

    frame._preset_var.set("50_year_data")
    frame._select_market_period()

    selection = data.market_period_selection
    assert selection["preset_id"] == "50_year_data"
    assert (selection["first_year"], selection["last_year"], selection["observations"]) == (1976, 2025, 50)
    assert selection["adjustments"]["inflation"] == 1.5

    frame._reset_adjustments()

    expected = data.market_statistics.calculate_effective_statistics("50_year_data")
    assert data.market_period_selection == expected
    assert frame._adjustment_vars["inflation"].get() == "0.00"


def test_saved_assumptions_from_other_dataset_lock_editing_until_explicitly_adopted(monkeypatch, tk_root, patched_module):
    data = _make_data()
    data.market_period_selection["adjustments"]["bonds"] = 0.5
    data.market_period_selection["provenance"]["dataset_version"] = "0.9"
    saved = copy.deepcopy(data.market_period_selection)
    frame = patched_module.HistoricalEditFrame(tk_root, data)
    frame.pack()

    assert frame._market_editing_locked is True
    assert frame._preset_var.get() == ""
    assert "dataset version 0.9" in frame._restoration_details.cget("text")
    # Locked editing ignores preset changes and adjustments.
    frame._preset_var.set("50_year_data")
    frame._select_market_period()
    frame._validate_adjustment_on_focusout("3", "equities")
    frame._reset_adjustments()
    assert data.market_period_selection == saved

    monkeypatch.setattr(patched_module.messagebox, "askyesno", lambda *args, **kwargs: False)
    frame._adopt_current_market_data()
    assert data.market_period_selection == saved

    monkeypatch.setattr(patched_module.messagebox, "askyesno", lambda *args, **kwargs: True)
    frame._adopt_current_market_data()

    adopted = data.market_period_selection
    assert adopted == data.market_statistics.calculate_effective_statistics("25_year_data", saved["adjustments"])
    assert adopted["provenance"]["dataset_version"] == data.market_statistics.get_metadata()["dataset_version"]
    assert frame._market_editing_locked is False
    assert frame._preset_var.get() == "25_year_data"


def test_bond_description_states_the_taxable_interest_assumption(tk_root, monkeypatch):
    from src.warpsimlab.gui import gui_historicalData as mod

    texts = {}
    monkeypatch.setattr(mod, "Tooltip", lambda widget, text, **kwargs: texts.update({str(widget.cget("text")): text}))
    mod.HistoricalEditFrame(tk_root, _make_data())
    for statement in ("10-year US Treasury", "all simulation methods estimate annual bond interest using the compound average bond return",
                      "less applicable fund expenses", "Historical Windows uses this same interest assumption across all historical years",
                      "Portfolio growth continues to use each year's historical total return"):
        assert statement in texts["Bonds"]
