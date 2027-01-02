"""State tax modernization A1/A2: individual ownership of state taxable income.

The legacy state tax still uses household income. These tests protect the owner detail that accompanies it:
fixed income, investment income, distributions, conversions and taxable HSA draws are attributed to the person who
owns them, survivors receive the deceased spouse's remaining income, and tax-funding trials never mutate the detail.
"""

from dataclasses import fields, replace
from types import SimpleNamespace

import pytest

from src.warpsimlab.dataClasses.portfolioState import PortfolioState
from src.warpsimlab.sim.engines import incomeEngine, portfolioEngine, taxEngine, taxFundingEngine as tfe
from src.warpsimlab.sim.engines import taxStateEngine, withdrawalEngine
from src.warpsimlab.sim.simulationObject import PathContext, RunContext, StateTaxDraw, StateTaxIncome
from tests.architectural_helpers import make_person
from tests.module_tests.sim.engines.tax_test_helpers import household_year


def detail_total(detail):
    total = 0.0
    for item in fields(detail):
        total += getattr(detail, item.name)
    return total


def owner_total(detail, owner):
    total = 0.0
    for item in fields(detail):
        if item.name.startswith(owner + "_"):
            total += getattr(detail, item.name)
    return total


# ----- Data objects -----

def test_draw_assigns_a_deceased_owners_taxable_draw_to_the_survivor_and_adds_without_replacing():
    draw = StateTaxDraw(husband_traditional=100.0, wife_traditional=50.0, husband_hsa=20.0, wife_hsa=5.0)
    draw.assign_survivor(False, True)
    assert draw == StateTaxDraw(0.0, 150.0, 0.0, 25.0)
    draw = StateTaxDraw(husband_traditional=100.0, wife_traditional=50.0, husband_hsa=20.0, wife_hsa=5.0)
    draw.assign_survivor(True, False)
    assert draw == StateTaxDraw(150.0, 0.0, 25.0, 0.0)
    draw = StateTaxDraw(husband_traditional=100.0, wife_traditional=50.0, husband_hsa=20.0, wife_hsa=5.0)
    draw.assign_survivor(True, True)
    assert draw == StateTaxDraw(100.0, 50.0, 20.0, 5.0)
    # RMDs already in annual income are preserved; each draw is accumulated.
    income = StateTaxIncome(husband_traditional_distributions=1_000.0, wife_taxable_hsa=10.0)
    draw.add_to(income)
    draw.add_to(income)
    assert income.husband_traditional_distributions == 1_200.0
    assert income.wife_traditional_distributions == 100.0
    assert income.husband_taxable_hsa == 40.0
    assert income.wife_taxable_hsa == 20.0


@pytest.mark.parametrize("husband_alive,wife_alive,survivor", [(False, True, "wife"), (True, False, "husband")])
def test_completion_uses_wages_after_employee_contributions_and_gives_survivor_investment_income(
        husband_alive, wife_alive, survivor):
    detail = StateTaxIncome(husband_bond_interest=10.0, wife_bond_interest=1.0, husband_cash_interest=20.0,
                            wife_cash_interest=2.0, husband_qualified_dividends=30.0, wife_qualified_dividends=3.0,
                            husband_gross_ss=500.0)
    taxStateEngine.complete_state_tax_income(detail, husband_alive, wife_alive, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    deceased = "wife" if survivor == "husband" else "husband"
    assert getattr(detail, survivor + "_bond_interest") == 11.0
    assert getattr(detail, survivor + "_cash_interest") == 22.0
    assert getattr(detail, survivor + "_qualified_dividends") == 33.0
    assert getattr(detail, deceased + "_bond_interest") == 0.0
    assert getattr(detail, deceased + "_cash_interest") == 0.0
    assert getattr(detail, deceased + "_qualified_dividends") == 0.0
    # Investment income is moved, never duplicated or lost; fixed income is untouched.
    assert detail_total(detail) == 566.0
    assert detail.husband_gross_ss == 500.0


def test_completion_records_wages_net_of_401k_and_owner_roth_conversions_for_a_couple():
    # Payroll wages are already net of employee HSA contributions.
    detail = StateTaxIncome(husband_bond_interest=10.0, wife_bond_interest=1.0)
    taxStateEngine.complete_state_tax_income(detail, True, True, 97_000.0, 58_000.0, 9_000.0, 5_000.0,
                                             35_000.0, 4_000.0)
    assert detail.husband_adjusted_wages == 88_000.0
    assert detail.wife_adjusted_wages == 53_000.0
    assert detail.husband_roth_conversion == 35_000.0
    assert detail.wife_roth_conversion == 4_000.0
    assert detail.husband_bond_interest == 10.0
    assert detail.wife_bond_interest == 1.0


# ----- Schema 2 state tax and the trial contract -----

def test_owner_detail_and_trial_draws_are_inert_without_owner_rules_and_never_mutate_the_detail():
    # DC needs no owner detail: supplying it, with or without a trial, leaves the household liability unchanged.
    _, _, dc_cache = household_year("DC", 60)
    totals = dict(gross_social_security=0.0, tax_exempt_interest=0.0)
    household = taxStateEngine.calculate_state_income_tax_v2(80_000.0, 0.0, dc_cache, dc_cache["state_tax"], **totals)
    detail = StateTaxIncome(husband_adjusted_wages=80_000.0)
    before = replace(detail)
    owner = taxStateEngine.calculate_state_income_tax_v2(80_000.0, 0.0, dc_cache, dc_cache["state_tax"], state_income=detail,
                                                         trial_draw=StateTaxDraw(wife_traditional=5_000.0), **totals)
    assert owner == household > 0.0
    assert detail == before
    # Colorado classifies retirement income by owner and refuses a household total.
    _, _, co_cache = household_year("CO", 66)
    with pytest.raises(ValueError, match="owner income detail"):
        taxStateEngine.calculate_state_income_tax_v2(80_000.0, 0.0, co_cache, co_cache["state_tax"],
                                                     trial_draw=StateTaxDraw(husband_traditional=5_000.0), **totals)
    retired = StateTaxIncome(husband_pension=60_000.0)
    snapshot = replace(retired)
    with_trial = taxStateEngine.calculate_state_income_tax_v2(65_000.0, 0.0, co_cache, co_cache["state_tax"], state_income=retired,
                                                              trial_draw=StateTaxDraw(husband_traditional=5_000.0), **totals)
    posted = StateTaxIncome(husband_pension=60_000.0, husband_traditional_distributions=5_000.0)
    assert with_trial == taxStateEngine.calculate_state_income_tax_v2(65_000.0, 0.0, co_cache, co_cache["state_tax"],
                                                                      state_income=posted, **totals)
    assert retired == snapshot


# ----- Ownership of taxable portfolio draws -----

def test_split_taxable_draw_uses_balances_before_the_draw_and_conserves_the_amount():
    assert portfolioEngine.split_taxable_draw(0.0, 50.0, 100.0) == (0.0, 0.0)
    assert portfolioEngine.split_taxable_draw(40.0, 0.0, 0.0) == (0.0, 0.0)
    assert portfolioEngine.split_taxable_draw(40.0, 100.0, 100.0) == (40.0, 0.0)
    assert portfolioEngine.split_taxable_draw(40.0, 0.0, 100.0) == (0.0, 40.0)
    # A full draw returns each balance exactly.
    assert portfolioEngine.split_taxable_draw(0.3, 0.1, 0.3) == (0.1, 0.3 - 0.1)
    husband, wife = portfolioEngine.split_taxable_draw(30.0, 75.0, 100.0)
    assert (husband, wife) == pytest.approx((22.5, 7.5))
    assert husband + wife == 30.0


def _state(pre=0.0, post=0.0, roth=0.0, hsa=0.0):
    return PortfolioState(eq_pre=pre, bd_pre=0.0, cs_pre=0.0, eq_post=post, bd_post=0.0, cs_post=0.0, re_post=0.0,
                          eq_roth=roth, hsa_eq=hsa)


def test_couple_net_income_attributes_asymmetric_pre_tax_and_hsa_draws_without_changing_the_draw():
    # Post-tax and Roth are untaxed; pre-tax 75/25 and HSA 20/80 by owner.
    plain = (_state(pre=75_000.0, post=1_000.0, hsa=2_000.0), _state(pre=25_000.0, roth=500.0, hsa=8_000.0))
    owned = (_state(pre=75_000.0, post=1_000.0, hsa=2_000.0), _state(pre=25_000.0, roth=500.0, hsa=8_000.0))
    draw = StateTaxDraw()
    expected = portfolioEngine.apply_net_income_couple(plain[0], plain[1], -106_500.0)
    actual = portfolioEngine.apply_net_income_couple(owned[0], owned[1], -106_500.0, draw)
    assert actual == expected
    assert vars(owned[0]) == vars(plain[0])
    assert vars(owned[1]) == vars(plain[1])
    assert actual["pre_tax_used"] == 100_000.0
    assert actual["hsa_used"] == 5_000.0
    assert draw.husband_traditional == 75_000.0
    assert draw.wife_traditional == 25_000.0
    assert draw.husband_hsa == pytest.approx(1_000.0)
    assert draw.wife_hsa == pytest.approx(4_000.0)
    assert draw.husband_hsa + draw.wife_hsa == pytest.approx(actual["hsa_used"], rel=0, abs=1e-9)


def test_single_net_income_attributes_every_taxable_draw_to_the_husband_and_surplus_creates_none():
    port = _state(pre=10_000.0, post=1_000.0, hsa=2_000.0)
    draw = StateTaxDraw()
    result = portfolioEngine.apply_net_income_single(port, -12_500.0, draw)
    assert draw == StateTaxDraw(husband_traditional=10_000.0, husband_hsa=1_500.0)
    assert result["pre_tax_used"] + result["hsa_used"] == 11_500.0
    surplus = StateTaxDraw()
    portfolioEngine.apply_net_income_single(port, 5_000.0, surplus)
    assert surplus == StateTaxDraw()


def test_withdrawal_order_attributes_taxable_takes_to_their_owner():
    h_port = _state(pre=30_000.0, post=5_000.0, hsa=1_000.0)
    w_port = _state(pre=10_000.0, roth=2_000.0, hsa=3_000.0)
    draw = StateTaxDraw()
    config = SimpleNamespace(second_person_enabled=True)
    result = withdrawalEngine._withdraw_cash_by_order(h_port, w_port, 49_000.0, config, draw)
    assert result["pre_tax"] == pytest.approx(40_000.0)
    assert draw.husband_traditional + draw.wife_traditional == pytest.approx(result["pre_tax"], rel=0, abs=1e-9)
    assert draw.husband_hsa + draw.wife_hsa == pytest.approx(result["hsa"], rel=0, abs=1e-9)
    assert draw.husband_traditional == pytest.approx(30_000.0)
    assert draw.wife_traditional == pytest.approx(10_000.0)
    assert result["hsa"] == pytest.approx(2_000.0)
    assert draw.husband_hsa == pytest.approx(500.0)
    assert draw.wife_hsa == pytest.approx(1_500.0)


# ----- Tax-funding closure -----

def test_funding_ownership_predicts_the_owner_of_each_taxable_interval_and_assigns_survivors():
    # Household balances: post 0, pre 100 (husband 60), Roth 0, HSA 50 (husband 10), real estate 0.
    balances = (0.0, 100.0, 0.0, 50.0, 0.0)
    ownership = tfe.FundingOwnership(60.0, 10.0, True, True)
    assert ownership.allocate(50.0, 25.0, balances) == StateTaxDraw(30.0, 20.0, 5.0, 20.0)
    survivor = tfe.FundingOwnership(60.0, 10.0, False, True)
    assert survivor.allocate(50.0, 25.0, balances) == StateTaxDraw(0.0, 50.0, 0.0, 25.0)


def test_reconciliation_adds_only_the_actual_draw_and_reports_owner_disagreement():
    balances = (0.0, 100.0, 0.0, 0.0, 0.0)
    ownership = tfe.FundingOwnership(60.0, 0.0, True, True)
    funding = tfe.TaxFundingResult(50.0, 50.0, (0.0, 0.0, 0.0, 0.0, 0.0), 0.0, False)
    detail = StateTaxIncome(husband_traditional_distributions=7.0)
    assert tfe.reconcile_funding_draw(funding, 50.0, balances, ownership, StateTaxDraw(30.0, 20.0), detail)
    assert detail.husband_traditional_distributions == 37.0
    assert detail.wife_traditional_distributions == 20.0
    # Same total, different owners: the prediction cannot be reused, but the real draw is still recorded.
    detail = StateTaxIncome()
    assert not tfe.reconcile_funding_draw(funding, 50.0, balances, ownership, StateTaxDraw(50.0, 0.0), detail)
    assert detail.husband_traditional_distributions == 50.0
    assert detail.wife_traditional_distributions == 0.0
    # Without detail only the taxable total is compared.
    assert tfe.reconcile_funding_draw(funding, 50.0, balances, None, None, None)
    assert not tfe.reconcile_funding_draw(funding, 49.0, balances, None, None, None)


def test_funding_trials_pass_predicted_owner_draws_without_mutating_detail_and_require_both_inputs(monkeypatch):
    calls = []

    def tax_split(ordinary_income, qualified_equity_distributions, year_cache, sim_config, run_context=None, *,
                  gross_social_security, tax_exempt_interest, state_income=None, trial_draw=None):
        calls.append((ordinary_income, state_income, replace(trial_draw)))
        tax = 0.2 * (ordinary_income - 40_000.0)
        return tax, 0.0, 0.0, tax, 0.2

    monkeypatch.setattr(taxEngine, "calculate_total_income_tax_split", tax_split)
    detail = StateTaxIncome(husband_adjusted_wages=40_000.0)
    before = replace(detail)
    # Pre-tax 1,000,000 owned 75/25; all funding is taxable.
    balances = (0.0, 1_000_000.0, 0.0, 0.0, 0.0)
    ownership = tfe.FundingOwnership(750_000.0, 0.0, True, True)
    result = tfe.solve_tax_funding(20_000.0, balances, (0.0, 0.0, 0.0, 0.0, 0.0), 40_000.0, 0.0, {}, None, None,
                                   0.0, 0.0, state_income=detail, ownership=ownership)
    assert result.withdrawal == pytest.approx(25_000.0, rel=0, abs=1e-6)
    assert detail == before
    assert len(calls) == 2
    for ordinary, state_income, draw in calls:
        assert state_income is detail
        assert draw.husband_traditional == pytest.approx(0.75 * (ordinary - 40_000.0))
        assert draw.wife_traditional == pytest.approx(0.25 * (ordinary - 40_000.0))
    with pytest.raises(ValueError):
        tfe.solve_tax_funding(20_000.0, balances, (0.0, 0.0, 0.0, 0.0, 0.0), 40_000.0, 0.0, {}, None, None,
                              0.0, 0.0, state_income=detail)
    with pytest.raises(ValueError):
        tfe.solve_tax_funding(20_000.0, balances, (0.0, 0.0, 0.0, 0.0, 0.0), 40_000.0, 0.0, {}, None, None,
                              0.0, 0.0, ownership=ownership)


def test_funding_trials_reuse_a_matching_owner_trial_across_a_nontaxable_interval(monkeypatch):
    # Pre-tax 100 then Roth 100: the second trial lands in Roth with the same taxable 100, reusing the first result.
    calls = []

    def tax_split(ordinary_income, qualified_equity_distributions, year_cache, sim_config, run_context=None, *,
                  gross_social_security, tax_exempt_interest, state_income=None, trial_draw=None):
        calls.append(ordinary_income)
        return 60.0, 0.0, 0.0, 60.0, 0.6

    monkeypatch.setattr(taxEngine, "calculate_total_income_tax_split", tax_split)
    ownership = tfe.FundingOwnership(40.0, 0.0, True, True)
    result = tfe.solve_tax_funding(100.0, (0.0, 100.0, 100.0, 0.0, 0.0), (0.0, 0.0, 0.0, 0.0, 0.0), 0.0, 0.0, {},
                                   None, None, 0.0, 0.0, state_income=StateTaxIncome(), ownership=ownership)
    assert result.taxable_withdrawal == 100.0
    assert calls == [100.0]


# ----- Annual income detail -----

def _income_case(state_income_required, second_person_enabled=True):
    husband = make_person(age=70, retire_age=60, ss=30_000.0, ss_age=67, pension=12_000.0, pension_age=65,
                          annuity=2_000.0, annuity_age=65)
    wife = make_person(age=66, retire_age=70, income=50_000.0, ss=20_000.0, ss_age=62, pension=8_000.0,
                       pension_age=60, annuity=1_000.0, annuity_age=60)
    streams = [dict(owner="husband", amount=4_000.0, start_age=60, end_age=90, taxable=True, enabled=True,
                    adjustment_mode="none"),
               dict(owner="wife", amount=3_000.0, start_age=60, end_age=90, taxable=True, enabled=True,
                    adjustment_mode="none"),
               dict(owner="wife", amount=900.0, start_age=60, end_age=90, taxable=False, enabled=True,
                    adjustment_mode="none")]
    config = SimpleNamespace(second_person_enabled=second_person_enabled, special_income_streams=streams,
                             years_to_simulate=2)
    path_context = PathContext(income_inflation_factors=[1.0, 1.0, 1.0], husband_pension_factors=[1.0, 1.0, 1.0],
                               wife_pension_factors=[1.0, 1.0, 1.0], income_year_cache=[None, None, None])
    husband._ss_start_age = 67
    wife._ss_start_age = 62
    run_context = RunContext(state_income_required=state_income_required)
    return husband, wife, config, run_context, path_context


@pytest.mark.parametrize("husband_alive,wife_alive", [(True, True), (False, True), (True, False)])
def test_income_breakdown_detail_attributes_fixed_income_and_taxable_rmds_and_changes_no_household_amount(
        monkeypatch, husband_alive, wife_alive):
    monkeypatch.setattr(incomeEngine, "_ensure_income_engine_initialized", lambda *a, **k: None)
    results = []
    for required in (False, True):
        husband, wife, config, run_context, path_context = _income_case(required)
        results.append(incomeEngine.calculate_income_breakdown(
            husband, wife, 70, 66, 4_000.0, 1_500.0, 1, husband_alive, wife_alive, config,
            run_context=run_context, path_context=path_context))
    plain, owned = results
    detail = owned.pop("state_tax_income")
    assert "state_tax_income" not in plain
    assert owned == plain
    # Taxable RMDs are those supplied after QCDs; non-taxable special income is excluded.
    assert detail.husband_traditional_distributions == 4_000.0
    assert detail.wife_traditional_distributions == 1_500.0
    if husband_alive and wife_alive:
        assert (detail.husband_gross_ss, detail.wife_gross_ss) == (30_000.0, 20_000.0)
        assert (detail.husband_pension, detail.wife_pension) == (12_000.0, 8_000.0)
        assert (detail.husband_annuity, detail.wife_annuity) == (2_000.0, 1_000.0)
        assert detail.husband_taxable_special_income == 4_000.0
        assert detail.wife_taxable_special_income == 3_000.0
    elif husband_alive:
        assert (detail.husband_gross_ss, detail.wife_gross_ss) == (30_000.0, 0.0)
        assert (detail.husband_pension, detail.wife_pension) == (12_000.0, 0.0)
        assert detail.wife_taxable_special_income == 0.0
    else:
        # The survivor receives the larger benefit; the deceased's pension, annuity and streams stop.
        assert (detail.husband_gross_ss, detail.wife_gross_ss) == (0.0, 30_000.0)
        assert owner_total(detail, "husband") == 4_000.0
        assert detail.wife_taxable_special_income == 3_000.0
    # Wages are completed later from payroll wages; the household total agrees with the other components.
    wages = plain["by_class"]["work"]
    expected = plain["total"] - plain["non_taxable_income"] - wages
    assert detail_total(detail) == pytest.approx(expected, rel=0, abs=1e-9)


def test_cached_fixed_income_builds_fresh_detail_for_every_year_evaluation(monkeypatch):
    monkeypatch.setattr(incomeEngine, "_ensure_income_engine_initialized", lambda *a, **k: None)
    husband, wife, config, run_context, path_context = _income_case(True)
    first = incomeEngine.calculate_income_breakdown(husband, wife, 70, 66, 4_000.0, 0.0, 1, True, True, config,
                                                    run_context=run_context, path_context=path_context,
                                                    use_year_cache=True)
    first["state_tax_income"].husband_traditional_distributions += 99_000.0
    first["state_tax_income"].husband_gross_ss = 0.0
    second = incomeEngine.calculate_income_breakdown(husband, wife, 70, 66, 2_500.0, 0.0, 1, True, True, config,
                                                     run_context=run_context, path_context=path_context,
                                                     use_year_cache=True)
    assert second["state_tax_income"] is not first["state_tax_income"]
    assert second["state_tax_income"].husband_gross_ss == 30_000.0
    assert second["state_tax_income"].husband_traditional_distributions == 2_500.0


def test_single_household_has_no_wife_detail(monkeypatch):
    monkeypatch.setattr(incomeEngine, "_ensure_income_engine_initialized", lambda *a, **k: None)
    husband, wife, config, run_context, path_context = _income_case(True, second_person_enabled=False)
    income = incomeEngine.calculate_income_breakdown(husband, wife, 70, 66, 4_000.0, 1_500.0, 1, True, True, config,
                                                     run_context=run_context, path_context=path_context)
    assert owner_total(income["state_tax_income"], "wife") == 0.0
    assert owner_total(income["state_tax_income"], "husband") == 30_000.0 + 12_000.0 + 2_000.0 + 4_000.0 + 4_000.0


def test_post_tax_income_components_record_owner_investment_income_without_changing_results():
    h_port = PortfolioState(eq_pre=0.0, bd_pre=0.0, cs_pre=0.0, eq_post=100_000.0, bd_post=50_000.0, cs_post=10_000.0,
                            re_post=0.0)
    w_port = PortfolioState(eq_pre=0.0, bd_pre=0.0, cs_pre=0.0, eq_post=20_000.0, bd_post=40_000.0, cs_post=5_000.0,
                            re_post=0.0)
    run_context = RunContext(post_tax_equity_dividend_yield_normalized=0.02, deterministic_bd_return=0.04)
    for second_person_enabled in (True, False):
        config = SimpleNamespace(second_person_enabled=second_person_enabled, post_tax_equity_dividend_yield=0.02, use_fund_expenses=False)
        detail = StateTaxIncome()
        plain = portfolioEngine.estimate_household_post_tax_income_components(
            h_port, w_port, config, 0.05, 0.04, -0.01, run_context=run_context)
        owned = portfolioEngine.estimate_household_post_tax_income_components(
            h_port, w_port, config, 0.05, 0.04, -0.01, run_context=run_context, state_income=detail)
        assert owned == plain
        assert detail.husband_bond_interest == pytest.approx(2_000.0)
        # Negative cash returns create no taxable interest.
        assert detail.husband_cash_interest == 0.0
        assert detail.wife_cash_interest == 0.0
        if second_person_enabled:
            assert detail.wife_bond_interest == pytest.approx(1_600.0)
        else:
            assert owner_total(detail, "wife") == 0.0
        assert detail_total(detail) == pytest.approx(plain[0] + plain[1] + plain[2], rel=0, abs=1e-9)
