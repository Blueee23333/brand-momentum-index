"""Brand Momentum Index from Google Trends + Instagram (PCA).

Combines search signals and Instagram signals into one weekly 0-100 index per
brand.  Every signal at week t uses weeks <= t only.

Google Trends (all 30 brands)
    mom_4w / mom_8w / mom_12w : log mean search of the last N weeks minus the N weeks before
    level_z                   : current 4-week search level vs the brand's own trailing 52 weeks
Instagram (brands with an account in the scrape)
    ig_eng_mom_4w / ig_eng_mom_8w : same momentum idea on weekly interactions
                                    (likes + 2 x comments, the engagement numerator)
    ig_post_mom_8w                : change in posting activity (posts per week)
    ig_eng_level_z                : current 4-week interactions vs the brand's trailing 52 weeks

Two-stage PCA, fitted on training weeks (<= cutoff):
  1. PCA inside each source -> a Search score (all brands) and an Instagram
     score (brands with Instagram), each standardised.
  2. Index = equal-weight combination of the two scores (rescaled to unit
     variance), on a T-score scale (50 = typical week, 10 points = 1 sd).
     A single PCA over all 8 signals was tried first: the two sources are
     almost uncorrelated, so PC1 became an Instagram-only factor.
Brands without Instagram are scored on search only (``has_ig`` flag).

Usage:
    python -m src.momentum_index_gt_ig --output-dir outputs/v3_index
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.decomposition import PCA
from sklearn.preprocessing import StandardScaler

SEASON = 52
GT_SIGNALS = ["mom_4w", "mom_8w", "mom_12w", "level_z"]
IG_SIGNALS = ["ig_eng_mom_4w", "ig_eng_mom_8w", "ig_post_mom_8w", "ig_eng_level_z"]
SIGNALS = GT_SIGNALS + IG_SIGNALS
GREEN, RED, MOVE = 55.0, 45.0, 5.0
CUTOFF = "2026-04-12"   # end of the 80% training window (same split as the models)
IG_MIN_ACTIVE_WEEKS = 26


def _wlog(raw: np.ndarray, end: int, n: int) -> np.ndarray:
    return np.log1p(raw[end - n + 1: end + 1].mean(axis=0))


def _level_z(raw: np.ndarray, t: int) -> np.ndarray:
    logs = np.log1p(raw)
    win = logs[t - SEASON + 1: t + 1]
    cur = np.log1p(raw[t - 3: t + 1].mean(axis=0))
    sd = win.std(axis=0)
    return np.where(sd > 1e-9, (cur - win.mean(axis=0)) / np.where(sd > 1e-9, sd, 1), 0.0)


def signal_frame(gt: np.ndarray, inter: np.ndarray, posts: np.ndarray,
                 weeks: pd.DatetimeIndex, brands: list[str]) -> pd.DataFrame:
    rows = []
    for t in range(SEASON + 11, len(weeks)):
        f = {
            "mom_4w": _wlog(gt, t, 4) - _wlog(gt, t - 4, 4),
            "mom_8w": _wlog(gt, t, 8) - _wlog(gt, t - 8, 8),
            "mom_12w": _wlog(gt, t, 12) - _wlog(gt, t - 12, 12),
            "level_z": _level_z(gt, t),
            "ig_eng_mom_4w": _wlog(inter, t, 4) - _wlog(inter, t - 4, 4),
            "ig_eng_mom_8w": _wlog(inter, t, 8) - _wlog(inter, t - 8, 8),
            "ig_post_mom_8w": _wlog(posts, t, 8) - _wlog(posts, t - 8, 8),
            "ig_eng_level_z": _level_z(inter, t),
        }
        for b, brand in enumerate(brands):
            r = {"week": weeks[t], "t": t, "brand_name": brand}
            r.update({k: float(v[b]) for k, v in f.items()})
            rows.append(r)
    return pd.DataFrame(rows)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trends", type=Path, default=Path("data/processed/google_trends_3yr_raw.csv"))
    ap.add_argument("--social", type=Path, default=Path("data/processed/weekly_social_v2.csv"))
    ap.add_argument("--output-dir", type=Path, default=Path("outputs/v3_index"))
    ap.add_argument("--lookback", type=int, default=4)
    args = ap.parse_args()
    out = args.output_dir
    out.mkdir(parents=True, exist_ok=True)

    trends = pd.read_csv(args.trends, parse_dates=["week"]).set_index("week").sort_index()
    brands = list(trends.columns)
    weeks = trends.index
    soc = pd.read_csv(args.social, parse_dates=["week"])
    soc["interactions"] = soc["total_likes"].fillna(0) + 2 * soc["total_comments"].fillna(0)
    inter = soc.pivot(index="week", columns="brand_name", values="interactions").reindex(
        index=weeks, columns=brands).fillna(0).to_numpy(float)
    posts = soc.pivot(index="week", columns="brand_name", values="post_count").reindex(
        index=weeks, columns=brands).fillna(0).to_numpy(float)
    active = soc.groupby("brand_name")["is_active_week"].sum().reindex(brands).fillna(0)
    ig_brands = active[active >= IG_MIN_ACTIVE_WEEKS].index.tolist()

    frame = signal_frame(trends.to_numpy(float), inter, posts, weeks, brands)
    frame["has_ig"] = frame["brand_name"].isin(ig_brands)

    fit_rows = frame[frame["week"] <= CUTOFF]
    ig_fit = fit_rows[fit_rows["has_ig"]]

    def block(signals, rows, anchor):
        """Stage 1: PCA inside one data source -> standardised block score."""
        sc = StandardScaler().fit(rows[signals].to_numpy(float))
        zz = sc.transform(frame[signals].to_numpy(float)).clip(-6, 6)
        p = PCA(n_components=len(signals), random_state=42).fit(sc.transform(rows[signals].to_numpy(float)).clip(-6, 6))
        w = p.components_[0]
        sg = 1.0 if w[signals.index(anchor)] >= 0 else -1.0
        r = sg * (zz @ w)
        m = frame.index.isin(rows.index)
        mu_, sd_ = r[m].mean(), r[m].std()
        return (r - mu_) / sd_, dict(zip(signals, map(float, sg * w))), p.explained_variance_ratio_

    s_score, s_load, s_ev = block(GT_SIGNALS, fit_rows, "mom_8w")
    i_score, i_load, i_ev = block(IG_SIGNALS, ig_fit, "ig_eng_mom_8w")
    has = frame["has_ig"].to_numpy()
    i_score = np.where(has, i_score, np.nan)
    corr_si = float(np.corrcoef(s_score[frame.index.isin(ig_fit.index)],
                                i_score[frame.index.isin(ig_fit.index)])[0, 1])
    # Stage 2: equal weights (the two block scores are nearly uncorrelated, so a
    # PCA on them gives ~0.71/0.71, i.e. equal weights).  Divide by the std of
    # the sum so the combined score has unit variance on the training window.
    combo = np.where(has, s_score + np.nan_to_num(i_score), s_score)
    k = np.where(has, np.sqrt(2 + 2 * corr_si), 1.0)
    combined = combo / k
    frame["search_score"] = 50 + 10 * s_score
    frame["instagram_score"] = 50 + 10 * i_score
    frame["momentum_index"] = np.clip(50 + 10 * combined, 0, 100)
    pca = None
    # next-8-week search change, for the descriptive check
    gt = trends.to_numpy(float)
    nxt = {}
    for t in range(len(weeks) - 8):
        nxt[t] = _wlog(gt, t + 8, 8) - _wlog(gt, t, 8)
    frame["next8_change"] = [nxt.get(t, np.nan)[b] if t in nxt else np.nan
                             for t, b in zip(frame["t"], frame["brand_name"].map(brands.index))]

    last = frame["t"].max()
    now = frame[frame["t"] == last].set_index("brand_name")
    before = frame[frame["t"] == last - args.lookback].set_index("brand_name")
    view = pd.DataFrame({
        "has_ig": now["has_ig"],
        "momentum_index_now": now["momentum_index"].round(1),
        f"momentum_index_{args.lookback}w_ago": before["momentum_index"].reindex(now.index).round(1),
        "search_score": now["search_score"].round(1),
        "instagram_score": now["instagram_score"].round(1),
    })
    view["change_vs_prior"] = (view["momentum_index_now"] - view[f"momentum_index_{args.lookback}w_ago"]).round(1)
    view["signal"] = np.where(
        (view["momentum_index_now"] >= GREEN) & (view["change_vs_prior"] >= MOVE), "Green: gaining traction",
        np.where((view["momentum_index_now"] <= RED) & (view["change_vs_prior"] <= -MOVE),
                 "Red: losing momentum", "Stable / mixed"))
    view = view.sort_values("momentum_index_now", ascending=False).reset_index()
    view.insert(0, "rank", range(1, len(view) + 1))
    view.to_csv(out / "momentum_index_current.csv", index=False)
    frame.drop(columns=["t"]).to_csv(out / "momentum_index_weekly.csv", index=False)

    test = frame[(frame["week"] > CUTOFF) & frame["next8_change"].notna()]
    rho = test.groupby("week").apply(
        lambda g: g["momentum_index"].corr(g["next8_change"], method="spearman")).mean()
    info = {
        "as_of": str(weeks[last].date()), "fit_cutoff": CUTOFF,
        "ig_brands": ig_brands, "n_ig_brands": len(ig_brands),
        "search_loadings": s_load, "search_pc1_variance": float(s_ev[0]),
        "instagram_loadings": i_load, "instagram_pc1_variance": float(i_ev[0]),
        "corr_search_vs_instagram_score": corr_si,
        "signal_corr_train": fit_rows[SIGNALS].corr().round(2).to_dict(),
        "test_spearman_index_vs_next8": float(rho),
    }
    (out / "index_meta.json").write_text(json.dumps(info, indent=2))
    print(json.dumps({k: v for k, v in info.items() if k != "signal_corr_train"}, indent=2))
    print(view.to_string())


if __name__ == "__main__":
    main()
