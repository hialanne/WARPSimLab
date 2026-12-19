# simulationValidation.py

import math
from numbers import Integral, Real

from .validationError import SimulationValidationError
from src.warpsimlab.utils.constants import MAX_SIMULATIONS


ROTH_FLOW_TYPES = {
    "roth_ira_contribution",
    "roth_workplace_contribution",
    "roth_conversion",
}

SPECIAL_INCOME_ADJUSTMENT_MODES = {
    "inflation", 
    "fixed", 
    "none"
}

SIM_TYPES = {
    "income_sim",
    "cashflow_sim",
    "operating_balance_sim",
    "portfolio_sim",
    "summary_sim",
    "summary_report",
    "year_by_year_report",
    "tax_report",
    "estate_report",
    "historical_window_risk_report",
    "monte_carlo_risk_report",
    "spending_comparison_report",
    "asset_allocation_comparison_report",
    "retirement_ss_comparison_report",
}

INITIAL_ALLOCATION_MODES = {
    "original-allocation",
    "30-30-40",
    "50-30-20",
    "70-20-10",
    "custom",
}

PLOT_MODES = {
    "nominal",
    "real",
}

SUBPLOT_MODES = {
    "fill",
    "risk_analysis",
    "sub_categories",
    "pre_post_tax",
}

MONTE_CARLO_PLOT_STYLES = {
    "fill",
    "line",
    "all_lines",
}

MONTE_CARLO_MODES = {
    "monte_carlo",
    "historical_windows",
}

HISTORICAL_WINDOW_MODES = {
    "rolling_overlapping_all",
}

RETIREMENT_WITHDRAW_MODES = {
    "Off",
    "Percentage",
    "Percentage + Inflation",
    "Fixed Dollar Amount",
    "Fixed Dollar Amount + Inflation",
}

SEQUENCE_RISK_TIMINGS = {
    "None",
    "Early downturn",
    "Mid-retirement downturn",
    "Late downturn",
    "Custom",
}

SEQUENCE_RISK_LENGTHS = {
    "Short",
    "Medium",
    "Long",
}

SEQUENCE_RISK_DEPTHS = {
    "Mild",
    "Moderate",
    "Severe",
}

TAX_FILING_STATUSES = {
    "Single",
    "Married filing jointly",
}

US_STATE_CODES = {
    "",
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA",
    "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD",
    "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
    "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC",
    "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
}

PORTFOLIO_FIELDS = (
    "equity_pre",
    "equity_post",
    "equity_roth",
    "bond_pre",
    "bond_post",
    "bond_roth",
    "cash_pre",
    "cash_post",
    "cash_roth",
    "hsa_cash",
    "hsa_equity",
    "hsa_bond",
    "real_estate",
)

PERSON_NONNEGATIVE_FIELDS = (
    "income",
    "ss",
    "pension",
    "annuity",
    "annual_401k_contribution",
    "annual_employer_match",
    "annual_hsa_contribution",
    "annual_hsa_employer_contribution",
)

PERSON_AGE_FIELDS = (
    "age",
    "retire_age",
    "ss_age",
    "pension_age",
    "annuity_age",
)


def _fail(message):
    raise SimulationValidationError(message)


def _require(condition, message):
    if not condition:
        _fail(message)


def _require_real(name, value, minimum=None, strictly_positive=False):
    if value is None or (isinstance(value, str) and not value.strip()):
        _fail(f"{name} must not be blank and must be numeric.")

    if isinstance(value, bool) or not isinstance(value, Real):
        _fail(f"{name} must be numeric.")

    if not math.isfinite(float(value)):
        _fail(f"{name} must be finite.")

    if strictly_positive and value <= 0:
        _fail(f"{name} must be greater than 0.")

    if minimum is not None and value < minimum:
        _fail(f"{name} must be at least {minimum}.")


def _require_integer(name, value, minimum=None, strictly_positive=False):
    if value is None or (isinstance(value, str) and not value.strip()):
        _fail(f"{name} must not be blank and must be an integer.")

    if isinstance(value, bool) or not isinstance(value, Integral):
        _fail(f"{name} must be an integer.")

    if strictly_positive and value <= 0:
        _fail(f"{name} must be greater than 0.")

    if minimum is not None and value < minimum:
        _fail(f"{name} must be at least {minimum}.")


def _require_bool(name, value):
    if not isinstance(value, bool):
        _fail(f"{name} must be True or False.")


def _require_choice(name, value, valid_values):
    if value not in valid_values:
        _fail(f"{name} has unsupported value {value!r}. Valid values are: {sorted(valid_values)}.")


def _require_dict_keys(name, value, required_keys):
    if not isinstance(value, dict):
        _fail(f"{name} must be a dictionary.")

    missing = [key for key in required_keys if key not in value]
    if missing:
        _fail(f"{name} is missing required field(s): {', '.join(missing)}.")


def _validate_person(label, person):
    _require(person is not None, f"{label} is required.")

    for field in PERSON_AGE_FIELDS:
        value = getattr(person, field, None)
        _require_integer(f"{label}.{field}", value, minimum=0)

    for field in PERSON_NONNEGATIVE_FIELDS:
        value = getattr(person, field, None)
        _require_real(f"{label}.{field}", value, minimum=0.0)

    _require(
        person.annual_401k_contribution <= person.income,
        f"{label}: Annual 401k contribution cannot exceed annual earned income.",
    )

    _require_real(
        f"{label}.pension_inflation_adjustment_pct",
        getattr(person, "pension_inflation_adjustment_pct", None),
    )

    _require(
        hasattr(person, "modeled_death_age"),
        f"{label}.modeled_death_age is required.",
    )
    modeled_death_age = person.modeled_death_age

    if modeled_death_age is not None:
        _require_integer(f"{label}.modeled_death_age", modeled_death_age, minimum=0)
        _require(
            modeled_death_age > person.age,
            f"{label}.modeled_death_age must be greater than {label}.age.",
        )

    _require(
        hasattr(person, "medicare_start_age"),
        f"{label}.medicare_start_age is required.",
    )
    _require_integer(
        f"{label}.medicare_start_age",
        person.medicare_start_age,
        minimum=0,
    )

    _require(
        hasattr(person, "medicare_annual_cost"),
        f"{label}.medicare_annual_cost is required.",
    )
    _require_real(
        f"{label}.medicare_annual_cost",
        person.medicare_annual_cost,
        minimum=0.0,
    )


def _validate_portfolio(label, portfolio):
    _require(portfolio is not None, f"{label} portfolio is required.")

    for field in PORTFOLIO_FIELDS:
        value = getattr(portfolio, field, None)
        _require_real(f"{label}_portfolio.{field}", value, minimum=0.0)


def _validate_expenses(expenses):
    _require(expenses is not None, "Expenses are required.")

    expense_list = getattr(expenses, "expenses", None)
    _require(isinstance(expense_list, list), "Expenses must contain an expenses list.")

    required_keys = {"start_year", "end_year", "cost", "comment", "is_hsa_eligible"}

    for index, expense in enumerate(expense_list):
        name = f"expenses[{index}]"
        _require_dict_keys(name, expense, required_keys)

        entry = index + 1

        _require_integer(f"Expenses / Start Year (entry {entry})", expense["start_year"], minimum=0)
        _require_real(f"Expenses / Annual Amount (entry {entry})", expense["cost"], minimum=0.0)

        end_year = expense["end_year"]
        if end_year is not None:
            _require_integer(f"Expenses / End Year (entry {entry})", end_year, minimum=0)
            _require(
                end_year >= expense["start_year"],
                f"Expenses / End Year (entry {entry}) must be greater than or equal to Start Year.",
            )

        _require(
            isinstance(expense["comment"], str),
            f"Expenses / Description (entry {entry}) must be text.",
        )
        _require_bool(f"Expenses / HSA Eligible (entry {entry})", expense["is_hsa_eligible"])


def _validate_special_income_streams(sim_config):
    streams = getattr(sim_config, "special_income_streams", None)
    _require(isinstance(streams, list), "special_income_streams must be a list.")

    required_keys = {"owner", "name", "amount", "start_age", "end_age", "taxable", "enabled"}

    for index, stream in enumerate(streams):
        name = f"special_income_streams[{index}]"
        _require_dict_keys(name, stream, required_keys)

        _require(stream["owner"] in {"husband", "wife"}, f"{name}.owner is invalid.")
        _require(isinstance(stream["name"], str), f"{name}.name must be a string.")
        _require_real(f"{name}.amount", stream["amount"], minimum=0.0)
        _require_integer(f"{name}.start_age", stream["start_age"], minimum=0)
        _require_integer(f"{name}.end_age", stream["end_age"], minimum=0)
        _require(stream["end_age"] >= stream["start_age"], f"{name}.end_age must be greater than or equal to start_age.")
        _require_bool(f"{name}.taxable", stream["taxable"])
        _require_bool(f"{name}.enabled", stream["enabled"])

        has_new_adjustment = "adjustment_mode" in stream or "adjustment_pct" in stream

        if has_new_adjustment:
            _require_dict_keys(name, stream, {"adjustment_mode", "adjustment_pct"})
            _require_choice(f"{name}.adjustment_mode", stream["adjustment_mode"], SPECIAL_INCOME_ADJUSTMENT_MODES)
            _require_real(f"{name}.adjustment_pct", stream["adjustment_pct"])
        else:
            _require_dict_keys(name, stream, {"inflation_adjustment_pct"})
            _require_real(f"{name}.inflation_adjustment_pct", stream["inflation_adjustment_pct"])


def _validate_roth_flows(sim_config):
    flows = getattr(sim_config, "roth_flows", None)
    _require(isinstance(flows, list), "roth_flows must be a list.")

    required_keys = {
        "owner",
        "type",
        "name",
        "amount",
        "start_age",
        "end_age",
        "enabled",
        "inflation_adjustment_pct",
    }

    for index, flow in enumerate(flows):
        name = f"roth_flows[{index}]"
        _require_dict_keys(name, flow, required_keys)

        _require(flow["owner"] in {"husband", "wife"}, f"{name}.owner is invalid.")
        _require(flow["type"] in ROTH_FLOW_TYPES, f"{name}.type is invalid.")
        _require(isinstance(flow["name"], str), f"{name}.name must be a string.")
        _require_real(f"{name}.amount", flow["amount"], minimum=0.0)
        _require_integer(f"{name}.start_age", flow["start_age"], minimum=0)
        _require_integer(f"{name}.end_age", flow["end_age"], minimum=0)
        _require(
            flow["end_age"] >= flow["start_age"],
            f"{name}.end_age must be greater than or equal to start_age.",
        )
        _require_bool(f"{name}.enabled", flow["enabled"])
        _require_real(f"{name}.inflation_adjustment_pct", flow["inflation_adjustment_pct"])


def _validate_qcd_settings(sim_config):
    settings = getattr(sim_config, "qcd_settings", None)
    _require(isinstance(settings, dict), "sim_config.qcd_settings must be a dictionary.")
    _require_dict_keys("sim_config.qcd_settings", settings, {"husband", "wife"})

    required_keys = {"enabled", "mode", "amount", "percent", "start_age", "end_age"}

    for person in ("husband", "wife"):
        values = settings[person]
        name = f"sim_config.qcd_settings.{person}"
        _require_dict_keys(name, values, required_keys)

        _require_bool(f"{name}.enabled", values["enabled"])
        _require_choice(f"{name}.mode", values["mode"], {"Fixed Amount", "Percent of RMD"})
        _require_real(f"{name}.amount", values["amount"], minimum=0.0)
        _require_real(f"{name}.percent", values["percent"], minimum=0.0)
        _require(values["percent"] <= 100.0, f"{name}.percent cannot exceed 100.")

        _require_real(f"{name}.start_age", values["start_age"], minimum=70.5)
        _require(values["start_age"] <= 120.0, f"{name}.start_age cannot exceed 120.")

        end_age = values["end_age"]
        if end_age is not None:
            _require_real(f"{name}.end_age", end_age, minimum=70.5)
            _require(end_age <= 120.0, f"{name}.end_age cannot exceed 120.")
            _require(end_age >= values["start_age"], f"{name}.end_age must not precede start_age.")


def _validate_historical_magi(sim_config):
    historical_magi = getattr(sim_config, "historical_magi", None)
    _require(isinstance(historical_magi, dict), "sim_config.historical_magi must be a dictionary.")

    required_keys = {"two_years_prior", "one_year_prior"}
    _require_dict_keys("sim_config.historical_magi", historical_magi, required_keys)
    _require(
        set(historical_magi) == required_keys,
        "sim_config.historical_magi must contain exactly two_years_prior and one_year_prior.",
    )

    for key in required_keys:
        value = historical_magi[key]
        if value is not None:
            _require_real(f"sim_config.historical_magi.{key}", value, minimum=0.0)


def _validate_sim_config(sim_config):
    _require(sim_config is not None, "Simulation configuration is required.")

    _require_choice("sim_config.sim_type", getattr(sim_config, "sim_type", None), SIM_TYPES)
    _require_choice(
        "sim_config.sim_initial_allocation_mode",
        getattr(sim_config, "sim_initial_allocation_mode", None),
        INITIAL_ALLOCATION_MODES,
    )
    _require_choice("sim_config.inflation_mode", getattr(sim_config, "inflation_mode", None), PLOT_MODES)
    _require_choice("sim_config.results_mode", getattr(sim_config, "results_mode", None), SUBPLOT_MODES)
    _require_choice(
        "sim_config.risk_analysis_plot_style",
        getattr(sim_config, "risk_analysis_plot_style", None),
        MONTE_CARLO_PLOT_STYLES,
    )
    _require_choice(
        "sim_config.risk_analysis_mode",
        getattr(sim_config, "risk_analysis_mode", None),
        MONTE_CARLO_MODES,
    )
    _require_choice(
        "sim_config.historical_window_mode",
        getattr(sim_config, "historical_window_mode", None),
        HISTORICAL_WINDOW_MODES,
    )
    _require_choice(
        "sim_config.retirement_withdraw_mode",
        getattr(sim_config, "retirement_withdraw_mode", None),
        RETIREMENT_WITHDRAW_MODES,
    )
    _require_choice(
        "sim_config.sequence_risk_timing",
        getattr(sim_config, "sequence_risk_timing", None),
        SEQUENCE_RISK_TIMINGS,
    )
    _require_choice(
        "sim_config.sequence_risk_length",
        getattr(sim_config, "sequence_risk_length", None),
        SEQUENCE_RISK_LENGTHS,
    )
    _require_choice(
        "sim_config.sequence_risk_depth",
        getattr(sim_config, "sequence_risk_depth", None),
        SEQUENCE_RISK_DEPTHS,
    )
    _require_integer(
        "sim_config.sequence_risk_start_year_offset",
        getattr(sim_config, "sequence_risk_start_year_offset", None),
        minimum=0,
    )

    _require_integer("sim_config.start_year", getattr(sim_config, "start_year", None), strictly_positive=True)
    _require_integer(
        "sim_config.years_to_simulate",
        getattr(sim_config, "years_to_simulate", None),
        strictly_positive=True,
    )
    _require_integer("sim_config.num_sims", getattr(sim_config, "num_sims", None), strictly_positive=True)
    _require(sim_config.num_sims <= MAX_SIMULATIONS,
        f"Number of simulations must not exceed {MAX_SIMULATIONS:,}.")
    _require(
        isinstance(sim_config.market_period_selection, dict),
        "Market period selection must be a dictionary.",
    )

    _require_real("sim_config.inflation_delta", sim_config.inflation_delta)
    _require_real("sim_config.fund_expense", sim_config.fund_expense, minimum=0.0)

    inflation_rate = (
        sim_config.market_period_selection["statistics"]["inflation"]["geometric_mean"] / 100.0
        + sim_config.inflation_delta
    )

    _require_real("Inflation multiplier", 1.0 + inflation_rate, strictly_positive=True)

    _require_real(
        "sim_config.retirement_withdraw_pct",
        getattr(sim_config, "retirement_withdraw_pct", None),
        minimum=0.0,
    )
    _require_real(
        "sim_config.retirement_withdraw_dollars",
        getattr(sim_config, "retirement_withdraw_dollars", None),
        minimum=0.0,
    )
    _require_real(
        "sim_config.scenario_expense_multiplier",
        getattr(sim_config, "scenario_expense_multiplier", None),
        minimum=0.0,
    )

    _require_integer(
        "sim_config.historical_window_stride",
        getattr(sim_config, "historical_window_stride", None),
        strictly_positive=True,
    )

    for field in (
        "second_person_enabled",
        "irmaa_enabled",
        "include_realestate",
        "calculate_income_taxes",
        "calculate_payroll_taxes",
        "calculate_state_taxes",
        "use_fund_expenses",
        "use_correlated_returns",
        "include_rmd",
        "rebalance_every_year",
        "always_use_expense_mode",
        "sequence_risk_enabled",
    ):
        _require_bool(f"sim_config.{field}", getattr(sim_config, field, None))

    _require_choice(
        "sim_config.tax_filing_status",
        getattr(sim_config, "tax_filing_status", None),
        TAX_FILING_STATUSES,
    )
    if sim_config.second_person_enabled:
        _require(
            sim_config.tax_filing_status == "Married filing jointly",
            "Two-person simulations require Married filing jointly tax status.",
        )
    else:
        _require(
            sim_config.tax_filing_status == "Single",
            "Single-person simulations require Single tax status.",
        )
    _require_choice(
        "sim_config.state_of_residence",
        getattr(sim_config, "state_of_residence", None),
        US_STATE_CODES,
    )

    if sim_config.sim_initial_allocation_mode == "custom":
        stock = getattr(sim_config, "custom_stock", None)
        bonds = getattr(sim_config, "custom_bonds", None)
        cash = getattr(sim_config, "custom_cash", None)

        _require_real("sim_config.custom_stock", stock, minimum=0.0)
        _require_real("sim_config.custom_bonds", bonds, minimum=0.0)
        _require_real("sim_config.custom_cash", cash, minimum=0.0)

        _require(stock <= 1.0, "sim_config.custom_stock cannot exceed 1.0.")
        _require(bonds <= 1.0, "sim_config.custom_bonds cannot exceed 1.0.")
        _require(cash <= 1.0, "sim_config.custom_cash cannot exceed 1.0.")

        allocation_total = stock + bonds + cash
        _require(
            math.isclose(allocation_total, 1.0, rel_tol=0.0, abs_tol=1.0e-9),
            f"Custom asset allocation must total 1.0; current total is {allocation_total:.6f}.",
        )

    _validate_special_income_streams(sim_config)
    _validate_roth_flows(sim_config)
    _validate_qcd_settings(sim_config)
    _validate_historical_magi(sim_config)


def _validate_household(husband_portfolio, wife_portfolio, husband, wife, sim_config):
    _validate_person("husband", husband)
    _validate_portfolio("husband", husband_portfolio)

    if sim_config.second_person_enabled:
        _validate_person("wife", wife)
        _validate_portfolio("wife", wife_portfolio)


def validate_simulation_inputs(husband_portfolio, wife_portfolio, husband, wife, expenses, sim_config):
    """Validate the contract required by the WARPSimLab simulation core."""
    _validate_sim_config(sim_config)
    _validate_household(husband_portfolio, wife_portfolio, husband, wife, sim_config)
    _validate_expenses(expenses)