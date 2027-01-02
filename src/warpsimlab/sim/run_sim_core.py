# run_sim_core.py

import numpy as np

from time import perf_counter

from src.warpsimlab.sim.simulationObject import RunContext, PathContext, SimData, YearResult

from .engines import (
    portfolioEngine,
    incomeEngine,
    withdrawalEngine,
    expenseEngine,
    taxEngine,
    monteCarloEngine,
    rothEngine,
    medicareEngine,
    mortalityEngine,
    diagnosticEngine,
)

from dataclasses import replace
from .run_sim_core_expenses import simulate_expense_year
from .run_sim_core_withdrawals import simulate_withdrawal_year
from src.warpsimlab.utils.rmd import determine_rmd_start_age

PROFILE_SIMULATION = False
PROFILE_LINES = False
TIME_SIMULATION = False

NUMPY_TYPE_DETECTOR = False
DEBUG_SIMULATION = False


def _find_first_withdrawal_year(sim_config, husband, wife, years_to_simulate):
    """
    Option B anchor helper.

    We define the first withdrawal year as the first simulation year where
    the simulator stops using expense mode and begins using retirement
    withdrawal mode, based on withdrawalEngine.use_expenses_this_year().

    Returns
    -------
    int or None
        First withdrawal simulation-year index, or None if the simulation
        never enters withdrawal mode within the modeled horizon.
    """
    for year in range(1, years_to_simulate + 1):
        curr_h_age = husband.age + year
        curr_w_age = 0

        if sim_config.second_person_enabled:
            curr_w_age = wife.age + year

        mortality_state = mortalityEngine.get_household_mortality_state(
            husband, wife, curr_h_age, curr_w_age, sim_config.second_person_enabled
        )

        use_expenses = withdrawalEngine.use_expenses_this_year(
            sim_config,
            husband,
            wife,
            year,
            mortality_state["husband_alive"],
            mortality_state["wife_alive"],
        )

        if not use_expenses:
            return year

    return None


def _build_household_schedule(sim_config, husband, wife, years_to_simulate):
    """
    Precompute household state shared by all simulation paths.

    This schedule assumes deterministic mortality and retirement ages.
    Portfolio transfers and financial calculations remain path-specific.
    """
    second_person_enabled = sim_config.second_person_enabled
    configured_filing_status_single = sim_config.tax_filing_status == "Single"

    schedule = []
    filing_status_history = []

    previous_husband_alive = False
    previous_wife_alive = False

    for year in range(years_to_simulate + 1):
        curr_h_age = husband.age + year
        curr_w_age = 0

        if second_person_enabled:
            curr_w_age = wife.age + year

        mortality_state = mortalityEngine.get_household_mortality_state(
            husband, wife, curr_h_age, curr_w_age, second_person_enabled)

        death_events = None

        if year > 0:
            death_events = mortalityEngine.detect_death_events(
                previous_husband_alive, previous_wife_alive,
                mortality_state, second_person_enabled)

        filing_status_single = False

        if not second_person_enabled:
            filing_status_single = True
        elif year == 0:
            filing_status_single = configured_filing_status_single
        elif mortality_state["household_members_alive"] == 0:
            both_died_this_year = (
                death_events["husband_death_event"] and
                death_events["wife_death_event"]
            )
            if not both_died_this_year:
                filing_status_single = True
        elif mortality_state["survivor_state"]:
            first_death_this_year = (
                death_events["husband_death_event"] or
                death_events["wife_death_event"]
            )
            if not first_death_this_year:
                filing_status_single = True
        else:
            filing_status_single = configured_filing_status_single

        filing_status_history.append(filing_status_single)

        use_expenses = False

        if year > 0 and mortality_state["household_members_alive"] > 0:
            use_expenses = withdrawalEngine.use_expenses_this_year(
                sim_config, husband, wife, year,
                mortality_state["husband_alive"],
                mortality_state["wife_alive"])

        lookback_filing_status_single = configured_filing_status_single

        if year > 2:
            lookback_filing_status_single = filing_status_history[year - 2]

        # Additional federal standard deduction for each eligible filer.
        # Include a deceased spouse in the final joint filing year.
        age_65_count = 0

        if filing_status_single:
            if mortality_state["husband_alive"]:
                if curr_h_age >= 65:
                    age_65_count = 1
            elif mortality_state["wife_alive"] and curr_w_age >= 65:
                age_65_count = 1
        else:
            if curr_h_age >= 65:
                age_65_count += 1
            if second_person_enabled and curr_w_age >= 65:
                age_65_count += 1

        schedule.append((
            curr_h_age, curr_w_age, mortality_state, death_events,
            filing_status_single, use_expenses, lookback_filing_status_single,
            age_65_count))

        if mortality_state["household_members_alive"] == 0:
            break

        previous_husband_alive = mortality_state["husband_alive"]
        previous_wife_alive = mortality_state["wife_alive"]

    return schedule


def _store_terminal_portfolio_state(results, sim_index, year, h_port, w_port, second_person_enabled, sim_config,
                                    balances_only=False):
    total_assets = h_port.total_value
    pre_tax = h_port.total_value_pre
    post_tax = h_port.total_value_post
    roth = h_port.total_value_roth
    hsa = h_port.total_value_hsa

    pre_tax_equity = h_port.eq_pre
    pre_tax_bonds = h_port.bd_pre
    pre_tax_cash = h_port.cs_pre

    post_tax_equity = h_port.eq_post
    post_tax_bonds = h_port.bd_post
    post_tax_cash = h_port.cs_post

    roth_equity = h_port.eq_roth
    roth_bonds = h_port.bd_roth
    roth_cash = h_port.cs_roth

    hsa_equity = h_port.hsa_eq
    hsa_bonds = h_port.hsa_bd
    hsa_cash = h_port.hsa_cs

    cash = h_port.total_value_cash
    bonds = h_port.total_value_bonds
    real_estate = h_port.re_post

    if second_person_enabled:
        total_assets += w_port.total_value
        pre_tax += w_port.total_value_pre
        post_tax += w_port.total_value_post
        roth += w_port.total_value_roth
        hsa += w_port.total_value_hsa

        pre_tax_equity += w_port.eq_pre
        pre_tax_bonds += w_port.bd_pre
        pre_tax_cash += w_port.cs_pre

        post_tax_equity += w_port.eq_post
        post_tax_bonds += w_port.bd_post
        post_tax_cash += w_port.cs_post

        roth_equity += w_port.eq_roth
        roth_bonds += w_port.bd_roth
        roth_cash += w_port.cs_roth

        hsa_equity += w_port.hsa_eq
        hsa_bonds += w_port.hsa_bd
        hsa_cash += w_port.hsa_cs

        cash += w_port.total_value_cash
        bonds += w_port.total_value_bonds
        real_estate += w_port.re_post

    if sim_config.include_realestate:
        total_assets += real_estate

    results["year"][sim_index,year] = sim_config.start_year + year
    results["total_assets"][sim_index,year] = total_assets

    if balances_only:
        return

    results["pre_tax_assets"][sim_index,year] = pre_tax
    results["post_tax_assets"][sim_index,year] = post_tax
    results["roth_assets"][sim_index,year] = roth
    results["hsa_assets"][sim_index,year] = hsa

    results["pre_tax_equity"][sim_index,year] = pre_tax_equity
    results["pre_tax_bonds"][sim_index,year] = pre_tax_bonds
    results["pre_tax_cash"][sim_index,year] = pre_tax_cash

    results["post_tax_equity"][sim_index,year] = post_tax_equity
    results["post_tax_bonds"][sim_index,year] = post_tax_bonds
    results["post_tax_cash"][sim_index,year] = post_tax_cash

    results["roth_equity"][sim_index,year] = roth_equity
    results["roth_bonds"][sim_index,year] = roth_bonds
    results["roth_cash"][sim_index,year] = roth_cash

    results["hsa_equity"][sim_index,year] = hsa_equity
    results["hsa_bonds"][sim_index,year] = hsa_bonds
    results["hsa_cash"][sim_index,year] = hsa_cash

    results["cash"][sim_index,year] = cash
    results["bonds"][sim_index,year] = bonds
    results["real_estate"][sim_index,year] = real_estate


def simulate_yearly_portfolios(husband_portfolio, wife_portfolio, husband, wife, expenses,
                               sim_config, num_sims, return_run_context=False, *, balances_only=False):
    """
    Core simulation engine for portfolio, summary, or income simulations.

    With return_run_context=True, return (results, run_context) for explicit metadata handoff.
    
    Returns:
        results: dict containing arrays/lists for each tracked quantity.
            Keys:
                - total_assets
                - pre_tax_assets
                - post_tax_assets
                - cash
                - bonds
                - real_estate
                - net_income
                - net_profit
                - breakdown_by_class
                - net_income_husband
                - net_income_wife
                - taxes
    """

    if TIME_SIMULATION:
        start_time = perf_counter()

    #print("DEBUG tax_filing_status:", sim_config.tax_filing_status)
    #print("DEBUG second_person_enabled:", sim_config.second_person_enabled)

    #print('num_sims: '+str(num_sims))

    # Risk analysis measures investable portfolio assets only.
    if sim_config.results_mode == "risk_analysis" and sim_config.sim_type == "portfolio_sim":
        sim_config = replace(sim_config, include_realestate=False)

    run_context = RunContext()
    years_to_simulate = sim_config.years_to_simulate
    second_person_enabled = sim_config.second_person_enabled

    run_context.roth_flows_active = False

    for flow in sim_config.roth_flows:
        if not flow["enabled"] or flow["amount"] == 0.0:
            continue

        if flow["owner"] == "wife" and not second_person_enabled:
            continue

        run_context.roth_flows_active = True
        break

    run_context.zero_funded_roth_contributions = {
        rothEngine.ROTH_IRA_CONTRIBUTION: {
            "husband": 0.0,
            "wife": 0.0,
            "total": 0.0,
        },
        rothEngine.ROTH_WORKPLACE_CONTRIBUTION: {
            "husband": 0.0,
            "wife": 0.0,
            "total": 0.0,
        },
        "total": 0.0,
    }

    run_context.husband_rmd_start_age = determine_rmd_start_age(sim_config.start_year, husband.age)

    if second_person_enabled:
        run_context.wife_rmd_start_age = determine_rmd_start_age(sim_config.start_year, wife.age)

    risk_analysis_mode = getattr(sim_config, "risk_analysis_mode", "monte_carlo")

    historical_window_mode_active = (
        sim_config.results_mode == "risk_analysis"
        and sim_config.sim_type == "portfolio_sim"
        and risk_analysis_mode == "historical_windows"
    )

    # Historical rolling-window mode uses one simulation per valid window.
    # Ignore the incoming num_sims in that mode.
    effective_num_sims = num_sims

    withdrawal_start_year = _find_first_withdrawal_year(
        sim_config,
        husband,
        wife,
        years_to_simulate,
    )

    monteCarloEngine.prepare_market_path_sampling(sim_config, run_context=run_context)
    market_paths = monteCarloEngine.prepare_monte_carlo_paths(
        sim_config, effective_num_sims, years_to_simulate, run_context)
    
    if historical_window_mode_active:
        effective_num_sims = int(getattr(run_context, 'hist_num_windows', 0))
        if effective_num_sims <= 0:
            diagnosticEngine.raise_internal_error("Historical rolling-window mode prepared zero windows.", sim_config,
                                                  context={"effective_num_sims": effective_num_sims,
                                                           "years_to_simulate": years_to_simulate}, run_context=run_context)

    # --------------------------
    # Initialize results containers
    # --------------------------
    if DEBUG_SIMULATION:
        balances_only = False

    if balances_only:
        # Portfolio projections require annual balances for every simulation.
        # MAGI history is also required for the two-year IRMAA lookback.
        # Avoid allocating the detailed reporting arrays.

        shape = (effective_num_sims, years_to_simulate + 1)

        results = {
            "year": np.zeros(shape),
            "total_assets": np.zeros(shape),
            "magi": np.zeros(shape),
            "effective_end_index": np.full(effective_num_sims, years_to_simulate, dtype=int),
        }

        if historical_window_mode_active:
            results["historical_window_start_year"] = np.full(effective_num_sims, -1, dtype=int)
            results["historical_window_end_year"] = np.full(effective_num_sims, -1, dtype=int)
    else:
        results = {
            "year": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "total_assets": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "pre_tax_assets": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "post_tax_assets": np.zeros((effective_num_sims, years_to_simulate + 1)),
        
            "pre_tax_equity": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "pre_tax_bonds": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "pre_tax_cash": np.zeros((effective_num_sims, years_to_simulate + 1)),

            "post_tax_equity": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "post_tax_bonds": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "post_tax_cash": np.zeros((effective_num_sims, years_to_simulate + 1)),

            "roth_equity": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "roth_bonds": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "roth_cash": np.zeros((effective_num_sims, years_to_simulate + 1)),

            "hsa_equity": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "hsa_bonds": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "hsa_cash": np.zeros((effective_num_sims, years_to_simulate + 1)),

            "cash": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "bonds": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "real_estate": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "gross_income": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "net_income": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "net_profit": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "taxes": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "tax_bracket": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "taxable_ordinary_income": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "taxable_social_security": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "federal_agi": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "taxable_special_income": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "federal_bracket_lower_threshold": np.full((effective_num_sims, years_to_simulate + 1), -1.0),
            "federal_bracket_upper_threshold": np.full((effective_num_sims, years_to_simulate + 1), -1.0),
            "pre_tax_withdrawals": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "roth_withdrawals": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "hsa_qualified_withdrawals": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "hsa_taxable_withdrawals": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "hsa_withdrawals": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "expense_amt": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "uncovered_expense": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "funding_gap": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "scheduled_withdrawal": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "reinvested_rmd": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "cash_flow_shortfall": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "ira_401k": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "rmd_husband": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "rmd_wife": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "qcd_husband": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "qcd_wife": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "qcd_rmd_offset_husband": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "qcd_rmd_offset_wife": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "taxable_rmd_husband": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "taxable_rmd_wife": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "employee_401k_contributions": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "hsa_employee_contributions": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "hsa_employer_contributions": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "hsa_total_contributions": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "roth_ira_contributions": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "roth_workplace_contributions": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "roth_conversions": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "roth_total_flows": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "roth_assets": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "hsa_assets": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "fund_expenses": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "investment_gains": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "portfolio_deposits": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "portfolio_withdrawals": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "breakdown_by_class": {
                k: np.zeros((effective_num_sims, years_to_simulate + 1))
                for k in [
                    "work",
                    "pension",
                    "annuity",
                    "ss",
                    "rmd",
                    "withdrawal",
                    "tax_funding_withdrawal",
                    "bond_interest",
                    "cash_interest",
                    "qualified_equity_distributions",
                    "special_income",
                    "roth_conversion",
                ]
            },

            "net_income_husband": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "net_income_wife": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "bond_interest": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "cash_interest": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "qualified_equity_distributions": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "federal_ordinary_tax": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "federal_qualified_dividend_tax": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "payroll_tax": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "social_security_payroll_tax": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "medicare_tax": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "additional_medicare_tax": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "medicare_cost_husband": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "medicare_cost_wife": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "medicare_cost": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "magi": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "irmaa_husband": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "irmaa_wife": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "irmaa": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "irmaa_lookback_magi": np.full((effective_num_sims, years_to_simulate + 1), np.nan),
            "irmaa_lookback_available": np.zeros((effective_num_sims, years_to_simulate + 1), dtype=bool),
            "irmaa_level": np.full((effective_num_sims, years_to_simulate + 1), -1, dtype=int),
            "irmaa_lower_threshold": np.full((effective_num_sims, years_to_simulate + 1), np.nan),
            "irmaa_upper_threshold": np.full((effective_num_sims, years_to_simulate + 1), np.nan),
            "irmaa_filing_status_single": np.zeros((effective_num_sims, years_to_simulate + 1), dtype=bool),
            "husband_alive": np.zeros((effective_num_sims, years_to_simulate + 1), dtype=bool),
            "wife_alive": np.zeros((effective_num_sims, years_to_simulate + 1), dtype=bool),
            "husband_death_event": np.zeros((effective_num_sims, years_to_simulate + 1), dtype=bool),
            "wife_death_event": np.zeros((effective_num_sims, years_to_simulate + 1), dtype=bool),
            "survivor_state": np.zeros((effective_num_sims, years_to_simulate + 1), dtype=bool),
            "survivor_expense_factor": np.ones((effective_num_sims, years_to_simulate + 1)),
            "filing_status_single": np.zeros((effective_num_sims, years_to_simulate + 1), dtype=bool),
            "terminal_year": np.full((effective_num_sims,), -1, dtype=int),
            "effective_end_index": np.full((effective_num_sims,), years_to_simulate, dtype=int),
            "state_income_tax": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "emergency_pre_tax_used": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "final_tax_delta": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "final_tax_delta_deducted": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "final_tax_delta_uncovered": np.zeros((effective_num_sims, years_to_simulate + 1)),
            "sequence_risk_active": np.zeros((effective_num_sims,), dtype=bool),
            "sequence_risk_start_year": np.full((effective_num_sims,), -1, dtype=int),
            "sequence_risk_end_year": np.full((effective_num_sims,), -1, dtype=int), 
        
            "historical_window_start_year": np.full((effective_num_sims,), -1, dtype=int),
            "historical_window_end_year": np.full((effective_num_sims,), -1, dtype=int),
        }

    run_context.post_tax_equity_dividend_yield_normalized = max(0.0, float(getattr(sim_config, 'post_tax_equity_dividend_yield', 0.0)))

    taxEngine.prepare_tax_run_context(sim_config, run_context)
    medicareEngine.prepare_medicare_run_context(sim_config, run_context)

    if sim_config.inflation_mode == "real":
        real_discount_factors = np.empty((effective_num_sims, years_to_simulate + 1))

    if PROFILE_SIMULATION:
        import cProfile
        import pstats

        profiler = cProfile.Profile()
        profiler.enable()

    if PROFILE_LINES:
        from line_profiler import LineProfiler

        line_profiler = LineProfiler()
        # line_profiler.add_function(simulate_expense_year)
        line_profiler.add_function(taxEngine.calculate_total_income_tax_split)
        line_profiler.enable_by_count()

    year_result = YearResult()

    household_schedule = _build_household_schedule(
        sim_config, husband, wife, years_to_simulate)

    # Household history is identical across all simulation paths.
    for year, schedule_row in enumerate(household_schedule):
        mortality_state = schedule_row[2]
        death_events = schedule_row[3]
        filing_status_single = schedule_row[4]

        results["year"][:, year] = sim_config.start_year + year

        if balances_only:
            continue

        results["husband_alive"][:, year] = mortality_state["husband_alive"]
        results["wife_alive"][:, year] = mortality_state["wife_alive"]
        results["survivor_state"][:, year] = mortality_state["survivor_state"]
        results["survivor_expense_factor"][:, year] = mortality_state["survivor_expense_factor"]
        results["filing_status_single"][:, year] = filing_status_single

        if year > 0:
            results["husband_death_event"][:, year] = death_events["husband_death_event"]
            results["wife_death_event"][:, year] = death_events["wife_death_event"]

    # Constant-inflation paths share the same prepared Roth schedule.
    roth_schedule = None

    irmaa_enabled = sim_config.irmaa_enabled

    if not irmaa_enabled:
        irmaa_result = {
            "husband": 0.0,
            "wife": 0.0,
            "total": 0.0,
            "lookback_magi": 0.0,
            "lookback_available": False,
            "level": None,
            "lower_threshold": None,
            "upper_threshold": None,
            "filing_status_single": False,
        }

    # --------------------------
    # Simulation loop
    # --------------------------
    for s in range(effective_num_sims):

        path_context = PathContext()
        sim_data = SimData(sim_config, run_context, path_context)
        # Initialize portfolios
        h_port = portfolioEngine.create_sim_portfolio(husband_portfolio, sim_config, run_context=run_context)
        if second_person_enabled:
            w_port = portfolioEngine.create_sim_portfolio(wife_portfolio, sim_config, run_context=run_context)
        else:
            w_port = portfolioEngine.create_empty_sim_portfolio(sim_config)

        if historical_window_mode_active:
            path_context.active_historical_sim_index = s
        else:
            path_context.active_historical_sim_index = None

        # Rebuild inflation-driven caches for the active simulation path/window.
        taxEngine.initialize_tax_engine_for_simulation(sim_config, run_context=run_context, path_context=path_context)
        incomeEngine.initialize_income_engine_for_simulation(husband, wife, sim_config, run_context=run_context, path_context=path_context)
        expenseEngine.initialize_expense_engine_for_simulation(sim_config, run_context=run_context, path_context=path_context)
        medicareEngine.initialize_medicare_engine_for_simulation(sim_config, run_context=run_context, path_context=path_context)

        if run_context.roth_flows_active:
            if roth_schedule is None:
                rothEngine.initialize_roth_engine_for_simulation(
                    sim_config, husband, wife, run_context=run_context,
                    path_context=path_context)

                if not historical_window_mode_active:
                    roth_schedule = (
                        path_context.roth_scheduled_flows,
                        path_context.roth_active_years,
                        path_context.roth_inflation_factor_cache)
            else:
                (path_context.roth_scheduled_flows,
                 path_context.roth_active_years,
                 path_context.roth_inflation_factor_cache) = roth_schedule

        # Optional but recommended: reset per-simulation cached withdrawal base.
        path_context.ret_withdraw_base_dollars = None
        
        if market_paths is not None:
            market_path = market_paths[s]
        else:
            market_path = monteCarloEngine.generate_market_path(
                sim_config, years_to_simulate, sim_index=s, run_context=run_context)

        market_path, sequence_risk_meta = monteCarloEngine.apply_sequence_risk_overlay(
            market_path=market_path, sim_config=sim_config, years_to_simulate=years_to_simulate,
            withdrawal_start_year=withdrawal_start_year,
        )

        # Convert NumPy scalars to native Python floats before simulation.
        for key in market_path:
            market_path[key] = market_path[key].tolist()

        historical_window_mode_active = (
            sim_config.results_mode == "risk_analysis"
            and sim_config.sim_type == "portfolio_sim"
            and risk_analysis_mode == "historical_windows"
        )

        if historical_window_mode_active:
            start_idx = int(run_context.hist_window_start_indices[s])
            end_idx = start_idx + years_to_simulate - 1

            results["historical_window_start_year"][s] = int(run_context.hist_years[start_idx])
            results["historical_window_end_year"][s] = int(run_context.hist_years[end_idx])

        if not balances_only:
            results["sequence_risk_active"][s] = sequence_risk_meta["applied"]
            results["sequence_risk_start_year"][s] = (
                sequence_risk_meta["start_year"]
                if sequence_risk_meta["start_year"] is not None else -1
            )
            results["sequence_risk_end_year"][s] = (
                sequence_risk_meta["end_year"]
                if sequence_risk_meta["end_year"] is not None else -1
            )

        if sim_config.inflation_mode == "real":
            if historical_window_mode_active:
                real_discount_factors[s, :] = monteCarloEngine.build_historical_inflation_factor_path(
                    sim_config=sim_config,
                    years_to_simulate=years_to_simulate,
                    sim_index=s, run_context=run_context)
            else:
                for t in range(years_to_simulate + 1):
                    real_discount_factors[s, t] = (1.0 + run_context.constant_inflation_rate) ** t

        # Year 0 - initial state
        results["total_assets"][s,0] = h_port.total_value + (w_port.total_value if second_person_enabled else 0) + \
                                       (h_port.re_post + (w_port.re_post if second_person_enabled else 0) if sim_config.include_realestate else 0)
        if not balances_only:
            results["pre_tax_assets"][s,0] = h_port.total_value_pre + (w_port.total_value_pre if second_person_enabled else 0)

            results["pre_tax_equity"][s,0] = (h_port.eq_pre + (w_port.eq_pre if second_person_enabled else 0))
            results["pre_tax_bonds"][s,0] = (h_port.bd_pre + (w_port.bd_pre if second_person_enabled else 0))
            results["pre_tax_cash"][s,0] = (h_port.cs_pre + (w_port.cs_pre if second_person_enabled else 0))

            results["post_tax_equity"][s,0] = (h_port.eq_post + (w_port.eq_post if second_person_enabled else 0))
            results["post_tax_bonds"][s,0] = (h_port.bd_post + (w_port.bd_post if second_person_enabled else 0))
            results["post_tax_cash"][s,0] = (h_port.cs_post + (w_port.cs_post if second_person_enabled else 0))

            results["roth_equity"][s,0] = (h_port.eq_roth + (w_port.eq_roth if second_person_enabled else 0))
            results["roth_bonds"][s,0] = (h_port.bd_roth + (w_port.bd_roth if second_person_enabled else 0))
            results["roth_cash"][s,0] = (h_port.cs_roth+ (w_port.cs_roth if second_person_enabled else 0)) 

            results["hsa_equity"][s,0] = (h_port.hsa_eq + (w_port.hsa_eq if second_person_enabled else 0))
            results["hsa_bonds"][s,0] = (h_port.hsa_bd + (w_port.hsa_bd if second_person_enabled else 0))
            results["hsa_cash"][s,0] = (h_port.hsa_cs + (w_port.hsa_cs if second_person_enabled else 0))
        
            results["post_tax_assets"][s,0] = h_port.total_value_post + (w_port.total_value_post if second_person_enabled else 0)

            results["roth_assets"][s,0] = h_port.total_value_roth + (w_port.total_value_roth if second_person_enabled else 0)
            results["hsa_assets"][s,0] = h_port.total_value_hsa + (w_port.total_value_hsa if second_person_enabled else 0)
            results["cash"][s,0] = h_port.total_value_cash + (w_port.total_value_cash if second_person_enabled else 0)
            results["bonds"][s,0] = h_port.total_value_bonds + (w_port.total_value_bonds if second_person_enabled else 0)
            results["real_estate"][s,0] = h_port.re_post + (w_port.re_post if second_person_enabled else 0)

        (curr_h_age, curr_w_age, mortality_state, death_events, filing_status_single, 
         use_expenses, lookback_filing_status_single, age_65_count) = household_schedule[0]

        if mortality_state["household_members_alive"] == 0:
            if not balances_only:
                results["terminal_year"][s] = sim_config.start_year

            results["effective_end_index"][s] = 0
            continue

        path_context.ret_withdraw_base_dollars = None

        # Years 1..N
        for year in range(1, years_to_simulate + 1):
            (curr_h_age, curr_w_age, mortality_state, death_events, filing_status_single,
             use_expenses, lookback_filing_status_single, age_65_count) = household_schedule[year]

            if second_person_enabled and mortality_state["household_members_alive"] == 1:
                if death_events["husband_death_event"]:
                    portfolioEngine.transfer_portfolio_to_survivor(h_port, w_port)
                elif death_events["wife_death_event"]:
                    portfolioEngine.transfer_portfolio_to_survivor(w_port, h_port)

            if mortality_state["household_members_alive"] == 0:
                if not balances_only:
                    results["terminal_year"][s] = sim_config.start_year + year

                results["effective_end_index"][s] = year

                # The final death snapshot has no additional year of inflation.
                if sim_config.inflation_mode == "real":
                    real_discount_factors[s, year] = real_discount_factors[s, year - 1]

                _store_terminal_portfolio_state(
                    results, s, year, h_port, w_port, second_person_enabled, sim_config, balances_only)
                break

            year_cache = taxEngine.prepare_tax_year_cache(
                year, sim_config, household_schedule[year], run_context, path_context)

            lookback_magi, lookback_available = medicareEngine.get_irmaa_lookback_magi(
                year, s, results, sim_config)

            if irmaa_enabled:
                irmaa_result = medicareEngine.calculate_household_irmaa(
                    husband, wife, curr_h_age, curr_w_age, year, second_person_enabled,
                    mortality_state["husband_alive"], mortality_state["wife_alive"],
                    lookback_magi, lookback_available, lookback_filing_status_single,
                    sim_config, run_context=run_context, path_context=path_context)
            else:
                irmaa_result["lookback_magi"] = lookback_magi
                irmaa_result["lookback_available"] = lookback_available
                irmaa_result["filing_status_single"] = lookback_filing_status_single

            year_returns = {
                "eq": market_path["eq"][year],
                "bd": market_path["bd"][year],
                "cs": market_path["cs"][year],
                "re": market_path["re"][year],
            }

            # Measure investment gains on opening financial assets before fees and transactions.
            if not balances_only:
                equities = h_port.total_value_equity
                bonds = h_port.total_value_bonds
                cash = h_port.total_value_cash
                if second_person_enabled:
                    equities += w_port.total_value_equity
                    bonds += w_port.total_value_bonds
                    cash += w_port.total_value_cash

                gains = equities * year_returns["eq"] + bonds * year_returns["bd"] + cash * year_returns["cs"]
                results["investment_gains"][s, year] = gains

            if use_expenses:
                simulate_expense_year(
                    h_port, w_port, husband, wife, expenses, sim_data, year, year_cache, curr_h_age, curr_w_age,
                    year_returns, second_person_enabled, mortality_state["husband_alive"],
                    mortality_state["wife_alive"], mortality_state["survivor_expense_factor"],
                    irmaa_result, year_result)
            else:
                simulate_withdrawal_year(
                    h_port, w_port, husband, wife, sim_data, year, year_cache, curr_h_age, curr_w_age, year_returns,
                    second_person_enabled, mortality_state["husband_alive"], mortality_state["wife_alive"],
                    irmaa_result, year_result)

            # Temporary NumPy scalar detection.
            if NUMPY_TYPE_DETECTOR:
                for port in (h_port, w_port):
                    for name, value in vars(port).items():
                        if isinstance(value, np.generic):
                            raise TypeError(
                                f"NumPy scalar detected: {name}, "
                                f"year={year}, type={type(value)}")

            # All simulations require household balances and MAGI history.
            total_assets = h_port.total_value
            if second_person_enabled:
                total_assets += w_port.total_value

            if sim_config.include_realestate:
                real_estate = h_port.re_post
                if second_person_enabled:
                    real_estate += w_port.re_post
                total_assets += real_estate

            results["total_assets"][s, year] = total_assets
            results["magi"][s, year] = year_result.magi

            if balances_only:
                continue

            income = year_result.income

            gross_income = year_result.gross_income
            net_income = year_result.net_income
            net_profit = year_result.net_profit
            net_income_husband = year_result.net_income_husband
            net_income_wife = year_result.net_income_wife

            total_tax = year_result.total_tax
            federal_marginal_rate = year_result.federal_marginal_rate
            taxable_ordinary_income = year_result.taxable_ordinary_income
            taxable_social_security = year_result.taxable_social_security
            federal_agi = year_result.federal_agi
            federal_bracket_lower_threshold = year_result.federal_bracket_lower_threshold
            federal_bracket_upper_threshold = year_result.federal_bracket_upper_threshold
            federal_ordinary_tax = year_result.federal_ordinary_tax
            federal_qualified_dividend_tax = year_result.federal_qualified_dividend_tax
            state_income_tax = year_result.state_income_tax

            payroll_tax = year_result.payroll_tax
            social_security_payroll_tax = year_result.social_security_payroll_tax
            medicare_tax = year_result.medicare_tax
            additional_medicare_tax = year_result.additional_medicare_tax

            medicare_cost_husband = year_result.medicare_cost_husband
            medicare_cost_wife = year_result.medicare_cost_wife
            medicare_cost = year_result.medicare_cost

            irmaa_husband = year_result.irmaa_husband
            irmaa_wife = year_result.irmaa_wife
            irmaa = year_result.irmaa
            irmaa_lookback_magi = year_result.irmaa_lookback_magi
            irmaa_lookback_available = year_result.irmaa_lookback_available

            expense_amt = year_result.expense_amt
            uncovered_expense = year_result.uncovered_expense
            funding_gap = year_result.funding_gap
            cash_flow_shortfall = year_result.cash_flow_shortfall

            rmd_h = year_result.rmd_h
            rmd_w = year_result.rmd_w

            qcd_h = year_result.qcd_h
            qcd_w = year_result.qcd_w
            qcd_rmd_offset_h = year_result.qcd_rmd_offset_h
            qcd_rmd_offset_w = year_result.qcd_rmd_offset_w
            taxable_rmd_h = year_result.taxable_rmd_h
            taxable_rmd_w = year_result.taxable_rmd_w

            pre_tax_withdrawal = year_result.pre_tax_withdrawal
            wd_roth = year_result.wd_roth
            wd_hsa = year_result.wd_hsa
            qualified_hsa_withdrawal = year_result.qualified_hsa_withdrawal
            taxable_hsa_withdrawal = year_result.taxable_hsa_withdrawal
            emergency_pre_tax_used = year_result.emergency_pre_tax_used

            ira_401k = year_result.ira_401k
            employee_401k_total = year_result.employee_401k_total
            hsa_employee_total = year_result.hsa_employee_total
            hsa_employer_total = year_result.hsa_employer_total
            hsa_total_contributions = year_result.hsa_total_contributions

            funded_roth_contributions = year_result.funded_roth_contributions
            roth_conversion_total = year_result.roth_conversion_total

            bond_interest = year_result.bond_interest
            cash_interest = year_result.cash_interest
            qualified_equity_distributions = year_result.qualified_equity_distributions

            fund_expenses = year_result.fund_expenses

            final_tax_delta = year_result.final_tax_delta
            final_tax_delta_deducted = year_result.final_tax_delta_deducted
            final_tax_delta_uncovered = year_result.final_tax_delta_uncovered


            if DEBUG_SIMULATION:
                if s == 0 and year >= years_to_simulate - 2:
                    print("")
                    print("DEBUG FINAL YEARS")
                    print("year index:", year)
                    print("calendar year:", sim_config.start_year + year)
                    print("husband age:", curr_h_age)
                    print("use_expenses:", use_expenses)
                    print("income total:", income["total"])
                    print("income by class:", income["by_class"])
                    print("gross work income:", income["by_class"].get("work", 0.0))
                    print("bond interest:", bond_interest)
                    print("cash interest:", cash_interest)
                    print("qualified equity distributions:", qualified_equity_distributions)
                    print("emergency pre-tax:", emergency_pre_tax_used)
                    print("federal ordinary tax:", federal_ordinary_tax)
                    print("federal qualified tax:", federal_qualified_dividend_tax)
                    print("state tax:", state_income_tax)
                    print("payroll tax:", payroll_tax)
                    print("total tax:", total_tax)

            # Store results
            pre_tax = h_port.total_value_pre + (w_port.total_value_pre if second_person_enabled else 0)
            post_tax = h_port.total_value_post + (w_port.total_value_post if second_person_enabled else 0)
            roth = h_port.total_value_roth + (w_port.total_value_roth if second_person_enabled else 0)
            hsa = h_port.total_value_hsa + (w_port.total_value_hsa if second_person_enabled else 0)

            pre_tax_equity = (h_port.eq_pre + (w_port.eq_pre if second_person_enabled else 0))
            pre_tax_bonds = (h_port.bd_pre + (w_port.bd_pre if second_person_enabled else 0))
            pre_tax_cash = (h_port.cs_pre + (w_port.cs_pre if second_person_enabled else 0))

            post_tax_equity = (h_port.eq_post + (w_port.eq_post if second_person_enabled else 0))
            post_tax_bonds = (h_port.bd_post + (w_port.bd_post if second_person_enabled else 0))
            post_tax_cash = (h_port.cs_post + (w_port.cs_post if second_person_enabled else 0))

            roth_equity = (h_port.eq_roth + (w_port.eq_roth if second_person_enabled else 0))
            roth_bonds = (h_port.bd_roth + (w_port.bd_roth if second_person_enabled else 0))
            roth_cash = (h_port.cs_roth + (w_port.cs_roth if second_person_enabled else 0))

            hsa_equity = (h_port.hsa_eq + (w_port.hsa_eq if second_person_enabled else 0))
            hsa_bonds = (h_port.hsa_bd + (w_port.hsa_bd if second_person_enabled else 0))
            hsa_cash = (h_port.hsa_cs + (w_port.hsa_cs if second_person_enabled else 0))

            cash = h_port.total_value_cash + (w_port.total_value_cash if second_person_enabled else 0)
            bonds = h_port.total_value_bonds + (w_port.total_value_bonds if second_person_enabled else 0)
            real_estate = h_port.re_post + (w_port.re_post if second_person_enabled else 0)

            #print("income-net: "+str(net_income))
            #print("income-total: "+str(income["total"]))
            #print("ira_401k: "+str(ira_401k))
            #print("emergency_pre_tax_used: "+str(emergency_pre_tax_used))

            results["pre_tax_assets"][s,year] = pre_tax
            results["post_tax_assets"][s,year] = post_tax

            results["pre_tax_equity"][s,year] = pre_tax_equity
            results["pre_tax_bonds"][s,year] = pre_tax_bonds
            results["pre_tax_cash"][s,year] = pre_tax_cash

            results["post_tax_equity"][s,year] = post_tax_equity
            results["post_tax_bonds"][s,year] = post_tax_bonds
            results["post_tax_cash"][s,year] = post_tax_cash

            results["roth_equity"][s,year] = roth_equity
            results["roth_bonds"][s,year] = roth_bonds
            results["roth_cash"][s,year] = roth_cash

            results["hsa_equity"][s,year] = hsa_equity
            results["hsa_bonds"][s,year] = hsa_bonds
            results["hsa_cash"][s,year] = hsa_cash

            results["roth_assets"][s,year] = roth
            results["hsa_assets"][s,year] = hsa
            results["cash"][s,year] = cash
            results["bonds"][s,year] = bonds
            results["real_estate"][s,year] = real_estate
            results["gross_income"][s,year] = gross_income
            results["net_income"][s,year] = net_income
            results["net_profit"][s,year] = net_profit
            results["taxes"][s,year] = total_tax
            results["tax_bracket"][s,year] = federal_marginal_rate
            results["taxable_ordinary_income"][s,year] = taxable_ordinary_income
            results["taxable_social_security"][s,year] = taxable_social_security
            results["federal_agi"][s,year] = federal_agi
            results["taxable_special_income"][s, year] = income["taxable_special_income"]
            results["federal_bracket_lower_threshold"][s,year] = federal_bracket_lower_threshold
            results["federal_bracket_upper_threshold"][s,year] = federal_bracket_upper_threshold
            results["expense_amt"][s,year] = expense_amt
            results["uncovered_expense"][s, year] = uncovered_expense
            results["funding_gap"][s, year] = funding_gap
            results["scheduled_withdrawal"][s, year] = year_result.scheduled_withdrawal
            results["reinvested_rmd"][s, year] = year_result.reinvested_rmd
            results["cash_flow_shortfall"][s, year] = cash_flow_shortfall
            results["ira_401k"][s, year] = ira_401k
            results["employee_401k_contributions"][s, year] = employee_401k_total
            results["hsa_employee_contributions"][s, year] = hsa_employee_total
            results["hsa_employer_contributions"][s, year] = hsa_employer_total
            results["hsa_total_contributions"][s, year] = hsa_total_contributions

            results["roth_ira_contributions"][s, year] = (
                funded_roth_contributions[
                    rothEngine.ROTH_IRA_CONTRIBUTION
                ]["total"]
            )

            results["roth_workplace_contributions"][s, year] = (
                funded_roth_contributions[
                    rothEngine.ROTH_WORKPLACE_CONTRIBUTION
                ]["total"]
            )

            results["roth_conversions"][s, year] = (
                roth_conversion_total
            )

            results["roth_total_flows"][s, year] = (
                funded_roth_contributions["total"]
                + roth_conversion_total
            )

            results["rmd_husband"][s, year] = rmd_h
            results["rmd_wife"][s, year] = rmd_w
            results["qcd_husband"][s, year] = qcd_h
            results["qcd_wife"][s, year] = qcd_w
            results["qcd_rmd_offset_husband"][s, year] = qcd_rmd_offset_h
            results["qcd_rmd_offset_wife"][s, year] = qcd_rmd_offset_w
            results["taxable_rmd_husband"][s, year] = taxable_rmd_h
            results["taxable_rmd_wife"][s, year] = taxable_rmd_w
            results["fund_expenses"][s, year] = fund_expenses        
            deposits = ira_401k + hsa_total_contributions + funded_roth_contributions["total"]
            results["portfolio_deposits"][s, year] = deposits + year_result.savings_deposits
            results["portfolio_withdrawals"][s, year] = year_result.portfolio_withdrawals            
            results["bond_interest"][s, year] = bond_interest
            results["cash_interest"][s, year] = cash_interest
            results["qualified_equity_distributions"][s, year] = qualified_equity_distributions
            results["federal_ordinary_tax"][s,year] = federal_ordinary_tax
            results["federal_qualified_dividend_tax"][s,year] = federal_qualified_dividend_tax
            results["payroll_tax"][s,year] = payroll_tax
            results["social_security_payroll_tax"][s,year] = social_security_payroll_tax
            results["medicare_tax"][s,year] = medicare_tax
            results["additional_medicare_tax"][s,year] = additional_medicare_tax
            results["medicare_cost_husband"][s,year] = medicare_cost_husband
            results["medicare_cost_wife"][s,year] = medicare_cost_wife
            results["medicare_cost"][s,year] = medicare_cost
            results["irmaa_husband"][s,year] = irmaa_husband
            results["irmaa_wife"][s,year] = irmaa_wife
            results["irmaa"][s,year] = irmaa
            results["irmaa_lookback_magi"][s,year] = irmaa_lookback_magi
            results["irmaa_lookback_available"][s,year] = irmaa_lookback_available
            if irmaa_result["level"] is not None:
                results["irmaa_level"][s,year] = irmaa_result["level"]

            if irmaa_result["lower_threshold"] is not None:
                results["irmaa_lower_threshold"][s,year] = irmaa_result["lower_threshold"]

            if irmaa_result["upper_threshold"] is not None:
                results["irmaa_upper_threshold"][s,year] = irmaa_result["upper_threshold"]

            results["irmaa_filing_status_single"][s,year] = irmaa_result["filing_status_single"]
            results["state_income_tax"][s,year] = state_income_tax
            results["emergency_pre_tax_used"][s,year] = emergency_pre_tax_used
            results["pre_tax_withdrawals"][s, year] = pre_tax_withdrawal
            results["roth_withdrawals"][s, year] = wd_roth
            results["hsa_withdrawals"][s, year] = wd_hsa
            results["hsa_qualified_withdrawals"][s, year] = qualified_hsa_withdrawal
            results["hsa_taxable_withdrawals"][s, year] = taxable_hsa_withdrawal
            results["final_tax_delta"][s,year] = final_tax_delta
            results["final_tax_delta_deducted"][s,year] = final_tax_delta_deducted
            results["final_tax_delta_uncovered"][s,year] = final_tax_delta_uncovered

            # Breakdown by class
            for key in results["breakdown_by_class"]:
                results["breakdown_by_class"][key][s, year] = (
                    income["by_class"][key]
                )
            results["net_income_husband"][s, year] = net_income_husband
            results["net_income_wife"][s, year] = net_income_wife

    # print('total_assets: '+str(results["total_assets"][0]))

    if PROFILE_SIMULATION:
        profiler.disable()

        stats = pstats.Stats(profiler)
        stats.sort_stats("cumulative").print_stats(40)
        #stats.print_callees("apply_net_income_couple")

        #stats.print_callers("builtins.max")
        #stats.print_callers("'get' of 'dict' objects")
    if PROFILE_LINES:
        line_profiler.disable_by_count()
        line_profiler.print_stats(output_unit=1e-3)

    # --------------------------
    # Deflate arrays if real dollars requested
    # --------------------------
    if sim_config.inflation_mode == "real":
        discount_factors = real_discount_factors
        results["total_assets"] = results["total_assets"] / discount_factors

    if balances_only:
        reduced = {
            "year": results["year"],
            "total_assets": results["total_assets"],
            "effective_end_index": results["effective_end_index"]
        }

        if historical_window_mode_active:
            reduced["historical_window_start_year"] = results["historical_window_start_year"]
            reduced["historical_window_end_year"] = results["historical_window_end_year"]

        results = reduced

    elif sim_config.inflation_mode == "real":
        results["pre_tax_assets"]       = results["pre_tax_assets"]     / discount_factors
        results["post_tax_assets"]      = results["post_tax_assets"]    / discount_factors
        
        results["pre_tax_equity"]       = results["pre_tax_equity"]     / discount_factors
        results["pre_tax_bonds"]        = results["pre_tax_bonds"]      / discount_factors
        results["pre_tax_cash"]         = results["pre_tax_cash"]       / discount_factors

        results["post_tax_equity"]      = results["post_tax_equity"]    / discount_factors
        results["post_tax_bonds"]       = results["post_tax_bonds"]     / discount_factors
        results["post_tax_cash"]        = results["post_tax_cash"]      / discount_factors

        results["roth_equity"]          = results["roth_equity"]        / discount_factors
        results["roth_bonds"]           = results["roth_bonds"]         / discount_factors
        results["roth_cash"]            = results["roth_cash"]          / discount_factors
        results["roth_assets"]          = results["roth_assets"]        / discount_factors

        results["hsa_equity"]           = results["hsa_equity"]         / discount_factors
        results["hsa_bonds"]            = results["hsa_bonds"]          / discount_factors
        results["hsa_cash"]             = results["hsa_cash"]           / discount_factors
        results["hsa_assets"]           = results["hsa_assets"]         / discount_factors
        results["cash"]                 = results["cash"]               / discount_factors
        results["bonds"]                = results["bonds"]              / discount_factors
        results["real_estate"]          = results["real_estate"]        / discount_factors
        results["net_income"]           = results["net_income"]         / discount_factors
        results["net_income_husband"]   = results["net_income_husband"] / discount_factors
        results["net_income_wife"]      = results["net_income_wife"]    / discount_factors
        results["gross_income"]         = results["gross_income"]       / discount_factors
        results["net_profit"]           = results["net_profit"]         / discount_factors
        results["taxes"]                = results["taxes"]              / discount_factors
        results["taxable_ordinary_income"] = results["taxable_ordinary_income"] / discount_factors
        results["taxable_social_security"] = results["taxable_social_security"] / discount_factors
        results["federal_agi"] = results["federal_agi"] / discount_factors
        results["taxable_special_income"] /= discount_factors
        valid_lower = results["federal_bracket_lower_threshold"] >= 0.0
        valid_upper = results["federal_bracket_upper_threshold"] >= 0.0
        results["federal_bracket_lower_threshold"][valid_lower] /= discount_factors[valid_lower]
        results["federal_bracket_upper_threshold"][valid_upper] /= discount_factors[valid_upper]
        results["expense_amt"]          = results["expense_amt"]        / discount_factors
        results["uncovered_expense"]    = results["uncovered_expense"]  / discount_factors
        results["funding_gap"]          = results["funding_gap"]        / discount_factors
        results["ira_401k"]             = results["ira_401k"]           / discount_factors
        results["employee_401k_contributions"] = (
            results["employee_401k_contributions"]
            / discount_factors
        )
        results["roth_ira_contributions"] = (
            results["roth_ira_contributions"] / discount_factors
        )
        results["roth_workplace_contributions"] = (
            results["roth_workplace_contributions"] / discount_factors
        )
        results["roth_conversions"] = (
            results["roth_conversions"] / discount_factors
        )
        results["roth_total_flows"] = (
            results["roth_total_flows"] / discount_factors
        )
        results["hsa_employee_contributions"] = (
            results["hsa_employee_contributions"] / discount_factors
        )
        results["hsa_employer_contributions"] = (
            results["hsa_employer_contributions"] / discount_factors
        )
        results["hsa_total_contributions"] = (
            results["hsa_total_contributions"] / discount_factors
        )
        results["rmd_husband"] = results["rmd_husband"] / discount_factors
        results["rmd_wife"] = results["rmd_wife"] / discount_factors
        for key in ("qcd_husband", "qcd_wife", "qcd_rmd_offset_husband", "qcd_rmd_offset_wife",
                    "taxable_rmd_husband", "taxable_rmd_wife", "scheduled_withdrawal", "reinvested_rmd"):
            results[key] = results[key] / discount_factors

        results["fund_expenses"]        = results["fund_expenses"]      / discount_factors
        for key in ("investment_gains", "portfolio_deposits", "portfolio_withdrawals"):
            results[key] /= discount_factors
        results["bond_interest"]        = results["bond_interest"]      / discount_factors
        results["cash_interest"]        = results["cash_interest"]      / discount_factors
        results["qualified_equity_distributions"]  = results["qualified_equity_distributions"] / discount_factors

        results["federal_ordinary_tax"] = results["federal_ordinary_tax"] / discount_factors
        results["federal_qualified_dividend_tax"] = results["federal_qualified_dividend_tax"] / discount_factors
        results["state_income_tax"]     = results["state_income_tax"]   / discount_factors
        results["payroll_tax"] = results["payroll_tax"] / discount_factors
        results["social_security_payroll_tax"] = results["social_security_payroll_tax"] / discount_factors
        results["medicare_tax"] = results["medicare_tax"] / discount_factors
        results["additional_medicare_tax"] = results["additional_medicare_tax"] / discount_factors
        results["medicare_cost_husband"] = results["medicare_cost_husband"] / discount_factors
        results["medicare_cost_wife"] = results["medicare_cost_wife"] / discount_factors
        results["medicare_cost"] = results["medicare_cost"] / discount_factors
        results["magi"] = results["magi"] / discount_factors
        results["irmaa_husband"] = results["irmaa_husband"] / discount_factors
        results["irmaa_wife"] = results["irmaa_wife"] / discount_factors
        results["irmaa"] = results["irmaa"] / discount_factors
        results["irmaa_lookback_magi"] = results["irmaa_lookback_magi"] / discount_factors
        results["irmaa_lower_threshold"] = results["irmaa_lower_threshold"] / discount_factors
        results["irmaa_upper_threshold"] = results["irmaa_upper_threshold"] / discount_factors
        results["emergency_pre_tax_used"] = results["emergency_pre_tax_used"] / discount_factors
        results["pre_tax_withdrawals"] = results["pre_tax_withdrawals"] / discount_factors
        results["cash_flow_shortfall"] = (results["cash_flow_shortfall"] / discount_factors)
        results["roth_withdrawals"] = (results["roth_withdrawals"] / discount_factors)
        results["hsa_withdrawals"] = (results["hsa_withdrawals"] / discount_factors)
        results["hsa_qualified_withdrawals"] = results["hsa_qualified_withdrawals"] / discount_factors
        results["hsa_taxable_withdrawals"] = results["hsa_taxable_withdrawals"] / discount_factors
        results["final_tax_delta"] = results["final_tax_delta"] / discount_factors
        results["final_tax_delta_deducted"] = results["final_tax_delta_deducted"] / discount_factors
        results["final_tax_delta_uncovered"] = results["final_tax_delta_uncovered"] / discount_factors

        results["breakdown_by_class"]["work"]     = results["breakdown_by_class"]["work"]     / discount_factors
        results["breakdown_by_class"]["pension"]  = results["breakdown_by_class"]["pension"] / discount_factors
        results["breakdown_by_class"]["annuity"]  = results["breakdown_by_class"]["annuity"] / discount_factors
        results["breakdown_by_class"]["ss"]       = results["breakdown_by_class"]["ss"]       / discount_factors
        results["breakdown_by_class"]["rmd"]      = results["breakdown_by_class"]["rmd"]      / discount_factors
        results["breakdown_by_class"]["withdrawal"] = results["breakdown_by_class"]["withdrawal"] / discount_factors
        results["breakdown_by_class"]["special_income"] = results["breakdown_by_class"]["special_income"] / discount_factors
        results["breakdown_by_class"]["bond_interest"] = results["breakdown_by_class"]["bond_interest"] / discount_factors
        results["breakdown_by_class"]["cash_interest"] = results["breakdown_by_class"]["cash_interest"] / discount_factors
        results["breakdown_by_class"]["qualified_equity_distributions"] = \
                results["breakdown_by_class"]["qualified_equity_distributions"] / discount_factors
        results["breakdown_by_class"]["roth_conversion"] /= discount_factors
        results["breakdown_by_class"]["tax_funding_withdrawal"] /= discount_factors

    if TIME_SIMULATION:
        elapsed_time = perf_counter() - start_time
        print(f"Simulation Core time: {elapsed_time:.3f} seconds")

    if return_run_context:
        return results, run_context
    return results
    
