"""Federal ordinary income, qualified dividend/LTCG and employee payroll taxation (taxFedEngine).

Published 2027 values (Rev. Proc. 2026-35, SSA 2027 fact sheet). Tests at 0% inflation see them unadjusted for any start
year. Year caches are prepared by the taxEngine coordinator, as in the core.
"""

from math import inf

import pytest

from src.warpsimlab.sim.engines import taxFedEngine
from tests.module_tests.sim.engines.tax_test_helpers import init_year, make_config


# -------------------------
# Federal ordinary income tax
# -------------------------

def test_federal_tax_single_below_standard_deduction_is_zero():
    year_cache = init_year(make_config(tax_filing_status="Single"), 0)
    tax, marginal_rate = taxFedEngine.calculate_us_federal_income_tax(16600.0, year_cache)
    assert tax == pytest.approx(0.0)
    assert marginal_rate == pytest.approx(0.0)


def test_federal_tax_single_first_bracket_exact():
    year_cache = init_year(make_config(tax_filing_status="Single"), 0)
    tax, marginal_rate = taxFedEngine.calculate_us_federal_income_tax(16600.0 + 12800.0, year_cache)
    assert tax == pytest.approx(12800.0 * 0.10)
    assert marginal_rate == pytest.approx(0.10)


def test_federal_tax_single_second_bracket_edge():
    year_cache = init_year(make_config(tax_filing_status="Single"), 0)
    expected = 12800.0 * 0.10 + (52025.0 - 12800.0) * 0.12
    tax, marginal_rate = taxFedEngine.calculate_us_federal_income_tax(16600.0 + 52025.0, year_cache)
    assert tax == pytest.approx(expected)
    assert marginal_rate == pytest.approx(0.12)


def test_federal_tax_married_below_standard_deduction_is_zero():
    year_cache = init_year(make_config(tax_filing_status="Married Filing Jointly"), 0)
    tax, marginal_rate = taxFedEngine.calculate_us_federal_income_tax(33200.0, year_cache)
    assert tax == pytest.approx(0.0)
    assert marginal_rate == pytest.approx(0.0)


def test_federal_tax_inflation_adjusts_deduction_and_brackets():
    # Start in the 2027 dataset base year so year 1 applies exactly one year of modeled inflation.
    year_cache = init_year(make_config(tax_filing_status="Single", start_year=2027, inflation_rate=0.1), 1)
    standard = 16600.0 * 1.10
    taxable = 12800.0 * 1.10
    tax, marginal_rate = taxFedEngine.calculate_us_federal_income_tax(standard + taxable, year_cache)
    assert tax == pytest.approx(taxable * 0.10)
    assert marginal_rate == pytest.approx(0.10)


def test_federal_tax_negative_income_is_zero():
    year_cache = init_year(make_config(tax_filing_status="Single"), 0)
    tax, marginal_rate = taxFedEngine.calculate_us_federal_income_tax(-1000.0, year_cache)
    assert tax == pytest.approx(0.0)
    assert marginal_rate == pytest.approx(0.0)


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
    tax, marginal_rate = taxFedEngine.calculate_us_federal_income_tax(deduction + ceiling, year_cache)
    assert tax == pytest.approx(published_tax, rel=0, abs=1e-7)
    assert marginal_rate == rate_below
    tax, marginal_rate = taxFedEngine.calculate_us_federal_income_tax(deduction + ceiling + 100.0, year_cache)
    assert tax == pytest.approx(published_tax + 100.0 * rate_above, rel=0, abs=1e-7)
    assert marginal_rate == rate_above


# -------------------------
# Federal ordinary bracket context (reported bracket thresholds)
# -------------------------

@pytest.mark.parametrize("status,ordinary,taxable,lower,upper", [
    # Income below the standard deduction reports zero taxable income in the first bracket.
    ("Single", 10_000.0, 0.0, 0.0, 12_800.0),
    # A bracket ceiling belongs to the bracket below it.
    ("Single", 16_600.0 + 12_800.0, 12_800.0, 0.0, 12_800.0),
    ("Single", 16_600.0 + 12_800.01, 12_800.01, 12_800.0, 52_025.0),
    ("Married Filing Jointly", 33_200.0 + 150_000.0, 150_000.0, 104_050.0, 218_250.0),
    # The unbounded top bracket reports -1 as its upper threshold.
    ("Single", 16_600.0 + 1_000_000.0, 1_000_000.0, 661_375.0, -1.0),
    ("Married Filing Jointly", 33_200.0 + 793_650.01, 793_650.01, 793_650.0, -1.0),
])
def test_bracket_context_reports_taxable_income_and_current_bracket_thresholds(status, ordinary, taxable, lower, upper):
    cfg = make_config(tax_filing_status=status)
    context = taxFedEngine.get_federal_ordinary_bracket_context(ordinary, init_year(cfg, 0), cfg)
    assert context == {"taxable_ordinary_income": pytest.approx(taxable, rel=0, abs=1e-9), "lower_threshold": lower,
                       "upper_threshold": upper}


def test_bracket_context_thresholds_follow_inflated_year_cache():
    cfg = make_config(start_year=2027, inflation_rate=0.10)
    year_cache = init_year(cfg, 1)
    context = taxFedEngine.get_federal_ordinary_bracket_context(16_600.0 * 1.1 + 20_000.0, year_cache, cfg)
    assert context["taxable_ordinary_income"] == pytest.approx(20_000.0)
    assert context["lower_threshold"] == pytest.approx(12_800.0 * 1.1)
    assert context["upper_threshold"] == pytest.approx(52_025.0 * 1.1)


def test_bracket_context_is_inactive_when_income_taxes_are_off():
    cfg = make_config(calculate_income_taxes=False)
    context = taxFedEngine.get_federal_ordinary_bracket_context(500_000.0, init_year(cfg, 0), cfg)
    assert context == {"taxable_ordinary_income": 0.0, "lower_threshold": -1.0, "upper_threshold": -1.0}


# -------------------------
# Qualified dividend and LTCG tax
# -------------------------

def test_qualified_dividend_tax_zero_when_no_dividends():
    year_cache = init_year(make_config(tax_filing_status="Single"), 0)
    tax = taxFedEngine.calculate_us_federal_qualified_dividend_tax(ordinary_income=50000.0, qualified_equity_distributions=0.0, year_cache=year_cache)
    assert tax == pytest.approx(0.0)


def test_qualified_dividend_tax_single_all_in_zero_percent_band():
    year_cache = init_year(make_config(tax_filing_status="Single"), 0)
    tax = taxFedEngine.calculate_us_federal_qualified_dividend_tax(ordinary_income=30000.0, qualified_equity_distributions=10000.0, year_cache=year_cache)
    assert tax == pytest.approx(0.0)


def test_qualified_dividend_tax_single_crosses_from_zero_to_fifteen_percent():
    year_cache = init_year(make_config(tax_filing_status="Single"), 0)
    # Ordinary taxable income 40,000 - 16,600 = 23,400 leaves 51,050 - 23,400 = 27,650 of the 0% band.
    tax = taxFedEngine.calculate_us_federal_qualified_dividend_tax(ordinary_income=40000.0, qualified_equity_distributions=30000.0, year_cache=year_cache)
    assert tax == pytest.approx((30000.0 - 27650.0) * 0.15)


def test_qualified_dividend_tax_single_crosses_into_twenty_percent_band():
    year_cache = init_year(make_config(tax_filing_status="Single"), 0)
    tax = taxFedEngine.calculate_us_federal_qualified_dividend_tax(ordinary_income=600000.0, qualified_equity_distributions=10000.0, year_cache=year_cache)
    assert tax == pytest.approx(10000.0 * 0.20)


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
    tax = taxFedEngine.calculate_us_federal_qualified_dividend_tax(ordinary, qualified, year_cache)
    assert tax == pytest.approx(expected, rel=0, abs=1e-7)


# -------------------------
# Employee payroll taxes
# -------------------------

def payroll(husband_wages, wife_wages, *, status="Single", start_year=2026, inflation_rate=0.0, year=0, enabled=True):
    cfg = make_config(tax_filing_status=status, start_year=start_year, inflation_rate=inflation_rate)
    cfg.calculate_payroll_taxes = enabled
    year_cache = init_year(cfg, year)
    return taxFedEngine.calculate_employee_payroll_tax_split(husband_wages, wife_wages, year_cache, cfg)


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


# -------------------------
# Federal dataset tables
# -------------------------

def test_federal_tables_are_keyed_by_filing_status_and_share_the_ordinary_standard_deduction():
    assert set(taxFedEngine.FEDERAL_ORDINARY_TAX_TABLES) == set(taxFedEngine.FEDERAL_QUALIFIED_DIVIDEND_TAX_TABLES) == {"Single", "Other"}
    assert taxFedEngine.FEDERAL_ORDINARY_TAX_TABLES["Single"] == (16_600, ((12_800, 0.10), (52_025, 0.12), (109_125, 0.22), (208_325, 0.24),
                                                                         (264_550, 0.32), (661_375, 0.35), (inf, 0.37)))
    assert taxFedEngine.FEDERAL_QUALIFIED_DIVIDEND_TAX_TABLES["Single"] == (16_600, ((51_050, 0.0), (563_200, 0.15), (inf, 0.20)))
    assert taxFedEngine.FEDERAL_ORDINARY_TAX_TABLES["Other"][0] == taxFedEngine.FEDERAL_QUALIFIED_DIVIDEND_TAX_TABLES["Other"][0] == 33_200
