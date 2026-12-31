"""Taxes tab presentation. Complete simulations verify the amounts in tests/feature_tests/test_simulation_summary.py."""

import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace

import numpy as np
import pytest

from src.warpsimlab.outputDialogs.summaryDialog import summaryTaxes
from src.warpsimlab.outputDialogs.summaryDialog.summaryDialog import SummaryDialog
from tests.summary_dialog_helpers import RecordingWidget, build_tab, dollars, grid_rows, grid_texts, headers, make_dialog, notes


# Displayed rows and the results they add together. No two results share an amount in any year.
SOURCES = {
    "Taxable Wages": ("wages",), "Taxable Social Security": ("taxable_social_security",), "Pensions and Annuities": ("pensions", "annuities"),
    "Taxable RMDs": ("taxable_rmd_husband", "taxable_rmd_wife"), "Other Tax-Deferred Withdrawals": ("pre_tax_withdrawals",),
    "Roth Conversions": ("roth_conversions",), "Interest Income": ("bond_interest", "cash_interest"),
    "Qualified Equity Distributions": ("qualified_equity_distributions",),
    "Other Taxable Income": ("taxable_special_income", "hsa_taxable_withdrawals")}
OBLIGATIONS = {
    "Federal Ordinary Income Tax": ("federal_ordinary_tax",), "Federal Qualified Distribution Tax": ("federal_qualified_dividend_tax",),
    "State Income Tax": ("state_income_tax",), "Payroll Taxes": ("payroll_tax",)}
ROWS = [*SOURCES, "Federal AGI", *OBLIGATIONS, "Total Taxes", "Federal Marginal Tax Rate"]


@pytest.fixture
def results():
    years = np.arange(2026, 2037)
    values = {}
    for number, name in enumerate(name for names in [*SOURCES.values(), *OBLIGATIONS.values()] for name in names):
        # Binary digits make every sum of two different results distinct.
        values[name] = 2.0 ** number + 100_000.0 * np.arange(len(years))
    values["federal_agi"] = sum(values[name] for names in SOURCES.values() for name in names)
    values["taxes"] = sum(values[name] for names in OBLIGATIONS.values() for name in names)
    rates = np.array([0, .10, .12, .22, .24, .32, .35, .37, 0, .10, .12])
    return dict(values, year=years, tax_bracket=rates, terminal_year=-1, husband_alive=np.ones(11, dtype=bool), wife_alive=np.zeros(11, dtype=bool))


@pytest.fixture
def taxes_tab(monkeypatch, results):
    def build(federal=True, **overrides):
        config = SimpleNamespace(second_person_enabled=False, calculate_income_taxes=federal)
        person = SimpleNamespace(age=60, retire_age=65)
        return build_tab(monkeypatch, summaryTaxes.build_taxes_tab, make_dialog(dict(results, **overrides), person, person, config))

    return build


def test_rows_appear_in_the_approved_order_with_totals_emphasized(taxes_tab):
    tab = taxes_tab()
    rows = grid_rows(tab)
    assert list(rows) == ROWS
    labels = {cell.options["text"]: cell for cell in tab.children if cell.placement["column"] == 0 and "text" in cell.options}
    for label, cells in rows.items():
        font = "body"
        if label in ("Federal AGI", "Total Taxes"):
            font = "bold"
        assert {cell.options["font"] for cell in [labels[label], *cells]} == {font}, label
    # Separators follow both totals.
    separators = [cell.placement["row"] for cell in tab.children if "orient" in cell.options]
    assert separators == [labels["Federal AGI"].placement["row"] + 1, labels["Total Taxes"].placement["row"] + 1]


def test_every_row_shows_its_own_results_in_the_displayed_years(taxes_tab, results):
    tab = taxes_tab()
    texts = grid_texts(tab)
    assert headers(tab) == ["Start Simulation (2027)", "Year Before Retirement (2030)", "Year After Retirement (2032)", "End Simulation (2036)"]
    rows = dict(SOURCES, **OBLIGATIONS, **{"Federal AGI": ("federal_agi",), "Total Taxes": ("taxes",)})
    for label, names in rows.items():
        expected = [f"${int(sum(results[name][index] for name in names)):,}" for index in (1, 4, 6, 10)]
        assert texts[label] == expected, label


def test_sources_add_to_agi_and_obligations_add_to_total_taxes(taxes_tab):
    texts = grid_texts(taxes_tab())
    for column in range(4):
        assert sum(dollars(texts[label][column]) for label in SOURCES) == dollars(texts["Federal AGI"][column])
        assert sum(dollars(texts[label][column]) for label in OBLIGATIONS) == dollars(texts["Total Taxes"][column])


def test_combined_results_are_rounded_once(taxes_tab, results):
    halves = np.full(11, 100.4)
    texts = grid_texts(taxes_tab(pensions=halves, annuities=halves))
    assert texts["Pensions and Annuities"] == ["$201"] * 4


def test_state_credit_is_shown_as_a_negative_tax(taxes_tab):
    assert grid_texts(taxes_tab(state_income_tax=np.full(11, -1234.4)))["State Income Tax"] == ["$-1,234"] * 4


@pytest.mark.parametrize("amount, text", [(-.4, "$0"), (-.6, "$-1")])
def test_small_negative_tax_is_not_negative_zero(taxes_tab, amount, text):
    assert grid_texts(taxes_tab(state_income_tax=np.full(11, amount)))["State Income Tax"] == [text] * 4


@pytest.mark.parametrize("rate, text", [(0, "0%"), (.10, "10%"), (.12, "12%"), (.22, "22%"), (.24, "24%"), (.32, "32%"), (.35, "35%"), (.37, "37%")])
def test_marginal_rate_is_a_whole_percentage(taxes_tab, rate, text):
    assert grid_texts(taxes_tab(tax_bracket=np.full(11, rate)))["Federal Marginal Tax Rate"] == [text] * 4


def test_marginal_rate_does_not_apply_without_federal_taxes(taxes_tab, results):
    texts = grid_texts(taxes_tab(federal=False))
    assert texts["Federal Marginal Tax Rate"] == ["N/A"] * 4
    # State and payroll taxes still have amounts.
    assert dollars(texts["State Income Tax"][0]) == results["state_income_tax"][1]


def test_medicare_is_not_an_income_tax(taxes_tab):
    # The results given to the tab contain no Medicare, IRMAA or MAGI amounts, so any use would fail.
    tab = taxes_tab()
    text = " ".join(cell.options.get("text", "") for cell in tab.children)
    for term in ("Medicare", "IRMAA", "MAGI"):
        assert term not in text


def test_explanation_defines_agi_and_other_taxable_income(taxes_tab):
    assert notes(taxes_tab()).splitlines() == [
        "Federal Adjusted Gross Income (AGI) includes taxable income before applicable deductions.",
        "Other Taxable Income includes taxable special income and taxable HSA withdrawals.",
        "See the Tax Report for detailed federal and state tax calculations."]


def test_explanation_wraps_to_the_width_of_the_tab(taxes_tab):
    note = next(cell for cell in taxes_tab().children if "justify" in cell.options)
    wrap = note.bindings["<Configure>"]
    wrap(SimpleNamespace(width=1))
    assert "wraplength" not in note.options
    wrap(SimpleNamespace(width=700))
    assert note.options["wraplength"] == 694


def test_no_operating_years_shows_labels_without_amounts(taxes_tab):
    tab = taxes_tab(year=np.array([2026]), terminal_year=2026)
    assert headers(tab) == ["No Operating Years"]
    assert grid_texts(tab) == {label: [] for label in ROWS}


def test_tab_is_added_to_the_notebook(monkeypatch, results):
    person = SimpleNamespace(age=60, retire_age=65)
    dialog = make_dialog(results, person, person, SimpleNamespace(second_person_enabled=False, calculate_income_taxes=True))
    notebook = RecordingWidget()
    tab = build_tab(monkeypatch, lambda dialog, _: summaryTaxes.build_taxes_tab(dialog, notebook), dialog)
    assert notebook.tabs == {"Taxes": tab}


def test_taxes_tab_builds_with_tk(results):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk not available")
    try:
        root.withdraw()
        person = SimpleNamespace(age=60, retire_age=65)
        dialog = SimpleNamespace(
            results=results, sim_config=SimpleNamespace(calculate_income_taxes=True), _get_display_indices=lambda: [1, 4, 6, 10],
            _report_header_font=("Arial", 14, "bold"), _report_body_font=("Courier New", 12), _report_body_bold_font=("Courier New", 12, "bold"),
            year_headings={1: "First", 4: "Second", 6: "Third", 10: "Fourth"}, last_operating_index=10, husband=person)
        dialog._add_year_headers = SummaryDialog._add_year_headers.__get__(dialog)
        notebook = ttk.Notebook(root)
        tab = summaryTaxes.build_taxes_tab(dialog, notebook)
        assert notebook.tab(notebook.tabs()[0], "text") == "Taxes"
        # Every row has a label and four years, beside five headings and the note.
        assert sum(isinstance(child, ttk.Label) for child in tab.winfo_children()) == len(ROWS) * 5 + 5 + 1
    finally:
        root.destroy()
