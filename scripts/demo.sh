#!/usr/bin/env bash
# One email allowed and sent, one denied and logged. See scripts/demo.py.
#   bash scripts/demo.sh           real Claude and the Lean gate
#   bash scripts/demo.sh --fake    no API key needed
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -x .venv/Scripts/python.exe ]; then PY=.venv/Scripts/python.exe
elif [ -x .venv/bin/python ]; then PY=.venv/bin/python
else PY=python; fi

export DATABASE_URL="${DATABASE_URL:-postgresql://triage:triage@localhost:5432/triage}"
if [ -f gate/bin/validate ] || [ -f gate/bin/validate.exe ]; then
    export GATE_IMPL="${GATE_IMPL:-lean}"
else
    echo "gate/bin/validate not built (run: bash gate/build.sh); using the Python reference gate."
    export GATE_IMPL="${GATE_IMPL:-reference}"
fi
export PYTHONIOENCODING=utf-8

"$PY" scripts/demo.py "$@"
