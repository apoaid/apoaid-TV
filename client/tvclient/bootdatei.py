"""Beim Start (vor Netzwerk-Wächter und Agent, als root): Einstellungen von der SD-Karte übernehmen.

Das Setup-Programm unter Windows legt nach dem Bespielen die Datei 'apoaidtv.txt' auf den
sichtbaren Teil der SD-Karte (Boot-Partition). Sie lässt sich auch von Hand anlegen:

    WLAN_NAME=Apotheke
    WLAN_PASSWORT=geheim
    BILDSCHIRM_NAME=Schaufenster links
    SERVER=192.168.1.20          (nur nötig, wenn der Server nicht von selbst gefunden wird)

Nach der Übernahme heißt die Datei 'apoaidtv-eingerichtet.txt' und das Passwort ist daraus
entfernt (die Boot-Partition kann jeder lesen, der die Karte in einen PC steckt).

Außerdem: Pi 3 bekommt mehr Grafikspeicher (beim Image-Bau ist das Modell noch unbekannt).
"""
import glob
import logging
import os
import pwd
import subprocess
import sys
import time

from . import config

log = logging.getLogger("bootdatei")
BOOT = "/boot/firmware" if os.path.isdir("/boot/firmware") else "/boot"
CON_WIFI = "apoaidtv-wlan"


def lesen(pfad):
    with open(pfad, "rb") as f:
        roh = f.read()
    for kod in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            text = roh.decode(kod)
            if "=" in text:
                break
        except UnicodeDecodeError:
            continue
    else:
        text = roh.decode("latin-1")
    werte = {}
    for zeile in text.splitlines():
        zeile = zeile.strip()
        if not zeile or zeile.startswith("#") or "=" not in zeile:
            continue
        k, v = zeile.split("=", 1)
        werte[k.strip().upper()] = v.strip()
    return werte


def nm(*args):
    return subprocess.run(["nmcli", *args], capture_output=True, text=True, timeout=60)


def wlan_anlegen(ssid, psk):
    # NetworkManager muss laufen; kurz warten
    for _ in range(30):
        if nm("-t", "-f", "RUNNING", "general").stdout.strip() == "running":
            break
        time.sleep(1)
    nm("connection", "delete", CON_WIFI)
    args = ["connection", "add", "type", "wifi", "ifname", "wlan0", "con-name", CON_WIFI,
            "802-11-wireless.ssid", ssid, "connection.autoconnect", "yes",
            "connection.autoconnect-retries", "0", "ipv6.method", "auto"]
    if psk:
        args += ["wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk", psk]
    r = nm(*args)
    if r.returncode != 0:
        log.error("WLAN-Profil nicht angelegt: %s", r.stderr.strip())
        return False
    log.info("WLAN '%s' von der SD-Karte übernommen", ssid)
    return True


def uebernehmen():
    dateien = [p for p in glob.glob(os.path.join(BOOT, "apoaidtv*.txt")) + glob.glob(os.path.join(BOOT, "apoaidtv.txt.txt"))
               if os.path.basename(p).lower().startswith("apoaidtv.txt")]
    if not dateien:
        return
    pfad = dateien[0]
    try:
        w = lesen(pfad)
    except OSError as e:
        log.error("%s nicht lesbar: %s", pfad, e)
        return
    cfg = config.load()
    if w.get("WLAN_NAME"):
        wlan_anlegen(w["WLAN_NAME"], w.get("WLAN_PASSWORT", ""))
    if w.get("BILDSCHIRM_NAME"):
        cfg["name"] = w["BILDSCHIRM_NAME"][:60]
    if w.get("SERVER"):
        cfg["server"] = w["SERVER"].replace("http://", "").replace("https://", "").strip("/")[:80]
    # eingerichtet: die Einrichtungsseite braucht dann das Gerätepasswort statt offen zu sein
    cfg["configured"] = True
    config.save(cfg)
    try:
        u = pwd.getpwnam("kiosk")
        os.chown(config.CONFIG, u.pw_uid, u.pw_gid)
    except KeyError:
        pass
    # Datei umbenennen, Passwort daraus entfernen (nicht die ganze Datei löschen)
    zeilen = [f"# Von ApoAid TV übernommen am {time.strftime('%d.%m.%Y %H:%M')}.",
              "# Zum erneuten Einrichten diese Datei wieder in 'apoaidtv.txt' umbenennen und das Passwort eintragen."]
    for k, v in w.items():
        zeilen.append(f"{k}={'' if k == 'WLAN_PASSWORT' else v}")
    ziel = os.path.join(BOOT, "apoaidtv-eingerichtet.txt")
    try:
        with open(ziel, "w", encoding="utf-8") as f:
            f.write("\r\n".join(zeilen) + "\r\n")
        os.replace(pfad, pfad + ".tmp")     # FAT: erst wegbenennen, dann Inhalt kürzen
        os.remove(pfad + ".tmp")
    except OSError as e:
        log.error("Einstellungsdatei nicht umbenannt: %s", e)
    subprocess.run(["sync"])


def pi3_grafikspeicher():
    """Pi 3: CMA 384 MB (siehe install.sh). Startet einmal neu, wenn geändert."""
    try:
        with open("/proc/device-tree/model") as f:
            if "Raspberry Pi 3" not in f.read():
                return
    except OSError:
        return
    cfgdatei = os.path.join(BOOT, "config.txt")
    try:
        with open(cfgdatei) as f:
            text = f.read()
    except OSError:
        return
    zeilen = text.splitlines()
    if "dtoverlay=vc4-kms-v3d" not in zeilen:
        return
    zeilen = ["dtoverlay=vc4-kms-v3d,cma-384" if z == "dtoverlay=vc4-kms-v3d" else z for z in zeilen]
    with open(cfgdatei, "w") as f:
        f.write("\n".join(zeilen) + "\n")
    subprocess.run(["sync"])
    log.info("Pi 3: Grafikspeicher auf 384 MB erhöht – Neustart")
    subprocess.run(["systemctl", "--no-block", "reboot"])


def main():
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s", stream=sys.stdout)
    for schritt in (uebernehmen, pi3_grafikspeicher):
        try:
            schritt()
        except Exception as e:      # der Start der Bildschirme darf daran nie scheitern
            log.exception("%s: %s", schritt.__name__, e)


if __name__ == "__main__":
    main()
