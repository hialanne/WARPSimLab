# taxStateEngine.py

from src.warpsimlab.sim.simulationObject import StateTaxIncome
from src.warpsimlab.utils.io_utils import load_state_tax_data


STATE_TAX_RULES = load_state_tax_data()["state_tax_rules"]


def prepare_state_tax_run_context(sim_config, run_context):
    state = getattr(sim_config, "state_of_residence", None)
    rules = STATE_TAX_RULES.get(state) if state else None

    if not rules or rules["type"] == "none":
        run_context.state_tax_enabled = False
        run_context.state_tax_type = "none"
        run_context.state_tax_rate = 0.0
    elif rules["type"] == "flat":
        run_context.state_tax_enabled = True
        run_context.state_tax_type = "flat"
        run_context.state_tax_rate = rules["rate"]
    else:
        run_context.state_tax_enabled = True
        run_context.state_tax_type = "progressive"
        run_context.state_tax_rate = 0.0


def complete_state_tax_income(
    detail: StateTaxIncome, husband_alive, wife_alive,
    payroll_wages_husband, payroll_wages_wife, h_401k_employee, w_401k_employee,
    husband_roth_conversion, wife_roth_conversion):
    """Complete the annual income detail before additional taxable withdrawals."""
    # Payroll wages already exclude employee HSA contributions.
    detail.husband_adjusted_wages = payroll_wages_husband - h_401k_employee
    detail.wife_adjusted_wages = payroll_wages_wife - w_401k_employee
    detail.husband_roth_conversion = husband_roth_conversion
    detail.wife_roth_conversion = wife_roth_conversion

    # A surplus can refill the deceased spouse's account after the transfer.
    # All investment income belongs to the survivor, regardless of account.
    if not husband_alive:
        detail.wife_bond_interest += detail.husband_bond_interest
        detail.wife_cash_interest += detail.husband_cash_interest
        detail.wife_qualified_dividends += detail.husband_qualified_dividends
        detail.husband_bond_interest = 0.0
        detail.husband_cash_interest = 0.0
        detail.husband_qualified_dividends = 0.0
    elif not wife_alive:
        detail.husband_bond_interest += detail.wife_bond_interest
        detail.husband_cash_interest += detail.wife_cash_interest
        detail.husband_qualified_dividends += detail.wife_qualified_dividends
        detail.wife_bond_interest = 0.0
        detail.wife_cash_interest = 0.0
        detail.wife_qualified_dividends = 0.0


def get_state_tax_brackets(sim_config, filing_key, run_context):
    if run_context.state_tax_type != "progressive":
        return None

    state = getattr(sim_config, "state_of_residence", None)
    rules = STATE_TAX_RULES.get(state)

    return rules["brackets"][filing_key]


def calculate_state_income_tax(
    total_income, year_cache, run_context, *, state_income=None, trial_draw=None):
    # Legacy schedules use household income. Owner detail is read-only during trials.
    if trial_draw is not None and state_income is None:
        raise ValueError("A trial draw requires baseline state income.")

    if not run_context.state_tax_enabled:
        return 0.0

    if run_context.state_tax_type == "flat":
        return total_income * run_context.state_tax_rate

    brackets = year_cache["state_brackets"]

    tax = 0.0
    lower = 0.0

    for upper, rate in brackets:
        if total_income <= upper:
            return tax + (total_income - lower) * rate
        tax += (upper - lower) * rate
        lower = upper

    return tax


