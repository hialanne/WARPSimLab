# summaryIncome.py

from tkinter import ttk


def build_income_tab(dialog, notebook):
    income_tab = ttk.Frame(notebook, padding=15)
    notebook.add(income_tab, text="Income")

    body_font = dialog._report_body_font
    bold_font = dialog._report_body_bold_font
    results = dialog.results
    column_indices = dialog._get_display_indices()
    dialog._add_year_headers(income_tab, column_indices, dialog._report_header_font)

    labels = ("Gross Wages", "Social Security", "Pensions and Annuities", "Special Income")
    for row, label in enumerate(labels, start=1):
        ttk.Label(income_tab, text=label, font=body_font).grid(row=row, column=0, padx=20, pady=1, sticky="w")

    ttk.Separator(income_tab, orient="horizontal").grid(row=5, column=0, columnspan=5, sticky="ew", pady=6)
    ttk.Label(income_tab, text="Gross Household Income", font=bold_font).grid(row=6, column=0, padx=20, pady=1, sticky="w")

    for column, idx in enumerate(column_indices, start=1):
        # Report wages before employee pre-tax contributions.
        wages = results["wages"][idx] + results["employee_401k_contributions"][idx]
        wages += results["hsa_employee_contributions"][idx]
        pensions = results["pensions"][idx] + results["annuities"][idx]
        amounts = (wages, results["social_security"][idx], pensions, results["special_income"][idx])

        for row, amount in enumerate(amounts, start=1):
            value = ttk.Label(income_tab, text=f"${round(amount):,}", font=body_font)
            value.grid(row=row, column=column, padx=20, pady=1, sticky="w")

        total = ttk.Label(income_tab, text=f"${round(sum(amounts)):,}", font=bold_font)
        total.grid(row=6, column=column, padx=20, pady=1, sticky="w")

    note_text = (
        "Gross Household Income includes income from outside your investment portfolio, before taxes.\n"
        "Withdrawals, including RMDs, transfer money from your portfolio to your household.\n"
        "Reinvested interest and equity distributions remain in the portfolio."
    )
    ttk.Label(income_tab, text=note_text, font=body_font, justify="left").grid(
        row=7, column=0, columnspan=5, sticky="w", pady=(15, 10)
    )

    return income_tab