# run_sim_risk_reports.py

from dataclasses import replace

import os
from datetime import datetime

import numpy as np

from src.warpsimlab.reports.report_data import RiskReportData
from src.warpsimlab.reports.risk_report import generate_risk_report
from src.warpsimlab.reports.report_plot_helpers import (
    save_portfolio_projection_report_plot,
    save_historical_window_highlight_report_plot,
)
from .engines.statsCollector import compute_depletion_statistics, first_depletion_indices


def _run_risk_pipeline(
    husband_portfolio,
    wife_portfolio,
    husband,
    wife,
    expenses,
    sim_config,
    *,
    risk_analysis_mode):
    from .simulation import run_pipeline


    sim_config = replace(sim_config, results_mode="risk_analysis", sim_type="portfolio_sim")

    if risk_analysis_mode is not None:
        sim_config = replace(sim_config, risk_analysis_mode=risk_analysis_mode)

    # Risk reports measure depletion of liquid/investment portfolio assets.
    # Real estate is excluded by default to match Monte Carlo and Historical Window plots.
    sim_config = replace(sim_config, include_realestate=False)

    # Retain standard depletion statistics without annotating the risk report plot.
    sim_config = replace(sim_config, show_simulated_shortfall_rate=False, calculate_simulated_shortfall_rate=True)

    result, run_context = run_pipeline(
        husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config,
        return_run_context=True, balances_only=True)

    return _build_and_generate_risk_report(result, sim_config, husband, wife, risk_analysis_mode=risk_analysis_mode, run_context=run_context)


def _safe_report_method(risk_analysis_mode):
    if risk_analysis_mode == "historical_windows":
        return "Historical Windows"

    if risk_analysis_mode == "monte_carlo":
        return "Monte Carlo"

    return str(risk_analysis_mode)


def _build_report_metadata(sim_config, method, years):
    start_year = int(getattr(sim_config, "start_year", 0))
    years = int(years)
    end_year = start_year + years

    now = datetime.now()
    timestamp = now.isoformat(timespec="seconds")
    report_id = now.strftime("%Y-%m-%d_%H_%M_%S")

    return {
        "Report Title": f"{method} Risk Report",
        "Generated Timestamp": timestamp,
        "Projection Period": f"{start_year}-{end_year}",
        "Report Basis": (
            "Real Dollars (Inflation Adjusted)"
            if getattr(sim_config, "inflation_mode", None) == "real"
            else "Raw Dollars (Future Nominal Values)"
        ),
        "Report ID": report_id,
    }


def _build_simulation_snapshot(sim_config, method, scenario_count, years, run_context=None):
    snapshot = {
        "Analysis Method": method,
        "Scenario Count": scenario_count,
        "Start Year": getattr(sim_config, "start_year", None),
        "Years Simulated": int(years),
        "Configured Years": getattr(sim_config, "years_to_simulate", None),
        "Plot Mode": getattr(sim_config, "inflation_mode", None),
        "Monte Carlo Mode": getattr(sim_config, "risk_analysis_mode", None),
        "Historical Asset Returns File": getattr(sim_config, "historical_asset_returns_file", None),
        "Historical Inflation File": getattr(sim_config, "historical_inflation_file", None),
        "Historical Window Mode": getattr(sim_config, "historical_window_mode", None),
    }

    if method == "Monte Carlo":
        snapshot["Sampling Method"] = "Monte Carlo"
        snapshot["Correlated Returns"] = bool(getattr(sim_config, "use_correlated_returns", True))
        snapshot["Sequence Risk"] = bool(getattr(sim_config, "sequence_risk_enabled", False))
        snapshot["Random Seed"] = getattr(run_context, "mc_seed", None)

        if snapshot["Sequence Risk"]:
            snapshot["Sequence Risk Timing"] = getattr(sim_config, "sequence_risk_timing", None)
            snapshot["Sequence Risk Length"] = getattr(sim_config, "sequence_risk_length", None)
            snapshot["Sequence Risk Depth"] = getattr(sim_config, "sequence_risk_depth", None)

    return snapshot


def _historical_market_statistics(context, return_years):
    """Count each annual observation once, including only years reached by a selected path."""
    if context is None or return_years <= 0:
        return {}

    used = np.zeros(len(context.hist_years), dtype=bool)
    for start in context.hist_window_start_indices:
        used[start:start + return_years] = True

    years = context.hist_years[used]
    if years.size == 0:
        return {}

    series = {
        "Stocks": context.hist_eq,
        "Bonds": context.hist_bd,
        "Cash": context.hist_cs,
        "Inflation": context.hist_inflation,
    }
    rows = {}
    for label, values in series.items():
        rates = values[used]
        deviation = None
        if rates.size > 1:
            deviation = float(np.std(rates, ddof=1))

        geometric = None
        if np.all(rates > -1.0):
            geometric = float(np.expm1(np.mean(np.log1p(rates))))
        elif np.min(rates) == -1.0:
            geometric = -1.0

        rows[label] = (float(np.mean(rates)), geometric, deviation)

    return {
        "First Year": int(years[0]),
        "Last Year": int(years[-1]),
        "Observations": int(years.size),
        "Rows": rows,
    }


def _projection_details(config, husband, wife, horizon):
    """Keep the final estate snapshot in the table without counting it as a market year."""
    people = {"Your Age": husband}
    if config.second_person_enabled:
        people["Spouse Age"] = wife

    ages = {}
    terminal = True
    for label, person in people.items():
        death = person.modeled_death_age
        if death is None or person.age + horizon < death:
            terminal = False
        ages[label] = []
        for offset in range(horizon + 1):
            age = person.age + offset
            if death is not None and age > death:
                age = ""
            ages[label].append(age)

    return_years = horizon
    if terminal and horizon > 0:
        return_years -= 1
    return ages, return_years


def _build_failure_statistics(stats):
    """Map shared depletion statistics to the existing report and CSV fields."""
    median_year = stats["median_depletion_year"]

    return {
        "Scenario Count": stats["scenario_count"],
        "Portfolio Survived Count": stats["survived_count"],
        "Portfolio Depleted Count": stats["depleted_count"],
        "Portfolio Survival Rate": stats["survival_percent"],
        "Simulated Shortfall Rate": stats["depletion_percent"],
        "Earliest Portfolio Depletion Year": stats["earliest_depletion_year"],
        "Median Portfolio Depletion Year": int(median_year) if median_year is not None else None,
        "Latest Portfolio Depletion Year": stats["latest_depletion_year"],
    }


def _build_percentile_table(total_assets, years):
    total_assets = np.asarray(total_assets, dtype=float)
    years = np.asarray(years)

    percentile_values = {
        "10th Percentile": np.percentile(total_assets, 10, axis=0),
        "25th Percentile": np.percentile(total_assets, 25, axis=0),
        "Median": np.percentile(total_assets, 50, axis=0),
        "75th Percentile": np.percentile(total_assets, 75, axis=0),
        "90th Percentile": np.percentile(total_assets, 90, axis=0),
    }

    rows = []

    for index, year in enumerate(years):
        row = {"Year": int(year)}

        for label, values in percentile_values.items():
            row[label] = float(values[index])

        rows.append(row)

    return rows


def _build_historical_insights(core, total_assets, window_ends=None):
    start_years = np.asarray(core.get("historical_window_start_year", []))
    end_years = window_ends
    if end_years is None:
        end_years = np.asarray(core.get("historical_window_end_year", []))

    if len(start_years) == 0:
        return {}

    total_assets = np.asarray(total_assets, dtype=float)
    ending_values = np.asarray(total_assets[:, -1], dtype=float)

    valid_indices = np.where(start_years >= 0)[0]

    rows = []
    depletion_indices = first_depletion_indices(total_assets)

    for index in valid_indices:
        depleted = depletion_indices[index] < total_assets.shape[1]

        rows.append({
            "Index": int(index),
            "Depletion Offset": int(depletion_indices[index]) if depleted else None,
            "Retirement Start Year": int(start_years[index]),
            "Historical Window End Year": int(end_years[index]),
            "Ending Portfolio": float(ending_values[index]),
            "Result": "Portfolio Depleted" if depleted else "Portfolio Sustained",
        })


    def best_sort_key(row):
        index = row["Index"]
        path = np.asarray(total_assets[index], dtype=float)

        depletion_index = depletion_indices[index]
        path_total = float(np.sum(path))

        return row["Ending Portfolio"], depletion_index, path_total

    def worst_sort_key(row):
        index = row["Index"]
        path = np.asarray(total_assets[index], dtype=float)

        depletion_index = depletion_indices[index]
        path_total = float(np.sum(path))

        return depletion_index, path_total, row["Ending Portfolio"]

    sorted_best = sorted(rows, key=best_sort_key, reverse=True)
    sorted_worst = sorted(rows, key=worst_sort_key)

    best = sorted_best[:5]
    worst = sorted_worst[:5]

    return {
        "Best Retirement Years": best,
        "Worst Retirement Years": worst,
        "Best Indices": [row["Index"] for row in best],
        "Worst Indices": [row["Index"] for row in worst],
    }


def _get_report_output_folder():
    return os.path.join(os.path.expanduser("~"), "Desktop", "WARPSimLab", "Reports")


def _safe_report_id(report_id):
    return "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in str(report_id))


def _build_risk_plot_assets(
    pipeline_result,
    report_metadata,
    sim_config,
    husband,
    wife,
    warnings,
    historical_insights=None,
):
    output_folder = _get_report_output_folder()
    safe_report_id = _safe_report_id(report_metadata.get("Report ID", "risk_report"))
    assets_folder = os.path.join(output_folder, f"risk_report_{safe_report_id}_assets")

    plot_assets = {}

    try:
        image_path = save_portfolio_projection_report_plot(
            output_folder=assets_folder,
            filename="portfolio_range_projection.png",
            years_list=pipeline_result["years_list"],
            portfolio_plot_data=pipeline_result["portfolio_plot_data"],
            sim_config=sim_config,
            husband=husband,
            wife=wife,
            summary_results=None,
        )

        plot_assets["portfolio_range_projection"] = {
            "path": image_path,
            "title": "Portfolio Range Projection",
            "alt": "Portfolio range projection across analyzed scenarios",
        }

    except Exception as exc:
        warnings.append(f"Portfolio range projection plot could not be generated: {exc}")

    if getattr(sim_config, "risk_analysis_mode", None) == "historical_windows" and historical_insights:
        try:
            core = pipeline_result["core"]

            image_path = save_historical_window_highlight_report_plot(
                output_folder=assets_folder,
                filename="historical_window_highlights.png",
                years_list=pipeline_result["years_list"],
                total_assets=core["total_assets"],
                start_years=core.get("historical_window_start_year", []),
                best_indices=historical_insights.get("Best Indices", []),
                worst_indices=historical_insights.get("Worst Indices", []),
                inflation_mode=getattr(sim_config, "inflation_mode", "real"),
            )

            plot_assets["historical_window_highlights"] = {
                "path": image_path,
                "title": "Historical Window Insights",
                "alt": "Historical portfolio paths with strongest and weakest historical windows highlighted",
            }

        except Exception as exc:
            warnings.append(f"Historical Window insight plot could not be generated: {exc}")

    return plot_assets


def _build_and_generate_risk_report(pipeline_result, sim_config, husband, wife, *, risk_analysis_mode, run_context=None):
    core = pipeline_result["core"]

    total_assets = np.asarray(core["total_assets"], dtype=float)
    years = np.asarray(core["year"][0])
    effective_years = len(years) - 1

    ages, return_years = _projection_details(sim_config, husband, wife, effective_years)
    method = _safe_report_method(risk_analysis_mode)
    scenario_count = int(total_assets.shape[0])
    ending_values = total_assets[:, -1]

    # The pipeline supplies the standard depletion calculation.
    # The dedicated Monte Carlo report also evaluates all requested paths.
    standard_stats = pipeline_result["depletion_statistics"]
    report_stats = standard_stats

    if method == "Monte Carlo" and scenario_count != standard_stats["scenario_count"]:
        report_stats = compute_depletion_statistics(total_assets, years)

    failure_statistics = _build_failure_statistics(report_stats)

    analysis_summary = {
        "Analysis Method": method,
        "Scenario Count": scenario_count,
        "Years Simulated": return_years,
        "Simulated Shortfall Rate": failure_statistics.get("Simulated Shortfall Rate"),
        "Worst Ending Portfolio": float(np.min(ending_values)),
        "10th Percentile Ending Portfolio": float(np.percentile(ending_values, 10)),
        "Median Ending Portfolio": float(np.median(ending_values)),
        "90th Percentile Ending Portfolio": float(np.percentile(ending_values, 90)),
        "Best Ending Portfolio": float(np.max(ending_values)),
    }


    if method == "Monte Carlo" and scenario_count != standard_stats["scenario_count"]:
        analysis_summary["Standard Simulation Count"] = standard_stats["scenario_count"]
        analysis_summary["Standard Portfolio Depletion Rate"] = standard_stats["depletion_percent"]


    if method == "Historical Windows":
        start_years = np.asarray(core.get("historical_window_start_year", []), dtype=int)
        valid_start_years = start_years[start_years >= 0]

        analysis_summary["Historical Window Count"] = scenario_count

        if len(valid_start_years) > 0:
            analysis_summary["Earliest Simulation Start Year"] = int(np.min(valid_start_years))
            analysis_summary["Latest Simulation Start Year"] = int(np.max(valid_start_years))

    historical_insights = {}

    if method == "Historical Windows":
        window_ends = None
        if run_context is not None and return_years > 0:
            end_indices = run_context.hist_window_start_indices + return_years - 1
            window_ends = run_context.hist_years[end_indices]
        elif return_years == 0:
            window_ends = start_years - 1

        historical_insights = _build_historical_insights(core, total_assets, window_ends)
        historical_insights["Market Statistics"] = _historical_market_statistics(run_context, return_years)

        best_years = historical_insights.get("Best Retirement Years", [])
        worst_years = historical_insights.get("Worst Retirement Years", [])

        if best_years:
            analysis_summary["Best Historical Retirement Start Year"] = best_years[0]["Retirement Start Year"]

        if worst_years:
            analysis_summary["Worst Historical Retirement Start Year"] = worst_years[0]["Retirement Start Year"]

    report_options = getattr(sim_config, "report_options", {})

    if method == "Historical Windows":
        report_options = report_options.get("historical_window_risk", report_options)
    elif method == "Monte Carlo":
        report_options = report_options.get("monte_carlo_risk", report_options)

    warnings = []
    report_metadata = _build_report_metadata(sim_config, method, effective_years)

    plot_assets = _build_risk_plot_assets(
        pipeline_result=pipeline_result,
        report_metadata=report_metadata,
        sim_config=sim_config,
        husband=husband,
        wife=wife,
        warnings=warnings,
        historical_insights=historical_insights,
    )

    snapshot = _build_simulation_snapshot(sim_config, method, scenario_count, return_years, run_context)
    snapshot["Ages"] = ages
    snapshot["Return Years"] = return_years
    snapshot["Final Death Snapshot"] = return_years < effective_years
    snapshot["Adjustments"] = sim_config.market_period_selection["adjustments"].copy()
    snapshot["Adjustments"]["inflation"] += sim_config.inflation_delta * 100.0
    if method == "Monte Carlo" and run_context is not None:
        snapshot["Market Statistics"] = sim_config.market_period_selection["statistics"]
        snapshot["Inflation Rate"] = run_context.constant_inflation_rate

    report_data = RiskReportData(
        report_options=report_options,
        report_metadata=report_metadata,
        simulation_snapshot=snapshot,
        analysis_summary=analysis_summary,
        historical_insights=historical_insights,
        percentile_table=_build_percentile_table(total_assets, years),
        failure_statistics=failure_statistics,
        plot_assets=plot_assets,
        warnings=warnings,
    )

    return generate_risk_report(report_data)


def run_sim_historical_window_risk_report(
    husband_portfolio,
    wife_portfolio,
    husband,
    wife,
    expenses,
    sim_config,
):
    return _run_risk_pipeline(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config, risk_analysis_mode='historical_windows')


def run_sim_monte_carlo_risk_report(
    husband_portfolio,
    wife_portfolio,
    husband,
    wife,
    expenses,
    sim_config,
):
    return _run_risk_pipeline(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config, risk_analysis_mode='monte_carlo')