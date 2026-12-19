"""Integrity of the bundled federal, state and Medicare datasets and their cached runtime loaders.

Bundled data is trusted at runtime, so its structure is validated here rather than in simulation code. Raw files are
read with the json module, independently of the production loaders. Published 2027 values are stated literally from
IRS Rev. Proc. 2026-35, IRS Notice 2026-66, the SSA 2027 fact sheet and the CMS 2027 Part B fact sheet.
"""

import copy
import json
import re
from math import inf
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.warpsimlab.sim.engines import medicareEngine, taxEngine, taxFedEngine, taxStateEngine, withdrawalEngine
from src.warpsimlab.sim.simulation import run_pipeline
from src.warpsimlab.sim.simulationObject import RunContext
from src.warpsimlab.utils import io_utils
from tests.architectural_helpers import make_execution_case


DATA_DIR = Path(io_utils.get_data_file_path("us_federal_tax.json")).parent
ROOT = Path(__file__).resolve().parents[3]
FILING_STATUSES = {"Single", "Other"}
METADATA_KEYS = {"title", "description", "schema_version", "dataset_version", "last_updated", "target_warpsimlab_version",
                 "country", "tax_year", "units", "sources", "provenance", "limitations", "revision_history"}
TAX_DATASETS = ("us_federal_tax.json", "us_state_tax.json", "us_medicare.json")


def _reject_constant(name):
    raise ValueError(f"Non-standard JSON constant: {name}")


def read_raw(filename):
    """Strict independent parse: NaN and Infinity are not valid bundled data."""
    return json.loads((DATA_DIR / filename).read_text(encoding="utf-8"), parse_constant=_reject_constant)


def assert_marginal_brackets(brackets, label):
    """Raw [upper, rate] pairs: increasing finite thresholds, one final unbounded bracket, nondecreasing valid rates."""
    assert len(brackets) >= 2, label
    previous_upper = 0.0
    previous_rate = 0.0
    for index, bracket in enumerate(brackets):
        assert len(bracket) == 2, label
        upper, rate = bracket
        assert isinstance(rate, (int, float)) and 0.0 <= rate < 1.0, f"{label}[{index}] rate {rate}"
        assert rate >= previous_rate, f"{label}[{index}] rate decreases"
        if index == len(brackets) - 1:
            assert upper is None, f"{label}: last bracket must be unbounded"
        else:
            assert isinstance(upper, (int, float)) and upper > previous_upper, f"{label}[{index}] threshold {upper}"
            previous_upper = upper
        previous_rate = rate


# Federal dataset 1.2 (schema 2) added the Social Security benefit taxation section; 1.3 added the additional
# standard deduction for age 65 or older.
@pytest.mark.parametrize("filename,schema_version,dataset_version,tax_year", [
    ("us_federal_tax.json", 2, "1.3", 2027), ("us_medicare.json", 1, "1.1", 2027)])
def test_dataset_metadata_versions_and_base_years(filename, schema_version, dataset_version, tax_year):
    metadata = read_raw(filename)["metadata"]
    assert METADATA_KEYS <= metadata.keys(), sorted(METADATA_KEYS - metadata.keys())
    assert metadata["schema_version"] == schema_version
    assert metadata["dataset_version"] == dataset_version
    assert metadata["tax_year"] == tax_year
    assert metadata["target_warpsimlab_version"] == "4.7.0"
    assert metadata["country"] == "United States"
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", metadata["last_updated"])
    assert metadata["revision_history"][-1]["dataset_version"] == dataset_version
    assert metadata["sources"] and metadata["limitations"]
    for source in metadata["sources"]:
        assert source["description"]


def test_federal_dataset_sections_and_filing_status_keys():
    data = read_raw("us_federal_tax.json")
    assert set(data) == {"metadata", "ordinary_income", "qualified_dividends_ltcg", "social_security_taxation", "payroll", "qcd"}
    assert set(data["ordinary_income"]) == FILING_STATUSES
    assert set(data["qualified_dividends_ltcg"]) == FILING_STATUSES
    assert set(data["payroll"]["additional_medicare_thresholds"]) == FILING_STATUSES
    for status in FILING_STATUSES:
        assert data["ordinary_income"][status]["standard_deduction"] > 0
        assert_marginal_brackets(data["ordinary_income"][status]["brackets"], f"ordinary.{status}")
        assert_marginal_brackets(data["qualified_dividends_ltcg"][status]["brackets"], f"qualified.{status}")
        # calculate_us_federal_qualified_dividend_tax assumes exactly 0%, 15% and 20% bands.
        rates = []
        for upper, rate in data["qualified_dividends_ltcg"][status]["brackets"]:
            rates.append(rate)
        assert rates == [0.0, 0.15, 0.2], status


def test_federal_social_security_taxation_section_has_the_publication_915_parameters():
    # Statutory, fixed nominal amounts (IRC section 86): not inflation indexed and identical across dataset years.
    section = read_raw("us_federal_tax.json")["social_security_taxation"]
    assert set(section) == {"provisional_income_fraction", "lower_inclusion_rate", "upper_inclusion_rate", "thresholds"}
    assert (section["provisional_income_fraction"], section["lower_inclusion_rate"], section["upper_inclusion_rate"]) == (0.5, 0.5, 0.85)
    assert section["thresholds"] == {"Single": {"lower": 25_000, "upper": 34_000}, "Other": {"lower": 32_000, "upper": 44_000}}


def test_federal_dataset_matches_published_2027_values():
    data = read_raw("us_federal_tax.json")
    ordinary = data["ordinary_income"]
    assert ordinary["Single"]["standard_deduction"] == 16_600
    assert ordinary["Other"]["standard_deduction"] == 33_200
    # Additional standard deduction per individual age 65 or older (Rev. Proc. 2026-35 section 3.15).
    assert ordinary["Single"]["additional_standard_deduction_age_65"] == 2_100
    assert ordinary["Other"]["additional_standard_deduction_age_65"] == 1_700
    assert ordinary["Single"]["brackets"] == [[12_800, 0.1], [52_025, 0.12], [109_125, 0.22], [208_325, 0.24],
                                              [264_550, 0.32], [661_375, 0.35], [None, 0.37]]
    assert ordinary["Other"]["brackets"] == [[25_600, 0.1], [104_050, 0.12], [218_250, 0.22], [416_650, 0.24],
                                             [529_100, 0.32], [793_650, 0.35], [None, 0.37]]
    qualified = data["qualified_dividends_ltcg"]
    assert qualified["Single"]["brackets"] == [[51_050, 0.0], [563_200, 0.15], [None, 0.2]]
    assert qualified["Other"]["brackets"] == [[102_100, 0.0], [633_600, 0.15], [None, 0.2]]
    assert data["payroll"]["social_security_wage_base"] == 192_300
    assert data["qcd"]["annual_limit"] == 114_000


def test_payroll_rates_and_unindexed_additional_medicare_thresholds_are_unchanged():
    payroll = read_raw("us_federal_tax.json")["payroll"]
    assert payroll["social_security_employee_rate"] == 0.062
    assert payroll["medicare_employee_rate"] == 0.0145
    assert payroll["additional_medicare_rate"] == 0.009
    assert payroll["additional_medicare_thresholds"] == {"Single": 200_000, "Other": 250_000}


def test_joint_federal_amounts_keep_statutory_relationship_to_single_amounts():
    data = read_raw("us_federal_tax.json")
    single = data["ordinary_income"]["Single"]
    joint = data["ordinary_income"]["Other"]
    assert joint["standard_deduction"] == 2 * single["standard_deduction"]
    # Joint 10% through 32% bracket ceilings are twice the single ceilings; the 35% ceiling is not.
    for index in range(5):
        assert joint["brackets"][index][0] == 2 * single["brackets"][index][0], index
    qualified = data["qualified_dividends_ltcg"]
    assert qualified["Other"]["brackets"][0][0] == 2 * qualified["Single"]["brackets"][0][0]


def test_state_dataset_schema_2_metadata_and_source_registry():
    # C1 promoted the frozen R6 candidate with production purpose; its own metadata replaces the schema 1 keys.
    metadata = read_raw("us_state_tax.json")["metadata"]
    assert (metadata["schema_version"], metadata["dataset_version"], metadata["tax_year"]) == (2, "research-R6", 2027)
    assert metadata["purpose"] == "production" and not metadata.get("fixtures_only")
    assert metadata["filing_status"] == {"Single": "Single", "Other": "Married filing jointly"}
    assert metadata["units"] == {"money": "USD", "rate": "decimal", "age": "years"}
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", metadata["last_updated"])
    for source_id, url in metadata["sources"].items():
        assert url.startswith("https://"), source_id
    for state, rule in read_raw("us_state_tax.json")["state_tax_rules"].items():
        for source_id in rule.get("sources", ()):
            assert source_id in metadata["sources"], (state, source_id)


def _assert_state_schedule(brackets, label):
    """Strictly increasing finite inclusive bounds, then null; decimal rates; optional nonnegative entry charge."""
    assert len(brackets) >= 2, label
    previous_upper = 0.0
    for index, bracket in enumerate(brackets):
        assert len(bracket) in (2, 3), label
        upper, rate = bracket[:2]
        assert isinstance(rate, (int, float)) and 0.0 <= rate < 1.0, f"{label}[{index}] rate {rate}"
        if len(bracket) == 3:
            assert bracket[2] >= 0.0, f"{label}[{index}] entry charge"
        if index == len(brackets) - 1:
            assert upper is None, f"{label}: last bracket must be unbounded"
        else:
            assert isinstance(upper, (int, float)) and upper > previous_upper, f"{label}[{index}] threshold {upper}"
            previous_upper = upper


def test_state_dataset_rule_types_status_and_schedule_structure():
    rules = read_raw("us_state_tax.json")["state_tax_rules"]
    statuses = {}
    for state, rule in rules.items():
        assert re.fullmatch(r"[A-Z]{2}", state), state
        statuses[rule["status"]] = statuses.get(rule["status"], 0) + 1
        schedule = rule["tax_schedule"]
        assert schedule["type"] in {"none", "flat", "progressive"}, state
        if schedule["type"] == "none":
            assert set(rule) <= {"status", "sources", "notes", "tax_schedule"}, state
            continue
        assert rule["income_base"] in {"federal_agi", "independent"}, state
        assert "social_security" in rule, state
        if schedule["type"] == "flat":
            assert set(schedule) == {"type", "rate"} and 0.0 < schedule["rate"] < 1.0, state
        else:
            assert set(schedule) == {"type", "brackets"}, state
            assert set(schedule["brackets"]) == FILING_STATUSES, state
            for status, brackets in schedule["brackets"].items():
                _assert_state_schedule(brackets, f"{state}.{status}")
    # R6 retains 7 verified, 27 provisional and 17 estimated jurisdictions; none is unresolved.
    assert statuses == {"verified": 7, "provisional": 27, "estimated": 17}
    # Ohio and Arkansas charge once on entry above the previous bound.
    entry_charges = set()
    for state, rule in rules.items():
        for brackets in rule["tax_schedule"].get("brackets", {}).values():
            for bracket in brackets:
                if len(bracket) == 3:
                    entry_charges.add(state)
    assert entry_charges == {"AR", "OH"}


def test_state_dataset_covers_every_state_and_district_of_columbia():
    jurisdictions = set("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM "
                        "NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split())
    assert len(jurisdictions) == 51
    assert set(read_raw("us_state_tax.json")["state_tax_rules"]) == jurisdictions


def test_medicare_dataset_dimensions_and_ordering():
    data = read_raw("us_medicare.json")
    assert set(data) == {"metadata", "part_b_standard_monthly", "irmaa_thresholds", "part_b_irmaa_multipliers",
                         "part_d_irmaa_monthly", "irmaa_top_threshold_frozen_through_year"}
    assert set(data["irmaa_thresholds"]) == FILING_STATUSES
    for status, thresholds in data["irmaa_thresholds"].items():
        # Five ordered thresholds define six levels.
        assert len(thresholds) == 5, status
        for index in range(1, 5):
            assert thresholds[index] > thresholds[index - 1] > 0, status
    for key in ("part_b_irmaa_multipliers", "part_d_irmaa_monthly"):
        values = data[key]
        assert len(values) == 6 and values[0] == 0.0, key
        for index in range(1, 6):
            assert values[index] > values[index - 1], key
    assert data["part_b_standard_monthly"] > 0
    assert isinstance(data["irmaa_top_threshold_frozen_through_year"], int)


def test_medicare_dataset_matches_published_2027_values():
    data = read_raw("us_medicare.json")
    assert data["part_b_standard_monthly"] == 209.40
    assert data["irmaa_thresholds"]["Single"] == [112_000, 141_000, 177_000, 212_000, 500_000]
    assert data["irmaa_thresholds"]["Other"] == [224_000, 282_000, 354_000, 424_000, 750_000]
    assert data["part_d_irmaa_monthly"] == [0.0, 15.40, 39.70, 64.00, 88.30, 96.40]
    assert data["part_b_irmaa_multipliers"] == [0.0, 0.4, 1.0, 1.6, 2.2, 2.4]
    assert data["irmaa_top_threshold_frozen_through_year"] == 2027


def test_joint_irmaa_thresholds_are_twice_individual_thresholds_below_the_top_tier():
    thresholds = read_raw("us_medicare.json")["irmaa_thresholds"]
    for index in range(4):
        assert thresholds["Other"][index] == 2 * thresholds["Single"][index], index


# Published CMS 2027 Part B IRMAA surcharges (total premium less the 209.40 standard premium), tiers 1 through 5.
PUBLISHED_2027_PART_B_SURCHARGES = (83.70, 209.40, 335.00, 460.60, 502.40)


def test_modeled_part_b_surcharges_stay_within_documented_tolerance_of_published_amounts():
    data = read_raw("us_medicare.json")
    for level in range(1, 6):
        modeled = data["part_b_standard_monthly"] * data["part_b_irmaa_multipliers"][level]
        # Documented limitation: multipliers differ from rounded published surcharges by at most 0.16 per month.
        assert abs(modeled - PUBLISHED_2027_PART_B_SURCHARGES[level - 1]) <= 0.16 + 1e-9, level


def test_loaders_convert_unbounded_null_thresholds_to_infinity_and_preserve_values():
    raw_federal = read_raw("us_federal_tax.json")
    federal = io_utils.load_federal_tax_data()
    for section in ("ordinary_income", "qualified_dividends_ltcg"):
        for status in FILING_STATUSES:
            expected = []
            for upper, rate in raw_federal[section][status]["brackets"]:
                if upper is None:
                    upper = inf
                expected.append((upper, rate))
            assert federal[section][status]["brackets"] == tuple(expected), (section, status)
    assert federal["payroll"] == raw_federal["payroll"]
    assert federal["qcd"] == raw_federal["qcd"]
    assert federal["metadata"] == raw_federal["metadata"]

    # Schema 2 state data loads unconverted; null bounds become infinity only in yearly preparation.
    assert io_utils.load_state_tax_data() == read_raw("us_state_tax.json")
    for state, rule in read_raw("us_state_tax.json")["state_tax_rules"].items():
        for status, brackets in rule["tax_schedule"].get("brackets", {}).items():
            prepared = io_utils.state_tax_parameters(rule, status, 1.0)
            assert prepared["tax_schedule"]["brackets"][-1][:2] == (inf, brackets[-1][1]), state
            assert len(prepared["tax_schedule"]["brackets"]) == len(brackets), state

    raw_medicare = read_raw("us_medicare.json")
    medicare = io_utils.load_medicare_data()
    assert medicare["irmaa_thresholds"] == {"Single": tuple(raw_medicare["irmaa_thresholds"]["Single"]),
                                            "Other": tuple(raw_medicare["irmaa_thresholds"]["Other"])}
    assert medicare["part_b_irmaa_multipliers"] == tuple(raw_medicare["part_b_irmaa_multipliers"])
    assert medicare["part_d_irmaa_monthly"] == tuple(raw_medicare["part_d_irmaa_monthly"])


def test_loader_conversion_applies_only_to_null_upper_thresholds(monkeypatch):
    synthetic = {
        "us_federal_tax.json": {"metadata": {"tax_year": 2099}, "payroll": {"x": None}, "qcd": {"annual_limit": 1.0},
                                "ordinary_income": {"Single": {"standard_deduction": 5, "brackets": [[10, 0.1], [None, 0.2]]}},
                                "qualified_dividends_ltcg": {"Single": {"brackets": [[7, 0.0], [None, 0.15]]}}},
        "us_medicare.json": {"irmaa_thresholds": {"Single": [1, 2]}, "part_b_irmaa_multipliers": [0, 1],
                             "part_d_irmaa_monthly": [0, 2]},
    }
    monkeypatch.setattr(io_utils, "_load_bundled_json", lambda filename: copy.deepcopy(synthetic[filename]))
    # __wrapped__ bypasses the shared cache, so the engines' cached datasets are untouched.
    federal = io_utils.load_federal_tax_data.__wrapped__()
    assert federal["ordinary_income"]["Single"]["brackets"] == ((10, 0.1), (inf, 0.2))
    assert federal["qualified_dividends_ltcg"]["Single"]["brackets"] == ((7, 0.0), (inf, 0.15))
    assert federal["payroll"] == {"x": None}
    medicare = io_utils.load_medicare_data.__wrapped__()
    assert medicare["irmaa_thresholds"]["Single"] == (1, 2)
    assert medicare["part_b_irmaa_multipliers"] == (0, 1)
    assert medicare["part_d_irmaa_monthly"] == (0, 2)


@pytest.mark.parametrize("loader", [io_utils.load_federal_tax_data, io_utils.load_state_tax_data,
                                    io_utils.load_medicare_data])
def test_cached_loaders_parse_each_file_once_and_reuse_one_dataset(loader):
    first = loader()
    before = loader.cache_info()
    for _ in range(3):
        assert loader() is first
    after = loader.cache_info()
    assert after.misses == before.misses
    assert after.hits == before.hits + 3


def test_engines_share_the_cached_datasets():
    federal = io_utils.load_federal_tax_data()
    # Federal tax and withdrawal engines read one federal dataset, so tax year and QCD limit cannot diverge.
    assert taxFedEngine._federal_tax_data is federal
    assert withdrawalEngine._federal_tax_data is federal
    assert medicareEngine._medicare_data is io_utils.load_medicare_data()
    run_context = RunContext()
    taxStateEngine.prepare_state_tax_run_context(SimpleNamespace(calculate_state_taxes=True, state_of_residence="OH"), run_context)
    assert run_context.state_tax_selection.rules is io_utils.load_state_tax_data()["state_tax_rules"]["OH"]


# Federal and state tax parameters, each owned by exactly one tax module.
FEDERAL_TAX_PARAMETERS = ("_federal_tax_data", "TAX_BASE_YEAR", "SOCIAL_SECURITY_EMPLOYEE_RATE", "SOCIAL_SECURITY_WAGE_BASE",
                          "MEDICARE_EMPLOYEE_RATE", "ADDITIONAL_MEDICARE_RATE", "ADDITIONAL_MEDICARE_SINGLE_THRESHOLD",
                          "ADDITIONAL_MEDICARE_MFJ_THRESHOLD", "FEDERAL_ORDINARY_TAX_TABLES", "FEDERAL_QUALIFIED_DIVIDEND_TAX_TABLES",
                          "FEDERAL_ADDITIONAL_DEDUCTION_AGE_65")


def test_each_tax_parameter_has_a_single_owning_module():
    # A copy held by another tax module could diverge from the owner when parameters are replaced (for example by the
    # legacy reference pin), so the coordinator reads federal and state data only through the owning modules.
    for name in FEDERAL_TAX_PARAMETERS:
        assert hasattr(taxFedEngine, name), name
        assert not hasattr(taxEngine, name), name
        assert not hasattr(taxStateEngine, name), name
    assert not hasattr(taxEngine, "STATE_TAX_RULES")
    assert not hasattr(taxFedEngine, "STATE_TAX_RULES")


def raw_brackets(pairs):
    """Raw [upper, rate] pairs as engine (upper, rate) tuples, with a null upper bound as unbounded."""
    brackets = []
    for upper, rate in pairs:
        if upper is None:
            upper = inf
        brackets.append((upper, rate))
    return brackets


def test_engine_parameters_match_the_raw_datasets():
    federal = read_raw("us_federal_tax.json")
    payroll = federal["payroll"]
    assert taxFedEngine.TAX_BASE_YEAR == withdrawalEngine.QCD_BASE_YEAR == federal["metadata"]["tax_year"] == 2027
    assert taxFedEngine.SOCIAL_SECURITY_WAGE_BASE == payroll["social_security_wage_base"]
    assert taxFedEngine.SOCIAL_SECURITY_EMPLOYEE_RATE == payroll["social_security_employee_rate"]
    assert taxFedEngine.MEDICARE_EMPLOYEE_RATE == payroll["medicare_employee_rate"]
    assert taxFedEngine.ADDITIONAL_MEDICARE_RATE == payroll["additional_medicare_rate"]
    assert taxFedEngine.ADDITIONAL_MEDICARE_SINGLE_THRESHOLD == payroll["additional_medicare_thresholds"]["Single"]
    assert taxFedEngine.ADDITIONAL_MEDICARE_MFJ_THRESHOLD == payroll["additional_medicare_thresholds"]["Other"]
    assert set(taxFedEngine.FEDERAL_ORDINARY_TAX_TABLES) == set(taxFedEngine.FEDERAL_QUALIFIED_DIVIDEND_TAX_TABLES) == FILING_STATUSES
    assert set(taxFedEngine.FEDERAL_ADDITIONAL_DEDUCTION_AGE_65) == FILING_STATUSES
    for status in FILING_STATUSES:
        deduction = federal["ordinary_income"][status]["standard_deduction"]
        assert taxFedEngine.FEDERAL_ORDINARY_TAX_TABLES[status][0] == deduction
        assert taxFedEngine.FEDERAL_ADDITIONAL_DEDUCTION_AGE_65[status] == federal["ordinary_income"][status]["additional_standard_deduction_age_65"]
        # Qualified dividend stacking uses the ordinary standard deduction.
        assert taxFedEngine.FEDERAL_QUALIFIED_DIVIDEND_TAX_TABLES[status][0] == deduction
        assert taxFedEngine.FEDERAL_ORDINARY_TAX_TABLES[status][1][-1] == (inf, 0.37)
        assert list(taxFedEngine.FEDERAL_ORDINARY_TAX_TABLES[status][1]) == raw_brackets(federal["ordinary_income"][status]["brackets"])
        assert list(taxFedEngine.FEDERAL_QUALIFIED_DIVIDEND_TAX_TABLES[status][1]) == raw_brackets(federal["qualified_dividends_ltcg"][status]["brackets"])
    state = read_raw("us_state_tax.json")["state_tax_rules"]
    for code, rules in state.items():
        for status in FILING_STATUSES:
            prepared = io_utils.state_tax_parameters(rules, status, 1.0)["tax_schedule"]
            assert prepared["type"] == rules["tax_schedule"]["type"], code
            if prepared["type"] == "flat":
                assert prepared["rate"] == rules["tax_schedule"]["rate"], code
            if prepared["type"] == "progressive":
                expected = []
                for row in rules["tax_schedule"]["brackets"][status]:
                    upper = row[0]
                    if upper is None:
                        upper = inf
                    expected.append((upper, *row[1:]))
                assert list(prepared["brackets"]) == expected, (code, status)
    assert withdrawalEngine.QCD_ANNUAL_LIMIT == federal["qcd"]["annual_limit"]
    medicare = read_raw("us_medicare.json")
    assert medicareEngine.IRMAA_BASE_YEAR == medicare["metadata"]["tax_year"] == 2027
    assert medicareEngine.PART_B_STANDARD_MONTHLY == medicare["part_b_standard_monthly"]
    assert medicareEngine.IRMAA_TOP_THRESHOLD_FROZEN_THROUGH_YEAR == medicare["irmaa_top_threshold_frozen_through_year"]
    assert list(medicareEngine.IRMAA_THRESHOLDS["Single"]) == medicare["irmaa_thresholds"]["Single"]
    assert list(medicareEngine.IRMAA_THRESHOLDS["Other"]) == medicare["irmaa_thresholds"]["Other"]


def test_simulation_does_not_mutate_the_shared_cached_datasets():
    case = make_execution_case(num_sims=2)
    run_pipeline(**case)
    assert io_utils.load_federal_tax_data() == io_utils.load_federal_tax_data.__wrapped__()
    assert io_utils.load_state_tax_data() == io_utils.load_state_tax_data.__wrapped__()
    assert io_utils.load_medicare_data() == io_utils.load_medicare_data.__wrapped__()


@pytest.mark.parametrize("spec", ["WARPSimLab-Windows.spec", "WARPSimLab-macOS.spec"])
def test_packaging_specs_bundle_every_runtime_data_file(spec):
    # The engines load these datasets at import, so a frozen build missing one cannot start.
    bundled = set(re.findall(r"src/warpsimlab/dataFiles/([\w.]+\.json)", (ROOT / spec).read_text(encoding="utf-8")))
    data_files = set()
    for path in DATA_DIR.glob("*.json"):
        data_files.add(path.name)
    assert set(TAX_DATASETS) <= data_files
    assert bundled == data_files
