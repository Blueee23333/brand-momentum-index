# Brand Momentum Index v2 — Research Report

**Lane Crawford Home & Lifestyle · 30 brands · 160 weeks**
**Calendar:** 2023-11-05 → 2026-11-22 (weekly, W-SUN)
**Validation:** strict chronological 80/20 (128 train / 32 test weeks)
**Version:** 2.0 · rebuilt self-contained under `version 2/`

---

## 1. Executive summary

This project rebuilds the Brand Momentum Index (BMI) for the 30-brand Lane
Crawford Home & Lifestyle portfolio and adds a governed Instagram layer. The
core index is unchanged in spirit: a weekly 0–100 peer-relative score built from
Google Trends search interest, designed to separate **demand level** from
**momentum** and to flag structural shifts. What is new in version 2 is a clean
data-governance boundary around Instagram and a two-brand weekly ablation that
asks whether public Instagram post/like activity adds forecasting power beyond
Google Trends.

**The 30-brand Trends benchmark is competitive.** The best 1-week model is the
zero-shot pretrained Chronos-Bolt model at RMSE 11.13 versus 12.97 for
persistence, a **14.2% reduction in error**. The best 4-week model is a GRU at
RMSE 14.30 versus 16.86 for persistence, a **15.2% reduction**. Both gains
survive a paired bootstrap over test origins. Thirteen of sixteen pre-declared
acceptance checks are met.

**Weekly Instagram features do not improve the two-brand forecast.** On
JELLYCAT and STANLEY — the only brands with a complete 3-year weekly public
post/like history — adding IG post/like features to a Trends-only Ridge model
increases RMSE at both horizons. At 1 week the IG-only and persistence baselines
are effectively tied and beat the trend block; at 4 weeks trends-only is best
and the IG block adds 10–12% error. This is a **two-brand pilot**, not a
portfolio-wide verdict on social data.

**The current ranking is led by JELLYCAT, MAISON DEUX, NADE, VAISSELLE and
NUVOLE DI STOFFA.** STANLEY, KAUFFMANN, JURA and HAVILAND sit at the bottom.
Most top brands have a negative 4-week live projection, which is best read as a
seasonal caution rather than a reversal of their relative position.

**Governance is explicit.** Of 30 brands, 2 have complete weekly IG history,
1 has a capped 6-week sample, and 27 have none. Missing weekly IG values are
NaN, never zero. Weekly shares are not publicly available. The profile snapshot
is current scale context only and is not injected into the 160-week model.

---

## 2. Scope and research questions

### 2.1 Portfolio

The panel covers 30 brands in the Lane Crawford Home & Lifestyle scope. Two are
compulsory: **JELLYCAT** and **STANLEY**. They are also the only two brands with
a complete weekly public Instagram post/like history, which is why they anchor
the ablation.

### 2.2 Questions

| # | Question | Evidence |
|---|---|---|
| Q1 | Which brands have rising, stable or falling momentum? | BMI ranking, component scores, change points |
| Q2 | Can a 30-brand Trends model beat naive baselines at 1 and 4 weeks? | Strict 80/20 benchmark, acceptance checks, bootstrap |
| Q3 | Do public weekly IG post/like features add incremental forecast power? | Two-brand subset ablation with identical split and metrics |
| Q4 | What can and cannot be concluded from partial public social data? | Coverage audit, NaN policy, FRITZ HANSEN case note |

### 2.3 What this project is not

- It is **not** a sales forecast. Google Trends measures global attention, not
  Hong Kong sell-through.
- It is **not** a social-media audit. Only public brand-level aggregates are
  used; no PII, comments, captions, media, post URLs or login-walled content.
- It is **not** a 30-brand social backtest. Weekly IG history exists for two
  complete brands and one capped brand only.

---

## 3. Data sources and governance

### 3.1 Inputs

| File | Rows | Role |
|---|---:|---|
| `google_trends_3yr_raw.csv` | 4,800 | 30 brands × 160 weeks of search interest |
| `brands_30.csv` | 30 | Brand list, tier and scope metadata |
| `ig_account_snapshot.csv` | 30 | Current public profile snapshot (followers, total posts, handle, likes visibility) |
| `ig_weekly_summary.csv` | 4,800 | Weekly aggregate post/like counts aligned to the 160-week calendar |
| `ig_extraction_audit.csv` | 30 | Per-brand extraction status and coverage class |
| `sampling_audit.csv` | — | Google Trends sampling provenance |

The merged governed panel is `data/processed/merged_brand_week.csv`:
**4,800 rows × 26 columns**, 30 brands × 160 weeks. `ig_coverage_by_brand.csv`
summarises the weekly IG coverage per brand, and `data_quality_report.json`
records the machine-checkable governance assertions.

### 3.2 Google Trends

Each brand series is self-normalised by Google Trends to its own maximum of
100. **Raw levels are therefore not comparable across brands.** The pipeline
uses only within-brand dynamics and cross-sectional peer-relative ranks. The
audit confirms all 30 series are self-normalised and that there are no missing
Trends values (`trends_nan_rows = 0`).

### 3.3 Instagram: two different objects

This distinction is the most important governance decision in version 2.

1. **Profile snapshot** (`ig_account_snapshot.csv`) — one current observation
   per brand: followers, total posts, handle, likes visibility, collection
   status. It is **scale context only**. It is joined to the latest BMI table
   for display and is **never** injected into the 160-week feature set.
2. **Weekly summary** (`ig_weekly_summary.csv`) — aggregate posts and visible
   likes per brand-week, aligned to the same 160-week calendar. This is the
   only Instagram object eligible for time-series modelling, and only for
   brands with adequate coverage.

### 3.4 Coverage classes

`ig_extraction_audit.csv` supplies `weekly_history_status`, which is mapped to a
three-level coverage class:

| Class | Brands | Weeks with posts | Likes | Modelling status |
|---|---|---:|---|---|
| `complete_3y` | JELLYCAT, STANLEY | 159 / 160 | Visible | Eligible for ablation |
| `capped_recent` | FRITZ HANSEN | 6 / 160 | Hidden | Reported separately; not modelled |
| `none` | 27 brands | 0 / 160 | Unknown | NaN, excluded from ablation; retained in Trends model |

Observed totals:

| Brand | Followers | Total posts | Weeks with posts | Posts in window | Visible likes in window |
|---|---:|---:|---:|---:|---:|
| JELLYCAT | 3,500,000 | 869 | 159 | 596 | 42,986,540 |
| STANLEY | 1,700,000 | 2,500 | 159 | 638 | 20,739,691 |
| FRITZ HANSEN | 808,000 | 3,886 | 6 | 24 | NaN (hidden) |

### 3.5 Missing-data rules

- **No missing value is converted to zero.** The weekly IG panel has 4,476 NaN
  rows out of 4,800. The 27 brands without weekly history have all post and
  like fields NaN and **zero rows with a zero post count**.
- **The only zeros are confirmed zero-post weeks** in a complete history:
  STANLEY on 2026-01-25 and 2026-02-22, with zero visible likes. JELLYCAT has
  no zero-post weeks.
- **The final week (2026-11-22) is partial** for all 30 brands. Its weekly IG
  values are NaN and it is not used as a test origin in the 80/20 benchmark.
- **Weekly shares are not publicly available.** Every row carries
  `weekly_shares_note = not_publicly_available`; shares are never modelled or
  imputed.
- **FRITZ HANSEN is not imputed.** Its 6-week capped sample cannot support a
  128-week training window or a 32-week holdout, and its likes are hidden. It
  is retained as a descriptive case study.

### 3.6 Provenance and non-interference

All inputs were copied read-only into `version 2/data/raw/`. The pipeline writes
only under `version 2/`. No file in the original project folder was modified,
moved or deleted. `data/GOVERNANCE_AND_PROVENANCE.md` records the lineage.

---

## 4. Methodology

### 4.1 Data audit and quality tiers

Before any modelling, each brand series is audited for zero share, longest zero
run, longest flat run and distinct values. Brands are assigned a reliability
tier:

| Tier | Meaning | Brands |
|---|---|---:|
| A | Clean, high-resolution weekly signal | 24 |
| B | Usable but noisy / low resolution | 2 |
| C | Sparse / weak signal — interpret with caution | 4 |

Panel diagnostics: mean pairwise brand correlation **0.291**, maximum **0.873**,
brand-week zero share **5.83%**. The B/C brands are VITRA and HERMAN MILLER
(B), and BORGO DELLE TOVAGLIE, TITTOT, NUVOLE DI STOFFA and LANGE PRODUCTION
(C). NUVOLE DI STOFFA and LANGE PRODUCTION are more than 50% zero weeks, with
long zero runs (26 and 30 weeks respectively).

Remediation is deliberately conservative: two-pass smoothing, within-brand
normalisation, peer-relative benchmarking and reliability shrinkage. Low-signal
brands are flagged and shrunk toward neutral, **not** imputed with synthetic
demand.

### 4.2 Signal processing and features

For each brand-week:

1. **Smoothing** — a 3-week rolling median removes isolated zeros and spikes,
   then a 4-week rolling mean gives the momentum window.
2. **Within-brand normalisation** — expanding-window percentile ranks and
   robust z-scores. Raw levels are never compared across brands.
3. **Velocity** — 4-week and 8-week rates of change.
4. **Acceleration** — second difference over 4 and 8 weeks.
5. **Peer competitiveness** — weekly cross-sectional percentile of velocity and
   acceleration.
6. **Structural shift** — a two-sided CUSUM on within-brand standardised values,
   plus a retrospective PELT segmentation for context.

### 4.3 BMI construction

The BMI is a transparent weighted composite of five components:

| Component | Weight | Meaning |
|---|---:|---|
| Demand | 0.30 | Peer-relative search-demand level |
| Velocity | 0.30 | Within-brand 4-week rate of change |
| Acceleration | 0.15 | Second difference (momentum acceleration) |
| Peer | 0.15 | Cross-sectional competitiveness this week |
| Shift | 0.10 | Structural shift (CUSUM) |

The weighted deviation from neutral (50) is multiplied by a reliability factor:
**A = 1.00, B = 0.80, C = 0.45**. A sparse series therefore cannot top the
ranking on noise alone. A PCA-based alternative is fitted as a robustness check
and reported alongside; it does not drive the headline ranking.

### 4.4 80/20 forecasting design

- **Split:** strict chronological. The first 128 weeks (2023-11-05 →
  2026-04-19) train; the last 32 weeks are held out. No shuffling.
- **Targets:** Google Trends search interest at **h = 1 week** and **h = 4
  weeks** ahead, evaluated at every eligible origin in the test window.
- **Test origins:** 2026-04-19 → 2026-11-15 for h=1; 2026-04-19 → 2026-10-25
  for h=4. Test targets run to 2026-11-22.
- **Observations:** 930 brand-origin pairs at h=1 and 840 at h=4 (31 and 28
  origins per brand respectively).
- **Baselines:** Persistence, SARIMAX, ETS (Holt), Prophet.
- **Learned models:** XGBoost, LightGBM, HistGradientBoosting, LSTM, GRU.
- **Pretrained model:** Amazon Chronos-Bolt Small, zero-shot. It never sees
  this project's training data; it only receives past values.
- **Metrics:** RMSE, MAE, MASE, cross-sectional Spearman, time-series Spearman,
  velocity RMSE, cross-sectional velocity Spearman and direction accuracy.
- **Uncertainty:** paired bootstrap over whole test origins (2,000 draws) for
  selected model pairs.

Pre-declared acceptance targets were fixed in code before the final re-run:
every learned or pretrained model must beat persistence by at least 5% RMSE at
each horizon; the best model at each horizon must reach direction accuracy
≥ 0.60 and cross-sectional velocity Spearman ≥ 0.30. These were written after
the first benchmark, so they are **acceptance criteria, not a blind test**.

### 4.5 Two-brand IG ablation design

The ablation holds everything except the feature block constant:

- **Sample:** JELLYCAT and STANLEY, 128 train weeks and 32 test weeks.
- **Target:** the same Google Trends level at h = 1 and h = 4.
- **Model:** Ridge regression with a blocked time-series validation tail for
  alpha selection. The model predicts the **h-week change** from the origin
  level and adds it back, matching the direct-target convention of the main
  pipeline. This is important: predicting the level directly makes a
  regularised linear model shrink toward the historical mean and lose to
  persistence mechanically.
- **Trend block:** the same causal trend features in every Trends model.
- **IG block:** raw post/like counts, log1p transforms, 4-week rolling means,
  4-week changes, and lags 1/2/4. A compact block (level, 4-week pace, one lag)
  and a full block are both tested, plus post-only and like-only variants.
- **No imputation:** rows with missing IG values are excluded from the ablation.
  JELLYCAT and STANLEY have no missing IG values on any test origin except the
  final partial week, which is not an origin in the 80/20 test set.
- **Metrics:** RMSE, MAE, MASE, direction accuracy and time-series Spearman,
  computed identically for every model.

FRITZ HANSEN is **not** in the ablation. Its 6 observed weeks and hidden likes
cannot support the design; it is reported as a separate case note.

---

## 5. Results

### 5.1 Data quality

The merged panel passes its governance checks:

- 4,800 rows, 30 brands, 160 weeks, 2023-11-05 → 2026-11-22.
- 0 missing Trends values.
- 4,476 missing weekly IG values, preserved as NaN.
- 30 partial-week rows, all on 2026-11-22.
- 2 zero-post rows and 2 zero-like rows, both STANLEY confirmed zeros.
- 0 rows with publicly available shares.
- Snapshot injected into the time series: **false**.
- 27 brands with no weekly history: all post NaN, all like NaN, **0 zero-post
  rows**.

### 5.2 30-brand forecast benchmark

**h = 1 week (930 brand-origin pairs):**

| Model | RMSE | MAE | MASE | Spearman CS | Spearman TS | Vel. Spearman CS | Direction |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Chronos-Bolt (pretrained)** | **11.13** | **7.68** | **1.126** | 0.893 | 0.541 | **0.376** | **0.607** |
| SARIMAX | 11.66 | 8.20 | 1.203 | 0.875 | 0.546 | 0.350 | 0.619 |
| LightGBM | 11.81 | 8.02 | 1.176 | 0.875 | 0.566 | 0.320 | 0.612 |
| XGBoost | 11.95 | 8.04 | 1.179 | 0.874 | 0.561 | 0.307 | 0.605 |
| HistGradientBoosting | 12.00 | 8.45 | 1.239 | 0.872 | 0.558 | 0.297 | 0.579 |
| GRU | 12.61 | 8.19 | 1.202 | 0.866 | 0.555 | 0.214 | 0.576 |
| LSTM | 12.63 | 8.17 | 1.199 | 0.868 | 0.555 | 0.208 | 0.590 |
| Persistence | 12.97 | 8.25 | 1.210 | 0.866 | 0.562 | — | — |
| ETS (Holt) | 14.22 | 10.11 | 1.483 | 0.804 | 0.414 | 0.336 | 0.611 |
| Prophet | 24.08 | 16.76 | 2.458 | 0.497 | −0.049 | 0.256 | 0.612 |

**h = 4 weeks (840 brand-origin pairs):**

| Model | RMSE | MAE | MASE | Spearman CS | Spearman TS | Vel. Spearman CS | Direction |
|---|---:|---:|---:|---:|---:|---:|---:|
| **GRU** | **14.30** | **10.77** | **1.579** | 0.797 | 0.264 | **0.382** | **0.625** |
| LSTM | 14.66 | 11.00 | 1.614 | 0.787 | 0.235 | 0.375 | 0.605 |
| LightGBM | 14.75 | 11.10 | 1.629 | 0.764 | 0.262 | 0.373 | 0.622 |
| XGBoost | 14.94 | 11.27 | 1.653 | 0.767 | 0.230 | 0.372 | 0.605 |
| Chronos-Bolt (pretrained) | 15.33 | 10.79 | 1.583 | 0.788 | 0.267 | 0.360 | 0.618 |
| SARIMAX | 16.61 | 11.92 | 1.749 | 0.740 | 0.262 | 0.265 | 0.567 |
| Persistence | 16.86 | 11.37 | 1.668 | 0.755 | 0.326 | — | — |
| ETS (Holt) | 17.34 | 12.28 | 1.801 | 0.701 | 0.285 | 0.262 | 0.590 |
| HistGradientBoosting | 19.84 | 15.09 | 2.214 | 0.665 | 0.146 | 0.295 | 0.562 |
| Prophet | 24.51 | 17.20 | 2.523 | 0.493 | −0.001 | 0.247 | 0.594 |

The cross-sectional Spearman is high for almost every model because brand
levels are persistent. The harder tests are the **time-series Spearman** and the
**velocity Spearman**; the best models clear both pre-declared velocity targets
(0.376 at h=1, 0.382 at h=4).

### 5.3 Acceptance checks

**13 of 16 checks are met.**

| Horizon | Check | Result |
|---|---|---|
| h=1 | Chronos gain vs persistence ≥ 5% | 14.2% — **met** |
| h=1 | LightGBM gain ≥ 5% | 9.0% — **met** |
| h=1 | XGBoost gain ≥ 5% | 7.9% — **met** |
| h=1 | HistGradientBoosting gain ≥ 5% | 7.5% — **met** |
| h=1 | GRU gain ≥ 5% | 2.8% — **not met** |
| h=1 | LSTM gain ≥ 5% | 2.6% — **not met** |
| h=1 | Best direction accuracy ≥ 0.60 | 0.607 — **met** |
| h=1 | Best velocity Spearman CS ≥ 0.30 | 0.376 — **met** |
| h=4 | GRU gain vs persistence ≥ 5% | 15.2% — **met** |
| h=4 | LSTM gain ≥ 5% | 13.1% — **met** |
| h=4 | LightGBM gain ≥ 5% | 12.5% — **met** |
| h=4 | XGBoost gain ≥ 5% | 11.4% — **met** |
| h=4 | Chronos gain ≥ 5% | 9.1% — **met** |
| h=4 | HistGradientBoosting gain ≥ 5% | −17.7% — **not met** |
| h=4 | Best direction accuracy ≥ 0.60 | 0.625 — **met** |
| h=4 | Best velocity Spearman CS ≥ 0.30 | 0.382 — **met** |

The three misses are informative rather than fatal: at h=1 the recurrent models
are only marginally better than persistence, and at h=4
HistGradientBoosting is materially worse. Model selection should therefore be
horizon-specific, not "pick the most complex model".

### 5.4 Paired bootstrap

| Horizon | A | B | RMSE diff (A − B) | 95% CI | Share A better |
|---|---|---|---:|---|---:|
| 1 | Chronos-Bolt | Persistence | −1.836 | [−2.671, −0.991] | 1.000 |
| 1 | Chronos-Bolt | SARIMAX | −0.530 | [−0.949, −0.116] | 0.994 |
| 4 | GRU | Persistence | −2.558 | [−3.272, −1.870] | 1.000 |
| 4 | GRU | LSTM | −0.353 | [−0.567, −0.136] | 0.9995 |

Negative differences mean model A has lower error. The intervals resample whole
test origins, so they respect the dependence structure of the panel. The
Chronos advantage over persistence and SARIMAX is robust at h=1; the GRU
advantage over persistence and LSTM is robust at h=4.

### 5.5 Current ranking and states

Latest week: 2026-11-22. BMI is the within-week peer percentile (0–100);
`bmi_absolute` is the reliability-shrunk composite before peer ranking.

| Rank | Brand | BMI | Absolute | Bucket | 8w rel. velocity | 8w rel. accel. |
|---:|---|---:|---:|---|---:|---:|
| 1 | JELLYCAT | 98.3 | 85.3 | Strong / Accelerating | +0.32 | +0.18 |
| 2 | MAISON DEUX | 93.3 | 79.4 | Strong / Accelerating | +0.07 | −0.09 |
| 3 | NADE | 86.7 | 68.7 | Strong / Accelerating | −0.00 | −0.09 |
| 4 | VAISSELLE | 83.3 | 66.8 | Strong / Accelerating | +0.12 | +0.07 |
| 5 | NUVOLE DI STOFFA | 78.3 | 64.9 | Strong / Accelerating | +1.73 | +0.73 |
| 6 | LES PAS PETITS | 75.0 | 67.6 | Decelerating / Losing | +0.06 | −0.28 |
| 7 | VITRA | 71.7 | 59.1 | Strong / Accelerating | +0.02 | −0.09 |
| 8 | TITTOT | 70.8 | 59.3 | Strong / Accelerating | +0.22 | +0.29 |
| 9 | CATELLANI & SMITH | 70.8 | 58.7 | Stable / Mid-pack | −0.09 | −0.27 |
| 10 | CLASSICON | 70.0 | 59.4 | Stable / Mid-pack | −0.13 | −0.38 |

Bottom five:

| Rank | Brand | BMI | Absolute | Bucket |
|---:|---|---:|---:|---|
| 26 | BARONCELLI | 24.2 | 35.0 | Decelerating / Losing |
| 27 | STANLEY | 12.5 | 26.1 | Underperforming vs peers |
| 28 | KAUFFMANN | 10.8 | 25.0 | Underperforming vs peers |
| 29 | JURA | 7.5 | 21.3 | Underperforming vs peers |
| 30 | HAVILAND | 6.7 | 21.3 | Decelerating / Losing |

Bucket counts: **9 Strong / Accelerating**, **6 Stable / Mid-pack**,
**11 Decelerating / Losing**, **3 Underperforming vs peers**, **1 Early
recovery**.

Recent causal CUSUM alarms include JELLYCAT up on 2026-11-15, STANLEY down on
2026-11-15, BARONCELLI down on 2026-11-22, HAVILAND down on 2026-11-08 and
NUVOLE DI STOFFA up on 2026-11-08. PELT retrospective breaks cluster around
2026-09-20 for JURA, KRUG and LES PAS PETITS.

The 4-week live projection from the final observed week is **negative for most
top brands** (JELLYCAT −3.82/week, MAISON DEUX −1.95, VAISSELLE −2.91). Given
that the origin week is partial and the forecast target is 2026-12-20, this is
best read as a seasonal caution, not a reversal of the relative ranking.

### 5.6 Two-brand Instagram ablation

**Aggregate metrics:**

| Horizon | Model | RMSE | MAE | MASE | Direction | n test |
|---|---|---:|---:|---:|---:|---:|
| 1 | Persistence | 4.499 | 3.306 | 0.813 | — | 62 |
| 1 | Trends only | 4.840 | 3.596 | 0.885 | 0.536 | 62 |
| 1 | IG only | **4.477** | 3.321 | 0.817 | 0.554 | 62 |
| 1 | Trends + IG posts | 4.928 | 3.611 | 0.888 | 0.536 | 62 |
| 1 | Trends + IG likes | 4.846 | 3.607 | 0.887 | 0.536 | 62 |
| 1 | Trends + IG compact | 4.951 | 3.631 | 0.893 | 0.518 | 62 |
| 1 | Trends + IG full | 5.138 | 3.710 | 0.913 | 0.554 | 62 |
| 4 | Persistence | 9.046 | 6.214 | 1.528 | — | 56 |
| 4 | Trends only | **8.885** | 6.911 | 1.699 | 0.574 | 56 |
| 4 | IG only | 9.033 | 6.275 | 1.543 | 0.463 | 56 |
| 4 | Trends + IG posts | 9.770 | 7.172 | 1.764 | 0.574 | 56 |
| 4 | Trends + IG likes | 8.899 | 6.939 | 1.706 | 0.574 | 56 |
| 4 | Trends + IG compact | 9.835 | 7.211 | 1.773 | 0.593 | 56 |
| 4 | Trends + IG full | 9.934 | 7.198 | 1.770 | 0.574 | 56 |

**Incremental effect of adding IG to the trend block:**

| Horizon | IG block | Incremental RMSE vs Trends only |
|---|---|---:|
| 1 | Posts | −1.8% |
| 1 | Likes | −0.1% |
| 1 | Compact | −2.3% |
| 1 | Full | −6.2% |
| 4 | Posts | −10.0% |
| 4 | Likes | −0.2% |
| 4 | Compact | −10.7% |
| 4 | Full | −11.8% |

Negative values mean the IG block **increased** error. The full block is worse
than the compact block at both horizons, which is consistent with overfitting:
with only two brands and 62 or 56 test observations, fourteen IG features add
more variance than signal.

**Per-brand detail:**

| Horizon | Brand | Best model | RMSE | Persistence RMSE |
|---|---|---|---:|---:|
| 1 | JELLYCAT | IG only | 3.771 | 3.797 |
| 1 | STANLEY | IG only | 5.087 | 5.105 |
| 4 | JELLYCAT | Trends + IG posts | 7.048 | 8.089 |
| 4 | STANLEY | Persistence | 9.910 | 9.910 |

The per-brand picture is more nuanced than the aggregate. At h=1 the IG-only
model is marginally best for both brands, but by a tiny margin over persistence
(0.7% for JELLYCAT, 0.4% for STANLEY). At h=4 the picture splits: JELLYCAT
benefits from trends plus IG posts (7.05 vs 7.16 trends-only, 8.09 persistence),
while STANLEY is best left at persistence and every trend or IG model is worse.
A two-brand average therefore hides real heterogeneity.

### 5.7 FRITZ HANSEN — capped sample

FRITZ HANSEN has **6 observed recent weeks** of public post counts
(2026-10-11 → 2026-11-15; 24 posts in total). All like counts are **hidden**, so
`weekly_visible_likes` is NaN for every observed week. The sample is not used in
the ablation because 6 weeks cannot support a 128-week training window or a
32-week holdout, likes cannot be modelled, and it is a capped recent extract
rather than a complete weekly census. It is retained as a descriptive case
study and as evidence that weekly IG coverage is partial. The 27 brands without
weekly history are not imputed from it.

---

## 6. Discussion

### 6.1 Why persistence is hard to beat at 1 week

Weekly search series are highly autocorrelated. At a 1-week horizon the last
observed value is an excellent predictor, and many complex models add variance
without adding signal. The main benchmark still finds a robust 14.2% gain for
Chronos-Bolt, but the recurrent and gradient-boosted models are only 2–9%
better than persistence. This is why the acceptance targets require a **5%
minimum gain**: a model that is only 2% better is not worth the operational
complexity.

### 6.2 Why IG features do not help in this pilot

There are three plausible and non-exclusive explanations:

1. **Coverage.** Only two brands have a complete weekly history. The model
   cannot learn a stable cross-brand IG relationship from two series.
2. **Redundancy.** Brand posting and search interest are both driven by the
   same marketing calendar. Once the trend block captures the brand's own
   momentum, weekly post/like counts add little independent information.
3. **Overfitting.** The full 14-feature IG block is worse than the compact
   6-feature block at both horizons, which is the signature of too many
   parameters for too few effective observations.

The result should be stated carefully: **with this partial public sample,
weekly IG features do not improve the Trends forecast.** It is not evidence
that Instagram is uninformative in general, and it is not a reason to discard
the IG layer. It is a reason to keep the IG layer as governed context and to
revisit the ablation only after a complete authorised history is available.

### 6.3 Heterogeneity between JELLYCAT and STANLEY

JELLYCAT is the strongest brand in the portfolio and has a dense, visible
weekly IG history. STANLEY is underperforming versus peers and has a sparser
signal in the test window. At h=4, JELLYCAT benefits slightly from adding IG
posts, while STANLEY is best predicted by persistence. A single pooled
coefficient cannot serve both. If the IG layer is extended, brand-specific
models or a hierarchical model with partial pooling would be more appropriate
than one pooled Ridge.

### 6.4 What the ranking means for buyers

The BMI is a **screening and prioritisation tool**. It answers "where is
attention moving?" not "how many units will we sell?". The strongest signal is
the combination of high peer-relative demand and positive relative motion
(JELLYCAT, MAISON DEUX, NADE, VAISSELLE). The weakest signal is the combination
of low demand and negative relative motion (HAVILAND, JURA, KAUFFMANN,
STANLEY).

Two cautions matter:

- **Do not chase a single week.** Confirm with the 4-week live projection and a
  second signal (sales velocity, repeat purchase, stock turn).
- **Separate seasonal from structural.** A negative 4-week projection in
  December can be a post-holiday seasonal effect. Check the same weeks in prior
  years before cutting open-to-buy.

---

## 7. Recommendations

### 7.1 For buying and merchandising

1. **Lean into Strong / Accelerating brands** with feature space, editorial
   placement and deeper buy on proven SKUs. Prioritise JELLYCAT, MAISON DEUX,
   NADE, VAISSELLE and NUVOLE DI STOFFA.
2. **Test Early recovery brands with a measured buy.** VISTA ALEGRE is turning
   up from a low base; commit a small open-to-buy before scaling.
3. **Investigate, do not automatically cut, Decelerating / Losing brands.**
   Check prior-year seasonality and assortment-specific effects first.
4. **Treat Underperforming vs peers as a share-of-attention warning.** STANLEY,
   KAUFFMANN and JURA need a brand-level conversation, not just a reorder cut.
5. **Cross-check every decision with internal sales, sell-through, stock cover
   and margin.** The BMI is an external attention signal, not a P&L forecast.

### 7.2 For the model

1. **Select by horizon.** Use Chronos-Bolt at h=1 and GRU at h=4 for the
   headline benchmark; do not deploy HistGradientBoosting at h=4.
2. **Keep persistence as a mandatory baseline.** Any new model must beat it by
   a meaningful margin before it is promoted.
3. **Keep the IG layer governed and separate.** Do not inject the profile
   snapshot into the time series, and do not zero-fill missing weekly values.
4. **Do not extend the IG ablation to the 27 uncovered brands.** The result
   would be driven by imputation, not evidence.

### 7.3 For data operations

1. **Refresh the weekly IG extract through an authorised Meta Graph API path**
   so that more brands have a complete, visible-like history.
2. **Re-verify the `pending_check` handles** for MEPRA and JURA before the next
   refresh.
3. **Keep the partial-week flag.** The final week should remain NaN until it is
   complete.
4. **Record every extraction run** in the audit table so coverage changes are
   traceable.

---

## 8. Limitations

1. **Google Trends is attention, not sales.** It is global and normalised, not
   Hong Kong sell-through. Cross-brand level comparisons are invalid.
2. **The IG ablation is a two-brand pilot.** It cannot establish a
   portfolio-wide social effect, and the per-brand results already show
   heterogeneity.
3. **Likes are hidden for FRITZ HANSEN and unknown for 27 brands.** The IG
   layer is therefore descriptive context for most of the portfolio.
4. **Weekly shares are not publicly available.** Engagement is measured by
   visible likes only, which understates private or hidden engagement.
5. **The final week is partial.** The latest live projection is provisional.
6. **The acceptance targets were written after the first benchmark.** They are
   acceptance criteria, not a blind pre-registered test.
7. **The BMI weights are fixed and judgemental.** The PCA alternative is a
   robustness check, not a replacement.
8. **Change-point detection is retrospective in part.** PELT breaks are
   context; the causal CUSUM is the operational signal.

---

## 9. Next steps

1. **Authorised social-data refresh** — extend complete weekly post/like
   history beyond two brands; re-run the ablation with a larger, balanced panel.
2. **Hierarchical IG model** — partial pooling across brands instead of one
   pooled Ridge, once coverage improves.
3. **External validation** — join the BMI week to internal sales, sell-through
   and stock cover; test whether BMI changes lead or lag commercial outcomes.
4. **Seasonal decomposition** — separate holiday and summer effects before
   interpreting a negative 4-week projection.
5. **Handle re-verification** — resolve MEPRA and JURA, and document any handle
   changes.
6. **Operational monitoring** — track RMSE and direction accuracy by horizon
   after each refresh; promote a model only if it clears the persistence
   margin.

---

## 10. Reproducibility

```powershell
cd "version 2"
python -m src.run_all
streamlit run app/app.py
```

`python -m src.run_all` rebuilds the merged panel, the audit, features,
forecasts, live projections, BMI, the two-brand ablation and the summary
tables. The pipeline is deterministic given the seed (`SEED = 42`), apart from
GPU/CPU nondeterminism in the deep-learning models and the pretrained Chronos
weights.

Key artifacts:

| Path | Contents |
|---|---|
| `data/processed/merged_brand_week.csv` | 4,800-row governed panel |
| `data/processed/ig_coverage_by_brand.csv` | Coverage class and observed counts |
| `data/processed/data_quality_report.json` | Machine-checkable governance assertions |
| `outputs/bmi/forecast_metrics.csv` | 30-brand benchmark metrics |
| `outputs/bmi/forecast_metrics_by_brand.csv` | Per-brand benchmark metrics |
| `outputs/bmi/targets_check.csv` | 16 acceptance checks |
| `outputs/bmi/bootstrap_comparison.csv` | Paired bootstrap intervals |
| `outputs/bmi/bmi_latest.csv` | Latest ranking and live projection |
| `outputs/bmi/bmi_weekly.parquet` | Full weekly BMI panel |
| `outputs/bmi/change_points.csv` | CUSUM and PELT events |
| `outputs/ablation/ablation_metrics.csv` | Ablation aggregate metrics |
| `outputs/ablation/ablation_metrics_by_brand.csv` | Ablation per-brand metrics |
| `outputs/ablation/ablation_predictions.csv` | Ablation test predictions |
| `outputs/ablation/ablation_summary.json` | Ablation summary and lift |
| `outputs/ablation/fritz_hansen_capped_sample.csv` | Capped FRITZ HANSEN weeks |
| `outputs/summary/key_findings.json` | Headline findings |
| `outputs/summary/brand_snapshot_enriched.csv` | Ranking + snapshot + coverage |
| `outputs/summary/model_comparison.csv` | Benchmark with gain vs persistence |
| `outputs/summary/ablation_lift.csv` | Ablation lift table |
| `outputs/summary/coverage_warnings.csv` | Per-brand coverage warnings |

---

## Appendix A — Pre-declared targets

```text
min_rmse_gain_vs_persistence = 0.05
min_best_direction_accuracy  = 0.60
min_best_velocity_spearman_cs = 0.30
```

## Appendix B — Coverage classes

```text
complete_3y   JELLYCAT, STANLEY        159/160 weeks, likes visible
capped_recent FRITZ HANSEN              6/160 weeks, likes hidden
none          27 brands                 0/160 weeks, NaN (not zero)
```

## Appendix C — Governance assertions

```text
trends_nan_rows                      = 0
ig_weekly_nan_rows                   = 4476
partial_week_rows                    = 30
zero_post_rows                       = 2   (STANLEY confirmed zeros)
zero_like_rows                       = 2   (STANLEY confirmed zeros)
shares_publicly_available_rows       = 0
snapshot_injected_into_time_series   = false
no_history_brands_zero_post_rows     = 0
complete_brands_nonpartial_complete  = true
```

---

*Prepared for the Lane Crawford Home & Lifestyle buying team. All data are
public brand-level aggregates. No PII, user-generated content, media or
login-walled data were collected or stored.*
