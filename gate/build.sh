#!/usr/bin/env bash
set -eu

cd "$(dirname "$0")/.."

LAKE=lake
if ! command -v lake > /dev/null 2>&1; then
    LAKE="$HOME/.elan/bin/lake"
fi

(cd lean && "$LAKE" build)

mkdir -p gate/bin
if [ -f lean/.lake/build/bin/validate.exe ]; then
    cp lean/.lake/build/bin/validate.exe gate/bin/validate.exe
else
    cp lean/.lake/build/bin/validate gate/bin/validate
fi
