# gui_editors.py

from tkinter import messagebox

from src.warpsimlab.gui.gui_normalIncome import *
from src.warpsimlab.gui.gui_specialIncome import SpecialIncomeEditFrame
from src.warpsimlab.gui.gui_portfolioDollars import *
from src.warpsimlab.gui.gui_portfolioPercentages import PortfolioPercentagesEditFrame
from src.warpsimlab.gui.gui_historicalData import *
from src.warpsimlab.gui.gui_portfolioSimulation import *
from src.warpsimlab.gui.gui_simulationControls import *
from src.warpsimlab.gui.gui_withdrawals import WithdrawalsEditFrame
from src.warpsimlab.gui.gui_rmdQcd import RmdQcdEditFrame
from src.warpsimlab.gui.gui_sequenceRisk import SequenceRiskEditFrame
from src.warpsimlab.gui.gui_main import MainHomeFrame
from src.warpsimlab.gui.gui_tutorial import TutorialFrame
from src.warpsimlab.gui.gui_expenses import ExpensesEditFrame
from src.warpsimlab.gui.gui_taxes import TaxesEditFrame
from src.warpsimlab.gui.gui_roth import RothEditFrame
from src.warpsimlab.gui.gui_realEstate import RealEstateEditFrame
from src.warpsimlab.gui.gui_derivedStatistics import DerivedStatisticsFrame
from src.warpsimlab.gui.gui_tutorial_definitions import (
    build_basic_tutorial_steps,
    build_advanced_building_tutorial_steps,
    build_advanced_analysis_tutorial_steps,
)
from .gui_notes import NotesFrame
from src.warpsimlab.gui.gui_ageLongevity import AgeLongevityEditFrame
from src.warpsimlab.gui.gui_medicareIrmaa import MedicareIrmaaEditFrame


class PortfolioSimulatorGUI_EditorsMixin:
    def _clear_editor_frame(self):
        for widget in self.edit_frame_container.winfo_children():
            if isinstance(widget, HistoricalEditFrame):
                if not self.commit_pending_gui_edits():
                    return False

            if isinstance(widget, PortfolioPercentagesEditFrame) and widget.has_unapplied_changes():
                leave = messagebox.askyesno(
                    "Unapplied Portfolio Changes",
                    "You have unapplied changes in Portfolio - Percentages.\n\n"
                    "If you leave this screen without clicking Apply Percentages, those changes will be lost.\n\n"
                    "Leave without applying the changes?",
                    parent=self.root,
                )
                if not leave:
                    return False

        for widget in self.edit_frame_container.winfo_children():
            widget.destroy()

        return True


    def edit_main_home(self):
        if not self._clear_editor_frame():
            return

        home_frame = MainHomeFrame(self.edit_frame_container, title="Home", parent_gui=self)
        home_frame.pack(padx=10, pady=5, fill="x")
        self.home_frame = home_frame


    def edit_blank(self):
        """
        Clear the main editor area without displaying another frame.
        """
        if not self._clear_editor_frame():
            return


    def edit_tutorial_blank(self):
        """
        Clear the main editor area for a tutorial instruction-only step.
        """
        self.edit_blank()


    def _set_tutorial_mode(self, mode):
        if self.mode_var.get() != mode:
            self.mode_var.set(mode)
            self._save_user_mode()
            self._apply_mode_to_top_buttons()


    def start_basic_tutorial(self):
        """
        Start the Basic Tutorial.
        """
        self._set_tutorial_mode("Basic")
        self.guided_tutorial_controller.start(
            tutorial_title="Basic Tutorial", steps=build_basic_tutorial_steps(self)
        )


    def start_advanced_building_tutorial(self):
        """
        Start Advanced Tutorial 1: Building the Simulation.
        """
        self._set_tutorial_mode("Advanced")
        self.guided_tutorial_controller.start(
            tutorial_title="Advanced Tutorial 1: Building the Simulation",
            steps=build_advanced_building_tutorial_steps(self),
        )


    def start_advanced_analysis_tutorial(self):
        """
        Start Advanced Tutorial 2: Analyzing Results.
        """
        self._set_tutorial_mode("Advanced")
        self.guided_tutorial_controller.start(
            tutorial_title="Advanced Tutorial 2: Analyzing Results",
            steps=build_advanced_analysis_tutorial_steps(self),
        )


    def edit_tutorial(self):
        # Clear any existing editor frame
        if not self._clear_editor_frame():
            return

        tutorial_frame = TutorialFrame(
            self.edit_frame_container,
            start_basic_tutorial_callback=self.start_basic_tutorial,
            start_advanced_building_tutorial_callback=self.start_advanced_building_tutorial,
            start_advanced_analysis_tutorial_callback=self.start_advanced_analysis_tutorial,
            title="Tutorials",
        )

        tutorial_frame.pack(padx=10, pady=5, fill="x")


    def edit_notes(self):
        # Clear any existing editor frame
        if not self._clear_editor_frame():
            return

        notes_frame = NotesFrame(self.edit_frame_container, title="Notes")
        notes_frame.pack(padx=10, pady=5, fill="x")


    def edit_age_longevity(self):
        if not self._clear_editor_frame():
            return

        persons = {"husband": self.husband, "wife": self.wife}

        frame = AgeLongevityEditFrame(
            self.edit_frame_container, persons, self.simulation_controls, self.simulation_settings,
            refresh_callback=self._on_second_person_changed
        )
        frame.pack(padx=10, pady=5, fill="x")


    def edit_medicare_irmaa(self):
        if not self._clear_editor_frame():
            return

        persons = {"husband": self.husband}
        if self.simulation_controls["second_person_enabled"]:
            persons["wife"] = self.wife

        frame = MedicareIrmaaEditFrame(
            self.edit_frame_container, persons, self.simulation_controls, self.historical_magi
        )
        frame.pack(padx=10, pady=5, fill="x")


    def edit_person_data(self):
        if not self._clear_editor_frame():
            return

        persons = {"husband": self.husband}
        if self.simulation_controls["second_person_enabled"]:
            persons["wife"] = self.wife

        frame = NormalIncomeEditFrame(
            self.edit_frame_container, persons, title="Personal Data", mode=self.mode_var.get()
        )
        frame.pack(padx=10, pady=5, fill="x")


    def edit_special_income(self):
        if not self._advanced_only():
            return

        if not self._clear_editor_frame():
            return

        special_income_frame = SpecialIncomeEditFrame(
            self.edit_frame_container,
            special_income_streams=self.special_income_streams,
            second_person_enabled=self.simulation_controls.get("second_person_enabled", False),
            title="Special Income",
        )

        special_income_frame.pack(padx=10, pady=5, fill="x")


    def edit_roth(self):
        if not self._advanced_only():
            return

        if not self._clear_editor_frame():
            return

        roth_frame = RothEditFrame(
            self.edit_frame_container,
            roth_flows=self.roth_flows,
            second_person_enabled=self.simulation_controls.get("second_person_enabled", False),
            title="Roth Contributions / Conversions",
        )

        roth_frame.pack(padx=10, pady=5, fill="x")


    def edit_expenses(self):
        if not self._clear_editor_frame():
            return

        expenses_frame = ExpensesEditFrame(
            self.edit_frame_container, expensesDict=self.expensesDict,
            start_year=self.simulation_settings["start_year"], title="Expenses"
        )
        expenses_frame.pack(padx=10, pady=5, fill="x")


    def edit_taxes(self):
        if not self._clear_editor_frame():
            return

        control_vars = {"_controls_dict": self.simulation_controls}

        taxes_frame = TaxesEditFrame(self.edit_frame_container, control_vars=control_vars, title="Taxes")
        taxes_frame.pack(padx=10, pady=5, fill="x")


    def edit_portfolio_data(self):
        # Remove previous edit frames
        if not self._clear_editor_frame():
            return

        husband_portfolio = self.husband_portfolio
        wife_portfolio = self.wife_portfolio if self.simulation_controls["second_person_enabled"] else None

        portfolio_frame = PortfolioDollarsEditFrame(
            self.edit_frame_container,
            husband_portfolio=husband_portfolio,
            wife_portfolio=wife_portfolio,
            title="Portfolio Data",
            mode=self.mode_var.get(),
        )
        portfolio_frame.pack(padx=10, pady=5, fill="x")


    def edit_portfolio_percentages(self):
        if not self._advanced_only():
            return

        if not self._clear_editor_frame():
            return

        husband_portfolio = self.husband_portfolio
        wife_portfolio = self.wife_portfolio if self.simulation_controls["second_person_enabled"] else None

        portfolio_frame = PortfolioPercentagesEditFrame(
            self.edit_frame_container,
            husband_portfolio=husband_portfolio,
            wife_portfolio=wife_portfolio,
            title="Portfolio Percentages",
            mode=self.mode_var.get(),
        )
        portfolio_frame.pack(padx=10, pady=5, fill="x")


    def edit_real_estate(self):
        if not self._advanced_only():
            return

        if not self._clear_editor_frame():
            return

        husband_portfolio = self.husband_portfolio
        wife_portfolio = self.wife_portfolio if self.simulation_controls["second_person_enabled"] else None

        real_estate_frame = RealEstateEditFrame(
            self.edit_frame_container,
            husband_portfolio=husband_portfolio,
            wife_portfolio=wife_portfolio,
            title="Real Estate",
            mode=self.mode_var.get(),
        )

        real_estate_frame.pack(padx=10, pady=5, fill="x")


    def edit_derived_statistics(self):
        if not self._advanced_only():
            return

        if not self._clear_editor_frame():
            return

        husband_portfolio = self.husband_portfolio
        wife_portfolio = self.wife_portfolio if self.simulation_controls["second_person_enabled"] else None

        derived_statistics_frame = DerivedStatisticsFrame(
            self.edit_frame_container,
            husband_portfolio=husband_portfolio,
            wife_portfolio=wife_portfolio,
            title="Derived Statistics",
            mode=self.mode_var.get(),
        )

        derived_statistics_frame.pack(padx=10, pady=5, fill="x")

    # ------------------------
    # Build Retirement editor in edit_frame_container
    # ------------------------

    def _edit_retirement_section(self, editor_class, title):
        if not self._advanced_only():
            return

        if not self._clear_editor_frame():
            return

        control_vars = {"_controls_dict": self.simulation_controls}

        self.retirement_editor_frame = editor_class(
            self.edit_frame_container, control_vars=control_vars, title=title
        )
        self.retirement_editor_frame.pack(anchor="w", pady=(20, 10))


    def edit_withdrawal_strategies(self):
        self._edit_retirement_section(WithdrawalsEditFrame, "Withdrawal Strategies")



    def edit_rmd_qcd(self):
        if not self._advanced_only():
            return

        if not self._clear_editor_frame():
            return

        control_vars = {"_controls_dict": self.simulation_controls}
        self.retirement_editor_frame = RmdQcdEditFrame(
            self.edit_frame_container, control_vars=control_vars, qcd_settings=self.qcd_settings,
            second_person_enabled=self.simulation_controls["second_person_enabled"], title="RMDs & QCDs"
        )
        self.retirement_editor_frame.pack(anchor="w", pady=(20, 10))


    def edit_sequence_risk(self):
        self._edit_retirement_section(SequenceRiskEditFrame, "Sequence-of-Returns Scenarios")


    def edit_simulation_assumptions(self):
        if not self._advanced_only():
            return

        if not self._clear_editor_frame():
            return

        historical_frame = HistoricalEditFrame(
            self.edit_frame_container, historical_data=self, title="Assumptions"
        )
        historical_frame.pack(padx=10, pady=5, fill="x")


    def edit_simulation_settings(self):
        if not self._advanced_only():
            return

        if not self._clear_editor_frame():
            return

        sim_vars = {"_settings_dict": self.simulation_settings}

        simulation_frame = PortfolioSimulationEditFrame(
            self.edit_frame_container, sim_vars=sim_vars, title="Settings"
        )
        simulation_frame.pack(padx=10, pady=5, fill="x")


    def edit_simulation_controls(self):
        if not self._advanced_only():
            return

        if not self._clear_editor_frame():
            return

        control_vars = {"_controls_dict": self.simulation_controls}

        self.simulation_controls_editor_frame = SimulationControlsEditFrame(
            self.edit_frame_container, control_vars=control_vars, title="Controls"
        )
        self.simulation_controls_editor_frame.pack(padx=10, pady=5, fill="x")