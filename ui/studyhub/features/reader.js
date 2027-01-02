// =====================================================
// Baustein „Reader“: PDF im App-Fenster, Vollbild, Seitenleiste „Teste mich“ (server/features/reader/)
// Andere Bausteine hängen Tabs daneben (readerTabs in js/features.js), z. B. „Fragen“ aus dem Baustein Chat.
//
// Ein Klick auf ein PDF im Tab „Dokumente“ (live.js, live-dokument) öffnet es hier statt in der Vorschau-App.
// Die PDF kommt aus /api/file im Rahmen. Welche Seite der Rahmen gerade zeigt, verrät er nicht; deshalb gilt das
// Seitenfeld in der Leiste: „Ich bin auf Seite N“. Ein Wechsel (Pfeile oder Zahl) lädt den Rahmen neu mit #page=N.
// Fragen, Altklausuraufgabe und Bewertung: /api/reader/* (server/features/reader/). Jede Runde liegt je Dokument auf dem
// Server (verlauf.json): Offene Fragen bleiben nach Schließen und Neustart, × wirft eine Runde weg, die Statusleiste im
// Kopf zählt offene Fragen, richtige Antworten und offene Fehler. Falsche und teilweise richtige Antworten stehen in der
// Fehlerliste (fehler.json); „Fehler wiederholen“ stellt sie neu, zweimal richtig in Folge erledigt einen Fehler. Antworten der KI kommen nur über esc() ins HTML.
// =====================================================

const READER = {
  offen: false,
  pfad: "",
  seite: 1,
  seiten: null, // Seitenzahl des Dokuments, null solange unbekannt (dann blättert der Reader ohne Grenze)
  vollbild: false, // das Fenster ging durch uns in den Vollbildmodus, also auch wieder beenden
  runden: [], // Verlauf des Dokuments vom Server, älteste zuerst: { id, art, seite, fragen, antworten, bewertung, … }
  stand: { offen: 0, richtig: 0, gesamt: 0, fehler: 0 },
  gescannt: false, // ohne Textfassung geht in Rückfragen nur die Seite
  fehlerliste: [], // Einträge der Fehlerliste dieses Dokuments (nicht zu verwechseln mit fehler = Fehlermeldung)
  tab: "ueben", // "ueben" oder ID eines readerTabs-Eintrags
  schwerpunkt: "", // Wunschfeld, gilt für die nächste Runde
  wartet: "", // "fragen" | "altklausur" | "bewerten", solange die KI arbeitet
  fehler: "",
  importVon: "", importBis: "", importMeldung: "", importOffen: false, // PDF-Einstieg (Aufgaben aus dieser PDF)
  themen: [], // Themenliste des Kurses, zum Ändern der Zuordnung unter einer Bewertung
  nachfragen: {}, // Mini-Chat unter einer Bewertung, je Aufgabe: { offen, text, wartet (gesendete Frage), fehler }
};

const readerName = () => READER.pfad.split("/").pop();
const readerEl = () => document.getElementById("reader");

// Nur PDFs aus dem Spiegel; alles andere öffnet wie bisher die Vorschau-App
READER.kannOeffnen = (pfad) => Boolean(pfad) && LIVE.aktiv && FEATURES.eingeschaltet("reader") && /\.pdf$/i.test(pfad);

READER.url = () =>
  `/api/file?path=${encodeURIComponent(READER.pfad)}&t=${encodeURIComponent(LIVE.token)}#page=${READER.seite}`;

// Ohne Seite und Tab: dort weiter, wo zuletzt gefragt oder geübt wurde
READER.oeffnen = async function (pfad, seite, tab) {
  if (READER.offen) READER.schliessen();
  Object.assign(READER, { offen: true, pfad, seite: 1, seiten: null, runden: [], stand: { offen: 0, richtig: 0, gesamt: 0, fehler: 0 }, fehlerliste: [], wartet: "", fehler: "", importMeldung: "", importOffen: false, schwerpunkt: "" });
  const zuletzt = seite ? [] : await Promise.all(READER.tabs().map(async (t) => ({ tab: t.id, ...(await t.zuletzt?.(pfad)) })));
  if (!READER.offen || READER.pfad !== pfad) return;
  try {
    const verlauf = await api(`/api/reader/verlauf?pfad=${encodeURIComponent(pfad)}`);
    if (!READER.offen || READER.pfad !== pfad) return;
    READER.uebernehmen(verlauf);
    READER.seiten = verlauf.seiten || null;
    const runde = verlauf.runden[verlauf.runden.length - 1];
    if (runde) zuletzt.push({ tab: "ueben", seite: runde.seite, zeit: runde.zeit });
  } catch (_) { /* ohne Verlauf starten: der Server meldet sich beim ersten Knopfdruck */ }
  if (!READER.offen || READER.pfad !== pfad) return;
  const dort = zuletzt.filter((z) => z.zeit).sort((a, b) => b.zeit - a.zeit)[0] || {};
  READER.seite = Math.min(seite || dort.seite || 1, READER.seiten || 9999);
  READER.tab = tab || dort.tab || (seite ? "ueben" : READER.tabs()[0]?.id || "ueben");
  if (!READER.offen || READER.pfad !== pfad || readerEl()) return; // zu, anderes Dokument oder Doppelklick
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
      <p class="reader-stand" id="reader-stand" role="status"></p>
      <div class="reader-knoepfe">
        <button class="knopf-hell" data-aktion="reader-claude" title="Öffnet Claude Desktop mit Kurs, Dokument, Seite und deinen letzten Fragen im Eingabefeld">${icon("funken", 16)} Mit Claude besprechen</button>
        <button class="knopf-hell" data-aktion="reader-extern">In Vorschau öffnen</button>
        <button class="knopf-hell" data-aktion="reader-schliessen" aria-label="Reader schließen (Esc)">${icon("schliessen", 16)} Schließen</button>
      </div>
    </header>
    <div class="reader-koerper">
      <div class="reader-seite" id="reader-seite"></div>
      <aside class="reader-leiste glas-stark" id="reader-leiste" aria-label="Fragen und üben"></aside>
    </div>`;
  document.body.append(huelle);
  document.body.classList.add("reader-offen");
  READER.rahmenNeu();
  READER.leisteZeichnen();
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
  READER.entwurfSenden();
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
  READER.antwortenLesen();
  READER.seite = neu;
  READER.fehler = "";
  READER.rahmenNeu();
  READER.leisteZeichnen();
  READER.fokus();
};

const readerDatum = (zeit) => new Date(zeit * 1000).toLocaleDateString("de-DE", { day: "numeric", month: "numeric" });

READER.statusText = function () {
  const { offen, richtig, gesamt, fehler } = READER.stand;
  if (!offen && !gesamt && !fehler) return "Noch nicht geübt";
  return [offen ? `${offen} ${offen === 1 ? "Übungsfrage" : "Übungsfragen"} offen` : "", gesamt ? `${richtig} von ${gesamt} richtig` : "",
    fehler ? `${fehler} Fehler offen` : ""].filter(Boolean).join(" · ");
};

// Fehlerliste des Dokuments: offene zuerst, erledigte gedämpft; Musterantwort aufklappbar, × entfernt den Eintrag
READER.fehlerlisteZeichnen = function () {
  if (!READER.fehlerliste.length) return "";
  const offen = READER.fehlerliste.filter((e) => !e.erledigt);
  const zeile = (e) => `
    <li class="reader-fehler-eintrag ${e.erledigt ? "ist-erledigt" : ""}">
      <p class="reader-frage-text">${esc(e.frage)} <span class="klein">(Seite ${e.seite})</span></p>
      <p class="klein">${e.erledigt ? "Erledigt" : `${e.falsch}× falsch · ${e.serie || 0} von 2 richtig wiederholt`}</p>
      <details><summary>Musterantwort</summary><p>${esc(e.musterantwort)}</p></details>
      <button class="icon-knopf klein-knopf" data-aktion="reader-fehler-loeschen" data-id="${esc(e.id)}"
        aria-label="Eintrag aus der Fehlerliste entfernen" title="Aus der Liste entfernen">${icon("schliessen", 14)}</button>
    </li>`;
  const geordnet = [...offen, ...READER.fehlerliste.filter((e) => e.erledigt)];
  return `<details class="reader-fehlerliste"><summary>Fehlerliste (${offen.length} offen)</summary>
    <ul class="reader-fehler-liste">${geordnet.map(zeile).join("")}</ul></details>`;
};

READER.rundeZeichnen = function (r) {
  const b = r.bewertung;
  const titel = r.art === "wiederholung"
    ? `Fehler wiederholen · ${readerDatum(r.zeit)}`
    : `${({ altklausur: "Altklausuraufgabe", uebung: "Passende Übung", claude: "Mit Claude geübt" })[r.art] || "Fragen"} zu Seite ${r.seite} · ${readerDatum(r.zeit)}`;
  const fragen = r.fragen.map((f, i) => {
    const urteil = b?.bewertung[i];
    return `
      <li class="reader-frage">
        <p class="reader-frage-text">${esc(f.frage)}${r.art === "altklausur" ? "" : ` <span class="klein">(Seite ${f.seite})</span>`}</p>
        ${f.quelle ? `<p class="klein">Quelle: ${esc(f.quelle)}</p>` : ""}
        <textarea class="eingabe" rows="${r.art === "altklausur" ? 6 : 3}" data-reader-runde="${esc(r.id)}" data-reader-antwort="${i}"
          aria-label="Antwort zu Frage ${i + 1}" placeholder="Deine Antwort …"
          ${READER.wartet || b ? "disabled" : ""}>${esc(r.antworten?.[i] || "")}</textarea>
        ${b ? "" : READER.sicherheitWahl(r, i)}
        ${urteil ? `<div class="reader-urteil urteil-${esc(urteil.urteil)}">${READER.rueckmeldung(urteil)}
          <details><summary>Musterantwort</summary><p>${esc(urteil.musterantwort)}</p></details></div>
          ${READER.themaZeile(r, i, urteil)}
          ${READER.nachfrageBlock(r, i)}` : ""}
      </li>`;
  }).join("");
  return `
    <section class="reader-runde" aria-label="${esc(titel)}">
      <div class="reader-runde-kopf">
        <h4>${esc(titel)}</h4>
        <button class="icon-knopf klein-knopf" data-aktion="reader-verwerfen" data-runde="${esc(r.id)}"
          aria-label="${esc(titel)} wegklicken" title="Wegklicken">${icon("schliessen", 14)}</button>
      </div>
      ${r.schwerpunkt ? `<p class="klein">Schwerpunkt: ${esc(r.schwerpunkt)}</p>` : ""}
      <ol class="reader-fragen">${fragen}</ol>
      ${b
        ? `<p class="reader-ergebnis">${b.richtig} von ${b.gesamt} richtig</p>`
        : `<button class="pille" data-aktion="reader-pruefen" data-runde="${esc(r.id)}" ${READER.wartet ? "disabled" : ""}>Antworten prüfen</button>`}
    </section>`;
};

// Freiwillig: Wie sicher war die Antwort? Ein zweiter Klick nimmt die Angabe zurück. Nur der Lernstand nutzt sie.
READER.sicherheitWahl = (r, i) => `
  <div class="reader-sicherheit" role="group" aria-label="Wie sicher bist du bei Frage ${i + 1}? (freiwillig)">
    <span>Wie sicher?</span>${[["sicher", "Sicher"], ["unsicher", "Unsicher"], ["geraten", "Geraten"]].map(([wert, name]) => `
    <button type="button" class="chip chip-klein" data-aktion="reader-sicher" data-runde="${esc(r.id)}" data-nr="${i}" data-wert="${wert}"
      aria-pressed="${r.sicherheit?.[i] === wert}" ${READER.wartet ? "disabled" : ""}>${name}</button>`).join("")}
  </div>`;

READER.sicherSetzen = function (knopf) {
  const { runde, nr, wert } = knopf.dataset;
  const r = READER.runden.find((x) => x.id === runde);
  if (!r || r.bewertung) return;
  r.sicherheit = r.fragen.map((_, i) => r.sicherheit?.[i] || "");
  r.sicherheit[nr] = r.sicherheit[nr] === wert ? "" : wert;
  knopf.parentElement.querySelectorAll("button").forEach((k) => k.setAttribute("aria-pressed", String(k.dataset.wert === r.sicherheit[nr])));
  entwurfRunde = runde;
  READER.entwurfSenden();
};

// Thema, unter dem die Antwort im Lernstand zählt. Die KI wählt es, deshalb ist es hier direkt änderbar (auch neu benennbar).
READER.themaZeile = function (r, i, urteil) {
  if (!urteil.ereignis) return ""; // ältere Runden und Übungen aus Claude: ändern unter „Meine Fehler“
  const art = urteil.fehlerart && urteil.fehlerart !== "Unklar" ? ` · ${esc(urteil.fehlerart)}` : "";
  return `<label class="reader-thema">Thema${urteil.zuordnung === "vermutet" ? " (vermutet)" : ""}
    <input class="eingabe" list="reader-themen" maxlength="80" value="${esc(urteil.thema || "")}" placeholder="ohne Zuordnung"
      data-reader-thema="${esc(urteil.ereignis)}" data-runde="${esc(r.id)}" data-nr="${i}" title="Ändern und Enter drücken">${art}</label>`;
};

READER.themaSetzen = async function (feld) {
  const urteil = READER.runden.find((x) => x.id === feld.dataset.runde)?.bewertung?.bewertung[feld.dataset.nr];
  const thema = feld.value.trim();
  if (!urteil || thema === (urteil.thema || "")) return;
  try {
    await api("/api/reader/lernstand", { method: "PATCH", body: { kurs: READER.pfad.split("/")[0], id: feld.dataset.readerThema, thema } });
    Object.assign(urteil, { thema, zuordnung: "bestaetigt" });
    if (thema && !READER.themen.includes(thema)) READER.themen.push(thema);
    zeigeToast(thema ? `Zählt jetzt zu „${thema}“` : "Ohne Zuordnung");
    feld.parentElement.firstChild.textContent = "Thema "; // nicht mehr vermutet; ohne Neuzeichnen bleiben Klappen offen
  } catch (fehler) {
    feld.value = urteil.thema || "";
    zeigeToast(fehler.message);
  }
};

// Gegliederte Rückmeldung (Stimmt, Passt ohne Beleg, Fehlt, Falsch); ältere Runden haben nur den einen Text
READER.rueckmeldung = function (urteil) {
  const teile = [["stimmt", "Stimmt"], ["zusatz", "Passt, steht nicht im Material"], ["fehlt", "Fehlt"], ["falsch", "Falsch"]].filter(([k]) => urteil[k]);
  if (!teile.length) return `<b>${esc(urteil.urteil)}</b> · ${esc(urteil.rueckmeldung)}`;
  return `<b>${esc(urteil.urteil)}</b>${teile.map(([k, name]) => `<p><b>${name}:</b> ${esc(urteil[k])}</p>`).join("")}`;
};

// Mini-Chat unter einer Bewertung: Rückfragen zu genau dieser Aufgabe, der Verlauf liegt in der Runde auf dem Server
const nachfrageSchluessel = (runde, nr) => `${READER.pfad}|${runde}|${nr}`;
const nachfrageStand = (schluessel) => (READER.nachfragen[schluessel] ||= { offen: false, text: "", wartet: "", fehler: "", ganz: false });

READER.nachfrageBlock = function (r, i) {
  const s = nachfrageStand(nachfrageSchluessel(r.id, i));
  const verlauf = r.nachfragen?.[i] || [];
  const ziel = `data-runde="${esc(r.id)}" data-nr="${i}"`;
  const offen = s.offen || verlauf.length || s.wartet;
  if (!offen) {
    return `<div class="reader-nachfrage" ${ziel}><button class="knopf-hell" data-aktion="reader-nachfrage-oeffnen" ${ziel}>${icon("funken", 14)} Nachfragen</button></div>`;
  }
  const beitraege = verlauf.map((n) => `
    <div class="chat-beitrag chat-nutzer">${esc(n.frage)}</div>
    <div class="chat-beitrag chat-claude"><div class="zf-md">${markdown(n.antwort)}</div>
      ${n.modell || n.ganz ? `<p class="chat-modell">${esc([n.modell, n.ganz ? "ganzes Dokument" : ""].filter(Boolean).join(" · "))}</p>` : ""}
      <button class="icon-knopf klein-knopf" data-aktion="reader-nachfrage-loeschen" ${ziel} data-id="${esc(n.id)}"
        aria-label="Rückfrage und Antwort löschen" title="Rückfrage und Antwort löschen">${icon("schliessen", 12)}</button></div>`).join("");
  return `<div class="reader-nachfrage" ${ziel}>
    ${beitraege}
    ${s.wartet ? `<div class="chat-beitrag chat-nutzer">${esc(s.wartet)}</div>
      <p class="chat-wartet" role="status">${icon("sync", 14)} Claude antwortet …</p>` : ""}
    ${s.fehler ? `<p class="reader-fehler" role="alert">${esc(s.fehler)}</p>` : ""}
    <div class="reader-nachfrage-wahl">
      <div class="segment" role="group" aria-label="Was Claude dazu liest">${[["", `Seite ${r.fragen[i].seite}`], ["1", "Ganzes Dokument"]].map(([wert, name]) => `
        <button type="button" class="segment-knopf" data-aktion="reader-nachfrage-umfang" ${ziel} data-ganz="${wert}" aria-pressed="${(s.ganz && !READER.gescannt) === Boolean(wert)}" ${wert && READER.gescannt ? 'disabled title="Gescanntes Dokument: nur seitenweise"' : ""}>${name}</button>`).join("")}</div>
      ${TIEFE.html("reader-tiefe")}
    </div>
    <div class="reader-nachfrage-eingabe">
      <textarea class="eingabe" rows="2" maxlength="2000" data-reader-nachfrage ${ziel} aria-label="Rückfrage zur Bewertung von Aufgabe ${i + 1}"
        placeholder="${verlauf.length ? "Weiter nachfragen …" : "z. B. Was genau ist daran falsch?"}">${esc(s.text)}</textarea>
      <button class="pille" data-aktion="reader-nachfrage-senden" ${ziel} ${s.wartet ? "disabled" : ""}>Senden</button>
    </div>
  </div>`;
};

// Nur diesen Block neu zeichnen, damit die Leiste nicht springt und andere Eingaben unberührt bleiben
READER.nachfrageZeichnen = function (runde, nr, fokus) {
  const block = document.querySelector(`#reader-leiste .reader-nachfrage[data-runde="${CSS.escape(runde)}"][data-nr="${nr}"]`);
  const r = READER.runden.find((x) => x.id === runde);
  if (!block || !r) return;
  const hatte = block.contains(document.activeElement);
  block.outerHTML = READER.nachfrageBlock(r, nr);
  const neu = document.querySelector(`#reader-leiste .reader-nachfrage[data-runde="${CSS.escape(runde)}"][data-nr="${nr}"]`);
  if (fokus || hatte) neu?.querySelector("textarea")?.focus({ preventScroll: true });
  if (fokus) neu?.scrollIntoView({ block: "nearest" });
};

READER.nachfrageOeffnen = function (runde, nr) {
  nachfrageStand(nachfrageSchluessel(runde, nr)).offen = true;
  READER.nachfrageZeichnen(runde, nr, true);
};

// Die Antwort gehört zur Aufgabe, auch wenn inzwischen ein anderes Dokument offen ist (der Server hat sie gespeichert)
const nachfrageUebernehmen = function (pfad, runde, nr, verlauf) {
  const r = READER.offen && READER.pfad === pfad && READER.runden.find((x) => x.id === runde);
  if (r) (r.nachfragen ||= {})[nr] = verlauf;
};

READER.nachfrageSenden = async function (runde, nr) {
  const pfad = READER.pfad;
  const s = nachfrageStand(nachfrageSchluessel(runde, nr));
  const text = s.text.trim();
  if (!text || s.wartet) return;
  Object.assign(s, { wartet: text, text: "", fehler: "" });
  READER.nachfrageZeichnen(runde, nr, true);
  try {
    const antwort = await api("/api/reader/nachfrage", { method: "POST", body: { pfad, runde, nr, text, ganz: s.ganz && !READER.gescannt, tiefe: TIEFE.waehlbar ? TIEFE.wert : "" } });
    nachfrageUebernehmen(pfad, runde, nr, antwort.nachfragen);
  } catch (fehler) {
    s.fehler = fehler.message;
    s.text ||= text; // die Frage bleibt zum erneuten Senden im Feld
  }
  s.wartet = "";
  s.offen = true;
  if (READER.offen && READER.pfad === pfad) READER.nachfrageZeichnen(runde, nr);
};

READER.nachfrageLoeschen = async function (runde, nr, id) {
  const pfad = READER.pfad;
  const s = nachfrageStand(nachfrageSchluessel(runde, nr));
  try {
    const antwort = await api(`/api/reader/nachfrage?pfad=${encodeURIComponent(pfad)}&runde=${encodeURIComponent(runde)}&nr=${nr}&id=${encodeURIComponent(id)}`, { method: "DELETE" });
    nachfrageUebernehmen(pfad, runde, nr, antwort.nachfragen);
    Object.assign(s, { fehler: "", offen: true });
  } catch (fehler) {
    s.fehler = fehler.message;
  }
  if (READER.offen && READER.pfad === pfad) READER.nachfrageZeichnen(runde, nr);
};

// Kurs des offenen Dokuments (für die Schalter „Bausteine in diesem Fach“)
READER.tabs = () => {
  const kurs = READER.pfad.split("/")[0];
  return FEATURES.readerTabs(Object.values(MODUL_DETAILS).find((d) => d.live && d.kurs === kurs));
};

// Leiste: Tabs („Fragen“ aus dem Baustein Chat, „Teste mich“), gemeinsame Seitenwahl, darunter der gewählte Tab.
// Der Rahmen bleibt beim Blättern stehen, damit getippter Text und Scrollstand des Tabs erhalten bleiben.
READER.leisteZeichnen = function () {
  const leiste = document.getElementById("reader-leiste");
  if (!leiste) return;
  const stand = document.getElementById("reader-stand");
  if (stand) stand.textContent = READER.statusText();
  const tabs = READER.tabs();
  if (!tabs.some((t) => t.id === READER.tab)) READER.tab = "ueben";
  if (!document.getElementById("reader-tab")) {
    leiste.innerHTML = `
      ${tabs.length ? `<div class="segment reader-tabs" role="group" aria-label="Seitenleiste">
        ${[...tabs, { id: "ueben", name: "Teste mich", icon: "funken" }].map((t) => `
          <button class="segment-knopf" data-aktion="reader-tab" data-tab="${esc(t.id)}">${icon(t.icon, 16)} ${esc(t.name)}</button>`).join("")}
      </div>` : `<h3>${icon("funken", 18)} Teste mich</h3>`}
      <div class="reader-seitenwahl">
        <button class="icon-knopf klein-knopf" data-aktion="reader-blaettern" data-schritt="-1" aria-label="Eine Seite zurück" title="Eine Seite zurück (← ↑)">${icon("pfeil", 16)}</button>
        <label title="Seite der PDF, nicht die auf der Folie gedruckte Nummer">Seite
          <input class="eingabe" id="reader-seitenfeld" type="number" min="1" max="${READER.seiten || 9999}" inputmode="numeric">
          ${READER.seiten ? `von ${READER.seiten}` : ""}</label>
        <button class="icon-knopf klein-knopf" data-aktion="reader-blaettern" data-schritt="1" aria-label="Eine Seite weiter" title="Eine Seite weiter (→ ↓)">${icon("pfeil", 16)}</button>
      </div>
      <p class="klein reader-hinweis">Scrollst du in der PDF selbst, trag die Seite hier ein.</p>
      <div class="reader-tab" id="reader-tab"></div>`;
  }
  leiste.querySelectorAll("[data-tab]").forEach((k) => k.setAttribute("aria-pressed", String(k.dataset.tab === READER.tab)));
  document.getElementById("reader-seitenfeld").value = READER.seite;
  const platz = document.getElementById("reader-tab");
  if (platz.dataset.zeigt !== READER.tab) {
    platz.replaceChildren();
    platz.dataset.zeigt = READER.tab;
  }
  if (READER.tab === "ueben") READER.uebenZeichnen(platz);
  else tabs.find((t) => t.id === READER.tab).zeichnen(platz, { pfad: READER.pfad, seite: READER.seite, seiten: READER.seiten });
};

READER.tabSetzen = function (id) {
  READER.antwortenLesen();
  READER.tab = id;
  READER.leisteZeichnen();
};

// Aus einem Tab oder dem Chat-Panel heraus zur Seite springen, mit `tab` und `schwerpunkt` gleich zum Üben
READER.zeigen = async function (pfad, seite, tab, schwerpunkt) {
  if (!READER.kannOeffnen(pfad)) return;
  if (!READER.offen || READER.pfad !== pfad) await READER.oeffnen(pfad, seite, tab);
  READER.antwortenLesen();
  if (schwerpunkt !== undefined) READER.schwerpunkt = schwerpunkt;
  if (tab) READER.tab = tab;
  if (seite && seite !== READER.seite) READER.seiteSetzen(seite);
  else READER.leisteZeichnen();
};

READER.uebenZeichnen = function (platz) {
  const neu = [...READER.runden].reverse(); // neueste zuerst
  const aelter = neu.slice(1);
  const wartetText = { import: "Aufgaben werden gelesen und gegen den PDF-Text geprüft. Das kann ein bis zwei Minuten dauern …", fragen: "Claude stellt Fragen …", altklausur: "Claude sucht eine Altklausuraufgabe …", uebung: "Passende Übung wird gesucht …", bewerten: "Claude prüft deine Antworten …" }[READER.wartet];
  platz.innerHTML = `
    <label class="reader-schwerpunkt">Schwerpunkt (optional)
      <input class="eingabe" id="reader-schwerpunkt" type="text" maxlength="200" value="${esc(READER.schwerpunkt)}"
        placeholder="z. B. vor allem Rechenaufgaben"></label>
    <div class="reader-start">
      <button class="pille" data-aktion="reader-fragen" ${READER.wartet ? "disabled" : ""}>Fragen zu Seite ${READER.seite}</button>
      <button class="knopf-hell" data-aktion="reader-uebung" ${READER.wartet ? "disabled" : ""}>Passende Übung</button>
      <button class="knopf-hell" data-aktion="reader-altklausur" ${READER.wartet ? "disabled" : ""}>Altklausuraufgabe</button>
      ${READER.stand.fehler ? `<button class="knopf-hell" data-aktion="reader-wiederholen" ${READER.wartet ? "disabled" : ""}>Fehler wiederholen (${READER.stand.fehler})</button>` : ""}
    </div>
    <details class="reader-import" ${READER.importOffen || READER.importMeldung ? "open" : ""}>
      <summary>Aufgaben aus diesem PDF übernehmen</summary>
      <p class="klein"><b>Aufgaben übernehmen</b> liest die Aufgaben einer Altklausur oder eines Übungsblatts wörtlich ein und prüft jede gegen den PDF-Text. Lösungen zählen nur mit Zitat aus der PDF; eine Lösungs-PDF mit ähnlichem Namen im selben Ordner wird mitgelesen.</p>
      <p class="klein"><b>Übungsfragen aus Folien</b> lässt die KI Fragen zu diesen Folien schreiben. Sie sind als KI-Übung gekennzeichnet und zählen nicht als Klausur.</p>
      <div class="reader-start">
        <button class="knopf-hell" data-aktion="reader-import" data-modus="aufgaben" ${READER.wartet ? "disabled" : ""}>Aufgaben übernehmen</button>
        <button class="knopf-hell" data-aktion="reader-import" data-modus="folien" ${READER.wartet ? "disabled" : ""}>Übungsfragen aus Folien</button>
      </div>
      <div class="reader-seitenwahl"><label>Folien von Seite <input class="eingabe" id="reader-import-von" type="number" min="1" inputmode="numeric" value="${esc(READER.importVon)}"></label>
        <label>bis <input class="eingabe" id="reader-import-bis" type="number" min="1" inputmode="numeric" value="${esc(READER.importBis)}"></label></div>
      ${READER.importMeldung ? `<p class="reader-ergebnis" role="status">${esc(READER.importMeldung)}</p>` : ""}
    </details>
    ${READER.wartet ? `<p class="chat-wartet" role="status">${icon("funken", 16)} ${wartetText}</p>` : ""}
    ${READER.fehler ? `<p class="reader-fehler" role="alert">${esc(READER.fehler)}</p>` : ""}
    <datalist id="reader-themen">${READER.themen.map((t) => `<option value="${esc(t)}">`).join("")}</datalist>
    ${neu.length ? READER.rundeZeichnen(neu[0]) : ""}
    ${READER.fehlerlisteZeichnen()}
    ${aelter.length ? `<details class="reader-frueher"><summary>Frühere Runden (${aelter.length})</summary>${aelter.map((r) => READER.rundeZeichnen(r)).join("")}</details>` : ""}`;
};

// Getippte Antworten in den Verlauf im Speicher übernehmen (vor jedem Neuzeichnen)
READER.antwortenLesen = function () {
  document.querySelectorAll("#reader-leiste [data-reader-antwort]").forEach((feld) => {
    const r = READER.runden.find((x) => x.id === feld.dataset.readerRunde);
    if (r && !r.bewertung) r.antworten[Number(feld.dataset.readerAntwort)] = feld.value;
  });
  const wunsch = document.getElementById("reader-schwerpunkt");
  if (wunsch) READER.schwerpunkt = wunsch.value;
};

// Anfrage zum offenen Dokument. Ist inzwischen ein anderes offen, gehört die Antwort nicht in diese Ansicht (der Server
// hat die Runde beim richtigen Dokument gespeichert). Liefert, ob das Dokument noch offen ist.
READER.anfragen = async function (weg, optionen) {
  const pfad = READER.pfad;
  const aktuell = () => READER.offen && READER.pfad === pfad;
  try {
    await READER.entwurfSenden(); // sonst käme der Verlauf ohne die zuletzt getippte Antwort zurück
    const antwort = await api(weg, optionen);
    if (aktuell()) READER.uebernehmen(antwort);
  } catch (fehler) {
    if (aktuell()) READER.fehler = fehler.message;
  }
  return aktuell();
};

READER.uebernehmen = function (antwort) {
  TIEFE.uebernehmen(antwort);
  if (antwort.gescannt !== undefined) READER.gescannt = antwort.gescannt;
  READER.runden = antwort.runden;
  READER.stand = antwort.stand;
  READER.fehlerliste = antwort.fehler || [];
  READER.themen = antwort.themen || [];
};

// Neue Runde: Fragen oder Altklausuraufgabe zur aktuellen Seite
READER.starten = async function (weg, art) {
  if (READER.wartet) return;
  READER.antwortenLesen();
  Object.assign(READER, { wartet: art, fehler: "" });
  READER.leisteZeichnen();
  const seite = READER.seite;
  if (!await READER.anfragen(`/api/reader/${weg}`, { method: "POST", body: { pfad: READER.pfad, seite, schwerpunkt: READER.schwerpunkt } })) return;
  READER.wartet = "";
  READER.leisteZeichnen();
  if (!READER.fehler) document.querySelector("#reader-leiste [data-reader-antwort]")?.focus();
};

// Wiederholungsrunde aus den offenen Fehlern dieses Dokuments (der Server fragt keine KI: die Fragen stehen schon da)
READER.wiederholen = async function () {
  if (READER.wartet) return;
  READER.antwortenLesen();
  READER.fehler = "";
  if (!await READER.anfragen("/api/reader/wiederholen", { method: "POST", body: { pfad: READER.pfad } })) return;
  READER.leisteZeichnen();
  if (!READER.fehler) document.querySelector("#reader-leiste [data-reader-antwort]")?.focus();
};

// PDF-Einstieg: Aufgaben übernehmen oder Folienfragen erzeugen. Der Server prüft gegen den PDF-Text und meldet, was blieb.
READER.importieren = async function (modus) {
  if (READER.wartet) return;
  READER.antwortenLesen();
  READER.importVon = document.getElementById("reader-import-von")?.value || "";
  READER.importBis = document.getElementById("reader-import-bis")?.value || "";
  Object.assign(READER, { wartet: "import", fehler: "", importMeldung: "", importOffen: true });
  READER.leisteZeichnen();
  const pfad = READER.pfad;
  const kurs = pfad.split("/")[0];
  const body = { pfad, modus };
  if (modus === "folien") {
    if (READER.importVon) body.von = Number(READER.importVon);
    if (READER.importBis) body.bis = Number(READER.importBis);
  }
  try {
    const antwort = await api(`/api/reader/aufgaben-import?kurs=${encodeURIComponent(kurs)}`, { method: "POST", body });
    if (antwort.schon) {
      READER.importMeldung = `Diese PDF ist schon importiert (${antwort.aufgaben} Aufgaben, ${antwort.belegt} mit belegter Lösung). Üben unter Probeklausur › Altklausuren.`;
    } else {
      const ohne = antwort.aufgaben - antwort.belegt;
      READER.importMeldung = `${antwort.aufgaben} Aufgaben übernommen, ${antwort.belegt} mit belegter Lösung${ohne ? `, ${ohne} ohne Lösung (unbewertet)` : ""}`
        + `${antwort.verworfen ? `. ${antwort.verworfen} nicht im PDF-Text auffindbar und verworfen` : ""}`
        + `${antwort.loesung ? `. Lösungen aus ${antwort.loesung.split("/").pop()}` : ""}. Üben unter Probeklausur › Altklausuren.`;
    }
  } catch (fehler) {
    READER.fehler = fehler.message;
  }
  if (READER.offen && READER.pfad === pfad) {
    READER.wartet = "";
    READER.leisteZeichnen();
  }
};

READER.fehlerLoeschen = async function (id) {
  READER.antwortenLesen();
  if (!await READER.anfragen(`/api/reader/fehler?pfad=${encodeURIComponent(READER.pfad)}&id=${encodeURIComponent(id)}`, { method: "DELETE" })) return;
  READER.leisteZeichnen();
};

READER.pruefen = async function (id) {
  if (READER.wartet) return;
  READER.antwortenLesen();
  const runde = READER.runden.find((r) => r.id === id);
  if (!runde) return;
  if (!runde.antworten.some((a) => String(a).trim())) {
    READER.fehler = "Schreib zu mindestens einer Frage eine Antwort.";
    READER.leisteZeichnen();
    return;
  }
  Object.assign(READER, { wartet: "bewerten", fehler: "" });
  READER.leisteZeichnen();
  if (!await READER.anfragen("/api/reader/bewerten", { method: "POST", body: { pfad: READER.pfad, runde: id, antworten: runde.antworten, sicherheit: runde.sicherheit || [] } })) return;
  READER.wartet = "";
  READER.leisteZeichnen();
};

// Wegklicken: sofort aus der Ansicht, dann auf dem Server
READER.verwerfen = async function (id) {
  READER.antwortenLesen();
  READER.runden = READER.runden.filter((r) => r.id !== id);
  READER.leisteZeichnen();
  if (!await READER.anfragen(`/api/reader/runde?pfad=${encodeURIComponent(READER.pfad)}&runde=${encodeURIComponent(id)}`, { method: "DELETE" })) return;
  READER.leisteZeichnen();
};

// Entwurf kurz nach dem Tippen sichern, nicht erst beim Verlassen des Felds: ⌘Q mitten im Satz verlöre sonst alles
let entwurfUhr = 0;
let entwurfRunde = ""; // Runde mit noch nicht gesicherter Eingabe
let entwurfLaeuft = Promise.resolve(); // Entwürfe nacheinander senden, damit der neueste zuletzt ankommt
READER.entwurfPlanen = function (feld) {
  if (entwurfRunde && entwurfRunde !== feld.dataset.readerRunde) READER.entwurfSenden();
  entwurfRunde = feld.dataset.readerRunde;
  clearTimeout(entwurfUhr);
  entwurfUhr = setTimeout(READER.entwurfSenden, 600);
};
READER.entwurfSenden = function () {
  clearTimeout(entwurfUhr);
  const id = entwurfRunde;
  entwurfRunde = "";
  if (!id) return entwurfLaeuft;
  READER.antwortenLesen();
  const r = READER.runden.find((x) => x.id === id);
  if (r && !r.bewertung) {
    const body = { pfad: READER.pfad, runde: r.id, antworten: [...r.antworten], sicherheit: r.sicherheit || [] };
    entwurfLaeuft = entwurfLaeuft.then(() => api("/api/reader/runde", { method: "PATCH", body })).catch(() => {});
  }
  return entwurfLaeuft;
};

// Kleine Anzeige an der Datei im Tab „Dokumente“, z. B. „Reader: 2 offen · 3 von 4 richtig“
function readerChip(m, f) {
  const stand = MODUL_DETAILS[m.id]?.features?.reader?.stand?.[f.pfad];
  if (!stand || (!stand.offen && !stand.gesamt && !stand.fehler)) return "";
  const text = [stand.offen ? `${stand.offen} offen` : "", stand.gesamt ? `${stand.richtig}/${stand.gesamt} richtig` : "",
    stand.fehler ? `${stand.fehler} Fehler` : ""].filter(Boolean).join(" · ");
  return `<span class="dok-status" title="Fragen im Reader">${icon("funken", 14)} ${esc(text)}</span>`;
}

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
  else if (e.target.dataset?.readerAntwort !== undefined) READER.entwurfSenden();
  else if (e.target.dataset?.readerThema !== undefined) READER.themaSetzen(e.target);
});
document.addEventListener("input", (e) => {
  if (e.target.dataset?.readerAntwort !== undefined) READER.entwurfPlanen(e.target);
  if (e.target.dataset?.readerNachfrage !== undefined) {
    nachfrageStand(nachfrageSchluessel(e.target.dataset.runde, e.target.dataset.nr)).text = e.target.value;
  }
});
document.addEventListener("keydown", (e) => { // Enter sendet, Umschalt+Enter macht eine neue Zeile (wie im Tab „Fragen“)
  if (e.target.dataset?.readerNachfrage === undefined || e.key !== "Enter" || e.shiftKey || e.isComposing) return;
  e.preventDefault();
  READER.nachfrageSenden(e.target.dataset.runde, Number(e.target.dataset.nr));
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && e.target.id === "reader-seitenfeld") READER.seiteSetzen(e.target.value);
});

// Claude Desktop mit Kurs, Dokument und Seite öffnen (Link claude://claude.ai/new?q=…, gesendet wird erst nach deiner Bestätigung).
// Klappt das Öffnen nicht, liegt der Auftragstext in der Zwischenablage.
async function claudeOeffnen(pfad, seite, fehlerId, gespraech = []) {
  try {
    const antwort = await api("/api/reader/claude", { method: "POST", body: { pfad, seite: seite || null, fehler_id: fehlerId || null, gespraech } });
    try { await navigator.clipboard?.writeText(antwort.text); } catch (_) { /* Zwischenablage nicht erlaubt */ }
    zeigeToast("Claude Desktop öffnet sich. Der Auftrag steht im Eingabefeld, Text auch in der Zwischenablage.");
  } catch (fehler) {
    zeigeToast(fehler.message);
  }
}

// =====================================================
// Seite #/fehler „Meine Fehler“: die Fehlerliste aller Kurse offen auf einer Seite (GET /api/reader/fehler)
// Zur Seite springen öffnet den Reader dort, „Nochmal üben“ stellt genau diese Frage neu (ohne KI-Aufruf),
// „Mit Claude“ nimmt Kurs, Dokument, Seite und den Fehler mit. Was Claude Desktop über MCP zurückmeldet
// (save_study_result), steht nach dem nächsten Öffnen der Seite hier.
// =====================================================

const FEHLER = { daten: null, lernstand: null, frisch: false, erledigte: false, fehler: "" };

FEHLER.laden = async function () {
  FEHLER.frisch = true;
  try {
    FEHLER.daten = await api("/api/reader/fehler");
    FEHLER.lernstand = (await api("/api/reader/lernstand")).kurse;
    FEHLER.fehler = "";
  } catch (f) {
    FEHLER.fehler = f.message;
  }
  if (location.hash.startsWith("#/fehler")) neuZeichnen();
};

FEHLER.eintrag = (id) => FEHLER.daten?.kurse.flatMap((k) => k.eintraege).find((e) => e.id === id);

FEHLER.zeile = function (e) {
  const datei = e.pfad.split("/").pop();
  const stand = e.erledigt ? "Erledigt" : `${e.falsch}× falsch · ${e.serie || 0} von 2 richtig wiederholt`;
  return `
    <li class="fehler-eintrag ${e.erledigt ? "ist-erledigt" : ""}">
      <p class="fehler-frage">${esc(e.frage)}</p>
      <p class="klein">${esc(datei)}, Seite ${e.seite}${e.quelle ? ` · ${esc(e.quelle)}` : ""} · ${stand}</p>
      ${e.letzte_antwort ? `<p class="klein">Deine Antwort: ${esc(e.letzte_antwort)}</p>` : ""}
      <details><summary>Rückmeldung und Musterantwort</summary>
        ${e.rueckmeldung ? `<p>${esc(e.rueckmeldung)}</p>` : ""}<p><b>${esc(e.musterantwort)}</b></p></details>
      <div class="fehler-knoepfe">
        <button class="knopf-hell" data-aktion="fehler-springen" data-id="${esc(e.id)}">Zur Seite ${e.seite}</button>
        ${e.erledigt ? "" : `<button class="pille" data-aktion="fehler-ueben" data-id="${esc(e.id)}">Nochmal üben</button>`}
        <button class="knopf-hell" data-aktion="fehler-claude" data-id="${esc(e.id)}">${icon("funken", 14)} Mit Claude</button>
        <button class="icon-knopf klein-knopf" data-aktion="fehler-loeschen" data-id="${esc(e.id)}"
          aria-label="Eintrag entfernen" title="Aus der Liste entfernen">${icon("schliessen", 14)}</button>
      </div>
    </li>`;
};

// Gemeinsamer Lernstand je Kurs und Thema (GET/PATCH /api/reader/lernstand): „belegt“ = bewertete Antworten,
// „gefragt“ = Fragen aus dem Chat (nur Hinweis). Vermutete Zuordnungen stehen darunter und lassen sich ändern.
FEHLER.lernstandKarte = function (k) {
  const zeile = (t) => {
    const b = t.belegt;
    const beleg = ["richtig", "teilweise", "falsch"].filter((v) => b[v]).map((v) => `${b[v]}× ${v}`).join(", ");
    return `<li class="lernstand-thema"><span class="lernstand-name">${esc(t.name)}</span>
      <span class="pille-klein lernstand-${esc(t.einschaetzung.replace(" ", "-"))}">${esc(t.einschaetzung)}</span>
      <span class="klein">${beleg ? `belegt: ${beleg}` : "nichts bewertet"}${t.fragen ? ` · nachgefragt: ${t.fragen}×` : ""}${t.vermutet ? " · Zuordnung teils vermutet" : ""}</span></li>`;
  };
  const optionen = (aktuell) => ["", ...k.alle_themen].map((t) =>
    `<option value="${esc(t)}" ${t === aktuell ? "selected" : ""}>${esc(t || "ohne Zuordnung")}</option>`).join("");
  const raten = k.zuordnen.length ? `<details class="lernstand-raten"><summary>${anzahl(k.zuordnen.length, "vermutete Zuordnung", "vermutete Zuordnungen")} prüfen</summary>
      <ul>${k.zuordnen.map((z) => `<li><span class="klein">${esc(z.art)}: ${esc(z.text.slice(0, 90))}</span>
        <select data-aktion="lernstand-zuordnen" data-kurs="${esc(k.kurs)}" data-id="${esc(z.id)}" aria-label="Thema ändern">${optionen(z.thema)}</select></li>`).join("")}</ul></details>` : "";
  const auffrischen = k.auffrischen.length ? `<div class="lernstand-auffrischen"><h3>Zum Auffrischen</h3>
      <p class="klein">Vorschläge von Claude, freiwillig. Frag dich kurz selbst ab, oder lass dich von Claude abfragen.</p>
      <ul>${k.auffrischen.map((a) => `<li><span class="lernstand-name">${esc(a.thema)}</span>
        <span class="klein">${esc(a.frage.slice(0, 90))}${a.grund ? ` · ${esc(a.grund)}` : ""}</span>
        <button class="knopf-hell" data-aktion="lernstand-gekonnt" data-kurs="${esc(k.kurs)}" data-thema="${esc(a.thema)}">Kann ich schon</button>
        <button class="knopf-hell" data-aktion="lernstand-gekonnt" data-verwerfen="1" data-kurs="${esc(k.kurs)}" data-thema="${esc(a.thema)}">Nicht nötig</button></li>`).join("")}</ul></div>` : "";
  return `<section class="widget glas">
      <div class="widget-kopf"><h2>Lernstand ${esc(k.kurs)}</h2></div>${auffrischen}
      <ul class="lernstand-liste">${k.themen.map(zeile).join("")}</ul>${raten}
      <a class="link-leise" href="#/einstellungen" data-lernkontext-zeigen="${esc(k.kurs)}">Was die KI davon erfährt</a></section>`;
};

function seiteFehler() {
  const kopf = `
    <header class="modul-kopf mit-aura">
      <div class="aura aura-klein" aria-hidden="true"></div>
      <div><p class="eyebrow">Alle Kurse</p><h1>Meine Fehler</h1></div>
    </header>`;
  if (!LIVE.aktiv) return `${kopf}<div class="platzhalter glas"><h2>Nur in der App</h2><p>Die Fehlerliste entsteht beim Üben im Reader.</p></div>`;
  if (!FEHLER.frisch) FEHLER.laden();
  if (FEHLER.fehler) return `${kopf}<p class="reader-fehler" role="alert">${esc(FEHLER.fehler)}</p>`;
  if (!FEHLER.daten) return `${kopf}<p class="klein" role="status">Lädt …</p>`;
  const { kurse, offen } = FEHLER.daten;
  const stand = (FEHLER.lernstand || []).filter((k) => k.themen.length).map(FEHLER.lernstandKarte).join("");
  if (!kurse.length && stand) return `${kopf}<p class="klein">Keine Fehler erfasst.</p><div class="fehler-gruppen">${stand}</div>`;
  if (!kurse.length) {
    return `${kopf}<div class="platzhalter glas"><h2>Noch keine Fehler</h2>
      <p>Falsche und teilweise richtige Antworten aus dem Reader, aus Probeklausuren und aus Übungen mit Claude Desktop landen hier, offen und mit Sprung zur Aufgabe.</p></div>`;
  }
  const sichtbar = (k) => k.eintraege.filter((e) => FEHLER.erledigte || !e.erledigt);
  const erledigt = kurse.reduce((n, k) => n + k.erledigt, 0);
  const gruppen = kurse.map((k) => ({ k, liste: sichtbar(k) })).filter((g) => g.liste.length).map(({ k, liste }) => `
    <section class="widget glas">
      <div class="widget-kopf"><h2>${esc(k.kurs)}</h2><span class="klein">${k.offen} offen${k.erledigt ? ` · ${k.erledigt} erledigt` : ""}</span></div>
      <ul class="fehler-liste">${liste.map(FEHLER.zeile).join("")}</ul>
    </section>`).join("");
  return `${kopf}
    <p class="fehler-stand" role="status">${offen ? `${anzahl(offen, "offener Fehler", "offene Fehler")} in ${anzahl(kurse.filter((k) => k.offen).length, "Kurs", "Kursen")}` : "Alle Fehler erledigt."}
      ${erledigt ? `<button class="knopf-hell" data-aktion="fehler-erledigte">${FEHLER.erledigte ? "Erledigte ausblenden" : `Erledigte zeigen (${erledigt})`}</button>` : ""}</p>
    <div class="fehler-gruppen">${gruppen || `<p class="klein">Keine offenen Fehler.</p>`}${stand}</div>`;
}

window.addEventListener("hashchange", () => { if (!location.hash.startsWith("#/fehler")) FEHLER.frisch = false; });

FEHLER.springen = function (id) {
  const e = FEHLER.eintrag(id);
  if (!e) return;
  if (READER.kannOeffnen(e.pfad)) READER.oeffnen(e.pfad, e.seite, "ueben");
  else api("/api/open", { method: "POST", body: { path: e.pfad } }).catch((f) => zeigeToast(f.message));
};

FEHLER.ueben = async function (id) {
  const e = FEHLER.eintrag(id);
  if (!e) return;
  try {
    await api("/api/reader/wiederholen", { method: "POST", body: { pfad: e.pfad, ids: [id] } });
  } catch (f) {
    zeigeToast(f.message);
    return;
  }
  FEHLER.frisch = false;
  if (READER.kannOeffnen(e.pfad)) READER.oeffnen(e.pfad, e.seite, "ueben"); // die neue Wiederholungsrunde steht oben in der Seitenleiste
  else zeigeToast("Die Wiederholungsrunde liegt im Reader bereit (nur für PDFs).");
};

FEHLER.loeschen = async function (id) {
  const e = FEHLER.eintrag(id);
  if (!e) return;
  try {
    await api(`/api/reader/fehler?pfad=${encodeURIComponent(e.pfad)}&id=${encodeURIComponent(id)}`, { method: "DELETE" });
    FEHLER.daten = await api("/api/reader/fehler");
  } catch (f) {
    zeigeToast(f.message);
  }
  neuZeichnen();
};

document.addEventListener("change", async (e) => {
  const el = e.target.closest?.('[data-aktion="lernstand-zuordnen"]');
  if (!el) return;
  try {
    await api("/api/reader/lernstand", { method: "PATCH", body: { kurs: el.dataset.kurs, id: el.dataset.id, thema: el.value } });
    FEHLER.lernstand = (await api("/api/reader/lernstand")).kurse;
  } catch (f) {
    zeigeToast(f.message);
  }
  neuZeichnen();
});

FEATURES.register({
  id: "reader",
  name: "Reader",
  kursTabs: [{
    id: "probeklausur", name: "Probeklausur", icon: "probeklausur", gruppe: "Lernen", rang: 40,
    nurLive: true, zeichnen: PROBEKLAUSUR.zeichnen,
  }, {
    id: "aufgabenpool", name: "Aufgabenpool", icon: "karten", gruppe: "Lernen", rang: 41,
    nurLive: true, fuer: (d) => Boolean(d?.features?.reader?.pool), zeichnen: AUFGABENPOOL.zeichnen,
  }],
  seiten: [{ id: "fehler", name: "Meine Fehler", icon: "funken", zeichnen: seiteFehler }],
  aktionen: {
    "fehler-springen": (ds) => FEHLER.springen(ds.id),
    "fehler-ueben": (ds) => FEHLER.ueben(ds.id),
    "fehler-claude": (ds) => { const e = FEHLER.eintrag(ds.id); if (e) claudeOeffnen(e.pfad, e.seite, e.id); },
    "fehler-loeschen": (ds) => FEHLER.loeschen(ds.id),
    "lernstand-gekonnt": async (ds) => {
      try {
        await api("/api/reader/lernstand/gekonnt", { method: "POST", body: { kurs: ds.kurs, thema: ds.thema, verwerfen: !!ds.verwerfen } });
        FEHLER.lernstand = (await api("/api/reader/lernstand")).kurse;
      } catch (f) {
        zeigeToast(f.message);
      }
      neuZeichnen();
    },
    "fehler-erledigte": () => { FEHLER.erledigte = !FEHLER.erledigte; neuZeichnen(); },
    "reader-sicher": (ds) => READER.sicherSetzen(document.querySelector(
      `#reader-leiste [data-aktion="reader-sicher"][data-runde="${CSS.escape(ds.runde)}"][data-nr="${ds.nr}"][data-wert="${ds.wert}"]`)),
    "reader-claude": () => {
      READER.antwortenLesen();
      claudeOeffnen(READER.pfad, READER.seite, null, READER.tabs().flatMap((t) => t.gespraech?.(READER.pfad) || []));
    },
    "reader-tab": (ds) => READER.tabSetzen(ds.tab),
    "reader-seite": (ds) => READER.zeigen(ds.pfad, Number(ds.seite) || undefined),
    "reader-ueben": (ds) => READER.zeigen(ds.pfad, Number(ds.seite) || undefined, "ueben", ds.schwerpunkt),
    "reader-schliessen": () => READER.schliessen(),
    "reader-extern": () => api("/api/open", { method: "POST", body: { path: READER.pfad } }).catch((f) => zeigeToast(f.message)),
    "reader-blaettern": (ds) => READER.seiteSetzen(READER.seite + Number(ds.schritt)),
    "reader-fragen": () => READER.starten("fragen", "fragen"),
    "reader-uebung": () => READER.starten("uebung", "uebung"),
    "reader-altklausur": () => READER.starten("altklausur", "altklausur"),
    "reader-wiederholen": () => READER.wiederholen(),
    "reader-import": (ds) => READER.importieren(ds.modus),
    "reader-fehler-loeschen": (ds) => READER.fehlerLoeschen(ds.id),
    "reader-pruefen": (ds) => READER.pruefen(ds.runde),
    "reader-nachfrage-umfang": (ds) => {
      nachfrageStand(nachfrageSchluessel(ds.runde, Number(ds.nr))).ganz = Boolean(ds.ganz);
      READER.nachfrageZeichnen(ds.runde, Number(ds.nr));
    },
    "reader-tiefe": (ds) => { // gilt für alle Mini-Chats, also alle neu zeichnen
      TIEFE.wert = ds.tiefe;
      document.querySelectorAll("#reader-leiste .reader-nachfrage").forEach((b) => READER.nachfrageZeichnen(b.dataset.runde, Number(b.dataset.nr)));
    },
    "reader-nachfrage-oeffnen": (ds) => READER.nachfrageOeffnen(ds.runde, Number(ds.nr)),
    "reader-nachfrage-senden": (ds) => READER.nachfrageSenden(ds.runde, Number(ds.nr)),
    "reader-nachfrage-loeschen": (ds) => READER.nachfrageLoeschen(ds.runde, Number(ds.nr), ds.id),
    "reader-verwerfen": (ds) => READER.verwerfen(ds.runde),
  },
});
