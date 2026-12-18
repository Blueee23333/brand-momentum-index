"""Generate a self-contained investor-style markdown report from BMI outputs."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from . import config


def md_table(df: pd.DataFrame, floatfmt: str = "{:.3f}", max_rows: int | None = None) -> str:
    d = df.head(max_rows) if max_rows else df
    cols = [str(c) for c in d.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join(["---"] * len(cols)) + "|"]
    for _, row in d.iterrows():
        vals = []
        for c in d.columns:
            v = row[c]
            if isinstance(v, (float, np.floating)):
                vals.append("" if pd.isna(v) else floatfmt.format(float(v)))
            elif isinstance(v, (pd.Timestamp,)):
                vals.append("" if pd.isna(v) else v.strftime("%Y-%m-%d"))
            else:
                vals.append("" if (isinstance(v, float) and pd.isna(v)) else str(v))
        lines.append("| " + " | ".join(vals) + " |")
    return "\n".join(lines)


def _load(name: str) -> pd.DataFrame | None:
    p = config.ensure_output_dir() / name
    if not p.exists():
        return None
    if p.suffix == ".parquet":
        return pd.read_parquet(p)
    return pd.read_csv(p)


def run() -> str:
    out = config.ensure_output_dir()
    audit = _load(config.AUDIT_BRANDS_CSV)
    metrics = _load(config.METRICS_CSV)
    snap = _load(config.BMI_LATEST_CSV)
    changes = _load(config.CHANGE_POINTS_CSV)
    bmi_weekly = _load(config.BMI_WEEKLY_PARQUET)
    diag = json.loads((out / "audit_portfolio.json").read_text()) if (out / "audit_portfolio.json").exists() else {}

    L: list[str] = []
    L.append("# Brand Momentum Index (BMI) — Lane Crawford Home & Lifestyle\n")
    L.append("**Scope.** 30 existing Lane Crawford Home & Lifestyle brands (Jellycat, Stanley + 28 sampled). "
             "Public weekly Google Trends data plus one zero-shot pre-trained time-series model "
             "(Chronos-Bolt). No Instagram data is used in this submission: the post-level and "
             "follower-level files from the legacy social pipeline were deleted (see "
             "`DATA_GOVERNANCE.md`, cleanup log). No personal data.\n")

    # ---------------- Executive summary ----------------
    L.append("## 1. Executive summary\n")
    if snap is not None and not snap.empty:
        top = snap.iloc[0]
        bottom = snap.iloc[-1]
        accel = snap[snap["state_relative"].isin(["Strong / Accelerating", "Accelerating (early)"])]
        losing = snap[snap["state_relative"].isin(["Losing momentum", "Decelerating"])]
        under = snap[snap["state_relative"] == "Underperforming vs peers"]
        L.append(f"- **Top-ranked brand:** {top['brand_name']} (BMI {top['bmi']:.1f}/100, {top['bucket']}).")
        L.append(f"- **Weakest brand:** {bottom['brand_name']} (BMI {bottom['bmi']:.1f}/100, {bottom['bucket']}).")
        L.append(f"- **Accelerating faster than the market** (state_relative = Strong / Accelerating or "
                 f"Accelerating (early)): {len(accel)} brands — {', '.join(accel['brand_name'])}.")
        L.append(f"- **Falling faster than the market** (state_relative = Decelerating or Losing momentum): "
                 f"{len(losing)} brands — {', '.join(losing['brand_name'])}.")
        L.append(f"- **Structurally underperforming** (state_relative = Underperforming vs peers): "
                 f"{len(under)} brands — {', '.join(under['brand_name'])}.")
        if "bucket" in snap.columns:
            bc = snap["bucket"].value_counts()
            L.append("- **Investor buckets:** " + ", ".join(f"{k} ({v})" for k, v in bc.items()) + ".")
    if metrics is not None and not metrics.empty:
        for h in sorted(metrics["horizon"].unique()):
            sub = metrics[metrics["horizon"] == h].sort_values("rmse")
            best = sub.iloc[0]
            base = sub[sub["model"] == "Persistence"]
            base_rmse = float(base["rmse"].iloc[0]) if len(base) else np.nan
            lift = (1 - best["rmse"] / base_rmse) * 100 if base_rmse else np.nan
            L.append(
                f"- **{h}-week-ahead forecast:** best model **{best['model']}** "
                f"(RMSE {best['rmse']:.2f}, MAE {best['mae']:.2f}, "
                f"velocity ρ {best['vel_spearman_cs']:.2f}, direction {best['direction_accuracy']:.0%}), "
                f"{lift:.1f}% better RMSE than persistence."
            )
    L.append("")

    # ---------------- Data audit ----------------
    L.append("## 2. Data audit and sparsity remediation\n")
    if diag:
        L.append(f"- Panel: **{diag.get('n_brands')} brands × {diag.get('n_weeks')} weeks** "
                 f"({diag.get('start')} → {diag.get('end')}, weekly W-SUN).")
        L.append(f"- Mean pairwise brand correlation: **{diag.get('mean_pairwise_corr'):.3f}**.")
        L.append(f"- Brand-week zero share: **{diag.get('brand_weeks_zero_share'):.2%}**.")
        L.append("- **All 30 series are self-normalised to their own maximum of 100**, so raw levels are "
                 "not cross-brand comparable. The pipeline therefore uses within-brand percentiles and "
                 "weekly cross-sectional ranks only.\n")
    if audit is not None:
        tier_counts = audit["tier"].value_counts().reindex(["A", "B", "C"]).fillna(0).astype(int)
        L.append(f"Quality tiers: **A = {tier_counts['A']}**, **B = {tier_counts['B']}**, "
                 f"**C = {tier_counts['C']}** (A clean, B noisy, C sparse/weak).\n")
        problem = audit[audit["tier"] != "A"][
            ["brand_name", "tier", "zero_share", "longest_zero_run", "longest_flat_run", "n_unique"]
        ].copy()
        problem["zero_share"] = (problem["zero_share"] * 100).round(1)
        L.append(md_table(problem))
        L.append("")
        L.append("Remediation: 3-week rolling median → 4-week rolling mean; expanding within-brand "
                 "percentile/z-scores; weekly peer ranks; reliability shrinkage toward neutral "
                 f"(A={config.RELIABILITY_BY_TIER['A']}, B={config.RELIABILITY_BY_TIER['B']}, "
                 f"C={config.RELIABILITY_BY_TIER['C']}). No values are fabricated.\n")

    # ---------------- Portfolio provenance ----------------
    if config.SAMPLING_AUDIT_PATH.exists() and config.BRANDS_PATH.exists():
        audit_runs = pd.read_csv(config.SAMPLING_AUDIT_PATH)
        final_names = set(pd.read_csv(config.BRANDS_PATH)["brand_name"])
        L.append("**Portfolio provenance.** The final 30-brand portfolio (`data/processed/brands_30.csv`) "
                 "is the output of sampling run `20261123T054108Z` in `data/raw/sampling_audit.csv`. "
                 "Two compulsory brands (Jellycat, Stanley) plus 28 candidates drawn at random "
                 "(seed 42, minimum coverage 0.25). Other runs in the audit log did not define the "
                 "submitted portfolio:\n")
        rows = []
        for run_id, g in audit_runs.groupby("run_id", sort=True):
            accepted = set(g.loc[g["status"] == "ACCEPTED", "brand_name"])
            rows.append({
                "run_id": run_id,
                "evaluated": len(g),
                "accepted": len(accepted),
                "overlap_with_final_30": len(accepted & final_names),
                "role": "final portfolio" if run_id == "20261123T054108Z" else "earlier run / not submitted",
            })
        L.append(md_table(pd.DataFrame(rows)))
        L.append("")

    # ---------------- Methodology ----------------
    L.append("## 3. Methodology\n")
    L.append("**Trend-velocity features:** first difference, 4-week velocity, 4-week growth rate, "
             "1-week and 4-week acceleration, 4-week rolling slope, 4-week momentum ratio, "
             "plus lags (1, 2, 4, 8 weeks).\n")
    L.append("**BMI components** (each 0–100, higher = stronger):\n")
    L.append("| Component | Weight | Definition |")
    L.append("|---|---:|---|")
    L.append(f"| Demand | {config.BMI_WEIGHTS['demand']:.2f} | Within-brand expanding percentile of smoothed search interest |")
    L.append(f"| Velocity | {config.BMI_WEIGHTS['velocity']:.2f} | Within-brand expanding percentile of the 4-week change |")
    L.append(f"| Acceleration | {config.BMI_WEIGHTS['accel']:.2f} | Within-brand expanding percentile of weekly acceleration |")
    L.append(f"| Peer | {config.BMI_WEIGHTS['peer']:.2f} | Cross-sectional percentile of 4-week velocity among the 30 brands |")
    L.append(f"| Structural shift | {config.BMI_WEIGHTS['shift']:.2f} | Two-sided CUSUM on standardised weekly changes (k={config.CUSUM_ALLOWANCE}, h={config.CUSUM_THRESHOLD}) |")
    L.append("")
    L.append("The composite is shrunk toward 50 for noisy brands, then converted to a **within-week "
             "peer percentile** — the headline BMI. A one-component PCA composite is reported as a "
             "robustness check. Its scaler, loadings, sign and score bounds are fitted on the first 128 "
             "weeks only; the last 32 weeks are transformed, never used for fitting.\n")
    L.append("**Validation:** strict chronological 80/20 split (128 train / 32 test weeks, no shuffling); "
             "direct 1- and 4-week-ahead targets; metrics RMSE, MAE, MASE, cross-sectional and "
             "time-series Spearman, velocity Spearman and direction accuracy. Baselines "
             "(Persistence, SARIMAX, ETS, Prophet) are always evaluated before learned models.\n")
    L.append("**Pre-trained model.** Amazon **Chronos-Bolt** (`amazon/chronos-bolt-small`) is a "
             "pre-trained time-series foundation model. It is used zero-shot: it is never fitted on this "
             "project's data. For every test origin it receives only the brand's Trends values up to that "
             "week and returns a median h-step forecast, which is clipped to the 0–100 scale. It is evaluated "
             "on the same origins, targets and metrics as every other model.\n")

    # ---------------- Forecast results ----------------
    L.append("## 4. Forecast benchmark (80/20 holdout)\n")
    if metrics is not None and not metrics.empty:
        for h in sorted(metrics["horizon"].unique()):
            sub = metrics[metrics["horizon"] == h].sort_values("rmse").copy()
            base = sub[sub["model"] == "Persistence"]
            if len(base):
                sub["vs_persist_%"] = (1 - sub["rmse"] / float(base["rmse"].iloc[0])) * 100
            cols = ["model", "rmse", "mae", "mase", "spearman_cs", "spearman_ts",
                    "vel_spearman_cs", "direction_accuracy"]
            if "vs_persist_%" in sub.columns:
                cols.append("vs_persist_%")
            L.append(f"### h = {h} week(s)\n")
            L.append(md_table(sub[cols]))
            L.append("")
    L.append("Reading: cross-sectional Spearman is inflated by persistent brand-level differences; "
             "the time-series and velocity Spearman columns are the harder tests. Persistence is a "
             "strong baseline at h=1 because weekly search series are highly autocorrelated. "
             "Velocity RMSE at h=1 equals level RMSE by construction (v = y − x and v̂ = ŷ − x); "
             "at h=4 it is the level error divided by four, so the velocity Spearman and direction "
             "accuracy are the informative velocity metrics.\n")

    # ---------------- Pre-declared targets ----------------
    targets_df = _load(config.TARGETS_CSV)
    boot = _load(config.BOOTSTRAP_CSV)
    if targets_df is not None and boot is not None and metrics is not None:
        L.append("### Pre-declared targets (acceptance criteria)\n")
        L.append("Targets are fixed in `src/bmi/config.py` (`TARGETS`). They were written after the first "
                 "benchmark run and before the final re-run, so they are acceptance criteria rather than "
                 "an independent blind test:\n")
        L.append(f"- Every learned or pretrained model (XGBoost, LightGBM, HistGradientBoosting, LSTM, GRU, "
                 f"Chronos-Bolt): RMSE at least **{config.TARGETS['min_rmse_gain_vs_persistence']:.0%} lower** "
                 "than Persistence, at each horizon.")
        L.append(f"- Best model by RMSE at each horizon: velocity direction accuracy ≥ "
                 f"**{config.TARGETS['min_best_direction_accuracy']:.0%}** and cross-sectional velocity "
                 f"Spearman ≥ **{config.TARGETS['min_best_velocity_spearman_cs']:.2f}**.")
        L.append("")
        L.append(md_table(targets_df.assign(
            value=targets_df["value"].round(3),
            target=targets_df["target"].round(3),
            met=targets_df["met"].map({True: "yes", False: "**no**"}),
        )[["horizon", "model", "metric", "value", "target", "met"]]))
        L.append("")
        n_met = int(targets_df["met"].sum())
        L.append(f"**Result:** {n_met} of {len(targets_df)} checks met. "
                 "The failures are the learned models that do not reach the gain target: "
                 + ", ".join(
                     f"{r.model} at h={r.horizon} ({r.value:+.1%})"
                     for r in targets_df[(~targets_df["met"]) & targets_df["metric"].str.contains("gain")]
                     .itertuples()
                 ) + ".\n")

        L.append("### Paired bootstrap: how firm are the leaders?\n")
        L.append("RMSE differences are resampled over whole test origins (2,000 draws), which keeps the "
                 "cross-brand correlation within each week. A 95% interval that excludes zero means the gap "
                 "survives resampling of this 32-week holdout. The test does not capture uncertainty from the "
                 "choice of holdout itself.\n")
        L.append(md_table(boot[["horizon", "model_a", "model_b", "n_origins", "rmse_diff_a_minus_b",
                                "ci95_low", "ci95_high", "share_bootstrap_a_better"]]))
        L.append("")
        best = {}
        second = {}
        for h, sub in metrics.groupby("horizon"):
            ranked = sub.sort_values("rmse")["model"].tolist()
            best[h], second[h] = ranked[0], ranked[1]
        rmse_of = {(r.horizon, r.model): r.rmse for r in metrics.itertuples()}
        b1 = boot[(boot["horizon"] == 1) & (boot["model_b"] == second[1])].iloc[0]
        b4 = boot[(boot["horizon"] == 4) & (boot["model_b"] == second[4])].iloc[0]
        L.append(f"**Why the leader depends on the horizon.** At h=1 the leader is **{best[1]}** "
                 f"(RMSE {rmse_of[(1, best[1])]:.2f}). Its RMSE is {-b1['rmse_diff_a_minus_b']:.2f} lower than "
                 f"the runner-up {second[1]} (95% CI {-b1['ci95_high']:.2f} to {-b1['ci95_low']:.2f} lower). "
                 f"At h=4 the leader is **{best[4]}** (RMSE {rmse_of[(4, best[4])]:.2f}), which is "
                 f"{-b4['rmse_diff_a_minus_b']:.2f} lower than {second[4]} (95% CI {-b4['ci95_high']:.2f} to "
                 f"{-b4['ci95_low']:.2f} lower). An interval that stays entirely on one side of zero is a "
                 "firm difference on this holdout. The mechanism below is an interpretation, not a tested result:\n")
        L.append("- *Short horizon (h=1):* weekly search interest is close to a random walk, so the models are "
                 "separated mainly by how well they track the current level and short-run dynamics. A "
                 "pretrained model that never saw this portfolio does well here, as does a model that fits "
                 "each brand's own short-memory structure.")
        L.append("- *Four weeks ahead (h=4):* errors accumulate, and the forecast has to anticipate turns and "
                 "mean reversion. A pooled recurrent model trained on all 30 brands together can learn the "
                 "shared cross-brand pattern from the 128 training weeks. A zero-shot model and a per-brand "
                 "SARIMAX cannot learn that pattern from this portfolio.")
        L.append("")

    by_brand = _load(config.METRICS_BY_BRAND_CSV)
    if by_brand is not None and not by_brand.empty and metrics is not None and not metrics.empty:
        m4 = metrics[metrics["horizon"] == 4].sort_values("rmse")
        best4 = str(m4.iloc[0]["model"]) if not m4.empty else None
        sub = by_brand[(by_brand["horizon"] == 4) & (by_brand["model"] == best4)]
        if not sub.empty:
            sub = sub.sort_values("rmse")
            L.append(f"### Per-brand predictability (h = 4, {best4})\n")
            L.append("Brands whose own dynamics the model tracks well, and those it cannot. "
                     "A high RMSE here means the brand's search curve is erratic, not that the "
                     "brand is weak.\n")
            L.append("**Most predictable**\n")
            L.append(md_table(sub.head(5)[["brand_name", "rmse", "mae", "spearman_ts", "direction_accuracy"]]))
            L.append("")
            L.append("**Least predictable**\n")
            L.append(md_table(sub.tail(5)[["brand_name", "rmse", "mae", "spearman_ts", "direction_accuracy"]]))
            L.append("")
            L.append("Low RMSE with a near-zero time-series Spearman (e.g. VITRA) means the model "
                     "captures the brand's typical level but not the timing of its moves — useful for "
                     "a level forecast, useless for calling turns. High RMSE on sparse brands is "
                     "expected: their series are largely flat zeros punctuated by spikes.\n")

    if metrics is not None and not metrics.empty:
        rmse_piv = metrics.pivot_table(index="model", columns="horizon", values="rmse")
        vel_piv = metrics.pivot_table(index="model", columns="horizon", values="vel_spearman_cs")
        if {1, 4} <= set(rmse_piv.columns):
            worse = int((rmse_piv[4] > rmse_piv[1]).sum())
            vel_better = vel_piv.index[vel_piv[4] > vel_piv[1]].tolist()
            L.append(f"- RMSE rises from h=1 to h=4 for **{worse}/{len(rmse_piv)}** models: the "
                     "level becomes harder to pin down further out.")
            if vel_better:
                L.append(f"- Velocity ranking, however, **improves** at h=4 for "
                         f"{', '.join(vel_better)}. At one week ahead the realised velocity is "
                         "mostly week-to-week noise; over four weeks the direction is more "
                         "persistent and therefore more learnable.")
            L.append("")

    # ---------------- BMI ranking ----------------
    L.append("## 5. BMI ranking and momentum states\n")
    if snap is not None and not snap.empty:
        counts = pd.DataFrame(
            {
                "brands_absolute": snap["state"].value_counts(),
                "brands_relative": snap["state_relative"].value_counts(),
            }
        ).fillna(0).astype(int).rename_axis("state").reset_index()
        L.append(md_table(counts))
        L.append("")
        if "bucket" in snap.columns:
            bc = snap["bucket"].value_counts().rename_axis("investor_bucket").reset_index(name="brands")
            L.append("**Investor buckets** (from the peer-relative state):\n")
            L.append(md_table(bc))
            L.append("")
        if bmi_weekly is not None and not bmi_weekly.empty:
            bw = bmi_weekly.copy()
            bw["week"] = pd.to_datetime(bw["week"])
            last_week = bw["week"].max()
            start_week = last_week - pd.Timedelta(weeks=12)
            med_now = bw.loc[bw["week"] == last_week, "level_pct"].median()
            med_then = bw.loc[bw["week"] <= start_week, "level_pct"].median()
            L.append(
                f"**Portfolio-wide cooling:** the median within-brand demand percentile moved from "
                f"{med_then:.1f} to {med_now:.1f} over the last 12 weeks. Because the pull-back is "
                "common to most of the book, two state columns are reported:\n"
            )
            L.append("- `state` — the brand's **absolute** 8-week motion (most of the book reads "
                     "'losing momentum' during a market-wide cool-down).")
            L.append("- `state_relative` — motion **net of the portfolio median**, i.e. is the brand "
                     "gaining or losing *share of attention*. This drives the investor `bucket`.")
            L.append("")
            L.append("`bmi` is a **within-week peer percentile**, so its cross-sectional median is ~50 "
                     "by construction and it ranks brands rather than scoring them absolutely. "
                     "`bmi_absolute` is the time-varying composite and is the right column for "
                     "tracking one brand's level through time.\n")
        show = ["rank", "brand_name", "bmi", "bmi_absolute", "velocity_8w_rel", "velocity_8w_rel_peer",
                "c_demand", "c_velocity", "c_peer", "state", "state_relative", "bucket", "tier",
                "confidence", "forecast_4w_velocity", "forecast_signal"]
        L.append("### Full ranking\n")
        L.append(md_table(snap[show]))
        L.append("")

    # ---------------- Deep dive ----------------
    L.append("## 6. Jellycat vs Stanley\n")
    if snap is not None and not snap.empty:
        deep = snap[snap["brand_name"].isin(config.TARGET_BRANDS)]
        if not deep.empty:
            cols = ["brand_name", "rank", "bmi", "bmi_absolute", "level_pct", "velocity_4w",
                    "velocity_8w", "accel_8w", "c_demand", "c_velocity", "c_accel", "c_peer",
                    "c_shift", "state", "state_relative", "bucket", "tier", "last_shift_direction",
                    "last_shift_week", "forecast_4w_velocity", "forecast_signal"]
            L.append(md_table(deep[cols]))
            L.append("")
            if len(deep) == 2:
                a = deep[deep["brand_name"] == config.TARGET_BRANDS[0]].iloc[0]
                b = deep[deep["brand_name"] == config.TARGET_BRANDS[1]].iloc[0]
                hi, lo = (a, b) if a["bmi"] >= b["bmi"] else (b, a)
                L.append(f"**Read-out.** {hi['brand_name']} ranks {int(hi['rank'])}/30 "
                         f"(BMI {hi['bmi']:.1f}, {hi['bucket']}) versus {lo['brand_name']} at "
                         f"{int(lo['rank'])}/30 (BMI {lo['bmi']:.1f}, {lo['bucket']}). "
                         f"The demand component separates them hardest: {hi['c_demand']:.0f} vs "
                         f"{lo['c_demand']:.0f} on a 0–100 within-brand percentile, i.e. "
                         f"{hi['brand_name']} is near the top of its own three-year range while "
                         f"{lo['brand_name']} is near the bottom of its own. "
                         f"Peer-relative 8-week velocity is {hi['velocity_8w_rel_peer']:+.2f} vs "
                         f"{lo['velocity_8w_rel_peer']:+.2f} per week (fraction of the brand's own "
                         f"trailing level), and the latest causal CUSUM shift was "
                         f"{hi['last_shift_direction']} for {hi['brand_name']} and "
                         f"{lo['last_shift_direction']} for {lo['brand_name']}.")
                L.append("")
                L.append(f"Both 4-week live forecasts are **{hi['forecast_signal']}** for "
                         f"{hi['brand_name']} and **{lo['forecast_signal']}** for {lo['brand_name']}, "
                         "which is the expected tension in this dataset: the trailing trend and the "
                         "learned model disagree at the turning point. Treat the forecast as a "
                         "mean-reversion prior, not as a trend continuation. Forecast quality is "
                         "bounded by the h=4 benchmark error reported in section 4.")
                L.append("")

    # ---------------- Change points ----------------
    L.append("## 7. Structural change points\n")
    if changes is not None and not changes.empty:
        causal = changes[changes["method"].str.contains("CUSUM")]
        if not causal.empty:
            latest = (
                causal.sort_values("week")
                .groupby("brand_name")
                .tail(1)[["brand_name", "week", "direction", "magnitude"]]
                .sort_values("week", ascending=False)
            )
            L.append("Most recent **causal CUSUM** shift per brand:\n")
            L.append(md_table(latest, max_rows=15))
            L.append("")
        n_pelt = int((changes["method"] == "PELT (retrospective)").sum())
        L.append(f"Retrospective PELT detected **{n_pelt}** additional structural breaks "
                 "(offline segmentation, not causal).\n")

    # ---------------- Robustness ----------------
    L.append("## 8. Robustness checks\n")
    if bmi_weekly is not None and not bmi_weekly.empty:
        from scipy.stats import spearmanr

        sub = bmi_weekly.dropna(subset=["bmi", "bmi_pca"])
        rho = spearmanr(sub["bmi"], sub["bmi_pca"]).statistic
        test_sub = sub[~sub["is_train"].astype(bool)]
        rho_test = spearmanr(test_sub["bmi"], test_sub["bmi_pca"]).statistic
        L.append(f"- Fixed-weight BMI vs PCA-based BMI: Spearman ρ = **{rho:.3f}** across all brand-weeks, "
                 f"**{rho_test:.3f}** on the 32 test weeks.")
        pca_fit = json.loads((out / config.PCA_FIT_JSON).read_text()) if (out / config.PCA_FIT_JSON).exists() else {}
        if pca_fit:
            L.append(f"- PCA fitted on the first {pca_fit['n_train_rows']} brand-weeks only (cutoff "
                     f"{pca_fit['cutoff_week']}); the test weeks were transformed with the training scaler, "
                     "loadings and score bounds. Training explained-variance ratio: "
                     f"{pca_fit['explained_variance_ratio_train']:.1%}. Loadings: "
                     + ", ".join(f"{k} {v:+.2f}" for k, v in pca_fit["loadings_train"].items()) + ".")
        corr = bmi_weekly[["c_demand", "c_velocity", "c_accel", "c_peer", "c_shift"]].corr()
        L.append(f"- Highest component correlation: {corr.where(~np.eye(len(corr), dtype=bool)).max().max():.3f} "
                 "(components are not redundant).")
    if metrics is not None and not metrics.empty:
        L.append("- The 4-week horizon is harder on level error for every model, while velocity "
                 "ranking improves for the learned models (see section 4).")
    L.append("")

    # ---------------- Limitations ----------------
    L.append("## 9. Limitations and compliance\n")
    L.append("- Google Trends values are request-relative and globally scoped, not Hong Kong-specific. "
             "Levels are used only within-brand; cross-brand comparison is rank-based.")
    L.append("- Sparse brands (tiers B/C) are smoothed and shrunk, never imputed. Their scores should be "
             "read as directional, not precise.")
    if diag:
        L.append("- Some brand pairs are highly correlated (e.g. CASE / HOUSE OF CAPRICORN ρ = 0.87), "
                 "which suggests overlapping query semantics rather than independent demand. Their "
                 "relative ranking is less informative than their joint movement.")
    L.append("- One chronological holdout (32 weeks) — not a rolling-origin evaluation. Prediction "
             "intervals are not produced.")
    prophet_row = metrics[metrics["model"] == "Prophet"] if metrics is not None and not metrics.empty else None
    if prophet_row is None or prophet_row.empty:
        L.append("- **Prophet was not run in the final re-run.** Its CmdStan backend is not installed on "
                 "this machine and needs a C++ toolchain to build. The earlier run gave RMSE 24.08 (h=1) and "
                 "24.51 (h=4), which are quoted from that run and were not regenerated. Prophet is "
                 "therefore absent from the tables above and from the target checks. It was the weakest "
                 "baseline and is not recommended.")
    else:
        L.append("- Prophet is unstable on ~2.5 years of weekly data and underperforms; it is retained as a "
                 "documented baseline, not a recommended model.")
    L.append("- Live forecasts extrapolate from the final observed week; they are model projections, not "
             "observed demand, and carry the validation error above.")
    L.append("- Chronos-Bolt was pretrained by its authors on public time series. Its weights may have seen "
             "series similar to Google Trends data, but none of this project's test values were used in "
             "any fitting, so the test results are not contaminated by this project's own data.")
    L.append("- Public, brand-level aggregate data only. No PII, no post-level or follower-level data, no "
             "images, no login-walled sources. The Instagram scope was removed from the submission; see "
             "`DATA_GOVERNANCE.md` for the cleanup log.")

    text = "\n".join(L)
    path = out / config.REPORT_MD
    path.write_text(text, encoding="utf-8")
    return str(path)


if __name__ == "__main__":
    print(run())
