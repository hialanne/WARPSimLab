# run_sim_core_expenses.py

from .engines import (
    portfolioEngine,
    incomeEngine,
    withdrawalEngine,
    expenseEngine,
    taxEngine,
    rothEngine,
    hsaEngine,
    medicareEngine,
    diagnosticEngine,
)

# -----------------------------------------------------------------------------
# Expense-mode yearly simulation
# -----------------------------------------------------------------------------
#
# This file implements the yearly core logic for the income/expense simulation
# path.
#
# In this mode, the simulator models the household's projected income and
# explicit household expenses year by year. Income, taxes, contributions,
# expenses, and any resulting cash-flow deficit or surplus determine how the
# portfolio changes.
#
# This path answers questions such as:
#   - What are the long-term consequences of the household's projected income
#     and spending?
#   - When does income stop covering expenses?
#   - How much portfolio funding is needed to cover cash-flow shortfalls?
#   - How do taxes, Roth flows, HSA flows, investment returns, and fund expenses
#     affect the resulting portfolio?
#
# Expense mode is intentionally separate from withdrawal mode. The two yearly
# paths contain substantial similar logic, but keeping each path complete and
# explicit makes the financial sequence easier to read, audit, test, and reason
# about. Readability of the simulation model is preferred over minimizing
# duplicated code.
# -----------------------------------------------------------------------------




def simulate_expense_year(
    h_port,
    w_port,
    husband,
    wife,
    expenses,
    sim_data,
    year,
    year_cache,
    curr_h_age,
    curr_w_age,
    year_returns,
    second_person_enabled,
    husband_alive,
    wife_alive,
    survivor_expense_factor,
    irmaa_result,
    year_result):

    # -------------------------------------------------------------------------
    # Expense-mode yearly flow
    # -------------------------------------------------------------------------
    #
    # The yearly calculation proceeds roughly in this order:
    #
    #   1. Calculate and withdraw required minimum distributions (RMDs).
    #
    #   2. Build household income from wages, Social Security, pensions,
    #      annuities, RMDs, special income, and taxable investment income.
    #
    #   3. Calculate and apply traditional 401(k) contributions and employer
    #      contributions.
    #
    #   4. Calculate and apply HSA employee and employer contributions.
    #
    #   5. Prepare and apply scheduled Roth conversions and determine requested
    #      Roth contributions.
    #
    #   6. Calculate payroll taxes.
    #
    #   7. Calculate the household's modeled expenses and use HSA assets for
    #      qualified HSA expenses where applicable.
    #
    #   8. Calculate baseline income taxes and household net cash flow.
    #
    #   9. Apply the resulting cash surplus or deficit to the portfolio. A
    #      deficit may require withdrawals from post-tax, pre-tax, Roth, HSA,
    #      or real-estate assets.
    #
    #  10. Reduce discretionary Roth contributions if available cash is
    #      insufficient to fund them.
    #
    #  11. Recalculate income taxes when taxable emergency withdrawals changed
    #      taxable income, and fund any resulting additional tax.
    #
    #  12. Deposit the Roth contributions that were actually funded.
    #
    #  13. Apply market returns and fund expenses to the remaining portfolio.
    #
    #  14. Rebalance the portfolio if requested.
    #
    #  15. Build the reporting values returned to run_sim_core.py.
    #
    # The ordering is significant. Many later steps depend on portfolio or
    # taxable-income changes made by earlier steps.
    # -------------------------------------------------------------------------

    # RMDs and QCDs
    sim_config = sim_data.config
    run_context = sim_data.run
    path_context = sim_data.path
    roth_active_this_year = (
        run_context.roth_flows_active
        and path_context.roth_active_years[year]
    )

    rmd_h = 0.0
    if husband_alive:
        rmd_h = withdrawalEngine.calculate_rmds(
            h_port, curr_h_age, sim_config,
            run_context.husband_rmd_start_age
        )

    rmd_w = 0.0
    if second_person_enabled and wife_alive:
        rmd_w = withdrawalEngine.calculate_rmds(
            w_port, curr_w_age, sim_config,
            run_context.wife_rmd_start_age
        )

    qcd_h = withdrawalEngine.calculate_qcd(
        h_port, "husband", curr_h_age, husband_alive, rmd_h, year, sim_config,
        run_context=run_context, path_context=path_context)
    qcd_w = withdrawalEngine.calculate_qcd(
        w_port, "wife", curr_w_age, second_person_enabled and wife_alive, rmd_w, year, sim_config,
        run_context=run_context, path_context=path_context)

    withdrawalEngine.withdraw_rmds(h_port, qcd_h["qcd"])
    withdrawalEngine.withdraw_rmds(h_port, qcd_h["taxable_rmd"])
    if second_person_enabled:
        withdrawalEngine.withdraw_rmds(w_port, qcd_w["qcd"])
        withdrawalEngine.withdraw_rmds(w_port, qcd_w["taxable_rmd"])

    # Income breakdown
    income = incomeEngine.calculate_income_breakdown(
        husband, wife, curr_h_age, curr_w_age, qcd_h["taxable_rmd"], qcd_w["taxable_rmd"], year,
        husband_alive, wife_alive, sim_config, run_context=run_context, path_context=path_context,
        use_year_cache=True)

    income["by_class"]["roth_conversion"] = 0.0

    (
        bond_interest,
        cash_interest,
        qualified_equity_distributions,
        post_tax_total,
        husband_post_tax_total,
        wife_post_tax_total,
    ) = portfolioEngine.estimate_household_post_tax_income_components(
        h_port,
        w_port,
        sim_config,
        equity_return=year_returns["eq"],
        bond_return=year_returns["bd"],
        cash_return=year_returns["cs"], run_context=run_context)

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

    # Calculate and cache annual employment contributions.
    contributions = path_context.contribution_year_cache[year]

    if contributions is None:
        h_401k_employee, h_401k_employer = incomeEngine.calculate_pre_tax_401k_contributions(
            husband, curr_h_age, year, husband_alive, sim_config, path_context=path_context)

        w_401k_employee = 0.0
        w_401k_employer = 0.0

        if second_person_enabled:
            w_401k_employee, w_401k_employer = incomeEngine.calculate_pre_tax_401k_contributions(
                wife, curr_w_age, year, wife_alive, sim_config, path_context=path_context)

        h_hsa = hsaEngine.calculate_hsa_contributions(
            husband, curr_h_age, year, payroll_wages_husband,
            h_401k_employee, husband_alive, sim_config, path_context=path_context)

        w_hsa = {"employee": 0.0, "employer": 0.0, "total": 0.0}

        if second_person_enabled:
            w_hsa = hsaEngine.calculate_hsa_contributions(
                wife, curr_w_age, year, payroll_wages_wife,
                w_401k_employee, wife_alive, sim_config, path_context=path_context)

        contributions = (
            h_401k_employee,
            h_401k_employer,
            w_401k_employee,
            w_401k_employer,
            h_hsa,
            w_hsa,
        )

        path_context.contribution_year_cache[year] = contributions

    (
        h_401k_employee,
        h_401k_employer,
        w_401k_employee,
        w_401k_employer,
        h_hsa,
        w_hsa,
    ) = contributions

    # Apply 401k contributions.
    incomeEngine.apply_employee_401k_to_income(income, h_401k_employee, "husband")
    portfolioEngine.apply_pre_tax_contribution(h_port, h_401k_employee + h_401k_employer)

    if second_person_enabled:
        incomeEngine.apply_employee_401k_to_income(income, w_401k_employee, "wife")
        portfolioEngine.apply_pre_tax_contribution(w_port, w_401k_employee + w_401k_employer)

    # Apply HSA contributions.
    hsaEngine.apply_employee_hsa_to_income(income, h_hsa["employee"], "husband")
    hsaEngine.deposit_hsa_contributions(h_port, h_hsa)
    payroll_wages_husband = max(0.0, payroll_wages_husband - h_hsa["employee"])

    if second_person_enabled:
        hsaEngine.apply_employee_hsa_to_income(income, w_hsa["employee"], "wife")
        hsaEngine.deposit_hsa_contributions(w_port, w_hsa)
        payroll_wages_wife = max(0.0, payroll_wages_wife - w_hsa["employee"])

    # Roth flows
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

        applied_roth_conversions = rothEngine.apply_roth_conversions(
            husband_portfolio=h_port,
            wife_portfolio=w_port,
            requested_flows=requested_roth_flows,
            second_person_enabled=second_person_enabled,
        )

        husband_roth_conversion = applied_roth_conversions["husband"]
        wife_roth_conversion = applied_roth_conversions["wife"]
        roth_conversion_total = applied_roth_conversions["total"]

        # A Roth conversion is taxable ordinary income, but is not spendable household cash.
        income["by_class"]["roth_conversion"] = roth_conversion_total

        requested_roth_contribution_total = requested_roth_flows["requested_contribution_total"]
    else:
        husband_roth_conversion = 0.0
        wife_roth_conversion = 0.0
        roth_conversion_total = 0.0
        requested_roth_contribution_total = 0.0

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

    # User expenses and qualified HSA expenses
    expense_breakdown = path_context.expense_year_cache[year]

    if expense_breakdown is None:
        expense_breakdown = expenseEngine.calculate_expense_breakdown(
            expenses, year, sim_config,
            run_context=run_context, path_context=path_context)

        path_context.expense_year_cache[year] = expense_breakdown

    expense_amt = expense_breakdown["total"] * survivor_expense_factor
    hsa_eligible_expense = expense_breakdown["hsa_eligible"] * survivor_expense_factor
    non_hsa_expense = expense_breakdown["non_hsa"] * survivor_expense_factor

    qualified_hsa_result = hsaEngine.pay_qualified_hsa_expenses(
        h_port, w_port, hsa_eligible_expense, second_person_enabled
    )

    qualified_hsa_withdrawal = qualified_hsa_result["paid"]

    cash_expense_amt = non_hsa_expense + qualified_hsa_result["uncovered"]

    wd_pre_tax = 0.0
    wd_roth = 0.0
    wd_hsa = qualified_hsa_withdrawal

    if qualified_equity_distributions > income["total"] + 1.0:
        diagnosticEngine.raise_internal_error("Qualified dividends exceed total income", sim_config,
                                              context={"year": year, "qualified_equity_distributions": qualified_equity_distributions,
                                                       "income_total": income["total"],
                                                       "difference": qualified_equity_distributions - income["total"]}, run_context=run_context, path_context=path_context)

    # One-pass approximation for emergency pre-tax withdrawals.
    qualified_equity_distributions = income["by_class"]["qualified_equity_distributions"]

    baseline_ordinary_income = (
        income["total"]
        - qualified_equity_distributions
        - income["non_taxable_income"]
        + wd_pre_tax
        + roth_conversion_total
    )

    (
        baseline_federal_ordinary_tax,
        baseline_federal_qualified_dividend_tax,
        baseline_state_income_tax,
        baseline_total_tax,
        baseline_federal_marginal_rate,
    ) = taxEngine.calculate_total_income_tax_split(
        ordinary_income=baseline_ordinary_income,
        qualified_equity_distributions=qualified_equity_distributions,
        year_cache=year_cache,
        sim_config=sim_config, run_context=run_context)

    baseline_total_tax += payroll_tax

    taxes_enabled = (
        sim_config.calculate_income_taxes
        or sim_config.calculate_payroll_taxes
        or sim_config.calculate_state_taxes
    )

    if taxes_enabled:
        net_cash = (income["total"] - baseline_total_tax - cash_expense_amt - medicare_cost["total"] -
                    irmaa_result["total"] - requested_roth_contribution_total)
    else:
        net_cash = (income["total"] - cash_expense_amt - medicare_cost["total"] -
                    irmaa_result["total"] - requested_roth_contribution_total)

    # Apply net cash and capture any emergency gross pre-tax draw.
    if second_person_enabled:
        net_cash_result = portfolioEngine.apply_net_income_couple(h_port, w_port, net_cash)
    else:
        net_cash_result = portfolioEngine.apply_net_income_single(h_port, net_cash)

    cash_flow_shortfall = (
        net_cash_result["post_tax_used"]
        + net_cash_result["pre_tax_used"]
        + net_cash_result["roth_used"]
        + net_cash_result["hsa_used"]
        + net_cash_result["real_estate_used"]
    )

    emergency_pre_tax_used = net_cash_result["pre_tax_used"]
    wd_roth = net_cash_result["roth_used"]
    taxable_hsa_withdrawal = net_cash_result["hsa_used"]
    wd_hsa = qualified_hsa_withdrawal + taxable_hsa_withdrawal

    combined_uncovered = net_cash_result["uncovered"]

    if requested_roth_contribution_total > 0.0:
        roth_funding_result = rothEngine.resolve_contribution_shortfall(
            requested_flows=requested_roth_flows,
            uncovered_amount=combined_uncovered,
        )

        funded_roth_contributions = roth_funding_result["funded_contributions"]
        uncovered_expense = roth_funding_result["remaining_uncovered"]
    else:
        funded_roth_contributions = run_context.zero_funded_roth_contributions
        uncovered_expense = combined_uncovered

    ordinary_income = baseline_ordinary_income

    # Recompute final taxes if taxable portfolio withdrawals changed income.
    if emergency_pre_tax_used > 0.0 or taxable_hsa_withdrawal > 0.0:
        ordinary_income = baseline_ordinary_income + emergency_pre_tax_used + taxable_hsa_withdrawal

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
            sim_config=sim_config, run_context=run_context)
        total_tax += payroll_tax
    else:
        federal_ordinary_tax = baseline_federal_ordinary_tax
        federal_qualified_dividend_tax = baseline_federal_qualified_dividend_tax
        state_income_tax = baseline_state_income_tax
        total_tax = baseline_total_tax
        federal_marginal_rate = baseline_federal_marginal_rate

    federal_bracket_context = taxEngine.get_federal_ordinary_bracket_context(
        ordinary_income, year_cache, sim_config
    )
    final_tax_delta = max(0.0, total_tax - baseline_total_tax)
    final_tax_delta_deducted = 0.0
    final_tax_delta_uncovered = 0.0

    # Deduct the extra tax created by taxable emergency withdrawals.
    if (sim_config.calculate_income_taxes or sim_config.calculate_state_taxes) and final_tax_delta > 0:
        final_tax_delta_deducted = portfolioEngine.deduct_post_tax_amount(
            h_port, w_port, final_tax_delta, sim_config
        )
        final_tax_delta_uncovered = max(0.0, final_tax_delta - final_tax_delta_deducted)

    if final_tax_delta < -1e-9:
        diagnosticEngine.raise_internal_error("final_tax_delta should never be negative", sim_config,
                                              context={"year": year, "final_tax_delta": final_tax_delta}, run_context=run_context, path_context=path_context)

    if final_tax_delta_deducted < -1e-9:
        diagnosticEngine.raise_internal_error("final_tax_delta_deducted should never be negative", sim_config,
                                              context={"year": year, "final_tax_delta_deducted": final_tax_delta_deducted}, run_context=run_context, path_context=path_context)

    if final_tax_delta_uncovered < -1e-9:
        diagnosticEngine.raise_internal_error("final_tax_delta_uncovered should never be negative", sim_config,
                                              context={"year": year, "final_tax_delta_uncovered": final_tax_delta_uncovered}, run_context=run_context, path_context=path_context)

    funding_gap = uncovered_expense + final_tax_delta_uncovered

    # Final current-year MAGI after all taxable withdrawals and conversions.
    magi = medicareEngine.calculate_irmaa_magi(
        income, emergency_pre_tax_used, taxable_hsa_withdrawal, roth_conversion_total
    )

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

    # Portfolio returns and fund expenses.
    equity_total_return = year_returns["eq"]
    equity_dividend_yield = portfolioEngine.effective_equity_dividend_yield(equity_total_return, run_context)
    taxable_equity_price_return = equity_total_return - equity_dividend_yield
    fund_expense_rate = sim_config.fund_expense if sim_config.use_fund_expenses else 0.0

    fund_expenses = portfolioEngine.apply_returns_and_fund_expenses(
        h_port,
        equity_total_return,
        taxable_equity_price_return,
        year_returns["bd"],
        year_returns["cs"],
        year_returns["re"],
        fund_expense_rate,
    )

    if second_person_enabled:
        fund_expenses += portfolioEngine.apply_returns_and_fund_expenses(
            w_port,
            equity_total_return,
            taxable_equity_price_return,
            year_returns["bd"],
            year_returns["cs"],
            year_returns["re"],
            fund_expense_rate,
        )

    # Rebalance if requested.
    if sim_config.rebalance_every_year:
        portfolioEngine.rebalance(h_port, sim_config, run_context=run_context)
        if second_person_enabled:
            portfolioEngine.rebalance(w_port, sim_config, run_context=run_context)

    # Reporting values.
    net_income = income["total"] - total_tax if taxes_enabled else income["total"]

    if second_person_enabled:
        ira_401k = h_401k_employee + h_401k_employer + w_401k_employee + w_401k_employer
        employee_401k_total = h_401k_employee + w_401k_employee
    else:
        ira_401k = h_401k_employee + h_401k_employer
        employee_401k_total = h_401k_employee

    hsa_employee_total = h_hsa["employee"] + (w_hsa["employee"] if second_person_enabled else 0.0)
    hsa_employer_total = h_hsa["employer"] + (w_hsa["employer"] if second_person_enabled else 0.0)
    hsa_total_contributions = hsa_employee_total + hsa_employer_total

    gross_income = (
        income["total"]
        + employee_401k_total
        + emergency_pre_tax_used
        + hsa_employee_total
        + taxable_hsa_withdrawal
    )

    net_profit = (net_income - expense_amt - medicare_cost["total"] - irmaa_result["total"] -
                  funded_roth_contributions["total"])

    # Preserve existing person-level tax allocation timing. This intentionally occurs
    # after portfolio returns and rebalancing, matching the current run_sim_core.py.
    if second_person_enabled:
        husband_income_for_tax_alloc = income["by_person"]["husband"] + husband_roth_conversion
        wife_income_for_tax_alloc = income["by_person"]["wife"] + wife_roth_conversion

        if emergency_pre_tax_used > 0.0:
            h_pre = h_port.total_value_pre
            w_pre = w_port.total_value_pre
            total_pre = h_pre + w_pre

            if total_pre > 0.0:
                husband_income_for_tax_alloc += emergency_pre_tax_used * h_pre / total_pre
                wife_income_for_tax_alloc += emergency_pre_tax_used * w_pre / total_pre
            else:
                husband_income_for_tax_alloc += emergency_pre_tax_used / 2.0
                wife_income_for_tax_alloc += emergency_pre_tax_used / 2.0

        expected_person_income_total = income["total"] + emergency_pre_tax_used + roth_conversion_total
        actual_person_income_total = husband_income_for_tax_alloc + wife_income_for_tax_alloc

        # For testing the internal error code.
        # if 1 == 1:
        if abs(actual_person_income_total - expected_person_income_total) > 1.0:
            diagnosticEngine.raise_internal_error("Person-level income does not match household income", sim_config,
                                                  context={"year": year, "second_person_enabled": second_person_enabled,
                                                           "income_total": income["total"], "income_by_class": income["by_class"],
                                                           "husband_income": income["by_person"]["husband"],
                                                           "wife_income": income["by_person"]["wife"],
                                                           "husband_roth_conversion": husband_roth_conversion,
                                                           "wife_roth_conversion": wife_roth_conversion,
                                                           "emergency_pre_tax_used": emergency_pre_tax_used,
                                                           "expected_total": expected_person_income_total,
                                                           "actual_total": actual_person_income_total,
                                                           "difference": actual_person_income_total - expected_person_income_total}, run_context=run_context, path_context=path_context)

        husband_tax_alloc, wife_tax_alloc = taxEngine.allocate_tax_proportionally_couple(
            total_tax,
            husband_income_for_tax_alloc,
            wife_income_for_tax_alloc,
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
    year_result.cash_flow_shortfall = cash_flow_shortfall

    year_result.rmd_h = rmd_h
    year_result.rmd_w = rmd_w

    year_result.qcd_h = qcd_h["qcd"]
    year_result.qcd_w = qcd_w["qcd"]
    year_result.qcd_rmd_offset_h = qcd_h["rmd_offset"]
    year_result.qcd_rmd_offset_w = qcd_w["rmd_offset"]
    year_result.taxable_rmd_h = qcd_h["taxable_rmd"]
    year_result.taxable_rmd_w = qcd_w["taxable_rmd"]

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

    year_result.final_tax_delta = final_tax_delta
    year_result.final_tax_delta_deducted = final_tax_delta_deducted
    year_result.final_tax_delta_uncovered = final_tax_delta_uncovered

