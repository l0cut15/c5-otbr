#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 c5-otbr contributors
# SPDX-License-Identifier: Apache-2.0
# Run idf.py on br/ in a clean environment: this repo's ESP-IDF (v6.0.2) and Python 3.12.
#   scripts/idf.sh install                     # once: IDF tools for esp32c5
#   scripts/idf.sh set-target esp32c5 build
#   PORT=$PORT_C5_BR scripts/idf.sh flash monitor
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY312="$(uv python find 3.12 2>/dev/null)" || { echo "run: uv python install 3.12" >&2; exit 1; }
exec env -i HOME="$HOME" USER="${USER:-}" LANG="${LANG:-C.UTF-8}" TERM="${TERM:-dumb}" \
    PATH="$(dirname "$PY312"):/usr/local/bin:/usr/bin:/bin" ROOT="$ROOT" PORT="${PORT:-}" bash -c '
set -e
cd "$ROOT"
if [ "${1:-}" = install ]; then exec ./esp-idf/install.sh esp32c5; fi
. ./esp-idf/export.sh > /dev/null
export IDF_CCACHE_ENABLE=1
args=(-C br)
[ -n "$PORT" ] && args+=(-p "$PORT")
exec idf.py "${args[@]}" "$@"
' bash "$@"
