"""Medien prüfen und für die Raspberry Pis aufbereiten (ffmpeg).

Bilder  -> höchstens so groß wie der Fernseher, JPEG (mit Transparenz: PNG)
Videos  -> H.264 (High), yuv420p, höchstens 30 Bilder/s, AAC-Ton, "faststart"
           sd = höchstens 1280×720 (Pi 3 schafft 1080p im Browser nicht ruckelfrei: gemessen
                22 % verworfene Bilder bei 1080p, 0,3 % bei 720p)
           hd = höchstens 1920×1080 (Pi 4 und Pi 5), nur wenn in den Einstellungen gewünscht
PDFs   -> jede Seite ein JPEG (pdftoppm aus poppler), lange Seite 1,5 × Fernseher, damit ein
           Ausschnitt im Layout noch scharf bleibt; höchstens 60 Seiten
Erfahrungen aus dem OTR-Automaten: ffprobe mit -of json=sv=ignore (kaputte Umlaute in Tags),
Zeitstempel neu erzeugen (+genpts), Fortschritt über -progress.
"""
import json
import os
import queue
import shutil
import subprocess
import threading
import time

from . import daten

BILD_ENDUNGEN = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".avif"}
PDF_ENDUNGEN = {".pdf"}
MAX_SEITEN = 60
VIDEO_ENDUNGEN = {".mp4", ".m4v", ".mov", ".mkv", ".avi", ".webm", ".mpg", ".mpeg", ".ts", ".wmv", ".flv", ".3gp"}


def _programm(name):
    """ffmpeg/ffprobe: eigene Kopie neben dem Programm (Windows-Installation), sonst PATH."""
    umg = os.environ.get("APOAIDTV_" + name.upper())
    if umg:
        return umg
    basis = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    for kandidat in (os.path.join(basis, "ffmpeg", "bin", name + ".exe"),
                     os.path.join(basis, "ffmpeg", name + ".exe"),
                     os.path.join(basis, "ffmpeg", "bin", name),
                     os.path.join(basis, "poppler", "bin", name + ".exe")):
        if os.path.isfile(kandidat):
            return kandidat
    return shutil.which(name) or name


FFMPEG = _programm("ffmpeg")
FFPROBE = _programm("ffprobe")
PDFTOPPM = _programm("pdftoppm")
PDFINFO = _programm("pdfinfo")
OHNE_FENSTER = 0x08000000 if os.name == "nt" else 0   # CREATE_NO_WINDOW unter Windows


def _lauf(args, **kw):
    return subprocess.run(args, capture_output=True, creationflags=OHNE_FENSTER, **kw)


def _fehlertext(stderr, pfad, ersatz):
    """ffmpeg-Meldung kurz und ohne Pfade/Adressen."""
    import re
    text = stderr.decode("utf-8", "replace") if isinstance(stderr, bytes) else str(stderr)
    text = text.replace(pfad, "").replace(os.path.basename(pfad), "")
    zeilen = [re.sub(r"^\[[^\]]*@ 0x[0-9a-f]+\]\s*", "", z).strip(" :") for z in text.splitlines() if z.strip()]
    zeilen = [z for z in zeilen if z]
    kurz = "; ".join(dict.fromkeys(zeilen[-2:])) if zeilen else ersatz
    if "Invalid data" in kurz or "moov atom not found" in kurz:
        kurz = "Datei beschädigt oder unvollständig hochgeladen (" + kurz + ")"
    return kurz[:220]


def ist_pdf(pfad):
    try:
        with open(pfad, "rb") as f:
            return f.read(1024).lstrip().startswith(b"%PDF")
    except OSError:
        return False


def pdf_pruefen(pfad):
    """pdfinfo -> ("pdf", {seiten, masse:[[b, h], ...]}) oder (None, Fehlertext)."""
    try:
        r = _lauf([PDFINFO, "-f", "1", "-l", str(MAX_SEITEN), pfad], timeout=60)
    except FileNotFoundError:
        return None, "PDF-Werkzeug (poppler) fehlt – bitte den Installer noch einmal ausführen"
    if r.returncode != 0:
        return None, _fehlertext(r.stderr, pfad, "PDF nicht lesbar (verschlüsselt oder beschädigt?)")
    import re
    text = r.stdout.decode("utf-8", "replace")
    seiten = int((re.search(r"^Pages:\s+(\d+)", text, re.M) or [0, 0])[1])
    groesse, drehung = {}, {}
    for nr, b, h in re.findall(r"^Page\s+(\d+) size:\s+([\d.]+) x ([\d.]+)", text, re.M):
        groesse[int(nr)] = [float(b), float(h)]
    for nr, d in re.findall(r"^Page\s+(\d+) rot:\s+(\d+)", text, re.M):
        drehung[int(nr)] = int(d)
    masse = []
    for nr in sorted(groesse):
        b, h = groesse[nr]
        masse.append([h, b] if drehung.get(nr, 0) % 180 == 90 else [b, h])
    if not masse:   # ältere pdfinfo ohne -f/-l: nur Seite 1
        g = re.search(r"^Page size:\s+([\d.]+) x ([\d.]+)", text, re.M)
        if g:
            masse = [[float(g[1]), float(g[2])]]
    if not seiten:
        return None, "PDF ohne Seiten"
    while len(masse) < min(seiten, MAX_SEITEN):
        masse.append(masse[-1] if masse else [595, 842])
    return "pdf", {"seiten": seiten, "masse": masse[:MAX_SEITEN], "breite": int(masse[0][0]), "hoehe": int(masse[0][1]),
                   "dauer": 0, "fps": 0, "codec": "pdf", "format": "pdf"}


def pruefen(pfad):
    """ffprobe -> (art, infos) oder (None, Fehlertext)."""
    if ist_pdf(pfad):
        return pdf_pruefen(pfad)
    r = _lauf([FFPROBE, "-v", "error", "-of", "json=sv=ignore", "-show_format", "-show_streams", pfad], timeout=120)
    if r.returncode != 0:
        return None, _fehlertext(r.stderr, pfad, "Datei nicht lesbar")
    try:
        info = json.loads(r.stdout.decode("utf-8", "replace"))
    except ValueError:
        return None, "ffprobe-Ausgabe nicht lesbar"
    video = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
    ton = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
    if not video:
        return None, "Weder Bild noch Video erkannt"
    v = video[0]
    fmt = info.get("format", {})
    dauer = float(fmt.get("duration") or v.get("duration") or 0)
    name = fmt.get("format_name", "")
    standbild = name.endswith("_pipe") or name == "image2" or (name == "gif" and dauer <= 0.2)
    drehung = 0
    for sd in v.get("side_data_list", []) or []:
        if "rotation" in sd:
            drehung = int(sd["rotation"])
    if (v.get("tags") or {}).get("rotate"):
        drehung = -int(v["tags"]["rotate"])
    b, h = int(v.get("width") or 0), int(v.get("height") or 0)
    if abs(drehung) % 180 == 90:
        b, h = h, b
    fps = 0.0
    try:
        z, n = (v.get("avg_frame_rate") or v.get("r_frame_rate") or "0/1").split("/")
        fps = float(z) / float(n) if float(n) else 0.0
    except ValueError:
        pass
    pix = v.get("pix_fmt") or ""
    return ("bild" if standbild else "video"), {
        "breite": b, "hoehe": h, "dauer": round(dauer, 2), "fps": round(fps, 2),
        "ton": bool(ton), "alpha": ("a" in pix.replace("pal8", "a")) or pix in ("pal8",),
        "codec": v.get("codec_name"), "format": name,
    }


# vom Benutzer gewünschte Drehung (im Uhrzeigersinn) als ffmpeg-Filter
DREH_FILTER = {90: "transpose=1", 180: "hflip,vflip", 270: "transpose=2"}


def _dreh(m):
    """(Filter-Präfix, Dateinamen-Zusatz) für die Drehung eines Mediums."""
    d = int(m.get("drehen") or 0) % 360
    return (DREH_FILTER[d] + ",", f"_r{d}") if d in DREH_FILTER else ("", "")


def _passend(b, h, max_b, max_h):
    """Größe, die in max_b×max_h passt (nie vergrößern), gerade Zahlen für H.264."""
    f = min(1.0, max_b / b, max_h / h) if b and h else 1.0
    return max(2, int(b * f) // 2 * 2), max(2, int(h * f) // 2 * 2)


class Werkstatt:
    """Warteschlange: ein Medium nach dem anderen (ffmpeg nutzt ohnehin alle Kerne)."""

    def __init__(self, ablage, protokoll):
        self.ablage = ablage
        self.log = protokoll
        self.schlange = queue.Queue()
        self.laufend = None
        self.prozess = None
        self._quelle = None
        threading.Thread(target=self._schleife, daemon=True, name="werkstatt").start()
        # Nach einem Neustart: was halb fertig war, noch einmal machen
        with ablage.sperre:
            for m in ablage.d["medien"].values():
                if m.get("status") in ("wartet", "läuft"):
                    m["status"] = "wartet"
                    self.schlange.put(m["id"])

    def einreihen(self, mid):
        with self.ablage.sperre:
            m = self.ablage.d["medien"][mid]
            m.update(status="wartet", fortschritt=0, fehler="")
            self.ablage.speichern()
        self.schlange.put(mid)

    def abbrechen(self, mid):
        if self.laufend == mid and self.prozess:
            self.prozess.kill()

    def _schleife(self):
        while True:
            mid = self.schlange.get()
            m = self.ablage.d["medien"].get(mid)
            if not m or m.get("status") != "wartet":
                continue
            self.laufend = mid
            try:
                self._bearbeiten(m)
            except Exception as e:  # nie die Schleife verlieren
                m.update(status="fehler", fehler=str(e)[:300])
                self.log(f"Umwandeln fehlgeschlagen: {m['name']} – {e}", "fehler")
            finally:
                self.laufend = None
                self.prozess = None
                with self.ablage.sperre:
                    self.ablage.speichern()

    # ------------------------------------------------------------------
    def _bearbeiten(self, m):
        roh = os.path.join(daten.ROH, m["roh"])
        self._quelle = roh
        m.update(status="läuft", fortschritt=0)
        art, info = pruefen(roh)
        if not art:
            m.update(status="fehler", fehler=info)
            self.log(f"Nicht verwendbar: {m['name']} – {info}", "fehler")
            return
        m.update(typ=art, quelle=info)
        dreh, zusatz = _dreh(m) if art in ("bild", "video") else ("", "")
        if dreh and int(m["drehen"]) % 180 == 90:   # Hoch- und Querformat tauschen
            info = dict(info, breite=info["hoehe"], hoehe=info["breite"])
        lb, lh = self.ablage.leinwand()
        kante = self.ablage.groesste_kante()   # Bilder passen so für Quer- UND Hochformat
        t0 = time.time()
        # alte Fassungen entfernen (z. B. nach Änderung der Auflösung neu rechnen)
        for alt in list((m.get("dateien") or {}).values()) + list((m.get("klein") or {}).values()) + [m.get("vorschau")]:
            if not alt:
                continue
            try:
                os.remove(os.path.join(daten.MEDIEN, alt))
            except OSError:
                pass
        m["dateien"] = {}
        if art == "bild":
            endung = "png" if info["alpha"] else "jpg"
            b, h = _passend(info["breite"], info["hoehe"], kante, kante)
            ziel = f"{m['id']}{zusatz}.{endung}"
            args = [FFMPEG, "-y", "-v", "error", "-i", roh, "-frames:v", "1",
                    "-vf", f"{dreh}scale={b}:{h}:flags=lanczos"]
            args += ["-q:v", "2"] if endung == "jpg" else []
            self._ffmpeg(args + [os.path.join(daten.MEDIEN, ziel)], 0, 0, 1)
            m["dateien"] = {"bild": ziel}
            m.update(breite=b, hoehe=h, dauer=0)
        elif art == "pdf":
            n = min(info["seiten"], MAX_SEITEN)
            gross = min(4000, int(kante * 1.5))
            m["klein"] = {}
            for i in range(1, n + 1):
                for groesse, ablage, name in ((gross, m["dateien"], f"{m['id']}_s{i}"), (240, m["klein"], f"{m['id']}_s{i}_klein")):
                    self._pdftoppm(roh, i, groesse, os.path.join(daten.MEDIEN, name))
                    ablage[f"s{i}"] = name + ".jpg"
                m["fortschritt"] = round(i / n * 100, 1)
            m.update(seiten=n, masse=info["masse"][:n], breite=int(info["masse"][0][0]), hoehe=int(info["masse"][0][1]), dauer=0)
            if info["seiten"] > MAX_SEITEN:
                self.log(f"{m['name']}: nur die ersten {MAX_SEITEN} von {info['seiten']} Seiten übernommen", "warnung")
        else:
            fassungen = [("sd", 1280, 720, "4.0", "3M", "4.5M")]
            if self.ablage.d["einstellungen"].get("hd_fassung", True) and max(info["breite"], info["hoehe"]) > 1280:
                fassungen.append(("hd", 1920, 1080, "4.1", "6M", "9M"))
            for i, (name, mb, mh, level, rate, spitze) in enumerate(fassungen):
                if info["hoehe"] > info["breite"]:      # Video im Hochformat
                    mb, mh = mh, mb
                b, h = _passend(info["breite"], info["hoehe"], mb, mh)
                ziel = f"{m['id']}{zusatz}_{name}.mp4"
                tmp = os.path.join(daten.MEDIEN, ziel + ".teil.mp4")
                vf = f"{dreh}scale={b}:{h}:flags=bicubic,setsar=1"
                if info["fps"] > 30.5 or info["fps"] == 0:
                    vf += ",fps=30"
                vf += ",format=yuv420p"
                args = [FFMPEG, "-y", "-v", "error", "-fflags", "+genpts", "-i", roh,
                        "-map", "0:v:0", "-map", "0:a:0?", "-sn", "-dn",
                        "-vf", vf, "-c:v", "libx264", "-preset", "medium", "-profile:v", "high",
                        "-level", level, "-crf", "21", "-maxrate", spitze, "-bufsize", "12M",
                        "-g", "60", "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-ar", "48000",
                        "-movflags", "+faststart", "-map_metadata", "-1", tmp]
                self._ffmpeg(args, info["dauer"], i, len(fassungen))
                os.replace(tmp, os.path.join(daten.MEDIEN, ziel))
                m["dateien"][name] = ziel
                if name == "sd":
                    m.update(breite=b, hoehe=h)
            m["dauer"] = info["dauer"]
        # Vorschaubild für die Oberfläche
        vorschau = f"{m['id']}{zusatz}_vorschau.jpg"
        if art == "pdf":
            self._pdftoppm(roh, 1, 320, os.path.join(daten.MEDIEN, vorschau[:-4]))
            roh = None
        zeitpunkt = ["-ss", str(min(1.0, info["dauer"] / 3))] if art == "video" else []
        if roh:
            self._ffmpeg([FFMPEG, "-y", "-v", "error", *zeitpunkt, "-i", roh, "-frames:v", "1",
                          "-vf", f"{dreh}scale=320:320:force_original_aspect_ratio=decrease", "-q:v", "4",
                          os.path.join(daten.MEDIEN, vorschau)], 0, 0, 1)
        m["vorschau"] = vorschau
        m["groesse_fertig"] = sum(os.path.getsize(os.path.join(daten.MEDIEN, d)) for d in (m.get("klein") or {}).values()) + sum(os.path.getsize(os.path.join(daten.MEDIEN, d)) for d in m["dateien"].values())
        m["leinwand"] = [lb, lh]
        m.update(status="fertig", fortschritt=100, fehler="")
        self.log(f"Fertig umgewandelt: {m['name']} ({time.time() - t0:.0f} s)")

    def _pdftoppm(self, roh, seite, groesse, ziel_ohne_endung):
        args = [PDFTOPPM, "-f", str(seite), "-l", str(seite), "-singlefile", "-scale-to", str(groesse),
                "-jpeg", "-jpegopt", "quality=90", "-aa", "yes", "-aaVector", "yes", roh, ziel_ohne_endung]
        self.prozess = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=OHNE_FENSTER)
        _, fehler = self.prozess.communicate(timeout=300)
        if self.prozess.returncode != 0:
            raise RuntimeError("PDF: " + _fehlertext(fehler, roh, f"Seite {seite} nicht darstellbar"))

    def _ffmpeg(self, args, dauer, nr, anzahl):
        m = self.ablage.d["medien"][self.laufend]
        args = args[:1] + ["-progress", "pipe:1", "-nostats"] + args[1:]
        self.prozess = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                        creationflags=OHNE_FENSTER)
        fehler = []
        t = threading.Thread(target=lambda: fehler.extend(self.prozess.stderr.read().decode("utf-8", "replace").splitlines()[-8:]))
        t.start()
        for zeile in self.prozess.stdout:
            zeile = zeile.decode("ascii", "replace").strip()
            if zeile.startswith("out_time_us=") and dauer > 0:
                try:
                    sek = int(zeile.split("=")[1]) / 1e6
                except ValueError:
                    continue
                teil = min(1.0, max(0.0, sek / dauer))
                m["fortschritt"] = round((nr + teil) / anzahl * 100, 1)
        rc = self.prozess.wait()
        t.join()
        if rc != 0:
            raise RuntimeError("ffmpeg: " + _fehlertext("\n".join(fehler), self._quelle or "", f"Abbruch (Code {rc})"))
