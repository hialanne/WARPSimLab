# withdrawalEngine.py

from src.warpsimlab.sim.simulationObject import RunContext, PathContext

from . import diagnosticEngine

from src.warpsimlab.dataClasses.portfolioState import *
from src.warpsimlab.utils.rmd import calculate_rmd
from src.warpsimlab.utils.io_utils import load_federal_tax_data

_federal_tax_data = load_federal_tax_data()

QCD_ANNUAL_LIMIT = _federal_tax_data["qcd"]["annual_limit"]
QCD_BASE_YEAR = _federal_tax_data["metadata"]["tax_year"]


def _get_withdrawal_inflation_factor(year, sim_config, run_context=None, path_context=None):
    historical_mode_active = (
        sim_config.results_mode == "risk_analysis"
        and sim_config.sim_type == "portfolio_sim"
        and getattr(sim_config, "risk_analysis_mode", "monte_carlo") == "historical_windows"
        and getattr(path_context, 'active_historical_sim_index', None) is not None
        and getattr(run_context, 'hist_inflation', None) is not None
    )

    if historical_mode_active:
        start_idx = int(run_context.hist_window_start_indices[path_context.active_historical_sim_index])
        factor = 1.0
        for y in range(1, year + 1):
            annual_inflation = float(run_context.hist_inflation[start_idx + (y - 1)])
            factor *= (1.0 + annual_inflation)
        return factor

    return (1.0 + run_context.constant_inflation_rate) ** year


def calculate_rmds(sim_portfolio, age, sim_config, rmd_start_age):
    """Calculate the required distribution from pre-tax assets."""
    if not sim_config.include_rmd:
        return 0.0

    total_pre = sim_portfolio.eq_pre + sim_portfolio.bd_pre + sim_portfolio.cs_pre
    if total_pre <= 0:
        return 0.0

    return calculate_rmd(total_pre, age, rmd_start_age)


def calculate_qcd(sim_portfolio, owner, age, alive, required_rmd, year, sim_config, run_context=None, path_context=None):
    """Calculate a funded QCD and its RMD offset without changing the portfolio."""

    result = {"qcd": 0.0, "rmd_offset": 0.0, "taxable_rmd": required_rmd}
    settings = sim_config.qcd_settings[owner]

    if not alive or not settings["enabled"]:
        return result

    start_age = max(71.0, settings["start_age"])
    end_age = settings["end_age"]

    if age < start_age or (end_age is not None and age > float(end_age)):
        return result

    inflation_factor = _get_withdrawal_inflation_factor(
        year, sim_config, run_context=run_context, path_context=path_context)

    if settings["mode"] == "Fixed Amount":
        requested = settings["amount"] * inflation_factor
    else:
        requested = required_rmd * settings["percent"] / 100.0

    base_factor = 1.0 + run_context.constant_inflation_rate
    limit = QCD_ANNUAL_LIMIT * base_factor ** (sim_config.start_year - QCD_BASE_YEAR) * inflation_factor

    available = sim_portfolio.total_value_pre

    qcd = min(requested, limit, available)
    result["qcd"] = qcd
    result["rmd_offset"] = min(qcd, required_rmd)
    result["taxable_rmd"] = required_rmd - result["rmd_offset"]
    return result


def withdraw_rmds(sim_portfolio, rmd):
    total_pre = sim_portfolio.eq_pre + sim_portfolio.bd_pre + sim_portfolio.cs_pre
    if total_pre <= 0.0:
        return 0.0

    # Fully liquidate the account without leaving floating-point residue.
    if total_pre - rmd < 1e-6:
        sim_portfolio.eq_pre = 0.0
        sim_portfolio.bd_pre = 0.0
        sim_portfolio.cs_pre = 0.0
        return total_pre

    sim_portfolio.eq_pre -= rmd * (sim_portfolio.eq_pre / total_pre)
    sim_portfolio.bd_pre -= rmd * (sim_portfolio.bd_pre / total_pre)
    sim_portfolio.cs_pre -= rmd * (sim_portfolio.cs_pre / total_pre)

    return rmd


def _withdraw_cash_by_order(h_port, w_port, amount, sim_config, state_draw=None):
    remaining = amount

    result = {
        "total": 0.0, "pre_tax": 0.0, "post_tax": 0.0,
        "roth": 0.0, "hsa": 0.0, "real_estate": 0.0,
        "uncovered": 0.0, "by_person": {"husband": 0.0, "wife": 0.0},
    }

    if remaining <= 0.0:
        return result

    withdrawal_order = ("post_tax", "pre_tax", "roth", "hsa")

    second_person_enabled = sim_config.second_person_enabled

    # Withdraw from financial accounts in bucket order.
    for result_key in withdrawal_order:
        if remaining <= 0.0:
            return result

        w_total = 0.0

        if result_key == "post_tax":
            h_total = h_port.total_value_post
            if second_person_enabled:
                w_total = w_port.total_value_post

        elif result_key == "pre_tax":
            h_total = h_port.total_value_pre
            if second_person_enabled:
                w_total = w_port.total_value_pre

        elif result_key == "roth":
            h_total = h_port.total_value_roth
            if second_person_enabled:
                w_total = w_port.total_value_roth

        else:
            h_total = h_port.total_value_hsa
            if second_person_enabled:
                w_total = w_port.total_value_hsa

        if second_person_enabled:
            household_total = h_total + w_total

            if household_total <= 0.0:
                continue

            if remaining >= household_total:
                h_use = h_total
                w_use = w_total
            else:
                h_use = remaining * h_total / household_total
                w_use = remaining - h_use

            withdrawals = (
                (h_port, h_use, h_total, "husband"),
                (w_port, w_use, w_total, "wife"),
            )
        else:
            withdrawals = (
                (h_port, remaining, h_total, "husband"),
            )

        for port, requested, total, owner in withdrawals:
            if requested <= 0.0 or total <= 0.0:
                continue

            if requested <= total:
                take = requested
            else:
                take = total

            ratio = take / total

            if result_key == "post_tax":
                port.eq_post = max(0.0, port.eq_post - port.eq_post * ratio)
                port.bd_post = max(0.0, port.bd_post - port.bd_post * ratio)
                port.cs_post = max(0.0, port.cs_post - port.cs_post * ratio)

            elif result_key == "pre_tax":
                port.eq_pre = max(0.0, port.eq_pre - port.eq_pre * ratio)
                port.bd_pre = max(0.0, port.bd_pre - port.bd_pre * ratio)
                port.cs_pre = max(0.0, port.cs_pre - port.cs_pre * ratio)

            elif result_key == "roth":
                port.eq_roth = max(0.0, port.eq_roth - port.eq_roth * ratio)
                port.bd_roth = max(0.0, port.bd_roth - port.bd_roth * ratio)
                port.cs_roth = max(0.0, port.cs_roth - port.cs_roth * ratio)

            else:
                port.hsa_eq = max(0.0, port.hsa_eq - port.hsa_eq * ratio)
                port.hsa_bd = max(0.0, port.hsa_bd - port.hsa_bd * ratio)
                port.hsa_cs = max(0.0, port.hsa_cs - port.hsa_cs * ratio)

            # Record the capped take before spending and contribution cash are separated.
            if state_draw is not None:
                if result_key == "pre_tax":
                    if owner == "husband":
                        state_draw.husband_traditional += take
                    else:
                        state_draw.wife_traditional += take
                elif result_key == "hsa":
                    if owner == "husband":
                        state_draw.husband_hsa += take
                    else:
                        state_draw.wife_hsa += take

            result[result_key] += take
            result["by_person"][owner] += take
            result["total"] += take
            remaining -= take

    # Withdraw from real estate, largest balance first.
    if second_person_enabled:
        if h_port.re_post >= w_port.re_post:
            real_estate_order = (
                (h_port, "husband"), (w_port, "wife"),
            )
        else:
            real_estate_order = (
                (w_port, "wife"), (h_port, "husband"),
            )
    else:
        real_estate_order = ((h_port, "husband"),)

    for port, owner in real_estate_order:
        requested = remaining

        if requested <= 0.0:
            return result

        available = port.re_post

        if available <= 0.0:
            continue

        if requested <= available:
            take = requested
        else:
            take = available

        port.re_post -= take

        result["real_estate"] += take
        result["by_person"][owner] += take
        result["total"] += take
        remaining -= take

        if remaining <= 0.0:
            return result

    result["uncovered"] = max(0.0, remaining)
    return result


def calculate_retirement_withdrawal(h_port, w_port, husband, wife, year, sim_config, *,
    rmd_h, rmd_w=0.0, qcd_h=0.0, qcd_w=0.0,
    additional_cash_needed=0.0, run_context=None, path_context=None, state_draw=None,
    opening_portfolio=None, minimum_cash_draw=0.0):

    """
    Retirement withdrawals.

    Reuse path_context across years to retain the lazily captured withdrawal base.

    additional_cash_needed is an optional scheduled after-tax cash use,
    such as a Roth IRA or Roth workplace-plan contribution. It increases
    the requested portfolio withdrawal but does not change the cached base
    retirement-withdrawal amount.

    opening_portfolio is the household financial portfolio value before
    current-year investment returns and financial transactions.

    minimum_cash_draw is the minimum additional portfolio cash required
    after external income and funded taxable RMDs have been considered.

    Withdrawal order:
        1. post-tax
        2. pre-tax
        3. Roth
        4. HSA
        5. net real-estate equity

    Roth and HSA are modeled as simplified tax-free buckets.
    RMDs apply only to pre-tax assets.
    """



    if path_context.ret_withdraw_base_dollars is None:
        total_portfolio = opening_portfolio
        if total_portfolio is None:
            total_portfolio = h_port.total_value
            if sim_config.second_person_enabled:
                total_portfolio += w_port.total_value

        mode = sim_config.retirement_withdraw_mode

        if mode in ["Percentage", "Percentage + Inflation"]:
            path_context.ret_withdraw_base_dollars = total_portfolio * sim_config.retirement_withdraw_pct / 100.0

            # The retirement portfolio already reflects inflation through the previous year.
            # Convert the withdrawal base to simulation-start dollars before annual indexing.
            if mode == "Percentage + Inflation" and year > 1:
                prior_inflation = _get_withdrawal_inflation_factor(
                    year - 1, sim_config, run_context=run_context, path_context=path_context)
                path_context.ret_withdraw_base_dollars /= prior_inflation
        elif mode in ["Fixed Dollar Amount", "Fixed Dollar Amount + Inflation"]:
            path_context.ret_withdraw_base_dollars = sim_config.retirement_withdraw_dollars
        else:
            path_context.ret_withdraw_base_dollars = 0.0

    mode = sim_config.retirement_withdraw_mode
    base = path_context.ret_withdraw_base_dollars

    rmd_h = max(0.0, float(rmd_h))

    if sim_config.second_person_enabled:
        rmd_w = max(0.0, float(rmd_w))
    else:
        rmd_w = 0.0

    qcd_h = max(0.0, float(qcd_h))
    qcd_w = max(0.0, float(qcd_w)) if sim_config.second_person_enabled else 0.0
    taxable_rmd_h = max(0.0, rmd_h - min(qcd_h, rmd_h))
    taxable_rmd_w = max(0.0, rmd_w - min(qcd_w, rmd_w))

    if rmd_h > h_port.total_value_pre + 1.0:
        diagnosticEngine.raise_internal_error("Husband RMD exceeds remaining pre-tax assets", sim_config,
                                              context={"year": year, "rmd": rmd_h,
                                                       "remaining_pre_tax_assets": h_port.total_value_pre,
                                                       "difference": rmd_h - h_port.total_value_pre}, run_context=run_context, path_context=path_context)

    if sim_config.second_person_enabled and rmd_w > w_port.total_value_pre + 1.0:
        diagnosticEngine.raise_internal_error("Wife RMD exceeds remaining pre-tax assets", sim_config,
                                              context={"year": year, "rmd": rmd_w,
                                                       "remaining_pre_tax_assets": w_port.total_value_pre,
                                                       "difference": rmd_w - w_port.total_value_pre}, run_context=run_context, path_context=path_context)

    if qcd_h > 0.0:
        withdraw_rmds(h_port, qcd_h)
    if taxable_rmd_h > 0.0:
        withdraw_rmds(h_port, taxable_rmd_h)

    if qcd_w > 0.0:
        withdraw_rmds(w_port, qcd_w)
    if taxable_rmd_w > 0.0:
        withdraw_rmds(w_port, taxable_rmd_w)

    rmd_total = rmd_h + rmd_w
    qcd_total = qcd_h + qcd_w
    mandatory_total = taxable_rmd_h + taxable_rmd_w + qcd_total

    if mode == "Off":
        withdrawal_amount = 0.0
    elif mode == "Percentage":
        withdrawal_amount = base
    elif mode == "Percentage + Inflation":
        withdrawal_amount = base * _get_withdrawal_inflation_factor(year, sim_config, run_context=run_context, path_context=path_context)
    elif mode == "Fixed Dollar Amount":
        withdrawal_amount = base
    elif mode == "Fixed Dollar Amount + Inflation":
        withdrawal_amount = base * _get_withdrawal_inflation_factor(year, sim_config, run_context=run_context, path_context=path_context)
    else:
        withdrawal_amount = rmd_total

    # RMDs and QCDs count toward the scheduled amount. Only cash can pay Medicare.
    remaining = withdrawal_amount - mandatory_total
    if remaining < 0.0:
        remaining = 0.0

    if remaining < minimum_cash_draw:
        remaining = minimum_cash_draw

    if additional_cash_needed > 0.0:
        remaining += additional_cash_needed

    withdrawal = _withdraw_cash_by_order(h_port, w_port, remaining, sim_config, state_draw)

    return {
        "total": taxable_rmd_h + taxable_rmd_w + withdrawal["total"],
        "scheduled": withdrawal_amount,
        "rmd": taxable_rmd_h + taxable_rmd_w,
        "qcd": qcd_total,
        "pre_tax": withdrawal["pre_tax"],
        "post_tax": withdrawal["post_tax"],
        "roth": withdrawal["roth"],
        "hsa": withdrawal["hsa"],
        "real_estate": withdrawal["real_estate"],
        "uncovered": withdrawal["uncovered"],
        "by_person": {
            "husband": taxable_rmd_h + withdrawal["by_person"]["husband"],
            "wife": taxable_rmd_w + withdrawal["by_person"]["wife"],
        },
        "rmd_by_person": {"husband": taxable_rmd_h, "wife": taxable_rmd_w},
    }


def use_expenses_this_year(sim_config, husband, wife, year, husband_alive, wife_alive):
    """
    Determine whether manual expenses should be used for this simulation year.

    Expense mode remains active while any living household member has not
    retired. A deceased household member does not affect mode selection.
    """
    if sim_config.always_use_expense_mode:
        return True

    curr_h_age = husband.age + year

    if husband_alive and curr_h_age < husband.retire_age:
        return True

    if sim_config.second_person_enabled and wife_alive:
        curr_w_age = wife.age + year
        if curr_w_age < wife.retire_age:
            return True

    return False




