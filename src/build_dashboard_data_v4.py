"""Build the dashboard datasets (v4) from the index outputs and the model run.

Inputs
  outputs/v4_index/momentum_index_current.csv, momentum_index_weekly.csv,
  cusum_change_points.csv, index_meta.json     (src/momentum_index_v4.py)
  outputs/v4_models/h8/, outputs/v4_models/h4_h12/   (run_momentum_v2.py on a Mac)

Outputs (outputs/v4_index/dashboard/): brand_momentum_current.csv,
  brand_momentum_weekly.csv, model_accuracy.csv, backtest_weekly.csv,
  pca_loadings.csv, cusum_shifts.csv
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

IDX = Path("outputs/v4_index")
MOD = Path("outputs/v4_models")
OUT = IDX / "dashboard"
TOP = 6  # brands flagged to rise / fall in the 8-week watchlist

NAMES = {
    "BANG & OLUFSEN": "Bang & Olufsen", "BORGO DELLE TOVAGLIE": "Borgo delle Tovaglie",
    "CASE": "Case", "CATELLANI & SMITH": "Catellani & Smith", "CLASSICON": "ClassiCon",
    "CORSI DESIGN": "Corsi Design", "FRITZ HANSEN": "Fritz Hansen", "GINORI 1735": "Ginori 1735",
    "GLAS ITALIA": "Glas Italia", "HAVILAND": "Haviland", "HERMAN MILLER": "Herman Miller",
    "HOUSE OF CAPRICORN": "House of Capricorn", "JELLYCAT": "Jellycat", "JURA": "Jura",
    "KRUG": "Krug", "LANGE PRODUCTION": "Lange Production", "LES PAS PETITS": "Les Pas Petits",
    "MAISON DEUX": "Maison Deux", "MEPRA": "Mepra", "RIEDEL": "Riedel",
    "SOCIETY LIMONTA": "Society Limonta", "SOPHIE LOU JACOBSEN": "Sophie Lou Jacobsen",
    "SPEXTRUM": "Spextrum", "STANLEY": "Stanley", "SUITE702": "Suite702", "TITTOT": "Tittot",
    "USM": "USM", "VAISSELLE": "Vaisselle", "VISTA ALEGRE": "Vista Alegre", "VITRA": "Vitra",
}
MODELS = {
    "Chronos2": "Chronos-2", "SARIMAX": "SARIMAX", "LSTM": "LSTM", "Prophet": "Prophet",
    "PCAIndex": "PCA index (Google Trends)",
    "SeasonalNaive": "Baseline: same as last year",
    "MomentumContinuation": "Baseline: recent trend continues",
}
SIG = {
    "mom_4w": ("Google Trends", "4-week momentum"), "mom_8w": ("Google Trends", "8-week momentum"),
    "mom_12w": ("Google Trends", "12-week momentum"), "level_z": ("Google Trends", "Level vs own last year"),
    "ig_eng_mom_4w": ("Instagram", "4-week engagement momentum"),
    "ig_eng_mom_8w": ("Instagram", "8-week engagement momentum"),
    "ig_post_mom_8w": ("Instagram", "8-week posting momentum"),
    "ig_eng_level_z": ("Instagram", "Engagement level vs own last year"),
}


def pct(logs):
    return round(float(np.expm1(np.mean(logs)) * 100), 1)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    cur = pd.read_csv(IDX / "momentum_index_current.csv")
    wl = pd.read_csv(MOD / "h8" / "watchlist_8w.csv")
    n = len(wl)
    wl["forecast_8w"] = np.where(wl["rank"] <= TOP, "Expected to rise",
                                 np.where(wl["rank"] > n - TOP, "Expected to fall", "Middle of the pack"))
    c = cur.merge(wl[["brand_name", "rank", "forecast_8w"]].rename(columns={"rank": "forecast_rank"}), on="brand_name")
    c["brand"] = c["brand_name"].map(NAMES)
    c["has_instagram"] = "yes"
    cols = ["brand", "has_instagram", "index_now", "index_4w_ago", "change_4w", "google_trends_score",
            "instagram_score", "alert", "forecast_rank", "forecast_8w", "confidence",
            "gt_change_last_8w_pct", "gt_change_same_window_last_year_pct", "engagement_basis", "data_flags"]
    c[cols].sort_values("index_now", ascending=False).to_csv(OUT / "brand_momentum_current.csv", index=False)

    w = pd.read_csv(IDX / "momentum_index_weekly.csv")
    w = w.assign(brand=w["brand_name"].map(NAMES), index=w["momentum_index"].round(1),
                 google_trends_score=w["google_trends_score"].round(1),
                 instagram_score=w["instagram_score"].round(1))
    w[["week", "brand", "index", "google_trends_score", "instagram_score"]].to_csv(OUT / "brand_momentum_weekly.csv", index=False)

    ms = pd.concat([pd.read_csv(MOD / "h8" / "metrics_summary.csv"), pd.read_csv(MOD / "h4_h12" / "metrics_summary.csv")])
    ms = ms[ms["model"].isin(MODELS)].copy()
    ms["test"] = ms["scheme"].map(lambda s: "80/20 test" if s.startswith("80/20") else "52-week check")
    ms["model"] = ms["model"].map(MODELS)
    acc = ms.rename(columns={"horizon": "horizon_weeks", "spearman_mean": "spearman", "precision_at_5_mean": "precision_at_5"})
    acc = acc[["model", "test", "horizon_weeks", "spearman", "precision_at_5", "direction_accuracy"]].round(3)
    acc.sort_values(["test", "horizon_weeks", "model"]).to_csv(OUT / "model_accuracy.csv", index=False)

    p = pd.read_csv(MOD / "h8" / "predictions_8020_h8.csv")
    rows = []
    for wk, g in p.groupby("origin_week"):
        r = {"forecast_week": wk}
        for key, col in (("chronos2", "Chronos2"), ("baseline", "MomentumContinuation")):
            s = g.sort_values(col, ascending=False)
            r[f"{key}_top5_pct"] = pct(s["target"].head(5))
            r[f"{key}_bottom5_pct"] = pct(s["target"].tail(5))
        r["all_brands_pct"] = pct(g["target"])
        rows.append(r)
    bt = pd.DataFrame(rows)
    bt.to_csv(OUT / "backtest_weekly.csv", index=False)

    meta = json.loads((IDX / "index_meta.json").read_text())
    load = [(*SIG[k], round(v, 3)) for k, v in {**meta["google_trends_loadings"], **meta["instagram_loadings"]}.items()]
    pd.DataFrame(load, columns=["source", "signal", "loading"]).to_csv(OUT / "pca_loadings.csv", index=False)

    cp = pd.read_csv(IDX / "cusum_change_points.csv")
    cp.assign(brand=cp["brand_name"].map(NAMES))[["brand", "week", "direction"]].to_csv(OUT / "cusum_shifts.csv", index=False)

    # summary for the write-up
    lg = lambda s: np.log1p(s / 100)
    summ = {
        "weeks": len(bt),
        "chronos_top5": pct(lg(bt["chronos2_top5_pct"])), "chronos_bottom5": pct(lg(bt["chronos2_bottom5_pct"])),
        "baseline_top5": pct(lg(bt["baseline_top5_pct"])), "baseline_bottom5": pct(lg(bt["baseline_bottom5_pct"])),
        "all": pct(lg(bt["all_brands_pct"])),
        "chronos_wins": int((bt["chronos2_top5_pct"] > bt["chronos2_bottom5_pct"]).sum()),
        "baseline_wins": int((bt["baseline_top5_pct"] > bt["baseline_bottom5_pct"]).sum()),
    }
    print(json.dumps(summ, indent=1))
    print(acc[acc.horizon_weeks == 8].to_string(index=False))
    print(c[["brand", "index_now", "change_4w", "alert", "forecast_rank", "forecast_8w", "confidence"]]
          .sort_values("forecast_rank").to_string(index=False))


if __name__ == "__main__":
    main()
