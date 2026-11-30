"""Pfade und Einstellungen des Bildschirms (Raspberry Pi)."""
import hashlib
import json
import os
import secrets
import tempfile

BASE = os.environ.get("APOAIDTV_BASE", "/opt/apoaidtv")
STATE = os.environ.get("APOAIDTV_STATE", "/var/lib/apoaidtv")
RUN = os.environ.get("APOAIDTV_RUN", "/run/apoaidtv")

CONFIG = os.path.join(STATE, "config.json")
CACHE = os.path.join(STATE, "cache")             # Medien vom Server
PLAN = os.path.join(STATE, "plan.json")          # zuletzt vollständig geladener Plan
NET_STATUS = os.path.join(RUN, "net.json")       # schreibt netman
NET_REQUEST = os.path.join(RUN, "wifi_request.json")
NEUSTART = os.path.join(RUN, "neustart")         # Wunsch an apoaidtv-neustart.path (root)

DEFAULT = {
    "configured": False,
    "name": "",               # Name des Bildschirms (sonst vom Server vergeben)
    "server": "",             # feste Serveradresse, z. B. 192.168.1.20:80 (leer = automatisch suchen)
    "server_gefunden": "",    # zuletzt gefundene Adresse (schneller Neustart)
    "token": "",              # Schlüssel vom Server
    "password_hash": "",      # Gerätepasswort (zugleich WLAN-Passwort des Einrichtungs-WLANs)
    "password_salt": "",
    "ap_password": "",
}


def atomic_write(path, text, mode=0o644):
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def load():
    cfg = dict(DEFAULT)
    cfg.update(read_json(CONFIG, {}) or {})
    return cfg


def save(cfg):
    atomic_write(CONFIG, json.dumps(cfg, ensure_ascii=False, indent=2), mode=0o640)


def hash_pw(pw, salt):
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 100_000).hex()


def set_password(cfg, pw):
    cfg["password_salt"] = secrets.token_hex(16)
    cfg["password_hash"] = hash_pw(pw, cfg["password_salt"])
    cfg["ap_password"] = pw


def check_password(cfg, pw):
    if not cfg.get("password_hash"):
        return True
    return secrets.compare_digest(hash_pw(pw or "", cfg["password_salt"]), cfg["password_hash"])


def initial_ap_password():
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    return "".join(secrets.choice(alphabet) for _ in range(10))


def geraete_id():
    """Feste Kennung aus /etc/machine-id bzw. unter Windows der MachineGuid (bleibt bei
    Neuinstallation des Programms gleich)."""
    roh, praefix = None, "pi-"
    if os.name == "nt":
        praefix = "pc-"
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography",
                                0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
                roh = winreg.QueryValueEx(k, "MachineGuid")[0]
        except OSError:
            roh = None
    else:
        try:
            with open("/etc/machine-id") as f:
                roh = f.read().strip()
        except OSError:
            roh = None
    if not roh:      # notfalls einmal würfeln und merken
        merk = os.path.join(STATE, "geraete-id")
        try:
            with open(merk) as f:
                roh = f.read().strip()
        except OSError:
            roh = secrets.token_hex(16)
            atomic_write(merk, roh)
    return praefix + hashlib.sha256(("apoaidtv:" + roh).encode()).hexdigest()[:14]
