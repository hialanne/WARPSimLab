"""C1 state tax through complete simulations: annual modes, survivors, reports, closure and market paths.

Every scenario runs at zero returns, so cash reconciles independently of the tax engines:

- expense-mode years: the change in total assets is new income less the expenses paid and the taxes paid;
- withdrawal-mode years: the change in total assets is the scheduled and tax-funding withdrawals.

CF-01 accepts a closure within its symmetric 1 USD tolerance, so those ledgers close within that tolerance, as
test_tax_funding_closure.py documents (suspected issue D2 in the CF-01 report). OH-1 and OH-2 are excluded here and
reproduced separately in test_c1_ohio_funding_defects.py.
"""

from unittest.mock import patch

import numpy as np
import pytest

from src.warpsimlab.dataClasses.dynamicExpenses import DynamicExpenses
from src.warpsimlab.sim.engines import monteCarloEngine, taxEngine, taxFundingEngine
from src.warpsimlab.sim.run_sim_tax_report import build_tax_report_data_from_pipeline
from src.warpsimlab.sim.simulation import run_pipeline
from src.warpsimlab.sim.simulationObject import StateTaxIncome
from tests.architectural_helpers import (
    assert_tree_equal, make_market_period_selection, make_person, make_portfolio, make_simulation,
)
from tests.module_tests.sim.engines.tax_test_helpers import coordinated_tax, household_year
from tests.numerical_reference_scenarios import DATA

TOL = taxFundingEngine.TAX_FUNDING_TOLERANCE
MODES = ("expenses", "withdrawals", "transition")
DEATHS = (None, "husband", "wife")


def household(state, mode, death=None, **overrides):
    """Couple aged 66 and 64 with wages, a pension, Social Security, traditional, Roth, HSA and taxable savings."""
    settings = dict(years_to_simulate=6, calculate_income_taxes=True, calculate_payroll_taxes=True,
                    calculate_state_taxes=True, state_of_residence=state, second_person_enabled=True,
                    include_rmd=True, always_use_expense_mode=mode == "expenses",
                    retirement_withdraw_mode="Fixed Dollar Amount", retirement_withdraw_dollars=60_000.0)
    settings.update(overrides.pop("settings", {}))
    retire = {"expenses": (66, 64), "withdrawals": (66, 64), "transition": (68, 67)}[mode]
    husband = dict(age=66, retire_age=retire[0], income=50_000.0, pension=20_000.0, pension_age=65, ss=24_000.0,
                   ss_age=67)
    wife = dict(age=64, retire_age=retire[1], income=30_000.0)
    if death == "husband":
        husband["modeled_death_age"] = 68
    if death == "wife":
        wife["modeled_death_age"] = 66
    spending = DynamicExpenses()
    spending.add_expense(start_year=2027, cost=95_000.0)
    case = dict(husband_portfolio=make_portfolio(equity_pre=250_000.0, cash_post=30_000.0, hsa_cash=15_000.0),
                wife_portfolio=make_portfolio(equity_pre=120_000.0, cash_roth=20_000.0, hsa_cash=10_000.0),
                husband=make_person(**husband), wife=make_person(**wife), expenses=spending,
                sim_config=make_simulation(**settings))
    case.update(overrides)
    return case


def run_core(case, **options):
    return run_pipeline(case["husband_portfolio"], case["wife_portfolio"], case["husband"], case["wife"],
                        case["expenses"], case["sim_config"], **options)["core"]


def assert_tax_components(core):
    components = (core["federal_ordinary_tax"] + core["federal_qualified_dividend_tax"] + core["state_income_tax"]
                  + core["payroll_tax"])
    np.testing.assert_allclose(core["taxes"], components, rtol=0, atol=1e-9)


def assert_zero_return_ledger(core):
    breakdown = core["breakdown_by_class"]
    new_income = (breakdown["work"] + breakdown["ss"] + breakdown["pension"] + breakdown["annuity"]
                  + breakdown["special_income"])
    paid_tax = core["taxes"] - core["final_tax_delta_uncovered"]
    spent = core["expense_amt"] - core["uncovered_expense"]
    for path in range(core["total_assets"].shape[0]):
        for year in range(1, core["total_assets"].shape[1]):
            change = core["total_assets"][path, year] - core["total_assets"][path, year - 1]
            if core["expense_amt"][path, year] > 0.0:
                expected = (new_income[path, year] - spent[path, year] - paid_tax[path, year]
                            - core["medicare_cost"][path, year])
            else:
                expected = -(breakdown["withdrawal"][path, year] + breakdown["tax_funding_withdrawal"][path, year])
            assert abs(change - expected) <= TOL, (path, year, change, expected)


def assert_gap_only_when_exhausted(core):
    liquid = core["post_tax_assets"] + core["pre_tax_assets"] + core["roth_assets"] + core["hsa_assets"]
    gap = core["funding_gap"] > 0.0
    assert np.all(liquid[gap] <= 1e-6)


@pytest.mark.parametrize("death", DEATHS, ids=["both", "husband_dies", "wife_dies"])
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("state", ["WI", "CO", "NY", "DC"])
def test_annual_modes_reconcile_taxes_cash_filing_and_reports(state, mode, death):
    case = household(state, mode, death)
    core = run_core(case, force_num_sims=1)
    assert_tax_components(core)
    assert_zero_return_ledger(core)
    assert_gap_only_when_exhausted(core)
    assert np.any(core["state_income_tax"][0, 1:] > 0.0)
    filing = core["filing_status_single"][0].tolist()
    if death is None:
        assert filing == [False] * 7
    else:
        # Death at modeled age 68 (husband) or 66 (wife) falls in 2028: the death year still files jointly with the
        # deceased as a filer, and later years file Single.
        assert filing == [False, False, False, True, True, True, True]
        alive = core[death + "_alive"][0].astype(bool).tolist()
        assert alive == [True, True, False, False, False, False, False]
        assert core[death + "_death_event"][0].astype(bool).tolist() == [False, False, True, False, False, False, False]
    # Expense mode in every year, in no year, or through retirement in the transition.
    expense_years = (core["expense_amt"][0, 1:] > 0.0).tolist()
    expected_years = {"expenses": [True] * 6, "withdrawals": [False] * 6}.get(mode)
    if expected_years is None:
        assert expense_years[0] and not expense_years[-1]
    else:
        assert expense_years == expected_years
    # The tax report rebuilds the same deterministic run: annual rows and lifetime totals match the posted taxes.
    report = build_tax_report_data_from_pipeline(case["husband_portfolio"], case["wife_portfolio"], case["husband"],
                                                 case["wife"], case["expenses"], case["sim_config"])
    rows = report["yearly_tax_rows"]
    assert [row["Year"] for row in rows] == core["year"][0, 1:].astype(int).tolist()
    for index, row in enumerate(rows, start=1):
        assert row["State Income Tax"] == core["state_income_tax"][0, index]
        assert row["Total Taxes"] == core["taxes"][0, index]
        assert row["Filing Status"] == ("Single" if filing[index] else "Married Filing Jointly")
    lifetime = report["lifetime_tax_summary"]
    assert lifetime["Lifetime State Income Tax"] == pytest.approx(core["state_income_tax"][0].sum(), rel=0, abs=1e-7)
    assert lifetime["Lifetime Total Tax"] == pytest.approx(core["taxes"][0].sum(), rel=0, abs=1e-7)
    state_rows = 0.0
    for row in rows:
        state_rows += row["State Income Tax"]
    assert lifetime["Lifetime State Income Tax"] == pytest.approx(state_rows, rel=0, abs=1e-7)


@pytest.mark.parametrize("calculate_income_taxes", [True, False], ids=["federal", "federal_off"])
@pytest.mark.parametrize("calculate_state_taxes", [True, False], ids=["state", "state_off"])
def test_federal_and_state_switches_are_independent_in_the_complete_core(calculate_income_taxes,
                                                                       calculate_state_taxes):
    settings = dict(calculate_income_taxes=calculate_income_taxes, calculate_state_taxes=calculate_state_taxes)
    core = run_core(household("OH", "transition", settings=settings), force_num_sims=1)
    assert_tax_components(core)
    assert_zero_return_ledger(core)
    assert np.any(core["payroll_tax"][0, 1:] > 0.0)
    assert bool(np.any(core["state_income_tax"][0, 1:] > 0.0)) == calculate_state_taxes
    federal = core["federal_ordinary_tax"] + core["federal_qualified_dividend_tax"]
    assert bool(np.any(federal[0, 1:] > 0.0)) == calculate_income_taxes


class PostingRecorder:
    """Record, per simulated year, every coordinator call, the core's closure results and an independent fresh
    liability for each posted closure draw."""

    def __init__(self, monkeypatch):
        self.years = []
        self.solves = []
        self.postings = []
        solve_inputs = []
        prepare = taxEngine.prepare_tax_year_cache
        coordinator = taxEngine.calculate_total_income_tax_split
        solve = taxFundingEngine.solve_tax_funding
        reconcile = taxFundingEngine.reconcile_funding_draw

        def prepare_year(year, *args, **kwargs):
            self.years.append((year, []))
            return prepare(year, *args, **kwargs)

        def evaluate(*args, **kwargs):
            result = coordinator(*args, **kwargs)
            self.years[-1][1].append((kwargs.get("trial_draw"), result))
            return result

        def solve_year(*args, **kwargs):
            result = solve(*args, **kwargs)
            self.solves.append((self.years[-1][0], result))
            solve_inputs.append(args)
            return result

        def reconcile_year(funding, actual_taxable, *args):
            matches = reconcile(funding, actual_taxable, *args)
            # The draw is now posted: price the actual income and owner detail without recording the call.
            _, _, _, ordinary, dividends, year_cache, cfg, run_context, gross_ss, exempt = solve_inputs[-1]
            state_income = args[-1]
            fresh = coordinator(ordinary + actual_taxable, dividends, year_cache, cfg, run_context,
                                gross_social_security=gross_ss, tax_exempt_interest=exempt, state_income=state_income)
            self.postings.append((self.years[-1][0], fresh))
            return matches

        monkeypatch.setattr(taxEngine, "prepare_tax_year_cache", prepare_year)
        monkeypatch.setattr(taxEngine, "calculate_total_income_tax_split", evaluate)
        monkeypatch.setattr(taxFundingEngine, "solve_tax_funding", solve_year)
        monkeypatch.setattr(taxFundingEngine, "reconcile_funding_draw", reconcile_year)


@pytest.mark.parametrize("mode", ["expenses", "withdrawals"])
def test_each_year_posts_a_liability_equal_to_a_fresh_calculation_of_the_actual_draw(monkeypatch, mode):
    # A 300,000 conversion at the husband's age 67 creates taxes beyond the year's income in either mode.
    settings = dict(roth_flows=[dict(name="Conversion", owner="husband", enabled=True, type="roth_conversion",
                                     amount=300_000.0, start_age=67, end_age=67, inflation_adjustment_pct=0)])
    if mode == "withdrawals":
        settings["retirement_withdraw_mode"] = "Off"
    case = household("OH", mode, settings=settings,
                     husband_portfolio=make_portfolio(equity_pre=250_000.0, cash_post=2_000.0, hsa_cash=15_000.0),
                     wife_portfolio=make_portfolio(equity_pre=120_000.0, hsa_cash=10_000.0))
    recorder = PostingRecorder(monkeypatch)
    core = run_core(case, force_num_sims=1)
    monkeypatch.undo()
    assert [year for year, calls in recorder.years] == list(range(1, 7))
    closures = 0
    for year, result in recorder.solves:
        if result.withdrawal > 0.0:
            closures += 1
    assert closures > 0, "the conversion must require tax funding"
    fresh_by_year = dict(recorder.postings)
    assert len(fresh_by_year) == len(recorder.postings) == closures
    reused = 0
    for year, calls in recorder.years:
        trial_draw, posted = calls[-1]
        if year in fresh_by_year:
            # The posted liability may be the accepted trial, which carries the draw as a trial increment. It must
            # equal a fresh calculation from the actual posted income and owner detail; the inputs are identical, so
            # the comparison is exact.
            assert posted == fresh_by_year[year]
            if trial_draw is not None:
                reused += 1
        else:
            # Without a closure draw the final evaluation carries no trial increment.
            assert trial_draw is None
        assert posted[3] + core["payroll_tax"][0, year] == pytest.approx(core["taxes"][0, year], rel=0, abs=1e-9)
        assert posted[2] == core["state_income_tax"][0, year]
    assert reused > 0, "the accepted trial must be posted in at least one closure year"
    assert_tax_components(core)
    assert_zero_return_ledger(core)
    # Fresh run, same result: no posting leaks into a later run.
    assert_tree_equal(run_core(case, force_num_sims=1), core, "core")


def test_mixed_traditional_and_hsa_funding_splits_each_source_by_owner_balance():
    # Verification report: 1,000 traditional owned 700 / 300 and 20,000 taxable HSA owned 4,000 / 16,000 fund a
    # 5,305.919416 draw, which takes all traditional savings and then 4,305.919416 of HSA.
    balances = (0.0, 1_000.0, 0.0, 20_000.0, 0.0)
    ownership = taxFundingEngine.FundingOwnership(700.0, 4_000.0, True, True)
    draw = ownership.allocate(1_000.0, 5_305.919416 - 1_000.0, balances)
    assert (draw.husband_traditional, draw.wife_traditional) == pytest.approx((700.0, 300.0), rel=0, abs=1e-9)
    assert (draw.husband_hsa, draw.wife_hsa) == pytest.approx((861.183883, 3_444.735533), rel=0, abs=1e-6)


def test_mixed_source_closure_recalculation_matches_the_accepted_trial():
    # Ohio couple, both 70: the closure exhausts traditional savings and continues into taxable HSA.
    parts = household_year("OH", 70, 70)
    cfg, run_context, year_cache = parts
    detail = StateTaxIncome(husband_pension=30_000.0, wife_pension=20_000.0)
    initial = coordinated_tax(parts, 50_000.0, detail=detail)
    balances = (0.0, 1_000.0, 0.0, 20_000.0, 0.0)
    ownership = taxFundingEngine.FundingOwnership(700.0, 4_000.0, True, True)
    result = taxFundingEngine.solve_tax_funding(4_000.0, balances, initial, 50_000.0, 0.0, year_cache, cfg,
                                                run_context, 0.0, 0.0, state_income=detail, ownership=ownership)
    assert not result.insufficient_assets
    assert result.withdrawal > 1_000.0
    assert result.taxable_withdrawal == pytest.approx(result.withdrawal, rel=0, abs=1e-9)
    hsa = result.withdrawal - 1_000.0
    draw = ownership.allocate(1_000.0, hsa, balances)
    assert draw.husband_hsa == pytest.approx(hsa * 0.2, rel=0, abs=1e-9)
    # Posting the allocated draw into the annual detail reproduces the trial liability exactly.
    posted = StateTaxIncome(husband_pension=30_000.0, wife_pension=20_000.0,
                            husband_traditional_distributions=draw.husband_traditional,
                            wife_traditional_distributions=draw.wife_traditional,
                            husband_taxable_hsa=draw.husband_hsa, wife_taxable_hsa=draw.wife_hsa)
    recalculated = coordinated_tax(parts, 50_000.0 + result.withdrawal, detail=posted)
    assert recalculated == pytest.approx(result.tax_result, rel=0, abs=1e-9)
    assert abs(4_000.0 + recalculated[3] - initial[3] - result.withdrawal) <= TOL


def test_depleted_household_reports_a_genuine_gap_only_after_every_account_is_exhausted():
    case = household("NJ", "expenses", "wife",
                     husband_portfolio=make_portfolio(equity_pre=30_000.0, hsa_cash=6_000.0),
                     wife_portfolio=make_portfolio(equity_pre=10_000.0))
    core = run_core(case, force_num_sims=1)
    assert_tax_components(core)
    assert_zero_return_ledger(core)
    assert_gap_only_when_exhausted(core)
    assert np.any(core["funding_gap"][0] > 0.0)
    first_gap = int(np.argmax(core["funding_gap"][0] > 0.0))
    assert core["total_assets"][0, first_gap] <= 1e-6


MARKET = make_market_period_selection(equities=6.0, bonds=3.0, cash=2.0, inflation=2.5, standard_deviations=dict(
    equities=15.0, bonds=6.0, cash=1.5, inflation=1.0))


def market_case(results_mode, **extra):
    settings = dict(years_to_simulate=6, num_sims=4, results_mode="risk_analysis", always_use_expense_mode=True,
                    risk_analysis_mode=results_mode, market_period_selection=MARKET, **extra)
    return household("WI", "expenses", "husband", settings=settings)


def test_fixed_seed_monte_carlo_paths_repeat_exactly_and_tax_each_path_independently():
    with patch.object(monteCarloEngine, "MONTE_CARLO_SEED", 12345):
        first = run_core(market_case("monte_carlo"))
        second = run_core(market_case("monte_carlo"))
    assert_tree_equal(second, first, "core")
    assert first["state_income_tax"].shape[0] == 4
    assert_tax_components(first)
    assert_gap_only_when_exhausted(first)
    # The household schedule is shared; each path's state tax follows its own returns.
    for path in range(1, 4):
        np.testing.assert_array_equal(first["filing_status_single"][path], first["filing_status_single"][0])
    assert len({float(first["state_income_tax"][path, 2:].sum()) for path in range(4)}) > 1


def test_historical_windows_tax_each_window_independently():
    core = run_core(market_case("historical_windows",
                                historical_asset_returns_file=str(DATA / "historical/asset_returns.json"),
                                historical_inflation_file=str(DATA / "historical/inflation.json")))
    windows = core["historical_window_start_year"].tolist()
    assert len(windows) == len(set(windows)) == core["state_income_tax"].shape[0]
    assert_tax_components(core)
    assert_gap_only_when_exhausted(core)
    assert len({float(core["state_income_tax"][path, 2:].sum()) for path in range(len(windows))}) > 1
