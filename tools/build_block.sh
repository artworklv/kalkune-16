#!/usr/bin/env bash
# Builds one block of data/detail/blocks.json: the ground of its tiles, the check (stops at a fault), the GLBs, the pack.
#   tools/build_block.sh z1-h01 [--render DIR]
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"
read -r TILES HOUSES < <(python3 - "$1" <<'PY'
import json, sys
b = next(b for b in json.load(open('data/detail/blocks.json'))['blocks'] if b['id'] == sys.argv[1])
print(';'.join(f'{i},{j}' for i, j in b['tiles']), ','.join(map(str, b['houses'])) or '-')
PY
)
shift
PICK=(); [ "$HOUSES" = - ] || PICK=(--houses "$HOUSES")
bun tools/town_ground.mjs ${TILES//;/ }
LOG=$(mktemp)
blender -b --factory-startup --python-exit-code 1 -P tools/check_detail.py -- --tiles "$TILES" "${PICK[@]}" >"$LOG" 2>&1 || { tail -60 "$LOG"; exit 1; }
grep -E '^(coplanar|degenerate|normals|gaps|uv|outside|street|doors|rooms|check_detail)' "$LOG"
grep -q '^check_detail: 0 faults' "$LOG" || exit 1
blender -b --factory-startup --python-exit-code 1 -P blender/build_detail.py -- --tiles "$TILES" "${PICK[@]}" "$@" >"$LOG" 2>&1 || { tail -60 "$LOG"; exit 1; }
grep -E '^tile ' "$LOG"
tools/pack_detail.sh | tail -n 1
