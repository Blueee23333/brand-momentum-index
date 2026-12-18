# Data Governance

This project collects only publicly accessible, brand-level aggregate information
for the Lane Crawford Home & Lifestyle Brand Momentum Index.

- **Scope:** The Lane Crawford public Home & Lifestyle brand directory and public,
  weekly Google Trends interest values for brand/category search terms.
- **Current snapshot limits:** The saved 30-brand Trends panel is global, not
  Hong Kong-specific, and ends 2026-11-22. The official-account cache contains
  12,100 posts across all 30 roster brands. The aligned weekly feature panel
  contains 4,800 rows, of which 3,978 are active brand-weeks (82.88%). Mean
  latest-12-week official-Instagram activity coverage is 88.9% (median 100%);
  CORSI DESIGN is 0% and KRUG is 41.7%. CORSI's last cached post is
  2026-08-27, so its current-window silence must not be interpreted as no
  consumer interest.
- **Forecast status:** Chronos-2 generates a 12-week forecast for all 30 brands.
  Repeated rolling-origin evaluation covers 8 overlapping origins at 4/8/12
  weeks. Chronos-2 velocity MAE is 1.067/0.767/0.598, direction accuracy is
  57.1%/60.2%/61.4%, and velocity NDCG@10 is 0.172/0.192/0.237. Persistence
  has slightly lower 4-week velocity MAE; Chronos-2 is slightly better at 8
  and 12 weeks. These are modest, horizon-dependent results, not commercial
  validation; overlapping origins are not independent. Observed signal shifts
  remain descriptive, not causal or forecast attribution.
- **UGC status:** The gated collector and pilot query list are in
  `src/fetch_public_ugc.py` and `data/config/public_ugc_queries_pilot.csv`; the
  latest access result is in `outputs/public_ugc_status.json`. After adding
  Instagram Public Content Access to the app for testing, one CORSI hashtag
  query returned one sampled post (5 likes, 1 comment) as a brand-week
  aggregate. Its week ending 2026-11-29 is partial as of the collection date,
  2026-11-27. This verifies test-mode access only; production use still needs
  App Review approval. The sample is not included in the score or forecasts.
  Threads keyword search remains blocked because no authorized Threads token
  is configured. Do not interpret limited or blocked samples as zero public
  conversation.
- **No user-level data:** Do not request or persist profile details, usernames,
  post identifiers, raw comments, or other personal data for UGC. The public
  UGC collector discards post IDs and text after in-memory aggregation and
  writes only sampled brand-week counts and observed reaction totals.
- **Instagram source and access:** Use only Meta Graph API Business Discovery for
  public Business or Creator brand accounts, from an authorized account and with
  the required app permissions. Follow `ig_extraction.md` for credential handling,
  API versioning, pagination, rate limits, and error handling. Never use browser
  login sessions or scrape profile pages.
- **Instagram data minimization:** Do not request comments or commenter data.
  Drop Graph post IDs, usernames, permalinks, and pagination cursors as soon as
  each response is parsed. Captions are stripped of mentions, links, and common
  contact identifiers before caching or storing; review outputs before sharing.
  The local per-brand API cache contains only this reduced brand-owned post data.
- **Handle review:** Public search and prior project rosters may populate
  `suggested_review` candidates only. A person must verify the official account
  and set `verified_status` to `manually_verified` before collection; suggestions
  are never treated as approval. The collector also accepts `verified` as an
  equivalent explicit approval label for manually curated handle tables.
- **Backtest leakage control:** The original holdout cutoff is 52 weeks before the
  final Trends week. Backtest feature scalers and the forecasting model are fit
  only on samples whose target window ends on or before that cutoff. Held-out
  predictions are generated recursively from that single cutoff. It is not a
  repeated rolling-origin evaluation; use the separate rolling-origin output
  for horizon-specific repeated comparisons. Full-history index scaling is a
  descriptive run and is not used for historical backtest metrics.
- **Signal availability:** An absent brand-owned social post week is not evidence
  of zero consumer interest. Index transforms are fit only on observed social
  weeks; social-derived scores and alerts are marked unavailable for weeks with
  no observed posts. Forecast outputs retain fallback status and must not be
  described as predictive lift. The watchlist reports recent social coverage and
  reports the largest standardized observed 4-week signal shift separately
  from the forecast. This descriptive comparison is not causal attribution.
- **Search anchor validation:** When a batched comparison loses active weeks
  that were present in a brand's individual Trends series, the collector retries
  the brand pairwise against its own and alternate tier anchors and retains the
  comparison with the most active weeks. If observed activity still becomes
  all-zero, generation stops rather than silently treating it as no search
  interest. The 2026-11-22 refresh has nonzero anchored series for all 30 brands;
  two retain fewer active weeks than their individual series, so calibration
  remains an approximation and ambiguous queries still need review.
- **Derived-artifact rebuild:** `brand_posts_clean.parquet` and the weekly
  feature panel are derived from the per-brand caches and the frozen roster.
  Rebuild them with `python src/fetch_brand_social.py --rebuild-from-cache`
  (no API calls) and then `python src/extract_multimodal_features.py --offline-cache`
  (or `python src/extract_multimodal_features.py --cache-images-only` first if
  new media URLs need caching) after any roster or cache change. Never treat a
  stale derived file as the current collection: it can silently retain brands
  from an older roster and omit brands collected later.
- **Scoped refresh safety:**
  A brand-scoped social refresh uses `--brand "CORSI DESIGN" --refresh`; it
  refreshes only that cache and then rebuilds the clean panel from all current
  roster caches, preserving other brands. Cache and parquet replacements are
  atomic. The current token must be valid; failed requests do not replace the
  previous cache.
- **Shareable Instagram metrics export:**
  `data/processed/instagram_brand_post_metrics.csv` contains available
  brand-owned post timestamps, engagement counts, media type, follower-count
  snapshot, and cache collection time for records whose brand names match the
  current roster. It deliberately excludes captions, media URLs, account and
  post identifiers, and images. Follower counts are collection-time snapshots,
  not historical counts for the post date.
- **Repository cache handling:** The repository currently tracks 41 per-brand
  Instagram cache JSON files and downloaded image-cache files. Do not assume
  these existing files are excluded by `.gitignore`; review them before sharing
  or committing updates. `.gitignore` now prevents additional Instagram cache
  files and the local UGC access-status file from being added, but does not
  untrack existing files. The public-UGC collector does not persist post-level
  text, IDs, usernames, or media URLs.
- **Public UGC access and limits:** Instagram hashtag search requires
  Instagram Public Content Access App Review and `instagram_basic`, and is
  limited to 30 unique hashtags per Business/Creator account in a rolling
  seven-day period. The collector checks `recently_searched_hashtags` before
  querying and fails closed if it cannot verify the quota. Threads public
  keyword search requires `threads_basic` and approved
  `threads_keyword_search`; without that approval it can return only the
  authenticated user's own posts. Threads permits at most 2,200 queries per
  user in a rolling 24-hour period. The collector does not request usernames,
  text is used only in memory for keyword relevance filtering, and no public
  third-party reaction counts are assumed for Threads.
- **Access and rate limits:** Use normal public pages and documented/public
  interfaces only. Trends requests are cached, separated by a randomized
  5–8-second delay, and retried with exponential backoff. The overnight runner
  may wait a caller-configured bounded cooldown after HTTP 429; HTTP 403/access
  denial fails fast without retry or alternate-provider fallback. Respect site/API
  terms, robots guidance, and published limits; do not bypass access controls.
- **Auditability:** Keep the brand selection audit in
  `data/raw/sampling_audit.csv`, response caches in `data/raw/trends_cache/`,
  source snapshots in `data/raw/`, and generated aggregates in
  `data/processed/`. Record timestamps, outcomes, and rejection reasons. Avoid
  putting credentials in source code or committed data; optional SerpApi access
  reads `SERPAPI_API_KEY` from the environment or a local `.env` file.
- **Retention and handling:** Review collected outputs before sharing or
  committing them. This project does not claim that collection is endorsed by
  Lane Crawford, Google, or Meta; users are responsible for confirming applicable
  terms and organizational policy before running it.
- **Governed Instagram aggregate panel & strict `NaN` policy (`src/bmi/`):**
  The unified pipeline explicitly separates the single collection-time profile
  snapshot (`data/processed/ig_account_snapshot.csv` — current follower and
  media counts used strictly as display scale context, never injected into historical
  time-series features) from the 160-week post/like panel
  (`data/processed/ig_weekly_summary.csv` and `merged_brand_week.csv`). Missing
  weekly values are preserved strictly as `NaN` and never coerced to `0`:
  - `complete_3y` (21 brands): complete 3-year post history with `>=60%` visible
    like counts; confirmed zero-post weeks are `0`, final partial week (`2026-11-22`)
    is `NaN`.
  - `complete_3y_posts_only` (6 brands): complete 3-year post history where like
    counts are hidden on most posts; weekly post counts are observed while hidden
    like totals remain `NaN` (and the Two-Stage PCA traction index falls back to
    comments-only engagement so hidden-like posts do not distort brand series).
  - `capped_recent` (3 brands — `HAVILAND`, `HOUSE OF CAPRICORN`, `MEPRA`): cached
    post history begins in late 2024 or early 2025; all pre-window weeks remain
    `NaN` and are excluded from 80/20 post+like forecasting ablations.
  - Weekly share counts are not publicly available on Instagram and are flagged
    `shares_publicly_available=False` across all 4,800 brand-week rows. Automated
    assertions are recorded in `data/processed/data_quality_report.json`.

The official-account collector uses public Business Discovery through Meta
Graph API. The separate public-UGC collector uses only documented Instagram
hashtag search and Threads keyword-search APIs under their required permissions;
it never scrapes browser pages or bypasses account access and App Review.
