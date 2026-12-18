#!/usr/bin/env python3
"""Unified Lane Crawford Brand Momentum Intelligence Dashboard.

Integrates three complementary analytical lenses and forecasting protocols on the
canonical 30-brand x 160-week Lane Crawford Home & Lifestyle dataset:
  1. Multi-Lens Consensus & Rank Concordance (Causal BMI + Balanced GT/IG PCA + Deep Multimodal)
  2. Executive Watchlist (Deep Multimodal Index & 12-Week Chronos-2 Outlook)
  3. Brand Deep Dive, Structural Change Points (CUSUM/PELT) & Seasonality
  4. Multi-Protocol Forecast & Social Ablation Lab (Level, Rank-IC, Rolling-Origin & IG Ablation)
  5. Data Sources, Coverage Audit & Privacy Governance
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ROOT / "outputs"
DATA_PROCESSED = ROOT / "data" / "processed"

INK = "#17181A"
PAPER = "#F6F3EE"
WHITE = "#FFFFFF"
GOLD = "#806316"
GREEN = "#2F6B57"
GREEN_PALE = "#E8F0EC"
RED = "#A84D45"
RED_PALE = "#F5E9E7"
BLUE = "#4F718F"
ORANGE = "#C7864B"
GREY = "#5F5D56"
LINE = "#DED9CF"


@st.cache_data(show_spinner=False)
def read_csv_if_exists(path_str: str) -> pd.DataFrame:
    path = Path(path_str)
    return pd.read_csv(path) if path.is_file() else pd.DataFrame()


@st.cache_data(show_spinner=False)
def read_parquet_if_exists(path_str: str) -> pd.DataFrame:
    path = Path(path_str)
    return pd.read_parquet(path) if path.is_file() else pd.DataFrame()


@st.cache_data(show_spinner=False)
def read_json_if_exists(path_str: str) -> dict[str, Any]:
    path = Path(path_str)
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8") as source:
        payload = json.load(source)
    return payload if isinstance(payload, dict) else {}


def load_outputs() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    index_paths = [
        OUTPUTS / "momentum_index_full.parquet",
        OUTPUTS / "momentum_index_backtest.parquet",
    ]
    index_path = next((path for path in index_paths if path.is_file()), None)
    if index_path is None:
        raise FileNotFoundError("Run `python run_pipeline.py --stage quick` before opening the dashboard.")

    index = pd.read_parquet(index_path)
    index["week"] = pd.to_datetime(index["week"])

    watch_path = OUTPUTS / "brand_watchlist.csv"
    if watch_path.is_file():
        watchlist = pd.read_csv(watch_path)
    else:
        latest = index[index["week"] == index["week"].max()].copy()
        watchlist = latest[
            ["brand_name", "trend_interest", "deep_index", "alert", "top_driving_signal"]
        ].rename(columns={"trend_interest": "latest_trend_interest"})

    metrics_path = OUTPUTS / "backtest_metrics.csv"
    metrics = pd.read_csv(metrics_path) if metrics_path.is_file() else pd.DataFrame()
    if not metrics.empty:
        metrics = metrics.copy()
        for column in [
            "spearman_rho",
            "ndcg_at_10",
            "velocity_ndcg_at_10",
            "mase",
            "mean_absolute_error",
        ]:
            if column in metrics:
                metrics[column] = pd.to_numeric(metrics[column], errors="coerce")
    return index, watchlist, metrics


def load_public_ugc_status() -> dict[str, Any]:
    return read_json_if_exists(str(OUTPUTS / "public_ugc_status.json"))


def inject_css() -> None:
    st.markdown(
        f"""
        <style>
        @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Playfair+Display:wght@600;700&display=swap');

        :root {{
            --ink: {INK};
            --paper: {PAPER};
            --gold: {GOLD};
        }}

        html, body, [class*="css"] {{
            font-family: "DM Sans", sans-serif;
            color: var(--ink) !important;
        }}
        .stApp {{
            background: var(--paper);
            color: var(--ink) !important;
        }}
        [data-testid="stMarkdownContainer"],
        [data-testid="stMarkdownContainer"] p,
        [data-testid="stMarkdownContainer"] h1,
        [data-testid="stMarkdownContainer"] h2,
        [data-testid="stMarkdownContainer"] h3,
        [data-testid="stMarkdownContainer"] li {{
            color: {INK} !important;
        }}
        header[data-testid="stHeader"] {{
            background: transparent;
        }}
        [data-testid="stToolbar"] {{
            right: 18px;
        }}
        #MainMenu, footer {{
            visibility: hidden;
        }}
        .block-container {{
            max-width: 1440px;
            padding: 2.2rem 3.2rem 3.5rem;
        }}

        .topline {{
            display: flex;
            align-items: flex-end;
            justify-content: space-between;
            gap: 24px;
            border-bottom: 1px solid {LINE};
            margin-bottom: 22px;
            padding-bottom: 18px;
        }}
        .eyebrow {{
            color: {GOLD};
            font-size: 11px;
            line-height: 1;
            letter-spacing: 2.2px;
            text-transform: uppercase;
            font-weight: 700;
            margin-bottom: 8px;
        }}
        .brand-title {{
            font-family: "Playfair Display", serif;
            font-size: clamp(34px, 3.2vw, 52px);
            line-height: 1.02;
            letter-spacing: -1.4px;
            margin: 0;
            color: {INK};
        }}
        .brand-subtitle {{
            color: {GREY};
            font-size: 14px;
            margin: 9px 0 0;
        }}
        .privacy-pill {{
            display: inline-flex;
            align-items: center;
            gap: 8px;
            border: 1px solid {LINE};
            background: rgba(255,255,255,.55);
            border-radius: 999px;
            padding: 8px 12px;
            color: {GREY};
            font-size: 12px;
            white-space: nowrap;
            margin-bottom: 4px;
        }}
        .privacy-dot {{
            width: 7px;
            height: 7px;
            border-radius: 50%;
            background: {GREEN};
        }}

        .stTabs [data-baseweb="tab-list"] {{
            gap: 24px;
            border-bottom: 1px solid {LINE};
        }}
        .stTabs [data-baseweb="tab"] {{
            height: 48px;
            padding: 0 4px 12px;
            color: {GREY};
            font-size: 14px;
            font-weight: 600;
        }}
        .stTabs [aria-selected="true"] {{
            color: {INK};
            border-bottom: 2px solid {INK};
        }}
        .stTabs [data-baseweb="tab-border"] {{
            display: none;
        }}

        .kpi-grid {{
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 12px;
            margin: 22px 0 16px;
        }}
        .kpi-card {{
            background: {WHITE};
            border: 1px solid {LINE};
            border-radius: 14px;
            min-height: 116px;
            padding: 17px 18px 14px;
            box-shadow: 0 5px 18px rgba(45,39,31,.035);
        }}
        .kpi-label {{
            color: {GREY};
            font-size: 11px;
            letter-spacing: 1.1px;
            text-transform: uppercase;
            font-weight: 700;
        }}
        .kpi-value {{
            font-family: "Playfair Display", serif;
            font-size: 32px;
            line-height: 1.05;
            margin-top: 14px;
            color: {INK};
        }}
        .kpi-detail {{
            color: {GREY};
            font-size: 12px;
            margin-top: 8px;
        }}

        .section-heading {{
            display: flex;
            justify-content: space-between;
            align-items: baseline;
            margin: 18px 0 10px;
        }}
        .section-heading h3 {{
            font-family: "Playfair Display", serif;
            font-size: 24px;
            margin: 0;
            color: {INK} !important;
        }}
        .section-heading span {{
            color: {GREY};
            font-size: 12px;
        }}

        .brand-card {{
            background: {WHITE};
            border: 1px solid {LINE};
            border-radius: 12px;
            padding: 12px 14px;
            margin-bottom: 8px;
        }}
        .brand-card-grid {{
            display: grid;
            grid-template-columns: 34px 1fr 82px 74px;
            align-items: center;
            gap: 10px;
        }}
        .rank {{
            color: {GOLD};
            font-family: "Playfair Display", serif;
            font-size: 20px;
        }}
        .brand-name {{
            font-weight: 700;
            font-size: 13px;
            color: {INK} !important;
        }}
        .brand-driver {{
            color: {GREY};
            font-size: 11px;
            margin-top: 3px;
        }}
        .brand-score {{
            text-align: right;
            font-family: "Playfair Display", serif;
            font-size: 21px;
            color: {INK} !important;
        }}
        .brand-change {{
            text-align: right;
            font-size: 12px;
            font-weight: 700;
        }}

        [data-testid="stMetric"] {{
            background: {WHITE};
            border: 1px solid {LINE};
            border-radius: 12px;
            padding: 14px 16px;
        }}
        [data-testid="stMetricLabel"] {{
            color: {GREY} !important;
            text-transform: uppercase;
            letter-spacing: .8px;
            font-size: 11px;
        }}
        [data-testid="stMetricValue"] {{
            color: {INK} !important;
            font-family: "Playfair Display", serif;
        }}

        [data-testid="stToolbar"] button,
        header[data-testid="stHeader"] button {{
            color: {INK} !important;
        }}

        div[data-testid="stDataFrame"] {{
            border: 1px solid {LINE};
            border-radius: 12px;
            overflow: hidden;
        }}

        @media (max-width: 900px) {{
            .block-container {{
                padding: 1.2rem 1rem 2rem;
            }}
            .topline {{
                align-items: flex-start;
                flex-direction: column;
            }}
            .kpi-grid {{
                grid-template-columns: repeat(2, minmax(0, 1fr));
            }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def alert_palette(value: str) -> str:
    if value in ("Green Alert", "High-Conviction Rising", "Gaining traction"):
        return GREEN
    if value in ("Red Alert", "High-Conviction Cooling", "Losing momentum"):
        return RED
    return GREY


def format_change(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if pd.isna(number):
        return "—"
    sign = "+" if number > 0 else ""
    return f"{sign}{number:.1f}"


def kpi_card(label: str, value: str, detail: str) -> str:
    return (
        f'<div class="kpi-card"><div class="kpi-label">{label}</div>'
        f'<div class="kpi-value">{value}</div>'
        f'<div class="kpi-detail">{detail}</div></div>'
    )


def plot_consensus_lenses(consensus: pd.DataFrame) -> go.Figure:
    ordered = consensus.sort_values("consensus_score", ascending=True).copy()
    fig = go.Figure()
    for col, label, color, symbol in [
        ("pct_causal_trends", "Lens A: Causal Trends & CUSUM BMI", GOLD, "circle"),
        ("pct_balanced_pca", "Lens B: Balanced GT + IG PCA", BLUE, "diamond"),
        ("pct_deep_multimodal", "Lens C: Deep Multimodal Autoencoder", ORANGE, "square"),
        ("consensus_score", "Unified Consensus Score", INK, "star"),
    ]:
        fig.add_trace(
            go.Scatter(
                x=ordered[col],
                y=ordered["brand_name"],
                name=label,
                mode="markers",
                marker=dict(
                    size=10 if col == "consensus_score" else 8,
                    color=color,
                    symbol=symbol,
                    line=dict(width=1, color=WHITE),
                ),
                hovertemplate=f"<b>%{{y}}</b><br>{label}: %{{x:.1f}}<extra></extra>",
            )
        )
    fig.update_layout(
        height=760,
        margin=dict(l=12, r=20, t=12, b=12),
        paper_bgcolor=WHITE,
        plot_bgcolor=WHITE,
        font=dict(family="DM Sans", color=INK),
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0, font=dict(size=11)),
        xaxis=dict(
            range=[-2, 104],
            title="Cross-Sectional Portfolio Percentile (0–100)",
            gridcolor="#EEEAE2",
            griddash="dot",
        ),
        yaxis=dict(tickfont=dict(size=11, color=INK), gridcolor="#F4F1EA"),
    )
    return fig


def plot_alert_distribution(watchlist: pd.DataFrame) -> go.Figure:
    counts = watchlist["alert"].fillna("Neutral").value_counts()
    names = ["Green Alert", "Neutral", "Red Alert", "Insufficient evidence"]
    values = [int(counts.get(name, 0)) for name in names]
    colors = [GREEN, GREY, RED, "#AAA69D"]

    fig = go.Figure(
        go.Bar(
            x=values,
            y=names,
            orientation="h",
            marker=dict(color=colors, line=dict(width=0)),
            text=[str(value) for value in values],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}: %{x} brands<extra></extra>",
        )
    )
    fig.update_layout(
        height=230,
        margin=dict(l=8, r=32, t=8, b=8),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        xaxis=dict(visible=False, range=[0, max(values + [1]) * 1.18]),
        yaxis=dict(autorange="reversed", tickfont=dict(size=12, color=INK)),
        bargap=0.45,
        showlegend=False,
    )
    return fig


def plot_brand_deep_dive(series: pd.DataFrame, bmi_brand: pd.DataFrame | None = None) -> go.Figure:
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=series["week"],
            y=series["deep_index"],
            name="Deep Multimodal Index",
            mode="lines",
            line=dict(color=INK, width=2.8),
            hovertemplate="<b>%{x|%d %b %Y}</b><br>Deep index %{y:.1f}<extra></extra>",
        )
    )
    if bmi_brand is not None and not bmi_brand.empty:
        fig.add_trace(
            go.Scatter(
                x=pd.to_datetime(bmi_brand["week"]),
                y=bmi_brand["bmi"],
                name="Causal Trends BMI",
                mode="lines",
                line=dict(color=GOLD, width=2.2),
                hovertemplate="<b>%{x|%d %b %Y}</b><br>Causal BMI %{y:.1f}<extra></extra>",
            )
        )
    fig.add_trace(
        go.Scatter(
            x=series["week"],
            y=series["baseline_1_index"],
            name="Equal-weight baseline",
            mode="lines",
            line=dict(color=BLUE, width=1.4, dash="dot"),
            opacity=0.72,
        )
    )
    anomalies = series[pd.to_numeric(series["neural_anomaly"], errors="coerce").fillna(0).astype(bool)]
    if not anomalies.empty:
        fig.add_trace(
            go.Scatter(
                x=anomalies["week"],
                y=anomalies["deep_index"],
                name="Autoencoder regime anomaly",
                mode="markers",
                marker=dict(size=9, color=RED, symbol="circle", line=dict(color=WHITE, width=1)),
                hovertemplate="<b>%{x|%d %b %Y}</b><br>Multimodal anomaly flag<extra></extra>",
            )
        )

    fig.update_layout(
        height=420,
        margin=dict(l=16, r=16, t=12, b=12),
        paper_bgcolor=WHITE,
        plot_bgcolor=WHITE,
        font=dict(family="DM Sans", color=INK),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, font=dict(size=11)),
        hovermode="x unified",
        xaxis=dict(showgrid=False, linecolor=LINE, tickfont=dict(size=11, color=GREY)),
        yaxis=dict(
            range=[0, 100],
            title="Scaled index (0–100)",
            gridcolor="#EEEAE2",
            griddash="dot",
            zeroline=False,
            tickfont=dict(size=11, color=GREY),
        ),
    )
    return fig


def plot_seasonality_overlay(season_weekly: pd.DataFrame, brand_upper: str) -> go.Figure | None:
    if season_weekly.empty:
        return None
    sub = season_weekly[season_weekly["brand"].astype(str).str.upper() == brand_upper].copy()
    if sub.empty:
        return None
    sub["week_dt"] = pd.to_datetime(sub["week"])
    sub["week_of_year"] = sub["week_dt"].dt.isocalendar().week.astype(int)
    fig = go.Figure()
    palette = {2024: "#B4AEA2", 2025: BLUE, 2026: GOLD}
    for yr in sorted(sub["year"].unique()):
        g = sub[sub["year"] == yr].sort_values("week_of_year")
        fig.add_trace(
            go.Scatter(
                x=g["week_of_year"],
                y=g["google_trends"],
                name=str(yr),
                mode="lines",
                line=dict(color=palette.get(int(yr), INK), width=2.6 if int(yr) == 2026 else 1.8),
            )
        )
    fig.update_layout(
        height=300,
        margin=dict(l=12, r=12, t=10, b=10),
        paper_bgcolor=WHITE,
        plot_bgcolor=WHITE,
        font=dict(family="DM Sans", color=INK),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        xaxis=dict(title="ISO Week of Year (1–52)", showgrid=False, linecolor=LINE),
        yaxis=dict(title="Raw Google Trends (0–100)", gridcolor="#EEEAE2", griddash="dot"),
    )
    return fig


def plot_benchmark(metrics: pd.DataFrame) -> go.Figure:
    aggregate = (
        metrics[metrics["brand_name"] == "__ALL__"]
        .copy()
        .sort_values("velocity_ndcg_at_10", ascending=True)
    )
    labels = aggregate["model"].tolist()
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=aggregate["velocity_ndcg_at_10"],
            y=labels,
            orientation="h",
            marker=dict(
                color=[GOLD if "Chronos" in label or "LSTM" in label else "#9F9A8D" for label in labels]
            ),
            text=[f"{value:.3f}" for value in aggregate["velocity_ndcg_at_10"]],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}<br>Velocity NDCG@10 %{x:.3f}<extra></extra>",
        )
    )
    fig.update_layout(
        height=320,
        margin=dict(l=10, r=35, t=10, b=10),
        paper_bgcolor=WHITE,
        plot_bgcolor=WHITE,
        xaxis=dict(range=[0, 1.12], title="Velocity NDCG@10", gridcolor="#EEEAE2", griddash="dot"),
        yaxis=dict(tickfont=dict(size=12)),
        bargap=0.38,
    )
    return fig


st.set_page_config(
    page_title="Brand Momentum Intelligence · Lane Crawford",
    page_icon="◆",
    layout="wide",
)
inject_css()

try:
    index, watchlist, metrics = load_outputs()
except FileNotFoundError as exc:
    st.error(str(exc))
    st.stop()

ugc_status = load_public_ugc_status()
consensus = read_csv_if_exists(str(OUTPUTS / "consensus_watchlist.csv"))
consensus_summary = read_json_if_exists(str(OUTPUTS / "consensus_summary.json"))
bmi_weekly = read_parquet_if_exists(str(OUTPUTS / "bmi" / "bmi_weekly.parquet"))
bmi_changes = read_csv_if_exists(str(OUTPUTS / "bmi" / "change_points.csv"))
bmi_level_metrics = read_csv_if_exists(str(OUTPUTS / "summary" / "model_comparison.csv"))
bmi_targets = read_csv_if_exists(str(OUTPUTS / "bmi" / "targets_check.csv"))
bmi_ablation_2 = read_csv_if_exists(str(OUTPUTS / "summary" / "ablation_lift.csv"))
bmi_ablation_21 = read_csv_if_exists(str(OUTPUTS / "ablation" / "ablation_metrics_complete_3y.csv"))
v4_season = read_csv_if_exists(str(OUTPUTS / "v4_index" / "seasonality.csv"))
v4_season_weekly = read_csv_if_exists(str(OUTPUTS / "v4_index" / "dashboard" / "season_weekly.csv"))
v4_rank_models = read_csv_if_exists(str(OUTPUTS / "v4_index" / "dashboard" / "model_accuracy.csv"))
v4_social_ablation = read_csv_if_exists(str(OUTPUTS / "v4_models" / "h4_h12" / "social_ablation.csv"))
ig_coverage_audit = read_csv_if_exists(str(DATA_PROCESSED / "ig_coverage_by_brand.csv"))
data_quality_report = read_json_if_exists(str(DATA_PROCESSED / "data_quality_report.json"))

latest_week = index["week"].max()
counts = watchlist["alert"].fillna("Neutral").value_counts()
green_count = int(counts.get("Green Alert", 0))
red_count = int(counts.get("Red Alert", 0))
insufficient_count = int(counts.get("Insufficient evidence", 0))
rankable = watchlist[watchlist["alert"] != "Insufficient evidence"]
top_brand = rankable.sort_values("deep_index", ascending=False).iloc[0] if not rankable.empty else None
forecast_statuses = (
    sorted(watchlist["forecast_status"].dropna().astype(str).unique())
    if "forecast_status" in watchlist
    else []
)

st.markdown(
    f"""
    <div class="topline">
      <div>
        <div class="eyebrow">Lane Crawford · Unified Applied Deep Learning & Statistical Intelligence</div>
        <h1 class="brand-title">Brand Momentum Intelligence</h1>
        <p class="brand-subtitle">{watchlist['brand_name'].nunique()} Home & Lifestyle brands · 3 Index Lenses & 3 Forecasting Protocols · Data through {latest_week.strftime('%d %b %Y')}</p>
      </div>
      <div class="privacy-pill"><span class="privacy-dot"></span>Governed brand-level aggregate data only</div>
    </div>
    """,
    unsafe_allow_html=True,
)
if any(status.startswith("fallback:") for status in forecast_statuses):
    st.warning(
        "Forecast model unavailable; the saved output uses a fallback and must not be interpreted as predictive lift."
    )

tab_consensus, tab_watchlist, tab_deep_dive, tab_benchmark, tab_sources = st.tabs(
    [
        "Multi-Lens Consensus",
        "Multimodal Watchlist",
        "Brand Deep Dive & Seasonality",
        "Forecast & Ablation Lab",
        "Governance & Coverage Audit",
    ]
)

with tab_consensus:
    if consensus.empty:
        st.info("Run `python src/build_consensus_watchlist.py` to generate the multi-lens consensus watchlist.")
    else:
        top_c = consensus.iloc[0]
        high_agree = int((consensus["lens_agreement"] == "High Consensus").sum())
        concord = consensus_summary.get("pairwise_rank_concordance", {})
        gt_rho = concord.get("gt_tscore_vs_causal_trends", {}).get("spearman_rho", float("nan"))
        rising_cnt = int(consensus["consensus_action"].astype(str).str.contains("Rising").sum())

        c_kpis = [
            kpi_card(
                "Consensus #1 Brand",
                str(top_c["brand_name"]).title(),
                f"Consensus percentile {float(top_c['consensus_score']):.1f} · {top_c['lens_agreement']}",
            ),
            kpi_card(
                "Rising Conviction",
                f"{rising_cnt} brands",
                "Top cross-lens momentum candidates",
            ),
            kpi_card(
                "High Lens Agreement",
                f"{high_agree} / {len(consensus)}",
                "Rank spread ≤ 8 across all 3 index definitions",
            ),
            kpi_card(
                "Search Lens Concordance",
                f"ρ = {gt_rho:.2f}" if pd.notna(gt_rho) else "—",
                "Causal Trends BMI vs Two-Stage GT T-score",
            ),
        ]
        st.markdown(f'<div class="kpi-grid">{"".join(c_kpis)}</div>', unsafe_allow_html=True)

        left_c, right_c = st.columns([1.35, 1.0], gap="large")
        with left_c:
            st.markdown(
                '<div class="section-heading"><h3>Cross-Lens Portfolio Alignment</h3>'
                '<span>Causal Trends BMI vs. Balanced GT+IG PCA vs. Deep Multimodal Autoencoder</span></div>',
                unsafe_allow_html=True,
            )
            st.plotly_chart(plot_consensus_lenses(consensus), use_container_width=True)

        with right_c:
            st.markdown(
                '<div class="section-heading"><h3>Three Index Philosophies</h3>'
                '<span>Complementary perspectives on the same 30 brands</span></div>',
                unsafe_allow_html=True,
            )
            st.markdown(
                """
                - **Lens A — Causal Trends & CUSUM BMI:** Scale-free within-brand expanding percentiles (Demand, 4w Velocity, Acceleration, Peer Rank, Two-Sided CUSUM structural shift) on raw Google Trends with Empirical-Bayes tier shrinkage.
                - **Lens B — Two-Stage Balanced GT + IG PCA:** Separate PCAs on 4 Google Trends signals and 4 Instagram traction signals (with comments-only fallback when likes are hidden), combined 50/50 on a T-score scale (`50 ± 10`).
                - **Lens C — Deep Multimodal Autoencoder Index:** Integrates `BAAI/bge-m3` caption hype & semantic drift + `SigLIP` visual novelty + engagement dynamics, flagging regime anomalies via reconstruction error.
                """
            )
            if concord:
                concord_rows = [
                    {"Comparison": k.replace("_", " ").title(), "Spearman ρ": v.get("spearman_rho"), "p-value": v.get("p_value")}
                    for k, v in concord.items()
                ]
                st.dataframe(pd.DataFrame(concord_rows), use_container_width=True, hide_index=True)

            st.markdown(
                '<div class="section-heading"><h3>Actionable Consensus Buckets</h3>'
                '<span>Portfolio distribution</span></div>',
                unsafe_allow_html=True,
            )
            bucket_df = (
                consensus["consensus_action"]
                .value_counts()
                .rename_axis("Buyer Recommendation")
                .reset_index(name="Brands")
            )
            st.dataframe(bucket_df, use_container_width=True, hide_index=True)

        st.markdown(
            '<div class="section-heading"><h3>Unified 30-Brand Consensus Watchlist</h3>'
            '<span>Side-by-side scores, ranks, agreement diagnostics, and seasonality</span></div>',
            unsafe_allow_html=True,
        )
        show_cols = [
            c
            for c in [
                "consensus_rank",
                "brand_name",
                "consensus_score",
                "consensus_action",
                "lens_agreement",
                "causal_trends_bmi",
                "rank_causal_trends",
                "balanced_pca_score",
                "rank_balanced_pca",
                "deep_multimodal_score",
                "rank_deep_multimodal",
                "primary_modality_driver",
                "season_type",
                "ig_coverage_class",
            ]
            if c in consensus.columns
        ]
        st.dataframe(
            consensus[show_cols].rename(
                columns={
                    "consensus_rank": "Rank",
                    "brand_name": "Brand",
                    "consensus_score": "Consensus Pct",
                    "consensus_action": "Consensus Signal",
                    "lens_agreement": "Lens Agreement",
                    "causal_trends_bmi": "Causal BMI",
                    "rank_causal_trends": "Causal Rank",
                    "balanced_pca_score": "Balanced GT+IG",
                    "rank_balanced_pca": "GT+IG Rank",
                    "deep_multimodal_score": "Deep Multimodal",
                    "rank_deep_multimodal": "Deep Rank",
                    "primary_modality_driver": "Modality Driver",
                    "season_type": "Seasonality",
                    "ig_coverage_class": "IG Coverage",
                }
            ),
            use_container_width=True,
            hide_index=True,
            column_config={
                "Consensus Pct": st.column_config.ProgressColumn("Consensus Pct", format="%.1f", min_value=0, max_value=100),
                "Causal BMI": st.column_config.NumberColumn(format="%.1f"),
                "Balanced GT+IG": st.column_config.NumberColumn(format="%.1f"),
                "Deep Multimodal": st.column_config.NumberColumn(format="%.1f"),
            },
        )

with tab_watchlist:
    kpis = [
        kpi_card("Brands monitored", str(watchlist["brand_name"].nunique()), "Aligned weekly portfolio"),
        kpi_card("Green alerts", str(green_count), "Positive 12-week model change"),
        kpi_card("Red alerts", str(red_count), "Negative 12-week model change"),
        kpi_card(
            "Leading deep score",
            str(top_brand["brand_name"]).title() if top_brand is not None else "—",
            f"Observed score {float(top_brand['deep_index']):.1f}" if top_brand is not None else f"{insufficient_count} need more evidence",
        ),
    ]
    st.markdown(f'<div class="kpi-grid">{"".join(kpis)}</div>', unsafe_allow_html=True)

    left, right = st.columns([1.05, 1.55], gap="large")
    with left:
        st.markdown(
            f'<div class="section-heading"><h3>Alert mix</h3><span>Share of {watchlist["brand_name"].nunique()} brands</span></div>',
            unsafe_allow_html=True,
        )
        st.plotly_chart(plot_alert_distribution(watchlist), use_container_width=True)

        signal_labels = (
            watchlist["top_driving_signal"]
            .fillna("Insufficient signal history")
            .astype(str)
            .str.replace(r" \((?:rising|falling)\)$", "", regex=True)
        )
        signal_counts = signal_labels[
            ~signal_labels.isin(["No material signal shift", "Insufficient signal history"])
        ].value_counts()
        driver = signal_counts.index[0] if not signal_counts.empty else "No clear shift"
        st.markdown(
            f'<div class="kpi-card"><div class="kpi-label">Largest observed signal shift</div>'
            f'<div class="kpi-value" style="font-size:29px">{driver}</div>'
            f'<div class="kpi-detail">{int(signal_counts.iloc[0]) if not signal_counts.empty else 0} brands; standardized recent change, not causal attribution</div></div>',
            unsafe_allow_html=True,
        )

    with right:
        st.markdown(
            '<div class="section-heading"><h3>Top Deep Multimodal Ranking</h3><span>Observed multimodal momentum & 12w outlook</span></div>',
            unsafe_allow_html=True,
        )
        ranked = watchlist.sort_values("deep_index", ascending=False, na_position="last").head(12)
        cards = []
        for rank, (_, row) in enumerate(ranked.iterrows(), start=1):
            change = row.get("forecast_change_12w", float("nan"))
            color = alert_palette(str(row.get("alert", "Neutral")))
            score = row["deep_index"]
            score_label = f"{float(score):.1f}" if pd.notna(score) else "—"
            cards.append(
                f'<div class="brand-card"><div class="brand-card-grid">'
                f'<div class="rank">{rank:02d}</div>'
                f'<div><div class="brand-name">{row["brand_name"]}</div>'
                f'<div class="brand-driver">{row.get("top_driving_signal", "Search")} · {row.get("alert", "Neutral")}</div></div>'
                f'<div class="brand-score">{score_label}</div>'
                f'<div class="brand-change" style="color:{color}">{format_change(change)}</div>'
                f"</div></div>"
            )
        st.markdown("".join(cards), unsafe_allow_html=True)

    st.markdown(
        '<div class="section-heading"><h3>Complete Multimodal Watchlist</h3><span>Filter and sort across the portfolio</span></div>',
        unsafe_allow_html=True,
    )
    display = watchlist[
        [
            "brand_name",
            "latest_trend_interest",
            "search_change_4w",
            "search_direction_4w",
            "forecast_12w",
            "forecast_change_12w",
            "forecast_velocity_12w",
            "deep_index",
            "alert",
            "top_driving_signal",
            "top_driving_signal_change_z",
            "social_coverage_12w",
            "forecast_status",
        ]
    ].rename(
        columns={
            "brand_name": "Brand",
            "latest_trend_interest": "Latest Trends",
            "search_change_4w": "Observed search change (4w)",
            "search_direction_4w": "Observed search direction",
            "forecast_12w": "12-week forecast",
            "forecast_change_12w": "12-week change",
            "forecast_velocity_12w": "12-week velocity / week",
            "deep_index": "Momentum",
            "alert": "Alert",
            "top_driving_signal": "Largest observed signal shift",
            "top_driving_signal_change_z": "Signal shift (historical SDs)",
            "social_coverage_12w": "Social coverage (12w)",
            "forecast_status": "Forecast status",
        }
    )
    st.dataframe(
        display,
        use_container_width=True,
        hide_index=True,
        column_config={
            "Momentum": st.column_config.ProgressColumn("Momentum", format="%.1f", min_value=0, max_value=100),
            "Latest Trends": st.column_config.NumberColumn(format="%.2f"),
            "Observed search change (4w)": st.column_config.NumberColumn(format="+.2f"),
            "12-week forecast": st.column_config.NumberColumn(format="%.2f"),
            "12-week change": st.column_config.NumberColumn(format="+%.2f"),
            "12-week velocity / week": st.column_config.NumberColumn(format="+%.3f"),
            "Signal shift (historical SDs)": st.column_config.NumberColumn(format="+.2f"),
            "Social coverage (12w)": st.column_config.NumberColumn(format="%.2f"),
        },
    )

with tab_deep_dive:
    control, meta_strip = st.columns([1, 2.4], gap="large")
    with control:
        brand_names = sorted(index["brand_name"].unique())
        default_brand = (
            str(consensus.iloc[0]["brand_name"])
            if not consensus.empty
            else (str(top_brand["brand_name"]) if top_brand is not None else brand_names[0])
        )
        brand = st.selectbox(
            "Select Brand",
            brand_names,
            index=brand_names.index(default_brand) if default_brand in brand_names else 0,
        )

    series = index[index["brand_name"] == brand].sort_values("week")
    latest = series.iloc[-1]
    anomaly_count = int(pd.to_numeric(series["neural_anomaly"], errors="coerce").fillna(0).sum())
    bmi_brand = (
        bmi_weekly[bmi_weekly["brand_name"].astype(str).str.upper() == brand].sort_values("week")
        if not bmi_weekly.empty
        else pd.DataFrame()
    )
    cons_row = (
        consensus[consensus["brand_name"] == brand].iloc[0]
        if not consensus.empty and (consensus["brand_name"] == brand).any()
        else None
    )

    with meta_strip:
        if cons_row is not None:
            st.markdown(
                f"**Consensus Rank #{int(cons_row['consensus_rank'])}** ({cons_row['consensus_action']} · {cons_row['lens_agreement']})  \n"
                f"Modality Driver: `{cons_row.get('primary_modality_driver', '—')}` · "
                f"Seasonality: `{cons_row.get('season_type', '—')}` · "
                f"Trends Tier: `{cons_row.get('trends_quality_tier', '—')}` · "
                f"IG Coverage: `{cons_row.get('ig_coverage_class', '—')}`"
            )

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Deep Multimodal", f"{float(latest['deep_index']):.1f}")
    c2.metric(
        "Causal Trends BMI",
        f"{float(bmi_brand.iloc[-1]['bmi']):.1f}" if not bmi_brand.empty else f"{float(latest['trend_score']):.1f}",
    )
    c3.metric(
        "Balanced GT+IG T-Score",
        f"{float(cons_row['balanced_pca_score']):.1f}" if cons_row is not None else f"{float(latest['pca_index']):.1f}",
    )
    c4.metric("Regime Anomalies", str(anomaly_count))

    st.markdown(
        '<div class="section-heading"><h3>Three-Year Multi-Lens Trajectory</h3>'
        '<span>Deep Multimodal Index, Causal Trends BMI, and Autoencoder Regime Anomalies</span></div>',
        unsafe_allow_html=True,
    )
    st.plotly_chart(plot_brand_deep_dive(series, bmi_brand), use_container_width=True)

    col_causal, col_season = st.columns([1.0, 1.15], gap="large")
    with col_causal:
        st.markdown(
            '<div class="section-heading"><h3>Causal BMI Decomposition & Structural Breaks</h3>'
            '<span>5 scale-free components + CUSUM/PELT shifts</span></div>',
            unsafe_allow_html=True,
        )
        if not bmi_brand.empty:
            b_last = bmi_brand.iloc[-1]
            comp_names = ["Demand Level", "4w Velocity", "Acceleration", "Peer Competitiveness", "CUSUM Shift"]
            comp_vals = [
                float(b_last.get("c_demand", 50)),
                float(b_last.get("c_velocity", 50)),
                float(b_last.get("c_accel", 50)),
                float(b_last.get("c_peer", 50)),
                float(b_last.get("c_shift", 50)),
            ]
            comp_fig = go.Figure(
                go.Bar(
                    x=comp_vals,
                    y=comp_names,
                    orientation="h",
                    marker=dict(color=[GOLD, GREEN, BLUE, ORANGE, RED]),
                    text=[f"{v:.1f}" for v in comp_vals],
                    textposition="outside",
                    cliponaxis=False,
                )
            )
            comp_fig.update_layout(
                height=250,
                margin=dict(l=8, r=32, t=8, b=8),
                paper_bgcolor=WHITE,
                plot_bgcolor=WHITE,
                xaxis=dict(range=[0, 110], visible=False),
                yaxis=dict(autorange="reversed"),
                bargap=0.35,
            )
            st.plotly_chart(comp_fig, use_container_width=True)

        if not bmi_changes.empty:
            b_cp = bmi_changes[bmi_changes["brand_name"].astype(str).str.upper() == brand]
            if not b_cp.empty:
                st.dataframe(b_cp.tail(8), use_container_width=True, hide_index=True)
            else:
                st.caption("No structural change-point alarms triggered for this brand.")

    with col_season:
        st.markdown(
            '<div class="section-heading"><h3>Calendar Seasonality Profile (2024–2026)</h3>'
            '<span>Year-over-year weekly search-interest comparison</span></div>',
            unsafe_allow_html=True,
        )
        s_fig = plot_seasonality_overlay(v4_season_weekly, brand)
        if s_fig is not None:
            st.plotly_chart(s_fig, use_container_width=True)
        if not v4_season.empty:
            s_row = v4_season[v4_season["brand"].astype(str).str.upper() == brand]
            if not s_row.empty:
                st.dataframe(s_row, use_container_width=True, hide_index=True)

with tab_benchmark:
    p_level, p_rank, p_rolling, p_ablation = st.tabs(
        [
            "Protocol A: 10-Model Level Benchmark (h=1,4w)",
            "Protocol B: Cross-Sectional Rank IC (h=4,8,12w)",
            "Protocol C: 52w Holdout & 8-Origin Rolling",
            "Social & Multimodal Feature Ablations",
        ]
    )

    with p_level:
        st.markdown(
            '<div class="section-heading"><h3>Short-Horizon Search-Level Benchmark (Strict 80/20 Split)</h3>'
            '<span>10 statistical, tree, deep-sequence, and pretrained foundation models across all 30 brands</span></div>',
            unsafe_allow_html=True,
        )
        if bmi_level_metrics.empty:
            st.info(" short-horizon benchmark currently running or not yet generated (`python -m src.bmi.pipeline --step forecast`).")
        else:
            for h_val, col_box in zip((1, 4), st.columns(2, gap="large")):
                sub_m = bmi_level_metrics[bmi_level_metrics["horizon"] == h_val].sort_values("rmse")
                if not sub_m.empty:
                    top_m = sub_m.iloc[0]
                    with col_box:
                        st.metric(
                            f"Best h={h_val}w Model",
                            str(top_m["model"]),
                            f"RMSE {float(top_m['rmse']):.2f} ({float(top_m['gain_vs_persistence']):+.1%} vs Persistence)",
                        )
                        st.dataframe(
                            sub_m[
                                [
                                    c
                                    for c in [
                                        "model",
                                        "rmse",
                                        "mae",
                                        "mase",
                                        "gain_vs_persistence",
                                        "direction_accuracy",
                                        "vel_spearman_cs",
                                    ]
                                    if c in sub_m.columns
                                ]
                            ],
                            use_container_width=True,
                            hide_index=True,
                        )
            if not bmi_targets.empty:
                passed = int(bmi_targets["passed"].sum()) if "passed" in bmi_targets.columns else 0
                st.caption(f"Pre-declared acceptance targets met: {passed} / {len(bmi_targets)}")
                st.dataframe(bmi_targets, use_container_width=True, hide_index=True)

    with p_rank:
        st.markdown(
            '<div class="section-heading"><h3>Medium-Horizon Relative Log-Momentum Ranking (h=4, 8, 12 Weeks)</h3>'
            '<span>Cross-sectional Spearman Rank IC & Precision@5 on 80/20 Split and 52-Week Holdout</span></div>',
            unsafe_allow_html=True,
        )
        if v4_rank_models.empty:
            st.info("Rank-IC summary table not found (`outputs/v4_index/dashboard/model_accuracy.csv`).")
        else:
            st.dataframe(v4_rank_models, use_container_width=True, hide_index=True)
            st.caption(
                "Target: log1p(mean future h weeks) - log1p(mean trailing h weeks). "
                "Pretrained Chronos-2 consistently achieves top cross-sectional Spearman Rank IC across h=4, 8, and 12 weeks."
            )

    with p_rolling:
        st.markdown(
            '<div class="section-heading"><h3>52-Week Multimodal Holdout & 8-Origin Rolling Robustness</h3>'
            '<span>Level accuracy, velocity NDCG@10, and repeated rolling-origin stability</span></div>',
            unsafe_allow_html=True,
        )
        if not metrics.empty:
            aggregate = metrics[metrics["brand_name"] == "__ALL__"].copy()
            chart_left, table_right = st.columns([1.15, 1], gap="large")
            with chart_left:
                st.plotly_chart(plot_benchmark(metrics), use_container_width=True)
            with table_right:
                st.dataframe(
                    aggregate[
                        [
                            "model",
                            "spearman_rho",
                            "velocity_ndcg_at_10",
                            "mase",
                            "mean_absolute_error",
                            "velocity_direction_accuracy",
                            "forecast_status",
                        ]
                    ],
                    use_container_width=True,
                    hide_index=True,
                )
        rolling_path = OUTPUTS / "rolling_origin_summary.csv"
        if rolling_path.is_file():
            st.markdown("#### 8-Origin Rolling Evaluation (4, 8, and 12 Weeks)")
            st.dataframe(pd.read_csv(rolling_path), use_container_width=True, hide_index=True)

    with p_ablation:
        st.markdown(
            '<div class="section-heading"><h3>Unified Social & Multimodal Feature Ablations</h3>'
            '<span>Testing incremental forecast lift of Instagram engagement, bge-m3 text, and SigLIP image blocks</span></div>',
            unsafe_allow_html=True,
        )
        st.info(
            "**Convergent Finding Across Workstreams:** Both the governed Ridge search-level ablations (2-brand compulsory "
            "& 21-brand complete-3yr subsets) and the 30-brand 3-block multimodal Rank-IC ablation confirm that Instagram "
            "engagement, caption (`bge-m3`), and visual (`SigLIP`) signals provide high value for **current nowcasting and "
            "anomaly attribution**, whereas pretrained univariate Google Trends dynamics (`Chronos-2` / `Chronos-Bolt`) "
            "achieve lower out-of-sample error for **future search forecasting**."
        )
        col_a1, col_a2 = st.columns(2, gap="large")
        with col_a1:
            st.markdown("#### Search-Level Ridge Ablation (Compulsory 2-Brand & 21-Brand Complete-3yr)")
            if not bmi_ablation_2.empty:
                st.dataframe(bmi_ablation_2, use_container_width=True, hide_index=True)
            if not bmi_ablation_21.empty:
                st.caption("Expanded 21-Brand Complete 3-Year Visible-Likes Subset:")
                st.dataframe(
                    bmi_ablation_21[["model", "horizon", "rmse", "mae", "mase", "direction_accuracy", "n_obs"]],
                    use_container_width=True,
                    hide_index=True,
                )
        with col_a2:
            st.markdown("#### Multimodal Block Ablation (Engagement vs. bge-m3 Text vs. SigLIP Image)")
            if not v4_social_ablation.empty:
                st.dataframe(v4_social_ablation, use_container_width=True, hide_index=True)

with tab_sources:
    st.markdown(
        '<div class="section-heading"><h3>Signal Availability & Governed Coverage Audit</h3>'
        '<span>Freshness, missing-value NaN policy, likes visibility, and platform access boundaries</span></div>',
        unsafe_allow_html=True,
    )
    if data_quality_report:
        q1, q2, q3, q4 = st.columns(4)
        q1.metric("Complete 3-Yr IG (Posts+Likes)", f"{data_quality_report.get('n_complete_3y', 0)} brands")
        q2.metric("Complete 3-Yr Posts (Hidden Likes)", f"{data_quality_report.get('n_complete_3y_posts_only', 0)} brands")
        q3.metric("Capped Recent Window", f"{data_quality_report.get('n_capped_recent', 0)} brands")
        q4.metric("Trends Missing Rows", str(data_quality_report.get("trends_nan_rows", 0)))

    latest_12_weeks = index[index["week"] > latest_week - pd.Timedelta(weeks=12)].copy()
    if "is_active_week" in latest_12_weeks:
        brand_coverage = (
            pd.to_numeric(latest_12_weeks["is_active_week"], errors="coerce")
            .fillna(0)
            .groupby(latest_12_weeks["brand_name"])
            .mean()
        )
        mean_social_coverage = float(brand_coverage.mean()) if not brand_coverage.empty else 0.0
        active_social_brands = int((brand_coverage > 0).sum())
        lowest_coverage = brand_coverage.sort_values().head(5)
    else:
        brand_coverage = pd.Series(dtype=float)
        mean_social_coverage = 0.0
        active_social_brands = 0
        lowest_coverage = pd.Series(dtype=float)

    trend_observations = int(latest_12_weeks["trend_interest"].notna().sum())
    trend_total = int(latest_12_weeks["brand_name"].nunique() * 12)
    rows = [
        {
            "Source": "Google Trends (Raw & Anchored)",
            "Status": "Available (160 weeks)",
            "Coverage / latest": f"{trend_observations}/{trend_total} recent brand-weeks observed (4,800 total)",
            "Collection scope": "Global weekly search interest; within-brand & anchored matrices",
        },
        {
            "Source": "Official Instagram (Business Discovery)",
            "Status": "Available across 30 brands",
            "Coverage / latest": (
                f"12,100 cached posts · {mean_social_coverage:.1%} mean recent activity ({active_social_brands}/30 active)"
            ),
            "Collection scope": "Brand-owned public account aggregates; hidden likes & pre-window weeks kept as NaN",
        },
    ]

    public_panel = ROOT / "data/processed/public_ugc_weekly.csv"
    source_status = ugc_status.get("sources", {})
    if not isinstance(source_status, dict):
        source_status = {}
    for key, label in (
        ("instagram", "Instagram public UGC (Pilot)"),
        ("threads", "Threads public UGC (Pilot)"),
    ):
        result = source_status.get(key, {})
        result = result if isinstance(result, dict) else {}
        state = str(result.get("status", "not_checked"))
        detail = str(result.get("reason", "No successful collection is recorded."))
        platform_name = "instagram_hashtag" if key == "instagram" else "threads_keyword"
        count = 0
        latest_ugc_week = "—"
        if public_panel.is_file():
            panel = pd.read_csv(public_panel)
            panel = panel[panel["platform"] == platform_name]
            count = int(panel["sampled_post_count"].sum()) if not panel.empty else 0
            latest_ugc_week = str(panel["week"].max()) if not panel.empty else "—"
        rows.append(
            {
                "Source": label,
                "Status": state.replace("_", " ").title(),
                "Coverage / latest": f"{count} sampled posts; latest sampled week {latest_ugc_week}",
                "Collection scope": detail,
            }
        )
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    if not ig_coverage_audit.empty:
        st.markdown(
            '<div class="section-heading"><h3>Per-Brand Instagram Coverage & Likes-Visibility Audit</h3>'
            '<span>Strict NaN governance: unobservable likes and pre-window weeks are never zero-filled</span></div>',
            unsafe_allow_html=True,
        )
        st.dataframe(ig_coverage_audit, use_container_width=True, hide_index=True)

    if not lowest_coverage.empty:
        st.caption(
            "Lowest official-Instagram activity coverage in the latest 12 feature weeks: "
            + ", ".join(f"{b} {cov:.1%}" for b, cov in lowest_coverage.items())
            + ". A quiet official account is not proof of zero consumer interest."
        )
    st.warning(
        "Governance Notice: No PII, usernames, post IDs, or comments are persisted. "
        "Static follower counts are current scale context only and are never injected as historical features. "
        "Public attention signals measure brand/search visibility, not Hong Kong sell-through."
    )
