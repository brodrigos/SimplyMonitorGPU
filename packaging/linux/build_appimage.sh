#!/usr/bin/env bash
# Gera o AppImage do SimplyMonitorGPU a partir do binário do PyInstaller.
#
# Uso:
#   ./packaging/linux/build_appimage.sh <binario> <versao> [saida]
#
# Exemplo:
#   ./packaging/linux/build_appimage.sh dist/SimplyMonitorGPU-Linux-1.0.7 1.0.7 dist
#
# Saída: <saida>/SimplyMonitorGPU-<versao>-x86_64.AppImage
#
# Requisitos: appimagetool no PATH, em $APPIMAGETOOL ou baixado do GitHub na
# hora (precisa de internet nesse caso). O binário já leva Tk e bibliotecas X
# embutidos; o AppImage acrescenta AppRun, ícone e entrada .desktop.

set -euo pipefail

ROOT=$(cd -- "$(dirname -- "$0")/../.." && pwd)
APP_NAME=SimplyMonitorGPU

if [ "$#" -lt 2 ]; then
  sed -n '2,13p' "$0"
  exit 2
fi

BINARY=$1
VERSION=$2
OUT_DIR=${3:-"$ROOT/dist"}

if [ ! -x "$BINARY" ]; then
  echo "erro: binário não encontrado ou sem permissão de execução: $BINARY" >&2
  exit 1
fi
if [ ! -f "$ROOT/assets/icon.png" ]; then
  echo "erro: ícone não encontrado: $ROOT/assets/icon.png" >&2
  exit 1
fi

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

APPDIR="$WORK/$APP_NAME.AppDir"
DESKTOP="$APPDIR/usr/share/applications/simplymonitorgpu.desktop"
ICON="$APPDIR/usr/share/icons/hicolor/1024x1024/apps/simplymonitorgpu.png"

mkdir -p "$APPDIR/usr/bin" "$(dirname "$DESKTOP")" "$(dirname "$ICON")"
install -m755 "$BINARY" "$APPDIR/usr/bin/simplymonitorgpu"
cp "$ROOT/assets/icon.png" "$ICON"

cat > "$DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=SimplyMonitorGPU
Comment=Overlay de CPU, RAM, GPU, VRAM e discos
Exec=simplymonitorgpu
Icon=simplymonitorgpu
Terminal=false
Categories=System;Monitor;
Keywords=overlay;gpu;cpu;ram;
X-AppImage-Version=$VERSION
EOF

ln -s usr/share/applications/simplymonitorgpu.desktop "$APPDIR/simplymonitorgpu.desktop"
ln -s usr/share/icons/hicolor/1024x1024/apps/simplymonitorgpu.png "$APPDIR/simplymonitorgpu.png"
ln -s simplymonitorgpu.png "$APPDIR/.DirIcon"

cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
# AppRun do SimplyMonitorGPU: só repassa os argumentos ao binário empacotado.
# O Tk é X11; em Wayland o app roda pelo XWayland (precisa de DISPLAY).
HERE=$(dirname "$(readlink -f "$0")")
exec "$HERE/usr/bin/simplymonitorgpu" "$@"
EOF
chmod 755 "$APPDIR/AppRun"

APPIMAGETOOL=${APPIMAGETOOL:-}
if [ -z "$APPIMAGETOOL" ]; then
  if command -v appimagetool >/dev/null 2>&1; then
    APPIMAGETOOL=$(command -v appimagetool)
  else
    APPIMAGETOOL="$WORK/appimagetool"
    echo "baixando appimagetool..."
    curl -fsSL -o "$APPIMAGETOOL" \
      "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-$(uname -m).AppImage"
    chmod +x "$APPIMAGETOOL"
  fi
fi

OUT_NAME="$APP_NAME-$VERSION-$(uname -m).AppImage"
mkdir -p "$OUT_DIR"
rm -f "$OUT_DIR/$OUT_NAME"

# O appimagetool oficial também é um AppImage; sem FUSE 2 ele se extrai sozinho.
APPIMAGE_EXTRACT_AND_RUN=1 ARCH=$(uname -m) "$APPIMAGETOOL" --no-appstream \
  "$APPDIR" "$OUT_DIR/$OUT_NAME"

echo "$OUT_DIR/$OUT_NAME"
