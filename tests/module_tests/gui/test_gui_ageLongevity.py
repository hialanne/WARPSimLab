from types import SimpleNamespace

import pytest

from src.warpsimlab.gui import gui_ageLongevity as mod
from src.warpsimlab.utils.longevity import AVERAGE_SURVIVAL_PROBABILITY, LONGER_LIFE_SURVIVAL_PROBABILITY
from src.warpsimlab.utils.longevity import modeled_death_age_for_survival

PROBABILITIES = {mod.LONGEVITY_AVERAGE: AVERAGE_SURVIVAL_PROBABILITY,
                 mod.LONGEVITY_LONGER_LIFE: LONGER_LIFE_SURVIVAL_PROBABILITY}


def make_editor(tk_root, mode=mod.LONGEVITY_FIXED, husband_sex="male", wife_sex="female", couple=True):
    # GUI initialization supplies explicit sexes; the defaults mirror a new household.
    persons = {"husband": SimpleNamespace(age=60, sex=husband_sex, modeled_death_age=None),
               "wife": SimpleNamespace(age=55, sex=wife_sex, modeled_death_age=None)}
    return mod.AgeLongevityEditFrame(tk_root, persons,
        {"second_person_enabled": couple},
        {"longevity_mode": mode, "years_to_simulate": 20, "fixed_years_to_simulate": 20})


@pytest.fixture
def editor(tk_root):
    return make_editor(tk_root)


def expected_death_age(person, mode):
    return modeled_death_age_for_survival(person.age, person.sex, PROBABILITIES[mode])


def select_sex(editor, person_key, label):
    editor.sex_vars[person_key].set(label)
    editor._on_sex_changed(person_key)


def test_switch_custom_horizon_then_restore_fixed(editor, tk_root):
    editor.longevity_mode_var.set(mod.LONGEVITY_CUSTOM)
    tk_root.update_idletasks()
    assert editor.persons["husband"].modeled_death_age == 80
    assert editor.persons["wife"].modeled_death_age == 75
    editor._validate_death_age("90", "wife")
    tk_root.update_idletasks()
    assert editor.simulation_settings["years_to_simulate"] == 35
    editor.second_person_var.set(False)
    assert editor.simulation_settings["years_to_simulate"] == 20
    editor.longevity_mode_var.set(mod.LONGEVITY_FIXED)
    tk_root.update_idletasks()
    assert editor.simulation_settings["years_to_simulate"] == 20
    assert all(p.modeled_death_age is None for p in editor.persons.values())


@pytest.mark.parametrize("mode", [mod.LONGEVITY_AVERAGE, mod.LONGEVITY_LONGER_LIFE])
def test_automatic_longevity_updates_ages_and_horizon(editor, tk_root, mode):
    editor.longevity_mode_var.set(mode)
    tk_root.update_idletasks()
    for person in editor.persons.values():
        assert person.modeled_death_age == expected_death_age(person, mode)
    assert editor.simulation_settings["years_to_simulate"] == max(p.modeled_death_age - p.age for p in editor.persons.values())
    editor._validate_age("70", "husband")
    tk_root.update_idletasks()
    assert editor.persons["husband"].age == 70
    assert editor.persons["husband"].modeled_death_age == modeled_death_age_for_survival(70, "male", PROBABILITIES[mode])
    assert editor.simulation_settings["years_to_simulate"] == max(p.modeled_death_age - p.age for p in editor.persons.values())


@pytest.mark.parametrize("field,raw", [("age", "-1"), ("age", "121"), ("age", "60.5"), ("years", "0"), ("years", "bad")])
def test_invalid_inputs_preserve_model(editor, tk_root, validation_errors, field, raw):
    if field == "age":
        editor._validate_age(raw, "husband")
    else:
        editor._validate_years(raw)
    tk_root.update_idletasks()
    assert editor.persons["husband"].age == 60
    assert editor.simulation_settings["years_to_simulate"] == 20
    assert validation_errors
    assert tk_root._warpsimlab_validation_failed


def test_custom_death_age_rejects_age_before_current(editor, tk_root, validation_errors):
    editor.longevity_mode_var.set(mod.LONGEVITY_CUSTOM)
    editor._validate_death_age("59", "husband")
    tk_root.update_idletasks()
    assert editor.persons["husband"].modeled_death_age == 80
    assert validation_errors
    editor._validate_death_age("60", "husband")
    editor.second_person_var.set(False)
    assert editor.simulation_settings["years_to_simulate"] == 1


def test_automatic_invalid_age_is_atomic(editor, tk_root, validation_errors):
    editor.longevity_mode_var.set(mod.LONGEVITY_AVERAGE)
    before = editor.persons["husband"].modeled_death_age
    editor._validate_age("120", "husband")
    tk_root.update_idletasks()
    assert editor.persons["husband"].age == 60
    assert editor.persons["husband"].modeled_death_age == before
    assert validation_errors


def test_fixed_years_commit(editor, tk_root):
    editor._validate_years("1,000")
    tk_root.update_idletasks()
    assert editor.simulation_settings["fixed_years_to_simulate"] == 1000
    assert editor.simulation_settings["years_to_simulate"] == 1000
    assert editor.years_var.get() == "1000"


def test_sex_selection_starts_from_each_persons_sex(tk_root):
    editor = make_editor(tk_root, husband_sex="female", wife_sex="male")
    assert editor.sex_vars["husband"].get() == "Female"
    assert editor.sex_vars["wife"].get() == "Male"


# Spot values from the SSA 2022 period life table: You 60, Spouse 55.
@pytest.mark.parametrize("mode,initial,after_spouse_male,after_you_female", [
    (mod.LONGEVITY_AVERAGE, (83, 86, 31), (83, 82, 27), (86, 82, 27)),
    (mod.LONGEVITY_LONGER_LIFE, (89, 92, 37), (89, 89, 34), (92, 89, 34)),
])
def test_sex_change_in_automatic_mode_recalculates_death_age_and_horizon(tk_root, mode, initial,
                                                                         after_spouse_male, after_you_female):
    editor = make_editor(tk_root, mode)

    def state():
        return (editor.persons["husband"].modeled_death_age, editor.persons["wife"].modeled_death_age,
                editor.simulation_settings["years_to_simulate"])

    assert state() == initial
    select_sex(editor, "wife", "Male")
    assert editor.persons["wife"].sex == "male"
    assert state() == after_spouse_male
    assert editor.death_age_vars["wife"].get() == str(after_spouse_male[1])
    assert editor.years_var.get() == str(after_spouse_male[2])
    select_sex(editor, "husband", "Female")
    assert editor.persons["husband"].sex == "female"
    assert state() == after_you_female
    assert editor.death_age_vars["husband"].get() == str(after_you_female[0])
    for person in editor.persons.values():
        assert person.modeled_death_age == expected_death_age(person, mode)
    # The fixed horizon is not overwritten by automatic recalculation.
    assert editor.simulation_settings["fixed_years_to_simulate"] == 20


@pytest.mark.parametrize("mode", [mod.LONGEVITY_FIXED, mod.LONGEVITY_CUSTOM])
def test_sex_change_in_fixed_or_custom_mode_keeps_death_ages_and_horizon(tk_root, mode):
    editor = make_editor(tk_root, mode)
    before = [(p.modeled_death_age, editor.death_age_vars[key].get()) for key, p in editor.persons.items()]
    years = editor.simulation_settings["years_to_simulate"]
    select_sex(editor, "husband", "Female")
    select_sex(editor, "wife", "Male")
    assert (editor.persons["husband"].sex, editor.persons["wife"].sex) == ("female", "male")
    assert [(p.modeled_death_age, editor.death_age_vars[key].get()) for key, p in editor.persons.items()] == before
    assert editor.simulation_settings["years_to_simulate"] == years
    assert editor.years_var.get() == str(years)


def test_sex_chosen_in_fixed_mode_is_used_when_automatic_mode_is_selected(editor, tk_root):
    select_sex(editor, "husband", "Female")
    select_sex(editor, "wife", "Male")
    editor.longevity_mode_var.set(mod.LONGEVITY_AVERAGE)
    tk_root.update_idletasks()
    assert editor.persons["husband"].modeled_death_age == modeled_death_age_for_survival(60, "female", AVERAGE_SURVIVAL_PROBABILITY)
    assert editor.persons["wife"].modeled_death_age == modeled_death_age_for_survival(55, "male", AVERAGE_SURVIVAL_PROBABILITY)
    assert editor.simulation_settings["years_to_simulate"] == 27


def test_age_change_in_automatic_mode_uses_the_persons_selected_sex(tk_root):
    editor = make_editor(tk_root, mod.LONGEVITY_LONGER_LIFE, husband_sex="female", wife_sex="male")
    editor._validate_age("70", "wife")
    tk_root.update_idletasks()
    assert editor.persons["wife"].modeled_death_age == modeled_death_age_for_survival(70, "male", LONGER_LIFE_SURVIVAL_PROBABILITY)
    assert editor.persons["husband"].modeled_death_age == modeled_death_age_for_survival(60, "female", LONGER_LIFE_SURVIVAL_PROBABILITY)


def test_enabling_spouse_in_automatic_mode_uses_spouse_sex(tk_root):
    editor = make_editor(tk_root, mod.LONGEVITY_AVERAGE, husband_sex="female", wife_sex="male", couple=False)
    assert editor.persons["wife"].modeled_death_age is None
    assert editor.simulation_settings["years_to_simulate"] == 26
    editor.second_person_var.set(True)
    assert editor.persons["wife"].modeled_death_age == 82
    assert editor.simulation_settings["years_to_simulate"] == 27


def test_single_person_horizon_follows_only_your_sex(tk_root):
    editor = make_editor(tk_root, mod.LONGEVITY_AVERAGE, couple=False)
    assert editor.simulation_settings["years_to_simulate"] == 23
    select_sex(editor, "husband", "Female")
    assert editor.simulation_settings["years_to_simulate"] == 26


def test_reselecting_the_current_sex_changes_nothing(tk_root):
    editor = make_editor(tk_root, mod.LONGEVITY_CUSTOM)
    editor._validate_death_age("95", "husband")
    tk_root.update_idletasks()
    select_sex(editor, "husband", "Male")
    assert editor.persons["husband"].modeled_death_age == 95
    assert editor.simulation_settings["years_to_simulate"] == 35


def test_failed_automatic_sex_change_is_atomic(tk_root, validation_errors):
    editor = make_editor(tk_root, mod.LONGEVITY_AVERAGE)
    # Automatic longevity is unsupported beyond the table; force that state to exercise the failure path.
    editor.persons["husband"].age = 120
    before = (editor.persons["husband"].modeled_death_age, editor.simulation_settings["years_to_simulate"])
    select_sex(editor, "husband", "Female")
    assert editor.persons["husband"].sex == "male"
    assert editor.sex_vars["husband"].get() == "Male"
    assert (editor.persons["husband"].modeled_death_age, editor.simulation_settings["years_to_simulate"]) == before
    assert validation_errors and validation_errors[0][0] == "Automatic Longevity Unavailable"
