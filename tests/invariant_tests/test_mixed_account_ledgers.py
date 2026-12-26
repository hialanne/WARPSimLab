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


@pytest.mark.parametrize("market", ["fixed", "monte_carlo", "historical"])
@pytest.mark.parametrize("balance_scale", [.01, 1], ids=["stressed", "funded"])
def test_withdrawal_mode_fee_removes_exactly_its_share_of_post_flow_investments_without_changing_cash_flows(
    market, balance_scale,
):
    # Withdrawal mode still charges the fee last, after every flow of the year. Expense mode is covered below.
    # At a single-year boundary, both counterfactuals see identical opening
    # wealth, market returns, contributions, conversions, withdrawals and taxes.
    # The documented final fee applies uniformly to investments, excluding RE.
    case = accounting_case(market=market, expense_mode=False, balance_scale=balance_scale,
                           years_to_simulate=1, use_fund_expenses=False)
    for owner in ("husband", "wife"):
        case[owner].retire_age = case[owner].age
    with_fee = copy.deepcopy(case)
    fee = .013
    with_fee["sim_config"].use_fund_expenses = True
    with_fee["sim_config"].fund_expense = fee
    baseline = run_pipeline(**case)["core"]
    charged = run_pipeline(**with_fee)["core"]
    before_fee = sum(baseline[key][:, 1] for key in ACCOUNT_COMPONENTS)
    for account in ACCOUNT_COMPONENTS:
        assert_money_equal(charged[account][:, 1], baseline[account][:, 1] * (1 - fee), account)
    assert_money_equal(charged["real_estate"], baseline["real_estate"])
    assert_money_equal(charged["fund_expenses"][:, 1], before_fee * fee)
    assert_money_equal(baseline["total_assets"][:, 1] - charged["total_assets"][:, 1], before_fee * fee)
    for field in ("gross_income", "net_income", "taxes", "magi", "expense_amt", "funding_gap",
                  "roth_conversions", "roth_withdrawals", "pre_tax_withdrawals", "hsa_withdrawals",
                  "ira_401k", "hsa_total_contributions", "medicare_cost", "irmaa"):
        assert_money_equal(charged[field], baseline[field], field)
    if balance_scale == .01:
        # Mandatory health/tax funding exhausts this small retirement account
        # before the fee stage. Unfunded obligations cannot generate a fee.
        assert_money_equal(before_fee, np.zeros_like(before_fee))
        assert np.all(charged["fund_expenses"] == 0)
        assert np.all(charged["funding_gap"][:, 1] > 0)
    else:
        assert np.any(charged["fund_expenses"] > 0)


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

    for field in ("gross_income", "expense_amt", "funding_gap", "roth_withdrawals", "pre_tax_withdrawals", "hsa_withdrawals",
                  "ira_401k", "hsa_total_contributions", "medicare_cost", "irmaa"):
        assert_money_equal(charged[field], baseline[field], field)
    # Only a conversion that exhausts the husband's account can react to the fee: it shrinks by the fee on his grown
    # pre-tax balance, which lowers taxable income and therefore tax. The funded conversion of 35,000 never binds.
    conversion_change = np.zeros(count)
    if balance_scale == .01:
        opening = case["husband_portfolio"]
        for value, annual in zip((opening.equity_pre, opening.bond_pre, opening.cash_pre), returns):
            conversion_change += fee * value * (1 + annual)
        assert np.all(baseline["roth_conversions"][:, 1] < 35_000)
        assert np.all(reduction("taxes") > 0)
    else:
        assert_money_equal(baseline["roth_conversions"][:, 1], np.full(count, 35_000.0))
        assert_money_equal(charged["taxes"], baseline["taxes"], "taxes")
    assert_money_equal(reduction("roth_conversions"), conversion_change, "conversion")
    assert_money_equal(reduction("magi"), conversion_change, "MAGI")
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
