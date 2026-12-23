#!/usr/bin/env bash
# Instala o SimplyMonitorGPU para o usuário atual, sem root.
#
# Uso:
#   ./packaging/linux/install.sh              # instala
#   ./packaging/linux/install.sh --autostart  # instala e inicia no login
#
# Arquivos instalados:
#   ~/.local/share/simplymonitorgpu/          código, temas e ícone
#   ~/.local/share/icons/hicolor/<N>x<N>/apps/simplymonitorgpu.png
#   ~/.local/bin/simplymonitorgpu             atalho de linha de comando
#   ~/.local/share/applications/simplymonitorgpu.desktop
#   ~/.config/autostart/simplymonitorgpu.desktop   (só com --autostart)

set -euo pipefail

ROOT=$(cd -- "$(dirname -- "$0")/../.." && pwd)
DATA_HOME=${XDG_DATA_HOME:-$HOME/.local/share}
CONFIG_HOME=${XDG_CONFIG_HOME:-$HOME/.config}
DATA_DIR="$DATA_HOME/simplymonitorgpu"
BIN_DIR=${XDG_BIN_HOME:-$HOME/.local/bin}
APPS_DIR="$DATA_HOME/applications"
ICONS_HOME="$DATA_HOME/icons"
AUTOSTART_DIR="$CONFIG_HOME/autostart"

AUTOSTART=0
for arg in "$@"; do
  case "$arg" in
    --autostart) AUTOSTART=1 ;;
    -h|--help)
      sed -n '2,12p' "$0"
      exit 0
      ;;
    *)
      echo "opção desconhecida: $arg" >&2
      exit 2
      ;;
  esac
done

mkdir -p "$DATA_DIR" "$BIN_DIR" "$APPS_DIR" "$ICONS_HOME/hicolor/256x256/apps"
install -m644 "$ROOT"/monitorGPU.py "$ROOT"/themes.py "$ROOT"/settings.py \
  "$ROOT"/system_info.py "$ROOT"/updater.py "$ROOT"/version.py "$DATA_DIR"/
rm -rf "$DATA_DIR/assets"
cp -r "$ROOT/assets" "$DATA_DIR/assets"

# Ícone no tema hicolor: aparece no menu de aplicativos, no dock e nos atalhos.
if ls "$ROOT"/assets/icons/icon-*.png >/dev/null 2>&1; then
  for file in "$ROOT"/assets/icons/icon-*.png; do
    size=$(basename "$file" .png)
    size=${size#icon-}
    dir="$ICONS_HOME/hicolor/${size}x${size}/apps"
    mkdir -p "$dir"
    install -m644 "$file" "$dir/simplymonitorgpu.png"
  done
else
  install -m644 "$ROOT/assets/icon.png" "$ICONS_HOME/hicolor/256x256/apps/simplymonitorgpu.png"
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1 && [ -d "$ICONS_HOME/hicolor" ]; then
  gtk-update-icon-cache -q -t "$ICONS_HOME/hicolor" 2>/dev/null || true
fi

cat > "$BIN_DIR/simplymonitorgpu" <<EOF
#!/bin/sh
exec python3 "$DATA_DIR/monitorGPU.py" "\$@"
EOF
chmod 755 "$BIN_DIR/simplymonitorgpu"

write_desktop() {
  cat <<EOF
[Desktop Entry]
Type=Application
Name=SimplyMonitorGPU
Comment=Overlay de CPU, RAM, GPU, VRAM, rede, internet e discos
Exec=$BIN_DIR/simplymonitorgpu
Icon=simplymonitorgpu
Terminal=false
Categories=System;Monitor;
Keywords=overlay;gpu;cpu;ram;
EOF
}

write_desktop > "$APPS_DIR/simplymonitorgpu.desktop"

if [ "$AUTOSTART" = 1 ]; then
  mkdir -p "$AUTOSTART_DIR"
  write_desktop > "$AUTOSTART_DIR/simplymonitorgpu.desktop"
fi

echo "Instalado em $DATA_DIR"
echo "Atalho: $BIN_DIR/simplymonitorgpu"

if ! python3 -c "import tkinter" >/dev/null 2>&1; then
  echo "ATENÇÃO: falta o Tkinter. No CachyOS, EndeavourOS ou Arch: sudo pacman -S tk" >&2
fi
if ! python3 -c "import psutil" >/dev/null 2>&1; then
  echo "ATENÇÃO: falta o psutil. No CachyOS, EndeavourOS ou Arch: sudo pacman -S python-psutil" >&2
fi
if ! python3 -c "import pystray" >/dev/null 2>&1; then
  echo "ATENÇÃO: falta o pystray (bandeja). Instale com: pip install --user pystray" >&2
fi
if ! python3 -c "import gi" >/dev/null 2>&1; then
  echo "ATENÇÃO: sem python-gobject/libappindicator a bandeja usa Xlib; se também faltar o pystray, o app abre sem ícone na bandeja. No CachyOS, EndeavourOS ou Arch: sudo pacman -S python-gobject libappindicator" >&2
fi

if [ "$AUTOSTART" = 1 ]; then
  echo "Início automático: $AUTOSTART_DIR/simplymonitorgpu.desktop"
fi
