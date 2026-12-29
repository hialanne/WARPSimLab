# summaryOverview.py

import numpy as np
from tkinter import ttk
from src.warpsimlab.gui.gui_utils import WITHDRAWAL_MODE_LABELS

def build_summary_tab(dialog, notebook):
    header_font = dialog._report_header_font
    body_font = dialog._report_body_font
    body_font_bold = dialog._report_body_bold_font

    r = dialog.results


    def fmt(value):
        return f"${round(value):,}"


    def fmt_pct(value):
        if value is None:
            return "N/A"
        return f"{value:.1f}%"


    def funding_gap_color(value):
        if round(value) > 0:
            return "red"
        return None

    summary_tab = ttk.Frame(notebook, padding=15)
    notebook.add(summary_tab, text="Summary")

    totals_frame = ttk.Frame(summary_tab, padding=10)
    totals_frame.grid(row=0, column=0, sticky="nsew")

    ttk.Label(totals_frame, text="Simulation Results", font=header_font).pack(anchor="w", pady=(0, 8))

    roth_assets = np.array(r.get("roth_assets", np.zeros_like(r["pre_tax_assets"])))
    hsa_assets = np.array(r.get("hsa_assets", np.zeros_like(r["pre_tax_assets"])))

    total_portfolio = (
        np.array(r["pre_tax_assets"])
        + np.array(r["post_tax_assets"])
        + roth_assets
        + hsa_assets
    )


    def add_total_label(label, value, color_fn=None, bold=False):
        if bold:
            value_font = body_font_bold
        else:
            value_font = body_font

        label_args = {"text": f"{label}{fmt(value)}", "font": value_font}

        if color_fn:
            color = color_fn(value)
            if color:
                label_args["foreground"] = color

        ttk.Label(totals_frame, **label_args).pack(anchor="w", pady=2)


    add_total_label("Portfolio Start:          ", total_portfolio[0])
    add_total_label("Portfolio End:            ", total_portfolio[-1])
    add_total_label("Maximum Portfolio:        ", np.max(total_portfolio))
    add_total_label("Minimum Portfolio:        ", np.min(total_portfolio))

    ttk.Separator(totals_frame, orient="horizontal").pack(fill="x", pady=4)
    ttk.Label(totals_frame, text="", font=body_font).pack(pady=6)

    ttk.Label(totals_frame, text="Lifetime Financial Activity", font=header_font).pack(anchor="w", pady=(0, 8))

    add_total_label("Taxes:                    ", np.sum(r["taxes"]))
    add_total_label("Medicare and IRMAA:       ", np.sum(r["medicare_cost"]) + np.sum(r["irmaa"]))
    add_total_label("Fund Expenses:            ", np.sum(r["fund_expenses"]))

    lifetime_gap = np.sum(r["funding_gap"])
    add_total_label("Funding Gap:              ", lifetime_gap, color_fn=funding_gap_color, bold=True)

    if round(lifetime_gap) > 0:
        for idx, gap in enumerate(r["funding_gap"]):
            if round(gap) > 0:
                first_year = int(r["year"][idx])
                text = f"First Funding Gap Year:   {first_year}"
                ttk.Label(totals_frame, text=text, font=body_font_bold, foreground="red").pack(anchor="w", pady=2)
                break

    ttk.Separator(totals_frame, orient="horizontal").pack(fill="x", pady=4)
    ttk.Label(totals_frame, text="", font=body_font).pack(pady=6)

    ttk.Label(totals_frame, text="Monte Carlo Risk", font=header_font).pack(anchor="w", pady=(0, 8))
    depletion = fmt_pct(r.get("simulated_shortfall_rate"))
    ttk.Label(totals_frame, text=f"Portfolio Depletion:      {depletion}", font=body_font).pack(anchor="w", pady=2)

    inputs_frame = ttk.Frame(summary_tab, padding=10)
    inputs_frame.grid(row=0, column=1, sticky="nsew")

    ttk.Label(inputs_frame, text="Simulation Inputs / Assumptions", font=header_font).pack(
        anchor="w", pady=(0, 8)
    )


    def add_input_label(label, value):
        ttk.Label(inputs_frame, text=f"{label}{value}", font=body_font).pack(anchor="w", pady=2)


    def add_empty_space(label):
        ttk.Label(inputs_frame, text=label, font=body_font).pack(anchor="w", pady=2)


    def age_sex_text(person):
        sex = getattr(person, "sex", None)

        if sex is None:
            sex = "N/A"
        else:
            sex = sex.capitalize()

        return f"{person.age} / {sex}"


    def death_age_text(person):
        death_age = getattr(person, "modeled_death_age", None)
        if death_age is None:
            return "Not Modeled"
        return str(death_age)


    effective_years = len(r["year"]) - 1
    effective_end_year = int(r["year"][-1])

    add_input_label("Effective Modeled Years: ", effective_years)
    add_input_label("Effective End Year:      ", effective_end_year)

    ttk.Separator(inputs_frame, orient="horizontal").pack(fill="x", pady=4)

    add_input_label("Your Age at Start / Sex: ", age_sex_text(dialog.husband))
    add_input_label("Your Retirement Age:     ", dialog.husband.retire_age)
    add_input_label("Your Modeled Death:      ", death_age_text(dialog.husband))

    if dialog.sim_config.second_person_enabled:
        add_input_label("Spouse Age at Start / Sex: ", age_sex_text(dialog.wife))
        add_input_label("Spouse's Retirement Age: ", dialog.wife.retire_age)
        add_input_label("Spouse's Modeled Death:  ", death_age_text(dialog.wife))
    else:
        add_empty_space("                ")
        add_empty_space("    ")
        add_empty_space("    ")

    ttk.Separator(inputs_frame, orient="horizontal").pack(fill="x", pady=4)
    if not dialog.sim_config.always_use_expense_mode:
        strategy = dialog.sim_config.retirement_withdraw_mode
        add_input_label("Withdrawal Strategy:     ", WITHDRAWAL_MODE_LABELS[strategy])

        if strategy in ("Percentage", "Percentage + Inflation"):
            add_input_label("Initial Withdrawal Rate: ", f"{dialog.sim_config.retirement_withdraw_pct:.2f}%")
        elif strategy in ("Fixed Dollar Amount", "Fixed Dollar Amount + Inflation"):
            add_input_label("Fixed Withdrawal Amount: ", fmt(dialog.sim_config.retirement_withdraw_dollars))

        ttk.Separator(inputs_frame, orient="horizontal").pack(fill="x", pady=4)

    statistics = dialog.sim_config.market_period_selection["statistics"]
    inflation = statistics["inflation"]["geometric_mean"] + dialog.sim_config.inflation_delta * 100.0

    add_input_label("Expected Annual Stock Return:    ", f"{statistics['equities']['geometric_mean']:.2f}%")
    add_input_label("Expected Annual Bond Return:     ", f"{statistics['bonds']['geometric_mean']:.2f}%")
    add_input_label("Expected Annual Cash Return:     ", f"{statistics['cash']['geometric_mean']:.2f}%")
    add_input_label("Expected Inflation Rate:         ", f"{inflation:.2f}%")

    ttk.Separator(inputs_frame, orient="horizontal").pack(fill="x", pady=4)

    add_input_label("Fund Expense Rate:               ", f"{dialog.sim_config.fund_expense * 100:.2f}%")

    summary_text = (
        "Lifetime totals cover the modeled years. A funding gap means available assets could not fully cover\n"
        "expenses, scheduled withdrawals or mandatory costs.\n"
        "Portfolio depletion is the percentage of Monte Carlo runs in which the financial portfolio fell to $0."
    )

    ttk.Label(summary_tab, text=summary_text, font=body_font, justify="left").grid(
        row=1, column=0, columnspan=2, sticky="w", pady=(20, 0)
    )

    summary_tab.columnconfigure(0, weight=1)
    summary_tab.columnconfigure(1, weight=1)

    return summary_tab