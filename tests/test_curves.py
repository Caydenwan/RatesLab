import numpy as np
import pytest

from rateslab.curves import NSS, bootstrap_par, fit_nss, par_yield

TENORS = np.array([1 / 12, .25, .5, 1, 2, 3, 5, 7, 10, 20, 30])
TRUE = NSS(0.045, -0.01, 0.02, -0.015, 1.8, 9.0)


def market():
    return np.array([TRUE.par(t) for t in TENORS])


def test_bootstrap_reprices_every_input():
    par = market()
    c = bootstrap_par(TENORS, par)
    for t, y in zip(TENORS, par):
        assert par_yield(c, t) == pytest.approx(y, abs=1e-12)


def test_bootstrap_skips_missing_tenors():
    par = market(); par[-2] = np.nan            # 20Y missing, as in 1987-1993
    c = bootstrap_par(TENORS, par)
    assert par_yield(c, 30) == pytest.approx(par[-1], abs=1e-12)


def test_nss_fit_recovers_curve():
    m, rmse = fit_nss(TENORS, market())
    assert rmse < 0.05
    grid = np.linspace(.5, 30, 60)
    assert np.max(np.abs(m.zero(grid) - TRUE.zero(grid))) < 2e-5


def test_nss_forward_is_derivative_of_zero_times_t():
    t = np.linspace(.5, 29.5, 30); h = 1e-5
    num = ((TRUE.zero(t + h) * (t + h)) - (TRUE.zero(t - h) * (t - h))) / (2 * h)
    assert np.allclose(TRUE.forward(t), num, atol=1e-8)


def test_bootstrap_matches_quantlib():
    ql = pytest.importorskip('QuantLib')
    par = market()
    c = bootstrap_par(TENORS, par)
    today = ql.Date(15, 1, 2026)
    ql.Settings.instance().evaluationDate = today
    dc, cal = ql.Thirty360(ql.Thirty360.BondBasis), ql.NullCalendar()
    grid = np.arange(1, 61) / 2
    y = np.interp(grid, TENORS, par)
    helpers = []
    for t, r in zip(grid, y):
        months = int(round(t * 12))
        end = today + ql.Period(months, ql.Months)
        if t <= 1 + 1e-9:          # zero-coupon, semiannual BEY
            price = 100 * (1 + r / 2) ** (-2 * t)
            sched = ql.Schedule(today, end, ql.Period(months, ql.Months), cal, ql.Unadjusted, ql.Unadjusted,
                                ql.DateGeneration.Backward, False)
            helpers.append(ql.FixedRateBondHelper(ql.QuoteHandle(ql.SimpleQuote(price)), 0, 100.0, sched, [0.0], dc))
        else:
            sched = ql.Schedule(today, end, ql.Period(ql.Semiannual), cal, ql.Unadjusted, ql.Unadjusted,
                                ql.DateGeneration.Backward, False)
            helpers.append(ql.FixedRateBondHelper(ql.QuoteHandle(ql.SimpleQuote(100.0)), 0, 100.0, sched, [r], dc))
    curve = ql.PiecewiseLogLinearDiscount(today, helpers, dc)
    for t in grid:
        d_ql = curve.discount(today + ql.Period(int(round(t * 12)), ql.Months))
        assert c.df(t) == pytest.approx(d_ql, abs=1e-10)
