#!/usr/bin/env bash
# Build a no-root Qt/GTK runtime bundle for minimal Debian/WSL images.
#
# The PyQt6 wheel ships Qt itself but expects system libs such as libglib,
# libfontconfig, libxkbcommon and libxcb-*.  On a minimal WSL image without
# sudo, this script downloads the Debian packages and extracts them into a
# private prefix.  run.sh then picks the bundle up automatically.
#
# Usage:
#   bash scripts/build_qt_runtime.sh [PREFIX]
# Default PREFIX: <this folder>/../.qt-runtime (i.e. litearm_ident_gui/.qt-runtime)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
PREFIX="${1:-$SCRIPT_DIR/../.qt-runtime}"
mkdir -p "$PREFIX"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
cd "$WORK"

# Debian 13 / Ubuntu 24.04 names first; alternates cover older releases.
PACKAGES=(
  libglib2.0-0t64 libglib2.0-0
  libatomic1 libmount1 libselinux1 libblkid1
  libpcre2-8-0 libffi8 zlib1g
  libegl1 libegl-mesa0 libgl1 libglx0 libopengl0 libglvnd0
  libfontconfig1 fontconfig-config fonts-dejavu-core
  libfreetype6 libpng16-16t64 libpng16-16 libbrotli1 libbz2-1.0
  libharfbuzz0b libgraphite2-3
  libxkbcommon0 libxkbcommon-x11-0 xkb-data
  libx11-6 libx11-xcb1 libxau6 libxdmcp6 libbsd0 libmd0
  libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1
  libxcb-randr0 libxcb-render0 libxcb-render-util0 libxcb-shape0
  libxcb-shm0 libxcb-sync1 libxcb-util1 libxcb-xfixes0 libxcb-xkb1
  libxcb-xinput0 libxcb-xinerama0 libxcb-present0 libxcb-glx0 libxcb-dri3-0
  libwayland-client0 libwayland-cursor0 libwayland-egl1
  libxrender1 libxext6
)

echo "Downloading packages into $WORK ..."
for pkg in "${PACKAGES[@]}"; do
  if apt-get download "$pkg" >/dev/null 2>&1; then
    echo "  ok   $pkg"
  else
    echo "  skip $pkg (not available on this distro)"
  fi
done

echo "Extracting into $PREFIX ..."
count=0
for deb in ./*.deb; do
  [ -e "$deb" ] || continue
  dpkg-deb -x "$deb" "$PREFIX"
  count=$((count + 1))
done
echo "Extracted $count packages."

cat <<EOF

Runtime bundle ready: $PREFIX

run.sh already looks for it.  To use it manually:
  export LD_LIBRARY_PATH="$PREFIX/usr/lib/x86_64-linux-gnu:$PREFIX/usr/lib:\$LD_LIBRARY_PATH"
  export XDG_DATA_DIRS="$PREFIX/usr/share:\${XDG_DATA_DIRS:-/usr/local/share:/usr/share}"
  export FONTCONFIG_PATH="$PREFIX/etc/fonts"
  export FONTCONFIG_FILE="$PREFIX/etc/fonts/fonts.conf"
  export XKB_CONFIG_ROOT="$PREFIX/usr/share/X11/xkb"

Verify:
  QT_QPA_PLATFORM=offscreen <venv>/bin/python -c "from PyQt6.QtWidgets import QApplication; QApplication([]); print('ok')"
EOF
