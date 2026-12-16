"""Financial file schema 3 persistence of market period selections."""

import copy
import json
from unittest.mock import Mock

import pytest

from src.warpsimlab.gui import gui_io as mod
from tests.module_tests.gui.test_gui_io import _make_dummy_gui, assert_load_failure_dialog


@pytest.fixture
def dialogs(monkeypatch):
    calls = {"info": Mock(), "warning": Mock(), "error": Mock()}
    monkeypatch.setattr(mod.messagebox, "showinfo", calls["info"])
    monkeypatch.setattr(mod.messagebox, "showwarning", calls["warning"])
    monkeypatch.setattr(mod.messagebox, "showerror", calls["error"])
    return calls


def make_gui(tmp_path):
    gui = _make_dummy_gui(tmp_path)
    gui._sync_tax_status_from_second_person = Mock()
    gui._remember_data_directory = Mock()
    return gui


def write_file(tmp_path, selection, schema_version=3, **values):
    data = {"WARPSIMLAB_METADATA": {"file_type": "financial_data", "schema_version": schema_version}, "DEFAULT_HUSBAND_AGE": 61}
    if selection is not None:
        data["MARKET_PERIOD_SELECTION"] = selection
    data.update(values)
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(data))
    return path


def test_saved_current_selection_round_trips_without_warning(tmp_path, monkeypatch, dialogs):
    gui = make_gui(tmp_path)
    selection = gui.market_statistics.calculate_effective_statistics("stagflation", {"equities": 1.5, "inflation": -0.25})
    gui.market_period_selection = copy.deepcopy(selection)
    path = tmp_path / "saved.json"
    monkeypatch.setattr(mod.filedialog, "asksaveasfilename", lambda **kwargs: str(path))
    gui.save_values_to_json()

    reloaded = make_gui(tmp_path)
    reloaded._load_from_json(path)

    assert reloaded.market_period_selection == selection
    dialogs["error"].assert_not_called()
    dialogs["warning"].assert_not_called()
    assert dialogs["info"].call_args_list[-1].args[0] == "Loaded"


def test_saved_statistics_are_restored_without_recalculation_and_discrepancies_reported(tmp_path, dialogs):
    gui = make_gui(tmp_path)
    saved = gui.market_statistics.calculate_effective_statistics("25_year_data", {"bonds": -1.0})
    # Saved effective statistics from an earlier dataset version.
    saved["provenance"]["dataset_version"] = "0.9"
    saved["statistics"]["equities"]["geometric_mean"] = 9.5
    gui._load_from_json(write_file(tmp_path, saved))

    assert gui.market_period_selection == saved
    assert gui.husband.age == 61
    dialogs["error"].assert_not_called()
    dialogs["info"].assert_not_called()
    title, message = dialogs["warning"].call_args.args
    assert title == "Market Assumptions Differ"
    assert "Saved preset: 25-Year History (2001-2025)" in message
    assert "- Statistical dataset version: saved 0.9, current 1.0." in message
    assert "- Effective statistics differ: equities." in message
    assert "The saved market assumptions have been retained" in message
    assert "Historical Windows uses the currently distributed annual observations" in message
    assert "Adopt Current Historical Data" in message


@pytest.mark.parametrize("schema_version,metadata", [(2, True), (1, True), (0, False)])
def test_legacy_files_adopt_current_default_assumptions_with_zero_adjustments(tmp_path, dialogs, schema_version, metadata):
    gui = make_gui(tmp_path)
    data = {"DEFAULT_HUSBAND_AGE": 61}
    if metadata:
        data["WARPSIMLAB_METADATA"] = {"file_type": "financial_data", "schema_version": schema_version}
    # Legacy files may carry obsolete market fields; they are not used.
    data["DEFAULT_EQ_MEAN"] = 12.0
    path = tmp_path / "legacy.json"
    path.write_text(json.dumps(data))

    gui._load_from_json(path)

    assert gui.market_period_selection == gui.market_statistics.calculate_effective_statistics("25_year_data")
    dialogs["error"].assert_not_called()
    dialogs["warning"].assert_not_called()
    dialogs["info"].assert_called_once()


@pytest.mark.parametrize("change", [
    None, lambda s: s.pop("correlation"), lambda s: s["statistics"]["cash"].update(standard_deviation=-1.0),
    lambda s: s["adjustments"].update(equities="1"), lambda s: s["correlation"]["matrix"][0].__setitem__(1, 0.5),
], ids=["missing", "no-correlation", "negative-deviation", "text-adjustment", "asymmetric-correlation"])
def test_malformed_current_schema_assumptions_are_rejected_without_changing_state(tmp_path, dialogs, change):
    gui = make_gui(tmp_path)
    selection = None
    if change is not None:
        selection = gui.market_statistics.calculate_effective_statistics("25_year_data")
        change(selection)
    before = copy.deepcopy(gui.market_period_selection)
    age = gui.husband.age

    gui._load_from_json(write_file(tmp_path, selection))

    assert_load_failure_dialog([(call.args, call.kwargs) for call in dialogs["error"].call_args_list], gui)
    dialogs["info"].assert_not_called()
    assert gui.market_period_selection == before
    assert gui.husband.age == age


def test_saving_does_not_adopt_current_historical_data(tmp_path, monkeypatch, dialogs):
    gui = make_gui(tmp_path)
    stale = gui.market_statistics.calculate_effective_statistics("50_year_data", {"cash": 0.5})
    stale["provenance"]["dataset_version"] = "0.9"
    stale["statistics"]["bonds"]["geometric_mean"] = 4.25
    gui.market_period_selection = copy.deepcopy(stale)
    path = tmp_path / "stale.json"
    monkeypatch.setattr(mod.filedialog, "asksaveasfilename", lambda **kwargs: str(path))

    gui.save_values_to_json()

    assert json.loads(path.read_text())["MARKET_PERIOD_SELECTION"] == stale
    assert gui.market_period_selection == stale
