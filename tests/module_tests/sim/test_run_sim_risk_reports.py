from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from src.warpsimlab.sim import run_sim_risk_reports as mod
from src.warpsimlab.sim.engines.statsCollector import compute_depletion_statistics
from src.warpsimlab.sim.simulationObject import RunContext
from tests.architectural_helpers import make_person


def test_failure_statistics_counts_first_depletion_even_after_recovery():
    assets = np.array([[100, 110, 120], [100, 0, 10], [100, 20, -1], [0, 10, 20]])
    stats = mod._build_failure_statistics(compute_depletion_statistics(assets, [2025, 2026, 2027]))

    assert stats == {
        "Scenario Count": 4,
        "Portfolio Survived Count": 2,
        "Portfolio Depleted Count": 2,
        "Portfolio Survival Rate": 50,
        "Simulated Shortfall Rate": 50,
        "Earliest Portfolio Depletion Year": 2026,
        "Median Portfolio Depletion Year": 2026,
        "Latest Portfolio Depletion Year": 2027,
    }


def test_percentiles_use_each_year_across_paths():
    rows = mod._build_percentile_table([[0, 100], [100, 200]], [2025, 2026])
    assert rows == [
        {"Year": 2025, "10th Percentile": 10, "25th Percentile": 25, "Median": 50, "75th Percentile": 75, "90th Percentile": 90},
        {"Year": 2026, "10th Percentile": 110, "25th Percentile": 125, "Median": 150, "75th Percentile": 175, "90th Percentile": 190}]


def test_historical_ranking_breaks_depleted_ties_by_first_failure():
    assets = [[100, 0, 0], [100, 50, 0], [100, 100, 300], [100, 100, 200]]
    core = {"historical_window_start_year": [1929, 1930, 1980, -1],
            "historical_window_end_year": [1931, 1932, 1982, -1]}
    insights = mod._build_historical_insights(core, assets)
    assert insights["Best Indices"] == [2, 1, 0]
    assert insights["Worst Indices"] == [0, 1, 2]
    assert insights["Worst Retirement Years"][0]["Retirement Start Year"] == 1929
    assert insights["Worst Retirement Years"][0]["Historical Window End Year"] == 1931
    # Supplied end years replace the core's, which cover the configured horizon even when a death ends the plan early.
    insights = mod._build_historical_insights(core, assets, np.array([1930, 1931, 1981, -1]))
    ends = {row["Retirement Start Year"]: row["Historical Window End Year"] for row in insights["Best Retirement Years"]}
    assert ends == {1929: 1930, 1930: 1931, 1980: 1981}
    assert mod._build_historical_insights({}, assets) == {}


def test_projection_details_ages_and_return_years():
    couple, single = SimpleNamespace(second_person_enabled=True), SimpleNamespace(second_person_enabled=False)
    young, old = make_person(age=60, modeled_death_age=62), make_person(age=70, modeled_death_age=73)
    # The last death ends the projection: that year is a snapshot without returns. Ages stop at the age of death.
    assert mod._projection_details(couple, young, old, 3) == ({"Your Age": [60, 61, 62, ""], "Spouse Age": [70, 71, 72, 73]}, 2)
    # Another living person keeps every year a return year.
    assert mod._projection_details(couple, young, make_person(age=70), 3)[1] == 3
    # A disabled second person neither appears nor extends the plan.
    assert mod._projection_details(single, young, make_person(age=70), 2) == ({"Your Age": [60, 61, 62]}, 1)
    assert mod._projection_details(single, make_person(age=60, modeled_death_age=80), old, 3)[1] == 3


@pytest.mark.parametrize("runner,mode", [(mod.run_sim_monte_carlo_risk_report, "monte_carlo"), (mod.run_sim_historical_window_risk_report, "historical_windows")])
@pytest.mark.parametrize("failure_stage", [None, "pipeline", "report"])
def test_risk_runner_temporary_modes_restored(monkeypatch, scenario_builders, runner, mode, failure_stage):
    from src.warpsimlab.sim import simulation
    config = scenario_builders.make_config(include_realestate=True, calculate_simulated_shortfall_rate=True,
                                          show_simulated_shortfall_rate=True, sim_type="income_sim")
    before = vars(config).copy()
    run_context = RunContext(mc_seed=12345)
    def pipeline(*args, **kwargs):
        actual_config = args[5]
        assert actual_config is not config
        assert vars(config) == before
        assert actual_config.results_mode == "risk_analysis"
        assert actual_config.sim_type == "portfolio_sim"
        assert actual_config.risk_analysis_mode == mode
        assert actual_config.include_realestate is False
        # The pipeline supplies standard depletion statistics without annotating the report plot.
        assert actual_config.calculate_simulated_shortfall_rate is True
        assert actual_config.show_simulated_shortfall_rate is False
        assert kwargs == {"return_run_context": True, "balances_only": True}
        if failure_stage == "pipeline":
            raise RuntimeError("pipeline failed")
        return {"pipeline": True}, run_context
    def generate(result, actual_config, husband, wife, **kwargs):
        assert result == {"pipeline": True}
        assert actual_config is not config
        assert vars(config) == before
        assert kwargs["run_context"] is run_context
        assert kwargs["risk_analysis_mode"] == mode
        if failure_stage == "report":
            raise RuntimeError("report failed")
        return "risk.html"
    monkeypatch.setattr(simulation, "run_pipeline", pipeline)
    monkeypatch.setattr(mod, "_build_and_generate_risk_report", generate)
    if failure_stage:
        with pytest.raises(RuntimeError, match=failure_stage):
            runner(None, None, None, None, None, config)
    else:
        assert runner(None, None, None, None, None, config) == "risk.html"
    assert vars(config) == before


def test_report_assembly_selects_options_and_effective_horizon(monkeypatch, scenario_builders):
    config = scenario_builders.make_config(years_to_simulate=30,
        report_options={"monte_carlo_risk": {"include_csv": True}})
    assets = np.array([[100, 200], [100, 0]])
    pipeline = {"core": {"total_assets": assets, "year": np.array([[2025, 2026], [2025, 2026]])},
                "depletion_statistics": compute_depletion_statistics(assets, [2025, 2026])}
    monkeypatch.setattr(mod, "_build_risk_plot_assets", Mock(return_value={}))
    generate = Mock(return_value="risk.html")
    monkeypatch.setattr(mod, "generate_risk_report", generate)
    assert mod._build_and_generate_risk_report(pipeline, config, make_person(), make_person(), risk_analysis_mode="monte_carlo") == "risk.html"
    report = generate.call_args.args[0]
    assert report.report_options == {"include_csv": True}
    assert report.analysis_summary["Years Simulated"] == 1
    assert report.analysis_summary["Median Ending Portfolio"] == 100
    assert report.failure_statistics["Simulated Shortfall Rate"] == 50
    assert report.simulation_snapshot["Configured Years"] == 30
    # Equal path counts need no separate standard depletion result.
    assert "Standard Simulation Count" not in report.analysis_summary
    assert "Standard Portfolio Depletion Rate" not in report.analysis_summary


def test_monte_carlo_report_distinguishes_selected_simulations_from_standard_depletion(monkeypatch, scenario_builders):
    config = scenario_builders.make_config(years_to_simulate=2)
    years = [2025, 2026, 2027]
    # The report shows four selected paths; standard depletion used a different, six-path sample.
    report_assets = np.array([[100, 50, 0], [100, 110, 120], [100, 90, 80], [100, 70, 60]])
    standard_assets = np.array([[100, 50, 0], [100, 110, 120], [100, 0, 5], [100, -1, 0],
                                [100, 90, 80], [100, 70, 60]])
    pipeline = {"core": {"total_assets": report_assets, "year": np.array([years, years, years, years])},
                "depletion_statistics": compute_depletion_statistics(standard_assets, years)}
    monkeypatch.setattr(mod, "_build_risk_plot_assets", Mock(return_value={}))
    generate = Mock(return_value="risk.html")
    monkeypatch.setattr(mod, "generate_risk_report", generate)

    mod._build_and_generate_risk_report(pipeline, config, make_person(), make_person(), risk_analysis_mode="monte_carlo")
    report = generate.call_args.args[0]

    # Selected-count results use every report path.
    assert report.failure_statistics["Scenario Count"] == 4
    assert report.failure_statistics["Portfolio Depleted Count"] == 1
    assert report.analysis_summary["Scenario Count"] == 4
    assert report.analysis_summary["Simulated Shortfall Rate"] == 25
    # Standard depletion is reported separately from the pipeline statistics.
    assert report.analysis_summary["Standard Simulation Count"] == 6
    assert report.analysis_summary["Standard Portfolio Depletion Rate"] == 50


def test_historical_report_uses_pipeline_statistics_for_every_window(monkeypatch, scenario_builders):
    config = scenario_builders.make_config(years_to_simulate=2)
    years = [2025, 2026, 2027]
    assets = np.array([[100, 50, 0], [100, 110, 120], [100, 0, 5]])
    stats = compute_depletion_statistics(assets, years)
    pipeline = {"core": {"total_assets": assets, "year": np.array([years, years, years]),
                         "historical_window_start_year": np.array([1990, 1991, 1992]),
                         "historical_window_end_year": np.array([1992, 1993, 1994])},
                "depletion_statistics": stats}
    monkeypatch.setattr(mod, "_build_risk_plot_assets", Mock(return_value={}))
    generate = Mock(return_value="risk.html")
    monkeypatch.setattr(mod, "generate_risk_report", generate)

    mod._build_and_generate_risk_report(pipeline, config, make_person(), make_person(), risk_analysis_mode="historical_windows")
    report = generate.call_args.args[0]

    assert report.failure_statistics == mod._build_failure_statistics(stats)
    assert report.failure_statistics["Scenario Count"] == 3
    assert report.failure_statistics["Portfolio Depleted Count"] == 2
    assert report.failure_statistics["Simulated Shortfall Rate"] == pytest.approx(200 / 3)
    # The third window recovers after depleting in its first year and still counts as depleted then.
    worst = report.historical_insights["Worst Retirement Years"]
    assert [(row["Retirement Start Year"], row["Depletion Offset"]) for row in worst] == [(1992, 1), (1990, 2), (1991, None)]
    assert report.analysis_summary["Historical Window Count"] == 3
    assert report.analysis_summary["Earliest Simulation Start Year"] == 1990
    assert report.analysis_summary["Latest Simulation Start Year"] == 1992
    assert "Standard Simulation Count" not in report.analysis_summary


def test_plot_failures_become_warnings_and_use_safe_asset_path(monkeypatch, tmp_path):
    monkeypatch.setattr(mod, "_get_report_output_folder", lambda: str(tmp_path))
    portfolio = Mock(side_effect=OSError("plot unavailable"))
    historical = Mock(side_effect=ValueError("missing history"))
    monkeypatch.setattr(mod, "save_portfolio_projection_report_plot", portfolio)
    monkeypatch.setattr(mod, "save_historical_window_highlight_report_plot", historical)
    warnings = []
    result = mod._build_risk_plot_assets({"years_list": [2025], "portfolio_plot_data": {}, "core": {"total_assets": [[1]]}},
        {"Report ID": "report:/id"}, SimpleNamespace(risk_analysis_mode="historical_windows"), None, None, warnings, {"Best Indices": [0]})
    assert result == {}
    assert len(warnings) == 2
    assert "plot unavailable" in warnings[0] and "missing history" in warnings[1]
    assert portfolio.call_args.kwargs["output_folder"] == str(tmp_path / "risk_report_report__id_assets")
