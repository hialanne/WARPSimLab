# gui_scenarioState.py

from dataclasses import replace

import copy

from src.warpsimlab.gui.scenario.gui_scenarioSnapshots import ScenarioSnapshots
from src.warpsimlab.sim.simulation import run_pipeline
from src.warpsimlab.utils.constants import MONTE_CARLO_COMPARISON_RUNS
from src.warpsimlab.gui.gui_annotations import build_scenario_explorer_annotations
from src.warpsimlab.sim.engines.portfolioEngine import (
    compute_portfolio_asset_values, apply_starting_allocation,
    apply_household_allocation as apply_scenario_allocation
)
from dataclasses import dataclass


@dataclass
class ScenarioResultMetrics:
    ending_portfolio: float
    ending_cash_flow: float
    lifetime_funding_gap: float
    lifetime_taxes: float
    ending_pre_tax: float
    ending_after_tax: float
    ending_roth: float
    ending_hsa: float


@dataclass
class ScenarioAssumptions:
    husband_age: float
    husband_retire_age: float
    husband_ss_age: float
    wife_age: float | None
    wife_retire_age: float | None
    wife_ss_age: float | None
    inflation_adjustment: float
    fund_expense: float
    dynamic_label: str
    dynamic_value: float
    stock: float
    bonds: float
    cash: float
    rebalance_every_year: bool


@dataclass
class ScenarioResultsViewModel:
    original_metrics: ScenarioResultMetrics
    changed_metrics: ScenarioResultMetrics
    original_assumptions: ScenarioAssumptions
    changed_assumptions: ScenarioAssumptions


def compute_portfolio_percentages(portfolios):
    stocks, bonds, cash = compute_portfolio_asset_values(portfolios)
    total = stocks + bonds + cash
    if total <= 0:
        return 0, 0, 100

    stock_pct = round(stocks / total * 100)
    bond_pct = round(bonds / total * 100)
    return stock_pct, bond_pct, 100 - stock_pct - bond_pct


class ScenarioSessionState:
    """Owns mutable simulation state for one Scenario Explorer session."""

    def __init__(self):
        self.baseline_person_snapshots = None
        self.baseline_portfolio_snapshots = None
        self.baseline_retirement_snapshots = None
        self.person_snapshots = None
        self.portfolio_snapshots = None
        self.retirement_snapshots = None
        self.baseline_results = None
        self.scenario_results = None

class ScenarioStateManager:
    """
    Owns Scenario Explorer snapshots and baseline/scenario simulation results.
    """

    def __init__(self, main_gui, session_state):
        self.main_gui = main_gui
        self.session_state = session_state


    def build_snapshots_from_truth(self):
        s = self.session_state
        controls = self.main_gui.simulation_controls

        s.baseline_person_snapshots = {"husband": self.main_gui._person_for_sim(self.main_gui.husband)}
        if controls.get("second_person_enabled", False):
            s.baseline_person_snapshots["wife"] = self.main_gui._person_for_sim(self.main_gui.wife)

        s.baseline_portfolio_snapshots = {"husband": self.main_gui._portfolio_for_sim(self.main_gui.husband_portfolio)}
        if controls.get("second_person_enabled", False):
            s.baseline_portfolio_snapshots["wife"] = self.main_gui._portfolio_for_sim(self.main_gui.wife_portfolio)

        sim_config = self.main_gui.build_simulation_from_gui(sim_type="portfolio_sim")
        apply_starting_allocation(s.baseline_portfolio_snapshots, sim_config)

        s.baseline_retirement_snapshots = ScenarioSnapshots()
        s.baseline_retirement_snapshots.fund_expense = self.main_gui.simulation_settings.get("fund_expense")
        s.baseline_retirement_snapshots.rebalance_every_year = bool(self.main_gui.simulation_settings["rebalance_every_year"])

        s.person_snapshots = copy.deepcopy(s.baseline_person_snapshots)
        s.portfolio_snapshots = copy.deepcopy(s.baseline_portfolio_snapshots)
        s.retirement_snapshots = copy.deepcopy(s.baseline_retirement_snapshots)


    def capture_baseline_from_scenario(self):
        s = self.session_state
        s.baseline_person_snapshots = copy.deepcopy(s.person_snapshots)
        s.baseline_portfolio_snapshots = copy.deepcopy(s.portfolio_snapshots)
        s.baseline_retirement_snapshots = copy.deepcopy(s.retirement_snapshots)


    def _adjust_retirement_benefits_year_by_year(self, snapshot, baseline):
        ss_factors = {62: 0.70, 63: 0.75, 64: 0.80, 65: 0.867, 66: 0.933, 67: 1.0, 68: 1.08, 69: 1.16, 70: 1.24}

        baseline_ss_age = min(max(baseline.ss_age, 62), 70)
        new_ss_age = min(max(snapshot.ss_age, 62), 70)
        baseline_factor = ss_factors[baseline_ss_age]
        new_factor = ss_factors[new_ss_age]

        if baseline_factor > 0:
            baseline_pia = baseline.ss / baseline_factor
        else:
            baseline_pia = baseline.ss

        snapshot.ss = round(baseline_pia * new_factor, 2)
        snapshot.pension = baseline.pension
        snapshot.annuity = baseline.annuity
        snapshot.pension_age = snapshot.retire_age
        snapshot.annuity_age = snapshot.retire_age


    def apply_control_values(self, values):
        s = self.session_state
        controls = self.main_gui.simulation_controls
        expense_mode = controls.get("always_use_expense_mode", False)

        s.retirement_snapshots.calculate_real_dollars = values.calculate_real_dollars
        s.retirement_snapshots.delta_inflation = float(values.inflation_adjustment)
        s.retirement_snapshots.fund_expense = values.fund_expense
        s.retirement_snapshots.custom_stock_percent = values.stocks
        s.retirement_snapshots.custom_bonds_percent = values.bonds
        s.retirement_snapshots.custom_cash_percent = values.cash

        if expense_mode:
            s.retirement_snapshots.scenario_expense_multiplier = values.dynamic_value / 100.0
        else:
            s.retirement_snapshots.scenario_withdraw_pct = values.dynamic_value

        husband_snapshot = s.person_snapshots.get("husband")
        husband_baseline = s.baseline_person_snapshots.get("husband")
        husband_snapshot.retire_age = values.husband_ret_age
        husband_snapshot.ss_age = values.husband_ss_age
        self._adjust_retirement_benefits_year_by_year(husband_snapshot, husband_baseline)

        wife_snapshot = None
        if controls.get("second_person_enabled", False):
            wife_snapshot = s.person_snapshots.get("wife")
            wife_baseline = s.baseline_person_snapshots.get("wife")
            if wife_snapshot is not None and values.wife_ret_age is not None:
                wife_snapshot.retire_age = values.wife_ret_age
                wife_snapshot.ss_age = values.wife_ss_age
                self._adjust_retirement_benefits_year_by_year(wife_snapshot, wife_baseline)

        s.retirement_snapshots.use_snapshot_annotations = values.enable_annotations

        baseline_stocks, baseline_bonds, baseline_cash = compute_portfolio_percentages(s.baseline_portfolio_snapshots)
        s.retirement_snapshots.annotation_strings = build_scenario_explorer_annotations(
            main_gui=self.main_gui, tmp_ret_age_h=values.husband_ret_age, tmp_ret_age_w=values.wife_ret_age,
            inflation_adjustment=values.inflation_adjustment, fund_expense=values.fund_expense,
            stocks=values.stocks, bonds=values.bonds, cash=values.cash, baseline_stocks=baseline_stocks,
            baseline_bonds=baseline_bonds, baseline_cash=baseline_cash, wife_snapshot=wife_snapshot,
            scenario_expense_multiplier=s.retirement_snapshots.scenario_expense_multiplier,
            scenario_withdraw_pct=s.retirement_snapshots.scenario_withdraw_pct
        )


    def clone_result_inputs(self, persons, portfolios, retirement_snapshots):
        persons_copy = copy.deepcopy(persons)
        portfolios_copy = copy.deepcopy(portfolios)
        retirement_copy = copy.deepcopy(retirement_snapshots)
        return persons_copy, portfolios_copy, retirement_copy


    def compute_results_from_inputs(self, persons, portfolios, retirement_snapshots, include_realestate, plot_style):
        persons_copy, portfolios_copy, retirement_copy = self.clone_result_inputs(persons, portfolios, retirement_snapshots)

        sim_config = self.main_gui.build_simulation_from_gui(sim_type='portfolio_sim', use_snapshots=True, retirement_snapshots=retirement_copy)
        baseline_portfolios = self.session_state.baseline_portfolio_snapshots
        baseline_stocks, baseline_bonds, _ = compute_portfolio_percentages(baseline_portfolios)
        stocks_changed = retirement_copy.custom_stock_percent != baseline_stocks
        bonds_changed = retirement_copy.custom_bonds_percent != baseline_bonds

        if stocks_changed or bonds_changed:
            original_values = compute_portfolio_asset_values(baseline_portfolios)
            original_total = sum(original_values)
            if original_total > 0:
                target_stocks = original_values[0] * 100.0 / original_total
                target_bonds = original_values[1] * 100.0 / original_total
            else:
                target_stocks = 0.0
                target_bonds = 0.0

            if stocks_changed:
                target_stocks = retirement_copy.custom_stock_percent

            if bonds_changed:
                target_bonds = retirement_copy.custom_bonds_percent

            if target_stocks + target_bonds > 100.0:
                if stocks_changed and not bonds_changed:
                    target_bonds = 100.0 - target_stocks
                elif bonds_changed and not stocks_changed:
                    target_stocks = 100.0 - target_bonds

            apply_scenario_allocation(portfolios_copy, target_stocks, target_bonds)

        # Results, Income and Cash Flow always use the deterministic projection.
        monte_carlo = plot_style == "monte_carlo"
        if monte_carlo:
            plot_style = "fill"

        sim_config = replace(
            sim_config, results_mode=plot_style, include_realestate=bool(include_realestate),
            sim_initial_allocation_mode="original-allocation",
            show_simulated_shortfall_rate=False, calculate_simulated_shortfall_rate=False
        )

        husband = persons_copy["husband"]
        if sim_config.second_person_enabled:
            wife = persons_copy.get("wife")
        else:
            wife = None

        husband_portfolio = portfolios_copy["husband"]
        if wife:
            wife_portfolio = portfolios_copy.get("wife")
        else:
            wife_portfolio = None

        inputs = (husband_portfolio, wife_portfolio, husband, wife, self.main_gui.expensesDict)
        p = run_pipeline(*inputs, sim_config, build_plot_data=not monte_carlo)

        # Only the portfolio plot uses Monte Carlo. Keep the deterministic summary
        # and cash flows, and skip the separate depletion calculation.
        portfolio_config = sim_config
        if monte_carlo:
            portfolio_config = replace(
                sim_config, results_mode="risk_analysis", risk_analysis_mode="monte_carlo",
                risk_analysis_plot_style="fill", include_realestate=False,
                num_sims=MONTE_CARLO_COMPARISON_RUNS
            )
            risk = run_pipeline(*inputs, portfolio_config, balances_only=True)
            p["portfolio_plot_data"] = risk["portfolio_plot_data"]

        return {
            "p": p, "sim_config": sim_config, "portfolio_config": portfolio_config,
            "husband": husband, "wife": wife, "retirement_snapshots": retirement_copy,
        }


    def compute_baseline_results(self, include_realestate, plot_style):
        s = self.session_state
        s.baseline_results = self.compute_results_from_inputs(
            s.baseline_person_snapshots, s.baseline_portfolio_snapshots, s.baseline_retirement_snapshots,
            include_realestate, plot_style
        )


    def compute_scenario_results(self, include_realestate, plot_style):
        s = self.session_state
        s.scenario_results = self.compute_results_from_inputs(
            s.person_snapshots, s.portfolio_snapshots, s.retirement_snapshots, include_realestate, plot_style
        )
        return s.scenario_results


    def _build_result_metrics(self, result):
        summary = result["p"]["summary_results"]
        flow_end_index = len(summary["net_cash_flow"]) - 1

        if summary.get("terminal_year", -1) >= 0 and flow_end_index > 0:
            flow_end_index -= 1

        # Ending Portfolio excludes real estate regardless of the plot setting.
        ending_portfolio = (
            summary["pre_tax_assets"][-1]
            + summary["post_tax_assets"][-1]
            + summary["roth_assets"][-1]
            + summary["hsa_assets"][-1]
        )

        return ScenarioResultMetrics(
            ending_portfolio=ending_portfolio,
            ending_cash_flow=summary["net_cash_flow"][flow_end_index],
            lifetime_funding_gap=sum(summary["funding_gap"]),
            lifetime_taxes=sum(summary["taxes"]),
            ending_pre_tax=summary["pre_tax_assets"][-1],
            ending_after_tax=summary["post_tax_assets"][-1],
            ending_roth=summary["roth_assets"][-1],
            ending_hsa=summary["hsa_assets"][-1]
        )


    def _build_result_assumptions(self, result):
        sim = result["sim_config"]
        husband = result["husband"]
        wife = result["wife"]

        if sim.always_use_expense_mode:
            dynamic_label = "Expense Multiplier"
            dynamic_value = sim.scenario_expense_multiplier * 100
        else:
            dynamic_label = "Withdrawal Rate"
            dynamic_value = sim.retirement_withdraw_pct

        if wife is not None:
            wife_age = wife.age
            wife_retire_age = wife.retire_age
            wife_ss_age = wife.ss_age
        else:
            wife_age = None
            wife_retire_age = None
            wife_ss_age = None

        return ScenarioAssumptions(
            husband_age=husband.age, 
            husband_retire_age=husband.retire_age, 
            husband_ss_age=husband.ss_age,
            wife_age=wife_age,
            wife_retire_age=wife_retire_age,
            wife_ss_age=wife_ss_age,
            inflation_adjustment=sim.inflation_delta * 100.0,
            fund_expense=sim.fund_expense * 100,
            dynamic_label=dynamic_label,
            dynamic_value=dynamic_value, 
            stock=sim.custom_stock * 100,
            bonds=sim.custom_bonds * 100,
            cash=sim.custom_cash * 100,
            rebalance_every_year=bool(sim.rebalance_every_year),
        )


    def build_results_view_model(self):
        s = self.session_state

        if s.baseline_results is None or s.scenario_results is None:
            return None

        return ScenarioResultsViewModel(
            original_metrics=self._build_result_metrics(s.baseline_results),
            changed_metrics=self._build_result_metrics(s.scenario_results),
            original_assumptions=self._build_result_assumptions(s.baseline_results),
            changed_assumptions=self._build_result_assumptions(s.scenario_results)
        )