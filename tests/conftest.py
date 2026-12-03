# tests/conftest.py

from types import SimpleNamespace

from src.warpsimlab.sim.simulationObject import SimulationConfig
from tests.architectural_helpers import make_market_period_selection

import pytest


@pytest.fixture
def diagnostic_home(tmp_path, monkeypatch):
    """Keep expected internal-error diagnostics inside this test's temporary home."""
    from src.warpsimlab.sim.engines import diagnosticEngine

    monkeypatch.setattr(diagnosticEngine, "Path", SimpleNamespace(home=lambda: tmp_path))
    return tmp_path


class PersonStub:
    def __init__(
        self,
        *,
        age,
        retire_age,
        income=0.0,
        ss=0.0,
        ss_age=70,
        pension=0.0,
        pension_age=100,
        annuity=0.0,
        annuity_age=100,
        annual_401k_contribution=0.0,
        annual_employer_match=0.0,
        annual_hsa_contribution=0.0,
        annual_hsa_employer_contribution=0.0,
        pension_inflation_adjustment_pct=0.0,
        medicare_start_age=65,
        medicare_annual_cost=0.0,
        modeled_death_age=None,
        sex=None,
    ):
        self.age = age
        self.retire_age = retire_age
        self.income = income
        self.ss = ss
        self.ss_age = ss_age
        self.pension = pension
        self.pension_age = pension_age
        self.annuity = annuity
        self.annuity_age = annuity_age
        self.annual_401k_contribution = annual_401k_contribution
        self.annual_employer_match = annual_employer_match
        self.annual_hsa_contribution = annual_hsa_contribution
        self.annual_hsa_employer_contribution = annual_hsa_employer_contribution
        self.pension_inflation_adjustment_pct = pension_inflation_adjustment_pct
        self.medicare_start_age = medicare_start_age
        self.medicare_annual_cost = medicare_annual_cost
        self.modeled_death_age = modeled_death_age
        self.sex = sex

class PortfolioStub:
    def __init__(
        self,
        *,
        equity_pre=0.0,
        equity_post=0.0,
        bond_pre=0.0,
        bond_post=0.0,
        cash_pre=0.0,
        cash_post=0.0,
        real_estate=0.0,
        equity_roth=0.0,
        bond_roth=0.0,
        cash_roth=0.0,
        hsa_cash=0.0,
        hsa_equity=0.0,
        hsa_bond=0.0,
    ):
        self.equity_pre = equity_pre
        self.equity_post = equity_post
        self.equity_roth = equity_roth

        self.bond_pre = bond_pre
        self.bond_post = bond_post
        self.bond_roth = bond_roth

        self.cash_pre = cash_pre
        self.cash_post = cash_post
        self.cash_roth = cash_roth

        self.hsa_cash = hsa_cash
        self.hsa_equity = hsa_equity
        self.hsa_bond = hsa_bond

        self.real_estate = real_estate

class DynamicExpensesStub:
    def __init__(self):
        self.expenses = []

    def add_expense(self, start_year, cost, end_year=None, comment="", is_hsa_eligible=False):
        self.expenses.append(
            {
                "start_year": start_year,
                "end_year": end_year,
                "cost": cost,
                "comment": comment,
                "is_hsa_eligible": is_hsa_eligible,
            }
        )

    def get_expense_breakdown_for_year(self, year):
        total = 0.0
        hsa_eligible = 0.0

        for exp in self.expenses:
            start = exp["start_year"]
            end = exp["end_year"]

            if year >= start and (end is None or year <= end):
                total += exp["cost"]

                if exp["is_hsa_eligible"]:
                    hsa_eligible += exp["cost"]

        return {
            "total": total,
            "hsa_eligible": hsa_eligible,
            "non_hsa": total - hsa_eligible,
        }


def make_config(**overrides):
    base = dict(
        start_year=2025,
        years_to_simulate=1,
        market_period_selection=make_market_period_selection(),
        inflation_delta=0.0,
        num_sims=1,
        risk_analysis_mode="monte_carlo",
        risk_analysis_plot_style="fill",
        historical_window_stride=1,
        historical_window_mode="rolling_overlapping_all",
        use_correlated_returns=True,
        fund_expense=0.0,
        use_fund_expenses=False,
        inflation_mode="nominal",
        results_mode="fill",
        include_rmd=False,
        calculate_income_taxes=False,
        calculate_payroll_taxes=False,
        tax_filing_status="Single",
        calculate_state_taxes=False,
        state_of_residence="TX",
        irmaa_enabled=False,
        historical_magi={"two_years_prior": None, "one_year_prior": None},
        second_person_enabled=False,
        post_tax_equity_dividend_yield=0.0,
        sim_type="portfolio_sim",
        sim_initial_allocation_mode="none",
        custom_stock=0.0,
        custom_bonds=0.0,
        custom_cash=1.0,
        annotate_plots=False,
        constant_y_plots=False,
        rebalance_every_year=False,
        include_realestate=False,
        output_csv="None",
        csv_output_dir=None,
        retirement_withdraw_mode="Off",
        retirement_withdraw_pct=4.0,
        retirement_withdraw_dollars=0.0,
        sequence_risk_enabled=False,
        sequence_risk_timing="None",
        sequence_risk_start_year_offset=0,
        sequence_risk_length="Medium",
        sequence_risk_depth="Moderate",
        always_use_expense_mode=True,
        scenario_expense_multiplier=1.0,
        overlay_tax_impacts=False,
        special_income_streams=[],
        roth_flows=[],
        overlay_fund_expense_impacts=False,
        overlay_household_expenses=False,
        overlay_profit_loss=True,
        overlay_retirement_age=False,
        calculate_simulated_shortfall_rate=False,
        show_simulated_shortfall_rate=False,
        use_snapshot_annotations=False,
        user_annotation_strings=[],
    )
    base.update(overrides)
    return SimulationConfig(**base)


@pytest.fixture
def scenario_builders():
    return SimpleNamespace(
        Person=PersonStub,
        Portfolio=PortfolioStub,
        DynamicExpenses=DynamicExpensesStub,
        make_config=make_config,
    )



def pytest_addoption(parser):
    parser.addoption("--require-tk", action="store_true", help="Fail when a GUI test cannot initialize Tcl/Tk")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    report = yield
    if item.config.getoption("--require-tk") and report.skipped and call.excinfo is not None:
        reason = str(call.excinfo.value)
        if reason.startswith(("Tk not available", "Tk unavailable")):
            report.outcome = "failed"
            report.longrepr = f"Tcl/Tk test environment initialization failed: {reason}"
    return report


@pytest.fixture
def short_history(tmp_path_factory):
    """Keep repeated report and persistence workflows on a bounded real calendar span."""
    import json
    from pathlib import Path

    from src.warpsimlab.utils.io_utils import get_data_file_path

    output = tmp_path_factory.mktemp("short_history")
    paths = {}
    for setting, filename in (("historical_asset_returns_file", "us_asset_returns.json"),
                              ("historical_inflation_file", "us_inflation.json")):
        dataset = json.loads(Path(get_data_file_path(filename)).read_text(encoding="utf-8"))
        dataset["data"] = [row for row in dataset["data"] if 1985 <= row[0] <= 2004]
        dataset["metadata"].update(first_year=1985, last_year=2004, observations=20)
        path = output / filename
        path.write_text(json.dumps(dataset), encoding="utf-8")
        paths[setting] = str(path)
    return paths
