"""Legacy 2026 federal, QCD and Medicare parameters in force when the numerical references were approved.

The values are transcribed from the hardcoded pre-Block-A engine constants (taxEngine, withdrawalEngine and
medicareEngine before externalization), which the Block A dataset version 1.0 reproduced without intended numerical
changes. Pinning them in the engines' module attributes lets the approved references verify that the externalized
data path and renamed run-context fields (Block A) preserve the approved numerical behavior, separately from the
deliberate 2027 data update (Block B). These values are historical test inputs, not current tax law.

Each parameter is pinned in the module that owns it and from which production reads it at call time: federal tax and
payroll data in taxFedEngine (taxEngine reads them as taxFedEngine attributes), QCD data in withdrawalEngine and Medicare
data in medicareEngine. State tax data was not changed by Block B; the C1 replacement of the schema 1 state rules is
pinned separately (legacy_schema1_state_tax). Pinning a copy held by another
module would succeed silently without reaching the calculation, so test_legacy_financial_data.py verifies the pin through
the prepared year caches and calculations rather than through the patched attributes.

The approved behavior pins that follow restore calculation rules changed after approval: full federal inclusion of
Social Security benefits, the pre-CF-02 Percentage + Inflation withdrawal base, the pre-SURV-01 couple deposits, the
pre-C1 schema 1 state income tax and the IRMAA threshold rounding removed in 4.7.0.
"""

from contextlib import ExitStack
from math import inf
from unittest.mock import patch

from src.warpsimlab.sim import run_sim_core
from src.warpsimlab.sim.engines import (
    medicareEngine, portfolioEngine, taxEngine, taxFedEngine, taxStateEngine, withdrawalEngine,
)


LEGACY_TAX_BASE_YEAR = 2026

LEGACY_FEDERAL_ORDINARY_TAX_TABLES = {
    "Single": (16100, ((12400, 0.10), (50400, 0.12), (105700, 0.22), (201775, 0.24), (256225, 0.32), (640600, 0.35), (inf, 0.37))),
    "Other": (32200, ((24800, 0.10), (100800, 0.12), (211400, 0.22), (403550, 0.24), (512450, 0.32), (768700, 0.35), (inf, 0.37))),
}

# The legacy preferential thresholds were stale (published 2025 values); Block B corrected them with the 2027 update.
LEGACY_FEDERAL_QUALIFIED_DIVIDEND_TAX_TABLES = {
    "Single": (16100, ((48350, 0.00), (533400, 0.15), (inf, 0.20))),
    "Other": (32200, ((96700, 0.00), (600050, 0.15), (inf, 0.20))),
}

# The approved references predate the additional standard deduction for age 65 (federal dataset 1.3).
LEGACY_FEDERAL_ADDITIONAL_DEDUCTION_AGE_65 = {"Single": 0, "Other": 0}

LEGACY_SOCIAL_SECURITY_WAGE_BASE = 184_500.0
LEGACY_QCD_ANNUAL_LIMIT = 111_000.0

LEGACY_IRMAA_BASE_YEAR = 2026
LEGACY_IRMAA_THRESHOLDS = {
    "Single": (109000.0, 137000.0, 171000.0, 205000.0, 500000.0),
    "Other": (218000.0, 274000.0, 342000.0, 410000.0, 750000.0),
}
LEGACY_PART_B_STANDARD_MONTHLY = 202.90
LEGACY_PART_D_IRMAA_MONTHLY = (0.0, 14.50, 37.50, 60.40, 83.30, 91.00)
# Unchanged by Block B; pinned so the legacy context is complete.
LEGACY_PART_B_IRMAA_MULTIPLIERS = (0.0, 0.4, 1.0, 1.6, 2.2, 2.4)
LEGACY_IRMAA_TOP_THRESHOLD_FROZEN_THROUGH_YEAR = 2027

# Schema 1 state data (us_state_tax.json before C1) for the only state the approved references use: Colorado taxed
# nonnegative ordinary income plus qualified dividends at a flat, unscaled 4.4%.
LEGACY_SCHEMA1_FLAT_STATE_RATES = {"CO": 0.044}


def legacy_2026_financial_data():
    """Context manager that pins every Block B-updated engine parameter, and the later age 65 deduction, to its approved
    2026 value."""
    stack = ExitStack()
    stack.enter_context(patch.multiple(
        taxFedEngine, TAX_BASE_YEAR=LEGACY_TAX_BASE_YEAR, SOCIAL_SECURITY_WAGE_BASE=LEGACY_SOCIAL_SECURITY_WAGE_BASE,
        FEDERAL_ORDINARY_TAX_TABLES=LEGACY_FEDERAL_ORDINARY_TAX_TABLES,
        FEDERAL_QUALIFIED_DIVIDEND_TAX_TABLES=LEGACY_FEDERAL_QUALIFIED_DIVIDEND_TAX_TABLES,
        FEDERAL_ADDITIONAL_DEDUCTION_AGE_65=LEGACY_FEDERAL_ADDITIONAL_DEDUCTION_AGE_65))
    stack.enter_context(patch.multiple(withdrawalEngine, QCD_ANNUAL_LIMIT=LEGACY_QCD_ANNUAL_LIMIT, QCD_BASE_YEAR=LEGACY_TAX_BASE_YEAR))
    stack.enter_context(patch.multiple(
        medicareEngine, IRMAA_BASE_YEAR=LEGACY_IRMAA_BASE_YEAR, IRMAA_THRESHOLDS=LEGACY_IRMAA_THRESHOLDS,
        PART_B_STANDARD_MONTHLY=LEGACY_PART_B_STANDARD_MONTHLY, PART_D_IRMAA_MONTHLY=LEGACY_PART_D_IRMAA_MONTHLY,
        PART_B_IRMAA_MULTIPLIERS=LEGACY_PART_B_IRMAA_MULTIPLIERS,
        IRMAA_TOP_THRESHOLD_FROZEN_THROUGH_YEAR=LEGACY_IRMAA_TOP_THRESHOLD_FROZEN_THROUGH_YEAR))
    return stack


def _full_social_security_inclusion(ordinary_income, qualified_equity_distributions, gross_social_security,
                                    tax_exempt_interest, year_cache):
    """Approved pre-4.7.0 federal treatment: every dollar of gross Social Security is federal ordinary income."""
    return ordinary_income, gross_social_security


def legacy_full_social_security_inclusion():
    """Context manager that restores the full federal inclusion of gross Social Security in force when the numerical
    references were approved.

    The core and the combined tax engine both call calculate_federal_ordinary_income through the taxEngine module
    namespace, so the pin replaces it there (and in taxFedEngine for completeness). Federal ordinary income, AGI and
    MAGI then include gross benefits, as before provisional-income taxation; state taxation never changed.
    """
    stack = ExitStack()
    stack.enter_context(patch.object(taxEngine, "calculate_federal_ordinary_income", _full_social_security_inclusion))
    stack.enter_context(patch.object(taxFedEngine, "calculate_federal_ordinary_income", _full_social_security_inclusion))
    return stack


def legacy_percentage_inflation_withdrawal_base():
    """Context manager that restores the Percentage + Inflation withdrawal base in force when the numerical
    references were approved.

    CF-02 (4.7.0) removes the inflation accumulated before a delayed first withdrawal, so the first withdrawal keeps
    one year of inflation whatever its simulation year. The approved base was the full current portfolio percentage.
    The core calls calculate_retirement_withdrawal through the withdrawalEngine module namespace, so the pin replaces
    it there and presets the base on first use, leaving every other step of the production withdrawal unchanged.
    """
    current = withdrawalEngine.calculate_retirement_withdrawal

    def withdraw_with_approved_base(h_port, w_port, husband, wife, year, sim_config, **kwargs):
        path_context = kwargs["path_context"]
        if path_context.ret_withdraw_base_dollars is None and sim_config.retirement_withdraw_mode == "Percentage + Inflation":
            total_portfolio = h_port.total_value + (w_port.total_value if sim_config.second_person_enabled else 0.0)
            path_context.ret_withdraw_base_dollars = total_portfolio * sim_config.retirement_withdraw_pct / 100.0
        return current(h_port, w_port, husband, wife, year, sim_config, **kwargs)

    stack = ExitStack()
    stack.enter_context(patch.object(withdrawalEngine, "calculate_retirement_withdrawal", withdraw_with_approved_base))
    return stack


def legacy_survivor_couple_deposits():
    """Context manager that restores the expense-mode couple deposits in force when the numerical references were
    approved.

    SURV-01 (state tax A3) deposits a surviving spouse's surplus, and any excess tax-funding cash, only into the
    survivor's portfolio. The approved policy deposited both through apply_net_income_couple, refilling the deceased
    spouse's emptied portfolio. Within a couple's expense year apply_net_income_single is reached only by those new
    survivor deposits, so the pin routes it back to the couple policy for that year only. Single households,
    withdrawal mode and every draw are unchanged. run_sim_core calls simulate_expense_year by its imported name, so
    the pin replaces it there.
    """
    current = run_sim_core.simulate_expense_year

    def expense_year_with_approved_deposits(h_port, w_port, *args):
        second_person_enabled = args[9]
        if not second_person_enabled:
            return current(h_port, w_port, *args)

        def couple_deposit(port, net_cash, state_draw=None):
            assert port is h_port or port is w_port
            return portfolioEngine.apply_net_income_couple(h_port, w_port, net_cash, state_draw)

        with patch.object(portfolioEngine, "apply_net_income_single", couple_deposit):
            return current(h_port, w_port, *args)

    stack = ExitStack()
    stack.enter_context(patch.object(run_sim_core, "simulate_expense_year", expense_year_with_approved_deposits))
    return stack


def legacy_schema1_state_tax():
    """Context manager that restores the schema 1 state income tax in force when the numerical references were
    approved.

    C1 replaces the schema 1 rules with the R6 schema 2 dataset and engine. The combined tax engine calls
    calculate_state_income_tax_v2 through the taxStateEngine module namespace, so the pin replaces it there. Run and
    year preparation, owner detail and every federal, payroll and funding step stay in production; only the state
    liability returns to the approved flat rate, which used no owner detail, benefits, exempt interest or scaling.
    """
    def approved_state_tax(ordinary_income, qualified_equity_distributions, year_cache, state_year, *,
                           gross_social_security, tax_exempt_interest, state_income=None, trial_draw=None,
                           breakdown=None, federal_ordinary=None, taxable_ss=None):
        tax = 0.0
        if state_year is not None:
            rate = LEGACY_SCHEMA1_FLAT_STATE_RATES[state_year.state]
            tax = (max(0.0, ordinary_income) + max(0.0, qualified_equity_distributions)) * rate
        if breakdown is not None:
            breakdown.clear()
            breakdown["state_tax"] = tax
        return tax

    stack = ExitStack()
    stack.enter_context(patch.object(taxStateEngine, "calculate_state_income_tax_v2", approved_state_tax))
    return stack


def legacy_rounded_irmaa_thresholds():
    """Context manager that restores the rounding of inflated IRMAA thresholds to the nearest $1,000 in force when the
    numerical references were approved.

    4.7.0 removes the rounding, so each threshold is the base threshold times its inflation factor. The approved rule
    rounded each of those products with round(value / 1000.0) * 1000.0. Both the tier lookup and the core's household
    IRMAA reach the thresholds through medicareEngine._get_irmaa_thresholds at call time, so the pin rounds its results
    there; the base-year anchor, inflation factors, top-threshold freeze and tier boundary rules stay in production.
    """
    current = medicareEngine._get_irmaa_thresholds

    def rounded_thresholds(year, filing_status_single, sim_config, run_context=None, path_context=None):
        thresholds = []
        for value in current(year, filing_status_single, sim_config, run_context=run_context, path_context=path_context):
            thresholds.append(round(value / 1000.0) * 1000.0)
        return thresholds

    stack = ExitStack()
    stack.enter_context(patch.object(medicareEngine, "_get_irmaa_thresholds", rounded_thresholds))
    return stack
