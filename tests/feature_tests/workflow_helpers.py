"""Headless GUI state with real configuration, persistence and finance methods."""

import copy
from types import SimpleNamespace

from src.warpsimlab.gui.gui_editors import PortfolioSimulatorGUI_EditorsMixin
from src.warpsimlab.gui.gui_init import PortfolioSimulatorGUI
from src.warpsimlab.gui.gui_io import PortfolioSimulatorGUI_IOMixin
from src.warpsimlab.gui.gui_navigation import PortfolioSimulatorGUI_NavigationMixin
from src.warpsimlab.gui.gui_run import PortfolioSimulatorGUI_RunMixin
from src.warpsimlab.utils.market_statistics import MarketStatistics
from tests.architectural_helpers import FACTORY_PLAN_CONTROLS, make_execution_case


class WorkflowGUI(PortfolioSimulatorGUI_RunMixin, PortfolioSimulatorGUI_IOMixin,
                  PortfolioSimulatorGUI_NavigationMixin, PortfolioSimulatorGUI_EditorsMixin):
    # The application class owns the authoritative portfolio setting defaults.
    PORTFOLIO_SETTINGS_DEFAULTS = PortfolioSimulatorGUI.PORTFOLIO_SETTINGS_DEFAULTS
    # Loading a file starts from the application's own empty household.
    _initialize_empty_household = PortfolioSimulatorGUI._initialize_empty_household


def make_gui(tmp_path, **overrides):
    case = make_execution_case(**overrides)
    config = case["sim_config"]
    gui = WorkflowGUI()
    for name in ("husband", "wife", "husband_portfolio", "wife_portfolio"):
        setattr(gui, name, case[name])
    # GUI initialization assigns explicit sexes; generic Person objects default to None.
    gui.husband.sex = "male"
    gui.wife.sex = "female"
    gui.expensesDict = case["expenses"]
    gui.simulation_controls = {k: copy.deepcopy(v) for k, v in vars(config).items()
                               if not k.startswith("_")}
    # Start from the GUI portfolio defaults, as GUI initialization does. The GUI represents the
    # simulator's keep-current-allocation mode as its default "dont-rebalance" selection.
    gui.simulation_settings = dict(PortfolioSimulatorGUI.PORTFOLIO_SETTINGS_DEFAULTS, start_year=config.start_year,
        years_to_simulate=config.years_to_simulate, num_sims=config.num_sims,
        fund_expense=config.fund_expense * 100, use_fund_expenses=config.use_fund_expenses,
        rebalance_every_year=config.rebalance_every_year, longevity_mode="custom_death_age", fixed_years_to_simulate=8)
    gui.market_statistics = MarketStatistics()
    gui.market_period_selection = copy.deepcopy(config.market_period_selection)
    for name in ("historical_magi", "special_income_streams", "roth_flows", "qcd_settings"):
        setattr(gui, name, copy.deepcopy(getattr(config, name)))
    # Only the event loop and file pickers are replaced; domain objects and
    # all GUI-to-simulation conversion methods remain production implementations.
    gui.root = SimpleNamespace(focus_get=lambda: None, update_idletasks=lambda: None)
    gui.edit_frame_container = SimpleNamespace(winfo_children=lambda: [])
    gui.mode_var = SimpleNamespace(get=lambda: "Advanced")
    gui.warpsimlab_version = "feature-test"
    gui.loaded_data_file = None
    gui.get_default_warpsimlab_dir = lambda: tmp_path
    gui._get_recent_data_dirs_file = lambda: tmp_path / "recent.json"
    output = dict(generate_html=True, generate_csv=True, open_report_in_browser=False)
    gui.report_options = {
        "executive_summary": dict(include_simulation_summary=True,
            include_assumptions_appendix=True, output_format="HTML"),
        "year_by_year_details": dict(output, table_detail="Detailed"),
        "tax_report": dict(output=output, sections=dict(include_roth_analysis=True,
            include_hsa_analysis=True, include_rmd_analysis=True)),
        "estate_report": dict(output=dict(generate_html=True, open_report_in_browser=False)),
        "monte_carlo_risk": dict(output=output, analysis=dict(include_percentile_table=True)),
        "historical_window_risk": dict(output=output, analysis=dict(include_percentile_table=True)),
        "asset_allocation_comparison": dict(output=output, equity_percentages=[20, 80]),
        "spending_comparison": dict(output=output, spending_percentages=[80, 120]),
        "retirement_ss_comparison": dict(output=output, retirement_ages=[68, 70],
                                         social_security_ages=[68, 70]),
    }
    return gui


def plan_controls(gui):
    """Copy the plan settings that financial files do not store."""
    return {name: copy.deepcopy(gui.simulation_controls[name]) for name in FACTORY_PLAN_CONTROLS}


def reselect_plan_controls(gui, chosen):
    """Verify that loading restored the factory values, then choose the unsaved settings again as a user would."""
    assert plan_controls(gui) == FACTORY_PLAN_CONTROLS
    gui.simulation_controls.update(copy.deepcopy(chosen))


def inputs_from_gui(gui, sim_type="portfolio_sim"):
    couple = gui.simulation_controls["second_person_enabled"]
    return dict(husband=gui._person_for_sim(gui.husband),
        wife=gui._person_for_sim(gui.wife) if couple else None,
        husband_portfolio=gui._portfolio_for_sim(gui.husband_portfolio),
        wife_portfolio=gui._portfolio_for_sim(gui.wife_portfolio) if couple else None,
        expenses=gui.expensesDict, sim_config=gui.build_simulation_from_gui(sim_type))
