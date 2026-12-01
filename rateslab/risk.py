"""Cash-flow valuation and first-order sensitivities to arbitrary zero-curve shifts.

A position is a set of fixed cash flows (times in years, amounts in dollars). Its value on a
curve is sum(amount * D(t)). A zero-rate shift s(t), applied with continuous compounding, turns
D(t) into D(t) * exp(-s(t) * t), so the first-order change in value is

    dPV = -sum(amount * D(t) * t * s(t)).

Every hedge in this project (parallel DV01, key rates, principal components) is this formula
with a different shift shape s(t).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .core import Curve
from .curves import GRID

BP = 1e-4


@dataclass(frozen=True)
class CashFlows:
    times: np.ndarray
    amounts: np.ndarray

    def pv(self, curve: Curve) -> float:
        return float(self.amounts @ curve.df(self.times))

    def exposure(self, curve: Curve, shift) -> float:
        """dPV for a 1bp-scaled shift shape: shift(t) in basis points."""
        t = self.times
        return float(-(self.amounts * curve.df(t) * t) @ (np.asarray(shift(t), float) * BP))

    def shifted_pv(self, curve: Curve, shift) -> float:
        t = self.times
        return float(self.amounts @ (curve.df(t) * np.exp(-np.asarray(shift(t), float) * BP * t)))


def par_bond(curve: Curve, maturity: float, notional: float = 1.0) -> CashFlows:
    """Semiannual bond paying today's par coupon, so it is worth its notional today."""
    times = GRID[GRID <= maturity + 1e-9]
    d = curve.df(times)
    c = 2 * (1 - d[-1]) / d.sum()
    amounts = np.full(len(times), notional * c / 2)
    amounts[-1] += notional
    return CashFlows(times, amounts)


def amortizing_loan(notional: float, rate: float, years: float, per_year: int = 12, cpr: float = 0.0) -> CashFlows:
    """Level-payment loan (mortgage-like), optionally with a constant prepayment rate."""
    n = int(round(years * per_year))
    r = rate / per_year
    smm = 1 - (1 - cpr) ** (1 / per_year)
    bal, times, amts = notional, [], []
    for k in range(1, n + 1):
        remaining = n - k + 1
        pay = bal * r / (1 - (1 + r) ** (-remaining)) if r > 0 else bal / remaining
        interest = bal * r
        sched = pay - interest
        prepay = (bal - sched) * smm
        times.append(k / per_year)
        amts.append(pay + prepay)
        bal -= sched + prepay
    return CashFlows(np.array(times), np.array(amts))


# ---------------------------------------------------------------- shift shapes (in bp)

def parallel(t):
    return np.ones_like(np.asarray(t, float))


def key_rate(knots, k):
    """Triangular key-rate shift: 1bp at knot k, falling linearly to 0 at the neighbouring knots;
    flat beyond the first and last knots so the shifts add up to a parallel shift."""
    knots = np.asarray(knots, float)
    vals = np.zeros(len(knots)); vals[k] = 1.0
    return lambda t: np.interp(np.asarray(t, float), knots, vals)


def from_loadings(tenors, loadings):
    """Shift shaped like a principal component, defined at the PCA tenors and interpolated."""
    return lambda t: np.interp(np.asarray(t, float), tenors, loadings)
