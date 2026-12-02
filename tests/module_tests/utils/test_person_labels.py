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


@pytest.mark.parametrize("person_key", ["husband", "wife"])
def test_forward_then_reverse_round_trip_returns_original_key(person_key):
    assert mod.person_key_from_display_name(mod.person_display_name(person_key)) == person_key


def test_two_people_never_share_a_label():
    # A collision would make the reverse translation ambiguous and reassign ownership.
    assert mod.person_display_name("husband") != mod.person_display_name("wife")
    assert mod.person_possessive_name("husband") != mod.person_possessive_name("wife")


def test_translation_tables_are_exact_inverses():
    assert set(mod.PERSON_DISPLAY_NAMES) == {"husband", "wife"}
    assert set(mod.PERSON_POSSESSIVE_NAMES) == {"husband", "wife"}
    assert len(mod.PERSON_KEYS_BY_DISPLAY_NAME) == len(mod.PERSON_DISPLAY_NAMES)
    for person_key, display_name in mod.PERSON_DISPLAY_NAMES.items():
        assert mod.PERSON_KEYS_BY_DISPLAY_NAME[display_name] == person_key


def test_all_labels_are_ascii_with_plain_apostrophe():
    labels = []
    labels.extend(mod.PERSON_DISPLAY_NAMES.values())
    labels.extend(mod.PERSON_POSSESSIVE_NAMES.values())
    labels.extend(mod.PERSON_KEYS_BY_DISPLAY_NAME.values())
    for label in labels:
        assert label.isascii(), label
    assert "'" in mod.person_possessive_name("wife")


@pytest.mark.parametrize("bad_key", ["Husband", "WIFE", "You", "Spouse", "you", "spouse", "", " husband", None, 0, "person1"])
def test_display_name_rejects_unsupported_keys(bad_key):
    with pytest.raises(ValueError, match="Unsupported person key"):
        mod.person_display_name(bad_key)


@pytest.mark.parametrize("bad_key", ["Husband", "Wife", "Your", "Spouse's", "", None])
def test_possessive_name_rejects_unsupported_keys(bad_key):
    with pytest.raises(ValueError, match="Unsupported person key"):
        mod.person_possessive_name(bad_key)


@pytest.mark.parametrize("bad_name", ["husband", "wife", "Husband", "Wife", "you", "spouse", "YOU", "Your", "Spouse's", "You ", "", None])
def test_reverse_translation_rejects_unsupported_display_names(bad_name):
    # Strict matching prevents internal keys or old labels from being accepted as display selections.
    with pytest.raises(ValueError, match="Unsupported person display name"):
        mod.person_key_from_display_name(bad_name)
