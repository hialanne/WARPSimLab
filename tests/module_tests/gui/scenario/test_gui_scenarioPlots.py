import copy

from tests.architectural_helpers import assert_tree_equal, make_execution_case, make_simulation

from types import SimpleNamespace

import numpy as np
import pytest

from src.warpsimlab.gui.scenario import gui_scenarioPlots as mod
from src.warpsimlab.sim.simulation import run_pipeline
from tests.plot_layout_helpers import text_layout_problems


class DummyCanvas:
    def __init__(self):
        self.draw_idle_count = 0
        self.window_title = None
        self.manager = SimpleNamespace(set_window_title=self._set_window_title)

    def _set_window_title(self, title):
        self.window_title = title

    def draw_idle(self):
        self.draw_idle_count += 1


class DummyFigure:
    def __init__(self):
        self.canvas = DummyCanvas()
        self.tight_layout_count = 0

    def tight_layout(self):
        # The layout must be complete before the window is titled and redrawn.
        assert self.canvas.window_title is None and self.canvas.draw_idle_count == 0
        self.tight_layout_count += 1


class DummyAxis:
    def __init__(self, xlim=(0, 1), ylim=(0, 1), title=""):
        self._xlim = xlim
        self._ylim = ylim
        self._title = title
        self.clear_count = 0

    def get_xlim(self):
        return self._xlim

    def get_ylim(self):
        return self._ylim

    def set_xlim(self, value):
        self._xlim = value

    def set_ylim(self, value):
        self._ylim = value

    def clear(self):
        self.clear_count += 1

    def get_title(self):
        return self._title

    def set_title(self, title):
        self._title = title


def _make_main_gui():
    return SimpleNamespace(
        display_settings={"scenario_explorer": {"layout_mode": None, "layout": None}},
        root=SimpleNamespace(),
    )


def _make_manager():
    return mod.ScenarioPlotManager(_make_main_gui(), lambda: None)


def _make_result():
    result = {
        "p": {
            "years": 1,
            "years_list": [2026, 2027],
            "net_profit": np.array([1, 2]),
            "taxes": np.array([3, 4]),
            "expense_amt": np.array([5, 6]),
            "portfolio_plot_data": {"total": [100, 110]},
            "summary_results": {
                "terminal_year": -1,
                "wages": np.array([1, 1]),
                "employee_401k_contributions": np.array([20, 20]),
                "hsa_employee_contributions": np.array([30, 30]),
                "pensions": np.array([2, 2]),
                "annuities": np.array([3, 3]),
                "social_security": np.array([4, 4]),
                "special_income": np.array([5, 5]),
                "rmd": np.array([9, 9]),
                "reinvested_rmd": np.array([3, 3]),
                "hsa_qualified_withdrawals": np.array([8, 8]),
                "cash_flow_shortfall": np.array([7, 7]),
                "withdrawal": np.array([10, 10]),
                "tax_funding_withdrawal": np.array([11, 11]),
            },
        },
        "sim_config": make_simulation(
            sim_type="portfolio_sim",
            annotate_plots=True,
            use_snapshot_annotations=False,
            scenario_explorer_annotations=["old"],
        ),
        "husband": SimpleNamespace(),
        "wife": None,
    }
    result["portfolio_config"] = result["sim_config"]
    return result


def _real_result(case):
    config = case["sim_config"]
    return dict(p=run_pipeline(**case), sim_config=config, portfolio_config=config, husband=case["husband"], wife=case["wife"])


@pytest.mark.parametrize(
    "mode,result_source,expected",
    [
        ("scenario_view", mod.RESULT_SOURCE_BASELINE, "Original"),
        ("scenario_view", mod.RESULT_SOURCE_SCENARIO, "Scenario"),
        ("income_compare", mod.RESULT_SOURCE_SCENARIO, "Changed"),
        ("cashflow_compare", mod.RESULT_SOURCE_SCENARIO, "Changed"),
        ("portfolio_compare", mod.RESULT_SOURCE_SCENARIO, "Changed"),
    ],
)
def test_panel_role_label(mode, result_source, expected):
    manager = _make_manager()
    panel = {"result_source": result_source, "plot_family": mod.PLOT_FAMILY_CASHFLOW}

    assert manager.panel_role_label(panel, mode) == expected


@pytest.mark.parametrize(
    "plot_family,expected",
    [
        (mod.PLOT_FAMILY_INCOME, "Original Income"),
        (mod.PLOT_FAMILY_CASHFLOW, "Original Cash Flow"),
        (mod.PLOT_FAMILY_PORTFOLIO, "Original Portfolio"),
    ],
)
def test_panel_window_title_uses_role_and_family(plot_family, expected):
    manager = _make_manager()
    panel = {"result_source": mod.RESULT_SOURCE_BASELINE, "plot_family": plot_family}

    assert manager.panel_window_title(panel, "scenario_view") == expected


def test_apply_panel_window_title_updates_figure_manager():
    manager = _make_manager()
    fig = DummyFigure()
    panel = {"result_source": mod.RESULT_SOURCE_SCENARIO, "plot_family": mod.PLOT_FAMILY_PORTFOLIO}

    manager.apply_panel_window_title(fig, panel, "portfolio_compare")

    assert fig.canvas.window_title == "Changed Portfolio"


def test_display_sim_config_returns_copy():
    manager = _make_manager()
    result = _make_result()
    panel = {"result_source": mod.RESULT_SOURCE_SCENARIO, "plot_family": mod.PLOT_FAMILY_PORTFOLIO}

    display_config = manager.display_sim_config(result, panel, False)

    assert display_config is not result["sim_config"]
    assert result["sim_config"].sim_type == "portfolio_sim"
    assert result["sim_config"].use_snapshot_annotations is False
    assert result["sim_config"].scenario_explorer_annotations == ["old"]

    assert display_config.sim_type == "portfolio_sim"
    assert display_config.use_snapshot_annotations is False
    assert display_config.scenario_explorer_annotations == []


def test_display_sim_config_sets_annotation_state_from_explicit_argument():
    manager = _make_manager()
    result = _make_result()
    panel = {"result_source": mod.RESULT_SOURCE_SCENARIO, "plot_family": mod.PLOT_FAMILY_PORTFOLIO}

    display_config = manager.display_sim_config(result, panel, True)

    assert display_config.use_snapshot_annotations is True
    assert result["sim_config"].use_snapshot_annotations is False


def test_monte_carlo_settings_apply_only_to_the_portfolio_panel():
    manager = _make_manager()
    result = _make_result()
    result["portfolio_config"] = make_simulation(results_mode="risk_analysis", risk_analysis_mode="monte_carlo")
    modes = {}
    for family in (mod.PLOT_FAMILY_INCOME, mod.PLOT_FAMILY_CASHFLOW, mod.PLOT_FAMILY_PORTFOLIO):
        panel = {"result_source": mod.RESULT_SOURCE_SCENARIO, "plot_family": family}
        modes[family] = manager.display_sim_config(result, panel, False).results_mode
    assert modes == {mod.PLOT_FAMILY_INCOME: "fill", mod.PLOT_FAMILY_CASHFLOW: "fill", mod.PLOT_FAMILY_PORTFOLIO: "risk_analysis"}


def test_display_sim_config_sets_income_sim_type():
    manager = _make_manager()
    result = _make_result()
    panel = {"result_source": mod.RESULT_SOURCE_SCENARIO, "plot_family": mod.PLOT_FAMILY_INCOME}

    display_config = manager.display_sim_config(result, panel, False)

    assert display_config.sim_type == "income_sim"
    assert result["sim_config"].sim_type == "portfolio_sim"


def test_display_sim_config_sets_cashflow_sim_type():
    manager = _make_manager()
    result = _make_result()
    panel = {"result_source": mod.RESULT_SOURCE_SCENARIO, "plot_family": mod.PLOT_FAMILY_CASHFLOW}

    display_config = manager.display_sim_config(result, panel, False)

    assert display_config.sim_type == "cashflow_sim"
    assert result["sim_config"].sim_type == "portfolio_sim"


def test_has_plots_false_until_both_axes_exist():
    manager = _make_manager()

    assert manager.has_plots() is False

    manager.income_ax = DummyAxis()

    assert manager.has_plots() is False

    manager.portfolio_ax = DummyAxis()

    assert manager.has_plots() is True


def test_sync_compare_axes_returns_when_families_differ():
    manager = _make_manager()
    manager.income_ax = DummyAxis((1, 2), (10, 20))
    manager.portfolio_ax = DummyAxis((3, 4), (30, 40))
    manager.income_fig = DummyFigure()
    manager.portfolio_fig = DummyFigure()

    left = {"plot_family": mod.PLOT_FAMILY_CASHFLOW}
    right = {"plot_family": mod.PLOT_FAMILY_PORTFOLIO}

    manager.sync_compare_axes(left, right)

    assert manager.income_ax.get_xlim() == (1, 2)
    assert manager.portfolio_ax.get_xlim() == (3, 4)
    assert manager.income_ax.get_ylim() == (10, 20)
    assert manager.portfolio_ax.get_ylim() == (30, 40)
    assert manager.income_fig.canvas.draw_idle_count == 0
    assert manager.portfolio_fig.canvas.draw_idle_count == 0


def test_sync_compare_axes_applies_shared_ranges():
    manager = _make_manager()
    manager.income_ax = DummyAxis((1, 5), (10, 40))
    manager.portfolio_ax = DummyAxis((0, 6), (-5, 30))
    manager.income_fig = DummyFigure()
    manager.portfolio_fig = DummyFigure()

    left = {"plot_family": mod.PLOT_FAMILY_PORTFOLIO}
    right = {"plot_family": mod.PLOT_FAMILY_PORTFOLIO}

    manager.sync_compare_axes(left, right)

    assert manager.income_ax.get_xlim() == (0, 6)
    assert manager.portfolio_ax.get_xlim() == (0, 6)
    assert manager.income_ax.get_ylim() == (-5, 40)
    assert manager.portfolio_ax.get_ylim() == (-5, 40)
    assert manager.income_fig.canvas.draw_idle_count == 1
    assert manager.portfolio_fig.canvas.draw_idle_count == 1


def test_draw_panel_returns_without_change_when_baseline_result_missing():
    manager = _make_manager()
    ax = DummyAxis(title="Existing")
    fig = DummyFigure()
    panel = {"result_source": mod.RESULT_SOURCE_BASELINE, "plot_family": mod.PLOT_FAMILY_CASHFLOW}

    manager.draw_panel(
        ax, fig, panel, baseline_results=None, scenario_results=_make_result(),
        mode="cashflow_compare", annotations_enabled=False
    )

    assert ax.clear_count == 0
    assert ax.get_title() == "Existing"
    assert fig.canvas.draw_idle_count == 0


def test_draw_panel_returns_without_change_when_scenario_result_missing():
    manager = _make_manager()
    ax = DummyAxis(title="Existing")
    fig = DummyFigure()
    panel = {"result_source": mod.RESULT_SOURCE_SCENARIO, "plot_family": mod.PLOT_FAMILY_CASHFLOW}

    manager.draw_panel(
        ax, fig, panel, baseline_results=_make_result(), scenario_results=None,
        mode="cashflow_compare", annotations_enabled=False
    )

    assert ax.clear_count == 0
    assert ax.get_title() == "Existing"
    assert fig.canvas.draw_idle_count == 0


def test_draw_panel_income_calls_income_plot(monkeypatch):
    manager = _make_manager()
    result = _make_result()
    ax = DummyAxis(title="Income")
    fig = DummyFigure()
    panel = {"result_source": mod.RESULT_SOURCE_SCENARIO, "plot_family": mod.PLOT_FAMILY_INCOME}
    received = {}

    def fake_draw_yearly_income(
        ax_arg, years, net_profit, income_total, breakdown, taxes, expense_amt, husband, wife, sim_config, *, show_subtitle
    ):
        received["ax"] = ax_arg
        received["years"] = years
        received["net_profit"] = net_profit
        received["income_total"] = income_total
        received["breakdown"] = breakdown
        received["taxes"] = taxes
        received["expense_amt"] = expense_amt
        received["husband"] = husband
        received["wife"] = wife
        received["sim_config"] = sim_config
        received["show_subtitle"] = show_subtitle

    monkeypatch.setattr(mod, "draw_yearly_income", fake_draw_yearly_income)

    manager.draw_panel(
        ax, fig, panel, baseline_results=None, scenario_results=result,
        mode="income_compare", annotations_enabled=True
    )

    assert ax.clear_count == 1
    assert received["ax"] is ax
    assert received["years"] == 1
    np.testing.assert_allclose(received["net_profit"], [1, 2])
    np.testing.assert_allclose(received["income_total"], [65, 65])
    # Household income restores employee contributions and excludes every portfolio source.
    expected = {"work": 51, "pension": 2, "annuity": 3, "ss": 4, "special_income": 5}
    assert received["breakdown"].keys() == expected.keys()
    for key, amount in expected.items():
        np.testing.assert_allclose(received["breakdown"][key], [amount, amount])
    assert received["sim_config"].sim_type == "income_sim"
    assert received["sim_config"].use_snapshot_annotations is True
    assert ax.get_title() == "Changed Income"
    assert fig.canvas.window_title == "Changed Income"
    assert fig.canvas.draw_idle_count == 1
    assert fig.tight_layout_count == 1
    assert received["show_subtitle"] is False


def test_draw_panel_cashflow_calls_income_plot(monkeypatch):
    manager = _make_manager()
    result = _make_result()
    ax = DummyAxis(title="Cash Flow")
    fig = DummyFigure()
    panel = {"result_source": mod.RESULT_SOURCE_SCENARIO, "plot_family": mod.PLOT_FAMILY_CASHFLOW}
    received = {}

    def fake_draw_yearly_income(
        ax_arg, years, net_profit, cashflow_total, breakdown, taxes, expense_amt, husband, wife, sim_config, *, show_subtitle
    ):
        received["ax"] = ax_arg
        received["years"] = years
        received["net_profit"] = net_profit
        received["cashflow_total"] = cashflow_total
        received["breakdown"] = breakdown
        received["sim_config"] = sim_config
        received["show_subtitle"] = show_subtitle

    monkeypatch.setattr(mod, "draw_yearly_income", fake_draw_yearly_income)

    manager.draw_panel(
        ax, fig, panel, baseline_results=None, scenario_results=result,
        mode="cashflow_compare", annotations_enabled=False
    )

    assert ax.clear_count == 1
    assert received["ax"] is ax
    assert received["years"] == 1
    np.testing.assert_allclose(received["net_profit"], [1, 2])
    expected = {"income": 15, "rmd": 6, "hsa_qualified_withdrawals": 8, "withdrawal": 28}
    assert received["breakdown"].keys() == expected.keys()
    for key, amount in expected.items():
        np.testing.assert_allclose(received["breakdown"][key], [amount, amount])
    np.testing.assert_allclose(received["cashflow_total"], [57, 57])
    assert received["sim_config"].sim_type == "cashflow_sim"
    assert received["sim_config"].use_snapshot_annotations is False
    assert ax.get_title() == "Changed Cash Flow"
    assert fig.canvas.window_title == "Changed Cash Flow"
    assert fig.canvas.draw_idle_count == 1
    assert fig.tight_layout_count == 1
    assert received["show_subtitle"] is False


@pytest.mark.parametrize("plot_family", [mod.PLOT_FAMILY_INCOME, mod.PLOT_FAMILY_CASHFLOW])
def test_draw_panel_does_not_modify_the_summary_results(monkeypatch, plot_family):
    manager = _make_manager()
    result = _make_result()
    original = copy.deepcopy(result["p"]["summary_results"])
    ax = DummyAxis(title="Cash Flow")
    fig = DummyFigure()
    panel = {"result_source": mod.RESULT_SOURCE_SCENARIO, "plot_family": plot_family}

    monkeypatch.setattr(mod, "draw_yearly_income", lambda *args, **kwargs: None)

    manager.draw_panel(
        ax, fig, panel, baseline_results=None, scenario_results=result,
        mode="cashflow_compare", annotations_enabled=False
    )

    assert_tree_equal(result["p"]["summary_results"], original)


def test_draw_panel_portfolio_calls_portfolio_plot(monkeypatch):
    manager = _make_manager()
    result = _make_result()
    ax = DummyAxis(title="Portfolio Projection")
    fig = DummyFigure()
    panel = {"result_source": mod.RESULT_SOURCE_BASELINE, "plot_family": mod.PLOT_FAMILY_PORTFOLIO}
    received = {}

    def fake_draw_portfolio_projection(ax_arg, years, portfolio_plot_data, **kwargs):
        received["ax"] = ax_arg
        received["years"] = years
        received["portfolio_plot_data"] = portfolio_plot_data
        received["kwargs"] = kwargs

    monkeypatch.setattr(mod, "draw_portfolio_projection", fake_draw_portfolio_projection)

    manager.draw_panel(
        ax, fig, panel, baseline_results=result, scenario_results=None,
        mode="portfolio_compare", annotations_enabled=True
    )

    assert ax.clear_count == 1
    assert received["ax"] is ax
    assert received["years"] == [2026, 2027]
    assert received["portfolio_plot_data"] == {"total": [100, 110]}
    assert received["kwargs"]["husband"] is result["husband"]
    assert received["kwargs"]["wife"] is None
    assert received["kwargs"]["sim_config"].use_snapshot_annotations is True
    assert ax.get_title() == "Original Portfolio Projection"
    assert fig.canvas.window_title == "Original Portfolio"
    assert fig.canvas.draw_idle_count == 1
    assert fig.tight_layout_count == 1


def test_draw_panel_uses_baseline_or_scenario_result_explicitly(monkeypatch):
    manager = _make_manager()
    baseline = _make_result()
    scenario = _make_result()
    baseline["p"]["years_list"] = [2000]
    scenario["p"]["years_list"] = [2050]

    received_years = []

    def fake_draw_portfolio_projection(ax_arg, years, portfolio_plot_data, **kwargs):
        received_years.append(years)

    monkeypatch.setattr(mod, "draw_portfolio_projection", fake_draw_portfolio_projection)

    baseline_panel = {"result_source": mod.RESULT_SOURCE_BASELINE, "plot_family": mod.PLOT_FAMILY_PORTFOLIO}
    scenario_panel = {"result_source": mod.RESULT_SOURCE_SCENARIO, "plot_family": mod.PLOT_FAMILY_PORTFOLIO}

    manager.draw_panel(
        DummyAxis(), DummyFigure(), baseline_panel, baseline, scenario,
        "portfolio_compare", False
    )
    manager.draw_panel(
        DummyAxis(), DummyFigure(), scenario_panel, baseline, scenario,
        "portfolio_compare", False
    )

    assert received_years == [[2000], [2050]]


def test_render_panels_draws_both_with_explicit_inputs(monkeypatch):
    manager = _make_manager()
    manager.income_ax = DummyAxis()
    manager.income_fig = DummyFigure()
    manager.portfolio_ax = DummyAxis()
    manager.portfolio_fig = DummyFigure()

    left = {"result_source": mod.RESULT_SOURCE_BASELINE, "plot_family": mod.PLOT_FAMILY_PORTFOLIO}
    right = {"result_source": mod.RESULT_SOURCE_SCENARIO, "plot_family": mod.PLOT_FAMILY_PORTFOLIO}
    baseline = _make_result()
    scenario = _make_result()
    calls = []

    def fake_draw_panel(ax, fig, panel, baseline_results, scenario_results, mode, annotations_enabled):
        calls.append((ax, fig, panel, baseline_results, scenario_results, mode, annotations_enabled))

    monkeypatch.setattr(manager, "draw_panel", fake_draw_panel)

    manager.render_panels(
        left, right, baseline, scenario, "portfolio_compare", True, sync_axes=False
    )

    assert len(calls) == 2

    assert calls[0][0] is manager.income_ax
    assert calls[0][1] is manager.income_fig
    assert calls[0][2] is left
    assert calls[0][3] is baseline
    assert calls[0][4] is scenario
    assert calls[0][5] == "portfolio_compare"
    assert calls[0][6] is True

    assert calls[1][0] is manager.portfolio_ax
    assert calls[1][1] is manager.portfolio_fig
    assert calls[1][2] is right


def test_render_panels_syncs_axes_when_requested(monkeypatch):
    manager = _make_manager()
    manager.income_ax = DummyAxis()
    manager.income_fig = DummyFigure()
    manager.portfolio_ax = DummyAxis()
    manager.portfolio_fig = DummyFigure()

    left = {"result_source": mod.RESULT_SOURCE_BASELINE, "plot_family": mod.PLOT_FAMILY_PORTFOLIO}
    right = {"result_source": mod.RESULT_SOURCE_SCENARIO, "plot_family": mod.PLOT_FAMILY_PORTFOLIO}
    calls = {"draw": 0, "sync": 0}

    def fake_draw_panel(*args):
        calls["draw"] += 1

    def fake_sync(left_panel, right_panel):
        assert left_panel is left
        assert right_panel is right
        calls["sync"] += 1

    monkeypatch.setattr(manager, "draw_panel", fake_draw_panel)
    monkeypatch.setattr(manager, "sync_compare_axes", fake_sync)

    manager.render_panels(
        left, right, _make_result(), _make_result(),
        "portfolio_compare", False, sync_axes=True
    )

    assert calls["draw"] == 2
    assert calls["sync"] == 1


def test_render_panels_does_not_sync_axes_when_not_requested(monkeypatch):
    manager = _make_manager()
    manager.income_ax = DummyAxis()
    manager.income_fig = DummyFigure()
    manager.portfolio_ax = DummyAxis()
    manager.portfolio_fig = DummyFigure()

    left = {"result_source": mod.RESULT_SOURCE_BASELINE, "plot_family": mod.PLOT_FAMILY_CASHFLOW}
    right = {"result_source": mod.RESULT_SOURCE_SCENARIO, "plot_family": mod.PLOT_FAMILY_CASHFLOW}
    calls = {"sync": 0}

    monkeypatch.setattr(manager, "draw_panel", lambda *args: None)
    monkeypatch.setattr(
        manager, "sync_compare_axes",
        lambda left_panel, right_panel: calls.__setitem__("sync", calls["sync"] + 1)
    )

    manager.render_panels(
        left, right, _make_result(), _make_result(),
        "cashflow_compare", False, sync_axes=False
    )

    assert calls["sync"] == 0


@pytest.mark.parametrize("family,title", [
    (mod.PLOT_FAMILY_INCOME, "Household Income"), (mod.PLOT_FAMILY_CASHFLOW, "Cash Flow"), (mod.PLOT_FAMILY_PORTFOLIO, "Total Assets"),
])
def test_real_panels_draw_only_on_their_own_axes(monkeypatch, family, title):
    case = make_execution_case(annotate_plots=True, overlay_retirement_age=True, user_annotation_strings=[[{"text": "panel note"}]])
    result = _real_result(case)
    panel = {"plot_family": family, "result_source": mod.RESULT_SOURCE_SCENARIO}
    mod.plt.switch_backend("Agg")
    monkeypatch.setattr(mod.plt, "show", lambda **kwargs: None)
    manager = _make_manager()
    manager.create_persistent_plots(None)
    try:
        panels = [(manager.income_ax, manager.income_fig, manager.portfolio_ax),
                  (manager.portfolio_ax, manager.portfolio_fig, manager.income_ax)]
        for ax, fig, other_ax in panels:
            other_ax.clear()
            # Make the other window current so that any implicit pyplot drawing lands there.
            mod.plt.figure(other_ax.figure.number)
            manager.draw_panel(ax, fig, panel, None, result, "scenario_view", True)
            fig.canvas.draw()
            assert ax.get_title().startswith(f"Scenario {title}")
            assert ax.patches or ax.collections
            assert "Retirement Year" in [text.get_text() for text in ax.get_legend().get_texts()]
            assert "panel note" in [text.get_text() for text in ax.texts]
            assert not other_ax.has_data()
            assert not other_ax.texts and other_ax.get_title() == "" and other_ax.get_legend() is None
    finally:
        manager.close_plots()


@pytest.mark.parametrize("figsize", [(6, 2.6), (8, 3), (9, 4.5), (12, 6)])
def test_real_panels_stay_readable_across_redraws_and_plot_family_changes(monkeypatch, figsize):
    # Panels reuse their figures, so leftovers from earlier redraws would accumulate.
    results = []
    for inflation_delta in (0.0, 0.01):
        case = make_execution_case(annotate_plots=True, overlay_retirement_age=True, inflation_delta=inflation_delta)
        results.append(_real_result(case))
    mod.plt.switch_backend("Agg")
    monkeypatch.setattr(mod.plt, "show", lambda **kwargs: None)
    manager = _make_manager()
    manager.create_persistent_plots(None)
    ax, fig = manager.income_ax, manager.income_fig
    fig.set_size_inches(figsize)
    families = [mod.PLOT_FAMILY_INCOME, mod.PLOT_FAMILY_INCOME, mod.PLOT_FAMILY_CASHFLOW, mod.PLOT_FAMILY_PORTFOLIO, mod.PLOT_FAMILY_INCOME]
    positions = []
    try:
        for index, family in enumerate(families):
            panel = {"plot_family": family, "result_source": mod.RESULT_SOURCE_SCENARIO}
            manager.draw_panel(ax, fig, panel, None, results[index % 2], "scenario_view", True)
            assert fig.axes == [ax]
            assert fig.texts == []
            assert text_layout_problems(fig) == [], f"redraw {index} ({family})"
            positions.append(ax.get_position().bounds)
        # The same income panel is laid out identically at first and after every other plot family.
        assert positions[-1] == pytest.approx(positions[0], abs=1e-6)
    finally:
        manager.close_plots()


class LayoutRoot:
    def __init__(self, x, y, width, height):
        self.x, self.y, self.width, self.height = x, y, width, height

    def update_idletasks(self):
        pass

    def winfo_width(self):
        return self.width

    def winfo_height(self):
        return self.height

    def winfo_rootx(self):
        return self.x

    def winfo_rooty(self):
        return self.y

    def winfo_screenwidth(self):
        return 3840

    def winfo_screenheight(self):
        return 1080


class LayoutWindow:
    def __init__(self, reqwidth=300):
        self.reqwidth = reqwidth
        self.geometries = []

    def update_idletasks(self):
        pass

    def winfo_reqwidth(self):
        return self.reqwidth

    def winfo_reqheight(self):
        return 400

    def geometry(self, value):
        self.geometries.append(value)

    def winfo_geometry(self):
        return self.geometries[-1]


def _make_layout_manager(root, work_area, layout_mode=None, layout=None):
    queried = []

    def get_monitor_work_area(x, y):
        queried.append((x, y))
        return work_area

    main_gui = SimpleNamespace(root=root, _get_monitor_work_area=get_monitor_work_area,
                               display_settings={"scenario_explorer": {"layout_mode": layout_mode, "layout": layout}})
    manager = mod.ScenarioPlotManager(main_gui, lambda: None)
    windows = []
    for name in ("income_fig", "portfolio_fig"):
        window = LayoutWindow()
        setattr(manager, name, SimpleNamespace(canvas=SimpleNamespace(manager=SimpleNamespace(window=window))))
        windows.append(window)
    return manager, windows[0], windows[1], queried


# Automatic layout from the main window size, constrained by the monitor work area. Expected geometries are independent
# arithmetic on the 1707 x 1067 development layout (gap 20, Dashboard 43% of the width left after three gaps):
# - 960 x 600 main window (0.8 of the 1200 x 750 reference) on a 1920 x 1040 work area: scale 0.8, layout 1365 x 853,
#   gap 16, usable 1317 x 805, Dashboard 566 x 821, plots 751 x (805 - 2 * 36 chrome) // 2 = 366, centered on the main
#   window at (960, 520) from (278, 94).
# - A main window filling a 1707 x 1067 work area: the work area limits the scale to 1, the development layout itself.
# - 960 x 600 at the bottom right of a secondary monitor (1920, 0)-(3840, 1040): scale 0.8, clamped to (2475, 187).
@pytest.mark.parametrize("root,work_area,dashboard,income,portfolio", [
    (LayoutRoot(480, 220, 960, 600), (0, 0, 1920, 1040), "566x821+294+110", "751x366+876+110", "751x366+876+528"),
    (LayoutRoot(0, 0, 1707, 1067), (0, 0, 1707, 1067), "708x1027+20+20", "939x503+748+20", "939x503+748+543"),
    (LayoutRoot(2880, 440, 960, 600), (1920, 0, 3840, 1040), "566x821+2491+203", "751x366+3073+203", "751x366+3073+621"),
])
def test_automatic_layout_scales_from_main_window_within_monitor_work_area(root, work_area, dashboard, income, portfolio):
    manager, income_window, portfolio_window, queried = _make_layout_manager(root, work_area)
    dashboard_window = LayoutWindow()
    manager.position_windows(dashboard_window)
    assert queried == [(root.x + root.width // 2, root.y + root.height // 2)]
    assert (dashboard_window.geometries, income_window.geometries, portfolio_window.geometries) == ([dashboard], [income], [portfolio])
    left, top, right, bottom = work_area
    for geometry in (dashboard, income, portfolio):
        size, x, y = geometry.split("+")
        width, height = size.split("x")
        assert left <= int(x) and int(x) + int(width) <= right, geometry
        assert top <= int(y) and int(y) + int(height) <= bottom, geometry


def test_automatic_layout_does_not_fill_a_large_monitor_for_a_reference_size_main_window():
    # Before 4.7.0 the layout filled the monitor; now a 1200 x 750 main window gives the 1707 x 1067 development layout
    # on a 3840 x 2100 work area, keeping the Dashboard and plot proportions, centered on the main window at
    # (1920, 1075) from (1920 - 853, 1075 - 533) = (1067, 542).
    manager, income_window, portfolio_window, queried = _make_layout_manager(LayoutRoot(1320, 700, 1200, 750), (0, 0, 3840, 2100))
    dashboard_window = LayoutWindow()
    manager.position_windows(dashboard_window)
    assert dashboard_window.geometries == ["708x1027+1087+562"]
    assert income_window.geometries == ["939x503+1815+562"]
    assert portfolio_window.geometries == ["939x503+1815+1085"]


def test_automatic_layout_widens_dashboard_to_its_requested_width_and_narrows_the_plots():
    # Platform font scaling can make the Dashboard request more than its share (566 at scale 0.8); the plots take the rest.
    manager, income_window, portfolio_window, queried = _make_layout_manager(LayoutRoot(480, 220, 960, 600), (0, 0, 1920, 1040))
    dashboard_window = LayoutWindow(reqwidth=700)
    manager.position_windows(dashboard_window)
    assert dashboard_window.geometries == ["700x821+294+110"]
    assert income_window.geometries == ["617x366+1010+110"]
    assert portfolio_window.geometries == ["617x366+1010+528"]


def test_remembered_layout_is_restored_unscaled_and_restore_layout_uses_automatic_sizing():
    saved = {"income_plot": "800x400+900+50", "portfolio_plot": "800x400+900+500", "dashboard": "600x900+50+50"}
    manager, income_window, portfolio_window, queried = _make_layout_manager(
        LayoutRoot(480, 220, 960, 600), (0, 0, 1920, 1040), layout_mode=mod.SCENARIO_LAYOUT_REMEMBER, layout=dict(saved))
    dashboard_window = LayoutWindow()
    assert manager.restore_saved_layout(dashboard_window) is True
    assert (income_window.geometries, portfolio_window.geometries, dashboard_window.geometries) == (
        [saved["income_plot"]], [saved["portfolio_plot"]], [saved["dashboard"]])
    assert queried == []
    # Restore Layout positions the windows automatically and leaves the remembered layout for the next session.
    manager.position_windows(dashboard_window)
    assert dashboard_window.geometries[-1] == "566x821+294+110"
    assert income_window.geometries[-1] == "751x366+876+110"
    assert portfolio_window.geometries[-1] == "751x366+876+528"
    assert manager.main_gui.display_settings["scenario_explorer"]["layout"] == saved
