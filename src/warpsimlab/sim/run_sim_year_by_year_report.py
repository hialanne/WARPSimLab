# run_sim_year_by_year_report.py

from dataclasses import replace

from datetime import datetime

from .simulation import run_pipeline
from .engines.withdrawalEngine import use_expenses_this_year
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
        return f"{start_year}-{end_year}"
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

    return "Filing Jointly"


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

    gross_wages = _array_value(results, "wages", index) + employee_401k_contributions + hsa_employee_contributions

    # Gross household income excludes transfers from the investment portfolio.
    gross_income = gross_wages + pensions_and_annuities
    gross_income += _array_value(results, "social_security", index)
    gross_income += _array_value(results, "special_income", index)

    cash_rmd = _array_value(results, "rmd", index) - _array_value(results, "reinvested_rmd", index)

    cash_source = "Cash from Portfolio"
    if sim_config.include_realestate:
        cash_source = "Cash from Assets"

    # Combine all sources of asset funding available for household spending.
    funding = cash_rmd + _array_value(results, "hsa_qualified_withdrawals", index)
    funding += _array_value(results, "cash_flow_shortfall", index)
    funding += _array_value(results, "withdrawal", index)
    funding += _array_value(results, "tax_funding_withdrawal", index)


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

        "Gross Income": gross_income,
        cash_source: funding,

        "Employee 401(k) / IRA": employee_401k_contributions,
        "Employee HSA Contribution": hsa_employee_contributions,
        "Taxes": _array_value(results, "taxes", index),
        "Tax Bracket": _array_value(results, "tax_bracket", index),

        "Roth IRA Contributions": _array_value(results, "roth_ira_contributions", index),
        "Workplace Roth Contributions": _array_value(results, "roth_workplace_contributions", index),
        "Funding Gap": _array_value(results, "funding_gap", index),
        "Medicare Cost": _array_value(results, "medicare_cost", index),
        "IRMAA": _array_value(results, "irmaa", index),
        "Household Expenses": _array_value(results, "expenses", index),
        "Net Cash Flow": _array_value(results, "net_cash_flow", index),

        "Gains/Losses": float(results["investment_gains"][index]),
        "Fund Expenses": float(results["fund_expenses"][index]),
        "Deposits": float(results["portfolio_deposits"][index]),
        "Withdrawals": float(results["portfolio_withdrawals"][index]),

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

    if not sim_config.always_use_expense_mode:
        row["Scheduled Withdrawal"] = None
        if index > 0 and row["Year"] != results["terminal_year"]:
            use_expenses = use_expenses_this_year(sim_config, husband, wife, index,
                                                  results["husband_alive"][index], results["wife_alive"][index])
            if not use_expenses:
                row["Scheduled Withdrawal"] = float(results["scheduled_withdrawal"][index])

    # Detailed shows RMDs and HSA payments separately from other funding.
    rmd = float(results["rmd"][index])
    other_cash = float(results["cash_flow_shortfall"][index])
    other_cash += float(results["withdrawal"][index]) + float(results["tax_funding_withdrawal"][index])

    net_income = gross_income - employee_401k_contributions - hsa_employee_contributions
    row["Net Household Income"] = net_income + rmd - row["Taxes"]
    row["RMDs"] = rmd
    row["HSA Payments"] = float(results["hsa_qualified_withdrawals"][index])

    # Only retirement withdrawal years have a numeric schedule, including zero.
    if row.get("Scheduled Withdrawal") is not None:
        # Restore Roth funding because contributions are displayed separately.
        other_cash += row["Roth IRA Contributions"] + row["Workplace Roth Contributions"]
        returned = float(results["reinvested_rmd"][index])
    else:
        returned = row["Net Cash Flow"] + row["HSA Payments"]
        if returned < 0.0:
            returned = 0.0

    row["Other " + cash_source] = other_cash
    row["Returned to Savings"] = returned

    return row


def _build_year_rows(results, husband, wife, sim_config):
    years = results.get("year", [])
    return [_build_year_row(results, index, husband, wife, sim_config) for index in range(len(years))]


def run_report_projection(
    husband_portfolio,
    wife_portfolio,
    husband,
    wife,
    expenses,
    sim_config,
):
    report_config = replace(sim_config, results_mode="fill", calculate_simulated_shortfall_rate=False)
    p, run_context = run_pipeline(
        husband_portfolio, wife_portfolio, husband, wife, expenses, report_config,
        force_num_sims=1, return_run_context=True, build_plot_data=False
    )

    results = p["summary_results"].copy()

    # Include property in Total Assets even when it cannot fund withdrawals.
    if not sim_config.include_realestate:
        property_value = husband_portfolio.real_estate
        if sim_config.second_person_enabled:
            property_value += wife_portfolio.real_estate

        growth = 1.0 + run_context.deterministic_re_return
        inflation = 1.0 + run_context.constant_inflation_rate
        property_values = []
        for index, year in enumerate(results["year"]):
            if index > 0:
                if year == results["terminal_year"]:
                    property_values.append(property_values[-1])
                    continue
                property_value *= growth

            value = property_value
            if sim_config.inflation_mode == "real":
                value /= inflation ** index
            property_values.append(value)

        results["real_estate"] = property_values

    return p, results


def build_year_by_year_report_data_from_pipeline(
    husband_portfolio,
    wife_portfolio,
    husband,
    wife,
    expenses,
    sim_config,
):
    p, results = run_report_projection(
        husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config
    )

    report_options = dict(getattr(sim_config, "report_options", {}) or {})

    # Exclude the opening balance and final death snapshot from operating years.
    years_simulated = len(results["year"]) - 1
    if results["terminal_year"] >= 0 and years_simulated > 0:
        years_simulated -= 1

    report_options["_years_simulated"] = years_simulated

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