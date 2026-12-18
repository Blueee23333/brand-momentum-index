# Branch `kelis` — Presentation Analysis (Haotian Lu)

This branch holds the analysis behind the group presentation: the two-block PCA
Brand Momentum Index, the 8-week ranking forecast benchmark (Table 1), the
seasonality check, and the dashboard. The final written report uses the Trends-only
BMI pipeline on another branch; this branch documents the presentation results.

## Files

| Path | Contents |
|---|---|
| `src/momentum_index_v4.py` | Builds the weekly index: Google Trends block + Instagram block, PCA per block, equal-weight blend, T-score scaling, green/red alerts, CUSUM change points |
| `src/run_momentum_v2.py`, `src/momentum_v2.py`, `src/momentum_models_v2.py` | 8-week ranking forecast benchmark: Chronos-2, LSTM, SARIMAX, Prophet, PCA, and two baselines (recent trend continues, same as last year) |
| `src/run_on_mac.sh` | One-command run of the model benchmark on a Mac (creates the `bm4` conda env, runs h = 8 and h = 4/12) |
| `src/seasonality_v4.py` | Month-profile seasonality and Nov–Dec lift per brand |
| `src/build_dashboard_data_v4.py`, `src/make_slide_charts_v4.py`, `src/make_report_figs_v4.py` | Dashboard datasets, slide charts, figures |
| `src/mini_parquet.py` | Pure-Python parquet reader (fallback when pyarrow is unavailable) |
| `notebooks/brand_momentum_v4_colab*.ipynb` | Colab versions of the run |
| `data/processed/` | Inputs: `google_trends_3yr_raw.csv`, `weekly_multimodal_features.parquet`, `instagram_brand_post_metrics.csv`, brand lists |
| `outputs/v4_index/` | Index results (`momentum_index_current.csv`, `momentum_index_weekly.csv`, `cusum_change_points.csv`, `seasonality.csv`), `slide_charts/`, `report_figs/`, dashboard data and pages, Chinese analysis notes (`report_zh/`) |
| `outputs/v4_models/` | Model benchmark results: `h8/` (Table 1), `h4_h12/`, run logs |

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

## Reproduce

```bash
pip install pandas numpy scipy scikit-learn pyarrow statsmodels
python -m src.momentum_index_v4          # index -> outputs/v4_index/
python -m src.seasonality_v4             # seasonality -> outputs/v4_index/seasonality.csv
bash src/run_on_mac.sh                   # model benchmark (installs torch, prophet, chronos)
```

## Related links

- Dashboard: https://haotianlu899.github.io/lc-brand-momentum/
- Presentation slides and recordings: see the group submission folder.
