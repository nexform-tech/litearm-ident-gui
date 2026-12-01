#!/usr/bin/env bash
# Shared Qt environment for run.sh / run_tests.sh.
# Everything is resolved relative to this script; no hard-coded absolute paths.
H7_APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
QT_RUNTIME="${LITEARM_QT_RUNTIME:-$H7_APP_DIR/.qt-runtime}"

if [ -d "$QT_RUNTIME/usr/lib/x86_64-linux-gnu" ]; then
  export LD_LIBRARY_PATH="$QT_RUNTIME/usr/lib/x86_64-linux-gnu:$QT_RUNTIME/usr/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
  export XDG_DATA_DIRS="$QT_RUNTIME/usr/share:${XDG_DATA_DIRS:-/usr/local/share:/usr/share}"
  export FONTCONFIG_PATH="${FONTCONFIG_PATH:-$QT_RUNTIME/etc/fonts}"
  export XKB_CONFIG_ROOT="${XKB_CONFIG_ROOT:-$QT_RUNTIME/usr/share/X11/xkb}"
fi

# Bundle a CJK font so the Chinese UI works on minimal images too.
FONT_DIR="$H7_APP_DIR/assets/fonts"
if [ -z "${FONTCONFIG_FILE:-}" ] && [ -d "$FONT_DIR" ]; then
  CACHE_DIR="$H7_APP_DIR/.cache"
  mkdir -p "$CACHE_DIR"
  BASE_CONF="$QT_RUNTIME/etc/fonts/fonts.conf"
  if [ ! -f "$BASE_CONF" ]; then
    # Standard system configuration; keeps the local font additive.
    BASE_CONF="/etc/fonts/fonts.conf"
  fi
  {
    echo '<?xml version="1.0"?>'
    echo '<!DOCTYPE fontconfig SYSTEM "fonts.dtd">'
    echo '<fontconfig>'
    echo "  <include ignore_missing=\"yes\">$BASE_CONF</include>"
    echo "  <dir>$FONT_DIR</dir>"
    echo "  <cachedir>$CACHE_DIR/fontconfig</cachedir>"
    echo '</fontconfig>'
  } > "$CACHE_DIR/fonts.conf"
  export FONTCONFIG_FILE="$CACHE_DIR/fonts.conf"
fi
