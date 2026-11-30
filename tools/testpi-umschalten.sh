#!/bin/bash
# Nur für den gemeinsamen Test-Pi: zwischen Notdienst-Navigator und ApoAid TV umschalten.
#   sudo ./testpi-umschalten.sh tv          -> ApoAid TV läuft
#   sudo ./testpi-umschalten.sh notdienst   -> Notdienst-Navigator läuft wieder
# Es wird nichts gelöscht, nur Dienste an- und abgeschaltet.
set -eu
ND="notdienst-web.service notdienst-netman.service notdienst-kiosk.service notdienst-wachhund.timer notdienst-update.timer notdienst-umstellen.path"
TV="apoaidtv-agent.service apoaidtv-netman.service apoaidtv-kiosk.service apoaidtv-neustart.path apoaidtv-update.path"
case "${1:-}" in
  tv)
    systemctl disable --now $ND 2>/dev/null || true
    nmcli connection modify notdienst-wlan connection.autoconnect no 2>/dev/null || true
    nmcli connection modify apoaidtv-wlan connection.autoconnect yes 2>/dev/null || true
    systemctl enable --now $TV ;;
  notdienst)
    systemctl disable --now $TV 2>/dev/null || true
    nmcli connection modify apoaidtv-wlan connection.autoconnect no 2>/dev/null || true
    nmcli connection modify notdienst-wlan connection.autoconnect yes 2>/dev/null || true
    systemctl enable --now $ND ;;
  *) echo "Aufruf: $0 tv|notdienst"; exit 1 ;;
esac
