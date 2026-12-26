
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
    return SimpleNamespace(total_value_pre=pre_tax)


def _income(total=100.0, husband=100.0, wife=0.0):
    return {
        "total": total,
        "by_class": {
            "work": total,
            "pension": 0.0,
            "annuity": 0.0,
            "ss": 0.0,
            "rmd": 0.0,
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
        "work_by_person": {"husband": husband, "wife": wife},
    }


def _requested(mod, *, contribution=0.0):
    """Requested Roth flows in the shape prepare_requested_roth_flows returns, with no conversion."""
    return {
        mod.rothEngine.ROTH_CONVERSION: {"husband": 0.0, "wife": 0.0, "total": 0.0},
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
    monkeypatch.setattr(mod.withdrawalEngine, "withdraw_rmds", lambda *a, **k: 0.0)
    monkeypatch.setattr(mod.incomeEngine, "calculate_income_breakdown", lambda *a, **k: _income())
    monkeypatch.setattr(
        mod.portfolioEngine, "estimate_household_post_tax_income_components",
        lambda *a, **k: (0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
    )
    monkeypatch.setattr(mod.incomeEngine, "calculate_pre_tax_401k_contributions", lambda *a, **k: (0.0, 0.0))
    monkeypatch.setattr(mod.incomeEngine, "apply_employee_401k_to_income", lambda *a, **k: None)
    monkeypatch.setattr(mod.portfolioEngine, "apply_pre_tax_contribution", lambda *a, **k: None)
    monkeypatch.setattr(
        mod.hsaEngine, "calculate_hsa_contributions",
        lambda *a, **k: {"employee": 0.0, "employer": 0.0, "total": 0.0},
    )
    monkeypatch.setattr(mod.hsaEngine, "apply_employee_hsa_to_income", lambda *a, **k: None)
    monkeypatch.setattr(mod.hsaEngine, "deposit_hsa_contributions", lambda *a, **k: None)
    monkeypatch.setattr(
        mod.rothEngine, "prepare_requested_roth_flows",
        lambda **k: _requested(mod),
    )
    monkeypatch.setattr(
        mod.rothEngine, "apply_roth_conversions",
        lambda **k: {"husband": 0.0, "wife": 0.0, "total": 0.0},
    )
    monkeypatch.setattr(
        mod.taxEngine, "calculate_employee_payroll_tax_split",
        lambda **k: (0.0, 0.0, 0.0, 0.0),
    )
    monkeypatch.setattr(
        mod.expenseEngine, "calculate_expense_breakdown",
        lambda *a, **k: {"total": 50.0, "hsa_eligible": 0.0, "non_hsa": 50.0},
    )
    monkeypatch.setattr(
        mod.hsaEngine, "pay_qualified_hsa_expenses",
        lambda *a, **k: {"paid": 0.0, "uncovered": 0.0},
    )
    monkeypatch.setattr(
        mod.taxEngine, "calculate_total_income_tax_split",
        lambda **k: (10.0, 0.0, 0.0, 10.0, 0.12),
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
        mod.medicareEngine,
        "calculate_household_medicare_cost",
        lambda *a, **k: {"husband": 0.0, "wife": 0.0, "total": 0.0},
    )

    zero_draw = {
        "post_tax_used": 0.0,
        "pre_tax_used": 0.0,
        "roth_used": 0.0,
        "hsa_used": 0.0,
        "real_estate_used": 0.0,
        "uncovered": 0.0,
    }

    monkeypatch.setattr(mod.portfolioEngine, "apply_net_income_single", lambda *a, **k: dict(zero_draw))
    monkeypatch.setattr(mod.portfolioEngine, "apply_net_income_couple", lambda *a, **k: dict(zero_draw))
    monkeypatch.setattr(
        mod.rothEngine, "resolve_contribution_shortfall",
        lambda **k: {"funded_contributions": _funded(), "remaining_uncovered": 0.0},
    )
    monkeypatch.setattr(mod.portfolioEngine, "deduct_post_tax_amount", lambda *a, **k: 0.0)
    monkeypatch.setattr(
        mod.rothEngine, "deposit_funded_roth_contributions",
        lambda **k: {"husband": 0.0, "wife": 0.0, "total": k["funded_contributions"]["total"]},
    )
    monkeypatch.setattr(mod.portfolioEngine, "apply_total_returns_and_fund_expenses", lambda *a, **k: 0.0)
    # The price-return function serves withdrawal mode only; any expense-mode call would fail.
    monkeypatch.setattr(mod.portfolioEngine, "apply_returns_and_fund_expenses", None)
    monkeypatch.setattr(mod.portfolioEngine, "rebalance", lambda *a, **k: None)
    monkeypatch.setattr(
        mod.taxEngine, "allocate_tax_proportionally_couple",
        lambda total, h, w: (total * h / (h + w), total * w / (h + w)),
    )


@pytest.fixture
def mod():
    from src.warpsimlab.sim import run_sim_core_expenses as mod
    return mod


def test_expense_year_withdraws_each_rmd_once(mod, monkeypatch):
    path_context = PathContext()
    _patch_common(monkeypatch, mod)
    h_port, w_port = _portfolio(), _portfolio()
    calls = []

    monkeypatch.setattr(
        mod.withdrawalEngine,
        "calculate_rmds",
        lambda port, *a, **k: 5.0 if port is h_port else 7.0,
    )
    monkeypatch.setattr(
        mod.withdrawalEngine,
        "withdraw_rmds",
        lambda port, amount: calls.append((port, amount)),
    )
    monkeypatch.setattr(
        mod.incomeEngine,
        "calculate_income_breakdown",
        lambda h, w, ha, wa, rmd_h, rmd_w, year, h_alive, w_alive, cfg, run_context=None, *, path_context=None, use_year_cache=False, state_income=None:
            _income(rmd_h + rmd_w, rmd_h, rmd_w),
    )
    monkeypatch.setattr(
        mod.expenseEngine,
        "calculate_expense_breakdown",
        lambda *a, **k: {"total": 0.0, "hsa_eligible": 0.0, "non_hsa": 0.0},
    )
    monkeypatch.setattr(
        mod.taxEngine,
        "calculate_total_income_tax_split",
        lambda **k: (0.0, 0.0, 0.0, 0.0, 0.0),
    )

    result = YearResult()
    mod.simulate_expense_year(
        h_port,
        w_port,
        SimpleNamespace(),
        SimpleNamespace(),
        SimpleNamespace(),
        _sim_data(_config(), path_context),
        1,
        {"year": 1, "payroll_tax_result": None},
        74,
        72,
        {"eq": 0.0, "bd": 0.0, "cs": 0.0, "re": 0.0},
        True,
        True,
        True,
        1.0,
        _zero_irmaa(),
        result)

    funded_calls = []
    for portfolio, amount in calls:
        if amount != 0:
            funded_calls.append((portfolio, amount))

    assert funded_calls == [(h_port, 5.0), (w_port, 7.0)]
    assert result.rmd_h == pytest.approx(5.0)
    assert result.rmd_w == pytest.approx(7.0)


def _funding_portfolio(post=0.0, pre=0.0, roth=0.0, hsa=0.0, real_estate=0.0):
    return SimpleNamespace(total_value_post=post, total_value_pre=pre, total_value_roth=roth, total_value_hsa=hsa,
                           re_post=real_estate)


def _patch_closure(monkeypatch, mod, *, pre_available, closure_draw=None, second_person_enabled=False, payroll=0.0):
    """Expense 120,000 against 100,000 income; the first deficit uses 5,000 post-tax and 25,000 pre-tax.

    Income tax is 10,000 + 20% of ordinary income above 100,000. Later deficits (the CF-01 closure) draw pre-tax
    up to pre_available, or closure_draw(amount) when given. Returns the recorded tax and net cash calls.
    """
    tax_calls = []
    net_cash_calls = []
    monkeypatch.setattr(mod.incomeEngine, "calculate_income_breakdown", lambda *a, **k: _income(100_000.0, 100_000.0))
    monkeypatch.setattr(mod.expenseEngine, "calculate_expense_breakdown",
                        lambda *a, **k: {"total": 120_000.0, "hsa_eligible": 0.0, "non_hsa": 120_000.0})
    monkeypatch.setattr(mod.taxEngine, "calculate_employee_payroll_tax_split", lambda **k: (0.0, 0.0, 0.0, payroll))

    # The core calls with keywords and the funding solver positionally: mirror the production signature.
    def tax_split(ordinary_income, qualified_equity_distributions, year_cache, sim_config, run_context=None, *,
                  gross_social_security, tax_exempt_interest, state_income=None, trial_draw=None):
        tax_calls.append(ordinary_income)
        tax = 10_000.0 + 0.2 * max(ordinary_income - 100_000.0, 0.0)
        return tax, 0.0, 0.0, tax, 0.2

    # Positional (h_port, [w_port,] net_cash[, state_draw]): locate net_cash by household size.
    def net_income(*args):
        if second_person_enabled:
            net_cash = args[2]
        else:
            net_cash = args[1]
        net_cash_calls.append(net_cash)
        draw = {"post_tax_used": 0.0, "pre_tax_used": 0.0, "roth_used": 0.0, "hsa_used": 0.0, "real_estate_used": 0.0,
                "uncovered": 0.0}
        if len(net_cash_calls) == 1:
            draw.update(post_tax_used=5_000.0, pre_tax_used=25_000.0)
        elif net_cash < 0.0 and closure_draw is not None:
            draw.update(closure_draw(-net_cash))
        elif net_cash < 0.0:
            draw["pre_tax_used"] = min(-net_cash, pre_available)
            draw["uncovered"] = -net_cash - draw["pre_tax_used"]
        return draw

    monkeypatch.setattr(mod.taxEngine, "calculate_total_income_tax_split", tax_split)
    if second_person_enabled:
        monkeypatch.setattr(mod.portfolioEngine, "apply_net_income_couple", net_income)
        monkeypatch.setattr(mod.portfolioEngine, "apply_net_income_single", None)
    else:
        monkeypatch.setattr(mod.portfolioEngine, "apply_net_income_single", net_income)
        monkeypatch.setattr(mod.portfolioEngine, "apply_net_income_couple", None)
    return tax_calls, net_cash_calls


def _run_expense_year(mod, h_port, w_port=None, second_person_enabled=False):
    result = YearResult()
    mod.simulate_expense_year(h_port, w_port if w_port is not None else _funding_portfolio(), SimpleNamespace(), SimpleNamespace(),
                              SimpleNamespace(), _sim_data(_config(), PathContext()), 1,
                              {"year": 1, "filing_status_single": True, "payroll_tax_result": None}, 61, 61, {"eq": 0.0, "bd": 0.0, "cs": 0.0, "re": 0.0}, second_person_enabled, True,
                              second_person_enabled, 1.0, _zero_irmaa(), result)
    return result


@pytest.mark.parametrize("payroll", [0.0, 500.0])
def test_expense_year_funds_incremental_tax_with_one_grossed_up_closure_withdrawal(mod, monkeypatch, payroll):
    # The 25,000 draw adds 5,000 of tax. The closure W = 5,000 + 0.2 * W = 6,250 is found by geometric
    # extrapolation and withdrawn once. Payroll tax is outside the closure and leaves the delta unchanged.
    # The accepted trial matches the posted draw, so its tax result is posted without a final evaluation.
    _patch_common(monkeypatch, mod)
    tax_calls, net_cash_calls = _patch_closure(monkeypatch, mod, pre_available=75_000.0, payroll=payroll)
    result = _run_expense_year(mod, _funding_portfolio(pre=75_000.0))
    assert tax_calls == pytest.approx([100_000.0, 125_000.0, 130_000.0, 131_250.0])
    assert net_cash_calls[1:] == pytest.approx([-6_250.0])
    assert result.emergency_pre_tax_used == pytest.approx(31_250.0)
    assert result.pre_tax_withdrawal == pytest.approx(31_250.0)
    assert result.cash_flow_shortfall == pytest.approx(36_250.0)
    assert result.total_tax == pytest.approx(16_250.0 + payroll)
    assert result.final_tax_delta == pytest.approx(6_250.0)
    assert result.final_tax_delta_deducted == pytest.approx(6_250.0)
    assert result.final_tax_delta_uncovered == 0.0
    assert result.funding_gap == 0.0
    assert result.uncovered_expense == 0.0
    assert result.gross_income == pytest.approx(131_250.0)
    assert result.magi == pytest.approx(131_250.0)


def test_expense_year_closure_withdraws_from_both_people_through_the_household_policy(mod, monkeypatch):
    _patch_common(monkeypatch, mod)
    tax_calls, net_cash_calls = _patch_closure(monkeypatch, mod, pre_available=75_000.0, second_person_enabled=True)
    # Household balances, not one person's, bound the closure: neither portfolio alone holds 6,250.
    result = _run_expense_year(mod, _funding_portfolio(pre=3_000.0), _funding_portfolio(pre=4_000.0), True)
    assert net_cash_calls[1:] == pytest.approx([-6_250.0])
    assert result.final_tax_delta_deducted == pytest.approx(6_250.0)
    assert result.final_tax_delta_uncovered == 0.0


def test_expense_year_insufficient_assets_report_only_the_unpaid_tax(mod, monkeypatch):
    # Only 2,000 of pre-tax remains: it adds 400 of tax, so 5,400 - 2,000 = 3,400 stays unpaid.
    _patch_common(monkeypatch, mod)
    tax_calls, net_cash_calls = _patch_closure(monkeypatch, mod, pre_available=2_000.0)
    result = _run_expense_year(mod, _funding_portfolio(pre=2_000.0))
    assert net_cash_calls[1:] == pytest.approx([-2_000.0])
    assert result.emergency_pre_tax_used == pytest.approx(27_000.0)
    assert result.cash_flow_shortfall == pytest.approx(32_000.0)
    assert result.final_tax_delta == pytest.approx(5_400.0)
    assert result.final_tax_delta_deducted == pytest.approx(2_000.0)
    assert result.final_tax_delta_uncovered == pytest.approx(3_400.0)
    # Counted once: no uncovered expense, so the funding gap is exactly the unpaid tax.
    assert result.uncovered_expense == 0.0
    assert result.funding_gap == pytest.approx(3_400.0)


def test_expense_year_reports_a_genuine_tax_shortfall_below_the_convergence_tolerance(mod, monkeypatch):
    # Pre-tax of 6,249.50 is 0.50 short of the 6,250 closure: it adds 1,249.90 of tax, so 0.40 stays unpaid. Genuine
    # exhaustion is reported even though 0.40 is inside the $1.00 convergence tolerance.
    _patch_common(monkeypatch, mod)
    tax_calls, net_cash_calls = _patch_closure(monkeypatch, mod, pre_available=6_249.5)
    result = _run_expense_year(mod, _funding_portfolio(pre=6_249.5))
    assert net_cash_calls[1:] == pytest.approx([-6_249.5], rel=0, abs=1e-9)
    assert result.final_tax_delta == pytest.approx(6_249.9, rel=0, abs=1e-9)
    assert result.final_tax_delta_deducted == pytest.approx(6_249.5, rel=0, abs=1e-9)
    assert result.final_tax_delta_uncovered == pytest.approx(0.4, rel=0, abs=1e-9)
    assert result.uncovered_expense == 0.0
    assert result.funding_gap == pytest.approx(0.4, rel=0, abs=1e-9)


def test_expense_year_completely_depleted_portfolio_leaves_entire_tax_delta_unfunded(mod, monkeypatch):
    _patch_common(monkeypatch, mod)
    tax_calls, net_cash_calls = _patch_closure(monkeypatch, mod, pre_available=0.0)
    result = _run_expense_year(mod, _funding_portfolio())
    assert net_cash_calls[1:] == []
    assert tax_calls == pytest.approx([100_000.0, 125_000.0])
    assert result.final_tax_delta == pytest.approx(5_000.0)
    assert result.final_tax_delta_deducted == 0.0
    assert result.final_tax_delta_uncovered == pytest.approx(5_000.0)
    assert result.funding_gap == pytest.approx(5_000.0)
    assert result.cash_flow_shortfall == pytest.approx(30_000.0)


@pytest.mark.parametrize("pre_available,funded,uncovered", [(2_000.0, 0.0, 2_400.0), (5_875.0, 700.0, 0.0)])
def test_expense_year_redirects_funded_roth_contributions_to_unpaid_tax(mod, monkeypatch, pre_available, funded, uncovered):
    # A requested 1,000 contribution was reserved from cash. Unpaid tax of 3,400 consumes all of it; unpaid tax
    # of 300 (5,000 + 0.2 * 5,875 - 5,875) leaves 700 to deposit.
    _patch_common(monkeypatch, mod)
    _patch_closure(monkeypatch, mod, pre_available=pre_available)
    deposits = []
    monkeypatch.setattr(mod.rothEngine, "prepare_requested_roth_flows", lambda **k: _requested(mod, contribution=1_000.0))
    monkeypatch.setattr(mod.rothEngine, "resolve_contribution_shortfall",
                        lambda **k: {"funded_contributions": _funded(1_000.0), "remaining_uncovered": 0.0})
    monkeypatch.setattr(mod.rothEngine, "resolve_funded_contributions", lambda requested_flows, funded_total: _funded(funded_total))

    def deposit(**kwargs):
        deposits.append(kwargs["funded_contributions"]["total"])
        return {"total": kwargs["funded_contributions"]["total"]}

    monkeypatch.setattr(mod.rothEngine, "deposit_funded_roth_contributions", deposit)
    result = _run_expense_year(mod, _funding_portfolio(pre=pre_available))
    assert result.funded_roth_contributions["total"] == pytest.approx(funded)
    assert result.final_tax_delta_uncovered == pytest.approx(uncovered)
    assert result.final_tax_delta_deducted == pytest.approx(result.final_tax_delta - uncovered)
    assert result.funding_gap == pytest.approx(uncovered)
    assert deposits == ([pytest.approx(funded)] if funded else [])


def test_expense_year_reconciles_tax_with_the_actual_closure_withdrawal_and_returns_excess_cash(mod, monkeypatch):
    # The portfolio fills the 6,250 request with 250 post-tax and 6,000 pre-tax, unlike the solver's prediction.
    # Tax is recomputed on 6,000: the delta is 6,200, so 50 of excess cash is returned by a deposit.
    _patch_common(monkeypatch, mod)
    tax_calls, net_cash_calls = _patch_closure(monkeypatch, mod, pre_available=75_000.0,
                                               closure_draw=lambda amount: {"post_tax_used": 250.0, "pre_tax_used": amount - 250.0})
    result = _run_expense_year(mod, _funding_portfolio(pre=75_000.0))
    assert tax_calls[-1] == pytest.approx(131_000.0)
    assert net_cash_calls[1:] == pytest.approx([-6_250.0, 50.0])
    assert result.final_tax_delta == pytest.approx(6_200.0)
    assert result.final_tax_delta_deducted == pytest.approx(6_200.0)
    assert result.final_tax_delta_uncovered == 0.0
    assert result.emergency_pre_tax_used == pytest.approx(31_000.0)
    assert result.cash_flow_shortfall == pytest.approx(36_200.0)


def _run_couple_expense_year(mod, h_port, w_port, husband_alive, wife_alive):
    result = YearResult()
    mod.simulate_expense_year(h_port, w_port, SimpleNamespace(), SimpleNamespace(), SimpleNamespace(),
                              _sim_data(_config(), PathContext()), 1,
                              {"year": 1, "filing_status_single": False, "payroll_tax_result": None}, 61, 61,
                              {"eq": 0.0, "bd": 0.0, "cs": 0.0, "re": 0.0}, True, husband_alive, wife_alive, 1.0,
                              _zero_irmaa(), result)
    return result


def _record_deposits(monkeypatch, mod, couple=True):
    """Replace the single deposit policy, and optionally the couple policy, with recorders returning no draw."""
    calls = []
    zero_draw = {"post_tax_used": 0.0, "pre_tax_used": 0.0, "roth_used": 0.0, "hsa_used": 0.0,
                 "real_estate_used": 0.0, "uncovered": 0.0}

    def single(port, net_cash, state_draw=None):
        calls.append(("single", port, net_cash))
        return dict(zero_draw)

    def couple_policy(h_port, w_port, net_cash, state_draw=None):
        calls.append(("couple", None, net_cash))
        return dict(zero_draw)

    monkeypatch.setattr(mod.portfolioEngine, "apply_net_income_single", single)
    if couple:
        monkeypatch.setattr(mod.portfolioEngine, "apply_net_income_couple", couple_policy)
    return calls


@pytest.mark.parametrize("husband_alive, wife_alive, survivor", [(True, True, None), (False, True, "wife"),
                                                                 (True, False, "husband")])
def test_expense_year_deposits_a_couple_surplus_only_into_a_survivors_portfolio(mod, monkeypatch, husband_alive,
                                                                                wife_alive, survivor):
    # SURV-01: 100 of income less 50 of spending and 10 of tax leaves a 40 surplus. While both spouses live the
    # couple policy splits it; after the first death only the survivor's portfolio receives it.
    _patch_common(monkeypatch, mod)
    calls = _record_deposits(monkeypatch, mod)
    h_port, w_port = _funding_portfolio(), _funding_portfolio()
    _run_couple_expense_year(mod, h_port, w_port, husband_alive, wife_alive)
    if survivor is None:
        assert calls == [("couple", None, 40.0)]
    elif survivor == "wife":
        assert calls == [("single", w_port, 40.0)]
    else:
        assert calls == [("single", h_port, 40.0)]


def test_expense_year_returns_excess_tax_funding_cash_only_to_the_survivor(mod, monkeypatch):
    # As in the reconciliation test, the closure overdraws by 50. Draws keep the couple policy after the first
    # death; the excess returns only to the surviving wife's portfolio.
    _patch_common(monkeypatch, mod)
    tax_calls, net_cash_calls = _patch_closure(monkeypatch, mod, pre_available=75_000.0, second_person_enabled=True,
                                               closure_draw=lambda amount: {"post_tax_used": 250.0,
                                                                            "pre_tax_used": amount - 250.0})
    calls = _record_deposits(monkeypatch, mod, couple=False)
    h_port, w_port = _funding_portfolio(pre=75_000.0), _funding_portfolio()
    result = _run_couple_expense_year(mod, h_port, w_port, False, True)
    assert net_cash_calls[1:] == pytest.approx([-6_250.0])
    assert len(calls) == 1
    assert calls[0][1] is w_port
    assert calls[0][2] == pytest.approx(50.0)
    assert result.final_tax_delta_deducted == pytest.approx(6_200.0)
    assert result.cash_flow_shortfall == pytest.approx(36_200.0)


def _spy_social_security_inputs(monkeypatch, mod):
    """Wrap the patched tax split to record the benefit inputs of every evaluation, core and solver alike."""
    patched = mod.taxEngine.calculate_total_income_tax_split
    seen = []

    def spy(ordinary_income, qualified_equity_distributions, year_cache, sim_config, run_context=None, *,
            gross_social_security, tax_exempt_interest, state_income=None, trial_draw=None):
        seen.append((gross_social_security, tax_exempt_interest))
        return patched(ordinary_income, qualified_equity_distributions, year_cache, sim_config, run_context,
                       gross_social_security=gross_social_security, tax_exempt_interest=tax_exempt_interest,
                       state_income=state_income, trial_draw=trial_draw)

    monkeypatch.setattr(mod.taxEngine, "calculate_total_income_tax_split", spy)
    return seen


def test_expense_year_passes_benefits_to_every_tax_evaluation_and_reports_final_agi(mod, monkeypatch):
    # The 100,000 of income includes 30,000 of benefits. Closure and taxes are as in the grossed-up closure test, so
    # final ordinary income is 131,250: 101,250 excluding benefits, provisional income 116,250 and the maximum
    # 25,500 taxable. Final AGI 101,250 + 25,500 = 126,750 reflects the actual closure withdrawal.
    _patch_common(monkeypatch, mod)
    tax_calls, net_cash_calls = _patch_closure(monkeypatch, mod, pre_available=75_000.0)

    def income_with_benefits(*a, **k):
        income = _income(100_000.0, 100_000.0)
        income["by_class"]["work"] = 70_000.0
        income["by_class"]["ss"] = 30_000.0
        return income

    monkeypatch.setattr(mod.incomeEngine, "calculate_income_breakdown", income_with_benefits)
    seen = _spy_social_security_inputs(monkeypatch, mod)
    result = _run_expense_year(mod, _funding_portfolio(pre=75_000.0))
    # Baseline, post-draw and both trials receive the benefits. The accepted trial matches the posted draw, so its
    # tax result is posted without a final evaluation.
    assert tax_calls == pytest.approx([100_000.0, 125_000.0, 130_000.0, 131_250.0])
    assert seen == [(30_000.0, 0.0)] * 4
    assert result.taxable_social_security == pytest.approx(25_500.0)
    assert result.federal_agi == pytest.approx(126_750.0)
    assert result.magi == pytest.approx(126_750.0)


def test_expense_year_unpaid_tax_despite_predicted_assets_is_an_internal_error(mod, monkeypatch, diagnostic_home):
    # The solver predicts 75,000 available, but the portfolio supplies only 3,000 without reporting a shortfall.
    _patch_common(monkeypatch, mod)
    _patch_closure(monkeypatch, mod, pre_available=75_000.0, closure_draw=lambda amount: {"pre_tax_used": 3_000.0})
    with pytest.raises(RuntimeError, match="left unpaid taxes despite available assets"):
        _run_expense_year(mod, _funding_portfolio(pre=75_000.0))


def test_expense_year_distinguishes_qualified_and_taxable_hsa_withdrawals(mod, monkeypatch):
    path_context = PathContext()
    _patch_common(monkeypatch, mod)

    monkeypatch.setattr(
        mod.expenseEngine,
        "calculate_expense_breakdown",
        lambda *a, **k: {"total": 40.0, "hsa_eligible": 15.0, "non_hsa": 25.0},
    )
    monkeypatch.setattr(
        mod.hsaEngine,
        "pay_qualified_hsa_expenses",
        lambda *a, **k: {"paid": 10.0, "uncovered": 5.0},
    )
    monkeypatch.setattr(
        mod.portfolioEngine,
        "apply_net_income_single",
        lambda *a, **k: {
            "post_tax_used": 0.0,
            "pre_tax_used": 0.0,
            "roth_used": 0.0,
            "hsa_used": 4.0,
            "real_estate_used": 0.0,
            "uncovered": 0.0,
        },
    )

    tax_calls = []

    def tax_split(**kwargs):
        tax_calls.append(kwargs["ordinary_income"])
        return 0.0, 0.0, 0.0, 0.0, 0.0

    monkeypatch.setattr(mod.taxEngine, "calculate_total_income_tax_split", tax_split)

    result = YearResult()
    mod.simulate_expense_year(
        _portfolio(),
        _portfolio(),
        SimpleNamespace(),
        SimpleNamespace(),
        SimpleNamespace(),
        _sim_data(_config(calculate_income_taxes=False), path_context),
        1,
        {"year": 1, "payroll_tax_result": None},
        61,
        0,
        {"eq": 0.0, "bd": 0.0, "cs": 0.0, "re": 0.0},
        False,
        True,
        False,
        1.0,
        _zero_irmaa(),
        result)

    assert result.qualified_hsa_withdrawal == pytest.approx(10.0)
    assert result.taxable_hsa_withdrawal == pytest.approx(4.0)
    assert result.wd_hsa == pytest.approx(14.0)
    assert result.gross_income == pytest.approx(104.0)
    assert tax_calls[-1] == pytest.approx(104.0)


def test_expense_year_reduces_roth_contributions_before_reporting_uncovered(mod, monkeypatch):
    path_context = PathContext()
    _patch_common(monkeypatch, mod)

    monkeypatch.setattr(
        mod.rothEngine,
        "prepare_requested_roth_flows",
        lambda **k: _requested(mod, contribution=20.0),
    )
    monkeypatch.setattr(
        mod.taxEngine,
        "calculate_total_income_tax_split",
        lambda **k: (0.0, 0.0, 0.0, 0.0, 0.0),
    )
    monkeypatch.setattr(
        mod.expenseEngine,
        "calculate_expense_breakdown",
        lambda *a, **k: {"total": 100.0, "hsa_eligible": 0.0, "non_hsa": 100.0},
    )
    monkeypatch.setattr(
        mod.portfolioEngine,
        "apply_net_income_single",
        lambda *a, **k: {
            "post_tax_used": 0.0,
            "pre_tax_used": 0.0,
            "roth_used": 0.0,
            "hsa_used": 0.0,
            "real_estate_used": 0.0,
            "uncovered": 12.0,
        },
    )

    seen = {}

    def resolve(**kwargs):
        seen["uncovered_amount"] = kwargs["uncovered_amount"]
        return {
            "funded_contributions": _funded(8.0),
            "remaining_uncovered": 4.0,
        }

    monkeypatch.setattr(mod.rothEngine, "resolve_contribution_shortfall", resolve)

    result = YearResult()
    mod.simulate_expense_year(
        _portfolio(),
        _portfolio(),
        SimpleNamespace(),
        SimpleNamespace(),
        SimpleNamespace(),
        _sim_data(_config(calculate_income_taxes=False), path_context),
        1,
        {"year": 1, "payroll_tax_result": None},
        61,
        0,
        {"eq": 0.0, "bd": 0.0, "cs": 0.0, "re": 0.0},
        False,
        True,
        False,
        1.0,
        _zero_irmaa(),
        result)

    assert seen["uncovered_amount"] == pytest.approx(12.0)
    assert result.funded_roth_contributions["total"] == pytest.approx(8.0)
    assert result.uncovered_expense == pytest.approx(4.0)
    assert result.net_profit == pytest.approx(-8.0)


def test_expense_year_applies_total_returns_before_transactions_and_rebalances_both_people(mod, monkeypatch):
    _patch_common(monkeypatch, mod)
    cfg = _config(rebalance_every_year=True, use_fund_expenses=True, fund_expense=0.002, post_tax_equity_dividend_yield=0.015)
    h_port, w_port = _portfolio(), _portfolio()
    year_returns = {"eq": 0.08, "bd": 0.03, "cs": 0.01, "re": 0.04}
    events = []

    def rmds(port, *args):
        events.append(("rmd requirement", port))
        return 5.0

    def distributions(*args, **kwargs):
        events.append(("distributions", None))
        return 0.0, 0.0, 0.0, 0.0, 0.0, 0.0

    def apply_returns(port, returns, fund_expense):
        assert returns == year_returns
        assert fund_expense == 0.002
        events.append(("returns", port))
        if port is h_port:
            return 3.0
        return 4.0

    def settle(*args):
        events.append(("net cash", None))
        return {"post_tax_used": 0.0, "pre_tax_used": 0.0, "roth_used": 0.0, "hsa_used": 0.0, "real_estate_used": 0.0, "uncovered": 0.0}

    monkeypatch.setattr(mod.withdrawalEngine, "calculate_rmds", rmds)
    monkeypatch.setattr(mod.withdrawalEngine, "withdraw_rmds", lambda port, amount: events.append(("rmd withdrawal", port)))
    monkeypatch.setattr(mod.portfolioEngine, "estimate_household_post_tax_income_components", distributions)
    monkeypatch.setattr(mod.portfolioEngine, "apply_total_returns_and_fund_expenses", apply_returns)
    monkeypatch.setattr(mod.portfolioEngine, "apply_net_income_couple", settle)
    monkeypatch.setattr(mod.portfolioEngine, "rebalance", lambda port, cfg, run_context=None: events.append(("rebalance", port)))
    result = YearResult()
    mod.simulate_expense_year(h_port, w_port, SimpleNamespace(), SimpleNamespace(), SimpleNamespace(), _sim_data(cfg, PathContext()), 1,
                              {"year": 1, "payroll_tax_result": None}, 75, 75, year_returns, True, True, True, 1.0, _zero_irmaa(), result)
    # Requirements and reportable distributions use opening balances; every cash movement follows the annual returns.
    assert events == [("rmd requirement", h_port), ("rmd requirement", w_port), ("distributions", None),
                      ("returns", h_port), ("returns", w_port), ("rmd withdrawal", h_port), ("rmd withdrawal", w_port),
                      ("net cash", None), ("rebalance", h_port), ("rebalance", w_port)]
    assert result.fund_expenses == pytest.approx(7.0)


def test_expense_year_excludes_reinvested_distributions_from_household_cash(mod, monkeypatch):
    # 100 of wages plus 30 of reinvested distributions, 50 of spending and 10 of tax: 130 is taxed and reported, but only
    # 100 - 50 - 10 = 40 is cash. Depositing 70 would count the 30 twice.
    _patch_common(monkeypatch, mod)
    monkeypatch.setattr(mod.portfolioEngine, "estimate_household_post_tax_income_components",
                        lambda *a, **k: (12.0, 8.0, 10.0, 30.0, 30.0, 0.0))
    tax_inputs = []

    def tax_split(**kwargs):
        tax_inputs.append((kwargs["ordinary_income"], kwargs["qualified_equity_distributions"]))
        return 10.0, 0.0, 0.0, 10.0, 0.12

    monkeypatch.setattr(mod.taxEngine, "calculate_total_income_tax_split", tax_split)
    calls = _record_deposits(monkeypatch, mod)
    h_port = _funding_portfolio()
    result = _run_expense_year(mod, h_port)
    assert calls == [("single", h_port, 40.0)]
    assert tax_inputs == [(120.0, 10.0)]
    assert result.gross_income == pytest.approx(130.0)
    assert result.net_profit == pytest.approx(40.0)


@pytest.mark.parametrize("second_person_enabled, husband_alive, wife_alive, expected_owners", [
    (True, True, True, ["husband", "wife"]),
    (False, True, True, ["husband"]),
    (True, False, True, ["wife"]),
    (True, True, False, ["husband"]),
])
@pytest.mark.parametrize("husband_start_age, wife_start_age", [(73, 75), (75, 73)])
def test_expense_year_passes_each_persons_run_rmd_start_age(mod, monkeypatch, second_person_enabled, husband_alive,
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
    mod.simulate_expense_year(h_port, w_port, SimpleNamespace(), SimpleNamespace(), SimpleNamespace(), sim_data, 1, {"year": 1, "payroll_tax_result": None}, 76, 76,
                             {"eq": 0.0, "bd": 0.0, "cs": 0.0, "re": 0.0}, second_person_enabled, husband_alive,
                             wife_alive, 1.0, _zero_irmaa(), YearResult())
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
def test_expense_year_rmd_eligibility_at_and_below_each_start_age(mod, monkeypatch, include_rmd, husband_age, wife_age,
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
    mod.simulate_expense_year(h_port, w_port, SimpleNamespace(), SimpleNamespace(), SimpleNamespace(), sim_data, 1, {"year": 1, "payroll_tax_result": None}, husband_age, wife_age,
                             {"eq": 0.0, "bd": 0.0, "cs": 0.0, "re": 0.0}, True, True, True, 1.0, _zero_irmaa(), result)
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
def test_expense_year_qcd_operates_independently_of_rmds(mod, monkeypatch, include_rmd, rmd, qcd, offset, taxable):
    # Only the husband's QCD is enabled. With RMDs disabled the QCD still runs against a zero RMD; a QCD above the
    # RMD offsets all of it; a smaller QCD leaves a taxable remainder.
    _patch_common(monkeypatch, mod)
    # Actual distributions are capped at the available balance, so hold enough to fund every case.
    h_port, w_port = _portfolio(20_000.0), _portfolio(20_000.0)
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
    withdrawals = []
    monkeypatch.setattr(mod.withdrawalEngine, "withdraw_rmds", lambda port, amount: withdrawals.append((port, amount)))
    settings = make_simulation().qcd_settings
    settings["husband"]["enabled"] = True
    sim_data = _sim_data(_config(include_rmd=include_rmd, qcd_settings=settings), PathContext(),
                         husband_rmd_start_age=73, wife_rmd_start_age=73)
    result = YearResult()
    mod.simulate_expense_year(h_port, w_port, SimpleNamespace(), SimpleNamespace(), SimpleNamespace(), sim_data, 1, {"year": 1, "payroll_tax_result": None}, 74, 74,
                             {"eq": 0.0, "bd": 0.0, "cs": 0.0, "re": 0.0}, True, True, True, 1.0, _zero_irmaa(), result)
    expected_rmd_owners = []
    if include_rmd:
        expected_rmd_owners = [h_port, w_port]
    assert rmd_owners == expected_rmd_owners
    # The wife's disabled QCD is never calculated.
    assert qcd_calls == [(h_port, "husband", rmd)]
    assert (result.rmd_h, result.qcd_h, result.qcd_rmd_offset_h, result.taxable_rmd_h) == (rmd, qcd, offset, taxable)
    assert (result.rmd_w, result.qcd_w, result.qcd_rmd_offset_w, result.taxable_rmd_w) == (0.0, 0.0, 0.0, 0.0)
    # The QCD and any taxable remainder leave the husband's pre-tax account; zero-dollar draws are skipped.
    expected_withdrawals = [(h_port, qcd)]
    if taxable > 0.0:
        expected_withdrawals.append((h_port, taxable))
    assert withdrawals == expected_withdrawals


@pytest.mark.parametrize("available, qcd, taxable", [(10_000.0, 4_000.0, 6_000.0), (7_000.0, 4_000.0, 3_000.0), (4_000.0, 4_000.0, 0.0),
                                                     (0.0, 0.0, 0.0)])
def test_expense_year_caps_each_taxable_rmd_at_the_balance_left_after_the_qcd(mod, monkeypatch, available, qcd, taxable):
    # A 10,000 requirement was set on the opening balance; losses leave only the available amount for QCD plus RMD.
    _patch_common(monkeypatch, mod)
    h_port, w_port = _portfolio(available), _portfolio(available)
    monkeypatch.setattr(mod.withdrawalEngine, "calculate_rmds", lambda *a, **k: 10_000.0)
    monkeypatch.setattr(mod.withdrawalEngine, "calculate_qcd",
                        lambda *a, **k: {"qcd": qcd, "rmd_offset": qcd, "taxable_rmd": 10_000.0 - qcd})
    withdrawals = {"husband": 0.0, "wife": 0.0}

    def withdraw(port, amount):
        if port is h_port:
            withdrawals["husband"] += amount
        else:
            withdrawals["wife"] += amount

    monkeypatch.setattr(mod.withdrawalEngine, "withdraw_rmds", withdraw)
    settings = make_simulation().qcd_settings
    settings["husband"]["enabled"] = True
    settings["wife"]["enabled"] = True
    result = YearResult()
    mod.simulate_expense_year(h_port, w_port, SimpleNamespace(), SimpleNamespace(), SimpleNamespace(),
                              _sim_data(_config(qcd_settings=settings), PathContext()), 1, {"year": 1, "payroll_tax_result": None}, 75, 75,
                              {"eq": 0.0, "bd": 0.0, "cs": 0.0, "re": 0.0}, True, True, True, 1.0, _zero_irmaa(), result)
    assert withdrawals == {"husband": available, "wife": available}
    assert (result.rmd_h, result.rmd_w) == (10_000.0, 10_000.0)
    assert (result.taxable_rmd_h, result.taxable_rmd_w) == (taxable, taxable)
