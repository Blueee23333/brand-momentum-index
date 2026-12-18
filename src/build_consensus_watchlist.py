#!/usr/bin/env python3
"""Combine all three Brand Momentum Index lenses into a unified consensus watchlist.

Lenses combined across the canonical 30-brand Lane Crawford Home & Lifestyle roster:
  1. Deep Multimodal Index (Blue)        — PyTorch Autoencoder + bge-m3 + SigLIP + anchored Trends
  2. Causal Trends & CUSUM BMI (Clara)   — 5-component scale-free raw Trends percentile + CUSUM/PELT
  3. Balanced GT+IG PCA Index (Kelis)    — Two-stage 50/50 PCA on Google Trends + Instagram traction

Outputs:
  * outputs/consensus_watchlist.csv
  * outputs/consensus_summary.json
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ROOT / "outputs"


def _pct_from_score(series: pd.Series) -> pd.Series:
    """Cross-sectional 0-100 peer percentile (100 = strongest brand in portfolio)."""
    ranks = series.rank(method="average", ascending=True, na_option="keep")
    n = ranks.notna().sum()
    if n <= 1:
        return pd.Series(50.0, index=series.index)
    return ((ranks - 1.0) / (n - 1.0)) * 100.0


def build_consensus() -> tuple[pd.DataFrame, dict]:
    # 1. Blue: Deep Multimodal Watchlist + full index snapshot
    blue_watch = pd.read_csv(OUTPUTS / "brand_watchlist.csv")
    blue_watch["brand_name"] = blue_watch["brand_name"].astype(str).str.strip().str.upper()

    blue_full = pd.read_parquet(OUTPUTS / "momentum_index_full.parquet")
    blue_full["week"] = pd.to_datetime(blue_full["week"])
    blue_latest = (
        blue_full[blue_full["week"] == blue_full["week"].max()]
        .copy()
        .assign(brand_name=lambda d: d["brand_name"].astype(str).str.strip().str.upper())
    )
    blue_cols = [
        "brand_name",
        "pca_index",
        "baseline_1_index",
        "reconstruction_error",
        "is_anomaly",
    ]
    blue = blue_watch.merge(
        blue_latest[[c for c in blue_cols if c in blue_latest.columns]],
        on="brand_name",
        how="left",
    )
    blue = blue.rename(
        columns={
            "deep_index": "deep_multimodal_score",
            "alert": "deep_alert",
            "forecast_12w": "chronos2_forecast_12w",
            "forecast_change_12w": "chronos2_change_12w",
            "forecast_velocity_12w": "chronos2_velocity_12w",
        }
    )

    # 2. Clara: Causal Trends & CUSUM BMI + enriched IG governance metadata
    clara_path = OUTPUTS / "summary" / "brand_snapshot_enriched.csv"
    if not clara_path.exists():
        clara_path = OUTPUTS / "bmi" / "bmi_latest.csv"
    clara = pd.read_csv(clara_path)
    clara["brand_name"] = clara["brand_name"].astype(str).str.strip().str.upper()
    clara_keep = {
        "brand_name": "brand_name",
        "bmi": "causal_trends_bmi",
        "bmi_pca": "causal_trends_pca_check",
        "state": "causal_state",
        "bucket": "causal_buyer_bucket",
        "tier": "trends_quality_tier",
        "c_demand": "c_demand",
        "c_velocity": "c_velocity",
        "c_accel": "c_accel",
        "c_peer": "c_peer",
        "c_shift": "c_shift",
        "ig_coverage_class": "ig_coverage_class",
        "likes_visibility": "likes_visibility",
        "followers_count": "ig_followers_snapshot",
    }
    clara = clara[[c for c in clara_keep if c in clara.columns]].rename(columns=clara_keep)

    # 3. Kelis / Haotian: Two-Stage Balanced GT+IG PCA Index + Seasonality
    kelis = pd.read_csv(OUTPUTS / "v4_index" / "momentum_index_current.csv")
    kelis["brand_name"] = kelis["brand_name"].astype(str).str.strip().str.upper()
    kelis_keep = {
        "brand_name": "brand_name",
        "index_now": "balanced_pca_score",
        "change_4w": "balanced_change_4w",
        "google_trends_score": "gt_tscore",
        "instagram_score": "ig_tscore",
        "alert": "balanced_alert",
        "driver": "primary_modality_driver",
        "content_refresh": "content_refresh_flag",
        "last_shift": "cusum_last_shift",
    }
    kelis = kelis[[c for c in kelis_keep if c in kelis.columns]].rename(columns=kelis_keep)

    season_path = OUTPUTS / "v4_index" / "seasonality.csv"
    if season_path.exists():
        season = pd.read_csv(season_path)
        season["brand_name"] = season["brand"].astype(str).str.strip().str.upper()
        season = season[
            ["brand_name", "season_type", "pattern_similarity", "note"]
        ].rename(columns={"note": "season_anomaly_note"})
        kelis = kelis.merge(season, on="brand_name", how="left")

    # Join all three lenses on the canonical 30 brands
    df = (
        blue.merge(clara, on="brand_name", how="inner", validate="one_to_one")
        .merge(kelis, on="brand_name", how="inner", validate="one_to_one")
    )

    # Cross-sectional peer percentiles & ranks (1 = top momentum brand)
    df["pct_deep_multimodal"] = _pct_from_score(df["deep_multimodal_score"])
    df["pct_causal_trends"] = _pct_from_score(df["causal_trends_bmi"])
    df["pct_balanced_pca"] = _pct_from_score(df["balanced_pca_score"])

    df["rank_deep_multimodal"] = df["deep_multimodal_score"].rank(ascending=False, method="min", na_option="keep").astype("Int64")
    df["rank_causal_trends"] = df["causal_trends_bmi"].rank(ascending=False, method="min", na_option="keep").astype("Int64")
    df["rank_balanced_pca"] = df["balanced_pca_score"].rank(ascending=False, method="min", na_option="keep").astype("Int64")

    pct_cols = ["pct_deep_multimodal", "pct_causal_trends", "pct_balanced_pca"]
    df["lenses_observed"] = df[pct_cols].notna().sum(axis=1).astype(int)
    df["consensus_score"] = df[pct_cols].mean(axis=1, skipna=True)
    df["consensus_rank"] = df["consensus_score"].rank(ascending=False, method="min").astype(int)

    rank_matrix = df[["rank_deep_multimodal", "rank_causal_trends", "rank_balanced_pca"]].to_numpy(dtype=float)
    df["rank_spread"] = np.round(np.nanmax(rank_matrix, axis=1) - np.nanmin(rank_matrix, axis=1)).astype(int)
    df["lens_agreement"] = np.where(
        df["rank_spread"] <= 8,
        "High Consensus",
        np.where(df["rank_spread"] <= 15, "Moderate Agreement", "Cross-Modal Divergence"),
    )

    # Explainable consensus buyer recommendation
    def _classify_signal(row: pd.Series) -> str:
        c = float(row["consensus_score"])
        spread = int(row["rank_spread"])
        if c >= 68 and spread <= 15:
            return "High-Conviction Rising"
        if c >= 62:
            return "Rising (Modality-Led)"
        if c <= 32 and spread <= 15:
            return "High-Conviction Cooling"
        if c <= 38:
            return "Cooling / Watch"
        if spread > 15:
            return "Divergent (Search vs Social Gap)"
        return "Stable Core"

    df["consensus_action"] = df.apply(_classify_signal, axis=1)
    df = df.sort_values(["consensus_rank", "consensus_score"], ascending=[True, False]).reset_index(drop=True)

    # Pairwise rank concordance across the three definitions
    def _rho(a: str, b: str) -> dict:
        valid = df[[a, b]].dropna()
        res = spearmanr(valid[a], valid[b])
        return {
            "spearman_rho": round(float(res.statistic), 4),
            "p_value": round(float(res.pvalue), 4),
            "n_brands": int(len(valid)),
        }

    summary = {
        "n_brands": int(len(df)),
        "lenses": {
            "deep_multimodal": "PyTorch Autoencoder + bge-m3 caption semantics + SigLIP visual novelty + anchored Google Trends",
            "causal_trends_bmi": "Scale-free 5-component raw Google Trends percentile (Demand, Velocity, Accel, Peer, CUSUM shift) with tier shrinkage",
            "balanced_gt_ig_pca": "Two-stage 50/50 PCA combining 4 Google Trends momentum signals + 4 Instagram traction signals",
        },
        "pairwise_rank_concordance": {
            "causal_trends_vs_balanced_pca": _rho("causal_trends_bmi", "balanced_pca_score"),
            "deep_multimodal_vs_balanced_pca": _rho("deep_multimodal_score", "balanced_pca_score"),
            "deep_multimodal_vs_causal_trends": _rho("deep_multimodal_score", "causal_trends_bmi"),
            "gt_tscore_vs_causal_trends": _rho("gt_tscore", "causal_trends_bmi"),
        },
        "consensus_buckets": df["consensus_action"].value_counts().to_dict(),
        "agreement_distribution": df["lens_agreement"].value_counts().to_dict(),
        "top_5_consensus": df.head(5)[
            [
                "consensus_rank",
                "brand_name",
                "consensus_score",
                "consensus_action",
                "lens_agreement",
                "rank_causal_trends",
                "rank_balanced_pca",
                "rank_deep_multimodal",
            ]
        ].to_dict("records"),
        "bottom_5_consensus": df.tail(5)[
            [
                "consensus_rank",
                "brand_name",
                "consensus_score",
                "consensus_action",
                "lens_agreement",
                "rank_causal_trends",
                "rank_balanced_pca",
                "rank_deep_multimodal",
            ]
        ].to_dict("records"),
    }
    return df, summary


def main() -> None:
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    df, summary = build_consensus()
    out_csv = OUTPUTS / "consensus_watchlist.csv"
    out_json = OUTPUTS / "consensus_summary.json"
    df.to_csv(out_csv, index=False)
    out_json.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    print(f"Wrote {out_csv} ({len(df)} brands) and {out_json}")
    print("Pairwise concordance:", json.dumps(summary["pairwise_rank_concordance"], indent=2))
    print(
        df[
            [
                "consensus_rank",
                "brand_name",
                "consensus_score",
                "rank_causal_trends",
                "rank_balanced_pca",
                "rank_deep_multimodal",
                "lens_agreement",
                "consensus_action",
            ]
        ]
        .head(10)
        .to_string(index=False)
    )


if __name__ == "__main__":
    main()
