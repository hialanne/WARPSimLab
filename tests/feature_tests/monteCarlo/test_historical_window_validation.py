
from src.warpsimlab.sim.simulationObject import RunContext
from types import SimpleNamespace

import numpy as np
import pytest

from src.warpsimlab.sim.engines import diagnosticEngine, monteCarloEngine
from src.warpsimlab.sim.engines.diagnosticEngine import WARPSimLabInternalError
from tests.architectural_helpers import make_market_period_selection


def make_historical_config(*, years_to_simulate=2, historical_window_mode="rolling_overlapping_all"):
    return SimpleNamespace(
        results_mode="risk_analysis",
        sim_type="portfolio_sim",
        risk_analysis_mode="historical_windows",
        use_correlated_returns=False,
        market_period_selection=make_market_period_selection(),
        years_to_simulate=years_to_simulate,
        historical_window_mode=historical_window_mode,
        historical_asset_returns_file="returns.json",
        historical_inflation_file="inflation.json",
        historical_window_start_year=None,
        historical_window_stop_year=None,
        historical_window_stride=1,
        inflation_delta=0.0,
    )


def install_historical_loaders(
    monkeypatch,
    *,
    return_years=(2000, 2001, 2002, 2003),
    inflation_years=None,
):
    return_years = np.asarray(return_years, dtype=int)
    if inflation_years is None:
        inflation_years = return_years
    inflation_years = np.asarray(inflation_years, dtype=int)

    historical_returns = {
        "years": return_years,
        "eq": np.arange(len(return_years), dtype=float) / 100.0,
        "bd": np.arange(len(return_years), dtype=float) / 200.0,
        "cs": np.arange(len(return_years), dtype=float) / 400.0,
        "re": np.arange(len(return_years), dtype=float) / 150.0,
    }
    historical_inflation = {
        "years": inflation_years,
        "inflation": np.arange(len(inflation_years), dtype=float) / 300.0,
    }

    monkeypatch.setattr(
        monteCarloEngine,
        "load_historical_asset_returns_json",
        lambda filename: historical_returns,
    )
    monkeypatch.setattr(
        monteCarloEngine,
        "load_historical_inflation_json",
        lambda filename: historical_inflation,
    )


def test_historical_returns_and_inflation_years_must_match_exactly(monkeypatch):
    run_context = RunContext()
    config = make_historical_config()
    install_historical_loaders(
        monkeypatch,
        return_years=(2000, 2001, 2002),
        inflation_years=(2001, 2002, 2003),
    )

    with pytest.raises(ValueError) as exc_info:
        monteCarloEngine.prepare_market_path_sampling(config, run_context=run_context)

    # The JSON-era message no longer lists the mismatched year ranges.
    assert str(exc_info.value) == "Historical asset return years and historical inflation years must match exactly."


def test_historical_horizon_must_be_positive(monkeypatch):
    run_context = RunContext()
    config = make_historical_config(years_to_simulate=0)
    install_historical_loaders(monkeypatch)

    with pytest.raises(ValueError) as exc_info:
        monteCarloEngine.prepare_market_path_sampling(config, run_context=run_context)

    assert str(exc_info.value) == (
        "years_to_simulate must be > 0 for rolling historical windows"
    )


def test_historical_horizon_cannot_exceed_available_rows(monkeypatch):
    run_context = RunContext()
    config = make_historical_config(years_to_simulate=4)
    install_historical_loaders(
        monkeypatch,
        return_years=(2000, 2001, 2002),
    )

    with pytest.raises(ValueError) as exc_info:
        monteCarloEngine.prepare_market_path_sampling(config, run_context=run_context)

    assert str(exc_info.value) == (
        "Historical data file has only 3 rows, but years_to_simulate is 4. "
        "Need at least as many historical years as the simulation horizon."
    )


def test_unsupported_historical_window_mode_is_rejected(monkeypatch):
    run_context = RunContext()
    config = make_historical_config(historical_window_mode="non_overlapping")
    install_historical_loaders(monkeypatch)

    with pytest.raises(ValueError) as exc_info:
        monteCarloEngine.prepare_market_path_sampling(config, run_context=run_context)

    assert str(exc_info.value) == (
        "Unsupported historical_window_mode: non_overlapping"
    )


def test_overlapping_historical_window_count_and_start_indices_are_exact(monkeypatch):
    run_context = RunContext()
    config = make_historical_config(years_to_simulate=3)
    install_historical_loaders(
        monkeypatch,
        return_years=(2000, 2001, 2002, 2003, 2004),
    )

    monteCarloEngine.prepare_market_path_sampling(config, run_context=run_context)

    assert run_context.hist_num_windows == 3
    np.testing.assert_array_equal(run_context.hist_window_start_indices, np.array([0, 1, 2], dtype=int))
    np.testing.assert_array_equal(run_context.hist_years, np.array([2000, 2001, 2002, 2003, 2004], dtype=int))


def test_historical_market_path_requires_sim_index():
    run_context = RunContext()
    config = SimpleNamespace(
        
        
    )
    run_context.hist_window_start_indices = np.array([0], dtype=int)
    run_context.hist_num_windows = 1

    with pytest.raises(ValueError) as exc_info:
        monteCarloEngine._build_historical_market_path(config, years_to_simulate=2, sim_index=None, run_context=run_context)

    assert str(exc_info.value) == (
        "sim_index is required for historical_windows mode"
    )


def test_historical_market_path_rejects_out_of_range_index():
    run_context = RunContext()
    config = SimpleNamespace(
        
        
    )
    run_context.hist_window_start_indices = np.array([0, 1], dtype=int)
    run_context.hist_num_windows = 2

    with pytest.raises(IndexError) as negative_exc:
        monteCarloEngine._build_historical_market_path(config, years_to_simulate=2, sim_index=-1, run_context=run_context)

    assert str(negative_exc.value) == (
        "Historical sim_index -1 is out of range for 2 available rolling windows."
    )

    with pytest.raises(IndexError) as upper_exc:
        monteCarloEngine._build_historical_market_path(config, years_to_simulate=2, sim_index=2, run_context=run_context)

    assert str(upper_exc.value) == (
        "Historical sim_index 2 is out of range for 2 available rolling windows."
    )


def test_historical_inflation_path_rejects_unprepared_cache(tmp_path, monkeypatch):
    # Replace only the diagnostic module's home lookup, leaving real file I/O intact.
    run_context = RunContext()
    monkeypatch.setattr(diagnosticEngine, "Path", SimpleNamespace(home=lambda: tmp_path))
    config = SimpleNamespace(
        
        
    )
    run_context.hist_window_start_indices = None
    run_context.hist_num_windows = 0

    with pytest.raises(WARPSimLabInternalError) as exc_info:
        monteCarloEngine.build_historical_inflation_rate_path(config, years_to_simulate=2, sim_index=0, run_context=run_context)

    assert exc_info.value.original_message == "Historical rolling-window data not prepared before inflation-path generation."
    assert exc_info.value.diagnostic_path is not None
    diagnostic_path = exc_info.value.diagnostic_path
    assert diagnostic_path.parent == tmp_path / "Desktop" / "WARPSimLab" / "Diagnostics"
    assert diagnostic_path.is_file()
    report = diagnostic_path.read_text(encoding="utf-8")
    assert "WARPSimLab Internal Error Diagnostic" in report
    assert exc_info.value.original_message in report


def test_historical_inflation_path_preserves_error_when_diagnostic_destination_is_unwritable(
    tmp_path, monkeypatch,
):
    run_context = RunContext()
    monkeypatch.setattr(diagnosticEngine, "Path", SimpleNamespace(home=lambda: tmp_path))
    # A file blocking the directory works reliably without platform-specific permissions.
    desktop = tmp_path / "Desktop"
    desktop.write_text("blocked diagnostic destination", encoding="utf-8")
    config = SimpleNamespace(
        
        
    )
    run_context.hist_window_start_indices = None
    run_context.hist_num_windows = 0

    with pytest.raises(WARPSimLabInternalError) as exc_info:
        monteCarloEngine.build_historical_inflation_rate_path(config, years_to_simulate=2, sim_index=0, run_context=run_context)

    assert exc_info.value.original_message == "Historical rolling-window data not prepared before inflation-path generation."
    assert exc_info.value.diagnostic_path is None
    assert "WARPSimLab was unable to write a diagnostic file." in str(exc_info.value)
    assert desktop.read_text(encoding="utf-8") == "blocked diagnostic destination"
