# gui_historicalData.py

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, messagebox

from src.warpsimlab.gui.gui_validation import mark_validation_failed, parse_finite_float
from src.warpsimlab.utils.tooltip import Tooltip
from src.warpsimlab.gui.gui_scaling import ScalableFrameMixin
from src.warpsimlab.gui.gui_utils import bind_entry_commit_on_return


class HistoricalEditFrame(ScalableFrameMixin, ttk.Frame):
    """
    Display historical market statistics and edit market period selections
    and percentage-point adjustments.

    Authoritative market period selections are maintained by the main GUI.
    Statistical calculations are performed by MarketStatistics.
    """

    def __init__(self, parent, historical_data, title="Historical Data"):
        super().__init__(parent, padding=10)

        self.data = historical_data

        self._body_font = tkfont.nametofont("TkDefaultFont").copy()
        self._header_font = self._body_font.copy()
        self._header_font.configure(weight="bold")
        self._header_text_font = self._body_font.copy()
        self._section_font = self._header_font.copy()
        self._section_font.configure(size=int(self._body_font.cget("size")) + 1)
        self._tooltip_font = self._body_font.copy()

        self._initialize_frame_scaling()
        self._register_scalable_font(self._body_font)
        self._register_scalable_font(self._header_font)
        self._register_scalable_font(self._header_text_font)
        self._register_scalable_font(self._section_font)
        self._register_scalable_font(self._tooltip_font)
        self._apply_gui_scale()

        header_frame = ttk.Frame(self)
        header_frame.grid(row=0, column=0, sticky="w", pady=(0, 10))

        ttk.Label(
            header_frame, text="Simulation > Assumptions", font=self._header_font
        ).pack(side="left")

        ttk.Label(
            header_frame,
            text=" - Select historical market conditions and adjust returns and inflation.",
            font=self._header_text_font
        ).pack(side="left")

        body_frame = ttk.Frame(self)
        body_frame.grid(row=2, column=0, sticky="nw")

        self.left_frame = ttk.Frame(body_frame)
        self.left_frame.grid(row=0, column=0, sticky="nw", padx=(0, 20))

        sep = ttk.Separator(body_frame, orient="vertical")
        sep.grid(row=0, column=1, sticky="ns", padx=5, pady=0)

        self.right_frame = ttk.Frame(body_frame)
        self.right_frame.grid(row=0, column=2, sticky="nw", padx=(40, 0))

        selection = self.data.market_period_selection
        self._preset_var = tk.StringVar(value=selection["preset_id"])
        self._stat_labels = {}
        self._adjustment_vars = {}
        self._market_edit_widgets = []
        self._market_editing_locked = False

        self._build_numeric_fields()
        self._build_market_data_selection()
        self._build_period_description()
        self._build_methodology_notes()
        self._build_restoration_notice()
        self._refresh_market_fields()
        self._refresh_restoration_state()

    def _apply_scaled_styles(self):
        style = ttk.Style(self)
        style.configure("HistoricalData.TRadiobutton", font=self._body_font)


    def _build_numeric_fields(self):
        ttk.Label(
            self.left_frame, text="Market Assumptions", font=self._section_font
        ).grid(row=0, column=0, columnspan=5, sticky="w", pady=(0, 10))

        headers = (
            ("", None),
            ("Compound\nRate (%)",
             "Geometric mean of annual historical rates.\n"
             "Used for deterministic projections and constant inflation."),
            ("Average\nAnnual (%)",
             "Arithmetic mean of annual historical returns.\n"
             "Used for Monte Carlo asset returns."),
            ("Standard\nDeviation (pp)",
             "Historical annual return volatility, measured in percentage points.\n"
             "Used for Monte Carlo asset returns."),
            ("Adjustment\n(pp)",
             "Additive adjustment in percentage points.\n"
             "For example, -2.00 changes a 10% annual return to 8%.\n"
             "Adjustments are applied to historical annual observations."),
        )

        for column, (header, tooltip_text) in enumerate(headers):
            header_label = ttk.Label(
                self.left_frame, text=header, font=self._header_font, justify="center"
            )
            header_label.grid(row=1, column=column, padx=8, pady=(0, 5))

            if tooltip_text:
                Tooltip(header_label, tooltip_text, font=self._tooltip_font)

        series_labels = (
            ("equities", "Stocks"),
            ("bonds", "Bonds"),
            ("cash", "Cash"),
            ("real_estate", "Real Estate"),
            ("inflation", "Inflation"),
        )

        fields = (
            "geometric_mean",
            "arithmetic_mean",
            "standard_deviation",
        )

        adjustments = self.data.market_period_selection["adjustments"]

        for row, (series, label) in enumerate(series_labels, start=2):
            series_label = ttk.Label(self.left_frame, text=label, font=self._body_font)
            series_label.grid(row=row, column=0, sticky="w", pady=3)

            if series == "equities":
                Tooltip(
                    series_label,
                    "Stocks are represented by broad US stock market returns, including "
                    "price appreciation or depreciation and reinvested dividends.",
                    font=self._tooltip_font
                )
            elif series == "bonds":
                Tooltip(
                    series_label,
                    "Bonds are represented by a 10-year US Treasury proxy. Total returns include "
                    "interest income and changes in market value. Other types of bonds may "
                    "perform differently.\n\n"
                    "For tax calculations, all simulation methods estimate annual bond interest "
                    "using the compound average bond return for the selected market period, "
                    "less applicable fund expenses.\n\n"
                    "Historical Windows uses this same interest assumption across all historical "
                    "years. Portfolio growth continues to use each year's historical total return.",
                    font=self._tooltip_font
                )

            elif series == "cash":
                Tooltip(
                    series_label,
                    "Cash is represented by historical short-term interest rates. Monte Carlo "
                    "simulations use a normal distribution that can produce negative nominal "
                    "cash returns.",
                    font=self._tooltip_font
                )
            elif series == "real_estate":
                Tooltip(
                    series_label,
                    "Real estate is represented by historical US residential property price "
                    "appreciation. Rental income, maintenance, financing and transaction "
                    "costs are excluded.",
                    font=self._tooltip_font
                )
            elif series == "inflation":
                Tooltip(
                    series_label,
                    "Inflation is represented by historical changes in the US Consumer Price "
                    "Index (CPI-U).\n\n"
                    "Deterministic and Monte Carlo simulations use a constant inflation rate. "
                    "Historical Windows uses the inflation rate for each historical year.",
                    font=self._tooltip_font
                )

            for column, field in enumerate(fields, start=1):
                value_label = ttk.Label(
                    self.left_frame, text="", font=self._body_font,
                    width=10, anchor="center"
                )
                value_label.grid(row=row, column=column, padx=8, pady=3)

                self._stat_labels[(series, field)] = value_label

            var = tk.StringVar(value=f"{adjustments[series]:.2f}")
            self._adjustment_vars[series] = var

            vcmd = (
                self.register(self._validate_adjustment_on_focusout),
                "%P", series
            )

            entry = ttk.Entry(
                self.left_frame, textvariable=var, width=10,
                font=self._body_font, justify="center",
                validate="focusout", validatecommand=vcmd
            )
            entry.grid(row=row, column=4, padx=8, pady=3)
            bind_entry_commit_on_return(entry)
            self._market_edit_widgets.append(entry)

        reset_button = ttk.Button(
            self.left_frame, text="Reset Adjustments",
            command=self._reset_adjustments
        )
        reset_button.grid(row=7, column=4, pady=(10, 0))
        self._market_edit_widgets.append(reset_button)

    def _build_market_data_selection(self):
        self._market_data_heading = ttk.Label(
            self.right_frame, text="Historical Market Data", font=self._section_font
        )
        self._market_data_heading.grid(row=0, column=0, sticky="w", pady=(0, 10))

        options = self.data.market_statistics.get_preset_options()

        for row, (preset_id, name) in enumerate(options.items(), start=1):
            preset = self.data.market_statistics.get_preset(preset_id)

            first_year = preset["first_year"]
            last_year = preset["last_year"]
            text = f"{name} ({first_year}-{last_year})"

            rb = ttk.Radiobutton(
                self.right_frame, text=text, variable=self._preset_var,
                value=preset_id, command=self._select_market_period,
                style="HistoricalData.TRadiobutton"
            )
            rb.grid(row=row, column=0, sticky="w", pady=2)

            self._market_edit_widgets.append(rb)

            Tooltip(rb, preset["description"], font=self._tooltip_font)


    def _build_methodology_notes(self):
        text = (
            "Deterministic: Compound returns and constant inflation.\n"
            "Monte Carlo: Variable investment returns and constant inflation.\n"
            "Historical Windows: Historical annual returns and inflation.\n\n"
            "Market proxies: Broad US equities (stocks), 10-year US Treasuries (bonds) and short-term interest rates (cash).\n"
            "Real estate appreciation is modeled only in deterministic projections.\n"
            "Adjustments are in percentage points (pp). For example, -2.00 changes a 10% annual return to 8%."
        )

        ttk.Label(
            self, text=text, font=self._body_font, justify="left"
        ).grid(row=4, column=0, sticky="w", pady=(15, 0))


    def _build_restoration_notice(self):
        self._restoration_notice = ttk.Frame(self)

        ttk.Label(
            self._restoration_notice,
            text="Saved Historical Assumptions Retained",
            font=self._section_font
        ).pack(anchor="w", pady=(0, 5))

        self._restoration_details = ttk.Label(
            self._restoration_notice,
            font=self._body_font, justify="left"
        )
        self._restoration_details.pack(anchor="w")

        ttk.Label(
            self._restoration_notice,
            text="Historical Windows uses the currently distributed annual observations.\n"
                 "Adopt current historical data to enable market assumption editing.",
            font=self._body_font, justify="left"
        ).pack(anchor="w", pady=(5, 5))

        ttk.Button(
            self._restoration_notice,
            text="Adopt Current Historical Data",
            command=self._adopt_current_market_data
        ).pack(anchor="w")


    def _refresh_restoration_state(self):
        selection = self.data.market_period_selection
        market_statistics = self.data.market_statistics

        discrepancies = market_statistics.compare_market_period_selection(selection)
        self._market_editing_locked = bool(discrepancies)

        state = "disabled" if self._market_editing_locked else "normal"

        for widget in self._market_edit_widgets:
            widget.configure(state=state)

        if not self._market_editing_locked:
            self._restoration_notice.grid_remove()
            self._market_data_heading.configure(text="Historical Market Data")
            self._preset_var.set(selection["preset_id"])
            return

        preset_id = selection["preset_id"]

        if preset_id not in market_statistics.get_preset_options():
            preset_id = market_statistics.default_preset

        current_preset = market_statistics.get_preset(preset_id)
        current_metadata = market_statistics.get_metadata()

        saved_version = selection["provenance"]["dataset_version"]
        current_version = current_metadata["dataset_version"]

        text = (
            f"Saved: {selection['name']} "
            f"({selection['first_year']}-{selection['last_year']}), "
            f"dataset version {saved_version}\n"
            f"Current: {current_preset['name']} "
            f"({current_preset['first_year']}-{current_preset['last_year']}), "
            f"dataset version {current_version}"
        )

        self._restoration_details.configure(text=text)
        self._market_data_heading.configure(text="Current Historical Market Data")

        self._preset_var.set("")

        self._restoration_notice.grid(row=1, column=0, sticky="w", pady=(0, 15))


    def _adopt_current_market_data(self):
        if not self._market_editing_locked:
            return

        saved_selection = self.data.market_period_selection

        try:
            current_selection, substitutions = self.data.market_statistics.prepare_current_market_selection(saved_selection)
        except ValueError as exc:
            messagebox.showerror("Market Assumptions Error", str(exc), parent=self.winfo_toplevel())
            return

        message = (
            "Replace the saved historical market assumptions with statistics "
            "calculated from the currently distributed historical data?\n\n"
            f"Saved: {saved_selection['name']} "
            f"({saved_selection['first_year']}-{saved_selection['last_year']})\n"
            f"Current: {current_selection['name']} "
            f"({current_selection['first_year']}-{current_selection['last_year']})\n\n"
        )

        if substitutions:
            message += "The following substitutions are required:\n\n"

            for substitution in substitutions:
                message += f"- {substitution}\n"

            message += "\nAll other adjustments will be retained."
        else:
            message += "All existing market adjustments will be retained."

        if not messagebox.askyesno("Adopt Current Historical Data", message, parent=self.winfo_toplevel()):
            return

        self.data.market_period_selection = current_selection

        for series in self._adjustment_vars:
            self._format_adjustment_field(series)

        self._refresh_market_fields()
        self._refresh_restoration_state()


    def _build_period_description(self):
        description_frame = ttk.Frame(self)
        description_frame.grid(row=3, column=0, sticky="w", pady=(15, 0))

        self._coverage_label = ttk.Label(description_frame, font=self._header_font)
        self._coverage_label.pack(anchor="w")

        self._description_label = ttk.Label(description_frame, font=self._body_font)
        self._description_label.pack(anchor="w", pady=(3, 0))


    def _refresh_market_fields(self):
        selection = self.data.market_period_selection
        statistics = selection["statistics"]

        for (series, field), label in self._stat_labels.items():
            if series in ("real_estate", "inflation") and field in (
                "arithmetic_mean", "standard_deviation"
            ):
                text = "-"
            else:
                text = f"{statistics[series][field]:.2f}"

            label.configure(text=text)

        name = selection["name"]
        first_year = selection["first_year"]
        last_year = selection["last_year"]
        observations = selection["observations"]

        self._coverage_label.configure(
            text=f"{name}: {first_year}-{last_year} ({observations} years)"
        )
        self._description_label.configure(text=selection["description"])


    def _format_adjustment_field(self, series):
        adjustment = self.data.market_period_selection["adjustments"][series]
        self._adjustment_vars[series].set(f"{adjustment:.2f}")


    def _validate_adjustment_on_focusout(self, proposed_value, series):
        if self._market_editing_locked:
            return True

        selection = self.data.market_period_selection
        current_value = selection["adjustments"][series]

        if proposed_value == f"{current_value:.2f}":
            return True

        try:
            adjustment = parse_finite_float(proposed_value)

            if adjustment != current_value:
                adjustments = dict(selection["adjustments"])
                adjustments[series] = adjustment

                new_selection = self.data.market_statistics.calculate_effective_statistics(
                    selection["preset_id"], adjustments
                )

                self.data.market_period_selection = new_selection
                self._refresh_market_fields()

            self.after_idle(self._format_adjustment_field, series)
            return True

        except ValueError as exc:
            mark_validation_failed(self)
            self.after_idle(self._format_adjustment_field, series)

            messagebox.showerror(
                "Invalid Adjustment", str(exc), parent=self.winfo_toplevel()
            )
            return True


    def _reset_adjustments(self):
        if self._market_editing_locked:
            return

        preset_id = self.data.market_period_selection["preset_id"]

        self.data.market_period_selection = (
            self.data.market_statistics.calculate_effective_statistics(preset_id)
        )

        for series in self._adjustment_vars:
            self._format_adjustment_field(series)

        self._refresh_market_fields()


    def _select_market_period(self):
        if self._market_editing_locked:
            return

        if not self.data.commit_pending_gui_edits():
            self._preset_var.set(self.data.market_period_selection["preset_id"])
            return

        current_selection = self.data.market_period_selection
        preset_id = self._preset_var.get()

        try:
            new_selection = self.data.market_statistics.calculate_effective_statistics(
                preset_id, current_selection["adjustments"]
            )
        except ValueError as exc:
            self._preset_var.set(current_selection["preset_id"])
            messagebox.showerror(
                "Invalid Market Selection", str(exc), parent=self.winfo_toplevel()
            )
            return

        self.data.market_period_selection = new_selection
        self._refresh_market_fields()

