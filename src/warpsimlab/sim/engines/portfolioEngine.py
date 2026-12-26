# portfolioEngine.py

from src.warpsimlab.sim.simulationObject import RunContext

import math

from src.warpsimlab.dataClasses.portfolioState import PortfolioState

EPS = 1e-12


DEBUG_COUPLE = False  # flip False to silence
DEBUG_REBALANCE = False  # flip False to silence

# Here's how to change this flag from other files:
#if year <= 3 and s == 0:
#    portfolioEngine.DEBUG_COUPLE = True
#else:
#    portfolioEngine.DEBUG_COUPLE = False


ALLOCATION_FIELDS = (
    ("equity_pre", "bond_pre", "cash_pre"),
    ("equity_post", "bond_post", "cash_post"),
    ("equity_roth", "bond_roth", "cash_roth"),
    ("hsa_equity", "hsa_bond", "hsa_cash"),
)


def compute_portfolio_asset_values(portfolios):
    totals = [0.0, 0.0, 0.0]
    for portfolio in portfolios.values():
        for fields in ALLOCATION_FIELDS:
            for i in range(3):
                totals[i] += getattr(portfolio, fields[i], 0.0)
    return totals


def apply_household_allocation(portfolios, stock_percent, bond_percent):
    targets = [stock_percent, bond_percent, 100.0 - stock_percent - bond_percent]
    if min(targets) < -1e-9:
        raise ValueError("Scenario allocation percentages must be nonnegative")

    original = compute_portfolio_asset_values(portfolios)
    total = sum(original)
    if total <= 0:
        return

    buy_dollars = [0.0, 0.0, 0.0]
    sell_fractions = [0.0, 0.0, 0.0]
    for i in range(3):
        delta = total * targets[i] / 100.0 - original[i]
        if delta > 0:
            buy_dollars[i] = delta
        elif delta < 0 and original[i] > 0:
            sell_fractions[i] = -delta / original[i]

    total_buy = sum(buy_dollars)
    if total_buy <= 1e-9:
        return

    for portfolio in portfolios.values():
        for fields in ALLOCATION_FIELDS:
            values = []
            for attr in fields:
                values.append(getattr(portfolio, attr, 0.0))

            proceeds = 0.0
            for i in range(3):
                proceeds += values[i] * sell_fractions[i]

            for i in range(3):
                value = values[i] * (1.0 - sell_fractions[i])
                value += proceeds * buy_dollars[i] / total_buy
                setattr(portfolio, fields[i], value)


def apply_starting_allocation(portfolios, sim_config):
    mode = sim_config.sim_initial_allocation_mode

    if mode == "custom":
        stocks = sim_config.custom_stock * 100.0
        bonds = sim_config.custom_bonds * 100.0
        cash = sim_config.custom_cash * 100.0

    elif mode == "30-30-40":
        stocks, bonds, cash = 30.0, 30.0, 40.0

    elif mode == "50-30-20":
        stocks, bonds, cash = 50.0, 30.0, 20.0

    elif mode == "70-20-10":
        stocks, bonds, cash = 70.0, 20.0, 10.0

    else:
        return False

    if (min(stocks, bonds, cash) < 0.0
            or abs(stocks + bonds + cash - 100.0) > 1e-8):
        raise ValueError("Starting portfolio allocation must total 100% with no negative percentages")

    apply_household_allocation(portfolios, stocks, bonds)
    return True


def _clamp_portfolio_components(port):

    # Pre-tax
    if port.eq_pre < 0.0:
        port.eq_pre = 0.0
    if port.bd_pre < 0.0:
        port.bd_pre = 0.0
    if port.cs_pre < 0.0:
        port.cs_pre = 0.0

    # Post-tax
    if port.eq_post < 0.0:
        port.eq_post = 0.0
    if port.bd_post < 0.0:
        port.bd_post = 0.0
    if port.cs_post < 0.0:
        port.cs_post = 0.0

    # Roth
    if port.eq_roth < 0.0:
        port.eq_roth = 0.0
    if port.bd_roth < 0.0:
        port.bd_roth = 0.0
    if port.cs_roth < 0.0:
        port.cs_roth = 0.0

    # HSA
    if port.hsa_eq < 0.0:
        port.hsa_eq = 0.0
    if port.hsa_bd < 0.0:
        port.hsa_bd = 0.0
    if port.hsa_cs < 0.0:
        port.hsa_cs = 0.0


def _clamp_post_tax_components(port):
    # Backward-compatible wrapper for older call sites.
    _clamp_portfolio_components(port)


def _rebalance_three_asset_bucket(port, eq_attr, bd_attr, cs_attr, eq_ratio, bd_ratio, cs_ratio):
    total = (
        getattr(port, eq_attr, 0.0)
        + getattr(port, bd_attr, 0.0)
        + getattr(port, cs_attr, 0.0)
    )

    if total <= 0.0:
        return

    setattr(port, eq_attr, total * eq_ratio)
    setattr(port, bd_attr, total * bd_ratio)
    setattr(port, cs_attr, total * cs_ratio)


def compute_household_allocation_targets(husband_portfolio, wife_portfolio, sim_config, run_context=None):
    """
    Computes household stock/bond/cash allocation from all investable assets:
    pre-tax, post-tax, Roth, and HSA.
    Excludes real estate.
    """

    if run_context is None:
        run_context = RunContext()
    h_eq = (
        husband_portfolio.equity_pre
        + husband_portfolio.equity_post
        + getattr(husband_portfolio, "equity_roth", 0.0)
        + getattr(husband_portfolio, "hsa_equity", 0.0)
    )
    h_bd = (
        husband_portfolio.bond_pre
        + husband_portfolio.bond_post
        + getattr(husband_portfolio, "bond_roth", 0.0)
        + getattr(husband_portfolio, "hsa_bond", 0.0)
    )
    h_cs = (
        husband_portfolio.cash_pre
        + husband_portfolio.cash_post
        + getattr(husband_portfolio, "cash_roth", 0.0)
        + getattr(husband_portfolio, "hsa_cash", 0.0)
    )

    w_eq = w_bd = w_cs = 0.0

    if sim_config.second_person_enabled and wife_portfolio is not None:
        w_eq = (
            wife_portfolio.equity_pre
            + wife_portfolio.equity_post
            + getattr(wife_portfolio, "equity_roth", 0.0)
            + getattr(wife_portfolio, "hsa_equity", 0.0)
        )
        w_bd = (
            wife_portfolio.bond_pre
            + wife_portfolio.bond_post
            + getattr(wife_portfolio, "bond_roth", 0.0)
            + getattr(wife_portfolio, "hsa_bond", 0.0)
        )
        w_cs = (
            wife_portfolio.cash_pre
            + wife_portfolio.cash_post
            + getattr(wife_portfolio, "cash_roth", 0.0)
            + getattr(wife_portfolio, "hsa_cash", 0.0)
        )

    total_eq = h_eq + w_eq
    total_bd = h_bd + w_bd
    total_cs = h_cs + w_cs

    total = total_eq + total_bd + total_cs

    if total > 0:
        run_context.household_eq_target = total_eq / total
        run_context.household_bd_target = total_bd / total
        run_context.household_cs_target = total_cs / total
    else:
        run_context.household_eq_target = 1 / 3
        run_context.household_bd_target = 1 / 3
        run_context.household_cs_target = 1 / 3
    return run_context


def _dbg_ps(ps, name):
    print(
        f"[DBG] {name}: "
        f"post(eq={ps.eq_post:.2f}, bd={ps.bd_post:.2f}, cs={ps.cs_post:.2f}) "
        f"pre(eq={ps.eq_pre:.2f}, bd={ps.bd_pre:.2f}, cs={ps.cs_pre:.2f}) "
        f"tot_post={ps.total_value_post:.2f} tot_pre={ps.total_value_pre:.2f} tot={ps.total_value:.2f}"
    )

def _dbg_minmax(ps, name):
    vals = [ps.eq_pre, ps.bd_pre, ps.cs_pre, ps.eq_post, ps.bd_post, ps.cs_post]
    print(
        f"[DBG] {name}: tot_post={ps.total_value_post:.6f} tot_pre={ps.total_value_pre:.6f} "
        f"min_component={min(vals):.12f} max_component={max(vals):.6f} "
        f"post(eq={ps.eq_post:.6f}, bd={ps.bd_post:.6f}, cs={ps.cs_post:.6f})"
    )

# ----------------------------
# Core Portfolio Functions
# ----------------------------

def initialize_portfolio(equity_pre, bond_pre, cash_pre, equity_post, bond_post, cash_post):
    """
    Initializes and returns the portfolio values for the simulation.
    """
    return equity_pre, bond_pre, cash_pre, equity_post, bond_post, cash_post


def create_sim_portfolio(portfolio, sim_config=None, run_context=None):
    """
    Initializes a PortfolioState from a Portfolio object and applies rebalancing.

    Roth model:
    - qualified tax-free bucket
    - no RMDs
    - included in net worth

    HSA model:
    - simplified tax-free bucket
    - no medical-expense tracking in this stage
    - included in net worth
    """

    sim_portfolio = PortfolioState(
        eq_pre=portfolio.equity_pre,
        bd_pre=portfolio.bond_pre,
        cs_pre=portfolio.cash_pre,

        eq_post=portfolio.equity_post,
        bd_post=portfolio.bond_post,
        cs_post=portfolio.cash_post,

        eq_roth=getattr(portfolio, "equity_roth", 0.0),
        bd_roth=getattr(portfolio, "bond_roth", 0.0),
        cs_roth=getattr(portfolio, "cash_roth", 0.0),

        hsa_eq=getattr(portfolio, "hsa_equity", 0.0),
        hsa_bd=getattr(portfolio, "hsa_bond", 0.0),
        hsa_cs=getattr(portfolio, "hsa_cash", 0.0),

        re_post=getattr(portfolio, "real_estate", 0.0) if sim_config.include_realestate else 0.0,
    )

    if sim_config.sim_initial_allocation_mode == "original-allocation":
        for bucket_name, total_attr, eq_attr, bd_attr, cs_attr in [
            ("pre", "total_value_pre", "eq_pre", "bd_pre", "cs_pre"),
            ("post", "total_value_post", "eq_post", "bd_post", "cs_post"),
            ("roth", "total_value_roth", "eq_roth", "bd_roth", "cs_roth"),
            ("hsa", "total_value_hsa", "hsa_eq", "hsa_bd", "hsa_cs"),
        ]:
            total = getattr(sim_portfolio, total_attr)

            setattr(sim_portfolio, f"eq_ratio_{bucket_name}", getattr(sim_portfolio, eq_attr) / total if total > 0 else 0)
            setattr(sim_portfolio, f"bd_ratio_{bucket_name}", getattr(sim_portfolio, bd_attr) / total if total > 0 else 0)
            setattr(sim_portfolio, f"cs_ratio_{bucket_name}", getattr(sim_portfolio, cs_attr) / total if total > 0 else 0)

        return sim_portfolio

    rebalance_ratios = {
        "30-30-40": {"equity": 0.30, "bonds": 0.30, "cash": 0.40},
        "50-30-20": {"equity": 0.50, "bonds": 0.30, "cash": 0.20},
        "70-20-10": {"equity": 0.70, "bonds": 0.20, "cash": 0.10},
    }

    if sim_config.sim_initial_allocation_mode == "custom":
        eq_ratio = sim_config.custom_stock
        bd_ratio = sim_config.custom_bonds
        cs_ratio = sim_config.custom_cash

    elif sim_config.sim_initial_allocation_mode in rebalance_ratios:
        ratios = rebalance_ratios[sim_config.sim_initial_allocation_mode]
        eq_ratio = ratios["equity"]
        bd_ratio = ratios["bonds"]
        cs_ratio = ratios["cash"]

    else:
        return sim_portfolio

    for eq_attr, bd_attr, cs_attr in [
        ("eq_pre", "bd_pre", "cs_pre"),
        ("eq_post", "bd_post", "cs_post"),
        ("eq_roth", "bd_roth", "cs_roth"),
        ("hsa_eq", "hsa_bd", "hsa_cs"),
    ]:
        _rebalance_three_asset_bucket(
            sim_portfolio,
            eq_attr,
            bd_attr,
            cs_attr,
            eq_ratio,
            bd_ratio,
            cs_ratio,
        )

    return sim_portfolio



def apply_post_tax_income_components_to_income(income, post_tax_income, second_person_enabled):
    """
    Apply estimated household post-tax income components into the simulation's
    structured income dictionary.

    Group 1 behavior:
      - bond interest, cash interest, and qualified dividends are all added to
        income["total"]
      - Group 2 will split ordinary vs qualified tax handling more precisely
    """
    income["by_class"]["bond_interest"] += post_tax_income["bond_interest"]
    income["by_class"]["cash_interest"] += post_tax_income["cash_interest"]
    income["by_class"]["qualified_equity_distributions"] += post_tax_income["qualified_equity_distributions"]

    income["by_person"]["husband"] += post_tax_income["by_person"]["husband"]["total"]
    if second_person_enabled:
        income["by_person"]["wife"] += post_tax_income["by_person"]["wife"]["total"]

    income["total"] += post_tax_income["total"]

    return income


def effective_equity_dividend_yield(equity_return, run_context):
    """Limit dividends so the remaining equity price cannot become negative."""
    available_return = 1.0 + equity_return

    if available_return < run_context.post_tax_equity_dividend_yield_normalized:
        return available_return

    return run_context.post_tax_equity_dividend_yield_normalized


def estimate_household_post_tax_income_components(
    h_port, w_port, sim_config, equity_return, bond_return, cash_return,
    run_context=None, state_income=None, eq_yield=None):
    """
    Estimate taxable-account income for the current simulation year.

    Taxable-account treatment:
    - Equity dividends are calculated from the configured dividend yield.
    - Positive bond returns become ordinary taxable cash-flow income.
    - Positive cash returns become ordinary taxable cash-flow income.
    - Negative bond and cash returns do not create negative taxable income.
      They are applied later as losses to the taxable account balances.

    Pre-tax, Roth, and HSA bond/cash returns remain inside their accounts.
    """
    if eq_yield is None:
        eq_yield = effective_equity_dividend_yield(equity_return, run_context)

    taxable_bond_return = bond_return
    if taxable_bond_return < 0.0:
        taxable_bond_return = 0.0

    taxable_cash_return = cash_return
    if taxable_cash_return < 0.0:
        taxable_cash_return = 0.0

    h_qd = h_port.eq_post * eq_yield
    h_bi = h_port.bd_post * taxable_bond_return
    h_ci = h_port.cs_post * taxable_cash_return
    h_total = h_qd + h_bi + h_ci

    if sim_config.second_person_enabled:
        w_qd = w_port.eq_post * eq_yield
        w_bi = w_port.bd_post * taxable_bond_return
        w_ci = w_port.cs_post * taxable_cash_return
        w_total = w_qd + w_bi + w_ci
    else:
        w_qd = 0.0
        w_bi = 0.0
        w_ci = 0.0
        w_total = 0.0

    if state_income is not None:
        state_income.husband_bond_interest = h_bi
        state_income.wife_bond_interest = w_bi
        state_income.husband_cash_interest = h_ci
        state_income.wife_cash_interest = w_ci
        state_income.husband_qualified_dividends = h_qd
        state_income.wife_qualified_dividends = w_qd

    bond_interest = h_bi + w_bi
    cash_interest = h_ci + w_ci
    qualified_equity_distributions = h_qd + w_qd

    total = bond_interest + cash_interest + qualified_equity_distributions

    return (
        bond_interest,
        cash_interest,
        qualified_equity_distributions,
        total,
        h_total,
        w_total,
    )


def apply_total_returns_and_fund_expenses(port, year_returns, fund_expense):
    """Apply total returns to opening balances, then charge fees on financial assets."""
    eq_mult = 1.0 + year_returns["eq"]
    bd_mult = 1.0 + year_returns["bd"]
    cs_mult = 1.0 + year_returns["cs"]

    if port.re_post != 0.0:
        if not math.isfinite(year_returns["re"]):
            raise ValueError("Non-finite real estate return for a nonzero real estate balance")
        port.re_post *= 1.0 + year_returns["re"]

    port.eq_pre *= eq_mult
    port.eq_post *= eq_mult
    port.eq_roth *= eq_mult
    port.hsa_eq *= eq_mult

    port.bd_pre *= bd_mult
    port.bd_post *= bd_mult
    port.bd_roth *= bd_mult
    port.hsa_bd *= bd_mult

    port.cs_pre *= cs_mult
    port.cs_post *= cs_mult
    port.cs_roth *= cs_mult
    port.hsa_cs *= cs_mult

    if fund_expense == 0.0:
        return 0.0

    # total_value excludes real estate.
    fund_expenses = port.total_value * fund_expense
    fee_mult = 1.0 - fund_expense

    port.eq_pre *= fee_mult
    port.eq_post *= fee_mult
    port.eq_roth *= fee_mult
    port.hsa_eq *= fee_mult

    port.bd_pre *= fee_mult
    port.bd_post *= fee_mult
    port.bd_roth *= fee_mult
    port.hsa_bd *= fee_mult

    port.cs_pre *= fee_mult
    port.cs_post *= fee_mult
    port.cs_roth *= fee_mult
    port.hsa_cs *= fee_mult

    return fund_expenses



def apply_returns_and_fund_expenses(
    sim_portfolio,
    eq_total_return,
    eq_taxable_price_return,
    bd_return,
    cs_return,
    re_return,
    fund_expense,
):
    """
    Apply annual asset returns and fund expenses.

    Equity:
    - Pre-tax, Roth, and HSA equity receive the full total return.
    - Post-tax equity receives only the equity price return.
    - Post-tax dividends are handled separately as cash-flow income.

    Bonds:
    - Pre-tax, Roth, and HSA bonds receive the full bond return.
    - A positive post-tax bond return is handled separately as ordinary
      taxable cash-flow income.
    - A negative post-tax bond return reduces the post-tax bond balance.

    Cash:
    - Pre-tax, Roth, and HSA cash receive the full cash return.
    - A positive post-tax cash return is handled separately as ordinary
      taxable cash-flow income.
    - A negative post-tax cash return reduces the post-tax cash balance.
    """
    eq_total_mult = 1.0 + eq_total_return
    eq_taxable_price_mult = 1.0 + eq_taxable_price_return
    bd_total_mult = 1.0 + bd_return
    cs_total_mult = 1.0 + cs_return

    post_tax_bd_mult = 1.0
    if bd_return < 0.0:
        post_tax_bd_mult += bd_return

    post_tax_cs_mult = 1.0
    if cs_return < 0.0:
        post_tax_cs_mult += cs_return

    exp_mult = 1.0 - fund_expense

    # Apply returns using local variables.
    eq_pre = sim_portfolio.eq_pre * eq_total_mult
    bd_pre = sim_portfolio.bd_pre * bd_total_mult
    cs_pre = sim_portfolio.cs_pre * cs_total_mult

    eq_post = sim_portfolio.eq_post * eq_taxable_price_mult
    bd_post = sim_portfolio.bd_post * post_tax_bd_mult
    cs_post = sim_portfolio.cs_post * post_tax_cs_mult

    eq_roth = sim_portfolio.eq_roth * eq_total_mult
    bd_roth = sim_portfolio.bd_roth * bd_total_mult
    cs_roth = sim_portfolio.cs_roth * cs_total_mult

    hsa_eq = sim_portfolio.hsa_eq * eq_total_mult
    hsa_bd = sim_portfolio.hsa_bd * bd_total_mult
    hsa_cs = sim_portfolio.hsa_cs * cs_total_mult

    if sim_portfolio.re_post != 0.0:
        if not math.isfinite(re_return):
            raise ValueError("Non-finite real estate return for a nonzero real estate balance")
        sim_portfolio.re_post *= 1.0 + re_return

    # Calculate total portfolio value before fund expenses.
    total_before = (
          (eq_pre  + bd_pre  + cs_pre)
        + (eq_post + bd_post + cs_post)
        + (eq_roth + bd_roth + cs_roth)
        + (hsa_eq  + hsa_bd  + hsa_cs)
    )

    # Apply fund expenses and update portfolio balances.
    sim_portfolio.eq_pre = eq_pre * exp_mult
    sim_portfolio.bd_pre = bd_pre * exp_mult
    sim_portfolio.cs_pre = cs_pre * exp_mult

    sim_portfolio.eq_post = eq_post * exp_mult
    sim_portfolio.bd_post = bd_post * exp_mult
    sim_portfolio.cs_post = cs_post * exp_mult

    sim_portfolio.eq_roth = eq_roth * exp_mult
    sim_portfolio.bd_roth = bd_roth * exp_mult
    sim_portfolio.cs_roth = cs_roth * exp_mult

    sim_portfolio.hsa_eq = hsa_eq * exp_mult
    sim_portfolio.hsa_bd = hsa_bd * exp_mult
    sim_portfolio.hsa_cs = hsa_cs * exp_mult

    fund_expenses = total_before * fund_expense

    return fund_expenses


def apply_returns(sim_portfolio, eq_return, bd_return, cs_return, re_return):
    """
    Apply already-determined returns to a portfolio.

    This function is intentionally deterministic.
    It does not sample randomness internally.

    Parameters
    ----------
    sim_portfolio : PortfolioState
        The portfolio state to update in place.
    eq_return : float
        Equity return for the current simulation-year.
    bd_return : float
        Bond return for the current simulation-year.
    cs_return : float
        Cash return for the current simulation-year.
    re_return : float
        Real estate return for the current simulation-year.
    """

    sim_portfolio.eq_pre += sim_portfolio.eq_pre * eq_return
    sim_portfolio.bd_pre += sim_portfolio.bd_pre * bd_return
    sim_portfolio.cs_pre += sim_portfolio.cs_pre * cs_return

    sim_portfolio.eq_post += sim_portfolio.eq_post * eq_return
    sim_portfolio.bd_post += sim_portfolio.bd_post * bd_return
    sim_portfolio.cs_post += sim_portfolio.cs_post * cs_return

    if sim_portfolio.re_post != 0.0:
        if not math.isfinite(re_return):
            raise ValueError("Non-finite real estate return for a nonzero real estate balance")
        sim_portfolio.re_post += sim_portfolio.re_post * re_return

    # This code is slowing down monte carlo slightly.  I'm pretty sure we
    #   never come in here with a negative return, thus we should be oK.
    

def apply_fund_expenses(sim_portfolio, fund_expense):
    """
    Reduce the portfolio components proportionally by the fund expense (0-1).
    Returns the dollar amount removed.
    """

    total_before = (
        sim_portfolio.eq_pre  +
        sim_portfolio.bd_pre  +
        sim_portfolio.cs_pre  +
        sim_portfolio.eq_post +
        sim_portfolio.bd_post +
        sim_portfolio.cs_post
    )

    deltaFundExpenses = 1 - fund_expense
    sim_portfolio.eq_pre  *= deltaFundExpenses
    sim_portfolio.bd_pre  *= deltaFundExpenses
    sim_portfolio.cs_pre  *= deltaFundExpenses
    sim_portfolio.eq_post *= deltaFundExpenses
    sim_portfolio.bd_post *= deltaFundExpenses
    sim_portfolio.cs_post *= deltaFundExpenses

    total_after = (
        sim_portfolio.eq_pre  +
        sim_portfolio.bd_pre  +
        sim_portfolio.cs_pre  +
        sim_portfolio.eq_post +
        sim_portfolio.bd_post +
        sim_portfolio.cs_post
    )

    total = total_before - total_after

    if total > 0.0:
        return total
    else:
        return 0.0


def rebalance(sim_portfolio, sim_config, run_context=None):
    """
    Rebalance all investable buckets:
    pre-tax, post-tax, Roth, and HSA.
    """
    
    if sim_config.sim_initial_allocation_mode == "original-allocation":
        '''
        buckets = [
            ("pre", "eq_pre", "bd_pre", "cs_pre"),
            ("post", "eq_post", "bd_post", "cs_post"),
            ("roth", "eq_roth", "bd_roth", "cs_roth"),
            ("hsa", "hsa_eq", "hsa_bd", "hsa_cs"),
        ]

        for bucket_name, eq_attr, bd_attr, cs_attr in buckets:
            eq_ratio = getattr(sim_portfolio, f"eq_ratio_{bucket_name}", 0.0)
            bd_ratio = getattr(sim_portfolio, f"bd_ratio_{bucket_name}", 0.0)
            cs_ratio = getattr(sim_portfolio, f"cs_ratio_{bucket_name}", 0.0)

            if eq_ratio + bd_ratio + cs_ratio <= 1e-12:
                continue

            _rebalance_three_asset_bucket(
                sim_portfolio,
                eq_attr,
                bd_attr,
                cs_attr,
                eq_ratio,
                bd_ratio,
                cs_ratio,
            )
        '''
        port = sim_portfolio

        # Pre-tax
        if port.eq_ratio_pre + port.bd_ratio_pre + port.cs_ratio_pre > 1e-12:
            total = port.eq_pre + port.bd_pre + port.cs_pre

            if total > 0.0:
                port.eq_pre = total * port.eq_ratio_pre
                port.bd_pre = total * port.bd_ratio_pre
                port.cs_pre = total * port.cs_ratio_pre

        # Post-tax
        if port.eq_ratio_post + port.bd_ratio_post + port.cs_ratio_post > 1e-12:
            total = port.eq_post + port.bd_post + port.cs_post

            if total > 0.0:
                port.eq_post = total * port.eq_ratio_post
                port.bd_post = total * port.bd_ratio_post
                port.cs_post = total * port.cs_ratio_post

        # Roth
        if port.eq_ratio_roth + port.bd_ratio_roth + port.cs_ratio_roth > 1e-12:
            total = port.eq_roth + port.bd_roth + port.cs_roth

            if total > 0.0:
                port.eq_roth = total * port.eq_ratio_roth
                port.bd_roth = total * port.bd_ratio_roth
                port.cs_roth = total * port.cs_ratio_roth

        # HSA
        if port.eq_ratio_hsa + port.bd_ratio_hsa + port.cs_ratio_hsa > 1e-12:
            total = port.hsa_eq + port.hsa_bd + port.hsa_cs

            if total > 0.0:
                port.hsa_eq = total * port.eq_ratio_hsa
                port.hsa_bd = total * port.bd_ratio_hsa
                port.hsa_cs = total * port.cs_ratio_hsa

        return

    elif sim_config.sim_initial_allocation_mode == "custom":
        eq_ratio = sim_config.custom_stock
        bd_ratio = sim_config.custom_bonds
        cs_ratio = sim_config.custom_cash

    else:
        rebalance_ratios = {
            "30-30-40": {"equity": 0.30, "bonds": 0.30, "cash": 0.40},
            "50-30-20": {"equity": 0.50, "bonds": 0.30, "cash": 0.20},
            "70-20-10": {"equity": 0.70, "bonds": 0.20, "cash": 0.10},
        }

        if sim_config.sim_initial_allocation_mode not in rebalance_ratios:
            print("Bad, bad, bad in rebalance")
            print("sim_initial_allocation_mode:" + str(sim_config.sim_initial_allocation_mode))
            return

        ratios = rebalance_ratios[sim_config.sim_initial_allocation_mode]
        eq_ratio = ratios["equity"]
        bd_ratio = ratios["bonds"]
        cs_ratio = ratios["cash"]

    for eq_attr, bd_attr, cs_attr in [
        ("eq_pre", "bd_pre", "cs_pre"),
        ("eq_post", "bd_post", "cs_post"),
        ("eq_roth", "bd_roth", "cs_roth"),
        ("hsa_eq", "hsa_bd", "hsa_cs"),
    ]:
        _rebalance_three_asset_bucket(
            sim_portfolio,
            eq_attr,
            bd_attr,
            cs_attr,
            eq_ratio,
            bd_ratio,
            cs_ratio,
        )

    _clamp_portfolio_components(sim_portfolio)


def apply_net_income_proportionally(sim_portfolio, net_change):
    """
    Applies net change proportionally to sim_portfolio components.
    Note we only apply this to the after tax portfolio
    """
    total_portfolio_post = sim_portfolio.total_value_post
    if total_portfolio_post > 0:
        sim_portfolio.eq_post += net_change * (sim_portfolio.eq_post / total_portfolio_post)
        sim_portfolio.bd_post += net_change * (sim_portfolio.bd_post / total_portfolio_post)
        sim_portfolio.cs_post += net_change * (sim_portfolio.cs_post / total_portfolio_post)
    else:
        # Badness.  We didn't have initial post tax money to form ratios.  If possible, use pre.
        total_portfolio_pre = sim_portfolio.total_value_pre
        if total_portfolio_pre > 0:
            sim_portfolio.eq_post += net_change * (sim_portfolio.eq_pre / total_portfolio_pre)
            sim_portfolio.bd_post += net_change * (sim_portfolio.bd_pre / total_portfolio_pre)
            sim_portfolio.cs_post += net_change * (sim_portfolio.cs_pre / total_portfolio_pre)
        else:
            sim_portfolio.eq_post = net_change * 1/3
            sim_portfolio.bd_post = net_change * 1/3
            sim_portfolio.cs_post = net_change * 1/3

    # --- Safety clamp (diagnostic) ---
    if sim_portfolio.eq_post < 0.0:
        sim_portfolio.eq_post = 0.0

    if sim_portfolio.bd_post < 0.0:
        sim_portfolio.bd_post = 0.0

    if sim_portfolio.cs_post < 0.0:
        sim_portfolio.cs_post = 0.0

    return sim_portfolio.total_value


def apply_net_income_proportionally_pre(sim_portfolio, net_change):
    """
    Applies net change proportionally to sim_portfolio components.
    Note we only apply this to the after tax portfolio
    """
    total_portfolio_pre = sim_portfolio.total_value_pre
    if total_portfolio_pre > 0:
        sim_portfolio.eq_pre += net_change * (sim_portfolio.eq_pre / total_portfolio_pre)
        sim_portfolio.bd_pre += net_change * (sim_portfolio.bd_pre / total_portfolio_pre)
        sim_portfolio.cs_pre += net_change * (sim_portfolio.cs_pre / total_portfolio_pre)
    else:
        print("SHOULD NEVER BE HERE - apply_net_income_proportionally_pre")
        sim_portfolio.eq_pre = net_change * 1/3
        sim_portfolio.bd_pre = net_change * 1/3
        sim_portfolio.cs_pre = net_change * 1/3

    if sim_portfolio.eq_pre < 0.0:
        sim_portfolio.eq_pre = 0.0

    if sim_portfolio.bd_pre < 0.0:
        sim_portfolio.bd_pre = 0.0

    if sim_portfolio.cs_pre < 0.0:
        sim_portfolio.cs_pre = 0.0

    return sim_portfolio.total_value


def create_empty_sim_portfolio(sim_config):
    """
    Returns a zero-valued PortfolioState for disabled second person.
    """
    return PortfolioState(
        eq_pre=0.0,
        bd_pre=0.0,
        cs_pre=0.0,
        eq_post=0.0,
        bd_post=0.0,
        cs_post=0.0,
        eq_roth=0.0,
        bd_roth=0.0,
        cs_roth=0.0,
        hsa_eq=0.0,
        hsa_bd=0.0,
        hsa_cs=0.0,
        re_post=0.0,
    )


def _merge_original_allocation_targets(deceased_portfolio, survivor_portfolio):
    buckets = [
        ("pre", "eq_pre", "bd_pre", "cs_pre"),
        ("post", "eq_post", "bd_post", "cs_post"),
        ("roth", "eq_roth", "bd_roth", "cs_roth"),
        ("hsa", "hsa_eq", "hsa_bd", "hsa_cs"),
    ]

    for bucket_name, eq_attr, bd_attr, cs_attr in buckets:
        survivor_total = (
            getattr(survivor_portfolio, eq_attr)
            + getattr(survivor_portfolio, bd_attr)
            + getattr(survivor_portfolio, cs_attr)
        )
        deceased_total = (
            getattr(deceased_portfolio, eq_attr)
            + getattr(deceased_portfolio, bd_attr)
            + getattr(deceased_portfolio, cs_attr)
        )
        combined_total = survivor_total + deceased_total

        if combined_total <= EPS:
            continue

        survivor_target_total = (
            getattr(survivor_portfolio, f"eq_ratio_{bucket_name}", 0.0)
            + getattr(survivor_portfolio, f"bd_ratio_{bucket_name}", 0.0)
            + getattr(survivor_portfolio, f"cs_ratio_{bucket_name}", 0.0)
        )
        deceased_target_total = (
            getattr(deceased_portfolio, f"eq_ratio_{bucket_name}", 0.0)
            + getattr(deceased_portfolio, f"bd_ratio_{bucket_name}", 0.0)
            + getattr(deceased_portfolio, f"cs_ratio_{bucket_name}", 0.0)
        )

        for asset, component_attr in (
            ("eq", eq_attr), ("bd", bd_attr), ("cs", cs_attr)
        ):
            ratio_attr = f"{asset}_ratio_{bucket_name}"
            survivor_ratio = getattr(survivor_portfolio, ratio_attr, 0.0)
            deceased_ratio = getattr(deceased_portfolio, ratio_attr, 0.0)

            if survivor_total > EPS and survivor_target_total <= EPS:
                survivor_ratio = getattr(survivor_portfolio, component_attr) / survivor_total

            if deceased_total > EPS and deceased_target_total <= EPS:
                deceased_ratio = getattr(deceased_portfolio, component_attr) / deceased_total

            combined_ratio = (
                survivor_ratio * survivor_total + deceased_ratio * deceased_total
            ) / combined_total
            setattr(survivor_portfolio, ratio_attr, combined_ratio)
            setattr(deceased_portfolio, ratio_attr, 0.0)


def transfer_portfolio_to_survivor(deceased_portfolio, survivor_portfolio):
    """
    Transfer all modeled financial assets and real estate from one spouse to
    the surviving spouse while preserving asset class and tax character.

    The deceased portfolio is zeroed after transfer.
    """
    component_attrs = (
        "eq_pre", "bd_pre", "cs_pre",
        "eq_post", "bd_post", "cs_post",
        "eq_roth", "bd_roth", "cs_roth",
        "hsa_eq", "hsa_bd", "hsa_cs",
    )

    _merge_original_allocation_targets(deceased_portfolio, survivor_portfolio)

    for attr in component_attrs:
        setattr(survivor_portfolio, attr, getattr(survivor_portfolio, attr) + getattr(deceased_portfolio, attr))
        setattr(deceased_portfolio, attr, 0.0)

    survivor_portfolio.re_post += deceased_portfolio.re_post
    deceased_portfolio.re_post = 0.0


def get_pre_tax_ratios(sim_portfolio):
    """
    Returns current pre-tax allocation ratios.
    """
    total_pre = sim_portfolio.eq_pre + sim_portfolio.bd_pre + sim_portfolio.cs_pre

    if total_pre > 0:
        return {
            "equity": sim_portfolio.eq_pre / total_pre,
            "bonds": sim_portfolio.bd_pre / total_pre,
            "cash": sim_portfolio.cs_pre / total_pre,
        }

    # Fallback if portfolio is empty
    return {
        "equity": 1/3,
        "bonds": 1/3,
        "cash": 1/3,
    }

def apply_pre_tax_contribution(sim_portfolio, amount):
    """
    Applies a pre-tax contribution to a portfolio in-place.
    Allocation is proportional to existing pre-tax assets.
    """
    if amount <= 0:
        return

    total_pre = sim_portfolio.eq_pre + sim_portfolio.bd_pre + sim_portfolio.cs_pre

    if total_pre > 0:
        sim_portfolio.eq_pre += amount * (sim_portfolio.eq_pre / total_pre)
        sim_portfolio.bd_pre += amount * (sim_portfolio.bd_pre / total_pre)
        sim_portfolio.cs_pre += amount * (sim_portfolio.cs_pre / total_pre)
    else:
        sim_portfolio.eq_pre += amount * 1/3
        sim_portfolio.bd_pre += amount * 1/3
        sim_portfolio.cs_pre += amount * 1/3


def deduct_post_tax_amount(h_port, w_port, amount, sim_config):
    """
    Deduct a dollar amount from household post-tax assets.

    This is a pure asset-movement helper. It does not compute taxes.
    It removes funds proportionally from post-tax assets across the
    household and within each portfolio across eq/bd/cs post.

    Returns:
        actual_deducted (float): amount successfully removed
    """
    amount = float(max(amount, 0.0))
    if amount <= 0:
        return 0.0

    second_person_enabled = getattr(sim_config, "second_person_enabled", True)

    if h_port.total_value_post < 0.0:
        h_post = 0.0
    else:
        h_post = h_port.total_value_post

    if second_person_enabled:
        if w_port.total_value_post < 0.0:
            w_post = 0.0
        else:
            w_post = w_port.total_value_post
    else:
        w_post = 0.0

    total_post = h_post + w_post

    if total_post <= 0:
        return 0.0

    if amount <= total_post:
        to_take = amount
    else:
        to_take = total_post

    h_take = to_take * (h_post / total_post) if h_post > 0 else 0.0
    w_take = to_take - h_take if second_person_enabled else 0.0

    def deduct_from_one_port(port, take):
        take = float(max(take, 0.0))
        total = max(port.total_value_post, 0.0)
        if take <= 0 or total <= 0:
            return 0.0

        if take <= total:
            actual = take
        else:
            actual = total

        ratio = actual / total

        port.eq_post -= port.eq_post * ratio
        port.bd_post -= port.bd_post * ratio
        port.cs_post -= port.cs_post * ratio

        # safety clamp
        if port.eq_post < 0.0:
            port.eq_post = 0.0

        if port.bd_post < 0.0:
            port.bd_post = 0.0

        if port.cs_post < 0.0:
            port.cs_post = 0.0

        return actual

    deducted = 0.0
    deducted += deduct_from_one_port(h_port, h_take)

    if second_person_enabled:
        deducted += deduct_from_one_port(w_port, w_take)

    return deducted

    
def _withdraw_from_bucket(port, amount, bucket):
    amount = float(max(amount, 0.0))
    if amount <= 0.0:
        return 0.0

    if bucket == "post":
        total = port.total_value_post
        attrs = ("eq_post", "bd_post", "cs_post")
    elif bucket == "pre":
        total = port.total_value_pre
        attrs = ("eq_pre", "bd_pre", "cs_pre")
    elif bucket == "roth":
        total = port.total_value_roth
        attrs = ("eq_roth", "bd_roth", "cs_roth")
    elif bucket == "hsa":
        total = port.total_value_hsa
        attrs = ("hsa_eq", "hsa_bd", "hsa_cs")
    else:
        raise ValueError(f"Unknown bucket: {bucket}")

    total = max(total, 0.0)
    if total <= 0.0:
        return 0.0

    take = min(amount, total)
    ratio = take / total

    for attr in attrs:
        setattr(port, attr, getattr(port, attr) - getattr(port, attr) * ratio)

    _clamp_portfolio_components(port)

    return take


def _withdraw_from_real_estate(port, amount):
    """
    Withdraw from net real-estate equity.

    Real estate is treated as a simplified last-resort asset.
    Transaction costs, taxes, sale timing, and financing constraints
    are not modeled.
    """
    amount = float(max(amount, 0.0))
    available = float(max(port.re_post, 0.0))

    if amount <= 0.0 or available <= 0.0:
        return 0.0

    take = min(amount, available)
    port.re_post -= take

    if port.re_post < 0.0:
        port.re_post = 0.0

    return take


def apply_roth_contribution(sim_portfolio, amount):
    """
    Add new outside money to the Roth bucket.

    Contributions are allocated proportionally to the existing Roth
    allocation. If the Roth bucket is empty, use an equal allocation.
    """
    total_roth = (
        sim_portfolio.eq_roth
        + sim_portfolio.bd_roth
        + sim_portfolio.cs_roth
    )

    if total_roth > 0:
        sim_portfolio.eq_roth += (
            amount * sim_portfolio.eq_roth / total_roth
        )
        sim_portfolio.bd_roth += (
            amount * sim_portfolio.bd_roth / total_roth
        )
        sim_portfolio.cs_roth += (
            amount * sim_portfolio.cs_roth / total_roth
        )
    else:
        sim_portfolio.eq_roth += amount / 3
        sim_portfolio.bd_roth += amount / 3
        sim_portfolio.cs_roth += amount / 3

    return amount


def apply_hsa_contribution(sim_portfolio, amount):
    """
    Add new outside money to the HSA bucket.

    Contributions are allocated proportionally to the existing HSA
    allocation. If the HSA bucket is empty, use an equal allocation.
    """
    total_hsa = sim_portfolio.hsa_eq + sim_portfolio.hsa_bd + sim_portfolio.hsa_cs

    if total_hsa > 0:
        sim_portfolio.hsa_eq += amount * sim_portfolio.hsa_eq / total_hsa
        sim_portfolio.hsa_bd += amount * sim_portfolio.hsa_bd / total_hsa
        sim_portfolio.hsa_cs += amount * sim_portfolio.hsa_cs / total_hsa
    else:
        sim_portfolio.hsa_eq += amount / 3
        sim_portfolio.hsa_bd += amount / 3
        sim_portfolio.hsa_cs += amount / 3

    return amount


def convert_pre_tax_to_roth(sim_portfolio, amount):
    """
    Move assets proportionally from the pre-tax bucket to the Roth bucket.

    The conversion preserves the pre-tax asset mix:
        pre-tax equity -> Roth equity
        pre-tax bonds  -> Roth bonds
        pre-tax cash   -> Roth cash

    Returns the amount actually converted, capped at available pre-tax assets.
    """
    requested_amount = max(0.0, float(amount))
    available_pre_tax = max(
        0.0,
        float(sim_portfolio.total_value_pre),
    )

    if requested_amount <= 0.0 or available_pre_tax <= 0.0:
        return 0.0

    converted_amount = min(
        requested_amount,
        available_pre_tax,
    )

    conversion_ratio = (
        converted_amount / available_pre_tax
    )

    equity_converted = (
        sim_portfolio.eq_pre * conversion_ratio
    )
    bonds_converted = (
        sim_portfolio.bd_pre * conversion_ratio
    )
    cash_converted = (
        sim_portfolio.cs_pre * conversion_ratio
    )

    sim_portfolio.eq_pre -= equity_converted
    sim_portfolio.bd_pre -= bonds_converted
    sim_portfolio.cs_pre -= cash_converted

    sim_portfolio.eq_roth += equity_converted
    sim_portfolio.bd_roth += bonds_converted
    sim_portfolio.cs_roth += cash_converted

    _clamp_portfolio_components(sim_portfolio)

    return converted_amount



# NOTE ON TAXABLE WITHDRAWALS
# --------------------------
# These net-income functions move assets only.
#
# If a deficit requires drawing from pre-tax or HSA assets,
# the functions return the gross amounts withdrawn.
#
# Tax liabilities are calculated by the simulation core using
# the tax engine. Any additional taxes generated by these
# withdrawals are funded through the tax-funding engine.
#
# This avoids embedding tax law assumptions inside portfolioEngine.


def split_taxable_draw(amount, husband_balance, total):
    """Split one taxable bucket using its balances before the draw."""
    if amount <= 0.0 or total <= 0.0:
        return 0.0, 0.0
    if husband_balance >= total:
        return amount, 0.0
    if amount == total:
        return husband_balance, total - husband_balance
    husband_amount = amount * husband_balance / total
    return husband_amount, amount - husband_amount


def apply_net_income_couple(h_port, w_port, net_cash, state_draw=None):
    result = {
        "post_tax_used": 0.0,
        "pre_tax_used": 0.0,
        "roth_used": 0.0,
        "hsa_used": 0.0,
        "real_estate_used": 0.0,
        "uncovered": 0.0,
    }

    if net_cash >= 0:
        half = net_cash * 0.5

        h_total_post = h_port.total_value_post
        if h_total_post > 0.0:
            deposit_ratio = half / h_total_post
            h_port.eq_post += deposit_ratio * h_port.eq_post
            h_port.bd_post += deposit_ratio * h_port.bd_post
            h_port.cs_post += deposit_ratio * h_port.cs_post
        else:
            h_port.cs_post += half

        w_total_post = w_port.total_value_post
        if w_total_post > 0.0:
            deposit_ratio = half / w_total_post
            w_port.eq_post += deposit_ratio * w_port.eq_post
            w_port.bd_post += deposit_ratio * w_port.bd_post
            w_port.cs_post += deposit_ratio * w_port.cs_post
        else:
            w_port.cs_post += half

        return result

    deficit = -net_cash

    # Both portfolios are reduced by the same household withdrawal ratio.
    #
    # Let U be the household withdrawal, H and W be the individual
    # account balances, and T = H + W.
    #
    # The individual withdrawal amounts are U * H / T and U * W / T.
    # Dividing these amounts by their respective account balances
    # gives the same withdrawal ratio, U / T, for both portfolios.
    #
    # Consequently, individual withdrawal amounts and ratios are
    # unnecessary. Apply the household ratio directly to each asset.
    #
    # When exhausting an entire account class, the ratio is exactly
    # 1.0 and no division is necessary.

    # Post-tax
    total = h_port.total_value_post + w_port.total_value_post

    if total > 0.0:
        if deficit >= total:
            use_amount = total
            ratio = 1.0
        else:
            use_amount = deficit
            ratio = use_amount / total

        h_port.eq_post -= h_port.eq_post * ratio
        h_port.bd_post -= h_port.bd_post * ratio
        h_port.cs_post -= h_port.cs_post * ratio

        w_port.eq_post -= w_port.eq_post * ratio
        w_port.bd_post -= w_port.bd_post * ratio
        w_port.cs_post -= w_port.cs_post * ratio

        result["post_tax_used"] = use_amount
        deficit -= use_amount

        if deficit <= 0.0:
            return result

    # Pre-tax
    total = h_port.total_value_pre + w_port.total_value_pre

    if total > 0.0:
        if deficit >= total:
            use_amount = total
            ratio = 1.0
        else:
            use_amount = deficit
            ratio = use_amount / total

        if state_draw is not None:
            state_draw.husband_traditional, state_draw.wife_traditional = split_taxable_draw(
                use_amount, h_port.total_value_pre, total)

        h_port.eq_pre -= h_port.eq_pre * ratio
        h_port.bd_pre -= h_port.bd_pre * ratio
        h_port.cs_pre -= h_port.cs_pre * ratio

        w_port.eq_pre -= w_port.eq_pre * ratio
        w_port.bd_pre -= w_port.bd_pre * ratio
        w_port.cs_pre -= w_port.cs_pre * ratio

        result["pre_tax_used"] = use_amount
        deficit -= use_amount

        if deficit <= 0.0:
            return result

    # Roth
    total = h_port.total_value_roth + w_port.total_value_roth

    if total > 0.0:
        if deficit >= total:
            use_amount = total
            ratio = 1.0
        else:
            use_amount = deficit
            ratio = use_amount / total

        h_port.eq_roth -= h_port.eq_roth * ratio
        h_port.bd_roth -= h_port.bd_roth * ratio
        h_port.cs_roth -= h_port.cs_roth * ratio

        w_port.eq_roth -= w_port.eq_roth * ratio
        w_port.bd_roth -= w_port.bd_roth * ratio
        w_port.cs_roth -= w_port.cs_roth * ratio

        result["roth_used"] = use_amount
        deficit -= use_amount

        if deficit <= 0.0:
            return result

    # HSA
    total = h_port.total_value_hsa + w_port.total_value_hsa

    if total > 0.0:
        if deficit >= total:
            use_amount = total
            ratio = 1.0
        else:
            use_amount = deficit
            ratio = use_amount / total

        if state_draw is not None:
            state_draw.husband_hsa, state_draw.wife_hsa = split_taxable_draw(
                use_amount, h_port.total_value_hsa, total)

        h_port.hsa_eq -= h_port.hsa_eq * ratio
        h_port.hsa_bd -= h_port.hsa_bd * ratio
        h_port.hsa_cs -= h_port.hsa_cs * ratio

        w_port.hsa_eq -= w_port.hsa_eq * ratio
        w_port.hsa_bd -= w_port.hsa_bd * ratio
        w_port.hsa_cs -= w_port.hsa_cs * ratio

        result["hsa_used"] = use_amount
        deficit -= use_amount

        if deficit <= 0.0:
            return result

    # Real estate
    if h_port.re_post <= 0.0 and w_port.re_post <= 0.0:
        result["uncovered"] = deficit
        return result

    if h_port.re_post >= w_port.re_post:
        real_estate_order = [h_port, w_port]
    else:
        real_estate_order = [w_port, h_port]

    for port in real_estate_order:
        used = _withdraw_from_real_estate(port, deficit)
        result["real_estate_used"] += used
        deficit -= used

        if deficit <= 0.0:
            return result

    result["uncovered"] = deficit

    return result



def apply_net_income_single(port, net_cash, state_draw=None):
    result = {
        "post_tax_used": 0.0,
        "pre_tax_used": 0.0,
        "roth_used": 0.0,
        "hsa_used": 0.0,
        "real_estate_used": 0.0,
        "uncovered": 0.0,
    }

    if net_cash >= 0:
        total_post = (port.total_value_post)
        if total_post > 0.0:
            port.eq_post += net_cash * port.eq_post / total_post
            port.bd_post += net_cash * port.bd_post / total_post
            port.cs_post += net_cash * port.cs_post / total_post
        else:
            port.cs_post += net_cash
        return result

    deficit = (-net_cash)

    # Post-tax
    total = port.total_value_post

    if total > 0.0:
        if deficit >= total:
            use_amount = total
            ratio = 1.0
        else:
            use_amount = deficit
            ratio = use_amount / total

        port.eq_post -= port.eq_post * ratio
        port.bd_post -= port.bd_post * ratio
        port.cs_post -= port.cs_post * ratio

        result["post_tax_used"] = use_amount
        deficit -= use_amount

        if deficit <= 0.0:
            return result

    # Pre-tax
    total = port.total_value_pre

    if total > 0.0:
        if deficit >= total:
            use_amount = total
            ratio = 1.0
        else:
            use_amount = deficit
            ratio = use_amount / total

        if state_draw is not None:
            state_draw.husband_traditional = use_amount

        port.eq_pre -= port.eq_pre * ratio
        port.bd_pre -= port.bd_pre * ratio
        port.cs_pre -= port.cs_pre * ratio

        result["pre_tax_used"] = use_amount
        deficit -= use_amount

        if deficit <= 0.0:
            return result

    # Roth
    total = port.total_value_roth

    if total > 0.0:
        if deficit >= total:
            use_amount = total
            ratio = 1.0
        else:
            use_amount = deficit
            ratio = use_amount / total

        port.eq_roth -= port.eq_roth * ratio
        port.bd_roth -= port.bd_roth * ratio
        port.cs_roth -= port.cs_roth * ratio

        result["roth_used"] = use_amount
        deficit -= use_amount

        if deficit <= 0.0:
            return result

    # HSA
    total = port.total_value_hsa

    if total > 0.0:
        if deficit >= total:
            use_amount = total
            ratio = 1.0
        else:
            use_amount = deficit
            ratio = use_amount / total

        if state_draw is not None:
            state_draw.husband_hsa = use_amount

        port.hsa_eq -= port.hsa_eq * ratio
        port.hsa_bd -= port.hsa_bd * ratio
        port.hsa_cs -= port.hsa_cs * ratio

        result["hsa_used"] = use_amount
        deficit -= use_amount

        if deficit <= 0.0:
            return result

    # Real estate
    if deficit > 0.0:
        used = _withdraw_from_real_estate(port, deficit)
        result["real_estate_used"] += used
        deficit -= used

    if deficit > 0.0:
        result["uncovered"] = deficit

    return result