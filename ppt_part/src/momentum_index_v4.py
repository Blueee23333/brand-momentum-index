"""Brand Momentum Index v4: Google Trends + Instagram for all 30 brands.

Same two-step PCA as v3 (src/momentum_index_gt_ig.py), rebuilt on Blue's
updated data (new 30-brand list, Instagram for every brand):

Google Trends block   mom_4w, mom_8w, mom_12w, level_z
Instagram block       ig_eng_mom_4w, ig_eng_mom_8w, ig_post_mom_8w, ig_eng_level_z

Engagement = likes + 2 x comments. For brands whose like counts are hidden on
most posts (< 60 % of posts show likes) engagement uses comments only, so a
brand's series is not broken by posts with and without visible likes.

Content signals (caption hype from bge-m3 and visual novelty from CLIP image
embeddings, computed in Blue's pipeline) are not mixed into the index: they
describe *what* the brand posts, not how much traction it has. They are
reported next to the index as drivers ("content refresh" flags).

Every signal at week t uses weeks <= t only. PCA weights are fitted on
training weeks (<= CUTOFF, the 80 % split).

Outputs (outputs/v4_index/):
  momentum_index_weekly.csv, momentum_index_current.csv,
  cusum_change_points.csv, index_meta.json, weekly_social_v4.csv
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.decomposition import PCA
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mini_parquet import read_parquet  # noqa: E402

SEASON = 52
GT_SIGNALS = ["mom_4w", "mom_8w", "mom_12w", "level_z"]
IG_SIGNALS = ["ig_eng_mom_4w", "ig_eng_mom_8w", "ig_post_mom_8w", "ig_eng_level_z"]
SIGNALS = GT_SIGNALS + IG_SIGNALS
GREEN, RED, MOVE, LOOKBACK = 55.0, 45.0, 5.0, 4
TRAIN_SHARE = 0.8
LIKES_VISIBLE_MIN = 0.6
AMBIGUOUS = {
    "CASE": "common English word",
    "JURA": "also a mountain range / Swiss canton",
    "USM": "also a university and other acronyms",
    "STANLEY": "common first name / place name",
    "KRUG": "common surname",
}
OUT = Path("outputs/v4_index")


def _wlog(raw, end, n):
    return np.log1p(raw[end - n + 1: end + 1].mean(axis=0))


def _level_z(raw, t):
    logs = np.log1p(raw)
    win = logs[t - SEASON + 1: t + 1]
    cur = np.log1p(raw[t - 3: t + 1].mean(axis=0))
    sd = win.std(axis=0)
    return np.where(sd > 1e-9, (cur - win.mean(axis=0)) / np.where(sd > 1e-9, sd, 1), 0.0)


def cusum(x, fit_len, k=0.5, h=4.0):
    x = np.nan_to_num(np.asarray(x, float))
    base = x[:fit_len]
    mu, sd = base.mean(), base.std()
    sd = sd if sd > 1e-8 else 1.0
    pos = neg = 0.0
    flags = np.zeros(len(x), dtype=int)
    for i, v in enumerate((x - mu) / sd):
        pos = max(0.0, pos + v - k)
        neg = min(0.0, neg + v + k)
        if pos > h:
            flags[i], pos, neg = 1, 0.0, 0.0
        elif neg < -h:
            flags[i], pos, neg = -1, 0.0, 0.0
    return flags


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    trends = pd.read_csv("data/processed/google_trends_3yr_raw.csv", parse_dates=["week"]).set_index("week").sort_index()
    brands = list(trends.columns)
    weeks = trends.index
    gt = trends.to_numpy(float)
    cut_idx = int(round(len(weeks) * TRAIN_SHARE)) - 1
    cutoff = weeks[cut_idx]

    # ---- weekly social panel -------------------------------------------------
    mm = read_parquet("data/processed/weekly_multimodal_features.parquet")
    mm["week"] = pd.to_datetime(mm["week"])
    posts_raw = pd.read_csv("data/processed/instagram_brand_post_metrics.csv")
    vis = posts_raw.groupby("brand_name")["like_count"].apply(lambda s: s.notna().mean())
    comments_only = sorted(vis[vis < LIKES_VISIBLE_MIN].index)
    mm["engagement"] = np.where(mm["brand_name"].isin(comments_only),
                                2 * mm["total_comments"].fillna(0),
                                mm["total_likes"].fillna(0) + 2 * mm["total_comments"].fillna(0))
    mm.drop(columns=[]).to_csv(OUT / "weekly_social_v4.csv", index=False)
    piv = lambda c: mm.pivot(index="week", columns="brand_name", values=c).reindex(index=weeks, columns=brands)
    inter = piv("engagement").fillna(0).to_numpy(float)
    posts = piv("post_count").fillna(0).to_numpy(float)
    hype = piv("nlp_hype_score")
    drift = piv("nlp_semantic_drift")
    novelty = piv("visual_novelty_score")
    active = mm.groupby("brand_name")["is_active_week"].sum().reindex(brands).fillna(0)

    # ---- signals ---------------------------------------------------------------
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
    frame = pd.DataFrame(rows)
    fit = frame[frame["week"] <= cutoff]

    def block(signals, anchor):
        sc = StandardScaler().fit(fit[signals].to_numpy(float))
        zfit = sc.transform(fit[signals].to_numpy(float)).clip(-6, 6)
        p = PCA(n_components=len(signals), random_state=42).fit(zfit)
        w = p.components_[0]
        sg = 1.0 if w[signals.index(anchor)] >= 0 else -1.0
        r = sg * (sc.transform(frame[signals].to_numpy(float)).clip(-6, 6) @ w)
        m = frame.index.isin(fit.index)
        r = (r - r[m].mean()) / r[m].std()
        return r, dict(zip(signals, map(float, sg * w))), p.explained_variance_ratio_

    s, s_load, s_ev = block(GT_SIGNALS, "mom_8w")
    i, i_load, i_ev = block(IG_SIGNALS, "ig_eng_mom_8w")
    m = frame.index.isin(fit.index)
    rho_si = float(np.corrcoef(s[m], i[m])[0, 1])
    combined = (s + i) / np.sqrt(2 + 2 * rho_si)
    frame["google_trends_score"] = 50 + 10 * s
    frame["instagram_score"] = 50 + 10 * i
    frame["momentum_index"] = np.clip(50 + 10 * combined, 0, 100)
    # single 8-signal PCA, for the method comparison in the report
    sc8 = StandardScaler().fit(fit[SIGNALS].to_numpy(float))
    p8 = PCA(n_components=2, random_state=42).fit(sc8.transform(fit[SIGNALS].to_numpy(float)).clip(-6, 6))

    # next-8-week Google Trends change (descriptive check only)
    nxt = np.full((len(weeks), len(brands)), np.nan)
    for t in range(len(weeks) - 8):
        nxt[t] = _wlog(gt, t + 8, 8) - _wlog(gt, t, 8)
    frame["next8_gt_change"] = nxt[frame["t"].to_numpy(), frame["brand_name"].map(brands.index).to_numpy()]

    # content signals: 4-week mean vs the brand's own previous 12 weeks
    def recent_vs_prior(p, t):
        a = p.iloc[t - 3: t + 1].mean()
        b = p.iloc[t - 15: t - 3]
        return (a - b.mean()) / b.std().replace(0, np.nan)

    # ---- CUSUM on each brand's index ------------------------------------------
    cps = []
    fit_len = int((frame.drop_duplicates("week")["week"] <= cutoff).sum())
    for brand, g in frame.sort_values("week").groupby("brand_name"):
        for w, fl in zip(g["week"], cusum(g["momentum_index"].to_numpy(), fit_len)):
            if fl:
                cps.append({"brand_name": brand, "week": w.date(), "direction": "up" if fl > 0 else "down"})
    cps = pd.DataFrame(cps)
    cps.to_csv(OUT / "cusum_change_points.csv", index=False)

    # ---- current view -----------------------------------------------------------
    last = frame["t"].max()
    now = frame[frame["t"] == last].set_index("brand_name")
    prev = frame[frame["t"] == last - LOOKBACK].set_index("brand_name")
    v = pd.DataFrame(index=now.index)
    v["index_now"] = now["momentum_index"].round(1)
    v["index_4w_ago"] = prev["momentum_index"].round(1)
    v["change_4w"] = (v["index_now"] - v["index_4w_ago"]).round(1)
    v["google_trends_score"] = now["google_trends_score"].round(1)
    v["instagram_score"] = now["instagram_score"].round(1)
    v["alert"] = np.where((v["index_now"] >= GREEN) & (v["change_4w"] >= MOVE), "Gaining traction",
                          np.where((v["index_now"] <= RED) & (v["change_4w"] <= -MOVE), "Losing momentum",
                                   "Stable / mixed"))
    up = v["alert"] != "Losing momentum"
    v["driver"] = np.where(up == (v["instagram_score"] > v["google_trends_score"]), "Instagram-led", "Google Trends-led")
    v["caption_hype_z"] = recent_vs_prior(hype, last).round(2)
    v["caption_shift_z"] = recent_vs_prior(drift, last).round(2)
    nov_cov = (novelty > 0).sum()
    v["has_image_features"] = (nov_cov >= 26).reindex(v.index)
    v["visual_novelty_z"] = recent_vs_prior(novelty, last).where(v["has_image_features"]).round(2)
    v["content_refresh"] = (v[["caption_shift_z", "visual_novelty_z"]].max(axis=1) >= 1.0)
    zero_share = (trends.iloc[-12:] == 0).mean()
    v["ig_active_weeks"] = active.astype(int)
    v["engagement_basis"] = np.where(v.index.isin(comments_only), "comments only (likes hidden)", "likes + 2 x comments")
    flags = []
    for b in v.index:
        f = []
        if b in AMBIGUOUS:
            f.append("ambiguous search term: " + AMBIGUOUS[b])
        if zero_share[b] > 0.25:
            f.append("sparse Google Trends (>25% zero weeks)")
        if active[b] < 60:
            f.append("few Instagram posts")
        flags.append("; ".join(f))
    v["data_flags"] = flags
    v["confidence"] = np.where(v["data_flags"] != "", "low", "normal")
    last_cp = cps.sort_values("week").groupby("brand_name").tail(1).set_index("brand_name")
    v["last_shift"] = [f"{'Up' if last_cp.loc[b, 'direction'] == 'up' else 'Down'} · {last_cp.loc[b, 'week']}"
                       if b in last_cp.index else "None" for b in v.index]
    v["gt_change_last_8w_pct"] = ((gt[-8:].mean(0) + 1) / (gt[-16:-8].mean(0) + 1) * 100 - 100).round(0)
    v["gt_change_same_window_last_year_pct"] = ((gt[-60:-52].mean(0) + 1) / (gt[-68:-60].mean(0) + 1) * 100 - 100).round(0)
    v = v.sort_values("index_now", ascending=False)
    v.insert(0, "rank", range(1, len(v) + 1))
    v.reset_index().to_csv(OUT / "momentum_index_current.csv", index=False)
    frame.drop(columns=["t"]).to_csv(OUT / "momentum_index_weekly.csv", index=False)

    test = frame[(frame["week"] > cutoff) & frame["next8_gt_change"].notna()]
    rho = test.groupby("week").apply(lambda g: g["momentum_index"].corr(g["next8_gt_change"], method="spearman")).mean()
    meta = {
        "as_of": str(weeks[last].date()), "fit_cutoff": str(cutoff.date()),
        "n_brands": len(brands), "index_weeks": int(frame["week"].nunique()),
        "comments_only_brands": comments_only,
        "google_trends_loadings": s_load, "google_trends_pc1_variance": float(s_ev[0]),
        "instagram_loadings": i_load, "instagram_pc1_variance": float(i_ev[0]),
        "corr_gt_vs_ig_score": rho_si,
        "single_pca_pc1_loadings": dict(zip(SIGNALS, map(float, p8.components_[0]))),
        "single_pca_variance": list(map(float, p8.explained_variance_ratio_)),
        "image_feature_brands": int(v["has_image_features"].sum()),
        "test_spearman_index_vs_next8_gt": float(rho),
        "alerts": v["alert"].value_counts().to_dict(),
    }
    (OUT / "index_meta.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps(meta, indent=2))
    pd.set_option("display.width", 250)
    print(v.drop(columns=["data_flags", "engagement_basis"]).to_string())


if __name__ == "__main__":
    main()
