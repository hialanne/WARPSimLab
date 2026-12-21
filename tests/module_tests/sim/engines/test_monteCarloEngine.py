from __future__ import annotations

from src.warpsimlab.sim.simulationObject import RunContext

from types import SimpleNamespace

import numpy as np
import pytest

from src.warpsimlab.sim.engines import monteCarloEngine
from tests.architectural_helpers import make_market_period_selection


# Distinct arithmetic and geometric means identify which statistic each simulation mode uses (percent).
GEOMETRIC_MEANS = dict(equities=8.0, bonds=3.5, cash=1.5, real_estate=4.5, inflation=2.4)
ARITHMETIC_MEANS = dict(equities=10.0, bonds=4.0, cash=2.0, real_estate=5.0, inflation=2.6)
STANDARD_DEVIATIONS = dict(equities=15.0, bonds=7.0, cash=1.0, real_estate=10.0, inflation=1.5)
# Series order: equities, bonds, cash, real estate, inflation. Real estate and inflation entries must be ignored.
CORRELATIONS = [[1.00, -0.20, 0.00, 0.55, -0.30], [-0.20, 1.00, 0.20, 0.10, -0.20], [0.00, 0.20, 1.00, 0.05, 0.35],
                [0.55, 0.10, 0.05, 1.00, 0.10], [-0.30, -0.20, 0.35, 0.10, 1.00]]


def make_config(**overrides):
    selection = make_market_period_selection(**GEOMETRIC_MEANS, arithmetic_means=ARITHMETIC_MEANS,
                                             standard_deviations=STANDARD_DEVIATIONS, correlation_matrix=CORRELATIONS)
    values = dict(results_mode="risk_analysis", sim_type="portfolio_sim", risk_analysis_mode="monte_carlo",
                  use_correlated_returns=True, inflation_delta=0.0, market_period_selection=selection)
    values.update(overrides)
    return SimpleNamespace(**values)


def test_prepare_market_path_sampling_uses_arithmetic_means_sample_deviations_and_asset_correlations():
    run_context = RunContext()
    monteCarloEngine.prepare_market_path_sampling(make_config(), run_context=run_context)

    np.testing.assert_allclose(run_context.mc_means, [0.10, 0.04, 0.02], rtol=0, atol=1e-15)
    np.testing.assert_allclose(run_context.mc_std_devs, [0.15, 0.07, 0.01], rtol=0, atol=1e-15)
    # Independently expected covariance: sd_i * sd_j * rho_ij for equities, bonds and cash only.
    expected_cov = np.array([[0.15 * 0.15, 0.15 * 0.07 * -0.20, 0.0], [0.15 * 0.07 * -0.20, 0.07 * 0.07, 0.07 * 0.01 * 0.20],
                             [0.0, 0.07 * 0.01 * 0.20, 0.01 * 0.01]])
    assert run_context.mc_cov_matrix.shape == (3, 3)
    np.testing.assert_allclose(run_context.mc_cov_matrix, expected_cov, rtol=1e-12, atol=1e-15)
    assert run_context.mc_cholesky.shape == (3, 3)
    np.testing.assert_allclose(run_context.mc_cholesky @ run_context.mc_cholesky.T, expected_cov, rtol=1e-12, atol=1e-15)
    assert run_context.mc_seed == monteCarloEngine.MONTE_CARLO_SEED


def test_prepare_market_path_sampling_uses_geometric_means_for_deterministic_returns_and_constant_inflation():
    run_context = RunContext()
    monteCarloEngine.prepare_market_path_sampling(make_config(results_mode="fill", inflation_delta=0.01), run_context=run_context)

    assert run_context.deterministic_eq_return == pytest.approx(0.08, abs=1e-15)
    assert run_context.deterministic_bd_return == pytest.approx(0.035, abs=1e-15)
    assert run_context.deterministic_cs_return == pytest.approx(0.015, abs=1e-15)
    assert run_context.deterministic_re_return == pytest.approx(0.045, abs=1e-15)
    # Constant inflation is the geometric mean plus the Scenario Explorer decimal delta.
    assert run_context.constant_inflation_rate == pytest.approx(0.024 + 0.01, abs=1e-15)
    assert run_context.mc_means is None
    assert run_context.mc_std_devs is None
    assert run_context.mc_cov_matrix is None
    assert run_context.mc_cholesky is None
    assert run_context.mc_rng is None


def test_prepare_market_path_sampling_uncorrelated_leaves_covariance_unset():
    run_context = RunContext()
    monteCarloEngine.prepare_market_path_sampling(make_config(use_correlated_returns=False), run_context=run_context)

    np.testing.assert_allclose(run_context.mc_means, [0.10, 0.04, 0.02], rtol=0, atol=1e-15)
    np.testing.assert_allclose(run_context.mc_std_devs, [0.15, 0.07, 0.01], rtol=0, atol=1e-15)
    assert run_context.mc_cov_matrix is None
    assert run_context.mc_cholesky is None


def test_generate_market_path_non_risk_returns_constant_geometric_means_including_real_estate():
    run_context = RunContext()
    sim_config = make_config(results_mode="fill")
    monteCarloEngine.prepare_market_path_sampling(sim_config, run_context=run_context)

    path = monteCarloEngine.generate_market_path(sim_config, 5, run_context=run_context)

    assert set(path) == {"eq", "bd", "cs", "re"}
    for key, expected in (("eq", 0.08), ("bd", 0.035), ("cs", 0.015), ("re", 0.045)):
        assert path[key].shape == (6,)
        assert path[key][0] == 0.0
        np.testing.assert_allclose(path[key][1:], expected, rtol=0, atol=1e-15)


@pytest.mark.parametrize("correlated", [True, False])
def test_generate_market_path_monte_carlo_samples_three_assets_and_excludes_real_estate(correlated):
    run_context = RunContext()
    sim_config = make_config(use_correlated_returns=correlated)
    monteCarloEngine.prepare_market_path_sampling(sim_config, run_context=run_context)

    path = monteCarloEngine.generate_market_path(sim_config, 7, run_context=run_context)

    for key in ("eq", "bd", "cs"):
        assert path[key].shape == (8,)
        assert path[key][0] == 0.0
        assert np.all(np.isfinite(path[key][1:]))
        assert np.all(path[key][1:] > -1.0)
    np.testing.assert_array_equal(path["re"], np.zeros(8))


def test_correlated_monte_carlo_draws_follow_seeded_cholesky_transform():
    run_context = RunContext()
    sim_config = make_config()
    monteCarloEngine.prepare_market_path_sampling(sim_config, run_context=run_context)

    path = monteCarloEngine.generate_market_path(sim_config, 4, run_context=run_context)

    # Independent reconstruction from the documented seed, means, deviations and correlations.
    deviations = np.array([0.15, 0.07, 0.01])
    correlations = np.array([[1.0, -0.2, 0.0], [-0.2, 1.0, 0.2], [0.0, 0.2, 1.0]])
    factor = np.linalg.cholesky(np.outer(deviations, deviations) * correlations)
    normals = np.random.default_rng(monteCarloEngine.MONTE_CARLO_SEED).normal(size=(4, 3))
    expected = normals @ factor.T + np.array([0.10, 0.04, 0.02])
    np.testing.assert_allclose(np.column_stack([path["eq"][1:], path["bd"][1:], path["cs"][1:]]), expected, rtol=1e-12, atol=1e-15)


def test_monte_carlo_sampling_resamples_annual_vectors_below_total_loss():
    run_context = RunContext()
    # A -150% equity mean forces rejection; resampled vectors must stay above -100%.
    selection = make_market_period_selection(equities=-150.0, standard_deviations=dict(equities=60.0, bonds=1.0, cash=1.0))
    sim_config = make_config(use_correlated_returns=False, market_period_selection=selection)
    monteCarloEngine.prepare_market_path_sampling(sim_config, run_context=run_context)

    path = monteCarloEngine.generate_market_path(sim_config, 5, run_context=run_context)

    assert np.all(path["eq"][1:] >= -1.0)


def test_prepare_market_path_sampling_rejects_independent_annual_sampling():
    run_context = RunContext()
    sim_config = make_config(risk_analysis_mode="independentAnnualSampling", use_correlated_returns=False)

    with pytest.raises(ValueError, match="Unsupported risk_analysis_mode: independentAnnualSampling"):
        monteCarloEngine.prepare_market_path_sampling(sim_config, run_context=run_context)


def test_generate_market_path_rejects_unsupported_risk_mode():
    run_context = RunContext()
    sim_config = make_config(risk_analysis_mode="independentAnnualSampling", use_correlated_returns=False)

    with pytest.raises(ValueError, match="Unsupported risk_analysis_mode: independentAnnualSampling"):
        monteCarloEngine.generate_market_path(sim_config, 4, run_context=run_context)


def test_generate_market_path_requires_prepared_sampling_data(diagnostic_home):
    run_context = RunContext()
    sim_config = make_config(use_correlated_returns=False)

    with pytest.raises(RuntimeError, match="Monte Carlo sampling data not prepared"):
        monteCarloEngine.generate_market_path(sim_config, years_to_simulate=3, run_context=run_context)


def test_generate_market_path_correlated_requires_prepared_cholesky(diagnostic_home):
    run_context = RunContext()
    sim_config = make_config(use_correlated_returns=True)
    run_context.mc_means = np.array([0.10, 0.04, 0.02])
    run_context.mc_std_devs = np.array([0.15, 0.07, 0.01])
    run_context.mc_cholesky = None

    with pytest.raises(RuntimeError, match="Cholesky factor not prepared"):
        monteCarloEngine.generate_market_path(sim_config, years_to_simulate=3, run_context=run_context)


def test_build_covariance_matrix_returns_expected_matrix():
    std_devs = np.array([0.15, 0.07, 0.01], dtype=float)
    corr = np.array([[1.0, 0.2, 0.0], [0.2, 1.0, 0.3], [0.0, 0.3, 1.0]], dtype=float)

    cov = monteCarloEngine.build_covariance_matrix(std_devs, corr)

    expected = np.array([[0.0225, 0.15 * 0.07 * 0.2, 0.0], [0.15 * 0.07 * 0.2, 0.0049, 0.07 * 0.01 * 0.3],
                         [0.0, 0.07 * 0.01 * 0.3, 0.0001]])
    assert cov.shape == (3, 3)
    np.testing.assert_allclose(cov, expected, rtol=1e-12, atol=1e-15)
    np.testing.assert_allclose(cov, cov.T, rtol=1e-15, atol=1e-18)


def _prepared_context(sim_config):
    return monteCarloEngine.prepare_market_path_sampling(sim_config, run_context=RunContext())


@pytest.mark.parametrize("correlated", [True, False])
@pytest.mark.parametrize("deviations", [(15.0, 7.0, 1.0), (15.0, 7.0, 0.0), (15.0, 0.0, 1.0), (0.0, 0.0, 0.0)])
def test_bulk_paths_match_sequential_paths_and_generator_state(correlated, deviations):
    selection = make_market_period_selection(**GEOMETRIC_MEANS, arithmetic_means=ARITHMETIC_MEANS, correlation_matrix=CORRELATIONS,
                                             standard_deviations=dict(zip(("equities", "bonds", "cash"), deviations)))
    sim_config = make_config(use_correlated_returns=correlated, market_period_selection=selection)
    bulk_context, sequential_context = _prepared_context(sim_config), _prepared_context(sim_config)

    paths = monteCarloEngine.prepare_monte_carlo_paths(sim_config, 40, 30, bulk_context)

    assert len(paths) == 40
    for path in paths:
        expected = monteCarloEngine.generate_market_path(sim_config, 30, run_context=sequential_context)
        assert path.keys() == expected.keys()
        for key in expected:
            np.testing.assert_array_equal(path[key], expected[key], strict=True)
            assert path[key][0] == 0.0
        np.testing.assert_array_equal(path["re"], np.zeros(31))
    assert bulk_context.mc_rng.bit_generator.state == sequential_context.mc_rng.bit_generator.state
    # The core modifies one path at a time, so paths and assets must not share memory.
    assert not np.shares_memory(paths[0]["eq"], paths[1]["eq"])
    assert not np.shares_memory(paths[0]["eq"], paths[0]["bd"])


@pytest.mark.parametrize("correlated", [True, False])
@pytest.mark.parametrize("path_count", [100, 250])
def test_smaller_bulk_runs_are_prefixes_of_a_500_path_run(correlated, path_count):
    # Comparison and depletion runs rely on sharing their first paths with the full simulation.
    sim_config = make_config(use_correlated_returns=correlated)
    full = monteCarloEngine.prepare_monte_carlo_paths(sim_config, 500, 30, _prepared_context(sim_config))
    smaller = monteCarloEngine.prepare_monte_carlo_paths(sim_config, path_count, 30, _prepared_context(sim_config))
    assert len(full) == 500 and len(smaller) == path_count
    for path, expected in zip(smaller, full):
        for key in expected:
            np.testing.assert_array_equal(path[key], expected[key], strict=True)


@pytest.mark.parametrize("correlated", [True, False])
def test_bulk_paths_decline_total_loss_and_restore_generator_for_sequential_resampling(correlated):
    selection = make_market_period_selection(equities=5.0, standard_deviations=dict(equities=60.0, bonds=1.0, cash=1.0))
    sim_config = make_config(use_correlated_returns=correlated, market_period_selection=selection)
    context, reference = _prepared_context(sim_config), _prepared_context(sim_config)
    # These seeded draws include returns below -100%, so bulk sampling alone cannot be valid.
    normals = np.random.default_rng(monteCarloEngine.MONTE_CARLO_SEED).normal(size=(40, 30, 3))
    assert np.any(0.05 + 0.60 * normals[..., 0] < -1.0)

    assert monteCarloEngine.prepare_monte_carlo_paths(sim_config, 40, 30, context) is None

    assert context.mc_rng.bit_generator.state == reference.mc_rng.bit_generator.state
    for _ in range(40):
        path = monteCarloEngine.generate_market_path(sim_config, 30, run_context=context)
        expected = monteCarloEngine.generate_market_path(sim_config, 30, run_context=reference)
        assert np.all(path["eq"] >= -1.0)
        for key in expected:
            np.testing.assert_array_equal(path[key], expected[key], strict=True)


def test_bulk_paths_are_not_prepared_without_a_monte_carlo_generator():
    sim_config = make_config(results_mode="fill")
    assert monteCarloEngine.prepare_monte_carlo_paths(sim_config, 1, 5, _prepared_context(sim_config)) is None
