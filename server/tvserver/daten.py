"""Ablage des Servers: alles als JSON-Dateien im Datenordner, Medien in medien/.

Datenordner
  Windows : %ProgramData%\\ApoAidTV
  Docker  : /daten
  sonst   : Umgebungsvariable APOAIDTV_DATEN oder ./daten
"""
import copy
import hashlib
import json
import os
import secrets
import tempfile
import threading
import time


def _standard_ordner():
    if os.environ.get("APOAIDTV_DATEN"):
        return os.environ["APOAIDTV_DATEN"]
    if os.name == "nt":
        return os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "ApoAidTV")
    if os.path.isdir("/daten"):
        return "/daten"
    return os.path.join(os.getcwd(), "daten")


ORDNER = _standard_ordner()
MEDIEN = os.path.join(ORDNER, "medien")        # fertige Dateien für die Klienten
ROH = os.path.join(ORDNER, "hochgeladen")       # Originale, wie hochgeladen
DATEI = os.path.join(ORDNER, "tv.json")
PROTOKOLL = os.path.join(ORDNER, "protokoll.jsonl")

# Farben, die ein neuer Bildschirm der Reihe nach bekommt (gut unterscheidbar)
FARBEN = ["#c8102e", "#1f6fd1", "#1a7f37", "#d97706", "#7c3aed", "#0891b2",
          "#db2777", "#65a30d", "#92400e", "#475569"]

STANDARD = {
    "einstellungen": {
        "titel": "ApoAid TV",
        "breite": 1920, "hoehe": 1080,          # Auflösung des Fernsehers
        "ausrichtung": "quer",                   # quer | hoch (Fernseher hochkant aufgehängt)
        "hd_fassung": True,                      # zusätzlich 1080p für Pi 4/5 rechnen
        "senden_stuendlich": True,
        "standard_dauer": 10,
        "hostname": "tv",                        # erreichbar als http://tv.local
        "uhr_einblenden": True,                  # Uhrzeit sekundengenau unten rechts einblenden …
        "uhr_von": "19:57", "uhr_bis": "20:10",  # … in diesem Zeitfenster (z. B. rund um Ladenschluss)
        "uebersicht_sek": 45,                    # Touchscreen-Übersicht schließt nach so vielen Sekunden ohne Berührung
        "bedarf": [],                            # Layouts auf Abruf: [{"layout", "dauer", "video_ende"}], nur über die Übersicht
    },
    "passwort": {"hash": "", "salz": ""},
    "medien": {},       # id -> Medium
    "layouts": {},      # id -> Layout
    "kampagnen": {},    # id -> Kampagne
    "klienten": {},     # id -> Bildschirm
    "gruppen": {},      # id -> {"id", "name"}
    "gesendet": {"stand": 0, "zeit": 0, "layouts": {}, "kampagnen": {}},  # zuletzt an die Klienten gesendet
}


def neue_id(praefix=""):
    return praefix + secrets.token_hex(5)


class Ablage:
    def __init__(self):
        os.makedirs(MEDIEN, exist_ok=True)
        os.makedirs(ROH, exist_ok=True)
        self.sperre = threading.RLock()
        self.d = copy.deepcopy(STANDARD)
        try:
            with open(DATEI, encoding="utf-8") as f:
                gelesen = json.load(f)
            for k, v in gelesen.items():
                if isinstance(v, dict) and isinstance(self.d.get(k), dict) and k == "einstellungen":
                    self.d[k].update(v)
                else:
                    self.d[k] = v
        except FileNotFoundError:
            pass
        except ValueError:
            # beschädigte Datei nicht überschreiben, sondern beiseitelegen
            os.replace(DATEI, DATEI + f".kaputt-{int(time.time())}")
        self._zuletzt_gespeichert = 0

    def speichern(self):
        with self.sperre:
            text = json.dumps(self.d, ensure_ascii=False, indent=1)
            fd, tmp = tempfile.mkstemp(dir=ORDNER, prefix=".tv-")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
            if os.path.exists(DATEI):
                try:
                    os.replace(DATEI, DATEI + ".vorher")
                except OSError:
                    pass
            os.replace(tmp, DATEI)

    def ersetzen(self, neu):
        """Kompletten Stand übernehmen (Wiederherstellung aus einem Backup)."""
        with self.sperre:
            d = copy.deepcopy(STANDARD)
            for k, v in neu.items():
                if k == "einstellungen" and isinstance(v, dict):
                    d[k].update(v)
                else:
                    d[k] = v
            self.d.clear()
            self.d.update(d)
            self.speichern()

    # ---------- Passwort ----------
    def passwort_gesetzt(self):
        return bool(self.d["passwort"].get("hash"))

    def passwort_setzen(self, pw):
        salz = secrets.token_hex(16)
        self.d["passwort"] = {"salz": salz, "hash": _hash(pw, salz)}
        self.speichern()

    def passwort_pruefen(self, pw):
        p = self.d["passwort"]
        if not p.get("hash"):
            return False
        return secrets.compare_digest(_hash(pw or "", p["salz"]), p["hash"])

    # ---------- Leinwand ----------
    def leinwand(self):
        e = self.d["einstellungen"]
        b, h = int(e["breite"]), int(e["hoehe"])
        lang, kurz = max(b, h), min(b, h)
        return (kurz, lang) if e["ausrichtung"] == "hoch" else (lang, kurz)

    def leinwand_fuer(self, k):
        """Leinwand eines Bildschirms: eigene Auflösung/Ausrichtung, sonst die Standardwerte."""
        e = self.d["einstellungen"]
        try:
            b, h = (int(x) for x in str(k.get("aufloesung") or "").split("x"))
        except ValueError:
            b, h = int(e["breite"]), int(e["hoehe"])
        ausr = k.get("ausrichtung") or e["ausrichtung"]
        lang, kurz = max(b, h), min(b, h)
        return ((kurz, lang) if ausr == "hoch" else (lang, kurz)), ausr

    def groesste_kante(self):
        """Längste Seite aller Fernseher – so groß werden Bilder höchstens gerechnet."""
        e = self.d["einstellungen"]
        kanten = [max(int(e["breite"]), int(e["hoehe"]))]
        for k in self.d["klienten"].values():
            kanten.append(max(self.leinwand_fuer(k)[0]))
        return max(kanten)

    def naechste_farbe(self):
        benutzt = [k.get("farbe") for k in self.d["klienten"].values()]
        for f in FARBEN:
            if f not in benutzt:
                return f
        return FARBEN[len(benutzt) % len(FARBEN)]


def _hash(pw, salz):
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salz), 200_000).hex()


class Protokoll:
    """Ereignisse für die Übersicht (die letzten 2000 Zeilen, Datei wird gekürzt)."""

    def __init__(self):
        self.sperre = threading.Lock()
        self.zeilen = []
        try:
            with open(PROTOKOLL, encoding="utf-8") as f:
                for z in f.readlines()[-2000:]:
                    try:
                        self.zeilen.append(json.loads(z))
                    except ValueError:
                        pass
        except FileNotFoundError:
            pass

    def __call__(self, text, art="info", klient=None):
        e = {"t": time.time(), "art": art, "text": text}
        if klient:
            e["klient"] = klient
        with self.sperre:
            self.zeilen.append(e)
            kuerzen = len(self.zeilen) > 2500
            if kuerzen:
                self.zeilen = self.zeilen[-2000:]
            try:
                if kuerzen:
                    with open(PROTOKOLL, "w", encoding="utf-8") as f:
                        f.writelines(json.dumps(z, ensure_ascii=False) + "\n" for z in self.zeilen)
                else:
                    with open(PROTOKOLL, "a", encoding="utf-8") as f:
                        f.write(json.dumps(e, ensure_ascii=False) + "\n")
            except OSError:
                pass
        print(time.strftime("%H:%M:%S"), art.upper(), text, flush=True)

    def letzte(self, n=300, klient=None):
        with self.sperre:
            z = self.zeilen if not klient else [e for e in self.zeilen if e.get("klient") == klient]
            return z[-n:]
