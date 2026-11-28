# Data Governance — Google Trends-only BMI

This project builds a Brand Momentum Index for the Lane Crawford Home & Lifestyle
portfolio using **public, brand-level aggregate search data only**.

## Scope

- **In scope:** the public Lane Crawford Home & Lifestyle brand directory and
  public weekly Google Trends interest values for the 30 selected brands.
- **Out of scope and removed:** Instagram posts, captions, images, video,
  comment or commenter data, follower-level data, and any form of image or
  multimodal analysis. The previous social pipeline is archived under
  `archive/legacy_instagram_pipeline/` and is not read by the current pipeline.
- **No personal data:** no profiles, user-level records, PII, login-walled
  sources, or browser-session scraping. Do not add them.

## Data sources and limits

- **Trends geography is global**, not Hong Kong-specific. Results describe global
  search interest, not local sell-through.
- **Each brand series is self-normalised to its own maximum of 100.** Raw levels
  are not comparable across brands. The pipeline therefore uses within-brand
  percentiles and weekly cross-sectional ranks. The old peak-anchored matrix is
  not used because its bridge calibration collapsed several brands to zero.
- **Sparse brands** are flagged (tiers B/C), smoothed and shrunk toward neutral.
  They are never imputed with synthetic demand. An absent search week is not
  evidence of zero consumer interest.
- **Trends requests** are cached, separated by randomized delays, and retried
  with backoff. Respect site/API terms and published limits; do not bypass access
  controls.

## Validation and leakage control

- The evaluation split is **strictly chronological 80/20**: the first 128 weeks
  train, the last 32 weeks test. No shuffling.
- All scalers, brand means/standard deviations, percentile histories and model
  parameters are fit on training data only.
- Targets are direct h-step-ahead values. Origins whose target crosses the split
  boundary are excluded from both folds.
- **Live forecasts** start from the final observed week and use only observed
  history; they are model projections, not realised outcomes.
- No model ever falls back to realised future values. Prophet failures fall back
  to flat persistence and are labelled as such.

## Signal interpretation

- The BMI is **relative to peers within each week** (a percentile), not an
  absolute demand level.
- CUSUM flags are causal structural-shift signals. PELT breaks are retrospective
  and labelled as such.
- Association between search interest and brand momentum is not causal proof.
- Low-signal brands carry a confidence label and should be read directionally.

## Auditability

- Brand selection decisions: `data/raw/sampling_audit.csv`.
- Raw Trends cache: `data/raw/trends_cache/`.
- Processed panels: `data/processed/`.
- Generated diagnostics and models: `outputs/bmi/`.
- Model seeds, split boundaries, feature lists and metrics are written alongside
  the outputs (`features_manifest.json`, `audit_portfolio.json`,
  `forecast_metrics.csv`).

## Archive cleanup log

Date: 2026-11-26. Reason: the Instagram scope was removed from the submission, and
the legacy social files held post-level records, captions, media URLs and
follower-level counts, which the course Q&A forbids storing (no PII, anonymise,
no follower-level data).

Deleted (irreversible, not recoverable from this workspace):

| File | What it contained |
|---|---|
| `archive/legacy_instagram_pipeline/data_processed/brand_posts_clean.parquet` | 2,034 post-level rows: captions, media URLs, like/comment counts, follower counts |
| `archive/legacy_instagram_pipeline/data_processed/weekly_multimodal_features.parquet` | Weekly features built from posts, including follower counts and follower observation fields |
| `archive/legacy_instagram_pipeline/outputs/momentum_index_full.parquet` | Panel carrying follower counts and post-derived fields |
| `archive/legacy_instagram_pipeline/outputs/momentum_index_backtest.parquet` | Same as above, backtest copy |
| `archive/legacy_instagram_pipeline/outputs/forecast_12w.parquet` | Forecasts derived from the Instagram pipeline |
| `archive/legacy_instagram_pipeline/outputs/brand_watchlist.csv` | Watchlist with social coverage fields |
| `archive/legacy_instagram_pipeline/outputs/backtest_metrics.csv` | Backtest metrics of the Instagram pipeline |

Kept, with reasons:

- `archive/legacy_instagram_pipeline/data_processed/brand_handles_30.csv`: public
  brand-account handles only (brand_name, handle, stratum, verification). These are
  business accounts, not personal data, and the course brief asked for them.
- `archive/legacy_instagram_pipeline/src/`, `docs/`, `dashboard/`, `tests/`: legacy
  code and documentation. They contain no data. `fetch_brand_social.py` is a collector
  that is not run by any current step. Delete the whole `archive/legacy_instagram_pipeline/`
  folder before submission if course policy forbids keeping scraper code.

No file in the active pipeline (`src/bmi/`, `data/`, `outputs/bmi/`) references the
deleted files.

## Pre-trained model and acceptance targets

- A zero-shot pre-trained time-series model, Amazon Chronos-Bolt
  (`amazon/chronos-bolt-small`), is evaluated on the same 80/20 holdout. It is never
  fitted on this project's data; it receives only past Trends values at each origin.
- Acceptance targets are declared in `src/bmi/config.py` (`TARGETS`) and checked in
  `outputs/bmi/targets_check.csv`. They were written after the first benchmark run,
  so they are acceptance criteria, not a blind test. Paired bootstrap intervals over
  test origins are in `outputs/bmi/bootstrap_comparison.csv`.
- PCA robustness check: fitted on the first 128 weeks only (`outputs/bmi/pca_fit.json`).

## Retention and sharing

Review generated outputs before redistribution. This project does not claim
endorsement by Lane Crawford or Google; users are responsible for confirming
applicable terms and organisational policy.
