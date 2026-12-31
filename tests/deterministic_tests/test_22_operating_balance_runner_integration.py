"""Runner adapter contracts with a mocked pipeline; financial calculations are tested separately."""

import numpy as np

from src.warpsimlab.sim import run_sim_operating_balance


def test_run_sim_operating_balance_computes_cumulative_balance_exactly(monkeypatch):
    net_profit = np.array([999.0, 10.0, -4.0, 7.0, -3.0])
    expected_operating_balance = np.array([0.0, 10.0, 6.0, 13.0, 10.0])
    funding_gap = np.array([0.0, 0.0, 2.0, 0.0, 3.0])

    pipeline_payload = {
        "net_profit": net_profit,
        "years": 4,
        "years_list": np.arange(0, 5),
        "summary_results": {
            "terminal_year": -1,
            "funding_gap": funding_gap,
        },
    }

    captured = {}

    def fake_run_pipeline(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config, force_num_sims):
        assert force_num_sims == 1
        return pipeline_payload

    def fake_plot_operating_balance(years_to_simulate, net_profit, operating_balance, funding_gap, husband, wife, sim_config, *, root=None):
        captured["years_to_simulate"] = years_to_simulate
        captured["net_profit"] = net_profit
        captured["operating_balance"] = operating_balance
        captured["funding_gap"] = funding_gap
        captured["husband"] = husband
        captured["wife"] = wife
        captured["sim_config"] = sim_config

    monkeypatch.setattr(run_sim_operating_balance, "run_pipeline", fake_run_pipeline)
    monkeypatch.setattr(run_sim_operating_balance, "plot_operating_balance", fake_plot_operating_balance)

    husband = object()
    wife = object()
    sim_config = object()

    run_sim_operating_balance.run_sim_operating_balance(
        husband_portfolio=None,
        wife_portfolio=None,
        husband=husband,
        wife=wife,
        expenses=None,
        sim_config=sim_config,
    )

    assert captured["years_to_simulate"] == pipeline_payload["years"]
    np.testing.assert_array_equal(captured["net_profit"], net_profit)
    np.testing.assert_array_equal(captured["operating_balance"], expected_operating_balance)
    np.testing.assert_array_equal(captured["funding_gap"], funding_gap)
    assert captured["husband"] is husband
    assert captured["wife"] is wife
    assert captured["sim_config"] is sim_config