# monteCarloEngine.py

import numpy as np

from src.warpsimlab.sim.simulationObject import RunContext
from src.warpsimlab.utils.constants import MONTE_CARLO_SEED
from src.warpsimlab.utils.io_utils import (
    load_historical_asset_returns_json,
    load_historical_inflation_json,
)
from src.warpsimlab.utils.market_statistics import adjust_annual_rates

from . import diagnosticEngine


def _adjust_historical_rates(rates, selected_indices, adjustment, series):
    """Adjust only the annual observations used by the selected windows."""
    if adjustment == 0.0:
        return rates

    selected_rates = []

    for index in selected_indices:
        selected_rates.append(rates[index])

    adjusted_rates = adjust_annual_rates(selected_rates, adjustment, series)
    result = rates.copy()

    for position, index in enumerate(selected_indices):
        result[index] = adjusted_rates[position]

    return result


def _prepare_historical_window_data(sim_config, run_context=None):
    """
    Prepare historical asset returns, inflation and rolling-window indices.

    Apply market adjustments to the annual observations required by the
    selected windows without modifying the original historical data.
    """
    if run_context is None:
        run_context = RunContext()

    hist = load_historical_asset_returns_json(filename=sim_config.historical_asset_returns_file)
    infl = load_historical_inflation_json(filename=sim_config.historical_inflation_file)

    years = np.asarray(hist["years"], dtype=int)
    eq = np.asarray(hist["eq"], dtype=float)
    bd = np.asarray(hist["bd"], dtype=float)
    cs = np.asarray(hist["cs"], dtype=float)

    infl_years = np.asarray(infl["years"], dtype=int)
    inflation = np.asarray(infl["inflation"], dtype=float)

    if len(years) != len(infl_years) or not np.array_equal(years, infl_years):
        raise ValueError("Historical asset return years and historical inflation years must match exactly.")

    n_years = len(years)
    window_len = int(sim_config.years_to_simulate)

    if window_len <= 0:
        raise ValueError("years_to_simulate must be > 0 for rolling historical windows")

    if n_years < window_len:
        raise ValueError(
            f"Historical data file has only {n_years} rows, but "
            f"years_to_simulate is {window_len}. "
            f"Need at least as many historical years as the simulation horizon."
        )

    if sim_config.historical_window_mode != "rolling_overlapping_all":
        raise ValueError(f"Unsupported historical_window_mode: {sim_config.historical_window_mode}")

    # For N years of data and window length W, valid start indices are 0..N-W.
    start_indices = np.arange(0, n_years - window_len + 1, dtype=int)

    historical_start_year = sim_config.historical_window_start_year
    historical_stop_year = sim_config.historical_window_stop_year
    historical_stride = sim_config.historical_window_stride

    if historical_stride < 1:
        raise ValueError("historical_window_stride must be >= 1")

    if historical_start_year is not None and historical_stop_year is not None:
        if historical_start_year > historical_stop_year:
            raise ValueError("historical_window_start_year must be <= historical_window_stop_year")

    if historical_start_year is not None:
        filtered_indices = []
        for idx in start_indices:
            if years[idx] >= historical_start_year:
                filtered_indices.append(idx)
        start_indices = np.asarray(filtered_indices, dtype=int)

    if historical_stop_year is not None:
        filtered_indices = []
        for idx in start_indices:
            if years[idx] <= historical_stop_year:
                filtered_indices.append(idx)
        start_indices = np.asarray(filtered_indices, dtype=int)

    start_indices = start_indices[::historical_stride]

    if len(start_indices) == 0:
        raise ValueError(
            "No valid rolling historical windows available for "
            "the configured horizon and historical-window selection."
        )

    # Identify the annual observations actually used by the selected windows.
    used_indices = set()

    for start_index in start_indices:
        for index in range(start_index, start_index + window_len):
            used_indices.add(index)

    selected_indices = sorted(used_indices)

    adjustments = sim_config.market_period_selection["adjustments"]

    # Market adjustments are expressed in percentage points.
    eq = _adjust_historical_rates(eq, selected_indices, adjustments["equities"], "equities")
    bd = _adjust_historical_rates(bd, selected_indices, adjustments["bonds"], "bonds")
    cs = _adjust_historical_rates(cs, selected_indices, adjustments["cash"], "cash")

    # Scenario Explorer inflation_delta is expressed as a decimal fraction.
    inflation_adjustment = adjustments["inflation"] + sim_config.inflation_delta * 100.0

    inflation = _adjust_historical_rates(inflation, selected_indices, inflation_adjustment, "inflation")

    run_context.hist_years = years
    run_context.hist_eq = eq
    run_context.hist_bd = bd
    run_context.hist_cs = cs
    run_context.hist_inflation = inflation
    run_context.hist_window_start_indices = start_indices
    run_context.hist_num_windows = int(len(start_indices))


def _get_monte_carlo_correlation_matrix(sim_config):
    """Extract the equities, bonds and cash correlation submatrix."""
    correlation = sim_config.market_period_selection["correlation"]
    series_order = correlation["series_order"]
    matrix = correlation["matrix"]

    indices = []

    for series in ("equities", "bonds", "cash"):
        indices.append(series_order.index(series))

    submatrix = []

    for row_index in indices:
        row = []
        for column_index in indices:
            row.append(matrix[row_index][column_index])
        submatrix.append(row)

    return np.array(submatrix, dtype=float)


def build_covariance_matrix(std_devs, corr_matrix):
    """Construct a covariance matrix from standard deviations and correlations."""
    std_diag = np.diag(std_devs)
    return std_diag @ corr_matrix @ std_diag


def prepare_market_path_sampling(sim_config, run_context=None):
    """
    Prepare market assumptions once per simulation run.

    Deterministic simulations use geometric means.
    Monte Carlo simulations use arithmetic means, sample standard
    deviations and empirical correlations.
    Historical Windows use adjusted annual historical observations.

    All execution rates are expressed as decimal fractions.
    """
    if run_context is None:
        run_context = RunContext()

    statistics = sim_config.market_period_selection["statistics"]

    run_context.deterministic_eq_return = statistics["equities"]["geometric_mean"] / 100.0
    run_context.deterministic_bd_return = statistics["bonds"]["geometric_mean"] / 100.0
    run_context.deterministic_cs_return = statistics["cash"]["geometric_mean"] / 100.0
    run_context.deterministic_re_return = statistics["real_estate"]["geometric_mean"] / 100.0

    run_context.constant_inflation_rate = statistics["inflation"]["geometric_mean"] / 100.0 + sim_config.inflation_delta

    # Reset Monte Carlo preparation.
    run_context.mc_seed = MONTE_CARLO_SEED
    run_context.mc_rng = None
    run_context.mc_means = None
    run_context.mc_std_devs = None
    run_context.mc_cov_matrix = None
    run_context.mc_cholesky = None

    # Reset historical preparation.
    run_context.hist_years = None
    run_context.hist_eq = None
    run_context.hist_bd = None
    run_context.hist_cs = None
    run_context.hist_inflation = None
    run_context.hist_window_start_indices = None
    run_context.hist_num_windows = 0

    is_risk_analysis = (
        sim_config.results_mode == "risk_analysis"
        and sim_config.sim_type == "portfolio_sim"
    )

    if not is_risk_analysis:
        return run_context

    mode = sim_config.risk_analysis_mode

    if mode == "monte_carlo":
        run_context.mc_rng = np.random.default_rng(MONTE_CARLO_SEED)

        run_context.mc_means = np.array([
            statistics["equities"]["arithmetic_mean"],
            statistics["bonds"]["arithmetic_mean"],
            statistics["cash"]["arithmetic_mean"],
        ], dtype=float) / 100.0

        run_context.mc_std_devs = np.array([
            statistics["equities"]["standard_deviation"],
            statistics["bonds"]["standard_deviation"],
            statistics["cash"]["standard_deviation"],
        ], dtype=float) / 100.0

        if sim_config.use_correlated_returns:
            corr_matrix = _get_monte_carlo_correlation_matrix(sim_config)
            run_context.mc_cov_matrix = build_covariance_matrix(run_context.mc_std_devs, corr_matrix)

            if 0.0 in run_context.mc_std_devs:
                # Support zero-variance assets without factoring a singular covariance matrix.
                std_diag = np.diag(run_context.mc_std_devs)
                run_context.mc_cholesky = std_diag @ np.linalg.cholesky(corr_matrix)
            else:
                run_context.mc_cholesky = np.linalg.cholesky(run_context.mc_cov_matrix)

        return run_context

    if mode == "historical_windows":
        _prepare_historical_window_data(sim_config, run_context=run_context)
        return run_context

    raise ValueError(f"Unsupported risk_analysis_mode: {mode}")


def _sequence_risk_length_to_years(length_label):
    mapping = {
        "Short": 1,
        "Medium": 3,
        "Long": 5,
    }
    return mapping.get(length_label, 3)


def _sequence_risk_depth_to_base_shocks(depth_label):
    """
    Return per-asset shocked annual returns for the peak downturn year.

    These values replace the original returns in the affected window.
    Cash returns remain unchanged.
    """
    mapping = {
        "Mild": {
            "eq": -0.10,
            "bd":  0.00,
            "re": -0.05,
        },
        "Moderate": {
            "eq": -0.20,
            "bd": -0.05,
            "re": -0.10,
        },
        "Severe": {
            "eq": -0.35,
            "bd": -0.10,
            "re": -0.20,
        },
    }
    return mapping.get(depth_label, mapping["Moderate"])


def _sequence_risk_profile_for_length(length_label):
    """Return the front-loaded severity profile."""
    mapping = {
        "Short":  [1.00],
        "Medium": [1.00, 0.60, 0.20],
        "Long":   [1.00, 0.70, 0.40, 0.15, 0.00],
    }
    return mapping.get(length_label, mapping["Medium"])


def _resolve_sequence_risk_start_year(*, sim_config, years_to_simulate, withdrawal_start_year):
    """
    Return the simulation-year index where the downturn starts.

    Early, Mid and Late are anchored to the first withdrawal year.
    Custom uses the first withdrawal year plus the user offset.
    """
    timing = sim_config.sequence_risk_timing
    offset = int(sim_config.sequence_risk_start_year_offset or 0)

    anchor_year = withdrawal_start_year if withdrawal_start_year is not None else 1
    anchor_year = max(1, min(int(anchor_year), int(years_to_simulate)))

    remaining_years = max(1, years_to_simulate - anchor_year + 1)

    if timing == "Early downturn":
        start_year = anchor_year

    elif timing == "Mid-retirement downturn":
        start_year = anchor_year + int(round((remaining_years - 1) * 0.50))

    elif timing == "Late downturn":
        start_year = anchor_year + int(round((remaining_years - 1) * 0.75))

    elif timing == "Custom":
        start_year = anchor_year + offset

    else:
        return None

    start_year = max(1, min(int(start_year), int(years_to_simulate)))
    return start_year


def apply_sequence_risk_overlay(market_path, sim_config, years_to_simulate, withdrawal_start_year):
    """
    Apply a sequence-risk downturn to an already-generated market path.

    Return the adjusted market path and sequence-risk metadata.
    """
    enabled = sim_config.sequence_risk_enabled
    timing = sim_config.sequence_risk_timing

    metadata = {
        "enabled": enabled,
        "applied": False,
        "start_year": None,
        "end_year": None,
        "length_years": 0,
        "timing": timing,
        "depth": sim_config.sequence_risk_depth,
    }

    if not enabled or timing == "None":
        return market_path, metadata

    start_year = _resolve_sequence_risk_start_year(
        sim_config=sim_config,
        years_to_simulate=years_to_simulate,
        withdrawal_start_year=withdrawal_start_year,
    )

    if start_year is None:
        return market_path, metadata

    length_label = sim_config.sequence_risk_length
    profile = _sequence_risk_profile_for_length(length_label)
    base_shocks = _sequence_risk_depth_to_base_shocks(sim_config.sequence_risk_depth)

    adjusted = {
        "eq": np.array(market_path["eq"], copy=True),
        "bd": np.array(market_path["bd"], copy=True),
        "cs": np.array(market_path["cs"], copy=True),
        "re": np.array(market_path["re"], copy=True),
    }

    is_risk_analysis = (
        sim_config.results_mode == "risk_analysis"
        and sim_config.sim_type == "portfolio_sim"
    )

    last_year_applied = None

    for i, scale in enumerate(profile):
        year = start_year + i

        if year > years_to_simulate:
            break

        adjusted["eq"][year] = base_shocks["eq"] * scale
        adjusted["bd"][year] = base_shocks["bd"] * scale

        if sim_config.include_realestate and not is_risk_analysis:
            adjusted["re"][year] = base_shocks["re"] * scale

        last_year_applied = year

    if last_year_applied is None:
        return market_path, metadata

    metadata["applied"] = True
    metadata["start_year"] = start_year
    metadata["end_year"] = last_year_applied
    metadata["length_years"] = max(0, last_year_applied - start_year + 1)

    return adjusted, metadata


def _build_historical_market_path(sim_config, years_to_simulate, sim_index, run_context=None):
    """Build one market path from the prepared historical rolling windows."""
    if run_context is None:
        run_context = RunContext()

    if sim_index is None:
        raise ValueError("sim_index is required for historical_windows mode")

    if run_context.hist_window_start_indices is None or run_context.hist_num_windows <= 0:
        diagnosticEngine.raise_internal_error(
            "Historical rolling-window data not prepared before market-path generation.",
            sim_config,
            context={
                "sim_index": sim_index,
                "years_to_simulate": years_to_simulate,
                "hist_num_windows": run_context.hist_num_windows,
            },
            run_context=run_context,
        )

    sim_index = int(sim_index)

    if sim_index < 0 or sim_index >= run_context.hist_num_windows:
        raise IndexError(f"Historical sim_index {sim_index} is out of range for {run_context.hist_num_windows} available rolling windows.")

    start_idx = int(run_context.hist_window_start_indices[sim_index])
    end_idx = start_idx + int(years_to_simulate)

    eq = np.zeros(years_to_simulate + 1)
    bd = np.zeros(years_to_simulate + 1)
    cs = np.zeros(years_to_simulate + 1)
    re = np.zeros(years_to_simulate + 1)

    eq[1:] = run_context.hist_eq[start_idx:end_idx]
    bd[1:] = run_context.hist_bd[start_idx:end_idx]
    cs[1:] = run_context.hist_cs[start_idx:end_idx]

    return {"eq": eq, "bd": bd, "cs": cs, "re": re}


def build_historical_inflation_rate_path(sim_config, years_to_simulate, sim_index, run_context=None):
    """
    Return adjusted annual inflation rates for the selected historical window.

    Index 0 is unused. All adjustments were applied during run preparation.
    """
    if run_context is None:
        run_context = RunContext()

    if sim_index is None:
        raise ValueError("sim_index is required for historical_windows mode")

    if run_context.hist_window_start_indices is None or run_context.hist_num_windows <= 0:
        diagnosticEngine.raise_internal_error(
            "Historical rolling-window data not prepared before inflation-path generation.",
            sim_config,
            context={
                "sim_index": sim_index,
                "years_to_simulate": years_to_simulate,
                "hist_num_windows": run_context.hist_num_windows,
            },
            run_context=run_context,
        )

    sim_index = int(sim_index)

    if sim_index < 0 or sim_index >= run_context.hist_num_windows:
        raise IndexError(f"Historical sim_index {sim_index} is out of range for {run_context.hist_num_windows} available rolling windows.")

    start_idx = int(run_context.hist_window_start_indices[sim_index])
    end_idx = start_idx + int(years_to_simulate)

    inflation_rates = np.zeros(years_to_simulate + 1, dtype=float)
    inflation_rates[1:] = run_context.hist_inflation[start_idx:end_idx]

    return inflation_rates


def build_historical_inflation_factor_path(sim_config, years_to_simulate, sim_index, run_context=None):
    """Return cumulative inflation factors for the selected historical window."""
    if run_context is None:
        run_context = RunContext()

    inflation_rates = build_historical_inflation_rate_path(sim_config, years_to_simulate, sim_index, run_context=run_context)

    factors = np.ones(years_to_simulate + 1, dtype=float)

    for year in range(1, years_to_simulate + 1):
        factors[year] = factors[year - 1] * (1.0 + inflation_rates[year])

    return factors


def prepare_monte_carlo_paths(sim_config, num_sims, years_to_simulate, run_context):
    """Prepare all Monte Carlo market paths for this simulation."""
    rng = run_context.mc_rng
    if rng is None:
        return None

    initial_state = rng.bit_generator.state
    shape = (num_sims, years_to_simulate, 3)
    means = run_context.mc_means

    if sim_config.use_correlated_returns:
        z = rng.normal(size=shape)
        draws = z @ run_context.mc_cholesky.T + means
    else:
        draws = rng.normal(loc=means, scale=run_context.mc_std_devs, size=shape)

    # Preserve the original sampling sequence if any return requires rejection.
    if np.any(draws < -1.0):
        rng.bit_generator.state = initial_state
        return None

    # Leave year zero and all real estate returns at zero.
    paths = np.zeros((num_sims, 4, years_to_simulate + 1))
    paths[:, :3, 1:] = draws.transpose(0, 2, 1)

    return [{"eq": eq, "bd": bd, "cs": cs, "re": re} for eq, bd, cs, re in paths]


def _sample_monte_carlo_returns(years_to_simulate, use_correlated, run_context):
    """Sample annual three-asset return vectors and reject impossible returns."""
    means = run_context.mc_means
    std_devs = run_context.mc_std_devs
    rng = run_context.mc_rng

    if use_correlated:
        chol = run_context.mc_cholesky
        z = rng.normal(size=(years_to_simulate, 3))
        draws = z @ chol.T + means
    else:
        draws = rng.normal(loc=means, scale=std_devs, size=(years_to_simulate, 3))

    # Reject and resample the entire annual vector if any return is below -100%.
    for year in range(years_to_simulate):
        while draws[year, 0] < -1.0 or draws[year, 1] < -1.0 or draws[year, 2] < -1.0:
            if use_correlated:
                z = rng.normal(size=3)
                draws[year] = chol @ z + means
            else:
                draws[year] = rng.normal(loc=means, scale=std_devs)

    return draws


def generate_market_path(sim_config, years_to_simulate, sim_index=None, run_context=None):
    """
    Generate yearly market returns for one simulation path.

    Index 0 is unused so the return arrays align with simulation year indices.
    Real estate is excluded from Monte Carlo and Historical Windows.
    """
    if run_context is None:
        run_context = RunContext()

    eq = np.zeros(years_to_simulate + 1)
    bd = np.zeros(years_to_simulate + 1)
    cs = np.zeros(years_to_simulate + 1)
    re = np.zeros(years_to_simulate + 1)

    is_risk_analysis = (
        sim_config.results_mode == "risk_analysis"
        and sim_config.sim_type == "portfolio_sim"
    )

    if not is_risk_analysis:
        eq[1:] = run_context.deterministic_eq_return
        bd[1:] = run_context.deterministic_bd_return
        cs[1:] = run_context.deterministic_cs_return
        re[1:] = run_context.deterministic_re_return

        return {"eq": eq, "bd": bd, "cs": cs, "re": re}

    mode = sim_config.risk_analysis_mode

    if mode == "monte_carlo":
        if run_context.mc_means is None or run_context.mc_std_devs is None:
            diagnosticEngine.raise_internal_error(
                "Monte Carlo sampling data not prepared before market-path generation.",
                sim_config,
                run_context=run_context,
            )

        if sim_config.use_correlated_returns and run_context.mc_cholesky is None:
            diagnosticEngine.raise_internal_error(
                "Cholesky factor not prepared before correlated market-path generation.",
                sim_config,
                run_context=run_context,
            )

        draws = _sample_monte_carlo_returns(years_to_simulate, sim_config.use_correlated_returns, run_context)

        eq[1:] = draws[:, 0]
        bd[1:] = draws[:, 1]
        cs[1:] = draws[:, 2]

        return {"eq": eq, "bd": bd, "cs": cs, "re": re}

    if mode == "historical_windows":
        return _build_historical_market_path(sim_config, years_to_simulate, sim_index, run_context=run_context)

    raise ValueError(f"Unsupported risk_analysis_mode: {mode}")