# market_statistics.py

import json
import math
from copy import deepcopy

import numpy as np

from src.warpsimlab.utils.io_utils import (
    get_data_file_path,
    load_historical_asset_returns_json,
    load_historical_inflation_json,
)


MARKET_SERIES = (
    "equities",
    "bonds",
    "cash",
    "real_estate",
    "inflation",
)


class MarketStatistics:
    """Load and retain standard market statistics and annual observations."""

    def __init__(self, filename="financialMarketHistory.json"):
        file_path = get_data_file_path(filename)

        with open(file_path, "r", encoding="utf-8") as f:
            self._dataset = json.load(f)

        self._asset_data = load_historical_asset_returns_json()
        self._inflation_data = load_historical_inflation_json()

        self._annual_series = {
            "equities": self._asset_data["eq"],
            "bonds": self._asset_data["bd"],
            "cash": self._asset_data["cs"],
            "real_estate": self._asset_data["re"],
            "inflation": self._inflation_data["inflation"],
        }


    @property
    def default_preset(self):
        return self._dataset["metadata"]["default_preset"]


    def get_preset_options(self):
        """Return preset identifiers and display names in dataset order."""
        options = {}

        for preset_id, preset in self._dataset["presets"].items():
            options[preset_id] = preset["name"]

        return options


    def get_preset(self, preset_id):
        """Return an independent copy of the standard preset."""
        if not isinstance(preset_id, str) or preset_id not in self._dataset["presets"]:
            raise ValueError(f"Unknown historical preset: {preset_id}")

        return deepcopy(self._dataset["presets"][preset_id])


    def get_metadata(self):
        """Return an independent copy of the statistical dataset metadata."""
        return deepcopy(self._dataset["metadata"])


    def get_correlation(self, preset_id, series=None):
        """Return correlation metadata and a dimensionless matrix in requested order."""
        correlation = self.get_preset(preset_id)["correlation"]

        if series is None:
            return correlation

        series = list(series)

        if not series or len(series) != len(set(series)):
            raise ValueError("Correlation series must be nonempty and unique")

        indices = []

        for name in series:
            indices.append(correlation["series_order"].index(name))

        matrix = correlation["matrix"]
        submatrix = []

        for row_index in indices:
            row = []

            for column_index in indices:
                row.append(matrix[row_index][column_index])

            submatrix.append(row)

        correlation["series_order"] = series
        correlation["matrix"] = submatrix

        return correlation


    def _get_annual_rates(self, preset, series):
        """Select available decimal annual rates for a historical preset."""
        years = self._asset_data["years"]
        rates = self._annual_series[series]

        first_year = preset["first_year"]
        last_year = preset["last_year"]

        selected_rates = []

        for index, year in enumerate(years):
            if year < first_year or year > last_year:
                continue

            rate = rates[index]

            if np.isnan(rate):
                continue

            selected_rates.append(float(rate))

        return selected_rates


    def _compare_market_provenance(self, selection):
        discrepancies = []

        saved = selection["provenance"]
        current = self._dataset["metadata"]

        if saved["dataset_version"] != current["dataset_version"]:
            discrepancies.append(
                f"Statistical dataset version: saved {saved['dataset_version']}, "
                f"current {current['dataset_version']}."
            )

        if saved["schema_version"] != current["schema_version"]:
            discrepancies.append("Statistical dataset schema version differs.")

        saved_sources = {}
        current_sources = {}

        for source in saved["sources"]:
            saved_sources[source["filename"]] = source

        for source in current["sources"]:
            current_sources[source["filename"]] = source

        if saved_sources.keys() != current_sources.keys():
            discrepancies.append("Historical source datasets differ.")

        for filename, saved_source in saved_sources.items():
            if filename not in current_sources:
                continue

            current_source = current_sources[filename]

            if saved_source["dataset_version"] != current_source["dataset_version"]:
                discrepancies.append(
                    f"{filename}: saved version {saved_source['dataset_version']}, "
                    f"current version {current_source['dataset_version']}."
                )

            for field in ("first_year", "last_year", "observations"):
                if saved_source[field] != current_source[field]:
                    discrepancies.append(f"{filename}: historical coverage differs.")
                    break

        return discrepancies


    def compare_market_period_selection(self, selection):
        """Compare saved assumptions with current data without modifying either."""
        discrepancies = self._compare_market_provenance(selection)
        preset_id = selection["preset_id"]

        if preset_id not in self._dataset["presets"]:
            discrepancies.append(f"Saved historical preset is no longer available: {selection['name']}.")
            return discrepancies

        coverage_fields = ("first_year", "last_year", "observations")
        current_preset = self._dataset["presets"][preset_id]

        for field in coverage_fields:
            if selection[field] != current_preset[field]:
                discrepancies.append(
                    f"Preset coverage: saved {selection['first_year']}-{selection['last_year']} "
                    f"({selection['observations']} observations), current "
                    f"{current_preset['first_year']}-{current_preset['last_year']} "
                    f"({current_preset['observations']} observations)."
                )
                break

        try:
            current = self.calculate_effective_statistics(preset_id, selection["adjustments"])
        except ValueError as exc:
            discrepancies.append(f"Saved adjustments cannot be applied to the current preset: {exc}")
            return discrepancies

        changed_coverage = []
        changed_statistics = []
        statistic_fields = ("arithmetic_mean", "geometric_mean", "standard_deviation")

        for series in MARKET_SERIES:
            saved_values = selection["statistics"][series]
            current_values = current["statistics"][series]

            for field in coverage_fields:
                if saved_values[field] != current_values[field]:
                    changed_coverage.append(series)
                    break

            for field in statistic_fields:
                if not math.isclose(saved_values[field], current_values[field], rel_tol=1e-12, abs_tol=1e-9):
                    changed_statistics.append(series)
                    break

        if changed_coverage:
            discrepancies.append("Series coverage differs: " + ", ".join(changed_coverage) + ".")

        if changed_statistics:
            discrepancies.append("Effective statistics differ: " + ", ".join(changed_statistics) + ".")

        saved_correlation = selection["correlation"]
        current_correlation = current["correlation"]

        for field in ("method", "series_order", "first_year", "last_year", "observations"):
            if saved_correlation[field] != current_correlation[field]:
                discrepancies.append("Correlation metadata differs.")
                break

        matrix_differs = False

        for saved_row, current_row in zip(saved_correlation["matrix"], current_correlation["matrix"]):
            for saved_value, current_value in zip(saved_row, current_row):
                if not math.isclose(saved_value, current_value, rel_tol=1e-12, abs_tol=1e-9):
                    matrix_differs = True
                    break

            if matrix_differs:
                break

        if matrix_differs:
            discrepancies.append("Correlation coefficients differ.")

        return discrepancies


    def prepare_current_market_selection(self, selection):
        """Prepare current market assumptions without modifying saved assumptions."""
        substitutions = []

        preset_id = selection["preset_id"]
        adjustments = dict(selection["adjustments"])

        if preset_id not in self._dataset["presets"]:
            preset_id = self.default_preset
            preset = self.get_preset(preset_id)

            substitutions.append(
                f"Historical preset: {selection['name']} replaced by {preset['name']}."
            )

        for series in MARKET_SERIES:
            adjustment = adjustments[series]

            if adjustment == 0.0:
                continue

            try:
                self.calculate_effective_statistics(preset_id, {series: adjustment})
            except ValueError:
                adjustments[series] = 0.0
                name = series.replace("_", " ").capitalize()

                substitutions.append(
                    f"{name} adjustment: {adjustment} pp reset to zero."
                )

        current_selection = self.calculate_effective_statistics(preset_id, adjustments)

        return current_selection, substitutions


    def calculate_effective_statistics(self, preset_id, adjustments=None):
        """Return independent effective statistics in percent and percentage points."""
        effective = self.get_preset(preset_id)

        if adjustments is None:
            adjustments = {}

        if not isinstance(adjustments, dict):
            raise ValueError("Market adjustments must be a dictionary")

        for series in adjustments:
            if series not in MARKET_SERIES:
                raise ValueError(f"Unknown adjustment series: {series}")

        effective["preset_id"] = preset_id
        effective["adjustments"] = {}

        metadata = self._dataset["metadata"]

        effective["provenance"] = {
            "dataset_version": metadata["dataset_version"],
            "schema_version": metadata["schema_version"],
            "sources": deepcopy(metadata["sources"]),
            "description": metadata["provenance"],
        }

        for series in MARKET_SERIES:
            adjustment = _validate_adjustment(
                adjustments.get(series, 0.0), series
            )

            effective["adjustments"][series] = adjustment

            if adjustment == 0.0:
                continue

            rates = self._get_annual_rates(effective, series)

            adjusted_rates = adjust_annual_rates(rates, adjustment, series)

            arithmetic_mean = float(
                np.mean(adjusted_rates) * 100.0
            )

            geometric_mean = float(
                np.expm1(np.mean(np.log1p(adjusted_rates))) * 100.0
            )

            if not math.isfinite(arithmetic_mean) or not math.isfinite(geometric_mean):
                raise ValueError(
                    f"Adjustment for {series} produces nonfinite statistics"
                )

            effective["statistics"][series]["arithmetic_mean"] = arithmetic_mean
            effective["statistics"][series]["geometric_mean"] = geometric_mean

        return effective


def validate_saved_market_period_selection(selection):
    """Validate user-supplied saved assumptions without recalculating them."""

    def validate_text(value, name):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Invalid saved market {name}.")

    def validate_number(value, name):
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError(f"Invalid saved market {name}.")

    def validate_coverage(values, name):
        first_year = values["first_year"]
        last_year = values["last_year"]
        observations = values["observations"]

        if type(first_year) is not int or type(last_year) is not int or type(observations) is not int:
            raise ValueError(f"Invalid saved market coverage for {name}.")

        if first_year > last_year or not 2 <= observations <= last_year - first_year + 1:
            raise ValueError(f"Invalid saved market coverage for {name}.")

    if not isinstance(selection, dict):
        raise ValueError("Saved market assumptions must be an object.")

    try:
        for field in ("preset_id", "name", "classification", "description"):
            validate_text(selection[field], field)

        validate_coverage(selection, "preset")

        adjustments = selection["adjustments"]
        statistics = selection["statistics"]

        if not isinstance(adjustments, dict) or set(adjustments) != set(MARKET_SERIES):
            raise ValueError("Saved market adjustments are invalid.")

        if not isinstance(statistics, dict) or set(statistics) != set(MARKET_SERIES):
            raise ValueError("Saved market statistics are invalid.")

        for series in MARKET_SERIES:
            validate_number(adjustments[series], f"{series} adjustment")
            values = statistics[series]
            validate_coverage(values, series)

            for field in ("arithmetic_mean", "geometric_mean", "standard_deviation"):
                validate_number(values[field], f"{series} {field}")

            if values["arithmetic_mean"] <= -100.0 or values["geometric_mean"] <= -100.0:
                raise ValueError(f"Invalid saved market return for {series}.")

            if values["standard_deviation"] < 0.0:
                raise ValueError(f"Invalid saved market standard deviation for {series}.")

        correlation = selection["correlation"]
        validate_text(correlation["method"], "correlation method")
        validate_coverage(correlation, "correlation")

        if correlation["series_order"] != list(MARKET_SERIES):
            raise ValueError("Saved market correlation series order is invalid.")

        matrix = correlation["matrix"]
        size = len(MARKET_SERIES)

        if not isinstance(matrix, list) or len(matrix) != size:
            raise ValueError("Saved market correlation matrix dimensions are invalid.")

        for row in matrix:
            if not isinstance(row, list) or len(row) != size:
                raise ValueError("Saved market correlation matrix dimensions are invalid.")

            for value in row:
                validate_number(value, "correlation coefficient")
                if not -1.0 <= value <= 1.0:
                    raise ValueError("Saved market correlation coefficient is out of range.")

        for i in range(size):
            if not math.isclose(matrix[i][i], 1.0, rel_tol=0.0, abs_tol=1e-8):
                raise ValueError("Saved market correlation matrix diagonal is invalid.")

            for j in range(i):
                if not math.isclose(matrix[i][j], matrix[j][i], rel_tol=0.0, abs_tol=1e-8):
                    raise ValueError("Saved market correlation matrix is not symmetric.")

        try:
            np.linalg.cholesky(matrix)
        except np.linalg.LinAlgError as exc:
            raise ValueError("Saved market correlation matrix is not positive definite.") from exc

        provenance = selection["provenance"]
        validate_text(provenance["dataset_version"], "dataset version")
        validate_text(provenance["description"], "provenance description")

        schema_version = provenance["schema_version"]
        if type(schema_version) is not int or schema_version < 1:
            raise ValueError("Saved market dataset schema version is invalid.")

        sources = provenance["sources"]
        if not isinstance(sources, list) or len(sources) < 2:
            raise ValueError("Saved market source provenance is incomplete.")

        for source in sources:
            validate_text(source["filename"], "source filename")
            validate_text(source["dataset_version"], "source dataset version")
            validate_text(source["last_updated"], "source update date")
            validate_coverage(source, source["filename"])

    except (KeyError, TypeError, OverflowError) as exc:
        raise ValueError("Saved market assumptions are incomplete or invalid.") from exc

    return selection


def _validate_adjustment(value, series):
    if type(value) not in (int, float):
        raise ValueError(f"Adjustment for {series} must be numeric")

    try:
        value = float(value)
    except OverflowError as exc:
        raise ValueError(f"Adjustment for {series} must be finite") from exc

    if not math.isfinite(value):
        raise ValueError(f"Adjustment for {series} must be finite")

    return value


def adjust_annual_rates(rates, adjustment, series):
    """Shift decimal annual rates by a percentage-point adjustment."""
    adjustment = _validate_adjustment(adjustment, series)

    adjusted_rates = []

    for rate in rates:
        adjusted_pct = float(rate) * 100.0 + adjustment

        if not math.isfinite(adjusted_pct) or adjusted_pct <= -100.0:
            raise ValueError(
                f"Adjustment for {series} produces an invalid annual rate: "
                f"{adjusted_pct}%"
            )

        adjusted_rates.append(adjusted_pct / 100.0)

    return np.array(adjusted_rates, dtype=float)


