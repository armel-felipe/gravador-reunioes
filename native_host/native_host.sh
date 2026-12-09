#!/bin/bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="$ROOT_DIR/.venv/bin/python"
if [[ ! -x "$PYTHON" ]]; then
  echo ".venv/bin/python não encontrado — execute ./start.sh para preparar o ambiente Python 3.12." >&2
  exit 1
fi
PYTHON_VERSION="$("$PYTHON" --version 2>&1)"
if ! [[ "$PYTHON_VERSION" =~ ^Python[[:space:]]+3\.12(\.|$) ]]; then
  echo ".venv/bin/python usa ${PYTHON_VERSION:-uma versão desconhecida}; o host exige Python 3.12." >&2
  exit 1
fi
exec "$PYTHON" "$ROOT_DIR/native_host/server_control.py"
