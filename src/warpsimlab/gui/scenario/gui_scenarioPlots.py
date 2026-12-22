# gui_scenarioPlots.py

from dataclasses import replace
import tkinter as tk
import matplotlib.pyplot as plt

from src.warpsimlab.plots.plotYearlyIncome import draw_yearly_income
from src.warpsimlab.plots.plotPortfolioProjection import draw_portfolio_projection
from src.warpsimlab.gui.gui_settings import SCENARIO_LAYOUT_REMEMBER, geometry_is_visible, save_display_settings
from src.warpsimlab.gui.gui_settings import MAIN_WINDOW_REFERENCE_WIDTH, MAIN_WINDOW_REFERENCE_HEIGHT


PLOT_FAMILY_INCOME = "income"
PLOT_FAMILY_CASHFLOW = "cashflow"
PLOT_FAMILY_PORTFOLIO = "portfolio"

RESULT_SOURCE_BASELINE = "baseline"
RESULT_SOURCE_SCENARIO = "scenario"

SCENARIO_DEVELOPMENT_SCREEN_WIDTH = 1707
SCENARIO_DEVELOPMENT_SCREEN_HEIGHT = 1067
SCENARIO_BASE_GAP = 20
SCENARIO_DASHBOARD_WIDTH_FRACTION = 0.43

class ScenarioPlotManager:
    """
    Owns Scenario Explorer Matplotlib figure creation and plot-window layout.
    """

    def __init__(self, main_gui, close_callback):
        self.main_gui = main_gui
        self.close_callback = close_callback
        self.income_fig = None
        self.income_ax = None
        self.portfolio_fig = None
        self.portfolio_ax = None
        self._layout_restored = False
        self._debug_position_calls = 0


    def create_persistent_plots(self, dashboard_window):
        """
        Create the two persistent Scenario Explorer Matplotlib figures.
        """
        self.income_fig, self.income_ax = plt.subplots(figsize=(8, 3))
        self.income_fig.canvas.manager.set_window_title("Scenario Explorer")

        self.portfolio_fig, self.portfolio_ax = plt.subplots(figsize=(8, 3))
        self.portfolio_fig.canvas.manager.set_window_title("Scenario Explorer")

        self.income_fig.canvas.mpl_connect("close_event", lambda event: self.close_callback())
        self.portfolio_fig.canvas.mpl_connect("close_event", lambda event: self.close_callback())

        try:
            plt.show(block=False)
        except Exception:
            pass

        self._layout_restored = False

        if getattr(self.main_gui, "scenario_debug", False):
            print(f"[SCENARIO] create_persistent_plots: layout_restored={self._layout_restored}")
        #if not self._layout_restored:
        #    self.position_windows(dashboard_window)


    def has_plots(self):
        return self.income_ax is not None and self.portfolio_ax is not None


    def close_plots(self):
        for fig in [self.income_fig, self.portfolio_fig]:
            if fig is not None:
                try:
                    plt.close(fig)
                except Exception:
                    pass

        self.income_fig = None
        self.income_ax = None
        self.portfolio_fig = None
        self.portfolio_ax = None


    def get_plot_window(self, figure):
        """
        Return the native Tk window owned by a Matplotlib figure.
        """
        if figure is None:
            return None

        canvas = getattr(figure, "canvas", None)
        manager = getattr(canvas, "manager", None)

        if manager is None:
            return None

        return getattr(manager, "window", None)


    def capture_current_layout(self, dashboard_window):
        """
        Save the three Scenario Explorer window geometries when enabled.
        """
        scenario_settings = self.main_gui.display_settings["scenario_explorer"]

        if scenario_settings.get("layout_mode") != SCENARIO_LAYOUT_REMEMBER:
            return

        income_window = self.get_plot_window(self.income_fig)
        portfolio_window = self.get_plot_window(self.portfolio_fig)

        if income_window is None or portfolio_window is None or dashboard_window is None:
            return

        try:
            income_window.update_idletasks()
            portfolio_window.update_idletasks()
            dashboard_window.update_idletasks()

            scenario_settings["layout"] = {
                "income_plot": income_window.winfo_geometry(),
                "portfolio_plot": portfolio_window.winfo_geometry(),
                "dashboard": dashboard_window.winfo_geometry(),
            }
        except tk.TclError:
            return

        save_display_settings(self.main_gui.display_settings)


    def restore_saved_layout(self, dashboard_window):
        """
        Restore the three saved Scenario Explorer geometries.

        Returns True only when all three saved windows are valid and visible.
        """
        scenario_settings = self.main_gui.display_settings["scenario_explorer"]

        if scenario_settings.get("layout_mode") != SCENARIO_LAYOUT_REMEMBER:
            return False

        layout = scenario_settings.get("layout")
        if not isinstance(layout, dict):
            return False

        income_geometry = layout.get("income_plot")
        portfolio_geometry = layout.get("portfolio_plot")
        dashboard_geometry = layout.get("dashboard")

        screen_width = self.main_gui.root.winfo_screenwidth()
        screen_height = self.main_gui.root.winfo_screenheight()
        geometries = (income_geometry, portfolio_geometry, dashboard_geometry)

        if not all(geometry_is_visible(geometry, screen_width, screen_height) for geometry in geometries):
            scenario_settings["layout"] = None
            save_display_settings(self.main_gui.display_settings)
            return False

        income_window = self.get_plot_window(self.income_fig)
        portfolio_window = self.get_plot_window(self.portfolio_fig)

        if income_window is None or portfolio_window is None or dashboard_window is None:
            return False

        try:
            income_window.geometry(income_geometry)
            portfolio_window.geometry(portfolio_geometry)
            dashboard_window.geometry(dashboard_geometry)
        except tk.TclError:
            return False

        return True


    def _debug_positioned_geometry(self, dashboard_window, call_number):
        if not getattr(self.main_gui, "scenario_debug", False) or not dashboard_window.winfo_exists():
            return

        print(f"[SCENARIO] position_windows #{call_number} idle: "
              f"actual={dashboard_window.winfo_geometry()}, "
              f"requested={dashboard_window.winfo_reqwidth()}x{dashboard_window.winfo_reqheight()}, "
              f"wm={dashboard_window.wm_geometry()}")


    @staticmethod
    def get_dashboard_development_size():
        """Return the Dashboard size at the original development resolution."""
        gap = max(10, SCENARIO_BASE_GAP)
        usable_width = SCENARIO_DEVELOPMENT_SCREEN_WIDTH - gap * 3
        usable_height = SCENARIO_DEVELOPMENT_SCREEN_HEIGHT - gap * 3
        return int(usable_width * SCENARIO_DASHBOARD_WIDTH_FRACTION), usable_height + gap


    def position_windows(self, dashboard_window):
        """
        Position the Scenario Dashboard on the left, with Cash Flow above Portfolio on the right.
        """

        try:
            root = self.main_gui.root
            root.update_idletasks()

            main_width = root.winfo_width()
            main_height = root.winfo_height()
            root_center_x = root.winfo_rootx() + main_width // 2
            root_center_y = root.winfo_rooty() + main_height // 2
            work_left, work_top, work_right, work_bottom = self.main_gui._get_monitor_work_area(root_center_x, root_center_y)

            development_screen_width = SCENARIO_DEVELOPMENT_SCREEN_WIDTH
            development_screen_height = SCENARIO_DEVELOPMENT_SCREEN_HEIGHT

            # Match the main window scale while keeping all three windows on the monitor.
            scale = min(
                main_width / MAIN_WINDOW_REFERENCE_WIDTH,
                main_height / MAIN_WINDOW_REFERENCE_HEIGHT,
                (work_right - work_left) / development_screen_width,
                (work_bottom - work_top) / development_screen_height,
            )

            screen_width = int(development_screen_width * scale)
            screen_height = int(development_screen_height * scale)

            layout_left = max(work_left, min(root_center_x - screen_width // 2, work_right - screen_width))
            layout_top = max(work_top, min(root_center_y - screen_height // 2, work_bottom - screen_height))

            gap = max(10, int(SCENARIO_BASE_GAP * scale))
            usable_width = screen_width - gap * 3
            usable_height = screen_height - gap * 3

            dashboard_width = int(usable_width * SCENARIO_DASHBOARD_WIDTH_FRACTION)
            if dashboard_window is not None:
                dashboard_window.update_idletasks()
                dashboard_width = max(dashboard_width, dashboard_window.winfo_reqwidth())

            plot_width = usable_width - dashboard_width

            window_chrome = 0
            if screen_height < development_screen_height:
                window_chrome = 36

            plot_height = (usable_height - 2 * window_chrome) // 2
            dashboard_height = usable_height + gap

            dashboard_x = layout_left + gap
            plot_x = dashboard_x + dashboard_width + gap
            top_y = layout_top + gap
            portfolio_y = top_y + plot_height + gap + window_chrome

            debug = getattr(self.main_gui, "scenario_debug", False)
            if debug:
                self._debug_position_calls += 1
                call_number = self._debug_position_calls
                before = "None"
                requested = "None"
                if dashboard_window is not None:
                    before = dashboard_window.winfo_geometry()
                    requested = f"{dashboard_window.winfo_reqwidth()}x{dashboard_window.winfo_reqheight()}"

                print(f"[SCENARIO] position_windows #{call_number}: "
                      f"work_area=({work_left},{work_top},{work_right},{work_bottom}), "
                      f"screen={screen_width}x{screen_height}, "
                      f"reference={development_screen_width}x{development_screen_height}, "
                      f"screen_scale={scale:.4f}, dashboard_target={dashboard_width}x{dashboard_height}, "
                      f"before={before}, requested={requested}")

            if dashboard_window is not None:
                dashboard_window.geometry(f"{dashboard_width}x{dashboard_height}+{dashboard_x}+{top_y}")
                if debug:
                    print(f"[SCENARIO] position_windows #{call_number} issued: "
                          f"actual={dashboard_window.winfo_geometry()}, wm={dashboard_window.wm_geometry()}")
                    dashboard_window.after_idle(self._debug_positioned_geometry, dashboard_window, call_number)

            self.income_fig.canvas.manager.window.geometry(f"{plot_width}x{plot_height}+{plot_x}+{top_y}")
            self.portfolio_fig.canvas.manager.window.geometry(f"{plot_width}x{plot_height}+{plot_x}+{portfolio_y}")

        except Exception:
            pass


    def panel_role_label(self, panel, mode):
        """
        Human-readable label for the current panel.
        """
        if panel["result_source"] == RESULT_SOURCE_BASELINE:
            return "Original"

        if panel["result_source"] == RESULT_SOURCE_SCENARIO:
            if mode != "scenario_view":
                return "Changed"
            return "Scenario"

        return "Scenario"


    def panel_window_title(self, panel, mode):
        """
        Human-readable figure window title for the current panel.
        """
        role = self.panel_role_label(panel, mode)

        if panel["plot_family"] == PLOT_FAMILY_INCOME:
            family = "Income"
        elif panel["plot_family"] == PLOT_FAMILY_CASHFLOW:
            family = "Cash Flow"
        else:
            family = "Portfolio"

        return f"{role} {family}"


    def apply_panel_window_title(self, fig, panel, mode):
        try:
            manager = getattr(fig.canvas, "manager", None)
            if manager is not None:
                manager.set_window_title(self.panel_window_title(panel, mode))
        except Exception:
            pass


    def display_sim_config(self, result, panel, annotations_enabled):
        """
        Return a display-only sim_config copy for plot rendering tweaks.
        """
        sim_config = result["sim_config"]
        sim_config = replace(sim_config, use_snapshot_annotations=bool(annotations_enabled), scenario_explorer_annotations=[])

        if panel["plot_family"] == PLOT_FAMILY_INCOME:
            sim_config = replace(sim_config, sim_type="income_sim")
        elif panel["plot_family"] == PLOT_FAMILY_CASHFLOW:
            sim_config = replace(sim_config, sim_type="cashflow_sim")

        return sim_config


    def sync_compare_axes(self, left_panel, right_panel):
        """
        In compare modes, keep x/y scales identical across both windows.
        """
        if left_panel["plot_family"] != right_panel["plot_family"]:
            return

        left_xlim = self.income_ax.get_xlim()
        right_xlim = self.portfolio_ax.get_xlim()
        left_ylim = self.income_ax.get_ylim()
        right_ylim = self.portfolio_ax.get_ylim()

        shared_xlim = (min(left_xlim[0], right_xlim[0]), max(left_xlim[1], right_xlim[1]))
        shared_ylim = (min(left_ylim[0], right_ylim[0]), max(left_ylim[1], right_ylim[1]))

        self.income_ax.set_xlim(shared_xlim)
        self.portfolio_ax.set_xlim(shared_xlim)
        self.income_ax.set_ylim(shared_ylim)
        self.portfolio_ax.set_ylim(shared_ylim)

        self.income_fig.canvas.draw_idle()
        self.portfolio_fig.canvas.draw_idle()


    def draw_panel(self, ax, fig, panel, baseline_results, scenario_results, mode, annotations_enabled):
        """
        Draw a panel based on plot family and result source.
        """
        if panel["result_source"] == RESULT_SOURCE_BASELINE:
            result = baseline_results
        else:
            result = scenario_results

        if result is None:
            return

        p = result["p"]
        sim_config = self.display_sim_config(result, panel, annotations_enabled)
        husband = result["husband"]
        wife = result["wife"]

        flow_years = p["years"]

        if p["summary_results"].get("terminal_year", -1) >= 0 and flow_years > 0:
            flow_years -= 1

        flow_end = flow_years + 1

        ax.clear()

        if panel["plot_family"] == PLOT_FAMILY_INCOME:
            breakdown = {
                key: values[:flow_end]
                for key, values in p["breakdown_by_class"].items()
            }
            income_keys = ["work", "pension", "annuity", "ss", "special_income"]
            income_total = sum(breakdown[key] for key in income_keys)

            draw_yearly_income(ax, flow_years, p["net_profit"][:flow_end], income_total,
                               breakdown, p["taxes"][:flow_end], p["expense_amt"][:flow_end],
                               husband, wife, sim_config, show_subtitle=False)

        elif panel["plot_family"] == PLOT_FAMILY_CASHFLOW:
            breakdown = {
                key: values[:flow_end]
                for key, values in p["breakdown_by_class"].items()
            }

            income_keys = ["work", "pension", "annuity", "ss", "special_income"]
            breakdown["income"] = sum(breakdown[key] for key in income_keys)

            cashflow_keys = [
                "income", "rmd", "withdrawal", "cash_interest", "bond_interest", "qualified_equity_distributions",
            ]
            cashflow_total = sum(breakdown[key] for key in cashflow_keys)

            draw_yearly_income(ax, flow_years, p["net_profit"][:flow_end], cashflow_total,
                               breakdown, p["taxes"][:flow_end], p["expense_amt"][:flow_end],
                               husband, wife, sim_config, show_subtitle=False)

        elif panel["plot_family"] == PLOT_FAMILY_PORTFOLIO:
            draw_portfolio_projection(ax, p["years_list"], p["portfolio_plot_data"], sim_config=sim_config,
                                      annotate_plots=sim_config.annotate_plots, husband=husband, wife=wife)

        role = self.panel_role_label(panel, mode)
        current_title = ax.get_title()
        if current_title:
            ax.set_title(f"{role} {current_title}")
        else:
            ax.set_title(role)

        # Accommodate the smaller, resizable Scenario Explorer panels.
        fig.tight_layout()

        self.apply_panel_window_title(fig, panel, mode)
        fig.canvas.draw_idle()


    def render_panels(
        self, left_panel, right_panel, baseline_results, scenario_results, mode, annotations_enabled, sync_axes=False
    ):
        """
        Render both Scenario Explorer panels.
        """
        self.draw_panel(
            self.income_ax, self.income_fig, left_panel, baseline_results, scenario_results, mode, annotations_enabled
        )
        self.draw_panel(
            self.portfolio_ax, self.portfolio_fig, right_panel, baseline_results, scenario_results, mode,
            annotations_enabled
        )

        if sync_axes:
            self.sync_compare_axes(left_panel, right_panel)
