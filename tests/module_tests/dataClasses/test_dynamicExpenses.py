# test_dynamicExpenses.py

from __future__ import annotations

import pytest

from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses


def test_add_expense_creates_record():
    d = DynamicExpenses()

    d.add_expense(2025, 1000, 2030, "Test expense")

    assert len(d.expenses) == 1

    exp = d.expenses[0]
    assert exp["start_year"] == 2025
    assert exp["end_year"] == 2030
    assert exp["cost"] == 1000
    assert exp["comment"] == "Test expense"


def test_get_expenses_returns_copy():
    d = DynamicExpenses()

    d.add_expense(2025, 1000)

    expenses_copy = d.get_expenses()

    assert expenses_copy == d.expenses
    assert expenses_copy is not d.expenses

    # ensure mutation of returned list does not affect internal list
    expenses_copy[0]["cost"] = 9999
    assert d.expenses[0]["cost"] == 1000


def test_total_expense_for_year_within_range():
    d = DynamicExpenses()

    d.add_expense(2025, 100, 2027)
    d.add_expense(2026, 200, 2028)

    assert d.get_expense_breakdown_for_year(2026)["total"] == 300


def test_total_expense_for_year_before_start():
    d = DynamicExpenses()

    d.add_expense(2025, 100)

    assert d.get_expense_breakdown_for_year(2024)["total"] == 0


def test_total_expense_for_year_open_ended():
    d = DynamicExpenses()

    d.add_expense(2020, 500, None)

    assert d.get_expense_breakdown_for_year(2035)["total"] == 500


def test_total_expense_multiple_rules():
    d = DynamicExpenses()

    d.add_expense(2020, 100)          # open ended
    d.add_expense(2022, 200, 2024)    # bounded
    d.add_expense(2025, 300)          # future

    assert d.get_expense_breakdown_for_year(2023)["total"] == 300


@pytest.mark.parametrize("year,total,eligible", [(2024, 0, 0), (2025, 300, 100), (2026, 300, 100), (2027, 200, 0)])
def test_hsa_breakdown_includes_both_endpoints(year, total, eligible):
    d = DynamicExpenses()
    d.add_expense(2025, 100, 2026, is_hsa_eligible=True)
    d.add_expense(2025, 200)
    assert d.get_expense_breakdown_for_year(year) == {
        "total": total, "hsa_eligible": eligible, "non_hsa": total - eligible}
