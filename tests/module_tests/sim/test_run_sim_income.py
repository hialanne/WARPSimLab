# test_run_sim_income.py

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from src.warpsimlab.sim import run_sim_income as mod

INCOME_FIELDS = ("wages", "employee_401k_contributions", "hsa_employee_contributions", "pensions", "annuities", "social_security",
                 "special_income")
PORTFOLIO_FIELDS = ("rmd", "reinvested_rmd", "hsa_qualified_withdrawals", "cash_flow_shortfall", "withdrawal", "tax_funding_withdrawal")


def _pipeline_result(terminal_year=-1):
    """Return five years of flows in which every source has a distinct magnitude."""
    summary = {"terminal_year": terminal_year}
    for power, name in enumerate(INCOME_FIELDS + PORTFOLIO_FIELDS):
        summary[name] = np.arange(6.0) * 2 ** power
    return {"years": 5, "net_profit": np.arange(6.0) * 10, "taxes": np.arange(6.0) + 5, "expense_amt": np.arange(6.0) + 50,
            "summary_results": summary}


def _expected_breakdown(sim_type, year):
    if sim_type == "income_sim":
        return {"work": year * (1 + 2 + 4), "pension": year * 8, "annuity": year * 16, "ss": year * 32, "special_income": year * 64}
    # Wages exclude employee contributions, and reinvested RMDs provide no cash.
    return {"income": year * (1 + 8 + 16 + 32 + 64), "rmd": year * (128 - 256), "hsa_qualified_withdrawals": year * 512,
            "withdrawal": year * (1024 + 2048 + 4096)}


@pytest.mark.parametrize("sim_type", ["income_sim", "cashflow_sim"])
@pytest.mark.parametrize("terminal_year,years", [(-1, 5), (2030, 4)])
def test_runner_plots_the_selected_breakdown_without_the_terminal_death_row(monkeypatch, sim_type, terminal_year, years):
    result, runs, plots = _pipeline_result(terminal_year), [], []
    monkeypatch.setattr(mod, "run_pipeline", lambda *args, **kwargs: runs.append((args, kwargs)) or result)
    monkeypatch.setattr(mod, "plot_yearly_income", lambda *args, **kwargs: plots.append((args, kwargs)))
    config = SimpleNamespace(sim_type=sim_type)
    inputs = ("husband portfolio", "wife portfolio", "husband", "wife", "expenses", config)

    mod.run_sim_income(*inputs, root="root")

    assert runs == [(inputs, {"force_num_sims": 1})]
    (args, plotted), = plots
    assert args == (years,)
    expected = _expected_breakdown(sim_type, np.arange(years + 1.0))
    assert list(plotted["breakdown"]) == list(expected)
    for name, values in expected.items():
        np.testing.assert_array_equal(plotted["breakdown"][name], values, err_msg=name)
    np.testing.assert_array_equal(plotted["net_income"], sum(expected.values()))
    for argument, field in (("net_profit", "net_profit"), ("taxes", "taxes"), ("expenses", "expense_amt")):
        np.testing.assert_array_equal(plotted[argument], result[field][:years + 1], err_msg=argument)
    assert (plotted["husband"], plotted["wife"], plotted["sim_config"], plotted["root"]) == ("husband", "wife", config, "root")


def test_runner_rejects_an_unsupported_simulation_type(monkeypatch):
    monkeypatch.setattr(mod, "run_pipeline", lambda *args, **kwargs: _pipeline_result())
    with pytest.raises(ValueError, match="portfolio_sim"):
        mod.run_sim_income(None, None, None, None, None, SimpleNamespace(sim_type="portfolio_sim"))
