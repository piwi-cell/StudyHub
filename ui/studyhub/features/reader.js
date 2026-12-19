// =====================================================
// Baustein „Reader“: PDF im App-Fenster, Vollbild, Seitenleiste „Teste mich“ (server/features/reader/)
//
// Ein Klick auf ein PDF im Tab „Dokumente“ (live.js, live-dokument) öffnet es hier statt in der Vorschau-App.
// Die PDF kommt aus /api/file im Rahmen. Welche Seite der Rahmen gerade zeigt, verrät er nicht; deshalb gilt das
// Seitenfeld in der Leiste: „Ich bin auf Seite N“. Ein Wechsel (Pfeile oder Zahl) lädt den Rahmen neu mit #page=N.
// Fragen und Bewertung: POST /api/reader/fragen und /api/reader/bewerten; es wird nichts gespeichert.
// Antworten der KI kommen nur über esc() ins HTML.
// =====================================================

const READER = {
  offen: false,
  pfad: "",
  seite: 1,
  seiten: null, // Seitenzahl des Dokuments, null solange unbekannt
  vollbild: false, // das Fenster ging durch uns in den Vollbildmodus, also auch wieder beenden
  fragen: null, // [{ frage, seite }] oder null
  antworten: [],
  bewertung: null, // { bewertung: [...], richtig, gesamt } oder null
  wartet: "", // "fragen" | "bewerten", solange die KI arbeitet
  fehler: "",
};

const readerName = () => READER.pfad.split("/").pop();
const readerEl = () => document.getElementById("reader");

// Nur PDFs aus dem Spiegel; alles andere öffnet wie bisher die Vorschau-App
READER.kannOeffnen = (pfad) => Boolean(pfad) && LIVE.aktiv && FEATURES.eingeschaltet("reader") && /\.pdf$/i.test(pfad);

READER.url = () =>
  `/api/file?path=${encodeURIComponent(READER.pfad)}&t=${encodeURIComponent(LIVE.token)}#page=${READER.seite}`;

READER.oeffnen = async function (pfad) {
  if (READER.offen) READER.schliessen();
  Object.assign(READER, { offen: true, pfad, seite: 1, seiten: null, fragen: null, antworten: [], bewertung: null, wartet: "", fehler: "" });
  const huelle = document.createElement("div");
  huelle.id = "reader";
  huelle.className = "reader";
  huelle.setAttribute("role", "dialog");
  huelle.setAttribute("aria-modal", "true");
  huelle.tabIndex = -1; // nimmt die Pfeiltasten entgegen (READER.taste), solange kein Eingabefeld den Fokus hat
  huelle.setAttribute("aria-label", `Reader: ${readerName()}`);
  huelle.innerHTML = `
    <header class="reader-kopf">
      <h2 class="reader-titel" title="${esc(READER.pfad)}">${esc(readerName())}</h2>
      <div class="reader-knoepfe">
        <button class="knopf-hell" data-aktion="reader-extern">In Vorschau öffnen</button>
        <button class="knopf-hell" data-aktion="reader-schliessen" aria-label="Reader schließen (Esc)">${icon("schliessen", 16)} Schließen</button>
      </div>
    </header>
    <div class="reader-koerper">
      <div class="reader-seite" id="reader-seite"></div>
      <aside class="reader-leiste glas-stark" id="reader-leiste" aria-label="Teste mich"></aside>
    </div>`;
  document.body.append(huelle);
  document.body.classList.add("reader-offen");
  READER.rahmenNeu();
  READER.leisteZeichnen();
  READER.seitenHolen();
  huelle.focus();
  const fenster = window.pywebview?.api?.fullscreen;
  try {
    READER.vollbild = fenster ? await fenster(true) : (await document.documentElement.requestFullscreen(), true);
  } catch (_) {
    READER.vollbild = false; // die Ansicht füllt trotzdem das ganze Fenster
  }
};

READER.schliessen = async function () {
  if (!READER.offen) return;
  READER.offen = false;
  readerEl()?.remove();
  document.body.classList.remove("reader-offen");
  const fenster = window.pywebview?.api?.fullscreen;
  const war = READER.vollbild;
  READER.vollbild = false;
  try {
    if (war) {
      if (fenster) await fenster(false);
      else if (document.fullscreenElement) await document.exitFullscreen();
    }
  } catch (_) { /* Fenster bleibt im Vollbild, Esc oder grüner Knopf beenden es */ }
};

// Letzte Seite, damit die Zahl am Ende nicht weiterläuft; ohne Antwort blättert der Reader ohne Grenze
READER.seitenHolen = async function () {
  const pfad = READER.pfad;
  try {
    const { seiten } = await api(`/api/reader/seiten?pfad=${encodeURIComponent(pfad)}`);
    if (!READER.offen || READER.pfad !== pfad || !seiten) return;
    READER.seiten = seiten;
    const feld = document.getElementById("reader-seitenfeld");
    if (feld) feld.max = seiten;
    if (READER.seite > seiten) READER.seiteSetzen(seiten);
  } catch (_) { /* Blättern geht auch ohne Seitenzahl */ }
};

// Neuer Rahmen statt nur neuer Adressanker: nicht jede PDF-Anzeige springt bei geändertem #page
READER.rahmenNeu = function () {
  const platz = document.getElementById("reader-seite");
  if (!platz) return;
  const rahmen = document.createElement("iframe");
  rahmen.className = "reader-rahmen";
  rahmen.title = `${readerName()}, Seite ${READER.seite}`;
  rahmen.src = READER.url();
  // Die PDF-Anzeige zieht den Fokus an sich und schluckt dann die Pfeiltasten: Fokus zurück an den Reader
  rahmen.addEventListener("load", () => {
    try { rahmen.contentDocument?.addEventListener("keydown", READER.taste); } catch (_) { /* fremde Herkunft */ }
    READER.fokus();
    setTimeout(READER.fokus, 300);
  });
  platz.replaceChildren(rahmen);
};

READER.fokus = function () {
  const huelle = readerEl();
  if (huelle && !huelle.contains(document.activeElement?.closest?.("input, textarea, button"))) huelle.focus({ preventScroll: true });
};

// Pfeil rechts/unten: eine Seite weiter, links/oben: zurück. Seitenfeld, Anzeige und Fragen folgen gemeinsam.
READER.taste = function (e) {
  if (!READER.offen || e.metaKey || e.ctrlKey || e.altKey || e.target.closest?.("input, textarea, select")) return;
  const schritt = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
  if (!schritt) return;
  e.preventDefault();
  READER.seiteSetzen(READER.seite + schritt);
};

READER.seiteSetzen = function (nr) {
  const neu = Math.max(1, Math.min(READER.seiten || 9999, Math.round(Number(nr)) || 1));
  if (document.activeElement?.id === "reader-seitenfeld") document.activeElement.blur();
  if (neu === READER.seite) {
    const feld = document.getElementById("reader-seitenfeld");
    if (feld) feld.value = neu; // z. B. 99 getippt, letzte Seite ist 40
    READER.fokus();
    return;
  }
  READER.seite = neu;
  READER.fragen = null; // Fragen gehören zu einer Seite
  READER.antworten = [];
  READER.bewertung = null;
  READER.fehler = "";
  READER.rahmenNeu();
  READER.leisteZeichnen();
  READER.fokus();
};

READER.leisteZeichnen = function () {
  const leiste = document.getElementById("reader-leiste");
  if (!leiste) return;
  const b = READER.bewertung;
  const fragen = READER.fragen
    ? `<ol class="reader-fragen">${READER.fragen.map((f, i) => {
        const r = b?.bewertung[i];
        return `
        <li class="reader-frage">
          <p class="reader-frage-text">${esc(f.frage)} <span class="klein">(Seite ${f.seite})</span></p>
          <textarea class="eingabe" rows="3" data-reader-antwort="${i}" aria-label="Antwort zu Frage ${i + 1}"
            placeholder="Deine Antwort …" ${READER.wartet || b ? "disabled" : ""}>${esc(READER.antworten[i] || "")}</textarea>
          ${r ? `<div class="reader-urteil urteil-${esc(r.urteil)}"><b>${esc(r.urteil)}</b> · ${esc(r.rueckmeldung)}
            <details><summary>Musterantwort</summary><p>${esc(r.musterantwort)}</p></details></div>` : ""}
        </li>`;
      }).join("")}</ol>
      ${b
        ? `<p class="reader-ergebnis">${b.richtig} von ${b.gesamt} richtig</p>
           <button class="knopf-hell" data-aktion="reader-fragen">Neue Fragen zu Seite ${READER.seite}</button>`
        : `<button class="pille" data-aktion="reader-pruefen" ${READER.wartet ? "disabled" : ""}>Antworten prüfen</button>`}`
    : "";
  leiste.innerHTML = `
    <h3>${icon("funken", 18)} Teste mich</h3>
    <div class="reader-seitenwahl">
      <button class="icon-knopf" data-aktion="reader-blaettern" data-schritt="-1" aria-label="Eine Seite zurück" title="Eine Seite zurück">${icon("pfeil", 16)}</button>
      <label>Ich bin auf Seite
        <input class="eingabe" id="reader-seitenfeld" type="number" min="1" max="${READER.seiten || 9999}" inputmode="numeric" value="${READER.seite}"></label>
      <button class="icon-knopf" data-aktion="reader-blaettern" data-schritt="1" aria-label="Eine Seite weiter" title="Eine Seite weiter">${icon("pfeil", 16)}</button>
    </div>
    <p class="klein">Mit den Pfeiltasten (→ ↓ weiter, ← ↑ zurück) oder hier blätterst du: Anzeige und Seitenzahl springen gemeinsam, die Fragen beziehen sich auf das, was bis dahin dran war. Blätterst du in der Anzeige selbst, trag die Seite hier ein.</p>
    ${READER.fragen ? "" : `<button class="pille" data-aktion="reader-fragen" ${READER.wartet ? "disabled" : ""}>Fragen zu Seite ${READER.seite}</button>`}
    ${READER.wartet ? `<p class="chat-wartet" role="status">${icon("funken", 16)} ${READER.wartet === "fragen" ? "Claude stellt Fragen …" : "Claude prüft deine Antworten …"}</p>` : ""}
    ${READER.fehler ? `<p class="reader-fehler" role="alert">${esc(READER.fehler)}</p>` : ""}
    ${fragen}`;
};

READER.antwortenLesen = function () {
  document.querySelectorAll("#reader-leiste [data-reader-antwort]").forEach((feld) => {
    READER.antworten[Number(feld.dataset.readerAntwort)] = feld.value;
  });
};

READER.fragenHolen = async function () {
  if (READER.wartet) return;
  Object.assign(READER, { wartet: "fragen", fehler: "", fragen: null, antworten: [], bewertung: null });
  READER.leisteZeichnen();
  const seite = READER.seite;
  try {
    const antwort = await api("/api/reader/fragen", { method: "POST", body: { pfad: READER.pfad, seite } });
    if (READER.offen && READER.seite === seite) READER.fragen = antwort.fragen;
  } catch (fehler) {
    READER.fehler = fehler.message;
  }
  READER.wartet = "";
  READER.leisteZeichnen();
  document.querySelector("#reader-leiste [data-reader-antwort]")?.focus();
};

READER.pruefen = async function () {
  if (READER.wartet || !READER.fragen) return;
  READER.antwortenLesen();
  const antworten = READER.fragen.map((_, i) => READER.antworten[i] || "");
  if (!antworten.some((a) => a.trim())) {
    READER.fehler = "Schreib zu mindestens einer Frage eine Antwort.";
    READER.leisteZeichnen();
    return;
  }
  Object.assign(READER, { wartet: "bewerten", fehler: "" });
  READER.leisteZeichnen();
  const seite = READER.seite;
  try {
    const antwort = await api("/api/reader/bewerten", {
      method: "POST", body: { pfad: READER.pfad, seite, fragen: READER.fragen.map((f) => f.frage), antworten },
    });
    if (READER.offen && READER.seite === seite) READER.bewertung = antwort;
  } catch (fehler) {
    READER.fehler = fehler.message;
  }
  READER.wartet = "";
  READER.leisteZeichnen();
};

document.addEventListener("keydown", READER.taste);
document.addEventListener("keydown", (e) => {
  if (!READER.offen || e.key !== "Escape" || e.target.closest?.("input, textarea")) return;
  e.preventDefault();
  READER.schliessen();
});
// Browser: Esc beendet dort das Vollbild selbst, dann auch den Reader
document.addEventListener("fullscreenchange", () => { if (READER.offen && READER.vollbild && !document.fullscreenElement) READER.schliessen(); });
document.addEventListener("change", (e) => {
  if (e.target.id === "reader-seitenfeld") READER.seiteSetzen(e.target.value);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && e.target.id === "reader-seitenfeld") READER.seiteSetzen(e.target.value);
});

FEATURES.register({
  id: "reader",
  aktionen: {
    "reader-schliessen": () => READER.schliessen(),
    "reader-extern": () => api("/api/open", { method: "POST", body: { path: READER.pfad } }).catch((f) => zeigeToast(f.message)),
    "reader-blaettern": (ds) => READER.seiteSetzen(READER.seite + Number(ds.schritt)),
    "reader-fragen": () => READER.fragenHolen(),
    "reader-pruefen": () => READER.pruefen(),
  },
});
