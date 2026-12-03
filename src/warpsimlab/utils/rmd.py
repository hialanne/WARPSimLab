# rmd.py

from .constants import UNIFORM_LIFETIME_TABLE


def determine_rmd_start_age(start_year, initial_age):
    """Determine modeled RMD starting age from estimated birth year."""
    estimated_birth_year = start_year - initial_age

    if estimated_birth_year < 1960:
        return 73

    return 75


def calculate_rmd(balance, age, rmd_start_age):
    """Return RMD using the applicable starting age and uniform lifetime table."""
    if age < rmd_start_age:
        return 0.0

    divisor = UNIFORM_LIFETIME_TABLE.get(age, 2.0)
    return balance / divisor