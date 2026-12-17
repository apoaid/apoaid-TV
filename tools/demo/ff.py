"""Mini-Marionette-Client für Firefox (headless), ohne Selenium. Nur für Demo-Screenshots/Tests."""
import json, socket, subprocess, time, base64, os, tempfile, shutil
class FF:
    def __init__(self, breite=1400, hoehe=900, port=2829, prefs=None):
        self.profil = tempfile.mkdtemp(prefix="ffprof", dir=os.path.join(os.path.dirname(os.path.abspath(__file__)), "aus"))
        open(os.path.join(self.profil, "user.js"), "w").write(f'user_pref("marionette.port", {port});\n' +
                                                               "".join(f'user_pref("{k}", {json.dumps(v)});\n' for k, v in (prefs or {}).items()))
        self.p = subprocess.Popen(["firefox-esr", "--headless", "--marionette", "--no-remote", "-profile", self.profil,
                                   f"--width={breite}", f"--height={hoehe}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(240):
            try:
                self.s = socket.create_connection(("127.0.0.1", port)); break
            except OSError: time.sleep(0.5)
        self.buf = b""; self._lesen(); self.n = 0
        self.cmd("WebDriver:NewSession", {"capabilities": {}})
        self.cmd("WebDriver:SetWindowRect", {"width": breite, "height": hoehe})
    def _lesen(self):
        while b":" not in self.buf: self.buf += self.s.recv(65536)
        l, rest = self.buf.split(b":", 1); l = int(l)
        while len(rest) < l: rest += self.s.recv(1 << 20)
        self.buf = rest[l:]; return json.loads(rest[:l])
    def cmd(self, name, params=None):
        self.n += 1
        m = json.dumps([0, self.n, name, params or {}]).encode()
        self.s.sendall(str(len(m)).encode() + b":" + m)
        while True:
            r = self._lesen()
            if r[0] == 1 and r[1] == self.n:
                if r[2]: raise RuntimeError(r[2])
                return r[3]
    def geh(self, url): self.cmd("WebDriver:Navigate", {"url": url})
    def js(self, code, *args): return self.cmd("WebDriver:ExecuteScript", {"script": code, "args": list(args)}).get("value")
    def foto(self, pfad):
        v = self.cmd("WebDriver:TakeScreenshot", {"full": False})["value"]
        open(pfad, "wb").write(base64.b64decode(v))
    def zu(self):
        try: self.cmd("Marionette:Quit")
        except Exception: pass
        try: self.p.wait(10)
        except Exception: self.p.kill()
        shutil.rmtree(self.profil, ignore_errors=True)
