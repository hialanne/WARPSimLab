# taxEngine.py

from math import inf

from src.warpsimlab.sim.simulationObject import RunContext, PathContext
from src.warpsimlab.utils.io_utils import load_federal_tax_data, load_state_tax_data

from . import diagnosticEngine

# --------------------------------------
# Payroll tax rules - employee side only
# --------------------------------------

_federal_tax_data = load_federal_tax_data()
_payroll_data = _federal_tax_data["payroll"]

TAX_BASE_YEAR = _federal_tax_data["metadata"]["tax_year"]

SOCIAL_SECURITY_EMPLOYEE_RATE = _payroll_data["social_security_employee_rate"]
SOCIAL_SECURITY_WAGE_BASE = _payroll_data["social_security_wage_base"]

MEDICARE_EMPLOYEE_RATE = _payroll_data["medicare_employee_rate"]
ADDITIONAL_MEDICARE_RATE = _payroll_data["additional_medicare_rate"]

ADDITIONAL_MEDICARE_SINGLE_THRESHOLD = _payroll_data["additional_medicare_thresholds"]["Single"]
ADDITIONAL_MEDICARE_MFJ_THRESHOLD = _payroll_data["additional_medicare_thresholds"]["Other"]


def calculate_employee_payroll_tax_split(
    husband_wages,
    wife_wages,
    year_cache,
    sim_config
):
    """
    Calculate employee-side payroll taxes.

    Payroll taxes are applied only to gross work wages:
      - Social Security: 6.2% up to the wage base, per person
      - Medicare: 1.45% on all wages, per person
      - Additional Medicare: 0.9% above filing-status threshold

    This intentionally excludes Social Security benefits, pensions,
    annuities, RMDs, retirement withdrawals, interest, dividends,
    and capital gains.

    Returns
    -------
    tuple
        (social_security_tax, medicare_tax, additional_medicare_tax, total_payroll_tax)
    """

    if not getattr(sim_config, "calculate_payroll_taxes", True):
        return 0.0, 0.0, 0.0, 0.0

    husband_wages = max(0.0, float(husband_wages))
    wife_wages = max(0.0, float(wife_wages))

    wage_base = year_cache["social_security_wage_base"]

    husband_social_security_tax = (
        min(husband_wages, wage_base) * SOCIAL_SECURITY_EMPLOYEE_RATE
    )
    wife_social_security_tax = (
        min(wife_wages, wage_base) * SOCIAL_SECURITY_EMPLOYEE_RATE
    )

    social_security_tax = husband_social_security_tax + wife_social_security_tax

    medicare_tax = (
        husband_wages + wife_wages
    ) * MEDICARE_EMPLOYEE_RATE

    if year_cache["filing_status_single"]:
        additional_medicare_threshold = ADDITIONAL_MEDICARE_SINGLE_THRESHOLD
    else:
        additional_medicare_threshold = ADDITIONAL_MEDICARE_MFJ_THRESHOLD

    household_wages = husband_wages + wife_wages

    additional_medicare_tax = max(
        0.0,
        household_wages - additional_medicare_threshold
    ) * ADDITIONAL_MEDICARE_RATE

    total_payroll_tax = (
        social_security_tax
        + medicare_tax
        + additional_medicare_tax
    )

    return (
        social_security_tax,
        medicare_tax,
        additional_medicare_tax,
        total_payroll_tax,
    )


def calculate_total_income_tax_split(ordinary_income, qualified_equity_distributions, year_cache, sim_config, run_context=None):
    """
    Calculates total tax using split treatment and returns component detail.

    Returns
    -------
    tuple
        (federal_ordinary_tax, federal_qualified_dividend_tax, state_income_tax, total_tax)
    """

    if run_context.tax_base_year_anchor_factor is None:
        prepare_tax_run_context(sim_config, run_context)
    if ordinary_income < -1.0 or qualified_equity_distributions < -1.0:
        diagnosticEngine.raise_internal_error("Tax engine received materially negative income inputs", sim_config,
                                              context={"ordinary_income": ordinary_income,
                                                       "qualified_equity_distributions": qualified_equity_distributions}, run_context=run_context)

    if ordinary_income < 0.0:
        ordinary_income = 0.0

    federal_ordinary_tax = 0.0
    federal_qualified_dividend_tax = 0.0
    state_income_tax = 0.0
    federal_marginal_rate = 0.0

    if sim_config.calculate_income_taxes:
        federal_ordinary_tax, federal_marginal_rate = calculate_us_federal_income_tax(
            ordinary_income, year_cache
        )
        federal_qualified_dividend_tax = calculate_us_federal_qualified_dividend_tax(
            ordinary_income, qualified_equity_distributions, year_cache)

    if sim_config.calculate_state_taxes:
        state_taxable_income = ordinary_income + qualified_equity_distributions
        state_income_tax = calculate_state_income_tax(state_taxable_income, year_cache, sim_config, run_context=run_context)

    total_tax = (
        federal_ordinary_tax
        + federal_qualified_dividend_tax
        + state_income_tax
    )

    return (
        federal_ordinary_tax,
        federal_qualified_dividend_tax,
        state_income_tax,
        total_tax,
        federal_marginal_rate,
    )

from math import inf


FEDERAL_ORDINARY_TAX_TABLES = {}
FEDERAL_QUALIFIED_DIVIDEND_TAX_TABLES = {}

for _filing_status, _rules in _federal_tax_data["ordinary_income"].items():
    _standard_deduction = _rules["standard_deduction"]
    _qd_brackets = _federal_tax_data["qualified_dividends_ltcg"][_filing_status]["brackets"]

    FEDERAL_ORDINARY_TAX_TABLES[_filing_status] = (_standard_deduction, _rules["brackets"])
    FEDERAL_QUALIFIED_DIVIDEND_TAX_TABLES[_filing_status] = (_standard_deduction, _qd_brackets)


def _inflate_brackets(brackets_base, inflation_factor):
    result = [
        (upper * inflation_factor, rate)
        for upper, rate in brackets_base[:-1]
    ]

    result.append(brackets_base[-1])

    return tuple(result)


def prepare_tax_run_context(sim_config, run_context):
    """Prepare path-independent tax assumptions once per core execution."""
    state = getattr(sim_config, "state_of_residence", None)
    rules = STATE_TAX_RULES.get(state) if state else None
    if not rules or rules["type"] == "none":
        run_context.state_tax_enabled = False
        run_context.state_tax_type = "none"
        run_context.state_tax_rate = 0.0
    elif rules["type"] == "flat":
        run_context.state_tax_enabled = True
        run_context.state_tax_type = "flat"
        run_context.state_tax_rate = rules["rate"]
    else:
        run_context.state_tax_enabled = True
        run_context.state_tax_type = "progressive"
        run_context.state_tax_rate = 0.0
    base_multiplier = 1.0 + run_context.constant_inflation_rate
    years_from_base = sim_config.start_year - TAX_BASE_YEAR
    run_context.tax_base_year_anchor_factor = base_multiplier ** years_from_base
    return run_context


def initialize_tax_engine_for_simulation(sim_config, run_context=None, path_context=None):
    if run_context.tax_base_year_anchor_factor is None:
        prepare_tax_run_context(sim_config, run_context)
    years = sim_config.years_to_simulate + 1

    historical_mode_active = (
        sim_config.results_mode == "risk_analysis"
        and sim_config.sim_type == "portfolio_sim"
        and getattr(sim_config, "risk_analysis_mode", "monte_carlo") == "historical_windows"
        and getattr(path_context, 'active_historical_sim_index', None) is not None
        and getattr(run_context, 'hist_inflation', None) is not None
    )

    # Reuse tax preparation across constant-inflation paths.
    if not historical_mode_active:
        if run_context.constant_tax_year_cache is not None:
            path_context.inflation_factors = run_context.constant_tax_inflation_factors
            path_context.tax_year_cache = run_context.constant_tax_year_cache
            return run_context

    inflation_factors = [1.0] * years

    if historical_mode_active:
        start_idx = int(run_context.hist_window_start_indices[path_context.active_historical_sim_index])
        for year in range(1, years):
            annual_inflation = float(run_context.hist_inflation[start_idx + (year - 1)])
            inflation_factors[year] = inflation_factors[year - 1] * (1.0 + annual_inflation)
    else:
        multiplier = 1.0 + run_context.constant_inflation_rate
        for year in range(1, years):
            inflation_factors[year] = inflation_factors[year - 1] * multiplier

    path_context.inflation_factors = inflation_factors

    path_context.tax_year_cache = []
    for _ in range(years):
        path_context.tax_year_cache.append({})

    # Retain constant-inflation tax preparation for subsequent paths.
    if not historical_mode_active:
        run_context.constant_tax_inflation_factors = path_context.inflation_factors
        run_context.constant_tax_year_cache = path_context.tax_year_cache

    return run_context


def prepare_tax_year_cache(year, sim_config, filing_status_single=None, run_context=None, path_context=None):
    if run_context.tax_base_year_anchor_factor is None:
        prepare_tax_run_context(sim_config, run_context)
    if filing_status_single is None:
        filing_status_single = sim_config.tax_filing_status == "Single"

    filing_key = "Other"
    if filing_status_single:
        filing_key = "Single"

    year_cache = path_context.tax_year_cache[year].get(filing_key)
    if year_cache is not None:
        return year_cache

    simulation_inflation_factor = path_context.inflation_factors[year]
    federal_inflation_factor = run_context.tax_base_year_anchor_factor * simulation_inflation_factor

    ordinary_standard_deduction_base, ordinary_brackets_base = FEDERAL_ORDINARY_TAX_TABLES[filing_key]
    _, qd_brackets_base = FEDERAL_QUALIFIED_DIVIDEND_TAX_TABLES[filing_key]

    ordinary_standard_deduction = ordinary_standard_deduction_base * federal_inflation_factor
    ordinary_brackets = _inflate_brackets(ordinary_brackets_base, federal_inflation_factor)
    qd_brackets = _inflate_brackets(qd_brackets_base, federal_inflation_factor)

    state_brackets = None
    if run_context.state_tax_type == "progressive":
        state = getattr(sim_config, "state_of_residence", None)
        rules = STATE_TAX_RULES.get(state)
        state_brackets = _inflate_brackets(rules["brackets"][filing_key], simulation_inflation_factor)

    year_cache = {
        "filing_status_single": filing_status_single,
        "ordinary_standard_deduction": ordinary_standard_deduction,
        "ordinary_brackets": ordinary_brackets,
        "qd_brackets": qd_brackets,
        "state_brackets": state_brackets,
        "social_security_wage_base": SOCIAL_SECURITY_WAGE_BASE * federal_inflation_factor,
        "payroll_tax_result": None,
    }

    path_context.tax_year_cache[year][filing_key] = year_cache
    return year_cache


def calculate_us_federal_income_tax(total_income, year_cache):
    """
    Calculates U.S. federal ordinary income tax and marginal rate using cached,
    inflation-adjusted federal tax data.

    Returns
    -------
    tuple
        (tax, marginal_rate)
    """

    taxable_income = total_income - year_cache["ordinary_standard_deduction"]
    if taxable_income <= 0.0:
        return 0.0, 0.0

    tax = 0.0
    lower_limit = 0.0
    marginal_rate = 0.0

    for upper_limit, rate in year_cache["ordinary_brackets"]:
        if taxable_income <= lower_limit:
            break

        if taxable_income <= upper_limit:
            taxable_slice = taxable_income - lower_limit
            tax += taxable_slice * rate
            marginal_rate = rate
            return tax, marginal_rate
        else:
            taxable_slice = upper_limit - lower_limit
            tax += taxable_slice * rate
            lower_limit = upper_limit

    # defensive fallback
    return tax, marginal_rate


def get_federal_ordinary_bracket_context(ordinary_income, year_cache, sim_config):
    if not sim_config.calculate_income_taxes:
        return {
            "taxable_ordinary_income": 0.0,
            "lower_threshold": -1.0,
            "upper_threshold": -1.0,
        }

    taxable_income = max(0.0, ordinary_income - year_cache["ordinary_standard_deduction"])
    lower_threshold = 0.0

    for upper_threshold, rate in year_cache["ordinary_brackets"]:
        if taxable_income <= upper_threshold:
            if upper_threshold == inf:
                upper_threshold = -1.0

            return {
                "taxable_ordinary_income": taxable_income,
                "lower_threshold": lower_threshold,
                "upper_threshold": upper_threshold,
            }

        lower_threshold = upper_threshold

    return {
        "taxable_ordinary_income": taxable_income,
        "lower_threshold": lower_threshold,
        "upper_threshold": -1.0,
    }


def calculate_us_federal_qualified_dividend_tax(ordinary_income, qualified_equity_distributions, year_cache):
    """
    Calculates federal tax on qualified dividends using cached,
    inflation-adjusted LTCG / qualified dividend thresholds.

    Assumes exactly three brackets, with a zero-rate first bracket.
    """
    if qualified_equity_distributions <= 0.0:
        return 0.0

    standard_deduction = year_cache["ordinary_standard_deduction"]
    taxable_ordinary_income = max(0.0, ordinary_income - standard_deduction)
    unused_standard_deduction = max(0.0, standard_deduction - ordinary_income)
    taxable_qualified_dividends = max(0.0, qualified_equity_distributions - unused_standard_deduction)

    if taxable_qualified_dividends <= 0.0:
        return 0.0

    qd_brackets = year_cache["qd_brackets"]
    upper_0 = qd_brackets[0][0]
    upper_1 = qd_brackets[1][0]

    # Portion of taxable qualified dividends that fits in the 0% band
    zero_band_room = upper_0 - taxable_ordinary_income
    if zero_band_room <= 0.0:
        zero_taxed = 0.0
    elif taxable_qualified_dividends <= zero_band_room:
        zero_taxed = taxable_qualified_dividends
    else:
        zero_taxed = zero_band_room

    remaining_after_zero = taxable_qualified_dividends - zero_taxed
    if remaining_after_zero <= 0.0:
        return 0.0

    # Portion that fits in the 15% band
    start_of_fifteen_band = taxable_ordinary_income + zero_taxed
    fifteen_band_room = upper_1 - start_of_fifteen_band
    if fifteen_band_room <= 0.0:
        fifteen_taxed = 0.0
    elif remaining_after_zero <= fifteen_band_room:
        fifteen_taxed = remaining_after_zero
    else:
        fifteen_taxed = fifteen_band_room

    twenty_taxed = remaining_after_zero - fifteen_taxed

    return fifteen_taxed * qd_brackets[1][1] + twenty_taxed * qd_brackets[2][1]


def allocate_tax_proportionally(total_tax, by_person_income):
    """
    Linearly allocate a household tax bill across people based on
    their share of gross income.

    Args:
        total_tax (float)
        by_person_income (dict): {"husband": x, "wife": y}

    Returns:
        dict: {"husband": h_tax, "wife": w_tax}
    """
    total_income = sum(by_person_income.values())

    if total_income <= 0.0 or total_tax <= 0.0:
        return {k: 0.0 for k in by_person_income}

    return {
        k: total_tax * (v / total_income)
        for k, v in by_person_income.items()
    }


def allocate_tax_proportionally_couple(total_tax, husband_income, wife_income):
    """
    Allocate household tax across husband and wife based on income share.

    Returns
    -------
    tuple
        (husband_tax, wife_tax)
    """
    total_income = husband_income + wife_income

    if total_income <= 0.0 or total_tax <= 0.0:
        return 0.0, 0.0

    husband_tax = total_tax * (husband_income / total_income)
    wife_tax = total_tax - husband_tax
    return husband_tax, wife_tax


STATE_TAX_RULES = load_state_tax_data()["state_tax_rules"]


def calculate_state_income_tax(total_income, year_cache, sim_config, run_context=None):
    if run_context.tax_base_year_anchor_factor is None:
        prepare_tax_run_context(sim_config, run_context)
    if not run_context.state_tax_enabled:
        return 0.0

    if run_context.state_tax_type == "flat":
        return total_income * run_context.state_tax_rate

    brackets = year_cache["state_brackets"]

    tax = 0.0
    lower = 0.0

    for upper, rate in brackets:
        if total_income <= upper:
            return tax + (total_income - lower) * rate
        tax += (upper - lower) * rate
        lower = upper

    return tax


