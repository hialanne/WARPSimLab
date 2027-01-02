# run_sim_spending_comparison_report.py

from dataclasses import replace

from datetime import datetime

import numpy as np

from .simulation import run_pipeline, build_comparison_mc_config
from src.warpsimlab.reports.report_data import SpendingComparisonReportData
from src.warpsimlab.reports.spending_comparison_report import generate_spending_comparison_report


def _build_report_metadata(sim_config, years):
    start_year = int(getattr(sim_config, "start_year", 0))

    if years is None:
        years = int(getattr(sim_config, "years_to_simulate", 0))
    else:
        years = int(years)

    end_year = start_year + years
    now = datetime.now()

    sequence_risk_note = ""
    if sim_config.sequence_risk_enabled and sim_config.sequence_risk_timing != "None":
        sequence_risk_note = (
            f"Sequence Risk: {sim_config.sequence_risk_timing}, "
            f"{sim_config.sequence_risk_depth.lower()} severity, "
            f"{sim_config.sequence_risk_length.lower()} duration. "
            "The downturn applies to both the ending portfolio projection and Monte Carlo simulations."
        )

    return {
        "Report Title": "Spending Comparison Report",
        "Sequence Risk Note": sequence_risk_note,
        "Generated Timestamp": now.isoformat(timespec="seconds"),
        "Projection Period": f"{start_year}-{end_year}",
        "Report Basis": (
            "Real Dollars (Inflation Adjusted)"
            if getattr(sim_config, "inflation_mode", None) == "real"
            else "Raw Dollars (Future Nominal Values)"
        ),
        "Report ID": now.strftime("%Y-%m-%d_%H_%M_%S"),
    }


def _distribution(values):
    values = np.asarray(values, dtype=float)

    if values.size == 0:
        return {
            "minimum": 0.0,
            "10th_percentile": 0.0,
            "25th_percentile": 0.0,
            "median": 0.0,
            "75th_percentile": 0.0,
            "90th_percentile": 0.0,
            "maximum": 0.0,
        }

    return {
        "minimum": float(np.min(values)),
        "10th_percentile": float(np.percentile(values, 10)),
        "25th_percentile": float(np.percentile(values, 25)),
        "median": float(np.median(values)),
        "75th_percentile": float(np.percentile(values, 75)),
        "90th_percentile": float(np.percentile(values, 90)),
        "maximum": float(np.max(values)),
    }




def _build_case_result(spending_percentage, deterministic_pipeline_result, mc_result):
    deterministic_core = deterministic_pipeline_result["core"]

    # ---------------------------------------------------------
    # Deterministic financial quantities
    # ---------------------------------------------------------

    deterministic_total_assets = np.asarray(deterministic_core["total_assets"], dtype=float)
    deterministic_expenses = np.asarray(deterministic_core["expense_amt"], dtype=float)
    deterministic_taxes = np.asarray(deterministic_core["taxes"], dtype=float)
    deterministic_cash_flow_shortfall = np.asarray(deterministic_core["cash_flow_shortfall"], dtype=float)
    deterministic_funding_gap = np.asarray(deterministic_core["funding_gap"], dtype=float)

    deterministic_ending_portfolio = float(deterministic_total_assets[0, -1])
    deterministic_first_year_expenses = float(deterministic_expenses[0, 1]) if deterministic_expenses.shape[1] > 1 else 0.0
    deterministic_lifetime_expenses = float(np.sum(deterministic_expenses[0]))
    deterministic_lifetime_taxes = float(np.sum(deterministic_taxes[0]))
    deterministic_lifetime_cash_flow_shortfall = float(np.sum(deterministic_cash_flow_shortfall[0]))
    deterministic_lifetime_funding_gap = float(np.sum(deterministic_funding_gap[0]))

    # Monte Carlo risk quantities
    mc_total_assets = mc_result["core"]["total_assets"]

    return {
        "spending_percentage": float(spending_percentage),
        "scenario_expense_multiplier": float(spending_percentage) / 100.0,
        "is_current_spending": float(spending_percentage) == 100.0,

        # Deterministic quantities
        "deterministic_ending_portfolio": deterministic_ending_portfolio,
        "deterministic_first_year_expenses": deterministic_first_year_expenses,
        "deterministic_lifetime_expenses": deterministic_lifetime_expenses,
        "deterministic_lifetime_taxes": deterministic_lifetime_taxes,
        "deterministic_lifetime_cash_flow_shortfall": deterministic_lifetime_cash_flow_shortfall,
        "deterministic_lifetime_funding_gap": deterministic_lifetime_funding_gap,

        # Monte Carlo risk quantities
        "depletion": mc_result["depletion_statistics"],
        "ending_portfolio": _distribution(mc_total_assets[:, -1]),
    }


def run_sim_spending_comparison_report(
    husband_portfolio,
    wife_portfolio,
    husband,
    wife,
    expenses,
    sim_config,
):
    report_options = getattr(sim_config, "report_options", {})
    spending_percentages = report_options.get("spending_percentages", [])


    cases = []
    effective_years = None

    # Compare investable portfolios without supplementary simulations or overlays.
    base_config = replace(sim_config, sim_type="portfolio_sim", include_realestate=False,
        show_simulated_shortfall_rate=False, calculate_simulated_shortfall_rate=False,
        overlay_tax_impacts=False, overlay_fund_expense_impacts=False)

    for spending_percentage in spending_percentages:
        deterministic_config = replace(base_config, results_mode="fill",
            scenario_expense_multiplier=float(spending_percentage) / 100.0)

        deterministic_result = run_pipeline(husband_portfolio, wife_portfolio, husband, wife, expenses,
            deterministic_config, force_num_sims=1, build_plot_data=False)

        if effective_years is None:
            effective_years = deterministic_result["years"]

        is_current = float(spending_percentage) == 100.0
        mc_config = build_comparison_mc_config(deterministic_config, is_current)

        mc_result = run_pipeline(husband_portfolio, wife_portfolio, husband, wife, expenses,
            mc_config, depletion_num_sims=mc_config.num_sims, balances_only=True, build_plot_data=False)

        cases.append(_build_case_result(spending_percentage, deterministic_result, mc_result))

    report_data = SpendingComparisonReportData(
        report_options=report_options,
        report_metadata=_build_report_metadata(sim_config, effective_years),
        comparison_cases=cases,
        baseline_percentage=100.0,
        warnings=[],
    )

    return generate_spending_comparison_report(report_data)

