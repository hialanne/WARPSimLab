"""Run preparation has one owner per independent financial core execution."""

from collections import Counter
from copy import deepcopy

import numpy as np
import pytest

from src.warpsimlab.sim import run_sim_core, run_sim_risk_reports
from src.warpsimlab.sim.engines import diagnosticEngine, medicareEngine, monteCarloEngine, portfolioEngine, taxEngine
from src.warpsimlab.sim.simulation import run_pipeline
from src.warpsimlab.sim.simulationObject import RunContext
from tests.architectural_helpers import assert_tree_equal, make_execution_case


@pytest.mark.parametrize("correlated", [False, True])
@pytest.mark.parametrize("bulk_paths_available", [True, False])
def test_core_owns_one_advancing_rng_and_prepares_once(monkeypatch, correlated, bulk_paths_available):
    case = make_execution_case(results_mode="risk_analysis", use_correlated_returns=correlated)
    preparations, bulk_preparations, paths, normal_calls = [], [], [], []
    counts = Counter()
    original_rng = np.random.default_rng
    original_generate = monteCarloEngine.generate_market_path
    original_prepare = monteCarloEngine.prepare_market_path_sampling
    original_prepare_paths = monteCarloEngine.prepare_monte_carlo_paths

    class RecordingGenerator:
        def __init__(self, seed):
            self.generator = original_rng(seed)
            self.bit_generator = self.generator.bit_generator

        def normal(self, *args, **kwargs):
            normal_calls.append((self, args, kwargs.copy()))
            return self.generator.normal(*args, **kwargs)

    def prepare(config, run_context=None):
        preparations.append(run_context)
        return original_prepare(config, run_context=run_context)

    def prepare_paths(config, num_sims, years_to_simulate, run_context):
        bulk_preparations.append((run_context, run_context.mc_rng, num_sims))
        if not bulk_paths_available:
            return None
        return original_prepare_paths(config, num_sims, years_to_simulate, run_context)

    def generate(config, years_to_simulate, sim_index=None, run_context=None):
        paths.append((run_context, run_context.mc_rng, sim_index))
        return original_generate(config, years_to_simulate, sim_index, run_context=run_context)

    def count_preparation(module, name):
        original = getattr(module, name)

        def counted(*args, **kwargs):
            counts[name] += 1
            return original(*args, **kwargs)

        monkeypatch.setattr(module, name, counted)

    monkeypatch.setattr(monteCarloEngine.np.random, "default_rng", RecordingGenerator)
    monkeypatch.setattr(monteCarloEngine, "prepare_market_path_sampling", prepare)
    monkeypatch.setattr(monteCarloEngine, "prepare_monte_carlo_paths", prepare_paths)
    monkeypatch.setattr(monteCarloEngine, "generate_market_path", generate)
    count_preparation(monteCarloEngine, "build_covariance_matrix")
    count_preparation(taxEngine, "prepare_tax_run_context")
    count_preparation(medicareEngine, "prepare_medicare_run_context")
    first, first_run = run_pipeline(**case, return_run_context=True)
    second, second_run = run_pipeline(**case, return_run_context=True)
    assert first_run is not second_run
    assert preparations == [first_run, second_run]
    path_count = case["sim_config"].num_sims
    years = case["sim_config"].years_to_simulate
    assert bulk_preparations == [(first_run, first_run.mc_rng, path_count), (second_run, second_run.mc_rng, path_count)]
    assert first_run.mc_rng is not second_run.mc_rng
    if bulk_paths_available:
        assert paths == []
        # One vectorized equities/bonds/cash draw per run; real estate is not sampled.
        draws_per_run, draw_shape = 1, (path_count, years, 3)
    else:
        assert len(paths) == 2 * path_count
        for index, run in enumerate((first_run, second_run)):
            selected = paths[index * path_count:(index + 1) * path_count]
            assert all(context is run and rng is run.mc_rng for context, rng, _ in selected)
            assert [path_index for _, _, path_index in selected] == list(range(path_count))
        # One vectorized equities/bonds/cash draw per path; real estate is not sampled.
        draws_per_run, draw_shape = path_count, (years, 3)
    assert counts["prepare_tax_run_context"] == 2
    assert counts["prepare_medicare_run_context"] == 2
    assert counts["build_covariance_matrix"] == 2 * correlated
    expected_generators = [first_run.mc_rng] * draws_per_run + [second_run.mc_rng] * draws_per_run
    assert [generator for generator, _, _ in normal_calls] == expected_generators
    if correlated:
        assert all(args == () and kwargs == {"size": draw_shape} for _, args, kwargs in normal_calls)
    else:
        for _, args, kwargs in normal_calls:
            assert args == ()
            assert kwargs.keys() == {"loc", "scale", "size"}
            assert kwargs["size"] == draw_shape
            # Execution-case arithmetic means and sample deviations, as decimal fractions.
            np.testing.assert_array_equal(kwargs["loc"], [0.07, 0.03, 0.01])
            np.testing.assert_array_equal(kwargs["scale"], [0.14, 0.04, 0.005])
    assert first.keys() == second.keys()
    for key in first:
        if key == "portfolio_plot_data":
            assert_tree_equal(vars(first[key]), vars(second[key]))
        else:
            assert_tree_equal(first[key], second[key])
    assert not any(name.startswith(("_mc_", "_hist_", "_post_tax_")) for name in vars(case["sim_config"]))


def test_secondary_cores_have_independent_contexts(monkeypatch):
    contexts = []
    original = run_sim_core.RunContext

    def create():
        context = original()
        contexts.append(context)
        return context

    monkeypatch.setattr(run_sim_core, "RunContext", create)
    # A deterministic projection runs the baseline, the depletion core and three overlay cores.
    case = make_execution_case(results_mode="fill", overlay_tax_impacts=True,
        overlay_fund_expense_impacts=True, calculate_simulated_shortfall_rate=True)
    result, baseline = run_pipeline(**case, return_run_context=True)
    assert len(contexts) == 5
    assert baseline is contexts[0]
    assert len({id(context) for context in contexts}) == 5
    # Only the depletion core samples Monte Carlo paths; deterministic cores never hold a generator.
    assert isinstance(contexts[1].mc_rng, np.random.Generator)
    assert [context.mc_rng for context in contexts[:1] + contexts[2:]] == [None] * 4
    assert all(context.mc_seed == monteCarloEngine.MONTE_CARLO_SEED for context in contexts)
    assert hasattr(result["portfolio_plot_data"], "median_without_taxes_or_fund_expenses")


def test_allocation_and_normalized_yields_keep_configuration_independent(monkeypatch):
    case = make_execution_case(sim_initial_allocation_mode="original-allocation", post_tax_equity_dividend_yield=-0.01)
    config = case["sim_config"]
    initial = deepcopy(vars(config))
    initialized = []
    original = portfolioEngine.create_sim_portfolio

    def create(portfolio, sim_config=None, run_context=None):
        result = original(portfolio, sim_config, run_context=run_context)
        assert result.eq_pre == portfolio.equity_pre
        assert result.bd_pre == portfolio.bond_pre
        assert result.cs_pre == portfolio.cash_pre
        initialized.append((run_context, result))
        return result

    monkeypatch.setattr(portfolioEngine, "create_sim_portfolio", create)
    _, first = run_pipeline(**case, return_run_context=True)
    assert_tree_equal(vars(config), initial)
    config.include_realestate = False
    changed = deepcopy(vars(config))
    _, second = run_pipeline(**case, return_run_context=True)
    assert_tree_equal(vars(config), changed)
    assert first is not second
    assert any(context is first for context, _ in initialized)
    assert any(context is second for context, _ in initialized)
    assert len({id(portfolio) for _, portfolio in initialized}) == len(initialized)
    # Bond and cash interest now derive from realized returns; only the dividend yield is normalized.
    for run in (first, second):
        assert run.post_tax_equity_dividend_yield_normalized == 0.0
    first.post_tax_equity_dividend_yield_normalized = 0.99
    assert second.post_tax_equity_dividend_yield_normalized == 0.0
    assert config.post_tax_equity_dividend_yield == -0.01


def test_standalone_market_preparation_returns_explicit_context_and_report_seed():
    config = make_execution_case(results_mode="risk_analysis")["sim_config"]
    run = monteCarloEngine.prepare_market_path_sampling(config)
    assert isinstance(run, RunContext)
    first = monteCarloEngine.generate_market_path(config, 3, run_context=run)
    second = monteCarloEngine.generate_market_path(config, 3, run_context=run)
    assert not np.array_equal(first["eq"], second["eq"])
    snapshot = run_sim_risk_reports._build_simulation_snapshot(config, "Monte Carlo", 2, 3, run_context=run)
    assert snapshot["Random Seed"] == run.mc_seed
    assert not hasattr(config, "_mc_seed")


def test_run_diagnostics_preserve_prepared_state_and_exclude_rng(diagnostic_home):
    config = make_execution_case(results_mode="risk_analysis")["sim_config"]
    run = monteCarloEngine.prepare_market_path_sampling(config)
    path = diagnosticEngine._write_diagnostic_report("test", config, {}, [], run_context=run)
    assert path is not None
    report = path.read_text(encoding="utf-8")
    assert "Run Context" in report
    assert f"mc_seed: {run.mc_seed}" in report
    assert "mc_means:" in report
    assert "mc_rng:" not in report
