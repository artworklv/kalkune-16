#!/bin/sh
# Installs the MPFB2 extension and the MakeHuman system assets (CC0) into the Blender profile of this project
# (.blender-user/). The Blender profile of the owner (~/Library/Application Support/Blender) stays unchanged.
# Run tools/fetch_assets.py first. The build of the characters (blender/build_chars.py) needs this profile.
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
B=${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}
export BLENDER_USER_RESOURCES="$ROOT/.blender-user"
mkdir -p "$BLENDER_USER_RESOURCES"
"$B" -b --factory-startup --command extension install-file --repo user_default --enable \
    "$ROOT/data/mpfb/add-on-mpfb-v2.0.18.zip"
"$B" -b --python "$ROOT/tools/mpfb_assets.py"
