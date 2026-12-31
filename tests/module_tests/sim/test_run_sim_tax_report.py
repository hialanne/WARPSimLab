import csv
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from src.warpsimlab.sim import run_sim_tax_report as mod


def test_lifetime_tax_summary_uses_ratio_of_totals_and_excludes_opening_bill():
    summary = mod._build_lifetime_tax_summary({
        "year": [2025, 2026, 2027], "terminal_year": -1,
        "federal_ordinary_tax": [0, 100, 300], "federal_qualified_dividend_tax": [0, 10, 20],
        "state_income_tax": [0, 20, 30], "payroll_tax": [0, 40, 50],
        "taxes": [0, 170, 400], "gross_household_income": [0, 1000, 3500], "federal_agi": [0, 900, 3100],
        "tax_bracket": [0, .12, .22]})
    assert summary["Lifetime Federal Income Tax"] == 430
    assert summary["Lifetime Total Tax"] == 570
    # Federal income tax only, over federal AGI: state and payroll taxes and gross income are not part of the rate.
    assert summary["Lifetime Effective Federal Income Tax Rate"] == pytest.approx(430 / 4000)
    assert (summary["Lifetime Gross Household Income"], summary["Lifetime Federal AGI"]) == (4500, 4000)
    assert summary["Highest Annual Tax Bill"] == 400
    assert summary["Lowest Annual Tax Bill"] == 170
    assert summary["Highest Federal Marginal Tax Rate"] == .22
    empty = mod._build_lifetime_tax_summary({"year": [], "terminal_year": -1, "taxes": [], "tax_bracket": []})
    # No income means no rate, not a zero rate.
    assert empty.pop("Lifetime Effective Federal Income Tax Rate") is None
    assert set(empty.values()) == {0}


def test_lowest_annual_tax_bill_ignores_the_terminal_snapshot():
    summary = mod._build_lifetime_tax_summary({"year": [2025, 2026, 2027, 2028], "terminal_year": 2028,
                                               "taxes": [0, 170, 400, 0], "tax_bracket": [0, .12, .22, 0]})
    assert (summary["Lowest Annual Tax Bill"], summary["Highest Annual Tax Bill"]) == (170, 400)


def test_rmd_first_positive_year_and_account_balance_summaries():
    results = {"year": [2025, 2026, 2027], "rmd": [0, 100, 300],
               "rmd_husband": [0, 100, 100], "rmd_wife": [0, 0, 200],
               "taxable_rmd_husband": [0, 100, 100], "taxable_rmd_wife": [0, 0, 200],
               "qcd_husband": [0, 0, 0], "qcd_wife": [0, 0, 0],
               "roth_assets": [500, 600, 700], "roth_conversions": [0, 50, 75],
               "hsa_assets": [100, 200, 300], "medicare_cost": [0, 1000, 1200], "irmaa": [0, 200, 300]}
    assert mod._build_rmd_summary(results, False, 73, None) == {"RMD Starting Age": 73, "First RMD Year": 2026,
        "Largest Required RMD": 300, "Lifetime Required RMD": 400, "Lifetime QCD": 0, "Lifetime Taxable RMD": 400}
    # A single-person summary reports only the first person's age, whatever is passed for the inactive spouse.
    single = mod._build_rmd_summary(results, False, 75, 73)
    assert single["RMD Starting Age"] == 75
    assert not any("Wife" in key or "Husband" in key for key in single)
    couple = mod._build_rmd_summary(results, True, 73, 75)
    assert couple["Husband RMD Starting Age"] == 73
    assert couple["Wife RMD Starting Age"] == 75
    assert couple["Husband First RMD Year"] == 2026
    assert couple["Wife First RMD Year"] == 2027
    assert couple["Lifetime Required RMD"] == 400
    # Swapped cohorts stay attached to their owners.
    swapped = mod._build_rmd_summary(results, True, 75, 73)
    assert (swapped["Husband RMD Starting Age"], swapped["Wife RMD Starting Age"]) == (75, 73)
    assert mod._build_rmd_summary({}, False, 73, None)["First RMD Year"] is None
    assert mod._build_roth_summary(results) == {"Starting Roth Balance": 500, "Ending Roth Balance": 700, "Total Roth Conversions": 125, "Total Roth Withdrawals": 0}
    assert mod._build_hsa_summary(results)["Ending HSA Balance"] == 300
    assert mod._build_medicare_summary(results)["Lifetime Medicare and IRMAA Outlays"] == 2700


def test_tax_rows_exclude_opening_and_terminal_year_and_preserve_tax_components():
    keys = ("gross_household_income taxes federal_ordinary_tax federal_qualified_dividend_tax filing_status_single irmaa_lookback_available irmaa_lookback_magi federal_bracket_lower_threshold federal_bracket_upper_threshold magi state_income_tax payroll_tax social_security_payroll_tax medicare_tax additional_medicare_tax tax_bracket taxable_ordinary_income medicare_cost irmaa pre_tax_withdrawals emergency_pre_tax_used roth_conversions roth_withdrawals hsa_qualified_withdrawals hsa_taxable_withdrawals qualified_equity_distributions rmd rmd_husband rmd_wife qcd_husband qcd_wife taxable_rmd_husband taxable_rmd_wife social_security taxable_social_security federal_agi").split()
    results = {key: [0, 0, 0] for key in keys}
    results.update(year=[2025, 2026, 2027], terminal_year=2027, gross_household_income=[0, 50_000, 0],
                   taxes=[0, 150, 0], federal_ordinary_tax=[0, 100, 0],
                   federal_qualified_dividend_tax=[0, 10, 0], filing_status_single=[0, 1, 1],
                   federal_bracket_upper_threshold=[0, -1, -1], social_security=[0, 20_000, 0],
                   taxable_social_security=[0, 9_600, 0], federal_agi=[0, 39_600, 0], magi=[0, 40_000, 0])
    rows = mod._build_yearly_tax_rows(results, SimpleNamespace(age=65), None, SimpleNamespace())
    assert len(rows) == 1
    row = rows[0]
    assert row["Year"] == 2026 and row["Age"] == 66
    assert row["Federal Income Tax"] == 110
    assert row["Gross Household Income"] == 50_000
    assert row["Effective Federal Income Tax Rate"] == pytest.approx(110 / 39_600)
    assert row["Upper Bracket Limit"] is None
    assert row["IRMAA Lookback MAGI"] is None
    assert row["Filing Status"] == "Single"
    assert (row["Gross Social Security"], row["Taxable Social Security"]) == (20_000, 9_600)
    assert (row["Federal AGI"], row["MAGI"]) == (39_600, 40_000)


def test_tax_source_summary_lists_only_the_taxable_part_of_social_security():
    summary = mod._build_tax_source_summary({"social_security": [0, 20_000, 30_000], "taxable_social_security": [0, 9_600, 25_500]})
    # The sources add up to federal AGI, so gross benefits appear only in the yearly tables and CSV.
    assert summary["Taxable Social Security"] == 35_100
    assert "Gross Social Security" not in summary and 50_000 not in summary.values()


def test_yearly_tax_csv_carries_gross_and_taxable_social_security_and_federal_agi(tmp_path):
    from src.warpsimlab.reports import tax_report
    keys = ("gross_household_income taxes federal_ordinary_tax federal_qualified_dividend_tax filing_status_single irmaa_lookback_available irmaa_lookback_magi federal_bracket_lower_threshold federal_bracket_upper_threshold magi state_income_tax payroll_tax social_security_payroll_tax medicare_tax additional_medicare_tax tax_bracket taxable_ordinary_income medicare_cost irmaa pre_tax_withdrawals emergency_pre_tax_used roth_conversions roth_withdrawals hsa_qualified_withdrawals hsa_taxable_withdrawals qualified_equity_distributions rmd rmd_husband rmd_wife qcd_husband qcd_wife taxable_rmd_husband taxable_rmd_wife").split()
    results = {key: [0, 0, 0, 0] for key in keys}
    results.update(year=[2025, 2026, 2027, 2028], terminal_year=-1, social_security=[0, 20_000.0, 30_000.0, 0],
                   taxable_social_security=[0, 9_600.0, 25_500.0, 0], federal_agi=[0, 39_600.0, 75_500.5, 0],
                   magi=[0, 39_600.0, 76_000.5, 0])
    rows = mod._build_yearly_tax_rows(results, SimpleNamespace(age=65), None, SimpleNamespace())
    tax_report._write_yearly_tax_csv(SimpleNamespace(yearly_tax_rows=rows), str(tmp_path), "ss")
    with open(tmp_path / "tax_year_by_year_ss.csv", newline="", encoding="utf-8") as f:
        csv_rows = list(csv.DictReader(f))
    assert len(csv_rows) == 3
    for column in ("Gross Social Security", "Taxable Social Security", "Federal AGI", "MAGI"):
        assert column in csv_rows[0]
    expected = ((20_000.0, 9_600.0, 39_600.0, 39_600.0), (30_000.0, 25_500.0, 75_500.5, 76_000.5))
    for row, (gross_ss, taxable_ss, agi, magi) in zip(csv_rows, expected):
        assert float(row["Gross Social Security"]) == gross_ss and float(row["Taxable Social Security"]) == taxable_ss
        assert float(row["Federal AGI"]) == agi and float(row["MAGI"]) == magi
    # Without federal AGI there is no rate: the CSV cell is empty, not zero.
    assert [row["Effective Federal Income Tax Rate"] for row in csv_rows] == ["0.0", "0.0", ""]


def test_irmaa_rows_milestones_and_reference_tiers():
    core = {key: np.zeros((1, 3)) for key in (
        "husband_alive wife_alive irmaa_lookback_available irmaa_level irmaa_filing_status_single irmaa_lookback_magi irmaa_lower_threshold irmaa_upper_threshold irmaa medicare_cost").split()}
    core.update(year=np.array([[2025, 2026, 2027]]), terminal_year=np.array([-1]))
    core["husband_alive"][:] = 1
    core["irmaa_lookback_available"][0, 2] = 1
    core["irmaa_level"][0, 2] = 1
    core["irmaa"][0, 2] = 1000
    rows = mod._build_irmaa_yearly_rows(core, SimpleNamespace(age=63, medicare_start_age=65), None, SimpleNamespace(irmaa_enabled=True))
    assert [row["IRMAA Tier"] for row in rows] == ["Not on Medicare", "Tier 1"]
    assert rows[1]["MAGI Year"] == 2025
    milestones = mod._build_irmaa_milestones(rows)
    assert milestones["First Medicare Year"]["Year"] == 2027
    assert milestones["First IRMAA Year"]["Annual IRMAA"] == 1000
    assert "Status" in mod._build_irmaa_milestones([])["First Medicare Year"]
    reference = mod._build_irmaa_reference_rows()
    assert len(reference) == 6 and reference[0]["Annual IRMAA / Person"] == 0
    for row in reference:
        assert row["Annual IRMAA / Two People"] == 2 * row["Annual IRMAA / Person"]


# Precedence: Medicare enrollment, then the IRMAA setting, then lookback MAGI availability, then the tier.
@pytest.mark.parametrize("level,medicare_active,lookback_available,irmaa_enabled,expected", [
    (None, False, False, False, "Not on Medicare"), (3, False, True, True, "Not on Medicare"),
    (None, True, False, False, "Not Enabled"), (2, True, True, False, "Not Enabled"),
    (None, True, False, True, "Unavailable"), (None, True, True, True, "Unavailable"), (2, True, False, True, "Unavailable"),
    (0, True, True, True, "No IRMAA"), (1, True, True, True, "Tier 1"), (2, True, True, True, "Tier 2"),
    (3, True, True, True, "Tier 3"), (4, True, True, True, "Tier 4"), (5, True, True, True, "Tier 5"),
])
def test_irmaa_tier_label_distinguishes_disabled_irmaa_from_missing_lookback_magi(level, medicare_active, lookback_available,
                                                                                 irmaa_enabled, expected):
    assert mod._irmaa_tier_label(level, medicare_active, lookback_available, irmaa_enabled) == expected


@pytest.mark.parametrize("irmaa_enabled,expected", [(True, ["Unavailable", "No IRMAA"]), (False, ["Not Enabled", "Not Enabled"])])
def test_irmaa_rows_report_the_setting_from_the_simulation_configuration(irmaa_enabled, expected):
    # Medicare in both years; the first has no lookback MAGI, the second a tier 0 lookback.
    core = {key: np.zeros((1, 3)) for key in (
        "husband_alive wife_alive irmaa_lookback_available irmaa_level irmaa_filing_status_single irmaa_lookback_magi irmaa_lower_threshold irmaa_upper_threshold irmaa medicare_cost").split()}
    core.update(year=np.array([[2026, 2027, 2028]]), terminal_year=np.array([-1]))
    core["husband_alive"][:] = 1
    core["irmaa_level"][0, 1] = -1
    core["irmaa_lookback_available"][0, 2] = 1
    rows = mod._build_irmaa_yearly_rows(core, SimpleNamespace(age=70, medicare_start_age=65), None, SimpleNamespace(irmaa_enabled=irmaa_enabled))
    assert [row["IRMAA Tier"] for row in rows] == expected
    assert rows[0]["IRMAA MAGI Basis"] is None


@pytest.mark.parametrize("fail", [False, True])
def test_pipeline_restores_shortfall_flag(monkeypatch, scenario_builders, fail):
    config = scenario_builders.make_config(calculate_simulated_shortfall_rate=True)
    def pipeline(*args, **kwargs):
        assert args[5] is not config
        assert args[5].calculate_simulated_shortfall_rate is False
        assert config.calculate_simulated_shortfall_rate is True
        assert kwargs == {"force_num_sims": 1}
        if fail:
            raise RuntimeError("pipeline failed")
        summary = {"terminal_year": -1}
        for key in ("year taxes tax_bracket wages employee_401k_contributions hsa_employee_contributions pensions annuities "
                    "social_security special_income").split():
            summary[key] = np.empty(0)
        return {"summary_results": summary, "core": {"year": np.empty((1, 0)), "terminal_year": [-1]}}
    monkeypatch.setattr(mod, "run_pipeline", pipeline)
    args = (None, None, SimpleNamespace(age=60), None, None, config)
    if fail:
        with pytest.raises(RuntimeError, match="pipeline failed"):
            mod.build_tax_report_data_from_pipeline(*args)
    else:
        report = mod.build_tax_report_data_from_pipeline(*args)
        assert report["yearly_tax_rows"] == []
        assert report["report_metadata"]["Projection Period"] == "N/A"
    assert config.calculate_simulated_shortfall_rate is True


def test_runner_passes_report_to_generator(monkeypatch):
    from src.warpsimlab.reports import tax_report
    build, generate = Mock(return_value={"report": True}), Mock(return_value="tax.html")
    monkeypatch.setattr(mod, "build_tax_report_data_from_pipeline", build)
    monkeypatch.setattr(tax_report, "generate_tax_report", generate)
    assert mod.run_sim_tax_report(*range(6)) == "tax.html"
    generate.assert_called_once_with(build.return_value)
