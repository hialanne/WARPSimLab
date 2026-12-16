from types import SimpleNamespace

import pytest

from src.warpsimlab.gui.gui_realEstate import RealEstateEditFrame


def _edit(frame, person_key, raw):
    """Type into the person's field, then validate it as focus-out would."""
    var = frame.h_real_estate_var if person_key == "husband" else frame.w_real_estate_var
    var.set(raw)
    return frame._validate_real_estate_on_focusout(var.get(), person_key)


@pytest.mark.parametrize("couple", [False, True])
def test_real_estate_commits_and_totals(tk_root, couple):
    husband = SimpleNamespace(real_estate=100000)
    wife = SimpleNamespace(real_estate=200000) if couple else None
    frame = RealEstateEditFrame(tk_root, husband, wife)
    assert frame.total_real_estate_var.get() == ("300,000" if couple else "100,000")
    _edit(frame, "husband", "125,000")
    if couple:
        _edit(frame, "wife", "0")
    tk_root.update_idletasks()
    assert husband.real_estate == 125000
    assert frame.h_real_estate_var.dirty is False
    assert frame.total_real_estate_var.get() == "125,000"


@pytest.mark.parametrize("raw", ["-1", "nan", "1e3", "", "bad"])
def test_bad_real_estate_preserves_model_and_display(tk_root, validation_errors, raw):
    portfolio = SimpleNamespace(real_estate=1000)
    frame = RealEstateEditFrame(tk_root, portfolio)
    _edit(frame, "husband", raw)
    tk_root.update_idletasks()
    assert portfolio.real_estate == 1000
    assert frame.h_real_estate_var.get() == "1,000"
    assert frame.total_real_estate_var.get() == "1,000"
    assert validation_errors
    assert tk_root._warpsimlab_validation_failed is True


def test_untouched_real_estate_retains_original_precision(tk_root, validation_errors):
    portfolio = SimpleNamespace(real_estate=123456.78)
    frame = RealEstateEditFrame(tk_root, portfolio)

    frame._validate_real_estate_on_focusout(frame.h_real_estate_var.get(), "husband")
    tk_root.update_idletasks()

    assert frame.h_real_estate_var.get() == "123,457"
    assert portfolio.real_estate == 123456.78
    assert validation_errors == []
