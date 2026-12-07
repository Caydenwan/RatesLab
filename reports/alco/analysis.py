"""Numbers for the ALCO memo. Everything is computed from data/treasury_par_yields.csv with rateslab.irrbb.

The hedge option is a pay-fixed interest rate swap: the bank pays a fixed rate and receives 3-month
floating. It is valued as minus a par bond (the fixed leg) plus a floater worth par at the next
reset. Swaps are discounted on the Treasury curve; there is no SOFR-Treasury basis in this study.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from rateslab import irrbb  # noqa: E402
from rateslab.curves import bootstrap_par  # noqa: E402
from rateslab.risk import CashFlows, par_bond  # noqa: E402
from rateslab.treasury import TENORS, load  # noqa: E402

LIMIT = -0.15
TARGET = -0.12            # size the hedge so the worst shock lands here, leaving a buffer to the limit
SWAP_TENORS = (5.0, 7.0, 10.0)
LIVES = (2.0, 3.0, 4.0, 5.0)


def curve_on(par, date=None):
    tenors = np.array([TENORS[c] for c in par.columns])
    row = par.loc[:date].iloc[-1] if date else par.iloc[-1]
    return row, bootstrap_par(tenors, row.to_numpy())


class Swap:
    """Pay-fixed swap, notional N, maturity m, at today's par rate."""

    def __init__(self, curve, m, N):
        self.m, self.N = m, N
        self.fixed = par_bond(curve, m, N)
        self.flt = CashFlows(np.array([0.25]), np.array([N / curve.df(0.25)]))
        t = np.arange(1, int(round(m * 2)) + 1) / 2
        self.rate = 2 * (1 - curve.df(m)) / curve.df(t).sum()
        self.float_rate = (1 / curve.df(0.25) - 1) / 0.25

    def delta(self, curve, s):
        return -(self.fixed.shifted_pv(curve, s) - self.fixed.pv(curve)) + (self.flt.shifted_pv(curve, s) - self.flt.pv(curve))

    def delta_nii(self, s):
        # receives floating: reprices at 3 months, full pass-through
        return self.N * float(s(0.125)) * 1e-4 * (1 - 0.125)


def position(curve, a=irrbb.BankAssumptions(), swap: Swap | None = None):
    items = irrbb.balance_sheet(curve, a)
    base = irrbb.eve(items, curve)
    tier1 = 0.15 * a.size * 0.8
    rows = []
    for k, f in irrbb.SHOCKS.items():
        s = irrbb.floored_shift(curve, f)
        d = irrbb.eve(items, curve, s) - base
        n = irrbb.nii_change(items, s)
        if swap:
            d += swap.delta(curve, s); n += swap.delta_nii(s)
        rows.append({'shock': k, 'name': irrbb.SHOCK_NAMES[k], 'delta_eve': d, 'pct': d / tier1, 'delta_nii': n})
    return {'rows': rows, 'tier1': tier1, 'base_eve': base, 'worst': min(rows, key=lambda r: r['pct'])}


def size_swap(curve, m, a=irrbb.BankAssumptions()):
    """Smallest notional (rounded up to $50M) that brings today's worst shock to TARGET.

    Too large a pay-fixed swap makes the falling-rate shocks the new problem, so the search is on
    the shock that is worst before hedging (EVE gain from the swap rises with notional there).
    """
    key = position(curve, a)['worst']['shock']
    lo, hi = 0.0, 10e9
    for _ in range(60):
        mid = (lo + hi) / 2
        row = next(r for r in position(curve, a, Swap(curve, m, mid))['rows'] if r['shock'] == key)
        if row['pct'] < TARGET:
            lo = mid
        else:
            hi = mid
    return float(np.ceil(hi / 50e6) * 50e6)


def compute() -> dict:
    par = load()
    now, c_now = curve_on(par)
    q, c_q = curve_on(par, '2026-08-31')
    y, c_y = curve_on(par, (now.name - np.timedelta64(365, 'D')).strftime('%Y-%m-%d'))
    a = irrbb.BankAssumptions()
    pos = position(c_now, a)
    pos_q = position(c_q, a)
    items = irrbb.item_breakdown(c_now, 'parallel_up', a)

    lives = {L: position(c_now, irrbb.BankAssumptions(deposit_core_life=L))['rows'][0] for L in LIVES}
    betas = {b: position(c_now, irrbb.BankAssumptions(deposit_beta=b))['rows'][0]['delta_nii'] for b in (0.2, 0.35, 0.5, 0.7)}

    options = []
    for m in SWAP_TENORS:
        N = size_swap(c_now, m, a)
        sw = Swap(c_now, m, N)
        after = position(c_now, a, sw)
        by_life = {L: position(c_now, irrbb.BankAssumptions(deposit_core_life=L), Swap(c_now, m, N))['worst']['pct'] for L in LIVES}
        options.append({'m': m, 'notional': N, 'rate': sw.rate, 'float_rate': sw.float_rate,
                        'carry': N * (sw.float_rate - sw.rate), 'after': after, 'by_life': by_life,
                        'pv01': sw.delta(c_now, lambda t: np.ones_like(np.asarray(t, float)))})
    best = min(options, key=lambda o: o['notional'])

    # 2022: bank built on the end-2021 curve, revalued on the Oct 2022 curve
    d0, c0 = curve_on(par, '2021-12-31'); d1, c1 = curve_on(par, '2022-10-31')
    items0 = irrbb.balance_sheet(c0, a)
    replay = irrbb.eve(items0, c1) - irrbb.eve(items0, c0)
    return {'as_of': now.name, 'par_now': now, 'par_q': q, 'par_y': y, 'pos': pos, 'pos_q': pos_q, 'items': items,
            'lives': lives, 'betas': betas, 'options': options, 'best': best, 'assump': a,
            'replay': {'from': d0.name, 'to': d1.name, 'delta_eve': replay, 'pct': replay / pos['tier1'],
                       'chg': {k: (d1[k] - d0[k]) * 1e4 for k in ('3M', '2Y', '10Y', '30Y')}}}


if __name__ == '__main__':
    s = compute()
    for r in s['pos']['rows']:
        print(f"{r['name']:<18}{r['delta_eve'] / 1e6:9.1f}M {r['pct']:7.1%} NII {r['delta_nii'] / 1e6:7.1f}M")
    print('Aug', [f"{r['pct']:.1%}" for r in s['pos_q']['rows']])
    for o in s['options']:
        print(o['m'], o['notional'] / 1e9, f"rate {o['rate']:.3%} float {o['float_rate']:.3%} carry {o['carry'] / 1e6:.1f}M",
              [f"{r['pct']:.1%}" for r in o['after']['rows']], {k: f'{v:.1%}' for k, v in o['by_life'].items()},
              f"NII+200 {o['after']['rows'][0]['delta_nii'] / 1e6:.1f}M pv01 {o['pv01'] / 1e6:.2f}M per bp")
    print('lives', {k: f"{v['pct']:.1%}" for k, v in s['lives'].items()}, 'replay', s['replay'])
