#!/bin/bash
# ApoAid TV – Bildschirm auf einem frischen Raspberry Pi OS Lite einrichten:
#   curl -fsSL https://raw.githubusercontent.com/apoaid/apoaid-tv/stabil/client/einrichten-online.sh | sudo bash
set -euo pipefail
REPO=${APOAIDTV_REPO:-apoaid/apoaid-tv}
ZWEIG=${APOAIDTV_ZWEIG:-stabil}
[ "$(id -u)" -eq 0 ] || { echo "Bitte mit sudo starten."; exit 1; }
apt-get update && apt-get install -y --no-install-recommends git ca-certificates
if [ -d /opt/apoaidtv/.git ]; then
  git -C /opt/apoaidtv fetch --depth 1 origin "$ZWEIG" && git -C /opt/apoaidtv reset --hard "origin/$ZWEIG"
else
  rm -rf /opt/apoaidtv
  git clone --depth 1 --branch "$ZWEIG" "https://github.com/$REPO.git" /opt/apoaidtv
fi
bash /opt/apoaidtv/client/install.sh
