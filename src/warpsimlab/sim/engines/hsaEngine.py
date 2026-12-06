# hsaEngine.py

from src.warpsimlab.sim.simulationObject import PathContext

from . import portfolioEngine, diagnosticEngine

def calculate_hsa_contributions(person, current_age, year, gross_wages, employee_401k_contribution, alive, sim_config, path_context):
    """
    Calculate employee and employer HSA contributions for one person.

    Employee HSA contributions:
      - require positive work income
      - stop at retirement
      - are capped by wages remaining after the employee 401(k) contribution

    Employer HSA contributions:
      - require positive work income
      - stop at retirement
      - are not deducted from employee wages

    WARPSimLab does not enforce HSA eligibility or statutory contribution limits.
    """

    if not alive or current_age >= person.retire_age or gross_wages <= 0.0:
        return {"employee": 0.0, "employer": 0.0, "total": 0.0}

    if path_context.income_inflation_factors is None:
        diagnosticEngine.raise_internal_error("Income engine not initialized before HSA contribution calculation.", sim_config,
                                              context={"year": year, "current_age": current_age}, path_context=path_context)

    infl_factor = path_context.income_inflation_factors[year]

    requested_employee = person.annual_hsa_contribution * infl_factor
    requested_employer = person.annual_hsa_employer_contribution * infl_factor

    available_employee_wages = gross_wages - employee_401k_contribution
    employee_contribution = min(requested_employee, available_employee_wages)

    employer_contribution = requested_employer

    return {
        "employee": employee_contribution,
        "employer": employer_contribution,
        "total": employee_contribution + employer_contribution,
    }


def apply_employee_hsa_to_income(income, employee_contribution, person_key):
    """
    Reduce spendable and taxable work income for an employee HSA contribution.
    """
    if employee_contribution <= 0.0:
        return

    income["total"] -= employee_contribution
    income["by_person"][person_key] -= employee_contribution
    income["by_class"]["work"] -= employee_contribution


def deposit_hsa_contributions(sim_portfolio, contributions):
    """
    Deposit employee and employer HSA contributions into one person's HSA.
    """
    amount = contributions["total"]

    if amount <= 0.0:
        return 0.0

    return portfolioEngine.apply_hsa_contribution(sim_portfolio, amount)

def _withdraw_hsa(sim_portfolio, amount):
    amount = max(0.0, float(amount))
    total_hsa = max(0.0, float(sim_portfolio.total_value_hsa))

    if amount <= 0.0 or total_hsa <= 0.0:
        return 0.0

    take = min(amount, total_hsa)
    ratio = take / total_hsa

    sim_portfolio.hsa_eq = max(0.0, sim_portfolio.hsa_eq * (1.0 - ratio))
    sim_portfolio.hsa_bd = max(0.0, sim_portfolio.hsa_bd * (1.0 - ratio))
    sim_portfolio.hsa_cs = max(0.0, sim_portfolio.hsa_cs * (1.0 - ratio))

    return take


def pay_qualified_hsa_expenses(h_port, w_port, amount, second_person_enabled):
    """
    Pay qualified medical expenses directly from household HSA assets.

    These withdrawals are tax-free. Any amount not covered by HSA assets
    remains an ordinary household expense.
    """
    requested = amount
    h_total = h_port.total_value_hsa

    w_total = 0.0
    if second_person_enabled:
        w_total = w_port.total_value_hsa

    household_total = h_total + w_total

    if requested <= 0.0 or household_total <= 0.0:
        return {"paid": 0.0, "uncovered": requested}

    if requested <= household_total:
        paid = requested
    else:
        paid = household_total

    h_take = 0.0
    if h_total > 0.0:
        h_take = paid * h_total / household_total

    w_take = 0.0
    if second_person_enabled:
        w_take = paid - h_take

    actual_paid = _withdraw_hsa(h_port, h_take)

    if second_person_enabled:
        actual_paid += _withdraw_hsa(w_port, w_take)

    return {
        "paid": actual_paid,
        "uncovered": max(0.0, requested - actual_paid),
    }