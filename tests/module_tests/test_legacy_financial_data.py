"""The legacy 2026 financial data and withdrawal base pins used by the numerical references reach the calculations
that consume them.

A successful patch only proves that an attribute was replaced. These tests verify the pinned values through the prepared
tax year cache, the combined tax and payroll calculations the core calls, the QCD limit, the IRMAA tiers and
surcharges, the core's retirement withdrawals, the core's state tax and the core's IRMAA thresholds, and that the
bundled 2027 data, CF-02, the C1 state engine and the unrounded thresholds are restored afterwards.
"""

from types import SimpleNamespace

import numpy as np
import pytest

from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
from src.warpsimlab.sim.simulation import run_pipeline

from src.warpsimlab.sim.engines import (
    expenseEngine, medicareEngine, monteCarloEngine, taxEngine, taxStateEngine, withdrawalEngine,
)
from src.warpsimlab.sim.simulationObject import PathContext, RunContext
from tests.architectural_helpers import household_schedule_row, make_market_period_selection, make_person, make_portfolio, make_simulation
from tests.legacy_financial_data import (
    legacy_2026_financial_data, legacy_percentage_inflation_withdrawal_base, legacy_rounded_irmaa_thresholds,
    legacy_schema1_state_tax,
)


def make_config(**overrides):
    # Start in 2026 at 3% constant inflation: the legacy 2026 base year applies no anchor; the 2027 base year one year.
    values = dict(start_year=2026, years_to_simulate=3, market_period_selection=make_market_period_selection(inflation=3.0),
                  inflation_delta=0.0, results_mode="baseline", sim_type="portfolio_sim", calculate_income_taxes=True,
                  calculate_state_taxes=False, tax_filing_status="Single", state_of_residence=None)
    values.update(overrides)
    return SimpleNamespace(**values)


def prepared_run(config):
    run_context, path_context = RunContext(), PathContext()
    monteCarloEngine.prepare_market_path_sampling(config, run_context=run_context)
    return run_context, path_context


def tax_year_cache(config):
    run_context, path_context = prepared_run(config)
    taxEngine.initialize_tax_engine_for_simulation(config, run_context=run_context, path_context=path_context)
    row = household_schedule_row(60)
    return run_context, taxEngine.prepare_tax_year_cache(0, config, row, run_context=run_context, path_context=path_context)


def test_pin_reaches_the_federal_year_cache_and_the_tax_calculations_called_by_the_core():
    config = make_config()
    with legacy_2026_financial_data():
        run_context, year_cache = tax_year_cache(config)
        assert run_context.tax_base_year_anchor_factor == 1.0
        assert year_cache["ordinary_standard_deduction"] == 16_100
        assert year_cache["ordinary_brackets"][:2] == ((12_400, 0.10), (50_400, 0.12))
        assert year_cache["qd_brackets"][:2] == ((48_350, 0.0), (533_400, 0.15))
        assert year_cache["social_security_wage_base"] == 184_500.0
        split = taxEngine.calculate_total_income_tax_split(16_100.0 + 12_400.0 + 1_000.0, 0.0, year_cache, config, run_context=run_context,
                                                     gross_social_security=0.0, tax_exempt_interest=0.0)
        assert split[0] == pytest.approx(12_400.0 * 0.10 + 1_000.0 * 0.12)
        assert taxEngine.calculate_employee_payroll_tax_split(300_000.0, 0.0, year_cache, config)[0] == pytest.approx(184_500.0 * 0.062)
        bracket_context = taxEngine.get_federal_ordinary_bracket_context(16_100.0 + 20_000.0, year_cache, config)
        assert (bracket_context["lower_threshold"], bracket_context["upper_threshold"]) == (12_400, 50_400)
    # Outside the pin the bundled 2027 values apply, back-projected one year to the 2026 start.
    run_context, year_cache = tax_year_cache(config)
    assert run_context.tax_base_year_anchor_factor == pytest.approx(1.0 / 1.03)
    assert year_cache["ordinary_standard_deduction"] == pytest.approx(16_600.0 / 1.03)
    assert year_cache["social_security_wage_base"] == pytest.approx(192_300.0 / 1.03)


@pytest.mark.parametrize("filing_status,eligible,legacy,bundled", [("Single", 1, 16_100, 16_600 + 2_100),
                                                                   ("Married filing jointly", 2, 32_200, 33_200 + 2 * 1_700)])
def test_pin_removes_the_later_age_65_deduction_from_the_year_cache(filing_status, eligible, legacy, bundled):
    # The approved references predate the additional deduction, so the pin must keep it out even for eligible filers.
    config = make_config(start_year=2027, market_period_selection=make_market_period_selection(inflation=0.0),
                         tax_filing_status=filing_status)

    def deduction():
        run_context, path_context = prepared_run(config)
        taxEngine.initialize_tax_engine_for_simulation(config, run_context=run_context, path_context=path_context)
        single = filing_status == "Single"
        row = household_schedule_row(70, 0 if single else 70, single=single, age_65_count=eligible)
        cache = taxEngine.prepare_tax_year_cache(0, config, row, run_context=run_context, path_context=path_context)
        return cache["ordinary_standard_deduction"]

    with legacy_2026_financial_data():
        assert deduction() == legacy
    assert deduction() == bundled


def test_pin_reaches_the_qcd_limit():
    config = make_config(qcd_settings={"husband": dict(enabled=True, mode="Fixed Amount", amount=500_000.0, percent=0.0, start_age=70.5, end_age=None)})
    portfolio = SimpleNamespace(total_value_pre=1_000_000.0)

    def qcd():
        run_context, path_context = prepared_run(config)
        return withdrawalEngine.calculate_qcd(portfolio, "husband", 75, True, 0.0, 0, config, run_context=run_context, path_context=path_context)["qcd"]

    with legacy_2026_financial_data():
        assert qcd() == pytest.approx(111_000.0)
    assert qcd() == pytest.approx(114_000.0 / 1.03)


def test_pin_reaches_irmaa_tiers_and_surcharges():
    # At 0% inflation neither base year changes the thresholds, so the legacy and bundled tiers are directly distinct.
    config = make_config(market_period_selection=make_market_period_selection(inflation=0.0), irmaa_enabled=True)
    person = SimpleNamespace(medicare_start_age=65)

    def medicare():
        run_context, path_context = prepared_run(config)
        expenseEngine.initialize_expense_engine_for_simulation(config, run_context=run_context, path_context=path_context)
        medicareEngine.initialize_medicare_engine_for_simulation(config, run_context=run_context, path_context=path_context)
        levels = []
        for magi in (109_000.0, 109_000.01, 218_000.01):
            result = medicareEngine.calculate_household_irmaa(person, person, 70, 0, 0, False, True, False, magi, True, True,
                                                              config, run_context=run_context, path_context=path_context)
            levels.append(result["level"])
        surcharge = medicareEngine.calculate_person_irmaa(person, 70, 2, 0, config, run_context=run_context, path_context=path_context)
        return levels, surcharge

    with legacy_2026_financial_data():
        levels, surcharge = medicare()
        assert levels == [0, 1, 4]
        assert surcharge == pytest.approx(12.0 * (202.90 * 1.0 + 37.50))
    # The bundled 2027 Single thresholds (112,000 and 212,000) and tier-2 surcharges apply outside the pin.
    levels, surcharge = medicare()
    assert levels == [0, 0, 4]
    assert surcharge == pytest.approx(12.0 * (209.40 * 1.0 + 39.70))


@pytest.mark.parametrize("mode,legacy,current", [
    # Withdrawals from year 3 at 10% inflation: the approved base indexes all three years, CF-02 only the third.
    ("Percentage + Inflation", [40_000 * 1.1 ** 3, 40_000 * 1.1 ** 4], [44_000, 48_400]),
    # Other modes are unchanged by CF-02 and by the pin.
    ("Percentage", [40_000, 40_000], [40_000, 40_000]),
    ("Fixed Dollar Amount + Inflation", [30_000 * 1.1 ** 3, 30_000 * 1.1 ** 4], [30_000 * 1.1 ** 3, 30_000 * 1.1 ** 4]),
])
def test_withdrawal_base_pin_reaches_the_core_retirement_withdrawals(mode, legacy, current):
    config = make_simulation(years_to_simulate=4, always_use_expense_mode=False, retirement_withdraw_mode=mode,
                             retirement_withdraw_pct=4.0, retirement_withdraw_dollars=30_000.0,
                             market_period_selection=make_market_period_selection(inflation=10.0))

    def withdrawals():
        core = run_pipeline(make_portfolio(cash_post=1_000_000), make_portfolio(), make_person(age=60, retire_age=63),
                            make_person(), DynamicExpenses(), config, force_num_sims=1)["core"]
        return core["breakdown_by_class"]["withdrawal"][0]

    with legacy_percentage_inflation_withdrawal_base():
        np.testing.assert_allclose(withdrawals(), [0, 0, 0] + legacy, rtol=1e-12, atol=1e-9)
    np.testing.assert_allclose(withdrawals(), [0, 0, 0] + current, rtol=1e-12, atol=1e-9)
    assert withdrawalEngine.calculate_retirement_withdrawal.__module__ == withdrawalEngine.__name__


def test_schema1_state_pin_reaches_the_core_state_tax_and_c1_is_restored_afterwards():
    # Wages and qualified dividends in Colorado. Schema 1 taxed both at a flat, unscaled 4.4%; R6 Colorado starts
    # from federal taxable income, so its liability differs.
    config = make_simulation(years_to_simulate=2, calculate_state_taxes=True, state_of_residence="CO",
                             post_tax_equity_dividend_yield=0.02, market_period_selection=make_market_period_selection(
                                 equities=2.0, inflation=3.0))

    def state_core():
        return run_pipeline(make_portfolio(equity_post=500_000), make_portfolio(), make_person(age=60, income=80_000),
                            make_person(), DynamicExpenses(), config, force_num_sims=1)["core"]

    with legacy_schema1_state_tax():
        legacy = state_core()
    current = state_core()
    # Wages inflate 3% from the start year and the reinvested surplus raises the second year's dividends; the pinned
    # rate applies to whatever is paid.
    wages = np.array([80_000.0 * 1.03, 80_000.0 * 1.03 ** 2])
    np.testing.assert_allclose(legacy["breakdown_by_class"]["work"][0, 1:], wages, rtol=0, atol=1e-6)
    dividends = legacy["qualified_equity_distributions"][0, 1:]
    assert dividends[0] == pytest.approx(10_000.0, rel=0, abs=1e-6)
    np.testing.assert_allclose(legacy["state_income_tax"][0, 1:], (wages + dividends) * 0.044, rtol=0, atol=1e-6)
    current_dividends = current["qualified_equity_distributions"][0, 1:]
    assert np.all(np.abs(current["state_income_tax"][0, 1:] - (wages + current_dividends) * 0.044) > 1.0)
    assert taxStateEngine.calculate_state_income_tax_v2.__module__ == taxStateEngine.__name__


def test_rounded_threshold_pin_reaches_the_core_irmaa_and_unrounded_thresholds_are_restored_afterwards():
    # Single from 2026 at 3% inflation with the bundled 2027 data. The first threshold is 112,000 / 1.03 = 108,737.86 in
    # 2026, the published 112,000 in 2027 and 112,000 * 1.03 = 115,360 in 2028; the approved rule rounded these to
    # 109,000, 112,000 and 115,000. The 2026 lookback MAGI of 115,200 used for 2028 lies between the 2028 values, so it
    # is tier 1 only under the pin.
    config = make_simulation(years_to_simulate=2, irmaa_enabled=True,
                             historical_magi=dict(two_years_prior=100_000.0, one_year_prior=115_200.0),
                             market_period_selection=make_market_period_selection(inflation=3.0))

    def irmaa_core():
        return run_pipeline(make_portfolio(cash_post=100_000), make_portfolio(), make_person(age=70), make_person(),
                            DynamicExpenses(), config, force_num_sims=1)["core"]

    def thresholds():
        run_context, path_context = prepared_run(config)
        expenseEngine.initialize_expense_engine_for_simulation(config, run_context=run_context, path_context=path_context)
        medicareEngine.initialize_medicare_engine_for_simulation(config, run_context=run_context, path_context=path_context)
        return medicareEngine._get_irmaa_thresholds(0, True, config, run_context=run_context, path_context=path_context)

    with legacy_rounded_irmaa_thresholds():
        assert thresholds() == [109_000.0, 137_000.0, 172_000.0, 206_000.0, 500_000.0]
        legacy = irmaa_core()
    assert thresholds()[0] == pytest.approx(112_000 / 1.03, rel=1e-12, abs=0)
    current = irmaa_core()
    assert config.start_year == 2026 and current["year"][0, 2] == 2028
    # 2027 compares the 2025 lookback with the published thresholds in both runs.
    assert legacy["irmaa_level"][0, 1] == current["irmaa_level"][0, 1] == 0
    assert legacy["irmaa_upper_threshold"][0, 1] == current["irmaa_upper_threshold"][0, 1] == 112_000.0
    # 2028: rounded tier 1 (over 115,000 to 141,000 * 1.03 = 145,230, rounded 145,000) against unrounded tier 0.
    assert legacy["irmaa_level"][0, 2] == 1 and current["irmaa_level"][0, 2] == 0
    assert (legacy["irmaa_lower_threshold"][0, 2], legacy["irmaa_upper_threshold"][0, 2]) == (115_000.0, 145_000.0)
    assert current["irmaa_upper_threshold"][0, 2] == pytest.approx(115_360.0, rel=1e-12, abs=0)
    assert legacy["irmaa"][0, 2] > 0.0 and current["irmaa"][0, 2] == 0.0
    assert medicareEngine._get_irmaa_thresholds.__module__ == medicareEngine.__name__
