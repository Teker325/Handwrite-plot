#!/usr/bin/env bash
# Builds Handwrite-plot for Linux x86_64:
#   1. PyInstaller Python sidecar (dist-server/Handwrite-server)
#   2. Electron Linux x64 app (dist-electron/Handwrite-plot-linux-x64)
#   3. Portable tar.gz (Handwrite-plot-1.0.3-linux-x64.tar.gz)
#   4. Debian/Ubuntu package (installer/Handwrite-plot-1.0.3-amd64.deb)
#   5. Optional AppImage (Handwrite-plot-1.0.3-x86_64.AppImage) when appimagetool is available
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

VERSION="1.0.3"
PY=""
for cand in "${HANDWRITE_PYTHON:-}" "$ROOT/.venv/bin/python3" "$ROOT/.venv/bin/python" "$(dirname "$ROOT")/.venv/bin/python3"; do
  if [[ -n "$cand" && -x "$cand" ]]; then
    PY="$cand"
    break
  fi
done
if [[ -z "$PY" ]]; then
  PY="$(command -v python3 || command -v python)"
fi

LIBS="$(dirname "$ROOT")/.pylibs"
if [[ -d "$LIBS" ]]; then
  export PYTHONPATH="$LIBS${PYTHONPATH:+:$PYTHONPATH}"
fi
export PYTHONIOENCODING="utf-8"
unset ELECTRON_RUN_AS_NODE || true

echo "==> [1/5] Building Python sidecar with $PY"
"$PY" -m PyInstaller --noconfirm --clean --distpath dist-server Handwrite-server.spec

SERVER_DIR="$ROOT/dist-server/Handwrite-server"
chmod +x "$SERVER_DIR/Handwrite-server"
rm -rf "$SERVER_DIR/data" "$SERVER_DIR/boot.log"
mkdir -p "$SERVER_DIR/data"
: > "$SERVER_DIR/data/.keep"

echo "==> [2/5] Packaging Electron Linux x64 app"
pushd "$ROOT/electron" >/dev/null
if [[ ! -x "node_modules/electron/dist/electron" ]]; then
  npm install --no-audit --no-fund
  if [[ ! -x "node_modules/electron/dist/electron" && -f "node_modules/electron/install.js" ]]; then
    node "node_modules/electron/install.js"
  fi
fi
rm -rf "../dist-electron"
./node_modules/.bin/electron-packager . Handwrite-plot \
  --platform=linux --arch=x64 --out=../dist-electron --overwrite \
  --icon=../assets/app.png --extra-resource=../dist-server/Handwrite-server --asar
popd >/dev/null

APP_DIR="$ROOT/dist-electron/Handwrite-plot-linux-x64"
chmod -R a+rX "$APP_DIR"
chmod 0755 "$APP_DIR" "$APP_DIR/Handwrite-plot" "$APP_DIR/resources/Handwrite-server/Handwrite-server"

# Add a sandbox-safe launcher script for Ubuntu 24.04+ / portable folders where
# chrome-sandbox is not root-owned SUID 4755.
cat > "$APP_DIR/run-handwrite-plot.sh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXTRA=()
SANDBOX="$HERE/chrome-sandbox"
if [[ ! -u "$SANDBOX" ]] || [[ "$(stat -c '%u' "$SANDBOX" 2>/dev/null || echo 1)" != "0" ]]; then
  EXTRA+=(--no-sandbox)
elif [[ "$(cat /proc/sys/kernel/apparmor_restrict_unprivileged_userns 2>/dev/null || echo 0)" == "1" ]]; then
  EXTRA+=(--no-sandbox)
fi
exec "$HERE/Handwrite-plot" "${EXTRA[@]}" "$@"
EOF
chmod +x "$APP_DIR/run-handwrite-plot.sh"

echo "==> [3/5] Creating portable archive"
PORTABLE="$ROOT/Handwrite-plot-${VERSION}-linux-x64.tar.gz"
rm -f "$PORTABLE"
tar -C "$ROOT/dist-electron" -czf "$PORTABLE" "Handwrite-plot-linux-x64"
echo "Portable: $PORTABLE"

echo "==> [4/5] Building .deb package"
mkdir -p "$ROOT/installer"
if command -v dpkg-deb >/dev/null 2>&1; then
  DEB_STAGE="$ROOT/build/deb-stage"
  rm -rf "$DEB_STAGE"
  mkdir -p "$DEB_STAGE/DEBIAN" \
           "$DEB_STAGE/opt/Handwrite-plot" \
           "$DEB_STAGE/usr/bin" \
           "$DEB_STAGE/usr/share/applications" \
           "$DEB_STAGE/usr/share/icons/hicolor/256x256/apps"

  cp -a "$APP_DIR/." "$DEB_STAGE/opt/Handwrite-plot/"
  cp "$ROOT/assets/app.png" "$DEB_STAGE/usr/share/icons/hicolor/256x256/apps/handwrite-plot.png"

  cat > "$DEB_STAGE/usr/bin/handwrite-plot" <<'EOF'
#!/usr/bin/env bash
exec /opt/Handwrite-plot/run-handwrite-plot.sh "$@"
EOF
  chmod 0755 "$DEB_STAGE/usr/bin/handwrite-plot"

  cat > "$DEB_STAGE/usr/share/applications/handwrite-plot.desktop" <<EOF
[Desktop Entry]
Name=Handwrite-plot
Comment=DOCX/PDF to handwritten pages for a pen plotter
Comment[ru]=Рукописные листы из DOCX/PDF для перьевого плоттера
Exec=/usr/bin/handwrite-plot %U
Icon=handwrite-plot
Terminal=false
Type=Application
Categories=Office;VectorGraphics;
StartupWMClass=Handwrite-plot
EOF

  INSTALLED_KB="$(du -sk "$DEB_STAGE/opt/Handwrite-plot" | awk '{print $1}')"
  cat > "$DEB_STAGE/DEBIAN/control" <<EOF
Package: handwrite-plot
Version: ${VERSION}
Section: graphics
Priority: optional
Architecture: amd64
Installed-Size: ${INSTALLED_KB}
Maintainer: Handwrite-plot <https://github.com/Teker325/Handwrite-plot>
Depends: libgtk-3-0 | libgtk-3-0t64, libnss3, libxss1, libxtst6 | libxtst6t64, xdg-utils, libatspi2.0-0 | libatspi2.0-0t64, libasound2 | libasound2t64, libgbm1, libdrm2
Description: Turn DOCX and PDF documents into handwritten pages for a pen plotter
 Local desktop application (Electron + Python engine) that lays out DOCX/PDF
 text onto ruled sheets using single-line SVG handwriting fonts and exports
 SVG, G-code, PDF and ZIP archives.
EOF

  DEB_OUT="$ROOT/installer/Handwrite-plot-${VERSION}-amd64.deb"
  rm -f "$DEB_OUT"
  dpkg-deb --build --root-owner-group -Zxz "$DEB_STAGE" "$DEB_OUT"
  rm -rf "$DEB_STAGE"
  echo "Debian package: $DEB_OUT"
else
  echo "dpkg-deb not found; skipping .deb build."
fi

echo "==> [5/5] Building AppImage (if appimagetool is available)"
APPIMAGETOOL=""
if command -v appimagetool >/dev/null 2>&1; then
  APPIMAGETOOL="$(command -v appimagetool)"
elif [[ -x "$ROOT/build/appimagetool-x86_64.AppImage" ]]; then
  APPIMAGETOOL="$ROOT/build/appimagetool-x86_64.AppImage"
fi

if [[ -n "$APPIMAGETOOL" ]]; then
  APPDIR="$ROOT/build/Handwrite-plot.AppDir"
  rm -rf "$APPDIR"
  mkdir -p "$APPDIR"
  cp -a "$APP_DIR/." "$APPDIR/"
  cp "$ROOT/assets/app.png" "$APPDIR/handwrite-plot.png"
  ln -sf "handwrite-plot.png" "$APPDIR/.DirIcon"

  cat > "$APPDIR/AppRun" <<'EOF'
#!/usr/bin/env bash
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec "$HERE/run-handwrite-plot.sh" "$@"
EOF
  chmod 0755 "$APPDIR/AppRun"
  chmod -R a+rX "$APPDIR"
  chmod 0755 "$APPDIR"

  cat > "$APPDIR/handwrite-plot.desktop" <<'EOF'
[Desktop Entry]
Name=Handwrite-plot
Comment=DOCX/PDF to handwritten pages for a pen plotter
Comment[ru]=Рукописные листы из DOCX/PDF для перьевого плоттера
Exec=AppRun %U
Icon=handwrite-plot
Terminal=false
Type=Application
Categories=Office;VectorGraphics;
StartupWMClass=Handwrite-plot
EOF

  APPIMAGE_OUT="$ROOT/Handwrite-plot-${VERSION}-x86_64.AppImage"
  rm -f "$APPIMAGE_OUT"
  ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$APPIMAGETOOL" "$APPDIR" "$APPIMAGE_OUT"
  chmod +x "$APPIMAGE_OUT"
  rm -rf "$APPDIR"
  echo "AppImage: $APPIMAGE_OUT"
else
  echo "appimagetool not found; skipping AppImage."
fi
