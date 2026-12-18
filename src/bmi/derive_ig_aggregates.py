"""Derive governed 30-brand Instagram aggregate tables from the sanitized cache.

Produces three brand-level aggregate tables aligned to the 160-week Google Trends
Sunday-start calendar (2023-11-05 -> 2026-11-22), following strict missing-data
governance:
  * ``ig_account_snapshot.csv``  — one current profile snapshot per brand (scale context only)
  * ``ig_weekly_summary.csv``    — 30 x 160 weekly aggregate post/like counts (NaN preserved)
  * ``ig_extraction_audit.csv``  — per-brand coverage classification and observation counts

Coverage classification on the 30-brand Business Discovery cache:
  * ``complete_3y``             — 3-year post history covers the 2023-2026 window AND >=60%
                                  of cached posts expose public like counts (21 brands).
  * ``complete_3y_posts_only``  — 3-year post history covers the 2023-2026 window, but likes
                                  are hidden on >40% of posts; weekly post counts are complete
                                  while hidden weekly like totals remain NaN (6 brands).
  * ``capped_recent``           — cached post history starts after 2024-01-01 (3 brands:
                                  HAVILAND, HOUSE OF CAPRICORN, MEPRA); weeks prior to the
                                  earliest cached post remain strictly NaN (never 0).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from . import config

POSTS_PARQUET = config.DATA_PROCESSED / "brand_posts_clean.parquet"
HANDLES_CSV = config.DATA_PROCESSED / "brand_handles_30.csv"
SANITIZED_DIR = config.DATA_PROCESSED / "ig_cache_sanitized"

COMPLETE_WINDOW_START_CUTOFF = pd.Timestamp("2024-01-01")
LIKES_VISIBLE_THRESHOLD = 0.60


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def build_governed_ig_tables() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    trends = pd.read_csv(config.RAW_TRENDS_PATH)
    weeks = pd.DatetimeIndex(pd.to_datetime(trends["week"]).dt.normalize()).sort_values()
    brands = sorted([c.strip().upper() for c in trends.columns if c != "week"])
    final_week = weeks.max()

    handles_df = pd.read_csv(HANDLES_CSV)
    handles_df["brand_name"] = handles_df["brand_name"].astype(str).str.strip().str.upper()
    handle_map = handles_df.set_index("brand_name").to_dict("index")

    # Read sanitized profile metadata per brand
    cache_meta: dict[str, dict] = {}
    for p in sorted(SANITIZED_DIR.glob("*.json")):
        payload = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(payload, dict):
            bname = str(payload.get("brand_name") or p.stem).strip().upper()
            cache_meta[bname] = payload

    posts = pd.read_parquet(POSTS_PARQUET).copy()
    posts["brand_name"] = posts["brand_name"].astype(str).str.strip().str.upper()
    posts["ts"] = pd.to_datetime(posts["timestamp"], utc=True, errors="coerce")
    posts = posts[posts["brand_name"].isin(brands) & posts["ts"].notna()].copy()

    # Sunday-start week alignment (Sun..Sat mapped to its Sunday week_start)
    ts_utc = posts["ts"].dt.tz_convert("UTC").dt.tz_localize(None)
    offset_days = (ts_utc.dt.day_of_week + 1) % 7
    posts["week_start"] = ts_utc.dt.normalize() - pd.to_timedelta(offset_days, unit="D")

    snapshot_rows: list[dict] = []
    weekly_rows: list[dict] = []
    audit_rows: list[dict] = []

    for brand in brands:
        h_info = handle_map.get(brand, {})
        ig_handle = str(h_info.get("instagram_handle", _slug(brand))).strip()
        meta = cache_meta.get(brand, {})
        sub_all = posts[posts["brand_name"] == brand].sort_values("ts")
        sub_win = sub_all[sub_all["week_start"].isin(weeks)]

        followers = meta.get("followers_count")
        if followers is None and not sub_all.empty and sub_all["followers_count"].notna().any():
            followers = float(sub_all["followers_count"].dropna().iloc[-1])
        total_posts = meta.get("media_count")
        if total_posts is None:
            total_posts = int(len(sub_all))
        captured_at = meta.get("cached_at") or "2026-11-23T00:00:00+00:00"

        n_posts_all = len(sub_all)
        like_obs_share = (
            float((sub_all["like_count"].notna() & (sub_all["like_count"] >= 0)).mean())
            if n_posts_all > 0
            else 0.0
        )
        if n_posts_all == 0:
            likes_vis = "unknown"
        elif like_obs_share >= LIKES_VISIBLE_THRESHOLD:
            likes_vis = "visible"
        elif like_obs_share <= 0.10:
            likes_vis = "hidden"
        else:
            likes_vis = "partial_hidden"

        min_ts = sub_all["ts"].min().tz_convert("UTC").tz_localize(None) if n_posts_all else pd.NaT
        if n_posts_all == 0:
            status = "none"
        elif min_ts <= COMPLETE_WINDOW_START_CUTOFF:
            status = "complete_3y" if likes_vis == "visible" else "complete_3y_posts_only"
        else:
            status = "capped_recent"

        earliest_week = (
            sub_win["week_start"].min() if not sub_win.empty else pd.Timestamp.max
        )

        # Aggregate observed posts per week_start
        by_week = {}
        for wk, grp in sub_win.groupby("week_start"):
            cnt = int(len(grp))
            vis_likes = grp["like_count"].dropna()
            vis_likes = vis_likes[vis_likes >= 0]
            # Only record weekly_visible_likes if all posts in the week expose likes (or brand is visible-likes and >=1 post has visible likes)
            if likes_vis == "visible" and len(vis_likes) > 0:
                like_sum = float(vis_likes.sum())
            else:
                like_sum = np.nan
            by_week[pd.Timestamp(wk)] = (cnt, like_sum)

        posts_nonnull = 0
        likes_nonnull = 0
        post_sum = 0.0

        for wk in weeks:
            is_partial = bool(wk == final_week)
            if is_partial or status == "none":
                w_posts = np.nan
                w_likes = np.nan
                d_source = np.nan
                c_note = "partial_final_week_excluded" if is_partial else np.nan
            elif status in ("complete_3y", "complete_3y_posts_only"):
                if wk in by_week:
                    w_posts = float(by_week[wk][0])
                    w_likes = by_week[wk][1]
                else:
                    # Confirmed zero-post week inside a complete 3-year extract
                    w_posts = 0.0
                    w_likes = 0.0 if status == "complete_3y" else np.nan
                d_source = "cached_public_business_discovery"
                c_note = (
                    "complete_3y_public_post_history; zero_counts_are_confirmed_zero_post_weeks"
                    if status == "complete_3y"
                    else "complete_3y_posts_only; hidden_likes_kept_as_nan"
                )
            else:
                # capped_recent: weeks before earliest observed post are strictly NaN
                if wk < earliest_week:
                    w_posts = np.nan
                    w_likes = np.nan
                    d_source = np.nan
                    c_note = np.nan
                elif wk in by_week:
                    w_posts = float(by_week[wk][0])
                    w_likes = by_week[wk][1]
                    d_source = "cached_public_business_discovery"
                    c_note = f"capped_recent_from_{earliest_week.date()}; pre_window_kept_as_nan"
                else:
                    w_posts = 0.0
                    w_likes = 0.0 if likes_vis == "visible" else np.nan
                    d_source = "cached_public_business_discovery"
                    c_note = f"capped_recent_from_{earliest_week.date()}; pre_window_kept_as_nan"

            if not np.isnan(w_posts):
                posts_nonnull += 1
                post_sum += float(w_posts)
            if not np.isnan(w_likes):
                likes_nonnull += 1

            weekly_rows.append(
                {
                    "brand_name": brand,
                    "ig_handle": ig_handle,
                    "week_start": wk.strftime("%Y-%m-%d"),
                    "weekly_post_count": w_posts,
                    "weekly_visible_likes": w_likes,
                    "weekly_shares_note": "not_publicly_available",
                    "is_partial_week": is_partial,
                    "data_source": d_source,
                    "coverage_note": c_note,
                }
            )

        note_str = (
            f"verified_status={h_info.get('verified_status', 'verified')}; "
            f"cached_posts={n_posts_all}; like_obs_share={like_obs_share:.2f}; "
            f"weekly_history={status}; shares=not_publicly_available"
        )
        snapshot_rows.append(
            {
                "brand_name": brand,
                "ig_handle": ig_handle,
                "captured_at_utc": captured_at,
                "followers_count": followers,
                "total_posts_count": total_posts,
                "likes_visibility": likes_vis,
                "collection_status": "ok",
                "notes": note_str,
            }
        )
        audit_rows.append(
            {
                "brand_name": brand,
                "ig_handle": ig_handle,
                "collection_status": "ok",
                "followers_count": followers,
                "total_posts_count": total_posts,
                "likes_visibility": likes_vis,
                "weekly_history_status": status,
                "posts_nonnull": posts_nonnull,
                "likes_nonnull": likes_nonnull,
                "post_sum": post_sum,
                "notes": note_str,
            }
        )

    snap_df = pd.DataFrame(snapshot_rows)
    weekly_df = pd.DataFrame(weekly_rows)
    audit_df = pd.DataFrame(audit_rows)
    return snap_df, weekly_df, audit_df


def ensure_ig_aggregates(force: bool = False) -> None:
    if (
        not force
        and config.IG_SNAPSHOT_PATH.exists()
        and config.IG_WEEKLY_PATH.exists()
        and config.IG_AUDIT_PATH.exists()
    ):
        return
    config.DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    snap_df, weekly_df, audit_df = build_governed_ig_tables()
    snap_df.to_csv(config.IG_SNAPSHOT_PATH, index=False)
    weekly_df.to_csv(config.IG_WEEKLY_PATH, index=False)
    audit_df.to_csv(config.IG_AUDIT_PATH, index=False)


if __name__ == "__main__":
    ensure_ig_aggregates(force=True)
    print(f"Wrote {config.IG_SNAPSHOT_PATH}, {config.IG_WEEKLY_PATH}, {config.IG_AUDIT_PATH}")
