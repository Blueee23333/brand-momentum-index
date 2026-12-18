#!/bin/bash
# Brand Momentum v4: run the forecasting models on a Mac (no Colab needed).
# Usage (in Terminal, from this ppt_part folder):  bash run_on_mac.sh
set -e
cd "$(dirname "$0")"
echo "== 1/4 Python environment"
if command -v conda >/dev/null 2>&1; then
  eval "$(conda shell.bash hook)"
  conda env list | grep -q "^bm4 " || conda create -y -q -n bm4 python=3.11
  conda activate bm4
else
  PY=$(command -v python3.12 || command -v python3.11 || command -v python3.10 || true)
  if [ -z "$PY" ]; then echo "Need Python 3.10+ (install Anaconda or python.org Python)"; exit 1; fi
  [ -d .venv ] || "$PY" -m venv .venv
  source .venv/bin/activate
fi
python --version
echo "== 2/4 Installing packages (first time only, about 5-15 minutes)"
python -m pip install -q --upgrade pip
python -m pip install -q pandas numpy scipy scikit-learn pyarrow statsmodels prophet torch "chronos-forecasting>=2.0"
mkdir -p outputs/v4_models/logs
echo "== 3/4 8-week models (main run, about 15-30 minutes)"
python -m src.run_momentum_v2 --with chronos sarimax lstm prophet --horizons 8 --output-dir outputs/v4_models/h8 2>&1 | tee outputs/v4_models/logs/h8.log | grep -E "^==|Done|Error|error" || true
echo "== 4/4 4- and 12-week models (for the model comparison chart)"
python -m src.run_momentum_v2 --with chronos sarimax lstm prophet --horizons 4 12 --output-dir outputs/v4_models/h4_h12 2>&1 | tee outputs/v4_models/logs/h4_h12.log | grep -E "^==|Done|Error|error" || true
echo ""
echo "DONE. Results are in outputs/v4_models/"
