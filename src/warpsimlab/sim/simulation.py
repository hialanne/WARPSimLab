# simulation.py

from dataclasses import replace

import numpy as np
from numbers import Integral
from time import perf_counter
import cProfile
import pstats


from src.warpsimlab.plots.portfolioPlotData import PortfolioPlotData
from .run_sim_core import simulate_yearly_portfolios
from .engines.statsCollector import compute_portfolio_statistics, compute_depletion_statistics, optional_stats
from src.warpsimlab.utils.constants import (
    MAX_SIMULATIONS, MONTE_CARLO_DEPLETION_RUNS, MONTE_CARLO_COMPARISON_RUNS
)
from .run_sim_risk_reports import (run_sim_historical_window_risk_report,run_sim_monte_carlo_risk_report,)
from .validation import validate_simulation_inputs

TIME_TOTAL_SIMULATION = False
PROFILE_PIPELINE = False


def _is_historical_window_mode(sim_config):
    return (
        sim_config.results_mode == "risk_analysis"
        and getattr(sim_config, "risk_analysis_mode", "monte_carlo") == "historical_windows"
        and sim_config.sim_type == "portfolio_sim"
    )


def _trim_core_to_effective_horizon(core):
    end_indices = np.asarray(core.get("effective_end_index", []), dtype=int)

    if end_indices.size == 0:
        return core

    effective_end_index = int(end_indices[0])

    if np.any(end_indices != effective_end_index):
        raise ValueError("Mortality produced inconsistent effective horizons across simulation paths")

    end = effective_end_index + 1
    trimmed = {}

    for key, value in core.items():
        if key == "breakdown_by_class":
            trimmed[key] = {name: series[:, :end] for name, series in value.items()}
        elif isinstance(value, np.ndarray) and value.ndim == 2:
            trimmed[key] = value[:, :end]
        else:
            trimmed[key] = value

    trimmed["effective_years"] = effective_end_index
    return trimmed


def _extract_income_single_run(core):
    """
    Extract single-run (0th sim) income arrays for plotting.
    """
    net_income = core["net_income"][0]
    net_profit = core["net_profit"][0]
    breakdown = {k: v[0] for k, v in core["breakdown_by_class"].items()}
    taxes = core["taxes"][0]
    expense_amt = core["expense_amt"][0]
    return net_income, net_profit, breakdown, taxes, expense_amt


def _extract_summary_single_run(core, simulated_shortfall_rate=None):
    """
    Build the summary_results dict exactly as run_sim_summary.py currently does.
    """
    r = core
    return {
        "year": r["year"][0],
        "total_assets": r["total_assets"][0],
        "pre_tax_assets": r["pre_tax_assets"][0],
        "post_tax_assets": r["post_tax_assets"][0],

        "pre_tax_equity": r["pre_tax_equity"][0],
        "pre_tax_bonds": r["pre_tax_bonds"][0],
        "pre_tax_cash": r["pre_tax_cash"][0],

        "post_tax_equity": r["post_tax_equity"][0],
        "post_tax_bonds": r["post_tax_bonds"][0],
        "post_tax_cash": r["post_tax_cash"][0],

        "roth_equity": r["roth_equity"][0],
        "roth_bonds": r["roth_bonds"][0],
        "roth_cash": r["roth_cash"][0],
        
        "hsa_equity": r["hsa_equity"][0],
        "hsa_bonds": r["hsa_bonds"][0],
        "hsa_cash": r["hsa_cash"][0],

        "roth_assets": r["roth_assets"][0],
        "hsa_assets": r["hsa_assets"][0],
        "real_estate": r["real_estate"][0],
        "gross_income": r["gross_income"][0],
        "net_income": r["net_income"][0],
        "taxes": r["taxes"][0],
        "payroll_tax": r["payroll_tax"][0],
        "social_security_payroll_tax": r["social_security_payroll_tax"][0],
        "medicare_tax": r["medicare_tax"][0],
        "additional_medicare_tax": r["additional_medicare_tax"][0],
        "medicare_cost_husband": r["medicare_cost_husband"][0],
        "medicare_cost_wife": r["medicare_cost_wife"][0],
        "medicare_cost": r["medicare_cost"][0],
        "magi": r["magi"][0],
        "irmaa_husband": r["irmaa_husband"][0],
        "irmaa_wife": r["irmaa_wife"][0],
        "irmaa": r["irmaa"][0],
        "irmaa_lookback_magi": r["irmaa_lookback_magi"][0],
        "irmaa_lookback_available": r["irmaa_lookback_available"][0],

        "tax_bracket": r["tax_bracket"][0],
        "taxable_ordinary_income": r["taxable_ordinary_income"][0],
        "taxable_social_security": r["taxable_social_security"][0],
        "federal_agi": r["federal_agi"][0],
        "taxable_special_income": r["taxable_special_income"][0],
        "federal_bracket_lower_threshold": r["federal_bracket_lower_threshold"][0],
        "federal_bracket_upper_threshold": r["federal_bracket_upper_threshold"][0],
        "federal_ordinary_tax": r["federal_ordinary_tax"][0],
        "federal_qualified_dividend_tax": r["federal_qualified_dividend_tax"][0],
        "state_income_tax": r["state_income_tax"][0],
        "emergency_pre_tax_used": r["emergency_pre_tax_used"][0],
        "final_tax_delta": r["final_tax_delta"][0],
        "final_tax_delta_deducted": r["final_tax_delta_deducted"][0],
        "final_tax_delta_uncovered": r["final_tax_delta_uncovered"][0],
        "pre_tax_withdrawals": r["pre_tax_withdrawals"][0],
        "roth_withdrawals": r["roth_withdrawals"][0],
        "hsa_withdrawals": r["hsa_withdrawals"][0],
        "hsa_qualified_withdrawals": r["hsa_qualified_withdrawals"][0],
        "hsa_taxable_withdrawals": r["hsa_taxable_withdrawals"][0],
        "expenses": r["expense_amt"][0],
        "net_cash_flow": r["net_profit"][0],
        "cash_flow_shortfall": r["cash_flow_shortfall"][0],
        "funding_gap": r["funding_gap"][0],
        "scheduled_withdrawal": r["scheduled_withdrawal"][0],
        "reinvested_rmd": r["reinvested_rmd"][0],
        "wages": r["breakdown_by_class"]["work"][0],
        "rmd": r["breakdown_by_class"]["rmd"][0],
        "rmd_husband": r["rmd_husband"][0],
        "rmd_wife": r["rmd_wife"][0],
        "qcd_husband": r["qcd_husband"][0],
        "qcd_wife": r["qcd_wife"][0],
        "qcd_rmd_offset_husband": r["qcd_rmd_offset_husband"][0],
        "qcd_rmd_offset_wife": r["qcd_rmd_offset_wife"][0],
        "taxable_rmd_husband": r["taxable_rmd_husband"][0],
        "taxable_rmd_wife": r["taxable_rmd_wife"][0],
        "special_income": r["breakdown_by_class"]["special_income"][0],
        "ira_401k": r["ira_401k"][0],
        "employee_401k_contributions": (r["employee_401k_contributions"][0]),

        "roth_ira_contributions": (r["roth_ira_contributions"][0]),
        "roth_workplace_contributions": (r["roth_workplace_contributions"][0]),
        "roth_conversions": (r["roth_conversions"][0]),
        "roth_total_flows": (r["roth_total_flows"][0]),
        "hsa_employee_contributions": r["hsa_employee_contributions"][0],
        "hsa_employer_contributions": r["hsa_employer_contributions"][0],
        "hsa_total_contributions": r["hsa_total_contributions"][0],
        "social_security": r["breakdown_by_class"]["ss"][0],
        "pensions": r["breakdown_by_class"]["pension"][0],
        "annuities": r["breakdown_by_class"]["annuity"][0],
        "withdrawal": r["breakdown_by_class"]["withdrawal"][0],
        "tax_funding_withdrawal": r["breakdown_by_class"]["tax_funding_withdrawal"][0],
        "fund_expenses": r["fund_expenses"][0],
        "investment_gains": r["investment_gains"][0],
        "portfolio_deposits": r["portfolio_deposits"][0],
        "portfolio_withdrawals": r["portfolio_withdrawals"][0],
        "bond_interest": r["breakdown_by_class"]["bond_interest"][0],
        "cash_interest": r["breakdown_by_class"]["cash_interest"][0],
        "qualified_equity_distributions": r["breakdown_by_class"]["qualified_equity_distributions"][0],
        "simulated_shortfall_rate": simulated_shortfall_rate,
        "husband_alive": r["husband_alive"][0],
        "wife_alive": r["wife_alive"][0],
        "husband_death_event": r["husband_death_event"][0],
        "wife_death_event": r["wife_death_event"][0],
        "survivor_state": r["survivor_state"][0],
        "survivor_expense_factor": r["survivor_expense_factor"][0],
        "filing_status_single": r["filing_status_single"][0],
        "terminal_year": int(r["terminal_year"][0]),
        "effective_end_index": int(r["effective_end_index"][0]),
    }


def _build_portfolio_plot_data(core, sim_config):
    """Construct portfolio plot data for the requested results mode."""

    total_assets = core["total_assets"]
    years = total_assets.shape[1] - 1
    years_list = np.arange(0, years + 1)

    percentiles = compute_portfolio_statistics(total_assets)

    cash_series = None
    bonds_series = None
    realestate_series = None
    pre_tax_series = None
    post_tax_series = None
    roth_series = None
    hsa_series = None

    if sim_config.results_mode == "sub_categories":
        cash_series = optional_stats(core["cash"])
        bonds_series = optional_stats(core["bonds"])

        if sim_config.include_realestate:
            realestate_series = optional_stats(core["real_estate"])
        else:
            realestate_series = np.zeros(years + 1)

    elif sim_config.results_mode == "pre_post_tax":
        pre_tax_series = optional_stats(core["pre_tax_assets"])
        post_tax_series = optional_stats(core["post_tax_assets"])
        roth_series = optional_stats(core.get("roth_assets"))
        hsa_series = optional_stats(core.get("hsa_assets"))

        if sim_config.include_realestate:
            realestate_series = optional_stats(core["real_estate"])

    # Total Assets includes real estate. Risk analysis always measures
    # the investable portfolio alone.
    total_label = "Total Portfolio"
    if sim_config.include_realestate and sim_config.results_mode != "risk_analysis":
        total_label = "Total Assets"

    return PortfolioPlotData(
        years=years_list,
        percentiles=percentiles,
        total_label=total_label,
        cash=cash_series,
        bonds=bonds_series,
        realestate=realestate_series,
        pre_tax_assets=pre_tax_series,
        post_tax_assets=post_tax_series,
        roth_assets=roth_series,
        hsa_assets=hsa_series,
        raw_total_assets=total_assets,
    )


def _run_overlay_total_assets_line(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config):
    """Generate a single portfolio balance overlay."""

    overlay_core = simulate_yearly_portfolios(
        husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config,
        num_sims=1, balances_only=True)

    overlay_core = _trim_core_to_effective_horizon(overlay_core)

    return overlay_core["total_assets"][0]


def _trim_core_to_path_count(core, count):
    """Keep the requested paths in all per-simulation results."""
    trimmed = {}
    for key, value in core.items():
        if key == "breakdown_by_class":
            trimmed[key] = {}
            for name, series in value.items():
                trimmed[key][name] = series[:count]
        elif isinstance(value, np.ndarray) and value.ndim > 0:
            trimmed[key] = value[:count]
        else:
            trimmed[key] = value
    return trimmed


def build_comparison_mc_config(deterministic_config, is_current):
    """Use standard depletion precision for the current household and reduced runs for alternatives."""
    count = MONTE_CARLO_DEPLETION_RUNS if is_current else MONTE_CARLO_COMPARISON_RUNS

    return replace(deterministic_config, results_mode="risk_analysis", risk_analysis_mode="monte_carlo",
        risk_analysis_plot_style="fill", num_sims=count, calculate_simulated_shortfall_rate=True)


def _run_depletion_core(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config, depletion_num_sims):
    """Generate supplementary Monte Carlo paths for a deterministic projection."""
    config = replace(sim_config, results_mode="risk_analysis", sim_type="portfolio_sim",
        risk_analysis_mode="monte_carlo", include_realestate=False, num_sims=depletion_num_sims)

    core = simulate_yearly_portfolios(
        husband_portfolio, wife_portfolio, husband, wife, expenses,
        config, num_sims=depletion_num_sims, balances_only=True)

    return _trim_core_to_effective_horizon(core)


def run_pipeline(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config, *,
                 force_num_sims=None, return_run_context=False,
                 depletion_num_sims=MONTE_CARLO_DEPLETION_RUNS,
                 balances_only=False, build_plot_data=True):
    """
    Returns a dict with:
      - years, years_list
      - core (nominal)
      - net_income, net_profit, breakdown_by_class, taxes, expense_amt
      - summary_results
      - portfolio_plot_data (with overlays attached when enabled)

    With return_run_context=True, return (result, baseline_run_context) without changing result keys.
    """
    original_config = sim_config
    validate_simulation_inputs(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config)

    requested_sims = sim_config.num_sims if force_num_sims is None else int(force_num_sims)
    if sim_config.results_mode != "risk_analysis":
        requested_sims = 1

    # Only calculate depletion for consumers that use portfolio risk statistics.
    calculate_depletion = (sim_config.calculate_simulated_shortfall_rate
        and sim_config.sim_type in ("portfolio_sim", "summary_sim"))

    historical = _is_historical_window_mode(sim_config)
    monte_carlo = (sim_config.results_mode == "risk_analysis" and sim_config.sim_type == "portfolio_sim"
        and sim_config.risk_analysis_mode == "monte_carlo")

    if calculate_depletion and not historical:
        if isinstance(depletion_num_sims, bool) or not isinstance(depletion_num_sims, Integral):
            raise ValueError("Depletion simulation count must be an integer.")
        if not 1 <= depletion_num_sims <= MAX_SIMULATIONS:
            raise ValueError(f"Depletion simulation count must be between 1 and {MAX_SIMULATIONS}.")

    num_sims = requested_sims
    if calculate_depletion and monte_carlo:
        num_sims = max(requested_sims, depletion_num_sims)

    # Baseline core run
    if return_run_context:
        core, run_context = simulate_yearly_portfolios(
            husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config,
            num_sims=num_sims, return_run_context=True, balances_only=balances_only)
    else:
        core = simulate_yearly_portfolios(
            husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config,
            num_sims=num_sims, balances_only=balances_only)

    core = _trim_core_to_effective_horizon(core)

    simulated_shortfall_rate = None
    depletion_statistics = None

    if calculate_depletion:
        risk_core = core

        if not historical and not monte_carlo:
            risk_core = _run_depletion_core(husband_portfolio, wife_portfolio, husband, wife, expenses,
                sim_config, depletion_num_sims)

        assets = risk_core["total_assets"]
        if not historical:
            if assets.shape[0] < depletion_num_sims:
                raise ValueError("Insufficient Monte Carlo paths for depletion statistics.")
            assets = assets[:depletion_num_sims]

        depletion_statistics = compute_depletion_statistics(assets, risk_core["year"][0])
        simulated_shortfall_rate = depletion_statistics["depletion_percent"]

    if num_sims > requested_sims:
        core = _trim_core_to_path_count(core, requested_sims)

    years = core["effective_years"]
    years_list = np.arange(0, years + 1)

    if balances_only:
        net_income = net_profit = breakdown = None
        taxes = expense_amt = summary_results = None
    else:
        net_income, net_profit, breakdown, taxes, expense_amt = _extract_income_single_run(core)
        summary_results = _extract_summary_single_run(core, simulated_shortfall_rate=simulated_shortfall_rate)

    portfolio_plot_data = None

    if build_plot_data:
        portfolio_plot_data = _build_portfolio_plot_data(core, sim_config)
        portfolio_plot_data.simulated_shortfall_rate = simulated_shortfall_rate

        # Attach overlay lines (same toggles as existing portfolio runner)
        if getattr(sim_config, "overlay_tax_impacts", False):
            sim_config = replace(sim_config, calculate_income_taxes=False)
            portfolio_plot_data.median_without_taxes = _run_overlay_total_assets_line(
                husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config
            )
            sim_config = original_config

        if getattr(sim_config, "overlay_fund_expense_impacts", False):
            sim_config = replace(sim_config, use_fund_expenses=False)
            portfolio_plot_data.median_without_fund_expenses = _run_overlay_total_assets_line(
                husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config
            )
            sim_config = original_config

        if getattr(sim_config, "overlay_tax_impacts", False) and getattr(sim_config, "overlay_fund_expense_impacts", False):
            sim_config = replace(sim_config, calculate_income_taxes=False, use_fund_expenses=False)
            portfolio_plot_data.median_without_taxes_or_fund_expenses = _run_overlay_total_assets_line(
                husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config
            )

    pipeline_result = {
        "years": years,
        "years_list": years_list,
        "core": core,
        "net_income": net_income,
        "net_profit": net_profit,
        "breakdown_by_class": breakdown,
        "taxes": taxes,
        "expense_amt": expense_amt,
        "summary_results": summary_results,
        "depletion_statistics": depletion_statistics,
        "portfolio_plot_data": portfolio_plot_data,
    }
    if return_run_context:
        return pipeline_result, run_context
    return pipeline_result


def run_simulation(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config, *, root=None):
    """
    Dispatcher. Pattern A: import mode runners inside the function
    to avoid circular imports when runners later import run_pipeline.
    """

    if TIME_TOTAL_SIMULATION:
        start_time = perf_counter()
    if PROFILE_PIPELINE:
        profiler = cProfile.Profile()
        profiler.enable()

    try:
        validate_simulation_inputs(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config)

        # Import locally (Pattern A)
        from .run_sim_portfolio import run_sim_portfolio
        from .run_sim_income import run_sim_income
        from .run_sim_summary import run_sim_summary
        from .run_sim_operating_balance import run_sim_operating_balance
        from .run_sim_summary_report import run_sim_summary_report
        from .run_sim_year_by_year_report import run_sim_year_by_year_report
        from .run_sim_tax_report import run_sim_tax_report
        from .run_sim_estate_report import run_sim_estate_report
        from .run_sim_spending_comparison_report import (run_sim_spending_comparison_report,)
        from .run_sim_asset_allocation_comparison_report import (run_sim_asset_allocation_comparison_report,)
        from .run_sim_retirement_ss_comparison_report import (run_sim_retirement_ss_comparison_report,)
    
        # debug_dump_simulation(sim_config)

        if sim_config.sim_type in {"income_sim", "cashflow_sim"}:
            return run_sim_income(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config, root=root)

        if sim_config.sim_type == "operating_balance_sim":
            return run_sim_operating_balance(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config, root=root)

        if sim_config.sim_type == "portfolio_sim":
            return run_sim_portfolio(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config, root=root)

        if sim_config.sim_type == "summary_sim":
            return run_sim_summary(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config, root=root)

        if sim_config.sim_type == "summary_report":
            return run_sim_summary_report(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config)

        if sim_config.sim_type == "year_by_year_report":
            return run_sim_year_by_year_report(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config)

        if sim_config.sim_type == "tax_report":
            return run_sim_tax_report(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config)

        if sim_config.sim_type == "estate_report":
            return run_sim_estate_report(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config)

        if sim_config.sim_type == "historical_window_risk_report":
            return run_sim_historical_window_risk_report(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config)

        if sim_config.sim_type == "monte_carlo_risk_report":
            return run_sim_monte_carlo_risk_report(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config)

        if sim_config.sim_type == "spending_comparison_report":
            return run_sim_spending_comparison_report(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config)

        if sim_config.sim_type == "asset_allocation_comparison_report":
            return run_sim_asset_allocation_comparison_report(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config)

        if sim_config.sim_type == "retirement_ss_comparison_report":
            return run_sim_retirement_ss_comparison_report(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config)

    finally:
        if PROFILE_PIPELINE:
            profiler.disable()

        if TIME_TOTAL_SIMULATION:
            elapsed_time = perf_counter() - start_time
            print(f"Total simulation time: {elapsed_time:.3f} seconds")

        if PROFILE_PIPELINE:
            stats = pstats.Stats(profiler).strip_dirs()
            stats.sort_stats("cumulative").print_stats(35)
            stats.sort_stats("tottime").print_stats(20)
            stats.print_callees("[(]run_pipeline[)]")