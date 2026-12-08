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
