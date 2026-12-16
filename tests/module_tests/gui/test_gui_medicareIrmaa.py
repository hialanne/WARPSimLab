from types import SimpleNamespace

import pytest

from src.warpsimlab.gui import gui_medicareIrmaa as mod


@pytest.fixture
def editor(tk_root):
    return mod.MedicareIrmaaEditFrame(tk_root,
        {"husband": SimpleNamespace(age=64, medicare_start_age=65, medicare_annual_cost=3000)},
        {"irmaa_enabled": True}, {"two_years_prior": None, "one_year_prior": None})


def edit_magi(editor, raw, key):
    """Type a MAGI value, then validate it as focus-out would."""
    editor.magi_vars[key].set(raw)
    return editor._validate_magi(raw, key)


def edit_person(editor, raw, person_key, field):
    """Type a person's Medicare value, then validate it as focus-out would."""
    editor.vars[person_key][field].set(raw)
    return editor._validate_person_field(raw, person_key, field)


@pytest.mark.parametrize("age,keys", [(60, ()), (63, ("one_year_prior",)), (64, ("two_years_prior", "one_year_prior")), (70, ("two_years_prior", "one_year_prior"))])
def test_magi_requirements_at_medicare_boundaries(editor, age, keys):
    editor.persons["husband"].age = age
    assert editor._required_historical_magi_keys() == keys


def test_magi_warning_tracks_missing_history_and_enable_toggle(editor, tk_root):
    assert "2 required" in editor.magi_warning_var.get()
    edit_magi(editor, "150,000", "two_years_prior")
    tk_root.update_idletasks()
    assert editor.historical_magi["two_years_prior"] == 150000
    assert "1 required" in editor.magi_warning_var.get()
    edit_magi(editor, "0", "one_year_prior")
    tk_root.update_idletasks()
    assert editor.magi_warning_var.get() == ""
    edit_magi(editor, " ", "one_year_prior")
    tk_root.update_idletasks()
    assert editor.historical_magi["one_year_prior"] is None
    editor.irmaa_enabled_var.set(False)
    tk_root.update_idletasks()
    editor._update_magi_warning()
    assert editor.simulation_controls["irmaa_enabled"] is False
    assert editor.magi_warning_var.get() == ""


@pytest.mark.parametrize("field,raw", [("medicare_start_age", "121"), ("medicare_start_age", "65.5"), ("medicare_annual_cost", "-1"), ("medicare_annual_cost", "nan")])
def test_invalid_person_input_retains_previous_value(editor, tk_root, validation_errors, field, raw):
    before = getattr(editor.persons["husband"], field)
    edit_person(editor, raw, "husband", field)
    tk_root.update_idletasks()
    assert getattr(editor.persons["husband"], field) == before
    assert validation_errors


def test_valid_person_fields_and_bad_magi(editor, tk_root, validation_errors):
    edit_person(editor, "67", "husband", "medicare_start_age")
    edit_person(editor, "4,500", "husband", "medicare_annual_cost")
    edit_magi(editor, "inf", "one_year_prior")
    tk_root.update_idletasks()
    assert editor.persons["husband"].medicare_start_age == 67
    assert editor.persons["husband"].medicare_annual_cost == 4500
    assert editor.historical_magi["one_year_prior"] is None
    assert validation_errors


def test_untouched_medicare_cost_and_magi_retain_original_precision(tk_root, validation_errors):
    person = SimpleNamespace(age=64, medicare_start_age=65, medicare_annual_cost=3456.78)
    historical_magi = {"two_years_prior": 150000.49, "one_year_prior": None}
    editor = mod.MedicareIrmaaEditFrame(tk_root, {"husband": person}, {"irmaa_enabled": True}, historical_magi)

    editor._validate_person_field(editor.vars["husband"]["medicare_annual_cost"].get(), "husband", "medicare_annual_cost")
    editor._validate_magi(editor.magi_vars["two_years_prior"].get(), "two_years_prior")
    tk_root.update_idletasks()

    assert person.medicare_annual_cost == 3456.78
    assert historical_magi["two_years_prior"] == 150000.49
    assert validation_errors == []
