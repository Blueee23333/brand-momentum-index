# Brand Momentum Index for Lane Crawford Home & Lifestyle

**Project:** CUHK Capstone (STAT6207), Lane Crawford Joyce Group / Beta Labs
**Supervisor:** Dr Ming Cheung · **Business lead:** Arnab Maulik
**Report date:** 26 November 2026 · **Data window:** 5 Nov 2023 – 22 Nov 2026 (weekly)

---

## 1. Executive summary

Buying and merchandising teams at Lane Crawford choose which Home & Lifestyle brands to feature, promote, and reorder. Those decisions rely on historical sales, which lag, and on manual monitoring. This project builds a **Brand Momentum Index (BMI)** for 30 brands in the Lane Crawford Home & Lifestyle directory, using public, brand-level search data from Google Trends.

Main findings:

- **Strongest momentum:** JELLYCAT (BMI 98.3/100, the top brand in its own search history), MAISON DEUX (93.3), NADE (86.7), VAISSELLE (83.3), NUVOLE DI STOFFA (78.3).
- **Weakest:** HAVILAND (6.7), JURA (7.5), KAUFFMANN (10.8), STANLEY (12.5). Stanley is one of the two compulsory brands and is structurally underperforming against its peers.
- **Forecasting:** a pretrained time-series model (Chronos-Bolt) is the best one-week-ahead model (RMSE 11.13 vs 12.97 for persistence, a 14.2% reduction). A pooled GRU is the best four-week-ahead model (RMSE 14.30 vs 16.86, a 15.2% reduction). The bootstrap intervals for both gaps exclude zero.
- **Targets:** 13 of 16 pre-declared acceptance checks are met. The three misses are learned models that do not reach the 5% gain target (GRU and LSTM at h=1, HistGradientBoosting at h=4).
- **Compliance:** the submission uses public, brand-level aggregate data only. Post-level and follower-level Instagram data was deleted from the archive (see Section 4).

The Instagram-based signals in the original brief were **not** used in the final submission; Section 8 explains the scope decision.

---

## 2. Business problem and research question

**Business challenge.** Lane Crawford's buying teams must decide which brands to feature, promote, and reorder. Current inputs are sales data (a lagging indicator), relationship-based intuition, and manual monitoring of runways and trade shows. External signals such as search trends contain early warnings of shifting demand, but there is no systematic way to capture and act on them.

**Research question.** Can external search signals quantify momentum across the Home & Lifestyle brands, identifying which are trending up or down, and can they predict future trend velocity?

**Deliverables (per the brief).**
1. A brand ranking and watchlist for feature, promotion, and reorder decisions.
2. A forecast benchmark on an 80/20 chronological split, with baselines presented first.
3. An analysis justifying the results for the business.

---

## 3. Data

### 3.1 Brand universe
- The public Lane Crawford Home & Lifestyle directory was captured on 22 Nov 2026: **415 brands** (`data/raw/lc_master_brands.csv`).
- **30 brands** were selected: **Jellycat and Stanley** (compulsory, per the Q&A) plus **28 drawn at random** from the directory (seed 42). A candidate was accepted if its search series had at least 25% non-zero weeks.
- Portfolio provenance: the submitted list is the output of sampling run `20261123T054108Z` in `data/raw/sampling_audit.csv`. Its 30 accepted brands match `brands_30.csv` exactly. Earlier runs in the audit log selected different candidates and do not define the submission.

### 3.2 Search interest
- Source: Google Trends, weekly (Sunday-ending), global geography, 160 weeks per brand (`data/processed/google_trends_3yr_raw.csv`, 160 × 30).
- Each brand's series is **self-normalised to its own maximum of 100**. Levels are therefore not comparable across brands. All modelling uses within-brand percentiles or weekly cross-sectional ranks.
- The brand-week zero share is 5.83%. The mean pairwise brand correlation is 0.29. The highest pair is CASE / HOUSE OF CAPRICORN (ρ = 0.87).

### 3.3 Data quality
Brands were tiered by series quality:

| Tier | Meaning | Count | Brands |
|---|---|---:|---|
| A | clean | 24 | — |
| B | noisy / low resolution | 2 | VITRA, HERMAN MILLER |
| C | sparse / zero-inflated | 4 | BORGO DELLE TOVAGLIE, TITTOT, NUVOLE DI STOFFA, LANGE PRODUCTION |

Remediation: a 3-week rolling median, then a 4-week rolling mean, then reliability shrinkage toward neutral (A = 1.0, B = 0.8, C = 0.45). **No values were imputed or fabricated.** Missing or absent weeks are treated as observed zeros, not as evidence of demand.

---

## 4. Compliance and governance

Compliance rules come from the course Q&A and `DATA_GOVERNANCE.md`:
- Public, brand-level, aggregate data only.
- No personal data, no post-level records, no follower-level data, no login-walled sources.
- No storage of PII; anonymise where needed.
- Respect platform terms and rate limits.

**Archive cleanup (26 Nov 2026).** The legacy Instagram pipeline held post-level records, captions, media URLs, and follower counts. These files were **deleted** from the submission workspace:

| Deleted file | Reason |
|---|---|
| `data_processed/brand_posts_clean.parquet` | 2,034 post-level rows with captions, media URLs, and follower counts |
| `data_processed/weekly_multimodal_features.parquet` | Follower fields and post-derived features |
| `outputs/momentum_index_full.parquet`, `outputs/momentum_index_backtest.parquet` | Panels carrying follower counts |
| `outputs/forecast_12w.parquet`, `outputs/brand_watchlist.csv`, `outputs/backtest_metrics.csv` | Outputs of the Instagram pipeline |

Kept:
- `data_processed/brand_handles_30.csv`: public brand-account handles only.
- Legacy code in `archive/legacy_instagram_pipeline/src/` and `docs/`. It holds no data and is not run by any current step. The owner has decided not to delete it.

No file in the active pipeline references the deleted files.

---

## 5. Methodology

### 5.1 Pipeline overview

```
Trends (weekly, 30 brands)
  → Step 1  Data audit and tiering
  → Step 2  Feature engineering (causal)
  → Step 3  80/20 forecasting benchmark (+ pretrained model, targets, bootstrap)
  → Step 3b Live forecasts from the final observed week
  → Step 4  BMI, state labels, change points
  → Step 5  Report generation
```

### 5.2 Features (causal)
Smoothing: 3-week rolling median, then 4-week rolling mean. Features at week *t* use only data up to *t*:
- Velocity: 1-week difference, 4-week velocity, 4-week growth, 1- and 4-week acceleration, 4-week slope, 4-week momentum ratio.
- Relative: expanding within-brand level percentile, robust z-score, peer velocity percentile, peer level percentile, spread versus peer median.
- Lags 1, 2, 4, 8 weeks; week-of-year sine and cosine; trend index.

Causality is tested in `tests/test_bmi_pipeline.py`: changing future values does not change past velocity.

### 5.3 BMI construction

Five components, each on a 0–100 scale (higher = stronger):

| Component | Weight | Definition |
|---|---:|---|
| Demand | 0.30 | Within-brand expanding percentile of smoothed interest |
| Velocity | 0.30 | Within-brand expanding percentile of 4-week change |
| Acceleration | 0.15 | Within-brand expanding percentile of weekly acceleration |
| Peer | 0.15 | Cross-sectional percentile of 4-week velocity among the 30 brands |
| Structural shift | 0.10 | Causal two-sided CUSUM on standardised weekly changes (k = 0.5, h = 4) |

- Low-signal brands are shrunk toward neutral (50) by their tier reliability.
- The headline **BMI** is a within-week peer percentile. Its median is about 50 by construction, so it ranks brands rather than scoring them absolutely. `bmi_absolute` tracks one brand over time.
- **States.** `state` is the brand's absolute 8-week motion. `state_relative` is that motion net of the portfolio median, and it drives the investor **bucket**. Most of the book cooled together in late 2026, so the relative state is the more useful label.

**PCA robustness check.** A one-component PCA composite is reported as a check, not used for ranking. Its scaler, loadings, sign, and score bounds are fitted on the first 128 weeks only (3,840 brand-weeks). The last 32 weeks are transformed, never fitted. The training explained-variance ratio is 53.1%. Spearman agreement with the headline BMI is 0.938 over all brand-weeks and 0.943 on the test weeks.

**Change points.** Causal CUSUM alarms (171 events) and retrospective PELT breaks (92 events, marked as offline and not causal) are listed in `outputs/bmi/change_points.csv`.

### 5.4 Forecasting benchmark

- **Split:** strict chronological 80/20 (128 train weeks, 32 test weeks, no shuffling). Scalers and brand statistics are fitted on training data only. Origins whose target crosses the boundary are excluded.
- **Targets:** search interest at h = 1 and h = 4 weeks.
- **Metrics:** RMSE, MAE, MASE, cross-sectional and time-series Spearman, velocity Spearman, direction accuracy.
- **Baselines:** Persistence, SARIMAX (per brand), ETS (Holt), Prophet (per brand).
- **Learned models:** XGBoost, LightGBM, HistGradientBoosting (pooled); LSTM and GRU (pooled, 12-week sequences).
- **Pretrained model:** Amazon **Chronos-Bolt** (`amazon/chronos-bolt-small`), zero-shot. It is never fitted on this project's data and receives only past values at each origin.

Evaluation sizes: 930 predictions at h = 1 (31 origins × 30 brands) and 840 at h = 4 (28 origins × 30 brands).

### 5.5 Pre-declared targets and bootstrap

Targets are declared in `src/bmi/config.py` (`TARGETS`):
1. Every learned or pretrained model (not the baselines): RMSE at least **5% lower** than Persistence, at each horizon.
2. Best model by RMSE at each horizon: velocity direction accuracy ≥ **60%** and cross-sectional velocity Spearman ≥ **0.30**.

**Caveat.** The targets were written after the first benchmark run and before the final re-run. They are acceptance criteria, not a blind test.

Paired bootstrap: RMSE differences are resampled over whole test origins (2,000 draws), which keeps the cross-brand correlation within each week.

### 5.6 Live forecasts
From the final observed week (week of 22 Nov 2026), each live-capable model projects 1 and 4 weeks ahead. The BMI snapshot reports the 4-week projection from the model that won the h = 4 benchmark.

---

## 6. Results

### 6.1 Forecast benchmark (80/20 holdout)

**Horizon 1 week** (sorted by RMSE)

| Model | RMSE | MAE | MASE | Velocity Spearman | Direction accuracy |
|---|---:|---:|---:|---:|---:|
| **Chronos-Bolt (pretrained)** | **11.13** | 7.68 | 1.13 | 0.38 | 0.61 |
| SARIMAX | 11.66 | 8.20 | 1.20 | 0.35 | 0.62 |
| LightGBM | 11.81 | 8.02 | 1.18 | 0.32 | 0.61 |
| XGBoost | 11.95 | 8.04 | 1.18 | 0.31 | 0.61 |
| HistGradientBoosting | 12.00 | 8.45 | 1.24 | 0.30 | 0.58 |
| GRU | 12.61 | 8.19 | 1.20 | 0.21 | 0.58 |
| LSTM | 12.63 | 8.17 | 1.20 | 0.21 | 0.59 |
| **Persistence** (baseline) | 12.97 | 8.25 | 1.21 | — | — |
| ETS (Holt) | 14.22 | 10.11 | 1.48 | 0.34 | 0.61 |
| Prophet | 24.08 | 16.76 | 2.46 | 0.26 | 0.61 |

**Horizon 4 weeks** (sorted by RMSE)

| Model | RMSE | MAE | MASE | Velocity Spearman | Direction accuracy |
|---|---:|---:|---:|---:|---:|
| **GRU** | **14.30** | 10.77 | 1.58 | 0.38 | 0.63 |
| LSTM | 14.66 | 11.00 | 1.61 | 0.38 | 0.61 |
| LightGBM | 14.75 | 11.11 | 1.63 | 0.37 | 0.62 |
| XGBoost | 14.94 | 11.27 | 1.65 | 0.37 | 0.61 |
| Chronos-Bolt (pretrained) | 15.33 | 10.79 | 1.58 | 0.36 | 0.62 |
| SARIMAX | 16.61 | 11.92 | 1.75 | 0.27 | 0.57 |
| **Persistence** (baseline) | 16.86 | 11.37 | 1.67 | — | — |
| ETS (Holt) | 17.34 | 12.28 | 1.80 | 0.26 | 0.59 |
| HistGradientBoosting | 19.85 | 15.09 | 2.21 | 0.30 | 0.56 |
| Prophet | 24.51 | 17.20 | 2.52 | 0.25 | 0.59 |

The RMSE gap between the best and the worst model is large at h = 4, and most of it comes from the baselines Prophet and ETS and from HistGradientBoosting. Per-brand predictability is best for VITRA, NADE, and JURA (RMSE 4.5–5.8) and worst for NUVOLE DI STOFFA, BORGO DELLE TOVAGLIE, and BANG & OLUFSEN (RMSE 23–25). High RMSE on sparse brands reflects their flat-then-spike series, not weak demand.

### 6.2 Target checks

| Horizon | Model | Check | Value | Target | Met |
|---|---|---|---:|---:|---|
| 1 | Chronos-Bolt | RMSE gain vs Persistence | 14.2% | ≥ 5% | yes |
| 1 | LightGBM | RMSE gain vs Persistence | 9.0% | ≥ 5% | yes |
| 1 | XGBoost | RMSE gain vs Persistence | 7.9% | ≥ 5% | yes |
| 1 | HistGradientBoosting | RMSE gain vs Persistence | 7.5% | ≥ 5% | yes |
| 1 | GRU | RMSE gain vs Persistence | 2.8% | ≥ 5% | **no** |
| 1 | LSTM | RMSE gain vs Persistence | 2.6% | ≥ 5% | **no** |
| 1 | Chronos-Bolt (best) | Direction accuracy | 0.61 | ≥ 0.60 | yes |
| 1 | Chronos-Bolt (best) | Velocity Spearman | 0.38 | ≥ 0.30 | yes |
| 4 | GRU | RMSE gain vs Persistence | 15.2% | ≥ 5% | yes |
| 4 | LSTM | RMSE gain vs Persistence | 13.1% | ≥ 5% | yes |
| 4 | LightGBM | RMSE gain vs Persistence | 12.5% | ≥ 5% | yes |
| 4 | XGBoost | RMSE gain vs Persistence | 11.4% | ≥ 5% | yes |
| 4 | Chronos-Bolt | RMSE gain vs Persistence | 9.1% | ≥ 5% | yes |
| 4 | HistGradientBoosting | RMSE gain vs Persistence | −17.7% | ≥ 5% | **no** |
| 4 | GRU (best) | Direction accuracy | 0.63 | ≥ 0.60 | yes |
| 4 | GRU (best) | Velocity Spearman | 0.38 | ≥ 0.30 | yes |

**13 of 16 checks met.**

### 6.3 Which model leads, and how firm is it?

Paired bootstrap over test origins (95% interval; negative = first model has lower RMSE):

| Horizon | Comparison | RMSE difference | 95% CI |
|---|---|---:|---|
| 1 | Chronos-Bolt vs Persistence | −1.84 | −2.67 to −0.99 |
| 1 | Chronos-Bolt vs SARIMAX (runner-up) | −0.53 | −0.95 to −0.12 |
| 4 | GRU vs Persistence | −2.56 | −3.27 to −1.87 |
| 4 | GRU vs LSTM (runner-up) | −0.35 | −0.57 to −0.14 |

**Why the leader depends on the horizon (interpretation, not tested directly).**
- *One week ahead:* weekly search interest is close to a random walk. Chronos-Bolt, which never saw this portfolio, tracks the current level and short-run dynamics well. SARIMAX, a per-brand model, is a close second.
- *Four weeks ahead:* errors accumulate, and the forecast must anticipate turns and mean reversion. The pooled GRU, trained on all 30 brands together over 128 weeks, can learn a shared cross-brand pattern. The zero-shot model and the per-brand SARIMAX cannot learn that pattern from this portfolio.

These intervals reflect resampling of one 32-week holdout only. They do not capture uncertainty from choosing the holdout itself.

### 6.4 Brand ranking (30 brands, latest week)

| Rank | Brand | Tier | BMI | Relative state | Bucket | 4-week signal |
|---:|---|:---:|---:|---|---|---|
| 1 | JELLYCAT | A | 98.3 | Strong / Accelerating | Strong / Accelerating | down |
| 2 | MAISON DEUX | A | 93.3 | Strong / Accelerating | Strong / Accelerating | down |
| 3 | NADE | A | 86.7 | Strong / Accelerating | Strong / Accelerating | down |
| 4 | VAISSELLE | A | 83.3 | Strong / Accelerating | Strong / Accelerating | down |
| 5 | NUVOLE DI STOFFA | C | 78.3 | Strong / Accelerating | Strong / Accelerating | down |
| 6 | LES PAS PETITS | A | 75.0 | Decelerating | Decelerating / Losing | down |
| 7 | VITRA | B | 71.7 | Strong / Accelerating | Strong / Accelerating | up |
| 8 | TITTOT | C | 70.8 | Strong / Accelerating | Strong / Accelerating | down |
| 9 | CATELLANI & SMITH | A | 70.8 | Stable | Stable / Mid-pack | up |
| 10 | CLASSICON | A | 70.0 | Stable | Stable / Mid-pack | up |
| 11 | FRITZ HANSEN | A | 68.3 | Stable | Stable / Mid-pack | up |
| 12 | USM | A | 62.5 | Accelerating (early) | Strong / Accelerating | up |
| 13 | BORGO DELLE TOVAGLIE | C | 61.7 | Accelerating (early) | Strong / Accelerating | down |
| 14 | KRUG | A | 59.2 | Decelerating | Decelerating / Losing | up |
| 15 | PBM | A | 57.5 | Stable | Stable / Mid-pack | up |
| 16 | HERMAN MILLER | B | 50.8 | Stable | Stable / Mid-pack | up |
| 17 | GLAS ITALIA | A | 45.8 | Losing momentum | Decelerating / Losing | up |
| 18 | MEPRA | A | 45.8 | Losing momentum | Decelerating / Losing | up |
| 19 | SPEXTRUM | A | 43.3 | Stable | Stable / Mid-pack | down |
| 20 | LANGE PRODUCTION | C | 40.8 | Losing momentum | Decelerating / Losing | up |
| 21 | BANG & OLUFSEN | A | 40.8 | Losing momentum | Decelerating / Losing | up |
| 22 | HOUSE OF CAPRICORN | A | 32.5 | Losing momentum | Decelerating / Losing | up |
| 23 | VISTA ALEGRE | A | 28.3 | Accelerating (early) | Early recovery | up |
| 24 | CASE | A | 26.7 | Losing momentum | Decelerating / Losing | up |
| 25 | CORSI DESIGN | A | 25.8 | Losing momentum | Decelerating / Losing | up |
| 26 | BARONCELLI | A | 24.2 | Losing momentum | Decelerating / Losing | up |
| 27 | STANLEY | A | 12.5 | Underperforming vs peers | Underperforming vs peers | up |
| 28 | KAUFFMANN | A | 10.8 | Underperforming vs peers | Underperforming vs peers | up |
| 29 | JURA | A | 7.5 | Underperforming vs peers | Underperforming vs peers | up |
| 30 | HAVILAND | A | 6.7 | Losing momentum | Decelerating / Losing | up |

The 4-week signal is the live projection from the GRU, the h = 4 benchmark winner. It is a model projection, not observed demand. Forecast and trailing trend often disagree at turning points.

**Investor buckets:** Decelerating / Losing (11), Strong / Accelerating (9), Stable / Mid-pack (6), Underperforming vs peers (3), Early recovery (1).

**Market-relative movers.** Ten brands are gaining share of attention against the portfolio median: JELLYCAT, MAISON DEUX, NADE, VAISSELLE, NUVOLE DI STOFFA, VITRA, TITTOT, USM, BORGO DELLE TOVAGLIE, and VISTA ALEGRE. Eleven are losing it: LES PAS PETITS, KRUG, GLAS ITALIA, MEPRA, LANGE PRODUCTION, BANG & OLUFSEN, HOUSE OF CAPRICORN, CASE, CORSI DESIGN, BARONCELLI, and HAVILAND.

**Market-wide cooling.** The median within-brand demand percentile fell from 78.4 to 60.6 over the last 12 weeks. Most brands therefore read "losing momentum" in absolute terms, which is why the relative state is used for buckets.

### 6.5 Jellycat versus Stanley (deep dive)

| | JELLYCAT | STANLEY |
|---|---:|---:|
| Rank / BMI | 1 / 98.3 | 27 / 12.5 |
| Demand component (0–100) | 91.9 | 2.5 |
| Velocity component | 92.9 | 39.1 |
| 8-week velocity (fraction of trailing level) | +0.32 | −0.18 |
| Latest causal CUSUM shift | up (15 Nov 2026) | down (15 Nov 2026) |
| 4-week live projection | down | up |

Jellycat sits near the top of its own three-year search range. Stanley sits near the bottom of its own. The two live projections point in opposite directions. Both reflect the expected tension at turning points, so they should be read as mean-reversion priors rather than trend continuations.

### 6.6 Structural change points
The most recent causal CUSUM shifts include LES PAS PETITS (up, 13 Sep 2026, magnitude 8.3), BARONCELLI (down, 22 Nov 2026), JELLYCAT (up, 15 Nov 2026), STANLEY (down, 15 Nov 2026), and HAVILAND (down, 8 Nov 2026). The full list is in `outputs/bmi/change_points.csv`.

---

## 7. Business application

| Decision | How to use the BMI |
|---|---|
| **Double down on rising brands** | Feature and deepen inventory behind brands in *Strong / Accelerating* (JELLYCAT, MAISON DEUX, NADE, VAISSELLE, NUVOLE DI STOFFA). |
| **Investigate declining brands** | Probe seasonality, assortment fit, and competitor pressure for *Decelerating / Losing* brands, starting with those ranked 17–26. |
| **Prepare buying cycles** | Use the 4-week projections and the state labels to enter negotiations with a view on each brand's trajectory. |
| **Act early** | Use the causal CUSUM alerts to act on structural shifts before they show up in sales. |
| **Review STANLEY and KAUFFMANN** | Both are *Underperforming vs peers*. Confirm whether this is seasonal or a structural assortment problem before any reorder decision. |

**Caveat for buyers.** The index is built from global search interest, not Hong Kong sell-through. It describes attention, not demand that will convert to sales. It is a screening tool that prioritises human review, not a replacement for buyer judgement.

---

## 8. Scope decisions and deviations from the brief

| Brief / Q&A item | Status | Note |
|---|---|---|
| Download brands from Lane Crawford | Done | 415-brand directory captured; 30 selected. |
| Locate and collect public Instagram accounts and images | **Not used** | Post-level and follower data was removed for compliance (Section 4). The Q&A allows public, brand-level aggregates, but the final pipeline is Trends-only. |
| Collect Google Trends data | Done | 160 weeks × 30 brands. |
| Apply pretrained models | Done | Chronos-Bolt, zero-shot, on the same 80/20 split. |
| Locate additional new brands | Not required | Q&A: index the selected brands only. |
| Baseline presented first | Done | Persistence, SARIMAX, ETS, Prophet. |
| Quantitative measurement and target for all training | Done | Metrics for every model; targets pre-declared with the caveat in Section 5.5. |
| 80/20 train/test split | Done | 128 / 32 weeks, chronological. |
| Pooled LSTM against persistence and SARIMAX | Done | Honest result reported. LSTM beats persistence by 2.6% at h = 1 and 13.1% at h = 4. |
| Working dashboard | Optional, present | `dashboard/bmi_app.py` (Streamlit). Not required by the brief. |
| Presentation and video | Not in this workspace | Not produced here. |

**Why Instagram was dropped.** The brief asked for Instagram-based signals, and the Q&A says brand-level public aggregates are acceptable. The project nonetheless deleted the post-level and follower-level data after the compliance audit. The remaining legacy code is documented as not used. If Instagram aggregates are to be reinstated, they must be collected as brand-level counts only, with no captions, URLs, or follower fields.

---

## 9. Limitations

1. **Single search source.** Google Trends is global, not Hong Kong-specific, and each series is request-relative. Levels are used only within a brand.
2. **One holdout.** There is one 32-week chronological holdout and no rolling-origin evaluation. Prediction intervals are not produced.
3. **Sparse brands.** Tier B and C brands are directional only.
4. **Correlated pairs.** Some brand pairs (e.g. CASE / HOUSE OF CAPRICORN) overlap in search semantics, so their relative ranks are less informative than their joint movement.
5. **Targets post-hoc.** The acceptance targets were set after the first benchmark, so they are not an independent test.
6. **Pretrained model exposure.** Chronos-Bolt was pretrained by its authors on public time series. It may have seen similar series, although none of this project's test values were used in fitting.
7. **BMI weights are fixed by judgement.** They are transparent and documented, but not learned or optimised. The PCA robustness check agrees with them closely.
8. **No ground truth for momentum.** The index is validated through forecast accuracy and consistency checks, not against sales outcomes. Sales data was not provided.
9. **Prophet.** It is the weakest baseline and is retained as a documented reference. Its numbers are reproduced from the final run.
10. **Live projections** are model extrapolations from the final observed week, not observed demand.

---

## 10. Reproducibility

**Environment.** Python 3.13 on Windows. Key packages: pandas, numpy, statsmodels, scikit-learn, xgboost, lightgbm, torch, prophet (1.5.0), chronos-forecasting (2.3.2), ruptures, scipy, streamlit.

**Run order:**
```
python -m src.bmi.pipeline --step all        # audit → features → forecast → live → BMI → report
python -m src.bmi.pipeline --step forecast   # benchmark, targets, bootstrap only
python -m unittest tests.test_bmi_pipeline -v
streamlit run dashboard/bmi_app.py           # optional dashboard
```

**Windows note.** Prophet's bundled CmdStan locates `tbb.dll` through `where.exe`, whose output is localised. The forecast module adds Prophet's bundled `tbb` folder to PATH before importing it. No system-level install is needed.

**Seeds.** Portfolio sampling uses seed 42. Neural models and the tree models use seed 42. Chronos-Bolt inference is deterministic.

**Tests.** 11 tests pass: panel shape and self-normalisation, chronological split, persistence, velocity causality, percentile bounds, BMI bounds and completeness, PCA train-only fitting, bootstrap and target logic, and Chronos causality.

**Main outputs (`outputs/bmi/`).**

| File | Contents |
|---|---|
| `bmi_latest.csv` | 30-brand snapshot: BMI, states, buckets, components, live projection |
| `bmi_weekly.parquet` | Full weekly BMI history and components |
| `forecast_metrics.csv`, `forecast_metrics_by_brand.csv` | Benchmark tables |
| `forecast_predictions.parquet` | Every model × horizon × brand × origin |
| `targets_check.csv`, `bootstrap_comparison.csv` | Acceptance checks and paired bootstrap |
| `live_forecast.csv` | Projections from the final observed week |
| `change_points.csv` | CUSUM and PELT events |
| `pca_fit.json` | PCA training-split fit |
| `jellycat_vs_stanley.csv` | Deep-dive comparison |
| `audit_summary.md`, `audit_brands.csv`, `audit_portfolio.json` | Data audit |
| `REPORT.md` | Auto-generated technical report |

---

## 11. Conclusion

A Brand Momentum Index built from public Google Trends data separates the 30-brand Lane Crawford Home & Lifestyle portfolio into clear momentum tiers. JELLYCAT, MAISON DEUX, and NADE lead, while STANLEY, KAUFFMANN, and JURA sit at the bottom. The forecasting results are honest: the best models beat persistence by 14–15% with confidence intervals excluding zero, while several learned models do not meet the stricter 5% gain target. The main limitation is the narrow data source. Restoring brand-level Instagram aggregates would be the most valuable next step, provided compliance rules are followed.
