"""Frozen R6 state income tax references (C1), evaluated through the taxEngine coordinator.

tests/reference_data/state_tax_r6 holds the independently calculated R6 household (159), wage (102) and focused (18)
cases and the review-only R6 dataset, byte for byte as delivered with the C1 verification (SHA256SUMS.txt). They are
frozen expectations: never regenerate them from production output. Research files (methodology and evidence ledger)
are not test inputs and stay outside both the tests and the runtime data.

Conventions from State_Tax_Methodology_R6.md: owner A is the husband and B the wife, a blank second age means Single,
unlisted amounts are zero, wages are adjusted, interest is taxable and the anchor is 1 (2027 start, no inflation).
Joint wage cases split wages equally. Focused conversions are the owner's taxable Roth conversion. The coordinator
receives gross-inclusive ordinary income. Final liabilities are compared within 1e-6 USD (largest verified error
4.0e-7) and intermediate balances within one cent, as the methodology requires before production tolerances.
"""

import csv
import hashlib
import json
from pathlib import Path

import pytest

from src.warpsimlab.sim.engines import taxStateEngine
from src.warpsimlab.sim.simulationObject import StateTaxIncome
from src.warpsimlab.utils import io_utils
from tests.module_tests.sim.engines.tax_test_helpers import coordinated_tax, household_year

R6 = Path(__file__).resolve().parents[1] / "reference_data" / "state_tax_r6"
REVIEW_SHA256 = "88012147e2861c5ee3e75f1ed20bf860339f1047773764a6417ad0bb8a5c0995"
# The only approved metadata differences between the frozen review dataset and production: field, review text, production text.
APPROVED_METADATA_CHANGES = (
    ("purpose", "review_only", "production"),
    ("limitations",
     "Final candidate for independent verification only. See State_Tax_Methodology_R6.md and State_Evidence_R6.csv. "
     "Earlier-year estimates remain.",
     "State income tax calculations are planning estimates. Earlier-year parameters and simplified tax rules are used "
     "where applicable."),
)
LIABILITY_ATOL = 1e-6
BALANCE_ATOL = 0.01
OWNER_SOURCES = (("wages", "adjusted_wages"), ("pension", "pension"), ("annuity", "annuity"),
                 ("traditional_distributions", "traditional_distributions"), ("roth_conversion", "roth_conversion"),
                 ("interest", "bond_interest"), ("gross_ss", "gross_ss"))


def _amount(value):
    if value in ("", None):
        return 0.0
    return float(value)


def _rows(filename):
    with open(R6 / filename, newline="", encoding="ascii") as handle:
        return list(csv.DictReader(handle))


def _household_case(row):
    """Owner detail, gross-inclusive ordinary income and ages for one household reference row."""
    joint = row["B_age"] != ""
    detail = StateTaxIncome()
    ordinary = 0.0
    owners = [("A", "husband")]
    if joint:
        owners.append(("B", "wife"))
    for prefix, owner in owners:
        for column, field in OWNER_SOURCES:
            amount = _amount(row[f"{prefix}_{column}"])
            setattr(detail, f"{owner}_{field}", amount)
            ordinary += amount
    w_age = None
    if joint:
        w_age = int(row["B_age"])
    return detail, ordinary, int(row["A_age"]), w_age


def _wage_case(row):
    detail = StateTaxIncome()
    wages = _amount(row["household_wages"])
    if row["filing"] == "Other":
        detail.husband_adjusted_wages = wages / 2.0
        detail.wife_adjusted_wages = wages / 2.0
        return detail, wages, 50, 50
    detail.husband_adjusted_wages = wages
    return detail, wages, 50, None


def _focused_case(row):
    detail = StateTaxIncome(husband_bond_interest=_amount(row["taxable_interest"]),
                            husband_roth_conversion=_amount(row["taxable_ira_conversion"]),
                            husband_gross_ss=_amount(row["gross_ss"]))
    ordinary = detail.husband_bond_interest + detail.husband_roth_conversion + detail.husband_gross_ss
    return detail, ordinary, int(row["age"]), None


def _cases():
    cases = []
    for row in _rows("Household_References_R6.csv"):
        cases.append(pytest.param("household", row, id=f"household-{row['state']}-{row['case']}-{row['filing']}"))
    for row in _rows("Wage_References_R6.csv"):
        cases.append(pytest.param("wage", row, id=f"wage-{row['state']}-{row['filing']}"))
    for index, row in enumerate(_rows("Focused_References_R6.csv")):
        cases.append(pytest.param("focused", row, id=f"focused-{row['state']}-{index}"))
    return cases


CASES = _cases()
BUILDERS = {"household": _household_case, "wage": _wage_case, "focused": _focused_case}
EXPECTED_STATE_TAX = {"household": "state_tax", "wage": "state_tax", "focused": "R6_tax"}


def _evaluate(kind, row, *, federal=True, enabled=True):
    detail, ordinary, h_age, w_age = BUILDERS[kind](row)
    gross = detail.husband_gross_ss + detail.wife_gross_ss
    parts = household_year(row["state"], h_age, w_age, federal=federal, enabled=enabled)
    if not parts[1].state_income_required:
        detail = None
    return parts, detail, ordinary, gross, coordinated_tax(parts, ordinary, gross_ss=gross, detail=detail)


def test_frozen_fixtures_match_expected_case_counts():
    counts = {"household": 0, "wage": 0, "focused": 0}

    for case in CASES:
        counts[case.values[0]] += 1

    assert counts == {"household": 159, "wage": 102, "focused": 18}


def test_production_dataset_is_the_frozen_review_dataset_with_only_approved_metadata_changes():
    review = json.loads((R6 / "us_state_tax_R6_review.json").read_text(encoding="utf-8"))
    production = io_utils.load_state_tax_data()
    for field, review_text, production_text in APPROVED_METADATA_CHANGES:
        assert review["metadata"][field] == review_text
        assert production["metadata"][field] == production_text
        review["metadata"][field] = production_text
    assert production == review


@pytest.mark.parametrize("kind,row", CASES)
def test_frozen_case_liabilities_through_the_coordinator(kind, row):
    parts, detail, ordinary, gross, result = _evaluate(kind, row)
    federal_ordinary_tax, federal_dividend_tax, state_tax, total_tax, marginal_rate = result
    assert state_tax == pytest.approx(_amount(row[EXPECTED_STATE_TAX[kind]]), rel=0, abs=LIABILITY_ATOL)
    if kind == "household":
        assert federal_ordinary_tax == pytest.approx(_amount(row["federal_ordinary_tax"]), rel=0, abs=LIABILITY_ATOL)
    if kind == "wage" and row["state"] not in ("AK", "FL", "NH", "NV", "SD", "TN", "TX", "WA", "WY"):
        # In no-tax paths the skipped federal reference is zero.
        assert federal_ordinary_tax == pytest.approx(_amount(row["federal_tax_if_evaluated"]), rel=0, abs=LIABILITY_ATOL)
    # Component order: federal ordinary, federal preferential, state, income tax total (no payroll), marginal rate.
    assert federal_dividend_tax == 0.0
    assert total_tax == federal_ordinary_tax + federal_dividend_tax + state_tax
    assert marginal_rate in (0.0, 0.10, 0.12, 0.22, 0.24, 0.32, 0.35, 0.37)


@pytest.mark.parametrize("kind,row", CASES)
def test_frozen_case_charge_switches_are_independent(kind, row):
    _, _, _, _, both = _evaluate(kind, row)
    _, _, _, _, state_only = _evaluate(kind, row, federal=False)
    _, _, _, _, federal_only = _evaluate(kind, row, enabled=False)
    # With federal off, the state still evaluates its federal measures internally and federal charges stay zero.
    assert state_only == (0.0, 0.0, both[2], both[2], 0.0)
    # With state off, the federal components match the identical inputs and no state tax is charged.
    assert federal_only == (both[0], both[1], 0.0, both[0] + both[1], both[4])


def _breakdown(kind, row):
    parts, detail, ordinary, gross, _ = _evaluate(kind, row)
    year_cache = parts[2]
    breakdown = {}
    taxStateEngine.calculate_state_income_tax_v2(ordinary, 0.0, year_cache, year_cache["state_tax"], gross_social_security=gross,
                                                 tax_exempt_interest=0.0, state_income=detail, breakdown=breakdown)
    return breakdown


def _check(breakdown, row, pairs):
    for column, value in pairs:
        assert value(breakdown) == pytest.approx(_amount(row[column]), rel=0, abs=BALANCE_ATOL), column


def _credits(breakdown):
    return list(breakdown.get("credits", ())) + [0.0, 0.0, 0.0]


@pytest.mark.parametrize("kind,row", [case for case in CASES if case.values[0] == "household"])
def test_frozen_household_intermediate_balances(kind, row):
    breakdown = _breakdown(kind, row)
    if set(breakdown) == {"state_tax"}:
        # No modeled broad individual tax: no state year, zero liability and zero intermediates.
        assert breakdown["state_tax"] == 0.0 == _amount(row["state_tax"]) == _amount(row["state_taxable"])
        return
    pairs = [("federal_taxable_ss", lambda b: b["federal_taxable_ss"]), ("federal_agi", lambda b: b["federal_agi"]),
             ("retirement_removed", lambda b: sum(b["claimed_retirement"])),
             ("adjusted_before_allowances", lambda b: b["state_adjusted_income"]), ("standard", lambda b: b["standard"]),
             ("age_deduction", lambda b: b["age_deduction"]), ("exemptions", lambda b: b["exemptions"]),
             ("federal_deduction", lambda b: b["federal_deduction"]), ("state_taxable", lambda b: b["state_taxable_income"]),
             ("pre_credit_tax", lambda b: b["pre_credit_tax"])]
    # The PA column reconciles to the independent base, which never includes benefits (methodology guide).
    if row["state"] != "PA":
        pairs.append(("ss_removed", lambda b: b["excluded_social_security"]))
    if row["state"] == "OH":
        pairs += [("OH_retirement_income", lambda b: b["retirement_income"]),
                  ("OH_qualifying_A", lambda b: b["qualifying_income"][0]),
                  ("OH_qualifying_B", lambda b: b["qualifying_income"][1]),
                  ("OH_retirement_credit", lambda b: _credits(b)[0]), ("OH_senior_credit", lambda b: _credits(b)[1]),
                  ("remaining_before_joint", lambda b: b["pre_credit_tax"] - _credits(b)[0] - _credits(b)[1]),
                  ("OH_joint_credit", lambda b: _credits(b)[2])]
    else:
        pairs.append(("other_credit", lambda b: sum(b["credits"])))
    _check(breakdown, row, pairs)


@pytest.mark.parametrize("kind,row", [case for case in CASES if case.values[0] == "wage"])
def test_frozen_wage_intermediate_balances(kind, row):
    breakdown = _breakdown(kind, row)
    if set(breakdown) == {"state_tax"}:
        # No modeled broad individual tax: no state year, zero liability and zero intermediates.
        assert breakdown["state_tax"] == 0.0 == _amount(row["state_tax"]) == _amount(row["state_taxable"])
        return
    _check(breakdown, row, [("federal_tax_deducted", lambda b: b["federal_deduction"]), ("standard", lambda b: b["standard"]),
                            ("exemptions", lambda b: b["exemptions"] + b["age_deduction"]),
                            ("state_taxable", lambda b: b["state_taxable_income"]), ("ordinary", lambda b: b["ordinary_tax"]),
                            ("adjustment", lambda b: b["tax_adjustment"] + b["surtax"]), ("credit", lambda b: sum(b["credits"]))])


@pytest.mark.parametrize("kind,row", [case for case in CASES if case.values[0] == "focused"])
def test_frozen_focused_intermediate_balances(kind, row):
    breakdown = _breakdown(kind, row)
    _check(breakdown, row, [("federal_taxable_ss", lambda b: b["federal_taxable_ss"]), ("federal_agi", lambda b: b["federal_agi"]),
                            ("ss_excluded", lambda b: b["excluded_social_security"]),
                            ("retirement_exclusion", lambda b: sum(b["claimed_retirement"])),
                            ("standard_and_age", lambda b: b["standard"] + b["age_deduction"]),
                            ("personal_exemption", lambda b: b["exemptions"]),
                            ("state_taxable", lambda b: b["state_taxable_income"]), ("ordinary_tax", lambda b: b["ordinary_tax"]),
                            ("tax_adjustment", lambda b: b["tax_adjustment"]), ("credit", lambda b: sum(b["credits"]))])


CONTROL_STATES = ("AL", "OR", "MO", "OH", "WI", "CO", "NY", "NJ")


@pytest.mark.parametrize("state", CONTROL_STATES)
def test_controls_with_benefits_dividends_exempt_interest_and_special_income_keep_the_switches_independent(state):
    # Verification controls: 25,000 gross SS, 12,000 qualified dividends, 2,000 exempt interest and 2,500 taxable special
    # income added to a joint retired household with wages, pension and traditional income on both owners.
    ordinary = 20_000.0 + 15_000.0 + 25_000.0 + 2_500.0 + 10_000.0 + 6_000.0
    results = {}
    for dividends in (12_000.0, 0.0):
        for federal in (True, False):
            for enabled in (True, False):
                detail = StateTaxIncome(husband_adjusted_wages=20_000.0, husband_pension=15_000.0, husband_gross_ss=25_000.0,
                                        husband_taxable_special_income=2_500.0, wife_traditional_distributions=10_000.0,
                                        husband_qualified_dividends=dividends, wife_adjusted_wages=6_000.0)
                parts = household_year(state, 70, 66, federal=federal, enabled=enabled)
                if not parts[1].state_income_required:
                    detail = None
                results[dividends, federal, enabled] = coordinated_tax(parts, ordinary, dividends, gross_ss=25_000.0,
                                                                       exempt=2_000.0, detail=detail)
    both = results[12_000.0, True, True]
    assert both[2] > 0.0 and both[0] > 0.0 and both[1] >= 0.0
    assert results[12_000.0, False, True] == (0.0, 0.0, both[2], both[2], 0.0)
    assert results[12_000.0, True, False] == (both[0], both[1], 0.0, both[0] + both[1], both[4])
    assert results[12_000.0, False, False] == (0.0, 0.0, 0.0, 0.0, 0.0)
    # Qualified dividends enter the state base once, as separate preferential income.
    assert results[0.0, True, True][2] < both[2]
