from __future__ import annotations

import numpy as np
import pytest

from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
from src.warpsimlab.sim import run_sim_spending_comparison_report as mod
from src.warpsimlab.sim.engines.statsCollector import compute_depletion_statistics
from src.warpsimlab.utils.constants import MONTE_CARLO_COMPARISON_RUNS, MONTE_CARLO_DEPLETION_RUNS
from tests.architectural_helpers import make_market_period_selection, make_person, make_portfolio, make_simulation


def test_distribution_returns_zeroes_for_empty_values():
    result = mod._distribution([])

    assert result == {
        "minimum": 0.0,
        "10th_percentile": 0.0,
        "25th_percentile": 0.0,
        "median": 0.0,
        "75th_percentile": 0.0,
        "90th_percentile": 0.0,
        "maximum": 0.0,
    }


def test_distribution_calculates_expected_statistics():
    result = mod._distribution([0.0, 100.0, 200.0, 300.0, 400.0])

    assert result["minimum"] == pytest.approx(0.0)
    assert result["10th_percentile"] == pytest.approx(40.0)
    assert result["25th_percentile"] == pytest.approx(100.0)
    assert result["median"] == pytest.approx(200.0)
    assert result["75th_percentile"] == pytest.approx(300.0)
    assert result["90th_percentile"] == pytest.approx(360.0)
    assert result["maximum"] == pytest.approx(400.0)


def test_build_case_result_calculates_deterministic_financial_totals():
    deterministic_pipeline_result = {
        "core": {
            "total_assets": np.array([[100000.0, 90000.0, 80000.0]]),
            "expense_amt": np.array([[0.0, 40000.0, 42000.0]]),
            "taxes": np.array([[0.0, 5000.0, 6000.0]]),
            "cash_flow_shortfall": np.array([[0.0, 10000.0, 12000.0]]),
            "uncovered_expense": np.array([[0.0, 0.0, 2000.0]]),
            # The gap also includes 600 of unpaid taxes.
            "funding_gap": np.array([[0.0, 0.0, 2600.0]]),
        }
    }

    mc_total_assets = np.array(
        [
            [100000.0, 90000.0, 80000.0],
            [100000.0, 50000.0, 0.0],
        ]
    )
    mc_pipeline_result = {
        "core": {
            "total_assets": mc_total_assets,
            "year": np.array(
                [
                    [2026, 2027, 2028],
                    [2026, 2027, 2028],
                ]
            ),
        },
        "depletion_statistics": compute_depletion_statistics(mc_total_assets, [2026, 2027, 2028]),
    }

    result = mod._build_case_result(
        100.0,
        deterministic_pipeline_result,
        mc_pipeline_result,
    )

    assert result["spending_percentage"] == pytest.approx(100.0)
    assert result["scenario_expense_multiplier"] == pytest.approx(1.0)
    assert result["is_current_spending"] is True

    assert result["deterministic_ending_portfolio"] == pytest.approx(80000.0)
    assert result["deterministic_first_year_expenses"] == pytest.approx(40000.0)
    assert result["deterministic_lifetime_expenses"] == pytest.approx(82000.0)
    assert result["deterministic_lifetime_taxes"] == pytest.approx(11000.0)
    assert result["deterministic_lifetime_cash_flow_shortfall"] == pytest.approx(22000.0)
    assert result["deterministic_lifetime_funding_gap"] == pytest.approx(2600.0)

    # The case reports the pipeline's shared Monte Carlo depletion statistics unchanged.
    assert result["depletion"] is mc_pipeline_result["depletion_statistics"]
    assert result["depletion"]["scenario_count"] == 2
    assert result["depletion"]["depleted_count"] == 1
    assert result["depletion"]["depletion_percent"] == pytest.approx(50.0)
    assert result["depletion"]["earliest_depletion_year"] == 2028

    assert result["ending_portfolio"]["minimum"] == pytest.approx(0.0)
    assert result["ending_portfolio"]["median"] == pytest.approx(40000.0)
    assert result["ending_portfolio"]["maximum"] == pytest.approx(80000.0)


def test_build_case_result_marks_nonbaseline_spending():
    deterministic_pipeline_result = {
        "core": {
            "total_assets": np.array([[100.0, 80.0]]),
            "expense_amt": np.array([[0.0, 20.0]]),
            "taxes": np.array([[0.0, 5.0]]),
            "cash_flow_shortfall": np.array([[0.0, 0.0]]),
            "funding_gap": np.array([[0.0, 0.0]]),
        }
    }

    mc_pipeline_result = {
        "core": {
            "total_assets": np.array([[100.0, 80.0]]),
            "year": np.array([[2026, 2027]]),
        },
        "depletion_statistics": compute_depletion_statistics(np.array([[100.0, 80.0]]), [2026, 2027]),
    }

    result = mod._build_case_result(
        80.0,
        deterministic_pipeline_result,
        mc_pipeline_result,
    )

    assert result["spending_percentage"] == pytest.approx(80.0)
    assert result["scenario_expense_multiplier"] == pytest.approx(0.8)
    assert result["is_current_spending"] is False


def _fake_comparison_pipeline_result(sim_config):
    if sim_config.results_mode == "risk_analysis":
        total_assets = np.array([[100.0, 50.0, 0.0], [100.0, 110.0, 120.0]])
        depletion_statistics = {"scenario_count": sim_config.num_sims, "depletion_percent": 50.0}
    else:
        total_assets = np.array([[100.0, 90.0, 80.0]])
        depletion_statistics = None

    zeros = np.zeros((1, 3))
    return {
        "years": 2,
        "core": {
            "total_assets": total_assets,
            "expense_amt": zeros,
            "taxes": zeros,
            "cash_flow_shortfall": zeros,
            "funding_gap": zeros,
        },
        "depletion_statistics": depletion_statistics,
    }


def test_run_report_uses_one_deterministic_and_one_monte_carlo_execution_per_case(monkeypatch, scenario_builders):
    calls = []

    def fake_run_pipeline(*args, **kwargs):
        calls.append({"sim_config": args[5], "kwargs": kwargs})
        return _fake_comparison_pipeline_result(args[5])

    captured = {}

    def fake_generate(report_data):
        captured["report_data"] = report_data
        return "spending.html"

    monkeypatch.setattr(mod, "run_pipeline", fake_run_pipeline)
    monkeypatch.setattr(mod, "generate_spending_comparison_report", fake_generate)

    config = scenario_builders.make_config(num_sims=5000, include_realestate=True,
        show_simulated_shortfall_rate=True, overlay_tax_impacts=True,
        report_options={"spending_percentages": [80.0, 100.0, 120.0]})

    assert mod.run_sim_spending_comparison_report(None, None, None, None, None, config) == "spending.html"

    assert len(calls) == 6
    expected_multipliers = [0.8, 1.0, 1.2]
    for index in range(3):
        deterministic = calls[2 * index]
        monte_carlo = calls[2 * index + 1]
        is_current = index == 1

        # Deterministic results remain full because the report uses income, tax and expense detail.
        assert deterministic["kwargs"] == {"force_num_sims": 1, "build_plot_data": False}
        assert deterministic["sim_config"].results_mode == "fill"
        assert deterministic["sim_config"].calculate_simulated_shortfall_rate is False
        assert deterministic["sim_config"].scenario_expense_multiplier == pytest.approx(expected_multipliers[index])

        expected_sims = MONTE_CARLO_COMPARISON_RUNS
        if is_current:
            expected_sims = MONTE_CARLO_DEPLETION_RUNS

        mc_config = monte_carlo["sim_config"]
        assert monte_carlo["kwargs"] == {"depletion_num_sims": expected_sims, "balances_only": True, "build_plot_data": False}
        assert mc_config.num_sims == expected_sims
        assert mc_config.results_mode == "risk_analysis"
        assert mc_config.risk_analysis_mode == "monte_carlo"
        assert mc_config.sim_type == "portfolio_sim"
        assert mc_config.calculate_simulated_shortfall_rate is True
        assert mc_config.include_realestate is False
        assert mc_config.overlay_tax_impacts is False
        assert mc_config.scenario_expense_multiplier == pytest.approx(expected_multipliers[index])

    cases = captured["report_data"].comparison_cases
    current_flags = []
    depletion_counts = []
    for case in cases:
        current_flags.append(case["is_current_spending"])
        depletion_counts.append(case["depletion"]["scenario_count"])
    assert current_flags == [False, True, False]
    assert depletion_counts == [100, 250, 100]
    assert cases[1]["ending_portfolio"]["median"] == pytest.approx(60.0)

    # The caller's configuration is not modified.
    assert config.num_sims == 5000
    assert config.include_realestate is True
    assert config.results_mode == "fill"


def test_lifetime_costs_equal_cash_from_portfolio_plus_the_funding_gap(monkeypatch):
    """With no income or returns, 130,000 in an IRA is the only source of cash for four years of expenses and taxes."""
    captured = []
    monkeypatch.setattr(mod, "generate_spending_comparison_report", captured.append)
    expenses = DynamicExpenses()
    expenses.add_expense(2027, 40_000)
    config = make_simulation(years_to_simulate=4, calculate_income_taxes=True, report_options={"spending_percentages": [70.0, 100.0, 120.0]})
    mod.run_sim_spending_comparison_report(make_portfolio(cash_pre=130_000), make_portfolio(), make_person(age=70, retire_age=60),
                                           make_person(), expenses, config)
    gaps = []
    for case, multiplier in zip(captured[0].comparison_cases, (0.7, 1.0, 1.2)):
        assert case["deterministic_first_year_expenses"] == pytest.approx(40_000 * multiplier)
        assert case["deterministic_lifetime_expenses"] == pytest.approx(160_000 * multiplier)
        costs = case["deterministic_lifetime_expenses"] + case["deterministic_lifetime_taxes"]
        cash, gap = case["deterministic_lifetime_cash_flow_shortfall"], case["deterministic_lifetime_funding_gap"]
        assert costs == pytest.approx(cash + gap, abs=0.01)
        assert case["deterministic_ending_portfolio"] == pytest.approx(130_000 - cash, abs=0.01)
        gaps.append(gap)
    # Only the lowest level is affordable. The others spend the whole account first.
    assert gaps[0] == 0.0 and 0.0 < gaps[1] < gaps[2]


@pytest.mark.parametrize("enabled,timing,described", [(True, "Early downturn", True), (True, "None", False), (False, "Early downturn", False)])
def test_metadata_describes_a_downturn_exactly_when_it_changes_the_ending_portfolio(monkeypatch, enabled, timing, described):
    captured = []
    monkeypatch.setattr(mod, "generate_spending_comparison_report", captured.append)
    market = make_market_period_selection(equities=6, bonds=3)
    config = make_simulation(years_to_simulate=3, market_period_selection=market, rebalance_every_year=False, sequence_risk_enabled=enabled,
                             sequence_risk_timing=timing, sequence_risk_length="Medium", sequence_risk_depth="Moderate",
                             report_options={"spending_percentages": [100.0, 120.0]})
    mod.run_sim_spending_comparison_report(make_portfolio(equity_post=500, bond_post=500), make_portfolio(),
        make_person(age=70), make_person(), DynamicExpenses(), config)
    report = captured[0]
    note = report.report_metadata["Sequence Risk Note"]
    assert report.report_metadata["Projection Period"] == "2026-2029"
    steady = 500 * 1.06 ** 3 + 500 * 1.03 ** 3
    current = [case for case in report.comparison_cases if case["is_current_spending"]]
    ending = current[0]["deterministic_ending_portfolio"]
    if described:
        assert note.startswith("Sequence Risk: Early downturn, moderate severity, medium duration.")
        assert ending < 0.9 * steady
    else:
        assert note == ""
        assert ending == pytest.approx(steady, rel=1e-12)
