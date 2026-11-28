"""Step 1 — data audit and sparsity / weak-signal diagnostics.

Everything here is descriptive. No data is imputed or fabricated; the output is
a per-brand quality profile that later stages use to (a) smooth sensibly and
(b) shrink low-signal scores toward neutral.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import config, io


# --------------------------------------------------------------------------
# Small statistical helpers
# --------------------------------------------------------------------------
def longest_run(mask: pd.Series) -> int:
    """Length of the longest consecutive run of True values."""
    mask = mask.fillna(False).astype(bool)
    if mask.empty or not mask.any():
        return 0
    groups = (~mask).cumsum()
    return int(mask.groupby(groups).sum().max())


def mann_kendall(series: pd.Series) -> tuple[float, float]:
    """Two-sided Mann-Kendall trend test. Returns (tau, p_value).

    Robust to non-normality and to the integer granularity of Google Trends,
    which makes it a better trend diagnostic than an OLS slope alone.
    """
    x = pd.Series(series).dropna().to_numpy(dtype=float)
    n = len(x)
    if n < 8:
        return np.nan, np.nan
    s = 0.0
    for i in range(n - 1):
        s += np.sign(x[i + 1 :] - x[i]).sum()
    # Tie correction
    _, counts = np.unique(x, return_counts=True)
    tie_term = np.sum(counts * (counts - 1) * (2 * counts + 5))
    var_s = (n * (n - 1) * (2 * n + 5) - tie_term) / 18.0
    if var_s <= 0:
        return 0.0, 1.0
    if s > 0:
        z = (s - 1) / np.sqrt(var_s)
    elif s < 0:
        z = (s + 1) / np.sqrt(var_s)
    else:
        z = 0.0
    # Normal survival function without scipy dependency
    p = 2.0 * (1.0 - 0.5 * (1.0 + _erf(abs(z) / np.sqrt(2.0))))
    tau = s / (0.5 * n * (n - 1))
    return float(tau), float(min(max(p, 0.0), 1.0))


def _erf(x: float) -> float:
    """Abramowitz & Stegun 7.1.26 approximation (|error| < 1.5e-7)."""
    sign = -1.0 if x < 0 else 1.0
    x = abs(x)
    t = 1.0 / (1.0 + 0.3275911 * x)
    y = 1.0 - (
        ((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t
        + 0.254829592
    ) * t * np.exp(-x * x)
    return sign * y


def _ols_slope(y: np.ndarray) -> float:
    if len(y) < 2:
        return np.nan
    x = np.arange(len(y), dtype=float)
    return float(np.polyfit(x, y, 1)[0])


def _signal_to_noise(series: pd.Series, window: int = 4) -> float:
    """Share of variance carried by the smoothed signal (0-1)."""
    s = series.astype(float)
    smooth = s.rolling(window, min_periods=1).mean()
    resid = s - smooth
    total = float(np.var(s, ddof=0))
    if total <= 0:
        return 0.0
    return float(np.clip(1.0 - np.var(resid, ddof=0) / total, 0.0, 1.0))


# --------------------------------------------------------------------------
# Per-brand audit
# --------------------------------------------------------------------------
def audit_brand(series: pd.Series, tier_rules: dict | None = None) -> dict:
    s = series.astype(float).sort_index()
    n = len(s)
    med = float(np.median(s))
    mad = float(np.median(np.abs(s - med)))
    sd = float(s.std(ddof=1))
    mean = float(s.mean())

    zero_share = float((s <= 0).mean())
    longest_zero = longest_run(s <= 0)
    longest_flat = longest_run(s.eq(s.shift()))
    n_unique = int(s.nunique())

    half = max(n // 2, 1)
    early = float(s.iloc[:half].mean())
    late = float(s.iloc[-half:].mean())
    half_change = (late - early) / early if early > 0 else np.nan

    tau, p = mann_kendall(s)

    return {
        "brand_name": s.name,
        "n_weeks": n,
        "n_missing": int(s.isna().sum()),
        "mean": mean,
        "median": med,
        "sd": sd,
        "cv": sd / mean if mean > 0 else np.nan,
        "robust_cv": (1.4826 * mad) / med if med > 0 else np.nan,
        "min": float(s.min()),
        "max": float(s.max()),
        "zero_share": zero_share,
        "longest_zero_run": longest_zero,
        "longest_flat_run": longest_flat,
        "n_unique": n_unique,
        "lag1_autocorr": float(s.autocorr(1)) if n > 2 else np.nan,
        "trend_slope_per_week": _ols_slope(s.to_numpy()),
        "mann_kendall_tau": tau,
        "mann_kendall_p": p,
        "first_half_mean": early,
        "second_half_mean": late,
        "half_period_change": half_change,
        "signal_to_noise": _signal_to_noise(s),
        "is_self_normalised_to_100": bool(np.isclose(s.max(), 100.0)),
    }


def assign_tier(row: dict) -> str:
    """Data-quality tier used for smoothing and score shrinkage.

    C = sparse / weak signal (needs the most care)
    B = usable but noisy / low resolution
    A = clean, high-resolution weekly signal
    """
    if row["zero_share"] >= 0.10 or row["longest_flat_run"] >= 8 or row["n_unique"] <= 12:
        return "C"
    if row["zero_share"] >= 0.02 or row["longest_flat_run"] >= 4 or row["n_unique"] <= 25:
        return "B"
    return "A"


def audit_flags(row: dict) -> str:
    flags = []
    if row["zero_share"] >= 0.10:
        flags.append(f"zero-inflated ({row['zero_share']:.0%} zero weeks)")
    if row["longest_zero_run"] >= 6:
        flags.append(f"{row['longest_zero_run']}-week zero stretch")
    if row["longest_flat_run"] >= 4:
        flags.append(f"{row['longest_flat_run']}-week flat stretch")
    if row["n_unique"] <= 25:
        flags.append(f"low resolution ({row['n_unique']} distinct values)")
    if row["is_self_normalised_to_100"]:
        flags.append("self-normalised 0-100 (levels not cross-brand comparable)")
    if not flags:
        flags.append("clean")
    return "; ".join(flags)


def run_audit(trends: pd.DataFrame | None = None) -> pd.DataFrame:
    trends = trends if trends is not None else io.load_trends()
    rows = [audit_brand(trends[col]) for col in trends.columns]
    audit = pd.DataFrame(rows)
    audit["tier"] = audit.apply(assign_tier, axis=1)
    audit["flags"] = audit.apply(audit_flags, axis=1)
    audit = audit.sort_values(["tier", "mean"], ascending=[True, False]).reset_index(drop=True)
    return audit


# --------------------------------------------------------------------------
# Portfolio-level diagnostics
# --------------------------------------------------------------------------
def portfolio_diagnostics(trends: pd.DataFrame) -> dict:
    corr = trends.corr()
    upper = np.triu(np.ones(corr.shape, dtype=bool), k=1)
    off = corr.where(upper)
    pairs = off.unstack().dropna()
    top = pairs.sort_values(ascending=False).head(5)
    return {
        "n_brands": int(trends.shape[1]),
        "n_weeks": int(trends.shape[0]),
        "start": str(trends.index.min().date()),
        "end": str(trends.index.max().date()),
        "mean_pairwise_corr": float(np.nanmean(off.to_numpy())),
        "max_pairwise_corr": float(np.nanmax(off.to_numpy())),
        "top_pairs": [
            {"pair": f"{a} / {b}", "corr": round(float(v), 3)} for (a, b), v in top.items()
        ],
        "weeks_with_any_zero": float((trends <= 0).any(axis=1).mean()),
        "brand_weeks_zero_share": float((trends <= 0).to_numpy().mean()),
        "all_brands_self_normalised": bool(
            np.allclose(trends.max().to_numpy(), 100.0)
        ),
    }


def write_audit_summary(audit: pd.DataFrame, diag: dict, path_name: str = config.AUDIT_SUMMARY_MD) -> str:
    tier_counts = audit["tier"].value_counts().reindex(["A", "B", "C"]).fillna(0).astype(int)
    lines: list[str] = []
    lines.append("# Step 1 — Data Audit: Google Trends Panel\n")
    lines.append("## Panel\n")
    lines.append(f"- Brands: **{diag['n_brands']}**")
    lines.append(f"- Weeks: **{diag['n_weeks']}** ({diag['start']} → {diag['end']}, weekly W-SUN)")
    lines.append(f"- Mean pairwise brand correlation: **{diag['mean_pairwise_corr']:.3f}**")
    lines.append(f"- Max pairwise brand correlation: **{diag['max_pairwise_corr']:.3f}**")
    lines.append(f"- Brand-week zero share: **{diag['brand_weeks_zero_share']:.2%}**")
    lines.append(
        "- All 30 series are **self-normalised to their own maximum of 100**: "
        f"**{diag['all_brands_self_normalised']}**. Raw levels are therefore NOT "
        "comparable across brands; only within-brand dynamics and peer-relative "
        "ranks are used.\n"
    )

    lines.append("## Quality tiers\n")
    lines.append("| Tier | Meaning | Brands |")
    lines.append("|---|---|---:|")
    lines.append(f"| A | clean, high-resolution weekly signal | {tier_counts['A']} |")
    lines.append(f"| B | usable but noisy / low resolution | {tier_counts['B']} |")
    lines.append(f"| C | sparse / weak signal — interpret with caution | {tier_counts['C']} |")
    lines.append("")

    lines.append("## Brands requiring remediation\n")
    flagged = audit[audit["tier"] != "A"].copy()
    lines.append("| Brand | Tier | Zero share | Longest zero run | Longest flat run | Distinct values | Flags |")
    lines.append("|---|---|---:|---:|---:|---:|---|")
    for _, r in flagged.iterrows():
        lines.append(
            f"| {r['brand_name']} | {r['tier']} | {r['zero_share']:.1%} | "
            f"{int(r['longest_zero_run'])} | {int(r['longest_flat_run'])} | "
            f"{int(r['n_unique'])} | {r['flags']} |"
        )
    lines.append("")

    lines.append("## Remediation rules applied downstream\n")
    lines.append("1. **Two-pass smoothing**: 3-week rolling median (kills isolated zeros/spikes), then 4-week rolling mean.")
    lines.append("2. **Within-brand normalisation**: expanding-window percentile ranks and robust z-scores; raw levels never compared across brands.")
    lines.append("3. **Peer-relative benchmarking**: weekly cross-sectional percentile of velocity, which is scale-free and robust to zero inflation.")
    lines.append("4. **Reliability shrinkage**: BMI deviation from neutral is multiplied by "
                 f"A={config.RELIABILITY_BY_TIER['A']}, B={config.RELIABILITY_BY_TIER['B']}, C={config.RELIABILITY_BY_TIER['C']}.")
    lines.append("5. **No fabrication**: low-signal brands are flagged and shrunk, not imputed with synthetic demand.\n")

    lines.append("## Top correlated brand pairs\n")
    for item in diag["top_pairs"]:
        lines.append(f"- {item['pair']}: ρ = {item['corr']}")
    lines.append("")

    text = "\n".join(lines)
    out = config.ensure_output_dir() / path_name
    out.write_text(text, encoding="utf-8")
    return text


def run(trends: pd.DataFrame | None = None) -> tuple[pd.DataFrame, dict]:
    trends = trends if trends is not None else io.load_trends()
    audit = run_audit(trends)
    diag = portfolio_diagnostics(trends)
    io.save_table(audit, config.AUDIT_BRANDS_CSV)
    write_audit_summary(audit, diag)
    io.write_json(diag, "audit_portfolio.json")
    return audit, diag


if __name__ == "__main__":
    a, d = run()
    print(a[["brand_name", "tier", "zero_share", "longest_flat_run", "n_unique"]].to_string(index=False))
    print(f"\nWrote audit to {config.OUTPUT_DIR}")
