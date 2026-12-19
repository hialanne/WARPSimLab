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


def read_state_tax_v2(text, *, mode="review"):
    """Read trusted schema 2 JSON separately from the bundled schema 1 cache."""
    dataset = json.loads(text)
    metadata = dataset["metadata"]

    if metadata["schema_version"] != 2 or metadata["tax_year"] != 2027:
        raise ValueError("Expected schema 2 state taxes for the 2027 base year.")

    purpose = metadata["purpose"]
    if mode == "production":
        if purpose != "production" or metadata.get("fixtures_only"):
            raise ValueError("State tax data is not approved for production.")
    elif mode == "review":
        if purpose != "review_only":
            raise ValueError("Expected review-only state tax data.")
    elif mode != "fixture":
        raise ValueError("Unknown state tax loading mode.")

    return dataset


# Select filing values and scale only monetary fields for the active state.
_STATE_DOLLARS = set("""
    amount amounts amount_per_eligible_person amount_per_step additional_age_65
    age_limit cap employment fallback_owner_cap first_step_at high_threshold limit
    low_limit minimum minimum_each_qualifying_income start step threshold width
""".split())
_STATE_TABLES = set("brackets bands marginal_bands lower_bounds age_limits".split())


def _scale_state_table(rows, key, section, kind, factor):
    result = []
    for row in rows:
        bound, value = row[:2]

        if key == "age_limits":
            result.append((bound, value * factor))
            continue

        if bound is None:
            bound = inf
        else:
            bound *= factor

        if key == "brackets":
            if len(row) == 3:
                result.append((bound, value, row[2] * factor))
            else:
                result.append((bound, value))

        elif kind == "ny_recapture":
            result.append((bound, value * factor, row[2] * factor, row[3] * factor))

        elif key == "bands" and section == "retirement_exclusions":
            amount = row[2]
            if value == "cap":
                amount *= factor
            result.append((bound, value, amount))

        elif (key in ("lower_bounds", "marginal_bands") or
              kind == "percentage_table" or section == "federal_tax_deduction"):
            result.append((bound, value))
        else:
            result.append((bound, value * factor))

    return tuple(result)


def state_tax_parameters(rules, filing, factor, section=None):
    """Copy one normalized state, resolving filing maps and state dollars once."""
    result = {}
    kind = rules.get("type")

    for key, value in rules.items():
        if key in ("notes", "sources", "status"):
            continue

        stage = section
        if not stage:
            stage = key

        if isinstance(value, dict) and filing in value:
            value = value[filing]

        if isinstance(value, dict):
            value = state_tax_parameters(value, filing, factor, stage)

        elif key in ("credits", "retirement_exclusions"):
            items = []
            for item in value:
                if item.get("filing", filing) == filing:
                    items.append(state_tax_parameters(item, filing, factor, stage))
            value = tuple(items)

        elif key in _STATE_TABLES:
            value = _scale_state_table(value, key, stage, kind, factor)

        elif key == "income_sources":
            value = tuple(value)

        elif key == "amounts":
            zero, one, two = value
            value = (zero * factor, one * factor, two * factor)

        elif key in _STATE_DOLLARS:
            value *= factor

        result[key] = value

    return result
