# test_simulationObject.py

from __future__ import annotations

import pytest

from src.warpsimlab.sim.simulationObject import SimulationConfig
from tests.architectural_helpers import make_market_period_selection


def _base_args():
    """Return a minimal argument set required to construct SimulationConfig."""
    return dict(
        start_year=2025,
        years_to_simulate=5,
        num_sims=100,
        fund_expense=0.01,
        use_fund_expenses=True,
        inflation_mode="nominal",
        results_mode="risk_analysis",
        include_rmd=True,
        calculate_income_taxes=True,
        calculate_payroll_taxes=True,  
        tax_filing_status="married",
        calculate_state_taxes=False,
        state_of_residence="CA",
        second_person_enabled=True,
        market_period_selection=make_market_period_selection(
            equities=7.0, bonds=3.0, cash=1.0, real_estate=4.0, inflation=3.0,
            standard_deviations={"equities": 15.0, "bonds": 5.0, "cash": 1.0, "real_estate": 6.0}),
    )


def test_simulation_assigns_core_attributes():
    args = _base_args()
    sim = SimulationConfig(**args)

    assert sim.start_year == 2025
    assert sim.years_to_simulate == 5
    assert sim.num_sims == 100
    assert sim.fund_expense == 0.01
    assert sim.use_fund_expenses is True


def test_simulation_assigns_plot_configuration():
    args = _base_args()
    sim = SimulationConfig(**args)

    assert sim.inflation_mode == "nominal"
    assert sim.results_mode == "risk_analysis"
    assert sim.annotate_plots is False
    assert sim.constant_y_plots is False


def test_simulation_assigns_tax_settings():
    args = _base_args()
    sim = SimulationConfig(**args)

    assert sim.calculate_income_taxes is True
    assert sim.tax_filing_status == "married"
    assert sim.calculate_state_taxes is False
    assert sim.state_of_residence == "CA"
    assert sim.calculate_payroll_taxes is True


def test_simulation_keeps_an_independent_copy_of_market_period_selection():
    args = _base_args()
    source = args["market_period_selection"]
    sim = SimulationConfig(**args)

    assert sim.market_period_selection == source
    assert sim.market_period_selection is not source
    statistics = sim.market_period_selection["statistics"]
    assert statistics["equities"]["geometric_mean"] == 7.0
    assert statistics["bonds"]["standard_deviation"] == 5.0
    assert statistics["inflation"]["geometric_mean"] == 3.0

    source["statistics"]["equities"]["geometric_mean"] = 99.0
    source["correlation"]["matrix"][0][1] = 0.5
    assert statistics["equities"]["geometric_mean"] == 7.0
    assert sim.market_period_selection["correlation"]["matrix"][0][1] == 0.0


def test_simulation_requires_market_period_selection():
    args = _base_args()
    del args["market_period_selection"]

    with pytest.raises(TypeError, match="market_period_selection"):
        SimulationConfig(**args)


@pytest.mark.parametrize("legacy_field", ["inflation_rate", "eq_mean", "eq_std", "re_mean", "re_std", "return_correlation_matrix",
                                          "post_tax_bond_interest_yield", "post_tax_cash_interest_yield"])
def test_simulation_rejects_removed_market_inputs(legacy_field):
    with pytest.raises(TypeError, match=legacy_field):
        SimulationConfig(**_base_args(), **{legacy_field: 0.0})


def test_simulation_overlay_flags_defaults():
    args = _base_args()
    sim = SimulationConfig(**args)

    assert sim.overlay_tax_impacts is False
    assert sim.overlay_fund_expense_impacts is False
    assert sim.overlay_household_expenses is False
    assert sim.overlay_profit_loss is True
    assert sim.overlay_retirement_age is False


def test_simulation_annotation_defaults():
    args = _base_args()
    sim = SimulationConfig(**args)

    assert sim.use_snapshot_annotations is False
    assert isinstance(sim.user_annotation_strings, list)


def test_simulation_custom_asset_mix():
    args = _base_args()

    sim = SimulationConfig(
        **args,
        custom_stock=60,
        custom_bonds=30,
        custom_cash=10
    )

    assert sim.custom_stock == 60
    assert sim.custom_bonds == 30
    assert sim.custom_cash == 10


def test_simulation_real_estate_settings():
    args = _base_args()

    sim = SimulationConfig(**args, include_realestate=True)

    assert sim.include_realestate is True
    assert sim.market_period_selection["statistics"]["real_estate"]["geometric_mean"] == 4.0
    assert sim.market_period_selection["statistics"]["real_estate"]["standard_deviation"] == 6.0


@pytest.mark.parametrize("field,value", [("output_csv", "Output"), ("csv_output_dir", "reports")])
def test_simulation_rejects_the_removed_csv_export_settings(field, value):
    with pytest.raises(TypeError, match=field):
        SimulationConfig(**_base_args(), **{field: value})
