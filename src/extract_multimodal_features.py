#!/usr/bin/env python3
"""Extract weekly engagement, caption, and product-image features for each brand."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import random
import shutil
import subprocess
import time
from io import BytesIO
from pathlib import Path
from typing import Any

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

import numpy as np
import pandas as pd
import requests
from PIL import Image

POSTS_PATH = Path("data/processed/brand_posts_clean.parquet")
TRENDS_PATH = Path("data/processed/google_trends_3yr_raw.csv")
OUTPUT_PATH = Path("data/processed/weekly_multimodal_features.parquet")
IMAGE_CACHE_DIR = Path("data/raw/img_cache")
TEXT_MODEL_NAME = "BAAI/bge-m3"
TEXT_MODEL_REVISION = "refs/pr/130"
VISION_MODEL_NAME = "google/siglip-base-patch16-224"
INTENT_PHRASES = [
    "limited edition collaboration drop",
    "sold out restock alert",
    "viral collector item must have",
    "exclusive pop-up store launch",
]
LOG = logging.getLogger("extract_multimodal_features")
FEATURE_COLUMNS = [
    "post_count",
    "total_likes",
    "total_comments",
    "engagement_rate",
    "engagement_velocity",
    "nlp_hype_score",
    "nlp_semantic_drift",
    "visual_novelty_score",
    "followers_count",
    "followers_observed",
    "likes_observed_count",
    "comments_observed_count",
    "is_active_week",
]


def select_device(torch: Any) -> str:
    if torch.cuda.is_available():
        return "cuda"
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def normalize_brand_name(value: object) -> str:
    import re

    return re.sub(
        r"\s+",
        " ",
        re.sub(r"\s+NEW$", "", str(value).strip(), flags=re.IGNORECASE),
    ).upper()


def cosine_distance(left: np.ndarray, right: np.ndarray) -> float:
    left_norm = float(np.linalg.norm(left))
    right_norm = float(np.linalg.norm(right))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    similarity = float(np.dot(left, right) / (left_norm * right_norm))
    return float(np.clip(1.0 - similarity, 0.0, 2.0))


def weekly_centroid_distance(
    weekly_vectors: dict[pd.Timestamp, np.ndarray],
    weeks: pd.DatetimeIndex,
    *,
    window: int = 12,
) -> dict[pd.Timestamp, float]:
    distances: dict[pd.Timestamp, float] = {}
    for position, week in enumerate(weeks):
        current = weekly_vectors.get(week)
        history = [
            weekly_vectors[prior]
            for prior in weeks[max(0, position - window) : position]
            if prior in weekly_vectors
        ]
        if current is None or not history:
            distances[week] = 0.0
            continue
        distances[week] = cosine_distance(current, np.mean(history, axis=0))
    return distances


def empty_feature_frame(brands: list[str], weeks: pd.DatetimeIndex) -> pd.DataFrame:
    index = pd.MultiIndex.from_product([weeks, brands], names=["week", "brand_name"])
    frame = pd.DataFrame(0.0, index=index, columns=FEATURE_COLUMNS)
    frame["post_count"] = frame["post_count"].astype("int64")
    frame["followers_observed"] = frame["followers_observed"].astype("int8")
    frame["likes_observed_count"] = frame["likes_observed_count"].astype("int64")
    frame["comments_observed_count"] = frame["comments_observed_count"].astype("int64")
    frame["is_active_week"] = frame["is_active_week"].astype("int8")
    return frame


def weekly_dates_from_trends(path: Path = TRENDS_PATH) -> tuple[pd.DatetimeIndex, list[str]]:
    trends = pd.read_csv(path, usecols=["week"])
    weeks = pd.DatetimeIndex(pd.to_datetime(trends["week"], errors="raise"))
    if len(weeks) != 160 or weeks.has_duplicates or not weeks.is_monotonic_increasing:
        raise ValueError(f"{path} must contain exactly 160 unique, sorted weekly dates.")
    data = pd.read_csv(path, nrows=0)
    brands = [normalize_brand_name(column) for column in data.columns if column != "week"]
    if len(brands) != 30:
        raise ValueError(f"{path} must contain exactly 30 brand series, found {len(brands)}.")
    if len(set(brands)) != len(brands):
        raise ValueError(f"{path} contains duplicate brand names after normalization.")
    weeks.name = "week"
    return weeks, brands


def prepare_engagement(
    posts: pd.DataFrame, brands: list[str], weeks: pd.DatetimeIndex
) -> pd.DataFrame:
    frame = empty_feature_frame(brands, weeks)
    if posts.empty:
        return frame

    required = {
        "brand_name",
        "timestamp",
        "like_count",
        "comments_count",
        "followers_count",
    }
    if missing := required - set(posts.columns):
        raise ValueError(f"{POSTS_PATH} is missing columns: {sorted(missing)}")
    valid = posts.copy()
    valid["timestamp"] = pd.to_datetime(valid["timestamp"], utc=True, errors="coerce")
    valid = valid.dropna(subset=["timestamp"])
    valid["week"] = (
        valid["timestamp"]
        .dt.tz_convert("UTC")
        .dt.tz_localize(None)
        .dt.to_period("W-SUN")
        .dt.end_time
        .dt.normalize()
    )
    valid = valid[valid["brand_name"].isin(brands) & valid["week"].isin(weeks)]
    for column in ("like_count", "comments_count", "followers_count"):
        valid[column] = pd.to_numeric(valid[column], errors="coerce")

    for (week, brand), group in valid.groupby(["week", "brand_name"], sort=False):
        key = (week, brand)
        frame.loc[key, "post_count"] = len(group)
        likes = group["like_count"].dropna()
        comments = group["comments_count"].dropna()
        followers = group["followers_count"].dropna()
        frame.loc[key, "total_likes"] = likes.sum() if not likes.empty else 0.0
        frame.loc[key, "total_comments"] = comments.sum() if not comments.empty else 0.0
        frame.loc[key, "likes_observed_count"] = len(likes)
        frame.loc[key, "comments_observed_count"] = len(comments)
        frame.loc[key, "followers_count"] = followers.iloc[-1] if not followers.empty else 0.0
        if not followers.empty:
            frame.loc[key, "followers_observed"] = 1
            denominator = max(float(frame.loc[key, "followers_count"]), 1.0)
            frame.loc[key, "engagement_rate"] = (
                float(frame.loc[key, "total_likes"])
                + 2.0 * float(frame.loc[key, "total_comments"])
            ) / denominator
        frame.loc[key, "is_active_week"] = 1

    for brand in brands:
        brand_index = pd.IndexSlice[:, brand]
        rate = frame.loc[brand_index, "engagement_rate"]
        velocity = rate.pct_change(periods=4, fill_method=None)
        frame.loc[brand_index, "engagement_velocity"] = (
            velocity.replace([np.inf, -np.inf], np.nan).fillna(0.0).to_numpy()
        )
    return frame


def download_image(
    url: str,
    *,
    cache_dir: Path = IMAGE_CACHE_DIR,
    session: requests.Session | None = None,
    rng: random.Random | None = None,
    timeout: float = 30,
    max_bytes: int = 15_000_000,
    pace: bool = True,
    offline_cache: bool = False,
) -> Path | None:
    """Cache a public HTTPS thumbnail; expired or unavailable URLs are skipped."""
    if not url.startswith("https://"):
        return None
    cache_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
    path = cache_dir / f"{digest}.img"
    video_frame_path = cache_dir / f"{digest}.jpg"
    is_mp4 = url.split("?", 1)[0].lower().endswith(".mp4")
    if is_mp4 and video_frame_path.is_file():
        return video_frame_path
    if path.is_file():
        return path
    if offline_cache or is_mp4:
        return None
    client = session or requests.Session()
    delay_rng = rng or random.Random()
    try:
        with client.get(url, timeout=timeout, stream=True) as response:
            response.raise_for_status()
            content_type = response.headers.get("Content-Type", "").lower()
            if not content_type.startswith("image/"):
                return None
            content = bytearray()
            for chunk in response.iter_content(chunk_size=64 * 1024):
                content.extend(chunk)
                if len(content) > max_bytes:
                    LOG.warning("Skipping oversized public thumbnail.")
                    return None
        with Image.open(BytesIO(content)) as image:
            image.verify()
        path.write_bytes(content)
        return path
    except (requests.RequestException, OSError, ValueError) as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        LOG.info(
            "Skipping unavailable or expired public thumbnail (%s%s).",
            type(exc).__name__,
            f", HTTP {status}" if status is not None else "",
        )
        return None
    finally:
        if session is None:
            client.close()
        if pace:
            time.sleep(delay_rng.uniform(4, 9))


def extract_video_first_frame(
    url: str,
    *,
    cache_dir: Path,
    session: requests.Session,
    timeout: float = 60,
    max_bytes: int = 100_000_000,
) -> Path | None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or not url.startswith("https://"):
        return None
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
    path = cache_dir / f"{digest}.jpg"
    if path.is_file():
        return path
    try:
        with session.get(url, timeout=timeout, stream=True) as response:
            response.raise_for_status()
            content = bytearray()
            for chunk in response.iter_content(chunk_size=256 * 1024):
                content.extend(chunk)
                if len(content) > max_bytes:
                    LOG.warning("Skipping oversized public video.")
                    return None
        decoded = subprocess.run(
            [
                ffmpeg,
                "-nostdin",
                "-v",
                "error",
                "-i",
                "pipe:0",
                "-ss",
                "1",
                "-frames:v",
                "1",
                "-f",
                "image2",
                "pipe:1",
            ],
            input=bytes(content),
            capture_output=True,
            check=False,
            timeout=30,
        )
        if decoded.returncode != 0 or not decoded.stdout:
            LOG.info("Could not decode a cached public video frame.")
            return None
        with Image.open(BytesIO(decoded.stdout)) as image:
            image.convert("RGB").save(path, format="JPEG")
        return path
    except (requests.RequestException, OSError, subprocess.SubprocessError, ValueError) as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        LOG.info(
            "Skipping unavailable public video (%s%s).",
            type(exc).__name__,
            f", HTTP {status}" if status is not None else "",
        )
        return None


def cache_existing_media(cache_dir: Path = Path("data/raw/ig_cache")) -> tuple[int, int]:
    IMAGE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cached = 0
    skipped = 0
    seen_urls: set[str] = set()
    with requests.Session() as session:
        for path in sorted(cache_dir.glob("*.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                LOG.warning("Skipping invalid Instagram cache file: %s", path.name)
                skipped += 1
                continue
            if not isinstance(payload, dict):
                LOG.warning("Skipping invalid Instagram cache structure: %s", path.name)
                skipped += 1
                continue
            brand = normalize_brand_name(payload.get("brand_name") or path.stem)
            posts = payload.get("posts", [])
            if not isinstance(posts, list):
                LOG.warning("Skipping cache without post records: %s", path.name)
                skipped += 1
                continue
            for post in posts:
                if not isinstance(post, dict):
                    continue
                url = str(post.get("media_url") or post.get("thumbnail_url") or "").strip()
                if not url.startswith("https://") or url in seen_urls:
                    continue
                seen_urls.add(url)
                media_type = str(post.get("media_type") or "").upper()
                if url.split("?", 1)[0].lower().endswith(".mp4"):
                    result = extract_video_first_frame(
                        url, cache_dir=IMAGE_CACHE_DIR, session=session
                    )
                else:
                    result = download_image(
                        url, cache_dir=IMAGE_CACHE_DIR, session=session, pace=False
                    )
                if result:
                    cached += 1
                else:
                    skipped += 1
                time.sleep(0.2)
            LOG.info("Processed cached media for %s.", brand)
    return cached, skipped


def compute_text_features(
    posts: pd.DataFrame,
    brands: list[str],
    weeks: pd.DatetimeIndex,
    *,
    device: str,
) -> tuple[dict[tuple[pd.Timestamp, str], float], dict[tuple[pd.Timestamp, str], float]]:
    from sentence_transformers import SentenceTransformer
    from sklearn.metrics.pairwise import cosine_similarity

    result_hype: dict[tuple[pd.Timestamp, str], float] = {}
    result_drift: dict[tuple[pd.Timestamp, str], float] = {}
    if posts.empty or "caption" not in posts:
        return result_hype, result_drift

    records = posts.copy()
    records["timestamp"] = pd.to_datetime(records["timestamp"], utc=True, errors="coerce")
    records["week"] = (
        records["timestamp"]
        .dt.tz_convert("UTC")
        .dt.tz_localize(None)
        .dt.to_period("W-SUN")
        .dt.end_time
        .dt.normalize()
    )
    records = records[
        records["brand_name"].isin(brands)
        & records["week"].isin(weeks)
        & records["caption"].fillna("").astype(str).str.strip().ne("")
    ]
    if records.empty:
        return result_hype, result_drift

    model = SentenceTransformer(
        TEXT_MODEL_NAME,
        device=device,
        revision=TEXT_MODEL_REVISION,
        model_kwargs={"use_safetensors": True},
    )
    anchors = model.encode(
        INTENT_PHRASES,
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    for brand, group in records.groupby("brand_name", sort=False):
        captions = group["caption"].astype(str).tolist()
        embeddings = model.encode(
            captions,
            batch_size=32,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
            similarities = cosine_similarity(embeddings, anchors).mean(axis=1)
        similarities = np.nan_to_num(similarities, nan=0.0, posinf=0.0, neginf=0.0)
        group = group.assign(_position=np.arange(len(group)), _hype=similarities)
        vectors: dict[pd.Timestamp, np.ndarray] = {}
        for week, week_group in group.groupby("week", sort=False):
            week_embedding = embeddings[week_group["_position"].to_numpy()].mean(axis=0)
            vectors[pd.Timestamp(week)] = week_embedding
            result_hype[(pd.Timestamp(week), brand)] = float(week_group["_hype"].mean())
        for week, distance in weekly_centroid_distance(vectors, weeks).items():
            result_drift[(week, brand)] = distance
    return result_hype, result_drift


def compute_visual_features(
    posts: pd.DataFrame,
    brands: list[str],
    weeks: pd.DatetimeIndex,
    *,
    device: str,
    rng: random.Random,
    offline_cache: bool = False,
) -> dict[tuple[pd.Timestamp, str], float]:
    import torch
    from transformers import AutoModel, AutoProcessor
    result: dict[tuple[pd.Timestamp, str], float] = {}
    if posts.empty or "media_url" not in posts:
        return result
    records = posts.copy()
    records["timestamp"] = pd.to_datetime(records["timestamp"], utc=True, errors="coerce")
    records["week"] = (
        records["timestamp"]
        .dt.tz_convert("UTC")
        .dt.tz_localize(None)
        .dt.to_period("W-SUN")
        .dt.end_time
        .dt.normalize()
    )
    records = records[
        records["brand_name"].isin(brands)
        & records["week"].isin(weeks)
        & records["media_url"].fillna("").astype(str).str.startswith("https://")
    ]
    if records.empty:
        return result

    processor = AutoProcessor.from_pretrained(VISION_MODEL_NAME)
    model = AutoModel.from_pretrained(VISION_MODEL_NAME, use_safetensors=True).to(device)
    model.eval()
    with requests.Session() as session, torch.inference_mode():
        for brand, group in records.groupby("brand_name", sort=False):
            image_paths: list[tuple[pd.Timestamp, Path]] = []
            for row in group.itertuples(index=False):
                path = download_image(
                    row.media_url,
                    session=session,
                    rng=rng,
                    offline_cache=offline_cache,
                )
                if path is not None:
                    image_paths.append((pd.Timestamp(row.week), path))
            weekly_vectors: dict[pd.Timestamp, list[np.ndarray]] = {}
            for start in range(0, len(image_paths), 16):
                batch = image_paths[start : start + 16]
                images = []
                readable = []
                for week, path in batch:
                    try:
                        with Image.open(path) as image:
                            images.append(image.convert("RGB"))
                            readable.append(week)
                    except (OSError, ValueError):
                        LOG.warning("Skipping unreadable cached thumbnail.")
                if not images:
                    continue
                inputs = processor(images=images, return_tensors="pt")
                pixel_values = inputs["pixel_values"].to(device)
                vectors = model.get_image_features(pixel_values=pixel_values)
                vectors = torch.nn.functional.normalize(vectors.float(), dim=-1)
                vectors_np = vectors.cpu().numpy()
                for week, vector in zip(readable, vectors_np):
                    weekly_vectors.setdefault(week, []).append(vector)
            averaged_vectors = {
                week: np.mean(vectors, axis=0)
                for week, vectors in weekly_vectors.items()
            }
            for week, distance in weekly_centroid_distance(averaged_vectors, weeks).items():
                result[(week, brand)] = distance
    return result


def build_feature_frame(
    posts: pd.DataFrame,
    brands: list[str],
    weeks: pd.DatetimeIndex,
    *,
    device: str,
    use_models: bool = True,
    offline_cache: bool = False,
) -> pd.DataFrame:
    features = prepare_engagement(posts, brands, weeks)
    if use_models and not posts.empty:
        hype, drift = compute_text_features(posts, brands, weeks, device=device)
        visual = compute_visual_features(
            posts,
            brands,
            weeks,
            device=device,
            rng=random.Random(42),
            offline_cache=offline_cache,
        )
        for key, value in hype.items():
            features.loc[key, "nlp_hype_score"] = value
        for key, value in drift.items():
            features.loc[key, "nlp_semantic_drift"] = value
        for key, value in visual.items():
            features.loc[key, "visual_novelty_score"] = value
    features = features.replace([np.inf, -np.inf], np.nan).fillna(0.0)
    if features.isna().any().any():
        raise RuntimeError("Feature assembly unexpectedly produced null values.")
    return features.sort_index()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--posts", type=Path, default=POSTS_PATH)
    parser.add_argument("--trends", type=Path, default=TRENDS_PATH)
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    parser.add_argument(
        "--skip-models",
        action="store_true",
        help="Smoke-test engagement/alignment only; NLP and vision features remain zero.",
    )
    parser.add_argument(
        "--cache-images-only",
        action="store_true",
        help="Save media from existing Instagram cache JSON files without calling Meta.",
    )
    parser.add_argument(
        "--offline-cache",
        action="store_true",
        help="Use only already-cached local thumbnails without network requests.",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.cache_images_only:
        cached, skipped = cache_existing_media()
        print(
            f"Cached {cached} public media files; skipped {skipped}. "
            f"No Meta API calls were made."
        )
        return
    if not args.posts.is_file():
        raise FileNotFoundError(f"Clean Instagram posts not found: {args.posts}")
    weeks, brands = weekly_dates_from_trends(args.trends)
    posts = pd.read_parquet(args.posts)
    if "brand_name" in posts:
        posts["brand_name"] = posts["brand_name"].map(normalize_brand_name)
    import torch

    device = select_device(torch)
    LOG.info("Using %s for pretrained feature extraction", device)
    features = build_feature_frame(
        posts,
        brands,
        weeks,
        device=device,
        use_models=not args.skip_models,
        offline_cache=args.offline_cache,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    features.to_parquet(args.output, index=True)
    print(
        f"Saved {len(features)} aligned weekly brand feature rows "
        f"({len(weeks)} weeks x {len(brands)} brands) to {args.output}"
    )


if __name__ == "__main__":
    main()
