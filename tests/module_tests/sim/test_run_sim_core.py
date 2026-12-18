from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace

import numpy as np
import pytest
from src.warpsimlab.sim.engines import hsaEngine
from tests.architectural_helpers import make_market_period_selection, make_simulation


# Former decimal defaults expressed in percent; the four-asset correlations are retained, inflation uncorrelated.
DUMMY_MARKET = dict(equities=7.0, bonds=3.0, cash=1.0, real_estate=4.0, inflation=5.0,
                    standard_deviations={"equities": 15.0, "bonds": 6.0, "cash": 1.0, "real_estate": 12.0},
                    correlation_matrix=[[1.0, 0.2, 0.1, 0.3, 0.0], [0.2, 1.0, 0.1, 0.2, 0.0], [0.1, 0.1, 1.0, 0.0, 0.0],
                                        [0.3, 0.2, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 0.0, 1.0]])


# One enabled husband flow activates scheduled Roth processing in every simulated year; tests mock the requested amounts.
ACTIVE_ROTH_FLOWS = (dict(enabled=True, type="roth_conversion", owner="husband", amount=1.0, start_age=0, end_age=120,
                          inflation_adjustment_pct=0.0),)

@dataclass
class DummySimConfig:
    qcd_settings: dict = field(default_factory=lambda: make_simulation().qcd_settings)
    years_to_simulate: int = 2
    second_person_enabled: bool = True
    include_realestate: bool = True
    start_year: int = 2025

    calculate_income_taxes: bool = True
    calculate_payroll_taxes: bool = True
    calculate_state_taxes: bool = False
    tax_filing_status: str = "Single"
    state_of_residence: str | None = None

    irmaa_enabled: bool = False
    historical_magi: dict | None = None

    use_fund_expenses: bool = False
    fund_expense: float = 0.0

    rebalance_every_year: bool = False
    inflation_mode: str = "nominal"
    results_mode: str = "deterministic"
    sim_type: str = "portfolio_sim"
    monte_carlo_mode: str = "pathBasedAnnualSampling"
    monte_carlo_plot_style: str = "fill"
    use_correlated_returns: bool = True

    market_period_selection: dict = field(default_factory=lambda: make_market_period_selection(**DUMMY_MARKET))
    inflation_delta: float = 0.0
    sim_initial_allocation_mode: str = "dont-rebalance"
    sequence_risk_enabled: bool = False
    sequence_risk_timing: str = "None"
    sequence_risk_depth: str = "Moderate"

    post_tax_equity_dividend_yield: float = 0.0
    roth_flows: tuple = ()

    include_rmd: bool = False
    retirement_withdraw_mode: str = "Off"
    retirement_withdraw_pct: float = 4.0
    retirement_withdraw_dollars: float = 0.0
    always_use_expense_mode: bool = True
    scenario_expense_multiplier: float = 1.0

    household_eq_target: float | None = None
    household_bd_target: float | None = None
    household_cs_target: float | None = None

    custom_stock: float = 0.6
    custom_bonds: float = 0.3
    custom_cash: float = 0.1

    def __post_init__(self):
        if self.historical_magi is None:
            self.historical_magi = {
                "two_years_prior": None,
                "one_year_prior": None,
            }

class DummyPerson:
    def __init__(
        self,
        *,
        age: int = 40,
        retire_age: int = 65,
        income: float = 0.0,
        ss: float = 0.0,
        ss_age: int = 67,
        pension: float = 0.0,
        pension_age: int = 65,
        pension_inflation_adjustment_pct: float = 0.0,
        annuity: float = 0.0,
        annuity_age: int = 70,
        annual_401k_contribution: float = 0.0,
        annual_employer_match: float = 0.0,
        annual_hsa_contribution: float = 0.0,
        annual_hsa_employer_contribution: float = 0.0,
        medicare_start_age: int = 65,
        medicare_annual_cost: float = 0.0,
        modeled_death_age: int | None = None,
    ):
        self.age = age
        self.retire_age = retire_age
        self.income = income
        self.ss = ss
        self.ss_age = ss_age
        self.pension = pension
        self.pension_age = pension_age
        self.pension_inflation_adjustment_pct = pension_inflation_adjustment_pct
        self.annuity = annuity
        self.annuity_age = annuity_age
        self.annual_401k_contribution = annual_401k_contribution
        self.annual_employer_match = annual_employer_match
        self.annual_hsa_contribution = annual_hsa_contribution
        self.annual_hsa_employer_contribution = annual_hsa_employer_contribution
        self.medicare_start_age = medicare_start_age
        self.medicare_annual_cost = medicare_annual_cost
        self.modeled_death_age = modeled_death_age


class DummyPortfolio:
    pass


class DummyExpenses:
    def get_expense_breakdown_for_year(self, year):
        return {"total": 30.0, "hsa_eligible": 0.0, "non_hsa": 30.0}

def _make_portfolio(
    total=100.0,
    *,
    pre_ratio=0.6,
    post_ratio=0.4,
    roth_ratio=0.0,
    hsa_ratio=0.0,
    re_post=20.0,
):
    pre = total * pre_ratio
    post = total * post_ratio
    roth = total * roth_ratio
    hsa = total * hsa_ratio

    return SimpleNamespace(
        eq_pre=pre * 0.5,
        bd_pre=pre * 0.3,
        cs_pre=pre * 0.2,

        eq_post=post * 0.5,
        bd_post=post * 0.3,
        cs_post=post * 0.2,

        eq_roth=roth * 0.5,
        bd_roth=roth * 0.3,
        cs_roth=roth * 0.2,

        hsa_eq=hsa * 0.5,
        hsa_bd=hsa * 0.3,
        hsa_cs=hsa * 0.2,

        re_post=re_post,

        total_value=total,
        total_value_pre=pre,
        total_value_post=post,
        total_value_roth=roth,
        total_value_hsa=hsa,
        total_value_cash=total * 0.2,
        total_value_bonds=total * 0.3,
    )


def _income(*, total=100.0, husband=60.0, wife=40.0):
    return {
        "total": total,
        "by_class": {
            "work": 50.0,
            "pension": 0.0,
            "annuity": 0.0,
            "ss": 20.0,
            "rmd": 10.0,
            "withdrawal": 0.0,
            "tax_funding_withdrawal": 0.0,
            "bond_interest": 0.0,
            "cash_interest": 0.0,
            "qualified_equity_distributions": 0.0,
            "special_income": 0.0,
        },
        "taxable_special_income": 0.0,
        "non_taxable_special_income": 0.0,
        "non_taxable_income": 0.0,
        "by_person": {"husband": husband, "wife": wife},
        "work_by_person": {"husband": 30.0, "wife": 20.0},
    }


def _post_tax_tuple(
    *,
    bond_interest=0.0,
    cash_interest=0.0,
    qualified_equity_distributions=0.0,
    husband_total=0.0,
    wife_total=0.0,
):
    total = bond_interest + cash_interest + qualified_equity_distributions
    return (
        bond_interest,
        cash_interest,
        qualified_equity_distributions,
        total,
        husband_total,
        wife_total,
    )


def _tax_split(
    *,
    federal_ordinary_tax=7.0,
    federal_qualified_dividend_tax=2.0,
    state_income_tax=1.0,
    total_tax=10.0,
    federal_marginal_rate=0.12,
):
    return (
        federal_ordinary_tax,
        federal_qualified_dividend_tax,
        state_income_tax,
        total_tax,
        federal_marginal_rate,
    )


def _patch_baseline(monkeypatch, mod, sim_config: DummySimConfig):
    monkeypatch.setattr(mod.taxEngine, "initialize_tax_engine_for_simulation", lambda cfg, run_context=None, *, path_context=None: None)

    def initialize_income_year_caches(h, w, cfg, run_context=None, *, path_context=None):
        # Skip inflation preparation but keep the empty per-path year caches the production initializer prepares.
        path_context.contribution_year_cache = [None] * (cfg.years_to_simulate + 1)
        path_context.income_year_cache = [None] * (cfg.years_to_simulate + 1)

    monkeypatch.setattr(mod.incomeEngine, "initialize_income_engine_for_simulation", initialize_income_year_caches)

    monkeypatch.setattr(
        mod.taxEngine,
        "prepare_tax_year_cache",
        lambda year, cfg, filing_status_single, run_context=None, *, path_context=None, age_65_count=0: {
            "year": year,
            "filing_status_single": filing_status_single,
            "social_security_wage_base": 200000.0,
            "additional_medicare_threshold": 200000.0,
            "payroll_tax_result": None,
        }
    )

    monkeypatch.setattr(
        mod.taxEngine,
        "calculate_employee_payroll_tax_split",
        lambda *a, **k: (
            0.0,  # social_security_tax
            0.0,  # medicare_tax
            0.0,  # additional_medicare_tax
            0.0,  # payroll_tax
        ),
    )

    monkeypatch.setattr(mod.portfolioEngine, 'create_sim_portfolio', lambda p, c, run_context=None: _make_portfolio())
    monkeypatch.setattr(
        mod.portfolioEngine,
        "create_empty_sim_portfolio",
        lambda c: _make_portfolio(0.0, re_post=0.0),
    )
    monkeypatch.setattr(
        mod.portfolioEngine,
        "compute_household_allocation_targets",
        lambda *a, **k: None,
    )

    monkeypatch.setattr(
        mod.monteCarloEngine,
        "generate_market_path",
        # Production returns NumPy arrays; the core converts them to Python floats after the sequence-risk overlay.
        lambda cfg, years, sim_index, run_context=None: {key: np.zeros(years + 1) for key in ("eq", "bd", "cs", "re")},
    )

    monkeypatch.setattr(mod.withdrawalEngine, "calculate_rmds", lambda *a, **k: 0.0)
    monkeypatch.setattr(mod.withdrawalEngine, "withdraw_rmds", lambda *a, **k: None)
    monkeypatch.setattr(mod.withdrawalEngine, "use_expenses_this_year", lambda *a, **k: True)

    monkeypatch.setattr(
        mod.withdrawalEngine,
        "calculate_retirement_withdrawal",
        lambda *a, **k: {
            "pre_tax": 20.0,
            "post_tax": 10.0,
            "roth": 0.0,
            "hsa": 0.0,
            "rmd": 0.0,
            "total": 30.0,
            "by_person": {
                "husband": 18.0,
                "wife": 12.0,
            },
            "rmd_by_person": {
                "husband": 0.0,
                "wife": 0.0,
            },
        },
    )

    monkeypatch.setattr(
        mod.incomeEngine,
        "calculate_income_breakdown",
        lambda *a, **k: _income(),
    )
    monkeypatch.setattr(
        mod.incomeEngine,
        "calculate_pre_tax_401k_contributions",
        lambda *a, **k: (0.0, 0.0),
    )
    monkeypatch.setattr(
        mod.incomeEngine,
        "apply_employee_401k_to_income",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(hsaEngine, "calculate_hsa_contributions", lambda *a, **k: {"employee": 0.0, "employer": 0.0, "total": 0.0})

    monkeypatch.setattr(
        mod.portfolioEngine,
        "estimate_household_post_tax_income_components",
        lambda *a, **k: _post_tax_tuple(),
    )
    monkeypatch.setattr(
        mod.portfolioEngine,
        "apply_pre_tax_contribution",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        mod.portfolioEngine,
        "apply_net_income_couple",
        lambda *a, **k: {"post_tax_used": 0.0, "pre_tax_used": 0.0, "roth_used": 0.0, "hsa_used": 0.0, "real_estate_used": 0.0, "uncovered": 0.0},
    )
    monkeypatch.setattr(
        mod.portfolioEngine,
        "apply_net_income_single",
        lambda *a, **k: {"post_tax_used": 0.0, "pre_tax_used": 0.0, "roth_used": 0.0, "hsa_used": 0.0, "real_estate_used": 0.0, "uncovered": 0.0},
    )

    monkeypatch.setattr(
        mod.portfolioEngine,
        "deduct_post_tax_amount",
        lambda *a, **k: 0.0,
    )
    monkeypatch.setattr(
        mod.portfolioEngine,
        "apply_returns_and_fund_expenses",
        lambda *a, **k: 0.0,
    )
    monkeypatch.setattr(
        mod.portfolioEngine,
        "rebalance",
        lambda *a, **k: None,
    )

    monkeypatch.setattr(
        mod.expenseEngine,
        "calculate_expenses",
        lambda *a, **k: 30.0,
    )
    monkeypatch.setattr(
        mod.taxEngine,
        "calculate_total_income_tax_split",
        lambda *a, **k: _tax_split(),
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
        mod.taxEngine,
        "allocate_tax_proportionally_couple",
        lambda total_tax, h_inc, w_inc: (6.0, 4.0),
    )


@pytest.fixture
def mod():
    from src.warpsimlab.sim import run_sim_core as mod

    return mod


def _run(mod, monkeypatch, sim_config: DummySimConfig):
    _patch_baseline(monkeypatch, mod, sim_config)
    return mod.simulate_yearly_portfolios(
        DummyPortfolio(),
        DummyPortfolio(),
        DummyPerson(),
        DummyPerson(),
        DummyExpenses(),
        sim_config,
        num_sims=1,
    )


def test_simulate_yearly_portfolios_exposes_expected_shapes(mod, monkeypatch):
    sim_config = DummySimConfig()
    _patch_baseline(monkeypatch, mod, sim_config)

    results = mod.simulate_yearly_portfolios(
        DummyPortfolio(),
        DummyPortfolio(),
        DummyPerson(),
        DummyPerson(),
        DummyExpenses(),
        sim_config,
        num_sims=2,
    )

    years = sim_config.years_to_simulate + 1
    assert results["total_assets"].shape == (2, years)
    assert results["net_income"].shape == (2, years)
    assert results["taxes"].shape == (2, years)
    assert results["taxable_ordinary_income"].shape == (2, years)
    assert results["federal_bracket_lower_threshold"].shape == (2, years)
    assert results["federal_bracket_upper_threshold"].shape == (2, years)
    assert results["gross_income"].shape == (2, years)
    assert results["federal_ordinary_tax"].shape == (2, years)
    assert results["federal_qualified_dividend_tax"].shape == (2, years)
    assert results["state_income_tax"].shape == (2, years)
    assert results["breakdown_by_class"]["work"].shape == (2, years)
    assert results["roth_assets"].shape == (2, years)
    assert results["hsa_assets"].shape == (2, years)
    assert results["roth_withdrawals"].shape == (2, years)
    assert results["hsa_withdrawals"].shape == (2, years)


def test_single_person_branch_zeros_wife_income(mod, monkeypatch):
    sim_config = DummySimConfig(second_person_enabled=False)
    _patch_baseline(monkeypatch, mod, sim_config)
    monkeypatch.setattr(mod.incomeEngine, "calculate_income_breakdown", lambda *a, **k: _income(husband=100.0, wife=0.0))
    monkeypatch.setattr(mod.taxEngine, "calculate_total_income_tax_split", lambda *a, **k: _tax_split(total_tax=5.0, federal_marginal_rate=0.10))

    results = mod.simulate_yearly_portfolios(
        DummyPortfolio(),
        DummyPortfolio(),
        DummyPerson(),
        DummyPerson(),
        DummyExpenses(),
        sim_config,
        num_sims=1,
    )

    assert results["net_income_wife"][0, 1] == pytest.approx(0.0)


def test_stores_post_tax_income_components(mod, monkeypatch):
    sim_config = DummySimConfig()
    _patch_baseline(monkeypatch, mod, sim_config)
    monkeypatch.setattr(
        mod.portfolioEngine,
        "estimate_household_post_tax_income_components",
        lambda *a, **k: _post_tax_tuple(
            bond_interest=3.0,
            cash_interest=2.0,
            qualified_equity_distributions=5.0,
            husband_total=6.0,
            wife_total=4.0,
        ),
    )

    results = mod.simulate_yearly_portfolios(
        DummyPortfolio(),
        DummyPortfolio(),
        DummyPerson(),
        DummyPerson(),
        DummyExpenses(),
        sim_config,
        num_sims=1,
    )

    assert results["bond_interest"][0, 1] == pytest.approx(3.0)
    assert results["cash_interest"][0, 1] == pytest.approx(2.0)
    assert results["qualified_equity_distributions"][0, 1] == pytest.approx(5.0)
    assert results["breakdown_by_class"]["bond_interest"][0, 1] == pytest.approx(3.0)
    assert results["breakdown_by_class"]["cash_interest"][0, 1] == pytest.approx(2.0)
    assert results["breakdown_by_class"]["qualified_equity_distributions"][0, 1] == pytest.approx(5.0)


def test_no_income_tax_keeps_net_income_equal_to_total_income(mod, monkeypatch):
    sim_config = DummySimConfig(
        calculate_income_taxes=False,
        calculate_payroll_taxes=False,
    )
    _patch_baseline(monkeypatch, mod, sim_config)
    monkeypatch.setattr(mod.taxEngine, "calculate_total_income_tax_split", lambda *a, **k: _tax_split(total_tax=99.0, federal_marginal_rate=0.0))

    results = mod.simulate_yearly_portfolios(
        DummyPortfolio(),
        DummyPortfolio(),
        DummyPerson(),
        DummyPerson(),
        DummyExpenses(),
        sim_config,
        num_sims=1,
    )

    assert results["net_income"][0, 1] == pytest.approx(100.0)
    assert results["taxes"][0, 1] == pytest.approx(99.0)


def test_emergency_pre_tax_flow_updates_tax_delta_and_gross_income(mod, monkeypatch):
    sim_config = DummySimConfig()
    _patch_baseline(monkeypatch, mod, sim_config)
    monkeypatch.setattr(mod.expenseEngine, "calculate_expenses", lambda *a, **k: 150.0)

    call_counter = {"n": 0}

    def fake_tax_split(*args, **kwargs):
        call_counter["n"] += 1
        if call_counter["n"] == 1:
            return _tax_split(
                federal_ordinary_tax=7.0,
                federal_qualified_dividend_tax=2.0,
                state_income_tax=1.0,
                total_tax=10.0,
                federal_marginal_rate=0.22,
            )
        return _tax_split(
            federal_ordinary_tax=12.0,
            federal_qualified_dividend_tax=2.0,
            state_income_tax=2.0,
            total_tax=16.0,
            federal_marginal_rate=0.22,
        )

    monkeypatch.setattr(mod.taxEngine, "calculate_total_income_tax_split", fake_tax_split)
    net_cash_calls = []

    def fake_net_income_couple(h_port, w_port, net_cash, state_draw=None):
        # The first deficit is the expense draw; the CF-01 closure then withdraws exactly the amount requested.
        net_cash_calls.append(net_cash)
        result = {"post_tax_used": 0.0, "pre_tax_used": 0.0, "roth_used": 0.0, "hsa_used": 0.0, "real_estate_used": 0.0, "uncovered": 0.0}
        if len(net_cash_calls) == 1:
            result.update(post_tax_used=40.0, pre_tax_used=25.0)
        elif net_cash < 0.0:
            result["pre_tax_used"] = -net_cash
        return result

    monkeypatch.setattr(mod.portfolioEngine, "apply_net_income_couple", fake_net_income_couple)
    monkeypatch.setattr(mod.portfolioEngine, "deduct_post_tax_amount", lambda *a, **k: 6.0)

    results = mod.simulate_yearly_portfolios(
        DummyPortfolio(),
        DummyPortfolio(),
        DummyPerson(),
        DummyPerson(),
        DummyExpenses(),
        sim_config,
        num_sims=1,
    )

    # The stubbed trial taxes add no further tax, so the closure withdraws exactly the 6.0 delta once.
    assert net_cash_calls[1] == pytest.approx(-6.0)
    assert results["emergency_pre_tax_used"][0, 1] == pytest.approx(31.0)
    assert results["final_tax_delta"][0, 1] == pytest.approx(6.0)
    assert results["final_tax_delta_deducted"][0, 1] == pytest.approx(6.0)
    assert results["final_tax_delta_uncovered"][0, 1] == pytest.approx(0.0)
    assert results["taxes"][0, 1] == pytest.approx(16.0)
    assert results["gross_income"][0, 1] == pytest.approx(131.0)
    assert results["cash_flow_shortfall"][0, 1] == pytest.approx(71.0)


def test_retirement_withdrawal_branch_adds_pre_tax_to_ordinary_income(mod, monkeypatch):
    sim_config = DummySimConfig()
    _patch_baseline(monkeypatch, mod, sim_config)
    monkeypatch.setattr(mod.withdrawalEngine, "use_expenses_this_year", lambda *a, **k: False)
    monkeypatch.setattr(
        mod.withdrawalEngine,
        "calculate_retirement_withdrawal",
        lambda *a, **k: {
            "pre_tax": 20.0,
            "post_tax": 10.0,
            "roth": 0.0,
            "hsa": 0.0,
            "rmd": 0.0,
            "total": 30.0,
            "by_person": {
                "husband": 18.0,
                "wife": 12.0,
            },
            "rmd_by_person": {
                "husband": 0.0,
                "wife": 0.0,
            },
        },
    )

    seen = {}

    def fake_tax_split(*args, **kwargs):
        seen["ordinary_income"] = kwargs["ordinary_income"]
        seen["qualified_equity_distributions"] = kwargs["qualified_equity_distributions"]

        return _tax_split(
            federal_ordinary_tax=10.0,
            federal_qualified_dividend_tax=1.0,
            state_income_tax=1.0,
            total_tax=12.0,
        )

    monkeypatch.setattr(mod.taxEngine, "calculate_total_income_tax_split", fake_tax_split)

    results = mod.simulate_yearly_portfolios(
        DummyPortfolio(),
        DummyPortfolio(),
        DummyPerson(),
        DummyPerson(),
        DummyExpenses(),
        sim_config,
        num_sims=1,
    )

    assert seen["ordinary_income"] == pytest.approx(120.0)
    assert seen["qualified_equity_distributions"] == pytest.approx(0.0)
    assert results["breakdown_by_class"]["withdrawal"][0, 1] == pytest.approx(30.0)
    assert results["taxes"][0, 1] == pytest.approx(12.0)


def test_allocates_couple_net_income_after_tax(mod, monkeypatch):
    sim_config = DummySimConfig()
    _patch_baseline(monkeypatch, mod, sim_config)
    monkeypatch.setattr(mod.taxEngine, "allocate_tax_proportionally_couple", lambda total_tax, h_inc, w_inc: (6.0, 4.0))

    results = mod.simulate_yearly_portfolios(
        DummyPortfolio(),
        DummyPortfolio(),
        DummyPerson(),
        DummyPerson(),
        DummyExpenses(),
        sim_config,
        num_sims=1,
    )

    assert results["net_income_husband"][0, 1] == pytest.approx(54.0)
    assert results["net_income_wife"][0, 1] == pytest.approx(36.0)


def test_real_mode_deflates_selected_series(mod, monkeypatch):
    sim_config = DummySimConfig(inflation_mode="real", market_period_selection=make_market_period_selection(**dict(DUMMY_MARKET, inflation=10.0)),
                                roth_flows=ACTIVE_ROTH_FLOWS)
    _patch_baseline(monkeypatch, mod, sim_config)

    monkeypatch.setattr(
        mod.expenseEngine,
        "calculate_expense_breakdown",
        lambda *a, **k: {"total": 10.0, "hsa_eligible": 0.0, "non_hsa": 10.0},
    )
    monkeypatch.setattr(mod.taxEngine, "calculate_total_income_tax_split",
                        lambda *a, **k: _tax_split(total_tax=5.0, federal_marginal_rate=0.10))
    monkeypatch.setattr(mod.taxEngine, "allocate_tax_proportionally_couple",
                        lambda total_tax, h_inc, w_inc: (3.0, 2.0))

    monkeypatch.setattr(mod.withdrawalEngine, "use_expenses_this_year", lambda *a, **k: False)

    monkeypatch.setattr(
        mod.withdrawalEngine,
        "calculate_retirement_withdrawal",
        lambda *a, **k: {
            "pre_tax": 20.0,
            "post_tax": 10.0,
            "roth": 0.0,
            "hsa": 0.0,
            "rmd": 0.0,
            "total": 30.0,
            "uncovered": 0.0,
            "by_person": {"husband": 18.0, "wife": 12.0},
            "rmd_by_person": {"husband": 0.0, "wife": 0.0},
        },
    )

    requested = _requested_roth_flows(conversion_husband=10.0)

    monkeypatch.setattr(mod.rothEngine, "prepare_requested_roth_flows", lambda **kwargs: requested)
    monkeypatch.setattr(
        mod.rothEngine,
        "apply_roth_conversions",
        lambda **kwargs: {"husband": 10.0, "wife": 0.0, "total": 10.0},
    )

    results = mod.simulate_yearly_portfolios(
        DummyPortfolio(),
        DummyPortfolio(),
        DummyPerson(),
        DummyPerson(),
        DummyExpenses(),
        sim_config,
        num_sims=1,
    )

    assert results["net_income"][0, 1] == pytest.approx(125.0 / 1.10)
    assert results["taxes"][0, 1] == pytest.approx(5.0 / 1.10)
    assert results["pre_tax_withdrawals"][0, 1] == pytest.approx(20.0 / 1.10)
    assert results["roth_conversions"][0, 1] == pytest.approx(10.0 / 1.10)
    assert results["breakdown_by_class"]["roth_conversion"][0, 1] == pytest.approx(10.0 / 1.10)


def _requested_roth_flows(
    *,
    ira_husband=0.0,
    ira_wife=0.0,
    workplace_husband=0.0,
    workplace_wife=0.0,
    conversion_husband=0.0,
    conversion_wife=0.0,
):
    ira_total = ira_husband + ira_wife
    workplace_total = workplace_husband + workplace_wife

    return {
        "roth_ira_contribution": {
            "husband": ira_husband,
            "wife": ira_wife,
            "total": ira_total,
        },
        "roth_workplace_contribution": {
            "husband": workplace_husband,
            "wife": workplace_wife,
            "total": workplace_total,
        },
        "roth_conversion": {
            "husband": conversion_husband,
            "wife": conversion_wife,
            "total": conversion_husband + conversion_wife,
        },
        "requested_contribution_total": ira_total + workplace_total,
    }


def test_roth_flows_are_recorded_and_conversion_is_taxable(
    mod,
    monkeypatch,
):
    sim_config = DummySimConfig(years_to_simulate=1, roth_flows=ACTIVE_ROTH_FLOWS)
    _patch_baseline(monkeypatch, mod, sim_config)

    requested = _requested_roth_flows(
        ira_husband=4000.0,
        ira_wife=1000.0,
        workplace_husband=3000.0,
        workplace_wife=2000.0,
        conversion_husband=6000.0,
        conversion_wife=4000.0,
    )

    monkeypatch.setattr(
        mod.rothEngine,
        "prepare_requested_roth_flows",
        lambda **kwargs: requested,
    )

    monkeypatch.setattr(
        mod.rothEngine,
        "apply_roth_conversions",
        lambda **kwargs: {
            "husband": 6000.0,
            "wife": 4000.0,
            "total": 10000.0,
        },
    )

    deposited = {}

    def fake_deposit(**kwargs):
        funded = kwargs["funded_contributions"]
        deposited["total"] = funded["total"]
        return {
            "husband": 7000.0,
            "wife": 3000.0,
            "total": funded["total"],
        }

    monkeypatch.setattr(
        mod.rothEngine,
        "deposit_funded_roth_contributions",
        fake_deposit,
    )

    seen_tax = {}

    def fake_tax_split(*args, **kwargs):
        seen_tax["ordinary_income"] = kwargs["ordinary_income"]
        return _tax_split(total_tax=10.0)

    monkeypatch.setattr(
        mod.taxEngine,
        "calculate_total_income_tax_split",
        fake_tax_split,
    )

    results = mod.simulate_yearly_portfolios(
        DummyPortfolio(),
        DummyPortfolio(),
        DummyPerson(),
        DummyPerson(),
        DummyExpenses(),
        sim_config,
        num_sims=1,
    )

    assert seen_tax["ordinary_income"] == pytest.approx(10100.0)
    assert deposited["total"] == pytest.approx(10000.0)

    assert results["roth_ira_contributions"][0, 1] == pytest.approx(
        5000.0
    )
    assert results["roth_workplace_contributions"][0, 1] == pytest.approx(
        5000.0
    )
    assert results["roth_conversions"][0, 1] == pytest.approx(
        10000.0
    )
    assert results["roth_total_flows"][0, 1] == pytest.approx(
        20000.0
    )
    assert results["breakdown_by_class"]["roth_conversion"][
        0, 1
    ] == pytest.approx(10000.0)


def test_expense_mode_reduces_roth_contributions_before_uncovered_expense(
    mod,
    monkeypatch,
):
    sim_config = DummySimConfig(years_to_simulate=1, roth_flows=ACTIVE_ROTH_FLOWS)
    _patch_baseline(monkeypatch, mod, sim_config)

    requested = _requested_roth_flows(
        ira_husband=4000.0,
        ira_wife=1000.0,
        workplace_husband=3000.0,
        workplace_wife=2000.0,
    )

    monkeypatch.setattr(
        mod.rothEngine,
        "prepare_requested_roth_flows",
        lambda **kwargs: requested,
    )

    monkeypatch.setattr(
        mod.rothEngine,
        "apply_roth_conversions",
        lambda **kwargs: {
            "husband": 0.0,
            "wife": 0.0,
            "total": 0.0,
        },
    )

    monkeypatch.setattr(
        mod.portfolioEngine,
        "apply_net_income_couple",
        lambda *args, **kwargs: {"post_tax_used": 0.0, "pre_tax_used": 0.0, "roth_used": 0.0, "hsa_used": 0.0, "real_estate_used": 0.0, "uncovered": 4000.0},
    )

    monkeypatch.setattr(
        mod.rothEngine,
        "deposit_funded_roth_contributions",
        lambda **kwargs: {
            "husband": 4200.0,
            "wife": 1800.0,
            "total": kwargs["funded_contributions"]["total"],
        },
    )

    results = mod.simulate_yearly_portfolios(
        DummyPortfolio(),
        DummyPortfolio(),
        DummyPerson(),
        DummyPerson(),
        DummyExpenses(),
        sim_config,
        num_sims=1,
    )

    assert results["roth_ira_contributions"][0, 1] == pytest.approx(
        3000.0
    )
    assert results["roth_workplace_contributions"][0, 1] == pytest.approx(
        3000.0
    )
    assert results["roth_total_flows"][0, 1] == pytest.approx(
        6000.0
    )
    assert results["uncovered_expense"][0, 1] == pytest.approx(0.0)


def test_expense_mode_reports_only_shortfall_beyond_all_roth_contributions(
    mod,
    monkeypatch,
):
    sim_config = DummySimConfig(years_to_simulate=1, roth_flows=ACTIVE_ROTH_FLOWS)
    _patch_baseline(monkeypatch, mod, sim_config)

    requested = _requested_roth_flows(
        ira_husband=4000.0,
        ira_wife=1000.0,
        workplace_husband=3000.0,
        workplace_wife=2000.0,
    )

    monkeypatch.setattr(
        mod.rothEngine,
        "prepare_requested_roth_flows",
        lambda **kwargs: requested,
    )

    monkeypatch.setattr(
        mod.rothEngine,
        "apply_roth_conversions",
        lambda **kwargs: {
            "husband": 0.0,
            "wife": 0.0,
            "total": 0.0,
        },
    )

    monkeypatch.setattr(
        mod.portfolioEngine,
        "apply_net_income_couple",
        lambda *args, **kwargs: {"post_tax_used": 0.0, "pre_tax_used": 0.0, "roth_used": 0.0, "hsa_used": 0.0, "real_estate_used": 0.0, "uncovered": 13000.0},
    )

    monkeypatch.setattr(
        mod.rothEngine,
        "deposit_funded_roth_contributions",
        lambda **kwargs: {
            "husband": 0.0,
            "wife": 0.0,
            "total": kwargs["funded_contributions"]["total"],
        },
    )

    results = mod.simulate_yearly_portfolios(
        DummyPortfolio(),
        DummyPortfolio(),
        DummyPerson(),
        DummyPerson(),
        DummyExpenses(),
        sim_config,
        num_sims=1,
    )

    assert results["roth_ira_contributions"][0, 1] == pytest.approx(0.0)
    assert results["roth_workplace_contributions"][0, 1] == pytest.approx(
        0.0
    )
    assert results["roth_total_flows"][0, 1] == pytest.approx(0.0)
    assert results["uncovered_expense"][0, 1] == pytest.approx(3000.0)


def test_retirement_mode_requests_extra_cash_for_roth_contributions(
    mod,
    monkeypatch,
):
    sim_config = DummySimConfig(years_to_simulate=1, roth_flows=ACTIVE_ROTH_FLOWS)
    _patch_baseline(monkeypatch, mod, sim_config)

    requested = _requested_roth_flows(
        ira_husband=4000.0,
        workplace_husband=6000.0,
    )

    monkeypatch.setattr(
        mod.rothEngine,
        "prepare_requested_roth_flows",
        lambda **kwargs: requested,
    )

    monkeypatch.setattr(
        mod.rothEngine,
        "apply_roth_conversions",
        lambda **kwargs: {
            "husband": 0.0,
            "wife": 0.0,
            "total": 0.0,
        },
    )

    monkeypatch.setattr(
        mod.withdrawalEngine,
        "use_expenses_this_year",
        lambda *args, **kwargs: False,
    )

    seen = {}

    def fake_retirement_withdrawal(*args, **kwargs):
        seen["additional_cash_needed"] = kwargs[
            "additional_cash_needed"
        ]
        return {
            "pre_tax": 20000.0,
            "post_tax": 20000.0,
            "roth": 0.0,
            "hsa": 0.0,
            "rmd": 0.0,
            "total": 40000.0,
            "uncovered": 0.0,
            "by_person": {
                "husband": 24000.0,
                "wife": 16000.0,
            },
            "rmd_by_person": {
                "husband": 0.0,
                "wife": 0.0,
            },
        }

    monkeypatch.setattr(
        mod.withdrawalEngine,
        "calculate_retirement_withdrawal",
        fake_retirement_withdrawal,
    )

    monkeypatch.setattr(
        mod.rothEngine,
        "deposit_funded_roth_contributions",
        lambda **kwargs: {
            "husband": kwargs["funded_contributions"]["total"],
            "wife": 0.0,
            "total": kwargs["funded_contributions"]["total"],
        },
    )

    results = mod.simulate_yearly_portfolios(
        DummyPortfolio(),
        DummyPortfolio(),
        DummyPerson(),
        DummyPerson(),
        DummyExpenses(),
        sim_config,
        num_sims=1,
    )

    assert seen["additional_cash_needed"] == pytest.approx(10000.0)
    assert results["roth_ira_contributions"][0, 1] == pytest.approx(
        4000.0
    )
    assert results["roth_workplace_contributions"][0, 1] == pytest.approx(
        6000.0
    )
    assert results["roth_total_flows"][0, 1] == pytest.approx(
        10000.0
    )
