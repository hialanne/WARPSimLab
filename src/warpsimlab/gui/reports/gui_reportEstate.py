# gui_reportEstate.py

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, messagebox

from src.warpsimlab.gui.gui_scaling import ScalableFrameMixin
from src.warpsimlab.utils.tooltip import Tooltip


class EstateReportFrame(ScalableFrameMixin, ttk.Frame):

    def __init__(self, parent, report_options, parent_gui, title="Estate Report"):
        super().__init__(parent, padding=10)

        self.options = report_options
        self.parent_gui = parent_gui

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
        style.configure("EstateReport.TButton", font=self._body_font)


    def _build_header(self, title):
        header_frame = ttk.Frame(self)
        header_frame.grid(row=0, column=0, sticky="w", pady=(0, 8))

        ttk.Label(header_frame, text=f"Reports > {title}", font=self._title_font).pack(side="left")

        ttk.Label(
            self, font=self._body_font, wraplength=900, justify="left",
            text="Examine the projected value and composition of your estate "
                 "and learn about the financial implications of inherited assets."
        ).grid(row=1, column=0, sticky="w", pady=(0, 12))

        note_frame = ttk.Frame(self)
        note_frame.grid(row=2, column=0, sticky="w", pady=(0, 12))

        ttk.Label(note_frame, text="NOTE: Estate Reports are written to: ",
                  font=self._text_italic_font).pack(side="left")

        ttk.Label(note_frame, text="Desktop \\ WARPSimLab \\ Reports",
                  font=self._text_bold_font).pack(side="left")


    def _build_content(self):
        content_frame = ttk.Frame(self)
        content_frame.grid(row=3, column=0, sticky="nw")

        ttk.Label(content_frame, text="Output", font=self._section_font).grid(
            row=0, column=0, sticky="w", pady=(10, 4)
        )

        html_checkbutton = ttk.Checkbutton(
            content_frame, text="HTML Report", variable=self.generate_html_var,
            style="EstateReport.TCheckbutton"
        )
        html_checkbutton.grid(row=1, column=0, sticky="w", pady=2)

        Tooltip(html_checkbutton, "Generate the Estate Report as a formatted HTML file.",
                font=self._tooltip_font)

        browser_checkbutton = ttk.Checkbutton(
            content_frame, text="Open HTML report in web browser when complete",
            variable=self.open_report_in_browser_var, style="EstateReport.TCheckbutton"
        )
        browser_checkbutton.grid(row=2, column=0, sticky="w", pady=2)

        Tooltip(browser_checkbutton, "Open the generated HTML report in the default web browser.",
                font=self._tooltip_font)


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

        self.options["output"]["generate_html"] = self.generate_html_var.get()
        self.options["output"]["open_report_in_browser"] = self.open_report_in_browser_var.get()

        self.parent_gui.edit_blank()
        self.parent_gui.run_simulation_from_gui(sim_type="estate_report")


    def cancel_changes(self):
        self.parent_gui.edit_blank()