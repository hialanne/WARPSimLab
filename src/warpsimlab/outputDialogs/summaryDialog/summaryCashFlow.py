# summaryCashFlow.py

from tkinter import ttk

from src.warpsimlab.sim.engines.withdrawalEngine import use_expenses_this_year


def build_cash_flow_tab(dialog, notebook):
    cash_flow_tab = ttk.Frame(notebook, padding=(15, 5))
    notebook.add(cash_flow_tab, text="Cash Flow")

    body_font = dialog._report_body_font
    bold_font = dialog._report_body_bold_font
    r = dialog.results
    column_indices = dialog._get_display_indices()
    dialog._add_year_headers(cash_flow_tab, column_indices, dialog._report_header_font)
    row = 1

    def add_row(label, values, bold=False, gap=False):
        nonlocal row

        font = body_font
        if bold:
            font = bold_font
        ttk.Label(cash_flow_tab, text=label, font=font).grid(row=row, column=0, padx=20, pady=1, sticky="w")

        for column, idx in enumerate(column_indices, start=1):
            amount = values[idx]
            text = "-"
            if amount is not None:
                text = f"${round(amount):,}"

            cell = ttk.Label(cash_flow_tab, text=text, font=font)
            if gap and round(amount) > 0:
                cell.configure(foreground="red")
            cell.grid(row=row, column=column, padx=20, pady=1, sticky="w")

        row += 1

    def add_separator():
        nonlocal row
        ttk.Separator(cash_flow_tab, orient="horizontal").grid(row=row, column=0, columnspan=5, sticky="ew", pady=3)
        row += 1

    total_income = {}
    employee_contributions = {}
    net_household_income = {}
    returned_to_savings = {}

    for idx in column_indices:
        cash_income = r["wages"][idx] + r["social_security"][idx] + r["special_income"][idx]
        cash_income += r["pensions"][idx] + r["annuities"][idx]
        employee_contributions[idx] = r["employee_401k_contributions"][idx] + r["hsa_employee_contributions"][idx]
        total_income[idx] = cash_income + employee_contributions[idx]
        net_household_income[idx] = cash_income + r["rmd"][idx] - r["taxes"][idx]

        # Qualified HSA payments cover expenses already included in Net Cash Flow.
        surplus = r["net_cash_flow"][idx] + r["hsa_qualified_withdrawals"][idx]
        if surplus < 0.0:
            surplus = 0.0
        returned_to_savings[idx] = surplus

    if dialog.sim_config.always_use_expense_mode:
        add_row("Total Income", total_income, bold=True)
        add_row("Employee 401(k) / IRA Contributions", r["employee_401k_contributions"])
        add_row("Employee HSA Contributions", r["hsa_employee_contributions"])
        add_row("Cash RMDs", r["rmd"])
        add_row("Taxes", r["taxes"])
        add_separator()

        add_row("Net Household Income", net_household_income, bold=True)
        add_row("Roth IRA Contributions", r["roth_ira_contributions"])
        add_row("Workplace Roth Contributions", r["roth_workplace_contributions"])
        add_row("Medicare", r["medicare_cost"])
        add_row("IRMAA", r["irmaa"])
        add_row("Household Expenses", r["expenses"])
        add_separator()

        add_row("Net Cash Flow", r["net_cash_flow"], bold=True)
        add_row("Qualified HSA Withdrawals", r["hsa_qualified_withdrawals"])
        add_row("Additional Asset Funding", r["cash_flow_shortfall"])
        add_row("Returned to Savings", returned_to_savings)

        note_text = (
            "Negative Net Cash Flow shows how much the household needs from savings, investments or real estate.\n"
            "The Funding Gap shows how much remains unpaid after using available assets."
        )
    else:
        scheduled = {}
        charity = {}
        other_withdrawals = {}
        tax_funding = {}
        roth_contributions = {}
        medicare = {}
        expenses = {}
        expense_cash_flow = {}
        expense_funding = {}
        spending = {}

        has_expense_years = False
        for idx in column_indices:
            charity[idx] = r["qcd_husband"][idx] + r["qcd_wife"][idx]
            roth_contributions[idx] = r["roth_ira_contributions"][idx] + r["roth_workplace_contributions"][idx]
            medicare[idx] = r["medicare_cost"][idx] + r["irmaa"][idx]

            use_expenses = use_expenses_this_year(dialog.sim_config, dialog.husband, dialog.wife, idx,
                                                  r["husband_alive"][idx], r["wife_alive"][idx])
            if use_expenses:
                has_expense_years = True
                scheduled[idx] = None
                other_withdrawals[idx] = None
                tax_funding[idx] = None
                expenses[idx] = r["expenses"][idx]
                expense_cash_flow[idx] = r["net_cash_flow"][idx]
                expense_funding[idx] = r["cash_flow_shortfall"][idx] + r["hsa_qualified_withdrawals"][idx]
                spending[idx] = None
            else:
                scheduled[idx] = r["scheduled_withdrawal"][idx]
                # The core excludes cash redirected to Roth contributions from withdrawal cash.
                other_withdrawals[idx] = r["withdrawal"][idx] + roth_contributions[idx]
                tax_funding[idx] = r["tax_funding_withdrawal"][idx]
                expenses[idx] = None
                expense_cash_flow[idx] = None
                expense_funding[idx] = None
                returned_to_savings[idx] = r["reinvested_rmd"][idx]
                spending[idx] = r["net_cash_flow"][idx]
                if spending[idx] < 0.0:
                    spending[idx] = 0.0

        add_row("Scheduled Withdrawal", scheduled, bold=True)
        add_row("Qualified Charitable Distributions", charity)
        add_separator()

        add_row("Total Income", total_income, bold=True)
        add_row("Cash RMDs", r["rmd"])
        add_row("Other Withdrawals and Asset Sales", other_withdrawals)
        add_row("Extra Withdrawals for Taxes", tax_funding)
        add_row("Employee 401(k) / IRA and HSA", employee_contributions)
        add_row("Roth Contributions", roth_contributions)
        add_row("Taxes", r["taxes"])
        add_row("Medicare and IRMAA", medicare)
        add_separator()

        if has_expense_years:
            add_row("Household Expenses", expenses)
            add_row("Net Cash Flow Before Retirement", expense_cash_flow, bold=True)
            add_row("Asset Funding Including HSA", expense_funding)
            add_row("Returned to Savings", returned_to_savings)
        else:
            add_row("Reinvested RMDs", returned_to_savings)
        add_row("Available for Spending", spending, bold=True)

        note_text = (
            "Before retirement, expenses determine asset funding. A dash means the row does not apply.\n"
            "In retirement, QCDs count toward the schedule. Excess RMD cash returns to savings."
        )

    add_separator()
    add_row("Funding Gap", r["funding_gap"], bold=True, gap=True)

    ttk.Label(cash_flow_tab, text="\n" + note_text, font=body_font, justify="left").grid(
        row=row, column=0, columnspan=5, sticky="w"
    )
    return cash_flow_tab