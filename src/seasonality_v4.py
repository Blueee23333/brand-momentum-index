"""Seasonality of each brand's Google Trends (v4).

profile_corr: mean correlation between the brand's monthly profile (each month / that year's mean)
in the three Dec-Nov years 2023-24, 2024-25, 2025-26. Lifts: Nov-Dec mean vs Sep-Oct mean.
Outputs outputs/v4_index/seasonality.csv and dashboard/season_weekly.csv (weekly GT by calendar year).
"""
import numpy as np
import pandas as pd

NAMES = pd.read_csv("outputs/v4_index/dashboard/brand_momentum_current.csv")[["brand"]]
t = pd.read_csv("data/processed/google_trends_3yr_raw.csv", parse_dates=["week"]).set_index("week")
title = {b.upper(): b for b in NAMES.brand}
m = t.resample("MS").mean()
zero = (t == 0).mean()
rows = []
for b in t.columns:
    s = m[b]
    yrs = [s["2023-12-01":"2024-11-30"], s["2024-12-01":"2025-11-30"], s["2025-12-01":"2026-11-30"]]
    prof = [(y / y.mean()).values for y in yrs if y.mean() > 0]
    corr = np.nanmean([np.corrcoef(prof[i], prof[j])[0, 1] for i in range(3) for j in range(i + 1, 3)])
    lift = lambda a, b2, c, d: s[a:b2].mean() and s[c:d].mean() / s[a:b2].mean() - 1
    l24, l25 = lift("2024-09-01", "2024-10-31", "2024-11-01", "2024-12-31"), lift("2025-09-01", "2025-10-31", "2025-11-01", "2025-12-31")
    n26 = lift("2026-09-01", "2026-10-31", "2026-11-01", "2026-11-30")
    if zero[b] > 0.25:
        kind = "Too sparse to tell"
    elif corr >= 0.55 and min(l24, l25) >= 0.3:
        kind = "Strong gifting season"
    elif corr >= 0.55:
        kind = "Regular yearly pattern"
    elif max(l24, l25) >= 0.05 and min(l24, l25) > 0 and s["2024-01-01":"2025-12-31"].groupby(s["2024-01-01":"2025-12-31"].index.year).idxmax().map(lambda d: d.month).isin([11, 12]).all():
        kind = "Mild November lift"
    else:
        kind = "No clear season"
    flag = ""
    if min(l24, l25) > 0.05 and n26 < -0.15:
        flag = "falling in a month that usually rises"
    rows.append(dict(brand=title[b], season_type=kind, pattern_similarity=round(corr, 2),
                     novdec_lift_2024_pct=round(l24 * 100), novdec_lift_2025_pct=round(l25 * 100),
                     nov_2026_vs_sepoct_pct=round(n26 * 100), note=flag))
r = pd.DataFrame(rows).sort_values("pattern_similarity", ascending=False)
r.to_csv("outputs/v4_index/seasonality.csv", index=False)
print(r.to_string(index=False))
w = t.stack().rename("google_trends").reset_index().rename(columns={"level_1": "brand"})
w["brand"] = w["brand"].map(title)
w["year"] = w["week"].dt.year
w = w[w.year >= 2024]
w["week"] = w["week"].dt.strftime("%Y-%m-%d")
w = w.merge(r[["brand", "season_type"]], on="brand")
w[["brand", "year", "week", "google_trends", "season_type"]].to_csv("outputs/v4_index/dashboard/season_weekly.csv", index=False)
print(len(w))
