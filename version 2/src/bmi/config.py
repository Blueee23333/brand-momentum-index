"""Central configuration for the version 2 Brand Momentum Index pipeline.

Version 2 keeps the validated 30-brand Google Trends pipeline intact and adds
governed Instagram *aggregate* context plus a two-brand weekly subset ablation.
All paths resolve inside ``version 2/``; no source file outside this folder is
written to.
"""

from __future__ import annotations

from pathlib import Path

# --------------------------------------------------------------------------
# Paths
# --------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parents[2]
DATA_PROCESSED = ROOT / "data" / "processed"
DATA_RAW = ROOT / "data" / "raw"
OUTPUT_DIR = ROOT / "outputs" / "bmi"

RAW_TRENDS_PATH = DATA_RAW / "google_trends_3yr_raw.csv"
# The old peak-anchored matrix (google_trends_3yr_anchored.csv) is deliberately
# not referenced: its bridge calibration zeroed 3 brands, crushed 13 more, and
# inflated/deflated others. It is not copied into version 2.
BRANDS_PATH = DATA_RAW / "brands_30.csv"
SAMPLING_AUDIT_PATH = DATA_RAW / "sampling_audit.csv"

# Governed Instagram aggregate inputs (public, brand-level only).
IG_SNAPSHOT_PATH = DATA_RAW / "ig_account_snapshot.csv"
IG_WEEKLY_PATH = DATA_RAW / "ig_weekly_summary.csv"
IG_AUDIT_PATH = DATA_RAW / "ig_extraction_audit.csv"
MERGED_PANEL_PATH = DATA_PROCESSED / "merged_brand_week.csv"
IG_COVERAGE_PATH = DATA_PROCESSED / "ig_coverage_by_brand.csv"

# --------------------------------------------------------------------------
# Experimental design
# --------------------------------------------------------------------------
TRAIN_FRACTION = 0.80          # strict chronological 80/20 split
HORIZONS = (1, 4)              # forecast lead times in weeks
SEED = 42

# --------------------------------------------------------------------------
# Signal processing
# --------------------------------------------------------------------------
SMOOTH_MEDIAN_WINDOW = 3       # first pass: kills single-week spikes / zeros
SMOOTH_MEAN_WINDOW = 4         # second pass: 4-week momentum window
MIN_HISTORY_FOR_PERCENTILE = 26
VELOCITY_WINDOW = 4            # weeks used for the primary velocity
ACCEL_WINDOW = 4               # weeks used for acceleration
LONG_WINDOW = 8                # weeks used for the "trend" classification

# --------------------------------------------------------------------------
# BMI construction
# --------------------------------------------------------------------------
# Transparent, fixed weights (sum = 1.0). A PCA-based alternative is fitted
# purely as a robustness check and reported alongside.
BMI_WEIGHTS = {
    "demand": 0.30,       # peer-relative search-demand level
    "velocity": 0.30,     # within-brand 4-week rate of change
    "accel": 0.15,        # second difference (momentum acceleration)
    "peer": 0.15,         # cross-sectional competitiveness this week
    "shift": 0.10,        # structural shift (CUSUM)
}

# Reliability shrinkage applied to the deviation from neutral (50).
# Low-signal brands are pulled toward 50 rather than given a fabricated score.
# Tier C carries roughly half weight so a sparse series cannot top the ranking.
RELIABILITY_BY_TIER = {"A": 1.00, "B": 0.80, "C": 0.45}

# Two-sided CUSUM parameters on within-brand standardised values.
CUSUM_ALLOWANCE = 0.5
CUSUM_THRESHOLD = 4.0
CUSUM_MIN_GAP = 4  # weeks between consecutive alarms for one brand

# --------------------------------------------------------------------------
# Output file names
# --------------------------------------------------------------------------
AUDIT_BRANDS_CSV = "audit_brands.csv"
AUDIT_SUMMARY_MD = "audit_summary.md"
FEATURES_PARQUET = "features_weekly.parquet"
FEATURES_CSV = "features_weekly.csv"
PREDICTIONS_PARQUET = "forecast_predictions.parquet"
METRICS_CSV = "forecast_metrics.csv"
METRICS_BY_BRAND_CSV = "forecast_metrics_by_brand.csv"
BMI_WEEKLY_PARQUET = "bmi_weekly.parquet"
BMI_LATEST_CSV = "bmi_latest.csv"
CHANGE_POINTS_CSV = "change_points.csv"
DEEP_DIVE_CSV = "jellycat_vs_stanley.csv"
REPORT_MD = "REPORT.md"

TARGET_BRANDS = ("JELLYCAT", "STANLEY")

# --------------------------------------------------------------------------
# Pre-trained model and pre-declared evaluation targets
# --------------------------------------------------------------------------
# Zero-shot pre-trained time-series foundation model (Amazon Chronos-Bolt).
# It is never fitted on this project's data; it only receives past values.
PRETRAINED_MODEL_ID = "amazon/chronos-bolt-small"
PRETRAINED_MODEL_NAME = "Chronos-Bolt (pretrained)"

# Acceptance targets, fixed in code before the final re-run. They were written
# after the first benchmark, so they are acceptance criteria, not a blind test.
TARGETS = {
    # Every learned or pretrained model (not the baselines), each horizon:
    # RMSE must be at least 5% lower than Persistence.
    "min_rmse_gain_vs_persistence": 0.05,
    # Best model by RMSE at each horizon: direction accuracy of velocity.
    "min_best_direction_accuracy": 0.60,
    # Best model by RMSE at each horizon: cross-sectional velocity Spearman.
    "min_best_velocity_spearman_cs": 0.30,
}
LEARNED_MODELS = (
    "XGBoost", "LightGBM", "HistGradientBoosting", "LSTM", "GRU", PRETRAINED_MODEL_NAME,
)
BOOTSTRAP_DRAWS = 2000

PCA_FIT_JSON = "pca_fit.json"
TARGETS_CSV = "targets_check.csv"
BOOTSTRAP_CSV = "bootstrap_comparison.csv"


def ensure_output_dir() -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    return OUTPUT_DIR
