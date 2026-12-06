# io_utils.py

import os
import sys
import json
import numpy as np
from functools import cache
from math import inf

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


def _load_bundled_json(filename):
    """Load trusted bundled financial data."""
    file_path = get_data_file_path(filename)

    with open(file_path, "r", encoding="utf-8") as f:
        return json.load(f)


def _convert_tax_brackets(brackets):
    """Convert JSON brackets to Python threshold-rate pairs."""
    result = []

    for upper, rate in brackets:
        if upper is None:
            upper = inf

        result.append((upper, rate))

    return result


@cache
def load_federal_tax_data():
    """Load and cache bundled federal tax, payroll and QCD data."""
    dataset = _load_bundled_json("us_federal_tax.json")

    for rules in dataset["ordinary_income"].values():
        rules["brackets"] = tuple(
            _convert_tax_brackets(rules["brackets"])
        )

    for rules in dataset["qualified_dividends_ltcg"].values():
        rules["brackets"] = tuple(
            _convert_tax_brackets(rules["brackets"])
        )

    return dataset


@cache
def load_state_tax_data():
    """Load and cache bundled state income tax data."""
    dataset = _load_bundled_json("us_state_tax.json")

    for rules in dataset["state_tax_rules"].values():
        if rules["type"] == "progressive":
            for filing_status, brackets in rules["brackets"].items():
                rules["brackets"][filing_status] = (
                    _convert_tax_brackets(brackets)
                )

    return dataset


@cache
def load_medicare_data():
    """Load and cache bundled Medicare and IRMAA data."""
    dataset = _load_bundled_json("us_medicare.json")

    thresholds = dataset["irmaa_thresholds"]

    for filing_status, values in thresholds.items():
        thresholds[filing_status] = tuple(values)

    dataset["part_b_irmaa_multipliers"] = tuple(
        dataset["part_b_irmaa_multipliers"]
    )

    dataset["part_d_irmaa_monthly"] = tuple(
        dataset["part_d_irmaa_monthly"]
    )

    return dataset


def _load_historical_json(filename):
    """Load annual historical percentage data as decimal fractions."""
    file_path = get_data_file_path(filename)

    with open(file_path, "r", encoding="utf-8") as f:
        dataset = json.load(f)

    years = []
    rates = []

    for row in dataset["data"]:
        years.append(row[0])

        annual_rates = []

        for value in row[1:]:
            if value is None:
                annual_rates.append(np.nan)
            else:
                annual_rates.append(value / 100.0)

        rates.append(annual_rates)

    return (
        file_path,
        dataset["metadata"],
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

    file_path, metadata, years, rates = _load_historical_json(filename)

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

    file_path, metadata, years, rates = _load_historical_json(filename)

    return {
        "file_path": file_path,
        "years": years,
        "inflation": rates[:, 0],
        "num_years": len(years),
        "metadata": metadata,
    }




def save_financial_data_to_file(file_path, data):
    """
    Save the given financial data dictionary to a JSON file.

    Args:
        file_path (str): Path to save the JSON file.
        data (dict): The structured financial data.
    """
    with open(file_path, "w") as f:
        json.dump(data, f, indent=4)
