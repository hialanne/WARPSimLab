# summaryDialog.py

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

from src.warpsimlab.gui.gui_display import set_window_maximized, set_window_normal, window_is_maximized
from src.warpsimlab.gui.gui_scaling import ScalableClientMixin
from src.warpsimlab.gui.gui_settings import (
    SUMMARY_DIALOG_AUTOMATIC,
    SUMMARY_DIALOG_MAXIMIZED,
    geometry_is_visible,
    save_display_settings,
)

from .summaryPortfolio import build_portfolio_tab
from .summaryIncome import build_income_tab
from .summaryCashFlow import build_cash_flow_tab
from .summaryTaxes import build_taxes_tab
from .summaryOverview import build_summary_tab


class SummaryDialog(ScalableClientMixin, tk.Toplevel):

    def __init__(self, results, husband, wife, sim_config, title="Simulation Summary", *, root=None):
        super().__init__(root)
        self.parent_root = root

        self.results = results
        self.husband = husband
        self.wife = wife
        self.sim_config = sim_config
        self._set_display_years()

        parent = root
        parent.update_idletasks()

        development_font_linespace = 24

        # Arial 16 is a fixed calibration reference from the original Windows layout.
        # Its measured line height determines the automatic window scaling factor.
        # Do not substitute TkDefaultFont: its metrics vary by platform and can
        # unexpectedly change the initial window dimensions.
        reference_font = tkfont.Font(root=self, family="Arial", size=16)

        gui_scale = reference_font.metrics("linespace") / development_font_linespace

        width = max(int(1100 * gui_scale), int(parent.winfo_width() * 0.92))
        height = max(int(750 * gui_scale), int(parent.winfo_height() * 0.90)) + 60

        width = min(width, self.winfo_screenwidth() - 60)
        height = min(height, self.winfo_screenheight() - 40)

        self._summary_reference_width = width
        self._summary_reference_height = height
        self._warpsimlab_gui_scale = 1.0
        self._summary_scale_after_id = None

        self._apply_summary_startup_settings(width, height)

        self._button_font = tkfont.nametofont("TkDefaultFont").copy()
        base_size = int(self._button_font.cget("size"))

        self._title_font = self._button_font.copy()
        self._title_font.configure(size=base_size + 5, weight="bold")
        self._title_detail_font = self._title_font.copy()
        self._title_detail_font.configure(weight="normal")
        self._tab_font = self._button_font.copy()
        self._tab_font.configure(size=base_size + 2)
        self._tab_bold_font = self._tab_font.copy()
        self._tab_bold_font.configure(weight="bold")
        self._report_header_font = self._tab_bold_font.copy()
        self._report_body_font = tkfont.nametofont("TkFixedFont").copy()

        # Playing with font size.  Add 1 to increase, subtract 1 to decrease font size. 
        # Be sure to check all three platforms.
        self._report_body_font.configure(size=base_size)
        self._report_body_bold_font = self._report_body_font.copy()
        self._report_body_bold_font.configure(weight="bold")

        self._initialize_scaling(self)
        self._register_scalable_font(self._title_font)
        self._register_scalable_font(self._title_detail_font)
        self._register_scalable_font(self._tab_font)
        self._register_scalable_font(self._tab_bold_font)
        self._register_scalable_font(self._report_header_font)
        self._register_scalable_font(self._report_body_font)
        self._register_scalable_font(self._report_body_bold_font)
        self._register_scalable_font(self._button_font)
        self._apply_gui_scale()

        if self.sim_config.inflation_mode == "real":
            value_basis = "Real"
        else:
            value_basis = "Nominal"

        if self.sim_config.always_use_expense_mode:
            spending_mode = "Expense Mode"
        else:
            spending_mode = "Withdrawal Mode"

        self.summary_title = title
        self.title_detail = f"({value_basis} - {spending_mode})"
        self.display_title = f"{self.summary_title} {self.title_detail}"

        self.title(self.display_title)
        self._build_ui()

        self.protocol("WM_DELETE_WINDOW", self._close_dialog)
        self.bind("<Configure>", self._on_summary_configure, add="+")


    def _apply_summary_startup_settings(self, width, height):
        settings = self.parent_root._warpsimlab_display_settings["summary_dialog"]

        if settings.get("remember_geometry", False):
            if settings.get("last_maximized", False):
                set_window_maximized(self)
                return

            saved_geometry = settings.get("last_geometry")
            screen_width = self.winfo_screenwidth()
            screen_height = self.winfo_screenheight()

            if geometry_is_visible(saved_geometry, screen_width, screen_height):
                set_window_normal(self)
                self.geometry(saved_geometry)
                return

        sizing_mode = settings.get("sizing_mode", SUMMARY_DIALOG_AUTOMATIC)

        if sizing_mode == SUMMARY_DIALOG_MAXIMIZED:
            set_window_maximized(self)
            return

        set_window_normal(self)

        parent = self.parent_root
        x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - height) // 2
        self.geometry(f"{width}x{height}+{x}+{y}")


    def _save_summary_geometry(self):
        display_settings = self.parent_root._warpsimlab_display_settings
        settings = display_settings["summary_dialog"]

        if not settings.get("remember_geometry", False):
            return

        self.update_idletasks()

        maximized = window_is_maximized(self)
        settings["last_maximized"] = maximized

        if not maximized:
            settings["last_geometry"] = self.winfo_geometry()

        save_display_settings(display_settings)


    def _close_dialog(self):
        self._save_summary_geometry()
        self.destroy()


    def _on_summary_configure(self, event):
        if event.widget is not self:
            return

        if self._summary_scale_after_id is not None:
            self.after_cancel(self._summary_scale_after_id)

        self._summary_scale_after_id = self.after(50, self._update_summary_scale)


    def _update_summary_scale(self):
        self._summary_scale_after_id = None

        width = self.winfo_width()
        height = self.winfo_height()

        if width <= 1 or height <= 1:
            return

        scale = min(width / self._summary_reference_width, height / self._summary_reference_height)

        if abs(scale - self._get_gui_scale()) < 0.01:
            return

        self._warpsimlab_gui_scale = scale
        self.event_generate("<<WARPSimLabScaleChanged>>", when="tail")


    def _apply_scaled_styles(self):
        style = ttk.Style(self)
        scale = self._get_gui_scale()

        tab_padx = max(1, round(20 * scale))
        tab_pady = max(1, round(5 * scale))
        selected_tab_padx = max(1, round(40 * scale))

        style.configure("Summary.TNotebook", tabposition="n")
        style.configure("Summary.TNotebook.Tab", font=self._tab_font, padding=[tab_padx, tab_pady])
        style.map(
            "Summary.TNotebook.Tab",
            font=[("selected", self._tab_bold_font)],
            padding=[("selected", [selected_tab_padx, 0])]
        )
        style.configure("Summary.TButton", font=self._button_font)


    def _build_ui(self):
        container = ttk.Frame(self, padding=20)
        container.pack(fill="both", expand=True)

        title_frame = ttk.Frame(container)
        title_frame.grid(row=0, column=0, columnspan=2, pady=(0, 15))

        ttk.Label(title_frame, text=self.summary_title, font=self._title_font).pack(side="left")
        ttk.Label(title_frame, text=self.title_detail, font=self._title_detail_font).pack(side="left", padx=(5, 0))

        notebook = ttk.Notebook(container, style="Summary.TNotebook")
        notebook.grid(row=1, column=0, columnspan=2, sticky="nsew")

        container.columnconfigure(0, weight=1)
        container.columnconfigure(1, weight=1)
        container.rowconfigure(1, weight=1)

        build_portfolio_tab(self, notebook)
        build_income_tab(self, notebook)
        build_cash_flow_tab(self, notebook)
        build_taxes_tab(self, notebook)
        build_summary_tab(self, notebook)

        notebook.bind(
            "<<NotebookTabChanged>>",
            lambda event: self.update_idletasks(),
            add="+"
        )

        ttk.Button(container, text="Close", command=self._close_dialog, style="Summary.TButton").grid(
            row=2, column=0, columnspan=2, pady=(20, 0)
        )


    def _set_display_years(self):
        self.last_operating_index = len(self.results["year"]) - 1
        if self.results["terminal_year"] >= 0 and self.last_operating_index > 0:
            self.last_operating_index -= 1

        # Retirement begins when all surviving household members have retired.
        retirement = self.last_operating_index + 1
        for year in range(1, self.last_operating_index + 1):
            if self.results["husband_alive"][year] and self.husband.age + year < self.husband.retire_age:
                continue
            if self.sim_config.second_person_enabled and self.results["wife_alive"][year]:
                if self.wife.age + year < self.wife.retire_age:
                    continue
            retirement = year
            break

        self.retirement_index = retirement
        self.compare_retirement = True

        # The year before retirement duplicates the first operating year.
        if retirement <= 2:
            self.compare_retirement = False

        # The year after retirement duplicates the last operating year.
        if retirement >= self.last_operating_index - 1:
            self.compare_retirement = False


    def _get_display_indices(self):
        last = self.last_operating_index
        if self.compare_retirement:
            retirement = self.retirement_index
            return [1, retirement - 1, retirement + 1, last]

        if last <= 4:
            return list(range(1, last + 1))

        return [1, round(last / 3), round(2 * last / 3), last]


    def _add_year_headers(self, tab, column_indices, header_font):
        column_headers = [""]
        for column, index in enumerate(column_indices, start=1):
            if column == 1:
                label = "Start\nSimulation"
            elif column == len(column_indices):
                label = "End\nSimulation"
                if self.results["terminal_year"] >= 0:
                    label = "Last\nOperating Year"
            elif not self.compare_retirement:
                label = f"Simulation\nYear {index}"
            elif column == 2:
                label = "Year Before\nRetirement"
            else:
                label = "Year After\nRetirement"

            year = int(self.results["year"][index])
            column_headers.append(f"{label}\n({year})")

        if not column_indices:
            column_headers.append("No Operating Years")

        for col, header in enumerate(column_headers):
            ttk.Label(tab, text=header, font=header_font, anchor="center").grid(
                row=0, column=col, padx=20, pady=5, sticky="nsew"
            )
            tab.columnconfigure(col, weight=0)