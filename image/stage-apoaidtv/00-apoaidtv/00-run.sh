#!/bin/bash -e
# Programm in das Image kopieren (die Dateien legt der Workflow nach files/)
install -d "${ROOTFS_DIR}/opt/apoaidtv"
cp -r files/client files/gemeinsam files/VERSION "${ROOTFS_DIR}/opt/apoaidtv/"
