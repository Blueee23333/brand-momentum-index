# PPT Part — Brand Momentum Index (Haotian Lu)

This folder holds everything behind the group presentation: the two-block PCA
Brand Momentum Index, the 8-week ranking forecast benchmark (Table 1), the
seasonality check, the dashboard and the slides. It is self-contained: run every
command from inside this `ppt_part/` folder. The final written report uses the
Trends-only BMI pipeline elsewhere in the repository; this folder documents the
presentation results.

## Contents

| Path | Contents |
|---|---|
| `slides/` | Presentation deck (`Lane Crawford Brand Momentum Index.pptx`, 22 slides incl. appendix) |
| `src/momentum_index_v4.py` | Builds the weekly index: Google Trends block + Instagram block, PCA per block, equal-weight blend, T-score scaling, green/red alerts, CUSUM change points |
| `src/run_momentum_v2.py`, `src/momentum_v2.py`, `src/momentum_models_v2.py` | 8-week ranking forecast benchmark: Chronos-2, LSTM, SARIMAX, Prophet, PCA, and two baselines (recent trend continues, same as last year) |
| `run_on_mac.sh` | One-command run of the model benchmark (creates the `bm4` environment, runs h = 8 and h = 4/12, writes to `outputs/v4_models/`) |
| `src/seasonality_v4.py` | Month-profile seasonality and Nov–Dec lift per brand |
| `src/build_dashboard_data_v4.py`, `src/make_slide_charts_v4.py`, `src/make_report_figs_v4.py` | Dashboard datasets, slide charts, figures |
| `src/mini_parquet.py` | Pure-Python parquet reader (fallback when pyarrow is unavailable) |
| `notebooks/` | Colab versions of the model run |
| `data/processed/` | Inputs: `google_trends_3yr_raw.csv`, `weekly_multimodal_features.parquet`, `instagram_brand_post_metrics.csv` (copies of the group's processed data) |
| `outputs/v4_index/` | Index results (`momentum_index_current.csv`, `momentum_index_weekly.csv`, `cusum_change_points.csv`, `seasonality.csv`), `slide_charts/`, `report_figs/`, dashboard data and pages, Chinese analysis notes (`report_zh/`) |
| `outputs/v4_models/` | Model benchmark results: `h8/` (Table 1 in `h8/metrics_summary.csv`), `h4_h12/`, run logs |

## Method in brief

- **Data:** 30 Lane Crawford Home & Lifestyle brands, weekly, Nov 2023 – Nov 2026.
  Google Trends (global brand-name search) and Instagram post interactions for all 30 brands.
  Image features are not used.
- **Engagement:** likes + 2 × comments; comments only for brands whose likes are
  visible on less than 60% of posts (6 brands hide likes; noted as a limitation).
- **Index:** PCA on each block (Trends: 4/8/12-week momentum + level; Instagram:
  4/8-week engagement momentum, 8-week posting momentum, engagement level),
  fitted up to 2026-04-12, blended with equal weights and scaled as a T-score (mean 50).
- **Alerts:** green when the index is ≥ 55 and up 5+ points in 4 weeks; red when ≤ 45 and down 5+.
- **Forecast target:** log change of mean Google Trends over the next 8 weeks versus
  the past 8 weeks. Models are ranked by Spearman correlation, Precision@5 and
  direction accuracy on an 80/20 time split and a 52-week test.

## Key results (week of 2026-11-22)

- Chronos-2 is the best ranking model at every horizon and test split
  (8-week Spearman 0.272 on 80/20, 0.368 on the 52-week test).
- Backtest: brands ranked top 5 by Chronos-2 fell 3.0% on average versus 18.8% for
  the bottom 5; the ranking was right in 19 of 25 weeks.
- Jellycat shows a strong gifting season (Oct → Nov search +82% / +61% / +35%),
  with a lower peak this year (76) than last year (88).

## Reproduce (from inside `ppt_part/`)

```bash
pip install pandas numpy scipy scikit-learn pyarrow statsmodels
python -m src.momentum_index_v4          # index -> outputs/v4_index/
python -m src.seasonality_v4             # seasonality -> outputs/v4_index/seasonality.csv
bash run_on_mac.sh                       # model benchmark (installs torch, prophet, chronos)
```

The first two commands reproduce `outputs/v4_index/` exactly. The model benchmark
uses Chronos-2 zero-shot (downloaded from Hugging Face at run time); LSTM, SARIMAX
and Prophet are retrained on each run, so no model weight files are stored.

## Related

- Dashboard: https://haotianlu899.github.io/lc-brand-momentum/
- Session transcript (AI use for this part): `session_transcript_haotian.json` in the group's
  Google Drive folder `session transcript`.
