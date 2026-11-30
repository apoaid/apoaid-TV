#!/bin/bash -e
# Im Image wie auf einem echten Pi installieren (ohne laufendes System, siehe APOAIDTV_IMAGE in install.sh)
APOAIDTV_IMAGE=1 bash /opt/apoaidtv/client/install.sh
apt-get clean
rm -rf /var/lib/apt/lists/*
