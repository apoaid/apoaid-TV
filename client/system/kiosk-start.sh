#!/bin/bash
# Läuft innerhalb von cage (notdienst-kiosk.service) und startet Chromium.
# Vorher wird der Fernseher auf die gewünschte Auflösung (Standard 1920×1080) bei 30 Hz gestellt, wenn er das anbietet:
# Der Pi 3 schafft bei 60 Hz nur ~40 Bilder/s, die dann ungleichmäßig ankommen (die
# Jahreszeiten-Effekte „ruckeln“). Bei 30 Hz kommt jedes Bild pünktlich, und der Pi hat nur
# halb so viel zu tun. Für eine Anzeige mit ruhigem Inhalt macht 30 Hz sonst keinen Unterschied.
# Jede Minute wird nachgesehen, ob der Takt noch stimmt (z. B. nachdem der Fernseher aus- und
# wieder eingeschaltet wurde). Ohne wlr-randr oder ohne passenden Modus bleibt alles, wie es ist.
bildtakt() {
  command -v wlr-randr >/dev/null || return 0
  # gewünschte Auflösung schreibt der Bildschirm-Dienst aus dem Plan (Einstellung je Bildschirm)
  local wunsch; wunsch=$(cat /run/apoaidtv/aufloesung 2>/dev/null); wunsch=${wunsch:-1920x1080}
  wlr-randr 2>/dev/null | awk -v w="$wunsch" '
    /^[^ ]/ { out = $1 }
    $1 == w && $2 == "px," {
      hz = $3 + 0
      if ($0 ~ /current/) aktuell[out] = $3
      if (hz > 29.5 && hz < 30.5) dreissig[out] = $3          # 30 Hz bevorzugen (siehe oben)
      if (!(out in hoechste) || hz > hoechste[out] + 0) hoechste[out] = $3
    }
    END {
      for (o in hoechste) {
        ziel = (o in dreissig) ? dreissig[o] : hoechste[o]
        if (aktuell[o] != ziel) print o, w "@" ziel "Hz"
      }
    }' |
  while read -r ausgang modus; do
    wlr-randr --output "$ausgang" --mode "$modus" && echo "Bildtakt: $ausgang auf $modus gestellt"
  done
}
( sleep 2; while :; do bildtakt; sleep 60; done ) &
exec /usr/bin/chromium "$@"
