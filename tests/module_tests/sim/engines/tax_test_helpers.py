"""Shared setup for the tax engine module tests (taxEngine, taxFedEngine and taxStateEngine).

Year caches are always built through the taxEngine coordinator, as in the core, so federal and state tests exercise the
same inflation-adjusted tables production uses.
"""

import types

from src.warpsimlab.sim.engines import monteCarloEngine, taxEngine
from src.warpsimlab.sim.simulationObject import PathContext, RunContext
from tests.architectural_helpers import household_schedule_row, make_market_period_selection


def make_config(*, years_to_simulate=5, start_year=2026, inflation_rate=0.0, inflation_delta=0.0, calculate_income_taxes=True,
                calculate_state_taxes=False, tax_filing_status="Single", state_of_residence=None):
    return types.SimpleNamespace(
        years_to_simulate=years_to_simulate, start_year=start_year, inflation_delta=inflation_delta,
        market_period_selection=make_market_period_selection(inflation=inflation_rate * 100.0),
        calculate_income_taxes=calculate_income_taxes, calculate_state_taxes=calculate_state_taxes,
        tax_filing_status=tax_filing_status, state_of_residence=state_of_residence,
        results_mode="standard", sim_type="cashflow_sim", monte_carlo_mode="pathBasedAnnualSampling",
    )


def configured_row(cfg, age_65_count=0):
    """Household row for the configured filing status: a living couple files jointly."""
    single = cfg.tax_filing_status == "Single"
    w_age = 0
    if not single:
        w_age = 50
    return household_schedule_row(50, w_age, single=single, age_65_count=age_65_count)


def init_year(cfg, year, *, path_context=None, run_context=None, schedule_row=None):
    if schedule_row is None:
        schedule_row = configured_row(cfg)
    if path_context is None:
        path_context = PathContext()
    if run_context is None:
        run_context = RunContext()
    # Run preparation supplies the constant inflation used by the tax anchor, as in the core.
    monteCarloEngine.prepare_market_path_sampling(cfg, run_context=run_context)
    taxEngine.initialize_tax_engine_for_simulation(cfg, run_context=run_context, path_context=path_context)
    return taxEngine.prepare_tax_year_cache(year, cfg, schedule_row, run_context=run_context, path_context=path_context)


def household_year(state, h_age, w_age=None, *, year=0, start_year=2027, inflation_rate=0.0, federal=True,
                   enabled=True, husband_alive=True, wife_alive=True, husband_death_event=False,
                   wife_death_event=False, single=None, run_context=None, path_context=None):
    """Year cache for one scheduled household, as the core prepares it. A missing second age means Single.

    The federal senior count follows the core schedule: living filers, plus a spouse who died this year while the
    household still files jointly.
    """
    if single is None:
        single = w_age is None
    if w_age is None:
        w_age = 0
        wife_alive = False
    age_65_count = 0
    if h_age >= 65 and (husband_alive or not single):
        age_65_count += 1
    if w_age >= 65 and (wife_alive or not single):
        age_65_count += 1
    filing = "Married Filing Jointly"
    if w_age == 0:
        filing = "Single"
    cfg = make_config(start_year=start_year, inflation_rate=inflation_rate, calculate_income_taxes=federal,
                      calculate_state_taxes=enabled, tax_filing_status=filing, state_of_residence=state,
                      years_to_simulate=max(5, year))
    row = household_schedule_row(h_age, w_age, single=single, husband_alive=husband_alive, wife_alive=wife_alive,
                                 husband_death_event=husband_death_event, wife_death_event=wife_death_event,
                                 age_65_count=age_65_count)
    if run_context is None:
        run_context = RunContext()
    year_cache = init_year(cfg, year, path_context=path_context, run_context=run_context, schedule_row=row)
    return cfg, run_context, year_cache


def coordinated_tax(year_parts, ordinary, dividends=0.0, *, gross_ss=0.0, exempt=0.0, detail=None, trial_draw=None):
    """Five-component coordinator result for a gross-inclusive ordinary amount and owner detail."""
    cfg, run_context, year_cache = year_parts
    return taxEngine.calculate_total_income_tax_split(
        ordinary, dividends, year_cache, cfg, run_context, gross_social_security=gross_ss,
        tax_exempt_interest=exempt, state_income=detail, trial_draw=trial_draw)
