#!/usr/bin/env python3
"""Build leakage-safe baseline and nonlinear multimodal momentum indices.

The script fits every learned transform on the requested training window only.
``backtest`` therefore produces historical scores without using the final
52-week holdout; ``full`` is the descriptive, all-history watchlist run.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Iterable, Optional

import numpy as np
import pandas as pd
from sklearn.decomposition import PCA
from sklearn.preprocessing import StandardScaler
from tqdm import tqdm

TRENDS_PATH = Path("data/processed/google_trends_3yr_anchored.csv")
FEATURES_PATH = Path("data/processed/weekly_multimodal_features.parquet")
OUTPUT_DIR = Path("outputs")
MODEL_FEATURES = (
    "engagement_rate",
    "engagement_velocity",
    "nlp_hype_score",
    "nlp_semantic_drift",
    "visual_novelty_score",
)
BASELINE_FEATURES = (
    "engagement_velocity",
    "engagement_rate",
    "nlp_hype_score",
    "visual_novelty_score",
)
ATTRIBUTION_SIGNALS = (
    ("Search interest", "trend_interest", False),
    ("Engagement velocity", "engagement_velocity", True),
    ("Engagement rate", "engagement_rate", True),
    ("Content hype", "nlp_hype_score", True),
    ("Content shift", "nlp_semantic_drift", True),
    ("Visual novelty", "visual_novelty_score", True),
)


def normalize_brand_name(value: object) -> str:
    import re

    return re.sub(
        r"\s+",
        " ",
        re.sub(r"\s+NEW$", "", str(value).strip(), flags=re.IGNORECASE),
    ).upper()


def minmax(values: np.ndarray, fit_values: np.ndarray) -> np.ndarray:
    low = float(np.nanmin(fit_values))
    high = float(np.nanmax(fit_values))
    if not np.isfinite(low) or not np.isfinite(high) or high - low < 1e-12:
        return np.full(len(values), 50.0)
    return np.clip((values - low) / (high - low) * 100.0, 0.0, 100.0)


def add_observed_signal_attribution(frame: pd.DataFrame) -> pd.DataFrame:
    """Label the largest standardized observed signal shift, not a causal driver."""
    frame = frame.copy()
    frame["top_driving_signal"] = "Insufficient signal history"
    frame["top_driving_signal_change_z"] = np.nan
    required = {"week", "brand_name", "trend_interest", "is_active_week"}
    if not required.issubset(frame.columns):
        return frame

    window = 4
    baseline_weeks = 52
    minimum_history = 12
    minimum_social_window = 2
    for _, positions in frame.groupby("brand_name", sort=False).groups.items():
        group = frame.loc[list(positions)].sort_values("week")
        active = pd.to_numeric(group["is_active_week"], errors="coerce").fillna(0).eq(1)
        for position in range(2 * window + minimum_history - 1, len(group)):
            recent = group.iloc[position - window + 1 : position + 1]
            previous = group.iloc[position - 2 * window + 1 : position - window + 1]
            baseline = group.iloc[
                max(0, position - 2 * window - baseline_weeks) : position - 2 * window + 1
            ]
            candidates: list[tuple[str, float]] = []
            has_eligible_signal = False

            for label, column, social in ATTRIBUTION_SIGNALS:
                if column not in group:
                    continue
                recent_values = pd.to_numeric(recent[column], errors="coerce")
                previous_values = pd.to_numeric(previous[column], errors="coerce")
                baseline_values = pd.to_numeric(baseline[column], errors="coerce")
                if social:
                    recent_values = recent_values[
                        active.loc[recent.index]
                    ]
                    previous_values = previous_values[
                        active.loc[previous.index]
                    ]
                    baseline_values = baseline_values[
                        active.loc[baseline.index]
                    ]
                    if (
                        len(recent_values.dropna()) < minimum_social_window
                        or len(previous_values.dropna()) < minimum_social_window
                    ):
                        continue

                recent_values = recent_values.dropna()
                previous_values = previous_values.dropna()
                baseline_values = baseline_values.dropna().tail(minimum_history + baseline_weeks)
                if (
                    len(recent_values) == 0
                    or len(previous_values) == 0
                    or len(baseline_values) < minimum_history
                ):
                    continue
                scale = float(baseline_values.std(ddof=1))
                if not np.isfinite(scale) or scale <= 1e-12:
                    continue
                has_eligible_signal = True
                standardized_change = float(
                    (recent_values.mean() - previous_values.mean()) / scale
                )
                if abs(standardized_change) >= 0.25:
                    candidates.append((label, standardized_change))

            row_label = group.index[position]
            if candidates:
                label, change = max(candidates, key=lambda candidate: abs(candidate[1]))
                direction = "rising" if change > 0 else "falling"
                frame.at[row_label, "top_driving_signal"] = f"{label} ({direction})"
                frame.at[row_label, "top_driving_signal_change_z"] = change
            elif has_eligible_signal:
                frame.at[row_label, "top_driving_signal"] = "No material signal shift"

    return frame


def load_aligned_data(
    trends_path: Path, features_path: Path
) -> tuple[pd.DataFrame, pd.DatetimeIndex, list[str]]:
    trends = pd.read_csv(trends_path)
    if "week" not in trends:
        raise ValueError(f"{trends_path} must contain a 'week' column.")
    trends["week"] = pd.to_datetime(trends["week"], errors="raise").dt.normalize()
    original_brands = [c for c in trends.columns if c != "week"]
    brands = [normalize_brand_name(c) for c in original_brands]
    if len(brands) != 30 or len(set(brands)) != 30:
        raise ValueError("The anchored Trends dataset must contain 30 unique brands.")
    trends = trends.rename(
        columns={old: normalize_brand_name(old) for old in original_brands}
    )
    long = trends.melt(
        id_vars="week", var_name="brand_name", value_name="trend_interest"
    )
    long["trend_interest"] = pd.to_numeric(
        long["trend_interest"], errors="coerce"
    ).fillna(0.0)

    if not features_path.is_file():
        raise FileNotFoundError(
            f"Missing {features_path}. Run src/extract_multimodal_features.py first."
        )
    features = pd.read_parquet(features_path)
    if isinstance(features.index, pd.MultiIndex):
        features = features.reset_index()
    required = {"week", "brand_name", *MODEL_FEATURES, "is_active_week"}
    missing = required - set(features.columns)
    if missing:
        raise ValueError(f"{features_path} is missing columns: {sorted(missing)}")
    features["week"] = pd.to_datetime(features["week"], errors="raise").dt.normalize()
    features["brand_name"] = features["brand_name"].map(normalize_brand_name)
    if features.duplicated(["week", "brand_name"]).any():
        raise ValueError("Features contain duplicate (week, brand_name) rows.")
    for column in MODEL_FEATURES[1:] + ("is_active_week",):
        features[column] = pd.to_numeric(features[column], errors="coerce").fillna(0.0)

    merged = long.merge(
        features, on=["week", "brand_name"], how="left", validate="one_to_one"
    )
    if merged["is_active_week"].isna().any():
        raise ValueError("Features do not align with every Trends week/brand pair.")
    weeks = pd.DatetimeIndex(sorted(trends["week"].unique()), name="week")
    if len(weeks) != 160 or weeks.has_duplicates or not weeks.is_monotonic_increasing:
        raise ValueError("Anchored Trends data must contain 160 sorted weeks.")
    merged = merged.sort_values(["brand_name", "week"]).reset_index(drop=True)
    merged["trend_change_4w"] = merged.groupby("brand_name")[
        "trend_interest"
    ].diff(4).fillna(0.0)
    merged["trend_velocity_2w"] = merged.groupby("brand_name")[
        "trend_interest"
    ].shift(-2) - merged["trend_interest"]
    merged["trend_velocity_2w"] = merged["trend_velocity_2w"].fillna(0.0)
    return merged, weeks, brands


def fit_zscores(
    frame: pd.DataFrame, fit_mask: pd.Series, columns: Iterable[str]
) -> np.ndarray:
    result = np.zeros((len(frame), len(tuple(columns))), dtype=float)
    columns = tuple(columns)
    for position, column in enumerate(columns):
        training = frame.loc[fit_mask, column].to_numpy(dtype=float)
        mean = float(np.mean(training)) if len(training) else 0.0
        std = float(np.std(training)) if len(training) else 0.0
        result[:, position] = (
            (frame[column].to_numpy(dtype=float) - mean) / std if std > 1e-12
            else 0.0
        )
    return np.nan_to_num(result, nan=0.0, posinf=0.0, neginf=0.0).clip(-6.0, 6.0)


def cusum_flags(values: np.ndarray, fit_values: np.ndarray) -> np.ndarray:
    """Two-sided standardized CUSUM flags for a single brand series."""
    baseline = float(np.mean(fit_values))
    scale = float(np.std(fit_values))
    scale = scale if scale > 1e-8 else 1.0
    score = (values - baseline) / scale
    positive = negative = 0.0
    flags = np.zeros(len(values), dtype=np.int8)
    for i, current in enumerate(score):
        positive = max(0.0, positive + current - 0.5)
        negative = min(0.0, negative + current + 0.5)
        if positive > 4.0 or negative < -4.0:
            flags[i] = 1
            positive = negative = 0.0
    return flags


class DeepMomentumAE:
    """Small denoising autoencoder with a scalar, rank-aligned bottleneck."""

    def __init__(self, input_dim: int, seed: int = 42) -> None:
        import torch
        from torch import nn

        torch.manual_seed(seed)
        self.torch = torch

        class Network(nn.Module):
            def __init__(self) -> None:
                super().__init__()
                self.encoder = nn.Sequential(
                    nn.Linear(input_dim, 32),
                    nn.LayerNorm(32),
                    nn.GELU(),
                    nn.Dropout(0.10),
                    nn.Linear(32, 8),
                    nn.GELU(),
                    nn.Linear(8, 1),
                )
                self.decoder = nn.Sequential(
                    nn.Linear(1, 8),
                    nn.GELU(),
                    nn.Linear(8, 32),
                    nn.GELU(),
                    nn.Linear(32, input_dim),
                )

            def forward(self, x: "torch.Tensor") -> tuple["torch.Tensor", "torch.Tensor"]:
                z = self.encoder(x)
                return z, self.decoder(z)

        self.network = Network()

    def fit(
        self,
        x: np.ndarray,
        rank_target: np.ndarray,
        *,
        epochs: int,
        batch_size: int,
        seed: int,
    ) -> None:
        import torch
        import torch.nn.functional as functional
        from torch.utils.data import DataLoader, TensorDataset

        torch.manual_seed(seed)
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
            torch.tensor(x, dtype=torch.float32),
            torch.tensor(rank_target, dtype=torch.float32),
        )
        loader = DataLoader(
            dataset, batch_size=min(batch_size, max(1, len(dataset))), shuffle=True,
            generator=torch.Generator().manual_seed(seed),
        )
        optimizer = torch.optim.AdamW(self.network.parameters(), lr=2e-3, weight_decay=1e-4)
        self.network.train()
        for _ in tqdm(range(epochs), desc="DeepMomentumAE", leave=False):
            for features, target in loader:
                features, target = features.to(device), target.to(device)
                noise = 0.05 * torch.randn_like(features)
                latent, reconstruction = self.network(features + noise)
                mse = functional.mse_loss(reconstruction, features)
                permutation = torch.randperm(len(latent), device=device)
                pair_target = target - target[permutation]
                valid = pair_target.abs() > 1e-6
                if valid.any():
                    pair_margin = latent.squeeze(-1) - latent[permutation].squeeze(-1)
                    ranking = functional.softplus(
                        -torch.sign(pair_target[valid]) * pair_margin[valid]
                    ).mean()
                else:
                    ranking = torch.zeros((), device=device)
                loss = mse + 0.10 * ranking
                optimizer.zero_grad(set_to_none=True)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(self.network.parameters(), 1.0)
                optimizer.step()

    def transform(self, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        import torch

        device = next(self.network.parameters()).device
        self.network.eval()
        with torch.inference_mode():
            latent, reconstructed = self.network(
                torch.tensor(x, dtype=torch.float32, device=device)
            )
        return (
            latent.detach().cpu().numpy().reshape(-1),
            reconstructed.detach().cpu().numpy(),
        )


def add_alerts(frame: pd.DataFrame) -> pd.DataFrame:
    frame["alert"] = "Neutral"
    frame.loc[
        (frame["deep_index"] >= 70)
        & (frame["trend_change_4w"] > 0)
        & (frame["is_active_week"] == 1),
        "alert",
    ] = "Green Alert"
    frame.loc[
        (frame["deep_index"] <= 30)
        & (frame["trend_change_4w"] < 0)
        & (frame["is_active_week"] == 1),
        "alert",
    ] = "Red Alert"
    frame.loc[frame["is_active_week"] != 1, "alert"] = "Insufficient evidence"
    return add_observed_signal_attribution(frame)


def target_window_fit_mask(
    frame: pd.DataFrame,
    fit_mask: pd.Series,
    training_end: pd.Timestamp,
    horizon_weeks: int = 2,
) -> pd.Series:
    target_end = frame["week"] + pd.to_timedelta(horizon_weeks, unit="W")
    return fit_mask & (target_end <= training_end)


def build_indices(
    frame: pd.DataFrame,
    weeks: pd.DatetimeIndex,
    *,
    mode: str,
    epochs: int,
    seed: int,
    cutoff_override: Optional[pd.Timestamp] = None,
) -> tuple[pd.DataFrame, pd.Timestamp]:
    cutoff = cutoff_override or weeks[-1] - pd.Timedelta(weeks=52)
    if mode == "full":
        fit_mask = pd.Series(
            True, index=frame.index
        )
    else:
        fit_mask = frame["week"] <= cutoff
    if mode not in {"backtest", "full"}:
        raise ValueError("mode must be 'backtest' or 'full'.")
    if mode == "backtest" and cutoff not in set(weeks):
        raise ValueError("The backtest cutoff must be one of the weekly dates.")
    if not fit_mask.any():
        raise ValueError("No rows are available in the requested fit window.")

    training_end = cutoff if mode == "backtest" else weeks[-1]
    target_fit_mask = target_window_fit_mask(frame, fit_mask, training_end)
    social_observed = frame["is_active_week"].astype(bool)
    model_fit_mask = target_fit_mask & social_observed
    if int(model_fit_mask.sum()) < 2:
        raise ValueError("At least two observed social weeks are required to fit the index.")

    baseline_z = fit_zscores(frame, model_fit_mask, BASELINE_FEATURES)
    baseline_raw = baseline_z.mean(axis=1)
    baseline_fit = baseline_raw[model_fit_mask.to_numpy()]
    frame["baseline_1_index"] = minmax(baseline_raw, baseline_fit)

    scaler = StandardScaler()
    x = frame.loc[:, MODEL_FEATURES].to_numpy(dtype=float)
    x = np.nan_to_num(x, nan=0.0, posinf=0.0, neginf=0.0)
    scaler.fit(x[model_fit_mask.to_numpy()])
    x_scaled = scaler.transform(x).clip(-6.0, 6.0)
    pca = PCA(n_components=1, random_state=seed)
    pca.fit(x_scaled[model_fit_mask.to_numpy()])
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        pca_raw = pca.transform(x_scaled).reshape(-1)
    if not np.isfinite(pca_raw[model_fit_mask.to_numpy()]).all():
        raise RuntimeError("PCA produced non-finite scores for observed social weeks.")
    pca_raw = np.nan_to_num(pca_raw, nan=0.0, posinf=0.0, neginf=0.0)
    corr = np.corrcoef(
        pca_raw[model_fit_mask.to_numpy()],
        frame.loc[model_fit_mask, "trend_interest"].to_numpy(dtype=float),
    )[0, 1]
    if np.isfinite(corr) and corr < 0:
        pca_raw = -pca_raw
    frame["pca_index"] = minmax(pca_raw, pca_raw[model_fit_mask.to_numpy()])

    rank_target = frame["trend_velocity_2w"].to_numpy(dtype=float)
    model = DeepMomentumAE(len(MODEL_FEATURES), seed=seed)
    model.fit(
        x_scaled[model_fit_mask.to_numpy()],
        rank_target[model_fit_mask.to_numpy()],
        epochs=epochs,
        batch_size=256,
        seed=seed,
    )
    latent, reconstruction = model.transform(x_scaled)
    latent_fit = latent[model_fit_mask.to_numpy()]
    if np.corrcoef(latent_fit, rank_target[model_fit_mask.to_numpy()])[0, 1] < 0:
        latent = -latent
    frame["deep_index"] = minmax(latent, latent_fit)
    frame["neural_reconstruction_error"] = np.linalg.norm(
        x_scaled - reconstruction, axis=1
    )
    frame["cusum_shift"] = 0
    for brand, positions in frame.groupby("brand_name", sort=False).groups.items():
        positions = np.asarray(list(positions))
        observed_positions = positions[
            frame.loc[positions, "is_active_week"].to_numpy(dtype=bool)
        ]
        fit_positions = (
            observed_positions
            if mode == "full"
            else observed_positions[
                frame.loc[observed_positions, "week"].to_numpy() <= cutoff
            ]
        )
        if len(observed_positions) == 0 or len(fit_positions) == 0:
            continue
        frame.loc[observed_positions, "cusum_shift"] = cusum_flags(
            frame.loc[observed_positions, "deep_index"].to_numpy(dtype=float),
            frame.loc[fit_positions, "deep_index"].to_numpy(dtype=float),
        )
    anomaly_threshold = frame.loc[
        model_fit_mask, "neural_reconstruction_error"
    ].quantile(0.95)
    frame["neural_anomaly"] = (
        (frame["neural_reconstruction_error"] >= anomaly_threshold)
        & social_observed
    ).astype("int8")
    frame.loc[~social_observed, ["baseline_1_index", "pca_index", "deep_index"]] = np.nan
    frame.loc[~social_observed, "neural_reconstruction_error"] = np.nan
    frame["trend_score"] = minmax(
        frame["trend_interest"].to_numpy(dtype=float),
        frame.loc[fit_mask, "trend_interest"].to_numpy(dtype=float),
    )
    return add_alerts(frame), cutoff


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("backtest", "full"), required=True)
    parser.add_argument("--cutoff-week", type=pd.Timestamp)
    parser.add_argument("--trends", type=Path, default=TRENDS_PATH)
    parser.add_argument("--features", type=Path, default=FEATURES_PATH)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--epochs", type=int, default=60)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    frame, weeks, _ = load_aligned_data(args.trends, args.features)
    if args.cutoff_week is not None:
        explicit = pd.Timestamp(args.cutoff_week).normalize()
        if explicit not in set(weeks):
            raise ValueError("--cutoff-week must be one of the weekly dates.")
        frame.loc[frame["week"] > explicit, "trend_velocity_2w"] = (
            frame.groupby("brand_name")["trend_interest"].shift(-2)
            - frame["trend_interest"]
        ).fillna(0.0)
    result, cutoff = build_indices(
        frame,
        weeks,
        mode=args.mode,
        epochs=max(1, args.epochs),
        seed=args.seed,
        cutoff_override=(
            pd.Timestamp(args.cutoff_week).normalize()
            if args.cutoff_week is not None
            else None
        ),
    )
    args.output_dir.mkdir(parents=True, exist_ok=True)
    output = args.output_dir / f"momentum_index_{args.mode}.parquet"
    result.sort_values(["week", "brand_name"]).to_parquet(output, index=False)
    watch = result[result["week"] == weeks[-1]].sort_values(
        "deep_index", ascending=False
    )
    watch.to_csv(args.output_dir / "brand_watchlist.csv", index=False)
    print(f"Mode={args.mode}; BACKTEST_CUTOFF={cutoff.date()}")
    print(f"Saved {len(result)} rows to {output}")
    print(watch[["brand_name", "deep_index", "alert", "top_driving_signal"]].head(10).to_string(index=False))


if __name__ == "__main__":
    main()
