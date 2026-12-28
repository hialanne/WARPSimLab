"""Hand-calculated dollars for required distributions above the scheduled Withdrawal Mode amount.

Approved 4.7.0 policy: the schedule is the gross portfolio amount intended for household use, and RMDs and QCDs count
toward it. Cash RMDs beyond the rest of the schedule return to their owners' taxable accounts once taxes, Medicare and
IRMAA are paid. They keep that account's allocation (an empty account receives cash), precede rebalancing, stay taxable
and are not household spending.

At age 75 the uniform lifetime divisor is 24.6, so an IRA of 24.6 times an amount requires exactly that amount.
"""

import numpy as np
import pytest

from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
from src.warpsimlab.sim.engines.statsCollector import compute_depletion_statistics
from src.warpsimlab.sim.simulation import run_pipeline
from tests.architectural_helpers import make_market_period_selection, make_person, make_portfolio, make_simulation


DIVISOR_75 = 24.6
# IRS Publication 590-B Uniform Lifetime Table, ages 75 through 95.
DIVISORS = dict(zip(range(75, 96), (24.6, 23.7, 22.9, 22.0, 21.1, 20.2, 19.4, 18.5, 17.7, 16.8, 16.0, 15.2, 14.4, 13.7, 12.9,
                                    12.2, 11.5, 10.8, 10.1, 9.5, 8.9)))
IN_RATE = .029
IN_EXEMPTION = 1_000


def _money(value):
    return pytest.approx(value, rel=0, abs=1e-6)


def _flow(kind, amount):
    return [dict(name="Annual flow", owner="husband", type=kind, enabled=True, amount=amount, start_age=1, end_age=120, inflation_adjustment_pct=0)]


def _charity(amount):
    settings = make_simulation().qcd_settings
    settings["husband"].update(enabled=True, amount=amount)
    return settings


@pytest.fixture
def run_retired(run_financial_case):
    """Run a household that turns 75 in year 1. Its budget would be spent, and reported, only in Expense Mode."""
    def run(*, rmd=60_000, scheduled=40_000, costs=0, husband=None, wife=None, h_assets=None, w_assets=None, **settings):
        people = dict(husband=dict(age=74, retire_age=60, medicare_annual_cost=costs), wife=dict(age=74, retire_age=60))
        people["husband"].update(husband or {})
        people["wife"].update(wife or {})
        holdings = dict(dict(bond_pre=rmd * DIVISOR_75), **(h_assets or {}))
        strategy = dict(retirement_withdraw_mode="Fixed Dollar Amount", retirement_withdraw_dollars=scheduled, include_rmd=True)
        result = run_financial_case(**people, h_assets=holdings, w_assets=w_assets, expenses=[dict(start_year=2027, cost=123_456)],
                                    always_use_expense_mode=False, **dict(strategy, **settings))
        assert np.all(result["expense_amt"] == 0)
        for name in ("scheduled_withdrawal", "reinvested_rmd"):
            assert result[name][0, 0] == 0
        return result

    return run


def _assert_year(result, *, scheduled, reinvested, spending, gap=0, year=1):
    assert result["scheduled_withdrawal"][0, year] == _money(scheduled)
    assert result["reinvested_rmd"][0, year] == _money(reinvested)
    assert result["net_profit"][0, year] == _money(spending)
    assert result["funding_gap"][0, year] == _money(gap)


# Group 1: the approved single-household table and its interactions with other cash flows.

@pytest.mark.parametrize("rmd, scheduled, costs, reinvested, spending", [
    (60_000, 40_000, 0, 20_000, 40_000),
    (60_000, 40_000, 10_000, 20_000, 30_000),
    (60_000, 40_000, 45_000, 15_000, 0),
    (60_000, 40_000, 60_000, 0, 0),
    (60_000, 0, 0, 60_000, 0),
    (40_000, 40_000, 0, 0, 40_000),
    (20_000, 40_000, 0, 0, 40_000),
    # Obligations above the distribution are drawn from the portfolio.
    (60_000, 40_000, 70_000, 0, 0),
])
def test_excess_distribution_is_reinvested_after_mandatory_costs(run_retired, rmd, scheduled, costs, reinvested, spending):
    result = run_retired(rmd=rmd, scheduled=scheduled, costs=costs)
    opening = rmd * DIVISOR_75
    assert result["taxable_rmd_husband"][0, 1] == _money(rmd)
    _assert_year(result, scheduled=scheduled, reinvested=reinvested, spending=spending)
    # Only spending and mandatory costs leave the household.
    assert result["total_assets"][0, 1] == _money(opening - spending - costs)
    assert result["pre_tax_assets"][0, 1] == _money(opening - max(rmd, scheduled, costs))
    # The empty taxable account receives cash.
    assert result["post_tax_cash"][0, 1] == _money(reinvested)
    assert result["post_tax_assets"][0, 1] == _money(reinvested)
    assert result["magi"][0, 1] == _money(max(rmd, scheduled, costs))


def test_strategy_off_schedules_nothing_and_reinvests_the_whole_distribution(run_retired):
    result = run_retired(retirement_withdraw_mode="Off")
    _assert_year(result, scheduled=0, reinvested=60_000, spending=0)
    assert result["total_assets"][0, 1] == _money(60_000 * DIVISOR_75)


@pytest.mark.parametrize("pension, costs, reinvested, spending", [
    (30_000, 0, 20_000, 70_000), (30_000, 45_000, 20_000, 25_000), (30_000, 75_000, 15_000, 0), (30_000, 95_000, 0, 0)])
def test_external_income_pays_costs_and_is_never_reinvested(run_retired, pension, costs, reinvested, spending):
    result = run_retired(costs=costs, husband=dict(pension=pension, pension_age=70))
    _assert_year(result, scheduled=40_000, reinvested=reinvested, spending=spending)
    assert result["total_assets"][0, 1] == _money(60_000 * DIVISOR_75 + pension - costs - spending)


@pytest.mark.parametrize("charity, costs, cash, reinvested, spending", [
    # Charity uses 15,000 of the schedule, so 25,000 of the 45,000 cash distribution is for the household.
    (15_000, 0, 45_000, 20_000, 25_000),
    (15_000, 30_000, 45_000, 15_000, 0),
    # Charity above the schedule leaves the whole cash distribution to reinvest.
    (50_000, 0, 10_000, 10_000, 0),
    (60_000, 0, 0, 0, 0),
    (80_000, 0, 0, 0, 0),
])
def test_charity_counts_toward_the_schedule_but_provides_no_cash(run_retired, charity, costs, cash, reinvested, spending):
    result = run_retired(costs=costs, qcd_settings=_charity(charity))
    assert result["qcd_husband"][0, 1] == _money(charity)
    assert result["taxable_rmd_husband"][0, 1] == _money(cash)
    _assert_year(result, scheduled=40_000, reinvested=reinvested, spending=spending)
    assert result["magi"][0, 1] == _money(cash)
    assert result["total_assets"][0, 1] == _money(60_000 * DIVISOR_75 - charity - costs - spending)


@pytest.mark.parametrize("costs, reinvested, spending", [(0, 20_000, 40_000), (45_000, 15_000, 0)])
def test_roth_contribution_keeps_its_own_withdrawal_beside_the_excess(run_retired, costs, reinvested, spending):
    # Unchanged policy: the 6,000 contribution is drawn in addition to the schedule, not taken from the excess.
    result = run_retired(costs=costs, roth_flows=_flow("roth_ira_contribution", 6_000))
    _assert_year(result, scheduled=40_000, reinvested=reinvested, spending=spending)
    assert result["roth_assets"][0, 1] == _money(6_000)
    assert result["pre_tax_assets"][0, 1] == _money(60_000 * DIVISOR_75 - 66_000)
    assert result["post_tax_assets"][0, 1] == _money(reinvested)


@pytest.mark.parametrize("conversion, costs, drawn, reinvested, spending", [
    # Indiana taxes the distribution and the conversion at 2.9% above 1,000. The first tax is 1,711.
    (0, 0, 0, 20_000, 40_000 - 59_000 * IN_RATE),
    # Converting the other 1,416,000 raises the tax to 42,775, which leaves only 17,225 of the distribution.
    (1_416_000, 0, 0, 60_000 - 1_475_000 * IN_RATE, 0),
    # Another 30,000 of Medicare takes the whole distribution and 12,775 from the converted Roth savings.
    (1_416_000, 30_000, 1_475_000 * IN_RATE - 30_000, 0, 0),
])
def test_taxes_are_paid_from_the_distribution_before_any_is_reinvested(run_retired, conversion, costs, drawn, reinvested, spending):
    result = run_retired(costs=costs, roth_flows=_flow("roth_conversion", conversion), calculate_state_taxes=True, state_of_residence="IN")
    tax = (60_000 + conversion - IN_EXEMPTION) * IN_RATE
    assert result["taxes"][0, 1] == _money(tax)
    _assert_year(result, scheduled=40_000, reinvested=reinvested, spending=spending)
    assert result["roth_assets"][0, 1] == _money(conversion - drawn)
    assert result["total_assets"][0, 1] == _money(60_000 * DIVISOR_75 - tax - costs - spending)


# Group 2: ownership and allocation. Distinct holdings identify each owner's deposit in the household totals.

@pytest.mark.parametrize("costs, reinvested, spending", [(0, 20_000, 40_000), (45_000, 15_000, 0)])
def test_couple_excess_returns_to_each_owner_in_proportion_to_their_cash_distribution(run_retired, costs, reinvested, spending):
    # You receive 45,000 and hold only stock; the Spouse receives 15,000 and holds only bonds.
    result = run_retired(rmd=45_000, costs=costs, second_person_enabled=True, h_assets=dict(equity_post=100_000),
                         w_assets=dict(bond_pre=15_000 * DIVISOR_75, bond_post=100_000))
    assert (result["taxable_rmd_husband"][0, 1], result["taxable_rmd_wife"][0, 1]) == (_money(45_000), _money(15_000))
    _assert_year(result, scheduled=40_000, reinvested=reinvested, spending=spending)
    assert result["post_tax_equity"][0, 1] == _money(100_000 + reinvested * .75)
    assert result["post_tax_bonds"][0, 1] == _money(100_000 + reinvested * .25)
    assert result["post_tax_cash"][0, 1] == _money(0)


@pytest.mark.parametrize("owner", ["husband", "wife"])
def test_only_the_spouse_who_took_the_distribution_receives_the_excess(run_retired, owner):
    ira = dict(bond_pre=60_000 * DIVISOR_75)
    holdings = dict(husband=dict(bond_pre=0, equity_post=100_000), wife=dict(bond_post=100_000))
    holdings[owner].update(ira)
    result = run_retired(second_person_enabled=True, h_assets=holdings["husband"], w_assets=holdings["wife"])
    _assert_year(result, scheduled=40_000, reinvested=20_000, spending=40_000)
    expected = dict(husband=(120_000, 100_000), wife=(100_000, 120_000))[owner]
    assert (result["post_tax_equity"][0, 1], result["post_tax_bonds"][0, 1]) == (_money(expected[0]), _money(expected[1]))
    assert result["post_tax_cash"][0, 1] == _money(0)


def test_charity_changes_each_owners_share_of_the_excess(run_retired):
    # Your charity leaves you 25,000 of 45,000; the Spouse still receives 15,000. Of the 40,000 schedule, 20,000 remains.
    result = run_retired(rmd=45_000, second_person_enabled=True, qcd_settings=_charity(20_000), h_assets=dict(equity_post=100_000),
                         w_assets=dict(bond_pre=15_000 * DIVISOR_75, bond_post=100_000))
    _assert_year(result, scheduled=40_000, reinvested=20_000, spending=20_000)
    assert result["post_tax_equity"][0, 1] == _money(100_000 + 20_000 * 25 / 40)
    assert result["post_tax_bonds"][0, 1] == _money(100_000 + 20_000 * 15 / 40)


def test_deposit_keeps_a_populated_allocation_while_the_spouses_empty_account_receives_cash(run_retired):
    result = run_retired(rmd=45_000, second_person_enabled=True, h_assets=dict(equity_post=60_000, bond_post=30_000, cash_post=10_000),
                         w_assets=dict(bond_pre=15_000 * DIVISOR_75))
    actual = [result[name][0, 1] for name in ("post_tax_equity", "post_tax_bonds", "post_tax_cash")]
    assert actual == _money([60_000 + 9_000, 30_000 + 4_500, 10_000 + 1_500 + 5_000])


@pytest.mark.parametrize("rebalance", [True, False])
def test_reinvestment_precedes_annual_rebalancing(run_retired, rebalance):
    result = run_retired(sim_initial_allocation_mode="custom", custom_stock=.6, custom_bonds=.3, custom_cash=.1, rebalance_every_year=rebalance)
    actual = [result[name][0, 1] for name in ("post_tax_equity", "post_tax_bonds", "post_tax_cash")]
    if rebalance:
        assert actual == _money([12_000, 6_000, 2_000])
    else:
        assert actual == _money([0, 0, 20_000])


# Group 3: multiyear results.

def test_reinvested_distributions_earn_later_returns(run_retired):
    result = run_retired(rmd=0, scheduled=20_000, h_assets=dict(bond_pre=1_000_000), years_to_simulate=10,
                         market_period_selection=make_market_period_selection(equities=5.0, bonds=5.0, cash=5.0))
    ira, taxable, deposits = [1_000_000.0], [0.0], [0.0]
    for age in range(75, 85):
        distribution = ira[-1] / DIVISORS[age]
        deposits.append(distribution - 20_000)
        ira.append(ira[-1] * 1.05 - distribution)
        taxable.append(taxable[-1] * 1.05 + deposits[-1])
    assert result["pre_tax_assets"][0] == _money(ira)
    assert result["post_tax_assets"][0] == _money(taxable)
    assert result["reinvested_rmd"][0] == _money(deposits)
    assert result["net_profit"][0, 1:] == _money([20_000] * 10)


def test_million_dollar_ira_at_80_keeps_700_000_after_fifteen_years_as_in_expense_mode(run_financial_case):
    case = dict(husband=dict(age=80, retire_age=60), h_assets=dict(bond_pre=1_000_000), expenses=[dict(start_year=2027, cost=20_000)],
                years_to_simulate=15, include_rmd=True)
    withdrawals = run_financial_case(**case, always_use_expense_mode=False, retirement_withdraw_mode="Fixed Dollar Amount",
                                     retirement_withdraw_dollars=20_000)
    expenses = run_financial_case(**case, always_use_expense_mode=True)
    ira, distributions = [1_000_000.0], [0.0]
    for age in range(81, 96):
        distributions.append(ira[-1] / DIVISORS[age])
        ira.append(ira[-1] - distributions[-1])
    # Every distribution exceeds the 20,000 schedule.
    assert min(distributions[1:]) > 20_000
    totals = [1_000_000 - 20_000 * year for year in range(16)]
    assert totals[-1] == 700_000
    for result in (withdrawals, expenses):
        assert result["total_assets"][0] == _money(totals)
        assert result["pre_tax_assets"][0] == _money(ira)
        assert result["post_tax_assets"][0] == _money([total - balance for total, balance in zip(totals, ira)])
        assert result["taxable_rmd_husband"][0] == _money(distributions)
        assert np.all(result["funding_gap"] == 0)
    assert withdrawals["net_profit"][0] == _money([0] + [20_000] * 15)
    assert withdrawals["scheduled_withdrawal"][0] == _money([0] + [20_000] * 15)
    assert withdrawals["reinvested_rmd"][0] == _money([0] + [amount - 20_000 for amount in distributions[1:]])
    # Expense Mode also saves the excess, but reports neither Withdrawal Mode variable.
    assert np.all(expenses["scheduled_withdrawal"] == 0) and np.all(expenses["reinvested_rmd"] == 0)


@pytest.mark.parametrize("inflation_mode", ["nominal", "real"])
@pytest.mark.parametrize("strategy, amount, indexed", [
    ("Percentage", 38_000, False), ("Percentage + Inflation", 38_000, True), ("Fixed Dollar Amount", 38_000, False),
    ("Fixed Dollar Amount + Inflation", 38_000, True)])
def test_every_strategy_reports_its_schedule_and_excess_in_nominal_and_real_dollars(run_retired, strategy, amount, indexed, inflation_mode):
    # 3.8% of 1,000,000 is 38,000. The distribution is recalculated from the IRA each year.
    result = run_retired(rmd=0, scheduled=amount, h_assets=dict(cash_pre=1_000_000), years_to_simulate=6, retirement_withdraw_mode=strategy,
                         retirement_withdraw_pct=3.8, market_period_selection=make_market_period_selection(inflation=3.0), inflation_mode=inflation_mode)
    ira = 1_000_000.0
    taxable = 0.0
    reinvesting = []
    for year in range(1, 7):
        price = 1.03 ** year
        schedule = amount
        if indexed:
            schedule *= price
        distribution = ira / DIVISORS[74 + year]
        excess = max(distribution - schedule, 0)
        taxable += excess
        # A schedule above the distribution draws on taxable savings first.
        from_savings = min(max(schedule - distribution, 0), taxable)
        taxable -= from_savings
        ira -= max(distribution, schedule - from_savings)
        dollars = 1.0
        if inflation_mode == "real":
            dollars = price
        _assert_year(result, scheduled=schedule / dollars, reinvested=excess / dollars, spending=schedule / dollars, year=year)
        assert result["post_tax_assets"][0, year] == _money(taxable / dollars)
        assert result["pre_tax_assets"][0, year] == _money(ira / dollars)
        reinvesting.append(excess > 0)
    # Indexing eventually lifts the schedule above the distribution.
    assert reinvesting[0]
    assert all(reinvesting) != indexed


def test_reinvested_savings_fund_the_schedule_until_exact_exhaustion(run_retired):
    # Zero returns: 200,000 pays 8,000 for exactly 25 years, whatever the distributions are.
    result = run_retired(rmd=0, scheduled=8_000, husband=dict(age=80), h_assets=dict(bond_pre=200_000), years_to_simulate=27)
    assert result["total_assets"][0] == _money([max(200_000 - 8_000 * year, 0) for year in range(28)])
    assert result["net_profit"][0] == _money([0] + [8_000] * 25 + [0] * 2)
    assert result["funding_gap"][0] == _money([0] * 26 + [8_000] * 2)
    assert np.all(result["scheduled_withdrawal"][0, 1:] == 8_000)
    assert np.all(result["reinvested_rmd"][0, 26:] == 0)


def test_insufficient_assets_reinvest_nothing_and_report_the_unfunded_schedule(run_retired):
    result = run_retired(rmd=1_000)
    _assert_year(result, scheduled=40_000, reinvested=0, spending=24_600, gap=15_400)
    assert result["total_assets"][0, 1] == 0
    assert compute_depletion_statistics(result["total_assets"], result["year"][0])["earliest_depletion_year"] == 2027


def test_survivor_receives_the_excess_of_the_inherited_ira(run_retired):
    # You die at 76 in year 2. The Spouse, also 76, owns every account and takes the whole distribution.
    result = run_retired(rmd=30_000, scheduled=40_000, second_person_enabled=True, years_to_simulate=2, husband=dict(modeled_death_age=76),
                         h_assets=dict(equity_post=50_000), w_assets=dict(bond_pre=30_000 * DIVISOR_75, bond_post=50_000))
    distribution = (60_000 * DIVISOR_75 - 60_000) / 23.7
    assert result["husband_alive"][0].tolist() == [True, True, False]
    assert result["reinvested_rmd"][0] == _money([0, 20_000, distribution - 40_000])
    assert result["net_profit"][0] == _money([0, 40_000, 40_000])
    # The survivor holds equal stock and bonds, 60,000 each, and the deposit keeps that allocation.
    for name in ("post_tax_equity", "post_tax_bonds"):
        assert result[name][0] == _money([50_000, 60_000, 60_000 + (distribution - 40_000) / 2])


# Group 4: reporting, paths and repeated runs.

def test_expense_years_report_zero_until_the_household_retires(run_financial_case):
    result = run_financial_case(husband=dict(age=74, retire_age=77), h_assets=dict(bond_pre=1_000_000), include_rmd=True, years_to_simulate=5,
                                expenses=[dict(start_year=2027, cost=10_000)], always_use_expense_mode=False,
                                retirement_withdraw_mode="Fixed Dollar Amount", retirement_withdraw_dollars=10_000)
    assert result["scheduled_withdrawal"][0] == _money([0, 0, 0, 10_000, 10_000, 10_000])
    assert np.all(result["reinvested_rmd"][0, :3] == 0) and np.all(result["reinvested_rmd"][0, 3:] > 10_000)
    # Both modes save the excess, so the household only ever spends 10,000 a year.
    assert result["total_assets"][0] == _money([1_000_000 - 10_000 * year for year in range(6)])


def _run_couple(scheduled, **settings):
    config = make_simulation(second_person_enabled=True, include_rmd=True, years_to_simulate=6, always_use_expense_mode=False,
                             retirement_withdraw_mode="Fixed Dollar Amount", retirement_withdraw_dollars=scheduled,
                             market_period_selection=make_market_period_selection(equities=7.0, bonds=3.0, standard_deviations={"equities": 15.0, "bonds": 5.0}),
                             **settings)
    people = [make_person(age=76, retire_age=60), make_person(age=74, retire_age=60)]
    portfolios = [make_portfolio(equity_pre=900_000, equity_post=50_000), make_portfolio(bond_pre=400_000)]
    return run_pipeline(*portfolios, *people, DynamicExpenses(), config, build_plot_data=False)


def test_summary_reports_both_variables():
    result = _run_couple(30_000)
    for name in ("scheduled_withdrawal", "reinvested_rmd"):
        np.testing.assert_array_equal(result["summary_results"][name], result["core"][name][0])
        assert np.all(result["summary_results"][name][1:] > 0)


def test_monte_carlo_paths_and_repeated_scenarios_keep_independent_values():
    paths = dict(results_mode="risk_analysis", risk_analysis_mode="monte_carlo")
    first = _run_couple(30_000, num_sims=5, **paths)["core"]
    _run_couple(5_000, num_sims=5, **paths)
    shorter = _run_couple(30_000, num_sims=2, **paths)["core"]
    distributed = first["taxable_rmd_husband"] + first["taxable_rmd_wife"]
    assert np.all(first["scheduled_withdrawal"][:, 1:] == 30_000)
    np.testing.assert_allclose(first["reinvested_rmd"][:, 1:], np.maximum(distributed[:, 1:] - 30_000, 0), rtol=0, atol=1e-6)
    assert len(np.unique(first["reinvested_rmd"][:, 2])) == 5
    for name in ("scheduled_withdrawal", "reinvested_rmd", "total_assets"):
        np.testing.assert_array_equal(shorter[name], first[name][:2])
