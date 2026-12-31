# test_run_sim_operating_balance.py

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from src.warpsimlab.sim import run_sim_operating_balance as mod


@pytest.mark.parametrize("net_profit,terminal_year,years,expected_balance", [
    ([0.0, 10.0, -2.0, 5.0, 0.0, 7.0], -1, 5, [0.0, 10.0, 8.0, 13.0, 13.0, 20.0]),
    ([0.0, 10.0, 20.0, 0.0], 2028, 2, [0.0, 10.0, 30.0]),
    # The starting row is not a simulated year, so it never enters the balance.
    ([42.0], -1, 0, [0.0])])
def test_runner_plots_the_cumulative_balance_and_funding_gap(monkeypatch, net_profit, terminal_year, years, expected_balance):
    gap, runs, plots = np.arange(len(net_profit)) * 100.0, [], []
    result = {"years": len(net_profit) - 1, "net_profit": net_profit,
              "summary_results": {"terminal_year": terminal_year, "funding_gap": gap}}
    monkeypatch.setattr(mod, "run_pipeline", lambda *args, **kwargs: runs.append((args, kwargs)) or result)
    monkeypatch.setattr(mod, "plot_operating_balance", lambda **kwargs: plots.append(kwargs))
    config = SimpleNamespace()
    inputs = ("husband portfolio", "wife portfolio", "husband", "wife", "expenses", config)

    mod.run_sim_operating_balance(*inputs, root="root")

    assert runs == [(inputs, {"force_num_sims": 1})]
    plotted, = plots
    assert plotted["years_to_simulate"] == years
    np.testing.assert_array_equal(plotted["net_profit"], net_profit[:years + 1])
    np.testing.assert_array_equal(plotted["operating_balance"], expected_balance)
    np.testing.assert_array_equal(plotted["funding_gap"], gap[:years + 1])
    assert (plotted["husband"], plotted["wife"], plotted["sim_config"], plotted["root"]) == ("husband", "wife", config, "root")
