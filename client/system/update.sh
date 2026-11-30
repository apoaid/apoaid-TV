#!/bin/bash
# ApoAid TV – neue Programmfassung einspielen (Auto-Update).
# Läuft als root über apoaidtv-update.path, sobald der Agent eine geprüfte Fassung vom Server
# nach /var/lib/apoaidtv/update/neu gelegt und /run/apoaidtv/update geschrieben hat.
# Die bisherige Fassung bleibt in /var/lib/apoaidtv/update/vorher (zum Zurückholen).
set -eu
WUNSCH=/run/apoaidtv/update
NEU=/var/lib/apoaidtv/update/neu
VORHER=/var/lib/apoaidtv/update/vorher
DEST=/opt/apoaidtv
SOLL=$(cat "$WUNSCH" 2>/dev/null || true)
rm -f "$WUNSCH"

if [ ! -f "$NEU/client/tvclient/agent.py" ] || [ ! -f "$NEU/VERSION" ] || [ ! -d "$NEU/gemeinsam" ]; then
  echo "Kein vollständiges Paket in $NEU – nichts zu tun"; exit 0
fi
# Fingerabdruck als root noch einmal nachrechnen (mit dem bisher installierten, vertrauten Code)
IST=$(PYTHONPATH="$DEST/client" python3 -c 'import sys; from tvclient import programm; print(programm.fingerabdruck(sys.argv[1]))' "$NEU")
if [ -n "$SOLL" ] && [ "$IST" != "$SOLL" ]; then
  echo "Fingerabdruck passt nicht ($IST statt $SOLL) – Update abgebrochen"; exit 1
fi
echo "Programm wird aktualisiert auf $IST"

# Sicherung der bisherigen Fassung (eine Stufe)
rm -rf "$VORHER.tmp"
mkdir -p "$VORHER.tmp"
cp -a "$DEST/client" "$DEST/gemeinsam" "$DEST/VERSION" "$VORHER.tmp/"
find "$VORHER.tmp" -name __pycache__ -prune -exec rm -rf {} +
rm -rf "$VORHER"
mv "$VORHER.tmp" "$VORHER"

# Neue Fassung neben die alte legen und dann tauschen
for t in client gemeinsam VERSION; do
  rm -rf "$DEST/.$t.neu"
  cp -a "$NEU/$t" "$DEST/.$t.neu"
done
chown -R root:root "$DEST"
find "$DEST/.client.neu" -name '*.sh' -exec chmod 755 {} +
for t in client gemeinsam VERSION; do
  rm -rf "$DEST/.$t.alt"
  [ -e "$DEST/$t" ] && mv "$DEST/$t" "$DEST/.$t.alt"
  mv "$DEST/.$t.neu" "$DEST/$t"
  rm -rf "$DEST/.$t.alt"
done
rm -rf "$NEU"

# geänderte Dienste übernehmen
GEAENDERT=0
for u in "$DEST"/client/system/apoaidtv-*.service "$DEST"/client/system/apoaidtv-*.path; do
  [ -f "$u" ] || continue
  n=$(basename "$u")
  if ! cmp -s "$u" "/etc/systemd/system/$n"; then
    install -m 0644 "$u" /etc/systemd/system/
    GEAENDERT=1
  fi
done
[ "$GEAENDERT" = 1 ] && systemctl daemon-reload
for p in "$DEST"/client/system/apoaidtv-*.path "$DEST"/client/system/apoaidtv-start.service; do
  systemctl enable "$(basename "$p")" >/dev/null 2>&1 || true
done
[ -f "$DEST/client/system/tmpfiles-apoaidtv.conf" ] && install -m 0644 "$DEST/client/system/tmpfiles-apoaidtv.conf" /etc/tmpfiles.d/apoaidtv.conf

# Netzwerk-Wächter nur neu starten, wenn sich sein Code geändert hat (sonst kein WLAN-Wackler)
NETZ=0
for f in client/tvclient/netman.py client/tvclient/config.py; do
  cmp -s "$DEST/$f" "$VORHER/$f" || NETZ=1
done
[ "$NETZ" = 1 ] && systemctl restart apoaidtv-netman.service
systemctl restart apoaidtv-agent.service
systemctl restart apoaidtv-kiosk.service
# Startbild (Plymouth) nachziehen; ältere Installationen haben plymouth noch nicht.
# Im Hintergrund, weil apt und der Neubau der initramfs eine Weile dauern.
systemd-run --no-block --unit=apoaidtv-startbild --collect bash -c \
  "command -v plymouth-set-default-theme >/dev/null || apt-get install -y --no-install-recommends plymouth; bash $DEST/client/system/startbild/einrichten.sh" \
  >/dev/null 2>&1 || true
echo "Programm aktualisiert ($IST)"
