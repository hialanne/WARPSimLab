# summaryTaxes.py

from tkinter import ttk


def build_taxes_tab(dialog, notebook):
    taxes_tab = ttk.Frame(notebook, padding=(15, 5))
    notebook.add(taxes_tab, text="Taxes")

    results = dialog.results
    body_font = dialog._report_body_font
    bold_font = dialog._report_body_bold_font
    column_indices = dialog._get_display_indices()
    dialog._add_year_headers(taxes_tab, column_indices, dialog._report_header_font)
    row = 1


    def add_row(label, *keys, bold=False, rate=False):
        nonlocal row

        font = body_font
        if bold:
            font = bold_font

        ttk.Label(taxes_tab, text=label, font=font).grid(row=row, column=0, padx=20, pady=1, sticky="w")

        for column, idx in enumerate(column_indices, start=1):
            if rate:
                text = "N/A"
                if dialog.sim_config.calculate_income_taxes:
                    text = f"{results['tax_bracket'][idx]:.0%}"
            else:
                amount = 0.0
                for key in keys:
                    amount += results[key][idx]
                text = f"${round(amount):,}"

            cell = ttk.Label(taxes_tab, text=text, font=font)
            cell.grid(row=row, column=column, padx=20, pady=1, sticky="w")

        row += 1


    def add_separator():
        nonlocal row
        ttk.Separator(taxes_tab, orient="horizontal").grid(row=row, column=0, columnspan=5, sticky="ew", pady=3)
        row += 1


    add_row("Taxable Wages", "wages")
    add_row("Taxable Social Security", "taxable_social_security")
    add_row("Pensions and Annuities", "pensions", "annuities")
    add_row("Taxable RMDs", "taxable_rmd_husband", "taxable_rmd_wife")
    add_row("Other Tax-Deferred Withdrawals", "pre_tax_withdrawals")
    add_row("Roth Conversions", "roth_conversions")
    add_row("Interest Income", "bond_interest", "cash_interest")
    add_row("Qualified Equity Distributions", "qualified_equity_distributions")
    add_row("Other Taxable Income", "taxable_special_income", "hsa_taxable_withdrawals")
    add_row("Federal AGI", "federal_agi", bold=True)
    add_separator()

    add_row("Federal Ordinary Income Tax", "federal_ordinary_tax")
    add_row("Federal Qualified Distribution Tax", "federal_qualified_dividend_tax")
    add_row("State Income Tax", "state_income_tax")
    add_row("Payroll Taxes", "payroll_tax")
    add_row("Total Taxes", "taxes", bold=True)
    add_separator()

    add_row("Federal Marginal Tax Rate", rate=True)

    note_text = (
        "Federal Adjusted Gross Income (AGI) includes taxable income before applicable deductions.\n"
        "Other Taxable Income includes taxable special income and taxable HSA withdrawals.\n"
        "See the Tax Report for detailed federal and state tax calculations."
    )
    note = ttk.Label(taxes_tab, text=note_text, font=body_font, justify="left", width=1)
    note.grid(row=row, column=0, columnspan=5, sticky="ew", pady=(10, 0))


    def wrap_note(event):
        if event.width > 10:
            note.configure(wraplength=event.width - 6)


    note.bind("<Configure>", wrap_note)
    return taxes_tab