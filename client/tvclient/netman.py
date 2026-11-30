"""ApoAid TV – Netzwerk-Wächter (übernommen vom Notdienst-Navigator, läuft als root): schaltet zwischen WLAN-Client und Access Point um.

Regeln
  * Netzwerkkabel verbunden          -> Access Point läuft dauerhaft (WLAN-Chip ist frei)
  * noch kein WLAN eingerichtet      -> Access Point läuft dauerhaft
  * nach jedem Start                 -> Access Point für BOOT_AP Sekunden (Wartungsfenster)
  * WLAN länger als LOST_GRACE weg   -> Access Point für AP_FALLBACK Sekunden, dann neuer Versuch
  * solange ein Handy am Access Point hängt, wird nicht umgeschaltet
Der Pi 3B+ kann AP und Client technisch gleichzeitig, aber nur auf demselben Kanal und
mit wackeligem Treiber – deshalb bewusst immer nur eins von beiden.
"""
import json
import logging
import os
import pwd
import random
import re
import socket
import subprocess
import sys
import time

from . import config, sdnotify

log = logging.getLogger("netman")

IFACE = os.environ.get("APOAIDTV_WLAN", "wlan0")
CON_AP = "apoaidtv-ap"
CON_WIFI = "apoaidtv-wlan"
CON_WIFI_NEW = "apoaidtv-wlan-neu"
AP_IP = "10.42.0.1"
BOOT_AP = 300        # Wartungsfenster nach dem Start
LOST_GRACE = 120     # so lange darf das WLAN weg sein, bevor der AP kommt
AP_FALLBACK = 180    # so lange bleibt der AP an, bevor das WLAN erneut versucht wird
STATION_IDLE = 120   # nach Abmelden des letzten Handys noch so lange warten
CONNECT_WAIT = 45
# Internet-Test: NICHT gegen den Notdienst-Server der Kammer, sondern nur ein kurzer
# Verbindungsaufbau (ohne Daten) zu großen öffentlichen DNS-Diensten (Cloudflare, Quad9,
# Google), die für Milliarden Anfragen gebaut sind. Erreichbar = mindestens einer antwortet;
# GitHub als Rückfall, falls ein Firmen-Router DNS nach außen sperrt.
# Solange alles läuft nur etwa stündlich (Zufallsabstand), bei Störung alle 5 Minuten
# (dann kommt ohnehin nichts draußen an) und sofort nach jedem Wechsel WLAN/AP/Kabel.
ONLINE_HOSTS = [("1.1.1.1", 53), ("9.9.9.9", 53), ("8.8.8.8", 53), ("github.com", 443)]
ONLINE_OK_MIN, ONLINE_OK_MAX = 45 * 60, 75 * 60
ONLINE_FAIL = 5 * 60


def sh(*args, timeout=60, check=False):
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if check and r.returncode != 0:
        raise RuntimeError(f"{' '.join(args[:4])}…: {r.stderr.strip() or r.stdout.strip()}")
    return r


def nm(*args, timeout=60, check=False):
    return sh("nmcli", *args, timeout=timeout, check=check)


def mac_suffix():
    try:
        with open(f"/sys/class/net/{IFACE}/address") as f:
            return f.read().strip().replace(":", "")[-4:].upper()
    except OSError:
        return "0000"


def uptime():
    with open("/proc/uptime") as f:
        return float(f.read().split()[0])


class NetMan:
    def __init__(self):
        self.ap_ssid = f"ApoAidTV-{mac_suffix()}"
        self.mode = None            # "ap" | "client" | "ethernet" | None
        self.mode_since = time.time()
        self.lost_since = None
        self.last_station = 0
        self.scan = []
        self.online = False
        self.next_online_check = 0
        self.online_mode = None     # Betriebsart beim letzten Test
        self.lan_name = None
        self.lan_name_at = 0
        self.apply = None
        self.started = time.time()
        self.boot_window = uptime() < 600  # nur nach echtem Neustart, nicht nach Dienst-Neustart

    # ---------- Zustand lesen ----------
    def eth_connected(self):
        out = nm("-t", "-f", "TYPE,STATE", "device").stdout
        return any(l.startswith("ethernet:connected") for l in out.splitlines())

    def active(self, name):
        out = nm("-t", "-f", "NAME,DEVICE", "connection", "show", "--active").stdout
        return any(l.split(":")[0] == name for l in out.splitlines())

    def has_profile(self, name):
        out = nm("-t", "-f", "NAME", "connection", "show").stdout
        return name in out.splitlines()

    def wifi_ssid_configured(self):
        if not self.has_profile(CON_WIFI):
            return None
        return nm("-g", "802-11-wireless.ssid", "connection", "show", CON_WIFI).stdout.strip() or None

    def stations(self):
        out = sh("iw", "dev", IFACE, "station", "dump").stdout
        return out.count("Station ")

    def ip(self, dev=None):
        dev = dev or IFACE
        out = nm("-g", "IP4.ADDRESS", "device", "show", dev).stdout.strip()
        return out.split("/")[0].split("|")[0].strip() if out else None

    def check_online(self):
        if self.mode == self.online_mode and time.time() < self.next_online_check:
            return self.online
        self.online_mode = self.mode
        self.online = False
        for host in ONLINE_HOSTS:
            try:
                socket.create_connection(host, timeout=4).close()
                self.online = True
                break
            except OSError:
                continue
        pause = random.randint(ONLINE_OK_MIN, ONLINE_OK_MAX) if self.online else ONLINE_FAIL
        self.next_online_check = time.time() + pause
        return self.online

    def mdns_name(self):
        """Name im Apotheken-Netz. Gibt es dort schon ein Gerät 'apoaidtv.local', nennt Avahi
        dieses hier von selbst 'apoaidtv-2.local' (dann -3 usw.) – deshalb den echten Namen
        abfragen statt 'apoaidtv.local' anzunehmen."""
        if time.time() - self.lan_name_at < 60:
            return self.lan_name
        self.lan_name_at = time.time()
        r = sh("busctl", "--system", "call", "org.freedesktop.Avahi", "/",
               "org.freedesktop.Avahi.Server", "GetHostNameFqdn", timeout=5)
        name = r.stdout.strip().split('"')[1] if r.returncode == 0 and '"' in r.stdout else ""
        self.lan_name = name.lower() or None
        self.namen_festhalten()
        return self.lan_name

    def namen_festhalten(self):
        """Hat Avahi wegen eines zweiten Geräts auf 'notdienst-2' ausweichen müssen, diesen
        Namen als festen Gerätenamen übernehmen. Sonst könnten die beiden Geräte die Namen
        nach jedem Stromausfall tauschen (wer zuerst startet, bekommt 'notdienst')."""
        if not self.lan_name or not re.fullmatch(r"apoaidtv-\d+\.local", self.lan_name):
            return
        neu = self.lan_name[:-len(".local")]
        if socket.gethostname() == neu:
            return
        log.info("Name im Netz schon vergeben -> Gerätename jetzt %s", neu)
        sh("hostnamectl", "set-hostname", neu)
        sh("sed", "-i", f"s/^127\\.0\\.1\\.1.*/127.0.1.1\\t{neu}/", "/etc/hosts")

    # ---------- Profile ----------
    def ensure_ap_profile(self, password):
        settings = [
            "connection.autoconnect", "no",
            "802-11-wireless.ssid", self.ap_ssid,
            "802-11-wireless.mode", "ap",
            "802-11-wireless.band", "bg",
            "802-11-wireless.channel", "6",
            "ipv4.method", "shared",
            "ipv4.addresses", f"{AP_IP}/24",
            "ipv6.method", "disabled",
            "wifi-sec.key-mgmt", "wpa-psk",
            "wifi-sec.proto", "rsn",
            "wifi-sec.pairwise", "ccmp",
            "wifi-sec.group", "ccmp",
            "wifi-sec.pmf", "disable",
            "wifi-sec.psk", password,
        ]
        if not self.has_profile(CON_AP):
            nm("connection", "add", "type", "wifi", "ifname", IFACE, "con-name", CON_AP, *settings, check=True)
            log.info("Access-Point-Profil angelegt (%s)", self.ap_ssid)
            return
        cur_psk = nm("-s", "-g", "802-11-wireless-security.psk", "connection", "show", CON_AP).stdout.strip()
        cur_ssid = nm("-g", "802-11-wireless.ssid", "connection", "show", CON_AP).stdout.strip()
        if cur_psk != password or cur_ssid != self.ap_ssid:
            nm("connection", "modify", CON_AP, *settings, check=True)
            log.info("Access-Point-Profil aktualisiert")
            if self.mode == "ap":
                nm("connection", "up", CON_AP, timeout=40)

    # ---------- Umschalten ----------
    def do_scan(self, allow_ap_drop=False):
        def parse(out):
            seen = {}
            for line in out.splitlines():
                parts = line.rsplit(":", 2)
                if len(parts) != 3:
                    continue
                ssid, sig, sec = parts[0].replace("\\:", ":"), parts[1], parts[2]
                if ssid and (ssid not in seen or int(sig or 0) > seen[ssid]["signal"]):
                    seen[ssid] = {"ssid": ssid, "signal": int(sig or 0), "security": sec}
            return sorted(seen.values(), key=lambda x: -x["signal"])
        res = parse(nm("-t", "-f", "SSID,SIGNAL,SECURITY", "device", "wifi", "list",
                       "ifname", IFACE, "--rescan", "yes", timeout=30).stdout)
        if not res and allow_ap_drop and self.mode == "ap":
            # Im AP-Betrieb kann der Chip nicht suchen: AP kurz aus, suchen, wieder an
            nm("connection", "down", CON_AP, timeout=20)
            time.sleep(2)
            res = parse(nm("-t", "-f", "SSID,SIGNAL,SECURITY", "device", "wifi", "list",
                           "ifname", IFACE, "--rescan", "yes", timeout=30).stdout)
            nm("connection", "up", CON_AP, timeout=40)
        res = [r for r in res if r["ssid"] != self.ap_ssid]
        if res:
            self.scan = res
        log.info("WLAN-Suche: %d Netze", len(res))

    def set_mode(self, mode):
        if mode != self.mode:
            log.info("Modus: %s -> %s", self.mode, mode)
            self.mode, self.mode_since = mode, time.time()

    def start_ap(self):
        if self.active(CON_AP):
            self.set_mode("ap")
            return True
        try:
            self.do_scan()  # vorher suchen, solange der Chip frei ist
        except Exception as e:
            log.warning("Suche fehlgeschlagen: %s", e)
        if self.active(CON_WIFI):
            nm("connection", "down", CON_WIFI, timeout=20)
        r = nm("connection", "up", CON_AP, timeout=40)
        if r.returncode == 0:
            self.set_mode("ap")
            self.last_station = time.time()
            return True
        log.error("Access Point startet nicht: %s", r.stderr.strip())
        return False

    def start_client(self, name=CON_WIFI):
        if self.active(CON_AP):
            nm("connection", "down", CON_AP, timeout=20)
        r = nm("--wait", str(CONNECT_WAIT), "connection", "up", name, timeout=CONNECT_WAIT + 15)
        ok = r.returncode == 0 and self.active(name)
        if ok:
            self.set_mode("client")
            self.lost_since = None
        return ok, (r.stderr.strip() or r.stdout.strip())

    # ---------- Aufträge der Einrichtungsseite ----------
    def handle_request(self):
        req = config.read_json(config.NET_REQUEST)
        if not req:
            return
        try:
            os.remove(config.NET_REQUEST)
        except OSError:
            pass
        if req.get("action") == "scan":
            self.do_scan(allow_ap_drop=True)
        elif req.get("action") == "connect":
            self.connect_new(req["ssid"], req.get("password", ""))

    def connect_new(self, ssid, psk):
        self.apply = {"state": "connecting", "ssid": ssid, "ts": time.time()}
        self.write_status()
        time.sleep(3)  # Antwort an das Handy noch ausliefern lassen
        nm("connection", "delete", CON_WIFI_NEW)
        args = ["connection", "add", "type", "wifi", "ifname", IFACE, "con-name", CON_WIFI_NEW,
                "802-11-wireless.ssid", ssid, "connection.autoconnect", "yes",
                "connection.autoconnect-retries", "0", "ipv6.method", "auto"]
        if ssid not in {s["ssid"] for s in self.scan}:
            args += ["802-11-wireless.hidden", "yes"]
        if psk:
            args += ["wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk", psk]
        r = nm(*args)
        if r.returncode != 0:
            self.apply = {"state": "failed", "ssid": ssid, "ts": time.time(), "msg": r.stderr.strip()[:200]}
            return
        ok, msg = self.start_client(CON_WIFI_NEW)
        if ok:
            nm("connection", "delete", CON_WIFI)
            nm("connection", "modify", CON_WIFI_NEW, "connection.id", CON_WIFI)
            ip = self.ip()
            self.apply = {"state": "ok", "ssid": ssid, "ts": time.time(),
                          "msg": f"Einstellungen später ändern: im Apotheken-WLAN am Handy oder PC "
                                 f"http://{self.mdns_name() or 'apoaidtv.local'} oder http://{ip} öffnen "
                                 "(geschützt mit Ihrem Gerätepasswort)."}
            log.info("Neues WLAN %s verbunden (%s)", ssid, ip)
            # Gerät könnte mit einem alten Stand ausgeliefert sein: in 15 Minuten (wenn die
            # Einrichtung meist fertig ist) einmal das Programm aktualisieren. Neustart nur,
            # wenn es wirklich etwas Neues gab. Systempakete/Geodaten folgen in der Nacht.
            upd = os.path.join(config.BASE, "system", "update.sh")
            if os.path.exists(upd):
                sh("systemd-run", "--collect", "--on-active=15min", "--unit=apoaidtv-erstupdate", upd)
        else:
            nm("connection", "delete", CON_WIFI_NEW)
            hint = "Passwort falsch?" if "secrets" in msg.lower() or "802-1x" in msg.lower() \
                else "WLAN nicht erreichbar?"
            self.apply = {"state": "failed", "ssid": ssid, "ts": time.time(), "msg": hint}
            log.warning("WLAN %s fehlgeschlagen: %s", ssid, msg)
            self.start_ap()
        self.last_station = time.time()  # Handy soll sich wieder verbinden können

    # ---------- Hauptschleife ----------
    def ap_password(self):
        cfg = config.load()
        if not cfg.get("ap_password"):
            cfg["ap_password"] = config.initial_ap_password()
            config.save(cfg)
            try:
                u = pwd.getpwnam("kiosk")
                os.chown(config.CONFIG, u.pw_uid, u.pw_gid)
            except KeyError:
                pass
            log.info("Werkspasswort für den Access Point erzeugt")
        return cfg["ap_password"]

    def tick(self):
        self.ensure_ap_profile(self.ap_password())
        self.handle_request()
        now = time.time()

        if self.mode == "ap" and self.stations() > 0:
            self.last_station = now
        handy_da = now - self.last_station < STATION_IDLE

        if self.eth_connected():
            if not self.active(CON_AP):
                self.start_ap()  # trennt auch ein evtl. aktives WLAN
            self.set_mode("ethernet")
            return

        wifi = self.wifi_ssid_configured()
        if not wifi:
            self.start_ap()
            return

        in_boot = self.boot_window and now - self.started < BOOT_AP
        if in_boot:
            self.start_ap()
            return

        if self.mode == "ap" or self.mode is None or self.mode == "ethernet":
            # AP-Zeit vorbei und niemand verbunden -> WLAN versuchen
            ap_dauer = now - self.mode_since
            if self.mode != "ap" or (not handy_da and (self.lost_since is None or ap_dauer > AP_FALLBACK)):
                ok, msg = self.start_client()
                if not ok:
                    log.warning("WLAN %s nicht erreichbar: %s", wifi, msg)
                    self.lost_since = self.lost_since or now
                    self.start_ap()
            return

        # Client-Betrieb
        if self.active(CON_WIFI):
            self.lost_since = None
        else:
            self.lost_since = self.lost_since or now
            if now - self.lost_since > LOST_GRACE:
                log.warning("WLAN seit %d s weg -> Access Point", now - self.lost_since)
                self.start_ap()

    def write_status(self):
        st = {
            "mode": self.mode,
            "ap_ssid": self.ap_ssid,
            "ap_ip": AP_IP,
            "ssid": self.wifi_ssid_configured() if self.mode == "client" else (
                self.ap_ssid if self.mode == "ap" else None),
            "wifi_ssid": self.wifi_ssid_configured(),
            "ip": self.ip("eth0") if self.mode == "ethernet" else self.ip() if self.mode == "client" else AP_IP,
            "online": self.check_online(),
            "lan_name": self.mdns_name(),
            "scan": self.scan,
            "apply": self.apply,
            "updated": time.time(),
        }
        config.atomic_write(config.NET_STATUS, json.dumps(st, ensure_ascii=False))

    def check_reset(self):
        """Werksreset: Datei 'apoaidtv-reset.txt' auf die Boot-Partition der SD-Karte legen
        (am Windows-PC sichtbar). Löscht Passwort und WLAN, behält Apothekendaten."""
        import glob
        # auch 'apoaidtv-reset.txt.txt' (Windows blendet Dateiendungen oft aus) oder ohne Endung
        for path in glob.glob("/boot/firmware/apoaidtv-reset*") + glob.glob("/boot/apoaidtv-reset*"):
            if os.path.isfile(path):
                log.warning("Werksreset angefordert (%s)", path)
                cfg = config.load()
                cfg.update(configured=False, password_hash="", password_salt="",
                           ap_password=config.initial_ap_password())
                config.save(cfg)
                try:
                    u = pwd.getpwnam("kiosk")
                    os.chown(config.CONFIG, u.pw_uid, u.pw_gid)
                except KeyError:
                    pass
                nm("connection", "delete", CON_WIFI)
                os.remove(path)

    def run(self):
        os.makedirs(config.RUN, exist_ok=True)
        self.check_reset()
        sh("iw", "reg", "set", "DE")
        sh("rfkill", "unblock", "wifi")
        log.info("Start, Access-Point-Name %s, Wartungsfenster %s", self.ap_ssid, self.boot_window)
        sdnotify.ready()
        while True:
            try:
                self.tick()
            except Exception as e:  # nie sterben – lieber beim nächsten Durchlauf erneut
                log.exception("Fehler: %s", e)
            try:
                self.write_status()
            except Exception as e:
                log.warning("Status nicht geschrieben: %s", e)
            sdnotify.watchdog()
            time.sleep(5)


def main():
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s", stream=sys.stdout)
    NetMan().run()


if __name__ == "__main__":
    main()
