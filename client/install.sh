#!/bin/bash
# ApoAid TV – Bildschirm (Raspberry Pi) installieren.
# Auf einem frischen Raspberry Pi OS Lite (Trixie/Bookworm, 64 bit):
#   curl -fsSL https://raw.githubusercontent.com/apoaid/apoaid-tv/stabil/client/einrichten-online.sh | sudo bash
# oder aus einer Kopie des Projektordners:   sudo ./client/install.sh
#
# APOAIDTV_NAME_BEHALTEN=1  -> Gerätename (hostname) nicht ändern (z. B. Test-Pi)
# APOAIDTV_IMAGE=1          -> Bau des SD-Karten-Images (chroot ohne laufendes System, siehe image/)
set -euo pipefail
cd "$(dirname "$0")/.."
SRC="$(pwd)"
DEST=/opt/apoaidtv
[ "$(id -u)" -eq 0 ] || { echo "Bitte mit sudo starten."; exit 1; }
IMAGE=${APOAIDTV_IMAGE:-0}

echo "== Pakete"
export DEBIAN_FRONTEND=noninteractive
apt-get update
CHROMIUM=chromium
apt-cache show chromium >/dev/null 2>&1 || CHROMIUM=chromium-browser
apt-get install -y --no-install-recommends \
  python3 python3-segno network-manager iw rfkill avahi-daemon libnss-mdns curl git \
  cage "$CHROMIUM" fonts-liberation2 fonts-dejavu-core wlr-randr grim plymouth
[ -x /usr/bin/chromium ] || ln -sf "$(command -v chromium-browser)" /usr/bin/chromium

echo "== Benutzer"
id kiosk >/dev/null 2>&1 || useradd --system --create-home --home-dir /var/lib/kiosk --shell /usr/sbin/nologin kiosk
usermod -aG video,render,input,tty,audio kiosk

echo "== Programm nach $DEST"
if [ "$SRC" != "$DEST" ]; then
  mkdir -p "$DEST"
  cp -r "$SRC/client" "$SRC/gemeinsam" "$SRC/VERSION" "$DEST/"
fi
find "$DEST" -name __pycache__ -prune -exec rm -rf {} +
chown -R root:root "$DEST"
chmod +x "$DEST/client/system/kiosk-start.sh" "$DEST/client/system/update.sh"
install -d -o kiosk -g kiosk -m 0750 /var/lib/apoaidtv /var/lib/apoaidtv/cache

echo "== Systemeinstellungen"
if [ "${APOAIDTV_NAME_BEHALTEN:-0}" != 1 ]; then
  NAME=apoaidtv
  case "$(hostname)" in apoaidtv-[0-9]*) NAME=$(hostname);; esac
  if [ "$IMAGE" = 1 ]; then echo "$NAME" > /etc/hostname; else hostnamectl set-hostname "$NAME"; fi
  sed -i "s/^127\.0\.1\.1.*/127.0.1.1\t$NAME/" /etc/hosts
  grep -q '^127.0.1.1' /etc/hosts || echo -e "127.0.1.1\t$NAME" >> /etc/hosts
fi
if [ "$IMAGE" = 1 ]; then
  ln -sf /usr/share/zoneinfo/Europe/Berlin /etc/localtime; echo Europe/Berlin > /etc/timezone
else
  timedatectl set-timezone Europe/Berlin 2>/dev/null || true
  command -v raspi-config >/dev/null && raspi-config nonint do_wifi_country DE || true
fi
install -m 0644 client/system/tmpfiles-apoaidtv.conf /etc/tmpfiles.d/apoaidtv.conf
[ "$IMAGE" = 1 ] || systemd-tmpfiles --create /etc/tmpfiles.d/apoaidtv.conf
install -d /etc/NetworkManager/dnsmasq-shared.d
install -m 0644 client/system/dnsmasq-captive.conf /etc/NetworkManager/dnsmasq-shared.d/apoaidtv-captive.conf

# Ein vorhandenes WLAN (z. B. aus dem Raspberry Pi Imager) als "apoaidtv-wlan" übernehmen
if nmcli -t -f RUNNING general 2>/dev/null | grep -q running && ! nmcli -t -f NAME connection show | grep -qx apoaidtv-wlan; then
  ALT=$(nmcli -t -f NAME,TYPE connection show | awk -F: '$2=="802-11-wireless" && $1 !~ /-ap$/ {print $1; exit}')
  if [ -n "${ALT:-}" ]; then
    echo "   übernehme WLAN-Profil '$ALT'"
    nmcli connection clone "$ALT" apoaidtv-wlan >/dev/null
    nmcli connection modify apoaidtv-wlan connection.autoconnect-retries 0
    nmcli connection modify "$ALT" connection.autoconnect no || true
  fi
fi

# HDMI auch erzwingen, wenn der Fernseher beim Start aus ist
CMDLINE=/boot/firmware/cmdline.txt; [ -f $CMDLINE ] || CMDLINE=/boot/cmdline.txt
if [ -f $CMDLINE ] && ! grep -q 'video=HDMI-A-1' $CMDLINE; then
  sed -i '1 s/$/ video=HDMI-A-1:1920x1080MR@60D consoleblank=0 vt.global_cursor_default=0/' $CMDLINE
fi
CONFIG=/boot/firmware/config.txt; [ -f $CONFIG ] || CONFIG=/boot/config.txt
if [ -f $CONFIG ] && ! grep -qE '# (ApoAid TV|Notdienstanzeige)' $CONFIG; then
  printf '\n# ApoAid TV\ndisable_splash=1\ndtparam=watchdog=on\ndtoverlay=disable-bt\n' >> $CONFIG
fi
# Startbild beim Einschalten (ApoAid-TV-Logo + Checkliste) statt Textmeldungen
bash client/system/startbild/einrichten.sh || echo "Startbild nicht übernommen"
# Pi 3: mehr Grafikspeicher (CMA). Mit den üblichen 256 MB belegt Chromium in Full HD schon
# rund 190 MB; Fotokollagen und Übergänge bringen ihn dann zum Absturz, danach zeichnet er
# ohne Grafikkarte und ruckelt. 384 MB sind bei 1 GB Arbeitsspeicher unbedenklich (ungenutzter
# CMA-Speicher steht dem System weiter zur Verfügung).
# (Im Image ist das Modell noch unbekannt: dort erledigt das apoaidtv-start.service beim ersten Start.)
if [ -f $CONFIG ] && grep -q "Raspberry Pi 3" /proc/device-tree/model 2>/dev/null && grep -q '^dtoverlay=vc4-kms-v3d$' $CONFIG; then
  sed -i 's/^dtoverlay=vc4-kms-v3d$/dtoverlay=vc4-kms-v3d,cma-384/' $CONFIG
  echo "Pi 3: Grafikspeicher auf 384 MB erhöht (wirkt nach dem Neustart)"
fi
JETZT=--now; [ "$IMAGE" = 1 ] && JETZT=
for s in bluetooth hciuart ModemManager triggerhappy cups; do systemctl disable $JETZT "$s" 2>/dev/null || true; done
systemctl enable avahi-daemon.service

echo "== Dienste"
for u in apoaidtv-agent.service apoaidtv-netman.service apoaidtv-kiosk.service apoaidtv-neustart.path apoaidtv-neustart.service \
         apoaidtv-update.path apoaidtv-update.service apoaidtv-start.service; do
  install -m 0644 "client/system/$u" /etc/systemd/system/
done
[ "$IMAGE" = 1 ] || systemctl daemon-reload
systemctl set-default graphical.target
systemctl disable getty@tty1.service 2>/dev/null || true
systemctl enable apoaidtv-agent.service apoaidtv-netman.service apoaidtv-kiosk.service apoaidtv-neustart.path apoaidtv-update.path apoaidtv-start.service
echo
echo "Fertig. Bitte neu starten:  sudo reboot"
