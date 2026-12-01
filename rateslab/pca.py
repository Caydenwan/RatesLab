"""Principal components of daily Treasury yield changes."""
from __future__ import annotations

import numpy as np
import pandas as pd

PCA_TENORS = ['3M', '1Y', '2Y', '3Y', '5Y', '7Y', '10Y', '20Y']   # 20Y rather than 30Y: no 2002-2006 gap


def daily_changes_bp(par: pd.DataFrame, cols=PCA_TENORS) -> pd.DataFrame:
    return (par[cols].dropna().diff().dropna() * 1e4)


def pca(changes: pd.DataFrame | np.ndarray, k: int = 3) -> dict:
    """Eigen-decomposition of the covariance of yield changes. Signs are fixed so that PC1 is a
    rise in all yields, PC2 a rise in long yields relative to short ones (steepening) and PC3 a
    rise in the belly relative to the wings."""
    x = np.asarray(changes, float)
    x = x - x.mean(axis=0)
    cov = np.cov(x, rowvar=False)
    vals, vecs = np.linalg.eigh(cov)
    order = np.argsort(vals)[::-1]
    vals, vecs = vals[order], vecs[:, order]
    n = vecs.shape[0]
    if vecs[:, 0].sum() < 0:
        vecs[:, 0] *= -1
    if vecs[-1, 1] - vecs[0, 1] < 0:
        vecs[:, 1] *= -1
    mid = slice(n // 3, 2 * n // 3 + 1)
    if vecs[mid, 2].mean() - (vecs[0, 2] + vecs[-1, 2]) / 2 < 0:
        vecs[:, 2] *= -1
    return {'explained': vals[:k] / vals.sum(), 'loadings': vecs[:, :k], 'vol_bp': np.sqrt(vals[:k]),
            'total_var': float(vals.sum())}


def rolling_explained(changes: pd.DataFrame, window: int = 250, step: int = 21) -> pd.DataFrame:
    rows = []
    for end in range(window, len(changes) + 1, step):
        p = pca(changes.iloc[end - window:end])
        rows.append({'date': changes.index[end - 1], 'pc1': p['explained'][0], 'pc2': p['explained'][1],
                     'pc3': p['explained'][2]})
    return pd.DataFrame(rows).set_index('date')
