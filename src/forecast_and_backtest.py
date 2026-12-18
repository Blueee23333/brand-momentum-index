#!/usr/bin/env python3
"""Benchmark leakage-safe trend forecasts and create a 12-week watchlist."""

from __future__ import annotations

import argparse
import logging
import random
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from tqdm import tqdm

LOG = logging.getLogger("forecast_and_backtest")
DEFAULT_INDEX = Path("outputs/momentum_index_backtest.parquet")
DEFAULT_FULL_INDEX = Path("outputs/momentum_index_full.parquet")
OUTPUT_DIR = Path("outputs")
COVARIATES = ("deep_index", "nlp_hype_score", "visual_novelty_score")


def _brands(frame: pd.DataFrame) -> List[str]:
    return sorted(frame["brand_name"].astype(str).unique().tolist())


def load_index(path: Path) -> pd.DataFrame:
    if not path.is_file():
        raise FileNotFoundError(f"Missing {path}; run build_momentum_index.py first.")
    frame = pd.read_parquet(path)
    required = {
        "week",
        "brand_name",
        "trend_interest",
        "is_active_week",
        *COVARIATES,
    }
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"{path} is missing columns: {sorted(missing)}")
    frame["week"] = pd.to_datetime(frame["week"], errors="raise").dt.normalize()
    frame["brand_name"] = frame["brand_name"].astype(str)
    for column in [
        "trend_interest",
        *(column for column in COVARIATES if column != "deep_index"),
    ]:
        frame[column] = pd.to_numeric(frame[column], errors="coerce").fillna(0.0)
    if "deep_index" in frame:
        frame["deep_index"] = pd.to_numeric(frame["deep_index"], errors="coerce")
    frame["is_active_week"] = pd.to_numeric(
        frame["is_active_week"], errors="coerce"
    ).fillna(0.0)
    return frame.sort_values(["brand_name", "week"]).reset_index(drop=True)


def forecast_persistence(
    frame: pd.DataFrame, cutoff: pd.Timestamp, horizon: int
) -> pd.DataFrame:
    rows = []
    future_weeks = pd.date_range(
        cutoff + pd.Timedelta(weeks=1), periods=horizon, freq="7D"
    )
    for brand, group in frame.groupby("brand_name", sort=True):
        history = group[group["week"] <= cutoff]
        value = float(history["trend_interest"].iloc[-1])
        rows.extend({"brand_name": brand, "week": week, "prediction": value} for week in future_weeks)
    return pd.DataFrame(rows)


def forecast_sarimax(
    frame: pd.DataFrame, cutoff: pd.Timestamp, horizon: int
) -> pd.DataFrame:
    from statsmodels.tsa.statespace.sarimax import SARIMAX

    future_weeks = pd.date_range(
        cutoff + pd.Timedelta(weeks=1), periods=horizon, freq="7D"
    )
    rows = []
    for brand, group in tqdm(
        frame.groupby("brand_name", sort=True), desc="SARIMAX", leave=False
    ):
        history = group[group["week"] <= cutoff]["trend_interest"].to_numpy(dtype=float)
        try:
            order = (1, 0, 0) if len(history) < 16 else (1, 1, 1)
            model = SARIMAX(
                history, order=order, seasonal_order=(0, 0, 0, 0),
                trend="c", enforce_stationarity=False, enforce_invertibility=False,
            ).fit(disp=False)
            prediction = np.asarray(model.forecast(horizon), dtype=float)
        except Exception as exc:
            LOG.warning("SARIMAX failed for %s; using persistence: %s", brand, exc)
            prediction = np.repeat(history[-1] if len(history) else 0.0, horizon)
        rows.extend(
            {"brand_name": brand, "week": week, "prediction": max(0.0, float(value))}
            for week, value in zip(future_weeks, prediction)
        )
    return pd.DataFrame(rows)


class PooledLSTM:
    def __init__(self, input_size: int = 4, hidden_size: int = 24, seed: int = 42):
        import torch
        from torch import nn

        torch.manual_seed(seed)
        self.torch = torch

        class Network(nn.Module):
            def __init__(self) -> None:
                super().__init__()
                self.rnn = nn.LSTM(input_size, hidden_size, batch_first=True)
                self.head = nn.Sequential(nn.Linear(hidden_size, 16), nn.ReLU(), nn.Linear(16, 1))

            def forward(self, values: "torch.Tensor") -> "torch.Tensor":
                output, _ = self.rnn(values)
                return self.head(output[:, -1]).squeeze(-1)

        self.network = Network()

    def fit(self, samples: np.ndarray, targets: np.ndarray, epochs: int = 80) -> None:
        import torch
        from torch.utils.data import DataLoader, TensorDataset

        device = (
            "cuda"
            if torch.cuda.is_available()
            else "mps"
            if getattr(torch.backends, "mps", None)
            and torch.backends.mps.is_available()
            else "cpu"
        )
        self.network.to(device)
        dataset = TensorDataset(
            torch.tensor(samples, dtype=torch.float32),
            torch.tensor(targets, dtype=torch.float32),
        )
        loader = DataLoader(dataset, batch_size=min(128, max(1, len(dataset))), shuffle=True)
        optimizer = torch.optim.AdamW(self.network.parameters(), lr=2e-3)
        loss_fn = torch.nn.SmoothL1Loss()
        self.network.train()
        for _ in tqdm(range(epochs), desc="Pooled_LSTM", leave=False):
            for batch, target in loader:
                batch, target = batch.to(device), target.to(device)
                loss = loss_fn(self.network(batch), target)
                optimizer.zero_grad(set_to_none=True)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(self.network.parameters(), 1.0)
                optimizer.step()

    def predict(self, sample: np.ndarray) -> float:
        import torch

        self.network.eval()
        with torch.inference_mode():
            return float(
                self.network(
                    torch.tensor(sample[None], dtype=torch.float32, device=next(self.network.parameters()).device)
                ).cpu().item()
            )


def _scaled_covariates(group: pd.DataFrame, train_mask: pd.Series) -> np.ndarray:
    result = group.loc[:, COVARIATES].to_numpy(dtype=float)
    training = result[train_mask.to_numpy()]
    mean = training.mean(axis=0) if len(training) else np.zeros(result.shape[1])
    scale = training.std(axis=0) if len(training) else np.ones(result.shape[1])
    scale[scale < 1e-8] = 1.0
    return np.nan_to_num((result - mean) / scale).clip(-6.0, 6.0)


def forecast_lstm(
    frame: pd.DataFrame, cutoff: pd.Timestamp, horizon: int, epochs: int, seed: int
) -> pd.DataFrame:
    random.seed(seed)
    np.random.seed(seed)
    lookback = 8
    samples, targets = [], []
    histories: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
    for brand, group in frame.groupby("brand_name", sort=True):
        group = group.sort_values("week")
        train = group[group["week"] <= cutoff].reset_index(drop=True)
        target = train["trend_interest"].to_numpy(dtype=float)
        covariates = _scaled_covariates(group, group["week"] <= cutoff)[: len(train)]
        if len(train) >= lookback + 1:
            low, high = float(target.min()), float(target.max())
            scale = high - low if high > low else 1.0
            scaled_target = (target - low) / scale
            activity = pd.to_numeric(
                train["is_active_week"], errors="coerce"
            ).fillna(0.0).to_numpy(dtype=float)
            series = np.column_stack([scaled_target, covariates, activity])
            for end in range(lookback, len(series)):
                samples.append(series[end - lookback : end])
                targets.append(scaled_target[end])
            histories[brand] = (series, np.array([low, scale]))
    if not samples:
        return forecast_persistence(frame, cutoff, horizon)
    model = PooledLSTM(input_size=2 + len(COVARIATES), seed=seed)
    model.fit(np.asarray(samples), np.asarray(targets), epochs=max(1, epochs))
    future_weeks = pd.date_range(
        cutoff + pd.Timedelta(weeks=1), periods=horizon, freq="7D"
    )
    rows = []
    for brand, (series, scaling) in histories.items():
        rolling = series[-lookback:].copy()
        low, scale = scaling
        last_covariates = rolling[-1, 1:-1].copy()
        for week in future_weeks:
            value = np.clip(model.predict(rolling), -0.5, 1.5)
            rows.append(
                {"brand_name": brand, "week": week, "prediction": max(0.0, low + value * scale)}
            )
            rolling = np.vstack([rolling[1:], [value, *last_covariates, 0.0]])
    return pd.DataFrame(rows)


def forecast_chronos(
    frame: pd.DataFrame,
    cutoff: pd.Timestamp,
    horizon: int,
    *,
    require: bool = False,
    pipeline: Any | None = None,
) -> Tuple[pd.DataFrame, str]:
    """Run the official Chronos-2 pandas API, with an explicit optional fallback."""
    try:
        from chronos import BaseChronosPipeline
    except ImportError as exc:
        if require:
            raise RuntimeError(
                "Chronos-2 is unavailable. Install chronos-forecasting>=2.0."
            ) from exc
        return forecast_persistence(frame, cutoff, horizon), "fallback:chronos-unavailable"

    train = frame[frame["week"] <= cutoff].copy()
    train["item_id"] = train["brand_name"]
    train["timestamp"] = train["week"]
    context = train[
        ["item_id", "timestamp", "trend_interest", *COVARIATES, "is_active_week"]
    ].rename(
        columns={"trend_interest": "target"}
    )
    context[[*COVARIATES, "is_active_week"]] = context[
        [*COVARIATES, "is_active_week"]
    ].fillna(0.0)
    future_weeks = pd.date_range(
        cutoff + pd.Timedelta(weeks=1), periods=horizon, freq="7D"
    )
    future_rows = []
    for brand, group in train.groupby("brand_name", sort=True):
        last = group.iloc[-1]
        for week in future_weeks:
            future_rows.append(
                {
                    "item_id": brand,
                    "timestamp": week,
                    **{
                        c: float(last[c]) if pd.notna(last[c]) else 0.0
                        for c in COVARIATES
                    },
                    "is_active_week": 0.0,
                }
            )
    future = pd.DataFrame(future_rows)
    try:
        if pipeline is None:
            pipeline = BaseChronosPipeline.from_pretrained(
                "amazon/chronos-2",
                device_map="cuda"
                if __import__("torch").cuda.is_available()
                else "cpu",
            )
        prediction = pipeline.predict_df(
            context,
            future_df=future,
            prediction_length=horizon,
            quantile_levels=[0.5],
            id_column="item_id",
            timestamp_column="timestamp",
            target="target",
        )
        value_column = "0.5" if "0.5" in prediction.columns else "predictions"
        output = prediction[["item_id", "timestamp", value_column]].rename(
            columns={"item_id": "brand_name", "timestamp": "week", value_column: "prediction"}
        )
        output["prediction"] = pd.to_numeric(output["prediction"], errors="coerce").fillna(0.0).clip(lower=0.0)
        return output, "chronos-2"
    except Exception as exc:
        if require:
            raise RuntimeError("Chronos-2 inference failed.") from exc
        LOG.warning("Chronos-2 inference failed; using persistence fallback: %s", exc)
        return forecast_persistence(frame, cutoff, horizon), "fallback:chronos-error"


def _ndcg(actual: np.ndarray, predicted: np.ndarray, k: int = 10) -> float:
    if len(actual) == 0:
        return np.nan
    order = np.argsort(predicted)[::-1][:k]
    ideal = np.argsort(actual)[::-1][:k]
    discounts = 1.0 / np.log2(np.arange(2, min(k, len(actual)) + 2))
    relevance = np.maximum(actual, 0.0)
    dcg = np.sum(relevance[order] * discounts[: len(order)])
    ideal_dcg = np.sum(relevance[ideal] * discounts[: len(ideal)])
    return float(dcg / ideal_dcg) if ideal_dcg > 0 else np.nan


def _safe_spearman(actual: Iterable[float], predicted: Iterable[float]) -> float:
    actual_array = np.asarray(list(actual), dtype=float)
    predicted_array = np.asarray(list(predicted), dtype=float)
    if len(actual_array) < 2 or np.std(actual_array) < 1e-12 or np.std(predicted_array) < 1e-12:
        # A constant ranking has no defined correlation; score it as neutral
        # rather than emitting a missing metric into the deliverable CSV.
        return 0.0
    value = spearmanr(actual_array, predicted_array).statistic
    return float(value) if np.isfinite(value) else 0.0


def evaluate(
    model_name: str,
    predictions: pd.DataFrame,
    actual: pd.DataFrame,
    training: pd.DataFrame,
    status: str,
) -> pd.DataFrame:
    joined = actual.merge(predictions, on=["brand_name", "week"], how="inner")
    joined["actual_velocity"] = np.nan
    joined["predicted_velocity"] = np.nan
    rows = []
    denominator = (
        training.sort_values(["brand_name", "week"])
        .groupby("brand_name")["trend_interest"]
        .apply(
            lambda values: (
                float(np.abs(np.diff(values)).mean())
                if len(values) > 1 and float(np.abs(np.diff(values)).mean()) > 1e-8
                else np.nan
            )
        )
    )
    training_last = (
        training.sort_values(["brand_name", "week"])
        .groupby("brand_name")
        .tail(1)
        .set_index("brand_name")["trend_interest"]
    )
    training_cutoff = (
        training.groupby("brand_name")["week"].max()
    )
    for brand, group in joined.groupby("brand_name", sort=True):
        group = group.sort_values("week")
        observed = group["trend_interest"].to_numpy(dtype=float)
        predicted = group["prediction"].to_numpy(dtype=float)
        rho = _safe_spearman(observed, predicted)
        scale = float(denominator.get(brand, np.nan))
        baseline = float(training_last.get(brand, 0.0))
        origin = training_cutoff.get(brand)
        if origin is None:
            lead_weeks = np.ones(len(group), dtype=float)
        else:
            lead_weeks = np.maximum(
                (pd.to_datetime(group["week"]) - origin).dt.days.to_numpy(dtype=float)
                / 7.0,
                1.0,
            )
        actual_velocity = (observed - baseline) / lead_weeks
        predicted_velocity = (predicted - baseline) / lead_weeks
        joined.loc[group.index, "actual_velocity"] = actual_velocity
        joined.loc[group.index, "predicted_velocity"] = predicted_velocity
        moved = np.abs(actual_velocity) > 1e-12
        direction_accuracy = (
            float(
                np.mean(
                    np.sign(actual_velocity[moved])
                    == np.sign(predicted_velocity[moved])
                )
            )
            if moved.any()
            else np.nan
        )
        rows.append(
            {
                "model": model_name,
                "brand_name": brand,
                "spearman_rho": float(rho) if np.isfinite(rho) else np.nan,
                "ndcg_at_10": np.nan,
                "velocity_ndcg_at_10": np.nan,
                "mase": (
                    float(np.mean(np.abs(observed - predicted)) / scale)
                    if np.isfinite(scale)
                    else np.nan
                ),
                "mean_absolute_error": float(np.mean(np.abs(observed - predicted))),
                "velocity_spearman": _safe_spearman(
                    actual_velocity, predicted_velocity
                ),
                "velocity_mae": float(
                    np.mean(np.abs(actual_velocity - predicted_velocity))
                ),
                "velocity_direction_accuracy": direction_accuracy,
                "forecast_status": status,
            }
        )
    brand_metrics = pd.DataFrame(rows)
    weekly_level_ndcg = [
        _ndcg(group["trend_interest"].to_numpy(), group["prediction"].to_numpy())
        for _, group in joined.groupby("week")
    ]
    weekly_velocity_ndcg = [
        _ndcg(group["actual_velocity"].to_numpy(), group["predicted_velocity"].to_numpy())
        for _, group in joined.groupby("week")
    ]
    aggregate = pd.DataFrame(
        [{
            "model": model_name,
            "brand_name": "__ALL__",
            "spearman_rho": float(
                np.nanmean([
                    _safe_spearman(group["trend_interest"], group["prediction"])
                    for _, group in joined.groupby("week")
                ])
            ),
            "ndcg_at_10": (
                float(np.nanmean(weekly_level_ndcg))
                if np.isfinite(weekly_level_ndcg).any()
                else np.nan
            ),
            "velocity_ndcg_at_10": (
                float(np.nanmean(weekly_velocity_ndcg))
                if np.isfinite(weekly_velocity_ndcg).any()
                else np.nan
            ),
            "mase": float(brand_metrics["mase"].mean()),
            "mean_absolute_error": float(np.mean(np.abs(joined["trend_interest"] - joined["prediction"]))),
            "velocity_spearman": float(brand_metrics["velocity_spearman"].mean()),
            "velocity_mae": float(brand_metrics["velocity_mae"].mean()),
            "velocity_direction_accuracy": float(
                brand_metrics["velocity_direction_accuracy"].mean()
            ),
            "forecast_status": status,
        }]
    )
    return pd.concat([pd.DataFrame(rows), aggregate], ignore_index=True)


def build_watchlist(
    full: pd.DataFrame,
    forecast: pd.DataFrame,
    horizon: int,
    forecast_status: str = "unknown",
) -> pd.DataFrame:
    latest = full.sort_values("week").groupby("brand_name").tail(1).set_index("brand_name")
    forecast = forecast.sort_values(["brand_name", "week"])
    rows = []
    for brand, group in forecast.groupby("brand_name", sort=True):
        values = group["prediction"].to_numpy(dtype=float)
        recent = float(latest.loc[brand, "trend_interest"])
        search_change_4w = float(latest.loc[brand].get("trend_change_4w", np.nan))
        search_direction_4w = (
            "Up" if search_change_4w > 0 else "Down" if search_change_4w < 0 else "Flat"
        )
        trend_growth = float(values[-1] - recent) if len(values) else 0.0
        forecast_velocity = trend_growth / max(len(values), 1)
        recent_history = full[
            (full["brand_name"] == brand)
            & (full["week"] > latest.loc[brand, "week"] - pd.Timedelta(weeks=12))
        ]
        social_coverage = (
            float(pd.to_numeric(recent_history["is_active_week"], errors="coerce").fillna(0).mean())
            if "is_active_week" in recent_history and not recent_history.empty
            else 0.0
        )
        if forecast_status.startswith("fallback:") or social_coverage < 0.25:
            alert = "Insufficient evidence"
        elif trend_growth > 0:
            alert = "Green Alert"
        elif trend_growth < 0:
            alert = "Red Alert"
        else:
            alert = "Neutral"
        rows.append(
            {
                "brand_name": brand,
                "latest_trend_interest": recent,
                "search_change_4w": search_change_4w,
                "search_direction_4w": search_direction_4w,
                "forecast_12w": (
                    np.nan
                    if forecast_status.startswith("fallback:")
                    else float(values[-1]) if len(values) else recent
                ),
                "forecast_change_12w": (
                    np.nan if forecast_status.startswith("fallback:") else trend_growth
                ),
                "forecast_velocity_12w": (
                    np.nan
                    if forecast_status.startswith("fallback:")
                    else forecast_velocity
                ),
                "deep_index": float(latest.loc[brand, "deep_index"]),
                "social_coverage_12w": social_coverage,
                "forecast_status": forecast_status,
                "alert": alert,
                "top_driving_signal": latest.loc[brand].get(
                    "top_driving_signal", "Insufficient signal history"
                ),
                "top_driving_signal_change_z": latest.loc[brand].get(
                    "top_driving_signal_change_z", np.nan
                ),
            }
        )
    return pd.DataFrame(rows).sort_values(["alert", "deep_index"], ascending=[True, False])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    parser.add_argument("--full-index", type=Path, default=DEFAULT_FULL_INDEX)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--epochs", type=int, default=60)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--require-chronos", action="store_true")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    backtest = load_index(args.index)
    weeks = pd.DatetimeIndex(sorted(backtest["week"].unique()))
    cutoff = weeks[-1] - pd.Timedelta(weeks=52)
    training = backtest[backtest["week"] <= cutoff]
    actual = backtest[backtest["week"] > cutoff]
    horizon = len(actual["week"].unique())
    forecasts = {
        "Persistence": (forecast_persistence(backtest, cutoff, horizon), "native"),
        "SARIMAX": (forecast_sarimax(backtest, cutoff, horizon), "native"),
        "Pooled_LSTM": (forecast_lstm(backtest, cutoff, horizon, args.epochs, args.seed), "native"),
    }
    chronos_prediction, chronos_status = forecast_chronos(
        backtest, cutoff, horizon, require=args.require_chronos
    )
    forecasts["Chronos2_Multimodal"] = (chronos_prediction, chronos_status)
    metrics = pd.concat(
        [evaluate(name, prediction, actual, training, status) for name, (prediction, status) in forecasts.items()],
        ignore_index=True,
    )
    metrics.to_csv(args.output_dir / "backtest_metrics.csv", index=False)
    full = load_index(args.full_index) if args.full_index.is_file() else backtest
    full_cutoff = full["week"].max()
    future, full_status = forecast_chronos(
        full, full_cutoff, 12, require=args.require_chronos
    )
    future["forecast_status"] = full_status
    future.to_parquet(args.output_dir / "forecast_12w.parquet", index=False)
    watchlist = build_watchlist(full, future, 12, full_status)
    watchlist.to_csv(args.output_dir / "brand_watchlist.csv", index=False)
    print(metrics[metrics["brand_name"] == "__ALL__"].to_string(index=False))
    print("\nTop watchlist entries:")
    print(watchlist.head(10).to_string(index=False))
    print(f"\nChronos status: backtest={chronos_status}, full={full_status}")


if __name__ == "__main__":
    main()
