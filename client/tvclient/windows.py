"""ApoAid TV – Schaufenster-PC unter Windows.

Läuft nach der Anmeldung (Windows-Aufgabe "ApoAid TV Bildschirm", pythonw.exe -m tvclient.windows):
  * startet den Bildschirm-Dienst (tvclient.agent, derselbe wie auf dem Raspberry Pi) auf Port 8765
  * startet Microsoft Edge im Vollbild-Kiosk mit der Abspielseite und startet ihn neu, wenn er zugeht
    (nach einer Minute – so kann jemand mit Alt+F4 und der Verknüpfung "an/aus" pausieren)
  * hält Bildschirm und PC wach (kein Bildschirmschoner, kein Standby)
  * spielt neue Programmfassungen ein, die der Dienst vom Server geholt und geprüft hat

  pythonw -m tvclient.windows --umschalten     pausieren bzw. wieder anzeigen (Desktop-Verknüpfung)
"""
import ctypes
import json
import logging
import os
import shutil
import subprocess
import sys
import time
import urllib.request

ORDNER = os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "ApoAidTV-Bildschirm")
BASIS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # ...\app
os.environ.setdefault("APOAIDTV_BASE", BASIS)
os.environ.setdefault("APOAIDTV_STATE", os.path.join(ORDNER, "daten"))
os.environ.setdefault("APOAIDTV_RUN", os.path.join(os.environ["APOAIDTV_STATE"], "run"))
os.environ.setdefault("APOAIDTV_PORT", "8765")

from . import config   # noqa: E402  (liest die Umgebung oben)

PORT = int(os.environ["APOAIDTV_PORT"])
PAUSE = os.path.join(config.STATE, "pausiert")
UPDATE_NEU = os.path.join(config.STATE, "update", "neu")
UPDATE_WUNSCH = os.path.join(config.RUN, "update")
LOG = os.path.join(config.STATE, "bildschirm.log")
OHNE_FENSTER = 0x08000000
NEUSTART_BROWSER = 60          # Sekunden nach dem Schließen von Edge
log = logging.getLogger("windows")


def python_exe():
    """python.exe neben pythonw.exe (Konsole unsichtbar, aber mit Ausgabe ins Protokoll)."""
    d = os.path.dirname(sys.executable)
    p = os.path.join(d, "python.exe")
    return p if os.path.exists(p) else sys.executable


def browser():
    kandidaten = []
    for basis in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if basis:
            kandidaten += [os.path.join(basis, r"Microsoft\Edge\Application\msedge.exe"),
                           os.path.join(basis, r"Google\Chrome\Application\chrome.exe")]
    for k in kandidaten:
        if os.path.exists(k):
            return k
    return None


def wach_halten():
    # ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
    try:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001 | 0x00000002)
    except Exception:
        pass


def maus_weg():
    """Mauszeiger in die Ecke schieben (Edge blendet ihn im Kiosk nicht aus)."""
    try:
        u = ctypes.windll.user32
        u.SetCursorPos(u.GetSystemMetrics(0) - 1, u.GetSystemMetrics(1) - 1)
    except Exception:
        pass


def einzige_instanz():
    try:
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        h = k.CreateMutexW(None, False, "Local\\ApoAidTVBildschirm")
        if ctypes.get_last_error() == 183:        # ERROR_ALREADY_EXISTS: läuft schon
            k.CloseHandle(h)
            return False
        return True                        # Griff bleibt offen, solange dieser Wächter läuft
    except Exception:
        return True


def alte_browser_beenden():
    """Edge-Fenster mit unserem Profil von einem früheren Lauf schließen (sonst öffnet jeder Start
    nur ein weiteres Fenster im alten Edge)."""
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='msedge.exe' OR Name='chrome.exe'\" | "
          "Where-Object { $_.CommandLine -like '*ApoAidTV-Bildschirm*' } | "
          "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], timeout=30,
                       creationflags=OHNE_FENSTER)
    except Exception:
        pass


def gesund(timeout=2):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/health", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


class Waechter:
    def __init__(self):
        self.agent = None
        self.edge = None
        self.edge_zu_seit = None
        self.logdatei = None

    # ---------------- Bildschirm-Dienst
    def agent_starten(self):
        if self.logdatei is None:
            if os.path.exists(LOG) and os.path.getsize(LOG) > 5e6:
                os.replace(LOG, LOG + ".1")
            self.logdatei = open(LOG, "a", encoding="utf-8", buffering=1)
        self.agent = subprocess.Popen([python_exe(), "-m", "tvclient.agent"], cwd=config.STATE,
                                      stdout=self.logdatei, stderr=subprocess.STDOUT, creationflags=OHNE_FENSTER)
        log.info("Bildschirm-Dienst gestartet (PID %s)", self.agent.pid)

    # ---------------- Edge
    def edge_starten(self):
        exe = browser()
        if not exe:
            log.error("Weder Microsoft Edge noch Google Chrome gefunden")
            return
        for _ in range(30):
            if gesund():
                break
            time.sleep(1)
        profil = os.path.join(config.STATE, "browser")
        args = [exe, f"--kiosk", f"http://127.0.0.1:{PORT}/anzeige", "--edge-kiosk-type=fullscreen",
                f"--user-data-dir={profil}", "--no-first-run", "--no-default-browser-check", "--noerrdialogs",
                "--disable-session-crashed-bubble", "--disable-features=Translate,TranslateUI,msEdgeSidebarV2",
                "--autoplay-policy=no-user-gesture-required", "--overscroll-history-navigation=0", "--disable-pinch",
                "--lang=de", "--disk-cache-size=1", "--disable-infobars", "--hide-crash-restore-bubble",
                # eigenes Protokoll des Browsers (Grafik-/Seitenfehler, Konsole) für die Diagnose
                "--enable-logging", "--v=0", f"--log-file={os.path.join(config.STATE, 'edge.log')}"]
        self.edge = subprocess.Popen(args, creationflags=OHNE_FENSTER)
        self.edge_zu_seit = None
        log.info("Vollbild gestartet (%s)", os.path.basename(exe))
        time.sleep(3)
        maus_weg()

    def edge_beenden(self):
        if self.edge and self.edge.poll() is None:
            self.edge.terminate()
            try:
                self.edge.wait(10)
            except subprocess.TimeoutExpired:
                self.edge.kill()
        self.edge = None

    # ---------------- Programm-Update (der Dienst hat es vom Server geholt und geprüft)
    def update_einspielen(self):
        soll = open(UPDATE_WUNSCH).read().strip()
        os.remove(UPDATE_WUNSCH)
        if not os.path.isfile(os.path.join(UPDATE_NEU, "client", "tvclient", "agent.py")):
            log.warning("Update-Paket fehlt – nichts zu tun")
            return False
        from . import programm
        if programm.fingerabdruck(UPDATE_NEU) != soll:
            log.error("Update-Paket passt nicht zum Fingerabdruck – abgebrochen")
            return False
        if self.agent and self.agent.poll() is None:
            self.agent.terminate()
            try:
                self.agent.wait(15)
            except subprocess.TimeoutExpired:
                self.agent.kill()
        vorher = os.path.join(config.STATE, "update", "vorher")
        shutil.rmtree(vorher, ignore_errors=True)
        os.makedirs(vorher)
        getauscht = []
        try:
            for t in ("client", "gemeinsam", "VERSION"):
                alt, neu = os.path.join(BASIS, t), os.path.join(UPDATE_NEU, t)
                os.replace(alt, os.path.join(vorher, t))
                getauscht.append(t)
                (shutil.copytree if os.path.isdir(neu) else shutil.copy2)(neu, alt)
        except Exception as e:
            log.exception("Update fehlgeschlagen, alte Fassung zurück: %s", e)
            for t in getauscht:
                ziel = os.path.join(BASIS, t)
                if os.path.isdir(ziel):
                    shutil.rmtree(ziel, ignore_errors=True)
                elif os.path.exists(ziel):
                    os.remove(ziel)
                os.replace(os.path.join(vorher, t), ziel)
            return False
        shutil.rmtree(UPDATE_NEU, ignore_errors=True)
        log.info("Programm aktualisiert auf %s – starte neu", soll)
        return True

    # ---------------- Hauptschleife
    def run(self):
        wach_halten()
        alte_browser_beenden()
        self.agent_starten()
        if not os.path.exists(PAUSE):
            self.edge_starten()
        while True:
            time.sleep(3)
            wach_halten()
            if os.path.exists(UPDATE_WUNSCH):
                try:
                    if self.update_einspielen():
                        self.edge_beenden()
                        subprocess.Popen([sys.executable, "-m", "tvclient.windows", "--nach-update"], cwd=config.STATE,
                                         creationflags=OHNE_FENSTER)
                        return
                except Exception as e:
                    log.exception("Update: %s", e)
            if self.agent.poll() is not None:
                log.warning("Bildschirm-Dienst beendet (Code %s) – starte neu", self.agent.returncode)
                time.sleep(2)
                self.agent_starten()
            if os.path.exists(PAUSE):
                if self.edge and self.edge.poll() is None:
                    self.edge_beenden()
                continue
            if self.edge is None or self.edge.poll() is not None:
                self.edge_zu_seit = self.edge_zu_seit or time.time()
                if self.edge is None or time.time() - self.edge_zu_seit > NEUSTART_BROWSER:
                    self.edge_starten()


def verknuepfung_diagnose():
    """Desktop-Verknüpfung "ApoAid TV Diagnose" anlegen, falls sie fehlt (auch bei älteren Installationen)."""
    skript = os.path.join(BASIS, "client", "diagnose.ps1")
    if not os.path.exists(skript):
        return
    ziele = [os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "Desktop"), os.path.join(os.path.expanduser("~"), "Desktop")]
    if any(os.path.exists(os.path.join(z, "ApoAid TV Diagnose.lnk")) for z in ziele):
        return
    ps = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), r"System32\WindowsPowerShell\v1.0\powershell.exe")
    befehl = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}');$s.TargetPath='{ps}';"
              "$s.Arguments='-NoProfile -ExecutionPolicy Bypass -File \"{skript}\"';$s.IconLocation='{ico}';"
              "$s.Description='Protokolle von ApoAid TV einsammeln (Zip-Datei auf dem Desktop)';$s.Save()")
    for z in ziele:
        try:
            subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command", befehl.format(
                lnk=os.path.join(z, "ApoAid TV Diagnose.lnk"), ps=ps, skript=skript,
                ico=os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), r"System32\imageres.dll") + ",76")],
                creationflags=OHNE_FENSTER, timeout=30, check=True)
            log.info("Verknüpfung „ApoAid TV Diagnose“ angelegt: %s", z)
            return
        except Exception:
            continue


def umschalten():
    """Desktop-Verknüpfung "ApoAid TV Bildschirm an/aus"."""
    os.makedirs(config.STATE, exist_ok=True)
    if os.path.exists(PAUSE):
        os.remove(PAUSE)
        text = "Der Bildschirm zeigt gleich wieder die Kampagnen im Vollbild."
    else:
        with open(PAUSE, "w") as f:
            f.write(str(time.time()))
        text = ("Der Bildschirm ist pausiert. Zum Fortsetzen diese Verknüpfung noch einmal doppelklicken "
                "(nach einem Neustart des PCs bleibt er pausiert, bis Sie fortsetzen).")
    try:
        ctypes.windll.user32.MessageBoxW(None, text, "ApoAid TV Bildschirm", 0x40)
    except Exception:
        print(text)


def main():
    os.makedirs(config.STATE, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s",
                        filename=os.path.join(config.STATE, "waechter.log"))
    if "--umschalten" in sys.argv:
        return umschalten()
    # nach einem Update läuft die alte Fassung noch ein paar Sekunden: so lange auf sie warten
    for _ in range(20 if "--nach-update" in sys.argv else 1):
        if einzige_instanz():
            break
        time.sleep(1)
    else:
        return
    try:
        verknuepfung_diagnose()
    except Exception as e:
        log.warning("Diagnose-Verknüpfung: %s", e)
    try:
        Waechter().run()
    except Exception as e:
        log.exception("Abbruch: %s", e)
        raise


if __name__ == "__main__":
    main()
