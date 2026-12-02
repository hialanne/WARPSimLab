from dataclasses import replace

# run_sim_year_by_year_report.py

from datetime import datetime

from .simulation import run_pipeline
from src.warpsimlab.reports.report_data import YearByYearReportData
from src.warpsimlab.reports.year_by_year_report import generate_year_by_year_report


def _as_float(value, default=0.0):
    if value is None:
        return default

    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _array_value(results, key, index, default=0.0):
    values = results.get(key)

    if values is None:
        return default

    try:
        return _as_float(values[index], default=default)
    except (IndexError, TypeError, ValueError):
        return default


def _build_projection_period_label(results):
    years = results.get("year", [])

    if len(years) == 0:
        return "N/A"

    try:
        start_year = int(years[0])
        end_year = int(years[-1])
        return f"{start_year}-{end_year} ({len(years) - 1} Years)"
    except (TypeError, ValueError):
        return "N/A"

def _build_report_basis_label(sim_config):
    inflation_mode = getattr(sim_config, "inflation_mode", None)

    if inflation_mode == "real":
        return "Real Dollars (Inflation Adjusted)"

    if inflation_mode == "nominal":
        return "Raw Dollars (Future Nominal Values)"

    return "N/A"


def _build_age_value(person, index):
    if person is None:
        return None

    try:
        return int(getattr(person, "age", 0)) + int(index)
    except (TypeError, ValueError):
        return None


def _build_life_event(results, index):
    husband_death = bool(_array_value(results, "husband_death_event", index))
    wife_death = bool(_array_value(results, "wife_death_event", index))

    if husband_death and wife_death:
        return "Both Died"

    if husband_death:
        return "Your Death"

    if wife_death:
        return "Spouse's Death"

    return ""


def _build_filing_status(results, index):
    if bool(_array_value(results, "filing_status_single", index)):
        return "Single"

    return "Married Filing Jointly"


def _build_year_row(results, index, husband, wife, sim_config):
    pre_tax_assets = _array_value(results, "pre_tax_assets", index)
    post_tax_assets = _array_value(results, "post_tax_assets", index)
    roth_assets = _array_value(results, "roth_assets", index)
    hsa_assets = _array_value(results, "hsa_assets", index)
    real_estate = _array_value(results, "real_estate", index)

    total_portfolio = pre_tax_assets + post_tax_assets + roth_assets + hsa_assets
    pensions_and_annuities = _array_value(results, "pensions", index) + _array_value(results, "annuities", index)

    employee_401k_contributions = _array_value(results, "employee_401k_contributions", index)
    hsa_employee_contributions = _array_value(results, "hsa_employee_contributions", index)
    hsa_employer_contributions = _array_value(results, "hsa_employer_contributions", index)

    gross_wages = _array_value(results, "wages", index) + employee_401k_contributions + hsa_employee_contributions

    row = {
        "Year": _array_value(results, "year", index),
        "Age": _build_age_value(husband, index),
        "Life Event": _build_life_event(results, index),
        "Filing Status": _build_filing_status(results, index),
        "MAGI": _array_value(results, "magi", index),

        "Gross Wages": gross_wages,
        "Required RMD": (_array_value(results, "rmd_husband", index)
                         + _array_value(results, "rmd_wife", index)),
        "QCD": (_array_value(results, "qcd_husband", index)
                + _array_value(results, "qcd_wife", index)),
        "Taxable RMD": (_array_value(results, "taxable_rmd_husband", index)
                        + _array_value(results, "taxable_rmd_wife", index)),
        "Social Security": _array_value(results, "social_security", index),
        "Pensions and Annuities": pensions_and_annuities,
        "Special Income": _array_value(results, "special_income", index),

        "Bond Interest": _array_value(results, "bond_interest", index),
        "Cash Interest": _array_value(results, "cash_interest", index),
        "Qualified Equity Distribution": _array_value(results, "qualified_equity_distributions", index),
        "Retirement Withdrawals": _array_value(results, "withdrawal", index),
        "Cash Flow Shortfall": _array_value(results, "cash_flow_shortfall", index),
        "Funding Gap": _array_value(results, "funding_gap", index),
        "Emergency Pre-Tax Withdrawal": _array_value(results, "emergency_pre_tax_used", index),

        "Gross Income": _array_value(results, "gross_income", index),

        "Employee 401(k) / IRA": employee_401k_contributions,
        "Employee HSA Contribution": hsa_employee_contributions,
        "Employer HSA Contribution": hsa_employer_contributions,
        "Taxes": _array_value(results, "taxes", index),
        "Tax Bracket": _array_value(results, "tax_bracket", index),
        "Net Income": _array_value(results, "net_income", index),

        "Roth IRA Contributions": _array_value(results, "roth_ira_contributions", index),
        "Workplace Roth Contributions": _array_value(results, "roth_workplace_contributions", index),
        "Qualified HSA Withdrawal": _array_value(results, "hsa_qualified_withdrawals", index),
        "Taxable HSA Withdrawal": _array_value(results, "hsa_taxable_withdrawals", index),
        "Medicare Cost": _array_value(results, "medicare_cost", index),
        "IRMAA": _array_value(results, "irmaa", index),
        "Household Expenses": _array_value(results, "expenses", index),
        "Net Cash Flow": _array_value(results, "net_cash_flow", index),

        "Fund Expenses": _array_value(results, "fund_expenses", index),

        "Pre-Tax Equity": _array_value(results, "pre_tax_equity", index),
        "Pre-Tax Bonds": _array_value(results, "pre_tax_bonds", index),
        "Pre-Tax Cash": _array_value(results, "pre_tax_cash", index),
        "Pre-Tax Assets": pre_tax_assets,

        "Post-Tax Equity": _array_value(results, "post_tax_equity", index),
        "Post-Tax Bonds": _array_value(results, "post_tax_bonds", index),
        "Post-Tax Cash": _array_value(results, "post_tax_cash", index),
        "Post-Tax Assets": post_tax_assets,

        "Roth Equity": _array_value(results, "roth_equity", index),
        "Roth Bonds": _array_value(results, "roth_bonds", index),
        "Roth Cash": _array_value(results, "roth_cash", index),
        "Roth Assets": roth_assets,

        "HSA Equity": _array_value(results, "hsa_equity", index),
        "HSA Bonds": _array_value(results, "hsa_bonds", index),
        "HSA Cash": _array_value(results, "hsa_cash", index),
        "HSA Assets": hsa_assets,
        "Real Estate": real_estate,
        "Total Portfolio": total_portfolio,
        "Total Assets": total_portfolio + real_estate,
    }

    if getattr(sim_config, "second_person_enabled", False) and wife is not None:
        row["Age 1"] = row.pop("Age")
        row["Age 2"] = _build_age_value(wife, index)

    return row


def _build_year_rows(results, husband, wife, sim_config):
    years = results.get("year", [])
    return [_build_year_row(results, index, husband, wife, sim_config) for index in range(len(years))]


def build_year_by_year_report_data_from_pipeline(
    husband_portfolio,
    wife_portfolio,
    husband,
    wife,
    expenses,
    sim_config,
):
    original_config = sim_config

    sim_config = replace(sim_config, include_realestate=True, calculate_simulated_shortfall_rate=False)

    p = run_pipeline(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config, force_num_sims=1)

    sim_config = original_config

    results = p["summary_results"]
    report_options = dict(getattr(sim_config, "report_options", {}) or {})
    report_options["_always_use_expense_mode"] = bool(getattr(sim_config, "always_use_expense_mode", False))

    generated_timestamp = datetime.now()
    visible_report_id = generated_timestamp.strftime("%Y-%m-%d %H:%M:%S")

    return YearByYearReportData(
        report_options=report_options,
        report_metadata={
            "Report Title": "WARPSimLab Year-by-Year Details Report",
            "Generated Timestamp": visible_report_id,
            "Report ID": visible_report_id,
            "Report Type": "year_by_year_report",
            "Projection Period": _build_projection_period_label(results),
            "Report Basis": _build_report_basis_label(sim_config),
        },
        year_rows=_build_year_rows(results, husband, wife, sim_config),
        warnings=[],
    )


def run_sim_year_by_year_report(
    husband_portfolio,
    wife_portfolio,
    husband,
    wife,
    expenses,
    sim_config,
):
    report_data = build_year_by_year_report_data_from_pipeline(
        husband_portfolio,
        wife_portfolio,
        husband,
        wife,
        expenses,
        sim_config,
    )

    return generate_year_by_year_report(report_data)