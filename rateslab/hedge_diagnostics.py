"""Why does the PCA hedge leave more risk than the key-rate hedge, and what fixes it?

The out-of-sample test in hedging.py shows the three-factor PCA hedge leaving 5.4% of the
book's daily risk over the full sample and about 10% in 2008-09, against 1.6% and 2.1% for
key rates. This module takes the gap apart into two effects:

  truncation   Three factors are a reduced basis. Even with perfect foresight (loadings
               estimated on the evaluation period itself, a look-ahead benchmark), a
               three-factor hedge leaves whatever the book is exposed to outside that basis.
  estimation   The real hedge uses loadings from the previous 750 trading days. When the
               covariance of curve moves changes, those loadings lag.

It also tests the obvious fixes (a shorter or longer window, an expanding window, a fourth
factor), a parametric factor model with no estimated loadings (Nelson-Siegel factor durations,
Diebold-Li decay fixed in advance), and the hedge the factor step was standing in for: minimum
variance of the hedged P&L under the full covariance of yield changes, from the same 750-day
window (sample covariance, and an EWMA alternative). After the large factors are hedged, the
residual consists of exactly the directions a three-factor model discards, so optimising on the
full covariance rather than on three eigenvectors is what matters.

Differences in squared hedged P&L against key rates are tested with Diebold-Mariano statistics
(Newey-West, 10 lags).

All hedges are rebuilt from the same daily cash-flow exposures as hedging.run, so the baseline
reproduces the published PCA result exactly. The exposure of a cash flow to a shift is linear
in the shift, so exposures to unit shifts at each PCA tenor are computed once per day and any
set of loadings is applied to them afterwards.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import hedging
from .pca import PCA_TENORS, pca
from .risk import CashFlows, amortizing_loan, from_loadings, key_rate, par_bond
from .treasury import TENORS

PERIODS = {'Full sample': (None, None), '1998 (Aug-Dec)': ('1998-08-01', '1998-12-31'),
           '2008 crisis': ('2008-01-01', '2009-06-30'), '2013 taper tantrum': ('2013-05-01', '2013-12-31'),
           'COVID 2020': ('2020-02-15', '2020-06-30'), '2022 hiking cycle': ('2022-01-01', '2023-10-31')}
VARIANTS = {
    'key_rate': 'Key rates (2/5/10/20Y)',
    'pca3_750': 'PCA, 3 factors, 750-day window (published)',
    'pca3_250': 'PCA, 3 factors, 250-day window',
    'pca3_1500': 'PCA, 3 factors, 1,500-day window',
    'pca3_expanding': 'PCA, 3 factors, expanding window',
    'pca4_750': 'PCA, 4 factors, 750-day window',
    'pca3_oracle': 'PCA, 3 factors, loadings from the period itself (look-ahead)',
    'ns3_dl': 'Nelson-Siegel factor durations (Diebold-Li decay, no estimation)',
    'min_var_750': 'Min-variance, full covariance, 750-day window',
    'min_var_ewma63': 'Min-variance, full covariance, EWMA (63-day half-life)',
    'mv_factor1': 'Min-variance, 1-factor risk model (factor + specific risk)',
    'mv_factor3': 'Min-variance, 3-factor risk model (factor + specific risk)',
    'pca3_neutral_then_mv': 'PCA, 3 factors neutralised, spare degree of freedom used to minimise variance',
}
NS_DECAY = 0.0609 * 12          # Diebold and Li (2006): 0.0609 per month


def ns_loadings(tenors) -> np.ndarray:
    x = NS_DECAY * np.asarray(tenors, float)
    slope = (1 - np.exp(-x)) / x
    return np.column_stack([np.ones_like(x), slope, slope - np.exp(-x)])


def diebold_mariano(a: np.ndarray, b: np.ndarray, lags: int = 10) -> float:
    """t-statistic for mean(a^2 - b^2) with a Newey-West variance: positive means a hedges worse than b."""
    d = np.asarray(a) ** 2 - np.asarray(b) ** 2
    u, T = d - d.mean(), len(d)
    var = u @ u / T + 2 * sum((1 - k / (lags + 1)) * (u[k:] @ u[:-k]) / T for k in range(1, lags + 1))
    return float(d.mean() / np.sqrt(var / T))


def daily_exposures(par: pd.DataFrame) -> dict:
    """Per day: book and instrument exposures to unit shifts at each PCA tenor, key-rate ratios, next-day P&L."""
    par = par.dropna(subset=PCA_TENORS)
    curves = hedging.curves_by_day(par)
    ten = [TENORS[c] for c in PCA_TENORS]
    units = [from_loadings(ten, np.eye(len(ten))[j]) for j in range(len(ten))]
    b = hedging.book()
    n, k = len(par), len(hedging.HEDGE_TENORS)
    out = {'G': np.zeros((n, len(ten), k)), 'g': np.zeros((n, len(ten))), 'book_pnl': np.zeros(n),
           'inst_pnl': np.zeros((n, k)), 'h_key': np.zeros((n, k))}
    for i in range(n - 1):
        c0, c1 = curves[i], curves[i + 1]
        inst = [par_bond(c0, m) for m in hedging.HEDGE_TENORS]
        out['G'][i] = [[x.exposure(c0, s) for x in inst] for s in units]
        out['g'][i] = [b.exposure(c0, s) for s in units]
        out['h_key'][i] = hedging.hedge_ratios(c0, b, inst)['key_rate']
        out['book_pnl'][i] = b.pv(c1) - b.pv(c0)
        out['inst_pnl'][i] = [x.pv(c1) - x.pv(c0) for x in inst]
    out['changes'] = (par[PCA_TENORS].diff() * 1e4).to_numpy()
    out['dates'] = par.index
    return out


def _pca_ratios(E: dict, i: int, L: np.ndarray) -> np.ndarray:
    F, f = L.T @ E['G'][i], L.T @ E['g'][i]
    return -np.linalg.pinv(F) @ f


def run(par: pd.DataFrame, E: dict | None = None) -> tuple[pd.DataFrame, dict]:
    """Daily hedged P&L for every variant (same days as hedging.run), and gross PCA notionals."""
    E = E or daily_exposures(par)
    W, R = hedging.PCA_WINDOW, hedging.PCA_REFIT
    days = np.arange(W + 1, len(E['book_pnl']) - 1)
    when = E['dates'][days + 1]
    bp, ip, ch = E['book_pnl'], E['inst_pnl'], E['changes']
    res = {'unhedged': bp[days], 'key_rate': bp[days] + (E['h_key'][days] * ip[days]).sum(1)}

    oracle = {}
    for name, (a, b) in PERIODS.items():
        m = np.ones(len(ch), bool) if a is None else (E['dates'] >= a) & (E['dates'] <= b)
        m[0] = False
        if m.sum() > 20:
            oracle[name] = pca(ch[m], k=3)['loadings']

    def oracle_for(d):
        for name, (a, b) in PERIODS.items():
            if a and name in oracle and pd.Timestamp(a) <= d <= pd.Timestamp(b):
                return oracle[name]
        return oracle['Full sample']

    gross = {}
    for key, k, window in (('pca3_750', 3, W), ('pca3_250', 3, 250), ('pca3_1500', 3, 1500), ('pca3_expanding', 3, None), ('pca4_750', 4, W)):
        x, gr, L = np.zeros(len(days)), np.zeros(len(days)), None
        for n, i in enumerate(days):
            if L is None or (i - W - 1) % R == 0:
                lo = 1 if window is None else max(1, i - window + 1)
                L = pca(ch[lo:i + 1], k=k)['loadings']
            h = _pca_ratios(E, i, L)
            x[n], gr[n] = bp[i] + h @ ip[i], np.abs(h).sum()
        res[key], gross[key] = x, pd.Series(gr)
    res['pca3_oracle'] = np.array([bp[i] + _pca_ratios(E, i, oracle_for(when[n])) @ ip[i] for n, i in enumerate(days)])
    Lns = ns_loadings([TENORS[c] for c in PCA_TENORS])
    res['ns3_dl'] = np.array([bp[i] + _pca_ratios(E, i, Lns) @ ip[i] for i in days])
    x, cov = np.zeros(len(days)), None
    for n, i in enumerate(days):
        if cov is None or (i - W - 1) % R == 0:
            cov = np.cov(ch[i - W + 1:i + 1], rowvar=False)
        x[n] = bp[i] + hedging.min_variance(E['g'][i], E['G'][i], cov) @ ip[i]
    res['min_var_750'] = x
    a, cov, x = 1 - 0.5 ** (1 / 63), np.cov(ch[1:W + 1], rowvar=False), np.zeros(len(days))
    for n, i in enumerate(days):
        cov = (1 - a) * cov + a * np.outer(ch[i], ch[i])
        x[n] = bp[i] + hedging.min_variance(E['g'][i], E['G'][i], cov) @ ip[i]
    res['min_var_ewma63'] = x

    # Same factors, different objective: minimise variance under a factor risk model
    # (k factors from the 750-day window plus specific variance per tenor), and a PCA hedge that
    # neutralises the three factors exactly but spends its one spare degree of freedom on variance.
    fx = {k: np.zeros(len(days)) for k in ('mv_factor1', 'mv_factor3', 'pca3_neutral_then_mv')}
    turn = {k: [] for k in ('key_rate', 'pca3_750', 'min_var_750', 'mv_factor3')}
    cov = None
    for n, i in enumerate(days):
        if cov is None or (i - W - 1) % R == 0:
            cov = np.cov(ch[i - W + 1:i + 1], rowvar=False)
            vals, vecs = np.linalg.eigh(cov)
            o = np.argsort(vals)[::-1]
            vals, vecs = vals[o], vecs[:, o]
            risk = {}
            for k in (1, 3):
                Sk = vecs[:, :k] @ np.diag(vals[:k]) @ vecs[:, :k].T
                risk[k] = Sk + np.diag(np.clip(np.diag(cov - Sk), 1e-8, None))
            L3 = vecs[:, :3]
        g_i, G_i = E['g'][i], E['G'][i]
        h1, h3 = hedging.min_variance(g_i, G_i, risk[1]), hedging.min_variance(g_i, G_i, risk[3])
        F = L3.T @ G_i
        h0 = -np.linalg.pinv(F) @ (L3.T @ g_i)
        null = np.linalg.svd(F)[2][-1]
        e0, d = g_i + G_i @ h0, G_i @ null
        hn = h0 - (d @ cov @ e0) / (d @ cov @ d) * null
        fx['mv_factor1'][n], fx['mv_factor3'][n], fx['pca3_neutral_then_mv'][n] = bp[i] + h1 @ ip[i], bp[i] + h3 @ ip[i], bp[i] + hn @ ip[i]
        turn['key_rate'].append(E['h_key'][i]); turn['mv_factor3'].append(h3)
        turn['min_var_750'].append(hedging.min_variance(g_i, G_i, cov)); turn['pca3_750'].append(h0)
    res.update(fx)
    gross['turnover'] = {k: float(np.abs(np.diff(np.array(v), axis=0)).sum(1).mean()) for k, v in turn.items()}
    return pd.DataFrame(res, index=when), gross


def summary(par: pd.DataFrame) -> dict:
    E = daily_exposures(par)
    pnl, gross = run(par, E)
    table = []
    for name, (a, b) in PERIODS.items():
        d = pnl.loc[a:b] if a else pnl
        if len(d) < 20:
            continue
        base = d['unhedged'].std()
        table.append({'period': name, **{v: float(d[v].std() / base) for v in VARIANTS},
                      'dm_vs_key_rate': {v: diebold_mariano(d[v], d['key_rate']) for v in VARIANTS if v != 'key_rate'},
                      'dm_pca_vs_min_var': diebold_mariano(d['pca3_750'], d['min_var_750']),
                      'dm_factor3_vs_min_var': diebold_mariano(d['mv_factor3'], d['min_var_750'])})

    # Variance explained by three factors: of yield changes, and of this book's P&L (full sample, in-sample)
    ch = (par[PCA_TENORS].dropna().diff().dropna() * 1e4).to_numpy()
    S = np.cov(ch, rowvar=False)
    vals, vecs = np.linalg.eigh(S)
    o = np.argsort(vals)[::-1]
    vals, vecs = vals[o], vecs[:, o]
    S3 = vecs[:, :3] @ np.diag(vals[:3]) @ vecs[:, :3].T
    gbar = E['g'][hedging.PCA_WINDOW + 1:-1].mean(0)      # the book's average exposure over the test
    yield_r2 = float(vals[:3].sum() / vals.sum())
    book_r2 = float(gbar @ S3 @ gbar / (gbar @ S @ gbar))
    return {
        'variants': VARIANTS, 'table': table,
        'yield_var_explained': yield_r2, 'yield_resid_sd': float(np.sqrt(1 - yield_r2)),
        'book_var_explained': book_r2, 'book_resid_sd': float(np.sqrt(1 - book_r2)),
        'gross_median': {k: float(v.median()) for k, v in gross.items() if k != 'turnover'},
        'gross_p95': {k: float(v.quantile(.95)) for k, v in gross.items() if k != 'turnover'},
        'turnover_per_day': gross['turnover'],
    }


# ---------------------------------------------------------------- robustness
def _bullet(T: float, coupon: float, notional: float) -> CashFlows:
    t = np.arange(.5, T + 1e-9, .5)
    a = np.full(len(t), notional * coupon / 2)
    a[-1] += notional
    return CashFlows(t, a)


def robustness_books() -> dict:
    b2, b30 = _bullet(2, .05, 50e6), _bullet(30, .05, 50e6)
    return {'20y amortizing (base case)': amortizing_loan(100e6, .05, 20.),
            '10y bullet bond': _bullet(10, .05, 100e6),
            '30y amortizing': amortizing_loan(100e6, .05, 30.),
            '2y + 30y barbell': CashFlows(np.concatenate([b2.times, b30.times]), np.concatenate([b2.amounts, b30.amounts]))}


def robustness(par: pd.DataFrame, cost_bp: float = 1.0) -> dict:
    """Other books, less frequent rebalancing and a rough transaction-cost charge.

    Books beyond 20 years cannot be fully hedged with 2-20 year bonds: the PCA tenors stop at 20Y
    because the 30-year series has a gap in 2002-2006, so moves between 20 and 30 years are
    invisible to every method here.
    """
    par = par.dropna(subset=PCA_TENORS)
    curves = hedging.curves_by_day(par)
    ten = [TENORS[c] for c in PCA_TENORS]
    units = [from_loadings(ten, np.eye(len(ten))[j]) for j in range(len(ten))]
    n, W, R = len(par), hedging.PCA_WINDOW, hedging.PCA_REFIT
    days = np.arange(W + 1, n - 1)
    when = par.index[days + 1]
    ch = (par[PCA_TENORS].diff() * 1e4).to_numpy()
    G, ip = np.zeros((n, len(ten), 4)), np.zeros((n, 4))
    for i in range(n - 1):
        inst = [par_bond(curves[i], m) for m in hedging.HEDGE_TENORS]
        G[i] = [[x.exposure(curves[i], s) for x in inst] for s in units]
        ip[i] = [x.pv(curves[i + 1]) - x.pv(curves[i]) for x in inst]
    periods = {k: PERIODS[k] for k in ('Full sample', '1998 (Aug-Dec)', '2008 crisis')}
    books, rebalance, costs = [], {}, {}
    for name, b in robustness_books().items():
        res = {k: np.zeros(len(days)) for k in ('unhedged', 'key_rate', 'pca', 'min_var')}
        hold = {k: np.zeros((len(days), 4)) for k in ('key_rate', 'pca', 'min_var')}
        bp = np.zeros(len(days))
        for m, i in enumerate(days):
            if (i - W - 1) % R == 0:
                cov = np.cov(ch[i - W + 1:i + 1], rowvar=False)
                L3 = pca(ch[i - W + 1:i + 1])['loadings']
            c0 = curves[i]
            inst = [par_bond(c0, t) for t in hedging.HEDGE_TENORS]
            g = np.array([b.exposure(c0, s) for s in units])
            hold['key_rate'][m] = hedging.hedge_ratios(c0, b, inst)['key_rate']
            hold['pca'][m] = -np.linalg.pinv(L3.T @ G[i]) @ (L3.T @ g)
            hold['min_var'][m] = hedging.min_variance(g, G[i], cov)
            bp[m] = b.pv(curves[i + 1]) - b.pv(c0)
        res['unhedged'] = bp
        for k in hold:
            res[k] = bp + (hold[k] * ip[days]).sum(1)
        df = pd.DataFrame(res, index=when)
        for p, (a, z) in periods.items():
            d = df.loc[a:z] if a else df
            books.append({'book': name, 'period': p, **{k: float(d[k].std() / d['unhedged'].std()) for k in hold},
                          'dm_min_var_vs_key_rate': diebold_mariano(d['min_var'], d['key_rate']),
                          'dm_pca_vs_min_var': diebold_mariano(d['pca'], d['min_var'])})
        if name.startswith('20y'):
            for k_days in (5, 21):
                start = np.arange(len(days)) - np.arange(len(days)) % k_days
                held = {k: bp + (hold[k][start] * ip[days]).sum(1) for k in hold}
                rebalance[k_days] = {k: float(np.std(v, ddof=1) / np.std(bp, ddof=1)) for k, v in held.items()}
            for k in hold:
                t = np.abs(np.diff(hold[k], axis=0)).sum(1).mean()
                costs[k] = {'turnover_per_day': float(t), 'cost_per_year': float(t * cost_bp * 1e-4 * 252),
                            'residual_sd_per_year': float(df[k].std() * np.sqrt(252))}
    return {'books': books, 'rebalance_every_days': rebalance, 'costs': costs, 'cost_bp': cost_bp}


# ---------------------------------------------------------------- frontier methods
FRONTIER = {
    'poet': 'Min-variance, POET covariance (Fan, Liao and Mincheva 2013)',
    'state_varying': 'Min-variance, state-varying covariance (after Pelger and Xiong 2022)',
    'robust_stressed': 'Robust min-variance: worst of normal and stressed covariance',
    'cvar': 'Min-CVaR 97.5% on the last 750 days (Rockafellar and Uryasev 2000)',
    'kr_learned': 'Key rates + learned correction (decision-focused)',
    'key_rate_6': 'Key rates, six bonds (2/3/5/7/10/20Y)',
    'kr6_learned': 'Key rates, six bonds + learned correction',
    'key_rate_4_off': 'Key rates, four bonds off the curve nodes (2.5/6/12/17Y)',
    'key_rate_6_off': 'Key rates, six bonds off the curve nodes (2.5/4/6/8.5/12/17Y)',
}


def poet_cov(x: np.ndarray, k: int = 3, c: float = 0.5) -> np.ndarray:
    """K principal factors plus a soft-thresholded residual covariance (POET)."""
    S = np.cov(x, rowvar=False)
    vals, vecs = np.linalg.eigh(S)
    o = np.argsort(vals)[::-1]
    vals, vecs = vals[o], vecs[:, o]
    F = vecs[:, :k] @ np.diag(vals[:k]) @ vecs[:, :k].T
    U = S - F
    d = np.sqrt(np.diag(U))
    thr = c * np.sqrt(np.log(S.shape[0]) / len(x)) * np.outer(d, d)
    Ut = np.sign(U) * np.maximum(np.abs(U) - thr, 0)
    np.fill_diagonal(Ut, np.diag(U))
    return F + Ut


def _cvar_hedge(scen: np.ndarray, g: np.ndarray, G: np.ndarray, alpha: float = .975) -> np.ndarray:
    from scipy.optimize import linprog
    T, k = len(scen), G.shape[1]
    P0, PG = scen @ g, scen @ G
    c = np.concatenate([np.zeros(k), [1.], np.full(T, 1 / ((1 - alpha) * T))])
    A = np.hstack([-PG, -np.ones((T, 1)), -np.eye(T)])
    sol = linprog(c, A_ub=A, b_ub=P0, bounds=[(None, None)] * (k + 1) + [(0, None)] * T, method='highs')
    return sol.x[:k]


def frontier(par: pd.DataFrame, E: dict | None = None) -> dict:
    """Methods from current research, run on the same out-of-sample test as the published hedges."""
    from scipy.optimize import minimize_scalar
    E = E or daily_exposures(par)
    W, R = hedging.PCA_WINDOW, hedging.PCA_REFIT
    n = len(E['book_pnl'])
    days = np.arange(W + 1, n - 1)
    when = E['dates'][days + 1]
    bp, ip, ch, g, G = E['book_pnl'], E['inst_pnl'], E['changes'], E['g'], E['G']
    i10 = PCA_TENORS.index('10Y')
    vol10 = pd.Series(ch[:, i10]).rolling(21).std().bfill().to_numpy()
    kr_resid = bp + (E['h_key'] * ip).sum(1)
    res = {'unhedged': bp[days], 'key_rate': kr_resid[days], 'min_var_750': np.zeros(len(days))}
    for k in ('poet', 'state_varying', 'robust_stressed', 'cvar', 'kr_learned'):
        res[k] = np.zeros(len(days))
    for m, i in enumerate(days):
        if m == 0 or (i - W - 1) % R == 0:
            X = ch[i - W + 1:i + 1]
            S, Sp = np.cov(X, rowvar=False), poet_cov(X)
            st = vol10[1:i + 1]
            w = np.exp(-0.5 * ((st - vol10[i]) / (0.5 * st.std())) ** 2)
            w /= w.sum()
            Xa = ch[1:i + 1]
            mu = w @ Xa
            Ss = (Xa - mu).T @ ((Xa - mu) * w[:, None])
            roll = pd.Series(ch[1:i + 1, i10]).rolling(63).std().to_numpy()
            j = int(np.nanargmax(roll)) + 1
            Sx = np.cov(ch[j - 62:j + 1], rowvar=False)
            dh, _ = hedging.learned_correction(kr_resid[i - W + 1:i], ip[i - W + 1:i])
            h_cvar = _cvar_hedge(X, g[i], G[i])
        gi, Gi = g[i], G[i]
        mv = lambda C: hedging.min_variance(gi, Gi, C)
        q = lambda C, h: (gi + Gi @ h) @ C @ (gi + Gi @ h)
        base_n, base_s = q(S, mv(S)), q(Sx, mv(Sx))

        def worst(a):
            h = mv(a * S + (1 - a) * Sx)
            return max(q(S, h) / base_n, q(Sx, h) / base_s)
        a = minimize_scalar(worst, bounds=(0, 1), method='bounded', options={'xatol': 1e-3}).x
        for key, h in (('min_var_750', mv(S)), ('poet', mv(Sp)), ('state_varying', mv(Ss)), ('robust_stressed', mv(a * S + (1 - a) * Sx)),
                       ('cvar', h_cvar), ('kr_learned', E['h_key'][i] + dh)):
            res[key][m] = bp[i] + h @ ip[i]

    # Six hedge bonds: key rates at 2, 3, 5, 7, 10 and 20 years, with and without the learned correction
    knots = (2., 3., 5., 7., 10., 20.)
    p6 = par.dropna(subset=PCA_TENORS)
    curves = hedging.curves_by_day(p6)
    b = hedging.book()
    ip6, h6 = np.zeros((n, 6)), np.zeros((n, 6))
    for i in range(n - 1):
        c0, c1 = curves[i], curves[i + 1]
        inst = [par_bond(c0, t) for t in knots]
        shifts = [key_rate(knots, k) for k in range(6)]
        Ek = np.array([[x.exposure(c0, s) for x in inst] for s in shifts])
        h6[i] = np.linalg.solve(Ek, -np.array([b.exposure(c0, s) for s in shifts]))
        ip6[i] = [x.pv(c1) - x.pv(c0) for x in inst]
    r6 = bp + (h6 * ip6).sum(1)
    res['key_rate_6'], res['kr6_learned'] = r6[days], np.zeros(len(days))
    for m, i in enumerate(days):
        if m == 0 or (i - W - 1) % R == 0:
            dh6, _ = hedging.learned_correction(r6[i - W + 1:i], ip6[i - W + 1:i])
        res['kr6_learned'][m] = r6[i] + dh6 @ ip6[i]

    # Control: the curve is bootstrapped from the H.15 benchmark yields (2, 3, 5, 7, 10, 20 years...), so bonds at
    # those maturities span its moves mechanically. Repeat with maturities between the nodes.
    for key, kn in (('key_rate_4_off', (2.5, 6., 12., 17.)), ('key_rate_6_off', (2.5, 4., 6., 8.5, 12., 17.))):
        x = np.zeros(len(days))
        shifts = [key_rate(kn, k) for k in range(len(kn))]
        for m, i in enumerate(days):
            c0, c1 = curves[i], curves[i + 1]
            inst = [par_bond(c0, t) for t in kn]
            Ek = np.array([[q.exposure(c0, s) for q in inst] for s in shifts])
            h = np.linalg.solve(Ek, -np.array([b.exposure(c0, s) for s in shifts]))
            x[m] = bp[i] + h @ np.array([q.pv(c1) - q.pv(c0) for q in inst])
        res[key] = x
    # Is the learned correction a stable bias fix? Average correction over the whole test (look-ahead diagnostic only).
    corr = []
    for m, i in enumerate(days):
        if m == 0 or (i - W - 1) % R == 0:
            corr.append(hedging.learned_correction(kr_resid[i - W + 1:i], ip[i - W + 1:i])[0])
    avg = np.mean(corr, axis=0)
    res['kr_avg_correction'] = kr_resid[days] + ip[days] @ avg

    df = pd.DataFrame(res, index=when)
    table = []
    for name, (a, z) in PERIODS.items():
        d = df.loc[a:z] if a else df
        if len(d) < 20:
            continue
        table.append({'period': name, **{k: float(d[k].std() / d['unhedged'].std()) for k in df if k != 'unhedged'},
                      'dm_vs_key_rate': {k: diebold_mariano(d[k], d['key_rate']) for k in df if k not in ('unhedged', 'key_rate')}})
    return {'methods': FRONTIER, 'table': table, 'average_correction': avg.tolist()}
