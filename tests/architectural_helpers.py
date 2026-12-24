"""Shared real-object construction and comparisons for financial regression tests."""

import copy

import numpy as np

from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
from src.warpsimlab.dataClasses.person import Person
from src.warpsimlab.dataClasses.portfolio import Portfolio
from src.warpsimlab.sim.engines import monteCarloEngine
from src.warpsimlab.sim.simulationObject import RunContext, SimulationConfig


MARKET_SERIES = ("equities", "bonds", "cash", "real_estate", "inflation")


def make_market_period_selection(*, equities=0.0, bonds=0.0, cash=0.0, real_estate=0.0, inflation=0.0,
                                 arithmetic_means=None, standard_deviations=None, correlation_matrix=None):
    """Controlled, structurally complete market assumptions, independent of the bundled dataset.

    Values use the production units: percent for means, percentage points for standard deviations.
    The keyword means are geometric means, which drive deterministic returns and constant inflation.
    Arithmetic means default to the geometric means and standard deviations to zero, so Monte Carlo
    tests state any dispersion explicitly. The default correlation matrix is the identity.
    """
    geometric_means = dict(equities=equities, bonds=bonds, cash=cash, real_estate=real_estate, inflation=inflation)
    statistics = {}
    adjustments = {}
    for series in MARKET_SERIES:
        arithmetic_mean = geometric_means[series]
        if arithmetic_means is not None and series in arithmetic_means:
            arithmetic_mean = arithmetic_means[series]
        standard_deviation = 0.0
        if standard_deviations is not None and series in standard_deviations:
            standard_deviation = standard_deviations[series]
        statistics[series] = dict(arithmetic_mean=arithmetic_mean, geometric_mean=geometric_means[series],
                                  standard_deviation=standard_deviation, observations=25, first_year=2001, last_year=2025)
        adjustments[series] = 0.0
    if correlation_matrix is None:
        correlation_matrix = np.eye(len(MARKET_SERIES))
    matrix = []
    for row in correlation_matrix:
        matrix.append(np.asarray(row, dtype=float).tolist())
    sources = []
    for filename in ("us_asset_returns.json", "us_inflation.json"):
        sources.append(dict(filename=filename, dataset_version="test", last_updated="2026-01-01",
                            first_year=2001, last_year=2025, observations=25))
    return dict(
        preset_id="controlled_test_assumptions", name="Controlled Test Assumptions", classification="test",
        description="Controlled market assumptions for financial regression tests.",
        first_year=2001, last_year=2025, observations=25, adjustments=adjustments, statistics=statistics,
        correlation=dict(method="pearson", first_year=2001, last_year=2025, observations=25,
                         series_order=list(MARKET_SERIES), matrix=matrix),
        provenance=dict(dataset_version="test", schema_version=1, sources=sources, description="Controlled test data."),
    )


def prepare_run_context(config):
    """Prepare run-wide market data, including constant inflation, as the core does before engine calls."""
    run_context = RunContext()
    monteCarloEngine.prepare_market_path_sampling(config, run_context=run_context)
    return run_context


def install_market_path_generator(monkeypatch, generate):
    """Supply controlled market paths through both production routes.

    The core takes Monte Carlo paths from prepare_monte_carlo_paths and all other paths from generate_market_path.
    Replacing only the generator would leave Monte Carlo tests running on ordinary random paths.
    """
    def prepare_paths(sim_config, num_sims, years_to_simulate, run_context):
        if run_context.mc_rng is None:
            return None
        paths = []
        for sim_index in range(num_sims):
            paths.append(generate(sim_config, years_to_simulate, sim_index=sim_index, run_context=run_context))
        return paths

    monkeypatch.setattr(monteCarloEngine, "generate_market_path", generate)
    monkeypatch.setattr(monteCarloEngine, "prepare_monte_carlo_paths", prepare_paths)


def make_simulation(**overrides):
    """Real one-year configuration with no returns, taxes, fees or withdrawals.

    Scenario-specific financial assumptions belong at the call site. Defaults
    contain no private engine state; production preparation owns that state.
    Each call constructs fresh mutable defaults through SimulationConfig itself.
    """
    values = dict(
        start_year=2026, years_to_simulate=1, market_period_selection=make_market_period_selection(), num_sims=1,
        fund_expense=0.0, use_fund_expenses=False, inflation_mode="nominal",
        results_mode="fill", include_rmd=False, calculate_income_taxes=False,
        calculate_payroll_taxes=False,
        calculate_state_taxes=False, state_of_residence="TX", second_person_enabled=False,
        post_tax_equity_dividend_yield=0.0, sim_type="portfolio_sim",
        always_use_expense_mode=True, output_csv="None", show_simulated_shortfall_rate=False,
        overlay_profit_loss=False,
    )
    values.update(overrides)
    # Production requires filing status to match household size, as the GUI derives it.
    values.setdefault("tax_filing_status", "Married filing jointly" if values["second_person_enabled"] else "Single")
    return SimulationConfig(**values)


def make_person(**overrides):
    """Real person with no income or contributions; activation ages remain explicit."""
    values = dict(age=40, retire_age=100, income=0.0, ss=0.0, ss_age=99,
                  pension=0.0, pension_age=99, annuity=0.0, annuity_age=99)
    values.update(overrides)
    return Person(**values)


def make_portfolio(**overrides):
    """Real empty portfolio; specify only the funded buckets in each scenario."""
    values = dict(equity_pre=0.0, equity_post=0.0, bond_pre=0.0, bond_post=0.0,
                  cash_pre=0.0, cash_post=0.0, real_estate=0.0)
    values.update(overrides)
    return Portfolio(**values)


def run_invariant_case(make_case, **overrides):
    """Execute an existing invariant fixture case and return its core and config."""
    from src.warpsimlab.sim.simulation import run_pipeline

    inputs = make_case(**overrides)
    return run_pipeline(*inputs)["core"], inputs[-1]


# Execution-case market assumptions in percent; tests changing one series rebuild from these values.
# Former default equities/bonds/cash/real estate correlation input, with inflation uncorrelated.
LEGACY_DEFAULT_CORRELATIONS = ((1.0, -0.2, 0.0, 0.55, 0.0), (-0.2, 1.0, 0.2, 0.1, 0.0), (0.0, 0.2, 1.0, 0.05, 0.0),
                               (0.55, 0.1, 0.05, 1.0, 0.0), (0.0, 0.0, 0.0, 0.0, 1.0))
EXECUTION_CASE_MARKET = dict(equities=7.0, bonds=3.0, cash=1.0, real_estate=4.0, inflation=2.5,
                             standard_deviations={"equities": 14.0, "bonds": 4.0, "cash": 0.5, "real_estate": 8.0},
                             correlation_matrix=LEGACY_DEFAULT_CORRELATIONS)


# Plan settings that financial files do not store. New Household and loading a file return them to these factory values.
FACTORY_PLAN_CONTROLS = dict(
    include_realestate=False, use_correlated_returns=True, risk_analysis_mode="monte_carlo",
    calculate_income_taxes=True, calculate_payroll_taxes=True, calculate_state_taxes=True,
    always_use_expense_mode=True, retirement_withdraw_mode="Percentage + Inflation",
    retirement_withdraw_pct=4.0, retirement_withdraw_dollars=0.0,
    sequence_risk_enabled=False, sequence_risk_timing="Early downturn", sequence_risk_length="Medium",
    sequence_risk_depth="Moderate", sequence_risk_start_year_offset=0,
    annotate_plots=False, user_annotation_strings=[],
)

# The same settings, each changed from its factory value.
EDITED_PLAN_CONTROLS = dict(
    include_realestate=True, use_correlated_returns=False, risk_analysis_mode="historical_windows",
    calculate_income_taxes=False, calculate_payroll_taxes=False, calculate_state_taxes=False,
    always_use_expense_mode=False, retirement_withdraw_mode="Off",
    retirement_withdraw_pct=7.0, retirement_withdraw_dollars=9_000.0,
    sequence_risk_enabled=True, sequence_risk_timing="Late downturn", sequence_risk_length="Long",
    sequence_risk_depth="Severe", sequence_risk_start_year_offset=4,
    annotate_plots=True, user_annotation_strings=["Previous household"],
)


def make_execution_case(market_assumptions=None, **config_overrides):
    """Exercise working/retired/survivor years, tax history and multiple buckets."""
    husband = make_person(
        age=68, retire_age=70, income=120_000, ss=28_000, ss_age=70,
        pension=12_000, pension_age=70, annuity=2_000, annuity_age=70,
        annual_401k_contribution=9_000, annual_employer_match=2_000,
        annual_hsa_contribution=3_000, annual_hsa_employer_contribution=1_000,
        modeled_death_age=72, medicare_annual_cost=3_000,
    )
    wife = make_person(
        age=66, retire_age=68, income=75_000, ss=20_000, ss_age=68,
        pension=8_000, pension_age=68, annuity=1_000, annuity_age=68,
        annual_401k_contribution=5_000, annual_employer_match=1_000,
        annual_hsa_contribution=2_000, annual_hsa_employer_contribution=500,
        modeled_death_age=74, medicare_annual_cost=2_500,
    )
    def portfolio(scale):
        return make_portfolio(
            equity_pre=200_000 * scale, equity_post=120_000 * scale,
            bond_pre=80_000 * scale, bond_post=40_000 * scale,
            cash_pre=20_000 * scale, cash_post=40_000 * scale,
            equity_roth=30_000 * scale, bond_roth=10_000 * scale,
            cash_roth=5_000 * scale, hsa_equity=5_000 * scale,
            hsa_bond=3_000 * scale, hsa_cash=2_000 * scale,
            real_estate=100_000 * scale,
        )
    h_port, w_port = portfolio(1.0), portfolio(0.6)
    # Partial market overrides, in percent, replace only the named execution-case assumptions.
    market = dict(EXECUTION_CASE_MARKET)
    if market_assumptions is not None:
        market.update(market_assumptions)
    expenses = DynamicExpenses()
    expenses.add_expense(2027, 40_000, comment="ordinary household spending")
    expenses.add_expense(2027, 5_000, comment="qualified spending", is_hsa_eligible=True)
    values = dict(
        start_year=2026, years_to_simulate=8, num_sims=3,
        fund_expense=0.002, use_fund_expenses=True, inflation_mode="nominal",
        results_mode="fill", include_rmd=True, calculate_income_taxes=True,
        calculate_payroll_taxes=True,
        calculate_state_taxes=True, state_of_residence="CO", second_person_enabled=True,
        market_period_selection=make_market_period_selection(**market),
        post_tax_equity_dividend_yield=0.015, sim_type="portfolio_sim",
        sim_initial_allocation_mode="maintain-current-allocation",
        include_realestate=True, rebalance_every_year=True,
        always_use_expense_mode=False, retirement_withdraw_mode="Percentage + Inflation",
        retirement_withdraw_pct=5.0, irmaa_enabled=True,
        historical_magi=dict(two_years_prior=300_000, one_year_prior=150_000),
        show_simulated_shortfall_rate=False, output_csv="None", overlay_profit_loss=True,
        special_income_streams=[dict(
            name="Temporary consulting", owner="wife", amount=7_000,
            start_age=67, end_age=69, taxable=True, enabled=True,
            adjustment_mode="inflation", adjustment_pct=50.0,
        )],
        roth_flows=[dict(
            name="Early conversion", owner="husband", type="roth_conversion",
            amount=35_000, start_age=69, end_age=70, enabled=True,
            inflation_adjustment_pct=0.0,
        )],
        user_annotation_strings=[[dict(text="user note", color=None)]],
        scenario_explorer_annotations=[[dict(text="scenario note", color="blue")]],
        report_options={"columns": ["taxes", "magi"], "options": {"detail": True}},
    )
    values.update(config_overrides)
    return dict(husband_portfolio=h_port, wife_portfolio=w_port, husband=husband,
                wife=wife, expenses=expenses, sim_config=make_simulation(**values))


def public_input_tree(value):
    """Snapshot public input data, including nested objects, without runtime caches."""
    if isinstance(value, dict):
        return {key: public_input_tree(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return type(value)(public_input_tree(item) for item in value)
    if hasattr(value, "__dict__"):
        return {key: public_input_tree(item) for key, item in vars(value).items()
                if not key.startswith("_")}
    return copy.deepcopy(value)


def user_config_tree(config):
    """Current compatibility boundary, not future whole-object immutability.

    Maintain-current allocation writes these public derived targets; private
    sampling, withdrawal and engine caches are also existing runtime state.
    Do not assert that those caches must remain stored on SimulationConfig forever.
    """
    derived_targets = {"household_eq_target", "household_bd_target", "household_cs_target"}
    return {key: public_input_tree(value) for key, value in vars(config).items()
            if not key.startswith("_") and key not in derived_targets}


def assert_tree_equal(actual, expected, location="result"):
    """Compare every key/array, including NaNs, nested breakdowns and metadata."""
    if isinstance(expected, np.ndarray):
        np.testing.assert_array_equal(actual, expected, err_msg=location, strict=True)
    elif isinstance(expected, dict):
        assert actual.keys() == expected.keys(), location
        for key in expected:
            assert_tree_equal(actual[key], expected[key], f"{location}.{key}")
    elif isinstance(expected, (list, tuple)):
        assert type(actual) is type(expected), location
        assert len(actual) == len(expected), location
        for index, item in enumerate(expected):
            assert_tree_equal(actual[index], item, f"{location}[{index}]")
    else:
        assert actual == expected, location


def core_row(core, index):
    """Keep the simulation dimension so an extracted row matches a one-path run."""
    return {key: core_row(value, index) if isinstance(value, dict)
            else value[index:index + 1] if isinstance(value, np.ndarray) else value
            for key, value in core.items()}


def household_schedule_row(h_age=50, w_age=0, *, single=True, husband_alive=True, wife_alive=None,
                           husband_death_event=False, wife_death_event=False, age_65_count=0):
    """One row of the core household schedule, as simulate_yearly_portfolios passes it to the tax year cache.

    The tuple follows _build_household_schedule: ages, mortality state, death events (None in year 0), filing,
    expense mode, lookback filing and the federal senior count. A Single row has no living spouse by default.
    """
    if wife_alive is None:
        wife_alive = not single
    events = None
    if husband_death_event or wife_death_event:
        events = dict(husband_death_event=husband_death_event, wife_death_event=wife_death_event)
    members = int(husband_alive) + int(wife_alive)
    mortality = dict(husband_alive=husband_alive, wife_alive=wife_alive, household_members_alive=members,
                     survivor_state=members == 1 and w_age > 0, survivor_expense_factor=1.0)
    return (h_age, w_age, mortality, events, single, False, single, age_65_count)
