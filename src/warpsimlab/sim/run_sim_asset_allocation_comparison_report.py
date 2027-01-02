# run_sim_asset_allocation_comparison_report.py

from dataclasses import replace

import os
from datetime import datetime
from copy import deepcopy
import numpy as np

from .simulation import run_pipeline, build_comparison_mc_config
from .engines import diagnosticEngine

from src.warpsimlab.reports.report_data import AssetAllocationComparisonReportData
from src.warpsimlab.reports.asset_allocation_comparison_report import (
    format_current_plot, format_alternative_plot, generate_asset_allocation_comparison_report,
)
from src.warpsimlab.reports.report_common import get_report_output_folder, safe_report_id
from src.warpsimlab.reports.report_plot_helpers import save_portfolio_projection_report_plot

from .engines.portfolioEngine import compute_portfolio_asset_values, apply_household_allocation


def _build_report_metadata(sim_config, years):
    start_year = int(getattr(sim_config, "start_year", 0))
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
        "Report Title": "Asset Allocation Comparison Report",
        "Sequence Risk Note": sequence_risk_note,
        "Generated Timestamp": now.isoformat(timespec="seconds"),
        "Projection Period": f"{start_year}-{end_year}",
        "Report Basis": (
            "Real Dollars (Inflation Adjusted)"
            if getattr(sim_config, "inflation_mode", None) == "real"
            else "Raw Dollars (Future Nominal Values)"
        ),
        "Market Statistics": sim_config.market_period_selection["statistics"],
        "Market Adjustments": sim_config.market_period_selection["adjustments"],
        "Inflation Delta": sim_config.inflation_delta,
        "Annual Rebalancing": sim_config.rebalance_every_year,
        "Fund Expenses Enabled": sim_config.use_fund_expenses,
        "Fund Expense Rate": sim_config.fund_expense,
        "Spending Mode": "Expense Mode" if sim_config.always_use_expense_mode else "Withdrawal Mode",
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


def _current_household_allocation(portfolios):
    equity, bonds, cash = compute_portfolio_asset_values(portfolios)
    total = equity + bonds + cash

    if total <= 0.0:
        return {"equity": 0.0, "bonds": 0.0, "cash": 1.0}

    return {"equity": equity / total, "bonds": bonds / total, "cash": cash / total}


def _plot_targets(current):
    return {"current": current, "minus_20": max(0.0, current - 20.0), "plus_20": min(100.0, current + 20.0)}


def _add_target(targets, equity, highlight_only):
    for existing in targets:
        if abs(equity - existing) < 1e-9:
            return

    targets[equity] = highlight_only


def _derive_allocation(equity_ratio, current_allocation):
    equity_ratio = float(equity_ratio)
    non_equity_ratio = 1.0 - equity_ratio

    current_bonds = float(current_allocation["bonds"])
    current_cash = float(current_allocation["cash"])
    current_non_equity = current_bonds + current_cash

    if current_non_equity <= 1e-12:
        if non_equity_ratio <= 1e-12:
            return {
                "equity": equity_ratio,
                "bonds": 0.0,
                "cash": 0.0,
            }

        raise ValueError(
            "Asset Allocation Comparison cannot derive bond and cash allocations because "
            "the current portfolio contains no bonds or cash."
        )

    bond_share = current_bonds / current_non_equity
    cash_share = current_cash / current_non_equity

    return {
        "equity": equity_ratio,
        "bonds": non_equity_ratio * bond_share,
        "cash": non_equity_ratio * cash_share,
    }


def _build_case_result(allocation, deterministic_result, mc_result, *, is_current_allocation, highlight_only):
    deterministic_assets = deterministic_result["core"]["total_assets"]
    mc_assets = mc_result["core"]["total_assets"]

    return {
        "equity_percentage": 100.0 * allocation["equity"],
        "bond_percentage": 100.0 * allocation["bonds"],
        "cash_percentage": 100.0 * allocation["cash"],
        "is_current_allocation": is_current_allocation,
        "highlight_only": highlight_only,
        "deterministic_ending_portfolio": float(deterministic_assets[0, -1]),
        "depletion": mc_result["depletion_statistics"],
        "ending_portfolio": _distribution(mc_assets[:, -1]),
        "portfolio_plot_data": mc_result["portfolio_plot_data"],
    }


def _find_plot_cases(cases, current_equity_percentage, sim_config=None):
    plot_cases = {}

    for key, target in _plot_targets(current_equity_percentage).items():
        for case in cases:
            if abs(case["equity_percentage"] - target) < 1e-9:
                plot_cases[key] = case
                break
        else:
            diagnosticEngine.raise_internal_error("Missing asset allocation plot case.", sim_config,
                context={"case_key": key, "target_percentage": target})

    return plot_cases


def _build_shared_plot_limits(plot_cases, sim_config=None):
    x_min = None
    x_max = None
    y_max = 0.0

    for case in plot_cases.values():
        plot_data = case["portfolio_plot_data"]
        years = np.asarray(plot_data.years, dtype=float)

        if years.size == 0:
            diagnosticEngine.raise_internal_error("Asset-allocation plot data contains no years.", sim_config,
                                                  context={"case_equity_percentage": case.get("equity_percentage")})

        case_x_min = float(np.min(years))
        case_x_max = float(np.max(years))

        x_min = case_x_min if x_min is None else min(x_min, case_x_min)
        x_max = case_x_max if x_max is None else max(x_max, case_x_max)

        pct99 = np.asarray(plot_data.percentiles["pct99"], dtype=float)

        if pct99.size == 0:
            diagnosticEngine.raise_internal_error("Asset-allocation plot data contains no 99th percentile values.", sim_config,
                                                  context={"case_equity_percentage": case.get("equity_percentage")})

        y_max = max(y_max, float(np.max(pct99)))

    # Leave modest visual space above the outer probability band.
    if y_max > 0.0:
        y_max *= 1.05
    else:
        y_max = 1.0

    return {
        "x_min": x_min,
        "x_max": x_max,
        "y_min": 0.0,
        "y_max": y_max,
    }


def _generate_allocation_plots(
    cases,
    current_equity_percentage,
    sim_config,
    husband,
    wife,
    report_id,
):
    plot_cases = _find_plot_cases(cases, current_equity_percentage, sim_config)
    shared_limits = _build_shared_plot_limits(plot_cases, sim_config)

    output_folder = get_report_output_folder()
    safe_id = safe_report_id(report_id)
    assets_folder = os.path.join(output_folder, f"asset_allocation_comparison_{safe_id}_assets")

    plot_assets = {}

    filenames = {
        "current": "monte_carlo_current.png",
        "minus_20": "monte_carlo_minus_20.png",
        "plus_20": "monte_carlo_plus_20.png",
    }

    for key in ("current", "minus_20", "plus_20"):
        case = plot_cases[key]
        if key != "current" and case is plot_cases["current"]:
            continue

        plot_data = case["portfolio_plot_data"]

        image_path = save_portfolio_projection_report_plot(
            output_folder=assets_folder,
            filename=filenames[key],
            years_list=plot_data.years,
            portfolio_plot_data=plot_data,
            sim_config=build_comparison_mc_config(sim_config, case["is_current_allocation"]),
            husband=husband,
            wife=wife,
            x_min=shared_limits["x_min"],
            x_max=shared_limits["x_max"],
            y_min=shared_limits["y_min"],
            y_max=shared_limits["y_max"],
            format_axes=format_current_plot if key == "current" else format_alternative_plot,
        )

        plot_assets[key] = {
            "path": image_path,
            "equity_percentage": case["equity_percentage"],
        }

    return plot_assets


def run_sim_asset_allocation_comparison_report(
    husband_portfolio,
    wife_portfolio,
    husband,
    wife,
    expenses,
    sim_config,
):
    report_options = sim_config.report_options or {}

    portfolios = {"husband": husband_portfolio}
    if sim_config.second_person_enabled and wife_portfolio is not None:
        portfolios["wife"] = wife_portfolio

    # The GUI has already applied the selected starting allocation.
    current_allocation = _current_household_allocation(portfolios)
    current_equity_percentage = 100.0 * current_allocation["equity"]

    # Add table cases first. Extra plot targets should not create extra table rows.
    targets = {current_equity_percentage: False}

    for value in report_options.get("equity_percentages", []):
        _add_target(targets, float(value), highlight_only=False)

    for equity in _plot_targets(current_equity_percentage).values():
        _add_target(targets, equity, highlight_only=True)

    # Portfolio copies contain the desired starting allocations for each account.
    deterministic_config = replace(sim_config, sim_type="portfolio_sim", results_mode="fill",
        sim_initial_allocation_mode="original-allocation", include_realestate=False,
        show_simulated_shortfall_rate=False, calculate_simulated_shortfall_rate=False,
        overlay_tax_impacts=False, overlay_fund_expense_impacts=False)

    cases = []
    effective_years = None

    for equity, highlight_only in targets.items():
        case_portfolios = deepcopy(portfolios)
        is_current = equity == current_equity_percentage
        allocation = current_allocation

        # Preserve the actual household portfolio for the baseline.
        # Apply alternative allocations using the Scenario Explorer methodology.
        if not is_current:
            allocation = _derive_allocation(equity / 100.0, current_allocation)
            apply_household_allocation(case_portfolios, equity, 100.0 * allocation["bonds"])

        case_husband = case_portfolios["husband"]
        case_wife = case_portfolios.get("wife")

        deterministic_result = run_pipeline(case_husband, case_wife, husband, wife, expenses,
            deterministic_config, force_num_sims=1, balances_only=True, build_plot_data=False)

        mc_config = build_comparison_mc_config(deterministic_config, is_current)

        mc_result = run_pipeline(case_husband, case_wife, husband, wife, expenses,
            mc_config, depletion_num_sims=mc_config.num_sims, balances_only=True)

        if is_current:
            effective_years = deterministic_result["years"]

        cases.append(_build_case_result(allocation, deterministic_result, mc_result,
            is_current_allocation=is_current, highlight_only=highlight_only))

    report_metadata = _build_report_metadata(sim_config, effective_years)

    plot_assets = _generate_allocation_plots(
        cases=cases,
        current_equity_percentage=current_equity_percentage,
        sim_config=deterministic_config,
        husband=husband,
        wife=wife,
        report_id=report_metadata["Report ID"],
    )

    cases.sort(key=lambda case: (case["equity_percentage"], 1 if case["is_current_allocation"] else 0))

    report_current_allocation = {
        "equity_percentage": 100.0 * current_allocation["equity"],
        "bond_percentage": 100.0 * current_allocation["bonds"],
        "cash_percentage": 100.0 * current_allocation["cash"],
    }

    report_data = AssetAllocationComparisonReportData(
        report_options=report_options,
        report_metadata=report_metadata,
        current_allocation=report_current_allocation,
        comparison_cases=cases,
        plot_assets=plot_assets,
        warnings=[],
    )

    return generate_asset_allocation_comparison_report(report_data)

