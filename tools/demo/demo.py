"""ApoAid TV – Demo-Server mit Beispieldaten (für README-Screenshots und zum Ausprobieren).
  python3 tools/demo/plakate.py  und die PNGs (siehe Kopf von plakate.py) vorher erzeugen
  python3 tools/demo/demo.py     startet den Server auf Port 8091 (Daten in tools/demo/aus/daten, Passwort demo123),
                                 füllt ihn und meldet vier erfundene Bildschirme, bis Strg+C."""
import datetime as dt, json, os, subprocess, sys, time, urllib.request, http.cookiejar, threading
HIER = os.path.dirname(os.path.abspath(__file__))
AUS = os.path.join(HIER, "aus")
PORT = int(os.environ.get("DEMO_PORT", "8091"))
URL = f"http://127.0.0.1:{PORT}"
jar = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

def api(pfad, daten=None, roh=None, typ="application/json"):
    body = roh if roh is not None else (json.dumps(daten).encode() if daten is not None else None)
    r = urllib.request.Request(URL + pfad, data=body, headers={"Content-Type": typ} if body is not None else {})
    with op.open(r, timeout=60) as a:
        t = a.read()
    return json.loads(t) if t else None

def server():
    env = dict(os.environ, APOAIDTV_DATEN=os.path.join(AUS, "daten"))
    return subprocess.Popen([sys.executable, "-m", "tvserver", "--port", str(PORT)], cwd=os.path.join(HIER, "..", "..", "server"),
                            env=env, stdout=open(os.path.join(AUS, "server.log"), "a"), stderr=subprocess.STDOUT)

BILDSCHIRME = [  # id, name, modell, klasse, system, auflösung
    ("demo-pi-links", "Schaufenster links", "Raspberry Pi 4 Model B Rev 1.5", "pi4", "pi", "1920x1080"),
    ("demo-pi-rechts", "Schaufenster rechts", "Raspberry Pi 4 Model B Rev 1.5", "pi4", "pi", "1080x1920"),
    ("demo-pi-verkauf", "Verkaufsraum", "Raspberry Pi 3 Model B Plus Rev 1.4", "pi3", "pi", "1280x720"),
    ("pc-demo-beratung", "Beratungsecke", "Windows-PC 10 BERATUNG", "", "windows", "1920x1080"),
]
spielt = {}
def melden_schleife(stopp):
    tok = {}
    while not stopp.is_set():
        for i, (kid, name, modell, kl, sy, aufl) in enumerate(BILDSCHIRME):
            d = {"id": kid, "token": tok.get(kid, ""), "name": name, "version": open(os.path.join(HIER, "..", "..", "VERSION")).read().strip(),
                 "modell": modell, "modell_klasse": kl, "hostname": "apoaidtv-" + kid[-5:], "spielt": spielt.get(kid),
                 "temp": [48, 51, 57, None][i], "zeit": time.time(), "bildschirm": aufl, "system": sy, "port": 8765 if sy == "windows" else 80,
                 "speicher": {"gesamt": 29e9 if sy == "pi" else 240e9, "frei": [21e9, 22e9, 9e9, 120e9][i], "medien": [3.1e8, 2.2e8, 1.4e8, 3.1e8][i]}}
            try:
                r = api("/api/klient/melden", d)
                if r.get("token"): tok[kid] = r["token"]
            except Exception as e:
                print("melden:", e)
        stopp.wait(10)

def fuellen():
    api("/api/anmelden", {"passwort": "demo123"})
    A = api("/api/alles")
    if A["medien"]:
        return A
    m = {}
    for n in ["Grippeimpfung", "Sonnenschutz", "Vitamin D", "Blutdruck messen", "Reiseapotheke", "Wir sind da"]:
        roh = open(os.path.join(AUS, "plakate", n + ".png"), "rb").read()
        m[n] = api("/api/hochladen?name=" + urllib.request.quote(n + ".png"), roh=roh, typ="application/octet-stream")["id"]
    for _ in range(120):
        A = api("/api/alles")
        if all(x["status"] == "fertig" for x in A["medien"].values()): break
        time.sleep(1)
    voll = lambda mid, **k: dict({"id": "e" + mid[-6:], "typ": "medium", "medium": mid, "x": 0, "y": 0, "b": 100, "h": 100, "anpassung": "fuellen"}, **k)
    L = {}
    L["Grippe"] = api("/api/layout/speichern", {"layout": {"name": "Grippeimpfung", "format": "quer", "hintergrund": "#0b4f8a",
        "elemente": [voll(m["Grippeimpfung"]), {"id": "t1", "typ": "text", "text": "Termine heute: 14–18 Uhr", "x": 58, "y": 84, "b": 38, "h": 10,
                     "schrift": 4.2, "farbe": "#0b4f8a", "hg": "#ffffff", "fett": True, "ausrichtung": "mitte", "rund": 12}]}})["id"]
    L["Vitamin"] = api("/api/layout/speichern", {"layout": {"name": "Vitamin D", "format": "quer", "elemente": [voll(m["Vitamin D"])]}})["id"]
    L["Blut"] = api("/api/layout/speichern", {"layout": {"name": "Blutdruck messen", "format": "quer", "elemente": [voll(m["Blutdruck messen"])]}})["id"]
    L["Duo"] = api("/api/layout/speichern", {"layout": {"name": "Sommer: Sonne + Reise", "format": "quer", "hintergrund": "#ffffff",
        "elemente": [voll(m["Sonnenschutz"], x=2, y=4, b=47, h=92, anpassung="einpassen", rund=10),
                     voll(m["Reiseapotheke"], x=51, y=4, b=47, h=92, anpassung="einpassen", rund=10)]}})["id"]
    L["Da"] = api("/api/layout/speichern", {"layout": {"name": "Wir sind da (hoch)", "format": "hoch", "elemente": [voll(m["Wir sind da"])]}})["id"]
    g1 = api("/api/gruppe/speichern", {"name": "Schaufenster"})["id"]
    api("/api/gruppe/speichern", {"name": "Verkaufsraum"})
    A = api("/api/alles")
    kl = {k["name"]: k["id"] for k in A["klienten"].values()}
    farben = {"Schaufenster links": "#c8102e", "Schaufenster rechts": "#1f6fd1", "Verkaufsraum": "#1e8e3e", "Beratungsecke": "#e08a00"}
    for n, kid in kl.items():
        api("/api/klient/speichern", {"id": kid, "farbe": farben[n], "gruppe": g1 if n.startswith("Schaufenster") else "",
                                      "ausrichtung": "hoch" if n.endswith("rechts") else ""})
    e = lambda l, d=10: {"layout": L[l], "dauer": d}
    heute = dt.date.today(); tg = lambda n, t="00:00": (heute + dt.timedelta(days=n)).isoformat() + "T" + t
    mo = (7 - heute.weekday()) % 7 or 7          # nächster Montag
    api("/api/kampagne/speichern", {"kampagne": {"name": "Dauerprogramm", "prioritaet": 5, "endlos": True, "ohne_ende": True,
        "start": tg(-60), "eintraege": [e("Vitamin"), e("Blut"), e("Duo", 12)], "ziele": {"alle": True}}})
    api("/api/kampagne/speichern", {"kampagne": {"name": "Grippeimpfung Herbst", "prioritaet": 1, "endlos": True,
        "start": tg(-10), "ende": tg(11, "23:59"), "eintraege": [e("Grippe", 15), e("Vitamin")], "ziele": {"gruppen": [g1]}}})
    api("/api/kampagne/speichern", {"kampagne": {"name": "Blutdruck-Woche", "prioritaet": 2, "endlos": True,
        "start": tg(mo), "ende": tg(mo + 6, "23:59"), "tage": [0, 1, 2, 3, 4], "eintraege": [e("Blut", 20)],
        "ziele": {"klienten": [kl["Verkaufsraum"], kl["Beratungsecke"]]}}})
    api("/api/kampagne/speichern", {"kampagne": {"name": "Hochformat rechts", "prioritaet": 3, "endlos": True, "ohne_ende": True,
        "start": tg(-20), "eintraege": [e("Da", 20)], "ziele": {"klienten": [kl["Schaufenster rechts"]]}}})
    api("/api/kampagne/speichern", {"kampagne": {"name": "Sommer-Aktion", "aktiv": False, "prioritaet": 2, "endlos": True,
        "start": f"{heute.year + 1}-06-01T00:00", "ende": f"{heute.year + 1}-08-31T23:59", "eintraege": [e("Duo")], "ziele": {"alle": True}}})
    api("/api/senden", {})
    return api("/api/alles")

def spielt_setzen():
    spielt.update({"demo-pi-links": {"kampagne": "Dauerprogramm", "layout": "Vitamin D"},
                   "demo-pi-rechts": {"kampagne": "Hochformat rechts", "layout": "Wir sind da (hoch)"},
                   "demo-pi-verkauf": {"kampagne": "Dauerprogramm", "layout": "Sommer: Sonne + Reise"},
                   "pc-demo-beratung": {"kampagne": "Dauerprogramm", "layout": "Blutdruck messen"}})

def starten():
    """Server + Melde-Schleife starten, Daten füllen. Gibt (prozess, stopp) zurück."""
    p = server()
    for _ in range(60):
        try: api("/api/gesund"); break
        except Exception: time.sleep(0.5)
    spielt_setzen()
    stopp = threading.Event()
    threading.Thread(target=melden_schleife, args=(stopp,), daemon=True).start()
    time.sleep(2)
    fuellen()
    return p, stopp

def sitzung():
    return next(c.value for c in jar if c.name == "tvsitzung")

if __name__ == "__main__":
    p, stopp = starten()
    print(f"Demo läuft: {URL}  (Passwort demo123) – Strg+C beendet")
    try:
        p.wait()
    except KeyboardInterrupt:
        stopp.set(); p.terminate()
