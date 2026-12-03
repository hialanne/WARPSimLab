"""Per-person RMD starting ages through the real simulation core.

WARPSimLab 4.7.0 estimates each person's birth year as start_year - initial_age: before 1960 the modeled
starting age is 73, otherwise 75. Index 0 is the initial financial condition; annual activity, including RMDs,
begins at index 1, when a person's attained age is initial_age + index.

Expected values come from an independent oracle using the IRS Uniform Lifetime Table, with zero market returns
and no income, expenses, taxes or withdrawals other than those under test.
"""

import numpy as np
import pytest

from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
from src.warpsimlab.sim import run_sim_core
from src.warpsimlab.sim.engines import monteCarloEngine
from src.warpsimlab.sim.run_sim_core import simulate_yearly_portfolios
from src.warpsimlab.sim.simulation import run_pipeline
from src.warpsimlab.utils.rmd import determine_rmd_start_age
from tests.architectural_helpers import make_execution_case, make_person, make_portfolio, make_simulation
from tests.numerical_reference_scenarios import DATA

IRS_DIVISORS = {73: 26.5, 74: 25.5, 75: 24.6, 76: 23.7, 77: 22.9, 78: 22.0, 79: 21.1, 80: 20.2, 81: 19.4,
                82: 18.5, 83: 17.7, 84: 16.8, 85: 16.0}
PRE_TAX = 100_000.0
EXPENSE_MODE = {"expense": True, "withdrawal": False}

# Approved acceptance cases for a 2026 start: initial age, starting age, first eligible modeled year.
ACCEPTANCE_CASES = [(68, 73, 2031), (67, 73, 2032), (66, 75, 2035), (65, 75, 2036), (73, 73, 2027)]


@pytest.fixture
def zero_market(monkeypatch):
    def zero_path(sim_config, years_to_simulate, sim_index=None, run_context=None):
        zeros = np.zeros(years_to_simulate + 1, dtype=float)
        return {"eq": zeros.copy(), "bd": zeros.copy(), "cs": zeros.copy(), "re": zeros.copy()}

    monkeypatch.setattr(monteCarloEngine, "generate_market_path", zero_path)


@pytest.fixture
def start_age_calls(monkeypatch):
    """Record every starting-age determination made by the core, without changing its result."""
    calls = []

    def recording_determine(start_year, initial_age):
        calls.append((start_year, initial_age))
        return determine_rmd_start_age(start_year, initial_age)

    monkeypatch.setattr(run_sim_core, "determine_rmd_start_age", recording_determine)
    return calls


def run_household(*, husband_age, wife_age=40, start_year=2026, years=11, mode="withdrawal", couple=False,
                  include_rmd=True, h_pre=PRE_TAX, w_pre=PRE_TAX, num_sims=1, **config):
    filing_status = "Single"
    if couple:
        filing_status = "Married filing jointly"
    sim_config = make_simulation(
        start_year=start_year, years_to_simulate=years, results_mode="baseline", include_rmd=include_rmd,
        second_person_enabled=couple, tax_filing_status=filing_status, sim_initial_allocation_mode="dont-rebalance",
        retirement_withdraw_mode="Off", always_use_expense_mode=EXPENSE_MODE[mode], **config)
    return simulate_yearly_portfolios(
        make_portfolio(equity_pre=h_pre), make_portfolio(equity_pre=w_pre), make_person(age=husband_age, retire_age=50),
        make_person(age=wife_age, retire_age=50), DynamicExpenses(), sim_config, num_sims=num_sims)


def oracle_rmds(initial_age, start_age, years, pre_tax=PRE_TAX):
    """Required distributions by year index when nothing but the RMD leaves the pre-tax balance."""
    values = [0.0]
    balance = pre_tax
    for index in range(1, years + 1):
        age = initial_age + index
        rmd = 0.0
        if age >= start_age:
            rmd = balance / IRS_DIVISORS[age]
        balance -= rmd
        values.append(rmd)
    return np.array(values)


def first_positive_year(results, field):
    years = results["year"][0]
    positive = years[results[field][0] > 0]
    if len(positive) == 0:
        return None
    return int(positive[0])


def roth_conversion(amount, age):
    return dict(name="Conversion", owner="husband", type="roth_conversion", amount=amount, start_age=age,
                end_age=age, enabled=True, inflation_adjustment_pct=0.0)


@pytest.mark.parametrize("mode", ["expense", "withdrawal"])
@pytest.mark.parametrize("initial_age, start_age, first_year", ACCEPTANCE_CASES)
def test_acceptance_cases_take_first_rmd_in_the_expected_year(zero_market, start_age_calls, mode, initial_age,
                                                               start_age, first_year):
    results = run_household(husband_age=initial_age, mode=mode)
    expected = oracle_rmds(initial_age, start_age, 11)

    assert start_age_calls == [(2026, initial_age)]
    assert first_positive_year(results, "rmd_husband") == first_year
    np.testing.assert_allclose(results["rmd_husband"][0], expected, rtol=1e-12, atol=1e-9)
    np.testing.assert_allclose(results["breakdown_by_class"]["rmd"][0], expected, rtol=1e-12, atol=1e-9)
    np.testing.assert_allclose(results["pre_tax_assets"][0], PRE_TAX - np.cumsum(expected), rtol=1e-12, atol=1e-9)
    assert results["rmd_husband"][0, 0] == 0.0


@pytest.mark.parametrize("mode", ["expense", "withdrawal"])
@pytest.mark.parametrize("initial_age", [66, 65])
def test_1960_or_later_cohort_has_no_rmd_at_ages_73_and_74(zero_market, mode, initial_age):
    results = run_household(husband_age=initial_age, mode=mode)
    ages = initial_age + np.arange(results["year"].shape[1])
    rmd = results["rmd_husband"][0]

    assert np.all(rmd[(ages == 73) | (ages == 74)] == 0.0)
    assert np.all(rmd[ages < 75] == 0.0)
    assert rmd[ages == 75][0] == pytest.approx(PRE_TAX / IRS_DIVISORS[75], rel=1e-12)
    # Year-end pre-tax balances are untouched until the first RMD year.
    assert np.all(results["pre_tax_assets"][0][ages < 75] == PRE_TAX)


@pytest.mark.parametrize("mode", ["expense", "withdrawal"])
@pytest.mark.parametrize("start_year, initial_age, start_age", [
    (1995, 66, 73),   # historical start, estimated birth year 1929
    (2000, 41, 73),   # historical start, 1959: the last age-73 birth year
    (2000, 40, 75),   # historical start, 1960: the first age-75 birth year
    (2040, 81, 73),   # future start, 1959, already past 73
    (2040, 80, 75),   # future start, 1960, already past 75
    (2050, 70, 75),   # future start, 1980
])
def test_historical_and_future_start_years_use_the_estimated_birth_year(zero_market, start_age_calls, mode,
                                                                         start_year, initial_age, start_age):
    years = max(1, start_age - initial_age) + 2
    results = run_household(husband_age=initial_age, start_year=start_year, years=years, mode=mode)

    assert start_age_calls == [(start_year, initial_age)]
    assert first_positive_year(results, "rmd_husband") == start_year + max(1, start_age - initial_age)
    np.testing.assert_allclose(results["rmd_husband"][0], oracle_rmds(initial_age, start_age, years),
                               rtol=1e-12, atol=1e-9)


@pytest.mark.parametrize("mode", ["expense", "withdrawal"])
@pytest.mark.parametrize("husband_age, wife_age", [(67, 66), (66, 67)])
def test_two_person_household_applies_each_persons_own_starting_age(zero_market, start_age_calls, mode,
                                                                     husband_age, wife_age):
    results = run_household(husband_age=husband_age, wife_age=wife_age, couple=True, mode=mode)
    starting_ages = {67: 73, 66: 75}
    first_years = {67: 2032, 66: 2035}
    expected_h = oracle_rmds(husband_age, starting_ages[husband_age], 11)
    expected_w = oracle_rmds(wife_age, starting_ages[wife_age], 11)

    # Each starting age is determined once per run, for its own person.
    assert start_age_calls == [(2026, husband_age), (2026, wife_age)]
    assert first_positive_year(results, "rmd_husband") == first_years[husband_age]
    assert first_positive_year(results, "rmd_wife") == first_years[wife_age]
    np.testing.assert_allclose(results["rmd_husband"][0], expected_h, rtol=1e-12, atol=1e-9)
    np.testing.assert_allclose(results["rmd_wife"][0], expected_w, rtol=1e-12, atol=1e-9)
    np.testing.assert_allclose(results["breakdown_by_class"]["rmd"][0], expected_h + expected_w,
                               rtol=1e-12, atol=1e-9)


@pytest.mark.parametrize("mode", ["expense", "withdrawal"])
def test_single_person_simulation_ignores_inactive_spouse(zero_market, start_age_calls, mode):
    # The inactive spouse would be in the age-73 cohort and holds pre-tax assets; neither may matter.
    results = run_household(husband_age=66, wife_age=72, couple=False, mode=mode)

    assert start_age_calls == [(2026, 66)]
    assert np.all(results["rmd_wife"] == 0.0)
    np.testing.assert_allclose(results["rmd_husband"][0], oracle_rmds(66, 75, 11), rtol=1e-12, atol=1e-9)
    assert first_positive_year(results, "rmd_husband") == 2035


@pytest.mark.parametrize("mode", ["expense", "withdrawal"])
@pytest.mark.parametrize("husband_age, wife_age", [(73, 76), (67, 66)])
def test_disabled_rmds_produce_no_distribution_for_either_cohort(zero_market, mode, husband_age, wife_age):
    results = run_household(husband_age=husband_age, wife_age=wife_age, couple=True, include_rmd=False, mode=mode)

    for field in ("rmd_husband", "rmd_wife", "taxable_rmd_husband", "taxable_rmd_wife"):
        assert np.all(results[field] == 0.0), field
    assert np.all(results["breakdown_by_class"]["rmd"] == 0.0)
    assert np.all(results["pre_tax_assets"] == 2 * PRE_TAX)


@pytest.mark.parametrize("mode", ["expense", "withdrawal"])
def test_zero_pre_tax_assets_produce_no_distribution_after_either_starting_age(zero_market, mode):
    # Both people are past their starting ages (1959: 73, 1960: 75) for the whole horizon.
    results = run_household(husband_age=76, wife_age=75, start_year=2035, couple=True, h_pre=0.0, w_pre=0.0,
                            years=4, mode=mode)

    assert determine_rmd_start_age(2035, 76) == 73
    assert determine_rmd_start_age(2035, 75) == 75
    assert np.all(results["rmd_husband"] == 0.0)
    assert np.all(results["rmd_wife"] == 0.0)
    assert np.all(results["pre_tax_assets"] == 0.0)


@pytest.mark.parametrize("mode", ["expense", "withdrawal"])
@pytest.mark.parametrize("start_year, start_age", [(2026, 73), (2034, 75)])
@pytest.mark.parametrize("conversion", [50_000.0, 100_000.0])
def test_roth_conversion_preserves_the_required_distribution(zero_market, mode, start_year, start_age, conversion):
    # The person is 72 at the start and 73 in the conversion year: 1954 is the age-73 cohort, 1962 the age-75 one.
    results = run_household(husband_age=72, start_year=start_year, years=1, mode=mode,
                            roth_flows=[roth_conversion(conversion, 73)])

    required = 0.0
    if start_age == 73:
        required = PRE_TAX / IRS_DIVISORS[73]
    # The conversion never displaces the RMD; when it would exhaust the balance it is reduced by the RMD.
    converted = min(conversion, PRE_TAX - required)
    assert results["rmd_husband"][0, 1] == pytest.approx(required, rel=1e-12)
    assert results["roth_conversions"][0, 1] == pytest.approx(converted, rel=1e-12)
    assert results["pre_tax_assets"][0, 1] == pytest.approx(PRE_TAX - required - converted, abs=1e-9)
    assert results["roth_assets"][0, 1] == pytest.approx(converted, rel=1e-12)


def qcd_oracle(initial_age, start_age, years, mode, value):
    """QCD rules: starts at 73 here; Fixed Amount pays regardless of RMD eligibility, Percent of RMD scales it."""
    rows = [dict(rmd=0.0, qcd=0.0, offset=0.0, taxable=0.0)]
    balance = PRE_TAX
    for index in range(1, years + 1):
        age = initial_age + index
        rmd = 0.0
        if age >= start_age:
            rmd = balance / IRS_DIVISORS[age]
        qcd = 0.0
        if age >= 73:
            qcd = value
            if mode == "Percent of RMD":
                qcd = rmd * value / 100.0
            qcd = min(qcd, balance)
        offset = min(qcd, rmd)
        rows.append(dict(rmd=rmd, qcd=qcd, offset=offset, taxable=rmd - offset))
        balance -= qcd + rmd - offset
    return rows


@pytest.mark.parametrize("year_mode", ["expense", "withdrawal"])
@pytest.mark.parametrize("qcd_mode, value", [("Fixed Amount", 5_000.0), ("Percent of RMD", 50.0)])
@pytest.mark.parametrize("start_year, start_age", [(2026, 73), (2034, 75)])
def test_qcd_before_and_after_the_rmd_starting_age(zero_market, year_mode, qcd_mode, value, start_year, start_age):
    # Ages 73-76 in years 1-4. A Fixed Amount QCD is paid before RMD eligibility without offsetting any RMD;
    # a Percent of RMD QCD is zero until the person's own starting age.
    config = make_simulation()
    qcd_settings = config.qcd_settings
    qcd_settings["husband"].update(enabled=True, mode=qcd_mode, amount=value, percent=value, start_age=73)
    results = run_household(husband_age=72, start_year=start_year, years=4, mode=year_mode, qcd_settings=qcd_settings)

    expected = qcd_oracle(72, start_age, 4, qcd_mode, value)
    for index, row in enumerate(expected):
        assert results["rmd_husband"][0, index] == pytest.approx(row["rmd"], rel=1e-12, abs=1e-9), index
        assert results["qcd_husband"][0, index] == pytest.approx(row["qcd"], rel=1e-12, abs=1e-9), index
        assert results["qcd_rmd_offset_husband"][0, index] == pytest.approx(row["offset"], rel=1e-12, abs=1e-9), index
        assert results["taxable_rmd_husband"][0, index] == pytest.approx(row["taxable"], rel=1e-12, abs=1e-9), index
    if start_age == 75:
        assert results["rmd_husband"][0, 1] == 0.0 and results["rmd_husband"][0, 2] == 0.0
        if qcd_mode == "Fixed Amount":
            assert results["qcd_husband"][0, 1] == pytest.approx(5_000.0)
        else:
            assert results["qcd_husband"][0, 1] == 0.0 and results["qcd_husband"][0, 2] == 0.0
            assert results["qcd_husband"][0, 3] > 0.0


@pytest.mark.parametrize("mode", ["expense", "withdrawal"])
def test_surviving_spouse_applies_own_starting_age_to_inherited_pre_tax_assets(zero_market, mode):
    # You (70 in 2026, estimated birth year 1956, starting age 73) die at 71 holding all pre-tax assets. The
    # Spouse (66, 1960, starting age 75) inherits them and takes no RMD at 73 or 74.
    sim_config = make_simulation(
        years_to_simulate=10, results_mode="baseline", include_rmd=True, second_person_enabled=True,
        tax_filing_status="Married filing jointly", sim_initial_allocation_mode="dont-rebalance",
        retirement_withdraw_mode="Off", always_use_expense_mode=EXPENSE_MODE[mode])
    results = simulate_yearly_portfolios(
        make_portfolio(equity_pre=PRE_TAX), make_portfolio(),
        make_person(age=70, retire_age=50, modeled_death_age=71), make_person(age=66, retire_age=50),
        DynamicExpenses(), sim_config, num_sims=1)

    assert np.all(results["rmd_husband"] == 0.0)
    expected = oracle_rmds(66, 75, 10)
    np.testing.assert_allclose(results["rmd_wife"][0], expected, rtol=1e-12, atol=1e-9)
    assert first_positive_year(results, "rmd_wife") == 2035
    np.testing.assert_allclose(results["pre_tax_assets"][0], PRE_TAX - np.cumsum(expected), rtol=1e-12, atol=1e-9)


def cohort_execution_case(**overrides):
    # Start 2030: You are 71 (1959, starting age 73, first RMD at index 2) and the Spouse is 70
    # (1960, starting age 75, first RMD at index 5). Both survive the 8-year horizon.
    case = make_execution_case(start_year=2030, **overrides)
    case["husband"].age, case["husband"].modeled_death_age = 71, None
    case["wife"].age, case["wife"].modeled_death_age = 70, None
    return case


@pytest.mark.parametrize("mode, overrides", [
    ("deterministic", dict(num_sims=1)),
    ("monte_carlo", dict(num_sims=3, results_mode="risk_analysis", risk_analysis_mode="monte_carlo")),
    ("historical_windows", dict(num_sims=3, results_mode="risk_analysis", risk_analysis_mode="historical_windows",
                                historical_asset_returns_file=str(DATA / "historical/asset_returns.json"),
                                historical_inflation_file=str(DATA / "historical/inflation.json"))),
])
def test_cohorts_are_consistent_across_deterministic_monte_carlo_and_historical_windows(start_age_calls, mode,
                                                                                         overrides):
    core = run_pipeline(**cohort_execution_case(**overrides))["core"]
    paths = core["rmd_husband"].shape[0]

    # Determined once per run, outside the path and year loops, whatever the number of paths.
    assert start_age_calls == [(2030, 71), (2030, 70)]
    if mode != "deterministic":
        assert paths >= 2
    assert np.all(core["year"][:, 2] == 2032) and np.all(core["year"][:, 5] == 2035)
    # You: no RMD before 73 (index 2), then a positive RMD every year while pre-tax assets remain.
    assert np.all(core["rmd_husband"][:, :2] == 0.0)
    assert np.all(core["rmd_husband"][:, 2:] > 0.0)
    # Spouse: no RMD at 70-74 (indexes 0-4), including ages 73 and 74, then positive from 75.
    assert np.all(core["rmd_wife"][:, :5] == 0.0)
    assert np.all(core["rmd_wife"][:, 5:] > 0.0)
