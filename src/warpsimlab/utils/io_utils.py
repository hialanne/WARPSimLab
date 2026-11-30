# io_utils.py

import os
import sys
import json
import numpy as np

from src.warpsimlab.dataClasses.person import Person



def load_financial_data_from_json(file_path):
    """
    Loads the JSON and returns the dict.
    Does NOT modify GUI.
    """
    try:
        with open(file_path, "r") as f:
            data = json.load(f)
        return data

    except FileNotFoundError:
        print(f"[ERROR] File not found: {file_path}")
    except json.JSONDecodeError as e:
        print(f"[ERROR] JSON decode error in {file_path}: {e}")
    except Exception as e:
        print(f"[ERROR] Unexpected error loading {file_path}: {e}")

    return None

def _get_market_history_path():
    """
    Return path to financialMarketHistory.json
    Works for:
    - python WARPSimLab.py
    - PyInstaller one-folder
    - PyInstaller one-file
    """
    if hasattr(sys, "_MEIPASS"):
        # Running under PyInstaller
        base_path = sys._MEIPASS
    else:
        # Running from source
        base_path = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..")
        )

    return os.path.join(base_path, "dataFiles", "financialMarketHistory.json")


def get_data_file_path(filename):
    """
    Return the full path to a file inside src/dataFiles.

    Works for:
    - python WARPSimLab.py
    - PyInstaller one-folder
    - PyInstaller one-file
    """
    if hasattr(sys, "_MEIPASS"):
        base_path = sys._MEIPASS
    else:
        base_path = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..")
        )

    return os.path.join(base_path, "dataFiles", filename)


def _load_historical_json(filename, expected_columns, nullable_column=None):
    """Load and validate annual historical percentage data."""
    file_path = get_data_file_path(filename)

    with open(file_path, "r", encoding="utf-8") as f:
        try:
            dataset = json.load(f)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid historical JSON in {file_path}: {exc}") from exc

    if not isinstance(dataset, dict):
        raise ValueError(f"Expected a JSON object in {file_path}")

    for key in ("metadata", "columns", "data"):
        if key not in dataset:
            raise ValueError(f"Missing '{key}' in {file_path}")

    metadata = dataset["metadata"]
    if not isinstance(metadata, dict):
        raise ValueError(f"Invalid metadata in {file_path}")

    if metadata.get("units") != "percent":
        raise ValueError(f"Historical data units must be 'percent' in {file_path}")

    if dataset["columns"] != expected_columns:
        raise ValueError(
            f"Invalid columns in {file_path}. Expected {expected_columns}, "
            f"found {dataset['columns']}"
        )

    rows = dataset["data"]
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"No valid historical data rows in {file_path}")

    years = []
    rates = []

    for row_num, row in enumerate(rows, start=1):
        if not isinstance(row, list) or len(row) != len(expected_columns):
            raise ValueError(f"Invalid column count in data row {row_num} of {file_path}")

        year = row[0]
        if type(year) is not int or not 1 <= year <= 9999:
            raise ValueError(f"Invalid calendar year in data row {row_num} of {file_path}: {year}")

        if years and year != years[-1] + 1:
            raise ValueError(
                f"Historical years must be consecutive and ascending in {file_path}. "
                f"Expected {years[-1] + 1}, found {year}"
            )

        parsed_rates = []
        for column_index in range(1, len(expected_columns)):
            column = expected_columns[column_index]
            value = row[column_index]
            location = f"{column}, year {year}, in {file_path}"

            if value is None and column == nullable_column:
                parsed_rates.append(np.nan)
                continue

            if type(value) not in (int, float):
                raise ValueError(f"Expected a numeric rate for {location}: {value}")

            try:
                value = float(value)
            except OverflowError as exc:
                raise ValueError(f"Rate exceeds floating-point range for {location}") from exc

            if not np.isfinite(value) or value <= -100.0:
                raise ValueError(f"Rate must be finite and greater than -100% for {location}: {value}")

            parsed_rates.append(value / 100.0)

        years.append(year)
        rates.append(parsed_rates)

    expected_coverage = {
        "first_year": years[0],
        "last_year": years[-1],
        "observations": len(years),
    }

    for key, expected_value in expected_coverage.items():
        value = metadata.get(key)
        if type(value) is not int or value != expected_value:
            raise ValueError(
                f"Invalid metadata '{key}' in {file_path}. "
                f"Expected {expected_value}, found {value}"
            )

    return (
        file_path,
        metadata,
        np.array(years, dtype=int),
        np.array(rates, dtype=float),
    )


def load_historical_asset_returns_json(filename="us_asset_returns.json"):
    """Load annual asset returns as decimal fractions; missing real estate is NaN."""
    columns = [
        "Year",
        "Equity_Return_Pct",
        "Bond_Return_Pct",
        "Cash_Return_Pct",
        "Real_Estate_Return_Pct",
    ]

    file_path, metadata, years, rates = _load_historical_json(
        filename, columns, nullable_column="Real_Estate_Return_Pct"
    )

    return {
        "file_path": file_path,
        "years": years,
        "eq": rates[:, 0],
        "bd": rates[:, 1],
        "cs": rates[:, 2],
        "re": rates[:, 3],
        "num_years": len(years),
        "metadata": metadata,
    }


def load_historical_inflation_json(filename="us_inflation.json"):
    """Load annual inflation rates as decimal fractions."""
    columns = ["Year", "Inflation_Rate_Pct"]

    file_path, metadata, years, rates = _load_historical_json(filename, columns)

    return {
        "file_path": file_path,
        "years": years,
        "inflation": rates[:, 0],
        "num_years": len(years),
        "metadata": metadata,
    }


def load_market_data(default_dataset="25_year_data"):
    """
    Load historical market data from financialMarketHistory.json.
    If the file doesn't exist or is invalid, fall back to built-in constants.

    Returns a dictionary with keys: 'eq_mean', 'bd_mean', 'cs_mean', 'eq_std', 'bd_std', 'cs_std'.
    The returned values are from the selected default_dataset (e.g., "25_year_data").
    """
    built_in = {
        "25_year_data": {
            "eq_mean": 7.98,
            "bd_mean": 3.93,
            "cs_mean": 2.0,
            "re_mean": 2.0,
            "eq_std": 22.0,
            "bd_std": 6.0,
            "cs_std": 0.2,
            "re_std": 0.2,
            "inflation": 2.8
        },
        "50_year_data": {
            "eq_mean": 12.2,
            "bd_mean": 6.7,
            "cs_mean": 3.5,
            "re_mean": 3.5,
            "eq_std": 18.0,
            "bd_std": 7.0,
            "cs_std": 0.3,
            "re_std": 0.3,
            "inflation": 3.5
        },
        "100_year_data": {
            "eq_mean": 10.52,
            "bd_mean": 5.5,
            "cs_mean": 3.5,
            "re_mean": 3.5,
            "eq_std": 19.0,
            "bd_std": 7.0,
            "cs_std": 0.4,
            "re_std": 0.4,
            "inflation": 3.9
        },
        "depression": {
            "eq_mean": -12.1,
            "bd_mean": 4.7,
            "cs_mean": 2,
            "re_mean": 2,
            "eq_std": 26.95,
            "bd_std": 5.92,
            "cs_std": 1,
            "re_std": 1,
            "inflation": -1.6
        },
        "irrational_exuberance": {
            "eq_mean": 16.1,
            "bd_mean": 7.7,
            "cs_mean": 7.46,
            "re_mean": 7.46,
            "eq_std": 13.3,
            "bd_std": 9.7,
            "cs_std": 0.5,
            "re_std": 0.5,
            "inflation": 3.0
        }
    }

    # Try reading the JSON file
    market_file = _get_market_history_path()

    if os.path.exists(market_file):
        try:
            with open(market_file, "r") as f:
                data = json.load(f)
            # Return the requested dataset if present
            return data.get(default_dataset, built_in.get(default_dataset))
        except (json.JSONDecodeError, IOError):
            # On error, fall back to built-in
            print('Error parsing market history file.\n')
            return built_in.get(default_dataset)
    else:
        # File doesn't exist
        print('Did not find market history file.\n')
        return built_in.get(default_dataset)


def save_financial_data_to_file(file_path, data):
    """
    Save the given financial data dictionary to a JSON file.

    Args:
        file_path (str): Path to save the JSON file.
        data (dict): The structured financial data.
    """
    with open(file_path, "w") as f:
        json.dump(data, f, indent=4)
