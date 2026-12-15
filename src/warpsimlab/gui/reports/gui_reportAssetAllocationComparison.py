# gui_reportAssetAllocationComparison.py

import copy
import tkinter as tk
import tkinter.font as tkfont
from tkinter import messagebox, ttk

from src.warpsimlab.gui.gui_scaling import ScalableFrameMixin
from src.warpsimlab.gui.gui_validation import parse_finite_float


class AssetAllocationComparisonReportFrame(ScalableFrameMixin, ttk.Frame):

    DEFAULT_OPTIONS = {
        "equity_percentages": [0, 20, 40, 60, 80, 100],
        "output": {
            "generate_html": True,
            "open_report_in_browser": False,
        },
    }


    def __init__(self, parent, report_options, parent_gui, title="Asset Allocation Comparison Report"):
        super().__init__(parent, padding=10)

        self.options = report_options
        self.parent_gui = parent_gui
        self.working_options = self._normalize_options(report_options)

        self._body_font = tkfont.nametofont("TkDefaultFont").copy()
        self._title_font = self._body_font.copy()
        self._title_font.configure(weight="bold")
        self._text_font = self._body_font.copy()
        self._text_bold_font = self._body_font.copy()
        self._text_bold_font.configure(weight="bold")
        self._text_italic_font = self._body_font.copy()
        self._text_italic_font.configure(slant="italic")
        self._section_font = self._body_font.copy()
        self._section_font.configure(size=int(self._body_font.cget("size")) + 1, weight="bold")

        self._equity_entries = []
        self._initialize_frame_scaling()
        self._register_scalable_font(self._body_font)
        self._register_scalable_font(self._title_font)
        self._register_scalable_font(self._text_font)
        self._register_scalable_font(self._text_bold_font)
        self._register_scalable_font(self._text_italic_font)
        self._register_scalable_font(self._section_font)
        self._apply_gui_scale()

        self.current_equity_percent, self.current_bonds_percent, self.current_cash_percent = (
            self._compute_current_allocation()
        )


        self._build_header(title)
        self._build_current_allocation()
        self._build_equity_cases()
        self._build_output_options()
        self._build_buttons()


    def _apply_scaled_styles(self):
        style = ttk.Style(self)
        style.configure("AssetAllocationReport.TEntry", font=self._body_font)
        style.configure("AssetAllocationReport.TCheckbutton", font=self._body_font)
        style.configure("AssetAllocationReport.TButton", font=self._body_font)

        for entry in self._equity_entries:
            entry.configure(width=7)


    def _build_header(self, title):
        header_frame = ttk.Frame(self)
        header_frame.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))

        ttk.Label(
            header_frame,
            text=f"Reports > {title}",
            font=self._title_font,
        ).pack(side="left")

        ttk.Label(
            header_frame,
            text=" - Compare how different household equity allocations affect modeled financial outcomes.",
            font=self._text_font,
        ).pack(side="left")

        note_frame = ttk.Frame(self)
        note_frame.grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 12))

        ttk.Label(
            note_frame,
            text="NOTE: Asset Allocation Comparison Reports are written to: ",
            font=self._text_italic_font,
        ).pack(side="left")

        ttk.Label(
            note_frame,
            text="Desktop \\ WARPSimLab \\ Reports",
            font=self._text_bold_font,
        ).pack(side="left")


    def _build_current_allocation(self):
        ttk.Label(self, text="Current Allocation", font=self._section_font).grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(4, 4)
        )

        current_frame = ttk.Frame(self)
        current_frame.grid(row=3, column=0, columnspan=2, sticky="w", pady=(0, 12))

        equity = self._format_percentage(self.current_equity_percent)
        bonds = self._format_percentage(self.current_bonds_percent)
        cash = self._format_percentage(self.current_cash_percent)

        ttk.Label(current_frame, text=f"Equity: {equity}%", font=self._text_bold_font).pack(
            side="left", padx=(0, 22)
        )
        ttk.Label(current_frame, text=f"Bonds: {bonds}%", font=self._text_font).pack(
            side="left", padx=(0, 22)
        )
        ttk.Label(current_frame, text=f"Cash: {cash}%", font=self._text_font).pack(side="left")


    def _build_equity_cases(self):
        ttk.Label(self, text="Equity Allocation Cases", font=self._section_font).grid(
            row=4, column=0, columnspan=2, sticky="w", pady=(4, 4)
        )

        ttk.Label(
            self,
            text=(
                "Enter household equity percentages to compare. Leave unused fields blank. "
                "The actual current allocation is included automatically."
            ),
            font=self._text_font,
            wraplength=900,
            justify="left",
        ).grid(row=5, column=0, columnspan=2, sticky="w", pady=(0, 8))

        values_frame = ttk.Frame(self)
        values_frame.grid(row=6, column=0, columnspan=2, sticky="w", pady=(0, 8))

        self.equity_vars = []
        percentages = self.working_options["equity_percentages"]

        for index in range(6):
            value = ""

            if index < len(percentages):
                value = percentages[index]

            text = ""

            if value != "":
                text = self._format_percentage(value)

            var = tk.StringVar(value=text)
            self.equity_vars.append(var)

            entry = ttk.Entry(
                values_frame,
                textvariable=var,
                width=7,
                justify="right",
                font=self._body_font,
                style="AssetAllocationReport.TEntry",
            )
            entry.grid(row=0, column=index * 2, padx=(0, 2))
            self._equity_entries.append(entry)

            ttk.Label(values_frame, text="%", font=self._body_font).grid(
                row=0, column=(index * 2) + 1, sticky="w", padx=(0, 10)
            )

        ttk.Label(
            self,
            text=(
                "For each comparison case, the remaining non-equity allocation is divided between "
                "bonds and cash using the current household bond-to-cash ratio."
            ),
            font=self._text_font,
            wraplength=900,
            justify="left",
        ).grid(row=7, column=0, columnspan=2, sticky="w", pady=(2, 12))


    def _build_output_options(self):
        self.open_browser_var = tk.BooleanVar(
            value=self.working_options["output"].get("open_report_in_browser", False)
        )

        ttk.Checkbutton(
            self,
            text="Open HTML report in web browser when complete",
            variable=self.open_browser_var,
            style="AssetAllocationReport.TCheckbutton",
        ).grid(row=8, column=0, columnspan=2, sticky="w", pady=2)


    def _build_buttons(self):
        button_frame = ttk.Frame(self)
        button_frame.grid(row=9, column=0, columnspan=2, sticky="w", pady=(18, 0))

        ttk.Label(
            button_frame,
            text="Please be patient. Generating this report may take several seconds.",
            font=self._text_bold_font,
        ).pack(side="top", anchor="w", pady=(0, 8))

        ttk.Button(
            button_frame,
            text="Apply",
            command=self.apply_changes,
            style="AssetAllocationReport.TButton",
        ).pack(side="left", padx=(0, 8))

        ttk.Button(
            button_frame,
            text="Cancel",
            command=self.cancel_changes,
            style="AssetAllocationReport.TButton",
        ).pack(side="left")


    def _normalize_options(self, report_options):
        normalized = copy.deepcopy(self.DEFAULT_OPTIONS)

        if not isinstance(report_options, dict):
            return normalized

        percentages = report_options.get("equity_percentages")

        if isinstance(percentages, list):
            normalized["equity_percentages"] = list(percentages)

        output = report_options.get("output")

        if isinstance(output, dict):
            normalized["output"].update(output)

        return normalized


    def _portfolio_components(self, portfolio):
        if portfolio is None:
            return 0.0, 0.0, 0.0

        equity = (
            float(getattr(portfolio, "equity_pre", 0.0))
            + float(getattr(portfolio, "equity_post", 0.0))
            + float(getattr(portfolio, "equity_roth", 0.0))
            + float(getattr(portfolio, "hsa_equity", 0.0))
        )

        bonds = (
            float(getattr(portfolio, "bond_pre", 0.0))
            + float(getattr(portfolio, "bond_post", 0.0))
            + float(getattr(portfolio, "bond_roth", 0.0))
            + float(getattr(portfolio, "hsa_bond", 0.0))
        )

        cash = (
            float(getattr(portfolio, "cash_pre", 0.0))
            + float(getattr(portfolio, "cash_post", 0.0))
            + float(getattr(portfolio, "cash_roth", 0.0))
            + float(getattr(portfolio, "hsa_cash", 0.0))
        )

        return equity, bonds, cash


    def _compute_current_allocation(self):
        h_equity, h_bonds, h_cash = self._portfolio_components(self.parent_gui.husband_portfolio)

        w_equity = 0.0
        w_bonds = 0.0
        w_cash = 0.0

        if self.parent_gui.simulation_controls.get("second_person_enabled", False):
            w_equity, w_bonds, w_cash = self._portfolio_components(self.parent_gui.wife_portfolio)

        equity = h_equity + w_equity
        bonds = h_bonds + w_bonds
        cash = h_cash + w_cash
        total = equity + bonds + cash

        if total <= 0.0:
            return 0.0, 0.0, 100.0

        return 100.0 * equity / total, 100.0 * bonds / total, 100.0 * cash / total


    def _format_percentage(self, value):
        value = float(value)

        if value.is_integer():
            return str(int(value))

        return f"{value:.2f}".rstrip("0").rstrip(".")


    def _parse_equity_percentages(self):
        values = []

        for var in self.equity_vars:
            text = var.get().strip()

            if text == "":
                continue

            try:
                value = parse_finite_float(text)
            except ValueError as exc:
                raise ValueError(f"'{text}' is not a valid equity percentage: {exc}") from exc

            if value < 0.0 or value > 100.0:
                raise ValueError("Equity percentages must be between 0 and 100.")

            values.append(value)

        if len(values) < 2:
            raise ValueError("Enter at least two equity percentages.")

        if len(set(values)) != len(values):
            raise ValueError("Duplicate equity percentages are not allowed.")

        non_equity = self.current_bonds_percent + self.current_cash_percent

        if non_equity <= 0.0 and any(value < 100.0 for value in values):
            raise ValueError(
                "The current portfolio contains no bonds or cash. WARPSimLab therefore has no current "
                "bond-to-cash ratio to preserve for lower-equity comparison cases."
            )

        values.sort()
        return values


    def apply_changes(self):
        try:
            percentages = self._parse_equity_percentages()
        except ValueError as exc:
            messagebox.showerror("Invalid Asset Allocation Comparison", str(exc), parent=self)
            return

        self.working_options["equity_percentages"] = percentages
        self.working_options["output"]["open_report_in_browser"] = self.open_browser_var.get()

        self.options.clear()
        self.options.update(copy.deepcopy(self.working_options))

        self.parent_gui.edit_blank()
        self.parent_gui.run_simulation_from_gui(sim_type="asset_allocation_comparison_report")


    def cancel_changes(self):
        self.working_options = self._normalize_options(self.options)
        self.parent_gui.edit_blank()