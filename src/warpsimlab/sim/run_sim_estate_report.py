# run_sim_estate_report.py

from dataclasses import replace
from datetime import datetime
import numpy as np
from copy import deepcopy

from .simulation import run_pipeline
from src.warpsimlab.utils.longevity import conditional_survival_curve, resolve_estate_report_horizon
from src.warpsimlab.utils.constants import DEFAULT_SIMULATIONS


def build_estate_report_data_from_pipeline(
    husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config
):
    report_options = sim_config.report_options or {}
    overrides = report_options.get("simulation_overrides", {})

    include_realestate = overrides.get("include_realestate")
    if include_realestate is None:
        include_realestate = sim_config.include_realestate

    inflation_mode = overrides.get("inflation_mode")
    if inflation_mode is None:
        inflation_mode = sim_config.inflation_mode

    longevity_mode = overrides.get("longevity_mode")
    fixed_years = overrides.get("fixed_years_to_simulate", sim_config.years_to_simulate)

    husband = deepcopy(husband)
    wife = deepcopy(wife)

    active_wife = None

    if sim_config.second_person_enabled:
        active_wife = wife

    years, husband_death_age, wife_death_age = resolve_estate_report_horizon(
        husband, active_wife, longevity_mode, fixed_years, sim_config.years_to_simulate
    )

    husband.modeled_death_age = husband_death_age

    if active_wife is not None:
        wife.modeled_death_age = wife_death_age

    sim_config = replace(
        sim_config, results_mode="fill", calculate_simulated_shortfall_rate=False,
        overlay_tax_impacts=False, overlay_fund_expense_impacts=False,
        years_to_simulate=years,
        include_realestate=include_realestate, inflation_mode=inflation_mode
    )

    p, run_context = run_pipeline(
        husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config,
        force_num_sims=1, return_run_context=True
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

    estate_summary = {
        "Pre-Tax Assets": pre_tax_assets,
        "Post-Tax Assets": post_tax_assets,
        "Roth Assets": roth_assets,
        "HSA Assets": hsa_assets,
        "Portfolio Value": portfolio_value,
        "Real Estate Included": sim_config.include_realestate,
        "Real Estate": real_estate,
        "Total Assets": total_assets,
    }

    inflation_years = end_index
    if inflation_years > 0 and terminal_year == end_year:
        inflation_years -= 1
    inflation_factor = (1.0 + run_context.constant_inflation_rate) ** inflation_years

    estate_composition = _build_estate_composition(
        estate_summary, inflation_factor, sim_config.inflation_mode
    )

    monte_carlo_analysis = {}
    analysis = report_options.get("analysis", {})

    if analysis.get("include_monte_carlo_analysis", False):
        monte_carlo_analysis = _build_monte_carlo_analysis(
            husband_portfolio, wife_portfolio, husband, wife, expenses,
            sim_config, portfolio_value
        )

    sequence_risk_analysis = {}

    if analysis.get("include_sequence_risk_analysis", False):
        sequence_risk_analysis = _build_sequence_risk_analysis(
            husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config
        )

    actuarial_longevity_analysis = {}
    longevity_estate_analysis = {}

    if analysis.get("include_longevity_analysis", False):
        actuarial_longevity_analysis = _build_actuarial_longevity_analysis(husband, wife, sim_config)

        if "unavailable_reason" not in actuarial_longevity_analysis:
            longevity_estate_analysis = _build_longevity_estate_analysis(
                husband_portfolio, wife_portfolio, husband, wife, expenses,
                sim_config, actuarial_longevity_analysis
            )

    lifetime_financial_summary = _build_lifetime_financial_summary(results, portfolio_value, real_estate)
    generated_timestamp = datetime.now()
    visible_report_id = generated_timestamp.strftime("%Y-%m-%d %H:%M:%S")

    longevity_labels = {
        "longer_life": "Longer-life planning",
        "average": "Average longevity",
        "fixed_years": "Fixed simulation horizon",
        "household": "Use household longevity settings",
        None: "Use household longevity settings",
    }

    household_metadata = {
        "Longevity Mode": longevity_labels[longevity_mode],
        "Years to Simulate": years,
        "You Starting Age": husband.age,
        "You Sex": husband.sex.capitalize(),
        "You Modeled Death Age": husband.modeled_death_age,
    }

    if sim_config.second_person_enabled:
        household_metadata["Spouse Starting Age"] = wife.age
        household_metadata["Spouse Sex"] = wife.sex.capitalize()
        household_metadata["Spouse Modeled Death Age"] = wife.modeled_death_age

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
            **household_metadata,
        },
        "estate_summary": estate_summary,
        "estate_composition": estate_composition,
        "monte_carlo_analysis": monte_carlo_analysis,
        "sequence_risk_analysis": sequence_risk_analysis,
        "actuarial_longevity_analysis": actuarial_longevity_analysis,
        "longevity_estate_analysis": longevity_estate_analysis,
        "lifetime_financial_summary": lifetime_financial_summary,
    }


def _build_monte_carlo_analysis(
    husband_portfolio, wife_portfolio, husband, wife, expenses,
    sim_config, deterministic_value
):
    # Establish a comparable deterministic portfolio value.
    if sim_config.include_realestate:
        reference_config = replace(sim_config, include_realestate=False)

        reference = run_pipeline(husband_portfolio, wife_portfolio, husband, wife, expenses,
                                 reference_config, force_num_sims=1, balances_only=True)

        deterministic_value = float(reference["core"]["total_assets"][0, -1])

    # Execute Monte Carlo independently of the main simulation settings.
    mc_config = replace(
        sim_config, results_mode="risk_analysis", sim_type="portfolio_sim",
        risk_analysis_mode="monte_carlo", include_realestate=False,
        num_sims=DEFAULT_SIMULATIONS, calculate_simulated_shortfall_rate=False,
        show_simulated_shortfall_rate=False
    )

    p = run_pipeline(husband_portfolio, wife_portfolio, husband, wife, expenses,
                     mc_config, balances_only=True)

    core = p["core"]
    ending_values = np.asarray(core["total_assets"][:, -1], dtype=float)

    # Calculate terminal portfolio percentiles.
    percentile_values = np.percentile(ending_values, [0, 10, 25, 50, 75, 90, 100])

    percentile_labels = (
        "Lowest Observed Value",
        "10th Percentile",
        "25th Percentile",
        "Median",
        "75th Percentile",
        "90th Percentile",
        "Highest Observed Value",
    )

    percentiles = {}

    for label, value in zip(percentile_labels, percentile_values):
        percentiles[label] = float(value)

    # Limit the histogram to the 1st through 99th percentiles.
    # Preserve all simulations for the numerical summary.
    lower, upper = np.percentile(ending_values, [1, 99], method="nearest")

    visible = ending_values[(ending_values >= lower) & (ending_values <= upper)]

    # Provide a usable plotting range when all displayed values are identical.
    if upper == lower:
        upper = lower + 1000.0

    counts, edges = np.histogram(visible, bins=25, range=(lower, upper))

    return {
        "scenario_count": int(len(ending_values)),
        "projection_end_year": int(core["year"][0, -1]),
        "deterministic_value": deterministic_value,
        "percentiles": percentiles,
        "histogram_counts": counts.tolist(),
        "histogram_edges": edges.tolist(),
        "sequence_risk_enabled": mc_config.sequence_risk_enabled,
    }


def _build_sequence_risk_analysis(
    husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config
):
    scenarios = (
        ("Baseline", False, "Early downturn"),
        ("Early Downturn", True, "Early downturn"),
        ("Mid-Retirement Downturn", True, "Mid-retirement downturn"),
        ("Late Downturn", True, "Late downturn"),
    )

    cases = []
    baseline_value = 0.0
    years = []

    for label, enabled, timing in scenarios:
        case_config = replace(
            sim_config, sequence_risk_enabled=enabled, sequence_risk_timing=timing,
            sequence_risk_length="Medium", sequence_risk_depth="Moderate"
        )

        p = run_pipeline(husband_portfolio, wife_portfolio, husband, wife, expenses, case_config,
                         force_num_sims=1)

        core = p["core"]

        case_years = core["year"][0].astype(int).tolist()
        asset_values = core["total_assets"][0].tolist()
        ending_value = asset_values[-1]

        if not enabled:
            years = case_years
            baseline_value = ending_value

        downturn_start_year = None
        downturn_end_year = None

        # The final modeled death year does not execute annual financial activity.
        last_market_index = len(case_years) - 1

        if int(core["terminal_year"][0]) == case_years[-1]:
            last_market_index -= 1

        if core["sequence_risk_active"][0]:
            start_index = int(core["sequence_risk_start_year"][0])
            end_index = int(core["sequence_risk_end_year"][0])

            if start_index <= last_market_index:
                if end_index > last_market_index:
                    end_index = last_market_index

                downturn_start_year = case_years[start_index]
                downturn_end_year = case_years[end_index]

        cases.append({
            "label": label,
            "downturn_enabled": enabled,
            "downturn_start_year": downturn_start_year,
            "downturn_end_year": downturn_end_year,
            "asset_values": asset_values,
            "ending_value": ending_value,
            "difference_from_baseline": ending_value - baseline_value,
        })

    return {
        "years": years,
        "cases": cases,
        "severity": "Moderate",
        "duration_years": 3,
        "include_realestate": sim_config.include_realestate,
    }


def _find_lifetime_percentile_year(curve, percentile):
    survival_probability = (100.0 - percentile) / 100.0

    for year, survival in enumerate(curve):
        if survival <= survival_probability:
            return year

    raise ValueError("Survival curve does not reach the requested lifetime percentile.")


def _build_actuarial_longevity_analysis(husband, wife, sim_config):
    second_person_enabled = sim_config.second_person_enabled

    # The actuarial table supports starting ages through 119.
    if husband.age > 119 or (second_person_enabled and wife.age > 119):
        return {
            "unavailable_reason": "Actuarial longevity requires starting ages of 119 or younger."
        }

    you_curve = conditional_survival_curve(husband.age, husband.sex)

    curves = {"You Alive": you_curve}
    year_count = len(you_curve)

    if second_person_enabled:
        spouse_curve = conditional_survival_curve(wife.age, wife.sex)

        if len(spouse_curve) > year_count:
            year_count = len(spouse_curve)

        # Survival is zero beyond the end of the actuarial table.
        while len(you_curve) < year_count:
            you_curve.append(0.0)

        while len(spouse_curve) < year_count:
            spouse_curve.append(0.0)

        both_alive_curve = []
        last_survivor_curve = []

        for you_survival, spouse_survival in zip(you_curve, spouse_curve):
            both_alive = you_survival * spouse_survival
            last_survivor = 1.0 - (1.0 - you_survival) * (1.0 - spouse_survival)

            both_alive_curve.append(both_alive)
            last_survivor_curve.append(last_survivor)

        curves["Spouse Alive"] = spouse_curve
        curves["Both Alive"] = both_alive_curve
        curves["At Least One Alive"] = last_survivor_curve

    percentile_rows = []

    for percentile in (10, 25, 50, 75, 90):
        you_year = _find_lifetime_percentile_year(you_curve, percentile)

        row = {
            "percentile": percentile,
            "you_year": you_year,
            "you_death_age": husband.age + you_year,
        }

        if second_person_enabled:
            spouse_year = _find_lifetime_percentile_year(spouse_curve, percentile)
            first_death_year = _find_lifetime_percentile_year(both_alive_curve, percentile)
            last_death_year = _find_lifetime_percentile_year(last_survivor_curve, percentile)

            row["spouse_year"] = spouse_year
            row["spouse_death_age"] = wife.age + spouse_year
            row["first_death_year"] = first_death_year
            row["last_death_year"] = last_death_year

        percentile_rows.append(row)

    return {
        "start_year": sim_config.start_year,
        "second_person_enabled": second_person_enabled,
        "years": list(range(year_count)),
        "survival_curves": curves,
        "percentile_rows": percentile_rows,
    }


def _build_longevity_estate_analysis(
    husband_portfolio, wife_portfolio, husband, wife, expenses,
    sim_config, actuarial_longevity_analysis
):
    second_person_enabled = sim_config.second_person_enabled
    scenarios = []

    for row in actuarial_longevity_analysis["percentile_rows"]:
        case_husband = deepcopy(husband)
        case_wife = deepcopy(wife)

        case_husband.modeled_death_age = row["you_death_age"]

        years_to_simulate = row["you_year"]
        years_together = None
        survivor_years = None
        spouse_death_age = None

        if second_person_enabled:
            spouse_death_age = row["spouse_death_age"]
            case_wife.modeled_death_age = spouse_death_age

            spouse_year = row["spouse_year"]

            if spouse_year > years_to_simulate:
                years_together = years_to_simulate
                years_to_simulate = spouse_year
            else:
                years_together = spouse_year

            survivor_years = years_to_simulate - years_together

        case_config = replace(
            sim_config, years_to_simulate=years_to_simulate,
            inflation_mode="real", sequence_risk_enabled=False
        )

        p, run_context = run_pipeline(
            husband_portfolio, wife_portfolio, case_husband, case_wife,
            expenses, case_config, force_num_sims=1, return_run_context=True
        )

        results = p["summary_results"]
        end_index = results["effective_end_index"]
        end_year = int(results["year"][end_index])

        total_real = float(results["total_assets"][end_index])
        portfolio_real = total_real
        real_estate = None

        if case_config.include_realestate:
            real_estate = float(results["real_estate"][end_index])
            portfolio_real -= real_estate

        inflation_years = end_index
        if inflation_years > 0 and results["terminal_year"] == end_year:
            inflation_years -= 1
        inflation_factor = (1.0 + run_context.constant_inflation_rate) ** inflation_years
        total_nominal = total_real * inflation_factor

        scenarios.append({
            "percentile": row["percentile"],
            "you_death_age": row["you_death_age"],
            "spouse_death_age": spouse_death_age,
            "years_together": years_together,
            "survivor_years": survivor_years,
            "years_simulated": end_index,
            "end_year": end_year,
            "portfolio_real": portfolio_real,
            "real_estate": real_estate,
            "total_real": total_real,
            "total_nominal": total_nominal,
        })

    return {
        "second_person_enabled": second_person_enabled,
        "include_realestate": sim_config.include_realestate,
        "start_year": sim_config.start_year,
        "scenarios": scenarios,
    }


def _build_estate_composition(estate_summary, inflation_factor, inflation_mode):
    asset_keys = (
        "Pre-Tax Assets",
        "Post-Tax Assets",
        "Roth Assets",
        "HSA Assets",
        "Portfolio Value",
        "Real Estate",
        "Total Assets",
    )

    real_values = {}
    nominal_values = {}

    for key in asset_keys:
        value = estate_summary[key]

        if value is None:
            real_values[key] = None
            nominal_values[key] = None
        elif inflation_mode == "real":
            real_values[key] = value
            nominal_values[key] = value * inflation_factor
        else:
            real_values[key] = value / inflation_factor
            nominal_values[key] = value

    return {
        "real": real_values,
        "nominal": nominal_values,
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