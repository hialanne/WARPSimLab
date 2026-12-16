"""Financial file schema 4 persistence of independent sex selections, and legacy schema migration."""

import copy
import json
from unittest.mock import Mock

import pytest

from src.warpsimlab.gui import gui_io as mod
from tests.module_tests.gui.test_gui_io import _make_dummy_gui, assert_load_failure_dialog

SEX_COMBINATIONS = [("male", "female"), ("female", "male"), ("male", "male"), ("female", "female")]


@pytest.fixture
def errors(monkeypatch):
    shown = []
    monkeypatch.setattr(mod.messagebox, "showinfo", lambda *args, **kwargs: None)
    monkeypatch.setattr(mod.messagebox, "showwarning", lambda *args, **kwargs: None)
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *args, **kwargs: shown.append((args, kwargs)))
    return shown


def make_gui(tmp_path, husband_sex="male", wife_sex="female", couple=False):
    gui = _make_dummy_gui(tmp_path)
    gui._sync_tax_status_from_second_person = Mock()
    gui._remember_data_directory = Mock()
    gui.husband.sex = husband_sex
    gui.wife.sex = wife_sex
    gui.simulation_controls["second_person_enabled"] = couple
    gui.loaded_data_file = None
    return gui


def write_file(tmp_path, name, schema_version, couple, **values):
    data = {"DEFAULT_ENABLE_SECOND_PERSON": couple, "DEFAULT_HUSBAND_AGE": 63, "DEFAULT_WIFE_AGE": 59}
    if schema_version is not None:
        data["WARPSIMLAB_METADATA"] = {"file_type": "financial_data", "schema_version": schema_version}
    if schema_version is not None and schema_version >= 3:
        data["MARKET_PERIOD_SELECTION"] = _make_dummy_gui(tmp_path).market_period_selection
    data.update(values)
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def sexes(gui):
    return gui.husband.sex, gui.wife.sex


@pytest.mark.parametrize("husband_sex,wife_sex", SEX_COMBINATIONS)
def test_schema_4_couple_round_trip_preserves_each_persons_sex(tmp_path, monkeypatch, errors, husband_sex, wife_sex):
    gui = make_gui(tmp_path, husband_sex, wife_sex, couple=True)
    path = tmp_path / "couple.json"
    monkeypatch.setattr(mod.filedialog, "asksaveasfilename", lambda **kwargs: str(path))
    gui.save_values_to_json()
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["WARPSIMLAB_METADATA"]["schema_version"] == 4
    assert (document["DEFAULT_HUSBAND_SEX"], document["DEFAULT_WIFE_SEX"]) == (husband_sex, wife_sex)

    # The receiving configuration starts with the opposite selections, so nothing is inherited.
    opposite = {"male": "female", "female": "male"}
    reloaded = make_gui(tmp_path, opposite[husband_sex], opposite[wife_sex])
    reloaded._load_from_json(path)
    assert errors == []
    assert reloaded.simulation_controls["second_person_enabled"] is True
    assert sexes(reloaded) == (husband_sex, wife_sex)


def test_single_person_save_omits_spouse_sex_and_load_resets_inactive_spouse(tmp_path, monkeypatch, errors):
    gui = make_gui(tmp_path, "female", "male", couple=False)
    path = tmp_path / "single.json"
    monkeypatch.setattr(mod.filedialog, "asksaveasfilename", lambda **kwargs: str(path))
    gui.save_values_to_json()
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["DEFAULT_HUSBAND_SEX"] == "female"
    assert "DEFAULT_WIFE_SEX" not in document

    reloaded = make_gui(tmp_path, "male", "male", couple=True)
    reloaded._load_from_json(path)
    assert errors == []
    assert reloaded.simulation_controls["second_person_enabled"] is False
    assert sexes(reloaded) == ("female", "female")


@pytest.mark.parametrize("wife_sex", [None, "male", "invalid"])
def test_schema_4_single_person_ignores_inactive_spouse_sex(tmp_path, errors, wife_sex):
    values = {"DEFAULT_HUSBAND_SEX": "male"}
    if wife_sex is not None:
        values["DEFAULT_WIFE_SEX"] = wife_sex
    path = write_file(tmp_path, "single.json", 4, False, **values)
    gui = make_gui(tmp_path, "female", "male", couple=True)
    gui._load_from_json(path)
    assert errors == []
    assert sexes(gui) == ("male", "female")


@pytest.mark.parametrize("schema_version", [None, 1, 2, 3])
@pytest.mark.parametrize("couple", [False, True])
def test_legacy_schemas_restore_male_you_and_female_spouse(tmp_path, errors, schema_version, couple):
    # Sex keys in a legacy file are not part of its schema and must not be honored.
    path = write_file(tmp_path, "legacy.json", schema_version, couple,
                      DEFAULT_HUSBAND_SEX="female", DEFAULT_WIFE_SEX="male")
    gui = make_gui(tmp_path, "female", "male", couple=not couple)
    gui._load_from_json(path)
    assert errors == []
    assert gui.husband.age == 63
    assert sexes(gui) == ("male", "female")


def test_repeated_loads_never_inherit_previous_sex_selections(tmp_path, errors):
    files = [
        (write_file(tmp_path, "a.json", 4, True, DEFAULT_HUSBAND_SEX="female", DEFAULT_WIFE_SEX="male"), ("female", "male")),
        (write_file(tmp_path, "b.json", 4, True, DEFAULT_HUSBAND_SEX="male", DEFAULT_WIFE_SEX="male"), ("male", "male")),
        (write_file(tmp_path, "c.json", 2, True), ("male", "female")),
        (write_file(tmp_path, "d.json", 4, True, DEFAULT_HUSBAND_SEX="female", DEFAULT_WIFE_SEX="female"), ("female", "female")),
        (write_file(tmp_path, "e.json", 4, False, DEFAULT_HUSBAND_SEX="female"), ("female", "female")),
        (write_file(tmp_path, "f.json", 4, False, DEFAULT_HUSBAND_SEX="male"), ("male", "female")),
        (write_file(tmp_path, "g.json", 3, False), ("male", "female")),
    ]
    gui = make_gui(tmp_path)
    for path, expected in files:
        gui._load_from_json(path)
        assert errors == [], path.name
        assert sexes(gui) == expected, path.name
        assert gui.loaded_data_file == str(path)


@pytest.mark.parametrize("couple,values,message", [
    (False, {}, "Invalid or missing sex for You."),
    (False, {"DEFAULT_HUSBAND_SEX": None}, "Invalid or missing sex for You."),
    (False, {"DEFAULT_HUSBAND_SEX": "Male"}, "Invalid or missing sex for You."),
    (True, {"DEFAULT_HUSBAND_SEX": "unknown", "DEFAULT_WIFE_SEX": "female"}, "Invalid or missing sex for You."),
    (True, {"DEFAULT_HUSBAND_SEX": "male"}, "Invalid or missing sex for Spouse."),
    (True, {"DEFAULT_HUSBAND_SEX": "male", "DEFAULT_WIFE_SEX": ""}, "Invalid or missing sex for Spouse."),
    (True, {"DEFAULT_HUSBAND_SEX": "male", "DEFAULT_WIFE_SEX": 1}, "Invalid or missing sex for Spouse."),
])
def test_schema_4_missing_or_invalid_sex_is_rejected_without_changing_configuration(tmp_path, errors, couple, values, message):
    path = write_file(tmp_path, "bad.json", 4, couple, **values)
    gui = make_gui(tmp_path, "female", "male", couple=not couple)
    before_people = copy.deepcopy((vars(gui.husband), vars(gui.wife)))
    gui._load_from_json(path)
    assert_load_failure_dialog(errors, gui, message)
    assert (vars(gui.husband), vars(gui.wife)) == before_people
    assert gui.simulation_controls["second_person_enabled"] is (not couple)
    assert gui.loaded_data_file is None
