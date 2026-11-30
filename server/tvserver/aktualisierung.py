"""Server-Programm von GitHub aktualisieren.

Der Server schaut alle 6 Stunden in die Datei VERSION im Zweig „stabil“ des GitHub-Repos.
Gibt es eine neuere Version, wird sie (wenn eingestellt automatisch, sonst per Knopf) installiert:
unter Windows startet eine einmalige Windows-Aufgabe das aktuelle Installationsskript
(windows/install.ps1) ohne Rückfragen. Daten bleiben dabei unberührt. Die Bildschirme holen sich
ihr neues Programm danach von selbst vom Server (Auto-Update der Pis).
"""
import os
import subprocess
import threading
import time
import urllib.request

from . import daten

REPO = os.environ.get("APOAIDTV_REPO", "apoaid/apoaid-tv")
ZWEIG = os.environ.get("APOAIDTV_ZWEIG", "stabil")
PRUEF_ABSTAND = 6 * 3600
AUFGABE = "ApoAid TV Aktualisierung"
OHNE_FENSTER = 0x08000000 if os.name == "nt" else 0


def zahl(v):
    try:
        return tuple(int(t) for t in str(v).strip().lstrip("v").split("."))
    except ValueError:
        return (0,)


def art(basis):
    """windows (per Installer eingerichtet) | docker | hand"""
    if os.name == "nt" and os.path.exists(os.path.join(basis, "windows", "install.ps1")) \
            and "program files" in os.path.abspath(basis).lower():
        return "windows"
    if os.path.exists("/.dockerenv"):
        return "docker"
    return "hand"


class Aktualisierung:
    def __init__(self, ablage, protokoll, version, basis):
        self.a = ablage
        self.log = protokoll
        self.version = version
        self.art = art(basis)
        self.neu = None          # neuere Version auf GitHub (oder None)
        self.geprueft = 0
        self.fehler = ""
        self.gestartet = 0
        self._start = time.time()
        self._sperre = threading.Lock()

    def einstellungen(self):
        return self.a.d.setdefault("aktualisierung", {"automatisch": True})

    def fuer_oberflaeche(self):
        return {"version": self.version, "neu": self.neu, "geprueft": self.geprueft, "fehler": self.fehler,
                "art": self.art, "automatisch": bool(self.einstellungen().get("automatisch", True)),
                "laeuft": time.time() - self.gestartet < 15 * 60}

    def pruefen(self):
        url = f"https://raw.githubusercontent.com/{REPO}/{ZWEIG}/VERSION"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ApoAidTV-Server", "Cache-Control": "no-cache"})
            with urllib.request.urlopen(req, timeout=20) as r:
                dort = r.read(64).decode("utf-8", "replace").strip()
            self.fehler = ""
        except Exception as e:
            self.fehler = f"GitHub nicht erreichbar ({getattr(e, 'reason', None) or e})"
            self.geprueft = time.time()
            return None
        self.geprueft = time.time()
        self.neu = dort if zahl(dort) > zahl(self.version) else None
        return self.neu

    def faellig(self):
        """Vom Wächter alle 15 s aufgerufen."""
        jetzt = time.time()
        if jetzt - self._start < 120 or jetzt - self.geprueft < PRUEF_ABSTAND:
            return
        if not self._sperre.acquire(blocking=False):
            return
        try:
            if self.pruefen() and self.einstellungen().get("automatisch", True) and self.art == "windows":
                self.log(f"Neue Version {self.neu} gefunden – wird automatisch installiert")
                self.starten()
        finally:
            self._sperre.release()

    def starten(self):
        if self.art != "windows":
            raise RuntimeError("Dieser Server aktualisiert sich nicht selbst (nur die Windows-Installation kann das).")
        if time.time() - self.gestartet < 15 * 60:
            raise RuntimeError("Die Aktualisierung läuft schon.")
        skript = os.path.join(daten.ORDNER, "aktualisieren.ps1")
        protokoll = os.path.join(daten.ORDNER, "aktualisierung.log")
        url = f"https://raw.githubusercontent.com/{REPO}/{ZWEIG}/windows/install.ps1"
        with open(skript, "w", encoding="utf-8-sig") as f:
            f.write(f"""# Von ApoAid TV geschrieben: holt das aktuelle Installationsskript und spielt die neue Version ein.
$env:APOAIDTV_JA = '1'; $env:APOAIDTV_TROTZDEM = '1'; $env:APOAIDTV_KEIN_BROWSER = '1'
$env:APOAIDTV_REPO = '{REPO}'; $env:APOAIDTV_ZWEIG = '{ZWEIG}'
Start-Transcript -Path '{protokoll}' -Force | Out-Null
try {{
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $text = (New-Object Net.WebClient).DownloadString('{url}')
    $datei = Join-Path $env:TEMP 'apoaidtv-install.ps1'
    Set-Content -Path $datei -Value $text -Encoding UTF8
    & $datei
}} catch {{ Write-Host ('FEHLER: ' + $_.Exception.Message) }}
Stop-Transcript | Out-Null
""")
        tr = f'powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{skript}"'
        r = subprocess.run(["schtasks", "/Create", "/TN", AUFGABE, "/TR", tr, "/SC", "ONCE", "/ST", "00:00",
                            "/RU", "SYSTEM", "/RL", "HIGHEST", "/F"],
                           capture_output=True, text=True, creationflags=OHNE_FENSTER)
        if r.returncode != 0:
            raise RuntimeError("Windows-Aufgabe nicht angelegt: " + (r.stderr or r.stdout).strip()[:200])
        r = subprocess.run(["schtasks", "/Run", "/TN", AUFGABE], capture_output=True, text=True, creationflags=OHNE_FENSTER)
        if r.returncode != 0:
            raise RuntimeError("Windows-Aufgabe nicht gestartet: " + (r.stderr or r.stdout).strip()[:200])
        self.gestartet = time.time()
        self.log(f"Aktualisierung auf Version {self.neu or '?'} gestartet – der Server ist gleich kurz weg")
