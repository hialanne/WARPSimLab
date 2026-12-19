"""Schema 2 state income taxation (taxStateEngine): selection, yearly preparation and direct mechanisms (C1).

Selection happens once per run from the trusted production dataset. Each tax year is prepared from the scheduled
household row: ages, mortality, death events, filing and the federal senior count, the same row the federal year cache
uses. Every state dollar is scaled once by the federal start-year anchor times path inflation. The worked examples
below are the direct mechanism checks from State_Tax_Methodology_R6.md; the 279 frozen cases run through the
coordinator in tests/deterministic_tests/test_state_tax_r6_references.py.
"""

import json
import math
import os

import pytest

from src.warpsimlab.gui.gui_taxes import TaxesEditFrame
from src.warpsimlab.sim.engines import taxStateEngine
from src.warpsimlab.sim.simulationObject import RunContext, StateTaxDraw, StateTaxIncome
from src.warpsimlab.sim.validation.simulationValidation import US_STATE_CODES
from src.warpsimlab.utils import io_utils
from tests.architectural_helpers import household_schedule_row
from tests.module_tests.sim.engines.tax_test_helpers import household_year, make_config

R6_JURISDICTIONS = set(io_utils.load_state_tax_data()["state_tax_rules"])
NO_TAX = ("AK", "FL", "NH", "NV", "SD", "TN", "TX", "WA", "WY")


def state_liability(state, h_age, w_age=None, *, detail=None, ordinary=None, dividends=0.0, gross_ss=None, exempt=0.0,
                    breakdown=None, **household):
    """Liability for owner detail, deriving gross-inclusive ordinary income and gross benefits from the detail."""
    _, run_context, year_cache = household_year(state, h_age, w_age, **household)
    if detail is None:
        detail = StateTaxIncome()
    if ordinary is None:
        ordinary = 0.0
        for name, value in vars(detail).items():
            if "dividends" not in name:
                ordinary += value
    if gross_ss is None:
        gross_ss = detail.husband_gross_ss + detail.wife_gross_ss
    if not run_context.state_income_required:
        detail = None
    return taxStateEngine.calculate_state_income_tax_v2(ordinary, dividends, year_cache, year_cache["state_tax"],
                                                        gross_social_security=gross_ss, tax_exempt_interest=exempt,
                                                        state_income=detail, breakdown=breakdown)


# -------------------------
# Code sets and run selection
# -------------------------

def test_dataset_gui_and_validation_code_sets_are_the_fifty_states_dc_and_blank():
    assert len(R6_JURISDICTIONS) == 51
    assert {"DC", "NH", "OH", "OK"} <= R6_JURISDICTIONS
    assert set(TaxesEditFrame.US_STATES) == R6_JURISDICTIONS | {""}
    assert len(TaxesEditFrame.US_STATES) == 52
    assert US_STATE_CODES == R6_JURISDICTIONS | {""}


@pytest.mark.parametrize("state", [None, ""])
@pytest.mark.parametrize("enabled", [True, False])
def test_blank_state_has_no_selection_and_zero_tax(state, enabled):
    run_context = RunContext()
    taxStateEngine.prepare_state_tax_run_context(make_config(calculate_state_taxes=enabled, state_of_residence=state), run_context)
    assert (run_context.state_tax_selection, run_context.state_income_required) == (None, False)
    assert state_liability(state, 70, ordinary=100_000.0, enabled=enabled) == 0.0


@pytest.mark.parametrize("state", sorted(R6_JURISDICTIONS))
def test_every_jurisdiction_selects_once_and_disabled_selection_is_none(state):
    run_context = RunContext()
    taxStateEngine.prepare_state_tax_run_context(make_config(calculate_state_taxes=True, state_of_residence=state), run_context)
    selection = run_context.state_tax_selection
    if state in NO_TAX:
        # An explicit no-tax schedule returns no selection.
        assert selection is None
    else:
        assert selection.state == state
        assert selection.rules is io_utils.load_state_tax_data()["state_tax_rules"][state]
        assert run_context.state_income_required == selection.state_income_required
    disabled = RunContext()
    taxStateEngine.prepare_state_tax_run_context(make_config(calculate_state_taxes=False, state_of_residence=state), disabled)
    assert (disabled.state_tax_selection, disabled.state_income_required) == (None, False)
    assert state_liability(state, 70, ordinary=100_000.0, enabled=False) == 0.0


@pytest.mark.parametrize("state,owner,federal_agi,federal_standard,federal_liability", [
    ("CO", True, True, True, False), ("OH", True, True, False, False), ("OK", True, True, False, False),
    ("DC", False, True, True, False), ("NJ", True, False, False, False), ("MO", True, True, True, True),
    ("IN", False, True, False, False),
])
def test_selection_records_the_inputs_each_state_needs(state, owner, federal_agi, federal_standard, federal_liability):
    selection = taxStateEngine.select_state_tax_v2(io_utils.load_state_tax_data(), state)
    assert (selection.state_income_required, selection.federal_agi_required, selection.federal_standard_required,
            selection.federal_liability_required) == (owner, federal_agi, federal_standard, federal_liability)


@pytest.mark.parametrize("state", ["ZZ", "co", "PR"])
def test_an_unsupported_enabled_code_fails_lookup_and_a_disabled_one_is_ignored(state):
    with pytest.raises(KeyError):
        taxStateEngine.prepare_state_tax_run_context(make_config(calculate_state_taxes=True, state_of_residence=state), RunContext())
    run_context = RunContext()
    taxStateEngine.prepare_state_tax_run_context(make_config(calculate_state_taxes=False, state_of_residence=state), run_context)
    assert run_context.state_tax_selection is None


def test_owner_detail_states_reject_a_household_total_without_owner_detail():
    _, _, year_cache = household_year("CO", 70)
    with pytest.raises(ValueError, match="CO requires owner income detail"):
        taxStateEngine.calculate_state_income_tax_v2(50_000.0, 0.0, year_cache, year_cache["state_tax"],
                                                     gross_social_security=0.0, tax_exempt_interest=0.0)


def test_no_state_year_returns_zero_and_clears_a_stale_breakdown():
    breakdown = {"stale": 1.0}
    assert taxStateEngine.calculate_state_income_tax_v2(90_000.0, 1_000.0, {}, None, gross_social_security=0.0,
                                                        tax_exempt_interest=0.0, breakdown=breakdown) == 0.0
    assert breakdown == {"state_tax": 0.0}


# -------------------------
# Trusted reader purposes
# -------------------------

def _dataset_text(**metadata):
    dataset = json.loads(json.dumps(io_utils.load_state_tax_data()))
    dataset["metadata"].update(metadata)
    return json.dumps(dataset)


@pytest.mark.parametrize("purpose,fixtures_only,accepted", [
    ("production", False, {"production", "fixture"}), ("production", True, {"fixture"}),
    ("review_only", False, {"review", "fixture"}), ("fixture", False, {"fixture"}),
])
def test_reader_separates_production_review_and_fixture_purposes(purpose, fixtures_only, accepted):
    text = _dataset_text(purpose=purpose, fixtures_only=fixtures_only)
    for mode in ("production", "review", "fixture"):
        if mode in accepted:
            assert io_utils.read_state_tax_v2(text, mode=mode)["metadata"]["purpose"] == purpose
        else:
            with pytest.raises(ValueError):
                io_utils.read_state_tax_v2(text, mode=mode)


@pytest.mark.parametrize("metadata", [dict(schema_version=1), dict(tax_year=2026), dict(schema_version=3, tax_year=2027)])
def test_reader_rejects_other_schemas_and_base_years_in_every_mode(metadata):
    text = _dataset_text(**metadata)
    for mode in ("production", "review", "fixture"):
        with pytest.raises(ValueError, match="schema 2"):
            io_utils.read_state_tax_v2(text, mode=mode)


def test_reader_rejects_an_unknown_mode_and_the_production_loader_is_cached():
    with pytest.raises(ValueError, match="Unknown"):
        io_utils.read_state_tax_v2(_dataset_text(), mode="draft")
    assert io_utils.load_state_tax_data() is io_utils.load_state_tax_data()
    assert io_utils.load_state_tax_data()["metadata"]["purpose"] == "production"


def test_research_files_stay_outside_the_runtime_data():
    names = sorted(os.listdir(os.path.dirname(io_utils.get_data_file_path("us_state_tax.json"))))
    assert names == ["financialMarketHistory.json", "us_asset_returns.json", "us_federal_tax.json", "us_inflation.json",
                     "us_medicare.json", "us_state_tax.json"]


# -------------------------
# Yearly preparation from the household schedule
# -------------------------

def _state_year(state, row, *, start_year=2027, year=0, anchor=1.0, path_factor=1.0):
    selection = taxStateEngine.select_state_tax_v2(io_utils.load_state_tax_data(), state)
    return taxStateEngine.prepare_state_tax_year_v2(selection, row, start_year + year, anchor, path_factor)


@pytest.mark.parametrize("deceased", ["husband", "wife"])
def test_the_death_year_files_jointly_with_both_filers_and_later_years_file_single_for_the_survivor(deceased):
    husband_alive = deceased != "husband"
    both = _state_year("CO", household_schedule_row(70, 68, single=False))
    assert (both.filing, both.filers, both.alive) == ("Other", (True, True), (True, True))
    death_year = household_schedule_row(71, 69, single=False, husband_alive=husband_alive, wife_alive=not husband_alive,
                                        husband_death_event=not husband_alive, wife_death_event=husband_alive)
    final_joint = _state_year("CO", death_year)
    assert (final_joint.filing, final_joint.filers) == ("Other", (True, True))
    assert final_joint.alive == (husband_alive, not husband_alive)
    later = _state_year("CO", household_schedule_row(72, 70, single=True, husband_alive=husband_alive, wife_alive=not husband_alive))
    assert (later.filing, later.filers, later.alive) == ("Single", (husband_alive, not husband_alive), (husband_alive, not husband_alive))
    # Joint rules apply only in the final joint year; the survivor's later year uses the Single map.
    assert final_joint.rules["social_security"]["test"]["limit"] == 95_000
    assert later.rules["social_security"]["test"]["limit"] == 75_000


def test_a_household_with_no_living_member_has_no_state_year():
    assert _state_year("CO", household_schedule_row(80, 78, single=True, husband_alive=False, wife_alive=False)) is None


@pytest.mark.parametrize("anchor,path_factor", [(0.0, 1.0), (1.0, 0.0), (-1.0, 1.0), (1.0, math.nan), (math.inf, 1.0)])
def test_state_preparation_rejects_nonpositive_or_nonfinite_factors(anchor, path_factor):
    with pytest.raises(ValueError, match="positive finite"):
        _state_year("CO", household_schedule_row(70), anchor=anchor, path_factor=path_factor)


def test_preparation_scales_dollars_once_by_anchor_times_path_and_leaves_ages_and_rates_unscaled():
    prepared = _state_year("CO", household_schedule_row(66, 56, single=False), year=3, anchor=1.1, path_factor=1.2)
    factor = 1.1 * 1.2
    assert (prepared.calendar_year, prepared.factor) == (2030, pytest.approx(factor))
    assert prepared.rules["tax_schedule"]["brackets"][0] == (pytest.approx(25_000 * factor), 0.037)
    exclusion = prepared.rules["retirement_exclusions"][0]
    assert exclusion["age_limits"] == ((55, pytest.approx(20_000 * factor)), (65, pytest.approx(24_000 * factor)))
    # Owner eligibility uses each owner's attained age; the limit is the highest tier reached.
    assert exclusion["eligible"] == (True, True)
    assert exclusion["owner_limits"] == (pytest.approx(24_000 * factor), pytest.approx(20_000 * factor))
    assert prepared.rules["social_security"]["unconditional"] == (True, False)
    raw = io_utils.load_state_tax_data()["state_tax_rules"]["CO"]
    assert raw["tax_schedule"]["brackets"]["Other"][0] == [25000, 0.037]
    assert "eligible" not in raw["retirement_exclusions"][0]


def test_calendar_year_and_path_factor_follow_the_core_year_cache():
    _, _, year_cache = household_year("DC", 60, year=4, start_year=2030, inflation_rate=0.05)
    state_year = year_cache["state_tax"]
    assert state_year.calendar_year == 2034
    assert state_year.factor == pytest.approx(1.05 ** (2030 - 2027) * 1.05 ** 4)
    assert state_year.factor == pytest.approx(year_cache["ordinary_standard_deduction"] / 16_600.0)


# -------------------------
# Direct mechanisms: worked examples from the R6 methodology
# -------------------------

def test_ohio_entry_charge_applies_in_full_just_above_the_inclusive_bound():
    # Single age 50: 2,400 exemption at or below 40,000 adjusted income, no credits. Taxable 26,050 is untaxed.
    assert state_liability("OH", 50, detail=StateTaxIncome(husband_adjusted_wages=28_450.0)) == 0.0
    above = state_liability("OH", 50, detail=StateTaxIncome(husband_adjusted_wages=28_450.01))
    assert above == pytest.approx(332.0 + 0.01 * 0.0275, rel=0, abs=1e-9)


def test_ohio_joint_credit_uses_the_balance_after_the_retirement_and_senior_credits():
    # Methodology worked case OH / order.
    detail = StateTaxIncome(husband_pension=10_000.0, husband_bond_interest=30_000.0, husband_gross_ss=20_000.0,
                            wife_adjusted_wages=10_000.0)
    breakdown = {}
    assert state_liability("OH", 65, 60, detail=detail, breakdown=breakdown) == pytest.approx(529.01875, rel=0, abs=1e-9)
    assert breakdown["federal_agi"] == pytest.approx(67_000.0)
    assert breakdown["state_adjusted_income"] == pytest.approx(50_000.0)
    assert breakdown["state_taxable_income"] == pytest.approx(45_700.0)
    assert breakdown["pre_credit_tax"] == pytest.approx(872.375)
    assert breakdown["credits"] == pytest.approx((200.0, 50.0, 93.35625))


@pytest.mark.parametrize("swap", [False, True])
def test_new_jersey_published_mixed_age_check_retains_ownership_in_both_passes(swap):
    older = dict(pension=6_000.0, adjusted_wages=1_500.0, bond_interest=2_000.0)
    younger = dict(pension=18_000.0, adjusted_wages=500.0, bond_interest=2_000.0)
    owners = (("husband", older), ("wife", younger))
    ages = (63, 58)
    if swap:
        owners = (("husband", younger), ("wife", older))
        ages = (58, 63)
    detail = StateTaxIncome()
    for owner, amounts in owners:
        for field, amount in amounts.items():
            setattr(detail, f"{owner}_{field}", amount)
    breakdown = {}
    tax = state_liability("NJ", *ages, detail=detail, breakdown=breakdown)
    assert breakdown["state_pre_retirement_income"] == pytest.approx(30_000.0)
    assert sum(breakdown["claimed_retirement"]) == pytest.approx(6_000.0 + 3_500.0)
    assert breakdown["state_adjusted_income"] == pytest.approx(20_500.0)
    assert tax == pytest.approx(259.0, rel=0, abs=1e-9)


@pytest.mark.parametrize("younger_wages,second_claim", [(1_499.0, 3_500.0), (1_500.0, 3_500.0), (1_501.0, 0.0)])
def test_new_jersey_second_pass_requires_household_earnings_of_at_most_3000(younger_wages, second_claim):
    detail = StateTaxIncome(husband_pension=6_000.0, husband_adjusted_wages=1_500.0, husband_bond_interest=2_000.0,
                            wife_pension=18_000.0, wife_adjusted_wages=younger_wages, wife_bond_interest=2_000.0)
    breakdown = {}
    state_liability("NJ", 63, 58, detail=detail, breakdown=breakdown)
    assert sum(breakdown["claimed_retirement"]) == pytest.approx(6_000.0 + second_claim)


@pytest.mark.parametrize("wages,adjustment", [(250_000.0, 568.0 + 2_261.0 * 34_600.0 / 50_000.0), (223_400.0, 568.0),
                                              (223_401.0, 929.80522)])
def test_new_york_recapture_cross_checks(wages, adjustment):
    breakdown = {}
    state_liability("NY", 50, detail=StateTaxIncome(husband_adjusted_wages=wages), breakdown=breakdown)
    assert breakdown["tax_adjustment"] == pytest.approx(adjustment, rel=0, abs=1e-6)


@pytest.mark.parametrize("ages,on_older,claim", [((68, 66), True, 24_000.0), ((68, 66), False, 0.0), ((68, 67), True, 48_000.0),
                                                 ((68, 67), False, 48_000.0)])
def test_wisconsin_line_16_pools_the_cap_but_never_transfers_income_between_owners(ages, on_older, claim):
    detail = StateTaxIncome()
    if on_older:
        detail.husband_pension = 48_000.0
    else:
        detail.wife_pension = 48_000.0
    breakdown = {}
    state_liability("WI", *ages, detail=detail, breakdown=breakdown)
    assert breakdown["claims_by_source"]["pension"][0] + breakdown["claims_by_source"]["pension"][1] == pytest.approx(claim)
    assert breakdown["credits_blocked"] is (claim > 0.0)


def test_a_trial_draw_is_classified_with_its_owner_without_changing_the_owner_detail():
    detail = StateTaxIncome(husband_pension=10_000.0, wife_adjusted_wages=10_000.0)
    snapshot = StateTaxIncome(**vars(detail))
    _, _, year_cache = household_year("OH", 66, 60)
    trial = StateTaxDraw(husband_traditional=1_000.0)
    breakdown = {}
    taxStateEngine.calculate_state_income_tax_v2(21_000.0, 0.0, year_cache, year_cache["state_tax"], gross_social_security=0.0,
                                                 tax_exempt_interest=0.0, state_income=detail, trial_draw=trial,
                                                 breakdown=breakdown)
    assert breakdown["retirement_income"] == pytest.approx(11_000.0)
    assert breakdown["qualifying_income"] == pytest.approx((11_000.0, 10_000.0))
    assert detail == snapshot
