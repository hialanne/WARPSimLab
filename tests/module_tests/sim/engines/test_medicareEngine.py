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


def irmaa_level(magi, year, single, config, *, run_context, path_context):
    """Tier that production assigns to a household with this lookback MAGI and filing status."""
    config.irmaa_enabled = True
    person = SimpleNamespace(medicare_start_age=65)
    result = medicareEngine.calculate_household_irmaa(person, person, 70, 70, year, not single, True, not single, magi, True, single,
                                                      config, run_context=run_context, path_context=path_context)
    return result["level"]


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
    assert irmaa_level(thresholds[index] + offset, 0, single, make_config(path_context=path_context, run_context=run_context), run_context=run_context, path_context=path_context) == expected_level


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


# 2026 start at 10% inflation. Lower thresholds are the published 2027 values times the inflation factor, unrounded:
# 112,000 / 1.1 = 101,818.18 and 224,000 / 1.1 = 203,636.36 in 2026; the published values in 2027;
# 112,000 * 1.1 = 123,200 and 224,000 * 1.1 = 246,400 in 2028. The former $1,000 rounding would give 102,000 and
# 204,000 in 2026 and 123,000 and 246,000 in 2028; MAGI between the two values distinguishes them.
@pytest.mark.parametrize("single,threshold_2026,threshold_2027,threshold_2028,rounded_2026,rounded_2028,top", [
    (True, 112_000 / 1.1, 112_000, 123_200, 102_000, 123_000, 500_000),
    (False, 224_000 / 1.1, 224_000, 246_400, 204_000, 246_000, 750_000),
])
def test_inflation_scales_lower_thresholds_unrounded_but_freezes_top_through_2027(
    single, threshold_2026, threshold_2027, threshold_2028, rounded_2026, rounded_2028, top,
):
    path_context = PathContext()
    run_context = RunContext()
    config = make_config(inflation_rate=0.1, path_context=path_context, run_context=run_context)

    def level(magi, year):
        return irmaa_level(magi, year, single, config, run_context=run_context, path_context=path_context)

    for year, threshold in ((0, threshold_2026), (1, threshold_2027), (2, threshold_2028)):
        thresholds = medicareEngine._get_irmaa_thresholds(year, single, config, run_context=run_context, path_context=path_context)
        assert thresholds[0] == pytest.approx(threshold, rel=0, abs=1e-6), year
        assert level(threshold - 0.01, year) == 0
        assert level(threshold + 0.01, year) == 1
    # No rounding: MAGI above the unrounded 2026 threshold and below the rounded value is tier 1, and MAGI above the
    # rounded 2028 threshold but below the unrounded value is still below tier 1.
    assert level(rounded_2026, 0) == 1
    assert level(rounded_2028 + 100, 2) == 0
    # The top threshold is frozen at its published value through 2027, before and in the base year. The highest tier
    # applies at or above it.
    for year in (0, 1):
        assert level(top - 0.01, year) == 4
        assert level(top, year) == 5
    # After the freeze, only one year's growth applies to the top threshold.
    top_2028 = top * 1.10
    assert medicareEngine._get_irmaa_thresholds(2, single, config, run_context=run_context, path_context=path_context)[4] == pytest.approx(
        top_2028, rel=0, abs=1e-6)
    assert level(top_2028 - 0.01, 2) == 4
    assert level(top_2028 + 0.01, 2) == 5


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


def test_simulated_lookback_uses_same_path_two_years_prior():
    results = {"magi": np.array([[0, 110_000, 220_000, 0], [0, 330_000, 440_000, 0]])}
    config = SimpleNamespace()
    assert medicareEngine.get_irmaa_lookback_magi(3, 1, results, config) == (330_000, True)
    assert medicareEngine.get_irmaa_lookback_magi(4, 0, results, config) == (220_000, True)


@pytest.mark.parametrize("federal_agi,exempt,expected", [(0.0, 0.0, 0.0), (49_100.0, 0.0, 49_100.0), (49_100.0, 400.0, 49_500.0),
                                                     (0.0, 700.0, 700.0), (123_456.78, 1_000.25, 124_457.03)])
def test_magi_is_federal_agi_plus_tax_exempt_interest(federal_agi, exempt, expected):
    # Income aggregation, taxable Social Security and the zero floors are applied by the core before this call.
    assert medicareEngine.calculate_irmaa_magi(federal_agi, exempt) == pytest.approx(expected, rel=0, abs=1e-9)


def test_magi_takes_two_scalar_arguments():
    with pytest.raises(TypeError):
        medicareEngine.calculate_irmaa_magi({"by_class": {}}, 0.0, 0.0, 0.0)


def test_later_simulation_start_anchors_surcharges_to_base_year_constants():
    path_context = PathContext()
    run_context = RunContext()
    person = SimpleNamespace(medicare_start_age=65)
    config = make_config(start_year=2028, inflation_rate=0.1, path_context=path_context, run_context=run_context)
    # 2027 tier 1: 12 * (209.40 * 0.4 + 15.40) = 1,189.92, grown 2027 -> 2029 (start anchor and one simulated year).
    assert medicareEngine.calculate_person_irmaa(person, 65, 1, 1, config, run_context=run_context, path_context=path_context) == pytest.approx(1189.92 * 1.1 ** 2)
    # Top threshold grows from the end of its 2027 freeze: 500,000 * 1.1 ** 2 = 605,000 in 2029. Unrounded, the computed
    # threshold is 605,000 to within floating-point accuracy, so the tiers are checked a cent either side.
    thresholds = medicareEngine._get_irmaa_thresholds(1, True, config, run_context=run_context, path_context=path_context)
    assert thresholds[4] == pytest.approx(605_000, rel=0, abs=1e-6)
    # Lower thresholds are not rounded either: 112,000 * 1.1 ** 2 = 135,520 in 2029 (135,000 or 136,000 if rounded).
    assert thresholds[0] == pytest.approx(135_520, rel=0, abs=1e-6)
    assert irmaa_level(604_999.99, 1, True, config, run_context=run_context, path_context=path_context) == 4
    assert irmaa_level(605_000.01, 1, True, config, run_context=run_context, path_context=path_context) == 5


@pytest.mark.parametrize("single,top", [(True, 500_000), (False, 750_000)])
def test_highest_irmaa_tier_applies_above_top_threshold(single, top):
    path_context = PathContext()
    run_context = RunContext()
    config = make_config(path_context=path_context, run_context=run_context)
    assert irmaa_level(top - 0.01, 0, single, config, run_context=run_context, path_context=path_context) == 4
    assert irmaa_level(top + 0.01, 0, single, config, run_context=run_context, path_context=path_context) == 5


# CMS applies the highest tier at or above the top threshold, unlike the lower tiers, which include their upper bound.
@pytest.mark.parametrize("single,top", [(True, 500_000), (False, 750_000)])
def test_statutory_highest_irmaa_tier_includes_top_threshold(single, top):
    path_context = PathContext()
    run_context = RunContext()
    config = make_config(path_context=path_context, run_context=run_context)
    assert irmaa_level(top, 0, single, config, run_context=run_context, path_context=path_context) == 5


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


# Window 0 factors 1, 1.1, 1.32, 1.386. Lower thresholds: published / 1.03 anchor * factor, unrounded
# (112,000 / 1.03 = 108,737.86 in 2026). Top threshold: frozen through 2027 (years 0 and 1), then factor / 1.1 (growth
# since the 2027 freeze year).
@pytest.mark.parametrize("single,expected", [
    (True, [(112_000 / 1.03, 500_000), (112_000 * 1.1 / 1.03, 500_000), (112_000 * 1.32 / 1.03, 600_000),
            (112_000 * 1.386 / 1.03, 630_000)]),
    (False, [(224_000 / 1.03, 750_000), (224_000 * 1.1 / 1.03, 750_000), (224_000 * 1.32 / 1.03, 900_000),
             (224_000 * 1.386 / 1.03, 945_000)]),
])
def test_irmaa_thresholds_follow_historical_window_inflation_and_top_freeze(single, expected):
    path_context = PathContext()
    run_context = RunContext()
    config = make_historical_config(0, path_context=path_context, run_context=run_context)
    for year, (lowest, top) in enumerate(expected):
        thresholds = medicareEngine._get_irmaa_thresholds(year, single, config, run_context=run_context, path_context=path_context)
        assert thresholds[0] == pytest.approx(lowest, rel=0, abs=1e-6), year
        assert thresholds[4] == pytest.approx(top, rel=0, abs=1e-6), year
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


@pytest.mark.parametrize("single,published", [
    (True, (112_000, 141_000, 177_000, 212_000, 500_000)), (False, (224_000, 282_000, 354_000, 424_000, 750_000)),
])
def test_base_year_start_keeps_published_thresholds_and_constant_real_thresholds(single, published):
    """A 2027 start uses the published thresholds in its first year. Every threshold then grows continuously with
    3% inflation, so it is constant in base-year (real) dollars; the top freeze ends with 2027."""
    path_context = PathContext()
    run_context = RunContext()
    config = make_config(start_year=2027, inflation_rate=0.03, path_context=path_context, run_context=run_context)
    assert medicareEngine._get_irmaa_thresholds(0, single, config, run_context=run_context, path_context=path_context) == list(published)
    previous = published
    for year in range(1, 4):
        thresholds = medicareEngine._get_irmaa_thresholds(year, single, config, run_context=run_context, path_context=path_context)
        for index, base in enumerate(published):
            # Independently: base * 1.03 ** year, e.g. 112,000 * 1.03 = 115,360 and 500,000 * 1.03 = 515,000 in 2028.
            assert thresholds[index] == pytest.approx(base * 1.03 ** year, rel=1e-12, abs=0), (year, index)
            assert thresholds[index] / 1.03 ** year == pytest.approx(base, rel=1e-12, abs=0), (year, index)
            assert thresholds[index] > previous[index], (year, index)
        previous = thresholds
    # 2030 values are not whole thousands: 112,000 * 1.03 ** 3 = 122,385.54.
    assert previous[0] != round(previous[0] / 1000.0) * 1000.0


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
