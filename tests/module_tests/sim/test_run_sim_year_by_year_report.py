from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.warpsimlab.reports.year_by_year_report import _calculate_summary_statistics
from src.warpsimlab.sim import run_sim_year_by_year_report as mod
from src.warpsimlab.sim.simulation import run_pipeline
from tests.architectural_helpers import make_execution_case, public_input_tree


def test_year_row_financial_aggregation_and_household_ages():
    results = {key: [value] for key, value in dict(
        year=2025, pre_tax_assets=100, post_tax_assets=200, roth_assets=300,
        hsa_assets=40, real_estate=500, wages=1000, employee_401k_contributions=100,
        hsa_employee_contributions=20, hsa_employer_contributions=10,
        pensions=50, annuities=60, husband_death_event=1, wife_death_event=0,
        filing_status_single=1, rmd=70, reinvested_rmd=10, hsa_qualified_withdrawals=5, cash_flow_shortfall=30,
        withdrawal=0, tax_funding_withdrawal=0, investment_gains=9, fund_expenses=1, portfolio_deposits=130,
        portfolio_withdrawals=105).items()}
    config = SimpleNamespace(second_person_enabled=True, always_use_expense_mode=True, include_realestate=False)
    row = mod._build_year_row(results, 0, SimpleNamespace(age=65), SimpleNamespace(age=60), config)
    assert row["Total Portfolio"] == 640
    assert row["Total Assets"] == 1140
    assert row["Gross Wages"] == 1120  # Employer HSA contribution is not wages.
    assert row["Pensions and Annuities"] == 110
    assert row["Age 1"] == 65 and row["Age 2"] == 60
    assert "Age" not in row
    assert row["Life Event"] == "Your Death"
    assert row["Filing Status"] == "Single"
    assert row["Taxes"] == 0
    assert row["Gross Income"] == 1230  # RMDs and other withdrawals are not income.
    assert row["Net Household Income"] == 1230 - 120 + 70
    assert row["Cash from Portfolio"] == 60 + 5 + 30  # The reinvested part of the RMD funds nothing.


@pytest.mark.parametrize("h,w,label", [(0, 0, ""), (1, 0, "Your Death"), (0, 1, "Spouse's Death"), (1, 1, "Both Died")])
def test_life_event_labels(h, w, label):
    assert mod._build_life_event({"husband_death_event": [h], "wife_death_event": [w]}, 0) == label


@pytest.mark.parametrize("values", [None, [], [None], ["bad"], 3])
def test_missing_or_invalid_series_uses_default(values):
    assert mod._array_value({"taxes": values}, "taxes", 0, default=7) == 7


@pytest.mark.parametrize("years,label", [([], "N/A"), (["bad"], "N/A"), ([2025], "2025-2025"), ([2025, 2026], "2025-2026")])
def test_projection_period(years, label):
    assert mod._build_projection_period_label({"year": years}) == label


@pytest.mark.parametrize("fail", [False, True])
def test_pipeline_temporary_options_restored_on_success_and_failure(monkeypatch, fail):
    case = make_execution_case(include_realestate=False, results_mode="sub_categories", calculate_simulated_shortfall_rate=True,
                               always_use_expense_mode=True, report_options={"custom": True})
    config = case["sim_config"]
    before = public_input_tree(case)
    calls = []

    def pipeline(*args, **kwargs):
        calls.append(args[-1])
        assert args[-1] is not config
        assert public_input_tree(case) == before
        # The report never spends real estate that the plan excludes.
        assert args[-1].include_realestate is False
        assert args[-1].results_mode == "fill"
        assert args[-1].calculate_simulated_shortfall_rate is False
        assert kwargs["force_num_sims"] == 1
        if fail:
            raise RuntimeError("pipeline failed")
        return run_pipeline(*args, **kwargs)

    monkeypatch.setattr(mod, "run_pipeline", pipeline)
    if fail:
        with pytest.raises(RuntimeError, match="pipeline failed"):
            mod.build_year_by_year_report_data_from_pipeline(**case)
    else:
        report = mod.build_year_by_year_report_data_from_pipeline(**case)
        assert [row["Age 1"] for row in report.year_rows] == list(range(68, 77))
        assert report.report_options["_always_use_expense_mode"] is True
        assert report.report_options is not config.report_options
        assert report.report_metadata["Projection Period"] == "2026-2034"
    assert len(calls) == 1
    assert public_input_tree(case) == before


@pytest.mark.parametrize("inflation_mode", ["nominal", "real"])
def test_property_that_cannot_be_spent_still_counts_in_total_assets(inflation_mode):
    """Both homes start at 160,000 and grow by 4%. The final death snapshot, in year 8, adds no growth or inflation."""
    case = make_execution_case(include_realestate=False, always_use_expense_mode=True, inflation_mode=inflation_mode)
    rows = mod.build_year_by_year_report_data_from_pipeline(**case).year_rows
    portfolio = run_pipeline(**case)["summary_results"]["total_assets"]
    for year, row in enumerate(rows):
        home = 160_000 * 1.04 ** min(year, 7)
        if inflation_mode == "real":
            home /= 1.025 ** min(year, 7)
        assert row["Real Estate"] == pytest.approx(home, rel=1e-12), year
        assert row["Total Portfolio"] == pytest.approx(portfolio[year], rel=1e-12), year
        assert row["Total Assets"] == pytest.approx(portfolio[year] + home, rel=1e-12), year


@pytest.mark.parametrize("died, years", [(True, 7), (False, 5)])
def test_years_simulated_exclude_the_opening_balance_and_the_final_death_snapshot(died, years):
    case = make_execution_case(years_to_simulate=8 if died else 5)
    report = mod.build_year_by_year_report_data_from_pipeline(**case)
    assert (report.year_rows[-1]["Life Event"] != "") is died
    assert _calculate_summary_statistics(report)["Years Simulated"] == years


@pytest.mark.parametrize("include_realestate, source", [(False, "Cash from Portfolio"), (True, "Cash from Assets")])
@pytest.mark.parametrize("mode", [
    dict(always_use_expense_mode=True), dict(retirement_withdraw_mode="Percentage + Inflation"), dict(retirement_withdraw_mode="Off"),
    dict(retirement_withdraw_mode="Fixed Dollar Amount", retirement_withdraw_dollars=5_000.0),
    dict(retirement_withdraw_mode="Percentage", retirement_withdraw_pct=60.0)], ids=["expense", "percentage", "off", "excess_rmd", "depleted"])
def test_every_row_explains_net_cash_flow_from_its_displayed_amounts(mode, include_realestate, source):
    case = make_execution_case(include_realestate=include_realestate, **mode)
    if mode.get("retirement_withdraw_mode") == "Fixed Dollar Amount":
        # RMDs above a small schedule are partly returned to savings.
        case["husband"].age, case["husband"].modeled_death_age = 76, 80
        case["husband"].retire_age = 76
        case["wife"].retire_age = 66
    report = mod.build_year_by_year_report_data_from_pipeline(**case)
    seen = set()
    if sum(row["Funding Gap"] for row in report.year_rows) > 1_000:
        seen.add("gap")
    for row in report.year_rows[1:-1]:
        year = row["Year"]
        income = row["Gross Wages"] + row["Social Security"] + row["Pensions and Annuities"] + row["Special Income"]
        assert row["Gross Income"] == pytest.approx(income, abs=1e-6), year
        contributions = row["Employee 401(k) / IRA"] + row["Employee HSA Contribution"]
        assert row["Net Household Income"] == pytest.approx(income - contributions + row["RMDs"] - row["Taxes"], abs=1e-6), year
        costs = row["Roth IRA Contributions"] + row["Workplace Roth Contributions"] + row["Medicare Cost"] + row["IRMAA"]
        other = row["Other " + source]
        if row.get("Scheduled Withdrawal") is None:
            seen.add("expenses")
            net = row["Net Household Income"] - costs - row["Household Expenses"]
            assert row["Net Cash Flow"] == pytest.approx(net, abs=1e-6), year
            assert row["Returned to Savings"] == pytest.approx(net + row["HSA Payments"] + other + row["Funding Gap"], abs=1e-6), year
            assert row[source] == pytest.approx(row["RMDs"] + row["HSA Payments"] + other, abs=1e-6), year
        else:
            seen.add("schedule")
            assert row["Household Expenses"] == 0, year
            net = row["Net Household Income"] - costs + other - row["Returned to Savings"]
            assert row["Net Cash Flow"] == pytest.approx(net, abs=1e-6), year
            if row["Returned to Savings"] > 0:
                seen.add("reinvested")
    expected = {"expenses", "schedule"}
    if mode.get("always_use_expense_mode"):
        expected = {"expenses"}
    elif mode["retirement_withdraw_mode"] == "Fixed Dollar Amount":
        expected = {"schedule", "reinvested"}
    elif mode["retirement_withdraw_mode"] == "Percentage":
        expected = {"expenses", "schedule", "gap"}
    assert expected <= seen


def test_runner_passes_report_to_generator(monkeypatch):
    build, generate = Mock(return_value=object()), Mock(return_value="report.html")
    monkeypatch.setattr(mod, "build_year_by_year_report_data_from_pipeline", build)
    monkeypatch.setattr(mod, "generate_year_by_year_report", generate)
    assert mod.run_sim_year_by_year_report(*range(6)) == "report.html"
    build.assert_called_once_with(*range(6))
    generate.assert_called_once_with(build.return_value)
