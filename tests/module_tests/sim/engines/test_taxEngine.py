
from src.warpsimlab.sim.simulationObject import PathContext

from src.warpsimlab.sim.simulationObject import RunContext
import types

import numpy as np
import pytest

from src.warpsimlab.sim.engines import monteCarloEngine, taxEngine
from tests.architectural_helpers import make_market_period_selection


def make_config(
    *,
    years_to_simulate=5,
    start_year=2026,
    inflation_rate=0.0,
    inflation_delta=0.0,
    calculate_income_taxes=True,
    calculate_state_taxes=False,
    tax_filing_status="Single",
    state_of_residence=None,
):
    return types.SimpleNamespace(
        years_to_simulate=years_to_simulate,
        start_year=start_year,
        market_period_selection=make_market_period_selection(inflation=inflation_rate * 100.0),
        inflation_delta=inflation_delta,
        calculate_income_taxes=calculate_income_taxes,
        calculate_state_taxes=calculate_state_taxes,
        tax_filing_status=tax_filing_status,
        state_of_residence=state_of_residence,

        results_mode="standard",
        sim_type="cashflow_sim",
        monte_carlo_mode="pathBasedAnnualSampling",
    )

def init_year(cfg, year, *, path_context=None, run_context=None):
    if path_context is None:
        path_context = PathContext()
    if run_context is None:
        run_context = RunContext()
    # Run preparation supplies the constant inflation used by the tax anchor, as in the core.
    monteCarloEngine.prepare_market_path_sampling(cfg, run_context=run_context)
    taxEngine.initialize_tax_engine_for_simulation(cfg, run_context=run_context, path_context=path_context)
    return taxEngine.prepare_tax_year_cache(year, cfg, run_context=run_context, path_context=path_context)


# -------------------------
# allocate_tax_proportionally
# -------------------------

def test_allocate_tax_proportionally_zero_income_or_zero_tax_returns_zeros():
    out = taxEngine.allocate_tax_proportionally(
        total_tax=100.0,
        by_person_income={"husband": 0.0, "wife": 0.0},
    )
    assert out == {"husband": 0.0, "wife": 0.0}

    out2 = taxEngine.allocate_tax_proportionally(
        total_tax=0.0,
        by_person_income={"husband": 100.0, "wife": 50.0},
    )
    assert out2 == {"husband": 0.0, "wife": 0.0}


def test_allocate_tax_proportionally_sums_to_total_and_is_proportional():
    out = taxEngine.allocate_tax_proportionally(
        total_tax=300.0,
        by_person_income={"husband": 200.0, "wife": 100.0},
    )
    assert out["husband"] == pytest.approx(200.0)
    assert out["wife"] == pytest.approx(100.0)
    assert out["husband"] + out["wife"] == pytest.approx(300.0)


# -------------------------
# Federal ordinary income tax
# -------------------------

# Published 2027 values (Rev. Proc. 2026-35). Tests at 0% inflation see them unadjusted for any start year.

def test_federal_tax_single_below_standard_deduction_is_zero():
    path_context = PathContext()
    cfg = make_config(
        tax_filing_status="Single",
        calculate_income_taxes=True,
    )
    year_cache = init_year(cfg, 0, path_context=path_context)

    tax, marginal_rate = taxEngine.calculate_us_federal_income_tax(16600.0, year_cache)
    assert tax == pytest.approx(0.0)
    assert marginal_rate == pytest.approx(0.0)


def test_federal_tax_single_first_bracket_exact():
    path_context = PathContext()
    cfg = make_config(
        tax_filing_status="Single",
        calculate_income_taxes=True,
    )
    year_cache = init_year(cfg, 0, path_context=path_context)

    total_income = 16600.0 + 12800.0
    tax, marginal_rate = taxEngine.calculate_us_federal_income_tax(total_income, year_cache)
    assert tax == pytest.approx(12800.0 * 0.10)
    assert marginal_rate == pytest.approx(0.10)


def test_federal_tax_single_second_bracket_edge():
    path_context = PathContext()
    cfg = make_config(
        tax_filing_status="Single",
        calculate_income_taxes=True,
    )
    year_cache = init_year(cfg, 0, path_context=path_context)

    total_income = 16600.0 + 52025.0
    expected = 12800.0 * 0.10 + (52025.0 - 12800.0) * 0.12

    tax, marginal_rate = taxEngine.calculate_us_federal_income_tax(total_income, year_cache)
    assert tax == pytest.approx(expected)
    assert marginal_rate == pytest.approx(0.12)


def test_federal_tax_married_below_standard_deduction_is_zero():
    path_context = PathContext()
    cfg = make_config(
        tax_filing_status="Married Filing Jointly",
        calculate_income_taxes=True,
    )
    year_cache = init_year(cfg, 0, path_context=path_context)

    tax, marginal_rate = taxEngine.calculate_us_federal_income_tax(33200.0, year_cache)
    assert tax == pytest.approx(0.0)
    assert marginal_rate == pytest.approx(0.0)


def test_federal_tax_inflation_adjusts_deduction_and_brackets():
    path_context = PathContext()
    # Start in the 2027 dataset base year so year 1 applies exactly one year of modeled inflation.
    cfg = make_config(
        tax_filing_status="Single",
        start_year=2027,
        inflation_rate=0.1,
        calculate_income_taxes=True,
    )
    year_cache = init_year(cfg, 1, path_context=path_context)

    standard = 16600.0 * 1.10
    taxable = 12800.0 * 1.10
    total_income = standard + taxable

    tax, marginal_rate = taxEngine.calculate_us_federal_income_tax(total_income, year_cache)
    assert tax == pytest.approx(taxable * 0.10)
    assert marginal_rate == pytest.approx(0.10)


def test_federal_tax_negative_income_is_zero():
    path_context = PathContext()
    cfg = make_config(
        tax_filing_status="Single",
        calculate_income_taxes=True,
    )
    year_cache = init_year(cfg, 0, path_context=path_context)

    tax, marginal_rate = taxEngine.calculate_us_federal_income_tax(-1000.0, year_cache)
    assert tax == pytest.approx(0.0)
    assert marginal_rate == pytest.approx(0.0)


# -------------------------
# Qualified dividend tax
# -------------------------

def test_qualified_dividend_tax_zero_when_no_dividends():
    path_context = PathContext()
    cfg = make_config(
        tax_filing_status="Single",
        calculate_income_taxes=True,
    )
    year_cache = init_year(cfg, 0, path_context=path_context)

    tax = taxEngine.calculate_us_federal_qualified_dividend_tax(
        ordinary_income=50000.0,
        qualified_equity_distributions=0.0,
        year_cache=year_cache,
    )
    assert tax == pytest.approx(0.0)


def test_qualified_dividend_tax_single_all_in_zero_percent_band():
    path_context = PathContext()
    cfg = make_config(
        tax_filing_status="Single",
        calculate_income_taxes=True,
    )
    year_cache = init_year(cfg, 0, path_context=path_context)

    tax = taxEngine.calculate_us_federal_qualified_dividend_tax(
        ordinary_income=30000.0,
        qualified_equity_distributions=10000.0,
        year_cache=year_cache,
    )
    assert tax == pytest.approx(0.0)


def test_qualified_dividend_tax_single_crosses_from_zero_to_fifteen_percent():
    path_context = PathContext()
    cfg = make_config(
        tax_filing_status="Single",
        calculate_income_taxes=True,
    )
    year_cache = init_year(cfg, 0, path_context=path_context)

    # Ordinary taxable income 40,000 - 16,600 = 23,400 leaves 51,050 - 23,400 = 27,650 of the 0% band.
    qualified_equity_distributions = 30000.0
    expected = (qualified_equity_distributions - 27650.0) * 0.15

    tax = taxEngine.calculate_us_federal_qualified_dividend_tax(
        ordinary_income=40000.0,
        qualified_equity_distributions=qualified_equity_distributions,
        year_cache=year_cache,
    )
    assert tax == pytest.approx(expected)


def test_qualified_dividend_tax_single_crosses_into_twenty_percent_band():
    path_context = PathContext()
    cfg = make_config(
        tax_filing_status="Single",
        calculate_income_taxes=True,
    )
    year_cache = init_year(cfg, 0, path_context=path_context)

    tax = taxEngine.calculate_us_federal_qualified_dividend_tax(
        ordinary_income=600000.0,
        qualified_equity_distributions=10000.0,
        year_cache=year_cache,
    )
    assert tax == pytest.approx(10000.0 * 0.20)


# -------------------------
# State income tax
# -------------------------

def test_state_tax_missing_or_none_state_is_zero():
    path_context = PathContext()
    run_context = RunContext()
    cfg = make_config(
        calculate_state_taxes=True,
        state_of_residence=None,
    )
    year_cache = init_year(cfg, 0, path_context=path_context, run_context=run_context)
    assert taxEngine.calculate_state_income_tax(total_income=100000.0, year_cache=year_cache, sim_config=cfg, run_context=run_context) == pytest.approx(0.0)

    cfg2 = make_config(
        calculate_state_taxes=True,
        state_of_residence="AK",
    )
    year_cache2 = init_year(cfg2, 0, path_context=path_context, run_context=run_context)
    assert taxEngine.calculate_state_income_tax(total_income=100000.0, year_cache=year_cache2, sim_config=cfg2, run_context=run_context) == pytest.approx(0.0)


def test_state_tax_flat_state_colorado():
    path_context = PathContext()
    run_context = RunContext()
    cfg = make_config(
        calculate_state_taxes=True,
        state_of_residence="CO",
    )
    year_cache = init_year(cfg, 0, path_context=path_context, run_context=run_context)

    tax = taxEngine.calculate_state_income_tax(total_income=100000.0, year_cache=year_cache, sim_config=cfg, run_context=run_context)
    assert tax == pytest.approx(100000.0 * 0.044)


def test_state_tax_progressive_alabama_single_year0():
    path_context = PathContext()
    run_context = RunContext()
    cfg = make_config(
        calculate_state_taxes=True,
        state_of_residence="AL",
        tax_filing_status="Single",
    )
    year_cache = init_year(cfg, 0, path_context=path_context, run_context=run_context)

    income = 10000.0
    expected = (
        500.0 * 0.02
        + (3000.0 - 500.0) * 0.04
        + (10000.0 - 3000.0) * 0.05
    )

    tax = taxEngine.calculate_state_income_tax(total_income=income, year_cache=year_cache, sim_config=cfg, run_context=run_context)
    assert tax == pytest.approx(expected)


def test_state_tax_progressive_inflates_brackets():
    path_context = PathContext()
    run_context = RunContext()
    cfg = make_config(
        calculate_state_taxes=True,
        state_of_residence="AL",
        tax_filing_status="Single",
        inflation_rate=0.1,
    )
    year_cache = init_year(cfg, 1, path_context=path_context, run_context=run_context)

    income = 10000.0
    upper1 = 500.0 * 1.10
    upper2 = 3000.0 * 1.10

    expected = (
        upper1 * 0.02
        + (upper2 - upper1) * 0.04
        + (income - upper2) * 0.05
    )

    tax = taxEngine.calculate_state_income_tax(total_income=income, year_cache=year_cache, sim_config=cfg, run_context=run_context)
    assert tax == pytest.approx(expected)


# -------------------------
# Total split tax calculation
# -------------------------

def test_total_income_tax_split_returns_all_zero_when_flags_off():
    path_context = PathContext()
    run_context = RunContext()
    cfg = make_config(
        calculate_income_taxes=False,
        calculate_state_taxes=False,
        tax_filing_status="Single",
    )
    year_cache = init_year(cfg, 0, path_context=path_context, run_context=run_context)

    federal_ordinary_tax, federal_qualified_dividend_tax, state_income_tax, total_tax, federal_marginal_rate = (
        taxEngine.calculate_total_income_tax_split(
            ordinary_income=999999.0,
            qualified_equity_distributions=50000.0,
            year_cache=year_cache,
            sim_config=cfg, run_context=run_context)
    )

    assert federal_ordinary_tax == pytest.approx(0.0)
    assert federal_qualified_dividend_tax == pytest.approx(0.0)
    assert state_income_tax == pytest.approx(0.0)
    assert total_tax == pytest.approx(0.0)
    assert federal_marginal_rate == pytest.approx(0.0)


def test_total_income_tax_split_federal_only():
    path_context = PathContext()
    run_context = RunContext()
    cfg = make_config(
        calculate_income_taxes=True,
        calculate_state_taxes=False,
        tax_filing_status="Single",
    )
    year_cache = init_year(cfg, 0, path_context=path_context, run_context=run_context)

    federal_ordinary_tax, federal_qualified_dividend_tax, state_income_tax, total_tax, federal_marginal_rate = (
        taxEngine.calculate_total_income_tax_split(
            ordinary_income=16600.0 + 12800.0,
            qualified_equity_distributions=0.0,
            year_cache=year_cache,
            sim_config=cfg, run_context=run_context)
    )

    assert federal_ordinary_tax == pytest.approx(12800.0 * 0.10)
    assert federal_qualified_dividend_tax == pytest.approx(0.0)
    assert state_income_tax == pytest.approx(0.0)
    assert total_tax == pytest.approx(12800.0 * 0.10)
    assert federal_marginal_rate == pytest.approx(0.10)


def test_total_income_tax_split_state_only():
    path_context = PathContext()
    run_context = RunContext()
    cfg = make_config(
        calculate_income_taxes=False,
        calculate_state_taxes=True,
        state_of_residence="CO",
    )
    year_cache = init_year(cfg, 0, path_context=path_context, run_context=run_context)

    federal_ordinary_tax, federal_qualified_dividend_tax, state_income_tax, total_tax, federal_marginal_rate = (
        taxEngine.calculate_total_income_tax_split(
            ordinary_income=90000.0,
            qualified_equity_distributions=10000.0,
            year_cache=year_cache,
            sim_config=cfg, run_context=run_context)
    )

    expected_state_tax = (90000.0 + 10000.0) * 0.044

    assert federal_ordinary_tax == pytest.approx(0.0)
    assert federal_qualified_dividend_tax == pytest.approx(0.0)
    assert state_income_tax == pytest.approx(expected_state_tax)
    assert total_tax == pytest.approx(expected_state_tax)
    assert federal_marginal_rate == pytest.approx(0.0)


def test_total_income_tax_split_negative_inputs_raise_runtime_error(diagnostic_home):
    path_context = PathContext()
    run_context = RunContext()
    cfg = make_config(
        calculate_income_taxes=True,
        calculate_state_taxes=True,
        tax_filing_status="Single",
        state_of_residence="CO",
    )
    year_cache = init_year(cfg, 0, path_context=path_context, run_context=run_context)

    with pytest.raises(RuntimeError, match="negative income inputs"):
        taxEngine.calculate_total_income_tax_split(
            ordinary_income=-100.0,
            qualified_equity_distributions=-50.0,
            year_cache=year_cache,
            sim_config=cfg, run_context=run_context)




# -------------------------
# 2027 federal data: boundaries, stacking and base-year anchoring
# -------------------------

# Rev. Proc. 2026-35 section 3.01: taxable-income ceilings and the published tax due at each ceiling.
SINGLE_2027_BOUNDARIES = [(12_800, 1_280.0, 0.10, 0.12), (52_025, 5_987.0, 0.12, 0.22), (109_125, 18_549.0, 0.22, 0.24),
                          (208_325, 42_357.0, 0.24, 0.32), (264_550, 60_349.0, 0.32, 0.35), (661_375, 199_237.75, 0.35, 0.37)]
JOINT_2027_BOUNDARIES = [(25_600, 2_560.0, 0.10, 0.12), (104_050, 11_974.0, 0.12, 0.22), (218_250, 37_098.0, 0.22, 0.24),
                         (416_650, 84_714.0, 0.24, 0.32), (529_100, 120_698.0, 0.32, 0.35), (793_650, 213_290.5, 0.35, 0.37)]
BOUNDARY_CASES = []
for _boundary in SINGLE_2027_BOUNDARIES:
    BOUNDARY_CASES.append(("Single", 16_600.0) + _boundary)
for _boundary in JOINT_2027_BOUNDARIES:
    BOUNDARY_CASES.append(("Married Filing Jointly", 33_200.0) + _boundary)


@pytest.mark.parametrize("status,deduction,ceiling,published_tax,rate_below,rate_above", BOUNDARY_CASES)
def test_federal_tax_matches_published_2027_tax_at_every_bracket_ceiling(status, deduction, ceiling, published_tax,
                                                                        rate_below, rate_above):
    year_cache = init_year(make_config(tax_filing_status=status), 0)
    tax, marginal_rate = taxEngine.calculate_us_federal_income_tax(deduction + ceiling, year_cache)
    assert tax == pytest.approx(published_tax, rel=0, abs=1e-7)
    assert marginal_rate == rate_below
    tax, marginal_rate = taxEngine.calculate_us_federal_income_tax(deduction + ceiling + 100.0, year_cache)
    assert tax == pytest.approx(published_tax + 100.0 * rate_above, rel=0, abs=1e-7)
    assert marginal_rate == rate_above


@pytest.mark.parametrize("status,ordinary,qualified,expected", [
    # Joint: 100,000 - 33,200 = 66,800 ordinary taxable leaves 35,300 of the 102,100 zero band.
    ("Married Filing Jointly", 100_000.0, 50_000.0, 14_700.0 * 0.15),
    # Joint: the unused 33,200 deduction shelters dividends first; 116,800 taxable exceeds the zero band by 14,700.
    ("Married Filing Jointly", 0.0, 150_000.0, 14_700.0 * 0.15),
    # Single: 6,600 ordinary leaves 10,000 unused deduction; the remaining 40,000 fits the 51,050 zero band.
    ("Single", 6_600.0, 50_000.0, 0.0),
    # Single: 550,000 ordinary taxable leaves 13,200 of the 563,200 15% band; the rest is taxed at 20%.
    ("Single", 566_600.0, 30_000.0, 13_200.0 * 0.15 + 16_800.0 * 0.20),
    # Joint: dividends straddle all three bands above 90,000 ordinary taxable income.
    ("Married Filing Jointly", 123_200.0, 600_000.0, (633_600.0 - 102_100.0) * 0.15 + (690_000.0 - 633_600.0) * 0.20),
])
def test_qualified_dividends_stack_above_ordinary_income_with_2027_thresholds(status, ordinary, qualified, expected):
    year_cache = init_year(make_config(tax_filing_status=status), 0)
    tax = taxEngine.calculate_us_federal_qualified_dividend_tax(ordinary, qualified, year_cache)
    assert tax == pytest.approx(expected, rel=0, abs=1e-7)


@pytest.mark.parametrize("start_year", [2024, 2026, 2027, 2028, 2030])
@pytest.mark.parametrize("year", [0, 2])
def test_federal_parameters_are_anchored_to_the_2027_base_year_by_modeled_inflation(start_year, year):
    run_context = RunContext()
    cfg = make_config(start_year=start_year, inflation_rate=0.03)
    year_cache = init_year(cfg, year, run_context=run_context)
    # Starts before 2027 back-project the published values; later starts grow them. Not historical tax law.
    factor = 1.03 ** (start_year - 2027 + year)
    assert run_context.tax_base_year_anchor_factor == pytest.approx(1.03 ** (start_year - 2027))
    assert year_cache["ordinary_standard_deduction"] == pytest.approx(16_600.0 * factor)
    assert year_cache["ordinary_brackets"][0] == (pytest.approx(12_800.0 * factor), 0.10)
    assert year_cache["ordinary_brackets"][-1] == (float("inf"), 0.37)
    assert year_cache["qd_brackets"][0] == (pytest.approx(51_050.0 * factor), 0.0)
    assert year_cache["qd_brackets"][1] == (pytest.approx(563_200.0 * factor), 0.15)
    assert year_cache["social_security_wage_base"] == pytest.approx(192_300.0 * factor)


@pytest.mark.parametrize("window,factors", [(0, (1.0, 1.10, 1.32)), (1, (1.0, 1.20, 1.20))])
def test_federal_parameters_follow_each_historical_window_inflation_path(window, factors):
    # The start-year anchor uses configured constant inflation (2% here, start 2026); later years use the window path.
    cfg = types.SimpleNamespace(years_to_simulate=2, start_year=2026, tax_filing_status="Single",
                                state_of_residence=None, results_mode="risk_analysis", sim_type="portfolio_sim",
                                risk_analysis_mode="historical_windows")
    run_context = RunContext(constant_inflation_rate=0.02, hist_inflation=np.array([0.10, 0.20, 0.0]),
                             hist_window_start_indices=np.array([0, 1]))
    path_context = PathContext(active_historical_sim_index=window)
    taxEngine.initialize_tax_engine_for_simulation(cfg, run_context=run_context, path_context=path_context)
    for year in range(3):
        year_cache = taxEngine.prepare_tax_year_cache(year, cfg, run_context=run_context, path_context=path_context)
        factor = factors[year] / 1.02
        assert year_cache["ordinary_standard_deduction"] == pytest.approx(16_600.0 * factor), year
        assert year_cache["ordinary_brackets"][1][0] == pytest.approx(52_025.0 * factor), year
        assert year_cache["social_security_wage_base"] == pytest.approx(192_300.0 * factor), year
    # Historical paths never populate the shared constant-inflation cache.
    assert run_context.constant_tax_year_cache is None


# -------------------------
# Employee payroll taxes
# -------------------------

def payroll(husband_wages, wife_wages, *, status="Single", start_year=2026, inflation_rate=0.0, year=0, enabled=True):
    cfg = make_config(tax_filing_status=status, start_year=start_year, inflation_rate=inflation_rate)
    cfg.calculate_payroll_taxes = enabled
    year_cache = init_year(cfg, year)
    return taxEngine.calculate_employee_payroll_tax_split(husband_wages, wife_wages, year_cache, cfg)


def test_social_security_wage_base_applies_to_each_worker_separately():
    social_security, medicare, additional, total = payroll(250_000.0, 250_000.0, status="Married Filing Jointly")
    assert social_security == pytest.approx(2 * 192_300.0 * 0.062)
    assert medicare == pytest.approx(500_000.0 * 0.0145)
    assert additional == pytest.approx(250_000.0 * 0.009)
    assert total == pytest.approx(social_security + medicare + additional)
    # One high earner does not use the other worker's wage base.
    assert payroll(250_000.0, 50_000.0, status="Married Filing Jointly")[0] == pytest.approx((192_300.0 + 50_000.0) * 0.062)
    assert payroll(192_300.0, 0.0)[0] == pytest.approx(192_300.0 * 0.062)
    assert payroll(192_300.01, 0.0)[0] == pytest.approx(192_300.0 * 0.062)


@pytest.mark.parametrize("status,threshold", [("Single", 200_000.0), ("Married Filing Jointly", 250_000.0)])
def test_additional_medicare_tax_starts_above_household_threshold(status, threshold):
    assert payroll(threshold, 0.0, status=status)[2] == 0.0
    assert payroll(threshold + 1_000.0, 0.0, status=status)[2] == pytest.approx(9.0)
    if status != "Single":
        # The joint threshold applies to combined household wages.
        assert payroll(threshold / 2 + 500.0, threshold / 2 + 500.0, status=status)[2] == pytest.approx(9.0)


def test_payroll_wage_base_is_inflation_anchored_but_additional_medicare_threshold_is_fixed():
    # Start 2029 at 3%: the wage base is 192,300 * 1.03**2; the statutory 200,000 threshold is not indexed.
    social_security, medicare, additional, total = payroll(300_000.0, 0.0, start_year=2029, inflation_rate=0.03)
    assert social_security == pytest.approx(192_300.0 * 1.03 ** 2 * 0.062)
    assert additional == pytest.approx(100_000.0 * 0.009)


def test_payroll_disabled_or_nonpositive_wages_produce_no_payroll_tax():
    assert payroll(300_000.0, 300_000.0, enabled=False) == (0.0, 0.0, 0.0, 0.0)
    assert payroll(-5_000.0, 0.0) == (0.0, 0.0, 0.0, 0.0)
