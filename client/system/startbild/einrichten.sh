#!/bin/bash
# Startbild (Plymouth) einrichten bzw. nach einer Änderung neu übernehmen.
# Aufruf aus install.sh und update.sh; tut nichts, wenn sich nichts geändert hat.
set -eu
SRC="$(cd "$(dirname "$0")" && pwd)"
THEME=/usr/share/plymouth/themes/apoaidtv
command -v plymouth-set-default-theme >/dev/null || { echo "plymouth fehlt"; exit 0; }

NEU=$(cat "$SRC"/startbild.png "$SRC"/apoaidtv.script "$SRC"/apoaidtv.plymouth | sha1sum | cut -c1-40)
ALT=$(cat "$THEME/.stand" 2>/dev/null || true)
if [ "$NEU" != "$ALT" ] || [ "$(plymouth-set-default-theme)" != apoaidtv ]; then
  install -d "$THEME"
  install -m 0644 "$SRC"/startbild.png "$SRC"/apoaidtv.script "$SRC"/apoaidtv.plymouth "$THEME"/
  echo "   Startbild übernehmen (initramfs wird neu gebaut, ca. 1 Minute)"
  plymouth-set-default-theme -R apoaidtv
  echo "$NEU" > "$THEME/.stand"
fi

# Kernel-Befehlszeile: Startbild statt Meldungen; Meldungen landen auf tty3
CMDLINE=/boot/firmware/cmdline.txt; [ -f $CMDLINE ] || CMDLINE=/boot/cmdline.txt
if [ -f $CMDLINE ] && ! grep -q ' splash' $CMDLINE; then
  sed -i '1 s/console=tty1/console=tty3/; 1 s/$/ quiet splash plymouth.ignore-serial-consoles loglevel=3 logo.nologo systemd.show_status=false rd.systemd.show_status=false/' $CMDLINE
fi
