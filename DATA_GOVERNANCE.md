# Data Governance

This project collects only publicly accessible, brand-level aggregate information
for the Lane Crawford Home & Lifestyle Brand Momentum Index.

- **Scope:** The Lane Crawford public Home & Lifestyle brand directory and public,
  weekly Google Trends interest values for brand/category search terms.
- **Current snapshot limits:** The saved 30-brand Trends panel is global, not
  Hong Kong-specific. The local Instagram cache has 31 files and 8,585 records;
  17 of those brand names match the current roster. The cleaned post file is a
  derived artifact and must be rebuilt from cache whenever the roster or cache
  changes: an earlier stale build held only 1,264 current-roster records across
  three brands plus 770 records from a previous roster. After rebuilding, it
  holds 6,400 records for 17 roster brands (1,933 of 4,800 weekly brand rows,
  or 40.27% active brand-weeks). The remaining 13 roster brands have
  no usable cache. Social signals measure brand publishing activity, not
  consumer-side conversation. The current 12-week Chronos output is an
  explicitly marked persistence fallback, not a validated forecast.
- **No personal data:** The collectors do not request, store, or analyze personal
  profiles, account data, comments, or other personally identifiable information
  (PII). Do not add login-walled sources or user-level datasets.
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
- **Backtest leakage control:** The Step 3 backtest cutoff is 52 weeks before the
  final Trends week. Backtest feature scalers and the forecasting model are fit
  only on samples whose target window ends on or before that cutoff. Held-out
  predictions are generated recursively from that single cutoff; this is not a
  repeated rolling-origin evaluation. The current comparison includes
  persistence, SARIMAX, and a pooled LSTM. Chronos-2 is unavailable and its
  output explicitly falls back to persistence. Full-history index scaling is a
  separate descriptive run and is not used for historical backtest metrics.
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
- **Shareable Instagram metrics export:**
  `data/processed/instagram_brand_post_metrics.csv` contains available
  brand-owned post timestamps, engagement counts, media type, follower-count
  snapshot, and cache collection time for records whose brand names match the
  current roster. It deliberately excludes captions, media URLs, account and
  post identifiers, and images. Raw per-account JSON caches and downloaded
  images stay local and are excluded from Git; follower counts are collection-
  time snapshots, not historical counts for the post date.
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

The Instagram guidance for a possible later project step is strictly limited to
public Business Discovery aggregates via the Meta Graph API. This repository's
Step 1 scripts do not collect Instagram data.
