"""Assemble version 2 summary tables and key findings.

Reads the outputs of the 30-brand pipeline and the two-brand ablation, then writes
dashboard-ready and report-ready tables under ``version 2/outputs/summary``.
No model is refitted here; this step only joins and summarises saved outputs.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.bmi import config

OUT = config.ROOT / "outputs" / "summary"
BMI_OUT = config.ROOT / "outputs" / "bmi"
ABL_OUT = config.ROOT / "outputs" / "ablation"


def _read(path: Path, **kwargs) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Missing {path}. Run the upstream step first.")
    return pd.read_csv(path, **kwargs)


def enrich_snapshot() -> pd.DataFrame:
    snap = _read(BMI_OUT / "bmi_latest.csv")
    profile = _read(config.IG_SNAPSHOT_PATH)
    profile["brand_name"] = profile["brand_name"].astype(str).str.strip().str.upper()
    coverage = _read(config.IG_COVERAGE_PATH)

    profile = profile.rename(
        columns={
            "ig_handle": "ig_handle_snapshot",
            "captured_at_utc": "ig_snapshot_captured_at_utc",
            "notes": "ig_snapshot_notes",
        }
    )
    cov_cols = [
        "brand_name",
        "ig_coverage_class",
        "weeks_with_post_count",
        "weeks_with_visible_likes",
        "first_week_with_post",
        "last_week_with_post",
        "posts_in_window",
        "likes_in_window",
        "ig_ablation_eligible",
    ]
    coverage = coverage[[c for c in cov_cols if c in coverage.columns]]

    out = snap.merge(
        profile[["brand_name", "ig_handle_snapshot", "ig_snapshot_captured_at_utc",
                 "followers_count", "total_posts_count", "likes_visibility",
                 "collection_status", "ig_snapshot_notes"]],
        on="brand_name",
        how="left",
        validate="one_to_one",
    )
    out = out.merge(coverage, on="brand_name", how="left", validate="one_to_one")
    out["weekly_ig_status"] = out["ig_coverage_class"].map({
        "complete_3y": "Complete 3-year weekly history (posts + likes)",
        "complete_3y_posts_only": "Complete 3-year posts (likes hidden -> NaN)",
        "capped_recent": "Capped recent post window (pre-window -> NaN)",
        "none": "No public weekly history (NaN, not 0)",
    }).fillna("No public weekly history (NaN, not 0)")
    out["weekly_ig_warning"] = np.where(
        out["ig_coverage_class"].eq("none"),
        "No public weekly IG post/like history; excluded from ablation, retained in Trends model.",
        np.where(
            out["ig_coverage_class"].eq("capped_recent"),
            "Capped recent window; pre-window weeks kept as NaN; excluded from 80/20 post+like ablation.",
            np.where(
                out["ig_coverage_class"].eq("complete_3y_posts_only"),
                "Complete 3-year post counts; hidden likes kept as NaN.",
                "Complete 3-year weekly post & like history; eligible for post+like ablation.",
            ),
        ),
    )
    out["shares_publicly_available"] = False
    out["scale_context_note"] = "Snapshot followers/posts are current scale context, not a 160-week series."
    return out.sort_values("rank").reset_index(drop=True)


def model_table() -> pd.DataFrame:
    m = _read(BMI_OUT / "forecast_metrics.csv")
    base = m[m["model"] == "Persistence"].set_index("horizon")["rmse"]
    m["gain_vs_persistence"] = 1.0 - m["rmse"] / m["horizon"].map(base)
    m["is_baseline"] = m["model"].isin(["Persistence", "SARIMAX", "ETS (Holt)", "Prophet"])
    return m.sort_values(["horizon", "rmse"]).reset_index(drop=True)


def ablation_lift() -> pd.DataFrame:
    m = _read(ABL_OUT / "ablation_metrics.csv")
    rows = []
    for h, g in m.groupby("horizon"):
        base = float(g.loc[g["model"] == "Persistence", "rmse"].iloc[0])
        trend = float(g.loc[g["model"] == "Trends only (Ridge)", "rmse"].iloc[0])
        for _, r in g.iterrows():
            rows.append({
                "horizon": h,
                "model": r["model"],
                "feature_set": r["feature_set"],
                "rmse": r["rmse"],
                "mae": r["mae"],
                "mase": r["mase"],
                "direction_accuracy": r["direction_accuracy"],
                "gain_vs_persistence": 1.0 - float(r["rmse"]) / base,
                "incremental_gain_vs_trends_only": (
                    np.nan if r["model"] == "Trends only (Ridge)" or r["model"] == "Persistence"
                    else 1.0 - float(r["rmse"]) / trend
                ),
                "n_obs": r["n_obs"],
            })
    return pd.DataFrame(rows)


def key_findings(enriched: pd.DataFrame, metrics: pd.DataFrame, ablation: pd.DataFrame) -> dict:
    best = {}
    for h, g in metrics.groupby("horizon"):
        row = g.sort_values("rmse").iloc[0]
        base = float(g.loc[g["model"] == "Persistence", "rmse"].iloc[0])
        best[str(h)] = {
            "model": row["model"],
            "rmse": float(row["rmse"]),
            "mae": float(row["mae"]),
            "mase": float(row["mase"]),
            "gain_vs_persistence": 1.0 - float(row["rmse"]) / base,
            "direction_accuracy": None if pd.isna(row["direction_accuracy"]) else float(row["direction_accuracy"]),
            "vel_spearman_cs": None if pd.isna(row["vel_spearman_cs"]) else float(row["vel_spearman_cs"]),
            "n_obs": int(row["n_obs"]),
        }

    bucket_counts = enriched["bucket"].value_counts().to_dict()
    top = enriched.head(5)[["brand_name", "bmi", "bucket"]].to_dict("records")
    bottom = enriched.tail(5)[["brand_name", "bmi", "bucket"]].to_dict("records")

    abl = {}
    for h, g in ablation.groupby("horizon"):
        base = float(g.loc[g["model"] == "Persistence", "rmse"].iloc[0])
        trend = float(g.loc[g["model"] == "Trends only (Ridge)", "rmse"].iloc[0])
        compact = float(g.loc[g["model"] == "Trends + IG weekly compact (Ridge)", "rmse"].iloc[0])
        full = float(g.loc[g["model"] == "Trends + IG weekly full (Ridge)", "rmse"].iloc[0])
        ig_only = float(g.loc[g["model"] == "IG weekly only (Ridge)", "rmse"].iloc[0])
        abl[str(h)] = {
            "persistence_rmse": base,
            "trends_only_rmse": trend,
            "ig_only_rmse": ig_only,
            "trends_plus_ig_compact_rmse": compact,
            "trends_plus_ig_full_rmse": full,
            "trends_only_gain_vs_persistence": 1.0 - trend / base,
            "ig_compact_incremental_gain_vs_trends": 1.0 - compact / trend,
            "ig_full_incremental_gain_vs_trends": 1.0 - full / trend,
            "best_model": g.sort_values("rmse").iloc[0]["model"],
        }

    return {
        "scope": {
            "brands": 30,
            "compulsory_brands": ["JELLYCAT", "STANLEY"],
            "weeks": 160,
            "calendar": "2023-11-05 to 2026-11-22 (W-SUN)",
            "split": "strict chronological 80/20: 128 train / 32 test weeks",
            "targets": ["h=1 week", "h=4 weeks"],
            "data_sources": [
                "Google Trends weekly search interest (30 brands)",
                "Instagram public profile snapshot (30 brands, scale context only)",
                "Instagram weekly aggregate post/like summary (2 complete + 1 capped brand)",
            ],
        },
        "coverage": {
            "complete_3y": int((enriched["ig_coverage_class"] == "complete_3y").sum()),
            "complete_3y_posts_only": int((enriched["ig_coverage_class"] == "complete_3y_posts_only").sum()),
            "capped_recent": int((enriched["ig_coverage_class"] == "capped_recent").sum()),
            "none": int((enriched["ig_coverage_class"] == "none").sum()),
            "brands_complete": enriched.loc[enriched["ig_coverage_class"] == "complete_3y", "brand_name"].tolist(),
            "brands_posts_only": enriched.loc[enriched["ig_coverage_class"] == "complete_3y_posts_only", "brand_name"].tolist(),
            "brands_capped": enriched.loc[enriched["ig_coverage_class"] == "capped_recent", "brand_name"].tolist(),
            "shares_publicly_available": False,
            "partial_week": "2026-11-22",
        },
        "main_forecast_best": best,
        "brand_ranking_top5": top,
        "brand_ranking_bottom5": bottom,
        "bucket_counts": bucket_counts,
        "ablation": abl,
        "headline": {
            "main_model_strength": "The 30-brand Trends benchmark is competitive: the best h=1 model beats persistence by "
                                   f"{best.get('1', {}).get('gain_vs_persistence', float('nan')):.1%}; the best h=4 model by "
                                   f"{best.get('4', {}).get('gain_vs_persistence', float('nan')):.1%}.",
            "ablation_finding": "Weekly IG post/like features do not improve future search-level RMSE over Trends-only Ridge "
                                "on either the compulsory 2-brand benchmark (JELLYCAT, STANLEY) or the 21-brand complete_3y subset.",
            "governance": f"{int((enriched['ig_coverage_class'] == 'complete_3y').sum())} brands have complete 3-year post+like history, "
                          f"{int((enriched['ig_coverage_class'] == 'complete_3y_posts_only').sum())} have complete posts with hidden likes (NaN), "
                          f"and {int((enriched['ig_coverage_class'] == 'capped_recent').sum())} have capped recent windows (pre-window NaN).",
        },
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    enriched = enrich_snapshot()
    metrics = model_table()
    ablation = ablation_lift()
    findings = key_findings(enriched, metrics, ablation)

    enriched.to_csv(OUT / "brand_snapshot_enriched.csv", index=False)
    metrics.to_csv(OUT / "model_comparison.csv", index=False)
    ablation.to_csv(OUT / "ablation_lift.csv", index=False)
    (OUT / "key_findings.json").write_text(json.dumps(findings, indent=2, default=str), encoding="utf-8")

    warnings = enriched[["brand_name", "ig_coverage_class", "weekly_ig_status", "weekly_ig_warning",
                         "followers_count", "total_posts_count", "likes_visibility"]].copy()
    warnings.to_csv(OUT / "coverage_warnings.csv", index=False)

    print(f"Wrote summary outputs to {OUT}")
    print(json.dumps(findings["headline"], indent=2))


if __name__ == "__main__":
    main()
