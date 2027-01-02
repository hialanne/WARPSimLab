# run_sim_income.py

from .simulation import run_pipeline
from src.warpsimlab.plots.plotYearlyIncome import build_income_plot_breakdown, build_cashflow_plot_breakdown
from src.warpsimlab.plots.plotYearlyIncome import plot_yearly_income


def run_sim_income(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config, *, root=None):
    """
    Run a yearly income-focused simulation using the canonical pipeline.
    """

    # Income mode is deterministic
    p = run_pipeline(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config, force_num_sims=1)

    flow_years = p["years"]

    if p["summary_results"].get("terminal_year", -1) >= 0 and flow_years > 0:
        flow_years -= 1

    flow_end = flow_years + 1

    if sim_config.sim_type == "income_sim":
        plot_breakdown = build_income_plot_breakdown(p["summary_results"], flow_end)

    elif sim_config.sim_type == "cashflow_sim":
        plot_breakdown = build_cashflow_plot_breakdown(p["summary_results"], flow_end)

    else:
        raise ValueError(f"Unsupported income runner sim_type: {sim_config.sim_type}")

    plot_total = sum(plot_breakdown.values())

    # The plotting interface calls this parameter net_income.
    # Income plots show gross external household income.
    # Cash Flow plots show household cash sources before taxes and expenses.

    # Plot
    plot_yearly_income(
        flow_years,
        net_profit=p["net_profit"][:flow_end],
        net_income=plot_total,
        breakdown=plot_breakdown,
        taxes=p["taxes"][:flow_end],
        expenses=p["expense_amt"][:flow_end],
        husband=husband,
        wife=wife,
        sim_config=sim_config, root=root)

