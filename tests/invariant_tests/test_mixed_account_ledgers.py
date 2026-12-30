"""Account composition and flow conservation across populated and depleted cases."""

import copy

import numpy as np
import pytest

from src.warpsimlab.sim.engines import monteCarloEngine
from src.warpsimlab.sim.simulation import run_pipeline
from tests.invariant_helpers import ACCOUNT_COMPONENTS, accounting_case, assert_money_equal


@pytest.mark.parametrize("market", ["fixed", "monte_carlo", "historical"])
@pytest.mark.parametrize("expense_mode", [False, True])
@pytest.mark.parametrize("balance_scale", [0.01, 1.0], ids=["stressed", "funded"])
def test_all_account_components_and_flow_partitions_reconcile_on_every_path(
    market, expense_mode, balance_scale,
):
    case = accounting_case(market=market, expense_mode=expense_mode, balance_scale=balance_scale)
    core = run_pipeline(**case)["core"]
    for account, components in ACCOUNT_COMPONENTS.items():
        assert_money_equal(core[account], sum(core[key] for key in components), account)
        for key in (account, *components):
            assert np.all(np.isfinite(core[key])), key
            assert np.all(core[key] >= -1e-8), key
    assert_money_equal(core["total_assets"], sum(core[key] for key in ACCOUNT_COMPONENTS) + core["real_estate"])
    assert_money_equal(core["cash"], sum(core[components[2]] for components in ACCOUNT_COMPONENTS.values()))
    assert_money_equal(core["bonds"], sum(core[components[1]] for components in ACCOUNT_COMPONENTS.values()))
    for total, parts in {
        "taxes": ("federal_ordinary_tax", "federal_qualified_dividend_tax", "state_income_tax", "payroll_tax"),
        "payroll_tax": ("social_security_payroll_tax", "medicare_tax", "additional_medicare_tax"),
        "medicare_cost": ("medicare_cost_husband", "medicare_cost_wife"),
        "irmaa": ("irmaa_husband", "irmaa_wife"),
        "hsa_withdrawals": ("hsa_qualified_withdrawals", "hsa_taxable_withdrawals"),
        "hsa_total_contributions": ("hsa_employee_contributions", "hsa_employer_contributions"),
        "roth_total_flows": ("roth_ira_contributions", "roth_workplace_contributions", "roth_conversions"),
        "final_tax_delta": ("final_tax_delta_deducted", "final_tax_delta_uncovered"),
    }.items():
        assert_money_equal(core[total], sum(core[key] for key in parts), total)
    assert_money_equal(core["breakdown_by_class"]["rmd"], core["rmd_husband"] + core["rmd_wife"])
    if expense_mode:
        assert_money_equal(core["funding_gap"], core["uncovered_expense"] + core["final_tax_delta_uncovered"])
    else:
        # Retirement mode can additionally have unfunded baseline tax cash.
        assert np.all(core["funding_gap"] + 1e-8 >= core["uncovered_expense"] + core["final_tax_delta_uncovered"])
    assert np.any(core["taxes"] > 0)
    assert np.any(core["hsa_total_contributions"] > 0)
    assert np.any(core["survivor_state"])
    assert core["total_assets"].shape[0] == (1 if market == "fixed" else 3)


@pytest.mark.parametrize("expense_mode", [False, True])
@pytest.mark.parametrize("second_person", [False, True])
@pytest.mark.parametrize("balance_scale", [0, 0.01, 1], ids=["initially-empty", "stressed", "funded"])
def test_zero_market_account_rollforwards_include_transfers_and_actual_funded_flows(
    expense_mode, second_person, balance_scale,
):
    case = accounting_case(
        expense_mode=expense_mode, second_person_enabled=second_person, balance_scale=balance_scale,
        market_assumptions=dict(equities=0.0, bonds=0.0, cash=0.0, real_estate=0.0), use_fund_expenses=False,
        post_tax_equity_dividend_yield=0,
    )
    core = run_pipeline(**case)["core"]
    rmd = core["rmd_husband"] + core["rmd_wife"]
    assert_money_equal(np.diff(core["pre_tax_assets"], axis=1), (
        core["ira_401k"] - rmd - core["roth_conversions"]
        - core["pre_tax_withdrawals"])[:, 1:], "pre-tax roll-forward")
    # Emergency pre-tax cash is reported in pre_tax_withdrawals too, not a
    # second withdrawal. Retirement mode may have other pre-tax withdrawals.
    assert np.all(core["pre_tax_withdrawals"] + 1e-8 >= core["emergency_pre_tax_used"])
    assert_money_equal(np.diff(core["roth_assets"], axis=1), (
        core["roth_conversions"] + core["roth_ira_contributions"]
        + core["roth_workplace_contributions"] - core["roth_withdrawals"])[:, 1:], "Roth roll-forward")
    assert_money_equal(np.diff(core["hsa_assets"], axis=1), (
        core["hsa_total_contributions"] - core["hsa_withdrawals"])[:, 1:], "HSA roll-forward")
    if expense_mode:
        income = core["breakdown_by_class"]
        # Work is already reduced by employee contributions. Restore those
        # and include employer contributions to measure outside wealth inflow.
        outside_inflow = (income["work"] + core["ira_401k"] + core["hsa_total_contributions"]
                          + income["ss"] + income["pension"] + income["annuity"] + income["special_income"])
        # RMDs, conversions and Roth contributions are internal transfers.
        # Funding gaps represent obligations that did not consume assets.
        net_external = (outside_inflow - core["expense_amt"] - core["medicare_cost"]
                        - core["irmaa"] - core["taxes"] + core["funding_gap"])
        assert_money_equal(np.diff(core["total_assets"], axis=1), net_external[:, 1:], "household cash conservation")


def _record_market_paths(monkeypatch):
    """Record the annual returns each simulation path receives, through both production path routes."""
    paths = []
    prepare = monteCarloEngine.prepare_monte_carlo_paths
    generate = monteCarloEngine.generate_market_path

    def recorded_prepare(*args, **kwargs):
        prepared = prepare(*args, **kwargs)
        if prepared is not None:
            for path in prepared:
                paths.append(copy.deepcopy(path))
        return prepared

    def recorded_generate(*args, **kwargs):
        path = generate(*args, **kwargs)
        paths.append(copy.deepcopy(path))
        return path

    monkeypatch.setattr(monteCarloEngine, "prepare_monte_carlo_paths", recorded_prepare)
    monkeypatch.setattr(monteCarloEngine, "generate_market_path", recorded_generate)
    return paths


def _returns(paths, series, count):
    """Recorded returns as a (path, year) array; the core requests one path per simulation, in order."""
    assert len(paths) == count
    return np.array([path[series] for path in paths], dtype=float)


def _taxable_distributions(config, core, returns, fee, year):
    """Opening taxable stock, bond and cash times each yield less its fee on the grown balance, never below zero."""
    bond_yield = config.market_period_selection["statistics"]["bonds"]["geometric_mean"] / 100
    yields = (np.minimum(config.post_tax_equity_dividend_yield, 1 + returns[0]), bond_yield, returns[2])
    distributions = []
    for key, rate, annual in zip(ACCOUNT_COMPONENTS["post_tax_assets"], yields, returns):
        distributions.append(core[key][:, year - 1] * np.maximum(rate - fee * (1 + annual), 0))
    return distributions


@pytest.mark.parametrize("fee", [0, .002, .02])
@pytest.mark.parametrize("market", ["fixed", "monte_carlo", "historical"])
@pytest.mark.parametrize("expense_mode", [False, True])
def test_taxable_distributions_use_the_average_bond_yield_while_balances_follow_annual_returns(monkeypatch, expense_mode, market, fee):
    # The ledger tests of this module prove that balances and fees use the same recorded annual returns.
    case = accounting_case(market=market, expense_mode=expense_mode, use_fund_expenses=fee > 0, fund_expense=fee)
    paths = _record_market_paths(monkeypatch)
    core = run_pipeline(**case)["core"]
    count, width = core["total_assets"].shape
    annual = [_returns(paths, series, count) for series in ("eq", "bd", "cs")]
    if market == "fixed":
        assert np.all(annual[1][:, 1:] == .03)
    else:
        assert np.any(annual[1][:, 1:] < 0) and np.all(np.std(annual[1][:, 1:], axis=1) > .001)
    living = core["husband_alive"].astype(bool) | core["wife_alive"].astype(bool)
    income = core["breakdown_by_class"]
    for year in range(1, width):
        expected = _taxable_distributions(case["sim_config"], core, [series[:, year] for series in annual], fee, year)
        for name, amounts in zip(("qualified_equity_distributions", "bond_interest", "cash_interest"), expected):
            assert_money_equal(income[name][:, year], np.where(living[:, year], amounts, 0), f"{name}, year {year}")
            assert_money_equal(core[name][:, year], income[name][:, year], f"{name}, year {year}")
    # A 2% fee exceeds the 1.5% dividend yield in every ordinary year but leaves most of the 3% bond yield.
    assert np.all(income["bond_interest"][:, 1] > 0)
    assert np.any(income["qualified_equity_distributions"][:, 1:] > 0) or fee == .02


@pytest.mark.parametrize("market", ["fixed", "monte_carlo", "historical"])
@pytest.mark.parametrize("balance_scale", [.01, 1], ids=["stressed", "funded"])
def test_expense_mode_fee_is_charged_on_grown_opening_balances_before_any_flow(monkeypatch, market, balance_scale):
    case = accounting_case(market=market, balance_scale=balance_scale, years_to_simulate=1, use_fund_expenses=False)
    with_fee = copy.deepcopy(case)
    fee = .013
    with_fee["sim_config"].use_fund_expenses = True
    with_fee["sim_config"].fund_expense = fee
    paths = _record_market_paths(monkeypatch)
    baseline = run_pipeline(**case)["core"]
    count = baseline["total_assets"].shape[0]
    returns = [_returns(paths, series, count)[:, 1] for series in ("eq", "bd", "cs")]
    charged = run_pipeline(**with_fee)["core"]
    fees = {}
    for account, components in ACCOUNT_COMPONENTS.items():
        fees[account] = fee * sum(baseline[key][:, 0] * (1 + annual) for key, annual in zip(components, returns))
    total_fee = sum(fees.values())
    assert np.all(total_fee > 0)
    assert_money_equal(charged["fund_expenses"][:, 1], total_fee)
    assert_money_equal(charged["real_estate"], baseline["real_estate"])

    def reduction(key):
        return baseline[key][:, 1] - charged[key][:, 1]

    # Reported investment income falls by the part of the fee charged on taxable distributions, and by nothing else.
    config = case["sim_config"]
    distribution_change = sum(_taxable_distributions(config, baseline, returns, 0, 1)) - sum(_taxable_distributions(config, baseline, returns, fee, 1))
    assert np.all(distribution_change > 0)
    assert_money_equal(reduction("gross_income"), distribution_change, "gross income")
    for field in ("expense_amt", "funding_gap", "roth_withdrawals", "pre_tax_withdrawals", "hsa_withdrawals",
                  "ira_401k", "hsa_total_contributions", "medicare_cost", "irmaa"):
        assert_money_equal(charged[field], baseline[field], field)
    # Apart from distributions, only a conversion that exhausts the husband's account can react to the fee: it shrinks by the fee on his grown
    # pre-tax balance, which lowers taxable income and therefore tax. The funded conversion of 35,000 never binds.
    conversion_change = np.zeros(count)
    if balance_scale == .01:
        opening = case["husband_portfolio"]
        for value, annual in zip((opening.equity_pre, opening.bond_pre, opening.cash_pre), returns):
            conversion_change += fee * value * (1 + annual)
        assert np.all(baseline["roth_conversions"][:, 1] < 35_000)
    else:
        assert_money_equal(baseline["roth_conversions"][:, 1], np.full(count, 35_000.0))
    # Lower taxable income saves tax at a marginal rate between zero and one.
    assert np.all(reduction("taxes") > 0) and np.all(reduction("taxes") < conversion_change + distribution_change)
    assert_money_equal(reduction("roth_conversions"), conversion_change, "conversion")
    assert_money_equal(reduction("magi"), conversion_change + distribution_change, "MAGI")
    assert_money_equal(reduction("pre_tax_assets"), fees["pre_tax_assets"] - conversion_change, "pre-tax")
    assert_money_equal(reduction("roth_assets"), fees["roth_assets"] + conversion_change, "Roth")
    assert_money_equal(reduction("hsa_assets"), fees["hsa_assets"], "HSA")
    assert_money_equal(reduction("post_tax_assets"), fees["post_tax_assets"] - reduction("taxes"), "taxable")
    assert_money_equal(reduction("total_assets"), total_fee - reduction("taxes"), "total")


@pytest.mark.parametrize("market", ["fixed", "monte_carlo", "historical"])
@pytest.mark.parametrize("balance_scale", [.01, 1], ids=["stressed", "funded"])
def test_expense_mode_annual_ledger_reconciles_returns_fees_and_external_cash_on_every_path(monkeypatch, market, balance_scale):
    # Closing wealth = opening wealth by asset class * (1 + return) * (1 - fee) + external cash in - external cash out.
    # Taxable distributions, RMDs, conversions and Roth contributions move money inside the household only, so counting
    # any of them again, or growing any year-end flow in its own year, breaks this identity.
    case = accounting_case(market=market, balance_scale=balance_scale)
    paths = _record_market_paths(monkeypatch)
    core = run_pipeline(**case)["core"]
    count = core["total_assets"].shape[0]
    fee = case["sim_config"].fund_expense
    assert case["sim_config"].use_fund_expenses and fee > 0
    grown = np.zeros((count, core["total_assets"].shape[1] - 1))
    for index, series in enumerate(("eq", "bd", "cs")):
        opening = sum(core[components[index]] for components in ACCOUNT_COMPONENTS.values())[:, :-1]
        grown += opening * (1 + _returns(paths, series, count)[:, 1:])
    income = core["breakdown_by_class"]
    external = (income["work"] + core["ira_401k"] + core["hsa_total_contributions"] + income["ss"] + income["pension"]
                + income["annuity"] + income["special_income"] + core["funding_gap"] - core["expense_amt"]
                - core["medicare_cost"] - core["irmaa"] - core["taxes"])[:, 1:]
    closing = sum(core[account] for account in ACCOUNT_COMPONENTS)[:, 1:]
    # The final column is the terminal year, which records the closing state of the previous year.
    living = (core["husband_alive"].astype(bool) | core["wife_alive"].astype(bool))[:, 1:]
    assert np.all(living[:, :-1]) and not np.any(living[:, -1])
    assert_money_equal(core["fund_expenses"][:, 1:][living], (grown * fee)[living], "fees")
    assert_money_equal(closing[living], (grown * (1 - fee) + external)[living], "annual ledger")
    distributions = income["bond_interest"] + income["cash_interest"] + income["qualified_equity_distributions"]
    assert np.all(distributions[:, 1] > 0)


@pytest.mark.parametrize("market", ["fixed", "monte_carlo", "historical"])
@pytest.mark.parametrize("balance_scale", [.01, 1], ids=["stressed", "funded"])
def test_withdrawal_mode_fee_is_charged_on_grown_opening_balances_before_any_flow(monkeypatch, market, balance_scale):
    # Withdrawal Mode used to charge the fee last, on whatever the year's flows left. It now follows the annual return, as
    # in Expense Mode, so both runs see the same opening wealth and returns and the fee is known before any flow.
    case = accounting_case(market=market, expense_mode=False, balance_scale=balance_scale,
                           years_to_simulate=1, use_fund_expenses=False)
    for owner in ("husband", "wife"):
        case[owner].retire_age = case[owner].age
    with_fee = copy.deepcopy(case)
    fee = .013
    with_fee["sim_config"].use_fund_expenses = True
    with_fee["sim_config"].fund_expense = fee
    paths = _record_market_paths(monkeypatch)
    baseline = run_pipeline(**case)["core"]
    count = baseline["total_assets"].shape[0]
    returns = [_returns(paths, series, count)[:, 1] for series in ("eq", "bd", "cs")]
    charged = run_pipeline(**with_fee)["core"]
    assert np.all(baseline["expense_amt"] == 0)
    fees = {}
    for account, components in ACCOUNT_COMPONENTS.items():
        fees[account] = fee * sum(baseline[key][:, 0] * (1 + annual) for key, annual in zip(components, returns))
    total_fee = sum(fees.values())
    assert np.all(total_fee > 0)
    assert_money_equal(charged["fund_expenses"][:, 1], total_fee)

    def reduction(key):
        return baseline[key][:, 1] - charged[key][:, 1]

    for field in ("medicare_cost", "irmaa", "ira_401k", "hsa_total_contributions"):
        assert_money_equal(charged[field], baseline[field], field)
    config = case["sim_config"]
    distribution_change = sum(_taxable_distributions(config, baseline, returns, 0, 1)) - sum(_taxable_distributions(config, baseline, returns, fee, 1))
    assert np.all(distribution_change > 0)
    assert_money_equal(reduction("gross_income"), distribution_change, "gross income")
    if balance_scale == .01:
        # The fee can only reduce wealth, less any tax it saves and any obligation it leaves unfunded.
        assert_money_equal(reduction("total_assets"), total_fee - reduction("taxes") + reduction("funding_gap"), "total")
        # Only a conversion that exhausts the husband's account can react to the fee on his grown pre-tax balance.
        opening = case["husband_portfolio"]
        conversion_change = np.zeros(count)
        for value, annual in zip((opening.equity_pre, opening.bond_pre, opening.cash_pre), returns):
            conversion_change += fee * value * (1 + annual)
        assert_money_equal(reduction("roth_conversions"), conversion_change, "conversion")
    else:
        # The scheduled withdrawal pays the tax, so tax saved on lower distributions is spent and assets fall by the whole fee.
        assert_money_equal(reduction("total_assets"), total_fee, "total")
        assert_money_equal(reduction("magi"), distribution_change, "MAGI")
        assert np.all(reduction("taxes") > 0) and np.all(reduction("taxes") < distribution_change)
        assert_money_equal(reduction("net_profit"), -reduction("taxes"), "spending")
        assert_money_equal(reduction("net_income"), distribution_change - reduction("taxes"), "net income")
        for field in ("funding_gap", "roth_conversions",
                      "roth_withdrawals", "pre_tax_withdrawals", "hsa_withdrawals", "real_estate"):
            assert_money_equal(charged[field], baseline[field], field)
        for account in ACCOUNT_COMPONENTS:
            assert_money_equal(reduction(account), fees[account], account)


LEDGER_HOUSEHOLDS = {
    # Working year, retirement transition, Medicare and IRMAA, both deaths.
    "transition-couple": {},
    # RMDs and QCDs for both spouses, from the first retired year to a survivor.
    "rmd-qcd-couple": dict(husband=dict(age=73, retire_age=75, modeled_death_age=78), wife=dict(age=74, retire_age=75, modeled_death_age=85)),
    "rmd-qcd-single": dict(husband=dict(age=73, retire_age=75, modeled_death_age=85)),
}


@pytest.mark.parametrize("market", ["fixed", "monte_carlo", "historical"])
@pytest.mark.parametrize("balance_scale", [.01, 1], ids=["stressed", "funded"])
@pytest.mark.parametrize("household", LEDGER_HOUSEHOLDS)
def test_withdrawal_mode_annual_ledger_reconciles_wealth_and_spending_on_every_path(monkeypatch, market, balance_scale, household):
    # Closing wealth = opening wealth by asset class * (1 + return) * (1 - fee) + external cash in - external cash out, with
    # spending as the cash the household has left. Reinvested distributions, RMDs, conversions and Roth contributions are
    # internal. Spending itself is checked separately against the withdrawal schedule.
    flows = []
    for kind, amount in (("roth_ira_contribution", 1_000), ("roth_conversion", 10_000)):
        flows.append(dict(name=kind, owner="husband", type=kind, amount=amount, start_age=1, end_age=120, enabled=True, inflation_adjustment_pct=0.0))
    case = accounting_case(market=market, expense_mode=False, balance_scale=balance_scale, roth_flows=flows)
    config = case["sim_config"]
    for owner, changes in LEDGER_HOUSEHOLDS[household].items():
        for name, value in changes.items():
            setattr(case[owner], name, value)
        config.qcd_settings[owner].update(enabled=True, amount=3_000)
    if balance_scale == .01:
        # A large schedule and Medicare above external income exhaust the small household.
        config.retirement_withdraw_pct = 60.0
        for owner in ("husband", "wife"):
            case[owner].medicare_annual_cost = 45_000
    if household == "rmd-qcd-single":
        config.second_person_enabled = False
        config.tax_filing_status = "Single"
    paths = _record_market_paths(monkeypatch)
    core = run_pipeline(**case)["core"]
    count, width = core["total_assets"].shape
    fee = config.fund_expense
    grown = np.zeros((count, width - 1))
    for index, series in enumerate(("eq", "bd", "cs")):
        opening = sum(core[components[index]] for components in ACCOUNT_COMPONENTS.values())[:, :-1]
        grown += opening * (1 + _returns(paths, series, count)[:, 1:])
    estate = core["real_estate"][:, :-1] * (1 + _returns(paths, "re", count)[:, 1:])

    alive = core["husband_alive"].astype(bool) | core["wife_alive"].astype(bool)
    retired = np.zeros((count, width), dtype=bool)
    retired[:, 2:] = alive[:, 2:]
    assert np.all(core["expense_amt"][:, 1] > 0) and np.all(core["expense_amt"][:, 2:] == 0)
    assert np.all(retired[:, 2:5])
    income = core["breakdown_by_class"]
    external = income["work"] + income["ss"] + income["pension"] + income["annuity"] + income["special_income"]
    charity = core["qcd_husband"] + core["qcd_wife"]
    mandatory = core["taxes"] + core["medicare_cost"] + core["irmaa"]
    # An unfunded obligation appears as negative spending and did not consume assets.
    closing = grown * (1 - fee) + estate + (external - charity - mandatory - core["net_profit"])[:, 1:]
    assert_money_equal(core["fund_expenses"][:, 1:][retired[:, 1:]], (grown * fee)[retired[:, 1:]], "fees")
    assert_money_equal(core["total_assets"][:, 1:][retired[:, 1:]], closing[retired[:, 1:]], "annual ledger")

    # A percentage of the financial portfolio opening the first retired year, indexed from that year onward.
    inflation = np.full((count, width - 1), .025)
    if market == "historical":
        history = monteCarloEngine.load_historical_inflation_json(config.historical_inflation_file)
        for path, start_year in enumerate(core["historical_window_start_year"]):
            first = history["years"].tolist().index(start_year)
            inflation[path] = history["inflation"][first:first + width - 1]
    indexed = np.cumprod(1 + inflation, axis=1)
    base = (core["total_assets"] - core["real_estate"])[:, 1] * config.retirement_withdraw_pct / 100
    distributed = core["taxable_rmd_husband"] + core["taxable_rmd_wife"] + charity
    contributions = core["roth_ira_contributions"]
    checked = 0
    for path in range(count):
        for year in range(2, width):
            if not retired[path, year]:
                continue
            scheduled = base[path] * indexed[path, year - 1] / indexed[path, 0]
            available = external[path, year] + max(scheduled, distributed[path, year]) - charity[path, year]
            if core["funding_gap"][path, year] > 0:
                assert core["total_assets"][path, year] == pytest.approx(0, abs=1e-7)
                assert contributions[path, year] == 0
                # One missing dollar can serve the schedule and a mandatory cost, so the gap is the larger shortfall.
                missing = scheduled - distributed[path, year] - income["withdrawal"][path, year]
                expected = max(missing, -core["net_profit"][path, year])
                assert core["funding_gap"][path, year] == pytest.approx(expected, rel=0, abs=1e-6)
                continue
            # Mandatory costs come out of this cash first; any excess cost is funded by assets, never by negative spending.
            assert core["net_profit"][path, year] == pytest.approx(max(available - mandatory[path, year], 0), rel=0, abs=1e-6)
            checked += 1
    if balance_scale == 1:
        assert checked == np.count_nonzero(retired)
        assert np.any(contributions[:, 2:] > 0) and np.any(core["roth_conversions"][:, 2:] > 0)
        assert np.any(charity[:, 2:] > 0) == (household != "transition-couple")
    else:
        assert np.any(core["funding_gap"][:, 2:] > 0) and np.any(core["net_profit"][:, 2:] < 0)
    assert np.any((income["bond_interest"] + income["qualified_equity_distributions"])[:, 2:] > 0)
