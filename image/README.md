# SD-Karten-Image für die Bildschirme

Gebaut von GitHub Actions (`.github/workflows/pi-image.yml`, von Hand starten unter
*Actions → Pi-Image bauen → Run workflow*) mit [pi-gen](https://github.com/RPi-Distro/pi-gen):
Raspberry Pi OS Lite (64 bit, Trixie) + ApoAid-TV-Bildschirmprogramm, fertig installiert.

Das Image landet im Release **pi-image** als `ApoAidTV-Pi.img.zip` (+ `.sha256`).
Das Setup-Programm (`ApoAidTV-Setup.exe`) lädt es von dort und schreibt es auf die SD-Karte.

Neu bauen ist nur selten nötig (neue Raspberry-Pi-OS-Version, neues Pi-Modell): Das Programm auf
dem Pi bringt sich nach dem ersten Kontakt mit dem Server selbst auf den neuesten Stand.

Benutzer `apoaid` mit zufälligem, nirgends gespeichertem Passwort, SSH aus.
WLAN, Bildschirmname und ggf. Serveradresse kommen aus `apoaidtv.txt` auf der Boot-Partition
(siehe `client/tvclient/bootdatei.py`).
