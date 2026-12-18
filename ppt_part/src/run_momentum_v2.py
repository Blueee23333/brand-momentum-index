#!/usr/bin/env python3
"""Run the v2 Brand Momentum experiment end to end.

    python3 src/run_momentum_v2.py                       # sklearn models only
    python3 src/run_momentum_v2.py --with sarimax prophet lstm chronos

Outputs go to outputs/v2/: metrics, per-week metrics, bootstrap tests, social
ablation, watchlist, CUSUM change points and RESULTS.md (auto-generated report).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import momentum_models_v2 as M  # noqa: E402
from src.momentum_v2 import (  # noqa: E402
    AMBIGUOUS_QUERIES, ENGAGEMENT_FEATURES, FEATURES_PATH, IMAGE_FEATURES,
    RAW_TRENDS_PATH, SEARCH_FEATURES, SOCIAL_FEATURES, TEXT_FEATURES,
    block_bootstrap_diff, build_samples, cusum_change_points, direction_accuracy,
    load_raw_trends, load_social, make_split, per_week_metrics, safe_spearman,
    social_coverage, summarise, _social_arrays,
)

LOG = logging.getLogger("run_momentum_v2")
BASE_MODELS = {
    "ZeroChange (persistence)": M.zero_change,
    "SeasonalNaive": M.seasonal_naive,
    "MomentumContinuation": M.momentum_continuation,
    "EqualWeightIndex": M.equal_weight_index,
    "PCAIndex": M.pca_index,
    "Ridge": M.ridge,
    "GradientBoosting": M.gradient_boosting,
}
OPTIONAL = {"sarimax": ("SARIMAX", M.sarimax), "prophet": ("Prophet", M.prophet),
            "lstm": ("LSTM", M.lstm), "chronos": ("Chronos2", M.chronos2)}
RANKING_BASELINE = "MomentumContinuation"
SELECTABLE = ("EqualWeightIndex", "PCAIndex", "Ridge", "GradientBoosting", "LSTM",
              "Chronos2", "SARIMAX")  # Prophet left out: too slow to refit for validation
SOCIAL_MIN_TRAIN_WEEKS = 52
ALERT_TOP_N = 6  # Green = top 6 of 30 by predicted momentum (if predicted > 0); Red = bottom 6 (if < 0)


def run_models(models: Dict, train: pd.DataFrame, test: pd.DataFrame, horizon: int,
               ctx: dict) -> pd.DataFrame:
    preds = test[["brand_name", "origin_idx", "origin_week", "target",
                  "ambiguous_query"]].copy()
    for name, fn in models.items():
        LOG.info("  model %s", name)
        preds[name] = fn(train, test, horizon, features=SEARCH_FEATURES, **ctx)
    return preds


def evaluate_block(preds: pd.DataFrame, model_names: List[str], horizon: int,
                   tag: dict) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    summary, weekly_all, boot = [], [], []
    weekly = {}
    for name in model_names:
        frame = preds.rename(columns={name: "prediction"})
        s = summarise(frame)
        clean = frame[frame["ambiguous_query"] == 0]
        s["spearman_mean_excl_ambiguous"] = summarise(clean)["spearman_mean"]
        summary.append({**tag, "model": name, **s})
        w = per_week_metrics(frame)
        w.insert(0, "model", name)
        weekly[name] = w.set_index("origin_idx")
        weekly_all.append(w.assign(**tag))
    base = weekly.get(RANKING_BASELINE)
    for name in model_names:
        if base is None or name == RANKING_BASELINE:
            continue
        for metric in ("spearman", "ndcg_at_10"):
            res = block_bootstrap_diff(weekly[name][metric], base[metric], block=horizon)
            boot.append({**tag, "model": name, "vs": RANKING_BASELINE,
                         "metric": metric, **res})
    zero = preds["ZeroChange (persistence)"] if "ZeroChange (persistence)" in preds else None
    if zero is not None:
        err0 = (preds["target"] - zero).abs().groupby(preds["origin_idx"]).mean()
        for name in model_names:
            if name.startswith("ZeroChange"):
                continue
            err = (preds["target"] - preds[name]).abs().groupby(preds["origin_idx"]).mean()
            res = block_bootstrap_diff(err0, err, block=horizon)  # >0 => model better
            boot.append({**tag, "model": name, "vs": "ZeroChange (persistence)",
                         "metric": "mae_reduction", **res})
    return pd.DataFrame(summary), pd.concat(weekly_all), pd.DataFrame(boot)


def select_model(samples: pd.DataFrame, split, horizon: int, ctx: dict,
                 candidates: Dict) -> tuple[str, pd.DataFrame]:
    """Pick the final model on a validation slice inside the training period."""
    o = samples["origin_idx"].to_numpy()
    train_mask = split.train_origin(o) & samples["target"].notna().to_numpy()
    tr_origins = np.sort(samples.loc[train_mask, "origin_idx"].unique())
    val_start = tr_origins[int(len(tr_origins) * 0.8)]
    inner = samples[train_mask & (o + horizon <= val_start)]
    val = samples[train_mask & (o >= val_start)]
    rows = []
    for name, fn in candidates.items():
        frame = val[["origin_idx", "target"]].copy()
        frame["prediction"] = fn(inner, val, horizon, features=SEARCH_FEATURES,
                                 **{**ctx, "cutoff_idx": int(val_start)})
        rows.append({"model": name, **summarise(frame)})
    table = pd.DataFrame(rows).sort_values("spearman_mean", ascending=False)
    return str(table.iloc[0]["model"]), table


ENGAGEMENT_SETS = {
    "search only": SEARCH_FEATURES,
    "search + engagement": SEARCH_FEATURES + ENGAGEMENT_FEATURES,
    # brand-relative changes only: robust to cross-brand differences in follower
    # base and to accounts that hide like counts
    "search + engagement changes": SEARCH_FEATURES + (
        "soc_posts_change", "soc_eng_change", "soc_eng_velocity_8w"),
}
EMBEDDING_SETS = {
    "search only": SEARCH_FEATURES,
    "search + engagement": SEARCH_FEATURES + ENGAGEMENT_FEATURES,
    "search + text (bge-m3)": SEARCH_FEATURES + TEXT_FEATURES,
    "search + engagement + text": SEARCH_FEATURES + ENGAGEMENT_FEATURES + TEXT_FEATURES,
}


def social_experiment(samples: pd.DataFrame, split, horizon: int, brands: List[str],
                      ctx: dict, use_optional: Dict,
                      feature_sets: Dict = EMBEDDING_SETS,
                      panel: str = "social panel") -> tuple[pd.DataFrame, pd.DataFrame]:
    """Ablation: same brands, same split, Ridge and GBM with/without social features."""
    o = samples["origin_idx"].to_numpy()
    sub = samples["brand_name"].isin(brands).to_numpy()
    train = samples[sub & split.train_origin(o)]
    test = samples[sub & split.test_origin(o)]
    preds = test[["brand_name", "origin_idx", "target"]].copy()
    for label, feats in feature_sets.items():
        preds[f"Ridge: {label}"] = M.ridge(train, test, horizon, features=feats)
        preds[f"GBM: {label}"] = M.gradient_boosting(train, test, horizon, features=feats)
    all_train = samples[split.train_origin(o)]
    preds["Ridge: search only, trained on all 30"] = M.ridge(
        all_train, test, horizon, features=SEARCH_FEATURES)
    preds["MomentumContinuation (baseline)"] = M.momentum_continuation(
        train, test, horizon)
    if "chronos" in use_optional:
        preds["Chronos2: search only"] = M.chronos2(train, test, horizon, **ctx)
        preds["Chronos2: + social covariates"] = M.chronos2(
            train, test, horizon, **{**ctx, "social_long": ctx["social_df"]})
    if "lstm" in use_optional:
        preds["LSTM: search only"] = M.lstm(train, test, horizon, **ctx)
        preds["LSTM: + social channels"] = M.lstm(
            train, test, horizon, **{**ctx, "social_wide": ctx["social_wide_all"]})
    models = [c for c in preds.columns if ": " in c or "(baseline)" in c]

    def weekly_spearman(col):
        return preds.groupby("origin_idx").apply(
            lambda g: safe_spearman(g["target"], g[col]), include_groups=False)

    def weekly_mae(col):
        return (preds["target"] - preds[col]).abs().groupby(preds["origin_idx"]).mean()

    rows, boot = [], []
    for m in models:
        err = (preds["target"] - preds[m]).abs()
        temporal = np.nanmean([safe_spearman(g["target"], g[m])
                               for _, g in preds.groupby("brand_name")])
        rows.append({"panel": panel, "n_brands": len(brands), "model": m,
                     "spearman_xs": float(np.nanmean(weekly_spearman(m))),
                     "temporal_spearman": float(temporal),
                     "mae": float(err.mean()),
                     "direction_accuracy": direction_accuracy(preds["target"], preds[m]),
                     "n_train_rows": len(train), "n_test_rows": len(test)})
    for family in ("Ridge", "GBM"):
        ref = f"{family}: search only"
        for label in feature_sets:
            m = f"{family}: {label}"
            if m == ref:
                continue
            r1 = block_bootstrap_diff(weekly_mae(ref), weekly_mae(m), block=horizon)
            r2 = block_bootstrap_diff(weekly_spearman(m), weekly_spearman(ref), block=horizon)
            boot.append({"panel": panel, "model": m, "vs": ref,
                         "metric": "mae_reduction", **r1})
            boot.append({"panel": panel, "model": m, "vs": ref,
                         "metric": "spearman_gain", **r2})
    return pd.DataFrame(rows), pd.DataFrame(boot)


def build_watchlist(trends: pd.DataFrame, social: pd.DataFrame, horizon: int,
                    model_name: str, models: Dict, ctx: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    n = len(trends)
    last = n - 1
    samples = build_samples(trends, horizon, stats_end_idx=last, social=social)
    train = samples[samples["origin_idx"] + horizon <= last]
    now = samples[samples["origin_idx"] == last]
    pred = models[model_name](train, now, horizon, features=SEARCH_FEATURES,
                              **{**ctx, "cutoff_idx": last})
    pca = M.CompositeIndex("pca").fit(train)
    out = now[["brand_name", "mom_4w", "mom_8w", "yoy_momentum", "zero_share_12w"]].copy()
    out["predicted_log_change"] = pred
    out["predicted_change_pct"] = (np.expm1(pred) * 100).round(1)
    out["momentum_score_0_100"] = (pd.Series(pred).rank(pct=True).to_numpy() * 100).round(0)
    out["pca_index_score"] = pca.score(now).round(3)
    out["recent_8w_change_pct"] = (np.expm1(out["mom_8w"]) * 100).round(1)
    out["last_year_same_window_pct"] = (np.expm1(out["yoy_momentum"]) * 100).round(1)
    # Alerts are rank-based: the models rank brands better than chance but their
    # point magnitudes are not better than persistence (see RESULTS.md), so the
    # % change is shown as indicative only.
    order = pd.Series(pred).rank(ascending=False, method="first").to_numpy()
    n_b = len(pred)
    out["alert"] = np.where((order <= ALERT_TOP_N) & (pred > 0), "Green Alert (gaining)",
                            np.where((order > n_b - ALERT_TOP_N) & (pred < 0),
                                     "Red Alert (losing)", "Neutral"))
    # CUSUM on the 4-week momentum series; reference period = training weeks
    full = build_samples(trends, 4, stats_end_idx=last)  # mom_4w for every origin
    cps = []
    fit_len = int(round(n * 0.8)) - 1 - full["origin_idx"].min()
    for brand, g in full.groupby("brand_name"):
        g = g.sort_values("origin_idx")
        flags = cusum_change_points(g["mom_4w"].to_numpy(), fit_len=max(fit_len, 8))
        for week, f in zip(g["origin_week"], flags):
            if f:
                cps.append({"brand_name": brand, "week": week,
                            "direction": "up" if f > 0 else "down"})
    cps = pd.DataFrame(cps, columns=["brand_name", "week", "direction"])
    recent = cps[cps["week"] > trends.index[last] - pd.Timedelta(weeks=12)]
    latest = recent.sort_values("week").groupby("brand_name").tail(1).set_index("brand_name")
    out["cusum_last_12w"] = out["brand_name"].map(
        lambda b: f"{latest.loc[b, 'direction']} @ {latest.loc[b, 'week'].date()}"
        if b in latest.index else "")
    cov = social_coverage(social)
    out["social_active_weeks"] = out["brand_name"].map(cov["active_weeks"]).fillna(0).astype(int)
    flags = []
    for _, r in out.iterrows():
        f = []
        if r["brand_name"] in AMBIGUOUS_QUERIES:
            f.append("ambiguous query: " + AMBIGUOUS_QUERIES[r["brand_name"]])
        if r["zero_share_12w"] > 0.25:
            f.append("sparse search data (>25% zero weeks)")
        flags.append("; ".join(f))
    out["data_flags"] = flags
    out["confidence"] = np.where(out["data_flags"] != "", "low", "normal")
    out["reason"] = out.apply(_reason, axis=1)
    out = out.sort_values("predicted_log_change", ascending=False)
    out.insert(0, "rank", range(1, len(out) + 1))
    keep = ["rank", "brand_name", "alert", "confidence", "predicted_change_pct", "momentum_score_0_100",
            "recent_8w_change_pct", "last_year_same_window_pct", "pca_index_score",
            "cusum_last_12w", "social_active_weeks", "data_flags", "reason"]
    return out[keep], cps


INDEX_GREEN, INDEX_RED, INDEX_MOVE = 55.0, 45.0, 5.0  # T-score points


def early_warning_view(trends: pd.DataFrame, horizon: int, cutoff_idx: int,
                       lookback: int = 4) -> tuple[pd.DataFrame, dict]:
    """Brief's 'canary in the coal mine' view from the PCA Momentum Index.

    Index fitted on training weeks only (origins <= cutoff); every brand is
    scored now and ``lookback`` weeks ago.  Green = index >= 55 and up >= 5
    points; Red = index <= 45 and down >= 5 points (half a standard deviation);
    otherwise Stable/mixed.
    Also measures, on the test weeks, how the index relates to the next-h-week
    change (weekly cross-brand Spearman).
    """
    last = len(trends) - 1
    samples = build_samples(trends, horizon, stats_end_idx=last)
    idx = M.MomentumIndex().fit(samples[samples["origin_idx"] <= cutoff_idx])
    samples["momentum_index"] = idx.score(samples)
    split = make_split(len(trends), horizon)
    test = samples[split.test_origin(samples["origin_idx"].to_numpy())]
    rho = test.groupby("origin_idx").apply(
        lambda g: safe_spearman(g["momentum_index"], g["target"])).mean()
    now = samples[samples["origin_idx"] == last].set_index("brand_name")
    before = samples[samples["origin_idx"] == last - lookback].set_index("brand_name")
    view = pd.DataFrame({
        "momentum_index_now": now["momentum_index"].round(1),
        f"momentum_index_{lookback}w_ago": before["momentum_index"].reindex(now.index).round(1),
    })
    view["change_vs_prior"] = (view["momentum_index_now"]
                               - view[f"momentum_index_{lookback}w_ago"]).round(1)
    view["signal"] = np.where(
        (view["momentum_index_now"] >= INDEX_GREEN) & (view["change_vs_prior"] >= INDEX_MOVE),
        "Green: gaining traction",
        np.where((view["momentum_index_now"] <= INDEX_RED)
                 & (view["change_vs_prior"] <= -INDEX_MOVE),
                 "Red: losing momentum", "Stable / mixed"))
    view = view.sort_values("momentum_index_now", ascending=False).reset_index()
    view.insert(0, "rank", range(1, len(view) + 1))
    info = {"loadings": idx.loadings(), "explained_variance": idx.explained_variance,
            "test_spearman_with_next_change": float(rho), "lookback_weeks": lookback,
            "fit_cutoff": str(trends.index[cutoff_idx].date())}
    return view, info


def _reason(r) -> str:
    parts = [f"search {r['recent_8w_change_pct']:+.0f}% over the last 8 weeks",
             f"same window last year {r['last_year_same_window_pct']:+.0f}%"]
    if r["cusum_last_12w"]:
        parts.append(f"CUSUM {r['cusum_last_12w']}")
    if r["data_flags"]:
        parts.append("caution: " + r["data_flags"])
    return "; ".join(parts)


def fmt_table(df: pd.DataFrame, floatfmt: str = ".3f") -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for _, r in df.iterrows():
        cells = []
        for c in cols:
            v = r[c]
            if isinstance(v, (float, np.floating)):
                cells.append("" if pd.isna(v) else format(v, floatfmt))
            else:
                cells.append(str(v))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--trends", type=Path, default=RAW_TRENDS_PATH)
    ap.add_argument("--features", type=Path, default=FEATURES_PATH)
    ap.add_argument("--output-dir", type=Path, default=Path("outputs/v2"))
    ap.add_argument("--horizons", type=int, nargs="+", default=[4, 8, 12])
    ap.add_argument("--primary-horizon", type=int, default=8)
    ap.add_argument("--with", dest="optional", nargs="*", default=[],
                    choices=sorted(OPTIONAL))
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    out = args.output_dir
    out.mkdir(parents=True, exist_ok=True)

    trends = load_raw_trends(args.trends)
    social = load_social(args.features)
    cov = social_coverage(social)
    social_brands = cov[cov["active_weeks"] >= SOCIAL_MIN_TRAIN_WEEKS].index.tolist()
    if "has_text" in social.columns:
        emb = set(social.loc[social["has_text"] == 1, "brand_name"])
    elif "has_text_image" in social.columns:
        emb = set(social.loc[social["has_text_image"] == 1, "brand_name"])
    else:
        emb = set(social.loc[social[["nlp_hype_score", "visual_novelty_score"]]
                             .abs().sum(axis=1) > 0, "brand_name"])
    embed_brands = [b for b in social_brands if b in emb]
    cov.to_csv(out / "social_coverage.csv")

    models = dict(BASE_MODELS)
    for key in args.optional:
        name, fn = OPTIONAL[key]
        if not M.available(M.OPTIONAL_REQUIREMENTS[name]):
            raise SystemExit(f"--with {key} needs `{M.OPTIONAL_REQUIREMENTS[name]}`")
        models[name] = fn
    social_wide_all = _social_arrays(social, trends.index, list(trends.columns))

    summaries, weeklies, boots, selections = [], [], [], []
    social_rows, social_boot = [], []
    schemes = [("80/20 split", dict(train_frac=0.8)),
               ("52-week holdout (TA check)", dict(holdout_weeks=52))]
    primary_selected = None
    for scheme, kw in schemes:
        for h in args.horizons:
            split = make_split(len(trends), h, **kw)
            LOG.info("== %s, horizon %d, cutoff %s", scheme, h,
                     trends.index[split.cutoff_idx].date())
            samples = build_samples(trends, h, split.cutoff_idx, social)
            o = samples["origin_idx"].to_numpy()
            train, test = samples[split.train_origin(o)], samples[split.test_origin(o)]
            ctx = dict(trends=trends, cutoff_idx=split.cutoff_idx, epochs=args.epochs,
                       seed=args.seed, social_df=social, social_wide_all=social_wide_all)
            preds = run_models(models, train, test, h, ctx)
            tag = {"scheme": scheme, "horizon": h,
                   "cutoff": str(trends.index[split.cutoff_idx].date()),
                   "n_train_rows": len(train)}
            s, w, b = evaluate_block(preds, list(models), h, tag)
            summaries.append(s); weeklies.append(w); boots.append(b)
            preds.to_csv(out / f"predictions_{'8020' if 'train_frac' in kw else 'h52'}_h{h}.csv",
                         index=False)
            cands = {k: v for k, v in models.items() if k in SELECTABLE}
            chosen, table = select_model(samples, split, h, ctx, cands)
            selections.append(table.assign(scheme=scheme, horizon=h, selected=chosen))
            if scheme.startswith("80/20") and h == args.primary_horizon:
                primary_selected = chosen
            panels = [(f"engagement panel ({len(social_brands)} brands)",
                       social_brands, ENGAGEMENT_SETS),
                      (f"text panel ({len(embed_brands)} brands)",
                       embed_brands, EMBEDDING_SETS)]
            for pname, pbrands, fsets in panels:
                if len(pbrands) < 2:
                    continue
                sr, sb = social_experiment(samples, split, h, pbrands, ctx,
                                           args.optional, fsets, pname)
                social_rows.append(sr.assign(scheme=scheme, horizon=h))
                social_boot.append(sb.assign(scheme=scheme, horizon=h))

    summary = pd.concat(summaries, ignore_index=True)
    boot = pd.concat(boots, ignore_index=True)
    selection = pd.concat(selections, ignore_index=True)
    summary.to_csv(out / "metrics_summary.csv", index=False)
    pd.concat(weeklies).to_csv(out / "metrics_per_week.csv", index=False)
    boot.to_csv(out / "bootstrap_tests.csv", index=False)
    selection.to_csv(out / "model_selection_validation.csv", index=False)
    social_tab = pd.concat(social_rows, ignore_index=True) if social_rows else pd.DataFrame()
    social_bt = pd.concat(social_boot, ignore_index=True) if social_boot else pd.DataFrame()
    social_tab.to_csv(out / "social_ablation.csv", index=False)
    social_bt.to_csv(out / "social_ablation_bootstrap.csv", index=False)

    h = args.primary_horizon
    ctx = dict(trends=trends, epochs=args.epochs, seed=args.seed, social_df=social,
               social_wide_all=social_wide_all)
    watch, cps = build_watchlist(trends, social, h, primary_selected, models, ctx)
    watch.to_csv(out / f"watchlist_{h}w.csv", index=False)
    ew, ew_info = early_warning_view(trends, h, make_split(len(trends), h).cutoff_idx)
    ew = ew.merge(watch[["brand_name", "alert"]].rename(
        columns={"alert": f"forecast_alert_{h}w"}), on="brand_name", how="left")
    ew.to_csv(out / "momentum_index_current.csv", index=False)
    cps.to_csv(out / "cusum_change_points.csv", index=False)
    pca_train = build_samples(trends, h, len(trends) - 1)
    pca_train = pca_train[pca_train["origin_idx"] + h <= len(trends) - 1]
    pca = M.CompositeIndex("pca").fit(pca_train)
    meta = {"primary_horizon": h, "selected_model": primary_selected,
            "pca_loadings": pca.loadings(),
            "pca_explained_variance": pca.explained_variance,
            "social_brands": social_brands, "embedding_brands": embed_brands, "optional_models": args.optional,
            "momentum_index": ew_info}
    (out / "run_meta.json").write_text(json.dumps(meta, indent=2, default=str))
    write_report(out, summary, boot, selection, social_tab, social_bt, watch, cov,
                 meta, trends, ew)
    LOG.info("Done. Selected model for watchlist: %s. See %s", primary_selected,
             out / "RESULTS.md")


def write_report(out: Path, summary, boot, selection, social_tab, social_bt, watch,
                 cov, meta, trends, ew=None) -> None:
    h = meta["primary_horizon"]
    cols = ["model", "spearman_mean", "ndcg_at_10_mean", "precision_at_5_mean",
            "direction_accuracy", "mae", "spearman_mean_excl_ambiguous"]
    L = ["# Brand Momentum Index v2: results", "",
         "_Auto-generated by `src/run_momentum_v2.py`. Do not edit by hand._", "",
         "## Setup", "",
         f"- Brands: {trends.shape[1]}; weeks: {len(trends)} "
         f"({trends.index[0].date()} to {trends.index[-1].date()}).",
         "- Target: y = log1p(mean next h weeks) - log1p(mean last h weeks) of each "
         "brand's raw Google Trends interest (exp(y)-1 = % change).",
         "- Split: chronological 80/20 on weeks; a training sample is used only if its "
         "target window ends on or before the cutoff. Second scheme: 52-week holdout "
         "(the TA's 'use data one year ago to predict now' check).",
         "- Ranking metrics are computed across the 30 brands for each test week and "
         "averaged; NDCG@10 uses rank-based relevance.",
         f"- Optional models run: {', '.join(meta['optional_models']) or 'none'}.", ""]
    for scheme in summary["scheme"].unique():
        L += [f"## Test results: {scheme}", ""]
        for hh in sorted(summary["horizon"].unique()):
            s = summary[(summary["scheme"] == scheme) & (summary["horizon"] == hh)]
            L += [f"### Horizon {hh} weeks (cutoff {s['cutoff'].iloc[0]}, "
                  f"{s['n_test_origins'].iloc[0]} test weeks, "
                  f"{s['n_train_rows'].iloc[0]} training rows)", "",
                  fmt_table(s[cols].sort_values("spearman_mean", ascending=False)), ""]
    b = boot[(boot["scheme"] == "80/20 split") & (boot["horizon"] == h)]
    L += [f"## Significance (80/20, h={h}, circular block bootstrap over test weeks, block = h)", "",
          "`diff` > 0 means the model beats the reference; the 95% CI excludes 0 when "
          "the difference is reliable.", "",
          fmt_table(b[["model", "vs", "metric", "diff", "ci_low", "ci_high"]]), ""]
    sel = selection[(selection["scheme"] == "80/20 split") & (selection["horizon"] == h)]
    L += ["## Model selection (validation = last 20% of training origins)", "",
          fmt_table(sel[["model", "spearman_mean", "ndcg_at_10_mean", "mae"]]), "",
          f"Selected for the watchlist: **{meta['selected_model']}**.", "",
          "## PCA momentum index (full-data fit)", "",
          f"First component explains {meta['pca_explained_variance']:.1%} of the "
          "variance of the standardised momentum signals. Loadings: "
          + ", ".join(f"{k} {v:+.2f}" for k, v in meta["pca_loadings"].items()) + ".", ""]
    L += ["## Social signal coverage", "",
          fmt_table(cov.reset_index().head(8).astype(str)), "",
          f"Brands with >= {SOCIAL_MIN_TRAIN_WEEKS} active weeks (used in the social "
          f"experiment): {', '.join(meta['social_brands']) or 'none'}.", ""]
    if len(social_tab):
        st = social_tab[(social_tab["scheme"] == "80/20 split") & (social_tab["horizon"] == h)]
        sb = social_bt[(social_bt["scheme"] == "80/20 split") & (social_bt["horizon"] == h)]
        L += [f"## Social / pre-trained feature ablation (80/20, h={h})", "",
              "Each panel compares models trained on the same brands with and without "
              "social features. `spearman_xs` = weekly cross-sectional Spearman across "
              "the panel's brands.", ""]
        for pname in st["panel"].unique():
            L += [f"### {pname}", "",
                  fmt_table(st[st["panel"] == pname][["model", "spearman_xs", "mae",
                                                      "direction_accuracy",
                                                      "temporal_spearman"]]), "",
                  "Gain vs the same model family with search only (bootstrap, block = h):", "",
                  fmt_table(sb[sb["panel"] == pname][["model", "metric", "diff",
                                                      "ci_low", "ci_high"]]), ""]
    if ew is not None:
        mi = meta["momentum_index"]
        L += ["## PCA Brand Momentum Index: early-warning view (descriptive)", "",
              f"PCA on {', '.join(mi['loadings'])} (fit on weeks to {mi['fit_cutoff']}); "
              f"first component explains {mi['explained_variance']:.1%}. Loadings: "
              + ", ".join(f"{k} {v:+.2f}" for k, v in mi["loadings"].items())
              + f". Score = T-score on training weeks (50 = typical, 10 = 1 SD). Change = vs "
              f"{mi['lookback_weeks']} weeks ago. Green: >= {INDEX_GREEN:.0f} and up >= "
              f"{INDEX_MOVE:.0f}; Red: <= {INDEX_RED:.0f} and down >= {INDEX_MOVE:.0f}.", "",
              f"On the test weeks the index's weekly Spearman with the next {h}-week change "
              f"is {mi['test_spearman_with_next_change']:+.3f} (negative = high momentum "
              "tends to revert).", "",
              fmt_table(ew, ".1f"), ""]
    L += [f"## Watchlist: next {h} weeks (model: {meta['selected_model']})", "",
          "Alerts are rank-based (top/bottom 6 of 30). `predicted_change_pct` is "
          "indicative only: the models rank brands better than the baselines but do not "
          "beat persistence on absolute error.", "",
          fmt_table(watch[["rank", "brand_name", "alert", "confidence", "predicted_change_pct",
                           "recent_8w_change_pct", "last_year_same_window_pct",
                           "cusum_last_12w", "data_flags"]], ".1f"), ""]
    (out / "RESULTS.md").write_text("\n".join(L))


if __name__ == "__main__":
    main()
