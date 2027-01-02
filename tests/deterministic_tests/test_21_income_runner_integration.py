"""Runner adapter contracts with a mocked pipeline; financial calculations are tested separately."""

import numpy as np

from src.warpsimlab.sim import run_sim_income


def test_run_sim_income_plots_pipeline_outputs_exactly(monkeypatch):
    years = 4
    years_list = np.arange(0, years + 1)
    net_profit = np.array([0.0, 10.0, 20.0, 30.0, 40.0])
    net_income = np.array([0.0, 100.0, 110.0, 120.0, 130.0])
    taxes = np.array([0.0, 15.0, 16.0, 17.0, 18.0])
    expense_amt = np.array([0.0, 80.0, 82.0, 84.0, 86.0])

    summary_results = {
        "terminal_year": -1,
        "wages": np.array([0.0, 90.0, 95.0, 100.0, 105.0]),
        "pensions": np.array([0.0, 5.0, 5.0, 5.0, 5.0]),
        "annuities": np.array([0.0, 2.0, 2.0, 2.0, 2.0]),
        "social_security": np.array([0.0, 1.0, 2.0, 3.0, 4.0]),
        "special_income": np.array([0.0, 4.0, 4.0, 4.0, 4.0]),
        "rmd": np.array([0.0, 0.0, 6.0, 7.0, 8.0]),
        "reinvested_rmd": np.array([0.0, 0.0, 1.0, 2.0, 3.0]),
        "hsa_qualified_withdrawals": np.array([0.0, 3.0, 3.0, 3.0, 3.0]),
        "cash_flow_shortfall": np.array([0.0, 11.0, 0.0, 12.0, 0.0]),
        "withdrawal": np.array([0.0, 7.0, 8.0, 9.0, 10.0]),
        "tax_funding_withdrawal": np.array([0.0, 0.0, 1.0, 0.0, 2.0]),
    }

    pipeline_payload = {
        "years": years,
        "years_list": years_list,
        "net_profit": net_profit,
        "net_income": net_income,
        "taxes": taxes,
        "expense_amt": expense_amt,
        "summary_results": summary_results,
    }

    captured = {}

    def fake_run_pipeline(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config, force_num_sims):
        assert force_num_sims == 1
        return pipeline_payload

    def fake_plot_yearly_income(years_to_simulate, net_profit, net_income, breakdown, taxes, expenses, husband, wife, sim_config, *, root=None):
        captured["years_to_simulate"] = years_to_simulate
        captured["net_profit"] = net_profit
        captured["net_income"] = net_income
        captured["breakdown"] = breakdown
        captured["taxes"] = taxes
        captured["expenses"] = expenses
        captured["husband"] = husband
        captured["wife"] = wife
        captured["sim_config"] = sim_config

    monkeypatch.setattr(run_sim_income, "run_pipeline", fake_run_pipeline)
    monkeypatch.setattr(run_sim_income, "plot_yearly_income", fake_plot_yearly_income)

    husband = object()
    wife = object()
    sim_config = type(
        "SimConfig",
        (),
        {
            "sim_type": "cashflow_sim",
        },
    )()

    run_sim_income.run_sim_income(
        husband_portfolio=None,
        wife_portfolio=None,
        husband=husband,
        wife=wife,
        expenses=None,
        sim_config=sim_config,
    )

    assert captured["years_to_simulate"] == pipeline_payload["years"]
    np.testing.assert_array_equal(captured["net_profit"], pipeline_payload["net_profit"])

    # External income, spendable RMDs, HSA payments and portfolio cash; reinvested RMDs are not household cash.
    expected_plot_breakdown = {
        "income": np.array([0.0, 102.0, 108.0, 114.0, 120.0]),
        "rmd": np.array([0.0, 0.0, 5.0, 5.0, 5.0]),
        "hsa_qualified_withdrawals": np.array([0.0, 3.0, 3.0, 3.0, 3.0]),
        "withdrawal": np.array([0.0, 18.0, 9.0, 21.0, 12.0]),
    }

    np.testing.assert_array_equal(captured["net_income"], np.array([0.0, 123.0, 125.0, 143.0, 140.0]))
    np.testing.assert_array_equal(captured["taxes"], pipeline_payload["taxes"])
    np.testing.assert_array_equal(captured["expenses"], pipeline_payload["expense_amt"])

    assert set(captured["breakdown"]) == set(expected_plot_breakdown)

    for key, expected in expected_plot_breakdown.items():
        np.testing.assert_array_equal(captured["breakdown"][key], expected)

    assert captured["husband"] is husband
    assert captured["wife"] is wife
    assert captured["sim_config"] is sim_config