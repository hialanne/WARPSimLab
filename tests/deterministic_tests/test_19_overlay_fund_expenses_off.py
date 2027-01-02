import numpy as np

from src.warpsimlab.sim import simulation


def test_overlay_fund_expenses_off_attaches_series_and_exceeds_baseline(monkeypatch, scenario_builders):
    monkeypatch.setattr(
        simulation,
        "validate_simulation_inputs",
        lambda *args, **kwargs: None,
        raising=True,
    )

    years_to_simulate = 3
    baseline_total_assets = np.array([[100.0, 99.0, 98.0, 97.0]])
    overlay_total_assets = np.array([[100.0, 100.5, 101.0, 101.5]])

    calls = []

    def fake_simulate_yearly_portfolios(
        husband_portfolio,
        wife_portfolio,
        husband,
        wife,
        expenses,
        sim_config,
        num_sims,
        balances_only=False,
    ):
        calls.append(balances_only)

        zeros = np.zeros((1, years_to_simulate + 1))

        results = {
            "year": np.array([[2030.0, 2031.0, 2032.0, 2033.0]]),
            "effective_years": years_to_simulate,
            "total_assets": baseline_total_assets.copy(),
            "pre_tax_assets": np.array([[55.0, 54.0, 53.0, 52.0]]),
            "post_tax_assets": np.array([[45.0, 45.0, 45.0, 45.0]]),
            "pre_tax_equity": zeros.copy(),
            "pre_tax_bonds": zeros.copy(),
            "pre_tax_cash": zeros.copy(),

            "post_tax_equity": zeros.copy(),
            "post_tax_bonds": zeros.copy(),
            "post_tax_cash": zeros.copy(),

            "roth_equity": zeros.copy(),
            "roth_bonds": zeros.copy(),
            "roth_cash": zeros.copy(),

            "roth_assets": zeros.copy(),
            "hsa_equity": zeros.copy(),
            "hsa_bonds": zeros.copy(),
            "hsa_cash": zeros.copy(),
            "hsa_assets": zeros.copy(),
            "cash": np.array([[5.0, 5.0, 5.0, 5.0]]),
            "bonds": np.array([[15.0, 15.0, 15.0, 15.0]]),
            "real_estate": zeros.copy(),
            "gross_income": np.array([[30.0, 30.0, 30.0, 30.0]]),
            "net_income": np.array([[27.0, 27.0, 27.0, 27.0]]),
            "net_profit": np.array([[2.0, 2.0, 2.0, 2.0]]),
            "cash_flow_shortfall": zeros.copy(),
            "funding_gap": zeros.copy(),
            "scheduled_withdrawal": zeros.copy(),
            "reinvested_rmd": zeros.copy(),
            "taxable_special_income": zeros.copy(),
            "investment_gains": zeros.copy(),
            "portfolio_deposits": zeros.copy(),
            "portfolio_withdrawals": zeros.copy(),
            "qcd_husband": zeros.copy(),
            "qcd_rmd_offset_husband": zeros.copy(),
            "taxable_rmd_husband": zeros.copy(),
            "qcd_wife": zeros.copy(),
            "qcd_rmd_offset_wife": zeros.copy(),
            "taxable_rmd_wife": zeros.copy(),
            "rmd_husband": zeros.copy(),
            "rmd_wife": zeros.copy(),
            "taxes": np.array([[3.0, 3.0, 3.0, 3.0]]),
            "payroll_tax": zeros.copy(),
            "social_security_payroll_tax": zeros.copy(),
            "medicare_tax": zeros.copy(),
            "additional_medicare_tax": zeros.copy(),
            "medicare_cost_husband": zeros.copy(),
            "medicare_cost_wife": zeros.copy(),
            "medicare_cost": zeros.copy(),
            "magi": zeros.copy(),
            "taxable_social_security": zeros.copy(),
            "federal_agi": zeros.copy(),
            "irmaa_husband": zeros.copy(),
            "irmaa_wife": zeros.copy(),
            "irmaa": zeros.copy(),
            "irmaa_lookback_magi": zeros.copy(),
            "irmaa_lookback_available": np.zeros_like(zeros, dtype=bool),
            "tax_bracket": np.array([[0.24, 0.24, 0.24, 0.24]]),
            "taxable_ordinary_income": zeros.copy(),
            "federal_bracket_lower_threshold": zeros.copy(),
            "federal_bracket_upper_threshold": zeros.copy(),
            "federal_ordinary_tax": zeros.copy(),
            "federal_qualified_dividend_tax": zeros.copy(),
            "state_income_tax": zeros.copy(),
            "emergency_pre_tax_used": zeros.copy(),
            "final_tax_delta": zeros.copy(),
            "final_tax_delta_deducted": zeros.copy(),
            "final_tax_delta_uncovered": zeros.copy(),
            "pre_tax_withdrawals": zeros.copy(),
            "roth_withdrawals": zeros.copy(),
            "hsa_withdrawals": zeros.copy(),
            "hsa_qualified_withdrawals": zeros.copy(),
            "hsa_taxable_withdrawals": zeros.copy(),
            "expense_amt": np.array([[25.0, 25.0, 25.0, 25.0]]),
            "ira_401k": zeros.copy(),
            "employee_401k_contributions": zeros.copy(),
            "hsa_employee_contributions": zeros.copy(),
            "hsa_employer_contributions": zeros.copy(),
            "hsa_total_contributions": zeros.copy(),
            "roth_ira_contributions": zeros.copy(),
            "roth_workplace_contributions": zeros.copy(),
            "roth_conversions": zeros.copy(),
            "roth_total_flows": zeros.copy(),
            "fund_expenses": np.array([[1.0, 1.0, 1.0, 1.0]]),
            "husband_alive": np.ones_like(zeros, dtype=bool),
            "wife_alive": np.ones_like(zeros, dtype=bool),
            "husband_death_event": np.zeros_like(zeros, dtype=bool),
            "wife_death_event": np.zeros_like(zeros, dtype=bool),
            "survivor_state": np.zeros_like(zeros, dtype=bool),
            "survivor_expense_factor": np.ones_like(zeros),
            "filing_status_single": np.zeros_like(zeros, dtype=bool),
            "terminal_year": np.array([-1], dtype=int),
            "effective_end_index": np.array([years_to_simulate], dtype=int),
            "breakdown_by_class": {
                "work": np.array([[30.0, 30.0, 30.0, 30.0]]),
                "pension": zeros.copy(),
                "annuity": zeros.copy(),
                "ss": zeros.copy(),
                "rmd": zeros.copy(),
                "withdrawal": zeros.copy(),
                "tax_funding_withdrawal": zeros.copy(),
                "bond_interest": zeros.copy(),
                "cash_interest": zeros.copy(),
                "qualified_equity_distributions": zeros.copy(),
                "special_income": zeros.copy(),
            },
        }

        if num_sims == 1 and sim_config.use_fund_expenses is False:
            results["total_assets"] = overlay_total_assets.copy()

        return results

    monkeypatch.setattr(simulation, "simulate_yearly_portfolios", fake_simulate_yearly_portfolios)

    sim_config = scenario_builders.make_config()
    sim_config.years_to_simulate = years_to_simulate
    sim_config.inflation_rate = 0.0
    sim_config.num_sims = 10
    sim_config.results_mode = "default"
    sim_config.include_realestate = False
    sim_config.overlay_tax_impacts = False
    sim_config.overlay_fund_expense_impacts = True
    sim_config.calculate_income_taxes = True
    sim_config.use_fund_expenses = True
    sim_config.calculate_simulated_shortfall_rate = False
    sim_config.show_simulated_shortfall_rate = False

    result = simulation.run_pipeline(
        husband_portfolio=None,
        wife_portfolio=None,
        husband=None,
        wife=None,
        expenses=None,
        sim_config=sim_config,
    )

    plot_data = result["portfolio_plot_data"]
    baseline = plot_data.percentiles["median"]

    assert hasattr(plot_data, "median_without_fund_expenses")
    assert plot_data.median_without_fund_expenses is not None
    np.testing.assert_allclose(plot_data.median_without_fund_expenses, overlay_total_assets[0])
    assert np.all(plot_data.median_without_fund_expenses >= baseline)
    assert np.any(plot_data.median_without_fund_expenses > baseline)

    # The baseline retains full results; overlays collect balances only.
    assert calls == [False, True]

    assert sim_config.calculate_income_taxes is True
    assert sim_config.use_fund_expenses is True