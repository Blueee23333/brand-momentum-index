# Brand Momentum Index v2 — Home & Lifestyle

A self-contained rebuild of the Lane Crawford **Brand Momentum Index (BMI)** for 30
Home & Lifestyle brands, with governed Instagram aggregate context and a two-brand
weekly subset ablation.

Everything in this folder is self-contained. The pipeline reads only
`data/raw/`, writes only inside `version 2/`, and never modifies the original
project folder.

---

## What this project answers

1. **Which brands are gaining or losing momentum?** A weekly 0–100 peer-relative
   index built from Google Trends search interest, with velocity, acceleration,
   peer competitiveness and structural-shift components.
2. **Can a 30-brand Trends model beat naive baselines at 1 and 4 weeks?** A
   strict chronological 80/20 benchmark with classical, machine-learning,
   deep-learning and zero-shot pretrained models.
3. **Does public Instagram weekly activity add incremental forecasting power?**
   A subset ablation on JELLYCAT and STANLEY, the only two brands with a complete
   3-year weekly public post/like history.

---

## Quick start

From this folder (`version 2/`):

```powershell
# 1. Build every artifact (panel, audit, features, forecasts, BMI, ablation, summary)
python -m src.run_all

# 2. Launch the dashboard
streamlit run app/app.py
```

Individual steps, if you want to rerun only part of the pipeline:

```powershell
python -m src.build_datasets                 # governed merged panel + coverage
python -m src.bmi.pipeline --step audit
python -m src.bmi.pipeline --step features
python -m src.bmi.pipeline --step forecast
python -m src.bmi.pipeline --step live
python -m src.bmi.pipeline --step bmi
python -m src.ablation                       # two-brand IG subset ablation
python -m src.make_summary                   # dashboard/report-ready tables
```

The legacy `python -m src.bmi.pipeline --step report` is intentionally not part
of `run_all`: the original narrative predates the Instagram layer. The current
narrative is `report/RESEARCH_REPORT.md`.

---

## Folder layout

```text
version 2/
├─ app/
│  └─ app.py                       Streamlit dashboard (self-contained)
├─ data/
│  ├─ raw/                         Immutable copied inputs (read-only)
│  │  ├─ google_trends_3yr_raw.csv
│  │  ├─ brands_30.csv
│  │  ├─ ig_account_snapshot.csv
│  │  ├─ ig_weekly_summary.csv
│  │  ├─ ig_extraction_audit.csv
│  │  └─ sampling_audit.csv
│  ├─ processed/
│  │  ├─ merged_brand_week.csv     30 brands × 160 weeks = 4,800 rows
│  │  ├─ ig_coverage_by_brand.csv  coverage class and observed counts
│  │  └─ data_quality_report.json  machine-readable governance checks
│  ├─ DATA_DICTIONARY.md
│  └─ GOVERNANCE_AND_PROVENANCE.md
├─ outputs/
│  ├─ bmi/                         30-brand Trends pipeline outputs
│  ├─ ablation/                    two-brand IG ablation outputs
│  └─ summary/                     joined, dashboard-ready tables
├─ report/
│  └─ RESEARCH_REPORT.md           full research write-up
├─ src/
│  ├─ build_datasets.py            governed panel builder
│  ├─ ablation.py                  two-brand subset ablation
│  ├─ make_summary.py              summary / key findings
│  ├─ run_all.py                   one-command orchestrator
│  └─ bmi/                         validated 30-brand pipeline
├─ tests/
│  └─ test_bmi_pipeline.py
├─ README.md
└─ requirements.txt
```

---

## Data governance in one screen

| Rule | Implementation |
|---|---|
| Public brand-level aggregate data only | No PII, usernames, comments, captions, media, post URLs or login-walled content. |
| Missing is never zero | Weekly IG fields are NaN for 27 brands and for the partial final week. Only confirmed zero-post weeks are 0 (STANLEY: 2026-01-25 and 2026-02-22). |
| Weekly shares are not public | `weekly_shares_note = not_publicly_available` on every row; never modelled or imputed. |
| Snapshot is context, not a series | `ig_account_snapshot.csv` supplies current followers / total posts only; it is **not** injected into the 160-week feature set. |
| Partial week preserved | 2026-11-22 is `is_partial_week = True` for all 30 brands and carries NaN weekly IG values. |
| Chronological validation | 128 train weeks / 32 test weeks, no shuffling. Scalers and parameters fit on training data only. |
| Capped sample reported separately | FRITZ HANSEN has 6 observed weeks and hidden likes; it is described, never imputed or modelled. |

Coverage classes:

- **`complete_3y`** — JELLYCAT, STANLEY (159/160 weeks observed; final week partial).
- **`capped_recent`** — FRITZ HANSEN (6 weeks, 24 posts, all likes hidden).
- **`none`** — the remaining 27 brands (all weekly post/like fields NaN, not zero).

---

## Headline results

**30-brand Trends benchmark (strict 80/20, 128 train / 32 test weeks):**

| Horizon | Best model | RMSE | Persistence RMSE | Gain vs persistence |
|---|---|---:|---:|---:|
| 1 week | Chronos-Bolt (pretrained, zero-shot) | 11.13 | 12.97 | **+14.2%** |
| 4 weeks | GRU | 14.30 | 16.86 | **+15.2%** |

Paired bootstrap over test origins confirms both gains (95% CI excludes zero;
Chronos beats persistence in 100% of resamples at h=1, GRU in 100% at h=4).
13 of 16 pre-declared acceptance checks are met; the three misses are the 5%
RMSE-gain target for GRU/LSTM at h=1 and HistGradientBoosting at h=4.

**Two-brand Instagram ablation (JELLYCAT + STANLEY):**

| Horizon | Persistence | Trends only | IG only | Trends + IG compact | Trends + IG full |
|---|---:|---:|---:|---:|---:|
| 1 week | 4.50 | 4.84 | **4.48** | 4.95 | 5.14 |
| 4 weeks | 9.05 | **8.88** | 9.03 | 9.83 | 9.93 |

Weekly IG post/like features do **not** improve on the Trends-only forecast in
this pilot. At h=1 the IG-only and persistence baselines are effectively tied
and beat the trend block; at h=4 trends-only is best and adding IG features
increases error. This is a two-brand result, not evidence that Instagram is
generally unhelpful.

**Current ranking (latest week 2026-11-22):** JELLYCAT, MAISON DEUX, NADE,
VAISSELLE and NUVOLE DI STOFFA lead. STANLEY, KAUFFMANN, JURA and HAVILAND sit
at the bottom. The 4-week live projection is negative for most top brands,
which is a seasonal caution rather than a reversal of their relative position.

---

## Dashboard

```powershell
streamlit run app/app.py
```

Seven tabs:

1. **Buyer briefing** — headline, top/bottom, decision framing.
2. **Portfolio ranking** — BMI bar chart and full table.
3. **Momentum map** — demand vs velocity and peer vs acceleration quadrants.
4. **Brand deep dive** — weekly Trends, BMI, IG history, change points.
5. **Forecast benchmark** — metrics, acceptance checks, bootstrap, live forecasts.
6. **Subset ablation** — two-brand IG comparison and per-brand detail.
7. **Data quality & governance** — coverage, NaN warnings, governance rules.

The app reads only files under `version 2/`.

---

## Caveats

- Google Trends series are self-normalised to each brand's own maximum of 100.
  Levels are **not** comparable across brands; only within-brand dynamics and
  peer-relative ranks are used.
- Google Trends measures global attention, not Hong Kong sell-through. Use the
  BMI for screening and prioritisation, then cross-check with internal sales,
  sell-through, stock cover and margin.
- The Instagram weekly sample covers only 2 complete brands plus 1 capped brand.
  The ablation is a pilot, not a portfolio-wide social backtest.
- `MEPRA` and `JURA` remain `pending_check` handles and should be re-verified
  before a future refresh.
- The 2026-11-22 week is partial; treat the latest live projection as
  provisional.

See `report/RESEARCH_REPORT.md` for the full methodology, results and
recommendations, and `data/GOVERNANCE_AND_PROVENANCE.md` for the data lineage.
