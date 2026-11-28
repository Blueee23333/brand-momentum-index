# Brand Momentum Index (BMI) — Lane Crawford Home & Lifestyle

**Scope.** 30 existing Lane Crawford Home & Lifestyle brands (Jellycat, Stanley + 28 sampled). Public weekly Google Trends data plus one zero-shot pre-trained time-series model (Chronos-Bolt). No Instagram data is used in this submission: the post-level and follower-level files from the legacy social pipeline were deleted (see `DATA_GOVERNANCE.md`, cleanup log). No personal data.

## 1. Executive summary

- **Top-ranked brand:** JELLYCAT (BMI 98.3/100, Strong / Accelerating).
- **Weakest brand:** HAVILAND (BMI 6.7/100, Decelerating / Losing).
- **Accelerating faster than the market** (state_relative = Strong / Accelerating or Accelerating (early)): 10 brands — JELLYCAT, MAISON DEUX, NADE, VAISSELLE, NUVOLE DI STOFFA, VITRA, TITTOT, USM, BORGO DELLE TOVAGLIE, VISTA ALEGRE.
- **Falling faster than the market** (state_relative = Decelerating or Losing momentum): 11 brands — LES PAS PETITS, KRUG, GLAS ITALIA, MEPRA, LANGE PRODUCTION, BANG & OLUFSEN, HOUSE OF CAPRICORN, CASE, CORSI DESIGN, BARONCELLI, HAVILAND.
- **Structurally underperforming** (state_relative = Underperforming vs peers): 3 brands — STANLEY, KAUFFMANN, JURA.
- **Investor buckets:** Decelerating / Losing (11), Strong / Accelerating (9), Stable / Mid-pack (6), Underperforming vs peers (3), Early recovery (1).
- **1-week-ahead forecast:** best model **Chronos-Bolt (pretrained)** (RMSE 11.13, MAE 7.68, velocity ρ 0.38, direction 61%), 14.2% better RMSE than persistence.
- **4-week-ahead forecast:** best model **GRU** (RMSE 14.30, MAE 10.77, velocity ρ 0.38, direction 63%), 15.2% better RMSE than persistence.

## 2. Data audit and sparsity remediation

- Panel: **30 brands × 160 weeks** (2023-11-05 → 2026-11-22, weekly W-SUN).
- Mean pairwise brand correlation: **0.291**.
- Brand-week zero share: **5.83%**.
- **All 30 series are self-normalised to their own maximum of 100**, so raw levels are not cross-brand comparable. The pipeline therefore uses within-brand percentiles and weekly cross-sectional ranks only.

Quality tiers: **A = 24**, **B = 2**, **C = 4** (A clean, B noisy, C sparse/weak).

| brand_name | tier | zero_share | longest_zero_run | longest_flat_run | n_unique |
|---|---|---|---|---|---|
| VITRA | B | 0.000 | 0 | 3 | 20 |
| HERMAN MILLER | B | 0.000 | 0 | 5 | 26 |
| BORGO DELLE TOVAGLIE | C | 38.100 | 6 | 5 | 45 |
| TITTOT | C | 28.700 | 8 | 7 | 38 |
| NUVOLE DI STOFFA | C | 53.100 | 26 | 25 | 41 |
| LANGE PRODUCTION | C | 52.500 | 30 | 29 | 51 |

Remediation: 3-week rolling median → 4-week rolling mean; expanding within-brand percentile/z-scores; weekly peer ranks; reliability shrinkage toward neutral (A=1.0, B=0.8, C=0.45). No values are fabricated.

**Portfolio provenance.** The final 30-brand portfolio (`data/processed/brands_30.csv`) is the output of sampling run `20261123T054108Z` in `data/raw/sampling_audit.csv`. Two compulsory brands (Jellycat, Stanley) plus 28 candidates drawn at random (seed 42, minimum coverage 0.25). Other runs in the audit log did not define the submitted portfolio:

| run_id | evaluated | accepted | overlap_with_final_30 | role |
|---|---|---|---|---|
| 20261122T093741Z | 9 | 6 | 2 | earlier run / not submitted |
| 20261122T094055Z | 44 | 30 | 4 | earlier run / not submitted |
| 20261122T095127Z | 44 | 30 | 4 | earlier run / not submitted |
| 20261122T163946Z | 4 | 3 | 3 | earlier run / not submitted |
| 20261123T054108Z | 44 | 30 | 30 | final portfolio |

## 3. Methodology

**Trend-velocity features:** first difference, 4-week velocity, 4-week growth rate, 1-week and 4-week acceleration, 4-week rolling slope, 4-week momentum ratio, plus lags (1, 2, 4, 8 weeks).

**BMI components** (each 0–100, higher = stronger):

| Component | Weight | Definition |
|---|---:|---|
| Demand | 0.30 | Within-brand expanding percentile of smoothed search interest |
| Velocity | 0.30 | Within-brand expanding percentile of the 4-week change |
| Acceleration | 0.15 | Within-brand expanding percentile of weekly acceleration |
| Peer | 0.15 | Cross-sectional percentile of 4-week velocity among the 30 brands |
| Structural shift | 0.10 | Two-sided CUSUM on standardised weekly changes (k=0.5, h=4.0) |

The composite is shrunk toward 50 for noisy brands, then converted to a **within-week peer percentile** — the headline BMI. A one-component PCA composite is reported as a robustness check. Its scaler, loadings, sign and score bounds are fitted on the first 128 weeks only; the last 32 weeks are transformed, never used for fitting.

**Validation:** strict chronological 80/20 split (128 train / 32 test weeks, no shuffling); direct 1- and 4-week-ahead targets; metrics RMSE, MAE, MASE, cross-sectional and time-series Spearman, velocity Spearman and direction accuracy. Baselines (Persistence, SARIMAX, ETS, Prophet) are always evaluated before learned models.

**Pre-trained model.** Amazon **Chronos-Bolt** (`amazon/chronos-bolt-small`) is a pre-trained time-series foundation model. It is used zero-shot: it is never fitted on this project's data. For every test origin it receives only the brand's Trends values up to that week and returns a median h-step forecast, which is clipped to the 0–100 scale. It is evaluated on the same origins, targets and metrics as every other model.

## 4. Forecast benchmark (80/20 holdout)

### h = 1 week(s)

| model | rmse | mae | mase | spearman_cs | spearman_ts | vel_spearman_cs | direction_accuracy | vs_persist_% |
|---|---|---|---|---|---|---|---|---|
| Chronos-Bolt (pretrained) | 11.133 | 7.675 | 1.126 | 0.893 | 0.541 | 0.376 | 0.607 | 14.159 |
| SARIMAX | 11.663 | 8.198 | 1.203 | 0.875 | 0.546 | 0.350 | 0.619 | 10.075 |
| LightGBM | 11.808 | 8.019 | 1.176 | 0.875 | 0.566 | 0.320 | 0.612 | 8.953 |
| XGBoost | 11.946 | 8.040 | 1.179 | 0.874 | 0.561 | 0.307 | 0.605 | 7.891 |
| HistGradientBoosting | 12.002 | 8.448 | 1.239 | 0.872 | 0.558 | 0.297 | 0.579 | 7.456 |
| GRU | 12.608 | 8.194 | 1.202 | 0.866 | 0.555 | 0.214 | 0.576 | 2.785 |
| LSTM | 12.628 | 8.172 | 1.199 | 0.868 | 0.555 | 0.208 | 0.590 | 2.633 |
| Persistence | 12.969 | 8.251 | 1.210 | 0.866 | 0.562 |  |  | 0.000 |
| ETS (Holt) | 14.216 | 10.110 | 1.483 | 0.804 | 0.414 | 0.336 | 0.611 | -9.613 |
| Prophet | 24.081 | 16.760 | 2.458 | 0.497 | -0.049 | 0.256 | 0.612 | -85.673 |

### h = 4 week(s)

| model | rmse | mae | mase | spearman_cs | spearman_ts | vel_spearman_cs | direction_accuracy | vs_persist_% |
|---|---|---|---|---|---|---|---|---|
| GRU | 14.303 | 10.767 | 1.579 | 0.797 | 0.264 | 0.382 | 0.625 | 15.171 |
| LSTM | 14.656 | 11.003 | 1.614 | 0.787 | 0.235 | 0.375 | 0.605 | 13.078 |
| LightGBM | 14.747 | 11.105 | 1.629 | 0.764 | 0.262 | 0.373 | 0.622 | 12.538 |
| XGBoost | 14.938 | 11.271 | 1.653 | 0.767 | 0.230 | 0.372 | 0.605 | 11.402 |
| Chronos-Bolt (pretrained) | 15.333 | 10.790 | 1.583 | 0.788 | 0.267 | 0.360 | 0.618 | 9.059 |
| SARIMAX | 16.605 | 11.923 | 1.749 | 0.740 | 0.262 | 0.265 | 0.567 | 1.515 |
| Persistence | 16.861 | 11.371 | 1.668 | 0.755 | 0.326 |  |  | 0.000 |
| ETS (Holt) | 17.338 | 12.278 | 1.801 | 0.701 | 0.285 | 0.262 | 0.590 | -2.833 |
| HistGradientBoosting | 19.845 | 15.090 | 2.214 | 0.665 | 0.146 | 0.295 | 0.562 | -17.699 |
| Prophet | 24.509 | 17.197 | 2.523 | 0.493 | -0.001 | 0.247 | 0.594 | -45.363 |

Reading: cross-sectional Spearman is inflated by persistent brand-level differences; the time-series and velocity Spearman columns are the harder tests. Persistence is a strong baseline at h=1 because weekly search series are highly autocorrelated. Velocity RMSE at h=1 equals level RMSE by construction (v = y − x and v̂ = ŷ − x); at h=4 it is the level error divided by four, so the velocity Spearman and direction accuracy are the informative velocity metrics.

### Pre-declared targets (acceptance criteria)

Targets are fixed in `src/bmi/config.py` (`TARGETS`). They were written after the first benchmark run and before the final re-run, so they are acceptance criteria rather than an independent blind test:

- Every learned or pretrained model (XGBoost, LightGBM, HistGradientBoosting, LSTM, GRU, Chronos-Bolt): RMSE at least **5% lower** than Persistence, at each horizon.
- Best model by RMSE at each horizon: velocity direction accuracy ≥ **60%** and cross-sectional velocity Spearman ≥ **0.30**.

| horizon | model | metric | value | target | met |
|---|---|---|---|---|---|
| 1 | Chronos-Bolt (pretrained) | RMSE gain vs Persistence | 0.142 | 0.050 | yes |
| 1 | LightGBM | RMSE gain vs Persistence | 0.090 | 0.050 | yes |
| 1 | XGBoost | RMSE gain vs Persistence | 0.079 | 0.050 | yes |
| 1 | HistGradientBoosting | RMSE gain vs Persistence | 0.075 | 0.050 | yes |
| 1 | GRU | RMSE gain vs Persistence | 0.028 | 0.050 | **no** |
| 1 | LSTM | RMSE gain vs Persistence | 0.026 | 0.050 | **no** |
| 1 | Chronos-Bolt (pretrained) | direction accuracy | 0.607 | 0.600 | yes |
| 1 | Chronos-Bolt (pretrained) | velocity Spearman (cross-sectional) | 0.376 | 0.300 | yes |
| 4 | GRU | RMSE gain vs Persistence | 0.152 | 0.050 | yes |
| 4 | LSTM | RMSE gain vs Persistence | 0.131 | 0.050 | yes |
| 4 | LightGBM | RMSE gain vs Persistence | 0.125 | 0.050 | yes |
| 4 | XGBoost | RMSE gain vs Persistence | 0.114 | 0.050 | yes |
| 4 | Chronos-Bolt (pretrained) | RMSE gain vs Persistence | 0.091 | 0.050 | yes |
| 4 | HistGradientBoosting | RMSE gain vs Persistence | -0.177 | 0.050 | **no** |
| 4 | GRU | direction accuracy | 0.625 | 0.600 | yes |
| 4 | GRU | velocity Spearman (cross-sectional) | 0.382 | 0.300 | yes |

**Result:** 13 of 16 checks met. The failures are the learned models that do not reach the gain target: GRU at h=1 (+2.8%), LSTM at h=1 (+2.6%), HistGradientBoosting at h=4 (-17.7%).

### Paired bootstrap: how firm are the leaders?

RMSE differences are resampled over whole test origins (2,000 draws), which keeps the cross-brand correlation within each week. A 95% interval that excludes zero means the gap survives resampling of this 32-week holdout. The test does not capture uncertainty from the choice of holdout itself.

| horizon | model_a | model_b | n_origins | rmse_diff_a_minus_b | ci95_low | ci95_high | share_bootstrap_a_better |
|---|---|---|---|---|---|---|---|
| 1 | Chronos-Bolt (pretrained) | Persistence | 31 | -1.836 | -2.671 | -0.991 | 1.000 |
| 1 | Chronos-Bolt (pretrained) | SARIMAX | 31 | -0.530 | -0.949 | -0.116 | 0.994 |
| 4 | GRU | Persistence | 28 | -2.558 | -3.272 | -1.870 | 1.000 |
| 4 | GRU | LSTM | 28 | -0.353 | -0.567 | -0.136 | 1.000 |

**Why the leader depends on the horizon.** At h=1 the leader is **Chronos-Bolt (pretrained)** (RMSE 11.13). Its RMSE is 0.53 lower than the runner-up SARIMAX (95% CI 0.12 to 0.95 lower). At h=4 the leader is **GRU** (RMSE 14.30), which is 0.35 lower than LSTM (95% CI 0.14 to 0.57 lower). An interval that stays entirely on one side of zero is a firm difference on this holdout. The mechanism below is an interpretation, not a tested result:

- *Short horizon (h=1):* weekly search interest is close to a random walk, so the models are separated mainly by how well they track the current level and short-run dynamics. A pretrained model that never saw this portfolio does well here, as does a model that fits each brand's own short-memory structure.
- *Four weeks ahead (h=4):* errors accumulate, and the forecast has to anticipate turns and mean reversion. A pooled recurrent model trained on all 30 brands together can learn the shared cross-brand pattern from the 128 training weeks. A zero-shot model and a per-brand SARIMAX cannot learn that pattern from this portfolio.

### Per-brand predictability (h = 4, GRU)

Brands whose own dynamics the model tracks well, and those it cannot. A high RMSE here means the brand's search curve is erratic, not that the brand is weak.

**Most predictable**

| brand_name | rmse | mae | spearman_ts | direction_accuracy |
|---|---|---|---|---|
| VITRA | 4.533 | 3.754 | -0.012 | 0.630 |
| NADE | 5.157 | 4.381 | 0.780 | 0.462 |
| JURA | 5.831 | 4.580 | -0.020 | 0.636 |
| KRUG | 6.862 | 5.117 | 0.193 | 0.778 |
| VAISSELLE | 7.132 | 5.864 | 0.462 | 0.731 |

**Least predictable**

| brand_name | rmse | mae | spearman_ts | direction_accuracy |
|---|---|---|---|---|
| BARONCELLI | 19.047 | 16.392 | -0.006 | 0.481 |
| HOUSE OF CAPRICORN | 20.284 | 16.109 | 0.221 | 0.786 |
| NUVOLE DI STOFFA | 23.354 | 20.364 | 0.567 | 0.765 |
| BORGO DELLE TOVAGLIE | 23.859 | 22.356 | 0.086 | 0.867 |
| BANG & OLUFSEN | 25.060 | 16.814 | 0.469 | 0.704 |

Low RMSE with a near-zero time-series Spearman (e.g. VITRA) means the model captures the brand's typical level but not the timing of its moves — useful for a level forecast, useless for calling turns. High RMSE on sparse brands is expected: their series are largely flat zeros punctuated by spikes.

- RMSE rises from h=1 to h=4 for **10/10** models: the level becomes harder to pin down further out.
- Velocity ranking, however, **improves** at h=4 for GRU, LSTM, LightGBM, XGBoost. At one week ahead the realised velocity is mostly week-to-week noise; over four weeks the direction is more persistent and therefore more learnable.

## 5. BMI ranking and momentum states

| state | brands_absolute | brands_relative |
|---|---|---|
| Accelerating (early) | 1 | 3 |
| Decelerating | 2 | 2 |
| Losing momentum | 19 | 9 |
| Stable | 3 | 6 |
| Strong / Accelerating | 4 | 7 |
| Underperforming vs peers | 1 | 3 |

**Investor buckets** (from the peer-relative state):

| investor_bucket | brands |
|---|---|
| Decelerating / Losing | 11 |
| Strong / Accelerating | 9 |
| Stable / Mid-pack | 6 |
| Underperforming vs peers | 3 |
| Early recovery | 1 |

**Portfolio-wide cooling:** the median within-brand demand percentile moved from 78.4 to 60.6 over the last 12 weeks. Because the pull-back is common to most of the book, two state columns are reported:

- `state` — the brand's **absolute** 8-week motion (most of the book reads 'losing momentum' during a market-wide cool-down).
- `state_relative` — motion **net of the portfolio median**, i.e. is the brand gaining or losing *share of attention*. This drives the investor `bucket`.

`bmi` is a **within-week peer percentile**, so its cross-sectional median is ~50 by construction and it ranks brands rather than scoring them absolutely. `bmi_absolute` is the time-varying composite and is the right column for tracking one brand's level through time.

### Full ranking

| rank | brand_name | bmi | bmi_absolute | velocity_8w_rel | velocity_8w_rel_peer | c_demand | c_velocity | c_peer | state | state_relative | bucket | tier | confidence | forecast_4w_velocity | forecast_signal |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | JELLYCAT | 98.333 | 85.318 | 0.323 | 0.428 | 91.875 | 92.949 | 93.333 | Strong / Accelerating | Strong / Accelerating | Strong / Accelerating | A | High | -3.824 | down |
| 2 | MAISON DEUX | 93.333 | 79.357 | 0.069 | 0.173 | 100.000 | 92.949 | 83.333 | Decelerating | Strong / Accelerating | Strong / Accelerating | A | High | -1.952 | down |
| 3 | NADE | 86.667 | 68.691 | -0.003 | 0.102 | 95.000 | 61.538 | 65.000 | Stable | Strong / Accelerating | Strong / Accelerating | A | High | -0.592 | down |
| 4 | VAISSELLE | 83.333 | 66.836 | 0.124 | 0.229 | 53.750 | 97.436 | 86.667 | Strong / Accelerating | Strong / Accelerating | Strong / Accelerating | A | High | -2.906 | down |
| 5 | NUVOLE DI STOFFA | 78.333 | 64.861 | 1.732 | 1.837 | 85.625 | 92.308 | 100.000 | Strong / Accelerating | Strong / Accelerating | Strong / Accelerating | C | Low | -1.791 | down |
| 6 | LES PAS PETITS | 75.000 | 67.570 | 0.056 | 0.161 | 96.250 | 10.256 | 30.000 | Decelerating | Decelerating | Decelerating / Losing | A | High | -2.647 | down |
| 7 | VITRA | 71.667 | 59.108 | 0.022 | 0.126 | 80.000 | 98.718 | 76.667 | Stable | Strong / Accelerating | Strong / Accelerating | B | Medium | 1.322 | up |
| 8 | TITTOT | 70.833 | 59.280 | 0.218 | 0.322 | 91.250 | 37.179 | 43.333 | Strong / Accelerating | Strong / Accelerating | Strong / Accelerating | C | Low | -1.895 | down |
| 9 | CATELLANI & SMITH | 70.833 | 58.655 | -0.089 | 0.016 | 64.375 | 50.641 | 56.667 | Losing momentum | Stable | Stable / Mid-pack | A | High | 1.282 | up |
| 10 | CLASSICON | 70.000 | 59.444 | -0.126 | -0.021 | 80.625 | 88.462 | 90.000 | Losing momentum | Stable | Stable / Mid-pack | A | High | 2.487 | up |
| 11 | FRITZ HANSEN | 68.333 | 55.992 | -0.143 | -0.038 | 58.125 | 75.641 | 80.000 | Losing momentum | Stable | Stable / Mid-pack | A | High | 3.361 | up |
| 12 | USM | 62.500 | 54.762 | -0.054 | 0.051 | 69.375 | 44.231 | 53.333 | Losing momentum | Accelerating (early) | Strong / Accelerating | A | High | 1.404 | up |
| 13 | BORGO DELLE TOVAGLIE | 61.667 | 53.484 | 2.000 | 2.105 | 40.625 | 94.231 | 96.667 | Accelerating (early) | Accelerating (early) | Strong / Accelerating | C | Low | -2.314 | down |
| 14 | KRUG | 59.167 | 53.674 | -0.031 | 0.074 | 81.875 | 80.769 | 73.333 | Stable | Decelerating | Decelerating / Losing | A | High | 1.677 | up |
| 15 | PBM | 57.500 | 50.941 | -0.139 | -0.034 | 60.625 | 59.615 | 60.000 | Losing momentum | Stable | Stable / Mid-pack | A | High | 4.924 | up |
| 16 | HERMAN MILLER | 50.833 | 48.155 | -0.183 | -0.079 | 52.500 | 80.769 | 70.000 | Losing momentum | Stable | Stable / Mid-pack | B | Medium | 0.098 | up |
| 17 | GLAS ITALIA | 45.833 | 43.329 | -0.489 | -0.384 | 43.750 | 21.795 | 16.667 | Losing momentum | Losing momentum | Decelerating / Losing | A | High | 2.521 | up |
| 18 | MEPRA | 45.833 | 44.810 | -0.414 | -0.309 | 83.125 | 10.256 | 21.667 | Losing momentum | Losing momentum | Decelerating / Losing | A | High | 1.731 | up |
| 19 | SPEXTRUM | 43.333 | 44.285 | -0.080 | 0.025 | 88.125 | 9.615 | 3.333 | Losing momentum | Stable | Stable / Mid-pack | A | High | -0.405 | down |
| 20 | LANGE PRODUCTION | 40.833 | 41.663 | -1.354 | -1.249 | 56.875 | 9.615 | 6.667 | Losing momentum | Losing momentum | Decelerating / Losing | C | Low | 1.891 | up |
| 21 | BANG & OLUFSEN | 40.833 | 42.523 | -0.945 | -0.841 | 36.250 | 26.282 | 46.667 | Losing momentum | Losing momentum | Decelerating / Losing | A | High | 1.728 | up |
| 22 | HOUSE OF CAPRICORN | 32.500 | 37.717 | -0.373 | -0.269 | 66.875 | 10.897 | 21.667 | Losing momentum | Losing momentum | Decelerating / Losing | A | High | 1.476 | up |
| 23 | VISTA ALEGRE | 28.333 | 36.803 | -0.045 | 0.060 | 31.250 | 62.821 | 65.000 | Underperforming vs peers | Accelerating (early) | Early recovery | A | High | 2.503 | up |
| 24 | CASE | 26.667 | 36.175 | -0.332 | -0.227 | 60.000 | 12.179 | 13.333 | Losing momentum | Losing momentum | Decelerating / Losing | A | High | 0.636 | up |
| 25 | CORSI DESIGN | 25.833 | 35.068 | -0.556 | -0.451 | 24.375 | 42.308 | 40.000 | Losing momentum | Losing momentum | Decelerating / Losing | A | High | 3.745 | up |
| 26 | BARONCELLI | 24.167 | 35.032 | -0.432 | -0.327 | 60.625 | 10.256 | 10.000 | Losing momentum | Losing momentum | Decelerating / Losing | A | High | 2.955 | up |
| 27 | STANLEY | 12.500 | 26.103 | -0.178 | -0.073 | 2.500 | 39.103 | 50.000 | Losing momentum | Underperforming vs peers | Underperforming vs peers | A | High | 1.322 | up |
| 28 | KAUFFMANN | 10.833 | 24.983 | -0.096 | 0.008 | 6.250 | 36.538 | 33.333 | Losing momentum | Underperforming vs peers | Underperforming vs peers | A | High | 3.410 | up |
| 29 | JURA | 7.500 | 21.276 | -0.113 | -0.008 | 1.875 | 23.718 | 36.667 | Losing momentum | Underperforming vs peers | Underperforming vs peers | A | High | 1.684 | up |
| 30 | HAVILAND | 6.667 | 21.290 | -0.400 | -0.295 | 2.500 | 14.744 | 26.667 | Losing momentum | Losing momentum | Decelerating / Losing | A | High | 1.648 | up |

## 6. Jellycat vs Stanley

| brand_name | rank | bmi | bmi_absolute | level_pct | velocity_4w | velocity_8w | accel_8w | c_demand | c_velocity | c_accel | c_peer | c_shift | state | state_relative | bucket | tier | last_shift_direction | last_shift_week | forecast_4w_velocity | forecast_signal |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| JELLYCAT | 1 | 98.333 | 85.318 | 91.875 | 13.500 | 15.500 | 8.750 | 91.875 | 92.949 | 90.323 | 93.333 | 76.385 | Strong / Accelerating | Strong / Accelerating | Strong / Accelerating | A | up | 2026-11-15 | -3.824 | down |
| STANLEY | 27 | 12.500 | 26.103 | 2.500 | -1.500 | -7.500 | -7.500 | 2.500 | 39.103 | 84.516 | 50.000 | 58.495 | Losing momentum | Underperforming vs peers | Underperforming vs peers | A | down | 2026-11-15 | 1.322 | up |

**Read-out.** JELLYCAT ranks 1/30 (BMI 98.3, Strong / Accelerating) versus STANLEY at 27/30 (BMI 12.5, Underperforming vs peers). The demand component separates them hardest: 92 vs 2 on a 0–100 within-brand percentile, i.e. JELLYCAT is near the top of its own three-year range while STANLEY is near the bottom of its own. Peer-relative 8-week velocity is +0.43 vs -0.07 per week (fraction of the brand's own trailing level), and the latest causal CUSUM shift was up for JELLYCAT and down for STANLEY.

Both 4-week live forecasts are **down** for JELLYCAT and **up** for STANLEY, which is the expected tension in this dataset: the trailing trend and the learned model disagree at the turning point. Treat the forecast as a mean-reversion prior, not as a trend continuation. Forecast quality is bounded by the h=4 benchmark error reported in section 4.

## 7. Structural change points

Most recent **causal CUSUM** shift per brand:

| brand_name | week | direction | magnitude |
|---|---|---|---|
| BARONCELLI | 2026-11-22 | down | 4.384 |
| JELLYCAT | 2026-11-15 | up | 4.095 |
| STANLEY | 2026-11-15 | down | 6.000 |
| HAVILAND | 2026-11-08 | down | 5.416 |
| NUVOLE DI STOFFA | 2026-11-08 | up | 4.321 |
| CASE | 2026-11-01 | down | 4.217 |
| JURA | 2026-10-25 | down | 5.745 |
| PBM | 2026-10-25 | down | 4.771 |
| BANG & OLUFSEN | 2026-09-27 | down | 4.781 |
| CLASSICON | 2026-09-27 | up | 5.096 |
| KRUG | 2026-09-27 | up | 4.022 |
| LES PAS PETITS | 2026-09-13 | up | 8.251 |
| MAISON DEUX | 2026-09-13 | up | 5.490 |
| MEPRA | 2026-09-13 | up | 4.170 |
| VAISSELLE | 2026-08-30 | up | 4.419 |

Retrospective PELT detected **92** additional structural breaks (offline segmentation, not causal).

## 8. Robustness checks

- Fixed-weight BMI vs PCA-based BMI: Spearman ρ = **0.938** across all brand-weeks, **0.943** on the 32 test weeks.
- PCA fitted on the first 3840 brand-weeks only (cutoff 2026-04-19); the test weeks were transformed with the training scaler, loadings and score bounds. Training explained-variance ratio: 53.1%. Loadings: c_demand +0.35, c_velocity +0.54, c_accel +0.25, c_peer +0.51, c_shift +0.51.
- Highest component correlation: 0.711 (components are not redundant).
- The 4-week horizon is harder on level error for every model, while velocity ranking improves for the learned models (see section 4).

## 9. Limitations and compliance

- Google Trends values are request-relative and globally scoped, not Hong Kong-specific. Levels are used only within-brand; cross-brand comparison is rank-based.
- Sparse brands (tiers B/C) are smoothed and shrunk, never imputed. Their scores should be read as directional, not precise.
- Some brand pairs are highly correlated (e.g. CASE / HOUSE OF CAPRICORN ρ = 0.87), which suggests overlapping query semantics rather than independent demand. Their relative ranking is less informative than their joint movement.
- One chronological holdout (32 weeks) — not a rolling-origin evaluation. Prediction intervals are not produced.
- Prophet is unstable on ~2.5 years of weekly data and underperforms; it is retained as a documented baseline, not a recommended model.
- Live forecasts extrapolate from the final observed week; they are model projections, not observed demand, and carry the validation error above.
- Chronos-Bolt was pretrained by its authors on public time series. Its weights may have seen series similar to Google Trends data, but none of this project's test values were used in any fitting, so the test results are not contaminated by this project's own data.
- Public, brand-level aggregate data only. No PII, no post-level or follower-level data, no images, no login-walled sources. The Instagram scope was removed from the submission; see `DATA_GOVERNANCE.md` for the cleanup log.