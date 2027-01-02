# run_sim_summary.py

from .simulation import run_pipeline
from src.warpsimlab.outputDialogs.summaryDialog import SummaryDialog


def run_sim_summary(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config, *, root=None):
    """
    Deterministic yearly financial summary simulation using the canonical pipeline.
    """

    p = run_pipeline(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config, force_num_sims=1)

    summary_results = p["summary_results"]

    # Display dialog
    dialog = SummaryDialog(summary_results, husband, wife, sim_config, title="Simulation Summary", root=root)

    return summary_results