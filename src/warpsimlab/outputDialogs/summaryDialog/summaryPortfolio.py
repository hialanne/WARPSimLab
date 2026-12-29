# summaryPortfolio.py

import numpy as np
from tkinter import ttk


def build_portfolio_tab(dialog, notebook):
    portfolio_tab = ttk.Frame(notebook, padding=15)
    notebook.add(portfolio_tab, text="Portfolio")

    header_font = dialog._report_header_font
    body_font = dialog._report_body_font
    body_total_font = dialog._report_body_bold_font

    r = dialog.results

    def fmt(value):
        return f"${value:,.0f}"


    p_left = ttk.Frame(portfolio_tab, padding=10)
    p_left.grid(row=1, column=0, sticky="nsew")

    p_middle = ttk.Frame(portfolio_tab, padding=10)
    p_middle.grid(row=1, column=1, sticky="nsew")

    p_right = ttk.Frame(portfolio_tab, padding=10)
    p_right.grid(row=1, column=2, sticky="nsew")

    portfolio_tab.columnconfigure(0, weight=1)
    portfolio_tab.columnconfigure(1, weight=1)
    portfolio_tab.columnconfigure(2, weight=1)

    def add_portfolio_section(frame, year_idx, activity_idx, title):
        if title:
            ttk.Label(frame, text=title, font=header_font).pack(anchor="w", pady=(0, 8))

        year = int(r["year"][year_idx])

        ttk.Label(frame, text=f"Portfolio Value in {year}", font=header_font).pack(anchor="w")
        ttk.Label(frame, text="", font=body_font).pack(anchor="w")

        ttk.Label(
            frame,
            text=f"{'Tax-Deferred Assets:':<21}{fmt(r['pre_tax_assets'][year_idx])}",
            font=body_font
        ).pack(anchor="w", pady=1)

        ttk.Label(
            frame,
            text=f"{'Taxable Assets:':<21}{fmt(r['post_tax_assets'][year_idx])}",
            font=body_font
        ).pack(anchor="w", pady=1)

        roth_assets = r.get("roth_assets", np.zeros_like(r["pre_tax_assets"]))
        hsa_assets = r.get("hsa_assets", np.zeros_like(r["pre_tax_assets"]))

        ttk.Label(frame, text=f"{'Roth Assets:':<21}{fmt(roth_assets[year_idx])}", font=body_font).pack(
            anchor="w", pady=1
        )
        ttk.Label(frame, text=f"{'HSA Assets:':<21}{fmt(hsa_assets[year_idx])}", font=body_font).pack(
            anchor="w", pady=1
        )

        ttk.Separator(frame, orient="horizontal").pack(fill="x", pady=4)

        total_portfolio = (
            r["pre_tax_assets"][year_idx]
            + r["post_tax_assets"][year_idx]
            + roth_assets[year_idx]
            + hsa_assets[year_idx]
        )

        label_args = {"text": f"{'Total Portfolio:':<21}{fmt(total_portfolio)}", "font": body_total_font}

        if total_portfolio == 0:
            label_args["foreground"] = "red"

        ttk.Label(frame, **label_args).pack(anchor="w", pady=1)
        ttk.Label(frame, text="", font=body_font).pack(anchor="w")

        ttk.Label(
            frame,
            text=f"{'Real Estate:':<21}{fmt(r['real_estate'][year_idx])}",
            font=body_font
        ).pack(anchor="w", pady=1)

        ttk.Separator(frame, orient="horizontal").pack(fill="x", pady=4)

        label_args = {"text": f"{'Total Assets:':<21}{fmt(r['total_assets'][year_idx])}", "font": body_total_font}

        if r["total_assets"][year_idx] == 0:
            label_args["foreground"] = "red"

        ttk.Label(frame, **label_args).pack(anchor="w", pady=1)
        ttk.Separator(frame, orient="horizontal").pack(fill="x", pady=4)

        ttk.Label(frame, text="", font=body_font).pack(anchor="w")
        heading = "Annual Portfolio Activity"
        if activity_idx > 0:
            heading += f" ({int(r['year'][activity_idx])})"
        ttk.Label(frame, text=heading, font=header_font).pack(anchor="w")
        ttk.Label(frame, text="", font=body_font).pack(anchor="w")

        activity = (
            ("Gains/Losses:", "investment_gains"),
            ("Fund Expenses:", "fund_expenses"),
            ("Deposits:", "portfolio_deposits"),
            ("Withdrawals:", "portfolio_withdrawals"),
        )

        for label, key in activity:
            amount = "-"
            if activity_idx > 0:
                amount = fmt(r[key][activity_idx])
            ttk.Label(frame, text=f"{label:<21}{amount}", font=body_font).pack(anchor="w", pady=1)

    last = dialog.last_operating_index
    if dialog.compare_retirement:
        middle = dialog.retirement_index
        middle_title = "Retirement"
    else:
        middle = (last + 1) // 2
        middle_title = "Mid-Simulation"

    first = 0
    if last > 0:
        first = 1

    add_portfolio_section(p_left, 0, first, "Start of Simulation")
    add_portfolio_section(p_middle, middle, middle, middle_title)
    add_portfolio_section(p_right, len(r["year"]) - 1, last, "End of Simulation")

    if dialog.sim_config.inflation_mode == "real":
        summary_text = "All amounts are adjusted for inflation and shown in the purchasing power of the simulation's starting year."
    else:
        summary_text = "All dollar amounts are shown in the dollars of the year displayed, without inflation adjustment."

    if dialog.compare_retirement:
        summary_text += "\nRetirement year is the later of your or your spouse's retirement year, if applicable."

    ttk.Label(portfolio_tab, text=summary_text, font=body_font, justify="left").grid(
        row=2, column=0, columnspan=3, sticky="w", pady=(15, 0)
    )

    return portfolio_tab

