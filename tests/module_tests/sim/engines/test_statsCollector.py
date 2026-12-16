# test_statsCollector.py

import numpy as np
import pytest
import types

from src.warpsimlab.sim.engines.statsCollector import (
    compute_depletion_statistics,
    compute_portfolio_statistics,
    optional_stats,
    aggregate_year_end_values
)


# ---------------------------------------------------------
# compute_portfolio_statistics
# ---------------------------------------------------------

def test_compute_portfolio_statistics_basic_percentiles():
    # 3 simulations, 3 years
    data = np.array([
        [100, 200, 300],
        [200, 300, 400],
        [300, 400, 500],
    ])

    stats = compute_portfolio_statistics(data)

    # Median should be the middle row
    assert np.allclose(stats["median"], [200, 300, 400])

    # 10th percentile should be near the lowest values
    assert stats["pct10"].shape == (3,)
    assert stats["pct90"].shape == (3,)

    # Ensure expected keys exist
    expected_keys = {
        "pct1", "pct10", "pct20", "pct30", "pct40",
        "median",
        "pct60", "pct70", "pct80", "pct90", "pct99"
    }
    assert set(stats.keys()) == expected_keys


def test_compute_portfolio_statistics_shape_matches_years():
    sims = 5
    years = 4
    data = np.random.rand(sims, years + 1)

    stats = compute_portfolio_statistics(data)

    for arr in stats.values():
        assert arr.shape == (years + 1,)


# ---------------------------------------------------------
# optional_stats
# ---------------------------------------------------------

def test_optional_stats_returns_none_when_disabled():
    data = np.random.rand(3, 4)
    result = optional_stats(data, enabled=False)
    assert result is None


def test_optional_stats_returns_none_when_results_missing():
    result = optional_stats(None, enabled=True)
    assert result is None


def test_optional_stats_returns_median_when_enabled():
    data = np.array([
        [100, 200],
        [200, 300],
        [300, 400],
    ])

    result = optional_stats(data, enabled=True)

    expected_median = np.array([200, 300])
    assert np.allclose(result, expected_median)


# ---------------------------------------------------------
# aggregate_year_end_values
# ---------------------------------------------------------

class DummyPortfolio:
    def __init__(self, eq_pre, bd_pre, cs_pre, eq_post, bd_post, cs_post, re_post=0):
        self.eq_pre = eq_pre
        self.bd_pre = bd_pre
        self.cs_pre = cs_pre
        self.eq_post = eq_post
        self.bd_post = bd_post
        self.cs_post = cs_post
        self.re_post = re_post

    @property
    def total_value(self):
        return (
            self.eq_pre + self.bd_pre + self.cs_pre +
            self.eq_post + self.bd_post + self.cs_post
        )


def make_config(second_person=False, include_realestate=False):
    return types.SimpleNamespace(
        second_person_enabled=second_person,
        include_realestate=include_realestate
    )


def test_aggregate_year_end_values_single_person():
    h = DummyPortfolio(10, 20, 30, 40, 50, 60)

    total, cash, bonds, realestate = aggregate_year_end_values(
        h, None, make_config()
    )

    assert total == h.total_value
    assert cash == (30 + 60)
    assert bonds == (20 + 50)
    assert realestate == 0


def test_aggregate_year_end_values_with_real_estate():
    h = DummyPortfolio(10, 20, 30, 40, 50, 60, re_post=100)

    total, cash, bonds, realestate = aggregate_year_end_values(
        h, None, make_config(include_realestate=True)
    )

    assert realestate == 100
    assert total == h.total_value + 100


def test_aggregate_year_end_values_couple():
    h = DummyPortfolio(10, 20, 30, 40, 50, 60)
    w = DummyPortfolio(1, 2, 3, 4, 5, 6)

    total, cash, bonds, realestate = aggregate_year_end_values(
        h, w, make_config(second_person=True)
    )

    assert total == h.total_value + w.total_value
    assert cash == (30 + 60 + 3 + 6)
    assert bonds == (20 + 50 + 2 + 5)
    assert realestate == 0


# ---------------------------------------------------------
# compute_depletion_statistics
# ---------------------------------------------------------

def test_compute_depletion_statistics_counts_first_depletion_once_after_recovery_and_repeats():
    # Path 0 survives, path 1 recovers after zero, path 2 goes negative,
    # path 3 starts at zero, path 4 stays at zero for several years.
    assets = np.array([
        [100.0, 110.0, 120.0, 130.0],
        [100.0, 0.0, 10.0, 20.0],
        [100.0, 20.0, -1.0, -5.0],
        [0.0, 10.0, 20.0, 30.0],
        [100.0, 50.0, 0.0, 0.0],
    ])
    years = [2025, 2026, 2027, 2028]

    stats = compute_depletion_statistics(assets, years)

    assert stats == {
        "scenario_count": 5,
        "depleted_count": 3,
        "depletion_percent": 60.0,
        "survived_count": 2,
        "survival_percent": 40.0,
        "earliest_depletion_year": 2026,
        "median_depletion_year": 2027.0,
        "latest_depletion_year": 2027,
    }
    assert isinstance(stats["earliest_depletion_year"], int)
    assert isinstance(stats["latest_depletion_year"], int)


def test_compute_depletion_statistics_tiny_positive_balance_is_not_depleted():
    assets = np.array([
        [100.0, 0.01, 0.01],
        [100.0, 1.0e-9, 5.0],
    ])

    stats = compute_depletion_statistics(assets, [2026, 2027, 2028])

    assert stats["depleted_count"] == 0
    assert stats["survived_count"] == 2
    assert stats["depletion_percent"] == 0.0
    assert stats["survival_percent"] == 100.0
    assert stats["earliest_depletion_year"] is None
    assert stats["median_depletion_year"] is None
    assert stats["latest_depletion_year"] is None


def test_compute_depletion_statistics_odd_count_median_and_year_mapping():
    # First depletion years are 2028, 2029 and 2028.
    assets = np.array([
        [100.0, 80.0, 0.0, 0.0],
        [100.0, 90.0, 70.0, 60.0],
        [100.0, 90.0, 70.0, -1.0],
        [100.0, 40.0, -10.0, 5.0],
    ])

    stats = compute_depletion_statistics(assets, np.array([2026, 2027, 2028, 2029]))

    assert stats["depleted_count"] == 3
    assert stats["depletion_percent"] == 75.0
    assert stats["earliest_depletion_year"] == 2028
    assert stats["median_depletion_year"] == 2028.0
    assert stats["latest_depletion_year"] == 2029


def test_compute_depletion_statistics_all_paths_depleted():
    assets = np.array([
        [100.0, 0.0],
        [100.0, -1.0],
    ])

    stats = compute_depletion_statistics(assets, [2030, 2031])

    assert stats == {
        "scenario_count": 2,
        "depleted_count": 2,
        "depletion_percent": 100.0,
        "survived_count": 0,
        "survival_percent": 0.0,
        "earliest_depletion_year": 2031,
        "median_depletion_year": 2031.0,
        "latest_depletion_year": 2031,
    }


def test_initially_empty_portfolios_require_prior_positive_balance_for_depletion():
    assets = np.array([
        [0.0, 0.0, 0.0, 0.0],
        [0.0, 0.0, 100.0, 200.0],
        [0.0, 100.0, 0.0, 200.0],
        [-1.0, 5.0, 10.0, 15.0],
    ])

    stats = compute_depletion_statistics(assets, [2030, 2031, 2032, 2033])

    assert stats == {
        "scenario_count": 4,
        "depleted_count": 1,
        "depletion_percent": 25.0,
        "survived_count": 3,
        "survival_percent": 75.0,
        "earliest_depletion_year": 2032,
        "median_depletion_year": 2032.0,
        "latest_depletion_year": 2032,
    }


def test_compute_depletion_statistics_rejects_invalid_inputs():
    invalid_cases = [
        (np.array([100.0, 0.0]), [2026, 2027], "nonempty 2D"),
        (np.zeros((0, 2)), [2026, 2027], "nonempty 2D"),
        (np.array([[100.0, 0.0]]), [2026], "one year per"),
        (np.array([[100.0, np.nan]]), [2026, 2027], "finite"),
        (np.array([[100.0, np.inf]]), [2026, 2027], "finite"),
        (np.array([[100.0, 0.0]]), [2026, np.nan], "finite"),
    ]

    for assets, years, message in invalid_cases:
        with pytest.raises(ValueError, match=message):
            compute_depletion_statistics(assets, years)
