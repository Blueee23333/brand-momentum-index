"""Reproduce every version 2 artifact with one command.

Usage (from the ``version 2`` folder):

    python -m src.run_all

The orchestrator runs, in order:

1. ``src.build_datasets``  -> governed merged panel + coverage table
2. ``src.bmi.pipeline``    -> audit, features, forecast, live, BMI
3. ``src.ablation``        -> two-brand weekly IG subset ablation
4. ``src.make_summary``    -> dashboard/report-ready summary tables

The legacy ``--step report`` is deliberately not run: the original narrative
predates the Instagram layer. The version 2 narrative lives in
``report/RESEARCH_REPORT.md``.

Nothing outside ``version 2/`` is written to.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run(module: str, *args: str) -> None:
    cmd = [sys.executable, "-m", module, *args]
    print(f"\n>>> {' '.join(cmd)}", flush=True)
    t0 = time.time()
    subprocess.run(cmd, cwd=ROOT, check=True)
    print(f"<<< {module} finished in {time.time() - t0:.1f}s", flush=True)


def main() -> None:
    t0 = time.time()
    print(f"Version 2 root: {ROOT}")
    _run("src.build_datasets")
    for step in ("audit", "features", "forecast", "live", "bmi"):
        _run("src.bmi.pipeline", "--step", step)
    _run("src.ablation")
    _run("src.make_summary")
    print(f"\nAll version 2 artifacts rebuilt in {time.time() - t0:.1f}s.")


if __name__ == "__main__":
    main()
