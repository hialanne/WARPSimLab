# taxEngine.py

from . import diagnosticEngine
from . import taxFedEngine
from . import taxStateEngine

from .taxFedEngine import (
    calculate_employee_payroll_tax_split,
    calculate_us_federal_income_tax,
    calculate_us_federal_qualified_dividend_tax,
    get_federal_ordinary_bracket_context,
    calculate_federal_ordinary_income,
)


def calculate_total_income_tax_split(ordinary_income, qualified_equity_distributions,
                                     year_cache, sim_config, run_context=None, *,
                                     gross_social_security, tax_exempt_interest,
                                     state_income=None, trial_draw=None):

    """
    Calculates total tax using split treatment and returns component detail.
    ordinary_income includes gross Social Security benefits.
    Federal taxation substitutes taxable Social Security benefits.
    State taxation retains the original ordinary income basis.
    State detail and any trial draw classify amounts already in ordinary_income.

    Returns
    -------
    tuple
        (federal_ordinary_tax, federal_qualified_dividend_tax,
         state_income_tax, total_tax, federal_marginal_rate)
    """

    if ordinary_income < -1.0 or qualified_equity_distributions < -1.0:
        diagnosticEngine.raise_internal_error("Tax engine received materially negative income inputs", sim_config,
                                              context={"ordinary_income": ordinary_income,
                                                       "qualified_equity_distributions": qualified_equity_distributions}, run_context=run_context)

    if ordinary_income < 0.0:
        ordinary_income = 0.0

    if qualified_equity_distributions < 0.0:
        qualified_equity_distributions = 0.0

    federal_ordinary_tax = 0.0
    federal_qualified_dividend_tax = 0.0
    state_income_tax = 0.0
    federal_marginal_rate = 0.0

    if sim_config.calculate_income_taxes:
        federal_ordinary_income = ordinary_income

        if gross_social_security > 0.0:
            federal_ordinary_income, _ = calculate_federal_ordinary_income(
                ordinary_income, qualified_equity_distributions,
                gross_social_security, tax_exempt_interest, year_cache)

        federal_ordinary_tax, federal_marginal_rate = calculate_us_federal_income_tax(
            federal_ordinary_income, year_cache)

        federal_qualified_dividend_tax = calculate_us_federal_qualified_dividend_tax(
            federal_ordinary_income, qualified_equity_distributions, year_cache)

    if sim_config.calculate_state_taxes:
        state_taxable_income = ordinary_income + qualified_equity_distributions
        state_income_tax = taxStateEngine.calculate_state_income_tax(
            state_taxable_income, year_cache, run_context,
            state_income=state_income, trial_draw=trial_draw)

    total_tax = (federal_ordinary_tax + federal_qualified_dividend_tax + state_income_tax)

    return (
        federal_ordinary_tax,
        federal_qualified_dividend_tax,
        state_income_tax,
        total_tax,
        federal_marginal_rate,
    )


def _inflate_brackets(brackets_base, inflation_factor):
    result = [
        (upper * inflation_factor, rate)
        for upper, rate in brackets_base[:-1]
    ]

    result.append(brackets_base[-1])

    return tuple(result)


def prepare_tax_run_context(sim_config, run_context):
    """Prepare path-independent tax assumptions once per core execution."""

    taxStateEngine.prepare_state_tax_run_context(
        sim_config, run_context
    )

    base_multiplier = 1.0 + run_context.constant_inflation_rate
    years_from_base = sim_config.start_year - taxFedEngine.TAX_BASE_YEAR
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


def prepare_tax_year_cache(year, sim_config, filing_status_single=None,
                           run_context=None, path_context=None, age_65_count=0):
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

    ordinary_standard_deduction_base, ordinary_brackets_base = (
        taxFedEngine.FEDERAL_ORDINARY_TAX_TABLES[filing_key]
    )

    _, qd_brackets_base = (
        taxFedEngine.FEDERAL_QUALIFIED_DIVIDEND_TAX_TABLES[filing_key]
    )

    # Apply the additional standard deduction for each filer age 65 or older.
    additional_deduction = taxFedEngine.FEDERAL_ADDITIONAL_DEDUCTION_AGE_65[filing_key]
    ordinary_standard_deduction_base += age_65_count * additional_deduction

    ordinary_standard_deduction = ordinary_standard_deduction_base * federal_inflation_factor
    ordinary_brackets = _inflate_brackets(ordinary_brackets_base, federal_inflation_factor)
    qd_brackets = _inflate_brackets(qd_brackets_base, federal_inflation_factor)

    state_brackets_base = taxStateEngine.get_state_tax_brackets(
        sim_config, filing_key, run_context
    )

    state_brackets = None
    if state_brackets_base is not None:
        state_brackets = _inflate_brackets(
            state_brackets_base, simulation_inflation_factor
        )

    year_cache = {
        "filing_status_single": filing_status_single,
        "ordinary_standard_deduction": ordinary_standard_deduction,
        "ordinary_brackets": ordinary_brackets,
        "qd_brackets": qd_brackets,
        "state_brackets": state_brackets,
        "social_security_wage_base": taxFedEngine.SOCIAL_SECURITY_WAGE_BASE * federal_inflation_factor,
        "payroll_tax_result": None,
    }

    path_context.tax_year_cache[year][filing_key] = year_cache
    return year_cache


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


def calculate_state_income_tax(
    total_income, year_cache, sim_config, run_context=None, *, state_income=None, trial_draw=None):
    if run_context.tax_base_year_anchor_factor is None:
        prepare_tax_run_context(sim_config, run_context)

    return taxStateEngine.calculate_state_income_tax(
        total_income, year_cache, run_context,
        state_income=state_income, trial_draw=trial_draw)

