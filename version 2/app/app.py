"""Version 2 Streamlit dashboard — Brand Momentum Index with governed IG context.

Run from the ``version 2`` folder:

    streamlit run app/app.py

The app is self-contained: it reads only files under ``version 2/``.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
OUT_BMI = ROOT / "outputs" / "bmi"
OUT_SUM = ROOT / "outputs" / "summary"
OUT_ABL = ROOT / "outputs" / "ablation"
DATA = ROOT / "data" / "processed"

STATE_COLORS = {
    "Strong / Accelerating": "#0f9d58",
    "Early recovery": "#4fc3f7",
    "Accelerating (early)": "#7bc96f",
    "Stable": "#8a94a6",
    "Decelerating": "#f4b400",
    "Losing momentum": "#db4437",
    "Underperforming vs peers": "#9e9e9e",
}


@st.cache_data(show_spinner=False)
def load_csv(path: str) -> pd.DataFrame | None:
    p = Path(path)
    return pd.read_csv(p) if p.exists() else None


@st.cache_data(show_spinner=False)
def load_parquet(path: str) -> pd.DataFrame | None:
    p = Path(path)
    if not p.exists():
        return None
    df = pd.read_parquet(p)
    for c in ("week", "origin_week", "target_week", "last_shift_week"):
        if c in df.columns:
            df[c] = pd.to_datetime(df[c], errors="coerce")
    return df


def fmt_pct(x: float) -> str:
    return "n/a" if pd.isna(x) else f"{x:.0%}"


def main() -> None:
    st.set_page_config(page_title="Brand Momentum Index v2 | Lane Crawford", layout="wide")
    st.title("Brand Momentum Index v2 — Home & Lifestyle")
    st.caption(
        "30 Lane Crawford brands (including JELLYCAT and STANLEY) · 160 weekly Google Trends observations "
        "(2023-11-05 → 2026-11-22) · strict 80/20 chronological validation · governed IG aggregate context"
    )

    snap = load_csv(str(OUT_SUM / "brand_snapshot_enriched.csv"))
    weekly = load_parquet(str(OUT_BMI / "bmi_weekly.parquet"))
    metrics = load_csv(str(OUT_SUM / "model_comparison.csv"))
    targets = load_csv(str(OUT_BMI / "targets_check.csv"))
    bootstrap = load_csv(str(OUT_BMI / "bootstrap_comparison.csv"))
    live = load_csv(str(OUT_BMI / "live_forecast.csv"))
    changes = load_csv(str(OUT_BMI / "change_points.csv"))
    coverage = load_csv(str(DATA / "ig_coverage_by_brand.csv"))
    merged = load_csv(str(DATA / "merged_brand_week.csv"))
    abl_metrics = load_csv(str(OUT_ABL / "ablation_metrics.csv"))
    abl_brand = load_csv(str(OUT_ABL / "ablation_metrics_by_brand.csv"))
    abl_lift = load_csv(str(OUT_SUM / "ablation_lift.csv"))
    fritz = load_csv(str(OUT_ABL / "fritz_hansen_capped_sample.csv"))
    findings = None
    kf = OUT_SUM / "key_findings.json"
    if kf.exists():
        import json

        findings = json.loads(kf.read_text(encoding="utf-8"))

    if snap is None:
        st.error(
            "Missing summary outputs. Run the pipeline first:\n\n"
            "`python -m src.build_datasets` → `python -m src.bmi.pipeline --step all` → "
            "`python -m src.ablation` → `python -m src.make_summary`"
        )
        st.stop()

    snap = snap.copy()
    for c in ("latest_week", "forecast_origin_week", "forecast_target_week"):
        if c in snap.columns:
            snap[c] = pd.to_datetime(snap[c], errors="coerce")

    # ---------------- Sidebar ----------------
    st.sidebar.header("Filters")
    tiers = st.sidebar.multiselect("Data-quality tier", ["A", "B", "C"], default=["A", "B", "C"])
    buckets = st.sidebar.multiselect(
        "Buyer bucket", sorted(snap["bucket"].dropna().unique()), default=sorted(snap["bucket"].dropna().unique())
    )
    cov_classes = st.sidebar.multiselect(
        "Weekly IG coverage",
        ["complete_3y", "capped_recent", "none"],
        default=["complete_3y", "capped_recent", "none"],
        format_func=lambda x: {
            "complete_3y": "Complete 3-year history",
            "capped_recent": "Capped recent sample",
            "none": "No public weekly history",
        }[x],
    )
    view = snap[
        snap["tier"].isin(tiers)
        & snap["bucket"].isin(buckets)
        & snap["ig_coverage_class"].isin(cov_classes)
    ].copy()

    tabs = st.tabs([
        "Buyer briefing",
        "Portfolio ranking",
        "Momentum map",
        "Brand deep dive",
        "Forecast benchmark",
        "Subset ablation",
        "Data quality & governance",
    ])

    # ---------------- Tab 1: buyer briefing ----------------
    with tabs[0]:
        st.subheader("What the index says — and what it does not say")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Brands in view", len(view))
        c2.metric("Median BMI", f"{view['bmi'].median():.1f}")
        c3.metric("Strong / accelerating", int((view["bucket"] == "Strong / Accelerating").sum()))
        c4.metric("Decelerating / losing", int((view["bucket"] == "Decelerating / Losing").sum()))

        if findings:
            st.markdown("#### Headline")
            st.write(findings["headline"]["main_model_strength"])
            st.write(findings["headline"]["ablation_finding"])
            st.write(findings["headline"]["governance"])

        st.markdown("#### Top and bottom of the current ranking")
        left, right = st.columns(2)
        with left:
            st.write("**Rising momentum (top 5 by BMI)**")
            st.dataframe(
                view.head(5)[["rank", "brand_name", "bmi", "bucket", "followers_count", "weekly_ig_status"]],
                hide_index=True,
                width="stretch",
            )
        with right:
            st.write("**Weakest momentum (bottom 5 by BMI)**")
            st.dataframe(
                view.tail(5)[["rank", "brand_name", "bmi", "bucket", "followers_count", "weekly_ig_status"]],
                hide_index=True,
                width="stretch",
            )

        st.markdown("#### Buyer decision framing")
        st.info(
            "Use the BMI as a **screening and prioritisation tool**, not a sales forecast. "
            "Google Trends measures global attention, not Hong Kong sell-through. "
            "Always cross-check with internal sales, inventory cover, sell-through rate, and margin."
        )
        with st.expander("Rising momentum — where to lean in", expanded=True):
            st.markdown(
                "- **Strong / Accelerating** brands have both high peer-relative demand and positive relative motion. "
                "Consider feature space, editorial placement, and deeper buy on proven SKUs.\n"
                "- **Early recovery** brands are turning up from a low base. Test with a small, measured buy before "
                "committing open-to-buy.\n"
                "- **Do not chase a single week.** Confirm the move with the 4-week live projection and a second signal "
                "(sales velocity, repeat purchase, stock turn)."
            )
        with st.expander("Contrarian / seasonal declines — where to investigate, not automatically cut"):
            st.markdown(
                "- **Decelerating / Losing** can be seasonal (post-holiday, summer lull) or structural. Check the same "
                "weeks in prior years before cutting open-to-buy.\n"
                "- **Underperforming vs peers** means the brand is losing share of attention, not necessarily losing "
                "absolute sales. A brand can be flat while the portfolio cools.\n"
                "- For STANLEY and KAUFFMANN, confirm whether the weakness is assortment-specific or a genuine "
                "structural decline before any reorder decision."
            )
        with st.expander("Cross-check with internal sales and inventory"):
            st.markdown(
                "1. Join the BMI week to **sales units, sell-through, and stock cover** by brand.\n"
                "2. Flag divergence: rising BMI + falling sales may mean a merchandising or price issue; "
                "falling BMI + rising sales may be a lagging promotion or a clearance effect.\n"
                "3. Use the 4-week live projection as a **conversation input** with the brand, not as a commitment.\n"
                "4. Re-run after a full authorised social-data refresh before changing the model."
            )

        st.warning(
            "**Coverage warning:** 27 of 30 brands have no public weekly Instagram post/like history. "
            "Their weekly IG fields are NaN, not zero. Weekly share counts are not publicly available. "
            "The Instagram profile snapshot is current scale context only; it is not a 160-week time series."
        )

    # ---------------- Tab 2: ranking ----------------
    with tabs[1]:
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Brands in view", len(view))
        c2.metric("Median BMI", f"{view['bmi'].median():.1f}")
        c3.metric("Complete weekly IG history", int((view["ig_coverage_class"] == "complete_3y").sum()))
        c4.metric("No weekly IG history", int((view["ig_coverage_class"] == "none").sum()))

        plot = view.sort_values("bmi", ascending=True)
        fig = px.bar(
            plot,
            x="bmi",
            y="brand_name",
            orientation="h",
            color="bucket",
            color_discrete_map=STATE_COLORS,
            hover_data=[
                "bmi_absolute", "velocity_8w_rel", "state", "state_relative", "tier", "confidence",
                "followers_count", "total_posts_count", "likes_visibility", "weekly_ig_status",
            ],
            height=max(520, 24 * len(plot)),
        )
        fig.update_layout(
            xaxis_title="BMI (within-week peer percentile, 0–100)",
            yaxis_title="",
            legend_title="Buyer bucket",
            margin=dict(l=10, r=10, t=10, b=10),
        )
        st.plotly_chart(fig, width="stretch")

        cols = [
            "rank", "brand_name", "bmi", "bmi_absolute", "bucket", "state_relative",
            "velocity_8w_rel", "followers_count", "total_posts_count", "likes_visibility",
            "weekly_ig_status", "forecast_signal", "forecast_4w_velocity", "tier", "confidence",
        ]
        st.dataframe(
            view[cols].sort_values("rank"),
            width="stretch",
            hide_index=True,
        )
        st.caption(
            "`followers_count` and `total_posts_count` are a single current public snapshot. They are scale context, "
            "not a historical time series. `weekly_ig_status` shows whether a brand can enter the IG ablation."
        )

    # ---------------- Tab 3: momentum map ----------------
    with tabs[2]:
        st.subheader("Demand level vs trend velocity")
        st.caption(
            "Quadrants are relative to the portfolio midpoint (50). Top-right = strong and accelerating; "
            "bottom-right = high demand but fading; top-left = early recovery; bottom-left = weak and fading. "
            "Size is BMI; colour is buyer bucket."
        )
        fig = px.scatter(
            view,
            x="c_demand",
            y="c_velocity",
            size="bmi",
            color="bucket",
            color_discrete_map=STATE_COLORS,
            text="brand_name",
            hover_data=["bmi", "velocity_8w_rel_peer", "state", "state_relative", "tier",
                        "followers_count", "weekly_ig_status"],
            size_max=42,
            height=650,
        )
        fig.add_vline(x=50, line_dash="dash", line_color="#cccccc")
        fig.add_hline(y=50, line_dash="dash", line_color="#cccccc")
        fig.update_traces(textposition="top center", textfont_size=9)
        fig.update_layout(xaxis_title="Demand component (0–100)", yaxis_title="Velocity component (0–100)")
        st.plotly_chart(fig, width="stretch")

        st.subheader("Peer competitiveness vs acceleration")
        fig2 = px.scatter(
            view,
            x="c_peer",
            y="c_accel",
            color="bucket",
            color_discrete_map=STATE_COLORS,
            text="brand_name",
            hover_data=["bmi", "accel_8w_rel_peer", "followers_count", "weekly_ig_status"],
            height=500,
        )
        fig2.add_vline(x=50, line_dash="dash", line_color="#cccccc")
        fig2.add_hline(y=50, line_dash="dash", line_color="#cccccc")
        fig2.update_traces(textposition="top center", textfont_size=9)
        st.plotly_chart(fig2, width="stretch")

    # ---------------- Tab 4: brand deep dive ----------------
    with tabs[3]:
        brands = sorted(snap["brand_name"].unique())
        default = "JELLYCAT" if "JELLYCAT" in brands else brands[0]
        brand = st.selectbox("Brand", brands, index=brands.index(default))
        row = snap[snap["brand_name"] == brand].iloc[0]

        a, b, c, d, e = st.columns(5)
        a.metric("BMI", f"{row['bmi']:.1f}", help="Within-week peer percentile")
        b.metric("Absolute BMI", f"{row['bmi_absolute']:.1f}")
        c.metric("8-week rel. velocity", f"{row['velocity_8w_rel']:+.2f}")
        d.metric("8-week rel. accel.", f"{row['accel_8w_rel']:+.2f}")
        e.metric("Tier", row["tier"], help="A clean · B noisy · C sparse")

        st.markdown(
            f"**Bucket:** {row['bucket']}  ·  **Rank:** {int(row['rank'])}/30  ·  "
            f"**Absolute state:** {row['state']}  ·  **Relative state:** {row['state_relative']}  ·  "
            f"**Confidence:** {row['confidence']}  ·  **Last CUSUM shift:** "
            f"{row['last_shift_direction']} "
            f"({pd.to_datetime(row['last_shift_week']).date() if pd.notna(row['last_shift_week']) else 'none'})"
        )

        st.markdown("#### Brand scale context (public snapshot)")
        s1, s2, s3, s4 = st.columns(4)
        s1.metric("Followers (rounded)", f"{row['followers_count']:,.0f}" if pd.notna(row["followers_count"]) else "n/a")
        s2.metric("Total posts", f"{row['total_posts_count']:,.0f}" if pd.notna(row["total_posts_count"]) else "n/a")
        s3.metric("Likes visibility", row["likes_visibility"])
        s4.metric("Weekly IG history", row["weekly_ig_status"])
        st.caption(
            "The snapshot is a single current observation and is not injected into the 160-week model. "
            "Followers are rounded as displayed by the public profile."
        )

        if pd.notna(row.get("forecast_4w_velocity")):
            st.info(
                f"4-week-ahead live forecast: level {row['forecast_4w_level']:.1f} "
                f"(from {row['x_raw_latest']:.0f}), velocity {row['forecast_4w_velocity']:+.2f}/week, "
                f"signal **{row['forecast_signal']}** · model: {row['forecast_model_h4']}"
            )

        if weekly is not None:
            g = weekly[weekly["brand_name"] == brand].sort_values("week")
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=g["week"], y=g["x_raw"], name="Raw search interest",
                                     mode="lines", line=dict(color="#c7c7c7", width=1)))
            fig.add_trace(go.Scatter(x=g["week"], y=g["x_smooth"], name="Smoothed (3w median + 4w mean)",
                                     mode="lines", line=dict(color="#1a73e8", width=2.5)))
            fig.add_trace(go.Scatter(x=g["week"], y=g["bmi"], name="BMI (peer percentile)",
                                     mode="lines", yaxis="y2", line=dict(color="#0f9d58", width=2, dash="dot")))
            fig.update_layout(
                height=430,
                yaxis=dict(title="Search interest (own 0–100 index)"),
                yaxis2=dict(title="BMI", overlaying="y", side="right", range=[0, 100]),
                legend=dict(orientation="h", y=1.08),
                margin=dict(l=10, r=10, t=30, b=10),
            )
            st.plotly_chart(fig, width="stretch")

        st.markdown("#### Weekly Instagram post/like history")
        if row["ig_coverage_class"] == "none":
            st.warning(
                "No public weekly Instagram post/like history for this brand. All weekly IG fields are **NaN**, "
                "not zero. The brand remains in the 30-brand Google Trends model and ranking, but it is excluded "
                "from the two-brand IG ablation."
            )
        elif row["ig_coverage_class"] == "capped_recent":
            st.warning(
                "Capped recent sample only: 6 observed weeks, 24 posts, and **all likes hidden**. "
                "This is not a complete weekly census and cannot support a 128-week training / 32-week holdout. "
                "It is reported separately and is not imputed into other brands."
            )
            if fritz is not None and not fritz.empty:
                f = fritz.copy()
                f["week_start"] = pd.to_datetime(f["week_start"], errors="coerce")
                fig = px.bar(f, x="week_start", y="weekly_post_count", height=300,
                             title="FRITZ HANSEN — observed weekly post counts (likes hidden)")
                fig.update_layout(yaxis_title="Posts", xaxis_title="Week start")
                st.plotly_chart(fig, width="stretch")
                st.dataframe(f, hide_index=True, width="stretch")
        else:
            if merged is not None:
                g = merged[merged["brand_name"] == brand].sort_values("week_start").copy()
                g["week_start"] = pd.to_datetime(g["week_start"], errors="coerce")
                fig = go.Figure()
                fig.add_trace(go.Bar(x=g["week_start"], y=g["weekly_post_count"], name="Weekly posts",
                                     marker_color="#1a73e8"))
                fig.add_trace(go.Scatter(x=g["week_start"], y=g["weekly_visible_likes"], name="Weekly visible likes",
                                         mode="lines", yaxis="y2", line=dict(color="#db4437", width=2)))
                fig.update_layout(
                    height=380,
                    yaxis=dict(title="Posts"),
                    yaxis2=dict(title="Visible likes", overlaying="y", side="right"),
                    legend=dict(orientation="h", y=1.08),
                    margin=dict(l=10, r=10, t=30, b=10),
                )
                st.plotly_chart(fig, width="stretch")
                st.caption(
                    "Confirmed zero-post weeks are shown as 0. The final week (2026-11-22) is partial and is NaN. "
                    "Weekly share counts are not publicly available."
                )

        if changes is not None:
            ch = changes[changes["brand_name"] == brand].copy()
            if not ch.empty:
                ch["week"] = pd.to_datetime(ch["week"], errors="coerce")
                st.subheader("Detected change points")
                st.dataframe(
                    ch[["method", "week", "direction", "magnitude"]].sort_values("week", ascending=False),
                    width="stretch",
                    hide_index=True,
                )

    # ---------------- Tab 5: forecast benchmark ----------------
    with tabs[4]:
        if metrics is None or metrics.empty:
            st.info("No forecast metrics found.")
        else:
            h = st.radio("Horizon", sorted(metrics["horizon"].unique()), horizontal=True, key="main_h")
            sub = metrics[metrics["horizon"] == h].sort_values("rmse").copy()
            fig = px.bar(
                sub, x="model", y="rmse", color="gain_vs_persistence",
                color_continuous_scale="RdYlGn", height=380, text_auto=".2f",
            )
            fig.update_layout(yaxis_title="RMSE (search-interest points)", xaxis_title="")
            st.plotly_chart(fig, width="stretch")

            show = ["model", "rmse", "mae", "mase", "spearman_cs", "spearman_ts",
                    "vel_rmse", "vel_mae", "vel_spearman_cs", "direction_accuracy",
                    "gain_vs_persistence", "n_obs"]
            st.dataframe(
                sub[show].style.format({c: "{:.3f}" for c in show[1:]}),
                width="stretch",
                hide_index=True,
            )
            st.caption(
                "Baselines are presented first in the project design. Cross-sectional Spearman is inflated by "
                "persistent brand-level differences; time-series and velocity Spearman are the harder tests. "
                "Persistence is a strong h=1 baseline because weekly search series are highly autocorrelated."
            )

            if targets is not None and not targets.empty:
                st.subheader("Pre-declared acceptance checks")
                t = targets[targets["horizon"] == h].copy()
                t["value"] = t["value"].astype(float)
                st.dataframe(t, width="stretch", hide_index=True)
                met = int(t["met"].sum())
                st.write(f"**{met}/{len(t)} checks met at h={h}.** Targets were written after the first benchmark; "
                         "they are acceptance criteria, not a blind test.")

            if bootstrap is not None and not bootstrap.empty:
                st.subheader("Paired bootstrap over test origins")
                b = bootstrap[bootstrap["horizon"] == h].copy()
                st.dataframe(b, width="stretch", hide_index=True)
                st.caption("Negative RMSE difference = model A has lower error. Intervals resample whole test origins.")

            if live is not None and not live.empty:
                st.subheader("Live forecasts from the final observed week")
                lv = live[live["horizon"] == h]
                pivot = lv.pivot_table(index="brand_name", columns="model", values="forecast_velocity")
                st.dataframe(pivot.style.format("{:+.2f}"), width="stretch")

    # ---------------- Tab 6: subset ablation ----------------
    with tabs[5]:
        st.subheader("Two-brand weekly subset ablation")
        st.caption(
            "JELLYCAT and STANLEY have complete 3-year weekly public post/like histories. The same strict 80/20 "
            "chronological split, target and metrics are used for every feature set. Ridge models predict the h-week "
            "change and add it to the origin level. No missing IG value is zero-filled."
        )
        if abl_metrics is None or abl_metrics.empty:
            st.info("No ablation outputs found. Run `python -m src.ablation`.")
        else:
            h = st.radio("Ablation horizon", sorted(abl_metrics["horizon"].unique()), horizontal=True, key="abl_h")
            sub = abl_metrics[abl_metrics["horizon"] == h].sort_values("rmse").copy()
            fig = px.bar(
                sub, x="model", y="rmse", color="rmse", color_continuous_scale="RdYlGn_r",
                height=380, text_auto=".2f",
            )
            fig.update_layout(yaxis_title="RMSE (search-interest points)", xaxis_title="")
            st.plotly_chart(fig, width="stretch")
            st.dataframe(
                sub[["model", "feature_set", "rmse", "mae", "mase", "direction_accuracy",
                     "alpha", "n_train", "n_test"]],
                width="stretch",
                hide_index=True,
            )

            if abl_lift is not None and not abl_lift.empty:
                l = abl_lift[abl_lift["horizon"] == h].copy()
                fig2 = px.bar(
                    l, x="model", y="incremental_gain_vs_trends_only",
                    color="incremental_gain_vs_trends_only", color_continuous_scale="RdYlGn",
                    height=320, text_auto=".1%",
                )
                fig2.add_hline(y=0, line_dash="dash", line_color="#999999")
                fig2.update_layout(
                    yaxis_title="Incremental gain vs Trends-only (positive = better)",
                    xaxis_title="",
                )
                st.plotly_chart(fig2, width="stretch")

            if abl_brand is not None and not abl_brand.empty:
                st.subheader("Per-brand ablation")
                b = abl_brand[abl_brand["horizon"] == h].copy()
                st.dataframe(
                    b[["brand_name", "model", "rmse", "mae", "direction_accuracy", "spearman_ts", "n_obs"]]
                    .sort_values(["brand_name", "rmse"]),
                    width="stretch",
                    hide_index=True,
                )

            st.markdown("#### How to read the ablation")
            st.markdown(
                "- **Persistence** is the simple no-change baseline. **Trends only** adds causal trend features. "
                "**IG weekly** adds post/like levels, 4-week pace and lags.\n"
                "- A positive incremental gain means the IG block reduced RMSE relative to Trends only. "
                "A negative value means it added noise.\n"
                "- The result is a **two-brand pilot**, not a 30-brand social backtest. It cannot establish that "
                "Instagram is generally unhelpful; it only shows that, with this partial public sample, it does not "
                "improve the Trends forecast.\n"
                "- FRITZ HANSEN has 6 recent weeks and hidden likes, so it is reported separately and not modelled. "
                "The 27 brands without weekly history are NaN and excluded, never zero-filled."
            )

    # ---------------- Tab 7: data quality ----------------
    with tabs[6]:
        st.subheader("Coverage and governance")
        if coverage is not None and not coverage.empty:
            c1, c2, c3 = st.columns(3)
            c1.metric("Complete 3-year history", int((coverage["ig_coverage_class"] == "complete_3y").sum()))
            c2.metric("Capped recent sample", int((coverage["ig_coverage_class"] == "capped_recent").sum()))
            c3.metric("No public weekly history", int((coverage["ig_coverage_class"] == "none").sum()))
            st.dataframe(
                coverage[[
                    "brand_name", "ig_handle", "followers_count", "total_posts_count", "likes_visibility",
                    "weekly_history_status", "weeks_with_post_count", "weeks_with_visible_likes",
                    "posts_in_window", "likes_in_window",
                ]].sort_values(["weekly_history_status", "brand_name"]),
                width="stretch",
                hide_index=True,
            )

        st.markdown("#### Explicit warnings")
        st.error(
            "1. **27 brands have no public weekly IG history.** Their weekly post/like fields are NaN, not zero. "
            "They remain in the 30-brand Google Trends model and ranking but are excluded from the IG ablation.\n"
            "2. **Weekly share counts are not publicly available** and are never modelled or imputed.\n"
            "3. **The final week (2026-11-22) is partial** for all 30 brands. Weekly IG values are NaN there.\n"
            "4. **The profile snapshot is one point in time.** Followers and total posts are rounded display values "
            "and are not a historical growth series.\n"
            "5. **MEPRA and JURA remain pending_check handles** and should be re-verified before a future refresh."
        )

        st.markdown("#### Data governance rules")
        st.markdown(
            "- Public, brand-level aggregate data only. No PII, comments, commenter identities, captions, media files, "
            "post URLs, or login-walled content.\n"
            "- No missing value is converted to 0. The only zeros are confirmed zero-post weeks in a complete history "
            "(STANLEY: 2026-01-25 and 2026-02-22).\n"
            "- Google Trends series are self-normalised to each brand's own maximum of 100; levels are not comparable "
            "across brands.\n"
            "- The 80/20 split is strictly chronological: 128 train weeks, 32 test weeks, no shuffling. Scalers and "
            "model parameters are fitted on training data only."
        )

        if merged is not None:
            st.markdown("#### Merged panel checks")
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Rows", f"{len(merged):,}")
            m2.metric("Brands", merged["brand_name"].nunique())
            m3.metric("Weeks", merged["week_start"].nunique())
            m4.metric("Partial-week rows", int(merged["is_partial_week"].sum()))
            st.caption(
                "The merged panel is 30 brands × 160 weeks. Weekly IG post/like NaN patterns are preserved exactly; "
                "see `data/DATA_DICTIONARY.md` and `data/GOVERNANCE_AND_PROVENANCE.md`."
            )


if __name__ == "__main__":
    main()
