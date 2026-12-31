from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from src.warpsimlab.outputDialogs.summaryDialog.summaryIncome import build_income_tab
from tests.summary_dialog_helpers import RecordingWidget, build_tab, dollars, grid_rows, grid_texts, headers, make_dialog, notes


@pytest.fixture
def results():
    def values(*items):
        return np.array(items, dtype=float)

    return {
        "year": np.array([2025, 2026, 2027, 2028, 2029]),
        "terminal_year": -1,
        "husband_alive": np.ones(5, dtype=bool),
        "wife_alive": np.zeros(5, dtype=bool),
        "wages": values(0, 80000, 70000, 0, 0),
        "employee_401k_contributions": values(0, 10000, 9000, 0, 0),
        "hsa_employee_contributions": values(0, 2000, 1800, 0, 0),
        "social_security": values(0, 0, 0, 30000, 30000),
        "pensions": values(0, 0, 0, 12000, 12000),
        "annuities": values(0, 0, 0, 6000, 6000),
        "special_income": values(0, 1000, 2000, 3000, 4000),
    }


@pytest.fixture
def income_tab(monkeypatch, results):
    # Retired throughout, so four operating years are all displayed.
    person = SimpleNamespace(age=70, retire_age=60)
    return build_tab(monkeypatch, build_income_tab, make_dialog(results, person, person, SimpleNamespace(second_person_enabled=False)))


def test_income_tab_is_added_to_the_notebook(monkeypatch, results):
    person = SimpleNamespace(age=70, retire_age=60)
    notebook = RecordingWidget()
    dialog = make_dialog(results, person, person, SimpleNamespace(second_person_enabled=False))
    tab = build_tab(monkeypatch, lambda dialog, _: build_income_tab(dialog, notebook), dialog)
    assert notebook.tabs == {"Income": tab}


def test_income_tab_shows_only_external_household_income(income_tab):
    # The fixture holds no RMD, withdrawal or investment income results, so using one would fail.
    assert headers(income_tab) == ["Start Simulation (2026)", "Simulation Year 2 (2027)", "Simulation Year 3 (2028)", "End Simulation (2029)"]
    assert grid_texts(income_tab) == {
        "Gross Wages": ["$92,000", "$80,800", "$0", "$0"],
        "Social Security": ["$0", "$0", "$30,000", "$30,000"],
        "Pensions and Annuities": ["$0", "$0", "$18,000", "$18,000"],
        "Special Income": ["$1,000", "$2,000", "$3,000", "$4,000"],
        "Gross Household Income": ["$93,000", "$82,800", "$51,000", "$52,000"],
    }


def test_income_rows_add_to_the_emphasized_total(income_tab):
    rows = grid_rows(income_tab)
    for column in range(4):
        amounts = [dollars(cells[column].options["text"]) for label, cells in rows.items() if label != "Gross Household Income"]
        assert sum(amounts) == dollars(rows["Gross Household Income"][column].options["text"])
    assert {cell.options["font"] for cell in rows["Gross Household Income"]} == {"bold"}
    assert {cell.options["font"] for cell in rows["Gross Wages"]} == {"body"}


def test_income_note_explains_what_is_excluded(income_tab):
    assert notes(income_tab).splitlines() == [
        "Gross Household Income includes income from outside your investment portfolio, before taxes.",
        "Withdrawals, including RMDs, transfer money from your portfolio to your household.",
        "Reinvested interest and equity distributions remain in the portfolio."]


def test_small_negative_income_is_not_negative_zero(monkeypatch, results):
    for name in ("wages", "employee_401k_contributions", "hsa_employee_contributions", "social_security", "pensions", "annuities"):
        results[name] = np.zeros(5)
    results["special_income"] = np.array([0, -.4, -.5, -.6, -1234.4])
    person = SimpleNamespace(age=70, retire_age=60)
    dialog = make_dialog(results, person, person, SimpleNamespace(second_person_enabled=False))
    rows = grid_texts(build_tab(monkeypatch, build_income_tab, dialog))
    assert rows["Special Income"] == rows["Gross Household Income"] == ["$0", "$0", "$-1", "$-1,234"]
