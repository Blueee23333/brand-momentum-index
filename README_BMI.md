# Brand Momentum Index (BMI) — Google Trends Only

A quantitative study of **brand momentum** for the 30 existing Lane Crawford
Home & Lifestyle brands (Jellycat, Stanley + 28 sampled brands), built strictly
from **public weekly Google Trends** data.

> **Scope change implemented:** Instagram posts and all image/multimodal analysis
> have been removed. Post-level and follower-level files were deleted from the
> archive (see the cleanup log in `DATA_GOVERNANCE.md`). The legacy code remains in
> `archive/legacy_instagram_pipeline/`, is not read by this pipeline, and is
> documented as not used.
>
> **Pre-trained model:** a zero-shot Chronos-Bolt model is evaluated on the same
> 80/20 holdout as every other model.

---

## 1. What it answers

1. **Which brands have strong, weak, or fading momentum?**
   → a transparent **Brand Momentum Index (BMI)** on a 0–100 peer-percentile scale.
2. **Do external search signals quantify momentum, and can future trend velocity be forecast?**
   → strict **80/20 chronological** forecasting of search interest and trend velocity,
   with baselines evaluated before learned models.

---

## 2. Data

| File | Shape | Meaning |
|---|---|---|
| `data/processed/google_trends_3yr_raw.csv` | 160 × 31 | weekly (W-SUN) search interest, 2023-11-05 → 2026-11-22 |
| `data/processed/brands_30.csv` | 30 × 4 | brand, search query, compulsory flag, nonzero-week ratio |
| `data/raw/sampling_audit.csv` | 145 × 7 | reproducible portfolio-selection audit |

**Critical data property:** every one of the 30 raw series is **self-normalised to
its own maximum of 100** (verified in the audit). Raw *levels* are therefore not
comparable across brands. The pipeline uses only:

- within-brand expanding percentiles and robust z-scores, and
- weekly cross-sectional **rank** comparisons.

The old `google_trends_3yr_anchored.csv` is **not used**: its peak-based bridge
collapsed 3 brands to all-zero, crushed 13 more to near-zero, inflated `CASE` to
237 and deflated `JELLYCAT` from 40.5 to 11.7.

---

## 3. Install and run

```bash
pip install -r requirements.txt

# full pipeline: audit → features → forecast → live → BMI → report
python -m src.bmi.pipeline --step all

# individual stages
python -m src.bmi.pipeline --step audit
python -m src.bmi.pipeline --step features
python -m src.bmi.pipeline --step forecast --horizons 1 4
python -m src.bmi.pipeline --step live
python -m src.bmi.pipeline --step bmi
python -m src.bmi.pipeline --step report

# dashboard
streamlit run dashboard/bmi_app.py

# tests
python -m unittest tests.test_bmi_pipeline -v
```

All outputs land in `outputs/bmi/`.

---

## 4. Pipeline

### Step 1 — Audit and sparsity remediation (`src/bmi/audit.py`)
Per-brand diagnostics: missingness, zero share, longest zero/flat runs, distinct
values, CV, robust CV, lag-1 autocorrelation, OLS slope, Mann–Kendall trend test,
signal-to-noise, half-period change. Brands are tiered **A/B/C** (clean / noisy /
sparse). Remediation:

- 3-week rolling **median** (despike) → 4-week rolling **mean**;
- expanding within-brand percentile and robust z-scores;
- weekly cross-sectional percentile ranks (scale-free);
- reliability shrinkage toward neutral for B/C brands (0.80 / 0.45);
- **no imputation and no fabricated demand**.

### Step 2 — Feature engineering (`src/bmi/features.py`)
Velocity block: 1-week difference, 4-week velocity, 4-week growth, 1-week and
4-week acceleration, 4-week rolling slope, 4-week momentum ratio.
Relative block: expanding level percentile, robust z, peer velocity percentile,
peer level percentile, spread vs portfolio median.
Lags: 1, 2, 4, 8 weeks. Calendar controls: week-of-year sin/cos, trend index.

### Step 3 — Forecasting (`src/bmi/forecast.py`)
- Split: **128 train / 32 test weeks**, strictly chronological, no shuffling.
- Targets: search interest at **h = 1** and **h = 4**, plus realised velocity
  `(x[t+h] − x[t]) / h`.
- Baselines first: **Persistence, SARIMAX, ETS (Holt), Prophet**.
- Learned: **XGBoost, LightGBM, HistGradientBoosting, LSTM, GRU** (pooled,
  predicting a scale-free normalised change).
- Pretrained (zero-shot, never fitted here): **Chronos-Bolt** (`amazon/chronos-bolt-small`).
- Pre-declared acceptance targets (`config.TARGETS`) and paired bootstrap intervals
  over test origins (`targets.py`).
- Metrics: **RMSE, MAE, MASE, cross-sectional Spearman, time-series Spearman,
  velocity RMSE/MAE, velocity Spearman, direction accuracy**.
- **Live forecasts** from the final observed week for every live-capable model.

### Step 4 — BMI and change points (`src/bmi/bmi.py`)
Five components, fixed transparent weights:

| Component | Weight | Definition |
|---|---:|---|
| Demand | 0.30 | within-brand expanding percentile of smoothed interest |
| Velocity | 0.30 | within-brand expanding percentile of 4-week change |
| Acceleration | 0.15 | within-brand expanding percentile of weekly acceleration |
| Peer | 0.15 | weekly cross-sectional percentile of 4-week velocity |
| Structural shift | 0.10 | two-sided CUSUM on standardised weekly changes (k=0.5, h=4) |

The composite is shrunk toward 50 for low-signal brands, then converted to a
**within-week peer percentile** (headline BMI). A one-component **PCA** composite
is reported as a robustness check. Change points use **causal CUSUM** on
standardised weekly *changes* — not on the level, which would alarm for months
during a trend — plus **retrospective PELT** (clearly labelled as offline).

Two state columns are reported:

- `state` — the brand's **absolute** 8-week motion. In late 2026 most of the book
  cools together, so this reads "losing momentum" for two thirds of brands.
- `state_relative` — motion **net of the portfolio median**, i.e. gaining or
  losing *share of attention*. This drives the investor `bucket`.

States: `Strong / Accelerating`, `Accelerating (early)`, `Stable`,
`Decelerating`, `Losing momentum`, `Underperforming vs peers`.
Buckets add `Early recovery` for a low-BMI brand that has started to turn up.

### Step 5 — Dashboard (`dashboard/bmi_app.py`)
Five tabs: portfolio ranking (bar chart + sortable table), momentum map
(demand × velocity and peer × acceleration quadrants), brand deep dive (history,
BMI overlay, component bars, change points, live forecast), forecast benchmark
(RMSE and velocity-ρ bars, full metrics, live forecast table), and data quality
(tier counts and per-brand diagnostics). Filters are tier and investor bucket.

---

## 5. Outputs (`outputs/bmi/`)

| File | Contents |
|---|---|
| `audit_summary.md`, `audit_brands.csv`, `audit_portfolio.json` | Step 1 diagnostics |
| `features_weekly.parquet` | 4,800-row engineered panel |
| `forecast_predictions.parquet` | every model × horizon × brand × origin |
| `forecast_metrics.csv` | aggregate benchmark |
| `forecast_metrics_by_brand.csv` | per-brand benchmark |
| `live_forecast.csv` | forecasts from the final observed week |
| `bmi_weekly.parquet` | full BMI history and components |
| `bmi_latest.csv` | 30-brand snapshot: rank, BMI, `state`, `state_relative`, `bucket`, components, live forecast |
| `change_points.csv` | CUSUM (causal) + PELT (retrospective) events |
| `targets_check.csv` | Pre-declared acceptance targets, met / not met, per model and horizon |
| `bootstrap_comparison.csv` | Paired bootstrap RMSE differences over test origins (leader vs Persistence and vs runner-up) |
| `pca_fit.json` | PCA robustness check: training-split fit (rows, cutoff, loadings, variance ratio) |
| `jellycat_vs_stanley.csv` | deep-dive comparison |
| `REPORT.md` | investor-style written report |

### Reading the snapshot

| Column | Meaning |
|---|---|
| `bmi` | within-week peer percentile of `bmi_absolute` (0–100). Ranks brands; its median is ~50 by construction. |
| `bmi_absolute` | the time-varying composite. Use this to track one brand through time. |
| `velocity_8w_rel` | 8-week change in smoothed interest as a fraction of the brand's own trailing level. |
| `velocity_8w_rel_peer` | the same, net of the portfolio median — gaining or losing share of attention. |
| `state` | absolute motion label. |
| `state_relative` | peer-relative motion label. |
| `bucket` | investor bucket derived from `state_relative` + BMI tercile. |
| `forecast_4w_*` | live 4-week-ahead projection from the final observed week. |

The live forecast uses the model that won the h=4 holdout (GRU). Forecast and
trailing trend often disagree at turning points; that is the mean-reversion
signal, and it carries the h=4 validation error.

---

## 6. Repository layout

```
src/bmi/            new Trends-only pipeline
dashboard/bmi_app.py  Streamlit dashboard
outputs/bmi/        generated results
archive/legacy_instagram_pipeline/   old social pipeline (not used)
src/scrape_lc_brands.py, src/sample_and_fetch_trends.py   data provenance
```

---

## 7. Limitations

- Google Trends is global, not Hong Kong-specific, and request-relative.
- One 32-week chronological holdout; no rolling-origin evaluation or intervals.
- Sparse brands (tier C) are directional only.
- Prophet is unstable on ~2.5 years of weekly data and underperforms; retained
  as a documented baseline.
- Live forecasts are projections, not observed demand.

---

## 8. Compliance

Public, brand-level aggregate data only. No PII, no Instagram, no images, no
login-walled sources. See `DATA_GOVERNANCE.md`.
