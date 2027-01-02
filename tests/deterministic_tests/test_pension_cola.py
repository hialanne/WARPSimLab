"""FA-10: a pension's cost-of-living adjustment (COLA) begins the year after its first payment.

The entered amount is the first annual payment of a future pension, or the current annual payment of an existing one. Expected
payments come from _payments, which counts payment years from the person's age and shares no production code.
"""

import json

import numpy as np
import pytest

from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
from src.warpsimlab.sim.simulation import run_pipeline
from src.warpsimlab.utils.io_utils import get_data_file_path
from tests.architectural_helpers import (
    assert_tree_equal, make_market_period_selection, make_person, make_portfolio, make_simulation, public_input_tree)


PENSION = 40_000
HISTORY = [.08, .06, .04, .02, .05, -.03, .10, 0.0, .07]


def _payments(age, start_age, cola, inflation, amount=PENSION, death_age=None):
    """Nominal payments for years 0, 1, 2... given the inflation of years 1, 2..."""
    payments = [0.0]
    for year, rate in enumerate(inflation, start=1):
        attained = age + year
        if attained > start_age:
            amount *= 1 + rate * cola / 100
        paid = attained >= start_age and (death_age is None or attained < death_age)
        payments.append(amount * paid)
    return payments


def _retiree(age, start_age, cola, **values):
    return dict(dict(age=age, retire_age=50, pension=PENSION, pension_age=start_age, pension_inflation_adjustment_pct=cola), **values)


@pytest.fixture
def run_people():
    def run(*people, inflation=0.0, years=5, assets=None, expenses=0, market=None, **settings):
        budget = DynamicExpenses()
        budget.add_expense(2026, expenses)
        selection = make_market_period_selection(inflation=100 * inflation, **(market or {}))
        config = make_simulation(years_to_simulate=years, market_period_selection=selection, second_person_enabled=len(people) == 2, **settings)
        people = [make_person(**values) for values in people] + [make_person()]
        return run_pipeline(make_portfolio(**(assets or {})), make_portfolio(), *people[:2], budget, config)["core"]

    return run


@pytest.fixture
def run_history(run_people, tmp_path):
    """Run every historical window over HISTORY through the production dataset loader, with no investment returns."""
    files = {}
    for setting, filename, rows in (("historical_asset_returns_file", "us_asset_returns.json", [[0.0, 0.0, 0.0, None]] * len(HISTORY)),
                                    ("historical_inflation_file", "us_inflation.json", [[100 * rate] for rate in HISTORY])):
        with open(get_data_file_path(filename), encoding="utf-8") as source:
            dataset = json.load(source)
        dataset["data"] = [[1991 + index] + row for index, row in enumerate(rows)]
        dataset["metadata"].update(first_year=1991, last_year=1990 + len(rows), observations=len(rows))
        path = tmp_path / filename
        path.write_text(json.dumps(dataset), encoding="utf-8")
        files[setting] = str(path)

    def run(*people, **settings):
        # The configured inflation is deliberately unrelated to the observations.
        return run_people(*people, inflation=.99, results_mode="risk_analysis", risk_analysis_mode="historical_windows", **files, **settings)

    return run


def _pensions(core):
    return core["breakdown_by_class"]["pension"]


@pytest.mark.parametrize("age, start_age, cola, expected", [
    # The approved examples at 3% inflation, beginning at age 62 so that year 3 is age 65.
    (62, 65, 100, [0, 0, 0, 40_000, 41_200, 42_436]), (62, 65, 50, [0, 0, 0, 40_000, 40_600, 41_209]),
    (62, 65, 0, [0, 0, 0, 40_000, 40_000, 40_000]),
    (70, 65, 100, [0, 41_200, 42_436, 43_709.08, 45_020.3524, 46_370.962972]),
])
def test_approved_pension_examples(run_people, age, start_age, cola, expected):
    np.testing.assert_allclose(_pensions(run_people(_retiree(age, start_age, cola), inflation=.03))[0], expected, rtol=1e-12)


@pytest.mark.parametrize("inflation", [0.0, .03, -.02])
@pytest.mark.parametrize("cola", [0, 50, 100])
@pytest.mark.parametrize("wait", [-10, -1, 0, 1, 2, 4, 5, 6, 30], ids=lambda wait: f"starts-in-year-{wait}")
def test_first_payment_is_unadjusted_whenever_the_pension_begins(run_people, wait, cola, inflation):
    pension = _pensions(run_people(_retiree(60, 60 + wait, cola), inflation=inflation))[0]
    np.testing.assert_allclose(pension, _payments(60, 60 + wait, cola, [inflation] * 5), rtol=1e-12)
    if 1 <= wait <= 5:
        assert pension[wait] == PENSION and not np.any(pension[:wait])
    if wait > 5:
        assert not np.any(pension)


def test_no_pension_pays_nothing(run_people):
    assert not np.any(_pensions(run_people(_retiree(60, 55, 100, pension=0), inflation=.03)))


@pytest.mark.parametrize("deaths", [(None, None), (64, None), (None, 72), (62, 69)], ids=["both-live", "you-die", "spouse-dies", "both-die"])
@pytest.mark.parametrize("always_expenses", [True, False], ids=["expense", "withdrawal"])
def test_each_spouse_has_their_own_start_and_cola(run_people, always_expenses, deaths):
    """You start in year 3 at 100%. The Spouse, already 68, starts in year 2 at 50%. Deaths fall before and after both starts."""
    you = _retiree(60, 63, 100, modeled_death_age=deaths[0])
    spouse = _retiree(68, 70, 50, pension=10_000, modeled_death_age=deaths[1])
    yours = _payments(60, 63, 100, [.03] * 8, death_age=deaths[0])
    theirs = _payments(68, 70, 50, [.03] * 8, amount=10_000, death_age=deaths[1])
    settings = dict(inflation=.03, years=8, always_use_expense_mode=always_expenses, retirement_withdraw_mode="Off")
    expected = np.add(yours, theirs)
    for people, names in (((you, spouse), ("husband", "wife")), ((spouse, you), ("wife", "husband"))):
        core = run_people(*people, **settings)
        last = core["effective_end_index"][0] + 1
        np.testing.assert_allclose(_pensions(core)[0, :last], expected[:last], rtol=1e-12)
        for name, payments in zip(names, (yours, theirs)):
            np.testing.assert_allclose(core[f"net_income_{name}"][0, :last], payments[:last], rtol=1e-12, err_msg=name)
    assert (deaths == (62, 69)) == (last < 9)


def test_disabled_spouse_has_no_pension(run_people):
    config = make_simulation(years_to_simulate=3, market_period_selection=make_market_period_selection(inflation=3))
    people = [make_person(**_retiree(60, 61, 100)), make_person(**_retiree(70, 60, 100))]
    core = run_pipeline(make_portfolio(), make_portfolio(), *people, DynamicExpenses(), config)["core"]
    np.testing.assert_allclose(_pensions(core)[0], [0, 40_000, 41_200, 42_436], rtol=1e-12)


# Historical windows.

def test_approved_historical_example(run_history):
    pension = _pensions(run_history(_retiree(60, 63, 100)))[0]
    np.testing.assert_allclose(pension, [0, 0, 0, 40_000, 40_800, 42_840], rtol=1e-12)


@pytest.mark.parametrize("wait, cola", [(-5, 100), (0, 50), (1, 100), (3, 50), (3, 100), (5, 100), (9, 100)])
def test_each_window_adjusts_with_its_own_later_inflation(run_history, wait, cola):
    spouse = dict(_retiree(55, 57, 100 - cola, pension=7_000))
    core = run_history(_retiree(60, 60 + wait, cola), spouse)
    assert core["historical_window_start_year"].tolist() == [1991, 1992, 1993, 1994, 1995]
    for window, pension in enumerate(_pensions(core)):
        rates = HISTORY[window:window + 5]
        expected = np.add(_payments(60, 60 + wait, cola, rates), _payments(55, 57, 100 - cola, rates, amount=7_000))
        np.testing.assert_allclose(pension, expected, rtol=1e-12, err_msg=f"window {window}")


# Dollar presentation and random markets.

@pytest.mark.parametrize("wait", [0, 3])
def test_real_dollars_deflate_the_nominal_payment(run_people, run_history, wait):
    person = _retiree(60, 60 + wait, 50)
    real = _pensions(run_people(person, inflation=.03, inflation_mode="real"))[0]
    np.testing.assert_allclose(real, _payments(60, 60 + wait, 50, [.03] * 5) / 1.03 ** np.arange(6), rtol=1e-12)
    for window, pension in enumerate(_pensions(run_history(person, inflation_mode="real"))):
        rates = HISTORY[window:window + 5]
        prices = np.cumprod([1.0] + [1 + rate for rate in rates])
        np.testing.assert_allclose(pension, _payments(60, 60 + wait, 50, rates) / prices, rtol=1e-12, err_msg=f"window {window}")


def test_random_markets_do_not_change_the_pension(run_people):
    core = run_people(_retiree(60, 62, 100), inflation=.03, assets=dict(equity_post=100_000), results_mode="risk_analysis",
                      risk_analysis_mode="monte_carlo", num_sims=6, market=dict(equities=6, standard_deviations=dict(equities=15)))
    assert len(np.unique(core["total_assets"][:, 5])) == 6
    np.testing.assert_allclose(_pensions(core), [_payments(60, 62, 100, [.03] * 5)] * 6, rtol=1e-12)


# Taxes, cash flow, and independence from other income and other runs.

@pytest.mark.parametrize("always_expenses", [True, False], ids=["expense", "withdrawal"])
def test_pension_reaches_agi_tax_and_cash(run_people, always_expenses):
    """The pension starts in 2028, when 3% inflation has scaled the 2027 deduction of 16,600 and bracket of 12,800 once."""
    core = run_people(_retiree(50, 52, 100), inflation=.03, years=3, calculate_income_taxes=True, calculate_state_taxes=True,
                      always_use_expense_mode=always_expenses, retirement_withdraw_mode="Off")
    pension = [0, 0, 40_000, 41_200]
    tax = 1_318.40 + (40_000 - 17_098 - 13_184) * .12
    assert tax == pytest.approx(2_484.56)
    # The brackets grow with the pension from then on, so its tax does too.
    np.testing.assert_allclose(core["federal_agi"][0], pension, rtol=1e-12)
    np.testing.assert_allclose(core["federal_ordinary_tax"][0], [0, 0, tax, 1.03 * tax], rtol=1e-12)
    np.testing.assert_allclose(core["taxes"][0], core["federal_ordinary_tax"][0], rtol=1e-12)
    np.testing.assert_allclose(core["net_profit"][0], [0, 0, 40_000 - tax, 1.03 * (40_000 - tax)], rtol=1e-12)


def test_pension_pays_expenses_before_the_portfolio(run_people):
    """Expenses of 50,000 grow 3% a year from 2026. The pension covers part of them from year 2 and savings pay the rest."""
    core = run_people(_retiree(60, 62, 50), inflation=.03, years=3, expenses=50_000, assets=dict(cash_post=200_000))
    drawn = [51_500, 53_045 - 40_000, 54_636.35 - 40_600]
    np.testing.assert_allclose(core["cash_flow_shortfall"][0], [0] + drawn, rtol=1e-12)
    np.testing.assert_allclose(core["post_tax_assets"][0], 200_000 - np.cumsum([0] + drawn), rtol=1e-12)


def test_other_income_does_not_depend_on_the_pension(run_people):
    stream = dict(name="Special", owner="husband", amount=5_000, start_age=62, end_age=120, taxable=True, enabled=True,
                  adjustment_mode="inflation", adjustment_pct=50.0)
    other = dict(retire_age=63, income=80_000, ss=20_000, ss_age=62, annuity=9_000, annuity_age=62)
    results = []
    for pension in (0, PENSION):
        person = _retiree(60, 62, 100, pension=pension, **other)
        results.append(run_people(person, inflation=.03, years=4, special_income_streams=[stream])["breakdown_by_class"])
    growth = 1.03 ** np.arange(5)
    expected = dict(work=[0, *80_000 * growth[1:3], 0, 0], ss=[0, 0, *20_000 * growth[2:]], annuity=[0, 0, 9_000, 9_000, 9_000],
                    special_income=[0, 0, *5_000 * growth[2] * 1.015 ** np.arange(3)])
    for name, values in expected.items():
        np.testing.assert_array_equal(results[0][name], results[1][name], err_msg=name)
        np.testing.assert_allclose(results[1][name][0], values, rtol=1e-12, err_msg=name)


def test_consecutive_runs_share_no_pension_factors(run_history):
    """The same Person objects run with different inflation, start ages and historical windows, then again as at first."""
    people = [make_person(**_retiree(60, 62, 100)), make_person(**_retiree(66, 60, 50, pension=10_000))]
    before = public_input_tree(people)

    def run(inflation):
        config = make_simulation(years_to_simulate=5, market_period_selection=make_market_period_selection(inflation=100 * inflation),
                                 second_person_enabled=True)
        return run_pipeline(make_portfolio(), make_portfolio(), *people, DynamicExpenses(), config)["core"]

    def expected(inflation, start_age):
        rates = [inflation] * 5
        return np.add(_payments(60, start_age, 100, rates), _payments(66, 60, 50, rates, amount=10_000))

    first = run(.03)
    np.testing.assert_allclose(_pensions(first)[0], expected(.03, 62), rtol=1e-12)
    np.testing.assert_allclose(_pensions(run(.08))[0], expected(.08, 62), rtol=1e-12)
    people[0].pension_age = 64
    np.testing.assert_allclose(_pensions(run(.03))[0], expected(.03, 64), rtol=1e-12)
    run_history(_retiree(60, 62, 100), _retiree(66, 60, 50))
    people[0].pension_age = 62
    assert_tree_equal(run(.03), first)
    assert public_input_tree(people) == before
