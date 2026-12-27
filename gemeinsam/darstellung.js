/* ApoAid TV – Darstellung eines Layouts.
   Wird vom Layout-Editor (Server) UND vom Abspieler auf dem Raspberry Pi benutzt, damit der
   Fernseher genau das zeigt, was man im Editor sieht.
   Ein Layout wird immer in Originalgröße des Fernsehers (z. B. 1920×1080) aufgebaut und dann
   per CSS-transform auf die verfügbare Fläche verkleinert/vergrößert.
   Positionen (x, y, b, h) sind Prozent der Leinwand, die Schriftgröße ist Prozent der Höhe. */
(function (global) {
  "use strict";

  const SCHRIFTEN = {
    standard: 'system-ui, "Segoe UI", Roboto, "Liberation Sans", "DejaVu Sans", sans-serif',
    serif: 'Georgia, "Liberation Serif", "DejaVu Serif", serif',
    schmal: '"Arial Narrow", "Liberation Sans Narrow", "DejaVu Sans Condensed", sans-serif',
    mono: '"Courier New", "Liberation Mono", "DejaVu Sans Mono", monospace',
  };

  function element(el, W, H, medienUrl, opt) {
    const d = document.createElement("div");
    d.className = "tv-el tv-" + el.typ;
    d.dataset.id = el.id || "";
    const s = d.style;
    s.position = "absolute";
    s.left = el.x + "%"; s.top = el.y + "%"; s.width = el.b + "%"; s.height = el.h + "%";
    s.overflow = "hidden";
    s.boxSizing = "border-box";
    if (el.rund) s.borderRadius = (el.rund / 100 * Math.min(W, H)) + "px";
    if (el.deckkraft != null && el.deckkraft < 100) s.opacity = el.deckkraft / 100;
    if (el.hg) s.background = el.hg;
    if (el.typ === "text") {
      s.display = "flex";
      s.flexDirection = "column";
      s.justifyContent = { oben: "flex-start", unten: "flex-end" }[el.senkrecht] || "center";
      s.padding = (H * 0.012) + "px " + (W * 0.012) + "px";
      const t = document.createElement("div");
      t.textContent = el.text || "";
      t.style.whiteSpace = "pre-wrap";
      t.style.wordBreak = "break-word";
      t.style.fontSize = ((el.schrift || 6) / 100 * H) + "px";
      t.style.lineHeight = "1.2";
      t.style.color = el.farbe || "#ffffff";
      t.style.fontWeight = el.fett ? "700" : "400";
      t.style.fontStyle = el.kursiv ? "italic" : "normal";
      t.style.textAlign = el.ausrichtung || "center";
      t.style.fontFamily = SCHRIFTEN[el.schriftart] || SCHRIFTEN.standard;
      d.appendChild(t);
      return d;
    }
    const url = el.medium ? medienUrl(schluessel(el)) : null;
    if (!url) {
      if (opt.editor) { s.background = "repeating-linear-gradient(45deg,#ddd 0 12px,#eee 12px 24px)"; }
      return d;
    }
    const passung = { fuellen: "cover", einpassen: "contain", strecken: "fill" }[el.anpassung] || "cover";
    let m;
    if (el.typ === "video") {
      m = document.createElement("video");
      m.src = url;
      m.muted = !(opt.ton && el.ton);
      m.playsInline = true;
      m.preload = "auto";
      m.loop = !!opt.schleife;
      if (opt.editor) { m.autoplay = true; m.muted = true; m.loop = true; }   // im Editor stumm mitlaufen
    } else {
      m = document.createElement("img");
      m.src = url;
      m.decoding = "async";
      m.draggable = false;
    }
    m.style.display = "block";
    m.style.pointerEvents = "none";
    const a = el.ausschnitt;
    if (a && a.b > 0 && a.h > 0 && a.v > 0) {
      // Ausschnitt: nur der Teil a (Prozent des Originals, v = Seitenverhältnis des Teils in
      // Bildpunkten) wird gezeigt und wie ein eigenes Bild gefüllt/eingepasst/gestreckt.
      const bw = el.b / 100 * W, bh = el.h / 100 * H;
      let cw = bw, ch = bh;
      if (passung !== "fill") {
        const f = passung === "cover" ? Math.max(bw / a.v, bh) : Math.min(bw / a.v, bh);
        ch = f; cw = f * a.v;
      }
      const vw = cw / (a.b / 100), vh = ch / (a.h / 100);
      m.style.position = "absolute";
      m.style.width = vw + "px"; m.style.height = vh + "px"; m.style.maxWidth = "none";
      m.style.left = ((bw - cw) / 2 - a.x / 100 * vw) + "px";
      m.style.top = ((bh - ch) / 2 - a.y / 100 * vh) + "px";
      m.style.objectFit = "fill";
    } else {
      m.style.width = "100%"; m.style.height = "100%"; m.style.objectFit = passung;
    }
    d.appendChild(m);
    return d;
  }

  /* Schlüssel eines Mediums im Plan: PDF-Seiten als "id#seite" */
  function schluessel(el) {
    return el.typ === "pdf" ? el.medium + "#" + (el.seite || 1) : el.medium;
  }

  /* Leinwand für ein Layout: Layouts im anderen Format (quer auf hochkant hängendem Fernseher
     und umgekehrt) werden in ihrem eigenen Format gezeichnet und eingepasst (schwarze Ränder). */
  function leinwandFuer(layout, W, H) {
    const hoch = H > W;
    if (layout && layout.format && (layout.format === "hoch") !== hoch) return [H, W];
    return [W, H];
  }

  /* layout: {hintergrund, elemente:[...]}, W/H: Leinwand in Bildpunkten
     medienUrl(id) -> URL oder null; opt: {editor, ton, schleife}
     Liefert die Bühne (div W×H). Videos darin werden NICHT automatisch gestartet. */
  function bauen(layout, W, H, medienUrl, opt) {
    opt = opt || {};
    const buehne = document.createElement("div");
    buehne.className = "tv-buehne";
    const s = buehne.style;
    s.position = "absolute"; s.left = "0"; s.top = "0";
    s.width = W + "px"; s.height = H + "px";
    s.background = layout.hintergrund || "#000";
    s.overflow = "hidden";
    s.transformOrigin = "0 0";
    const hgUrl = layout.hintergrund_bild ? medienUrl(layout.hintergrund_bild) : null;
    if (hgUrl) {
      const i = document.createElement("img");
      i.className = "tv-hintergrund";
      i.src = hgUrl; i.draggable = false; i.decoding = "async";
      i.style.cssText = "position:absolute;left:0;top:0;width:100%;height:100%;display:block;pointer-events:none;object-fit:" +
        ({ fuellen: "cover", einpassen: "contain", strecken: "fill" }[layout.hintergrund_anpassung] || "cover");
      buehne.appendChild(i);
    }
    let nr = 0;
    // Vom Server vorgerechnetes Kollage-Video: ersetzt alle Fotos (Texte bleiben darüber).
    // Läuft auch auf dem Pi 3 flüssig; fehlt es noch, macht der Browser die Übergänge selbst.
    const kvUrl = layout.kollage && layout.kollage_video && !opt.editor ? medienUrl(layout.kollage_video) : null;
    (layout.elemente || []).forEach((el) => {
      // Vorschau: nur das gewählte Foto aufbauen, sonst lädt der Browser bei großen Kollagen Hunderte Bilder
      if (opt.editor && layout.kollage && istFoto(el) && nr !== (opt.foto || 0)) { nr++; return; }
      if (kvUrl && istFoto(el)) {
        if (nr++ === 0) {
          const v = document.createElement("video");
          v.className = "tv-el tv-video tv-kollage-video";
          v.src = kvUrl; v.loop = true; v.playsInline = true; v.preload = "auto";
          // Ton nur, wenn der Bildschirm Ton hat und ein Video der Kollage Ton haben soll
          v.muted = !(opt.ton && (layout.elemente || []).some((x) => x.typ === "video" && x.ton));
          v.style.cssText = "position:absolute;left:0;top:0;width:100%;height:100%;object-fit:fill;display:block;pointer-events:none";
          buehne.appendChild(v);
        }
        return;
      }
      const d = element(el, W, H, medienUrl, opt);
      if (layout.kollage && istFoto(el)) {
        // Fotokollage: die Fotos erscheinen nacheinander (im Editor nur das gewählte)
        d.classList.add("tv-foto");
        d.dataset.deck = d.style.opacity || "1";
        const zeigen = opt.editor ? nr === (opt.foto || 0) : nr === 0;
        // ausgeblendete Fotos ganz aus dem Spiel nehmen: sonst belegt jedes Foto Grafikspeicher,
        // und der ist beim Pi 3 schnell voll (Chromium stürzt dann ab und wird langsam)
        if (!zeigen) { d.style.display = "none"; d.style.opacity = "0"; }
        const v = d.querySelector("video");
        if (v && !opt.editor) { v.loop = false; v.preload = zeigen ? "auto" : "metadata"; }
        if (v && opt.editor && !zeigen) { v.autoplay = false; v.preload = "metadata"; }   // unsichtbar: nicht nebenher abspielen
        nr++;
      }
      buehne.appendChild(d);
    });
    return buehne;
  }

  /* ---------------- Fotokollage */
  // Teile einer Kollage: Fotos, PDF-Seiten und Videos (gemischt)
  const istFoto = (el) => el.typ === "bild" || el.typ === "pdf" || el.typ === "video";
  // Namen wie in server/tvserver/kollage.py (dort die ffmpeg-Entsprechung)
  const UEBERGAENGE = {
    zufall: "Zufällig (jedes Mal anders)",
    blenden: "Überblenden",
    schwarz: "Über Schwarz blenden",
    weiss: "Über Weiß blenden",
    schieben: "Schieben nach links",
    schieben_rechts: "Schieben nach rechts",
    schieben_unten: "Schieben nach oben",
    schieben_oben: "Schieben nach unten",
    wischen: "Wischen",
    wischen_unten: "Wischen von unten",
    weich: "Weich wischen",
    kreis: "Kreis öffnet sich",
    kreis_zu: "Kreis schließt sich",
    uhr: "Uhrzeiger",
    vorhang: "Vorhang auf",
    diagonal: "Diagonal",
    zoom: "Heranzoomen",
    aufloesen: "Auflösen",
    pixel: "Verpixeln",
    streifen: "Streifen",
    kenburns: "Langsamer Zoom und Überblenden",
    keiner: "Ohne Übergang (harter Schnitt)",
  };
  // Ersatz im Browser, solange das Video noch nicht fertig ist
  const IM_BROWSER = { schwarz: "blenden", weiss: "blenden", schieben_rechts: "schieben", schieben_oben: "schieben_unten",
    wischen_unten: "wischen", weich: "wischen", kreis: "blenden", kreis_zu: "blenden", uhr: "blenden", vorhang: "blenden",
    diagonal: "wischen", aufloesen: "blenden", pixel: "blenden", streifen: "blenden" };
  const ZUFALL = ["blenden", "schieben", "schieben_unten", "zoom", "wischen", "kenburns"];

  function kollageFotos(layout) { return (layout && layout.kollage) ? (layout.elemente || []).filter(istFoto) : []; }
  /* Wie lange dauert eine Runde durch alle Teile? (null = keine Kollage)
     dauerVon(medienId) -> Länge eines Videos in Sekunden (bzw. des fertigen Kollage-Videos) */
  function kollageDauer(layout, dauerVon) {
    const teile = kollageFotos(layout);
    if (!teile.length) return null;
    if (layout.kollage_video && dauerVon && dauerVon(layout.kollage_video)) return dauerVon(layout.kollage_video);
    const sek = kollageSek(layout);
    return teile.reduce((n, el) => n + (el.typ === "video" ? Math.max(sek, ((dauerVon && dauerVon(el.medium)) || sek) - 1) : sek), 0);
  }
  const kollageSek = (layout) => Math.max(2, Math.min(600, +layout.kollage_sek || 6));

  function animiere(el, frames, ms, easing) {
    try { return el.animate(frames, { duration: ms, easing: easing || "ease-in-out" }).finished.catch(() => {}); }
    catch (e) { return Promise.resolve(); }
  }

  function uebergang(alt, neu, art, ms, standzeit) {
    const deck = neu.dataset.deck;
    alt.after(neu);   // neues Foto liegt oben
    neu.style.opacity = deck;
    const fertig = () => { alt.style.opacity = "0"; alt.style.willChange = ""; alt.style.display = "none"; };
    let p;
    switch (art) {
      case "keiner": p = Promise.resolve(); break;
      case "schieben":
        animiere(alt, [{ transform: "translateX(0)" }, { transform: "translateX(-100%)" }], ms);
        p = animiere(neu, [{ transform: "translateX(100%)" }, { transform: "translateX(0)" }], ms); break;
      case "schieben_unten":
        animiere(alt, [{ transform: "translateY(0)" }, { transform: "translateY(-100%)" }], ms);
        p = animiere(neu, [{ transform: "translateY(100%)" }, { transform: "translateY(0)" }], ms); break;
      case "zoom":
        p = animiere(neu, [{ transform: "scale(1.35)", opacity: 0 }, { transform: "scale(1)", opacity: deck }], ms, "ease-out"); break;
      case "wischen": {
        // Rahmen fährt von links herein, der Inhalt läuft gegenläufig mit und steht dadurch still
        // (nur Verschiebungen: die rechnet auch der Pi 3 flüssig, clip-path nicht)
        const m = neu.firstElementChild;
        if (m) animiere(m, [{ transform: "translateX(100%)" }, { transform: "translateX(0)" }], ms);
        p = animiere(neu, [{ transform: "translateX(-100%)" }, { transform: "translateX(0)" }], ms); break;
      }
      case "drehen":
        neu.style.opacity = "0";
        p = animiere(alt, [{ transform: "perspective(2500px) rotateY(0)" }, { transform: "perspective(2500px) rotateY(90deg)" }], ms / 2, "ease-in")
          .then(() => { alt.style.opacity = "0"; neu.style.opacity = deck;
            return animiere(neu, [{ transform: "perspective(2500px) rotateY(-90deg)" }, { transform: "perspective(2500px) rotateY(0)" }], ms / 2, "ease-out"); });
        break;
      case "kenburns": {
        const m = neu.querySelector("img");
        if (m) animiere(m, [{ transform: "scale(1)" }, { transform: "scale(1.12)" }], standzeit + ms, "linear");
        p = animiere(neu, [{ opacity: 0 }, { opacity: deck }], ms * 1.5); break;
      }
      default:
        p = animiere(neu, [{ opacity: 0 }, { opacity: deck }], ms);
    }
    return p.then(fertig);
  }

  /* Startet den Fotowechsel auf einer gebauten Bühne. Hört von selbst auf, sobald die Bühne
     nicht mehr im Dokument hängt; liefert außerdem eine Stopp-Funktion. */
  function kollageStarten(buehne, layout) {
    const fotos = Array.from(buehne.querySelectorAll(".tv-foto"));
    if (!layout.kollage || !fotos.length) return () => {};
    const sek = kollageSek(layout), ms = Math.min(1200, sek * 300);
    let i = 0, uhr = null, aus = false, letzte = "";
    const art = () => {
      if (layout.uebergang && layout.uebergang !== "zufall") return IM_BROWSER[layout.uebergang] || layout.uebergang;
      const wahl = ZUFALL.filter((x) => x !== letzte);
      return (letzte = wahl[Math.floor(Math.random() * wahl.length)]);
    };
    if (layout.uebergang === "kenburns") {
      const m = fotos[0].querySelector("img");
      if (m) animiere(m, [{ transform: "scale(1)" }, { transform: "scale(1.12)" }], sek * 1000 + ms, "linear");
    }
    // Das nächste Foto vorher entschlüsseln lassen, sonst ruckelt der Übergang auf dem Pi
    // (ein großes Bild zu dekodieren dauert dort mehrere Hundert Millisekunden).
    const vorlauf = Math.min(1500, sek * 500);
    const dekodieren = (k) => {
      const d = fotos[k], m = d.querySelector("img");
      // fast unsichtbar statt unsichtbar: dann zeichnet der Browser das Foto schon vorab auf
      // eine eigene Ebene, und der Übergang muss nicht erst darauf warten
      d.style.display = "";
      d.style.willChange = "transform, opacity";
      d.style.opacity = "0.004";
      return m && m.decode ? m.decode().catch(() => {}) : Promise.resolve();
    };
    let vorbereitet = Promise.resolve();
    const standzeit = (k) => {
      const v = fotos[k].querySelector("video");
      return v && isFinite(v.duration) && v.duration > 0 ? Math.max(sek * 1000, v.duration * 1000 - ms) : sek * 1000;
    };
    const planen = () => {
      uhr = setTimeout(() => {
        vorbereitet = dekodieren((i + 1) % fotos.length);
        uhr = setTimeout(schritt, vorlauf);
      }, standzeit(i) - vorlauf);
    };
    const schritt = () => {
      if (aus || !buehne.isConnected || fotos.length < 2) return;
      Promise.race([vorbereitet, new Promise((r) => setTimeout(r, 2000))]).then(() => {
        if (aus || !buehne.isConnected) return;
        const alt = fotos[i]; i = (i + 1) % fotos.length;
        const nv = fotos[i].querySelector("video"), av = alt.querySelector("video");
        if (nv) { nv.preload = "auto"; nv.currentTime = 0; nv.play().catch(() => { nv.muted = true; nv.play().catch(() => {}); }); }
        // das ausgeblendete Video gleich zurückspulen: sonst zeigt es in der nächsten Runde beim
        // Einblenden kurz sein letztes Bild, bis es wieder von vorn läuft
        uebergang(alt, fotos[i], art(), ms, standzeit(i)).then(() => { if (av && av !== nv) { av.pause(); try { av.currentTime = 0; } catch (e) {} } });
        planen();
      });
    };
    planen();
    return () => { aus = true; clearTimeout(uhr); };
  }

  /* Bühne in einen Rahmen einpassen (zentriert, Seitenverhältnis bleibt). */
  function einpassen(buehne, rahmen, W, H) {
    const rb = rahmen.clientWidth, rh = rahmen.clientHeight;
    const f = Math.min(rb / W, rh / H);
    buehne.style.transform = "scale(" + f + ")";
    buehne.style.left = ((rb - W * f) / 2) + "px";
    buehne.style.top = ((rh - H * f) / 2) + "px";
    return f;
  }

  /* Ist eine Kampagne zu diesem Zeitpunkt dran? (Start/Ende, Wochentage, Uhrzeit) */
  function aktiv(k, jetzt) {
    const t = jetzt.getTime();
    if (k.start && new Date(k.start).getTime() > t) return false;
    if (k.ende && new Date(k.ende).getTime() <= t) return false;
    if (k.tage && k.tage.length) {
      const wt = (jetzt.getDay() + 6) % 7;   // 0 = Montag
      if (k.tage.indexOf(wt) < 0) return false;
    }
    if (k.von || k.bis) {
      const hm = jetzt.getHours() * 60 + jetzt.getMinutes();
      const zuMin = (x) => { const p = String(x).split(":"); return (+p[0]) * 60 + (+p[1] || 0); };
      const von = k.von ? zuMin(k.von) : 0, bis = k.bis ? zuMin(k.bis) : 24 * 60;
      if (von <= bis ? (hm < von || hm >= bis) : (hm < von && hm >= bis)) return false;
    }
    return true;
  }

  /* Welche Kampagnen laufen gerade? Nur die mit der höchsten Priorität (1 = höchste), die dran
     sind; gleich wichtige wechseln sich ab. fertig(k) -> true, wenn eine Kampagne ohne
     "endlos" ihren Durchlauf schon hinter sich hat (dann kommt die nächste Priorität dran). */
  function laufende(kampagnen, jetzt, fertig) {
    const dran = (kampagnen || []).filter((k) => aktiv(k, jetzt) && !(fertig && k.endlos === false && fertig(k)));
    if (!dran.length) return [];
    const beste = Math.min.apply(null, dran.map((k) => k.prioritaet || 3));
    return dran.filter((k) => (k.prioritaet || 3) === beste);
  }

  /* Kennung des aktuellen Durchlaufs einer Kampagne ohne "endlos": einmal je Zeitfenster und
     Tag, sonst einmal je Fassung der Kampagne (nach dem Ändern/Senden spielt sie wieder). */
  function durchlauf(k, jetzt) {
    const tag = (d) => d.getFullYear() + "-" + (d.getMonth() + 1) + "-" + d.getDate();
    if (k.von || k.bis || (k.tage && k.tage.length)) {
      let d = new Date(jetzt.getTime());
      const zuMin = (x) => { const p = String(x || "0:0").split(":"); return (+p[0]) * 60 + (+p[1] || 0); };
      const hm = d.getHours() * 60 + d.getMinutes();
      if (k.von && k.bis && zuMin(k.von) > zuMin(k.bis) && hm < zuMin(k.bis)) d = new Date(d.getTime() - 86400000);
      return k.id + "|" + (k.version || 0) + "|" + tag(d) + "|" + (k.von || "");
    }
    return k.id + "|" + (k.version || 0);
  }

  global.TVDarstellung = { bauen, kollageStarten, kollageDauer, kollageFotos, istFoto, UEBERGAENGE, einpassen, aktiv, laufende, durchlauf, leinwandFuer, schluessel, SCHRIFTEN };
})(typeof window !== "undefined" ? window : this);
