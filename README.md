# RatesLab

**Treasury curve and interest rate risk engine: curve construction, factor analysis, out-of-sample hedging and bank IRRBB, on 36 years of daily U.S. Treasury data.**

**[Live results site](https://rateslab-workbench.vercel.app/)** · Independent research by Yunhao (Cayden) Wan.

## Questions

1. How well can a smooth model (Nelson-Siegel-Svensson) describe the Treasury curve compared with an exact bootstrap?
2. How many factors drive daily curve moves, and are they stable across rate regimes?
3. Is a parallel DV01 hedge enough for a mortgage-like book, or do you need key-rate or factor hedges? Tested out of sample on real daily curve moves.
4. What does the curve imply for a bank's economic value and earnings under the six Basel IRRBB shocks, and how much does the answer depend on deposit assumptions?

## Data

Daily Treasury constant-maturity par yields from the Federal Reserve H.15 release via FRED (public domain): 1M, 3M, 6M, 1Y, 2Y, 3Y, 5Y, 7Y, 10Y, 20Y, 30Y from January 1990. Downloaded weekly by GitHub Actions into [data/](data/). Points up to 1 year are treated as zero-coupon bond-equivalent yields, longer points as semiannual par bonds.

## Findings

1. **Bootstrap is exact, NSS is smooth, and you need both.** The bootstrap reprices every input exactly and matches QuantLib to 1e-10 in discount factors, but its forward curve jumps at each input tenor. Six-parameter NSS misses the inputs by a median of about 3 bp (95th percentile about 7 bp) but gives a smooth forward curve. Use the bootstrap to price, NSS to describe and simulate.
2. **Three factors explain about 97% of daily moves.** Level about 81%, slope about 10%, curvature about 5%. The structure is stable: level's share ranges from 78% (2008-2015, rates near zero, when the short end could not move) to 85% (2022 onward).
3. **Hedging: neutralising factors is not the same as minimising risk.** A $100M 20-year amortizing loan pool, hedged daily out of sample with 2, 5, 10 and 20-year Treasuries, keeps 13% of its daily P&L volatility with one 10-year bond (DV01), 1.6% with key rates (2.1% in 2008-09) and 5.4% with the textbook PCA hedge, which sets the exposure to each of three factors to zero (10.2% in 2008-09, 20.8% in late 1998). The gap is not estimation: with loadings estimated on the crisis itself (look-ahead) the factor-neutral hedge still leaves 4.4% in 2008-09. Nor is it the number of factors: minimising hedged variance under a factor risk model from the same window (factors plus specific risk per tenor) leaves 1.9% with three factors and 2.0% with one. What fails is the construction. Exact factor neutrality leaves specific risk unmanaged, costs 4.4% even when its spare degree of freedom is spent on variance, and trades about twice as much as key rates. Minimising variance under the full covariance of the same 750 days gives 1.7% (2.1% in 2008-09, 2.7% in late 1998): level with key rates in 2008-09 (Diebold-Mariano t = 0.9), better in the 2013 taper tantrum (t = -2.9), slightly worse over the full sample (1.67% against 1.59%) and in late 1998. Shorter or expanding windows, a fourth factor, Nelson-Siegel factor durations and an EWMA covariance do not change the conclusion ([hedge_diagnostics.py](rateslab/hedge_diagnostics.py)). Where it holds: the ranking repeats for a 10-year bullet bond (PCA 7.2%, key rates 0.6%, min-variance 0.6% and slightly better), with weekly or monthly rebalancing, and after a 1 bp trading charge. For books with cash flows beyond 20 years (a 30-year amortizing pool, a 2y/30y barbell) every method leaves 9-22%, because the hedge bonds and the data stop at 20 years; there the instrument set, not the method, is the binding constraint. Caveats: the curve is the H.15 fitted curve, so idiosyncratic noise in individual bonds is not included, and many variants were tested, so per-period t-statistics are not adjusted for multiple comparisons. Methods from current research (POET and state-varying covariances, a stressed-covariance robust hedge, min-CVaR) do not beat key rates: better covariance estimates do not help once the objective is right. Two things help. Learning a correction to the key-rate hedge directly from realised hedging P&L (decision-focused learning) cuts residual risk from 1.59% to 1.51% (Diebold-Mariano t = -7.8), now the `kr_learned` method; a constant correction does almost as well, so it fixes a stable bias in the key-rate approximation rather than learning regimes. Adding 3- and 7-year bonds halves the residual to 0.74%, but much of that is mechanical, because the curve is bootstrapped from those benchmark yields: off the curve nodes, going from four to six bonds cuts it by about a fifth (1.89% to 1.54%). Both results come from one fitted curve and are upper bounds until tested on bond-level prices.
4. **The stylized bank fails the Basel outlier test.** With deposits modelled at a 4-year average life and 35% beta, a 200 bp parallel rise cuts economic value of equity by about 27% of Tier 1 capital, above the 15% supervisory outlier threshold, while 12-month net interest income rises. Earnings and value point in opposite directions. Rebuilding the same bank on the end-2021 curve and revaluing it on the October 2022 curve loses about $570M of economic value, roughly half of Tier 1: the mechanism behind the 2023 regional bank stress.
5. **Deposit assumptions move the answer as much as the shock does.** Lengthening core deposit life from 2 to 5 years shrinks the parallel-up loss in economic value from about 35% to 25% of Tier 1. Raising deposit beta from 0.2 to 0.7 turns the 12-month earnings effect of the same shock from a gain of about $34M into a loss of about $21M. These two inputs are judgment calls in every bank, which is why model validators focus on them.

## Reports and shock lab

- **[ALCO memo (PDF)](reports/RatesLab_ALCO_Memo.pdf)**, 3 pages, in the format a bank treasury sends its Asset-Liability Committee: the quarter's curve moves, EVE and NII under the six Basel shocks against the 15% outlier test, what drives the loss, deposit-assumption sensitivity, a sized pay-fixed swap hedge compared across 5, 7 and 10-year tenors, and a 2022 replay. Rebuilt from the data by `python reports/alco/build.py`.
- **[Shock lab](https://rateslab-workbench.vercel.app/#shocklab)** on the site: pick a Basel shock, replay the 2022 move on today's curve, or drag the curve at 3M/2Y/5Y/10Y/30Y, and change core deposit life and beta. The browser reprices every cash flow of the bank and of the hedge book ([web/shocklab.js](web/shocklab.js)); `tests/test_shocklab.py` checks it matches the Python study for every preset to within $1.

## Results

<!-- results:start -->
*Data 1990-01-02 to 2026-12-04 (9,237 days). Regenerated by GitHub Actions.*

**Curves.** Bootstrap reprices every input (error below 1e-9 bp). Nelson-Siegel-Svensson fit error (weekly, all history): median 3.2 bp, 95th percentile 7.1 bp.

**Principal components of daily yield changes** (share of variance)

| Period | Days | Level | Slope | Curvature |
|---|---:|---:|---:|---:|
| Full sample | 8,297 | 81.3% | 10.4% | 5.1% |
| 1994-2007 | 3,502 | 82.8% | 10.7% | 3.7% |
| 2008-2015 (near zero rates) | 2,003 | 78.3% | 12.6% | 5.7% |
| 2016-2021 | 1,501 | 82.6% | 8.3% | 4.7% |
| 2022-now (hiking and after) | 1,230 | 85.4% | 8.3% | 3.6% |

**Out-of-sample hedge test** (USD 100 million 20-year level-payment fixed-rate loan pool at 5%; daily P&L from curve moves, 1996-10-02 to 2026-12-04)

| Period | Unhedged | Parallel DV01 (10Y only) | Key-rate DV01 (2/5/10/20Y) | PCA, 3 factors (2/5/10/20Y) | Min-variance, full covariance (2/5/10/20Y) | Key rates + learned correction (2/5/10/20Y) |
|---|---:|---:|---:|---:|---:|---:|
| Full sample | $545k | $71k (13.0%) | $9k (1.6%) | $29k (5.4%) | $9k (1.7%) | $8k (1.5%) |
| 2008 crisis | $878k | $128k (14.6%) | $18k (2.1%) | $90k (10.2%) | $18k (2.1%) | $17k (2.0%) |
| 2013 taper tantrum | $564k | $65k (11.6%) | $10k (1.7%) | $10k (1.8%) | $8k (1.5%) | $9k (1.5%) |
| COVID 2020 | $1,105k | $140k (12.7%) | $13k (1.1%) | $30k (2.7%) | $14k (1.2%) | $13k (1.2%) |
| 2022 hiking cycle | $707k | $88k (12.5%) | $8k (1.2%) | $15k (2.1%) | $9k (1.2%) | $8k (1.1%) |

Daily P&L standard deviation; in brackets, the risk left as a share of the unhedged standard deviation. Average gross hedge notional: DV01 $115M, key-rate $115M, PCA $116M, min-variance $111M.

**Why the PCA hedge leaves more risk, and what fixes it** (risk left, share of the unhedged daily standard deviation; 750-day windows; risk models are k factors plus specific variance per tenor)

| Period | Key rates | Min-var, full cov. | Min-var, 3-factor risk model | Min-var, 1-factor risk model | PCA factor-neutral (published) | PCA factor-neutral, look-ahead | PCA factor-neutral + spare d.o.f. on variance |
|---|---:|---:|---:|---:|---:|---:|---:|
| Full sample | 1.6% | 1.7% | 1.9% | 2.0% | 5.4% | 3.4% | 4.4% |
| 1998 (Aug-Dec) | 2.3% | 2.7% | 3.0% | 2.6% | 20.8% | 3.0% | 16.8% |
| 2008 crisis | 2.1% | 2.1% | 2.3% | 2.3% | 10.2% | 4.4% | 8.8% |
| 2013 taper tantrum | 1.7% | 1.5% | 1.5% | 2.7% | 1.8% | 2.0% | 1.4% |
| COVID 2020 | 1.1% | 1.2% | 1.6% | 1.4% | 2.7% | 1.9% | 1.8% |
| 2022 hiking cycle | 1.2% | 1.2% | 1.4% | 1.6% | 2.1% | 1.7% | 1.2% |

Diebold-Mariano t-statistics on squared hedged P&L (Newey-West, 10 lags; positive means worse than key rates): Full sample: min-variance +6.1, PCA +6.1; 2008 crisis: min-variance +0.9, PCA +4.5; 2013 taper tantrum: min-variance -2.9, PCA +1.3.

Average daily trading (sum of absolute changes in hedge notional): key rates $0.45M, full-covariance min-variance $0.44M, 3-factor risk model $0.46M, factor-neutral PCA $0.87M. Also tested (see the diagnostics data): 250, 1,500-day and expanding windows, a fourth factor (median gross notional $124M, 95th percentile $785M per $100M book), Nelson-Siegel factor durations and an EWMA covariance. Look-ahead loadings are estimated on the evaluation period itself: a benchmark, not a tradable strategy.

**Methods from current research** (risk left; same out-of-sample test; four bonds unless stated)

| Period | Key rates | Min-var | POET | State-varying cov. | Robust (stressed) | Min-CVaR | Key rates + learned | Key rates, 6 bonds | 6 bonds + learned |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Full sample | 1.59% | 1.67% | 1.68% | 1.84% | 1.71% | 2.11% | 1.51% | 0.74% | 0.28% |
| 1998 (Aug-Dec) | 2.31% | 2.73% | 2.74% | 2.73% | 2.63% | 3.27% | 2.22% | 1.33% | 0.39% |
| 2008 crisis | 2.05% | 2.07% | 2.07% | 2.37% | 2.18% | 2.67% | 1.96% | 0.85% | 0.37% |
| 2013 taper tantrum | 1.72% | 1.48% | 1.48% | 1.89% | 1.56% | 2.04% | 1.51% | 0.68% | 0.14% |
| COVID 2020 | 1.14% | 1.24% | 1.25% | 1.40% | 1.17% | 1.67% | 1.15% | 0.46% | 0.26% |
| 2022 hiking cycle | 1.20% | 1.23% | 1.24% | 1.35% | 1.24% | 1.81% | 1.10% | 0.47% | 0.25% |

Diebold-Mariano t vs four-bond key rates, full sample: Min-var +6.1, POET +6.2, State-varying cov. +11.4, Robust (stressed) +8.0, Min-CVaR +9.0, Key rates + learned -7.8, Key rates, 6 bonds -7.3, 6 bonds + learned -8.8. POET: Fan, Liao and Mincheva (2013). State-varying: kernel-weighted covariance in the 10-year rate volatility, after Pelger and Xiong (2022). Robust: minimises the worse of normal and stressed variance, the stressed covariance taken from the most volatile 63-day window to date. Min-CVaR: Rockafellar and Uryasev (2000). Learned correction: ridge regression of the key-rate-hedged P&L on the hedge bonds' P&L over the previous 750 days, in the spirit of decision-focused learning (Elmachtoub and Grigas 2022; Bertsimas and Kallus 2020). Checks: a constant correction equal to the average learned one does almost as well (1.53%, look-ahead), so the gain is a stable fix to the key-rate approximation rather than regime learning. The six-bond gain is partly mechanical: the curve is bootstrapped from the benchmark yields, so bonds at 3 and 7 years span its moves. Off the nodes, four bonds leave 1.89% and six 1.54%. Every price comes from one fitted curve, so the learned and six-bond results are upper bounds until tested on bond-level prices.

**Robustness: other books, rebalancing, costs** (risk left; DM t-statistics, positive means the first hedge is worse)

| Book | Period | Key rates | Min-variance | PCA factor-neutral | DM min-var vs key rates | DM PCA vs min-var |
|---|---|---:|---:|---:|---:|---:|
| 20y amortizing (base case) | Full sample | 1.6% | 1.7% | 5.4% | +6.1 | +6.1 |
| 20y amortizing (base case) | 1998 (Aug-Dec) | 2.3% | 2.7% | 20.8% | +2.8 | +3.0 |
| 20y amortizing (base case) | 2008 crisis | 2.1% | 2.1% | 10.2% | +0.9 | +4.5 |
| 10y bullet bond | Full sample | 0.6% | 0.6% | 7.2% | -7.0 | +16.3 |
| 10y bullet bond | 1998 (Aug-Dec) | 0.2% | 0.2% | 12.5% | -0.8 | +1.9 |
| 10y bullet bond | 2008 crisis | 0.7% | 0.7% | 5.4% | -1.7 | +4.0 |
| 30y amortizing | Full sample | 8.7% | 8.7% | 8.8% | -0.6 | +1.7 |
| 30y amortizing | 1998 (Aug-Dec) | 14.0% | 14.2% | 17.2% | +3.8 | +2.0 |
| 30y amortizing | 2008 crisis | 7.3% | 7.3% | 8.2% | +1.8 | +2.9 |
| 2y + 30y barbell | Full sample | 21.9% | 21.9% | 21.9% | -10.1 | -0.0 |
| 2y + 30y barbell | 1998 (Aug-Dec) | 37.7% | 37.6% | 36.4% | -3.4 | -1.1 |
| 2y + 30y barbell | 2008 crisis | 18.8% | 18.8% | 19.4% | -3.0 | +2.5 |

Books with cash flows beyond 20 years cannot be hedged well by any method here: the hedge bonds and the PCA tenors stop at 20 years (the 30-year series has a gap in 2002-2006). Base book rebalanced every 5 days: key rates 1.7%, min-variance 1.8%, PCA 5.4%; every 21 days: 2.0%, 2.1%, 5.5%. At 1 bp of notional per unit traded, annual trading cost is $11k for key rates, $11k for min-variance and $22k for PCA, against annual residual volatility of $138k, $145k and $467k.

**IRRBB, stylized $10B bank** (curve as of 2026-12-04; Tier 1 1.20B)

| Basel shock | Delta EVE | % of Tier 1 | Delta NII (12 months) |
|---|---:|---:|---:|
| Parallel up | -327.7M | -27.3% | 16.8M |
| Parallel down | 407.2M | 33.9% | -16.8M |
| Steepener | -160.1M | -13.3% | -17.3M |
| Flattener | 94.6M | 7.9% | 21.0M |
| Short rates up | -66.0M | -5.5% | 26.0M |
| Short rates down | 68.6M | 5.7% | -26.0M |

Parallel-up Delta EVE by core deposit life: 2y -417.5M, 3y -367.8M, 4y -327.7M, 5y -295.0M.
Parallel-up Delta NII by deposit beta: 0.2 33.7M, 0.35 16.8M, 0.5 -0.1M, 0.7 -21.0M.

Historical replay: the same bank built on the 2021-12-31 curve, revalued on the 2022-10-31 curve: Delta EVE -571.0M.
<!-- results:end -->

![Curves](outputs/figures/curves.png)
![PCA](outputs/figures/pca.png)
![Hedging](outputs/figures/hedging.png)

## Method

| Module | What it does |
|---|---|
| [treasury.py](rateslab/treasury.py) | FRED download of the 11 constant-maturity series |
| [curves.py](rateslab/curves.py) | Par-yield bootstrap on a semiannual grid; Nelson-Siegel-Svensson least-squares fit to par yields |
| [risk.py](rateslab/risk.py) | Cash-flow valuation; first-order exposure to any zero-curve shift shape (parallel, triangular key rates, principal components) |
| [pca.py](rateslab/pca.py) | Principal components of daily yield changes with fixed sign conventions; rolling explained variance |
| [hedging.py](rateslab/hedging.py) | Walk-forward hedge test: hedge ratios from day t, P&L from the day t+1 curve, no carry or roll |
| [irrbb.py](rateslab/irrbb.py) | Stylized balance sheet, six Basel standardised shocks with the post-shock floor, Delta EVE and Delta NII |
| [study.py](rateslab/study.py) | Runs everything; writes outputs/, the website data and the tables above |
| [core.py](rateslab/core.py), [experiment.py](rateslab/experiment.py) | Earlier synthetic OIS curve lab, kept as a method demo ([notes](reports/README_synthetic_ois.md)) |

Tests ([tests/](tests/)): bootstrap repricing and QuantLib cross-check, NSS recovery, forward-curve identity, key rates summing to parallel, exact key-rate neutrality, PCA factor recovery, Basel shock shapes and floor, EVE of a matched balance sheet.

```bash
python -m pip install -e '.[test]'
python -m pytest -q
python -m rateslab.treasury
python -m rateslab.study
```

## Limitations

Constant-maturity par yields are benchmark rates, not traded bond prices; the curve ignores on-the-run premia, repo specialness and the Treasury-SOFR basis. The hedge test measures pure curve-move P&L with no carry, roll-down, transaction costs or bid-ask. The bank is stylized: balance-sheet mix, deposit behaviour, prepayment speed and Tier 1 are assumptions chosen to be typical, not calibrated to a real bank; NII uses a simple repricing-gap approximation with a constant balance sheet. Not investment advice.
