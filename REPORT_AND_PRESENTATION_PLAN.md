# Step 3/4 Report and Presentation Plan

## Ten-minute video structure

| Time | Speaker/content | Evidence on screen |
| --- | --- | --- |
| 0:00–0:45 | **All members on camera:** introduce the Lane Crawford brand-momentum question and each member's role. | Title slide, member faces, project objective |
| 0:45–1:45 | Data and compliance: explain the 30-brand portfolio, weekly Google Trends, and Meta Business Discovery aggregates. | Data-flow diagram and `DATA_GOVERNANCE.md` controls |
| 1:45–2:45 | Feature engineering: explain engagement velocity/rate, NLP hype and semantic drift, visual novelty, and weekly alignment. | Example feature table and missing-data policy |
| 2:45–4:00 | Modeling: compare equal-weight z-score, PCA, and the denoising `DeepMomentumAE` with a one-dimensional bottleneck. | Architecture diagram and reconstruction/ranking-loss equation |
| 4:00–5:00 | Leakage-safe protocol: show the cutoff at `T-52`, training-only scalers, and the one-year holdout. | Timeline with train/holdout boundary |
| 5:00–6:30 | **Required error analysis:** discuss Spearman rank correlation, NDCG@10, MASE, per-brand errors, SARIMAX failures, sparse social coverage, anomalies, and where Chronos-2 falls back if unavailable. | `outputs/backtest_metrics.csv`, residual table, and two representative brands |
| 6:30–7:45 | Results and watchlist: explain Green Alert, Neutral, Red Alert, and Search/Social/Visual driver attribution. | `outputs/brand_watchlist.csv` and dashboard Tab 1 |
| 7:45–9:15 | Dashboard demonstration: deep-dive chart, anomaly markers, and AI benchmark tab. | Streamlit Tabs 1–3 |
| 9:15–10:00 | Limitations, next steps, and conclusion. **All members return on camera** for the closing slide. | Limitations and takeaways |

## Privacy and compliance statement

The pipeline uses public, brand-level Google Trends and Meta Graph API Business
Discovery aggregates. It does not scrape Instagram pages, comments, hashtags,
user profiles, commenter identities, faces, or other personal information.
Access tokens remain in local environment configuration and are never written to
logs, outputs, notebooks, or presentation slides. Cached media URLs are used
only to derive aggregate brand-level visual features and are not presented as
user profiling evidence.

## Error-analysis checklist

- Report both aggregate and per-brand metrics from `backtest_metrics.csv`,
  including average weekly velocity rank/error/direction metrics alongside trend
  level metrics.
- State that the current search panel is global. After rebuilding the derived
  post and feature panels from the 31-file cache, 17 of 30 current-roster
  brands are covered (6,400 posts across 1,933 of 4,800 brand-weeks, or
  40.27%), while 13 roster brands have no Instagram cache yet (an earlier stale
  parquet had retained only three current-roster brands). Social measures
  official brand posting, not broad consumer buzz.
- Call out zeroed anchored Google Trends series and show the new validation
  failure for NUVOLE DI STOFFA, VISTA ALEGRE, and TITTOT; do not use these
  three series for ranking until recalibrated.
- Explain that Spearman measures ranking quality, NDCG@10 emphasizes the top
  brands, and MASE is scaled by the training-series naive error.
- Inspect the highest-MASE brands and identify sparse coverage, trend
  volatility, structural shifts, or model failures.
- Disclose whether Chronos-2 ran natively or used the explicit persistence
  fallback (`forecast_status`); do not present a fallback as a foundation-model
  result.
- Treat `Insufficient evidence` as a valid watchlist state when social coverage
  is sparse or a future forecast is a fallback. Do not turn a missing feature or
  zero forecast change into a Green/Red alert.
- Explain that MASE is undefined for brands with a constant training series;
  those rows are left unscored rather than divided by an arbitrary scale floor.
- Discuss CUSUM shifts and neural reconstruction-error anomalies as alerts for
  investigation, not proof of causation.
