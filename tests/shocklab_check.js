// Confirms the browser engine (web/shocklab.js) reproduces the Python study for every preset shock.
// Run: node tests/shocklab_check.js   (called from tests/test_shocklab.py)
'use strict';
const fs = require('fs');
const path = require('path');
const E = require('../web/shocklab.js');

const L = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'web', 'data', 'site.json'))).shocklab;
let worst = 0, fails = 0;
for (const [key, py] of Object.entries(L.check)) {
  const js = E.run(L, {preset: key});
  const pairs = [['delta_eve', js.delta_eve, py.delta_eve], ['delta_nii', js.delta_nii, py.delta_nii],
    ...Object.entries(py.hedge).map(([m, v]) => [`hedge.${m}`, js.hedge[m], v])];
  for (const [name, a, b] of pairs) {
    const err = Math.abs(a - b), tol = Math.max(1000, 1e-6 * Math.abs(b));   // within $1k or 1 ppm
    worst = Math.max(worst, err);
    if (err > tol) { fails++; console.log(`FAIL ${key} ${name}: js ${a.toFixed(0)} python ${b.toFixed(0)}`); }
  }
}
// Custom knots equal to a flat 200 bp must give the parallel-up result.
const flat = E.run(L, {knots: L.knots.map(() => 200)});
if (Math.abs(flat.delta_eve - L.check.parallel_up.delta_eve) > 1000) { fails++; console.log('FAIL flat custom knots'); }
console.log(`${Object.keys(L.check).length} presets checked, largest gap $${worst.toFixed(0)}, ${fails} failures`);
process.exit(fails ? 1 : 0);
