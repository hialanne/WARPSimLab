"""Runner adapter contracts with a mocked pipeline; financial calculations are tested separately."""

import numpy as np

from src.warpsimlab.sim import run_sim_portfolio
from src.warpsimlab.utils.constants import MAX_SIMULATIONS


def test_run_sim_portfolio_passes_maximum_num_sims_unchanged_and_sends_correct_plot_payload(monkeypatch):
    # Simulation limits are enforced by input validation; the runner no longer caps or notifies.
    simulation_data = type(
        "PortfolioPlotDataStub",
        (),
        {"percentiles": {"median": np.array([100.0, 105.0, 110.0])}},
    )()
    years_list = np.array([0, 1, 2])

    pipeline_payload = {
        "portfolio_plot_data": simulation_data,
        "years_list": years_list,
    }

    captured = {}

    def fake_run_pipeline(
        husband_portfolio,
        wife_portfolio,
        husband,
        wife,
        expenses,
        sim_config,
        force_num_sims=None,
        balances_only=False,
    ):
        captured["run_pipeline_force_num_sims"] = force_num_sims
        captured["run_pipeline_balances_only"] = balances_only
        captured["run_pipeline_sim_config_num_sims"] = sim_config.num_sims
        return pipeline_payload

    def fake_plot_portfolio_projection(years_list, simulation_data, sim_config, annotate_plots, sim_rebalance_string, husband, wife, *, root=None):
        captured["years_list"] = years_list
        captured["simulation_data"] = simulation_data
        captured["sim_config"] = sim_config
        captured["annotate_plots"] = annotate_plots
        captured["sim_rebalance_string"] = sim_rebalance_string
        captured["husband"] = husband
        captured["wife"] = wife

    monkeypatch.setattr(run_sim_portfolio, "run_pipeline", fake_run_pipeline)
    monkeypatch.setattr(run_sim_portfolio, "plot_portfolio_projection", fake_plot_portfolio_projection)

    husband = object()
    wife = object()

    sim_config = type(
        "SimConfig",
        (),
        {
            "num_sims": MAX_SIMULATIONS,
            "results_mode": "fill",
            "annotate_plots": True,
            "sim_initial_allocation_mode": "annual",
            "output_csv": "Do Not Output",
        },
    )()

    run_sim_portfolio.run_sim_portfolio(
        husband_portfolio=None,
        wife_portfolio=None,
        husband=husband,
        wife=wife,
        expenses=None,
        sim_config=sim_config,
    )

    assert sim_config.num_sims == MAX_SIMULATIONS

    assert captured["run_pipeline_force_num_sims"] is None
    # Fill plots retain full simulation results.
    assert captured["run_pipeline_balances_only"] is False
    assert captured["run_pipeline_sim_config_num_sims"] == MAX_SIMULATIONS

    np.testing.assert_array_equal(captured["years_list"], years_list)
    assert captured["simulation_data"] is simulation_data
    assert captured["sim_config"] is sim_config
    assert captured["annotate_plots"] is True
    assert captured["sim_rebalance_string"] == "annual"
    assert captured["husband"] is husband
    assert captured["wife"] is wife