"""Backup und Wiederherstellung des Servers.

Ein Backup ist eine Zip-Datei mit allem, was der Server weiß:
  apoaidtv-backup.json   Kennzeichen (Version, Zeitpunkt, Titel)
  tv.json                Einstellungen, Medienliste, Layouts, Kampagnen, Bildschirme, Passwort
  hochgeladen/...        die Originale
  medien/...             die umgewandelten Fassungen (dann muss nach dem Zurückspielen nichts neu gerechnet werden)

Ziele: ein Ordner (auch Netzwerkfreigabe \\\\pc\\freigabe – unter Windows mit Benutzer/Passwort per
„net use“; Dropbox, Google Drive, OneDrive: deren Sync-Ordner angeben) oder WebDAV
(Nextcloud, ownCloud, MagentaCLOUD, HiDrive, pCloud, GMX/WEB.DE …).

Beim Zurückspielen wird nichts gelöscht: der bisherige Stand wandert in
<Datenordner>/vor-wiederherstellung-<Zeit>/.
"""
import base64
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

from . import daten

KENNUNG = "apoaidtv-backup.json"
MUSTER = re.compile(r"^ApoAidTV-Backup-.*\.zip$")
AUTO = re.compile(r"^ApoAidTV-Backup-auto-.*\.zip$")    # nur diese räumt das automatische Backup auf
WARNUNG_TAGE = 5
OHNE_FENSTER = 0x08000000 if os.name == "nt" else 0

STANDARD = {
    "modus": "manuell",            # manuell | automatisch
    "art": "ordner",               # ordner | webdav
    "ordner": "",                  # leer = Desktop
    "smb_benutzer": "", "smb_passwort": "",
    "webdav_url": "", "webdav_benutzer": "", "webdav_passwort": "",
    "uhrzeit": "02:00",            # automatisches Backup täglich um ...
    "behalten": 10,                # so viele automatische Backups am Ziel aufheben (0 = alle)
}
GEHEIM = ("smb_passwort", "webdav_passwort")


def desktop():
    """Standardziel für Backups von Hand: der Desktop. Der Windows-Dienst läuft als SYSTEM –
    dort ist der „Öffentliche Desktop“ gemeint, den jeder Benutzer auf seinem Desktop sieht."""
    if os.name == "nt":
        return os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "Desktop")
    for d in (os.path.expanduser("~/Schreibtisch"), os.path.expanduser("~/Desktop")):
        if os.path.isdir(d):
            return d
    return os.path.join(daten.ORDNER, "backups")


class Fehler(Exception):
    pass


class Sicherung:
    def __init__(self, ablage, protokoll):
        self.a = ablage
        self.log = protokoll
        self.lauf = None              # {"art", "text", "fortschritt"} solange ein Backup/Zurückspielen läuft
        self.ergebnis = None          # {"art", "ok", "text", "zeit"} – letzte Aktion für die Oberfläche
        self.bei_wiederhergestellt = None
        self.sperre = threading.Lock()
        with ablage.sperre:
            ablage.d.setdefault("erstellt", time.time())
            ablage.d.setdefault("sicherung", {})
            ablage.d.setdefault("sicherung_stand", {})

    # ------------------------------------------------------------ Einstellungen
    def einstellungen(self):
        e = dict(STANDARD)
        e.update(self.a.d.get("sicherung") or {})
        return e

    def fuer_oberflaeche(self):
        e = self.einstellungen()
        for g in GEHEIM:            # Passwörter nie an den Browser
            e[g + "_gesetzt"] = bool(e.pop(g))
        st = self.a.d.get("sicherung_stand") or {}
        letzte = st.get("zeit") or 0
        alter = (time.time() - (letzte or self.a.d.get("erstellt", time.time()))) / 86400
        warnung = None
        if st.get("fehler") and st.get("fehler_zeit", 0) > letzte:
            warnung = f"Das letzte Backup ist fehlgeschlagen: {st['fehler']}"
        elif alter >= WARNUNG_TAGE:
            warnung = (f"Seit {int(alter)} Tagen wurde kein Backup erstellt." if letzte else
                       f"Es wurde noch nie ein Backup erstellt (Server läuft seit {int(alter)} Tagen).")
        return {"einstellungen": e, "stand": st, "lauf": self.lauf, "desktop": desktop(), "ergebnis": self.ergebnis,
                "warnung": warnung, "windows": os.name == "nt"}

    def speichern(self, d):
        e = self.einstellungen()
        for k, v in STANDARD.items():
            if k not in d:
                continue
            if k in GEHEIM and d[k] in (None, "") and not d.get(k + "_loeschen"):
                continue           # leeres Passwortfeld = altes behalten
            e[k] = type(v)(d[k]) if not isinstance(v, int) else int(d[k] or 0)
        if e["modus"] not in ("manuell", "automatisch"):
            e["modus"] = "manuell"
        if e["art"] not in ("ordner", "webdav"):
            e["art"] = "ordner"
        if not re.match(r"^\d{1,2}:\d{2}$", e["uhrzeit"]):
            e["uhrzeit"] = "02:00"
        e["behalten"] = max(0, min(365, e["behalten"]))
        e["ordner"] = e["ordner"].strip().strip('"')
        e["webdav_url"] = e["webdav_url"].strip()
        if e["webdav_url"] and not e["webdav_url"].endswith("/"):
            e["webdav_url"] += "/"
        with self.a.sperre:
            self.a.d["sicherung"] = e
            self.a.speichern()

    # ------------------------------------------------------------ Backup erstellen
    def dateiname(self, art="manuell"):
        titel = re.sub(r"[^A-Za-z0-9äöüÄÖÜß_-]+", "-", self.a.d["einstellungen"].get("titel") or "ApoAidTV").strip("-")[:40]
        return f"ApoAidTV-Backup-{'auto-' if art == 'automatisch' else ''}{titel}-{time.strftime('%Y-%m-%d_%H%M')}.zip"

    def _inhalt(self):
        """Liste (Name im Zip, Pfad) – Originale und fertige Medien."""
        aus = []
        for unter, ordner in (("hochgeladen", daten.ROH), ("medien", daten.MEDIEN)):
            for n in sorted(os.listdir(ordner)):
                p = os.path.join(ordner, n)
                if os.path.isfile(p) and not n.endswith((".teil", ".teil.mp4", ".tmp")):
                    aus.append((f"{unter}/{n}", p))
        return aus

    def zip_schreiben(self, ziel):
        """Backup-Zip nach ziel (lokaler Pfad) schreiben, über ziel.teil (nie halbe Dateien)."""
        dateien = self._inhalt()
        gesamt = sum(os.path.getsize(p) for _, p in dateien) or 1
        fertig = 0
        teil = ziel + ".teil"
        with self.a.sperre:
            stand = json.dumps(self.a.d, ensure_ascii=False, indent=1)
        kennung = {"programm": "ApoAid TV", "version": _version(), "zeit": time.time(),
                   "titel": self.a.d["einstellungen"].get("titel"), "dateien": len(dateien), "groesse": gesamt}
        try:
            with zipfile.ZipFile(teil, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
                z.writestr(KENNUNG, json.dumps(kennung, ensure_ascii=False, indent=1))
                z.writestr("tv.json", stand)
                for name, p in dateien:
                    # Bilder/Videos sind schon gepackt – nur ablegen geht viel schneller
                    z.write(p, name, compress_type=zipfile.ZIP_STORED)
                    fertig += os.path.getsize(p)
                    if self.lauf:
                        self.lauf["fortschritt"] = round(fertig / gesamt * 100, 1)
            os.replace(teil, ziel)
        finally:
            if os.path.exists(teil):
                os.remove(teil)       # nur die eigene, halb geschriebene Datei
        return os.path.getsize(ziel)

    def erstellen(self, art="manuell", ordner=None):
        """Backup ans eingestellte Ziel (bzw. in ordner). Gibt (Ort, Größe) zurück."""
        if not self.sperre.acquire(blocking=False):
            raise Fehler("Es läuft schon ein Backup oder eine Wiederherstellung")
        e = self.einstellungen()
        name = self.dateiname(art)
        self.lauf = {"art": "backup", "text": "Backup wird erstellt …", "fortschritt": 0}
        t0 = time.time()
        try:
            if e["art"] == "webdav" and not ordner:
                tmp = os.path.join(daten.ORDNER, "backup-tmp")
                os.makedirs(tmp, exist_ok=True)
                lokal = os.path.join(tmp, name)
                try:
                    groesse = self.zip_schreiben(lokal)
                    self.lauf["text"] = "Backup wird hochgeladen …"
                    dav = WebDAV(e)
                    dav.ordner_anlegen()
                    dav.hochladen(lokal, name, lambda f: self.lauf.update(fortschritt=f))
                    ort = dav.url + name
                    if art == "automatisch":
                        dav.aufraeumen(e["behalten"])
                finally:
                    if os.path.exists(lokal):
                        os.remove(lokal)   # eigene Zwischendatei
            else:
                zielordner = ordner or e["ordner"] or desktop()
                self._smb_anmelden(zielordner, e)
                try:
                    os.makedirs(zielordner, exist_ok=True)
                except OSError as x:
                    raise Fehler(f"Ordner nicht erreichbar: {zielordner} ({x.strerror or x})")
                ort = os.path.join(zielordner, name)
                groesse = self.zip_schreiben(ort)
                if art == "automatisch" and not ordner:
                    self._aufraeumen_ordner(zielordner, e["behalten"])
            with self.a.sperre:
                self.a.d["sicherung_stand"] = {"zeit": time.time(), "ort": ort, "groesse": groesse, "art": art,
                                              "dauer": round(time.time() - t0)}
                self.a.speichern()
            self.log(f"Backup erstellt ({art}): {ort} ({groesse / 1e6:.0f} MB)")
            return ort, groesse
        except Exception as x:
            text = str(x) if isinstance(x, (Fehler, OSError)) else f"{type(x).__name__}: {x}"
            with self.a.sperre:
                st = self.a.d.setdefault("sicherung_stand", {})
                st.update(fehler=text[:300], fehler_zeit=time.time())
                self.a.speichern()
            self.log(f"Backup fehlgeschlagen ({art}): {text}", "fehler")
            raise Fehler(text)
        finally:
            self.lauf = None
            self.sperre.release()

    def im_hintergrund(self, art="manuell", ordner=None):
        if self.lauf:
            raise Fehler("Es läuft schon ein Backup oder eine Wiederherstellung")
        threading.Thread(target=self._sicher, args=(art, ordner), daemon=True, name="backup").start()

    def _sicher(self, art, ordner):
        try:
            ort, groesse = self.erstellen(art, ordner)
            self.ergebnis = {"art": "backup", "ok": True, "zeit": time.time(),
                             "text": f"Backup gespeichert: {ort} ({groesse / 1e6:.0f} MB)"}
        except Fehler as x:
            self.ergebnis = {"art": "backup", "ok": False, "zeit": time.time(), "text": f"Backup fehlgeschlagen: {x}"}

    def _webdav_zugang(self, webdav):
        """Zugang für die Wiederherstellung: eigenes WebDAV-Konto (z. B. auf einem neuen PC) oder das eingestellte Ziel.
        Bleibt das Passwort leer und ist es dieselbe Adresse wie beim Backup-Ziel, gilt das gespeicherte Passwort."""
        e = self.einstellungen()
        if not webdav:
            return e
        z = {"webdav_url": (webdav.get("url") or "").strip(), "webdav_benutzer": (webdav.get("benutzer") or "").strip(),
             "webdav_passwort": webdav.get("passwort") or ""}
        if z["webdav_url"] and not z["webdav_url"].endswith("/"):
            z["webdav_url"] += "/"
        if not z["webdav_passwort"] and z["webdav_url"] == e.get("webdav_url") and z["webdav_benutzer"] == e.get("webdav_benutzer"):
            z["webdav_passwort"] = e.get("webdav_passwort") or ""
        return z

    def zurueck_im_hintergrund(self, quelle, danach_entfernen=False, webdav=None):
        if self.lauf:
            raise Fehler("Es läuft schon ein Backup oder eine Wiederherstellung")

        def los():
            try:
                r = self.wiederherstellen(quelle, self.bei_wiederhergestellt, webdav)
                self.ergebnis = {"art": "wiederherstellen", "ok": True, "zeit": time.time(),
                                 "text": "Backup vom " + time.strftime("%d.%m.%Y %H:%M", time.localtime(r["zeit"] or 0)) +
                                         " ist zurückgespielt. Der bisherige Stand liegt in " + r["beiseite"]}
            except Fehler as x:
                self.ergebnis = {"art": "wiederherstellen", "ok": False, "zeit": time.time(),
                                 "text": f"Wiederherstellen fehlgeschlagen: {x}"}
            finally:
                if danach_entfernen and os.path.exists(quelle):
                    os.remove(quelle)      # die im Browser hochgeladene Kopie
        self.lauf = {"art": "wiederherstellen", "text": "Backup wird geprüft …", "fortschritt": 0}
        threading.Thread(target=los, daemon=True, name="wiederherstellen").start()

    def faellig(self):
        """Vom Wächter alle 15 s aufgerufen: automatisches Backup einmal am Tag ab der Uhrzeit
        (war der PC um diese Zeit aus, wird es beim nächsten Start nachgeholt)."""
        e = self.einstellungen()
        if e["modus"] != "automatisch" or self.lauf:
            return
        h, m = (int(x) for x in e["uhrzeit"].split(":"))
        jetzt = time.localtime()
        if (jetzt.tm_hour, jetzt.tm_min) < (h, m):
            return
        heute = time.strftime("%Y-%m-%d")
        st = self.a.d.get("sicherung_stand") or {}
        if st.get("auto_tag") == heute:
            return
        with self.a.sperre:
            self.a.d.setdefault("sicherung_stand", {})["auto_tag"] = heute
            self.a.speichern()
        self.im_hintergrund("automatisch")

    # ------------------------------------------------------------ Ziele
    def _smb_anmelden(self, ordner, e):
        if not ordner.startswith("\\\\"):
            return
        if os.name != "nt":
            raise Fehler("Netzwerkfreigaben (\\\\PC\\Freigabe) gehen direkt nur unter Windows. "
                         "Unter Linux/Docker die Freigabe ins System einhängen und den Ordner angeben.")
        teile = ordner.strip("\\").split("\\")
        if len(teile) < 2 or not e.get("smb_benutzer"):
            return
        freigabe = "\\\\" + teile[0] + "\\" + teile[1]
        r = subprocess.run(["net", "use", freigabe, e.get("smb_passwort") or "", "/user:" + e["smb_benutzer"],
                            "/persistent:no"], capture_output=True, creationflags=OHNE_FENSTER, timeout=60)
        if r.returncode != 0:
            text = (r.stderr or r.stdout).decode("cp850", "replace").strip()
            if "1219" not in text:      # schon verbunden (anderer Benutzer) – dann einfach versuchen
                raise Fehler(f"Anmeldung an {freigabe} fehlgeschlagen: {text[:200]}")

    def _aufraeumen_ordner(self, ordner, behalten):
        if behalten <= 0:
            return
        alte = sorted(n for n in os.listdir(ordner) if AUTO.match(n))
        for n in alte[:-behalten]:
            try:
                os.remove(os.path.join(ordner, n))
                self.log(f"Altes automatisches Backup entfernt: {n}")
            except OSError:
                pass

    def liste(self, webdav=None):
        """Backups am eingestellten Ziel bzw. im angegebenen WebDAV-Konto (für die Wiederherstellung)."""
        e = self.einstellungen()
        if webdav or e["art"] == "webdav":
            dav = WebDAV(self._webdav_zugang(webdav))
            return [{"name": n, "groesse": g, "ort": dav.url + n} for n, g in dav.liste()]
        ordner = e["ordner"] or desktop()
        self._smb_anmelden(ordner, e)
        if not os.path.isdir(ordner):
            return []
        return [{"name": n, "groesse": os.path.getsize(os.path.join(ordner, n)), "ort": os.path.join(ordner, n)}
                for n in sorted((n for n in os.listdir(ordner) if MUSTER.match(n)), reverse=True)]

    def testen(self):
        e = self.einstellungen()
        if e["art"] == "webdav":
            dav = WebDAV(e)
            dav.ordner_anlegen()
            return f"Verbindung zu {dav.url} klappt ({len(dav.liste())} Backups dort)."
        ordner = e["ordner"] or desktop()
        self._smb_anmelden(ordner, e)
        os.makedirs(ordner, exist_ok=True)
        probe = os.path.join(ordner, ".apoaidtv-schreibprobe")
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)               # eigene Probedatei
        return f"Ordner {ordner} ist beschreibbar."

    # ------------------------------------------------------------ Zurückspielen
    def wiederherstellen(self, quelle, bei_fertig=None, webdav=None):
        """quelle: Pfad einer Backup-Datei (lokal, Netzwerkfreigabe) oder WebDAV-Adresse."""
        if not self.sperre.acquire(blocking=False):
            raise Fehler("Es läuft schon ein Backup oder eine Wiederherstellung")
        self.lauf = {"art": "wiederherstellen", "text": "Backup wird geprüft …", "fortschritt": 0}
        tmp = None
        try:
            e = self.einstellungen()
            if re.match(r"^https?://", quelle):
                tmp = os.path.join(daten.ORDNER, "backup-tmp", "zurueck.zip")
                os.makedirs(os.path.dirname(tmp), exist_ok=True)
                self.lauf["text"] = "Backup wird heruntergeladen …"
                WebDAV(self._webdav_zugang(webdav)).herunterladen(quelle, tmp, lambda f: self.lauf.update(fortschritt=f))
                pfad = tmp
            else:
                pfad = quelle.strip().strip('"')
                self._smb_anmelden(os.path.dirname(pfad), e)
                if not os.path.isfile(pfad):
                    raise Fehler(f"Datei nicht gefunden: {pfad}")
            ergebnis = self._einspielen(pfad)
            if bei_fertig:
                bei_fertig()
            return ergebnis
        except Exception as x:
            text = str(x) if isinstance(x, (Fehler, OSError, zipfile.BadZipFile)) else f"{type(x).__name__}: {x}"
            self.log(f"Wiederherstellen fehlgeschlagen: {text}", "fehler")
            raise Fehler(text)
        finally:
            if tmp and os.path.exists(tmp):
                os.remove(tmp)          # eigene heruntergeladene Kopie
            self.lauf = None
            self.sperre.release()

    def _einspielen(self, pfad):
        with zipfile.ZipFile(pfad) as z:
            namen = z.namelist()
            if KENNUNG not in namen or "tv.json" not in namen:
                raise Fehler("Das ist keine ApoAid-TV-Backup-Datei")
            kennung = json.loads(z.read(KENNUNG))
            neu = json.loads(z.read("tv.json"))
            for n in namen:      # nur erwartete Einträge, keine Pfade nach außen
                t = n.split("/")
                if n not in (KENNUNG, "tv.json") and (len(t) != 2 or t[0] not in ("hochgeladen", "medien") or t[1] in ("", ".", "..")):
                    raise Fehler(f"Unerwarteter Eintrag im Backup: {n}")
            platz = sum(i.file_size for i in z.infolist())
            if shutil.disk_usage(daten.ORDNER).free < platz + 500e6:
                raise Fehler(f"Zu wenig Speicherplatz ({platz / 1e9:.1f} GB nötig)")
            # bisherigen Stand beiseitelegen (nicht löschen)
            alt = os.path.join(daten.ORDNER, "vor-wiederherstellung-" + time.strftime("%Y-%m-%d_%H%M%S"))
            os.makedirs(alt)
            self.lauf["text"] = "Bisheriger Stand wird beiseitegelegt …"
            with self.a.sperre:
                for n in ("tv.json", "medien", "hochgeladen"):
                    q = os.path.join(daten.ORDNER, n)
                    if os.path.exists(q):
                        shutil.move(q, os.path.join(alt, n))
                os.makedirs(daten.MEDIEN, exist_ok=True)
                os.makedirs(daten.ROH, exist_ok=True)
                self.lauf["text"] = "Backup wird zurückgespielt …"
                gesamt = platz or 1
                fertig = 0
                for info in z.infolist():
                    if info.filename in (KENNUNG, "tv.json"):
                        continue
                    ziel = os.path.join(daten.ORDNER, *info.filename.split("/"))
                    with z.open(info) as q, open(ziel, "wb") as f:
                        shutil.copyfileobj(q, f, 1 << 20)
                    fertig += info.file_size
                    self.lauf["fortschritt"] = round(fertig / gesamt * 100, 1)
                # Stand übernehmen; Backup-Zeitpunkt merken, damit nicht sofort gewarnt wird
                neu.setdefault("sicherung_stand", {})
                neu["sicherung_stand"]["zeit"] = max(neu["sicherung_stand"].get("zeit") or 0, kennung.get("zeit") or 0)
                neu["sicherung_stand"].pop("fehler", None)
                self.a.ersetzen(neu)
        self.log(f"Backup zurückgespielt: {os.path.basename(pfad)} vom "
                 f"{time.strftime('%d.%m.%Y %H:%M', time.localtime(kennung.get('zeit') or 0))}. "
                 f"Bisheriger Stand liegt in {alt}")
        return {"zeit": kennung.get("zeit"), "titel": kennung.get("titel"), "beiseite": alt}


def _version():
    try:
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "VERSION")) as f:
            return f.read().strip()
    except OSError:
        return "?"


class WebDAV:
    """Kleiner WebDAV-Client (nur urllib): Ordner anlegen, hochladen, auflisten, herunterladen, löschen."""

    def __init__(self, e):
        self.url = e.get("webdav_url") or ""
        if not re.match(r"^https?://", self.url):
            raise Fehler("Bitte die WebDAV-Adresse angeben (beginnt mit https://)")
        if not self.url.endswith("/"):
            self.url += "/"
        zugang = f"{e.get('webdav_benutzer') or ''}:{e.get('webdav_passwort') or ''}"
        self.kopf = {"Authorization": "Basic " + base64.b64encode(zugang.encode()).decode()}

    def _anfrage(self, methode, url, daten=None, kopf=None, timeout=60):
        req = urllib.request.Request(url, data=daten, method=methode, headers={**self.kopf, **(kopf or {})})
        try:
            return urllib.request.urlopen(req, timeout=timeout)
        except urllib.error.HTTPError as x:
            if x.code == 401:
                raise Fehler("WebDAV: Benutzername oder Passwort falsch")
            if x.code == 404:
                raise Fehler(f"WebDAV: Adresse nicht gefunden ({url})")
            raise
        except urllib.error.URLError as x:
            raise Fehler(f"WebDAV nicht erreichbar: {x.reason}")

    def ordner_anlegen(self):
        try:
            self._anfrage("PROPFIND", self.url, kopf={"Depth": "0"}).close()
            return
        except (Fehler, urllib.error.HTTPError):
            pass
        try:
            self._anfrage("MKCOL", self.url).close()
        except urllib.error.HTTPError as x:
            if x.code != 405:          # 405 = gibt es schon
                raise Fehler(f"WebDAV: Ordner lässt sich nicht anlegen ({x.code})")

    def hochladen(self, pfad, name, fortschritt=None):
        groesse = os.path.getsize(pfad)

        class Leser:
            def __init__(self, f):
                self.f, self.n = f, 0

            def read(self, k=-1):
                b = self.f.read(1 << 20 if k is None or k < 0 else k)
                self.n += len(b)
                if fortschritt:
                    fortschritt(round(self.n / max(1, groesse) * 100, 1))
                return b

        with open(pfad, "rb") as f:
            try:
                self._anfrage("PUT", self.url + urllib.parse.quote(name), daten=Leser(f),
                              kopf={"Content-Length": str(groesse), "Content-Type": "application/zip"},
                              timeout=600).close()
            except urllib.error.HTTPError as x:
                raise Fehler(f"WebDAV: Hochladen abgelehnt ({x.code} {x.reason})")

    def liste(self):
        try:
            r = self._anfrage("PROPFIND", self.url, kopf={"Depth": "1", "Content-Type": "application/xml"},
                              daten=b'<?xml version="1.0"?><d:propfind xmlns:d="DAV:"><d:prop><d:getcontentlength/></d:prop></d:propfind>')
            xml = r.read()
        except urllib.error.HTTPError as x:
            raise Fehler(f"WebDAV: Auflisten fehlgeschlagen ({x.code})")
        aus = []
        for resp in ET.fromstring(xml).iter("{DAV:}response"):
            href = urllib.parse.unquote(resp.findtext("{DAV:}href") or "")
            name = href.rstrip("/").rsplit("/", 1)[-1]
            if MUSTER.match(name):
                g = resp.findtext(".//{DAV:}getcontentlength")
                aus.append((name, int(g) if g and g.isdigit() else 0))
        return sorted(aus, reverse=True)

    def aufraeumen(self, behalten):
        if behalten <= 0:
            return
        for name, _ in [x for x in self.liste() if AUTO.match(x[0])][behalten:]:
            try:
                self._anfrage("DELETE", self.url + urllib.parse.quote(name)).close()
            except (Fehler, urllib.error.HTTPError):
                pass

    def herunterladen(self, url, ziel, fortschritt=None):
        if not url.startswith(self.url):
            raise Fehler("Diese Adresse gehört nicht zum eingestellten WebDAV-Ziel")
        with self._anfrage("GET", url, timeout=600) as r, open(ziel, "wb") as f:
            gesamt = int(r.headers.get("Content-Length") or 0)
            n = 0
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b)
                n += len(b)
                if fortschritt and gesamt:
                    fortschritt(round(n / gesamt * 100, 1))
