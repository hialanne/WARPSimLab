# statsCollector.py

import numpy as np

# ----------------------------
# Actual Stats Collector Function
# ----------------------------

def first_depletion_indices(assets):
    """Return the first depletion column per path, or the column count if never depleted."""
    depleted = np.zeros_like(assets, dtype=bool)
    depleted[:, 1:] = (assets[:, :-1] > 0.0) & (assets[:, 1:] <= 0.0)

    indices = np.argmax(depleted, axis=1)
    indices[~np.any(depleted, axis=1)] = assets.shape[1]
    return indices


def compute_depletion_statistics(total_assets, years):
    """Count each path once, when a previously positive portfolio reaches zero or below."""
    assets = np.asarray(total_assets, dtype=float)
    years = np.asarray(years, dtype=float)

    if assets.ndim != 2 or assets.size == 0:
        raise ValueError("Expected a nonempty 2D array of portfolio paths.")
    if years.shape != (assets.shape[1],):
        raise ValueError("Expected one year per portfolio path column.")
    if not np.isfinite(assets).all() or not np.isfinite(years).all():
        raise ValueError("Portfolio balances and years must be finite.")

    scenario_count = assets.shape[0]
    indices = first_depletion_indices(assets)
    depleted_paths = indices < assets.shape[1]
    depleted_count = int(np.count_nonzero(depleted_paths))
    survived_count = scenario_count - depleted_count

    earliest_year = median_year = latest_year = None
    if depleted_count:
        first_years = years[indices[depleted_paths]]
        earliest_year = int(np.min(first_years))
        median_year = float(np.median(first_years))
        latest_year = int(np.max(first_years))

    return {
        "scenario_count": scenario_count,
        "depleted_count": depleted_count,
        "depletion_percent": 100.0 * depleted_count / scenario_count,
        "survived_count": survived_count,
        "survival_percent": 100.0 * survived_count / scenario_count,
        "earliest_depletion_year": earliest_year,
        "median_depletion_year": median_year,
        "latest_depletion_year": latest_year,
    }
    

def compute_portfolio_statistics(total_results):
    """Calculate portfolio percentiles across simulation paths."""

    pct1  = np.percentile(total_results, 1 , axis=0)
    pct10 = np.percentile(total_results, 10, axis=0)
    pct20 = np.percentile(total_results, 20, axis=0)
    pct30 = np.percentile(total_results, 30, axis=0)
    pct40 = np.percentile(total_results, 40, axis=0)
    median = np.median(total_results, axis=0)
    pct60 = np.percentile(total_results, 60, axis=0)
    pct70 = np.percentile(total_results, 70, axis=0)
    pct80 = np.percentile(total_results, 80, axis=0)
    pct90 = np.percentile(total_results, 90, axis=0)
    pct99 = np.percentile(total_results, 99, axis=0)

    # Debug print
    # print('total_results: '+str(total_results)+' median: '+str(median)+' real_median: '+str(real_median)+'\n')

    return {
        'pct1':  pct1,
        'pct10': pct10,
        'pct20': pct20,
        'pct30': pct30,
        'pct40': pct40,
        'median': median,
        'pct60': pct60,
        'pct70': pct70,
        'pct80': pct80,
        'pct90': pct90,
        'pct99': pct99,
    }

def optional_stats(results, enabled=True):

    if not enabled or results is None:
        return None

    stats = compute_portfolio_statistics(results)
    return stats["median"]

