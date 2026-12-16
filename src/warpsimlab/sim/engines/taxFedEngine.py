# taxFedEngine.py

from math import inf

from src.warpsimlab.utils.io_utils import load_federal_tax_data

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


FEDERAL_ORDINARY_TAX_TABLES = {}
FEDERAL_QUALIFIED_DIVIDEND_TAX_TABLES = {}
FEDERAL_ADDITIONAL_DEDUCTION_AGE_65 = {}

for _filing_status, _rules in _federal_tax_data["ordinary_income"].items():
    _standard_deduction = _rules["standard_deduction"]
    _qd_brackets = _federal_tax_data["qualified_dividends_ltcg"][_filing_status]["brackets"]

    FEDERAL_ORDINARY_TAX_TABLES[_filing_status] = (_standard_deduction, _rules["brackets"])
    FEDERAL_QUALIFIED_DIVIDEND_TAX_TABLES[_filing_status] = (_standard_deduction, _qd_brackets)
    FEDERAL_ADDITIONAL_DEDUCTION_AGE_65[_filing_status] = _rules["additional_standard_deduction_age_65"]

# --------------------------------------
# Social Security benefit taxation
# --------------------------------------

_ss_tax_data = _federal_tax_data["social_security_taxation"]

SS_PROVISIONAL_INCOME_FRACTION = _ss_tax_data["provisional_income_fraction"]
SS_LOWER_INCLUSION_RATE = _ss_tax_data["lower_inclusion_rate"]
SS_UPPER_INCLUSION_RATE = _ss_tax_data["upper_inclusion_rate"]

SS_SINGLE_LOWER_THRESHOLD = _ss_tax_data["thresholds"]["Single"]["lower"]
SS_SINGLE_UPPER_THRESHOLD = _ss_tax_data["thresholds"]["Single"]["upper"]

SS_MFJ_LOWER_THRESHOLD = _ss_tax_data["thresholds"]["Other"]["lower"]
SS_MFJ_UPPER_THRESHOLD = _ss_tax_data["thresholds"]["Other"]["upper"]


def calculate_federal_ordinary_income(ordinary_income, qualified_equity_distributions,
                                      gross_social_security, tax_exempt_interest, year_cache):
    """
    Calculate federal ordinary income and taxable Social Security benefits.
    Input ordinary income includes gross Social Security benefits.
    Social Security thresholds are fixed nominal amounts.
    """

    if gross_social_security <= 0.0:
        return ordinary_income, 0.0

    ordinary_income_excluding_ss = ordinary_income - gross_social_security

    if year_cache["filing_status_single"]:
        lower_threshold = SS_SINGLE_LOWER_THRESHOLD
        upper_threshold = SS_SINGLE_UPPER_THRESHOLD
    else:
        lower_threshold = SS_MFJ_LOWER_THRESHOLD
        upper_threshold = SS_MFJ_UPPER_THRESHOLD

    provisional_income = (ordinary_income_excluding_ss + qualified_equity_distributions +
                          tax_exempt_interest + gross_social_security * SS_PROVISIONAL_INCOME_FRACTION)

    if provisional_income <= lower_threshold:
        return ordinary_income_excluding_ss, 0.0

    lower_benefit_limit = gross_social_security * SS_LOWER_INCLUSION_RATE

    if provisional_income <= upper_threshold:
        taxable_ss = (provisional_income - lower_threshold) * SS_LOWER_INCLUSION_RATE
        if taxable_ss > lower_benefit_limit:
            taxable_ss = lower_benefit_limit
    else:
        lower_tier_amount = (upper_threshold - lower_threshold) * SS_LOWER_INCLUSION_RATE
        if lower_tier_amount > lower_benefit_limit:
            lower_tier_amount = lower_benefit_limit

        upper_tier_amount = (provisional_income - upper_threshold) * SS_UPPER_INCLUSION_RATE
        upper_benefit_limit = gross_social_security * SS_UPPER_INCLUSION_RATE

        taxable_ss = lower_tier_amount + upper_tier_amount
        if taxable_ss > upper_benefit_limit:
            taxable_ss = upper_benefit_limit

    return ordinary_income_excluding_ss + taxable_ss, taxable_ss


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




