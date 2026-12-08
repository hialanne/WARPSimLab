"""Boundaries of the simulator's annual Medicare/IRMAA planning model."""

from src.warpsimlab.sim.simulationObject import PathContext

from src.warpsimlab.sim.simulationObject import RunContext

from types import SimpleNamespace

import numpy as np
import pytest

from src.warpsimlab.sim.engines import expenseEngine, medicareEngine, monteCarloEngine
from tests.architectural_helpers import make_market_period_selection


def make_config(*, inflation_rate=0.0, start_year=2026, path_context=None, run_context=None):
    if path_context is None:
        path_context = PathContext()
    if run_context is None:
        run_context = RunContext()
    config = SimpleNamespace(
        start_year=start_year, years_to_simulate=4,
        market_period_selection=make_market_period_selection(inflation=inflation_rate * 100.0),
        inflation_delta=0.0,
        results_mode="baseline", sim_type="portfolio_sim",
    )
    # Run preparation supplies the constant inflation consumed by the expense and Medicare engines.
    monteCarloEngine.prepare_market_path_sampling(config, run_context=run_context)
    expenseEngine.initialize_expense_engine_for_simulation(config, run_context=run_context, path_context=path_context)
    medicareEngine.initialize_medicare_engine_for_simulation(config, run_context=run_context, path_context=path_context)
    return config


# Published 2027 CMS IRMAA thresholds; 0% inflation leaves them unadjusted.
@pytest.mark.parametrize("single,thresholds", [
    (True, (112_000, 141_000, 177_000, 212_000, 500_000)),
    (False, (224_000, 282_000, 354_000, 424_000, 750_000)),
])
@pytest.mark.parametrize("index", range(4))
@pytest.mark.parametrize("offset", [-0.01, 0.0, 0.01])
def test_irmaa_tiers_include_upper_boundary(single, thresholds, index, offset):
    path_context = PathContext()
    run_context = RunContext()
    expected_level = index + (offset > 0.0)
    assert medicareEngine.get_irmaa_level(thresholds[index] + offset, 0, single, make_config(path_context=path_context, run_context=run_context), run_context=run_context, path_context=path_context) == expected_level


# Modeled Part B surcharge is the 2027 standard premium 209.40 times the multiplier (0.4, 1.0, 1.6, 2.2, 2.4), not
# the published rounded surcharge; Part D surcharges are the published 2027 amounts.
@pytest.mark.parametrize("level,monthly_b,monthly_d", [
    (0, 0.0, 0.0), (1, 83.76, 15.40), (2, 209.40, 39.70),
    (3, 335.04, 64.00), (4, 460.68, 88.30), (5, 502.56, 96.40),
])
def test_person_irmaa_is_annual_surcharge_and_starts_at_medicare_age(
    level, monthly_b, monthly_d,
):
    path_context = PathContext()
    run_context = RunContext()
    person = SimpleNamespace(medicare_start_age=65)
    config = make_config(path_context=path_context, run_context=run_context)
    assert medicareEngine.calculate_person_irmaa(person, 64, level, 0, config, run_context=run_context, path_context=path_context) == 0.0
    assert medicareEngine.calculate_person_irmaa(person, 65, level, 0, config, run_context=run_context, path_context=path_context) == pytest.approx(
        12 * (monthly_b + monthly_d)
    )


# 2026 start at 10% inflation. Lower thresholds are back-projected and rounded to the nearest 1,000:
# 112,000 / 1.1 = 101,818 -> 102,000 and 224,000 / 1.1 = 203,636 -> 204,000 in 2026; the published values in 2027;
# 112,000 * 1.1 = 123,200 -> 123,000 and 224,000 * 1.1 = 246,400 -> 246,000 in 2028.
@pytest.mark.parametrize("single,threshold_2026,threshold_2027,threshold_2028,top", [
    (True, 102_000, 112_000, 123_000, 500_000), (False, 204_000, 224_000, 246_000, 750_000),
])
def test_inflation_rounds_lower_thresholds_but_freezes_top_through_2027(
    single, threshold_2026, threshold_2027, threshold_2028, top,
):
    path_context = PathContext()
    run_context = RunContext()
    config = make_config(inflation_rate=0.1, path_context=path_context, run_context=run_context)

    def level(magi, year):
        return medicareEngine.get_irmaa_level(magi, year, single, config, run_context=run_context, path_context=path_context)

    for year, threshold in ((0, threshold_2026), (1, threshold_2027), (2, threshold_2028)):
        assert level(threshold, year) == 0
        assert level(threshold + 0.01, year) == 1
    # The top threshold is frozen at its published value through 2027, before and in the base year. The highest tier
    # applies at or above it.
    for year in (0, 1):
        assert level(top - 0.01, year) == 4
        assert level(top, year) == 5
    # After the freeze, only one year's growth applies to the top threshold.
    top_2028 = round(top * 1.10)
    assert level(top_2028 - 0.01, 2) == 4
    assert level(top_2028, 2) == 5


@pytest.mark.parametrize("historical,available,expected", [
    (None, False, None), (float("nan"), False, None),
    (-100.0, True, 0.0), (125_000.0, True, 125_000.0),
])
@pytest.mark.parametrize("year,key", [(1, "two_years_prior"), (2, "one_year_prior")])
def test_historical_lookback_distinguishes_missing_from_zero(year, key, historical, available, expected):
    config = SimpleNamespace(historical_magi={key: historical})
    magi, found = medicareEngine.get_irmaa_lookback_magi(year, 0, {}, config)
    assert found is available
    if available:
        assert magi == expected
    else:
        assert np.isnan(magi)


def test_simulated_lookback_uses_same_path_two_years_prior_and_its_filing_status():
    results = {
        "magi": np.array([[0, 110_000, 220_000, 0], [0, 330_000, 440_000, 0]]),
        "filing_status_single": np.array([[False, False, True, True], [True, True, True, True]]),
    }
    config = SimpleNamespace(tax_filing_status="Married filing jointly")
    assert medicareEngine.get_irmaa_lookback_magi(3, 1, results, config) == (330_000, True)
    assert medicareEngine.get_irmaa_lookback_magi(4, 0, results, config) == (220_000, True)
    assert not medicareEngine.get_irmaa_lookback_filing_status_single(3, 0, results, config)
    assert medicareEngine.get_irmaa_lookback_filing_status_single(4, 0, results, config)


def test_magi_includes_taxable_flows_once_and_adds_exempt_interest_without_deduction():
    income = {
        "by_class": dict(work=10_000, pension=2_000, annuity=3_000, ss=4_000,
                         rmd=5_000, bond_interest=600, cash_interest=700,
                         qualified_equity_distributions=800, special_income=99_000,
                         roth_conversion=9_000),
        "taxable_special_income": 1_000, "non_taxable_special_income": 98_000,
        "tax_exempt_interest": 400,
    }
    # Special income and conversions have separate taxable inputs: do not count
    # their reporting-class entries again, or include non-taxable special income.
    assert medicareEngine.calculate_irmaa_magi(income, 6_000, 7_000, 9_000) == 49_500
    # Modeled AGI (formerly calculate_modeled_agi, now inlined) is MAGI without tax-exempt interest.
    income["tax_exempt_interest"] = 0.0
    assert medicareEngine.calculate_irmaa_magi(income, 6_000, 7_000, 9_000) == 49_100
    del income["tax_exempt_interest"]
    assert medicareEngine.calculate_irmaa_magi(income, 6_000, 7_000, 9_000) == 49_100


def _zero_magi_income(**by_class):
    classes = dict(work=0.0, pension=0.0, annuity=0.0, ss=0.0, rmd=0.0, bond_interest=0.0, cash_interest=0.0,
                   qualified_equity_distributions=0.0)
    classes.update(by_class)
    return {"by_class": classes, "taxable_special_income": 0.0}


@pytest.mark.parametrize("component", ["work", "pension", "annuity", "ss", "rmd", "bond_interest", "cash_interest",
                                       "qualified_equity_distributions", "taxable_special_income"])
def test_magi_includes_each_modeled_taxable_income_component_dollar_for_dollar(component):
    income = _zero_magi_income()
    if component == "taxable_special_income":
        income[component] = 1_234.5
    else:
        income["by_class"][component] = 1_234.5
    assert medicareEngine.calculate_irmaa_magi(income, 0.0, 0.0, 0.0) == 1_234.5


@pytest.mark.parametrize("args,expected", [((1_000.0, 0.0, 0.0), 1_000.0), ((0.0, 2_000.0, 0.0), 2_000.0),
                                           ((0.0, 0.0, 3_000.0), 3_000.0), ((1_000.0, 2_000.0, 3_000.0), 6_000.0)],
                         ids=["traditional", "taxable-hsa", "roth-conversion", "all"])
def test_magi_adds_traditional_and_taxable_hsa_withdrawals_and_roth_conversions(args, expected):
    assert medicareEngine.calculate_irmaa_magi(_zero_magi_income(), *args) == expected


def test_magi_does_not_subtract_a_standard_deduction():
    # 10,000 of income is below every standard deduction yet is fully counted.
    assert medicareEngine.calculate_irmaa_magi(_zero_magi_income(pension=10_000.0), 0.0, 0.0, 0.0) == 10_000.0


def test_negative_modeled_agi_is_clamped_before_tax_exempt_interest_is_added():
    income = _zero_magi_income(work=-5_000.0, pension=1_000.0)
    assert medicareEngine.calculate_irmaa_magi(income, 0.0, 0.0, 0.0) == 0.0
    income["tax_exempt_interest"] = 700.0
    assert medicareEngine.calculate_irmaa_magi(income, 0.0, 0.0, 0.0) == 700.0


def test_negative_tax_exempt_interest_is_ignored():
    income = _zero_magi_income(pension=1_000.0)
    income["tax_exempt_interest"] = -400.0
    assert medicareEngine.calculate_irmaa_magi(income, 0.0, 0.0, 0.0) == 1_000.0


def test_later_simulation_start_anchors_surcharges_to_base_year_constants():
    path_context = PathContext()
    run_context = RunContext()
    person = SimpleNamespace(medicare_start_age=65)
    config = make_config(start_year=2028, inflation_rate=0.1, path_context=path_context, run_context=run_context)
    # 2027 tier 1: 12 * (209.40 * 0.4 + 15.40) = 1,189.92, grown 2027 -> 2029 (start anchor and one simulated year).
    assert medicareEngine.calculate_person_irmaa(person, 65, 1, 1, config, run_context=run_context, path_context=path_context) == pytest.approx(1189.92 * 1.1 ** 2)
    # Top threshold grows from the end of its 2027 freeze: 500,000 * 1.1 ** 2 = 605,000 in 2029.
    assert medicareEngine.get_irmaa_level(604_999.99, 1, True, config, run_context=run_context, path_context=path_context) == 4
    assert medicareEngine.get_irmaa_level(605_000, 1, True, config, run_context=run_context, path_context=path_context) == 5


@pytest.mark.parametrize("single,top", [(True, 500_000), (False, 750_000)])
def test_highest_irmaa_tier_applies_above_top_threshold(single, top):
    path_context = PathContext()
    run_context = RunContext()
    config = make_config(path_context=path_context, run_context=run_context)
    assert medicareEngine.get_irmaa_level(top - 0.01, 0, single, config, run_context=run_context, path_context=path_context) == 4
    assert medicareEngine.get_irmaa_level(top + 0.01, 0, single, config, run_context=run_context, path_context=path_context) == 5


# CMS applies the highest tier at or above the top threshold, unlike the lower tiers, which include their upper bound.
@pytest.mark.parametrize("single,top", [(True, 500_000), (False, 750_000)])
def test_statutory_highest_irmaa_tier_includes_top_threshold(single, top):
    path_context = PathContext()
    run_context = RunContext()
    config = make_config(path_context=path_context, run_context=run_context)
    assert medicareEngine.get_irmaa_level(top, 0, single, config, run_context=run_context, path_context=path_context) == 5


def make_historical_config(window, *, path_context, run_context):
    """Historical windows with 3% configured constant inflation for the start-year anchor (start 2026)."""
    config = SimpleNamespace(start_year=2026, years_to_simulate=3, results_mode="risk_analysis", sim_type="portfolio_sim",
                             risk_analysis_mode="historical_windows")
    run_context.constant_inflation_rate = 0.03
    run_context.hist_inflation = np.array([0.10, 0.20, 0.05, 0.0])
    run_context.hist_window_start_indices = np.array([0, 1])
    path_context.active_historical_sim_index = window
    expenseEngine.initialize_expense_engine_for_simulation(config, run_context=run_context, path_context=path_context)
    medicareEngine.initialize_medicare_engine_for_simulation(config, run_context=run_context, path_context=path_context)
    return config


# Window 0 factors 1, 1.1, 1.32, 1.386. Lower thresholds: published / 1.03 anchor * factor, rounded to 1,000.
# Top threshold: frozen through 2027 (years 0 and 1), then factor / 1.1 (growth since the 2027 freeze year).
@pytest.mark.parametrize("single,expected", [
    (True, [(109_000, 500_000), (120_000, 500_000), (144_000, 600_000), (151_000, 630_000)]),
    (False, [(217_000, 750_000), (239_000, 750_000), (287_000, 900_000), (301_000, 945_000)]),
])
def test_irmaa_thresholds_follow_historical_window_inflation_and_top_freeze(single, expected):
    path_context = PathContext()
    run_context = RunContext()
    config = make_historical_config(0, path_context=path_context, run_context=run_context)
    for year, (lowest, top) in enumerate(expected):
        thresholds = medicareEngine._get_irmaa_thresholds(year, single, config, run_context=run_context, path_context=path_context)
        assert thresholds[0] == lowest, year
        assert thresholds[4] == top, year
    # Surcharges follow the same window path from the anchored 2027 amounts: tier 1 is 12 * (83.76 + 15.40) in 2027.
    person = SimpleNamespace(medicare_start_age=65)
    surcharge = medicareEngine.calculate_person_irmaa(person, 70, 1, 2, config, run_context=run_context, path_context=path_context)
    assert surcharge == pytest.approx(1_189.92 * 1.32 / 1.03)
    # Historical paths keep private threshold caches.
    assert run_context.constant_irmaa_threshold_cache is None


@pytest.mark.parametrize("start_year", [2025, 2027, 2029])
def test_irmaa_surcharges_inflate_from_2027_amounts_before_during_and_after_base_year(start_year):
    path_context = PathContext()
    run_context = RunContext()
    person = SimpleNamespace(medicare_start_age=65)
    config = make_config(start_year=start_year, inflation_rate=0.03, path_context=path_context, run_context=run_context)
    factor = 1.03 ** (start_year - 2027 + 1)
    # Tier 3: 12 * (209.40 * 1.6 + 64.00) = 4,788.48 per person at 2027 values.
    assert medicareEngine.calculate_person_irmaa(person, 70, 3, 1, config, run_context=run_context, path_context=path_context) == pytest.approx(4_788.48 * factor)
    assert run_context.medicare_base_year_anchor_factor == pytest.approx(1.03 ** (start_year - 2027))


@pytest.mark.parametrize("magi,level,annual_per_person", [
    (224_000, 0, 0.0), (250_000, 1, 1_189.92), (300_000, 2, 2_989.20), (400_000, 3, 4_788.48),
    (600_000, 4, 6_587.76), (800_000, 5, 7_187.52)])
def test_joint_household_irmaa_charges_each_enrolled_person_at_the_household_tier(magi, level, annual_per_person):
    path_context = PathContext()
    run_context = RunContext()
    config = make_config(path_context=path_context, run_context=run_context)
    config.irmaa_enabled = True
    enrolled = SimpleNamespace(medicare_start_age=65)
    result = medicareEngine.calculate_household_irmaa(enrolled, enrolled, 70, 64, 1, True, True, True, magi, True, False,
                                                      config, run_context=run_context, path_context=path_context)
    assert result["level"] == level
    assert result["husband"] == pytest.approx(annual_per_person)
    # The spouse under the Medicare start age pays no surcharge.
    assert result["wife"] == 0.0
    both = medicareEngine.calculate_household_irmaa(enrolled, enrolled, 70, 66, 1, True, True, True, magi, True, False,
                                                    config, run_context=run_context, path_context=path_context)
    assert both["total"] == pytest.approx(2 * annual_per_person)


def test_disabled_irmaa_or_missing_lookback_charges_nothing():
    path_context = PathContext()
    run_context = RunContext()
    config = make_config(path_context=path_context, run_context=run_context)
    enrolled = SimpleNamespace(medicare_start_age=65)
    for enabled, available in ((False, True), (True, False)):
        config.irmaa_enabled = enabled
        result = medicareEngine.calculate_household_irmaa(enrolled, enrolled, 70, 70, 1, True, True, True, 900_000.0,
                                                          available, False, config, run_context=run_context, path_context=path_context)
        assert result["total"] == 0.0 and result["level"] is None


def test_baseline_medicare_cost_is_user_entered_and_independent_of_part_b_premium(monkeypatch):
    path_context = PathContext()
    run_context = RunContext()
    config = make_config(inflation_rate=0.1, path_context=path_context, run_context=run_context)
    person = SimpleNamespace(medicare_start_age=65, medicare_annual_cost=1_234.0)
    expected = 1_234.0 * 1.1 ** 2
    assert medicareEngine.calculate_medicare_cost(person, 67, 2, config, path_context=path_context) == pytest.approx(expected)
    # The published standard premium only scales IRMAA surcharges; it never replaces the entered baseline cost.
    monkeypatch.setattr(medicareEngine, "PART_B_STANDARD_MONTHLY", 10_000.0)
    assert medicareEngine.calculate_medicare_cost(person, 67, 2, config, path_context=path_context) == pytest.approx(expected)
    person.medicare_annual_cost = 0.0
    assert medicareEngine.calculate_medicare_cost(person, 67, 2, config, path_context=path_context) == 0.0
