# Brand Momentum Index (BMI) — Lane Crawford Home & Lifestyle

**Scope.** 30 existing Lane Crawford Home & Lifestyle brands (Jellycat, Stanley + 28 sampled). Public weekly Google Trends data plus one zero-shot pre-trained time-series model (Chronos-Bolt). No Instagram data is used in this submission: the post-level and follower-level files from the legacy social pipeline were deleted (see `DATA_GOVERNANCE.md`, cleanup log). No personal data.

## 1. Executive summary

- **Top-ranked brand:** JELLYCAT (BMI 98.3/100, Strong / Accelerating).
- **Weakest brand:** HAVILAND (BMI 5.0/100, Decelerating / Losing).
- **Accelerating faster than the market** (state_relative = Strong / Accelerating or Accelerating (early)): 9 brands — JELLYCAT, MAISON DEUX, VAISSELLE, SUITE702, SOPHIE LOU JACOBSEN, VITRA, TITTOT, BORGO DELLE TOVAGLIE, RIEDEL.
- **Falling faster than the market** (state_relative = Decelerating or Losing momentum): 12 brands — LES PAS PETITS, FRITZ HANSEN, KRUG, SOCIETY LIMONTA, GLAS ITALIA, MEPRA, BANG & OLUFSEN, LANGE PRODUCTION, HOUSE OF CAPRICORN, CASE, CORSI DESIGN, HAVILAND.
- **Structurally underperforming** (state_relative = Underperforming vs peers): 3 brands — VISTA ALEGRE, STANLEY, JURA.
- **Investor buckets:** Decelerating / Losing (12), Strong / Accelerating (8), Stable / Mid-pack (6), Underperforming vs peers (3), Early recovery (1).
- **1-week-ahead forecast:** best model **Chronos-Bolt (pretrained)** (RMSE 14.48, MAE 9.43, velocity ρ 0.39, direction 61%), 13.0% better RMSE than persistence.
- **4-week-ahead forecast:** best model **LightGBM** (RMSE 17.34, MAE 12.50, velocity ρ 0.41, direction 64%), 15.9% better RMSE than persistence.

## 2. Data audit and sparsity remediation

- Panel: **30 brands × 160 weeks** (2023-11-05 → 2026-11-22, weekly W-SUN).
- Mean pairwise brand correlation: **0.297**.
- Brand-week zero share: **9.33%**.
- **All 30 series are self-normalised to their own maximum of 100**, so raw levels are not cross-brand comparable. The pipeline therefore uses within-brand percentiles and weekly cross-sectional ranks only.

Quality tiers: **A = 22**, **B = 2**, **C = 6** (A clean, B noisy, C sparse/weak).

| brand_name | tier | zero_share | longest_zero_run | longest_flat_run | n_unique |
|---|---|---|---|---|---|
| VITRA | B | 0.000 | 0 | 3 | 20 |
| HERMAN MILLER | B | 0.000 | 0 | 5 | 26 |
| SOCIETY LIMONTA | C | 33.800 | 7 | 6 | 39 |
| BORGO DELLE TOVAGLIE | C | 38.100 | 6 | 5 | 45 |
| TITTOT | C | 28.700 | 8 | 7 | 38 |
| LANGE PRODUCTION | C | 52.500 | 30 | 29 | 51 |
| SUITE702 | C | 57.500 | 16 | 15 | 37 |
| SOPHIE LOU JACOBSEN | C | 65.600 | 11 | 10 | 34 |

Remediation: 3-week rolling median → 4-week rolling mean; expanding within-brand percentile/z-scores; weekly peer ranks; reliability shrinkage toward neutral (A=1.0, B=0.8, C=0.45). No values are fabricated.

**Portfolio provenance.** The final 30-brand portfolio (`data/processed/brands_30.csv`) is the output of sampling run `20261123T054108Z` in `data/raw/sampling_audit.csv`. Two compulsory brands (Jellycat, Stanley) plus 28 candidates drawn at random (seed 42, minimum coverage 0.25). Other runs in the audit log did not define the submitted portfolio:

| run_id | evaluated | accepted | overlap_with_final_30 | role |
|---|---|---|---|---|
| 20261122T093741Z | 9 | 6 | 2 | earlier run / not submitted |
| 20261122T094055Z | 44 | 30 | 9 | earlier run / not submitted |
| 20261122T095127Z | 44 | 30 | 9 | earlier run / not submitted |
| 20261122T163946Z | 4 | 3 | 3 | earlier run / not submitted |
| 20261123T054108Z | 44 | 30 | 25 | final portfolio |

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
| Chronos-Bolt (pretrained) | 14.484 | 9.427 | 1.182 | 0.835 | 0.468 | 0.389 | 0.611 | 12.983 |
| SARIMAX | 14.593 | 9.637 | 1.208 | 0.819 | 0.476 | 0.373 | 0.618 | 12.332 |
| XGBoost | 14.930 | 9.635 | 1.208 | 0.809 | 0.512 | 0.365 | 0.627 | 10.302 |
| HistGradientBoosting | 15.046 | 10.402 | 1.304 | 0.819 | 0.494 | 0.342 | 0.588 | 9.609 |
| LightGBM | 15.079 | 9.661 | 1.211 | 0.808 | 0.505 | 0.356 | 0.630 | 9.410 |
| GRU | 15.988 | 9.926 | 1.244 | 0.801 | 0.498 | 0.257 | 0.576 | 3.952 |
| LSTM | 16.112 | 9.912 | 1.242 | 0.802 | 0.503 | 0.233 | 0.578 | 3.207 |
| ETS (Holt) | 16.137 | 11.442 | 1.434 | 0.758 | 0.338 | 0.365 | 0.610 | 3.052 |
| Persistence | 16.645 | 10.096 | 1.265 | 0.795 | 0.506 |  |  | 0.000 |
| Prophet | 25.492 | 17.929 | 2.247 | 0.480 | -0.055 | 0.284 | 0.608 | -53.145 |

### h = 4 week(s)

| model | rmse | mae | mase | spearman_cs | spearman_ts | vel_spearman_cs | direction_accuracy | vs_persist_% |
|---|---|---|---|---|---|---|---|---|
| LightGBM | 17.335 | 12.501 | 1.567 | 0.695 | 0.192 | 0.412 | 0.639 | 15.893 |
| GRU | 17.359 | 12.338 | 1.546 | 0.727 | 0.173 | 0.411 | 0.632 | 15.779 |
| XGBoost | 17.530 | 12.766 | 1.600 | 0.693 | 0.185 | 0.419 | 0.646 | 14.948 |
| LSTM | 17.541 | 12.705 | 1.592 | 0.722 | 0.057 | 0.435 | 0.643 | 14.894 |
| Chronos-Bolt (pretrained) | 18.207 | 12.421 | 1.557 | 0.725 | 0.199 | 0.391 | 0.634 | 11.662 |
| SARIMAX | 18.574 | 13.115 | 1.644 | 0.679 | 0.228 | 0.340 | 0.585 | 9.886 |
| ETS (Holt) | 18.722 | 13.369 | 1.676 | 0.647 | 0.211 | 0.319 | 0.601 | 9.163 |
| Persistence | 20.611 | 13.458 | 1.687 | 0.668 | 0.249 |  |  | 0.000 |
| HistGradientBoosting | 23.294 | 17.889 | 2.242 | 0.576 | 0.125 | 0.372 | 0.585 | -13.016 |
| Prophet | 25.936 | 18.333 | 2.298 | 0.473 | -0.005 | 0.292 | 0.599 | -25.834 |

Reading: cross-sectional Spearman is inflated by persistent brand-level differences; the time-series and velocity Spearman columns are the harder tests. Persistence is a strong baseline at h=1 because weekly search series are highly autocorrelated. Velocity RMSE at h=1 equals level RMSE by construction (v = y − x and v̂ = ŷ − x); at h=4 it is the level error divided by four, so the velocity Spearman and direction accuracy are the informative velocity metrics.

### Pre-declared targets (acceptance criteria)

Targets are fixed in `src/bmi/config.py` (`TARGETS`). They were written after the first benchmark run and before the final re-run, so they are acceptance criteria rather than an independent blind test:

- Every learned or pretrained model (XGBoost, LightGBM, HistGradientBoosting, LSTM, GRU, Chronos-Bolt): RMSE at least **5% lower** than Persistence, at each horizon.
- Best model by RMSE at each horizon: velocity direction accuracy ≥ **60%** and cross-sectional velocity Spearman ≥ **0.30**.

| horizon | model | metric | value | target | met |
|---|---|---|---|---|---|
| 1 | Chronos-Bolt (pretrained) | RMSE gain vs Persistence | 0.130 | 0.050 | yes |
| 1 | XGBoost | RMSE gain vs Persistence | 0.103 | 0.050 | yes |
| 1 | HistGradientBoosting | RMSE gain vs Persistence | 0.096 | 0.050 | yes |
| 1 | LightGBM | RMSE gain vs Persistence | 0.094 | 0.050 | yes |
| 1 | GRU | RMSE gain vs Persistence | 0.040 | 0.050 | **no** |
| 1 | LSTM | RMSE gain vs Persistence | 0.032 | 0.050 | **no** |
| 1 | Chronos-Bolt (pretrained) | direction accuracy | 0.611 | 0.600 | yes |
| 1 | Chronos-Bolt (pretrained) | velocity Spearman (cross-sectional) | 0.389 | 0.300 | yes |
| 4 | LightGBM | RMSE gain vs Persistence | 0.159 | 0.050 | yes |
| 4 | GRU | RMSE gain vs Persistence | 0.158 | 0.050 | yes |
| 4 | XGBoost | RMSE gain vs Persistence | 0.149 | 0.050 | yes |
| 4 | LSTM | RMSE gain vs Persistence | 0.149 | 0.050 | yes |
| 4 | Chronos-Bolt (pretrained) | RMSE gain vs Persistence | 0.117 | 0.050 | yes |
| 4 | HistGradientBoosting | RMSE gain vs Persistence | -0.130 | 0.050 | **no** |
| 4 | LightGBM | direction accuracy | 0.639 | 0.600 | yes |
| 4 | LightGBM | velocity Spearman (cross-sectional) | 0.412 | 0.300 | yes |

**Result:** 13 of 16 checks met. The failures are the learned models that do not reach the gain target: GRU at h=1 (+4.0%), LSTM at h=1 (+3.2%), HistGradientBoosting at h=4 (-13.0%).

### Paired bootstrap: how firm are the leaders?

RMSE differences are resampled over whole test origins (2,000 draws), which keeps the cross-brand correlation within each week. A 95% interval that excludes zero means the gap survives resampling of this 32-week holdout. The test does not capture uncertainty from the choice of holdout itself.

| horizon | model_a | model_b | n_origins | rmse_diff_a_minus_b | ci95_low | ci95_high | share_bootstrap_a_better |
|---|---|---|---|---|---|---|---|
| 1 | Chronos-Bolt (pretrained) | Persistence | 31 | -2.161 | -3.432 | -0.805 | 0.999 |
| 1 | Chronos-Bolt (pretrained) | SARIMAX | 31 | -0.108 | -0.864 | 0.615 | 0.616 |
| 4 | LightGBM | Persistence | 28 | -3.276 | -4.587 | -1.891 | 1.000 |
| 4 | LightGBM | GRU | 28 | -0.024 | -0.466 | 0.453 | 0.541 |

**Why the leader depends on the horizon.** At h=1 the leader is **Chronos-Bolt (pretrained)** (RMSE 14.48). Its RMSE is 0.11 lower than the runner-up SARIMAX (95% CI -0.61 to 0.86 lower). At h=4 the leader is **LightGBM** (RMSE 17.34), which is 0.02 lower than GRU (95% CI -0.45 to 0.47 lower). An interval that stays entirely on one side of zero is a firm difference on this holdout. The mechanism below is an interpretation, not a tested result:

- *Short horizon (h=1):* weekly search interest is close to a random walk, so the models are separated mainly by how well they track the current level and short-run dynamics. A pretrained model that never saw this portfolio does well here, as does a model that fits each brand's own short-memory structure.
- *Four weeks ahead (h=4):* errors accumulate, and the forecast has to anticipate turns and mean reversion. A pooled recurrent model trained on all 30 brands together can learn the shared cross-brand pattern from the 128 training weeks. A zero-shot model and a per-brand SARIMAX cannot learn that pattern from this portfolio.

### Per-brand predictability (h = 4, LightGBM)

Brands whose own dynamics the model tracks well, and those it cannot. A high RMSE here means the brand's search curve is erratic, not that the brand is weak.

**Most predictable**

| brand_name | rmse | mae | spearman_ts | direction_accuracy |
|---|---|---|---|---|
| VITRA | 4.958 | 4.214 | -0.127 | 0.593 |
| JURA | 6.323 | 4.941 | 0.102 | 0.545 |
| RIEDEL | 6.553 | 5.195 | 0.115 | 0.680 |
| KRUG | 7.769 | 6.675 | 0.346 | 0.741 |
| JELLYCAT | 8.058 | 5.978 | 0.743 | 0.519 |

**Least predictable**

| brand_name | rmse | mae | spearman_ts | direction_accuracy |
|---|---|---|---|---|
| BANG & OLUFSEN | 24.823 | 16.492 | 0.589 | 0.704 |
| BORGO DELLE TOVAGLIE | 28.008 | 24.737 | 0.230 | 0.867 |
| SOPHIE LOU JACOBSEN | 31.807 | 28.711 | -0.132 | 0.875 |
| SOCIETY LIMONTA | 33.017 | 25.077 | -0.216 | 0.571 |
| SUITE702 | 33.819 | 27.509 | 0.061 | 0.708 |

Low RMSE with a near-zero time-series Spearman (e.g. VITRA) means the model captures the brand's typical level but not the timing of its moves — useful for a level forecast, useless for calling turns. High RMSE on sparse brands is expected: their series are largely flat zeros punctuated by spikes.

- RMSE rises from h=1 to h=4 for **10/10** models: the level becomes harder to pin down further out.
- Velocity ranking, however, **improves** at h=4 for Chronos-Bolt (pretrained), GRU, HistGradientBoosting, LSTM, LightGBM, Prophet, XGBoost. At one week ahead the realised velocity is mostly week-to-week noise; over four weeks the direction is more persistent and therefore more learnable.

## 5. BMI ranking and momentum states

| state | brands_absolute | brands_relative |
|---|---|---|
| Accelerating (early) | 1 | 2 |
| Decelerating | 2 | 2 |
| Losing momentum | 18 | 10 |
| Stable | 2 | 6 |
| Strong / Accelerating | 5 | 7 |
| Underperforming vs peers | 2 | 3 |

**Investor buckets** (from the peer-relative state):

| investor_bucket | brands |
|---|---|
| Decelerating / Losing | 12 |
| Strong / Accelerating | 8 |
| Stable / Mid-pack | 6 |
| Underperforming vs peers | 3 |
| Early recovery | 1 |

**Portfolio-wide cooling:** the median within-brand demand percentile moved from 77.9 to 67.5 over the last 12 weeks. Because the pull-back is common to most of the book, two state columns are reported:

- `state` — the brand's **absolute** 8-week motion (most of the book reads 'losing momentum' during a market-wide cool-down).
- `state_relative` — motion **net of the portfolio median**, i.e. is the brand gaining or losing *share of attention*. This drives the investor `bucket`.

`bmi` is a **within-week peer percentile**, so its cross-sectional median is ~50 by construction and it ranks brands rather than scoring them absolutely. `bmi_absolute` is the time-varying composite and is the right column for tracking one brand's level through time.

### Full ranking

| rank | brand_name | bmi | bmi_absolute | velocity_8w_rel | velocity_8w_rel_peer | c_demand | c_velocity | c_peer | state | state_relative | bucket | tier | confidence | forecast_4w_velocity | forecast_signal |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | JELLYCAT | 98.333 | 84.818 | 0.323 | 0.411 | 91.875 | 92.949 | 90.000 | Strong / Accelerating | Strong / Accelerating | Strong / Accelerating | A | High | -0.340 | down |
| 2 | MAISON DEUX | 93.333 | 78.920 | 0.069 | 0.157 | 100.000 | 92.949 | 80.000 | Decelerating | Strong / Accelerating | Strong / Accelerating | A | High | -1.924 | down |
| 3 | VAISSELLE | 82.500 | 66.336 | 0.124 | 0.212 | 53.750 | 97.436 | 83.333 | Strong / Accelerating | Strong / Accelerating | Strong / Accelerating | A | High | -0.471 | down |
| 4 | GINORI 1735 | 81.667 | 66.364 | -0.087 | 0.001 | 90.000 | 62.821 | 66.667 | Losing momentum | Stable | Stable / Mid-pack | A | High | 1.129 | up |
| 5 | SUITE702 | 80.833 | 67.287 | 0.946 | 1.034 | 98.750 | 85.256 | 93.333 | Strong / Accelerating | Strong / Accelerating | Strong / Accelerating | C | Low | 3.848 | up |
| 6 | SOPHIE LOU JACOBSEN | 80.000 | 64.621 | 2.000 | 2.088 | 87.500 | 91.026 | 100.000 | Strong / Accelerating | Strong / Accelerating | Strong / Accelerating | C | Low | 4.131 | up |
| 7 | LES PAS PETITS | 73.333 | 67.070 | 0.056 | 0.144 | 96.250 | 10.256 | 26.667 | Decelerating | Decelerating | Decelerating / Losing | A | High | -1.786 | down |
| 8 | CATELLANI & SMITH | 69.167 | 58.467 | -0.089 | -0.001 | 64.375 | 50.641 | 56.667 | Losing momentum | Stable | Stable / Mid-pack | A | High | 1.831 | up |
| 9 | VITRA | 68.333 | 58.758 | 0.022 | 0.110 | 80.000 | 98.718 | 73.333 | Stable | Strong / Accelerating | Strong / Accelerating | B | Medium | 1.111 | up |
| 10 | TITTOT | 67.500 | 59.168 | 0.218 | 0.306 | 91.250 | 37.179 | 43.333 | Strong / Accelerating | Strong / Accelerating | Strong / Accelerating | C | Low | 0.385 | up |
| 11 | CLASSICON | 66.667 | 59.069 | -0.126 | -0.038 | 80.625 | 88.462 | 86.667 | Losing momentum | Stable | Stable / Mid-pack | A | High | 2.360 | up |
| 12 | FRITZ HANSEN | 64.167 | 55.617 | -0.143 | -0.055 | 58.125 | 75.641 | 76.667 | Losing momentum | Losing momentum | Decelerating / Losing | A | High | 1.481 | up |
| 13 | USM | 60.000 | 54.574 | -0.054 | 0.035 | 69.375 | 44.231 | 53.333 | Losing momentum | Stable | Stable / Mid-pack | A | High | 1.169 | up |
| 14 | BORGO DELLE TOVAGLIE | 59.167 | 53.371 | 2.000 | 2.088 | 40.625 | 94.231 | 96.667 | Accelerating (early) | Accelerating (early) | Strong / Accelerating | C | Low | 2.463 | up |
| 15 | KRUG | 56.667 | 53.549 | -0.031 | 0.057 | 81.875 | 80.769 | 70.000 | Stable | Decelerating | Decelerating / Losing | A | High | 1.282 | up |
| 16 | SOCIETY LIMONTA | 54.167 | 50.407 | -0.225 | -0.137 | 71.250 | 41.667 | 38.333 | Losing momentum | Losing momentum | Decelerating / Losing | C | Low | 0.438 | up |
| 17 | HERMAN MILLER | 49.167 | 47.755 | -0.183 | -0.095 | 52.500 | 80.769 | 63.333 | Losing momentum | Stable | Stable / Mid-pack | B | Medium | 1.607 | up |
| 18 | GLAS ITALIA | 41.667 | 43.079 | -0.489 | -0.401 | 43.750 | 21.795 | 13.333 | Losing momentum | Losing momentum | Decelerating / Losing | A | High | 2.366 | up |
| 19 | MEPRA | 39.167 | 44.310 | -0.414 | -0.326 | 83.125 | 10.256 | 18.333 | Losing momentum | Losing momentum | Decelerating / Losing | A | High | 1.041 | up |
| 20 | SPEXTRUM | 36.667 | 44.035 | -0.080 | 0.008 | 88.125 | 9.615 | 3.333 | Losing momentum | Stable | Stable / Mid-pack | A | High | 0.234 | up |
| 21 | BANG & OLUFSEN | 36.667 | 42.335 | -0.945 | -0.857 | 36.250 | 26.282 | 46.667 | Losing momentum | Losing momentum | Decelerating / Losing | A | High | 1.551 | up |
| 22 | LANGE PRODUCTION | 36.667 | 41.607 | -1.354 | -1.266 | 56.875 | 9.615 | 6.667 | Losing momentum | Losing momentum | Decelerating / Losing | C | Low | 2.741 | up |
| 23 | RIEDEL | 32.500 | 39.960 | -0.010 | 0.079 | 68.125 | 26.923 | 31.667 | Underperforming vs peers | Accelerating (early) | Early recovery | A | High | 1.212 | up |
| 24 | HOUSE OF CAPRICORN | 27.500 | 37.217 | -0.373 | -0.285 | 66.875 | 10.897 | 18.333 | Losing momentum | Losing momentum | Decelerating / Losing | A | High | 1.157 | up |
| 25 | VISTA ALEGRE | 26.667 | 36.428 | -0.045 | 0.043 | 31.250 | 62.821 | 60.000 | Underperforming vs peers | Underperforming vs peers | Underperforming vs peers | A | High | 0.677 | up |
| 26 | CASE | 22.500 | 35.925 | -0.332 | -0.244 | 60.000 | 12.179 | 10.000 | Losing momentum | Losing momentum | Decelerating / Losing | A | High | 1.127 | up |
| 27 | CORSI DESIGN | 21.667 | 34.630 | -0.556 | -0.468 | 24.375 | 42.308 | 38.333 | Losing momentum | Losing momentum | Decelerating / Losing | A | High | 2.493 | up |
| 28 | STANLEY | 11.667 | 25.916 | -0.178 | -0.089 | 2.500 | 39.103 | 50.000 | Losing momentum | Underperforming vs peers | Underperforming vs peers | A | High | 1.253 | up |
| 29 | JURA | 6.667 | 20.776 | -0.113 | -0.025 | 1.875 | 23.718 | 31.667 | Losing momentum | Underperforming vs peers | Underperforming vs peers | A | High | 0.834 | up |
| 30 | HAVILAND | 5.000 | 20.790 | -0.400 | -0.312 | 2.500 | 14.744 | 23.333 | Losing momentum | Losing momentum | Decelerating / Losing | A | High | 1.299 | up |

## 6. Jellycat vs Stanley

| brand_name | rank | bmi | bmi_absolute | level_pct | velocity_4w | velocity_8w | accel_8w | c_demand | c_velocity | c_accel | c_peer | c_shift | state | state_relative | bucket | tier | last_shift_direction | last_shift_week | forecast_4w_velocity | forecast_signal |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| JELLYCAT | 1 | 98.333 | 84.818 | 91.875 | 13.500 | 15.500 | 8.750 | 91.875 | 92.949 | 90.323 | 90.000 | 76.385 | Strong / Accelerating | Strong / Accelerating | Strong / Accelerating | A | up | 2026-11-15 | -0.340 | down |
| STANLEY | 28 | 11.667 | 25.916 | 2.500 | -1.500 | -7.500 | -7.500 | 2.500 | 39.103 | 84.516 | 50.000 | 58.495 | Losing momentum | Underperforming vs peers | Underperforming vs peers | A | down | 2026-11-15 | 1.253 | up |

**Read-out.** JELLYCAT ranks 1/30 (BMI 98.3, Strong / Accelerating) versus STANLEY at 28/30 (BMI 11.7, Underperforming vs peers). The demand component separates them hardest: 92 vs 2 on a 0–100 within-brand percentile, i.e. JELLYCAT is near the top of its own three-year range while STANLEY is near the bottom of its own. Peer-relative 8-week velocity is +0.41 vs -0.09 per week (fraction of the brand's own trailing level), and the latest causal CUSUM shift was up for JELLYCAT and down for STANLEY.

Both 4-week live forecasts are **down** for JELLYCAT and **up** for STANLEY, which is the expected tension in this dataset: the trailing trend and the learned model disagree at the turning point. Treat the forecast as a mean-reversion prior, not as a trend continuation. Forecast quality is bounded by the h=4 benchmark error reported in section 4.

## 7. Structural change points

Most recent **causal CUSUM** shift per brand:

| brand_name | week | direction | magnitude |
|---|---|---|---|
| JELLYCAT | 2026-11-15 | up | 4.095 |
| STANLEY | 2026-11-15 | down | 6.000 |
| HAVILAND | 2026-11-08 | down | 5.416 |
| SOPHIE LOU JACOBSEN | 2026-11-08 | up | 7.000 |
| CASE | 2026-11-01 | down | 4.217 |
| JURA | 2026-10-25 | down | 5.745 |
| BANG & OLUFSEN | 2026-09-27 | down | 4.781 |
| CLASSICON | 2026-09-27 | up | 5.096 |
| KRUG | 2026-09-27 | up | 4.022 |
| LES PAS PETITS | 2026-09-13 | up | 8.251 |
| MAISON DEUX | 2026-09-13 | up | 5.490 |
| MEPRA | 2026-09-13 | up | 4.170 |
| SUITE702 | 2026-08-30 | up | 4.585 |
| VAISSELLE | 2026-08-30 | up | 4.419 |
| SOCIETY LIMONTA | 2026-08-23 | up | 5.324 |

Retrospective PELT detected **91** additional structural breaks (offline segmentation, not causal).

## 8. Robustness checks

- Fixed-weight BMI vs PCA-based BMI: Spearman ρ = **0.930** across all brand-weeks, **0.933** on the 32 test weeks.
- PCA fitted on the first 3840 brand-weeks only (cutoff 2026-04-19); the test weeks were transformed with the training scaler, loadings and score bounds. Training explained-variance ratio: 53.0%. Loadings: c_demand +0.36, c_velocity +0.54, c_accel +0.26, c_peer +0.51, c_shift +0.51.
- Highest component correlation: 0.700 (components are not redundant).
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