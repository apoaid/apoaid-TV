"""Fingerabdruck und Paket des Bildschirm-Programms (client/, gemeinsam/, VERSION).

Wird auf beiden Seiten benutzt: der Server bietet sein Pi-Programm als Paket an und nennt
bei jeder Meldung den Fingerabdruck; der Pi vergleicht ihn mit dem eigenen und holt sich bei
Abweichung das Paket (siehe agent.py und system/update.sh).
"""
import hashlib
import io
import os
import tarfile

TEILE = ("client", "gemeinsam", "VERSION")


def dateien(basis):
    """Sortierte Liste (relativer Pfad mit /, voller Pfad)."""
    aus = []
    for teil in TEILE:
        p = os.path.join(basis, teil)
        if os.path.isfile(p):
            aus.append((teil, p))
            continue
        for wurzel, ordner, namen in os.walk(p):
            ordner[:] = [o for o in ordner if o != "__pycache__" and not o.startswith(".")]
            for n in namen:
                if n.startswith(".") or n.endswith((".pyc", ".teil")):
                    continue
                voll = os.path.join(wurzel, n)
                aus.append((os.path.relpath(voll, basis).replace(os.sep, "/"), voll))
    return sorted(aus)


def fingerabdruck(basis):
    h = hashlib.sha256()
    for rel, voll in dateien(basis):
        with open(voll, "rb") as f:
            h.update(rel.encode() + b"\0" + hashlib.sha256(f.read()).digest())
    return h.hexdigest()[:16]


def paket(basis):
    """tar.gz aller Programmdateien (Rechte fest: Skripte ausführbar, sonst 644)."""
    puffer = io.BytesIO()
    with tarfile.open(fileobj=puffer, mode="w:gz") as t:
        for rel, voll in dateien(basis):
            info = tarfile.TarInfo(rel)
            info.size = os.path.getsize(voll)
            info.mtime = int(os.path.getmtime(voll))
            info.mode = 0o755 if rel.endswith(".sh") else 0o644
            with open(voll, "rb") as f:
                t.addfile(info, f)
    return puffer.getvalue()


def auspacken(daten, ziel):
    """Paket nach ziel entpacken – nur normale Dateien unterhalb von client/, gemeinsam/ oder VERSION."""
    with tarfile.open(fileobj=io.BytesIO(daten), mode="r:gz") as t:
        for m in t.getmembers():
            teile = m.name.split("/")
            if not m.isfile() or ".." in teile or m.name.startswith("/") or teile[0] not in TEILE:
                raise ValueError(f"unerlaubter Eintrag im Paket: {m.name}")
            pfad = os.path.join(ziel, *teile)
            os.makedirs(os.path.dirname(pfad), exist_ok=True)
            with t.extractfile(m) as quelle, open(pfad, "wb") as f:
                f.write(quelle.read())
            os.chmod(pfad, 0o755 if m.name.endswith(".sh") else 0o644)
