#!/usr/bin/env bash
# Puts the tiles of the territory on the host vult: data/town/dist/<version>/ (tools/pack_town.sh) as a tar.gz through
# ssh into /opt/k16/remote-town.sh (deploy/remote-town.sh of the server repository), which installs them in
# /opt/k16/town/<version>/. The server container serves them at https://k16.70-34-221-126.sslip.io/town/<version>/.
# The owner runs it with their own ssh key (the deploy key of the workflow has a forced command).
#
# Once on the host (the owner): copy deploy/remote-town.sh of the server repository to /opt/k16/remote-town.sh,
# chmod 755 it, mkdir -p /opt/k16/town, take the docker-compose.yml with the volume /opt/k16/town:/town:ro and run
# `docker compose up -d`. Order of a release: this script (the new tiles online), then the server, then the client.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
HOST=${K16_HOST:-vult}        # the ssh alias of the host (root@70.34.221.126)
if [ "${1:-}" = "--help" ]; then sed -n 2,10p "$0"; exit 0; fi
v=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['version'])" "$ROOT/web/public/town_meta.json")
dir="$ROOT/data/town/dist/$v"
[ -d "$dir" ] || { echo "publish_town.sh: no $dir (run tools/pack_town.sh)" >&2; exit 1; }
echo "publish_town.sh: $v ($(ls "$dir" | wc -l | tr -d ' ') tiles, $(du -sh "$dir" | cut -f1)) -> $HOST"
tar -C "$dir" -cz . | ssh "$HOST" /opt/k16/remote-town.sh "$v"
echo "check: curl -I https://k16.70-34-221-126.sslip.io/town/$v/t_16_8.glb"
