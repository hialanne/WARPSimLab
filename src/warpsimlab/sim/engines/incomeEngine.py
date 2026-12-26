# incomeEngine.py

from src.warpsimlab.sim.simulationObject import RunContext, PathContext, StateTaxIncome

from . import diagnosticEngine

def _build_income_inflation_factors(sim_config, run_context=None, path_context=None):
    years = sim_config.years_to_simulate + 1
    factors = [1.0] * years

    historical_mode_active = (
        sim_config.results_mode == "risk_analysis"
        and sim_config.sim_type == "portfolio_sim"
        and getattr(sim_config, "risk_analysis_mode", "monte_carlo") == "historical_windows"
        and getattr(path_context, 'active_historical_sim_index', None) is not None
        and getattr(run_context, 'hist_inflation', None) is not None
    )

    if historical_mode_active:
        start_idx = int(run_context.hist_window_start_indices[path_context.active_historical_sim_index])
        for y in range(1, years):
            annual_inflation = float(run_context.hist_inflation[start_idx + (y - 1)])
            factors[y] = factors[y - 1] * (1.0 + annual_inflation)
        return factors

    base_mult = 1.0 + run_context.constant_inflation_rate
    for y in range(1, years):
        factors[y] = factors[y - 1] * base_mult

    return factors


def _build_pension_factors(sim_config, inflation_adjustment_pct, run_context=None, path_context=None):
    years = sim_config.years_to_simulate + 1
    factors = [1.0] * years

    historical_mode_active = (
        sim_config.results_mode == "risk_analysis"
        and sim_config.sim_type == "portfolio_sim"
        and getattr(sim_config, "risk_analysis_mode", "monte_carlo") == "historical_windows"
        and getattr(path_context, 'active_historical_sim_index', None) is not None
        and getattr(run_context, 'hist_inflation', None) is not None
    )

    if historical_mode_active:
        start_idx = int(run_context.hist_window_start_indices[path_context.active_historical_sim_index])
        for y in range(1, years):
            annual_inflation = float(run_context.hist_inflation[start_idx + (y - 1)])
            pension_step = 1.0 + (
                annual_inflation * inflation_adjustment_pct / 100.0
            )
            factors[y] = factors[y - 1] * pension_step
        return factors

    pension_mult = 1.0 + (run_context.constant_inflation_rate * inflation_adjustment_pct / 100.0)
    for y in range(1, years):
        factors[y] = factors[y - 1] * pension_mult

    return factors


def _build_special_income_factor(sim_config, adjustment_mode, adjustment_pct, start_year, year, run_context=None, path_context=None):
    start_factor = path_context.income_inflation_factors[start_year]

    if year <= start_year or adjustment_mode == "none":
        return start_factor

    years_since_start = year - start_year

    if adjustment_mode == "fixed":
        return start_factor * (1.0 + adjustment_pct / 100.0) ** years_since_start

    if adjustment_mode != "inflation":
        raise ValueError(f"Unsupported special income adjustment mode: {adjustment_mode!r}")

    historical_mode_active = (
        sim_config.results_mode == "risk_analysis"
        and sim_config.sim_type == "portfolio_sim"
        and getattr(sim_config, "risk_analysis_mode", "monte_carlo") == "historical_windows"
        and getattr(path_context, 'active_historical_sim_index', None) is not None
        and getattr(run_context, 'hist_inflation', None) is not None
    )

    if historical_mode_active:
        hist_start_idx = int(run_context.hist_window_start_indices[path_context.active_historical_sim_index])
        factor = start_factor

        for y in range(start_year + 1, year + 1):
            annual_inflation = float(run_context.hist_inflation[hist_start_idx + (y - 1)])
            factor *= 1.0 + annual_inflation * adjustment_pct / 100.0

        return factor

    annual_step = run_context.constant_inflation_rate * adjustment_pct / 100.0
    return start_factor * (1.0 + annual_step) ** years_since_start


def _calculate_special_income_for_year(curr_husband_age, curr_wife_age, year, husband_alive, wife_alive, sim_config, run_context=None, path_context=None):
    """
    Calculate special income streams for the current simulation year.

    Special income:
      - is age-based by owner
      - stops when the owner is deceased
      - uses an amount entered in today's dollars
      - is inflated to nominal dollars through the year the stream begins
      - after starting, may follow inflation, a fixed annual increase, or no further increase
      - may be taxable or non-taxable
      - is not payroll wage income
    """
    taxable_special_income = 0.0
    non_taxable_special_income = 0.0
    keep_detail = getattr(run_context, "state_income_required", False)
    husband_taxable = 0.0
    wife_taxable = 0.0
    husband_special_income = 0.0
    wife_special_income = 0.0

    special_income_streams = getattr(sim_config, "special_income_streams", [])

    for stream in special_income_streams:
        if not stream.get("enabled", True):
            continue

        owner = stream.get("owner", "husband")

        if owner == "wife":
            if not sim_config.second_person_enabled or not wife_alive:
                continue
            owner_age = curr_wife_age
        else:
            if not husband_alive:
                continue
            owner_age = curr_husband_age

        start_age = int(stream.get("start_age", 0))
        end_age = int(stream.get("end_age", 120))

        if owner_age < start_age or owner_age > end_age:
            continue

        amount = float(stream.get("amount", 0.0))
        if amount <= 0.0:
            continue

        adjustment_mode = stream.get("adjustment_mode", "inflation")
        adjustment_pct = float(stream.get("adjustment_pct", stream.get("inflation_adjustment_pct", 100.0)))

        start_year = max(0, year - (owner_age - start_age))
        special_income_factor = _build_special_income_factor(
            sim_config, adjustment_mode, adjustment_pct, start_year, year, run_context=run_context, path_context=path_context)

        adjusted_amount = amount * special_income_factor

        if stream.get("taxable", True):
            taxable_special_income += adjusted_amount
            if keep_detail:
                if owner == "wife":
                    wife_taxable += adjusted_amount
                else:
                    husband_taxable += adjusted_amount
        else:
            non_taxable_special_income += adjusted_amount

        if owner == "wife":
            wife_special_income += adjusted_amount
        else:
            husband_special_income += adjusted_amount

    special_income = {
        "taxable": taxable_special_income,
        "non_taxable": non_taxable_special_income,
        "husband": husband_special_income,
        "wife": wife_special_income,
        "total": taxable_special_income + non_taxable_special_income,
    }
    if keep_detail:
        special_income["husband_taxable"] = husband_taxable
        special_income["wife_taxable"] = wife_taxable
    return special_income


def _ensure_income_engine_initialized(husband, wife, sim_config, run_context=None, path_context=None):
    if path_context.income_inflation_factors is None:
        initialize_income_engine_for_simulation(husband, wife, sim_config, run_context=run_context, path_context=path_context)

    if not hasattr(husband, "_ss_start_age"):
        husband._ss_start_age = husband.ss_age if husband.ss_age <= 70 else 70

    if sim_config.second_person_enabled and wife is not None and not hasattr(wife, "_ss_start_age"):
        wife._ss_start_age = wife.ss_age if wife.ss_age <= 70 else 70


def initialize_income_engine_for_simulation(husband, wife, sim_config, run_context=None, path_context=None):
    """Initialize this path's factors and preserve existing Person SS preparation."""
    path_context.income_inflation_factors = _build_income_inflation_factors(sim_config, run_context=run_context, path_context=path_context)

    path_context.husband_pension_factors = None
    path_context.wife_pension_factors = None

    if husband.pension != 0.0:
        path_context.husband_pension_factors = _build_pension_factors(
            sim_config, husband.pension_inflation_adjustment_pct,
            run_context=run_context, path_context=path_context)

    if sim_config.second_person_enabled and wife.pension != 0.0:
        path_context.wife_pension_factors = _build_pension_factors(
            sim_config, wife.pension_inflation_adjustment_pct,
            run_context=run_context, path_context=path_context)

    husband._ss_start_age = husband.ss_age if husband.ss_age <= 70 else 70

    if sim_config.second_person_enabled:
        wife._ss_start_age = wife.ss_age if wife.ss_age <= 70 else 70

    if path_context.active_historical_sim_index is None:
        if run_context.constant_contribution_year_cache is None:
            run_context.constant_contribution_year_cache = [None] * (sim_config.years_to_simulate + 1)

        path_context.contribution_year_cache = run_context.constant_contribution_year_cache
    else:
        path_context.contribution_year_cache = [None] * (sim_config.years_to_simulate + 1)

    if path_context.active_historical_sim_index is None:
        if run_context.constant_income_year_cache is None:
            run_context.constant_income_year_cache = [None] * (sim_config.years_to_simulate + 1)

        path_context.income_year_cache = run_context.constant_income_year_cache
    else:
        path_context.income_year_cache = [None] * (sim_config.years_to_simulate + 1)

    return path_context


def _calculate_social_security_for_year(
    husband,
    wife,
    curr_husband_age,
    curr_wife_age,
    year,
    husband_alive,
    wife_alive,
    sim_config, path_context=None):
    income_factor = path_context.income_inflation_factors[year]

    husband_ss = 0.0
    wife_ss = 0.0

    if not sim_config.second_person_enabled:
        if husband_alive and curr_husband_age >= husband._ss_start_age:
            husband_ss = husband.ss * income_factor
        return husband_ss, wife_ss

    if husband_alive and wife_alive:
        if curr_husband_age >= husband._ss_start_age:
            husband_ss = husband.ss * income_factor

        if curr_wife_age >= wife._ss_start_age:
            wife_ss = wife.ss * income_factor

        return husband_ss, wife_ss

    survivor_benefit = max(husband.ss, wife.ss) * income_factor

    if husband_alive and curr_husband_age >= husband._ss_start_age:
        husband_ss = survivor_benefit

    if wife_alive and curr_wife_age >= wife._ss_start_age:
        wife_ss = survivor_benefit

    return husband_ss, wife_ss


def _calculate_fixed_income_components(
    husband, wife, curr_husband_age, curr_wife_age,
    year, husband_alive, wife_alive, sim_config,
    run_context, path_context):

    _ensure_income_engine_initialized(
        husband, wife, sim_config,
        run_context=run_context, path_context=path_context)

    second_person_enabled = sim_config.second_person_enabled

    income_factor = path_context.income_inflation_factors[year]

    work = 0.0
    pension = 0.0
    annuity = 0.0

    husband_work = 0.0
    wife_work = 0.0

    husband_pension = 0.0
    wife_pension = 0.0
    husband_annuity = 0.0
    wife_annuity = 0.0
    husband_components = []
    wife_components = []

    if husband_alive:
        if curr_husband_age < husband.retire_age:
            husband_work = husband.income * income_factor
            work += husband_work
            husband_components.append(husband_work)

        if husband.pension != 0.0 and curr_husband_age >= husband.pension_age:
            husband_pension = husband.pension * path_context.husband_pension_factors[year]
            pension += husband_pension
            husband_components.append(husband_pension)

        if curr_husband_age >= husband.annuity_age:
            husband_annuity = husband.annuity
            annuity += husband_annuity
            husband_components.append(husband_annuity)

    if second_person_enabled and wife_alive:

        if curr_wife_age < wife.retire_age:
            wife_work = wife.income * income_factor
            work += wife_work
            wife_components.append(wife_work)

        if wife.pension != 0.0 and curr_wife_age >= wife.pension_age:
            wife_pension = wife.pension * path_context.wife_pension_factors[year]
            pension += wife_pension
            wife_components.append(wife_pension)

        if curr_wife_age >= wife.annuity_age:
            wife_annuity = wife.annuity
            annuity += wife_annuity
            wife_components.append(wife_annuity)

    husband_ss, wife_ss = _calculate_social_security_for_year(
        husband, wife, curr_husband_age, curr_wife_age,
        year, husband_alive, wife_alive,
        sim_config, path_context=path_context)

    ss = husband_ss + wife_ss
    husband_components.append(husband_ss)
    wife_components.append(wife_ss)

    special_income = _calculate_special_income_for_year(
        curr_husband_age, curr_wife_age, year,
        husband_alive, wife_alive, sim_config,
        run_context=run_context, path_context=path_context)

    husband_components.append(special_income["husband"])
    wife_components.append(special_income["wife"])

    # Cache only immutable fixed amounts. Portfolio income varies by path.
    fixed_by_owner = None
    if getattr(run_context, "state_income_required", False):
        fixed_by_owner = (
            husband_ss, wife_ss, husband_pension, wife_pension,
            husband_annuity, wife_annuity,
            special_income["husband_taxable"], special_income["wife_taxable"])

    return (
        work,
        pension,
        annuity,
        ss,
        husband_work,
        wife_work,
        special_income["taxable"],
        special_income["non_taxable"],
        special_income["total"],
        work + pension + annuity + ss,
        tuple(husband_components),
        tuple(wife_components),
        fixed_by_owner,
    )


def calculate_income_breakdown(
    husband, wife, curr_husband_age, curr_wife_age, rmd_h, rmd_w, year,
    husband_alive, wife_alive, sim_config, run_context=None, path_context=None,
    use_year_cache=False, state_income=None):

    if not sim_config.second_person_enabled:
        rmd_w = 0.0
        wife_alive = False

    fixed_income = None

    if use_year_cache:
        fixed_income = path_context.income_year_cache[year]

    if fixed_income is None:
        fixed_income = _calculate_fixed_income_components(
            husband, wife, curr_husband_age, curr_wife_age, year,
            husband_alive, wife_alive, sim_config, run_context, path_context)

        if use_year_cache:
            path_context.income_year_cache[year] = fixed_income

    (
        work, pension, annuity, ss, husband_work, wife_work,
        taxable_special_income, non_taxable_special_income, special_income_amt,
        income_subtotal, husband_components, wife_components, fixed_by_owner
    ) = fixed_income

    rmd = rmd_h + rmd_w

    # Preserve the original order of floating-point additions.
    husband_income = rmd_h
    wife_income = rmd_w

    for amount in husband_components:
        husband_income += amount

    for amount in wife_components:
        wife_income += amount

    total = income_subtotal + rmd + special_income_amt

    income = {
        "total": total,
        "taxable_special_income": taxable_special_income,
        "non_taxable_special_income": non_taxable_special_income,
        "by_class": {
            "work": work,
            "pension": pension,
            "annuity": annuity,
            "ss": ss,
            "rmd": rmd,
            "withdrawal": 0.0,
            "tax_funding_withdrawal": 0.0,
            "bond_interest": 0.0,
            "cash_interest": 0.0,
            "qualified_equity_distributions": 0.0,
            "special_income": special_income_amt,
        },
        "non_taxable_income": non_taxable_special_income,
        "by_person": {
            "husband": husband_income,
            "wife": wife_income,
        },
        "work_by_person": {
            "husband": husband_work,
            "wife": wife_work,
        },
    }

    if fixed_by_owner is not None:
        detail = state_income
        if detail is None:
            detail = StateTaxIncome()
        (detail.husband_gross_ss, detail.wife_gross_ss,
         detail.husband_pension, detail.wife_pension,
         detail.husband_annuity, detail.wife_annuity,
         detail.husband_taxable_special_income, detail.wife_taxable_special_income) = fixed_by_owner

        # Both callers supply taxable RMDs after QCDs. Additional draws are separate.
        detail.husband_traditional_distributions = rmd_h
        detail.wife_traditional_distributions = rmd_w
        income["state_tax_income"] = detail

    return income


def calculate_social_security(husband, wife, year, sim_config, run_context=None, path_context=None):
    """
    Calculate husband's and wife's Social Security with inflation adjustment.
    """
    _ensure_income_engine_initialized(husband, wife, sim_config, run_context=run_context, path_context=path_context)

    second_person_enabled = sim_config.second_person_enabled

    # Husband SS
    curr_husband_age = husband.age + year
    husband_ss_infl = 0.0
    if curr_husband_age >= husband._ss_start_age:
        husband_ss_infl = husband.ss * path_context.income_inflation_factors[year]

    # Wife SS
    wife_ss_infl = 0.0
    if second_person_enabled:
        curr_wife_age = wife.age + year
        if curr_wife_age >= wife._ss_start_age:
            wife_ss_infl = wife.ss * path_context.income_inflation_factors[year]

    return husband_ss_infl, wife_ss_infl


def calculate_pre_tax_401k_contributions(person, current_age, year, alive, sim_config, path_context=None):
    """
    Returns
    -------
    tuple
        (employee_contribution, employer_contribution)
    """

    if path_context.income_inflation_factors is None:
        diagnosticEngine.raise_internal_error("Income engine not initialized before 401(k) contribution calculation.", sim_config,
                                              context={"year": year, "current_age": current_age}, path_context=path_context)

    if not alive:
        return 0.0, 0.0

    if current_age >= person.retire_age:
        return 0.0, 0.0

    infl_factor = path_context.income_inflation_factors[year]

    current_work_income = person.income * infl_factor
    if current_work_income < 0.0:
        current_work_income = 0.0

    requested_employee = person.annual_401k_contribution * infl_factor
    if requested_employee < 0.0:
        requested_employee = 0.0

    requested_employer = person.annual_employer_match * infl_factor
    if requested_employer < 0.0:
        requested_employer = 0.0

    if requested_employee <= current_work_income:
        employee_contribution = requested_employee
    else:
        employee_contribution = current_work_income

    employer_contribution = requested_employer if employee_contribution > 0.0 else 0.0

    return employee_contribution, employer_contribution


def apply_employee_401k_to_income(gross_income, employee_contribution, person_key):
    """
    Mutates gross_income to reflect employee 401(k) contribution.
    Employer match is NOT handled here.
    """
    if employee_contribution <= 0:
        return

    gross_income["total"] -= employee_contribution
    gross_income["by_person"][person_key] -= employee_contribution
    gross_income["by_class"]["work"] -= employee_contribution
