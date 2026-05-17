#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_NAME="${AUTOTRADING_CONDA_ENV:-autotrading}"

if command -v conda >/dev/null 2>&1; then
  CONDA_BIN="conda"
elif [ -x "/opt/miniconda3/bin/conda" ]; then
  CONDA_BIN="/opt/miniconda3/bin/conda"
else
  echo "conda is required. Install Miniconda or ensure conda is on PATH." >&2
  exit 1
fi

if "$CONDA_BIN" env list | awk '{print $1}' | grep -qx "$ENV_NAME"; then
  "$CONDA_BIN" env update -n "$ENV_NAME" -f "$ROOT_DIR/environment.yml" --prune
else
  "$CONDA_BIN" env create -n "$ENV_NAME" -f "$ROOT_DIR/environment.yml"
fi

"$CONDA_BIN" run --no-capture-output -n "$ENV_NAME" \
  python -m pip install -e "$ROOT_DIR[dev,ctp]" -e "$ROOT_DIR/TradingAgents"

echo "Conda environment ready: $ENV_NAME"
