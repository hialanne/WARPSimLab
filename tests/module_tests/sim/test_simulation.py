from __future__ import annotations

from dataclasses import dataclass
from types import ModuleType
from typing import Any
import sys

import numpy as np
import pytest


@dataclass
class DummySimConfig:
    years_to_simulate: int = 3
    num_sims: int = 25
    results_mode: str = "risk_analysis"
    risk_analysis_mode: str = "monte_carlo"
    include_realestate: bool = True

    overlay_tax_impacts: bool = False
    overlay_fund_expense_impacts: bool = False
    calculate_income_taxes: bool = True
    use_fund_expenses: bool = True

    calculate_simulated_shortfall_rate: bool = False
    show_simulated_shortfall_rate: bool = False
    sim_type: str = "portfolio_sim"

class DummyPerson:
    pass


class DummyPortfolio:
    pass


class DummyExpenses:
    pass


@dataclass
class FakePortfolioPlotData:
    years: Any
    percentiles: Any
    total_label: Any = None
    cash: Any = None
    bonds: Any = None
    realestate: Any = None
    pre_tax_assets: Any = None
    post_tax_assets: Any = None
    roth_assets: Any = None
    hsa_assets: Any = None
    raw_total_assets: Any = None
    simulated_shortfall_rate: Any = None


def _disable_simulation_validation(monkeypatch, mod):
    monkeypatch.setattr(
        mod,
        "validate_simulation_inputs",
        lambda *args, **kwargs: None,
        raising=True,
    )

def _core_for_extracts() -> dict:
    return {
        "effective_years": 3,
        "net_income": np.array([[100.0, 101.0, 102.0, 103.0]]),
        "net_profit": np.array([[1.0, 2.0, 3.0, 4.0]]),
        "breakdown_by_class": {
            "work": np.array([[10.0, 11.0, 12.0, 13.0]]),
            "pension": np.array([[0.0, 0.0, 0.0, 0.0]]),
            "annuity": np.array([[0.0, 0.0, 0.0, 0.0]]),
            "ss": np.array([[5.0, 5.0, 5.0, 5.0]]),
            "rmd": np.array([[0.0, 0.0, 0.0, 0.0]]),
            "special_income": np.array([[4.0, 4.0, 4.0, 4.0]]),
            "withdrawal": np.array([[1.0, 1.0, 1.0, 1.0]]),
            "tax_funding_withdrawal": np.array([[0.0, 6.0, 7.0, 8.0]]),
            "bond_interest": np.array([[2.0, 2.0, 2.0, 2.0]]),
            "cash_interest": np.array([[3.0, 3.0, 3.0, 3.0]]),
            "qualified_equity_distributions": np.array([[4.0, 4.0, 4.0, 4.0]]),
        },
        "taxes": np.array([[7.0, 7.0, 8.0, 9.0]]),
        "payroll_tax": np.array([[2.0, 2.0, 2.0, 2.0]]),
        "social_security_payroll_tax": np.array([[1.0, 1.0, 1.0, 1.0]]),
        "medicare_tax": np.array([[0.8, 0.8, 0.8, 0.8]]),
        "additional_medicare_tax": np.array([[0.2, 0.2, 0.2, 0.2]]),
        "medicare_cost_husband": np.array([[0.0, 10.0, 11.0, 12.0]]),
        "medicare_cost_wife": np.array([[0.0, 20.0, 21.0, 22.0]]),
        "medicare_cost": np.array([[0.0, 30.0, 32.0, 34.0]]),
        "magi": np.array([[0.0, 100.0, 110.0, 120.0]]),
        "taxable_social_security": np.array([[0.0, 15.0, 16.0, 17.0]]),
        "federal_agi": np.array([[0.0, 95.0, 105.0, 115.0]]),
        "irmaa_husband": np.array([[0.0, 1.0, 2.0, 3.0]]),
        "irmaa_wife": np.array([[0.0, 4.0, 5.0, 6.0]]),
        "irmaa": np.array([[0.0, 5.0, 7.0, 9.0]]),
        "irmaa_lookback_magi": np.array([[0.0, 80.0, 90.0, 100.0]]),
        "irmaa_lookback_available": np.array([[False, True, True, True]]),
        "expense_amt": np.array([[50.0, 51.0, 52.0, 53.0]]),
        "cash_flow_shortfall": np.array([[0.0, 0.0, 0.0, 0.0]]),
        "funding_gap": np.array([[0.0, 1.0, 2.0, 3.0]]),
        "scheduled_withdrawal": np.array([[0.0, 41.0, 42.0, 43.0]]),
        "reinvested_rmd": np.array([[0.0, 11.0, 12.0, 13.0]]),
        "taxable_special_income": np.array([[0.0, 3.0, 2.0, 1.0]]),
        "investment_gains": np.array([[0.0, 71.0, -72.0, 73.0]]),
        "portfolio_deposits": np.array([[0.0, 21.0, 22.0, 23.0]]),
        "portfolio_withdrawals": np.array([[0.0, 31.0, 32.0, 33.0]]),
        "qcd_husband": np.zeros((1, 4)),
        "qcd_rmd_offset_husband": np.zeros((1, 4)),
        "taxable_rmd_husband": np.array([[0.0, 0.0, 0.0, 0.0]]),
        "qcd_wife": np.zeros((1, 4)),
        "qcd_rmd_offset_wife": np.zeros((1, 4)),
        "taxable_rmd_wife": np.array([[0.0, 0.0, 0.0, 0.0]]),
        "rmd_husband": np.array([[0.0, 0.0, 0.0, 0.0]]),
        "rmd_wife": np.array([[0.0, 0.0, 0.0, 0.0]]),
        "year": np.array([[0.0, 1.0, 2.0, 3.0]]),
        "total_assets": np.array([[1000.0, 1100.0, 1200.0, 1300.0]]),
        "pre_tax_assets": np.array([[600.0, 650.0, 700.0, 750.0]]),
        "post_tax_assets": np.array([[400.0, 450.0, 500.0, 550.0]]),
        "pre_tax_equity": np.array([[300.0, 325.0, 350.0, 375.0]]),
        "pre_tax_bonds": np.array([[200.0, 215.0, 230.0, 245.0]]),
        "pre_tax_cash": np.array([[100.0, 110.0, 120.0, 130.0]]),

        "post_tax_equity": np.array([[200.0, 225.0, 250.0, 275.0]]),
        "post_tax_bonds": np.array([[125.0, 140.0, 155.0, 170.0]]),
        "post_tax_cash": np.array([[75.0, 85.0, 95.0, 105.0]]),

        "roth_equity": np.array([[50.0, 52.0, 55.0, 57.0]]),
        "roth_bonds": np.array([[30.0, 32.0, 33.0, 35.0]]),
        "roth_cash": np.array([[20.0, 21.0, 22.0, 23.0]]),
        "roth_assets": np.array([[100.0, 105.0, 110.0, 115.0]]),

        "hsa_equity": np.array([[30.0, 33.0, 36.0, 39.0]]),
        "hsa_bonds": np.array([[10.0, 11.0, 12.0, 13.0]]),
        "hsa_cash": np.array([[10.0, 11.0, 12.0, 13.0]]),
        "hsa_assets": np.array([[50.0, 55.0, 60.0, 65.0]]),

        "federal_ordinary_tax": np.array([[4.0, 4.0, 5.0, 5.0]]),
        "federal_qualified_dividend_tax": np.array([[0.5, 0.5, 0.6, 0.6]]),
        "state_income_tax": np.array([[1.0, 1.0, 1.2, 1.2]]),

        "emergency_pre_tax_used": np.array([[0.0, 0.0, 0.0, 0.0]]),
        "pre_tax_withdrawals": np.array([[0.0, 1.0, 2.0, 3.0]]),
        "final_tax_delta": np.array([[0.0, 0.0, 0.0, 0.0]]),
        "final_tax_delta_deducted": np.array([[0.0, 0.0, 0.0, 0.0]]),
        "final_tax_delta_uncovered": np.array([[0.0, 0.0, 0.0, 0.0]]),

        "roth_withdrawals": np.array([[0.0, 0.0, 0.0, 0.0]]),
        "hsa_withdrawals": np.array([[0.0, 3.0, 4.0, 5.0]]),
        "hsa_qualified_withdrawals": np.array([[0.0, 2.0, 3.0, 4.0]]),
        "hsa_taxable_withdrawals": np.array([[0.0, 1.0, 1.0, 1.0]]),
        "real_estate": np.array([[0.0, 10.0, 20.0, 30.0]]),
        "gross_income": np.array([[120.0, 121.0, 122.0, 123.0]]),
        "tax_bracket": np.array([[0.10, 0.10, 0.12, 0.12]]),
        "taxable_ordinary_income": np.array([[0.0, 80.0, 90.0, 100.0]]),
        "federal_bracket_lower_threshold": np.array([[0.0, 0.0, 0.0, 0.0]]),
        "federal_bracket_upper_threshold": np.array([[12400.0, 12400.0, 50400.0, 50400.0]]),
        "ira_401k": np.array([[0.0, 0.0, 0.0, 0.0]]),
        "employee_401k_contributions": np.array([[0.0, 10.0, 20.0, 30.0]]),
        "hsa_employee_contributions": np.array([[0.0, 2.0, 3.0, 4.0]]),
        "hsa_employer_contributions": np.array([[0.0, 1.0, 1.0, 2.0]]),
        "hsa_total_contributions": np.array([[0.0, 3.0, 4.0, 6.0]]),

        "roth_ira_contributions": np.array(
            [[0.0, 1.0, 2.0, 3.0]]
        ),
        "roth_workplace_contributions": np.array(
            [[0.0, 4.0, 5.0, 6.0]]
        ),
        "roth_conversions": np.array(
            [[0.0, 7.0, 8.0, 9.0]]
        ),
        "roth_total_flows": np.array(
            [[0.0, 12.0, 15.0, 18.0]]
        ),

        "fund_expenses": np.array([[0.0, 1.0, 1.0, 2.0]]),

        "husband_alive": np.array([[True, True, True, True]]),
        "wife_alive": np.array([[True, True, True, True]]),
        "husband_death_event": np.array([[False, False, False, False]]),
        "wife_death_event": np.array([[False, False, False, False]]),
        "survivor_state": np.array([[False, False, False, False]]),
        "survivor_expense_factor": np.array([[1.0, 1.0, 1.0, 1.0]]),
        "filing_status_single": np.array([[False, False, False, False]]),
        "terminal_year": np.array([-1]),
        "effective_end_index": np.array([3]),

        "cash": np.array([[100.0, 110.0, 120.0, 130.0]]),
        "bonds": np.array([[200.0, 210.0, 220.0, 230.0]]),
    }



def test_extract_income_single_run_shapes_and_values():
    from src.warpsimlab.sim import simulation as mod

    core = _core_for_extracts()
    net_income, net_profit, breakdown, taxes, expense_amt = mod._extract_income_single_run(core)

    np.testing.assert_allclose(net_income, core["net_income"][0])
    np.testing.assert_allclose(net_profit, core["net_profit"][0])
    np.testing.assert_allclose(taxes, core["taxes"][0])
    np.testing.assert_allclose(expense_amt, core["expense_amt"][0])

    assert set(breakdown.keys()) == set(core["breakdown_by_class"].keys())
    for key, value in breakdown.items():
        np.testing.assert_allclose(value, core["breakdown_by_class"][key][0])



def test_extract_summary_single_run_builds_expected_keys():
    from src.warpsimlab.sim import simulation as mod

    core = _core_for_extracts()
    summary = mod._extract_summary_single_run(core, simulated_shortfall_rate=12.5)

    np.testing.assert_allclose(summary["year"], core["year"][0])
    np.testing.assert_allclose(summary["total_assets"], core["total_assets"][0])
    np.testing.assert_allclose(summary["pre_tax_assets"], core["pre_tax_assets"][0])
    np.testing.assert_allclose(summary["post_tax_assets"], core["post_tax_assets"][0])
    np.testing.assert_allclose(summary["real_estate"], core["real_estate"][0])
    np.testing.assert_allclose(summary["gross_income"], core["gross_income"][0])
    np.testing.assert_allclose(summary["net_income"], core["net_income"][0])
    np.testing.assert_allclose(summary["taxes"], core["taxes"][0])
    np.testing.assert_allclose(summary["tax_bracket"], core["tax_bracket"][0])
    np.testing.assert_allclose(summary["taxable_ordinary_income"], core["taxable_ordinary_income"][0])
    np.testing.assert_allclose(summary["federal_bracket_lower_threshold"], core["federal_bracket_lower_threshold"][0])
    np.testing.assert_allclose(summary["federal_bracket_upper_threshold"], core["federal_bracket_upper_threshold"][0])
    np.testing.assert_allclose(summary["expenses"], core["expense_amt"][0])
    np.testing.assert_allclose(summary["net_cash_flow"], core["net_profit"][0])
    np.testing.assert_allclose(summary["funding_gap"], core["funding_gap"][0])
    np.testing.assert_allclose(summary["scheduled_withdrawal"], core["scheduled_withdrawal"][0])
    np.testing.assert_allclose(summary["reinvested_rmd"], core["reinvested_rmd"][0])
    np.testing.assert_allclose(summary["taxable_special_income"], core["taxable_special_income"][0])
    np.testing.assert_allclose(summary["investment_gains"], core["investment_gains"][0])
    np.testing.assert_allclose(summary["portfolio_deposits"], core["portfolio_deposits"][0])
    np.testing.assert_allclose(summary["portfolio_withdrawals"], core["portfolio_withdrawals"][0])
    np.testing.assert_allclose(summary["wages"], core["breakdown_by_class"]["work"][0])
    np.testing.assert_allclose(summary["rmd"], core["breakdown_by_class"]["rmd"][0])
    np.testing.assert_allclose(
        summary["special_income"],
        core["breakdown_by_class"]["special_income"][0],
    )
    np.testing.assert_allclose(
        summary["employee_401k_contributions"],
        core["employee_401k_contributions"][0],
    )
    np.testing.assert_allclose(
        summary["roth_ira_contributions"],
        core["roth_ira_contributions"][0],
    )
    np.testing.assert_allclose(
        summary["roth_workplace_contributions"],
        core["roth_workplace_contributions"][0],
    )
    np.testing.assert_allclose(
        summary["roth_conversions"],
        core["roth_conversions"][0],
    )
    np.testing.assert_allclose(
        summary["roth_total_flows"],
        core["roth_total_flows"][0],
    )
    np.testing.assert_allclose(summary["ira_401k"], core["ira_401k"][0])
    np.testing.assert_allclose(summary["social_security"], core["breakdown_by_class"]["ss"][0])
    np.testing.assert_allclose(summary["pensions"], core["breakdown_by_class"]["pension"][0])
    np.testing.assert_allclose(summary["annuities"], core["breakdown_by_class"]["annuity"][0])
    np.testing.assert_allclose(summary["withdrawal"], core["breakdown_by_class"]["withdrawal"][0])
    np.testing.assert_allclose(summary["tax_funding_withdrawal"], core["breakdown_by_class"]["tax_funding_withdrawal"][0])
    np.testing.assert_allclose(summary["fund_expenses"], core["fund_expenses"][0])
    np.testing.assert_allclose(summary["bond_interest"], core["breakdown_by_class"]["bond_interest"][0])
    np.testing.assert_allclose(summary["cash_interest"], core["breakdown_by_class"]["cash_interest"][0])
    np.testing.assert_allclose(summary["qualified_equity_distributions"],core["breakdown_by_class"]["qualified_equity_distributions"][0],)
    np.testing.assert_allclose(summary["payroll_tax"],core["payroll_tax"][0])
    np.testing.assert_allclose(summary["social_security_payroll_tax"],core["social_security_payroll_tax"][0])
    np.testing.assert_allclose(summary["medicare_tax"],core["medicare_tax"][0])
    np.testing.assert_allclose(summary["additional_medicare_tax"],core["additional_medicare_tax"][0])
    np.testing.assert_allclose(summary["medicare_cost_husband"], core["medicare_cost_husband"][0])
    np.testing.assert_allclose(summary["medicare_cost_wife"], core["medicare_cost_wife"][0])
    np.testing.assert_allclose(summary["medicare_cost"], core["medicare_cost"][0])
    np.testing.assert_allclose(summary["magi"], core["magi"][0])
    np.testing.assert_allclose(summary["taxable_social_security"], core["taxable_social_security"][0])
    np.testing.assert_allclose(summary["federal_agi"], core["federal_agi"][0])
    np.testing.assert_allclose(summary["irmaa_husband"], core["irmaa_husband"][0])
    np.testing.assert_allclose(summary["irmaa_wife"], core["irmaa_wife"][0])
    np.testing.assert_allclose(summary["irmaa"], core["irmaa"][0])
    np.testing.assert_allclose(summary["irmaa_lookback_magi"], core["irmaa_lookback_magi"][0])
    np.testing.assert_array_equal(summary["irmaa_lookback_available"], core["irmaa_lookback_available"][0])
    np.testing.assert_allclose(summary["roth_assets"], core["roth_assets"][0])
    np.testing.assert_allclose(summary["hsa_assets"], core["hsa_assets"][0])
    np.testing.assert_allclose(summary["hsa_equity"], core["hsa_equity"][0])
    np.testing.assert_allclose(summary["hsa_bonds"], core["hsa_bonds"][0])
    np.testing.assert_allclose(summary["hsa_cash"], core["hsa_cash"][0])

    np.testing.assert_allclose(summary["federal_ordinary_tax"], core["federal_ordinary_tax"][0])
    np.testing.assert_allclose(
        summary["federal_qualified_dividend_tax"],
        core["federal_qualified_dividend_tax"][0],
    )
    np.testing.assert_allclose(summary["state_income_tax"], core["state_income_tax"][0])

    np.testing.assert_allclose(summary["emergency_pre_tax_used"], core["emergency_pre_tax_used"][0])

    np.testing.assert_allclose(summary["final_tax_delta"], core["final_tax_delta"][0])
    np.testing.assert_allclose(summary["final_tax_delta_deducted"], core["final_tax_delta_deducted"][0])
    np.testing.assert_allclose(summary["final_tax_delta_uncovered"], core["final_tax_delta_uncovered"][0])

    np.testing.assert_allclose(summary["roth_withdrawals"], core["roth_withdrawals"][0])
    np.testing.assert_allclose(summary["hsa_withdrawals"], core["hsa_withdrawals"][0])
    np.testing.assert_allclose(summary["hsa_qualified_withdrawals"], core["hsa_qualified_withdrawals"][0])
    np.testing.assert_allclose(summary["hsa_taxable_withdrawals"], core["hsa_taxable_withdrawals"][0])
    np.testing.assert_allclose(summary["hsa_employee_contributions"], core["hsa_employee_contributions"][0])
    np.testing.assert_allclose(summary["hsa_employer_contributions"], core["hsa_employer_contributions"][0])
    np.testing.assert_allclose(summary["hsa_total_contributions"], core["hsa_total_contributions"][0])

    np.testing.assert_array_equal(summary["husband_alive"], core["husband_alive"][0])
    np.testing.assert_array_equal(summary["wife_alive"], core["wife_alive"][0])
    np.testing.assert_array_equal(summary["husband_death_event"], core["husband_death_event"][0])
    np.testing.assert_array_equal(summary["wife_death_event"], core["wife_death_event"][0])
    np.testing.assert_array_equal(summary["survivor_state"], core["survivor_state"][0])
    np.testing.assert_allclose(summary["survivor_expense_factor"], core["survivor_expense_factor"][0])
    np.testing.assert_array_equal(summary["filing_status_single"], core["filing_status_single"][0])
    assert summary["terminal_year"] == -1
    assert summary["effective_end_index"] == 3

    assert summary["simulated_shortfall_rate"] == 12.5



def test_build_portfolio_plot_data_sub_categories_include_realestate_true(monkeypatch):
    from src.warpsimlab.sim import simulation as mod

    core = _core_for_extracts()
    sim_config = DummySimConfig(years_to_simulate=3, results_mode="sub_categories", include_realestate=True)

    captured = {"percentiles_args": None, "optional_calls": [], "ppd_kwargs": None}

    def fake_compute_portfolio_statistics(total_assets):
        captured["percentiles_args"] = (total_assets,)
        return {"median": [1, 2, 3, 4]}

    def fake_optional_stats(arr):
        captured["optional_calls"].append((arr,))
        return {"median": [9, 9, 9, 9], "src": id(arr)}

    @dataclass
    class CapturingPortfolioPlotData(FakePortfolioPlotData):
        def __post_init__(self):
            captured["ppd_kwargs"] = {
                "years": self.years,
                "percentiles": self.percentiles,
                "cash": self.cash,
                "bonds": self.bonds,
                "realestate": self.realestate,
                "pre_tax_assets": self.pre_tax_assets,
                "post_tax_assets": self.post_tax_assets,
                "raw_total_assets": self.raw_total_assets,
            }

    monkeypatch.setattr(mod, "compute_portfolio_statistics", fake_compute_portfolio_statistics, raising=True)
    monkeypatch.setattr(mod, "optional_stats", fake_optional_stats, raising=True)
    monkeypatch.setattr(mod, "PortfolioPlotData", CapturingPortfolioPlotData, raising=True)

    ppd = mod._build_portfolio_plot_data(core, sim_config)

    assert np.all(ppd.years == np.arange(0, 4))
    assert len(captured["percentiles_args"]) == 1
    assert captured["percentiles_args"][0] is core["total_assets"]

    assert len(captured["optional_calls"]) == 3
    assert captured["optional_calls"][0][0] is core["cash"]
    assert captured["optional_calls"][1][0] is core["bonds"]
    assert captured["optional_calls"][2][0] is core["real_estate"]

    assert captured["ppd_kwargs"]["cash"] is not None
    assert captured["ppd_kwargs"]["bonds"] is not None
    assert captured["ppd_kwargs"]["realestate"] is not None
    assert captured["ppd_kwargs"]["pre_tax_assets"] is None
    assert captured["ppd_kwargs"]["post_tax_assets"] is None
    assert captured["ppd_kwargs"]["raw_total_assets"] is core["total_assets"]



def test_build_portfolio_plot_data_sub_categories_include_realestate_false_sets_zeros(monkeypatch):
    from src.warpsimlab.sim import simulation as mod

    core = _core_for_extracts()
    sim_config = DummySimConfig(years_to_simulate=3, results_mode="sub_categories", include_realestate=False)

    def fake_compute_portfolio_statistics(*args, **kwargs):
        return {"median": [0, 0, 0, 0]}

    def fake_optional_stats(arr):
        return {"median": [1, 1, 1, 1]}

    monkeypatch.setattr(mod, "compute_portfolio_statistics", fake_compute_portfolio_statistics, raising=True)
    monkeypatch.setattr(mod, "optional_stats", fake_optional_stats, raising=True)
    monkeypatch.setattr(mod, "PortfolioPlotData", FakePortfolioPlotData, raising=True)

    ppd = mod._build_portfolio_plot_data(core, sim_config)

    assert isinstance(ppd.realestate, np.ndarray)
    np.testing.assert_allclose(ppd.realestate, np.zeros(4))
    assert ppd.raw_total_assets is core["total_assets"]



def test_build_portfolio_plot_data_pre_post_tax_realestate_optional(monkeypatch):
    from src.warpsimlab.sim import simulation as mod

    core = _core_for_extracts()
    sim_config = DummySimConfig(years_to_simulate=3, results_mode="pre_post_tax", include_realestate=False)

    def fake_compute_portfolio_statistics(*args, **kwargs):
        return {"median": [0, 0, 0, 0]}

    calls = []

    def fake_optional_stats(arr):
        calls.append(arr)
        return {"median": [2, 2, 2, 2]}

    monkeypatch.setattr(mod, "compute_portfolio_statistics", fake_compute_portfolio_statistics, raising=True)
    monkeypatch.setattr(mod, "optional_stats", fake_optional_stats, raising=True)
    monkeypatch.setattr(mod, "PortfolioPlotData", FakePortfolioPlotData, raising=True)

    ppd = mod._build_portfolio_plot_data(core, sim_config)

    assert ppd.pre_tax_assets is not None
    assert ppd.post_tax_assets is not None
    assert ppd.realestate is None
    assert ppd.raw_total_assets is core["total_assets"]
    assert calls[0] is core["pre_tax_assets"]
    assert calls[1] is core["post_tax_assets"]



def test_run_overlay_total_assets_line_returns_first_sim_total_assets(monkeypatch):
    from src.warpsimlab.sim import simulation as mod

    overlay_core = _core_for_extracts()

    def fake_simulate_yearly_portfolios(*args, **kwargs):
        assert kwargs["num_sims"] == 1
        return overlay_core

    monkeypatch.setattr(mod, "simulate_yearly_portfolios", fake_simulate_yearly_portfolios, raising=True)

    out = mod._run_overlay_total_assets_line(
        DummyPortfolio(),
        DummyPortfolio(),
        DummyPerson(),
        DummyPerson(),
        DummyExpenses(),
        DummySimConfig(),
    )

    np.testing.assert_allclose(out, overlay_core["total_assets"][0])



def _core_with_paths(total_assets):
    """Repeat the single-path extract core so every per-path array has one row per total_assets row."""
    total_assets = np.asarray(total_assets, dtype=float)
    path_count = total_assets.shape[0]
    core = {}
    for key, value in _core_for_extracts().items():
        if key == "breakdown_by_class":
            core[key] = {}
            for name, series in value.items():
                core[key][name] = np.repeat(series, path_count, axis=0)
        elif isinstance(value, np.ndarray) and value.ndim > 0:
            core[key] = np.repeat(value, path_count, axis=0)
        else:
            core[key] = value
    core["total_assets"] = total_assets
    return core


# Zero-based rows 1 and 2 deplete; row 1 recovers after reaching zero. Rows 4 and 5 deplete but lie beyond
# a four-path depletion sample, so they reveal whether the depletion calculation used extra paths.
SIX_PATH_ASSETS = np.array(
    [
        [100.0, 50.0, 10.0, 1.0],
        [100.0, 0.0, 10.0, 1.0],
        [100.0, 50.0, -1.0, 1.0],
        [100.0, 50.0, 10.0, 1.0],
        [100.0, 0.0, 0.0, 0.0],
        [100.0, -5.0, -5.0, -5.0],
    ]
)


def _install_path_count_core(monkeypatch, mod, calls):
    """Fake core execution that records each call and returns exactly the requested path count."""
    def fake_simulate_yearly_portfolios(*args, **kwargs):
        calls.append({"sim_config": args[5], "num_sims": kwargs["num_sims"]})
        return _core_with_paths(SIX_PATH_ASSETS[:kwargs["num_sims"]])

    def fake_compute_portfolio_statistics(*args, **kwargs):
        return {"median": [0, 0, 0, 0]}

    monkeypatch.setattr(mod, "simulate_yearly_portfolios", fake_simulate_yearly_portfolios, raising=True)
    monkeypatch.setattr(mod, "compute_portfolio_statistics", fake_compute_portfolio_statistics, raising=True)
    monkeypatch.setattr(mod, "PortfolioPlotData", FakePortfolioPlotData, raising=True)


def _run_dummy_pipeline(mod, sim_config, **kwargs):
    return mod.run_pipeline(
        DummyPortfolio(), DummyPortfolio(), DummyPerson(), DummyPerson(), DummyExpenses(), sim_config, **kwargs
    )


def test_pipeline_uses_production_monte_carlo_policy_constants():
    from src.warpsimlab.sim import simulation as mod
    from src.warpsimlab.utils import constants

    assert constants.DEFAULT_SIMULATIONS == 500
    assert constants.MONTE_CARLO_DEPLETION_RUNS == 250
    assert constants.MONTE_CARLO_COMPARISON_RUNS == 100
    assert constants.MAX_SIMULATIONS == 20000
    assert constants.MONTE_CARLO_SEED == 12345

    defaults = mod.run_pipeline.__kwdefaults__
    assert defaults["depletion_num_sims"] == constants.MONTE_CARLO_DEPLETION_RUNS


def test_run_pipeline_monte_carlo_depletion_reuses_first_paths_of_single_run(monkeypatch):
    from src.warpsimlab.sim import simulation as mod

    _disable_simulation_validation(monkeypatch, mod)
    calls = []
    _install_path_count_core(monkeypatch, mod, calls)

    sim_config = DummySimConfig(num_sims=6, calculate_simulated_shortfall_rate=True)
    result = _run_dummy_pipeline(mod, sim_config, depletion_num_sims=4)

    assert len(calls) == 1
    assert calls[0]["num_sims"] == 6
    assert calls[0]["sim_config"] is sim_config

    stats = result["depletion_statistics"]
    assert stats["scenario_count"] == 4
    assert stats["depleted_count"] == 2
    assert stats["depletion_percent"] == pytest.approx(50.0)
    assert result["summary_results"]["simulated_shortfall_rate"] == pytest.approx(50.0)
    assert result["portfolio_plot_data"].simulated_shortfall_rate == pytest.approx(50.0)

    # The displayed projection keeps every requested path.
    np.testing.assert_array_equal(result["core"]["total_assets"], SIX_PATH_ASSETS)


def test_run_pipeline_monte_carlo_below_depletion_count_generates_extra_paths_once_and_trims_projection(monkeypatch):
    from src.warpsimlab.sim import simulation as mod

    _disable_simulation_validation(monkeypatch, mod)
    calls = []
    _install_path_count_core(monkeypatch, mod, calls)

    sim_config = DummySimConfig(num_sims=2, calculate_simulated_shortfall_rate=True)
    result = _run_dummy_pipeline(mod, sim_config, depletion_num_sims=4)

    assert len(calls) == 1
    assert calls[0]["num_sims"] == 4

    stats = result["depletion_statistics"]
    assert stats["scenario_count"] == 4
    assert stats["depleted_count"] == 2
    assert stats["depletion_percent"] == pytest.approx(50.0)

    # Every per-path result keeps only the requested projection paths.
    np.testing.assert_array_equal(result["core"]["total_assets"], SIX_PATH_ASSETS[:2])
    for key, value in result["core"].items():
        if key == "breakdown_by_class":
            for series in value.values():
                assert series.shape[0] == 2
        elif isinstance(value, np.ndarray) and value.ndim > 0:
            assert value.shape[0] == 2, key
    np.testing.assert_array_equal(result["portfolio_plot_data"].raw_total_assets, SIX_PATH_ASSETS[:2])
    assert sim_config.num_sims == 2


def test_run_pipeline_rejects_core_with_too_few_depletion_paths(monkeypatch):
    from src.warpsimlab.sim import simulation as mod

    _disable_simulation_validation(monkeypatch, mod)

    def fake_simulate_yearly_portfolios(*args, **kwargs):
        return _core_with_paths(SIX_PATH_ASSETS[:3])

    monkeypatch.setattr(mod, "simulate_yearly_portfolios", fake_simulate_yearly_portfolios, raising=True)

    sim_config = DummySimConfig(num_sims=3, calculate_simulated_shortfall_rate=True)
    with pytest.raises(ValueError, match="Insufficient Monte Carlo paths for depletion statistics"):
        _run_dummy_pipeline(mod, sim_config, depletion_num_sims=4)


@pytest.mark.parametrize("depletion_num_sims", [0, -1, 20001, 4.0, True, "250"])
def test_run_pipeline_rejects_invalid_depletion_simulation_counts(monkeypatch, depletion_num_sims):
    from src.warpsimlab.sim import simulation as mod

    _disable_simulation_validation(monkeypatch, mod)
    calls = []
    _install_path_count_core(monkeypatch, mod, calls)

    sim_config = DummySimConfig(num_sims=6, calculate_simulated_shortfall_rate=True)
    with pytest.raises(ValueError, match="Depletion simulation count"):
        _run_dummy_pipeline(mod, sim_config, depletion_num_sims=depletion_num_sims)

    assert calls == []


def test_run_pipeline_sim_count_policy_forces_one_when_not_monte_carlo(monkeypatch):
    from src.warpsimlab.sim import simulation as mod

    _disable_simulation_validation(monkeypatch, mod)

    captured = {"num_sims": None}

    def fake_simulate_yearly_portfolios(*args, **kwargs):
        captured["num_sims"] = kwargs.get("num_sims")
        return _core_for_extracts()

    def fake_compute_portfolio_statistics(*args, **kwargs):
        return {"median": [0, 0, 0, 0]}

    monkeypatch.setattr(mod, "simulate_yearly_portfolios", fake_simulate_yearly_portfolios, raising=True)
    monkeypatch.setattr(mod, "compute_portfolio_statistics", fake_compute_portfolio_statistics, raising=True)
    monkeypatch.setattr(mod, "PortfolioPlotData", FakePortfolioPlotData, raising=True)

    sim_config = DummySimConfig(results_mode="pre_post_tax", num_sims=99)

    mod.run_pipeline(DummyPortfolio(), DummyPortfolio(), DummyPerson(), DummyPerson(), DummyExpenses(), sim_config)
    assert captured["num_sims"] == 1

    captured["num_sims"] = None
    mod.run_pipeline(
        DummyPortfolio(),
        DummyPortfolio(),
        DummyPerson(),
        DummyPerson(),
        DummyExpenses(),
        sim_config,
        force_num_sims=7,
    )
    assert captured["num_sims"] == 1



def test_run_pipeline_uses_force_num_sims_when_monte_carlo(monkeypatch):
    from src.warpsimlab.sim import simulation as mod

    _disable_simulation_validation(monkeypatch, mod)

    captured = {"num_sims": None}

    def fake_simulate_yearly_portfolios(*args, **kwargs):
        captured["num_sims"] = kwargs.get("num_sims")
        return _core_for_extracts()

    def fake_compute_portfolio_statistics(*args, **kwargs):
        return {"median": [0, 0, 0, 0]}

    monkeypatch.setattr(mod, "simulate_yearly_portfolios", fake_simulate_yearly_portfolios, raising=True)
    monkeypatch.setattr(mod, "compute_portfolio_statistics", fake_compute_portfolio_statistics, raising=True)
    monkeypatch.setattr(mod, "PortfolioPlotData", FakePortfolioPlotData, raising=True)

    sim_config = DummySimConfig(results_mode="risk_analysis", num_sims=123)

    mod.run_pipeline(DummyPortfolio(), DummyPortfolio(), DummyPerson(), DummyPerson(), DummyExpenses(), sim_config)
    assert captured["num_sims"] == 123

    mod.run_pipeline(
        DummyPortfolio(),
        DummyPortfolio(),
        DummyPerson(),
        DummyPerson(),
        DummyExpenses(),
        sim_config,
        force_num_sims=7,
    )
    assert captured["num_sims"] == 7



def test_run_pipeline_returns_expected_top_level_views(monkeypatch):
    from src.warpsimlab.sim import simulation as mod

    _disable_simulation_validation(monkeypatch, mod)

    def fake_simulate_yearly_portfolios(*args, **kwargs):
        return _core_for_extracts()

    def fake_compute_portfolio_statistics(*args, **kwargs):
        return {"median": [0, 0, 0, 0]}

    monkeypatch.setattr(mod, "simulate_yearly_portfolios", fake_simulate_yearly_portfolios, raising=True)
    monkeypatch.setattr(mod, "compute_portfolio_statistics", fake_compute_portfolio_statistics, raising=True)
    monkeypatch.setattr(mod, "PortfolioPlotData", FakePortfolioPlotData, raising=True)

    sim_config = DummySimConfig()

    result = mod.run_pipeline(
        DummyPortfolio(),
        DummyPortfolio(),
        DummyPerson(),
        DummyPerson(),
        DummyExpenses(),
        sim_config,
    )

    assert result["years"] == 3
    np.testing.assert_allclose(result["years_list"], np.arange(0, 4))
    np.testing.assert_allclose(result["net_income"], _core_for_extracts()["net_income"][0])
    np.testing.assert_allclose(result["net_profit"], _core_for_extracts()["net_profit"][0])
    np.testing.assert_allclose(result["taxes"], _core_for_extracts()["taxes"][0])
    np.testing.assert_allclose(result["expense_amt"], _core_for_extracts()["expense_amt"][0])

    assert set(result["breakdown_by_class"].keys()) == set(_core_for_extracts()["breakdown_by_class"].keys())
    assert "summary_results" in result
    assert "portfolio_plot_data" in result
    assert "core" in result



def test_run_pipeline_deterministic_depletion_runs_one_supplementary_monte_carlo_execution(monkeypatch):
    from src.warpsimlab.sim import simulation as mod

    _disable_simulation_validation(monkeypatch, mod)
    calls = []
    _install_path_count_core(monkeypatch, mod, calls)

    sim_config = DummySimConfig(
        results_mode="pre_post_tax",
        num_sims=99,
        include_realestate=True,
        calculate_simulated_shortfall_rate=True,
        sim_type="summary_sim",
    )
    result = _run_dummy_pipeline(mod, sim_config, depletion_num_sims=4)

    assert len(calls) == 2
    assert calls[0]["sim_config"] is sim_config
    assert calls[0]["num_sims"] == 1

    depletion_config = calls[1]["sim_config"]
    assert calls[1]["num_sims"] == 4
    assert depletion_config.num_sims == 4
    assert depletion_config.results_mode == "risk_analysis"
    assert depletion_config.risk_analysis_mode == "monte_carlo"
    assert depletion_config.sim_type == "portfolio_sim"
    assert depletion_config.include_realestate is False

    assert result["depletion_statistics"]["scenario_count"] == 4
    assert result["summary_results"]["simulated_shortfall_rate"] == pytest.approx(50.0)
    assert result["portfolio_plot_data"].simulated_shortfall_rate == pytest.approx(50.0)

    # The deterministic projection itself is unchanged by the supplementary run.
    np.testing.assert_array_equal(result["core"]["total_assets"], SIX_PATH_ASSETS[:1])
    assert sim_config.results_mode == "pre_post_tax"
    assert sim_config.include_realestate is True
    assert sim_config.num_sims == 99


@pytest.mark.parametrize("sim_type", ["cashflow_sim", "income_sim"])
def test_run_pipeline_non_portfolio_consumers_do_not_calculate_depletion(monkeypatch, sim_type):
    from src.warpsimlab.sim import simulation as mod

    _disable_simulation_validation(monkeypatch, mod)
    calls = []
    _install_path_count_core(monkeypatch, mod, calls)

    sim_config = DummySimConfig(results_mode="pre_post_tax", calculate_simulated_shortfall_rate=True, sim_type=sim_type)
    result = _run_dummy_pipeline(mod, sim_config)

    assert len(calls) == 1
    assert calls[0]["num_sims"] == 1
    assert result["depletion_statistics"] is None
    assert result["summary_results"]["simulated_shortfall_rate"] is None
    assert result["portfolio_plot_data"].simulated_shortfall_rate is None


@pytest.mark.parametrize("results_mode", ["fill", "risk_analysis"])
def test_run_pipeline_without_depletion_request_runs_only_requested_paths(monkeypatch, results_mode):
    from src.warpsimlab.sim import simulation as mod

    _disable_simulation_validation(monkeypatch, mod)
    calls = []
    _install_path_count_core(monkeypatch, mod, calls)

    sim_config = DummySimConfig(results_mode=results_mode, num_sims=2, calculate_simulated_shortfall_rate=False)
    result = _run_dummy_pipeline(mod, sim_config)

    expected_sims = 1
    if results_mode == "risk_analysis":
        expected_sims = 2

    assert len(calls) == 1
    assert calls[0]["num_sims"] == expected_sims
    assert result["depletion_statistics"] is None
    assert result["summary_results"]["simulated_shortfall_rate"] is None


def test_run_pipeline_historical_windows_depletion_uses_every_window(monkeypatch):
    from src.warpsimlab.sim import simulation as mod

    _disable_simulation_validation(monkeypatch, mod)
    calls = []
    _install_path_count_core(monkeypatch, mod, calls)

    sim_config = DummySimConfig(
        num_sims=6,
        risk_analysis_mode="historical_windows",
        include_realestate=False,
        calculate_simulated_shortfall_rate=True,
    )
    result = _run_dummy_pipeline(mod, sim_config, depletion_num_sims=4)

    assert len(calls) == 1
    assert calls[0]["sim_config"] is sim_config

    stats = result["depletion_statistics"]
    assert stats["scenario_count"] == 6
    assert stats["depleted_count"] == 4
    assert stats["depletion_percent"] == pytest.approx(400.0 / 6.0)
    np.testing.assert_array_equal(result["core"]["total_assets"], SIX_PATH_ASSETS)


def test_run_pipeline_overlay_tax_impacts_calls_overlay_with_flag_toggled_and_restored(monkeypatch):
    from src.warpsimlab.sim import simulation as mod

    _disable_simulation_validation(monkeypatch, mod)

    observed = {"during": None}

    def fake_simulate_yearly_portfolios(*args, **kwargs):
        return _core_for_extracts()

    def fake_compute_portfolio_statistics(*args, **kwargs):
        return {"median": [0, 0, 0, 0]}

    def fake_run_overlay_total_assets_line(*args, **kwargs):
        sim_config = args[-1]
        observed["during"] = sim_config.calculate_income_taxes
        return np.array([111.0, 222.0, 333.0, 444.0])

    monkeypatch.setattr(mod, "simulate_yearly_portfolios", fake_simulate_yearly_portfolios, raising=True)
    monkeypatch.setattr(mod, "compute_portfolio_statistics", fake_compute_portfolio_statistics, raising=True)
    monkeypatch.setattr(mod, "PortfolioPlotData", FakePortfolioPlotData, raising=True)
    monkeypatch.setattr(mod, "_run_overlay_total_assets_line", fake_run_overlay_total_assets_line, raising=True)

    sim_config = DummySimConfig(results_mode="risk_analysis", overlay_tax_impacts=True, calculate_income_taxes=True)

    result = mod.run_pipeline(
        DummyPortfolio(),
        DummyPortfolio(),
        DummyPerson(),
        DummyPerson(),
        DummyExpenses(),
        sim_config,
    )

    assert observed["during"] is False
    assert sim_config.calculate_income_taxes is True

    ppd = result["portfolio_plot_data"]
    assert hasattr(ppd, "median_without_taxes")
    np.testing.assert_allclose(ppd.median_without_taxes, np.array([111.0, 222.0, 333.0, 444.0]))



def test_run_pipeline_overlay_fund_expenses_impacts_calls_overlay_with_flag_toggled_and_restored(monkeypatch):
    from src.warpsimlab.sim import simulation as mod

    _disable_simulation_validation(monkeypatch, mod)

    observed = {"during": None}

    def fake_simulate_yearly_portfolios(*args, **kwargs):
        return _core_for_extracts()

    def fake_compute_portfolio_statistics(*args, **kwargs):
        return {"median": [0, 0, 0, 0]}

    def fake_run_overlay_total_assets_line(*args, **kwargs):
        sim_config = args[-1]
        observed["during"] = sim_config.use_fund_expenses
        return np.array([9.0, 9.0, 9.0, 9.0])

    monkeypatch.setattr(mod, "simulate_yearly_portfolios", fake_simulate_yearly_portfolios, raising=True)
    monkeypatch.setattr(mod, "compute_portfolio_statistics", fake_compute_portfolio_statistics, raising=True)
    monkeypatch.setattr(mod, "PortfolioPlotData", FakePortfolioPlotData, raising=True)
    monkeypatch.setattr(mod, "_run_overlay_total_assets_line", fake_run_overlay_total_assets_line, raising=True)

    sim_config = DummySimConfig(results_mode="risk_analysis", overlay_fund_expense_impacts=True, use_fund_expenses=True)

    result = mod.run_pipeline(
        DummyPortfolio(),
        DummyPortfolio(),
        DummyPerson(),
        DummyPerson(),
        DummyExpenses(),
        sim_config,
    )

    assert observed["during"] is False
    assert sim_config.use_fund_expenses is True

    ppd = result["portfolio_plot_data"]
    assert hasattr(ppd, "median_without_fund_expenses")
    np.testing.assert_allclose(ppd.median_without_fund_expenses, np.array([9.0, 9.0, 9.0, 9.0]))



def test_run_pipeline_overlay_combined_toggles_both_flags_and_restores(monkeypatch):
    from src.warpsimlab.sim import simulation as mod

    _disable_simulation_validation(monkeypatch, mod)

    observed = {"tax": None, "fund": None}

    def fake_simulate_yearly_portfolios(*args, **kwargs):
        return _core_for_extracts()

    def fake_compute_portfolio_statistics(*args, **kwargs):
        return {"median": [0, 0, 0, 0]}

    def fake_run_overlay_total_assets_line(*args, **kwargs):
        sim_config = args[-1]
        observed["tax"] = sim_config.calculate_income_taxes
        observed["fund"] = sim_config.use_fund_expenses
        return np.array([1.0, 2.0, 3.0, 4.0])

    monkeypatch.setattr(mod, "simulate_yearly_portfolios", fake_simulate_yearly_portfolios, raising=True)
    monkeypatch.setattr(mod, "compute_portfolio_statistics", fake_compute_portfolio_statistics, raising=True)
    monkeypatch.setattr(mod, "PortfolioPlotData", FakePortfolioPlotData, raising=True)
    monkeypatch.setattr(mod, "_run_overlay_total_assets_line", fake_run_overlay_total_assets_line, raising=True)

    sim_config = DummySimConfig(
        results_mode="risk_analysis",
        overlay_tax_impacts=True,
        overlay_fund_expense_impacts=True,
        calculate_income_taxes=True,
        use_fund_expenses=True,
    )

    result = mod.run_pipeline(
        DummyPortfolio(),
        DummyPortfolio(),
        DummyPerson(),
        DummyPerson(),
        DummyExpenses(),
        sim_config,
    )

    assert observed["tax"] is False
    assert observed["fund"] is False
    assert sim_config.calculate_income_taxes is True
    assert sim_config.use_fund_expenses is True

    ppd = result["portfolio_plot_data"]
    assert hasattr(ppd, "median_without_taxes_or_fund_expenses")
    np.testing.assert_allclose(ppd.median_without_taxes_or_fund_expenses, np.array([1.0, 2.0, 3.0, 4.0]))



def test_run_simulation_dispatches_by_sim_type(monkeypatch):
    from src.warpsimlab.sim import simulation as mod

    _disable_simulation_validation(monkeypatch, mod)

    pkg = "src.warpsimlab.sim"

    called = {"portfolio": 0, "income": 0, "summary": 0, "opbal": 0}

    def make_runner(name, ret):
        def runner(*args, **kwargs):
            called[name] += 1
            return ret
        return runner

    m_portfolio = ModuleType(f"{pkg}.run_sim_portfolio")
    m_portfolio.run_sim_portfolio = make_runner("portfolio", "P")

    m_income = ModuleType(f"{pkg}.run_sim_income")
    m_income.run_sim_income = make_runner("income", "I")

    m_summary = ModuleType(f"{pkg}.run_sim_summary")
    m_summary.run_sim_summary = make_runner("summary", "S")

    m_opbal = ModuleType(f"{pkg}.run_sim_operating_balance")
    m_opbal.run_sim_operating_balance = make_runner("opbal", "O")

    monkeypatch.setitem(sys.modules, f"{pkg}.run_sim_portfolio", m_portfolio)
    monkeypatch.setitem(sys.modules, f"{pkg}.run_sim_income", m_income)
    monkeypatch.setitem(sys.modules, f"{pkg}.run_sim_summary", m_summary)
    monkeypatch.setitem(sys.modules, f"{pkg}.run_sim_operating_balance", m_opbal)

    base_args = (DummyPortfolio(), DummyPortfolio(), DummyPerson(), DummyPerson(), DummyExpenses())

    cfg = DummySimConfig(sim_type="cashflow_sim")
    assert mod.run_simulation(*base_args, cfg) == "I"
    assert called["income"] == 1

    cfg = DummySimConfig(sim_type="operating_balance_sim")
    assert mod.run_simulation(*base_args, cfg) == "O"
    assert called["opbal"] == 1

    cfg = DummySimConfig(sim_type="portfolio_sim")
    assert mod.run_simulation(*base_args, cfg) == "P"
    assert called["portfolio"] == 1

    cfg = DummySimConfig(sim_type="summary_sim")
    assert mod.run_simulation(*base_args, cfg) == "S"
    assert called["summary"] == 1

    cfg = DummySimConfig(sim_type="unknown")
    assert mod.run_simulation(*base_args, cfg) is None
