# test_gui_init.py

import os
from datetime import datetime

import pytest

from src.warpsimlab.gui import gui_init
from src.warpsimlab.utils.io_utils import load_federal_tax_data


def _make_gui():
    gui = gui_init.PortfolioSimulatorGUI.__new__(gui_init.PortfolioSimulatorGUI)
    gui._gui_scale_after_id = None
    return gui


class DummyRoot:
    def __init__(self):
        self.destroy_called = 0
        self.children = []
        self.cancelled_callbacks = []

    def destroy(self):
        self.destroy_called += 1

    def winfo_children(self):
        return self.children

    def after_cancel(self, callback_id):
        self.cancelled_callbacks.append(callback_id)


class DummyScenarioController:
    def __init__(self, active=False):
        self.session_active = active
        self.capture_called = 0
        self.stop_called = 0

    def capture_current_layout(self):
        self.capture_called += 1

    def _stop_session(self):
        self.stop_called += 1
        self.session_active = False
        self.capture_current_layout()


def test_gui_exposes_application_actions():
    for name in ["edit_display_settings", "_on_second_person_changed", "edit_person_data",
                 "edit_report_executive_summary", "run_simulation_from_gui", "load_values_from_json"]:
        assert callable(getattr(gui_init.PortfolioSimulatorGUI, name, None)), name


def test_init_vars_loads_market_data_and_defaults(monkeypatch):
    gui = _make_gui()

    monkeypatch.setattr(os.path, "expanduser", lambda path: "C:\\Users\\TestUser")

    gui._init_vars()

    # Default historical preset from the distributed dataset, with zero adjustments.
    assert isinstance(gui.market_statistics, gui_init.MarketStatistics)
    assert gui.market_statistics.default_preset == "25_year_data"
    assert gui.market_period_selection == gui.market_statistics.calculate_effective_statistics("25_year_data")
    assert set(gui.market_period_selection["adjustments"].values()) == {0.0}
    # Legacy GUI market assumption attributes were removed.
    for name in ("eq_mean", "bd_mean", "cs_mean", "re_mean", "eq_std", "bd_std", "cs_std", "re_std", "inflation", "historical_market"):
        assert not hasattr(gui, name), name

    assert gui.simulation_settings["years_to_simulate"] == gui_init.DEFAULT_YEARS
    assert gui.simulation_settings["num_sims"] == gui_init.DEFAULT_SIMULATIONS
    assert gui.simulation_settings["fund_expense"] == gui_init.DEFAULT_FUND_EXPENSE

    assert gui.simulation_controls["inflation_mode"] == "real"
    assert gui.simulation_controls["overlay_profit_loss"] is True
    assert gui.simulation_controls["user_annotation_strings"] == []
    assert gui.simulation_controls["state_of_residence"] == gui_init.DEFAULT_STATE_OF_RESIDENCE
    assert gui.simulation_controls["csv_output_dir"] == os.path.join(
        "C:\\Users\\TestUser", "Desktop", "WARPSimLab"
    )

    assert "executive_summary" in gui.report_options
    assert "year_by_year_details" in gui.report_options
    assert "historical_window_risk" in gui.report_options
    assert "monte_carlo_risk" in gui.report_options
    assert "tax_report" in gui.report_options
    assert gui.report_options["estate_report"] == {
        "simulation_overrides": {"include_realestate": None, "inflation_mode": None, "longevity_mode": "longer_life", "fixed_years_to_simulate": gui_init.DEFAULT_YEARS},
        "analysis": {"include_monte_carlo_analysis": True, "include_longevity_analysis": True, "include_sequence_risk_analysis": True},
        "output": {"generate_html": True, "open_report_in_browser": False},
    }
    assert "spending_comparison" in gui.report_options
    assert "asset_allocation_comparison" in gui.report_options
    assert "retirement_ss_comparison" in gui.report_options

    assert gui.special_income_streams == [dict(stream) for stream in gui_init.DEFAULT_SPECIAL_INCOME_STREAMS]
    assert gui.roth_flows == [dict(flow) for flow in gui_init.DEFAULT_ROTH_FLOWS]


def _freeze_calendar_year(monkeypatch, year):
    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(year, 6, 15, 12, 0)

    monkeypatch.setattr(gui_init, "datetime", FrozenDateTime)


# The default start year is the later of the calendar year and the federal tax dataset year, so the test controls both
# and is independent of the date it runs.
@pytest.mark.parametrize("calendar_year,tax_year,expected", [
    (2026, 2027, 2027), (2027, 2027, 2027), (2028, 2027, 2028), (2031, 2027, 2031), (2030, 2032, 2032),
])
def test_default_start_year_is_later_of_calendar_year_and_federal_tax_dataset_year(monkeypatch, calendar_year, tax_year, expected):
    _freeze_calendar_year(monkeypatch, calendar_year)
    monkeypatch.setattr(gui_init, "load_federal_tax_data", lambda: {"metadata": {"tax_year": tax_year}})
    gui = _make_gui()
    gui._init_vars()
    assert gui.simulation_settings["start_year"] == expected


def test_default_start_year_reads_the_bundled_federal_tax_dataset_year(monkeypatch):
    # A calendar year earlier than any bundled dataset leaves the dataset's tax year.
    _freeze_calendar_year(monkeypatch, 2000)
    gui = _make_gui()
    gui._init_vars()
    tax_year = load_federal_tax_data()["metadata"]["tax_year"]
    assert tax_year > 2000
    assert gui.simulation_settings["start_year"] == tax_year


def test_default_risk_analysis_mode_is_monte_carlo():
    gui = _make_gui()
    gui._init_vars()
    assert gui.simulation_controls["risk_analysis_mode"] == "monte_carlo"
    # Historical Windows settings remain available for an explicit selection.
    assert gui.simulation_controls["historical_window_mode"] == "rolling_overlapping_all"


def test_close_application_saves_active_scenario_layout(monkeypatch):
    gui = _make_gui()
    gui.root = DummyRoot()
    gui.display_settings = {"test": True}
    gui.scenario_controller = DummyScenarioController(active=True)

    geometry_calls = []
    settings_calls = []

    gui._save_main_window_geometry = lambda: geometry_calls.append(True)
    monkeypatch.setattr(gui_init, "save_display_settings", lambda settings: settings_calls.append(settings))

    gui._close_application()

    assert gui.scenario_controller.stop_called == 1
    assert gui.scenario_controller.session_active is False

    assert gui.scenario_controller.capture_called == 1
    assert geometry_calls == [True]
    assert settings_calls == [gui.display_settings]
    assert gui.root.destroy_called == 1


def test_close_application_handles_inactive_scenario(monkeypatch):
    gui = _make_gui()
    gui.root = DummyRoot()
    gui.display_settings = {}
    gui.scenario_controller = DummyScenarioController(active=False)

    gui._save_main_window_geometry = lambda: None
    monkeypatch.setattr(gui_init, "save_display_settings", lambda settings: None)

    gui._close_application()

    assert gui.scenario_controller.stop_called == 0

    assert gui.scenario_controller.capture_called == 0
    assert gui.root.destroy_called == 1


def test_close_application_handles_missing_scenario_controller(monkeypatch):
    gui = _make_gui()
    gui.root = DummyRoot()
    gui.display_settings = {}

    gui._save_main_window_geometry = lambda: None
    monkeypatch.setattr(gui_init, "save_display_settings", lambda settings: None)

    gui._close_application()

    assert gui.root.destroy_called == 1


def test_close_application_saves_summary_layout_and_cancels_scaling(monkeypatch):
    gui = _make_gui()
    gui.root = DummyRoot()
    gui.display_settings = {}
    gui._gui_scale_after_id = "scale_callback"

    summary_geometry_calls = []

    class DummySummary:
        def _save_summary_geometry(self):
            summary_geometry_calls.append(True)

    gui.root.children = [DummySummary(), object()]

    gui._save_main_window_geometry = lambda: None
    monkeypatch.setattr(gui_init, "save_display_settings", lambda settings: None)

    gui._close_application()

    assert summary_geometry_calls == [True]
    assert gui.root.cancelled_callbacks == ["scale_callback"]
    assert gui._gui_scale_after_id is None
    assert gui.root.destroy_called == 1