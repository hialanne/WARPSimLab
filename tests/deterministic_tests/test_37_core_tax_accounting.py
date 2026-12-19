import numpy as np
import pytest
from tests.architectural_helpers import make_person, make_portfolio, make_simulation

from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
from src.warpsimlab.sim.engines import monteCarloEngine
from src.warpsimlab.sim.run_sim_core import simulate_yearly_portfolios


def make_config(
    *,
    calculate_income_taxes=True,
    calculate_payroll_taxes=False,
    calculate_state_taxes=False,
    state_of_residence="TX",
    tax_filing_status="Single",
    second_person_enabled=False,
    dividend_yield=0.0,
):
    return make_simulation(
        results_mode="baseline",
        calculate_income_taxes=calculate_income_taxes,
        calculate_payroll_taxes=calculate_payroll_taxes,
        tax_filing_status=tax_filing_status,
        calculate_state_taxes=calculate_state_taxes,
        state_of_residence=state_of_residence,
        second_person_enabled=second_person_enabled,
        post_tax_equity_dividend_yield=dividend_yield,
        sim_initial_allocation_mode="dont-rebalance",
        retirement_withdraw_dollars=0.0,
    )


def install_market_path(
    monkeypatch,
    *,
    equity_return=0.0,
):
    def fake_generate_market_path(sim_config, years_to_simulate, sim_index=None, run_context=None):
        assert years_to_simulate == 1

        return {
            "eq": np.array([0.0, equity_return], dtype=float),
            "bd": np.zeros(2, dtype=float),
            "cs": np.zeros(2, dtype=float),
            "re": np.zeros(2, dtype=float),
        }

    monkeypatch.setattr(
        monteCarloEngine,
        "generate_market_path",
        fake_generate_market_path,
    )


def run_one_year(
    monkeypatch,
    *,
    husband,
    husband_portfolio=None,
    wife=None,
    wife_portfolio=None,
    calculate_income_taxes=True,
    calculate_payroll_taxes=False,
    calculate_state_taxes=False,
    state_of_residence="TX",
    tax_filing_status="Single",
    second_person_enabled=False,
    dividend_yield=0.0,
    equity_return=0.0,
):
    install_market_path(
        monkeypatch,
        equity_return=equity_return,
    )

    if husband_portfolio is None:
        husband_portfolio = make_portfolio()

    if wife is None:
        wife = make_person()

    if wife_portfolio is None:
        wife_portfolio = make_portfolio()

    return simulate_yearly_portfolios(
        husband_portfolio,
        wife_portfolio,
        husband,
        wife,
        DynamicExpenses(),
        make_config(
            calculate_income_taxes=calculate_income_taxes,
            calculate_payroll_taxes=calculate_payroll_taxes,
            calculate_state_taxes=calculate_state_taxes,
            state_of_residence=state_of_residence,
            tax_filing_status=tax_filing_status,
            second_person_enabled=second_person_enabled,
            dividend_yield=dividend_yield,
        ),
        num_sims=1,
    )


def test_federal_ordinary_income_tax_is_calculated_and_deducted(
    monkeypatch,
):
    results = run_one_year(
        monkeypatch,
        husband=make_person(
            income=50_000.0,
        ),
        calculate_income_taxes=True,
        calculate_payroll_taxes=False,
    )

    # Published 2027 Single values (Rev. Proc. 2026-35); 0% inflation leaves them unadjusted.
    standard_deduction = 16_600.0
    taxable_income = 50_000.0 - standard_deduction

    expected_federal_tax = 12_800.0 * 0.10 + (taxable_income - 12_800.0) * 0.12

    expected_net_income = 50_000.0 - expected_federal_tax

    assert taxable_income == pytest.approx(33_400.0)
    assert expected_federal_tax == pytest.approx(3_752.0)
    assert expected_net_income == pytest.approx(46_248.0)

    assert results["gross_income"][0, 1] == pytest.approx(
        50_000.0
    )
    assert results["federal_ordinary_tax"][0, 1] == (
        pytest.approx(expected_federal_tax)
    )
    assert results["federal_qualified_dividend_tax"][0, 1] == (
        pytest.approx(0.0)
    )
    assert results["state_income_tax"][0, 1] == pytest.approx(
        0.0
    )
    assert results["payroll_tax"][0, 1] == pytest.approx(0.0)
    assert results["taxes"][0, 1] == pytest.approx(
        expected_federal_tax
    )

    assert results["net_income"][0, 1] == pytest.approx(
        expected_net_income
    )
    assert results["post_tax_assets"][0, 1] == pytest.approx(
        expected_net_income
    )


def test_income_below_standard_deduction_has_no_federal_tax(
    monkeypatch,
):
    results = run_one_year(
        monkeypatch,
        husband=make_person(
            income=16_000.0,
        ),
        calculate_income_taxes=True,
        calculate_payroll_taxes=False,
    )

    assert results["federal_ordinary_tax"][0, 1] == (
        pytest.approx(0.0)
    )
    assert results["taxes"][0, 1] == pytest.approx(0.0)
    assert results["net_income"][0, 1] == pytest.approx(
        16_000.0
    )
    assert results["post_tax_assets"][0, 1] == pytest.approx(
        16_000.0
    )


def test_qualified_dividend_tax_is_calculated_separately(
    monkeypatch,
):
    results = run_one_year(
        monkeypatch,
        husband=make_person(),
        husband_portfolio=make_portfolio(
            equity_post=100_000.0,
        ),
        calculate_income_taxes=True,
        calculate_payroll_taxes=False,
        dividend_yield=0.50,
        equity_return=0.50,
    )

    expected_dividends = 50_000.0
    expected_dividend_tax = 0.0
    expected_net_income = expected_dividends

    assert results["qualified_equity_distributions"][0, 1] == pytest.approx(
        expected_dividends
    )
    assert results["federal_ordinary_tax"][0, 1] == pytest.approx(0.0)
    assert results["federal_qualified_dividend_tax"][0, 1] == pytest.approx(
        expected_dividend_tax
    )
    assert results["taxes"][0, 1] == pytest.approx(expected_dividend_tax)
    assert results["net_income"][0, 1] == pytest.approx(expected_net_income)
    assert results["post_tax_assets"][0, 1] == pytest.approx(
        100_000.0 + expected_net_income
    )


def test_flat_state_tax_is_calculated_on_income(
    monkeypatch,
):
    results = run_one_year(
        monkeypatch,
        husband=make_person(
            income=100_000.0,
        ),
        calculate_income_taxes=False,
        calculate_payroll_taxes=False,
        calculate_state_taxes=True,
        state_of_residence="IN",
    )

    # R6 Indiana is flat: 2.9% of federal AGI after the 1,000 Single exemption (anchor 1 for a 2026 start without
    # inflation). Colorado, flat 4.4% under schema 1, is graduated under R6.
    expected_state_tax = (100_000.0 - 1_000.0) * 0.029
    expected_net_income = 100_000.0 - expected_state_tax

    assert expected_state_tax == pytest.approx(2_871.0)

    assert results["federal_ordinary_tax"][0, 1] == (
        pytest.approx(0.0)
    )
    assert results["federal_qualified_dividend_tax"][0, 1] == (
        pytest.approx(0.0)
    )
    assert results["state_income_tax"][0, 1] == pytest.approx(
        expected_state_tax
    )
    assert results["taxes"][0, 1] == pytest.approx(
        expected_state_tax
    )
    assert results["net_income"][0, 1] == pytest.approx(
        expected_net_income
    )
    assert results["post_tax_assets"][0, 1] == pytest.approx(
        expected_net_income
    )


def test_payroll_tax_components_are_calculated_from_work_income(
    monkeypatch,
):
    results = run_one_year(
        monkeypatch,
        husband=make_person(
            income=50_000.0,
        ),
        calculate_income_taxes=False,
        calculate_payroll_taxes=True,
    )

    expected_social_security_tax = 50_000.0 * 0.062
    expected_medicare_tax = 50_000.0 * 0.0145
    expected_additional_medicare_tax = 0.0

    expected_payroll_tax = (
        expected_social_security_tax
        + expected_medicare_tax
        + expected_additional_medicare_tax
    )

    expected_net_income = 50_000.0 - expected_payroll_tax

    assert expected_social_security_tax == pytest.approx(
        3_100.0
    )
    assert expected_medicare_tax == pytest.approx(725.0)
    assert expected_payroll_tax == pytest.approx(3_825.0)

    assert results["social_security_payroll_tax"][0, 1] == (
        pytest.approx(expected_social_security_tax)
    )
    assert results["medicare_tax"][0, 1] == pytest.approx(
        expected_medicare_tax
    )
    assert results["additional_medicare_tax"][0, 1] == (
        pytest.approx(expected_additional_medicare_tax)
    )
    assert results["payroll_tax"][0, 1] == pytest.approx(
        expected_payroll_tax
    )
    assert results["taxes"][0, 1] == pytest.approx(
        expected_payroll_tax
    )
    assert results["net_income"][0, 1] == pytest.approx(
        expected_net_income
    )


def test_additional_medicare_tax_applies_above_single_threshold(
    monkeypatch,
):
    results = run_one_year(
        monkeypatch,
        husband=make_person(
            income=250_000.0,
        ),
        calculate_income_taxes=False,
        calculate_payroll_taxes=True,
        tax_filing_status="Single",
    )

    # 2027 Social Security wage base (SSA 2027 fact sheet); 0% inflation leaves it unadjusted.
    expected_social_security_tax = 192_300.0 * 0.062
    expected_medicare_tax = 250_000.0 * 0.0145
    expected_additional_medicare_tax = (
        250_000.0 - 200_000.0
    ) * 0.009

    expected_payroll_tax = (
        expected_social_security_tax
        + expected_medicare_tax
        + expected_additional_medicare_tax
    )

    assert results["social_security_payroll_tax"][0, 1] == (
        pytest.approx(expected_social_security_tax)
    )
    assert results["medicare_tax"][0, 1] == pytest.approx(
        expected_medicare_tax
    )
    assert results["additional_medicare_tax"][0, 1] == (
        pytest.approx(expected_additional_medicare_tax)
    )
    assert results["payroll_tax"][0, 1] == pytest.approx(
        expected_payroll_tax
    )


def test_payroll_tax_excludes_pension_income(monkeypatch):
    results = run_one_year(
        monkeypatch,
        husband=make_person(
            age=69,
            retire_age=65,
            pension=100_000.0,
            pension_age=70,
        ),
        calculate_income_taxes=False,
        calculate_payroll_taxes=True,
    )

    assert (
        results["breakdown_by_class"]["pension"][0, 1]
        == pytest.approx(100_000.0)
    )
    assert results["gross_income"][0, 1] == pytest.approx(
        100_000.0
    )

    assert results["social_security_payroll_tax"][0, 1] == (
        pytest.approx(0.0)
    )
    assert results["medicare_tax"][0, 1] == pytest.approx(0.0)
    assert results["additional_medicare_tax"][0, 1] == (
        pytest.approx(0.0)
    )
    assert results["payroll_tax"][0, 1] == pytest.approx(0.0)
    assert results["taxes"][0, 1] == pytest.approx(0.0)
    assert results["net_income"][0, 1] == pytest.approx(
        100_000.0
    )


def test_total_tax_equals_sum_of_all_tax_components(
    monkeypatch,
):
    results = run_one_year(
        monkeypatch,
        husband=make_person(
            income=100_000.0,
        ),
        calculate_income_taxes=True,
        calculate_payroll_taxes=True,
        calculate_state_taxes=True,
        state_of_residence="CO",
    )

    component_total = (
        results["federal_ordinary_tax"][0, 1]
        + results["federal_qualified_dividend_tax"][0, 1]
        + results["state_income_tax"][0, 1]
        + results["payroll_tax"][0, 1]
    )

    assert results["taxes"][0, 1] == pytest.approx(
        component_total
    )

    assert results["payroll_tax"][0, 1] == pytest.approx(
        results["social_security_payroll_tax"][0, 1]
        + results["medicare_tax"][0, 1]
        + results["additional_medicare_tax"][0, 1]
    )

    assert results["net_income"][0, 1] == pytest.approx(
        results["gross_income"][0, 1]
        - results["taxes"][0, 1]
    )

    assert results["post_tax_assets"][0, 1] == pytest.approx(
        results["net_income"][0, 1]
    )


def test_couple_net_income_is_allocated_after_household_tax(
    monkeypatch,
):
    results = run_one_year(
        monkeypatch,
        husband=make_person(
            income=60_000.0,
        ),
        wife=make_person(
            income=40_000.0,
        ),
        calculate_income_taxes=True,
        calculate_payroll_taxes=False,
        tax_filing_status="Married Filing Jointly",
        second_person_enabled=True,
    )

    household_tax = results["taxes"][0, 1]
    husband_share = 60_000.0 / 100_000.0
    wife_share = 40_000.0 / 100_000.0

    expected_husband_net = (
        60_000.0 - household_tax * husband_share
    )
    expected_wife_net = (
        40_000.0 - household_tax * wife_share
    )

    assert results["gross_income"][0, 1] == pytest.approx(
        100_000.0
    )
    assert results["net_income_husband"][0, 1] == (
        pytest.approx(expected_husband_net)
    )
    assert results["net_income_wife"][0, 1] == (
        pytest.approx(expected_wife_net)
    )

    assert (
        results["net_income_husband"][0, 1]
        + results["net_income_wife"][0, 1]
        == pytest.approx(results["net_income"][0, 1])
    )