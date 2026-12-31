# gui_scenarioController.py

import sys
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

SCENARIO_MODE_SCENARIO_VIEW = "scenario_view"
SCENARIO_MODE_INCOME_COMPARE = "income_compare"
SCENARIO_MODE_CASHFLOW_COMPARE = "cashflow_compare"
SCENARIO_MODE_PORTFOLIO_COMPARE = "portfolio_compare"

SCENARIO_PLOT_STYLE_FILL = "fill"
SCENARIO_PLOT_STYLE_MONTE_CARLO = "monte_carlo"
SCENARIO_PLOT_STYLE_SUB_CATEGORIES = "sub_categories"
SCENARIO_PLOT_STYLE_PRE_POST_TAX = "pre_post_tax"

SCENARIO_PLOT_STYLE_OPTIONS = [
    ("Fill", SCENARIO_PLOT_STYLE_FILL),
    ("Monte Carlo Risk", SCENARIO_PLOT_STYLE_MONTE_CARLO),
    ("Sub Categories", SCENARIO_PLOT_STYLE_SUB_CATEGORIES),
    ("Tax-Deferred / Taxable Savings", SCENARIO_PLOT_STYLE_PRE_POST_TAX),
]

SCENARIO_REBALANCING_OPTIONS = [
    ("Not Rebalancing", False),
    ("Annual Rebalancing", True),
]

SCENARIO_MODE_OPTIONS = [
    ("Scenario View", SCENARIO_MODE_SCENARIO_VIEW),
    ("Compare Income", SCENARIO_MODE_INCOME_COMPARE),
    ("Compare Cash Flow", SCENARIO_MODE_CASHFLOW_COMPARE),
    ("Compare Portfolio", SCENARIO_MODE_PORTFOLIO_COMPARE),
]

from src.warpsimlab.gui.scenario.gui_scenarioSliders import ScenarioSlidersFrame
from src.warpsimlab.gui.scenario.gui_scenarioPlots import (
    ScenarioPlotManager, PLOT_FAMILY_INCOME, PLOT_FAMILY_CASHFLOW, 
    PLOT_FAMILY_PORTFOLIO, RESULT_SOURCE_BASELINE, RESULT_SOURCE_SCENARIO
)

from src.warpsimlab.gui.gui_utils import set_tk_button_soft_disabled, noop
from src.warpsimlab.gui.scenario.gui_scenarioState import ScenarioSessionState, ScenarioStateManager
from src.warpsimlab.gui.scenario.gui_scenarioResults import ScenarioResultsFrame
from src.warpsimlab.gui.gui_scaling import ScalableClientMixin


class ScenarioController(ScalableClientMixin):

    """
    Controls lifecycle of the Scenario Dashboard (Scenario mode).
    """

    def __init__(self, main_gui):
        self.main_gui = main_gui
        self.session_state = ScenarioSessionState()
        self.plot_manager = ScenarioPlotManager(self.main_gui, self._stop_session)
        self.state_manager = ScenarioStateManager(self.main_gui, self.session_state)
        self.session_active = False
        self.window = None
        self._dashboard_scale_after_id = None
        self._dashboard_reference_width = None
        self._dashboard_reference_height = None

        self._body_font = None
        self._label_frame_font = None

        self.sliders_frame = None              # ScenarioSlidersFrame widget
        self.results_frame = None

        self._pending_job_id = None

        self._deterministic_debounce_ms = 20
        self._monte_carlo_debounce_ms = 200

        self._is_redrawing = False
        self._needs_redraw = False

        self.mode = SCENARIO_MODE_SCENARIO_VIEW
        self.mode_var = None
        self.plot_style = SCENARIO_PLOT_STYLE_FILL
        self.plot_style_var = None
        self.rebalancing_var = None
        self.include_realestate_var = None

        self.mode_label_to_value = {label: value for label, value in SCENARIO_MODE_OPTIONS}
        self.mode_value_to_label = {value: label for label, value in SCENARIO_MODE_OPTIONS}

        self.plot_style_label_to_value = {label: value for label, value in SCENARIO_PLOT_STYLE_OPTIONS}
        self.plot_style_value_to_label = {value: label for label, value in SCENARIO_PLOT_STYLE_OPTIONS}


    def _debug_dashboard_state(self, stage):
        if not getattr(self.main_gui, "scenario_debug", False) or self.window is None:
            return

        window = self.window
        if not window.winfo_exists():
            return

        scale = float(getattr(window, "_warpsimlab_gui_scale", 1.0))
        main_scale = float(getattr(self.main_gui.root, "_warpsimlab_gui_scale", 1.0))
        default_font = tkfont.nametofont("TkDefaultFont")
        print(f"[SCENARIO] {stage}: actual={window.winfo_geometry()}, "
              f"requested={window.winfo_reqwidth()}x{window.winfo_reqheight()}, "
              f"wm={window.wm_geometry()}, "
              f"reference={self._dashboard_reference_width}x{self._dashboard_reference_height}, "
              f"scale={scale:.4f}, main_scale={main_scale:.4f}")
        print(f"[SCENARIO]   TkDefaultFont: size={default_font.cget('size')}, "
              f"linespace={default_font.metrics('linespace')}")

        for name, owner in (("controller", self), ("sliders", self.sliders_frame),
                            ("results", self.results_frame)):
            if owner is None:
                continue

            if owner is not self and not owner.winfo_exists():
                continue

            if owner is not self:
                print(f"[SCENARIO]   {name}: actual={owner.winfo_width()}x{owner.winfo_height()}, "
                      f"requested={owner.winfo_reqwidth()}x{owner.winfo_reqheight()}")

            for font, base_size in getattr(owner, "_scalable_fonts", []):
                expected = max(1, round(abs(base_size) * scale))
                if base_size < 0:
                    expected = -expected

                print(f"[SCENARIO]   {name} font {font}: base={base_size}, "
                      f"actual={font.cget('size')}, expected={expected}, "
                      f"linespace={font.metrics('linespace')}")


    # ----------------------------------------------------------
    # Public entry point from button
    # ----------------------------------------------------------
    def start_or_focus(self):
        if self.session_active and self.window is not None:
            self.window.lift()
            self.window.focus_force()
            return

        self._start_session()


    def _set_results_menu_enabled(self, enabled):
        """
        Enable/disable the top Results menu button while Scenario Explorer is active.
        """
        if not hasattr(self.main_gui, "results_button"):
            return

        show_cmd = getattr(self.main_gui, "_show_results_menu", None)
        if show_cmd is None:
            return

        set_tk_button_soft_disabled(
            self.main_gui.results_button,
            enabled,
            show_cmd,
            noop_command=noop
        )


    # ----------------------------------------------------------
    # Start session
    # ----------------------------------------------------------
    def _start_session(self):
        if self.session_active:
            return

        if not self.main_gui.prepare_gui_action():
            return

        self.session_active = True
        self.main_gui.scenario_debug = False

        # Disable Results menu while Scenario Explorer is active
        self._set_results_menu_enabled(False)

        # Create control window
        self.window = tk.Toplevel(self.main_gui.root)
        self.window.title("Scenario Dashboard")
        self.window.bind("<MouseWheel>", self._on_dashboard_mousewheel, add="+")
        self.window.bind("<Button-4>", self._on_dashboard_mousewheel, add="+")
        self.window.bind("<Button-5>", self._on_dashboard_mousewheel, add="+")

        # If user closes via X
        self.window.protocol(
            "WM_DELETE_WINDOW",
            self._stop_session,
        )

        # Create both Matplotlib plot windows.
        # This method also restores or automatically positions them.
        self._create_persistent_plots()

        self._initialize_dashboard_scaling()

        # Build snapshots + controls UI + run once
        self._rebuild_scenario_from_gui()

        self.plot_manager._layout_restored = self.plot_manager.restore_saved_layout(self.window)

        if not self.plot_manager._layout_restored:
            self.window.after_idle(self._position_windows)

        self.window.after_idle(self._finish_dashboard_scaling)



    def _initialize_dashboard_scaling(self):
        self._dashboard_reference_width = None
        self._dashboard_reference_height = None
        self._dashboard_scale_after_id = None
        self._dashboard_debug_last_measurement = None
        self._dashboard_debug_missing_reference_logged = False

        self.window._warpsimlab_gui_scale = 1.0

        self._body_font = tkfont.nametofont("TkDefaultFont").copy()
        self._label_frame_font = self._body_font.copy()
        self._label_frame_font.configure(weight="bold")

        self._initialize_scaling(self.window)
        self._register_scalable_font(self._body_font)
        self._register_scalable_font(self._label_frame_font)
        self._apply_gui_scale()

        self.window.bind("<Configure>", self._on_dashboard_configure, add="+")
        self._debug_dashboard_state("initialize_dashboard_scaling")


    def _finish_dashboard_scaling(self):
        if self.window is None:
            return

        self._debug_dashboard_state("finish_dashboard_scaling before")
        self.window.update_idletasks()
        if getattr(self.main_gui, "scenario_debug", False):
            for name, widget in (
                ("slider_canvas", self.slider_canvas),
                ("sliders_frame", self.sliders_frame),
                ("results_canvas", self.results_canvas),
                ("results_frame", self.results_frame),
            ):
                print(f"[SCENARIO] {name}: "
                      f"actual={widget.winfo_width()}x{widget.winfo_height()}, "
                      f"requested={widget.winfo_reqwidth()}x{widget.winfo_reqheight()}")

        if sys.platform.startswith("linux"):
            self._dashboard_reference_width, self._dashboard_reference_height = (
                self.plot_manager.get_dashboard_development_size()
            )
        else:
            width = self.window.winfo_width()
            height = self.window.winfo_height()

            if width <= 1 or height <= 1:
                self.window.after(50, self._finish_dashboard_scaling)
                return

            self._dashboard_reference_width = width
            self._dashboard_reference_height = height

        self._debug_dashboard_state("finish_dashboard_scaling captured")

        canvas_width = self.slider_canvas.winfo_width()
        if canvas_width > 1:
            self.slider_canvas.itemconfigure(
                self._slider_canvas_window, width=canvas_width
            )

        self._update_slider_scrollregion()

        canvas_width = self.results_canvas.winfo_width()
        if canvas_width > 1:
            self.results_canvas.itemconfigure(self._results_canvas_window, width=canvas_width)
        self._update_results_scrollregion()

        if sys.platform.startswith("linux"):
            if self._dashboard_scale_after_id is not None:
                self.window.after_cancel(self._dashboard_scale_after_id)
            self._update_dashboard_scale()

        self.window.after_idle(self._ensure_dashboard_canvases_mapped)


    def _ensure_dashboard_canvases_mapped(self):
        if self.window is None or not self.window.winfo_exists():
            return

        if not self.window.winfo_ismapped():
            self.window.after(50, self._ensure_dashboard_canvases_mapped)
            return

        for canvas in (self.slider_canvas, self.results_canvas):
            if not canvas.winfo_ismapped():
                canvas.grid_remove()
                canvas.grid()

        self.window.update_idletasks()


    def _on_dashboard_configure(self, event):
        if event.widget is not self.window:
            return

        if self._dashboard_scale_after_id is not None:
            self.window.after_cancel(self._dashboard_scale_after_id)

        self._dashboard_scale_after_id = self.window.after(50, self._update_dashboard_scale)


    def _update_dashboard_scale(self):
        self._dashboard_scale_after_id = None

        if self.window is None:
            return

        debug = getattr(self.main_gui, "scenario_debug", False)
        if self._dashboard_reference_width is None or self._dashboard_reference_height is None:
            if debug and not self._dashboard_debug_missing_reference_logged:
                print("[SCENARIO] update_dashboard_scale: skipped (reference not captured)")
                self._dashboard_debug_missing_reference_logged = True
            return

        width = self.window.winfo_width()
        height = self.window.winfo_height()

        if width <= 1 or height <= 1:
            return

        scale = min(
            width / self._dashboard_reference_width,
            height / self._dashboard_reference_height,
        )

        old_scale = float(getattr(self.window, "_warpsimlab_gui_scale", 1.0))
        changed = abs(scale - old_scale) >= 0.01

        if debug:
            measurement = (width, height, round(scale, 4), round(old_scale, 4))
            if measurement != self._dashboard_debug_last_measurement:
                print(f"[SCENARIO] update_dashboard_scale: actual={width}x{height}, "
                      f"reference={self._dashboard_reference_width}x{self._dashboard_reference_height}, "
                      f"old={old_scale:.4f}, calculated={scale:.4f}, event={changed}")
                self._dashboard_debug_last_measurement = measurement

        if abs(scale - old_scale) < 0.01:
            return

        self.window._warpsimlab_gui_scale = scale
        self.window.event_generate("<<WARPSimLabScaleChanged>>", when="tail")
        if debug:
            self.window.after_idle(self._debug_dashboard_state, "scale-change event applied")


    def _apply_scaled_styles(self):
        if self.window is None or self._body_font is None:
            return

        style = ttk.Style(self.window)

        style.configure("Scenario.TCombobox", font=self._body_font)
        style.configure("Scenario.TCheckbutton", font=self._body_font)
        style.configure("Scenario.TButton", font=self._body_font)
        style.configure("ScenarioControls.TLabelframe.Label", font=self._label_frame_font)


    # ----------------------------------------------------------
    # Stop session
    # ----------------------------------------------------------
    def _stop_session(self):
        if not self.session_active:
            return

        self.session_active = False

        self._cancel_pending_update()

        self.capture_current_layout()

        self._needs_redraw = False
        self._is_redrawing = False

        # Restore Results/top-bar state through the main GUI policy
        if hasattr(self.main_gui, "_apply_mode_to_top_buttons"):
            self.main_gui._apply_mode_to_top_buttons()
        elif hasattr(self.main_gui, "_apply_mode_to_results_button"):
            self.main_gui._apply_mode_to_results_button()
        else:
            self._set_results_menu_enabled(True)

        if self._dashboard_scale_after_id is not None and self.window is not None:
            self.window.after_cancel(self._dashboard_scale_after_id)
            self._dashboard_scale_after_id = None

        if getattr(self, "_scale_bind_id", None) is not None:
            self._stop_scaling()

        # Close window if exists
        if self.window is not None:
            try:
                self.window.destroy()
            except Exception:
                pass

        self.plot_manager.close_plots()

        self.session_state.baseline_results = None
        self.session_state.scenario_results = None

        self.window = None

    def _create_persistent_plots(self):
        self.plot_manager.create_persistent_plots(self.window)


    def capture_current_layout(self):
        self.plot_manager.capture_current_layout(self.window)


    def _position_windows(self):
        self.plot_manager.position_windows(self.window)


    def _resolve_panels_for_mode(self):
        """
        Return (left_panel, right_panel) for current mode.
        Each panel is a dict:
            { "plot_family": ..., "result_source": ... }
        """

        if self.mode == SCENARIO_MODE_SCENARIO_VIEW:
            return (
                {"plot_family": PLOT_FAMILY_CASHFLOW, "result_source": RESULT_SOURCE_SCENARIO},
                {"plot_family": PLOT_FAMILY_PORTFOLIO, "result_source": RESULT_SOURCE_SCENARIO},
            )

        elif self.mode == SCENARIO_MODE_INCOME_COMPARE:
            return (
                {"plot_family": PLOT_FAMILY_INCOME, "result_source": RESULT_SOURCE_BASELINE},
                {"plot_family": PLOT_FAMILY_INCOME, "result_source": RESULT_SOURCE_SCENARIO},
            )

        elif self.mode == SCENARIO_MODE_CASHFLOW_COMPARE:
            return (
                {"plot_family": PLOT_FAMILY_CASHFLOW, "result_source": RESULT_SOURCE_BASELINE},
                {"plot_family": PLOT_FAMILY_CASHFLOW, "result_source": RESULT_SOURCE_SCENARIO},
            )

        elif self.mode == SCENARIO_MODE_PORTFOLIO_COMPARE:
            return (
                {"plot_family": PLOT_FAMILY_PORTFOLIO, "result_source": RESULT_SOURCE_BASELINE},
                {"plot_family": PLOT_FAMILY_PORTFOLIO, "result_source": RESULT_SOURCE_SCENARIO},
            )

        # fallback safety
        return (
            {"plot_family": PLOT_FAMILY_CASHFLOW, "result_source": RESULT_SOURCE_SCENARIO},
            {"plot_family": PLOT_FAMILY_PORTFOLIO, "result_source": RESULT_SOURCE_SCENARIO},
        )


    def resync(self):
        """Reset an active scenario using the current main GUI inputs."""
        window = self.window
        if not self.session_active or window is None:
            return

        if not self.main_gui.prepare_gui_action():
            return

        # A validation dialog can process other window events.
        if not self.session_active or self.window is not window:
            return

        self._rebuild_scenario_from_gui()


    def _rebuild_scenario_from_gui(self):
        """Rebuild snapshots, controls and results after input validation."""
        refresh_mac = sys.platform == "darwin" and self._dashboard_reference_width is not None

        self._cancel_pending_update()
        self._needs_redraw = False

        self.mode = SCENARIO_MODE_SCENARIO_VIEW
        self.plot_style = SCENARIO_PLOT_STYLE_FILL

        self._build_snapshots_from_truth()
        self._build_controls_ui()

        # Synchronize initialized slider values back into scenario snapshots.
        self._apply_slider_values_to_snapshots()

        # Freeze the fully initialized scenario state as the session baseline.
        self.state_manager.capture_baseline_from_scenario()

        self._compute_baseline_results()
        self.run_and_redraw()

        if refresh_mac:
            self.window.after_idle(self._refresh_dashboard_exposure)


    def _refresh_dashboard_exposure(self):
        if self.window is None or not self.window.winfo_exists():
            return

        for canvas in (self.slider_canvas, self.results_canvas):
            if not canvas.winfo_exists():
                continue

            canvas.event_generate(
                "<Expose>", when="tail", x=0, y=0,
                width=canvas.winfo_width(), height=canvas.winfo_height(), count=0
            )


    def run_and_redraw(self):
        if not self.session_active:
            return

        # Prevent re-entrancy / overlapping redraws
        if self._is_redrawing:
            self._needs_redraw = True
            return

        self._is_redrawing = True

        try:
            # Cannot draw until plots exist
            if not self.plot_manager.has_plots():
                return

            self._apply_slider_values_to_snapshots()
            self._run_scenario_simulation()
        finally:
            self._is_redrawing = False
            if self._needs_redraw:
                self._needs_redraw = False
                self.schedule_update()
    # ----------------------------------------------------------
    # Debounced live updates
    # ----------------------------------------------------------
    def _cancel_pending_update(self):
        """
        Cancel any scheduled debounced run_and_redraw callback.
        Safe to call multiple times.
        """
        if self._pending_job_id is None:
            return

        try:
            if self.window is not None:
                self.window.after_cancel(self._pending_job_id)
        except Exception:
            pass
        finally:
            self._pending_job_id = None


    def schedule_update(self):
        """
        Debounce simulation updates using a plot-style-dependent delay.
        Additional changes restart the timer.
        """
        if not self.session_active or self.window is None:
            return

        # If we're already running a redraw, don't queue another immediate job.
        # Just record that we need one more run after the current one finishes.
        if self._is_redrawing:
            self._needs_redraw = True
            return

        # Cancel prior job if any
        self._cancel_pending_update()

        def _run():
            # job is now executing; clear id first
            self._pending_job_id = None
            self.run_and_redraw()

        if self.plot_style == SCENARIO_PLOT_STYLE_MONTE_CARLO:
            delay_ms = self._monte_carlo_debounce_ms
        else:
            delay_ms = self._deterministic_debounce_ms

        try:
            self._pending_job_id = self.window.after(delay_ms, _run)
        except Exception:
            self._pending_job_id = None


    def _wire_live_update_traces(self):
        """
        Attach Tk variable traces so any slider/checkbox change schedules
        a debounced run_and_redraw().
        """
        if self.sliders_frame is None:
            return

        # Any change to these variables should schedule an update.
        
        vars_to_trace = [
            self.sliders_frame.tmp_ret_age_h,
            self.sliders_frame.tmp_ss_age_h,
            self.sliders_frame.inflation_value,
            self.sliders_frame.fund_expense_value,
            self.sliders_frame.stocks_percent,
            self.sliders_frame.bonds_percent,
            self.sliders_frame.cash_percent,          # changes when stocks/bonds adjust cash
            self.sliders_frame.enable_annotations,    # checkbox affects plots
            self.sliders_frame.calculate_real_dollars, 
            self.sliders_frame.dynamic_value,
        ]

        # Wife retirement age is optional
        if getattr(self.sliders_frame, "tmp_ret_age_w", None) is not None:
            vars_to_trace.append(self.sliders_frame.tmp_ret_age_w)
        if getattr(self.sliders_frame, "tmp_ss_age_w", None) is not None:
            vars_to_trace.append(self.sliders_frame.tmp_ss_age_w)

        for v in vars_to_trace:
            if v is None:
                continue
            try:
                v.trace_add("write", lambda *args: self.schedule_update())
            except Exception:
                pass


    def _on_mode_dropdown_selected(self, event=None):
        self._on_mode_changed()
        self.mode_dropdown.selection_clear()
        self.window.focus_set()


    def _update_include_realestate_visibility(self):
        if self.plot_style == SCENARIO_PLOT_STYLE_MONTE_CARLO:
            self.include_realestate_cb.configure(state="disabled")
        else:
            self.include_realestate_cb.configure(state="normal")


    def _on_plot_style_dropdown_selected(self, event=None):
        if self.plot_style_var is None:
            return

        selected_label = self.plot_style_var.get()
        selected_plot_style = self.plot_style_label_to_value.get(selected_label)
        if selected_plot_style is None:
            return

        self.plot_style = selected_plot_style
        self._update_include_realestate_visibility()
        self.plot_style_dropdown.selection_clear()
        self.window.focus_set()

        self._recompute_baseline_and_scenario()


    def _recompute_baseline_and_scenario(self):
        """
        Plot style and real estate inclusion must apply equally to the
        baseline and scenario so their results remain comparable.
        """
        if self.session_active:
            self._cancel_pending_update()
            self._needs_redraw = False
            self._compute_baseline_results()
            self.run_and_redraw()


    def _on_rebalancing_dropdown_selected(self, event=None):
        if self.rebalancing_var is None:
            return

        selected_label = self.rebalancing_var.get()
        selected_value = None

        for label, value in SCENARIO_REBALANCING_OPTIONS:
            if label == selected_label:
                selected_value = value
                break

        if selected_value is None:
            return

        self.session_state.retirement_snapshots.rebalance_every_year = selected_value
        self.rebalancing_dropdown.selection_clear()
        self.window.focus_set()

        if self.session_active:
            self._cancel_pending_update()
            self._needs_redraw = False
            self.run_and_redraw()


    def _on_mode_changed(self, *_args):
        if self.mode_var is None:
            return

        selected_label = self.mode_var.get()
        selected_mode = self.mode_label_to_value.get(selected_label)

        if selected_mode is None:
            return

        self.mode = selected_mode

        if self.session_active:
            self._cancel_pending_update()
            self._needs_redraw = False
            self._render_panels()


    def _build_snapshots_from_truth(self):
        self.state_manager.build_snapshots_from_truth()

    def _build_controls_ui(self):
        # Clear existing UI (if resync)
        for widget in self.window.winfo_children():
            widget.destroy()

        controls = self.main_gui.simulation_controls
        show_wife = bool(controls.get("second_person_enabled", False))

        # ---- Main 2-column layout ----
        self.window.rowconfigure(0, weight=1)
        self.window.columnconfigure(0, weight=1)

        main = ttk.Frame(self.window)
        main.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)

        main.rowconfigure(0, weight=1)
        main.columnconfigure(0, weight=3)
        main.columnconfigure(1, weight=2, minsize=360)

        # ---- Sliders (left) ----
        slider_panel = ttk.Frame(main)
        slider_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        slider_panel.columnconfigure(0, weight=1)
        slider_panel.rowconfigure(0, weight=1)

        self.slider_canvas = tk.Canvas(
            slider_panel, width=1, height=1, borderwidth=0, highlightthickness=0,
            background=self.window.cget("background")
        )
        self.slider_canvas.grid(row=0, column=0, sticky="nsew")

        self.slider_scrollbar = ttk.Scrollbar(
            slider_panel, orient="vertical", command=self.slider_canvas.yview
        )
        self.slider_scrollbar.grid(row=0, column=1, sticky="ns")
        self.slider_canvas.configure(yscrollcommand=self.slider_scrollbar.set)

        self.sliders_frame = ScenarioSlidersFrame(
            self.slider_canvas,
            main_gui=self.main_gui,
            persons=self.session_state.person_snapshots,
            portfolio=self.session_state.portfolio_snapshots,
            retirement_snapshots=self.session_state.retirement_snapshots,
            show_enable_overrides_checkbox=False,      # Scenario: no checkbox
            show_wife=show_wife                        # hide wife when not enabled
        )
        self._slider_canvas_window = self.slider_canvas.create_window(
            (0, 0), window=self.sliders_frame, anchor="nw"
        )
        self.sliders_frame.bind("<Configure>", self._update_slider_scrollregion, add="+")
        self.slider_canvas.bind("<Configure>", self._on_slider_canvas_configure, add="+")

        self._wire_live_update_traces()

        # ---- Scenario controls (left, below assumptions) ----
        controls_frame = ttk.LabelFrame(
            main, text="Scenario Controls", padding=8, style="ScenarioControls.TLabelframe"
        )

        controls_frame.grid(row=1, column=0, sticky="ew", padx=(0, 12), pady=(10, 0))
        controls_frame.columnconfigure(0, weight=1)

        current_mode_label = self.mode_value_to_label.get(
            self.mode, self.mode_value_to_label[SCENARIO_MODE_SCENARIO_VIEW]
        )
        self.mode_var = tk.StringVar(value=current_mode_label)

        style = ttk.Style(self.window)
        combo_foreground = style.lookup("TLabel", "foreground")
        combo_background = style.lookup("TCombobox", "fieldbackground")

        style.configure("Scenario.TCombobox", foreground=combo_foreground, fieldbackground=combo_background,
                        font=self._body_font)
        style.map("Scenario.TCombobox", foreground=[("readonly", combo_foreground)],
                  fieldbackground=[("readonly", combo_background)])

        self.mode_dropdown = ttk.Combobox(
            controls_frame, textvariable=self.mode_var,
            values=[label for label, _value in SCENARIO_MODE_OPTIONS],
            state="readonly", width=20, font=self._body_font, style="Scenario.TCombobox"
        )
        self.mode_dropdown.grid(row=1, column=0, sticky="w", pady=(2, 6))
        self.mode_dropdown.bind("<<ComboboxSelected>>", self._on_mode_dropdown_selected)

        current_plot_style_label = self.plot_style_value_to_label.get(
            self.plot_style, self.plot_style_value_to_label[SCENARIO_PLOT_STYLE_FILL]
        )
        self.plot_style_var = tk.StringVar(value=current_plot_style_label)

        ttk.Label(controls_frame, text="Plot Style", font=self._body_font).grid(
            row=2, column=0, sticky="w", pady=(2, 0)
        )

        self.plot_style_dropdown = ttk.Combobox(
            controls_frame, textvariable=self.plot_style_var,
            values=[label for label, _value in SCENARIO_PLOT_STYLE_OPTIONS],
            state="readonly", width=20, font=self._body_font, style="Scenario.TCombobox"
        )
        self.plot_style_dropdown.grid(row=3, column=0, sticky="w", pady=(2, 6))
        self.plot_style_dropdown.bind("<<ComboboxSelected>>", self._on_plot_style_dropdown_selected)

        ttk.Label(controls_frame, text="Rebalancing", font=self._body_font).grid(
            row=4, column=0, sticky="w", pady=(2, 0)
        )

        current_rebalancing = bool(self.session_state.retirement_snapshots.rebalance_every_year)
        current_rebalancing_label = next(
            label for label, value in SCENARIO_REBALANCING_OPTIONS if value == current_rebalancing
        )
        self.rebalancing_var = tk.StringVar(value=current_rebalancing_label)

        self.rebalancing_dropdown = ttk.Combobox(
            controls_frame, textvariable=self.rebalancing_var,
            values=[label for label, _value in SCENARIO_REBALANCING_OPTIONS],
            state="readonly", width=20, font=self._body_font, style="Scenario.TCombobox"
        )
        self.rebalancing_dropdown.grid(row=5, column=0, sticky="w", pady=(2, 6))
        self.rebalancing_dropdown.bind("<<ComboboxSelected>>", self._on_rebalancing_dropdown_selected)

        self.include_realestate_var = tk.BooleanVar(value=bool(controls.get("include_realestate", False)))
        self.include_realestate_cb = ttk.Checkbutton(
            controls_frame, text="Include Real Estate", variable=self.include_realestate_var,
            command=self._recompute_baseline_and_scenario, style="Scenario.TCheckbutton"
        )
        self.include_realestate_cb.grid(row=6, column=0, sticky="w")
        self._update_include_realestate_visibility()

        self.adjust_infl_delta_cb = ttk.Checkbutton(
            controls_frame, text="Real Returns (Inflation Adjusted)",
            variable=self.sliders_frame.calculate_real_dollars, style="Scenario.TCheckbutton"
        )
        self.adjust_infl_delta_cb.grid(row=7, column=0, sticky="w")

        button_frame = ttk.Frame(controls_frame)
        button_frame.grid(row=8, column=0, sticky="w", pady=(8, 0))

        ttk.Button(button_frame, text="Restore Layout", width=20, command=self._position_windows,
                   style="Scenario.TButton").grid(row=0, column=0, sticky="w", pady=(0, 4))
        ttk.Button(button_frame, text="Reset Scenario", width=20, command=self.resync,
                   style="Scenario.TButton").grid(row=1, column=0, sticky="w", pady=(0, 4))
        ttk.Button(button_frame, text="Close Explorer", width=20, command=self._stop_session,
                   style="Scenario.TButton").grid(row=2, column=0, sticky="w")

        # ---- Results (right) ----
        results_panel = ttk.Frame(main)
        results_panel.grid(row=0, column=1, rowspan=2, sticky="nsew")
        results_panel.rowconfigure(0, weight=1)
        results_panel.columnconfigure(0, weight=1)

        self.results_canvas = tk.Canvas(
            results_panel, width=1, height=1, borderwidth=0, highlightthickness=0,
            background=self.window.cget("background")
        )
        self.results_canvas.grid(row=0, column=0, sticky="nsew")

        self.results_scrollbar = ttk.Scrollbar(
            results_panel, orient="vertical", command=self.results_canvas.yview
        )
        self.results_scrollbar.grid(row=0, column=1, sticky="ns")
        self.results_canvas.configure(yscrollcommand=self.results_scrollbar.set)

        self.results_frame = ScenarioResultsFrame(self.results_canvas)
        self._results_canvas_window = self.results_canvas.create_window(
            (0, 0), window=self.results_frame, anchor="nw"
        )
        self.results_frame.bind("<Configure>", self._update_results_scrollregion, add="+")
        self.results_canvas.bind("<Configure>", self._on_results_canvas_configure, add="+")

        if getattr(self.main_gui, "scenario_debug", False):
            self._debug_dashboard_state("build_controls_ui complete")
            self.window.after_idle(self._debug_dashboard_state, "build_controls_ui idle")

    def _on_slider_canvas_configure(self, event):
        self.slider_canvas.itemconfigure(self._slider_canvas_window, width=event.width)
        self._update_slider_scrollregion()



    def _update_slider_scrollregion(self, event=None):
        self.slider_canvas.configure(scrollregion=self.slider_canvas.bbox("all"))

        if self.sliders_frame.winfo_reqheight() > self.slider_canvas.winfo_height():
            self.slider_scrollbar.grid()
        else:
            # Removing the scrollbar before its canvas is mapped can
            # interfere with canvas layout during dashboard reconstruction.
            # Wait until the canvas is mapped before changing the grid.
            if self.slider_canvas.winfo_ismapped():
                self.slider_scrollbar.grid_remove()
            self.slider_canvas.yview_moveto(0)



    def _on_results_canvas_configure(self, event):
        self.results_canvas.itemconfigure(self._results_canvas_window, width=event.width)
        self._update_results_scrollregion()


    def _update_results_scrollregion(self, event=None):
        self.results_canvas.configure(scrollregion=self.results_canvas.bbox("all"))

        if self.results_frame.winfo_reqheight() > self.results_canvas.winfo_height():
            self.results_scrollbar.grid()
        else:
            # On Windows, removing the scrollbar before the Results canvas
            # is mapped can prevent the canvas from appearing after Reset Scenario.
            # The canvas remains grid-managed but unmapped until the window is
            # manually resized or grid() is called again.
            #
            # Only remove the scrollbar once the canvas is mapped. This avoids
            # changing the grid layout during initial widget construction.
            if self.results_canvas.winfo_ismapped():
                self.results_scrollbar.grid_remove()
            self.results_canvas.yview_moveto(0)


    def _on_dashboard_mousewheel(self, event):
        for canvas in (self.slider_canvas, self.results_canvas):
            x = event.x_root - canvas.winfo_rootx()
            y = event.y_root - canvas.winfo_rooty()

            if x < 0 or x >= canvas.winfo_width() or y < 0 or y >= canvas.winfo_height():
                continue

            if getattr(event, "num", None) == 4:
                direction = -1
            elif getattr(event, "num", None) == 5:
                direction = 1
            elif getattr(event, "delta", 0) > 0:
                direction = -1
            elif getattr(event, "delta", 0) < 0:
                direction = 1
            else:
                return

            canvas.yview_scroll(direction, "units")
            return "break"


    def _apply_slider_values_to_snapshots(self):
        if self.sliders_frame is None:
            return

        values = self.sliders_frame.get_values()
        self.state_manager.apply_control_values(values)


    def _compute_baseline_results(self):
        include_realestate = self.include_realestate_var.get()
        self.state_manager.compute_baseline_results(include_realestate, self.plot_style)


    def _compute_scenario_results(self):
        include_realestate = self.include_realestate_var.get()
        return self.state_manager.compute_scenario_results(include_realestate, self.plot_style)


    def _render_panels(self):
        """
        Render both panels according to the current mode.
        """
        left_panel, right_panel = self._resolve_panels_for_mode()
        sync_axes = self.mode in (
            SCENARIO_MODE_INCOME_COMPARE, SCENARIO_MODE_CASHFLOW_COMPARE, SCENARIO_MODE_PORTFOLIO_COMPARE
        )

        annotations_enabled = False
        if self.sliders_frame is not None:
            annotations_enabled = bool(self.sliders_frame.enable_annotations.get())

        self.plot_manager.render_panels(
            left_panel, right_panel, self.session_state.baseline_results, self.session_state.scenario_results,
            self.mode, annotations_enabled, sync_axes=sync_axes
        )


    def _run_scenario_simulation(self):
        self._compute_scenario_results()
        if self.results_frame is not None:
            self.results_frame.update_results(self.state_manager.build_results_view_model())
            self.window.after_idle(self._update_results_scrollregion)
        self._render_panels()

