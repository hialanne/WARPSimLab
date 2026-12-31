# run_sim_portfolio.py

from dataclasses import replace

from .simulation import run_pipeline
from src.warpsimlab.plots.plotPortfolioProjection import plot_portfolio_projection


def run_sim_portfolio(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config, *, root=None):

    balances_only = sim_config.results_mode == "risk_analysis"

    if balances_only:
        sim_config = replace(sim_config, include_realestate=False)

    p = run_pipeline(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config,
                     balances_only=balances_only)

    simulation_data = p["portfolio_plot_data"]
    years_list = p["years_list"]

    # --------------------------
    # Plot
    # --------------------------
    plot_portfolio_projection(
        years_list,
        simulation_data,
        sim_config=sim_config,
        annotate_plots=sim_config.annotate_plots,
        sim_rebalance_string=sim_config.sim_initial_allocation_mode,
        husband=husband,
        wife=wife, root=root)

