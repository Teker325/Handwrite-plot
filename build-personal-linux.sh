#!/usr/bin/env bash
# Builds the personal Linux edition: public Linux app + personal/fonts seeded
# into resources/Handwrite-server/data/fonts.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

VERSION="1.0.4"
APP_SRC="$ROOT/dist-electron/Handwrite-plot-linux-x64"
RELEASE_ROOT="$ROOT/release-personal-linux"
APP_DIR="$RELEASE_ROOT/Handwrite-plot-linux-x64"
PACK_FILE="$ROOT/personal/pack.json"
FONT_SRC="$ROOT/personal/fonts"

if [[ ! -x "$APP_SRC/Handwrite-plot" ]]; then
  echo "Public Linux build not found. Run ./build-linux.sh first." >&2
  exit 1
fi
if [[ ! -f "$PACK_FILE" ]]; then
  echo "personal/pack.json not found." >&2
  exit 1
fi

rm -rf "$RELEASE_ROOT"
mkdir -p "$RELEASE_ROOT"
cp -a "$APP_SRC" "$APP_DIR"

DATA_FONTS="$APP_DIR/resources/Handwrite-server/data/fonts"
rm -rf "$DATA_FONTS"
mkdir -p "$DATA_FONTS"
printf '{"edition":"personal"}\n' > "$APP_DIR/resources/Handwrite-server/data/edition.json"

python3 - "$PACK_FILE" "$FONT_SRC" "$DATA_FONTS" <<'PY'
import json, os, shutil, sys
pack_file, font_src, dst_dir = sys.argv[1], sys.argv[2], sys.argv[3]
with open(pack_file, encoding="utf-8") as fh:
    pack = json.load(fh)
for item in pack:
    src = os.path.join(font_src, item["file"])
    if not os.path.isfile(src):
        raise SystemExit(f"Missing personal font: {src}")
    fid = item["id"]
    shutil.copy2(src, os.path.join(dst_dir, fid + ".svg"))
    var_src = os.path.splitext(src)[0] + ".variants.json"
    if os.path.isfile(var_src):
        shutil.copy2(var_src, os.path.join(dst_dir, fid + ".variants.json"))
    meta = {"name": item["name"], "desc": item["desc"], "tag": item["tag"]}
    with open(os.path.join(dst_dir, fid + ".json"), "w", encoding="utf-8") as mf:
        json.dump(meta, mf, ensure_ascii=False, separators=(",", ":"))
PY

PORTABLE="$ROOT/Handwrite-plot-personal-${VERSION}-linux-x64.tar.gz"
rm -f "$PORTABLE"
tar -C "$RELEASE_ROOT" -czf "$PORTABLE" "Handwrite-plot-linux-x64"
echo "Personal Linux portable: $PORTABLE"
