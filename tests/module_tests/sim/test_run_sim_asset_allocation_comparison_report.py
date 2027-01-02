from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
from src.warpsimlab.sim import run_sim_asset_allocation_comparison_report as mod
from src.warpsimlab.sim.engines.portfolioEngine import compute_portfolio_asset_values
from src.warpsimlab.sim.engines.statsCollector import compute_depletion_statistics
from src.warpsimlab.utils.constants import MONTE_CARLO_COMPARISON_RUNS, MONTE_CARLO_DEPLETION_RUNS
from tests.architectural_helpers import make_market_period_selection, make_person, make_portfolio, make_simulation


def test_compute_portfolio_asset_values_combines_all_account_types():
    portfolio = SimpleNamespace(
        equity_pre=100.0,
        equity_post=200.0,
        equity_roth=300.0,
        hsa_equity=400.0,
        bond_pre=10.0,
        bond_post=20.0,
        bond_roth=30.0,
        hsa_bond=40.0,
        cash_pre=1.0,
        cash_post=2.0,
        cash_roth=3.0,
        hsa_cash=4.0,
    )

    equity, bonds, cash = compute_portfolio_asset_values({"husband": portfolio})

    assert equity == pytest.approx(1000.0)
    assert bonds == pytest.approx(100.0)
    assert cash == pytest.approx(10.0)


def test_compute_portfolio_asset_values_empty_household_returns_zeroes():
    assert compute_portfolio_asset_values({}) == [0.0, 0.0, 0.0]


def test_current_household_allocation_single_person():
    portfolios = {
        "husband": SimpleNamespace(
            equity_pre=60.0,
            bond_pre=30.0,
            cash_pre=10.0,
        ),
    }

    result = mod._current_household_allocation(portfolios)

    assert result["equity"] == pytest.approx(0.60)
    assert result["bonds"] == pytest.approx(0.30)
    assert result["cash"] == pytest.approx(0.10)


def test_current_household_allocation_combines_couple():
    portfolios = {
        "husband": SimpleNamespace(
            equity_pre=60.0,
            bond_pre=30.0,
            cash_pre=10.0,
        ),
        "wife": SimpleNamespace(
            equity_pre=40.0,
            bond_pre=30.0,
            cash_pre=30.0,
        ),
    }

    result = mod._current_household_allocation(portfolios)

    assert result["equity"] == pytest.approx(0.50)
    assert result["bonds"] == pytest.approx(0.30)
    assert result["cash"] == pytest.approx(0.20)


def test_current_household_allocation_empty_portfolio_defaults_to_cash():
    result = mod._current_household_allocation({"husband": SimpleNamespace()})

    assert result["equity"] == pytest.approx(0.0)
    assert result["bonds"] == pytest.approx(0.0)
    assert result["cash"] == pytest.approx(1.0)


def test_derive_allocation_preserves_existing_bond_cash_ratio():
    current_allocation = {
        "equity": 0.60,
        "bonds": 0.30,
        "cash": 0.10,
    }

    result = mod._derive_allocation(
        0.50,
        current_allocation,
    )

    assert result["equity"] == pytest.approx(0.50)
    assert result["bonds"] == pytest.approx(0.375)
    assert result["cash"] == pytest.approx(0.125)

    assert (
        result["equity"]
        + result["bonds"]
        + result["cash"]
    ) == pytest.approx(1.0)


def test_derive_allocation_all_equity_accepts_100_percent_equity():
    current_allocation = {
        "equity": 1.0,
        "bonds": 0.0,
        "cash": 0.0,
    }

    result = mod._derive_allocation(
        1.0,
        current_allocation,
    )

    assert result == {
        "equity": 1.0,
        "bonds": 0.0,
        "cash": 0.0,
    }


def test_derive_allocation_all_equity_cannot_invent_bond_cash_split():
    current_allocation = {
        "equity": 1.0,
        "bonds": 0.0,
        "cash": 0.0,
    }

    with pytest.raises(
        ValueError,
        match="contains no bonds or cash",
    ):
        mod._derive_allocation(
            0.80,
            current_allocation,
        )


def test_build_case_result_uses_shared_monte_carlo_depletion_statistics():
    allocation = {"equity": 0.6, "bonds": 0.3, "cash": 0.1}
    deterministic_result = {"core": {"total_assets": np.array([[100.0, 90.0, 70.0]])}}
    mc_assets = np.array([[100.0, 50.0, 0.0], [100.0, 120.0, 140.0], [100.0, 80.0, 60.0]])
    plot_data = SimpleNamespace(years=np.array([0.0, 1.0, 2.0]))
    mc_result = {
        "core": {"total_assets": mc_assets},
        "depletion_statistics": compute_depletion_statistics(mc_assets, [2026, 2027, 2028]),
        "portfolio_plot_data": plot_data,
    }

    result = mod._build_case_result(allocation, deterministic_result, mc_result,
        is_current_allocation=True, highlight_only=False)

    assert result["equity_percentage"] == pytest.approx(60.0)
    assert result["bond_percentage"] == pytest.approx(30.0)
    assert result["cash_percentage"] == pytest.approx(10.0)
    assert result["is_current_allocation"] is True
    assert result["highlight_only"] is False
    assert result["deterministic_ending_portfolio"] == pytest.approx(70.0)
    assert result["depletion"] is mc_result["depletion_statistics"]
    assert result["depletion"]["depleted_count"] == 1
    assert result["depletion"]["depletion_percent"] == pytest.approx(100.0 / 3.0)
    assert result["ending_portfolio"]["minimum"] == pytest.approx(0.0)
    assert result["ending_portfolio"]["median"] == pytest.approx(60.0)
    assert result["ending_portfolio"]["maximum"] == pytest.approx(140.0)
    assert result["portfolio_plot_data"] is plot_data


def test_find_plot_cases_selects_current_and_plus_minus_20_cases():
    current = {"equity_percentage": 60.0, "is_current_allocation": True}
    cases = [
        {"equity_percentage": 20.0, "is_current_allocation": False},
        {"equity_percentage": 40.0, "is_current_allocation": False},
        current,
        {"equity_percentage": 80.0, "is_current_allocation": False},
    ]

    result = mod._find_plot_cases(
        cases,
        current_equity_percentage=60.0,
    )

    assert result["minus_20"]["equity_percentage"] == pytest.approx(40.0)
    assert result["plus_20"]["equity_percentage"] == pytest.approx(80.0)
    assert result["current"] is current


def test_find_plot_cases_reports_missing_plot_case(diagnostic_home):
    from src.warpsimlab.sim.engines.diagnosticEngine import WARPSimLabInternalError

    cases = [
        {"equity_percentage": 40.0, "is_current_allocation": False},
        {"equity_percentage": 60.0, "is_current_allocation": True},
    ]

    with pytest.raises(WARPSimLabInternalError, match="Missing asset allocation plot case"):
        mod._find_plot_cases(cases, current_equity_percentage=60.0)


def test_build_shared_plot_limits_uses_all_three_monte_carlo_cases():
    plot_cases = {
        "minus_20": {
            "portfolio_plot_data": SimpleNamespace(
                years=np.array([0.0, 1.0, 2.0]),
                percentiles={
                    "pct99": np.array([100.0, 200.0, 300.0]),
                },
            )
        },
        "current": {
            "portfolio_plot_data": SimpleNamespace(
                years=np.array([0.0, 1.0, 2.0]),
                percentiles={
                    "pct99": np.array([100.0, 400.0, 500.0]),
                },
            )
        },
        "plus_20": {
            "portfolio_plot_data": SimpleNamespace(
                years=np.array([0.0, 1.0, 2.0]),
                percentiles={
                    "pct99": np.array([150.0, 250.0, 350.0]),
                },
            )
        },
    }

    result = mod._build_shared_plot_limits(
        plot_cases
    )

    assert result["x_min"] == pytest.approx(0.0)
    assert result["x_max"] == pytest.approx(2.0)
    assert result["y_min"] == pytest.approx(0.0)
    assert result["y_max"] == pytest.approx(525.0)


def test_run_report_distinguishes_current_and_alternative_monte_carlo_counts(monkeypatch, scenario_builders):
    calls = []

    def fake_run_pipeline(*args, **kwargs):
        sim_config = args[5]
        calls.append({"husband_portfolio": args[0], "wife_portfolio": args[1], "sim_config": sim_config,
                      "kwargs": kwargs})
        total_assets = np.array([[100.0, 90.0, 80.0]])
        depletion_statistics = None
        if sim_config.results_mode == "risk_analysis":
            total_assets = np.array([[100.0, 50.0, 0.0], [100.0, 110.0, 120.0]])
            depletion_statistics = {"scenario_count": sim_config.num_sims}
        return {"years": 2, "core": {"total_assets": total_assets}, "depletion_statistics": depletion_statistics,
                "portfolio_plot_data": SimpleNamespace(num_sims=sim_config.num_sims)}

    captured = {}

    def fake_plots(**kwargs):
        captured["plot_cases"] = list(kwargs["cases"])
        return {}

    def fake_generate(report_data):
        captured["report_data"] = report_data
        return "allocation.html"

    monkeypatch.setattr(mod, "run_pipeline", fake_run_pipeline)
    monkeypatch.setattr(mod, "_generate_allocation_plots", fake_plots)
    monkeypatch.setattr(mod, "generate_asset_allocation_comparison_report", fake_generate)

    husband_portfolio = make_portfolio(equity_pre=60.0, bond_pre=30.0, cash_pre=10.0)
    wife_portfolio = make_portfolio(equity_pre=1000.0)
    config = scenario_builders.make_config(num_sims=5000, include_realestate=True, second_person_enabled=False,
        report_options={"equity_percentages": [40.0, 60.0, 80.0]})

    result = mod.run_sim_asset_allocation_comparison_report(husband_portfolio, wife_portfolio, None, None, None, config)
    assert result == "allocation.html"

    # Current 60% plus requested 40% and 80%; the duplicate 60% request does not add a case.
    assert len(calls) == 6
    expected_equity = [60.0, 40.0, 80.0]
    for index in range(3):
        deterministic = calls[2 * index]
        monte_carlo = calls[2 * index + 1]
        is_current = index == 0

        # The allocation comparison uses only deterministic portfolio balances.
        assert deterministic["kwargs"] == {"force_num_sims": 1, "balances_only": True, "build_plot_data": False}
        assert deterministic["sim_config"].results_mode == "fill"
        assert deterministic["sim_config"].sim_initial_allocation_mode == "original-allocation"

        expected_sims = MONTE_CARLO_COMPARISON_RUNS
        if is_current:
            expected_sims = MONTE_CARLO_DEPLETION_RUNS

        mc_config = monte_carlo["sim_config"]
        # Only the Monte Carlo execution supplies the allocation plots, so it keeps the default plot data.
        assert monte_carlo["kwargs"] == {"depletion_num_sims": expected_sims, "balances_only": True}
        assert mc_config.num_sims == expected_sims
        assert mc_config.results_mode == "risk_analysis"
        assert mc_config.risk_analysis_mode == "monte_carlo"
        assert mc_config.calculate_simulated_shortfall_rate is True
        assert mc_config.include_realestate is False

        # Both executions of a case use the same allocated portfolio copy.
        case_portfolio = deterministic["husband_portfolio"]
        assert monte_carlo["husband_portfolio"] is case_portfolio
        assert case_portfolio is not husband_portfolio
        equity, bonds, cash = compute_portfolio_asset_values({"husband": case_portfolio})
        assert 100.0 * equity / (equity + bonds + cash) == pytest.approx(expected_equity[index])

        # The spouse is ignored when the second person is disabled.
        assert deterministic["wife_portfolio"] is None
        assert monte_carlo["wife_portfolio"] is None

    cases = captured["report_data"].comparison_cases
    equity_percentages = []
    current_flags = []
    depletion_counts = []
    for case in cases:
        equity_percentages.append(case["equity_percentage"])
        current_flags.append(case["is_current_allocation"])
        depletion_counts.append(case["depletion"]["scenario_count"])
    assert equity_percentages == pytest.approx([40.0, 60.0, 80.0])
    assert current_flags == [False, True, False]
    assert depletion_counts == [100, 250, 100]
    assert captured["report_data"].current_allocation["equity_percentage"] == pytest.approx(60.0)

    # The caller's portfolio and configuration are unchanged.
    assert husband_portfolio.equity_pre == 60.0
    assert husband_portfolio.bond_pre == 30.0
    assert config.num_sims == 5000
    assert config.include_realestate is True


@pytest.mark.parametrize("rebalance", [True, False])
def test_ending_portfolio_compounds_geometric_means_and_metadata_describes_the_run(monkeypatch, rebalance):
    captured = []
    monkeypatch.setattr(mod, "_generate_allocation_plots", lambda **kwargs: {})
    monkeypatch.setattr(mod, "generate_asset_allocation_comparison_report", captured.append)
    market = make_market_period_selection(equities=6, bonds=3, cash=1, inflation=2, arithmetic_means=dict(equities=8))
    config = make_simulation(years_to_simulate=3, market_period_selection=market, rebalance_every_year=rebalance, inflation_delta=0.01,
                             report_options={"equity_percentages": [20]})
    mod.run_sim_asset_allocation_comparison_report(make_portfolio(equity_post=500, bond_post=400, cash_post=100), make_portfolio(),
                                                   make_person(age=70), make_person(), DynamicExpenses(), config)
    report = captured[0]
    # The 20% request is shown in the table. 30% and 70% are only highlights.
    assert [(round(case["equity_percentage"], 9), case["highlight_only"]) for case in report.comparison_cases] == [
        (20, False), (30, True), (50, False), (70, True)]
    for case in report.comparison_cases:
        stocks = case["equity_percentage"] / 100
        # Everything outside stocks keeps the current 4 to 1 split between bonds and cash.
        weights = (stocks, 0.8 * (1 - stocks), 0.2 * (1 - stocks))
        assert (case["bond_percentage"], case["cash_percentage"]) == pytest.approx((100 * weights[1], 100 * weights[2]))
        if rebalance:
            growth = (weights[0] * 1.06 + weights[1] * 1.03 + weights[2] * 1.01) ** 3
        else:
            growth = weights[0] * 1.06 ** 3 + weights[1] * 1.03 ** 3 + weights[2] * 1.01 ** 3
        assert case["deterministic_ending_portfolio"] == pytest.approx(1_000 * growth, rel=1e-12)
    metadata = report.report_metadata
    assert metadata["Projection Period"] == "2026-2029"
    assert metadata["Market Statistics"] == market["statistics"] and metadata["Market Adjustments"] == market["adjustments"]
    assert (metadata["Inflation Delta"], metadata["Annual Rebalancing"], metadata["Spending Mode"]) == (0.01, rebalance, "Expense Mode")
    assert (metadata["Fund Expenses Enabled"], metadata["Fund Expense Rate"]) == (False, 0.0)


@pytest.mark.parametrize("enabled,timing,described", [(True, "Early downturn", True), (True, "None", False), (False, "Early downturn", False)])
def test_metadata_describes_a_downturn_exactly_when_it_changes_the_ending_portfolio(monkeypatch, enabled, timing, described):
    captured = []
    monkeypatch.setattr(mod, "_generate_allocation_plots", lambda **kwargs: {})
    monkeypatch.setattr(mod, "generate_asset_allocation_comparison_report", captured.append)
    market = make_market_period_selection(equities=6, bonds=3)
    config = make_simulation(years_to_simulate=3, market_period_selection=market, rebalance_every_year=False, sequence_risk_enabled=enabled,
                             sequence_risk_timing=timing, sequence_risk_length="Medium", sequence_risk_depth="Moderate",
                             report_options={"equity_percentages": [20]})
    mod.run_sim_asset_allocation_comparison_report(make_portfolio(equity_post=500, bond_post=500), make_portfolio(),
        make_person(age=70), make_person(), DynamicExpenses(), config)
    report = captured[0]
    note = report.report_metadata["Sequence Risk Note"]
    assert report.report_metadata["Projection Period"] == "2026-2029"
    steady = 500 * 1.06 ** 3 + 500 * 1.03 ** 3
    current = [case for case in report.comparison_cases if case["is_current_allocation"]]
    ending = current[0]["deterministic_ending_portfolio"]
    if described:
        assert note.startswith("Sequence Risk: Early downturn, moderate severity, medium duration.")
        assert ending < 0.9 * steady
    else:
        assert note == ""
        assert ending == pytest.approx(steady, rel=1e-12)


@pytest.mark.parametrize("current,keys", [(0.0, {"current", "plus_20"}), (100.0, {"current", "minus_20"}), (60.0, {"current", "minus_20", "plus_20"})])
def test_allocation_plots_do_not_repeat_the_current_allocation(monkeypatch, tmp_path, scenario_builders, current, keys):
    saved = []
    monkeypatch.setattr(mod, "get_report_output_folder", lambda: str(tmp_path))
    monkeypatch.setattr(mod, "save_portfolio_projection_report_plot", lambda **kwargs: saved.append(kwargs["filename"]) or kwargs["filename"])
    plot_data = SimpleNamespace(years=np.array([0.0, 1.0]), percentiles={"pct99": np.array([100.0, 200.0])})
    cases = []
    for equity in sorted({max(0.0, current - 20), current, min(100.0, current + 20)}):
        cases.append({"equity_percentage": equity, "is_current_allocation": equity == current, "portfolio_plot_data": plot_data})
    assets = mod._generate_allocation_plots(cases, current, scenario_builders.make_config(), None, None, "id")
    assert set(assets) == keys
    assert len(saved) == len(keys)
    assert len({asset["equity_percentage"] for asset in assets.values()}) == len(keys)
