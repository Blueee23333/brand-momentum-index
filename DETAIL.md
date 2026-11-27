# Brand Momentum Index — Technical Implementation

## 1. Scope and execution map

This repository implements a brand-level attention pipeline for a 30-brand Lane
Crawford Home & Lifestyle portfolio. It combines weekly Google Trends series
with public, brand-owned Instagram Business/Creator post aggregates, derives
weekly engagement/text/image features, fits descriptive momentum indices,
benchmarks search forecasts, and presents saved outputs in Streamlit.

The main stages are:

1. `src/scrape_lc_brands.py` snapshots the public Lane Crawford brand directory.
2. `src/sample_and_fetch_trends.py` selects a reproducible 30-brand portfolio,
   fetches weekly Trends data, and optionally calibrates a cross-brand matrix.
3. `src/map_brand_handles.py` creates/reuses handle candidates. Collection
   requires a human to set `verified_status=manually_verified`.
4. `src/fetch_brand_social.py` collects a three-year window of public brand
   posts via Meta Business Discovery or accepts sanitized/manual JSON.
5. `src/extract_multimodal_features.py` aligns posts with the Trends calendar
   and calculates engagement, text, and image features.
6. `src/build_momentum_index.py` joins the features and anchored Trends,
   computes baseline/PCA/autoencoder indices, and emits alerts/anomaly flags.
7. `src/forecast_and_backtest.py` evaluates trend forecasts and writes a
   12-week watchlist.
8. `dashboard/app.py` loads the saved index/watchlist/metrics and displays
   three Streamlit tabs with Plotly charts.

`run_overnight.sh` does **not** run the complete pipeline: it runs Steps 2–4
and feature extraction when credentials and a manually verified handle are
available. Index building, forecasting/backtesting, and the dashboard are
separate commands. There is no single orchestrator enforcing freshness or
provenance across every output.

The repository includes already-generated datasets and outputs. Runtime
summaries below describe those checked-in/current files, not a promise that a
fresh run on another date will reproduce the same results. Source windows and
models can change, external APIs are mutable, model inference can vary by
hardware/software, and the social media URLs may expire.

## 2. Data extraction

### 2.1 Public Lane Crawford brand directory

`src/scrape_lc_brands.py` fetches
`https://www.lanecrawford.com.hk/brand/home-lifestyle/` using `requests`.
HTTP 401/403/429 or an empty parsed directory triggers a Playwright Chromium
rendering attempt. `--local-html` permits parsing a saved public page instead.

The parser keeps unique links that:

- resolve to the Lane Crawford host;
- are under `/brand/`;
- are not the Home & Lifestyle category itself; and
- end in `lifestyle` or `home-lifestyle`.

Whitespace and a trailing `NEW` badge are removed. The output
`data/raw/lc_master_brands.csv` has `brand_name`, `brand_url`, and a UTC
`scraped_at` timestamp. It is an immutable snapshot by default; replacing it
requires the explicit `--replace-snapshot` flag. The writer stages a temporary
file and uses exclusive creation unless replacement was requested.

### 2.2 Brand portfolio and Google Trends

`src/sample_and_fetch_trends.py` normalizes names to uppercase, removes a
trailing `NEW`, and applies the explicit query overrides `JULY` → `July
luggage`, `LAGOM` → `Lagom homeware`, and `POLAROID` → `Polaroid camera`.
The 30-brand portfolio is selected from the directory in sorted-name
preparation order with seed 42 used to shuffle non-compulsory candidates.
`JELLYCAT` and `STANLEY` are compulsory and are included even if their observed
nonzero-week ratio is below the 0.25 threshold. Other candidates need a
nonzero value in at least 25% of the 160 reporting weeks. Decisions and reasons
are appended to `data/raw/sampling_audit.csv`.

The reporting calendar is 160 Sunday dates from 2023-11-05 through 2026-11-22.
The Google Trends request uses timeframe `2023-11-01 2026-11-22`, global
geography (`geo=""`), and the Trendspyg HTTP engine. Trendspyg responses are
cached using a SHA-256 key derived from provider, ordered query list, timeframe,
and geography. Optional SerpApi fallback reads `SERPAPI_API_KEY` from the
environment or `.env`; it requests `engine=google_trends`,
`data_type=TIMESERIES`, and parses `interest_over_time.timeline_data` /
`extracted_value`.

Trendspyg retries ordinary failures up to five times with exponential
backoff and jitter; 429-like failures use a caller-configured bounded cooldown.
403/access-denied failures stop without retry or alternate-provider fallback.
Successful request groups are separated by a randomized 5–8 second delay.
The code removes `isPartial`, groups duplicate dates by the last observation,
reindexes to the complete 160-week Sunday calendar, coerces missing/non-numeric
values to zero, and clips negative values to zero. The raw series are stored in
`google_trends_3yr_raw.csv`; selection metadata is stored in
`brands_30.csv`.

#### Cross-brand anchor calibration

Google Trends keyword comparisons are request-relative, so
`request_matrix()` calibrates a common scale using overlap requests. It first compares non-Stanley brands to Stanley in groups of
four, ranks brands by observed peak ratio, chooses low and midpoint-volume
anchors, then compares the high/mid and mid/low anchor pairs. For each tier,
the conversion factor maps the anchor's peak to its bridge-derived relative
peak on a Stanley=100 basis. Each remaining brand is initially fetched in a
batch alongside its tier anchor and scaled by `100 / anchor_peak * tier_scale`.
If that batch loses active weeks present in the brand's individual series, the
collector retries pairwise against its own and alternate tier anchors, retaining
the comparison with the most active weeks. The anchored matrix is written to
`google_trends_3yr_anchored.csv` only after validating that observed activity
was not erased.

This is peak-based calibration, not a full statistical reconciliation of
multiple overlapping samples; pairwise retries reduce, but do not eliminate,
quantization and ambiguous-query risk. The raw and anchored series have
distinct meanings and should not be interchanged silently.

### 2.3 Instagram handle candidates and review

`src/map_brand_handles.py` joins the portfolio to the public Lane Crawford
brand pages and can inspect a page for a matching Instagram profile link. With
`--suggest-handles`, it can also use DuckDuckGo HTML results, Wikidata
properties P2003 (Instagram username) and P856 (official website), likely
brand-homepage links, and a small explicit assignment-hint dictionary.
Candidate matching checks normalized brand text against handle/evidence text
and excludes non-profile paths, retailer accounts, and common platform
accounts.

These are candidates, not verified identities. The output
`brand_handles_30.csv` records `brand_name`, `instagram_handle`,
`category_stratum`, and `verified_status`. The collector only processes rows
with `verified_status=manually_verified`; blank handles and all other statuses
are skipped. A person must verify the official Business/Creator account. The
current mapping has 30 names, 27 `manually_verified`, and 3
`needs_manual_review`; it contains no blank handles, but the latter three
remain ineligible for collection.

### 2.4 Public brand-owned Instagram post aggregates

`src/fetch_brand_social.py` requests Meta Graph API Business Discovery from
`https://graph.facebook.com/{graph_version}/{authorized_account_id}` with
bearer-token authentication. The default Graph version is `v27.0`; credentials
are read from `INSTAGRAM_ACCESS_TOKEN` or `META_ACCESS_TOKEN` and the
authorized account ID from `IG_BUSINESS_ACCOUNT_ID` or `IG_USER_ID`. The
target username is supplied in the `business_discovery.username(handle)` field
expression, not used as the authorized account ID.

The query requests account `username`, `followers_count`, `media_count`, and
`media.limit(100)` with post `id`, `caption`, `timestamp`, `media_type`,
`media_url`, `thumbnail_url`, `permalink`, `like_count`, `comments_count`, and
up to three carousel children. Pagination uses the Graph `after` cursor, stops
when no cursor remains or a page is entirely older than 2023-11-01, and errors
on a repeated cursor. It retries rate-limit/server errors and transient request
errors up to three attempts; application rate limits may wait an hour by
default. Public Business Discovery does not support all account types; an
ineligible Business account is recorded as skipped rather than populated with
synthetic data.

Posts are restricted to UTC timestamps from 2023-11-01 through
2026-11-22 23:59:59. Carousel records with no top-level media URL use the first
child with a media/thumbnail URL. Only HTTPS media URLs are retained. Captions
are HTML-unescaped, then common URLs, email addresses, `@mentions`, and
phone-number-like strings are stripped and whitespace is collapsed.

The retained post schema is exactly:

| Field | Meaning |
|---|---|
| `brand_name` | Normalized brand label used for the row |
| `timestamp` | UTC ISO timestamp |
| `caption` | Sanitized post caption |
| `like_count`, `comments_count` | Numeric public aggregate counts; missing remains null |
| `media_type` | Graph media type |
| `media_url` | HTTPS media/thumbnail URL, or empty string |
| `followers_count` | Collection-time public follower count |

Post IDs, target usernames, permalinks, comments/commenter data, and pagination
cursors are not kept in the cleaned post table or sanitized cache. Per-brand
cache JSON lives under `data/raw/ig_cache/`; the cleaned table is
`data/processed/brand_posts_clean.parquet`. Existing complete caches are reused
unless `--refresh` is supplied. `--from-manual-json` supports local fixtures or
previously exported payloads through the same parser.

The current cleaned table contains 2,034 posts across 17 brands. It does not
provide equivalent social coverage for all 30 selected brands.

## 3. Data processing and feature engineering

### 3.1 Weekly panel and joins

`src/extract_multimodal_features.py` uses the 160 dates and 30 brand columns
from `google_trends_3yr_raw.csv` to create a complete 4,800-row `(week,
brand_name)` MultiIndex panel. It validates exactly 160 unique, sorted weeks
and 30 unique normalized brand names.

Social post timestamps are parsed as UTC and assigned to the Sunday ending the
Pandas `W-SUN` period. Records are retained only if both brand and week occur
in the Trends calendar. Likes, comments, and followers are converted
numerically. The weekly aggregation is:

- `post_count`: number of valid posts in the week;
- `total_likes`, `total_comments`: sum of non-null counts (zero if there are no
  observed counts);
- `likes_observed_count`, `comments_observed_count`: number of non-null values,
  preserving evidence that a sum of zero may mean missing observations;
- `followers_count`: last non-null follower count in the group, or zero when
  absent, with `followers_observed` indicating whether it was observed;
- `is_active_week`: one when at least one valid post was assigned to the week.

The engagement rate is

```text
(total_likes + 2 * total_comments) / max(weekly_followers_count, 1)
```

when a follower count exists, and otherwise remains zero. The weight of 2 for
comments is a code-level heuristic, not a fitted coefficient. `engagement_velocity`
is the four-week percent change in engagement rate per brand (`pct_change(4)`);
infinite/undefined values are set to zero.

No-post brand-weeks are initialized to zeros in the feature panel, but are
distinguished by `is_active_week=0` and are not treated as observed social
evidence by the index builder. The current feature table has 324 active rows of
4,800 (6.75% of brand-weeks).

### 3.2 Caption features

Captions are embedded with SentenceTransformers model
`BAAI/bge-m3`, revision `refs/pr/130`, using normalized embeddings. The hype
score compares each caption embedding to four fixed intent phrases:

- “limited edition collaboration drop”
- “sold out restock alert”
- “viral collector item must have”
- “exclusive pop-up store launch”

It computes cosine similarity against the four phrase embeddings and averages
those similarities per caption, then averages caption scores per brand-week as
`nlp_hype_score`. It is a proxy for semantic resemblance to these phrases, not
a calibrated probability of virality or purchase intent.

For each brand-week, the caption embeddings are averaged into a centroid.
`nlp_semantic_drift` is the cosine distance between that week's centroid and
the mean centroid of available prior weeks among the preceding 12 calendar
weeks. If the current week or prior history is unavailable, the distance is
zero. This is a relative semantic-shift measure, not proof of a trend cause.

### 3.3 Image/video features

For public HTTPS media URLs, the feature extractor downloads/cache-checks image
content (maximum 15 MB, content type must be `image/*`, and PIL must validate
it). A URL ending in `.mp4` can be converted to a first frame at one second via
`ffmpeg`, with a 100 MB download cap. Expired, inaccessible, oversized, or
unreadable media is skipped. Image embeddings use
`google/siglip-base-patch16-224`; embeddings are L2-normalized and averaged by
brand-week.

`visual_novelty_score` is cosine distance between the current weekly image
centroid and the mean of available centroids in the previous 12 calendar
weeks. It is zero when the current visual centroid or prior history is
unavailable. The implementation is an image-content change proxy; it does not
classify product categories or assess creative quality.

### 3.4 Feature table schema

`weekly_multimodal_features.parquet` contains the following 13 columns:

`post_count`, `total_likes`, `total_comments`, `engagement_rate`,
`engagement_velocity`, `nlp_hype_score`, `nlp_semantic_drift`,
`visual_novelty_score`, `followers_count`, `followers_observed`,
`likes_observed_count`, `comments_observed_count`, and `is_active_week`.

Unfilled features are converted to zero after assembly; the activity and
observed-count flags are therefore essential for interpreting zero values.

## 4. Analysis and derived metrics

### 4.1 Aligned trend data

`src/build_momentum_index.py` melts the anchored 30-column Trends matrix into
one row per brand-week and joins it one-to-one with the feature panel on
`(week, brand_name)`. It validates 30 unique brands, 160 sorted weeks, no
duplicate feature keys, and no missing activity flag after join.

Derived search fields:

- `trend_change_4w = trend_interest[t] - trend_interest[t-4]`, with initial
  values filled with zero;
- `trend_velocity_2w = trend_interest[t+2] - trend_interest[t]`, with the last
  two values filled with zero.

### 4.2 Three momentum indices

The modeled features are `engagement_rate`, `engagement_velocity`,
`nlp_hype_score`, `nlp_semantic_drift`, and `visual_novelty_score`. The
baseline uses the first, second, third, and fifth (excludes semantic drift).
All learned transforms are fit only on active social weeks within the fit
window. The full run uses all history; backtest uses dates through the cutoff,
defaulting to the last week minus 52 weeks.

1. **`baseline_1_index`**: each baseline feature is standardized against
   training observed weeks; the z-scores are averaged equally, then min-max
   scaled to 0–100 using fit rows. Constant features contribute zero.
2. **`pca_index`**: the five model features are standardized from observed
   training rows (scaler outputs clipped to [-6, 6]); a one-component PCA is
   fit on that subset. Its sign is flipped if needed so fit-score correlation
   with `trend_interest` is positive. Scores are min-max mapped to 0–100 using
   fit rows.
3. **`deep_index`**: `DeepMomentumAE` encodes five inputs through
   32 → 8 → 1 dimensions and reconstructs 1 → 8 → 32 → 5. It is a denoising
   autoencoder trained with AdamW, MSE reconstruction loss plus 0.10 times a
   pairwise softplus ranking loss. Pairwise ordering targets are
   `trend_velocity_2w`; Gaussian noise (0.05), dropout (0.10), gradient clipping
   (1.0), batch size 256, default 60 epochs, and random seed 42 are used. The
   one-dimensional latent score is sign-aligned to the two-week Trends change
   on training rows and min-max mapped to 0–100. `neural_reconstruction_error`
   is the Euclidean norm between scaled input and reconstructed vector.

For backtest mode, only fit rows are used to learn scaling/model parameters,
then those transforms are applied across dates. However, the current
`trend_velocity_2w` target is built with a forward two-week difference before
the cutoff mask is applied; the final one or two fit-week targets can therefore
use Trends values after the cutoff. This is a potential leakage edge case and
should be fixed before treating historical backtest index values as strictly
cutoff-safe.

For social-unobserved weeks, `baseline_1_index`, `pca_index`, `deep_index`, and
reconstruction error are set to null. Trends remain available. This preserves
the distinction between no captured brand post and zero consumer interest.

### 4.3 Alerts and anomalies

The index builder's weekly alert is:

- **Green Alert** when `deep_index >= 70`, `trend_change_4w > 0`, and the week
  is active;
- **Red Alert** when `deep_index <= 30`, `trend_change_4w < 0`, and the week is
  active;
- **Neutral** otherwise when social evidence is active;
- **Insufficient evidence** when `is_active_week != 1`.

`top_driving_signal` is the largest standardized observed change among Search
interest, engagement velocity/rate, content hype/shift, and visual novelty.
It compares the latest four-week mean with the preceding four-week mean and
scales the change by the standard deviation of up to 52 earlier weeks. Social
signals require at least two observed weeks in each comparison window and 12
historical observations; changes below 0.25 historical standard deviations are
reported as `No material signal shift`. `top_driving_signal_change_z` records
the signed standardized change. This is descriptive signal attribution, not a
causal explanation or an explanation of the 12-week forecast.

Two anomaly-like outputs are produced. `cusum_shift` is a two-sided
standardized CUSUM with allowance 0.5 and threshold magnitude 4, calculated
over observed brand weeks against the fit-period mean/standard deviation.
`neural_anomaly` flags observed rows whose reconstruction error is at or above
the fit observed-row 95th percentile. These are review signals, not causal
findings.

### 4.4 Forecast models and evaluation

`src/forecast_and_backtest.py` evaluates a 52-week holdout. The cutoff is the
last Trends week minus 52 weeks. The pipeline loads weekly trend interest and
covariates `deep_index`, `nlp_hype_score`, and `visual_novelty_score`.
Persistence and SARIMAX use only the trend series; pooled LSTM and Chronos-2
also consume those covariates.

The benchmark implementations are:

- **Persistence**: repeat the last training Trends value for every horizon.
- **SARIMAX**: per-brand `(1,0,0)` when history is shorter than 16 weeks,
  otherwise `(1,1,1)`, with no seasonal order and a constant trend. A failed
  fit warns and uses persistence for that brand.
- **Pooled_LSTM**: an eight-week, four-input sequence model (scaled trend plus
  three covariates), shared across brands; 24 hidden units and SmoothL1 loss.
  Future covariates are held at their last observed values. Targets are scaled
  by each brand's training min/range; recursive normalized predictions are
  clipped to [-0.5, 1.5], then mapped back.
- **Chronos-2 multimodal**: optional `amazon/chronos-2`, via `chronos`'s
  `BaseChronosPipeline.predict_df`, median quantile. The context includes trend
  target plus the three covariates; future covariates are frozen at the final
  training values. If the package/model/inference is unavailable and
  `--require-chronos` was not specified, the function explicitly uses
  persistence and labels it `fallback:chronos-unavailable` or
  `fallback:chronos-error`. A fallback must not be described as a Chronos
  prediction.

The evaluator writes per-brand and aggregate metrics:

- `spearman_rho`: rank correlation of actual and predicted trend levels;
- `ndcg_at_10`: top-10 discounted cumulative gain, computed per week for the
  aggregate row;
- `mase`: holdout MAE divided by the training mean absolute one-step change;
  it remains undefined if that training scale is constant/zero;
- `mean_absolute_error` (MAE);
- velocity Spearman, velocity MAE, and direction accuracy. Velocity compares
  cumulative forecast/actual change from the last training value divided by
  lead weeks. Direction accuracy excludes actual zero movement.

The 12-week watchlist uses the latest full-index row and future predictions.
It calculates `forecast_change_12w = final_prediction - latest_trend_interest`,
`forecast_velocity_12w = change / horizon`, and recent social coverage as the
mean activity flag over the latest 12-week window. If forecast status begins
with `fallback:` or coverage is below 0.25, the alert is `Insufficient
evidence`; otherwise positive/negative forecast change yields Green/Red and
zero yields Neutral. Fallback forecasts deliberately make forecast value,
change, and velocity null. The watchlist carries forward the latest observed
signal shift separately from the forecast, so the two directions can differ.

## 5. Current outputs and findings

### 5.1 Current data snapshot

The currently stored panel has 30 brands × 160 weeks = 4,800 weekly rows.
`brand_posts_clean.parquet` has 12,100 rows across all 30 brands; the aligned
feature table marks 3,978/4,800 brand-weeks active (82.88%). All 30 roster
handles are marked verified. Active-week coverage does not guarantee every
signal is equally complete or representative.

The raw Trends and anchored Trends are separate CSVs; anchoring uses request
relative, peak-based scaling. The matrix-validation function prevents an
observed series from being silently reduced to all zero by future calibration
runs, but any pre-existing output should still be independently checked before
publication.

### 5.2 Saved backtest metrics

Aggregate `__ALL__` results currently in `outputs/backtest_metrics.csv`:

| Model | Spearman ρ | NDCG@10 | MASE | MAE | Velocity ρ | Velocity MAE | Direction accuracy | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Persistence | 0.977 | 1.000 | 4.116 | 2.501 | 0.000 | 0.157 | 0.000 | native |
| SARIMAX | 0.976 | 1.000 | 4.264 | 2.647 | 0.301 | 0.151 | 0.581 | native |
| Pooled_LSTM | 0.966 | 1.000 | 4.137 | 4.071 | 0.277 | 0.227 | 0.684 | native |
| Chronos2_Multimodal | 0.978 | 1.000 | 3.825 | 2.400 | 0.178 | 0.142 | 0.639 | `chronos-2` |

These are the current saved results. Chronos-2 ran successfully for this
refresh. Aggregate NDCG values are all 1.0 and should be audited for
relevance/scale and interpretation before being presented as strong
discrimination.

### 5.3 Current 12-week watchlist

The latest watchlist has 30 Chronos-2 forecasts. Its alerts are 15 Green, 13
Red, 1 Neutral, and 1 Insufficient evidence. The signal-shift field is
descriptive and separate from the forecast: for example, JELLYCAT has rising
Search interest (+1.71 historical standard deviations) while its 12-week
Chronos forecast change is -4.99. This illustrates why an observed signal
should not be presented as the cause or explanation of a model forecast.

Example trace from the saved data for JELLYCAT, week ending 2026-11-22:

| Stage | Value |
|---|---|
| Two extracted public posts that week | 2026-11-16 and 2026-11-18; media type VIDEO |
| Likes / comments | 14,262 + 14,700 = 28,962 likes; 227 + 262 = 489 comments |
| Collection-time followers | 3,526,664 |
| Weekly engagement rate | (28,962 + 2 × 489) / 3,526,664 = 0.0084896 |
| Engagement velocity | -0.7874787 (four-week percentage change) |
| Hype / semantic drift / visual novelty | 0.4193156 / 0.1932236 / 0.1310358 |
| Anchored Trends interest / scaled score | 22.7273 / 5.0 |
| Full-history DeepMomentumAE score | 53.4957 in the saved `momentum_index_full.parquet` |
| Current watchlist forecast status | `chronos-2`; 12-week forecast available |
| Current watchlist observed signal | Search interest (rising), +1.71 historical standard deviations |

The feature row and saved full-index row can vary from a fresh recomputation
because this repository ships generated snapshots and the full model is trained
on data/hardware-dependent numerical libraries. The walkthrough's sample uses
the stored output row.

## 6. Dashboard architecture and data flow

`dashboard/app.py` is a Streamlit application using pandas and Plotly
`graph_objects`. It resolves files relative to the project root and loads:

- `outputs/momentum_index_full.parquet`, falling back to
  `momentum_index_backtest.parquet`;
- `outputs/brand_watchlist.csv`, or a minimal latest-index fallback table if
  the watchlist is missing;
- `outputs/backtest_metrics.csv`, optional.

It shows a warning when a watchlist forecast status is a fallback. The tabs
are:

1. **Executive Watchlist**: KPI cards, alert distribution, top 12 score-sorted
   brand cards, complete table with forecast status/social coverage, and a
   largest-observed-signal label. It displays saved watchlist values; it does not
   calculate new forecasts in the browser.
2. **Brand Deep Dive**: brand selector, latest index/Trends/PCA/anomaly KPIs,
   three-year lines for DeepMomentumAE, normalized Trends, and equal-weight
   baseline, anomaly markers, 12-row signal history, and a latest signal mix.
3. **AI Benchmarking**: aggregate holdout metrics, an NDCG@10 horizontal bar
   chart, model selection, and per-brand error rows.

CSS is injected by the Streamlit app; Plotly handles interactive chart hover.
All inference and data preparation happen in scripts before the UI starts. The
dashboard does not show provenance timestamps or freshness, and the fallback
table path can omit forecast columns; those behaviors matter when interpreting
what is currently displayed.

## 7. Current limitations and risks

### Data and measurement

- The social panel covers 17/30 brands and 6.75% of brand-weeks. `is_active_week`
  measures posting/capture, not consumer attention; missing posts are not zero
  demand.
- Engagement uses collection-time follower count for historical post weeks;
  it is not the follower count at publication time. It also weights comments
  twice as much as likes without empirical calibration.
- Search terms can be ambiguous and language/geography are global and fixed.
  The selected query overrides are sparse and manually chosen.
- Google Trends anchoring is based on batch peak ratios and can inherit query
  noise/bridge errors. The matrix validator catches fully erased nonzero
  series, not all calibration distortion.
- Current `brand_posts_clean.parquet` retains expiring media URLs. The
  image-download step skips expired URLs, potentially making feature results
  depend on when extraction is rerun.
- Caption sanitization is pattern-based; it removes common contact indicators
  but is not a formal guarantee that all personal information is removed.

### Modeling and statistics

- The potential two-week forward-target leakage at the backtest cutoff must be
  addressed before claiming strict leakage safety for index fitting.
- A 0–100 min-max score is relative to the fit set and training extremes; score
  values from separate reruns or full/backtest modes are not directly
  comparable as absolute quantities.
- The autoencoder's small training set is bounded by the limited active social
  weeks, uses fixed heuristic ranking targets, and has no validation-based
  early stopping or documented model artifact/version.
- The forecast baseline has no confidence/interval output. The single holdout
  and small 30-brand universe make aggregate metric interpretation fragile.
- NDCG is calculated using raw Trends values as gains, which can overweight
  scale outliers. The currently saved all-1.0 aggregate NDCG deserves an audit.
- Chronos future covariates are held constant and may not be truly known or
  valid for future periods. The fallback is persistence, not a trained
  multimodal forecast.
- `top_driving_signal` is never estimated. Anomaly flags are not causal
  explanations. Correlated search/social activity does not establish that one
  drives the other.
- `trend_velocity_2w` labels at the end of the training window can see across
  the cutoff. CUSUM is computed on observed scores sequentially; confirm
  evaluation boundaries before using historical flags operationally.

### Engineering and UX

- `run_overnight.sh` does not run index building/backtesting/dashboard and
  exits after social-feature processing; users can mistake an incomplete run
  for an end-to-end refresh.
- Multiple source scripts rely on relative paths and assume execution from the
  project root. Snapshot freshness and cross-file consistency are not centrally
  validated.
- Transformers and media downloads can be slow, memory/GPU intensive, and
  dependent on external models, `ffmpeg`, network access, and expiring CDN
  URLs. Per-brand cache writes and pipeline stages are not one atomic release.
- The watchlist is sorted lexically by alert then score rather than a clearly
  user-selected business priority. When all rows are insufficient evidence,
  ranking score values can still be displayed and can be mistaken for
  actionable leaders.
- Dashboard KPI language can still imply stronger business evidence than the
  external signals support; observed signal changes are explicitly descriptive
  and not causal or forecast attribution.
- No dashboard controls for date range, data freshness, source coverage policy,
  calibration status, or uncertainty.

## 8. Prioritized improvement suggestions

### P0 — trustworthy evaluation and reporting

1. Make backtest index targets cutoff-safe: set the final two training labels
   unavailable or recompute target features within each training fold so no
   forward Trends observations cross the cutoff. Add a regression test that
   mutates post-cutoff values and proves training features/indices are
   unchanged.
2. Put forecast status and social coverage in the most prominent watchlist
   area. Hide/label score-based “leader” language when no rows are evidence
   eligible; distinguish a fallback persistence projection from a model
   forecast in all exports and charts.
3. Audit the NDCG implementation and current all-1.0 scores. Specify a
   consistent gain transform appropriate for Google Trends, test a small
   hand-computable example, and report ranking performance alongside
   per-week/per-brand spread and uncertainty.
4. Do not rank all 30 as comparable social-momentum estimates until coverage
   improves or the dashboard explicitly scopes score comparisons to observed
   weeks and indicates missingness.

### P1 — data quality, provenance, reproducibility

5. Add a single pipeline orchestrator with explicit stages, inputs/outputs,
   failure propagation, and a run manifest containing source windows, query
   roster, cache/source status, code/model revisions, fit cutoff, model
   status, and output timestamps. Fail the dashboard on mixed-run artifacts.
6. Validate portfolio alignment, active-week coverage by brand, missing count
   fields, stale media URLs, anchor calibration ratios, and all-zero series at
   publication time. Keep raw/anchored data and transformations auditable.
7. Version/capture feature and index model parameters, random seeds, package
   versions, and model artifact hashes. Use deterministic data ordering and
   compare reruns within declared tolerances.
8. Replace fixed historical follower denominator with timestamped follower
   snapshots if legally and operationally available; otherwise label the
   engagement rate as collection-time-normalized.

### P2 — modeling and performance

9. Collect consistent social data across the selected portfolio and a longer
   observation horizon before expanding model complexity. Consider modeling
   posting coverage separately from engagement conditional on a post.
10. Benchmark simple baselines with rolling-origin evaluation across multiple
    cutoffs. Add prediction intervals, calibration/error slices, and
    significance/uncertainty summaries rather than relying on one holdout.
11. Replace heuristic comment weighting and fixed text intent anchors with
    documented domain validation; test sensitivity to each feature and score
    stability. Keep association distinct from attribution.
12. Cache embeddings and extracted media features by content hash, batch model
    inference, expose download/model failures as per-row quality flags, and
    persist model outputs so small code changes do not force full reprocessing.

### P3 — dashboard usability

13. Add a freshness/run-status banner, coverage-aware sorting/filtering,
    confidence/eligibility explanations, and branded-level definitions for
    each index.
14. Keep the largest observed signal shift distinct from causal and forecast
    attribution; validate any stronger attribution model before presenting it
    as an explanation.
15. Provide source/drill-through provenance, downloadable filtered tables, and
    a clear distinction between observed Trends, observed brand posting, model
    score, and future forecast.

## 9. Reproducible commands

Run commands from the repository root. The environment needs the dependencies
in `requirements.txt`. Use Python 3.10 or newer for Chronos-2; the
`chronos-forecasting>=2.0` dependency does not install on Python 3.9.
Multimodal extraction additionally needs model access and, for video first
frames, `ffmpeg`.

```bash
python3 src/scrape_lc_brands.py
python3 src/sample_and_fetch_trends.py
python3 src/map_brand_handles.py --suggest-handles
# Review handles manually and set verified_status=manually_verified.
python3 src/fetch_brand_social.py
python3 src/extract_multimodal_features.py
python3 src/build_momentum_index.py --mode backtest
python3 src/build_momentum_index.py --mode full
python3 src/forecast_and_backtest.py
streamlit run dashboard/app.py
```

The repository's focused reliability tests are in
`tests/test_momentum_reliability.py`. The root `run_overnight.sh` is a partial
collector/feature runner, not a substitute for the final three commands.

## 10. Privacy and data governance

The project describes a brand-level public-data scope. It explicitly prohibits
personal-data collection, private/login-walled sources, comments and commenter
data, and browser-session scraping for Instagram collection. Credentials are
local environment inputs. Caption redaction and field minimization are
implemented in the collector. Review `DATA_GOVERNANCE.md` and `ig_extraction.md`
before any collection or sharing; follow applicable platform terms and
organizational policy. The generated media URLs and cached outputs should be
reviewed before redistribution.
