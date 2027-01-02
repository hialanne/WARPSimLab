# run_sim_operating_balance.py

import numpy as np

from .simulation import run_pipeline
from src.warpsimlab.plots.plotOperatingBalance import plot_operating_balance


def run_sim_operating_balance(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config, *, root=None):
    """
    Run an operating-balance-focused simulation.

    Operating balance is defined as the cumulative sum of yearly net_profit,
    matching the income simulation convention:
      - operating_balance[0] = 0
      - operating_balance[t] = sum(net_profit[1..t]) for t >= 1

    This mode is deterministic (non-monte-carlo).
    """

    # Deterministic only
    p = run_pipeline(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config, force_num_sims=1)

    years = p["years"]

    if p["summary_results"].get("terminal_year", -1) >= 0 and years > 0:
        years -= 1

    end = years + 1
    net_profit = np.array(p["net_profit"][:end])

    # Cumulative operating balance:
    # year 0 is 0; accumulate starting from year 1
    operating_balance = np.zeros_like(net_profit, dtype=float)
    if len(net_profit) > 1:
        operating_balance[1:] = np.cumsum(net_profit[1:])

    # A negative operating balance can be fully funded by existing assets.
    # Only an actual funding gap indicates an unmet financial obligation.
    funding_gap = p["summary_results"]["funding_gap"][:end]

    # Plot
    plot_operating_balance(
        years_to_simulate=years,
        net_profit=net_profit,
        operating_balance=operating_balance,
        funding_gap=funding_gap,
        husband=husband,
        wife=wife,
        sim_config=sim_config, root=root)

