# Lane Crawford Brand Momentum Intelligence (`STAT6207` Unified Project)

End-to-end multimodal and statistical brand-attention intelligence system for a reproducible **30-brand × 160-week** Lane Crawford Home & Lifestyle portfolio (`2023-11-05` → `2026-11-22`, including compulsory brands **JELLYCAT** and **STANLEY**).

This unified repository integrates our team's complementary data representations, index formulations, forecasting protocols, and interactive buyer interfaces into a single reproducible codebase.

---

## 1. Unified Architecture & Core Thesis

Public brand-attention data presents three structural challenges:
1. **Scale non-comparability:** Raw Google Trends series are self-normalized (`0–100` per brand), while cross-brand anchor bridges approximate relative search scale imperfectly.
2. **Modality asymmetry & observability:** Official Instagram accounts represent brand publishing and audience reaction (`12,100` cached posts across all 30 brands), with hidden like counts on 6 brands and truncated historical windows on 3 brands.
3. **Nowcasting vs. Forecasting divergence:** Signals that best describe *current* brand buzz do not necessarily minimize out-of-sample *future* prediction error.

To address all three rigorously without losing information, the pipeline is organized into **four integrated layers**:

### Layer 1 — Canonical Data, Multimodal Features & Strict Governance
- **Public Directory & Search Collectors:** `src/scrape_lc_brands.py`, `src/sample_and_fetch_trends.py` (160 Sunday weeks, raw self-normalized + pairwise-validated anchored matrices).
- **Official Social & Pilot UGC Collectors:** `src/map_brand_handles.py`, `src/fetch_brand_social.py`, `src/fetch_public_ugc.py`, `src/fetch_threads_profile.py`.
- **Multimodal Feature Store (`src/extract_multimodal_features.py`):** Weekly engagement velocity, `BAAI/bge-m3` caption hype & semantic drift, and `google/siglip-base-patch16-224` visual novelty (`data/processed/weekly_multimodal_features.parquet`).
- **Automated Coverage & `NaN` Governance (`src/bmi/derive_ig_aggregates.py`, `src/bmi/build_datasets.py`):** Separates static follower snapshots from 160-week time series, classifies all 30 brands (`21 complete_3y`, `6 complete_3y_posts_only`, `3 capped_recent`), preserves missing/hidden values strictly as `NaN`, and emits machine-verified checks to `data/processed/data_quality_report.json`.

### Layer 2 — Multi-Lens Brand Momentum Index Suite & Consensus Watchlist
Rather than relying on a single index assumption, we compute three transparent lenses and synthesize them in `src/build_consensus_watchlist.py` (`outputs/consensus_watchlist.csv`):
- **Lens A — Causal Trends & Structural-Shift BMI (`src/bmi/bmi.py`):** Scale-free within-brand expanding percentiles (Demand, 4w Velocity, Acceleration, Peer Competitiveness, and online two-sided CUSUM + offline PELT change points) on raw Google Trends, with Empirical-Bayes reliability shrinkage by signal-quality tier.
- **Lens B — Two-Stage Balanced GT + IG PCA Index & Seasonality (`src/momentum_index_v4.py`, `src/seasonality_v4.py`):** Separate training-only PCAs on 4 Google Trends momentum signals and 4 Instagram traction signals (using a comments-only fallback when `<60%` of posts expose likes), combined 50/50 on a T-score scale (`50 ± 10`) alongside calendar seasonality profiles (`2024–2026`).
- **Lens C — Deep Multimodal Autoencoder & Anomaly Index (`src/build_momentum_index.py`):** PyTorch Autoencoder + PCA index integrating `bge-m3` text semantics, `SigLIP` visual novelty, engagement, and anchored Trends, flagging regime shifts via neural reconstruction error.

### Layer 3 — Multi-Protocol Forecasting & Unified Social Ablations
- **Protocol A — Short-Horizon Search-Level Benchmark (`src/bmi/forecast.py`, $h=1,4$ weeks, strict 80/20 split):** Evaluates 10 model families (`Chronos-Bolt`, `GRU`, `LSTM`, `LightGBM`, `XGBoost`, `HistGradientBoosting`, `SARIMAX`, `ETS/Holt`, `Prophet`, `Persistence`) against pre-declared acceptance criteria and paired bootstrap CIs.
- **Protocol B — Cross-Sectional Relative Momentum Ranking (`src/momentum_v2.py`, `src/momentum_models_v2.py`, `notebooks/`, $h=4,8,12$ weeks):** Evaluates scale-free log-ratio momentum $y_h(t) = \log(1 + \bar{x}_{t+1:t+h}) - \log(1 + \bar{x}_{t-h+1:t})$ via weekly cross-sectional **Spearman Rank IC** and **Precision@5** on both 80/20 and 52-week holdouts (`Chronos-2`, `LSTM`, `SARIMAX`, `Prophet`, `Ridge`, `GBR`, baselines).
- **Protocol C — Multimodal Covariate & 8-Origin Rolling Robustness (`src/forecast_and_backtest.py`, `src/rolling_origin_backtest.py`, $h=4,8,12$ weeks):** Benchmarks `Chronos-2 Multimodal` on a 52-week holdout and across 8 rolling cutoffs (`velocity MAE`, `direction accuracy`, `velocity NDCG@10`).
- **Unified Social & Multimodal Ablations (`src/bmi/ablation.py`, `outputs/v4_models/`):** Controlled Ridge search-level ablations (compulsory 2-brand & full 21-brand `complete_3y` subsets) and 30-brand 3-block (`Engagement`, `bge-m3 Text`, `SigLIP Image`) Rank-IC ablations converge on one central finding: **multimodal Instagram signals significantly enrich descriptive current-momentum monitoring and anomaly attribution, whereas pretrained univariate Google Trends foundation/sequence models (`Chronos-2`, `Chronos-Bolt`, `GRU`) deliver superior out-of-sample future search forecasts.**

### Layer 4 — Interactive Dashboards & Report Figures
- **Unified 5-Tab Streamlit App (`dashboard/app.py`):** Multi-Lens Consensus, Multimodal Watchlist, Brand Deep Dive (with CUSUM breaks & 2024–2026 Seasonality), Forecast & Ablation Lab, and Data Governance Audit.
- **Zero-Server Standalone HTML Buyer Dashboard (`dashboard/standalone/index.html`):** Self-contained offline D3/JS executive dashboard built via `outputs/v4_index/dashboard_standalone/build.py`.

---

## 2. Quickstart

### Install dependencies
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Run the unified pipeline
```bash
# Fast rebuild of governed datasets, all 3 index lenses, consensus watchlist, figures, standalone HTML & unit tests:
python run_pipeline.py --stage quick

# Full end-to-end re-estimation including all forecasting benchmarks & ablations:
python run_pipeline.py --stage full

# Run unit & governance tests only:
python run_pipeline.py --stage test
```

### Launch the dashboards
```bash
# Interactive 5-tab Streamlit intelligence suite:
streamlit run dashboard/app.py

# Or open the self-contained zero-server HTML executive dashboard directly in any browser:
open dashboard/standalone/index.html
```

---

## 3. Repository Layout

```text
brand-momentum-index/
├── README.md                          # Unified architecture, thesis & quickstart
├── DETAIL.md                          # Deep technical specification of data & multimodal pipeline
├── DATA_GOVERNANCE.md                 # Privacy, API compliance, and strict NaN governance rules
├── requirements.txt                   # Consolidated Python dependencies
├── run_pipeline.py                    # Master CLI orchestrator across all stages
├── src/
│   ├── scrape_lc_brands.py            # Public Lane Crawford brand directory snapshotter
│   ├── sample_and_fetch_trends.py     # Seed-42 30-brand portfolio sampler & Google Trends collector
│   ├── map_brand_handles.py           # Official Instagram handle mapper (requires manual verification)
│   ├── fetch_brand_social.py          # Meta Graph API Business Discovery collector & cache rebuilder
│   ├── fetch_public_ugc.py            # Governed public hashtag/keyword UGC pilot collector
│   ├── fetch_threads_profile.py       # Public Threads profile collector
│   ├── extract_multimodal_features.py # Weekly engagement + BAAI/bge-m3 + SigLIP feature extractor
│   ├── build_momentum_index.py        # Lens C: PyTorch Autoencoder & PCA multimodal index
│   ├── forecast_and_backtest.py       # Protocol C: Chronos-2 multimodal 52w holdout & 12w watchlist
│   ├── rolling_origin_backtest.py     # Protocol C: 8-origin rolling evaluation (4/8/12w)
│   ├── momentum_index_v4.py           # Lens B: Two-stage 50/50 GT+IG PCA index
│   ├── seasonality_v4.py              # Multi-year calendar seasonality classifier
│   ├── momentum_v2.py                 # Protocol B: Relative log-momentum features & Rank-IC splits
│   ├── momentum_models_v2.py          # Protocol B: Chronos-2, LSTM, SARIMAX, Prophet & social ablation
│   ├── run_momentum_v2.py             # Protocol B: Batch runner for h=4,8,12w & bootstrap tests
│   ├── build_dashboard_data_v4.py     # Standalone HTML dashboard dataset builder
│   ├── make_slide_charts_v4.py        # Slide deck chart generator
│   ├── make_report_figs_v4.py         # Publication figure generator
│   ├── build_consensus_watchlist.py   # Multi-lens consensus scorer & Spearman concordance summary
│   └── bmi/                           # Lens A & Protocol A modular package
│       ├── config.py                  # Central parameters & acceptance criteria
│       ├── derive_ig_aggregates.py    # Governed 30-brand IG snapshot/weekly/audit table builder
│       ├── build_datasets.py          # Left-joined 4,800-row governed panel & NaN assertions
│       ├── audit.py                   # Mann-Kendall, sparsity & signal-to-noise tiering
│       ├── features.py                # Causal smoothing, velocity, acceleration & peer ranks
│       ├── bmi.py                     # 5-component causal BMI + two-sided CUSUM + PELT breaks
│       ├── forecast.py                # 10-model h=1,4w benchmark (Chronos-Bolt, GRU, GBDTs, etc.)
│       ├── targets.py                 # Pre-declared target evaluation & paired block bootstrap
│       ├── ablation.py                # 2-brand compulsory & 21-brand complete-3yr IG Ridge ablations
│       ├── make_summary.py            # Enriched brand snapshots & headline JSON
│       └── pipeline.py                # CLI runner for src.bmi steps
├── notebooks/                         # Reproducible Colab GPU notebooks for Chronos-2 / LSTM / Prophet
├── dashboard/
│   ├── app.py                         # Unified 5-tab Streamlit dashboard
│   └── standalone/index.html          # Zero-server standalone HTML executive dashboard
├── data/                              # Raw caches, governed processed panels & multimodal features
├── outputs/                           # Saved indices, consensus watchlist, benchmarks, ablations & PNGs
└── tests/                             # Unit & governance test suite (reliability, Threads, causal BMI)
```
