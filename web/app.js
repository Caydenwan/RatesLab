// RatesLab website. All numbers come from data/site.json, written by rateslab.study in CI.
'use strict';

const C = {blue: '#257de0', orange: '#f47230', green: '#00b894', gray: '#8e8e93', purple: '#6a4ce2', ink: '#1d1d1f'};
const METHOD_COLORS = {unhedged: '#c7c7cc', dv01: C.gray, key_rate: C.blue, pca: C.green, min_var: C.purple, kr_learned: C.orange};
const SHOCK_COLORS = {parallel_up: '#b23c41', parallel_down: '#1b64be', steepener: C.orange, flattener: C.purple, short_up: '#e8a33d', short_down: C.green};
const state = {curveView: 'par', period: 'Full sample'};
let D = null;

const $ = s => document.querySelector(s);
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
const pct = (x, d = 2) => x === null || x === undefined ? '–' : (100 * x).toFixed(d) + '%';
const bp = x => (x >= 0 ? '+' : '') + Math.round(x) + ' bp';
const money = x => { const a = Math.abs(x), s = x < 0 ? '−' : ''; return a >= 1e9 ? `${s}$${(a / 1e9).toFixed(2)}B` : a >= 1e6 ? `${s}$${(a / 1e6).toFixed(1)}M` : `${s}$${Math.round(a / 1e3)}k`; };
const narrow = () => window.innerWidth < 640;
function divColor(t) {
  const a = Math.min(1, Math.abs(t)), g = [239, 239, 239], hi = t >= 0 ? [27, 100, 190] : [208, 57, 58];
  const c = g.map((v, i) => Math.round(v + (hi[i] - v) * a));
  return `background:rgb(${c.join(',')});color:${a > .55 ? '#fff' : '#1d1d1f'}`;
}
const charts = new Map();
function draw(id, option, height) {
  const el = document.getElementById(id);
  if (!el || !window.echarts) return null;
  if (height) el.style.height = height + 'px';
  let c = charts.get(id);
  if (!c) { c = echarts.init(el); charts.set(id, c); }
  c.setOption({textStyle: {fontFamily: '-apple-system,BlinkMacSystemFont,"Segoe UI",Inter,sans-serif'}, animationDuration: 250, ...option}, true);
  return c;
}
window.addEventListener('resize', () => charts.forEach(c => c.resize()));
const AXIS = {axisLine: {lineStyle: {color: '#d2d2d7'}}, axisLabel: {color: '#6e6e73'}, splitLine: {lineStyle: {color: '#f0f0f3'}}};
const TIP = {backgroundColor: '#fff', borderColor: '#e6e6eb', textStyle: {color: '#1d1d1f', fontSize: 12}, extraCssText: 'box-shadow:0 4px 18px #0000001a;border-radius:10px;'};
const segs = (id, items, on) => `<div class="segs" id="${id}">${items.map(([v, l]) => `<button class="seg ${v === on ? 'on' : ''}" data-v="${v}">${esc(l)}</button>`).join('')}</div>`;
function bindSegs(id, fn) {
  $('#' + id).addEventListener('click', e => { const b = e.target.closest('[data-v]'); if (!b) return;
    $('#' + id).querySelectorAll('.seg').forEach(s => s.classList.toggle('on', s === b)); fn(b.dataset.v); });
}
const TENOR_YEARS = {'1M': 1 / 12, '3M': .25, '6M': .5, '1Y': 1, '2Y': 2, '3Y': 3, '5Y': 5, '7Y': 7, '10Y': 10, '20Y': 20, '30Y': 30};

// ---------------------------------------------------------------- page
function render() {
  const m = D.meta, c = D.curves, h = D.hedging, i = D.irrbb;
  const full = Object.fromEntries(h.summary.filter(r => r.period === 'Full sample').map(r => [r.method, r]));
  const up = i.table.find(r => r.shock === 'parallel_up');
  const lp = c.latest_par;
  $('#app').innerHTML = `
  <section class="hero"><span class="pill">${m.days.toLocaleString()} trading days · 11 tenors · ${esc(m.first.slice(0, 4))} to ${esc(m.last)}</span>
    <h1>How much interest rate risk does a DV01 hedge miss?</h1>
    <p>Treasury curves built every day since 1990, the factors that move them, hedges tested out of sample on real curve moves,
    and what the curve means for a bank's capital under the Basel IRRBB shocks.</p></section>

  <div class="kpis four">
    <div class="kpi"><span>10Y Treasury (${esc(c.latest_date)})</span><strong>${pct(lp['10Y'])}</strong><small>2Y ${pct(lp['2Y'])} · 30Y ${pct(lp['30Y'])}</small></div>
    <div class="kpi"><span>2s10s slope</span><strong>${bp((lp['10Y'] - lp['2Y']) * 1e4)}</strong><small>3M-10Y ${bp((lp['10Y'] - lp['3M']) * 1e4)}</small></div>
    <div class="kpi"><span>Risk left by a parallel DV01 hedge</span><strong>${pct(full.dv01.residual_share, 0)}</strong><small>key-rate hedge: ${pct(full.key_rate.residual_share, 1)}</small></div>
    <div class="kpi"><span>Bank EVE, +200 bp</span><strong>${pct(up.delta_eve_pct_tier1, 0)}</strong><small>of Tier 1 (outlier test: −15%)</small></div>
  </div>

  <div class="card" id="curve"><div class="row-head"><div><h2>The curve</h2><p class="sub" id="curve-sub"></p></div>
    ${segs('cview', [['par', 'Par yields'], ['zero', 'Zero: bootstrap vs NSS'], ['forward', 'Forwards: bootstrap vs NSS']], state.curveView)}</div>
    <div id="curvechart" class="chart"></div>
    <div class="grid3 mt">
      <div class="kpi"><span>Bootstrap repricing error</span><strong>${c.boot_max_reprice_error_bp < 1e-9 ? '&lt;1e-9 bp' : c.boot_max_reprice_error_bp.toExponential(1) + ' bp'}</strong><small>matches QuantLib to 1e-10 in discount factors</small></div>
      <div class="kpi"><span>NSS fit error, median</span><strong>${c.nss_rmse_median_bp.toFixed(1)} bp</strong><small>95th percentile ${c.nss_rmse_p95_bp.toFixed(1)} bp, weekly since 1990</small></div>
      <div class="kpi"><span>NSS fit error, latest</span><strong>${c.nss_rmse_bp.toFixed(1)} bp</strong><small>tau1 ${c.nss_params.tau1.toFixed(2)}, tau2 ${c.nss_params.tau2.toFixed(2)}</small></div>
    </div></div>

  <div class="card" id="factors"><h2>What moves the curve</h2><p class="sub">Principal components of daily changes in 3M to 20Y yields since ${esc(D.pca.first.slice(0, 4))}. Level moves all yields together; slope moves long yields against short ones; curvature moves the belly against the wings.</p>
    <div class="grid2"><div id="loadings" class="chart"></div><div id="pcatable"></div></div>
    <h3 class="mt">Share of variance, rolling one year</h3><div id="pcaroll" class="chart"></div></div>

  <div class="card" id="hedging"><h2>Hedging out of sample</h2><p class="sub">${esc(h.book)}, hedged every day with Treasuries using only that day's information, then revalued on the next day's real curve. ${esc(h.first.slice(0, 4))} to ${esc(h.last)}.</p>
    ${segs('hperiod', [...new Set(h.summary.map(r => r.period))].map(p => [p, p]), state.period)}
    <div id="hedgetable"></div>
    <h3 class="mt">Residual risk over time</h3><p class="sub">Standard deviation of daily hedged P&L over the previous three months (log scale). Note the PCA hedge breaking down in 1998 and 2008-2009. The min-variance hedge uses the same 750 days of data but minimises the hedged variance instead of neutralising three factors, and stays close to key rates.</p>
    <div id="hedgeroll" class="chart"></div></div>

  <div class="card" id="irrbb"><h2>Bank interest rate risk (IRRBB)</h2><p class="sub" id="irrbb-sub"></p>
    <div id="irrbbtable"></div>
    <div class="grid2 mt"><div><h3>Basel shock shapes on today's curve</h3><p class="sub">Change in zero rate by maturity, after the post-shock floor.</p><div id="shocks" class="chart"></div></div>
      <div><h3>Where the value loss comes from</h3><p class="sub" id="bd-sub"></p><div id="breakdown"></div></div></div>
    <div class="grid2 mt"><div><h3>Deposit life drives EVE</h3><p class="sub">Parallel +200 bp, by average life of core deposits.</p><div id="sens-eve"></div></div>
      <div><h3>Deposit beta drives NII</h3><p class="sub">Parallel +200 bp, 12-month income, by deposit pass-through.</p><div id="sens-nii"></div></div></div>
    <div class="callout mt" id="replay"></div></div>

  ${labHtml()}

  <div class="card" id="method"><h2>Method</h2>${methodHtml()}</div>`;

  bindSegs('cview', v => { state.curveView = v; drawCurve(); });
  bindSegs('hperiod', v => { state.period = v; drawHedgeTable(); });
  drawCurve(); drawPCA(); drawHedgeTable(); drawHedgeRoll(); drawIRRBB(); initLab();
}

function drawCurve() {
  const c = D.curves;
  if (state.curveView === 'par') {
    const tenors = D.meta.tenors;
    $('#curve-sub').textContent = 'Constant-maturity par yields. Hover for exact values; click a legend item to hide a date.';
    const colors = [C.gray, C.orange, C.blue];
    draw('curvechart', {
      grid: {left: 8, right: 16, top: 36, bottom: 8, containLabel: true}, legend: {top: 0, left: 0, textStyle: {color: '#6e6e73'}},
      tooltip: {...TIP, trigger: 'axis', valueFormatter: v => v === null ? '–' : v.toFixed(2) + '%'},
      xAxis: {type: 'value', name: 'years', nameLocation: 'end', max: 30, ...AXIS},
      yAxis: {type: 'value', scale: true, ...AXIS, axisLabel: {color: '#6e6e73', formatter: v => v + '%'}},
      series: Object.entries(c.snapshots).map(([label, s], k) => ({name: `${label} (${s.date})`, type: 'line', symbolSize: 6,
        lineStyle: {width: label === 'Latest' ? 2.5 : 1.5, color: colors[k]}, itemStyle: {color: colors[k]},
        data: tenors.map(t => s.par[t] === null ? null : [TENOR_YEARS[t], +(s.par[t] * 100).toFixed(3)]).filter(Boolean)})),
    }, narrow() ? 300 : 360);
    return;
  }
  const z = state.curveView === 'zero';
  $('#curve-sub').textContent = z ? `Zero curves on ${c.latest_date}. The bootstrap passes through every input; NSS is a six-parameter smooth curve.`
    : `Forward rates on ${c.latest_date}. Linear interpolation of par yields makes bootstrap forwards jump at each input tenor; NSS forwards are smooth.`;
  const a = z ? c.boot_zero : c.boot_forward, b = z ? c.nss_zero : c.nss_forward;
  draw('curvechart', {
    grid: {left: 8, right: 16, top: 36, bottom: 8, containLabel: true}, legend: {top: 0, left: 0, textStyle: {color: '#6e6e73'}},
    tooltip: {...TIP, trigger: 'axis', valueFormatter: v => v.toFixed(2) + '%'},
    xAxis: {type: 'value', name: 'years', max: 30, ...AXIS},
    yAxis: {type: 'value', scale: true, ...AXIS, axisLabel: {color: '#6e6e73', formatter: v => v + '%'}},
    series: [
      {name: z ? 'Bootstrap zero' : 'Bootstrap 3M forward', type: 'line', step: z ? false : 'end', symbol: 'none', lineStyle: {width: 1.5, color: C.orange}, itemStyle: {color: C.orange},
        data: c.grid.map((t, k) => [t, +(a[k] * 100).toFixed(3)])},
      {name: z ? 'NSS zero' : 'NSS instantaneous forward', type: 'line', symbol: 'none', lineStyle: {width: 2.5, color: C.blue}, itemStyle: {color: C.blue},
        data: c.grid.map((t, k) => [t, +(b[k] * 100).toFixed(3)])},
    ],
  }, narrow() ? 300 : 360);
}

function drawPCA() {
  const p = D.pca, full = p.by_period['Full sample'], names = ['Level', 'Slope', 'Curvature'], cols = [C.blue, C.orange, C.green];
  draw('loadings', {
    grid: {left: 8, right: 16, top: 36, bottom: 8, containLabel: true}, legend: {top: 0, left: 0, textStyle: {color: '#6e6e73'}},
    tooltip: {...TIP, trigger: 'axis', valueFormatter: v => v.toFixed(3)},
    xAxis: {type: 'category', data: p.tenors, ...AXIS}, yAxis: {type: 'value', ...AXIS},
    series: names.map((n, k) => ({name: `${n} (${pct(full.explained[k], 0)})`, type: 'line', data: full.loadings[k], symbolSize: 7,
      lineStyle: {width: 2, color: cols[k]}, itemStyle: {color: cols[k]}})),
  }, 300);
  $('#pcatable').innerHTML = `<div class="scroll-x"><table class="table"><thead><tr><th>Period</th><th>Level</th><th>Slope</th><th>Curvature</th><th>Level vol</th></tr></thead>
    <tbody>${Object.entries(p.by_period).map(([k, v]) => `<tr${k === 'Full sample' ? ' class="base"' : ''}><td>${esc(k)}<div class="tiny">${v.days.toLocaleString()} days</div></td>
      <td>${pct(v.explained[0], 1)}</td><td>${pct(v.explained[1], 1)}</td><td>${pct(v.explained[2], 1)}</td><td>${v.vol_bp[0].toFixed(1)} bp/day</td></tr>`).join('')}</tbody></table></div>
    <p class="note">Level vol is the standard deviation of the first factor's daily score: how much a typical day moves the whole curve.</p>`;
  const r = p.rolling;
  draw('pcaroll', {
    grid: {left: 8, right: 16, top: 36, bottom: 8, containLabel: true}, legend: {top: 0, left: 0, textStyle: {color: '#6e6e73'}},
    tooltip: {...TIP, trigger: 'axis', valueFormatter: v => pct(v, 1)},
    xAxis: {type: 'category', data: r.dates, ...AXIS}, yAxis: {type: 'value', max: 1, ...AXIS, axisLabel: {color: '#6e6e73', formatter: v => Math.round(v * 100) + '%'}},
    series: ['pc1', 'pc2', 'pc3'].map((k, j) => ({name: names[j], type: 'line', stack: 's', symbol: 'none', data: r[k], lineStyle: {width: 0},
      areaStyle: {color: cols[j], opacity: .85}, itemStyle: {color: cols[j]}})),
  }, 260);
}

function drawHedgeTable() {
  const h = D.hedging, rows = h.summary.filter(r => r.period === state.period);
  $('#hedgetable').innerHTML = `<div class="scroll-x"><table class="table"><thead><tr><th>Hedge</th><th>Daily P&L std</th><th>Risk left</th><th>1st percentile day</th><th>Worst day</th><th>Avg gross hedge</th></tr></thead>
    <tbody>${h.order.map(m => { const r = rows.find(x => x.method === m);
      return `<tr${m === 'key_rate' ? ' class="base"' : ''}><td><i class="swatch" style="background:${METHOD_COLORS[m]}"></i>${esc(h.methods[m])}</td><td>${money(r.std)}</td>
        <td>${m === 'unhedged' ? '100%' : `<span class="cellchip" style="${divColor(-Math.min(1, r.residual_share / .15))}">${pct(r.residual_share, 1)}</span>`}</td>
        <td>${money(r.p1)}</td><td>${money(r.worst)}</td><td>${m === 'unhedged' ? '–' : money(r.gross_hedge)}</td></tr>`; }).join('')}</tbody></table></div>
    <p class="note">${rows[0].days.toLocaleString()} trading days. P&L from curve moves only: no carry, roll-down or costs.</p>`;
}

function drawHedgeRoll() {
  const r = D.hedging.rolling_std;
  draw('hedgeroll', {
    grid: {left: 8, right: 16, top: 36, bottom: 52, containLabel: true}, legend: {top: 0, left: 0, textStyle: {color: '#6e6e73'}},
    tooltip: {...TIP, trigger: 'axis', valueFormatter: v => money(v)},
    dataZoom: [{type: 'inside'}, {type: 'slider', height: 18, bottom: 6, borderColor: '#e6e6eb', fillerColor: '#257de014', handleStyle: {color: '#257de0'}}],
    xAxis: {type: 'category', data: r.dates, ...AXIS},
    yAxis: {type: 'log', ...AXIS, axisLabel: {color: '#6e6e73', formatter: v => money(v)}},
    series: D.hedging.order.map(m => ({name: D.hedging.methods[m], type: 'line', symbol: 'none', data: r[m], lineStyle: {width: m === 'unhedged' ? 1 : 1.5, color: METHOD_COLORS[m]}, itemStyle: {color: METHOD_COLORS[m]}})),
  }, narrow() ? 320 : 360);
}

function drawIRRBB() {
  const i = D.irrbb;
  $('#irrbb-sub').textContent = `A stylized ${money(i.size)} bank on the ${i.as_of} curve. Tier 1 ${money(i.tier1)}. Six Basel standardised shocks (USD: parallel 200 bp, short 300 bp, long 150 bp).`;
  $('#irrbbtable').innerHTML = `<div class="scroll-x"><table class="table"><thead><tr><th>Shock</th><th>Delta EVE</th><th>% of Tier 1</th><th>Outlier test</th><th>Delta NII, 12 months</th></tr></thead>
    <tbody>${i.table.map(r => `<tr><td><i class="swatch" style="background:${SHOCK_COLORS[r.shock]}"></i>${esc(r.name)}</td><td>${money(r.delta_eve)}</td>
      <td><span class="cellchip" style="${divColor(r.delta_eve_pct_tier1 / .3)}">${pct(r.delta_eve_pct_tier1, 1)}</span></td>
      <td>${r.delta_eve_pct_tier1 < -.15 ? '<span class="badge bad">Breach</span>' : '<span class="badge good">Within</span>'}</td>
      <td class="${r.delta_nii >= 0 ? 'pos' : 'neg'}">${money(r.delta_nii)}</td></tr>`).join('')}</tbody></table></div>
    <p class="note">Supervisory outlier test: a fall in economic value of more than 15% of Tier 1 under any shock flags the bank for supervisory review.</p>`;
  const s = i.shock_shapes_bp;
  draw('shocks', {
    grid: {left: 8, right: 16, top: 50, bottom: 8, containLabel: true}, legend: {top: 0, left: 0, textStyle: {color: '#6e6e73', fontSize: 11}},
    tooltip: {...TIP, trigger: 'axis', valueFormatter: v => bp(v)},
    xAxis: {type: 'category', data: s.tenors.map(t => t < 1 ? '3M' : t + 'Y'), ...AXIS}, yAxis: {type: 'value', ...AXIS},
    series: Object.keys(SHOCK_COLORS).map(k => ({name: i.table.find(r => r.shock === k).name, type: 'line', data: s[k], symbolSize: 5,
      lineStyle: {width: 1.6, color: SHOCK_COLORS[k]}, itemStyle: {color: SHOCK_COLORS[k]}})),
  }, 300);
  const bd = i.breakdown_up, max = Math.max(...bd.map(x => Math.abs(x.delta_eve)));
  $('#bd-sub').textContent = 'Parallel +200 bp, by balance-sheet item. Liabilities that lose value help equity.';
  $('#breakdown').innerHTML = `<div class="scroll-x"><table class="table"><tbody>${bd.map(x => `<tr><td>${esc(x.item)}<div class="tiny">${x.side} · ${money(x.balance)}</div></td>
    <td style="width:45%"><div class="divbar"><span class="${x.delta_eve < 0 ? 'neg' : 'pos'}" style="width:${50 * Math.abs(x.delta_eve) / max}%;${x.delta_eve < 0 ? 'right:50%' : 'left:50%'}"></span></div></td>
    <td class="nowrap ${x.delta_eve < 0 ? 'neg' : 'pos'}">${money(x.delta_eve)}</td></tr>`).join('')}</tbody></table></div>`;
  const sv = i.sensitivity;
  $('#sens-eve').innerHTML = `<div class="scroll-x"><table class="table"><thead><tr><th>Core deposit life</th><th>Delta EVE</th><th>% of Tier 1</th></tr></thead><tbody>${sv.lives.map((L, k) =>
    `<tr${L === i.assumptions.deposit_core_life ? ' class="base"' : ''}><td>${L} years</td><td>${money(sv.delta_eve_parallel_up[k])}</td><td>${pct(sv.delta_eve_parallel_up[k] / i.tier1, 1)}</td></tr>`).join('')}</tbody></table></div>`;
  $('#sens-nii').innerHTML = `<div class="scroll-x"><table class="table"><thead><tr><th>Deposit beta</th><th>Delta NII</th></tr></thead><tbody>${sv.betas.map((b, k) =>
    `<tr${b === i.assumptions.deposit_beta ? ' class="base"' : ''}><td>${b}</td><td class="${sv.delta_nii_parallel_up[k] >= 0 ? 'pos' : 'neg'}">${money(sv.delta_nii_parallel_up[k])}</td></tr>`).join('')}</tbody></table></div>`;
  const rp = i.replay_2022;
  $('#replay').innerHTML = `<b>Historical replay, 2022.</b> The same bank built on the ${rp.from} curve and revalued on the ${rp.to} curve loses
    <b>${money(rp.delta_eve)}</b> of economic value (${pct(rp.delta_eve / i.tier1, 0)} of Tier 1). The 2Y yield rose ${bp(rp.curve_change_bp['2Y'])} and the 10Y ${bp(rp.curve_change_bp['10Y'])}.
    Long fixed-rate assets funded by deposits: the mechanism behind the 2023 regional bank stress.`;
}

// ---------------------------------------------------------------- shock lab
// Every number below is recomputed in the browser by web/shocklab.js from cash flows in site.json.
const LAB_PRESETS = [['parallel_up', 'Parallel up'], ['parallel_down', 'Parallel down'], ['steepener', 'Steepener'], ['flattener', 'Flattener'],
  ['short_up', 'Short up'], ['short_down', 'Short down'], ['move_2022', '2022 move'], ['custom', 'Custom']];
const KNOT_LABELS = ['3M', '2Y', '5Y', '10Y', '30Y'];
const lab = {preset: 'parallel_up', knots: [], life: null, beta: null, view: 'shift'};

function labHtml() {
  const L = D.shocklab;
  if (!L) return '';
  return `<div class="card" id="shocklab"><h2>Shock lab</h2>
    <p class="sub">Pick a Basel shock, replay the 2022 move on today's curve, or drag the curve yourself. Your browser reprices every cash flow of the bank and of the
    $100M hedge book with the same formulas as the Python study. The tests check that both give the same answer for every preset, to within $1.</p>
    ${segs('labpreset', LAB_PRESETS, lab.preset)}
    <div class="lab">
      <div class="lab-ctrl">
        <h3>Shift by maturity, bp</h3><p class="sub">Linear between the points. The Basel floor is applied after.</p>
        ${L.knots.map((t, k) => `<div class="knot"><label for="knot${k}">${KNOT_LABELS[k]}</label><input type="range" id="knot${k}" min="-500" max="500" step="5"><output id="knotv${k}"></output></div>`).join('')}
        <h3 class="mt">Deposit assumptions</h3>
        <div class="knot"><label>Core deposit life</label>${segs('lablife', L.deposit_lives.map(x => [String(x), x + 'y']), String(L.assumptions.deposit_core_life))}</div>
        <div class="knot"><label for="labbeta">Deposit beta</label><input type="range" id="labbeta" min="0" max="1" step="0.05"><output id="labbetav"></output></div>
        <button class="btn link" id="labreset">Reset to the base case</button>
      </div>
      <div class="lab-out">${segs('labview', [['shift', 'Shift applied'], ['curve', 'Zero curve']], lab.view)}<div id="labchart" class="chart"></div></div>
    </div>
    <div class="kpis four mt" id="labkpis"></div>
    <div class="grid2 mt"><div><h3>Economic value by item</h3><p class="sub">Liabilities that lose value help equity.</p><div id="labitems"></div></div>
      <div><h3>The hedge book under this shock</h3><p class="sub" id="labhedge-sub"></p><div id="labhedge"></div></div></div>
    <p class="note" id="labnote"></p></div>`;
}

function labSpec() { return lab.preset === 'custom' ? {knots: lab.knots} : {preset: lab.preset}; }

function labSetPreset(p) {
  const L = D.shocklab;
  lab.preset = p;
  if (p !== 'custom') { const f = ShockEngine.shape(L, {preset: p}); lab.knots = L.knots.map(t => Math.round(f(t))); }
  $('#labpreset').querySelectorAll('.seg').forEach(s => s.classList.toggle('on', s.dataset.v === p));
  L.knots.forEach((t, k) => { $('#knot' + k).value = lab.knots[k]; });
  labUpdate();
}

function initLab() {
  const L = D.shocklab;
  if (!L || !window.ShockEngine) return;
  lab.life = L.assumptions.deposit_core_life; lab.beta = L.assumptions.deposit_beta;
  $('#labbeta').value = lab.beta;
  bindSegs('labpreset', v => labSetPreset(v));
  bindSegs('lablife', v => { lab.life = +v; labUpdate(); });
  bindSegs('labview', v => { lab.view = v; labUpdate(); });
  L.knots.forEach((t, k) => $('#knot' + k).addEventListener('input', e => {
    lab.knots[k] = +e.target.value;
    if (lab.preset !== 'custom') { lab.preset = 'custom'; $('#labpreset').querySelectorAll('.seg').forEach(s => s.classList.toggle('on', s.dataset.v === 'custom')); }
    labUpdate();
  }));
  $('#labbeta').addEventListener('input', e => { lab.beta = +e.target.value; labUpdate(); });
  $('#labreset').addEventListener('click', () => {
    lab.life = L.assumptions.deposit_core_life; lab.beta = L.assumptions.deposit_beta; $('#labbeta').value = lab.beta;
    $('#lablife').querySelectorAll('.seg').forEach(s => s.classList.toggle('on', +s.dataset.v === lab.life));
    labSetPreset('parallel_up');
  });
  labSetPreset(lab.preset);
}

function labUpdate() {
  const L = D.shocklab, c = D.curves, res = ShockEngine.run(L, labSpec(), {life: lab.life, beta: lab.beta});
  L.knots.forEach((t, k) => { $('#knotv' + k).textContent = bp(lab.knots[k]); });
  $('#labbetav').textContent = lab.beta.toFixed(2);

  const z = c.boot_zero.map(v => v * 1e4);
  const applied = c.grid.map((t, k) => res.floored_at(t, z[k]));
  if (lab.view === 'shift') {
    draw('labchart', {
      grid: {left: 8, right: 16, top: 36, bottom: 8, containLabel: true}, legend: {top: 0, left: 0, textStyle: {color: '#6e6e73'}},
      tooltip: {...TIP, trigger: 'axis', valueFormatter: v => bp(v)},
      xAxis: {type: 'value', name: 'years', max: 30, ...AXIS}, yAxis: {type: 'value', ...AXIS, axisLabel: {color: '#6e6e73', formatter: v => v + ' bp'}},
      series: [
        {name: 'Requested', type: 'line', symbol: 'none', lineStyle: {width: 1.5, type: 'dashed', color: C.gray}, itemStyle: {color: C.gray}, data: c.grid.map(t => [t, +res.raw(t).toFixed(1)])},
        {name: 'Applied, after the floor', type: 'line', symbol: 'none', lineStyle: {width: 2.5, color: C.blue}, itemStyle: {color: C.blue}, data: c.grid.map((t, k) => [t, +applied[k].toFixed(1)])},
      ],
    }, narrow() ? 280 : 330);
  } else {
    draw('labchart', {
      grid: {left: 8, right: 16, top: 36, bottom: 8, containLabel: true}, legend: {top: 0, left: 0, textStyle: {color: '#6e6e73'}},
      tooltip: {...TIP, trigger: 'axis', valueFormatter: v => v.toFixed(2) + '%'},
      xAxis: {type: 'value', name: 'years', max: 30, ...AXIS}, yAxis: {type: 'value', scale: true, ...AXIS, axisLabel: {color: '#6e6e73', formatter: v => v + '%'}},
      series: [
        {name: `Today (${c.latest_date})`, type: 'line', symbol: 'none', lineStyle: {width: 1.5, color: C.gray}, itemStyle: {color: C.gray}, data: c.grid.map((t, k) => [t, +(z[k] / 100).toFixed(3)])},
        {name: 'After the shock', type: 'line', symbol: 'none', lineStyle: {width: 2.5, color: C.blue}, itemStyle: {color: C.blue}, data: c.grid.map((t, k) => [t, +((z[k] + applied[k]) / 100).toFixed(3)])},
      ],
    }, narrow() ? 280 : 330);
  }

  const breach = res.pct_tier1 < L.limit_pct_tier1, H = L.hedge;
  const kr = res.hedge.key_rate, un = res.hedge.unhedged;
  $('#labkpis').innerHTML = `
    <div class="kpi"><span>Delta EVE</span><strong class="${res.delta_eve < 0 ? 'bad' : ''}">${money(res.delta_eve)}</strong><small>change in economic value of equity</small></div>
    <div class="kpi"><span>% of Tier 1</span><strong>${pct(res.pct_tier1, 1)}</strong><small>${breach ? '<span class="badge bad">Breach</span>' : '<span class="badge good">Within</span>'} outlier test at −15%</small></div>
    <div class="kpi"><span>Delta NII, 12 months</span><strong class="${res.delta_nii < 0 ? 'bad' : ''}">${money(res.delta_nii)}</strong><small>constant balance sheet</small></div>
    <div class="kpi"><span>Hedge book, key-rate hedged</span><strong>${money(kr)}</strong><small>unhedged ${money(un)}</small></div>`;

  const max = Math.max(...res.items.map(x => Math.abs(x.delta_eve)), 1);
  $('#labitems').innerHTML = `<div class="scroll-x"><table class="table labtbl"><tbody>${res.items.map(x => `<tr><td>${esc(x.item)}<div class="tiny">${x.side} · ${money(x.balance)}</div></td>
    <td class="barcol" style="width:40%"><div class="divbar"><span class="${x.delta_eve < 0 ? 'neg' : 'pos'}" style="width:${50 * Math.abs(x.delta_eve) / max}%;${x.delta_eve < 0 ? 'right:50%' : 'left:50%'}"></span></div></td>
    <td class="nowrap ${x.delta_eve < 0 ? 'neg' : 'pos'}">${money(x.delta_eve)}</td></tr>`).join('')}</tbody></table></div>`;

  $('#labhedge-sub').textContent = `${money(H.notional)} 20-year loan pool at 5%, hedged today with par Treasuries at ${H.tenors.join('/')} years. Same hedges as the out-of-sample test above.`;
  $('#labhedge').innerHTML = `<div class="scroll-x"><table class="table labtbl"><thead><tr><th>Hedge</th><th>Value change</th><th>Left</th></tr></thead><tbody>${H.order.map(m => {
    const v = res.hedge[m], share = Math.abs(un) > 1 ? Math.abs(v / un) : 0;
    return `<tr${m === 'key_rate' ? ' class="base"' : ''}><td><i class="swatch" style="background:${METHOD_COLORS[m]}"></i>${esc(H.names[m])}</td><td class="nowrap ${v < 0 ? 'neg' : 'pos'}">${money(v)}</td>
      <td class="nowrap">${m === 'unhedged' ? '100%' : pct(share, 1)}</td></tr>`; }).join('')}</tbody></table></div>
    <p class="note">Left: the hedged change as a share of the unhedged change. Hedge ratios match first-order exposures on today's curve, so on a large move
    what remains comes from convexity and from the part of the shape the hedge points cannot see. No single hedge wins every shock.</p>`;

  const py = L.check[lab.preset], base = lab.life === L.assumptions.deposit_core_life && Math.abs(lab.beta - L.assumptions.deposit_beta) < 1e-9;
  const m = L.move_2022;
  $('#labnote').innerHTML = (lab.preset === 'move_2022' ? `2022 move: the change in zero rates from ${m.from} to ${m.to}, applied to today's curve. ` : '')
    + (py && base ? `Python study for this shock: Delta EVE ${money(py.delta_eve)}, Delta NII ${money(py.delta_nii)}. ` : '')
    + `Balance sheet and deposit behaviour are illustrative assumptions; see Method.`;
}

function methodHtml() {
  const a = D.irrbb.assumptions;
  return `<details class="method" open><summary>Curves</summary><p>Points up to one year are zero-coupon bond-equivalent yields; longer points are semiannual par bonds.
    The bootstrap interpolates par yields linearly to every half-year and solves D_n = (1 − c/2 · Σ D_i) / (1 + c/2). Nelson-Siegel-Svensson (six parameters) is fitted by least squares to par yields in basis points, warm-started from the previous week.</p></details>
    <details class="method"><summary>Principal components</summary><p>Eigen-decomposition of the covariance of daily changes in 3M, 1Y, 2Y, 3Y, 5Y, 7Y, 10Y and 20Y yields (20Y instead of 30Y avoids the 2002-2006 gap). Signs are fixed so level is a rise in all yields, slope a steepening and curvature a rise in the belly.</p></details>
    <details class="method"><summary>Hedge test</summary><p>Book: $100M 20-year level-payment loan at 5%. Hedge instruments: par Treasuries at 2, 5, 10 and 20 years issued at the day's par coupon.
    DV01: one 10-year bond matching parallel exposure. Key-rate: four bonds matching triangular key-rate exposures at 2/5/10/20 years. PCA: four bonds matching exposure to three factors estimated on the previous 750 days, refitted monthly (minimum-norm solve).
    P&L: the same cash flows revalued on the next day's curve.</p></details>
    <details class="method"><summary>IRRBB</summary><p>Balance sheet (share of $10B): cash 5%; Treasury ladder 1-10Y 20%; 30-year fixed mortgages 25% (CPR ${pct(a.mortgage_cpr, 0)}); floating commercial loans 40%; 5-year fixed CRE 10%; non-maturity deposits 60% (core share ${pct(a.deposit_core_share, 0)}, core average life ${a.deposit_core_life} years, beta ${a.deposit_beta}); time deposits 15%; 3-month wholesale funding 10%; equity 15%; Tier 1 = 80% of equity.
    Shocks follow the BCBS 2016 standard with the post-shock floor. Delta NII uses a repricing gap with a constant balance sheet. All balance-sheet inputs are illustrative assumptions.</p></details>
    <details class="method"><summary>Data and limitations</summary><p>${esc(D.meta.source)}. Constant-maturity yields are benchmark rates, not traded prices; no on-the-run premia, repo or Treasury-SOFR basis. Hedge P&L excludes carry, roll and costs. Independent research by Yunhao (Cayden) Wan. Not investment advice.</p></details>`;
}

fetch('./data/site.json', {cache: 'no-cache'}).then(r => { if (!r.ok) throw Error('Could not load data'); return r.json(); })
  .then(d => {
    D = d; render();
    $('#foot').innerHTML = `Treasury data to ${esc(D.meta.last)}, refreshed weekly by GitHub Actions. Built by Yunhao (Cayden) Wan.
      <a href="https://github.com/Caydenwan/RatesLab" target="_blank" rel="noopener">Source code</a>
      <a href="https://marketrisklab.vercel.app/" target="_blank" rel="noopener">MarketRiskLab</a>
      <a href="https://riskpath-workbench.vercel.app/" target="_blank" rel="noopener">RiskPath</a>`;
  })
  .catch(err => { $('#app').innerHTML = `<div class="card"><h2>Could not load results</h2><p>${esc(err.message)}</p></div>`; });
