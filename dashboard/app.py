#!/usr/bin/env python3
"""Lane Crawford brand momentum dashboard."""

import json
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ROOT / "outputs"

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


def load_outputs() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    index_paths = [
        OUTPUTS / "momentum_index_full.parquet",
        OUTPUTS / "momentum_index_backtest.parquet",
    ]
    index_path = next((path for path in index_paths if path.is_file()), None)
    if index_path is None:
        raise FileNotFoundError("Run the index builder before opening the dashboard.")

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
    path = OUTPUTS / "public_ugc_status.json"
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8") as source:
        payload = json.load(source)
    if not isinstance(payload, dict):
        raise ValueError(f"{path} must contain a JSON object.")
    return payload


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
            gap: 28px;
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
            font-size: 34px;
            line-height: 1;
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
    if value == "Green Alert":
        return GREEN
    if value == "Red Alert":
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
            marker=dict(
                color=colors,
                line=dict(width=0),
            ),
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
        bargap=.45,
        showlegend=False,
    )
    return fig


def plot_brand_deep_dive(series: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=series["week"],
            y=series["deep_index"],
            name="Deep momentum",
            mode="lines",
            line=dict(color=INK, width=3),
            hovertemplate="<b>%{x|%d %b %Y}</b><br>Deep index %{y:.1f}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=series["week"],
            y=series["trend_score"],
            name="Google Trends",
            mode="lines",
            line=dict(color=GOLD, width=2),
            hovertemplate="<b>%{x|%d %b %Y}</b><br>Google Trends %{y:.1f}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=series["week"],
            y=series["baseline_1_index"],
            name="Equal-weight baseline",
            mode="lines",
            line=dict(color=BLUE, width=1.4, dash="dot"),
            opacity=.72,
        )
    )
    anomalies = series[pd.to_numeric(series["neural_anomaly"], errors="coerce").fillna(0).astype(bool)]
    if not anomalies.empty:
        fig.add_trace(
            go.Scatter(
                x=anomalies["week"],
                y=anomalies["deep_index"],
                name="Regime anomaly",
                mode="markers",
                marker=dict(
                    size=9,
                    color=RED,
                    symbol="circle",
                    line=dict(color=WHITE, width=1),
                ),
                hovertemplate="<b>%{x|%d %b %Y}</b><br>Potential structural shift<extra></extra>",
            )
        )

    fig.update_layout(
        height=430,
        margin=dict(l=16, r=16, t=12, b=12),
        paper_bgcolor=WHITE,
        plot_bgcolor=WHITE,
        font=dict(family="DM Sans", color=INK),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="left",
            x=0,
            font=dict(size=11),
        ),
        hovermode="x unified",
        xaxis=dict(
            showgrid=False,
            linecolor=LINE,
            tickfont=dict(size=11, color=GREY),
        ),
        yaxis=dict(
            range=[0, 100],
            title="Scaled signal",
            gridcolor="#EEEAE2",
            griddash="dot",
            zeroline=False,
            tickfont=dict(size=11, color=GREY),
        ),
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
                color=[
                    GOLD if "Chronos" in label or "LSTM" in label else "#9F9A8D"
                    for label in labels
                ]
            ),
            text=[f"{value:.3f}" for value in aggregate["velocity_ndcg_at_10"]],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}<br>Velocity NDCG@10 %{x:.3f}<extra></extra>",
        )
    )
    fig.update_layout(
        height=330,
        margin=dict(l=10, r=35, t=10, b=10),
        paper_bgcolor=WHITE,
        plot_bgcolor=WHITE,
        xaxis=dict(
            range=[0, 1.12],
            title="Velocity NDCG@10",
            gridcolor="#EEEAE2",
            griddash="dot",
        ),
        yaxis=dict(tickfont=dict(size=12)),
        bargap=.38,
    )
    return fig


st.set_page_config(
    page_title="Brand Momentum Index",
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

latest_week = index["week"].max()
counts = watchlist["alert"].fillna("Neutral").value_counts()
green_count = int(counts.get("Green Alert", 0))
red_count = int(counts.get("Red Alert", 0))
neutral_count = int(counts.get("Neutral", 0))
insufficient_count = int(counts.get("Insufficient evidence", 0))
rankable = watchlist[watchlist["alert"] != "Insufficient evidence"]
top_brand = (
    rankable.sort_values("deep_index", ascending=False).iloc[0]
    if not rankable.empty
    else None
)
forecast_statuses = (
    sorted(watchlist["forecast_status"].dropna().astype(str).unique())
    if "forecast_status" in watchlist
    else []
)

st.markdown(
    f"""
    <div class="topline">
      <div>
        <div class="eyebrow">Lane Crawford · Applied Deep Learning</div>
        <h1 class="brand-title">Brand Momentum Intelligence</h1>
        <p class="brand-subtitle">{watchlist['brand_name'].nunique()} brands · 12-week attention outlook · Data through {latest_week.strftime('%d %b %Y')}</p>
      </div>
      <div class="privacy-pill"><span class="privacy-dot"></span>Brand-level aggregate data only</div>
    </div>
    """,
    unsafe_allow_html=True,
)
if any(status.startswith("fallback:") for status in forecast_statuses):
    st.warning(
        "Forecast model unavailable; the saved output uses a fallback and must not be interpreted as predictive lift."
    )

tab_watchlist, tab_deep_dive, tab_benchmark, tab_sources = st.tabs(
    ["Executive Watchlist", "Brand Deep Dive", "AI Benchmarking", "Data Sources"]
)

with tab_watchlist:
    kpis = [
        kpi_card("Brands monitored", str(watchlist["brand_name"].nunique()), "Aligned weekly portfolio"),
        kpi_card("Green alerts", str(green_count), "Positive 12-week model change"),
        kpi_card("Red alerts", str(red_count), "Negative 12-week model change"),
        kpi_card(
            "Leading brand",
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
            ~signal_labels.isin(
                ["No material signal shift", "Insufficient signal history"]
            )
        ].value_counts()
        driver = signal_counts.index[0] if not signal_counts.empty else "No clear shift"
        st.markdown(
            f'<div class="kpi-card"><div class="kpi-label">Largest observed signal shift</div>'
            f'<div class="kpi-value" style="font-size:29px">{driver}</div>'
            f'<div class="kpi-detail">{int(signal_counts.iloc[0]) if not signal_counts.empty else 0} brands; standardized recent change, not causal or forecast attribution</div></div>',
            unsafe_allow_html=True,
        )

    with right:
        st.markdown(
            '<div class="section-heading"><h3>Brand ranking</h3><span>Observed social momentum score</span></div>',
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
                f'</div></div>'
            )
        st.markdown("".join(cards), unsafe_allow_html=True)

    st.markdown(
        '<div class="section-heading"><h3>Complete watchlist</h3><span>Filter and sort across the portfolio</span></div>',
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
            "Momentum": st.column_config.ProgressColumn(
                "Momentum", format="%.1f", min_value=0, max_value=100
            ),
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
    control, _ = st.columns([1, 3], gap="large")
    with control:
        brand_names = sorted(index["brand_name"].unique())
        default_brand = (
            str(top_brand["brand_name"])
            if top_brand is not None
            else brand_names[0]
        )
        brand = st.selectbox(
            "Brand",
            brand_names,
            index=brand_names.index(default_brand) if default_brand in brand_names else 0,
        )

    series = index[index["brand_name"] == brand].sort_values("week")
    latest = series.iloc[-1]
    anomaly_count = int(pd.to_numeric(series["neural_anomaly"], errors="coerce").fillna(0).sum())

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Deep momentum", f"{float(latest['deep_index']):.1f}")
    c2.metric("Google Trends", f"{float(latest['trend_score']):.1f}")
    c3.metric("PCA index", f"{float(latest['pca_index']):.1f}")
    c4.metric("Regime anomalies", str(anomaly_count))

    st.markdown(
        '<div class="section-heading"><h3>Momentum profile</h3><span>Three-year weekly view</span></div>',
        unsafe_allow_html=True,
    )
    st.plotly_chart(plot_brand_deep_dive(series), use_container_width=True)

    detail_left, detail_right = st.columns([1.2, 1], gap="large")
    with detail_left:
        st.markdown(
            '<div class="section-heading"><h3>Signal history</h3><span>Latest observations</span></div>',
            unsafe_allow_html=True,
        )
        detail = series[
            [
                "week",
                "deep_index",
                "pca_index",
                "baseline_1_index",
                "trend_score",
                "neural_reconstruction_error",
                "neural_anomaly",
            ]
        ].tail(12).iloc[::-1].rename(
            columns={
                "week": "Week",
                "deep_index": "Deep index",
                "pca_index": "PCA",
                "baseline_1_index": "Equal weight",
                "trend_score": "Google Trends",
                "neural_reconstruction_error": "Reconstruction error",
                "neural_anomaly": "Anomaly",
            }
        )
        st.dataframe(detail, use_container_width=True, hide_index=True)

    with detail_right:
        st.markdown(
            '<div class="section-heading"><h3>Latest signal mix</h3><span>Normalized 0–100</span></div>',
            unsafe_allow_html=True,
        )
        signal_names = ["Search", "Social", "Visual"]
        signal_values = [
            float(latest.get("trend_score", 0)),
            float(latest.get("baseline_1_index", 0)),
            float(latest.get("visual_novelty_score", 0)),
        ]
        signal_fig = go.Figure(
            go.Bar(
                x=signal_values,
                y=signal_names,
                orientation="h",
                marker=dict(color=[GOLD, BLUE, ORANGE]),
                text=[f"{value:.1f}" for value in signal_values],
                textposition="outside",
                cliponaxis=False,
            )
        )
        signal_fig.update_layout(
            height=300,
            margin=dict(l=8, r=28, t=8, b=8),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            xaxis=dict(range=[0, 105], visible=False),
            yaxis=dict(autorange="reversed"),
            bargap=.35,
        )
        st.plotly_chart(signal_fig, use_container_width=True)

with tab_benchmark:
    st.markdown(
        '<div class="section-heading"><h3>One-year holdout benchmark</h3>'
        '<span>Level accuracy and average weekly velocity from the 52-week cutoff</span></div>',
        unsafe_allow_html=True,
    )
    if metrics.empty:
        st.info("Run forecast_and_backtest.py to populate benchmark metrics.")
    else:
        aggregate = metrics[metrics["brand_name"] == "__ALL__"].copy()
        best_ndcg = aggregate.sort_values(
            "velocity_ndcg_at_10", ascending=False
        ).iloc[0]
        best_mase = aggregate.sort_values("mase", ascending=True).iloc[0]
        best_rank = aggregate.sort_values("spearman_rho", ascending=False).iloc[0]

        c1, c2, c3 = st.columns(3)
        c1.metric(
            "Top velocity NDCG@10",
            str(best_ndcg["model"]),
            f"{float(best_ndcg['velocity_ndcg_at_10']):.3f}",
        )
        c2.metric("Lowest MASE", str(best_mase["model"]), f"{float(best_mase['mase']):.3f}")
        c3.metric("Strongest ranking", str(best_rank["model"]), f"ρ {float(best_rank['spearman_rho']):.3f}")

        chart_left, table_right = st.columns([1.15, 1], gap="large")
        with chart_left:
            st.plotly_chart(plot_benchmark(metrics), use_container_width=True)
        with table_right:
            benchmark = aggregate[
                ["model", "spearman_rho", "velocity_ndcg_at_10", "mase", "mean_absolute_error", "velocity_spearman", "velocity_mae", "velocity_direction_accuracy", "forecast_status"]
            ].rename(
                columns={
                    "model": "Model",
                    "spearman_rho": "Spearman ρ",
                    "velocity_ndcg_at_10": "Velocity NDCG@10",
                    "mase": "MASE",
                    "mean_absolute_error": "MAE",
                    "velocity_spearman": "Velocity ρ",
                    "velocity_mae": "Velocity MAE",
                    "velocity_direction_accuracy": "Direction accuracy",
                    "forecast_status": "Status",
                }
            )
            st.dataframe(
                benchmark,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Spearman ρ": st.column_config.NumberColumn(format="%.3f"),
                    "Velocity NDCG@10": st.column_config.NumberColumn(format="%.3f"),
                    "MASE": st.column_config.NumberColumn(format="%.3f"),
                    "MAE": st.column_config.NumberColumn(format="%.3f"),
                    "Velocity ρ": st.column_config.NumberColumn(format="%.3f"),
                    "Velocity MAE": st.column_config.NumberColumn(format="%.3f"),
                    "Direction accuracy": st.column_config.NumberColumn(format="%.2f"),
                },
            )

        st.markdown(
            '<div class="section-heading"><h3>Error analysis</h3><span>Per-brand backtest results</span></div>',
            unsafe_allow_html=True,
        )
        per_brand = metrics[metrics["brand_name"] != "__ALL__"].copy()
        selected_model = st.selectbox("Model", sorted(per_brand["model"].unique()))
        selected = (
            per_brand[per_brand["model"] == selected_model]
            .sort_values("mase", ascending=False)
            .head(15)
        )
        st.dataframe(
            selected[
                [
                    "brand_name",
                    "spearman_rho",
                    "mase",
                    "mean_absolute_error",
                    "velocity_spearman",
                    "velocity_mae",
                    "velocity_direction_accuracy",
                ]
            ].rename(
                columns={
                    "brand_name": "Brand",
                    "spearman_rho": "Spearman ρ",
                    "mase": "MASE",
                    "mean_absolute_error": "MAE",
                    "velocity_spearman": "Velocity ρ",
                    "velocity_mae": "Velocity MAE",
                    "velocity_direction_accuracy": "Direction accuracy",
                }
            ),
            use_container_width=True,
            hide_index=True,
            column_config={
                "Spearman ρ": st.column_config.NumberColumn(format="%.3f"),
                "MASE": st.column_config.NumberColumn(format="%.3f"),
                "MAE": st.column_config.NumberColumn(format="%.3f"),
                "Velocity ρ": st.column_config.NumberColumn(format="%.3f"),
                "Velocity MAE": st.column_config.NumberColumn(format="%.3f"),
                "Direction accuracy": st.column_config.NumberColumn(format="%.2f"),
            },
        )

    rolling_path = OUTPUTS / "rolling_origin_summary.csv"
    st.markdown(
        '<div class="section-heading"><h3>Repeated rolling-origin evaluation</h3>'
        '<span>Separate 4-, 8-, and 12-week attention-velocity horizons</span></div>',
        unsafe_allow_html=True,
    )
    if rolling_path.is_file():
        rolling = pd.read_csv(rolling_path)
        st.caption(
            "Each chronological origin is evaluated separately. With four-week "
            "origin spacing, target windows overlap; treat these as diagnostics, "
            "not independent samples or evidence of commercial demand."
        )
        st.dataframe(rolling, use_container_width=True, hide_index=True)
    else:
        st.info(
            "No repeated-origin results are available yet. Run "
            "src/rolling_origin_backtest.py to generate them."
        )

with tab_sources:
    st.markdown(
        '<div class="section-heading"><h3>Signal availability</h3>'
        '<span>Freshness, coverage, and access are shown separately from momentum</span></div>',
        unsafe_allow_html=True,
    )
    latest_12_weeks = index[
        index["week"] > latest_week - pd.Timedelta(weeks=12)
    ].copy()
    if "is_active_week" in latest_12_weeks:
        brand_coverage = (
            pd.to_numeric(latest_12_weeks["is_active_week"], errors="coerce")
            .fillna(0)
            .groupby(latest_12_weeks["brand_name"])
            .mean()
        )
        mean_social_coverage = (
            float(brand_coverage.mean()) if not brand_coverage.empty else 0.0
        )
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
            "Source": "Google Trends",
            "Status": "Available",
            "Coverage / latest": f"{trend_observations}/{trend_total} brand-weeks observed",
            "Collection scope": "Global search interest; not Hong Kong-specific",
        },
        {
            "Source": "Official Instagram",
            "Status": "Available with sparse brands",
            "Coverage / latest": (
                f"{mean_social_coverage:.1%} mean recent activity; "
                f"{active_social_brands}/{len(brand_coverage)} brands active"
            ),
            "Collection scope": "Brand-owned public account posts only",
        },
    ]

    public_panel = ROOT / "data/processed/public_ugc_weekly.csv"
    source_status = ugc_status.get("sources", {})
    if not isinstance(source_status, dict):
        source_status = {}
    for key, label in (
        ("instagram", "Instagram public UGC"),
        ("threads", "Threads public UGC"),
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
            latest_ugc_week = (
                str(panel["week"].max()) if not panel.empty else "—"
            )
        rows.append(
            {
                "Source": label,
                "Status": state.replace("_", " ").title(),
                "Coverage / latest": (
                    f"{count} sampled posts; latest sampled week {latest_ugc_week}"
                ),
                "Collection scope": detail,
            }
        )
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    if not lowest_coverage.empty:
        st.caption(
            "Lowest official-Instagram activity coverage in the latest 12 "
            "feature weeks: "
            + ", ".join(
                f"{brand} {coverage:.1%}"
                for brand, coverage in lowest_coverage.items()
            )
            + ". A quiet official account is not proof of no consumer interest."
        )
    st.warning(
        "Public Instagram/Threads UGC is sampled platform content, not a census. "
        "It is not included in the score or forecast unless access is approved "
        "and held-out tests show incremental predictive value. Public attention "
        "does not establish sales, purchase intent, or causation."
    )
    for key, label in (
        ("instagram", "Instagram hashtag search"),
        ("threads", "Threads keyword search"),
    ):
        result = source_status.get(key, {})
        if not isinstance(result, dict):
            continue
        if result.get("status") == "blocked":
            st.error(f"{label} is blocked: {result.get('reason', 'access unavailable')}")
        elif result.get("status") == "collected":
            st.success(
                f"{label} collected {result.get('sampled_rows', 0)} "
                "aggregate row(s) from "
                f"{result.get('query_count', 0)} pilot query(s). "
                "This sample is excluded from scores and forecasts."
            )
        elif result.get("status") == "error":
            st.warning(f"{label} failed: {result.get('reason', 'source unavailable')}")
