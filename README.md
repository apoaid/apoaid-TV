# ApoAid TV

Digital Signage für Apotheken: Ein **Server** auf dem Apotheken-PC verwaltet alles, **Raspberry Pis** an den
Fernsehern zeigen die Kampagnen. Bedienung im Browser unter **http://tv.local**, mit Passwort geschützt.

```
 Apotheken-PC (Windows)                       Raspberry Pi am Fernseher (beliebig viele)
 ┌─────────────────────────────┐   WLAN/LAN   ┌──────────────────────────────────────┐
 │ ApoAid-TV-Server            │◄────────────►│ meldet sich alle 20 s, lädt Plan +   │
 │  • Weboberfläche tv.local   │  findet den  │ Medien in den eigenen Speicher und   │
 │  • ffmpeg wandelt Medien um │  Server über │ spielt auch weiter, wenn der PC aus  │
 │  • sendet stündlich oder    │  tv.local    │ ist. Einrichtung per Handy wie beim  │
 │    auf Knopfdruck           │  + Rundruf   │ Notdienst-Navigator.                 │
 └─────────────────────────────┘              └──────────────────────────────────────┘
```

## So sieht ApoAid TV aus

Beim ersten Anmelden fragt ApoAid TV „Neu hier?“ und führt auf Wunsch in etwa fünf Minuten durch alles, mit
kleinen Animationen. Später startet **? Tour** oben rechts die Führung wieder.

![Neu hier? – die geführte Tour startet auf Wunsch beim ersten Anmelden](doku/bilder/oberflaeche-tour-frage.png)

**Übersicht:** Alle Bildschirme auf einen Blick: was sie gerade zeigen, Speicher, Auflösung, Hoch- oder Querformat,
Bildschirmfoto auf Knopfdruck. Raspberry Pis und Windows-PCs stehen nebeneinander.

![Übersicht mit vier Bildschirmen](doku/bilder/oberflaeche-uebersicht.png)

**Kalender:** Jede Farbe ist ein Bildschirm, die Zahl ist die Priorität. Überschneiden sich Kampagnen, gewinnt die
wichtigere. Was verdrängt wird, erscheint blass und gestreift, hier das Dauerprogramm während der Grippeimpfung.

![Kalender mit Prioritäten](doku/bilder/oberflaeche-kalender.png)

**Upload:** Bilder, Videos und PDFs in den Rahmen ziehen. Der Server rechnet alles passend für die Fernseher um.

![Upload und Mediathek](doku/bilder/oberflaeche-upload.png)

**Layout:** Medien auf die Fläche ziehen, Größe und Ausschnitt wählen, Text darübersetzen. Was man hier sieht,
zeigt der Fernseher genauso.

![Layout-Editor](doku/bilder/oberflaeche-layout.png)

**Fotokollage:** Ein Haken macht aus einem Layout eine Diashow mit 20 Übergängen.

![Fotokollage mit erklärender Tour](doku/bilder/oberflaeche-tour-kollage.png)

**Kampagne:** Layouts per Doppelklick aus dem Vorrat holen, Zeitraum, Priorität und Bildschirme wählen, fertig.

![Kampagne mit Priorität und Layout-Vorrat](doku/bilder/oberflaeche-kampagne.png)

Die Tour hebt jeden Bereich hervor und erklärt ihn, zum Beispiel wie ein Medium auf die Fläche gezogen wird:

![Tour: Medien auf die Fläche ziehen](doku/bilder/oberflaeche-tour-ziehen.png)

<sub>Alle Plakate und Bildschirme auf diesen Bildern sind erfunden. Die Bilder entstehen mit `tools/demo/shots.py`
aus einem Demo-Server (`tools/demo/demo.py`, Passwort `demo123`).</sub>

## Einrichten mit einem Klick (Windows, für Laien)

**[ApoAidTV-Setup.exe herunterladen](https://github.com/apoaid/apoaid-tv/releases/download/setup/ApoAidTV-Setup.exe)**
und doppelklicken.

> [!IMPORTANT]
> **Wichtig:** Windows warnt beim ersten Start („Der Computer wurde durch Windows geschützt“), weil das
> Setup-Programm nicht kostenpflichtig signiert ist: auf **„Weitere Informationen“** und dann
> **„Trotzdem ausführen“** klicken.

Ein Fenster führt Schritt für Schritt durch alles:

1. **Server einrichten:** prüft, ob im Netz schon ein ApoAid-TV-Server läuft (dann mit Warnung und der Frage, ob er
   *wirklich* abgeschaltet ist), und installiert ihn bzw. bringt ihn auf den neuesten Stand.
2. **SD-Karte bespielen:** Karte in den Kartenleser stecken und auswählen. Gezeigt werden nur Wechseldatenträger
   (USB, SD), nie die Festplatte. Vor dem Löschen kommen ein Haken und eine letzte Sicherheitsfrage.
3. **Netzwerk:** WLAN-Name und Passwort sind schon aus den WLAN-Einstellungen des PCs eingetragen (bitte prüfen).
   Alternativ: Netzwerkkabel oder später per QR-Code am Fernseher. Optional ein Name wie „Schaufenster links“.
4. Das fertige Karten-Image wird von GitHub geladen (nur beim ersten Mal, etwa 1 GB, dann zwischengespeichert in
   `C:\ProgramData\ApoAidTV\sd-karte`), auf die Karte geschrieben und zur Kontrolle zurückgelesen. Die WLAN-Daten
   kommen als `apoaidtv.txt` dazu.
5. Karte in den Pi, Pi an den Fernseher, Strom an. Nach 3–5 Minuten erscheint er in der Übersicht.

**Deinstallieren:** Setup.exe noch einmal starten und **„ApoAid TV von diesem PC entfernen“** wählen. Das geht für
die Zentrale und für einen Schaufenster-PC. Die Daten (Medien, Layouts, Kampagnen) bleiben liegen, außer man setzt den
Haken „Auch alle Daten löschen“. Backups am Backup-Ziel werden nie gelöscht.

Weitere Karten später: Desktop-Verknüpfung **„ApoAid TV – SD-Karte bespielen“**.

Das Setup holt sich bei jedem Start die neueste Fassung von GitHub. Das Karten-Image muss nur selten neu gebaut werden
(siehe [image/README.md](image/README.md)): Der Pi bringt sich nach dem ersten Kontakt mit dem Server selbst auf den
neuesten Stand.

## Windows-PC als Schaufenster-Bildschirm (statt Raspberry Pi)

Im Setup-Programm „Dieser PC steht im Schaufenster“ wählen (oder von Hand, PowerShell als Administrator:
`irm https://raw.githubusercontent.com/apoaid/apoaid-tv/stabil/windows/bildschirm-install.ps1 | iex`).

- Dasselbe Bildschirm-Programm wie auf dem Pi (eigenes Python in `C:\ProgramData\ApoAidTV-Bildschirm`), lokal auf
  Port 8765. Microsoft Edge zeigt die Kampagne im Vollbild-Kiosk (ersatzweise Google Chrome).
- Die Windows-Aufgabe „ApoAid TV Bildschirm“ startet alles **nach jeder Anmeldung**. Das Setup kann die automatische
  Anmeldung beim Einschalten einrichten (Passwort wird dafür in Windows hinterlegt – am besten ein eigenes Konto
  für den Schaufenster-PC).
- Bildschirmschoner und Standby sind aus. Geht Edge zu, startet er nach einer Minute wieder.
- Pausieren: Alt+F4, dann Desktop-Verknüpfung **„ApoAid TV Bildschirm an-aus“**; damit auch wieder einschalten.
- Updates holt er sich wie die Pis vom Server. „Neustart“ in der Übersicht startet den PC neu,
  „Bildschirmfoto“ funktioniert auch.
- Kennung `pc-…` aus der Windows-MachineGuid. Entfernen: `C:\ProgramData\ApoAidTV-Bildschirm\bildschirm-deinstallieren.ps1`.
- Zentrale und Schaufenster dürfen auch derselbe PC sein (Server Port 80, Bildschirm Port 8765).

**Windows-Versionen:** Windows 10 und 11; Windows 8.1 geht auch, für Zentrale und Schaufenster. Darunter nehmen die
Installer Python 3.11 (die letzte Fassung für Windows 8.1) statt 3.12, installieren bei Bedarf die
Visual-C++-Laufzeit und, für den Schaufenster-PC, Microsoft Edge (auf Windows 8.1 die letzte dafür erhältliche
Fassung 109). Sie laufen mit dem alten PowerShell 4. Ein Schaufenster-PC darf auch ein 32-bit-Windows haben, die Zentrale
braucht 64 bit. Windows 8.0 sollte vorher das kostenlose Update auf 8.1 bekommen.

## Server installieren

### Windows: ein Befehl (für Fortgeschrittene)

PowerShell öffnen und eingeben:

```powershell
irm https://raw.githubusercontent.com/apoaid/apoaid-tv/stabil/windows/install.ps1 | iex
```

Windows fragt nach Administratorrechten. Danach laufen nacheinander:

- Ist ApoAid TV auf dem PC schon installiert, fragt der Installer, ob die vorhandene Version überschrieben werden
  soll (die Daten bleiben erhalten).
- Danach wird geprüft, ob im Netzwerk schon ein ApoAid-TV-Server läuft. Dann nennt der Installer Computername und
  IP-Adresse des anderen Servers und fragt, ob trotzdem installiert werden soll (Vorgabe: nein, denn zwei Server
  würden sich um die Bildschirme streiten). Bei „ja“ folgt die Sicherheitsfrage, ob der andere Server **wirklich**
  abgeschaltet ist; danach prüft der Installer erneut und warnt, falls er noch antwortet. Mit `$env:APOAIDTV_JA = 1` laufen alle Fragen mit der Vorgabe durch.
- Python (eigene Kopie in `C:\Program Files\ApoAidTV`, ein vorhandenes Python bleibt unberührt), ffmpeg und das
  PDF-Werkzeug poppler werden geladen.
- Im Task-Manager heißt der Server **ApoAid TV Server** (ApoAidTV.exe).
- Eine Windows-Aufgabe startet den Server **beim Hochfahren**, auch ohne Anmeldung.
- Die Firewall gibt den Server für die Bildschirme frei.
- Auf dem Desktop erscheint die Verknüpfung „ApoAid TV“.

Ohne Internetzugang zu GitHub: Projektordner auf den PC kopieren und `windows\installieren.cmd` doppelklicken.

Derselbe Befehl aktualisiert später. Die Daten in `C:\ProgramData\ApoAidTV` bleiben erhalten.
`windows\deinstallieren.ps1` entfernt das Programm, `windows\passwort-zuruecksetzen.ps1` hilft bei vergessenem Passwort.

**Warum nicht Docker unter Windows?** Docker Desktop braucht WSL2, Virtualisierung im BIOS und einen
Neustart. Es startet erst, wenn sich jemand anmeldet. Vor allem reicht es die Netzwerk-Rundrufe (mDNS)
nicht ins Apothekennetz durch, also fänden die Bildschirme den Server unter `tv.local` nicht. Die
Windows-Installation hat diese Probleme nicht und braucht nichts außer sich selbst.

### Linux, Synology & Co.: Docker

Ordner anlegen und hineinwechseln (auf einer Synology z. B. `/volume1/docker/apoaid-TV`):

```bash
mkdir -p ~/docker/apoaid-TV/daten && cd ~/docker/apoaid-TV
```

Dort eine Datei `docker-compose.yml` mit diesem Inhalt anlegen:

```yaml
services:
  apoaidtv:
    build:
      context: https://github.com/apoaid/apoaid-tv.git#stabil   # baut direkt aus GitHub, kein Herunterladen nötig
      dockerfile: docker/Dockerfile
    image: apoaidtv-server
    container_name: apoaidtv
    network_mode: host            # nötig, damit die Bildschirme den Server über tv.local finden
    environment:
      - APOAIDTV_PORT=80          # Port 80 belegt (z. B. Synology)? 8080 nehmen, dann http://tv.local:8080
      - TZ=Europe/Berlin
    volumes:
      - ./daten:/daten            # alle Daten liegen in docker/apoaid-TV/daten
    restart: unless-stopped
```

Starten (und später genauso aktualisieren):

```bash
docker compose up -d --build
```

Auf der Synology geht das auch im **Container Manager → Projekt → Erstellen**: Pfad `/docker/apoaid-TV` wählen und
den Inhalt oben einfügen. `network_mode: host` ist nötig, damit `tv.local` und die Suche der Bildschirme
funktionieren. Docker Desktop unter Windows/macOS reicht diese Rundrufe nicht ins Netz durch, dort die
Windows-Installation nehmen. Wer das Projekt ohnehin geklont hat, kann auch
`docker compose -f docker/docker-compose.yml up -d --build` nehmen (Daten dann in `docker/daten/`).

### Ohne Installation (zum Ausprobieren)

```bash
cd server && python3 -m tvserver --port 8080     # braucht nur Python 3 + ffmpeg
```

## Bildschirm (Raspberry Pi) einrichten

Am einfachsten mit dem Setup-Programm (siehe oben). Ohne Windows: das Karten-Image
[ApoAidTV-Pi.img.zip](https://github.com/apoaid/apoaid-tv/releases/download/pi-image/ApoAidTV-Pi.img.zip) mit dem
Raspberry Pi Imager („Eigenes Image“) auf die Karte schreiben und danach auf dem sichtbaren Teil der Karte eine Datei
`apoaidtv.txt` anlegen:

```
WLAN_NAME=Apotheke
WLAN_PASSWORT=geheim
BILDSCHIRM_NAME=Schaufenster links
```

Beim Einschalten zeigt der Fernseher das ApoAid-TV-Logo und eine kurze Liste, was man für die erste Einrichtung
bereitlegen sollte (Vorlage: `tools/startbild.html`). Ohne diese Datei zeigt der Fernseher die Einrichtung per QR-Code. Nach der Übernahme heißt die Datei
`apoaidtv-eingerichtet.txt` und enthält kein Passwort mehr.

Von Hand auf einem frischen Raspberry Pi OS:

1. Raspberry Pi OS Lite (64 bit) auf die SD-Karte, im Imager SSH einschalten.
2. Auf dem Pi:
   `curl -fsSL https://raw.githubusercontent.com/apoaid/apoaid-tv/stabil/client/einrichten-online.sh | sudo bash`,
   danach `sudo reboot`.
3. Der Fernseher zeigt Name und Passwort des Einrichtungs-WLANs `ApoAidTV-XXXX` samt QR-Code. Mit dem Handy
   verbinden, das Apotheken-WLAN wählen, fertig. Der Pi sucht den Server dann selbst und erscheint in der Übersicht.

Danach ist der Bildschirm im Apothekennetz unter `http://apoaidtv.local/einrichtung` erreichbar (Name,
Passwort, feste Serveradresse). Werksreset: leere Datei `apoaidtv-reset.txt` auf die Boot-Partition legen.

**Empfohlen: Raspberry Pi 4** (2 GB reichen). Er spielt Videos in Full HD flüssig. Ein Pi 3B+ geht auch,
bekommt aber nur 720p.

| Pi | Videos |
|----|--------|
| **Pi 4 (empfohlen)** | 1080p (Einstellung „Videos zusätzlich in Full HD umwandeln“) |
| Pi 5 | 1080p, wie Pi 4 |
| Pi 3B+ | 720p (gemessen: 1080p verwirft im Browser 22 % der Bilder, 720p läuft flüssig) |

Der Ton ist bei jedem neuen Bildschirm aus. Einschalten lässt er sich je Bildschirm in der **Übersicht** (Haken „Ton“).

**Der Server aktualisiert sich selbst** (Windows-Installation): Er schaut alle 6 Stunden in die Datei `VERSION` im
Zweig `stabil` auf GitHub. Ist sie höher, installiert er die neue Version, wenn in *Einstellungen → Über diesen
Server* „automatisch“ an ist (Vorgabe), sonst per Knopf „Jetzt aktualisieren“. Dafür startet er eine einmalige
Windows-Aufgabe, die `windows/install.ps1` aus dem Zweig `stabil` ohne Rückfragen ausführt; Protokoll in
`C:\ProgramData\ApoAidTV\aktualisierung.log`. Die Daten bleiben unberührt. Freigeben einer neuen Version:
Entwicklung auf `main`, dann `VERSION` hochzählen und `main` nach `stabil` übernehmen.

**Updates kommen von selbst.** Wer den Server aktualisiert (Installer erneut ausführen bzw. neues Docker-Abbild),
aktualisiert damit auch alle Bildschirme. Der Server nennt bei jeder Meldung (alle 20 s) einen Fingerabdruck
seines Pi-Programms. Weicht der vom installierten ab, lädt der Pi das Paket (rund 100 KB), prüft den Fingerabdruck,
spielt es ein und startet Anzeige und Dienst neu. Der Fernseher ist dabei ein paar Sekunden schwarz. Die bisherige
Fassung bleibt in `/var/lib/apoaidtv/update/vorher`. In der Übersicht steht so lange „wird aktualisiert …“. Ein
neues SD-Karten-Image ist dafür nicht nötig. Nur ein Pi, der noch **vor** dem Auto-Update eingerichtet wurde,
braucht einmal `sudo ./client/install.sh`.
Systemeinstellungen (z. B. der Grafikspeicher des Pi 3) ändert das Update nicht; dafür `install.sh`.
Hinweis: Der Pi vertraut dem Server, den er im Apothekennetz findet. Wer dort einen falschen Server aufstellt,
könnte den Bildschirmen auch ein falsches Programm schicken – das Apothekennetz sollte also kein offenes Gäste-WLAN sein.

## Wenn etwas nicht klappt: Diagnose

Auf dem Desktop jedes Windows-PCs mit ApoAid TV (Server oder Schaufenster-PC) liegt **„ApoAid TV Diagnose“**.
Ein Doppelklick sammelt die Protokolle, Angaben zu Windows, Grafikkarte und Browser sowie ein Bildschirmfoto in eine
Zip-Datei auf dem Desktop (`ApoAidTV-Diagnose-JJJJMMTT-HHMM.zip`). Passwörter sind darin unkenntlich gemacht.
Fehler der Abspielseite erscheinen außerdem im Server unter **Übersicht → Protokoll**.

Die Protokolle liegen hier:
- Schaufenster-PC: `C:\ProgramData\ApoAidTV-Bildschirm\daten\` (`waechter.log`, `bildschirm.log`, `edge.log`)
- Server: `C:\ProgramData\ApoAidTV\` (`server.log`, `protokoll.jsonl`, `aktualisierung.log`)
- Raspberry Pi: `journalctl -u apoaidtv-agent -u apoaidtv-kiosk`

## Touchscreen

Hat der Bildschirm einen Touchscreen, kann man durch die Layouts der laufenden Kampagne wischen:
**nach links** zum nächsten, **nach rechts** zum vorigen. Unten zeigen kurz Punkte, an welcher Stelle man ist.
Danach läuft die Kampagne mit der normalen Anzeigedauer weiter. **Nach oben wischen** oder **doppelt tippen** öffnet
eine Übersicht mit allen Layouts der laufenden Kampagne (das gerade gezeigte ist rot umrandet). Antippen zeigt das
Layout, ✕ oder nach unten wischen schließt die Übersicht. Bei vielen Layouts blättert man darin mit dem Finger nach
oben und unten. Solange sie offen ist, wechselt nichts. Nach 45 Sekunden ohne Berührung schließt sie sich von selbst (in den Einstellungen unter „Touchscreen“ änderbar).
Bei hochkant gedrehten Fernsehern gilt die Richtung so, wie man auf das Bild schaut. Das klappt am Raspberry Pi und
am Schaufenster-PC.

Jede Berührung zeigt kurz einen hellen Kreis: So sieht man sofort, ob der Finger überhaupt ankommt. Am besten in der
Bildschirmmitte wischen, denn Wischen vom Rand nutzt Windows selbst. Jede Geste steht mit ihrem Ergebnis im Protokoll
des Bildschirms (`bildschirm.log`, auch in der Diagnose-Datei).

Bleibt etwas länger als 2 Sekunden fast unbewegt auf dem Glas liegen (z. B. ein Tropfen), zählt die nächste
echte Berührung trotzdem. Das steht als „Hängender Kontakt übergangen“ im Protokoll. Reagiert der Bildschirm
dennoch nicht, hilft es, die Glasfläche trocken abzuwischen.

### Layouts auf Abruf

Manche Layouts sollen nicht in der Kampagne laufen, sondern nur bei Bedarf, zum Beispiel ein freundlicher Hinweis,
wenn jemand in der Apotheke isst. Solche Layouts wählt man unter Einstellungen → „Layouts auf Abruf“ aus und legt
für jedes die Anzeigedauer fest. Am Touchscreen liegen sie dann unten in der Übersicht in einem Ordner „Auf Abruf“
(wie ein Ordner auf dem iPhone, mit kleinen Vorschauen). Antippen öffnet den Ordner, ein Layout darin antippen
zeigt es. Danach kommt das Layout, das vorher lief, und die Kampagne geht normal weiter.

Eine fertige Vorlage im Hochformat 1080 × 1920 liegt in [`vorlagen/hinweis-keine-speisen.png`](vorlagen/hinweis-keine-speisen.png)
(Quelle: [`.svg`](vorlagen/hinweis-keine-speisen.svg)). Hochladen, ein Layout mit dem Bild als Hintergrund anlegen
und es unter „Layouts auf Abruf“ eintragen.

## Die Reiter

| Reiter | Inhalt |
|--------|--------|
| **Übersicht** | Bildschirme mit Status, **Reihenfolge per Ziehen am Griff ⠿** (Maus, Finger oder Pfeiltasten), **Speicher-Füllstand**, **Warnung bei zu hoher Auflösung für den jeweiligen Pi**, Verbindungsdauer, aktueller Kampagne, Temperatur, **Auflösung und Ausrichtung je Bildschirm**, Ton (Standard aus), Bildschirmfoto (öffnet sich nach wenigen Sekunden groß), „Name zeigen“, Neustart; Gruppen; **Monatskalender** (Farbe je Bildschirm, Zahl = Priorität, verdrängte Kampagnen blass und gestreift); Protokoll |
| **Upload** | Drag-&-Drop-Feld für Bilder, Videos und **PDFs** (jede Seite wird ein Bild), Fortschritt beim Hochladen und Umwandeln, Mediathek; **Bilder und Videos um 90° drehen** (wird neu umgewandelt, Rahmen in den Layouts drehen mit); **mehrere oder alle Dateien markieren und auf einmal löschen** (auch mit Umschalt + Klick; benutzte Dateien lassen sich dabei ausnehmen) |
| **Layout** | Format quer/hoch (das erste Bild, Video oder die erste PDF-Seite auf einem leeren Layout stellt es passend ein); Bilder, Videos und PDF-Seiten aus der Mediathek auf die Fläche ziehen, verschieben, an den Ecken vergrößern (Seitenverhältnis bleibt, Umschalt = frei); **Ausschnitt wählen** (nur einen Teil eines Bildes/einer PDF-Seite zeigen); Füllen/Einpassen/Strecken mit Erklärung; Texte; Hintergrundfarbe oder **Hintergrundbild**; **Fotokollage**: Haken setzen, Sekunden je Foto, Übergang (20 Arten, z. B. Überblenden, Schieben, Wischen, Kreis, Zoom, langsamer Zoom, oder zufällig) und Reihenfolge (wie im Streifen oder jeden Tag neu gemischt). Fotos, PDF-Seiten und Videos lassen sich mischen, Videos laufen in voller Länge, Texte bleiben stehen; **Mehrfachauswahl**: Fenster mit allen Medien, die Reihenfolge der Klicks wird die Reihenfolge der Kollage, Umschalt + Klick markiert einen ganzen Bereich, „Alle Bilder übernehmen“ fügt alle Bilder der Mediathek auf einmal hinzu; ein Layout fasst bis zu 500 Teile, größere Kollagen verteilt „Automatisch auf Layouts verteilen“ auf mehrere; Vorschau |
| **Kampagne** | Layouts aus dem **Vorrat mit Miniaturen** (sortiert nach Name oder Erstellungsdatum; Doppelklick oder markieren + „Hinzufügen“), Reihenfolge per Ziehen, Dauer oder „bis Videoende“, Beginn/Ende oder **ohne Ablaufdatum**, Wochentage/Uhrzeiten, Bildschirme und Gruppen; **Priorität 1–5** (laufen mehrere Kampagnen, zeigt der Bildschirm nur die wichtigste) und **endlos wiederholen** (sonst ein Durchlauf, danach die nächste Priorität); **„Jetzt an Bildschirme senden“** (sonst zur vollen Stunde). Gelöschte Kampagnen verschwinden sofort von den Bildschirmen. |
| **Einstellungen** | **Backup** (siehe unten), Standard-Auflösung und -Ausrichtung (je Bildschirm in der Übersicht änderbar), **Standardbild für Quer- und Hochformat** (Auswahl mit Miniaturen), wenn keine Kampagne läuft (sonst Logo mit Uhrzeit), Full-HD-Fassung, Standarddauer, **Touchscreen** (Übersicht schließt nach x Sekunden, Standard 45), **Layouts auf Abruf** (nur über den Ordner in der Übersicht, je mit eigener Dauer), **Uhrzeit einblenden** (sekundengenau unten rechts, Standard 19:57–20:10 Uhr, abschaltbar), stündliches Senden, Passwort |

Oben rechts im Kopf: **„Bildschirme jetzt aktualisieren“** schickt alle Änderungen sofort an die Bildschirme, **„? Tour“** startet die geführte Tour.

## Backup

Unter **Einstellungen → Backup**. Ein Backup ist eine Zip-Datei mit allem: Medien (Originale und umgewandelte
Fassungen), Layouts, Kampagnen, Bildschirme, Einstellungen und Passwort.

* **Von Hand** („Backup jetzt erstellen“) oder **automatisch jeden Tag** zu einer Uhrzeit. War der PC aus, wird das
  Backup beim nächsten Start nachgeholt. Vom automatischen Backup werden die letzten *n* aufgehoben, von Hand
  erstellte nie entfernt.
* **Ziel:** ein Ordner. Leer lassen heißt Desktop; der Windows-Dienst läuft als SYSTEM, deshalb landet es auf dem
  „Öffentlichen Desktop“, den jeder Benutzer sieht. Auch eine **Netzwerkfreigabe** (`\\NAS\Backup`, mit Benutzer und
  Passwort) oder eine USB-Festplatte geht. Oder ein Cloud-Speicher über **WebDAV** (Nextcloud, ownCloud,
  MagentaCLOUD, HiDrive, pCloud, GMX/WEB.DE …). **Dropbox, Google Drive, OneDrive:** deren Desktop-Programm
  installieren und den synchronisierten Ordner als Ziel angeben. Eine direkte Anbindung bräuchte eine eigene
  App-Registrierung bei Dropbox/Google und wäre für Apotheken unnötig kompliziert.
* **„Backup auf diesen Computer herunterladen“** speichert es im Download-Ordner des Computers, an dem man sitzt.
* **Wiederherstellen:** Pfad der Backup-Datei angeben, ein Backup am Ziel auswählen, eine Datei vom eigenen
  Computer hochladen oder ein Backup direkt aus einem **WebDAV-Konto** holen (Adresse, Benutzer, Passwort eingeben;
  das geht auch auf einem neuen PC, auf dem noch kein Backup-Ziel eingestellt ist). Der bisherige Stand wird **nicht gelöscht**, sondern im Datenordner unter
  `vor-wiederherstellung-<Zeit>` beiseitegelegt. Ein Backup lässt sich so auch auf einen neuen PC umziehen;
  die Bildschirme finden ihn von selbst wieder.
* Liegt das letzte Backup **mehr als 5 Tage** zurück oder ist das letzte fehlgeschlagen, erscheint oben ein roter
  Hinweis mit „Jetzt Backup erstellen“.

## Technik

- Server: Python 3 (nur Standardbibliothek) + ffmpeg. Eigener kleiner mDNS-Responder für `tv.local` und UDP-Rundruf auf Port 47820 als zweiter Weg.
- Videos: H.264 High, yuv420p, höchstens 30 Bilder/s, AAC, `faststart`, je eine 720p- und 1080p-Fassung (Erfahrungen aus dem OTR-Automaten: `ffprobe -of json=sv=ignore`, `+genpts`, Fortschritt über `-progress`).
- **Kollagen** rechnet der Server mit ffmpeg zu einem nahtlos endlosen Video (Full HD + 720p), Stück für Stück, damit
  der Speicherbedarf klein bleibt (gemessen gut 700 MB). Grund: Übergänge im Browser ruckeln auf dem Pi 3 (Zoom 10–20
  Bilder/s), ein fertiges Video läuft dort ohne verworfene Bilder. Bis das Video fertig ist, macht der Browser die
  Übergänge selbst.
- Pi 3: Der Installer erhöht den Grafikspeicher (CMA) auf 384 MB. Mit 256 MB belegt Chromium in Full HD schon rund
  190 MB und stürzt bei Bildwechseln ab.
- Layouts werden im Editor und auf dem Fernseher mit **derselben** Datei gezeichnet (`gemeinsam/darstellung.js`), in Originalauflösung aufgebaut und skaliert. Was man im Editor sieht, zeigt der Fernseher.
- Pi: Chromium im Kiosk-Modus (cage), WLAN-Wächter und Captive Portal vom Notdienst-Navigator übernommen.

## Lizenz

ApoAid TV ist freie Software: Sie dürfen das Programm nach den Bedingungen der
**GNU General Public License, Version 3** ([LICENSE](LICENSE)) nutzen, weitergeben und verändern.
Veränderte Fassungen müssen wieder unter der GPLv3 und mit Quelltext weitergegeben werden.
Das Programm wird ohne jede Gewährleistung bereitgestellt.

Ausgenommen ist das ApoAid-Logo: © saarcastic, alle Rechte vorbehalten, siehe
[doku/logo/RECHTE.md](doku/logo/RECHTE.md).
