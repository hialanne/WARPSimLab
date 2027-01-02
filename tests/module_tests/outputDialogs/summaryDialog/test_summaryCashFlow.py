from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from src.warpsimlab.outputDialogs.summaryDialog.summaryCashFlow import build_cash_flow_tab
from tests.summary_dialog_helpers import RecordingWidget, build_tab, grid_rows, grid_texts, headers, make_dialog, notes


def _results(years, **amounts):
    """Unlisted results are zero. Listed amounts start in simulation year 1."""
    names = ("wages", "social_security", "special_income", "pensions", "annuities", "employee_401k_contributions", "hsa_employee_contributions",
             "rmd", "taxes", "roth_ira_contributions", "roth_workplace_contributions", "medicare_cost", "irmaa", "expenses", "net_cash_flow",
             "hsa_qualified_withdrawals", "cash_flow_shortfall", "funding_gap", "qcd_husband", "qcd_wife", "scheduled_withdrawal", "withdrawal",
             "tax_funding_withdrawal", "reinvested_rmd")
    results = {name: np.zeros(years + 1) for name in names}
    for name, values in amounts.items():
        assert name in results
        results[name][1:] = values
    alive = np.ones(years + 1, dtype=bool)
    return dict(results, year=2026 + np.arange(years + 1), terminal_year=-1, husband_alive=alive, wife_alive=~alive)


@pytest.fixture
def expense_tab(monkeypatch):
    """Two working years with a surplus, a funded deficit, and a deficit that exhausts the available assets."""
    results = _results(
        4, wages=[80_000, 70_000, 0, 0], special_income=[1_000, 0, 0, 0], social_security=[0, 0, 30_000, 30_000], pensions=[0, 0, 12_000, 12_000],
        annuities=[0, 0, 6_000, 6_000], employee_401k_contributions=[10_000, 9_000, 0, 0], hsa_employee_contributions=[2_000, 1_800, 0, 0],
        rmd=[0, 0, 0, 5_000], taxes=[15_000, 14_000, 8_000, 7_000], roth_ira_contributions=[3_000, 0, 0, 0],
        roth_workplace_contributions=[1_000, 0, 0, 0], medicare_cost=[0, 0, 2_400, 2_500], irmaa=[0, 0, 300, 350],
        expenses=[50_000, 50_000, 50_000, 70_000], net_cash_flow=[12_000, 6_000, -12_700, -26_850],
        hsa_qualified_withdrawals=[0, 0, 1_000, 1_000], cash_flow_shortfall=[0, 0, 11_700, 20_000], funding_gap=[0, 0, 0, 5_850])
    person = SimpleNamespace(age=70, retire_age=60)
    config = SimpleNamespace(second_person_enabled=False, always_use_expense_mode=True, include_realestate=False)
    return build_tab(monkeypatch, build_cash_flow_tab, make_dialog(results, person, person, config))


@pytest.fixture
def withdrawal_tab(monkeypatch):
    """Years 1 and 2 are before retirement in year 3. Year 4 reinvests excess RMD cash and year 5 cannot pay its taxes."""
    def build(retire_age=63, include_realestate=False):
        results = _results(
            5, wages=[80_000, 40_000, 0, 0, 0], social_security=[0, 0, 30_000, 30_000, 30_000], employee_401k_contributions=[10_000, 0, 0, 0, 0],
            hsa_employee_contributions=[2_000, 0, 0, 0, 0], roth_ira_contributions=[3_000, 0, 0, 0, 6_000],
            roth_workplace_contributions=[1_000, 0, 0, 0, 0], taxes=[15_000, 8_000, 0, 10_000, 90_000], expenses=[50_000, 60_000, 0, 0, 0],
            medicare_cost=[0, 0, 0, 2_000, 2_000], irmaa=[0, 0, 0, 500, 500], hsa_qualified_withdrawals=[0, 3_000, 0, 0, 0],
            cash_flow_shortfall=[0, 25_000, 0, 0, 0], scheduled_withdrawal=[0, 0, 40_000, 40_000, 40_000], qcd_husband=[0, 0, 0, 10_000, 0],
            qcd_wife=[0, 0, 0, 5_000, 0], rmd=[0, 0, 0, 45_000, 10_000], withdrawal=[0, 0, 40_000, 0, 30_000],
            tax_funding_withdrawal=[0, 0, 0, 0, 20_000], reinvested_rmd=[0, 0, 0, 20_000, 0],
            net_cash_flow=[11_000, -28_000, 70_000, 42_500, -2_500], funding_gap=[0, 0, 0, 0, 2_500])
        person = SimpleNamespace(age=60, retire_age=retire_age)
        config = SimpleNamespace(second_person_enabled=False, always_use_expense_mode=False, include_realestate=include_realestate)
        return build_tab(monkeypatch, build_cash_flow_tab, make_dialog(results, person, person, config))

    return build


def test_cash_flow_tab_is_added_to_the_notebook(monkeypatch):
    person = SimpleNamespace(age=70, retire_age=60)
    dialog = make_dialog(_results(1), person, person, SimpleNamespace(second_person_enabled=False, always_use_expense_mode=True, include_realestate=False))
    notebook = RecordingWidget()
    tab = build_tab(monkeypatch, lambda dialog, _: build_cash_flow_tab(dialog, notebook), dialog)
    assert notebook.tabs == {"Cash Flow": tab}


def test_expense_mode_explains_every_dollar_from_income_to_the_funding_gap(expense_tab):
    assert grid_texts(expense_tab) == {
        "Gross Household Income": ["$93,000", "$80,800", "$48,000", "$48,000"],
        "Employee 401(k) / IRA Contributions": ["$10,000", "$9,000", "$0", "$0"],
        "Employee HSA Contributions": ["$2,000", "$1,800", "$0", "$0"],
        "RMDs": ["$0", "$0", "$0", "$5,000"],
        "Taxes": ["$15,000", "$14,000", "$8,000", "$7,000"],
        "Net Household Income": ["$66,000", "$56,000", "$40,000", "$46,000"],
        "Roth IRA Contributions": ["$3,000", "$0", "$0", "$0"],
        "Workplace Roth Contributions": ["$1,000", "$0", "$0", "$0"],
        "Medicare": ["$0", "$0", "$2,400", "$2,500"],
        "IRMAA": ["$0", "$0", "$300", "$350"],
        "Household Expenses": ["$50,000", "$50,000", "$50,000", "$70,000"],
        "Net Cash Flow": ["$12,000", "$6,000", "$-12,700", "$-26,850"],
        "HSA Payments": ["$0", "$0", "$1,000", "$1,000"],
        "Cash from Portfolio": ["$0", "$0", "$11,700", "$20,000"],
        "Returned to Savings": ["$12,000", "$6,000", "$0", "$0"],
        "Funding Gap": ["$0", "$0", "$0", "$5,850"],
    }


def test_only_a_positive_funding_gap_is_red(expense_tab, withdrawal_tab):
    for tab, last in ((expense_tab, "$5,850"), (withdrawal_tab(), "$2,500")):
        red = [cell.options["text"] for cells in grid_rows(tab).values() for cell in cells if cell.options.get("foreground") == "red"]
        # The negative Net Cash Flow in the same column is ordinary.
        assert red == [last]


def test_funding_gap_that_rounds_to_zero_is_not_red(monkeypatch):
    person = SimpleNamespace(age=70, retire_age=60)
    results = _results(2, funding_gap=[.4, .6])
    dialog = make_dialog(results, person, person, SimpleNamespace(second_person_enabled=False, always_use_expense_mode=True, include_realestate=False))
    cells = grid_rows(build_tab(monkeypatch, build_cash_flow_tab, dialog))["Funding Gap"]
    assert [(cell.options["text"], cell.options.get("foreground")) for cell in cells] == [("$0", None), ("$1", "red")]


def test_withdrawal_mode_separates_years_before_and_after_retirement(withdrawal_tab):
    tab = withdrawal_tab()
    assert headers(tab) == ["Start Simulation (2027)", "Year Before Retirement (2028)", "Year After Retirement (2030)", "End Simulation (2031)"]
    assert grid_texts(tab) == {
        "Scheduled Withdrawal": ["-", "-", "$40,000", "$40,000"],
        "Qualified Charitable Distributions": ["$0", "$0", "$15,000", "$0"],
        "Gross Household Income": ["$92,000", "$40,000", "$30,000", "$30,000"],
        "RMDs": ["$0", "$0", "$45,000", "$10,000"],
        # The last year combines 30,000 withdrawn, 20,000 to pay taxes and 6,000 contributed to a Roth IRA.
        "Cash from Portfolio": ["$0", "$25,000", "$0", "$56,000"],
        "Employee 401(k) / IRA and HSA": ["$12,000", "$0", "$0", "$0"],
        "Roth Contributions": ["$4,000", "$0", "$0", "$6,000"],
        "Taxes": ["$15,000", "$8,000", "$10,000", "$90,000"],
        "Medicare and IRMAA": ["$0", "$0", "$2,500", "$2,500"],
        "Household Expenses": ["$50,000", "$60,000", "-", "-"],
        "Net Cash Flow Before Retirement": ["$11,000", "$-28,000", "-", "-"],
        "HSA Payments": ["$0", "$3,000", "-", "-"],
        "Returned to Savings": ["$11,000", "$0", "$20,000", "$0"],
        "Available for Spending": ["-", "-", "$42,500", "$0"],
        "Funding Gap": ["$0", "$0", "$0", "$2,500"],
    }


def test_withdrawal_mode_omits_expense_rows_when_every_displayed_year_is_retired(withdrawal_tab):
    rows = grid_texts(withdrawal_tab(retire_age=50))
    for label in ("Household Expenses", "Net Cash Flow Before Retirement", "HSA Payments", "Returned to Savings"):
        assert label not in rows
    # Years 1, 2, 3 and 5 are displayed when there is no retirement to compare.
    assert rows["Reinvested RMDs"] == ["$0", "$0", "$0", "$0"]
    assert "-" not in [text for texts in rows.values() for text in texts]


def test_asset_cash_is_named_for_real_estate_only_when_it_can_be_spent(withdrawal_tab):
    portfolio, assets = (grid_texts(withdrawal_tab(include_realestate=included)) for included in (False, True))
    assert "Cash from Assets" not in portfolio and "Cash from Portfolio" not in assets
    assert assets.pop("Cash from Assets") == portfolio.pop("Cash from Portfolio")
    assert assets == portfolio


def test_cash_flow_note_describes_the_mode(expense_tab, withdrawal_tab):
    assert notes(expense_tab).strip().splitlines() == [
        "Negative Net Cash Flow shows how much the household needs from savings, investments or real estate.",
        "The Funding Gap shows how much remains unpaid after using available assets."]
    assert notes(withdrawal_tab()).strip().splitlines() == [
        "Before retirement, expenses determine asset funding. A dash means the row does not apply.",
        "In retirement, QCDs count toward the schedule. Excess RMD cash returns to savings."]


def test_small_negative_cash_flow_is_not_negative_zero(monkeypatch):
    person = SimpleNamespace(age=70, retire_age=60)
    results = _results(3, net_cash_flow=[-.4, -.6, -1234.4])
    dialog = make_dialog(results, person, person, SimpleNamespace(second_person_enabled=False, always_use_expense_mode=True, include_realestate=False))
    assert grid_texts(build_tab(monkeypatch, build_cash_flow_tab, dialog))["Net Cash Flow"] == ["$0", "$-1", "$-1,234"]
