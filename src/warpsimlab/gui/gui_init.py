# gui_init.py

#
# Version string is defined after imports.
#

import subprocess
import tkinter.font as tkfont
from tkinter import messagebox, ttk
import tkinter as tk

from datetime import datetime
import os
import sys

from src.warpsimlab.utils.constants import *
from src.warpsimlab.gui.gui_run import PortfolioSimulatorGUI_RunMixin
from src.warpsimlab.gui.gui_normalIncome import *
from src.warpsimlab.gui.gui_specialIncome import SpecialIncomeEditFrame
from src.warpsimlab.utils.io_utils import *
from src.warpsimlab.utils.market_statistics import MarketStatistics
from src.warpsimlab.gui.gui_portfolioDollars import *
from src.warpsimlab.dataClasses.portfolio import Portfolio
from src.warpsimlab.gui.gui_historicalData import *
from src.warpsimlab.gui.gui_portfolioSimulation import *
from src.warpsimlab.gui.gui_simulationControls import *
from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
from src.warpsimlab.gui.gui_main import MainHomeFrame
from src.warpsimlab.gui.gui_tutorial import TutorialFrame
from src.warpsimlab.gui.scenario.gui_scenarioSnapshots import *
from src.warpsimlab.gui.gui_io import *
from src.warpsimlab.gui.gui_io import PortfolioSimulatorGUI_IOMixin
from src.warpsimlab.gui.scenario.gui_scenarioController import ScenarioController
from src.warpsimlab.gui.gui_navigation import PortfolioSimulatorGUI_NavigationMixin
from src.warpsimlab.gui.gui_editors import PortfolioSimulatorGUI_EditorsMixin
from src.warpsimlab.gui.reports.gui_reports import PortfolioSimulatorGUI_ReportsMixin
from .gui_notes import NotesFrame
from src.warpsimlab.gui.gui_expenses import ExpensesEditFrame
from src.warpsimlab.gui.gui_taxes import TaxesEditFrame
from src.warpsimlab.gui.gui_roth import RothEditFrame
from src.warpsimlab.gui.gui_realEstate import RealEstateEditFrame
from src.warpsimlab.gui.gui_derivedStatistics import DerivedStatisticsFrame
from src.warpsimlab.gui.gui_guidedTutorial import GuidedTutorialController
from src.warpsimlab.gui.gui_tutorial_definitions import (
    build_basic_tutorial_steps,
    build_advanced_building_tutorial_steps,
    build_advanced_analysis_tutorial_steps,
)

from src.warpsimlab.gui.gui_settings import load_display_settings, save_display_settings
from src.warpsimlab.gui.gui_display import PortfolioSimulatorGUI_DisplayMixin


WARPSIMLAB_VERSION = "4.7.0"
WARPSIMLAB_TITLE = f"WARPSimLab version {WARPSIMLAB_VERSION}"

SCREEN_DEBUG = False
SCENARIO_DEBUG = False

class PortfolioSimulatorGUI(
    PortfolioSimulatorGUI_DisplayMixin, PortfolioSimulatorGUI_NavigationMixin,
    PortfolioSimulatorGUI_EditorsMixin, PortfolioSimulatorGUI_ReportsMixin,
    PortfolioSimulatorGUI_RunMixin, PortfolioSimulatorGUI_IOMixin
):
    PORTFOLIO_SETTINGS_DEFAULTS = {
        "use_fund_expenses": True,
        "initial_allocation_mode": "dont-rebalance",
        "rebalance_every_year": True,
        "custom_stock": 0.0,
        "custom_bonds": 0.0,
        "custom_cash": 100.0,
    }

    def _warn_legacy_xwayland_scaling(self):
        if sys.platform != "linux":
            return

        if os.environ.get("XDG_SESSION_TYPE", "").lower() != "wayland":
            return

        if "gnome" not in os.environ.get("XDG_CURRENT_DESKTOP", "").lower():
            return

        try:
            result = subprocess.run(
                ["gsettings", "get", "org.gnome.mutter.wayland", "xwayland-scaling-factor"],
                capture_output=True, text=True, timeout=2, check=False
            )
            if result.returncode != 0 or float(result.stdout.strip()) != 0.0:
                return
        except (OSError, subprocess.SubprocessError, ValueError):
            return

        self._show_legacy_xwayland_warning()


    def _show_legacy_xwayland_warning(self):
        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        dialog.title("WARPSimLab - Ubuntu Display Scaling")
        dialog.transient(self.root)
        dialog.resizable(False, False)

        screen_width = dialog.winfo_screenwidth()
        screen_height = dialog.winfo_screenheight()
        width = max(360, min(800, screen_width - 100))
        wrap_width = width - 60

        style = ttk.Style(dialog)
        base = style.lookup("TFrame", "background") or dialog.cget("background")
        red, green, blue = dialog.winfo_rgb(base)
        background = "#{:02x}{:02x}{:02x}".format(
            int(red / 257 * 0.92), int(green / 257 * 0.92), int(blue / 257 * 0.92)
        )

        dialog.configure(background=background)

        content = tk.Frame(dialog, bg=background, padx=20, pady=20)
        content.pack(fill="both", expand=True)
        foreground = style.lookup("TLabel", "foreground") or "#000000"

        dialog._heading_font = tkfont.nametofont("TkDefaultFont").copy()
        dialog._heading_font.configure(weight="bold")
        tk.Label(
            content, text="Ubuntu display scaling compatibility",
            font=dialog._heading_font, wraplength=wrap_width,
            justify="left", bg=background, fg=foreground
        ).pack(anchor="w", pady=(0, 12))

        tk.Label(
            content,
            text="WARPSimLab detected automatic scaling for legacy applications. "
                 "This can cause oversized fonts and clipped controls.\n\n"
                 "Open Ubuntu Settings > Displays and turn off "
                 "'Built-in Scaling for Legacy Apps'.\n\n"
                 "Note: At 100% display scaling, Ubuntu hides this setting. "
                 "To change it, temporarily select 125% scaling, turn off "
                 "'Built-in Scaling for Legacy Apps', then return to 100%.\n\n"
                 "Keep your preferred display scaling percentage, then restart WARPSimLab.",
            wraplength=wrap_width, justify="left", bg=background, fg=foreground
        ).pack(anchor="w", pady=(0, 16))

        ttk.Button(content, text="Continue", command=dialog.destroy).pack(anchor="e")

        dialog.update_idletasks()
        height = dialog.winfo_reqheight()
        x = (screen_width - width) // 2
        y = (screen_height - height) // 2

        dialog.geometry(f"{width}x{height}+{x}+{y}")
        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
        dialog.deiconify()
        dialog.attributes("-topmost", True)
        dialog.lift()
        dialog.after_idle(dialog.grab_set)
        dialog.after_idle(dialog.focus_force)


    def __init__(self, root):
        self.root = root
        self.screen_debug = SCREEN_DEBUG
        self.scenario_debug = SCENARIO_DEBUG

        self.legal_accepted = False
        self.warpsimlab_version = WARPSIMLAB_VERSION
        self.loaded_data_file = None

        root.title(WARPSIMLAB_TITLE)

        # Diagnostic code to replicate a Mac's dark mode.
        # self._apply_dark_mode_diagnostic_theme()

        self.display_settings = load_display_settings()
        self.root._warpsimlab_display_settings = self.display_settings
        self._apply_main_window_startup_settings()
        self._initialize_gui_scaling()
        self._initialize_scaling(self.root)

        self._title_font = tkfont.nametofont("TkDefaultFont").copy()
        self._title_font.configure(size=16)
        self._register_scalable_font(self._title_font)
        self._apply_gui_scale()

        # Diagnostic prints for dialog and subdialog diagnostics. Comment out in production.
        if self.screen_debug:
            self._print_display_diagnostics()

        if sys.platform == "darwin":
            self.root.after(150, self._raise_startup_window)

        ttk.Label(root, text=WARPSIMLAB_TITLE, font=self._title_font).pack(pady=10)

        self.frame = ttk.Frame(root)
        self.frame.pack(pady=5, padx=10, fill="both", expand=True)
        self.frame.columnconfigure(0, weight=1)
        self.frame.columnconfigure(1, weight=1)

        self._init_vars()
        self._reset_plan_settings()

        self._initialize_empty_household()
        self._populate_default_household()

        self._build_fields()

        # Guided tutorial controller
        self.guided_tutorial_controller = GuidedTutorialController(self)

        self.scenario_controller = ScenarioController(self)

        # Rebuild now that the Scenario Explorer controller exists.
        self._rebuild_results_menu()

        self.root.protocol("WM_DELETE_WINDOW", self._close_application)

        self._build_run_button()
        self.edit_main_home()
        if self.screen_debug:
            self.root.bind("<Control-Shift-G>", self._print_editor_geometry_diagnostics)

        if self.screen_debug:
            self._print_content_geometry_diagnostics()

        self.root.after_idle(self._warn_legacy_xwayland_scaling)


    def _close_application(self):
        """
        Save remembered display layouts and close WARPSimLab.
        """
        import matplotlib.pyplot as plt

        scenario_controller = getattr(self, "scenario_controller", None)

        if scenario_controller is not None and scenario_controller.session_active:
            scenario_controller._stop_session()

        # Save geometry for any open Simulation Summary dialogs.
        for child in self.root.winfo_children():
            save_geometry = getattr(child, "_save_summary_geometry", None)
            if callable(save_geometry):
                save_geometry()

        self._save_main_window_geometry()
        save_display_settings(self.display_settings)

        plt.close("all")

        if self._gui_scale_after_id is not None:
            self.root.after_cancel(self._gui_scale_after_id)
            self._gui_scale_after_id = None

        self.root.destroy()

    def _raise_startup_window(self):
        from AppKit import NSRunningApplication, NSApplicationActivateIgnoringOtherApps

        app = NSRunningApplication.runningApplicationWithProcessIdentifier_(os.getpid())
        app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps)
        self.root.lift()


    # ------------------------
    # Initialize Variables
    # ------------------------
    def _init_vars(self):
        # Historical market statistics
        self.market_statistics = MarketStatistics()

        default_csv_dir = os.path.join(os.path.expanduser("~"), "Desktop", "WARPSimLab")

        self.simulation_controls = {
            "inflation_mode": "real",
            "results_mode": "fill",
            "risk_analysis_plot_style": "fill",
            "historical_asset_returns_file": "us_asset_returns.json",
            "historical_inflation_file": "us_inflation.json",
            "historical_window_mode": "rolling_overlapping_all",
            "show_simulated_shortfall_rate": True,
            "constant_y_plots": False,
            "output_csv": "None",
            "csv_output_dir": default_csv_dir,
            "overlay_tax_impacts": False,
            "overlay_fund_expense_impacts": False,
            "overlay_household_expenses": False,
            "overlay_profit_loss": True,
            "overlay_retirement_age": False,
        }

        self.report_options = {
            "executive_summary": {
                "include_simulation_summary": True,
                "portfolio_visuals": {
                    "include_normal_projection": True,
                    "include_subcategories_projection": False,
                    "include_monte_carlo_analysis": False,
                    "include_historical_windows_analysis": False,
                },

                "income_visuals": {
                    "include_normal_income": True,
                    "include_subcategories_income": False,
                },
                
                "cashflow_visuals": {
                    "include_normal_cashflow": True,
                    "include_subcategories_cashflow": False,
                },
                "operating_balance_visuals": {"include_cumulative_operating_balance": True},
                "include_assumptions_appendix": True,
                "output_format": "HTML",
                "open_report_in_browser": False,
            
            },
            "year_by_year_details": {
                "generate_html": True,
                "generate_csv": True,
                "table_detail": "Compact",
                "insert_5_year_breaks": True,
                "open_report_in_browser": False,
            
            },
            "historical_window_risk": {
                "general": {
                    "include_executive_summary": True,
                    "include_method_explanation": True,
                },
                
                "analysis": {
                    "include_portfolio_projection": True,
                    "include_portfolio_sustainability": True,
                    "include_historical_window_insights": True,
                    "include_percentile_table": True,
                },
                
                "output": {
                    "generate_html": True,
                    "generate_csv": False,
                    "open_report_in_browser": False,
                },
            },
            
            "monte_carlo_risk": {
                "general": {
                    "include_executive_summary": True,
                    "include_method_explanation": True,
                },
                
                "analysis": {
                    "include_portfolio_projection": True,
                    "include_portfolio_sustainability": True,
                    "include_monte_carlo_insights": True,
                    "include_percentile_table": True,
                },
                
                "output": {
                    "generate_html": True,
                    "generate_csv": False,
                    "open_report_in_browser": False,
                },
            },
            
            "tax_report": {
                "output": {
                    "generate_html": True,
                    "generate_csv": False,
                    "open_report_in_browser": False,
                },
                
                "sections": {
                    "include_roth_analysis": True,
                    "include_hsa_analysis": True,
                    "include_rmd_analysis": True,
                    "include_educational_commentary": True,
                },
            },
            
            "estate_report": {
                "simulation_overrides": {
                    "include_realestate": None,
                    "inflation_mode": None,
                    "longevity_mode": "longer_life",
                    "fixed_years_to_simulate": DEFAULT_YEARS,
                },
                
                "analysis": {
                    "include_monte_carlo_analysis": True,
                    "include_longevity_analysis": True,
                    "include_sequence_risk_analysis": True,
                },
                
                "output": {
                    "generate_html": True,
                    "open_report_in_browser": False,
                },
            },
            
            "spending_comparison": {
                "spending_percentages": [70, 80, 90, 100, 110, 120, 130],
                "output": {
                    "generate_html": True,
                    "open_report_in_browser": False,
                },
            },
            
            "asset_allocation_comparison": {
                "equity_percentages": [0, 20, 40, 60, 80, 100],
                "output": {
                    "generate_html": True,
                    "open_report_in_browser": False,
                },
            },
            
            "retirement_ss_comparison": {
                "retirement_ages": [62, 64, 66, 68, 70],
                "social_security_ages": [62, 64, 66, 68, 70],
                "output": {
                    "generate_html": True,
                    "open_report_in_browser": False,
                },
            },
        }


    def _initialize_empty_household(self):
        """
        Initialize a financially empty household.

        Used before loading financial data, creating a new household,
        and initializing the default startup household.
        """

        # Reset financial simulation controls for each new household.
        self.simulation_controls["include_realestate"] = False
        self.simulation_controls["use_correlated_returns"] = True
        self.simulation_controls["risk_analysis_mode"] = "monte_carlo"

        # Taxes
        self.simulation_controls["calculate_income_taxes"] = True
        self.simulation_controls["calculate_payroll_taxes"] = True
        self.simulation_controls["calculate_state_taxes"] = True

        # Retirement withdrawals
        self.simulation_controls["always_use_expense_mode"] = True
        self.simulation_controls["retirement_withdraw_mode"] = "Percentage + Inflation"
        self.simulation_controls["retirement_withdraw_pct"] = 4.0
        self.simulation_controls["retirement_withdraw_dollars"] = 0.0

        # Sequence of returns risk
        self.simulation_controls["sequence_risk_enabled"] = False
        self.simulation_controls["sequence_risk_timing"] = "Early downturn"
        self.simulation_controls["sequence_risk_length"] = "Medium"
        self.simulation_controls["sequence_risk_depth"] = "Moderate"
        self.simulation_controls["sequence_risk_start_year_offset"] = 0

        # Household-specific plot annotations
        self.simulation_controls["annotate_plots"] = False
        self.simulation_controls["user_annotation_strings"] = []

        self.husband = Person(
            age=0,
            sex="male",
            retire_age=DEFAULT_HUSBAND_RETIRE,
            income=0.0,
            ss=0.0,
            ss_age=DEFAULT_HUSBAND_SOC_AGE,
            pension=0.0,
            pension_age=DEFAULT_HUSBAND_PENSION_AGE,
            annuity=0.0,
            annuity_age=DEFAULT_HUSBAND_ANNUITY_AGE,
            annual_401k_contribution=0.0,
            annual_employer_match=0.0,
            annual_hsa_contribution=0.0,
            annual_hsa_employer_contribution=0.0,
            pension_inflation_adjustment_pct=0.0,
            modeled_death_age=None,
            medicare_start_age=65,
            medicare_annual_cost=0.0,
        )

        self.wife = Person(
            age=0,
            sex="female",
            retire_age=DEFAULT_WIFE_RETIRE,
            income=0.0,
            ss=0.0,
            ss_age=DEFAULT_WIFE_SOC_AGE,
            pension=0.0,
            pension_age=DEFAULT_WIFE_PENSION_AGE,
            annuity=0.0,
            annuity_age=DEFAULT_WIFE_ANNUITY_AGE,
            annual_401k_contribution=0.0,
            annual_employer_match=0.0,
            annual_hsa_contribution=0.0,
            annual_hsa_employer_contribution=0.0,
            pension_inflation_adjustment_pct=0.0,
            modeled_death_age=None,
            medicare_start_age=65,
            medicare_annual_cost=0.0,
        )

        self.husband_portfolio = Portfolio(
            equity_pre=0.0,
            equity_post=0.0,
            equity_roth=0.0,
            bond_pre=0.0,
            bond_post=0.0,
            bond_roth=0.0,
            cash_pre=0.0,
            cash_post=0.0,
            cash_roth=0.0,
            hsa_cash=0.0,
            hsa_equity=0.0,
            hsa_bond=0.0,
            real_estate=0.0,
        )

        self.wife_portfolio = Portfolio(
            equity_pre=0.0,
            equity_post=0.0,
            equity_roth=0.0,
            bond_pre=0.0,
            bond_post=0.0,
            bond_roth=0.0,
            cash_pre=0.0,
            cash_post=0.0,
            cash_roth=0.0,
            hsa_cash=0.0,
            hsa_equity=0.0,
            hsa_bond=0.0,
            real_estate=0.0,
        )

        self.expensesDict = DynamicExpenses()
        self.special_income_streams = []
        self.roth_flows = []


    def _populate_default_household(self):
        """
        Populate an empty household with the default financial example.
        """

        # Current ages
        self.husband.age = DEFAULT_HUSBAND_AGE
        self.wife.age = DEFAULT_WIFE_AGE

        # Personal income and contributions
        self.husband.income = DEFAULT_HUSBAND_INCOME
        self.husband.ss = DEFAULT_HUSBAND_SOC
        self.husband.pension = DEFAULT_HUSBAND_PENSION
        self.husband.annuity = DEFAULT_HUSBAND_ANNUITY
        self.husband.annual_401k_contribution = DEFAULT_HUSBAND_401K_CONTRIB
        self.husband.annual_employer_match = DEFAULT_HUSBAND_401K_MATCH
        self.husband.annual_hsa_contribution = DEFAULT_HUSBAND_HSA_CONTRIB
        self.husband.annual_hsa_employer_contribution = DEFAULT_HUSBAND_HSA_EMPLOYER_CONTRIB
        self.husband.pension_inflation_adjustment_pct = DEFAULT_HUSBAND_PENSION_INFLATION_ADJ

        self.wife.income = DEFAULT_WIFE_INCOME
        self.wife.ss = DEFAULT_WIFE_SOC
        self.wife.pension = DEFAULT_WIFE_PENSION
        self.wife.annuity = DEFAULT_WIFE_ANNUITY
        self.wife.annual_401k_contribution = DEFAULT_WIFE_401K_CONTRIB
        self.wife.annual_employer_match = DEFAULT_WIFE_401K_MATCH
        self.wife.annual_hsa_contribution = DEFAULT_WIFE_HSA_CONTRIB
        self.wife.annual_hsa_employer_contribution = DEFAULT_WIFE_HSA_EMPLOYER_CONTRIB
        self.wife.pension_inflation_adjustment_pct = DEFAULT_WIFE_PENSION_INFLATION_ADJ

        # Portfolio balances
        h_port = self.husband_portfolio
        h_port.equity_pre = DEFAULT_EQUITY_PRE_H
        h_port.equity_post = DEFAULT_EQUITY_POST_H
        h_port.equity_roth = DEFAULT_EQUITY_ROTH_H
        h_port.bond_pre = DEFAULT_BOND_PRE_H
        h_port.bond_post = DEFAULT_BOND_POST_H
        h_port.bond_roth = DEFAULT_BOND_ROTH_H
        h_port.cash_pre = DEFAULT_CASH_PRE_H
        h_port.cash_post = DEFAULT_CASH_POST_H
        h_port.cash_roth = DEFAULT_CASH_ROTH_H
        h_port.hsa_cash = DEFAULT_HSA_CASH_H
        h_port.hsa_equity = DEFAULT_HSA_EQUITY_H
        h_port.hsa_bond = DEFAULT_HSA_BOND_H
        h_port.real_estate = DEFAULT_REAL_ESTATE_H

        w_port = self.wife_portfolio
        w_port.equity_pre = DEFAULT_EQUITY_PRE_W
        w_port.equity_post = DEFAULT_EQUITY_POST_W
        w_port.equity_roth = DEFAULT_EQUITY_ROTH_W
        w_port.bond_pre = DEFAULT_BOND_PRE_W
        w_port.bond_post = DEFAULT_BOND_POST_W
        w_port.bond_roth = DEFAULT_BOND_ROTH_W
        w_port.cash_pre = DEFAULT_CASH_PRE_W
        w_port.cash_post = DEFAULT_CASH_POST_W
        w_port.cash_roth = DEFAULT_CASH_ROTH_W
        w_port.hsa_cash = DEFAULT_HSA_CASH_W
        w_port.hsa_equity = DEFAULT_HSA_EQUITY_W
        w_port.hsa_bond = DEFAULT_HSA_BOND_W
        w_port.real_estate = DEFAULT_REAL_ESTATE_W

        # Expenses
        for expense in DEFAULT_EXPENSE_ENTRIES:
            self.expensesDict.add_expense(
                expense["start_year"], expense["cost"], expense["end_year"],
                expense["comment"], expense.get("is_hsa_eligible", False)
            )

        # Special income streams
        for stream in DEFAULT_SPECIAL_INCOME_STREAMS:
            self.special_income_streams.append(dict(stream))

        # Scheduled Roth contributions and conversions
        for flow in DEFAULT_ROTH_FLOWS:
            self.roth_flows.append(dict(flow))


    def _reset_plan_settings(self):
        """
        Restore the default financial plan settings.
        """

        self.market_period_selection = (
            self.market_statistics.calculate_effective_statistics(
                self.market_statistics.default_preset
            )
        )

        # Use the later of the current year and the tax table year.
        current_year = datetime.now().year
        tax_year = load_federal_tax_data()["metadata"]["tax_year"]

        start_year = current_year
        if tax_year > current_year:
            start_year = tax_year

        self.simulation_settings = {
            "start_year": start_year,
            "longevity_mode": "fixed_years",
            "fixed_years_to_simulate": DEFAULT_YEARS,
            "years_to_simulate": DEFAULT_YEARS,
            "num_sims": DEFAULT_SIMULATIONS,
            "fund_expense": DEFAULT_FUND_EXPENSE,
            **self.PORTFOLIO_SETTINGS_DEFAULTS,
        }

        self.simulation_controls["second_person_enabled"] = bool(DEFAULT_ENABLE_SECOND_PERSON)
        self.simulation_controls["irmaa_enabled"] = False
        self.simulation_controls["include_rmd"] = True
        self.simulation_controls["state_of_residence"] = DEFAULT_STATE_OF_RESIDENCE

        self._sync_tax_status_from_second_person()

        self.qcd_settings = {
            "husband": {
                "enabled": False,
                "mode": "Fixed Amount",
                "amount": 0.0,
                "percent": 0.0,
                "start_age": 70.5,
                "end_age": None,
            },
            "wife": {
                "enabled": False,
                "mode": "Fixed Amount",
                "amount": 0.0,
                "percent": 0.0,
                "start_age": 70.5,
                "end_age": None,
            },
        }

        self.historical_magi = {
            "two_years_prior": None,
            "one_year_prior": None,
        }


    def _new_household(self, use_defaults):
        """
        Replace the current household with an empty or default household.
        """

        if use_defaults:
            title = "New Default Household"
        else:
            title = "New Empty Household"

        confirmed = messagebox.askyesno(
            title,
            "Replace the current household and discard unsaved changes?",
            parent=self.root
        )

        if not confirmed:
            return

        self._discard_household_editor()

        self._reset_plan_settings()
        self._initialize_empty_household()

        if use_defaults:
            self._populate_default_household()

        self.loaded_data_file = None
        self.edit_main_home()