"""Kollagen (Fotos und Videos gemischt) als Video vorrechnen.

Übergänge im Browser sind auf dem Raspberry Pi 3 grenzwertig: gemessen ruckeln Zoom und langsamer
Zoom auch mit mehr Grafikspeicher (10–40 Bilder/s), und mit den üblichen 256 MB läuft der Speicher
voll (Chromium stürzt ab und zeichnet danach ohne Grafikkarte). Ein fertiges Video spielt dagegen
jeder Pi flüssig. Deshalb rechnet der Server jede Kollage mit ffmpeg zu einem Video: Hintergrund +
Fotos/Videos (Position, Größe, Anpassung, Ausschnitt wie im Editor) + Übergänge (xfade).
Texte bleiben echte Texte und liegen im Abspieler darüber.

Gerechnet wird in Teilstücken, damit der Speicherbedarf klein bleibt (ein einziger großer
ffmpeg-Aufruf über mehrere Videos puffert sonst ganze Videos im Speicher):
  1. jeder Teil (Foto oder Video) einzeln auf die Leinwand gesetzt, in voller Länge
  2. daraus: Mittelstücke ohne die Überlappungen + kurze Übergangsstücke (je zwei Teile)
  3. alles hintereinander -> Full HD und 720p (Pi 3)
Das Video endet genau so, wie es beginnt (letzter Übergang führt zurück zum ersten Teil, und das
erste Mittelstück setzt genau dort fort): nahtlose Schleife.

Abgelegt wird nach Inhalt: Schlüssel = Prüfsumme über alles, was das Bild beeinflusst. So passt
das Video auch zu einem früher gesendeten Stand des Layouts, und Unverändertes wird nie neu gerechnet.
Reihenfolge "zufällig": jeden Tag eine neue Mischung (das Datum gehört zum Schlüssel); bis die neue
fertig ist, läuft die vom Vortag weiter.
"""
import hashlib
import json
import os
import queue
import random
import shutil
import subprocess
import tempfile
import threading
import time

from . import daten, medien

VERSION = 2   # erhöhen, wenn sich die Berechnung ändert (dann wird alles neu gerechnet)
FPS = 30

# Übergänge: Name in der Oberfläche -> ffmpeg-xfade
XFADE = {
    "blenden": "fade", "schwarz": "fadeblack", "weiss": "fadewhite",
    "schieben": "slideleft", "schieben_rechts": "slideright", "schieben_unten": "slideup", "schieben_oben": "slidedown",
    "wischen": "wipeleft", "wischen_unten": "wipeup", "weich": "smoothleft",
    "kreis": "circleopen", "kreis_zu": "circleclose", "uhr": "radial", "vorhang": "horzopen",
    "diagonal": "diagtl", "zoom": "zoomin", "aufloesen": "dissolve", "pixel": "pixelize", "streifen": "hlslice",
    "kenburns": "fade", "keiner": "fade",
}
ZUFALL = ["blenden", "schwarz", "schieben", "schieben_unten", "wischen", "weich", "kreis", "uhr", "vorhang",
          "diagonal", "zoom", "streifen", "kenburns"]
ZWISCHEN = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p", "-g", str(FPS),
            "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2"]


def ist_teil(el):
    return el.get("typ") in ("bild", "pdf", "video")


def _farbe(f, ersatz="#000000"):
    f = (f or ersatz).strip()
    if len(f) == 4 and f.startswith("#"):
        f = "#" + "".join(c * 2 for c in f[1:])
    return "0x" + (f[1:7] if f.startswith("#") and len(f) >= 7 else ersatz[1:])


def _gerade(x):
    return max(2, int(round(x)) // 2 * 2)


def _ueberblendung(sek):
    """Länge eines Übergangs in Sekunden (hängt von der Standzeit je Foto ab)."""
    return round(min(1.2, sek * 0.3), 2)


def _zu_kurz(dauer, sek):
    """Video kürzer als zwei Übergänge? Dann steht es so lange wie ein Foto (letztes Bild bleibt stehen)."""
    return dauer < 2 * _ueberblendung(sek) + 0.5


def _bilder(sek):
    """Sekunden -> ganze Bilder (alle Schnitte liegen genau auf Bildgrenzen)."""
    return max(1, int(round(sek * FPS)))


def kollage_sek(layout):
    return max(2, min(600, int(layout.get("kollage_sek") or 6)))


class Kollagen:
    def __init__(self, ablage, protokoll, bei_fertig=None):
        self.a = ablage
        self.log = protokoll
        self.bei_fertig = bei_fertig or (lambda: None)
        self.schlange = queue.Queue()
        self.laufend = None
        with self.a.sperre:
            self.a.d.setdefault("kollagen", {})
            for s, k in list(self.a.d["kollagen"].items()):
                if k.get("status") in ("wartet", "läuft"):
                    k["status"] = "wartet"
                    self.schlange.put(s)
        threading.Thread(target=self._schleife, daemon=True, name="kollagen").start()

    # ------------------------------------------------------------ Beschreibung & Schlüssel
    def leinwand(self, layout):
        lb, lh = self.a.leinwand()
        lang, kurz = max(lb, lh), min(lb, lh)
        hoch = (layout.get("format") or self.a.d["einstellungen"]["ausrichtung"]) == "hoch"
        return (kurz, lang) if hoch else (lang, kurz)

    def beschreibung(self, layout, mit_tag=True):
        """Alles, was das Video bestimmt – oder None, wenn das Layout keine (fertige) Kollage ist."""
        if not layout or not layout.get("kollage"):
            return None
        md = self.a.d["medien"]
        teile = []
        for el in layout.get("elemente", []):
            if not ist_teil(el):
                continue
            m = md.get(el.get("medium"))
            if not m or m.get("status") != "fertig":
                continue
            if m["typ"] == "pdf":
                datei = m["dateien"].get(f"s{el.get('seite') or 1}")
            elif m["typ"] == "video":
                datei = m["dateien"].get("hd") or m["dateien"].get("sd")
            else:
                datei = m["dateien"].get("bild")
            if not datei:
                continue
            t = {"datei": datei, "video": m["typ"] == "video",
                 **{k: el.get(k) for k in ("x", "y", "b", "h", "anpassung", "ausschnitt", "deckkraft", "hg")}}
            if t["video"]:
                t["dauer"] = round(float(m.get("dauer") or 0), 2)
                t["ton"] = bool(el.get("ton"))
                if _zu_kurz(t["dauer"], kollage_sek(layout)):
                    t["kurz"] = True    # früher weggelassen; so wird eine alte Kollage damit neu gerechnet
            teile.append(t)
        if not teile:
            return None
        hg_bild = md.get(layout.get("hintergrund_bild") or "")
        W, H = self.leinwand(layout)
        b = {"v": VERSION, "W": W, "H": H, "teile": teile,
             "hintergrund": layout.get("hintergrund") or "#000000",
             "hg_bild": (hg_bild or {}).get("dateien", {}).get("bild") if hg_bild and hg_bild.get("status") == "fertig" else None,
             "hg_anpassung": layout.get("hintergrund_anpassung") or "fuellen",
             "sek": kollage_sek(layout),
             "uebergang": layout.get("uebergang") or "zufall",
             "reihenfolge": "zufall" if layout.get("reihenfolge") == "zufall" else "fest"}
        if b["reihenfolge"] == "zufall" and mit_tag:
            b["tag"] = time.strftime("%Y-%m-%d")
        return b

    @staticmethod
    def schluessel_von(beschr):
        return hashlib.sha1(json.dumps(beschr, sort_keys=True).encode()).hexdigest()[:16] if beschr else None

    def schluessel(self, layout):
        return self.schluessel_von(self.beschreibung(layout))

    def anfordern(self, layout):
        """Video für dieses Layout bereitstellen (rechnet nur, wenn es das noch nicht gibt)."""
        b = self.beschreibung(layout)
        s = self.schluessel_von(b)
        if not s:
            return None
        with self.a.sperre:
            k = self.a.d["kollagen"].get(s)
            if k and k.get("status") in ("fertig", "wartet", "läuft"):
                return s
            if k and k.get("status") == "fehler" and time.time() - k.get("zeit", 0) < 600:
                return s     # nicht im Sekundentakt dasselbe Kaputte versuchen
            self.a.d["kollagen"][s] = {"status": "wartet", "fortschritt": 0, "beschreibung": b,
                                       "basis": self.schluessel_von(self.beschreibung(layout, mit_tag=False)),
                                       "name": layout.get("name", ""), "zeit": time.time()}
            self.a.speichern()
        self.schlange.put(s)
        return s

    def _fertiges(self, layout):
        """Fertiger Eintrag für dieses Layout; bei zufälliger Reihenfolge notfalls der vom Vortag."""
        s = self.schluessel(layout)
        k = self.a.d["kollagen"].get(s) if s else None
        if k and k.get("status") == "fertig":
            return s, k
        basis = self.schluessel_von(self.beschreibung(layout, mit_tag=False))
        alt = [(x.get("zeit", 0), s2, x) for s2, x in self.a.d["kollagen"].items()
               if x.get("basis") == basis and x.get("status") == "fertig"]
        if alt and (layout or {}).get("reihenfolge") == "zufall":
            _, s2, x = max(alt)
            return s2, x
        return None, k

    def video(self, layout, hd):
        """(Schlüssel, Datei, Dauer) des fertigen Videos oder None."""
        s, k = self._fertiges(layout)
        if not s:
            return None
        d = k["dateien"]
        return s, (d.get("hd") if hd else None) or d.get("sd"), k.get("dauer", 0)

    def zustand(self, layout):
        """Für die Oberfläche: Zustand des Videos zu diesem Layout (oder None)."""
        s = self.schluessel(layout)
        if not s:
            return None
        k = self.a.d["kollagen"].get(s) or {}
        fs, fk = self._fertiges(layout)
        return {"schluessel": fs or s, "status": "fertig" if fs else k.get("status", "wartet"),
                "fortschritt": k.get("fortschritt", 0), "fehler": k.get("fehler", ""),
                "datei": (fk or {}).get("dateien", {}).get("hd") if fs else None,
                "dauer": (fk or {}).get("dauer", 0) if fs else 0,
                "neu": k.get("status") if fs and fs != s else None}

    def aufraeumen(self, behalten):
        """Videos löschen, die kein Layout (auch kein gesendetes) mehr braucht. Bei zufälliger
        Reihenfolge bleibt das letzte fertige Video stehen, bis das neue fertig ist."""
        with self.a.sperre:
            kol = self.a.d["kollagen"]
            basen = {kol[s].get("basis") for s in behalten if s in kol}
            juengste = {}
            for s, k in kol.items():
                if k.get("status") == "fertig" and k.get("basis") in basen:
                    if k.get("zeit", 0) > juengste.get(k["basis"], (0, None))[0]:
                        juengste[k["basis"]] = (k.get("zeit", 0), s)
            bleiben = set(behalten) | {s for _, s in juengste.values()}
            for s in list(kol):
                if s in bleiben or kol[s].get("status") == "läuft":
                    continue
                k = kol.pop(s)
                for datei in (k.get("dateien") or {}).values():
                    try:
                        os.remove(os.path.join(daten.MEDIEN, datei))
                    except OSError:
                        pass

    # ------------------------------------------------------------ Rechnen
    def _schleife(self):
        while True:
            s = self.schlange.get()
            k = self.a.d["kollagen"].get(s)
            if not k or k.get("status") != "wartet":
                continue
            self.laufend = s
            t0 = time.time()
            try:
                k.update(status="läuft", fortschritt=0)
                k["dateien"], k["dauer"] = self._rechnen(s, k)
                k.update(status="fertig", fortschritt=100, fehler="", zeit=time.time())
                self.log(f"Kollage „{k.get('name', '')}“ als Video fertig ({time.time() - t0:.0f} s)")
            except Exception as e:
                k.update(status="fehler", fehler=str(e)[:300], zeit=time.time())
                self.log(f"Kollage „{k.get('name', '')}“ konnte nicht als Video gerechnet werden – {e}", "fehler")
            finally:
                self.laufend = None
                with self.a.sperre:
                    self.a.speichern()
            if k.get("status") == "fertig":
                try:
                    self.bei_fertig()
                except Exception:
                    pass

    def _lauf(self, args, fortschritt=None, dauer=0):
        args = args[:1] + ["-progress", "pipe:1", "-nostats", "-hide_banner"] + args[1:]
        p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=medien.OHNE_FENSTER)
        fehler = []
        t = threading.Thread(target=lambda: fehler.extend(p.stderr.read().decode("utf-8", "replace").splitlines()[-8:]))
        t.start()
        for zeile in p.stdout:
            zeile = zeile.decode("ascii", "replace").strip()
            if fortschritt and dauer and zeile.startswith("out_time_us="):
                try:
                    fortschritt(min(1.0, int(zeile.split("=")[1]) / 1e6 / dauer))
                except ValueError:
                    pass
        rc = p.wait()
        t.join()
        if rc != 0:
            raise RuntimeError("ffmpeg: " + medien._fehlertext("\n".join(fehler), daten.MEDIEN, f"Abbruch (Code {rc})"))

    @staticmethod
    def _hat_ton(pfad):
        r = medien._lauf([medien.FFPROBE, "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                          "-of", "csv=p=0", pfad])
        return bool(r.stdout.strip())

    @staticmethod
    def _passung(teil, W, H):
        """Filter, der Foto/Video in seinen Rahmen setzt, und die Lage darin."""
        bw, bh = _gerade((teil.get("b") or 100) / 100 * W), _gerade((teil.get("h") or 100) / 100 * H)
        px, py = int(round((teil.get("x") or 0) / 100 * W)), int(round((teil.get("y") or 0) / 100 * H))
        f = "format=rgba"
        a = teil.get("ausschnitt")
        if a and a.get("b") and a.get("h"):
            f += f",crop=iw*{a['b'] / 100:.5f}:ih*{a['h'] / 100:.5f}:iw*{a['x'] / 100:.5f}:ih*{a['y'] / 100:.5f}"
        passung = teil.get("anpassung") or "fuellen"
        if passung == "strecken":
            f += f",scale={bw}:{bh}"
            ox, oy = "0", "0"
        elif passung == "einpassen":
            f += f",scale={bw}:{bh}:force_original_aspect_ratio=decrease"
            ox, oy = f"({bw}-w)/2", f"({bh}-h)/2"
        else:
            f += f",scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh}"
            ox, oy = "0", "0"
        deck = teil.get("deckkraft")
        if deck is not None and deck < 100:
            f += f",colorchannelmixer=aa={deck / 100:.3f}"
        return f, px, py, bw, bh, ox, oy

    def _hintergrund(self, b, teil, ziel):
        """Hintergrund (Farbe/Bild) + Rahmenfarbe des Teils + bei Fotos das Foto selbst -> PNG."""
        W, H = b["W"], b["H"]
        if b["hg_bild"]:
            ein = ["-i", os.path.join(daten.MEDIEN, b["hg_bild"])]
            passung = b["hg_anpassung"]
            if passung == "strecken":
                hg = f"[0]scale={W}:{H},setsar=1"
            elif passung == "einpassen":
                hg = (f"[0]scale={W}:{H}:force_original_aspect_ratio=decrease,"
                      f"pad={W}:{H}:-1:-1:color={_farbe(b['hintergrund'])},setsar=1")
            else:
                hg = f"[0]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1"
        else:
            ein = ["-f", "lavfi", "-i", f"color=c={_farbe(b['hintergrund'])}:s={W}x{H}:d=1"]
            hg = "[0]null"
        f, px, py, bw, bh, ox, oy = self._passung(teil, W, H)
        kette = [f"{hg},format=rgba[hg]"]
        if teil.get("hg"):
            kette.append(f"[hg]drawbox=x={px}:y={py}:w={bw}:h={bh}:color={_farbe(teil['hg'])}:t=fill[hg]")
        if teil["video"]:
            kette.append("[hg]format=rgb24")
        else:
            ein += ["-i", os.path.join(daten.MEDIEN, teil["datei"])]
            kette.append(f"[1]{f}[fo]")
            kette.append(f"[hg][fo]overlay=x={px}+{ox}:y={py}+{oy}:format=auto,format=rgb24")
        self._lauf([medien.FFMPEG, "-y", "-v", "error", *ein, "-filter_complex", ";".join(kette),
                    "-frames:v", "1", ziel])

    def _teil_voll(self, b, teil, laenge, zoom, ton, tmp, ziel):
        """Einen Teil in voller Länge auf die Leinwand setzen (Zwischenformat mit PCM-Ton)."""
        W, H = b["W"], b["H"]
        bild = os.path.join(tmp, "hg.png")
        self._hintergrund(b, teil, bild)
        n = _bilder(laenge)
        stand = f"[0]format=yuv420p,loop=loop={n - 1}:size=1:start=0,settb=1/{FPS},setpts=N,fps={FPS}"
        ein = ["-i", bild]
        if teil["video"]:
            ein += ["-i", os.path.join(daten.MEDIEN, teil["datei"])]
            f, px, py, bw, bh, ox, oy = self._passung(teil, W, H)
            kette = [f"{stand}[hg]", f"[1:v]fps={FPS},setpts=PTS-STARTPTS,{f}[vi]",
                     f"[hg][vi]overlay=x={px}+{ox}:y={py}+{oy}:eof_action=repeat:format=auto,trim=end_frame={n},format=yuv420p[v]"]
        else:
            kette = [stand]
            if zoom:
                # langsamer Zoom über die ganze Standzeit: Bild für Bild etwas größer rechnen und die
                # Mitte ausschneiden (zoompan bräuchte ein vierfach großes Bild -> zu viel Speicher)
                kette[0] += (f",scale=w='2*trunc({W}*(1+0.12*n/{n})/2)':h='2*trunc({H}*(1+0.12*n/{n})/2)':"
                             f"eval=frame:flags=bicubic,crop={W}:{H}:(iw-{W})/2:(ih-{H})/2,setsar=1")
            kette[0] += ",format=yuv420p[v]"
        if ton:
            if teil["video"] and teil.get("ton") and self._hat_ton(os.path.join(daten.MEDIEN, teil["datei"])):
                kette.append(f"[1:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=end={n / FPS:.4f}[a]")
            else:
                kette.append(f"anullsrc=r=48000:cl=stereo,atrim=end={n / FPS:.4f}[a]")
        self._lauf([medien.FFMPEG, "-y", "-v", "error", *ein, "-filter_complex", ";".join(kette),
                    "-map", "[v]", *(["-map", "[a]"] if ton else []), *ZWISCHEN, *([] if ton else ["-an"]), ziel])

    def _ausschnitt(self, quelle, von, laenge, ton, ziel):
        """Stück [von, von+laenge) aus einem Zwischenvideo (bildgenau, neu kodiert)."""
        a, n = _bilder(von) if von > 0 else 0, _bilder(laenge)
        kette = [f"[0:v]trim=start_frame={a}:end_frame={a + n},setpts=PTS-STARTPTS[v]"]
        if ton:
            kette.append(f"[0:a]atrim=start={a / FPS:.4f}:end={(a + n) / FPS:.4f},asetpts=PTS-STARTPTS[a]")
        self._lauf([medien.FFMPEG, "-y", "-v", "error", "-i", quelle, "-filter_complex", ";".join(kette),
                    "-map", "[v]", *(["-map", "[a]"] if ton else []), *ZWISCHEN, *([] if ton else ["-an"]), ziel])

    def _uebergang(self, alt, alt_laenge, neu, art, d, ton, ziel):
        """Übergangsstück: letzte d Sekunden von alt -> erste d Sekunden von neu."""
        n = _bilder(d)
        ende = _bilder(alt_laenge)
        if art == "keiner":
            return self._ausschnitt(neu, 0, d, ton, ziel)
        kette = [f"[0:v]trim=start_frame={ende - n}:end_frame={ende},setpts=PTS-STARTPTS,fps={FPS}[x]",
                 f"[1:v]trim=end_frame={n},setpts=PTS-STARTPTS,fps={FPS}[y]",
                 f"[x][y]xfade=transition={XFADE.get(art, 'fade')}:duration={n / FPS:.4f}:offset=0,format=yuv420p[v]"]
        if ton:
            kette += [f"[0:a]atrim=start={(ende - n) / FPS:.4f}:end={ende / FPS:.4f},asetpts=PTS-STARTPTS[p]",
                      f"[1:a]atrim=end={n / FPS:.4f},asetpts=PTS-STARTPTS[q]",
                      f"[p][q]acrossfade=d={n / FPS:.4f}[a]"]
        self._lauf([medien.FFMPEG, "-y", "-v", "error", "-i", alt, "-i", neu, "-filter_complex", ";".join(kette),
                    "-map", "[v]", *(["-map", "[a]"] if ton else []), *ZWISCHEN, *([] if ton else ["-an"]), ziel])

    def _rechnen(self, s, k):
        b = k["beschreibung"]
        W, H, sek = b["W"], b["H"], b["sek"]
        d = _ueberblendung(sek)
        zufall = random.Random(s)
        teile = list(b["teile"])
        if not teile:
            raise RuntimeError("keine verwendbaren Fotos oder Videos")
        if b["reihenfolge"] == "zufall":
            zufall.shuffle(teile)
        n = len(teile)
        # Länge jedes Teils in voller Fassung: Foto = Standzeit + Übergang, Video = ganzes Video;
        # ein sehr kurzes Video steht wie ein Foto (sein letztes Bild bleibt stehen, Ton wird mit Stille aufgefüllt)
        foto = sek + d if n > 1 else sek
        laengen = [((foto if _zu_kurz(t["dauer"], sek) else t["dauer"]) if t["video"] else foto) for t in teile]
        laengen = [_bilder(x) / FPS for x in laengen]
        # arten[j] = Übergang HIN ZU Teil j (arten[0] = vom letzten zurück zum ersten)
        arten, letzte = [], None
        for _ in range(n):
            art = b["uebergang"]
            if art not in XFADE:
                art = letzte = zufall.choice([x for x in ZUFALL if x != letzte])
            arten.append(art)
        ton = any(t["video"] and t.get("ton") for t in teile)
        schritte = n + (2 * n if n > 1 else 0) + 1
        erledigt = [0]

        def weiter(teil=1.0):
            k["fortschritt"] = round(min(99.0, (erledigt[0] + teil) / schritte * 100), 1)

        tmp = tempfile.mkdtemp(prefix="kollage-", dir=daten.MEDIEN)
        try:
            voll = []
            for j, t in enumerate(teile):
                ziel = os.path.join(tmp, f"voll{j}.mkv")
                self._teil_voll(b, t, laengen[j], not t["video"] and arten[j] == "kenburns", ton, tmp, ziel)
                voll.append(ziel)
                erledigt[0] += 1; weiter(0)
            if n == 1:
                stuecke = voll
            else:
                stuecke = []
                for j in range(n):
                    # Mittelstück von Teil j: ohne die ersten d Sekunden (gehören zum Übergang davor)
                    # und ohne die letzten d Sekunden (gehören zum Übergang danach)
                    mitte = os.path.join(tmp, f"mitte{j}.mkv")
                    self._ausschnitt(voll[j], d, laengen[j] - 2 * d, ton, mitte)
                    erledigt[0] += 1; weiter(0)
                    ueber = os.path.join(tmp, f"ueber{j}.mkv")
                    nach = (j + 1) % n
                    self._uebergang(voll[j], laengen[j], voll[nach], arten[nach], d, ton, ueber)
                    erledigt[0] += 1; weiter(0)
                    stuecke += [mitte, ueber]
            gesamt = sum(laengen) - (n * d if n > 1 else 0)
            liste = os.path.join(tmp, "liste.txt")
            with open(liste, "w", encoding="utf-8") as f:
                for st in stuecke:
                    f.write("file '" + os.path.basename(st) + "'\n")
            sd_b, sd_h = (1280, _gerade(1280 * H / W)) if W >= H else (_gerade(1280 * W / H), 1280)
            hd_b, hd_h = (min(W, 1920), _gerade(min(W, 1920) * H / W)) if W >= H else (_gerade(min(H, 1920) * W / H), min(H, 1920))
            dateien = {"hd": f"kollage_{s}_hd.mp4", "sd": f"kollage_{s}_sd.mp4"}
            teil = {x: os.path.join(tmp, f) for x, f in dateien.items()}
            x264 = ["-c:v", "libx264", "-preset", "veryfast", "-profile:v", "high", "-crf", "21", "-pix_fmt", "yuv420p",
                    "-g", str(FPS * 2), "-movflags", "+faststart"]
            x264 += ["-c:a", "aac", "-b:a", "128k"] if ton else ["-an"]
            self._lauf([medien.FFMPEG, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", liste,
                        "-filter_complex", f"[0:v]split[a][b];[a]scale={hd_b}:{hd_h}:flags=bicubic,setsar=1[hd];"
                                           f"[b]scale={sd_b}:{sd_h}:flags=bicubic,setsar=1[sd]",
                        "-map", "[hd]", *(["-map", "0:a"] if ton else []), "-level", "4.1", "-maxrate", "8M", "-bufsize", "12M", *x264, teil["hd"],
                        "-map", "[sd]", *(["-map", "0:a"] if ton else []), "-level", "4.0", "-maxrate", "4M", "-bufsize", "8M", *x264, teil["sd"]],
                       weiter, gesamt)
            for x, f in dateien.items():
                os.replace(teil[x], os.path.join(daten.MEDIEN, f))
            return dateien, round(gesamt, 3)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
