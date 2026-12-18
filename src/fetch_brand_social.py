#!/usr/bin/env python3
"""Collect public brand-owned Instagram post aggregates via Meta Business Discovery."""

from __future__ import annotations

import argparse
import html
import json
import logging
import os
import random
import re
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pandas as pd
import requests

HANDLES_PATH = Path("data/processed/brand_handles_30.csv")
OUTPUT_PATH = Path("data/processed/brand_posts_clean.parquet")
CACHE_DIR = Path("data/raw/ig_cache")
WINDOW_START = pd.Timestamp("2023-11-01T00:00:00Z")
WINDOW_END = pd.Timestamp.now(tz="UTC")
POST_COLUMNS = [
    "brand_name",
    "timestamp",
    "caption",
    "like_count",
    "comments_count",
    "media_type",
    "media_url",
    "followers_count",
]
LOG = logging.getLogger("fetch_brand_social")
RATE_LIMIT_ERROR_CODES = {4, 17, 32, 613}

CAPTION_EMAIL = re.compile(r"(?i)\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b")
CAPTION_URL = re.compile(r"(?i)\b(?:https?://|www\.)\S+")
CAPTION_MENTION = re.compile(r"(?<![\w.])@[A-Za-z0-9._]{1,30}\b")
CAPTION_PHONE = re.compile(r"(?<!\w)(?:\+?\d[\d\s().-]{6,}\d)(?!\w)")


def load_dotenv() -> None:
    dotenv = Path(".env")
    if not dotenv.is_file():
        return
    for line in dotenv.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export ") :].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        os.environ.setdefault(key, value)


def sanitize_caption(value: object) -> str:
    """Remove common direct identifiers and normalize a brand-owned caption."""
    text = html.unescape(str(value or ""))
    text = CAPTION_URL.sub(" ", text)
    text = CAPTION_EMAIL.sub(" ", text)
    text = CAPTION_MENTION.sub(" ", text)
    text = CAPTION_PHONE.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def cache_file(brand_name: str, cache_dir: Path | None = None) -> Path:
    slug = re.sub(r"[^a-z0-9]+", "_", brand_name.casefold()).strip("_") or "brand"
    return (cache_dir or CACHE_DIR) / f"{slug}.json"


def normalize_brand_name(value: object) -> str:
    return re.sub(r"\s+", " ", re.sub(r"\s+NEW$", "", str(value).strip(), flags=re.IGNORECASE)).upper()


def is_verified_status(value: object) -> bool:
    return str(value).strip().casefold() in {"manually_verified", "verified"}


def is_no_account_status(value: object) -> bool:
    return str(value).strip().casefold() in {"no_ig_account", "no_official_account"}


def normalize_media_url(value: object) -> str:
    url = str(value or "").strip()
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        return ""
    return url


def graph_fields(handle: str, after: str | None = None) -> str:
    media_page = "media.limit(100)"
    if after:
        media_page += f".after({after})"
    return (
        f"business_discovery.username({handle})"
        "{username,followers_count,media_count,"
        f"{media_page}"
        "{id,caption,timestamp,media_type,media_url,thumbnail_url,permalink,"
        "like_count,comments_count,children.limit(3){id,media_type,media_url,thumbnail_url}}}"
    )


def validate_handle(handle: str) -> str:
    normalized = handle.strip().lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9._]{1,30}", normalized):
        raise ValueError(f"Invalid Instagram handle format: {handle!r}")
    return normalized


def media_items(profile: dict[str, Any]) -> list[dict[str, Any]]:
    media = profile.get("media", {})
    items = media if isinstance(media, list) else media.get("data", [])
    output = []
    for item in items:
        projected = dict(item)
        children = item.get("children", {}).get("data", [])
        if not projected.get("media_url") and children:
            projected["media_url"] = next(
                (child.get("media_url") or child.get("thumbnail_url") for child in children if child.get("media_url") or child.get("thumbnail_url")),
                None,
            )
        output.append(projected)
    return output


def parse_brand_response(
    payload: dict[str, Any], brand_name: str, *, followers_override: Any = None
) -> tuple[Any, Any, list[dict[str, Any]]]:
    """Project a Graph/manual response to allowed brand-owned fields only."""
    discovery = payload.get("business_discovery") or payload
    followers = followers_override
    if followers is None:
        followers = discovery.get("followers_count")
    media_count = discovery.get("media_count")
    accepted: list[dict[str, Any]] = []
    for item in media_items(discovery):
        timestamp = pd.to_datetime(item.get("timestamp"), utc=True, errors="coerce")
        if pd.isna(timestamp) or timestamp < WINDOW_START or timestamp > WINDOW_END:
            continue
        media_url = normalize_media_url(
            item.get("media_url") or item.get("thumbnail_url")
        )
        accepted.append(
            {
                "brand_name": brand_name,
                "timestamp": timestamp.isoformat(),
                "caption": sanitize_caption(item.get("caption")),
                "like_count": pd.to_numeric(item.get("like_count"), errors="coerce"),
                "comments_count": pd.to_numeric(item.get("comments_count"), errors="coerce"),
                "media_type": str(item.get("media_type") or ""),
                "media_url": media_url,
                "followers_count": pd.to_numeric(followers, errors="coerce"),
            }
        )
    return followers, media_count, accepted


def manual_payload_for_brand(source: Path, brand_name: str, handle: str) -> dict[str, Any]:
    if source.is_dir():
        path = cache_file(brand_name, source)
        if not path.is_file():
            path = source / f"{brand_name}.json"
        if not path.is_file():
            raise FileNotFoundError(f"No manual JSON found for {brand_name}: tried {path}")
        payload = json.loads(path.read_text(encoding="utf-8"))
    else:
        payload = json.loads(source.read_text(encoding="utf-8"))

    if isinstance(payload, list):
        return {"media": {"data": payload}}
    if not isinstance(payload, dict):
        raise ValueError(f"Manual JSON for {brand_name} must be an object or array.")
    if "business_discovery" in payload:
        return payload
    for key in (brand_name, handle):
        nested = payload.get(key)
        if isinstance(nested, dict):
            return nested if "business_discovery" in nested else {"business_discovery": nested}
    if "posts" in payload and "media" not in payload:
        payload = {**payload, "media": {"data": payload["posts"]}}
    return payload


def graph_get(
    session: requests.Session,
    *,
    endpoint: str,
    fields: str,
    token: str,
    rng: random.Random,
    rate_limit_cooldown: float = 3600,
    max_retries: int = 3,
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"}
    for attempt in range(max_retries):
        try:
            response = session.get(
                endpoint,
                params={"fields": fields},
                headers=headers,
                timeout=60,
            )
            status = response.status_code
            payload: dict[str, Any] = {}
            if status < 500 and status != 429:
                try:
                    payload = response.json()
                except requests.exceptions.JSONDecodeError:
                    if status < 400:
                        raise RuntimeError("Meta Graph API returned a non-JSON response.")
            error = payload.get("error") if isinstance(payload, dict) else None
            error = error if isinstance(error, dict) else {}
            try:
                error_code = int(error.get("code"))
            except (TypeError, ValueError):
                error_code = None
            try:
                error_subcode = int(error.get("error_subcode"))
            except (TypeError, ValueError):
                error_subcode = None
            error_message = str(error.get("message", ""))
            if error_subcode == 2207013 or "invalid user id" in error_message.casefold():
                raise NonBusinessInstagramAccountError(
                    "Meta Business Discovery cannot access this account."
                )
            rate_limited = status == 429 or error_code in RATE_LIMIT_ERROR_CODES
            retryable = rate_limited or status >= 500
            if retryable:
                if attempt + 1 == max_retries:
                    raise RuntimeError(
                        f"Meta Graph API rate limit/server failure persisted "
                        f"(HTTP {status}, code {error_code})."
                    )
                retry_after = response.headers.get("Retry-After")
                try:
                    server_delay = max(0.0, float(retry_after)) if retry_after else 0.0
                except ValueError:
                    server_delay = 0.0
                if rate_limited:
                    backoff = (
                        max(0.0, rate_limit_cooldown)
                        if error_code == 4 or status == 429
                        else min(1200, 600 * 2**attempt) + rng.uniform(0, 30)
                    )
                else:
                    backoff = min(60, 2**attempt * 5) + rng.uniform(0, 2)
                delay = max(server_delay, backoff)
                LOG.warning(
                    "Meta API rate/server limit (HTTP %s, code %s); "
                    "cooling down %.1f seconds before retry %d/%d.",
                    status,
                    error_code,
                    delay,
                    attempt + 1,
                    max_retries - 1,
                )
                time.sleep(delay)
                continue
            if status >= 400:
                if error:
                    raise RuntimeError(
                        f"Meta Graph API error {error.get('code', 'unknown')}: "
                        f"{error.get('message', 'request failed')}"
                    )
                response.raise_for_status()
            if error:
                raise RuntimeError(
                    f"Meta Graph API error {error.get('code', 'unknown')}: "
                    f"{error.get('message', 'request failed')}"
                )
            return payload
        except requests.RequestException:
            if attempt + 1 == max_retries:
                raise
            time.sleep(min(60, 2**attempt * 5) + rng.uniform(0, 2))
    raise RuntimeError("Graph API retries exhausted.")


class NonBusinessInstagramAccountError(RuntimeError):
    """Business Discovery cannot resolve a public handle as an eligible account."""


def collect_graph_brand(
    brand_name: str,
    handle: str,
    *,
    token: str,
    authorized_account_id: str,
    graph_version: str,
    session: requests.Session,
    rng: random.Random,
    rate_limit_cooldown: float,
) -> dict[str, Any]:
    endpoint = f"https://graph.facebook.com/{graph_version}/{authorized_account_id}"
    all_posts: list[dict[str, Any]] = []
    followers: Any = None
    media_count: Any = None
    cursor: str | None = None
    seen_cursors: set[str] = set()
    first_page = True
    while True:
        payload = graph_get(
            session,
            endpoint=endpoint,
            fields=graph_fields(handle, cursor),
            token=token,
            rng=rng,
            rate_limit_cooldown=rate_limit_cooldown,
        )
        discovery = payload.get("business_discovery")
        if not isinstance(discovery, dict):
            raise RuntimeError(
                f"Business Discovery returned no account data for {brand_name}; "
                "confirm the handle is public and Business/Creator."
            )
        if first_page:
            followers = discovery.get("followers_count")
            media_count = discovery.get("media_count")
            first_page = False
        _, _, page_posts = parse_brand_response(
            {"business_discovery": discovery}, brand_name, followers_override=followers
        )
        all_posts.extend(page_posts)

        page_times = [
            pd.to_datetime(item.get("timestamp"), utc=True, errors="coerce")
            for item in media_items(discovery)
        ]
        valid_page_times = [stamp for stamp in page_times if not pd.isna(stamp)]
        if valid_page_times and max(valid_page_times) < WINDOW_START:
            break
        paging = discovery.get("media", {}).get("paging", {})
        next_cursor = paging.get("cursors", {}).get("after")
        if not next_cursor:
            break
        if next_cursor in seen_cursors:
            raise RuntimeError(f"Meta returned a repeated media cursor for {brand_name}.")
        seen_cursors.add(next_cursor)
        cursor = str(next_cursor)
        time.sleep(rng.uniform(4, 9))

    return {
        "brand_name": brand_name,
        "cached_at": datetime.now(timezone.utc).isoformat(),
        "followers_count": followers,
        "media_count": media_count,
        "collection_complete": True,
        "posts": all_posts,
    }


def load_brand_cache(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("posts"), list):
        raise ValueError(f"Invalid sanitized brand cache: {path}")
    return payload


def atomic_write_json(payload: dict[str, Any], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=output.parent,
            prefix=f".{output.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            json.dump(payload, temporary, ensure_ascii=False, indent=2)
            temporary.flush()
            os.fsync(temporary.fileno())
        os.replace(temporary_path, output)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def write_posts_frame(posts: list[dict[str, Any]], output: Path) -> pd.DataFrame:
    """Normalize collected post records and write the clean parquet."""
    output.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(posts, columns=POST_COLUMNS)
    if not frame.empty:
        frame["timestamp"] = pd.to_datetime(frame["timestamp"], utc=True, errors="coerce")
        frame["like_count"] = pd.to_numeric(frame["like_count"], errors="coerce")
        frame["comments_count"] = pd.to_numeric(frame["comments_count"], errors="coerce")
        frame["followers_count"] = pd.to_numeric(frame["followers_count"], errors="coerce")
        frame = frame.dropna(subset=["timestamp"])
        frame = frame.drop_duplicates(["brand_name", "timestamp", "media_url", "caption"])
    temporary_path = output.with_name(
        f".{output.stem}.{os.getpid()}.tmp{output.suffix}"
    )
    try:
        frame.to_parquet(temporary_path, index=False)
        os.replace(temporary_path, output)
    finally:
        temporary_path.unlink(missing_ok=True)
    print(f"Saved {len(frame)} brand-owned public posts to {output}")
    print(
        "Excluded fields: post IDs, account usernames, permalinks, comments, "
        "commenter data, and pagination cursors."
    )
    return frame


def rebuild_from_cache(handles: pd.DataFrame, output: Path) -> pd.DataFrame:
    """Rebuild the clean parquet from existing caches for the current roster only.

    The clean parquet is a derived artifact. When the roster or the cache changes,
    it must be regenerated; otherwise it silently keeps brands from an older
    roster and drops brands collected after it was last written.
    """
    posts: list[dict[str, Any]] = []
    used: list[str] = []
    missing: list[str] = []
    for row in handles.to_dict(orient="records"):
        brand = normalize_brand_name(row["brand_name"])
        path = cache_file(brand)
        if not path.is_file():
            missing.append(brand)
            continue
        payload = load_brand_cache(path)
        if payload.get("collection_skipped"):
            missing.append(brand)
            continue
        posts.extend(payload["posts"])
        used.append(brand)
    frame = write_posts_frame(posts, output)
    print(f"Rebuilt from cache: {len(used)} brands, {len(frame)} posts.")
    if missing:
        print(
            f"No usable cache for {len(missing)} roster brands: "
            f"{', '.join(sorted(missing))}"
        )
    return frame


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--handles", type=Path, default=HANDLES_PATH)
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    parser.add_argument("--from-manual-json", type=Path)
    parser.add_argument("--graph-version", default="v27.0")
    parser.add_argument(
        "--brand",
        action="append",
        default=[],
        metavar="BRAND",
        help=(
            "Collect only this roster brand; repeat for additional brands. "
            "The clean output is rebuilt from all available roster caches."
        ),
    )
    parser.add_argument(
        "--rate-limit-cooldown",
        type=float,
        default=3600,
        help="Seconds to wait after Meta application-limit responses (default: 3600).",
    )
    parser.add_argument("--refresh", action="store_true", help="Refresh existing per-brand caches.")
    parser.add_argument(
        "--rebuild-from-cache",
        action="store_true",
        help=(
            "Rebuild the clean parquet from existing per-brand caches without any "
            "API calls; roster brands without a cache file are reported and skipped."
        ),
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    load_dotenv()
    if not args.handles.is_file():
        raise FileNotFoundError(f"Handle mapping not found: {args.handles}")
    all_handles = pd.read_csv(args.handles, dtype=str).fillna("")
    required = {"brand_name", "instagram_handle", "verified_status"}
    if not required.issubset(all_handles.columns):
        raise ValueError(f"{args.handles} must contain columns {sorted(required)}")

    if args.rebuild_from_cache:
        rebuild_from_cache(all_handles, args.output)
        return

    requested_brands = {normalize_brand_name(brand) for brand in args.brand}
    if requested_brands:
        available_brands = {
            normalize_brand_name(brand) for brand in all_handles["brand_name"]
        }
        unknown = requested_brands - available_brands
        if unknown:
            raise ValueError(
                f"Unknown brand(s) requested: {', '.join(sorted(unknown))}"
            )
        handles = all_handles[
            all_handles["brand_name"].map(normalize_brand_name).isin(requested_brands)
        ]
    else:
        handles = all_handles

    token = os.getenv("INSTAGRAM_ACCESS_TOKEN") or os.getenv("META_ACCESS_TOKEN")
    account_id = os.getenv("IG_BUSINESS_ACCOUNT_ID") or os.getenv("IG_USER_ID")
    if not args.from_manual_json and (not token or not account_id):
        raise RuntimeError(
            "Set INSTAGRAM_ACCESS_TOKEN (or META_ACCESS_TOKEN) and "
            "IG_BUSINESS_ACCOUNT_ID (or IG_USER_ID) in the environment or .env, "
            "or provide --from-manual-json."
        )

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    rng = random.Random(42)
    posts: list[dict[str, Any]] = []
    with requests.Session() as session:
        for row in handles.to_dict(orient="records"):
            brand = normalize_brand_name(row["brand_name"])
            handle = row["instagram_handle"].strip()
            status = row["verified_status"].strip()
            if is_no_account_status(status):
                LOG.info("Skipping %s: marked no_ig_account.", brand)
                continue
            if not handle:
                LOG.warning("No handle for %s; skipping pending manual verification.", brand)
                continue
            if not is_verified_status(status):
                LOG.warning(
                    "Handle for %s is not manually verified; skipping API collection.",
                    brand,
                )
                continue
            handle = validate_handle(handle)
            cache_path_for_brand = cache_file(brand)
            cached_response = (
                load_brand_cache(cache_path_for_brand)
                if cache_path_for_brand.is_file() and not args.refresh
                else None
            )
            if cached_response and cached_response.get("collection_complete") is True:
                response = cached_response
            elif args.from_manual_json:
                manual = manual_payload_for_brand(args.from_manual_json, brand, handle)
                followers, media_count, records = parse_brand_response(manual, brand)
                response = {
                    "brand_name": brand,
                    "cached_at": datetime.now(timezone.utc).isoformat(),
                    "followers_count": followers,
                    "media_count": media_count,
                    "collection_complete": True,
                    "posts": records,
                }
                atomic_write_json(response, cache_path_for_brand)
            else:
                time.sleep(rng.uniform(4, 9))
                try:
                    response = collect_graph_brand(
                        brand,
                        handle,
                        token=token,
                        authorized_account_id=account_id,
                        graph_version=args.graph_version,
                        session=session,
                        rng=rng,
                        rate_limit_cooldown=args.rate_limit_cooldown,
                    )
                except NonBusinessInstagramAccountError:
                    LOG.warning(
                        "Skipping %s: Meta reports this is not an eligible Business account.",
                        brand,
                    )
                    skipped_response = {
                        "brand_name": brand,
                        "cached_at": datetime.now(timezone.utc).isoformat(),
                        "collection_complete": True,
                        "collection_skipped": True,
                        "posts": [],
                    }
                    if not cache_path_for_brand.exists():
                        atomic_write_json(skipped_response, cache_path_for_brand)
                    else:
                        LOG.warning(
                            "Preserving the existing cache for %s after an ineligible-account response.",
                            brand,
                        )
                    continue
                atomic_write_json(response, cache_path_for_brand)
            if response.get("collection_skipped"):
                LOG.warning("Skipping %s: Meta reports this is not an eligible Business account.", brand)
                continue
            posts.extend(response["posts"])

    if requested_brands:
        rebuild_from_cache(all_handles, args.output)
    else:
        write_posts_frame(posts, args.output)


if __name__ == "__main__":
    main()
