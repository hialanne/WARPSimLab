
from src.warpsimlab.sim.simulationObject import PathContext, SimData, RunContext, YearResult
from src.warpsimlab.sim.simulationObject import RunContext

from types import SimpleNamespace

import pytest

from tests.architectural_helpers import make_simulation


def _config(**overrides):
    values = dict(
        qcd_settings=make_simulation().qcd_settings,
        calculate_income_taxes=True,
        calculate_payroll_taxes=False,
        calculate_state_taxes=False,
        use_fund_expenses=False,
        fund_expense=0.0,
        rebalance_every_year=False,
        post_tax_equity_dividend_yield=0.0,
        include_rmd=True,
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def _portfolio(pre_tax=100.0):
    return SimpleNamespace(total_value=pre_tax, total_value_pre=pre_tax, total_value_post=0.0, eq_post=0.0, bd_post=0.0, cs_post=0.0)


def _income(total=0.0, husband=0.0, wife=0.0, rmd=0.0):
    return {
        "total": total,
        "by_class": {
            "work": 0.0,
            "pension": 0.0,
            "annuity": 0.0,
            "ss": 0.0,
            "rmd": rmd,
            "withdrawal": 0.0,
            "tax_funding_withdrawal": 0.0,
            "bond_interest": 0.0,
            "cash_interest": 0.0,
            "qualified_equity_distributions": 0.0,
            "special_income": 0.0,
            "roth_conversion": 0.0,
        },
        "taxable_special_income": 0.0,
        "non_taxable_special_income": 0.0,
        "non_taxable_income": 0.0,
        "by_person": {"husband": husband, "wife": wife},
        "work_by_person": {"husband": 0.0, "wife": 0.0},
    }


def _requested(mod, *, contribution=0.0, conversion_h=0.0, conversion_w=0.0):
    return {
        mod.rothEngine.ROTH_CONVERSION: {
            "husband": conversion_h,
            "wife": conversion_w,
            "total": conversion_h + conversion_w,
        },
        "requested_contribution_total": contribution,
    }


def _funded(total=0.0):
    return {"total": total}


def _sim_data(cfg, path_context, **run_values):
    """Contexts as run_sim_core prepares them, with scheduled Roth processing active in years 0-1.

    Most tests replace the RMD engine, so every owner is RMD-eligible unless a test supplies start ages; the
    start-age tests cover eligibility at and below the boundary.
    """
    run_values.setdefault("husband_rmd_start_age", 0)
    run_values.setdefault("wife_rmd_start_age", 0)
    run_context = RunContext(post_tax_equity_dividend_yield_normalized=cfg.post_tax_equity_dividend_yield, roth_flows_active=True,
                             zero_funded_roth_contributions=_funded(), **run_values)
    path_context.roth_active_years = [True, True]
    # Empty per-year caches, as the engine initializers prepare them for a fresh path.
    path_context.contribution_year_cache = [None, None]
    path_context.income_year_cache = [None, None]
    path_context.expense_year_cache = [None, None]
    path_context.medicare_cost_year_cache = [None, None]
    return SimData(cfg, run_context, path_context)


def _zero_irmaa():
    return {
        "husband": 0.0,
        "wife": 0.0,
        "total": 0.0,
        "lookback_magi": 0.0,
        "lookback_available": True,
    }


def _patch_common(monkeypatch, mod):
    monkeypatch.setattr(mod.withdrawalEngine, "calculate_rmds", lambda *a, **k: 0.0)
    monkeypatch.setattr(mod.incomeEngine, "calculate_income_breakdown", lambda *a, **k: _income())
    monkeypatch.setattr(
        mod.portfolioEngine,
        "estimate_household_post_tax_income_components",
        lambda *a, **k: (0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
    )
    monkeypatch.setattr(
        mod.rothEngine,
        "prepare_requested_roth_flows",
        lambda **k: _requested(mod),
    )
    monkeypatch.setattr(
        mod.rothEngine,
        "apply_roth_conversions",
        lambda **k: {"husband": 0.0, "wife": 0.0, "total": 0.0},
    )
    monkeypatch.setattr(
        mod.taxEngine,
        "calculate_employee_payroll_tax_split",
        lambda **k: (0.0, 0.0, 0.0, 0.0),
    )
    monkeypatch.setattr(
        mod.withdrawalEngine,
        "calculate_retirement_withdrawal",
        lambda *a, **k: {
            "total": 30.0,
            "scheduled": 30.0,
            "qcd": 0.0,
            "real_estate": 0.0,
            "rmd": 0.0,
            "pre_tax": 20.0,
            "post_tax": 10.0,
            "roth": 0.0,
            "hsa": 0.0,
            "uncovered": 0.0,
            "by_person": {"husband": 30.0, "wife": 0.0},
            "rmd_by_person": {"husband": 0.0, "wife": 0.0},
        },
    )
    monkeypatch.setattr(
        mod.rothEngine,
        "resolve_contribution_shortfall",
        lambda **k: {"funded_contributions": _funded(), "remaining_uncovered": 0.0},
    )
    monkeypatch.setattr(
        mod.rothEngine,
        "separate_retirement_contribution_funding",
        lambda **k: {"household": 30.0, "husband": 30.0, "wife": 0.0},
    )
    monkeypatch.setattr(
        mod.taxEngine,
        "calculate_total_income_tax_split",
        lambda **k: (0.0, 0.0, 0.0, 0.0, 0.0),
    )
    monkeypatch.setattr(
        mod.taxEngine,
        "get_federal_ordinary_bracket_context",
        lambda *a, **k: {
            "taxable_ordinary_income": 0.0,
            "lower_threshold": 0.0,
            "upper_threshold": 0.0,
        },
    )
    monkeypatch.setattr(
        mod.rothEngine,
        "deposit_funded_roth_contributions",
        lambda **k: {"husband": 0.0, "wife": 0.0, "total": k["funded_contributions"]["total"]},
    )
    monkeypatch.setattr(mod.portfolioEngine, "apply_total_returns_and_fund_expenses", lambda *a, **k: 0.0)
    monkeypatch.setattr(mod.portfolioEngine, "rebalance", lambda *a, **k: None)
    monkeypatch.setattr(
        mod.taxEngine,
        "allocate_tax_proportionally_couple",
        lambda total, h, w: (total * h / (h + w), total * w / (h + w)),
    )
    monkeypatch.setattr(
        mod.medicareEngine,
        "calculate_household_medicare_cost",
        lambda *a, **k: {"husband": 0.0, "wife": 0.0, "total": 0.0},
    )

@pytest.fixture
def mod():
    from src.warpsimlab.sim import run_sim_core_withdrawals as mod
    return mod


def test_withdrawal_year_reserves_rmd_before_roth_conversion(mod, monkeypatch):
    path_context = PathContext()
    _patch_common(monkeypatch, mod)

    h_port = _portfolio(100.0)
    seen = {}

    monkeypatch.setattr(
        mod.withdrawalEngine,
        "calculate_rmds",
        lambda port, *a, **k: 30.0,
    )
    monkeypatch.setattr(
        mod.incomeEngine,
        "calculate_income_breakdown",
        lambda h, w, ha, wa, rmd_h, rmd_w, year, h_alive, w_alive, cfg, run_context=None, *, path_context=None, use_year_cache=False, state_income=None:
            _income(rmd_h, rmd_h, 0.0, rmd_h),
    )
    monkeypatch.setattr(
        mod.rothEngine,
        "prepare_requested_roth_flows",
        lambda **k: _requested(mod, conversion_h=90.0),
    )

    def apply_conversions(**kwargs):
        seen["requested"] = kwargs["requested_flows"][mod.rothEngine.ROTH_CONVERSION].copy()
        return {
            "husband": seen["requested"]["husband"],
            "wife": 0.0,
            "total": seen["requested"]["husband"],
        }

    monkeypatch.setattr(mod.rothEngine, "apply_roth_conversions", apply_conversions)

    def retirement_withdrawal(*args, **kwargs):
        seen["rmd_h"] = kwargs["rmd_h"]
        return {
            "total": 30.0,
            "scheduled": 30.0,
            "real_estate": 0.0,
            "rmd": 30.0,
            "qcd": 0.0,
            "pre_tax": 0.0,
            "post_tax": 0.0,
            "roth": 0.0,
            "hsa": 0.0,
            "uncovered": 0.0,
            "by_person": {"husband": 30.0, "wife": 0.0},
            "rmd_by_person": {"husband": 30.0, "wife": 0.0},
        }

    monkeypatch.setattr(
        mod.withdrawalEngine,
        "calculate_retirement_withdrawal",
        retirement_withdrawal,
    )
    monkeypatch.setattr(
        mod.rothEngine,
        "separate_retirement_contribution_funding",
        lambda **k: {"household": 0.0, "husband": 0.0, "wife": 0.0},
    )

    result = YearResult()
    mod.simulate_withdrawal_year(
        h_port,
        _portfolio(),
        SimpleNamespace(),
        SimpleNamespace(),
        _sim_data(_config(), path_context),
        1,
        {"year": 1, "payroll_tax_result": None},
        75,
        0,
        {"eq": 0.0, "bd": 0.0, "cs": 0.0, "re": 0.0},
        False,
        True,
        False,
        _zero_irmaa(),
        result)

    assert seen["requested"]["husband"] == pytest.approx(70.0)
    assert seen["requested"]["total"] == pytest.approx(70.0)
    assert seen["rmd_h"] == pytest.approx(30.0)
    assert result.rmd_h == pytest.approx(30.0)
    assert result.income["by_class"]["withdrawal"] == pytest.approx(0.0)


def test_withdrawal_year_reports_spendable_strategy_cash_not_gross_distribution(mod, monkeypatch):
    path_context = PathContext()
    _patch_common(monkeypatch, mod)

    monkeypatch.setattr(
        mod.withdrawalEngine,
        "calculate_rmds",
        lambda *a, **k: 10.0,
    )
    monkeypatch.setattr(
        mod.incomeEngine,
        "calculate_income_breakdown",
        lambda h, w, ha, wa, rmd_h, rmd_w, year, h_alive, w_alive, cfg, run_context=None, *, path_context=None, use_year_cache=False, state_income=None:
            _income(10.0, 10.0, 0.0, 10.0),
    )
    monkeypatch.setattr(
        mod.rothEngine,
        "prepare_requested_roth_flows",
        lambda **k: _requested(mod, contribution=20.0),
    )
    monkeypatch.setattr(
        mod.withdrawalEngine,
        "calculate_retirement_withdrawal",
        lambda *a, **k: {
            "total": 80.0,
            "scheduled": 60.0,
            "real_estate": 0.0,
            "rmd": 10.0,
            "qcd": 0.0,
            "pre_tax": 0.0,
            "post_tax": 70.0,
            "roth": 0.0,
            "hsa": 0.0,
            "uncovered": 0.0,
            "by_person": {"husband": 80.0, "wife": 0.0},
            "rmd_by_person": {"husband": 10.0, "wife": 0.0},
        },
    )
    monkeypatch.setattr(
        mod.rothEngine,
        "resolve_contribution_shortfall",
        lambda **k: {
            "funded_contributions": _funded(20.0),
            "remaining_uncovered": 0.0,
        },
    )

    def separate(**kwargs):
        contribution = kwargs["actual_contribution_total"]
        return {
            "household": 70.0 - contribution,
            "husband": 70.0 - contribution,
            "wife": 0.0,
        }

    monkeypatch.setattr(
        mod.rothEngine,
        "separate_retirement_contribution_funding",
        separate,
    )

    result = YearResult()
    mod.simulate_withdrawal_year(
        _portfolio(),
        _portfolio(),
        SimpleNamespace(),
        SimpleNamespace(),
        _sim_data(_config(calculate_income_taxes=False), path_context),
        1,
        {"year": 1, "payroll_tax_result": None},
        75,
        0,
        {"eq": 0.0, "bd": 0.0, "cs": 0.0, "re": 0.0},
        False,
        True,
        False,
        _zero_irmaa(),
        result)

    assert result.income["by_class"]["rmd"] == pytest.approx(10.0)
    assert result.income["by_class"]["withdrawal"] == pytest.approx(50.0)
    assert result.income["by_class"]["tax_funding_withdrawal"] == pytest.approx(0.0)
    assert result.income["total"] == pytest.approx(60.0)
    # The gross 80.0 leaves the portfolio, including the 20.0 redirected to the Roth contribution.
    assert (result.portfolio_withdrawals, result.savings_deposits) == (80.0, 0.0)


def test_withdrawal_year_redirects_roth_contribution_cash_to_taxes_first(mod, monkeypatch):
    path_context = PathContext()
    _patch_common(monkeypatch, mod)

    monkeypatch.setattr(
        mod.rothEngine,
        "prepare_requested_roth_flows",
        lambda **k: _requested(mod, contribution=20.0),
    )
    monkeypatch.setattr(
        mod.withdrawalEngine,
        "calculate_retirement_withdrawal",
        lambda *a, **k: {
            "total": 20.0,
            "scheduled": 0.0,
            "qcd": 0.0,
            "real_estate": 0.0,
            "rmd": 0.0,
            "pre_tax": 0.0,
            "post_tax": 20.0,
            "roth": 0.0,
            "hsa": 0.0,
            "uncovered": 0.0,
            "by_person": {"husband": 20.0, "wife": 0.0},
            "rmd_by_person": {"husband": 0.0, "wife": 0.0},
        },
    )

    resolve_calls = []

    def resolve(**kwargs):
        resolve_calls.append(kwargs["uncovered_amount"])
        total = 20.0 if len(resolve_calls) == 1 else 10.0
        return {
            "funded_contributions": _funded(total),
            "remaining_uncovered": 0.0,
        }

    monkeypatch.setattr(mod.rothEngine, "resolve_contribution_shortfall", resolve)
    monkeypatch.setattr(
        mod.rothEngine,
        "separate_retirement_contribution_funding",
        lambda **k: {
            "household": 20.0 - k["actual_contribution_total"],
            "husband": 20.0 - k["actual_contribution_total"],
            "wife": 0.0,
        },
    )
    monkeypatch.setattr(
        mod.taxEngine,
        "calculate_total_income_tax_split",
        lambda **k: (10.0, 0.0, 0.0, 10.0, 0.0),
    )

    closure_calls = []
    monkeypatch.setattr(mod.withdrawalEngine, "_withdraw_cash_by_order", lambda h, w, amount, cfg: closure_calls.append(amount))

    result = YearResult()
    mod.simulate_withdrawal_year(
        _portfolio(),
        _portfolio(),
        SimpleNamespace(),
        SimpleNamespace(),
        _sim_data(_config(), path_context),
        1,
        {"year": 1, "payroll_tax_result": None},
        75,
        0,
        {"eq": 0.0, "bd": 0.0, "cs": 0.0, "re": 0.0},
        False,
        True,
        False,
        _zero_irmaa(),
        result)

    assert resolve_calls == pytest.approx([0.0, 10.0])
    assert result.funded_roth_contributions["total"] == pytest.approx(10.0)
    assert result.income["by_class"]["withdrawal"] == pytest.approx(10.0)
    # The 10.0 released from the contribution exactly pays the 10.0 tax: no CF-01 closure withdrawal is needed.
    assert closure_calls == []
    assert (result.final_tax_delta, result.final_tax_delta_uncovered, result.funding_gap) == (0.0, 0.0, 0.0)


def _funding_portfolio(post=0.0, pre=0.0, roth=0.0, hsa=0.0, real_estate=0.0):
    return SimpleNamespace(total_value=post + pre + roth + hsa, total_value_post=post, total_value_pre=pre,
                           total_value_roth=roth, total_value_hsa=hsa, re_post=real_estate)


def _patch_closure(monkeypatch, mod, *, balances, by_person=None):
    """20,000 of taxable pension cash against 30,000 + 25% of ordinary income above 20,000 of tax: a 10,000 shortfall.

    The closure draws the household balances (post, pre, Roth, HSA) in order. by_person splits each draw between
    husband and wife in fixed proportions. Returns the recorded tax and closure calls.
    """
    tax_calls = []
    closure_calls = []

    def pension_income(*a, **k):
        income = _income(20_000.0, 20_000.0)
        income["by_class"]["pension"] = 20_000.0
        return income

    # The core calls with keywords and the funding solver positionally: mirror the production signature.
    def tax_split(ordinary_income, qualified_equity_distributions, year_cache, sim_config, run_context=None, *,
                  gross_social_security, tax_exempt_interest, state_income=None, trial_draw=None):
        tax_calls.append(ordinary_income)
        tax = 30_000.0 + 0.25 * max(ordinary_income - 20_000.0, 0.0)
        return tax, 0.0, 0.0, tax, 0.25

    def withdraw_by_order(h_port, w_port, amount, sim_config, state_draw=None):
        closure_calls.append(amount)
        result = {"total": 0.0, "pre_tax": 0.0, "post_tax": 0.0, "roth": 0.0, "hsa": 0.0, "real_estate": 0.0, "uncovered": 0.0}
        remaining = amount
        for key, available in zip(("post_tax", "pre_tax", "roth", "hsa"), balances):
            take = min(remaining, available)
            result[key] = take
            result["total"] += take
            remaining -= take
        result["uncovered"] = remaining
        share = 1.0 if by_person is None else by_person
        result["by_person"] = {"husband": result["total"] * share, "wife": result["total"] * (1.0 - share)}
        return result

    monkeypatch.setattr(mod.incomeEngine, "calculate_income_breakdown", pension_income)
    no_contribution_cash = {"household": 0.0, "husband": 0.0, "wife": 0.0}
    monkeypatch.setattr(mod.rothEngine, "separate_retirement_contribution_funding", lambda **k: no_contribution_cash)
    monkeypatch.setattr(mod.withdrawalEngine, "calculate_retirement_withdrawal", lambda *a, **k: {
        "total": 0.0, "scheduled": 0.0, "rmd": 0.0, "qcd": 0.0, "pre_tax": 0.0, "post_tax": 0.0, "roth": 0.0, "hsa": 0.0,
        "real_estate": 0.0, "uncovered": 0.0,
        "by_person": {"husband": 0.0, "wife": 0.0}, "rmd_by_person": {"husband": 0.0, "wife": 0.0}})
    monkeypatch.setattr(mod.taxEngine, "calculate_total_income_tax_split", tax_split)
    monkeypatch.setattr(mod.withdrawalEngine, "_withdraw_cash_by_order", withdraw_by_order)
    return tax_calls, closure_calls


def _run_withdrawal_year(mod, h_port, w_port=None, second_person_enabled=False):
    result = YearResult()
    mod.simulate_withdrawal_year(h_port, w_port if w_port is not None else _funding_portfolio(), SimpleNamespace(),
                                 SimpleNamespace(), _sim_data(_config(), PathContext()), 1,
                                 {"year": 1, "filing_status_single": True, "payroll_tax_result": None}, 75, 75, {"eq": 0.0, "bd": 0.0, "cs": 0.0, "re": 0.0}, second_person_enabled, True,
                                 second_person_enabled, _zero_irmaa(), result)
    return result


def test_withdrawal_year_funds_tax_shortfall_from_pre_tax_then_roth_by_source(mod, monkeypatch):
    # The first 10,000 trial is all pre-tax (2,500 of tax); extrapolating 25% overshoots into tax-free Roth, and
    # the fixed point closes at 12,500: 10,000 pre-tax and 2,500 Roth.
    _patch_common(monkeypatch, mod)
    balances = (0.0, 10_000.0, 100_000.0, 0.0)
    tax_calls, closure_calls = _patch_closure(monkeypatch, mod, balances=balances)
    result = _run_withdrawal_year(mod, _funding_portfolio(*balances))
    # Baseline and one taxable trial (the Roth interval reuses it). The accepted trial matches the posted draw, so its
    # tax result is posted without a final evaluation.
    assert tax_calls == pytest.approx([20_000.0, 30_000.0])
    assert closure_calls == pytest.approx([12_500.0])
    assert result.income["by_class"]["withdrawal"] == 0.0
    assert result.income["by_class"]["tax_funding_withdrawal"] == pytest.approx(12_500.0)
    assert result.income["total"] == pytest.approx(32_500.0)
    assert result.pre_tax_withdrawal == pytest.approx(10_000.0)
    assert result.wd_roth == pytest.approx(2_500.0)
    assert result.wd_hsa == 0.0
    assert result.total_tax == pytest.approx(32_500.0)
    assert result.final_tax_delta == pytest.approx(2_500.0)
    assert result.final_tax_delta_deducted == pytest.approx(2_500.0)
    assert result.final_tax_delta_uncovered == 0.0
    assert result.funding_gap == 0.0
    assert result.magi == pytest.approx(30_000.0)


def test_withdrawal_year_passes_benefits_to_every_tax_evaluation_and_reports_final_agi(mod, monkeypatch):
    # The 20,000 of income is 12,000 of pension and 8,000 of benefits; the closure is as in the pre-tax-then-Roth
    # test (10,000 pre-tax, 2,500 Roth). Final ordinary income 30,000 is 22,000 excluding benefits: provisional
    # income 26,000 and taxable SS 0.5 * 1,000 = 500, so final AGI is 22,500, not the 30,000 gross figure.
    _patch_common(monkeypatch, mod)
    balances = (0.0, 10_000.0, 100_000.0, 0.0)
    tax_calls, closure_calls = _patch_closure(monkeypatch, mod, balances=balances)

    def income_with_benefits(*a, **k):
        income = _income(20_000.0, 20_000.0)
        income["by_class"]["pension"] = 12_000.0
        income["by_class"]["ss"] = 8_000.0
        return income

    monkeypatch.setattr(mod.incomeEngine, "calculate_income_breakdown", income_with_benefits)
    patched = mod.taxEngine.calculate_total_income_tax_split
    seen = []

    def spy(ordinary_income, qualified_equity_distributions, year_cache, sim_config, run_context=None, *,
            gross_social_security, tax_exempt_interest, state_income=None, trial_draw=None):
        seen.append((gross_social_security, tax_exempt_interest))
        return patched(ordinary_income, qualified_equity_distributions, year_cache, sim_config, run_context,
                       gross_social_security=gross_social_security, tax_exempt_interest=tax_exempt_interest,
                       state_income=state_income, trial_draw=trial_draw)

    monkeypatch.setattr(mod.taxEngine, "calculate_total_income_tax_split", spy)
    result = _run_withdrawal_year(mod, _funding_portfolio(*balances))
    # The accepted trial matches the posted draw, so its tax result is posted without a final evaluation.
    assert tax_calls == pytest.approx([20_000.0, 30_000.0])
    assert closure_calls == pytest.approx([12_500.0])
    assert seen == [(8_000.0, 0.0)] * 2
    assert result.taxable_social_security == pytest.approx(500.0)
    assert result.federal_agi == pytest.approx(22_500.0)
    assert result.magi == pytest.approx(22_500.0)


def test_withdrawal_year_funds_tax_shortfall_from_taxable_hsa(mod, monkeypatch):
    # A constant 25% rate: 10,000 / 0.75 = 13,333.33, all taxable HSA.
    _patch_common(monkeypatch, mod)
    balances = (0.0, 0.0, 0.0, 100_000.0)
    tax_calls, closure_calls = _patch_closure(monkeypatch, mod, balances=balances)
    result = _run_withdrawal_year(mod, _funding_portfolio(*balances))
    assert closure_calls == pytest.approx([40_000.0 / 3.0])
    assert result.wd_hsa == pytest.approx(40_000.0 / 3.0)
    assert result.taxable_hsa_withdrawal == pytest.approx(40_000.0 / 3.0)
    assert result.final_tax_delta_deducted == pytest.approx(10_000.0 / 3.0)
    assert result.final_tax_delta_uncovered == 0.0
    assert result.funding_gap == 0.0
    assert result.magi == pytest.approx(20_000.0 + 40_000.0 / 3.0)


def test_withdrawal_year_insufficient_assets_count_unpaid_tax_once(mod, monkeypatch):
    # All 4,000 of pre-tax is withdrawn and adds 1,000 of tax: 31,000 - 20,000 - 4,000 = 7,000 stays unpaid.
    # The incremental tax report is capped at the 1,000 delta; the funding gap carries the full 7,000 once.
    _patch_common(monkeypatch, mod)
    balances = (0.0, 4_000.0, 0.0, 0.0)
    tax_calls, closure_calls = _patch_closure(monkeypatch, mod, balances=balances)
    result = _run_withdrawal_year(mod, _funding_portfolio(*balances))
    assert closure_calls == pytest.approx([4_000.0])
    assert result.income["by_class"]["tax_funding_withdrawal"] == pytest.approx(4_000.0)
    assert result.final_tax_delta == pytest.approx(1_000.0)
    assert result.final_tax_delta_uncovered == pytest.approx(1_000.0)
    assert result.final_tax_delta_deducted == 0.0
    assert result.uncovered_expense == 0.0
    assert result.funding_gap == pytest.approx(7_000.0)


def test_withdrawal_year_reports_a_genuine_tax_shortfall_below_the_convergence_tolerance(mod, monkeypatch):
    # Pre-tax of 13,333.00 is 0.33 short of the 13,333.33 closure: its 3,333.25 of tax leaves 0.25 unpaid. Genuine
    # exhaustion is reported even though 0.25 is inside the $1.00 convergence tolerance.
    _patch_common(monkeypatch, mod)
    balances = (0.0, 13_333.0, 0.0, 0.0)
    tax_calls, closure_calls = _patch_closure(monkeypatch, mod, balances=balances)
    result = _run_withdrawal_year(mod, _funding_portfolio(*balances))
    assert closure_calls[-1] == 13_333.0
    assert result.income["by_class"]["tax_funding_withdrawal"] == 13_333.0
    assert result.final_tax_delta == pytest.approx(3_333.25, rel=0, abs=1e-9)
    assert result.final_tax_delta_uncovered == pytest.approx(0.25, rel=0, abs=1e-9)
    assert result.final_tax_delta_deducted == pytest.approx(3_333.0, rel=0, abs=1e-9)
    assert result.funding_gap == pytest.approx(0.25, rel=0, abs=1e-9)


def test_withdrawal_year_depleted_portfolio_reports_the_whole_tax_shortfall(mod, monkeypatch):
    _patch_common(monkeypatch, mod)
    tax_calls, closure_calls = _patch_closure(monkeypatch, mod, balances=(0.0, 0.0, 0.0, 0.0))
    result = _run_withdrawal_year(mod, _funding_portfolio())
    assert closure_calls == []
    assert tax_calls == pytest.approx([20_000.0])
    assert result.income["by_class"]["tax_funding_withdrawal"] == 0.0
    assert (result.final_tax_delta, result.final_tax_delta_deducted, result.final_tax_delta_uncovered) == (0.0, 0.0, 0.0)
    assert result.funding_gap == pytest.approx(10_000.0)


def test_withdrawal_year_returns_excess_closure_cash_to_each_person_in_proportion(mod, monkeypatch):
    # The solver predicts all-pre-tax funding of 13,333.33, but 1,000 of it comes from post-tax. Tax on the
    # actual 12,333.33 pre-tax is 3,083.33, so 250 of excess cash returns 75% / 25% to husband and wife.
    _patch_common(monkeypatch, mod)
    tax_calls, closure_calls = _patch_closure(monkeypatch, mod, balances=(1_000.0, 100_000.0, 0.0, 0.0), by_person=0.75)
    deposits = []
    monkeypatch.setattr(mod.portfolioEngine, "apply_net_income_single", lambda port, amount: deposits.append((port, amount)))
    h_port = _funding_portfolio(pre=100_000.0)
    w_port = _funding_portfolio()
    result = _run_withdrawal_year(mod, h_port, w_port, True)
    assert closure_calls == pytest.approx([40_000.0 / 3.0])
    assert tax_calls[-1] == pytest.approx(20_000.0 + 37_000.0 / 3.0)
    assert [port for port, amount in deposits] == [h_port, w_port]
    assert [amount for port, amount in deposits] == pytest.approx([187.5, 62.5])
    assert result.income["by_class"]["tax_funding_withdrawal"] == pytest.approx(40_000.0 / 3.0 - 250.0)
    assert result.income["by_person"]["husband"] == pytest.approx(20_000.0 + 10_000.0 - 187.5)
    assert result.income["by_person"]["wife"] == pytest.approx(10_000.0 / 3.0 - 62.5)
    assert result.final_tax_delta_deducted == pytest.approx(9_250.0 / 3.0)
    assert result.final_tax_delta_uncovered == 0.0
    assert result.funding_gap == 0.0


def test_withdrawal_year_accepts_a_positive_residual_within_the_convergence_tolerance(mod, monkeypatch, diagnostic_home):
    # Post 0, pre 6,000, Roth 2,000, then HSA. The first trial's 20% rate underestimates the 25% taxable rate, so
    # fixed-point iteration approaches 12,666.67 from below and stops with a residual of about +0.49.
    _patch_common(monkeypatch, mod)
    balances = (0.0, 6_000.0, 2_000.0, 100_000.0)
    tax_calls, closure_calls = _patch_closure(monkeypatch, mod, balances=balances)
    result = _run_withdrawal_year(mod, _funding_portfolio(*balances))
    assert closure_calls[0] == pytest.approx(38_000.0 / 3.0, rel=0, abs=1.0 / 0.75)
    assert result.final_tax_delta_uncovered == 0.0
    assert result.funding_gap == 0.0


def test_withdrawal_year_applies_total_returns_before_flows_and_rebalances_both_people_last(mod, monkeypatch):
    path_context = PathContext()
    _patch_common(monkeypatch, mod)

    cfg = _config(
        rebalance_every_year=True,
        use_fund_expenses=True,
        fund_expense=0.002,
        post_tax_equity_dividend_yield=0.015,
    )

    h_port, w_port = _portfolio(), _portfolio()
    return_calls = []
    order = []
    withdraw = mod.withdrawalEngine.calculate_retirement_withdrawal

    def apply_returns(port, year_returns, fund_expense):
        order.append(("return", port))
        return_calls.append((year_returns, fund_expense))
        if port is h_port:
            return 3.0
        return 4.0

    def record_withdrawal(*args, **kwargs):
        order.append(("withdrawal", None))
        return withdraw(*args, **kwargs)

    monkeypatch.setattr(mod.portfolioEngine, "apply_total_returns_and_fund_expenses", apply_returns)
    monkeypatch.setattr(mod.withdrawalEngine, "calculate_retirement_withdrawal", record_withdrawal)
    monkeypatch.setattr(mod.portfolioEngine, "rebalance", lambda port, cfg, run_context=None: order.append(("rebalance", port)))

    result = YearResult()
    mod.simulate_withdrawal_year(
        h_port,
        w_port,
        SimpleNamespace(),
        SimpleNamespace(),
        _sim_data(cfg, path_context),
        1,
        {"year": 1, "payroll_tax_result": None},
        75,
        73,
        {"eq": 0.08, "bd": 0.03, "cs": 0.01, "re": 0.04},
        True,
        True,
        True,
        _zero_irmaa(),
        result)

    # Both accounts receive the complete total returns, not a price return net of the 1.5% dividend yield.
    assert return_calls == [({"eq": 0.08, "bd": 0.03, "cs": 0.01, "re": 0.04}, 0.002)] * 2
    assert order == [("return", h_port), ("return", w_port), ("withdrawal", None), ("rebalance", h_port), ("rebalance", w_port)]
    assert result.fund_expenses == pytest.approx(7.0)


@pytest.mark.parametrize("second_person_enabled, husband_alive, wife_alive, expected_owners", [
    (True, True, True, ["husband", "wife"]),
    (False, True, True, ["husband"]),
    (True, False, True, ["wife"]),
    (True, True, False, ["husband"]),
])
@pytest.mark.parametrize("husband_start_age, wife_start_age", [(73, 75), (75, 73)])
def test_withdrawal_year_passes_each_persons_run_rmd_start_age(mod, monkeypatch, second_person_enabled, husband_alive,
                                                          wife_alive, expected_owners, husband_start_age,
                                                          wife_start_age):
    _patch_common(monkeypatch, mod)
    h_port, w_port = _portfolio(), _portfolio()
    seen = []

    # The strict positional signature also rejects the removed person argument.
    def capture(sim_portfolio, age, sim_config, rmd_start_age):
        seen.append((sim_portfolio, age, rmd_start_age))
        return 0.0

    monkeypatch.setattr(mod.withdrawalEngine, "calculate_rmds", capture)
    sim_data = _sim_data(_config(), PathContext(), husband_rmd_start_age=husband_start_age, wife_rmd_start_age=wife_start_age)
    mod.simulate_withdrawal_year(h_port, w_port, SimpleNamespace(), SimpleNamespace(), sim_data, 1, {"year": 1, "payroll_tax_result": None}, 76, 76,
                                {"eq": 0.0, "bd": 0.0, "cs": 0.0, "re": 0.0}, second_person_enabled, husband_alive,
                                wife_alive, _zero_irmaa(), YearResult())
    # Both owners are past either start age; eligibility is covered by the boundary test below.
    expected = dict(husband=(h_port, 76, husband_start_age), wife=(w_port, 76, wife_start_age))
    calls = []
    for owner in expected_owners:
        calls.append(expected[owner])
    assert seen == calls


@pytest.mark.parametrize("include_rmd, husband_age, wife_age, expected_owners", [
    (True, 73, 75, ["husband", "wife"]),
    (True, 72, 74, []),
    (True, 73, 74, ["husband"]),
    (True, 72, 75, ["wife"]),
    (False, 80, 80, []),
])
def test_withdrawal_year_rmd_eligibility_at_and_below_each_start_age(mod, monkeypatch, include_rmd, husband_age, wife_age,
                                                                  expected_owners):
    # Start ages 73 and 75: an owner at the start age is eligible, one year below is not, and disabled RMDs are
    # never calculated. The RMD engine itself returns 0.0 below the start age, so skipping it is exact.
    _patch_common(monkeypatch, mod)
    h_port, w_port = _portfolio(), _portfolio()
    seen = []

    def capture(sim_portfolio, age, sim_config, rmd_start_age):
        seen.append((sim_portfolio, age, rmd_start_age))
        return 10.0

    monkeypatch.setattr(mod.withdrawalEngine, "calculate_rmds", capture)
    sim_data = _sim_data(_config(include_rmd=include_rmd), PathContext(), husband_rmd_start_age=73, wife_rmd_start_age=75)
    result = YearResult()
    mod.simulate_withdrawal_year(h_port, w_port, SimpleNamespace(), SimpleNamespace(), sim_data, 1, {"year": 1, "payroll_tax_result": None}, husband_age, wife_age,
                             {"eq": 0.0, "bd": 0.0, "cs": 0.0, "re": 0.0}, True, True, True, _zero_irmaa(), result)
    expected = dict(husband=(h_port, husband_age, 73), wife=(w_port, wife_age, 75))
    calls = []
    posted = dict(husband=0.0, wife=0.0)
    for owner in expected_owners:
        calls.append(expected[owner])
        posted[owner] = 10.0
    assert seen == calls
    assert (result.rmd_h, result.rmd_w) == (posted["husband"], posted["wife"])


@pytest.mark.parametrize("include_rmd, rmd, qcd, offset, taxable", [
    (False, 0.0, 4_000.0, 0.0, 0.0),
    (True, 1_000.0, 4_000.0, 1_000.0, 0.0),
    (True, 6_000.0, 4_000.0, 4_000.0, 2_000.0),
])
def test_withdrawal_year_qcd_operates_independently_of_rmds(mod, monkeypatch, include_rmd, rmd, qcd, offset, taxable):
    # Only the husband's QCD is enabled. With RMDs disabled the QCD still runs against a zero RMD; a QCD above the
    # RMD offsets all of it; a smaller QCD leaves a taxable remainder.
    _patch_common(monkeypatch, mod)
    h_port, w_port = _portfolio(10_000.0), _portfolio(10_000.0)
    rmd_owners, qcd_calls = [], []

    def rmds(sim_portfolio, age, sim_config, rmd_start_age):
        rmd_owners.append(sim_portfolio)
        if sim_portfolio is h_port:
            return rmd
        return 0.0

    def qcd_engine(sim_portfolio, owner, age, alive, required_rmd, year, sim_config, run_context=None, path_context=None):
        qcd_calls.append((sim_portfolio, owner, required_rmd))
        applied = min(qcd, required_rmd)
        return {"qcd": qcd, "rmd_offset": applied, "taxable_rmd": required_rmd - applied}

    monkeypatch.setattr(mod.withdrawalEngine, "calculate_rmds", rmds)
    monkeypatch.setattr(mod.withdrawalEngine, "calculate_qcd", qcd_engine)
    original = mod.withdrawalEngine.calculate_retirement_withdrawal
    withdrawal_calls = []

    def withdraw(*args, **kwargs):
        withdrawal_calls.append(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(mod.withdrawalEngine, "calculate_retirement_withdrawal", withdraw)
    settings = make_simulation().qcd_settings
    settings["husband"]["enabled"] = True
    sim_data = _sim_data(_config(include_rmd=include_rmd, qcd_settings=settings), PathContext(),
                         husband_rmd_start_age=73, wife_rmd_start_age=73)
    result = YearResult()
    mod.simulate_withdrawal_year(h_port, w_port, SimpleNamespace(), SimpleNamespace(), sim_data, 1, {"year": 1, "payroll_tax_result": None}, 74, 74,
                             {"eq": 0.0, "bd": 0.0, "cs": 0.0, "re": 0.0}, True, True, True, _zero_irmaa(), result)
    expected_rmd_owners = []
    if include_rmd:
        expected_rmd_owners = [h_port, w_port]
    assert rmd_owners == expected_rmd_owners
    # The wife's disabled QCD is never calculated.
    assert qcd_calls == [(h_port, "husband", rmd)]
    assert (result.rmd_h, result.qcd_h, result.qcd_rmd_offset_h, result.taxable_rmd_h) == (rmd, qcd, offset, taxable)
    assert (result.rmd_w, result.qcd_w, result.qcd_rmd_offset_w, result.taxable_rmd_w) == (0.0, 0.0, 0.0, 0.0)
    # The retirement withdrawal receives the same RMD and QCD amounts that are reported.
    assert len(withdrawal_calls) == 1
    assert (withdrawal_calls[0]["rmd_h"], withdrawal_calls[0]["qcd_h"]) == (rmd, qcd)
    assert (withdrawal_calls[0]["rmd_w"], withdrawal_calls[0]["qcd_w"]) == (0.0, 0.0)
