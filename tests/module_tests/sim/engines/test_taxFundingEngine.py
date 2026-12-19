"""Tax funding solver (CF-01) tested against controlled incremental-tax functions.

The solver calls taxEngine.calculate_total_income_tax_split directly. The solve fixture replaces it with a controlled
function of the trial taxable withdrawal, which returns the tax engine tuple (federal ordinary, federal qualified
dividend, state, total, marginal rate); the solver uses only the total. Balances are household post-tax, pre-tax,
Roth, HSA and real estate in withdrawal order. Pre-tax and HSA withdrawals are taxable; the other classes are not.
"""

import math
from types import SimpleNamespace

import pytest

from src.warpsimlab.sim.engines import taxEngine, taxFundingEngine as tfe
from src.warpsimlab.sim.simulationObject import RunContext
from tests.module_tests.sim.engines.tax_test_helpers import init_year, make_config


INITIAL = (0.0, 0.0, 0.0, 0.0, 0.0)
TOL = tfe.TAX_FUNDING_TOLERANCE


def tax_result(total):
    return (total, 0.0, 0.0, total, 0.0)


def linear_tax(rate, calls=None):
    def evaluate(taxable):
        if calls is not None:
            calls.append(taxable)
        return tax_result(rate * taxable)
    return evaluate


def two_bracket_tax(taxable):
    # 10% on the first 10,000 of additional taxable income and 40% above it.
    return tax_result(0.1 * min(taxable, 10_000.0) + 0.4 * max(taxable - 10_000.0, 0.0))


def assert_closed(result, shortfall, initial_tax=0.0):
    # The returned residual is the solver's own closure identity, accepted only within the tolerance.
    assert result.residual == pytest.approx(shortfall + result.tax_result[3] - initial_tax - result.withdrawal, rel=0, abs=1e-9)
    assert -TOL <= result.residual <= TOL
    assert not result.insufficient_assets


@pytest.fixture
def solve(monkeypatch):
    # Zero initial ordinary income makes each trial's ordinary income exactly the trial taxable withdrawal.
    def run(shortfall, balances, initial, evaluate):
        def tax_split(ordinary_income, qualified_equity_distributions, year_cache, sim_config, run_context=None, *,
                      gross_social_security, tax_exempt_interest, state_income=None, trial_draw=None):
            return evaluate(ordinary_income)

        monkeypatch.setattr(taxEngine, "calculate_total_income_tax_split", tax_split)
        return tfe.solve_tax_funding(shortfall, balances, initial, 0.0, 0.0, {}, None, None, 0.0, 0.0)
    return run


@pytest.mark.parametrize("shortfall", [0.0, -50.0])
def test_no_additional_tax_liability_returns_initial_result_without_evaluating(solve, shortfall):
    calls = []
    initial = (1.0, 2.0, 3.0, 6.0, 0.22)
    result = solve(shortfall, (1e6, 1e6, 0.0, 0.0, 0.0), initial, linear_tax(0.2, calls))
    assert result == (0.0, 0.0, initial, 0.0, False)
    assert calls == []


def test_post_tax_assets_fund_shortfall_without_any_tax_evaluation(solve):
    calls = []
    result = solve(20_000.0, (100_000.0, 100_000.0, 0.0, 0.0, 0.0), INITIAL, linear_tax(0.2, calls))
    assert result.withdrawal == 20_000.0
    assert result.taxable_withdrawal == 0.0
    assert result.tax_result is INITIAL
    assert result.residual == 0.0
    assert calls == []


def test_constant_marginal_rate_on_pre_tax_assets_grosses_up_by_one_minus_rate(solve):
    # 20,000 / (1 - 0.20) = 25,000: the extrapolated second trial is exact for a constant rate.
    calls = []
    result = solve(20_000.0, (0.0, 100_000.0, 0.0, 0.0, 0.0), INITIAL, linear_tax(0.2, calls))
    assert_closed(result, 20_000.0)
    assert result.withdrawal == pytest.approx(25_000.0, rel=0, abs=1e-6)
    assert result.taxable_withdrawal == result.withdrawal
    assert result.tax_result[3] == pytest.approx(5_000.0, rel=0, abs=1e-6)
    assert len(calls) == 2


def test_incremental_tax_is_measured_from_the_initial_tax_not_from_zero(solve):
    initial = tax_result(7_000.0)

    def evaluate(taxable):
        return tax_result(7_000.0 + 0.2 * taxable)

    result = solve(20_000.0, (0.0, 100_000.0, 0.0, 0.0, 0.0), initial, evaluate)
    assert result.withdrawal == pytest.approx(25_000.0, rel=0, abs=1e-6)
    assert result.tax_result[3] == pytest.approx(12_000.0, rel=0, abs=1e-6)


def test_crossing_a_tax_bracket_during_funding_converges_to_the_exact_gross_up(solve):
    # W = 20,000 + 1,000 + 0.4 * (W - 10,000) gives W = 28,333.33; the residual bounds the withdrawal error
    # by residual / (1 - 0.4).
    result = solve(20_000.0, (0.0, 100_000.0, 0.0, 0.0, 0.0), INITIAL, two_bracket_tax)
    assert_closed(result, 20_000.0)
    assert result.withdrawal == pytest.approx(85_000.0 / 3.0, rel=0, abs=TOL / 0.6)


def test_crossing_from_post_tax_into_pre_tax_taxes_only_the_pre_tax_overlap(solve):
    # W = 20,000 + 0.2 * (W - 5,000) gives W = 23,750 of which 18,750 is pre-tax.
    result = solve(20_000.0, (5_000.0, 100_000.0, 0.0, 0.0, 0.0), INITIAL, linear_tax(0.2))
    assert_closed(result, 20_000.0)
    assert result.withdrawal == pytest.approx(23_750.0, rel=0, abs=TOL / 0.8)
    assert result.taxable_withdrawal == pytest.approx(result.withdrawal - 5_000.0, rel=0, abs=1e-9)


def test_crossing_from_pre_tax_into_roth_stops_taxable_income_at_pre_tax_balance(solve):
    # Pre-tax 10,000 creates 2,000 of tax; Roth funds the remaining 12,000 tax free: W = 22,000.
    calls = []
    result = solve(20_000.0, (0.0, 10_000.0, 100_000.0, 0.0, 0.0), INITIAL, linear_tax(0.2, calls))
    assert_closed(result, 20_000.0)
    assert result.withdrawal == pytest.approx(22_000.0, rel=0, abs=1e-6)
    assert result.taxable_withdrawal == 10_000.0
    assert result.tax_result[3] == pytest.approx(2_000.0, rel=0, abs=1e-9)
    # An unchanged taxable amount reuses the previous tax evaluation.
    assert calls == [10_000.0]


def test_roth_only_funding_is_tax_free(solve):
    calls = []
    result = solve(20_000.0, (0.0, 0.0, 100_000.0, 50_000.0, 0.0), INITIAL, linear_tax(0.2, calls))
    assert (result.withdrawal, result.taxable_withdrawal, result.residual) == (20_000.0, 0.0, 0.0)
    assert calls == []


def test_hsa_withdrawals_are_taxable(solve):
    result = solve(20_000.0, (0.0, 0.0, 0.0, 100_000.0, 0.0), INITIAL, linear_tax(0.2))
    assert_closed(result, 20_000.0)
    assert result.withdrawal == pytest.approx(25_000.0, rel=0, abs=1e-6)
    assert result.taxable_withdrawal == result.withdrawal


def test_hsa_after_roth_and_pre_tax_adds_both_taxable_intervals(solve):
    # Order post 1,000, pre 4,000, Roth 2,000, HSA: W = 20,000 + 0.2 * (4,000 + W - 7,000) gives W = 24,250.
    result = solve(20_000.0, (1_000.0, 4_000.0, 2_000.0, 100_000.0, 0.0), INITIAL, linear_tax(0.2))
    assert_closed(result, 20_000.0)
    assert result.withdrawal == pytest.approx(24_250.0, rel=0, abs=TOL / 0.8)
    assert result.taxable_withdrawal == pytest.approx(4_000.0 + result.withdrawal - 7_000.0, rel=0, abs=1e-9)


def test_real_estate_funding_is_tax_free_after_taxable_classes_are_exhausted(solve):
    # Pre-tax 10,000 and HSA 5,000 create 3,000 of tax; real estate funds the remainder: W = 23,000.
    result = solve(20_000.0, (0.0, 10_000.0, 0.0, 5_000.0, 100_000.0), INITIAL, linear_tax(0.2))
    assert_closed(result, 20_000.0)
    assert result.withdrawal == pytest.approx(23_000.0, rel=0, abs=1e-6)
    assert result.taxable_withdrawal == 15_000.0


@pytest.mark.parametrize("balances", [(0.0, 25_000.0, 0.0, 0.0, 0.0), (5_000.0, 20_000.0, 0.0, 0.0, 0.0)],
                         ids=["pre-tax-only", "post-and-pre-tax"])
def test_exact_account_depletion_fully_funds_taxes(solve, balances):
    # Both cases need exactly every available dollar: 25,000 = 20,000 + 0.2 * taxable.
    shortfall = 20_000.0 if balances[0] == 0.0 else 21_000.0
    result = solve(shortfall, balances, INITIAL, linear_tax(0.2))
    assert result.withdrawal == pytest.approx(25_000.0, rel=0, abs=TOL / 0.8)
    assert result.withdrawal <= 25_000.0
    assert -TOL <= result.residual <= TOL
    # A floating-point residual at exact depletion is not a genuine shortfall even if flagged as exhaustion.
    if result.insufficient_assets:
        assert result.residual == pytest.approx(0.0, rel=0, abs=1e-6)


def test_insufficient_assets_withdraws_everything_and_reports_the_unpaid_residual(solve):
    # All 10,000 of pre-tax is withdrawn; 20,000 + 2,000 - 10,000 = 12,000 of tax remains unpaid.
    result = solve(20_000.0, (0.0, 10_000.0, 0.0, 0.0, 0.0), INITIAL, linear_tax(0.2))
    assert result.insufficient_assets
    assert result.withdrawal == 10_000.0
    assert result.taxable_withdrawal == 10_000.0
    assert result.residual == pytest.approx(12_000.0, rel=0, abs=1e-9)


def test_small_genuine_shortfall_is_not_absorbed_by_the_convergence_tolerance(solve):
    # Assets are 0.50 short of the 25,000 required; the shortfall is reported, not treated as converged.
    result = solve(20_000.0, (0.0, 24_999.5, 0.0, 0.0, 0.0), INITIAL, linear_tax(0.2))
    assert result.insufficient_assets
    assert result.withdrawal == 24_999.5
    assert result.residual == pytest.approx(0.4, rel=0, abs=1e-9)


def test_completely_depleted_portfolio_reports_entire_shortfall_without_evaluating(solve):
    calls = []
    initial = tax_result(3_000.0)
    result = solve(1_234.0, (0.0, 0.0, 0.0, 0.0, 0.0), initial, linear_tax(0.2, calls))
    assert result == (0.0, 0.0, initial, 1_234.0, True)
    assert calls == []


@pytest.mark.parametrize("shortfall", [0.5, 999.0, 20_000.0, 250_000.0])
@pytest.mark.parametrize("rate", [0.0, 0.1, 0.37, 0.6, 0.9])
def test_convergence_within_tolerance_over_rates_and_sizes(solve, shortfall, rate):
    result = solve(shortfall, (0.0, 1e9, 0.0, 0.0, 0.0), INITIAL, linear_tax(rate))
    assert_closed(result, shortfall)
    assert result.withdrawal == pytest.approx(shortfall / (1.0 - rate), rel=0, abs=TOL / (1.0 - rate))


def test_fixed_point_fallback_is_used_when_the_first_trial_rate_is_not_usable(solve):
    # The first trial is taxed at 150%, so no geometric extrapolation; later trials are taxed at 10%.
    def evaluate(taxable):
        if taxable <= 20_000.0:
            return tax_result(1.5 * taxable)
        return tax_result(30_000.0 + 0.1 * (taxable - 20_000.0))

    result = solve(20_000.0, (0.0, 1e6, 0.0, 0.0, 0.0), INITIAL, evaluate)
    assert_closed(result, 20_000.0)
    # W = 20,000 + 30,000 + 0.1 * (W - 20,000) gives W = 53,333.33.
    assert result.withdrawal == pytest.approx(160_000.0 / 3.0, rel=0, abs=TOL / 0.9)


def test_marginal_tax_of_at_least_one_hundred_percent_exhausts_assets_instead_of_looping(solve):
    result = solve(20_000.0, (0.0, 1e6, 0.0, 0.0, 0.0), INITIAL, linear_tax(1.0))
    assert result.insufficient_assets
    assert result.withdrawal == 1e6
    assert result.residual == pytest.approx(20_000.0, rel=0, abs=1e-6)


def test_oscillating_tax_function_selects_funded_withdrawal(solve):
    # A tax discontinuity prevents ordinary convergence.
    # Select the funded withdrawal and return the excess cash.
    calls = []

    def evaluate(taxable):
        calls.append(taxable)
        if taxable < 35_000.0:
            return tax_result(30_000.0)
        return tax_result(0.0)

    result = solve(20_000.0, (0.0, 1e6, 0.0, 0.0, 0.0), INITIAL, evaluate)

    assert result.withdrawal == 50_000.0
    assert result.taxable_withdrawal == 50_000.0
    assert result.tax_result == tax_result(0.0)
    assert result.residual == -30_000.0
    assert not result.insufficient_assets
    assert len(calls) < tfe.MAX_TAX_FUNDING_ITERATIONS


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_nonfinite_tax_evaluation_raises_convergence_error(solve, bad):
    with pytest.raises(tfe.TaxFundingConvergenceError, match="Nonfinite"):
        solve(20_000.0, (0.0, 1e6, 0.0, 0.0, 0.0), INITIAL, lambda taxable: tax_result(bad))


def test_trial_taxable_amounts_are_absolute_never_cumulative_and_stay_within_taxable_capacity(solve):
    calls = []
    solve(20_000.0, (3_000.0, 12_000.0, 4_000.0, 6_000.0, 1e6), INITIAL, linear_tax(0.3, calls))
    assert calls
    for taxable in calls:
        assert 0.0 < taxable <= 18_000.0


def household_portfolio(**values):
    port = SimpleNamespace(eq_pre=0.0, bd_pre=0.0, cs_pre=0.0, eq_post=0.0, bd_post=0.0, cs_post=0.0,
                           eq_roth=0.0, bd_roth=0.0, cs_roth=0.0, hsa_eq=0.0, hsa_bd=0.0, hsa_cs=0.0, re_post=0.0)
    for key, value in values.items():
        setattr(port, key, value)
    port.total_value_post = port.eq_post + port.bd_post + port.cs_post
    port.total_value_pre = port.eq_pre + port.bd_pre + port.cs_pre
    port.total_value_roth = port.eq_roth + port.bd_roth + port.cs_roth
    port.total_value_hsa = port.hsa_eq + port.hsa_bd + port.hsa_cs
    return port


def test_household_balances_sum_both_people_only_when_second_person_enabled():
    h = household_portfolio(eq_post=1.0, cs_post=2.0, bd_pre=10.0, eq_roth=100.0, hsa_cs=1_000.0, re_post=10_000.0)
    w = household_portfolio(bd_post=3.0, cs_pre=20.0, cs_roth=200.0, hsa_eq=2_000.0, re_post=20_000.0)
    assert tfe.get_household_funding_balances(h, w, True) == (6.0, 30.0, 300.0, 3_000.0, 30_000.0)
    assert tfe.get_household_funding_balances(h, w, False) == (3.0, 10.0, 100.0, 1_000.0, 10_000.0)


def test_solver_does_not_mutate_either_portfolio(solve):
    h = household_portfolio(eq_post=1_000.0, eq_pre=8_000.0, bd_pre=2_000.0, cs_roth=500.0, hsa_bd=300.0, re_post=50_000.0)
    w = household_portfolio(cs_post=500.0, eq_pre=4_000.0, hsa_eq=700.0, re_post=10_000.0)
    before = (dict(vars(h)), dict(vars(w)))
    balances = tfe.get_household_funding_balances(h, w, True)
    for shortfall in (100.0, 20_000.0, 1e7):
        solve(shortfall, balances, INITIAL, two_bracket_tax)
    assert (vars(h), vars(w)) == before


def test_every_trial_passes_the_absolute_income_basis_and_social_security_inputs_to_the_tax_engine(monkeypatch):
    calls = []

    def tax_split(ordinary_income, qualified_equity_distributions, year_cache, sim_config, run_context=None, *,
                  gross_social_security, tax_exempt_interest, state_income=None, trial_draw=None):
        calls.append((ordinary_income, qualified_equity_distributions, year_cache, sim_config, run_context,
                      gross_social_security, tax_exempt_interest))
        return tax_result(0.2 * (ordinary_income - 40_000.0))

    monkeypatch.setattr(taxEngine, "calculate_total_income_tax_split", tax_split)
    year_cache, sim_config, run_context = {"filing_status_single": True}, SimpleNamespace(), RunContext()
    result = tfe.solve_tax_funding(20_000.0, (0.0, 1e6, 0.0, 0.0, 0.0), INITIAL, 40_000.0, 3_000.0, year_cache,
                                   sim_config, run_context, 18_000.0, 700.0)
    assert result.withdrawal == pytest.approx(25_000.0, rel=0, abs=1e-6)
    assert len(calls) == 2
    # Each trial is the absolute income basis plus the trial taxable withdrawal: 40,000 + 20,000, then 40,000 + 25,000.
    for (ordinary, qualified, cache, config, context, gross_ss, exempt), expected in zip(calls, (60_000.0, 65_000.0)):
        assert ordinary == pytest.approx(expected)
        assert (qualified, gross_ss, exempt) == (3_000.0, 18_000.0, 700.0)
        assert cache is year_cache and config is sim_config and context is run_context


def _social_security_funding_case():
    # Single, 2027 tables unadjusted. Pension 15,000 and gross Social Security 30,000 (ordinary income 45,000):
    # provisional income 15,000 + 15,000 = 30,000, so taxable SS is 0.5 * 5,000 = 2,500, federal ordinary income
    # 17,500, taxable income 900 and the initial federal tax 90.
    cfg = make_config(tax_filing_status="Single", calculate_income_taxes=True, calculate_state_taxes=False)
    run_context = RunContext()
    year_cache = init_year(cfg, 0, run_context=run_context)
    initial = taxEngine.calculate_total_income_tax_split(45_000.0, 0.0, year_cache, cfg, run_context,
                                                         gross_social_security=30_000.0, tax_exempt_interest=0.0)
    assert initial == pytest.approx((90.0, 0.0, 0.0, 90.0, 0.10))
    return cfg, run_context, year_cache, initial


def test_funding_withdrawals_in_the_fifty_percent_zone_also_make_social_security_taxable():
    # Below the 34,000 upper threshold each withdrawn dollar adds 1.00 + 0.50 of federal ordinary income at 10%,
    # an effective 15% rate: W = 1,000 / 0.85 = 1,176.47 instead of the 1,111.11 a 10% rate alone would require.
    cfg, run_context, year_cache, initial = _social_security_funding_case()
    result = tfe.solve_tax_funding(1_000.0, (0.0, 1e6, 0.0, 0.0, 0.0), initial, 45_000.0, 0.0, year_cache, cfg,
                                   run_context, 30_000.0, 0.0)
    assert_closed(result, 1_000.0, 90.0)
    assert result.withdrawal == pytest.approx(1_000.0 / 0.85, rel=0, abs=TOL / 0.85)
    assert result.tax_result[3] == pytest.approx(90.0 + 0.15 * result.withdrawal, rel=0, abs=1e-6)
    taxable_ss = taxEngine.calculate_federal_ordinary_income(45_000.0 + result.withdrawal, 0.0, 30_000.0, 0.0, year_cache)[1]
    assert taxable_ss == pytest.approx(2_500.0 + 0.5 * result.withdrawal, rel=0, abs=1e-6)


def test_funding_withdrawals_crossing_into_the_eighty_five_percent_zone_converge_to_the_stacked_rate():
    # Above withdrawal 4,000 (provisional income 34,000) taxable SS is 4,500 + 0.85 * (W - 4,000), so federal
    # ordinary income is 16,100 + 1.85 * W. Above W = 7,189.19 the 12% bracket applies: tax = 0.222 * W - 316.
    # W = 10,000 + (0.222 * W - 316) - 90 gives W = 9,594 / 0.778 = 12,331.62 with taxable SS 11,581.88.
    cfg, run_context, year_cache, initial = _social_security_funding_case()
    result = tfe.solve_tax_funding(10_000.0, (0.0, 1e6, 0.0, 0.0, 0.0), initial, 45_000.0, 0.0, year_cache, cfg,
                                   run_context, 30_000.0, 0.0)
    assert_closed(result, 10_000.0, 90.0)
    assert result.withdrawal == pytest.approx(9_594.0 / 0.778, rel=0, abs=TOL / 0.778)
    assert result.tax_result[3] == pytest.approx(0.222 * result.withdrawal - 316.0, rel=0, abs=1e-6)
    assert result.tax_result[4] == 0.12
    taxable_ss = taxEngine.calculate_federal_ordinary_income(45_000.0 + result.withdrawal, 0.0, 30_000.0, 0.0, year_cache)[1]
    assert taxable_ss == pytest.approx(4_500.0 + 0.85 * (result.withdrawal - 4_000.0), rel=0, abs=1e-6)
