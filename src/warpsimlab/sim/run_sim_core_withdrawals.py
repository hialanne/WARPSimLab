# run_sim_core_withdrawals.py

from .simulationObject import StateTaxDraw, StateTaxIncome
from .engines import (
    portfolioEngine,
    incomeEngine,
    withdrawalEngine,
    taxEngine, taxStateEngine,
    taxFundingEngine,
    rothEngine,
    medicareEngine,
    diagnosticEngine,
)

# -----------------------------------------------------------------------------
# Withdrawal-mode yearly simulation
# -----------------------------------------------------------------------------
#
# This file implements the yearly core logic for the income/withdrawal
# simulation path.
#
# In this mode, the simulator models household income together with a selected
# retirement withdrawal strategy. Instead of using projected household expenses
# to determine portfolio funding needs, the configured withdrawal strategy
# determines how much is withdrawn from the portfolio.
#
# This path is intended to evaluate the consequences of withdrawal strategies,
# such as percentage-based withdrawals, inflation-adjusted withdrawals, and
# fixed-dollar withdrawals. It shows how those strategies interact with income,
# taxes, RMDs, Roth flows, investment returns, fund expenses, and the remaining
# portfolio over time.
#
# Withdrawal mode is intentionally separate from expense mode. The two yearly
# paths contain substantial similar logic, but keeping each path complete and
# explicit makes the financial sequence easier to read, audit, test, and reason
# about. Readability of the simulation model is preferred over minimizing
# duplicated code.
# -----------------------------------------------------------------------------


def simulate_withdrawal_year(
    h_port,
    w_port,
    husband,
    wife,
    sim_data,
    year,
    year_cache,
    curr_h_age,
    curr_w_age,
    year_returns,
    second_person_enabled,
    husband_alive,
    wife_alive,
    irmaa_result,
    year_result):

    # -------------------------------------------------------------------------
    # Withdrawal-mode yearly flow
    # -------------------------------------------------------------------------
    #
    #  1. Calculate RMD requirements from opening pre-tax balances.
    #  2. Preserve the opening portfolio value for percentage withdrawals.
    #  3. Calculate taxable investment income from opening balances, net of fund expenses.
    #  4. Apply total investment returns, then deduct fund expenses from financial assets.
    #  5. Determine funded QCDs and taxable RMDs.
    #  6. Calculate household income and reportable investment income.
    #  7. Prepare Roth contributions and execute permitted conversions.
    #  8. Calculate payroll taxes and Medicare obligations.
    #  9. Execute RMDs, QCDs and scheduled gross retirement withdrawals.
    # 10. Fund additional Medicare obligations and requested Roth contributions.
    # 11. Calculate income taxes and available household cash.
    # 12. Reduce discretionary Roth contributions when required to pay taxes.
    # 13. Resolve remaining tax funding requirements.
    # 14. Deposit funded Roth contributions and reinvest excess RMDs.
    # 15. Rebalance the portfolio if requested.
    # 16. Build the reporting values returned to run_sim_core.py.
    #
    # Investment distributions remain invested in their originating accounts.
    # Taxes and Medicare reduce spending from gross retirement withdrawals.
    # Mandatory obligations may require additional portfolio withdrawals.
    # -------------------------------------------------------------------------

    # RMD amounts are needed for income reporting. Actual RMD withdrawal
    # occurs inside calculate_retirement_withdrawal() in Withdrawal mode.
    sim_config = sim_data.config
    run_context = sim_data.run
    path_context = sim_data.path
    roth_active_this_year = (
        run_context.roth_flows_active
        and path_context.roth_active_years[year]
    )

    rmd_h = 0.0
    rmd_w = 0.0

    if curr_h_age >= run_context.husband_rmd_start_age and husband_alive:
        if sim_config.include_rmd:
            rmd_h = withdrawalEngine.calculate_rmds(
                h_port, curr_h_age, sim_config, run_context.husband_rmd_start_age)

    if second_person_enabled and curr_w_age >= run_context.wife_rmd_start_age and wife_alive:
        if sim_config.include_rmd:
            rmd_w = withdrawalEngine.calculate_rmds(
                w_port, curr_w_age, sim_config, run_context.wife_rmd_start_age)

    # Capture the portfolio before growth in the first withdrawal year.
    opening_portfolio = None
    if path_context.ret_withdraw_base_dollars is None:
        opening_portfolio = h_port.total_value
        if second_person_enabled:
            opening_portfolio += w_port.total_value

    # Measure taxable distributions on opening balances. Total returns reinvest them in place.
    state_income = None
    if run_context.state_income_required:
        state_income = StateTaxIncome()

    (
        bond_interest, cash_interest, qualified_equity_distributions,
        post_tax_total, husband_post_tax_total, wife_post_tax_total
    ) = portfolioEngine.estimate_household_post_tax_income_components(
        h_port, w_port, sim_config, year_returns["eq"], year_returns["bd"], year_returns["cs"],
        run_context=run_context, state_income=state_income)

    fund_expense_rate = 0.0
    if sim_config.use_fund_expenses:
        fund_expense_rate = sim_config.fund_expense

    fund_expenses = portfolioEngine.apply_total_returns_and_fund_expenses(h_port, year_returns, fund_expense_rate)
    if second_person_enabled:
        fund_expenses += portfolioEngine.apply_total_returns_and_fund_expenses(w_port, year_returns, fund_expense_rate)

    qcd_h = 0.0
    qcd_w = 0.0
    qcd_offset_h = 0.0
    qcd_offset_w = 0.0
    taxable_rmd_h = rmd_h
    taxable_rmd_w = rmd_w

    if sim_config.qcd_settings["husband"]["enabled"] and husband_alive:
        result = withdrawalEngine.calculate_qcd(
            h_port, "husband", curr_h_age, husband_alive, rmd_h, year, sim_config,
            run_context=run_context, path_context=path_context)

        qcd_h = result["qcd"]
        qcd_offset_h = result["rmd_offset"]
        taxable_rmd_h = result["taxable_rmd"]

    if second_person_enabled and sim_config.qcd_settings["wife"]["enabled"] and wife_alive:
        result = withdrawalEngine.calculate_qcd(
            w_port, "wife", curr_w_age, wife_alive, rmd_w, year, sim_config,
            run_context=run_context, path_context=path_context)

        qcd_w = result["qcd"]
        qcd_offset_w = result["rmd_offset"]
        taxable_rmd_w = result["taxable_rmd"]

    # Market losses may leave insufficient assets to satisfy the full RMD.
    if taxable_rmd_h > 0.0:
        available = h_port.total_value_pre - qcd_h
        if available < 0.0:
            available = 0.0
        if taxable_rmd_h > available:
            taxable_rmd_h = available

    if second_person_enabled and taxable_rmd_w > 0.0:
        available = w_port.total_value_pre - qcd_w
        if available < 0.0:
            available = 0.0
        if taxable_rmd_w > available:
            taxable_rmd_w = available

    income = incomeEngine.calculate_income_breakdown(
        husband, wife, curr_h_age, curr_w_age, taxable_rmd_h, taxable_rmd_w, year,
        husband_alive, wife_alive, sim_config, run_context=run_context, path_context=path_context,
        use_year_cache=True, state_income=state_income)

    # Includes funded taxable RMDs. Reinvested distributions are reported separately.
    cash_before_draw = income["total"]
    income["by_class"]["roth_conversion"] = 0.0

    income["by_class"]["bond_interest"] += bond_interest
    income["by_class"]["cash_interest"] += cash_interest
    income["by_class"]["qualified_equity_distributions"] += qualified_equity_distributions

    income["total"] += post_tax_total
    income["by_person"]["husband"] += husband_post_tax_total

    if second_person_enabled:
        income["by_person"]["wife"] += wife_post_tax_total

    # Wife is populated even if disabled.  Performance work.
    payroll_wages_husband = income["work_by_person"]["husband"]
    payroll_wages_wife = income["work_by_person"]["wife"]

    # Withdrawal mode does not currently make traditional 401k or HSA contributions.
    h_401k_employee = 0.0
    h_401k_employer = 0.0
    w_401k_employee = 0.0
    w_401k_employer = 0.0

    h_hsa = {"employee": 0.0, "employer": 0.0, "total": 0.0}
    w_hsa = {"employee": 0.0, "employer": 0.0, "total": 0.0}

    emergency_pre_tax_used = 0.0
    qualified_hsa_withdrawal = 0.0
    uncovered_expense = 0.0
    cash_flow_shortfall = 0.0
    final_tax_delta = 0.0
    final_tax_delta_deducted = 0.0
    final_tax_delta_uncovered = 0.0

    # Prepare requested Roth flows.
    husband_roth_conversion = 0.0
    wife_roth_conversion = 0.0
    roth_conversion_total = 0.0
    requested_roth_contribution_total = 0.0

    if roth_active_this_year:
        requested_roth_flows = rothEngine.prepare_requested_roth_flows(
            curr_husband_age=curr_h_age,
            curr_wife_age=curr_w_age,
            year=year,
            payroll_wages_husband=payroll_wages_husband,
            payroll_wages_wife=payroll_wages_wife,
            second_person_enabled=second_person_enabled,
            husband_alive=husband_alive,
            wife_alive=wife_alive,
            sim_config=sim_config, path_context=path_context)

        requested_roth_contribution_total = requested_roth_flows["requested_contribution_total"]
        roth_conversion = requested_roth_flows[rothEngine.ROTH_CONVERSION]

        if roth_conversion["total"] > 0.0:
            # Reserve mandatory distributions before converting pre-tax assets.
            roth_conversion["husband"] = min(
                roth_conversion["husband"], max(0.0, float(h_port.total_value_pre) - max(rmd_h, qcd_h)))

            if second_person_enabled:
                roth_conversion["wife"] = min(
                    roth_conversion["wife"], max(0.0, float(w_port.total_value_pre) - max(rmd_w, qcd_w)))
            else:
                roth_conversion["wife"] = 0.0

            roth_conversion["total"] = roth_conversion["husband"] + roth_conversion["wife"]

            applied_roth_conversions = rothEngine.apply_roth_conversions(
                husband_portfolio=h_port,
                wife_portfolio=w_port,
                requested_flows=requested_roth_flows,
                second_person_enabled=second_person_enabled)

            husband_roth_conversion = applied_roth_conversions["husband"]
            wife_roth_conversion = applied_roth_conversions["wife"]
            roth_conversion_total = applied_roth_conversions["total"]

            income["by_class"]["roth_conversion"] = roth_conversion_total

    if state_income is not None:
        taxStateEngine.complete_state_tax_income(
            state_income, husband_alive, wife_alive, payroll_wages_husband, payroll_wages_wife,
            h_401k_employee, w_401k_employee, husband_roth_conversion, wife_roth_conversion)

    # Payroll taxes
    if year_cache["payroll_tax_result"] is None:
        year_cache["payroll_tax_result"] = taxEngine.calculate_employee_payroll_tax_split(
            husband_wages=payroll_wages_husband,
            wife_wages=payroll_wages_wife,
            year_cache=year_cache,
            sim_config=sim_config,
        )

    (
        social_security_payroll_tax,
        medicare_tax,
        additional_medicare_tax,
        payroll_tax,
    ) = year_cache["payroll_tax_result"]

    # Baseline Medicare insurance costs
    medicare_cost = path_context.medicare_cost_year_cache[year]

    if medicare_cost is None:
        medicare_cost = medicareEngine.calculate_household_medicare_cost(
            husband, wife, curr_h_age, curr_w_age, year,
            second_person_enabled, husband_alive, wife_alive,
            sim_config, path_context=path_context)

        path_context.medicare_cost_year_cache[year] = medicare_cost

    mandatory_medicare_cost = medicare_cost["total"] + irmaa_result["total"]

    minimum_cash_draw = mandatory_medicare_cost - cash_before_draw
    if minimum_cash_draw < 0.0:
        minimum_cash_draw = 0.0

    state_draw = None
    if state_income is not None:
        state_draw = StateTaxDraw()

    wd = withdrawalEngine.calculate_retirement_withdrawal(
        h_port, w_port, husband, wife, year, sim_config,
        rmd_h=taxable_rmd_h + qcd_offset_h, rmd_w=taxable_rmd_w + qcd_offset_w,
        qcd_h=qcd_h, qcd_w=qcd_w, additional_cash_needed=requested_roth_contribution_total,
        run_context=run_context, path_context=path_context, state_draw=state_draw,
        opening_portfolio=opening_portfolio, minimum_cash_draw=minimum_cash_draw)

    if state_draw is not None:
        state_draw.assign_survivor(husband_alive, wife_alive)
        state_draw.add_to(state_income)

    expense_amt = 0
    wd_pre_tax = wd["pre_tax"]
    portfolio_withdrawals = wd["total"] - wd["real_estate"] + wd["qcd"]
    excess_cash = 0.0
    wd_roth = wd.get("roth", 0.0)
    wd_hsa = wd.get("hsa", 0.0)
    taxable_hsa_withdrawal = wd_hsa

    withdrawal_uncovered = max(0.0, float(wd.get("uncovered", 0.0)))

    if requested_roth_contribution_total > 0.0:
        roth_funding_result = rothEngine.resolve_contribution_shortfall(
            requested_flows=requested_roth_flows,
            uncovered_amount=withdrawal_uncovered,
        )

        funded_roth_contributions = roth_funding_result["funded_contributions"]
        uncovered_expense = roth_funding_result["remaining_uncovered"]
    else:
        funded_roth_contributions = run_context.zero_funded_roth_contributions
        uncovered_expense = withdrawal_uncovered

    # Separate withdrawal cash used for Roth contributions from household spending.
    retirement_cash = rothEngine.separate_retirement_contribution_funding(
        withdrawal_result=wd,
        actual_contribution_total=funded_roth_contributions["total"],
        sim_config=sim_config,
    )

    additional_withdrawal_cash = retirement_cash["household"]
    husband_additional_withdrawal = retirement_cash["husband"]
    wife_additional_withdrawal = retirement_cash["wife"]

    income["total"] += additional_withdrawal_cash
    income["by_person"]["husband"] += husband_additional_withdrawal

    if second_person_enabled:
        income["by_person"]["wife"] += wife_additional_withdrawal

    income["non_taxable_income"] = income.get("non_taxable_income", 0.0) + additional_withdrawal_cash

    if qualified_equity_distributions > income["total"] + 1.0:
        diagnosticEngine.raise_internal_error("Qualified dividends exceed total income", sim_config,
                                              context={"year": year, "qualified_equity_distributions": qualified_equity_distributions,
                                                       "income_total": income["total"],
                                                       "difference": qualified_equity_distributions - income["total"]}, run_context=run_context, path_context=path_context)

    qualified_equity_distributions = income["by_class"]["qualified_equity_distributions"]

    gross_social_security = income["by_class"]["ss"]
    tax_exempt_interest = income.get("tax_exempt_interest", 0.0)
    tax_exempt_interest = float(tax_exempt_interest)
    if tax_exempt_interest < 0.0:
        tax_exempt_interest = 0.0

    ordinary_income = (
        income["total"]
        - qualified_equity_distributions
        - income["non_taxable_income"]
        + wd_pre_tax
        + wd_hsa
        + roth_conversion_total
    )

    (
        federal_ordinary_tax,
        federal_qualified_dividend_tax,
        state_income_tax,
        total_tax,
        federal_marginal_rate,
    ) = taxEngine.calculate_total_income_tax_split(
        ordinary_income=ordinary_income,
        qualified_equity_distributions=qualified_equity_distributions,
        year_cache=year_cache,
        sim_config=sim_config, run_context=run_context,
        gross_social_security=gross_social_security,
        tax_exempt_interest=tax_exempt_interest, state_income=state_income)

    total_tax += payroll_tax
    baseline_total_tax = total_tax

    taxes_enabled = (
        sim_config.calculate_income_taxes
        or sim_config.calculate_payroll_taxes
        or sim_config.calculate_state_taxes
    )

    cash_available_after_medicare = cash_before_draw + additional_withdrawal_cash - mandatory_medicare_cost
    if cash_available_after_medicare < 0.0:
        cash_available_after_medicare = 0.0

    initial_tax_cash_shortfall = 0.0
    if taxes_enabled and total_tax > cash_available_after_medicare:
        initial_tax_cash_shortfall = total_tax - cash_available_after_medicare

    # Taxes take priority over discretionary Roth contributions. Cash already withdrawn for
    # a contribution can be redirected to taxes before another portfolio withdrawal is made.
    if initial_tax_cash_shortfall > 0.0 and funded_roth_contributions["total"] > 0.0:
        revised_roth_funding = rothEngine.resolve_contribution_shortfall(
            requested_flows=requested_roth_flows,
            uncovered_amount=withdrawal_uncovered + initial_tax_cash_shortfall,
        )
        revised_funded_roth_contributions = revised_roth_funding["funded_contributions"]

        if revised_funded_roth_contributions["total"] < funded_roth_contributions["total"]:
            revised_retirement_cash = rothEngine.separate_retirement_contribution_funding(
                withdrawal_result=wd,
                actual_contribution_total=revised_funded_roth_contributions["total"],
                sim_config=sim_config,
            )

            released_household_cash = revised_retirement_cash["household"] - additional_withdrawal_cash
            released_husband_cash = revised_retirement_cash["husband"] - husband_additional_withdrawal
            released_wife_cash = revised_retirement_cash["wife"] - wife_additional_withdrawal

            cash_available_after_medicare += released_household_cash
            income["total"] += released_household_cash
            income["by_person"]["husband"] += released_husband_cash

            if second_person_enabled:
                income["by_person"]["wife"] += released_wife_cash

            income["non_taxable_income"] += released_household_cash

            funded_roth_contributions = revised_funded_roth_contributions
            retirement_cash = revised_retirement_cash
            additional_withdrawal_cash = retirement_cash["household"]
            husband_additional_withdrawal = retirement_cash["husband"]
            wife_additional_withdrawal = retirement_cash["wife"]

    income["by_class"]["withdrawal"] = additional_withdrawal_cash

    tax_shortfall = total_tax - cash_available_after_medicare
    tax_funding_uncovered = 0.0

    final_tax_delta = 0.0
    final_tax_delta_deducted = 0.0
    final_tax_delta_uncovered = 0.0

    # Fund taxes that cannot be paid from existing household cash.
    # Unlike Expense mode, retirement withdrawals are gross amounts.
    # Additional withdrawals are required only when available cash
    # is insufficient to pay taxes.

    if tax_shortfall > 0.0:
        balances = taxFundingEngine.get_household_funding_balances(
            h_port, w_port, second_person_enabled)

        ownership = None
        if state_income is not None:
            ownership = taxFundingEngine.FundingOwnership(
                h_port.total_value_pre, h_port.total_value_hsa, husband_alive, wife_alive)

        initial_tax_result = (federal_ordinary_tax, federal_qualified_dividend_tax,
                              state_income_tax, total_tax - payroll_tax, federal_marginal_rate)

        # Each numerical trial uses the original income basis.
        # Additional taxable withdrawals are not cumulative.
        # Payroll taxes remain unchanged.


        try:
            tax_funding = taxFundingEngine.solve_tax_funding(
                tax_shortfall, balances, initial_tax_result,
                ordinary_income, qualified_equity_distributions,
                year_cache, sim_config, run_context,
                gross_social_security, tax_exempt_interest,
                state_income=state_income, ownership=ownership)

        except taxFundingEngine.TaxFundingConvergenceError as exc:
            diagnosticEngine.raise_internal_error(
                str(exc), sim_config,
                context={"year": year, "tax_shortfall": tax_shortfall,
                         "ordinary_income": ordinary_income, "balances": balances},
                run_context=run_context, path_context=path_context)

        additional_funding = 0.0
        husband_funding = 0.0
        wife_funding = 0.0

        # Execute the calculated gross withdrawal exactly once.

        if tax_funding.withdrawal > 0.0:
            actual_draw = None
            if ownership is not None:
                actual_draw = StateTaxDraw()

            closure_result = withdrawalEngine._withdraw_cash_by_order(
                h_port, w_port, tax_funding.withdrawal, sim_config, actual_draw)

            additional_funding = closure_result["total"]
            portfolio_withdrawals += additional_funding - closure_result["real_estate"]
            husband_funding = closure_result["by_person"]["husband"]
            wife_funding = closure_result["by_person"]["wife"]

            wd_pre_tax += closure_result["pre_tax"]
            wd_roth += closure_result["roth"]
            wd_hsa += closure_result["hsa"]
            taxable_hsa_withdrawal += closure_result["hsa"]

            actual_taxable = closure_result["pre_tax"] + closure_result["hsa"]
            ordinary_income += actual_taxable

            # Post actual owner amounts and verify the predicted withdrawal.
            matches = taxFundingEngine.reconcile_funding_draw(
                tax_funding, actual_taxable, balances, ownership, actual_draw, state_income)

            if matches and actual_taxable > 0.0:
                tax_result = tax_funding.tax_result
            else:
                tax_result = taxEngine.calculate_total_income_tax_split(
                    ordinary_income, qualified_equity_distributions,
                    year_cache, sim_config, run_context,
                    gross_social_security=gross_social_security,
                    tax_exempt_interest=tax_exempt_interest, state_income=state_income)

            (federal_ordinary_tax, federal_qualified_dividend_tax,
             state_income_tax, total_tax, federal_marginal_rate) = tax_result

            total_tax += payroll_tax

        # Reconcile the actual tax liability with household cash
        # and the additional cash withdrawn from the portfolio.

        residual = total_tax - cash_available_after_medicare - additional_funding

        if not tax_funding.insufficient_assets and residual > taxFundingEngine.TAX_FUNDING_TOLERANCE + 1e-6:
            diagnosticEngine.raise_internal_error(
                "Tax funding closure left unpaid taxes despite available assets", sim_config,
                context={"year": year, "residual": residual,
                         "tax_funding": tax_funding, "additional_funding": additional_funding},
                run_context=run_context, path_context=path_context)

        # Return excess cash from convergence or a tax credit to the
        # post-tax portfolio. Allocate the returned cash in
        # proportion to each person's tax-funding withdrawal.
        #
        # The original taxable withdrawals remain taxable even
        # though some of the proceeds are subsequently deposited.

        if residual < -1e-6:
            excess_cash = -residual

            if second_person_enabled and not husband_alive:
                husband_excess = 0.0
                wife_excess = excess_cash
            elif second_person_enabled and not wife_alive:
                husband_excess = excess_cash
                wife_excess = 0.0
            else:
                husband_excess = excess_cash * husband_funding / additional_funding
                wife_excess = excess_cash - husband_excess

            if husband_excess > 0.0:
                portfolioEngine.apply_net_income_single(h_port, husband_excess)

            if second_person_enabled and wife_excess > 0.0:
                portfolioEngine.apply_net_income_single(w_port, wife_excess)

            # A credit can also free existing household cash. Deposit it
            # above, but never report it as a negative funding withdrawal.
            if excess_cash >= additional_funding:
                husband_funding = 0.0
                wife_funding = 0.0
                additional_funding = 0.0
            else:
                husband_funding -= husband_excess
                wife_funding -= wife_excess
                additional_funding -= excess_cash
            residual = 0.0

        # Record the additional household cash retained for taxes.
        # Taxable withdrawals are accounted for separately when
        # calculating ordinary income.

        income["total"] += additional_funding
        income["by_person"]["husband"] += husband_funding

        if second_person_enabled:
            income["by_person"]["wife"] += wife_funding

        income["non_taxable_income"] += additional_funding
        income["by_class"]["tax_funding_withdrawal"] = additional_funding

        # Numerical convergence within tolerance is considered fully funded.
        # Genuine asset exhaustion remains reportable regardless of tolerance.
        if tax_funding.insufficient_assets and residual > 1e-6:
            tax_funding_uncovered = residual

        # Separate incremental taxes from the original tax liability.
        # For reporting purposes, consider the original tax liability
        # funded before the incremental taxes generated by closure.

        final_tax_delta = total_tax - baseline_total_tax

        incremental_tax = max(0.0, final_tax_delta)
        final_tax_delta_uncovered = min(tax_funding_uncovered, incremental_tax)
        final_tax_delta_deducted = incremental_tax - final_tax_delta_uncovered

    # Calculate final federal income after all taxable withdrawals.
    final_ordinary_income = ordinary_income
    if final_ordinary_income < 0.0:
        final_ordinary_income = 0.0

    final_qualified_distributions = qualified_equity_distributions
    if final_qualified_distributions < 0.0:
        final_qualified_distributions = 0.0

    federal_ordinary_income, taxable_social_security = taxEngine.calculate_federal_ordinary_income(
        final_ordinary_income, final_qualified_distributions,
        gross_social_security, tax_exempt_interest, year_cache)

    federal_agi = federal_ordinary_income + final_qualified_distributions

    federal_bracket_context = taxEngine.get_federal_ordinary_bracket_context(
        federal_ordinary_income, year_cache, sim_config)

    # The same missing withdrawal dollars can also cover unpaid Medicare and taxes.
    mandatory_gap = tax_funding_uncovered
    if minimum_cash_draw > additional_withdrawal_cash:
        mandatory_gap += minimum_cash_draw - additional_withdrawal_cash

    funding_gap = uncovered_expense
    if mandatory_gap > funding_gap:
        funding_gap = mandatory_gap

    # Suppress floating-point residue in fully funded households.
    if funding_gap < 1e-6:
        funding_gap = 0.0
        
    # Final current-year MAGI after retirement and tax-funding withdrawals.
    magi = medicareEngine.calculate_irmaa_magi(federal_agi, tax_exempt_interest)

    # Deposit only Roth contributions that were actually funded.
    if funded_roth_contributions["total"] > 0.0:
        deposited_roth_contributions = rothEngine.deposit_funded_roth_contributions(
            husband_portfolio=h_port,
            wife_portfolio=w_port,
            funded_contributions=funded_roth_contributions,
            second_person_enabled=second_person_enabled,
        )

        if abs(deposited_roth_contributions["total"] - funded_roth_contributions["total"]) > 1e-6:
            diagnosticEngine.raise_internal_error("Deposited Roth contributions do not match the funded contribution total", sim_config,
                                                  context={"year": year,
                                                           "deposited_total": deposited_roth_contributions["total"],
                                                           "funded_total": funded_roth_contributions["total"],
                                                           "difference": deposited_roth_contributions["total"] - funded_roth_contributions["total"]}, run_context=run_context, path_context=path_context)

    # Reinvest excess RMD cash after mandatory obligations have been paid.
    reinvested_rmd = 0.0
    if wd["rmd"] > 0.0 and tax_shortfall < 0.0:
        # QCDs count toward the schedule, but only cash RMDs can be reinvested.
        scheduled_cash = wd["scheduled"] - wd["qcd"]
        if scheduled_cash < 0.0:
            scheduled_cash = 0.0

        if wd["rmd"] > scheduled_cash:
            reinvested_rmd = wd["rmd"] - scheduled_cash
            available_cash = cash_available_after_medicare - total_tax
            if reinvested_rmd > available_cash:
                reinvested_rmd = available_cash

            # Return the surplus in proportion to each owner's cash RMD.
            if taxable_rmd_w <= 0.0:
                portfolioEngine.apply_net_income_single(h_port, reinvested_rmd)
            elif taxable_rmd_h <= 0.0:
                portfolioEngine.apply_net_income_single(w_port, reinvested_rmd)
            else:
                husband_share = reinvested_rmd * taxable_rmd_h / wd["rmd"]
                portfolioEngine.apply_net_income_single(h_port, husband_share)
                portfolioEngine.apply_net_income_single(w_port, reinvested_rmd - husband_share)

    if sim_config.rebalance_every_year:
        portfolioEngine.rebalance(h_port, sim_config, run_context=run_context)
        if second_person_enabled:
            portfolioEngine.rebalance(w_port, sim_config, run_context=run_context)

    # Reporting values.

    if taxes_enabled:
        net_income = income["total"] - total_tax
    else:
        net_income = income["total"]

    if second_person_enabled:
        ira_401k = h_401k_employee + h_401k_employer + w_401k_employee + w_401k_employer
        employee_401k_total = h_401k_employee + w_401k_employee
    else:
        ira_401k = h_401k_employee + h_401k_employer
        employee_401k_total = h_401k_employee

    hsa_employee_total = h_hsa["employee"] + (w_hsa["employee"] if second_person_enabled else 0.0)
    hsa_employer_total = h_hsa["employer"] + (w_hsa["employer"] if second_person_enabled else 0.0)
    hsa_total_contributions = hsa_employee_total + hsa_employer_total

    gross_income = income["total"] + employee_401k_total + emergency_pre_tax_used + hsa_employee_total

    # Retirement-mode income already excludes withdrawal cash redirected into Roth contributions.
    net_profit = net_income - post_tax_total - mandatory_medicare_cost - reinvested_rmd

    if second_person_enabled:
        husband_income_for_tax_alloc = income["by_person"]["husband"] + husband_roth_conversion
        wife_income_for_tax_alloc = income["by_person"]["wife"] + wife_roth_conversion

        expected_person_income_total = income["total"] + emergency_pre_tax_used + roth_conversion_total
        actual_person_income_total = husband_income_for_tax_alloc + wife_income_for_tax_alloc

        if abs(actual_person_income_total - expected_person_income_total) > 1.0:
            diagnosticEngine.raise_internal_error("Person-level income does not match household income", sim_config,
                                                  context={"year": year, "second_person_enabled": second_person_enabled,
                                                           "income_total": income["total"],
                                                           "husband_income": income["by_person"]["husband"],
                                                           "wife_income": income["by_person"]["wife"],
                                                           "husband_roth_conversion": husband_roth_conversion,
                                                           "wife_roth_conversion": wife_roth_conversion,
                                                           "emergency_pre_tax_used": emergency_pre_tax_used,
                                                           "expected_total": expected_person_income_total,
                                                           "actual_total": actual_person_income_total,
                                                           "difference": actual_person_income_total - expected_person_income_total}, run_context=run_context, path_context=path_context)

        husband_tax_alloc, wife_tax_alloc = taxEngine.allocate_tax_proportionally_couple(
            total_tax, husband_income_for_tax_alloc, wife_income_for_tax_alloc
        )

        net_income_husband = income["by_person"]["husband"] - husband_tax_alloc
        net_income_wife = income["by_person"]["wife"] - wife_tax_alloc
    else:
        net_income_husband = net_income
        net_income_wife = 0.0

    year_result.income = income
    year_result.gross_income = gross_income
    year_result.net_income = net_income
    year_result.net_profit = net_profit
    year_result.net_income_husband = net_income_husband
    year_result.net_income_wife = net_income_wife

    year_result.total_tax = total_tax
    year_result.federal_marginal_rate = federal_marginal_rate
    year_result.taxable_ordinary_income = federal_bracket_context["taxable_ordinary_income"]
    year_result.taxable_social_security = taxable_social_security
    year_result.federal_agi = federal_agi
    year_result.federal_bracket_lower_threshold = federal_bracket_context["lower_threshold"]
    year_result.federal_bracket_upper_threshold = federal_bracket_context["upper_threshold"]
    year_result.federal_ordinary_tax = federal_ordinary_tax
    year_result.federal_qualified_dividend_tax = federal_qualified_dividend_tax
    year_result.state_income_tax = state_income_tax

    year_result.payroll_tax = payroll_tax
    year_result.social_security_payroll_tax = social_security_payroll_tax
    year_result.medicare_tax = medicare_tax
    year_result.additional_medicare_tax = additional_medicare_tax

    year_result.medicare_cost_husband = medicare_cost["husband"]
    year_result.medicare_cost_wife = medicare_cost["wife"]
    year_result.medicare_cost = medicare_cost["total"]
    year_result.magi = magi

    year_result.irmaa_husband = irmaa_result["husband"]
    year_result.irmaa_wife = irmaa_result["wife"]
    year_result.irmaa = irmaa_result["total"]
    year_result.irmaa_lookback_magi = irmaa_result["lookback_magi"]
    year_result.irmaa_lookback_available = irmaa_result["lookback_available"]

    year_result.expense_amt = expense_amt
    year_result.uncovered_expense = uncovered_expense
    year_result.funding_gap = funding_gap
    year_result.scheduled_withdrawal = wd["scheduled"]
    year_result.reinvested_rmd = reinvested_rmd
    year_result.cash_flow_shortfall = cash_flow_shortfall

    year_result.rmd_h = rmd_h
    year_result.rmd_w = rmd_w

    year_result.qcd_h = qcd_h
    year_result.qcd_w = qcd_w
    year_result.qcd_rmd_offset_h = qcd_offset_h
    year_result.qcd_rmd_offset_w = qcd_offset_w
    year_result.taxable_rmd_h = taxable_rmd_h
    year_result.taxable_rmd_w = taxable_rmd_w

    year_result.pre_tax_withdrawal = emergency_pre_tax_used
    year_result.wd_roth = wd_roth
    year_result.wd_hsa = wd_hsa
    year_result.qualified_hsa_withdrawal = qualified_hsa_withdrawal
    year_result.taxable_hsa_withdrawal = taxable_hsa_withdrawal
    year_result.emergency_pre_tax_used = emergency_pre_tax_used

    year_result.ira_401k = ira_401k
    year_result.employee_401k_total = employee_401k_total
    year_result.hsa_employee_total = hsa_employee_total
    year_result.hsa_employer_total = hsa_employer_total
    year_result.hsa_total_contributions = hsa_total_contributions

    year_result.funded_roth_contributions = funded_roth_contributions
    year_result.roth_conversion_total = roth_conversion_total

    year_result.bond_interest = bond_interest
    year_result.cash_interest = cash_interest
    year_result.qualified_equity_distributions = qualified_equity_distributions

    year_result.fund_expenses = fund_expenses
    year_result.portfolio_withdrawals = portfolio_withdrawals
    year_result.savings_deposits = reinvested_rmd + excess_cash

    year_result.final_tax_delta = final_tax_delta
    year_result.final_tax_delta_deducted = final_tax_delta_deducted
    year_result.final_tax_delta_uncovered = final_tax_delta_uncovered

    year_result.pre_tax_withdrawal = wd_pre_tax
