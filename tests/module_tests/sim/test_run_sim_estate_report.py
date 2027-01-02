"""Estate Report data: ending balances, end conditions and lifetime totals reconcile with the core results."""

import copy
from dataclasses import replace

import numpy as np
import pytest

from src.warpsimlab.reports import estate_report
from src.warpsimlab.sim import run_sim_estate_report as mod
from src.warpsimlab.sim.simulation import run_pipeline, run_simulation
from src.warpsimlab.utils.longevity import resolve_estate_report_horizon
from tests.architectural_helpers import make_execution_case, user_config_tree

ESTATE_OPTIONS = {"output": {"generate_html": True, "open_report_in_browser": False}}
ACCOUNTS = ("Pre-Tax Assets", "Post-Tax Assets", "Roth Assets", "HSA Assets")


def _with_sexes(case):
    # The GUI always assigns sexes; the Estate Report reports them and actuarial modes require them.
    case["husband"].sex = "male"
    case["wife"].sex = "female"
    return case


def _estate_case(**overrides):
    return _with_sexes(make_execution_case(sim_type="estate_report", report_options=copy.deepcopy(ESTATE_OPTIONS), **overrides))


def _horizon_case(longevity_mode, fixed_years=30, **overrides):
    options = {"simulation_overrides": {"include_realestate": None, "inflation_mode": None, "longevity_mode": longevity_mode, "fixed_years_to_simulate": fixed_years},
               "output": {"generate_html": True, "open_report_in_browser": False}}
    return _with_sexes(make_execution_case(sim_type="estate_report", report_options=options, **overrides))


def _reference_results(case):
    """Summary results from an independent fill-mode, single-path run of the same inputs."""
    config = replace(case["sim_config"], results_mode="fill", calculate_simulated_shortfall_rate=False,
                     overlay_tax_impacts=False, overlay_fund_expense_impacts=False)
    return run_pipeline(**dict(case, sim_config=config), force_num_sims=1)["summary_results"]


def test_lifetime_summary_sums_every_year_and_keeps_qcds_and_irmaa_separate():
    results = {
        "pre_tax_assets": [100.0, 0.0], "post_tax_assets": [20.0, 0.0], "roth_assets": [30.0, 0.0],
        "hsa_assets": [5.0, 0.0], "expenses": [0.0, 400.0, 600.0], "federal_ordinary_tax": [0.0, 70.0, 80.0],
        "federal_qualified_dividend_tax": [0.0, 5.0, 6.0], "state_income_tax": [0.0, 10.0, 11.0],
        "payroll_tax": [0.0, 20.0, 0.0], "taxes": [0.0, 105.0, 97.0], "rmd_husband": [0.0, 50.0, 60.0],
        "rmd_wife": [0.0, 0.0, 40.0], "taxable_rmd_husband": [0.0, 30.0, 60.0], "taxable_rmd_wife": [0.0, 0.0, 40.0],
        "qcd_husband": [0.0, 20.0, 0.0], "qcd_wife": [0.0, 0.0, 0.0], "roth_conversions": [0.0, 15.0, 0.0],
        "roth_withdrawals": [0.0, 0.0, 7.0], "medicare_cost": [0.0, 300.0, 310.0], "irmaa": [0.0, 0.0, 90.0],
    }
    summary = mod._build_lifetime_financial_summary(results, portfolio_value=900.0, real_estate=None)

    # Real estate is excluded from the initial portfolio, matching the ending Portfolio Value.
    assert summary["Portfolio and Spending"] == {"Initial Portfolio Value": 155.0, "Modeled Household Expenses": 1000.0,
                                                 "Ending Portfolio Value": 900.0, "Ending Real Estate": None}
    assert summary["Lifetime Taxes"] == {"Federal Income Tax": 161.0, "State Income Tax": 21.0, "Payroll Tax": 20.0,
                                         "Total Taxes": 202.0}
    # Required RMDs are reported before QCD offsets; QCDs are reported separately.
    assert summary["Retirement Account Activity"] == {"Required Minimum Distributions": 150.0, "Taxable RMDs": 130.0,
                                                      "Roth Conversions": 15.0, "Roth Withdrawals": 7.0,
                                                      "Qualified Charitable Distributions": 20.0}
    assert summary["Medicare Costs"] == {"Medicare Costs excluding IRMAA": 610.0, "IRMAA Surcharges": 90.0,
                                         "Total Medicare Costs": 700.0}


def test_estate_at_final_modeled_death_reconciles_with_terminal_core_balances():
    case = _estate_case()
    reference = _reference_results(case)
    data = mod.build_estate_report_data_from_pipeline(**case)
    end_index = reference["effective_end_index"]
    summary = data["estate_summary"]

    # The execution case's last survivor dies in 2034, inside the 2026-2034 projection.
    assert reference["terminal_year"] == 2034
    assert data["report_metadata"]["End Condition"] == "Final modeled death"
    assert data["report_metadata"]["Projection End Year"] == 2034
    assert data["report_metadata"]["Projection Period"] == "2026 - 2034"
    assert data["report_metadata"]["Report Basis"] == "Raw Dollars (Future Nominal Values)"
    assert data["report_options"] == ESTATE_OPTIONS
    for label, key in zip(ACCOUNTS, ("pre_tax_assets", "post_tax_assets", "roth_assets", "hsa_assets")):
        assert summary[label] == reference[key][end_index], label
    assert summary["Real Estate Included"] is True
    assert summary["Real Estate"] == reference["real_estate"][end_index]
    assert summary["Total Assets"] == reference["total_assets"][end_index]
    assert summary["Portfolio Value"] == pytest.approx(sum(summary[label] for label in ACCOUNTS), abs=1e-6)
    assert summary["Portfolio Value"] + summary["Real Estate"] == pytest.approx(summary["Total Assets"], abs=1e-6)
    assert summary["Total Assets"] > 0.0

    lifetime = data["lifetime_financial_summary"]
    initial = sum(reference[key][0] for key in ("pre_tax_assets", "post_tax_assets", "roth_assets", "hsa_assets"))
    assert lifetime["Portfolio and Spending"]["Initial Portfolio Value"] == pytest.approx(initial, abs=1e-6)
    assert lifetime["Portfolio and Spending"]["Ending Portfolio Value"] == summary["Portfolio Value"]
    assert lifetime["Lifetime Taxes"]["Total Taxes"] == pytest.approx(np.sum(reference["taxes"]), abs=1e-6)
    taxes = lifetime["Lifetime Taxes"]
    assert taxes["Federal Income Tax"] + taxes["State Income Tax"] + taxes["Payroll Tax"] == pytest.approx(taxes["Total Taxes"], abs=1e-6)
    assert lifetime["Retirement Account Activity"]["Roth Conversions"] == pytest.approx(np.sum(reference["roth_conversions"]), abs=1e-6)
    assert lifetime["Retirement Account Activity"]["Roth Conversions"] > 0.0
    assert lifetime["Medicare Costs"]["IRMAA Surcharges"] > 0.0


def test_household_metadata_reports_the_modeled_household():
    metadata = mod.build_estate_report_data_from_pipeline(**_estate_case())["report_metadata"]

    # Without a longevity override the report uses the household's own horizon and death ages.
    assert metadata["Longevity Mode"] == "Use household longevity settings"
    assert metadata["Years to Simulate"] == 8
    assert (metadata["You Starting Age"], metadata["You Sex"], metadata["You Modeled Death Age"]) == (68, "Male", 72)
    assert (metadata["Spouse Starting Age"], metadata["Spouse Sex"], metadata["Spouse Modeled Death Age"]) == (66, "Female", 74)


def test_single_person_metadata_has_no_spouse():
    metadata = mod.build_estate_report_data_from_pipeline(**_estate_case(second_person_enabled=False))["report_metadata"]

    assert metadata["You Sex"] == "Male"
    assert not [key for key in metadata if key.startswith("Spouse")]


def test_projection_ending_before_final_death_is_reported_as_remaining_assets():
    case = _estate_case(years_to_simulate=4)
    reference = _reference_results(case)
    data = mod.build_estate_report_data_from_pipeline(**case)

    assert reference["terminal_year"] == -1
    assert data["report_metadata"]["End Condition"] == "End of projection"
    assert data["report_metadata"]["Projection End Year"] == 2030
    assert data["estate_summary"]["Total Assets"] == reference["total_assets"][4]


def test_excluded_real_estate_is_not_included_and_portfolio_equals_total():
    data = mod.build_estate_report_data_from_pipeline(**_estate_case(include_realestate=False))
    summary = data["estate_summary"]

    assert summary["Real Estate Included"] is False
    assert summary["Real Estate"] is None
    assert data["lifetime_financial_summary"]["Portfolio and Spending"]["Ending Real Estate"] is None
    assert summary["Portfolio Value"] == summary["Total Assets"]
    assert summary["Total Assets"] == pytest.approx(sum(summary[label] for label in ACCOUNTS), abs=1e-6)


def test_real_dollar_basis_deflates_the_estate_below_nominal_values():
    nominal = mod.build_estate_report_data_from_pipeline(**_estate_case())
    real = mod.build_estate_report_data_from_pipeline(**_estate_case(inflation_mode="real"))

    assert real["report_metadata"]["Report Basis"] == "Real Dollars (Inflation Adjusted)"
    # The execution case's 2.5% fixed inflation over eight years must lower every positive ending balance.
    for label in (*ACCOUNTS, "Real Estate", "Total Assets"):
        assert real["estate_summary"][label] < nominal["estate_summary"][label], label


@pytest.mark.parametrize("years,factor", [(8, 1.025 ** 7), (4, 1.025 ** 4)], ids=["final_death", "still_alive"])
@pytest.mark.parametrize("mode", ["nominal", "real"])
def test_composition_converts_both_dollar_bases_without_inflating_the_death_snapshot(mode, years, factor):
    """The last death is in year 8, so that snapshot has seven years of 2.5% inflation."""
    reference = _reference_results(_estate_case(years_to_simulate=years))
    composition = mod.build_estate_report_data_from_pipeline(**_estate_case(years_to_simulate=years, inflation_mode=mode))["estate_composition"]
    keys = ("pre_tax_assets", "post_tax_assets", "roth_assets", "hsa_assets", "real_estate", "total_assets")
    for label, key in zip((*ACCOUNTS, "Real Estate", "Total Assets"), keys):
        nominal = reference[key][years]
        assert nominal > 0.0, label
        assert composition["nominal"][label] == pytest.approx(nominal, rel=1e-12), label
        assert composition["real"][label] == pytest.approx(nominal / factor, rel=1e-12), label


def test_longevity_scenarios_convert_the_death_snapshot_to_nominal_dollars():
    case = _estate_case()
    case["sim_config"].report_options["analysis"] = {"include_longevity_analysis": True}
    scenarios = mod.build_estate_report_data_from_pipeline(**case)["longevity_estate_analysis"]["scenarios"]
    assert scenarios
    for scenario in scenarios:
        years = scenario["end_year"] - 2026
        plan = _estate_case(years_to_simulate=years)
        plan["husband"].modeled_death_age = scenario["you_death_age"]
        plan["wife"].modeled_death_age = scenario["spouse_death_age"]
        reference = _reference_results(plan)
        assert reference["terminal_year"] == scenario["end_year"]
        nominal = reference["total_assets"][years]
        assert nominal > 0.0
        assert scenario["total_nominal"] == pytest.approx(nominal, rel=1e-12)
        assert scenario["total_real"] == pytest.approx(nominal / 1.025 ** (years - 1), rel=1e-12)


def test_estate_report_forces_one_fill_path_without_changing_the_input_config():
    case = _estate_case(results_mode="risk_analysis", risk_analysis_mode="monte_carlo", num_sims=3,
                        overlay_tax_impacts=True, overlay_fund_expense_impacts=True)
    before = user_config_tree(case["sim_config"])
    data = mod.build_estate_report_data_from_pipeline(**case)

    assert user_config_tree(case["sim_config"]) == before
    # A risk-analysis request is still reported from the single deterministic fill path.
    assert data == mod.build_estate_report_data_from_pipeline(**_estate_case()) | {"report_metadata": data["report_metadata"]}


def test_run_simulation_dispatches_estate_report_data_to_the_generator(monkeypatch):
    received = []
    monkeypatch.setattr(estate_report, "generate_estate_report", lambda data: received.append(data) or "result")
    case = _estate_case()

    assert run_simulation(**case) == "result"
    assert len(received) == 1
    assert received[0]["report_metadata"]["Report Type"] == "estate_report"
    assert received[0]["estate_summary"] == mod.build_estate_report_data_from_pipeline(**case)["estate_summary"]


def test_report_overrides_replace_household_real_estate_and_dollar_basis():
    case = _estate_case()
    case["sim_config"].report_options["simulation_overrides"] = {"include_realestate": False, "inflation_mode": "real"}
    before = user_config_tree(case["sim_config"])

    data = mod.build_estate_report_data_from_pipeline(**case)
    expected = mod.build_estate_report_data_from_pipeline(**_estate_case(include_realestate=False, inflation_mode="real"))

    assert data["estate_summary"] == expected["estate_summary"]
    assert data["report_metadata"]["Report Basis"] == "Real Dollars (Inflation Adjusted)"
    # The overrides apply only to the report execution, never to the household configuration.
    assert user_config_tree(case["sim_config"]) == before


def test_actuarial_longevity_modes_never_change_the_input_people():
    case = _horizon_case("longer_life")
    death_ages = (case["husband"].modeled_death_age, case["wife"].modeled_death_age)

    mod.build_estate_report_data_from_pipeline(**case)

    assert (case["husband"].modeled_death_age, case["wife"].modeled_death_age) == death_ages


@pytest.mark.parametrize("fixed_years", [3, 12])
def test_fixed_horizon_sets_the_projection_length(fixed_years):
    data = mod.build_estate_report_data_from_pipeline(**_horizon_case("fixed_years", fixed_years))

    assert data["report_metadata"]["Projection End Year"] == 2026 + fixed_years


def test_longer_life_horizon_reaches_the_final_modeled_death():
    case = _horizon_case("longer_life")
    years, _, _ = resolve_estate_report_horizon(case["husband"], case["wife"], "longer_life", 30, case["sim_config"].years_to_simulate)

    data = mod.build_estate_report_data_from_pipeline(**case)

    assert years > case["sim_config"].years_to_simulate
    assert data["report_metadata"]["End Condition"] == "Final modeled death"
    assert data["report_metadata"]["Projection End Year"] == 2026 + years
