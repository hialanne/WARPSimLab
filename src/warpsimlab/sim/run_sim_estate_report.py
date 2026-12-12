# run_sim_estate_report.py

from dataclasses import replace
from datetime import datetime

from .simulation import run_pipeline


def build_estate_report_data_from_pipeline(
    husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config
):
    sim_config = replace(
        sim_config, results_mode="fill", calculate_simulated_shortfall_rate=False,
        overlay_tax_impacts=False, overlay_fund_expense_impacts=False
    )

    p = run_pipeline(
        husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config,
        force_num_sims=1
    )

    results = p["summary_results"]

    end_index = results["effective_end_index"]
    end_year = int(results["year"][end_index])
    terminal_year = results["terminal_year"]

    pre_tax_assets = float(results["pre_tax_assets"][end_index])
    post_tax_assets = float(results["post_tax_assets"][end_index])
    roth_assets = float(results["roth_assets"][end_index])
    hsa_assets = float(results["hsa_assets"][end_index])
    total_assets = float(results["total_assets"][end_index])

    real_estate = None
    portfolio_value = total_assets

    if sim_config.include_realestate:
        real_estate = float(results["real_estate"][end_index])
        portfolio_value -= real_estate

    if terminal_year == end_year:
        end_condition = "Final modeled death"
    else:
        end_condition = "End of projection"

    if sim_config.inflation_mode == "real":
        report_basis = "Real Dollars (Inflation Adjusted)"
    else:
        report_basis = "Raw Dollars (Future Nominal Values)"

    lifetime_financial_summary = _build_lifetime_financial_summary(results, portfolio_value, real_estate)
    generated_timestamp = datetime.now()
    visible_report_id = generated_timestamp.strftime("%Y-%m-%d %H:%M:%S")

    return {
        "report_options": sim_config.report_options,
        "report_metadata": {
            "Report Title": "WARPSimLab Estate Report",
            "Generated Timestamp": visible_report_id,
            "Report ID": visible_report_id,
            "Report Type": "estate_report",
            "Projection Start Year": sim_config.start_year,
            "Projection End Year": end_year,
            "End Condition": end_condition,
            "Report Basis": report_basis,
            "Projection Period": f"{sim_config.start_year} - {end_year}",
        },
        "estate_summary": {
            "Pre-Tax Assets": pre_tax_assets,
            "Post-Tax Assets": post_tax_assets,
            "Roth Assets": roth_assets,
            "HSA Assets": hsa_assets,
            "Portfolio Value": portfolio_value,
            "Real Estate Included": sim_config.include_realestate,
            "Real Estate": real_estate,
            "Total Assets": total_assets,
        },
        "lifetime_financial_summary": lifetime_financial_summary,
    }


def _build_lifetime_financial_summary(results, portfolio_value, real_estate):
    initial_portfolio = float(
        results["pre_tax_assets"][0] + results["post_tax_assets"][0] +
        results["roth_assets"][0] + results["hsa_assets"][0]
    )

    lifetime_expenses = float(sum(results["expenses"]))

    # Lifetime taxes
    federal_income_tax = float(
        sum(results["federal_ordinary_tax"]) + sum(results["federal_qualified_dividend_tax"])
    )
    state_income_tax = float(sum(results["state_income_tax"]))
    payroll_tax = float(sum(results["payroll_tax"]))
    total_taxes = float(sum(results["taxes"]))

    # Retirement account activity
    required_rmds = float(sum(results["rmd_husband"]) + sum(results["rmd_wife"]))
    taxable_rmds = float(sum(results["taxable_rmd_husband"]) + sum(results["taxable_rmd_wife"]))
    qualified_charitable_distributions = float(sum(results["qcd_husband"]) + sum(results["qcd_wife"]))
    roth_conversions = float(sum(results["roth_conversions"]))
    roth_withdrawals = float(sum(results["roth_withdrawals"]))

    # Medicare costs
    medicare_cost = float(sum(results["medicare_cost"]))
    irmaa = float(sum(results["irmaa"]))
    total_medicare_cost = medicare_cost + irmaa

    return {
        "Portfolio and Spending": {
            "Initial Portfolio Value": initial_portfolio,
            "Modeled Household Expenses": lifetime_expenses,
            "Ending Portfolio Value": portfolio_value,
            "Ending Real Estate": real_estate,
        },
        "Lifetime Taxes": {
            "Federal Income Tax": federal_income_tax,
            "State Income Tax": state_income_tax,
            "Payroll Tax": payroll_tax,
            "Total Taxes": total_taxes,
        },
        "Retirement Account Activity": {
            "Required Minimum Distributions": required_rmds,
            "Taxable RMDs": taxable_rmds,
            "Roth Conversions": roth_conversions,
            "Roth Withdrawals": roth_withdrawals,
            "Qualified Charitable Distributions": qualified_charitable_distributions,
        },
        "Medicare Costs": {
            "Medicare Costs excluding IRMAA": medicare_cost,
            "IRMAA Surcharges": irmaa,
            "Total Medicare Costs": total_medicare_cost,
        },
    }


def run_sim_estate_report(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config):
    from src.warpsimlab.reports.estate_report import generate_estate_report

    report_data = build_estate_report_data_from_pipeline(
        husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config
    )

    return generate_estate_report(report_data)