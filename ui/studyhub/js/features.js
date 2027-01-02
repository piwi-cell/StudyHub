// =====================================================
// Bausteine in der Oberfläche (Registry). Gegenstück zu server/features/.
//
// Ein Baustein meldet sich mit FEATURES.register({...}) an (Skript unter ui/studyhub/features/<id>.js,
// fest in index.html nach features.js und vor app.js). Andockstellen:
//   kursTabs: [{ id, name, icon, gruppe: "Grundlage" | "Lernen", rang, zeichnen: (m, d, tab) => html, nurLive,
//               fuer: (d) => bool,                              fuer: Tab nur bei passenden Kursen (optional)
//               liste: (d) => [{ id, name, icon, nurIcon, … }] }] liste: mehrere Tabs je Kurs (z. B. je Lernseite);
//                                                                 jeder bekommt zeichnen und gruppe des Eintrags
//   kopfChips: [{ id, rang, zeichnen: (m, d) => html }]         kleiner Hinweis im Kopfband des Kurses (über den Tabs);
//                                                                 html leer, wenn nichts anzuzeigen ist; Klassen „badge badge-knopf“, Ziel meist ein Tab
//   plusAbschnitte: [{ rang, zeichnen: (m, d) => html }]       Abschnitt im Tab „+“ eines Kurses (über „Bausteine in diesem Fach“)
//   seiten:   [{ id, name, icon, zeichnen: () => html }]       Route #/<id>, Link unten im Register
//   panels:   [{ id, element: "#sel", knopf: { id, icon, label, aktion }, beiRoute: (route) => {} }]
//   dokumentKnoepfe: [{ zeichnen: (m, d, gruppe) => html }]   Knöpfe über der Gruppe „Nicht einsortiert“ im Tab „Dokumente“
//   dateiHinweise: [{ zeichnen: (m, d, f) => html }]          Zeile unter einer Datei im Tab „Dokumente“ (leer = nichts)
//   themaKnoepfe: [{ ort: "aktionen" | "weitergabe", zeichnen: (m, d, t) => html }]  im Tab „Zusammenfassung“
//   readerTabs: [{ id, name, icon, rang, zeichnen: (el, { pfad, seite, seiten }) => {},   Tab neben „Teste mich“ im Reader;
//                  zuletzt: async (pfad) => ({ seite, zeit }) | null,    wo zuletzt gearbeitet wurde (Reader öffnet dort)
//                  gespraech: (pfad) => [{ frage, antwort, seite }] }]   geht bei „Mit Claude besprechen“ mit
//             zeichnen läuft bei jedem Blättern neu, el bleibt dabei dasselbe (Eingaben nicht wegwerfen). Aus dem Tab heraus:
//             data-aktion „reader-seite“ und „reader-ueben“ mit data-pfad, data-seite (und data-schwerpunkt)
//   aktionen: { "<data-aktion>": (ds, event) => {} }
//   tasten:   (event, route) => true, wenn verbraucht
//   ablage:   { ziel: (route) => bool, ablegen: (dateien, route) => {}, text }  Ziehen und Ablegen außerhalb eines Kurses
//             (text: Hinweis im Ablegefeld)
//   probieren: { ziel: (modulId) => "#/…", kurs?, hinweis?, danach? }  Knopf „Ausprobieren“ (js/tour.js); kurs: braucht einen Kurs
//   tour:     [{ ziel: "#selektor", text: "…" }]               Schritte der geführten Tour (js/tour.js), nur wenn das Ziel sichtbar ist
// Welche Bausteine eingeschaltet sind, sagt der Server (/api/studyhub → features). Ohne Server
// (Beispieldaten) sind alle registrierten sichtbar. Eigener Zustand eines Bausteins: zustand.features.<id>.
// =====================================================

const FEATURES = (() => {
  const alle = []; // Registrierungen in Ladereihenfolge
  const aktionsBesitzer = {}; // data-aktion → Baustein-ID
  let aktiveIds = null; // null: Server hat (noch) nichts gesagt → alle zeigen

  const ID_MUSTER = /^[a-z][a-z0-9_]{1,30}$/;

  function register(def) {
    if (!ID_MUSTER.test(def.id || "") || alle.some((f) => f.id === def.id)) {
      console.error(`Baustein nicht registriert: ungültige oder doppelte ID ${def.id}`);
      return;
    }
    const doppelt = Object.keys(def.aktionen || {}).filter((name) => aktionsBesitzer[name]);
    if (doppelt.length) {
      console.error(`Baustein ${def.id} nicht registriert: Aktion ${doppelt.join(", ")} gibt es schon`);
      return;
    }
    for (const name of Object.keys(def.aktionen || {})) aktionsBesitzer[name] = def.id;
    alle.push({ kursTabs: [], kopfChips: [], plusAbschnitte: [], seiten: [], panels: [], themaKnoepfe: [], dokumentKnoepfe: [], dateiHinweise: [], readerTabs: [], aktionen: {}, tour: [], ...def });
  }

  function eingeschaltet(id) {
    return aktiveIds === null || aktiveIds.includes(id);
  }

  function aktive() {
    return alle.filter((f) => eingeschaltet(f.id));
  }

  // Liste vom Server übernehmen; Knöpfe und Panels abgeschalteter Bausteine verschwinden
  function setzeAktive(ids) {
    aktiveIds = Array.isArray(ids) ? ids : null;
    knoepfeZeichnen();
  }

  const nachRang = (a, b) => (a.rang ?? 50) - (b.rang ?? 50);
  const sammeln = (feld) => aktive().flatMap((f) => f[feld]);

  // In diesem Kurs sichtbar? (Schalter „Bausteine in diesem Fach“, d.bausteineAus vom Server)
  const imKurs = (id, d) => !d?.bausteineAus?.includes(id);
  const sammelnImKurs = (feld, d) => aktive().filter((f) => imKurs(f.id, d)).flatMap((f) => f[feld]);

  // Bausteine, die in einem Kurs etwas zeigen (Tab oder Hinweis im Kopfband)
  function fuerKurse() {
    return aktive().filter((f) => f.kursTabs.length || f.kopfChips.length || f.plusAbschnitte.length);
  }

  function kursTabs(gruppe, live, d) {
    return sammelnImKurs("kursTabs", d).filter((t) => t.gruppe === gruppe && (!t.nurLive || live) && (!t.fuer || t.fuer(d)))
      .sort(nachRang)
      .flatMap((t) => (t.liste ? (d ? t.liste(d) : []).map((x) => ({ gruppe: t.gruppe, zeichnen: t.zeichnen, ...x })) : [t]));
  }

  function kursTab(id) {
    return sammeln("kursTabs").find((t) => t.id === id) || null;
  }

  function plusAbschnitte(d) {
    return sammelnImKurs("plusAbschnitte", d).sort(nachRang);
  }

  // Hinweise der Bausteine im Kopfband des Kurses, nach Rang
  function kopfChips(m, d) {
    return sammelnImKurs("kopfChips", d).sort(nachRang).map((c) => c.zeichnen(m, d)).join("");
  }

  // Knöpfe der Bausteine zu einem Thema im Tab „Zusammenfassung“ (ort: "aktionen" oder "weitergabe")
  function themaKnoepfe(ort, m, d, t) {
    return sammelnImKurs("themaKnoepfe", d).filter((k) => k.ort === ort).map((k) => k.zeichnen(m, d, t)).join("");
  }

  // Knöpfe der Bausteine für lose eigene Dateien (Tab „Dokumente“)
  function dokumentKnoepfe(m, d, gruppe) {
    return sammelnImKurs("dokumentKnoepfe", d).map((k) => k.zeichnen(m, d, gruppe)).join("");
  }

  // Zeilen der Bausteine unter einer Datei (Tab „Dokumente“), z. B. „dazu passt ecoreps-Kapitel 4“
  function dateiHinweise(m, d, f) {
    return sammelnImKurs("dateiHinweise", d).map((k) => k.zeichnen(m, d, f)).join("");
  }

  // Tabs der Bausteine im Reader, d = Kurs des Dokuments
  function readerTabs(d) {
    return sammelnImKurs("readerTabs", d).sort(nachRang);
  }

  function seiten() {
    return sammeln("seiten");
  }

  function seite(id) {
    return seiten().find((s) => s.id === id) || null;
  }

  // Klick auf data-aktion: true, wenn ein eingeschalteter Baustein ihn bearbeitet hat
  function aktion(name, ds, event) {
    const besitzer = aktionsBesitzer[name];
    if (!besitzer || !eingeschaltet(besitzer)) return false;
    alle.find((f) => f.id === besitzer).aktionen[name](ds, event);
    return true;
  }

  function tasten(event, route) {
    return aktive().some((f) => typeof f.tasten === "function" && f.tasten(event, route) === true);
  }

  // Ziehen und Ablegen: erster eingeschalteter Baustein, der Dateien auf dieser Route annimmt (sonst null)
  function ablage(route) {
    return aktive().find((f) => f.ablage?.ziel(route))?.ablage || null;
  }

  // Nach jedem Zeichnen der Seite (route() in app.js)
  function beiRoute(route) {
    for (const p of sammeln("panels")) p.beiRoute?.(route);
  }

  function tour() {
    return sammeln("tour");
  }

  function probieren(id) {
    return alle.find((f) => f.id === id)?.probieren || null;
  }

  // Topbar-Knöpfe der Panels; Panels abgeschalteter Bausteine bleiben verborgen
  function knoepfeZeichnen() {
    const ort = document.getElementById("feature-knoepfe");
    if (!ort) return;
    const offen = (id) => document.getElementById(id)?.getAttribute("aria-expanded") || "false"; // Zustand behalten
    ort.innerHTML = sammeln("panels").filter((p) => p.knopf).map((p) => `
      <button class="icon-knopf" id="${p.knopf.id}" data-aktion="${p.knopf.aktion}" aria-label="${p.knopf.label}"
        title="${p.knopf.label}" aria-expanded="${offen(p.knopf.id)}" aria-controls="${p.element.replace(/^#/, "")}">${icon(p.knopf.icon)}</button>`).join("");
    for (const f of alle) {
      if (eingeschaltet(f.id)) continue;
      for (const p of f.panels) document.querySelector(p.element)?.setAttribute("hidden", "");
    }
  }

  return { register, eingeschaltet, aktive, setzeAktive, imKurs, fuerKurse, kursTabs, kursTab, kopfChips, plusAbschnitte, themaKnoepfe, dokumentKnoepfe, dateiHinweise, readerTabs, seiten, seite, aktion, tasten, ablage,
           beiRoute, tour, probieren, knoepfeZeichnen };
})();

// Modellwahl der Chats („Schnell“ = Sonnet, „Gründlich“ = Opus), gemeinsam für den Tab „Fragen“ und den Mini-Chat
// unter „Teste mich“. Gemerkt wird sie auf dem Server (config.json → chat_tiefe), weil das App-Fenster
// localStorage nicht behält. Bei anderen Anbietern als Claude gibt es nichts zu wählen.
const TIEFE = {
  wert: "schnell",
  waehlbar: false,
  uebernehmen(antwort) {
    if (antwort.tiefe === undefined) return;
    TIEFE.wert = antwort.tiefe;
    TIEFE.waehlbar = antwort.modellwahl;
  },
  html(aktion) {
    if (!TIEFE.waehlbar) return "";
    const knopf = (wert, name, titel) => `<button type="button" class="segment-knopf" data-aktion="${aktion}" data-tiefe="${wert}" aria-pressed="${TIEFE.wert === wert}" title="${titel}">${name}</button>`;
    return `<div class="segment" role="group" aria-label="Modell">${knopf("schnell", "Schnell", "Claude Sonnet")}${knopf("gruendlich", "Gründlich", "Claude Opus: genauer, dauert länger")}</div>`;
  },
};
