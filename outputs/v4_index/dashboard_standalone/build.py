"""Rebuild the standalone zero-server HTML dashboard from outputs/v4_index/dashboard/*.csv."""
from __future__ import annotations

import json
import pathlib
import re
import shutil

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SRC = ROOT / "outputs" / "v4_index" / "dashboard_page"
DATA = ROOT / "outputs" / "v4_index" / "dashboard"
OUT_HTML = HERE / "index.html"
MIRROR_HTML = ROOT / "dashboard" / "standalone" / "index.html"

IDS = {
    "current": "brand_momentum_current.csv",
    "weekly": "brand_momentum_weekly.csv",
    "models": "model_accuracy.csv",
    "backtest": "backtest_weekly.csv",
    "loadings": "pca_loadings.csv",
    "cusum": "cusum_shifts.csv",
    "season": "season_weekly.csv",
}


def _extract_d3() -> str:
    if OUT_HTML.exists():
        existing = OUT_HTML.read_text(encoding="utf-8")
        m = re.search(r"<script>(// https://d3js\.org.*?)</script>", existing, flags=re.S)
        if m:
            return m.group(1)
        m2 = re.search(r"<script>(!function\(t,e\)\{.*?d3.*?\})</script>", existing, flags=re.S)
        if m2:
            return m2.group(1)
    raise RuntimeError("Could not locate embedded D3 bundle in outputs/v4_index/dashboard_standalone/index.html")


def main() -> None:
    blob = {k: (DATA / v).read_text(encoding="utf-8") for k, v in IDS.items()}
    html = (SRC / "index.html").read_text(encoding="utf-8")
    css = (SRC / "style.css").read_text(encoding="utf-8") + (HERE / "extra.css").read_text(encoding="utf-8")
    d3 = _extract_d3()

    html = re.sub(r'<meta name="dash-[^>]*>\s*', "", html)
    html = html.replace('<link rel="stylesheet" href="style.css">', "")
    scripts = "".join(
        f"<script>{s}</script>\n"
        for s in [
            d3,
            "window.__BM_DATA__=" + json.dumps(blob).replace("</", "<\\/") + ";",
            (HERE / "shim.js").read_text(encoding="utf-8"),
            (SRC / "core.js").read_text(encoding="utf-8"),
            (SRC / "charts.js").read_text(encoding="utf-8"),
        ]
    )
    html = re.sub(
        r'<script src="core.js"></script>\s*<script src="charts.js"></script>',
        lambda _m: scripts,
        html,
    )
    head = (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>Brand Momentum Index · Lane Crawford Home & Lifestyle</title>"
        "<style>" + css + "</style></head><body>"
    )
    OUT_HTML.write_text(head + html + "</body></html>", encoding="utf-8")
    MIRROR_HTML.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(OUT_HTML, MIRROR_HTML)
    print(f"Rebuilt standalone HTML dashboard: {OUT_HTML} ({OUT_HTML.stat().st_size} bytes) -> {MIRROR_HTML}")


if __name__ == "__main__":
    main()
