from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace

import numpy as np
import pytest

from src.warpsimlab.outputDialogs.summaryDialog.summaryPortfolio import build_portfolio_tab
from tests.summary_dialog_helpers import build_tab, make_dialog, notes, portfolio_sections


def _make_results(include_roth_hsa=True):
    def values(*items):
        return np.array(items, dtype=float)

    results = {
        "year": np.array([2025, 2026, 2027, 2028, 2029, 2030]),
        "terminal_year": -1,
        "husband_alive": np.ones(6, dtype=bool),
        "wife_alive": np.ones(6, dtype=bool),
        "pre_tax_assets": values(100000, 90000, 80000, 70000, 60000, 50000),
        "post_tax_assets": values(50000, 48000, 46000, 44000, 42000, 40000),
        "real_estate": values(200000, 205000, 210000, 215000, 220000, 225000),
        "total_assets": values(365000, 360500, 356000, 351500, 347000, 342500),
        "investment_gains": values(0, 7100, 7200, -7300, 7400, 7500),
        "fund_expenses": values(0, 110, 120, 130, 140, 150),
        "portfolio_deposits": values(0, 2100, 2200, 2300, 2400, 2500),
        "portfolio_withdrawals": values(0, 18590, 18780, 6370, 19160, 19350),
    }

    if include_roth_hsa:
        results["roth_assets"] = values(10000, 12000, 14000, 16000, 18000, 20000)
        results["hsa_assets"] = values(5000, 5500, 6000, 6500, 7000, 7500)

    return results


def _make_dialog(include_roth_hsa=True, second_person_enabled=True, retire_age=62, spouse_retire_age=62, inflation_mode="nominal", **overrides):
    config = SimpleNamespace(second_person_enabled=second_person_enabled, inflation_mode=inflation_mode)
    results = dict(_make_results(include_roth_hsa), **overrides)
    return make_dialog(results, SimpleNamespace(age=60, retire_age=retire_age), SimpleNamespace(age=59, retire_age=spouse_retire_age), config)


@pytest.fixture
def portfolio(monkeypatch):
    def build(**options):
        return build_tab(monkeypatch, build_portfolio_tab, _make_dialog(**options))

    return build


def _years(tab):
    return [(section.title, section.balance_year, section.activity_year) for section in portfolio_sections(tab)]


def test_portfolio_tab_builds_with_tk():
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk not available")
    try:
        root.withdraw()
        notebook = ttk.Notebook(root)
        dialog = _make_dialog()
        fonts = dict(_report_header_font=("Arial", 14, "bold"), _report_body_font=("Courier New", 12), _report_body_bold_font=("Courier New", 12, "bold"))
        tab = build_portfolio_tab(SimpleNamespace(**dict(vars(dialog), **fonts)), notebook)
        assert tab.winfo_exists()
        assert notebook.tab(notebook.tabs()[0], "text") == "Portfolio"
    finally:
        root.destroy()


def test_balances_and_activity_come_from_their_own_years(portfolio):
    # You retire in 2 years and the Spouse in 3, the only year with distinct years on both sides when the last year is 5.
    tab = portfolio()
    assert _years(tab) == [("Start of Simulation", 2025, 2026), ("Retirement", 2028, 2028), ("End of Simulation", 2030, 2030)]
    start, retirement, end = portfolio_sections(tab)
    assert start.rows == {
        "Tax-Deferred Assets": "$100,000", "Taxable Assets": "$50,000", "Roth Assets": "$10,000", "HSA Assets": "$5,000",
        "Total Portfolio": "$165,000", "Real Estate": "$200,000", "Total Assets": "$365,000",
        "Gains/Losses": "$7,100", "Fund Expenses": "$110", "Deposits": "$2,100", "Withdrawals": "$18,590"}
    assert retirement.rows == {
        "Tax-Deferred Assets": "$70,000", "Taxable Assets": "$44,000", "Roth Assets": "$16,000", "HSA Assets": "$6,500",
        "Total Portfolio": "$136,500", "Real Estate": "$215,000", "Total Assets": "$351,500",
        "Gains/Losses": "$-7,300", "Fund Expenses": "$130", "Deposits": "$2,300", "Withdrawals": "$6,370"}
    assert end.rows["Total Portfolio"] == "$117,500" and end.rows["Gains/Losses"] == "$7,500"


def test_single_person_retirement_ignores_the_unused_spouse(portfolio):
    # A counted Spouse would retire after the simulation and leave no retirement to compare.
    assert _years(portfolio(second_person_enabled=False, retire_age=63, spouse_retire_age=90))[1] == ("Retirement", 2028, 2028)
    assert _years(portfolio(retire_age=63, spouse_retire_age=90))[1] == ("Mid-Simulation", 2028, 2028)


def test_deceased_spouse_does_not_delay_retirement(portfolio):
    alive = np.array([True, True, False, False, False, False])
    assert _years(portfolio(retire_age=63, spouse_retire_age=90, wife_alive=alive))[1] == ("Retirement", 2028, 2028)


@pytest.mark.parametrize("retire_age", [50, 61, 62, 64, 65, 90])
def test_middle_column_is_mid_simulation_without_a_retirement_to_compare(portfolio, retire_age):
    tab = portfolio(second_person_enabled=False, retire_age=retire_age)
    assert _years(tab)[1] == ("Mid-Simulation", 2028, 2028)
    assert portfolio_sections(tab)[1].rows["Gains/Losses"] == "$-7,300"
    assert "Retirement begins" not in notes(tab)


def test_final_snapshot_after_death_is_not_another_year_of_activity(portfolio):
    tab = portfolio(second_person_enabled=False, retire_age=50, terminal_year=2030)
    assert _years(tab) == [("Start of Simulation", 2025, 2026), ("Mid-Simulation", 2027, 2027), ("End of Simulation", 2030, 2029)]
    end = portfolio_sections(tab)[2].rows
    assert (end["Tax-Deferred Assets"], end["Gains/Losses"], end["Withdrawals"]) == ("$50,000", "$7,400", "$19,160")


def test_no_operating_years_has_balances_but_no_activity(portfolio):
    results = {name: values[:1] for name, values in _make_results().items() if name != "terminal_year"}
    tab = portfolio(**results, terminal_year=2025)
    assert _years(tab) == [("Start of Simulation", 2025, None), ("Mid-Simulation", 2025, None), ("End of Simulation", 2025, None)]
    for section in portfolio_sections(tab):
        assert section.rows["Total Portfolio"] == "$165,000"
        assert [section.rows[label] for label in ("Gains/Losses", "Fund Expenses", "Deposits", "Withdrawals")] == ["-"] * 4


def test_missing_roth_and_hsa_default_to_zero(portfolio):
    start = portfolio_sections(portfolio(include_roth_hsa=False))[0].rows
    assert (start["Roth Assets"], start["HSA Assets"], start["Total Portfolio"]) == ("$0", "$0", "$150,000")


def test_only_depleted_totals_are_red(portfolio):
    empty = {name: np.array([1000.0] * 5 + [0.0]) for name in ("pre_tax_assets", "post_tax_assets", "roth_assets", "hsa_assets", "total_assets")}
    tab = portfolio(**empty)
    red = [[widget.options["text"].partition(":")[0] for widget in frame.children if widget.options.get("foreground") == "red"]
           for frame in tab.children[:3]]
    assert red == [[], [], ["Total Portfolio", "Total Assets"]]


@pytest.mark.parametrize("mode, basis", [("real", "purchasing power of the simulation's starting year"), ("nominal", "without inflation adjustment")])
def test_note_states_the_value_basis(portfolio, mode, basis):
    assert basis in notes(portfolio(inflation_mode=mode))


@pytest.mark.parametrize("second_person_enabled", [True, False])
def test_portfolio_tab_note_defines_household_retirement(portfolio, second_person_enabled):
    text = notes(portfolio(second_person_enabled=second_person_enabled, retire_age=63))
    assert "Retirement begins when all surviving household members have retired." in text
    assert "husband" not in text.lower()
    assert "wife" not in text.lower()


@pytest.mark.parametrize("amount, text", [(-.4, "$0"), (-.6, "$-1"), (-1234.4, "$-1,234")])
def test_small_negative_amounts_are_not_negative_zero(portfolio, amount, text):
    names = ("pre_tax_assets", "real_estate", "total_assets", "investment_gains", "fund_expenses", "portfolio_deposits", "portfolio_withdrawals")
    others = {name: np.zeros(6) for name in ("post_tax_assets", "roth_assets", "hsa_assets")}
    tab = portfolio(**{name: np.full(6, amount) for name in names}, **others)
    for section in portfolio_sections(tab):
        zero = {label for label, value in section.rows.items() if value != text}
        assert zero <= {"Taxable Assets", "Roth Assets", "HSA Assets"}, section.title
        assert "$-0" not in section.rows.values()
