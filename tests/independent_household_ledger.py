"""Second household simulator, written from the approved financial rules without production engine imports.

Accounts are dicts of stock, bond and cash dollars per owner. Tax parameters come from the supplied datasets. Additional
withdrawals and the tax they create are solved together by fixed-point iteration, unlike the staged production solver.
"""

import json
from pathlib import Path

import src.warpsimlab as package


DATA = Path(list(package.__path__)[0]) / "dataFiles"
FEDERAL = json.loads((DATA / "us_federal_tax.json").read_text(encoding="utf-8"))
MEDICARE = json.loads((DATA / "us_medicare.json").read_text(encoding="utf-8"))
BUCKETS = ("post", "pre", "roth", "hsa")
ASSETS = ("stock", "bond", "cash")
# IRS Publication 590-B Uniform Lifetime Table, ages 73 through 100.
DIVISORS = dict(zip(range(73, 101), (26.5, 25.5, 24.6, 23.7, 22.9, 22.0, 21.1, 20.2, 19.4, 18.5, 17.7, 16.8, 16.0, 15.2,
                                     14.4, 13.7, 12.9, 12.2, 11.5, 10.8, 10.1, 9.5, 8.9, 8.4, 7.8, 7.3, 6.8, 6.4)))


def total(account):
    return sum(account.values())


def scale(account, factor):
    """Keep a fraction of each asset. An account drawn down to rounding residue is empty."""
    for asset in ASSETS:
        account[asset] *= factor
    if abs(total(account)) < 1e-6:
        account.update(dict.fromkeys(ASSETS, 0.0))


def deposit(account, amount, empty):
    held = total(account)
    for index, asset in enumerate(ASSETS):
        share = empty[index]
        if held > 0:
            share = account[asset] / held
        account[asset] += amount * share


def progressive(brackets, income, factor):
    tax = 0.0
    lower = 0.0
    for upper, rate in brackets:
        if upper is None:
            upper = float("inf")
        else:
            upper *= factor
        tax += max(0.0, min(income, upper) - lower) * rate
        lower = upper
    return tax


def federal_tax(ordinary, dividends, benefits, single, seniors, factor):
    """Return the parts of a federal return. Ordinary income excludes Social Security benefits."""
    base, adjusted, status = 32_000, 44_000, "Other"
    if single:
        base, adjusted, status = 25_000, 34_000, "Single"
    provisional = ordinary + dividends + benefits / 2
    taxable_benefits = min(benefits / 2, max(0.0, min(provisional, adjusted) - base) / 2)
    taxable_benefits = min(0.85 * benefits, taxable_benefits + 0.85 * max(0.0, provisional - adjusted))
    rules = FEDERAL["ordinary_income"][status]
    deduction = (rules["standard_deduction"] + seniors * rules["additional_standard_deduction_age_65"]) * factor
    income = ordinary + taxable_benefits
    taxable = max(0.0, income + dividends - deduction)
    ordinary_part = max(0.0, income - deduction)
    rates = FEDERAL["qualified_dividends_ltcg"][status]["brackets"]
    ordinary_tax = progressive(rules["brackets"], ordinary_part, factor)
    dividend_tax = progressive(rates, taxable, factor) - progressive(rates, ordinary_part, factor)
    rate = 0.0
    if ordinary_part > 0:
        rate = next(rate for upper, rate in rules["brackets"] if upper is None or ordinary_part <= upper * factor)
    return dict(ordinary_tax=ordinary_tax, dividend_tax=dividend_tax, agi=income + dividends, taxed_benefits=taxable_benefits, rate=rate)


def payroll_tax(wages, single, factor):
    rules = FEDERAL["payroll"]
    tax = 0.0
    for wage in wages:
        tax += min(wage, rules["social_security_wage_base"] * factor) * rules["social_security_employee_rate"]
        tax += wage * rules["medicare_employee_rate"]
    status = "Other"
    if single:
        status = "Single"
    return tax + max(0.0, sum(wages) - rules["additional_medicare_thresholds"][status]) * rules["additional_medicare_rate"]


def irmaa_per_person(magi, single, factor, top_factor):
    status = "Other"
    if single:
        status = "Single"
    thresholds = [amount * factor for amount in MEDICARE["irmaa_thresholds"][status]]
    thresholds[4] = MEDICARE["irmaa_thresholds"][status][4] * top_factor
    level = sum(magi > limit for limit in thresholds[:4])
    if magi >= thresholds[4]:
        level = 5
    monthly = MEDICARE["part_b_standard_monthly"] * MEDICARE["part_b_irmaa_multipliers"][level]
    return 12 * factor * (monthly + MEDICARE["part_d_irmaa_monthly"][level])


def draw(accounts, houses, amount):
    """Withdraw in account order, pro rata by owner and asset, then sell the larger home first."""
    taken = dict.fromkeys(BUCKETS + ("house",), 0.0)
    for bucket in BUCKETS:
        held = sum(total(owner[bucket]) for owner in accounts)
        take = min(amount, held)
        if take > 0:
            for owner in accounts:
                scale(owner[bucket], 1 - take / held)
            taken[bucket] = take
            amount -= take
    for index in sorted(range(len(houses)), key=lambda i: -houses[i]):
        take = min(amount, houses[index])
        houses[index] -= take
        taken["house"] += take
        amount -= take
    return taken


def simulate(case):
    """Run one household and return a list of closing balances and annual flows by year."""
    people = case["people"]
    couple = len(people) == 2
    accounts = [{b: dict(p["accounts"][b]) for b in BUCKETS} for p in people]
    houses = [p["house"] for p in people]
    base_draw = None
    magi_history = {-1: case["prior_magi"][0], 0: case["prior_magi"][1]}
    single_history = {-1: not couple, 0: not couple}
    were_alive = [True] * len(people)
    records = []

    def allocate():
        for owner in accounts:
            for bucket in BUCKETS:
                held = total(owner[bucket])
                for asset, share in zip(ASSETS, case["allocation"]):
                    owner[bucket][asset] = held * share

    if case["allocation"]:
        allocate()

    for year in range(1, case["years"] + 1):
        inflation = (1 + case["inflation"]) ** year
        anchor = (1 + case["inflation"]) ** (case["start_year"] + year - FEDERAL["metadata"]["tax_year"])
        ages = [p["age"] + year for p in people]
        alive = [p["death_age"] is None or age < p["death_age"] for p, age in zip(people, ages)]
        if not any(alive):
            break
        for index in range(len(people)):
            if were_alive[index] and not alive[index]:
                for bucket in BUCKETS:
                    for asset in ASSETS:
                        accounts[1 - index][bucket][asset] += accounts[index][bucket][asset]
                        accounts[index][bucket][asset] = 0.0
                houses[1 - index] += houses[index]
                houses[index] = 0.0
        # The return is joint through the year of the first death.
        single = not couple or not all(were_alive)
        seniors = sum(age >= 65 and (life or before) for age, life, before in zip(ages, alive, were_alive))
        single_history[year] = single
        were_alive = alive
        working = any(life and age < p["retire_age"] for p, age, life in zip(people, ages, alive))
        expense_mode = case["always_expenses"] or working

        opening = sum(total(owner[bucket]) for owner in accounts for bucket in BUCKETS)
        required = [0.0] * len(people)
        for index, person in enumerate(people):
            start = 75
            if case["start_year"] - person["age"] < 1960:
                start = 73
            if case["rmd"] and alive[index] and ages[index] >= start:
                required[index] = total(accounts[index]["pre"]) / DIVISORS[ages[index]]

        returns = dict(zip(ASSETS, case["returns"][year - 1]))
        held = {asset: sum(owner["post"][asset] for owner in accounts) for asset in ASSETS}
        # Bonds pay the assumed yield whatever they return this year. Each asset's fee reduces only its own distribution.
        rates = dict(stock=min(case["dividend_yield"], 1 + returns["stock"]), bond=case["bond_yield"], cash=returns["cash"])
        distributed = {asset: held[asset] * max(0.0, rates[asset] - case["fee"] * (1 + returns[asset])) for asset in ASSETS}
        dividends = distributed["stock"]
        interest = distributed["bond"] + distributed["cash"]
        gains = 0.0
        for owner in accounts:
            for bucket in BUCKETS:
                for asset in ASSETS:
                    gains += owner[bucket][asset] * returns[asset]
                    owner[bucket][asset] *= (1 + returns[asset]) * (1 - case["fee"])
        fees = (opening + gains) * case["fee"]
        for index in range(len(houses)):
            houses[index] *= 1 + case["house_return"]

        charity = 0.0
        received = []
        reserved = []
        for index, person in enumerate(people):
            balance = total(accounts[index]["pre"])
            gift = 0.0
            if alive[index] and ages[index] >= 71:
                limit = FEDERAL["qcd"]["annual_limit"] * anchor
                gift = min(person["qcd"] * inflation, limit, balance)
            taxable = min(max(0.0, required[index] - gift), balance - gift)
            if balance > 0:
                scale(accounts[index]["pre"], 1 - (gift + taxable) / balance)
            reserved.append(max(0.0, required[index] - gift - taxable))
            charity += gift
            received.append(taxable)
        distributions = sum(received)

        # External income, employee deferrals and employer deposits.
        wages = [0.0] * len(people)
        ordinary = distributions
        benefits = 0.0
        untaxed = 0.0
        pensions = 0.0
        deferrals = 0.0
        saved_health = 0.0
        matches = 0.0
        payroll_wages = []
        for index, person in enumerate(people):
            if not alive[index]:
                payroll_wages.append(0.0)
                continue
            if ages[index] < person["retire_age"]:
                wages[index] = person["wage"] * inflation
            deferral = 0.0
            health = 0.0
            if wages[index] > 0 and expense_mode:
                deferral = min(person["deferral"] * inflation, wages[index])
                health = min(person["hsa"] * inflation, wages[index] - deferral)
                match = 0.0
                if deferral > 0:
                    match = person["match"] * inflation
                deposit(accounts[index]["pre"], deferral + match, (1 / 3, 1 / 3, 1 / 3))
                deposit(accounts[index]["hsa"], health, (1 / 3, 1 / 3, 1 / 3))
                deferrals += deferral
                saved_health += health
                matches += match
            payroll_wages.append(wages[index] - health)
            ordinary += wages[index] - deferral - health
            if ages[index] >= person["pension_age"]:
                # The first payment, or the current one of an existing pension, is the entered amount. Later years adjust it.
                adjustments = min(year, ages[index] - person["pension_age"])
                pensions += person["pension"] * (1 + case["inflation"] * person["pension_cola"]) ** adjustments
            untaxed += person["untaxed"] * inflation
            if ages[index] >= person["benefit_age"]:
                benefit = person["benefit"]
                if couple and not all(alive):
                    benefit = max(p["benefit"] for p in people)
                benefits += benefit * inflation
        ordinary += pensions
        external = ordinary + benefits + untaxed

        converted = 0.0
        wanted = [0.0] * len(people)
        for index, person in enumerate(people):
            if not alive[index]:
                continue
            wanted[index] = person["roth_contribution"]
            balance = total(accounts[index]["pre"])
            amount = min(person["conversion"], max(0.0, balance - reserved[index]))
            if amount > 0:
                for asset in ASSETS:
                    moved = accounts[index]["pre"][asset] * amount / balance
                    accounts[index]["pre"][asset] -= moved
                    accounts[index]["roth"][asset] += moved
                scale(accounts[index]["pre"], 1.0)
                converted += amount
        contribution = sum(wanted)

        medicare = 0.0
        frozen = MEDICARE["irmaa_top_threshold_frozen_through_year"]
        top_factor = (1 + case["inflation"]) ** max(0, case["start_year"] + year - frozen)
        for index, person in enumerate(people):
            if alive[index] and ages[index] >= 65:
                medicare += person["medicare"] * inflation
                if case["irmaa"]:
                    medicare += irmaa_per_person(magi_history[year - 2], single_history[year - 2], anchor, top_factor)

        payroll = 0.0
        if case["taxes"]:
            payroll = payroll_tax(payroll_wages, single, anchor)

        def taxes(taxable_draw):
            federal = federal_tax(ordinary + interest + converted + taxable_draw, dividends, benefits, single, seniors, anchor)
            if not case["taxes"]:
                federal.update(ordinary_tax=0.0, dividend_tax=0.0, rate=None)
            return federal["ordinary_tax"] + federal["dividend_tax"] + payroll, federal

        available = {b: sum(total(owner[b]) for owner in accounts) for b in BUCKETS}
        everything = sum(available.values()) + sum(houses)

        def taxable_part(amount):
            traditional = min(max(0.0, amount - available["post"]), available["pre"])
            return traditional + min(max(0.0, amount - available["post"] - available["pre"] - available["roth"]), available["hsa"])

        spending = 0.0
        tax_draw = 0.0
        schedule = 0.0
        scheduled = 0.0
        reinvested = 0.0
        if expense_mode:
            survivor = 1.0
            if couple and not all(alive):
                survivor = 0.75
            spending = case["expenses"] * inflation * survivor
            obligations = spending + medicare
        else:
            if base_draw is None:
                base_draw = case["withdrawal"]
                if case["withdrawal_percent"] is not None:
                    base_draw = opening * case["withdrawal_percent"] / (1 + case["inflation"]) ** (year - 1)
            schedule = base_draw * inflation
            scheduled = max(0.0, schedule - distributions - charity)
            obligations = medicare

        # Smallest withdrawal that pays obligations, tax and the contribution, and never less than the schedule.
        def needed(amount, funded):
            cash = obligations + taxes(taxable_part(amount))[0] + funded - external
            if expense_mode:
                return cash
            return max(cash, scheduled + funded, max(scheduled, medicare - external) + contribution)

        def solve(funded):
            amount = 0.0
            for _ in range(400):
                target = min(everything, max(0.0, needed(amount, funded)))
                if abs(target - amount) < 1e-10:
                    break
                amount = target
            return amount

        # A contribution is reduced only by cash that mandatory costs or the schedule need.
        if expense_mode:
            funded = contribution
            amount = solve(funded)
            if amount >= everything - 1e-9:
                unpaid = max(0.0, needed(amount, 0.0) - amount)
                funded = max(0.0, amount - needed(amount, 0.0))
                funded = min(contribution, funded)
            else:
                unpaid = 0.0
            surplus = max(0.0, external + amount - obligations - taxes(taxable_part(amount))[0] - funded)
            gap = unpaid
        else:
            first = min(everything, max(scheduled, medicare - external) + contribution)
            missing = max(scheduled, medicare - external) + contribution - first
            tax = taxes(taxable_part(first))[0]
            funded = max(0.0, contribution - missing)
            shortage = max(0.0, medicare + tax - (external + first - funded))
            funded = max(0.0, funded - shortage)
            amount = first
            if medicare + tax > external + first - funded + 1e-9:
                for _ in range(400):
                    target = min(everything, medicare + taxes(taxable_part(amount))[0] + funded - external)
                    if abs(target - amount) < 1e-10:
                        break
                    amount = target
            tax_draw = amount - first
            unpaid = max(0.0, medicare + taxes(taxable_part(amount))[0] - external - amount)
            gap = max(unpaid, missing - contribution, 0.0)
            surplus = 0.0
            spending = external + amount - funded - medicare - taxes(taxable_part(amount))[0]
            # Charity uses up the schedule first. Distributed cash beyond the rest is saved, unless obligations need it.
            reinvested = min(max(0.0, spending), max(0.0, distributions - max(0.0, schedule - charity)))
            spending -= reinvested

        tax, federal = taxes(taxable_part(amount))
        agi = federal["agi"]
        magi_history[year] = agi
        taken = draw(accounts, houses, amount)
        if surplus > 1e-9:
            for index in range(len(people)):
                if alive[index]:
                    deposit(accounts[index]["post"], surplus / sum(alive), (0, 0, 1))
        if reinvested > 0:
            for index in range(len(people)):
                deposit(accounts[index]["post"], reinvested * received[index] / distributions, (0, 0, 1))
        for index in range(len(people)):
            if contribution > 0:
                deposit(accounts[index]["roth"], funded * wanted[index] / contribution, (1 / 3, 1 / 3, 1 / 3))
        if case["allocation"]:
            allocate()

        record = {b: sum(total(owner[b]) for owner in accounts) for b in BUCKETS}
        record.update(stock=sum(owner[b]["stock"] for owner in accounts for b in BUCKETS), house=sum(houses), tax=tax, magi=agi,
                      medicare=medicare, gap=gap, spending=spending, qcd=charity, rmd=sum(required), converted=converted,
                      contributed=funded, schedule=schedule, reinvested=reinvested, expense_mode=expense_mode)
        # Portfolio activity excludes home sales. Conversions and transfers to a survivor stay inside the portfolio.
        record.update(gains=gains, fees=fees, deposits=deferrals + matches + saved_health + funded + surplus + reinvested,
                      withdrawn=charity + distributions + amount - taken["house"])
        # The parts of the federal return, and household cash flows.
        record.update(federal, wages=sum(wages) - deferrals - saved_health, pensions=pensions, distributed=distributions, interest=interest,
                      dividends=dividends, traditional_draw=taken["pre"], health_draw=taken["hsa"], payroll=payroll, benefits=benefits,
                      untaxed=untaxed, deferrals=deferrals, saved_health=saved_health, drawn=amount, tax_draw=tax_draw, surplus=surplus)
        records.append(record)
    return records
