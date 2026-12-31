# run_sim_summary_report.py

from dataclasses import replace

import os
from datetime import datetime

from .simulation import run_pipeline
from .run_sim_year_by_year_report import run_report_projection, _build_year_row
from src.warpsimlab.plots.plotYearlyIncome import build_income_plot_breakdown, build_cashflow_plot_breakdown
from src.warpsimlab.reports.report_data import SummaryReportData
from src.warpsimlab.reports.summary_report import generate_summary_report
from src.warpsimlab.utils.person_labels import person_display_name
from src.warpsimlab.utils.utilities import select_summary_years
from src.warpsimlab.reports.report_plot_helpers import (
    save_cumulative_operating_balance_report_plot,
    save_income_projection_report_plot,
    save_portfolio_projection_report_plot,
)
from src.warpsimlab.utils.constants import MONTE_CARLO_DEPLETION_RUNS


def _get_report_option(report_options, path, default=False):
    target = report_options

    for key in path:
        if not isinstance(target, dict) or key not in target:
            return default
        target = target[key]

    return target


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


def _rate_fraction_to_percent(value):
    if value is None:
        return None

    return _as_float(value) * 100.0


def _build_report_warnings(report_options):
    return []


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


def _build_portfolio_milestone(results, index, activity_index):
    pre_tax_assets = _array_value(results, "pre_tax_assets", index)
    post_tax_assets = _array_value(results, "post_tax_assets", index)
    roth_assets = _array_value(results, "roth_assets", index)
    hsa_assets = _array_value(results, "hsa_assets", index)
    real_estate = _array_value(results, "real_estate", index)

    total_portfolio = pre_tax_assets + post_tax_assets + roth_assets + hsa_assets

    activity = {}
    if activity_index > 0:
        activity = {
            "Gains/Losses": float(results["investment_gains"][activity_index]),
            "Fund Expenses": float(results["fund_expenses"][activity_index]),
            "Deposits": float(results["portfolio_deposits"][activity_index]),
            "Withdrawals": float(results["portfolio_withdrawals"][activity_index]),
        }

    return {
        "Year": _array_value(results, "year", index),
        "Pre-Tax Assets": pre_tax_assets,
        "Post-Tax Assets": post_tax_assets,
        "Roth Assets": roth_assets,
        "HSA Assets": hsa_assets,
        "Total Portfolio": total_portfolio,
        "Real Estate": real_estate,
        "Total Assets": total_portfolio + real_estate,
        "Activity Year": int(results["year"][activity_index]),
        "Activity": activity,
    }


def _build_income_milestone(results, index, husband, wife, sim_config):
    row = _build_year_row(results, index, husband, wife, sim_config)

    cash_label = "Other Cash from Portfolio"
    if sim_config.include_realestate:
        cash_label = "Other Cash from Assets"

    values = {
        "Year": row["Year"],
        "Gross Wages": row["Gross Wages"],
        "Social Security": row["Social Security"],
        "Pensions and Annuities": row["Pensions and Annuities"],
        "Special Income": row["Special Income"],
        "Gross Household Income": float(results["gross_household_income"][index]),
        "Employee 401(k) / IRA Contributions": row["Employee 401(k) / IRA"],
        "Employee HSA Contributions": row["Employee HSA Contribution"],
        "RMDs": row["RMDs"],
        "Taxes": row["Taxes"],
        "Net Household Income": row["Net Household Income"],
    }

    if "Scheduled Withdrawal" in row:
        values["Scheduled Withdrawal"] = row["Scheduled Withdrawal"]

    values["HSA Payments"] = row["HSA Payments"]
    values[cash_label] = row[cash_label]
    values["Roth Contributions"] = row["Roth IRA Contributions"] + row["Workplace Roth Contributions"]
    values["Medicare and IRMAA"] = row["Medicare Cost"] + row["IRMAA"]
    values["Household Expenses"] = row["Household Expenses"]
    values["Net Cash Flow"] = row["Net Cash Flow"]
    values["Returned to Savings"] = row["Returned to Savings"]
    values["Funding Gap"] = row["Funding Gap"]

    return values


def _build_portfolio_milestones(results, husband, wife, sim_config):
    last, retirement, compare, _ = select_summary_years(results, husband, wife, sim_config)

    if compare:
        middle = retirement
        title = "Retirement"
    else:
        middle = (last + 1) // 2
        title = "Mid-Simulation"

    first = 0
    if last > 0:
        first = 1

    end = len(results["year"]) - 1

    return {
        "Start of Simulation": _build_portfolio_milestone(results, 0, first),
        title: _build_portfolio_milestone(results, middle, middle),
        "End of Simulation": _build_portfolio_milestone(results, end, last),
    }


def _build_income_milestones(results, husband, wife, sim_config):
    _, _, _, headings = select_summary_years(results, husband, wife, sim_config)

    milestones = {}
    for index, label in headings.items():
        title = label.replace("\n", " ")
        milestones[title] = _build_income_milestone(results, index, husband, wife, sim_config)

    return milestones


def _build_simulation_totals(results, simulated_shortfall_rate=None):
    pre_tax_assets = results.get("pre_tax_assets", [])
    post_tax_assets = results.get("post_tax_assets", [])

    roth_assets = results.get("roth_assets")
    if roth_assets is None:
        roth_assets = [0.0] * len(pre_tax_assets)

    hsa_assets = results.get("hsa_assets")
    if hsa_assets is None:
        hsa_assets = [0.0] * len(pre_tax_assets)

    length = min(len(pre_tax_assets), len(post_tax_assets), len(roth_assets), len(hsa_assets))

    total_portfolio = [
        _as_float(pre_tax_assets[i])
        + _as_float(post_tax_assets[i])
        + _as_float(roth_assets[i])
        + _as_float(hsa_assets[i])
        for i in range(length)
    ]

    if total_portfolio:
        portfolio_start = float(total_portfolio[0])
        portfolio_end = float(total_portfolio[-1])
        maximum_portfolio = float(max(total_portfolio))
        minimum_portfolio = float(min(total_portfolio))
    else:
        portfolio_start = 0.0
        portfolio_end = 0.0
        maximum_portfolio = 0.0
        minimum_portfolio = 0.0

    # Include all asset funding available for household spending.
    cash = build_cashflow_plot_breakdown(results, len(results["year"]))
    funding = cash["rmd"] + cash["hsa_qualified_withdrawals"] + cash["withdrawal"]

    if simulated_shortfall_rate is None:
        simulated_shortfall_rate = results.get("simulated_shortfall_rate")

    return {
        "Portfolio Start": portfolio_start,
        "Portfolio End": portfolio_end,
        "Maximum Portfolio": maximum_portfolio,
        "Minimum Portfolio": minimum_portfolio,
        "Total Income": float(results["gross_household_income"].sum()),
        "Total QCDs": float(sum(results.get("qcd_husband", [])) + sum(results.get("qcd_wife", []))),
        "Total Taxable RMDs": float(sum(results.get("taxable_rmd_husband", []))
                                    + sum(results.get("taxable_rmd_wife", []))),
        "Taxes Paid": float(sum(results.get("taxes", []))),
        "Lifetime Medicare Cost": float(sum(results.get("medicare_cost", []))),
        "Lifetime IRMAA": float(sum(results.get("irmaa", []))),
        "Household Expenses": float(sum(results.get("expenses", []))),
        "Lifetime Funding Gap": float(sum(results.get("funding_gap", []))),
        "Total Asset Funding": float(funding.sum()),
        "Fund Expenses": float(sum(results.get("fund_expenses", []))),
        "Scenarios That Depleted Portfolio": simulated_shortfall_rate,
    }


def _build_simulation_snapshot(sim_config, results):
    years = results.get("year", [])
    effective_years = len(years) - 1 if len(years) > 0 else 0

    # Exclude the terminal death snapshot from operating years.
    if results["terminal_year"] >= 0 and effective_years > 0:
        effective_years -= 1

    statistics = sim_config.market_period_selection["statistics"]
    inflation = statistics["inflation"]["geometric_mean"] + sim_config.inflation_delta * 100.0

    if len(years) > 0:
        projection_end_year = int(years[-1])
    else:
        projection_end_year = getattr(sim_config, "start_year", None)

    return {
        "Start Year": getattr(sim_config, "start_year", None),
        "Years Simulated": effective_years,
        "Configured Years": getattr(sim_config, "years_to_simulate", None),
        "Projection End Year": projection_end_year,
        "Inflation Rate": inflation,
        "Plot Mode": getattr(sim_config, "inflation_mode", None),
        "Second Person Enabled": getattr(sim_config, "second_person_enabled", None),
        "Taxes Enabled": getattr(sim_config, "calculate_income_taxes", None),
        "Payroll Taxes Enabled": getattr(sim_config, "calculate_payroll_taxes", None),
        "State Taxes Enabled": getattr(sim_config, "calculate_state_taxes", None),
        "State of Residence": getattr(sim_config, "state_of_residence", None),
        "Withdrawal Strategy": _friendly_label(getattr(sim_config, "retirement_withdraw_mode", None)),
        "Rebalance Strategy": getattr(sim_config, "sim_initial_allocation_mode", None),
        "Include Real Estate": sim_config.include_realestate,
        "Expense Mode": sim_config.always_use_expense_mode,
    }


def _friendly_label(value):
    labels = {
        "monte_carlo": "Monte Carlo",
        "historical_windows": "Historical Windows",
        "rolling_overlapping_all": "Rolling Overlapping Windows",
        "maintain-current-allocation": "Maintain Current Allocation",
        "Percentage": "Initial Percentage",
        "Percentage + Inflation": "Initial Percentage + Inflation",
        "none": "None",
        "None": "None",
        "Off": "Off",
    }

    return labels.get(value, value)


def _portfolio_value(portfolio, attr):
    if portfolio is None:
        return 0.0

    return _as_float(getattr(portfolio, attr, 0.0))


def _portfolio_total(portfolio, attrs):
    return sum(_portfolio_value(portfolio, attr) for attr in attrs)


def _build_portfolio_inputs(husband_portfolio, wife_portfolio, sim_config):
    show_wife = getattr(sim_config, "second_person_enabled", False) and wife_portfolio is not None

    portfolio_columns = ["Asset / Account Type", "You"]

    if show_wife:
        portfolio_columns.append("Spouse")

    portfolio_columns.append("Total")

    asset_rows = [
        ("Stocks Pre-Tax", ["equity_pre"]),
        ("Stocks Post-Tax", ["equity_post"]),
        ("Stocks Roth", ["equity_roth"]),
        ("Stocks HSA", ["hsa_equity"]),

        ("Bonds Pre-Tax", ["bond_pre"]),
        ("Bonds Post-Tax", ["bond_post"]),
        ("Bonds Roth", ["bond_roth"]),
        ("Bonds HSA", ["hsa_bond"]),

        ("Cash Pre-Tax", ["cash_pre"]),
        ("Cash Post-Tax", ["cash_post"]),
        ("Cash Roth", ["cash_roth"]),
        ("Cash HSA", ["hsa_cash"]),

        ("Real Estate", ["real_estate"]),

        (
            "Total Portfolio",
            [
                "equity_pre", "equity_post", "equity_roth",
                "bond_pre", "bond_post", "bond_roth",
                "cash_pre", "cash_post", "cash_roth",
                "hsa_cash", "hsa_equity", "hsa_bond",
            ],
        ),
        (
            "Total Assets",
            [
                "equity_pre", "equity_post", "equity_roth",
                "bond_pre", "bond_post", "bond_roth",
                "cash_pre", "cash_post", "cash_roth",
                "hsa_cash", "hsa_equity", "hsa_bond",
                "real_estate",
            ],
        ),
    ]

    rows = []

    for label, attrs in asset_rows:
        husband_value = _portfolio_total(husband_portfolio, attrs)
        wife_value = _portfolio_total(wife_portfolio, attrs) if show_wife else 0.0
        total_value = husband_value + wife_value

        row = [label, _fmt_assumption_currency(husband_value)]

        if show_wife:
            row.append(_fmt_assumption_currency(wife_value))

        row.append(_fmt_assumption_currency(total_value))
        rows.append(row)

    return {
        "Starting Portfolio Inputs": {
            "type": "table",
            "columns": portfolio_columns,
            "rows": rows,
        },
        "Portfolio Settings": {
            "Fund Expenses Enabled": getattr(sim_config, "use_fund_expenses", None),
            "Fund Expense Rate": _rate_fraction_to_percent(getattr(sim_config, "fund_expense", None)),
            "Rebalance Strategy": _friendly_label(getattr(sim_config, "sim_initial_allocation_mode", None)),
            "Rebalance Every Year": getattr(sim_config, "rebalance_every_year", None),
        },
    }


def _build_household_retirement_table(husband, wife, sim_config):
    show_wife = getattr(sim_config, "second_person_enabled", False) and wife is not None

    if show_wife:
        columns = ["Field", "You", "Spouse", "Total"]
    else:
        columns = ["Field", "You"]

    fields = [
        ("Age at Start", "age", _fmt_assumption_number, False),
        ("Sex", "sex", _fmt_assumption_sex, False),
        ("Retirement Age", "retire_age", _fmt_assumption_number, False),
        ("Modeled Death Age", "modeled_death_age", _fmt_assumption_number, False),
        ("Medicare Start Age", "medicare_start_age", _fmt_assumption_number, False),
        ("Annual Medicare Cost", "medicare_annual_cost", _fmt_assumption_currency, True),
        ("Salary / Wages", "income", _fmt_assumption_currency, True),
        ("Social Security Amount", "ss", _fmt_assumption_currency, True),
        ("Social Security Start Age", "ss_age", _fmt_assumption_number, False),
        ("Pension Amount", "pension", _fmt_assumption_currency, True),
        ("Pension Start Age", "pension_age", _fmt_assumption_number, False),
        ("Pension COLA (% of Inflation)", "pension_inflation_adjustment_pct", _fmt_assumption_percent, False),
        ("Annuity Amount", "annuity", _fmt_assumption_currency, True),
        ("Annuity Start Age", "annuity_age", _fmt_assumption_number, False),
        ("Employee 401(k) / IRA", "annual_401k_contribution", _fmt_assumption_currency, True),
        ("Employee HSA Contribution", "annual_hsa_contribution", _fmt_assumption_currency, True),
        ("Employer HSA Contribution", "annual_hsa_employer_contribution", _fmt_assumption_currency, True),
        ("Employer Match", "annual_employer_match", _fmt_assumption_currency, True),
    ]

    rows = []

    for field_label, attr, formatter, include_total in fields:
        husband_raw = getattr(husband, attr, None)
        row = [field_label, formatter(husband_raw)]

        if show_wife:
            wife_raw = getattr(wife, attr, None)
            row.append(formatter(wife_raw))

            if include_total:
                total = _as_float(husband_raw) + _as_float(wife_raw)
                row.append(_fmt_assumption_currency(total))
            else:
                row.append("")

        rows.append(row)

    return {
        "type": "table",
        "columns": columns,
        "rows": rows,
    }


def _build_expense_rows(expenses):
    if expenses is None:
        return []

    if hasattr(expenses, "get_expenses"):
        raw_expenses = expenses.get_expenses()
    elif isinstance(expenses, list):
        raw_expenses = expenses
    else:
        raw_expenses = []

    rows = []

    for expense in raw_expenses:
        if not isinstance(expense, dict):
            continue

        rows.append({
            "Description": expense.get("comment") or "Expense",
            "Start Year": expense.get("start_year"),
            "End Year": expense.get("end_year") or "Ongoing",
            "Annual Amount": expense.get("cost"),
            "HSA Eligible": bool(expense.get("is_hsa_eligible", False)),
        })

    return rows


def _build_special_income_rows(sim_config):
    streams = getattr(sim_config, "special_income_streams", []) or []
    mode_labels = {"inflation": "Inflation", "fixed": "Fixed Annual", "none": "None"}
    rows = []

    for stream in streams:
        if not isinstance(stream, dict):
            continue

        adjustment_mode = stream.get("adjustment_mode", "inflation")
        adjustment_pct = stream.get("adjustment_pct", stream.get("inflation_adjustment_pct", 100.0))

        rows.append({
            "Owner": person_display_name(stream.get("owner")),
            "Description": stream.get("name") or "Special Income",
            "Annual Amount": stream.get("amount"),
            "Start Age": stream.get("start_age"),
            "End Age": stream.get("end_age"),
            "Enabled": bool(stream.get("enabled", True)),
            "Taxable": bool(stream.get("taxable", True)),
            "Annual Increase": mode_labels.get(adjustment_mode, str(adjustment_mode)),
            "Adjustment Percent": adjustment_pct,
        })

    return rows


def _build_withdrawal_assumptions(sim_config):
    settings = {}

    if sim_config.always_use_expense_mode:
        settings["Spending Mode"] = "Expense Mode"
        settings["Spending Basis"] = "Entered household expenses throughout the simulation."
    else:
        settings["Spending Mode"] = "Withdrawal Mode"
        settings["Before Retirement"] = "Entered expenses apply until all surviving household members retire."

        mode = sim_config.retirement_withdraw_mode
        settings["Withdrawal Method"] = _friendly_label(mode)

        if mode in ("Percentage", "Percentage + Inflation"):
            settings["Initial Withdrawal Rate"] = float(sim_config.retirement_withdraw_pct)
            settings["Withdrawal Base"] = "The selected percentage of the opening portfolio in the first withdrawal year."
        elif mode in ("Fixed Dollar Amount", "Fixed Dollar Amount + Inflation"):
            settings["Annual Withdrawal Base"] = float(sim_config.retirement_withdraw_dollars)

        if mode == "Percentage + Inflation":
            settings["Inflation Adjustment"] = "Begins in the first withdrawal year and continues annually."
        elif mode == "Fixed Dollar Amount + Inflation":
            settings["Inflation Adjustment"] = "Begins at the start of the simulation, including years before retirement."
        elif mode == "Off":
            settings["Withdrawal Schedule"] = "No scheduled withdrawals. Mandatory payments still apply."
        else:
            settings["Inflation Adjustment"] = "None. The scheduled dollar amount stays constant."

        settings["Gross Withdrawals"] = "RMDs and QCDs count toward the schedule. QCDs provide no spending cash."
        settings["Mandatory Costs"] = "Taxes and Medicare costs can require additional withdrawals."

    settings["Real Estate Available for Spending"] = sim_config.include_realestate

    return settings


def _build_sequence_of_returns_assumptions(sim_config):
    if not getattr(sim_config, "sequence_risk_enabled", False):
        return None

    return {
        "Enabled": True,
        "Scenario Timing": getattr(sim_config, "sequence_risk_timing", None),
        "Scenario Length": getattr(sim_config, "sequence_risk_length", None),
        "Scenario Depth": getattr(sim_config, "sequence_risk_depth", None),
    }


def _build_assumptions_summary(
    husband,
    wife,
    husband_portfolio,
    wife_portfolio,
    expenses,
    sim_config,
    report_options,
):
    household = _build_household_retirement_table(husband, wife, sim_config)
    withdrawal_assumptions = _build_withdrawal_assumptions(sim_config)
    sequence_assumptions = _build_sequence_of_returns_assumptions(sim_config)
    statistics = sim_config.market_period_selection["statistics"]
    inflation = statistics["inflation"]["geometric_mean"] + sim_config.inflation_delta * 100.0

    assumptions = {
        "Household & Retirement": household,

        "Portfolio Inputs": _build_portfolio_inputs(husband_portfolio, wife_portfolio, sim_config),

        "Expense Inputs": {
            "type": "table",
            "empty_message": "No additional expense entries.",
            "rows": _build_expense_rows(expenses),
        },

        "Special Income Inputs": {
            "type": "table",
            "empty_message": "No special income entries.",
            "rows": _build_special_income_rows(sim_config),
        },

        "Market & Inflation Assumptions": {
            "Inflation Rate": inflation,
            "Equity / Stock Geometric Mean Return": statistics["equities"]["geometric_mean"],
            "Bond Geometric Mean Return": statistics["bonds"]["geometric_mean"],
            "Cash Geometric Mean Return": statistics["cash"]["geometric_mean"],
            "Real Estate Geometric Mean Return": statistics["real_estate"]["geometric_mean"],
            "Equity / Stock Arithmetic Mean Return": statistics["equities"]["arithmetic_mean"],
            "Bond Arithmetic Mean Return": statistics["bonds"]["arithmetic_mean"],
            "Cash Arithmetic Mean Return": statistics["cash"]["arithmetic_mean"],
            "Equity / Stock Sample Standard Deviation": statistics["equities"]["standard_deviation"],
            "Bond Sample Standard Deviation": statistics["bonds"]["standard_deviation"],
            "Cash Sample Standard Deviation": statistics["cash"]["standard_deviation"],
            "Real Estate Sample Standard Deviation": statistics["real_estate"]["standard_deviation"],
            "Sequence Risk Enabled": getattr(sim_config, "sequence_risk_enabled", None),
        },

        "Tax Assumptions": {
            "Initial Tax Filing Status": getattr(sim_config, "tax_filing_status", None),
            "Calculate Income Taxes": getattr(sim_config, "calculate_income_taxes", None),
            "Calculate Payroll Taxes": getattr(sim_config, "calculate_payroll_taxes", None),
            "Calculate State Taxes": getattr(sim_config, "calculate_state_taxes", None),
            "State of Residence": getattr(sim_config, "state_of_residence", None),
            "Include RMDs": getattr(sim_config, "include_rmd", None),
        },
        "Medicare & IRMAA Assumptions": {
            "IRMAA Enabled": getattr(sim_config, "irmaa_enabled", None),
            "Historical MAGI Provided": bool(getattr(sim_config, "historical_magi", None)),
        },
    }

    assumptions["Spending and Withdrawals"] = withdrawal_assumptions

    if sim_config.second_person_enabled:
        assumptions["Survivor Assumptions"] = {
            "Household Expenses": "75% of entered expenses starting in the year of first death, while expenses apply.",
            "Social Security": "The larger benefit applies once the survivor reaches their selected claiming age.",
            "Pensions and Annuities": "Payments end at the owner's modeled death.",
            "Financial Assets": "The surviving spouse receives the deceased spouse's financial accounts.",
            "Tax Filing Status": "Joint in the year of first death. Single beginning the following year.",
        }

    if sequence_assumptions is not None:
        assumptions["Sequence-of-Returns Scenario"] = sequence_assumptions

    return assumptions


def _get_report_output_folder():
    return os.path.join(os.path.expanduser("~"), "Desktop", "WARPSimLab", "Reports")


def _safe_report_id(report_id):
    return "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in str(report_id))


def _save_portfolio_plot(
    husband_portfolio,
    wife_portfolio,
    husband,
    wife,
    expenses,
    sim_config,
    *,
    output_folder,
    filename,
    results_mode,
    sim_type,
    risk_analysis_mode=None,
    force_num_sims=None,
    calculate_simulated_shortfall_rate=True,
    simulated_shortfall_rate=None,
    save_plot=True,
    warnings=None,
):

    sim_config = replace(sim_config, results_mode=results_mode, sim_type=sim_type,
        calculate_simulated_shortfall_rate=calculate_simulated_shortfall_rate)

    if risk_analysis_mode is not None:
        sim_config = replace(sim_config, risk_analysis_mode=risk_analysis_mode)

    # Risk reports measure depletion of liquid/investment portfolio assets.
    # Real estate is excluded by default to match Monte Carlo and Historical Window plots.
    sim_config = replace(sim_config, include_realestate=False)

    balances_only = results_mode in ("risk_analysis", "fill")

    p = run_pipeline(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config,
                     force_num_sims=force_num_sims, balances_only=balances_only)

    p["portfolio_plot_data"].total_label = "Total Portfolio"

    if simulated_shortfall_rate is not None:
        p["portfolio_plot_data"].simulated_shortfall_rate = simulated_shortfall_rate

    image_path = None

    if save_plot:
        try:
            image_path = save_portfolio_projection_report_plot(
                output_folder=output_folder, filename=filename, years_list=p["years_list"],
                portfolio_plot_data=p["portfolio_plot_data"], sim_config=sim_config,
                husband=husband, wife=wife, summary_results=None)
        except Exception as exc:
            if warnings is None:
                raise
            warnings.append(f"Could not save {filename}: {exc}")

    return {
        "image_path": image_path,
        "simulated_shortfall_rate": getattr(p["portfolio_plot_data"], "simulated_shortfall_rate", None),
    }



def _save_income_plot(
    husband_portfolio,
    wife_portfolio,
    husband,
    wife,
    expenses,
    sim_config,
    *,
    output_folder,
    filename,
    results_mode,
    sim_type,
    force_num_sims=1,
):

    sim_config = replace(sim_config, results_mode=results_mode, sim_type=sim_type, calculate_simulated_shortfall_rate=False)

    p = run_pipeline(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config, force_num_sims=force_num_sims)

    flow_years = p["years"]

    if p["summary_results"].get("terminal_year", -1) >= 0 and flow_years > 0:
        flow_years -= 1

    flow_end = flow_years + 1

    if sim_type == "income_sim":
        plot_breakdown = build_income_plot_breakdown(p["summary_results"], flow_end)

    elif sim_type == "cashflow_sim":
        plot_breakdown = build_cashflow_plot_breakdown(p["summary_results"], flow_end)

    else:
        raise ValueError(f"Unsupported report income plot sim_type: {sim_type}")

    plot_total = sum(plot_breakdown.values())

    return save_income_projection_report_plot(
        output_folder=output_folder,
        filename=filename,
        years_to_simulate=flow_years,
        net_profit=p["net_profit"][:flow_end],
        net_income=plot_total,
        breakdown=plot_breakdown,
        taxes=p["taxes"][:flow_end],
        expenses=p["expense_amt"][:flow_end],
        husband=husband,
        wife=wife,
        sim_config=sim_config,
    )



def _build_report_plot_assets(
    p,
    report_options,
    report_id,
    husband_portfolio,
    wife_portfolio,
    husband,
    wife,
    expenses,
    sim_config,
    warnings,
):
    output_folder = _get_report_output_folder()
    safe_report_id = _safe_report_id(report_id)
    assets_folder = os.path.join(output_folder, f"executive_summary_{safe_report_id}_assets")

    plot_assets = {}
    report_shortfall_rate = None

    show_rate = sim_config.show_simulated_shortfall_rate
    include_mc = _get_report_option(report_options, ["portfolio_visuals", "include_monte_carlo_analysis"], False)
    include_hw = _get_report_option(report_options, ["portfolio_visuals", "include_historical_windows_analysis"], False)

    # Always calculate the standard depletion probability for the Executive Summary.
    # Reuse the same Monte Carlo execution for the optional projection.
    try:
        plot_result = _save_portfolio_plot(
            husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config,
            output_folder=assets_folder, filename="monte_carlo_analysis.png",
            results_mode="risk_analysis", sim_type="portfolio_sim", risk_analysis_mode="monte_carlo",
            force_num_sims=None if include_mc else MONTE_CARLO_DEPLETION_RUNS,
            calculate_simulated_shortfall_rate=True, save_plot=include_mc, warnings=warnings)

        report_shortfall_rate = plot_result["simulated_shortfall_rate"]

        if include_mc and plot_result["image_path"] is not None:
            plot_assets["monte_carlo_analysis"] = {
                "path": plot_result["image_path"],
                "title": "Monte Carlo Analysis",
                "alt": "Monte Carlo portfolio projection range",
            }

    except Exception as exc:
        warnings.append(f"Monte Carlo analysis could not be calculated: {exc}")

    # Historical Windows retains its independent historical depletion statistics.
    if include_hw:
        try:
            plot_result = _save_portfolio_plot(
                husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config,
                output_folder=assets_folder, filename="historical_windows_analysis.png",
                results_mode="risk_analysis", sim_type="portfolio_sim", risk_analysis_mode="historical_windows",
                calculate_simulated_shortfall_rate=show_rate)

            plot_assets["historical_windows_analysis"] = {
                "path": plot_result["image_path"],
                "title": "Historical Windows Analysis",
                "alt": "Historical rolling-window portfolio projection range",
            }

        except Exception as exc:
            warnings.append(f"Historical Windows plot could not be generated: {exc}")

    # Allow deterministic plots to render if depletion statistics are unavailable.
    if report_shortfall_rate is None:
        sim_config = replace(sim_config, show_simulated_shortfall_rate=False)

    if _get_report_option(report_options, ["portfolio_visuals", "include_normal_projection"], False):
        try:
            plot_result = _save_portfolio_plot(
                husband_portfolio,
                wife_portfolio,
                husband,
                wife,
                expenses,
                sim_config,
                output_folder=assets_folder,
                filename="portfolio_projection.png",
                results_mode="fill",
                sim_type="portfolio_sim",
                risk_analysis_mode=None,
                force_num_sims=1,
                calculate_simulated_shortfall_rate=False,
                simulated_shortfall_rate=report_shortfall_rate,
            )

            plot_assets["portfolio_projection"] = {
                "path": plot_result["image_path"],
                "title": "Portfolio Projection",
                "alt": "Portfolio projection over the simulated period",
            }

        except Exception as exc:
            warnings.append(f"Portfolio projection plot could not be generated: {exc}")

    if _get_report_option(report_options, ["portfolio_visuals", "include_subcategories_projection"], False):
        try:
            plot_result = _save_portfolio_plot(
                husband_portfolio,
                wife_portfolio,
                husband,
                wife,
                expenses,
                sim_config,
                output_folder=assets_folder,
                filename="subcategories_projection.png",
                results_mode="sub_categories",
                sim_type="portfolio_sim",
                force_num_sims=1,
                calculate_simulated_shortfall_rate=False,
                simulated_shortfall_rate=report_shortfall_rate,
            )

            plot_assets["subcategories_projection"] = {
                "path": plot_result["image_path"],
                "title": "Portfolio Subcategories",
                "alt": "Portfolio projection by asset subcategory",
            }

        except Exception as exc:
            warnings.append(f"Portfolio subcategories plot could not be generated: {exc}")

    if _get_report_option(report_options, ["income_visuals", "include_normal_income"], False):
        try:
            image_path = _save_income_plot(
                husband_portfolio,
                wife_portfolio,
                husband,
                wife,
                expenses,
                sim_config,
                output_folder=assets_folder,
                filename="income_projection.png",
                results_mode="fill",
                sim_type="income_sim",
                force_num_sims=1,
            )

            plot_assets["income_projection"] = {
                "path": image_path,
                "title": "Income Projection",
                "alt": "Income projection over the simulated period",
            }

        except Exception as exc:
            warnings.append(f"Income projection plot could not be generated: {exc}")

    if _get_report_option(report_options, ["income_visuals", "include_subcategories_income"], False):
        try:
            image_path = _save_income_plot(
                husband_portfolio,
                wife_portfolio,
                husband,
                wife,
                expenses,
                sim_config,
                output_folder=assets_folder,
                filename="income_subcategories.png",
                results_mode="sub_categories",
                sim_type="income_sim",
                force_num_sims=1,
            )

            plot_assets["income_subcategories"] = {
                "path": image_path,
                "title": "Income Source Breakdown",
                "alt": "Income projection broken down by income source",
            }

        except Exception as exc:
            warnings.append(f"Income subcategory plot could not be generated: {exc}")

    if _get_report_option(report_options, ["cashflow_visuals", "include_normal_cashflow"], False):
        try:
            image_path = _save_income_plot(
                husband_portfolio,
                wife_portfolio,
                husband,
                wife,
                expenses,
                sim_config,
                output_folder=assets_folder,
                filename="cashflow_projection.png",
                results_mode="fill",
                sim_type="cashflow_sim",
                force_num_sims=1,
            )

            plot_assets["cashflow_projection"] = {
                "path": image_path,
                "title": "Cash Flow Projection",
                "alt": "Cash Flow projection over the simulated period",
            }

        except Exception as exc:
            warnings.append(f"Cash Flow projection plot could not be generated: {exc}")

    if _get_report_option(report_options, ["cashflow_visuals", "include_subcategories_cashflow"], False):
        try:
            image_path = _save_income_plot(
                husband_portfolio,
                wife_portfolio,
                husband,
                wife,
                expenses,
                sim_config,
                output_folder=assets_folder,
                filename="cashflow_subcategories.png",
                results_mode="sub_categories",
                sim_type="cashflow_sim",
                force_num_sims=1,
            )

            plot_assets["cashflow_subcategories"] = {
                "path": image_path,
                "title": "Cash Flow Breakdown",
                "alt": "Cash Flow projection broken down by source",
            }

        except Exception as exc:
            warnings.append(f"Cash Flow subcategory plot could not be generated: {exc}")

    flow_years = p["years"]

    if p["summary_results"].get("terminal_year", -1) >= 0 and flow_years > 0:
        flow_years -= 1

    flow_end = flow_years + 1

    if _get_report_option(report_options, ['operating_balance_visuals', 'include_cumulative_operating_balance'], True):
        try:
            image_path = save_cumulative_operating_balance_report_plot(
                output_folder=assets_folder,
                filename="cumulative_operating_balance.png",
                years_to_simulate=flow_years,
                net_profit=p["net_profit"][:flow_end],
                funding_gap=p["summary_results"]["funding_gap"][:flow_end],
                husband=husband,
                wife=wife,
                sim_config=sim_config,
            )

            plot_assets["cumulative_operating_balance"] = {
                "path": image_path,
                "title": "Cumulative Operating Balance",
                "alt": "Cumulative operating balance over the simulated period",
            }

        except Exception as exc:
            warnings.append(f"Cumulative operating balance plot could not be generated: {exc}")

    return plot_assets, report_shortfall_rate


def _fmt_assumption_currency(value):
    if value is None:
        return "N/A"

    amount = _as_float(value)

    if amount < 0:
        return f"-${abs(amount):,.0f}"

    return f"${amount:,.0f}"


def _fmt_assumption_sex(value):
    if value is None:
        return "N/A"

    return value.capitalize()


def _fmt_assumption_percent(value):
    if value is None:
        return "N/A"

    return f"{float(value):g}%"


def _fmt_assumption_number(value):
    if value is None:
        return "N/A"

    try:
        return f"{int(value):,}"
    except (TypeError, ValueError):
        return str(value)


def build_summary_report_data_from_pipeline(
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

    # Use the same gross household income calculation as the Income plot.
    income = build_income_plot_breakdown(results, len(results["year"]))
    results["gross_household_income"] = sum(income.values())

    report_options = dict(getattr(sim_config, "report_options", {}) or {})

    # Automatic withdrawals replace household expenses during retirement.
    # Suppress the operating balance plot without changing saved report preferences.
    if not sim_config.always_use_expense_mode:
        report_options["operating_balance_visuals"] = {"include_cumulative_operating_balance": False}

    generated_timestamp = datetime.now()

    visible_report_id = generated_timestamp.strftime("%Y-%m-%d %H:%M:%S")

    warnings = _build_report_warnings(report_options)

    plot_assets, report_shortfall_rate = _build_report_plot_assets(
        p=p,
        report_options=report_options,
        report_id=visible_report_id,
        husband_portfolio=husband_portfolio,
        wife_portfolio=wife_portfolio,
        husband=husband,
        wife=wife,
        expenses=expenses,
        sim_config=sim_config,
        warnings=warnings,
    )

    return SummaryReportData(
        report_options=report_options,
        report_metadata={
            "Report Title": "WARPSimLab Executive Summary Report",
            "Generated Timestamp": visible_report_id,
            "Report ID": visible_report_id,
            "Report Type": "summary_report",
            "Output Format": report_options.get("output_format", "HTML"),
            "Projection Period": _build_projection_period_label(results),
            "Report Basis": _build_report_basis_label(sim_config),
        },
        simulation_snapshot=_build_simulation_snapshot(sim_config, results),
        results_summary={
            "portfolio_milestones": _build_portfolio_milestones(results, husband, wife, sim_config),
            "income_milestones": _build_income_milestones(results, husband, wife, sim_config),
            "simulation_totals": _build_simulation_totals(results, simulated_shortfall_rate=report_shortfall_rate),
        },
        assumptions_summary=_build_assumptions_summary(husband, wife, husband_portfolio, wife_portfolio, expenses, sim_config, report_options),
        monte_carlo_summary=None,
        historical_windows_summary=None,
        plot_assets=plot_assets,
        warnings=warnings,
    )


def run_sim_summary_report(
    husband_portfolio,
    wife_portfolio,
    husband,
    wife,
    expenses,
    sim_config,
):
    report_data = build_summary_report_data_from_pipeline(
        husband_portfolio,
        wife_portfolio,
        husband,
        wife,
        expenses,
        sim_config,
    )

    return generate_summary_report(report_data)