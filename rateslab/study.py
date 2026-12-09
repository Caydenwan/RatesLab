"""Run the Treasury curve study and write outputs/, web/data/site.json and the README tables.

    python -m rateslab.treasury   # data/treasury_par_yields.csv
    python -m rateslab.study
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import hedge_diagnostics, hedging, irrbb
from .curves import GRID, bootstrap_par, fit_nss, par_yield
from .risk import par_bond
from .pca import PCA_TENORS, daily_changes_bp, pca, rolling_explained
from .treasury import TENORS, load

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'outputs'
WEB = ROOT / 'web' / 'data'
PCA_PERIODS = {'Full sample': (None, None), '1994-2007': ('1994-01-01', '2007-12-31'), '2008-2015 (near zero rates)': ('2008-01-01', '2015-12-31'),
               '2016-2021': ('2016-01-01', '2021-12-31'), '2022-now (hiking and after)': ('2022-01-01', None)}


def r(x, n=6):
    return None if x is None or (isinstance(x, float) and not np.isfinite(x)) else round(float(x), n)


def curve_section(par: pd.DataFrame) -> dict:
    tenors = np.array([TENORS[c] for c in par.columns])
    weekly = par.groupby(pd.Grouper(freq='W-FRI')).tail(1)
    fits, prev = [], None
    for d, row in weekly.iterrows():
        m, rmse = fit_nss(tenors, row.to_numpy(), prev)
        prev = m
        fits.append({'date': d.strftime('%Y-%m-%d'), 'rmse_bp': rmse, **dict(zip(('b0', 'b1', 'b2', 'b3', 'tau1', 'tau2'), m.as_tuple()))})
    fits = pd.DataFrame(fits)
    last_date = par.index[-1]
    last = par.iloc[-1].to_numpy()
    boot = bootstrap_par(tenors, last)
    nss, rmse = fit_nss(tenors, last, prev)
    grid = np.round(np.arange(0.25, 30.01, 0.25), 4)
    fwd_boot = [(np.log(boot.df(t - 0.25)) - np.log(boot.df(t))) / 0.25 if t > 0.25 else float(boot.zero(0.25)) for t in grid]
    snapshots = {}
    for label, date in (('Dec 2021', '2021-12-31'), ('Oct 2023', '2023-10-19'), ('Latest', None)):
        row = par.loc[:date].iloc[-1] if date else par.iloc[-1]
        snapshots[label] = {'date': row.name.strftime('%Y-%m-%d'), 'par': {c: r(v) for c, v in row.items()}}
    return {
        'latest_date': last_date.strftime('%Y-%m-%d'),
        'latest_par': {c: r(v) for c, v in zip(par.columns, last)},
        'grid': grid.tolist(),
        'boot_zero': [r(boot.zero(t)) for t in grid], 'boot_forward': [r(f) for f in fwd_boot],
        'nss_zero': [r(nss.zero(t)) for t in grid], 'nss_forward': [r(nss.forward(t)) for t in grid],
        'nss_params': dict(zip(('b0', 'b1', 'b2', 'b3', 'tau1', 'tau2'), map(r, nss.as_tuple()))), 'nss_rmse_bp': r(rmse, 3),
        'boot_max_reprice_error_bp': r(max(abs(par_yield(boot, t) - y) for t, y in zip(tenors, last) if np.isfinite(y)) * 1e4, 9),
        'nss_rmse_history': {'dates': fits['date'].tolist(), 'rmse_bp': [r(v, 3) for v in fits['rmse_bp']]},
        'nss_rmse_median_bp': r(fits['rmse_bp'].median(), 3), 'nss_rmse_p95_bp': r(fits['rmse_bp'].quantile(.95), 3),
        'snapshots': snapshots,
    }


def pca_section(par: pd.DataFrame) -> dict:
    ch = daily_changes_bp(par)
    by_period = {}
    for name, (s, e) in PCA_PERIODS.items():
        d = ch.loc[s:e] if s else ch
        p = pca(d)
        by_period[name] = {'days': int(len(d)), 'explained': [r(x, 4) for x in p['explained']], 'vol_bp': [r(x, 3) for x in p['vol_bp']],
                           'loadings': [[r(x, 4) for x in col] for col in p['loadings'].T]}
    roll = rolling_explained(ch)
    return {'tenors': PCA_TENORS, 'first': ch.index[0].strftime('%Y-%m-%d'), 'by_period': by_period,
            'rolling': {'dates': [d.strftime('%Y-%m-%d') for d in roll.index], 'pc1': [r(x, 4) for x in roll.pc1],
                        'pc2': [r(x, 4) for x in roll.pc2], 'pc3': [r(x, 4) for x in roll.pc3]},
            'daily_vol_bp': {c: r(ch[c].std(), 3) for c in PCA_TENORS}}


def hedge_section(par: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    pnl = hedging.run(par)
    rows = hedging.summary(pnl)
    roll = pnl[list(hedging.METHODS)].rolling(63).std().dropna().iloc[::5]
    return {'methods': hedging.METHOD_NAMES, 'order': list(hedging.METHODS), 'summary': rows,
            'first': pnl.index[0].strftime('%Y-%m-%d'), 'last': pnl.index[-1].strftime('%Y-%m-%d'),
            'rolling_std': {'dates': [d.strftime('%Y-%m-%d') for d in roll.index], **{m: [r(v, 0) for v in roll[m]] for m in hedging.METHODS}},
            'book': 'USD 100 million 20-year level-payment fixed-rate loan pool at 5%'}, pnl


def irrbb_section(par: pd.DataFrame) -> dict:
    tenors = np.array([TENORS[c] for c in par.columns])
    curve = bootstrap_par(tenors, par.iloc[-1].to_numpy())
    base = irrbb.BankAssumptions()
    table = irrbb.scenario_table(curve, base)
    worst = min(table, key=lambda x: x['delta_eve'])['shock']
    # Deposit life moves EVE (it sets the liability cash flows); deposit beta moves NII (it sets repricing).
    betas, lives = [0.2, 0.35, 0.5, 0.7], [2.0, 3.0, 4.0, 5.0]
    eve_by_life = [irrbb.scenario_table(curve, irrbb.BankAssumptions(deposit_core_life=L))[0]['delta_eve'] for L in lives]
    nii_by_beta = [irrbb.scenario_table(curve, irrbb.BankAssumptions(deposit_beta=b))[0]['delta_nii'] for b in betas]
    # Historical replay: the bank as of end-2021, hit by the actual curve move to Oct 2022
    d0, d1 = par.loc[:'2021-12-31'].iloc[-1], par.loc[:'2022-10-31'].iloc[-1]
    c0, c1 = bootstrap_par(tenors, d0.to_numpy()), bootstrap_par(tenors, d1.to_numpy())
    items0 = irrbb.balance_sheet(c0, base)
    replay = irrbb.eve(items0, c1) - irrbb.eve(items0, c0)
    shocks_bp = {k: [r(irrbb.floored_shift(curve, f)(t), 2) for t in (0.25, 1, 2, 5, 10, 20, 30)] for k, f in irrbb.SHOCKS.items()}
    return {'as_of': par.index[-1].strftime('%Y-%m-%d'), 'size': base.size, 'tier1': 0.15 * base.size * 0.8,
            'table': [{k: (r(v, 0) if isinstance(v, float) and k.startswith('delta_') and 'pct' not in k else (r(v, 4) if isinstance(v, float) else v))
                       for k, v in row.items()} for row in table],
            'worst': worst, 'breakdown_worst': [{**x, 'pv': r(x['pv'], 0), 'delta_eve': r(x['delta_eve'], 0)} for x in irrbb.item_breakdown(curve, worst, base)],
            'breakdown_up': [{**x, 'pv': r(x['pv'], 0), 'delta_eve': r(x['delta_eve'], 0)} for x in irrbb.item_breakdown(curve, 'parallel_up', base)],
            'sensitivity': {'lives': lives, 'delta_eve_parallel_up': [r(v, 0) for v in eve_by_life],
                            'betas': betas, 'delta_nii_parallel_up': [r(v, 0) for v in nii_by_beta]},
            'assumptions': {k: v for k, v in base.__dict__.items() if k != 'extra'},
            'shock_shapes_bp': {'tenors': [0.25, 1, 2, 5, 10, 20, 30], **shocks_bp},
            'replay_2022': {'from': d0.name.strftime('%Y-%m-%d'), 'to': d1.name.strftime('%Y-%m-%d'), 'delta_eve': r(replay, 0),
                            'curve_change_bp': {c: r((d1[c] - d0[c]) * 1e4, 1) for c in par.columns}}}


SHOCK_KNOTS = (0.25, 2.0, 5.0, 10.0, 30.0)
DEPOSIT_LIVES = (2.0, 3.0, 4.0, 5.0)


def g(x, n=8):
    """Round to n significant digits (keeps cash-flow PVs exact enough for the browser to reprice)."""
    return float(f'{float(x):.{n}g}')


def _flows(cf, curve) -> dict:
    """Cash flows as the browser needs them: time, PV today and today's zero rate (bp) at that time."""
    t = np.asarray(cf.times, float)
    z = curve.zero(np.minimum(np.maximum(t, 1e-6), curve.times[-1])) * 1e4
    return {'t': [g(x, 7) for x in t], 'w': [g(x) for x in cf.amounts * curve.df(t)], 'z': [g(x, 7) for x in z]}


def _zero_bp(curve, t) -> float:
    return float(curve.zero(min(max(t, 1e-6), curve.times[-1])) * 1e4)


def shocklab_section(par: pd.DataFrame, learned: list | None = None) -> dict:
    """Everything the browser needs to reprice the bank and the hedge book under any curve shock.

    The page applies the same rule as rateslab.irrbb: shifted PV = sum(PV_i * exp(-s(t_i) * 1e-4 * t_i)),
    with the Basel post-shock floor. `check` holds the Python results for the preset shocks so the
    page and the tests can confirm the browser reproduces them.
    """
    tenors = np.array([TENORS[c] for c in par.columns])
    curve = bootstrap_par(tenors, par.iloc[-1].to_numpy())
    a = irrbb.BankAssumptions()
    items = irrbb.balance_sheet(curve, a)
    payload = []
    for it in items:
        row = {'item': it.name, 'side': it.side, 'balance': g(it.balance), 'tau': it.reprice_tau, 'share': it.reprice_share,
               'beta': it.beta, 'z_tau': g(_zero_bp(curve, it.reprice_tau), 7), 'flows': _flows(it.flows, curve)}
        if it.name.startswith('Non-maturity deposits, core'):
            row['beta_rule'] = 'deposit'
            row['flows_by_life'] = {f'{L:g}': _flows(irrbb.runoff(it.balance, a.deposit_rate, L), curve) for L in DEPOSIT_LIVES}
        elif it.name.startswith('Non-maturity deposits, non-core'):
            row['beta_rule'] = 'deposit_noncore'
        payload.append(row)

    # 2022 move: change in zero rates between the end-2021 and end-Oct-2022 curves, applied to today's curve
    d0, d1 = par.loc[:'2021-12-31'].iloc[-1], par.loc[:'2022-10-31'].iloc[-1]
    c0, c1 = bootstrap_par(tenors, d0.to_numpy()), bootstrap_par(tenors, d1.to_numpy())
    mgrid = np.round(np.arange(0.25, 30.01, 0.25), 4)
    move = [g((_zero_bp(c1, t) - _zero_bp(c0, t)), 6) for t in mgrid]

    # Hedge book on today's curve, with today's hedge ratios (PCA on the last 750 days)
    clean = par.dropna(subset=PCA_TENORS)
    window = (clean[PCA_TENORS].diff() * 1e4).iloc[-hedging.PCA_WINDOW:]
    loadings = pca(window)['loadings']
    cov = np.cov(window.to_numpy(), rowvar=False)
    bk = hedging.book()
    inst = [par_bond(curve, m) for m in hedging.HEDGE_TENORS]
    hr = hedging.hedge_ratios(curve, bk, inst, loadings, cov)
    hr['kr_learned'] = hr['key_rate'] + np.asarray(learned if learned is not None else np.zeros(len(inst)))

    def move_shift(t):
        return np.interp(np.asarray(t, float), mgrid, move)

    presets = {**irrbb.SHOCKS, 'move_2022': move_shift}
    base_eve = irrbb.eve(items, curve)
    check = {}
    for k, f in presets.items():
        s = irrbb.floored_shift(curve, f)
        hedge = {}
        dbook = bk.shifted_pv(curve, s) - bk.pv(curve)
        dinst = np.array([x.shifted_pv(curve, s) - x.pv(curve) for x in inst])
        for m in hedging.METHODS:
            hedge[m] = r(dbook + hr[m] @ dinst, 0)
        check[k] = {'delta_eve': r(irrbb.eve(items, curve, s) - base_eve, 0), 'delta_nii': r(irrbb.nii_change(items, s), 0), 'hedge': hedge,
                    'at_knots_bp': [r(s(t), 2) for t in SHOCK_KNOTS]}
    return {
        'as_of': par.index[-1].strftime('%Y-%m-%d'), 'tier1': 0.15 * a.size * 0.8, 'limit_pct_tier1': -0.15,
        'sizes_bp': irrbb.SIZES, 'knots': list(SHOCK_KNOTS), 'deposit_lives': list(DEPOSIT_LIVES),
        'assumptions': {'deposit_core_life': a.deposit_core_life, 'deposit_beta': a.deposit_beta},
        'items': payload, 'base_eve': r(base_eve, 0),
        'move_2022': {'from': d0.name.strftime('%Y-%m-%d'), 'to': d1.name.strftime('%Y-%m-%d'), 'grid': mgrid.tolist(), 'bp': move},
        'hedge': {'book': _flows(bk, curve), 'instruments': [_flows(x, curve) for x in inst], 'tenors': list(hedging.HEDGE_TENORS),
                  'ratios': {m: [g(v) for v in hr[m]] for m in hedging.METHODS}, 'names': hedging.METHOD_NAMES, 'order': list(hedging.METHODS),
                  'notional': hedging.NOTIONAL},
        'check': check,
    }


def figures(site: dict) -> None:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.size': 9, 'axes.spines.top': False, 'axes.spines.right': False, 'axes.edgecolor': '#c7c7cc',
                         'axes.grid': True, 'grid.color': '#eeeeef'})
    fig_dir = OUT / 'figures'; fig_dir.mkdir(exist_ok=True)
    c = site['curves']
    fig, ax = plt.subplots(figsize=(8, 3.6))
    ax.plot(c['grid'], np.array(c['boot_forward']) * 100, color='#f47230', lw=1.2, label='Bootstrap 3M forward')
    ax.plot(c['grid'], np.array(c['nss_forward']) * 100, color='#257de0', lw=2, label='NSS instantaneous forward')
    ax.plot(c['grid'], np.array(c['nss_zero']) * 100, color='#1d1d1f', lw=1, ls='--', label='NSS zero')
    ax.set_xlabel('Maturity (years)'); ax.set_ylabel('%'); ax.legend(frameon=False, fontsize=8)
    ax.set_title(f"Treasury curve on {c['latest_date']}: bootstrap forwards kink at every input, NSS is smooth", loc='left', fontsize=10)
    fig.tight_layout(); fig.savefig(fig_dir / 'curves.png', dpi=150); plt.close(fig)

    p = site['pca']['by_period']['Full sample']
    fig, ax = plt.subplots(figsize=(6.5, 3.4))
    for k, (name, col) in enumerate((('Level', '#257de0'), ('Slope', '#f47230'), ('Curvature', '#00b894'))):
        ax.plot(site['pca']['tenors'], p['loadings'][k], marker='o', color=col, label=f"{name} ({p['explained'][k]:.0%})")
    ax.axhline(0, color='#c7c7cc', lw=.8); ax.legend(frameon=False, fontsize=8)
    ax.set_title('Principal components of daily Treasury yield changes', loc='left', fontsize=10)
    fig.tight_layout(); fig.savefig(fig_dir / 'pca.png', dpi=150); plt.close(fig)

    h = site['hedging']['rolling_std']
    d = pd.to_datetime(h['dates'])
    fig, ax = plt.subplots(figsize=(8, 3.4))
    for m, col in (('dv01', '#8e8e93'), ('pca', '#00b894'), ('key_rate', '#257de0')):
        ax.plot(d, np.array(h[m], float) / 1e3, color=col, lw=1.1, label=site['hedging']['methods'][m])
    ax.set_yscale('log'); ax.set_ylabel('Residual daily P&L std, $k (log)'); ax.legend(frameon=False, fontsize=8)
    ax.set_title('Out-of-sample hedge residuals, rolling 3 months', loc='left', fontsize=10)
    fig.tight_layout(); fig.savefig(fig_dir / 'hedging.png', dpi=150); plt.close(fig)


def fmt_money(x):
    return f"{x / 1e6:,.1f}M" if abs(x) < 1e9 else f"{x / 1e9:,.2f}B"


def readme_tables(site: dict) -> str:
    c, p, h, i = site['curves'], site['pca'], site['hedging'], site['irrbb']
    err = c['boot_max_reprice_error_bp']
    reprice = 'error below 1e-9 bp' if err < 1e-9 else f'largest error {err:.1e} bp'
    out = [f"*Data {site['meta']['first']} to {site['meta']['last']} ({site['meta']['days']:,} days). Regenerated by GitHub Actions.*", '',
           f"**Curves.** Bootstrap reprices every input ({reprice}). Nelson-Siegel-Svensson fit error (weekly, all history): "
           f"median {c['nss_rmse_median_bp']:.1f} bp, 95th percentile {c['nss_rmse_p95_bp']:.1f} bp.", '',
           '**Principal components of daily yield changes** (share of variance)', '',
           '| Period | Days | Level | Slope | Curvature |', '|---|---:|---:|---:|---:|']
    for name, v in p['by_period'].items():
        e = v['explained']
        out.append(f"| {name} | {v['days']:,} | {e[0]:.1%} | {e[1]:.1%} | {e[2]:.1%} |")
    out += ['', f"**Out-of-sample hedge test** ({h['book']}; daily P&L from curve moves, {h['first']} to {h['last']})", '',
            '| Period | ' + ' | '.join(h['methods'][m] for m in h['order']) + ' |', '|---|' + '---:|' * len(h['order'])]
    for period in hedging.PERIODS:
        rows = {x['method']: x for x in h['summary'] if x['period'] == period}
        cells = []
        for m in h['order']:
            x = rows[m]
            cells.append(f"${x['std'] / 1e3:,.0f}k" + ('' if m == 'unhedged' else f" ({x['residual_share']:.1%})"))
        out.append(f"| {period} | " + ' | '.join(cells) + ' |')
    gross = {x['method']: x['gross_hedge'] for x in h['summary'] if x['period'] == 'Full sample'}
    out += ['', 'Daily P&L standard deviation; in brackets, the risk left as a share of the unhedged standard deviation. '
            f"Average gross hedge notional: DV01 ${gross['dv01'] / 1e6:,.0f}M, key-rate ${gross['key_rate'] / 1e6:,.0f}M, PCA ${gross['pca'] / 1e6:,.0f}M, "
            f"min-variance ${gross['min_var'] / 1e6:,.0f}M.", '']
    dg = h.get('diagnostics')
    if dg:
        cols = ['key_rate', 'min_var_750', 'mv_factor3', 'mv_factor1', 'pca3_750', 'pca3_oracle', 'pca3_neutral_then_mv']
        short = {'key_rate': 'Key rates', 'min_var_750': 'Min-var, full cov.', 'mv_factor3': 'Min-var, 3-factor risk model',
                 'mv_factor1': 'Min-var, 1-factor risk model', 'pca3_750': 'PCA factor-neutral (published)',
                 'pca3_oracle': 'PCA factor-neutral, look-ahead', 'pca3_neutral_then_mv': 'PCA factor-neutral + spare d.o.f. on variance'}
        out += ['**Why the PCA hedge leaves more risk, and what fixes it** (risk left, share of the unhedged daily standard deviation; '
                '750-day windows; risk models are k factors plus specific variance per tenor)', '',
                '| Period | ' + ' | '.join(short[c] for c in cols) + ' |', '|---|' + '---:|' * len(cols)]
        for row in dg['table']:
            out.append(f"| {row['period']} | " + ' | '.join(f"{row[c]:.1%}" for c in cols) + ' |')
        dm = {row['period']: row for row in dg['table']}
        out += ['', 'Diebold-Mariano t-statistics on squared hedged P&L (Newey-West, 10 lags; positive means worse than key rates): '
                + '; '.join(f"{p}: min-variance {dm[p]['dm_vs_key_rate']['min_var_750']:+.1f}, PCA {dm[p]['dm_vs_key_rate']['pca3_750']:+.1f}"
                            for p in ('Full sample', '2008 crisis', '2013 taper tantrum')) + '.']
        tv = dg['turnover_per_day']
        out += ['', f"Average daily trading (sum of absolute changes in hedge notional): key rates ${tv['key_rate'] / 1e6:.2f}M, "
                f"full-covariance min-variance ${tv['min_var_750'] / 1e6:.2f}M, 3-factor risk model ${tv['mv_factor3'] / 1e6:.2f}M, "
                f"factor-neutral PCA ${tv['pca3_750'] / 1e6:.2f}M. Also tested (see the diagnostics data): 250, 1,500-day and expanding windows, "
                f"a fourth factor (median gross notional ${dg['gross_median']['pca4_750'] / 1e6:,.0f}M, 95th percentile "
                f"${dg['gross_p95']['pca4_750'] / 1e6:,.0f}M per $100M book), Nelson-Siegel factor durations and an EWMA covariance. Look-ahead loadings are "
                "estimated on the evaluation period itself: a benchmark, not a tradable strategy.", '']
        fr = dg.get('frontier')
        if fr:
            cols = ['key_rate', 'min_var_750', 'poet', 'state_varying', 'robust_stressed', 'cvar', 'kr_learned', 'key_rate_6', 'kr6_learned']
            short = {'key_rate': 'Key rates', 'min_var_750': 'Min-var', 'poet': 'POET', 'state_varying': 'State-varying cov.',
                     'robust_stressed': 'Robust (stressed)', 'cvar': 'Min-CVaR', 'kr_learned': 'Key rates + learned',
                     'key_rate_6': 'Key rates, 6 bonds', 'kr6_learned': '6 bonds + learned'}
            out += ['**Methods from current research** (risk left; same out-of-sample test; four bonds unless stated)', '',
                    '| Period | ' + ' | '.join(short[c] for c in cols) + ' |', '|---|' + '---:|' * len(cols)]
            for row in fr['table']:
                out.append(f"| {row['period']} | " + ' | '.join(f"{row[c]:.2%}" for c in cols) + ' |')
            full = next(r for r in fr['table'] if r['period'] == 'Full sample')
            out += ['', 'Diebold-Mariano t vs four-bond key rates, full sample: ' + ', '.join(f"{short[c]} {full['dm_vs_key_rate'][c]:+.1f}" for c in cols[1:]) + '. '
                    'POET: Fan, Liao and Mincheva (2013). State-varying: kernel-weighted covariance in the 10-year rate volatility, after Pelger and Xiong (2022). '
                    'Robust: minimises the worse of normal and stressed variance, the stressed covariance taken from the most volatile 63-day window to date. '
                    'Min-CVaR: Rockafellar and Uryasev (2000). Learned correction: ridge regression of the key-rate-hedged P&L on the hedge bonds\' P&L over the previous '
                    '750 days, in the spirit of decision-focused learning (Elmachtoub and Grigas 2022; Bertsimas and Kallus 2020). '
                    'Checks: a constant correction equal to the average learned one does almost as well '
                    f"({full['kr_avg_correction']:.2%}, look-ahead), so the gain is a stable fix to the key-rate approximation rather than regime learning. "
                    f"The six-bond gain is partly mechanical: the curve is bootstrapped from the benchmark yields, so bonds at 3 and 7 years span its moves. "
                    f"Off the nodes, four bonds leave {full['key_rate_4_off']:.2%} and six {full['key_rate_6_off']:.2%}. "
                    'Every price comes from one fitted curve, so the learned and six-bond results are upper bounds until tested on bond-level prices.', '']
        rb = dg.get('robustness')
        if rb:
            out += ['**Robustness: other books, rebalancing, costs** (risk left; DM t-statistics, positive means the first hedge is worse)', '',
                    '| Book | Period | Key rates | Min-variance | PCA factor-neutral | DM min-var vs key rates | DM PCA vs min-var |',
                    '|---|---|---:|---:|---:|---:|---:|']
            for x in rb['books']:
                out.append(f"| {x['book']} | {x['period']} | {x['key_rate']:.1%} | {x['min_var']:.1%} | {x['pca']:.1%} | "
                           f"{x['dm_min_var_vs_key_rate']:+.1f} | {x['dm_pca_vs_min_var']:+.1f} |")
            rv, cs = rb['rebalance_every_days'], rb['costs']
            out += ['', 'Books with cash flows beyond 20 years cannot be hedged well by any method here: the hedge bonds and the PCA tenors stop '
                    'at 20 years (the 30-year series has a gap in 2002-2006). Base book rebalanced every 5 days: key rates '
                    f"{rv[5]['key_rate']:.1%}, min-variance {rv[5]['min_var']:.1%}, PCA {rv[5]['pca']:.1%}; every 21 days: "
                    f"{rv[21]['key_rate']:.1%}, {rv[21]['min_var']:.1%}, {rv[21]['pca']:.1%}. At {rb['cost_bp']:g} bp of notional per unit traded, "
                    f"annual trading cost is ${cs['key_rate']['cost_per_year'] / 1e3:,.0f}k for key rates, ${cs['min_var']['cost_per_year'] / 1e3:,.0f}k "
                    f"for min-variance and ${cs['pca']['cost_per_year'] / 1e3:,.0f}k for PCA, against annual residual volatility of "
                    f"${cs['key_rate']['residual_sd_per_year'] / 1e3:,.0f}k, ${cs['min_var']['residual_sd_per_year'] / 1e3:,.0f}k and "
                    f"${cs['pca']['residual_sd_per_year'] / 1e3:,.0f}k.", '']
    out += [f"**IRRBB, stylized $10B bank** (curve as of {i['as_of']}; Tier 1 {fmt_money(i['tier1'])})", '',
            '| Basel shock | Delta EVE | % of Tier 1 | Delta NII (12 months) |', '|---|---:|---:|---:|']
    for row in i['table']:
        out.append(f"| {row['name']} | {fmt_money(row['delta_eve'])} | {row['delta_eve_pct_tier1']:.1%} | {fmt_money(row['delta_nii'])} |")
    sv = i['sensitivity']
    out += ['', 'Parallel-up Delta EVE by core deposit life: ' + ', '.join(f"{L:g}y {fmt_money(v)}" for L, v in zip(sv['lives'], sv['delta_eve_parallel_up'])) + '.',
            'Parallel-up Delta NII by deposit beta: ' + ', '.join(f"{b:g} {fmt_money(v)}" for b, v in zip(sv['betas'], sv['delta_nii_parallel_up'])) + '.']
    out += ['', f"Historical replay: the same bank built on the {i['replay_2022']['from']} curve, revalued on the {i['replay_2022']['to']} curve: "
            f"Delta EVE {fmt_money(i['replay_2022']['delta_eve'])}."]
    return '\n'.join(out)


def update_readme(text: str) -> None:
    readme = ROOT / 'README.md'
    s = readme.read_text()
    a, b = '<!-- results:start -->', '<!-- results:end -->'
    if a in s and b in s:
        readme.write_text(s[:s.index(a) + len(a)] + '\n' + text + '\n' + s[s.index(b):])


def main() -> None:
    par = load()
    OUT.mkdir(exist_ok=True); WEB.mkdir(parents=True, exist_ok=True)
    site = {'meta': {'first': par.index[0].strftime('%Y-%m-%d'), 'last': par.index[-1].strftime('%Y-%m-%d'), 'days': int(len(par)),
                     'tenors': list(par.columns), 'source': 'FRED, H.15 Treasury constant maturity (public domain)'}}
    site['curves'] = curve_section(par)
    print('curves done')
    site['pca'] = pca_section(par)
    print('pca done')
    site['hedging'], pnl = hedge_section(par)
    pnl.round(2).to_csv(OUT / 'hedge_pnl.csv')
    site['hedging']['diagnostics'] = hedge_diagnostics.summary(par)
    site['hedging']['diagnostics']['robustness'] = hedge_diagnostics.robustness(par)
    site['hedging']['diagnostics']['frontier'] = hedge_diagnostics.frontier(par)
    print('hedging done')
    site['irrbb'] = irrbb_section(par)
    print('irrbb done')
    site['shocklab'] = shocklab_section(par, pnl.attrs.get('learned_correction'))
    print('shock lab done')
    (WEB / 'site.json').write_text(json.dumps(site, separators=(',', ':')))
    (OUT / 'summary.json').write_text(json.dumps({k: v for k, v in site.items() if k not in ('curves', 'shocklab')} | {'curves': {k: v for k, v in site['curves'].items() if k not in ('nss_rmse_history',)}}, indent=1))
    figures(site)
    md = readme_tables(site)
    (OUT / 'RESULTS.md').write_text(md + '\n')
    update_readme(md)
    print(md)


if __name__ == '__main__':
    main()
