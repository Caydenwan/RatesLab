"""Out-of-sample hedge test on real Treasury curve moves.

Every day t:
  1. Build today's curve (bootstrap of the par yields).
  2. The book is a $100 million, 20-year level-payment fixed-rate loan pool (mortgage-like).
     Hedge instruments are par Treasuries at 2, 5, 10 and 20 years, issued today at today's
     par coupon.
  3. Choose hedge notionals using only information available at t:
       dv01      one 10-year bond, matching parallel DV01
       key_rate  four bonds, matching key-rate DV01 at 2, 5, 10, 20 years (exact solve)
       pca       four bonds, matching exposure to the first three principal components
                 estimated on the previous 750 days of yield changes (minimum-norm solve)
       min_var   four bonds, minimising the variance of the hedged book's P&L under the full
                 covariance of yield changes over the same 750 days
       kr_learned  key rates plus a correction learned from realised P&L: a ridge regression of
                 the key-rate-hedged P&L on the four bonds' P&L over the previous 750 days,
                 penalty chosen on the last 250 of them (decision-focused learning: the model is
                 fitted to the hedging loss itself, not to a forecast of yields)
  4. Revalue the same cash flows on tomorrow's curve. The day's P&L is pure curve move: no
     carry, roll-down or ageing, so the test isolates how well each hedge neutralises the
     actual shape of the move.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .curves import bootstrap_par
from .pca import PCA_TENORS, pca
from .risk import BP, CashFlows, amortizing_loan, from_loadings, key_rate, par_bond, parallel
from .treasury import TENORS

HEDGE_TENORS = (2.0, 5.0, 10.0, 20.0)
KEY_KNOTS = HEDGE_TENORS
NOTIONAL = 100e6
PCA_WINDOW = 750
PCA_REFIT = 21
METHODS = ('unhedged', 'dv01', 'key_rate', 'pca', 'min_var', 'kr_learned')
METHOD_NAMES = {'unhedged': 'Unhedged', 'dv01': 'Parallel DV01 (10Y only)', 'key_rate': 'Key-rate DV01 (2/5/10/20Y)',
                'pca': 'PCA, 3 factors (2/5/10/20Y)', 'min_var': 'Min-variance, full covariance (2/5/10/20Y)',
                'kr_learned': 'Key rates + learned correction (2/5/10/20Y)'}
RIDGE_GRID = (1e-3, 1e-2, 1e-1, 1.0, 10.0, 100.0)
RIDGE_VALIDATION = 250


def learned_correction(resid: np.ndarray, inst_pnl: np.ndarray) -> tuple[np.ndarray, float]:
    """Ridge correction dh minimising sum (resid + inst_pnl @ dh)^2 + lam * s * |dh|^2, where resid is the
    key-rate-hedged P&L and s scales the penalty to the data. lam is chosen on the last RIDGE_VALIDATION days."""
    k = inst_pnl.shape[1]
    tr, va = slice(0, -RIDGE_VALIDATION), slice(-RIDGE_VALIDATION, None)
    A = inst_pnl[tr].T @ inst_pnl[tr]
    scale = np.trace(A) / k
    best = min(RIDGE_GRID, key=lambda lam: np.mean((resid[va] + inst_pnl[va] @ np.linalg.solve(A + lam * scale * np.eye(k), -inst_pnl[tr].T @ resid[tr])) ** 2))
    A = inst_pnl.T @ inst_pnl
    return np.linalg.solve(A + best * np.trace(A) / k * np.eye(k), -inst_pnl.T @ resid), best


def book() -> CashFlows:
    return amortizing_loan(NOTIONAL, 0.05, 20.0)


def curves_by_day(par: pd.DataFrame) -> list:
    tenors = np.array([TENORS[c] for c in par.columns])
    return [bootstrap_par(tenors, row) for row in par.to_numpy()]


def tenor_exposures(curve, b: CashFlows, inst: list[CashFlows]) -> tuple[np.ndarray, np.ndarray]:
    """Exposure of the book (vector) and of each instrument (matrix, tenors x instruments) to a 1bp
    move at each PCA tenor, interpolated linearly between tenors. Exposure is linear in the shift,
    so any shift shape defined at these tenors is a weighted sum of these columns."""
    tenors = [TENORS[c] for c in PCA_TENORS]
    units = [from_loadings(tenors, np.eye(len(tenors))[j]) for j in range(len(tenors))]
    G = np.array([[x.exposure(curve, s) for x in inst] for s in units])
    g = np.array([b.exposure(curve, s) for s in units])
    return g, G


def min_variance(g: np.ndarray, G: np.ndarray, cov: np.ndarray) -> np.ndarray:
    """Hedge notionals minimising (g + G h)' cov (g + G h): the variance of the hedged book's P&L."""
    return -np.linalg.solve(G.T @ cov @ G, G.T @ cov @ g)


def hedge_ratios(curve, b: CashFlows, inst: list[CashFlows], pca_loadings=None, cov=None) -> dict:
    out = {'unhedged': np.zeros(len(inst))}
    i10 = HEDGE_TENORS.index(10.0)
    h = np.zeros(len(inst))
    h[i10] = -b.exposure(curve, parallel) / inst[i10].exposure(curve, parallel)
    out['dv01'] = h
    shifts = [key_rate(KEY_KNOTS, k) for k in range(len(KEY_KNOTS))]
    E = np.array([[x.exposure(curve, s) for x in inst] for s in shifts])
    e = np.array([b.exposure(curve, s) for s in shifts])
    out['key_rate'] = np.linalg.solve(E, -e)
    if pca_loadings is not None:
        tenors = [TENORS[c] for c in PCA_TENORS]
        shifts = [from_loadings(tenors, pca_loadings[:, j]) for j in range(pca_loadings.shape[1])]
        F = np.array([[x.exposure(curve, s) for x in inst] for s in shifts])
        f = np.array([b.exposure(curve, s) for s in shifts])
        out['pca'] = -np.linalg.pinv(F) @ f
    if cov is not None:
        g, G = tenor_exposures(curve, b, inst)
        out['min_var'] = min_variance(g, G, cov)
    return out


def run(par: pd.DataFrame) -> pd.DataFrame:
    """Daily P&L of the book plus each hedge, in dollars. pnl.attrs['learned_correction'] holds the
    latest learned correction to the key-rate notionals (used by the shock lab)."""
    par = par.dropna(subset=PCA_TENORS)
    curves = curves_by_day(par)
    changes = par[PCA_TENORS].diff() * 1e4
    b_template = book()
    n = len(par)
    # Pass 1: key-rate hedge and P&L for every day, so the learned correction has a full history
    book_pnl, inst_pnl, h_key = np.zeros(n), np.zeros((n, len(HEDGE_TENORS))), np.zeros((n, len(HEDGE_TENORS)))
    for i in range(n - 1):
        c0, c1 = curves[i], curves[i + 1]
        inst = [par_bond(c0, m) for m in HEDGE_TENORS]
        h_key[i] = hedge_ratios(c0, b_template, inst)['key_rate']
        book_pnl[i] = b_template.pv(c1) - b_template.pv(c0)
        inst_pnl[i] = [x.pv(c1) - x.pv(c0) for x in inst]
    kr_resid = book_pnl + (h_key * inst_pnl).sum(1)
    rows, loadings = [], None
    for i in range(PCA_WINDOW + 1, n - 1):
        if loadings is None or (i - PCA_WINDOW - 1) % PCA_REFIT == 0:
            window = changes.iloc[i - PCA_WINDOW + 1:i + 1]
            loadings = pca(window)['loadings']
            cov = np.cov(window.to_numpy(), rowvar=False)
            # P&L of day k is known at the close of day k + 1, so the window ends at i - 1
            dh, _ = learned_correction(kr_resid[i - PCA_WINDOW + 1:i], inst_pnl[i - PCA_WINDOW + 1:i])
        c0 = curves[i]
        inst = [par_bond(c0, m) for m in HEDGE_TENORS]
        hr = hedge_ratios(c0, b_template, inst, loadings, cov)
        hr['kr_learned'] = h_key[i] + dh
        row = {'date': par.index[i + 1], 'book_pnl': book_pnl[i]}
        for m in METHODS:
            row[m] = book_pnl[i] + hr[m] @ inst_pnl[i]
            row[f'{m}_gross'] = float(np.abs(hr[m]).sum())
        rows.append(row)
    out = pd.DataFrame(rows).set_index('date')
    out.attrs['learned_correction'] = learned_correction(kr_resid[n - 1 - PCA_WINDOW:n - 1], inst_pnl[n - 1 - PCA_WINDOW:n - 1])[0].tolist()
    return out

PERIODS = {'Full sample': (None, None), '2008 crisis': ('2008-01-01', '2009-06-30'), '2013 taper tantrum': ('2013-05-01', '2013-12-31'),
           'COVID 2020': ('2020-02-15', '2020-06-30'), '2022 hiking cycle': ('2022-01-01', '2023-10-31')}


def summary(pnl: pd.DataFrame) -> list[dict]:
    rows = []
    for name, (s, e) in PERIODS.items():
        d = pnl.loc[s:e] if s else pnl
        base = d['unhedged'].std()
        for m in METHODS:
            x = d[m]
            rows.append({'period': name, 'method': m, 'days': int(len(x)), 'std': float(x.std()),
                         'var_reduction': float(1 - (x.std() / base) ** 2) if m != 'unhedged' else 0.0,
                         'residual_share': float(x.std() / base),
                         'p1': float(x.quantile(0.01)), 'worst': float(x.min()), 'gross_hedge': float(d[f'{m}_gross'].mean())})
    return rows
