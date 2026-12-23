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
# Requisitos: internet para baixar o appimagetool e o runtime nas versões fixas
# abaixo, a menos que APPIMAGETOOL e APPIMAGE_RUNTIME apontem para arquivos já
# baixados. O binário já leva Tk e bibliotecas X embutidos; o AppImage acrescenta
# AppRun, ícone e entrada .desktop.
#
# Versões fixas (não usam o canal 'continuous' do GitHub):
#   APPIMAGETOOL_VERSION=1.9.1
#   RUNTIME_VERSION=20251108

set -euo pipefail

ROOT=$(cd -- "$(dirname -- "$0")/../.." && pwd)
APP_NAME=SimplyMonitorGPU

# Versões fixas do appimagetool e do runtime tipo 2 usados no empacotamento.
APPIMAGETOOL_VERSION=1.9.1
RUNTIME_VERSION=20251108

if [ "$#" -lt 2 ]; then
  sed -n '2,10p' "$0"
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
ICON_SIZE=256
ICON="$APPDIR/usr/share/icons/hicolor/${ICON_SIZE}x${ICON_SIZE}/apps/simplymonitorgpu.png"

mkdir -p "$APPDIR/usr/bin" "$(dirname "$DESKTOP")" "$(dirname "$ICON")"
install -m755 "$BINARY" "$APPDIR/usr/bin/simplymonitorgpu"

# Um PNG por tamanho hicolor (16 a 512); sem assets/icons usa o icon.png 1024.
if ls "$ROOT"/assets/icons/icon-*.png >/dev/null 2>&1; then
  for file in "$ROOT"/assets/icons/icon-*.png; do
    size=$(basename "$file" .png)
    size=${size#icon-}
    dir="$APPDIR/usr/share/icons/hicolor/${size}x${size}/apps"
    mkdir -p "$dir"
    cp "$file" "$dir/simplymonitorgpu.png"
  done
fi
if [ ! -f "$ICON" ]; then
  mkdir -p "$(dirname "$ICON")"
  cp "$ROOT/assets/icon.png" "$ICON"
fi

cat > "$DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=SimplyMonitorGPU
Comment=Overlay de CPU, RAM, GPU, VRAM, rede, internet e discos
Exec=simplymonitorgpu
Icon=simplymonitorgpu
Terminal=false
Categories=System;Monitor;
Keywords=overlay;gpu;cpu;ram;
X-AppImage-Version=$VERSION
EOF

ln -s usr/share/applications/simplymonitorgpu.desktop "$APPDIR/simplymonitorgpu.desktop"
ln -s "usr/share/icons/hicolor/${ICON_SIZE}x${ICON_SIZE}/apps/simplymonitorgpu.png" "$APPDIR/simplymonitorgpu.png"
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
    echo "baixando appimagetool $APPIMAGETOOL_VERSION..."
    curl -fsSL -o "$APPIMAGETOOL" \
      "https://github.com/AppImage/appimagetool/releases/download/${APPIMAGETOOL_VERSION}/appimagetool-$(uname -m).AppImage"
    chmod +x "$APPIMAGETOOL"
  fi
fi

# Sem --runtime-file o appimagetool baixaria o runtime do canal 'continuous'.
RUNTIME=${APPIMAGE_RUNTIME:-}
if [ -z "$RUNTIME" ]; then
  RUNTIME="$WORK/runtime-$(uname -m)"
  echo "baixando runtime $RUNTIME_VERSION..."
  curl -fsSL -o "$RUNTIME" \
    "https://github.com/AppImage/type2-runtime/releases/download/${RUNTIME_VERSION}/runtime-$(uname -m)"
fi

OUT_NAME="$APP_NAME-$VERSION-$(uname -m).AppImage"
mkdir -p "$OUT_DIR"
rm -f "$OUT_DIR/$OUT_NAME"

# O appimagetool oficial também é um AppImage; sem FUSE 2 ele se extrai sozinho.
APPIMAGE_EXTRACT_AND_RUN=1 ARCH=$(uname -m) "$APPIMAGETOOL" --no-appstream \
  --runtime-file "$RUNTIME" "$APPDIR" "$OUT_DIR/$OUT_NAME"

echo "$OUT_DIR/$OUT_NAME"
