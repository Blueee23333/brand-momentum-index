"""Slide charts for the v4 deck, built from outputs/v4_index/dashboard/*.csv.

Same look as src/make_slide_charts.py (v3), but every number is read from the
v4 outputs instead of being typed in.
"""
import json
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["DejaVu Sans", "Arial", "Helvetica Neue"],
                     "font.size": 15, "axes.edgecolor": "#9A9A9A",
                     "axes.linewidth": 0.8, "axes.spines.top": False, "axes.spines.right": False,
                     "xtick.color": "#555", "ytick.color": "#222", "axes.labelcolor": "#444",
                     "savefig.dpi": 200, "figure.facecolor": "none", "axes.facecolor": "none"})
INK, GREY, LIGHT, TEAL, GREEN, RED = "#1A1A1A", "#B5B5B5", "#E4E4E4", "#1E9BAE", "#2E7D4F", "#B23A3A"
D = Path("outputs/v4_index/dashboard")
OUT = Path("outputs/v4_index/slide_charts")
OUT.mkdir(parents=True, exist_ok=True)
cur = pd.read_csv(D / "brand_momentum_current.csv")
wk = pd.read_csv(D / "brand_momentum_weekly.csv", parse_dates=["week"])
load = pd.read_csv(D / "pca_loadings.csv")
acc = pd.read_csv(D / "model_accuracy.csv")
bt = pd.read_csv(D / "backtest_weekly.csv")
col = lambda a: GREEN if a == "Gaining traction" else RED if a == "Losing momentum" else "#8A8A8A"


def save(fig, name):
    fig.savefig(OUT / name, bbox_inches="tight", transparent=True)
    plt.close(fig)


# A PCA weights
fig, axs = plt.subplots(1, 2, figsize=(11, 3.6), sharex=True)
short = {"Level vs own last year": "Level vs own year", "4-week engagement momentum": "4-week engagement",
         "8-week engagement momentum": "8-week engagement", "8-week posting momentum": "8-week posting",
         "Engagement level vs own last year": "Engagement level"}
for ax, src, title, c in [(axs[0], "Google Trends", "GOOGLE TRENDS SCORE", INK), (axs[1], "Instagram", "INSTAGRAM SCORE", TEAL)]:
    g = load[load.source == src].iloc[::-1]
    labs = [short.get(s, s) for s in g.signal]
    ax.barh(labs, g.loading, color=c, height=.55)
    for i, v in enumerate(g.loading):
        ax.text(v + .015, i, f"{v:.2f}", va="center", fontsize=14, color=INK)
    ax.set_title(title, loc="left", fontsize=14, fontweight="bold", color=INK, pad=10)
    ax.set_xlim(0, .75); ax.xaxis.set_visible(False); ax.spines["bottom"].set_visible(False); ax.tick_params(left=False)
fig.tight_layout(w_pad=4); save(fig, "pca_weights.png")

# B dumbbell: flagged brands plus the top normal-confidence risers
flag = cur[cur.alert != "Stable / mixed"]
extra = cur[(cur.forecast_8w == "Expected to rise") & (cur.alert == "Stable / mixed") & (cur.confidence == "normal")].head(2)
d = pd.concat([flag, extra]).sort_values("index_now")
fig, ax = plt.subplots(figsize=(9.5, 6.2))
ax.axvspan(45, 55, color=LIGHT, zorder=0); ax.axvline(50, color="#8A8A8A", ls=(0, (3, 3)), lw=1)
for i, (_, r) in enumerate(d.iterrows()):
    c = col(r.alert)
    ax.plot([r.index_4w_ago, r.index_now], [i, i], color=c, lw=2.5, zorder=2)
    ax.scatter(r.index_4w_ago, i, s=55, facecolor="white", edgecolor=c, lw=1.8, zorder=3)
    ax.scatter(r.index_now, i, s=85, color=c, zorder=4)
    ax.text(101, i, f"{r.index_now:.0f}", va="center", fontsize=14, color=c, fontweight="bold")
ax.set_yticks(range(len(d))); ax.set_yticklabels(d.brand, fontsize=15)
ax.set_xlim(0, 100); ax.set_xticks([0, 25, 50, 75, 100]); ax.tick_params(left=False); ax.spines["left"].set_visible(False)
ax.text(50, len(d) - .2, "typical week", ha="center", fontsize=12, color="#666")
ax.set_xlabel("Momentum index   (○ four weeks ago   ● week of 22 Nov 2026)", fontsize=13)
save(fig, "index_now.png")

# C quadrant, all 30 brands; label flagged brands and the far-out ones
fig, ax = plt.subplots(figsize=(9, 6.6))
ax.axhline(50, color="#8A8A8A", lw=1); ax.axvline(50, color="#8A8A8A", lw=1)
x0, x1 = cur.google_trends_score.min() - 5, cur.google_trends_score.max() + 6
y0, y1 = cur.instagram_score.min() - 4, cur.instagram_score.max() + 4
ax.set_xlim(x0, x1); ax.set_ylim(y0, y1)
far = (cur.google_trends_score - 50).abs() + (cur.instagram_score - 50).abs()
show = set(cur[cur.alert != "Stable / mixed"].brand) | set(cur.loc[far.nlargest(6).index, "brand"]) | {"Jellycat", "Society Limonta", "Spextrum"}
placed = []
for _, r in cur.sort_values("alert").iterrows():
    hot, c = r.alert != "Stable / mixed", col(r.alert)
    ax.scatter(r.google_trends_score, r.instagram_score, s=120 if hot else 60, color=c, zorder=3, edgecolor="white", lw=1)
for _, r in cur[cur.brand.isin(show)].iterrows():
    x, y = r.google_trends_score, r.instagram_score
    for dx, dy, ha in [(1.2, 0, "left"), (-1.2, 0, "right"), (0, 1.8, "center"), (0, -1.8, "center"), (1.2, 1.4, "left"), (-1.2, -1.4, "right")]:
        tx, ty = x + dx, y + dy
        w = len(r.brand) * .62
        bx = tx if ha == "left" else tx - w if ha == "right" else tx - w / 2
        if bx < x0 or bx + w > x1:
            continue
        if any(abs(ty - py) < 1.5 and bx < px + pw and bx + w > px for px, py, pw in placed):
            continue
        placed.append((bx, ty, w))
        ax.text(tx, ty, r.brand, fontsize=12.5, ha=ha, va="center", color=col(r.alert) if r.alert != "Stable / mixed" else INK,
                fontweight="bold" if r.alert != "Stable / mixed" else "normal")
        break
kw = dict(fontsize=13, color="#666", fontweight="bold")
ax.text(x1 - .5, y1 - .5, "HOT ON BOTH", ha="right", va="top", **kw); ax.text(x0 + .5, y1 - .5, "INSTAGRAM-LED", va="top", **kw)
ax.text(x1 - .5, y0 + .5, "GOOGLE TRENDS-LED", ha="right", **kw); ax.text(x0 + .5, y0 + .5, "COOL ON BOTH", **kw)
ax.set_xlabel("Google Trends score (50 = typical week)"); ax.set_ylabel("Instagram score (50 = typical week)")
save(fig, "quadrant.png")

# D trajectories of the flagged brands with the biggest moves
sel = {"Borgo delle Tovaglie": GREEN, "Case": GREEN, "Bang & Olufsen": RED, "House of Capricorn": RED, "Tittot": RED}
wk = wk.sort_values("week")
wk["sm"] = wk.groupby("brand")["index"].transform(lambda s: s.rolling(3, min_periods=1).mean())
w = wk[wk.week >= wk.week.max() - pd.Timedelta(weeks=19)]
fig, ax = plt.subplots(figsize=(10, 5.6))
ax.axhspan(45, 55, color=LIGHT, zorder=0); ax.text(w.week.min(), 55.8, "typical week (45–55)", fontsize=11, color="#777")
ends = []
for b, c in sel.items():
    g = w[w.brand == b]; ax.plot(g.week, g.sm, color=c, lw=2.8, zorder=3); ends.append((g.sm.iloc[-1], b, c))
ends.sort(); pl = []
for v, b, c in ends:
    y = v
    for p in pl:
        if abs(y - p) < 4.2:
            y = p + 4.2
    pl.append(y)
    ax.text(w.week.max() + pd.Timedelta(days=4), y, b, color=c, fontsize=13, va="center", fontweight="bold")
ax.set_ylim(15, 85); ax.set_ylabel("Momentum index (3-week average)")
ax.xaxis.set_major_formatter(mdates.DateFormatter("%b")); ax.xaxis.set_major_locator(mdates.MonthLocator())
save(fig, "trajectories.png")

# E model bars, 8 weeks
order = ["Chronos-2", "LSTM", "SARIMAX", "PCA index (Google Trends)", "Prophet", "Baseline: same as last year", "Baseline: recent trend continues"]
names = ["Chronos-2", "LSTM", "SARIMAX", "PCA index", "Prophet", "Baseline:\nlast year", "Baseline:\nmomentum"]
h8 = acc[acc.horizon_weeks == 8].set_index(["model", "test"]).spearman
a = [h8[(m, "80/20 test")] for m in order]; b = [h8[(m, "52-week check")] for m in order]
x = np.arange(len(order)); fig, ax = plt.subplots(figsize=(11, 5.2))
ax.bar(x - .19, a, .36, color=[TEAL] + [INK] * 6, label="80/20 test (Apr–Nov 2026)")
ax.bar(x + .19, b, .36, color=["#8FD0DA"] + [GREY] * 6, label="52-week check (Nov 2025–Nov 2026)")
for xi, v in zip(x - .19, a):
    ax.text(xi, v + (.012 if v >= 0 else -.035), f"{v:.2f}".replace("-", "−"), ha="center", fontsize=12)
for xi, v in zip(x + .19, b):
    ax.text(xi, v + (.012 if v >= 0 else -.035), f"{v:.2f}".replace("-", "−"), ha="center", fontsize=12, color="#555")
ax.axhline(0, color="#555", lw=1); ax.set_xticks(x); ax.set_xticklabels(names, fontsize=13); ax.tick_params(bottom=False)
ax.set_ylabel("Ranking accuracy (Spearman)"); ax.set_ylim(-.22, .46)
ax.legend(frameon=False, fontsize=12, loc="upper right")
save(fig, "model_bars.png")

# F back-test
typ = lambda c: float(np.expm1(np.mean(np.log1p(bt[c] / 100))) * 100)
v = [typ("chronos2_top5_pct"), typ("chronos2_bottom5_pct"), typ("baseline_top5_pct"), typ("baseline_bottom5_pct")]
allb = typ("all_brands_pct")
lab = ["Chronos-2\nexpected to rise", "Chronos-2\nexpected to fall", "Baseline\nexpected to rise", "Baseline\nexpected to fall"]
fig, ax = plt.subplots(figsize=(9, 5.2)); y = np.arange(4)[::-1]
ax.barh(y, v, color=[TEAL, TEAL, GREY, GREY], height=.55); ax.axvline(0, color="#555", lw=1)
ax.axvline(allb, color="#777", ls=(0, (4, 3)), lw=1.2)
ax.text(allb, 3.55, f"All 30 brands  {allb:+.1f}%".replace("-", "−"), ha="center", fontsize=12, color="#555")
for yi, val in zip(y, v):
    ax.text(val + (.8 if val >= 0 else -.8), yi, f"{val:+.1f}%".replace("-", "−"), va="center",
            ha="left" if val >= 0 else "right", fontsize=14, fontweight="bold")
ax.set_yticks(y); ax.set_yticklabels(lab, fontsize=13); ax.set_xlim(min(v) - 8, max(8, max(v) + 6))
ax.tick_params(left=False); ax.spines["left"].set_visible(False)
ax.set_xlabel("Actual change in Google Trends over the next 8 weeks")
ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda t, _: f"{t:.0f}%".replace("-", "−")))
save(fig, "backtest.png")
print(json.dumps({"backtest": [round(z, 1) for z in v], "all": round(allb, 1)}))
