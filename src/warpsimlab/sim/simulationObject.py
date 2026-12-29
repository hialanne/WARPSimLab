# simulationObject.py

from copy import deepcopy
from dataclasses import dataclass, field

import numpy as np


@dataclass(kw_only=True)
class SimulationConfig:
    # Required simulation inputs.

    start_year: int
    years_to_simulate: int
    num_sims: int
    fund_expense: float
    use_fund_expenses: bool
    inflation_mode: str
    results_mode: str
    include_rmd: bool
    calculate_income_taxes: bool
    calculate_payroll_taxes: bool
    tax_filing_status: str
    calculate_state_taxes: bool
    state_of_residence: str
    second_person_enabled: bool

    market_period_selection: dict

    # Optional investment and market assumptions.
    post_tax_equity_dividend_yield: float | None = None
    sim_initial_allocation_mode: str = "original-allocation"
    use_correlated_returns: bool = True
    custom_stock: float = 0.0
    custom_bonds: float = 0.0
    custom_cash: float = 1.0
    rebalance_every_year: bool = False
    include_realestate: bool = False

    # Simulation selection and historical market settings.
    sim_type: str | bool = False
    risk_analysis_plot_style: str = "fill"
    risk_analysis_mode: str = "monte_carlo"
    historical_asset_returns_file: str = "us_asset_returns.json"
    historical_inflation_file: str = "us_inflation.json"
    historical_window_mode: str = "rolling_overlapping_all"
    historical_window_start_year: int | None = None
    historical_window_stop_year: int | None = None
    historical_window_stride: int = 1

    # Tax, household and inflation settings.
    irmaa_enabled: bool = False
    historical_magi: dict | None = None
    special_income_streams: list | None = None
    roth_flows: list | None = None
    inflation_delta: float = 0.0

    # Retirement, withdrawals, and sequence-risk assumptions.
    retirement_withdraw_mode: str = "Off"
    retirement_withdraw_pct: float = 4.0
    retirement_withdraw_dollars: float = 0
    always_use_expense_mode: bool = True
    sequence_risk_enabled: bool = False
    sequence_risk_timing: str = "None"
    sequence_risk_start_year_offset: int = 0
    sequence_risk_length: str = "Medium"
    sequence_risk_depth: str = "Moderate"
    qcd_settings: dict | None = None

    # Scenario configuration and overlays.
    scenario_expense_multiplier: float = 1.0
    overlay_tax_impacts: bool = False
    overlay_fund_expense_impacts: bool = False
    overlay_household_expenses: bool = False
    overlay_profit_loss: bool = True
    overlay_retirement_age: bool = False
    use_snapshot_annotations: bool = False
    user_annotation_strings: list | None = None
    scenario_explorer_annotations: list | None = None

    # Presentation, output, and metadata.
    report_options: dict | None = None
    show_simulated_shortfall_rate: bool = True
    calculate_simulated_shortfall_rate: bool | None = None
    annotate_plots: bool = False
    constant_y_plots: bool = False
    output_csv: str = "None"
    csv_output_dir: str | None = None
    warpsimlab_version: str = "Unknown"
    loaded_data_file: str | None = None

    def __post_init__(self):
        # Tax and fund expense overlays require a deterministic projection.
        if self.results_mode == "risk_analysis":
            self.overlay_tax_impacts = False
            self.overlay_fund_expense_impacts = False

        if self.sim_initial_allocation_mode in (
            "none", "dont-rebalance", "maintain-current-allocation"
        ):
            self.sim_initial_allocation_mode = "original-allocation"

        if self.post_tax_equity_dividend_yield is None:
            self.post_tax_equity_dividend_yield = 0.015

        if self.calculate_simulated_shortfall_rate is None:
            self.calculate_simulated_shortfall_rate = self.show_simulated_shortfall_rate

        if self.historical_magi is None:
            self.historical_magi = {"two_years_prior": None, "one_year_prior": None}
        else:
            self.historical_magi = deepcopy(self.historical_magi)

        if self.special_income_streams is None:
            self.special_income_streams = []
        else:
            self.special_income_streams = deepcopy(self.special_income_streams)

        if self.roth_flows is None:
            self.roth_flows = []
        else:
            self.roth_flows = deepcopy(self.roth_flows)

        if self.qcd_settings is None:
            self.qcd_settings = {
                "husband": {
                    "enabled": False, "mode": "Fixed Amount", "amount": 0.0,
                    "percent": 0.0, "start_age": 70.5, "end_age": None,
                },
                "wife": {
                    "enabled": False, "mode": "Fixed Amount", "amount": 0.0,
                    "percent": 0.0, "start_age": 70.5, "end_age": None,
                },
            }
        else:
            self.qcd_settings = deepcopy(self.qcd_settings)

        if self.report_options is None:
            self.report_options = {}
        else:
            self.report_options = deepcopy(self.report_options)

        if self.user_annotation_strings is None:
            self.user_annotation_strings = []
        else:
            self.user_annotation_strings = deepcopy(self.user_annotation_strings)

        if self.scenario_explorer_annotations is None:
            self.scenario_explorer_annotations = []
        else:
            self.scenario_explorer_annotations = deepcopy(self.scenario_explorer_annotations)

        self.market_period_selection = deepcopy(self.market_period_selection)


@dataclass
class StateTaxIncome:
    """Owner amounts for one path and year. Household totals remain authoritative."""
    husband_adjusted_wages: float = 0.0
    wife_adjusted_wages: float = 0.0
    husband_gross_ss: float = 0.0
    wife_gross_ss: float = 0.0
    husband_pension: float = 0.0
    wife_pension: float = 0.0
    husband_annuity: float = 0.0
    wife_annuity: float = 0.0
    husband_taxable_special_income: float = 0.0
    wife_taxable_special_income: float = 0.0
    husband_bond_interest: float = 0.0
    wife_bond_interest: float = 0.0
    husband_cash_interest: float = 0.0
    wife_cash_interest: float = 0.0
    husband_qualified_dividends: float = 0.0
    wife_qualified_dividends: float = 0.0
    husband_traditional_distributions: float = 0.0
    wife_traditional_distributions: float = 0.0
    husband_roth_conversion: float = 0.0
    wife_roth_conversion: float = 0.0
    husband_taxable_hsa: float = 0.0
    wife_taxable_hsa: float = 0.0


@dataclass
class StateTaxDraw:
    """Taxable portion of one withdrawal, excluding RMDs already in annual income."""
    husband_traditional: float = 0.0
    wife_traditional: float = 0.0
    husband_hsa: float = 0.0
    wife_hsa: float = 0.0

    def assign_survivor(self, husband_alive, wife_alive):
        # A deceased owner's account may still hold funds after a surplus.
        if not husband_alive:
            self.wife_traditional += self.husband_traditional
            self.wife_hsa += self.husband_hsa
            self.husband_traditional = 0.0
            self.husband_hsa = 0.0
        elif not wife_alive:
            self.husband_traditional += self.wife_traditional
            self.husband_hsa += self.wife_hsa
            self.wife_traditional = 0.0
            self.wife_hsa = 0.0

    def add_to(self, income: StateTaxIncome):
        income.husband_traditional_distributions += self.husband_traditional
        income.wife_traditional_distributions += self.wife_traditional
        income.husband_taxable_hsa += self.husband_hsa
        income.wife_taxable_hsa += self.wife_hsa


@dataclass(frozen=True)
class StateTaxSelection:
    """One validated jurisdiction for a run. No path-specific values."""
    state: str
    rules: dict
    state_income_required: bool
    federal_agi_required: bool
    federal_standard_required: bool
    federal_liability_required: bool


@dataclass(frozen=True)
class StateTaxYear:
    """Owner pairs always follow husband, wife order, including survivor years."""
    state: str
    calendar_year: int
    filing: str
    ages: tuple[int, int]
    filers: tuple[bool, bool]
    alive: tuple[bool, bool]
    factor: float
    rules: dict
    state_income_required: bool


@dataclass
class RunContext:
    # Deterministic returns and constant inflation, as decimal fractions.
    deterministic_eq_return: float | None = None
    deterministic_bd_return: float | None = None
    deterministic_cs_return: float | None = None
    deterministic_re_return: float | None = None
    constant_inflation_rate: float | None = None

    # Monte Carlo preparation and RNG.
    mc_means: np.ndarray | None = None
    mc_std_devs: np.ndarray | None = None
    mc_cov_matrix: np.ndarray | None = None
    mc_cholesky: np.ndarray | None = None
    mc_rng: np.random.Generator | None = None
    mc_seed: int | None = None

    # Loaded market history and filtered window map.
    hist_years: np.ndarray | None = None
    hist_eq: np.ndarray | None = None
    hist_bd: np.ndarray | None = None
    hist_cs: np.ndarray | None = None
    hist_inflation: np.ndarray | None = None
    hist_window_start_indices: np.ndarray | None = None
    hist_num_windows: int = 0

    # Normalized execution assumptions, distinct from config inputs.
    post_tax_equity_dividend_yield_normalized: float | None = None

    # Path-independent tax and Medicare preparation.
    tax_base_year_anchor_factor: float | None = None
    constant_tax_inflation_factors: list | None = None
    constant_tax_year_cache: list | None = None
    state_tax_selection: StateTaxSelection | None = None
    medicare_base_year_anchor_factor: float | None = None

    # Path-independent RMD starting ages.
    husband_rmd_start_age: int | None = None
    wife_rmd_start_age: int | None = None

    # Scheduled Roth flow processing.
    roth_flows_active: bool = True
    zero_funded_roth_contributions: dict | None = None

    # Shared expense calculations for constant-inflation paths.
    constant_expense_year_cache: list | None = None

    # Shared employment contributions for constant-inflation paths.
    constant_contribution_year_cache: list | None = None

    # Shared Medicare calculations for constant-inflation paths.
    constant_medicare_cost_year_cache: list | None = None
    constant_irmaa_threshold_cache: dict | None = None

    constant_income_year_cache: list | None = None
    state_income_required: bool = False


@dataclass
class PathContext:
    # Window selected for this path before initializing inflation caches.
    active_historical_sim_index: int | None = None

    # Path-specific inflation and pension preparation.
    income_inflation_factors: list | np.ndarray | None = None
    expense_inflation_factors: list | np.ndarray | None = None
    inflation_factors: list | None = None
    husband_pension_factors: list | np.ndarray | None = None
    wife_pension_factors: list | np.ndarray | None = None
    medicare_inflation_factors: list | None = None

    # Path-specific tax and Roth state.
    tax_year_cache: list = field(default_factory=list)
    roth_inflation_factor_cache: dict = field(default_factory=dict)
    roth_scheduled_flows: list = field(default_factory=list)
    roth_active_years: list = field(default_factory=list)

    # Lazily captured retirement withdrawal state.
    ret_withdraw_base_dollars: float | None = None

    expense_year_cache: list = field(default_factory=list)
    contribution_year_cache: list = field(default_factory=list)

    medicare_cost_year_cache: list = field(default_factory=list)
    irmaa_threshold_cache: dict = field(default_factory=dict)

    income_year_cache: list = field(default_factory=list)

@dataclass
class SimData:
    config: SimulationConfig
    run: RunContext
    path: PathContext


@dataclass(slots=True)
class YearResult:
    income: dict | None = None
    gross_income: float = 0.0
    net_income: float = 0.0
    net_profit: float = 0.0
    net_income_husband: float = 0.0
    net_income_wife: float = 0.0

    total_tax: float = 0.0
    federal_marginal_rate: float = 0.0
    taxable_ordinary_income: float = 0.0
    taxable_social_security: float = 0.0
    federal_agi: float = 0.0
    federal_bracket_lower_threshold: float = 0.0
    federal_bracket_upper_threshold: float = 0.0
    federal_ordinary_tax: float = 0.0
    federal_qualified_dividend_tax: float = 0.0
    state_income_tax: float = 0.0

    payroll_tax: float = 0.0
    social_security_payroll_tax: float = 0.0
    medicare_tax: float = 0.0
    additional_medicare_tax: float = 0.0

    medicare_cost_husband: float = 0.0
    medicare_cost_wife: float = 0.0
    medicare_cost: float = 0.0
    magi: float = 0.0

    irmaa_husband: float = 0.0
    irmaa_wife: float = 0.0
    irmaa: float = 0.0
    irmaa_lookback_magi: float | None = None
    irmaa_lookback_available: bool = False

    expense_amt: float = 0.0
    uncovered_expense: float = 0.0
    funding_gap: float = 0.0
    scheduled_withdrawal: float = 0.0
    reinvested_rmd: float = 0.0
    cash_flow_shortfall: float = 0.0

    rmd_h: float = 0.0
    rmd_w: float = 0.0

    qcd_h: float = 0.0
    qcd_w: float = 0.0
    qcd_rmd_offset_h: float = 0.0
    qcd_rmd_offset_w: float = 0.0
    taxable_rmd_h: float = 0.0
    taxable_rmd_w: float = 0.0

    pre_tax_withdrawal: float = 0.0
    wd_roth: float = 0.0
    wd_hsa: float = 0.0
    qualified_hsa_withdrawal: float = 0.0
    taxable_hsa_withdrawal: float = 0.0
    emergency_pre_tax_used: float = 0.0

    ira_401k: float = 0.0
    employee_401k_total: float = 0.0
    hsa_employee_total: float = 0.0
    hsa_employer_total: float = 0.0
    hsa_total_contributions: float = 0.0

    funded_roth_contributions: dict | None = None
    roth_conversion_total: float = 0.0

    bond_interest: float = 0.0
    cash_interest: float = 0.0
    qualified_equity_distributions: float = 0.0

    fund_expenses: float = 0.0
    savings_deposits: float = 0.0
    portfolio_withdrawals: float = 0.0

    final_tax_delta: float = 0.0
    final_tax_delta_deducted: float = 0.0
    final_tax_delta_uncovered: float = 0.0