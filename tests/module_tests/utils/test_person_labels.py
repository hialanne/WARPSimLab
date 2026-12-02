"""Person label utility: translation between internal person keys and display names."""

import pytest

from src.warpsimlab.utils import person_labels as mod


@pytest.mark.parametrize("person_key,display_name", [("husband", "You"), ("wife", "Spouse")])
def test_display_name_for_each_internal_key(person_key, display_name):
    assert mod.person_display_name(person_key) == display_name


@pytest.mark.parametrize("person_key,possessive_name", [("husband", "Your"), ("wife", "Spouse's")])
def test_possessive_name_for_each_internal_key(person_key, possessive_name):
    assert mod.person_possessive_name(person_key) == possessive_name


@pytest.mark.parametrize("display_name,person_key", [("You", "husband"), ("Spouse", "wife")])
def test_reverse_translation_for_each_display_name(display_name, person_key):
    assert mod.person_key_from_display_name(display_name) == person_key


@pytest.mark.parametrize("translate,rejected,error", [
    (mod.person_display_name, ["Husband", "You", " husband", None], "Unsupported person key"),
    (mod.person_possessive_name, ["Wife", "Spouse's", "", None], "Unsupported person key"),
    (mod.person_key_from_display_name, ["husband", "Wife", "you", "You ", "", None], "Unsupported person display name"),
])
def test_translation_rejects_unsupported_strings(translate, rejected, error):
    for value in rejected:
        with pytest.raises(ValueError, match=error):
            translate(value)
