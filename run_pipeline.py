#!/usr/bin/env python3
"""Master CLI orchestrator for the Unified Lane Crawford Brand Momentum Index project.

Unifies all three analytical workstreams into a single reproducible pipeline:
  * Workstream A (Data, Multimodal Features & Deep Index):
      src/build_momentum_index.py, src/forecast_and_backtest.py, src/rolling_origin_backtest.py
  * Workstream B (Causal Statistical BMI, 10-Model Level Benchmark & Governed IG Ablation):
      src/bmi/build_datasets.py, src/bmi/pipeline.py, src/bmi/ablation.py, src/bmi/make_summary.py
  * Workstream C (Two-Stage Balanced GT+IG PCA Index, Seasonality, Rank-IC Benchmark & Standalone UI):
      src/momentum_index_v4.py, src/build_dashboard_data_v4.py, src/seasonality_v4.py,
      src/make_slide_charts_v4.py, src/make_report_figs_v4.py,
      outputs/v4_index/dashboard_standalone/build.py
  * Consensus Synthesis:
      src/build_consensus_watchlist.py

Usage:
    python run_pipeline.py --stage quick      # Rebuild indices, summaries, consensus, figures & standalone HTML
    python run_pipeline.py --stage full       # Re-run full forecasting benchmarks + indices + consensus + tests
    python run_pipeline.py --stage consensus  # Rebuild multi-lens consensus watchlist only
    python run_pipeline.py --stage test       # Run complete unit-test suite
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

ROOT = Path(__file__).resolve().parent


def run_step(label: str, cmd: list[str]) -> None:
    print(f"\n{'=' * 74}\n>>> [{label}] {' '.join(cmd)}\n{'=' * 74}", flush=True)
    t0 = time.time()
    subprocess.run(cmd, cwd=ROOT, check=True)
    print(f"<<< [{label}] completed in {time.time() - t0:.1f}s", flush=True)


def run_datasets_and_audit(py: str) -> None:
    run_step("Governed 30-Brand Dataset & IG Coverage Audit", [py, "-m", "src.bmi.build_datasets"])
    run_step("Google Trends Signal Quality Audit", [py, "-m", "src.bmi.pipeline", "--step", "audit"])
    run_step("Causal Trends Feature Engineering", [py, "-m", "src.bmi.pipeline", "--step", "features"])


def run_indices(py: str) -> None:
    run_step("Lens 1: Deep Multimodal Autoencoder & PCA Index", [py, "src/build_momentum_index.py", "--mode", "both"])
    run_step("Lens 2: Causal Trends & CUSUM/PELT BMI", [py, "-m", "src.bmi.pipeline", "--step", "bmi"])
    run_step("Lens 3: Two-Stage Balanced GT+IG PCA Index", [py, "src/momentum_index_v4.py"])
    run_step("Dashboard Dataset Assembly & Seasonality Profile", [py, "src/build_dashboard_data_v4.py"])
    run_step("Brand Seasonality Classification", [py, "src/seasonality_v4.py"])


def run_forecasts(py: str) -> None:
    run_step("10-Model Short-Horizon Search-Level Benchmark (h=1,4w)", [py, "-m", "src.bmi.pipeline", "--step", "forecast"])
    run_step("Live 1w/4w Projections", [py, "-m", "src.bmi.pipeline", "--step", "live"])
    run_step("Governed IG Weekly Subset Ablation (2-Brand & 21-Brand)", [py, "-m", "src.bmi.ablation"])
    run_step("Multimodal Chronos-2 Holdout & 12-Week Watchlist", [py, "src/forecast_and_backtest.py"])
    run_step("Repeated 8-Origin Rolling Backtest (h=4,8,12w)", [py, "src/rolling_origin_backtest.py"])


def run_summaries_and_figures(py: str) -> None:
    run_step("Causal BMI & Benchmark Summary Tables", [py, "-m", "src.bmi.make_summary"])
    run_step("Multi-Lens Consensus Watchlist & Rank Concordance", [py, "src/build_consensus_watchlist.py"])
    run_step("Publication & Slide Figures", [py, "src/make_slide_charts_v4.py"])
    run_step("Report Summary Figures", [py, "src/make_report_figs_v4.py"])
    run_step("Standalone Zero-Server HTML Buyer Dashboard", [py, "outputs/v4_index/dashboard_standalone/build.py"])


def run_tests(py: str) -> None:
    run_step(
        "Unified Unit & Governance Test Suite",
        [py, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py", "-v"],
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--stage",
        choices=("quick", "full", "audit", "indices", "forecasts", "consensus", "figures", "test"),
        default="quick",
        help="Pipeline stage to execute (default: quick).",
    )
    args = parser.parse_args()
    py = sys.executable
    t0 = time.time()

    if args.stage == "audit":
        run_datasets_and_audit(py)
    elif args.stage == "indices":
        run_datasets_and_audit(py)
        run_indices(py)
        run_step("Multi-Lens Consensus Watchlist", [py, "src/build_consensus_watchlist.py"])
    elif args.stage == "forecasts":
        run_datasets_and_audit(py)
        run_forecasts(py)
        run_summaries_and_figures(py)
    elif args.stage == "consensus":
        run_step("Multi-Lens Consensus Watchlist", [py, "src/build_consensus_watchlist.py"])
    elif args.stage == "figures":
        run_step("Publication & Slide Figures", [py, "src/make_slide_charts_v4.py"])
        run_step("Report Summary Figures", [py, "src/make_report_figs_v4.py"])
        run_step("Standalone Zero-Server HTML Buyer Dashboard", [py, "outputs/v4_index/dashboard_standalone/build.py"])
    elif args.stage == "test":
        run_tests(py)
    elif args.stage == "quick":
        run_datasets_and_audit(py)
        run_indices(py)
        run_summaries_and_figures(py)
        run_tests(py)
    elif args.stage == "full":
        run_datasets_and_audit(py)
        run_indices(py)
        run_forecasts(py)
        run_summaries_and_figures(py)
        run_tests(py)

    print(f"\nUnified pipeline stage '{args.stage}' succeeded in {time.time() - t0:.1f}s.")


if __name__ == "__main__":
    main()
