# plotOperatingBalance.py

import numpy as np
import matplotlib.ticker as mticker
from matplotlib.patches import Patch
from src.warpsimlab.plots.plotUtils import show_interactive_plot


def _plot_retirement_age_overlay(ax, husband, wife, years_to_simulate, sim_config, plot_func_container):
    if not (getattr(sim_config, "overlay_retirement_age", False) and husband is not None):
        return

    if getattr(sim_config, "second_person_enabled", False) and wife is not None:
        retirement_index = max(husband.retire_age - husband.age, wife.retire_age - wife.age)
    else:
        retirement_index = husband.retire_age - husband.age

    retirement_index = min(max(retirement_index, 0), years_to_simulate)

    ax.axvline(
        x=retirement_index,
        color="black",
        linewidth=2,
        linestyle="-",
        zorder=3
    )

    import matplotlib.lines as mlines
    retirement_line = mlines.Line2D([], [], color="black", linewidth=2, linestyle="-", label="Retirement Year")

    if not hasattr(plot_func_container, "_extra_handles"):
        plot_func_container._extra_handles = []
    plot_func_container._extra_handles.append(retirement_line)


def draw_operating_balance(
    ax,
    years_to_simulate,
    net_profit,
    operating_balance,
    portfolio_value,   # NEW
    husband,
    wife,
    sim_config
):

    """
    Bars for cumulative operating balance (year 0 = 0, then accumulates),
    in the general style of plotYearlyIncome.
    """

    x = np.arange(years_to_simulate + 1)

    # X-axis tick spacing (same logic)
    if years_to_simulate <= 10:
        step = 1
    elif years_to_simulate <= 20:
        step = 2
    elif years_to_simulate <= 50:
        step = 5
    else:
        step = 10
    ax.set_xticks(np.arange(0, years_to_simulate + 1, step))

    operating_balance = np.array(operating_balance)

    portfolio_value = np.array(portfolio_value, dtype=float)

    # Guard against any mismatch (defensive)
    n = min(len(operating_balance), len(portfolio_value))
    operating_balance = operating_balance[:n]
    portfolio_value = portfolio_value[:n]
    x = x[:n]

    # Bars: operating balance (3-state color)
    # Blue: operating_balance >= 0
    # Orange: operating_balance < 0 and deficit is covered by portfolio_value
    # Red: operating_balance < 0 and deficit exceeds portfolio_value
    colors = []
    for ob, pv in zip(operating_balance, portfolio_value):
        if ob >= 0:
            colors.append("skyblue")
        else:
            deficit = -ob
            colors.append("orange" if pv >= deficit else "red")

    ax.bar(
        x,
        operating_balance,
        color=colors
    )

    # Optional: a zero baseline helps interpret negatives
    ax.axhline(0, color="black", linewidth=1)

    # Retirement overlay (easy / already implemented)
    _plot_retirement_age_overlay(ax, husband, wife, years_to_simulate, sim_config, plot_operating_balance)

    if sim_config.always_use_expense_mode:
        spending_mode = "Expense Mode"
    else:
        spending_mode = "Withdrawal Mode"

    if sim_config.inflation_mode == "real":
        value_type = "Real"
    else:
        value_type = "Nominal"

    ax.set_title(f"Cumulative Operating Balance  ({spending_mode} - {value_type})", pad=20)

    subtitle_text = "Running total of modeled household net cash flow.\nExcludes investment returns."

    ax.text(
        0.5,
        0.98,
        subtitle_text,
        transform=ax.transAxes,
        ha="center",
        va="top",
        fontsize=10,
        bbox=dict(
            boxstyle="round,pad=0.3",
            facecolor="white",
            edgecolor="none",
            alpha=0.7
        ),
        zorder=5
    )

    ax.set_xlabel("Year")
    ax.set_ylabel("Amount ($)")

    inflation = sim_config.market_period_selection["statistics"]["inflation"]["geometric_mean"]
    inflation += sim_config.inflation_delta * 100.0

    subtitle_text = f"Start Year: {sim_config.start_year} | Inflation: {inflation:.1f}%"

    ax.figure.text(0.5, 0.02, subtitle_text, ha="center", fontsize=10)
    ax.figure.subplots_adjust(left=0.12, right=0.98, bottom=0.15, top=0.91)

    ax.grid(True, axis="y", linestyle="--", alpha=0.7)

    handles = [
        Patch(facecolor="skyblue", edgecolor="skyblue", label="Operating Balance (Positive)"),
        Patch(facecolor="orange", edgecolor="orange", label="Operating Balance (Negative, Covered)"),
        Patch(
            facecolor="red",
            edgecolor="red",
            label="Deficit Exceeds Portfolio\nSimulated cumulative Cash Flow deficit"
        ),
    ]

    # Append retirement proxy line if it exists
    if hasattr(plot_operating_balance, "_extra_handles"):
        handles.extend(plot_operating_balance._extra_handles)
        del plot_operating_balance._extra_handles

    ax.legend(handles=handles, loc="upper left")

    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{int(v):,}"))

    # Disabled for performance. Check for clipped labels, titles,
    # legends and annotations on Windows, macOS and Linux before release.
    # Restore if automatic margin adjustment is needed.
    # ax.figure.tight_layout()


def plot_operating_balance(years_to_simulate, net_profit, operating_balance, portfolio_value,
                           husband, wife, sim_config, *, root=None):

    show_interactive_plot(
        root, (12, 6), draw_operating_balance,
        years_to_simulate, net_profit, operating_balance, portfolio_value,
        husband, wife, sim_config)