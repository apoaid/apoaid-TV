"""Damit die Bildschirme den Server ohne Eingabe finden.

1. mDNS: beantwortet Anfragen nach "tv.local" (bzw. <hostname>.local aus den Einstellungen)
   mit der eigenen Adresse. So ist die Oberfläche im Browser unter http://tv.local erreichbar,
   ohne dass der PC umbenannt werden muss. Eigene kleine Umsetzung (nur Standardbibliothek),
   damit unter Windows nichts nachinstalliert werden muss.
2. Rundruf: Klienten schicken "APOAIDTV-SUCHE" per UDP-Broadcast an Port 47820, der Server
   antwortet mit Port und Namen. Das klappt auch dort, wo mDNS gesperrt ist.
"""
import json
import socket
import struct
import threading
import time

MDNS_GRUPPE = "224.0.0.251"
MDNS_PORT = 5353
SUCH_PORT = 47820
SUCH_TEXT = b"APOAIDTV-SUCHE"


def eigene_adressen():
    adressen = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            adressen.add(info[4][0])
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 9))      # baut keine Verbindung auf, wählt nur die Schnittstelle
        adressen.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return sorted(a for a in adressen if not a.startswith("127.") and not a.startswith("169.254."))


def adresse_fuer(ziel):
    """Die eigene Adresse, über die ein bestimmtes Gerät erreicht wird."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect((ziel, 9))
        a = s.getsockname()[0]
        s.close()
        return a
    except OSError:
        adr = eigene_adressen()
        return adr[0] if adr else "127.0.0.1"


# ---------------------------------------------------------------- mDNS
def _name_lesen(daten, pos):
    teile, sprung, ende = [], False, None
    for _ in range(64):
        laenge = daten[pos]
        if laenge == 0:
            pos += 1
            break
        if laenge & 0xC0 == 0xC0:
            if not sprung:
                ende = pos + 2
            pos = ((laenge & 0x3F) << 8) | daten[pos + 1]
            sprung = True
            continue
        teile.append(daten[pos + 1:pos + 1 + laenge].decode("utf-8", "replace"))
        pos += 1 + laenge
    return ".".join(teile).lower(), (ende if sprung else pos)


def _name_schreiben(name):
    out = b""
    for teil in name.split("."):
        t = teil.encode()
        out += bytes([len(t)]) + t
    return out + b"\0"


def _antwort(kennung, name, adresse, unicast):
    # Kopf: ID (0 bei Multicast), Flags = Antwort + autoritativ, 0 Fragen, 1 Antwort
    kopf = struct.pack("!HHHHHH", kennung if unicast else 0, 0x8400, 0, 1, 0, 0)
    klasse = 0x0001 if unicast else 0x8001   # Bit 15 = "cache flush" (wir sind der einzige Besitzer)
    satz = _name_schreiben(name) + struct.pack("!HHIH", 1, klasse, 120, 4) + socket.inet_aton(adresse)
    return kopf + satz


class MDNS(threading.Thread):
    def __init__(self, hostname_fn, protokoll):
        super().__init__(daemon=True, name="mdns")
        self.hostname_fn = hostname_fn
        self.log = protokoll
        self.sock = None

    def _oeffnen(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            except OSError:
                pass
        s.bind(("", MDNS_PORT))
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
        self.gruppen = set()
        self._beitreten(s)
        return s

    def _beitreten(self, s):
        for a in eigene_adressen() or ["0.0.0.0"]:
            if a in self.gruppen:
                continue
            try:
                s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                             socket.inet_aton(MDNS_GRUPPE) + socket.inet_aton(a))
                self.gruppen.add(a)
            except OSError:
                pass

    def name(self):
        return (self.hostname_fn() or "tv").lower().strip(".") + ".local"

    def ankuendigen(self):
        if not self.sock:
            return
        for a in eigene_adressen():
            try:
                self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(a))
                self.sock.sendto(_antwort(0, self.name(), a, False), (MDNS_GRUPPE, MDNS_PORT))
            except OSError:
                pass

    def run(self):
        while True:
            try:
                self.sock = self._oeffnen()
                break
            except OSError as e:
                self.log(f"mDNS (tv.local) nicht verfügbar: {e} – Bildschirme finden den Server trotzdem per Rundruf", "warnung")
                time.sleep(300)
        self.log(f"Im Netz erreichbar als http://{self.name()} ({', '.join(eigene_adressen())})")
        for _ in range(3):
            self.ankuendigen()
            time.sleep(1)
        letzte_pflege = time.time()
        self.sock.settimeout(30)
        while True:
            if time.time() - letzte_pflege > 60:     # neue Netzwerkkarte / neue Adresse?
                self._beitreten(self.sock)
                letzte_pflege = time.time()
            try:
                daten, (absender, port) = self.sock.recvfrom(9000)
            except socket.timeout:
                continue
            except OSError:
                time.sleep(1)
                continue
            try:
                self._anfrage(daten, absender, port)
            except (IndexError, struct.error, UnicodeError):
                continue

    def _anfrage(self, daten, absender, port):
        kennung, flags, fragen = struct.unpack("!HHH", daten[:6])
        if flags & 0x8000 or fragen == 0:
            return            # ist selbst eine Antwort
        pos, gesucht = 12, self.name()
        for _ in range(fragen):
            name, pos = _name_lesen(daten, pos)
            typ, klasse = struct.unpack("!HH", daten[pos:pos + 4])
            pos += 4
            if name != gesucht or typ not in (1, 255):
                continue
            adresse = adresse_fuer(absender)
            unicast = port != MDNS_PORT or bool(klasse & 0x8000)
            antwort = _antwort(kennung, gesucht, adresse, port != MDNS_PORT)
            if unicast:
                self.sock.sendto(antwort, (absender, port))
            if port == MDNS_PORT:
                try:
                    self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(adresse))
                except OSError:
                    pass
                self.sock.sendto(_antwort(0, gesucht, adresse, False), (MDNS_GRUPPE, MDNS_PORT))


# ---------------------------------------------------------------- Rundruf
class Rundruf(threading.Thread):
    def __init__(self, port_fn, titel_fn, protokoll):
        super().__init__(daemon=True, name="rundruf")
        self.port_fn, self.titel_fn, self.log = port_fn, titel_fn, protokoll

    def run(self):
        while True:
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                s.bind(("", SUCH_PORT))
                break
            except OSError as e:
                self.log(f"Rundruf-Port {SUCH_PORT} belegt: {e}", "warnung")
                time.sleep(120)
        while True:
            try:
                daten, absender = s.recvfrom(2048)
            except OSError:
                time.sleep(1)
                continue
            if not daten.startswith(SUCH_TEXT):
                continue
            antwort = {"apoaidtv": 1, "port": self.port_fn(), "titel": self.titel_fn(),
                       "adresse": adresse_fuer(absender[0]), "rechner": socket.gethostname()}
            try:
                s.sendto(json.dumps(antwort).encode(), absender)
            except OSError:
                pass
