"""Core library for the v2 Brand Momentum experiment.

Design (see METHOD_V2.md):

* Search signal: the *raw* per-brand Google Trends series (each brand on its own
  0-100 scale).  Momentum is defined as a relative change, so cross-brand
  anchoring is not needed and the four anchored series that calibration broke
  (VISTA ALEGRE, NUVOLE DI STOFFA, TITTOT, KRUG) remain usable.
* Target (quantitative, required by the course):

      y_h(t) = log1p(mean raw[t+1 .. t+h]) - log1p(mean raw[t-h+1 .. t])

  i.e. the log-ratio of next-h-week search interest to the last h weeks.
  exp(y) - 1 is the expected percentage change in search interest.
* Split: chronological 80/20 on weeks (128 train / 32 test for 160 weeks).
  A training sample at origin t is only used if its target window ends on or
  before the cutoff (t + h <= cutoff), so no test-period value enters training.
* Features at origin t use only weeks <= t.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

RAW_TRENDS_PATH = Path("data/processed/google_trends_3yr_raw.csv")
FEATURES_PATH = Path("data/processed/weekly_multimodal_features.parquet")
SEASON = 52

SEARCH_FEATURES = (
    "mom_4w",          # last 4w vs previous 4w (log ratio)
    "mom_8w",          # last 8w vs previous 8w
    "mom_12w",         # last 12w vs previous 12w
    "yoy_momentum",    # last year's realised momentum over the same future window
    "level_z",         # current 4w level vs the brand's trailing 52 weeks
    "volatility_12w",  # std of weekly log changes, last 12w
    "zero_share_12w",  # share of zero-interest weeks, last 12w (data sparsity)
)
ENGAGEMENT_FEATURES = (
    "soc_posts_8w",
    "soc_eng_rate_8w",
    "soc_eng_velocity_8w",
    "soc_posts_change",
    "soc_eng_change",
)
TEXT_FEATURES = ("soc_hype_8w", "soc_drift_8w")      # bge-m3 caption embeddings
IMAGE_FEATURES = ("soc_novelty_8w",)                  # SigLIP image embeddings
SOCIAL_FEATURES = ENGAGEMENT_FEATURES + TEXT_FEATURES + IMAGE_FEATURES

# Brand names that are also common words/other entities, so the Trends query
# measures more than the brand.  Kept in the panel but flagged in every output.
AMBIGUOUS_QUERIES: Dict[str, str] = {
    "CASE": "common English word ('case')",
    "JURA": "also a mountain range / Swiss canton",
    "USM": "also a university and other acronyms",
    "PBM": "also 'pharmacy benefit manager'",
}


def normalize_brand_name(value: object) -> str:
    text = re.sub(r"\s+NEW$", "", str(value).strip(), flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", text).upper()


# --------------------------------------------------------------------------- data
def load_raw_trends(path: Path = RAW_TRENDS_PATH) -> pd.DataFrame:
    """Return a weeks x brands frame of raw (per-brand 0-100) Trends interest."""
    frame = pd.read_csv(path)
    if "week" not in frame:
        raise ValueError(f"{path} must contain a 'week' column")
    frame["week"] = pd.to_datetime(frame["week"]).dt.normalize()
    frame = frame.set_index("week").sort_index()
    frame.columns = [normalize_brand_name(c) for c in frame.columns]
    if frame.index.has_duplicates or frame.columns.has_duplicates:
        raise ValueError("duplicate weeks or brands in Trends data")
    gaps = frame.index.to_series().diff().dropna().dt.days
    if not (gaps == 7).all():
        raise ValueError("Trends weeks must be consecutive")
    return frame.apply(pd.to_numeric, errors="coerce").fillna(0.0).clip(lower=0.0)


def load_social(path: Path = FEATURES_PATH) -> pd.DataFrame:
    """Load the weekly social feature panel (parquet, or CSV for portability)."""
    if not Path(path).is_file():
        raise FileNotFoundError(path)
    frame = pd.read_csv(path) if str(path).endswith(".csv") else pd.read_parquet(path)
    if isinstance(frame.index, pd.MultiIndex):
        frame = frame.reset_index()
    frame["week"] = pd.to_datetime(frame["week"]).dt.normalize()
    frame["brand_name"] = frame["brand_name"].map(normalize_brand_name)
    return frame


def social_coverage(social: pd.DataFrame) -> pd.DataFrame:
    """Per-brand count of weeks with at least one captured brand post."""
    out = (
        social.groupby("brand_name")
        .agg(active_weeks=("is_active_week", "sum"), posts=("post_count", "sum"))
        .astype(int)
    )
    first = social[social["is_active_week"] == 1].groupby("brand_name")["week"].min()
    out["first_active_week"] = first
    return out.sort_values("active_weeks", ascending=False)


# ------------------------------------------------------------------------ split
@dataclass(frozen=True)
class Split:
    cutoff_idx: int          # index of the last training week
    n_weeks: int
    horizon: int

    def train_origin(self, origin: np.ndarray) -> np.ndarray:
        return origin + self.horizon <= self.cutoff_idx

    def test_origin(self, origin: np.ndarray) -> np.ndarray:
        return (origin >= self.cutoff_idx) & (origin + self.horizon <= self.n_weeks - 1)


def make_split(n_weeks: int, horizon: int, train_frac: float = 0.8,
               holdout_weeks: Optional[int] = None) -> Split:
    if holdout_weeks is not None:
        cutoff = n_weeks - 1 - int(holdout_weeks)
    else:
        cutoff = int(round(n_weeks * train_frac)) - 1
    if not 0 < cutoff < n_weeks - horizon:
        raise ValueError("split leaves no test origins for this horizon")
    return Split(cutoff_idx=cutoff, n_weeks=n_weeks, horizon=horizon)


# --------------------------------------------------------------------- features
def _window_log_mean(raw: np.ndarray, end: int, length: int) -> np.ndarray:
    """log1p(mean(raw[end-length+1 .. end])) for every brand (columns)."""
    return np.log1p(raw[end - length + 1 : end + 1].mean(axis=0))


def min_origin(horizon: int) -> int:
    return max(SEASON + horizon - 1, 23)


def build_samples(
    trends: pd.DataFrame,
    horizon: int,
    stats_end_idx: int,
    social: Optional[pd.DataFrame] = None,
) -> pd.DataFrame:
    """One row per (brand, origin week) with features and the target.

    Every feature at origin t uses weeks <= t only (level_z is relative to the
    brand's trailing 52 weeks).  ``stats_end_idx`` is kept for API stability and
    documents the cutoff the caller is working with.
    """
    raw = trends.to_numpy(dtype=float)
    weeks = trends.index
    brands = list(trends.columns)
    n_weeks, n_brands = raw.shape
    logs = np.log1p(raw)

    soc = _social_arrays(social, weeks, brands) if social is not None else None
    rows: List[dict] = []
    for t in range(min_origin(horizon), n_weeks):
        feats = {
            "mom_4w": _window_log_mean(raw, t, 4) - _window_log_mean(raw, t - 4, 4),
            "mom_8w": _window_log_mean(raw, t, 8) - _window_log_mean(raw, t - 8, 8),
            "mom_12w": _window_log_mean(raw, t, 12) - _window_log_mean(raw, t - 12, 12),
            "yoy_momentum": _window_log_mean(raw, t - SEASON + horizon, horizon)
            - _window_log_mean(raw, t - SEASON, horizon),
            "level_z": _trailing_z(logs, raw, t),
            "volatility_12w": np.diff(logs[t - 12 : t + 1], axis=0).std(axis=0),
            "zero_share_12w": (raw[t - 11 : t + 1] <= 0).mean(axis=0),
        }
        if soc is not None:
            feats.update(_social_features_at(soc, t))
        past = _window_log_mean(raw, t, horizon)
        if t + horizon <= n_weeks - 1:
            target = _window_log_mean(raw, t + horizon, horizon) - past
        else:
            target = np.full(n_brands, np.nan)
        for b, brand in enumerate(brands):
            row = {"brand_name": brand, "origin_idx": t, "origin_week": weeks[t],
                   "target": float(target[b])}
            row.update({k: float(v[b]) for k, v in feats.items()})
            rows.append(row)
    out = pd.DataFrame(rows)
    out["ambiguous_query"] = out["brand_name"].isin(AMBIGUOUS_QUERIES).astype(int)
    return out


def _trailing_z(logs: np.ndarray, raw: np.ndarray, t: int) -> np.ndarray:
    """Current 4-week level vs the brand's own trailing 52 weeks (past-only)."""
    window = logs[t - SEASON + 1 : t + 1]
    sd = window.std(axis=0)
    return (_window_log_mean(raw, t, 4) - window.mean(axis=0)) / np.where(sd < 1e-8, 1.0, sd)


def _social_arrays(social: pd.DataFrame, weeks: pd.Index, brands: Sequence[str]):
    cols = ["post_count", "engagement_rate", "engagement_velocity", "nlp_hype_score",
            "nlp_semantic_drift", "visual_novelty_score", "is_active_week"]
    out = {}
    for col in cols:
        wide = social.pivot_table(index="week", columns="brand_name", values=col,
                                  aggfunc="first")
        wide = wide.reindex(index=weeks, columns=list(brands))
        out[col] = wide.apply(pd.to_numeric, errors="coerce").fillna(0.0).to_numpy(float)
    return out


def _masked_mean(values: np.ndarray, active: np.ndarray) -> np.ndarray:
    count = active.sum(axis=0)
    total = (values * active).sum(axis=0)
    return np.where(count > 0, total / np.maximum(count, 1), 0.0)


def _social_features_at(soc: Dict[str, np.ndarray], t: int) -> Dict[str, np.ndarray]:
    w8 = slice(t - 7, t + 1)
    last4, prev4 = slice(t - 3, t + 1), slice(t - 7, t - 3)
    active = soc["is_active_week"]
    posts = soc["post_count"]
    eng = soc["engagement_rate"]
    return {
        "soc_active_share_8w": active[w8].mean(axis=0),
        "soc_posts_8w": np.log1p(posts[w8].sum(axis=0)),
        "soc_eng_rate_8w": _masked_mean(eng[w8], active[w8]),
        "soc_eng_velocity_8w": _masked_mean(
            np.clip(soc["engagement_velocity"][w8], -5, 5), active[w8]),
        "soc_posts_change": np.log1p(posts[last4].sum(axis=0))
        - np.log1p(posts[prev4].sum(axis=0)),
        "soc_eng_change": _masked_mean(eng[last4], active[last4])
        - _masked_mean(eng[prev4], active[prev4]),
        "soc_hype_8w": _masked_mean(soc["nlp_hype_score"][w8], active[w8]),
        "soc_drift_8w": _masked_mean(soc["nlp_semantic_drift"][w8], active[w8]),
        "soc_novelty_8w": _masked_mean(soc["visual_novelty_score"][w8], active[w8]),
    }


# ---------------------------------------------------------------------- metrics
def safe_spearman(a: Iterable[float], b: Iterable[float]) -> float:
    a, b = np.asarray(list(a), float), np.asarray(list(b), float)
    if len(a) < 3 or np.std(a) < 1e-12 or np.std(b) < 1e-12:
        return np.nan
    return float(spearmanr(a, b).statistic)


def ndcg_at_k(actual: np.ndarray, predicted: np.ndarray, k: int = 10) -> float:
    """NDCG@k with rank-based graded relevance.

    Relevance is the brand's percentile rank of *actual* momentum within the week
    (best = 1, worst = 0).  Using ranks rather than raw values (the old code used
    2**value) stops one large-scale series from dominating every week, which is
    why the previous implementation reported 1.0 for every model.
    """
    actual, predicted = np.asarray(actual, float), np.asarray(predicted, float)
    n = len(actual)
    if n < 2 or np.std(predicted) < 1e-12:  # a constant forecast has no ranking
        return np.nan
    rel = pd.Series(actual).rank(method="average").to_numpy()
    rel = (rel - 1) / (n - 1)
    k = min(k, n)
    disc = 1.0 / np.log2(np.arange(2, k + 2))
    pred_order = np.lexsort((np.arange(n), -predicted))[:k]
    ideal_order = np.argsort(-rel, kind="stable")[:k]
    ideal = float((rel[ideal_order] * disc).sum())
    return float((rel[pred_order] * disc).sum() / ideal) if ideal > 0 else np.nan


def precision_at_k(actual: np.ndarray, predicted: np.ndarray, k: int = 5) -> float:
    actual, predicted = np.asarray(actual, float), np.asarray(predicted, float)
    if np.std(predicted) < 1e-12:
        return np.nan
    k = min(k, len(actual))
    top_a = set(np.argsort(-actual, kind="stable")[:k])
    top_p = set(np.argsort(-predicted, kind="stable")[:k])
    return len(top_a & top_p) / k


DIRECTION_EPS = 0.02  # |log change| below ~2% counts as "no movement"


def direction_accuracy(actual: np.ndarray, predicted: np.ndarray) -> float:
    actual, predicted = np.asarray(actual, float), np.asarray(predicted, float)
    moved = np.abs(actual) > DIRECTION_EPS
    if not moved.any() or np.all(np.abs(predicted) < 1e-12):
        return np.nan
    return float(np.mean(np.sign(actual[moved]) == np.sign(predicted[moved])))


def per_week_metrics(frame: pd.DataFrame, pred_col: str = "prediction") -> pd.DataFrame:
    """Cross-sectional ranking metrics for each test origin week."""
    rows = []
    for origin, g in frame.groupby("origin_idx"):
        a, p = g["target"].to_numpy(), g[pred_col].to_numpy()
        rows.append({
            "origin_idx": origin,
            "spearman": safe_spearman(a, p),
            "ndcg_at_10": ndcg_at_k(a, p, 10),
            "precision_at_5": precision_at_k(a, p, 5),
        })
    return pd.DataFrame(rows)


def summarise(frame: pd.DataFrame, pred_col: str = "prediction") -> Dict[str, float]:
    weekly = per_week_metrics(frame, pred_col)
    a, p = frame["target"].to_numpy(), frame[pred_col].to_numpy()
    return {
        "spearman_mean": float(weekly["spearman"].mean()),
        "ndcg_at_10_mean": float(weekly["ndcg_at_10"].mean()),
        "precision_at_5_mean": float(weekly["precision_at_5"].mean()),
        "direction_accuracy": direction_accuracy(a, p),
        "mae": float(np.mean(np.abs(a - p))),
        "n_test_origins": int(frame["origin_idx"].nunique()),
        "n_test_rows": int(len(frame)),
    }


def block_bootstrap_diff(
    weekly_a: pd.Series, weekly_b: pd.Series, block: int, n_boot: int = 2000,
    seed: int = 42,
) -> Dict[str, float]:
    """Circular block bootstrap CI for mean(a - b) over test weeks.

    Targets of neighbouring origins overlap (h-week windows), so weeks are
    resampled in blocks of length ``block`` to respect the autocorrelation.
    """
    diff = (weekly_a - weekly_b).dropna().to_numpy()
    n = len(diff)
    if n < 2:
        return {"diff": np.nan, "ci_low": np.nan, "ci_high": np.nan, "p_le_0": np.nan}
    block = max(1, min(block, n))
    rng = np.random.default_rng(seed)
    n_blocks = int(np.ceil(n / block))
    offsets = np.arange(block)
    means = np.empty(n_boot)
    for i in range(n_boot):
        # circular blocks: every week is equally likely to be drawn
        starts = rng.integers(0, n, n_blocks)
        idx = ((starts[:, None] + offsets[None, :]) % n).reshape(-1)[:n]
        means[i] = diff[idx].mean()
    return {
        "diff": float(diff.mean()),
        "ci_low": float(np.quantile(means, 0.025)),
        "ci_high": float(np.quantile(means, 0.975)),
        "p_le_0": float(np.mean(means <= 0)),
    }


# -------------------------------------------------------------------- CUSUM
def cusum_change_points(x: np.ndarray, fit_len: int, k: float = 0.5,
                        h: float = 4.0) -> np.ndarray:
    """Two-sided standardised CUSUM; returns +1 / -1 at upward / downward alarms.

    Applied to a brand's 4-week search momentum series, so an alarm marks the
    week a sustained acceleration / deceleration in traction is detected.
    Mean and scale come from the first ``fit_len`` points only.
    """
    x = np.nan_to_num(np.asarray(x, float))
    base = x[:fit_len]
    mu, sd = base.mean(), base.std()
    sd = sd if sd > 1e-8 else 1.0
    z = (x - mu) / sd
    pos = neg = 0.0
    flags = np.zeros(len(x), dtype=int)
    for i, v in enumerate(z):
        pos = max(0.0, pos + v - k)
        neg = min(0.0, neg + v + k)
        if pos > h:
            flags[i], pos, neg = 1, 0.0, 0.0
        elif neg < -h:
            flags[i], pos, neg = -1, 0.0, 0.0
    return flags
