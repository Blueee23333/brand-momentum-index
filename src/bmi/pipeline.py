"""End-to-end orchestrator for the Trends-only BMI pipeline.

Usage
-----
    python -m src.bmi.pipeline --step all
    python -m src.bmi.pipeline --step forecast --horizons 1 4
"""

from __future__ import annotations

import argparse
import time

import pandas as pd

from . import audit, bmi, config, features, forecast

STEPS = ("audit", "features", "forecast", "live", "bmi", "report")


def _load_features() -> pd.DataFrame:
    path = config.ensure_output_dir() / config.FEATURES_PARQUET
    if not path.exists():
        features.run()
    feats = pd.read_parquet(path)
    feats["week"] = pd.to_datetime(feats["week"])
    return feats


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Google Trends-only Brand Momentum Index pipeline")
    parser.add_argument("--step", default="all", choices=STEPS + ("all",))
    parser.add_argument("--horizons", nargs="+", type=int, default=list(config.HORIZONS))
    args = parser.parse_args(argv)
    horizons = tuple(args.horizons)

    def banner(name: str) -> None:
        print(f"\n=== {name} ===")

    t0 = time.time()
    if args.step in ("all", "audit"):
        banner("Step 1: data audit")
        a, d = audit.run()
        print(f"  tiers: {a['tier'].value_counts().to_dict()}")

    if args.step in ("all", "features"):
        banner("Step 2: feature engineering")
        f = features.run()
        print(f"  rows={len(f)} cols={len(f.columns)} cutoff={f.attrs.get('cutoff_week')}")

    if args.step in ("all", "forecast"):
        banner("Step 3: 80/20 forecasting benchmark")
        feats = _load_features()
        _, metrics, _ = forecast.run(feats, horizons)
        for h in horizons:
            sub = metrics[metrics["horizon"] == h].sort_values("rmse")
            best = sub.iloc[0]
            print(f"  h={h}: best={best['model']} RMSE={best['rmse']:.3f} "
                  f"MAE={best['mae']:.3f} rho_cs={best['spearman_cs']:.3f}")

    if args.step in ("all", "live"):
        banner("Step 3b: live forecasts from final week")
        feats = _load_features()
        live = forecast.run_live(feats, horizons)
        print(f"  live rows={len(live)} models={sorted(live['model'].unique())}")

    if args.step in ("all", "bmi"):
        banner("Step 4: BMI and change points")
        _, snap = bmi.run()
        print(f"  states: {snap['state'].value_counts().to_dict()}")

    if args.step in ("all", "report"):
        banner("Step 5: report")
        from . import report

        path = report.run()
        print(f"  wrote {path}")

    print(f"\nDone in {time.time() - t0:.1f}s. Outputs: {config.OUTPUT_DIR}")


if __name__ == "__main__":
    main()
