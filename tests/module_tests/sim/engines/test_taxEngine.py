"""Tax coordination (taxEngine): combined taxation, run preparation, shared year caching, inflation adjustment,
proportional allocation and the compatibility interface the core calls.

Federal and state calculations are tested in test_taxFedEngine.py and test_taxStateEngine.py. Coordinator tests use
R6 states that need no owner detail: Indiana (flat, fixed exemption), DC (graduated, linked federal deduction) and
Montana (federally taxable benefits stay in the state base).
"""

import types

import numpy as np
import pytest

from src.warpsimlab.sim.engines import taxEngine, taxFedEngine, taxStateEngine
from src.warpsimlab.sim.simulationObject import PathContext, RunContext
from src.warpsimlab.utils import io_utils
from tests.architectural_helpers import household_schedule_row
from tests.module_tests.sim.engines.tax_test_helpers import configured_row, init_year, make_config


# -------------------------
# Proportional allocation
# -------------------------

def test_allocate_tax_proportionally_zero_income_or_zero_tax_returns_zeros():
    assert taxEngine.allocate_tax_proportionally(total_tax=100.0, by_person_income={"husband": 0.0, "wife": 0.0}) == {"husband": 0.0, "wife": 0.0}
    assert taxEngine.allocate_tax_proportionally(total_tax=0.0, by_person_income={"husband": 100.0, "wife": 50.0}) == {"husband": 0.0, "wife": 0.0}


def test_allocate_tax_proportionally_sums_to_total_and_is_proportional():
    out = taxEngine.allocate_tax_proportionally(total_tax=300.0, by_person_income={"husband": 200.0, "wife": 100.0})
    assert out["husband"] == pytest.approx(200.0)
    assert out["wife"] == pytest.approx(100.0)
    assert out["husband"] + out["wife"] == pytest.approx(300.0)


@pytest.mark.parametrize("total_tax,husband_income,wife_income,expected", [
    (300.0, 200.0, 100.0, (200.0, 100.0)),
    (1_000.0, 0.0, 50_000.0, (0.0, 1_000.0)),
    (1_000.0, 0.0, 0.0, (0.0, 0.0)),
    (0.0, 10.0, 10.0, (0.0, 0.0)),
    (-5.0, 10.0, 10.0, (0.0, 0.0)),
])
def test_allocate_tax_proportionally_couple_splits_by_income_share(total_tax, husband_income, wife_income, expected):
    assert taxEngine.allocate_tax_proportionally_couple(total_tax, husband_income, wife_income) == pytest.approx(expected)


# -------------------------
# Combined taxation
# -------------------------

def split(ordinary, qualified, cfg, year=0, gross_ss=0.0, exempt=0.0):
    run_context = RunContext()
    year_cache = init_year(cfg, year, path_context=PathContext(), run_context=run_context)
    return taxEngine.calculate_total_income_tax_split(ordinary_income=ordinary, qualified_equity_distributions=qualified,
                                                      year_cache=year_cache, sim_config=cfg, run_context=run_context,
                                                      gross_social_security=gross_ss, tax_exempt_interest=exempt)


def test_total_income_tax_split_returns_all_zero_when_flags_off():
    cfg = make_config(calculate_income_taxes=False, calculate_state_taxes=False)
    assert split(999999.0, 50000.0, cfg) == (0.0, 0.0, 0.0, 0.0, 0.0)


def test_total_income_tax_split_federal_only():
    cfg = make_config(calculate_income_taxes=True, calculate_state_taxes=False)
    federal_ordinary_tax, federal_qualified_dividend_tax, state_income_tax, total_tax, federal_marginal_rate = split(16600.0 + 12800.0, 0.0, cfg)
    assert federal_ordinary_tax == pytest.approx(12800.0 * 0.10)
    assert federal_qualified_dividend_tax == pytest.approx(0.0)
    assert state_income_tax == pytest.approx(0.0)
    assert total_tax == pytest.approx(12800.0 * 0.10)
    assert federal_marginal_rate == pytest.approx(0.10)


def test_total_income_tax_split_state_only():
    # Indiana: 2.9% of federal AGI less taxable benefits, after the 1,000 Single exemption.
    cfg = make_config(calculate_income_taxes=False, calculate_state_taxes=True, state_of_residence="IN")
    federal_ordinary_tax, federal_qualified_dividend_tax, state_income_tax, total_tax, federal_marginal_rate = split(90000.0, 10000.0, cfg)
    expected_state_tax = (90000.0 + 10000.0 - 1000.0) * 0.029
    assert federal_ordinary_tax == pytest.approx(0.0)
    assert federal_qualified_dividend_tax == pytest.approx(0.0)
    assert state_income_tax == pytest.approx(expected_state_tax)
    assert total_tax == pytest.approx(expected_state_tax)
    assert federal_marginal_rate == pytest.approx(0.0)


def test_total_income_tax_split_combines_federal_ordinary_qualified_and_progressive_state_tax():
    cfg = make_config(calculate_income_taxes=True, calculate_state_taxes=True, state_of_residence="DC")
    federal_ordinary_tax, federal_qualified_dividend_tax, state_income_tax, total_tax, federal_marginal_rate = split(40_000.0, 30_000.0, cfg)
    # Ordinary taxable 23,400 is in the 12% bracket; 27,650 of the dividends fill the 0% band; the rest is taxed at 15%.
    assert federal_ordinary_tax == pytest.approx(12_800.0 * 0.10 + (23_400.0 - 12_800.0) * 0.12)
    assert federal_qualified_dividend_tax == pytest.approx((30_000.0 - 27_650.0) * 0.15)
    # DC taxes federal AGI (ordinary income plus qualified dividends) less the linked federal standard deduction.
    assert state_income_tax == pytest.approx(10_000.0 * 0.04 + 30_000.0 * 0.06 + (70_000.0 - 16_600.0 - 40_000.0) * 0.065)
    assert total_tax == federal_ordinary_tax + federal_qualified_dividend_tax + state_income_tax
    assert federal_marginal_rate == 0.12


def test_total_income_tax_split_treats_rounding_scale_negative_ordinary_income_as_zero():
    cfg = make_config(calculate_income_taxes=True, calculate_state_taxes=True, state_of_residence="IN")
    assert split(-0.5, 0.0, cfg) == (0.0, 0.0, 0.0, 0.0, 0.0)
    assert split(-0.5, 5_000.0, cfg)[2] == pytest.approx((5_000.0 - 1_000.0) * 0.029)


@pytest.mark.parametrize("state", ["IN", "DC"])
@pytest.mark.parametrize("ordinary", [0.0, -0.5, 1_000.0, 40_000.0])
@pytest.mark.parametrize("qualified", [-0.5, -1.0, -1e-9])
def test_total_income_tax_split_treats_rounding_scale_negative_qualified_distributions_as_zero(state, ordinary, qualified):
    # Rounding-scale negative distributions neither reduce taxable income nor produce a negative tax.
    cfg = make_config(calculate_income_taxes=True, calculate_state_taxes=True, state_of_residence=state)
    actual = split(ordinary, qualified, cfg)
    assert actual == split(ordinary, 0.0, cfg)
    for component in actual:
        assert component >= 0.0


@pytest.mark.parametrize("ordinary,qualified", [(-100.0, -50.0), (-1.01, 0.0), (0.0, -1.01)])
def test_total_income_tax_split_materially_negative_inputs_raise_runtime_error(diagnostic_home, ordinary, qualified):
    cfg = make_config(calculate_income_taxes=True, calculate_state_taxes=True, state_of_residence="CO")
    with pytest.raises(RuntimeError, match="negative income inputs"):
        split(ordinary, qualified, cfg)


def test_federal_tax_uses_taxable_social_security_while_the_state_receives_gross_inclusive_income():
    # Single, ordinary income 50,000 including 20,000 of benefits: provisional income 30,000 + 10,000 = 40,000, so
    # taxable SS is 4,500 + 0.85 * 6,000 = 9,600, federal ordinary income 39,600 and taxable income 23,000.
    # Indiana receives the gross-inclusive 50,000 and removes the included benefits once: 2.9% of 29,000.
    cfg = make_config(calculate_income_taxes=True, calculate_state_taxes=True, state_of_residence="IN")
    federal_ordinary_tax, federal_qualified_dividend_tax, state_income_tax, total_tax, federal_marginal_rate = split(50_000.0, 0.0, cfg, gross_ss=20_000.0)
    assert federal_ordinary_tax == pytest.approx(1_280.0 + (23_000.0 - 12_800.0) * 0.12)
    assert federal_qualified_dividend_tax == 0.0
    assert state_income_tax == pytest.approx((50_000.0 - 20_000.0 - 1_000.0) * 0.029)
    assert total_tax == pytest.approx(2_504.0 + 841.0)
    assert federal_marginal_rate == 0.12
    # The state computes its own federal measures: disabling the federal charge leaves the state result unchanged.
    assert split(50_000.0, 0.0, make_config(calculate_income_taxes=False, calculate_state_taxes=True, state_of_residence="IN"),
                 gross_ss=20_000.0)[2] == state_income_tax


@pytest.mark.parametrize("state", ["IN", "DC", "MT"])
def test_state_tax_is_independent_of_the_federal_switch_with_benefits_and_exempt_interest(state):
    cfg = make_config(calculate_income_taxes=True, calculate_state_taxes=True, state_of_residence=state)
    state_only = make_config(calculate_income_taxes=False, calculate_state_taxes=True, state_of_residence=state)
    for ordinary, qualified, gross_ss, exempt in [(40_000.0, 0.0, 20_000.0, 0.0), (60_000.0, 8_000.0, 30_000.0, 4_000.0)]:
        expected = split(ordinary, qualified, cfg, gross_ss=gross_ss, exempt=exempt)[2]
        assert expected > 0.0
        assert split(ordinary, qualified, state_only, gross_ss=gross_ss, exempt=exempt)[2] == expected


@pytest.mark.parametrize("state,exempt_interest_taxed", [("IN", False), ("MT", True)])
def test_exempt_interest_reaches_the_state_only_through_federally_taxable_benefits(state, exempt_interest_taxed):
    # Single, 40,000 including 20,000 of benefits: 4,000 of exempt interest raises taxable SS from 2,500 to 4,500.
    # Indiana removes all included benefits; Montana keeps the federal taxable amount in its base.
    cfg = make_config(calculate_income_taxes=False, calculate_state_taxes=True, state_of_residence=state)
    without = split(40_000.0, 0.0, cfg, gross_ss=20_000.0)[2]
    with_interest = split(40_000.0, 0.0, cfg, gross_ss=20_000.0, exempt=4_000.0)[2]
    if exempt_interest_taxed:
        assert with_interest > without
    else:
        assert with_interest == without


def test_qualified_distributions_stack_on_federal_ordinary_income_after_social_security_substitution():
    # Single, ordinary income 40,000 including 30,000 of benefits, qualified distributions 50,000: provisional income
    # 10,000 + 50,000 + 15,000 = 75,000 taxes the maximum 0.85 * 30,000 = 25,500. Federal ordinary income 35,500
    # leaves taxable ordinary income 18,900 (tax 1,280 + 0.12 * 6,100). The 0% band holds 51,050 - 18,900 = 32,150
    # of the distributions; 17,850 is taxed at 15%. Stacking on the gross 40,000 would have taxed 22,350 at 15%.
    cfg = make_config(calculate_income_taxes=True, calculate_state_taxes=False)
    federal_ordinary_tax, federal_qualified_dividend_tax, state_income_tax, total_tax, federal_marginal_rate = split(40_000.0, 50_000.0, cfg, gross_ss=30_000.0)
    assert federal_ordinary_tax == pytest.approx(2_012.0)
    assert federal_qualified_dividend_tax == pytest.approx(17_850.0 * 0.15)
    assert total_tax == pytest.approx(2_012.0 + 2_677.5)
    assert federal_marginal_rate == 0.12


def test_tax_exempt_interest_raises_federal_tax_only_through_taxable_social_security():
    # Single, ordinary income 40,000 including 20,000 of benefits. Without exempt interest provisional income is
    # 30,000 (taxable SS 2,500, taxable income 5,900); 4,000 of exempt interest raises it to exactly 34,000 (taxable
    # SS 4,500, taxable income 7,900). The interest itself is never taxed, federally or by the state.
    # Indiana removes the included benefits: 2.9% of 40,000 - 20,000 - 1,000 either way.
    cfg = make_config(calculate_income_taxes=True, calculate_state_taxes=True, state_of_residence="IN")
    assert split(40_000.0, 0.0, cfg, gross_ss=20_000.0) == pytest.approx((590.0, 0.0, 551.0, 1_141.0, 0.10))
    assert split(40_000.0, 0.0, cfg, gross_ss=20_000.0, exempt=4_000.0) == pytest.approx((790.0, 0.0, 551.0, 1_341.0, 0.10))
    assert split(40_000.0, 0.0, cfg, exempt=4_000.0) == split(40_000.0, 0.0, cfg)


def test_benefits_below_the_lower_threshold_are_excluded_from_federal_tax():
    # Single, 10,000 of other income and 20,000 of benefits: provisional income 20,000, federal ordinary income
    # 10,000 is below the standard deduction. Taxing the gross 30,000 would have produced 1,352.
    cfg = make_config(calculate_income_taxes=True, calculate_state_taxes=False)
    assert split(30_000.0, 0.0, cfg, gross_ss=20_000.0) == (0.0, 0.0, 0.0, 0.0, 0.0)
    assert split(30_000.0, 0.0, cfg)[0] == pytest.approx(1_352.0)


def test_married_filing_jointly_uses_the_joint_thresholds_in_the_combined_tax():
    # Ordinary income 50,000 including 20,000 of benefits: provisional income 40,000 is in the joint 50% zone, so
    # taxable SS is 4,000 and federal ordinary income 34,000 leaves 800 taxable at 10%.
    cfg = make_config(calculate_income_taxes=True, calculate_state_taxes=False, tax_filing_status="Married Filing Jointly")
    assert split(50_000.0, 0.0, cfg, gross_ss=20_000.0) == pytest.approx((80.0, 0.0, 0.0, 80.0, 0.10))


def test_tax_preparation_entry_points_prepare_an_unprepared_run_context_for_the_tax_split():
    # 4.7.0 performance change: calculate_total_income_tax_split no longer prepares the run context on every call.
    # Run preparation, engine initialization and year-cache preparation each still prepare it, so every core
    # caller (which obtains its year cache through them) receives a prepared context.
    cfg = make_config(calculate_state_taxes=True, state_of_residence="IN")
    prepared = RunContext()
    year_cache = init_year(cfg, 0, run_context=prepared)
    assert prepared.state_tax_selection.state == "IN"
    assert prepared.state_tax_selection.rules["tax_schedule"]["rate"] == 0.029
    fresh = RunContext(constant_inflation_rate=prepared.constant_inflation_rate)
    unprepared_path = types.SimpleNamespace(tax_year_cache=[{}], inflation_factors=[1.0])
    taxEngine.prepare_tax_year_cache(0, cfg, configured_row(cfg), run_context=fresh, path_context=unprepared_path)
    assert fresh.tax_base_year_anchor_factor == prepared.tax_base_year_anchor_factor
    assert fresh.state_tax_selection == prepared.state_tax_selection
    no_ss = dict(gross_social_security=0.0, tax_exempt_interest=0.0)
    result = taxEngine.calculate_total_income_tax_split(50_000.0, 0.0, year_cache, cfg, run_context=fresh, **no_ss)
    assert result == taxEngine.calculate_total_income_tax_split(50_000.0, 0.0, year_cache, cfg, run_context=prepared, **no_ss)
    assert result[2] == pytest.approx((50_000.0 - 1_000.0) * 0.029)


# -------------------------
# Run preparation and federal base-year anchoring
# -------------------------

def test_prepare_tax_run_context_sets_the_federal_anchor_and_state_classification():
    cfg = make_config(start_year=2030, calculate_state_taxes=True, state_of_residence="AL")
    run_context = RunContext(constant_inflation_rate=0.03)
    assert taxEngine.prepare_tax_run_context(cfg, run_context) is run_context
    assert run_context.tax_base_year_anchor_factor == pytest.approx(1.03 ** (2030 - taxFedEngine.TAX_BASE_YEAR))
    assert run_context.state_tax_selection.state == "AL"
    assert run_context.state_tax_selection.rules["tax_schedule"]["type"] == "progressive"
    assert run_context.state_income_required is True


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
    assert year_cache["qd_brackets"][-1] == (float("inf"), 0.20)
    assert year_cache["social_security_wage_base"] == pytest.approx(192_300.0 * factor)


def test_year_cache_scales_federal_and_state_dollars_by_the_same_anchor_times_path_inflation():
    # C1 scales every state dollar once by the federal start-year anchor times path inflation (2030 at 10%, year 2).
    cfg = make_config(start_year=2030, inflation_rate=0.10, calculate_state_taxes=True, state_of_residence="DC")
    year_cache = init_year(cfg, 2)
    assert year_cache["ordinary_standard_deduction"] == pytest.approx(16_600.0 * 1.1 ** 5)
    state_year = year_cache["state_tax"]
    assert (state_year.calendar_year, state_year.factor) == (2032, pytest.approx(1.1 ** 5))
    assert state_year.rules["tax_schedule"]["brackets"][:2] == (pytest.approx((10_000.0 * 1.1 ** 5, 0.04)), pytest.approx((40_000.0 * 1.1 ** 5, 0.06)))
    assert state_year.rules["tax_schedule"]["brackets"][-1] == (float("inf"), 0.1075)
    # Bundled tables are never mutated by inflation adjustment.
    assert io_utils.load_state_tax_data()["state_tax_rules"]["DC"]["tax_schedule"]["brackets"]["Single"][0] == [10000, 0.04]
    assert taxFedEngine.FEDERAL_ORDINARY_TAX_TABLES["Single"][0] == 16_600


@pytest.mark.parametrize("state,enabled", [(None, True), ("", True), ("AK", True), ("NH", True), ("TX", True), ("CO", False)])
def test_year_cache_has_no_state_year_for_blank_no_tax_or_disabled_states(state, enabled):
    year_cache = init_year(make_config(calculate_state_taxes=enabled, state_of_residence=state), 0)
    assert year_cache["state_tax"] is None
    assert year_cache["payroll_tax_result"] is None


# -------------------------
# Shared tax caching and path lifecycle
# -------------------------

def test_constant_inflation_paths_share_one_run_wide_tax_cache():
    cfg = make_config(inflation_rate=0.03)
    run_context = RunContext()
    first, second = PathContext(), PathContext()
    joint = init_year(cfg, 1, path_context=first, run_context=run_context)
    taxEngine.initialize_tax_engine_for_simulation(cfg, run_context=run_context, path_context=second)
    assert second.tax_year_cache is first.tax_year_cache is run_context.constant_tax_year_cache
    assert second.inflation_factors is first.inflation_factors is run_context.constant_tax_inflation_factors
    assert first.inflation_factors == pytest.approx([1.03 ** year for year in range(6)])
    assert taxEngine.prepare_tax_year_cache(1, cfg, configured_row(cfg), run_context=run_context, path_context=second) is joint


def test_year_cache_entries_are_memoized_per_filing_status():
    cfg = make_config(tax_filing_status="Married Filing Jointly")
    run_context, path_context = RunContext(), PathContext()
    joint = init_year(cfg, 1, path_context=path_context, run_context=run_context)
    survivor_row = household_schedule_row(51, 51, single=True, wife_alive=False)
    single = taxEngine.prepare_tax_year_cache(1, cfg, survivor_row, run_context=run_context, path_context=path_context)
    assert path_context.tax_year_cache[1] == {"Other": joint, "Single": single}
    assert (joint["filing_status_single"], single["filing_status_single"]) == (False, True)
    assert taxEngine.prepare_tax_year_cache(1, cfg, configured_row(cfg), run_context=run_context, path_context=path_context) is joint
    assert path_context.tax_year_cache[0] == {}


def historical_case():
    cfg = types.SimpleNamespace(years_to_simulate=2, start_year=2026, tax_filing_status="Single", state_of_residence=None,
                                calculate_state_taxes=False,
                                results_mode="risk_analysis", sim_type="portfolio_sim", risk_analysis_mode="historical_windows")
    run_context = RunContext(constant_inflation_rate=0.02, hist_inflation=np.array([0.10, 0.20, 0.0]),
                             hist_window_start_indices=np.array([0, 1]))
    return cfg, run_context


@pytest.mark.parametrize("window,factors", [(0, (1.0, 1.10, 1.32)), (1, (1.0, 1.20, 1.20))])
def test_federal_parameters_follow_each_historical_window_inflation_path(window, factors):
    # The start-year anchor uses configured constant inflation (2% here, start 2026); later years use the window path.
    cfg, run_context = historical_case()
    path_context = PathContext(active_historical_sim_index=window)
    taxEngine.initialize_tax_engine_for_simulation(cfg, run_context=run_context, path_context=path_context)
    for year in range(3):
        year_cache = taxEngine.prepare_tax_year_cache(year, cfg, configured_row(cfg), run_context=run_context, path_context=path_context)
        factor = factors[year] / 1.02
        assert year_cache["ordinary_standard_deduction"] == pytest.approx(16_600.0 * factor), year
        assert year_cache["ordinary_brackets"][1][0] == pytest.approx(52_025.0 * factor), year
        assert year_cache["social_security_wage_base"] == pytest.approx(192_300.0 * factor), year
    # Historical paths never populate the shared constant-inflation cache.
    assert run_context.constant_tax_year_cache is None


def test_historical_windows_get_independent_tax_caches():
    cfg, run_context = historical_case()
    paths = [PathContext(active_historical_sim_index=0), PathContext(active_historical_sim_index=1)]
    for path_context in paths:
        taxEngine.initialize_tax_engine_for_simulation(cfg, run_context=run_context, path_context=path_context)
    first = taxEngine.prepare_tax_year_cache(1, cfg, configured_row(cfg), run_context=run_context, path_context=paths[0])
    second = taxEngine.prepare_tax_year_cache(1, cfg, configured_row(cfg), run_context=run_context, path_context=paths[1])
    assert paths[0].tax_year_cache is not paths[1].tax_year_cache
    assert first is not second
    assert first["ordinary_standard_deduction"] == pytest.approx(16_600.0 * 1.10 / 1.02)
    assert second["ordinary_standard_deduction"] == pytest.approx(16_600.0 * 1.20 / 1.02)
    # Re-initializing a window rebuilds its cache rather than reusing another window's entries.
    taxEngine.initialize_tax_engine_for_simulation(cfg, run_context=run_context, path_context=paths[0])
    assert paths[0].tax_year_cache[1] == {}
    assert run_context.constant_tax_year_cache is None


# -------------------------
# Compatibility interface used by the core
# -------------------------

@pytest.mark.parametrize("name", ["calculate_employee_payroll_tax_split", "calculate_us_federal_income_tax",
                                  "calculate_us_federal_qualified_dividend_tax", "get_federal_ordinary_bracket_context",
                                  "calculate_federal_ordinary_income"])
def test_tax_engine_reexports_the_federal_engine_functions(name):
    # run_sim_core_expenses and run_sim_core_withdrawals call these through taxEngine.
    assert getattr(taxEngine, name) is getattr(taxFedEngine, name)


@pytest.mark.parametrize("module,name", [(taxEngine, "calculate_state_income_tax"), (taxStateEngine, "calculate_state_income_tax"),
                                         (taxStateEngine, "get_state_tax_brackets"), (taxStateEngine, "STATE_TAX_RULES")])
def test_schema_1_total_only_state_interfaces_are_removed(module, name):
    # C1 removes the total-only wrapper: callers supply the full income composition to the coordinator.
    assert not hasattr(module, name)


@pytest.mark.parametrize("state", [None, "IN", "DC", "MT"])
def test_coordinator_state_component_is_the_schema_2_engine_on_the_full_income_composition(state):
    cfg = make_config(calculate_state_taxes=True, state_of_residence=state)
    run_context = RunContext()
    year_cache = init_year(cfg, 0, run_context=run_context)
    composition = dict(gross_social_security=18_000.0, tax_exempt_interest=2_000.0)
    result = taxEngine.calculate_total_income_tax_split(70_000.0, 6_000.0, year_cache, cfg, run_context, **composition)
    direct = taxStateEngine.calculate_state_income_tax_v2(70_000.0, 6_000.0, year_cache, year_cache["state_tax"], **composition)
    assert result[2] == direct
    assert result[3] == result[0] + result[1] + result[2]
