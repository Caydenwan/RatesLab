"""The diagnostics rebuild hedges from cached exposures; the baseline must match hedging.run."""
from pathlib import Path

import numpy as np
import pytest

from rateslab import hedge_diagnostics, hedging
from rateslab.treasury import load

DATA = Path(__file__).resolve().parents[1] / 'data'


@pytest.mark.skipif(not any(DATA.glob('*.csv')), reason='needs the Treasury data file')
def test_baseline_matches_published_pca_hedge():
    par = load().iloc[-900:]
    pnl, _ = hedge_diagnostics.run(par)
    ref = hedging.run(par)
    assert np.allclose(pnl['pca3_750'].to_numpy(), ref['pca'].to_numpy(), atol=1e-4)
    assert np.allclose(pnl['key_rate'].to_numpy(), ref['key_rate'].to_numpy(), atol=1e-4)
    assert np.allclose(pnl['unhedged'].to_numpy(), ref['unhedged'].to_numpy(), atol=1e-6)


@pytest.mark.skipif(not any(DATA.glob('*.csv')), reason='needs the Treasury data file')
def test_min_variance_matches_published_run():
    par = load().iloc[-900:]
    pnl, _ = hedge_diagnostics.run(par)
    ref = hedging.run(par)
    assert np.allclose(pnl['min_var_750'].to_numpy(), ref['min_var'].to_numpy(), atol=1e-4)


def test_min_variance_beats_any_hedge_in_its_own_metric():
    rng = np.random.default_rng(0)
    A = rng.normal(size=(8, 8)); cov = A @ A.T
    G, g = rng.normal(size=(8, 4)), rng.normal(size=8)
    h = hedging.min_variance(g, G, cov)
    best = (g + G @ h) @ cov @ (g + G @ h)
    for _ in range(200):
        x = h + rng.normal(scale=.1, size=4)
        assert (g + G @ x) @ cov @ (g + G @ x) >= best - 1e-9


def test_learned_correction_recovers_a_known_hedge_error():
    rng = np.random.default_rng(1)
    X = rng.normal(size=(750, 4))
    true = np.array([.3, -.2, .1, .05])
    resid = -X @ true + rng.normal(scale=.01, size=750)
    dh, lam = hedging.learned_correction(resid, X)
    assert np.allclose(dh, true, atol=.02)
