#!/usr/bin/env python3
"""Select a reproducible brand portfolio and collect weekly Google Trends data."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import os
import random
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import requests
from tqdm import tqdm

SEED = 42
TIMEFRAME = "2023-11-01 2026-11-22"
GEO = ""
MIN_NONZERO_RATIO = 0.25
TARGET_COUNT = 30
COMPULSORY_BRANDS = ("JELLYCAT", "STANLEY")
QUERY_OVERRIDES = {
    "JULY": "July luggage",
    "LAGOM": "Lagom homeware",
    "POLAROID": "Polaroid camera",
}

MASTER_PATH = Path("data/raw/lc_master_brands.csv")
AUDIT_PATH = Path("data/raw/sampling_audit.csv")
CACHE_DIR = Path("data/raw/trends_cache")
PORTFOLIO_PATH = Path("data/processed/brands_30.csv")
RAW_PATH = Path("data/processed/google_trends_3yr_raw.csv")
ANCHORED_PATH = Path("data/processed/google_trends_3yr_anchored.csv")
LOG = logging.getLogger("sample_and_fetch_trends")
MISSING_WEEK_DATES: set[pd.Timestamp] = set()


class TrendsRateLimitError(RuntimeError):
    """Raised when a Trends response signals throttling."""


def load_dotenv() -> None:
    """Load simple KEY=VALUE entries without requiring another dependency."""
    dotenv = Path(".env")
    if not dotenv.is_file():
        return
    for line in dotenv.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def normalize_brand(value: str) -> str:
    cleaned = re.sub(r"\s+", " ", str(value)).strip()
    return re.sub(r"\s+NEW$", "", cleaned, flags=re.IGNORECASE).strip().upper()


def search_query(brand: str) -> str:
    return QUERY_OVERRIDES.get(brand, brand)


def weekly_index() -> pd.DatetimeIndex:
    # Google Trends returns weekly observations; Sundays provide a stable complete
    # reporting index for the fixed 2023-11-01 through 2026-11-22 window.
    return pd.date_range("2023-11-05", "2026-11-22", freq="W-SUN", name="week")


def cache_path(provider: str, queries: list[str]) -> Path:
    payload = json.dumps(
        {"provider": provider, "queries": queries, "timeframe": TIMEFRAME, "geo": GEO},
        sort_keys=True,
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return CACHE_DIR / f"{digest}.json"


def frame_to_payload(frame: pd.DataFrame) -> dict[str, Any]:
    result = frame.copy()
    result.index = pd.to_datetime(result.index).strftime("%Y-%m-%d")
    result.index.name = "week"
    return {
        "cached_at": datetime.now(timezone.utc).isoformat(),
        "timeframe": TIMEFRAME,
        "geo": GEO,
        "data": result.reset_index().to_dict(orient="records"),
    }


def payload_to_frame(payload: dict[str, Any], queries: list[str]) -> pd.DataFrame:
    data = payload.get("data", [])
    if not data:
        return pd.DataFrame(index=pd.DatetimeIndex([], name="week"), columns=queries)
    frame = pd.DataFrame(data)
    frame["week"] = pd.to_datetime(frame["week"], errors="coerce")
    frame = frame.dropna(subset=["week"]).set_index("week").sort_index()
    for query in queries:
        if query not in frame:
            frame[query] = 0
    return frame[queries].apply(pd.to_numeric, errors="coerce").fillna(0)


def read_cache(provider: str, queries: list[str]) -> pd.DataFrame | None:
    path = cache_path(provider, queries)
    if not path.is_file():
        return None
    LOG.info("Using cached response %s", path)
    return payload_to_frame(json.loads(path.read_text(encoding="utf-8")), queries)


def save_cache(provider: str, queries: list[str], frame: pd.DataFrame) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = cache_path(provider, queries)
    payload = frame_to_payload(frame)
    temporary_path = path.with_suffix(".tmp")
    temporary_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary_path, path)


def request_trendspyg(queries: list[str]) -> pd.DataFrame:
    from trendspyg.compat.request import TrendReq

    client = TrendReq(hl="en-US", tz=0, engine="http")
    client.build_payload(kw_list=queries, timeframe=TIMEFRAME, geo=GEO)
    frame = client.interest_over_time()
    if frame is not None and response_indicates_rate_limit(frame):
        raise TrendsRateLimitError("Trendspyg returned data indicating a rate limit.")
    if frame is None or frame.empty:
        return pd.DataFrame(
            columns=queries,
            index=pd.DatetimeIndex([], name="week"),
        )
    return frame.drop(columns=["isPartial"], errors="ignore")[queries]


def response_indicates_rate_limit(frame: pd.DataFrame) -> bool:
    """Detect explicit error markers without treating ordinary zero-interest rows as limits."""
    for key, value in frame.attrs.items():
        if "rate" in str(key).lower() or "error" in str(key).lower():
            text = str(value).lower()
            if any(marker in text for marker in ("429", "too many requests", "rate limit")):
                return True
    for column in frame.columns:
        if str(column).lower() in {"error", "message", "status", "status_code"}:
            text = " ".join(frame[column].dropna().astype(str)).lower()
            if any(marker in text for marker in ("429", "too many requests", "rate limit")):
                return True
    return False


def request_serpapi(queries: list[str]) -> pd.DataFrame:
    api_key = os.getenv("SERPAPI_API_KEY")
    if not api_key:
        raise RuntimeError("SERPAPI_API_KEY is not set")
    response = requests.get(
        "https://serpapi.com/search.json",
        params={
            "engine": "google_trends",
            "q": ",".join(queries),
            "date": TIMEFRAME,
            "geo": GEO,
            "data_type": "TIMESERIES",
            "api_key": api_key,
        },
        timeout=45,
    )
    response.raise_for_status()
    body = response.json()
    timeline = body.get("interest_over_time", {}).get("timeline_data", [])
    if not timeline:
        raise RuntimeError(f"SerpApi returned no timeline data for {queries}")
    rows = []
    for item in timeline:
        row: dict[str, Any] = {
            "week": pd.to_datetime(item.get("timestamp"), unit="s", errors="coerce")
        }
        for value in item.get("values", []):
            query = value.get("query")
            if query in queries:
                row[query] = pd.to_numeric(value.get("extracted_value", 0), errors="coerce")
        rows.append(row)
    frame = pd.DataFrame(rows).dropna(subset=["week"]).set_index("week").sort_index()
    for query in queries:
        if query not in frame:
            frame[query] = 0
    return frame[queries].fillna(0)


def is_access_denied_or_throttled(error: Exception) -> tuple[bool, bool]:
    response = getattr(error, "response", None)
    status = getattr(response, "status_code", None) or getattr(error, "status_code", None)
    message = str(error).lower()
    denied = status == 403 or " 403" in message or "forbidden" in message
    throttled = (
        status == 429
        or " 429" in message
        or "too many requests" in message
        or "rate limit" in message
    )
    return denied, throttled


def cooldown_and_retry(
    error: Exception,
    *,
    cooldown_seconds: int,
    cooldown_count: int,
    max_cooldowns: int,
) -> int:
    denied, throttled = is_access_denied_or_throttled(error)
    if denied:
        raise RuntimeError(
            "Trends access was denied (HTTP 403); stopping without retry or fallback."
        ) from error
    if not throttled:
        raise error
    if cooldown_seconds <= 0:
        raise RuntimeError(
            "Trends returned HTTP 429; set --cooldown-seconds to enable a bounded cooldown."
        ) from error
    if cooldown_count >= max_cooldowns:
        raise RuntimeError(
            f"Trends rate limit persisted after {cooldown_count} cooldown(s); stopping."
        ) from error
    cooldown_count += 1
    timestamp = datetime.now(timezone.utc).isoformat()
    print(
        f"[{timestamp}] Google Trends rate limited this batch; "
        f"cooldown {cooldown_count}/{max_cooldowns} for {cooldown_seconds} seconds.",
        flush=True,
    )
    time.sleep(cooldown_seconds)
    return cooldown_count


def fetch_trends(
    queries: list[str],
    *,
    delay_rng: random.Random,
    max_retries: int = 5,
    cooldown_seconds: int = 0,
    max_cooldowns: int = 15,
) -> pd.DataFrame:
    """Fetch one query group using cache, Trendspyg, and optional SerpApi fallback."""
    queries = list(dict.fromkeys(queries))
    cached = read_cache("trendspyg", queries)
    if cached is not None:
        return cached
    if os.getenv("SERPAPI_API_KEY"):
        cached = read_cache("serpapi", queries)
        if cached is not None:
            return cached

    cooldown_count = 0
    attempt = 0
    while True:
        try:
            frame = request_trendspyg(queries)
            if response_indicates_rate_limit(frame):
                raise TrendsRateLimitError("Trendspyg response indicated a rate limit.")
            save_cache("trendspyg", queries, frame)
            time.sleep(delay_rng.uniform(5, 8))
            return frame
        except Exception as exc:
            denied, throttled = is_access_denied_or_throttled(exc)
            if isinstance(exc, TrendsRateLimitError):
                throttled = True
            if denied or throttled:
                cooldown_count = cooldown_and_retry(
                    exc,
                    cooldown_seconds=cooldown_seconds,
                    cooldown_count=cooldown_count,
                    max_cooldowns=max_cooldowns,
                )
                continue
            LOG.warning(
                "Trendspyg attempt %d/%d failed for %s: %s",
                attempt + 1,
                max_retries,
                queries,
                exc,
            )
            attempt += 1
            if attempt >= max_retries:
                break
            if attempt < max_retries:
                time.sleep(min(60, 2 ** (attempt - 1) * 5) + delay_rng.random())

    if os.getenv("SERPAPI_API_KEY"):
        cached = read_cache("serpapi", queries)
        if cached is not None:
            return cached
        for attempt in range(max_retries):
            try:
                frame = request_serpapi(queries)
                if response_indicates_rate_limit(frame):
                    raise TrendsRateLimitError("SerpApi response indicated a rate limit.")
                save_cache("serpapi", queries, frame)
                time.sleep(delay_rng.uniform(5, 8))
                return frame
            except Exception as exc:
                denied, throttled = is_access_denied_or_throttled(exc)
                if isinstance(exc, TrendsRateLimitError):
                    throttled = True
                if denied or throttled:
                    cooldown_count = cooldown_and_retry(
                        exc,
                        cooldown_seconds=cooldown_seconds,
                        cooldown_count=cooldown_count,
                        max_cooldowns=max_cooldowns,
                    )
                    continue
                LOG.warning(
                    "SerpApi attempt %d/%d failed for %s: %s",
                    attempt + 1,
                    max_retries,
                    queries,
                    exc,
                )
                if attempt + 1 < max_retries:
                    time.sleep(min(60, 2**attempt * 5) + delay_rng.random())

    raise RuntimeError(f"Unable to fetch Trends data for {queries}; see log for request failures.")


def normalize_series(frame: pd.DataFrame, query: str) -> pd.Series:
    values = frame[query].copy()
    values.index = pd.to_datetime(values.index)
    # Complete the full weekly reporting period and make unavailable weeks explicit zeros.
    values = values.groupby(level=0).last().reindex(weekly_index(), fill_value=0)
    return pd.to_numeric(values, errors="coerce").fillna(0).clip(lower=0)


def record_missing_weeks(frame: pd.DataFrame, query: str) -> None:
    observed_weeks = set(pd.to_datetime(frame.index).normalize())
    MISSING_WEEK_DATES.update(set(weekly_index()) - observed_weeks)


def ratio_nonzero(series: pd.Series) -> float:
    if series.empty:
        return 0.0
    return float((series > 0).sum() / len(series))


def append_audit(run_id: str, record: dict[str, Any]) -> None:
    AUDIT_PATH.parent.mkdir(parents=True, exist_ok=True)
    needs_header = not AUDIT_PATH.exists() or AUDIT_PATH.stat().st_size == 0
    with AUDIT_PATH.open("a", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(
            output,
            fieldnames=[
                "run_id",
                "evaluated_at",
                "brand_name",
                "search_query",
                "status",
                "reason",
                "active_week_ratio",
            ],
        )
        if needs_header:
            writer.writeheader()
        writer.writerow(record)


def evaluate_brand(
    brand: str,
    *,
    run_id: str,
    delay_rng: random.Random,
    compulsory: bool,
    cooldown_seconds: int,
    max_cooldowns: int,
) -> tuple[pd.Series, float, str]:
    query = search_query(brand)
    frame = fetch_trends(
        [query],
        delay_rng=delay_rng,
        cooldown_seconds=cooldown_seconds,
        max_cooldowns=max_cooldowns,
    )
    series = normalize_series(frame, query)
    ratio = ratio_nonzero(series)
    if compulsory:
        status = "ACCEPTED"
        reason = (
            f"Compulsory brand; included regardless of coverage "
            f"(minimum required {MIN_NONZERO_RATIO:.2f})."
        )
    elif ratio >= MIN_NONZERO_RATIO:
        status = "ACCEPTED"
        reason = f"Coverage {ratio:.4f} meets minimum {MIN_NONZERO_RATIO:.2f}."
    else:
        status = "REJECTED"
        reason = f"Coverage {ratio:.4f} is below minimum {MIN_NONZERO_RATIO:.2f}."
    if status == "ACCEPTED":
        record_missing_weeks(frame, query)
    append_audit(
        run_id,
        {
            "run_id": run_id,
            "evaluated_at": datetime.now(timezone.utc).isoformat(),
            "brand_name": brand,
            "search_query": query,
            "status": status,
            "reason": reason,
            "active_week_ratio": f"{ratio:.6f}",
        },
    )
    return series, ratio, status


def choose_portfolio(
    master: pd.DataFrame,
    delay_rng: random.Random,
    *,
    cooldown_seconds: int,
    max_cooldowns: int,
) -> tuple[list[dict[str, Any]], dict[str, pd.Series], int]:
    required = {"brand_name"}
    if not required.issubset(master.columns):
        raise ValueError(f"{MASTER_PATH} must contain a brand_name column.")
    names = sorted(
        {normalize_brand(name) for name in master["brand_name"].dropna() if normalize_brand(name)}
    )
    missing = [brand for brand in COMPULSORY_BRANDS if brand not in names]
    if missing:
        raise ValueError(f"Required compulsory brands missing from source snapshot: {missing}")

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    selected: list[dict[str, Any]] = []
    series_by_brand: dict[str, pd.Series] = {}
    rejected = 0

    # Compulsory brands are evaluated and locked first, independent of coverage.
    for brand in COMPULSORY_BRANDS:
        series, ratio, _ = evaluate_brand(
            brand,
            run_id=run_id,
            delay_rng=delay_rng,
            compulsory=True,
            cooldown_seconds=cooldown_seconds,
            max_cooldowns=max_cooldowns,
        )
        selected.append(
            {
                "brand_name": brand,
                "search_query": search_query(brand),
                "is_compulsory": True,
                "nonzero_week_ratio": ratio,
            }
        )
        series_by_brand[brand] = series

    candidates = [brand for brand in names if brand not in COMPULSORY_BRANDS]
    random.Random(SEED).shuffle(candidates)
    evaluated = 0
    for brand in tqdm(candidates, desc="Evaluating brand coverage"):
        series, ratio, status = evaluate_brand(
            brand,
            run_id=run_id,
            delay_rng=delay_rng,
            compulsory=False,
            cooldown_seconds=cooldown_seconds,
            max_cooldowns=max_cooldowns,
        )
        evaluated += 1
        if status == "ACCEPTED":
            selected.append(
                {
                    "brand_name": brand,
                    "search_query": search_query(brand),
                    "is_compulsory": False,
                    "nonzero_week_ratio": ratio,
                }
            )
            series_by_brand[brand] = series
            if len(selected) == TARGET_COUNT:
                break
        else:
            rejected += 1

    if len(selected) != TARGET_COUNT:
        raise RuntimeError(
            f"Only {len(selected)} brands passed/qualified from {evaluated} candidates; "
            f"exactly {TARGET_COUNT} are required. See {AUDIT_PATH}."
        )
    return selected, series_by_brand, rejected


def request_matrix(
    selected: list[dict[str, Any]],
    individual_series: dict[str, pd.Series],
    delay_rng: random.Random,
    *,
    cooldown_seconds: int,
    max_cooldowns: int,
) -> pd.DataFrame:
    """Fetch anchor batches and map their series onto a Stanley-relative scale.

    A high-to-mid and mid-to-low overlap bridge avoids directly calibrating
    boutique terms against a potentially much larger Stanley search volume.
    """
    brands = [item["brand_name"] for item in selected]
    query_for = {item["brand_name"]: item["search_query"] for item in selected}
    high_anchor = "STANLEY"
    non_high = [brand for brand in brands if brand != high_anchor]

    # Compare each candidate to Stanley in the same request before choosing
    # intermediate anchors; individually scaled series cannot rank search volume.
    stanley_query = query_for[high_anchor]
    relative_peaks: dict[str, float] = {}
    for start in range(0, len(non_high), 4):
        batch_brands = non_high[start : start + 4]
        queries = [query_for[brand] for brand in batch_brands] + [stanley_query]
        frame = fetch_trends(
            queries,
            delay_rng=delay_rng,
            cooldown_seconds=cooldown_seconds,
            max_cooldowns=max_cooldowns,
        )
        stanley_peak = float(pd.to_numeric(frame[stanley_query], errors="coerce").fillna(0).max())
        if stanley_peak <= 0:
            raise RuntimeError("STANLEY has zero activity in an anchor pilot batch.")
        for brand in batch_brands:
            brand_peak = float(
                pd.to_numeric(frame[query_for[brand]], errors="coerce").fillna(0).max()
            )
            relative_peaks[brand] = brand_peak / stanley_peak

    positive = sorted(
        (brand for brand in non_high if relative_peaks[brand] > 0),
        key=lambda brand: (relative_peaks[brand], brand),
    )
    if len(positive) < 2:
        raise RuntimeError(
            "Could not identify distinct mid- and low-volume anchors alongside STANLEY. "
            "Review query overrides or try again with an approved Trends provider."
        )
    low_anchor = positive[0]
    mid_anchor = positive[len(positive) // 2]

    tier_for = {}
    ordered = sorted(
        non_high, key=lambda brand: (relative_peaks[brand], brand)
    ) + [high_anchor]
    third = max(1, len(ordered) // 3)
    for index, brand in enumerate(ordered):
        tier_for[brand] = "low" if index < third else "mid" if index < 2 * third else "high"
    tier_for[high_anchor] = "high"
    tier_for[mid_anchor] = "mid"
    tier_for[low_anchor] = "low"
    anchors = {"high": "STANLEY", "mid": mid_anchor, "low": low_anchor}

    def peak(frame: pd.DataFrame, query: str) -> float:
        return float(pd.to_numeric(frame[query], errors="coerce").fillna(0).max())

    # Calibrate each adjacent tier with a shared pair in the same Google request.
    bridge_frames: dict[str, pd.DataFrame] = {}
    for tier, lower_tier in (("high", "mid"), ("mid", "low")):
        pair = [query_for[anchors[tier]], query_for[anchors[lower_tier]]]
        bridge_frames[tier] = fetch_trends(
            pair,
            delay_rng=delay_rng,
            cooldown_seconds=cooldown_seconds,
            max_cooldowns=max_cooldowns,
        )
    high_mid = bridge_frames["high"]
    mid_low = bridge_frames["mid"]
    high_query = query_for["STANLEY"]
    mid_query = query_for[mid_anchor]
    low_query = query_for[low_anchor]
    high_peak = peak(high_mid, high_query)
    mid_peak_in_high = peak(high_mid, mid_query)
    mid_peak_in_low = peak(mid_low, mid_query)
    low_peak_in_mid = peak(mid_low, low_query)
    if min(high_peak, mid_peak_in_high, mid_peak_in_low, low_peak_in_mid) <= 0:
        raise RuntimeError("Anchor bridge has zero activity; cannot produce cross-brand normalization.")
    tier_scale = {
        "high": 1.0,
        "mid": mid_peak_in_high / high_peak,
        "low": (mid_peak_in_high / high_peak) * (low_peak_in_mid / mid_peak_in_low),
    }

    anchored: dict[str, pd.Series] = {
        "STANLEY": individual_series["STANLEY"].astype(float)
    }
    remaining = [brand for brand in brands if brand not in {"STANLEY", mid_anchor, low_anchor}]
    for tier in ("high", "mid", "low"):
        targets = [brand for brand in remaining if tier_for[brand] == tier]
        anchor_brand = anchors[tier]
        for start in range(0, len(targets), 4):
            batch_brands = targets[start : start + 4]
            queries = [query_for[brand] for brand in batch_brands]
            if query_for[anchor_brand] not in queries:
                queries.append(query_for[anchor_brand])
            frame = fetch_trends(
                queries,
                delay_rng=delay_rng,
                cooldown_seconds=cooldown_seconds,
                max_cooldowns=max_cooldowns,
            )
            anchor_peak = peak(frame, query_for[anchor_brand])
            if anchor_peak <= 0:
                raise RuntimeError(f"Anchor {anchor_brand} has zero activity in a calibration batch.")
            factor = 100.0 / anchor_peak * tier_scale[tier]
            for brand in batch_brands:
                query = query_for[brand]
                calibrated = normalize_series(frame, query).astype(float) * factor
                source = normalize_series(
                    pd.DataFrame({query: individual_series[brand]}), query
                )
                source_active = int(source.gt(0).sum())
                calibrated_active = int(calibrated.gt(0).sum())

                if calibrated_active < source_active:
                    best_series = calibrated
                    best_active = calibrated_active
                    best_tier = tier
                    fallback_anchors = [anchor_brand] + [
                        anchors[candidate_tier]
                        for candidate_tier in ("low", "mid", "high")
                        if anchors[candidate_tier] != anchor_brand
                    ]
                    for fallback_anchor in fallback_anchors:
                        fallback_tier = next(
                            candidate_tier
                            for candidate_tier, candidate_anchor in anchors.items()
                            if candidate_anchor == fallback_anchor
                        )
                        pair = fetch_trends(
                            [query, query_for[fallback_anchor]],
                            delay_rng=delay_rng,
                            cooldown_seconds=cooldown_seconds,
                            max_cooldowns=max_cooldowns,
                        )
                        pair_anchor_peak = peak(pair, query_for[fallback_anchor])
                        if pair_anchor_peak <= 0:
                            continue
                        pair_series = normalize_series(pair, query).astype(float)
                        pair_active = int(pair_series.gt(0).sum())
                        if pair_active > best_active:
                            best_series = pair_series * (
                                100.0 / pair_anchor_peak * tier_scale[fallback_tier]
                            )
                            best_active = pair_active
                            best_tier = fallback_tier
                        if best_active >= source_active:
                            break

                    if best_active > calibrated_active:
                        calibrated = best_series
                        LOG.info(
                            "Recovered %s with pairwise %s anchor (%d/%d active weeks; tier %s).",
                            brand,
                            anchors[best_tier],
                            best_active,
                            source_active,
                            best_tier,
                        )
                    elif calibrated_active == 0:
                        raise RuntimeError(
                            f"Could not preserve observed Google Trends activity for {brand} "
                            "with any anchor comparison."
                        )
                    else:
                        LOG.warning(
                            "%s retains %d/%d active weeks after pairwise anchor checks.",
                            brand,
                            calibrated_active,
                            source_active,
                        )
                anchored[brand] = calibrated

    # Anchors receive their own individually scaled series mapped by bridge ratios.
    anchored[mid_anchor] = individual_series[mid_anchor].astype(float) * tier_scale["mid"]
    anchored[low_anchor] = individual_series[low_anchor].astype(float) * tier_scale["low"]
    return pd.DataFrame({brand: anchored[brand] for brand in brands}, index=weekly_index())


def write_raw_outputs(
    selected: list[dict[str, Any]],
    series_by_brand: dict[str, pd.Series],
) -> tuple[int, list[str]]:
    PORTFOLIO_PATH.parent.mkdir(parents=True, exist_ok=True)
    portfolio = pd.DataFrame(selected)
    portfolio.to_csv(PORTFOLIO_PATH, index=False)
    raw = pd.DataFrame(
        {
            item["brand_name"]: series_by_brand[item["brand_name"]]
            for item in selected
        },
        index=weekly_index(),
    )
    raw.index.name = "week"
    raw.to_csv(RAW_PATH, index_label="week")
    missing_weeks = sorted(date.strftime("%Y-%m-%d") for date in MISSING_WEEK_DATES)
    return len(missing_weeks), missing_weeks


def write_anchored_output(anchored: pd.DataFrame) -> None:
    anchored.index.name = "week"
    anchored.to_csv(ANCHORED_PATH, index_label="week")


def validate_anchored_matrix(
    anchored: pd.DataFrame,
    individual_series: dict[str, pd.Series],
) -> None:
    """Reject anchor calibration that silently erases an observed source series."""
    erased = []
    for brand, source in individual_series.items():
        if brand not in anchored:
            erased.append(f"{brand} (missing output column)")
            continue
        source_values = pd.to_numeric(source, errors="coerce").fillna(0.0)
        anchored_values = pd.to_numeric(anchored[brand], errors="coerce").fillna(0.0)
        if (source_values > 0).any() and not (anchored_values > 0).any():
            erased.append(brand)
    if erased:
        raise ValueError(
            "Anchor calibration erased observed Google Trends series for: "
            f"{', '.join(erased)}. Review the anchor batches before publishing."
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--master", type=Path, default=MASTER_PATH)
    parser.add_argument(
        "--cooldown-seconds",
        type=int,
        default=0,
        help="Wait this long before retrying an HTTP 429 batch; zero fails fast.",
    )
    parser.add_argument("--max-cooldowns", type=int, default=15)
    parser.add_argument(
        "--skip-anchoring",
        action="store_true",
        help="Write the frozen portfolio and raw series from cache without anchor requests.",
    )
    args = parser.parse_args()
    if args.cooldown_seconds < 0 or args.max_cooldowns < 0:
        parser.error("--cooldown-seconds and --max-cooldowns must be non-negative.")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    load_dotenv()
    if not args.master.is_file():
        raise FileNotFoundError(f"Brand snapshot not found: {args.master}")

    master = pd.read_csv(args.master)
    delay_rng = random.Random(SEED)
    selected, series_by_brand, rejected = choose_portfolio(
        master,
        delay_rng,
        cooldown_seconds=args.cooldown_seconds,
        max_cooldowns=args.max_cooldowns,
    )
    missing_count, missing_weeks = write_raw_outputs(selected, series_by_brand)

    summary = pd.DataFrame(selected)[
        ["brand_name", "search_query", "is_compulsory", "nonzero_week_ratio"]
    ]
    print(summary.to_string(index=False))
    print(f"\nRejected candidates: {rejected}")
    print(f"Missing weeks: {missing_count}" + (f" ({', '.join(missing_weeks)})" if missing_weeks else ""))
    print(f"Saved: {PORTFOLIO_PATH}, {RAW_PATH}")
    if args.skip_anchoring:
        print("Anchored output not requested; it was not generated.")
        return
    anchored = request_matrix(
        selected,
        series_by_brand,
        delay_rng,
        cooldown_seconds=args.cooldown_seconds,
        max_cooldowns=args.max_cooldowns,
    )
    validate_anchored_matrix(anchored, series_by_brand)
    write_anchored_output(anchored)
    print(f"Saved: {ANCHORED_PATH}")


if __name__ == "__main__":
    main()
