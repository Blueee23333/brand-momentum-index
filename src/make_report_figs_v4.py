"""Report figures (v4): fig1 momentum now, fig2 model vs baseline, fig3 back-test."""
import shutil
from pathlib import Path

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["DejaVu Sans", "Arial", "Helvetica Neue"],
                     "font.size": 11, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.edgecolor": "#9A9A9A", "savefig.dpi": 200})
GREEN, RED, GREY, TEAL, INK = "#2E7D4F", "#B23A3A", "#8A8A8A", "#1E9BAE", "#1A1A1A"
D = Path("outputs/v4_index/dashboard")
OUT = Path("outputs/v4_index/report_figs")
OUT.mkdir(parents=True, exist_ok=True)
cur = pd.read_csv(D / "brand_momentum_current.csv").sort_values("index_now")
col = lambda a: GREEN if a == "Gaining traction" else RED if a == "Losing momentum" else GREY

# fig1: all 30 brands, now vs 4 weeks ago, with the two scores and the 8-week outlook
fig, ax = plt.subplots(figsize=(9, 9.2))
ax.axvspan(45, 55, color="#ECECEC", zorder=0)
for i, (_, r) in enumerate(cur.iterrows()):
    c = col(r.alert)
    ax.plot([r.index_4w_ago, r.index_now], [i, i], color=c, lw=2, zorder=2)
    ax.scatter(r.index_4w_ago, i, s=28, facecolor="white", edgecolor=c, lw=1.4, zorder=3)
    ax.scatter(r.index_now, i, s=42, color=c, zorder=4)
    sc = lambda v: GREEN if v >= 55 else RED if v <= 45 else INK
    ax.text(104, i, f"{r.google_trends_score:.0f}", va="center", ha="center", fontsize=10, color=sc(r.google_trends_score))
    ax.text(114, i, f"{r.instagram_score:.0f}", va="center", ha="center", fontsize=10, color=sc(r.instagram_score))
    o = r.forecast_8w
    ax.text(122, i, "▲ rise" if o == "Expected to rise" else "▼ fall" if o == "Expected to fall" else "·",
            va="center", fontsize=10, color=GREEN if o == "Expected to rise" else RED if o == "Expected to fall" else GREY)
labels = [b + (" *" if c == "low" else "") for b, c in zip(cur.brand, cur.confidence)]
ax.set_yticks(range(len(cur))); ax.set_yticklabels(labels, fontsize=10)
for t, (_, r) in zip(ax.get_yticklabels(), cur.iterrows()):
    if r.alert != "Stable / mixed":
        t.set_color(col(r.alert)); t.set_fontweight("bold")
ax.set_xlim(0, 130); ax.set_xticks([0, 25, 50, 75, 100]); ax.tick_params(left=False); ax.spines["left"].set_visible(False)
top = len(cur) - .2
for x, t in [(104, "Google\nTrends"), (114, "Insta-\ngram"), (124, "8-week\noutlook")]:
    ax.text(x, top + .9, t, ha="center", va="bottom", fontsize=9, color="#555")
ax.set_ylim(-.8, len(cur) + 1.2)
ax.set_xlabel("Momentum index   (○ 25 Oct 2026   ● 22 Nov 2026;  grey band = typical week 45–55;  * = low confidence)", fontsize=9.5)
fig.savefig(OUT / "fig1.png", bbox_inches="tight"); plt.close(fig)

# fig2: gain over the "recent trend continues" baseline, with 95% bootstrap CI
b = pd.concat([pd.read_csv("outputs/v4_models/h8/bootstrap_tests.csv"), pd.read_csv("outputs/v4_models/h4_h12/bootstrap_tests.csv")])
b = b[(b.metric == "spearman") & (b.vs == "MomentumContinuation") & b.model.isin(["Chronos2", "SARIMAX", "LSTM", "Prophet", "PCAIndex", "SeasonalNaive"])]
names = {"Chronos2": "Chronos-2", "SARIMAX": "SARIMAX", "LSTM": "LSTM", "Prophet": "Prophet", "PCAIndex": "PCA index", "SeasonalNaive": "Same as last year"}
order = list(names)
fig, axs = plt.subplots(1, 2, figsize=(10, 6.2), sharey=True)
for ax, scheme, title in [(axs[0], "80/20 split", "80/20 test (Apr–Nov 2026)"), (axs[1], "52-week holdout (TA check)", "52-week check (Nov 2025–Nov 2026)")]:
    ys, labs = [], []
    y = 0
    for h in [4, 8, 12]:
        for m in order:
            r = b[(b.scheme == scheme) & (b.horizon == h) & (b.model == m)].iloc[0]
            c = TEAL if m == "Chronos2" else INK
            sig = r.ci_low > 0
            ax.plot([r.ci_low, r.ci_high], [y, y], color=c, lw=1.6)
            ax.scatter(r["diff"], y, s=40, color=c if sig else "white", edgecolor=c, lw=1.4, zorder=3)
            ys.append(y); labs.append(f"{h} wk · {names[m]}")
            y += 1
        y += .8
    ax.axvline(0, color="#555", lw=1)
    ax.set_title(title, fontsize=11, loc="left", fontweight="bold")
    ax.set_xlabel("Spearman gain over baseline\n(recent trend continues)")
axs[0].set_yticks(ys); axs[0].set_yticklabels(labs, fontsize=9); axs[0].invert_yaxis()
for t in axs[0].get_yticklabels():
    if "Chronos" in t.get_text():
        t.set_color(TEAL); t.set_fontweight("bold")
fig.tight_layout(); fig.savefig(OUT / "fig2.png", bbox_inches="tight"); plt.close(fig)

shutil.copy("outputs/v4_index/slide_charts/backtest.png", OUT / "fig3.png")
print("ok")
