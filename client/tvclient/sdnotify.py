"""Minimaler systemd-Notify-Client (ohne Zusatzpakete) für Type=notify + WatchdogSec."""
import os
import socket


def notify(msg: str) -> None:
    addr = os.environ.get("NOTIFY_SOCKET")
    if not addr:
        return
    if addr.startswith("@"):
        addr = "\0" + addr[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.connect(addr)
            s.sendall(msg.encode())
    except OSError:
        pass


def ready():
    notify("READY=1")


def watchdog():
    notify("WATCHDOG=1")
