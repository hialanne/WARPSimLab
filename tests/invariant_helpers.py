"""Real mixed-account cases and strict accounting comparisons for invariants."""

import numpy as np

from tests.architectural_helpers import make_execution_case


ACCOUNT_COMPONENTS = {
    "pre_tax_assets": ("pre_tax_equity", "pre_tax_bonds", "pre_tax_cash"),
    "post_tax_assets": ("post_tax_equity", "post_tax_bonds", "post_tax_cash"),
    "roth_assets": ("roth_equity", "roth_bonds", "roth_cash"),
    "hsa_assets": ("hsa_equity", "hsa_bonds", "hsa_cash"),
}


def assert_money_equal(actual, expected, label=""):
    np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-7, err_msg=label)


def accounting_case(*, expense_mode=True, market="fixed", balance_scale=1.0, **overrides):
    values = dict(
        always_use_expense_mode=expense_mode, overlay_profit_loss=False,
        results_mode="fill" if market == "fixed" else "risk_analysis",
        risk_analysis_mode="historical_windows" if market == "historical" else "monte_carlo",
        historical_window_start_year=2000 if market == "historical" else None,
        historical_window_stop_year=2002 if market == "historical" else None,
    )
    values.update(overrides)
    case = make_execution_case(**values)
    for name in ("husband_portfolio", "wife_portfolio"):
        portfolio = case[name]
        for field, value in vars(portfolio).items():
            setattr(portfolio, field, value * balance_scale)
    return case


def reference_taxable_social_security(provisional_income, gross_social_security, filing_status_single):
    """Taxable benefits by IRS Publication 915 Worksheet 1, written from the publication rather than production.

    Accepts equal-shaped arrays (or scalars) and evaluates each element. Thresholds are the statutory fixed nominal
    amounts: Single 25,000 / 34,000 and married filing jointly 32,000 / 44,000.
    """
    provisional_income = np.asarray(provisional_income, dtype=float)
    gross_social_security = np.asarray(gross_social_security, dtype=float)
    filing_status_single = np.asarray(filing_status_single, dtype=bool)
    taxable = np.zeros(provisional_income.shape)
    for index in np.ndindex(provisional_income.shape):
        income = provisional_income[index]
        benefits = gross_social_security[index]
        if filing_status_single[index]:
            base, adjusted_base = 25_000.0, 34_000.0
        else:
            base, adjusted_base = 32_000.0, 44_000.0
        if benefits <= 0.0 or income <= base:
            continue
        if income <= adjusted_base:
            amount = 0.5 * (income - base)
            if amount > 0.5 * benefits:
                amount = 0.5 * benefits
            taxable[index] = amount
            continue
        first_tier = 0.5 * (adjusted_base - base)
        if first_tier > 0.5 * benefits:
            first_tier = 0.5 * benefits
        amount = first_tier + 0.85 * (income - adjusted_base)
        if amount > 0.85 * benefits:
            amount = 0.85 * benefits
        taxable[index] = amount
    return taxable
