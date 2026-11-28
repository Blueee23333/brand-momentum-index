"""Step 4 — Brand Momentum Index (BMI), change-point analysis and insights.

The BMI is a transparent weighted composite of five causal, scale-free
components. It is deliberately *not* a black box: each component can be traced
back to a Google Trends transformation.

Components (all oriented so higher = stronger momentum)
-------------------------------------------------------
demand   : within-brand expanding percentile of smoothed search interest
velocity : within-brand expanding percentile of the 4-week change
accel    : within-brand expanding percentile of the weekly acceleration
peer     : cross-sectional percentile of 4-week velocity among the 30 brands
shift    : two-sided CUSUM structural-shift signal (50 = neutral)

The raw composite is shrunk toward 50 for low-signal brands (tier B/C), then
converted to a within-week peer percentile (0-100). A PCA-based composite is
computed as a robustness check.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import config, io
from .features import expanding_pct_rank


# --------------------------------------------------------------------------
# CUSUM structural-shift detection
# --------------------------------------------------------------------------
def two_sided_cusum(
    z: np.ndarray,
    allowance: float = config.CUSUM_ALLOWANCE,
    threshold: float = config.CUSUM_THRESHOLD,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[tuple[int, str, float]]]:
    z = np.nan_to_num(np.asarray(z, dtype=float), nan=0.0)
    pos = np.zeros(len(z))
    neg = np.zeros(len(z))
    events: list[tuple[int, str, float]] = []
    last_event_t = -999

    # Detection and reset happen in the *same* forward pass. Resetting after the
    # array is filled would not stop a single sustained shift from re-alarming
    # every few weeks.
    for t in range(1, len(z)):
        pos[t] = max(0.0, pos[t - 1] + z[t] - allowance)
        neg[t] = max(0.0, neg[t - 1] - z[t] - allowance)
        if (t - last_event_t) >= config.CUSUM_MIN_GAP:
            if pos[t] >= threshold:
                events.append((t, "up", float(pos[t])))
                pos[t] = 0.0
                last_event_t = t
            elif neg[t] >= threshold:
                events.append((t, "down", float(neg[t])))
                neg[t] = 0.0
                last_event_t = t

    signal = 50.0 + 50.0 * np.tanh((pos - neg) / threshold)
    return pos, neg, signal, events


def pelt_breaks(x: pd.Series, pen: float = 5.0, min_size: int = 8) -> list[int]:
    """Retrospective structural breaks (offline, not causal)."""
    try:
        import ruptures as rpt
    except Exception:
        return []
    y = np.asarray(x, dtype=float).reshape(-1, 1)
    if len(y) < 2 * min_size:
        return []
    try:
        algo = rpt.Pelt(model="rbf", min_size=min_size).fit(y)
        return [int(b) for b in algo.predict(pen=pen) if 0 < b < len(y)]
    except Exception:
        return []


# --------------------------------------------------------------------------
# BMI construction
# --------------------------------------------------------------------------
def _pca_composite(components: pd.DataFrame, train_mask: np.ndarray) -> tuple[pd.Series, dict]:
    """One-component PCA fit on training rows only; every row is then transformed.

    Scaler, loadings, sign and score bounds all come from ``train_mask`` so no
    test-period information reaches the robustness composite.
    """
    from sklearn.decomposition import PCA
    from sklearn.preprocessing import StandardScaler

    X = components.fillna(50.0).to_numpy(dtype=float)
    scaler = StandardScaler().fit(X[train_mask])
    pca = PCA(n_components=1, random_state=config.SEED).fit(scaler.transform(X[train_mask]))
    score = pca.transform(scaler.transform(X)).ravel()
    # Orient so that higher score = higher velocity percentile (training rows only).
    sign = -1.0 if np.corrcoef(score[train_mask], X[train_mask, 1])[0, 1] < 0 else 1.0
    score = sign * score
    lo, hi = float(score[train_mask].min()), float(score[train_mask].max())
    info = {
        "n_train_rows": int(train_mask.sum()),
        "n_rows_total": int(len(X)),
        "explained_variance_ratio_train": float(pca.explained_variance_ratio_[0]),
        "loadings_train": {
            col: round(float(sign * w), 4) for col, w in zip(components.columns, pca.components_[0])
        },
        "score_min_train": lo,
        "score_max_train": hi,
    }
    return pd.Series(score, index=components.index), info


def build_bmi(features: pd.DataFrame) -> pd.DataFrame:
    feats = features.copy().sort_values(["brand_name", "week"]).reset_index(drop=True)

    # Acceleration percentile is not precomputed in the feature table.
    feats["accel_pct"] = (
        feats.groupby("brand_name", group_keys=False)["accel_1w"]
        .apply(lambda s: expanding_pct_rank(s, min_periods=config.MIN_HISTORY_FOR_PERCENTILE))
        .fillna(50.0)
    )

    # CUSUM runs on standardised *weekly changes*, not on the level. A trending
    # level keeps the level-CUSUM positive for months and produces fake "shift"
    # alarms; change-CUSUM fires only when the pace of movement itself changes.
    feats["d_smooth"] = feats.groupby("brand_name", group_keys=False)["x_smooth"].diff()
    feats["d_scale"] = (
        feats.groupby("brand_name", group_keys=False)["d_smooth"]
        .apply(lambda s: s.abs().rolling(12, min_periods=8).median() * 1.4826)
        .fillna(0.0)
    )
    feats["d_smooth_z"] = (
        feats["d_smooth"] / feats["d_scale"].where(feats["d_scale"] > 0.5)
    ).clip(-4, 4).fillna(0.0)

    pos_all, neg_all, sig_all = [], [], []
    events_rows = []
    for brand, g in feats.groupby("brand_name", sort=False):
        pos, neg, sig, events = two_sided_cusum(g["d_smooth_z"].to_numpy(dtype=float))
        pos_all.append(pd.Series(pos, index=g.index))
        neg_all.append(pd.Series(neg, index=g.index))
        sig_all.append(pd.Series(sig, index=g.index))
        for t, direction, magnitude in events:
            events_rows.append(
                {
                    "brand_name": brand,
                    "method": "CUSUM (causal)",
                    "week": g["week"].iloc[t],
                    "direction": direction,
                    "magnitude": magnitude,
                }
            )
    feats["cusum_pos"] = pd.concat(pos_all).sort_index()
    feats["cusum_neg"] = pd.concat(neg_all).sort_index()
    feats["cusum_signal"] = pd.concat(sig_all).sort_index()

    # Five components, each on a 0-100 scale, higher = stronger.
    feats["c_demand"] = feats["level_pct"].fillna(50.0).clip(0, 100)
    feats["c_velocity"] = feats["vel_pct"].fillna(50.0).clip(0, 100)
    feats["c_accel"] = feats["accel_pct"].clip(0, 100)
    feats["c_peer"] = feats["peer_vel_pct"].fillna(50.0).clip(0, 100)
    feats["c_shift"] = feats["cusum_signal"].clip(0, 100)

    w = config.BMI_WEIGHTS
    raw = (
        w["demand"] * feats["c_demand"]
        + w["velocity"] * feats["c_velocity"]
        + w["accel"] * feats["c_accel"]
        + w["peer"] * feats["c_peer"]
        + w["shift"] * feats["c_shift"]
    )
    feats["bmi_raw"] = raw

    # Reliability shrinkage toward neutral for noisy brands.
    feats["bmi_absolute"] = 50.0 + (feats["bmi_raw"] - 50.0) * feats["reliability"]

    # Within-week peer percentile: the headline BMI.
    feats["bmi"] = feats.groupby("week")["bmi_absolute"].rank(pct=True, method="average") * 100.0

    # PCA robustness check: fit on the 80% training weeks only (no test leakage),
    # then transformed for all weeks. Reported, not used for ranking.
    weeks = np.sort(feats["week"].unique())
    cut, _ = io.train_test_split_index(len(weeks))
    cutoff_week = pd.Timestamp(weeks[cut])
    train_mask = (feats["week"] < cutoff_week).to_numpy()
    comps = feats[["c_demand", "c_velocity", "c_accel", "c_peer", "c_shift"]]
    pca_score, pca_info = _pca_composite(comps, train_mask)
    lo, hi = pca_info["score_min_train"], pca_info["score_max_train"]
    feats["bmi_pca_absolute"] = 100.0 * (pca_score - lo) / max(hi - lo, 1e-9)
    feats["bmi_pca"] = feats.groupby("week")["bmi_pca_absolute"].rank(pct=True, method="average") * 100.0
    pca_info["cutoff_week"] = str(cutoff_week.date())
    feats.attrs["pca_fit"] = pca_info

    return feats, pd.DataFrame(events_rows)


# --------------------------------------------------------------------------
# Latest snapshot, classification and change points
# --------------------------------------------------------------------------
def classify(v8_rel: float, a8_rel: float, bmi_peer: float) -> str:
    """State from 8-week relative velocity and acceleration, with a ±5% deadband."""
    up = v8_rel > 0.05
    down = v8_rel < -0.05
    if bmi_peer >= 65 and up and a8_rel >= 0:
        return "Strong / Accelerating"
    if up and a8_rel > 0:
        return "Accelerating (early)"
    if up and a8_rel < 0:
        return "Decelerating"
    if down and a8_rel < 0:
        return "Losing momentum"
    if bmi_peer < 35:
        return "Underperforming vs peers"
    return "Stable"


def latest_snapshot(bmi_weekly: pd.DataFrame, causal_events: pd.DataFrame | None = None) -> pd.DataFrame:
    event_map: dict[str, tuple[str, pd.Timestamp]] = {}
    if causal_events is not None and not causal_events.empty:
        ev = causal_events.sort_values("week").groupby("brand_name").tail(1)
        event_map = {r.brand_name: (r.direction, r.week) for r in ev.itertuples()}

    rows = []
    for brand, g in bmi_weekly.groupby("brand_name", sort=False):
        g = g.sort_values("week")
        last = g.iloc[-1]
        sm = g["x_smooth"].to_numpy(dtype=float)
        v8 = float(sm[-1] - sm[-9]) if len(sm) >= 9 else np.nan
        a8 = float(v8 - (sm[-9] - sm[-17])) if len(sm) >= 17 else np.nan
        # Relative scale: trailing median level, floored at 5 points. Using the
        # latest value alone explodes for near-zero (tier C) brands.
        scale = max(float(np.median(sm[-13:])), 5.0)
        v8_rel = float(np.clip(v8 / scale, -2.0, 2.0))
        a8_rel = float(np.clip(a8 / scale, -2.0, 2.0))
        bmi_peer = float(g["bmi"].tail(4).mean())
        bmi_abs = float(g["bmi_absolute"].tail(4).mean())

        if brand in event_map:
            shift_dir, shift_week = event_map[brand]
        else:
            shift_dir, shift_week = "none", pd.NaT

        rows.append(
            {
                "brand_name": brand,
                "tier": last["tier"],
                "reliability": float(last["reliability"]),
                "latest_week": last["week"],
                "bmi": bmi_peer,
                "bmi_absolute": bmi_abs,
                "bmi_pca": float(g["bmi_pca"].tail(4).mean()),
                "x_raw_latest": float(last["x_raw"]),
                "x_smooth_latest": float(last["x_smooth"]),
                "level_pct": float(last["level_pct"]) if np.isfinite(last["level_pct"]) else np.nan,
                "velocity_4w": float(last["velocity_4w"]),
                "growth_4w": float(last["growth_4w"]),
                "velocity_8w": v8,
                "accel_8w": a8,
                "velocity_8w_rel": v8_rel,
                "accel_8w_rel": a8_rel,
                "c_demand": float(last["c_demand"]),
                "c_velocity": float(last["c_velocity"]),
                "c_accel": float(last["c_accel"]),
                "c_peer": float(last["c_peer"]),
                "c_shift": float(last["c_shift"]),
                "last_shift_direction": shift_dir,
                "last_shift_week": shift_week,
                "state": classify(v8_rel, a8_rel, bmi_peer),
            }
        )

    snap = pd.DataFrame(rows).sort_values("bmi", ascending=False).reset_index(drop=True)

    # Relative-to-portfolio motion. Almost all brands cooled in late 2026, so an
    # absolute rule would label two thirds of the book "losing momentum". The
    # relative state nets out the common drift and isolates brand-specific moves.
    snap["velocity_8w_rel_peer"] = snap["velocity_8w_rel"] - float(snap["velocity_8w_rel"].median())
    snap["accel_8w_rel_peer"] = snap["accel_8w_rel"] - float(snap["accel_8w_rel"].median())
    snap["state_relative"] = [
        classify(v, a, b)
        for v, a, b in zip(snap["velocity_8w_rel_peer"], snap["accel_8w_rel_peer"], snap["bmi"])
    ]

    snap["rank"] = np.arange(1, len(snap) + 1)
    snap["peer_tercile"] = pd.cut(
        snap["bmi"], bins=[-0.1, 33.33, 66.67, 100.1], labels=["Bottom", "Middle", "Top"]
    ).astype(str)
    snap["confidence"] = snap["tier"].map({"A": "High", "B": "Medium", "C": "Low"})

    def _bucket(row) -> str:
        if row["state_relative"] == "Strong / Accelerating":
            return "Strong / Accelerating"
        if row["state_relative"] == "Accelerating (early)":
            # Turning up from a low base is a recovery, not a leadership call.
            return "Early recovery" if row["bmi"] < 50 else "Strong / Accelerating"
        if row["state_relative"] in ("Decelerating", "Losing momentum"):
            return "Decelerating / Losing"
        if row["peer_tercile"] == "Bottom":
            return "Underperforming vs peers"
        return "Stable / Mid-pack"

    snap["bucket"] = snap.apply(_bucket, axis=1)
    return snap


def attach_forecast(
    snapshot: pd.DataFrame,
    predictions: pd.DataFrame | None = None,
    metrics: pd.DataFrame | None = None,
    live: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Attach a 4-week-ahead forecast, preferring live forecasts from week 159."""
    snap = snapshot.copy()
    snap["forecast_model_h4"] = "not available"
    snap["forecast_4w_level"] = np.nan
    snap["forecast_4w_velocity"] = np.nan
    snap["forecast_4w_change"] = np.nan
    snap["forecast_origin_week"] = pd.NaT
    snap["forecast_target_week"] = pd.NaT
    snap["forecast_signal"] = "n/a"

    if metrics is None or metrics.empty:
        return snap

    m4 = metrics[(metrics["horizon"] == 4) & metrics["rmse"].notna()].sort_values("rmse")
    if m4.empty:
        return snap
    best_model = str(m4.iloc[0]["model"])

    # ---- Preferred path: live forecast from the final observed week ----
    if live is not None and not live.empty:
        l4 = live[live["horizon"] == 4]
        available = set(l4["model"].unique())
        if available:
            chosen = best_model if best_model in available else (
                "LightGBM" if "LightGBM" in available else sorted(available)[0]
            )
            sub = l4[l4["model"] == chosen].set_index("brand_name")
            snap["forecast_4w_level"] = snap["brand_name"].map(sub["forecast_level"])
            snap["forecast_4w_velocity"] = snap["brand_name"].map(sub["forecast_velocity"])
            snap["forecast_4w_change"] = snap["brand_name"].map(sub["forecast_change"])
            snap["forecast_origin_week"] = sub["origin_week"].iloc[0]
            snap["forecast_target_week"] = sub["target_week"].iloc[0]
            snap["forecast_model_h4"] = f"{chosen} (live)"
            snap["forecast_signal"] = np.where(
                snap["forecast_4w_velocity"] > 0.05,
                "up",
                np.where(snap["forecast_4w_velocity"] < -0.05, "down", "flat"),
            )
            return snap

    # ---- Fallback: most recent validated test prediction ----
    if predictions is None or predictions.empty:
        return snap
    p4 = predictions[(predictions["horizon"] == 4) & (predictions["model"] == best_model)].copy()
    if p4.empty:
        return snap
    last_origin = p4["origin_week"].max()
    latest = p4[p4["origin_week"] == last_origin].set_index("brand_name")
    snap["forecast_4w_level"] = snap["brand_name"].map(latest["y_pred"])
    snap["forecast_4w_velocity"] = snap["brand_name"].map(latest["v_pred"])
    snap["forecast_4w_change"] = snap["forecast_4w_velocity"] * 4
    snap["forecast_origin_week"] = last_origin
    snap["forecast_target_week"] = latest["target_week"].iloc[0]
    snap["forecast_model_h4"] = f"{best_model} (validated)"
    snap["forecast_signal"] = np.where(
        snap["forecast_4w_velocity"] > 0.05,
        "up",
        np.where(snap["forecast_4w_velocity"] < -0.05, "down", "flat"),
    )
    return snap


def change_point_table(bmi_weekly: pd.DataFrame, causal_events: pd.DataFrame, trends: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for brand, g in bmi_weekly.groupby("brand_name", sort=False):
        g = g.sort_values("week")
        for b in pelt_breaks(g["x_smooth"]):
            rows.append(
                {
                    "brand_name": brand,
                    "method": "PELT (retrospective)",
                    "week": g["week"].iloc[b],
                    "direction": "structural break",
                    "magnitude": np.nan,
                }
            )
    frames = [causal_events, pd.DataFrame(rows)]
    out = pd.concat([f for f in frames if not f.empty], ignore_index=True)
    if out.empty:
        return out
    return out.sort_values(["brand_name", "week"]).reset_index(drop=True)


# --------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------
def run(
    features: pd.DataFrame | None = None,
    predictions: pd.DataFrame | None = None,
    metrics: pd.DataFrame | None = None,
    live: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    out_dir = config.ensure_output_dir()
    if features is None:
        features = pd.read_parquet(out_dir / config.FEATURES_PARQUET)
        features["week"] = pd.to_datetime(features["week"])
    if predictions is None and (out_dir / config.PREDICTIONS_PARQUET).exists():
        predictions = pd.read_parquet(out_dir / config.PREDICTIONS_PARQUET)
    if metrics is None and (out_dir / config.METRICS_CSV).exists():
        metrics = pd.read_csv(out_dir / config.METRICS_CSV)
    if live is None and (out_dir / "live_forecast.csv").exists():
        live = pd.read_csv(out_dir / "live_forecast.csv", parse_dates=["origin_week", "target_week"])

    bmi_weekly, causal_events = build_bmi(features)
    io.write_json(bmi_weekly.attrs["pca_fit"], config.PCA_FIT_JSON)
    snapshot = latest_snapshot(bmi_weekly, causal_events)
    snapshot = attach_forecast(snapshot, predictions, metrics, live)

    trends = io.load_trends()
    changes = change_point_table(bmi_weekly, causal_events, trends)

    io.save_table(bmi_weekly, config.BMI_WEEKLY_PARQUET)
    io.save_table(snapshot, config.BMI_LATEST_CSV)
    io.save_table(changes, config.CHANGE_POINTS_CSV)

    # Jellycat vs Stanley deep dive
    deep = snapshot[snapshot["brand_name"].isin(config.TARGET_BRANDS)].copy()
    io.save_table(deep, config.DEEP_DIVE_CSV)
    return bmi_weekly, snapshot


if __name__ == "__main__":
    bw, snap = run()
    cols = ["rank", "brand_name", "bmi", "velocity_8w", "accel_8w", "state", "tier", "confidence"]
    print(snap[cols].to_string(index=False))
