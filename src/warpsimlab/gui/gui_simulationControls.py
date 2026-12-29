# gui_simulationControls.py

import os
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

from src.warpsimlab.utils.tooltip import Tooltip
from src.warpsimlab.gui.gui_scaling import ScalableFrameMixin
from .gui_userAnnotations import AnnotationsEditFrame


class SimulationControlsEditFrame(ScalableFrameMixin, ttk.Frame):

    def __init__(self, parent, control_vars, title="Simulation Controls"):
        super().__init__(parent, padding=10)

        self.controls = control_vars["_controls_dict"]

        self._body_font = tkfont.nametofont("TkDefaultFont").copy()
        self._header_font = self._body_font.copy()
        self._header_font.configure(weight="bold")
        self._header_text_font = self._body_font.copy()
        self._section_font = self._body_font.copy()
        self._section_font.configure(size=int(self._body_font.cget("size")) + 1, weight="bold")
        self._tooltip_font = self._body_font.copy()

        self._panel_column_minsize = 300
        self._panel_gap = 30

        self._left_panel = None
        self._right_right_col = None
        self._initialize_frame_scaling()
        self._register_scalable_font(self._body_font)
        self._register_scalable_font(self._header_font)
        self._register_scalable_font(self._header_text_font)
        self._register_scalable_font(self._section_font)
        self._register_scalable_font(self._tooltip_font)
        self._apply_gui_scale()

        # Ensure defaults exist
        self.controls.setdefault("include_realestate", False)
        self.controls.setdefault("constant_y_plots", False)

        self.controls.setdefault("overlay_tax_impacts", False)
        self.controls.setdefault("overlay_fund_expense_impacts", False)
        self.controls.setdefault("overlay_household_expenses", False)
        self.controls.setdefault("overlay_profit_loss", True)
        self.controls.setdefault("overlay_retirement_age", False)

        self.controls.setdefault("user_annotation_strings", [])
        self.controls.setdefault("annotate_plots", False)

        self.controls.setdefault("inflation_mode", "real")
        self.controls.setdefault("results_mode", "fill")
        self.controls.setdefault("risk_analysis_plot_style", "fill")
        self.controls.setdefault("use_correlated_returns", True)
        self.controls.setdefault("show_simulated_shortfall_rate", True)
        self.controls.setdefault("risk_analysis_mode", "monte_carlo")
        self.controls.setdefault("historical_asset_returns_file", "us_asset_returns.json")
        self.controls.setdefault("historical_inflation_file", "us_inflation.json")
        self.controls.setdefault("historical_window_mode", "rolling_overlapping_all")

        self.controls.setdefault("output_csv", "None")
        default_dir = os.path.join(os.path.expanduser("~"), "Desktop", "WARPSimLab")
        self.controls.setdefault("csv_output_dir", default_dir)

        self.columnconfigure(0, weight=0)
        self.columnconfigure(1, weight=0)
        self.columnconfigure(2, weight=0)
        self.columnconfigure(3, weight=0)

        header_frame = ttk.Frame(self)
        header_frame.grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 8))

        ttk.Label(
            header_frame, text="Simulation > Controls", font=self._header_font
        ).pack(side="left")

        ttk.Label(
            header_frame,
            text=(
                " - Controls how simulation results are displayed, "
                "exported, and annotated."
            ),
            font=self._header_text_font,
        ).pack(side="left")

        # Top-level layout:
        # left_panel spans outer columns 0-1
        # right_panel spans outer columns 2-3
        scale = self._get_gui_scale()
        panel_column_minsize = max(1, round(self._panel_column_minsize * scale))
        panel_gap = max(1, round(self._panel_gap * scale))

        self._left_panel = ttk.Frame(self)
        self._left_panel.grid(
            row=1, column=0, columnspan=2, sticky="nw", padx=(0, panel_gap)
        )
        left_panel = self._left_panel

        right_panel = ttk.Frame(self)
        right_panel.grid(row=1, column=2, columnspan=2, sticky="nw")

        left_panel.columnconfigure(0, weight=0, minsize=panel_column_minsize)
        left_panel.columnconfigure(1, weight=0, minsize=panel_column_minsize)

        right_panel.columnconfigure(0, weight=0)
        right_panel.columnconfigure(1, weight=0)

        right_left_col = ttk.Frame(right_panel)
        right_left_col.grid(row=0, column=0, sticky="nw")

        self._right_right_col = ttk.Frame(right_panel)
        self._right_right_col.grid(
            row=0, column=1, sticky="nw", padx=(panel_gap, 0)
        )
        right_right_col = self._right_right_col

        # -------------------------------------------------
        # LEFT PANEL, COLUMN 0: General checkboxes
        # -------------------------------------------------
        left_col0_row = 0
        

        def add_left_check(label, key, tooltip_text=None):
            nonlocal left_col0_row

            var = tk.BooleanVar(value=self.controls.get(key, False))
            var.trace_add(
                "write",
                lambda *_args, k=key, v=var: self.controls.__setitem__(k, v.get())
            )

            cb = ttk.Checkbutton(
                left_panel, text=label, variable=var,
                style="SimulationControls.TCheckbutton"
            )
            cb.grid(row=left_col0_row, column=0, sticky="w", pady=2, padx=(0, 20))

            if tooltip_text is None:
                tooltip_text = f"{label}."

            Tooltip(cb, tooltip_text, font=self._tooltip_font)
            left_col0_row += 1

        add_left_check("Constant Y Plots", "constant_y_plots")

        # -------------------------------------------------
        # LEFT PANEL, COLUMN 1: Overlays
        # -------------------------------------------------
        left_col1_row = 0

        ttk.Label(
            left_panel, text="Overlays", font=self._section_font
        ).grid(row=left_col1_row, column=1, sticky="w", pady=(0, 5))

        left_col1_row += 1


        def add_overlay_check(label, key, tooltip_text):
            nonlocal left_col1_row

            var = tk.BooleanVar(value=self.controls.get(key, False))
            var.trace_add(
                "write",
                lambda *_args, k=key, v=var: self.controls.__setitem__(k, v.get())
            )

            cb = ttk.Checkbutton(
                left_panel, text=label, variable=var,
                style="SimulationControls.TCheckbutton"
            )
            cb.grid(row=left_col1_row, column=1, sticky="w", pady=2)
            Tooltip(cb, tooltip_text, font=self._tooltip_font)

            left_col1_row += 1
            return cb

        tax_overlay_cb = add_overlay_check(
            "Tax Impacts",
            "overlay_tax_impacts",
            "Add overlay of tax impacts\nOnly used for deterministic Portfolio Plots"
        )
        fund_overlay_cb = add_overlay_check(
            "Fund Expense Impacts",
            "overlay_fund_expense_impacts",
            "Add overlay of fund expense impacts\nOnly used for deterministic Portfolio Plots"
        )
        add_overlay_check(
            "Household Expense Line Plot",
            "overlay_household_expenses",
            "Add overlay of household expenses\nOnly used for Income Plots"
        )
        add_overlay_check(
            "Household Profit/Loss Line Plot",
            "overlay_profit_loss",
            "Add overlay of profit/losses\nOnly used for Income Plots"
        )
        add_overlay_check(
            "Mark Last Retirement Age",
            "overlay_retirement_age",
            "Add a vertical line to mark the later retirement age of you or your spouse"
        )

        # -------------------------------------------------
        # LEFT PANEL BOTTOM: Annotations spanning both columns
        # -------------------------------------------------
        annotations_row = max(left_col0_row, left_col1_row) + 1

        annotations_section = ttk.Frame(left_panel)
        annotations_section.grid(
            row=annotations_row, column=0, columnspan=2, sticky="nw", pady=(8, 2)
        )

        annotations_header = ttk.Frame(annotations_section)
        annotations_header.pack(anchor="w", fill="x", pady=(0, 2))

        ttk.Label(
            annotations_header, text="Custom Annotations", font=self._section_font
        ).pack(side="left")

        self.annotate_var = tk.BooleanVar(
            value=self.controls.get("annotate_plots", False)
        )

        annotate_cb = ttk.Checkbutton(
            annotations_header,
            text="Enable",
            variable=self.annotate_var,
            style="SimulationControls.TCheckbutton"
        )
        annotate_cb.pack(side="left", padx=(10, 0))

        Tooltip(
            annotate_cb,
            "Enable or disable custom plot annotations.",
            font=self._tooltip_font
        )

        self.annotate_var.trace_add(
            "write",
            lambda *_: self.controls.__setitem__("annotate_plots", self.annotate_var.get())
        )

        self.annotations_editor = AnnotationsEditFrame(
            parent=annotations_section,
            annotation_strings=self.controls["user_annotation_strings"],
            title=None
        )
        self.annotations_editor.pack(anchor="w", fill="x", pady=(0, 5))

        def _update_annotation_editor_state(*_):
            if self.annotate_var.get():
                state = "normal"
            else:
                state = "disabled"

            for item in self.annotations_editor.row_vars:
                for widget in item["widgets"]:
                    widget.configure(state=state)

            self.annotations_editor.add_button.configure(state=state)

        _update_annotation_editor_state()
        self.annotate_var.trace_add("write", _update_annotation_editor_state)

        # -------------------------------------------------
        # RIGHT PANEL, COLUMN 0: Real/Nominal + Plot Style
        # -------------------------------------------------
        right_col0_row = 0

        ttk.Label(
            right_left_col, text="Real/Nominal Mode", font=self._body_font
        ).grid(row=right_col0_row, column=0, sticky="w", pady=(0, 2))

        right_col0_row += 1

        inflation_mode = self.controls.get("inflation_mode", "real")
        if inflation_mode not in {"nominal", "real"}:
            inflation_mode = "real"
            self.controls["inflation_mode"] = inflation_mode

        plot_mode_var = tk.StringVar(value=inflation_mode)

        plot_mode_frame = ttk.Frame(right_left_col)
        plot_mode_frame.grid(row=right_col0_row, column=0, sticky="nw", pady=2)

        right_col0_row += 1

        real_rb = ttk.Radiobutton(
            plot_mode_frame,
            text="Real (inflation-adjusted)",
            variable=plot_mode_var,
            value="real",
            style="SimulationControls.TRadiobutton"
        )
        real_rb.grid(row=0, column=0, sticky="w", pady=1)

        Tooltip(
            real_rb, "Show inflation-adjusted values.", font=self._tooltip_font
        )

        raw_rb = ttk.Radiobutton(
            plot_mode_frame,
            text="Raw (nominal)",
            variable=plot_mode_var,
            value="nominal",
            style="SimulationControls.TRadiobutton"
        )
        raw_rb.grid(row=1, column=0, sticky="w", pady=1)

        Tooltip(
            raw_rb, "Show non-inflation-adjusted nominal values.",
            font=self._tooltip_font
        )

        def on_plot_mode_changed(*_):
            self.controls["inflation_mode"] = plot_mode_var.get()

        plot_mode_var.trace_add("write", on_plot_mode_changed)

        right_col0_row += 1

        # Plot Style
        ttk.Label(
            right_left_col, text="Plot Style", font=self._body_font
        ).grid(row=right_col0_row, column=0, sticky="w", pady=(14, 2))

        right_col0_row += 1

        subplot_mode_label_to_value = {
            "Fill": "fill",
            "Risk Analysis": "risk_analysis",
            "Sub Categories": "sub_categories",
            "Tax-Deferred / Taxable Savings": "pre_post_tax",
        }
        subplot_mode_value_to_label = {
            value: label for label, value in subplot_mode_label_to_value.items()
        }

        results_mode = self.controls.get("results_mode", "fill")
        if results_mode not in subplot_mode_value_to_label:
            results_mode = "fill"
            self.controls["results_mode"] = results_mode

        subplot_mode_var = tk.StringVar(
            value=subplot_mode_value_to_label[results_mode]
        )

        plot_style_frame = ttk.Frame(right_left_col)
        plot_style_frame.grid(row=right_col0_row, column=0, sticky="nw", pady=2)

        right_col0_row += 1

        plot_style_options = [
            "Fill",
            "Risk Analysis",
            "Sub Categories",
            "Tax-Deferred / Taxable Savings",
        ]

        plot_style_tooltips = {
            "Fill": (
                "Display a single simulation result as filled plot areas."
            ),
            "Risk Analysis": (
                "Display percentile bands from either Monte Carlo simulations "
                "or rolling historical windows, depending on the selected "
                "Risk Analysis Mode."
            ),
            "Sub Categories": (
                "Display simulation results separated into detailed categories."
            ),
            "Tax-Deferred / Taxable Savings": (
                "Display portfolio results separated into tax-deferred and "
                "taxable savings."
            ),
        }

        for i, option in enumerate(plot_style_options):
            rb = ttk.Radiobutton(
                plot_style_frame,
                text=option,
                variable=subplot_mode_var,
                value=option,
                style="SimulationControls.TRadiobutton"
            )
            rb.grid(row=i, column=0, sticky="w", pady=1)

            Tooltip(
                rb,
                plot_style_tooltips[option],
                font=self._tooltip_font
            )


        def on_subplot_mode_changed(*_):
            previous_mode = self.controls.get("results_mode", "fill")
            new_mode = subplot_mode_label_to_value[subplot_mode_var.get()]

            self.controls["results_mode"] = new_mode

            if previous_mode == "risk_analysis" and new_mode != "risk_analysis":
                self.controls["risk_analysis_mode"] = "monte_carlo"
                monte_carlo_mode_var.set("monte_carlo")

            update_include_realestate_visibility()


        subplot_mode_var.trace_add("write", on_subplot_mode_changed)

        # Simulated Shortfall Rate
        shortfall_var = tk.BooleanVar(
            value=self.controls.get("show_simulated_shortfall_rate", True)
        )

        shortfall_cb = ttk.Checkbutton(
            right_left_col,
            text="Show Simulated Shortfall Rate",
            variable=shortfall_var,
            style="SimulationControls.TCheckbutton"
        )
        shortfall_cb.grid(row=right_col0_row, column=0, sticky="w", pady=(10, 2))

        Tooltip(
            shortfall_cb,
            "Display the share of Monte Carlo runs that end in shortfall. "
            "This is a simulation outcome summary for educational use and is not financial advice.",
            font=self._tooltip_font
        )


        def on_shortfall_changed(*_):
            self.controls["show_simulated_shortfall_rate"] = shortfall_var.get()

        shortfall_var.trace_add("write", on_shortfall_changed)

        right_col0_row += 1

        # -------------------------------------------------
        # RIGHT PANEL: Real Estate visibility tied to Plot Style
        # -------------------------------------------------
        include_realestate_section = ttk.Frame(right_right_col)
        include_realestate_section.grid(row=0, column=0, sticky="nw")

        include_realestate_var = tk.BooleanVar(
            value=self.controls.get("include_realestate", False)
        )

        include_realestate_cb = ttk.Checkbutton(
            include_realestate_section,
            text="Include Real Estate in Simulation",
            variable=include_realestate_var,
            style="SimulationControls.TCheckbutton"
        )
        include_realestate_cb.grid(row=0, column=0, sticky="w", pady=2)

        Tooltip(
            include_realestate_cb,
            "Include real estate in simulation results. Hidden when Plot Style is Risk Analysis.",
            font=self._tooltip_font
        )


        def on_include_realestate_changed(*_):
            self.controls["include_realestate"] = include_realestate_var.get()

        include_realestate_var.trace_add("write", on_include_realestate_changed)


        def update_include_realestate_visibility(*_):
            visible_plot_styles = {
                "Fill",
                "Sub Categories",
                "Tax-Deferred / Taxable Savings",
            }

            if subplot_mode_var.get() in visible_plot_styles:
                include_realestate_section.grid()
            else:
                include_realestate_section.grid_remove()

        update_include_realestate_visibility()

        # -------------------------------------------------
        # RIGHT PANEL: Risk Analysis options
        # -------------------------------------------------
        monte_carlo_section = ttk.Frame(right_right_col)
        monte_carlo_section.grid(row=0, column=0, sticky="nw")

        ttk.Label(
            monte_carlo_section, text="Risk Analysis Mode", font=self._body_font
        ).grid(row=0, column=0, sticky="w", pady=(0, 2))

        monte_carlo_mode_var = tk.StringVar(
            value=self.controls.get("risk_analysis_mode", "monte_carlo")
        )

        monte_carlo_mode_frame = ttk.Frame(monte_carlo_section)
        monte_carlo_mode_frame.grid(row=1, column=0, sticky="nw", pady=2)

        mc_mode_path_rb = ttk.Radiobutton(
            monte_carlo_mode_frame,
            text="Monte Carlo",
            variable=monte_carlo_mode_var,
            value="monte_carlo",
            style="SimulationControls.TRadiobutton"
        )
        mc_mode_path_rb.grid(row=0, column=0, sticky="w", pady=1)

        Tooltip(
            mc_mode_path_rb,
            "Generate simulated investment returns using historical averages, volatility "
            "and optional correlations.\n\n"
            "Inflation remains constant throughout each simulation. Normally distributed "
            "investment returns can produce negative nominal cash returns.",
            font=self._tooltip_font
        )

        mc_mode_historical_rb = ttk.Radiobutton(
            monte_carlo_mode_frame,
            text="Historical Windows",
            variable=monte_carlo_mode_var,
            value="historical_windows",
            style="SimulationControls.TRadiobutton"
        )
        mc_mode_historical_rb.grid(row=2, column=0, sticky="w", pady=1)

        Tooltip(
            mc_mode_historical_rb,
            (
                "Generate percentile bands from all overlapping rolling "
                "historical return windows in the historical market dataset."
            ),
            font=self._tooltip_font
        )


        def on_monte_carlo_mode_changed(*_):
            self.controls["risk_analysis_mode"] = monte_carlo_mode_var.get()
            update_monte_carlo_dependent_visibility()


        monte_carlo_mode_var.trace_add("write", on_monte_carlo_mode_changed)

        ttk.Label(
            monte_carlo_section, text="Risk Analysis Plot Style", font=self._body_font
        ).grid(row=3, column=0, sticky="w", pady=(20, 2))

        monte_carlo_plot_style_var = tk.StringVar(
            value=self.controls.get("risk_analysis_plot_style", "fill")
        )

        monte_carlo_plot_style_frame = ttk.Frame(monte_carlo_section)
        monte_carlo_plot_style_frame.grid(row=4, column=0, sticky="nw", pady=2)

        mc_plot_fill_rb = ttk.Radiobutton(
            monte_carlo_plot_style_frame,
            text="fill",
            variable=monte_carlo_plot_style_var,
            value="fill",
            style="SimulationControls.TRadiobutton"
        )
        mc_plot_fill_rb.grid(row=0, column=0, sticky="w", pady=1)

        Tooltip(
            mc_plot_fill_rb,
            "Display Monte Carlo results using a filled band.",
            font=self._tooltip_font
        )

        mc_plot_line_rb = ttk.Radiobutton(
            monte_carlo_plot_style_frame,
            text="line",
            variable=monte_carlo_plot_style_var,
            value="line",
            style="SimulationControls.TRadiobutton"
        )
        mc_plot_line_rb.grid(row=1, column=0, sticky="w", pady=1)

        Tooltip(
            mc_plot_line_rb,
            "Display Monte Carlo results using summary lines.",
            font=self._tooltip_font
        )

        mc_plot_all_lines_rb = ttk.Radiobutton(
            monte_carlo_plot_style_frame,
            text="all_lines",
            variable=monte_carlo_plot_style_var,
            value="all_lines",
            style="SimulationControls.TRadiobutton"
        )
        mc_plot_all_lines_rb.grid(row=2, column=0, sticky="w", pady=1)

        Tooltip(
            mc_plot_all_lines_rb,
            "Display all Monte Carlo paths as lines.",
            font=self._tooltip_font
        )


        def on_monte_carlo_plot_style_changed(*_):
            self.controls["risk_analysis_plot_style"] = monte_carlo_plot_style_var.get()


        monte_carlo_plot_style_var.trace_add(
            "write", on_monte_carlo_plot_style_changed
        )

        correlated_returns_var = tk.BooleanVar(
            value=self.controls.get("use_correlated_returns", True)
        )

        correlated_returns_cb = ttk.Checkbutton(
            monte_carlo_section,
            text="Correlated Asset Returns",
            variable=correlated_returns_var,
            style="SimulationControls.TCheckbutton"
        )
        correlated_returns_cb.grid(row=5, column=0, sticky="w", pady=(8, 2))

        Tooltip(
            correlated_returns_cb,
            "Use correlated annual returns across asset classes in Monte Carlo mode.",
            font=self._tooltip_font
        )


        def on_correlated_returns_changed(*_):
            val = correlated_returns_var.get()
            self.controls["use_correlated_returns"] = val


        correlated_returns_var.trace_add(
            "write", on_correlated_returns_changed
        )

        historical_note = ttk.Label(
            monte_carlo_section,
            text=(
                "Historical Windows uses historical\n"
                "annual returns and inflation.\n"
                "Correlated returns do not apply in\n"
                "this mode."
            ),
            justify="left",
            font=self._body_font
        )
        historical_note.grid(row=6, column=0, sticky="w", pady=(8, 2))

        def update_monte_carlo_dependent_visibility(*_):
            is_historical = monte_carlo_mode_var.get() == "historical_windows"

            if is_historical:
                correlated_returns_cb.state(["disabled"])
                historical_note.grid()
            else:
                correlated_returns_cb.state(["!disabled"])
                historical_note.grid_remove()


        def update_monte_carlo_visibility(*_):
            is_risk_analysis = (
                subplot_mode_label_to_value[subplot_mode_var.get()] == "risk_analysis"
            )

            state = "disabled" if is_risk_analysis else "!disabled"
            tax_overlay_cb.state([state])
            fund_overlay_cb.state([state])

            if is_risk_analysis:
                monte_carlo_section.grid()
            else:
                monte_carlo_section.grid_remove()

        subplot_mode_var.trace_add("write", update_monte_carlo_visibility)

        update_monte_carlo_visibility()
        update_monte_carlo_dependent_visibility()


    def _apply_scaled_styles(self):
        style = ttk.Style(self)
        style.configure("SimulationControls.TCheckbutton", font=self._body_font)
        style.configure("SimulationControls.TRadiobutton", font=self._body_font)

        scale = self._get_gui_scale()
        panel_column_minsize = max(1, round(self._panel_column_minsize * scale))
        panel_gap = max(1, round(self._panel_gap * scale))

        if self._left_panel is not None:
            self._left_panel.columnconfigure(0, minsize=panel_column_minsize)
            self._left_panel.columnconfigure(1, minsize=panel_column_minsize)
            self._left_panel.grid_configure(padx=(0, panel_gap))

        if self._right_right_col is not None:
            self._right_right_col.grid_configure(padx=(panel_gap, 0))
