"""CF-01 tax funding closure through the real pipeline, with independent 2027 Single dollar oracles.

2027 Single at 0% inflation for a filer age 65 or older: deduction 16,600 + 2,100 = 18,700; ordinary bands 10% to
12,800, 12% to 52,025, 22% to 109,125 and 24% to 208,325 of taxable income. In ordinary-income terms
T(o) = 0.10 * (o - 18,700) from 18,700 to 31,500, 1,280 + 0.12 * (o - 31,500) from 31,500 to 70,725 and
5,987 + 0.22 * (o - 70,725) from 70,725 to 127,825. Within one band the closure's constant marginal rate is solved
exactly; a closure that crosses a band stops within the $1.00 tolerance.
"""

import numpy as np
import pytest

from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
from src.warpsimlab.sim.engines import monteCarloEngine
from src.warpsimlab.sim.simulation import run_pipeline
from tests.architectural_helpers import (
    assert_tree_equal, make_execution_case, make_market_period_selection, make_person, make_portfolio, make_simulation,
)
from tests.numerical_reference_scenarios import DATA


TOL = 1.0
RETIREE = dict(age=65, retire_age=65)


def single_tax(ordinary):
    """2027 Single federal tax for one filer age 65 or older, valid from 18,700 to 127,825 of ordinary income."""
    if ordinary <= 31_500.0:
        return 0.10 * (ordinary - 18_700.0)
    if ordinary <= 70_725.0:
        return 1_280.0 + 0.12 * (ordinary - 31_500.0)
    return 5_987.0 + 0.22 * (ordinary - 70_725.0)


def conversion(amount, start_age=66, end_age=66):
    return [dict(name="Conversion", owner="husband", enabled=True, type="roth_conversion", amount=amount,
                 start_age=start_age, end_age=end_age, inflation_adjustment_pct=0)]


def withdrawal_mode(**settings):
    values = dict(always_use_expense_mode=False, retirement_withdraw_mode="Fixed Dollar Amount",
                  retirement_withdraw_dollars=1_000.0, sim_initial_allocation_mode="dont-rebalance")
    values.update(settings)
    return values


def assert_tax_reporting_identities(core, expense_mode=True):
    """Every path and year: the funded and unfunded parts partition the delta, and nothing is counted twice."""
    delta = core["final_tax_delta"]
    deducted = core["final_tax_delta_deducted"]
    uncovered = core["final_tax_delta_uncovered"]
    assert np.all(deducted >= 0.0) and np.all(uncovered >= 0.0)
    np.testing.assert_allclose(deducted + uncovered, delta, rtol=0, atol=1e-9)
    if expense_mode:
        np.testing.assert_allclose(core["funding_gap"], core["uncovered_expense"] + uncovered, rtol=0, atol=1e-9)
    else:
        assert np.all(core["funding_gap"] >= core["uncovered_expense"] + uncovered - 1e-9)
    # Unpaid tax is a genuine shortfall only: every financial asset was exhausted that year.
    exhausted = uncovered > 0.0
    for key in ("post_tax_assets", "pre_tax_assets", "roth_assets", "hsa_assets"):
        assert np.all(core[key][exhausted] == 0.0), key


@pytest.mark.parametrize("post,expense,emergency,tax", [
    # 0 post-tax: W = 50,000 + T(W) in the 12% band gives W = 47,500 / 0.88.
    (0.0, 50_000.0, 47_500.0 / 0.88, 47_500.0 / 0.88 - 50_000.0),
    # 10,000 post-tax first: P = 40,000 + T(P) in the 12% band gives P = 37,500 / 0.88.
    (10_000.0, 50_000.0, 37_500.0 / 0.88, 37_500.0 / 0.88 - 40_000.0),
], ids=["pre-tax-only", "post-tax-first"])
def test_expense_mode_single_funds_tax_on_tax_from_pre_tax(run_financial_case, diagnostic_home, post, expense, emergency, tax):
    result = run_financial_case(
        husband=RETIREE, h_assets=dict(cash_post=post, cash_pre=1_000_000.0), calculate_income_taxes=True,
        expenses=[dict(start_year=2027, cost=expense)])
    assert single_tax(emergency) == pytest.approx(tax, rel=0, abs=1e-9)
    assert result["emergency_pre_tax_used"][0, 1] == pytest.approx(emergency, rel=0, abs=1e-6)
    assert result["taxes"][0, 1] == pytest.approx(tax, rel=0, abs=1e-6)
    assert result["final_tax_delta"][0, 1] == pytest.approx(tax, rel=0, abs=1e-6)
    assert result["final_tax_delta_deducted"][0, 1] == pytest.approx(tax, rel=0, abs=1e-6)
    assert result["final_tax_delta_uncovered"][0, 1] == 0.0
    assert result["funding_gap"][0, 1] == 0.0
    assert result["uncovered_expense"][0, 1] == 0.0
    assert result["cash_flow_shortfall"][0, 1] == pytest.approx(expense + tax, rel=0, abs=1e-6)
    assert result["magi"][0, 1] == pytest.approx(emergency, rel=0, abs=1e-6)
    assert result["post_tax_assets"][0, 1] == pytest.approx(0.0, rel=0, abs=1e-6)
    assert result["total_assets"][0, 1] == pytest.approx(post + 1_000_000.0 - expense - tax, rel=0, abs=1e-6)


def test_expense_mode_closure_crossing_a_tax_bracket_closes_within_tolerance(run_financial_case, diagnostic_home):
    # The 68,000 draw sits in the 12% band; its closure crosses into 22%. Exact W = 58,427.5 / 0.78.
    result = run_financial_case(
        husband=RETIREE, h_assets=dict(cash_pre=1_000_000.0), calculate_income_taxes=True,
        expenses=[dict(start_year=2027, cost=68_000.0)])
    emergency = result["emergency_pre_tax_used"][0, 1]
    assert emergency == pytest.approx(58_427.5 / 0.78, rel=0, abs=TOL / 0.78)
    assert emergency > 70_725.0
    # Tax is always reported on the actual withdrawal.
    assert result["taxes"][0, 1] == pytest.approx(single_tax(emergency), rel=0, abs=1e-6)
    assert result["final_tax_delta_uncovered"][0, 1] == 0.0
    assert result["funding_gap"][0, 1] == 0.0
    # The ledger closes within the convergence tolerance (see suspected issue D2 in the CF-01 report).
    ledger_error = result["total_assets"][0, 1] - (1_000_000.0 - 68_000.0 - result["taxes"][0, 1])
    assert abs(ledger_error) <= TOL


def test_expense_mode_insufficient_assets_report_unpaid_tax_once(run_financial_case, diagnostic_home):
    # 52,000 of pre-tax: 50,000 pays spending; the remaining 2,000 pays part of the 3,740 tax on all 52,000.
    result = run_financial_case(
        husband=RETIREE, h_assets=dict(cash_pre=52_000.0), calculate_income_taxes=True,
        expenses=[dict(start_year=2027, cost=50_000.0)])
    tax = single_tax(52_000.0)
    assert tax == pytest.approx(3_740.0)
    assert result["emergency_pre_tax_used"][0, 1] == pytest.approx(52_000.0, rel=0, abs=1e-9)
    assert result["taxes"][0, 1] == pytest.approx(tax, rel=0, abs=1e-9)
    assert result["final_tax_delta"][0, 1] == pytest.approx(tax, rel=0, abs=1e-9)
    assert result["final_tax_delta_deducted"][0, 1] == pytest.approx(2_000.0, rel=0, abs=1e-9)
    assert result["final_tax_delta_uncovered"][0, 1] == pytest.approx(tax - 2_000.0, rel=0, abs=1e-9)
    assert result["uncovered_expense"][0, 1] == 0.0
    assert result["funding_gap"][0, 1] == pytest.approx(tax - 2_000.0, rel=0, abs=1e-9)
    assert result["cash_flow_shortfall"][0, 1] == pytest.approx(52_000.0, rel=0, abs=1e-9)
    assert result["total_assets"][0, 1] == 0.0


def test_expense_mode_depleted_portfolio_adds_whole_tax_to_uncovered_spending(run_financial_case, diagnostic_home):
    result = run_financial_case(
        husband=RETIREE, h_assets=dict(cash_pre=30_000.0), calculate_income_taxes=True,
        expenses=[dict(start_year=2027, cost=50_000.0)])
    tax = single_tax(30_000.0)
    assert result["uncovered_expense"][0, 1] == pytest.approx(20_000.0, rel=0, abs=1e-9)
    assert result["final_tax_delta"][0, 1] == pytest.approx(tax, rel=0, abs=1e-9)
    assert result["final_tax_delta_deducted"][0, 1] == 0.0
    assert result["final_tax_delta_uncovered"][0, 1] == pytest.approx(tax, rel=0, abs=1e-9)
    assert result["funding_gap"][0, 1] == pytest.approx(20_000.0 + tax, rel=0, abs=1e-9)
    assert result["cash_flow_shortfall"][0, 1] == pytest.approx(30_000.0, rel=0, abs=1e-9)


def test_expense_mode_married_household_funds_tax_from_both_unequal_pre_tax_accounts(run_financial_case, diagnostic_home):
    result = run_financial_case(
        husband=RETIREE, wife=RETIREE, h_assets=dict(cash_pre=300_000.0, equity_pre=60_000.0),
        w_assets=dict(cash_pre=40_000.0), second_person_enabled=True, tax_filing_status="Married filing jointly",
        calculate_income_taxes=True, calculate_state_taxes=True, state_of_residence="CO",
        expenses=[dict(start_year=2027, cost=150_000.0)])
    tax = result["taxes"][0, 1]
    emergency = result["emergency_pre_tax_used"][0, 1]
    assert tax > 0.0
    # No other income: the whole tax is the closure delta, and the extra pre-tax draw pays it.
    assert result["final_tax_delta"][0, 1] == pytest.approx(tax, rel=0, abs=1e-9)
    assert emergency - 150_000.0 == pytest.approx(tax, rel=0, abs=TOL)
    assert result["final_tax_delta_deducted"][0, 1] == pytest.approx(tax, rel=0, abs=1e-9)
    assert result["final_tax_delta_uncovered"][0, 1] == 0.0
    assert result["funding_gap"][0, 1] == 0.0
    assert result["magi"][0, 1] == pytest.approx(emergency, rel=0, abs=1e-9)
    # The household withdrawal ratio preserves the husband's equity/cash split.
    remaining = 400_000.0 - emergency
    assert result["pre_tax_assets"][0, 1] == pytest.approx(remaining, rel=0, abs=TOL)
    assert result["pre_tax_equity"][0, 1] == pytest.approx(60_000.0 * remaining / 400_000.0, rel=0, abs=1e-6)


def test_expense_mode_rmd_and_qcd_with_closure_keep_charity_out_of_magi(run_financial_case, diagnostic_home):
    settings = make_simulation().qcd_settings
    settings["husband"].update(enabled=True, amount=1_000.0)
    result = run_financial_case(
        husband=dict(age=74, retire_age=65), h_assets=dict(cash_pre=500_000.0), include_rmd=True, qcd_settings=settings,
        calculate_income_taxes=True, expenses=[dict(start_year=2027, cost=60_000.0)])
    rmd = result["rmd_husband"][0, 1]
    taxable_rmd = result["taxable_rmd_husband"][0, 1]
    emergency = result["emergency_pre_tax_used"][0, 1]
    assert rmd > 1_000.0 and result["qcd_husband"][0, 1] == pytest.approx(1_000.0)
    assert taxable_rmd == pytest.approx(rmd - 1_000.0)
    assert result["magi"][0, 1] == pytest.approx(taxable_rmd + emergency, rel=0, abs=1e-9)
    assert result["taxes"][0, 1] == pytest.approx(single_tax(taxable_rmd + emergency), rel=0, abs=1e-6)
    # Spendable RMD and the emergency draw pay the spending and every dollar of tax.
    assert taxable_rmd + emergency == pytest.approx(60_000.0 + result["taxes"][0, 1], rel=0, abs=TOL)
    assert result["final_tax_delta_uncovered"][0, 1] == 0.0
    assert result["funding_gap"][0, 1] == 0.0


def test_expense_mode_closure_raises_magi_used_by_the_two_year_irmaa_lookback(run_financial_case, diagnostic_home):
    result = run_financial_case(
        husband=RETIREE, h_assets=dict(cash_pre=1_000_000.0), calculate_income_taxes=True, irmaa_enabled=True,
        years_to_simulate=3, historical_magi=dict(two_years_prior=0, one_year_prior=0),
        expenses=[dict(start_year=2027, end_year=2027, cost=100_000.0)])
    # 100,000 + T(W) = W in the 22% band: W = 90,427.5 / 0.78 = 115,932.69. The closure lifts MAGI over the 112,000
    # tier 1 threshold.
    assert result["magi"][0, 1] == pytest.approx(90_427.5 / 0.78, rel=0, abs=1e-6)
    assert result["irmaa_lookback_magi"][0, 3] == pytest.approx(90_427.5 / 0.78, rel=0, abs=1e-6)
    assert result["irmaa_level"][0, 3] == 1
    assert result["irmaa"][0, 3] == pytest.approx(12 * (209.40 * 0.4 + 15.40), rel=0, abs=1e-6)


def test_withdrawal_mode_single_funds_conversion_tax_from_pre_tax(run_financial_case, diagnostic_home):
    # 50,000 conversion plus the 1,000 withdrawal leave a 3,620 tax against 1,000 cash; W = 2,620 / 0.88.
    result = run_financial_case(
        husband=RETIREE, h_assets=dict(cash_pre=1_000_000.0), calculate_income_taxes=True,
        roth_flows=conversion(50_000.0), **withdrawal_mode())
    closure = 2_620.0 / 0.88
    tax = single_tax(51_000.0 + closure)
    assert closure == pytest.approx(tax - 1_000.0)
    assert result["breakdown_by_class"]["tax_funding_withdrawal"][0, 1] == pytest.approx(closure, rel=0, abs=1e-6)
    assert result["taxes"][0, 1] == pytest.approx(tax, rel=0, abs=1e-6)
    assert result["final_tax_delta"][0, 1] == pytest.approx(tax - single_tax(51_000.0), rel=0, abs=1e-6)
    assert result["final_tax_delta_deducted"][0, 1] == pytest.approx(tax - single_tax(51_000.0), rel=0, abs=1e-6)
    assert result["final_tax_delta_uncovered"][0, 1] == 0.0
    assert result["funding_gap"][0, 1] == 0.0
    assert result["magi"][0, 1] == pytest.approx(51_000.0 + closure, rel=0, abs=1e-6)
    assert result["roth_assets"][0, 1] == pytest.approx(50_000.0, rel=0, abs=1e-9)
    assert result["pre_tax_assets"][0, 1] == pytest.approx(1_000_000.0 - 51_000.0 - closure, rel=0, abs=1e-6)
    assert result["total_assets"][0, 1] == pytest.approx(1_000_000.0 - tax, rel=0, abs=1e-6)


def test_withdrawal_mode_funds_conversion_tax_from_the_converted_roth_when_pre_tax_is_gone(run_financial_case, diagnostic_home):
    # 51,000 of pre-tax: 50,000 converts and 1,000 is withdrawn. The 2,620 unpaid tax comes tax free from the Roth.
    result = run_financial_case(
        husband=RETIREE, h_assets=dict(cash_pre=51_000.0), calculate_income_taxes=True,
        roth_flows=conversion(50_000.0), **withdrawal_mode())
    tax = single_tax(51_000.0)
    assert result["roth_conversions"][0, 1] == pytest.approx(50_000.0)
    assert result["taxes"][0, 1] == pytest.approx(tax, rel=0, abs=1e-9)
    assert result["roth_withdrawals"][0, 1] == pytest.approx(tax - 1_000.0, rel=0, abs=1e-9)
    assert result["breakdown_by_class"]["tax_funding_withdrawal"][0, 1] == pytest.approx(tax - 1_000.0, rel=0, abs=1e-9)
    assert result["final_tax_delta"][0, 1] == 0.0
    assert result["funding_gap"][0, 1] == 0.0
    assert result["roth_assets"][0, 1] == pytest.approx(51_000.0 - tax, rel=0, abs=1e-9)


def test_withdrawal_mode_conversion_tax_crossing_brackets_is_funded(run_financial_case, diagnostic_home):
    # A 200,000 conversion's closure crosses the 32% / 35% boundary; the solver stops with residual about +0.75.
    result = run_financial_case(
        husband=RETIREE, h_assets=dict(equity_pre=1_000_000.0), calculate_income_taxes=True,
        roth_flows=conversion(200_000.0), **withdrawal_mode())
    assert result["final_tax_delta_uncovered"][0, 1] == 0.0
    assert result["funding_gap"][0, 1] == 0.0


def test_expense_mode_roth_contribution_and_conversion_with_closure_conserve_assets(run_financial_case, diagnostic_home):
    # Working income funds a scheduled Roth IRA contribution; spending forces an emergency draw whose tax, and
    # the conversion's, the closure funds. Contributions stay in the portfolio, so only spending and tax leave it.
    flows = conversion(20_000.0, 41, 41) + [dict(name="IRA", owner="husband", enabled=True, type="roth_ira_contribution",
                                               amount=5_000.0, start_age=41, end_age=41, inflation_adjustment_pct=0)]
    result = run_financial_case(
        husband=dict(age=40, retire_age=65, income=60_000.0), h_assets=dict(cash_pre=200_000.0), calculate_income_taxes=True,
        roth_flows=flows, expenses=[dict(start_year=2027, cost=90_000.0)])
    tax = result["taxes"][0, 1]
    assert result["roth_ira_contributions"][0, 1] == pytest.approx(5_000.0)
    assert result["roth_conversions"][0, 1] == pytest.approx(20_000.0)
    assert result["roth_assets"][0, 1] == pytest.approx(25_000.0)
    assert result["final_tax_delta_deducted"][0, 1] > 0.0
    assert result["final_tax_delta_uncovered"][0, 1] == 0.0
    assert result["funding_gap"][0, 1] == 0.0
    assert result["total_assets"][0, 1] == pytest.approx(200_000.0 + 60_000.0 - 90_000.0 - tax, rel=0, abs=TOL)


def risk_case(mode, expense_mode, expense=None, conversion_amount=40_000.0):
    market = dict(equities=6.0, bonds=3.0, cash=2.0, inflation=2.5, standard_deviations={"equities": 15.0, "bonds": 5.0})
    if mode == "monte_carlo":
        options = dict(num_sims=6, results_mode="risk_analysis", risk_analysis_mode="monte_carlo")
    else:
        options = dict(num_sims=3, results_mode="risk_analysis", risk_analysis_mode="historical_windows",
                       historical_asset_returns_file=str(DATA / "historical/asset_returns.json"),
                       historical_inflation_file=str(DATA / "historical/inflation.json"))
    if expense_mode:
        case = make_execution_case(market_assumptions=market, always_use_expense_mode=True, **options)
        case["expenses"] = DynamicExpenses()
        case["expenses"].add_expense(2027, expense)
        return case
    config = make_simulation(years_to_simulate=8, calculate_income_taxes=True, calculate_state_taxes=True, state_of_residence="CO",
                             market_period_selection=make_market_period_selection(**market),
                             roth_flows=conversion(conversion_amount, 66, 73), **withdrawal_mode(), **options)
    return dict(husband_portfolio=make_portfolio(equity_pre=900_000.0, bond_pre=100_000.0), wife_portfolio=make_portfolio(),
                husband=make_person(**RETIREE), wife=make_person(), expenses=DynamicExpenses(), sim_config=config)


@pytest.mark.parametrize("mode", ["monte_carlo", "historical_windows"])
@pytest.mark.parametrize("expense", [160_000.0, 400_000.0], ids=["sufficient", "exhausting"])
def test_expense_mode_risk_analysis_paths_fund_or_report_every_incremental_tax(mode, expense, diagnostic_home):
    core = run_pipeline(**risk_case(mode, True, expense))["core"]
    assert np.any(core["final_tax_delta_deducted"] > 0.0)
    if expense == 400_000.0:
        assert np.any(core["final_tax_delta_uncovered"] > 0.0)
    else:
        assert np.all(core["final_tax_delta_uncovered"] == 0.0)
    assert_tax_reporting_identities(core)


@pytest.mark.parametrize("mode", ["monte_carlo", "historical_windows"])
def test_withdrawal_mode_risk_analysis_paths_fund_conversion_taxes(mode, diagnostic_home):
    # Conversion plus the withdrawal stay inside the 12% band (and CO's flat rate) on every path, so each
    # closure has a constant marginal rate.
    core = run_pipeline(**risk_case(mode, False))["core"]
    funding = core["breakdown_by_class"]["tax_funding_withdrawal"]
    for path in range(funding.shape[0]):
        assert np.any(funding[path] > 0.0), path
    assert np.all(core["final_tax_delta_deducted"][funding > 0.0] > 0.0)
    assert np.all(core["final_tax_delta_uncovered"] == 0.0)
    assert np.all(core["funding_gap"] == 0.0)
    assert_tax_reporting_identities(core, expense_mode=False)


def test_withdrawal_mode_historical_windows_with_bracket_crossing_conversions_complete(diagnostic_home):
    # 100,000 annual conversions put some closures across a bracket boundary under historical inflation.
    core = run_pipeline(**risk_case("historical_windows", False, conversion_amount=100_000.0))["core"]
    assert np.all(core["final_tax_delta_uncovered"] == 0.0)


@pytest.mark.parametrize("expense_mode", [True, False], ids=["expense", "withdrawal"])
def test_seeded_monte_carlo_closure_results_are_reproducible(monkeypatch, expense_mode, diagnostic_home):
    monkeypatch.setattr(monteCarloEngine, "MONTE_CARLO_SEED", 4201)
    first = run_pipeline(**risk_case("monte_carlo", expense_mode, 400_000.0))["core"]
    second = run_pipeline(**risk_case("monte_carlo", expense_mode, 400_000.0))["core"]
    assert_tree_equal(second, first)
