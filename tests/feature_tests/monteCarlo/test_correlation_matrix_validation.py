"""Correlation validation for user-supplied saved market assumptions.

The former engine-level validate_correlation_matrix was removed with runtime validation of bundled data;
saved financial-file assumptions are validated by validate_saved_market_period_selection instead.
"""

import numpy as np
import pytest

from src.warpsimlab.utils.market_statistics import MARKET_SERIES, MarketStatistics, validate_saved_market_period_selection
from tests.architectural_helpers import make_market_period_selection


def selection_with_matrix(matrix):
    selection = make_market_period_selection(equities=7.0, bonds=3.0, cash=1.0, real_estate=4.0, inflation=2.5)
    selection["correlation"]["matrix"] = matrix
    return selection


def test_valid_controlled_and_bundled_correlations_are_accepted():
    matrix = [[1.0, -0.2, 0.0, 0.55, 0.1], [-0.2, 1.0, 0.2, 0.1, 0.0], [0.0, 0.2, 1.0, 0.05, 0.3],
              [0.55, 0.1, 0.05, 1.0, 0.0], [0.1, 0.0, 0.3, 0.0, 1.0]]
    selection = selection_with_matrix(matrix)
    assert validate_saved_market_period_selection(selection) is selection

    statistics = MarketStatistics()
    validate_saved_market_period_selection(statistics.calculate_effective_statistics(statistics.default_preset))


@pytest.mark.parametrize("matrix", [np.eye(4).tolist(), np.eye(6).tolist(), [[1.0, 0.0, 0.0, 0.0, 0.0]] * 4 + [[1.0, 0.0, 0.0, 0.0]]])
def test_wrong_dimensions_are_rejected(matrix):
    with pytest.raises(ValueError, match="dimensions"):
        validate_saved_market_period_selection(selection_with_matrix(matrix))


def test_non_symmetric_matrix_is_rejected():
    matrix = np.eye(5)
    matrix[0, 1] = 0.2
    matrix[1, 0] = 0.1
    with pytest.raises(ValueError, match="symmetric"):
        validate_saved_market_period_selection(selection_with_matrix(matrix.tolist()))


def test_bad_diagonal_is_rejected():
    matrix = np.eye(5)
    matrix[2, 2] = 0.9
    with pytest.raises(ValueError, match="diagonal"):
        validate_saved_market_period_selection(selection_with_matrix(matrix.tolist()))


def test_out_of_range_entries_are_rejected():
    matrix = np.eye(5)
    matrix[0, 1] = 1.2
    matrix[1, 0] = 1.2
    with pytest.raises(ValueError, match="out of range"):
        validate_saved_market_period_selection(selection_with_matrix(matrix.tolist()))


def test_non_finite_entries_are_rejected():
    matrix = np.eye(5)
    matrix[0, 1] = np.nan
    matrix[1, 0] = np.nan
    with pytest.raises(ValueError, match="correlation coefficient"):
        validate_saved_market_period_selection(selection_with_matrix(matrix.tolist()))


def test_not_positive_definite_matrix_is_rejected():
    matrix = np.full((5, 5), -0.9)
    np.fill_diagonal(matrix, 1.0)
    # Independent confirmation that the matrix has a negative eigenvalue.
    assert np.min(np.linalg.eigvalsh(matrix)) < 0.0
    with pytest.raises(ValueError, match="positive definite"):
        validate_saved_market_period_selection(selection_with_matrix(matrix.tolist()))


def test_series_order_must_match_market_series():
    selection = make_market_period_selection()
    order = list(MARKET_SERIES)
    order[0], order[1] = order[1], order[0]
    selection["correlation"]["series_order"] = order
    with pytest.raises(ValueError, match="series order"):
        validate_saved_market_period_selection(selection)
