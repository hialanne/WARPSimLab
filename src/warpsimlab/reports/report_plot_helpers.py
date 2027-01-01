# report_plot_helpers.py

import os
from matplotlib.ticker import FuncFormatter
import numpy as np
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg

from src.warpsimlab.plots.plotOperatingBalance import draw_operating_balance
from src.warpsimlab.plots.plotPortfolioProjection import draw_portfolio_projection
from src.warpsimlab.plots.plotYearlyIncome import draw_yearly_income
from src.warpsimlab.plots.portfolioPlotData import PortfolioPlotData

# PNG compression level. 0 = none, 1 = fastest, 6 = default, 9 = maximum.
PNG_COMPRESSION_LEVEL = 3

def _ensure_output_folder(output_folder):
    os.makedirs(output_folder, exist_ok=True)


def save_portfolio_projection_report_plot(
    output_folder,
    filename,
    years_list,
    portfolio_plot_data,
    sim_config,
    husband=None,
    wife=None,
    summary_results=None,
    x_min=None,
    x_max=None,
    y_min=None,
    y_max=None,
    format_axes=None,
):

    """
    Save a portfolio projection plot for report use.

    This function intentionally does not call plt.show().
    Existing interactive plot behavior remains owned by plot_portfolio_projection().
    """
    _ensure_output_folder(output_folder)
    image_path = os.path.join(output_folder, filename)

    fig = Figure(figsize=(14, 8))
    FigureCanvasAgg(fig)
    ax = fig.subplots()

    if summary_results is not None:
        portfolio_plot_data = _build_portfolio_only_plot_data(
            portfolio_plot_data,
            summary_results,
        )

    try:
        draw_portfolio_projection(ax, years_list, portfolio_plot_data, sim_config=sim_config,
                                  annotate_plots=getattr(sim_config, "annotate_plots", False),
                                  sim_rebalance_string=getattr(sim_config, "sim_rebalance", ""),
                                  husband=husband, wife=wife, x_min=x_min, x_max=x_max,
                                  y_min=y_min, y_max=y_max)

        fig.subplots_adjust(left=0.12, right=0.98, bottom=0.09, top=0.94)

        if format_axes is not None:
            format_axes(ax)

        fig.savefig(image_path, dpi=200,
                    pil_kwargs={"compress_level": PNG_COMPRESSION_LEVEL})
                    
        return image_path

    finally:
        fig.clear()


def save_historical_window_highlight_report_plot(output_folder, filename, years_list, total_assets,
                                                 start_years, best_indices, worst_indices, *,
                                                 inflation_mode="real"):
    """
    Save a Historical Window insight plot.

    Background:
        all historical portfolio paths in light gray

    Highlights:
        five strongest historical windows in blue
        five weakest historical windows in red

    Labels:
        historical window start year at the right edge of each highlighted line
    """
    _ensure_output_folder(output_folder)
    image_path = os.path.join(output_folder, filename)

    years_list = np.asarray(years_list)
    total_assets = np.asarray(total_assets, dtype=float)
    start_years = np.asarray(start_years)

    if total_assets.ndim != 2:
        raise ValueError(
            f"Expected total_assets to be 2D, got shape {total_assets.shape}"
        )

    num_paths, num_years = total_assets.shape
    x = years_list[:num_years]

    fig = Figure(figsize=(14, 8))
    FigureCanvasAgg(fig)
    ax = fig.subplots()

    try:
        # Draw all historical paths as context.
        for index in range(num_paths):
            ax.plot(x, total_assets[index, :num_years], color="gray",
                    linewidth=0.9, alpha=0.45, zorder=1)

        labels = {}

        def draw_highlight(indices, color, label):
            for position, index in enumerate(indices):
                if index < 0 or index >= num_paths:
                    continue

                y = total_assets[index, :num_years]

                line_label = None
                if position == 0:
                    line_label = label

                ax.plot(x, y, color=color, linewidth=1.8, alpha=0.95,
                        zorder=3, label=line_label)

                try:
                    label_year = int(start_years[index])
                except (IndexError, TypeError, ValueError):
                    label_year = index

                labels[index] = (float(y[-1]), label_year, color)

        draw_highlight(
            best_indices,
            "blue",
            "Five strongest historical windows",
        )
        draw_highlight(
            worst_indices,
            "red",
            "Five weakest historical windows",
        )

        value_type = "Real" if inflation_mode == "real" else "Nominal"

        ax.set_title(
            f"Strongest and Weakest Historical Windows ({value_type} Dollars)"
        )
        ax.set_xlabel("Years Into Simulation")
        ax.set_ylabel("Portfolio Value ($)")
        ax.grid(True, axis="y", linestyle="--", alpha=0.5)
        ax.set_ylim(bottom=0)

        ax.yaxis.set_major_formatter(
            FuncFormatter(lambda value, _: f"${value:,.0f}")
        )

        ax.legend(loc="upper left")

        # Leave room for right-side start-year labels.
        span = float(x[-1] - x[0])
        if span <= 0:
            span = 1.0
        ax.set_xlim(x[0], x[-1] + 0.12 * span)

        # Separate labels even when several portfolios finish at zero.
        upper = ax.get_ylim()[1]
        gap = upper * 0.04
        lower = gap / 2
        remaining = len(labels)
        for balance, year, color in sorted(labels.values()):
            remaining -= 1
            ceiling = upper - gap * (remaining + 0.5)
            height = balance
            if height < lower:
                height = lower
            if height > ceiling:
                height = ceiling
            lower = height + gap
            ax.plot([x[-1], x[-1] + 0.045 * span], [balance, height], color=color, linewidth=0.7)
            ax.text(x[-1] + 0.05 * span, height, str(year), color=color,
                    fontsize=10, fontweight="bold", va="center", ha="left", zorder=4)
        fig.subplots_adjust(left=0.14, right=0.95, bottom=0.14, top=0.91)

        fig.savefig(image_path, dpi=200, 
                    pil_kwargs={"compress_level": PNG_COMPRESSION_LEVEL})
        return image_path

    finally:
        fig.clear()


def save_income_projection_report_plot(
    output_folder,
    filename,
    years_to_simulate,
    net_profit,
    net_income,
    breakdown,
    taxes,
    expenses,
    husband,
    wife,
    sim_config,
):
    """
    Save an income projection plot for report use.

    This function intentionally does not call plt.show().
    Existing interactive plot behavior remains owned by plot_yearly_income().
    """
    _ensure_output_folder(output_folder)
    image_path = os.path.join(output_folder, filename)

    fig = Figure(figsize=(16, 9))
    FigureCanvasAgg(fig)
    ax = fig.subplots()

    try:
        draw_yearly_income(ax, years_to_simulate, net_profit, net_income, breakdown,
                           taxes, expenses, husband, wife, sim_config)

        fig.savefig(image_path, dpi=200,
                    pil_kwargs={"compress_level": PNG_COMPRESSION_LEVEL})
        return image_path

    finally:
        fig.clear()


def save_cumulative_operating_balance_report_plot(output_folder, filename, years_to_simulate,
                                                  net_profit, funding_gap, husband, wife,
                                                  sim_config):
    """
    Save a cumulative operating balance plot for report use.

    This mirrors run_sim_operating_balance.py packaging:
      - operating_balance[0] = 0
      - operating_balance[t] = sum(net_profit[1..t]) for t >= 1

    This function intentionally does not call plt.show().
    Existing interactive plot behavior remains owned by plot_operating_balance().
    """
    _ensure_output_folder(output_folder)
    image_path = os.path.join(output_folder, filename)

    net_profit = np.array(net_profit, dtype=float)

    operating_balance = np.zeros_like(net_profit, dtype=float)
    if len(net_profit) > 1:
        operating_balance[1:] = np.cumsum(net_profit[1:])

    fig = Figure(figsize=(16, 9))
    FigureCanvasAgg(fig)
    ax = fig.subplots()

    try:
        draw_operating_balance(ax, years_to_simulate, net_profit, operating_balance,
                               funding_gap, husband, wife, sim_config)

        fig.savefig(image_path, dpi=200,
                    pil_kwargs={"compress_level": PNG_COMPRESSION_LEVEL})

        return image_path

    finally:
        fig.clear()

def _build_portfolio_only_plot_data(portfolio_plot_data, summary_results):
    """
    Build report-only portfolio plot data that excludes real estate.

    Portfolio-only includes:
        pre-tax + post-tax + Roth + HSA
    """

    pre_tax_assets = np.array(summary_results["pre_tax_assets"], dtype=float)
    post_tax_assets = np.array(summary_results["post_tax_assets"], dtype=float)

    roth_assets = np.array(
        summary_results.get("roth_assets", np.zeros_like(pre_tax_assets)),
        dtype=float,
    )
    hsa_assets = np.array(
        summary_results.get("hsa_assets", np.zeros_like(pre_tax_assets)),
        dtype=float,
    )

    portfolio_only = pre_tax_assets + post_tax_assets + roth_assets + hsa_assets

    percentiles = dict(portfolio_plot_data.percentiles)
    percentiles["median"] = portfolio_only

    return PortfolioPlotData(
        years=portfolio_plot_data.years,
        percentiles=percentiles,
        total_label="Total Portfolio",
        median_without_fund_expenses=None,
        median_without_taxes=None,
        median_without_taxes_or_fund_expenses=None,
        cash=portfolio_plot_data.cash,
        bonds=portfolio_plot_data.bonds,
        realestate=None,
        pre_tax_assets=pre_tax_assets,
        post_tax_assets=post_tax_assets,
        roth_assets=roth_assets,
        hsa_assets=hsa_assets,
        raw_total_assets=None,
        simulated_shortfall_rate=getattr(
            portfolio_plot_data,
            "simulated_shortfall_rate",
            None,
        ),
    )


def _series_has_values(values):
    return any(abs(value) > 1e-9 for value in values)


def _polish_tax_report_axis(ax):
    ax.figure.subplots_adjust(left=0.14, right=0.98, bottom=0.10, top=0.96)

    ax.title.set_fontsize(16)
    ax.xaxis.label.set_fontsize(13)
    ax.yaxis.label.set_fontsize(13)
    ax.tick_params(axis="both", labelsize=12)


def save_tax_by_year_report_plot(
    output_folder,
    filename,
    yearly_tax_rows,
):
    _ensure_output_folder(output_folder)
    image_path = os.path.join(output_folder, filename)

    years = [row["Year"] for row in yearly_tax_rows]
    federal = [row["Federal Income Tax"] for row in yearly_tax_rows]
    state = [row["State Income Tax"] for row in yearly_tax_rows]
    payroll = [row["Payroll Tax"] for row in yearly_tax_rows]
    total = [row["Total Taxes"] for row in yearly_tax_rows]

    fig = Figure(figsize=(16, 9))
    FigureCanvasAgg(fig)
    ax = fig.subplots()

    try:
        series = [
            ("Federal Income Tax", federal),
            ("State Income Tax", state),
            ("Payroll Tax", payroll),
        ]

        for label, values in series:
            if _series_has_values(values):
                ax.plot(years, values, label=label)

        ax.plot(years, total, label="Total Taxes", linewidth=2)

        ax.set_xlabel("Year")
        ax.set_ylabel("Taxes")
        ax.grid(True, axis="y", linestyle="--", alpha=0.5)
        ax.legend(loc="upper left", fontsize=12)

        ax.yaxis.set_major_formatter(
            FuncFormatter(lambda value, _: f"${value:,.0f}")
        )

        _polish_tax_report_axis(ax)
        
        # Disabled for performance. Check for clipped labels, titles,
        # legends and annotations on Windows, macOS and Linux before release.
        # Restore if automatic margin adjustment is needed.
        # fig.tight_layout()

        fig.savefig(image_path, dpi=200, 
                    pil_kwargs={"compress_level": PNG_COMPRESSION_LEVEL})
        return image_path

    finally:
        fig.clear()


def save_effective_tax_rate_report_plot(
    output_folder,
    filename,
    yearly_tax_rows,
):
    _ensure_output_folder(output_folder)
    image_path = os.path.join(output_folder, filename)

    years = []
    effective_rates = []
    has_rate = False
    for row in yearly_tax_rows:
        years.append(row["Year"])
        rate = row["Effective Federal Income Tax Rate"]
        if rate is None:
            effective_rates.append(float("nan"))
        else:
            effective_rates.append(rate * 100.0)
            has_rate = True

    fig = Figure(figsize=(16, 9))
    FigureCanvasAgg(fig)
    ax = fig.subplots()

    try:
        if has_rate:
            ax.plot(years, effective_rates, linewidth=2, marker="o", markersize=3)
        else:
            ax.text(0.5, 0.5, "N/A - No years with positive federal AGI", ha="center", va="center")
            ax.set_axis_off()

        ax.set_xlabel("Year")
        ax.set_ylabel("Effective Federal Income Tax Rate")
        ax.grid(True, axis="y", linestyle="--", alpha=0.5)

        ax.yaxis.set_major_formatter(
            FuncFormatter(lambda value, _: f"{value:.0f}%")
        )

        _polish_tax_report_axis(ax)

        # Disabled for performance. Check for clipped labels, titles,
        # legends and annotations on Windows, macOS and Linux before release.
        # Restore if automatic margin adjustment is needed.
        # fig.tight_layout()

        fig.savefig(image_path, dpi=200,
                    pil_kwargs={"compress_level": PNG_COMPRESSION_LEVEL})
        return image_path

    finally:
        fig.clear()


def save_taxable_income_source_report_plot(
    output_folder,
    filename,
    yearly_tax_rows,
):
    _ensure_output_folder(output_folder)
    image_path = os.path.join(output_folder, filename)

    years = [row["Year"] for row in yearly_tax_rows]

    rmd = []
    traditional = []
    emergency = []
    roth_conversions = []
    taxable_hsa = []
    taxable_ss = []

    for row in yearly_tax_rows:
        rmd.append(row["Taxable RMD"])
        traditional.append(row["Traditional Withdrawals"])
        emergency.append(row["Emergency Tax-Deferred Withdrawal"])
        roth_conversions.append(row["Roth Conversions"])
        taxable_hsa.append(row["Taxable HSA Withdrawals"])
        taxable_ss.append(row["Taxable Social Security"])

    fig = Figure(figsize=(16, 9))
    FigureCanvasAgg(fig)
    ax = fig.subplots()
    try:
        series = [
            ("Taxable Social Security", taxable_ss),
            ("Taxable RMD", rmd),
            ("Traditional Withdrawals", traditional),
            ("Emergency Tax-Deferred Withdrawals", emergency),
            ("Roth Conversions", roth_conversions),
            ("Taxable HSA Withdrawals", taxable_hsa),
        ]

        for label, values in series:
            if _series_has_values(values):
                ax.plot(years, values, label=label)

        ax.set_xlabel("Year")
        ax.set_ylabel("Amount")
        ax.grid(True, axis="y", linestyle="--", alpha=0.5)

        if ax.lines:
            ax.legend(loc="upper left", fontsize=12)

        ax.yaxis.set_major_formatter(
            FuncFormatter(lambda value, _: f"${value:,.0f}")
        )

        _polish_tax_report_axis(ax)
        
        # Disabled for performance. Check for clipped labels, titles,
        # legends and annotations on Windows, macOS and Linux before release.
        # Restore if automatic margin adjustment is needed.
        # fig.tight_layout()

        fig.savefig(image_path, dpi=200, 
                    pil_kwargs={"compress_level": PNG_COMPRESSION_LEVEL})
        return image_path

    finally:
        fig.clear()

