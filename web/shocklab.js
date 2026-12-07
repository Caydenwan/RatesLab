// Shock lab engine. Reprices the stylized bank and the hedge book under any zero-curve shift,
// with the same formulas as rateslab/irrbb.py and rateslab/risk.py:
//   shifted PV = sum(PV_i * exp(-s(t_i) * 1e-4 * t_i)),  s(t) limited by the Basel post-shock floor
//   delta NII  = balance * reprice_share * beta * s(tau) * 1e-4 * (1 - tau)
// Pure functions only, so the page and the Node test (tests/shocklab_check.js) use the same code.
'use strict';

(function (root) {
  const BASEL = {
    parallel_up: (t, S) => S.parallel,
    parallel_down: (t, S) => -S.parallel,
    steepener: (t, S) => -0.65 * S.short * Math.exp(-t / 4) + 0.9 * S.long * (1 - Math.exp(-t / 4)),
    flattener: (t, S) => 0.8 * S.short * Math.exp(-t / 4) - 0.6 * S.long * (1 - Math.exp(-t / 4)),
    short_up: (t, S) => S.short * Math.exp(-t / 4),
    short_down: (t, S) => -S.short * Math.exp(-t / 4),
  };

  // Linear interpolation, flat outside the end points.
  function interp(xs, ys, t) {
    if (t <= xs[0]) return ys[0];
    const n = xs.length;
    if (t >= xs[n - 1]) return ys[n - 1];
    let k = 1;
    while (xs[k] < t) k++;
    const w = (t - xs[k - 1]) / (xs[k] - xs[k - 1]);
    return ys[k - 1] + w * (ys[k] - ys[k - 1]);
  }

  // A shock spec is {preset: key} or {knots: [bp at L.knots]}. Returns t -> bp, before the floor.
  function shape(L, spec) {
    if (spec.knots) return t => interp(L.knots, spec.knots, t);
    if (spec.preset === 'move_2022') return t => interp(L.move_2022.grid, L.move_2022.bp, t);
    const f = BASEL[spec.preset];
    return t => f(t, L.sizes_bp);
  }

  // Basel floor: the shocked zero rate may not fall below -100 bp at t = 0, rising 5 bp a year to 0,
  // unless today's rate is already lower (then it stays where it is).
  function floored(sh, t, z) {
    const tt = Math.max(t, 1e-6), floor = Math.min(-100 + 5 * tt, 0);
    return Math.max(z + sh(tt), Math.min(z, floor)) - z;
  }

  function deltaPV(f, sh) {
    let d = 0;
    for (let i = 0; i < f.t.length; i++) d += f.w[i] * (Math.exp(-floored(sh, f.t[i], f.z[i]) * 1e-4 * f.t[i]) - 1);
    return d;
  }

  function itemBeta(it, beta) {
    if (it.beta_rule === 'deposit') return beta;
    if (it.beta_rule === 'deposit_noncore') return Math.min(1, beta * 1.5);
    return it.beta;
  }

  // opts: {life: core deposit average life (years), beta: deposit beta}
  function run(L, spec, opts = {}) {
    const life = opts.life ?? L.assumptions.deposit_core_life, beta = opts.beta ?? L.assumptions.deposit_beta;
    const sh = shape(L, spec);
    let eve = 0, nii = 0;
    const items = L.items.map(it => {
      const flows = it.flows_by_life ? it.flows_by_life[String(life)] : it.flows;
      const sign = it.side === 'asset' ? 1 : -1;
      const d = sign * deltaPV(flows, sh);
      const n = sign * it.balance * it.share * itemBeta(it, beta) * floored(sh, it.tau, it.z_tau) * 1e-4 * (1 - it.tau);
      eve += d; nii += n;
      return {item: it.item, side: it.side, balance: it.balance, delta_eve: d, delta_nii: n};
    });
    const H = L.hedge, book = deltaPV(H.book, sh), inst = H.instruments.map(f => deltaPV(f, sh));
    const hedge = Object.fromEntries(H.order.map(m => [m, book + H.ratios[m].reduce((a, h, k) => a + h * inst[k], 0)]));
    return {delta_eve: eve, pct_tier1: eve / L.tier1, delta_nii: nii, items, hedge, book_move: book,
      raw: sh, floored_at: (t, z) => floored(sh, t, z)};
  }

  const api = {BASEL, interp, shape, floored, run};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.ShockEngine = api;
})(typeof window !== 'undefined' ? window : globalThis);
