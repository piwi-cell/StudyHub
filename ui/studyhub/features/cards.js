// =====================================================
// Baustein „Karteikarten“ (Tab im Kurs, Kachel in der Übersicht): Lernrunde mit SM-2, Anki, Textdateien
//
// Daten: /api/studyhub → details[<Modul>].features.cards = { liste, faellig, gesamt, naechste }
// (server/features/cards/). Jede Karte nennt ihre Datei (pfad); Thema und Lernplan-Eintrag ordnet
// kartenVon() hier zu. Beispieldaten (daten.js) bringen d.karten schon fertig mit.
// Bewerten: POST /api/cards/review; Anki: /api/anki/status|import|export; Textdatei: /api/cards/import|export.
// Löschen: DELETE /api/cards/<id> (KI-Karten werden ausgeblendet), POST /api/cards/delete-origin (ganzer Import).
// Tasten in der Lernrunde: Leertaste = umdrehen, 1/2/3 = Nochmal/Schwer/Gewusst.
// =====================================================

const KARTEN = {
  runde: null, // laufende Lernrunde { modul, filter, stapel, index, aufgedeckt, gewusst, nochmal, … }
  anki: null, // { ready, decks, hinweis } von /api/anki/status, erst nach Klick geladen
  ankiLaeuft: false,
  ankiDeck: "", // zuletzt gewähltes Deck, bleibt nach dem Neuzeichnen ausgewählt
  loeschen: null, // Karten-ID bzw. „quelle:<Herkunft>“, die nach dem ersten Klick auf Bestätigung wartet
};

// Stapel eines Kurses im Format der Oberfläche (d.karten); bei echten Kursen einmal je Laden berechnet
function kartenVon(d) {
  if (d.karten) return d.karten;
  const s = d.features?.cards || { liste: [], faellig: 0, gesamt: 0, naechste: null };
  const themaNr = Object.fromEntries(d.themen.map((t) => [t.pfad, t.nr]));
  const eintragId = Object.fromEntries([...d.lernplan.kapitel.flatMap((k) => k.eintraege),
    ...d.lernplan.bereiche.flatMap((b) => b.aufgaben)].map((e) => [e.pfad, e.id]));
  const liste = s.liste.map((k) => ({
    ...k,
    thema: themaNr[k.pfad] || 0, // 0: eigene und Anki-Karten
    lernplan: k.lernplan ? eintragId[k.lernplan] || null : null,
    formel: k.formel?.text ? k.formel : null, // KI-Karten haben keine eigene Formel
  }));
  const erste = liste[0];
  const thema = erste && d.themen.find((t) => t.nr === erste.thema);
  d.karten = {
    faellig: s.faellig, gesamt: s.gesamt, naechste: s.naechste, liste,
    beispielFrage: erste ? erste.frage : "Noch keine Karten",
    beispielThema: thema ? `Thema ${thema.nr} · ${thema.titel}` : erste ? erste.quelle : "",
    runde: { gewusst: 0, nochmal: 0 },
  };
  return d.karten;
}

// Bewertung speichern (SM-2 auf dem Server) und den Lernstand der Karte sofort nachziehen
async function karteSpeichern(modulId, karte, wert) {
  if (!LIVE.aktiv || !karte.id) return; // Beispielkarten haben keinen Lernstand
  try {
    const r = await api("/api/cards/review", { method: "POST", body: { id: karte.id, bewertung: wert } });
    Object.assign(karte, { neu: false, faellig: false, inTagen: r.inTagen });
    const d = MODUL_DETAILS[modulId];
    d.karten.faellig = d.karten.liste.filter((k) => k.faellig !== false).length;
  } catch (fehler) {
    zeigeToast(`Bewertung nicht gespeichert: ${fehler.message}`);
  }
}

// ---------- Kachel „Karteikarten“ (Tab „Übersicht“) ----------

function widgetKarteikarten(m, d) {
  const k = kartenVon(d);
  if (!k.gesamt) {
    return `
      <article class="widget glas widget-karten">
        ${widgetKopf("Karteikarten", "karten", m.id, "karteikarten")}
        <p>Noch keine Karteikarten. Sie entstehen aus der Zusammenfassung.</p>
        <a class="pille" href="#/modul/${m.id}/zusammenfassung">Zur Zusammenfassung ${icon("pfeil", 18)}</a>
      </article>`;
  }
  const ersteKarte = k.liste.find((x) => x.frage === k.beispielFrage) || k.liste[0];
  const thema = d.themen.find((t) => t.nr === ersteKarte.thema);
  return `
    <article class="widget glas widget-karten">
      ${widgetKopf("Karteikarten", "karten", m.id, "karteikarten")}
      <div class="karten-stapel" aria-hidden="true">
        <span></span><span></span>
        <div class="karte-vorschau">
          <span class="mini">${thema ? `Thema ${thema.nr} · ${thema.titel}` : ersteKarte.quelle}</span>
          ${k.beispielFrage}
        </div>
      </div>
      <div>
        <p class="karten-zahl"><span class="zahl-gross">${k.faellig}</span><span>fällig</span></p>
        <p class="klein">von ${k.gesamt} Karten${k.faellig || k.naechste == null ? "" : ` · nächste in ${k.naechste} T.`}</p>
      </div>
      <a class="pille" href="#/modul/${m.id}/karteikarten">Lernen starten ${icon("pfeil", 18)}</a>
    </article>`;
}

// ---------- Tab „Karteikarten“ ----------

// Neue Lernrunde für ein Thema (oder alle) vorbereiten. Ohne „alle“ nur fällige und neue Karten
// (Lernstand nach SM-2 vom Server; Beispielkarten haben keinen und gelten als fällig).
function neueRunde(modulId, filter = "alle", zaehlerBehalten = false, alleKarten = false) {
  const d = MODUL_DETAILS[modulId];
  kartenVon(d);
  const alt = KARTEN.runde;
  const imThema = d.karten.liste.filter((k) => filter === "alle" || k.thema === Number(filter));
  KARTEN.runde = {
    modul: modulId,
    filter,
    alleKarten,
    imThema: imThema.length,
    stapel: alleKarten ? imThema : imThema.filter((k) => k.faellig !== false),
    index: 0,
    aufgedeckt: false,
    gewusst: zaehlerBehalten && alt ? alt.gewusst : d.karten.runde.gewusst,
    nochmal: zaehlerBehalten && alt ? alt.nochmal : d.karten.runde.nochmal,
    daten: d.karten, // Stapel, aus dem die Runde stammt
  };
}

function tabKarteikarten(m, d) {
  kartenVon(d);
  const werkzeuge = d.live ? kartenWerkzeuge(m, d) : "";
  if (!d.karten.liste.length) {
    return `
      <div class="platzhalter glas">
        <div class="platzhalter-icon">${icon("karten", 28)}</div>
        <h2>Noch keine Karteikarten</h2>
        <p>Karteikarten entstehen aus der Zusammenfassung: Thema öffnen und „Karten erstellen“ wählen.
          ${d.live ? "Oder Karten aus Anki bzw. einer Textdatei übernehmen." : ""}</p>
        <a class="pille" href="#/modul/${m.id}/zusammenfassung">Zur Zusammenfassung ${icon("pfeil", 18)}</a>
      </div>
      ${werkzeuge}`;
  }
  // Neue Runde beim Kurswechsel; nach neu geladenen Daten (Bewertung, Import) mit denselben Zählern weiter
  if (!KARTEN.runde || KARTEN.runde.modul !== m.id) neueRunde(m.id);
  else if (KARTEN.runde.daten !== d.karten) neueRunde(m.id, KARTEN.runde.filter, true, KARTEN.runde.alleKarten);
  const k = KARTEN.runde;
  const gesamt = k.stapel.length;
  const offen = Math.max(0, gesamt - k.index);

  const eigene = d.karten.liste.some((x) => x.thema === 0)
    ? [{ id: "0", name: "Eigene & Anki" }] : [];
  const filter = [{ id: "alle", name: "Alle Themen" }, ...d.themen.map((t) => ({ id: String(t.nr), name: `${t.nr} ${t.titel}` })), ...eigene]
    .map((f) => `<button class="segment-knopf" data-aktion="karten-filter" data-wert="${f.id}" data-fokus="kfilter-${f.id}"
      aria-pressed="${k.filter === f.id}">${f.name}</button>`)
    .join("");

  const statistik = `
    <div class="runde-stats" aria-label="Diese Runde">
      <span class="mini-titel">Diese Runde</span>
      <span><i class="ampel-punkt ampel-sitzt"></i><b>${k.gewusst}</b> gewusst</span>
      <span><i class="ampel-punkt ampel-nochmal"></i><b>${k.nochmal}</b> nochmal</span>
      <span><i class="ampel-punkt ampel-offen"></i><b>${offen}</b> offen</span>
    </div>`;

  // Nichts fällig (und noch nichts geübt): Hinweis auf die nächste Wiederholung
  if (!k.stapel.length) {
    const naechste = d.karten.naechste;
    return `
      <div class="tab-inhalt">
        <div class="segment segment-scroll" role="group" aria-label="Nach Thema filtern">${filter}</div>
        <div class="karte-buehne mit-aura">
          <div class="aura" aria-hidden="true"></div>
          <div class="karte glas karte-fertig">
            <span class="platzhalter-icon">${icon("haken", 28)}</span>
            <h2>Heute nichts fällig</h2>
            <p>${naechste == null ? "Alle Karten sind wiederholt." : naechste <= 1 ? "Die nächsten Karten sind morgen fällig." : `Die nächsten Karten sind in ${naechste} Tagen fällig.`}
              Du kannst trotzdem alle ${k.imThema} Karten üben; das verschiebt ihre Termine.</p>
            <button class="pille" data-aktion="karten-alle-ueben">Trotzdem alle üben</button>
          </div>
        </div>
        ${werkzeuge}
      </div>`;
  }

  // Stapel leer → Runde geschafft
  if (k.index >= k.stapel.length) {
    return `
      <div class="tab-inhalt">
        <div class="segment segment-scroll" role="group" aria-label="Nach Thema filtern">${filter}</div>
        <div class="karte-buehne mit-aura">
          <div class="aura" aria-hidden="true"></div>
          <div class="karte glas karte-fertig">
            <span class="platzhalter-icon">${icon("haken", 28)}</span>
            <h2>Runde geschafft!</h2>
            <p>${k.gewusst} gewusst · ${k.nochmal} nochmal. „Nochmal“-Themen stehen jetzt im Lernplan.</p>
            <button class="pille" data-aktion="karten-neue-runde">Neue Runde starten</button>
          </div>
        </div>
        ${statistik}
        ${werkzeuge}
      </div>`;
  }

  const karte = k.stapel[k.index];
  const thema = d.themen.find((t) => t.nr === karte.thema); // fehlt bei eigenen und Anki-Karten
  const position = k.index + 1;
  const etikett = thema ? `Thema ${thema.nr} · ${thema.titel}` : karte.quelle;
  const zustandKarte = karte.neu ? "neu" : karte.faellig === false ? `erst in ${karte.inTagen} T. fällig` : "fällig";

  const vorne = `
    <div class="karte glas" aria-live="polite">
      <div class="karte-oben">
        <span class="mini">${etikett}${karte.faellig === undefined ? "" : ` · ${zustandKarte}`}</span>
        <button class="icon-knopf" data-aktion="karte-vorlesen" aria-label="Frage vorlesen">${icon("lautsprecher", 18)}</button>
      </div>
      <h2 class="karte-frage">${karte.frage}</h2>
      <span class="mini karte-hinweis">Erst selbst überlegen, dann umdrehen</span>
    </div>`;

  const hinten = `
    <div class="karte glas karte-hinten" aria-live="polite">
      <div class="karte-oben">
        <span class="mini">Antwort · ${karte.frage}</span>
        <button class="icon-knopf" data-aktion="karte-vorlesen" aria-label="Antwort vorlesen">${icon("lautsprecher", 18)}</button>
      </div>
      ${karte.formel ? `<div class="formel-ausdruck karte-formel">${formelAusdruck(karte.formel)}</div>` : ""}
      <p class="karte-antwort">${karte.antwort}</p>
      <p class="quelle">${icon("dokument", 14)} Quelle: ${karte.quelle}</p>
    </div>`;

  const aktionen = k.aufgedeckt
    ? `
      <div class="bewertungen" role="group" aria-label="Wie gut wusstest du es?">
        <button class="bewertung bewertung-nochmal" data-aktion="karte-bewerten" data-wert="nochmal" data-fokus="bew-nochmal">Nochmal <kbd>1</kbd></button>
        <button class="bewertung bewertung-schwer" data-aktion="karte-bewerten" data-wert="schwer" data-fokus="bew-schwer">Schwer <kbd>2</kbd></button>
        <button class="bewertung bewertung-gewusst" data-aktion="karte-bewerten" data-wert="gewusst" data-fokus="bew-gewusst">Gewusst <kbd>3</kbd></button>
      </div>`
    : `<button class="pille pille-gross" data-aktion="karte-aufdecken" data-fokus="aufdecken">Antwort zeigen <kbd>Leertaste</kbd></button>`;

  return `
    <div class="tab-inhalt">
      <div class="karten-kopf">
        ${thema ? `<a class="hinweis-chip" href="#/modul/${m.id}/zusammenfassung" data-aktion="thema-waehlen" data-modul="${m.id}" data-nr="${thema.nr}">
          ${icon("zusammenfassung", 16)} basiert auf Zusammenfassung · Thema ${thema.nr}
        </a>` : `<span class="hinweis-chip">${icon("karten", 16)} ${karte.quelle}</span>`}
        <span class="klein">Karte <b>${position}</b> von ${gesamt}${k.alleKarten ? "" : " fälligen"}</span>
      </div>
      <div class="segment segment-scroll" role="group" aria-label="Nach Thema filtern">${filter}</div>

      <div class="karte-buehne mit-aura">
        <div class="aura" aria-hidden="true"></div>
        ${k.aufgedeckt ? hinten : vorne}
      </div>

      <div class="karte-aktionen">${aktionen}</div>

      <div class="karten-fuss">
        ${statistik}
        <span>
          <button class="link-leise" data-aktion="karte-melden">${icon("flagge", 14)} Karte als falsch melden</button>
          ${d.live && karte.id ? `· <button class="link-leise ${KARTEN.loeschen === karte.id ? "link-warnung" : ""}" data-aktion="karte-loeschen" data-modul="${m.id}" data-id="${karte.id}">
            ${KARTEN.loeschen === karte.id ? "Wirklich löschen? Nochmal klicken" : "Karte löschen"}</button>` : ""}
        </span>
      </div>
      ${werkzeuge}
    </div>`;
}

function karteBewerten(wert) {
  const k = KARTEN.runde;
  const karte = k.stapel[k.index];
  k.aufgedeckt = false;
  karteSpeichern(k.modul, karte, wert); // bei echten Kursen auf dem Server speichern

  if (wert === "gewusst" || wert === "schwer") {
    // Schwer zählt als gewusst; der Abstand bis zur nächsten Wiederholung wächst nur langsamer
    k.gewusst++;
    k.index++;
  } else {
    // „Nochmal“-Karten markieren das Thema im Lernplan (eigene und Anki-Karten haben keinen Eintrag)
    k.nochmal++;
    k.index++;
    const eintrag = karte.lernplan ? findeEintrag(k.modul, karte.lernplan) : null;
    if (eintrag) {
      setzeStatus(k.modul, karte.lernplan, "nochmal");
      zeigeToast(`${eintrag.nr} ${nurText(eintrag.titel)} im Lernplan auf „nochmal üben“ gesetzt`);
    }
  }
  neuZeichnen("aufdecken");
}

// ---------- Anki und Textdateien (nur echte Kurse) ----------

function kartenWerkzeuge(m, d) {
  const a = KARTEN.anki;
  const anki = !a
    ? `<button class="knopf-hell" data-aktion="karten-anki-verbinden" data-modul="${m.id}">${icon("sync", 16)} Mit Anki verbinden</button>`
    : !a.ready
      ? `<p class="klein">${esc(a.hinweis)}. Danach Anki geöffnet lassen.</p>
         <button class="knopf-hell" data-aktion="karten-anki-verbinden" data-modul="${m.id}">${icon("sync", 16)} Erneut versuchen</button>`
      : `<select id="anki-deck" class="eingabe auswahl" aria-label="Anki-Deck">${a.decks.map((x) => `<option ${x === KARTEN.ankiDeck ? "selected" : ""}>${esc(x)}</option>`).join("")}</select>
         <button class="knopf-hell" data-aktion="karten-anki-import" data-modul="${m.id}" ${KARTEN.ankiLaeuft ? "disabled" : ""}>${icon("plus", 16)} Deck übernehmen</button>
         <button class="knopf-hell" data-aktion="karten-anki-export" data-modul="${m.id}" ${KARTEN.ankiLaeuft || !d.karten.gesamt ? "disabled" : ""}>${icon("pfeil", 16)} Alle Karten nach Anki</button>`;
  return `
    <section class="karten-werkzeuge glas" aria-label="Anki und Textdateien">
      <div class="werkzeug-reihe">
        <span class="mini-titel">Anki</span>
        ${anki}
      </div>
${(d.features?.cards?.herkuenfte || []).length ? `
      <div class="werkzeug-reihe">
        <span class="mini-titel">Eigene Karten</span>
        ${d.features.cards.herkuenfte.map((h) => {
          const schluessel = `quelle:${h.roh}`;
          return `<button class="knopf-hell ${KARTEN.loeschen === schluessel ? "knopf-warnung" : ""}" data-aktion="karten-herkunft-loeschen" data-modul="${m.id}" data-quelle="${esc(h.roh)}">
            ${KARTEN.loeschen === schluessel ? `${h.anzahl} Karten wirklich löschen?` : `${h.quelle} (${h.anzahl}) löschen`}</button>`;
        }).join("")}
      </div>` : ""}
      <div class="werkzeug-reihe">
        <span class="mini-titel">Textdatei</span>
        <button class="knopf-hell" data-aktion="karten-textimport" data-modul="${m.id}">${icon("plus", 16)} Importieren</button>
        <button class="knopf-hell" data-aktion="karten-textexport" data-modul="${m.id}" ${d.karten.gesamt ? "" : "disabled"}>${icon("dokument", 16)} Für Anki exportieren</button>
        <span class="klein">Eine Karte pro Zeile, Vorder- und Rückseite durch Tabulator getrennt (Anki: „Notizen als Text“)</span>
      </div>
    </section>`;
}

function kartenTextWaehlen(modulId) {
  const d = MODUL_DETAILS[modulId];
  const eingabe = document.createElement("input");
  eingabe.type = "file";
  eingabe.accept = ".txt,.tsv,.csv";
  eingabe.addEventListener("change", async () => {
    const datei = eingabe.files[0];
    if (!datei) return;
    const form = new FormData();
    form.append("kurs", d.kurs);
    form.append("file", datei, datei.name);
    try {
      const antwort = await fetch("/api/cards/import", { method: "POST", headers: { "x-app-token": LIVE.token }, body: form });
      const r = await antwort.json().catch(() => ({}));
      if (!antwort.ok) throw new Error(r.detail || `Fehler ${antwort.status}`);
      await LIVE.laden();
      neuZeichnen();
      zeigeToast(`${r.neu} Karten übernommen${r.doppelt ? `, ${r.doppelt} schon vorhanden` : ""}`);
    } catch (fehler) {
      zeigeToast(`Import fehlgeschlagen: ${fehler.message}`);
    }
  });
  eingabe.click();
}

// ---------- Knöpfe im Tab „Zusammenfassung“ ----------

function kartenKnopf(m, d, t) {
  if (d.live) {
    const laeuft = LIVE.laedt === `flashcards-${t.dateiId}`;
    const hat = kartenVon(d).liste.some((k) => k.pfad === t.pfad);
    return `<button class="pille" data-aktion="karten-zum-thema" data-modul="${m.id}" data-nr="${t.nr}" ${LIVE.laedt ? "disabled" : ""}>
      ${icon(laeuft ? "sync" : "karten", 18)} ${laeuft ? "Karten werden erstellt …" : hat ? "Karten lernen" : "Karten erstellen"}</button>`;
  }
  const laeuft = zustand.zfLaedt === "karten";
  return `<button class="pille" data-aktion="karten-erstellen" data-modul="${m.id}" data-nr="${t.nr}" ${laeuft ? "disabled" : ""}>
    ${icon(laeuft ? "sync" : "karten", 18)} ${laeuft ? "Karten werden erstellt …" : "Karten erstellen"}</button>`;
}

function kartenWeitergeben(m, d, t) {
  if (!d.live || !kartenVon(d).liste.some((k) => k.pfad === t.pfad)) return "";
  return `· <button class="link-leise" data-aktion="live-teilen" data-id="${t.dateiId}" data-aufgabe="flashcards" data-ziel="telegram">Karten an Telegram</button>`;
}

// ---------- Anmeldung ----------

FEATURES.register({
  id: "cards",
  kursTabs: [{ id: "karteikarten", name: "Karteikarten", icon: "karten", gruppe: "Lernen", rang: 10, zeichnen: tabKarteikarten }],
  name: "Karteikarten",
  widgets: [{ id: "karteikarten", rang: 20, zeichnen: widgetKarteikarten }],
  themaKnoepfe: [
    { ort: "aktionen", zeichnen: kartenKnopf },
    { ort: "weitergabe", zeichnen: kartenWeitergeben },
  ],
  aktionen: {
    // Beispielmodul: KI-Aufruf nur simuliert
    "karten-erstellen": (ds) => {
      zustand.zfLaedt = "karten";
      neuZeichnen();
      const anzahl = kartenVon(MODUL_DETAILS[ds.modul]).liste.filter((k) => k.thema === Number(ds.nr)).length;
      setTimeout(() => {
        zustand.zfLaedt = null;
        neueRunde(ds.modul, ds.nr, true);
        zeigeToast(`${anzahl} Karten zu Thema ${ds.nr} erstellt`);
        location.hash = `#/modul/${ds.modul}/karteikarten`;
      }, 1500);
    },
    // Echter Kurs: vorhandene Karten lernen, sonst erst von der KI erstellen lassen
    "karten-zum-thema": async (ds) => {
      const d = MODUL_DETAILS[ds.modul];
      const thema = d.themen.find((t) => t.nr === Number(ds.nr));
      const hat = kartenVon(d).liste.some((k) => k.pfad === thema.pfad);
      const nr = hat ? thema.nr : await kiAusfuehren(ds.modul, thema.dateiId, "flashcards");
      if (!nr) return;
      neueRunde(ds.modul, String(nr), true);
      location.hash = `#/modul/${ds.modul}/karteikarten`;
    },
    "karten-filter": (ds) => {
      neueRunde(KARTEN.runde.modul, ds.wert, true);
      neuZeichnen();
    },
    "karte-aufdecken": () => {
      KARTEN.runde.aufgedeckt = true;
      neuZeichnen("bew-gewusst");
    },
    "karte-bewerten": (ds) => karteBewerten(ds.wert),
    "karte-vorlesen": () => {
      const k = KARTEN.runde;
      const karte = k.stapel[k.index];
      const formel = karte.formel ? `${nurText(formelAusdruck(karte.formel))}. ` : "";
      vorlesen(nurText(k.aufgedeckt ? `${formel}${karte.antwort}` : karte.frage));
    },
    "karten-alle-ueben": () => {
      neueRunde(KARTEN.runde.modul, KARTEN.runde.filter, true, true);
      neuZeichnen();
    },
    "karten-neue-runde": () => {
      const modul = KARTEN.runde.modul;
      KARTEN.runde = null;
      neueRunde(modul);
      KARTEN.runde.gewusst = 0;
      KARTEN.runde.nochmal = 0;
      neuZeichnen();
    },
    "karte-melden": () => zeigeToast("Danke! Die Karte wird geprüft."),
    // Zweistufig ohne Dialogfenster: erster Klick fragt nach, zweiter löscht; nach 4 s verfällt die Nachfrage
    "karte-loeschen": (ds) => kartenLoeschen(ds.id, () => api(`/api/cards/${ds.id}`, { method: "DELETE" })
      .then((r) => (r.art === "ki" ? "Karte gelöscht (erscheint auch nach neuem Erstellen nicht mehr)" : "Karte gelöscht"))),
    "karten-herkunft-loeschen": (ds) => kartenLoeschen(`quelle:${ds.quelle}`, () => api("/api/cards/delete-origin",
      { method: "POST", body: { kurs: MODUL_DETAILS[ds.modul].kurs, quelle: ds.quelle } })
      .then((r) => `${r.geloescht} Karten gelöscht`)),
    "karten-anki-verbinden": async () => {
      KARTEN.anki = await api("/api/anki/status").catch((f) => ({ ready: false, decks: [], hinweis: f.message }));
      neuZeichnen();
    },
    "karten-anki-import": (ds) => ankiAustausch(ds, true),
    "karten-anki-export": (ds) => ankiAustausch(ds, false),
    "karten-textimport": (ds) => kartenTextWaehlen(ds.modul),
    "karten-textexport": (ds) => {
      api("/api/cards/export", { method: "POST", body: { kurs: MODUL_DETAILS[ds.modul].kurs } })
        .then((r) => zeigeToast(`${r.karten} Karten in „Downloads/${r.datei}“ gespeichert`))
        .catch((f) => zeigeToast(f.message));
    },
  },
  // Lernrunde: Leertaste = umdrehen, 1/2/3 = bewerten
  tasten: (event, route) => {
    const k = KARTEN.runde;
    if (route.tab !== "karteikarten" || !k || k.index >= k.stapel.length) return false;
    if (event.target.closest("input, textarea, [contenteditable]")) return false;
    const aufKnopf = event.target.closest("button, a"); // dort löst die Leertaste schon selbst einen Klick aus
    if (event.key === " " && !k.aufgedeckt && !aufKnopf) {
      event.preventDefault();
      k.aufgedeckt = true;
      neuZeichnen();
      return true;
    }
    if (k.aufgedeckt && ["1", "2", "3"].includes(event.key)) {
      karteBewerten({ 1: "nochmal", 2: "schwer", 3: "gewusst" }[event.key]);
      return true;
    }
    return false;
  },
  tour: [{ ziel: '.tab[href$="/karteikarten"]', text: "Karteikarten mit Wiederholung nach Plan, auch aus Anki." }],
});

let loeschenTimer = null;
async function kartenLoeschen(schluessel, ausfuehren) {
  clearTimeout(loeschenTimer);
  if (KARTEN.loeschen !== schluessel) {
    KARTEN.loeschen = schluessel;
    loeschenTimer = setTimeout(() => { KARTEN.loeschen = null; neuZeichnen(); }, 4000);
    neuZeichnen();
    return;
  }
  KARTEN.loeschen = null;
  try {
    const meldung = await ausfuehren();
    await LIVE.laden();
    zeigeToast(meldung);
  } catch (fehler) {
    zeigeToast(fehler.message);
  }
  neuZeichnen();
}

async function ankiAustausch(ds, importieren) {
  const d = MODUL_DETAILS[ds.modul];
  const deck = $("#anki-deck")?.value;
  if (deck) KARTEN.ankiDeck = deck;
  KARTEN.ankiLaeuft = true;
  neuZeichnen();
  try {
    const r = importieren
      ? await api("/api/anki/import", { method: "POST", body: { kurs: d.kurs, deck } })
      : await api("/api/anki/export", { method: "POST", body: { kurs: d.kurs } });
    if (importieren) await LIVE.laden();
    else if (KARTEN.anki?.decks && !KARTEN.anki.decks.includes(r.deck)) {  // neues Deck „StudyHub::<Kurs>“ gleich anbieten
      KARTEN.anki = await api("/api/anki/status").catch(() => KARTEN.anki);
    }
    zeigeToast(importieren ? `${r.neu} Karten aus „${deck}“ übernommen${r.doppelt ? `, ${r.doppelt} schon vorhanden` : ""}`
      : `${r.neu} Karten nach Anki (${r.deck})${r.vorhanden ? `, ${r.vorhanden} waren schon da` : ""}`);
  } catch (fehler) {
    zeigeToast(fehler.message);
  } finally {
    KARTEN.ankiLaeuft = false;
    neuZeichnen();
  }
}
