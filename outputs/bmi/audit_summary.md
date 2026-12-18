# Step 1 — Data Audit: Google Trends Panel

## Panel

- Brands: **30**
- Weeks: **160** (2023-11-05 → 2026-11-22, weekly W-SUN)
- Mean pairwise brand correlation: **0.297**
- Max pairwise brand correlation: **0.873**
- Brand-week zero share: **9.33%**
- All 30 series are **self-normalised to their own maximum of 100**: **True**. Raw levels are therefore NOT comparable across brands; only within-brand dynamics and peer-relative ranks are used.

## Quality tiers

| Tier | Meaning | Brands |
|---|---|---:|
| A | clean, high-resolution weekly signal | 22 |
| B | usable but noisy / low resolution | 2 |
| C | sparse / weak signal — interpret with caution | 6 |

## Brands requiring remediation

| Brand | Tier | Zero share | Longest zero run | Longest flat run | Distinct values | Flags |
|---|---|---:|---:|---:|---:|---|
| VITRA | B | 0.0% | 0 | 3 | 20 | low resolution (20 distinct values); self-normalised 0-100 (levels not cross-brand comparable) |
| HERMAN MILLER | B | 0.0% | 0 | 5 | 26 | 5-week flat stretch; self-normalised 0-100 (levels not cross-brand comparable) |
| SOCIETY LIMONTA | C | 33.8% | 7 | 6 | 39 | zero-inflated (34% zero weeks); 7-week zero stretch; 6-week flat stretch; self-normalised 0-100 (levels not cross-brand comparable) |
| BORGO DELLE TOVAGLIE | C | 38.1% | 6 | 5 | 45 | zero-inflated (38% zero weeks); 6-week zero stretch; 5-week flat stretch; self-normalised 0-100 (levels not cross-brand comparable) |
| TITTOT | C | 28.7% | 8 | 7 | 38 | zero-inflated (29% zero weeks); 8-week zero stretch; 7-week flat stretch; self-normalised 0-100 (levels not cross-brand comparable) |
| LANGE PRODUCTION | C | 52.5% | 30 | 29 | 51 | zero-inflated (52% zero weeks); 30-week zero stretch; 29-week flat stretch; self-normalised 0-100 (levels not cross-brand comparable) |
| SUITE702 | C | 57.5% | 16 | 15 | 37 | zero-inflated (57% zero weeks); 16-week zero stretch; 15-week flat stretch; self-normalised 0-100 (levels not cross-brand comparable) |
| SOPHIE LOU JACOBSEN | C | 65.6% | 11 | 10 | 34 | zero-inflated (66% zero weeks); 11-week zero stretch; 10-week flat stretch; self-normalised 0-100 (levels not cross-brand comparable) |

## Remediation rules applied downstream

1. **Two-pass smoothing**: 3-week rolling median (kills isolated zeros/spikes), then 4-week rolling mean.
2. **Within-brand normalisation**: expanding-window percentile ranks and robust z-scores; raw levels never compared across brands.
3. **Peer-relative benchmarking**: weekly cross-sectional percentile of velocity, which is scale-free and robust to zero inflation.
4. **Reliability shrinkage**: BMI deviation from neutral is multiplied by A=1.0, B=0.8, C=0.45.
5. **No fabrication**: low-signal brands are flagged and shrunk, not imputed with synthetic demand.

## Top correlated brand pairs

- CASE / HOUSE OF CAPRICORN: ρ = 0.873
- MAISON DEUX / LES PAS PETITS: ρ = 0.861
- CASE / GINORI 1735: ρ = 0.836
- LANGE PRODUCTION / HOUSE OF CAPRICORN: ρ = 0.829
- HERMAN MILLER / MEPRA: ρ = 0.826
