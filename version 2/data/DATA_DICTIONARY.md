# Data Dictionary — `merged_brand_week.csv`

One row per **brand-week** on the Google Trends Sunday calendar
(2023-11-05 → 2026-11-22; 30 brands × 160 weeks = 4,800 rows).

| Column | Type | Definition | Missing-value rule |
|---|---|---|---|
| `brand_name` | string | Canonical Lane Crawford Home & Lifestyle brand name (30 brands). | Never missing. |
| `week_start` | date | Sunday start of the Google Trends week. | Never missing. |
| `search_interest` | float | Google Trends weekly search interest, each brand self-normalised to its own maximum of 100. **Not comparable in level across brands.** | Never missing in the source matrix. |
| `ig_handle` | string | Public brand-owned Instagram handle used for the aggregate snapshot. | Never missing for the 30 brands. |
| `weekly_post_count` | float | Count of public posts dated inside the week, from the cached public extract. | `NaN` for brands/weeks with no public post records and for the partial final week. `0` only for confirmed zero-post weeks in a complete history (STANLEY, 2 weeks). |
| `weekly_visible_likes` | float | Sum of visible public like counts on posts in the week. | `NaN` when likes are hidden/unknown or no records exist. `0` only for confirmed zero-post weeks in a complete history. |
| `weekly_shares_note` | string | Always `not_publicly_available`; Instagram does not expose weekly share counts publicly. | Never missing as a note; the underlying count is unavailable. |
| `is_partial_week` | bool | `True` for the final Trends week (2026-11-22) for every brand. | Never missing. |
| `data_source` | string | Provenance of the weekly IG row (`cached_public_business_discovery` for observed rows). | `NaN` when there is no weekly IG row. |
| `coverage_note` | string | Human-readable coverage explanation from the IG build. | `NaN` when there is no weekly IG row. |
| `followers_count` | float | Current public profile follower count, rounded as displayed (e.g. 3.5M). **Snapshot context only; not a 160-week time series.** | Never missing for the 30 brands. |
| `total_posts_count` | float | Current public profile total-post count, as displayed. **Snapshot context only.** | Never missing for the 30 brands. |
| `likes_visibility` | string | `visible`, `hidden`, or `unknown`, from the public post sample. | Never missing. |
| `collection_status` | string | Snapshot collection status (`ok` for all 30 brands). | Never missing. |
| `ig_snapshot_captured_at_utc` | datetime | UTC timestamp of the single public profile snapshot. | Never missing. |
| `ig_snapshot_notes` | string | Provenance / verification note for the snapshot (handle source, display strings, login-wall status, shares note). | Never missing. |
| `weekly_history_status` | string | `complete_3y`, `capped_recent`, or `none`. | Never missing. |
| `posts_nonnull` | float | Audit count of weeks with a post count (0 for `none` brands). | 0 here is an **audit count**, not an imputed weekly value. |
| `likes_nonnull` | float | Audit count of weeks with a visible-like total. | 0 here is an **audit count**, not an imputed weekly value. |
| `post_sum` | float | Audit sum of posts in the window (0 for `none` brands). | 0 here is an **audit count**, not an imputed weekly value. |
| `has_weekly_post_history` | bool | `True` if this brand-week has an observed weekly post count. | Derived from `weekly_post_count`. |
| `has_weekly_like_history` | bool | `True` if this brand-week has an observed visible-like total. | Derived from `weekly_visible_likes`. |
| `shares_publicly_available` | bool | Always `False`; share counts are not publicly available. | Never missing. |
| `ig_coverage_class` | string | Copy of `weekly_history_status` for filtering. | Never missing. |
| `snapshot_scale_context_only` | bool | Always `True`: the snapshot is attached as scale context, not injected into the 160-week series. | Never missing. |
| `ig_ablation_eligible` | bool | `True` only for `complete_3y` brands (JELLYCAT, STANLEY). | Never missing. |

## Important interpretation notes

1. **The snapshot is not a time series.** `followers_count` and `total_posts_count`
   are one current observation per brand. They are attached to every brand-week
   only so a dashboard can show scale context; they must not be treated as weekly
   features or as historical growth.
2. **The 27 brands without weekly post history are `NaN`, not `0`.** Their profile
   snapshots succeeded; Instagram simply does not expose a historical post grid
   to a logged-out viewer. A missing weekly record is not evidence of zero demand
   or zero posting.
3. **`weekly_shares_note` is `not_publicly_available` for every row.** No share
   counts were fabricated or imputed.
4. **The final week is partial.** All 30 rows at 2026-11-22 are flagged
   `is_partial_week=True`; weekly post and like values are `NaN` there.
5. **Google Trends levels are self-normalised.** Use within-brand dynamics or
   cross-sectional ranks, never raw level comparisons across brands.
