#!/bin/bash
# OrchestrLM local setup. Run from any directory.

set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_DIR="${PROJECT_ROOT}/venv"
PYTHON_BIN="${PYTHON_BIN:-python3}"

"${PYTHON_BIN}" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' || {
  echo "Python 3.10+ is required."
  exit 1
}

if [[ ! -d "${VENV_DIR}" ]]; then
  "${PYTHON_BIN}" -m venv "${VENV_DIR}"
fi

"${VENV_DIR}/bin/python" -m pip install --upgrade pip
"${VENV_DIR}/bin/python" -m pip install -e "${PROJECT_ROOT}"

if [[ ! -f "${PROJECT_ROOT}/nexus_config.json" ]]; then
  cp "${PROJECT_ROOT}/config/nexus_config.example.json" "${PROJECT_ROOT}/nexus_config.json"
fi
chmod 600 "${PROJECT_ROOT}/nexus_config.json"

if [[ ! -f "${PROJECT_ROOT}/.env" ]]; then
  cp "${PROJECT_ROOT}/.env.example" "${PROJECT_ROOT}/.env"
  chmod 600 "${PROJECT_ROOT}/.env"
fi

printf '%s\n' \
  "Setup complete." \
  "Start: ${VENV_DIR}/bin/python -m nexus.server" \
  "UI: http://127.0.0.1:8003" \
  "API: http://127.0.0.1:8003/v1"
