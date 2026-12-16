
from src.warpsimlab.sim.simulationObject import PathContext

from src.warpsimlab.sim.simulationObject import RunContext
#test_withdrawalEngine.py

import inspect
import types
import pytest

import src.warpsimlab.sim.engines.withdrawalEngine as we
from src.warpsimlab.utils import constants
from src.warpsimlab.utils import rmd as rmd_module
from src.warpsimlab.sim.engines import monteCarloEngine
from tests.architectural_helpers import make_market_period_selection


class DummyPortfolioState:
    """
    Minimal stand-in for PortfolioState with only what withdrawalEngine uses.
    """
    def __init__(
        self,
        *,
        eq_pre,
        bd_pre,
        cs_pre,
        eq_post,
        bd_post,
        cs_post,
        eq_roth=0.0,
        bd_roth=0.0,
        cs_roth=0.0,
        hsa_eq=0.0,
        hsa_bd=0.0,
        hsa_cs=0.0,
        re_post=0.0,
    ):
        self.eq_pre = float(eq_pre)
        self.bd_pre = float(bd_pre)
        self.cs_pre = float(cs_pre)

        self.eq_post = float(eq_post)
        self.bd_post = float(bd_post)
        self.cs_post = float(cs_post)

        self.eq_roth = float(eq_roth)
        self.bd_roth = float(bd_roth)
        self.cs_roth = float(cs_roth)

        self.hsa_eq = float(hsa_eq)
        self.hsa_bd = float(hsa_bd)
        self.hsa_cs = float(hsa_cs)

        self.re_post = float(re_post)

    @property
    def total_value_pre(self):
        return self.eq_pre + self.bd_pre + self.cs_pre

    @property
    def total_value_post(self):
        return self.eq_post + self.bd_post + self.cs_post

    @property
    def total_value_roth(self):
        return self.eq_roth + self.bd_roth + self.cs_roth

    @property
    def total_value_hsa(self):
        return self.hsa_eq + self.hsa_bd + self.hsa_cs

    @property
    def total_value(self):
        return (
            self.total_value_pre
            + self.total_value_post
            + self.total_value_roth
            + self.total_value_hsa
        )


def make_person(*, age=65, retire_age=65):
    return types.SimpleNamespace(age=age, retire_age=retire_age)


def make_config(
    *,
    include_rmd=True,
    second_person_enabled=False,
    always_use_expense_mode=False,
    retirement_withdraw_mode="Off",
    retirement_withdraw_pct=4.0,
    retirement_withdraw_dollars=0.0,
    inflation_rate=0.0,
    inflation_delta=0.0,
):
    return types.SimpleNamespace(
        include_rmd=include_rmd,
        second_person_enabled=second_person_enabled,
        always_use_expense_mode=always_use_expense_mode,
        retirement_withdraw_mode=retirement_withdraw_mode,
        retirement_withdraw_pct=retirement_withdraw_pct,
        retirement_withdraw_dollars=retirement_withdraw_dollars,
        market_period_selection=make_market_period_selection(inflation=inflation_rate * 100.0),
        inflation_delta=inflation_delta,

        results_mode="standard",
        sim_type="cashflow_sim",
        monte_carlo_mode="pathBasedAnnualSampling",

    )


@pytest.fixture(autouse=True)
def patch_rmd_constants(monkeypatch):
    # Small deterministic divisors, installed where the authoritative calculate_rmd resolves the table.
    # raising=True: a stale target fails loudly instead of silently patching nothing.
    monkeypatch.setattr(rmd_module, "UNIFORM_LIFETIME_TABLE", {73: 25.0, 74: 24.0, 75: 20.0, 76: 16.0})


# -------------------------
# RMD helpers
# -------------------------

def test_withdrawal_engine_uses_the_authoritative_rmd_implementation():
    # The duplicate engine implementation and the universal starting-age constant were removed.
    assert we.calculate_rmd is rmd_module.calculate_rmd
    assert not hasattr(we, "RMD_START_AGE")
    assert not hasattr(constants, "RMD_START_AGE")
    assert list(inspect.signature(we.calculate_rmds).parameters) == ["sim_portfolio", "age", "sim_config", "rmd_start_age"]


def test_calculate_rmd_below_start_age_is_zero():
    assert we.calculate_rmd(balance=100000.0, age=72, rmd_start_age=73) == 0


def test_calculate_rmd_uses_table_divisor():
    # age 73 divisor=25 => 100000/25 = 4000
    assert we.calculate_rmd(balance=100000.0, age=73, rmd_start_age=73) == pytest.approx(4000.0)


def test_calculate_rmd_fallback_divisor_when_age_missing():
    # fallback divisor is 2.0 in code
    assert we.calculate_rmd(balance=100000.0, age=120, rmd_start_age=73) == pytest.approx(50000.0)


@pytest.mark.parametrize("age,rmd_start_age,expected", [
    (72, 73, 0.0), (73, 73, 4000.0), (74, 73, 100000.0 / 24.0), (75, 73, 5000.0),
    (73, 75, 0.0), (74, 75, 0.0), (75, 75, 5000.0), (76, 75, 6250.0),
])
def test_calculate_rmds_applies_each_cohort_starting_age(age, rmd_start_age, expected):
    port = DummyPortfolioState(eq_pre=60000, bd_pre=30000, cs_pre=10000, eq_post=5000, bd_post=0, cs_post=0)
    cfg = make_config(include_rmd=True)
    # The divisor depends only on attained age; the starting age only gates eligibility.
    assert we.calculate_rmds(port, age, cfg, rmd_start_age) == pytest.approx(expected)
    assert port.total_value_pre == pytest.approx(100000.0)


def test_calculate_rmds_respects_include_rmd_flag():
    port = DummyPortfolioState(eq_pre=100, bd_pre=0, cs_pre=0, eq_post=0, bd_post=0, cs_post=0)
    person = make_person(age=73)

    cfg = make_config(include_rmd=False)
    assert we.calculate_rmds(port, person.age, cfg, 73) == 0
    assert we.calculate_rmds(port, 76, cfg, 75) == 0


def test_calculate_rmds_zero_when_no_pre_tax_assets():
    port = DummyPortfolioState(eq_pre=0, bd_pre=0, cs_pre=0, eq_post=100, bd_post=0, cs_post=0)
    person = make_person(age=73)

    cfg = make_config(include_rmd=True)
    assert we.calculate_rmds(port, person.age, cfg, 73) == 0
    assert we.calculate_rmds(port, 76, cfg, 75) == 0


def test_withdraw_rmds_withdraws_proportionally_from_pre_tax():
    # total_pre = 60+30+10 = 100; withdraw 10 => remove 6,3,1
    port = DummyPortfolioState(eq_pre=60, bd_pre=30, cs_pre=10, eq_post=0, bd_post=0, cs_post=0)

    taken = we.withdraw_rmds(port, rmd=10.0)

    assert taken == pytest.approx(10.0)
    assert port.eq_pre == pytest.approx(54.0)
    assert port.bd_pre == pytest.approx(27.0)
    assert port.cs_pre == pytest.approx(9.0)


# -------------------------
# calculate_retirement_withdrawal
# -------------------------

def test_retirement_withdrawal_off_only_rmds_withdrawn():
    path_context = PathContext()
    run_context = RunContext()
    h = DummyPortfolioState(eq_pre=100000, bd_pre=0, cs_pre=0, eq_post=0, bd_post=0, cs_post=0)
    w = DummyPortfolioState(eq_pre=0, bd_pre=0, cs_pre=0, eq_post=0, bd_post=0, cs_post=0)

    husband = make_person(age=73)
    wife = make_person(age=73)

    cfg = make_config(include_rmd=True, second_person_enabled=False, retirement_withdraw_mode="Off")

    rmd_h = we.calculate_rmds(h, husband.age, cfg, 73)
    out = we.calculate_retirement_withdrawal(h, w, husband, wife, year=0, sim_config=cfg, rmd_h=rmd_h, run_context=run_context, path_context=path_context)

    # age=73 => RMD = 100000/25 = 4000 (and it is withdrawn from pre-tax)
    assert out["total"] == pytest.approx(4000.0)
    assert out["pre_tax"] == pytest.approx(0.0)   # per code: only "remaining" withdrawals tracked here
    assert out["post_tax"] == pytest.approx(0.0)
    assert h.total_value_pre == pytest.approx(96000.0)


def test_retirement_withdrawal_uses_supplied_rmd_after_pre_tax_balance_changes():
    path_context = PathContext()
    run_context = RunContext()
    h = DummyPortfolioState(eq_pre=96000, bd_pre=0, cs_pre=0, eq_post=0, bd_post=0, cs_post=0)
    w = DummyPortfolioState(eq_pre=0, bd_pre=0, cs_pre=0, eq_post=0, bd_post=0, cs_post=0)

    husband = make_person(age=73)
    wife = make_person(age=73)

    cfg = make_config(include_rmd=True, second_person_enabled=False, retirement_withdraw_mode="Off")

    # RMD was determined earlier from a $100,000 pre-tax balance: 100000 / 25 = 4000.
    out = we.calculate_retirement_withdrawal(h, w, husband, wife, year=0, sim_config=cfg, rmd_h=4000.0, run_context=run_context, path_context=path_context)

    assert out["rmd"] == pytest.approx(4000.0)
    assert out["rmd_by_person"]["husband"] == pytest.approx(4000.0)
    assert out["total"] == pytest.approx(4000.0)
    assert h.total_value_pre == pytest.approx(92000.0)


def test_retirement_withdrawal_percentage_base_is_cached_year0():
    path_context = PathContext()
    run_context = RunContext()
    h = DummyPortfolioState(eq_pre=0, bd_pre=0, cs_pre=0, eq_post=100000, bd_post=0, cs_post=0)
    w = DummyPortfolioState(eq_pre=0, bd_pre=0, cs_pre=0, eq_post=0, bd_post=0, cs_post=0)

    husband = make_person(age=60)
    wife = make_person(age=60)

    cfg = make_config(
        include_rmd=False,
        second_person_enabled=False,
        retirement_withdraw_mode="Percentage",
        retirement_withdraw_pct=4.0,
    )

    out1 = we.calculate_retirement_withdrawal(h, w, husband, wife, year=0, sim_config=cfg, rmd_h=0.0, run_context=run_context, path_context=path_context)
    assert out1["total"] == pytest.approx(4000.0)

    # Change portfolio totals; base should remain cached
    h.eq_post = 200000
    out2 = we.calculate_retirement_withdrawal(h, w, husband, wife, year=1, sim_config=cfg, rmd_h=0.0, run_context=run_context, path_context=path_context)
    assert out2["total"] == pytest.approx(4000.0)


def test_retirement_withdrawal_percentage_plus_inflation_scales():
    path_context = PathContext()
    run_context = RunContext()
    h = DummyPortfolioState(eq_pre=0, bd_pre=0, cs_pre=0, eq_post=100000, bd_post=0, cs_post=0)
    w = DummyPortfolioState(eq_pre=0, bd_pre=0, cs_pre=0, eq_post=0, bd_post=0, cs_post=0)

    husband = make_person(age=60)
    wife = make_person(age=60)

    cfg = make_config(
        include_rmd=False,
        second_person_enabled=False,
        retirement_withdraw_mode="Percentage + Inflation",
        retirement_withdraw_pct=4.0,
        inflation_rate=0.1,
    )
    # Run preparation supplies the constant inflation used for inflation-adjusted withdrawals.
    monteCarloEngine.prepare_market_path_sampling(cfg, run_context=run_context)

    out_y0 = we.calculate_retirement_withdrawal(h, w, husband, wife, year=0, sim_config=cfg, rmd_h=0.0, run_context=run_context, path_context=path_context)
    assert out_y0["total"] == pytest.approx(4000.0)

    # year=2 => base * 1.1^2 = 4000*1.21
    out_y2 = we.calculate_retirement_withdrawal(h, w, husband, wife, year=2, sim_config=cfg, rmd_h=0.0, run_context=run_context, path_context=path_context)
    assert out_y2["total"] == pytest.approx(4000.0 * (1.10 ** 2))


@pytest.mark.parametrize("first_year,base", [(1, 4000.0), (3, 4000.0 / 1.1 ** 2)])
def test_percentage_plus_inflation_first_withdrawal_keeps_one_year_of_inflation_whenever_it_starts(first_year, base):
    # CF-02: the 100,000 portfolio is in current dollars when withdrawals begin. The base removes the inflation of the
    # years before the first withdrawal year, so the first withdrawal is 4,000 * 1.1 in any year and later ones index.
    path_context = PathContext()
    run_context = RunContext()
    h = DummyPortfolioState(eq_pre=0, bd_pre=0, cs_pre=0, eq_post=100000, bd_post=0, cs_post=0)
    w = DummyPortfolioState(eq_pre=0, bd_pre=0, cs_pre=0, eq_post=0, bd_post=0, cs_post=0)
    cfg = make_config(include_rmd=False, retirement_withdraw_mode="Percentage + Inflation", retirement_withdraw_pct=4.0,
                      inflation_rate=0.1)
    monteCarloEngine.prepare_market_path_sampling(cfg, run_context=run_context)

    first = we.calculate_retirement_withdrawal(h, w, make_person(), make_person(), year=first_year, sim_config=cfg, rmd_h=0.0,
                                               run_context=run_context, path_context=path_context)
    assert path_context.ret_withdraw_base_dollars == pytest.approx(base, rel=1e-12, abs=0)
    assert first["total"] == pytest.approx(4400.0, rel=1e-12, abs=0)
    # The base is captured once: the next year indexes it, regardless of the smaller remaining portfolio.
    second = we.calculate_retirement_withdrawal(h, w, make_person(), make_person(), year=first_year + 1, sim_config=cfg,
                                                rmd_h=0.0, run_context=run_context, path_context=path_context)
    assert second["total"] == pytest.approx(4840.0, rel=1e-12, abs=0)


def test_percentage_without_inflation_base_is_not_deflated_when_withdrawals_start_late():
    path_context = PathContext()
    run_context = RunContext()
    h = DummyPortfolioState(eq_pre=0, bd_pre=0, cs_pre=0, eq_post=100000, bd_post=0, cs_post=0)
    w = DummyPortfolioState(eq_pre=0, bd_pre=0, cs_pre=0, eq_post=0, bd_post=0, cs_post=0)
    cfg = make_config(include_rmd=False, retirement_withdraw_mode="Percentage", retirement_withdraw_pct=4.0, inflation_rate=0.1)
    monteCarloEngine.prepare_market_path_sampling(cfg, run_context=run_context)
    out = we.calculate_retirement_withdrawal(h, w, make_person(), make_person(), year=3, sim_config=cfg, rmd_h=0.0,
                                             run_context=run_context, path_context=path_context)
    assert path_context.ret_withdraw_base_dollars == 4000.0
    assert out["total"] == 4000.0


@pytest.mark.parametrize("window,first,second", [
    # Window from index 0: 10%, 20%, -5%, 3%. Year 3 keeps only its own -5%; year 4 adds 3%.
    (0, 4000.0 * 0.95, 4000.0 * 0.95 * 1.03),
    # Window from index 1: 20%, -5%, 3%, 8%. Year 3 keeps only its own 3%; year 4 adds 8%.
    (1, 4000.0 * 1.03, 4000.0 * 1.03 * 1.08),
])
def test_percentage_plus_inflation_delayed_base_removes_each_historical_window_own_prior_inflation(window, first, second):
    run_context = RunContext()
    run_context.hist_inflation = [0.10, 0.20, -0.05, 0.03, 0.08]
    run_context.hist_window_start_indices = [0, 1]
    run_context.constant_inflation_rate = 0.5
    path_context = PathContext()
    path_context.active_historical_sim_index = window
    h = DummyPortfolioState(eq_pre=0, bd_pre=0, cs_pre=0, eq_post=100000, bd_post=0, cs_post=0)
    w = DummyPortfolioState(eq_pre=0, bd_pre=0, cs_pre=0, eq_post=0, bd_post=0, cs_post=0)
    cfg = make_config(include_rmd=False, retirement_withdraw_mode="Percentage + Inflation", retirement_withdraw_pct=4.0)
    cfg.results_mode = "risk_analysis"
    cfg.sim_type = "portfolio_sim"
    cfg.risk_analysis_mode = "historical_windows"
    # The unrelated constant rate above proves that only the window's own inflation is used.
    out_y3 = we.calculate_retirement_withdrawal(h, w, make_person(), make_person(), year=3, sim_config=cfg, rmd_h=0.0,
                                                run_context=run_context, path_context=path_context)
    assert out_y3["total"] == pytest.approx(first, rel=1e-12, abs=0)
    out_y4 = we.calculate_retirement_withdrawal(h, w, make_person(), make_person(), year=4, sim_config=cfg, rmd_h=0.0,
                                                run_context=run_context, path_context=path_context)
    assert out_y4["total"] == pytest.approx(second, rel=1e-12, abs=0)


def test_retirement_withdrawal_draws_post_tax_first_then_pre_tax():
    # Request 150: post has 100, pre has 100 => should take 100 post + 50 pre
    path_context = PathContext()
    run_context = RunContext()
    h = DummyPortfolioState(eq_pre=100, bd_pre=0, cs_pre=0, eq_post=100, bd_post=0, cs_post=0)
    w = DummyPortfolioState(eq_pre=0, bd_pre=0, cs_pre=0, eq_post=0, bd_post=0, cs_post=0)

    husband = make_person(age=60)
    wife = make_person(age=60)

    cfg = make_config(
        include_rmd=False,
        second_person_enabled=False,
        retirement_withdraw_mode="Fixed Dollar Amount",
        retirement_withdraw_dollars=150.0,
    )

    out = we.calculate_retirement_withdrawal(h, w, husband, wife, year=0, sim_config=cfg, rmd_h=0.0, run_context=run_context, path_context=path_context)

    assert out["total"] == pytest.approx(150.0)
    assert out["post_tax"] == pytest.approx(100.0)
    assert out["pre_tax"] == pytest.approx(50.0)

    assert h.total_value_post == pytest.approx(0.0)
    assert h.total_value_pre == pytest.approx(50.0)


def test_retirement_withdrawal_never_goes_negative_if_insufficient_assets():
    # Only 80 total available, request 150 => withdraw only 80
    path_context = PathContext()
    run_context = RunContext()
    h = DummyPortfolioState(eq_pre=30, bd_pre=0, cs_pre=0, eq_post=50, bd_post=0, cs_post=0)
    w = DummyPortfolioState(eq_pre=0, bd_pre=0, cs_pre=0, eq_post=0, bd_post=0, cs_post=0)

    husband = make_person(age=60)
    wife = make_person(age=60)

    cfg = make_config(
        include_rmd=False,
        second_person_enabled=False,
        retirement_withdraw_mode="Fixed Dollar Amount",
        retirement_withdraw_dollars=150.0,
    )

    out = we.calculate_retirement_withdrawal(h, w, husband, wife, year=0, sim_config=cfg, rmd_h=0.0, run_context=run_context, path_context=path_context)

    assert out["total"] == pytest.approx(80.0)
    assert out["post_tax"] == pytest.approx(50.0)
    assert out["pre_tax"] == pytest.approx(30.0)
    assert h.total_value_post == pytest.approx(0.0)
    assert h.total_value_pre == pytest.approx(0.0)


def test_retirement_withdrawal_couple_withdraws_proportionally_between_spouses():
    # Household post-tax assets are 80% husband / 20% wife.
    # A $50 withdrawal should therefore take $40 from husband and $10 from wife.
    path_context = PathContext()
    run_context = RunContext()
    h = DummyPortfolioState(eq_pre=0, bd_pre=0, cs_pre=0, eq_post=80, bd_post=0, cs_post=0)
    w = DummyPortfolioState(eq_pre=0, bd_pre=0, cs_pre=0, eq_post=20, bd_post=0, cs_post=0)

    husband = make_person(age=60)
    wife = make_person(age=60)

    cfg = make_config(
        include_rmd=False,
        second_person_enabled=True,
        retirement_withdraw_mode="Fixed Dollar Amount",
        retirement_withdraw_dollars=50.0,
    )

    out = we.calculate_retirement_withdrawal(h, w, husband, wife, year=0, sim_config=cfg, rmd_h=0.0, run_context=run_context, path_context=path_context)

    assert out["total"] == pytest.approx(50.0)
    assert out["post_tax"] == pytest.approx(50.0)
    assert out["pre_tax"] == pytest.approx(0.0)

    assert out["by_person"]["husband"] == pytest.approx(40.0)
    assert out["by_person"]["wife"] == pytest.approx(10.0)

    assert h.total_value_post == pytest.approx(40.0)
    assert w.total_value_post == pytest.approx(10.0)

# -------------------------
# use_manual_expenses_this_year
# -------------------------

def test_use_manual_expenses_true_when_manual_expenses_flag_set():
    husband = make_person(age=40, retire_age=65)
    wife = make_person(age=40, retire_age=65)

    cfg = make_config(second_person_enabled=True, always_use_expense_mode=True)

    assert we.use_expenses_this_year(cfg, husband, wife, year=0, husband_alive=True, wife_alive=True) is True
    assert we.use_expenses_this_year(cfg, husband, wife, year=50, husband_alive=True, wife_alive=True) is True

def test_use_manual_expenses_single_person_until_retired_then_false():
    husband = make_person(age=64, retire_age=65)
    wife = make_person(age=0, retire_age=0)

    cfg = make_config(second_person_enabled=False, always_use_expense_mode=False)

    assert we.use_expenses_this_year(cfg, husband, wife, year=0, husband_alive=True, wife_alive=False) is True
    assert we.use_expenses_this_year(cfg, husband, wife, year=1, husband_alive=True, wife_alive=False) is False

def test_use_manual_expenses_couple_until_both_retired_then_false():
    husband = make_person(age=64, retire_age=65)
    wife = make_person(age=60, retire_age=62)

    cfg = make_config(second_person_enabled=True, always_use_expense_mode=False)

    assert we.use_expenses_this_year(cfg, husband, wife, year=0, husband_alive=True, wife_alive=True) is True
    assert we.use_expenses_this_year(cfg, husband, wife, year=1, husband_alive=True, wife_alive=True) is True
    assert we.use_expenses_this_year(cfg, husband, wife, year=2, husband_alive=True, wife_alive=True) is False