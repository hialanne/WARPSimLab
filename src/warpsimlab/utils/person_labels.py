# person_labels.py
#
# Presentation-boundary translation between internal person identifiers ("husband", "wife")
# and user-facing display names. Internal identifiers remain authoritative in all data structures.

PERSON_DISPLAY_NAMES = {"husband": "You", "wife": "Spouse"}
PERSON_POSSESSIVE_NAMES = {"husband": "Your", "wife": "Spouse's"}
PERSON_KEYS_BY_DISPLAY_NAME = {"You": "husband", "Spouse": "wife"}


def person_display_name(person_key):
    if person_key not in PERSON_DISPLAY_NAMES:
        raise ValueError(f"Unsupported person key: {person_key}")
    return PERSON_DISPLAY_NAMES[person_key]


def person_possessive_name(person_key):
    if person_key not in PERSON_POSSESSIVE_NAMES:
        raise ValueError(f"Unsupported person key: {person_key}")
    return PERSON_POSSESSIVE_NAMES[person_key]


def person_key_from_display_name(display_name):
    if display_name not in PERSON_KEYS_BY_DISPLAY_NAME:
        raise ValueError(f"Unsupported person display name: {display_name}")
    return PERSON_KEYS_BY_DISPLAY_NAME[display_name]
