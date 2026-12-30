"""Complete core runs compared with a second simulator that shares no production engine code.

Seeded households combine wages, benefits, contributions, RMDs, QCDs, conversions, Medicare, IRMAA, taxes, fees, homes,
rebalancing, retirement, deaths and exhaustion over eight years of independent returns. Every account and annual flow is
compared in every year, and the dollars shown by all five Simulation Summary tabs in every displayed year. The tests at the end
protect the 4.7.0 corrections of accounts emptied to rounding residue.
"""

import json
import random

import numpy as np
import pytest

from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
from src.warpsimlab.sim.engines import taxFundingEngine
from src.warpsimlab.sim.engines.statsCollector import compute_depletion_statistics
from src.warpsimlab.sim.simulation import run_pipeline
from src.warpsimlab.utils.io_utils import get_data_file_path
from tests.architectural_helpers import (
    install_market_path_generator, make_market_period_selection, make_person, make_portfolio, make_simulation)
from tests.independent_household_ledger import ASSETS, BUCKETS, simulate
from tests.summary_dialog_helpers import dollars, read_summary_tabs


HOLDINGS = {"post": ("equity_post", "bond_post", "cash_post"), "pre": ("equity_pre", "bond_pre", "cash_pre"),
            "roth": ("equity_roth", "bond_roth", "cash_roth"), "hsa": ("hsa_equity", "hsa_bond", "hsa_cash")}
REPORTED = {
    "post": ("post_tax_assets",), "pre": ("pre_tax_assets",), "roth": ("roth_assets",), "hsa": ("hsa_assets",),
    "stock": ("post_tax_equity", "pre_tax_equity", "roth_equity", "hsa_equity"), "house": ("real_estate",), "tax": ("taxes",),
    "magi": ("magi",), "medicare": ("medicare_cost", "irmaa"), "gap": ("funding_gap",), "qcd": ("qcd_husband", "qcd_wife"),
    "rmd": ("rmd_husband", "rmd_wife"), "converted": ("roth_conversions",), "contributed": ("roth_ira_contributions",),
    "schedule": ("scheduled_withdrawal",), "reinvested": ("reinvested_rmd",), "gains": ("investment_gains",), "fees": ("fund_expenses",),
    "deposits": ("portfolio_deposits",), "withdrawn": ("portfolio_withdrawals",), "taxed_benefits": ("taxable_social_security",),
    "agi": ("federal_agi",), "ordinary_tax": ("federal_ordinary_tax",), "dividend_tax": ("federal_qualified_dividend_tax",),
    "payroll": ("payroll_tax",), "traditional_draw": ("pre_tax_withdrawals",), "health_draw": ("hsa_taxable_withdrawals",),
    "distributed": ("taxable_rmd_husband", "taxable_rmd_wife"), "interest": ("bond_interest", "cash_interest"),
    "dividends": ("qualified_equity_distributions",)}
SEED_COUNT = 600
BATCH = 50
RETIRED = dict(age=66, retire_age=60)
MIXED_RETURNS = make_market_period_selection(equities=5, bonds=3, cash=2)


def _household(seed):
    rng = random.Random(seed)

    def sometimes(probability, low, high):
        if rng.random() < probability:
            return round(rng.uniform(low, high), 2)
        return 0.0

    size = 10 ** rng.uniform(4, 6.4)
    people = []
    for _ in range(rng.choice([1, 2])):
        age = rng.randint(55, 88)
        accounts = {}
        for bucket in BUCKETS:
            accounts[bucket] = {asset: sometimes(.6, 0, size) for asset in ASSETS}
        wage = sometimes(.7, 1e4, 3e5)
        people.append(dict(
            age=age, retire_age=rng.choice([50, age + rng.randint(1, 5)]), death_age=rng.choice([None, None, age + rng.randint(1, 9)]),
            wage=wage, deferral=min(wage, sometimes(.6, 1e3, 3e4)), match=sometimes(.5, 0, 1e4), hsa=sometimes(.5, 0, 8e3),
            pension=sometimes(.4, 1e3, 8e4), pension_age=rng.randint(50, 70), untaxed=sometimes(.2, 1e3, 3e4),
            benefit=sometimes(.7, 5e3, 5e4), benefit_age=rng.randint(62, 70), medicare=sometimes(.7, 1e3, 9e3),
            qcd=sometimes(.3, 1e3, 1.5e5), conversion=sometimes(.3, 1e3, 2e5), roth_contribution=sometimes(.3, 1e3, 2e4),
            house=sometimes(.2, 1e4, 5e5), accounts=accounts))
    returns = [[rng.uniform(-.5, .4), rng.uniform(-.15, .15), rng.uniform(0, .06)] for _ in range(8)]
    case = dict(
        people=people, years=8, start_year=2026, returns=returns, inflation=rng.choice([0, .025, .06]), house_return=0.0,
        dividend_yield=rng.choice([0, .015, .04]), fee=rng.choice([0, .002, .01]), rmd=rng.random() < .8, irmaa=rng.random() < .6,
        taxes=rng.random() < .8, prior_magi=[sometimes(.8, 1e4, 6e5), sometimes(.8, 1e4, 6e5)], always_expenses=rng.random() < .4,
        expenses=round(10 ** rng.uniform(3.5, 5.5), 2), withdrawal=round(10 ** rng.uniform(3.5, 5.3), 2),
        withdrawal_percent=rng.choice([None, .04, .1]), allocation=rng.choice([None, None, (.7, .2, .1)]))
    # Separate draws keep every other part of the established households. Half of the pensions begin during the simulation.
    adjustments = random.Random(f"pension adjustment {seed}")
    for person in people:
        person["pension_cola"] = adjustments.choice([0, .5, 1])
        if adjustments.random() < .5:
            person["pension_age"] = person["age"] + adjustments.randint(1, 7)
    # The average bond return that sets taxable interest is unrelated to the annual returns above.
    case["bond_yield"] = random.Random(f"bond yield {seed}").uniform(-.01, .10)
    # A quarter of the households schedule nothing and a quarter one tenth, so that distributions often exceed the schedule.
    if seed % 4 == 0:
        case.update(withdrawal=0.0, withdrawal_percent=None)
    elif seed % 4 == 1:
        case.update(withdrawal=case["withdrawal"] / 10, withdrawal_percent=None)
    return case


def _inputs(portfolios, people, expenses, **settings):
    budget = DynamicExpenses()
    budget.add_expense(2026, expenses)
    config = make_simulation(second_person_enabled=len(people) == 2, **settings)
    portfolios = [make_portfolio(**values) for values in portfolios] + [make_portfolio()]
    people = [make_person(**values) for values in people] + [make_person()]
    return *portfolios[:2], *people[:2], budget, config


def _run(portfolios, people, expenses, **settings):
    return run_pipeline(*_inputs(portfolios, people, expenses, **settings), build_plot_data=False)["core"]


def _production_inputs(case, monkeypatch):
    portfolios = []
    people = []
    flows = []
    untaxed = []
    gifts = make_simulation().qcd_settings
    for owner, person in zip(("husband", "wife"), case["people"]):
        assets = dict(real_estate=person["house"])
        for bucket in BUCKETS:
            for field, asset in zip(HOLDINGS[bucket], ASSETS):
                assets[field] = person["accounts"][bucket][asset]
        portfolios.append(assets)
        people.append(dict(
            age=person["age"], retire_age=person["retire_age"], income=person["wage"], ss=person["benefit"], ss_age=person["benefit_age"],
            pension=person["pension"], pension_age=person["pension_age"],
            pension_inflation_adjustment_pct=100 * person["pension_cola"], annual_401k_contribution=person["deferral"],
            annual_employer_match=person["match"], annual_hsa_contribution=person["hsa"], medicare_annual_cost=person["medicare"],
            modeled_death_age=person["death_age"]))
        window = dict(owner=owner, name="", start_age=0, end_age=120, enabled=True)
        flows.append(dict(window, type="roth_conversion", amount=person["conversion"], inflation_adjustment_pct=0.0))
        flows.append(dict(window, type="roth_ira_contribution", amount=person["roth_contribution"], inflation_adjustment_pct=0.0))
        untaxed.append(dict(window, amount=person["untaxed"], taxable=False, inflation_adjustment_pct=100.0))
        gifts[owner].update(enabled=person["qcd"] > 0, amount=person["qcd"])

    settings = dict(retirement_withdraw_mode="Fixed Dollar Amount + Inflation", retirement_withdraw_dollars=case["withdrawal"])
    if case["withdrawal_percent"] is not None:
        settings = dict(retirement_withdraw_mode="Percentage + Inflation", retirement_withdraw_pct=100 * case["withdrawal_percent"])
    if case["withdrawal"] == 0:
        settings = dict(retirement_withdraw_mode="Off")
    if case["allocation"]:
        stock, bonds, cash = case["allocation"]
        settings.update(sim_initial_allocation_mode="custom", custom_stock=stock, custom_bonds=bonds, custom_cash=cash,
                        rebalance_every_year=True)

    paths = np.vstack([np.zeros(3), case["returns"]]).T

    def market(*args, **kwargs):
        return dict(eq=paths[0].copy(), bd=paths[1].copy(), cs=paths[2].copy(), re=np.zeros(case["years"] + 1))

    install_market_path_generator(monkeypatch, market)
    # Solve taxes more tightly than the production one-dollar tolerance so that cents can be compared.
    monkeypatch.setattr(taxFundingEngine, "TAX_FUNDING_TOLERANCE", 1e-7)
    return _inputs(
        portfolios, people, case["expenses"], start_year=case["start_year"], years_to_simulate=case["years"],
        market_period_selection=make_market_period_selection(bonds=100 * case["bond_yield"], inflation=100 * case["inflation"]), fund_expense=case["fee"],
        use_fund_expenses=case["fee"] > 0, include_rmd=case["rmd"], calculate_income_taxes=case["taxes"],
        calculate_payroll_taxes=case["taxes"], irmaa_enabled=case["irmaa"], include_realestate=True,
        historical_magi=dict(two_years_prior=case["prior_magi"][0], one_year_prior=case["prior_magi"][1]),
        post_tax_equity_dividend_yield=case["dividend_yield"], always_use_expense_mode=case["always_expenses"],
        roth_flows=flows, special_income_streams=untaxed, qcd_settings=gifts, **settings)


def _assert_matches_ledger(seed, monkeypatch):
    case = _household(seed)
    expected = simulate(case)
    result = run_pipeline(*_production_inputs(case, monkeypatch), build_plot_data=False)["core"]
    for year, record in enumerate(expected, 1):
        for name, fields in REPORTED.items():
            actual = sum(result[field][0, year] for field in fields)
            assert actual == pytest.approx(record[name], rel=0, abs=.02), f"seed {seed}, year {year}, {name}"
        spending = result["net_profit"][0, year]
        if record["expense_mode"]:
            spending = result["expense_amt"][0, year]
        assert spending == pytest.approx(record["spending"], rel=0, abs=.02), f"seed {seed}, year {year}, spending"


@pytest.mark.parametrize("first", range(0, SEED_COUNT, BATCH))
def test_every_account_and_flow_matches_the_independent_ledger(first, monkeypatch):
    for seed in range(first, first + BATCH):
        _assert_matches_ledger(seed, monkeypatch)


def _expected_tabs(record):
    """Rows of the Income, Cash Flow and Taxes tabs, derived from one ledger year without production results."""
    cash_income = record["wages"] + record["pensions"] + record["benefits"] + record["untaxed"]
    contributions = record["deferrals"] + record["saved_health"]
    net = cash_income + record["distributed"] - record["tax"] - record["contributed"] - record["medicare"] - record["spending"]
    income = {"Gross Wages": record["wages"] + contributions, "Social Security": record["benefits"], "Pensions and Annuities": record["pensions"],
              "Special Income": record["untaxed"], "Total Income": cash_income + contributions}
    taxes = {"Taxable Wages": record["wages"], "Taxable Social Security": record["taxed_benefits"], "Pensions and Annuities": record["pensions"],
             "Taxable RMDs": record["distributed"], "Other Tax-Deferred Withdrawals": record["traditional_draw"],
             "Roth Conversions": record["converted"], "Interest Income": record["interest"],
             "Qualified Equity Distributions": record["dividends"], "Other Taxable Income": record["health_draw"], "Federal AGI": record["agi"],
             "Federal Ordinary Income Tax": record["ordinary_tax"], "Federal Qualified Distribution Tax": record["dividend_tax"],
             "State Income Tax": 0, "Payroll Taxes": record["payroll"], "Total Taxes": record["tax"]}
    cash = {"Total Income": income["Total Income"], "Cash RMDs": record["distributed"], "Taxes": record["tax"], "Funding Gap": record["gap"]}
    expense_rows = {
        "Employee 401(k) / IRA Contributions": record["deferrals"], "Employee HSA Contributions": record["saved_health"],
        "Net Household Income": cash_income + record["distributed"] - record["tax"], "Roth IRA Contributions": record["contributed"],
        "Workplace Roth Contributions": 0, "Household Expenses": record["spending"], "Net Cash Flow": net, "Qualified HSA Withdrawals": 0,
        "Additional Asset Funding": record["drawn"], "Returned to Savings": record["surplus"]}
    withdrawal_rows = {
        "Qualified Charitable Distributions": record["qcd"], "Employee 401(k) / IRA and HSA": contributions, "Roth Contributions": record["contributed"],
        "Medicare and IRMAA": record["medicare"]}
    if record["expense_mode"]:
        withdrawal_rows.update({
            "Scheduled Withdrawal": None, "Other Withdrawals and Asset Sales": None, "Extra Withdrawals for Taxes": None,
            "Household Expenses": record["spending"], "Net Cash Flow Before Retirement": net, "Asset Funding Including HSA": record["drawn"],
            "Returned to Savings": record["surplus"], "Available for Spending": None})
    else:
        withdrawal_rows.update({
            "Scheduled Withdrawal": record["schedule"], "Other Withdrawals and Asset Sales": record["drawn"] - record["tax_draw"],
            "Extra Withdrawals for Taxes": record["tax_draw"], "Household Expenses": None, "Net Cash Flow Before Retirement": None,
            "Asset Funding Including HSA": None, "Returned to Savings": record["reinvested"], "Reinvested RMDs": record["reinvested"],
            "Available for Spending": max(0.0, record["spending"])})
    return income, dict(cash, **expense_rows), dict(cash, **withdrawal_rows), taxes


@pytest.mark.parametrize("first", range(0, 200, BATCH))
def test_every_displayed_summary_dollar_matches_the_independent_ledger(first, monkeypatch):
    compared = 0
    for seed in range(first, first + BATCH):
        case = _household(seed)
        records = simulate(case)
        if not records:
            continue
        inputs = _production_inputs(case, monkeypatch)
        results = run_pipeline(*inputs, build_plot_data=False)["summary_results"]
        tabs = read_summary_tabs(monkeypatch, results, *inputs[2:4], inputs[-1])

        def check(rows, column, expected, where):
            nonlocal compared
            for label, value in expected.items():
                actual = rows[label][column]
                if value is None:
                    assert actual == "-", f"seed {seed}, {where}, {label}"
                    continue
                # Half a dollar of display rounding and the two cents allowed between the simulators.
                assert dollars(actual) == pytest.approx(value, rel=0, abs=.52), f"seed {seed}, {where}, {label}"
                compared += 1

        for column, header in enumerate(tabs.years):
            record = records[header - case["start_year"] - 1]
            income, expense_rows, withdrawal_rows, taxes = _expected_tabs(record)
            check(tabs.income, column, income, header)
            check(tabs.taxes, column, taxes, header)
            rate = "N/A"
            if record["rate"] is not None:
                rate = f"{100 * record['rate']:.0f}%"
            assert tabs.taxes["Federal Marginal Tax Rate"][column] == rate, f"seed {seed}, {header}"
            if case["always_expenses"]:
                check(tabs.cash, column, expense_rows, header)
                assert dollars(tabs.cash["Medicare"][column]) + dollars(tabs.cash["IRMAA"][column]) == pytest.approx(record["medicare"], abs=1.02)
            else:
                # The pre-retirement rows appear only when a displayed year is before retirement.
                expected = {label: value for label, value in withdrawal_rows.items() if label in tabs.cash}
                working = any(records[year - case["start_year"] - 1]["expense_mode"] for year in tabs.years)
                assert ("Returned to Savings" in expected, "Household Expenses" in expected, "Reinvested RMDs" in expected) == (
                    working, working, not working)
                assert set(tabs.cash) == set(expected)
                check(tabs.cash, column, expected, header)

        for section in tabs.portfolio:
            balance = records[min(section.balance_year - case["start_year"], len(records)) - 1]
            if section.balance_year > case["start_year"]:
                balances = {"Tax-Deferred Assets": balance["pre"], "Taxable Assets": balance["post"], "Roth Assets": balance["roth"],
                            "HSA Assets": balance["hsa"], "Total Portfolio": sum(balance[bucket] for bucket in BUCKETS), "Real Estate": balance["house"]}
                check({label: [section.rows[label]] for label in balances}, 0, balances, section.title)
            activity = records[section.activity_year - case["start_year"] - 1]
            flows = {"Gains/Losses": activity["gains"], "Fund Expenses": activity["fees"], "Deposits": activity["deposits"],
                     "Withdrawals": activity["withdrawn"]}
            check({label: [section.rows[label]] for label in flows}, 0, flows, section.title)

        lifetime = {"Taxes": "tax", "Medicare and IRMAA": "medicare", "Fund Expenses": "fees", "Funding Gap": "gap"}
        check({label: [tabs.summary[label]] for label in lifetime}, 0,
              {label: sum(record[name] for record in records) for label, name in lifetime.items()}, "lifetime")
    assert compared > 40 * BATCH


def test_random_households_exercise_every_financial_feature():
    seen = {name: 0 for name in ("tax", "medicare", "gap", "house", "qcd", "rmd", "converted", "contributed", "schedule", "reinvested", "gains",
                                 "fees", "deposits", "withdrawn", "taxed_benefits", "dividend_tax", "payroll", "traditional_draw", "health_draw",
                                 "tax_draw", "surplus")}
    modes = set()
    transitions = 0
    pensions = {"existing": 0, "future": 0}
    for seed in range(SEED_COUNT):
        case = _household(seed)
        records = simulate(case)
        for person in case["people"]:
            wait = person["pension_age"] - person["age"]
            if person["pension"] and person["pension_cola"] and case["inflation"]:
                pensions["existing"] += wait <= 0
                pensions["future"] += 0 < wait < 8
        used = {record["expense_mode"] for record in records}
        modes |= used
        transitions += len(used) == 2
        for name in seen:
            seen[name] += any(record[name] > 1 for record in records)
    assert modes == {True, False}
    assert transitions >= 50
    assert min(pensions.values()) >= 50, pensions
    # Extra withdrawals for taxes are rare here and also have hand-calculated cases.
    assert seen.pop("tax_draw") >= 10
    assert min(seen.values()) >= 50, seen


def test_independent_ledger_reproduces_the_hand_calculated_example():
    person = dict(age=62, retire_age=60, death_age=None, wage=0, deferral=0, match=0, hsa=0, pension=0, pension_age=99, pension_cola=0, untaxed=0,
                  benefit=0, benefit_age=99, medicare=0, qcd=0, conversion=0, roth_contribution=0, house=0)
    case = dict(_household(0), people=[person], years=1, returns=[[.05, .05, .05]], inflation=0, fee=0, taxes=False, irmaa=False,
                withdrawal=40_000, withdrawal_percent=None, expenses=40_000, allocation=None)
    for bucket in BUCKETS:
        for always_expenses in (True, False):
            accounts = {name: dict.fromkeys(ASSETS, 0.0) for name in BUCKETS}
            accounts[bucket]["stock"] = 1_000_000.0
            record = simulate(dict(case, people=[dict(person, accounts=accounts)], always_expenses=always_expenses))[0]
            assert record[bucket] == pytest.approx(1_010_000)
            assert record["spending"] == pytest.approx(40_000)
            assert record["gap"] == 0


def test_deterministic_historical_and_monte_carlo_paths_agree_on_the_same_returns(tmp_path):
    """Constant markets reach the core by three routes and must give one financial result."""
    files = {}
    for setting, filename, rates in (("historical_asset_returns_file", "us_asset_returns.json", [6.0, 3.0, 2.0, None]),
                                     ("historical_inflation_file", "us_inflation.json", [2.5])):
        with open(get_data_file_path(filename), encoding="utf-8") as source:
            dataset = json.load(source)
        dataset["data"] = [[year] + rates for year in range(1991, 2001)]
        dataset["metadata"].update(first_year=1991, last_year=2000, observations=10)
        path = tmp_path / filename
        path.write_text(json.dumps(dataset), encoding="utf-8")
        files[setting] = str(path)
    assets = dict(equity_pre=600_000, bond_post=200_000, cash_roth=90_000)
    people = [dict(age=70, retire_age=60, ss=30_000, ss_age=67, medicare_annual_cost=5_000, pension=20_000, pension_age=73,
                   pension_inflation_adjustment_pct=50.0), dict(age=66, retire_age=68, income=70_000)]
    flows = [dict(owner="husband", type="roth_conversion", name="", amount=25_000, start_age=0, end_age=120, enabled=True,
                  inflation_adjustment_pct=100.0)]
    results = []
    for settings in (dict(), dict(results_mode="risk_analysis", risk_analysis_mode="monte_carlo", num_sims=2),
                     dict(results_mode="risk_analysis", risk_analysis_mode="historical_windows")):
        results.append(_run(
            [assets, assets], people, 60_000, years_to_simulate=8, include_rmd=True, calculate_income_taxes=True, calculate_payroll_taxes=True,
            irmaa_enabled=True, historical_magi=dict(two_years_prior=300_000, one_year_prior=100_000), fund_expense=.002, use_fund_expenses=True,
            always_use_expense_mode=False, retirement_withdraw_mode="Percentage + Inflation", post_tax_equity_dividend_yield=.015, roth_flows=flows,
            market_period_selection=make_market_period_selection(equities=6, bonds=3, cash=2, inflation=2.5), **files, **settings))
    assert [result["total_assets"].shape[0] for result in results] == [1, 2, 3]
    baseline = results[0]
    compared = 0
    for result in results[1:]:
        for name, values in baseline.items():
            if isinstance(values, np.ndarray) and values.ndim == 2:
                for path in result[name]:
                    np.testing.assert_allclose(path, values[0], rtol=1e-12, atol=1e-6, err_msg=name)
                compared += 1
    assert compared > 100


# E2E-1: an exhausted couple kept rounding residue in Withdrawal Mode and was not counted as depleted.

@pytest.mark.parametrize("years", [5, 12], ids=["exhausted-in-the-final-year", "exhausted-before-the-final-year"])
def test_exhausted_couple_is_depleted_in_the_year_its_withdrawal_goes_unfunded(years):
    portfolios = [dict(equity_post=100_000, cash_pre=50_000), dict(equity_post=150_000, cash_pre=80_000)]
    result = _run(portfolios, [RETIRED, RETIRED], 0, years_to_simulate=years, always_use_expense_mode=False, market_period_selection=MIXED_RETURNS,
                  retirement_withdraw_mode="Fixed Dollar Amount", retirement_withdraw_dollars=100_000)
    assert np.flatnonzero(result["funding_gap"][0] > .01)[0] == 5
    statistics = compute_depletion_statistics(result["total_assets"], result["year"][0])
    assert result["total_assets"][0, 5] == 0
    assert statistics["earliest_depletion_year"] == 2031


# E2E-2: residue left by a QCD or RMD that emptied an account decided how the next deposit was invested.

@pytest.fixture
def drained_ira():
    """The QCD empties this IRA. The same year's 401(k) contribution is then its only content."""
    def run(assets, conversion=0.0):
        settings = make_simulation().qcd_settings
        settings["husband"].update(enabled=True, amount=50_000, start_age=71)
        flows = [dict(owner="husband", type="roth_conversion", name="", amount=conversion, start_age=0, end_age=120, enabled=True,
                      inflation_adjustment_pct=0.0)]
        worker = dict(age=74, retire_age=78, income=80_000, annual_401k_contribution=20_000)
        holdings = dict(zip(HOLDINGS["pre"], assets))
        result = _run([holdings], [worker], 60_000, qcd_settings=settings, roth_flows=flows, market_period_selection=MIXED_RETURNS)
        assert result["qcd_husband"][0, 1] == pytest.approx(assets[0] * 1.05 + assets[1] * 1.03 + assets[2] * 1.02)
        return result

    return run


@pytest.mark.parametrize("assets", [(1_000, 7_000, 4_000), (1_000, 2_000, 7_000)], ids=["short-positions", "single-asset"])
def test_contribution_to_an_emptied_account_uses_the_equal_allocation(drained_ira, assets):
    result = drained_ira(assets)
    actual = [result[name][0, 1] for name in ("pre_tax_equity", "pre_tax_bonds", "pre_tax_cash")]
    assert sum(actual) == pytest.approx(20_000)
    assert actual == pytest.approx([20_000 / 3] * 3)


def test_conversion_after_a_drained_ira_does_not_create_wealth(drained_ira):
    result = drained_ira((1_000, 7_000, 4_000), conversion=10_000)
    assert result["roth_conversions"][0, 1] == pytest.approx(10_000)
    assert result["total_assets"][0, 1] == pytest.approx(20_000)
