"""Build the ALCO memo (PDF) from the Treasury data and rateslab.irrbb.

    python reports/alco/build.py        # writes reports/RatesLab_ALCO_Memo.pdf

All numbers come from reports/alco/analysis.py. Needs matplotlib and playwright (with Chromium).
"""
from __future__ import annotations

import asyncio
import io
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager

from analysis import LIMIT, LIVES, TARGET, compute

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / 'RatesLab_ALCO_Memo.pdf'

for f in font_manager.findSystemFonts():
    if 'Inter' in f:
        font_manager.fontManager.addfont(f)
plt.rcParams.update({'font.family': ['Inter', 'DejaVu Sans'], 'font.size': 8, 'svg.fonttype': 'none',
                     'axes.spines.top': False, 'axes.spines.right': False, 'axes.edgecolor': '#c7c7cc',
                     'axes.labelcolor': '#666666', 'xtick.color': '#666666', 'ytick.color': '#666666',
                     'axes.grid': True, 'grid.color': '#ececf0', 'grid.linewidth': .6, 'axes.axisbelow': True})
BLUE, ORANGE, AQUA, VIOLET, GRAY, RED = '#257de0', '#f47230', '#00b894', '#6a4ce2', '#8e8e93', '#c62828'
TENORS = ['3M', '6M', '1Y', '2Y', '3Y', '5Y', '7Y', '10Y', '20Y', '30Y']
YEARS = {'3M': .25, '6M': .5, '1Y': 1, '2Y': 2, '3Y': 3, '5Y': 5, '7Y': 7, '10Y': 10, '20Y': 20, '30Y': 30}


def M(x, d=0):
    s = '−' if x < 0 else ''
    a = abs(x)
    return f'{s}${a / 1e9:.2f}B' if a >= 1e9 else f'{s}${a / 1e6:,.{d}f}M'


def P(x, d=1):
    return f'{x * 100:.{d}f}%'.replace('-', '−')


def bp(x):
    return ('+' if x >= 0 else '−') + f'{abs(x):.0f} bp'


def day(ts):
    return f'{ts.day} {ts:%B %Y}'


def svg(fig) -> str:
    buf = io.StringIO()
    fig.savefig(buf, format='svg', bbox_inches='tight', pad_inches=.02)
    plt.close(fig)
    s = buf.getvalue()
    return s[s.index('<svg'):]


# ---------------------------------------------------------------- figures
def fig_curves(s) -> str:
    fig, ax = plt.subplots(figsize=(3.5, 1.85))
    x = [YEARS[t] for t in TENORS]
    for row, col, lw, lab in ((s['par_y'], GRAY, 1.2, 'One year ago'), (s['par_q'], ORANGE, 1.4, 'End of August'), (s['par_now'], BLUE, 2.0, 'Now')):
        ax.plot(x, [row[t] * 100 for t in TENORS], color=col, lw=lw, marker='o', ms=2.6, label=f'{lab} ({row.name:%d %b %Y})')
    ax.set_xlabel('Maturity (years)'); ax.set_ylabel('Par yield, %')
    ax.legend(frameon=False, fontsize=6.8, loc='lower right')
    return svg(fig)


def fig_items(s) -> str:
    short = {'Cash and reserves': 'Cash', 'Treasury securities (1-10Y ladder)': 'Treasury ladder', 'Residential mortgages (30Y fixed)': '30Y mortgages',
             'Commercial loans (floating, 3M reset)': 'Floating C&I loans', 'CRE loans (5Y fixed)': '5Y CRE loans', 'Non-maturity deposits, core': 'Core deposits',
             'Non-maturity deposits, non-core': 'Non-core deposits', 'Time deposits (3M-2Y)': 'Time deposits', 'Wholesale funding (3M)': 'Wholesale funding'}
    it = s['items'][::-1]
    fig, ax = plt.subplots(figsize=(3.4, 2.45))
    names = [short.get(x['item'], x['item']) for x in it]
    vals = [x['delta_eve'] / 1e6 for x in it]
    ax.barh(names, vals, color=[RED if v < 0 else BLUE for v in vals], height=.62)
    for k, v in enumerate(vals):
        ax.text(v + (6 if v >= 0 else -6), k, '0' if abs(v) < .5 else f'{v:+,.0f}', va='center', ha='left' if v >= 0 else 'right', fontsize=6.8, color='#444444')
    ax.axvline(0, color='#8e8e93', lw=.8)
    ax.set_xlim(min(vals) * 1.35, max(vals) * 1.35)
    ax.set_xlabel('$M, parallel +200 bp')
    ax.tick_params(axis='y', labelsize=7.2); ax.grid(axis='y', visible=False)
    return svg(fig)


def fig_hedge(s) -> str:
    before, after = s['pos']['rows'], s['best']['after']['rows']
    fig, ax = plt.subplots(figsize=(7.1, 1.6))
    n = len(before)
    xs = range(n)
    ax.bar([x - .19 for x in xs], [r['pct'] * 100 for r in before], width=.36, color=BLUE, label='Today, no hedge')
    ax.bar([x + .19 for x in xs], [r['pct'] * 100 for r in after], width=.36, color=AQUA,
           label=f"With {M(s['best']['notional'], 2)} {s['best']['m']:.0f}-year pay-fixed swap")
    ax.axhline(LIMIT * 100, color=RED, lw=1, ls='--')
    ax.text(n - .45, LIMIT * 100 - 1.6, 'Outlier test, −15% of Tier 1', color=RED, fontsize=6.8, ha='right', va='top')
    ax.axhline(0, color='#8e8e93', lw=.8)
    ax.set_xticks(list(xs), [r['name'] for r in before])
    ax.tick_params(labelsize=7)
    ax.set_ylabel('Delta EVE, % of Tier 1')
    ax.legend(frameon=False, fontsize=6.8, ncol=2, loc='upper left', bbox_to_anchor=(0, 1.22))
    return svg(fig)


# ---------------------------------------------------------------- tables
def position_table(s) -> str:
    q = {r['shock']: r for r in s['pos_q']['rows']}
    rows = ''.join(f"""<tr><td>{r['name']}</td><td class="num">{M(r['delta_eve'])}</td><td class="num{' bad' if r['pct'] < LIMIT else ''}">{P(r['pct'])}</td>
      <td class="num muted">{P(q[r['shock']]['pct'])}</td><td>{'<span class="tag fail">Breach</span>' if r['pct'] < LIMIT else ('<span class="tag watch">Within 2 pts</span>' if r['pct'] < LIMIT + .02 else '<span class="tag pass">Within</span>')}</td>
      <td class="num">{M(r['delta_nii'], 1)}</td></tr>""" for r in s['pos']['rows'])
    return f"""<table class="t"><thead><tr><th>Basel shock (USD)</th><th class="num">Delta EVE</th><th class="num">% of Tier 1</th><th class="num">End of August</th><th>Outlier test</th><th class="num">Delta NII, 12 months</th></tr></thead>
      <tbody>{rows}</tbody></table>"""


def deposit_table(s) -> str:
    base = s['assump']
    sec = ' class="sec"'
    life = ''.join(f"<tr{sec if L == base.deposit_core_life else ''}><td>{L:g} years</td><td class='num'>{M(s['lives'][L]['delta_eve'])}</td><td class='num bad'>{P(s['lives'][L]['pct'])}</td>"
                   f"<td class='num'>{P(s['best']['by_life'][L])}</td></tr>" for L in LIVES)
    beta = ''.join(f"<tr{sec if b == base.deposit_beta else ''}><td>{b:g}</td><td class='num'>{M(v, 1)}</td></tr>" for b, v in s['betas'].items())
    return f"""<table class="t small"><thead><tr><th>Core deposit life</th><th class="num">Delta EVE, +200</th><th class="num">% of Tier 1</th><th class="num">With proposed swap</th></tr></thead><tbody>{life}</tbody></table>
      <table class="t small"><thead><tr><th>Deposit beta</th><th class="num">Delta NII, +200 bp</th></tr></thead><tbody>{beta}</tbody></table>"""


def options_table(s) -> str:
    out = []
    for o in s['options']:
        r = {x['shock']: x for x in o['after']['rows']}
        w = o['after']['worst']
        out.append(f"""<tr{' class="sec"' if o is s['best'] else ''}><td>{o['m']:.0f}-year</td><td class="num">{M(o['notional'], 2)}</td><td class="num">{P(o['rate'], 2)}</td>
          <td class="num">{M(o['pv01'], 2)}</td><td class="num">{P(w['pct'])} <span class="muted">({w['name'].lower()})</span></td>
          <td class="num">{P(r['steepener']['pct'])}</td><td class="num">{P(o['by_life'][3.0])}</td><td class="num">{M(o['carry'], 1)}</td></tr>""")
    return f"""<table class="t small"><thead><tr><th>Pay-fixed swap</th><th class="num">Notional</th><th class="num">Fixed rate</th><th class="num">Gain per +1 bp</th>
      <th class="num">Worst shock after</th><th class="num">Steepener after</th><th class="num">Worst, 3-year deposit life</th><th class="num">Carry, first year</th></tr></thead>
      <tbody>{''.join(out)}</tbody></table>"""


# ---------------------------------------------------------------- memo
def build_html(s) -> str:
    css = (HERE / 'memo.css').read_text()
    pos, best, rp = s['pos'], s['best'], s['replay']
    up = pos['rows'][0]
    worst_after = best['after']['worst']
    n, q, y = s['par_now'], s['par_q'], s['par_y']
    ch = {t: (n[t] - q[t]) * 1e4 for t in ('3M', '2Y', '10Y', '30Y')}
    chy = {t: (n[t] - y[t]) * 1e4 for t in ('3M', '2Y', '10Y', '30Y')}
    steep = pos['rows'][2]
    after = {r['shock']: r for r in best['after']['rows']}
    items = {x['item']: x['delta_eve'] for x in s['items']}
    mort, ust, cre = items['Residential mortgages (30Y fixed)'], items['Treasury securities (1-10Y ladder)'], items['CRE loans (5Y fixed)']
    core = items['Non-maturity deposits, core']
    others = sorted(s['options'], key=lambda o: o['notional'], reverse=True)
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{css}</style></head><body>
<header class="top"><span class="brand">RatesLab · Asset-Liability Committee</span><span>Data as of {day(s['as_of'])}</span></header>
<div class="memo-title">MEMORANDUM</div>
<table class="memo">
<tr><td>To</td><td>Asset-Liability Committee (ALCO)</td></tr>
<tr><td>From</td><td>Yunhao (Cayden) Wan, Treasury and interest rate risk</td></tr>
<tr><td>Date</td><td>{day(s['as_of'])} (Treasury curve close)</td></tr>
<tr><td>Subject</td><td><b>Interest rate risk in the banking book: the +200 bp shock breaches the outlier test; proposed swap hedge</b></td></tr>
</table>
<span class="illus">Illustrative $10B bank. The balance sheet and deposit behaviour are assumptions; the curve and the shock rules are real.</span>
<div class="rule"></div>

<div class="box"><h2>Decisions requested</h2><ol class="findings">
<li><b>Note the breach.</b> Under the Basel parallel +200 bp shock, economic value of equity (EVE) falls {M(-up['delta_eve'])}, or {P(-up['pct'])} of Tier 1 capital,
against a supervisory outlier threshold of 15%. The position is the same as at the end of August ({P(-s['pos_q']['rows'][0]['pct'])}): the breach is structural, not caused by this quarter's rate moves.</li>
<li><b>Approve a {M(best['notional'], 2)} {best['m']:.0f}-year pay-fixed interest rate swap</b> (pay {P(best['rate'], 2)} fixed, receive 3-month floating).
It brings the worst shock to {P(worst_after['pct'])} of Tier 1, keeps every other shock within the limit, and costs about {M(-best['carry'], 1)} a year in carry at today's rates.</li>
<li><b>Commission a deposit behaviour study before the next ALCO.</b> The answer depends most on how long core deposits stay. At a 2-year average life the hedged bank still breaches ({P(best['by_life'][2.0])}).</li>
</ol></div>

<h2>1. Rates this quarter</h2>
<div class="cols w"><div>
<p>Since the end of August the curve rose and flattened. The 3-month bill is up {bp(ch['3M'])}, the 2-year {bp(ch['2Y'])}, the 10-year {bp(ch['10Y'])} and the 30-year {bp(ch['30Y'])}.
Over the year the move is larger and led by the front end: 2-year {bp(chy['2Y'])}, 10-year {bp(chy['10Y'])}.</p>
<table class="t small"><thead><tr><th>Par yield</th><th class="num">{y.name:%d %b %Y}</th><th class="num">{q.name:%d %b %Y}</th><th class="num">{n.name:%d %b %Y}</th><th class="num">Quarter</th></tr></thead><tbody>
{''.join(f"<tr><td>{t}</td><td class='num'>{y[t] * 100:.2f}%</td><td class='num'>{q[t] * 100:.2f}%</td><td class='num'><b>{n[t] * 100:.2f}%</b></td><td class='num'>{bp((n[t] - q[t]) * 1e4)}</td></tr>" for t in ('3M', '2Y', '5Y', '10Y', '30Y'))}
<tr><td>2s10s slope</td><td class="num">{bp((y['10Y'] - y['2Y']) * 1e4)}</td><td class="num">{bp((q['10Y'] - q['2Y']) * 1e4)}</td><td class="num"><b>{bp((n['10Y'] - n['2Y']) * 1e4)}</b></td><td class="num">{bp(((n['10Y'] - n['2Y']) - (q['10Y'] - q['2Y'])) * 1e4)}</td></tr>
</tbody></table>
<p class="note">U.S. Treasury constant-maturity par yields (FRED, H.15).</p></div>
<figure>{fig_curves(s)}<figcaption><b>Figure 1.</b> Treasury par curve now, at the end of August and one year ago.</figcaption></figure></div>

<h2>2. Position under the six Basel shocks</h2>
<p>EVE is assets minus liabilities, each priced from its cash flows on today's zero curve. Each shock moves the zero curve by maturity
(USD: parallel 200 bp, short 300 bp, long 150 bp) with the Basel post-shock floor. NII is the 12-month change on a constant balance sheet. Tier 1 is {M(pos['tier1'], 2)}.</p>
{position_table(s)}
<p>Two shocks matter. <b>Parallel up</b> breaches by {P(LIMIT - up['pct'])} of Tier 1. The <b>steepener</b> ({P(steep['pct'])}) is within the limit but only {P(steep['pct'] - LIMIT)} from it.
Rising rates cut EVE but add to NII: long fixed-rate loans funded by deposits.</p>

<h2>3. What drives the loss</h2>
<div class="cols w"><div>
<p>Under +200 bp the long fixed-rate assets lose most: 30-year mortgages {M(mort)}, the Treasury ladder {M(ust)} and 5-year CRE loans {M(cre)}.
Core deposits offset part of it ({M(core)}): they are modelled as a slowly running-off liability, so their value falls when rates rise, which helps equity.</p>
<p>That offset is an assumption, not a contract. The table shows the parallel-up result for other core deposit lives, and the 12-month NII result for other deposit betas.
Every life from 2 to 5 years breaches without a hedge. A faster run-off (shorter life) means less offset and a larger loss.</p>
{deposit_table(s)}
<p class="note">Core deposits are {P(s['assump'].deposit_core_share, 0)} of non-maturity deposits. Base case: life {s['assump'].deposit_core_life:g} years, beta {s['assump'].deposit_beta:g} (shaded).</p>
</div><figure>{fig_items(s)}<figcaption><b>Figure 2.</b> Change in economic value by balance-sheet item, parallel +200 bp. Liabilities that lose value add to equity.</figcaption></figure></div>

<h2>4. Hedge options</h2>
<p>A pay-fixed swap gains value when rates rise, so it offsets the long fixed-rate assets. Each option below is sized to the smallest notional (in $50M steps) that brings the parallel-up shock to {P(TARGET, 0)} of Tier 1,
leaving a 3-point buffer to the limit. Swaps are valued on the Treasury curve.</p>
{options_table(s)}
<figure>{fig_hedge(s)}<figcaption><b>Figure 3.</b> Delta EVE as a share of Tier 1 under each Basel shock, before and after the proposed swap.</figcaption></figure>
<p><b>Recommendation: the {best['m']:.0f}-year swap, {M(best['notional'], 2)} notional.</b> It needs the least notional ({M(others[0]['notional'], 2)} for the {others[0]['m']:.0f}-year) and has the lowest carry cost, because
a longer swap has more value sensitivity per dollar. It is the only option that stays inside the limit if core deposits last 3 years instead of 4. It also helps most against the steepener ({P(steep['pct'])} to {P(after['steepener']['pct'])}), since the loss there comes from long rates.
The cost is in the down shocks: parallel down now gains {P(after['parallel_down']['pct'])} of Tier 1 instead of {P(pos['rows'][1]['pct'])}, and 12-month NII in parallel down falls by {M(-after['parallel_down']['delta_nii'], 1)} instead of {M(-pos['rows'][1]['delta_nii'], 1)},
because the swap's floating leg reprices too. Both stay well inside any reasonable limit.</p>

<h2>5. History check: 2022</h2>
<p>The same balance sheet, built on the {day(rp['from'])} curve and revalued on the {day(rp['to'])} curve, loses {M(-rp['delta_eve'])} of economic value, {P(-rp['pct'], 0)} of Tier 1.
In those ten months the 3-month yield rose {bp(rp['chg']['3M'])}, the 2-year {bp(rp['chg']['2Y'])} and the 10-year {bp(rp['chg']['10Y'])}: larger than the 200 bp parallel shock at the front end.
The Basel shocks are not a worst case. A move of the 2022 size is the reason to hold a buffer below the limit rather than sit at it.</p>

<h2>6. Assumptions and limitations</h2>
<div class="cols"><div><ul>
<li>Balance sheet: cash 5%, Treasury ladder 20%, 30-year fixed mortgages 25% (CPR {P(s['assump'].mortgage_cpr, 0)}), floating commercial loans 40%, 5-year fixed CRE 10%; non-maturity deposits 60%, time deposits 15%, wholesale funding 10%, equity 15%. Tier 1 is 80% of equity.</li>
<li>Mortgage prepayment is a constant rate. Real prepayments slow when rates rise, so the +200 bp mortgage loss is understated.</li>
<li>EVE excludes equity and uses risk-free discounting, as the Basel standard allows; no credit spreads or commercial margins.</li>
</ul></div><div><ul>
<li>NII uses a repricing gap on a constant balance sheet over 12 months; no new business, no change in deposit mix.</li>
<li>Swaps are discounted on the Treasury curve. A real hedge would use SOFR swaps; the SOFR-Treasury basis, collateral and margin are not modelled.</li>
<li>Swap results are full revaluations, so they include convexity. The swap is sized on today's curve and balance sheet and must be re-sized as either changes.</li>
</ul></div></div>
<p class="sig">Prepared by Yunhao (Cayden) Wan. Independent research for education; not a recommendation to any real institution.</p>

<footer>Generated by reports/alco/build.py from the Treasury data in github.com/Caydenwan/RatesLab. Every number is recomputed when the data refreshes.
The interactive shock lab at rateslab-workbench.vercel.app reprices the same bank under any curve move.</footer>
</body></html>"""


async def to_pdf(html: str) -> None:
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        b = await p.chromium.launch()
        page = await b.new_page()
        await page.set_content(html, wait_until='load')
        await page.pdf(path=str(OUT), format='Letter', print_background=True,
                       margin={'top': '0.55in', 'bottom': '0.6in', 'left': '0.65in', 'right': '0.65in'},
                       display_header_footer=True, header_template='<span></span>',
                       footer_template='<div style="font-size:7px;color:#888;width:100%;text-align:center;font-family:Inter">'
                                       'RatesLab ALCO memo · page <span class="pageNumber"></span> of <span class="totalPages"></span></div>')
        await b.close()


def main() -> None:
    s = compute()
    html = build_html(s)
    (HERE / 'memo.html').write_text(html)
    asyncio.run(to_pdf(html))
    print('written', OUT)


if __name__ == '__main__':
    main()
