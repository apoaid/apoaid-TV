"""ApoAid TV – Dienst auf dem Bildschirm-Pi (läuft als Benutzer kiosk).

  * sucht den Server (tv.local, Rundruf, feste Adresse) und meldet sich alle 20 s
  * lädt Plan und Medien in den Zwischenspeicher – der Fernseher spielt auch ohne Server weiter
  * liefert dem Kiosk-Browser die Abspielseite (/anzeige) und die Medien
  * Einrichtungsseite (/einrichtung) für WLAN, Name und Serveradresse (Handy, Captive Portal)
"""
import http.server
import json
import logging
import os
import platform
import re
import secrets
import shutil
import socket
import socketserver
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config, programm, sdnotify

try:
    from . import qr          # python3-segno (auf dem Pi installiert)
except ImportError:
    qr = None

log = logging.getLogger("agent")
WEB = os.path.join(config.BASE, "client", "web")
GEMEINSAM = os.path.join(config.BASE, "gemeinsam")
AUFLOESUNG = os.path.join(config.RUN, "aufloesung")
FERTIG = os.path.join(config.STATE, "fertig.json")    # überlebt Neustarts (Chromium läuft inkognito)   # liest kiosk-start.sh
PORT = int(os.environ.get("APOAIDTV_PORT", "80"))
TAKT = 20                  # Sekunden zwischen zwei Meldungen an den Server
SUCH_PORT = 47820
OWN_HOSTS = {"localhost", "127.0.0.1", "10.42.0.1"}
UPDATE = os.path.join(config.STATE, "update")          # hier legt der Agent eine neue Fassung bereit
UPDATE_WUNSCH = os.path.join(config.RUN, "update")     # startet apoaidtv-update.path (root, update.sh)
UPDATE_PAUSE = 3600                                    # nach einem Fehlversuch erst in einer Stunde wieder
OWN_NAME = re.compile(r"apoaidtv(-\d+)?(\.local)?|notdienst(-\d+)?(\.local)?")


def version(fingerabdruck=None):
    """z. B. "0.1-3fa2c91" (Programmversion und Fingerabdruck der installierten Dateien)."""
    try:
        with open(os.path.join(config.BASE, "VERSION")) as f:
            v = f.read().strip()
    except OSError:
        v = "?"
    return v + ("-" + fingerabdruck[:7] if fingerabdruck else "")


WINDOWS = os.name == "nt"


def modell():
    try:
        with open("/proc/device-tree/model") as f:
            m = f.read().strip("\0 \n")
    except OSError:
        m = (f"Windows-PC {platform.release()}" if WINDOWS else platform.machine()) + " " + platform.node()
    klasse = "pc"
    if "Raspberry Pi 5" in m:
        klasse = "pi5"
    elif "Raspberry Pi 4" in m or "Compute Module 4" in m or "Raspberry Pi 400" in m:
        klasse = "pi4"
    elif "Raspberry Pi" in m:
        klasse = "pi3"
    return m, klasse


def temperatur():
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            return round(int(f.read()) / 1000)
    except (OSError, ValueError):
        return None


class Abgleich(threading.Thread):
    """Verbindung zum Server: suchen, melden, Plan und Medien holen."""

    def __init__(self, agent):
        super().__init__(daemon=True, name="abgleich")
        self.ag = agent
        self.server = None           # "adresse:port"
        self.verbunden = False
        self.fehler = ""
        self.letzte_meldung = 0
        self.wecker = threading.Event()
        self.meldungen = []
        self.laedt = None            # {"datei", "fertig", "gesamt"}
        self.uhr_versatz = 0.0       # Serverzeit - eigene Zeit

    # ---------------- Suchen
    def _gesund(self, adresse):
        try:
            with urllib.request.urlopen(f"http://{adresse}/api/gesund", timeout=4) as r:
                return json.load(r).get("ok") is True
        except (OSError, ValueError):
            return False

    def _rundruf(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.settimeout(2.5)
        try:
            s.sendto(b"APOAIDTV-SUCHE", ("255.255.255.255", SUCH_PORT))
            ende = time.time() + 2.5
            while time.time() < ende:
                daten, (absender, _) = s.recvfrom(2048)
                try:
                    a = json.loads(daten)
                except ValueError:
                    continue
                if a.get("apoaidtv"):
                    return f"{absender}:{int(a.get('port') or 80)}"
        except OSError:
            pass
        finally:
            s.close()
        return None

    def finden(self):
        cfg = self.ag.cfg
        if cfg.get("server"):                    # feste Adresse aus der Einrichtung
            adr = cfg["server"].strip()
            if ":" not in adr:
                adr += ":80"
            if self._gesund(adr):
                return adr
            # nicht erreichbar -> trotzdem selbst suchen (z. B. Server umgezogen)
        kandidaten = []
        if self.server:
            kandidaten.append(self.server)
        if cfg.get("server_gefunden") and cfg["server_gefunden"] not in kandidaten:
            kandidaten.append(cfg["server_gefunden"])
        for adr in kandidaten:
            if self._gesund(adr):
                return adr
        name = os.environ.get("APOAIDTV_SERVERNAME", "tv.local")
        try:
            ip = socket.getaddrinfo(name, 80, socket.AF_INET)[0][4][0]
            if self._gesund(f"{ip}:80"):
                return f"{ip}:80"
        except OSError:
            pass
        return self._rundruf()

    # ---------------- Melden
    def _post(self, pfad, daten, timeout=10):
        req = urllib.request.Request(f"http://{self.server}{pfad}", data=json.dumps(daten).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)

    def _get_json(self, pfad):
        with urllib.request.urlopen(f"http://{self.server}{pfad}", timeout=20) as r:
            return json.load(r)

    def melden(self):
        cfg = self.ag.cfg
        m, klasse = modell()
        plan = self.ag.plan or {}
        platte = shutil.disk_usage(config.CACHE)
        frei = platte.free
        belegt = sum(os.path.getsize(os.path.join(config.CACHE, f)) for f in os.listdir(config.CACHE))
        daten = {"id": self.ag.id, "token": cfg.get("token", ""), "name": cfg.get("name") or socket.gethostname(),
                 "version": self.ag.version, "modell": m, "modell_klasse": klasse, "hostname": socket.gethostname(),
                 "spielt": self.ag.spielt, "plan_stand": plan.get("stand"), "temp": temperatur(),
                 "cache": f"{belegt / 1e6:.0f} MB Medien, {frei / 1e9:.1f} GB frei", "zeit": time.time(),
                 "bildschirm": self.ag.bildschirm, "meldungen": self.meldungen[:10], "programm": self.ag.programm,
                 "port": PORT, "system": "windows" if WINDOWS else "pi"}
        daten["speicher"] = {"gesamt": platte.total, "frei": frei, "medien": belegt}
        if self.laedt:
            daten["speicher"]["laedt"] = f"lädt {self.laedt['datei']} ({self.laedt['fertig'] * 100 // max(1, self.laedt['gesamt'])} %)"
            daten["cache"] += f" – lädt {self.laedt['datei']} ({self.laedt['fertig'] * 100 // max(1, self.laedt['gesamt'])} %)"
        t0 = time.time()
        a = self._post("/api/klient/melden", daten)
        self.uhr_versatz = a.get("zeit", time.time()) - (t0 + time.time()) / 2
        self.meldungen = self.meldungen[10:]
        aendern = False
        if a.get("token"):
            cfg["token"] = a["token"]
            aendern = True
        if cfg.get("server_gefunden") != self.server and not cfg.get("server"):
            cfg["server_gefunden"] = self.server
            aendern = True
        if aendern:
            self.ag.cfg_speichern()
        self.ag.servername = a.get("name") or self.ag.servername
        for b in a.get("befehle", []):
            self.ag.befehl(b)
        return a

    # ---------------- Plan und Medien
    def plan_holen(self):
        cfg = self.ag.cfg
        q = urllib.parse.urlencode({"id": self.ag.id, "token": cfg["token"]})
        plan = self._get_json(f"/api/klient/plan?{q}")
        os.makedirs(config.CACHE, exist_ok=True)
        fehlen = []
        for mid, m in plan.get("medien", {}).items():
            ziel = os.path.join(config.CACHE, m["datei"])
            if not os.path.exists(ziel) or (m.get("groesse") and os.path.getsize(ziel) != m["groesse"]):
                fehlen.append(m)
        gesamt = sum(m.get("groesse", 0) for m in fehlen)
        frei = shutil.disk_usage(config.CACHE).free
        if gesamt + 300e6 > frei:
            self._aufraeumen(plan, alles=True)
            frei = shutil.disk_usage(config.CACHE).free
            if gesamt + 300e6 > frei:
                raise RuntimeError(f"Zu wenig Speicher auf der SD-Karte ({gesamt / 1e6:.0f} MB nötig, {frei / 1e6:.0f} MB frei)")
        for m in fehlen:
            self._laden(m, q)
        config.atomic_write(config.PLAN, json.dumps(plan, ensure_ascii=False))
        try:     # gewünschte Auflösung für kiosk-start.sh (stellt den HDMI-Ausgang darauf ein)
            wunsch = plan.get("aufloesung") or "1920x1080"
            if not os.path.exists(AUFLOESUNG) or open(AUFLOESUNG).read().strip() != wunsch:
                config.atomic_write(AUFLOESUNG, wunsch)
        except OSError:
            pass
        self.ag.plan = plan
        self._aufraeumen(plan)
        log.info("Plan %s übernommen (%d Kampagnen, %d Dateien neu)", plan["stand"], len(plan["kampagnen"]), len(fehlen))

    def _laden(self, m, q):
        ziel = os.path.join(config.CACHE, m["datei"])
        teil = ziel + ".teil"
        self.laedt = {"datei": m["datei"], "fertig": 0, "gesamt": m.get("groesse", 0)}
        try:
            with urllib.request.urlopen(f"http://{self.server}/medien/{urllib.parse.quote(m['datei'])}?{q}", timeout=30) as r, \
                    open(teil, "wb") as f:
                while True:
                    stueck = r.read(1 << 20)
                    if not stueck:
                        break
                    f.write(stueck)
                    self.laedt["fertig"] += len(stueck)
                f.flush()
                os.fsync(f.fileno())
            if m.get("groesse") and os.path.getsize(teil) != m["groesse"]:
                raise RuntimeError(f"{m['datei']} unvollständig")
            os.replace(teil, ziel)
        finally:
            self.laedt = None
            if os.path.exists(teil):
                os.remove(teil)

    def _aufraeumen(self, plan, alles=False):
        """Dateien, die kein Plan mehr braucht, aus dem Zwischenspeicher entfernen."""
        noetig = {m["datei"] for m in plan.get("medien", {}).values()}
        alt = self.ag.plan or {}
        noetig |= {m["datei"] for m in alt.get("medien", {}).values()} if not alles else set()
        for f in os.listdir(config.CACHE):
            if f not in noetig and not f.endswith(".teil"):
                try:
                    os.remove(os.path.join(config.CACHE, f))
                except OSError:
                    pass

    # ---------------- Auto-Update: hat der Server eine andere Fassung des Programms?
    def update_pruefen(self, soll):
        if not soll or soll == self.ag.programm or os.path.exists(UPDATE_WUNSCH):
            return
        merk = os.path.join(UPDATE, "versuch.json")
        versuch = config.read_json(merk, {}) or {}
        if versuch.get("programm") == soll and time.time() - versuch.get("zeit", 0) < UPDATE_PAUSE:
            return       # gerade erst versucht (z. B. update.sh hat abgebrochen)
        os.makedirs(UPDATE, exist_ok=True)
        config.atomic_write(merk, json.dumps({"programm": soll, "zeit": time.time(), "von": self.ag.programm}))
        log.info("Neue Programmfassung auf dem Server: %s (installiert: %s)", soll, self.ag.programm)
        q = urllib.parse.urlencode({"id": self.ag.id, "token": self.ag.cfg["token"]})
        with urllib.request.urlopen(f"http://{self.server}/api/klient/programm?{q}", timeout=120) as r:
            inhalt = r.read()
            angeboten = r.headers.get("X-Programm")
        neu = os.path.join(UPDATE, "neu")
        if os.path.isdir(neu):
            shutil.rmtree(neu)          # Reste eines früheren Versuchs (nur eigene Arbeitskopie)
        programm.auspacken(inhalt, neu)
        ist = programm.fingerabdruck(neu)
        if ist not in (soll, angeboten):
            raise RuntimeError(f"Paket beschädigt (Fingerabdruck {ist} statt {soll})")
        if not os.path.isfile(os.path.join(neu, "client", "tvclient", "agent.py")):
            raise RuntimeError("Paket unvollständig")
        config.atomic_write(UPDATE_WUNSCH, ist)
        self.meldungen.append(f"Programm wird aktualisiert ({self.ag.programm[:7]} → {ist[:7]}), Bildschirm startet gleich neu")
        log.info("Programm %s bereitgelegt, update.sh übernimmt", ist)

    # ---------------- Schleife
    def run(self):
        while True:
            try:
                self.runde()
            except Exception as e:
                log.exception("Abgleich: %s", e)
            self.wecker.wait(TAKT)
            self.wecker.clear()

    def runde(self):
        netz = config.read_json(config.NET_STATUS, {}) or {}
        if netz and netz.get("mode") not in ("client", "ethernet"):
            self.verbunden, self.fehler = False, "Kein WLAN (Einrichtungsmodus)"
            return
        if not self.server or not self.verbunden:
            self.server = self.finden()
            if not self.server:
                self.verbunden = False
                self.fehler = "Server nicht gefunden"
                return
            log.info("Server gefunden: %s", self.server)
        try:
            antwort = self.melden()
        except urllib.error.HTTPError as e:
            if e.code == 403:      # Server kennt uns nicht mehr mit diesem Schlüssel -> neu koppeln
                self.ag.cfg["token"] = ""
                self.ag.cfg_speichern()
            self.verbunden, self.fehler = False, f"Server lehnt ab ({e.code})"
            return
        except OSError as e:
            self.verbunden, self.fehler = False, f"Server nicht erreichbar ({e})"
            self.server = None
            return
        self.verbunden, self.fehler = True, ""
        self.letzte_meldung = time.time()
        try:
            self.update_pruefen(antwort.get("programm"))
        except Exception as e:
            self.meldungen.append(f"Programm-Update fehlgeschlagen: {e}")
            log.warning("Programm-Update fehlgeschlagen: %s", e)
        stand = (self.ag.plan or {}).get("stand")
        if antwort.get("plan_stand") != stand or self.ag.abgleich_erzwingen:
            self.ag.abgleich_erzwingen = False
            try:
                self.plan_holen()
                self.melden()     # neuen Stand gleich zurückmelden
            except Exception as e:
                self.meldungen.append(f"Abgleich fehlgeschlagen: {e}")
                log.warning("Plan/Medien nicht geladen: %s", e)


class Agent:
    def __init__(self):
        os.makedirs(config.CACHE, exist_ok=True)
        self.cfg = config.load()
        self.id = config.geraete_id()
        self.programm = programm.fingerabdruck(config.BASE)
        self.version = version(self.programm)
        self.plan = config.read_json(config.PLAN)
        try:     # gewünschte Auflösung für kiosk-start.sh auch nach einem Neustart sofort bereit
            config.atomic_write(AUFLOESUNG, (self.plan or {}).get("aufloesung") or "1920x1080")
        except OSError:
            pass
        self.spielt = None
        self.fertig = config.read_json(FERTIG, {}) or {}   # Kampagnen ohne "endlos": schon durchgelaufen
        self.bildschirm = None
        self.servername = ""
        self.overlay = None
        self.letzte_videofehler = None
        self.anzeige_fehler = set()      # Fehler der Abspielseite, die schon ans Server-Protokoll gingen
        self._videozeit = {}
        self.neu_laden = 0
        self.abgleich_erzwingen = False
        self.sitzungen = {}
        self.abgleich = Abgleich(self)

    # Das Werkspasswort (ap_password) legt netman an; hier nur die eigenen Felder zurückschreiben,
    # damit keiner der beiden Dienste die Änderung des anderen überschreibt.
    EIGENE = ("configured", "name", "server", "server_gefunden", "token")

    def cfg_speichern(self, passwort=False):
        platte = config.load()
        for k in self.EIGENE + (("password_hash", "password_salt", "ap_password") if passwort else ()):
            platte[k] = self.cfg.get(k, platte.get(k))
        config.save(platte)
        self.cfg = platte

    def ap_passwort(self):
        return config.load().get("ap_password") or ""

    def befehl(self, b):
        log.info("Befehl vom Server: %s", b)
        if b == "abgleich":
            self.abgleich_erzwingen = True
            self.abgleich.wecker.set()
        elif b == "neu_laden":
            self.neu_laden += 1
        elif b == "identifizieren":
            self.overlay = {"text": self.servername or self.cfg.get("name") or socket.gethostname(), "bis": time.time() + 20}
        elif b == "neustart":
            if WINDOWS:     # Schaufenster-PC neu starten (normale Benutzer dürfen das)
                subprocess.run(["shutdown", "/r", "/t", "15", "/c", "ApoAid TV: Neustart vom Server angefordert"],
                               creationflags=0x08000000)
            else:
                config.atomic_write(config.NEUSTART, str(time.time()))
        elif b == "foto":
            threading.Thread(target=self.foto, daemon=True).start()

    def videos_pruefen(self, videos):
        """Fehler oder stehende Videos (Zeit bewegt sich nicht) einmal ans Server-Protokoll melden."""
        for v in videos:
            src, zeit = v.get("src") or "?", v.get("zeit")
            if v.get("fehler"):
                problem = f"Video {src} spielt nicht (Fehler {v['fehler']})"
            elif not v.get("pause") and self._videozeit.get(src) == zeit:
                problem = f"Video {src} steht (bleibt bei {zeit} s)"
            else:
                problem = None
            self._videozeit[src] = zeit
            if problem and problem != self.letzte_videofehler:
                log.warning(problem)
                self.abgleich.meldungen.append(problem)
            self.letzte_videofehler = problem

    def foto_windows(self):
        """Bildschirmfoto unter Windows (halbe Größe, PNG) – mit PowerShell, ohne Zusatzprogramme."""
        ps = ("Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
              "$b=[Windows.Forms.SystemInformation]::VirtualScreen;"
              "$g=New-Object Drawing.Bitmap $b.Width,$b.Height;$d=[Drawing.Graphics]::FromImage($g);"
              "$d.CopyFromScreen($b.Left,$b.Top,0,0,$g.Size);"
              "$k=New-Object Drawing.Bitmap $g,([int]($b.Width/2)),([int]($b.Height/2));"
              "$m=New-Object IO.MemoryStream;$k.Save($m,[Drawing.Imaging.ImageFormat]::Png);"
              "[Console]::OpenStandardOutput().Write($m.ToArray(),0,$m.Length)")
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                           timeout=30, creationflags=0x08000000)
        return r

    def foto(self):
        try:
            if WINDOWS:
                r = self.foto_windows()
            else:
                env = dict(os.environ, XDG_RUNTIME_DIR=f"/run/user/{os.getuid()}", WAYLAND_DISPLAY="wayland-0")
                r = subprocess.run(["grim", "-s", "0.5", "-l", "1", "-"], capture_output=True, env=env, timeout=30)
            if r.returncode != 0 or not r.stdout:
                raise RuntimeError(r.stderr.decode(errors="replace")[:200] or "kein Bild")
            q = urllib.parse.urlencode({"id": self.id, "token": self.cfg.get("token", "")})
            req = urllib.request.Request(f"http://{self.abgleich.server}/api/klient/foto?{q}", data=r.stdout,
                                         headers={"Content-Type": "image/png"})
            urllib.request.urlopen(req, timeout=20).read()
        except Exception as e:
            self.abgleich.meldungen.append(f"Bildschirmfoto fehlgeschlagen: {e}")

    # ---------------- für die Anzeige
    def zustand(self):
        netz = config.read_json(config.NET_STATUS, {}) or {}
        ab = self.abgleich
        z = {"stand": (self.plan or {}).get("stand"), "verbunden": ab.verbunden, "server": ab.server,
             "fehler": ab.fehler, "name": self.servername or self.cfg.get("name") or socket.gethostname(),
             "uhr_versatz": ab.uhr_versatz, "fertig": self.fertig, "neu_laden": self.neu_laden, "version": self.version,
             "netz": {k: netz.get(k) for k in ("mode", "ssid", "ip", "lan_name", "wifi_ssid")}, "laedt": ab.laedt,
             "spielt_da": self.bildschirm is not None}
        if self.overlay and self.overlay["bis"] > time.time():
            z["overlay"] = self.overlay["text"]
        if not WINDOWS and (netz.get("mode") == "ap" or (not netz and not self.cfg.get("configured"))):
            ssid = netz.get("ap_ssid") or "ApoAidTV"
            pw = self.ap_passwort()
            z["einrichtung"] = {"ssid": ssid, "passwort": pw,
                                "qr": qr.svg(qr.wifi_text(ssid, pw)) if qr and pw else "",
                                "url": "http://10.42.0.1/einrichtung", "eingerichtet": bool(netz.get("wifi_ssid"))}
        return z

    def anzeige_plan(self):
        p = json.loads(json.dumps(self.plan or {}))
        medien = {}
        for mid, m in (p.get("medien") or {}).items():
            if os.path.exists(os.path.join(config.CACHE, m["datei"])):
                medien[mid] = dict(m, url="/cache/" + m["datei"])
        p["medien"] = medien
        return p

    # ---------------- Einrichtung
    def einrichtung_status(self):
        netz = config.read_json(config.NET_STATUS, {}) or {}
        ab = self.abgleich
        return {"configured": bool(self.cfg.get("configured")), "name": self.cfg.get("name") or "",
                "servername": self.servername, "server": self.cfg.get("server") or "", "server_gefunden": ab.server,
                "verbunden": ab.verbunden, "fehler": ab.fehler, "netz": netz, "version": self.version,
                "id": self.id, "modell": modell()[0], "plan": {"stand": (self.plan or {}).get("stand"),
                "kampagnen": [k["name"] for k in (self.plan or {}).get("kampagnen", [])]},
                "passwort_gesetzt": bool(self.cfg.get("password_hash"))}


def bauen(ag):
    class H(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def lokal(self):
            return self.client_address[0] in ("127.0.0.1", "::1")

        def antwort(self, obj, code=200, kopf=None):
            roh = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(roh)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (kopf or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(roh)

        def umleiten(self, ziel):
            self.send_response(302)
            self.send_header("Location", ziel)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def datei(self, pfad, typ=None, cache="no-cache"):
            try:
                groesse = os.path.getsize(pfad)
                f = open(pfad, "rb")
            except OSError:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            with f:
                typ = typ or {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                              ".svg": "image/svg+xml", ".mp4": "video/mp4", ".jpg": "image/jpeg",
                              ".png": "image/png", ".css": "text/css"}.get(os.path.splitext(pfad)[1], "application/octet-stream")
                anfang, ende = 0, groesse - 1
                b = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
                if b and groesse:
                    if b.group(1):
                        anfang = int(b.group(1))
                        if b.group(2):
                            ende = min(int(b.group(2)), groesse - 1)
                    elif b.group(2):
                        anfang = max(0, groesse - int(b.group(2)))
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {anfang}-{ende}/{groesse}")
                else:
                    self.send_response(200)
                self.send_header("Content-Type", typ)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(max(0, ende - anfang + 1)))
                self.send_header("Cache-Control", cache)
                self.end_headers()
                f.seek(anfang)
                rest = ende - anfang + 1
                try:
                    while rest > 0:
                        s = f.read(min(1 << 20, rest))
                        if not s:
                            break
                        self.wfile.write(s)
                        rest -= len(s)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        def angemeldet(self):
            if not ag.cfg.get("configured"):
                return True     # Ersteinrichtung: Schutz ist das WLAN-Passwort des Einrichtungs-WLANs
            m = re.search(r"tvgeraet=([0-9a-f]{32})", self.headers.get("Cookie") or "")
            return bool(m and ag.sitzungen.get(m.group(1), 0) > time.time())

        def body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > 100_000:
                return {}
            try:
                return json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return {}

        def do_GET(self):
            u = urllib.parse.urlsplit(self.path)
            pfad = u.path
            host = (self.headers.get("Host") or "").split(":")[0].lower()
            if pfad == "/api/health":
                return self.antwort({"ok": True})
            if pfad == "/anzeige" and self.lokal():
                return self.datei(os.path.join(WEB, "anzeige.html"))
            if pfad.startswith("/static/"):
                n = os.path.basename(pfad)
                return self.datei(os.path.join(GEMEINSAM if n == "darstellung.js" else WEB, n))
            if pfad.startswith("/cache/") and self.lokal():
                return self.datei(os.path.join(config.CACHE, os.path.basename(urllib.parse.unquote(pfad))), cache="max-age=3600")
            if pfad == "/api/anzeige/zustand" and self.lokal():
                return self.antwort(ag.zustand())
            if pfad == "/api/anzeige/plan" and self.lokal():
                return self.antwort(ag.anzeige_plan())
            # Captive Portal: fremde Namen (Handy prüft z. B. captive.apple.com) -> Einrichtung
            if host and host not in OWN_HOSTS and not OWN_NAME.fullmatch(host) and not re.fullmatch(r"[\d.]+", host):
                return self.umleiten("http://10.42.0.1/einrichtung")
            if pfad in ("/", "/einrichtung"):
                return self.datei(os.path.join(WEB, "einrichtung.html"))
            if pfad == "/api/einrichtung/status":
                st = ag.einrichtung_status()
                st["angemeldet"] = self.angemeldet()
                if not st["angemeldet"]:
                    st = {k: st[k] for k in ("configured", "angemeldet", "passwort_gesetzt", "version")}
                return self.antwort(st)
            return self.umleiten("/einrichtung")

        def do_POST(self):
            pfad = urllib.parse.urlsplit(self.path).path
            d = self.body()
            if pfad == "/api/anzeige/fehler" and self.lokal():
                art, text = str(d.get("art") or "")[:20], str(d.get("text") or "")[:600]
                if art in ("start", "zustand", "geste"):
                    log.info("Abspielseite: %s", text)
                else:
                    log.warning("Abspielseite (%s): %s", art, text)
                    if text not in ag.anzeige_fehler and len(ag.anzeige_fehler) < 20:   # ans Server-Protokoll, je Fehler einmal
                        ag.anzeige_fehler.add(text)
                        ag.abgleich.meldungen.append("Abspielseite: " + text[:300])
                return self.antwort({"ok": True})
            if pfad == "/api/anzeige/spielt" and self.lokal():
                ag.spielt = d.get("spielt")
                ag.bildschirm = d.get("bildschirm")
                return self.antwort({"ok": True})
            if pfad == "/api/anzeige/fertig" and self.lokal():
                kid, lauf = str(d.get("id") or "")[:40], str(d.get("lauf") or "")[:200]
                if kid and ag.fertig.get(kid) != lauf:
                    ag.fertig[kid] = lauf
                    gueltig = {k["id"] for k in (ag.plan or {}).get("kampagnen", [])}
                    ag.fertig = {k: v for k, v in ag.fertig.items() if k in gueltig or k == kid}
                    config.atomic_write(FERTIG, json.dumps(ag.fertig))
                return self.antwort({"ok": True})
            if pfad == "/api/anzeige/diagnose" and self.lokal():
                ag.videos_pruefen(d if isinstance(d, list) else [])
                return self.antwort({"ok": True})
            if pfad == "/api/einrichtung/anmelden":
                pw = d.get("passwort") or ""
                ok = config.check_password(ag.cfg, pw) if ag.cfg.get("password_hash") else \
                    secrets.compare_digest(pw, ag.ap_passwort())
                if not ok:
                    time.sleep(1.5)
                    return self.antwort({"fehler": "Passwort falsch."}, 403)
                t = secrets.token_hex(16)
                ag.sitzungen[t] = time.time() + 3600
                return self.antwort({"ok": True}, kopf={"Set-Cookie": f"tvgeraet={t}; Path=/; HttpOnly; SameSite=Strict"})
            if not self.angemeldet():
                return self.antwort({"fehler": "Bitte anmelden."}, 401)
            if pfad == "/api/einrichtung/speichern":
                if "name" in d:
                    ag.cfg["name"] = str(d["name"])[:60].strip()
                if "server" in d:
                    ag.cfg["server"] = re.sub(r"^https?://", "", str(d["server"]).strip()).strip("/")[:80]
                    ag.abgleich.server = None
                    ag.abgleich.verbunden = False
                if d.get("passwort"):
                    if len(d["passwort"]) < 8:
                        return self.antwort({"fehler": "Das Passwort braucht mindestens 8 Zeichen (WLAN-Regel)."}, 400)
                    config.set_password(ag.cfg, d["passwort"])
                ag.cfg["configured"] = True
                ag.cfg_speichern(passwort=bool(d.get("passwort")))
                ag.abgleich.wecker.set()
                return self.antwort({"ok": True})
            if pfad == "/api/einrichtung/wlan_suchen":
                config.atomic_write(config.NET_REQUEST, json.dumps({"action": "scan"}))
                return self.antwort({"ok": True})
            if pfad == "/api/einrichtung/wlan":
                if not d.get("ssid"):
                    return self.antwort({"fehler": "Bitte ein WLAN wählen."}, 400)
                ag.cfg["configured"] = True
                ag.cfg_speichern()
                config.atomic_write(config.NET_REQUEST, json.dumps({"action": "connect", "ssid": d["ssid"],
                                                                     "password": d.get("password", "")}), mode=0o640)
                return self.antwort({"ok": True})
            if pfad == "/api/server/befehl":
                # Der Server schickt Befehle direkt (sonst erst beim nächsten Melden, bis zu 20 s)
                token = ag.cfg.get("token") or ""
                if not token or not secrets.compare_digest(token, str(d.get("token") or "")):
                    return self.antwort({"fehler": "nicht berechtigt"}, 403)
                if d.get("befehl") not in ("abgleich", "neu_laden", "neustart", "foto", "identifizieren"):
                    return self.antwort({"fehler": "unbekannter Befehl"}, 400)
                ag.befehl(d["befehl"])
                return self.antwort({"ok": True})
            if pfad == "/api/einrichtung/abgleich":
                ag.abgleich_erzwingen = True
                ag.abgleich.server = None
                ag.abgleich.verbunden = False
                ag.abgleich.wecker.set()
                return self.antwort({"ok": True})
            return self.antwort({"fehler": "unbekannt"}, 404)

    return H


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    # Pi: journald setzt die Uhrzeit selbst; unter Windows landet die Ausgabe in bildschirm.log
    logging.basicConfig(level=logging.INFO, format=("%(asctime)s " if os.name == "nt" else "") + "%(name)s: %(message)s", stream=sys.stdout)
    ag = Agent()
    srv = Server(("", PORT), bauen(ag))
    log.info("ApoAid TV Bildschirm %s, Kennung %s, Port %d", ag.version, ag.id, PORT)
    ag.abgleich.start()
    sdnotify.ready()
    srv.serve_forever()


if __name__ == "__main__":
    main()
