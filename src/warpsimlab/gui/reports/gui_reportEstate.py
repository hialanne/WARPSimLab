# gui_reportEstate.py

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, messagebox

from src.warpsimlab.gui.gui_scaling import ScalableFrameMixin
from src.warpsimlab.utils.tooltip import Tooltip
from src.warpsimlab.utils.longevity import resolve_estate_report_horizon
from src.warpsimlab.gui.gui_validation import parse_integer

class EstateReportFrame(ScalableFrameMixin, ttk.Frame):

    def __init__(self, parent, report_options, parent_gui, title="Estate Report"):
        super().__init__(parent, padding=10)

        self.options = report_options
        self.parent_gui = parent_gui
        controls = self.parent_gui.simulation_controls
        overrides = self.options.get("simulation_overrides", {})
        analysis = self.options.get("analysis", {})

        include_realestate = overrides.get("include_realestate")
        if include_realestate is None:
            include_realestate = controls["include_realestate"]

        inflation_mode = overrides.get("inflation_mode")
        if inflation_mode is None:
            inflation_mode = controls["inflation_mode"]

        self.include_realestate_var = tk.BooleanVar(value=include_realestate)
        self.inflation_mode_var = tk.StringVar(value=inflation_mode)

        self.longevity_mode_var = tk.StringVar(value=overrides.get("longevity_mode", "longer_life"))
        self.fixed_years_var = tk.StringVar(value=str(overrides.get("fixed_years_to_simulate", 30)))

        self.you_death_age_var = tk.StringVar()
        self.spouse_death_age_var = tk.StringVar()
        self.horizon_summary_var = tk.StringVar()

        self.include_monte_carlo_analysis_var = tk.BooleanVar(value=analysis.get("include_monte_carlo_analysis", True))
        self.include_longevity_analysis_var = tk.BooleanVar(value=analysis.get("include_longevity_analysis", True))
        self.include_sequence_risk_analysis_var = tk.BooleanVar(value=analysis.get("include_sequence_risk_analysis", True))

        self.generate_html_var = tk.BooleanVar(value=self.options["output"]["generate_html"])
        self.open_report_in_browser_var = tk.BooleanVar(value=self.options["output"]["open_report_in_browser"])

        self._body_font = tkfont.nametofont("TkDefaultFont").copy()
        base_size = int(self._body_font.cget("size"))
        font_step = -1 if base_size < 0 else 1

        self._title_font = self._body_font.copy()
        self._title_font.configure(weight="bold")
        self._text_bold_font = self._body_font.copy()
        self._text_bold_font.configure(weight="bold")
        self._text_italic_font = self._body_font.copy()
        self._text_italic_font.configure(slant="italic")
        self._section_font = self._body_font.copy()
        self._section_font.configure(size=base_size + font_step, weight="bold")
        self._tooltip_font = self._body_font.copy()

        self._initialize_frame_scaling()
        self._register_scalable_font(self._body_font)
        self._register_scalable_font(self._title_font)
        self._register_scalable_font(self._text_bold_font)
        self._register_scalable_font(self._text_italic_font)
        self._register_scalable_font(self._section_font)
        self._register_scalable_font(self._tooltip_font)
        self._apply_gui_scale()

        self._build_header(title)
        self._build_content()
        self._build_buttons()


    def _apply_scaled_styles(self):
        style = ttk.Style(self)
        style.configure("EstateReport.TCheckbutton", font=self._body_font)
        style.configure("EstateReport.TRadiobutton", font=self._body_font)
        style.configure("EstateReport.TButton", font=self._body_font)


    def _build_header(self, title):
        header_frame = ttk.Frame(self)
        header_frame.grid(row=0, column=0, sticky="w", pady=(0, 8))

        ttk.Label(header_frame, text=f"Reports > {title}", font=self._title_font).pack(side="left")

        ttk.Label(
            self, font=self._body_font, wraplength=900, justify="left",
            text="Examine the projected value, composition and uncertainty of your estate "
                 "and learn about the financial implications of inherited assets."
        ).grid(row=1, column=0, sticky="w", pady=(0, 12))

        note_frame = ttk.Frame(self)
        note_frame.grid(row=2, column=0, sticky="w", pady=(0, 12))

        ttk.Label(note_frame, text="NOTE: Estate Reports are written to: ",
                  font=self._text_italic_font).pack(side="left")

        ttk.Label(note_frame, text="Desktop \\ WARPSimLab \\ Reports",
                  font=self._text_bold_font).pack(side="left")


    def _add_checkbutton(self, parent, text, variable, row, tooltip_text):
        checkbutton = ttk.Checkbutton(
            parent, text=text, variable=variable, style="EstateReport.TCheckbutton"
        )
        checkbutton.grid(row=row, column=0, sticky="w", pady=2)

        Tooltip(checkbutton, tooltip_text, font=self._tooltip_font)


    def _build_content(self):
        content_frame = ttk.Frame(self)
        content_frame.grid(row=3, column=0, sticky="nw")

        left_frame = ttk.Frame(content_frame)
        left_frame.grid(row=0, column=0, sticky="nw", padx=(0, 30))

        center_frame = ttk.Frame(content_frame)
        center_frame.grid(row=0, column=1, sticky="nw", padx=(0, 30))

        right_frame = ttk.Frame(content_frame)
        right_frame.grid(row=0, column=2, sticky="nw")

        # Additional Analysis
        ttk.Label(left_frame, text="Additional Analysis", font=self._section_font).grid(
            row=0, column=0, sticky="w", pady=(10, 4)
        )

        self._add_checkbutton(
            left_frame, "Monte Carlo Analysis", self.include_monte_carlo_analysis_var, 1,
            "Examine the distribution of projected ending portfolio values "
            "under varying market conditions."
        )

        self._add_checkbutton(
            left_frame, "Sequence Risk Analysis", self.include_sequence_risk_analysis_var, 2,
            "Examine how the timing of adverse market conditions "
            "affects the projected estate."
        )

        self._add_checkbutton(
            left_frame, "Longevity Analysis", self.include_longevity_analysis_var, 3,
            "Compare projected estate values using different "
            "modeled lifetimes."
        )

        # Output
        ttk.Label(left_frame, text="Output", font=self._section_font).grid(
            row=4, column=0, sticky="w", pady=(16, 4)
        )

        self._add_checkbutton(
            left_frame, "HTML Report", self.generate_html_var, 5,
            "Generate the Estate Report as a formatted HTML file."
        )

        self._add_checkbutton(
            left_frame, "Open HTML report in web browser when complete",
            self.open_report_in_browser_var, 6,
            "Open the generated HTML report in the default web browser."
        )

        # Simulation Settings
        ttk.Label(center_frame, text="Simulation Settings", font=self._section_font).grid(
            row=0, column=0, sticky="w", pady=(10, 4)
        )

        dollar_frame = ttk.Frame(center_frame)
        dollar_frame.grid(row=1, column=0, sticky="w", pady=2)

        real_button = ttk.Radiobutton(
            dollar_frame, text="Real Dollars", variable=self.inflation_mode_var,
            value="real", style="EstateReport.TRadiobutton"
        )
        real_button.pack(side="left", padx=(0, 20))

        nominal_button = ttk.Radiobutton(
            dollar_frame, text="Nominal Dollars", variable=self.inflation_mode_var,
            value="nominal", style="EstateReport.TRadiobutton"
        )
        nominal_button.pack(side="left")

        Tooltip(real_button,
                "Present financial results in inflation-adjusted dollars. "
                "This setting applies only to the Estate Report.",
                font=self._tooltip_font)

        Tooltip(nominal_button,
                "Present financial results in future nominal dollars. "
                "This setting applies only to the Estate Report.",
                font=self._tooltip_font)

        self._add_checkbutton(
            center_frame, "Include Real Estate", self.include_realestate_var, 2,
            "Include real estate in deterministic estate projections. "
            "Monte Carlo analysis excludes real estate. "
            "This setting applies only to the Estate Report."
        )

        self._build_horizon_controls(center_frame)
        self._build_household_assumptions(right_frame)


    def _build_horizon_controls(self, parent):
        ttk.Label(parent, text="Simulation Horizon", font=self._section_font).grid(
            row=3, column=0, sticky="w", pady=(16, 4)
        )

        horizon_options = (
            ("Longer-life planning", "longer_life",
             "Uses approximately 25% individual actuarial survival probabilities."),
            ("Average longevity", "average",
             "Uses approximately 50% individual actuarial survival probabilities."),
            ("Fixed simulation horizon", "fixed_years",
             "Simulate a specified number of years without modeled deaths."),
            ("Use household longevity settings", "household",
             "Use the simulation horizon and modeled death ages defined under Household.")
        )

        for row, (label, value, tooltip_text) in enumerate(horizon_options, start=4):
            button = ttk.Radiobutton(
                parent, text=label, variable=self.longevity_mode_var, value=value,
                style="EstateReport.TRadiobutton", command=self._update_horizon_preview
            )
            button.grid(row=row, column=0, sticky="w", pady=2)

            Tooltip(button, tooltip_text, font=self._tooltip_font)

        fixed_frame = ttk.Frame(parent)
        fixed_frame.grid(row=8, column=0, sticky="w", pady=(6, 0))

        ttk.Label(fixed_frame, text="Fixed Years:", font=self._body_font).pack(side="left")

        self.fixed_years_entry = ttk.Entry(
            fixed_frame, textvariable=self.fixed_years_var, width=10, font=self._body_font
        )
        self.fixed_years_entry.pack(side="left", padx=8)

        Tooltip(
            self.fixed_years_entry, "Number of years for the fixed simulation horizon.",
            font=self._tooltip_font
        )



    def _build_household_assumptions(self, parent):
        ttk.Label(parent, text="Household Assumptions", font=self._section_font).grid(
            row=0, column=0, sticky="w", pady=(10, 4)
        )

        household_frame = ttk.Frame(parent)
        household_frame.grid(row=1, column=0, sticky="w")

        ttk.Label(household_frame, text="Starting Age:", font=self._body_font).grid(
            row=1, column=0, sticky="w", pady=2
        )

        ttk.Label(household_frame, text="Sex:", font=self._body_font).grid(
            row=2, column=0, sticky="w", pady=2
        )

        ttk.Label(household_frame, text="Modeled Death Age:", font=self._body_font).grid(
            row=3, column=0, sticky="w", pady=2
        )

        self._add_household_column(
            household_frame, "You", self.parent_gui.husband, self.you_death_age_var, 1
        )

        if self.parent_gui.simulation_controls["second_person_enabled"]:
            self._add_household_column(
                household_frame, "Spouse", self.parent_gui.wife, self.spouse_death_age_var, 2
            )

        ttk.Label(
            parent, textvariable=self.horizon_summary_var, font=self._text_bold_font,
            wraplength=400, justify="left"
        ).grid(row=2, column=0, sticky="w", pady=(8, 0))

        ttk.Label(
            parent, text="Verify your household ages and sex before generating this report.\n"
                         "These values can be changed under Household > Age & Longevity.",
            font=self._text_italic_font, wraplength=400, justify="left"
        ).grid(row=3, column=0, sticky="w", pady=(8, 0))

        self.fixed_years_var.trace_add("write", self._update_horizon_preview)
        self._update_horizon_preview()


    def _add_household_column(self, parent, label, person, death_age_var, column):
        ttk.Label(parent, text=label, font=self._text_bold_font).grid(
            row=0, column=column, padx=12, pady=(0, 4)
        )

        ttk.Label(parent, text=str(person.age), font=self._body_font).grid(
            row=1, column=column, padx=12
        )

        ttk.Label(parent, text=person.sex.capitalize(), font=self._body_font).grid(
            row=2, column=column, padx=12
        )

        ttk.Label(parent, textvariable=death_age_var, font=self._body_font).grid(
            row=3, column=column, padx=12
        )


    def _resolve_report_horizon(self):
        mode = self.longevity_mode_var.get()
        fixed_years = None

        if mode == "fixed_years":
            fixed_years = parse_integer(self.fixed_years_var.get(), allow_commas=True, minimum=1)

        husband = self.parent_gui.husband
        wife = None

        if self.parent_gui.simulation_controls["second_person_enabled"]:
            wife = self.parent_gui.wife

        household_years = self.parent_gui.simulation_settings["years_to_simulate"]

        return resolve_estate_report_horizon(husband, wife, mode, fixed_years, household_years)


    def _update_horizon_preview(self, *_):
        if self.longevity_mode_var.get() == "fixed_years":
            self.fixed_years_entry.configure(state="normal")
        else:
            self.fixed_years_entry.configure(state="disabled")

        self.you_death_age_var.set("-")
        self.spouse_death_age_var.set("-")

        try:
            years, husband_death_age, wife_death_age = self._resolve_report_horizon()
        except ValueError as exc:
            self.horizon_summary_var.set(str(exc))
            return

        if husband_death_age is not None:
            self.you_death_age_var.set(str(husband_death_age))

        if wife_death_age is not None:
            self.spouse_death_age_var.set(str(wife_death_age))

        self.horizon_summary_var.set(f"Years to Simulate: {years}")


    def _build_buttons(self):
        button_frame = ttk.Frame(self)
        button_frame.grid(row=4, column=0, sticky="w", pady=(18, 0))

        ttk.Button(button_frame, text="Apply", command=self.apply_changes,
                   style="EstateReport.TButton").pack(side="left", padx=(0, 8))

        ttk.Button(button_frame, text="Cancel", command=self.cancel_changes,
                   style="EstateReport.TButton").pack(side="left")


    def apply_changes(self):
        if not self.generate_html_var.get():
            messagebox.showerror("Estate Report", "Select HTML Report to generate the Estate Report.",
                                 parent=self.parent_gui.root)
            return

        try:
            years, _, _ = self._resolve_report_horizon()
        except ValueError as exc:
            messagebox.showerror("Estate Report", str(exc), parent=self.parent_gui.root)
            return

        overrides = self.options.setdefault("simulation_overrides", {})
        overrides["include_realestate"] = self.include_realestate_var.get()
        overrides["inflation_mode"] = self.inflation_mode_var.get()

        overrides["longevity_mode"] = self.longevity_mode_var.get()

        if self.longevity_mode_var.get() == "fixed_years":
            overrides["fixed_years_to_simulate"] = years

        analysis = self.options.setdefault("analysis", {})
        analysis["include_monte_carlo_analysis"] = self.include_monte_carlo_analysis_var.get()
        analysis["include_longevity_analysis"] = self.include_longevity_analysis_var.get()
        analysis["include_sequence_risk_analysis"] = self.include_sequence_risk_analysis_var.get()

        self.options["output"]["generate_html"] = self.generate_html_var.get()
        self.options["output"]["open_report_in_browser"] = self.open_report_in_browser_var.get()

        self.parent_gui.edit_blank()
        self.parent_gui.run_simulation_from_gui(sim_type="estate_report")


    def cancel_changes(self):
        self.parent_gui.edit_blank()