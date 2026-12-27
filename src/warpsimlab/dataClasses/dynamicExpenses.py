# dynamicExpenses.py

class DynamicExpenses:
    """
    Hold a dynamic list of yearly expenses.
    Each expense is a dict with: start_year, end_year (optional), cost, comment
    """

    def __init__(self):
        self.expenses = []

    def add_expense(self, start_year, cost, end_year=None, comment="", is_hsa_eligible=False):
        """
        Add a new expense.
        """
        expense = {
            "start_year": start_year,
            "end_year": end_year,
            "cost": cost,
            "comment": comment,
            "is_hsa_eligible": bool(is_hsa_eligible)
        }
        self.expenses.append(expense)


    def get_expenses(self):
        """
        Return a copy of all expenses for safe GUI iteration.
        """
        return [exp.copy() for exp in self.expenses]


    def get_expense_breakdown_for_year(self, year):
        """
        Return total, HSA-eligible, and non-HSA expenses applicable for a year.
        """
        total = 0.0
        hsa_eligible = 0.0

        for exp in self.expenses:
            start = exp["start_year"]
            end = exp["end_year"]

            if year >= start and (end is None or year <= end):
                cost = exp["cost"]
                total += cost

                if exp.get("is_hsa_eligible", False):
                    hsa_eligible += cost

        return {
            "total": total,
            "hsa_eligible": hsa_eligible,
            "non_hsa": total - hsa_eligible,
        }


