"""Shared setup for the tax engine module tests (taxEngine, taxFedEngine and taxStateEngine).

Year caches are always built through the taxEngine coordinator, as in the core, so federal and state tests exercise the
same inflation-adjusted tables production uses.
"""

import types

from src.warpsimlab.sim.engines import monteCarloEngine, taxEngine
from src.warpsimlab.sim.simulationObject import PathContext, RunContext
from tests.architectural_helpers import make_market_period_selection


def make_config(*, years_to_simulate=5, start_year=2026, inflation_rate=0.0, inflation_delta=0.0, calculate_income_taxes=True,
                calculate_state_taxes=False, tax_filing_status="Single", state_of_residence=None):
    return types.SimpleNamespace(
        years_to_simulate=years_to_simulate, start_year=start_year, inflation_delta=inflation_delta,
        market_period_selection=make_market_period_selection(inflation=inflation_rate * 100.0),
        calculate_income_taxes=calculate_income_taxes, calculate_state_taxes=calculate_state_taxes,
        tax_filing_status=tax_filing_status, state_of_residence=state_of_residence,
        results_mode="standard", sim_type="cashflow_sim", monte_carlo_mode="pathBasedAnnualSampling",
    )


def init_year(cfg, year, *, path_context=None, run_context=None):
    if path_context is None:
        path_context = PathContext()
    if run_context is None:
        run_context = RunContext()
    # Run preparation supplies the constant inflation used by the tax anchor, as in the core.
    monteCarloEngine.prepare_market_path_sampling(cfg, run_context=run_context)
    taxEngine.initialize_tax_engine_for_simulation(cfg, run_context=run_context, path_context=path_context)
    return taxEngine.prepare_tax_year_cache(year, cfg, run_context=run_context, path_context=path_context)
