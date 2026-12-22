# tests/module_tests/gui/test_gui_roth.py

from __future__ import annotations

from copy import deepcopy
import tkinter as tk
from tkinter import ttk

import pytest


@pytest.fixture
def tk_root():
    try:
        root = tk.Tk()
    except tk.TclError as e:
        pytest.skip(f"Tk not available: {e}")

    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def patched_module(monkeypatch):
    from src.warpsimlab.gui import gui_roth as mod

    class DummyTooltip:
        def __init__(self, *args, **kwargs):
            pass

    monkeypatch.setattr(mod, "Tooltip", DummyTooltip, raising=True)
    return mod


def _make_flow(**overrides):
    flow = {
        "owner": "husband",
        "type": "roth_ira_contribution",
        "name": "Test Roth",
        "amount": 1000.0,
        "start_age": 40,
        "end_age": 70,
        "enabled": True,
        "inflation_adjustment_pct": 0.0,
    }
    flow.update(overrides)
    return flow


def _make_frame(tk_root, patched_module, monkeypatch, flow=None, second_person_enabled=True):
    mod = patched_module
    flows = [_make_flow() if flow is None else flow]

    frame = mod.RothEditFrame(
        tk_root,
        roth_flows=flows,
        second_person_enabled=second_person_enabled,
    )
    frame.pack()

    monkeypatch.setattr(frame, "after_idle", lambda fn: fn(), raising=True)

    shown_errors = []
    monkeypatch.setattr(
        mod.messagebox,
        "showerror",
        lambda *args, **kwargs: shown_errors.append((args, kwargs)),
    )

    return frame, flows, shown_errors


def test_initial_flow_values_loaded(tk_root, patched_module):
    flow = _make_flow()
    frame = patched_module.RothEditFrame(tk_root, roth_flows=[flow])
    frame.pack()

    item = frame.row_vars[0]

    assert item["vars"]["owner"].get() == "You"
    assert flow["owner"] == "husband"
    assert item["vars"]["type"].get() == frame.TYPE_LABELS["roth_ira_contribution"]
    assert item["vars"]["name"].get() == "Test Roth"
    assert item["vars"]["amount"].get() == "1,000"
    assert item["vars"]["start_age"].get() == "40"
    assert item["vars"]["end_age"].get() == "70"
    assert item["vars"]["enabled"].get() is True
    assert item["vars"]["inflation_adjustment_pct"].get() == "0.0"


def test_canonical_roth_types_are_preserved(tk_root, patched_module):
    flows = [
        _make_flow(type="roth_ira_contribution"),
        _make_flow(type="roth_workplace_contribution"),
        _make_flow(type="roth_conversion"),
    ]

    frame = patched_module.RothEditFrame(tk_root, roth_flows=flows)
    frame.pack()

    assert [flow["type"] for flow in flows] == [
        "roth_ira_contribution",
        "roth_workplace_contribution",
        "roth_conversion",
    ]


def test_type_combobox_updates_to_canonical_value(tk_root, patched_module):
    flow = _make_flow()
    frame = patched_module.RothEditFrame(tk_root, roth_flows=[flow])
    frame.pack()

    type_var = frame.row_vars[0]["vars"]["type"]
    type_var.set(frame.TYPE_LABELS["roth_conversion"])

    assert flow["type"] == "roth_conversion"


def test_owner_values_respect_second_person_state(tk_root, patched_module):
    frame_single = patched_module.RothEditFrame(
        tk_root,
        roth_flows=[_make_flow()],
        second_person_enabled=False,
    )
    frame_single.pack()

    assert frame_single._owner_values() == ["husband"]

    frame_couple = patched_module.RothEditFrame(
        tk_root,
        roth_flows=[_make_flow()],
        second_person_enabled=True,
    )
    frame_couple.pack()

    assert frame_couple._owner_values() == ["husband", "wife"]


def test_amount_zero_is_accepted(tk_root, patched_module, monkeypatch):
    flow = _make_flow()
    frame, _, shown_errors = _make_frame(tk_root, patched_module, monkeypatch, flow)
    amount_var = frame.row_vars[0]["vars"]["amount"]

    assert frame._validate_float_field("0", flow, "amount", amount_var, 0.0, allow_negative=False) is True

    assert flow["amount"] == pytest.approx(0.0)
    assert amount_var.get() == "0"
    assert shown_errors == []


def test_negative_amount_is_rejected_without_changing_flow(tk_root, patched_module, monkeypatch):
    flow = _make_flow(amount=1000.0)
    frame, _, shown_errors = _make_frame(tk_root, patched_module, monkeypatch, flow)
    amount_var = frame.row_vars[0]["vars"]["amount"]

    assert frame._validate_float_field("-1", flow, "amount", amount_var, 0.0, allow_negative=False) is True

    assert flow["amount"] == pytest.approx(1000.0)
    assert amount_var.get() == "1,000"
    assert len(shown_errors) == 1
    assert shown_errors[0][0][0] == "Invalid Input"


@pytest.mark.parametrize("bad_value", ["NaN", "inf", "-inf"])
def test_amount_rejects_nonfinite_values(tk_root, patched_module, monkeypatch, bad_value):
    flow = _make_flow(amount=1000.0)
    frame, _, shown_errors = _make_frame(tk_root, patched_module, monkeypatch, flow)
    amount_var = frame.row_vars[0]["vars"]["amount"]

    assert frame._validate_float_field(
        bad_value,
        flow,
        "amount",
        amount_var,
        0.0,
        allow_negative=False,
    ) is True

    assert flow["amount"] == pytest.approx(1000.0)
    assert amount_var.get() == "1,000"
    assert len(shown_errors) == 1


def test_age_150_is_accepted(tk_root, patched_module, monkeypatch):
    flow = _make_flow(start_age=40, end_age=150)
    frame, _, shown_errors = _make_frame(tk_root, patched_module, monkeypatch, flow)
    end_age_var = frame.row_vars[0]["vars"]["end_age"]

    assert frame._validate_int_field("150", flow, "end_age", end_age_var, 120) is True

    assert flow["end_age"] == 150
    assert end_age_var.get() == "150"
    assert shown_errors == []


def test_negative_age_is_rejected(tk_root, patched_module, monkeypatch):
    flow = _make_flow(start_age=40, end_age=70)
    frame, _, shown_errors = _make_frame(tk_root, patched_module, monkeypatch, flow)
    start_age_var = frame.row_vars[0]["vars"]["start_age"]

    assert frame._validate_int_field("-1", flow, "start_age", start_age_var, 0) is True

    assert flow["start_age"] == 40
    assert flow["end_age"] == 70
    assert start_age_var.get() == "40"
    assert len(shown_errors) == 1


def test_end_age_before_start_age_is_rejected(tk_root, patched_module, monkeypatch):
    flow = _make_flow(start_age=40, end_age=70)
    frame, _, shown_errors = _make_frame(tk_root, patched_module, monkeypatch, flow)
    end_age_var = frame.row_vars[0]["vars"]["end_age"]

    assert frame._validate_int_field("39", flow, "end_age", end_age_var, 120) is True

    assert flow["start_age"] == 40
    assert flow["end_age"] == 70
    assert end_age_var.get() == "70"
    assert len(shown_errors) == 1
    assert shown_errors[0][0][0] == "Invalid Input"


def test_start_age_after_end_age_is_rejected(tk_root, patched_module, monkeypatch):
    flow = _make_flow(start_age=40, end_age=70)
    frame, _, shown_errors = _make_frame(tk_root, patched_module, monkeypatch, flow)
    start_age_var = frame.row_vars[0]["vars"]["start_age"]

    assert frame._validate_int_field("71", flow, "start_age", start_age_var, 0) is True

    assert flow["start_age"] == 40
    assert flow["end_age"] == 70
    assert start_age_var.get() == "40"
    assert len(shown_errors) == 1


def test_equal_start_and_end_age_is_accepted(tk_root, patched_module, monkeypatch):
    flow = _make_flow(start_age=40, end_age=70)
    frame, _, shown_errors = _make_frame(tk_root, patched_module, monkeypatch, flow)
    end_age_var = frame.row_vars[0]["vars"]["end_age"]

    assert frame._validate_int_field("40", flow, "end_age", end_age_var, 120) is True

    assert flow["start_age"] == 40
    assert flow["end_age"] == 40
    assert shown_errors == []


def test_inflation_adjustment_allows_negative_value(tk_root, patched_module, monkeypatch):
    flow = _make_flow(inflation_adjustment_pct=0.0)
    frame, _, shown_errors = _make_frame(tk_root, patched_module, monkeypatch, flow)
    inflation_var = frame.row_vars[0]["vars"]["inflation_adjustment_pct"]

    assert frame._validate_float_field(
        "-25",
        flow,
        "inflation_adjustment_pct",
        inflation_var,
        0.0,
        allow_negative=True,
    ) is True

    assert flow["inflation_adjustment_pct"] == pytest.approx(-25.0)
    assert inflation_var.get() == "-25.0"
    assert shown_errors == []


@pytest.mark.parametrize("bad_value", ["NaN", "inf", "-inf"])
def test_inflation_adjustment_rejects_nonfinite_values(
    tk_root,
    patched_module,
    monkeypatch,
    bad_value,
):
    flow = _make_flow(inflation_adjustment_pct=10.0)
    frame, _, shown_errors = _make_frame(tk_root, patched_module, monkeypatch, flow)
    inflation_var = frame.row_vars[0]["vars"]["inflation_adjustment_pct"]

    assert frame._validate_float_field(
        bad_value,
        flow,
        "inflation_adjustment_pct",
        inflation_var,
        0.0,
        allow_negative=True,
    ) is True

    assert flow["inflation_adjustment_pct"] == pytest.approx(10.0)
    assert inflation_var.get() == "10.0"
    assert len(shown_errors) == 1


def test_add_new_flow_uses_expected_defaults(tk_root, patched_module):
    flows = []
    frame = patched_module.RothEditFrame(tk_root, roth_flows=flows)
    frame.pack()

    frame._add_new_flow()

    assert len(flows) == 1
    assert flows[0] == {
        "owner": "husband",
        "type": "roth_ira_contribution",
        "name": "",
        "amount": 0.0,
        "start_age": 0,
        "end_age": 120,
        "enabled": True,
        "inflation_adjustment_pct": 0.0,
    }


def test_delete_flow_removes_flow(tk_root, patched_module):
    flow = _make_flow()
    flows = [flow]

    frame = patched_module.RothEditFrame(tk_root, roth_flows=flows)
    frame.pack()

    frame._delete_flow(flow)

    assert flows == []
    assert frame.row_vars == []

def _owned_flows():
    return [
        _make_flow(owner="husband", type="roth_conversion", name="Conversion", amount=35000.0, start_age=69, end_age=70),
        _make_flow(owner="wife", type="roth_ira_contribution", name="Spouse IRA", amount=7000.0, start_age=55, end_age=60),
    ]


def _displayed_flow_owners(frame):
    displayed = []
    for item in frame.row_vars:
        displayed.append((item["flow"]["name"], item["vars"]["owner"].get()))
    return displayed


def _stored_flow_owners(flows):
    stored = []
    for flow in flows:
        stored.append((flow["name"], flow["owner"]))
    return stored


def test_couple_roth_editor_displays_each_owner_without_changing_data(tk_root, patched_module):
    flows = _owned_flows()
    before = deepcopy(flows)
    frame = patched_module.RothEditFrame(tk_root, roth_flows=flows, second_person_enabled=True)
    frame.pack()
    assert tuple(frame.row_vars[0]["widgets"][0].cget("values")) == ("You", "Spouse")
    assert _displayed_flow_owners(frame) == [("Conversion", "You"), ("Spouse IRA", "Spouse")]
    assert flows == before


def test_roth_owner_selection_stores_internal_keys_in_both_directions(tk_root, patched_module):
    flows = _owned_flows()
    frame = patched_module.RothEditFrame(tk_root, roth_flows=flows, second_person_enabled=True)
    frame.pack()
    frame.row_vars[0]["vars"]["owner"].set("Spouse")
    frame.row_vars[1]["vars"]["owner"].set("You")
    assert _stored_flow_owners(flows) == [("Conversion", "wife"), ("Spouse IRA", "husband")]
    frame.row_vars[0]["vars"]["owner"].set("You")
    assert _stored_flow_owners(flows) == [("Conversion", "husband"), ("Spouse IRA", "husband")]
    # The owner translation is independent of the existing flow-type translation.
    assert flows[0]["type"] == "roth_conversion"
    assert flows[1]["type"] == "roth_ira_contribution"
    assert flows[0]["amount"] == 35000.0 and flows[1]["amount"] == 7000.0


def test_roth_unsupported_owner_text_is_never_stored(tk_root, patched_module):
    flows = _owned_flows()
    frame = patched_module.RothEditFrame(tk_root, roth_flows=flows, second_person_enabled=True)
    frame.pack()
    reported = []
    tk_root.report_callback_exception = lambda *args: reported.append(args[1])
    for text in ("Husband", "wife", "Spouse's"):
        frame.row_vars[1]["vars"]["owner"].set(text)
        assert flows[1]["owner"] == "wife"
    assert len(reported) == 3
    for exc in reported:
        assert isinstance(exc, ValueError)


def test_single_person_roth_editor_offers_only_you_and_keeps_normalization(tk_root, patched_module):
    flows = [_make_flow(owner="wife", name="Spouse IRA", amount=7000.0)]
    frame = patched_module.RothEditFrame(tk_root, roth_flows=flows, second_person_enabled=False)
    frame.pack()
    assert flows[0]["owner"] == "husband"
    assert tuple(frame.row_vars[0]["widgets"][0].cget("values")) == ("You",)
    assert frame.row_vars[0]["vars"]["owner"].get() == "You"
    assert frame._owner_values() == ["husband"]


def test_new_roth_flow_defaults_to_primary_person(tk_root, patched_module):
    flows = []
    frame = patched_module.RothEditFrame(tk_root, roth_flows=flows, second_person_enabled=True)
    frame.pack()
    frame._add_new_flow()
    assert flows[0]["owner"] == "husband"
    assert frame.row_vars[0]["vars"]["owner"].get() == "You"


def test_roth_delete_and_rebuild_keep_owner_associations(tk_root, patched_module):
    flows = [_make_flow(owner="husband", name="First")] + _owned_flows()
    frame = patched_module.RothEditFrame(tk_root, roth_flows=flows, second_person_enabled=True)
    frame.pack()
    frame._delete_flow(flows[0])
    assert _displayed_flow_owners(frame) == [("Conversion", "You"), ("Spouse IRA", "Spouse")]
    frame.row_vars[0]["vars"]["owner"].set("Spouse")
    assert _stored_flow_owners(flows) == [("Conversion", "wife"), ("Spouse IRA", "wife")]
    frame.destroy()
    rebuilt = patched_module.RothEditFrame(tk_root, roth_flows=flows, second_person_enabled=True)
    rebuilt.pack()
    assert _displayed_flow_owners(rebuilt) == [("Conversion", "Spouse"), ("Spouse IRA", "Spouse")]


def test_add_button_spans_two_columns_after_rebuild(tk_root, patched_module):
    frame = patched_module.RothEditFrame(tk_root, roth_flows=[_make_flow()], second_person_enabled=True)
    assert int(frame.add_button.grid_info()["columnspan"]) == 2
    frame._add_new_flow()
    assert int(frame.add_button.grid_info()["columnspan"]) == 2
    assert int(frame.add_button.grid_info()["column"]) == 0
