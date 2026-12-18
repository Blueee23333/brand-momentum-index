"""Pre-declared acceptance targets and paired bootstrap comparisons (80/20 holdout).

Targets live in ``config.TARGETS``. Baselines (Persistence, SARIMAX, ETS, Prophet)
are reference points and are not held to the learned-model gain target.

The paired bootstrap resamples whole test origins (weeks) with replacement, so the
cross-brand correlation within a week is preserved. It reports how much of an RMSE
gap between two models survives resampling of the 32-week holdout.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import config, io

def target_check(metrics: pd.DataFrame) -> pd.DataFrame:
    persist = metrics[metrics["model"] == "Persistence"].set_index("horizon")["rmse"]
    rows = []
    for h, sub in metrics.groupby("horizon"):
        base = float(persist.loc[h])
        target = config.TARGETS["min_rmse_gain_vs_persistence"]
        for _, r in sub.iterrows():
            if r["model"] in config.LEARNED_MODELS:
                gain = 1.0 - float(r["rmse"]) / base
                rows.append({
                    "horizon": h, "model": r["model"], "scope": "learned/pretrained, every horizon",
                    "metric": "RMSE gain vs Persistence", "value": gain, "target": target,
                    "direction": ">=", "met": bool(gain >= target),
                })
        best = sub.sort_values("rmse").iloc[0]
        rows.append({
            "horizon": h, "model": best["model"], "scope": "best model by RMSE",
            "metric": "direction accuracy", "value": float(best["direction_accuracy"]),
            "target": config.TARGETS["min_best_direction_accuracy"], "direction": ">=",
            "met": bool(best["direction_accuracy"] >= config.TARGETS["min_best_direction_accuracy"]),
        })
        rows.append({
            "horizon": h, "model": best["model"], "scope": "best model by RMSE",
            "metric": "velocity Spearman (cross-sectional)", "value": float(best["vel_spearman_cs"]),
            "target": config.TARGETS["min_best_velocity_spearman_cs"], "direction": ">=",
            "met": bool(best["vel_spearman_cs"] >= config.TARGETS["min_best_velocity_spearman_cs"]),
        })
    return pd.DataFrame(rows)


def _squared_error_by_origin(predictions: pd.DataFrame, model: str, h: int) -> pd.DataFrame:
    sub = predictions[(predictions["model"] == model) & (predictions["horizon"] == h)]
    sub = sub.assign(se=(sub["y_true"] - sub["y_pred"]) ** 2)
    return sub.groupby("origin_week").agg(se=("se", "sum"), n=("se", "size"))


def paired_bootstrap(predictions: pd.DataFrame, model_a: str, model_b: str, h: int,
                     n_boot: int = config.BOOTSTRAP_DRAWS, seed: int = config.SEED) -> dict:
    """RMSE(a) - RMSE(b) over test origins, with a 95% percentile interval."""
    a = _squared_error_by_origin(predictions, model_a, h)
    b = _squared_error_by_origin(predictions, model_b, h)
    g = a.join(b, lsuffix="_a", rsuffix="_b", how="inner")
    se_a, se_b, n = g["se_a"].to_numpy(), g["se_b"].to_numpy(), g["n_a"].to_numpy()
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(g), size=(n_boot, len(g)))
    total_n = n[idx].sum(axis=1)
    diff = np.sqrt(se_a[idx].sum(axis=1) / total_n) - np.sqrt(se_b[idx].sum(axis=1) / total_n)
    point = float(np.sqrt(se_a.sum() / n.sum()) - np.sqrt(se_b.sum() / n.sum()))
    return {
        "horizon": h,
        "model_a": model_a,
        "model_b": model_b,
        "n_origins": int(len(g)),
        "rmse_diff_a_minus_b": point,
        "ci95_low": float(np.percentile(diff, 2.5)),
        "ci95_high": float(np.percentile(diff, 97.5)),
        "share_bootstrap_a_better": float((diff < 0).mean()),
    }


def bootstrap_table(predictions: pd.DataFrame, metrics: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for h, sub in metrics.groupby("horizon"):
        ranked = sub.sort_values("rmse")["model"].tolist()
        best, second = ranked[0], ranked[1]
        rows.append(paired_bootstrap(predictions, best, "Persistence", h))
        rows.append(paired_bootstrap(predictions, best, second, h))
    return pd.DataFrame(rows)


def run(predictions: pd.DataFrame, metrics: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    checks = target_check(metrics)
    boot = bootstrap_table(predictions, metrics)
    io.save_table(checks, config.TARGETS_CSV)
    io.save_table(boot, config.BOOTSTRAP_CSV)
    return checks, boot
