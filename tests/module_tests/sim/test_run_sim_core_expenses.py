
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


def _funded(total=0.0):
    return {"total": total}


def _sim_data(cfg, path_context, **run_values):
    """Contexts as run_sim_core prepares them, with scheduled Roth processing active in years 0-1."""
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
        lambda **k: {"requested_contribution_total": 0.0},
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
    monkeypatch.setattr(mod.portfolioEngine, "apply_returns_and_fund_expenses", lambda *a, **k: 0.0)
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
        lambda h, w, ha, wa, rmd_h, rmd_w, year, h_alive, w_alive, cfg, run_context=None, *, path_context=None, use_year_cache=False:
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


def test_expense_year_emergency_pre_tax_draw_recomputes_tax_and_is_reported(mod, monkeypatch):
    path_context = PathContext()
    _patch_common(monkeypatch, mod)

    monkeypatch.setattr(
        mod.expenseEngine,
        "calculate_expense_breakdown",
        lambda *a, **k: {"total": 120.0, "hsa_eligible": 0.0, "non_hsa": 120.0},
    )
    monkeypatch.setattr(
        mod.portfolioEngine,
        "apply_net_income_single",
        lambda *a, **k: {
            "post_tax_used": 5.0,
            "pre_tax_used": 25.0,
            "roth_used": 0.0,
            "hsa_used": 0.0,
            "real_estate_used": 0.0,
            "uncovered": 0.0,
        },
    )

    tax_calls = []

    def tax_split(**kwargs):
        tax_calls.append(kwargs["ordinary_income"])
        if len(tax_calls) == 1:
            return 10.0, 0.0, 0.0, 10.0, 0.22
        return 16.0, 0.0, 0.0, 16.0, 0.22

    monkeypatch.setattr(mod.taxEngine, "calculate_total_income_tax_split", tax_split)
    monkeypatch.setattr(mod.portfolioEngine, "deduct_post_tax_amount", lambda *a, **k: 6.0)

    result = YearResult()
    mod.simulate_expense_year(
        _portfolio(),
        _portfolio(),
        SimpleNamespace(),
        SimpleNamespace(),
        SimpleNamespace(),
        _sim_data(_config(), path_context),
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

    assert tax_calls == pytest.approx([100.0, 125.0])
    assert result.emergency_pre_tax_used == pytest.approx(25.0)
    assert result.pre_tax_withdrawal == pytest.approx(25.0)
    assert result.cash_flow_shortfall == pytest.approx(30.0)
    assert result.final_tax_delta == pytest.approx(6.0)
    assert result.final_tax_delta_deducted == pytest.approx(6.0)
    assert result.gross_income == pytest.approx(125.0)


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
        lambda **k: {"requested_contribution_total": 20.0},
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


def test_expense_year_applies_price_return_and_rebalances_both_people(mod, monkeypatch):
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
    rebalance_calls = []

    def apply_returns(port, *args):
        return_calls.append((port, args))
        return 3.0 if port is h_port else 4.0

    monkeypatch.setattr(mod.portfolioEngine, "apply_returns_and_fund_expenses", apply_returns)
    monkeypatch.setattr(mod.portfolioEngine, 'rebalance', lambda port, cfg, run_context=None: rebalance_calls.append(port))

    result = YearResult()
    mod.simulate_expense_year(
        h_port,
        w_port,
        SimpleNamespace(),
        SimpleNamespace(),
        SimpleNamespace(),
        _sim_data(cfg, path_context),
        1,
        {"year": 1, "payroll_tax_result": None},
        61,
        60,
        {"eq": 0.08, "bd": 0.03, "cs": 0.01, "re": 0.04},
        True,
        True,
        True,
        1.0,
        _zero_irmaa(),
        result)

    assert len(return_calls) == 2
    assert return_calls[0][1] == pytest.approx((0.08, 0.065, 0.03, 0.01, 0.04, 0.002))
    assert rebalance_calls == [h_port, w_port]
    assert result.fund_expenses == pytest.approx(7.0)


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
    mod.simulate_expense_year(h_port, w_port, SimpleNamespace(), SimpleNamespace(), SimpleNamespace(), sim_data, 1, {"year": 1, "payroll_tax_result": None}, 74, 72,
                             {"eq": 0.0, "bd": 0.0, "cs": 0.0, "re": 0.0}, second_person_enabled, husband_alive,
                             wife_alive, 1.0, _zero_irmaa(), YearResult())
    expected = dict(husband=(h_port, 74, husband_start_age), wife=(w_port, 72, wife_start_age))
    calls = []
    for owner in expected_owners:
        calls.append(expected[owner])
    assert seen == calls
