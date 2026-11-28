# Deprecated: peak-anchored Trends matrix

`google_trends_3yr_anchored.csv` is the old cross-brand "anchored" matrix built by
bridging each brand to shared anchor queries and rescaling to a common base.

It is **not used anywhere in the BMI pipeline** and is kept here only for audit
trail. The bridge calibration failed badly, so it must not be reintroduced:

| Brand | Anchored value | Problem |
|---|---|---|
| NUVOLE DI STOFFA, VISTA ALEGRE, TITTOT | 0.000 | series collapsed to all-zero |
| KRUG | 98.8% zero weeks | near-total signal loss |
| CASE | peak 237 | impossible: the index should cap at 100 |
| JELLYCAT | 40.5 → 11.7 | true peak deflated by ~71% |

Cause: the anchor queries themselves have sparse, non-stationary volume, so the
bridge factors are unstable and multiply errors into the target series.

The pipeline instead uses `google_trends_3yr_raw.csv`, where every brand is
self-normalised to its own maximum of 100, and compares brands only through
within-brand percentiles and weekly cross-sectional ranks.
