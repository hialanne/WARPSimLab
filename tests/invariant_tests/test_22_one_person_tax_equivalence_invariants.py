import numpy as np
import pytest

from tests.architectural_helpers import run_invariant_case as run_case

#pytest.skip("Skipping invariant tests for now", allow_module_level=True)

# Production requires two-person households to file Married filing jointly, so a
# zeroed-wife household can no longer be taxed as Single. These invariants compare
# a zeroed-wife joint return with the equivalent single filer: income must be
# identical before filing-status-driven cash differences compound, and the joint
# return must never cost more tax than the single return on the same income.

TAX_CASE = dict(calculate_income_taxes=True, calculate_state_taxes=True, state_of_residence="CA", years_to_simulate=5)
ZEROED_WIFE = dict(
    wife_income=0.0, wife_ss=0.0, wife_pension=0.0, wife_annuity=0.0, wife_annual_401k_contribution=0.0,
    wife_annual_employer_match=0.0, wife_equity_pre=0.0, wife_equity_post=0.0, wife_bond_pre=0.0,
    wife_bond_post=0.0, wife_cash_pre=0.0, wife_cash_post=0.0, wife_real_estate=0.0,
)
FIRST_YEAR = (slice(None), 1)


def _single_and_zeroed_wife(make_case, **overrides):
    single_core, _ = run_case(make_case, second_person_enabled=False, **TAX_CASE, **overrides)
    zero_wife_core, zero_wife_cfg = run_case(make_case, second_person_enabled=True, **TAX_CASE, **ZEROED_WIFE, **overrides)
    assert zero_wife_cfg.tax_filing_status == "Married filing jointly"
    return single_core, zero_wife_core


def test_zeroed_wife_joint_return_never_taxes_more_than_single_return_on_identical_income(make_case):
    single_core, zero_wife_core = _single_and_zeroed_wife(make_case)

    np.testing.assert_allclose(single_core["magi"][FIRST_YEAR], zero_wife_core["magi"][FIRST_YEAR], rtol=0.0, atol=1e-8)
    for key in ("federal_ordinary_tax", "federal_qualified_dividend_tax", "state_income_tax", "taxes"):
        assert np.all(zero_wife_core[key][FIRST_YEAR] <= single_core[key][FIRST_YEAR] + 1e-8), key
    # Joint brackets must actually apply: the same wages fall in a lower federal bracket.
    assert np.all(zero_wife_core["federal_ordinary_tax"][FIRST_YEAR] < single_core["federal_ordinary_tax"][FIRST_YEAR])
    assert np.all(zero_wife_core["tax_bracket"][FIRST_YEAR] < single_core["tax_bracket"][FIRST_YEAR])
    # Payroll tax depends on the identical husband wages, not on the household's filing status, in every year.
    np.testing.assert_allclose(single_core["payroll_tax"], zero_wife_core["payroll_tax"], rtol=0.0, atol=1e-8)


def test_zeroed_wife_case_matches_single_person_case_for_income_accounting_outputs(make_case):
    single_core, zero_wife_core = _single_and_zeroed_wife(make_case)

    np.testing.assert_allclose(single_core["gross_income"][FIRST_YEAR], zero_wife_core["gross_income"][FIRST_YEAR], rtol=0.0, atol=1e-8)
    # With identical income, the whole first-year net profit difference is the tax difference.
    np.testing.assert_allclose(
        zero_wife_core["net_profit"][FIRST_YEAR] - single_core["net_profit"][FIRST_YEAR],
        single_core["taxes"][FIRST_YEAR] - zero_wife_core["taxes"][FIRST_YEAR], rtol=0.0, atol=1e-8)
    np.testing.assert_allclose(single_core["total_assets"][:, 0], zero_wife_core["total_assets"][:, 0], rtol=0.0, atol=1e-8)


def test_zeroed_wife_case_keeps_wife_net_income_zero(make_case):
    # Household surpluses are split into both spouses' accounts and would earn wife
    # income, so spending exceeds after-tax income here to isolate the zeroed wife.
    core, cfg = run_case(make_case, second_person_enabled=True, **TAX_CASE, **ZEROED_WIFE, post_tax_equity_dividend_yield=0.0,
                         annual_expense=90_000.0)

    assert cfg.tax_filing_status == "Married filing jointly"
    assert np.all(core["net_profit"][:, 1:] <= 0.0)
    assert np.allclose(core["net_income_wife"], 0.0)
