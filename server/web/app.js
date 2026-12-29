/* ApoAid TV – Verwaltungsoberfläche */
"use strict";
/* Kopf: das Logo sagt schon „ApoAid TV“; nur ein eigener Titel (Einstellungen) steht daneben */
function titelSetzen(t) { $("#titel").textContent = t && t !== "ApoAid TV" ? t : ""; }
const $ = (s, el) => (el || document).querySelector(s);
const $$ = (s, el) => Array.from((el || document).querySelectorAll(s));
const D = window.TVDarstellung;
let A = null;              // Daten vom Server (/api/alles)
let reiter = "uebersicht";

function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
function mb(n) { return n > 1024 ** 3 ? (n / 1024 ** 3).toFixed(1) + " GB" : n < 1024 * 1024 ? Math.max(1, Math.round(n / 1024)) + " KB" : (n / 1024 / 1024).toFixed(1) + " MB"; }
function dauerText(s) { s = Math.round(s || 0); return s >= 60 ? Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0") + " min" : s + " s"; }
function zeitText(t) { return t ? new Date(t * 1000).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" }) : "–"; }
function seitText(t) {
  if (!t) return "–";
  let s = Math.max(0, Date.now() / 1000 - t);
  if (s < 90) return "gerade eben";
  if (s < 3600) return Math.round(s / 60) + " Min.";
  if (s < 86400) return Math.floor(s / 3600) + " Std. " + Math.round((s % 3600) / 60) + " Min.";
  return Math.floor(s / 86400) + " Tg. " + Math.floor((s % 86400) / 3600) + " Std.";
}
function lokal(d) { const p = (n) => String(n).padStart(2, "0"); return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate()) + "T" + p(d.getHours()) + ":" + p(d.getMinutes()); }
function meldung(el, text, art) { el.innerHTML = text ? `<div class="meldung ${art || "ok"}">${esc(text)}</div>` : ""; if (art !== "fehler" && text) setTimeout(() => { if (el.textContent.includes(text)) el.innerHTML = ""; }, 4000); }

async function api(pfad, daten) {
  const r = await fetch(pfad, daten === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(daten) });
  let j = {};
  try { j = await r.json(); } catch (e) { /* leer */ }
  if (r.status === 401) { zeigeAnmeldung(); throw new Error("nicht angemeldet"); }
  if (!r.ok) throw new Error(j.fehler || ("Fehler " + r.status));
  return j;
}
const medienUrl = (id) => {
  if (String(id).startsWith("kollage:")) {   // vom Server gerechnetes Kollage-Video
    const k = Object.values(A.kollagen || {}).find((x) => "kollage:" + x.schluessel === id);
    return k && k.status === "fertig" && k.datei ? "/medien/" + k.datei : null;
  }
  const [mid, seite] = String(id).split("#");
  const m = A && A.medien[mid]; if (!m || m.status !== "fertig") return null;
  if (m.typ === "pdf") return m.dateien["s" + (seite || 1)] ? "/medien/" + m.dateien["s" + (seite || 1)] : null;
  return "/medien/" + (m.dateien.bild || m.dateien.sd);
};
/* Leinwand eines Layouts im Editor: Standardauflösung im Format des Layouts (quer/hoch) */
function layLeinwand(lay) {
  const [a, b] = A.leinwand, lang = Math.max(a, b), kurz = Math.min(a, b);
  return ((lay && lay.format) || A.einstellungen.ausrichtung) === "hoch" ? [kurz, lang] : [lang, kurz];
}
const ANPASSUNG_HILFE = {
  fuellen: "Füllen: Das Bild füllt den ganzen Rahmen. Was über den Rand ragt, wird abgeschnitten – nichts wird verzerrt.",
  einpassen: "Einpassen: Das ganze Bild ist zu sehen. Passt das Seitenverhältnis nicht, bleiben Ränder frei.",
  strecken: "Strecken: Das Bild wird genau auf den Rahmen gezogen. Passt das Seitenverhältnis nicht, wirkt es verzerrt.",
};
function anpassungTooltips(sel) { $$(sel + " button").forEach((b) => (b.title = ANPASSUNG_HILFE[b.dataset.w])); }
anpassungTooltips("#e-anpassung"); anpassungTooltips("#lay-hg-anpassung");
function bildOptionen(gew, leer) {
  return `<option value="">${leer}</option>` + Object.values(A.medien).filter((m) => m.status === "fertig" && m.typ === "bild")
    .sort((a, b) => a.name.localeCompare(b.name, "de")).map((m) => `<option value="${m.id}" ${m.id === gew ? "selected" : ""}>${esc(m.name)} (${m.breite}×${m.hoehe})</option>`).join("");
}
/* Bildauswahl mit Miniaturen statt Liste: das <select> bleibt (versteckt) als Wertspeicher */
function bildWahl(sel, titel) {
  sel = typeof sel === "string" ? $(sel) : sel;
  sel.hidden = true;
  let k = sel.nextElementSibling;
  if (!k || !k.classList.contains("bildwahl")) {
    k = document.createElement("div"); k.className = "bildwahl"; k.tabIndex = 0;
    k.innerHTML = '<div class="bw-bild"></div><div class="bw-name"></div><span class="hinweis">ändern …</span>';
    sel.after(k);
    k.onclick = () => bildWahlOeffnen(sel, titel);
    k.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); k.onclick(); } };
  }
  const m = A.medien[sel.value];
  const o = sel.options[sel.selectedIndex];
  $(".bw-bild", k).style.backgroundImage = m ? `url('/medien/${m.vorschau}')` : "";
  $(".bw-bild", k).textContent = m ? "" : "kein Bild";
  $(".bw-name", k).textContent = m ? `${m.name} (${m.breite}×${m.hoehe})` : (o ? o.textContent : "");
}
function bildWahlOeffnen(sel, titel) {
  $("#bw-titel").textContent = titel || "Bild wählen";
  $("#bw-suche").value = "";
  const zeichne = () => {
    const such = $("#bw-suche").value.toLowerCase();
    const leer = sel.options[0];
    const bilder = Array.from(sel.options).slice(1).map((o) => A.medien[o.value]).filter((m) => m && (!such || m.name.toLowerCase().includes(such)));
    $("#bw-gitter").innerHTML = `<div class="mw ${sel.value ? "" : "an"}" data-v="" style="display:flex;align-items:center;justify-content:center;color:#ccc;text-align:center;padding:6px">${esc(leer.textContent.replace(/^–\s*|\s*–$/g, ""))}</div>` +
      bilder.map((m) => `<div class="mw ${m.id === sel.value ? "an" : ""}" data-v="${m.id}" title="${esc(m.name)}" style="background-image:url('/medien/${m.vorschau}')"><span>${esc(m.name)} · ${m.breite}×${m.hoehe}</span></div>`).join("");
    $$("#bw-gitter .mw").forEach((d) => (d.onclick = () => {
      sel.value = d.dataset.v; $("#bw-dlg").hidden = true;
      sel.dispatchEvent(new Event("change")); bildWahl(sel, titel);
    }));
  };
  $("#bw-suche").oninput = zeichne;
  zeichne(); $("#bw-dlg").hidden = false;
}
$("#bw-abbruch").onclick = () => ($("#bw-dlg").hidden = true);
$("#bw-dlg").onclick = (e) => { if (e.target.id === "bw-dlg") $("#bw-dlg").hidden = true; };
const AUFLOESUNGEN = [["", "Auflösung: Standard"], ["1280x720", "HD 1280×720"], ["1920x1080", "Full HD 1920×1080"], ["3840x2160", "4K 3840×2160"], ["1366x768", "1366×768"]];

/* ================================================================ Anmeldung */
async function start() {
  const st = await (await fetch("/api/status")).json();
  titelSetzen(st.titel);
  $("#fuss-version").textContent = "Version " + st.version;
  if (!st.angemeldet) return zeigeAnmeldung(st);
  $("#anmeldung").hidden = true;
  $("#reiter").hidden = false;
  $("#kopf-rechts").hidden = false;
  await laden();
  waehle((location.hash || "#uebersicht").slice(1));
  setInterval(() => { if (!document.hidden) laden().catch(() => {}); }, 4000);
}
function zeigeAnmeldung(st) {
  $$(".reiter").forEach((r) => (r.hidden = true));
  $("#reiter").hidden = true; $("#kopf-rechts").hidden = true;
  $("#anmeldung").hidden = false;
  const erst = st && !st.passwort_gesetzt;
  $("#anm-titel").textContent = erst ? "Willkommen bei ApoAid TV" : "Anmelden";
  $("#anm-text").textContent = erst ? "Bitte zuerst ein Passwort für diese Oberfläche festlegen (mindestens 6 Zeichen)." : "";
  $("#anm-wdh-feld").hidden = !erst;
  $("#anm-knopf").textContent = erst ? "Passwort festlegen" : "Anmelden";
  $("#anm-knopf").dataset.erst = erst ? "1" : "";
  $("#anm-pw").focus();
}
$("#anm-knopf").onclick = async () => {
  const pw = $("#anm-pw").value;
  if ($("#anm-knopf").dataset.erst && pw !== $("#anm-pw2").value) return meldung($("#anm-msg"), "Die beiden Passwörter sind verschieden.", "fehler");
  try { await api("/api/anmelden", { passwort: pw }); location.reload(); }
  catch (e) { meldung($("#anm-msg"), e.message, "fehler"); }
};
$("#anm-pw").onkeydown = $("#anm-pw2").onkeydown = (e) => { if (e.key === "Enter") $("#anm-knopf").click(); };
$("#abmelden").onclick = async () => { await api("/api/abmelden", {}); location.reload(); };

/* ================================================================ Reiter */
$$("#reiter button").forEach((b) => (b.onclick = () => waehle(b.dataset.r)));
function waehle(r) {
  if (!$("#r-" + r)) r = "uebersicht";
  if (reiter === "layout" && r !== "layout" && L.geaendert && !confirm("Das Layout hat ungespeicherte Änderungen. Trotzdem wechseln?")) return;
  reiter = r;
  history.replaceState(null, "", "#" + r);
  $$("#reiter button").forEach((b) => b.classList.toggle("an", b.dataset.r === r));
  $$(".reiter").forEach((el) => (el.hidden = el.id !== "r-" + r));
  zeichnen(true);
}
async function laden() {
  A = await api("/api/alles");
  zeichnen(false);
}
function zeichnen(neu) {
  if (!A) return;
  const online = Object.values(A.klienten).filter((k) => k.online).length;
  $("#kopf-status").innerHTML = `<span class="punkt" style="background:${online ? "var(--ok)" : "#bbb"}"></span> ${online} von ${Object.keys(A.klienten).length} Bildschirmen verbunden`;
  kopfZeichnen();
  if (reiter === "uebersicht") uebersicht(neu);
  if (reiter === "upload") upload(neu);
  if (reiter === "layout") layoutReiter(neu);
  if (reiter === "kampagne") kampagneReiter(neu);
  if (reiter === "einstellungen" && neu) einstellungen();
  if (reiter === "einstellungen") bkLive();
}

function kopfZeichnen() {
  const w = A.sicherung && A.sicherung.warnung;
  $("#backup-warnung").hidden = !w;
  if (w) $("#backup-warnung-text").textContent = w + " Ohne Backup sind bei einem Defekt dieses PCs alle Medien, Layouts und Kampagnen verloren.";
  const k = $("#kopf-senden");
  k.classList.toggle("gleich", !A.ungesendet);
  if (!k.disabled) k.textContent = A.ungesendet ? "⟳ Bildschirme jetzt aktualisieren" : "⟳ Bildschirme aktualisieren";
  k.title = A.ungesendet ? "Es gibt Änderungen, die die Bildschirme noch nicht haben – jetzt senden (sonst zur vollen Stunde)."
    : "Alle Bildschirme sind auf dem neuesten Stand. Ein Klick lässt sie trotzdem sofort neu abgleichen.";
}
$("#kopf-senden").onclick = async () => {
  const k = $("#kopf-senden"); k.disabled = true; k.textContent = "wird gesendet …";
  try { await api("/api/senden", {}); k.textContent = "Gesendet ✓"; await laden(); }
  catch (e) { alert(e.message); }
  setTimeout(() => { k.disabled = false; kopfZeichnen(); }, 2500);
};
$("#backup-warnung-link").onclick = (e) => {
  e.preventDefault(); waehle("einstellungen");
  setTimeout(() => $("#backup").scrollIntoView({ behavior: "smooth", block: "start" }), 50);
};

/* Füllstandsbalken: belegt/gesamt */
function fuellstand(belegt, gesamt, text) {
  const p = gesamt ? Math.min(100, belegt / gesamt * 100) : 0;
  return `<div>${text}</div><div class="balken-voll ${p > 90 ? "voll" : p > 75 ? "mittel" : ""}" title="${Math.round(p)} % belegt"><div style="width:${p}%"></div></div>`;
}
/* Ist die gewählte Auflösung zu viel für diesen Pi? */
function aufloesungWarnung(k) {
  const a = k.aufloesung || (A.einstellungen.breite + "x" + A.einstellungen.hoehe);
  const [b, h] = a.split("x").map(Number), px = Math.max(b, h);
  const kl = k.modell_klasse || "";
  if (kl === "pi3" && px > 1920) return `Ein Raspberry Pi 3 kann höchstens Full HD (1920 × 1080) ausgeben – ${b} × ${h} geht nicht, das Bild bleibt schwarz oder fällt auf eine kleinere Auflösung zurück. Bitte Full HD wählen.`;
  if (kl === "pi4" && px > 1920) return `Ein Raspberry Pi 4 schafft ${b} × ${h} nur mit 30 Bildern/s, und der Browser ruckelt bei Videos, Übergängen und Kollagen deutlich. Empfohlen: Full HD – der Fernseher rechnet es selbst auf 4K hoch.`;
  if (kl === "pi5" && px > 1920) return "~Hinweis: 4K läuft auf dem Pi 5, Videos bleiben aber Full HD. Ruckelt es, Full HD wählen.";
  return "";
}

/* ================================================================ Übersicht */
let kalMonat = new Date(); kalMonat.setDate(1);
function gruppenOptionen(gew) {
  return `<option value="">– keine Gruppe –</option>` + Object.values(A.gruppen).map((g) => `<option value="${g.id}" ${g.id === gew ? "selected" : ""}>${esc(g.name)}</option>`).join("");
}
/* Bildschirme in der vom Nutzer gewählten Reihenfolge; neue (noch ohne Platz) kommen ans Ende */
function klientenSortiert() {
  const platz = (k) => (k.position === undefined ? Infinity : k.position);
  return Object.values(A.klienten).sort((a, b) => (platz(a) === platz(b) ? (a.angelegt || 0) - (b.angelegt || 0) : platz(a) - platz(b)));
}
/* Karten am Griff umsortieren (Maus, Finger, Pfeiltasten). Verschoben wird nur per CSS "order":
   würde die Karte im Dokument umgehängt, bräche das Ziehen mit dem Finger ab. */
let bsZieht = null;
const bsKarten = () => $$("#bildschirme .bs").sort((a, b) => a.style.order - b.style.order);
function bsVerschieben(el, nach) {
  const reihe = bsKarten().filter((x) => x !== el);
  reihe.splice(nach, 0, el);
  reihe.forEach((x, i) => (x.style.order = i));
}
async function bsReihenfolgeSpeichern() {
  const ids = bsKarten().map((x) => x.dataset.k);
  ids.forEach((id, i) => { if (A.klienten[id]) A.klienten[id].position = i; });
  try { await api("/api/klient/reihenfolge", { ids }); } catch (e) { alert("Die Reihenfolge wurde nicht gespeichert: " + e.message); }
  laden().catch(() => {});
}
function bsGriff(el) {
  const griff = $(".griff", el);
  griff.onpointerdown = (e) => {
    if (e.button || bsZieht) return;
    e.preventDefault(); griff.focus({ preventScroll: true });
    const vorher = bsKarten();
    bsZieht = el; el.classList.add("gezogen"); document.body.classList.add("sortiert");
    const bewegen = (ev) => {
      if (ev.pointerId !== e.pointerId) return;
      // am Rand des Fensters mitrollen (viele Bildschirme)
      if (ev.clientY < 130) scrollBy(0, -14); else if (ev.clientY > innerHeight - 50) scrollBy(0, 14);
      const ziel = (document.elementFromPoint(ev.clientX, ev.clientY) || document.body).closest("#bildschirme .bs");
      if (!ziel || ziel === el) return;
      const reihe = bsKarten(), von = reihe.indexOf(el), nach = reihe.indexOf(ziel);
      // erst ab der Mitte der anderen Karte tauschen, sonst springen ungleich große Karten hin und her
      const r = ziel.getBoundingClientRect(), m = el.getBoundingClientRect();
      const nebeneinander = r.left >= m.right - 1 || r.right <= m.left + 1;
      const hinter = nebeneinander ? ev.clientX > r.left + r.width / 2 : ev.clientY > r.top + r.height / 2;
      if (nach > von ? hinter : !hinter) bsVerschieben(el, nach);
    };
    const ende = (ev) => {
      if (ev.type === "keydown" ? ev.key !== "Escape" : ev.pointerId !== e.pointerId) return;
      window.removeEventListener("pointermove", bewegen);
      ["pointerup", "pointercancel", "keydown"].forEach((t) => window.removeEventListener(t, ende));
      el.classList.remove("gezogen"); document.body.classList.remove("sortiert");
      if (ev.type !== "pointerup") vorher.forEach((x, i) => (x.style.order = i));   // abgebrochen
      const anders = bsKarten().some((x, i) => x !== vorher[i]);
      bsZieht = null;
      if (anders) bsReihenfolgeSpeichern();
    };
    window.addEventListener("pointermove", bewegen);
    ["pointerup", "pointercancel", "keydown"].forEach((t) => window.addEventListener(t, ende));
  };
  griff.onkeydown = (e) => {
    const d = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[e.key];
    if (!d || bsZieht) return;
    e.preventDefault();
    const reihe = bsKarten(), nach = reihe.indexOf(el) + d;
    if (nach < 0 || nach >= reihe.length) return;
    bsVerschieben(el, nach); bsReihenfolgeSpeichern();
  };
}
function uebersicht(neu) {
  const box = $("#bildschirme");
  const kl = klientenSortiert();
  $("#bs-leer").hidden = kl.length > 0;
  $("#bs-zahl").textContent = kl.length ? kl.filter((k) => k.online).length + " verbunden" : "";
  // nur Werte erneuern, solange jemand tippt (sonst springt der Fokus)
  const aktiv = document.activeElement;
  kl.forEach((k, platz) => {
    let el = box.querySelector(`[data-k="${k.id}"]`);
    if (!el) {
      el = document.createElement("div");
      el.className = "bs"; el.dataset.k = k.id;
      el.innerHTML = `<div class="titel"><button class="griff" title="Ziehen, um die Reihenfolge zu ändern (oder Pfeiltasten)" aria-label="Reihenfolge ändern">⠿</button><input type="color" class="farbe" title="Farbe im Kalender" style="width:32px;height:28px">
          <input class="name"><span class="zustand"></span></div>
        <dl></dl>
        <div class="knoepfe"><select class="gruppe" style="width:auto"></select>
          <label class="haken" title="Ton der Videos auf diesem Bildschirm (Standard: aus)"><input type="checkbox" class="ton"> Ton</label></div>
        <div class="einst"><select class="aufl" title="Auflösung dieses Fernsehers">${AUFLOESUNGEN.map(([w, t]) => `<option value="${w}">${t}</option>`).join("")}</select>
          <select class="ausr" title="Wie hängt dieser Fernseher?"><option value="">Ausrichtung: Standard</option><option value="quer">▭ Querformat</option><option value="hoch">▯ Hochformat (hochkant)</option></select></div>
        <img class="foto" hidden alt="">
        <div class="knoepfe" style="margin-top:8px">
          <button class="zweit klein" data-b="foto">Bildschirmfoto</button>
          <button class="zweit klein" data-b="identifizieren">Name zeigen</button>
          <button class="zweit klein" data-b="abgleich">Abgleichen</button>
          <button class="zweit klein" data-b="neustart">Neu starten</button>
          <button class="gefahr klein" data-b="entfernen">Entfernen</button>
        </div>`;
      box.appendChild(el); bsGriff(el);
      const speichern = (feld, wert) => api("/api/klient/speichern", { id: k.id, [feld]: wert }).then(laden);
      $(".name", el).onchange = (e) => speichern("name", e.target.value);
      $(".farbe", el).onchange = (e) => speichern("farbe", e.target.value);
      $(".gruppe", el).onchange = (e) => speichern("gruppe", e.target.value);
      $(".ton", el).onchange = (e) => speichern("ton", e.target.checked);
      $(".aufl", el).onchange = (e) => speichern("aufloesung", e.target.value);
      $(".ausr", el).onchange = (e) => speichern("ausrichtung", e.target.value);
      $(".foto", el).onclick = () => fotoZeigen(k.id);
      $$("[data-b]", el).forEach((b) => (b.onclick = async () => {
        const was = b.dataset.b;
        if (was === "entfernen") {
          if (!confirm(`„${A.klienten[k.id].name}“ aus der Liste entfernen? Meldet er sich wieder, erscheint er neu.`)) return;
          await api("/api/klient/entfernen", { id: k.id }); el.remove(); return laden();
        }
        if (was === "neustart" && !confirm("Raspberry Pi neu starten?")) return;
        await api("/api/klient/befehl", { id: k.id, befehl: was });
        b.textContent = "gesendet …"; setTimeout(() => { b.textContent = { foto: "Bildschirmfoto", identifizieren: "Name zeigen", abgleich: "Abgleichen", neustart: "Neu starten" }[was]; }, 4000);
        if (was === "foto") fotoZeigen(k.id, Date.now() / 1000);
      }));
    }
    if (!bsZieht) el.style.order = platz;
    el.style.borderLeftColor = k.farbe;
    const fa = $(".farbe", el); if (aktiv !== fa) fa.value = k.farbe || "#888888";
    const na = $(".name", el); if (aktiv !== na) na.value = k.name;
    const gr = $(".gruppe", el); if (aktiv !== gr) gr.innerHTML = gruppenOptionen(k.gruppe);
    $(".ton", el).checked = !!k.ton;
    const au = $(".aufl", el); if (aktiv !== au) au.value = k.aufloesung || "";
    const ar = $(".ausr", el); if (aktiv !== ar) ar.value = k.ausrichtung || "";
    const z = $(".zustand", el);
    z.className = "zustand " + (k.online ? "an" : "aus");
    z.textContent = k.online ? "verbunden" : "getrennt";
    const plan = k.spielt || {};
    $("dl", el).innerHTML = `
      <dt>${k.online ? "Verbunden seit" : "Zuletzt gesehen"}</dt><dd>${k.online ? seitText(k.verbunden_seit) : zeitText(k.zuletzt) + " (vor " + seitText(k.zuletzt) + ")"}</dd>
      <dt>Zeigt gerade</dt><dd>${plan.kampagne ? esc(plan.kampagne) + " · " + esc(plan.layout || "") : '<span class="hinweis">nichts (keine passende Kampagne)</span>'}</dd>
      <dt>Gerät</dt><dd>${esc(k.modell || "?")}${k.temp ? " · " + k.temp + " °C" : ""}</dd>
      <dt>Adresse</dt><dd>${esc(k.ip || "")} ${k.geraet ? "(" + esc(k.geraet) + ")" : ""}</dd>
      <dt>Bildschirm</dt><dd>${esc(k.bildschirm || "?")}</dd>
      <dt>Version</dt><dd>${esc(k.version || "")}${A.programm && k.programm && k.programm !== A.programm ? ' · <span class="hinweis" title="Der Bildschirm holt sich die neue Fassung seines Programms gerade vom Server und startet dann kurz neu.">wird aktualisiert …</span>' : ""}${Math.abs(k.uhr_abweichung || 0) > 60 ? ' · <span class="rot">Uhr weicht ' + Math.round(k.uhr_abweichung) + " s ab</span>" : ""}</dd>
      ${k.speicher && k.speicher.gesamt ? `<dt>Speicher</dt><dd>${fuellstand(k.speicher.gesamt - k.speicher.frei, k.speicher.gesamt,
          `${mb(k.speicher.frei)} von ${mb(k.speicher.gesamt)} frei · ${mb(k.speicher.medien || 0)} Medien${k.speicher.laedt ? " · " + esc(k.speicher.laedt) : ""}`)}</dd>`
        : k.cache ? `<dt>Speicher</dt><dd>${esc(k.cache)}</dd>` : ""}`;
    const aw = aufloesungWarnung(k);
    let wk = $(".aufl-warnung", el);
    if (!wk) { wk = document.createElement("div"); wk.className = "warn-kasten aufl-warnung"; $(".einst", el).after(wk); }
    wk.hidden = !aw; wk.textContent = aw.replace(/^~/, "");
    wk.className = "aufl-warnung " + (aw.startsWith("~") ? "hinweis" : "warn-kasten");
    const foto = $(".foto", el);
    if (k.foto) {
      if (foto.dataset.t != k.foto) { foto.src = "/api/foto?id=" + k.id + "&t=" + k.foto; foto.dataset.t = k.foto; }
      foto.hidden = false; foto.title = "Aufgenommen " + zeitText(k.foto) + " – anklicken zum Vergrößern";
      foto.style.cursor = "zoom-in";
    }
    if (F.kid === k.id && !$("#dialog").hidden) fotoAktualisieren(k);
  });
  $$(".bs", box).forEach((el) => { if (!A.klienten[el.dataset.k]) el.remove(); });

  // Gruppen
  $("#gruppen").innerHTML = Object.values(A.gruppen).map((g) => {
    const n = Object.values(A.klienten).filter((k) => k.gruppe === g.id).length;
    return `<div class="knoepfe" style="padding:3px 0">• <b>${esc(g.name)}</b> <span class="hinweis">${n} Bildschirm(e)</span>
      <button class="zweit klein" data-gu="${g.id}">umbenennen</button><button class="gefahr klein" data-gl="${g.id}">löschen</button></div>`;
  }).join("") || '<span class="hinweis">Noch keine Gruppen. Gruppen fassen Bildschirme zusammen, z. B. „Schaufenster“ und „Offizin“.</span>';
  $$("[data-gu]").forEach((b) => (b.onclick = async () => { const n = prompt("Neuer Name:", A.gruppen[b.dataset.gu].name); if (n) { await api("/api/gruppe/speichern", { id: b.dataset.gu, name: n }); laden(); } }));
  $$("[data-gl]").forEach((b) => (b.onclick = async () => { if (confirm("Gruppe löschen? Die Bildschirme bleiben erhalten.")) { await api("/api/gruppe/loeschen", { id: b.dataset.gl }); laden(); } }));

  kalender();
  protokoll(neu);
}
$("#gruppe-anlegen").onclick = async () => { const n = $("#gruppe-neu").value.trim(); if (!n) return; await api("/api/gruppe/speichern", { name: n }); $("#gruppe-neu").value = ""; laden(); };

function zielKlienten(kp) {
  const z = kp.ziele || {};
  return Object.values(A.klienten).filter((k) => z.alle || (z.klienten || []).includes(k.id) || (k.gruppe && (z.gruppen || []).includes(k.gruppe)));
}
function kalender() {
  const jahr = kalMonat.getFullYear(), monat = kalMonat.getMonth();
  $("#kal-monat").textContent = kalMonat.toLocaleDateString("de-DE", { month: "long", year: "numeric" });
  const erster = new Date(jahr, monat, 1);
  const beginn = new Date(erster); beginn.setDate(1 - ((erster.getDay() + 6) % 7));
  const heute = new Date(); heute.setHours(0, 0, 0, 0);
  let html = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"].map((t) => `<div class="wt">${t}</div>`).join("");
  const kps = Object.values(A.kampagnen).filter((k) => k.aktiv !== false);
  for (let i = 0; i < 42; i++) {
    const tag = new Date(beginn); tag.setDate(beginn.getDate() + i);
    if (i === 35 && tag.getMonth() !== monat) break;
    const tagEnde = new Date(tag); tagEnde.setDate(tag.getDate() + 1);
    const wt = (tag.getDay() + 6) % 7;
    let balken = "";
    // Alle Einträge des Tages sammeln, dann je Bildschirm nach Priorität ordnen: Eine Kampagne, die den ganzen Tag
    // läuft, verdrängt auf demselben Bildschirm alle mit niedrigerer Priorität (größere Zahl).
    const eintr = [];
    kps.forEach((kp) => {
      const s = kp.start ? new Date(kp.start) : new Date(0);
      const e = kp.ohne_ende || !kp.ende ? new Date(8.64e15) : new Date(kp.ende);
      if (s >= tagEnde || e <= tag) return;
      if (kp.tage && kp.tage.length && !kp.tage.includes(wt)) return;
      const ganz = !kp.von && !kp.bis && s <= tag && e >= tagEnde - 60000;   // „bis 23:59“ zählt als ganzer Tag
      const kl = zielKlienten(kp);
      if (!kl.length) eintr.push({ kp, k: null, ganz });
      kl.forEach((k) => eintr.push({ kp, k, ganz }));
    });
    eintr.sort((x, y) => (x.kp.prioritaet || 3) - (y.kp.prioritaet || 3));
    eintr.forEach(({ kp, k, ganz }) => {
      const p = kp.prioritaet || 3;
      const sieger = k && eintr.find((x) => x.k && x.k.id === k.id && x.ganz && (x.kp.prioritaet || 3) < p);
      const zeit = kp.von || kp.bis ? " (" + (kp.von || "0:00") + "–" + (kp.bis || "24:00") + ")" : "";
      const titel = k ? `${kp.name} auf ${k.name}${zeit} · Priorität ${p}` +
          (sieger ? ` – an diesem Tag verdrängt von „${sieger.kp.name}“ (Priorität ${sieger.kp.prioritaet || 3})` : "")
        : `${kp.name} – noch keinem Bildschirm zugeordnet`;
      balken += `<div class="balken${sieger ? " verdraengt" : ""}" style="background-color:${k ? k.farbe : "#bbb"}" data-kp="${kp.id}" title="${esc(titel)}"><b>${p}</b> ${esc(kp.name)}</div>`;
    });
    html += `<div class="tag ${tag.getMonth() !== monat ? "fremd" : ""} ${+tag === +heute ? "heute" : ""}"><span class="nr">${tag.getDate()}</span>${balken}</div>`;
  }
  $("#kalender").innerHTML = html;
  $$("#kalender .balken").forEach((b) => (b.onclick = () => { K.offen = b.dataset.kp; K.form = null; waehle("kampagne"); }));
  $("#kal-legende").innerHTML = klientenSortiert().map((k) => `<span><span class="punkt" style="background:${k.farbe}"></span>${esc(k.name)}</span>`).join("") || '<span class="hinweis">Farben erscheinen, sobald Bildschirme verbunden sind.</span>';
}
$("#kal-zurueck").onclick = () => { kalMonat.setMonth(kalMonat.getMonth() - 1); kalender(); };
$("#kal-vor").onclick = () => { kalMonat.setMonth(kalMonat.getMonth() + 1); kalender(); };
$("#kal-heute").onclick = () => { kalMonat = new Date(); kalMonat.setDate(1); kalender(); };

let protLetzt = 0;
async function protokoll(neu) {
  const f = $("#prot-filter");
  const opts = `<option value="">alle Einträge</option>` + klientenSortiert().map((k) => `<option value="${k.id}">${esc(k.name)}</option>`).join("");
  if (f.dataset.o !== opts) { const w = f.value; f.innerHTML = opts; f.value = w; f.dataset.o = opts; }
  if (!neu && Date.now() - protLetzt < 8000) return;
  protLetzt = Date.now();
  const z = await api("/api/protokoll?n=300" + (f.value ? "&klient=" + f.value : ""));
  const box = $("#protokoll");
  const unten = box.scrollTop + box.clientHeight >= box.scrollHeight - 20;
  box.innerHTML = z.map((e) => `<div class="${e.art}">${new Date(e.t * 1000).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "medium" })}  ${esc(e.text)}</div>`).join("") || "Noch keine Einträge.";
  if (unten || neu) box.scrollTop = box.scrollHeight;
}
$("#prot-filter").onchange = () => protokoll(true);

/* Bildschirmfoto groß im Fenster zeigen; nach dem Anfordern warten, bis das neue Bild da ist */
const F = { kid: null, ab: 0 };
function fotoZeigen(kid, ab) {
  F.kid = kid; F.ab = ab || 0;
  const f = $("#dlg-flaeche"); f.innerHTML = ""; f.style.cssText = "";
  $("#dlg-titel").textContent = "Bildschirmfoto: " + A.klienten[kid].name;
  $("#dialog").hidden = false;
  fotoAktualisieren(A.klienten[kid]);
  if (ab) { clearInterval(F.uhr); F.uhr = setInterval(() => { if ($("#dialog").hidden || F.kid !== kid) return clearInterval(F.uhr); laden().catch(() => {}); }, 1000); }
}
function fotoAktualisieren(k) {
  const f = $("#dlg-flaeche");
  if (k.foto && k.foto >= F.ab) {
    clearInterval(F.uhr);
    let img = $("img", f);
    if (!img || img.dataset.t != k.foto) {
      f.innerHTML = `<img src="/api/foto?id=${k.id}&t=${k.foto}" style="width:100%;height:auto;display:block;border-radius:6px" alt="">`;
      $("img", f).dataset.t = k.foto;
    }
    $("#dlg-info").textContent = "Aufgenommen " + zeitText(k.foto);
  } else {
    const s = Math.round(Date.now() / 1000 - F.ab);
    if (!$(".warten", f)) f.innerHTML = '<div class="warten" style="padding:60px 20px;text-align:center;color:#666">Bildschirmfoto wird aufgenommen …</div>';
    $("#dlg-info").textContent = k.online ? (s > 30 ? "Dauert ungewöhnlich lange – ist der Bildschirm noch verbunden?" : "Einen Moment … (" + s + " s)") : "Der Bildschirm ist gerade nicht verbunden.";
  }
}

/* ================================================================ Upload */
const ladend = [];   // {name, groesse, geladen, status, id}
// Mediathek: wahl = markierte Medien, anker = zuletzt angeklickt (für Umschalt+Klick), sichtbar = alle gezeigten
const ML = { wahl: new Set(), anker: null, sichtbar: [], frei: [], alle: [] };
function upload(neu) {
  const [lb, lh] = A.leinwand;
  $("#ablage-hinweis").textContent = `Bilder (JPG, PNG, WebP …), Videos (MP4, MOV, MKV, AVI …) und PDFs. Sie werden automatisch für die Bildschirme umgewandelt – Fernseher: ${lb} × ${lh}.`;
  // laufende Uploads und Umwandlungen
  const zeilen = [];
  ladend.forEach((u) => {
    const m = u.id && A.medien[u.id];
    if (m && m.status === "fertig" && Date.now() - (u.fertig || (u.fertig = Date.now())) > 8000) return;
    let anteil, text, klasse = "";
    if (!u.id) { anteil = u.groesse ? u.geladen / u.groesse * 100 : 0; text = u.fehler ? '<span class="rot">' + esc(u.fehler) + "</span>" : "Hochladen " + Math.round(anteil) + " %"; }
    else if (m && m.status === "fehler") { anteil = 100; text = '<span class="rot">Fehler</span>'; }
    else if (m && m.status === "fertig") { anteil = 100; text = '<span class="gruen">✓ fertig</span>'; klasse = "wandeln"; }
    else { anteil = m ? m.fortschritt || 0 : 0; text = m && m.status === "läuft" ? "Umwandeln " + Math.round(anteil) + " %" : "wartet auf Umwandlung"; klasse = "wandeln"; }
    zeilen.push(`<div class="lauf"><div>${esc(u.name)} <span class="hinweis">${mb(u.groesse)}</span></div>
      <div class="balken-rahmen ${klasse}"><div style="width:${anteil}%"></div></div><div>${text}</div></div>`);
  });
  // Umwandlungen, die nicht aus diesem Fenster stammen (z. B. „neu rechnen“)
  Object.values(A.medien).filter((m) => (m.status === "läuft" || m.status === "wartet") && !ladend.some((u) => u.id === m.id)).forEach((m) => {
    zeilen.push(`<div class="lauf"><div>${esc(m.name)}</div><div class="balken-rahmen wandeln"><div style="width:${m.fortschritt || 0}%"></div></div>
      <div>${m.status === "läuft" ? "Umwandeln " + Math.round(m.fortschritt || 0) + " %" : "wartet"}</div></div>`);
  });
  $("#laufend").innerHTML = zeilen.join("");

  const such = $("#med-suche").value.toLowerCase();
  const liste = Object.values(A.medien).filter((m) => !such || m.name.toLowerCase().includes(such)).sort((a, b) => b.erstellt - a.erstellt);
  $("#med-leer").hidden = Object.keys(A.medien).length > 0;
  const schluessel = JSON.stringify(liste.map((m) => [m.id, m.name, m.status, m.vorschau, m.fehler]));
  // nur Gezeigtes bleibt markiert, damit nie etwas Unsichtbares gelöscht wird
  ML.sichtbar = liste.map((m) => m.id);
  const gezeigt = new Set(ML.sichtbar);
  ML.wahl.forEach((id) => { if (!gezeigt.has(id)) ML.wahl.delete(id); });
  const box = $("#medien");
  if (box.dataset.s === schluessel) return mlZeigen();
  box.dataset.s = schluessel;
  box.innerHTML = liste.map((m) => {
    const bild = m.vorschau ? `background-image:url('/medien/${m.vorschau}')` : "";
    const benutzt = Object.values(A.layouts).filter((l) => l.elemente.some((e) => e.medium === m.id) || l.hintergrund_bild === m.id).length;
    let info = m.status === "fertig" ? (m.typ === "pdf" ? `PDF · ${m.seiten} Seite${m.seiten === 1 ? "" : "n"} · ${mb(m.groesse_fertig || 0)}`
      : `${m.typ === "video" ? "Video " + dauerText(m.dauer) + " · " : ""}${m.breite}×${m.hoehe} · ${mb(m.groesse_fertig || 0)}`)
      : m.status === "fehler" ? `<span class="rot fehlertext" title="${esc(m.fehler)}">${esc(m.fehler || "Fehler")}</span>` : "wird umgewandelt …";
    return `<div class="medium" data-m="${m.id}">
      <div class="bild" style="${bild}"><span class="art">${m.typ === "video" ? "▶ Video" : m.typ === "pdf" ? "PDF" : "Bild"}</span><input type="checkbox" class="marke" title="Markieren" aria-label="${esc(m.name)} markieren"></div>
      <div class="info"><b title="${esc(m.datei_name || m.name)}">${esc(m.name)}</b>${info}<br><span class="hinweis">${benutzt ? "in " + benutzt + " Layout(s)" : "noch nicht benutzt"}</span></div>
      <div class="unten"><button class="zweit klein" data-a="ansehen">Ansehen</button><button class="zweit klein" data-a="umbenennen">Name</button>
        ${m.status === "fertig" && (m.typ === "bild" || m.typ === "video") ? '<button class="zweit klein" data-a="links" title="Bild um 90° nach links drehen">⟲ 90°</button><button class="zweit klein" data-a="rechts" title="Bild um 90° nach rechts drehen">90° ⟳</button>' : ""}
        ${m.status === "fehler" || m.status === "fertig" ? '<button class="zweit klein" data-a="neu" title="Neu umwandeln">↻</button>' : ""}
        <button class="gefahr klein" data-a="loeschen">Löschen</button></div></div>`;
  }).join("");
  $$("#medien [data-a]").forEach((b) => (b.onclick = async () => {
    const id = b.closest("[data-m]").dataset.m, m = A.medien[id];
    if (b.dataset.a === "ansehen") return ansehen(m);
    if (b.dataset.a === "umbenennen") { const n = prompt("Name:", m.name); if (n) { await api("/api/medien/umbenennen", { id, name: n }); laden(); } return; }
    if (b.dataset.a === "neu") { await api("/api/medien/neu_rechnen", { ids: [id] }); return laden(); }
    if (b.dataset.a === "links" || b.dataset.a === "rechts") {
      try { await api("/api/medien/drehen", { id, richtung: b.dataset.a }); } catch (e) { alert(e.message); }
      return laden();
    }
    mlFragen([id]);
  }));
  $$("#medien .bild").forEach((b) => (b.onclick = (ev) => mlKlick(b.closest("[data-m]").dataset.m, ev.shiftKey)));
  mlZeigen();
}
function mlKlick(id, umschalt) {
  const von = ML.sichtbar.indexOf(ML.anker), bis = ML.sichtbar.indexOf(id);
  if (umschalt && von >= 0) ML.sichtbar.slice(Math.min(von, bis), Math.max(von, bis) + 1).forEach((x) => ML.wahl.add(x));
  else if (!ML.wahl.delete(id)) ML.wahl.add(id);
  ML.anker = id;
  // der Haken stellt sich nach dem Klick selbst um, deshalb erst danach zeichnen
  setTimeout(mlZeigen);
}
function mlZeigen() {
  $$("#medien .medium").forEach((d) => { const an = ML.wahl.has(d.dataset.m); d.classList.toggle("an", an); $(".marke", d).checked = an; });
  const n = ML.wahl.size, s = ML.sichtbar.length;
  $("#med-leiste").hidden = !s;
  $("#med-leiste").style.top = $("header").offsetHeight + "px";   // bleibt beim Scrollen unter dem Kopf stehen
  $("#med-alle").disabled = n === s;
  $("#med-alle").textContent = $("#med-suche").value ? `Alle ${s} gefundenen markieren` : `Alle ${s} markieren`;
  $("#med-keine").disabled = $("#med-weg").disabled = !n;
  $("#med-weg").textContent = n ? `${n} markierte löschen` : "Markierte löschen";
}
$("#med-alle").onclick = () => { ML.sichtbar.forEach((id) => ML.wahl.add(id)); mlZeigen(); };
$("#med-keine").onclick = () => { ML.wahl.clear(); ML.anker = null; mlZeigen(); };
$("#med-weg").onclick = () => mlFragen([...ML.wahl]);
/* Eine einzige Rückfrage: nennt Anzahl und betroffene Layouts; Benutztes lässt sich dabei ausnehmen */
function mlFragen(ids) {
  ids = ids.filter((id) => A.medien[id]);
  if (!ids.length) return;
  const menge = new Set(ids), belegt = new Set(), layouts = [];
  Object.values(A.layouts).forEach((l) => {
    const drin = [...l.elemente.map((e) => e.medium), l.hintergrund_bild].filter((x) => menge.has(x));
    if (drin.length) { layouts.push(l.name); drin.forEach((x) => belegt.add(x)); }
  });
  ML.alle = ids; ML.frei = ids.filter((id) => !belegt.has(id));
  const eins = ids.length === 1, namen = layouts.slice(0, 8).join(", ") + (layouts.length > 8 ? ` und ${layouts.length - 8} weitere` : "");
  $("#ml-titel").textContent = eins ? `„${A.medien[ids[0]].name}“ endgültig löschen?` : `${ids.length} Dateien endgültig löschen?`;
  $("#ml-text").textContent = (belegt.size ? `${eins ? "Die Datei wird" : belegt.size === 1 ? "1 davon wird" : belegt.size + " davon werden"} benutzt in: ${namen}. Beim Löschen ${belegt.size === 1 ? "verschwindet sie" : "verschwinden sie"} auch aus diesen Layouts. ` : "") + "Das lässt sich nicht rückgängig machen.";
  $("#ml-frei").hidden = !belegt.size || !ML.frei.length;
  $("#ml-frei").textContent = ML.frei.length === 1 ? "Nur die unbenutzte löschen" : `Nur die ${ML.frei.length} unbenutzten löschen`;
  $("#ml-ok").textContent = eins ? "Löschen" : `Alle ${ids.length} löschen`;
  $("#ml-dlg").hidden = false; $("#ml-abbruch").focus();
}
async function mlLoeschen(ids, trotzdem) {
  $("#ml-dlg").hidden = true;
  try {
    const r = await api("/api/medien/loeschen", { ids, trotzdem });
    if (r.benutzt) alert(`Nichts gelöscht: Inzwischen werden Dateien davon benutzt in ${r.benutzt.join(", ")}. Bitte noch einmal versuchen.`);
    else {
      ids.forEach((id) => ML.wahl.delete(id));
      for (let i = ladend.length - 1; i >= 0; i--) if (ids.includes(ladend[i].id)) ladend.splice(i, 1);
    }
  } catch (e) { alert(e.message); }
  laden();
}
$("#ml-ok").onclick = () => mlLoeschen(ML.alle, true);
$("#ml-frei").onclick = () => mlLoeschen(ML.frei, false);
$("#ml-abbruch").onclick = () => { $("#ml-dlg").hidden = true; };
$("#ml-dlg").onclick = (e) => { if (e.target.id === "ml-dlg") $("#ml-dlg").hidden = true; };
$("#med-suche").oninput = () => upload();
function ansehen(m) {
  const f = $("#dlg-flaeche"); f.innerHTML = "";
  $("#dlg-titel").textContent = m.name;
  if (m.status === "fertig") {
    const el = document.createElement(m.typ === "video" ? "video" : "img");
    el.src = "/medien/" + (m.dateien.hd || m.dateien.sd || m.dateien.bild || m.dateien.s1);
    if (m.typ === "video") { el.controls = true; el.autoplay = true; }
    el.style.cssText = "width:100%;height:100%;object-fit:contain";
    f.appendChild(el);
  }
  $("#dlg-info").innerHTML = `Original: ${esc(m.datei_name)} (${mb(m.groesse)}${m.quelle ? ", " + m.quelle.breite + "×" + m.quelle.hoehe + (m.quelle.fps ? ", " + m.quelle.fps + " Bilder/s" : "") + ", " + esc(m.quelle.codec) : ""})` +
    (m.dateien ? " · Fassungen: " + Object.entries(m.dateien).map(([k, v]) => `<a href="/medien/${v}" target="_blank">${k}</a>`).join(", ") : "");
  $("#dialog").hidden = false;
}
$("#dlg-zu").onclick = () => { $("#dialog").hidden = true; $("#dlg-flaeche").innerHTML = ""; $("#dlg-flaeche").style.cssText = ""; $("#dlg-info").textContent = ""; clearTimeout(vorschauUhr); clearInterval(F.uhr); F.kid = null; };
$("#dialog").onclick = (e) => { if (e.target.id === "dialog") $("#dlg-zu").click(); };

const ablage = $("#ablage");
ablage.onclick = () => $("#dateiwahl").click();
$("#dateiwahl").onchange = (e) => { hochladen(Array.from(e.target.files)); e.target.value = ""; };
["dragenter", "dragover"].forEach((t) => ablage.addEventListener(t, (e) => { e.preventDefault(); ablage.classList.add("drueber"); }));
["dragleave", "drop"].forEach((t) => ablage.addEventListener(t, (e) => { e.preventDefault(); ablage.classList.remove("drueber"); }));
ablage.addEventListener("drop", (e) => { e.stopPropagation(); hochladen(Array.from(e.dataTransfer.files)); });
// Dateien, die neben das Feld fallen, nicht im Browser öffnen
window.addEventListener("dragover", (e) => e.preventDefault());
window.addEventListener("drop", (e) => { e.preventDefault(); if (reiter === "upload" && e.dataTransfer.files.length) hochladen(Array.from(e.dataTransfer.files)); });

let ladeKette = Promise.resolve();
function hochladen(dateien) {
  dateien.filter((f) => /^(image|video)\//.test(f.type) || /\.(mp4|mov|mkv|avi|m4v|webm|mpg|mpeg|ts|wmv|jpg|jpeg|png|webp|gif|bmp|heic|tif|tiff)$/i.test(f.name)).forEach((f) => {
    const u = { name: f.name, groesse: f.size, geladen: 0 };
    ladend.unshift(u);
    // nacheinander hochladen, dann ist die Leitung für jede Datei voll da
    ladeKette = ladeKette.then(() => new Promise((fertig) => {
      const x = new XMLHttpRequest();
      x.open("POST", "/api/hochladen?name=" + encodeURIComponent(f.name));
      x.upload.onprogress = (e) => { u.geladen = e.loaded; upload(); };
      x.onload = () => {
        try { const j = JSON.parse(x.responseText); if (x.status === 200) u.id = j.id; else u.fehler = j.fehler || "Fehler " + x.status; }
        catch (e) { u.fehler = "Fehler " + x.status; }
        laden(); fertig();
      };
      x.onerror = () => { u.fehler = "Verbindung abgebrochen"; upload(); fertig(); };
      x.send(f);
    }));
  });
  upload();
}

/* ================================================================ Layout-Editor */
const L = { id: null, lay: null, wahl: null, geaendert: false, f: 1 };
function layoutReiter(neu) {
  // Liste
  const liste = Object.values(A.layouts).sort((a, b) => a.name.localeCompare(b.name, "de"));
  if (neu && !L.lay) { if (liste.length) ladeLayout(liste[0].id); else neuesLayout(); }
  $("#lay-liste").innerHTML = liste.map((l) => `<div class="eintrag ${l.id === L.id ? "an" : ""}" data-l="${l.id}">${esc(l.name)}<small>${l.elemente.length}</small></div>`).join("") +
    (L.lay && !L.id ? `<div class="eintrag an">${esc(L.lay.name)} <small>neu</small></div>` : "");
  $$("#lay-liste [data-l]").forEach((e) => (e.onclick = () => {
    if (L.geaendert && !confirm("Ungespeicherte Änderungen verwerfen?")) return;
    ladeLayout(e.dataset.l);
  }));
  // Palette
  const such = $("#pal-suche").value.toLowerCase();
  const med = Object.values(A.medien).filter((m) => m.status === "fertig" && (!such || m.name.toLowerCase().includes(such))).sort((a, b) => b.erstellt - a.erstellt);
  const sch = JSON.stringify(med.map((m) => m.id));
  if ($("#palette").dataset.s !== sch) {
    $("#palette").dataset.s = sch;
    $("#palette").innerHTML = med.map((m) => `<div class="stueck" draggable="true" data-m="${m.id}" title="${esc(m.name)} – auf die Fläche ziehen oder doppelklicken" style="background-image:url('/medien/${m.vorschau}')"><span>${m.typ === "video" ? "▶ " : m.typ === "pdf" ? "PDF · " : ""}${esc(m.name)}</span></div>`).join("");
    $$("#palette .stueck").forEach((s) => {
      s.ondragstart = (e) => { e.dataTransfer.setData("text/x-medium", s.dataset.m); e.dataTransfer.effectAllowed = "copy"; };
      s.ondblclick = () => mediumEinfuegen(s.dataset.m, 50, 50);
    });
  }
  $("#pal-leer").hidden = med.length > 0;
  $("#pal-mehrfach").hidden = !(L.lay && L.lay.kollage);
  if (neu) flaecheAufbauen();
  else if (L.lay && L.lay.kollage) {   // Fortschritt des Kollage-Videos nachführen
    const info = $("#lay-info"), t = info.textContent.split(" · Video für")[0];
    info.textContent = t + " · " + kollageVideoText();
  }
}
$("#pal-suche").oninput = () => layoutReiter();
function ladeLayout(id) {
  L.id = id; L.lay = JSON.parse(JSON.stringify(A.layouts[id])); L.wahl = null; L.geaendert = false;
  layoutReiter(); flaecheAufbauen();
}
function neuesLayout(vorlage) {
  L.id = null; L.wahl = null; L.geaendert = !!vorlage;
  L.lay = vorlage ? JSON.parse(JSON.stringify(vorlage)) : { name: "Neues Layout", hintergrund: "#ffffff", elemente: [] };
  if (vorlage) { L.lay.name += " (Kopie)"; delete L.lay.id; L.lay.elemente.forEach((e) => (e.id = neueElementId())); }
  layoutReiter(); flaecheAufbauen();
  $("#lay-name").select();
}
$("#lay-neu").onclick = () => { if (L.geaendert && !confirm("Ungespeicherte Änderungen verwerfen?")) return; neuesLayout(); };
$("#lay-kopie").onclick = () => { if (L.lay) neuesLayout(L.lay); };
const neueElementId = () => "e" + Math.random().toString(36).slice(2, 9);
function geaendert() { L.geaendert = true; $("#lay-speichern").textContent = "Speichern *"; }

$("#lay-name").oninput = (e) => { L.lay.name = e.target.value; geaendert(); };
$("#lay-hg").oninput = (e) => { L.lay.hintergrund = e.target.value; geaendert(); flaecheAufbauen(); };
/* Mehr Teile, als ein Layout haben darf (Grenze wie im Server): Hinweis mit Knopf zum Verteilen */
const MAX_TEILE = 500;
const layAnzahl = () => { const n = L.lay.elemente.length, t = n - D.kollageFotos(L.lay).length; return Math.ceil((n - t) / Math.max(1, MAX_TEILE - t)); };
function layZuviel() {
  const n = L.lay.elemente.length, zu = n > MAX_TEILE;
  $("#lay-zuviel").hidden = !zu;
  if (!zu) return false;
  $("#lay-zuviel span").textContent = `Dieses Layout hat ${n} Teile, möglich sind höchstens ${MAX_TEILE}. ` +
    (L.lay.kollage ? `Es lässt sich auf ${layAnzahl()} Layouts verteilen, die Reihenfolge bleibt.` : "Bitte einige Teile entfernen.");
  $("#lay-verteilen").hidden = !L.lay.kollage;
  return true;
}
$("#lay-verteilen").onclick = async () => {
  const kn = $("#lay-verteilen"), benutzt = L.id ? Object.values(A.kampagnen).filter((k) => k.eintraege.some((e) => e.layout === L.id)).map((k) => "„" + k.name + "“") : [];
  const dazu = benutzt.length > 0 && confirm(`Dieses Layout läuft in ${benutzt.join(", ")}. Sollen die neuen Layouts dort direkt dahinter eingefügt werden?\n\nOK = einfügen, Abbrechen = nur die Layouts anlegen`);
  kn.disabled = true;
  try {
    const r = await api("/api/layout/verteilen", { layout: Object.assign({}, L.lay, { id: L.id }), kampagnen: dazu });
    L.geaendert = false;
    await laden(); ladeLayout(r.ids[0]);
    meldung($("#lay-auto"), `Auf ${r.ids.length} Layouts verteilt: „${A.layouts[r.ids[0]].name}“ bis „${A.layouts[r.ids[r.ids.length - 1]].name}“.` +
      (dazu ? " In der Kampagne laufen sie nacheinander." : " Im Reiter „Kampagne“ lassen sie sich hinzufügen."), "info");
  } catch (e) { alert(e.message); }
  finally { kn.disabled = false; }
};
$("#lay-speichern").onclick = async () => {
  if (layZuviel()) { $("#lay-zuviel").scrollIntoView({ block: "center" }); return; }
  try {
    const r = await api("/api/layout/speichern", { layout: Object.assign({}, L.lay, { id: L.id }) });
    L.id = r.id; L.geaendert = false; $("#lay-speichern").textContent = "Gespeichert ✓";
    setTimeout(() => ($("#lay-speichern").textContent = "Speichern"), 2000);
    await laden();
    L.lay.id = r.id;
  } catch (e) { alert(e.message); }
};
document.addEventListener("keydown", (e) => {
  if (reiter !== "layout") return;
  if ((e.ctrlKey || e.metaKey) && e.key === "s") { e.preventDefault(); $("#lay-speichern").click(); return; }
  if (!L.wahl || /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) return;
  const el = L.lay.elemente.find((x) => x.id === L.wahl);
  if (!el) return;
  const schritt = e.shiftKey ? 5 : 0.5;
  const d = { ArrowLeft: [-schritt, 0], ArrowRight: [schritt, 0], ArrowUp: [0, -schritt], ArrowDown: [0, schritt] }[e.key];
  if (d) { e.preventDefault(); el.x = runde(el.x + d[0]); el.y = runde(el.y + d[1]); geaendert(); flaecheAufbauen(); }
  if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); $("#e-weg").click(); }
  if (e.key === "Escape") { L.wahl = null; flaecheAufbauen(); }
});
const runde = (v) => Math.round(v * 10) / 10;

function flaecheAufbauen() {
  if (!L.lay || L.sammeln) return;   // sammeln: viele Teile auf einmal einfügen, danach einmal zeichnen
  if (!L.lay.format) L.lay.format = A.einstellungen.ausrichtung;
  const [W, H] = layLeinwand(L.lay);
  $$("#lay-format button").forEach((b) => b.classList.toggle("an", b.dataset.w === L.lay.format));
  $("#lay-hg-bild").innerHTML = bildOptionen(L.lay.hintergrund_bild, "– kein Bild –");
  bildWahl("#lay-hg-bild", "Hintergrundbild wählen");
  $("#lay-hg-anpassung").hidden = $("#lay-hg-hilfe").hidden = !L.lay.hintergrund_bild;
  $$("#lay-hg-anpassung button").forEach((b) => b.classList.toggle("an", b.dataset.w === (L.lay.hintergrund_anpassung || "fuellen")));
  $("#lay-hg-hilfe").textContent = ANPASSUNG_HILFE[L.lay.hintergrund_anpassung || "fuellen"];
  const f = $("#flaeche");
  f.classList.toggle("hoch", H > W);
  f.style.aspectRatio = W + "/" + H;
  $("#lay-name").value = L.lay.name;
  $("#lay-hg").value = L.lay.hintergrund || "#000000";
  $("#lay-speichern").textContent = L.geaendert ? "Speichern *" : "Speichern";
  const kampagnen = L.id ? Object.values(A.kampagnen).filter((k) => k.eintraege.some((e) => e.layout === L.id)).map((k) => k.name) : [];
  $("#lay-info").textContent = `Leinwand ${W} × ${H}` + (kampagnen.length ? " · benutzt in: " + kampagnen.join(", ") : "");
  // Fotokollage: Leiste oben, Fotostreifen unten; auf der Fläche nur das gewählte Foto
  const fotos = D.kollageFotos(L.lay);
  $("#lay-kollage").checked = !!L.lay.kollage;
  $("#lay-kollage-sek").value = L.lay.kollage_sek || 6;
  $("#lay-kollage-mehr").hidden = !L.lay.kollage;
  if (!$("#lay-uebergang").options.length) $("#lay-uebergang").innerHTML = Object.entries(D.UEBERGAENGE).map(([k, t]) => `<option value="${k}">${t}</option>`).join("");
  $("#lay-uebergang").value = L.lay.uebergang || "zufall";
  $("#lay-reihenfolge").value = L.lay.reihenfolge || "fest";
  const gew = fotos.findIndex((x) => x.id === L.wahl);
  if (gew >= 0) L.foto = gew;
  L.foto = Math.max(0, Math.min(fotos.length - 1, L.foto || 0));
  fotoStreifen(fotos);
  layZuviel();
  if (L.lay.kollage) {
    $("#lay-info").textContent += ` · Kollage: ${fotos.length} Teil${fotos.length === 1 ? "" : "e"}, eine Runde dauert ${dauerText(D.kollageDauer(L.lay, kDauer) || 0)}`;
    $("#lay-info").textContent += " · " + kollageVideoText();
  }
  f.innerHTML = "";
  const b = D.bauen(L.lay, W, H, medienUrl, { editor: true, foto: L.foto });
  f.appendChild(b);
  L.f = D.einpassen(b, f, W, H);
  L.buehne = b;
  $$(".tv-el", b).forEach((d, i) => {
    d.style.zIndex = i + 1;
    d.onpointerdown = (e) => ziehenStart(e, d.dataset.id, "bewegen");
    d.ondblclick = () => { const el = L.lay.elemente.find((x) => x.id === d.dataset.id); if (el && el.typ === "text") { $("#e-text").focus(); $("#e-text").select(); } };
    if (d.dataset.id === L.wahl) {
      d.classList.add("gewaehlt");
      ["nw", "ne", "sw", "se", "n", "s", "w", "e"].forEach((ecke) => {
        const g = document.createElement("div"); g.className = "griff";
        const gr = 18 / L.f;   // Griffe immer gleich groß auf dem Bildschirm
        g.style.width = g.style.height = gr + "px"; g.style.borderWidth = 2 / L.f + "px";
        g.style.left = ecke.includes("w") ? -gr / 2 + "px" : ecke.includes("e") ? "calc(100% - " + gr / 2 + "px)" : "calc(50% - " + gr / 2 + "px)";
        g.style.top = ecke.includes("n") ? -gr / 2 + "px" : ecke.includes("s") ? "calc(100% - " + gr / 2 + "px)" : "calc(50% - " + gr / 2 + "px)";
        g.style.cursor = ecke + "-resize";
        g.onpointerdown = (e) => { e.stopPropagation(); ziehenStart(e, d.dataset.id, ecke); };
        d.style.overflow = "visible";
        d.appendChild(g);
      });
    }
  });
  b.onpointerdown = (e) => { if (e.target === b) { L.wahl = null; flaecheAufbauen(); } };
  eigenschaften();
}
window.addEventListener("resize", () => { if (reiter === "layout" && L.buehne) { const [W, H] = layLeinwand(L.lay); L.f = D.einpassen(L.buehne, $("#flaeche"), W, H); } });
function kollageVideoText() {
  if (L.geaendert || !L.id) return "Video für die Bildschirme: wird nach dem Speichern berechnet";
  const k = (A.kollagen || {})[L.id];
  if (!k) return "Video für die Bildschirme: wartet";
  if (k.status === "fertig") return "Video für die Bildschirme: fertig ✓";
  if (k.status === "fehler") return "Video für die Bildschirme: Fehler – " + k.fehler;
  return `Video für die Bildschirme: wird berechnet … ${Math.round(k.fortschritt || 0)} %`;
}
function fotoStreifen(fotos) {
  const st = $("#lay-fotos");
  $("#pal-mehrfach").hidden = !L.lay.kollage;
  st.hidden = !L.lay.kollage;
  if (!L.lay.kollage) return;
  st.innerHTML = fotos.map((el, i) => {
    const m = A.medien[el.medium] || {};
    const bild = el.typ === "pdf" ? (m.klein || {})["s" + (el.seite || 1)] || m.vorschau : m.vorschau;
    return `<div class="foto ${i === L.foto ? "an" : ""}" draggable="true" data-i="${i}" title="${esc(m.name || "")} – anklicken zum Bearbeiten, ziehen zum Umsortieren" style="background-image:url('/medien/${bild || ""}')"><b>${el.typ === "video" ? "▶ " : ""}${i + 1}</b></div>`;
  }).join("") + `<div class="hinweis" style="margin:0 6px">${fotos.length ? "Reihenfolge: ziehen zum Umsortieren (▶ = Video, läuft in voller Länge)." : "Bilder, Videos oder PDF-Seiten von rechts auf die Fläche ziehen – jedes wird ein Teil der Kollage."}</div>`;
  // gewähltes Foto im Streifen sichtbar halten (nur der Streifen scrollt, nicht die Seite)
  const an = $(".foto.an", st);
  if (an && (an.offsetTop < st.scrollTop || an.offsetTop + an.offsetHeight > st.scrollTop + st.clientHeight)) st.scrollTop = an.offsetTop - st.clientHeight / 2;
  let von = null;
  $$(".foto", st).forEach((d) => {
    d.onclick = () => { L.foto = +d.dataset.i; L.wahl = fotos[L.foto].id; flaecheAufbauen(); };
    d.ondragstart = (e) => { von = +d.dataset.i; d.classList.add("ziehen"); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", "x"); };
    d.ondragend = () => d.classList.remove("ziehen");
    d.ondragover = (e) => e.preventDefault();
    d.ondrop = (e) => {
      e.preventDefault(); const nach = +d.dataset.i;
      if (von === null || von === nach) return;
      // Fotos untereinander umsortieren, Texte & Videos bleiben an ihrem Platz in der Ebenenfolge
      const plaetze = L.lay.elemente.map((x, i) => (D.istFoto(x) ? i : -1)).filter((i) => i >= 0);
      const reihe = plaetze.map((i) => L.lay.elemente[i]);
      const [x] = reihe.splice(von, 1); reihe.splice(nach, 0, x);
      plaetze.forEach((p, i) => (L.lay.elemente[p] = reihe[i]));
      L.foto = nach; L.wahl = x.id; geaendert(); flaecheAufbauen();
    };
  });
}
$("#lay-kollage").onchange = (e) => { L.lay.kollage = e.target.checked; if (!L.lay.kollage_sek) L.lay.kollage_sek = 6; if (!L.lay.uebergang) L.lay.uebergang = "zufall"; geaendert(); flaecheAufbauen(); };
$("#lay-kollage-sek").onchange = (e) => { L.lay.kollage_sek = Math.max(2, Math.min(600, Math.round(+e.target.value) || 6)); geaendert(); flaecheAufbauen(); };
$("#lay-uebergang").onchange = (e) => { L.lay.uebergang = e.target.value; geaendert(); };
$("#lay-reihenfolge").onchange = (e) => { L.lay.reihenfolge = e.target.value; geaendert(); flaecheAufbauen(); };
$$("#lay-format button").forEach((b) => (b.onclick = () => {
  if (L.lay.format === b.dataset.w) return;
  L.lay.format = b.dataset.w; geaendert(); flaecheAufbauen();
}));
$("#lay-hg-bild").onchange = (e) => { L.lay.hintergrund_bild = e.target.value; geaendert(); flaecheAufbauen(); };
$$("#lay-hg-anpassung button").forEach((b) => (b.onclick = () => { L.lay.hintergrund_anpassung = b.dataset.w; geaendert(); flaecheAufbauen(); }));

function ziehenStart(e, id, art) {
  e.preventDefault();
  const el = L.lay.elemente.find((x) => x.id === id);
  if (!el) return;
  if (L.wahl !== id) { L.wahl = id; flaecheAufbauen(); }
  const [W, H] = layLeinwand(L.lay);
  const start = { x: e.clientX, y: e.clientY, el: Object.assign({}, el) };
  const verh = start.el.b / start.el.h;
  const frei = (ev) => ev.shiftKey || el.typ === "text";
  let bewegt = false;
  const fang = (wert, ziele) => { for (const z of ziele) if (Math.abs(wert - z) < 1.2) return [z, z]; return [wert, null]; };
  const bewegen = (ev) => {
    const dx = (ev.clientX - start.x) / L.f / W * 100, dy = (ev.clientY - start.y) / L.f / H * 100;
    if (!bewegt && Math.abs(dx) + Math.abs(dy) < 0.3) return;
    bewegt = true;
    const s = start.el, linien = [];
    if (art === "bewegen") {
      let x = s.x + dx, y = s.y + dy, lx, ly;
      // an Rändern und Mitte einrasten (Alt = frei)
      if (!ev.altKey) {
        let r;
        [r, lx] = fang(x, [0, 50 - s.b / 2, 100 - s.b]); x = r;
        [r, ly] = fang(y, [0, 50 - s.h / 2, 100 - s.h]); y = r;
        if (lx != null) linien.push(["x", lx === 50 - s.b / 2 ? 50 : lx === 0 ? 0 : 100]);
        if (ly != null) linien.push(["y", ly === 50 - s.h / 2 ? 50 : ly === 0 ? 0 : 100]);
      }
      el.x = runde(x); el.y = runde(y);
    } else {
      let x1 = s.x, y1 = s.y, x2 = s.x + s.b, y2 = s.y + s.h;
      if (art.includes("w")) x1 = Math.min(x2 - 1, s.x + dx);
      if (art.includes("e")) x2 = Math.max(x1 + 1, s.x + s.b + dx);
      if (art.includes("n")) y1 = Math.min(y2 - 1, s.y + dy);
      if (art.includes("s")) y2 = Math.max(y1 + 1, s.y + s.h + dy);
      if (!frei(ev) && art.length === 2) {
        // Seitenverhältnis (in Bildpunkten) beibehalten
        const bPx = (x2 - x1) / 100 * W, hPx = bPx / (verh * W / H) * 1;
        const neuH = hPx / H * 100;
        if (art.includes("n")) y1 = y2 - neuH; else y2 = y1 + neuH;
      }
      if (!ev.altKey) {
        [x1] = fang(x1, [0, 50]); [x2] = fang(x2, [100, 50]); [y1] = fang(y1, [0, 50]); [y2] = fang(y2, [100, 50]);
      }
      el.x = runde(x1); el.y = runde(y1); el.b = runde(x2 - x1); el.h = runde(y2 - y1);
    }
    const d = L.buehne.querySelector(`[data-id="${id}"]`);
    d.style.left = el.x + "%"; d.style.top = el.y + "%"; d.style.width = el.b + "%"; d.style.height = el.h + "%";
    $$(".hilfslinie", L.buehne).forEach((x) => x.remove());
    linien.forEach(([ach, pos]) => {
      const l = document.createElement("div"); l.className = "hilfslinie";
      if (ach === "x") Object.assign(l.style, { left: pos + "%", top: 0, bottom: 0, width: 2 / L.f + "px" });
      else Object.assign(l.style, { top: pos + "%", left: 0, right: 0, height: 2 / L.f + "px" });
      L.buehne.appendChild(l);
    });
    eigenschaftenWerte(el);
  };
  const ende = () => {
    window.removeEventListener("pointermove", bewegen);
    window.removeEventListener("pointerup", ende);
    if (bewegt) { geaendert(); flaecheAufbauen(); }
  };
  window.addEventListener("pointermove", bewegen);
  window.addEventListener("pointerup", ende);
}

// Medien von der Palette auf die Fläche ziehen
$("#flaeche").addEventListener("dragover", (e) => { if (e.dataTransfer.types.includes("text/x-medium")) { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; } });
$("#flaeche").addEventListener("drop", (e) => {
  const mid = e.dataTransfer.getData("text/x-medium");
  if (!mid) return;
  e.preventDefault(); e.stopPropagation();
  const r = L.buehne.getBoundingClientRect();
  mediumEinfuegen(mid, (e.clientX - r.left) / r.width * 100, (e.clientY - r.top) / r.height * 100);
});
function mediumEinfuegen(mid, mx, my, seite) {
  const m = A.medien[mid];
  const [mb_, mh_] = m.typ === "pdf" && m.masse ? (m.masse[(seite || 1) - 1] || m.masse[0]) : [m.breite, m.hoehe];
  // erstes Bild/Video/PDF auf einem leeren Layout: Hoch- oder Querformat gleich passend zum Medium wählen
  if (mb_ && mh_ && !L.lay.elemente.some((x) => x.typ !== "text") && Math.abs(mb_ / mh_ - 1) > 0.08) {
    const fmt = mh_ > mb_ ? "hoch" : "quer";
    if ((L.lay.format || A.einstellungen.ausrichtung) !== fmt) {
      L.lay.format = fmt;
      meldung($("#lay-auto"), `Das Layout ist jetzt im ${fmt === "hoch" ? "Hochformat" : "Querformat"}, weil ${m.typ === "video" ? "das Video" : m.typ === "pdf" ? "die PDF-Seite" : "das Bild"} ${fmt === "hoch" ? "hochkant" : "quer"} ist. Mit „${fmt === "hoch" ? "▭ Quer" : "▯ Hoch"}“ oben lässt es sich zurückstellen.`, "info");
    }
  }
  const [W, H] = layLeinwand(L.lay);
  // Größe: so, dass das Medium knapp die halbe Fläche einnimmt, Seitenverhältnis wie im Original
  let bPx = W * 0.5, hPx = bPx * mh_ / mb_;
  if (hPx > H * 0.6) { hPx = H * 0.6; bPx = hPx * mb_ / mh_; }
  // füllt das Medium (fast) die Fläche aus? Dann gleich ganzflächig
  // in einer Fotokollage füllt jedes Foto die ganze Fläche (eingepasst, nichts wird abgeschnitten)
  const kollage = L.lay.kollage && (m.typ === "bild" || m.typ === "pdf" || m.typ === "video");
  const ganz = kollage || (!L.lay.elemente.length && Math.abs(mb_ / mh_ - W / H) < 0.05);
  const b = ganz ? 100 : runde(bPx / W * 100), h = ganz ? 100 : runde(hPx / H * 100);
  const el = { id: neueElementId(), typ: m.typ, medium: mid, x: ganz ? 0 : runde(Math.min(100 - b, Math.max(0, mx - b / 2))),
               y: ganz ? 0 : runde(Math.min(100 - h, Math.max(0, my - h / 2))), b, h, anpassung: "fuellen", ton: m.typ === "video" };
  if (m.typ === "pdf") { el.seite = seite || 1; el.anpassung = "einpassen"; }
  if (kollage) {
    el.anpassung = "einpassen";
    // hinter das letzte Foto einreihen, damit Texte obenauf bleiben
    let p = -1; L.lay.elemente.forEach((x, i) => { if (D.istFoto(x)) p = i; });
    L.lay.elemente.splice(p + 1, 0, el);
    L.foto = D.kollageFotos(L.lay).indexOf(el);
    L.wahl = el.id; geaendert(); flaecheAufbauen(); return;
  }
  L.lay.elemente.push(el); L.wahl = el.id; geaendert(); flaecheAufbauen();
}
/* Mehrfachauswahl für die Kollage: die Reihenfolge der Klicks wird die Reihenfolge der Teile */
// anker = zuletzt angeklickt (Umschalt+Klick markiert von dort bis hier), sichtbar = alle gezeigten Teile
const MW = { wahl: [], anker: null, sichtbar: [] };
/* Bilder, die „Alle Bilder übernehmen“ hinzufügt: alle gezeigten, die noch nicht in der Kollage sind */
function mwAlleBilder() {
  const drin = new Set(L.lay.elemente.map((e) => e.medium));
  return MW.sichtbar.filter((k) => (A.medien[k] || {}).typ === "bild" && !drin.has(k));
}
function mwZeichnen() {
  const such = $("#mw-suche").value.toLowerCase();
  const teile = [];
  Object.values(A.medien).filter((m) => m.status === "fertig" && (!such || m.name.toLowerCase().includes(such)))
    .sort((a, b) => b.erstellt - a.erstellt).forEach((m) => {
      if (m.typ === "pdf") for (let i = 1; i <= (m.seiten || 1); i++) teile.push({ k: m.id + "#" + i, bild: (m.klein || {})["s" + i] || m.vorschau, name: m.name + (m.seiten > 1 ? " · S. " + i : "") });
      else teile.push({ k: m.id, bild: m.vorschau, name: (m.typ === "video" ? "▶ " + dauerText(m.dauer) + " · " : "") + m.name });
    });
  MW.sichtbar = teile.map((t) => t.k);
  $("#mw-gitter").innerHTML = teile.map((t) => {
    const nr = MW.wahl.indexOf(t.k);
    return `<div class="mw ${nr >= 0 ? "an" : ""}" data-k="${esc(t.k)}" title="${esc(t.name)}" style="background-image:url('/medien/${t.bild || ""}')">${nr >= 0 ? `<b>${nr + 1}</b>` : ""}<span>${esc(t.name)}</span></div>`;
  }).join("") || '<p class="hinweis">Keine fertigen Medien gefunden.</p>';
  $$("#mw-gitter .mw").forEach((d) => (d.onclick = (ev) => {
    const k = d.dataset.k, von = MW.sichtbar.indexOf(MW.anker), bis = MW.sichtbar.indexOf(k);
    if (ev.shiftKey && von >= 0) {
      const bereich = MW.sichtbar.slice(Math.min(von, bis), Math.max(von, bis) + 1);
      if (bis < von) bereich.reverse();
      bereich.forEach((x) => { if (!MW.wahl.includes(x)) MW.wahl.push(x); });
    } else {
      const i = MW.wahl.indexOf(k);
      if (i >= 0) MW.wahl.splice(i, 1); else MW.wahl.push(k);
    }
    MW.anker = k;
    mwZeichnen();
  }));
  $("#mw-ok").disabled = !MW.wahl.length;
  $("#mw-ok").textContent = MW.wahl.length ? `${MW.wahl.length} hinzufügen` : "Hinzufügen";
  const n = mwAlleBilder().length;
  $("#mw-alle").disabled = !n;
  $("#mw-alle").textContent = !n ? "Alle Bilder übernehmen" : such ? `Alle ${n} gefundenen Bilder übernehmen` : `Alle ${n} Bilder übernehmen`;
}
$("#pal-mehrfach").onclick = () => { MW.wahl = []; MW.anker = null; $("#mw-suche").value = ""; mwZeichnen(); $("#mw-dlg").hidden = false; };
$("#mw-suche").oninput = mwZeichnen;
$("#mw-leeren").onclick = () => { MW.wahl = []; MW.anker = null; mwZeichnen(); };
$("#mw-abbruch").onclick = () => { $("#mw-dlg").hidden = true; };
$("#mw-dlg").onclick = (e) => { if (e.target.id === "mw-dlg") $("#mw-dlg").hidden = true; };
/* schon markierte Teile zuerst (in ihrer Reihenfolge), dann alle übrigen Bilder */
$("#mw-alle").onclick = () => { mwAlleBilder().forEach((k) => { if (!MW.wahl.includes(k)) MW.wahl.push(k); }); $("#mw-ok").onclick(); };
$("#mw-ok").onclick = () => {
  L.sammeln = true;
  try { MW.wahl.forEach((k) => { const [mid, seite] = k.split("#"); if (A.medien[mid]) mediumEinfuegen(mid, 50, 50, seite ? +seite : 1); }); }
  finally { L.sammeln = false; }
  flaecheAufbauen();
  $("#mw-dlg").hidden = true; MW.wahl = [];
};
$("#lay-text").onclick = () => {
  const el = { id: neueElementId(), typ: "text", text: "Ihr Text", x: 10, y: 40, b: 80, h: 20, schrift: 8, farbe: L.lay.hintergrund === "#ffffff" ? "#c8102e" : "#ffffff", fett: true, ausrichtung: "center" };
  L.lay.elemente.push(el); L.wahl = el.id; geaendert(); flaecheAufbauen();
  $("#e-text").focus(); $("#e-text").select();
};

function eigenschaften() {
  const el = L.lay && L.lay.elemente.find((x) => x.id === L.wahl);
  $("#eig-layout").hidden = !!el; $("#eig-element").hidden = !el;
  if (!el) { $("#eig-titel").textContent = "Layout"; return; }
  const med = A.medien[el.medium] || {};
  $("#eig-titel").textContent = el.typ === "text" ? "Text" : (el.typ === "video" ? "Video: " : el.typ === "pdf" ? "PDF: " : "Bild: ") + (med.name || "?");
  $("#eig-text").hidden = el.typ !== "text"; $("#eig-medium").hidden = el.typ === "text"; $("#e-ton-feld").hidden = el.typ !== "video";
  $("#e-seite-feld").hidden = el.typ !== "pdf";
  if (el.typ === "pdf") {
    const n = med.seiten || 1, nr = el.seite || 1;
    $("#e-seite").max = n; if (document.activeElement !== $("#e-seite")) $("#e-seite").value = nr;
    $("#e-seite-von").textContent = "von " + n;
    const sch = el.medium + "|" + nr;
    if ($("#e-seiten").dataset.s !== sch) {
      $("#e-seiten").dataset.s = sch;
      $("#e-seiten").innerHTML = Array.from({ length: n }, (_, i) => `<img src="/medien/${(med.klein || {})["s" + (i + 1)] || ""}" data-s="${i + 1}" class="${i + 1 === nr ? "an" : ""}" title="Seite ${i + 1}" alt="${i + 1}">`).join("");
      $$("#e-seiten img").forEach((i) => (i.onclick = () => seiteWaehlen(+i.dataset.s)));
      const an = $("#e-seiten img.an"); if (an) an.scrollIntoView({ block: "nearest", inline: "center" });
    }
  }
  $("#e-ausschnitt-feld").hidden = el.typ === "text" || el.typ === "video";
  $("#e-ausschnitt-weg").hidden = !el.ausschnitt;
  $("#e-anpassung-hilfe").textContent = ANPASSUNG_HILFE[el.anpassung || "fuellen"];
  if (document.activeElement !== $("#e-text")) $("#e-text").value = el.text || "";
  $("#e-schrift").value = el.schrift || 6; $("#e-schrift-wert").textContent = Math.round((el.schrift || 6) / 100 * layLeinwand(L.lay)[1]) + " px";
  $("#e-farbe").value = el.farbe || "#ffffff"; $("#e-schriftart").value = el.schriftart || "standard";
  $("#e-fett").checked = !!el.fett; $("#e-kursiv").checked = !!el.kursiv;
  $$("#e-ausr button").forEach((b) => b.classList.toggle("an", b.dataset.w === (el.ausrichtung || "center")));
  $$("#e-senk button").forEach((b) => b.classList.toggle("an", b.dataset.w === (el.senkrecht || "mitte")));
  $$("#e-anpassung button").forEach((b) => b.classList.toggle("an", b.dataset.w === (el.anpassung || "fuellen")));
  $("#e-ton").checked = !!el.ton;
  $("#e-hg-an").checked = !!el.hg; $("#e-hg").value = el.hg || "#c8102e";
  $("#e-deck").value = el.deckkraft == null ? 100 : el.deckkraft; $("#e-deck-wert").textContent = (el.deckkraft == null ? 100 : el.deckkraft) + " %";
  $("#e-rund").value = el.rund || 0;
  eigenschaftenWerte(el);
}
function eigenschaftenWerte(el) { ["x", "y", "b", "h"].forEach((k) => { if (document.activeElement !== $("#e-" + k)) $("#e-" + k).value = el[k]; }); }
function aendern(fn, neuZeichnen = true) {
  const el = L.lay.elemente.find((x) => x.id === L.wahl);
  if (!el) return;
  fn(el); geaendert();
  if (neuZeichnen) flaecheAufbauen();
}
$("#e-text").oninput = (e) => aendern((el) => (el.text = e.target.value));
$("#e-schrift").oninput = (e) => aendern((el) => (el.schrift = +e.target.value));
$("#e-farbe").oninput = (e) => aendern((el) => (el.farbe = e.target.value));
$("#e-schriftart").onchange = (e) => aendern((el) => (el.schriftart = e.target.value));
$("#e-fett").onchange = (e) => aendern((el) => (el.fett = e.target.checked));
$("#e-kursiv").onchange = (e) => aendern((el) => (el.kursiv = e.target.checked));
$$("#e-ausr button").forEach((b) => (b.onclick = () => aendern((el) => (el.ausrichtung = b.dataset.w))));
$$("#e-senk button").forEach((b) => (b.onclick = () => aendern((el) => (el.senkrecht = b.dataset.w))));
$$("#e-anpassung button").forEach((b) => (b.onclick = () => aendern((el) => (el.anpassung = b.dataset.w))));
$("#e-ton").onchange = (e) => aendern((el) => (el.ton = e.target.checked));
$("#e-hg-an").onchange = (e) => aendern((el) => (el.hg = e.target.checked ? $("#e-hg").value : ""));
$("#e-hg").oninput = (e) => aendern((el) => { el.hg = e.target.value; $("#e-hg-an").checked = true; });
$("#e-deck").oninput = (e) => aendern((el) => (el.deckkraft = +e.target.value));
$("#e-rund").oninput = (e) => aendern((el) => (el.rund = +e.target.value));
["x", "y", "b", "h"].forEach((k) => ($("#e-" + k).onchange = (e) => aendern((el) => (el[k] = runde(+e.target.value)))));
$("#e-ganz").onclick = () => aendern((el) => Object.assign(el, { x: 0, y: 0, b: 100, h: 100 }));
$("#e-mitte").onclick = () => aendern((el) => Object.assign(el, { x: runde(50 - el.b / 2), y: runde(50 - el.h / 2) }));
$("#e-vor").onclick = () => aendern(() => { const i = L.lay.elemente.findIndex((x) => x.id === L.wahl); const [e] = L.lay.elemente.splice(i, 1); L.lay.elemente.push(e); });
$("#e-zurueck").onclick = () => aendern(() => { const i = L.lay.elemente.findIndex((x) => x.id === L.wahl); const [e] = L.lay.elemente.splice(i, 1); L.lay.elemente.unshift(e); });
$("#e-dupl").onclick = () => aendern((el) => { const k = Object.assign({}, el, { id: neueElementId(), x: runde(el.x + 2), y: runde(el.y + 2) }); L.lay.elemente.push(k); L.wahl = k.id; });
$("#e-weg").onclick = () => aendern(() => { L.lay.elemente = L.lay.elemente.filter((x) => x.id !== L.wahl); L.wahl = null; });
function seiteWaehlen(nr) {
  aendern((el) => {
    const n = (A.medien[el.medium] || {}).seiten || 1;
    nr = Math.max(1, Math.min(n, nr || 1));
    if (nr !== el.seite) { el.seite = nr; delete el.ausschnitt; }
  });
}
$("#e-seite").onchange = (e) => seiteWaehlen(+e.target.value);
$("#e-seite-zurueck").onclick = () => { const el = L.lay.elemente.find((x) => x.id === L.wahl); if (el) seiteWaehlen((el.seite || 1) - 1); };
$("#e-seite-vor").onclick = () => { const el = L.lay.elemente.find((x) => x.id === L.wahl); if (el) seiteWaehlen((el.seite || 1) + 1); };
$("#e-ausschnitt-weg").onclick = () => aendern((el) => { delete el.ausschnitt; });
$("#e-ausschnitt").onclick = () => { const el = L.lay.elemente.find((x) => x.id === L.wahl); if (el) ausschnittWaehlen(el); };

/* Ausschnitt-Werkzeug: Rahmen über dem ganzen Bild bzw. der PDF-Seite verschieben/aufziehen.
   Ergebnis in Prozent des Originals; v = Seitenverhältnis des Ausschnitts in Bildpunkten. */
function ausschnittWaehlen(el) {
  const url = medienUrl(D.schluessel(el)); if (!url) return;
  const [W, H] = layLeinwand(L.lay);
  const rahmenV = (el.b / 100 * W) / (el.h / 100 * H);   // Seitenverhältnis des Elements
  const img = $("#as-bild"), r = $("#as-rahmen");
  let a = el.ausschnitt ? Object.assign({}, el.ausschnitt) : null, bv = 1;
  const zeichnen = () => { Object.assign(r.style, { left: a.x + "%", top: a.y + "%", width: a.b + "%", height: a.h + "%" }); };
  const ganz = () => {
    // größtmöglicher Ausschnitt mit dem Seitenverhältnis des Rahmens, mittig
    if ($("#as-fest").checked) {
      let b = 100, h = 100 * bv / rahmenV;
      if (h > 100) { h = 100; b = 100 * rahmenV / bv; }
      a = { x: (100 - b) / 2, y: (100 - h) / 2, b, h };
    } else a = { x: 0, y: 0, b: 100, h: 100 };
    zeichnen();
  };
  img.onload = () => { bv = img.naturalWidth / img.naturalHeight; if (!a) ganz(); else zeichnen(); };
  img.src = url;
  $("#as-dlg").hidden = false;
  $("#as-ganz").onclick = ganz;
  $("#as-fest").onchange = () => { if ($("#as-fest").checked) { const mx = a.x + a.b / 2, my = a.y + a.h / 2; let b = a.b, h = b * bv / rahmenV; if (h > 100) { h = 100; b = h * rahmenV / bv; } a = { x: Math.max(0, Math.min(100 - b, mx - b / 2)), y: Math.max(0, Math.min(100 - h, my - h / 2)), b, h }; zeichnen(); } };
  $("#as-abbruch").onclick = () => { $("#as-dlg").hidden = true; };
  $("#as-ok").onclick = () => {
    $("#as-dlg").hidden = true;
    const rd = (v) => Math.round(v * 100) / 100;
    aendern((x) => {
      if (a.x < 0.2 && a.y < 0.2 && a.b > 99.6 && a.h > 99.6) { delete x.ausschnitt; return; }
      x.ausschnitt = { x: rd(a.x), y: rd(a.y), b: rd(a.b), h: rd(a.h), v: Math.round(a.b / a.h * bv * 10000) / 10000 };
      // ohne festes Seitenverhältnis: Rahmen auf der Fläche an den Ausschnitt anpassen (Breite bleibt)
      if (!$("#as-fest").checked) x.h = runde(Math.min(100 - x.y, (x.b / 100 * W) / x.ausschnitt.v / H * 100));
    });
  };
  const start = (e, art) => {
    e.preventDefault(); e.stopPropagation();
    const box = img.getBoundingClientRect(), s = Object.assign({}, a), x0 = e.clientX, y0 = e.clientY;
    const fest = $("#as-fest").checked;
    const zug = (ev) => {
      const dx = (ev.clientX - x0) / box.width * 100, dy = (ev.clientY - y0) / box.height * 100;
      if (art === "bewegen") {
        a.x = Math.max(0, Math.min(100 - s.b, s.x + dx)); a.y = Math.max(0, Math.min(100 - s.h, s.y + dy));
      } else {
        let x1 = s.x, y1 = s.y, x2 = s.x + s.b, y2 = s.y + s.h;
        if (art.includes("w")) x1 = Math.max(0, Math.min(x2 - 2, s.x + dx));
        if (art.includes("e")) x2 = Math.min(100, Math.max(x1 + 2, s.x + s.b + dx));
        if (art.includes("n")) y1 = Math.max(0, Math.min(y2 - 2, s.y + dy));
        if (art.includes("s")) y2 = Math.min(100, Math.max(y1 + 2, s.y + s.h + dy));
        if (fest) {   // Höhe aus der Breite, Seitenverhältnis des Rahmens halten
          let h = (x2 - x1) * bv / rahmenV;
          if (art.includes("n")) { y1 = y2 - h; if (y1 < 0) { y1 = 0; h = y2; } } else { y2 = y1 + h; if (y2 > 100) { y2 = 100; h = 100 - y1; } }
          const b = h * rahmenV / bv;
          if (art.includes("w")) x1 = x2 - b; else x2 = x1 + b;
        }
        a = { x: x1, y: y1, b: x2 - x1, h: y2 - y1 };
      }
      zeichnen();
    };
    const los = () => { window.removeEventListener("pointermove", zug); window.removeEventListener("pointerup", los); };
    window.addEventListener("pointermove", zug); window.addEventListener("pointerup", los);
  };
  r.onpointerdown = (e) => start(e, "bewegen");
  $$(".griff", r).forEach((g) => (g.onpointerdown = (e) => start(e, g.dataset.g)));
}
const kDauer = (id) => String(id).startsWith("kollage:")
  ? (Object.values(A.kollagen || {}).find((x) => "kollage:" + x.schluessel === id) || {}).dauer
  : (A.medien[id] || {}).dauer;
function mitKollageVideo(lay, lid) {
  const k = lid && A.kollagen && A.kollagen[lid];
  return lay && lay.kollage && k && k.status === "fertig" ? Object.assign({}, lay, { kollage_video: "kollage:" + k.schluessel }) : lay;
}
$("#lay-vorschau").onclick = () => vorschau([{ layout: L.geaendert ? L.lay : mitKollageVideo(L.lay, L.id), dauer: 3600 }], L.lay.name);

/* Vorschau: spielt eine Folge von Layouts im Fenster ab – genau wie der Fernseher */
let vorschauUhr = null;
function vorschau(folge, titel) {
  const f = $("#dlg-flaeche");
  F.kid = null;
  $("#dlg-titel").textContent = "Vorschau: " + titel;
  $("#dialog").hidden = false;
  let i = 0;
  const weiter = () => {
    clearTimeout(vorschauUhr);
    if (!folge.length || $("#dialog").hidden) return;
    const e = folge[i % folge.length];
    const [W, H] = layLeinwand(e.layout);
    f.style.cssText = "";
    f.style.aspectRatio = W + "/" + H;
    f.style.maxHeight = "78vh"; f.style.width = H > W ? "auto" : "100%"; f.style.height = H > W ? "78vh" : "auto"; f.style.margin = "0 auto";
    f.innerHTML = "";
    const b = D.bauen(e.layout, W, H, medienUrl, { ton: true, schleife: !e.video_ende });
    f.appendChild(b); D.einpassen(b, f, W, H);
    D.kollageStarten(b, e.layout);
    // ausgeblendete Teile einer Kollage startet der Fotowechsel selbst (sonst laufen alle Videos
    // gleichzeitig los, mit Ton durcheinander, und sind schon durch, wenn sie dran sind)
    const videos = $$("video", b).filter((v) => !v.closest(".tv-foto") || v.closest(".tv-foto").style.display !== "none");
    // Browser spielen Videos mit Ton oft erst nach einem Klick ab -> dann stumm starten
    videos.forEach((v) => { v.autoplay = true; const p = v.play(); if (p) p.catch(() => { v.muted = true; v.play().catch(() => {}); }); });
    $("#dlg-info").textContent = folge.length > 1 ? `${(i % folge.length) + 1} / ${folge.length}: ${e.layout.name} (${e.video_ende ? "bis Videoende" : e.dauer + " s"})` : "";
    i++;
    if (e.video_ende && videos.length) videos[0].onended = weiter;
    else if (folge.length > 1) vorschauUhr = setTimeout(weiter, (D.kollageDauer(e.layout, kDauer) || e.dauer) * 1000);
  };
  weiter();
}

/* ================================================================ Kampagnen */
const K = { offen: null, form: null };
const TAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"];
function kpZustand(k) {
  if (k.aktiv === false) return ["aus", "abgeschaltet"];
  const jetzt = new Date();
  if (k.start && new Date(k.start) > jetzt) return ["geplant", "geplant"];
  if (!k.ohne_ende && k.ende && new Date(k.ende) <= jetzt) return ["vorbei", "abgelaufen"];
  return ["laeuft", D.aktiv(Object.assign({}, k, { ende: k.ohne_ende ? null : k.ende }), jetzt) ? "läuft" : "läuft (gerade Pause)"];
}
function kampagneReiter(neu) {
  // Sendeleiste
  const g = A.gesendet;
  const leiste = $("#sende-leiste");
  leiste.classList.toggle("gleich", !A.ungesendet);
  const naechste = new Date(); naechste.setHours(naechste.getHours() + 1, 0, 0, 0);
  $("#sende-text").innerHTML = A.ungesendet
    ? `<b>Es gibt Änderungen, die die Bildschirme noch nicht haben.</b><br><span class="hinweis">${A.einstellungen.senden_stuendlich ? "Werden automatisch um " + naechste.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" }) + " Uhr gesendet – oder jetzt sofort." : "Automatisches Senden ist ausgeschaltet."}</span>`
    : `<b>Alle Bildschirme sind auf dem neuesten Stand.</b><br><span class="hinweis">Zuletzt gesendet: ${zeitText(g.zeit)}</span>`;
  // Liste
  const liste = Object.values(A.kampagnen).sort((a, b) => (a.start || "").localeCompare(b.start || ""));
  if (neu && !K.form) { if (K.offen && A.kampagnen[K.offen]) kpLaden(K.offen); else if (liste.length) kpLaden(liste[0].id); else kpNeu(); }
  $("#kp-liste").innerHTML = liste.map((k) => {
    const [kl, tx] = kpZustand(k);
    const ziele = zielKlienten(k);
    return `<div class="kp-karte ${k.id === K.offen ? "an" : ""}" data-k="${k.id}"><div class="name">${esc(k.name)}<span class="marke ${kl}">${tx}</span></div>
      <div class="zeit">Priorität ${k.prioritaet || 3}${k.endlos === false ? " · einmal je Durchlauf" : " · endlos"}</div>
      <div class="zeit">${k.start ? new Date(k.start).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" }) : ""} – ${k.ohne_ende ? "ohne Ende" : k.ende ? new Date(k.ende).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" }) : "?"}</div>
      <div class="zeit">${k.eintraege.length} Layout(s) · ${(k.ziele && k.ziele.alle ? "alle Bildschirme " : "") + ziele.map((z) => `<span class="punkt" style="background:${z.farbe}" title="${esc(z.name)}"></span>`).join(" ") || "kein Bildschirm"}</div></div>`;
  }).join("") || '<p class="hinweis">Noch keine Kampagne.</p>' + (K.form && !K.form.id ? "" : "");
  $$("#kp-liste [data-k]").forEach((e) => (e.onclick = () => kpLaden(e.dataset.k)));
  if (neu) kpFormular();
  else kpZieleZeichnen(false);
}
function kpLaden(id) { K.offen = id; K.form = JSON.parse(JSON.stringify(A.kampagnen[id])); kampagneReiter(); kpFormular(); }
function kpNeu() {
  const s = new Date(); s.setMinutes(0, 0, 0);
  const e = new Date(s); e.setDate(e.getDate() + 28);
  K.offen = null;
  K.form = { name: "", aktiv: true, prioritaet: 3, endlos: true, eintraege: [], start: lokal(s), ende: lokal(e), ohne_ende: false, tage: null, von: "", bis: "",
             ziele: { alle: Object.keys(A.klienten).length <= 1, klienten: [], gruppen: [] } };
  kampagneReiter(); kpFormular(); $("#kp-name").focus();
}
$("#kp-neu").onclick = kpNeu;
function kpFormular() {
  const k = K.form; if (!k) return;
  $("#kp-name").value = k.name; $("#kp-aktiv").checked = k.aktiv !== false;
  $("#kp-prio").value = String(k.prioritaet || 3); $("#kp-endlos").checked = k.endlos !== false;
  $("#kp-start").value = k.start || ""; $("#kp-ende").value = k.ende || ""; $("#kp-ohne-ende").checked = !!k.ohne_ende;
  $("#kp-ende").disabled = !!k.ohne_ende;
  $("#kp-von").value = k.von || ""; $("#kp-bis").value = k.bis || "";
  $("#kp-zeiten-det").open = !!((k.tage && k.tage.length) || k.von || k.bis);
  $("#kp-tage").innerHTML = TAGE.map((t, i) => `<label class="${k.tage && k.tage.includes(i) ? "an" : ""}"><input type="checkbox" value="${i}" ${k.tage && k.tage.includes(i) ? "checked" : ""}>${t}</label>`).join("");
  $$("#kp-tage input").forEach((c) => (c.onchange = () => {
    c.parentElement.classList.toggle("an", c.checked);
    k.tage = $$("#kp-tage input").filter((x) => x.checked).map((x) => +x.value);
  }));
  kpVorrat();
  $("#kp-loeschen").hidden = !k.id;
  kpFolge();
  kpZieleZeichnen(true);
}
function layoutHatVideo(l) { return l && !l.kollage && l.elemente.some((e) => e.typ === "video" && A.medien[e.medium]); }
function layoutVideoDauer(l) { let d = 0; (l ? l.elemente : []).forEach((e) => { const m = A.medien[e.medium]; if (e.typ === "video" && m) d = Math.max(d, m.dauer || 0); }); return d; }
function kpFolge() {
  const k = K.form, box = $("#kp-folge");
  box.innerHTML = k.eintraege.map((e, i) => {
    const l = A.layouts[e.layout];
    const vid = layoutHatVideo(l);
    return `<div class="zeile" draggable="true" data-i="${i}"><div class="griffel" title="ziehen zum Umsortieren">⋮⋮</div>
      <div class="mini" data-mini="${e.layout}"></div>
      <div><b>${esc(l ? l.name : "(gelöscht)")}</b></div>
      <div class="knoepfe" style="flex-wrap:nowrap">${D.kollageDauer(l) ? `<span title="Eine Kollage zeigt jedes Foto und Video einmal. Die Sekunden je Foto stellst du im Layout ein.">Kollage: ${D.kollageFotos(l).length} Teile = ${dauerText(D.kollageDauer(mitKollageVideo(l, e.layout), kDauer))}</span>` : `<input type="number" min="1" value="${e.dauer}" data-dauer="${i}" ${e.video_ende ? "disabled" : ""}> s`}</div>
      <div>${vid ? `<label class="haken"><input type="checkbox" data-vende="${i}" ${e.video_ende ? "checked" : ""}> bis Videoende (${dauerText(layoutVideoDauer(l))})</label>` : ""}</div>
      <button class="gefahr klein" data-weg="${i}" title="entfernen">✕</button></div>`;
  }).join("") || '<div class="hinweis" style="padding:10px">Noch keine Layouts. Unten im Vorrat doppelklicken oder markieren und „Hinzufügen“.</div>';
  // kleine Vorschaubilder
  $$(".mini", box).forEach((m) => {
    const l = A.layouts[m.dataset.mini]; if (!l) return;
    const [W, H] = layLeinwand(l);
    const b = D.bauen(l, W, H, medienUrl, { editor: true });
    m.appendChild(b); D.einpassen(b, m, W, H);
  });
  $$("[data-dauer]", box).forEach((x) => (x.onchange = () => { k.eintraege[+x.dataset.dauer].dauer = Math.max(1, +x.value || 10); kpGesamt(); }));
  $$("[data-vende]", box).forEach((x) => (x.onchange = () => { k.eintraege[+x.dataset.vende].video_ende = x.checked; kpFolge(); }));
  $$("[data-weg]", box).forEach((x) => (x.onclick = () => { k.eintraege.splice(+x.dataset.weg, 1); kpFolge(); kpVorrat(); }));
  // Umsortieren per Ziehen
  let von = null;
  $$(".zeile", box).forEach((z) => {
    z.ondragstart = (e) => { von = +z.dataset.i; z.classList.add("ziehen"); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", "x"); };
    z.ondragend = () => z.classList.remove("ziehen");
    z.ondragover = (e) => { e.preventDefault(); };
    z.ondrop = (e) => { e.preventDefault(); const nach = +z.dataset.i; if (von === null || von === nach) return; const [x] = k.eintraege.splice(von, 1); k.eintraege.splice(nach, 0, x); kpFolge(); };
  });
  kpGesamt();
}
function kpFormatWarnung(k) {
  const std = A.einstellungen.ausrichtung;
  const ziele = zielKlienten(k);
  const probleme = [];
  k.eintraege.forEach((e) => {
    const l = A.layouts[e.layout]; if (!l) return;
    const fmt = l.format || std;
    const andere = ziele.filter((c) => (c.ausrichtung || std) !== fmt).map((c) => c.name);
    if (andere.length) probleme.push(`„${l.name}“ ist im ${fmt === "hoch" ? "Hoch" : "Quer"}format, ${andere.join(", ")} aber nicht.`);
  });
  return probleme.join("\n");
}
function kpGesamt() {
  const s = K.form.eintraege.reduce((n, e) => n + (e.video_ende ? layoutVideoDauer(A.layouts[e.layout]) : D.kollageDauer(mitKollageVideo(A.layouts[e.layout], e.layout), kDauer) || e.dauer), 0);
  $("#kp-gesamt").textContent = K.form.eintraege.length ? "Ein Durchlauf dauert " + dauerText(s) + (K.form.endlos !== false ? ", danach beginnt die Folge von vorn." : ", danach ist die nächste Priorität dran.") : "";
}
/* Vorrat: alle Layouts als Miniaturen; Doppelklick oder Markieren + „Hinzufügen“ */
K.markiert = null;
function kpVorrat() {
  const art = $("#kp-sort").value;
  const liste = Object.values(A.layouts).sort((a, b) => art === "name" ? a.name.localeCompare(b.name, "de")
    : art === "neu" ? (b.erstellt || 0) - (a.erstellt || 0) || a.name.localeCompare(b.name, "de")
    : (a.erstellt || 0) - (b.erstellt || 0) || a.name.localeCompare(b.name, "de"));
  if (K.markiert && !A.layouts[K.markiert]) K.markiert = null;
  const box = $("#kp-minis");
  box.innerHTML = liste.map((l) => {
    const n = K.form ? K.form.eintraege.filter((e) => e.layout === l.id).length : 0;
    const hoch = (l.format || A.einstellungen.ausrichtung) === "hoch";
    return `<div class="km ${l.id === K.markiert ? "an" : ""}" data-l="${l.id}" title="${esc(l.name)}">
      <div class="bild ${hoch ? "hoch" : ""}" data-mini="${l.id}"></div>
      <div class="name">${esc(l.name)}<small>${l.erstellt ? "erstellt " + new Date(l.erstellt * 1000).toLocaleDateString("de-DE") : "&nbsp;"}${n ? " · schon " + n + "× drin" : ""}${l.kollage ? " · Kollage" : ""}</small></div></div>`;
  }).join("") || '<p class="hinweis">Noch keine Layouts – erst im Reiter „Layouts“ eines anlegen.</p>';
  $$(".km", box).forEach((d) => {
    const l = A.layouts[d.dataset.l], m = $(".bild", d);
    const [W, H] = layLeinwand(l);
    const b = D.bauen(l, W, H, medienUrl, { editor: true });
    m.appendChild(b); D.einpassen(b, m, W, H);
    d.onclick = () => { K.markiert = d.dataset.l; $$(".km", box).forEach((x) => x.classList.toggle("an", x === d)); $("#kp-layout-dazu").disabled = false; };
    d.ondblclick = () => { K.markiert = d.dataset.l; kpLayoutDazu(d.dataset.l); };
  });
  $("#kp-layout-dazu").disabled = !K.markiert;
}
$("#kp-sort").onchange = kpVorrat;
function kpLayoutDazu(id) {
  const l = A.layouts[id]; if (!l || !K.form) return;
  const vid = layoutHatVideo(l);
  K.form.eintraege.push({ layout: id, dauer: vid ? Math.ceil(layoutVideoDauer(l)) || A.einstellungen.standard_dauer : A.einstellungen.standard_dauer, video_ende: vid });
  kpFolge(); kpVorrat();
}
$("#kp-layout-dazu").onclick = () => { if (K.markiert) kpLayoutDazu(K.markiert); };
function kpZieleZeichnen(neu) {
  const k = K.form; if (!k) return;
  const z = k.ziele = k.ziele || { klienten: [], gruppen: [] };
  const sch = JSON.stringify([klientenSortiert().map((x) => [x.id, x.name, x.farbe, x.online]), Object.values(A.gruppen)]);
  if (!neu && $("#kp-ziele-klienten").dataset.s === sch) return;
  $("#kp-ziele-klienten").dataset.s = sch;
  $("#kp-alle").checked = !!z.alle;
  $("#kp-ziele-gruppen").innerHTML = Object.values(A.gruppen).map((g) => `<label class="haken"><input type="checkbox" data-zg="${g.id}" ${z.gruppen.includes(g.id) ? "checked" : ""} ${z.alle ? "disabled" : ""}> Gruppe <b>${esc(g.name)}</b></label>`).join("");
  $("#kp-ziele-klienten").innerHTML = klientenSortiert().map((c) => `<label class="haken"><input type="checkbox" data-zk="${c.id}" ${z.klienten.includes(c.id) ? "checked" : ""} ${z.alle ? "disabled" : ""}><span class="punkt" style="background:${c.farbe}"></span> ${esc(c.name)} ${c.online ? "" : '<span class="hinweis">(getrennt)</span>'}</label>`).join("") ||
    '<span class="hinweis">Noch keine Bildschirme verbunden – „Alle Bildschirme“ ankreuzen, dann bekommen sie die Kampagne, sobald sie sich melden.</span>';
  $$("[data-zg]").forEach((c) => (c.onchange = () => { z.gruppen = $$("[data-zg]").filter((x) => x.checked).map((x) => x.dataset.zg); }));
  $$("[data-zk]").forEach((c) => (c.onchange = () => { z.klienten = $$("[data-zk]").filter((x) => x.checked).map((x) => x.dataset.zk); }));
}
$("#kp-alle").onchange = (e) => { K.form.ziele.alle = e.target.checked; kpZieleZeichnen(true); };
$("#kp-name").oninput = (e) => (K.form.name = e.target.value);
$("#kp-aktiv").onchange = (e) => (K.form.aktiv = e.target.checked);
$("#kp-prio").onchange = (e) => (K.form.prioritaet = +e.target.value);
$("#kp-endlos").onchange = (e) => { K.form.endlos = e.target.checked; kpGesamt(); };
$("#kp-start").onchange = (e) => (K.form.start = e.target.value);
$("#kp-ende").onchange = (e) => (K.form.ende = e.target.value);
$("#kp-ohne-ende").onchange = (e) => { K.form.ohne_ende = e.target.checked; $("#kp-ende").disabled = e.target.checked; };
$("#kp-von").onchange = (e) => (K.form.von = e.target.value);
$("#kp-bis").onchange = (e) => (K.form.bis = e.target.value);
/* Name fehlt beim Speichern: Eingabefeld gleich neben der Meldung (wird ins Namensfeld oben übernommen);
   ein Klick auf den Meldungstext springt zum Namensfeld oben. */
function kpNameNachfragen() {
  const oben = $("#kp-name");
  oben.classList.add("feld-fehlt");
  $("#kp-msg").innerHTML = `<div class="meldung fehler kp-name-frage"><a href="#" id="kp-name-sprung" title="Zum Namensfeld oben">Bitte einen Namen eingeben:</a>
    <input id="kp-name-unten" placeholder="z. B. Grippeimpfung Herbst"></div>`;
  const unten = $("#kp-name-unten");
  unten.oninput = () => { oben.value = K.form.name = unten.value; oben.classList.toggle("feld-fehlt", !unten.value.trim()); };
  unten.onkeydown = (e) => { if (e.key === "Enter") $("#kp-speichern").click(); };
  $("#kp-name-sprung").onclick = (e) => { e.preventDefault(); oben.scrollIntoView({ behavior: "smooth", block: "center" }); oben.focus({ preventScroll: true }); };
  unten.focus();
}
$("#kp-name").addEventListener("input", (e) => e.target.classList.remove("feld-fehlt"));
$("#kp-speichern").onclick = async () => {
  const k = K.form;
  if (!k.name.trim()) return kpNameNachfragen();
  if (!k.eintraege.length) return meldung($("#kp-msg"), "Bitte mindestens ein Layout hinzufügen.", "fehler");
  if (!k.ohne_ende && k.ende && k.start && k.ende <= k.start) return meldung($("#kp-msg"), "Das Ende liegt vor dem Beginn.", "fehler");
  if (!k.ohne_ende && !k.ende) return meldung($("#kp-msg"), "Bitte ein Ende angeben oder „ohne Ablaufdatum“ ankreuzen.", "fehler");
  const falsch = kpFormatWarnung(k);
  if (falsch && !confirm(falsch + "\n\nDiese Layouts werden dort mit schwarzen Rändern gezeigt. Trotzdem speichern?")) return;
  if (!k.ziele.alle && !k.ziele.klienten.length && !k.ziele.gruppen.length && !confirm("Kein Bildschirm ausgewählt – die Kampagne läuft dann nirgends. Trotzdem speichern?")) return;
  try {
    const r = await api("/api/kampagne/speichern", { kampagne: k });
    K.offen = r.id; await laden(); K.form = JSON.parse(JSON.stringify(A.kampagnen[r.id]));
    kampagneReiter(); kpFormular();
    meldung($("#kp-msg"), "Gespeichert. Mit „Jetzt an Bildschirme senden“ sofort übertragen.");
  } catch (e) { meldung($("#kp-msg"), e.message, "fehler"); }
};
$("#kp-loeschen").onclick = async () => {
  if (!K.form.id || !confirm(`Kampagne „${K.form.name}“ löschen?`)) return;
  await api("/api/kampagne/loeschen", { id: K.form.id });
  K.form = null; K.offen = null; await laden(); kampagneReiter(true);
};
$("#kp-vorschau").onclick = () => vorschau(K.form.eintraege.filter((e) => A.layouts[e.layout]).map((e) => ({ layout: mitKollageVideo(A.layouts[e.layout], e.layout), dauer: e.dauer, video_ende: e.video_ende })), K.form.name || "Kampagne");
$("#senden").onclick = async () => {
  $("#senden").disabled = true;
  try { await api("/api/senden", {}); await laden(); $("#senden").textContent = "Gesendet ✓"; }
  catch (e) { alert(e.message); }
  setTimeout(() => { $("#senden").disabled = false; $("#senden").textContent = "Jetzt an Bildschirme senden"; }, 2500);
};

/* ================================================================ Einstellungen */
function einstellungen() {
  const e = A.einstellungen;
  const aufl = e.breite + "x" + e.hoehe;
  const opt = $$("#ein-aufl option").map((o) => o.value);
  $("#ein-aufl").value = opt.includes(aufl) ? aufl : "eigen";
  $("#ein-eigen").hidden = $("#ein-aufl").value !== "eigen";
  $("#ein-b").value = e.breite; $("#ein-h").value = e.hoehe;
  $$("#ein-ausr button").forEach((b) => b.classList.toggle("an", b.dataset.w === e.ausrichtung));
  $("#ein-hd").checked = !!e.hd_fassung; $("#ein-dauer").value = e.standard_dauer;
  $("#ein-std-quer").innerHTML = bildOptionen(e.standardbild_quer, "– keins (Logo mit Uhr) –");
  $("#ein-std-hoch").innerHTML = bildOptionen(e.standardbild_hoch, "– keins (Logo mit Uhr) –");
  bildWahl("#ein-std-quer", "Standardbild für Querformat wählen");
  bildWahl("#ein-std-hoch", "Standardbild für Hochformat wählen");
  $("#ein-stuendlich").checked = !!e.senden_stuendlich; $("#ein-titel").value = e.titel; $("#ein-host").value = e.hostname;
  $("#ein-ue-sek").value = e.uebersicht_sek || 45;
  E_BEDARF = JSON.parse(JSON.stringify(e.bedarf || []));
  bedarfZeichnen();
  $("#ein-uhr").checked = e.uhr_einblenden !== false; $("#ein-uhr-von").value = e.uhr_von || "19:57"; $("#ein-uhr-bis").value = e.uhr_bis || "20:10";
  $("#ueber").innerHTML = `<dl style="display:grid;grid-template-columns:auto 1fr;gap:3px 14px;font-size:14px;margin:0">
    <dt class="hinweis">Version</dt><dd style="margin:0">${esc(A.version)}</dd>
    <dt class="hinweis">Aktualisierung</dt><dd style="margin:0" id="ak-feld">${akHtml()}</dd>
    <dt class="hinweis">Erreichbar unter</dt><dd style="margin:0">http://${esc(e.hostname)}.local${A.port !== 80 ? ":" + A.port : ""} · ${A.adressen.map((a) => "http://" + a + (A.port !== 80 ? ":" + A.port : "")).join(" · ")}</dd>
    <dt class="hinweis">Medien</dt><dd style="margin:0">${Object.keys(A.medien).length} Dateien, ${mb(Object.values(A.medien).reduce((n, m) => n + (m.groesse || 0) + (m.groesse_fertig || 0), 0))}</dd>
    ${A.speicher ? `<dt class="hinweis">Speicher</dt><dd style="margin:0">${fuellstand(A.speicher.gesamt - A.speicher.frei, A.speicher.gesamt, mb(A.speicher.frei) + " von " + mb(A.speicher.gesamt) + " frei")}</dd>` : ""}</dl>`;
  einstAufloesungWarnung();
  bkFuellen();
}
/* Layouts auf Abruf: Liste mit Dauer, Reihenfolge (↑) und Entfernen; gespeichert wird mit „Speichern“ */
let E_BEDARF = [];
function bedarfZeichnen() {
  const box = $("#ein-bedarf");
  box.innerHTML = E_BEDARF.map((x, i) => {
    const l = A.layouts[x.layout], vid = layoutHatVideo(l);
    const hoch = l && (l.format || A.einstellungen.ausrichtung) === "hoch";
    return `<div class="bz" data-i="${i}"><div class="bild ${hoch ? "hoch" : ""}"></div>
      <div>${l ? esc(l.name) : '<span class="hinweis">(Layout gelöscht)</span>'}</div>
      <label class="haken" style="margin:0" ${vid ? "" : "hidden"}><input type="checkbox" data-ve ${x.video_ende ? "checked" : ""}> bis Videoende</label>
      <span style="white-space:nowrap"><input type="number" min="1" max="3600" data-d value="${x.dauer}" ${x.video_ende && vid ? "disabled" : ""}> Sekunden</span>
      <span style="white-space:nowrap"><button class="klein" data-hoch title="nach oben" ${i ? "" : "disabled"}>↑</button> <button class="klein" data-weg title="entfernen">✕</button></span></div>`;
  }).join("");
  $$(".bz", box).forEach((z) => {
    const i = +z.dataset.i, x = E_BEDARF[i], l = A.layouts[x.layout];
    if (l) { const m = $(".bild", z), [W, H] = layLeinwand(l), b = D.bauen(l, W, H, medienUrl, { editor: true }); m.appendChild(b); D.einpassen(b, m, W, H); }
    $("[data-d]", z).oninput = (ev) => { x.dauer = Math.max(1, +ev.target.value || 1); };
    $("[data-ve]", z).onchange = (ev) => { x.video_ende = ev.target.checked; bedarfZeichnen(); };
    $("[data-hoch]", z).onclick = () => { E_BEDARF.splice(i - 1, 0, E_BEDARF.splice(i, 1)[0]); bedarfZeichnen(); };
    $("[data-weg]", z).onclick = () => { E_BEDARF.splice(i, 1); bedarfZeichnen(); };
  });
  const frei = Object.values(A.layouts).filter((l) => !E_BEDARF.some((x) => x.layout === l.id)).sort((a, b) => a.name.localeCompare(b.name, "de"));
  $("#ein-bedarf-wahl").innerHTML = frei.length ? frei.map((l) => `<option value="${l.id}">${esc(l.name)}</option>`).join("") : "<option value=''>– alle Layouts sind schon drin –</option>";
  $("#ein-bedarf-dazu").disabled = !frei.length;
}
$("#ein-bedarf-dazu").onclick = () => {
  const l = A.layouts[$("#ein-bedarf-wahl").value]; if (!l) return;
  const vid = layoutHatVideo(l);
  E_BEDARF.push({ layout: l.id, dauer: vid ? Math.ceil(layoutVideoDauer(l)) || 30 : 30, video_ende: vid });
  bedarfZeichnen();
};
function einstAufloesungWarnung() {
  let [b, h] = $("#ein-aufl").value === "eigen" ? [+$("#ein-b").value, +$("#ein-h").value] : $("#ein-aufl").value.split("x").map(Number);
  const betroffen = Object.values(A.klienten).filter((k) => !k.aufloesung).map((k) => { const w = aufloesungWarnung(Object.assign({}, k, { aufloesung: b + "x" + h })); return w && !w.startsWith("~") ? k.name : null; }).filter(Boolean);
  let w = $("#ein-aufl-warnung");
  if (!w) { w = document.createElement("div"); w.id = "ein-aufl-warnung"; w.className = "warn-kasten"; $("#ein-eigen").after(w); }
  w.hidden = !betroffen.length;
  w.textContent = betroffen.length ? `Für ${betroffen.join(", ")} ist ${b} × ${h} zu viel (siehe Übersicht). Dort lässt sich je Bildschirm eine kleinere Auflösung einstellen.` : "";
}
$("#ein-aufl").onchange = () => { $("#ein-eigen").hidden = $("#ein-aufl").value !== "eigen"; einstAufloesungWarnung(); };
$$("#ein-ausr button").forEach((b) => (b.onclick = () => $$("#ein-ausr button").forEach((x) => x.classList.toggle("an", x === b))));
$("#ein-speichern").onclick = async () => {
  let [b, h] = $("#ein-aufl").value === "eigen" ? [+$("#ein-b").value, +$("#ein-h").value] : $("#ein-aufl").value.split("x").map(Number);
  const d = { breite: b, hoehe: h, ausrichtung: ($("#ein-ausr button.an") || {}).dataset?.w || "quer", hd_fassung: $("#ein-hd").checked,
              standard_dauer: +$("#ein-dauer").value || 10, senden_stuendlich: $("#ein-stuendlich").checked, titel: $("#ein-titel").value || "ApoAid TV",
              hostname: $("#ein-host").value || "tv",
              uebersicht_sek: +$("#ein-ue-sek").value || 45, bedarf: E_BEDARF,
              uhr_einblenden: $("#ein-uhr").checked, uhr_von: $("#ein-uhr-von").value || "19:57", uhr_bis: $("#ein-uhr-bis").value || "20:10",
              standardbild_quer: $("#ein-std-quer").value, standardbild_hoch: $("#ein-std-hoch").value };
  try {
    const r = await api("/api/einstellungen", d);
    meldung($("#ein-msg"), "Gespeichert.");
    await laden(); einstellungen(); titelSetzen(A.einstellungen.titel);
    if (r.neu_rechnen_empfohlen && confirm("Auflösung oder Ausrichtung geändert. Alle Medien jetzt passend neu umwandeln? (Das kann bei vielen Videos dauern.)")) {
      await api("/api/medien/neu_rechnen", {}); waehle("upload");
    }
  } catch (e) { meldung($("#ein-msg"), e.message, "fehler"); }
};
/* ---------------- Backup */
function bkFuellen() {
  const sb = A.sicherung; if (!sb) return;
  const e = sb.einstellungen;
  $$("#bk-modus button").forEach((b) => b.classList.toggle("an", b.dataset.w === e.modus));
  $$("#bk-art button").forEach((b) => b.classList.toggle("an", b.dataset.w === e.art));
  $("#bk-uhrzeit").value = e.uhrzeit; $("#bk-behalten").value = e.behalten;
  $("#bk-ordner").value = e.ordner; $("#bk-ordner").placeholder = "Desktop: " + sb.desktop;
  $("#bk-smb-benutzer").value = e.smb_benutzer; $("#bk-smb-passwort").value = "";
  $("#bk-smb-passwort").placeholder = e.smb_passwort_gesetzt ? "gespeichert – leer lassen = unverändert" : "";
  $("#bk-webdav-url").value = e.webdav_url; $("#bk-webdav-benutzer").value = e.webdav_benutzer; $("#bk-webdav-passwort").value = "";
  $("#bk-webdav-passwort").placeholder = e.webdav_passwort_gesetzt ? "gespeichert – leer lassen = unverändert" : "";
  bkSichtbar();
}
function bkSichtbar() {
  const modus = ($("#bk-modus button.an") || {}).dataset?.w || "manuell", art = ($("#bk-art button.an") || {}).dataset?.w || "ordner";
  $("#bk-auto").hidden = $("#bk-auto-hilfe").hidden = modus !== "automatisch";
  $("#bk-ordner-feld").hidden = art !== "ordner"; $("#bk-webdav-feld").hidden = art !== "webdav";
  $("#bk-smb").hidden = !$("#bk-ordner").value.trim().startsWith("\\\\");
}
function bkLive() {
  const sb = A.sicherung; if (!sb) return;
  const st = sb.stand || {};
  const alt = st.zeit ? (Date.now() / 1000 - st.zeit) / 86400 : null;
  $("#bk-stand").innerHTML = st.zeit
    ? `<div class="${sb.warnung ? "warn-kasten" : "hinweis"}">Letztes Backup: <b>${zeitText(st.zeit)}</b> (vor ${seitText(st.zeit)}, ${st.art === "automatisch" ? "automatisch" : "von Hand"}, ${mb(st.groesse || 0)})<br>${esc(st.ort || "")}${sb.warnung ? "<br><b>" + esc(sb.warnung) + "</b>" : ""}</div>`
    : `<div class="warn-kasten"><b>Es gibt noch kein Backup.</b>${sb.warnung ? " " + esc(sb.warnung) : ""}</div>`;
  const l = sb.lauf;
  $("#bk-lauf").hidden = !l;
  if (l) { $("#bk-lauf-text").textContent = l.text + " " + Math.round(l.fortschritt || 0) + " %"; $("#bk-lauf-balken").style.width = (l.fortschritt || 0) + "%"; }
  ["#bk-jetzt", "#bk-zurueck", "#bk-datei-knopf"].forEach((x) => ($(x).disabled = !!l));
  const r = sb.ergebnis;
  if (r && r.zeit !== bkLive.gezeigt) {
    bkLive.gezeigt = r.zeit;
    if (bkLive.warte) {
      $("#bk-msg").innerHTML = `<div class="meldung ${r.ok ? "ok" : "fehler"}">${esc(r.text)}</div>`;
      if (r.ok && r.art === "wiederherstellen") { alert(r.text + "\n\nDie Seite wird neu geladen."); location.reload(); }
      bkLive.warte = false;
    }
  }
}
$$("#bk-modus button, #bk-art button").forEach((b) => (b.onclick = () => {
  $$("button", b.parentElement).forEach((x) => x.classList.toggle("an", x === b)); bkSichtbar();
}));
$("#bk-ordner").oninput = bkSichtbar;
function bkWerte() {
  return { modus: ($("#bk-modus button.an") || {}).dataset?.w || "manuell", art: ($("#bk-art button.an") || {}).dataset?.w || "ordner",
           uhrzeit: $("#bk-uhrzeit").value || "02:00", behalten: +$("#bk-behalten").value || 0, ordner: $("#bk-ordner").value,
           smb_benutzer: $("#bk-smb-benutzer").value, smb_passwort: $("#bk-smb-passwort").value,
           webdav_url: $("#bk-webdav-url").value, webdav_benutzer: $("#bk-webdav-benutzer").value, webdav_passwort: $("#bk-webdav-passwort").value };
}
/* ---------------------------------------------------------------- Server-Aktualisierung (GitHub) */
function akHtml() {
  const k = A.aktualisierung; if (!k) return "";
  let t;
  if (k.laeuft) t = `<b>Die neue Version wird gerade installiert.</b> Der Server ist dabei 1–2 Minuten nicht erreichbar; diese Seite lädt danach von selbst neu.`;
  else if (k.neu) t = `<b class="rot">Neue Version ${esc(k.neu)} verfügbar.</b> ` + (k.art === "windows" ? `<button class="klein" id="ak-starten">Jetzt aktualisieren</button>` : `<span class="hinweis">${k.art === "docker" ? "Bitte das Docker-Image neu bauen." : "Bitte von Hand aktualisieren."}</span>`);
  else if (k.fehler) t = `<span class="hinweis">${esc(k.fehler)}</span>`;
  else if (k.geprueft) t = `Aktuell <span class="hinweis">(geprüft ${new Date(k.geprueft * 1000).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" })})</span>`;
  else t = `<span class="hinweis">noch nicht geprüft</span>`;
  return t + ` <button class="zweit klein" id="ak-pruefen">Jetzt prüfen</button>` +
    (k.art === "windows" ? `<br><label style="display:inline-flex;gap:6px;align-items:center;margin:4px 0 0;font-weight:400"><input type="checkbox" id="ak-auto" ${k.automatisch ? "checked" : ""}> Neue Versionen automatisch installieren (der Server ist dabei 1–2 Minuten weg, die Bildschirme spielen weiter)</label>` : "") +
    `<div id="ak-msg"></div>`;
}
$("#ueber").addEventListener("click", async (ev) => {
  const id = ev.target.id; if (!["ak-pruefen", "ak-starten"].includes(id)) return;
  try {
    if (id === "ak-starten" && !confirm("Die neue Version jetzt installieren? Der Server ist dabei 1–2 Minuten nicht erreichbar. Die Bildschirme spielen weiter und holen sich danach ihr neues Programm von selbst.")) return;
    ev.target.disabled = true;
    const r = await api("/api/aktualisierung/" + (id === "ak-pruefen" ? "pruefen" : "starten"), {});
    A.aktualisierung = r.aktualisierung; $("#ak-feld").innerHTML = akHtml();
    if (id === "ak-starten") akWarten();
  } catch (e) { ev.target.disabled = false; meldung($("#ak-msg"), e.message, "fehler"); }
});
$("#ueber").addEventListener("change", async (ev) => {
  if (ev.target.id !== "ak-auto") return;
  try { const r = await api("/api/aktualisierung/einstellungen", { automatisch: ev.target.checked }); A.aktualisierung = r.aktualisierung; }
  catch (e) { meldung($("#ak-msg"), e.message, "fehler"); }
});
/* nach dem Start der Aktualisierung warten, bis der Server mit neuer Version zurück ist */
async function akWarten() {
  const alt = A.version;
  for (let i = 0; i < 120; i++) {
    await new Promise((r) => setTimeout(r, 5000));
    try { const r = await fetch("/api/gesund", { cache: "no-store" }); const j = await r.json(); if (j.version && j.version !== alt) { location.reload(); return; } } catch (e) { /* noch weg */ }
  }
}

async function bkSpeichern() { await api("/api/sicherung/einstellungen", bkWerte()); await laden(); bkFuellen(); }
$("#bk-speichern").onclick = async () => {
  try { await bkSpeichern(); meldung($("#bk-msg"), "Backup-Einstellungen gespeichert."); } catch (e) { meldung($("#bk-msg"), e.message, "fehler"); }
};
$("#bk-testen").onclick = async () => {
  meldung($("#bk-msg"), "Wird geprüft …");
  try { await bkSpeichern(); const r = await api("/api/sicherung/testen", {}); meldung($("#bk-msg"), r.text); }
  catch (e) { meldung($("#bk-msg"), e.message, "fehler"); }
};
$("#bk-jetzt").onclick = async () => {
  try { await bkSpeichern(); await api("/api/sicherung/erstellen", {}); bkLive.warte = true; meldung($("#bk-msg"), "Backup läuft …"); await laden(); }
  catch (e) { meldung($("#bk-msg"), e.message, "fehler"); }
};
$("#bk-download").onclick = () => { meldung($("#bk-msg"), "Das Backup wird erstellt und gleich heruntergeladen – je nach Menge der Medien kann das etwas dauern."); };
async function bkZurueck(quelle, webdav) {
  if (!confirm("Backup jetzt zurückspielen?\n\nDer aktuelle Stand (Medien, Layouts, Kampagnen, Einstellungen, Passwort) wird durch das Backup ersetzt. " +
               "Er wird nicht gelöscht, sondern im Datenordner beiseitegelegt.")) return;
  try { await api("/api/sicherung/wiederherstellen", { quelle, webdav }); bkLive.warte = true; meldung($("#bk-msg"), "Wiederherstellung läuft …"); await laden(); }
  catch (e) { meldung($("#bk-msg"), e.message, "fehler"); }
}
$("#bk-zurueck").onclick = () => { const q = $("#bk-quelle").value.trim().replace(/^"|"$/g, ""); if (!q) return meldung($("#bk-msg"), "Bitte den Pfad der Backup-Datei angeben.", "fehler"); bkZurueck(q); };
/* Wiederherstellen aus einem beliebigen WebDAV-Konto (z. B. nach dem Umzug auf einen neuen PC) */
$("#bk-dav-det").ontoggle = () => {
  if (!$("#bk-dav-det").open || $("#bk-dav-url").value) return;
  $("#bk-dav-url").value = $("#bk-webdav-url").value; $("#bk-dav-benutzer").value = $("#bk-webdav-benutzer").value;
};
$("#bk-dav-knopf").onclick = async () => {
  const webdav = { url: $("#bk-dav-url").value.trim(), benutzer: $("#bk-dav-benutzer").value.trim(), passwort: $("#bk-dav-passwort").value };
  if (!/^https?:[/][/]/.test(webdav.url)) return meldung($("#bk-msg"), "Bitte die WebDAV-Adresse angeben (beginnt mit https://).", "fehler");
  $("#bk-liste").innerHTML = '<span class="hinweis">Wird gesucht …</span>';
  try {
    const r = await api("/api/sicherung/liste", { webdav });
    bkListeZeigen(r.liste, "In diesem Konto liegt unter dieser Adresse kein ApoAid-TV-Backup.", webdav);
  } catch (e) { $("#bk-liste").innerHTML = ""; meldung($("#bk-msg"), e.message, "fehler"); }
};
function bkListeZeigen(liste, leer, webdav) {
  $("#bk-liste").innerHTML = liste.length ? liste.map((b, i) => `<div class="bk-zeile"><span title="${esc(b.ort)}">${esc(b.name)}</span><span class="hinweis" style="flex:none">${mb(b.groesse)}</span>
      <button class="zweit klein" data-i="${i}">Zurückspielen</button></div>`).join("") : `<span class="hinweis">${leer}</span>`;
  $$("#bk-liste [data-i]").forEach((b) => (b.onclick = () => { const o = liste[+b.dataset.i].ort; $("#bk-quelle").value = webdav ? "" : o; bkZurueck(o, webdav); }));
}
$("#bk-liste-knopf").onclick = async () => {
  $("#bk-liste").innerHTML = '<span class="hinweis">Wird gesucht …</span>';
  try {
    await bkSpeichern();
    const r = await api("/api/sicherung/liste", {});
    bkListeZeigen(r.liste, "Am eingestellten Ziel liegt noch kein Backup.");
  } catch (e) { $("#bk-liste").innerHTML = ""; meldung($("#bk-msg"), e.message, "fehler"); }
};
$("#bk-datei-knopf").onclick = () => $("#bk-datei").click();
$("#bk-datei").onchange = (e) => {
  const f = e.target.files[0]; e.target.value = "";
  if (!f) return;
  if (!confirm(`„${f.name}“ (${mb(f.size)}) hochladen und zurückspielen?\n\nDer aktuelle Stand wird durch das Backup ersetzt (er wird beiseitegelegt, nicht gelöscht).`)) return;
  const x = new XMLHttpRequest();
  x.open("POST", "/api/sicherung/hochladen");
  $("#bk-lauf").hidden = false;
  x.upload.onprogress = (ev) => { $("#bk-lauf-text").textContent = "Backup wird hochgeladen … " + Math.round(ev.loaded / ev.total * 100) + " %"; $("#bk-lauf-balken").style.width = (ev.loaded / ev.total * 100) + "%"; };
  x.onload = () => {
    let j = {}; try { j = JSON.parse(x.responseText); } catch (err) { /* leer */ }
    if (x.status === 200) { bkLive.warte = true; meldung($("#bk-msg"), "Wiederherstellung läuft …"); }
    else meldung($("#bk-msg"), j.fehler || "Fehler " + x.status, "fehler");
    laden();
  };
  x.onerror = () => meldung($("#bk-msg"), "Verbindung abgebrochen", "fehler");
  x.send(f);
};

$("#pw-knopf").onclick = async () => {
  try { await api("/api/passwort", { alt: $("#pw-alt").value, neu: $("#pw-neu").value }); meldung($("#pw-msg"), "Passwort geändert."); $("#pw-alt").value = $("#pw-neu").value = ""; }
  catch (e) { meldung($("#pw-msg"), e.message, "fehler"); }
};

window.__tv = () => ({ A, L, K });   // für automatische Tests
start();
