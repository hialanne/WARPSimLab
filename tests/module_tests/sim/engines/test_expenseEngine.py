
from src.warpsimlab.sim.simulationObject import PathContext

from src.warpsimlab.sim.simulationObject import RunContext
import types
import pytest

from src.warpsimlab.sim.engines.expenseEngine import (
    calculate_expense_breakdown,
    initialize_expense_engine_for_simulation,
)
from src.warpsimlab.sim.engines import monteCarloEngine
from tests.architectural_helpers import make_market_period_selection


class DummyExpenses:
    def __init__(self, yearly_amount: float, hsa_eligible: float=0.0):
        self.yearly_amount = yearly_amount
        self.hsa_eligible = hsa_eligible
        self.requested_year = None

    def get_expense_breakdown_for_year(self, year: int):
        self.requested_year = year
        return {"total": self.yearly_amount, "hsa_eligible": self.hsa_eligible, "non_hsa": self.yearly_amount - self.hsa_eligible}


def make_config(*, inflation_rate: float, start_year: int, scenario_expense_multiplier: float, years_to_simulate: int=5, inflation_delta: float=0.0, path_context=None, run_context=None):
    if path_context is None:
        path_context = PathContext()
    if run_context is None:
        run_context = RunContext()
    cfg = types.SimpleNamespace(
        years_to_simulate=years_to_simulate,
        market_period_selection=make_market_period_selection(inflation=inflation_rate * 100.0),
        inflation_delta=inflation_delta,
        start_year=start_year,
        scenario_expense_multiplier=scenario_expense_multiplier,
        results_mode=None,
        sim_type=None,
    )
    # Run preparation supplies the constant inflation consumed by the expense engine.
    monteCarloEngine.prepare_market_path_sampling(cfg, run_context=run_context)
    initialize_expense_engine_for_simulation(cfg, run_context=run_context, path_context=path_context)
    return cfg


def test_expense_basic_no_inflation():
    path_context = PathContext()
    run_context = RunContext()
    expenses = DummyExpenses(10000)
    sim_config = make_config(inflation_rate=0.0, start_year=2025, scenario_expense_multiplier=1.0, path_context=path_context, run_context=run_context)

    result = calculate_expense_breakdown(expenses, year=0, sim_config=sim_config, run_context=run_context, path_context=path_context)["total"]

    assert result == 10000


def test_expense_uses_correct_calendar_year():
    path_context = PathContext()
    run_context = RunContext()
    expenses = DummyExpenses(10000)
    sim_config = make_config(inflation_rate=0.0, start_year=2025, scenario_expense_multiplier=1.0, path_context=path_context, run_context=run_context)

    calculate_expense_breakdown(expenses, year=3, sim_config=sim_config, run_context=run_context, path_context=path_context)

    assert expenses.requested_year == 2028


def test_expense_scenario_multiplier():
    path_context = PathContext()
    run_context = RunContext()
    expenses = DummyExpenses(10000)
    sim_config = make_config(inflation_rate=0.0, start_year=2025, scenario_expense_multiplier=1.5, path_context=path_context, run_context=run_context)

    result = calculate_expense_breakdown(expenses, year=0, sim_config=sim_config, run_context=run_context, path_context=path_context)["total"]

    assert result == 15000


def test_expense_inflation_growth():
    path_context = PathContext()
    run_context = RunContext()
    expenses = DummyExpenses(10000)
    sim_config = make_config(inflation_rate=0.05, start_year=2025, scenario_expense_multiplier=1.0, path_context=path_context, run_context=run_context)

    result = calculate_expense_breakdown(expenses, year=2, sim_config=sim_config, run_context=run_context, path_context=path_context)["total"]

    expected = 10000 * (1.05 ** 2)
    assert result == pytest.approx(expected)


def test_expense_multiplier_then_inflation():
    path_context = PathContext()
    run_context = RunContext()
    expenses = DummyExpenses(10000)
    sim_config = make_config(inflation_rate=0.1, start_year=2025, scenario_expense_multiplier=2.0, path_context=path_context, run_context=run_context)

    result = calculate_expense_breakdown(expenses, year=1, sim_config=sim_config, run_context=run_context, path_context=path_context)["total"]

    expected = 10000 * 2.0 * 1.10
    assert result == pytest.approx(expected)


def test_expense_multiplier_and_inflation_scale_hsa_eligible_and_other_expenses_alike():
    path_context = PathContext()
    run_context = RunContext()
    sim_config = make_config(inflation_rate=0.1, start_year=2025, scenario_expense_multiplier=2.0, path_context=path_context, run_context=run_context)

    result = calculate_expense_breakdown(DummyExpenses(10000, 4000), year=2, sim_config=sim_config, run_context=run_context, path_context=path_context)

    # 2.0 * 1.10 ** 2 = 2.42.
    assert result == pytest.approx({"total": 24_200.0, "hsa_eligible": 9_680.0, "non_hsa": 14_520.0})
