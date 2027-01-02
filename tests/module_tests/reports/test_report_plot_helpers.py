# test_report_plot_helpers.py

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from src.warpsimlab.plots.portfolioPlotData import PortfolioPlotData
from src.warpsimlab.reports import report_plot_helpers as mod
from tests.architectural_helpers import make_person, make_simulation
from tests.plot_layout_helpers import text_layout_problems


class DummyFig:
    def __init__(self):
        self.savefig_calls = []
        self.events = []
        self.margins = None

    def subplots_adjust(self, **kwargs):
        self.margins = kwargs
        self.events.append("margins")

    def savefig(self, *args, **kwargs):
        self.savefig_calls.append((args, kwargs))
        self.events.append("save")

    def clear(self):
        self.events.append("clear")


class DummyAx:
    pass


@pytest.fixture
def dummy_figure(monkeypatch):
    fig = DummyFig()
    ax = DummyAx()
    fig.subplots = lambda: ax
    canvas_calls = []

    # Reports use standalone Agg figures, which pyplot does not own or close.
    monkeypatch.setattr(mod, "Figure", lambda *args, **kwargs: fig)
    monkeypatch.setattr(mod, "FigureCanvasAgg", canvas_calls.append)

    yield SimpleNamespace(fig=fig, ax=ax)

    assert canvas_calls == [fig]


def make_plot_data():
    return SimpleNamespace(
        years=np.array([2025, 2026, 2027]),
        percentiles={
            "p10": np.array([90.0, 95.0, 100.0]),
            "median": np.array([100.0, 110.0, 120.0]),
            "p90": np.array([110.0, 125.0, 140.0]),
        },
        median_without_fund_expenses=np.array([100.0, 111.0, 122.0]),
        median_without_taxes=np.array([100.0, 112.0, 124.0]),
        median_without_taxes_or_fund_expenses=np.array([100.0, 113.0, 126.0]),
        cash=np.array([10.0, 11.0, 12.0]),
        bonds=np.array([20.0, 21.0, 22.0]),
        realestate=np.array([30.0, 31.0, 32.0]),
        pre_tax_assets=np.array([40.0, 41.0, 42.0]),
        post_tax_assets=np.array([60.0, 69.0, 78.0]),
        raw_total_assets=np.array([[100.0, 110.0, 120.0]]),
        simulated_shortfall_rate=0.25,
    )


def test_ensure_output_folder_creates_directory(tmp_path):
    output_folder = tmp_path / "reports" / "assets"

    mod._ensure_output_folder(output_folder)

    assert output_folder.exists()
    assert output_folder.is_dir()


def test_build_portfolio_only_plot_data_replaces_median_with_pre_plus_post_assets():
    portfolio_plot_data = make_plot_data()
    summary_results = {
        "pre_tax_assets": np.array([100.0, 110.0, 120.0]),
        "post_tax_assets": np.array([40.0, 50.0, 60.0]),
    }

    result = mod._build_portfolio_only_plot_data(
        portfolio_plot_data,
        summary_results,
    )

    np.testing.assert_allclose(
        result.percentiles["median"],
        np.array([140.0, 160.0, 180.0]),
    )
    np.testing.assert_allclose(result.pre_tax_assets, summary_results["pre_tax_assets"])
    np.testing.assert_allclose(result.post_tax_assets, summary_results["post_tax_assets"])

    assert result.realestate is None
    assert result.raw_total_assets is None
    assert result.median_without_fund_expenses is None
    assert result.median_without_taxes is None
    assert result.median_without_taxes_or_fund_expenses is None
    assert result.simulated_shortfall_rate == pytest.approx(0.25)


def test_build_portfolio_only_plot_data_preserves_non_median_percentiles():
    portfolio_plot_data = make_plot_data()
    summary_results = {
        "pre_tax_assets": [1.0, 2.0, 3.0],
        "post_tax_assets": [4.0, 5.0, 6.0],
    }

    result = mod._build_portfolio_only_plot_data(
        portfolio_plot_data,
        summary_results,
    )

    np.testing.assert_allclose(result.percentiles["p10"], portfolio_plot_data.percentiles["p10"])
    np.testing.assert_allclose(result.percentiles["p90"], portfolio_plot_data.percentiles["p90"])


def test_save_portfolio_projection_report_plot_calls_draw_and_saves_file(
    tmp_path,
    monkeypatch,
    dummy_figure,
):
    draw_calls = []

    def fake_draw_portfolio_projection(*args, **kwargs):
        draw_calls.append((args, kwargs))

    monkeypatch.setattr(mod, "draw_portfolio_projection", fake_draw_portfolio_projection)

    output_folder = tmp_path / "reports"
    filename = "portfolio.png"
    years_list = np.array([2025, 2026])
    portfolio_plot_data = make_plot_data()
    sim_config = SimpleNamespace(
        annotate_plots=True,
        sim_rebalance="none",
    )
    husband = SimpleNamespace(name="Husband")
    wife = SimpleNamespace(name="Wife")

    image_path = mod.save_portfolio_projection_report_plot(
        output_folder=str(output_folder),
        filename=filename,
        years_list=years_list,
        portfolio_plot_data=portfolio_plot_data,
        sim_config=sim_config,
        husband=husband,
        wife=wife,
        summary_results=None,
    )

    assert image_path == str(output_folder / filename)
    assert output_folder.exists()

    assert len(draw_calls) == 1
    args, kwargs = draw_calls[0]
    assert args[0] is dummy_figure.ax
    np.testing.assert_allclose(args[1], years_list)
    assert args[2] is portfolio_plot_data
    assert kwargs["sim_config"] is sim_config
    assert kwargs["annotate_plots"] is True
    assert kwargs["sim_rebalance_string"] == "none"
    assert kwargs["husband"] is husband
    assert kwargs["wife"] is wife

    assert len(dummy_figure.fig.savefig_calls) == 1
    save_args, save_kwargs = dummy_figure.fig.savefig_calls[0]
    assert save_args[0] == str(output_folder / filename)
    # Fixed margins replace tight bounding boxes; compression level 3 trades some file size for speed.
    assert save_kwargs == {"dpi": 200, "pil_kwargs": {"compress_level": 3}}

    assert dummy_figure.fig.margins == {"left": 0.12, "right": 0.98, "bottom": 0.09, "top": 0.94}
    assert dummy_figure.fig.events == ["margins", "save", "clear"]


def test_save_portfolio_projection_uses_portfolio_only_data_when_summary_results_present(
    tmp_path,
    monkeypatch,
    dummy_figure,
):
    sentinel_plot_data = object()
    build_calls = []
    draw_calls = []

    def fake_build_portfolio_only_plot_data(portfolio_plot_data, summary_results):
        build_calls.append((portfolio_plot_data, summary_results))
        return sentinel_plot_data

    def fake_draw_portfolio_projection(*args, **kwargs):
        draw_calls.append((args, kwargs))

    monkeypatch.setattr(mod, "_build_portfolio_only_plot_data", fake_build_portfolio_only_plot_data)
    monkeypatch.setattr(mod, "draw_portfolio_projection", fake_draw_portfolio_projection)

    original_plot_data = make_plot_data()
    summary_results = {
        "pre_tax_assets": [1.0],
        "post_tax_assets": [2.0],
    }

    mod.save_portfolio_projection_report_plot(
        output_folder=str(tmp_path),
        filename="portfolio.png",
        years_list=[2025],
        portfolio_plot_data=original_plot_data,
        sim_config=SimpleNamespace(),
        summary_results=summary_results,
    )

    assert build_calls == [(original_plot_data, summary_results)]
    assert draw_calls[0][0][2] is sentinel_plot_data


def test_save_portfolio_projection_does_not_build_portfolio_only_data_without_summary_results(
    tmp_path,
    monkeypatch,
    dummy_figure,
):
    monkeypatch.setattr(
        mod,
        "_build_portfolio_only_plot_data",
        lambda *args, **kwargs: pytest.fail("_build_portfolio_only_plot_data should not be called"),
    )
    monkeypatch.setattr(mod, "draw_portfolio_projection", lambda *args, **kwargs: None)

    mod.save_portfolio_projection_report_plot(
        output_folder=str(tmp_path),
        filename="portfolio.png",
        years_list=[2025],
        portfolio_plot_data=make_plot_data(),
        sim_config=SimpleNamespace(),
        summary_results=None,
    )


def test_save_portfolio_projection_clears_figure_when_draw_raises(
    tmp_path,
    monkeypatch,
    dummy_figure,
):
    def raise_from_draw(*args, **kwargs):
        raise RuntimeError("draw failed")

    monkeypatch.setattr(mod, "draw_portfolio_projection", raise_from_draw)

    with pytest.raises(RuntimeError, match="draw failed"):
        mod.save_portfolio_projection_report_plot(
            output_folder=str(tmp_path),
            filename="portfolio.png",
            years_list=[2025],
            portfolio_plot_data=make_plot_data(),
            sim_config=SimpleNamespace(),
        )

    assert dummy_figure.fig.events == ["clear"]
    assert dummy_figure.fig.savefig_calls == []


def test_save_income_projection_report_plot_calls_draw_and_saves_file(
    tmp_path,
    monkeypatch,
    dummy_figure,
):
    draw_calls = []

    def fake_draw_yearly_income(*args, **kwargs):
        draw_calls.append((args, kwargs))

    monkeypatch.setattr(mod, "draw_yearly_income", fake_draw_yearly_income)

    output_folder = tmp_path / "reports"
    filename = "income.png"
    years_to_simulate = np.array([2025, 2026])
    net_profit = np.array([0.0, 10.0])
    net_income = np.array([0.0, 50.0])
    breakdown = {"work": np.array([0.0, 50.0])}
    taxes = np.array([0.0, 5.0])
    expenses = np.array([0.0, 35.0])
    husband = SimpleNamespace(name="Husband")
    wife = SimpleNamespace(name="Wife")
    sim_config = SimpleNamespace()

    image_path = mod.save_income_projection_report_plot(
        output_folder=str(output_folder),
        filename=filename,
        years_to_simulate=years_to_simulate,
        net_profit=net_profit,
        net_income=net_income,
        breakdown=breakdown,
        taxes=taxes,
        expenses=expenses,
        husband=husband,
        wife=wife,
        sim_config=sim_config,
    )

    assert image_path == str(output_folder / filename)
    assert output_folder.exists()

    assert len(draw_calls) == 1
    args, kwargs = draw_calls[0]
    assert kwargs == {}
    assert args[0] is dummy_figure.ax
    np.testing.assert_allclose(args[1], years_to_simulate)
    np.testing.assert_allclose(args[2], net_profit)
    np.testing.assert_allclose(args[3], net_income)
    assert args[4] is breakdown
    np.testing.assert_allclose(args[5], taxes)
    np.testing.assert_allclose(args[6], expenses)
    assert args[7] is husband
    assert args[8] is wife
    assert args[9] is sim_config

    assert len(dummy_figure.fig.savefig_calls) == 1
    save_args, save_kwargs = dummy_figure.fig.savefig_calls[0]
    assert save_args[0] == str(output_folder / filename)
    # Fixed margins replace tight bounding boxes; compression level 3 trades some file size for speed.
    assert save_kwargs == {"dpi": 200, "pil_kwargs": {"compress_level": 3}}

    assert dummy_figure.fig.events == ["save", "clear"]


def test_save_income_projection_clears_figure_when_draw_raises(
    tmp_path,
    monkeypatch,
    dummy_figure,
):
    def raise_from_draw(*args, **kwargs):
        raise RuntimeError("income draw failed")

    monkeypatch.setattr(mod, "draw_yearly_income", raise_from_draw)

    with pytest.raises(RuntimeError, match="income draw failed"):
        mod.save_income_projection_report_plot(
            output_folder=str(tmp_path),
            filename="income.png",
            years_to_simulate=[2025],
            net_profit=[0.0],
            net_income=[0.0],
            breakdown={},
            taxes=[0.0],
            expenses=[0.0],
            husband=SimpleNamespace(),
            wife=SimpleNamespace(),
            sim_config=SimpleNamespace(),
        )

    assert dummy_figure.fig.events == ["clear"]
    assert dummy_figure.fig.savefig_calls == []


def test_save_cumulative_operating_balance_report_plot_computes_cumulative_balance(
    tmp_path,
    monkeypatch,
    dummy_figure,
):
    draw_calls = []

    def fake_draw_operating_balance(*args, **kwargs):
        draw_calls.append((args, kwargs))

    monkeypatch.setattr(mod, "draw_operating_balance", fake_draw_operating_balance)

    output_folder = tmp_path / "reports"
    filename = "operating_balance.png"
    years_to_simulate = np.array([2025, 2026, 2027, 2028])
    net_profit = np.array([0.0, 10.0, -5.0, 20.0])
    funding_gap = np.array([0.0, 0.0, 5.0, 0.0])
    husband = SimpleNamespace(name="Husband")
    wife = SimpleNamespace(name="Wife")
    sim_config = SimpleNamespace()

    image_path = mod.save_cumulative_operating_balance_report_plot(
        output_folder=str(output_folder),
        filename=filename,
        years_to_simulate=years_to_simulate,
        net_profit=net_profit,
        funding_gap=funding_gap,
        husband=husband,
        wife=wife,
        sim_config=sim_config,
    )

    assert image_path == str(output_folder / filename)
    assert output_folder.exists()

    assert len(draw_calls) == 1
    args, kwargs = draw_calls[0]
    assert kwargs == {}
    assert args[0] is dummy_figure.ax
    np.testing.assert_allclose(args[1], years_to_simulate)
    np.testing.assert_allclose(args[2], net_profit)
    np.testing.assert_allclose(args[3], np.array([0.0, 10.0, 5.0, 25.0]))
    np.testing.assert_allclose(args[4], funding_gap)
    assert args[5] is husband
    assert args[6] is wife
    assert args[7] is sim_config

    assert len(dummy_figure.fig.savefig_calls) == 1
    save_args, save_kwargs = dummy_figure.fig.savefig_calls[0]
    assert save_args[0] == str(output_folder / filename)
    # Fixed margins replace tight bounding boxes; compression level 3 trades some file size for speed.
    assert save_kwargs == {"dpi": 200, "pil_kwargs": {"compress_level": 3}}

    assert dummy_figure.fig.events == ["save", "clear"]


def test_save_cumulative_operating_balance_handles_single_year_net_profit(
    tmp_path,
    monkeypatch,
    dummy_figure,
):
    draw_calls = []

    def fake_draw_operating_balance(*args, **kwargs):
        draw_calls.append((args, kwargs))

    monkeypatch.setattr(mod, "draw_operating_balance", fake_draw_operating_balance)

    mod.save_cumulative_operating_balance_report_plot(
        output_folder=str(tmp_path),
        filename="operating_balance.png",
        years_to_simulate=np.array([2025]),
        net_profit=np.array([99.0]),
        funding_gap=np.array([0.0]),
        husband=SimpleNamespace(),
        wife=SimpleNamespace(),
        sim_config=SimpleNamespace(),
    )

    args, kwargs = draw_calls[0]
    np.testing.assert_allclose(args[3], np.array([0.0]))


def test_save_cumulative_operating_balance_clears_figure_when_draw_raises(
    tmp_path,
    monkeypatch,
    dummy_figure,
):
    def raise_from_draw(*args, **kwargs):
        raise RuntimeError("operating draw failed")

    monkeypatch.setattr(mod, "draw_operating_balance", raise_from_draw)

    with pytest.raises(RuntimeError, match="operating draw failed"):
        mod.save_cumulative_operating_balance_report_plot(
            output_folder=str(tmp_path),
            filename="operating_balance.png",
            years_to_simulate=[2025],
            net_profit=[0.0],
            funding_gap=[0.0],
            husband=SimpleNamespace(),
            wife=SimpleNamespace(),
            sim_config=SimpleNamespace(),
        )

    assert dummy_figure.fig.events == ["clear"]
    assert dummy_figure.fig.savefig_calls == []


def _taxable_source_rows(taxable_ss):
    rows = []
    for year, amount in zip((2026, 2027, 2028), taxable_ss):
        rows.append({"Year": year, "Taxable RMD": 0.0, "Traditional Withdrawals": 1_000.0, "Emergency Tax-Deferred Withdrawal": 0.0,
                     "Roth Conversions": 0.0, "Taxable HSA Withdrawals": 0.0, "Taxable Social Security": amount})
    return rows


@pytest.mark.parametrize("taxable_ss,expected_labels", [((0.0, 4_500.0, 9_600.0), ["Taxable Social Security", "Traditional Withdrawals"]),
                                                        ((0.0, 0.0, 0.0), ["Traditional Withdrawals"])])
def test_taxable_income_source_plot_includes_taxable_social_security_when_present(tmp_path, monkeypatch, taxable_ss, expected_labels):
    drawn = []

    class InspectedFigure(mod.Figure):
        def savefig(self, *args, **kwargs):
            # The helper clears the figure after saving, so inspect the lines being saved.
            for line in self.axes[0].lines:
                drawn.append((line.get_label(), list(line.get_ydata())))
            super().savefig(*args, **kwargs)

    monkeypatch.setattr(mod, "Figure", InspectedFigure)
    path = mod.save_taxable_income_source_report_plot(str(tmp_path), "sources.png", _taxable_source_rows(taxable_ss))
    assert path == str(tmp_path / "sources.png")
    assert (tmp_path / "sources.png").exists()
    assert [label for label, values in drawn] == expected_labels
    if "Taxable Social Security" in expected_labels:
        assert drawn[0][1] == list(taxable_ss)


@pytest.mark.parametrize("rates,expected", [((0.05, None, 0.10), [5.0, np.nan, 10.0]), ((None, None, None), None)])
def test_effective_rate_plot_leaves_gaps_for_years_without_a_rate(tmp_path, monkeypatch, rates, expected):
    # Years without positive federal AGI have no rate: they are gaps, never zeros.
    drawn, messages = [], []

    class InspectedFigure(mod.Figure):
        def savefig(self, *args, **kwargs):
            for line in self.axes[0].lines:
                drawn.append(list(line.get_ydata()))
            for text in self.axes[0].texts:
                messages.append(text.get_text())
            super().savefig(*args, **kwargs)

    monkeypatch.setattr(mod, "Figure", InspectedFigure)
    rows = []
    for year, rate in zip((2026, 2027, 2028), rates):
        rows.append({"Year": year, "Effective Federal Income Tax Rate": rate})
    path = mod.save_effective_tax_rate_report_plot(str(tmp_path), "rate.png", rows)
    assert Path(path).stat().st_size > 0
    if expected is None:
        assert drawn == [] and messages == ["N/A - No years with positive federal AGI"]
    else:
        assert len(drawn) == 1 and messages == []
        np.testing.assert_allclose(drawn[0], expected, rtol=0, atol=1e-12)


@pytest.mark.parametrize("scale", [1.0, 1_000.0])
def test_fixed_margins_keep_all_report_plot_text_visible(tmp_path, monkeypatch, scale):
    # Billion-dollar balances need the widest tick labels.
    problems, subtitles = {}, {}

    class InspectedFigure(mod.Figure):
        def savefig(self, path, **kwargs):
            name = Path(path).name
            problems[name] = text_layout_problems(self)
            subtitles[name] = [text.get_text() for text in self.texts]
            super().savefig(path, **kwargs)

    monkeypatch.setattr(mod, "Figure", InspectedFigure)
    folder, years = str(tmp_path), np.arange(11)
    growth = np.linspace(900_000.0, 2_400_000.0, 11) * scale
    flow = np.linspace(40_000.0, 190_000.0, 11) * scale
    husband, wife = make_person(age=60, retire_age=65), make_person(age=58, retire_age=62)
    options = dict(years_to_simulate=10, annotate_plots=True, overlay_retirement_age=True, second_person_enabled=True)
    config = make_simulation(**options)
    plot_data = PortfolioPlotData(years=years, percentiles={"median": growth}, raw_total_assets=growth[None, :])
    mod.save_portfolio_projection_report_plot(folder, "portfolio.png", years, plot_data, config, husband=husband, wife=wife)
    for sim_type in ("income_sim", "cashflow_sim"):
        breakdown = {"ss": flow / 2, "withdrawal": flow / 2}
        mod.save_income_projection_report_plot(folder, f"{sim_type}.png", 10, flow, flow, breakdown, flow / 5, flow / 2, husband, wife,
                                               make_simulation(sim_type=sim_type, **options))
    mod.save_cumulative_operating_balance_report_plot(folder, "balance.png", 10, flow, np.zeros(11), husband, wife, config)
    paths = growth * np.linspace(0.4, 1.6, 6)[:, None]
    mod.save_historical_window_highlight_report_plot(folder, "highlight.png", years, paths, np.arange(1960, 1966), [5, 4], [0, 1])
    rows = _taxable_source_rows((0.0, 45_000.0 * scale, 96_000.0 * scale))
    for row in rows:
        row.update({"Federal Income Tax": 50_000.0 * scale, "State Income Tax": 9_000.0 * scale, "Payroll Tax": 8_000.0 * scale,
                    "Total Taxes": 67_000.0 * scale, "Effective Federal Income Tax Rate": 0.25})
    mod.save_tax_by_year_report_plot(folder, "tax.png", rows)
    mod.save_effective_tax_rate_report_plot(folder, "rate.png", rows)
    mod.save_taxable_income_source_report_plot(folder, "sources.png", rows)

    subtitle = ["Start Year: 2026 | Inflation: 0.0%"]
    assert subtitles == {"portfolio.png": [], "income_sim.png": subtitle, "cashflow_sim.png": subtitle, "balance.png": subtitle,
                         "highlight.png": [], "tax.png": [], "rate.png": [], "sources.png": []}
    assert problems == {name: [] for name in subtitles}
