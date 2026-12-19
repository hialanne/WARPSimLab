# taxStateEngine.py

from math import ceil, floor, inf, isfinite

from src.warpsimlab.sim.engines import taxFedEngine

from src.warpsimlab.sim.simulationObject import (
    StateTaxIncome, StateTaxSelection, StateTaxYear)
from src.warpsimlab.utils.io_utils import load_state_tax_data, state_tax_parameters


STATE_TAX_RULES = load_state_tax_data()["state_tax_rules"]


def prepare_state_tax_run_context(sim_config, run_context):
    state = getattr(sim_config, "state_of_residence", None)
    rules = None
    if state:
        rules = STATE_TAX_RULES.get(state)

    if not rules or rules["type"] == "none":
        run_context.state_tax_enabled = False
        run_context.state_tax_type = "none"
        run_context.state_tax_rate = 0.0

    elif rules["type"] == "flat":
        run_context.state_tax_enabled = True
        run_context.state_tax_type = "flat"
        run_context.state_tax_rate = rules["rate"]

    else:
        run_context.state_tax_enabled = True
        run_context.state_tax_type = "progressive"
        run_context.state_tax_rate = 0.0


def complete_state_tax_income(
    detail: StateTaxIncome, husband_alive, wife_alive,
    payroll_wages_husband, payroll_wages_wife, h_401k_employee, w_401k_employee,
    husband_roth_conversion, wife_roth_conversion):
    """Complete the annual income detail before additional taxable withdrawals."""

    # Payroll wages already exclude employee HSA contributions.
    detail.husband_adjusted_wages = payroll_wages_husband - h_401k_employee
    detail.wife_adjusted_wages = payroll_wages_wife - w_401k_employee

    detail.husband_roth_conversion = husband_roth_conversion
    detail.wife_roth_conversion = wife_roth_conversion

    # All investment income belongs to the survivor, regardless of account.
    if not husband_alive:
        detail.wife_bond_interest += detail.husband_bond_interest
        detail.wife_cash_interest += detail.husband_cash_interest
        detail.wife_qualified_dividends += detail.husband_qualified_dividends

        detail.husband_bond_interest = 0.0
        detail.husband_cash_interest = 0.0
        detail.husband_qualified_dividends = 0.0

    elif not wife_alive:
        detail.husband_bond_interest += detail.wife_bond_interest
        detail.husband_cash_interest += detail.wife_cash_interest
        detail.husband_qualified_dividends += detail.wife_qualified_dividends

        detail.wife_bond_interest = 0.0
        detail.wife_cash_interest = 0.0
        detail.wife_qualified_dividends = 0.0


def get_state_tax_brackets(sim_config, filing_key, run_context):
    if run_context.state_tax_type != "progressive":
        return None

    state = getattr(sim_config, "state_of_residence", None)
    rules = STATE_TAX_RULES.get(state)

    return rules["brackets"][filing_key]


def calculate_state_income_tax(
    total_income, year_cache, run_context, *, state_income=None, trial_draw=None):

    # Legacy schedules use household income. Owner detail is read-only during trials.
    if trial_draw is not None and state_income is None:
        raise ValueError("A trial draw requires baseline state income.")

    if not run_context.state_tax_enabled:
        return 0.0

    if run_context.state_tax_type == "flat":
        return total_income * run_context.state_tax_rate

    brackets = year_cache["state_brackets"]
    tax = 0.0
    lower = 0.0

    for upper, rate in brackets:
        if total_income <= upper:
            return tax + (total_income - lower) * rate

        tax += (upper - lower) * rate
        lower = upper

    return tax


# Schema 2 preparation. The simulation still uses the legacy calculation above.


def select_state_tax_v2(dataset, state, *, enabled=True):
    """Determine which inputs the selected state needs for this run."""

    if not enabled:
        return None

    rules = dataset["state_tax_rules"][state]
    if rules["tax_schedule"]["type"] == "none":
        return None

    owner_detail = False
    if rules.get("retirement_exclusions"):
        owner_detail = True
    elif "minimum_age" in rules["social_security"]:
        owner_detail = True
    elif "offset" in rules.get("age_deduction", {}):
        owner_detail = True

    federal_standard = False
    deduction = rules.get("standard_deduction", {})
    if deduction.get("type") == "federal_linked":
        federal_standard = True

    for credit in rules.get("credits", ()):
        base = credit.get("base")

        if "minimum_each_qualifying_income" in credit:
            owner_detail = True
        if base == "lesser_qualified_employment":
            owner_detail = True
        if base == "federal_standard_with_age":
            federal_standard = True

    # An independent state base can still use federal AGI in an income test.
    federal_agi = False
    if rules["income_base"] == "federal_agi" or _uses_federal_agi(rules):
        federal_agi = True

    federal_liability = False
    if "federal_tax_deduction" in rules:
        federal_liability = True

    return StateTaxSelection(state, rules, owner_detail, federal_agi,
                             federal_standard, federal_liability)


def _uses_federal_agi(value):
    if isinstance(value, dict):
        measure = value.get("measure")
        if measure in ("federal_agi", "agi_less_taxable_ss", "agi_plus_exempt_interest"):
            return True

        value = value.values()

    elif not isinstance(value, (list, tuple)):
        return False

    for item in value:
        if _uses_federal_agi(item):
            return True

    return False


def _prepare_state_ages(rule, ages, filers, calendar_year):
    """Resolve age eligibility before applying income tests or calculating claims."""

    minimum_age = rule.get("minimum_age", 0)
    maximum_age = rule.get("maximum_age", 999)
    age_limits = rule.get("age_limits")

    eligible = []
    limits = []
    unconditional = []
    unreduced = []

    for age, filer in zip(ages, filers):
        qualifies = False
        if filer and minimum_age <= age <= maximum_age:
            qualifies = True

        # The highest applicable age tier supplies this owner's limit.
        limit = 0.0
        if qualifies and age_limits:
            if age < age_limits[0][0]:
                qualifies = False
            else:
                for minimum, amount in age_limits:
                    if age < minimum:
                        break
                    limit = amount

        eligible.append(qualifies)
        limits.append(limit)

        if "unconditional_age" in rule:
            exempt = False
            if filer and age >= rule["unconditional_age"]:
                exempt = True
            unconditional.append(exempt)

        if "unreduced_birth_year_through" in rule:
            birth_year = calendar_year - age
            full_amount = False
            if qualifies and birth_year <= rule["unreduced_birth_year_through"]:
                full_amount = True
            unreduced.append(full_amount)

    # An age tier can govern a supplement while the base amount still applies.
    rule["eligible"] = tuple(eligible)

    if age_limits:
        rule["owner_limits"] = tuple(limits)

    if unconditional:
        rule["unconditional"] = tuple(unconditional)

    if unreduced:
        rule["unreduced"] = tuple(unreduced)

    if "amount_per_eligible_person" in rule:
        rule["eligible_amount"] = sum(eligible) * rule["amount_per_eligible_person"]

    if "amounts" in rule:
        rule["amount"] = rule["amounts"][sum(eligible)]

    if "any_filer_age" in rule:
        rule["age_met"] = False
        for age, filer in zip(ages, filers):
            if filer and age >= rule["any_filer_age"]:
                rule["age_met"] = True
                break

        if rule["age_met"] and "age_limit" in rule:
            rule["limit"] = rule["age_limit"]


def prepare_state_tax_year_v2(selection, schedule_row, calendar_year, anchor, path_factor):
    """Prepare one year of state parameters for the current household and path."""

    if selection is None:
        return None

    factor = anchor * path_factor
    if anchor <= 0 or path_factor <= 0 or not isfinite(factor) or factor <= 0:
        raise ValueError("Expected positive finite state tax inflation factors.")

    h_age, w_age, mortality, events, single, _, _, age_65_count = schedule_row
    ages = (h_age, w_age)
    alive = (mortality["husband_alive"], mortality["wife_alive"])

    if not any(alive):
        return None

    # A deceased spouse can still file jointly in the year of death.
    # Income ownership follows the survivor independently of filing status.
    filing = "Single"
    husband_filer, wife_filer = alive

    if not single:
        filing = "Other"

        if events:
            if not husband_filer and events["husband_death_event"]:
                husband_filer = True
            if not wife_filer and events["wife_death_event"]:
                wife_filer = True

    filers = (husband_filer, wife_filer)
    rules = state_tax_parameters(selection.rules, filing, factor)

    for key in ("retirement_exclusions", "credits"):
        for rule in rules.get(key, ()):
            _prepare_state_ages(rule, ages, filers, calendar_year)

    for key in ("social_security", "personal_exemption", "age_deduction", "liability_exemption"):
        if key in rules:
            _prepare_state_ages(rules[key], ages, filers, calendar_year)

    standard = rules.get("standard_deduction", {})
    if "additional_age_65" in standard:
        standard["age_addition"] = age_65_count * standard["additional_age_65"]

    return StateTaxYear(selection.state, calendar_year, filing, ages, filers,
                        alive, factor, rules, selection.state_income_required)


def _passes(test, income):
    if not test:
        return True

    value = income[test["measure"]]
    limit = test["limit"]
    operator = test["operator"]

    if operator == "<":
        return value < limit
    if operator == "<=":
        return value <= limit
    if operator == ">":
        return value > limit
    if operator == ">=":
        return value >= limit

    raise ValueError(f"Unknown comparison {operator}")


def _band(rows, income):
    for row in rows:
        if income <= row[0]:
            return row

    raise ValueError("Income exceeds the last table bound.")


def _progressive_tax(brackets, taxable):
    tax = 0.0
    lower = 0.0

    for row in brackets:
        if taxable <= lower:
            break

        upper, rate = row[:2]
        tax += (min(taxable, upper) - lower) * rate

        # Arkansas and Ohio charge once on entry above the previous bound.
        if len(row) == 3:
            tax += row[2]

        lower = upper

    return tax


def _reduced_amount(amount, reduction, income):
    if not reduction:
        return amount

    value = income[reduction["measure"]]

    if "marginal_bands" in reduction:
        loss = _progressive_tax(reduction["marginal_bands"], value)
        loss = min(loss, amount * reduction["maximum_fraction"])

    elif "step" in reduction:
        if "first_step_at" in reduction:
            # Alabama and Oregon count the first step at equality.
            excess = value - reduction["first_step_at"]
            if excess < 0:
                return amount
            steps = 1 + floor(excess / reduction["step"])
        else:
            excess = max(0.0, value - reduction["start"])
            steps = ceil(excess / reduction["step"])

        if "amount_per_step" in reduction:
            loss = steps * reduction["amount_per_step"]
        else:
            loss = amount * (steps * reduction["fraction_per_step"])

    else:
        excess = max(0.0, value - reduction["start"])
        if "width" in reduction:
            loss = amount * min(1.0, excess / reduction["width"])
        else:
            loss = excess * reduction["per_dollar"]

    return max(reduction.get("minimum", 0.0), amount - loss)


def _owner_sources(detail, draw):
    """Only amounts eligible for an exclusion or credit enter these working balances."""
    traditional = [detail.husband_traditional_distributions,
                   detail.wife_traditional_distributions]

    # Household ordinary income already includes the draw, including taxable HSA.
    if draw is not None:
        traditional[0] += draw.husband_traditional
        traditional[1] += draw.wife_traditional

    return {
        "employment": [detail.husband_adjusted_wages, detail.wife_adjusted_wages],
        "pension": [detail.husband_pension, detail.wife_pension],
        "annuity": [detail.husband_annuity, detail.wife_annuity],
        "traditional_distributions": traditional,
        "roth_conversion": [detail.husband_roth_conversion, detail.wife_roth_conversion],
        "interest": [detail.husband_bond_interest + detail.husband_cash_interest,
                     detail.wife_bond_interest + detail.wife_cash_interest],
        "qualified_dividends": [detail.husband_qualified_dividends,
                                detail.wife_qualified_dividends]
    }


def _social_security(rule, income, gross, taxable, owner_gross, single):
    """Return the household exclusion and the amounts used for owner offsets."""
    kind = rule["type"]
    removed = taxable
    shares = [0.0, 0.0]

    if gross <= 0 or taxable <= 0 or kind == "federal":
        return 0.0, shares

    if kind == "phaseout":
        removed = _reduced_amount(taxable, rule["reduction"], income)

    elif kind == "ct_worksheet" and not _passes(rule["test"], income):
        # Connecticut uses the fixed federal threshold even on inflated paths.
        threshold = taxFedEngine.SS_MFJ_LOWER_THRESHOLD
        if single:
            threshold = taxFedEngine.SS_SINGLE_LOWER_THRESHOLD

        provisional = income["agi_plus_exempt_interest"] - taxable
        provisional += gross * taxFedEngine.SS_PROVISIONAL_INCOME_FRACTION
        excess = max(0.0, provisional - threshold)
        retained = rule["retained_fraction"] * min(gross, excess)
        removed = max(0.0, taxable - retained)

    elif kind == "income_threshold":
        passed = _passes(rule["test"], income)
        if "fallback_owner_cap" in rule:
            shares[0] = taxable * (owner_gross[0] / gross)
            shares[1] = taxable - shares[0]

            for owner in range(2):
                if not rule["eligible"][owner]:
                    shares[owner] = 0.0
                elif not passed and not rule["unconditional"][owner]:
                    shares[owner] = min(shares[owner], rule["fallback_owner_cap"])

            return sum(shares), shares

        if not passed:
            removed = 0.0

    if owner_gross:
        shares[0] = removed * (owner_gross[0] / gross)
        shares[1] = removed - shares[0]

    return removed, shares


def _claim_sources(sources, names, eligible, maximum, claims):
    """Consume pooled allowances in source order, then owner order."""
    used = 0.0

    for name in names:
        balances = sources[name]
        for owner in range(2):
            if not eligible[owner]:
                continue

            amount = min(max(0.0, balances[owner]), max(0.0, maximum - used))
            balances[owner] -= amount
            claims[owner] += amount
            used += amount

    return used


def _household_claim(rule, sources, income, claims):
    eligible = rule["eligible"]
    names = rule["income_sources"]

    if "bands" not in rule:
        cap = rule.get("eligible_amount")
        if cap is None:
            cap = rule["amount"]
        return _claim_sources(sources, names, eligible, cap, claims)

    # NJ Worksheet D uses household income to select the band. Only the
    # qualifying owners' actual pension and other income can be removed.
    second = rule["unused_allowance"]
    _, operation, value = _band(rule["bands"], income[rule["measure"]])
    maximum = value
    first_limit = value

    if operation == "eligible_income":
        pension = 0.0
        for name in names:
            for owner in range(2):
                if eligible[owner]:
                    pension += max(0.0, sources[name][owner])

        first_limit = pension * value
        maximum = income[second["percentage_base"]] * value

    used = _claim_sources(sources, names, eligible, first_limit, claims)
    if maximum > used and _passes(second["test"], income):
        used += _claim_sources(sources, second["income_sources"], eligible,
                               maximum - used, claims)

    return used


def _owner_claim(rule, owner, sources, income, offsets):
    if not rule["eligible"][owner]:
        return 0.0

    limit = inf
    if "owner_limits" in rule:
        limit = rule["owner_limits"][owner]

    if "offset" in rule:
        measure = rule["offset"]["measure"]
        limit = max(0.0, limit - offsets[measure][owner])

    limit = _reduced_amount(limit, rule.get("reduction"), income)
    source_limits = rule.get("source_limits", {})
    available = {}

    for name in rule["income_sources"]:
        balance = max(0.0, sources[name][owner])
        available[name] = min(balance, source_limits.get(name, inf))

    total = sum(available.values())
    amount = min(limit, total)
    factor = rule.get("factor")

    if factor:
        if factor["target"] == "eligible_income":
            # CT factors start at inclusive lower bounds.
            value = income[factor["measure"]]
            for lower, rate in factor["lower_bounds"]:
                if value < lower:
                    break
                amount = min(limit, total * rate)
        else:
            # Maine reduces the claim after applying the owner's SS offset.
            amount = _reduced_amount(amount, factor, income)

    remaining = amount
    for name, balance in available.items():
        used = min(balance, remaining)
        sources[name][owner] -= used
        remaining -= used

    return amount


def _retirement_claims(rules, sources, income, offsets):
    claims = [0.0, 0.0]
    block_credits = False

    for rule in rules:
        if not _passes(rule.get("test"), income):
            continue

        if rule["type"] == "household":
            used = _household_claim(rule, sources, income, claims)
            if used > 0 and rule.get("disallow_credits_if_claimed"):
                block_credits = True

        else:
            for owner in range(2):
                claims[owner] += _owner_claim(rule, owner, sources, income, offsets)

    return claims, block_credits


def _federal_deduction(rule, income, ordinary, dividends, year_cache):
    # This hypothetical liability excludes payroll even when federal tax is off.
    ordinary_tax, _ = taxFedEngine.calculate_us_federal_income_tax(ordinary, year_cache)
    dividend_tax = taxFedEngine.calculate_us_federal_qualified_dividend_tax(
        ordinary, dividends, year_cache)

    if "bands" in rule:
        rate = _band(rule["bands"], income[rule["measure"]])[1]
    else:
        rate = rule["rate"]

    cap = rule.get("cap", inf)
    cap = _reduced_amount(cap, rule.get("reduction"), income)
    return min(cap, (ordinary_tax + dividend_tax) * rate)


def _standard_deduction(rule, income):
    if not rule:
        return 0.0

    if rule["type"] == "federal_linked":
        amount = income[rule["base"]]
        cap = rule.get("conditional_cap")
        if cap and _passes(cap["test"], income):
            amount = min(amount, cap["amount"])
        return amount

    amount = rule["amount"] + rule.get("age_addition", 0.0)
    return _reduced_amount(amount, rule.get("reduction"), income)


def _table_allowance(rule, income):
    amount = _band(rule["bands"], income[rule["measure"]])[1]
    return amount * sum(rule["eligible"])


def _personal_allowance(rule, income, filer_count):
    if not rule or not _passes(rule.get("test"), income):
        return 0.0

    if rule["type"] == "per_person_table":
        return _table_allowance(rule, income)

    amount = rule["amount"]
    if rule["type"] == "per_person":
        amount = amount * filer_count + sum(rule.get("owner_limits", ()))

    return _reduced_amount(amount, rule.get("reduction"), income)


def _age_deduction(rule, income, offsets):
    if not rule:
        return 0.0

    if rule["type"] == "per_person_table":
        return _table_allowance(rule, income)

    if rule["type"] == "household":
        # Virginia protects the older cohort from the household phaseout.
        protected = sum(rule["unreduced"]) * rule["amount_per_eligible_person"]
        tested = rule["eligible_amount"] - protected
        return protected + _reduced_amount(tested, rule["reduction"], income)

    amounts = rule["owner_limits"]
    if "offset" not in rule:
        return sum(amounts)

    reductions = offsets[rule["offset"]["measure"]]
    total = 0.0
    for amount, reduction in zip(amounts, reductions):
        total += max(0.0, amount - reduction)

    return total


def _tax_adjustment(rule, income, ordinary_tax):
    if not rule:
        return 0.0

    adjusted = income[rule["measure"]]
    if rule["type"] == "fixed_table":
        # CT combines the phaseout and recapture tables into one adjustment.
        return _band(rule["bands"], adjusted)[1]

    # NY selects a row by taxable income and phases it in using adjusted income.
    taxable = income[rule["selector"]]
    if adjusted <= rule["start"]:
        return 0.0
    if adjusted > rule["high_threshold"]:
        return rule["high_rate"] * taxable - ordinary_tax

    if taxable <= rule["low_limit"]:
        base = 0.0
        increment = rule["low_rate"] * taxable - ordinary_tax
        start = rule["start"]
    else:
        _, base, increment, start = _band(rule["bands"], taxable)

    fraction = (adjusted - start) / rule["width"]
    return base + increment * min(1.0, max(0.0, fraction))


def _credit_amount(rule, income, filer_count, schedule):
    if not rule.get("age_met", True):
        return 0.0

    if "minimum_each_qualifying_income" in rule:
        if min(income["qualifying_income"]) < rule["minimum_each_qualifying_income"]:
            return 0.0

    kind = rule["type"]
    if kind in ("fixed", "eligible_count", "per_person"):
        return _personal_allowance(rule, income, filer_count)

    if not _passes(rule.get("test"), income):
        return 0.0

    if kind == "amount_table":
        return _band(rule["bands"], income[rule["measure"]])[1]

    if kind == "percentage_table":
        rate = _band(rule["bands"], income[rule["measure"]])[1]
    else:
        rate = rule["rate"]
        if rate == "schedule_rate":
            rate = schedule["rate"]

    amount = income[rule["base"]] * rate
    amount = _reduced_amount(amount, rule.get("reduction"), income)
    return min(amount, rule.get("cap", inf))


def _state_liability(rules, income, filer_count, block_credits):
    schedule = rules["tax_schedule"]
    taxable = income["state_taxable_income"]
    exemption = rules.get("liability_exemption")

    ordinary = 0.0
    adjustment = 0.0
    surtax = 0.0

    if not exemption or not _passes(exemption, income):
        if schedule["type"] == "flat":
            ordinary = taxable * schedule["rate"]
        else:
            ordinary = _progressive_tax(schedule["brackets"], taxable)

        adjustment = _tax_adjustment(rules.get("tax_adjustment"), income, ordinary)

        if "surtax" in rules:
            rule = rules["surtax"]
            excess = income[rule["measure"]] - rule["threshold"]
            surtax = max(0.0, excess) * rule["rate"]

    income["ordinary_tax"] = ordinary
    income["tax_adjustment"] = adjustment
    income["surtax"] = surtax
    income["pre_credit_tax"] = ordinary + adjustment + surtax
    income["remaining_tax"] = income["pre_credit_tax"]

    # Ohio's joint credit uses the balance after retirement and senior credits.
    credits = []
    if not block_credits:
        for rule in rules.get("credits", ()):
            amount = _credit_amount(rule, income, filer_count, schedule)
            applied = min(income["remaining_tax"], max(0.0, amount))
            credits.append(applied)
            income["remaining_tax"] -= applied

    income["credits"] = tuple(credits)
    return income["remaining_tax"]


def calculate_state_income_tax_v2(
    ordinary_income, qualified_equity_distributions, year_cache, state_year, *,
    gross_social_security, tax_exempt_interest, state_income=None, trial_draw=None,
    breakdown=None):
    """Calculate schema 2 liability without changing any baseline or annual data.

    Ordinary income includes gross benefits and any taxable trial draw. Owner
    detail excludes the trial. An optional output dictionary receives snapshots.
    """

    if state_year is None:
        if breakdown is not None:
            breakdown.clear()
            breakdown["state_tax"] = 0.0
        return 0.0

    if state_year.state_income_required and state_income is None:
        raise ValueError(f"{state_year.state} requires owner income detail.")

    rules = state_year.rules
    dividends = max(0.0, qualified_equity_distributions)
    ordinary = max(0.0, ordinary_income)
    gross = gross_social_security

    federal_ordinary, taxable_ss = taxFedEngine.calculate_federal_ordinary_income(
        ordinary, dividends, gross, tax_exempt_interest, year_cache)

    agi = federal_ordinary + dividends
    income = {
        "federal_agi": agi,
        "federal_taxable_ss": taxable_ss,
        "gross_social_security": gross,
        "agi_less_taxable_ss": agi - taxable_ss,
        "agi_plus_exempt_interest": agi + tax_exempt_interest,
        "federal_standard_with_age": year_cache["ordinary_standard_deduction"]
    }

    sources = {}
    owner_gross = None

    if state_year.state_income_required:
        owner_gross = (state_income.husband_gross_ss, state_income.wife_gross_ss)
        sources = _owner_sources(state_income, trial_draw)
        wages = sources["employment"]
        income["household_employment"] = sum(wages)
        income["lesser_qualified_employment"] = max(0.0, min(wages))

        # Ohio uses qualifying plan payouts, excluding conversions and HSA.
        retirement = []
        for owner in range(2):
            payout = sources["pension"][owner] + sources["annuity"][owner]
            retirement.append(payout + sources["traditional_distributions"][owner])

        income["retirement_income"] = sum(retirement)
        income["qualifying_income"] = (wages[0] + retirement[0], wages[1] + retirement[1])

    removed = 0.0
    owner_removed = (0.0, 0.0)

    if rules["income_base"] == "independent":
        before_claims = ordinary - gross + dividends
        included = 0.0
    else:
        removed, owner_removed = _social_security(
            rules["social_security"], income, gross, taxable_ss, owner_gross,
            year_cache["filing_status_single"])
        before_claims = agi - removed
        included = taxable_ss - removed

    income["excluded_social_security"] = removed
    income["state_included_social_security"] = included
    income["state_pre_retirement_income"] = before_claims

    offsets = {"gross_social_security": owner_gross, "excluded_social_security": owner_removed}
    claims, block_credits = _retirement_claims(
        rules.get("retirement_exclusions", ()), sources, income, offsets)

    offsets["claimed_retirement"] = claims
    adjusted = before_claims - sum(claims)
    income["claimed_retirement"] = tuple(claims)
    income["state_adjusted_income"] = adjusted

    federal = 0.0
    if "federal_tax_deduction" in rules:
        federal = _federal_deduction(rules["federal_tax_deduction"], income,
                                     federal_ordinary, dividends, year_cache)

    filer_count = sum(state_year.filers)
    standard = _standard_deduction(rules.get("standard_deduction"), income)
    personal = _personal_allowance(rules.get("personal_exemption"), income, filer_count)
    age = _age_deduction(rules.get("age_deduction"), income, offsets)

    taxable = max(0.0, adjusted - federal - standard - personal - age)
    income["state_taxable_income"] = taxable
    income["pa_eligibility_income"] = taxable + tax_exempt_interest

    tax = _state_liability(rules, income, filer_count, block_credits)

    if breakdown is not None:
        breakdown.clear()
        breakdown.update(income)
        breakdown["owner_ss_removed"] = tuple(owner_removed)

        if sources:
            original = _owner_sources(state_income, trial_draw)
            claimed = {}
            for name, balances in sources.items():
                husband, wife = original[name]
                claimed[name] = (husband - balances[0], wife - balances[1])
            breakdown["claims_by_source"] = claimed

        breakdown.update(federal_deduction=federal, standard=standard, exemptions=personal,
                         age_deduction=age, state_tax=tax, credits_blocked=block_credits)

    return tax
