from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.warpsimlab.gui.gui_specialIncome import SpecialIncomeEditFrame


def test_legacy_stream_normalization_and_edits(tk_root):
    stream = {"owner": "wife", "inflation_adjustment_pct": 50}
    frame = SpecialIncomeEditFrame(tk_root, [stream], second_person_enabled=False)
    assert stream["owner"] == "husband"
    assert stream["adjustment_mode"] == "inflation"
    assert stream["adjustment_pct"] == 50
    variables = frame.row_vars[0]["vars"]
    variables["name"].set("Consulting")
    variables["taxable"].set(False)
    variables["enabled"].set(False)
    assert stream["name"] == "Consulting"
    assert stream["taxable"] is False
    assert stream["enabled"] is False
    variables["adjustment_mode"].set("Fixed Annual")
    assert stream["adjustment_mode"] == "fixed"
    assert stream["adjustment_pct"] == 5
    variables["adjustment_mode"].set("None")
    assert stream["adjustment_pct"] == 0
    assert str(frame.row_vars[0]["widgets"][8].cget("state")) == "disabled"


def test_add_delete_and_regrid_streams(tk_root):
    streams = []
    frame = SpecialIncomeEditFrame(tk_root, streams)
    frame._add_new_stream()
    frame._add_new_stream()
    first, second = streams
    assert first is not second
    # Give the rows distinct values before deleting to verify the surviving model.
    frame.row_vars[0]["vars"]["name"].set("First")
    frame.row_vars[1]["vars"]["owner"].set("Spouse")
    frame._delete_stream(first)
    assert streams == [second]
    assert streams[0] is second
    assert second["owner"] == "wife"
    assert len(frame.row_vars) == 1
    assert int(frame.row_vars[0]["widgets"][0].grid_info()["row"]) == 2
    assert int(frame.add_button.grid_info()["row"]) == 3


@pytest.mark.parametrize("field,raw,valid,expected", [
    ("amount", "1,500", True, 1500), ("amount", "0", True, 0),
    ("amount", "-1", False, 0), ("amount", "nan", False, 0),
    ("adjustment_pct", "-5", True, -5), ("adjustment_pct", "1e2", False, 100),
    ("start_age", "120", True, 120), ("end_age", "121", False, 120),
    ("start_age", "-1", False, 0),
])
def test_stream_field_validation(tk_root, validation_errors, field, raw, valid, expected):
    streams = []
    frame = SpecialIncomeEditFrame(tk_root, streams)
    frame._add_new_stream()
    stream = streams[0]
    var = frame.row_vars[0]["vars"][field]
    if field in ("start_age", "end_age"):
        frame._validate_int_field(raw, stream, field, var, str(stream[field]))
    else:
        frame._validate_float_field(raw, stream, field, var, str(stream[field]), str(field == "adjustment_pct"))
    tk_root.update_idletasks()
    assert stream[field] == expected
    assert bool(validation_errors) is (not valid)


def test_delete_second_of_identical_streams_preserves_first_model():
    first, second = {"name": "Consulting"}, {"name": "Consulting"}
    streams = [first, second]
    frame = SimpleNamespace(special_income_streams=streams,
        row_vars=[{"stream": first, "widgets": [Mock()]},
                  {"stream": second, "widgets": [Mock()]}], _regrid_rows=Mock())
    assert first == second and first is not second
    SpecialIncomeEditFrame._delete_stream(frame, second)
    assert len(streams) == 1
    assert streams[0] is first
    assert frame.row_vars[0]["stream"] is streams[0]


def _owned_stream(owner, name, amount, start_age, end_age):
    return {"owner": owner, "name": name, "amount": amount, "start_age": start_age, "end_age": end_age,
            "taxable": True, "enabled": True, "adjustment_mode": "inflation", "adjustment_pct": 100.0}


def _displayed_owners(frame):
    displayed = []
    for item in frame.row_vars:
        displayed.append((item["stream"]["name"], item["vars"]["owner"].get()))
    return displayed


def _stored_owners(streams):
    stored = []
    for stream in streams:
        stored.append((stream["name"], stream["owner"]))
    return stored


def test_couple_editor_displays_each_owner_without_changing_internal_ownership(tk_root):
    streams = [_owned_stream("husband", "Consulting", 11000.0, 66, 70),
               _owned_stream("wife", "Royalties", 23000.0, 63, 68)]
    before = deepcopy(streams)
    frame = SpecialIncomeEditFrame(tk_root, streams, second_person_enabled=True)
    assert tuple(frame.row_vars[0]["widgets"][0].cget("values")) == ("You", "Spouse")
    assert _displayed_owners(frame) == [("Consulting", "You"), ("Royalties", "Spouse")]
    # Opening the editor must not rewrite owners or any other stream value.
    assert streams == before
    assert frame._owner_values() == ["husband", "wife"]


def test_owner_selection_stores_internal_keys_in_both_directions(tk_root):
    streams = [_owned_stream("husband", "Consulting", 11000.0, 66, 70),
               _owned_stream("wife", "Royalties", 23000.0, 63, 68)]
    frame = SpecialIncomeEditFrame(tk_root, streams, second_person_enabled=True)
    frame.row_vars[0]["vars"]["owner"].set("Spouse")
    assert _stored_owners(streams) == [("Consulting", "wife"), ("Royalties", "wife")]
    frame.row_vars[1]["vars"]["owner"].set("You")
    assert _stored_owners(streams) == [("Consulting", "wife"), ("Royalties", "husband")]
    frame.row_vars[0]["vars"]["owner"].set("You")
    assert _stored_owners(streams) == [("Consulting", "husband"), ("Royalties", "husband")]
    # Only ownership changed; the financial values stay with their original streams.
    assert streams[0]["amount"] == 11000.0 and streams[0]["start_age"] == 66
    assert streams[1]["amount"] == 23000.0 and streams[1]["start_age"] == 63


def test_unsupported_owner_text_is_never_stored(tk_root):
    streams = [_owned_stream("wife", "Royalties", 23000.0, 63, 68)]
    frame = SpecialIncomeEditFrame(tk_root, streams, second_person_enabled=True)
    reported = []
    tk_root.report_callback_exception = lambda *args: reported.append(args[1])
    for text in ("Wife", "husband", "Husband", ""):
        frame.row_vars[0]["vars"]["owner"].set(text)
        assert streams[0]["owner"] == "wife"
    assert len(reported) == 4
    for exc in reported:
        assert isinstance(exc, ValueError)


def test_single_person_editor_offers_only_you_and_keeps_owner_normalization(tk_root):
    streams = [_owned_stream("wife", "Royalties", 23000.0, 63, 68)]
    frame = SpecialIncomeEditFrame(tk_root, streams, second_person_enabled=False)
    # Existing behavior: an owner that is not modeled is reassigned to the primary person.
    assert streams[0]["owner"] == "husband"
    assert tuple(frame.row_vars[0]["widgets"][0].cget("values")) == ("You",)
    assert frame.row_vars[0]["vars"]["owner"].get() == "You"
    assert frame._owner_values() == ["husband"]
    assert streams[0]["amount"] == 23000.0


def test_new_stream_defaults_to_primary_person(tk_root):
    streams = []
    frame = SpecialIncomeEditFrame(tk_root, streams, second_person_enabled=True)
    frame._add_new_stream()
    assert streams[0]["owner"] == "husband"
    assert frame.row_vars[0]["vars"]["owner"].get() == "You"
    assert tuple(frame.row_vars[0]["widgets"][0].cget("values")) == ("You", "Spouse")


def test_delete_and_regrid_keep_each_row_bound_to_its_owner(tk_root):
    streams = [_owned_stream("husband", "First", 1000.0, 60, 61),
               _owned_stream("wife", "Second", 2000.0, 62, 63),
               _owned_stream("husband", "Third", 3000.0, 64, 65)]
    frame = SpecialIncomeEditFrame(tk_root, streams, second_person_enabled=True)
    frame._delete_stream(streams[0])
    assert _stored_owners(streams) == [("Second", "wife"), ("Third", "husband")]
    assert _displayed_owners(frame) == [("Second", "Spouse"), ("Third", "You")]
    # The surviving widgets must still write to their own stream after regridding.
    frame.row_vars[1]["vars"]["owner"].set("Spouse")
    frame.row_vars[0]["vars"]["owner"].set("You")
    assert _stored_owners(streams) == [("Second", "husband"), ("Third", "wife")]
    assert int(frame.row_vars[0]["widgets"][0].grid_info()["row"]) == 2
    assert int(frame.row_vars[1]["widgets"][0].grid_info()["row"]) == 3


def test_reopened_editor_displays_previously_selected_owners(tk_root):
    streams = [_owned_stream("husband", "Consulting", 11000.0, 66, 70),
               _owned_stream("husband", "Royalties", 23000.0, 63, 68)]
    first = SpecialIncomeEditFrame(tk_root, streams, second_person_enabled=True)
    first.row_vars[1]["vars"]["owner"].set("Spouse")
    first.destroy()
    rebuilt = SpecialIncomeEditFrame(tk_root, streams, second_person_enabled=True)
    assert _displayed_owners(rebuilt) == [("Consulting", "You"), ("Royalties", "Spouse")]
    assert _stored_owners(streams) == [("Consulting", "husband"), ("Royalties", "wife")]


def test_add_button_spans_two_columns_after_regrid(tk_root):
    frame = SpecialIncomeEditFrame(tk_root, [])
    assert int(frame.add_button.grid_info()["columnspan"]) == 2
    frame._add_new_stream()
    assert int(frame.add_button.grid_info()["columnspan"]) == 2
    assert int(frame.add_button.grid_info()["column"]) == 0
