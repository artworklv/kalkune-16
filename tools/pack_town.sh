#!/usr/bin/env bash
# Packs the GLBs of the territory (blender/build_town.py, data/glb/town/, not in git): town_parts.glb and town_far.glb
# into web/public/ (KTX2 textures, meshopt), and the tiles t_<i>_<j>.glb into data/town/dist/<version>/ (meshopt, no
# textures; the host vult serves them, tools/publish_town.sh). <version> = the first 10 hex digits of the SHA-1 of the
# SHA-1s of the tile files; it goes into web/public/town_meta.json.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
RAW="$ROOT/data/glb/town"
PUB="$ROOT/web/public"
DIST="$ROOT/data/town/dist"
GLTFPACK=${GLTFPACK:-$(command -v gltfpack || echo "$HOME/.local/bin/gltfpack")}
PACK_VERSION="gltfpack 1.3"
have=$("$GLTFPACK" -h 2>&1 | head -n 1 || true)
[ "$have" = "$PACK_VERSION" ] || { echo "pack_town.sh: need '$PACK_VERSION', found '$have' ($GLTFPACK)" >&2; exit 1; }
KEEP=(-kn -km -ke -kv -noq -cc -ce ext)
[ -f "$RAW/town_parts.glb" ] || { echo "pack_town.sh: missing $RAW/town_parts.glb (Blender -b -P blender/build_town.py -- --parts)" >&2; exit 1; }
[ -f "$RAW/town_far.glb" ] || { echo "pack_town.sh: missing $RAW/town_far.glb (Blender -b -P blender/build_town.py -- --far)" >&2; exit 1; }
"$GLTFPACK" -i "$RAW/town_parts.glb" -o "$PUB/town_parts.glb" "${KEEP[@]}" -tc -tp -tu normal,attrib
"$GLTFPACK" -i "$RAW/town_far.glb" -o "$PUB/town_far.glb" "${KEEP[@]}"
tiles=$(ls "$RAW"/t_*.glb 2>/dev/null | sort)
[ -n "$tiles" ] || { echo "pack_town.sh: no tiles in $RAW (Blender -b -P blender/build_town.py -- --tiles ...)" >&2; exit 1; }
version=$(for f in $tiles; do shasum -a 1 "$f" | cut -c1-40; done | shasum -a 1 | cut -c1-10)
out="$DIST/$version"
mkdir -p "$out"
n=0
for f in $tiles; do
  "$GLTFPACK" -i "$f" -o "$out/$(basename "$f")" "${KEEP[@]}" >/dev/null
  gzip -kf9 "$out/$(basename "$f")"      # the server serves t_<i>_<j>.glb.gz to a browser that accepts gzip (ServeDir precompressed_gzip)
  n=$((n + 1))
done
# the version into town_meta.json (written by build_town.py --far)
python3 - "$PUB/town_meta.json" "$version" <<'PY'
import json, sys
path, version = sys.argv[1], sys.argv[2]
meta = json.load(open(path, encoding='utf-8'))
meta['version'] = version
json.dump(meta, open(path, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
PY
echo "pack_town.sh: $n tiles -> $out ($(du -sh "$out" | cut -f1)), version $version in $PUB/town_meta.json"
