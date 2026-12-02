"""Historical market data integrity, preset statistics, adjustments and saved-assumption validation.

Expected statistics are recomputed here from the distributed annual JSON observations using the
documented formulas, independently of MarketStatistics.
"""

import copy
import json
import math
from pathlib import Path

import numpy as np
import pytest

from src.warpsimlab.utils.market_statistics import (
    MARKET_SERIES, MarketStatistics, adjust_annual_rates, validate_saved_market_period_selection,
)

DATA_FILES = Path(__file__).resolve().parents[3] / "src" / "warpsimlab" / "dataFiles"
PRESETS = ("25_year_data", "50_year_data", "100_year_data", "all_available_history", "depression", "retirement_stress",
           "stagflation", "irrational_exuberance", "lost_decade")
# Statistics are stored rounded to 8 decimal places.
STORED_PRECISION = 1e-8


def read_dataset(filename):
    with open(DATA_FILES / filename, encoding="utf-8") as source:
        return json.load(source)


def raw_series():
    """Annual percentages by series and year; None marks an unavailable observation."""
    assets = read_dataset("us_asset_returns.json")["data"]
    inflation = read_dataset("us_inflation.json")["data"]
    series = {}
    for name in MARKET_SERIES:
        series[name] = {}
    for year, equities, bonds, cash, real_estate in assets:
        series["equities"][year] = equities
        series["bonds"][year] = bonds
        series["cash"][year] = cash
        series["real_estate"][year] = real_estate
    for year, rate in inflation:
        series["inflation"][year] = rate
    return series


def available(values_by_year, first_year, last_year):
    values = []
    for year in range(first_year, last_year + 1):
        value = values_by_year[year]
        if value is not None:
            values.append(value)
    return values


def arithmetic_mean(values):
    return sum(values) / len(values)


def geometric_mean(values):
    log_growth = 0.0
    for value in values:
        log_growth += math.log1p(value / 100.0)
    return 100.0 * math.expm1(log_growth / len(values))


def sample_standard_deviation(values):
    mean = arithmetic_mean(values)
    total = 0.0
    for value in values:
        total += (value - mean) ** 2
    return math.sqrt(total / (len(values) - 1))


def pearson(left, right):
    left_mean = arithmetic_mean(left)
    right_mean = arithmetic_mean(right)
    covariance = 0.0
    left_square = 0.0
    right_square = 0.0
    for index in range(len(left)):
        covariance += (left[index] - left_mean) * (right[index] - right_mean)
        left_square += (left[index] - left_mean) ** 2
        right_square += (right[index] - right_mean) ** 2
    return covariance / math.sqrt(left_square * right_square)


@pytest.fixture(scope="module")
def statistics():
    return MarketStatistics()


def test_annual_datasets_cover_1872_through_2025_without_gaps_or_invalid_values():
    assets = read_dataset("us_asset_returns.json")
    inflation = read_dataset("us_inflation.json")
    for dataset in (assets, inflation):
        years = []
        for row in dataset["data"]:
            years.append(row[0])
        assert years == list(range(1872, 2026))
        assert (dataset["metadata"]["first_year"], dataset["metadata"]["last_year"]) == (1872, 2025)
        assert dataset["metadata"]["observations"] == 154
        assert dataset["metadata"]["units"] == "percent"
    series = raw_series()
    for name in MARKET_SERIES:
        for year, value in series[name].items():
            if name == "real_estate" and year <= 1890:
                # Unavailable early housing observations are null, never imputed or zero.
                assert value is None, year
                continue
            assert type(value) in (int, float), (name, year)
            assert math.isfinite(value) and value > -100.0, (name, year)
    assert len(available(series["real_estate"], 1872, 2025)) == 135


def test_statistical_dataset_metadata_matches_source_datasets(statistics):
    metadata = statistics.get_metadata()
    assert metadata["default_preset"] == "25_year_data"
    assert metadata["units"] == {"returns_and_inflation": "percent", "standard_deviation": "percentage points",
                                 "correlation": "dimensionless"}
    sources = {}
    for source in metadata["sources"]:
        sources[source["filename"]] = source
    for filename in ("us_asset_returns.json", "us_inflation.json"):
        dataset_metadata = read_dataset(filename)["metadata"]
        assert sources[filename]["dataset_version"] == dataset_metadata["dataset_version"]
        assert (sources[filename]["first_year"], sources[filename]["last_year"]) == (1872, 2025)
        assert sources[filename]["observations"] == dataset_metadata["observations"] == 154


def test_presets_are_listed_in_order_with_documented_coverage(statistics):
    options = statistics.get_preset_options()
    assert tuple(options) == PRESETS
    expected = {"25_year_data": (2001, 2025, 25), "50_year_data": (1976, 2025, 50), "100_year_data": (1926, 2025, 100),
                "all_available_history": (1872, 2025, 154), "depression": (1929, 1939, 11),
                "retirement_stress": (1966, 1975, 10), "stagflation": (1973, 1982, 10),
                "irrational_exuberance": (1990, 1999, 10), "lost_decade": (2000, 2009, 10)}
    for preset_id in PRESETS:
        preset = statistics.get_preset(preset_id)
        assert options[preset_id] == preset["name"]
        assert (preset["first_year"], preset["last_year"], preset["observations"]) == expected[preset_id]


@pytest.mark.parametrize("preset_id", PRESETS)
def test_preset_statistics_match_independent_recalculation(statistics, preset_id):
    preset = statistics.get_preset(preset_id)
    series = raw_series()
    for name in MARKET_SERIES:
        values = available(series[name], preset["first_year"], preset["last_year"])
        stored = preset["statistics"][name]
        assert stored["observations"] == len(values), name
        assert stored["arithmetic_mean"] == pytest.approx(arithmetic_mean(values), abs=STORED_PRECISION), name
        assert stored["geometric_mean"] == pytest.approx(geometric_mean(values), abs=STORED_PRECISION), name
        assert stored["standard_deviation"] == pytest.approx(sample_standard_deviation(values), abs=STORED_PRECISION), name
        # A geometric mean never exceeds the arithmetic mean of the same observations.
        assert stored["geometric_mean"] <= stored["arithmetic_mean"] + STORED_PRECISION, name


@pytest.mark.parametrize("preset_id", PRESETS)
def test_preset_correlations_are_complete_case_pearson_and_positive_definite(statistics, preset_id):
    correlation = statistics.get_preset(preset_id)["correlation"]
    preset = statistics.get_preset(preset_id)
    series = raw_series()
    years = []
    for year in range(preset["first_year"], preset["last_year"] + 1):
        complete = True
        for name in MARKET_SERIES:
            if series[name][year] is None:
                complete = False
        if complete:
            years.append(year)
    assert correlation["method"] == "pearson"
    assert correlation["series_order"] == list(MARKET_SERIES)
    assert (correlation["first_year"], correlation["last_year"], correlation["observations"]) == (years[0], years[-1], len(years))
    for row, row_name in enumerate(MARKET_SERIES):
        for column, column_name in enumerate(MARKET_SERIES):
            left = []
            right = []
            for year in years:
                left.append(series[row_name][year])
                right.append(series[column_name][year])
            assert correlation["matrix"][row][column] == pytest.approx(pearson(left, right), abs=STORED_PRECISION)
            assert correlation["matrix"][row][column] == correlation["matrix"][column][row]
    np.linalg.cholesky(np.array(correlation["matrix"]))


def test_get_correlation_reorders_submatrix_and_rejects_invalid_series(statistics):
    full = statistics.get_correlation("50_year_data")
    sub = statistics.get_correlation("50_year_data", ["cash", "equities"])
    assert sub["series_order"] == ["cash", "equities"]
    assert sub["matrix"] == [[full["matrix"][2][2], full["matrix"][2][0]], [full["matrix"][0][2], full["matrix"][0][0]]]
    for series in ([], ["cash", "cash"]):
        with pytest.raises(ValueError):
            statistics.get_correlation("50_year_data", series)
    with pytest.raises(ValueError):
        statistics.get_correlation("50_year_data", ["gold"])


def test_presets_and_metadata_are_independent_copies(statistics):
    preset = statistics.get_preset("25_year_data")
    preset["statistics"]["equities"]["geometric_mean"] = 99.0
    statistics.get_metadata()["default_preset"] = "lost_decade"
    assert statistics.get_preset("25_year_data")["statistics"]["equities"]["geometric_mean"] != 99.0
    assert statistics.default_preset == "25_year_data"
    for preset_id in (None, 25, "unknown"):
        with pytest.raises(ValueError, match="Unknown historical preset"):
            statistics.get_preset(preset_id)


def test_zero_adjustments_return_stored_preset_statistics_with_provenance(statistics):
    effective = statistics.calculate_effective_statistics("100_year_data")
    preset = statistics.get_preset("100_year_data")
    assert effective["statistics"] == preset["statistics"]
    assert effective["correlation"] == preset["correlation"]
    assert effective["preset_id"] == "100_year_data"
    assert effective["adjustments"] == dict.fromkeys(MARKET_SERIES, 0.0)
    metadata = statistics.get_metadata()
    assert effective["provenance"] == {"dataset_version": metadata["dataset_version"], "schema_version": metadata["schema_version"],
                                       "sources": metadata["sources"], "description": metadata["provenance"]}
    validate_saved_market_period_selection(effective)


@pytest.mark.parametrize("preset_id", ["25_year_data", "all_available_history", "depression"])
@pytest.mark.parametrize("series,adjustment", [("equities", -2.0), ("bonds", 1.25), ("cash", -0.5),
                                               ("real_estate", 3.0), ("inflation", -1.0)])
def test_additive_adjustment_recalculates_means_and_preserves_volatility_and_correlations(statistics, preset_id, series, adjustment):
    preset = statistics.get_preset(preset_id)
    effective = statistics.calculate_effective_statistics(preset_id, {series: adjustment})
    adjusted = []
    for value in available(raw_series()[series], preset["first_year"], preset["last_year"]):
        adjusted.append(value + adjustment)
    stored = preset["statistics"][series]
    result = effective["statistics"][series]
    assert effective["adjustments"][series] == adjustment
    assert result["arithmetic_mean"] == pytest.approx(stored["arithmetic_mean"] + adjustment, abs=STORED_PRECISION)
    assert result["geometric_mean"] == pytest.approx(geometric_mean(adjusted), abs=1e-9)
    # A constant shift leaves the sample deviation of the same observations unchanged.
    assert result["standard_deviation"] == stored["standard_deviation"]
    assert sample_standard_deviation(adjusted) == pytest.approx(stored["standard_deviation"], abs=STORED_PRECISION)
    assert (result["observations"], result["first_year"], result["last_year"]) == (stored["observations"], stored["first_year"], stored["last_year"])
    assert effective["correlation"] == preset["correlation"]
    for other in MARKET_SERIES:
        if other != series:
            assert effective["statistics"][other] == preset["statistics"][other]
            assert effective["adjustments"][other] == 0.0


def test_adjusted_statistics_are_independent_of_later_calls(statistics):
    first = statistics.calculate_effective_statistics("50_year_data", {"equities": 1.0})
    first["statistics"]["equities"]["geometric_mean"] = -50.0
    first["correlation"]["matrix"][0][1] = 0.9
    second = statistics.calculate_effective_statistics("50_year_data", {"equities": 1.0})
    assert second["statistics"]["equities"]["geometric_mean"] != -50.0
    assert second["correlation"] == statistics.get_preset("50_year_data")["correlation"]


@pytest.mark.parametrize("adjustments,match", [
    ([], "must be a dictionary"), ({"gold": 1.0}, "Unknown adjustment series"), ({"equities": "1"}, "must be numeric"),
    ({"equities": True}, "must be numeric"), ({"equities": None}, "must be numeric"), ({"equities": math.nan}, "must be finite"),
    ({"equities": math.inf}, "must be finite"), ({"equities": 10 ** 400}, "must be finite"),
    ({"equities": -200.0}, "invalid annual rate"), ({"inflation": -102.0}, "invalid annual rate"),
])
def test_invalid_adjustments_are_rejected(statistics, adjustments, match):
    with pytest.raises(ValueError, match=match):
        statistics.calculate_effective_statistics("25_year_data", adjustments)


def test_adjust_annual_rates_shifts_decimal_rates_by_percentage_points():
    np.testing.assert_allclose(adjust_annual_rates([0.10, -0.05, 0.0], -2.0, "equities"), [0.08, -0.07, -0.02], rtol=0, atol=1e-15)
    with pytest.raises(ValueError, match="invalid annual rate"):
        adjust_annual_rates([-0.99], -1.0, "equities")


def test_current_selection_has_no_discrepancies(statistics):
    selection = statistics.calculate_effective_statistics("lost_decade", {"bonds": -1.0, "inflation": 0.5})
    before = copy.deepcopy(selection)
    assert statistics.compare_market_period_selection(selection) == []
    assert selection == before


def test_discrepancies_identify_changed_versions_coverage_statistics_and_correlations(statistics):
    selection = statistics.calculate_effective_statistics("25_year_data")
    selection["provenance"]["dataset_version"] = "0.9"
    selection["provenance"]["sources"][0]["dataset_version"] = "0.9"
    selection["provenance"]["sources"][1]["last_year"] = 2024
    selection["last_year"] = 2024
    selection["statistics"]["equities"]["geometric_mean"] += 0.25
    selection["statistics"]["cash"]["observations"] = 24
    selection["correlation"]["matrix"][0][1] += 0.01
    before = copy.deepcopy(selection)

    discrepancies = statistics.compare_market_period_selection(selection)

    assert "Statistical dataset version: saved 0.9, current 1.0." in discrepancies
    assert "us_asset_returns.json: saved version 0.9, current version 1.0." in discrepancies
    assert "us_inflation.json: historical coverage differs." in discrepancies
    assert "Preset coverage: saved 2001-2024 (25 observations), current 2001-2025 (25 observations)." in discrepancies
    assert "Series coverage differs: cash." in discrepancies
    assert "Effective statistics differ: equities." in discrepancies
    assert "Correlation coefficients differ." in discrepancies
    assert selection == before


def test_unavailable_saved_preset_is_reported_and_replaced_only_when_preparing_adoption(statistics):
    selection = statistics.calculate_effective_statistics("stagflation", {"equities": -1.0})
    selection["preset_id"] = "retired_preset"
    selection["name"] = "Retired Preset"
    before = copy.deepcopy(selection)

    assert "Saved historical preset is no longer available: Retired Preset." in statistics.compare_market_period_selection(selection)
    current, substitutions = statistics.prepare_current_market_selection(selection)

    assert current == statistics.calculate_effective_statistics("25_year_data", {"equities": -1.0})
    assert substitutions == ["Historical preset: Retired Preset replaced by 25-Year History."]
    assert selection == before


def test_adoption_resets_only_adjustments_invalid_for_current_data(statistics):
    selection = statistics.calculate_effective_statistics("25_year_data", {"bonds": 0.75})
    # A saved adjustment the current observations cannot accept (the 2008 equity return is about -37%).
    selection["adjustments"]["equities"] = -70.0
    current, substitutions = statistics.prepare_current_market_selection(selection)
    assert current["adjustments"]["equities"] == 0.0
    assert current["adjustments"]["bonds"] == 0.75
    assert substitutions == ["Equities adjustment: -70.0 pp reset to zero."]
    assert selection["adjustments"]["equities"] == -70.0


def malformed(statistics, change):
    selection = statistics.calculate_effective_statistics("25_year_data")
    change(selection)
    return selection


@pytest.mark.parametrize("change", [
    lambda s: s.pop("statistics"), lambda s: s.update(name=" "), lambda s: s.update(first_year=2026),
    lambda s: s.update(observations=26), lambda s: s.update(observations=25.0), lambda s: s["adjustments"].pop("cash"),
    lambda s: s["adjustments"].update(cash=True), lambda s: s["adjustments"].update(cash=math.nan),
    lambda s: s["statistics"]["bonds"].update(standard_deviation=-0.1), lambda s: s["statistics"]["bonds"].update(geometric_mean=-100.0),
    lambda s: s["statistics"]["bonds"].update(arithmetic_mean=math.inf), lambda s: s["statistics"].pop("inflation"),
    lambda s: s["correlation"].update(method=""), lambda s: s["provenance"].update(schema_version=0),
    lambda s: s["provenance"].update(sources=s["provenance"]["sources"][:1]), lambda s: s["provenance"].pop("dataset_version"),
], ids=["missing-statistics", "blank-name", "reversed-coverage", "too-many-observations", "float-observations", "missing-adjustment",
        "boolean-adjustment", "nan-adjustment", "negative-deviation", "total-loss-mean", "infinite-mean", "missing-series",
        "blank-correlation-method", "bad-schema", "incomplete-provenance", "missing-version"])
def test_malformed_saved_assumptions_are_rejected(statistics, change):
    with pytest.raises(ValueError):
        validate_saved_market_period_selection(malformed(statistics, change))


@pytest.mark.parametrize("value", [None, [], "selection"])
def test_non_object_saved_assumptions_are_rejected(value):
    with pytest.raises(ValueError, match="must be an object"):
        validate_saved_market_period_selection(value)
