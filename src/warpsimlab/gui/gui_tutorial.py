# gui_tutorial.py

import tkinter.font as tkfont
from tkinter import ttk

from src.warpsimlab.gui.gui_scaling import ScalableFrameMixin


class TutorialFrame(ScalableFrameMixin, ttk.Frame):
    """Launch the Basic and Advanced guided tutorials."""

    BTN_WIDTH = 26

    def __init__(
        self,
        parent,
        start_basic_tutorial_callback=None,
        start_advanced_building_tutorial_callback=None,
        start_advanced_analysis_tutorial_callback=None,
        title="Tutorials",
        **kwargs
    ):
        super().__init__(parent, padding=10, **kwargs)
        self._body_font = tkfont.nametofont("TkDefaultFont").copy()
        self._header_font = self._body_font.copy()
        self._header_font.configure(weight="bold")
        self._button_font = self._body_font.copy()
        self._button_font.configure(size=int(self._body_font.cget("size")) + 2, weight="bold")
        self._card_font = self._body_font.copy()

        self._initialize_frame_scaling()
        self._register_scalable_font(self._body_font)
        self._register_scalable_font(self._header_font)
        self._register_scalable_font(self._button_font)
        self._register_scalable_font(self._card_font)
        self._apply_gui_scale()

        self.start_basic_tutorial_callback = (
            start_basic_tutorial_callback
        )
        self.start_advanced_building_tutorial_callback = (
            start_advanced_building_tutorial_callback
        )
        self.start_advanced_analysis_tutorial_callback = (
            start_advanced_analysis_tutorial_callback
        )
        self.title = title

        self._build_fields()


    def _apply_scaled_styles(self):
        style = ttk.Style(self)
        style.configure("TutorialButton.TButton", font=self._button_font, padding=(12, 10))
        style.configure("TutorialCard.TLabelframe", borderwidth=2, relief="solid")
        style.configure("TutorialCard.TLabelframe.Label", font=self._card_font)


    def _build_fields(self):
        header_frame = ttk.Frame(self)
        header_frame.pack(
            anchor="w",
            fill="x",
            pady=(0, 14),
        )

        ttk.Label(header_frame, text="Home > Tutorials", font=self._header_font).pack(side="left")

        ttk.Label(
            header_frame,
            text=(
                " - Choose a guided tutorial based on what you want to learn. "
                "Tutorials use the financial data currently loaded and do not "
                "reset your scenario."
            ),
            font=self._body_font,
        ).pack(side="left")

        tutorials_container = ttk.Frame(self)
        tutorials_container.pack(fill="x", expand=False)

        # Basic Tutorial
        basic_frame = ttk.LabelFrame(
            tutorials_container,
            text="Basic Tutorial",
            style="TutorialCard.TLabelframe",
            padding=12,
        )
        basic_frame.pack(fill="x", pady=(0, 10))

        ttk.Label(
            basic_frame,
            text=(
                "Learn the primary income, expense, and portfolio inputs. "
                "Run a simulation, review the Simulation Summary, change an input, "
                "compare results, and save your work. This tutorial automatically "
                "selects Basic mode."
            ),
            font=self._body_font,
            wraplength=850,
            justify="left",
        ).pack(anchor="w", pady=(0, 10))

        if self.start_basic_tutorial_callback is not None:
            ttk.Button(
                basic_frame,
                text="Start Basic Tutorial",
                style="TutorialButton.TButton",
                width=self.BTN_WIDTH,
                command=self.start_basic_tutorial_callback,
            ).pack(anchor="w")

        # Advanced Tutorial 1
        advanced_build_frame = ttk.LabelFrame(
            tutorials_container,
            text="Advanced Tutorial 1: Build the Simulation",
            style="TutorialCard.TLabelframe",
            padding=12,
        )
        advanced_build_frame.pack(fill="x", pady=(0, 10))

        ttk.Label(
            advanced_build_frame,
            text=(
                "Configure detailed income, assets, real estate, retirement "
                "spending, market assumptions, simulation settings, and "
                "display controls."
                " This tutorial automatically selects Advanced mode."
            ),
            font=self._body_font,
            wraplength=850,
            justify="left",
        ).pack(anchor="w", pady=(0, 10))

        if self.start_advanced_building_tutorial_callback is not None:
            ttk.Button(
                advanced_build_frame,
                text="Start Building Tutorial",
                style="TutorialButton.TButton",
                width=self.BTN_WIDTH,
                command=self.start_advanced_building_tutorial_callback,
            ).pack(anchor="w")

        # Advanced Tutorial 2
        advanced_analysis_frame = ttk.LabelFrame(
            tutorials_container,
            text="Advanced Tutorial 2: Analyze Results",
            style="TutorialCard.TLabelframe",
            padding=12,
        )
        advanced_analysis_frame.pack(fill="x", pady=(0, 14))

        ttk.Label(
            advanced_analysis_frame,
            text=(
                "Review result plots, experiment with Scenario Explorer, "
                "generate reports, and examine tax and portfolio-risk results."
                " This tutorial automatically selects Advanced mode."
            ),
            font=self._body_font,
            wraplength=850,
            justify="left",
        ).pack(anchor="w", pady=(0, 10))

        if self.start_advanced_analysis_tutorial_callback is not None:
            ttk.Button(
                advanced_analysis_frame,
                text="Start Analysis Tutorial",
                style="TutorialButton.TButton",
                width=self.BTN_WIDTH,
                command=self.start_advanced_analysis_tutorial_callback,
            ).pack(anchor="w")

