"""Accepted financial outputs, including independently checked allocation changes.

The approved references were captured with the legacy 2026 federal, QCD and Medicare parameters. They are compared
with those parameters pinned (tests/legacy_financial_data.py), which verifies Block A externalization and renaming
without regenerating any reference. The deliberate Block B change to 2027 data is verified separately below.

The references were also approved before federal provisional-income taxation of Social Security (4.7.0), when gross
benefits were fully federal ordinary income. They are compared with that full inclusion pinned
(legacy_full_social_security_inclusion), under which taxable Social Security equals gross benefits and federal AGI
equals MAGI. The provisional-income change itself is verified separately against the pinned results.

CF-02 (4.7.0) removes the inflation accumulated before a delayed first Percentage + Inflation withdrawal. The approved
references used the full current portfolio percentage as the base, so they are compared with that base pinned
(legacy_percentage_inflation_withdrawal_base). The correction itself is verified separately against the pinned results.

SURV-01 (state tax A3) deposits an expense-mode surplus after the first death only into the survivor's portfolio. The
approved references deposited half into the deceased spouse's emptied portfolio, so every comparison pins that policy
(legacy_survivor_couple_deposits), and production_results alone runs the correction, which is verified separately.

C1 replaces the schema 1 state rules (a flat, unscaled 4.4% Colorado tax on ordinary income and dividends) with the
R6 schema 2 dataset and engine. Every reference comparison and every approved-behavior fixture pins the schema 1
liability (legacy_schema1_state_tax), so earlier corrections stay verified against the rules they changed. Only
production_results runs R6; approved_state_tax_results differs from it by the state pin alone, and the C1 change is
verified against it separately, without regenerating any reference.

4.7.0 also removes the rounding of inflated IRMAA thresholds to the nearest $1,000. The approved references recorded
rounded tier thresholds, so the two comparisons with frozen outputs (current_results and approved_rule_results) pin that
rounding (legacy_rounded_irmaa_thresholds). The removal is verified separately against the pinned results: only the
reported tier thresholds change, by less than $500 in nominal dollars, and real-dollar thresholds are the constant base
thresholds.

The investment timing redesign applies returns and fund expenses to opening balances, keeps distributions invested and
only then moves household cash, in Expense Mode and Withdrawal Mode. It changes every case that earns returns, so those
ten cases compare with outputs re-captured under all of the pins above (investment_timing_redesign), including the
universal age-73 RMD rule. The outputs they replace stay unchanged, and
test_investment_timing_preserves_everything_the_previous_references_fixed_before_growth verifies the change against them.

4.7.0 also reports scheduled_withdrawal and reinvested_rmd and returns excess RMD cash to taxable accounts in Withdrawal
Mode. The references predate both fields, so _extend_with_rmd_reinvestment_fields derives them from approved outputs and
frozen inputs and proves that no reference household has a reinvestable excess. The comparison itself stays strict: any
other missing or added field fails, and every previously protected result must still match.

The Simulation Summary redesign adds the four arrays in SUMMARY_REPORTING_FIELDS without changing any other result. The
references are compared with exactly those four arrays named as additions. Their values are verified separately against
the frozen balances and flows in test_summary_reporting_fields_reconcile_the_frozen_balances.

4.7.0 finally reduces each taxable distribution by its own fund expense and bases bond interest on the average bond return
of the market period. The same ten cases are re-captured under the same pins (investment_distribution_redesign), with every
current field. The investment timing outputs stay unchanged. The test named above verifies them against the generation
before, and the distribution change against them.

A real-dollar final death snapshot no longer adds a year of inflation. The two real-dollar cases that end in death use
death_snapshot_inflation, an exact copy of investment_distribution_redesign except for that snapshot's asset balances.
test_death_snapshot_change_removes_only_its_own_year_of_inflation verifies the copy and the change.
"""

import copy
import csv
from contextlib import ExitStack
from functools import lru_cache
from unittest.mock import patch

import numpy as np
import pytest

from src.warpsimlab.sim import run_sim_core
from src.warpsimlab.sim.engines import monteCarloEngine
from src.warpsimlab.utils.rmd import determine_rmd_start_age
from tests.invariant_helpers import reference_taxable_social_security
from tests.legacy_financial_data import (
    LEGACY_IRMAA_BASE_YEAR, LEGACY_IRMAA_THRESHOLDS, legacy_2026_financial_data, legacy_full_social_security_inclusion,
    legacy_percentage_inflation_withdrawal_base, legacy_rounded_irmaa_thresholds, legacy_schema1_state_tax,
    legacy_survivor_couple_deposits,
)
from tests.numerical_reference_helpers import (
    ATOL, RTOL, compare_core, describe_tree, load_reference, read_json,
)
from tests.numerical_reference_scenarios import CASES, DATA, activation_checks, run_case


REVISED_CASES = ("s1_single", "s2_married_nominal", "s2_married_real", "s2_married_raw",
    "s5_historical_nominal", "s5_historical_real")
ALLOCATION_DATA = DATA.parent / "allocation_redesign"

MARKET_ASSUMPTIONS_CASES = ("s4_correlated", "s4_uncorrelated")
MARKET_ASSUMPTIONS_DATA = DATA.parent / "market_assumptions_redesign"


# The approved references were captured when every person started RMDs at 73. In these cases the Spouse is 66 in
# 2026 (estimated birth year 1960), so the 4.7.0 cohort rule starts her RMDs at 75. They are compared with the
# starting age pinned to the approved universal 73; the cohort change itself is verified against the same frozen
# outputs by test_cohort_rule_changes_only_the_spouse_rmd_years_of_pinned_references.
UNIVERSAL_73_REFERENCE_CASES = ("s2_married_nominal", "s2_married_real", "s2_married_raw", "s4_correlated",
    "s4_uncorrelated", "s5_historical_nominal", "s5_historical_real", "s6_baseline", "s6_modified")
APPROVED_REFERENCE_RMD_START_AGE = 73
# CF-01 (4.7.0) funds taxes created by emergency withdrawals whenever assets remain. The approved v1 s3_expenses
# reference left such taxes unpaid despite remaining assets, so its complete comparison uses a re-captured reference,
# a CANDIDATE pending developer approval, captured under the same pinned financial data as current_results. The
# change itself is verified against the frozen v1 outputs by
# test_cf01_funds_only_the_taxes_the_approved_s3_expenses_reference_left_unpaid.
TAX_FUNDING_CLOSURE_CASES = ("s3_expenses",)
TAX_FUNDING_CLOSURE_DATA = DATA.parent / "tax_funding_closure"
# The investment timing redesign changes every case with investment returns. The s3 cases have zero returns and no fund
# expenses, so the order of growth and household cash cannot change them and their approved references still apply.
INVESTMENT_TIMING_CASES = ("s1_single", "s2_married_nominal", "s2_married_real", "s2_married_raw", "s4_correlated",
    "s4_uncorrelated", "s5_historical_nominal", "s5_historical_real", "s6_baseline", "s6_modified")
INVESTMENT_TIMING_DATA = DATA.parent / "investment_timing_redesign"
# The distribution change affects the same cases: the others hold no taxable asset with a return or a fund expense.
INVESTMENT_DISTRIBUTION_DATA = DATA.parent / "investment_distribution_redesign"
# The death snapshot change affects only real-dollar cases that end in death.
DEATH_SNAPSHOT_CASES = ("s2_married_real", "s5_historical_real")
DEATH_SNAPSHOT_DATA = DATA.parent / "death_snapshot_inflation"


LEGACY_MARKET_FIELDS = ("eq_mean", "bd_mean", "cs_mean", "re_mean", "eq_std", "bd_std", "cs_std", "re_std", "inflation_rate",
                        "return_correlation_matrix", "return_asset_order", "post_tax_bond_interest_yield",
                        "post_tax_cash_interest_yield")
# Bundled default datasets: the legacy CSV files were replaced by JSON datasets in 4.7.0.
LEGACY_DEFAULT_HISTORICAL_FILES = {"us_asset_returns_1876_2025.csv": "us_asset_returns.json",
                                   "us_inflation_1876_2025_real.csv": "us_inflation.json"}


def _effective_market_inputs(config):
    """Express frozen decimal market fields and current market_period_selection in the same effective terms.

    Deterministic runs use the four configured returns, Monte Carlo the equities/bonds/cash means, standard
    deviations and correlations, and constant inflation one rate. Real estate dispersion and correlations no longer
    enter any simulation, and bond/cash interest has derived from realized returns since before v1 capture (the
    frozen s1-s3 interest outputs are reproduced exactly), so those legacy fields have no current counterpart.
    """
    if "market_period_selection" in config:
        statistics = config["market_period_selection"]["statistics"]
        correlation = config["market_period_selection"]["correlation"]
        returns = []
        for series in ("equities", "bonds", "cash", "real_estate"):
            returns.append(statistics[series]["geometric_mean"] / 100.0)
        means = []
        deviations = []
        indices = []
        for series in ("equities", "bonds", "cash"):
            means.append(statistics[series]["arithmetic_mean"] / 100.0)
            deviations.append(statistics[series]["standard_deviation"] / 100.0)
            indices.append(correlation["series_order"].index(series))
        matrix = correlation["matrix"]
        inflation = statistics["inflation"]["geometric_mean"] / 100.0
    else:
        returns = [config["eq_mean"], config["bd_mean"], config["cs_mean"], config["re_mean"]]
        means = returns[:3]
        deviations = [config["eq_std"], config["bd_std"], config["cs_std"]]
        indices = [0, 1, 2]
        matrix = config["return_correlation_matrix"]
        inflation = config["inflation_rate"]
    correlations = []
    for row in indices:
        values = []
        for column in indices:
            values.append(matrix[row][column])
        correlations.append(values)
    return dict(deterministic_returns=returns, monte_carlo_means=means, monte_carlo_standard_deviations=deviations,
                monte_carlo_correlations=correlations, constant_inflation=inflation)


# CSV export became a reporting feature in 4.7.0. Every capture used the neutral values, which never reached the core.
REMOVED_CSV_FIELDS = {"output_csv": "None", "csv_output_dir": None}


def _without_legacy_allocation_defaults(value, portfolio_inputs=None):
    """Project approved ownership removals after checking their frozen redundant values."""
    if portfolio_inputs is None:
        source = value.get("session", {}).get("truth", value)
        portfolio_inputs = {key: source.get(key) for key in ("husband_portfolio", "wife_portfolio")}
    if isinstance(value, dict):
        projected = {}
        is_config = {"years_to_simulate", "results_mode", "inflation_mode"} <= value.keys()
        if is_config:
            projected["effective_market_inputs"] = _effective_market_inputs(value)
        for key, item in value.items():
            if is_config and (key in LEGACY_MARKET_FIELDS or key == "market_period_selection"):
                continue
            if key == "sex" and "modeled_death_age" in value:
                # Added to Person in 4.7.0 and absent from frozen inputs. The financial core never reads it, and
                # the generic reference persons keep the None default; the death ages it feeds remain compared.
                assert item is None, f"Unexpected sex in reference person inputs: {item}"
            elif key == "historical_data_multiplier":
                # Removed with the market assumptions redesign; frozen sessions used only the neutral value.
                assert item == 100.0, f"Unexpected frozen historical data multiplier: {item}"
            elif is_config and key in REMOVED_CSV_FIELDS:
                assert item == REMOVED_CSV_FIELDS[key], f"Unexpected frozen CSV export setting: {key}={item}"
            elif key in {"annotation_strings", "scenario_explorer_annotations"}:
                # Plot annotation text is presentation, not a financial input; its inflation wording changed.
                pass
            elif key in {"household_eq_target", "household_bd_target", "household_cs_target"}:
                assert item is None, f"Unexpected prepared allocation in frozen inputs: {key}={item}"
            elif key == "qcd_settings":
                for owner in ("husband", "wife"):
                    assert item[owner] == dict(enabled=False, mode="Fixed Amount", amount=0.0,
                                               percent=0.0, start_age=70.5, end_age=None)

                assert set(item) == {"husband", "wife"}
            elif is_config and key == "root":
                assert item is None
            elif is_config and key in portfolio_inputs:
                assert item == portfolio_inputs[key], f"Redundant portfolio differs from explicit inputs: {key}"
            elif key == "sim_initial_allocation_mode" and item in {
                    "none", "dont-rebalance", "maintain-current-allocation"}:
                projected[key] = "original-allocation"
            elif key in {"historical_asset_returns_file", "historical_inflation_file"} and isinstance(item, str):
                # The synthetic v1 CSV inputs have lossless JSON copies for the JSON historical loaders.
                projected[key] = LEGACY_DEFAULT_HISTORICAL_FILES.get(item, item).replace("\\", "/").replace(".csv", ".json")
            else:
                projected[key] = _without_legacy_allocation_defaults(item, portfolio_inputs)
        return projected
    if isinstance(value, list):
        return [_without_legacy_allocation_defaults(item, portfolio_inputs) for item in value]
    return value


def _without_removed_csv_fields(saved):
    """Drop the removed CSV export settings from saved inputs after checking that they held the neutral values."""
    if isinstance(saved, dict):
        projected = {}
        for key, item in saved.items():
            if key in REMOVED_CSV_FIELDS:
                assert item == REMOVED_CSV_FIELDS[key], f"Unexpected saved CSV export setting: {key}={item}"
            else:
                projected[key] = _without_removed_csv_fields(item)
        return projected
    if isinstance(saved, list):
        return [_without_removed_csv_fields(item) for item in saved]
    return saved


def _without_default_person_sex(inputs):
    """Frozen market inputs predate Person.sex, which the core never reads; reference persons keep None."""
    stripped = copy.deepcopy(inputs)
    for owner in ("husband", "wife"):
        assert stripped[owner].pop("sex") is None, owner
    return stripped


# Result arrays added for the redesigned Simulation Summary. Every reference before investment_distribution_redesign predates them.
SUMMARY_REPORTING_FIELDS = ("investment_gains", "portfolio_deposits", "portfolio_withdrawals", "taxable_special_income")


def _reference_additions(name):
    """Fields the approved reference of a case predates. The latest generation contains every field."""
    if name in INVESTMENT_TIMING_CASES:
        return ()
    return SUMMARY_REPORTING_FIELDS


@pytest.fixture(scope="module")
def manifest():
    document = read_json(DATA / "manifest.json")
    assert document["format_version"] == 1
    assert document["comparison"] == dict(atol=ATOL, rtol=RTOL)
    assert set(document["cases"]) == set(CASES)
    return document


def _run_case_with_unrounded_irmaa_thresholds(name):
    """Run a case under the current RMD rule with the 2026 financial data, full Social Security inclusion, withdrawal
    base, survivor deposits and schema 1 state tax in force when the references were approved, and the 4.7.0
    unrounded IRMAA thresholds."""
    with legacy_2026_financial_data(), legacy_full_social_security_inclusion(), legacy_percentage_inflation_withdrawal_base(), \
            legacy_survivor_couple_deposits(), legacy_schema1_state_tax():
        return run_case(name)


def _run_case_with_approved_financial_data(name):
    """As above, with the rounded IRMAA thresholds in force when the references were approved."""
    with legacy_rounded_irmaa_thresholds():
        return _run_case_with_unrounded_irmaa_thresholds(name)


@pytest.fixture(scope="module")
def current_results():
    # A broken withdrawal case must not prevent expense cases from being compared.
    return lru_cache(maxsize=None)(_run_case_with_approved_financial_data)


@pytest.fixture(scope="module")
def unrounded_threshold_results():
    """current_results without the IRMAA threshold rounding pin."""
    return lru_cache(maxsize=None)(_run_case_with_unrounded_irmaa_thresholds)


@pytest.fixture(scope="module")
def current_data_results():
    """Current RMD rule with the bundled (2027) financial data, as production runs before SURV-01 and C1."""
    return lru_cache(maxsize=None)(_run_case_with_approved_survivor_deposits)


def _run_case_with_approved_survivor_deposits(name):
    with legacy_survivor_couple_deposits(), legacy_schema1_state_tax():
        return run_case(name)


@pytest.fixture(scope="module")
def production_results():
    """Production behavior, including SURV-01 and the C1 R6 state tax."""
    return lru_cache(maxsize=None)(run_case)


def _run_case_with_approved_state_tax(name):
    with legacy_schema1_state_tax():
        return run_case(name)


@pytest.fixture(scope="module")
def approved_state_tax_results():
    """Production behavior except C1: the schema 1 state tax in force when the references were approved."""
    return lru_cache(maxsize=None)(_run_case_with_approved_state_tax)


def _run_case_with_full_social_security_inclusion(name):
    with legacy_full_social_security_inclusion(), legacy_percentage_inflation_withdrawal_base(), \
            legacy_survivor_couple_deposits(), legacy_schema1_state_tax():
        return run_case(name)


@pytest.fixture(scope="module")
def full_inclusion_data_results():
    """Bundled (2027) financial data with the approved full federal inclusion of gross Social Security and the approved
    withdrawal base."""
    return lru_cache(maxsize=None)(_run_case_with_full_social_security_inclusion)


def _run_case_with_approved_withdrawal_base(name):
    with legacy_percentage_inflation_withdrawal_base(), legacy_survivor_couple_deposits(), legacy_schema1_state_tax():
        return run_case(name)


@pytest.fixture(scope="module")
def approved_withdrawal_base_results():
    """Production behavior except CF-02, SURV-01 and C1: bundled data and provisional-income taxation with the approved
    withdrawal base, survivor deposits and schema 1 state tax."""
    return lru_cache(maxsize=None)(_run_case_with_approved_withdrawal_base)


def _run_case_with_approved_rmd_start_age(name):
    """Run a case under the universal starting age in force when the references were approved."""
    calls = []

    def approved_start_age(start_year, initial_age):
        calls.append((start_year, initial_age))
        return APPROVED_REFERENCE_RMD_START_AGE

    with patch.object(run_sim_core, "determine_rmd_start_age", approved_start_age), legacy_2026_financial_data(), \
            legacy_full_social_security_inclusion(), legacy_percentage_inflation_withdrawal_base(), \
            legacy_survivor_couple_deposits(), legacy_schema1_state_tax(), legacy_rounded_irmaa_thresholds():
        result = run_case(name)
    assert calls, f"{name}: the core no longer determines RMD starting ages through run_sim_core"
    return result


def run_approved_reference_case(name):
    """Run a case exactly as the complete-core comparison does. The capture tool uses this to re-capture references."""
    if name in UNIVERSAL_73_REFERENCE_CASES:
        return _run_case_with_approved_rmd_start_age(name)
    return _run_case_with_approved_financial_data(name)


@pytest.fixture(scope="module")
def approved_rule_results():
    return lru_cache(maxsize=None)(_run_case_with_approved_rmd_start_age)


def _household(name, inputs):
    """Return the start year and both initial ages actually supplied to a case."""
    if name.startswith("s6_"):
        truth = inputs["session"]["truth"]
        return inputs["resolved_config"]["start_year"], truth["husband"]["age"], truth["wife"]["age"]
    return inputs["sim_config"]["start_year"], inputs["husband"]["age"], inputs["wife"]["age"]


def _extend_with_full_inclusion_fields(expected):
    """Under full inclusion every gross benefit dollar is taxable and no tax-exempt interest is modeled, so the 4.7.0
    fields follow from approved outputs: taxable Social Security is gross Social Security and federal AGI is MAGI."""
    expected["taxable_social_security"] = expected["breakdown_by_class"]["ss"].copy()
    expected["federal_agi"] = expected["magi"].copy()


def _extend_with_rmd_reinvestment_fields(name, expected):
    """Derive both fields without production output. Expense Mode reports zero. In Withdrawal Mode, the gross schedule of
    these funded households is the approved household withdrawal plus the taxable RMD, or the configured fixed amount."""
    assert not expected.keys() & {"scheduled_withdrawal", "reinvested_rmd"}, f"{name}: fields already captured"
    inputs = read_json(DATA / "inputs" / f"{name}.json")
    config = inputs.get("sim_config", inputs.get("resolved_config"))
    scheduled = np.zeros_like(expected["taxes"])
    retired = np.zeros(scheduled.shape, dtype=bool)
    if not config["always_use_expense_mode"]:
        # Every case budgets expenses, which only Expense Mode reports.
        retired = (expected["expense_amt"] == 0) & (expected["husband_alive"] | expected["wife_alive"])
        retired[:, 0] = False
    distributed = expected["taxable_rmd_husband"] + expected["taxable_rmd_wife"]
    mode = config["retirement_withdraw_mode"]
    if np.any(retired) and mode != "Off":
        if mode == "Fixed Dollar Amount":
            scheduled[retired] = config["retirement_withdraw_dollars"]
        else:
            assert mode == "Percentage + Inflation", f"{name}: unsupported strategy {mode}"
            first = int(np.argmax(np.any(retired, axis=0)))
            growth = 1.0
            if config["inflation_mode"] != "real":
                growth += _effective_market_inputs(config)["constant_inflation"]
            opening_schedule = expected["breakdown_by_class"]["withdrawal"][:, first] + distributed[:, first]
            for year in range(first, scheduled.shape[1]):
                scheduled[:, year] = np.where(retired[:, year], opening_schedule * growth ** (year - first), 0.0)
    # The approved outputs counted a distribution above the schedule as spending. None had such cash after its obligations.
    excess = np.where(retired, np.maximum(distributed - scheduled, 0.0), 0.0)
    assert not np.any(np.minimum(excess, np.maximum(expected["net_profit"], 0.0)) > ATOL), f"{name}: reinvestable RMD"
    expected["scheduled_withdrawal"] = scheduled
    expected["reinvested_rmd"] = np.zeros_like(scheduled)


def _reference_before_investment_timing(name, entry):
    """Load the outputs approved before the investment timing redesign, with the documented schema projections."""
    if name in MARKET_ASSUMPTIONS_CASES:
        market_entry = read_json(MARKET_ASSUMPTIONS_DATA / "manifest.json")["cases"][name]
        expected = load_reference(MARKET_ASSUMPTIONS_DATA, name, market_entry)
    else:
        directory = DATA
        if name in REVISED_CASES:
            directory = ALLOCATION_DATA
        expected = load_reference(directory, name, entry)
        for owner in ("husband", "wife"):
            expected["qcd_" + owner] = np.zeros_like(expected["rmd_" + owner])
            expected["qcd_rmd_offset_" + owner] = np.zeros_like(expected["rmd_" + owner])
            expected["taxable_rmd_" + owner] = expected["rmd_" + owner].copy()
    _extend_with_full_inclusion_fields(expected)
    _extend_with_rmd_reinvestment_fields(name, expected)
    if name.startswith("s5_"):
        expected["total_assets"] = expected["total_assets"] - expected["real_estate"]
        expected["real_estate"] = np.zeros_like(expected["real_estate"])
    return expected


def _load_recaptured_reference(directory, name, entry):
    """Load outputs captured with the current schema. The fields synthesized for older references are captured, and must
    still agree with the disabled QCDs and the pinned full Social Security inclusion."""
    expected = load_reference(directory, name, entry)
    for owner in ("husband", "wife"):
        assert not np.any(expected["qcd_" + owner]) and not np.any(expected["qcd_rmd_offset_" + owner]), owner
        np.testing.assert_array_equal(expected["taxable_rmd_" + owner], expected["rmd_" + owner], strict=True)
    np.testing.assert_array_equal(expected["taxable_social_security"], expected["breakdown_by_class"]["ss"], strict=True)
    np.testing.assert_array_equal(expected["federal_agi"], expected["magi"], strict=True)
    captured = {}
    if directory in (INVESTMENT_DISTRIBUTION_DATA, DEATH_SNAPSHOT_DATA):
        for field in ("scheduled_withdrawal", "reinvested_rmd"):
            captured[field] = expected.pop(field)
    _extend_with_rmd_reinvestment_fields(name, expected)
    for field, values in captured.items():
        np.testing.assert_allclose(values, expected[field], rtol=RTOL, atol=ATOL, err_msg=f"{name}.{field}")
        expected[field] = values
    if name.startswith("s5_"):
        assert not np.any(expected["real_estate"]), f"{name}: Historical Windows exclude real estate"
    return expected


def _expected_reference(name, entry):
    """Load the outputs currently approved for a case under the universal age-73 RMD rule. CF-01 is the exception: its
    test compares s3_expenses with the outputs that preceded it."""
    if name in DEATH_SNAPSHOT_CASES:
        snapshot_entry = read_json(DEATH_SNAPSHOT_DATA / "manifest.json")["cases"][name]
        return _load_recaptured_reference(DEATH_SNAPSHOT_DATA, name, snapshot_entry)
    if name in INVESTMENT_TIMING_CASES:
        distribution_entry = read_json(INVESTMENT_DISTRIBUTION_DATA / "manifest.json")["cases"][name]
        return _load_recaptured_reference(INVESTMENT_DISTRIBUTION_DATA, name, distribution_entry)
    return _reference_before_investment_timing(name, entry)


def _year_columns_before(tree, column):
    """Restrict every per-year (path, year) array to the year columns before column."""
    if isinstance(tree, dict):
        restricted = {}
        for key, value in tree.items():
            restricted[key] = _year_columns_before(value, column)
        return restricted
    if isinstance(tree, np.ndarray) and tree.ndim == 2:
        return tree[:, :column].copy()
    return tree


def _with_portable_paths(inputs):
    """Compare the workspace-relative historical file names independently of the platform path separator."""
    portable = copy.deepcopy(inputs)
    if "sim_config" in portable:
        for key in ("historical_asset_returns_file", "historical_inflation_file"):
            portable["sim_config"][key] = portable["sim_config"][key].replace("\\", "/")
    return portable


def _recaptured_entry(directory, cases, name, inputs, frozen_inputs, approved_entry):
    """Validate a re-captured manifest and inputs against the frozen scenario and return its case entry."""
    recaptured_manifest = read_json(directory / "manifest.json")
    assert recaptured_manifest["format_version"] == 1
    assert recaptured_manifest["comparison"] == dict(atol=ATOL, rtol=RTOL)
    assert recaptured_manifest["approved_financial_data"] is True
    assert set(recaptured_manifest["cases"]) == set(cases)
    recaptured_inputs = _without_removed_csv_fields(read_json(directory / "inputs" / f"{name}.json"))
    assert _with_portable_paths(recaptured_inputs) == _with_portable_paths(inputs), name
    assert _without_legacy_allocation_defaults(recaptured_inputs) == _without_legacy_allocation_defaults(frozen_inputs), name
    recaptured_entry = recaptured_manifest["cases"][name]
    for field in ("start_year", "requested_years", "boundary", "path_count", "retained_year_count"):
        assert recaptured_entry[field] == approved_entry[field], f"{name}: {field} changed"
    return recaptured_entry


def _investment_entry(directory, name, inputs, frozen_inputs, approved_entry, cases=INVESTMENT_TIMING_CASES):
    """Validate an investment timing, distribution or death snapshot capture, which changes neither the activation contract nor the pinned RMD rule."""
    entry = _recaptured_entry(directory, cases, name, inputs, frozen_inputs, approved_entry)
    assert entry["activation"] == approved_entry["activation"], f"{name}: activation contract changed"
    pinned_age = None
    if name in UNIVERSAL_73_REFERENCE_CASES:
        pinned_age = APPROVED_REFERENCE_RMD_START_AGE
    assert entry["pinned_rmd_start_age"] == pinned_age, f"{name}: captured under a different RMD rule"
    return entry


@pytest.mark.parametrize("name", CASES)
def test_complete_core_matches_accepted_reference(name, manifest, current_results, approved_rule_results):
    if name in UNIVERSAL_73_REFERENCE_CASES:
        actual, inputs = approved_rule_results(name)
    else:
        actual, inputs = current_results(name)
    frozen_inputs = read_json(DATA / "inputs" / f"{name}.json")
    if name.startswith("s6_"):
        # New explicit settings ownership, with the same approved effective flag.
        snapshots = frozen_inputs["session"]["snapshots"]
        baseline_rebalance = snapshots["baseline_retirement_snapshots"]["rebalance_every_year"]
        assert baseline_rebalance is True
        assert snapshots["retirement_snapshots"]["rebalance_every_year"] is True
        frozen_inputs["session"]["truth"]["simulation_settings"]["rebalance_every_year"] = baseline_rebalance

    assert _without_legacy_allocation_defaults(inputs) == _without_legacy_allocation_defaults(frozen_inputs), name
    entry = manifest["cases"][name]
    if name in TAX_FUNDING_CLOSURE_CASES:
        entry = _recaptured_entry(TAX_FUNDING_CLOSURE_DATA, TAX_FUNDING_CLOSURE_CASES, name, inputs, frozen_inputs, entry)
    elif name in INVESTMENT_TIMING_CASES:
        _investment_entry(INVESTMENT_TIMING_DATA, name, inputs, frozen_inputs, entry)
        entry = _investment_entry(INVESTMENT_DISTRIBUTION_DATA, name, inputs, frozen_inputs, entry)
        if name in DEATH_SNAPSHOT_CASES:
            entry = _investment_entry(DEATH_SNAPSHOT_DATA, name, inputs, frozen_inputs, entry, DEATH_SNAPSHOT_CASES)
    checks = activation_checks(name, actual)
    assert all(checks.values()), f"{name}: inactive mechanisms: {[k for k, v in checks.items() if not v]}"
    assert checks == entry["activation"], f"{name}: activation contract changed"
    if name in MARKET_ASSUMPTIONS_CASES:
        market_manifest = read_json(MARKET_ASSUMPTIONS_DATA / "manifest.json")

        assert market_manifest["format_version"] == 1
        assert market_manifest["comparison"] == dict(atol=ATOL, rtol=RTOL)
        assert set(market_manifest["cases"]) == set(MARKET_ASSUMPTIONS_CASES)

        market_inputs = _without_removed_csv_fields(read_json(MARKET_ASSUMPTIONS_DATA / "inputs" / f"{name}.json"))
        assert _without_default_person_sex(inputs) == market_inputs, name

        market_entry = market_manifest["cases"][name]

        for field in ("activation", "start_year", "requested_years", "boundary",
                      "path_count", "retained_year_count"):
            assert market_entry[field] == entry[field], f"{name}: {field} changed"

    if name in TAX_FUNDING_CLOSURE_CASES:
        expected = _load_recaptured_reference(TAX_FUNDING_CLOSURE_DATA, name, entry)
    else:
        expected = _expected_reference(name, entry)

    assert actual["total_assets"].shape == (entry["path_count"], entry["retained_year_count"])
    compare_core(actual, expected, case=name, start_year=entry["start_year"],
                 historical_windows=expected["historical_window_start_year"], additions=_reference_additions(name))


@pytest.mark.parametrize("name", DEATH_SNAPSHOT_CASES)
def test_death_snapshot_change_removes_only_its_own_year_of_inflation(name, manifest, approved_rule_results):
    """Verify the current references and the simulator against the outputs they replaced, which stay unchanged.

    The replaced outputs deflated the final snapshot by the inflation of a year with no activity. Every balance in that
    column now keeps the preceding year's factor. Every other reference value must be an exact copy."""
    actual, inputs = approved_rule_results(name)
    entry = manifest["cases"][name]
    previous_entry = read_json(INVESTMENT_DISTRIBUTION_DATA / "manifest.json")["cases"][name]
    previous = _load_recaptured_reference(INVESTMENT_DISTRIBUTION_DATA, name, previous_entry)
    updated = _expected_reference(name, entry)
    expected = copy.deepcopy(previous)
    last = entry["retained_year_count"] - 1
    assert np.all(expected["terminal_year"] == entry["start_year"] + last)
    if name.startswith("s5_"):
        rates = {}
        with (DATA / "historical" / "inflation.csv").open(encoding="utf-8") as source:
            for row in csv.reader(source):
                if row[0].strip().isdigit():
                    rates[int(row[0])] = float(row[1]) / 100
        inflation = np.array([rates[int(start) + last - 1] for start in expected["historical_window_start_year"]])
    else:
        inflation = np.full(entry["path_count"], 0.025)

    balances = ["total_assets", "cash", "bonds", "real_estate"]
    for account in ("pre_tax", "post_tax", "roth", "hsa"):
        for part in ("assets", "equity", "bonds", "cash"):
            balances.append(f"{account}_{part}")
    for field in balances:
        expected[field][:, last] *= 1 + inflation
    for result in (updated, actual):
        compare_core(result, expected, case=name, start_year=entry["start_year"],
                     historical_windows=expected["historical_window_start_year"], additions=_reference_additions(name))

    # Outside those balances the updated reference is identical to the previous one, bit for bit.
    assert np.all(updated["total_assets"][inflation != 0, last] != previous["total_assets"][inflation != 0, last])
    for field in balances:
        updated[field][:, last] = previous[field][:, last]
    updated_arrays, previous_arrays = {}, {}
    assert describe_tree(updated, updated_arrays) == describe_tree(previous, previous_arrays)
    for field, values in previous_arrays.items():
        assert updated_arrays[field].tobytes() == values.tobytes(), f"{name}.{field}"


def test_cf01_funds_only_the_taxes_the_approved_s3_expenses_reference_left_unpaid(manifest, current_results):
    """Verify the approved CF-01 change against the frozen s3_expenses outputs, without regenerating them."""
    name = "s3_expenses"
    actual, inputs = current_results(name)
    entry = manifest["cases"][name]
    expected = _expected_reference(name, entry)
    frozen_inputs = read_json(DATA / "inputs" / f"{name}.json")
    assert _without_legacy_allocation_defaults(inputs) == _without_legacy_allocation_defaults(frozen_inputs)

    # The starting state is unchanged.
    compare_core(_year_columns_before(actual, 1), _year_columns_before(expected, 1), case=name, start_year=entry["start_year"],
                 additions=SUMMARY_REPORTING_FIELDS)
    np.testing.assert_array_equal(actual["expense_amt"], expected["expense_amt"], strict=True)

    # The approved outputs left emergency-withdrawal taxes unpaid in years 1 and 2 while enough assets remained.
    assert np.all(expected["final_tax_delta_uncovered"][0, 1:3] > 0)
    assert np.all(expected["total_assets"][0, 1:3] > expected["final_tax_delta_uncovered"][0, 1:3])

    # CF-01 now funds every incremental tax, and the funding gap is only uncovered spending.
    np.testing.assert_array_equal(actual["final_tax_delta_uncovered"], np.zeros_like(expected["final_tax_delta_uncovered"]))
    np.testing.assert_allclose(actual["final_tax_delta_deducted"], actual["final_tax_delta"], rtol=0, atol=1e-9)
    np.testing.assert_allclose(actual["funding_gap"], actual["uncovered_expense"], rtol=0, atol=1e-9)

    # Year 1 differs from the approved state only by the one closure withdrawal, which equals the funded tax delta.
    closure = actual["emergency_pre_tax_used"][0, 1] - expected["emergency_pre_tax_used"][0, 1]
    assert closure == pytest.approx(actual["final_tax_delta"][0, 1], rel=0, abs=1.0)
    assert closure > expected["final_tax_delta_uncovered"][0, 1]
    for key in ("cash_flow_shortfall", "magi"):
        assert actual[key][0, 1] == pytest.approx(expected[key][0, 1] + closure, rel=0, abs=1e-6), key
    for key in ("pre_tax_assets", "total_assets"):
        assert actual[key][0, 1] == pytest.approx(expected[key][0, 1] - closure, rel=0, abs=1e-6), key
    tax_increase = actual["final_tax_delta"][0, 1] - expected["final_tax_delta"][0, 1]
    assert actual["taxes"][0, 1] == pytest.approx(expected["taxes"][0, 1] + tax_increase, rel=0, abs=1e-6)

    # Funding taxes is the only activation difference. The approved contract required uncovered taxes; the current
    # one requires deducted taxes and none uncovered, and the approved outputs fail exactly those two checks.
    current_checks = activation_checks(name, actual)
    approved_checks = activation_checks(name, expected)
    assert entry["activation"]["final_tax_delta_uncovered"] is True
    replaced = {"final_tax_delta_deducted", "final_tax_delta_fully_funded"}
    assert set(current_checks) == (set(entry["activation"]) - {"final_tax_delta_uncovered"}) | replaced
    assert all(current_checks.values())
    for mechanism in replaced:
        assert approved_checks[mechanism] is False, mechanism
    for mechanism, active in entry["activation"].items():
        if mechanism != "final_tax_delta_uncovered":
            assert current_checks[mechanism] == active, f"{name}: {mechanism}"
            assert approved_checks[mechanism] == active, f"{name}: {mechanism}"


@pytest.mark.parametrize("change,message", [
    ("missing", "missing=.*added="), ("added", "missing=.*added="), ("renamed", "missing=.*added="),
    ("addition missing", "investment_gains"), ("addition misshapen", "investment_gains: shape"),
    ("addition not finite", "investment_gains: not finite"), ("protected value", "s3_withdrawals.taxes: 1 mismatches")])
def test_reference_comparison_rejects_any_other_change(change, message, manifest):
    name = "s3_withdrawals"
    entry = manifest["cases"][name]
    expected = _expected_reference(name, entry)
    actual = copy.deepcopy(expected)
    for field in SUMMARY_REPORTING_FIELDS:
        actual[field] = np.zeros_like(expected["taxes"])
    compare_core(actual, expected, case=name, start_year=entry["start_year"], additions=SUMMARY_REPORTING_FIELDS)
    if change in ("missing", "renamed"):
        del actual["reinvested_rmd"]
    if change in ("added", "renamed"):
        actual["unapproved_result"] = np.zeros_like(expected["taxes"])
    if change == "addition missing":
        del actual["investment_gains"]
    if change == "addition misshapen":
        actual["investment_gains"] = actual["investment_gains"][:, 1:]
    if change == "addition not finite":
        actual["investment_gains"][0, 1] = np.nan
    if change == "protected value":
        actual["taxes"][0, 1] += 1e-6
    with pytest.raises(AssertionError, match=message):
        compare_core(actual, expected, case=name, start_year=entry["start_year"], additions=SUMMARY_REPORTING_FIELDS)


@pytest.mark.parametrize("name", CASES)
def test_summary_reporting_fields_reconcile_the_frozen_balances(name, manifest, current_results, approved_rule_results):
    """Derive all four arrays from the other approved balances and flows. Investment gains are what the other flows leave unexplained."""
    if name in UNIVERSAL_73_REFERENCE_CASES:
        actual, inputs = approved_rule_results(name)
    else:
        actual, inputs = current_results(name)

    def frozen(case):
        if case in TAX_FUNDING_CLOSURE_CASES:
            entry = read_json(TAX_FUNDING_CLOSURE_DATA / "manifest.json")["cases"][case]
            return _load_recaptured_reference(TAX_FUNDING_CLOSURE_DATA, case, entry)
        return _expected_reference(case, manifest["cases"][case])

    def financial_assets(core):
        return core["pre_tax_assets"] + core["post_tax_assets"] + core["roth_assets"] + core["hsa_assets"]

    reference = frozen(name)
    flows = reference["breakdown_by_class"]
    config = inputs.get("sim_config", inputs.get("resolved_config"))
    assert all(stream["taxable"] for stream in config["special_income_streams"])
    np.testing.assert_allclose(actual["taxable_special_income"], flows["special_income"], rtol=RTOL, atol=ATOL)

    # The nominal twin of a real-dollar case supplies the frozen price level of every path and year.
    price_level = np.ones_like(reference["taxes"])
    if name.endswith("_real"):
        price_level = financial_assets(frozen(name.replace("_real", "_nominal"))) / financial_assets(reference)
        assert np.all(price_level[:, -1] > 1.05)

    roth = reference["roth_ira_contributions"] + reference["roth_workplace_contributions"]
    charity = reference["qcd_husband"] + reference["qcd_wife"]
    withdrawals = charity + flows["rmd"] + reference["hsa_qualified_withdrawals"] + reference["cash_flow_shortfall"]
    surplus = np.maximum(reference["net_profit"] + reference["hsa_qualified_withdrawals"], 0.0)
    retired = np.zeros(withdrawals.shape, dtype=bool)
    if not config["always_use_expense_mode"]:
        # Every case budgets expenses, which only Expense Mode reports.
        retired = reference["expense_amt"] == 0
    withdrawals = np.where(retired, charity + flows["rmd"] + flows["withdrawal"] + roth + flows["tax_funding_withdrawal"], withdrawals)
    surplus[retired] = 0.0
    deposits = reference["ira_401k"] + reference["hsa_total_contributions"] + roth + surplus

    # Tax funding within its one-dollar tolerance is withdrawn and redeposited, which approved outputs report net.
    redeposited = actual["portfolio_deposits"] - deposits
    assert np.all(redeposited > -1e-6) and np.all(redeposited < 1.0 + 1e-6)
    np.testing.assert_allclose(actual["portfolio_withdrawals"], withdrawals + redeposited, rtol=0, atol=1e-6)
    balances = financial_assets(reference)
    change = balances[:, 1:] - balances[:, :-1] * price_level[:, :-1] / price_level[:, 1:]
    gains = change + reference["fund_expenses"][:, 1:] - deposits[:, 1:] + withdrawals[:, 1:]
    # Untrimmed results are empty after the terminal year.
    end = int(reference["effective_end_index"][0])
    np.testing.assert_allclose(actual["investment_gains"][:, 1:end + 1], gains[:, :end], rtol=0, atol=1e-5)
    for field in SUMMARY_REPORTING_FIELDS:
        assert np.all(actual[field][:, 0] == 0), field


def test_every_case_with_investment_returns_uses_the_investment_timing_references():
    affected = []
    for name in CASES:
        inputs = read_json(DATA / "inputs" / f"{name}.json")
        effective = _effective_market_inputs(inputs.get("sim_config", inputs.get("resolved_config")))
        if any(effective["deterministic_returns"][:3]) or any(effective["monte_carlo_means"]):
            affected.append(name)
    assert tuple(affected) == INVESTMENT_TIMING_CASES


# Results the investment timing redesign can never change: mortality, scheduled income, contributions and their payroll
# taxes, configured expenses and the baseline Medicare cost. None depends on a portfolio balance.
TIMING_INDEPENDENT_FIELDS = ("year", "terminal_year", "effective_end_index", "husband_alive", "wife_alive",
    "husband_death_event", "wife_death_event", "survivor_state", "survivor_expense_factor", "filing_status_single",
    "breakdown_by_class.work", "breakdown_by_class.ss", "breakdown_by_class.pension", "breakdown_by_class.annuity",
    "breakdown_by_class.special_income", "breakdown_by_class.roth_conversion", "roth_conversions",
    "employee_401k_contributions", "hsa_employee_contributions", "hsa_employer_contributions", "hsa_total_contributions",
    "roth_ira_contributions", "roth_workplace_contributions", "expense_amt", "payroll_tax", "social_security_payroll_tax",
    "medicare_tax", "additional_medicare_tax", "medicare_cost", "medicare_cost_husband", "medicare_cost_wife")

# In the first projected year these depend only on the opening balances and that year's returns, which the redesign keeps.
OPENING_BALANCE_FIELDS = ("bond_interest", "cash_interest", "qualified_equity_distributions", "rmd_husband", "rmd_wife",
    "taxable_rmd_husband", "taxable_rmd_wife", "gross_income", "taxable_ordinary_income", "magi", "federal_agi",
    "federal_ordinary_tax", "federal_qualified_dividend_tax", "state_income_tax", "taxes", "irmaa", "irmaa_lookback_magi")


# In the first projected year these follow from the opening balances and returns, and no taxable distribution enters them.
DISTRIBUTION_INDEPENDENT_FIELDS = ("rmd_husband", "rmd_wife", "taxable_rmd_husband", "taxable_rmd_wife", "fund_expenses", "real_estate",
    "irmaa", "irmaa_lookback_magi", "pre_tax_assets", "roth_assets", "hsa_assets")


def _run_case_recording_market_paths(name, run):
    """Run a case and return its results with the annual (path, year) returns of stocks, bonds and cash that reached the core."""
    paths = []
    overlay = monteCarloEngine.apply_sequence_risk_overlay

    def record(**kwargs):
        path, metadata = overlay(**kwargs)
        paths.append([np.array(path[series], dtype=float) for series in ("eq", "bd", "cs")])
        return path, metadata

    with patch.object(monteCarloEngine, "apply_sequence_risk_overlay", record):
        core, inputs = run(name)
    # The core requests the paths first. Later requests belong to secondary runs without taxes or fees.
    return core, inputs, np.array(paths[:core["total_assets"].shape[0]]).transpose(1, 0, 2)


@pytest.mark.parametrize("name", INVESTMENT_TIMING_CASES)
def test_investment_timing_preserves_everything_the_previous_references_fixed_before_growth(name, manifest):
    """Verify each approved investment change against the outputs it replaced: first the timing, then the distributions."""
    entry = manifest["cases"][name]
    start_year = entry["start_year"]
    timing_entry = read_json(INVESTMENT_TIMING_DATA / "manifest.json")["cases"][name]
    timing = _load_recaptured_reference(INVESTMENT_TIMING_DATA, name, timing_entry)
    previous = _reference_before_investment_timing(name, entry)
    windows = previous["historical_window_start_year"]
    # The opening state is unchanged, in every field.
    compare_core(_year_columns_before(timing, 1), _year_columns_before(previous, 1), case=name, start_year=start_year, historical_windows=windows)
    for field in TIMING_INDEPENDENT_FIELDS:
        np.testing.assert_allclose(_field(timing, field), _field(previous, field), rtol=RTOL, atol=ATOL, err_msg=f"{name}.{field}")
    # Interest, dividends, required distributions and the taxes on them still follow from the same opening balances.
    for field in OPENING_BALANCE_FIELDS:
        np.testing.assert_allclose(_field(timing, field)[:, 1], _field(previous, field)[:, 1], rtol=RTOL, atol=ATOL,
                                   err_msg=f"{name}.{field}")
    # Moving household cash after growth changes the first closing balance of every path.
    assert np.all(np.abs(timing["total_assets"][:, 1] - previous["total_assets"][:, 1]) > 1.0), name

    # The distribution change keeps the opening state and every scheduled result, in the current simulation.
    run = _run_case_with_approved_financial_data
    if name in UNIVERSAL_73_REFERENCE_CASES:
        run = _run_case_with_approved_rmd_start_age
    actual, inputs, returns = _run_case_recording_market_paths(name, run)
    compare_core(_year_columns_before(actual, 1), _year_columns_before(timing, 1), case=name, start_year=start_year,
                 historical_windows=windows, additions=SUMMARY_REPORTING_FIELDS)
    for field in TIMING_INDEPENDENT_FIELDS:
        np.testing.assert_allclose(_field(actual, field), _field(timing, field), rtol=RTOL, atol=ATOL, err_msg=f"{name}.{field}")
    for field in DISTRIBUTION_INDEPENDENT_FIELDS:
        np.testing.assert_allclose(actual[field][:, 1], timing[field][:, 1], rtol=RTOL, atol=ATOL, err_msg=f"{name}.{field}")

    # Each first-year distribution is its rate less the fee on the grown balance, times the frozen opening balance.
    config = inputs.get("sim_config", inputs.get("resolved_config"))
    assert config["use_fund_expenses"] and config["fund_expense"] > 0
    effective = _effective_market_inputs(config)
    price_level = 1.0
    if config["inflation_mode"] == "real":
        price_level += effective["constant_inflation"]
        if name.startswith("s5_"):
            history = read_json(DATA / "historical/inflation.json")
            rates = {row[0]: row[1] / 100 for row in history["data"]}
            price_level = 1 + np.array([rates[year] for year in windows])
    stock, bond, cash = returns[:, :, 1]
    changes = []
    for field, balance, former, rate, annual in (
            ("qualified_equity_distributions", "post_tax_equity", config["post_tax_equity_dividend_yield"], config["post_tax_equity_dividend_yield"], stock),
            ("bond_interest", "post_tax_bonds", np.maximum(bond, 0), effective["deterministic_returns"][1], bond),
            ("cash_interest", "post_tax_cash", np.maximum(cash, 0), cash, cash)):
        opening = timing[balance][:, 0] / price_level
        net = np.maximum(rate - config["fund_expense"] * (1 + annual), 0)
        np.testing.assert_allclose(timing[field][:, 1], opening * former, rtol=RTOL, atol=ATOL, err_msg=f"{name}.{field}")
        np.testing.assert_allclose(actual[field][:, 1], opening * net, rtol=RTOL, atol=ATOL, err_msg=f"{name}.{field}")
        changes.append(opening * (net - former))
    change = sum(changes)
    assert np.all(np.abs(change) > 1.0), name
    # Household cash is untouched, so the change reaches taxable income, its tax and, through that tax alone, wealth.
    for field in ("gross_income", "magi", "federal_agi"):
        np.testing.assert_allclose(actual[field][:, 1] - timing[field][:, 1], change, rtol=0, atol=1e-6, err_msg=f"{name}.{field}")
    tax = actual["taxes"][:, 1] - timing["taxes"][:, 1]
    assert np.all(tax * change > 0) and np.all(np.abs(tax) < np.abs(change)), name
    np.testing.assert_allclose(actual["total_assets"][:, 1] - timing["total_assets"][:, 1], -tax, rtol=0, atol=1e-6, err_msg=name)


def test_variants_exercise_different_financial_results(current_results):
    for left, right in [
        ("s2_married_nominal", "s2_married_real"),
        ("s4_correlated", "s4_uncorrelated"),
        ("s5_historical_nominal", "s5_historical_real"),
        ("s6_baseline", "s6_modified"),
    ]:
        assert not np.array_equal(current_results(left)[0]["total_assets"],
                                  current_results(right)[0]["total_assets"]), (left, right)


@pytest.mark.parametrize("name", UNIVERSAL_73_REFERENCE_CASES)
def test_cohort_rule_changes_only_the_spouse_rmd_years_of_pinned_references(name, manifest, current_results):
    """Verify the approved 4.7.0 change against the frozen outputs, without regenerating them."""
    actual, inputs = current_results(name)
    start_year, husband_age, wife_age = _household(name, inputs)
    assert (start_year, husband_age, wife_age) == (2026, 68, 66)
    # You: estimated birth year 1958, starting age 73. Spouse: estimated birth year 1960, starting age 75.
    assert determine_rmd_start_age(start_year, husband_age) == 73
    assert determine_rmd_start_age(start_year, wife_age) == 75
    expected = _expected_reference(name, manifest["cases"][name])
    approved_first = 73 - wife_age
    cohort_first = 75 - wife_age
    assert np.all(expected["year"][:, approved_first] == 2033)

    # Under the approved universal age the Spouse's RMDs began at 73 (2033) and never earlier.
    assert np.all(expected["rmd_wife"][:, :approved_first] == 0)
    assert np.any(expected["rmd_wife"][:, approved_first] > 0)
    # Under the cohort rule there is no Spouse RMD at ages 73 or 74, in any path.
    assert np.all(actual["rmd_wife"][:, :cohort_first] == 0)
    assert np.all(actual["taxable_rmd_wife"][:, :cohort_first] == 0)
    assert np.all(actual["breakdown_by_class"]["rmd"][:, approved_first] == actual["rmd_husband"][:, approved_first])

    # Every result before the first affected year still matches the approved outputs at the reference tolerances.
    compare_core(_year_columns_before(actual, approved_first), _year_columns_before(expected, approved_first),
                 case=name, start_year=start_year, historical_windows=expected["historical_window_start_year"],
                 additions=_reference_additions(name))
    # You remain in the age-73 cohort: the first affected year's required distribution for You is unchanged.
    np.testing.assert_allclose(actual["rmd_husband"][:, approved_first], expected["rmd_husband"][:, approved_first],
                               rtol=RTOL, atol=ATOL)

    # Removing the Spouse's RMDs is the only activation difference.
    approved_checks = manifest["cases"][name]["activation"]
    current_checks = activation_checks(name, actual)
    for mechanism, active in approved_checks.items():
        if name.startswith("s2_") and mechanism == "rmd_wife":
            assert active is True and current_checks[mechanism] is False
        else:
            assert current_checks[mechanism] == active, f"{name}: {mechanism}"


def test_pinned_reference_cases_are_exactly_those_affected_by_the_cohort_rule(manifest, current_results,
                                                                             approved_rule_results):
    affected = []
    for name in CASES:
        current, current_inputs = current_results(name)
        approved, approved_inputs = approved_rule_results(name)
        assert current_inputs == approved_inputs, name
        start_year = manifest["cases"][name]["start_year"]
        try:
            compare_core(current, approved, case=name, start_year=start_year)
        except AssertionError:
            affected.append(name)
    assert tuple(affected) == UNIVERSAL_73_REFERENCE_CASES


# CF-02 changes only a Percentage + Inflation base first captured after simulation year 1. In s2 the household
# withdraws from year 2 (2028), when the Spouse reaches her retirement age of 68; every other case either uses
# expense mode throughout or another withdrawal mode.
CF02_AFFECTED_CASES = ("s2_married_nominal", "s2_married_real", "s2_married_raw")


@pytest.mark.parametrize("name", CASES)
def test_cf02_changes_only_results_from_a_delayed_percentage_inflation_first_withdrawal(name, manifest, current_data_results,
                                                                                         approved_withdrawal_base_results):
    """Verify the approved CF-02 correction against the pinned approved withdrawal base, without regenerating references."""
    current, current_inputs = current_data_results(name)
    approved, approved_inputs = approved_withdrawal_base_results(name)
    assert current_inputs == approved_inputs, name
    start_year = manifest["cases"][name]["start_year"]
    assert activation_checks(name, current) == activation_checks(name, approved), name
    if name not in CF02_AFFECTED_CASES:
        compare_core(current, approved, case=name, start_year=start_year)
        return
    assert current_inputs["sim_config"]["retirement_withdraw_mode"] == "Percentage + Inflation"
    withdrawal = current["breakdown_by_class"]["withdrawal"]
    first = int(np.argmax(np.any(withdrawal > 0, axis=0)))
    assert first == 2 and np.all(current["year"][:, first] == 2028)
    # The starting state of the first withdrawal year is unchanged.
    compare_core(_year_columns_before(current, first), _year_columns_before(approved, first), case=name, start_year=start_year)
    np.testing.assert_array_equal(current["total_assets"][:, first - 1], approved["total_assets"][:, first - 1], strict=True)
    # Removing the one year of inflation accumulated before the base was captured can only lower the withdrawal.
    approved_withdrawal = approved["breakdown_by_class"]["withdrawal"][:, first]
    assert np.all(withdrawal[:, first] < approved_withdrawal)
    assert np.all(current["post_tax_assets"][:, first] > approved["post_tax_assets"][:, first])
    # Scheduled income, mortality and expenses never depend on the withdrawal base.
    for field in FINANCIAL_DATA_INDEPENDENT_FIELDS:
        np.testing.assert_array_equal(_field(current, field), _field(approved, field), err_msg=f"{name}.{field}", strict=True)


# Results that do not depend on federal tax, payroll, QCD or Medicare parameters in the model: mortality and filing
# status, scheduled income and contributions, configured expenses, and the user-entered baseline Medicare cost.
FINANCIAL_DATA_INDEPENDENT_FIELDS = ("year", "terminal_year", "effective_end_index", "husband_alive", "wife_alive",
    "husband_death_event", "wife_death_event", "survivor_state", "survivor_expense_factor", "filing_status_single",
    "breakdown_by_class.work", "breakdown_by_class.ss", "breakdown_by_class.pension", "breakdown_by_class.annuity",
    "breakdown_by_class.special_income", "employee_401k_contributions", "hsa_employee_contributions",
    "hsa_employer_contributions", "roth_ira_contributions", "roth_workplace_contributions", "expense_amt",
    "medicare_cost", "medicare_cost_husband", "medicare_cost_wife")


def _field(core, field):
    value = core
    for key in field.split("."):
        value = value[key]
    return value


@pytest.mark.parametrize("name", CASES)
def test_2027_financial_data_changes_taxes_and_irmaa_but_not_independent_results(name, current_results,
                                                                                 full_inclusion_data_results):
    """Block B: the 2027 data changes only results that depend on the updated parameters. Both runs pin full Social
    Security inclusion so that only the financial data differs."""
    legacy, legacy_inputs = current_results(name)
    current, current_inputs = full_inclusion_data_results(name)
    assert current_inputs == legacy_inputs, name
    # The update neither activates nor deactivates any financial mechanism exercised by the reference.
    assert activation_checks(name, current) == activation_checks(name, legacy), name
    for field in FINANCIAL_DATA_INDEPENDENT_FIELDS:
        np.testing.assert_array_equal(_field(current, field), _field(legacy, field), err_msg=f"{name}.{field}",
                                      strict=True)
    # Every case taxes income, so the updated federal parameters must reach its results.
    assert not np.array_equal(current["taxes"], legacy["taxes"]), name
    if np.any(legacy["irmaa"] > 0):
        assert not np.array_equal(current["irmaa"], legacy["irmaa"]), name


@pytest.mark.parametrize("name,discount", [("s2_married_nominal", 1.0), ("s2_married_raw", 1.0),
    ("s2_married_real", 1.025), ("s4_correlated", 1.0), ("s4_uncorrelated", 1.0)])
def test_first_simulated_year_irmaa_uses_published_2027_surcharges(name, discount, production_results):
    """Calendar year 2027 is the dataset base year: back-projection to the 2026 start and one year of 2.5% inflation
    cancel, so the modeled surcharge is the published 2027 amount."""
    current, inputs = production_results(name)
    assert inputs["sim_config"]["start_year"] == 2026
    assert inputs["sim_config"]["historical_magi"]["two_years_prior"] == 300_000
    assert np.all(current["year"][:, 1] == 2027)
    assert np.all(current["husband_alive"][:, 1]) and np.all(current["wife_alive"][:, 1])
    # A 300,000 joint lookback is 2027 tier 2 (over 282,000 through 354,000): Part B 209.40 * 1.0 + Part D 39.70.
    assert np.all(current["irmaa_level"][:, 1] == 2)
    expected = 2 * 12 * (209.40 * 1.0 + 39.70) / discount
    np.testing.assert_allclose(current["irmaa"][:, 1], expected, rtol=0, atol=1e-9)


@pytest.mark.parametrize("name", CASES)
def test_provisional_income_taxation_changes_only_tax_dependent_results_after_benefits_begin(name, manifest, full_inclusion_data_results,
                                                                                             approved_withdrawal_base_results):
    """4.7.0: federal Social Security taxation, verified against the approved full-inclusion behavior. Both runs pin the
    approved withdrawal base so that only Social Security taxation differs."""
    pinned, pinned_inputs = full_inclusion_data_results(name)
    current, current_inputs = approved_withdrawal_base_results(name)
    assert current_inputs == pinned_inputs, name
    start_year = manifest["cases"][name]["start_year"]
    gross_ss = current["breakdown_by_class"]["ss"]
    taxable_ss = current["taxable_social_security"]
    for field in FINANCIAL_DATA_INDEPENDENT_FIELDS:
        np.testing.assert_array_equal(_field(current, field), _field(pinned, field), err_msg=f"{name}.{field}", strict=True)
    # Gross benefits stay in household income; only the taxable portion is new.
    np.testing.assert_array_equal(current["gross_income"][:, :1], pinned["gross_income"][:, :1], strict=True)
    # Federal AGI is MAGI: the core models no tax-exempt interest.
    np.testing.assert_array_equal(current["federal_agi"], current["magi"], strict=True)
    assert np.all(taxable_ss >= 0.0)
    assert np.all(taxable_ss <= 0.85 * gross_ss + 1e-9)
    if not np.any(gross_ss > 0):
        # Without benefits nothing changes at all.
        compare_core(current, pinned, case=name, start_year=start_year)
        return
    # Every result before the first benefit year is unchanged.
    first = int(np.argmax(np.any(gross_ss > 0, axis=0)))
    assert first >= 1
    compare_core(_year_columns_before(current, first), _year_columns_before(pinned, first), case=name, start_year=start_year)
    # In the first benefit year the starting state is identical, so excluding benefits can only lower taxes and AGI.
    assert np.all(current["taxes"][:, first] <= pinned["taxes"][:, first] + 1e-9)
    assert np.all(current["federal_agi"][:, first] <= pinned["federal_agi"][:, first] + 1e-9)
    excluded = taxable_ss[:, first] < gross_ss[:, first] - 1e-6
    assert np.any(excluded), name
    assert np.all(current["federal_agi"][excluded, first] < pinned["federal_agi"][excluded, first])
    # Nominal cases: the benefits taxed match Publication 915 at the fixed nominal thresholds. Provisional income is
    # AGI without taxable benefits plus half the gross benefits (no tax-exempt interest is modeled).
    if not name.endswith("_real"):
        provisional = current["federal_agi"] - taxable_ss + 0.5 * gross_ss
        expected = reference_taxable_social_security(provisional, gross_ss, current["filing_status_single"])
        np.testing.assert_allclose(taxable_ss, expected, rtol=0, atol=1e-6, err_msg=name)


def test_reference_cases_exercise_social_security_inclusion_zones_for_both_filing_statuses(production_results):
    # No reference case reaches maximum inclusion for a single filer; test_taxFedEngine.py and
    # test_social_security_taxation.py cover that zone.
    zones = set()
    for name in CASES:
        current = production_results(name)[0]
        gross_ss = current["breakdown_by_class"]["ss"]
        taxable_ss = current["taxable_social_security"]
        single = current["filing_status_single"]
        receiving = gross_ss > 0
        for status, mask in (("single", single), ("joint", ~single)):
            if np.any(receiving & mask & (taxable_ss == 0.0)):
                zones.add((status, "none"))
            if np.any(receiving & mask & (taxable_ss > 0.0) & (taxable_ss < 0.85 * gross_ss - 1e-6)):
                zones.add((status, "partial"))
            if np.any(receiving & mask & np.isclose(taxable_ss, 0.85 * gross_ss, rtol=0, atol=1e-6)):
                zones.add((status, "maximum"))
    assert zones == {("single", "none"), ("single", "partial"), ("joint", "none"), ("joint", "partial"), ("joint", "maximum")}


# SURV-01 changes only couples in expense mode with a surplus after the first death. In s4-s6 the You dies at 72 (2030,
# year 4) while expense mode continues; every other case is single, uses withdrawal mode after the death, or has no death.
# Since the expense-mode timing correction, reinvested distributions are not household cash. The survivor in s6_modified
# then runs a deficit every year, so there is no surplus for SURV-01 to redirect.
SURV01_AFFECTED_CASES = ("s4_correlated", "s4_uncorrelated", "s5_historical_nominal", "s5_historical_real", "s6_baseline")
SURV01_DEFICIT_CASES = ("s6_modified",)


def _run_case_recording_deceased_portfolios(name, approved):
    """Run a case and record the deceased spouse's portfolio value after every couple expense year following a death."""
    deceased = []
    stack = ExitStack()
    stack.enter_context(legacy_schema1_state_tax())
    if approved:
        stack.enter_context(legacy_survivor_couple_deposits())
    with stack:
        inner = run_sim_core.simulate_expense_year

        def record(h_port, w_port, *args):
            inner(h_port, w_port, *args)
            second_person_enabled, husband_alive, wife_alive = args[9], args[10], args[11]
            if second_person_enabled and husband_alive != wife_alive:
                if husband_alive:
                    deceased.append(w_port.total_value)
                else:
                    deceased.append(h_port.total_value)

        with patch.object(run_sim_core, "simulate_expense_year", record):
            core = run_case(name)[0]
    return core, deceased


@pytest.mark.parametrize("name", CASES)
def test_surv01_deposits_only_into_the_survivors_portfolio_and_changes_only_later_results(name, manifest,
                                                                                         approved_state_tax_results,
                                                                                         current_data_results):
    """Verify SURV-01 against the pinned approved deposits, without regenerating references. Both sides keep the
    approved schema 1 state tax, so SURV-01 is the only difference; C1 is verified separately."""
    current, current_inputs = approved_state_tax_results(name)
    approved, approved_inputs = current_data_results(name)
    assert current_inputs == approved_inputs, name
    start_year = manifest["cases"][name]["start_year"]
    assert activation_checks(name, current) == activation_checks(name, approved), name
    # Mortality, scheduled income, contributions and expenses never depend on where a surplus is deposited.
    for field in FINANCIAL_DATA_INDEPENDENT_FIELDS:
        np.testing.assert_array_equal(_field(current, field), _field(approved, field), err_msg=f"{name}.{field}", strict=True)

    corrected, corrected_deceased = _run_case_recording_deceased_portfolios(name, False)
    legacy, legacy_deceased = _run_case_recording_deceased_portfolios(name, True)
    np.testing.assert_array_equal(corrected["total_assets"], current["total_assets"], strict=True)
    np.testing.assert_array_equal(legacy["total_assets"], approved["total_assets"], strict=True)
    # The correction: the deceased spouse's emptied portfolio is never refilled.
    for value in corrected_deceased:
        assert value == 0.0, name

    if name not in SURV01_AFFECTED_CASES:
        for value in legacy_deceased:
            assert value == 0.0, name
        if name in SURV01_DEFICIT_CASES:
            # The unaffected result is a genuine deficit in every survivor expense year, not a missing survivor.
            survivor_years = current["husband_alive"][0].astype(bool) != current["wife_alive"][0].astype(bool)
            assert np.count_nonzero(survivor_years) == 4 == len(legacy_deceased), name
            assert np.all(current["cash_flow_shortfall"][0, survivor_years] > 0.0), name
        compare_core(current, approved, case=name, start_year=start_year)
        return

    # The approved outputs refilled the deceased spouse's portfolio, and this is the only cause of every difference.
    assert any(value > 0.0 for value in legacy_deceased), name
    both_alive = current["husband_alive"].astype(bool) & current["wife_alive"].astype(bool)
    assert np.all(both_alive[:, 0]) and not np.all(both_alive)
    first = int(np.argmax(np.any(~both_alive, axis=0)))
    assert first == 4 and np.all(current["year"][:, first] == 2030)
    compare_core(_year_columns_before(current, first), _year_columns_before(approved, first), case=name, start_year=start_year)
    # In the first death year income, taxes and the household surplus are unchanged; only its destination differs.
    for key in ("gross_income", "magi", "taxes", "funding_gap"):
        np.testing.assert_array_equal(current[key][:, first], approved[key][:, first], err_msg=f"{name}.{key}", strict=True)
    current_net = current["net_income_husband"][:, first] + current["net_income_wife"][:, first]
    approved_net = approved["net_income_husband"][:, first] + approved["net_income_wife"][:, first]
    np.testing.assert_array_equal(current_net, approved_net, err_msg=f"{name}.net_income", strict=True)
    # The approved policy held the deceased half as cash in the emptied portfolio; the survivor's portfolio holds its
    # own allocation, so the year-end taxable-account composition differs from the first death year onward. The custom
    # allocation of s6 rebalances both portfolios to one mix, so there the owner cannot affect the composition.
    composition_change = 0.0
    for key in ("post_tax_equity", "post_tax_bonds", "post_tax_cash"):
        composition_change = max(composition_change, np.max(np.abs(current[key][:, first] - approved[key][:, first])))
    config = current_inputs.get("sim_config", current_inputs.get("resolved_config"))
    if config["sim_initial_allocation_mode"] == "custom":
        assert config["rebalance_every_year"] and composition_change < 1e-6, name
    else:
        assert composition_change > 1.0, name


@pytest.mark.parametrize("name", CASES)
def test_c1_state_tax_changes_only_the_direct_state_liability_in_the_first_projected_year(name, production_results,
                                                                                         approved_state_tax_results):
    """Verify C1 against the pinned schema 1 state tax, without regenerating references.

    In the first projected year the direct effect is the state liability alone: income, MAGI, federal and payroll
    taxes are unchanged and the household's net income absorbs the difference. Funding effects follow only where the
    tax is funded by a withdrawal (s3_expenses draws taxable emergency funds, whose federal tax follows; s3_tax_funding
    funds the tax from Roth savings without MAGI). Later years add return and funding effects.
    """
    current, current_inputs = production_results(name)
    approved, approved_inputs = approved_state_tax_results(name)
    assert current_inputs == approved_inputs, name
    assert activation_checks(name, current) == activation_checks(name, approved), name
    for field in FINANCIAL_DATA_INDEPENDENT_FIELDS:
        np.testing.assert_array_equal(_field(current, field), _field(approved, field), err_msg=f"{name}.{field}", strict=True)
    start_year = current["year"][0, 0]
    compare_core(_year_columns_before(current, 1), _year_columns_before(approved, 1), case=name, start_year=start_year)

    def change(key):
        return current[key][:, 1] - approved[key][:, 1]

    state = change("state_income_tax")
    assert np.all(np.abs(state) > 1.0), name
    for key in ("payroll_tax", "federal_qualified_dividend_tax"):
        np.testing.assert_array_equal(current[key][:, 1], approved[key][:, 1], err_msg=f"{name}.{key}", strict=True)
    np.testing.assert_allclose(change("taxes"), state + change("federal_ordinary_tax"), rtol=0, atol=1e-6, err_msg=name)
    if name == "s3_expenses":
        # Expenses are fixed, so the whole change in the taxable emergency draw pays the changed tax.
        assert np.all(change("emergency_pre_tax_used") != 0.0)
        np.testing.assert_allclose(change("emergency_pre_tax_used"), change("taxes"), rtol=0, atol=1e-6)
        np.testing.assert_allclose(change("magi"), change("emergency_pre_tax_used"), rtol=0, atol=1e-6)
        np.testing.assert_allclose(change("gross_income"), change("magi"), rtol=0, atol=1e-6)
        assert np.all(change("federal_ordinary_tax") != 0.0)
        return
    for key in ("magi", "federal_ordinary_tax", "emergency_pre_tax_used", "final_tax_delta", "funding_gap"):
        np.testing.assert_array_equal(current[key][:, 1], approved[key][:, 1], err_msg=f"{name}.{key}", strict=True)
    if name == "s3_tax_funding":
        # Withdrawals are off; the changed tax is funded from Roth savings, which add gross income but not MAGI.
        np.testing.assert_allclose(change("gross_income"), state, rtol=0, atol=1e-6)
        np.testing.assert_allclose(change("total_assets"), -state, rtol=0, atol=1e-6)
        return
    np.testing.assert_array_equal(current["gross_income"][:, 1], approved["gross_income"][:, 1], strict=True)
    net = change("net_income_husband") + change("net_income_wife")
    np.testing.assert_allclose(net, -state, rtol=0, atol=1e-6, err_msg=name)


IRMAA_THRESHOLD_FIELDS = ("irmaa_lower_threshold", "irmaa_upper_threshold")


def _leaves(value, prefix=""):
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _leaves(item, f"{prefix}.{key}".lstrip("."))
    else:
        yield prefix, value


@pytest.mark.parametrize("name", CASES)
def test_unrounded_irmaa_thresholds_change_only_the_reported_tier_thresholds(name, current_results,
                                                                             unrounded_threshold_results):
    """4.7.0 removes the $1,000 rounding of inflated IRMAA thresholds, verified against the pinned approved rounding.

    No reference lookback MAGI lies between a rounded and an unrounded threshold, so tiers, surcharges and every other
    output are identical. Nominal thresholds round to the approved values. Every case starts in the legacy 2026
    Medicare base year, so in real dollars the lower tier thresholds are the constant base thresholds.
    """
    approved, approved_inputs = current_results(name)
    current, current_inputs = unrounded_threshold_results(name)
    assert current_inputs == approved_inputs, name
    current_leaves = dict(_leaves(current))
    approved_leaves = dict(_leaves(approved))
    assert current_leaves.keys() == approved_leaves.keys(), name
    for field, value in approved_leaves.items():
        if field not in IRMAA_THRESHOLD_FIELDS:
            np.testing.assert_array_equal(current_leaves[field], value, err_msg=f"{name}.{field}", strict=True)
    assert np.all(current["year"][:, 0] == LEGACY_IRMAA_BASE_YEAR), name
    real = name.endswith("_real")
    for field in IRMAA_THRESHOLD_FIELDS:
        unrounded = current[field]
        rounded = approved[field]
        np.testing.assert_array_equal(np.isnan(unrounded), np.isnan(rounded), err_msg=f"{name}.{field}", strict=True)
        finite = ~np.isnan(unrounded)
        if not real:
            np.testing.assert_array_equal(np.round(unrounded[finite] / 1000.0) * 1000.0, rounded[finite],
                                          err_msg=f"{name}.{field}", strict=True)
            assert np.all(np.abs(unrounded[finite] - rounded[finite]) <= 500.0), name
    if any(np.any(~np.isnan(approved[field])) for field in IRMAA_THRESHOLD_FIELDS):
        assert np.any(current["irmaa_lower_threshold"] != approved["irmaa_lower_threshold"]), name
    if not real:
        return
    # Real dollars: a tier's lower threshold is the base threshold below it (tiers 1 to 4; tier 5 starts at the frozen
    # top threshold), and its upper threshold the base threshold above it (tiers 0 to 3).
    checked = 0
    for path, year in zip(*np.nonzero(~np.isnan(current["irmaa_lower_threshold"]) | ~np.isnan(current["irmaa_upper_threshold"]))):
        filing_key = "Other"
        if current["irmaa_filing_status_single"][path, year]:
            filing_key = "Single"
        level = int(current["irmaa_level"][path, year])
        base = LEGACY_IRMAA_THRESHOLDS[filing_key]
        if 1 <= level <= 4:
            assert current["irmaa_lower_threshold"][path, year] == pytest.approx(base[level - 1], rel=1e-12, abs=0), (name, path, year)
            checked += 1
        if level <= 3:
            assert current["irmaa_upper_threshold"][path, year] == pytest.approx(base[level], rel=1e-12, abs=0), (name, path, year)
            checked += 1
    assert checked > 0, name
