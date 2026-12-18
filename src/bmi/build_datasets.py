"""Build the governed version 2 datasets.

Inputs (read-only copies in ``version 2/data/raw``):
  * google_trends_3yr_raw.csv     30 brands x 160 weekly Google Trends values
  * ig_weekly_summary.csv         30 brands x 160 weeks, aggregate post/like counts
  * ig_account_snapshot.csv       one current public profile snapshot per brand
  * ig_extraction_audit.csv       per-brand extraction / coverage audit

Outputs (inside ``version 2/data/processed``):
  * merged_brand_week.csv         4,800-row brand-week panel
  * ig_coverage_by_brand.csv      one coverage row per brand
  * data_quality_report.json      machine-readable governance checks

The join is strictly left-sided on the Google Trends calendar. Missing Instagram
history is preserved as NaN. No missing value is converted to zero and the single
profile snapshot is never expanded into a 160-week feature.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.bmi import config, derive_ig_aggregates


def _read_csv(path: Path, **kwargs) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Missing required input: {path}")
    return pd.read_csv(path, **kwargs)


def build_merged_panel() -> pd.DataFrame:
    trends = _read_csv(config.RAW_TRENDS_PATH)
    trends["week"] = pd.to_datetime(trends["week"], errors="raise")
    if "week" not in trends.columns:
        raise ValueError("Trends file must contain a 'week' column.")

    # Wide -> long, keeping the original 0-100 within-brand index untouched.
    panel = trends.melt(id_vars="week", var_name="brand_name", value_name="search_interest")
    panel["brand_name"] = panel["brand_name"].astype(str).str.strip().str.upper()
    panel["week_start"] = panel["week"].dt.normalize()
    panel = panel.drop(columns="week")

    weekly = _read_csv(config.IG_WEEKLY_PATH, parse_dates=["week_start"])
    weekly["brand_name"] = weekly["brand_name"].astype(str).str.strip().str.upper()
    weekly["week_start"] = pd.to_datetime(weekly["week_start"]).dt.normalize()
    weekly = weekly.rename(columns={"ig_handle": "ig_handle_weekly"})

    snap = _read_csv(config.IG_SNAPSHOT_PATH)
    snap["brand_name"] = snap["brand_name"].astype(str).str.strip().str.upper()
    snap = snap.rename(
        columns={
            "ig_handle": "ig_handle_snapshot",
            "captured_at_utc": "ig_snapshot_captured_at_utc",
            "notes": "ig_snapshot_notes",
        }
    )

    audit = _read_csv(config.IG_AUDIT_PATH)
    audit["brand_name"] = audit["brand_name"].astype(str).str.strip().str.upper()
    audit_cols = [
        "brand_name",
        "weekly_history_status",
        "posts_nonnull",
        "likes_nonnull",
        "post_sum",
    ]
    audit = audit[[c for c in audit_cols if c in audit.columns]].copy()

    merged = panel.merge(weekly, on=["brand_name", "week_start"], how="left", validate="one_to_one")
    merged = merged.merge(snap, on="brand_name", how="left", validate="many_to_one")
    merged = merged.merge(audit, on="brand_name", how="left", validate="many_to_one")

    # ---- Governance / coverage flags (never impute) ----
    merged["ig_handle"] = merged["ig_handle_weekly"].fillna(merged["ig_handle_snapshot"])
    merged["has_weekly_post_history"] = merged["weekly_post_count"].notna()
    merged["has_weekly_like_history"] = merged["weekly_visible_likes"].notna()
    merged["shares_publicly_available"] = False
    merged["is_partial_week"] = merged["is_partial_week"].fillna(False).astype(bool)
    merged["ig_coverage_class"] = merged["weekly_history_status"].fillna("none")
    merged["snapshot_scale_context_only"] = True

    # A brand is eligible for the weekly IG subset only when it has a complete
    # 3-year public post history. Capped samples remain visible but are not used
    # in the 80/20 ablation.
    merged["ig_ablation_eligible"] = merged["ig_coverage_class"].eq("complete_3y")

    # Drop helper columns that duplicate the chosen canonical names.
    merged = merged.drop(columns=["ig_handle_weekly", "ig_handle_snapshot"])

    # Canonical column order.
    first = ["brand_name", "week_start", "search_interest"]
    rest = [c for c in merged.columns if c not in first]
    merged = merged[first + rest].sort_values(["brand_name", "week_start"]).reset_index(drop=True)
    return merged


def build_coverage(panel: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict] = []
    for brand, g in panel.groupby("brand_name", sort=True):
        g = g.sort_values("week_start")
        first = g.iloc[0]
        post_rows = g[g["weekly_post_count"].notna()]
        like_rows = g[g["weekly_visible_likes"].notna()]
        rows.append(
            {
                "brand_name": brand,
                "ig_handle": first["ig_handle"],
                "followers_count": first["followers_count"],
                "total_posts_count": first["total_posts_count"],
                "likes_visibility": first["likes_visibility"],
                "collection_status": first["collection_status"],
                "weekly_history_status": first["weekly_history_status"],
                "ig_coverage_class": first["ig_coverage_class"],
                "ig_ablation_eligible": bool(first["ig_ablation_eligible"]),
                "weeks_total": int(len(g)),
                "weeks_with_post_count": int(post_rows.shape[0]),
                "weeks_with_visible_likes": int(like_rows.shape[0]),
                "first_week_with_post": post_rows["week_start"].min() if not post_rows.empty else pd.NaT,
                "last_week_with_post": post_rows["week_start"].max() if not post_rows.empty else pd.NaT,
                "posts_in_window": float(post_rows["weekly_post_count"].sum()) if not post_rows.empty else np.nan,
                "likes_in_window": float(like_rows["weekly_visible_likes"].sum()) if not like_rows.empty else np.nan,
                "shares_publicly_available": False,
                "notes": first["ig_snapshot_notes"],
            }
        )
    return pd.DataFrame(rows).sort_values(["ig_coverage_class", "brand_name"]).reset_index(drop=True)


def quality_checks(panel: pd.DataFrame) -> dict:
    n_brands = int(panel["brand_name"].nunique())
    n_weeks = int(panel["week_start"].nunique())
    complete = sorted(panel.loc[panel["ig_coverage_class"].eq("complete_3y"), "brand_name"].unique())
    posts_only = sorted(panel.loc[panel["ig_coverage_class"].eq("complete_3y_posts_only"), "brand_name"].unique())
    capped = sorted(panel.loc[panel["ig_coverage_class"].eq("capped_recent"), "brand_name"].unique())
    none = sorted(panel.loc[panel["ig_coverage_class"].eq("none"), "brand_name"].unique())

    # Strict checks: any no-history brands must be NaN on every weekly field.
    none_rows = panel[panel["ig_coverage_class"].eq("none")]
    none_post_nan = bool(none_rows["weekly_post_count"].isna().all()) if len(none_rows) else True
    none_like_nan = bool(none_rows["weekly_visible_likes"].isna().all()) if len(none_rows) else True
    none_zero_post = int((none_rows["weekly_post_count"] == 0).sum())

    complete_rows = panel[panel["ig_coverage_class"].isin(["complete_3y", "complete_3y_posts_only"])]
    complete_partial = complete_rows[complete_rows["is_partial_week"]]
    complete_nonpartial = complete_rows[~complete_rows["is_partial_week"]]
    complete_post_complete = bool(complete_nonpartial["weekly_post_count"].notna().all())

    return {
        "n_rows": int(len(panel)),
        "n_brands": n_brands,
        "n_weeks": n_weeks,
        "week_min": str(panel["week_start"].min().date()),
        "week_max": str(panel["week_start"].max().date()),
        "brands_complete_3y": complete,
        "brands_complete_3y_posts_only": posts_only,
        "brands_capped_recent": capped,
        "brands_no_weekly_history": none,
        "n_complete_3y": len(complete),
        "n_complete_3y_posts_only": len(posts_only),
        "n_capped_recent": len(capped),
        "n_no_weekly_history": len(none),
        "no_history_brands_all_post_nan": none_post_nan,
        "no_history_brands_all_like_nan": none_like_nan,
        "no_history_brands_zero_post_rows": none_zero_post,
        "complete_brands_nonpartial_post_complete": complete_post_complete,
        "complete_brands_partial_rows": int(complete_partial.shape[0]),
        "partial_week_rows": int(panel["is_partial_week"].sum()),
        "partial_week": str(panel.loc[panel["is_partial_week"], "week_start"].max().date()),
        "shares_publicly_available_rows": int(panel["shares_publicly_available"].sum()),
        "zero_like_rows": int((panel["weekly_visible_likes"] == 0).sum()),
        "zero_post_rows": int((panel["weekly_post_count"] == 0).sum()),
        "trends_nan_rows": int(panel["search_interest"].isna().sum()),
        "ig_weekly_nan_rows": int(panel["weekly_post_count"].isna().sum()),
        "snapshot_injected_into_time_series": False,
        "policy": "NaN preserved; no missing value converted to 0; shares not publicly available.",
    }


def write_dictionary(path: Path) -> None:
    text = """# Data Dictionary — `merged_brand_week.csv`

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
"""
    path.write_text(text, encoding="utf-8")


def write_governance(path: Path) -> None:
    text = """# Governance and Provenance Note — Version 2

## Scope and lawful basis

Version 2 covers **30 existing Lane Crawford Home & Lifestyle brands**, including
the two compulsory brands **JELLYCAT** and **STANLEY**. No net-new brands were
discovered. The project uses only:

- public, brand-level **Google Trends** weekly search-interest values;
- public, brand-level **Instagram aggregate** profile metadata (followers, total
  posts, likes visibility) and weekly aggregate post/like counts where a public
  cached extract exists; and
- public brand-account handles.

No personal data, usernames, comments, commenter identities, captions, media
files, post URLs, or login-walled content are stored. No cookies, tokens, or
browser sessions are stored. The Instagram snapshot was collected from public
brand-owned pages; the login prompt was not bypassed.

## What version 2 adds to the Trends-only pipeline

1. A governed **merged brand-week panel** that aligns the 160-week Google Trends
   calendar with `ig_weekly_summary.csv` on `(brand_name, week_start)` and attaches
   the `ig_account_snapshot.csv` profile metadata.
2. A **two-brand weekly subset ablation** (JELLYCAT and STANLEY) comparing
   Google Trends only against Google Trends + weekly IG post/like features under
   the same chronological 80/20 split.
3. A separate, clearly labelled note for **FRITZ HANSEN**'s capped 6-week recent
   sample (24 posts, all likes hidden). It is not modelled and not imputed into
   the other 27 brands.

## Missing-data policy (strict)

- **No missing value is replaced with `0`.**
- `weekly_post_count` and `weekly_visible_likes` are `NaN` for the 27 brands with
  no public post records, for hidden/unknown likes, and for the partial final
  week.
- `0` appears only for **confirmed zero-post weeks** in a complete history
  (STANLEY: 2026-01-25 and 2026-02-22, with zero visible likes).
- `weekly_shares_note` is `not_publicly_available` for all 4,800 rows.
- The single account snapshot is **scale context only**. It is never expanded
  into a 160-week feature or used as a historical growth rate.
- The 27 brands without weekly history remain in the 30-brand Google Trends
  model and ranking. They are excluded from the IG ablation, not zero-filled.

## Provenance chain

| Artifact | Source | Treatment |
|---|---|---|
| `data/raw/google_trends_3yr_raw.csv` | Public Google Trends weekly export, global geography, 160 weeks. | Copied read-only from the validated project input. Self-normalised 0–100 per brand. |
| `data/raw/brands_30.csv` | 30-brand Lane Crawford Home & Lifestyle scope (JELLYCAT, STANLEY + 28 sampled). | Copied read-only. |
| `data/raw/ig_account_snapshot.csv` | Public brand-owned Instagram profile snapshot, captured 2026-12-05. | Copied read-only. Rounded public counts; no PII. |
| `data/raw/ig_weekly_summary.csv` | 30 × 160 weekly aggregate post/like table built from the cached public extract. | Copied read-only. NaN preserved. |
| `data/raw/ig_extraction_audit.csv` | Per-brand extraction and coverage audit. | Copied read-only. Used for `weekly_history_status`. |
| `data/raw/sampling_audit.csv` | Portfolio sampling audit for the 30-brand scope. | Copied read-only. Provenance only. |

The version 2 pipeline writes **only** inside `version 2/`. All source files
outside `version 2/` are treated as read-only inputs.

## Coverage summary

| Class | Brands | Weekly post rows | Weekly like rows | Use in version 2 |
|---|---:|---:|---:|---|
| Complete 3-year public history | 2 (JELLYCAT, STANLEY) | 318 | 318 | 80/20 subset ablation |
| Capped recent public sample | 1 (FRITZ HANSEN) | 6 | 0 | Descriptive note only; not modelled |
| No public post records | 27 | 0 | 0 | `NaN`; excluded from ablation, retained in Trends model |

## Known limitations

- Instagram does not expose weekly share counts publicly.
- Logged-out profiles do not render a historical post grid, so weekly post/like
  history is unavailable for 27 brands.
- Follower and total-post counts are rounded display values, not exact.
- The snapshot is one point in time; no historical follower trend exists.
- A full 30-brand weekly social panel requires an authorised Meta Graph API
  Business Discovery workflow or a licensed social-listening provider.
- `MEPRA` and `JURA` remain `pending_check` handles and should be re-verified
  before a future refresh.

## Compliance check performed by the build

`data_quality_report.json` records the automated checks: 4,800 rows, 30 brands,
160 weeks, all 27 no-history brands fully `NaN` on weekly post/like fields, no
zero-filling, 30 partial-week rows, and all 4,800 share notes marked
`not_publicly_available`.
"""
    path.write_text(text, encoding="utf-8")


def main() -> None:
    config.DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    config.ensure_output_dir()
    derive_ig_aggregates.ensure_ig_aggregates(force=True)
    panel = build_merged_panel()
    coverage = build_coverage(panel)
    checks = quality_checks(panel)

    panel.to_csv(config.MERGED_PANEL_PATH, index=False)
    coverage.to_csv(config.IG_COVERAGE_PATH, index=False)
    (config.DATA_PROCESSED / "data_quality_report.json").write_text(
        json.dumps(checks, indent=2, default=str), encoding="utf-8"
    )

    write_dictionary(config.OUTPUT_DIR / "DATA_DICTIONARY.md")
    write_governance(config.OUTPUT_DIR / "GOVERNANCE_AND_PROVENANCE.md")

    print(f"Wrote {config.MERGED_PANEL_PATH} ({panel.shape[0]} rows, {panel.shape[1]} columns)")
    print(f"Wrote {config.IG_COVERAGE_PATH} ({coverage.shape[0]} rows)")
    print(json.dumps(checks, indent=2, default=str))


if __name__ == "__main__":
    main()
