import numpy as np
import pandas as pd
import pytest

from rateslab import irrbb
from rateslab.curves import NSS
from rateslab.hedging import HEDGE_TENORS, book, hedge_ratios
from rateslab.pca import pca
from rateslab.risk import BP, CashFlows, amortizing_loan, key_rate, par_bond, parallel

CURVE = NSS(0.045, -0.01, 0.02, -0.015, 1.8, 9.0).to_curve()


def test_par_bond_is_worth_par():
    for m in (2, 5, 10, 30):
        assert par_bond(CURVE, m, 100.0).pv(CURVE) == pytest.approx(100.0, rel=1e-12)


def test_exposure_matches_finite_difference():
    b = par_bond(CURVE, 10)
    num = b.shifted_pv(CURVE, lambda t: np.ones_like(t)) - b.pv(CURVE)
    assert b.exposure(CURVE, parallel) == pytest.approx(num, rel=1e-3)


def test_key_rates_sum_to_parallel():
    b = amortizing_loan(1e6, 0.05, 20)
    krs = sum(b.exposure(CURVE, key_rate(HEDGE_TENORS, k)) for k in range(len(HEDGE_TENORS)))
    assert krs == pytest.approx(b.exposure(CURVE, parallel), rel=1e-12)


def test_amortizing_loan_pays_off_notional():
    loan = amortizing_loan(1000.0, 0.05, 10, cpr=0.1)
    flat = lambda t: np.exp(-0.05 * t)
    assert loan.amounts.sum() > 1000
    # discounting at the loan rate (monthly compounding) returns the notional
    disc = (1 + 0.05 / 12) ** (-12 * loan.times)
    assert loan.amounts @ disc == pytest.approx(1000.0, rel=1e-9)


def test_key_rate_hedge_neutralises_each_key_rate():
    inst = [par_bond(CURVE, m) for m in HEDGE_TENORS]
    b = book()
    h = hedge_ratios(CURVE, b, inst)['key_rate']
    for k in range(len(HEDGE_TENORS)):
        s = key_rate(HEDGE_TENORS, k)
        assert b.exposure(CURVE, s) + sum(hi * x.exposure(CURVE, s) for hi, x in zip(h, inst)) == pytest.approx(0, abs=1e-4)


def test_pca_recovers_factor_structure():
    rng = np.random.default_rng(0)
    tenors = np.array([.25, 1, 2, 3, 5, 7, 10, 20])
    level = rng.normal(0, 6, 3000)[:, None] * np.ones(8)
    slope = rng.normal(0, 3, 3000)[:, None] * np.linspace(-1, 1, 8)
    x = level + slope + rng.normal(0, .5, (3000, 8))
    p = pca(pd.DataFrame(x))
    assert p['explained'][0] > 0.8 and p['loadings'][:, 0].min() > 0
    assert p['loadings'][-1, 1] > p['loadings'][0, 1]


def test_basel_shocks_and_floor():
    t = np.array([0.0001, 4.0, 30.0])
    st = irrbb.SHOCKS['steepener'](t)
    assert st[0] == pytest.approx(-0.65 * 300 * np.exp(-0.0001 / 4) + 0.9 * 150 * (1 - np.exp(-0.0001 / 4)))
    low = NSS(0.002, -0.001, 0, 0, 1.0, 5.0).to_curve()
    s = irrbb.floored_shift(low, irrbb.SHOCKS['parallel_down'])
    assert low.zero(0.5) * 1e4 + s(0.5) >= -100 + 5 * 0.5 - 1e-9


def test_eve_of_matched_balance_sheet_is_insensitive():
    flows = CashFlows(np.array([1.0, 5.0]), np.array([100.0, 100.0]))
    items = [irrbb.Item('a', 'asset', 200, flows, 0.5, 1), irrbb.Item('l', 'liability', 200, flows, 0.5, 1)]
    s = irrbb.floored_shift(CURVE, irrbb.SHOCKS['parallel_up'])
    assert irrbb.eve(items, CURVE, s) - irrbb.eve(items, CURVE) == pytest.approx(0, abs=1e-9)


def test_longer_deposit_life_hedges_eve():
    short = irrbb.scenario_table(CURVE, irrbb.BankAssumptions(deposit_core_life=2))[0]['delta_eve']
    long = irrbb.scenario_table(CURVE, irrbb.BankAssumptions(deposit_core_life=5))[0]['delta_eve']
    assert long > short          # longer-lived deposits offset more of the asset duration
