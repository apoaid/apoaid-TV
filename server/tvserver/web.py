"""Webserver: Verwaltungsoberfläche (mit Passwort) und Schnittstelle für die Bildschirme."""
import errno
import hashlib
import http.server
import json
import mimetypes
import os
import re
import secrets
import shutil
import socket
import socketserver
import threading
import time
import urllib.parse
import urllib.request

from . import aktualisierung, daten, erkennung, kollage, medien, sicherung
from .daten import neue_id

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
GEMEINSAM = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "gemeinsam")
SITZUNG_DAUER = 12 * 3600
ONLINE_FRIST = 75            # so lange nach der letzten Meldung gilt ein Bildschirm als verbunden
UPLOAD_MAX = 8 * 1024 ** 3
VERSION = "0.1"
try:
    with open(os.path.join(os.path.dirname(WEB), "..", "VERSION")) as _f:
        VERSION = _f.read().strip()
except OSError:
    pass


# ---------------------------------------------------------------- Pi-Programm für das Auto-Update
BASIS = os.path.dirname(GEMEINSAM)          # enthält client/, gemeinsam/, VERSION


def _programm_modul():
    """client/tvclient/programm.py – dieselbe Rechnung wie auf dem Pi (None, wenn client/ fehlt)."""
    pfad = os.path.join(BASIS, "client", "tvclient", "programm.py")
    if not os.path.isfile(pfad):
        return None
    import importlib.util
    spec = importlib.util.spec_from_file_location("apoaidtv_programm", pfad)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Programm:
    """Fingerabdruck (höchstens alle 60 s neu gerechnet) und Paket des Pi-Programms."""

    def __init__(self):
        self.mod = _programm_modul()
        self.sperre = threading.Lock()
        self._fa, self._zeit, self._paket = None, 0, (None, b"")

    def fingerabdruck(self):
        if not self.mod:
            return None
        with self.sperre:
            if time.time() - self._zeit > 60:
                try:
                    self._fa = self.mod.fingerabdruck(BASIS)
                except OSError:
                    self._fa = None
                self._zeit = time.time()
            return self._fa

    def paket(self):
        fa = self.fingerabdruck()
        with self.sperre:
            if fa and self._paket[0] != fa:
                self._paket = (fa, self.mod.paket(BASIS))
            return self._paket


class App:
    def __init__(self, ablage, protokoll, werkstatt, kollagen=None):
        self.a = ablage
        self.log = protokoll
        self.werkstatt = werkstatt
        self.kollagen = kollagen
        self.programm = Programm()   # Pi-Programm für das Auto-Update
        self.sicherung = sicherung.Sicherung(ablage, protokoll)
        self.sicherung.bei_wiederhergestellt = self.nach_wiederherstellung
        self.aktualisierung = aktualisierung.Aktualisierung(ablage, protokoll, VERSION, BASIS)
        self.sitzungen = {}
        self.befehle = {}       # klient-id -> [befehle]
        self.fotos = {}         # klient-id -> (zeit, jpeg-bytes)
        self.port = 80
        threading.Thread(target=self._waechter, daemon=True, name="waechter").start()

    # ------------------------------------------------------------ Senden
    def entwurf(self):
        return {"layouts": self.a.d["layouts"], "kampagnen": self.a.d["kampagnen"]}

    def ungesendet(self):
        g = self.a.d["gesendet"]
        return json.dumps(self.entwurf(), sort_keys=True) != json.dumps(
            {"layouts": g.get("layouts", {}), "kampagnen": g.get("kampagnen", {})}, sort_keys=True)

    def senden(self, grund="Knopfdruck"):
        with self.a.sperre:
            g = self.a.d["gesendet"]
            neu = json.loads(json.dumps(self.entwurf()))
            g.update(stand=g.get("stand", 0) + 1, zeit=time.time(), **neu)
            self.a.speichern()
        self.log(f"An die Bildschirme gesendet ({grund}), Stand {g['stand']}")
        self.kollagen_pflegen()
        for kid in list(self.a.d["klienten"]):
            self.befehl(kid, "abgleich")
        return g["stand"]

    # ------------------------------------------------------------ Fotokollagen als Video
    def kollagen_pflegen(self):
        """Für jedes Kollage-Layout (Entwurf und gesendet) das Video anfordern, Überflüssiges löschen."""
        if not self.kollagen:
            return
        behalten = set()
        for quelle in (self.a.d["layouts"], self.a.d["gesendet"].get("layouts", {})):
            for lay in list(quelle.values()):
                s = self.kollagen.anfordern(lay)
                if s:
                    behalten.add(s)
        self.kollagen.aufraeumen(behalten)

    def kollage_fertig(self):
        """Ein Video ist fertig: Bildschirme holen den neuen Plan (darin steht jetzt das Video)."""
        for kid in list(self.a.d["klienten"]):
            self.befehl(kid, "abgleich")

    def kollage_stand(self):
        """Für die Oberfläche: Zustand des Videos je Layout."""
        aus = {}
        if not self.kollagen:
            return aus
        for lid, lay in self.a.d["layouts"].items():
            z = self.kollagen.zustand(lay)
            if z:
                aus[lid] = z
        return aus

    def befehl(self, kid, was):
        """Befehl vormerken (holt der Bildschirm beim nächsten Melden ab) und gleich direkt
        an den Pi schicken, damit z. B. ein Bildschirmfoto nicht bis zu 20 s auf sich warten lässt."""
        self.befehle.setdefault(kid, []).append(was)
        k = self.a.d["klienten"].get(kid) or {}
        if not k.get("ip") or time.time() - k.get("zuletzt", 0) > ONLINE_FRIST:
            return

        def schicken():
            try:
                roh = json.dumps({"befehl": was, "token": k.get("token", "")}).encode()
                port = f":{k['port']}" if k.get("port") and k["port"] != 80 else ""
                req = urllib.request.Request(f"http://{_url_host(k['ip'])}{port}/api/server/befehl", data=roh,
                                             headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=4) as r:
                    if json.load(r).get("ok"):
                        liste = self.befehle.get(kid) or []
                        if was in liste:
                            liste.remove(was)
            except Exception:
                pass    # dann eben beim nächsten Melden
        threading.Thread(target=schicken, daemon=True).start()

    def nach_wiederherstellung(self):
        """Nach dem Zurückspielen eines Backups: offene Umwandlungen anstoßen, Bildschirme abgleichen."""
        for mid, m in list(self.a.d["medien"].items()):
            if m.get("status") in ("wartet", "läuft"):
                self.werkstatt.einreihen(mid)
        self.kollagen_pflegen()
        for kid in list(self.a.d["klienten"]):
            self.befehl(kid, "abgleich")

    def _waechter(self):
        """Verbindungen beobachten und stündlich senden."""
        online = {}
        letzte_stunde = time.localtime().tm_hour
        while True:
            time.sleep(15)
            jetzt = time.time()
            try:
                self.sicherung.faellig()
            except Exception as e:
                self.log(f"Automatisches Backup: {e}", "fehler")
            # neue Server-Version auf GitHub? (eigener Faden, das Netz kann dauern)
            threading.Thread(target=self.aktualisierung.faellig, daemon=True).start()
            try:   # Kollagen, deren Fotos gerade erst fertig umgewandelt wurden, nachrechnen
                self.kollagen_pflegen()
            except Exception as e:
                self.log(f"Kollagen prüfen: {e}", "fehler")
            for kid, k in list(self.a.d["klienten"].items()):
                ist = jetzt - k.get("zuletzt", 0) < ONLINE_FRIST
                war = online.get(kid)
                if war is True and not ist:
                    self.log(f"Verbindung verloren: {k['name']}", "warnung", kid)
                    k["verbunden_seit"] = None
                online[kid] = ist
            stunde = time.localtime().tm_hour
            if stunde != letzte_stunde:
                letzte_stunde = stunde
                if self.a.d["einstellungen"].get("senden_stuendlich", True) and self.ungesendet():
                    self.senden("stündlich")

    # ------------------------------------------------------------ Plan je Bildschirm
    def ziele(self, kampagne):
        z = kampagne.get("ziele") or {}
        ids = set(z.get("klienten") or [])
        gruppen = set(z.get("gruppen") or [])
        for kid, k in self.a.d["klienten"].items():
            if k.get("gruppe") and k["gruppe"] in gruppen:
                ids.add(kid)
        if z.get("alle"):
            ids |= set(self.a.d["klienten"])
        return ids

    def plan(self, kid):
        k = self.a.d["klienten"][kid]
        g = self.a.d["gesendet"]
        e = self.a.d["einstellungen"]
        (lb, lh), ausrichtung = self.a.leinwand_fuer(k)
        hd = k.get("modell_klasse") in ("pi4", "pi5", "pc")
        kampagnen, medien = [], {}

        def medium(mid, seite=None):
            m = self.a.d["medien"].get(mid) if mid else None
            if not m or m.get("status") != "fertig":
                return
            if m.get("typ") == "pdf":
                schluessel, datei = f"{mid}#{seite or 1}", m["dateien"].get(f"s{seite or 1}")
            else:
                schluessel = mid
                datei = m["dateien"].get("bild") or (m["dateien"].get("hd") if hd else None) or m["dateien"].get("sd")
            if datei:
                pfad = os.path.join(daten.MEDIEN, datei)
                medien[schluessel] = {"datei": datei, "typ": "video" if m["typ"] == "video" else "bild",
                                      "dauer": m.get("dauer", 0),
                                      "groesse": os.path.getsize(pfad) if os.path.exists(pfad) else 0}

        def eintrag(ein, quelle):
            lay = quelle.get(ein.get("layout"))
            if not lay:
                return None
            lay = dict(lay, format=lay.get("format") or e["ausrichtung"])
            for el in lay.get("elemente", []):
                medium(el.get("medium"), el.get("seite"))
            kv = self.kollagen.video(lay, hd) if self.kollagen and lay.get("kollage") else None
            if kv and kv[1]:
                schl = "kollage:" + kv[0]
                pfad = os.path.join(daten.MEDIEN, kv[1])
                medien[schl] = {"datei": kv[1], "typ": "video", "dauer": kv[2],
                                "groesse": os.path.getsize(pfad) if os.path.exists(pfad) else 0}
                lay["kollage_video"] = schl
            medium(lay.get("hintergrund_bild"))
            return {"layout": lay, "dauer": ein.get("dauer") or e.get("standard_dauer", 10),
                    "video_ende": bool(ein.get("video_ende"))}

        for kp in g.get("kampagnen", {}).values():
            if not kp.get("aktiv", True) or kid not in self.ziele(kp):
                continue
            eintraege = [x for x in (eintrag(ein, g["layouts"]) for ein in kp.get("eintraege", [])) if x]
            if eintraege:
                kampagnen.append({"id": kp["id"], "name": kp["name"], "start": kp.get("start"),
                                  "ende": None if kp.get("ohne_ende") else kp.get("ende"),
                                  "tage": kp.get("tage"), "von": kp.get("von"), "bis": kp.get("bis"),
                                  "prioritaet": kp.get("prioritaet", 3), "endlos": kp.get("endlos", True),
                                  "version": kp.get("geaendert", 0), "eintraege": eintraege})
        # Layouts auf Abruf: laufen nie von selbst, nur über die Übersicht am Touchscreen.
        # Gesendeter Stand, sonst (noch nie gesendet) der Entwurf – ausgewählt ist es ja ausdrücklich.
        bedarf = []
        for ein in e.get("bedarf") or []:
            quelle = g["layouts"] if ein.get("layout") in g.get("layouts", {}) else self.a.d["layouts"]
            x = eintrag(ein, quelle)
            if x:
                bedarf.append(x)
        standard = e.get("standardbild_hoch" if ausrichtung == "hoch" else "standardbild_quer") or ""
        medium(standard)
        p = {"leinwand": [lb, lh], "ausrichtung": ausrichtung, "standardbild": standard if standard in medien else "", "aufloesung": f"{max(lb, lh)}x{min(lb, lh)}",
             "ton": bool(k.get("ton")), "titel": e.get("titel"), "name": k["name"],
             "uhr": {"von": e.get("uhr_von") or "19:57", "bis": e.get("uhr_bis") or "20:10"} if e.get("uhr_einblenden", True) else None,
             "uebersicht_sek": int(e.get("uebersicht_sek") or 45), "bedarf": bedarf,
             "kampagnen": kampagnen, "medien": medien}
        p["stand"] = hashlib.sha1(json.dumps(p, sort_keys=True).encode()).hexdigest()[:16]
        return p


MAX_TEILE = 500   # je Layout; dieselbe Zahl steht in server/web/app.js


def _url_host(ip):
    return f"[{ip}]" if ":" in ip else ip


def _json_antwort(handler, obj, code=200, kopf=None):
    roh = json.dumps(obj, ensure_ascii=False).encode()
    handler.send_response(code)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(roh)))
    handler.send_header("Cache-Control", "no-store")
    for k, v in (kopf or {}).items():
        handler.send_header(k, v)
    handler.end_headers()
    handler.wfile.write(roh)


def _speicher(ordner):
    try:
        u = shutil.disk_usage(ordner)
        return {"gesamt": u.total, "frei": u.free}
    except OSError:
        return None


class Fehler(Exception):
    def __init__(self, text, code=400):
        super().__init__(text)
        self.code = code


def bauen(app):
    a, log = app.a, app.log

    class H(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "ApoAidTV"

        def log_message(self, *args):
            pass

        # ---------------- Hilfen
        def body(self, maximal=5 * 1024 * 1024):
            n = int(self.headers.get("Content-Length") or 0)
            if n > maximal:
                raise Fehler("zu groß", 413)
            roh = self.rfile.read(n) if n else b""
            if not roh:
                return {}
            try:
                return json.loads(roh)
            except ValueError:
                raise Fehler("ungültige Daten")

        def sitzung(self):
            c = self.headers.get("Cookie") or ""
            m = re.search(r"tvsitzung=([0-9a-f]{40})", c)
            if not m:
                return None
            t = m.group(1)
            ablauf = app.sitzungen.get(t)
            if not ablauf or ablauf < time.time():
                app.sitzungen.pop(t, None)
                return None
            app.sitzungen[t] = time.time() + SITZUNG_DAUER
            return t

        def klient_token(self, q):
            kid = q.get("id", [""])[0]
            tok = q.get("token", [""])[0] or self.headers.get("X-Token", "")
            k = a.d["klienten"].get(kid)
            if k and tok and secrets.compare_digest(k.get("token", ""), tok):
                return kid
            return None

        def datei_senden(self, pfad, typ=None, cache="no-cache"):
            try:
                groesse = os.path.getsize(pfad)
                f = open(pfad, "rb")
            except OSError:
                return self.send_error(404)
            with f:
                typ = typ or mimetypes.guess_type(pfad)[0] or "application/octet-stream"
                anfang, ende = 0, groesse - 1
                bereich = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
                if bereich and groesse:
                    if bereich.group(1):
                        anfang = int(bereich.group(1))
                        if bereich.group(2):
                            ende = min(int(bereich.group(2)), groesse - 1)
                    elif bereich.group(2):
                        anfang = max(0, groesse - int(bereich.group(2)))
                    if anfang > ende:
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{groesse}")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {anfang}-{ende}/{groesse}")
                else:
                    self.send_response(200)
                self.send_header("Content-Type", typ)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(ende - anfang + 1))
                self.send_header("Cache-Control", cache)
                self.end_headers()
                if self.command == "HEAD":
                    return
                f.seek(anfang)
                rest = ende - anfang + 1
                try:
                    while rest > 0:
                        stueck = f.read(min(1 << 20, rest))
                        if not stueck:
                            break
                        self.wfile.write(stueck)
                        rest -= len(stueck)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        # ---------------- GET
        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            try:
                self._get()
            except Fehler as e:
                _json_antwort(self, {"fehler": str(e)}, e.code)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _get(self):
            u = urllib.parse.urlsplit(self.path)
            q = urllib.parse.parse_qs(u.query)
            pfad = u.path
            if pfad in ("/", "/index.html"):
                return self.datei_senden(os.path.join(WEB, "index.html"), "text/html; charset=utf-8")
            if pfad.startswith("/static/"):
                name = os.path.basename(pfad)
                ordner = GEMEINSAM if name == "darstellung.js" else WEB
                return self.datei_senden(os.path.join(ordner, name), cache="no-cache")
            if pfad == "/api/gesund":
                return _json_antwort(self, {"ok": True, "version": VERSION})
            if pfad == "/api/status":
                return _json_antwort(self, {"angemeldet": bool(self.sitzung()),
                                            "passwort_gesetzt": a.passwort_gesetzt(),
                                            "titel": a.d["einstellungen"]["titel"], "version": VERSION})
            # ----- Bildschirme
            if pfad == "/api/klient/plan":
                kid = self.klient_token(q)
                if not kid:
                    raise Fehler("unbekannter Bildschirm", 403)
                return _json_antwort(self, app.plan(kid))
            if pfad == "/api/klient/programm":    # Auto-Update der Bildschirme
                if not self.klient_token(q):
                    raise Fehler("unbekannter Bildschirm", 403)
                fa, inhalt = app.programm.paket()
                if not fa:
                    raise Fehler("kein Programm für die Bildschirme vorhanden", 404)
                self.send_response(200)
                self.send_header("Content-Type", "application/gzip")
                self.send_header("Content-Length", str(len(inhalt)))
                self.send_header("X-Programm", fa)
                self.end_headers()
                self.wfile.write(inhalt)
                return
            if pfad.startswith("/medien/"):
                name = os.path.basename(urllib.parse.unquote(pfad))
                if not (self.sitzung() or self.klient_token(q)):
                    raise Fehler("nicht angemeldet", 401)
                return self.datei_senden(os.path.join(daten.MEDIEN, name), cache="max-age=86400")
            if pfad.startswith("/original/"):
                if not self.sitzung():
                    raise Fehler("nicht angemeldet", 401)
                m = a.d["medien"].get(os.path.basename(pfad))
                if not m:
                    raise Fehler("unbekannt", 404)
                return self.datei_senden(os.path.join(daten.ROH, m["roh"]))
            # ----- Verwaltung
            if not self.sitzung():
                raise Fehler("nicht angemeldet", 401)
            if pfad == "/api/alles":
                return _json_antwort(self, self.alles())
            if pfad == "/api/sicherung/herunterladen":     # Backup direkt in den Browser
                tmp = os.path.join(daten.ORDNER, "backup-tmp")
                os.makedirs(tmp, exist_ok=True)
                name = app.sicherung.dateiname()
                datei = os.path.join(tmp, name)
                if not app.sicherung.sperre.acquire(blocking=False):
                    raise Fehler("Es läuft schon ein Backup oder eine Wiederherstellung")
                try:
                    app.sicherung.lauf = {"art": "backup", "text": "Backup zum Herunterladen wird erstellt …", "fortschritt": 0}
                    groesse = app.sicherung.zip_schreiben(datei)
                    app.sicherung.lauf = None
                    with a.sperre:
                        a.d["sicherung_stand"] = {"zeit": time.time(), "ort": "heruntergeladen (" + name + ")",
                                                  "groesse": groesse, "art": "manuell"}
                        a.speichern()
                    log(f"Backup heruntergeladen: {name} ({groesse / 1e6:.0f} MB)")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/zip")
                    self.send_header("Content-Length", str(groesse))
                    self.send_header("Content-Disposition", f'attachment; filename="{urllib.parse.quote(name)}"')
                    self.end_headers()
                    with open(datei, "rb") as f:
                        shutil.copyfileobj(f, self.wfile, 1 << 20)
                finally:
                    app.sicherung.lauf = None
                    app.sicherung.sperre.release()
                    if os.path.exists(datei):
                        os.remove(datei)       # eigene Zwischendatei
                return
            if pfad == "/api/protokoll":
                return _json_antwort(self, log.letzte(int(q.get("n", ["300"])[0]), q.get("klient", [None])[0]))
            if pfad == "/api/foto":
                kid = q.get("id", [""])[0]
                f = app.fotos.get(kid)
                if not f:
                    raise Fehler("noch kein Bild", 404)
                self.send_response(200)
                self.send_header("Content-Type", "image/png" if f[1][:4] == b"\x89PNG" else "image/jpeg")
                self.send_header("Content-Length", str(len(f[1])))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(f[1])
                return
            raise Fehler("unbekannt", 404)

        def alles(self):
            jetzt = time.time()
            kl = {}
            for kid, k in a.d["klienten"].items():
                x = {kk: vv for kk, vv in k.items() if kk != "token"}
                x["online"] = jetzt - k.get("zuletzt", 0) < ONLINE_FRIST
                x["foto"] = app.fotos.get(kid, (0,))[0]
                kl[kid] = x
            g = a.d["gesendet"]
            return {"einstellungen": a.d["einstellungen"], "leinwand": a.leinwand(),
                    "medien": a.d["medien"], "layouts": a.d["layouts"], "kampagnen": a.d["kampagnen"],
                    "klienten": kl, "gruppen": a.d["gruppen"],
                    "gesendet": {"stand": g.get("stand", 0), "zeit": g.get("zeit", 0)},
                    "ungesendet": app.ungesendet(), "werkstatt": app.werkstatt.laufend,
                    "jetzt": jetzt, "version": VERSION, "adressen": erkennung.eigene_adressen(),
                    "port": app.port, "kollagen": app.kollage_stand(), "programm": app.programm.fingerabdruck(),
                    "sicherung": app.sicherung.fuer_oberflaeche(), "aktualisierung": app.aktualisierung.fuer_oberflaeche(), "speicher": _speicher(daten.ORDNER)}

        # ---------------- POST
        def do_POST(self):
            try:
                self._post()
            except Fehler as e:
                _json_antwort(self, {"fehler": str(e)}, e.code)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _post(self):
            u = urllib.parse.urlsplit(self.path)
            q = urllib.parse.parse_qs(u.query)
            pfad = u.path
            # ----- ohne Anmeldung
            if pfad == "/api/anmelden":
                d = self.body()
                if not a.passwort_gesetzt():
                    pw = d.get("passwort") or ""
                    if len(pw) < 6:
                        raise Fehler("Bitte mindestens 6 Zeichen wählen.")
                    a.passwort_setzen(pw)
                    log("Passwort für die Oberfläche festgelegt")
                elif not a.passwort_pruefen(d.get("passwort")):
                    time.sleep(1.5)
                    log(f"Falsches Passwort von {self.client_address[0]}", "warnung")
                    raise Fehler("Passwort falsch.", 403)
                t = secrets.token_hex(20)
                app.sitzungen[t] = time.time() + SITZUNG_DAUER
                return _json_antwort(self, {"ok": True}, kopf={
                    "Set-Cookie": f"tvsitzung={t}; Path=/; HttpOnly; SameSite=Strict; Max-Age={SITZUNG_DAUER}"})
            if pfad == "/api/klient/melden":
                return _json_antwort(self, self.melden(self.body()))
            if pfad == "/api/klient/foto":
                kid = self.klient_token(q)
                if not kid:
                    raise Fehler("unbekannter Bildschirm", 403)
                n = int(self.headers.get("Content-Length") or 0)
                if n > 4 * 1024 * 1024:
                    raise Fehler("zu groß", 413)
                app.fotos[kid] = (time.time(), self.rfile.read(n))
                return _json_antwort(self, {"ok": True})
            # ----- Verwaltung
            if not self.sitzung():
                raise Fehler("nicht angemeldet", 401)
            if pfad == "/api/abmelden":
                app.sitzungen.pop(self.sitzung(), None)
                return _json_antwort(self, {"ok": True})
            if pfad == "/api/hochladen":
                return _json_antwort(self, self.hochladen(q))
            if pfad == "/api/sicherung/hochladen":      # Backup-Datei aus dem Browser zurückspielen
                return _json_antwort(self, self.backup_hochladen())
            if pfad.startswith("/api/sicherung/"):      # ohne a.sperre (Netzwerk kann dauern)
                return _json_antwort(self, self.sichern(pfad, self.body()) or {"ok": True})
            if pfad.startswith("/api/aktualisierung/"):
                return _json_antwort(self, self.aktualisieren(pfad, self.body()))
            d = self.body()
            with a.sperre:
                antwort = self.verwalten(pfad, d)
            return _json_antwort(self, antwort if antwort is not None else {"ok": True})

        # ---------------- Bildschirm meldet sich
        def melden(self, d):
            kid = str(d.get("id") or "")[:40]
            if not re.fullmatch(r"[A-Za-z0-9_-]{6,40}", kid):
                raise Fehler("ungültige Kennung")
            jetzt = time.time()
            with a.sperre:
                k = a.d["klienten"].get(kid)
                neu_token = None
                if not k:
                    k = {"id": kid, "name": (d.get("name") or f"Bildschirm {len(a.d['klienten']) + 1}")[:60],
                         "gruppe": "", "farbe": a.naechste_farbe(), "ton": False, "angelegt": jetzt,
                         "token": secrets.token_hex(16)}
                    a.d["klienten"][kid] = k
                    neu_token = k["token"]
                    log(f"Neuer Bildschirm angemeldet: {k['name']} ({self.client_address[0]})", "info", kid)
                    a.speichern()
                elif not secrets.compare_digest(k.get("token", ""), str(d.get("token") or "")):
                    if d.get("token"):
                        raise Fehler("Kennung passt nicht", 403)
                    # Bildschirm wurde neu aufgesetzt (Kennung gleich, Schlüssel verloren)
                    k["token"] = neu_token = secrets.token_hex(16)
                    log(f"Bildschirm neu gekoppelt: {k['name']}", "info", kid)
                    a.speichern()
                if not k.get("verbunden_seit") or jetzt - k.get("zuletzt", 0) > ONLINE_FRIST:
                    k["verbunden_seit"] = jetzt
                    if not neu_token:
                        log(f"Verbunden: {k['name']} ({self.client_address[0]})", "info", kid)
                k.update(zuletzt=jetzt, ip=self.client_address[0],
                         version=str(d.get("version") or "")[:20], modell=str(d.get("modell") or "")[:80],
                         modell_klasse=str(d.get("modell_klasse") or "")[:10],
                         port=int(d["port"]) if str(d.get("port") or "").isdigit() and 0 < int(d["port"]) < 65536 else 80,
                         system=str(d.get("system") or "pi")[:10],
                         geraet=str(d.get("hostname") or "")[:60], spielt=d.get("spielt"),
                         plan_stand=d.get("plan_stand"), cache=d.get("cache"), temp=d.get("temp"),
                         uhr_abweichung=round(jetzt - float(d.get("zeit") or jetzt), 1),
                         bildschirm=d.get("bildschirm"),
                         speicher={k2: d["speicher"].get(k2) for k2 in ("gesamt", "frei", "medien", "laedt")} if isinstance(d.get("speicher"), dict) else None,
                         programm=str(d.get("programm") or "")[:20] or None)
                for meldung in (d.get("meldungen") or [])[:20]:
                    log(f"{k['name']}: {str(meldung)[:300]}", "info" if str(meldung).startswith("Programm wird aktualisiert") else "warnung", kid)
                plan = app.plan(kid)
            befehle = app.befehle.pop(kid, [])
            out = {"ok": True, "plan_stand": plan["stand"], "zeit": time.time(), "befehle": befehle,
                   "name": k["name"], "programm": app.programm.fingerabdruck()}
            if neu_token:
                out["token"] = neu_token
            return out

        # ---------------- Hochladen (Datei als roher Inhalt, Name im Parameter)
        def hochladen(self, q):
            name = os.path.basename(q.get("name", ["datei"])[0])[:150] or "datei"
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > UPLOAD_MAX:
                raise Fehler("Datei leer oder zu groß", 413)
            mid = neue_id("m")
            endung = os.path.splitext(name)[1].lower()[:8]
            roh = mid + endung
            ziel = os.path.join(daten.ROH, roh)
            frei = shutil.disk_usage(daten.ROH).free
            if frei < n * 3 + 500 * 1024 ** 2:
                raise Fehler("Zu wenig Speicherplatz auf dem Server", 507)
            rest = n
            with open(ziel + ".teil", "wb") as f:
                while rest > 0:
                    stueck = self.rfile.read(min(1 << 20, rest))
                    if not stueck:
                        break
                    f.write(stueck)
                    rest -= len(stueck)
            if rest:
                os.remove(ziel + ".teil")
                raise Fehler("Hochladen abgebrochen")
            os.replace(ziel + ".teil", ziel)
            with a.sperre:
                a.d["medien"][mid] = {"id": mid, "name": os.path.splitext(name)[0], "datei_name": name,
                                      "roh": roh, "groesse": n, "erstellt": time.time(), "status": "wartet",
                                      "fortschritt": 0, "typ": "video" if endung in medien.VIDEO_ENDUNGEN else "pdf" if endung in medien.PDF_ENDUNGEN else "bild",
                                      "dateien": {}}
                a.speichern()
            log(f"Hochgeladen: {name} ({n / 1024 / 1024:.1f} MB)")
            app.werkstatt.einreihen(mid)
            return {"ok": True, "id": mid}

        # ---------------- Server-Aktualisierung
        def aktualisieren(self, pfad, d):
            ak = app.aktualisierung
            if pfad == "/api/aktualisierung/einstellungen":
                with a.sperre:
                    ak.einstellungen()["automatisch"] = bool(d.get("automatisch"))
                    a.speichern()
                log("Automatische Aktualisierung " + ("an" if d.get("automatisch") else "aus"))
            elif pfad == "/api/aktualisierung/pruefen":
                ak.pruefen()
                if ak.fehler:
                    raise Fehler(ak.fehler)
            elif pfad == "/api/aktualisierung/starten":
                try:
                    if not ak.neu:
                        ak.pruefen()
                    ak.starten()
                except RuntimeError as x:
                    raise Fehler(str(x))
            else:
                raise Fehler("unbekannt", 404)
            return {"ok": True, "aktualisierung": ak.fuer_oberflaeche()}

        # ---------------- Backup
        def sichern(self, pfad, d):
            s = app.sicherung
            try:
                if pfad == "/api/sicherung/einstellungen":
                    s.speichern(d)
                    log("Backup-Einstellungen gespeichert")
                    return
                if pfad == "/api/sicherung/erstellen":
                    s.im_hintergrund("manuell", (d.get("ordner") or "").strip().strip('"') or None)
                    return
                if pfad == "/api/sicherung/testen":
                    return {"ok": True, "text": s.testen()}
                if pfad == "/api/sicherung/liste":
                    return {"ok": True, "liste": s.liste(d.get("webdav") or None)}
                if pfad == "/api/sicherung/wiederherstellen":
                    if not (d.get("quelle") or "").strip():
                        raise Fehler("Bitte den Pfad der Backup-Datei angeben")
                    s.zurueck_im_hintergrund(d["quelle"].strip(), webdav=d.get("webdav") or None)
                    return
            except sicherung.Fehler as x:
                raise Fehler(str(x))
            except OSError as x:
                raise Fehler(f"{x.strerror or x}" + (f": {x.filename}" if getattr(x, "filename", None) else ""))
            raise Fehler("unbekannt", 404)

        def backup_hochladen(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0:
                raise Fehler("Datei leer")
            if app.sicherung.lauf:
                raise Fehler("Es läuft schon ein Backup oder eine Wiederherstellung")
            if shutil.disk_usage(daten.ORDNER).free < n * 2.2 + 500e6:
                raise Fehler("Zu wenig Speicherplatz auf dem Server", 507)
            tmp = os.path.join(daten.ORDNER, "backup-tmp")
            os.makedirs(tmp, exist_ok=True)
            ziel = os.path.join(tmp, "hochgeladen-" + secrets.token_hex(4) + ".zip")
            rest = n
            with open(ziel, "wb") as f:
                while rest > 0:
                    stueck = self.rfile.read(min(1 << 20, rest))
                    if not stueck:
                        break
                    f.write(stueck)
                    rest -= len(stueck)
            if rest:
                os.remove(ziel)
                raise Fehler("Hochladen abgebrochen")
            try:
                app.sicherung.zurueck_im_hintergrund(ziel, danach_entfernen=True)
            except sicherung.Fehler as x:
                os.remove(ziel)
                raise Fehler(str(x))
            return {"ok": True}

        # ---------------- Verwaltung
        def verwalten(self, pfad, d):
            def layout_sichern(l):
                """Ein Layout prüfen und in die Ablage legen (ohne zu speichern); liefert seine Nummer."""
                lid = l.get("id") or neue_id("l")
                alt = a.d["layouts"].get(lid, {})
                if len(l.get("elemente") or []) > MAX_TEILE:   # lieber melden als still abschneiden
                    raise Fehler(f"Ein Layout kann höchstens {MAX_TEILE} Teile haben, dieses hat {len(l['elemente'])}. Bitte auf mehrere Layouts verteilen.")
                a.d["layouts"][lid] = {"id": lid, "name": (l.get("name") or "Neues Layout")[:80],
                                       "hintergrund": l.get("hintergrund") or "#000000",
                                       "hintergrund_bild": l.get("hintergrund_bild") if l.get("hintergrund_bild") in a.d["medien"] else "",
                                       "hintergrund_anpassung": l.get("hintergrund_anpassung") or "fuellen",
                                       "format": "hoch" if l.get("format") == "hoch" else "quer" if l.get("format") == "quer"
                                                 else a.d["einstellungen"]["ausrichtung"],
                                       "kollage": bool(l.get("kollage")),
                                       "kollage_sek": max(2, min(600, int(l.get("kollage_sek") or 6))),
                                       "uebergang": str(l.get("uebergang") or "zufall")[:20],
                                       "reihenfolge": "zufall" if l.get("reihenfolge") == "zufall" else "fest",
                                       "elemente": [{k: el[k] for k in el if k in (
                                           "id", "typ", "medium", "x", "y", "b", "h", "text", "schrift", "farbe", "hg",
                                           "fett", "kursiv", "ausrichtung", "anpassung", "schriftart", "rund", "deckkraft", "ton",
                                           "senkrecht", "seite", "ausschnitt")} for el in l.get("elemente") or []],
                                       "geaendert": time.time(), "erstellt": alt.get("erstellt", time.time())}
                return lid

            if pfad == "/api/passwort":
                if not a.passwort_pruefen(d.get("alt")):
                    raise Fehler("Bisheriges Passwort falsch.", 403)
                if len(d.get("neu") or "") < 6:
                    raise Fehler("Bitte mindestens 6 Zeichen wählen.")
                a.passwort_setzen(d["neu"])
                log("Passwort geändert")
                return
            if pfad == "/api/einstellungen":
                e = a.d["einstellungen"]
                vorher = (e["breite"], e["hoehe"], e["ausrichtung"], e.get("hd_fassung"))
                uhr_vorher = json.dumps([e.get("uhr_einblenden", True), e.get("uhr_von"), e.get("uhr_bis"), e.get("uebersicht_sek"), e.get("bedarf")])
                for feld, typ in (("titel", str), ("breite", int), ("hoehe", int), ("ausrichtung", str),
                                  ("hd_fassung", bool), ("senden_stuendlich", bool), ("standard_dauer", int),
                                  ("hostname", str), ("standardbild_quer", str), ("standardbild_hoch", str),
                                  ("uhr_einblenden", bool), ("uhr_von", str), ("uhr_bis", str), ("uebersicht_sek", int)):
                    if feld in d:
                        e[feld] = typ(d[feld])
                if e["ausrichtung"] not in ("quer", "hoch"):
                    e["ausrichtung"] = "quer"
                e["breite"] = max(320, min(7680, e["breite"]))
                e["hoehe"] = max(240, min(4320, e["hoehe"]))
                e["hostname"] = re.sub(r"[^a-z0-9-]", "", e["hostname"].lower()) or "tv"
                e["uebersicht_sek"] = max(5, min(600, int(e.get("uebersicht_sek") or 45)))
                for f, std in (("uhr_von", "19:57"), ("uhr_bis", "20:10")):
                    m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(e.get(f) or "").strip())
                    e[f] = f"{int(m[1]):02d}:{m[2]}" if m and int(m[1]) < 24 and int(m[2]) < 60 else std
                if "bedarf" in d:
                    bekannt = set(a.d["layouts"]) | set(a.d["gesendet"].get("layouts", {}))
                    neu = []
                    for x in d.get("bedarf") or []:
                        if isinstance(x, dict) and x.get("layout") in bekannt:
                            try:
                                dauer = max(1, min(3600, int(x.get("dauer") or e.get("standard_dauer", 10))))
                            except (TypeError, ValueError):
                                dauer = e.get("standard_dauer", 10)
                            neu.append({"layout": x["layout"], "dauer": dauer, "video_ende": bool(x.get("video_ende"))})
                    e["bedarf"] = neu
                for f in ("standardbild_quer", "standardbild_hoch"):
                    if e.get(f) and e[f] not in a.d["medien"]:
                        e[f] = ""
                a.speichern()
                if any(f in d for f in ("standardbild_quer", "standardbild_hoch")) or \
                        uhr_vorher != json.dumps([e.get("uhr_einblenden", True), e.get("uhr_von"), e.get("uhr_bis"), e.get("uebersicht_sek"), e.get("bedarf")]):
                    for kid in list(a.d["klienten"]):
                        app.befehl(kid, "abgleich")
                geaendert = vorher != (e["breite"], e["hoehe"], e["ausrichtung"], e.get("hd_fassung"))
                log("Einstellungen gespeichert")
                return {"ok": True, "neu_rechnen_empfohlen": geaendert and bool(a.d["medien"])}
            if pfad == "/api/medien/neu_rechnen":
                ids = d.get("ids") or list(a.d["medien"])
                for mid in ids:
                    if mid in a.d["medien"]:
                        app.werkstatt.einreihen(mid)
                return {"ok": True, "anzahl": len(ids)}
            if pfad == "/api/medien/drehen":
                m = a.d["medien"].get(d.get("id"))
                if not m:
                    raise Fehler("unbekannt", 404)
                if m.get("typ") not in ("bild", "video"):
                    raise Fehler("Nur Bilder und Videos lassen sich drehen")
                if app.werkstatt.laufend == m["id"] or m.get("status") in ("wartet", "läuft"):
                    raise Fehler("Wird gerade umgewandelt – bitte warten, bis es fertig ist")
                schritt = {"rechts": 90, "links": 270, "um": 180}.get(d.get("richtung"), 90)
                m["drehen"] = (int(m.get("drehen") or 0) + schritt) % 360
                if schritt != 180:   # Rahmen in Layouts mitdrehen (Mitte bleibt, Seitenverhältnis tauscht)
                    for l in a.d["layouts"].values():
                        W, H = app.kollagen.leinwand(l) if app.kollagen else a.leinwand()
                        for el in l.get("elemente", []):
                            if el.get("medium") != m["id"] or (l.get("kollage") and el.get("b") == 100 and el.get("h") == 100):
                                continue
                            bp, hp = el["h"] * H / 100, el["b"] * W / 100
                            f = min(1.0, W / bp, H / hp)
                            nb, nh = round(bp * f / W * 100, 1), round(hp * f / H * 100, 1)
                            mx, my = el["x"] + el["b"] / 2, el["y"] + el["h"] / 2
                            el.update(b=nb, h=nh, x=round(min(100 - nb, max(0, mx - nb / 2)), 1),
                                      y=round(min(100 - nh, max(0, my - nh / 2)), 1))
                            el.pop("ausschnitt", None)
                a.speichern()
                app.werkstatt.einreihen(m["id"])
                log(f"Gedreht: {m['name']} ({m['drehen']}°)")
                return {"ok": True, "drehen": m["drehen"]}
            if pfad == "/api/medien/umbenennen":
                m = a.d["medien"].get(d.get("id"))
                if not m:
                    raise Fehler("unbekannt", 404)
                m["name"] = (d.get("name") or m["name"])[:150]
                a.speichern()
                return
            if pfad == "/api/medien/loeschen":
                # ein Medium (id) oder mehrere auf einmal (ids)
                ids = d["ids"] if isinstance(d.get("ids"), list) else [d.get("id")]
                with a.sperre:
                    weg = {i: a.d["medien"][i] for i in ids if isinstance(i, str) and i in a.d["medien"]}
                    if not weg:
                        raise Fehler("unbekannt", 404)
                    benutzt, benutzte_ids = [], set()
                    for l in a.d["layouts"].values():
                        drin = ({el.get("medium") for el in l.get("elemente", [])} | {l.get("hintergrund_bild")}) & set(weg)
                        if drin:
                            benutzt.append(l["name"])
                            benutzte_ids |= drin
                    if benutzt and not d.get("trotzdem"):
                        return {"ok": False, "benutzt": benutzt, "benutzte_ids": sorted(benutzte_ids)}
                    for m in weg.values():
                        app.werkstatt.abbrechen(m["id"])
                        for datei in list((m.get("dateien") or {}).values()) + list((m.get("klein") or {}).values()) + [m.get("vorschau")]:
                            if datei:
                                try:
                                    os.remove(os.path.join(daten.MEDIEN, datei))
                                except OSError:
                                    pass
                        try:
                            os.remove(os.path.join(daten.ROH, m["roh"]))
                        except (OSError, KeyError):
                            pass
                        del a.d["medien"][m["id"]]
                    for l in a.d["layouts"].values():
                        l["elemente"] = [el for el in l.get("elemente", []) if el.get("medium") not in weg]
                        if l.get("hintergrund_bild") in weg:
                            l["hintergrund_bild"] = ""
                    for f in ("standardbild_quer", "standardbild_hoch"):
                        if a.d["einstellungen"].get(f) in weg:
                            a.d["einstellungen"][f] = ""
                    a.speichern()
                namen = [m["name"] for m in weg.values()]
                log(f"Medium gelöscht: {namen[0]}" if len(namen) == 1 else
                    f"{len(namen)} Medien gelöscht: {', '.join(namen[:10])}{' …' if len(namen) > 10 else ''}")
                return {"ok": True, "anzahl": len(namen)}
            if pfad == "/api/layout/speichern":
                lid = layout_sichern(d.get("layout") or {})
                a.speichern()
                app.kollagen_pflegen()
                return {"ok": True, "id": lid}
            if pfad == "/api/layout/verteilen":
                # zu große Fotokollage auf mehrere Layouts verteilen; Texte stehen in jedem, Reihenfolge bleibt
                l = d.get("layout") or {}
                teile = [el for el in l.get("elemente") or [] if kollage.ist_teil(el)]
                texte = [el for el in l.get("elemente") or [] if not kollage.ist_teil(el)]
                platz = MAX_TEILE - len(texte)
                if not l.get("kollage") or not teile or platz < 1:
                    raise Fehler("Nur Fotokollagen lassen sich verteilen.")
                n = -(-len(teile) // platz)
                basis = re.sub(r"\s*\(\d+/\d+\)$", "", l.get("name") or "Neues Layout")[:65]
                ids = []
                with a.sperre:
                    for i in range(n):
                        stueck = teile[i * len(teile) // n:(i + 1) * len(teile) // n]
                        ids.append(layout_sichern(dict(l, id=l.get("id") if i == 0 else None, elemente=stueck + texte,
                                                       name=f"{basis} ({i + 1}/{n})" if n > 1 else basis)))
                    if d.get("kampagnen") and l.get("id"):
                        for k in a.d["kampagnen"].values():
                            if any(e.get("layout") == ids[0] for e in k.get("eintraege", [])):
                                k["eintraege"] = [x for e in k["eintraege"]
                                                  for x in ([dict(e, layout=y) for y in ids] if e.get("layout") == ids[0] else [e])]
                                k["geaendert"] = time.time()
                    a.speichern()
                app.kollagen_pflegen()
                log(f"Layout „{basis}“ auf {n} Layouts verteilt ({len(teile)} Teile)")
                return {"ok": True, "ids": ids}
            if pfad == "/api/layout/loeschen":
                lid = d.get("id")
                benutzt = [k["name"] for k in a.d["kampagnen"].values()
                           if any(e.get("layout") == lid for e in k.get("eintraege", []))]
                if benutzt and not d.get("trotzdem"):
                    return {"ok": False, "benutzt": benutzt}
                a.d["layouts"].pop(lid, None)
                for k in a.d["kampagnen"].values():
                    k["eintraege"] = [e for e in k.get("eintraege", []) if e.get("layout") != lid]
                a.speichern()
                app.kollagen_pflegen()
                return
            if pfad == "/api/kampagne/speichern":
                k = d.get("kampagne") or {}
                kid = k.get("id") or neue_id("k")
                a.d["kampagnen"][kid] = {
                    "id": kid, "name": (k.get("name") or "Neue Kampagne")[:80],
                    "aktiv": bool(k.get("aktiv", True)),
                    "prioritaet": max(1, min(5, int(k.get("prioritaet") or 3))),
                    "endlos": bool(k.get("endlos", True)),
                    "eintraege": [{"layout": e.get("layout"), "dauer": max(1, int(e.get("dauer") or 10)),
                                   "video_ende": bool(e.get("video_ende"))}
                                  for e in (k.get("eintraege") or []) if e.get("layout") in a.d["layouts"]],
                    "start": k.get("start") or time.strftime("%Y-%m-%dT%H:%M"),
                    "ende": k.get("ende") or "", "ohne_ende": bool(k.get("ohne_ende")),
                    "tage": [int(t) for t in (k.get("tage") or []) if 0 <= int(t) <= 6] or None,
                    "von": k.get("von") or "", "bis": k.get("bis") or "",
                    "ziele": {"klienten": [x for x in (k.get("ziele") or {}).get("klienten", []) if x in a.d["klienten"]],
                              "gruppen": [x for x in (k.get("ziele") or {}).get("gruppen", []) if x in a.d["gruppen"]],
                              "alle": bool((k.get("ziele") or {}).get("alle"))},
                    "geaendert": time.time()}
                a.speichern()
                return {"ok": True, "id": kid}
            if pfad == "/api/kampagne/loeschen":
                k = a.d["kampagnen"].pop(d.get("id"), None)
                # Löschen wirkt sofort, auch auf den Bildschirmen (nicht erst beim nächsten Senden)
                if a.d["gesendet"].get("kampagnen", {}).pop(d.get("id"), None):
                    a.d["gesendet"]["stand"] = a.d["gesendet"].get("stand", 0) + 1
                    for kid in list(a.d["klienten"]):
                        app.befehl(kid, "abgleich")
                a.speichern()
                if k:
                    log(f"Kampagne gelöscht: {k['name']} (läuft auf keinem Bildschirm mehr)")
                return
            if pfad == "/api/senden":
                return {"ok": True, "stand": app.senden()}
            if pfad == "/api/klient/speichern":
                k = a.d["klienten"].get(d.get("id"))
                if not k:
                    raise Fehler("unbekannt", 404)
                for feld in ("name", "gruppe", "farbe"):
                    if feld in d:
                        k[feld] = str(d[feld])[:60]
                if "ton" in d:
                    k["ton"] = bool(d["ton"])
                if "aufloesung" in d:
                    k["aufloesung"] = d["aufloesung"] if re.fullmatch(r"\d{3,4}x\d{3,4}", str(d["aufloesung"] or "")) else ""
                if "ausrichtung" in d:
                    k["ausrichtung"] = d["ausrichtung"] if d["ausrichtung"] in ("quer", "hoch") else ""
                a.speichern()
                return
            if pfad == "/api/klient/reihenfolge":   # Karten in der Übersicht umsortiert
                ids = d.get("ids")
                if not isinstance(ids, list):
                    raise Fehler("Reihenfolge fehlt")
                for i, kid in enumerate(x for x in ids if isinstance(x, str) and x in a.d["klienten"]):
                    a.d["klienten"][kid]["position"] = i
                a.speichern()
                return
            if pfad == "/api/klient/entfernen":
                k = a.d["klienten"].pop(d.get("id"), None)
                if k:
                    log(f"Bildschirm entfernt: {k['name']}")
                for kp in a.d["kampagnen"].values():
                    z = kp.get("ziele") or {}
                    z["klienten"] = [x for x in z.get("klienten", []) if x != d.get("id")]
                a.speichern()
                return
            if pfad == "/api/klient/befehl":
                if d.get("befehl") not in ("abgleich", "neu_laden", "neustart", "foto", "identifizieren"):
                    raise Fehler("unbekannter Befehl")
                ids = [d["id"]] if d.get("id") else list(a.d["klienten"])
                for kid in ids:
                    app.befehl(kid, d["befehl"])
                return
            if pfad == "/api/gruppe/speichern":
                gid = d.get("id") or neue_id("g")
                a.d["gruppen"][gid] = {"id": gid, "name": (d.get("name") or "Gruppe")[:60]}
                a.speichern()
                return {"ok": True, "id": gid}
            if pfad == "/api/gruppe/loeschen":
                a.d["gruppen"].pop(d.get("id"), None)
                for k in a.d["klienten"].values():
                    if k.get("gruppe") == d.get("id"):
                        k["gruppe"] = ""
                a.speichern()
                return
            raise Fehler("unbekannt", 404)

    return H


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"   # unter Windows hieße das: Port doppelt belegen
    request_queue_size = 64

    def __init__(self, adresse, handler):
        # IPv4 und IPv6 zugleich: Windows löst "localhost" zuerst als ::1 auf
        if socket.has_ipv6 and adresse[0] == "":
            try:
                self.address_family = socket.AF_INET6
                super().__init__(("::", adresse[1]), handler)
                return
            except OSError as e:
                if getattr(e, "errno", None) in (errno.EADDRINUSE, 10048):
                    raise
                self.address_family = socket.AF_INET
        super().__init__(adresse, handler)

    def server_bind(self):
        if self.address_family == socket.AF_INET6:
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()

    def get_request(self):
        sock, adr = self.socket.accept()
        if adr and str(adr[0]).startswith("::ffff:"):
            adr = (adr[0][7:],) + tuple(adr[1:2])
        return sock, adr
