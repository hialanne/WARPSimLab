# taxFundingEngine.py

from math import isfinite
from typing import NamedTuple

from src.warpsimlab.sim.simulationObject import StateTaxDraw

from . import portfolioEngine, taxEngine

TAX_FUNDING_TOLERANCE = 1.0
MAX_TAX_FUNDING_ITERATIONS = 100
CYCLE_MATCH_TOLERANCE = 1e-7


class TaxFundingResult(NamedTuple):
    withdrawal: float
    taxable_withdrawal: float
    tax_result: tuple
    residual: float
    insufficient_assets: bool


class FundingOwnership(NamedTuple):
    """Remaining first-owner balances. Household balances supply the denominators."""
    husband_pre: float
    husband_hsa: float
    husband_alive: bool
    wife_alive: bool

    def allocate(self, traditional, hsa, balances):
        draw = StateTaxDraw()
        draw.husband_traditional, draw.wife_traditional = portfolioEngine.split_taxable_draw(
            traditional, self.husband_pre, balances[1])
        draw.husband_hsa, draw.wife_hsa = portfolioEngine.split_taxable_draw(
            hsa, self.husband_hsa, balances[3])
        draw.assign_survivor(self.husband_alive, self.wife_alive)
        return draw


def _taxable_parts(withdrawal, post_tax, pre_tax, hsa_start, hsa):
    """Overlap with the traditional and HSA intervals in withdrawal order."""
    traditional = withdrawal - post_tax
    taxable_hsa = 0.0
    if traditional < 0.0:
        traditional = 0.0
    elif traditional > pre_tax:
        traditional = pre_tax
        if hsa > 0.0 and withdrawal > hsa_start:
            taxable_hsa = min(hsa, withdrawal - hsa_start)
    return traditional, taxable_hsa


def reconcile_funding_draw(funding, actual_taxable, balances, ownership, actual_draw, state_income):
    """Apply only the real draw. A different allocation requires a fresh tax calculation."""
    total_matches = actual_taxable == funding.taxable_withdrawal
    if ownership is None:
        return total_matches

    post_tax, pre_tax, roth, hsa, _ = balances
    traditional, taxable_hsa = _taxable_parts(
        funding.withdrawal, post_tax, pre_tax, post_tax + pre_tax + roth, hsa)
    predicted = ownership.allocate(traditional, taxable_hsa, balances)
    actual_draw.assign_survivor(ownership.husband_alive, ownership.wife_alive)
    actual_draw.add_to(state_income)
    return total_matches and actual_draw == predicted


class TaxFundingConvergenceError(RuntimeError):
    pass


def get_household_funding_balances(h_port, w_port, second_person_enabled):
    post_tax = h_port.total_value_post
    pre_tax = h_port.total_value_pre
    roth = h_port.total_value_roth
    hsa = h_port.total_value_hsa
    real_estate = h_port.re_post

    if second_person_enabled:
        post_tax += w_port.total_value_post
        pre_tax += w_port.total_value_pre
        roth += w_port.total_value_roth
        hsa += w_port.total_value_hsa
        real_estate += w_port.re_post

    return post_tax, pre_tax, roth, hsa, real_estate


def solve_tax_funding(tax_shortfall, balances, initial_tax_result,
                      initial_ordinary_income, qualified_equity_distributions,
                      year_cache, sim_config, run_context,
                      gross_social_security, tax_exempt_interest, *,
                      state_income=None, ownership=None):
    """
    Solve additional tax funding without modifying either portfolio.

    balances:
        Available household assets in withdrawal order.

    initial_tax_result:
        Tax engine result before additional tax funding.

    Both tax results must exclude payroll tax, which cannot change
    as a result of additional portfolio withdrawals.

    residual:
        Positive means unpaid tax.
        Negative means excess cash.
    """

    if tax_shortfall <= 0.0:
        return TaxFundingResult(0.0, 0.0, initial_tax_result, 0.0, False)

    if (state_income is None) != (ownership is None):
        raise ValueError("State income and funding ownership must be supplied together.")

    post_tax, pre_tax, roth, hsa, real_estate = balances

    # A withdrawal consumes each account in withdrawal order.
    # These fixed boundaries locate the two taxable intervals
    # within the gross withdrawal amount.

    pre_tax_start = post_tax
    hsa_start = post_tax + pre_tax + roth
    total_available = hsa_start + hsa + real_estate

    if total_available <= 0.0:
        return TaxFundingResult(0.0, 0.0, initial_tax_result, tax_shortfall, True)

    initial_tax = initial_tax_result[3]
    last_taxable = 0.0
    last_draw = None
    last_tax_result = initial_tax_result

    first_tax = None
    fallback = None
    trials = []
    withdrawal = tax_shortfall

    if withdrawal > total_available:
        withdrawal = total_available

    for iteration in range(MAX_TAX_FUNDING_ITERATIONS):

        traditional, taxable_hsa = _taxable_parts(
            withdrawal, pre_tax_start, pre_tax, hsa_start, hsa)
        taxable = traditional + taxable_hsa

        trial_draw = None
        if ownership is not None and taxable > 0.0:
            trial_draw = ownership.allocate(traditional, taxable_hsa, balances)

        # The baseline is fixed for this solve. Both taxable sources and owners
        # must match before reusing a trial across a nontaxable interval.
        if taxable == 0.0:
            tax_result = initial_tax_result
        elif taxable == last_taxable and trial_draw == last_draw:
            tax_result = last_tax_result
        else:
            tax_result = taxEngine.calculate_total_income_tax_split(
                initial_ordinary_income + taxable, qualified_equity_distributions,
                year_cache, sim_config, run_context,
                gross_social_security=gross_social_security,
                tax_exempt_interest=tax_exempt_interest,
                state_income=state_income, trial_draw=trial_draw)

            last_taxable = taxable
            last_draw = trial_draw
            last_tax_result = tax_result

        # Let:
        #   W = additional gross withdrawal
        #   D = original tax funding shortfall
        #   I = initial ordinary income
        #   T = total income tax function
        #
        # The withdrawal must fund the original shortfall plus
        # any additional taxes generated by itself:
        #
        # W = D + T(I + taxable) - T(I)
        #
        # Subtract W to obtain the remaining cash requirement.
        # A positive residual means additional cash is needed.
        # A negative residual means too much cash was withdrawn.

        residual = tax_shortfall + (tax_result[3] - initial_tax) - withdrawal

        if not isfinite(residual):
            raise TaxFundingConvergenceError("Nonfinite tax funding residual")

        # Asset exhaustion is a genuine financial shortfall,
        # not numerical convergence.

        if withdrawal == total_available and residual > 0.0:
            return TaxFundingResult(withdrawal, taxable, tax_result, residual, True)

        # Accept convergence within the symmetric funding tolerance.
        # Small positive and negative residuals are permitted.
        # Asset exhaustion is handled separately above.

        if -TAX_FUNDING_TOLERANCE <= residual <= TAX_FUNDING_TOLERANCE:
            return TaxFundingResult(withdrawal, taxable, tax_result, residual, False)

        # A missed secant probe never enters fixed-point cycle history.
        if fallback is not None:
            withdrawal = fallback
            fallback = None
            if withdrawal < 0.0:
                withdrawal = 0.0
            elif withdrawal > total_available:
                withdrawal = total_available
            continue

        if iteration == 0:

            # Geometric extrapolation:
            #
            # If each additional dollar withdrawn creates r dollars
            # of tax, funding a liability D requires:
            #
            # D + D*r + D*r*r + D*r*r*r + ...
            #
            # For 0 <= r < 1, this infinite geometric series
            # converges to:
            #
            # W = D / (1 - r)
            #
            # Estimate r from the actual tax change per gross
            # dollar withdrawn.
            #
            # Tax bracket changes and account transitions may make
            # this estimate inaccurate. Therefore, always evaluate
            # the predicted withdrawal on the next pass.

            rate = (tax_result[3] - initial_tax) / withdrawal

            if 0.0 <= rate < 1.0:
                if post_tax < withdrawal < post_tax + pre_tax:
                    first_tax = tax_result[3]
                withdrawal = tax_shortfall / (1.0 - rate)

                if withdrawal > total_available:
                    withdrawal = total_available

                continue

        # Keep the fixed-point history separate from speculative steps.
        for index, previous in enumerate(trials):
            if abs(previous.withdrawal - withdrawal) > CYCLE_MATCH_TOLERANCE:
                continue
            if abs(previous.residual - residual) > CYCLE_MATCH_TOLERANCE:
                continue

            cycle = trials[index:]
            funded = None
            for candidate in cycle:
                if candidate.residual > 0.0:
                    continue
                if funded is None or candidate.withdrawal < funded.withdrawal:
                    funded = candidate

            # A larger draw can trigger a credit. Require a material tax drop
            # from a smaller, underfunded draw before accepting excess cash.
            if funded is not None:
                for candidate in cycle:
                    if candidate.residual <= 0.0 or candidate.withdrawal >= funded.withdrawal:
                        continue
                    tax_drop = candidate.tax_result[3] - funded.tax_result[3]
                    if tax_drop > TAX_FUNDING_TOLERANCE:
                        return funded

            raise TaxFundingConvergenceError("Funding cycle without a qualifying tax drop")

        trials.append(TaxFundingResult(withdrawal, taxable, tax_result, residual, False))

        # Try one secant step inside the traditional account only.
        # Limit the correction to less than twice the fixed-point step.
        if (iteration == 1 and first_tax is not None and
                withdrawal < post_tax + pre_tax):
            step = withdrawal - tax_shortfall
            tax_change = tax_result[3] - first_tax
            if 0.0 < tax_change < 0.5 * step:
                candidate = withdrawal + residual / (1.0 - tax_change / step)
                if post_tax < candidate < post_tax + pre_tax:
                    fallback = withdrawal + residual
                    withdrawal = candidate
                    continue

        # Fixed-point iteration fallback.
        #
        # The next withdrawal equals the original shortfall plus
        # the incremental taxes calculated at the current trial
        # withdrawal.
        #
        # Adding the signed residual increases an underprediction
        # or decreases an overprediction.
        #
        # This converges when the marginal tax generated per gross
        # dollar withdrawn remains below 100%.

        withdrawal += residual

        if withdrawal < 0.0:
            withdrawal = 0.0
        elif withdrawal > total_available:
            withdrawal = total_available

    raise TaxFundingConvergenceError(
        "Tax funding did not converge: shortfall=%r, last residual=%r"
        % (tax_shortfall, residual))