"""ApoAid TV – Server starten:  python -m tvserver  [--port 80] [--passwort-zuruecksetzen]"""
import argparse
import os
import sys
import time

from . import daten, erkennung, kollage, medien, web


def main():
    p = argparse.ArgumentParser(prog="tvserver")
    p.add_argument("--port", type=int, default=int(os.environ.get("APOAIDTV_PORT", "80")))
    p.add_argument("--passwort-zuruecksetzen", action="store_true",
                   help="Passwort löschen; beim nächsten Öffnen der Oberfläche wird ein neues festgelegt")
    args = p.parse_args()

    if sys.stdout is None:   # pythonw.exe (Windows-Autostart) hat keine Konsole -> in eine Datei schreiben
        os.makedirs(daten.ORDNER, exist_ok=True)
        sys.stdout = sys.stderr = open(os.path.join(daten.ORDNER, "server.log"), "a", encoding="utf-8", buffering=1)
    ablage = daten.Ablage()
    log = daten.Protokoll()
    if args.passwort_zuruecksetzen:
        ablage.d["passwort"] = {"hash": "", "salz": ""}
        ablage.speichern()
        log("Passwort zurückgesetzt (Befehlszeile)", "warnung")
        print("Passwort gelöscht. Beim nächsten Öffnen von http://tv.local ein neues festlegen.")
        return

    werkstatt = medien.Werkstatt(ablage, log)
    kollagen = kollage.Kollagen(ablage, log)
    app = web.App(ablage, log, werkstatt, kollagen)
    kollagen.bei_fertig = app.kollage_fertig
    handler = web.bauen(app)
    server = None
    for port in (args.port, 8080, 8090):
        try:
            server = web.Server(("", port), handler)
            break
        except OSError as e:
            log(f"Port {port} nicht verfügbar ({e})", "warnung")
    if not server:
        log("Kein Port frei – Abbruch", "fehler")
        sys.exit(1)
    app.port = server.server_address[1]
    log(f"ApoAid TV {web.VERSION} gestartet, Port {app.port}, Daten in {daten.ORDNER}, ffmpeg: {medien.FFMPEG}")
    if not os.environ.get("APOAIDTV_OHNE_MDNS"):
        erkennung.MDNS(lambda: ablage.d["einstellungen"].get("hostname", "tv"), log).start()
    erkennung.Rundruf(lambda: app.port, lambda: ablage.d["einstellungen"].get("titel"), log).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
