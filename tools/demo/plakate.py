"""Beispiel-Plakate für Demo und README-Screenshots (frei erfunden, keine echten Marken).
Erzeugt tools/demo/aus/plakate/*.html; die PNGs macht demo.sh mit Firefox."""
import os
AUS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "aus", "plakate")
os.makedirs(AUS, exist_ok=True)
P = [
 ("Grippeimpfung", 1920, 1080, "#0b4f8a", "#2f8fd6", "Grippeschutz-Impfung", "Jetzt bei uns in der Apotheke – ohne Termin", "Herbst &amp; Winter", "💉"),
 ("Sonnenschutz", 1920, 1080, "#f39c12", "#f7d046", "Sonnenschutz", "für die ganze Familie – wir beraten Sie gern", "Sommer-Tipp", "☀"),
 ("Vitamin D", 1920, 1080, "#0e7c6b", "#3cc5a6", "Vitamin D im Winter", "Fragen Sie uns nach dem richtigen Präparat", "Gesund durch die dunkle Zeit", "✺"),
 ("Blutdruck messen", 1920, 1080, "#b0122b", "#e2463f", "Blutdruck messen", "kostenlos &amp; ohne Anmeldung – jeden Tag", "Service", "♥"),
 ("Reiseapotheke", 1920, 1080, "#2e6b2f", "#7cbf4a", "Ihre Reiseapotheke", "Gut vorbereitet in den Urlaub", "Urlaubszeit", "✈"),
 ("Wir sind da", 1080, 1920, "#4a2a7a", "#9b59b6", "Wir sind für Sie da", "Mo–Fr 8:00–18:30<br>Sa 8:30–13:00", "Ihre Apotheke", "✚"),
]
for n, w, h, a, b, t, s, k, sym in P:
    hoch = h > w
    open(os.path.join(AUS, n + ".html"), "w").write(f"""<!doctype html><meta charset=utf-8><style>
html,body{{margin:0;width:{w}px;height:{h}px;overflow:hidden;font-family:'Liberation Sans',Arimo,sans-serif;color:#fff}}
body{{background:linear-gradient(135deg,{a},{b});position:relative}}
.k{{position:absolute;border-radius:50%;background:rgba(255,255,255,.10)}}
.t{{position:absolute;left:{90 if hoch else 130}px;top:{620 if hoch else 400}px;right:90px}}
.tag{{display:inline-block;background:rgba(255,255,255,.2);padding:14px 30px;border-radius:40px;font-size:42px;letter-spacing:2px;text-transform:uppercase}}
h1{{font-size:{130 if hoch else 150}px;margin:40px 0 26px;line-height:1.02;text-shadow:0 4px 18px rgba(0,0,0,.18)}}
p{{font-size:58px;margin:0;opacity:.95;line-height:1.25}}
.sym{{position:absolute;{'left:410px;top:180px' if hoch else 'right:180px;top:150px'};font-size:{300 if hoch else 230}px;opacity:.9}}
.fuss{{position:absolute;bottom:60px;left:{90 if hoch else 130}px;font-size:36px;opacity:.85}}
</style>
<div class=k style="width:900px;height:900px;{'left:-200px;top:-260px' if hoch else 'right:-180px;top:-240px'}"></div>
<div class=k style="width:520px;height:520px;{'right:-160px;top:900px' if hoch else 'right:380px;bottom:-280px'}"></div>
<div class=k style="width:260px;height:260px;{'left:120px;bottom:240px' if hoch else 'left:-80px;bottom:120px'}"></div>
<div class=sym>{sym}</div>
<div class=t><span class=tag>{k}</span><h1>{t}</h1><p>{s}</p></div>
<div class=fuss>✚ Ihre Apotheke vor Ort</div>""")
    print(f"{n}\t{w}\t{h}")
