"""You/Spouse presentation in household editors; internal person keys and values stay unchanged.

Each test uses different values for the two people so that a reversed person association is
detected, not only the presence of the expected labels.
"""

from types import SimpleNamespace
import tkinter as tk
from tkinter import ttk

import pytest

from src.warpsimlab.gui import gui_ageLongevity
from src.warpsimlab.gui import gui_derivedStatistics
from src.warpsimlab.gui import gui_medicareIrmaa
from src.warpsimlab.gui import gui_normalIncome
from src.warpsimlab.gui import gui_portfolioDollars
from src.warpsimlab.gui import gui_portfolioPercentages
from src.warpsimlab.gui import gui_realEstate
from src.warpsimlab.gui import gui_rmdQcd
from src.warpsimlab.gui import gui_tutorial_definitions
from src.warpsimlab.utils.longevity import AVERAGE_SURVIVAL_PROBABILITY, LONGER_LIFE_SURVIVAL_PROBABILITY
from src.warpsimlab.utils.longevity import modeled_death_age_for_survival

OLD_LABELS = ("Husband", "Wife", "Second Person")


def _texts(widget):
    texts = []
    for child in widget.winfo_children():
        if isinstance(child, (ttk.Label, ttk.Checkbutton, ttk.Labelframe, tk.Label)):
            texts.append(str(child.cget("text")))
        texts.extend(_texts(child))
    return texts


def _assert_no_old_labels(texts):
    for text in texts:
        for old in OLD_LABELS:
            assert old not in text, text


def _messages(validation_errors):
    messages = []
    for args in validation_errors:
        messages.append(args[1])
    return messages


def _age_editor(tk_root, couple=True, mode="fixed_years", refresh=None, husband_sex="male", wife_sex="female"):
    persons = {"husband": SimpleNamespace(age=61, sex=husband_sex, modeled_death_age=None),
               "wife": SimpleNamespace(age=54, sex=wife_sex, modeled_death_age=None)}
    settings = {"longevity_mode": mode, "years_to_simulate": 20, "fixed_years_to_simulate": 20}
    return gui_ageLongevity.AgeLongevityEditFrame(tk_root, persons, {"second_person_enabled": couple}, settings,
                                                  refresh_callback=refresh)


def _person_columns(editor):
    """Map each You/Spouse column header to the variables of the entries and selectors beneath it."""
    headers = {}
    bound = {}
    for child in editor.winfo_children():
        info = child.grid_info()
        column = int(info["column"])
        if isinstance(child, ttk.Label) and child.cget("text") in ("You", "Spouse"):
            headers.setdefault(column, child.cget("text"))
        elif isinstance(child, (ttk.Entry, ttk.Combobox)) and column > 0 and child is not editor.years_entry:
            bound.setdefault(column, []).append(str(child.cget("textvariable")))
    return {label: bound.get(column, []) for column, label in headers.items()}


AGE_AND_RMD_NOTE = ("Age is measured at the start of the simulation. RMD starting age (73 or 75) uses an estimated birth year "
                    "and may be incorrect near the 1959/1960 birth year boundary.")
SURVIVOR_NOTE = ("After a spouse dies, manually entered expenses are reduced to 75%. "
                 "Scheduled retirement withdrawals are unchanged.")


def _assert_explanation(texts, survivor):
    """One label explains ages and estimated RMD ages, and the survivor expense reduction only when it can occur."""
    notes = []
    for text in texts:
        if "RMD starting age" in text or "75%" in text:
            notes.append(" ".join(text.split()))
    expected = AGE_AND_RMD_NOTE
    if survivor:
        expected = f"{AGE_AND_RMD_NOTE} {SURVIVOR_NOTE}"
    assert notes == [expected]


def test_age_longevity_couple_labels_use_include_spouse_and_person_columns(tk_root):
    editor = _age_editor(tk_root, couple=True, husband_sex="female", wife_sex="male")
    texts = _texts(editor)
    assert "Include Spouse" in texts
    assert "Age:" in texts and "Sex:" in texts
    assert texts.count("You") == 1 and texts.count("Spouse") == 1
    _assert_explanation(texts, survivor=False)
    _assert_no_old_labels(texts)
    # The age entry and sex selector under each header are bound to that person's own variables.
    columns = _person_columns(editor)
    assert columns["You"] == [str(editor.age_vars["husband"]), str(editor.sex_vars["husband"])]
    assert columns["Spouse"] == [str(editor.age_vars["wife"]), str(editor.sex_vars["wife"])]
    assert editor.age_vars["husband"].get() == "61"
    assert editor.age_vars["wife"].get() == "54"
    assert editor.sex_vars["husband"].get() == "Female"
    assert editor.sex_vars["wife"].get() == "Male"


@pytest.mark.parametrize("mode", ["fixed_years", "average", "longer_life", "custom_death_age"])
def test_sex_is_selectable_for_each_person_in_every_longevity_mode(tk_root, mode):
    editor = _age_editor(tk_root, couple=True, mode=mode)
    selectors = [child for child in editor.winfo_children() if isinstance(child, ttk.Combobox)]
    assert [str(child.cget("textvariable")) for child in selectors] == [str(editor.sex_vars["husband"]),
                                                                        str(editor.sex_vars["wife"])]
    for selector in selectors:
        assert tuple(selector.cget("values")) == ("Male", "Female")
        assert str(selector.cget("state")) == "readonly"


def test_age_longevity_single_person_shows_only_your_column(tk_root):
    editor = _age_editor(tk_root, couple=False)
    texts = _texts(editor)
    assert "Include Spouse" in texts
    assert "Age:" in texts and "Sex:" in texts
    assert "You" in texts
    assert "Spouse" not in texts
    assert list(_person_columns(editor)) == ["You"]
    _assert_explanation(texts, survivor=False)


@pytest.mark.parametrize("couple", [False, True])
@pytest.mark.parametrize("mode", ["fixed_years", "average", "longer_life", "custom_death_age"])
def test_survivor_expense_disclosure_requires_a_spouse_and_a_mortality_horizon(tk_root, monkeypatch, mode, couple):
    tooltips = []
    monkeypatch.setattr(gui_ageLongevity, "Tooltip", lambda widget, text, **kwargs: tooltips.append(text))
    editor = _age_editor(tk_root, couple=couple, mode=mode)
    survivor = couple and mode != "fixed_years"
    _assert_explanation(_texts(editor), survivor)
    # Each spouse's death age entry carries the same disclosure.
    disclosed = [text for text in tooltips if "reduced to 75%" in text]
    assert len(disclosed) == 2 * survivor
    for text in disclosed:
        assert "including medical expenses" in text and "Scheduled retirement withdrawals are unchanged." in text


def test_survivor_expense_disclosure_follows_horizon_and_spouse_changes(tk_root):
    editor = _age_editor(tk_root, couple=True)
    # The application rebuilds this screen when the spouse setting changes.
    editor.refresh_callback = editor._rebuild_fields
    for mode, survivor in (("average", True), ("fixed_years", False), ("custom_death_age", True), ("longer_life", True)):
        editor.longevity_mode_var.set(mode)
        tk_root.update_idletasks()
        _assert_explanation(_texts(editor), survivor)
    editor.second_person_var.set(False)
    _assert_explanation(_texts(editor), survivor=False)
    editor.second_person_var.set(True)
    _assert_explanation(_texts(editor), survivor=True)


def test_include_spouse_checkbox_updates_internal_control_and_rebuilds(tk_root):
    refreshed = []
    editor = _age_editor(tk_root, couple=False, refresh=lambda: refreshed.append(True))
    checkbox = None
    for child in editor.winfo_children():
        if isinstance(child, ttk.Checkbutton) and child.cget("text") == "Include Spouse":
            checkbox = child
    assert checkbox is not None
    checkbox.invoke()
    assert editor.simulation_controls["second_person_enabled"] is True
    assert refreshed == [True]
    editor._rebuild_fields()
    assert "Spouse" in _texts(editor)
    checkbox = None
    for child in editor.winfo_children():
        if isinstance(child, ttk.Checkbutton) and child.cget("text") == "Include Spouse":
            checkbox = child
    checkbox.invoke()
    assert editor.simulation_controls["second_person_enabled"] is False
    assert refreshed == [True, True]


def test_custom_death_age_rows_use_person_columns(tk_root):
    editor = _age_editor(tk_root, couple=True, mode="custom_death_age")
    texts = _texts(editor)
    assert "Modeled Death Ages" in texts and "Death Age:" in texts
    # Household and death-age sections each repeat the person headers.
    assert texts.count("You") == 2 and texts.count("Spouse") == 2
    columns = _person_columns(editor)
    assert columns["You"][-1] == str(editor.death_age_vars["husband"])
    assert columns["Spouse"][-1] == str(editor.death_age_vars["wife"])
    assert editor.death_age_vars["husband"].get() == "81"
    assert editor.death_age_vars["wife"].get() == "74"


@pytest.mark.parametrize("person,label,other", [("husband", "You", "wife"), ("wife", "Spouse", "husband")])
def test_age_validation_messages_name_the_edited_person(tk_root, validation_errors, person, label, other):
    editor = _age_editor(tk_root, couple=True, mode="custom_death_age")
    before = {"husband": (61, 81), "wife": (54, 74)}
    editor._validate_age("200", person)
    editor._validate_death_age("10", person)
    tk_root.update_idletasks()
    messages = _messages(validation_errors)
    assert len(messages) == 2
    assert messages[0].startswith(f"Age & Longevity / {label} / Age: ")
    assert messages[1].startswith(f"Age & Longevity / {label} / Modeled Death Age: ")
    assert "age at simulation start" in messages[1]
    for key in ("husband", "wife"):
        assert (editor.persons[key].age, editor.persons[key].modeled_death_age) == before[key]
    editor._validate_age("50", person)
    tk_root.update_idletasks()
    assert editor.persons[person].age == 50
    assert editor.persons[other].age == before[other][0]


@pytest.mark.parametrize("husband_sex,wife_sex", [("male", "female"), ("female", "male"),
                                                  ("male", "male"), ("female", "female")])
@pytest.mark.parametrize("mode,probability", [("average", AVERAGE_SURVIVAL_PROBABILITY),
                                              ("longer_life", LONGER_LIFE_SURVIVAL_PROBABILITY)])
def test_automatic_longevity_uses_each_persons_sex_not_internal_key(tk_root, mode, probability, husband_sex, wife_sex):
    editor = _age_editor(tk_root, couple=True, mode=mode, husband_sex=husband_sex, wife_sex=wife_sex)
    husband_expected = modeled_death_age_for_survival(61, husband_sex, probability)
    wife_expected = modeled_death_age_for_survival(54, wife_sex, probability)
    assert editor.persons["husband"].modeled_death_age == husband_expected
    assert editor.persons["wife"].modeled_death_age == wife_expected
    assert editor.simulation_settings["years_to_simulate"] == max(husband_expected - 61, wife_expected - 54)
    # Guard that the check can detect a swapped table: the tables differ at these ages.
    other = {"male": "female", "female": "male"}
    assert husband_expected != modeled_death_age_for_survival(61, other[husband_sex], probability)
    assert wife_expected != modeled_death_age_for_survival(54, other[wife_sex], probability)


def _type(var, raw):
    """Write a user edit into a tracked field and return the proposed value for its validator."""
    var.set(raw)
    return raw


class _Person:
    def __init__(self, **values):
        defaults = dict(age=60, income=100000.0, retire_age=65, ss=20000.0, ss_age=67, pension=0.0, pension_age=65,
                        annuity=0.0, annuity_age=65, annual_401k_contribution=0.0, annual_employer_match=0.0,
                        annual_hsa_contribution=0.0, annual_hsa_employer_contribution=0.0,
                        pension_inflation_adjustment_pct=0.0, medicare_start_age=65, medicare_annual_cost=0.0)
        defaults.update(values)
        for name, value in defaults.items():
            setattr(self, name, value)


@pytest.mark.parametrize("person,label", [("husband", "You"), ("wife", "Spouse")])
def test_normal_income_validation_message_names_the_edited_person(tk_root, validation_errors, monkeypatch, person, label):
    monkeypatch.setattr(gui_normalIncome, "Tooltip", lambda *args, **kwargs: None)
    persons = {"husband": _Person(income=120000.0), "wife": _Person(income=75000.0)}
    frame = gui_normalIncome.NormalIncomeEditFrame(tk_root, persons, mode="Advanced")
    frame._validate_person_field_on_focusout(_type(frame.vars[person]["income"], "bad"), person, "income")
    tk_root.update_idletasks()
    assert _messages(validation_errors)[0].startswith(f"Normal Income / {label} / Income: ")
    assert persons["husband"].income == 120000.0
    assert persons["wife"].income == 75000.0
    frame._validate_person_field_on_focusout(_type(frame.vars[person]["income"], "80,000"), person, "income")
    tk_root.update_idletasks()
    assert persons[person].income == 80000.0
    assert frame.vars["husband"]["income"].get() == ("80,000" if person == "husband" else "120,000")
    assert frame.vars["wife"]["income"].get() == ("80,000" if person == "wife" else "75,000")


def test_medicare_headers_and_validation_messages_follow_the_person(tk_root, validation_errors):
    persons = {"husband": _Person(age=64, medicare_start_age=65, medicare_annual_cost=3000.0),
               "wife": _Person(age=59, medicare_start_age=66, medicare_annual_cost=4500.0)}
    frame = gui_medicareIrmaa.MedicareIrmaaEditFrame(tk_root, persons, {"irmaa_enabled": False},
                                                     {"two_years_prior": None, "one_year_prior": None})
    texts = _texts(frame)
    assert texts.count("You") == 1
    assert texts.count("Spouse") == 1
    _assert_no_old_labels(texts)
    assert frame.vars["husband"]["medicare_start_age"].get() == "65"
    assert frame.vars["wife"]["medicare_start_age"].get() == "66"
    frame._validate_person_field(_type(frame.vars["wife"]["medicare_annual_cost"], "-1"), "wife", "medicare_annual_cost")
    frame._validate_person_field(_type(frame.vars["husband"]["medicare_start_age"], "121"), "husband", "medicare_start_age")
    tk_root.update_idletasks()
    messages = _messages(validation_errors)
    assert messages[0].startswith("Medicare & IRMAA / Spouse / Annual Medicare Cost: ")
    assert messages[1].startswith("Medicare & IRMAA / You / Medicare Start Age: ")
    assert persons["wife"].medicare_annual_cost == 4500.0
    assert persons["husband"].medicare_start_age == 65


def _portfolio(scenario_builders, **values):
    return scenario_builders.Portfolio(**values)


@pytest.mark.parametrize("mode,headers", [("Basic", 1), ("Advanced", 5)])
@pytest.mark.parametrize("couple", [False, True])
def test_portfolio_dollar_headers_follow_household(tk_root, monkeypatch, scenario_builders, couple, mode, headers):
    # Advanced mode repeats each person's column header in every account section and in the totals footer.
    monkeypatch.setattr(gui_portfolioDollars, "Tooltip", lambda *args, **kwargs: None)
    wife = _portfolio(scenario_builders, equity_pre=2000.0) if couple else None
    frame = gui_portfolioDollars.PortfolioDollarsEditFrame(tk_root, _portfolio(scenario_builders, equity_pre=1000.0),
                                                           wife, mode=mode)
    texts = _texts(frame)
    assert texts.count("You") == headers
    assert texts.count("Spouse") == (headers if couple else 0)
    _assert_no_old_labels(texts)


@pytest.mark.parametrize("person,label", [("husband", "You"), ("wife", "Spouse")])
def test_portfolio_dollar_validation_message_names_the_edited_person(tk_root, validation_errors, monkeypatch, scenario_builders, person, label):
    monkeypatch.setattr(gui_portfolioDollars, "Tooltip", lambda *args, **kwargs: None)
    husband = _portfolio(scenario_builders, equity_pre=1000.0)
    wife = _portfolio(scenario_builders, equity_pre=2000.0)
    frame = gui_portfolioDollars.PortfolioDollarsEditFrame(tk_root, husband, wife, mode="Advanced")
    vars_dict = frame.h_vars if person == "husband" else frame.w_vars
    frame._validate_portfolio_field_on_focusout(_type(vars_dict["equity_pre"], "-5"), person, "equity_pre")
    tk_root.update_idletasks()
    assert _messages(validation_errors)[0].startswith(f"Portfolio / {label} / Stocks Tax-Deferred: ")
    assert husband.equity_pre == 1000.0 and wife.equity_pre == 2000.0
    frame._validate_portfolio_field_on_focusout(_type(vars_dict["equity_pre"], "7,500"), person, "equity_pre")
    tk_root.update_idletasks()
    assert (husband.equity_pre, wife.equity_pre) == ((7500.0, 2000.0) if person == "husband" else (1000.0, 7500.0))


@pytest.mark.parametrize("person,label", [("husband", "You"), ("wife", "Spouse")])
def test_real_estate_headers_and_validation_message_follow_the_person(tk_root, validation_errors, person, label):
    husband = SimpleNamespace(real_estate=100000.0)
    wife = SimpleNamespace(real_estate=250000.0)
    frame = gui_realEstate.RealEstateEditFrame(tk_root, husband, wife)
    texts = _texts(frame)
    assert texts.count("You") == 1 and texts.count("Spouse") == 1
    _assert_no_old_labels(texts)
    assert frame.h_real_estate_var.get() == "100,000"
    assert frame.w_real_estate_var.get() == "250,000"
    var = frame.h_real_estate_var if person == "husband" else frame.w_real_estate_var
    frame._validate_real_estate_on_focusout(_type(var, "bad"), person)
    tk_root.update_idletasks()
    assert _messages(validation_errors)[0].startswith(f"Real Estate / {label}: ")
    assert husband.real_estate == 100000.0 and wife.real_estate == 250000.0


def test_portfolio_percentage_headers_and_possessive_validation_messages(tk_root, monkeypatch, scenario_builders):
    husband = _portfolio(scenario_builders, equity_pre=1111.0)
    wife = _portfolio(scenario_builders, equity_pre=2222.0)
    frame = gui_portfolioPercentages.PortfolioPercentagesEditFrame(tk_root, husband_portfolio=husband, wife_portfolio=wife)
    texts = _texts(frame)
    assert texts.count("You") == 3 and texts.count("Spouse") == 3
    _assert_no_old_labels(texts)
    shown = []
    monkeypatch.setattr(gui_portfolioPercentages.messagebox, "showerror", lambda *args, **kwargs: shown.append(args[1]))
    for person in ("husband", "wife"):
        frame.total_vars[person].set("100,000")
        for bucket, value in {"pre": "40", "post": "30", "roth": "20", "hsa": "10"}.items():
            frame.tax_vars[(person, bucket)].set(value)
        for bucket in frame.TAX_BUCKETS:
            frame.asset_vars[(person, bucket, "stocks")].set("60")
            frame.asset_vars[(person, bucket, "bonds")].set("30")
            frame.asset_vars[(person, bucket, "cash")].set("10")
    frame.asset_vars[("husband", "pre", "cash")].set("0")
    frame._apply_percentages()
    frame.asset_vars[("husband", "pre", "cash")].set("10")
    frame.tax_vars[("wife", "hsa")].set("0")
    frame._apply_percentages()
    assert shown[0].startswith("Your Tax-Deferred Stocks/Bonds/Cash percentages must total 100%. Current total: 90.0%")
    assert shown[1].startswith("Spouse's tax bucket percentages must total 100%. Current total: 90.0%")
    # Failed applies are transactional for both people.
    assert husband.equity_pre == 1111.0 and wife.equity_pre == 2222.0


@pytest.mark.parametrize("couple", [False, True])
def test_balance_sheet_columns_are_bound_to_the_matching_person(tk_root, scenario_builders, couple):
    husband = _portfolio(scenario_builders, equity_pre=10000.0, real_estate=1000.0)
    wife = _portfolio(scenario_builders, equity_pre=30000.0, real_estate=5000.0) if couple else None
    frame = gui_derivedStatistics.DerivedStatisticsFrame(tk_root, husband_portfolio=husband, wife_portfolio=wife)
    summary = None
    for child in frame.winfo_children():
        if isinstance(child, ttk.Labelframe) and child.cget("text") == "Balance Sheet Summary":
            summary = child
    headers = {}
    variables = {}
    for child in summary.winfo_children():
        info = child.grid_info()
        if int(info["row"]) == 0 and isinstance(child, ttk.Label):
            headers[int(info["column"])] = child.cget("text")
        if int(info["row"]) == 1 and isinstance(child, ttk.Entry):
            variables[int(info["column"])] = str(child.cget("textvariable"))
    expected_owners = [("You", "husband")]
    if couple:
        expected_owners.append(("Spouse", "wife"))
    expected_owners.append(("Household", "household"))
    for column, (label, owner) in enumerate(expected_owners, start=1):
        assert headers[column] == label
        assert variables[column] == str(frame.vars[f"summary_investable_{owner}"])
    assert frame.vars["summary_investable_husband"].get() == "10,000"
    if couple:
        assert frame.vars["summary_investable_wife"].get() == "30,000"
        assert frame.vars["summary_real_estate_wife"].get() == "5,000"
    _assert_no_old_labels(_texts(frame))


def _qcd(amount, start_age):
    return dict(enabled=True, mode="Fixed Amount", amount=amount, percent=0.0, start_age=start_age, end_age=None)


@pytest.mark.parametrize("couple", [False, True])
def test_qcd_panel_headers_follow_household(tk_root, monkeypatch, couple):
    monkeypatch.setattr(gui_rmdQcd, "Tooltip", lambda *args, **kwargs: None)
    settings = {"husband": _qcd(1500.0, 73.0), "wife": _qcd(4000.0, 75.0)}
    frame = gui_rmdQcd.RmdQcdEditFrame(tk_root, {"_controls_dict": {}}, settings, second_person_enabled=couple)
    texts = _texts(frame)
    assert texts.count("You") == 1
    assert texts.count("Spouse") == (1 if couple else 0)
    _assert_no_old_labels(texts)
    assert frame.qcd_vars["husband"]["amount"].get() == "1,500"
    if couple:
        assert frame.qcd_vars["wife"]["amount"].get() == "4,000"


@pytest.mark.parametrize("person,label", [("husband", "You"), ("wife", "Spouse")])
def test_qcd_validation_message_names_the_edited_person(tk_root, validation_errors, monkeypatch, person, label):
    monkeypatch.setattr(gui_rmdQcd, "Tooltip", lambda *args, **kwargs: None)
    settings = {"husband": _qcd(1500.0, 73.0), "wife": _qcd(4000.0, 75.0)}
    frame = gui_rmdQcd.RmdQcdEditFrame(tk_root, {"_controls_dict": {}}, settings, second_person_enabled=True)
    frame._validate_qcd_field(person, "start_age", "60")
    tk_root.update_idletasks()
    assert _messages(validation_errors)[0].startswith(f"{label} / start_age: ")
    assert settings["husband"]["start_age"] == 73.0
    assert settings["wife"]["start_age"] == 75.0
    frame._validate_qcd_field(person, "start_age", "80")
    assert settings[person]["start_age"] == 80.0
    other = "wife" if person == "husband" else "husband"
    assert settings[other]["start_age"] == (75.0 if other == "wife" else 73.0)


def test_tutorial_text_uses_include_spouse_terminology():
    from unittest.mock import Mock
    from src.warpsimlab.gui.gui_init import PortfolioSimulatorGUI
    gui = Mock(spec=PortfolioSimulatorGUI)
    gui.mode_var = SimpleNamespace(get=lambda: "Advanced")
    texts = []
    builders = (gui_tutorial_definitions.build_basic_tutorial_steps,
                gui_tutorial_definitions.build_advanced_building_tutorial_steps,
                gui_tutorial_definitions.build_advanced_analysis_tutorial_steps)
    for builder in builders:
        for step in builder(gui):
            texts.append(step["title"])
            texts.append(step["text"])
    combined = " ".join(texts)
    assert "Select Include Spouse if you want to model a spouse." in " ".join(combined.split())
    assert "when Include Spouse is selected" in " ".join(combined.split())
    assert "age at simulation start and sex" in " ".join(combined.split())
    _assert_no_old_labels(texts)
    assert "Enable Second Person" not in combined
