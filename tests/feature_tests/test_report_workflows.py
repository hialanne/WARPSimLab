"""Real GUI configuration -> dispatch -> finance -> report files, without a browser."""

import csv
import copy
from pathlib import Path
import re

import numpy as np
import pytest

from src.warpsimlab.sim.simulation import run_pipeline, run_simulation
from tests.architectural_helpers import assert_tree_equal, public_input_tree, user_config_tree
from tests.feature_tests.workflow_helpers import inputs_from_gui, make_gui
from tests.plot_layout_helpers import text_layout_problems


@pytest.fixture
def report_home(tmp_path, monkeypatch):
    # Covers both os.path.expanduser and Path.home without replacing reporting.
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("MPLBACKEND", "Agg")
    import matplotlib
    matplotlib.use("Agg")
    import webbrowser
    def unexpected_browser(*args, **kwargs):
        pytest.fail("Headless report requested a browser")
    monkeypatch.setattr(webbrowser, "open", unexpected_browser)
    return tmp_path


@pytest.mark.parametrize("sim_type,title", [
    ("summary_report", "Executive Summary"),
    ("year_by_year_report", "Year-by-Year"),
    ("tax_report", "Tax and Medicare"),
    ("estate_report", "Estate Report"),
    ("monte_carlo_risk_report", "Monte Carlo"),
    ("historical_window_risk_report", "Historical Window"),
    ("asset_allocation_comparison_report", "Asset Allocation"),
    ("spending_comparison_report", "Spending"),
    ("retirement_ss_comparison_report", "Retirement"),
])
def test_gui_built_reports_write_real_artifacts_and_allow_clean_rerun(report_home, sim_type, title):
    gui = make_gui(report_home)
    case = inputs_from_gui(gui, sim_type)
    config = case["sim_config"]
    before = user_config_tree(config)
    domain = public_input_tree({k: v for k, v in case.items() if k != "sim_config"})
    expected = copy.deepcopy(run_pipeline(**case)["core"])
    result = run_simulation(**case)
    assert result.success, result.errors
    path = Path(result.report_path)
    assert path.is_relative_to(report_home)
    assert path.suffix == ".html"
    html = path.read_text(encoding="utf-8")
    assert title.lower() in html.lower()
    assert "2026" in html
    # Broken report images are observable failures even when HTML creation succeeds.
    for source in re.findall(r'<img[^>]+src=["\']([^"\']+)', html):
        image_path = path.parent / source
        assert image_path.is_file(), source
        assert image_path.stat().st_size > 0
    assert_tree_equal(user_config_tree(config), before, "report restores user controls")
    assert_tree_equal(public_input_tree({k: v for k, v in case.items() if k != "sim_config"}), domain)
    assert_tree_equal(run_pipeline(**case)["core"], expected, "rerun after report")


def test_executive_summary_reports_selected_sexes_without_changing_finances(report_home):
    gui = make_gui(report_home)
    expected = run_pipeline(**inputs_from_gui(gui))["core"]
    gui.husband.sex = "female"
    gui.wife.sex = "male"
    case = inputs_from_gui(gui, "summary_report")
    assert (case["husband"].sex, case["wife"].sex) == ("female", "male")
    result = run_simulation(**case)
    assert result.success, result.errors
    html = Path(result.report_path).read_text(encoding="utf-8")
    cells = [re.sub(r"<[^>]+>", "", cell).strip() for cell in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", html, re.S)]
    sex = cells.index("Sex")
    assert cells[sex + 1:sex + 3] == ["Female", "Male"]
    assert "Age at Start" in cells
    assert_tree_equal(run_pipeline(**inputs_from_gui(gui))["core"], expected, "sex is not a financial input")

def test_year_by_year_export_reconciles_live_finances_and_survivor_events(report_home):
    gui = make_gui(report_home)
    case = inputs_from_gui(gui, "year_by_year_report")
    pipeline = run_pipeline(**case)
    result = run_simulation(**case)
    assert result.success, result.errors
    files = list(Path(result.output_folder).glob("*.csv"))
    assert len(files) == 1
    with files[0].open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    summary = pipeline["summary_results"]
    assert len(rows) == len(summary["year"])
    columns = {"Total Assets": "total_assets", "Social Security": "social_security",
        "Special Income": "special_income", "Medicare Cost": "medicare_cost",
        "IRMAA": "irmaa", "Qualified HSA Withdrawal": "hsa_qualified_withdrawals",
        "Taxes": "taxes", "Household Expenses": "expenses", "HSA Assets": "hsa_assets"}
    for label, key in columns.items():
        np.testing.assert_allclose([float(row[label]) for row in rows], summary[key], rtol=1e-12, atol=1e-8)
    assert any(row["Life Event"] == "Your Death" for row in rows)
    assert any(row["Filing Status"] == "Single" for row in rows)
    for key in ("social_security", "special_income", "medicare_cost", "irmaa", "hsa_qualified_withdrawals"):
        assert np.any(summary[key] > 0), key


def test_invalid_gui_input_then_correction_generates_report(report_home, monkeypatch):
    from src.warpsimlab.gui import gui_run
    gui = make_gui(report_home)
    errors = []
    monkeypatch.setattr(gui_run.messagebox, "showerror", lambda *a, **kw: errors.append(a))
    gui.simulation_settings["years_to_simulate"] = "invalid"
    gui.run_simulation_from_gui("year_by_year_report")
    assert len(errors) == 1
    assert errors[0][0] == "Simulation Input Error"
    assert not list(report_home.rglob("*.html"))
    gui.simulation_settings["years_to_simulate"] = 8
    gui.run_simulation_from_gui("year_by_year_report")
    assert len(errors) == 1
    assert len(list(report_home.rglob("*.html"))) == 1


def test_pending_invalid_editor_blocks_run_until_corrected(report_home):
    from types import SimpleNamespace
    gui = make_gui(report_home)
    valid = False
    def validate(*args):
        gui.root._warpsimlab_validation_failed = not valid
    entry = SimpleNamespace(winfo_class=lambda: "TEntry", tk=SimpleNamespace(call=validate), _w="entry")
    gui.root.focus_get = lambda: entry
    gui.run_simulation_from_gui("year_by_year_report")
    assert not list(report_home.rglob("*.html"))
    valid = True
    gui.run_simulation_from_gui("year_by_year_report")
    assert len(list(report_home.rglob("*.html"))) == 1


@pytest.mark.parametrize("sim_type", ["income_sim", "cashflow_sim"])
def test_income_workflow_draws_and_exports_real_results(report_home, monkeypatch, sim_type):
    import matplotlib.pyplot as plt
    gui = make_gui(report_home, output_csv="Output", csv_output_dir=str(report_home),
                   annotate_plots=False)
    case = inputs_from_gui(gui, sim_type)
    expected = run_pipeline(**case)
    shown = []
    monkeypatch.setattr(plt, "show", lambda *a, **kw: shown.append(True))
    try:
        run_simulation(**case)
        assert shown
        with (report_home / "income_simulation.csv").open(newline="") as handle:
            rows = list(csv.DictReader(handle))
        assert len(rows) == len(expected["years_list"])
        for key in ("net_income", "net_profit", "taxes"):
            np.testing.assert_allclose([float(row[key]) for row in rows], expected[key])
        assert any(float(row["ss"]) > 0 for row in rows)
    finally:
        plt.close("all")


def test_failed_report_write_can_be_retried_without_changing_finances(report_home, monkeypatch):
    from src.warpsimlab.reports import year_by_year_report
    gui = make_gui(report_home)
    case = inputs_from_gui(gui, "year_by_year_report")
    expected = copy.deepcopy(run_pipeline(**case)["core"])
    # The report creates its output directory before catching write errors.
    # Exercise a failed file write inside a valid output folder instead.
    with monkeypatch.context() as patch:
        def fail_write(*args, **kwargs):
            raise OSError("injected report destination unavailable")
        patch.setattr(year_by_year_report, "_write_html", fail_write)
        result = run_simulation(**case)
    assert not result.success
    assert "destination unavailable" in " ".join(result.errors)
    assert_tree_equal(run_pipeline(**case)["core"], expected)
    result = run_simulation(**case)
    assert result.success, result.errors
    assert Path(result.report_path).is_file()
    assert_tree_equal(run_pipeline(**case)["core"], expected)


@pytest.mark.parametrize("dollar_mode,ending", [("nominal", [0, 100, 200]), ("real", [0, 80, 160])])
def test_historical_risk_paths_reconcile_to_plot_and_report_csv(report_home, dollar_mode, ending):
    import json
    import matplotlib.pyplot as plt
    from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
    from src.warpsimlab.plots.plotPortfolioProjection import draw_portfolio_projection
    from src.warpsimlab.sim.run_sim_risk_reports import run_sim_historical_window_risk_report
    from tests.architectural_helpers import make_person, make_portfolio, make_simulation

    assets = report_home / "returns.json"
    inflation = report_home / "inflation.json"
    years = (2000, 2001, 2002)
    assets.write_text(json.dumps({"metadata": {}, "data": [[y, r, 0, 0, 0] for y, r in zip(years, (-100, 0, 100))]}))
    inflation.write_text(json.dumps({"metadata": {}, "data": [[y, 25] for y in years]}))
    config = make_simulation(
        results_mode="risk_analysis", risk_analysis_mode="historical_windows", inflation_mode=dollar_mode,
        historical_asset_returns_file=str(assets), historical_inflation_file=str(inflation),
        report_options=dict(output=dict(generate_html=True, generate_csv=True, open_report_in_browser=False)),
    )
    inputs = (make_portfolio(equity_pre=100), make_portfolio(), make_person(), make_person(),
              DynamicExpenses(), config)
    pipeline = run_pipeline(*inputs)
    np.testing.assert_array_equal(pipeline["core"]["historical_window_start_year"], years)
    np.testing.assert_allclose(pipeline["core"]["total_assets"], [[100, amount] for amount in ending], rtol=0, atol=1e-8)
    plot_data = pipeline["portfolio_plot_data"]
    np.testing.assert_allclose(plot_data.percentiles["median"], [100, ending[1]], rtol=0, atol=1e-8)
    fig, ax = plt.subplots()
    try:
        draw_portfolio_projection(ax, pipeline["years_list"], plot_data, sim_config=config)
        median, = (line for line in ax.lines if line.get_label() == "Median Total Assets")
        np.testing.assert_array_equal(median.get_xdata(), [0, 1])
        np.testing.assert_allclose(median.get_ydata(), [100, ending[1]], rtol=0, atol=1e-8)
    finally:
        plt.close(fig)

    report = run_sim_historical_window_risk_report(*inputs)
    assert report.success, report.errors
    folder = Path(report.output_folder)
    percentile_csv, = folder.glob("risk_percentiles_*.csv")
    with percentile_csv.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    assert [int(row["Year"]) for row in rows] == [2026, 2027]
    assert [float(row["Median"]) for row in rows] == pytest.approx([100, ending[1]])
    assert float(rows[1]["10th Percentile"]) == pytest.approx(ending[1] / 5)
    assert float(rows[1]["90th Percentile"]) == pytest.approx(ending[1] * 1.8)
    failure_csv, = folder.glob("risk_failure_statistics_*.csv")
    with failure_csv.open(encoding="utf-8-sig", newline="") as source:
        stats = {row["Metric"]: row["Value"] for row in csv.DictReader(source)}
    assert int(stats["Portfolio Depleted Count"]) == 1
    assert float(stats["Simulated Shortfall Rate"]) == pytest.approx(100 / 3)
    assert int(stats["Earliest Portfolio Depletion Year"]) == 2027



EXECUTIVE_SUMMARY_PLOTS = {
    "monte_carlo_analysis.png", "historical_windows_analysis.png", "portfolio_projection.png", "subcategories_projection.png",
    "income_projection.png", "income_subcategories.png", "cashflow_projection.png", "cashflow_subcategories.png",
    "cumulative_operating_balance.png",
}


@pytest.mark.parametrize("sim_type,annotate,expected_plots", [
    ("summary_report", False, EXECUTIVE_SUMMARY_PLOTS),
    ("summary_report", True, EXECUTIVE_SUMMARY_PLOTS),
    ("monte_carlo_risk_report", True, {"portfolio_range_projection.png"}),
    ("historical_window_risk_report", True, {"portfolio_range_projection.png", "historical_window_highlights.png"}),
    ("tax_report", True, {"tax_by_year.png", "effective_tax_rate.png", "taxable_retirement_income_sources.png"}),
    ("asset_allocation_comparison_report", True, {"monte_carlo_current.png", "monte_carlo_minus_20.png", "monte_carlo_plus_20.png"}),
])
def test_reports_generate_every_expected_plot_without_warnings(report_home, monkeypatch, sim_type, annotate, expected_plots):
    # Report builders turn plot exceptions into warnings, so a successful result can still lack plots.
    import matplotlib.pyplot as plt
    from matplotlib.figure import Figure
    layout_problems, subtitles = {}, {}
    real_savefig = Figure.savefig

    def savefig(fig, path, **kwargs):
        layout_problems[Path(path).name] = text_layout_problems(fig)
        subtitles[Path(path).name] = [text.get_text() for text in fig.texts]
        real_savefig(fig, path, **kwargs)

    monkeypatch.setattr(Figure, "savefig", savefig)
    gui = make_gui(report_home, annotate_plots=annotate, overlay_retirement_age=True, overlay_household_expenses=True,
                   overlay_profit_loss=True, overlay_tax_impacts=True, overlay_fund_expense_impacts=True,
                   calculate_simulated_shortfall_rate=True, show_simulated_shortfall_rate=True)
    gui.report_options["executive_summary"].update(
        portfolio_visuals=dict(include_monte_carlo_analysis=True, include_historical_windows_analysis=True,
                               include_normal_projection=True, include_subcategories_projection=True),
        income_visuals=dict(include_normal_income=True, include_subcategories_income=True),
        cashflow_visuals=dict(include_normal_cashflow=True, include_subcategories_cashflow=True),
        operating_balance_visuals=dict(include_cumulative_operating_balance=True))
    monkeypatch.setattr(plt, "figure", lambda *a, **kw: pytest.fail("Report plots must not create pyplot windows"))

    case = inputs_from_gui(gui, sim_type)
    result = run_simulation(**case)

    assert result.success, result.errors
    assert result.warnings == []
    assert layout_problems == {name: [] for name in expected_plots}
    config = case["sim_config"]
    inflation = config.market_period_selection["statistics"]["inflation"]["geometric_mean"]
    for name in expected_plots:
        expected_subtitle = []
        if name.startswith(("income_", "cashflow_", "cumulative_")):
            expected_subtitle = [f"Start Year: {config.start_year} | Inflation: {inflation:.1f}%"]
        assert subtitles[name] == expected_subtitle, name
    path = Path(result.report_path)
    images = re.findall(r'<img[^>]+src=["\']([^"\']+)', path.read_text(encoding="utf-8"))
    assert sorted(Path(image).name for image in images) == sorted(expected_plots)
    for image in images:
        pixels = plt.imread(path.parent / image)[..., :3]
        assert pixels.std() > 0.01, f"{image} is blank"
        # Fixed margins keep every image at its full figure size: 14 x 8 or 16 x 9 inches at 200 dpi.
        assert pixels.shape[:2] in {(1600, 2800), (1800, 3200)}, f"{image} has an unexpected size"


@pytest.mark.parametrize("sim_type,results_mode,title,annotated_sources", [
    ("portfolio_sim", "fill", "Portfolio", None),
    ("portfolio_sim", "risk_analysis", "Monte Carlo Portfolio", None),
    ("operating_balance_sim", "fill", "Cumulative Operating Balance", None),
    ("income_sim", "fill", "Income", {"ss": "SS", "pension": "Pension", "annuity": "Annuity"}),
    ("income_sim", "sub_categories", "Income", {"ss": "SS", "pension": "Pension", "annuity": "Annuity"}),
    ("cashflow_sim", "fill", "Cash Flow", {"rmd": "RMD", "withdrawal": "Portfolio Withdrawals"}),
    ("cashflow_sim", "sub_categories", "Cash Flow", {"rmd": "RMD", "withdrawal": "Portfolio Withdrawals"}),
])
def test_interactive_workflows_draw_annotated_plots_on_their_own_figure(report_home, monkeypatch, sim_type, results_mode, title,
                                                                      annotated_sources):
    import matplotlib.pyplot as plt
    from matplotlib.text import Annotation
    from src.warpsimlab.plots import plotUtils
    gui = make_gui(report_home, annotate_plots=True, overlay_retirement_age=True)
    gui.simulation_controls.update(results_mode=results_mode, risk_analysis_mode="monte_carlo")
    case = inputs_from_gui(gui, sim_type)
    decoy = plt.figure()
    real_subplots = plt.subplots
    created, shown, centered = [], [], []

    def subplots(*args, **kwargs):
        fig, ax = real_subplots(*args, **kwargs)
        created.append(fig)
        # Keep another figure current so that any implicit pyplot drawing misses the new axes.
        plt.figure(decoy.number)
        return fig, ax

    monkeypatch.setattr(plt, "subplots", subplots)
    monkeypatch.setattr(plt, "show", lambda **kwargs: shown.append(kwargs))
    monkeypatch.setattr(plotUtils, "center_plot_window_on_main", lambda fig, root: centered.append((fig, root)))
    try:
        run_simulation(**case, root=gui.root)
        fig, = created
        assert shown == [{"block": False}]
        assert centered == [(fig, gui.root)]
        assert not decoy.axes and not decoy.texts
        ax, = fig.axes
        fig.canvas.draw()
        assert ax.get_title().startswith(f"{title}  (")
        assert ax.has_data()
        assert text_layout_problems(fig) == []
        assert len(fig.texts) == int(sim_type != "portfolio_sim")
        for text in fig.texts:
            assert text.get_text().startswith(f"Start Year: {case['sim_config'].start_year} | Inflation: ")
        assert "Retirement Year" in [text.get_text() for text in ax.get_legend().get_texts()]
        if annotated_sources is not None:
            breakdown = run_pipeline(**case)["breakdown_by_class"]
            expected = {}
            for key, label in annotated_sources.items():
                active_years = np.flatnonzero(breakdown[key] > 0)
                if active_years.size > 0:
                    expected[f"Start {label}"] = (active_years[0], breakdown[key][active_years[0]])
            assert expected
            assert {text.get_text(): text.xy for text in ax.texts if isinstance(text, Annotation)} == expected
    finally:
        plt.close("all")
