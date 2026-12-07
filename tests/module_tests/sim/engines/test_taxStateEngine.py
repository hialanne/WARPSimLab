"""State income taxation, state run preparation and state bracket selection (taxStateEngine).

State brackets are not anchored to the federal tax base year: they are inflated by modeled simulation inflation only, from
the bundled values in the first simulated year. Year caches are prepared by the taxEngine coordinator, as in the core.
"""

import pytest

from src.warpsimlab.sim.engines import taxStateEngine
from src.warpsimlab.sim.simulationObject import PathContext, RunContext
from src.warpsimlab.utils import io_utils
from tests.module_tests.sim.engines.tax_test_helpers import init_year, make_config


def state_tax(income, cfg, year=0):
    run_context = RunContext()
    year_cache = init_year(cfg, year, path_context=PathContext(), run_context=run_context)
    return taxStateEngine.calculate_state_income_tax(income, year_cache, run_context)


# -------------------------
# Run preparation
# -------------------------

@pytest.mark.parametrize("state,enabled,tax_type,rate", [
    (None, False, "none", 0.0),
    ("", False, "none", 0.0),
    # An unrecognized state is treated as having no income tax.
    ("ZZ", False, "none", 0.0),
    ("AK", False, "none", 0.0),
    ("CO", True, "flat", 0.044),
    ("AL", True, "progressive", 0.0),
])
def test_prepare_state_tax_run_context_classifies_the_state_of_residence(state, enabled, tax_type, rate):
    run_context = RunContext()
    taxStateEngine.prepare_state_tax_run_context(make_config(state_of_residence=state), run_context)
    assert (run_context.state_tax_enabled, run_context.state_tax_type, run_context.state_tax_rate) == (enabled, tax_type, rate)


def test_state_bracket_selection_returns_bundled_brackets_by_filing_key_only_for_progressive_states():
    rules = io_utils.load_state_tax_data()["state_tax_rules"]
    for state in ("AL", "CO", "AK", None):
        cfg = make_config(state_of_residence=state)
        run_context = RunContext()
        taxStateEngine.prepare_state_tax_run_context(cfg, run_context)
        for filing_key in ("Single", "Other"):
            brackets = taxStateEngine.get_state_tax_brackets(cfg, filing_key, run_context)
            if state == "AL":
                assert brackets is rules["AL"]["brackets"][filing_key]
            else:
                assert brackets is None
    assert rules["AL"]["brackets"]["Other"] == [(1000, 0.02), (6000, 0.04), (float("inf"), 0.05)]


def test_state_tax_rules_are_the_cached_bundled_dataset():
    assert taxStateEngine.STATE_TAX_RULES is io_utils.load_state_tax_data()["state_tax_rules"]


# -------------------------
# State income tax
# -------------------------

@pytest.mark.parametrize("state", [None, "AK", "ZZ"])
def test_state_tax_missing_or_none_state_is_zero(state):
    assert state_tax(100000.0, make_config(calculate_state_taxes=True, state_of_residence=state)) == pytest.approx(0.0)


def test_state_tax_flat_state_colorado():
    assert state_tax(100000.0, make_config(calculate_state_taxes=True, state_of_residence="CO")) == pytest.approx(100000.0 * 0.044)


def test_flat_state_tax_is_not_inflation_adjusted():
    cfg = make_config(calculate_state_taxes=True, state_of_residence="CO", inflation_rate=0.10)
    assert state_tax(100000.0, cfg, year=3) == pytest.approx(100000.0 * 0.044)


def test_state_tax_progressive_alabama_single_year0():
    cfg = make_config(calculate_state_taxes=True, state_of_residence="AL", tax_filing_status="Single")
    expected = 500.0 * 0.02 + (3000.0 - 500.0) * 0.04 + (10000.0 - 3000.0) * 0.05
    assert state_tax(10000.0, cfg) == pytest.approx(expected)


@pytest.mark.parametrize("income,expected", [
    (0.0, 0.0),
    (1000.0, 1000.0 * 0.02),
    (3000.0, 1000.0 * 0.02 + 2000.0 * 0.04),
    (6000.0, 1000.0 * 0.02 + 5000.0 * 0.04),
    (50000.0, 1000.0 * 0.02 + 5000.0 * 0.04 + 44000.0 * 0.05),
])
def test_state_tax_progressive_alabama_joint_uses_joint_brackets(income, expected):
    cfg = make_config(calculate_state_taxes=True, state_of_residence="AL", tax_filing_status="Married Filing Jointly")
    assert state_tax(income, cfg) == pytest.approx(expected, rel=0, abs=1e-9)


def test_state_tax_progressive_inflates_brackets():
    cfg = make_config(calculate_state_taxes=True, state_of_residence="AL", tax_filing_status="Single", inflation_rate=0.1)
    upper1 = 500.0 * 1.10
    upper2 = 3000.0 * 1.10
    expected = upper1 * 0.02 + (upper2 - upper1) * 0.04 + (10000.0 - upper2) * 0.05
    assert state_tax(10000.0, cfg, year=1) == pytest.approx(expected)


def test_state_brackets_are_not_anchored_to_the_federal_tax_base_year():
    # A 2030 start at 10% back-projects nothing for states: year 0 uses the bundled brackets unchanged.
    cfg = make_config(calculate_state_taxes=True, state_of_residence="AL", start_year=2030, inflation_rate=0.10)
    expected = 500.0 * 0.02 + (3000.0 - 500.0) * 0.04 + (10000.0 - 3000.0) * 0.05
    assert state_tax(10000.0, cfg) == pytest.approx(expected)
