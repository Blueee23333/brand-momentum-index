#!/usr/bin/env bash
set -e

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT_DIR"

export HF_HUB_DISABLE_XET=1

python3 src/sample_and_fetch_trends.py \
  --cooldown-seconds 1200 \
  --max-cooldowns 15

python3 src/map_brand_handles.py --suggest-handles

python3 -c "from sentence_transformers import SentenceTransformer; from transformers import AutoModel, AutoProcessor, AutoTokenizer; AutoTokenizer.from_pretrained('BAAI/bge-m3', revision='refs/pr/130'); AutoModel.from_pretrained('BAAI/bge-m3', revision='refs/pr/130', use_safetensors=True); SentenceTransformer('BAAI/bge-m3', revision='refs/pr/130', model_kwargs={'use_safetensors': True}); AutoProcessor.from_pretrained('google/siglip-base-patch16-224'); AutoModel.from_pretrained('google/siglip-base-patch16-224', use_safetensors=True)"

env_key_is_set() {
  if [ -n "$(printenv "$1")" ]; then
    return 0
  fi
  [ -f .env ] || return 1
  awk -F= -v key="$1" '
    {
      name = $1
      sub(/^[[:space:]]*export[[:space:]]+/, "", name)
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", name)
      if (name == key) {
        value = substr($0, index($0, "=") + 1)
        sub(/[[:space:]]+#.*/, "", value)
        gsub(/^[[:space:]]+|[[:space:]]+$/, "", value)
        gsub(/^["\047]|["\047]$/, "", value)
        lowered = tolower(value)
        if (value != "" && lowered !~ /^(your_|placeholder|changeme|replace_me|todo)/) found = 1
      }
    }
    END { exit !found }
  ' .env
}

token_ready=0
account_ready=0
manual_handle_ready=0
if env_key_is_set INSTAGRAM_ACCESS_TOKEN || env_key_is_set META_ACCESS_TOKEN; then
  token_ready=1
fi
if env_key_is_set IG_BUSINESS_ACCOUNT_ID || env_key_is_set IG_USER_ID; then
  account_ready=1
fi
if [ -f data/processed/brand_handles_30.csv ] && \
  python3 -c "import csv; f=open('data/processed/brand_handles_30.csv', newline='', encoding='utf-8'); raise SystemExit(0 if any(r.get('verified_status') == 'manually_verified' for r in csv.DictReader(f)) else 1)"; then
  manual_handle_ready=1
fi

if [ "$token_ready" -eq 1 ] && [ "$account_ready" -eq 1 ] && [ "$manual_handle_ready" -eq 1 ]; then
  python3 src/fetch_brand_social.py
  python3 src/extract_multimodal_features.py
else
  echo "Skipping social collection until handles are manually verified and token is set."
  exit 0
fi
