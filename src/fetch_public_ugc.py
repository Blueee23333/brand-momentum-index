#!/usr/bin/env python3
"""Collect permission-gated, sampled public Instagram and Threads brand UGC."""

from __future__ import annotations

import argparse
import json
import logging
import os
import random
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import requests

if __package__:
    from .fetch_brand_social import load_dotenv
else:
    from fetch_brand_social import load_dotenv

LOG = logging.getLogger("fetch_public_ugc")
QUERY_PATH = Path("data/config/public_ugc_queries_pilot.csv")
OUTPUT_PATH = Path("data/processed/public_ugc_weekly.csv")
STATUS_PATH = Path("outputs/public_ugc_status.json")
INSTAGRAM_FIELDS = (
    "id,caption,media_type,timestamp,like_count,comments_count"
)
THREADS_FIELDS = "id,text,media_type,timestamp,has_replies,is_quote_post,is_reply"
MAX_INSTAGRAM_HASHTAGS_PER_WEEK = 30
INSTAGRAM_SAMPLE_LIMIT = 50
THREADS_SAMPLE_LIMIT = 100
PLATFORM_ENDPOINTS = {
    "instagram": "https://graph.facebook.com",
    "threads": "https://graph.threads.com/v1.0",
}


class UGCRequestError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None, error_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code


def graph_get(
    session: requests.Session,
    *,
    url: str,
    params: dict[str, Any],
    token: str,
    platform: str,
    max_retries: int = 3,
) -> dict[str, Any]:
    for attempt in range(max_retries):
        try:
            response = session.get(
                url,
                params=params,
                headers={"Authorization": f"Bearer {token}"},
                timeout=30,
            )
        except requests.RequestException:
            if attempt + 1 == max_retries:
                raise
            time.sleep(min(30, 2**attempt * 2) + random.uniform(0, 1))
            continue

        try:
            payload = response.json()
        except requests.exceptions.JSONDecodeError as exc:
            if response.status_code >= 500 and attempt + 1 < max_retries:
                time.sleep(min(30, 2**attempt * 2) + random.uniform(0, 1))
                continue
            raise UGCRequestError(
                f"{platform} API returned a non-JSON response "
                f"(HTTP {response.status_code}).",
                status_code=response.status_code,
            ) from exc

        error = payload.get("error", {}) if isinstance(payload, dict) else {}
        error_code = error.get("code") if isinstance(error, dict) else None
        retryable = response.status_code == 429 or response.status_code >= 500
        if retryable and attempt + 1 < max_retries:
            retry_after = response.headers.get("Retry-After")
            try:
                delay = min(300.0, max(0.0, float(retry_after))) if retry_after else 0.0
            except ValueError:
                delay = 0.0
            time.sleep(max(delay, min(30, 2**attempt * 2) + random.uniform(0, 1)))
            continue
        if response.status_code >= 400 or error:
            raise UGCRequestError(
                f"{platform} API request failed (HTTP {response.status_code}, "
                f"code {error_code or 'unknown'}).",
                status_code=response.status_code,
                error_code=error_code if isinstance(error_code, int) else None,
            )
        if not isinstance(payload, dict):
            raise UGCRequestError(f"{platform} API returned an invalid response.")
        return payload
    raise UGCRequestError(f"{platform} API retries exhausted.")


def load_queries(path: Path) -> pd.DataFrame:
    if not path.is_file():
        raise FileNotFoundError(f"UGC query configuration not found: {path}")
    queries = pd.read_csv(path, dtype=str).fillna("")
    required = {
        "brand_name",
        "instagram_hashtag",
        "threads_query",
        "threads_match_terms",
    }
    if not required.issubset(queries.columns):
        raise ValueError(f"{path} must contain columns {sorted(required)}")
    queries["brand_name"] = queries["brand_name"].str.strip().str.upper()
    if queries["brand_name"].duplicated().any():
        raise ValueError("UGC query configuration has duplicate brand rows.")
    if queries["brand_name"].eq("").any():
        raise ValueError("UGC query configuration contains an empty brand name.")
    return queries


def _week_end(timestamp: pd.Timestamp) -> pd.Timestamp:
    return timestamp.tz_convert(None).to_period("W-SUN").end_time.normalize()


def _query_week(timestamp: pd.Timestamp) -> pd.Timestamp:
    return _week_end(timestamp)


def _empty_sample_row(
    *,
    brand: str,
    platform: str,
    query: str,
    collected_at: str,
    sample_limit: int,
) -> dict[str, Any]:
    return {
        "week": _week_end(pd.Timestamp.now(tz="UTC")).date().isoformat(),
        "brand_name": brand,
        "platform": platform,
        "query": query,
        "sampled_post_count": 0,
        "likes_sum": 0,
        "likes_observed_posts": 0,
        "comments_sum": 0,
        "comments_observed_posts": 0,
        "collection_status": "sampled_no_results",
        "sample_limit": sample_limit,
        "collected_at": collected_at,
    }


def _aggregate_media(
    media: list[dict[str, Any]],
    *,
    brand: str,
    platform: str,
    query: str,
    collected_at: str,
    sample_limit: int,
) -> list[dict[str, Any]]:
    weekly: dict[pd.Timestamp, dict[str, Any]] = {}
    for item in media:
        timestamp = pd.to_datetime(item.get("timestamp"), utc=True, errors="coerce")
        if pd.isna(timestamp):
            continue
        week = _query_week(timestamp)
        row = weekly.setdefault(
            week,
            {
                "week": week.date().isoformat(),
                "brand_name": brand,
                "platform": platform,
                "query": query,
                "sampled_post_count": 0,
                "likes_sum": 0,
                "likes_observed_posts": 0,
                "comments_sum": 0,
                "comments_observed_posts": 0,
                "collection_status": "sampled",
                "sample_limit": sample_limit,
                "collected_at": collected_at,
            },
        )
        row["sampled_post_count"] += 1
        for field, total, observed in (
            ("like_count", "likes_sum", "likes_observed_posts"),
            ("comments_count", "comments_sum", "comments_observed_posts"),
        ):
            value = pd.to_numeric(item.get(field), errors="coerce")
            if pd.notna(value):
                row[total] += int(value)
                row[observed] += 1
    if not weekly:
        return [
            _empty_sample_row(
                brand=brand,
                platform=platform,
                query=query,
                collected_at=collected_at,
                sample_limit=sample_limit,
            )
        ]
    return [weekly[week] for week in sorted(weekly)]


def _read_hashtag_quota(
    session: requests.Session, *, account_id: str, token: str, graph_version: str
) -> list[dict[str, Any]]:
    payload = graph_get(
        session,
        url=f"{PLATFORM_ENDPOINTS['instagram']}/{graph_version}/{account_id}/recently_searched_hashtags",
        params={"fields": "id,name"},
        token=token,
        platform="Instagram",
    )
    data = payload.get("data", [])
    if not isinstance(data, list):
        raise UGCRequestError("Instagram hashtag quota endpoint returned invalid data.")
    return [item for item in data if isinstance(item, dict)]


def fetch_instagram_ugc(
    queries: pd.DataFrame,
    *,
    token: str,
    account_id: str,
    graph_version: str,
    session: requests.Session,
) -> pd.DataFrame:
    hashtags = sorted(
        {
            value.strip().lstrip("#").casefold()
            for value in queries["instagram_hashtag"]
            if value.strip()
        }
    )
    if not hashtags:
        raise ValueError("No Instagram hashtag queries are configured.")
    existing = _read_hashtag_quota(
        session, account_id=account_id, token=token, graph_version=graph_version
    )
    existing_names = {
        str(item.get("name", "")).strip().lstrip("#").casefold()
        for item in existing
        if item.get("name")
    }
    unknown_existing = sum(1 for item in existing if not item.get("name"))
    planned_new = set(hashtags) - existing_names
    if len(existing) + len(planned_new) > MAX_INSTAGRAM_HASHTAGS_PER_WEEK:
        if unknown_existing:
            raise UGCRequestError(
                "Instagram hashtag allowance cannot be verified safely; "
                "reduce the query set or check recently searched hashtags."
            )
        raise UGCRequestError(
            "Instagram's rolling seven-day 30-hashtag limit would be exceeded."
        )

    collected_at = datetime.now(timezone.utc).isoformat()
    output: list[dict[str, Any]] = []
    base = f"{PLATFORM_ENDPOINTS['instagram']}/{graph_version}"
    for row in queries.to_dict(orient="records"):
        query = row["instagram_hashtag"].strip().lstrip("#")
        if not query:
            continue
        search = graph_get(
            session,
            url=f"{base}/ig_hashtag_search",
            params={"user_id": account_id, "q": query},
            token=token,
            platform="Instagram",
        )
        matches = search.get("data", [])
        if not isinstance(matches, list) or not matches or not matches[0].get("id"):
            output.extend(
                _aggregate_media(
                    [],
                    brand=row["brand_name"],
                    platform="instagram_hashtag",
                    query=query,
                    collected_at=collected_at,
                    sample_limit=INSTAGRAM_SAMPLE_LIMIT,
                )
            )
            continue
        media = graph_get(
            session,
            url=f"{base}/{matches[0]['id']}/recent_media",
            params={
                "user_id": account_id,
                "fields": INSTAGRAM_FIELDS,
                "limit": INSTAGRAM_SAMPLE_LIMIT,
            },
            token=token,
            platform="Instagram",
        ).get("data", [])
        if not isinstance(media, list):
            raise UGCRequestError("Instagram hashtag media endpoint returned invalid data.")
        output.extend(
            _aggregate_media(
                media,
                brand=row["brand_name"],
                platform="instagram_hashtag",
                query=query,
                collected_at=collected_at,
                sample_limit=INSTAGRAM_SAMPLE_LIMIT,
            )
        )
    return pd.DataFrame(output)


def _matches_terms(text: str, terms: str) -> bool:
    options = [term.strip().casefold() for term in terms.split(";") if term.strip()]
    return not options or any(term in text.casefold() for term in options)


def fetch_threads_ugc(
    queries: pd.DataFrame, *, token: str, session: requests.Session
) -> pd.DataFrame:
    selected = queries[queries["threads_query"].str.strip().ne("")]
    if selected.empty:
        raise ValueError("No Threads keyword queries are configured.")
    collected_at = datetime.now(timezone.utc).isoformat()
    output: list[dict[str, Any]] = []
    for row in selected.to_dict(orient="records"):
        query = row["threads_query"].strip()
        payload = graph_get(
            session,
            url=f"{PLATFORM_ENDPOINTS['threads']}/keyword_search",
            params={
                "q": query,
                "search_type": "RECENT",
                "limit": THREADS_SAMPLE_LIMIT,
                "fields": THREADS_FIELDS,
            },
            token=token,
            platform="Threads",
        )
        media = payload.get("data", [])
        if not isinstance(media, list):
            raise UGCRequestError("Threads keyword search returned invalid data.")
        relevant = [
            item
            for item in media
            if isinstance(item, dict)
            and _matches_terms(
                str(item.get("text") or ""), row["threads_match_terms"]
            )
        ]
        output.extend(
            _aggregate_media(
                relevant,
                brand=row["brand_name"],
                platform="threads_keyword",
                query=query,
                collected_at=collected_at,
                sample_limit=THREADS_SAMPLE_LIMIT,
            )
        )
    return pd.DataFrame(output)


def merge_weekly_output(new_rows: pd.DataFrame, output: Path) -> None:
    if new_rows.empty:
        return
    previous = pd.read_csv(output, dtype={"week": str}) if output.is_file() else pd.DataFrame()
    platform = str(new_rows["platform"].iloc[0])
    if not previous.empty:
        previous = previous[previous["platform"] != platform]
    merged = pd.concat([previous, new_rows], ignore_index=True)
    merged = merged.drop_duplicates(
        ["week", "brand_name", "platform", "query"], keep="last"
    ).sort_values(["week", "brand_name", "platform"])
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output.with_name(
        f".{output.stem}.{os.getpid()}.tmp{output.suffix}"
    )
    try:
        merged.to_csv(temporary_path, index=False)
        os.replace(temporary_path, output)
    finally:
        temporary_path.unlink(missing_ok=True)


def write_status(status: dict[str, dict[str, Any]], output: Path) -> None:
    payload = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "sources": status,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output.with_name(f".{output.name}.{os.getpid()}.tmp")
    try:
        temporary_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(temporary_path, output)
    finally:
        temporary_path.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queries", type=Path, default=QUERY_PATH)
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    parser.add_argument("--status-output", type=Path, default=STATUS_PATH)
    parser.add_argument("--graph-version", default="v27.0")
    parser.add_argument(
        "--platform", choices=("all", "instagram", "threads"), default="all"
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    load_dotenv()
    queries = load_queries(args.queries)
    platforms = (
        ("instagram", "threads")
        if args.platform == "all"
        else (args.platform,)
    )
    status: dict[str, dict[str, Any]] = {}
    failures = 0
    with requests.Session() as session:
        for platform in platforms:
            token = (
                os.getenv("INSTAGRAM_ACCESS_TOKEN") or os.getenv("META_ACCESS_TOKEN")
                if platform == "instagram"
                else os.getenv("THREADS_ACCESS_TOKEN")
            )
            account_id = os.getenv("IG_BUSINESS_ACCOUNT_ID") or os.getenv("IG_USER_ID")
            if not token:
                status[platform] = {
                    "status": "blocked",
                    "reason": (
                        "Required authorized API token is not configured."
                    ),
                }
                failures += 1
                continue
            if platform == "instagram" and not account_id:
                status[platform] = {
                    "status": "blocked",
                    "reason": "Authorized Instagram Business Account ID is not configured.",
                }
                failures += 1
                continue
            try:
                if platform == "instagram":
                    rows = fetch_instagram_ugc(
                        queries,
                        token=token,
                        account_id=account_id,
                        graph_version=args.graph_version,
                        session=session,
                    )
                else:
                    if os.getenv("THREADS_KEYWORD_SEARCH_APPROVED", "").casefold() != "true":
                        raise UGCRequestError(
                            "Public Threads search is disabled until "
                            "THREADS_KEYWORD_SEARCH_APPROVED=true confirms approved access."
                        )
                    rows = fetch_threads_ugc(queries, token=token, session=session)
                merge_weekly_output(rows, args.output)
                status[platform] = {
                    "status": "collected",
                    "query_count": int(
                        queries["instagram_hashtag"].str.strip().ne("").sum()
                        if platform == "instagram"
                        else queries["threads_query"].str.strip().ne("").sum()
                    ),
                    "sampled_rows": int(len(rows)),
                    "weighted_in_index": False,
                }
            except UGCRequestError as exc:
                status[platform] = {
                    "status": "blocked" if exc.status_code in {401, 403} or exc.error_code in {10, 190, 200} else "error",
                    "reason": str(exc),
                }
                failures += 1
            except requests.RequestException as exc:
                status[platform] = {
                    "status": "error",
                    "reason": f"{platform} network request failed ({type(exc).__name__}).",
                }
                failures += 1
    write_status(status, args.status_output)
    for platform, result in status.items():
        LOG.info("%s UGC status: %s", platform, result["status"])
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
