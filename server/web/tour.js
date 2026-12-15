/* ApoAid TV – geführte Tour durch die Oberfläche.
   Beim ersten Anmelden kommt die Frage „Neu hier?“. Später jederzeit über den Knopf „? Tour“ oben rechts.
   Jeder Schritt hebt ein Element hervor (der Rest wird abgedunkelt) und erklärt es; manche zeigen eine kleine
   Animation. Die Tour verändert nichts an Medien, Layouts oder Kampagnen. */
"use strict";
(function () {
  const MERKER = "apoaidtv-tour";          // localStorage: "gesehen", sobald gefragt/abgeschlossen
  const q = (s) => document.querySelector(s);

  /* ---------------------------------------------------------------- kleine Animationen (reines CSS) */
  const FOTOS = ["#2f8fd6,#0b4f8a", "#f7d046,#f39c12", "#3cc5a6,#0e7c6b", "#e2463f,#b0122b", "#9b59b6,#4a2a7a"];
  const foto = (i, extra = "") => `<div class="t-foto ${extra}" style="background:linear-gradient(135deg,${FOTOS[i % FOTOS.length]})"><i></i><i></i></div>`;
  const ZEIGER = `<svg class="t-zeiger" viewBox="0 0 24 24"><path d="M4 2l15 11-6.5 1.2L16 21l-3 1.4-3.3-6.6L4 20z" fill="#fff" stroke="#1b1b1b" stroke-width="1.4" stroke-linejoin="round"/></svg>`;
  const BUEHNE = {
    upload: `<div class="t-buehne t-upload">
        <div class="t-ablage"><span>Dateien hierher ziehen</span><div class="t-balken"><div></div></div></div>
        <div class="t-datei"><b>JPG</b>grippe.jpg</div>${ZEIGER}
        <div class="t-fertig">${foto(0)}<small>fertig umgewandelt ✓</small></div></div>`,
    ziehen: `<div class="t-buehne t-ziehen">
        <div class="t-flaeche"><div class="t-ziel">${foto(1)}<em></em></div></div>
        <div class="t-palette">${foto(0)}${foto(1, "t-greif")}${foto(2)}</div>${ZEIGER}</div>`,
    kollage: `<div class="t-buehne t-kollage">
        <div class="t-tv">${foto(0, "k1")}${foto(1, "k2")}${foto(2, "k3")}${foto(3, "k4")}${["Überblenden", "Schieben", "Kreis", "langsamer Zoom"].map((t, i) => `<span class="t-ueb u${i + 1}">${t}</span>`).join("")}</div>
        <div class="t-streifen">${[0, 1, 2, 3].map((i) => `<div><b>${i + 1}</b>${foto(i)}</div>`).join("")}</div></div>`,
    doppel: `<div class="t-buehne t-doppel">
        <div class="t-vorrat">${foto(3)}${foto(0, "t-wahl")}${foto(2)}</div>
        <div class="t-folge"><div>${foto(4)}<span>Wir sind für Sie da · 10 s</span></div><div class="t-neu">${foto(0)}<span>Grippeimpfung · 10 s</span></div></div>
        ${ZEIGER}<span class="t-klick"></span></div>`,
    prio: `<div class="t-buehne t-prio">
        <div class="t-zeile"><label>Priorität 5</label><div class="t-bahn"><div class="t-kp p5" style="left:0;right:0">Dauerprogramm</div></div></div>
        <div class="t-zeile"><label>Priorität 1</label><div class="t-bahn"><div class="t-kp p1" style="left:38%;right:30%">Sonderaktion</div></div></div>
        <div class="t-zeile t-ergebnis"><label>Bildschirm zeigt</label><div class="t-bahn">
          <div class="t-kp p5" style="left:0;width:38%">Dauerprogramm</div><div class="t-kp p1" style="left:38%;right:30%">Sonderaktion</div>
          <div class="t-kp p5" style="right:0;width:30%">Dauer…</div><span class="t-jetzt"></span></div></div>
        <div class="t-tage"><span>Mo</span><span>Di</span><span>Mi</span><span>Do</span><span>Fr</span><span>Sa</span><span>So</span></div></div>`,
  };

  /* ---------------------------------------------------------------- die Schritte */
  const S = [
    { kap: "Willkommen", titel: "Willkommen bei ApoAid TV",
      text: `In gut fünf Minuten zeigt Ihnen diese Tour alles Wichtige. Der Weg zu einer Anzeige im Schaufenster hat
        immer vier Schritte:<ol><li><b>Upload</b>: Bilder, Videos oder PDFs hochladen</li><li><b>Layout</b>: daraus eine
        Bildschirmseite gestalten</li><li><b>Kampagne</b>: festlegen, wann und auf welchen Bildschirmen sie läuft</li>
        <li><b>Senden</b>: an die Bildschirme schicken</li></ol>Weiter mit der Pfeiltaste → oder „Weiter“. Mit Esc beenden Sie
        die Tour jederzeit; über <b>? Tour</b> oben rechts starten Sie sie wieder.` },
    { kap: "Übersicht", reiter: "uebersicht", ziel: "#reiter", titel: "Die fünf Reiter",
      text: `Hier wechseln Sie zwischen den Bereichen. <b>Übersicht</b> zeigt, was gerade auf den Bildschirmen läuft.
        Die nächsten drei Reiter sind die Werkstatt in der Reihenfolge, in der Sie sie brauchen. Unter
        <b>Einstellungen</b> finden Sie Backup, Passwort und Grundeinstellungen.` },
    { kap: "Übersicht", reiter: "uebersicht", ziel: "#bildschirme .bs, #bs-leer", titel: "Ein Bildschirm",
      text: `Jeder Raspberry Pi (oder Windows-PC im Schaufenster) meldet sich von selbst und bekommt eine Karte.
        Name und Farbe ändern Sie direkt in der Karte; die Farbe taucht im Kalender wieder auf. Am Griff ⠿ ziehen Sie die Karten in Ihre Wunsch-Reihenfolge.<ul>
        <li><b>verbunden / getrennt</b>: Ein getrennter Bildschirm spielt aus seinem Speicher einfach weiter.</li>
        <li><b>Zeigt gerade</b>: welche Kampagne und welches Layout gerade laufen.</li>
        <li><b>Speicher</b>: Füllstand der SD-Karte. <b>Auflösung und Ausrichtung</b> stellen Sie je Bildschirm ein,
          z. B. Hochformat für einen gedrehten Fernseher.</li>
        <li><b>Ton</b> ist anfangs aus, damit es im Laden nicht plötzlich laut wird.</li>
        <li><b>Bildschirmfoto</b> zeigt nach wenigen Sekunden, was der Fernseher wirklich anzeigt. <b>Name zeigen</b>
          blendet den Namen groß ein (praktisch bei mehreren Fernsehern). <b>Abgleichen</b> holt sofort den neuesten
          Stand, <b>Neu starten</b> startet das Gerät neu.</li></ul>` },
    { kap: "Übersicht", reiter: "uebersicht", ziel: "#gruppen", vorher: () => { const d = q("#gruppen")?.closest("details"); if (d) d.open = true; },
      ziel2: () => q("#gruppen")?.closest("details"), titel: "Gruppen",
      text: `Fassen Sie Bildschirme zu Gruppen zusammen, z. B. „Schaufenster“ und „Verkaufsraum“. Eine Kampagne
        kann dann an eine ganze Gruppe gehen. Kommt später ein Fernseher dazu, stecken Sie ihn nur in die Gruppe und er
        zeigt automatisch dieselben Kampagnen.` },
    { kap: "Übersicht", reiter: "uebersicht", ziel: "#kalender", ziel2: () => q("#kalender")?.closest("section"), titel: "Der Kalender",
      text: `Jeder Balken ist eine Kampagne an einem Tag, in der Farbe des Bildschirms. Ein Klick auf einen Balken öffnet
        die Kampagne. Die kleine Zahl vorn ist die <b>Priorität</b>.<br><br>
        <b>Was passiert bei Überschneidungen?</b> Ein Bildschirm zeigt immer nur die Kampagne mit der höchsten Priorität
        (1 vor 5). Ist sie vorbei, oder außerhalb ihrer Uhrzeiten, kommt automatisch wieder die nächste dran. Verdrängte
        Kampagnen erscheinen im Kalender blass und gestreift. Gleich wichtige Kampagnen wechseln sich ab.`, buehne: "prio" },
    { kap: "Übersicht", ziel: "#kopf-senden", titel: "Änderungen senden",
      text: `Neue oder geänderte Kampagnen gehen normalerweise zur vollen Stunde an die Bildschirme. So können Sie in Ruhe
        arbeiten, ohne dass halbfertige Seiten im Schaufenster landen. Mit diesem Knopf geht es <b>sofort</b> los.
        Das automatische Senden lässt sich in den Einstellungen abschalten.` },
    { kap: "Upload", reiter: "upload", ziel: "#ablage", titel: "Medien hochladen",
      text: `Ziehen Sie Dateien einfach aus dem Explorer in diesen Rahmen, oder klicken Sie hinein und wählen Sie sie aus.
        Mehrere Dateien auf einmal gehen auch.<ul><li><b>Bilder</b> (JPG, PNG …) und <b>Videos</b> (MP4, MOV …)
        rechnet der Server passend für die Fernseher um. Bei Videos dauert das ein paar Minuten; der Balken zeigt den
        Fortschritt.</li><li>Aus <b>PDFs</b> wird jede Seite ein eigenes Bild, etwa für Plakate aus dem Newsletter.</li></ul>`, buehne: "upload" },
    { kap: "Upload", reiter: "upload", ziel: "#medien", ziel2: () => q("#medien")?.closest("section"), titel: "Die Mediathek",
      text: `Alles Hochgeladene liegt hier, das Neueste zuerst. Sie können Medien umbenennen, löschen und <b>um 90°
        drehen</b>, z. B. ein Handyfoto, das quer statt hoch angekommen ist. Wird ein Medium in einem Layout benutzt,
        drehen die Rahmen dort mit. Das Suchfeld hilft, wenn es viele werden.` },
    { kap: "Layout", reiter: "layout", ziel: "#lay-liste", ziel2: () => q("#lay-liste")?.closest("section"), titel: "Layouts",
      text: `Ein Layout ist eine fertige Bildschirmseite: ein Plakat, ein Video, mehrere Bilder nebeneinander, Text
        darüber. Links stehen alle Layouts. <b>+ Neu</b> beginnt ein leeres; <b>Kopieren</b> nimmt das gerade offene als
        Vorlage, praktisch für Varianten derselben Aktion.` },
    { kap: "Layout", reiter: "layout", ziel: "#lay-format", ziel2: () => q("#lay-format")?.parentElement, titel: "Format, Text, Vorschau",
      text: `<b>Quer / Hoch</b> legt fest, für welche Fernseher das Layout gedacht ist. <b>+ Text</b> setzt einen Textrahmen
        auf die Fläche (Schrift, Größe, Farbe und Ausrichtung stellen Sie rechts ein). <b>▶ Vorschau</b> zeigt das Layout
        genau so, wie es der Fernseher zeigt. <b>Speichern</b> nicht vergessen: Ein Sternchen am Knopf heißt
        „ungespeicherte Änderungen“.` },
    { kap: "Layout", reiter: "layout", ziel: "#palette", ziel2: () => q("#palette")?.closest("section"), titel: "Medien auf die Fläche ziehen",
      text: `Rechts unten stehen Ihre Medien. Ziehen Sie eines mit der Maus auf die Fläche in der Mitte (oder doppelklicken
        Sie es). Dann können Sie es verschieben und an den Ecken größer oder kleiner ziehen. Das Seitenverhältnis bleibt
        dabei erhalten; mit gedrückter Umschalttaste ziehen Sie frei.`, buehne: "ziehen" },
    { kap: "Layout", reiter: "layout", ziel: "#eigenschaften", titel: "Eigenschaften",
      text: `Hier stellen Sie das ausgewählte Element ein.<ul><li><b>Füllen</b>: Der Rahmen ist ganz gefüllt; was übersteht,
        wird abgeschnitten. <b>Einpassen</b>: Alles ist zu sehen, eventuell mit Rand. <b>Strecken</b>: Das Bild wird
        verzerrt, nur selten sinnvoll.</li><li><b>✂ Ausschnitt wählen</b> zeigt nur einen Teil, z. B. ein Angebot aus einer
        PDF-Seite.</li><li>Deckkraft, Ecken abrunden, Ton bei Videos, Position auf den Prozentpunkt genau.</li></ul>Ohne
        Auswahl stellen Sie hier den Hintergrund des Layouts ein: Farbe oder ein Bild.` },
    { kap: "Layout", reiter: "layout", ziel: "#lay-kollage", ziel2: () => q("#lay-kollage")?.closest("label")?.parentElement, titel: "Fotokollage",
      text: `Mit diesem Haken wird das Layout zur <b>Diashow</b>: Die Fotos laufen nacheinander im ganzen Bild, mit der
        eingestellten Zeit je Foto. <ul><li><b>Übergänge</b>: 20 Arten, z. B. Überblenden, Schieben, Kreis, langsamer Zoom,
        oder jedes Mal zufällig.</li><li><b>Reihenfolge</b>: wie im Streifen unter der Fläche (dort per Ziehen sortieren) oder
        jeden Tag neu gemischt.</li><li><b>▦ Mehrfachauswahl</b> unter den Medien: alle Fotos in der gewünschten Reihenfolge
        anklicken, fertig.</li><li>Auch Videos und PDF-Seiten dürfen hinein; Videos laufen in voller Länge.</li></ul>
        Der Server rechnet die Kollage danach zu einem ruckelfreien Video, das dauert ein paar Minuten.`, buehne: "kollage" },
    { kap: "Kampagne", reiter: "kampagne", ziel: "#kp-liste", ziel2: () => q("#kp-liste")?.closest("section"), titel: "Kampagnen",
      text: `Eine Kampagne sagt: <i>diese Layouts, in dieser Reihenfolge, in diesem Zeitraum, auf diesen Bildschirmen</i>.
        Typisch sind ein Dauerprogramm, das immer läuft, und dazu befristete Aktionen wie die Grippeimpfung im Herbst.` },
    { kap: "Kampagne", reiter: "kampagne", ziel: "#kp-aktiv", ziel2: () => q("#kp-aktiv")?.closest("label"), titel: "Name und „aktiv“",
      text: `Geben Sie der Kampagne einen sprechenden Namen. Mit dem Haken <b>aktiv</b> schalten Sie sie an und aus, ohne sie
        zu löschen. So können Sie die Weihnachtsaktion nächstes Jahr einfach wieder einschalten.` },
    { kap: "Kampagne", reiter: "kampagne", ziel: "#kp-prio", ziel2: () => q("#kp-prio-hilfe"), titel: "Priorität und „endlos“",
      text: `Laufen auf einem Bildschirm mehrere Kampagnen gleichzeitig, gewinnt die mit der <b>höchsten Priorität</b>
        (1 = höchste). Geben Sie dem Dauerprogramm z. B. 5 und Sonderaktionen 1: Während der Aktion läuft nur sie,
        danach von selbst wieder das Dauerprogramm.<br><br><b>Endlos wiederholen</b> heißt: Sie läuft immer wieder von vorn.
        Ohne den Haken läuft sie einmal durch (je Zeitfenster bzw. nach jedem Senden), dann ist die nächste Priorität dran.`, buehne: "prio" },
    { kap: "Kampagne", reiter: "kampagne", ziel: "#kp-minis", ziel2: () => q("#kp-minis")?.parentElement, titel: "Layouts hinzufügen",
      text: `Im Vorrat sehen Sie alle Layouts als Miniatur, nach Name oder Erstellungsdatum sortiert. <b>Doppelklick</b> fügt
        ein Layout hinten an die Folge an (oder: anklicken und „+ Hinzufügen“). In der Folge darüber ändern Sie die
        Reihenfolge per Ziehen und stellen die Dauer ein. Bei Videos geht auch „bis Videoende“.`, buehne: "doppel" },
    { kap: "Kampagne", reiter: "kampagne", ziel: "#kp-start", ziel2: () => q("#kp-start")?.closest("div")?.parentElement, titel: "Zeitraum",
      text: `Beginn und Ende legen fest, wann die Kampagne läuft. Den Ablauf müssen Sie nicht im Kopf behalten: Am Ende
        verschwindet sie von selbst. <b>Ohne Ablaufdatum</b> läuft sie, bis Sie sie abschalten. Unter „Nur an bestimmten
        Tagen / zu bestimmten Uhrzeiten“ begrenzen Sie sie z. B. auf „Mo–Fr 8–12 Uhr“.` },
    { kap: "Kampagne", reiter: "kampagne", ziel: "#kp-alle", ziel2: () => [q("#kp-alle")?.closest("label"), q("#kp-ziele-gruppen"), q("#kp-ziele-klienten")], titel: "Auf welchen Bildschirmen?",
      text: `<b>Alle Bildschirme</b> schließt auch später angeschlossene ein. Oder Sie wählen Gruppen bzw. einzelne
        Bildschirme. Danach <b>Speichern</b>. Mit <b>▶ Vorschau</b> sehen Sie den ganzen Ablauf vorab im Browser.` },
    { kap: "Kampagne", reiter: "kampagne", ziel: "#sende-leiste", titel: "Senden",
      text: `Diese Leiste sagt Ihnen, ob es Änderungen gibt, die noch nicht auf den Bildschirmen sind. <b>Jetzt an Bildschirme
        senden</b> verteilt sie sofort, sonst passiert es zur vollen Stunde. Die Bildschirme laden die Medien in ihren
        eigenen Speicher und spielen danach auch ohne Server weiter.` },
    { kap: "Einstellungen", reiter: "einstellungen", ziel: "#ein-aufl", ziel2: () => q("#ein-aufl")?.closest("section"), titel: "Einstellungen",
      text: `Standard-Auflösung und Ausrichtung für neue Bildschirme, ob Videos zusätzlich in Full HD umgerechnet werden
        (für Raspberry Pi 4 und 5), und das <b>Standardbild</b>, das erscheint, wenn gerade keine Kampagne läuft.
        Ohne Standardbild zeigt der Fernseher das Logo mit Uhrzeit.` },
    { kap: "Einstellungen", reiter: "einstellungen", ziel: "#backup", titel: "Backup",
      text: `Ein Backup enthält alles: Medien, Layouts, Kampagnen, Bildschirme und Passwort. Am besten stellen Sie
        <b>automatisch täglich</b> ein, auf eine Netzwerkfreigabe, eine USB-Festplatte oder einen Cloud-Speicher (WebDAV).
        Liegt das letzte Backup mehr als 5 Tage zurück, erscheint oben ein roter Hinweis. Zurückspielen geht aus einer Datei, vom eingestellten Ziel oder
        direkt aus einem WebDAV-Konto, auch auf einem neuen PC.` },
    { kap: "Fertig", reiter: "uebersicht", ziel: "#tour-knopf", titel: "Geschafft!",
      text: `Das war's. Ein guter erster Versuch: ein Foto hochladen, ein Layout daraus machen, eine Kampagne „Test“ für einen
        Bildschirm anlegen und <b>Jetzt senden</b>. Nach etwa einer Minute ist es im Schaufenster.<br><br>
        Diese Tour finden Sie jederzeit wieder unter <b>? Tour</b>.` },
  ];

  /* ---------------------------------------------------------------- Ablauf */
  let nr = -1, deck, loch, karte, zielEl = null;
  // Ziel = ein Element oder mehrere (dann das umschließende Rechteck der sichtbaren)
  function rechteck(z) {
    const rs = (Array.isArray(z) ? z : [z]).filter(Boolean).map((e) => e.getBoundingClientRect()).filter((r) => r.width > 4 && r.height > 4);
    if (!rs.length) return null;
    const l = Math.min(...rs.map((r) => r.left)), t = Math.min(...rs.map((r) => r.top));
    const r = Math.max(...rs.map((x) => x.right)), b = Math.max(...rs.map((x) => x.bottom));
    return { left: l, top: t, right: r, bottom: b, width: r - l, height: b - t };
  }
  function sichtbar(el) { return !!(el && rechteck(el)); }
  function zielFinden(s) {
    if (!s.ziel) return null;
    if (s.ziel2) { const z = s.ziel2(); if (sichtbar(z)) return z; }
    for (const sel of s.ziel.split(",")) { const el = q(sel.trim()); if (sichtbar(el)) return el; }
    return null;
  }
  function aufbauen() {
    deck = document.createElement("div"); deck.id = "tour-deck";
    loch = document.createElement("div"); loch.id = "tour-loch";
    karte = document.createElement("div"); karte.id = "tour-karte";
    karte.setAttribute("role", "dialog"); karte.setAttribute("aria-live", "polite");
    document.body.append(deck, loch, karte);
    deck.onclick = () => karte.classList.add("t-wackel");
    karte.addEventListener("animationend", () => karte.classList.remove("t-wackel"));
    window.addEventListener("resize", lage); window.addEventListener("scroll", lage, true);
    document.addEventListener("keydown", taste);
  }
  function abbauen() {
    [deck, loch, karte].forEach((e) => e && e.remove()); deck = loch = karte = null; nr = -1;
    window.removeEventListener("resize", lage); window.removeEventListener("scroll", lage, true);
    document.removeEventListener("keydown", taste);
    try { localStorage.setItem(MERKER, "gesehen"); } catch (e) { /* privat */ }
  }
  function taste(e) {
    if (!karte) return;
    if (e.key === "Escape") abbauen();
    else if (e.key === "ArrowRight" && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) zeige(nr + 1);
    else if (e.key === "ArrowLeft" && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) zeige(nr - 1);
  }
  function zeige(i) {
    if (i < 0) return;
    if (i >= S.length) return abbauen();
    if (!karte) aufbauen();
    nr = i; const s = S[i];
    if (s.reiter && typeof reiter !== "undefined" && reiter !== s.reiter) {
      // ungespeichertes Layout nicht ungefragt verlassen: dann bleibt die Tour einfach auf dem aktuellen Reiter
      if (!(reiter === "layout" && L.geaendert)) waehle(s.reiter);
    }
    if (s.vorher) s.vorher();
    const kapitel = [...new Set(S.map((x) => x.kap))];
    karte.innerHTML = `<div class="t-kopf"><span class="t-kap">${kapitel.map((k) => `<span class="${k === s.kap ? "an" : ""}">${k}</span>`).join("")}</span>
        <button class="t-zu" title="Tour beenden (Esc)">✕</button></div>
      <h3>${s.titel}</h3>${s.buehne ? BUEHNE[s.buehne] : ""}<div class="t-text">${s.text}</div>
      <div class="t-fuss"><span class="t-nr">${i + 1} / ${S.length}</span>
        <button class="zweit klein t-zurueck" ${i ? "" : "hidden"}>← Zurück</button>
        <button class="klein t-weiter">${i === S.length - 1 ? "Fertig" : "Weiter →"}</button></div>`;
    karte.querySelector(".t-zu").onclick = abbauen;
    karte.querySelector(".t-zurueck").onclick = () => zeige(nr - 1);
    karte.querySelector(".t-weiter").onclick = () => zeige(nr + 1);
    // erst nach dem Umschalten des Reiters messen
    requestAnimationFrame(() => requestAnimationFrame(() => {
      zielEl = zielFinden(s);
      if (zielEl) {
        const r = rechteck(zielEl), erstes = Array.isArray(zielEl) ? zielEl.find(Boolean) : zielEl;
        if (r.top < 70 || r.bottom > innerHeight - 20) erstes.scrollIntoView({ block: r.height > innerHeight * 0.6 ? "start" : "center" });
      }
      lage();
      karte.querySelector(".t-weiter").focus({ preventScroll: true });
    }));
  }
  function lage() {
    if (!karte) return;
    const rand = 10;
    if (!zielEl || !sichtbar(zielEl)) {
      loch.style.cssText = `left:50%;top:45%;width:0;height:0`;
      karte.className = "t-mitte";
      karte.style.left = Math.max(10, (innerWidth - karte.offsetWidth) / 2) + "px";
      karte.style.top = Math.max(10, (innerHeight - karte.offsetHeight) / 2) + "px";
      return;
    }
    karte.className = "";
    const r = rechteck(zielEl);
    const l = { x: r.left - rand, y: Math.max(4, r.top - rand), b: r.width + 2 * rand, h: 0 };
    l.h = Math.min(innerHeight - 8, r.bottom + rand) - l.y;
    loch.style.cssText = `left:${l.x}px;top:${l.y}px;width:${l.b}px;height:${l.h}px`;
    // Karte: rechts, links, darunter, darüber – was zuerst passt; sonst unten rechts in die Ecke
    const kb = karte.offsetWidth, kh = karte.offsetHeight, abst = 16;
    const passt = (x, y) => x >= 8 && y >= 8 && x + kb <= innerWidth - 8 && y + kh <= innerHeight - 8;
    const yMitte = Math.min(Math.max(8, l.y), innerHeight - kh - 8);
    const xMitte = Math.min(Math.max(8, l.x + l.b / 2 - kb / 2), innerWidth - kb - 8);
    const wahl = [[l.x + l.b + abst, yMitte], [l.x - kb - abst, yMitte], [xMitte, l.y + l.h + abst], [xMitte, l.y - kh - abst]]
      .find(([x, y]) => passt(x, y)) || [innerWidth - kb - 12, innerHeight - kh - 12];
    karte.style.left = wahl[0] + "px"; karte.style.top = wahl[1] + "px";
  }

  /* ---------------------------------------------------------------- „Neu hier?“ und Kopf-Knopf */
  function frage() {
    const d = document.createElement("div"); d.id = "tour-frage";
    d.innerHTML = `<div class="t-box"><img src="/static/apoaid-tv-logo.svg" alt="ApoAid TV"><h3>Neu hier?</h3>
      <p>Eine kurze Führung zeigt Ihnen Schritt für Schritt, wie Sie Bilder hochladen, Layouts und Fotokollagen gestalten,
      Kampagnen planen und die Bildschirme im Blick behalten. Dauer: etwa 5 Minuten.</p>
      <div class="knoepfe"><button id="tour-ja">Ja, Tour starten</button><button class="zweit" id="tour-nein">Nein, danke</button></div>
      <p class="hinweis">Die Tour gibt es jederzeit über „? Tour“ oben rechts.</p></div>`;
    document.body.append(d);
    d.querySelector("#tour-ja").onclick = () => { d.remove(); zeige(0); };
    d.querySelector("#tour-nein").onclick = () => { d.remove(); try { localStorage.setItem(MERKER, "gesehen"); } catch (e) { /* */ } };
    d.querySelector("#tour-ja").focus();
  }
  function knopf() {
    const r = q("#kopf-rechts"); if (!r || q("#tour-knopf")) return;
    const b = document.createElement("button"); b.id = "tour-knopf"; b.className = "zweit klein";
    b.title = "Geführte Tour durch ApoAid TV"; b.textContent = "? Tour"; b.onclick = () => zeige(0);
    r.insertBefore(b, q("#abmelden"));
  }
  // warten, bis die Anmeldung durch ist (der Kopf rechts wird dann sichtbar)
  const warte = setInterval(() => {
    const r = q("#kopf-rechts");
    if (!r || r.hidden || typeof A === "undefined" || !A) return;
    clearInterval(warte); knopf();
    let gesehen = false; try { gesehen = !!localStorage.getItem(MERKER); } catch (e) { gesehen = true; }
    if (!gesehen) setTimeout(frage, 600);
  }, 300);
  window.apoaidTour = { start: () => zeige(0), frage };
})();
