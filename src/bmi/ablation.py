"""Two-brand weekly subset ablation: Google Trends only vs Trends + IG weekly features.

Scope
-----
Only brands with a complete 3-year public weekly Instagram post history are
eligible: JELLYCAT and STANLEY. FRITZ HANSEN has a capped 6-week recent sample
and is reported separately; the 27 brands with no public weekly history are
never imputed and never enter this ablation.

Protocol
--------
* Same calendar and same strict chronological 80/20 split as the 30-brand
  pipeline: 128 train weeks, 32 test weeks, no shuffling.
* Targets: Google Trends search interest at h = 1 and h = 4 weeks.
* Models: Persistence baseline; Ridge on Trends features; Ridge on Trends +
  weekly IG post/like features. The same rows, split, target and metrics are used
  for both feature sets.
* All features are causal. Feature scaling and ridge alpha are fitted on training
  data only. No test-period information is used.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from src.bmi import config

ABLATION_BRANDS = ("JELLYCAT", "STANLEY")
CAPPED_BRAND = "FRITZ HANSEN"
HORIZONS = (1, 4)
TRAIN_FRACTION = 0.80
ALPHAS = (0.1, 1.0, 10.0, 100.0)

TREND_FEATURES = [
    "x_raw",
    "x_smooth",
    "velocity_4w",
    "growth_4w",
    "accel_1w",
    "level_pct",
    "z_level",
    "peer_vel_pct",
    "peer_level_pct",
    "spread_vs_peer",
    "woy_sin",
    "woy_cos",
    "trend_idx",
    "z_lag1",
    "z_lag2",
    "z_lag4",
    "z_lag8",
    "vel_lag1",
    "vel_lag2",
    "vel_lag4",
    "vel_lag8",
]

IG_FEATURES_FULL = [
    "ig_posts",
    "ig_likes",
    "ig_log1p_posts",
    "ig_log1p_likes",
    "ig_posts_roll4",
    "ig_likes_roll4",
    "ig_posts_change4",
    "ig_likes_change4",
    "ig_posts_lag1",
    "ig_posts_lag2",
    "ig_posts_lag4",
    "ig_likes_lag1",
    "ig_likes_lag2",
    "ig_likes_lag4",
]

# A parsimonious block is also tested: with only two brands, a 14-feature IG block
# can overfit. The compact block keeps the level, the 4-week pace and one lag.
IG_FEATURES_COMPACT = [
    "ig_posts",
    "ig_likes",
    "ig_posts_roll4",
    "ig_likes_roll4",
    "ig_posts_lag1",
    "ig_likes_lag1",
]

IG_POST_FEATURES = ["ig_posts", "ig_posts_roll4", "ig_posts_lag1"]
IG_LIKE_FEATURES = ["ig_likes", "ig_likes_roll4", "ig_likes_lag1"]

IG_FEATURES = IG_FEATURES_FULL  # backward-compatible alias for the full block


@dataclass
class AblationSplit:
    train: pd.DataFrame
    test: pd.DataFrame
    cutoff_week: pd.Timestamp
    n_weeks: int
    cut: int


def _load_features() -> pd.DataFrame:
    path = config.ensure_output_dir() / config.FEATURES_PARQUET
    if not path.exists():
        raise FileNotFoundError(
            f"Missing {path}. Run `python -m src.bmi.pipeline --step features` first."
        )
    feats = pd.read_parquet(path)
    feats["week"] = pd.to_datetime(feats["week"])
    feats["brand_name"] = feats["brand_name"].astype(str).str.strip().str.upper()
    return feats


def _load_merged() -> pd.DataFrame:
    path = config.MERGED_PANEL_PATH
    if not path.exists():
        raise FileNotFoundError(
            f"Missing {path}. Run `python src/build_datasets.py` first."
        )
    panel = pd.read_csv(path, parse_dates=["week_start"])
    panel["brand_name"] = panel["brand_name"].astype(str).str.strip().str.upper()
    return panel


def add_ig_features(panel: pd.DataFrame) -> pd.DataFrame:
    """Causal weekly IG features for the two complete-history brands.

    Counts are used as-is plus log1p and causal rolling/lagged transforms. Missing
    values are kept as NaN; they are never replaced with 0.
    """
    df = panel.copy().sort_values(["brand_name", "week_start"]).reset_index(drop=True)
    df["ig_posts"] = df["weekly_post_count"]
    df["ig_likes"] = df["weekly_visible_likes"]
    df["ig_log1p_posts"] = np.log1p(df["ig_posts"])
    df["ig_log1p_likes"] = np.log1p(df["ig_likes"])

    g = df.groupby("brand_name", group_keys=False)
    df["ig_posts_roll4"] = g["ig_posts"].transform(lambda s: s.rolling(4, min_periods=1).mean())
    df["ig_likes_roll4"] = g["ig_likes"].transform(lambda s: s.rolling(4, min_periods=1).mean())
    df["ig_posts_change4"] = df["ig_posts"] - g["ig_posts"].shift(4)
    df["ig_likes_change4"] = df["ig_likes"] - g["ig_likes"].shift(4)
    for lag in (1, 2, 4):
        df[f"ig_posts_lag{lag}"] = g["ig_posts"].shift(lag)
        df[f"ig_likes_lag{lag}"] = g["ig_likes"].shift(lag)
    return df


def build_ablation_panel(brands: tuple[str, ...] | list[str] = ABLATION_BRANDS) -> pd.DataFrame:
    feats = _load_features()
    merged = _load_merged()
    ig = add_ig_features(merged)

    keep = ["brand_name", "week_start", "weekly_post_count", "weekly_visible_likes",
            "is_partial_week", "ig_coverage_class"] + IG_FEATURES
    ig = ig[keep].rename(columns={"week_start": "week"})

    panel = feats[feats["brand_name"].isin(brands)].merge(
        ig, on=["brand_name", "week"], how="left", validate="one_to_one"
    )
    panel = panel.sort_values(["brand_name", "week"]).reset_index(drop=True)
    return panel


def split_panel(panel: pd.DataFrame, h: int) -> AblationSplit:
    weeks = np.sort(panel["week"].unique())
    n = len(weeks)
    cut = int(np.floor(n * TRAIN_FRACTION))
    cutoff_week = pd.Timestamp(weeks[cut])
    df = panel.copy()
    df["week_idx"] = df["week"].map({w: i for i, w in enumerate(weeks)})
    future = df[["brand_name", "week_idx", "x_raw"]].copy()
    future["week_idx"] = future["week_idx"] - h
    future = future.rename(columns={"x_raw": "y_level"})
    df = df.merge(future, on=["brand_name", "week_idx"], how="left")
    df["v_true"] = (df["y_level"] - df["x_raw"]) / h

    # Complete-case rows only; no imputation of missing weekly IG data.
    model_cols = TREND_FEATURES + IG_FEATURES + ["brand_name", "y_level", "x_raw", "v_true"]
    complete = df[model_cols].notna().all(axis=1)

    train = df[(df["week_idx"] + h < cut) & complete].copy()
    test = df[(df["week_idx"] >= cut) & (df["week_idx"] + h < n) & complete].copy()
    return AblationSplit(train=train, test=test, cutoff_week=cutoff_week, n_weeks=n, cut=cut)


def _design(df: pd.DataFrame, features: list[str], brands: list[str] | tuple[str, ...] = ABLATION_BRANDS) -> pd.DataFrame:
    X = df[features].astype(float).copy()
    # Shared brand fixed-effect indicators isolate the weekly IG block from cross-brand pooling.
    cats = sorted(set(brands))
    for b in cats[1:]:
        X[f"brand_is_{b}"] = (df["brand_name"] == b).astype(float)
    return X


def _fit_ridge(
    train: pd.DataFrame,
    features: list[str],
    brands: list[str] | tuple[str, ...] = ABLATION_BRANDS,
) -> tuple[Pipeline, float, dict]:
    """Fit ridge on the *change* from the origin level.

    Predicting the level directly makes a regularised linear model shrink toward
    the historical mean and lose to persistence mechanically. Predicting the
    h-week change and adding it to the origin level is the same direct-target
    convention used by the main pipeline's learned models.
    """
    X = _design(train, features, brands=brands)
    y = (train["y_level"] - train["x_raw"]).to_numpy(dtype=float)

    origins = np.sort(train["week_idx"].unique())
    val_cut = origins[int(len(origins) * 0.80)] if len(origins) > 4 else origins[-1] + 1
    val_mask = (train["week_idx"] >= val_cut).to_numpy()
    fit_mask = ~val_mask
    if fit_mask.sum() < 40 or val_mask.sum() < 10:
        fit_mask = np.ones(len(train), dtype=bool)
        val_mask = np.zeros(len(train), dtype=bool)

    best_alpha, best_rmse = ALPHAS[0], np.inf
    for alpha in ALPHAS:
        model = Pipeline([
            ("scale", StandardScaler()),
            ("ridge", Ridge(alpha=alpha)),
        ])
        if val_mask.any():
            model.fit(X[fit_mask], y[fit_mask])
            pred = model.predict(X[val_mask])
            rmse = float(np.sqrt(np.mean((y[val_mask] - pred) ** 2)))
        else:
            # No validation tail: use a small deterministic penalty.
            model.fit(X, y)
            rmse = float(np.sqrt(np.mean((y - model.predict(X)) ** 2)))
        if rmse < best_rmse:
            best_alpha, best_rmse = alpha, rmse

    model = Pipeline([
        ("scale", StandardScaler()),
        ("ridge", Ridge(alpha=best_alpha)),
    ])
    model.fit(X, y)
    return model, best_alpha, {"alpha_validation_rmse": best_rmse, "n_fit": int(fit_mask.sum()),
                               "n_val": int(val_mask.sum())}


def _metrics(frame: pd.DataFrame, naive_mae: dict) -> dict:
    y = frame["y_true"].to_numpy(float)
    p = frame["y_pred"].to_numpy(float)
    v = frame["v_true"].to_numpy(float)
    vp = frame["v_pred"].to_numpy(float)
    rmse = float(np.sqrt(np.mean((y - p) ** 2)))
    mae = float(np.mean(np.abs(y - p)))
    naive = float(np.mean(list(naive_mae.values()))) if naive_mae else np.nan
    mask = np.abs(v) > 1e-9
    # Persistence has zero predicted velocity, so direction accuracy is undefined
    # rather than zero. This mirrors the main pipeline's baseline convention.
    direction = (
        float(np.mean(np.sign(v[mask]) == np.sign(vp[mask])))
        if mask.any() and np.any(np.abs(vp[mask]) > 1e-12)
        else np.nan
    )
    rho = float(spearmanr(y, p).statistic) if len(y) > 4 and np.unique(y).size > 1 and np.unique(p).size > 1 else np.nan
    return {
        "rmse": rmse,
        "mae": mae,
        "mase": mae / naive if naive and naive > 0 else np.nan,
        "direction_accuracy": direction,
        "spearman_pooled": rho,
        "n_obs": int(len(frame)),
    }


def _by_brand_metrics(frame: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for brand, g in frame.groupby("brand_name"):
        y = g["y_true"].to_numpy(float)
        p = g["y_pred"].to_numpy(float)
        v = g["v_true"].to_numpy(float)
        vp = g["v_pred"].to_numpy(float)
        mask = np.abs(v) > 1e-9
        rows.append({
            "brand_name": brand,
            "rmse": float(np.sqrt(np.mean((y - p) ** 2))),
            "mae": float(np.mean(np.abs(y - p))),
            "direction_accuracy": (
                float(np.mean(np.sign(v[mask]) == np.sign(vp[mask])))
                if mask.any() and np.any(np.abs(vp[mask]) > 1e-12)
                else np.nan
            ),
            "spearman_ts": float(spearmanr(y, p).statistic) if np.unique(y).size > 1 and np.unique(p).size > 1 else np.nan,
            "n_obs": int(len(g)),
        })
    return pd.DataFrame(rows)


def run_ablation(
    brands: tuple[str, ...] | list[str] = ABLATION_BRANDS,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    brand_list = list(brands)
    panel = build_ablation_panel(brand_list)
    all_metrics: list[dict] = []
    all_by_brand: list[pd.DataFrame] = []
    all_preds: list[pd.DataFrame] = []
    summary: dict = {
        "scope": {
            "brands_modelled": brand_list,
            "n_brands_modelled": len(brand_list),
            "target": "Google Trends search interest at h weeks ahead",
            "split": "strict chronological 80/20 (128 train / 32 test weeks)",
            "no_imputation": True,
        },
        "horizons": {},
    }

    for h in HORIZONS:
        split = split_panel(panel, h)
        if split.test.empty:
            continue
        naive = (
            split.train.assign(naive_abs=split.train.groupby("brand_name")["x_raw"].diff().abs())
            .groupby("brand_name")["naive_abs"].mean()
            .to_dict()
        )

        specs = [
            ("Persistence", None, "none"),
            ("Trends only (Ridge)", TREND_FEATURES, "trends"),
            ("IG weekly only (Ridge)", IG_FEATURES_COMPACT, "ig_weekly_only"),
            ("Trends + IG posts (Ridge)", TREND_FEATURES + IG_POST_FEATURES, "trends+ig_posts"),
            ("Trends + IG likes (Ridge)", TREND_FEATURES + IG_LIKE_FEATURES, "trends+ig_likes"),
            ("Trends + IG weekly compact (Ridge)", TREND_FEATURES + IG_FEATURES_COMPACT, "trends+ig_weekly_compact"),
            ("Trends + IG weekly full (Ridge)", TREND_FEATURES + IG_FEATURES_FULL, "trends+ig_weekly_full"),
        ]
        model_meta: dict[str, dict] = {}
        for name, features, feature_set in specs:
            if features is None:
                pred = split.test["x_raw"].to_numpy(float)
                alpha = np.nan
                meta = {}
            else:
                model, alpha, meta = _fit_ridge(split.train, features, brands=brand_list)
                pred = split.test["x_raw"].to_numpy(float) + model.predict(_design(split.test, features, brands=brand_list))
            pred = np.clip(pred, 0, 100)
            frame = pd.DataFrame({
                "model": name,
                "horizon": h,
                "brand_name": split.test["brand_name"].to_numpy(),
                "origin_week": split.test["week"].to_numpy(),
                "target_week": split.test["week"].to_numpy() + pd.to_timedelta(h * 7, unit="D"),
                "y_true": split.test["y_level"].to_numpy(float),
                "y_pred": pred,
                "v_true": split.test["v_true"].to_numpy(float),
                "v_pred": (pred - split.test["x_raw"].to_numpy(float)) / h,
            })
            all_preds.append(frame)
            m = _metrics(frame, naive)
            m.update({
                "model": name,
                "horizon": h,
                "feature_set": feature_set,
                "alpha": alpha,
                "n_train": int(len(split.train)),
                "n_test": int(len(split.test)),
                "cutoff_week": str(split.cutoff_week.date()),
            })
            all_metrics.append(m)
            model_meta[name] = {"alpha": alpha, **meta}

            bb = _by_brand_metrics(frame)
            bb["model"] = name
            bb["horizon"] = h
            all_by_brand.append(bb)

        # Lift table for this horizon.
        mdf = pd.DataFrame([m for m in all_metrics if m["horizon"] == h])
        def _rmse(model_name: str) -> float:
            return float(mdf.loc[mdf["model"] == model_name, "rmse"].iloc[0])

        base = _rmse("Persistence")
        trend = _rmse("Trends only (Ridge)")
        ig_only = _rmse("IG weekly only (Ridge)")
        posts = _rmse("Trends + IG posts (Ridge)")
        likes = _rmse("Trends + IG likes (Ridge)")
        compact = _rmse("Trends + IG weekly compact (Ridge)")
        full = _rmse("Trends + IG weekly full (Ridge)")
        summary["horizons"][str(h)] = {
            "n_train": int(len(split.train)),
            "n_test": int(len(split.test)),
            "cutoff_week": str(split.cutoff_week.date()),
            "models": model_meta,
            "rmse": {
                "persistence": base,
                "trends_only": trend,
                "ig_only": ig_only,
                "trends_plus_ig_posts": posts,
                "trends_plus_ig_likes": likes,
                "trends_plus_ig_compact": compact,
                "trends_plus_ig_full": full,
            },
            "gain_vs_persistence": {
                "trends_only": 1.0 - trend / base,
                "trends_plus_ig_posts": 1.0 - posts / base,
                "trends_plus_ig_likes": 1.0 - likes / base,
                "trends_plus_ig_compact": 1.0 - compact / base,
                "trends_plus_ig_full": 1.0 - full / base,
            },
            "ig_incremental_gain_vs_trends_only": {
                "posts": 1.0 - posts / trend,
                "likes": 1.0 - likes / trend,
                "compact": 1.0 - compact / trend,
                "full": 1.0 - full / trend,
            },
            "best_model": mdf.sort_values("rmse").iloc[0]["model"],
        }

    metrics = pd.DataFrame(all_metrics)
    by_brand = pd.concat(all_by_brand, ignore_index=True)
    predictions = pd.concat(all_preds, ignore_index=True)
    return metrics, by_brand, predictions, summary


def fritz_hansen_note() -> tuple[pd.DataFrame, str]:
    merged = _load_merged()
    fh = merged[merged["brand_name"] == CAPPED_BRAND].sort_values("week_start")
    observed = fh[fh["weekly_post_count"].notna()][
        ["brand_name", "week_start", "weekly_post_count", "weekly_visible_likes",
         "is_partial_week", "coverage_note"]
    ].copy()
    text = """# FRITZ HANSEN — capped 6-week sample (reported separately)

FRITZ HANSEN has **6 observed recent weeks** of public post counts
(2026-10-11 → 2026-11-15; 24 posts in total). All 24 like counts are **hidden**,
so `weekly_visible_likes` is `NaN` for every observed week.

This sample is **not** used in the two-brand 80/20 ablation:

- 6 weeks cannot support a 128-week training window or a 32-week holdout.
- Likes are hidden, so a post/like model cannot be estimated.
- The sample is a capped recent extract, not a complete weekly census.
- The 27 brands without weekly history are not imputed from this sample.

It is retained as a descriptive case study and as evidence that the weekly IG
coverage is partial. A future authorised Meta Graph API refresh should replace it
with a complete history before modelling.
"""
    return observed, text


def main() -> None:
    out = config.ROOT / "outputs" / "ablation"
    out.mkdir(parents=True, exist_ok=True)
    metrics, by_brand, predictions, summary = run_ablation(ABLATION_BRANDS)
    metrics.to_csv(out / "ablation_metrics.csv", index=False)
    by_brand.to_csv(out / "ablation_metrics_by_brand.csv", index=False)
    predictions.to_csv(out / "ablation_predictions.csv", index=False)

    # Also evaluate the full complete_3y visible-likes subset across the 30-brand cache.
    merged = _load_merged()
    complete_brands = sorted(
        merged.loc[merged["ig_coverage_class"].eq("complete_3y"), "brand_name"].unique().tolist()
    )
    if len(complete_brands) > len(ABLATION_BRANDS):
        m_full, bb_full, pred_full, sum_full = run_ablation(complete_brands)
        m_full.to_csv(out / "ablation_metrics_complete_3y.csv", index=False)
        bb_full.to_csv(out / "ablation_metrics_by_brand_complete_3y.csv", index=False)
        pred_full.to_csv(out / "ablation_predictions_complete_3y.csv", index=False)
        summary["complete_3y_subset_ablation"] = sum_full

    capped_rows = merged[merged["ig_coverage_class"].eq("capped_recent") & merged["weekly_post_count"].notna()][
        ["brand_name", "week_start", "weekly_post_count", "weekly_visible_likes",
         "is_partial_week", "coverage_note"]
    ].copy()
    capped_rows.to_csv(out / "capped_recent_samples.csv", index=False)

    coverage = pd.read_csv(config.IG_COVERAGE_PATH)
    coverage.to_csv(out / "ig_coverage_snapshot.csv", index=False)

    summary["caveats"] = [
        f"{len(complete_brands)} of 30 brands have complete 3-year visible-likes IG history; both the compulsory 2-brand benchmark (JELLYCAT, STANLEY) and the {len(complete_brands)}-brand subset are evaluated.",
        "Brands with hidden likes or capped recent windows preserve missing values as NaN and are never zero-filled.",
        "Weekly share counts are not publicly available and are never modelled.",
        "Google Trends is global, not Hong Kong sell-through; results describe attention, not realised demand.",
        "The single IG profile snapshot is scale context only and is not a historical feature.",
    ]
    (out / "ablation_summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")

    print("=== Compulsory 2-Brand Ablation (JELLYCAT, STANLEY) ===")
    print(metrics[["model", "horizon", "rmse", "mae", "mase", "direction_accuracy", "n_obs"]].to_string(index=False))
    if len(complete_brands) > len(ABLATION_BRANDS):
        print(f"\n=== Complete 3-Year Visible-Likes Subset Ablation ({len(complete_brands)} brands) ===")
        print(m_full[["model", "horizon", "rmse", "mae", "mase", "direction_accuracy", "n_obs"]].to_string(index=False))
    print(f"\nWrote ablation outputs to {out}")


if __name__ == "__main__":
    main()
