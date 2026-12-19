"""State tax owner detail through the complete core.

Since C1, production enables owner detail per run (RunContext.state_income_required) exactly when the selected R6
state has owner-based rules. The scenarios reside in Colorado, which has them. For every state tax evaluation of every
year and path these tests verify:

- production sets the flag from the state selection, and forcing it off for Colorado raises instead of guessing;
- in a state without owner rules (Indiana, substituted only in the run's state selection) complete results are
  bitwise identical with the detail enabled and disabled;
- owner detail plus any trial draw reproduces the household state taxable income exactly once;
- a deceased spouse owns no income or taxable draw, whichever portfolio holds the funds;
- each year starts from fresh detail holding only that year's taxable RMDs (QCDs excluded);
- tax-funding trials never mutate the detail, and an accepted prediction matches the actual withdrawal owners.
"""

from dataclasses import fields, replace
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest

from src.warpsimlab.sim.engines import monteCarloEngine, taxEngine, taxFundingEngine, taxStateEngine
from src.warpsimlab.sim.simulation import run_pipeline
from src.warpsimlab.sim.simulationObject import StateTaxDraw
from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
from tests.architectural_helpers import (
    LEGACY_DEFAULT_CORRELATIONS, assert_tree_equal, make_execution_case, make_market_period_selection, make_person,
    make_portfolio, make_simulation,
)
from tests.numerical_reference_scenarios import CASES, SEED, build_case, flow, run_case


def amount_total(item, owner=None):
    total = 0.0
    if item is None:
        return total
    for field in fields(item):
        if owner is None or field.name.startswith(owner + "_"):
            total += getattr(item, field.name)
    return total


class Recorder:
    """Wrap the production functions that carry owner detail, recording without changing any result."""

    def __init__(self, monkeypatch, enabled, state=None):
        self.enabled = enabled
        self.state = state
        self.required = []
        self.years = []
        self.calls = []
        self.trials = {}
        self.reconciled = []
        self.prepare = taxStateEngine.prepare_state_tax_run_context
        self.complete = taxStateEngine.complete_state_tax_income
        self.tax_split = taxEngine.calculate_total_income_tax_split
        self.reconcile = taxFundingEngine.reconcile_funding_draw
        monkeypatch.setattr(taxStateEngine, "prepare_state_tax_run_context", self.prepare_run)
        monkeypatch.setattr(taxStateEngine, "complete_state_tax_income", self.complete_year)
        monkeypatch.setattr(taxEngine, "calculate_total_income_tax_split", self.evaluate)
        monkeypatch.setattr(taxFundingEngine, "reconcile_funding_draw", self.reconcile_draw)

    def prepare_run(self, sim_config, run_context):
        if self.state is None:
            self.prepare(sim_config, run_context)
        else:
            self.prepare(SimpleNamespace(calculate_state_taxes=True, state_of_residence=self.state), run_context)
        self.required.append(run_context.state_income_required)
        if self.enabled is not None:
            run_context.state_income_required = self.enabled

    def complete_year(self, detail, husband_alive, wife_alive, *args):
        self.complete(detail, husband_alive, wife_alive, *args)
        # Keep the object so identity lookups stay valid for the whole run.
        self.years.append((detail, replace(detail), husband_alive, wife_alive))

    def evaluate(self, ordinary_income, qualified_equity_distributions, year_cache, sim_config, run_context=None, *,
                 gross_social_security, tax_exempt_interest, state_income=None, trial_draw=None):
        before = None
        if state_income is not None:
            before = replace(state_income)
        result = self.tax_split(ordinary_income, qualified_equity_distributions, year_cache, sim_config,
                                run_context, gross_social_security=gross_social_security,
                                tax_exempt_interest=tax_exempt_interest, state_income=state_income,
                                trial_draw=trial_draw)
        if state_income is not None:
            assert state_income == before, "a tax evaluation mutated the owner detail"
        draw = None
        if trial_draw is not None:
            draw = replace(trial_draw)
            self.trials[id(result)] = (result, draw)
        basis = max(ordinary_income, 0.0) + max(qualified_equity_distributions, 0.0)
        self.calls.append((basis, state_income, before, draw))
        return result

    def reconcile_draw(self, funding, actual_taxable, balances, ownership, actual_draw, state_income):
        accepted = self.reconcile(funding, actual_taxable, balances, ownership, actual_draw, state_income)
        if ownership is not None:
            predicted = StateTaxDraw()
            trial = self.trials.get(id(funding.tax_result))
            if trial is not None and trial[0] is funding.tax_result:
                predicted = trial[1]
            self.reconciled.append((accepted, predicted, replace(actual_draw)))
        return accepted

    def alive(self, detail):
        for record in self.years:
            if record[0] is detail:
                return record[2], record[3]
        raise AssertionError("state tax detail was not completed for its year")


def run_recorded(monkeypatch, builder, enabled, state=None):
    recorder = Recorder(monkeypatch, enabled, state)
    with patch.object(monteCarloEngine, "MONTE_CARLO_SEED", SEED):
        core = builder()
    monkeypatch.undo()
    return core, recorder


def assert_detail_contract(recorder):
    assert recorder.calls
    assert len({id(record[0]) for record in recorder.years}) == len(recorder.years)
    for basis, detail, before, draw in recorder.calls:
        assert detail is not None, "an evaluation omitted the owner detail"
        # Every household state dollar is owned exactly once.
        owned = amount_total(before) + amount_total(draw)
        assert owned == pytest.approx(basis, rel=1e-12, abs=1e-6)
        husband_alive, wife_alive = recorder.alive(detail)
        for owner, alive in (("husband", husband_alive), ("wife", wife_alive)):
            if not alive:
                assert amount_total(before, owner) == 0.0, owner + " is deceased but owns income"
                assert amount_total(draw, owner) == 0.0, owner + " is deceased but owns a trial draw"
    last_call = {}
    for basis, detail, before, draw in recorder.calls:
        last_call[id(detail)] = (before, draw)
    for detail, snapshot, husband_alive, wife_alive in recorder.years:
        # Additional taxable draws are recorded after the annual detail is completed.
        assert snapshot.husband_taxable_hsa == 0.0
        assert snapshot.wife_taxable_hsa == 0.0
        # The year ends with exactly the income its final tax evaluation used: no draw is lost or added twice.
        before, draw = last_call[id(detail)]
        expected = replace(before)
        if draw is not None:
            expected.husband_traditional_distributions += draw.husband_traditional
            expected.wife_traditional_distributions += draw.wife_traditional
            expected.husband_taxable_hsa += draw.husband_hsa
            expected.wife_taxable_hsa += draw.wife_hsa
        assert detail == expected
    for accepted, predicted, actual in recorder.reconciled:
        if accepted:
            assert actual == predicted


def assert_disabled(recorder):
    assert recorder.calls
    assert not recorder.years
    assert not recorder.reconciled
    for basis, detail, before, draw in recorder.calls:
        assert detail is None
        assert draw is None


def compare_enabled_and_disabled(monkeypatch, builder):
    # Production: Colorado's owner rules enable the detail for the whole run.
    production, recorder = run_recorded(monkeypatch, builder, None)
    assert recorder.required and all(recorder.required)
    assert_detail_contract(recorder)
    # Without the detail Colorado cannot be evaluated; the engine refuses rather than inventing ownership.
    with pytest.raises(ValueError, match="CO requires owner income detail"):
        run_recorded(monkeypatch, builder, False)
    monkeypatch.undo()
    # Where no owner rule applies the detail stays financially inert.
    disabled, off = run_recorded(monkeypatch, builder, False, "IN")
    enabled, on = run_recorded(monkeypatch, builder, True, "IN")
    assert not any(off.required)
    assert_tree_equal(enabled, disabled, "core")
    assert_disabled(off)
    assert_detail_contract(on)
    return production, recorder


def execution_builder(**overrides):
    def build():
        case = make_execution_case(**overrides)
        return run_pipeline(**case)["core"]
    return build


# The scenarios below exercise owners the reference cases do not: a working couple with asymmetric accounts,
# both widow(er) directions, emergency and closure draws in expense mode, and scheduled draws in withdrawal mode.

def survivor_builder(survivor, expense_mode):
    def build():
        case = make_execution_case(num_sims=2, years_to_simulate=8, always_use_expense_mode=expense_mode)
        if survivor == "husband":
            case["husband"].modeled_death_age = 90
            case["wife"].modeled_death_age = 68
        # Asymmetric ownership: the wife holds no pre-tax savings and the husband no HSA.
        case["wife_portfolio"].equity_pre = 0.0
        case["wife_portfolio"].bond_pre = 0.0
        case["wife_portfolio"].cash_pre = 0.0
        case["husband_portfolio"].hsa_equity = 0.0
        case["husband_portfolio"].hsa_bond = 0.0
        case["husband_portfolio"].hsa_cash = 0.0
        if expense_mode:
            # Spending well above income forces emergency and tax-funding withdrawals.
            case["expenses"].add_expense(2027, 160_000, comment="large spending")
        else:
            # Without taxable-account cash, scheduled withdrawals and tax funding draw pre-tax savings.
            for port in (case["husband_portfolio"], case["wife_portfolio"]):
                port.equity_post = 0.0
                port.bond_post = 0.0
                port.cash_post = 0.0
            case["sim_config"].retirement_withdraw_pct = 12.0
        return run_pipeline(**case)["core"]
    return build


@pytest.mark.parametrize("expense_mode", [True, False], ids=["expenses", "withdrawals"])
@pytest.mark.parametrize("survivor", ["wife", "husband"])
def test_owner_detail_is_complete_and_financially_inert_for_couples_and_survivors(monkeypatch, survivor, expense_mode):
    core, recorder = compare_enabled_and_disabled(monkeypatch, survivor_builder(survivor, expense_mode))
    deceased = "husband" if survivor == "wife" else "wife"
    survivor_years = [record for record in recorder.years if not record[2 if deceased == "husband" else 3]]
    assert survivor_years, "the scenario must reach survivor years"
    # The survivor owns all remaining income, including income from the deceased spouse's account.
    for detail, snapshot, husband_alive, wife_alive in survivor_years:
        assert amount_total(snapshot, deceased) == 0.0
        assert amount_total(snapshot, survivor) > 0.0
    taxable_draws = 0.0
    for detail, snapshot, husband_alive, wife_alive in recorder.years:
        taxable_draws += detail.husband_taxable_hsa + detail.wife_taxable_hsa
        taxable_draws += detail.wife_traditional_distributions - snapshot.wife_traditional_distributions
        taxable_draws += detail.husband_traditional_distributions - snapshot.husband_traditional_distributions
    assert taxable_draws > 0.0, "the scenario must make taxable portfolio draws"
    if expense_mode:
        assert np.any(core["emergency_pre_tax_used"] > 0.0)
        accepted = 0.0
        for flag, predicted, actual in recorder.reconciled:
            if flag:
                accepted += amount_total(actual)
        assert accepted > 0.0, "a tax-funding prediction must be accepted with a taxable draw"


@pytest.mark.parametrize("survivor", ["wife", "husband"])
def test_survivor_owns_investment_income_whichever_account_holds_the_surplus(monkeypatch, survivor):
    # Expense-mode surpluses continue after the first death and, since SURV-01, reach only the survivor's portfolio.
    # The deceased owns nothing; the contract check asserts this for every evaluation.
    def build():
        case = make_execution_case(num_sims=1, always_use_expense_mode=True)
        if survivor == "husband":
            case["husband"].modeled_death_age = 90
            case["wife"].modeled_death_age = 68
        return run_pipeline(**case)["core"]

    core, recorder = compare_enabled_and_disabled(monkeypatch, build)
    survivor_years = 0
    for detail, snapshot, husband_alive, wife_alive in recorder.years:
        if not (husband_alive and wife_alive):
            survivor_years += 1
            assert snapshot.husband_qualified_dividends + snapshot.wife_qualified_dividends > 0.0
    assert survivor_years > 0


def test_single_household_owner_detail_is_husband_only(monkeypatch):
    builder = execution_builder(num_sims=1, second_person_enabled=False, tax_filing_status="Single",
                                always_use_expense_mode=True)
    core, recorder = compare_enabled_and_disabled(monkeypatch, builder)
    for detail, snapshot, husband_alive, wife_alive in recorder.years:
        assert amount_total(detail, "wife") == 0.0


def test_monte_carlo_paths_share_run_caches_without_sharing_owner_detail(monkeypatch):
    builder = execution_builder(num_sims=3, results_mode="risk_analysis", risk_analysis_mode="monte_carlo",
                                always_use_expense_mode=True)
    core, recorder = compare_enabled_and_disabled(monkeypatch, builder)
    # Paths share the run-wide fixed income cache, yet each path and year owns distinct detail.
    years = len(recorder.years) // 3
    assert len(recorder.years) == 3 * years
    for year in range(years):
        snapshots = [recorder.years[path * years + year][1] for path in range(3)]
        for snapshot in snapshots[1:]:
            assert snapshot.husband_gross_ss == snapshots[0].husband_gross_ss
            assert snapshot.wife_pension == snapshots[0].wife_pension
            assert snapshot.wife_taxable_special_income == snapshots[0].wife_taxable_special_income
    # Starting balances are shared; after the first year each path's investment income follows its own returns.
    for year in range(1, years):
        investment = set()
        for path in range(3):
            snapshot = recorder.years[path * years + year][1]
            investment.add(snapshot.husband_qualified_dividends + snapshot.wife_qualified_dividends)
        assert len(investment) == 3, "investment income must be path-specific"


def withdrawal_closure_builder():
    # Withdrawal mode, married, RMD age. The husband's large Roth conversion creates taxes the household cannot pay
    # from cash, so the closure draws post-tax, then pre-tax owned 1:3 by husband and wife, then Roth.
    expenses = DynamicExpenses()
    expenses.add_expense(2027, 10_000)
    config = make_simulation(
        years_to_simulate=3, second_person_enabled=True, include_rmd=True, calculate_income_taxes=True,
        calculate_state_taxes=True, state_of_residence="CO", always_use_expense_mode=False,
        market_period_selection=make_market_period_selection(inflation=2.5, correlation_matrix=LEGACY_DEFAULT_CORRELATIONS),
        roth_flows=[flow("roth_conversion", 150_000, 73, 73)], retirement_withdraw_mode="Off")
    return run_pipeline(make_portfolio(cash_pre=200_000, cash_post=2_000, cash_roth=15_000),
                        make_portfolio(cash_pre=150_000, cash_roth=5_000, hsa_cash=3_000),
                        make_person(age=72, retire_age=60), make_person(age=70, retire_age=60), expenses,
                        config)["core"]


def test_withdrawal_mode_tax_funding_prediction_matches_actual_owners(monkeypatch):
    core, recorder = compare_enabled_and_disabled(monkeypatch, withdrawal_closure_builder)
    accepted = []
    for item in recorder.reconciled:
        if item[0] and amount_total(item[2]) > 0.0:
            accepted.append(item)
    assert accepted, "the closure must draw taxable funds"
    for flag, predicted, actual in accepted:
        assert actual.husband_traditional > 0.0
        assert actual.wife_traditional > 0.0


def qcd_builder():
    case = build_case("s3_expenses")
    case["sim_config"].qcd_settings["husband"].update(enabled=True, amount=5_000.0)
    return run_pipeline(**case)["core"]


def test_taxable_rmd_ownership_excludes_qcds_and_each_year_starts_fresh(monkeypatch):
    core, recorder = compare_enabled_and_disabled(monkeypatch, qcd_builder)
    assert np.any(core["qcd_husband"][0, 1:] > 0.0)
    assert len(recorder.years) == core["taxable_rmd_husband"].shape[1] - 1
    for year, record in enumerate(recorder.years, start=1):
        snapshot = record[1]
        assert snapshot.husband_traditional_distributions == core["taxable_rmd_husband"][0, year]
        assert snapshot.wife_traditional_distributions == core["taxable_rmd_wife"][0, year]
        assert snapshot.husband_roth_conversion == core["roth_conversions"][0, year]


@pytest.mark.parametrize("name", CASES)
def test_reference_cases_are_unchanged_by_owner_detail(monkeypatch, name):
    # The approved references themselves are compared, unchanged, by test_numerical_references.py.
    def build():
        return run_case(name)[0]

    core, recorder = compare_enabled_and_disabled(monkeypatch, build)
