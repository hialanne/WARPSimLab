# medicareEngine.py

from src.warpsimlab.sim.simulationObject import RunContext, PathContext
from src.warpsimlab.utils.io_utils import load_medicare_data

from . import diagnosticEngine

_medicare_data = load_medicare_data()

IRMAA_THRESHOLDS = _medicare_data["irmaa_thresholds"]

PART_B_STANDARD_MONTHLY = _medicare_data["part_b_standard_monthly"]
PART_B_IRMAA_MULTIPLIERS = _medicare_data["part_b_irmaa_multipliers"]
PART_D_IRMAA_MONTHLY = _medicare_data["part_d_irmaa_monthly"]

IRMAA_BASE_YEAR = _medicare_data["metadata"]["tax_year"]
IRMAA_TOP_THRESHOLD_FROZEN_THROUGH_YEAR = _medicare_data["irmaa_top_threshold_frozen_through_year"]

def prepare_medicare_run_context(sim_config, run_context):
    """Prepare the configured start-year anchor independently of path inflation."""
    base_multiplier = 1.0 + run_context.constant_inflation_rate
    years_from_base = sim_config.start_year - IRMAA_BASE_YEAR
    run_context.medicare_base_year_anchor_factor = base_multiplier ** years_from_base
    return run_context


def initialize_medicare_engine_for_simulation(sim_config, run_context=None, path_context=None):
    """
    Initialize Medicare inflation factors for the active simulation path.

    Medicare annual costs are year-0-dollar inputs and follow the same
    inflation path as ordinary household expenses.

    Published Medicare and IRMAA constants are anchored to the dataset base year.
    """
    if run_context.medicare_base_year_anchor_factor is None:
        prepare_medicare_run_context(sim_config, run_context)
    if path_context.expense_inflation_factors is None:
        diagnosticEngine.raise_internal_error('Expense engine not initialized before Medicare engine.', sim_config, run_context=run_context, path_context=path_context)

    path_context.medicare_inflation_factors = list(path_context.expense_inflation_factors)

    if path_context.active_historical_sim_index is None:
        if run_context.constant_medicare_cost_year_cache is None:
            run_context.constant_medicare_cost_year_cache = [None] * (sim_config.years_to_simulate + 1)
            run_context.constant_irmaa_threshold_cache = {}

        path_context.medicare_cost_year_cache = run_context.constant_medicare_cost_year_cache
        path_context.irmaa_threshold_cache = run_context.constant_irmaa_threshold_cache
    else:
        path_context.medicare_cost_year_cache = [None] * (sim_config.years_to_simulate + 1)
        path_context.irmaa_threshold_cache = {}

    return run_context



def calculate_medicare_cost(person, current_age, year, sim_config, path_context=None):
    """
    Calculate one person's baseline Medicare cost for a simulation year.

    Medicare is modeled at annual resolution. Once current_age reaches
    medicare_start_age, the full inflation-adjusted annual cost applies.
    """
    if current_age < person.medicare_start_age:
        return 0.0

    annual_cost = max(0.0, float(person.medicare_annual_cost))
    return annual_cost * path_context.medicare_inflation_factors[year]


def calculate_household_medicare_cost(
        husband, wife, curr_h_age, curr_w_age, year, second_person_enabled, husband_alive, wife_alive, sim_config, path_context=None):
    medicare_husband = 0.0
    medicare_wife = 0.0

    if husband_alive:
        medicare_husband = calculate_medicare_cost(husband, curr_h_age, year, sim_config, path_context=path_context)

    if second_person_enabled and wife_alive:
        medicare_wife = calculate_medicare_cost(wife, curr_w_age, year, sim_config, path_context=path_context)

    return {
        "husband": medicare_husband,
        "wife": medicare_wife,
        "total": medicare_husband + medicare_wife,
    }


def _get_base_year_constant_factor(year, sim_config, run_context=None, path_context=None):
    if run_context.medicare_base_year_anchor_factor is None:
        prepare_medicare_run_context(sim_config, run_context)
    return run_context.medicare_base_year_anchor_factor * path_context.medicare_inflation_factors[year]


def _get_top_threshold_factor(year, sim_config, run_context, path_context=None):
    calendar_year = sim_config.start_year + year

    if calendar_year <= IRMAA_TOP_THRESHOLD_FROZEN_THROUGH_YEAR:
        return 1.0

    start_year = sim_config.start_year

    if start_year >= IRMAA_TOP_THRESHOLD_FROZEN_THROUGH_YEAR:
        base_multiplier = 1.0 + run_context.constant_inflation_rate
        years_from_freeze = start_year - IRMAA_TOP_THRESHOLD_FROZEN_THROUGH_YEAR
        start_factor = base_multiplier ** years_from_freeze
        return start_factor * path_context.medicare_inflation_factors[year]

    freeze_index = IRMAA_TOP_THRESHOLD_FROZEN_THROUGH_YEAR - start_year
    frozen_factor = path_context.medicare_inflation_factors[freeze_index]

    if frozen_factor <= 0.0:
        diagnosticEngine.raise_internal_error(
            "Invalid Medicare inflation factor at IRMAA threshold freeze year.",
            sim_config,
            context={
                "year": year,
                "start_year": start_year,
                "freeze_index": freeze_index,
                "frozen_factor": frozen_factor,
            }, path_context=path_context)

    return path_context.medicare_inflation_factors[year] / frozen_factor

def calculate_modeled_agi(income, traditional_withdrawal, taxable_hsa_withdrawal, roth_conversion):
    """
    Calculate planning-grade federal AGI from income components already modeled
    by WARPSimLab.

    This intentionally follows the simulator's existing federal tax treatment.
    The standard deduction is not part of AGI and is not applied here.
    """
    by_class = income["by_class"]

    modeled_agi = (
        by_class["work"] +
        by_class["pension"] +
        by_class["annuity"] +
        by_class["ss"] +
        by_class["rmd"] +
        by_class["bond_interest"] +
        by_class["cash_interest"] +
        by_class["qualified_equity_distributions"] +
        income["taxable_special_income"] +
        traditional_withdrawal +
        taxable_hsa_withdrawal +
        roth_conversion
    )

    if modeled_agi < 0.0:
        return 0.0

    return modeled_agi


def calculate_irmaa_magi(income, traditional_withdrawal, taxable_hsa_withdrawal, roth_conversion):
    modeled_agi = calculate_modeled_agi(
        income, traditional_withdrawal, taxable_hsa_withdrawal, roth_conversion
    )

    tax_exempt_interest = max(0.0, float(income.get("tax_exempt_interest", 0.0)))
    return modeled_agi + tax_exempt_interest

def get_irmaa_lookback_magi(year, sim_index, results, sim_config):
    """
    Return the MAGI used for the current year's two-year IRMAA lookback.
    """
    if year == 1:
        value = sim_config.historical_magi.get("two_years_prior")
    elif year == 2:
        value = sim_config.historical_magi.get("one_year_prior")
    else:
        value = results["magi"][sim_index, year - 2]

    if value is None:
        return float("nan"), False

    value = float(value)
    if value != value:
        return float("nan"), False

    return max(0.0, value), True


def get_irmaa_lookback_filing_status_single(year, sim_index, results, sim_config):
    if year <= 2:
        return sim_config.tax_filing_status == "Single"

    return bool(results["filing_status_single"][sim_index, year - 2])


def _round_irmaa_threshold(value):
    return round(value / 1000.0) * 1000.0


def _get_irmaa_thresholds(year, filing_status_single, sim_config, run_context=None, path_context=None):
    if run_context.medicare_base_year_anchor_factor is None:
        prepare_medicare_run_context(sim_config, run_context)
    filing_key = "Other"
    if filing_status_single:
        filing_key = "Single"

    threshold_factor = _get_base_year_constant_factor(year, sim_config, run_context=run_context, path_context=path_context)
    base_thresholds = IRMAA_THRESHOLDS[filing_key]
    thresholds = []

    for index, base_threshold in enumerate(base_thresholds):
        factor = threshold_factor

        if index == 4:
            factor = _get_top_threshold_factor(year, sim_config, run_context, path_context=path_context)

        thresholds.append(_round_irmaa_threshold(base_threshold * factor))

    return thresholds


def _get_irmaa_level_from_thresholds(magi, thresholds):
    if magi >= thresholds[4]:
        return 5

    for level, upper_limit in enumerate(thresholds):
        if magi <= upper_limit:
            return level

    return 5


def get_irmaa_level(magi, year, filing_status_single, sim_config, run_context=None, path_context=None):
    if run_context.medicare_base_year_anchor_factor is None:
        prepare_medicare_run_context(sim_config, run_context)
    thresholds = _get_irmaa_thresholds(year, filing_status_single, sim_config, run_context=run_context, path_context=path_context)

    return _get_irmaa_level_from_thresholds(magi, thresholds)


def calculate_person_irmaa(person, current_age, level, year, sim_config, run_context=None, path_context=None):
    if run_context.medicare_base_year_anchor_factor is None:
        prepare_medicare_run_context(sim_config, run_context)
    if current_age < person.medicare_start_age:
        return 0.0

    inflation_factor = _get_base_year_constant_factor(year, sim_config, run_context=run_context, path_context=path_context)
    part_b_standard = PART_B_STANDARD_MONTHLY * inflation_factor
    part_b_irmaa = part_b_standard * PART_B_IRMAA_MULTIPLIERS[level]
    part_d_irmaa = PART_D_IRMAA_MONTHLY[level] * inflation_factor

    return 12.0 * (part_b_irmaa + part_d_irmaa)


def calculate_household_irmaa(
        husband, wife, curr_h_age, curr_w_age, year, second_person_enabled, husband_alive, wife_alive,
        lookback_magi, lookback_available, lookback_filing_status_single, sim_config, run_context=None, path_context=None):

    if run_context.medicare_base_year_anchor_factor is None:
        prepare_medicare_run_context(sim_config, run_context)
    irmaa_husband = 0.0
    irmaa_wife = 0.0
    level = None
    lower_threshold = None
    upper_threshold = None

    if not sim_config.irmaa_enabled or not lookback_available:
        return {
            "husband": irmaa_husband,
            "wife": irmaa_wife,
            "total": 0.0,
            "lookback_magi": lookback_magi,
            "lookback_available": lookback_available,
            "level": level,
            "lower_threshold": lower_threshold,
            "upper_threshold": upper_threshold,
            "filing_status_single": lookback_filing_status_single,
        }

    cache_key = (year, lookback_filing_status_single)
    thresholds = path_context.irmaa_threshold_cache.get(cache_key)

    if thresholds is None:
        thresholds = tuple(_get_irmaa_thresholds(
            year, lookback_filing_status_single, sim_config,
            run_context=run_context, path_context=path_context))

        path_context.irmaa_threshold_cache[cache_key] = thresholds

    level = _get_irmaa_level_from_thresholds(lookback_magi, thresholds)

    if level == 0:
        upper_threshold = thresholds[0]
    elif level == 5:
        lower_threshold = thresholds[4]
    else:
        lower_threshold = thresholds[level - 1]
        upper_threshold = thresholds[level]

    if husband_alive:
        irmaa_husband = calculate_person_irmaa(husband, curr_h_age, level, year, sim_config, run_context=run_context, path_context=path_context)

    if second_person_enabled and wife_alive:
        irmaa_wife = calculate_person_irmaa(wife, curr_w_age, level, year, sim_config, run_context=run_context, path_context=path_context)

    return {
        "husband": irmaa_husband,
        "wife": irmaa_wife,
        "total": irmaa_husband + irmaa_wife,
        "lookback_magi": lookback_magi,
        "lookback_available": lookback_available,
        "level": level,
        "lower_threshold": lower_threshold,
        "upper_threshold": upper_threshold,
        "filing_status_single": lookback_filing_status_single,
    }
