"""Interest rate risk in the banking book (IRRBB) for a stylized $10 billion bank.

Economic value of equity (EVE): present value of asset cash flows minus liability cash flows,
discounted on the Treasury zero curve. Delta EVE is the change under each of the six Basel
standardised shocks (BCBS, IRRBB standards, 2016), with the USD shock sizes:
parallel 200 bp, short 300 bp, long 150 bp, and the shapes

    short(t) = exp(-t / 4),  long(t) = 1 - exp(-t / 4)
    steepener  = -0.65 * |short| * short(t) + 0.9 * |long| * long(t)
    flattener  = +0.8  * |short| * short(t) - 0.6 * |long| * long(t)

and a post-shock floor of -100 bp at t = 0 rising 5 bp a year to 0.

Net interest income (NII): 12-month change in income under the same shocks, constant balance
sheet. Each item reprices at a time tau inside the year with a pass-through (beta), so its
contribution is balance * beta * shock(tau) * (1 - tau).

Non-maturity deposits are the assumption that matters most. Their behavioral maturity is a
decay: the stable "core" share runs off at a constant rate, the rest is treated as overnight.
Both the decay speed and the deposit beta are inputs, and the study reports how the result
moves with them.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .core import Curve
from .risk import CashFlows, amortizing_loan

SIZES = {'parallel': 200.0, 'short': 300.0, 'long': 150.0}         # USD, basis points


def _short(t):
    return np.exp(-np.asarray(t, float) / 4)


def _long(t):
    return 1 - np.exp(-np.asarray(t, float) / 4)


SHOCKS = {
    'parallel_up': lambda t: SIZES['parallel'] * np.ones_like(np.asarray(t, float)),
    'parallel_down': lambda t: -SIZES['parallel'] * np.ones_like(np.asarray(t, float)),
    'steepener': lambda t: -0.65 * SIZES['short'] * _short(t) + 0.9 * SIZES['long'] * _long(t),
    'flattener': lambda t: 0.8 * SIZES['short'] * _short(t) - 0.6 * SIZES['long'] * _long(t),
    'short_up': lambda t: SIZES['short'] * _short(t),
    'short_down': lambda t: -SIZES['short'] * _short(t),
}
SHOCK_NAMES = {'parallel_up': 'Parallel up', 'parallel_down': 'Parallel down', 'steepener': 'Steepener',
               'flattener': 'Flattener', 'short_up': 'Short rates up', 'short_down': 'Short rates down'}


def floored_shift(curve: Curve, shock):
    """Shock in bp, limited so the shocked zero rate stays above the Basel floor."""
    def s(t):
        t = np.maximum(np.asarray(t, float), 1e-6)
        base = curve.zero(np.minimum(t, curve.times[-1])) * 1e4
        floor = np.minimum(-100 + 5 * t, 0.0)
        return np.maximum(base + shock(t), np.minimum(base, floor)) - base
    return s


@dataclass
class Item:
    name: str
    side: str            # 'asset' or 'liability'
    balance: float
    flows: CashFlows
    reprice_tau: float   # average time (years) at which the rate on this balance resets within a year
    reprice_share: float  # share of the balance that resets within 12 months
    beta: float = 1.0    # pass-through of market rate changes to the item's rate


@dataclass
class BankAssumptions:
    size: float = 10e9
    deposit_core_share: float = 0.70     # of non-maturity deposits
    deposit_core_life: float = 4.0       # average life of core deposits, years (Basel caps around 5)
    deposit_beta: float = 0.35
    deposit_rate: float = 0.01
    mortgage_rate: float = 0.065
    mortgage_cpr: float = 0.08
    extra: dict = field(default_factory=dict)


def bullet(notional, rate, maturity, freq=2):
    n = max(int(round(maturity * freq)), 1)
    t = np.arange(1, n + 1) / freq
    a = np.full(n, notional * rate / freq)
    a[-1] += notional
    return CashFlows(t, a)


def ladder(notional, rate, maturities, freq=2):
    parts = [bullet(notional / len(maturities), rate, m, freq) for m in maturities]
    t = np.concatenate([p.times for p in parts]); a = np.concatenate([p.amounts for p in parts])
    return CashFlows(t, a)


def runoff(notional, rate, life, horizon=20.0, freq=12):
    """Exponential decay with the given average life; interest paid monthly on the balance."""
    t = np.arange(1, int(horizon * freq) + 1) / freq
    lam = 1 / life
    bal_prev = notional * np.exp(-lam * (t - 1 / freq))
    bal = notional * np.exp(-lam * t)
    a = (bal_prev - bal) + bal_prev * rate / freq
    a[-1] += bal[-1]
    return CashFlows(t, a)


def balance_sheet(curve: Curve, a: BankAssumptions = BankAssumptions()) -> list[Item]:
    S = a.size
    y2, y5 = curve.zero(2.0), curve.zero(5.0)
    nmd = 0.60 * S
    core, noncore = nmd * a.deposit_core_share, nmd * (1 - a.deposit_core_share)
    return [
        Item('Cash and reserves', 'asset', .05 * S, bullet(.05 * S, 0.0, 1 / 52, 52), 0.0, 1.0),
        Item('Treasury securities (1-10Y ladder)', 'asset', .20 * S, ladder(.20 * S, y5, range(1, 11)), 0.5, 0.10),
        Item('Residential mortgages (30Y fixed)', 'asset', .25 * S,
             amortizing_loan(.25 * S, a.mortgage_rate, 30.0, cpr=a.mortgage_cpr), 0.5, a.mortgage_cpr + 0.02),
        Item('Commercial loans (floating, 3M reset)', 'asset', .40 * S, bullet(.40 * S, y2 + .02, 0.25, 4), 0.125, 1.0),
        Item('CRE loans (5Y fixed)', 'asset', .10 * S, bullet(.10 * S, a.mortgage_rate, 5.0), 0.5, 0.0),
        Item('Non-maturity deposits, core', 'liability', core, runoff(core, a.deposit_rate, a.deposit_core_life), 0.25, 1.0, a.deposit_beta),
        Item('Non-maturity deposits, non-core', 'liability', noncore, bullet(noncore, a.deposit_rate, 1 / 12, 12), 0.08, 1.0, min(1.0, a.deposit_beta * 1.5)),
        Item('Time deposits (3M-2Y)', 'liability', .15 * S, ladder(.15 * S, y2, [0.25, 0.5, 1.0, 1.5, 2.0], freq=4), 0.4, 0.6),
        Item('Wholesale funding (3M)', 'liability', .10 * S, bullet(.10 * S, y2, 0.25, 4), 0.125, 1.0),
    ]                                   # equity: the remaining 15%


def eve(items: list[Item], curve: Curve, shift=None) -> float:
    total = 0.0
    for it in items:
        v = it.flows.pv(curve) if shift is None else it.flows.shifted_pv(curve, shift)
        total += v if it.side == 'asset' else -v
    return total


def nii_change(items: list[Item], shock) -> float:
    total = 0.0
    for it in items:
        d = it.balance * it.reprice_share * it.beta * float(shock(it.reprice_tau)) * 1e-4 * (1 - it.reprice_tau)
        total += d if it.side == 'asset' else -d
    return total


def scenario_table(curve: Curve, a: BankAssumptions = BankAssumptions()) -> list[dict]:
    items = balance_sheet(curve, a)
    base = eve(items, curve)
    tier1 = 0.15 * a.size * 0.8          # stylized Tier 1 capital: 80% of book equity
    rows = []
    for k, shock in SHOCKS.items():
        s = floored_shift(curve, shock)
        d_eve = eve(items, curve, s) - base
        rows.append({'shock': k, 'name': SHOCK_NAMES[k], 'delta_eve': d_eve, 'delta_eve_pct_tier1': d_eve / tier1,
                     'delta_nii': nii_change(items, s)})
    return rows


def item_breakdown(curve: Curve, shock_key: str, a: BankAssumptions = BankAssumptions()) -> list[dict]:
    items = balance_sheet(curve, a)
    s = floored_shift(curve, SHOCKS[shock_key])
    out = []
    for it in items:
        v0 = it.flows.pv(curve); v1 = it.flows.shifted_pv(curve, s)
        sign = 1 if it.side == 'asset' else -1
        out.append({'item': it.name, 'side': it.side, 'balance': it.balance, 'pv': v0, 'delta_eve': sign * (v1 - v0)})
    return out
