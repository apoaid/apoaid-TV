"""README-Screenshots aus dem Demo-Server: python3 tools/demo/shots.py  → tools/demo/aus/bilder/*.png"""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import demo
from ff import FF
B = os.path.join(demo.AUS, "bilder"); os.makedirs(B, exist_ok=True)
nur = set(sys.argv[1:])
p, stopp = demo.starten()
A = demo.api("/api/alles")
lay = {l["name"]: l["id"] for l in A["layouts"].values()}
kp = {k["name"]: k["id"] for k in A["kampagnen"].values()}
f = FF(1400, 900)
def shot(n):
    if not nur or n in nur:
        f.foto(os.path.join(B, n + ".png")); print("Bild", n, flush=True)
try:
    f.geh(demo.URL + "/"); time.sleep(1)
    f.js("document.querySelector('#anm-pw').value='demo123';document.querySelector('#anm-knopf').click()"); time.sleep(5)
    f.js("window.__f=[];window.addEventListener('error',e=>__f.push(e.message));window.confirm=()=>true;window.alert=()=>{}")
    shot("tour-frage")
    f.js("document.querySelector('#tour-nein').click()"); time.sleep(0.5)
    f.js("scrollTo(0,0)"); time.sleep(0.5); shot("uebersicht")
    f.js("document.querySelector('#kalender').closest('section').scrollIntoView()"); f.js("scrollBy(0,-110)"); time.sleep(0.5); shot("kalender")
    f.js("waehle('upload')"); time.sleep(1.5); f.js("scrollTo(0,0)"); shot("upload")
    f.js("waehle('layout')"); time.sleep(1); f.js(f"ladeLayout('{lay['Grippeimpfung']}')"); time.sleep(2); f.js("scrollTo(0,0)"); shot("layout")
    f.js(f"ladeLayout('{lay['Sommer: Sonne + Reise']}')"); time.sleep(1.5)
    f.js("const c=document.querySelector('#lay-kollage');c.checked=true;c.dispatchEvent(new Event('change',{bubbles:true}))"); time.sleep(2)
    f.js("scrollTo(0,120)"); time.sleep(0.4); shot("kollage")
    f.js("waehle('kampagne')"); time.sleep(1.5); f.js(f"document.querySelector('#kp-liste [data-k=\"{kp['Grippeimpfung Herbst']}\"]').click()"); time.sleep(1.5)
    f.js("scrollTo(0,0)"); shot("kampagne")
    f.js("document.querySelector('#kp-minis').scrollIntoView({block:'center'})"); time.sleep(0.6); shot("kampagne-vorrat")
    # Tour: Kalender mit Prioritäts-Animation, Layout mit Zieh-Animation
    for n, i, warte in (("tour-kalender", 4, 3.2), ("tour-ziehen", 10, 3.0), ("tour-kollage", 12, 1.0)):
        f.js(f"apoaidTour.start()"); time.sleep(0.3)
        for _ in range(i): f.js("document.querySelector('#tour-karte .t-weiter').click()"); time.sleep(0.25)
        time.sleep(warte); shot(n)
        f.js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))"); time.sleep(0.4)
    print("JS-Fehler:", f.js("return window.__f"))
finally:
    f.zu(); stopp.set(); p.terminate()
