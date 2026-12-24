# test_gui_io.py
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import json
from unittest.mock import Mock
import pytest
from src.warpsimlab.gui.gui_init import PortfolioSimulatorGUI
from src.warpsimlab.gui.gui_io import PortfolioSimulatorGUI_IOMixin
from src.warpsimlab.utils.market_statistics import MarketStatistics
from tests.architectural_helpers import EDITED_PLAN_CONTROLS, FACTORY_PLAN_CONTROLS

# GUI-15: a failed financial file load warns that existing values may have been modified.
LOAD_FAILURE_TITLE = "Failed to load financial data"
LOAD_FAILURE_PREFIX = ("The financial file could not be loaded successfully.\n\nSome existing financial values may have been modified. "
    "Please reload a known good financial file before continuing.\n\nError: ")


def assert_load_failure_dialog(calls, gui, error=None):
    """Assert one load failure dialog parented to the GUI root, reporting the underlying error."""
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args[0] == LOAD_FAILURE_TITLE
    assert args[1].startswith(LOAD_FAILURE_PREFIX)
    detail = args[1][len(LOAD_FAILURE_PREFIX):]
    assert detail
    if error is not None:
        assert detail == error
    assert kwargs == {"parent": gui.root}


@pytest.mark.parametrize("metadata", ["invalid", {}, {"file_type": "financial_data", "schema_version": 0},
    {"file_type": "financial_data", "schema_version": 999},
    {"file_type": "financial_data", "schema_version": "2"}])
def test_invalid_financial_metadata_is_rejected(metadata):
    gui = PortfolioSimulatorGUI_IOMixin()
    with pytest.raises(ValueError):
        gui._validate_financial_data_metadata({"WARPSIMLAB_METADATA": metadata})


def test_legacy_and_supported_financial_metadata():
    # Files without metadata report schema 0; schemas 1-4 are supported.
    gui = PortfolioSimulatorGUI_IOMixin()
    assert gui._validate_financial_data_metadata({}) == 0
    for version in (1, 2, 3, 4):
        assert gui._validate_financial_data_metadata({"WARPSIMLAB_METADATA": {
            "file_type": "financial_data", "schema_version": version}}) == version


@pytest.mark.parametrize("couple", [False, True])
def test_load_financial_file_populates_health_assets_and_expenses(tmp_path, monkeypatch, scenario_builders, couple):
    from src.warpsimlab.gui import gui_io as mod
    gui = _make_dummy_gui(tmp_path)
    gui.expensesDict = scenario_builders.DynamicExpenses()
    gui._sync_tax_status_from_second_person = Mock()
    gui._remember_data_directory = Mock()
    info, error = Mock(), Mock()
    monkeypatch.setattr(mod.messagebox, "showinfo", info)
    monkeypatch.setattr(mod.messagebox, "showerror", error)
    data = {"WARPSIMLAB_METADATA": {"file_type": "financial_data", "schema_version": 2},
        "DEFAULT_ENABLE_SECOND_PERSON": couple, "DEFAULT_HUSBAND_AGE": 64,
        "DEFAULT_WIFE_AGE": 62, "DEFAULT_HUSBAND_MEDICARE_ANNUAL_COST": 4000,
        "DEFAULT_HUSBAND_MODELED_DEATH_AGE": 90, "DEFAULT_LONGEVITY_MODE": "custom_death_age",
        "DEFAULT_YEARS": 26, "DEFAULT_FIXED_YEARS": 30, "DEFAULT_EQUITY_ROTH_H": 5000,
        "DEFAULT_HSA_BOND_H": 6000, "HISTORICAL_MAGI": {"one_year_prior": 150000},
        "EXPENSES": [{"start_year": 2026, "end_year": 2027, "cost": 1000, "is_hsa_eligible": True}],
        "SPECIAL_INCOME_STREAMS": [{"name": "Consulting", "amount": 2000}],
        "ROTH_FLOWS": [{"amount": 3000}]}
    path = tmp_path / "financial.json"
    path.write_text(json.dumps(data))
    gui._load_from_json(path)
    error.assert_not_called()
    info.assert_called_once()
    # Legacy schema 2 files adopt the current default historical assumptions with zero adjustments.
    assert gui.market_period_selection == gui.market_statistics.calculate_effective_statistics("25_year_data")
    assert gui.husband.age == 64
    assert gui.husband.modeled_death_age == 90
    assert gui.husband.medicare_annual_cost == 4000
    assert gui.husband_portfolio.equity_roth == 5000
    assert gui.husband_portfolio.hsa_bond == 6000
    # A single-person file leaves the empty household's spouse, never the previous household's (D-08).
    assert gui.wife.age == (62 if couple else 0)
    assert gui.simulation_settings["years_to_simulate"] == 26
    assert gui.simulation_settings["fixed_years_to_simulate"] == 30
    assert gui.historical_magi == {"two_years_prior": None, "one_year_prior": 150000}
    assert gui.expensesDict.get_expense_breakdown_for_year(2027)["hsa_eligible"] == 1000
    assert gui.special_income_streams == data["SPECIAL_INCOME_STREAMS"]
    assert gui.roth_flows == data["ROTH_FLOWS"]
    assert gui.loaded_data_file == str(path)
    gui._remember_data_directory.assert_called_once_with(path)

def _make_dummy_gui(tmp_path: Path):
    class DummyGUI(PortfolioSimulatorGUI_IOMixin):
        # The application class owns the authoritative portfolio setting defaults.
        PORTFOLIO_SETTINGS_DEFAULTS = PortfolioSimulatorGUI.PORTFOLIO_SETTINGS_DEFAULTS
        # Loading a file starts from the application's own empty household.
        _initialize_empty_household = PortfolioSimulatorGUI._initialize_empty_household

    gui = DummyGUI()
    gui._get_recent_data_dirs_file = lambda: tmp_path / "recent.json"

    # Save commits pending GUI edits first; record the request and allow it to proceed.
    gui.prepare_calls = []
    gui.prepare_result = True
    gui.prepare_gui_action = lambda leaving_editor=False: gui.prepare_calls.append(leaving_editor) or gui.prepare_result
    gui.warpsimlab_version = "4.3.0"
    gui.market_statistics = MarketStatistics()
    gui.market_period_selection = gui.market_statistics.calculate_effective_statistics("50_year_data", {"equities": -1.0})

    # Minimal people
    gui.husband = SimpleNamespace(
        age=40,
        sex="male",
        retire_age=67,
        income="100000",
        ss="2000",
        ss_age=67,
        pension="500",
        pension_age=67,
        pension_inflation_adjustment_pct=0.0,
        annuity="250",
        annuity_age=67,
        annual_401k_contribution="10000",
        annual_employer_match="5000",
        annual_hsa_contribution="3000",
        annual_hsa_employer_contribution="1000",
        modeled_death_age=None,
        medicare_start_age=65,
        medicare_annual_cost=0.0,
    )
    gui.wife = SimpleNamespace(
        age=40,
        sex="female",
        retire_age=67,
        income="80000",
        ss="1800",
        ss_age=67,
        pension="400",
        pension_age=67,
        pension_inflation_adjustment_pct=0.0,
        annuity="200",
        annuity_age=67,
        annual_401k_contribution="8000",
        annual_employer_match="4000",
        annual_hsa_contribution="2500",
        annual_hsa_employer_contribution="750",
        modeled_death_age=None,
        medicare_start_age=65,
        medicare_annual_cost=0.0,
    )

    # Minimal portfolios
    gui.husband_portfolio = SimpleNamespace(
        equity_pre=1.0,
        equity_post=2.0,
        equity_roth=2.5,

        bond_pre=3.0,
        bond_post=4.0,
        bond_roth=4.5,

        cash_pre=5.0,
        cash_post=6.0,
        cash_roth=6.5,

        hsa_cash=7.0,
        hsa_equity=8.0,
        hsa_bond=9.0,

        real_estate=10.0,
    )

    gui.wife_portfolio = SimpleNamespace(
        equity_pre=10.0,
        equity_post=20.0,
        equity_roth=25.0,

        bond_pre=30.0,
        bond_post=40.0,
        bond_roth=45.0,

        cash_pre=50.0,
        cash_post=60.0,
        cash_roth=65.0,

        hsa_cash=70.0,
        hsa_equity=80.0,
        hsa_bond=90.0,

        real_estate=100.0,
    )

    # Expenses holder
    class DummyExpenses:
        def __init__(self):
            self.expenses = []

        def add_expense(self, start_year, cost, end_year=None, comment=""):
            self.expenses.append(
                {
                    "start_year": start_year,
                    "end_year": end_year,
                    "cost": cost,
                    "comment": comment,
                }
            )

    gui.expensesDict = DummyExpenses()

    gui.special_income_streams = []
    gui.roth_flows = []
    gui.qcd_settings = {}
    for owner in ("husband", "wife"):
        gui.qcd_settings[owner] = dict(enabled=False, mode="Fixed Amount", amount=0.0,
                                       percent=0.0, start_age=70.5, end_age=None)

    gui.historical_magi = {}

    gui.simulation_controls = {
        "second_person_enabled": 0,
        "state_of_residence": "Colorado",
        "include_rmd": True,
    }
    gui.simulation_settings = {"start_year": 2026, "years_to_simulate": 30, "num_sims": 500, "fund_expense": 0.0,
                               **PortfolioSimulatorGUI.PORTFOLIO_SETTINGS_DEFAULTS}

    gui.second_person_enabled = SimpleNamespace(get=lambda: False)
    gui.root = SimpleNamespace(update_idletasks=lambda: None)
    gui.edit_frame_container = None

    return gui


def test_load_examples_from_json_loads_financial_data_average(
    monkeypatch,
    tmp_path,
):
    from src.warpsimlab.gui import gui_io as mod

    gui = _make_dummy_gui(tmp_path)

    example_dir = (
        tmp_path
        / "src"
        / "warpsimlab"
        / "exampleFiles"
    )
    example_dir.mkdir(parents=True, exist_ok=True)

    example_file = example_dir / "financialDataAverage.json"
    example_file.write_text("{}", encoding="utf-8")

    monkeypatch.setattr(
        mod.PortfolioSimulatorGUI_IOMixin,
        "_get_examples_directory",
        lambda self: str(example_dir),
        raising=True,
    )

    dialog_args = {}

    def fake_askopenfilename(**kwargs):
        dialog_args.update(kwargs)
        return str(example_file)

    monkeypatch.setattr(
        mod.filedialog,
        "askopenfilename",
        fake_askopenfilename,
        raising=True,
    )

    loaded = {}

    def fake_load_from_json(self, file_path, remember_directory=True):
        loaded["path"] = Path(file_path)
        loaded["remember_directory"] = remember_directory

    monkeypatch.setattr(
        mod.PortfolioSimulatorGUI_IOMixin,
        "_load_from_json",
        fake_load_from_json,
        raising=True,
    )

    mod.PortfolioSimulatorGUI_IOMixin.load_examples_from_json(gui)

    assert Path(dialog_args["initialdir"]) == example_dir
    assert loaded["path"] == example_file
    assert loaded["remember_directory"] is False


def test_load_values_from_json_prompts_when_default_missing(monkeypatch, tmp_path):
    """
    If default file does not exist, load_values_from_json should prompt.
    """
    from src.warpsimlab.gui import gui_io as mod

    gui = _make_dummy_gui(tmp_path)

    default_dir = tmp_path / "WARPSimLab"
    default_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(
        mod.PortfolioSimulatorGUI_IOMixin,
        "get_default_warpsimlab_dir",
        lambda self: default_dir,
        raising=True,
    )

    chosen = tmp_path / "chosen.json"
    chosen.write_text("{}")

    monkeypatch.setattr(mod.filedialog, "askopenfilename", lambda **kwargs: str(chosen), raising=True)

    loaded = {}

    def fake_load_from_json(self, file_path):
        loaded["path"] = Path(file_path)

    monkeypatch.setattr(mod.PortfolioSimulatorGUI_IOMixin, "_load_from_json", fake_load_from_json, raising=True)

    mod.PortfolioSimulatorGUI_IOMixin.load_values_from_json(gui)

    assert loaded["path"] == chosen


def test_load_values_from_json_cancel(monkeypatch, tmp_path):
    """
    Canceling the open dialog should return without calling _load_from_json.
    """
    from src.warpsimlab.gui import gui_io as mod

    gui = _make_dummy_gui(tmp_path)

    default_dir = tmp_path / "WARPSimLab"
    default_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(
        mod.PortfolioSimulatorGUI_IOMixin,
        "get_default_warpsimlab_dir",
        lambda self: default_dir,
        raising=True,
    )

    monkeypatch.setattr(mod.filedialog, "askopenfilename", lambda **kwargs: "", raising=True)

    called = {"n": 0}

    def fake_load_from_json(self, file_path):
        called["n"] += 1

    monkeypatch.setattr(mod.PortfolioSimulatorGUI_IOMixin, "_load_from_json", fake_load_from_json, raising=True)

    mod.PortfolioSimulatorGUI_IOMixin.load_values_from_json(gui)

    assert called["n"] == 0


def test_save_values_to_json_cancel(monkeypatch, tmp_path):
    """
    If asksaveasfilename returns empty string, save_values_to_json should return without saving.
    """
    from src.warpsimlab.gui import gui_io as mod

    gui = _make_dummy_gui(tmp_path)

    default_dir = tmp_path / "WARPSimLab"
    default_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(
        mod.PortfolioSimulatorGUI_IOMixin,
        "get_default_warpsimlab_dir",
        lambda self: default_dir,
        raising=True,
    )

    monkeypatch.setattr(mod.filedialog, "asksaveasfilename", lambda **kwargs: "", raising=True)

    saved = {"n": 0}

    monkeypatch.setattr(mod, "save_financial_data_to_file", lambda *a, **k: saved.__setitem__("n", saved["n"] + 1), raising=True)

    mod.PortfolioSimulatorGUI_IOMixin.save_values_to_json(gui)

    assert gui.prepare_calls == [False]
    assert saved["n"] == 0


def test_save_values_to_json_stops_when_pending_edits_fail_validation(monkeypatch, tmp_path):
    from src.warpsimlab.gui import gui_io as mod

    gui = _make_dummy_gui(tmp_path)
    gui.prepare_result = False
    monkeypatch.setattr(mod.filedialog, "asksaveasfilename", lambda **kwargs: pytest.fail("save dialog should not open"))
    monkeypatch.setattr(mod, "save_financial_data_to_file", lambda *a, **k: pytest.fail("file should not be written"))

    mod.PortfolioSimulatorGUI_IOMixin.save_values_to_json(gui)

    assert gui.prepare_calls == [False]


def test_save_values_to_json_writes_expected_keys(monkeypatch, tmp_path):
    """
    Verify save_values_to_json calls save_financial_data_to_file with a dict containing key fields.
    """
    from src.warpsimlab.gui import gui_io as mod

    gui = _make_dummy_gui(tmp_path)

    default_dir = tmp_path / "WARPSimLab"
    default_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(
        mod.PortfolioSimulatorGUI_IOMixin,
        "get_default_warpsimlab_dir",
        lambda self: default_dir,
        raising=True,
    )

    out_file = tmp_path / "savedFinancialData.json"
    monkeypatch.setattr(mod.filedialog, "asksaveasfilename", lambda **kwargs: str(out_file), raising=True)

    # Avoid GUI popups
    monkeypatch.setattr(mod.messagebox, "showinfo", lambda *a, **k: None, raising=True)
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *a, **k: None, raising=True)

    captured = {}

    def fake_save(path, data):
        captured["path"] = Path(path)
        captured["data"] = data

    monkeypatch.setattr(mod, "save_financial_data_to_file", fake_save, raising=True)

    mod.PortfolioSimulatorGUI_IOMixin.save_values_to_json(gui)

    assert captured["path"] == out_file
    data = captured["data"]

    assert data["WARPSIMLAB_METADATA"]["file_type"] == "financial_data"
    assert data["WARPSIMLAB_METADATA"]["schema_version"] == 4
    assert data["WARPSIMLAB_METADATA"]["warpsimlab_version"] == "4.3.0"
    assert data["MARKET_PERIOD_SELECTION"] == gui.market_period_selection

    # A few representative keys
    assert "DEFAULT_HUSBAND_AGE" in data
    assert data["DEFAULT_HUSBAND_SEX"] == "male"
    # Spouse information, including sex, is saved only when the spouse is enabled.
    assert "DEFAULT_WIFE_SEX" not in data
    assert "DEFAULT_WIFE_AGE" not in data
    assert "DEFAULT_EQUITY_PRE_H" in data
    assert data["DEFAULT_EQUITY_ROTH_H"] == pytest.approx(2.5)
    assert data["DEFAULT_BOND_ROTH_H"] == pytest.approx(4.5)
    assert data["DEFAULT_CASH_ROTH_H"] == pytest.approx(6.5)

    assert data["DEFAULT_HSA_CASH_H"] == pytest.approx(7.0)
    assert data["DEFAULT_HSA_EQUITY_H"] == pytest.approx(8.0)
    assert data["DEFAULT_HSA_BOND_H"] == pytest.approx(9.0)
    assert "DEFAULT_ENABLE_SECOND_PERSON" in data
    assert "DEFAULT_YEARS" in data
    assert data["DEFAULT_START_YEAR"] == 2026
    assert "DEFAULT_SIMULATIONS" in data
    assert "DEFAULT_FUND_EXPENSE" in data
    assert "EXPENSES" in data
    assert "SPECIAL_INCOME_STREAMS" in data
    assert data["SPECIAL_INCOME_STREAMS"] == []

    assert data["DEFAULT_HUSBAND_HSA_CONTRIB"] == pytest.approx(3000.0)
    assert data["DEFAULT_HUSBAND_HSA_EMPLOYER_CONTRIB"] == pytest.approx(1000.0)

    # Portfolio allocation, rebalancing and fund expense settings are saved with their current values.
    assert data["DEFAULT_USE_FUND_EXPENSES"] is True
    assert data["DEFAULT_INITIAL_ALLOCATION_MODE"] == "dont-rebalance"
    assert data["DEFAULT_REBALANCE_EVERY_YEAR"] is True
    assert data["DEFAULT_CUSTOM_STOCK"] == 0.0
    assert data["DEFAULT_CUSTOM_BONDS"] == 0.0
    assert data["DEFAULT_CUSTOM_CASH"] == 100.0


def _valid_qcd(**overrides):
    settings = dict(enabled=True, mode="Fixed Amount", amount=1000.0, percent=0.0, start_age=72.0, end_age=None)
    settings.update(overrides)
    return settings


@pytest.mark.parametrize("person,possessive", [("husband", "Your"), ("wife", "Spouse's")])
@pytest.mark.parametrize("bad_settings,message", [
    ([], "QCD settings are invalid."),
    (_valid_qcd(mode="Monthly"), "QCD configuration is invalid."),
    (_valid_qcd(enabled="yes"), "QCD configuration is invalid."),
    (_valid_qcd(amount=True), "QCD amount is invalid."),
    (_valid_qcd(percent=150), "QCD percentage or starting age is invalid."),
    (_valid_qcd(start_age=65), "QCD percentage or starting age is invalid."),
    (_valid_qcd(end_age=71), "QCD ending age is invalid."),
])
def test_qcd_load_errors_name_the_affected_person(person, possessive, bad_settings, message):
    gui = PortfolioSimulatorGUI_IOMixin()
    other = "wife" if person == "husband" else "husband"
    data = {"QCD_SETTINGS": {person: bad_settings, other: _valid_qcd()}}
    with pytest.raises(ValueError) as caught:
        gui._parse_qcd_settings(data)
    assert str(caught.value) == f"{possessive} {message}"
    assert "husband" not in str(caught.value).lower()
    assert "wife" not in str(caught.value).lower()


def test_valid_qcd_settings_keep_internal_person_keys_and_values():
    gui = PortfolioSimulatorGUI_IOMixin()
    data = {"QCD_SETTINGS": {"husband": _valid_qcd(amount=1500.0, start_age=73.0),
                             "wife": _valid_qcd(mode="Percent of RMD", percent=40.0, start_age=75.0, end_age=90.0)}}
    parsed = gui._parse_qcd_settings(data)
    assert set(parsed) == {"husband", "wife"}
    assert parsed["husband"]["amount"] == 1500.0 and parsed["husband"]["start_age"] == 73.0
    assert parsed["wife"]["mode"] == "Percent of RMD" and parsed["wife"]["percent"] == 40.0
    assert parsed["wife"]["end_age"] == 90.0


def test_invalid_spouse_qcd_file_reports_spouse_and_leaves_configuration_unchanged(tmp_path, monkeypatch):
    from src.warpsimlab.gui import gui_io as mod
    gui = _make_dummy_gui(tmp_path)
    errors = []
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: errors.append((args, kwargs)))
    monkeypatch.setattr(mod.messagebox, "showinfo", lambda *args, **kwargs: pytest.fail("load should fail"))
    path = tmp_path / "bad_qcd.json"
    qcd = {"husband": _valid_qcd(), "wife": _valid_qcd(percent=150)}
    path.write_text(json.dumps({"DEFAULT_HUSBAND_AGE": 71, "QCD_SETTINGS": qcd}), encoding="utf-8")
    gui._load_from_json(path)
    assert_load_failure_dialog(errors, gui, "Spouse's QCD percentage or starting age is invalid.")
    assert gui.husband.age == 40
    assert gui.qcd_settings["wife"]["percent"] == 0.0


def _stream(owner, name, amount):
    return {"owner": owner, "name": name, "amount": amount, "start_age": 66, "end_age": 70, "taxable": True,
            "enabled": True, "adjustment_mode": "inflation", "adjustment_pct": 100.0}


def _flow(owner, name, amount):
    return {"owner": owner, "type": "roth_conversion", "name": name, "amount": amount, "start_age": 60,
            "end_age": 62, "enabled": True, "inflation_adjustment_pct": 0.0}


def _owners(items):
    owners = []
    for item in items:
        owners.append((item["name"], item["owner"]))
    return owners


def test_owner_selections_save_as_internal_keys_and_reload_as_display_names(tk_root, tmp_path, monkeypatch, scenario_builders):
    from src.warpsimlab.gui import gui_io as mod
    from src.warpsimlab.gui.gui_roth import RothEditFrame
    from src.warpsimlab.gui.gui_specialIncome import SpecialIncomeEditFrame

    gui = _make_dummy_gui(tmp_path)
    gui.simulation_controls["second_person_enabled"] = True
    gui.husband.age = 61
    gui.wife.age = 57
    gui.special_income_streams.extend([_stream("husband", "Consulting", 11000.0), _stream("husband", "Royalties", 23000.0)])
    gui.roth_flows.extend([_flow("wife", "Conversion A", 30000.0), _flow("wife", "Conversion B", 5000.0)])

    income_editor = SpecialIncomeEditFrame(tk_root, gui.special_income_streams, second_person_enabled=True)
    roth_editor = RothEditFrame(tk_root, roth_flows=gui.roth_flows, second_person_enabled=True)
    income_editor.row_vars[1]["vars"]["owner"].set("Spouse")
    roth_editor.row_vars[0]["vars"]["owner"].set("You")

    out_file = tmp_path / "round_trip.json"
    errors = []
    monkeypatch.setattr(mod.filedialog, "asksaveasfilename", lambda **kwargs: str(out_file))
    monkeypatch.setattr(mod.messagebox, "showinfo", lambda *args, **kwargs: None)
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: errors.append(args))
    gui.save_values_to_json()
    assert errors == []

    saved_text = out_file.read_text(encoding="utf-8")
    saved = json.loads(saved_text)
    assert _owners(saved["SPECIAL_INCOME_STREAMS"]) == [("Consulting", "husband"), ("Royalties", "wife")]
    assert _owners(saved["ROTH_FLOWS"]) == [("Conversion A", "husband"), ("Conversion B", "wife")]
    assert saved["SPECIAL_INCOME_STREAMS"][1]["amount"] == 23000.0
    assert saved["ROTH_FLOWS"][0]["amount"] == 30000.0
    assert saved["DEFAULT_ENABLE_SECOND_PERSON"] is True
    assert saved["DEFAULT_HUSBAND_AGE"] == 61
    assert saved["DEFAULT_WIFE_AGE"] == 57
    assert set(saved["QCD_SETTINGS"]) == {"husband", "wife"}
    for label in ("You", "Spouse", "Your", "Spouse's"):
        assert f'"{label}"' not in saved_text

    income_editor.destroy()
    roth_editor.destroy()
    loaded = _make_dummy_gui(tmp_path)
    loaded.expensesDict = scenario_builders.DynamicExpenses()
    loaded._sync_tax_status_from_second_person = Mock()
    loaded._remember_data_directory = Mock()
    loaded._load_from_json(out_file)
    assert errors == []
    assert loaded.simulation_controls["second_person_enabled"] is True
    assert loaded.husband.age == 61 and loaded.wife.age == 57
    assert _owners(loaded.special_income_streams) == [("Consulting", "husband"), ("Royalties", "wife")]
    assert _owners(loaded.roth_flows) == [("Conversion A", "husband"), ("Conversion B", "wife")]

    reopened_income = SpecialIncomeEditFrame(tk_root, loaded.special_income_streams, second_person_enabled=True)
    reopened_roth = RothEditFrame(tk_root, roth_flows=loaded.roth_flows, second_person_enabled=True)
    assert reopened_income.row_vars[0]["vars"]["owner"].get() == "You"
    assert reopened_income.row_vars[1]["vars"]["owner"].get() == "Spouse"
    assert reopened_roth.row_vars[0]["vars"]["owner"].get() == "You"
    assert reopened_roth.row_vars[1]["vars"]["owner"].get() == "Spouse"
    assert _owners(loaded.special_income_streams) == [("Consulting", "husband"), ("Royalties", "wife")]


def _example_files():
    examples = Path(__file__).resolve().parents[3] / "src" / "warpsimlab" / "exampleFiles"
    return sorted(examples.glob("*.json"))


@pytest.mark.parametrize("example_file", _example_files(), ids=lambda path: path.name)
def test_example_financial_files_load_with_internal_person_data_unchanged(example_file, tmp_path, monkeypatch, scenario_builders):
    from src.warpsimlab.gui import gui_io as mod
    raw = json.loads(example_file.read_text(encoding="utf-8"))
    gui = _make_dummy_gui(tmp_path)
    gui.expensesDict = scenario_builders.DynamicExpenses()
    gui._sync_tax_status_from_second_person = Mock()
    errors = []
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: errors.append(args))
    monkeypatch.setattr(mod.messagebox, "showinfo", lambda *args, **kwargs: None)
    monkeypatch.setattr(mod.messagebox, "showwarning", lambda *args, **kwargs: None)
    gui._load_from_json(example_file, remember_directory=False)
    assert errors == []
    assert gui.simulation_controls["second_person_enabled"] is bool(raw.get("DEFAULT_ENABLE_SECOND_PERSON", False))
    assert gui.husband.age == raw["DEFAULT_HUSBAND_AGE"]
    if raw.get("DEFAULT_ENABLE_SECOND_PERSON"):
        assert gui.wife.age == raw["DEFAULT_WIFE_AGE"]
    assert gui.special_income_streams == raw.get("SPECIAL_INCOME_STREAMS", [])
    assert gui.roth_flows == raw.get("ROTH_FLOWS", [])
    assert set(gui.qcd_settings) == {"husband", "wife"}


def _household_inputs(gui):
    inputs = {name: dict(vars(getattr(gui, name))) for name in ("husband", "wife", "husband_portfolio", "wife_portfolio")}
    for name in ("special_income_streams", "roth_flows", "qcd_settings", "historical_magi", "simulation_settings", "market_period_selection"):
        inputs[name] = getattr(gui, name)
    inputs["expenses"] = gui.expensesDict.expenses
    for name in ("second_person_enabled", "irmaa_enabled", "include_rmd", "state_of_residence"):
        inputs[name] = gui.simulation_controls[name]
    return inputs


def test_partial_file_load_does_not_depend_on_the_previous_household(tmp_path, monkeypatch):
    # D-08: Fifties Single omits the Roth and HSA balances that Upper Single holds.
    from src.warpsimlab.gui import gui_io as mod
    examples = Path(__file__).resolve().parents[3] / "src" / "warpsimlab" / "exampleFiles"
    first, second = examples / "financialDataUpperSingle.json", examples / "financialDataFiftiesSingle.json"
    raw = json.loads(second.read_text(encoding="utf-8"))
    monkeypatch.setattr(mod.messagebox, "showinfo", lambda *args, **kwargs: None)
    monkeypatch.setattr(mod.messagebox, "showwarning", lambda *args, **kwargs: None)
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: pytest.fail(args[1]))

    gui, fresh = _make_dummy_gui(tmp_path), _make_dummy_gui(tmp_path)
    gui._sync_tax_status_from_second_person = fresh._sync_tax_status_from_second_person = Mock()
    fresh._load_from_json(second, remember_directory=False)
    gui._load_from_json(first, remember_directory=False)
    assert gui.husband_portfolio.cash_roth == 150000.0 and gui.husband_portfolio.hsa_cash == 40000.0
    gui._load_from_json(second, remember_directory=False)

    # Omitted balances are empty.
    for name in ("equity_roth", "bond_roth", "cash_roth", "hsa_cash", "hsa_equity", "hsa_bond"):
        assert f"DEFAULT_{name.upper()}_H" not in raw
        assert getattr(gui.husband_portfolio, name) == 0.0, name
    # Explicit balances, including saved zeros, replace the previous nonzero values.
    for name in ("equity_pre", "equity_post", "bond_pre", "bond_post", "cash_pre", "cash_post", "real_estate"):
        assert getattr(gui.husband_portfolio, name) == raw[f"DEFAULT_{name.upper()}_H"], name
    assert raw["DEFAULT_EQUITY_POST_H"] == raw["DEFAULT_CASH_PRE_H"] == 0
    # 50,000 + 25,000 + 50,000 saved, without the 190,000 previously carried over from Upper Single.
    assert sum(vars(gui.husband_portfolio).values()) - gui.husband_portfolio.real_estate == 125000.0
    assert _household_inputs(gui) == _household_inputs(fresh)


@pytest.mark.parametrize("longevity_mode,expected,error_count", [
    ("fixed_years", FACTORY_PLAN_CONTROLS, 0), ("invalid", EDITED_PLAN_CONTROLS, 1),
], ids=["valid", "rejected"])
def test_only_a_valid_load_restores_factory_plan_controls(tmp_path, monkeypatch, longevity_mode, expected, error_count):
    from src.warpsimlab.gui import gui_io as mod
    gui = _make_dummy_gui(tmp_path)
    gui._sync_tax_status_from_second_person = Mock()
    preferences = dict(inflation_mode="nominal", results_mode="risk_analysis")
    gui.simulation_controls.update(EDITED_PLAN_CONTROLS, **preferences)
    errors = []
    monkeypatch.setattr(mod.messagebox, "showinfo", lambda *args, **kwargs: None)
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: errors.append(args))
    path = tmp_path / "plan.json"
    path.write_text(json.dumps({"DEFAULT_HUSBAND_AGE": 61, "DEFAULT_LONGEVITY_MODE": longevity_mode}), encoding="utf-8")
    gui._load_from_json(path, remember_directory=False)

    assert len(errors) == error_count
    assert {name: gui.simulation_controls[name] for name in FACTORY_PLAN_CONTROLS} == expected
    assert {name: gui.simulation_controls[name] for name in preferences} == preferences


PORTFOLIO_SETTINGS = {
    "use_fund_expenses": False,
    "initial_allocation_mode": "custom",
    "rebalance_every_year": False,
    "custom_stock": 55.5,
    "custom_bonds": 24.5,
    "custom_cash": 20.0,
}


def _portfolio_settings(gui):
    settings = {}
    for name in PortfolioSimulatorGUI.PORTFOLIO_SETTINGS_DEFAULTS:
        settings[name] = gui.simulation_settings[name]
    return settings


def test_portfolio_settings_round_trip_through_save_and_load(tmp_path, monkeypatch, scenario_builders):
    from src.warpsimlab.gui import gui_io as mod

    gui = _make_dummy_gui(tmp_path)
    gui.simulation_settings.update(PORTFOLIO_SETTINGS)
    path = tmp_path / "portfolio_settings.json"
    errors = []
    monkeypatch.setattr(mod.filedialog, "asksaveasfilename", lambda **kwargs: str(path))
    monkeypatch.setattr(mod.messagebox, "showinfo", lambda *args, **kwargs: None)
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: errors.append(args))
    gui.save_values_to_json()

    loaded = _make_dummy_gui(tmp_path)
    loaded.expensesDict = scenario_builders.DynamicExpenses()
    loaded._sync_tax_status_from_second_person = Mock()
    loaded._load_from_json(path, remember_directory=False)

    assert errors == []
    assert json.loads(path.read_text())["WARPSIMLAB_METADATA"]["schema_version"] == 4
    assert _portfolio_settings(loaded) == PORTFOLIO_SETTINGS


@pytest.mark.parametrize("code", ["", "DC", "NH", "OH", "OK", "WI"])
def test_state_of_residence_round_trips_through_saved_scenarios_and_selects_r6_rules(code, tmp_path, monkeypatch,
                                                                                     scenario_builders):
    # C1: every saved code, blank included, reloads unchanged and remains one the R6 engine accepts.
    from src.warpsimlab.gui import gui_io as mod
    from src.warpsimlab.sim.engines.taxStateEngine import select_state_tax_v2
    from src.warpsimlab.sim.validation.simulationValidation import US_STATE_CODES
    from src.warpsimlab.utils.io_utils import load_state_tax_data

    gui = _make_dummy_gui(tmp_path)
    gui.simulation_controls["state_of_residence"] = code
    path = tmp_path / "state.json"
    errors = []
    monkeypatch.setattr(mod.filedialog, "asksaveasfilename", lambda **kwargs: str(path))
    monkeypatch.setattr(mod.messagebox, "showinfo", lambda *args, **kwargs: None)
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: errors.append(args))
    gui.save_values_to_json()
    assert json.loads(path.read_text())["STATE_OF_RESIDENCE"] == code

    loaded = _make_dummy_gui(tmp_path)
    loaded.expensesDict = scenario_builders.DynamicExpenses()
    loaded._sync_tax_status_from_second_person = Mock()
    loaded._load_from_json(path, remember_directory=False)
    assert errors == []
    assert loaded.simulation_controls["state_of_residence"] == code
    assert code in US_STATE_CODES
    # Blank and New Hampshire (no 2027 income tax) select no state schedule; the others select their R6 rules.
    if code in ("", "NH"):
        assert code == "" or select_state_tax_v2(load_state_tax_data(), code) is None
    else:
        assert select_state_tax_v2(load_state_tax_data(), code).state == code


def test_example_financial_files_name_supported_r6_states():
    from src.warpsimlab.sim.engines.taxStateEngine import select_state_tax_v2
    from src.warpsimlab.utils.io_utils import load_state_tax_data

    for example_file in _example_files():
        code = json.loads(example_file.read_text(encoding="utf-8")).get("STATE_OF_RESIDENCE", "")
        if code:
            assert select_state_tax_v2(load_state_tax_data(), code).state == code, example_file.name


def test_older_file_without_portfolio_settings_receives_application_defaults(tmp_path, monkeypatch, scenario_builders):
    from src.warpsimlab.gui import gui_io as mod

    gui = _make_dummy_gui(tmp_path)
    gui.expensesDict = scenario_builders.DynamicExpenses()
    gui._sync_tax_status_from_second_person = Mock()
    gui.simulation_settings.update(PORTFOLIO_SETTINGS)
    errors = []
    monkeypatch.setattr(mod.messagebox, "showinfo", lambda *args, **kwargs: None)
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: errors.append(args))
    path = tmp_path / "older.json"
    path.write_text(json.dumps({"WARPSIMLAB_METADATA": {"file_type": "financial_data", "schema_version": 2},
                                "DEFAULT_HUSBAND_AGE": 61}), encoding="utf-8")

    gui._load_from_json(path, remember_directory=False)

    assert errors == []
    assert _portfolio_settings(gui) == PortfolioSimulatorGUI.PORTFOLIO_SETTINGS_DEFAULTS


@pytest.mark.parametrize("values", [
    {"DEFAULT_INITIAL_ALLOCATION_MODE": "custom", "DEFAULT_CUSTOM_STOCK": 60.0, "DEFAULT_CUSTOM_BONDS": 30.0,
     "DEFAULT_CUSTOM_CASH": 5.0},
    {"DEFAULT_INITIAL_ALLOCATION_MODE": "custom", "DEFAULT_CUSTOM_STOCK": 60.0, "DEFAULT_CUSTOM_BONDS": 40.0},
    {"DEFAULT_INITIAL_ALLOCATION_MODE": "60-40"},
    {"DEFAULT_USE_FUND_EXPENSES": "yes"},
    {"DEFAULT_CUSTOM_CASH": 101.0},
])
def test_invalid_portfolio_settings_are_rejected_without_changing_configuration(tmp_path, monkeypatch, values):
    from src.warpsimlab.gui import gui_io as mod

    gui = _make_dummy_gui(tmp_path)
    before = dict(gui.simulation_settings)
    errors = []
    monkeypatch.setattr(mod.messagebox, "showinfo", lambda *args, **kwargs: pytest.fail("load should fail"))
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: errors.append((args, kwargs)))
    path = tmp_path / "invalid_portfolio_settings.json"
    path.write_text(json.dumps({"DEFAULT_HUSBAND_AGE": 71, **values}), encoding="utf-8")

    gui._load_from_json(path)

    assert_load_failure_dialog(errors, gui)
    assert gui.simulation_settings == before
    assert gui.husband.age == 40
