# taxStateEngine.py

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


def get_state_tax_brackets(sim_config, filing_key, run_context):
    if run_context.state_tax_type != "progressive":
        return None

    state = getattr(sim_config, "state_of_residence", None)
    rules = STATE_TAX_RULES.get(state)

    return rules["brackets"][filing_key]


def calculate_state_income_tax(total_income, year_cache, run_context):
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


