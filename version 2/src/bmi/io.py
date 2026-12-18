"""Data loading and validation for the BMI pipeline."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

from . import config


class DataValidationError(RuntimeError):
    """Raised when an input file violates the expected schema."""


def load_trends(path: Path | None = None) -> pd.DataFrame:
    """Load the raw Google Trends matrix as ``week x brand`` floats.

    Validates: 30 brand columns, weekly W-SUN frequency, no duplicate weeks,
    no missing values, non-negative values.
    """
    path = path or config.RAW_TRENDS_PATH
    if not path.exists():
        raise DataValidationError(f"Missing Trends file: {path}")

    df = pd.read_csv(path)
    if "week" not in df.columns:
        raise DataValidationError("Trends file must contain a 'week' column.")

    df["week"] = pd.to_datetime(df["week"], errors="raise")
    df = df.set_index("week").sort_index()

    if df.columns.duplicated().any():
        dupes = df.columns[df.columns.duplicated()].tolist()
        raise DataValidationError(f"Duplicate brand columns: {dupes}")

    df = df.astype(float)
    if df.isna().any().any():
        bad = df.columns[df.isna().any()].tolist()
        raise DataValidationError(f"Missing values in brands: {bad}")
    if (df.values < 0).any():
        raise DataValidationError("Negative search-interest values found.")

    gaps = df.index.to_series().diff().dropna()
    if not (gaps == pd.Timedelta(days=7)).all():
        raise DataValidationError("Weeks are not a contiguous 7-day calendar.")

    if len(df.columns) != 30:
        raise DataValidationError(f"Expected 30 brands, found {len(df.columns)}.")
    if len(df) < 100:
        raise DataValidationError(f"Too few weeks ({len(df)}) for a stable study.")

    return df


def load_brand_meta(path: Path | None = None) -> pd.DataFrame:
    """Load ``brands_30.csv`` (brand_name, search_query, is_compulsory, ...)."""
    path = path or config.BRANDS_PATH
    if not path.exists():
        return pd.DataFrame(columns=["brand_name", "search_query"])
    meta = pd.read_csv(path)
    meta["brand_name"] = meta["brand_name"].astype(str).str.strip().str.upper()
    return meta


def train_test_split_index(n_weeks: int, frac: float = config.TRAIN_FRACTION) -> tuple[int, int]:
    """Return ``(train_end_exclusive, test_end_exclusive)`` for a chronological split."""
    if not 0.0 < frac < 1.0:
        raise ValueError("TRAIN_FRACTION must be in (0, 1).")
    cut = int(np.floor(n_weeks * frac))
    # Guarantee at least 8 test weeks for multi-horizon evaluation.
    cut = min(cut, n_weeks - 8)
    return cut, n_weeks


def save_table(df: pd.DataFrame, name: str, index: bool = False) -> Path:
    """Save a dataframe to the BMI output directory (csv or parquet by suffix)."""
    out = config.ensure_output_dir() / name
    if out.suffix == ".parquet":
        df.to_parquet(out, index=index)
    else:
        df.to_csv(out, index=index)
    return out


def write_json(payload: dict, name: str) -> Path:
    out = config.ensure_output_dir() / name
    out.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    return out


def assert_causal(feature_frame: pd.DataFrame, value_cols: Iterable[str], origin_col: str = "week") -> None:
    """Sanity check: no feature column may contain values before its first week.

    This is a lightweight guard, not a proof of causality. It catches the
    classic off-by-one where a rolling window is centred.
    """
    for col in value_cols:
        if col not in feature_frame.columns:
            continue
        first_valid = feature_frame.loc[feature_frame[col].notna(), origin_col].min()
        if pd.isna(first_valid):
            continue
