"""Step 2 — feature engineering for the Trends-only BMI.

Design principles
-----------------
* Every transform is **causal**: the value at week *t* uses only weeks <= *t*.
* Raw levels are never compared across brands (all 30 series are self-normalised
  to their own 100). Cross-brand comparison happens only through **percentile
  ranks** computed within each week.
* Sparse brands are smoothed, not imputed. Undefined growth rates become 0 and
  are accompanied by the brand's data-quality tier.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import config, io


# --------------------------------------------------------------------------
# Signal helpers
# --------------------------------------------------------------------------
def smooth_series(s: pd.Series) -> pd.Series:
    """3-week rolling median (despike) followed by 4-week rolling mean."""
    med = s.rolling(config.SMOOTH_MEDIAN_WINDOW, min_periods=1).median()
    return med.rolling(config.SMOOTH_MEAN_WINDOW, min_periods=1).mean()


def expanding_pct_rank(s: pd.Series, min_periods: int = config.MIN_HISTORY_FOR_PERCENTILE) -> pd.Series:
    """Percentile of the current value within its own history up to *t* (0-100)."""
    vals = s.to_numpy(dtype=float)
    out = np.full(len(vals), np.nan)
    for t in range(len(vals)):
        if t + 1 >= min_periods and np.isfinite(vals[t]):
            hist = vals[: t + 1]
            hist = hist[np.isfinite(hist)]
            if len(hist) >= min_periods:
                out[t] = float((hist <= vals[t]).mean() * 100.0)
    return pd.Series(out, index=s.index)


def expanding_robust_z(s: pd.Series, min_periods: int = config.MIN_HISTORY_FOR_PERCENTILE) -> pd.Series:
    """Robust z-score against the expanding median / MAD of the brand's history."""
    vals = s.to_numpy(dtype=float)
    out = np.full(len(vals), np.nan)
    for t in range(len(vals)):
        if t + 1 >= min_periods and np.isfinite(vals[t]):
            hist = vals[: t + 1]
            hist = hist[np.isfinite(hist)]
            if len(hist) >= min_periods:
                med = np.median(hist)
                mad = np.median(np.abs(hist - med))
                scale = 1.4826 * mad
                if scale <= 1e-9:
                    scale = np.std(hist, ddof=1)
                if scale > 1e-9:
                    out[t] = (vals[t] - med) / scale
    return pd.Series(out, index=s.index)


def _slope(y: np.ndarray) -> float:
    if len(y) < 2 or not np.isfinite(y).all():
        return np.nan
    return float(np.polyfit(np.arange(len(y), dtype=float), y, 1)[0])


def _safe_div(num: pd.Series, den: pd.Series) -> pd.Series:
    den = den.where(den.abs() > 1e-9)
    return (num / den).replace([np.inf, -np.inf], np.nan)


# --------------------------------------------------------------------------
# Per-brand features
# --------------------------------------------------------------------------
def brand_features(x: pd.Series, tier: str) -> pd.DataFrame:
    x = x.astype(float)
    sm = smooth_series(x)

    vel = sm - sm.shift(config.VELOCITY_WINDOW)
    growth = _safe_div(vel, sm.shift(config.VELOCITY_WINDOW)).clip(-1.0, 3.0)
    accel_1 = vel.diff()
    accel_4 = vel.diff(config.ACCEL_WINDOW)
    slope_4 = sm.rolling(4, min_periods=2).apply(_slope, raw=True)

    prev4 = sm.shift(4).rolling(4, min_periods=1).mean()
    momentum_ratio = (_safe_div(sm.rolling(4, min_periods=1).mean(), prev4) - 1.0).clip(-1.0, 3.0)

    df = pd.DataFrame(index=x.index)
    df["brand_name"] = x.name
    df["x_raw"] = x
    df["x_smooth"] = sm
    df["tier"] = tier
    df["reliability"] = config.RELIABILITY_BY_TIER.get(tier, 0.6)

    # Within-brand, causal normalisation
    df["level_pct"] = expanding_pct_rank(sm)
    df["z_level"] = expanding_robust_z(sm).clip(-5, 5)

    # Velocity / acceleration block
    df["velocity_4w"] = vel
    df["growth_4w"] = growth.fillna(0.0)
    df["accel_1w"] = accel_1
    df["accel_4w"] = accel_4
    df["slope_4w"] = slope_4
    df["momentum_ratio_4w"] = momentum_ratio.fillna(0.0)

    df["vel_pct"] = expanding_pct_rank(vel, min_periods=config.MIN_HISTORY_FOR_PERCENTILE)
    df["vel_z"] = expanding_robust_z(vel, min_periods=config.MIN_HISTORY_FOR_PERCENTILE).clip(-5, 5)

    # Lags (for supervised learning)
    for lag in (1, 2, 4, 8):
        df[f"z_lag{lag}"] = df["z_level"].shift(lag)
        df[f"vel_lag{lag}"] = df["velocity_4w"].shift(lag)

    # Calendar controls
    week_of_year = x.index.isocalendar().week.astype(float)
    df["woy_sin"] = np.sin(2 * np.pi * week_of_year / 52.0)
    df["woy_cos"] = np.cos(2 * np.pi * week_of_year / 52.0)
    df["trend_idx"] = np.arange(len(x), dtype=float) / max(len(x) - 1, 1)
    return df


# --------------------------------------------------------------------------
# Portfolio assembly
# --------------------------------------------------------------------------
def build_features(trends: pd.DataFrame | None = None, audit: pd.DataFrame | None = None) -> pd.DataFrame:
    trends = trends if trends is not None else io.load_trends()
    if audit is None:
        from . import audit as audit_mod

        audit = audit_mod.run_audit(trends)
    tiers = dict(zip(audit["brand_name"], audit["tier"]))

    frames = [brand_features(trends[b], tiers.get(b, "C")) for b in trends.columns]
    long = pd.concat(frames).reset_index().rename(columns={"index": "week"})
    long = long.sort_values(["brand_name", "week"]).reset_index(drop=True)

    # ---- Cross-sectional (peer) features, computed within each week ----
    long["peer_vel_pct"] = long.groupby("week")["velocity_4w"].rank(pct=True, method="average") * 100.0
    long["peer_level_pct"] = long.groupby("week")["level_pct"].rank(pct=True, method="average") * 100.0
    week_median_z = long.groupby("week")["z_level"].transform("median")
    long["spread_vs_peer"] = long["z_level"] - week_median_z

    # Peer features are undefined in the first weeks of the expanding warm-up.
    for col in ("peer_vel_pct", "peer_level_pct", "spread_vs_peer"):
        long[col] = long[col].fillna(0.0)

    long = long.replace([np.inf, -np.inf], np.nan)
    return long


def add_split_flag(features: pd.DataFrame, n_weeks: int | None = None) -> pd.DataFrame:
    weeks = np.sort(features["week"].unique())
    n_weeks = n_weeks or len(weeks)
    cut, _ = io.train_test_split_index(n_weeks)
    cutoff_week = weeks[cut]
    features = features.copy()
    features["is_train"] = features["week"] < cutoff_week
    features["week_idx"] = features["week"].map({w: i for i, w in enumerate(weeks)})
    features.attrs["cutoff_week"] = str(pd.Timestamp(cutoff_week).date())
    features.attrs["train_weeks"] = int(cut)
    features.attrs["test_weeks"] = int(n_weeks - cut)
    return features


def run() -> pd.DataFrame:
    trends = io.load_trends()
    from . import audit as audit_mod

    audit = audit_mod.run_audit(trends)
    feats = add_split_flag(build_features(trends, audit))
    io.save_table(feats, config.FEATURES_PARQUET)
    io.save_table(feats, config.FEATURES_CSV)
    io.write_json(
        {
            "cutoff_week": feats.attrs.get("cutoff_week"),
            "train_weeks": feats.attrs.get("train_weeks"),
            "test_weeks": feats.attrs.get("test_weeks"),
            "n_rows": int(len(feats)),
            "columns": list(feats.columns),
        },
        "features_manifest.json",
    )
    return feats


if __name__ == "__main__":
    f = run()
    print(f.shape)
    print(f.attrs)
    print(f[["week", "brand_name", "x_raw", "x_smooth", "velocity_4w", "level_pct", "peer_vel_pct"]].tail(5).to_string(index=False))
