# test_rmd.py

import pytest

from src.warpsimlab.utils import rmd as rmd_module
from src.warpsimlab.utils.rmd import (
    calculate_rmd,
    determine_rmd_start_age,
)

# IRS Uniform Lifetime Table divisors (2022 and later), stated independently of the production table.
IRS_UNIFORM_LIFETIME_DIVISORS = {73: 26.5, 74: 25.5, 75: 24.6, 76: 23.7, 77: 22.9, 78: 22.0, 79: 21.1, 80: 20.2,
                                 85: 16.0, 90: 12.2, 95: 8.9, 100: 6.4, 110: 3.5, 120: 2.0}


@pytest.mark.parametrize(
    "start_year, initial_age, expected_start_age",
    [
        (2026, 68, 73),
        (2026, 67, 73),
        (2026, 66, 75),
        (2026, 65, 75),
        (2030, 71, 73),
        (2030, 70, 75),
        (2020, 61, 73),
        (2020, 60, 75),
    ],
)
def test_determine_rmd_start_age(
    start_year, initial_age, expected_start_age
):
    assert determine_rmd_start_age(
        start_year, initial_age
    ) == expected_start_age


@pytest.mark.parametrize("rmd_start_age", [73, 75])
def test_rmd_before_start_age_is_zero(rmd_start_age):
    result = calculate_rmd(
        100000, rmd_start_age - 1, rmd_start_age
    )

    assert result == 0.0


@pytest.mark.parametrize(
    "age, rmd_start_age, divisor",
    [
        (73, 73, 26.5),
        (74, 73, 25.5),
        (75, 73, 24.6),
        (75, 75, 24.6),
        (76, 75, 23.7),
    ],
)
def test_rmd_at_valid_age(age, rmd_start_age, divisor):
    result = calculate_rmd(100000, age, rmd_start_age)

    assert result == pytest.approx(100000 / divisor)


@pytest.mark.parametrize("rmd_start_age", [73, 75])
def test_rmd_age_above_table_uses_fallback(rmd_start_age):
    result = calculate_rmd(100000, 150, rmd_start_age)

    assert result == 100000 / 2.0


# Approved acceptance cases for a 2026 simulation start. Index 0 is the initial condition, so the first modeled
# year is start_year + 1 even for a person already past the starting age.
ACCEPTANCE_CASES = [
    (68, 1958, 73, 2031),
    (67, 1959, 73, 2032),
    (66, 1960, 75, 2035),
    (65, 1961, 75, 2036),
    (73, 1953, 73, 2027),
]


@pytest.mark.parametrize("initial_age, birth_year, start_age, first_year", ACCEPTANCE_CASES)
def test_acceptance_cases_for_2026_start(initial_age, birth_year, start_age, first_year):
    assert 2026 - initial_age == birth_year
    assert determine_rmd_start_age(2026, initial_age) == start_age
    first_eligible = None
    for year_index in range(1, 20):
        if initial_age + year_index >= start_age:
            first_eligible = 2026 + year_index
            break
    assert first_eligible == first_year


@pytest.mark.parametrize("start_year", [1928, 1980, 1995, 2000, 2026, 2040, 2075])
def test_1959_1960_estimated_birth_year_boundary_for_historical_and_future_start_years(start_year):
    assert determine_rmd_start_age(start_year, start_year - 1959) == 73
    assert determine_rmd_start_age(start_year, start_year - 1960) == 75
    assert determine_rmd_start_age(start_year, start_year - 1900) == 73
    assert determine_rmd_start_age(start_year, start_year - 1990) == 75


@pytest.mark.parametrize("start_year, initial_age", [(2026, 66), (2026, 67), (1995, 40), (2060, 90)])
def test_start_age_is_a_whole_number_cohort_value(start_year, initial_age):
    start_age = determine_rmd_start_age(start_year, initial_age)
    assert type(start_age) is int
    assert start_age in (73, 75)


def test_uniform_lifetime_table_is_the_irs_table():
    for age, divisor in IRS_UNIFORM_LIFETIME_DIVISORS.items():
        assert rmd_module.UNIFORM_LIFETIME_TABLE[age] == divisor
    assert min(rmd_module.UNIFORM_LIFETIME_TABLE) == 73


@pytest.mark.parametrize("age", [73, 74, 75, 76, 80, 90, 100, 120])
@pytest.mark.parametrize("rmd_start_age", [73, 75])
def test_rmd_uses_irs_divisor_for_attained_age_in_both_cohorts(age, rmd_start_age):
    expected = 0.0
    if age >= rmd_start_age:
        expected = 250_000 / IRS_UNIFORM_LIFETIME_DIVISORS[age]
    assert calculate_rmd(250_000, age, rmd_start_age) == pytest.approx(expected, rel=1e-15)


@pytest.mark.parametrize("age", [73, 74])
def test_younger_cohort_has_no_rmd_at_73_or_74(age):
    assert calculate_rmd(1_000_000, age, 75) == 0.0
    assert calculate_rmd(1_000_000, age, 73) > 0.0


def test_calculate_rmd_resolves_the_table_in_the_rmd_module(monkeypatch):
    # Tests replacing the table must patch this module, where the authoritative calculation resolves it.
    monkeypatch.setattr(rmd_module, "UNIFORM_LIFETIME_TABLE", {75: 10.0})
    assert calculate_rmd(100.0, 75, 75) == 10.0
    assert calculate_rmd(100.0, 76, 75) == 50.0
