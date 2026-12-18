#!/usr/bin/env python3
"""Evaluate attention-velocity forecasts over repeated chronological origins."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

if __package__:
    from .forecast_and_backtest import (
        DEFAULT_INDEX,
        evaluate,
        forecast_chronos,
        forecast_persistence,
        load_index,
    )
else:
    from forecast_and_backtest import (
        DEFAULT_INDEX,
        evaluate,
        forecast_chronos,
        forecast_persistence,
        load_index,
    )

OUTPUT_DIR = Path("outputs")
HORIZONS = (4, 8, 12)


def forecast_seasonal_naive(
    frame: pd.DataFrame, cutoff: pd.Timestamp, horizon: int
) -> pd.DataFrame:
    future_weeks = pd.date_range(
        cutoff + pd.Timedelta(weeks=1), periods=horizon, freq="7D"
    )
    rows = []
    for brand, group in frame.groupby("brand_name", sort=True):
        history = group[group["week"] <= cutoff].sort_values("week")
        values = history["trend_interest"].to_numpy(dtype=float)
        if len(values) >= 52:
            seasonal_values = np.resize(values[-52:], horizon)
        else:
            seasonal_values = np.repeat(values[-1], horizon)
        rows.extend(
            {
                "brand_name": brand,
                "week": week,
                "prediction": max(0.0, float(value)),
            }
            for week, value in zip(future_weeks, seasonal_values)
        )
    return pd.DataFrame(rows)


def forecast_drift(
    frame: pd.DataFrame, cutoff: pd.Timestamp, horizon: int, lookback: int = 13
) -> pd.DataFrame:
    future_weeks = pd.date_range(
        cutoff + pd.Timedelta(weeks=1), periods=horizon, freq="7D"
    )
    rows = []
    for brand, group in frame.groupby("brand_name", sort=True):
        values = (
            group[group["week"] <= cutoff]
            .sort_values("week")["trend_interest"]
            .to_numpy(dtype=float)
        )
        recent = values[-lookback:]
        slope = float(np.diff(recent).mean()) if len(recent) > 1 else 0.0
        predictions = np.maximum(0.0, values[-1] + slope * np.arange(1, horizon + 1))
        rows.extend(
            {
                "brand_name": brand,
                "week": week,
                "prediction": float(value),
            }
            for week, value in zip(future_weeks, predictions)
        )
    return pd.DataFrame(rows)


def rolling_cutoffs(
    weeks: pd.DatetimeIndex,
    *,
    horizon: int = 12,
    origins: int = 8,
    stride: int = 4,
    min_train_weeks: int = 104,
) -> list[pd.Timestamp]:
    if horizon <= 0 or origins < 2 or stride <= 0:
        raise ValueError("Horizon/stride must be positive and at least two origins are required.")
    last_index = len(weeks) - horizon - 1
    first_index = max(
        min_train_weeks - 1,
        last_index - (origins - 1) * stride,
    )
    indices = list(range(first_index, last_index + 1, stride))
    if len(indices) < 2:
        raise ValueError(
            "Not enough weekly history for repeated rolling-origin evaluation "
            f"(need at least {min_train_weeks + horizon} weeks)."
        )
    return [pd.Timestamp(weeks[index]) for index in indices]


def _load_chronos_pipeline() -> Any:
    from chronos import BaseChronosPipeline
    import torch

    return BaseChronosPipeline.from_pretrained(
        "amazon/chronos-2",
        device_map="cuda" if torch.cuda.is_available() else "cpu",
    )


def evaluate_rolling_origins(
    frame: pd.DataFrame,
    *,
    origins: int = 8,
    stride: int = 4,
    min_train_weeks: int = 104,
    include_chronos: bool = True,
    chronos_pipeline: Any | None = None,
) -> pd.DataFrame:
    weeks = pd.DatetimeIndex(sorted(frame["week"].unique()))
    cutoffs = rolling_cutoffs(
        weeks,
        horizon=max(HORIZONS),
        origins=origins,
        stride=stride,
        min_train_weeks=min_train_weeks,
    )
    if include_chronos and chronos_pipeline is None:
        chronos_pipeline = _load_chronos_pipeline()

    results = []
    for origin_number, cutoff in enumerate(cutoffs, start=1):
        training = frame[frame["week"] <= cutoff]
        actual = frame[
            (frame["week"] > cutoff)
            & (frame["week"] <= cutoff + pd.Timedelta(weeks=max(HORIZONS)))
        ]
        predictions = {
            "Persistence": forecast_persistence(frame, cutoff, max(HORIZONS)),
            "Seasonal_Naive": forecast_seasonal_naive(
                frame, cutoff, max(HORIZONS)
            ),
            "Drift_13w": forecast_drift(frame, cutoff, max(HORIZONS)),
        }
        statuses = {model: "native" for model in predictions}
        if include_chronos:
            chronos_prediction, chronos_status = forecast_chronos(
                frame,
                cutoff,
                max(HORIZONS),
                require=True,
                pipeline=chronos_pipeline,
            )
            predictions["Chronos2_Multimodal"] = chronos_prediction
            statuses["Chronos2_Multimodal"] = chronos_status

        for horizon in HORIZONS:
            horizon_end = cutoff + pd.Timedelta(weeks=horizon)
            horizon_actual = actual[actual["week"] <= horizon_end]
            for model, prediction in predictions.items():
                horizon_prediction = prediction[prediction["week"] <= horizon_end]
                metric = evaluate(
                    model,
                    horizon_prediction,
                    horizon_actual,
                    training,
                    statuses[model],
                )
                metric["origin"] = origin_number
                metric["cutoff"] = cutoff
                metric["horizon_weeks"] = horizon
                metric["target_end"] = horizon_end
                results.append(metric)
    if not results:
        raise RuntimeError("Rolling-origin evaluation produced no metrics.")
    return pd.concat(results, ignore_index=True)


def summarize_metrics(metrics: pd.DataFrame) -> pd.DataFrame:
    aggregate = metrics[metrics["brand_name"] == "__ALL__"]
    summary = (
        aggregate.groupby(["model", "horizon_weeks"], as_index=False)
        .agg(
            origins=("origin", "nunique"),
            velocity_mae=("velocity_mae", "mean"),
            velocity_spearman=("velocity_spearman", "mean"),
            velocity_direction_accuracy=("velocity_direction_accuracy", "mean"),
            velocity_ndcg_at_10=("velocity_ndcg_at_10", "mean"),
            mase=("mase", "mean"),
            mean_absolute_error=("mean_absolute_error", "mean"),
            ndcg_at_10=("ndcg_at_10", "mean"),
        )
        .sort_values(["horizon_weeks", "velocity_mae"])
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--origins", type=int, default=8)
    parser.add_argument("--stride-weeks", type=int, default=4)
    parser.add_argument("--min-train-weeks", type=int, default=104)
    parser.add_argument("--skip-chronos", action="store_true")
    args = parser.parse_args()

    frame = load_index(args.index)
    metrics = evaluate_rolling_origins(
        frame,
        origins=args.origins,
        stride=args.stride_weeks,
        min_train_weeks=args.min_train_weeks,
        include_chronos=not args.skip_chronos,
    )
    args.output_dir.mkdir(parents=True, exist_ok=True)
    metrics_path = args.output_dir / "rolling_origin_metrics.csv"
    summary_path = args.output_dir / "rolling_origin_summary.csv"
    metrics.to_csv(metrics_path, index=False)
    summary = summarize_metrics(metrics)
    summary.to_csv(summary_path, index=False)
    print(summary.to_string(index=False))
    print(f"\nSaved {len(metrics)} brand/origin metrics to {metrics_path}")
    print(f"Saved horizon/model summary to {summary_path}")


if __name__ == "__main__":
    main()
