# test_gui_init.py

import copy
import os
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.warpsimlab.gui import gui_init
from src.warpsimlab.utils.io_utils import load_federal_tax_data
from tests.architectural_helpers import EDITED_PLAN_CONTROLS, FACTORY_PLAN_CONTROLS


def _make_gui():
    gui = gui_init.PortfolioSimulatorGUI.__new__(gui_init.PortfolioSimulatorGUI)
    gui._gui_scale_after_id = None
    return gui


def _initialize_state(gui):
    # The initialization sequence of PortfolioSimulatorGUI.__init__, without widgets.
    gui._init_vars()
    gui._reset_plan_settings()
    gui._initialize_empty_household()
    gui._populate_default_household()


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

    _initialize_state(gui)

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
    _initialize_state(gui)
    assert gui.simulation_settings["start_year"] == expected


def test_default_start_year_reads_the_bundled_federal_tax_dataset_year(monkeypatch):
    # A calendar year earlier than any bundled dataset leaves the dataset's tax year.
    _freeze_calendar_year(monkeypatch, 2000)
    gui = _make_gui()
    _initialize_state(gui)
    tax_year = load_federal_tax_data()["metadata"]["tax_year"]
    assert tax_year > 2000
    assert gui.simulation_settings["start_year"] == tax_year


PEOPLE_AND_PORTFOLIOS = ("husband", "wife", "husband_portfolio", "wife_portfolio")


def _household_state(gui):
    state = {name: dict(vars(getattr(gui, name))) for name in PEOPLE_AND_PORTFOLIOS}
    for name in ("special_income_streams", "roth_flows", "qcd_settings", "historical_magi", "simulation_settings",
                 "market_period_selection"):
        state[name] = getattr(gui, name)
    state["expenses"] = gui.expensesDict.expenses
    for name in ("second_person_enabled", "tax_filing_status", "irmaa_enabled", "include_rmd", "state_of_residence",
                 *FACTORY_PLAN_CONTROLS):
        state[name] = gui.simulation_controls[name]
    return copy.deepcopy(state)


def _make_edited_household(monkeypatch, confirmed=True):
    """Return a GUI holding an edited household, its startup state and the recorded confirmation titles."""
    _freeze_calendar_year(monkeypatch, 2027)
    gui = _make_gui()
    _initialize_state(gui)
    startup = _household_state(gui)

    # Give every person and account value something no initialization path produces.
    for name in PEOPLE_AND_PORTFOLIOS:
        for field in vars(getattr(gui, name)):
            if field != "sex":
                setattr(getattr(gui, name), field, 77)
    gui.husband.sex, gui.wife.sex = "female", "male"
    gui.expensesDict.add_expense(2030, 1234.0, 2031, "Previous household")
    gui.special_income_streams.append({"owner": "husband", "name": "Previous household", "amount": 5000.0})
    gui.roth_flows.append({"owner": "wife", "name": "Previous household", "amount": 6000.0})
    for settings in gui.qcd_settings.values():
        settings.update(enabled=True, amount=700.0)
    gui.historical_magi.update(two_years_prior=150000.0, one_year_prior=160000.0)
    gui.simulation_settings.update(start_year=2040, num_sims=3, fund_expense=9.0, longevity_mode="average",
                                   rebalance_every_year=False, initial_allocation_mode="70-20-10")
    gui.market_period_selection = gui.market_statistics.calculate_effective_statistics("stagflation", {"equities": 1.5})
    gui.simulation_controls.update(second_person_enabled=False, tax_filing_status="Single", irmaa_enabled=True,
                                   include_rmd=False, state_of_residence="OH", **copy.deepcopy(EDITED_PLAN_CONTROLS))
    gui.loaded_data_file = "previous.json"
    for name, value in _household_state(gui).items():
        assert value != startup[name], name

    # Only the dialog and the widgets are replaced.
    titles = []
    monkeypatch.setattr(gui_init.messagebox, "askyesno", lambda title, *args, **kwargs: titles.append(title) or confirmed)
    gui.root = DummyRoot()
    gui.old_editor = DummyRoot()
    gui.edit_frame_container = SimpleNamespace(winfo_children=lambda: [gui.old_editor])
    gui.home_calls = []
    gui.edit_main_home = lambda: gui.home_calls.append(True)
    return gui, startup, titles


def test_new_default_household_restores_the_startup_household(monkeypatch):
    gui, startup, titles = _make_edited_household(monkeypatch)
    gui._new_household(use_defaults=True)

    assert titles == ["New Default Household"]
    assert _household_state(gui) == startup
    # The default example is populated, so this cannot pass by comparing two empty households.
    assert gui.husband.age == gui_init.DEFAULT_HUSBAND_AGE > 0
    assert gui.husband_portfolio.equity_pre == gui_init.DEFAULT_EQUITY_PRE_H > 0
    assert len(gui.expensesDict.expenses) == len(gui_init.DEFAULT_EXPENSE_ENTRIES) > 0
    assert gui.loaded_data_file is None
    assert gui.old_editor.destroy_called == 1
    assert gui.home_calls == [True]


def test_new_empty_household_has_no_finances_and_default_plan_settings(monkeypatch):
    gui, startup, titles = _make_edited_household(monkeypatch)
    gui._new_household(use_defaults=False)

    assert titles == ["New Empty Household"]
    for name in ("husband_portfolio", "wife_portfolio"):
        for field, value in vars(getattr(gui, name)).items():
            assert value == 0.0, (name, field)
    for person in (gui.husband, gui.wife):
        for field in ("age", "income", "ss", "pension", "annuity", "annual_401k_contribution", "annual_employer_match",
                      "annual_hsa_contribution", "annual_hsa_employer_contribution", "pension_inflation_adjustment_pct",
                      "medicare_annual_cost"):
            assert getattr(person, field) == 0, field
        assert person.modeled_death_age is None
        assert person.medicare_start_age == 65
    assert (gui.husband.sex, gui.wife.sex) == ("male", "female")

    state = _household_state(gui)
    for name in ("expenses", "special_income_streams", "roth_flows"):
        assert state[name] == [], name
    # Everything except the household's people, balances and cash flows matches startup.
    for name in set(state) - {*PEOPLE_AND_PORTFOLIOS, "expenses", "special_income_streams", "roth_flows"}:
        assert state[name] == startup[name], name
    assert gui.loaded_data_file is None
    assert gui.old_editor.destroy_called == 1
    assert gui.home_calls == [True]


@pytest.mark.parametrize("use_defaults", [False, True])
def test_new_household_restores_factory_plan_controls_and_keeps_display_preferences(monkeypatch, use_defaults):
    gui, _, _ = _make_edited_household(monkeypatch)
    preferences = dict(inflation_mode="nominal", results_mode="risk_analysis", constant_y_plots=True, csv_output_dir="custom")
    gui.simulation_controls.update(preferences)
    gui._new_household(use_defaults=use_defaults)

    assert {name: gui.simulation_controls[name] for name in FACTORY_PLAN_CONTROLS} == FACTORY_PLAN_CONTROLS
    assert {name: gui.simulation_controls[name] for name in preferences} == preferences


@pytest.mark.parametrize("use_defaults", [False, True])
def test_declining_a_new_household_keeps_the_current_one(monkeypatch, use_defaults):
    gui, _, titles = _make_edited_household(monkeypatch, confirmed=False)
    before = _household_state(gui)
    gui._new_household(use_defaults=use_defaults)

    assert len(titles) == 1
    assert _household_state(gui) == before
    assert gui.loaded_data_file == "previous.json"
    assert gui.old_editor.destroy_called == 0
    assert gui.home_calls == []


def test_file_menu_runs_the_matching_new_household_command(tk_root, tmp_path, monkeypatch):
    # The complete application in a hidden window, with its user files kept in the test folder.
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(os.path, "expanduser", lambda path: str(path).replace("~", str(tmp_path), 1))
    # File commands stay disabled until the terms have been accepted.
    monkeypatch.setattr(gui_init.MainHomeFrame, "_legal_acceptance_exists", lambda self: True)
    monkeypatch.setattr(gui_init.messagebox, "askyesno", lambda *args, **kwargs: True)
    gui = gui_init.PortfolioSimulatorGUI(tk_root)
    tk_root.withdraw()

    gui.file_menu.invoke("New Empty Household")
    assert gui.husband_portfolio.equity_pre == 0.0 and gui.expensesDict.expenses == []
    gui.file_menu.invoke("New Default Household")
    assert gui.husband_portfolio.equity_pre == gui_init.DEFAULT_EQUITY_PRE_H
    assert gui.edit_frame_container.winfo_children() == [gui.home_frame]


def test_default_risk_analysis_mode_is_monte_carlo():
    gui = _make_gui()
    _initialize_state(gui)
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