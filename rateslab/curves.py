"""Zero curves from Treasury constant-maturity par yields.

Two methods, compared in the study:

1. Bootstrap. Par yields are interpolated linearly to every half-year, then discount factors
   are solved one coupon date at a time. Points up to 1 year are treated as zero-coupon yields
   (bond-equivalent, semiannual compounding); from 1.5 years on, each point is a semiannual
   par bond: 1 = (c/2) * sum_{i<=n} D_i + D_n, so D_n = (1 - (c/2) * sum_{i<n} D_i) / (1 + c/2).
   This reprices every input exactly but its forward curve has kinks at every input tenor.
2. Nelson-Siegel-Svensson. Six parameters for the continuously compounded zero curve, fitted by
   least squares to the observed par yields (in basis points). Smooth forwards, small fit error.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import least_squares

from .core import Curve

GRID = np.arange(1, 61) / 2          # semiannual coupon dates out to 30 years


def _zero_coupon_df(t, y):
    return (1 + y / 2) ** (-2 * t)


def bootstrap_par(tenors: np.ndarray, par: np.ndarray) -> Curve:
    """Curve with knots at 1M, 3M and every half-year up to the longest observed tenor."""
    tenors, par = np.asarray(tenors, float), np.asarray(par, float)
    ok = np.isfinite(par)
    tenors, par = tenors[ok], par[ok]
    order = np.argsort(tenors)
    tenors, par = tenors[order], par[order]
    t_max = tenors[-1]
    grid = GRID[GRID <= t_max + 1e-9]
    y = np.interp(grid, tenors, par)             # flat beyond the shortest / longest points
    d = np.empty(len(grid))
    for n, (t, c) in enumerate(zip(grid, y)):
        if t <= 1 + 1e-9:
            d[n] = _zero_coupon_df(t, c)
        else:
            d[n] = (1 - c / 2 * d[:n].sum()) / (1 + c / 2)
    short = tenors[tenors < 0.5 - 1e-9]
    times = np.r_[0.0, short, grid]
    dfs = np.r_[1.0, _zero_coupon_df(short, par[tenors < 0.5 - 1e-9]), d]
    if np.any(dfs <= 0) or np.any(~np.isfinite(dfs)):
        raise ValueError('Bootstrap produced invalid discount factors')
    return Curve(times, dfs)


def par_yield(curve: Curve, t: float) -> float:
    """Semiannual par yield for maturity t (zero-coupon BEY for t <= 1, matching the inputs)."""
    if t <= 1 + 1e-9:
        return float(2 * (curve.df(t) ** (-1 / (2 * t)) - 1))
    times = GRID[GRID <= t + 1e-9]
    d = curve.df(times)
    return float(2 * (1 - d[-1]) / d.sum())


# ---------------------------------------------------------------- Nelson-Siegel-Svensson

@dataclass(frozen=True)
class NSS:
    b0: float
    b1: float
    b2: float
    b3: float
    tau1: float
    tau2: float

    def zero(self, t):
        t = np.maximum(np.asarray(t, float), 1e-8)
        x1, x2 = t / self.tau1, t / self.tau2
        f1 = (1 - np.exp(-x1)) / x1
        f2 = f1 - np.exp(-x1)
        f3 = (1 - np.exp(-x2)) / x2 - np.exp(-x2)
        return self.b0 + self.b1 * f1 + self.b2 * f2 + self.b3 * f3

    def df(self, t):
        t = np.asarray(t, float)
        return np.exp(-self.zero(t) * t)

    def forward(self, t):
        t = np.maximum(np.asarray(t, float), 1e-8)
        x1, x2 = t / self.tau1, t / self.tau2
        return self.b0 + self.b1 * np.exp(-x1) + self.b2 * x1 * np.exp(-x1) + self.b3 * x2 * np.exp(-x2)

    def par(self, t: float) -> float:
        if t <= 1 + 1e-9:
            return float(2 * (self.df(t) ** (-1 / (2 * t)) - 1))
        times = GRID[GRID <= t + 1e-9]
        d = self.df(times)
        return float(2 * (1 - d[-1]) / d.sum())

    def to_curve(self, t_max: float = 30.0) -> Curve:
        times = np.r_[0.0, 1 / 12, 0.25, GRID[GRID <= t_max + 1e-9]]
        return Curve(times, np.r_[1.0, self.df(times[1:])])

    def as_tuple(self):
        return (self.b0, self.b1, self.b2, self.b3, self.tau1, self.tau2)


def fit_nss(tenors, par, start: NSS | None = None) -> tuple[NSS, float]:
    """Least-squares NSS fit to par yields; returns the fit and RMSE in basis points."""
    tenors, par = np.asarray(tenors, float), np.asarray(par, float)
    ok = np.isfinite(par)
    tenors, par = tenors[ok], par[ok]

    def resid(p):
        m = NSS(*p)
        return np.array([m.par(t) for t in tenors]) * 1e4 - par * 1e4

    long, short = par[np.argmax(tenors)], par[np.argmin(tenors)]
    x0 = np.array(start.as_tuple()) if start else np.array([long, short - long, 0.0, 0.0, 1.5, 8.0])
    lb = [-0.05, -0.30, -0.30, -0.30, 0.05, 2.5]
    ub = [0.30, 0.30, 0.30, 0.30, 2.5, 30.0]           # tau1 < tau2 keeps the humps identifiable
    x0 = np.clip(x0, np.array(lb) + 1e-9, np.array(ub) - 1e-9)
    sol = least_squares(resid, x0, bounds=(lb, ub), method='trf', x_scale='jac', max_nfev=400)
    if start is not None and np.sqrt(np.mean(sol.fun ** 2)) > 5:      # warm start stuck: retry cold
        cold = fit_nss(tenors, par)
        if cold[1] < np.sqrt(np.mean(sol.fun ** 2)):
            return cold
    return NSS(*sol.x), float(np.sqrt(np.mean(sol.fun ** 2)))
