// =====================================================
// Baustein „Lernseiten“: eigene Tabs je Kurs aus Blöcken (Formeln, Begriffe, Aufgaben, Mindmap, Listen, Text)
//
// Daten: /api/studyhub → details[<Modul>].features.lernseiten = { seiten: [{ id, titel, beschreibung, quelle,
// bloecke: [{ id, typ, titel, text, formel, loesung, schwierigkeit, punkte, quelle, stand }] }] }
// (server/features/lernseiten/, Texte HTML-maskiert). Beispieldaten: d.lernseiten in daten.js.
// Seiten legt Claude Desktop über MCP an (save_learning_page) oder die Person mit einem Satz im Tab „+“ (plusAbschnitte)
// (POST /api/lernseiten/erstellen). Umbenennen: PATCH, Löschen: DELETE /api/lernseiten/<id>,
// Lernstand einer Aufgabe: POST /api/lernseiten/<id>/stand.
// =====================================================

const LERNSEITEN = {
  laeuft: "", // Modul-ID, solange eine Seite erstellt wird
  wunsch: {}, // Modul-ID → Text im Wunschfeld (bleibt beim Neuzeichnen)
  loeschen: "", // "<modul>/<seite>", solange „Wirklich löschen?“ wartet
  umbenennen: "", // "<modul>/<seite>", solange das Titelfeld offen ist
};

const LS_VORSCHLAEGE = [
  "Formelsammlung mit allen Formeln, nach Themen",
  "Glossar der prüfungsrelevanten Begriffe",
  "10 Übungsaufgaben im Stil der Altklausuren, mit Lösungsweg",
  "Mindmap des ganzen Kurses",
  "Checkliste: Was muss ich für die Klausur können?",
  "Typische Fehler und Klausurfallen",
];

const lsSeiten = (d) => (d.live ? d.features?.lernseiten?.seiten : d.lernseiten) || [];

// Maskierten Servertext für markdown() (maskiert selbst) zurückverwandeln
function lsRoh(text) {
  const t = document.createElement("textarea");
  t.innerHTML = text || "";
  return t.value;
}

function lsIcon(seite) {
  const zahl = (typ) => seite.bloecke.filter((b) => b.typ === typ).length;
  const [typ] = ["aufgabe", "formel", "begriff", "mindmap"].sort((a, b) => zahl(b) - zahl(a));
  return zahl(typ) ? { aufgabe: "lernplan", formel: "formel", begriff: "glossar", mindmap: "mindmap" }[typ] : "zusammenfassung";
}

// Kurze Texte einer Zeile (Listenpunkt, Formel, Begriff): Fettdruck und Hochstellung wie in den Textblöcken
const lsInline = (text) => inline(lsRoh(text));

// Quelle: Anker wie [VL03 · F12] öffnet das Dokument (echte Kurse), sonst nur Text
function lsQuelle(d, quelle) {
  if (!quelle) return "";
  const anker = quelle.match(/\[([A-ZÄÖÜ]{1,3}\d{1,3})\b/)?.[1];
  const datei = d.live && anker ? alleDateien(d).find((f) => f.anker === anker) : null;
  return datei
    ? `<button class="ls-quelle" data-aktion="live-dokument" data-id="${datei.id}" title="${datei.name} öffnen">${icon("dokument", 12)} ${quelle}</button>`
    : `<span class="ls-quelle">${quelle}</span>`;
}

function lsAufgabe(m, d, seite, b, nr) {
  const knopf = (wert, text) => `
    <button class="knopf-hell" data-aktion="ls-stand" data-modul="${m.id}" data-seite="${seite.id}" data-block="${b.id}"
      data-wert="${wert}" data-fokus="ls-${b.id}-${wert}" aria-pressed="${b.stand === wert}">${text}</button>`;
  return `
    <li class="glas aufgabe-karte ls-aufgabe ${b.stand ? `ist-${b.stand}` : ""}">
      <div class="aufgabe-kopf"><b>${nr}. ${lsInline(b.titel)}</b>${b.schwierigkeit ? `<span class="badge">${b.schwierigkeit}</span>` : ""}${lsQuelle(d, b.quelle)}</div>
      <div class="zf-md">${markdown(lsRoh(b.text))}</div>
      ${b.loesung ? `<details><summary>Lösung anzeigen</summary><div class="zf-md">${markdown(lsRoh(b.loesung))}</div></details>` : ""}
      <div class="ls-stand" role="group" aria-label="Wie lief die Aufgabe?">
        ${knopf("gekonnt", `${icon("haken", 14)} Konnte ich`)}${knopf("nochmal", `${icon("wiederholen", 14)} Nochmal`)}
      </div>
    </li>`;
}

// Blöcke in Gruppen zeichnen: gleiche Typen hintereinander kommen in ein gemeinsames Raster bzw. eine Liste
function lsBloecke(m, d, seite) {
  const gruppen = [];
  for (const b of seite.bloecke) {
    const letzte = gruppen[gruppen.length - 1];
    if (letzte && letzte.typ === b.typ && ["formel", "begriff", "aufgabe", "mindmap"].includes(b.typ)) letzte.bloecke.push(b);
    else gruppen.push({ typ: b.typ, bloecke: [b] });
  }
  let aufgabeNr = 0;
  return gruppen.map(({ typ, bloecke }) => {
    if (typ === "abschnitt") return `<h3 class="mini-titel ls-abschnitt">${lsInline(bloecke[0].titel)}</h3>`;
    if (typ === "text") {
      const b = bloecke[0];
      return `<section class="zf-abschnitt">${b.titel ? `<h3>${lsInline(b.titel)}</h3>` : ""}<div class="zf-text zf-md">${markdown(lsRoh(b.text))}</div>${lsQuelle(d, b.quelle)}</section>`;
    }
    if (typ === "liste") {
      const b = bloecke[0];
      return `<section class="glas ls-liste">${b.titel ? `<h3>${lsInline(b.titel)}</h3>` : ""}
        <ul>${(b.punkte || []).map((p) => `<li>${lsInline(p)}</li>`).join("")}</ul>${b.text ? `<p class="klein">${lsInline(b.text)}</p>` : ""}${lsQuelle(d, b.quelle)}</section>`;
    }
    if (typ === "formel") {
      return `<div class="formel-raster">${bloecke.map((b) => `
        <div class="formel glas-stark"><span class="mini">${lsInline(b.titel)}</span><div class="formel-ausdruck">${lsInline(b.formel)}</div>
          ${b.text ? `<p class="klein">${lsInline(b.text)}</p>` : ""}${lsQuelle(d, b.quelle)}</div>`).join("")}</div>`;
    }
    if (typ === "begriff") {
      return `<dl class="glossar glas">${bloecke.map((b) => `<div><dt>${lsInline(b.titel)}</dt><dd>${lsInline(b.text)} ${lsQuelle(d, b.quelle)}</dd></div>`).join("")}</dl>`;
    }
    if (typ === "aufgabe") {
      return `<ol class="aufgaben-liste">${bloecke.map((b) => lsAufgabe(m, d, seite, b, ++aufgabeNr)).join("")}</ol>`;
    }
    if (typ === "mindmap") {
      return `
        <div class="mindmap glas">
          <div class="mindmap-mitte">${seite.titel}</div>
          <div class="mindmap-aeste">${bloecke.map((b) => `
            <div class="mindmap-ast">
              <span class="mindmap-thema">${lsInline(b.titel)}</span>
              <div class="mindmap-blaetter">${(b.punkte || []).map((p) => `<span class="chip chip-klein">${lsInline(p)}</span>`).join("")}</div>
              ${lsQuelle(d, b.quelle)}
            </div>`).join("")}
          </div>
        </div>`;
    }
    return "";
  }).join("");
}

function tabLernseite(m, d, tab) {
  const seite = lsSeiten(d).find((s) => `seite-${s.id}` === tab.id);
  if (!seite) return `<div class="tab-inhalt">${abschnittNeueLernseite(m, d)}</div>`;
  const schluessel = `${m.id}/${seite.id}`;
  const aufgaben = seite.bloecke.filter((b) => b.typ === "aufgabe");
  const gekonnt = aufgaben.filter((b) => b.stand === "gekonnt").length;
  const herkunft = { "claude-desktop": "von Claude angelegt", studyhub: "in StudyHub erstellt", "übernommen": "aus früheren Skills" }[seite.quelle] || "";
  const kopf = LERNSEITEN.umbenennen === schluessel
    ? `<form class="ls-umbenennen" data-form="ls-umbenennen" data-modul="${m.id}" data-seite="${seite.id}">
        <input class="tutor-feld" name="titel" value="${seite.titel}" maxlength="120" aria-label="Neuer Titel" data-fokus="ls-titel">
        <button class="pille">Speichern</button>
        <button type="button" class="knopf-hell" data-aktion="ls-umbenennen" data-modul="${m.id}" data-seite="${seite.id}">Abbrechen</button>
      </form>`
    : `<h2>${icon(lsIcon(seite), 22)} ${seite.titel}</h2>`;
  const loeschen = LERNSEITEN.loeschen === schluessel
    ? `<button class="knopf-hell ls-gefahr" data-aktion="ls-loeschen" data-modul="${m.id}" data-seite="${seite.id}" data-wert="ja" data-fokus="ls-loeschen">Wirklich löschen?</button>`
    : `<button class="knopf-hell" data-aktion="ls-loeschen" data-modul="${m.id}" data-seite="${seite.id}" data-fokus="ls-loeschen">Löschen</button>`;
  return `
    <div class="tab-inhalt ls-seite">
      <div class="skill-kopf">
        <div>
          ${kopf}
          <p class="klein">${[seite.beschreibung, herkunft, aufgaben.length ? `${gekonnt} von ${aufgaben.length} Aufgaben gekonnt` : ""].filter(Boolean).join(" · ")}</p>
        </div>
        <div class="skill-knoepfe">
          ${LERNSEITEN.umbenennen === schluessel ? "" : `<button class="knopf-hell" data-aktion="ls-umbenennen" data-modul="${m.id}" data-seite="${seite.id}">Umbenennen</button>`}
          ${loeschen}
        </div>
      </div>
      ${lsBloecke(m, d, seite)}
    </div>`;
}

// Abschnitt im Tab „+“ des Kurses (FEATURES.plusAbschnitte)
function abschnittNeueLernseite(m, d) {
  const laeuft = LERNSEITEN.laeuft === m.id;
  const seiten = lsSeiten(d);
  const vorschlaege = LS_VORSCHLAEGE.map((v) => `
    <button class="chip chip-klein" data-aktion="ls-vorschlag" data-modul="${m.id}" data-wert="${esc(v)}">${esc(v)}</button>`).join("");
  return `
    <div class="ls-neu">
      <section class="glas ls-wunsch">
        <h2>${icon("funken", 22)} Neue Lernseite</h2>
        <p>Beschreib in einem Satz, was dir beim Lernen für ${m.name} helfen würde. Claude liest dafür alle Unterlagen des Kurses und baut daraus eine Seite mit eigenem Tab.</p>
        <form data-form="ls-erstellen" data-modul="${m.id}">
          <textarea class="tutor-feld" name="wunsch" rows="3" maxlength="1000" data-fokus="ls-wunsch" data-modul="${m.id}"
            placeholder="z. B. Alle Formeln zur Investitionsrechnung mit je einer Beispielaufgabe" ${laeuft ? "disabled" : ""}>${esc(LERNSEITEN.wunsch[m.id] || "")}</textarea>
          <div class="einst-chips">${vorschlaege}</div>
          ${d.live
            ? `<button class="pille" ${laeuft ? "disabled" : ""}>${icon(laeuft ? "sync" : "funken", 18)} ${laeuft ? "Claude baut die Seite (1–3 Minuten) …" : "Seite erstellen"}</button>`
            : `<p class="klein">In der Demo werden keine Seiten erstellt.</p>`}
        </form>
      </section>
      <section class="glas ls-claude">
        <h3>${icon("chat", 18)} Oder direkt mit Claude</h3>
        <p class="klein">In Claude Desktop mit StudyHub verbunden (MCP) kannst du einfach sagen: „Leg mir in StudyHub für ${m.name} eine Formelsammlung an.“ Claude kann Seiten auch überarbeiten, ergänzen oder löschen und sieht, welche Aufgaben du schon kannst.</p>
      </section>
      ${seiten.length ? `<p class="klein">${anzahl(seiten.length, "Lernseite", "Lernseiten")} in diesem Kurs: ${seiten.map((s) => `<a href="#/modul/${m.id}/seite-${s.id}">${s.titel}</a>`).join(" · ")}</p>` : ""}
    </div>`;
}

async function lsNeuLaden() {
  if (LIVE.aktiv) await LIVE.laden();
  neuZeichnen();
}

const lsDetails = (modulId) => MODUL_DETAILS[modulId];
const lsSeite = (modulId, id) => lsSeiten(lsDetails(modulId)).find((s) => s.id === id);

FEATURES.register({
  id: "lernseiten",
  probieren: { kurz: "Eigene Seiten je Kurs: Formeln, Übungen, Mindmap", ziel: (modul) => `#/modul/${modul}/bausteine`, kurs: true },
  kursTabs: [{
    id: "lernseiten", gruppe: "Lernen", rang: 60, zeichnen: tabLernseite,
    liste: (d) => [
      ...lsSeiten(d).map((s) => ({ id: `seite-${s.id}`, name: s.titel, icon: lsIcon(s) })),
    ],
  }],
  name: "Lernseiten",
  plusAbschnitte: [{ rang: 10, zeichnen: abschnittNeueLernseite }], // Tab „+“ des Kurses (app.js)
  aktionen: {
    "ls-vorschlag": (ds) => {
      LERNSEITEN.wunsch[ds.modul] = ds.wert;
      neuZeichnen();
    },
    "ls-stand": async (ds) => {
      const d = lsDetails(ds.modul);
      const block = lsSeite(ds.modul, ds.seite)?.bloecke.find((b) => b.id === ds.block);
      if (!block) return;
      const neu = block.stand === ds.wert ? null : ds.wert; // nochmal tippen setzt zurück
      if (d.live) {
        try {
          await api(`/api/lernseiten/${encodeURIComponent(ds.seite)}/stand`, { method: "POST", body: { kurs: d.kurs, block: ds.block, stand: neu } });
        } catch (fehler) {
          zeigeToast(fehler.message);
          return;
        }
      }
      block.stand = neu || undefined;
      neuZeichnen();
    },
    "ls-umbenennen": (ds) => {
      const schluessel = `${ds.modul}/${ds.seite}`;
      LERNSEITEN.umbenennen = LERNSEITEN.umbenennen === schluessel ? "" : schluessel;
      neuZeichnen();
    },
    "ls-loeschen": async (ds) => {
      const schluessel = `${ds.modul}/${ds.seite}`;
      if (ds.wert !== "ja") {
        LERNSEITEN.loeschen = schluessel;
        neuZeichnen();
        setTimeout(() => { if (LERNSEITEN.loeschen === schluessel) { LERNSEITEN.loeschen = ""; neuZeichnen(); } }, 4000);
        return;
      }
      LERNSEITEN.loeschen = "";
      const d = lsDetails(ds.modul);
      const seite = lsSeite(ds.modul, ds.seite);
      if (d.live) {
        try {
          await api(`/api/lernseiten/${encodeURIComponent(ds.seite)}?kurs=${encodeURIComponent(d.kurs)}`, { method: "DELETE" });
        } catch (fehler) {
          zeigeToast(fehler.message);
          return;
        }
      } else {
        d.lernseiten = d.lernseiten.filter((s) => s.id !== ds.seite);
      }
      zeigeToast(`„${lsRoh(seite?.titel)}“ gelöscht`);
      location.hash = `#/modul/${ds.modul}/bausteine`;
      await lsNeuLaden();
    },
  },
});

// Formulare (Wunsch abschicken, Umbenennen) und Tippen im Wunschfeld
document.addEventListener("submit", async (event) => {
  const form = event.target.closest("[data-form^='ls-']");
  if (!form) return;
  event.preventDefault();
  const modulId = form.dataset.modul;
  const d = lsDetails(modulId);
  if (form.dataset.form === "ls-umbenennen") {
    const titel = form.elements.titel.value.trim();
    if (!titel) return;
    if (d.live) {
      try {
        await api(`/api/lernseiten/${encodeURIComponent(form.dataset.seite)}`, { method: "PATCH", body: { kurs: d.kurs, titel } });
      } catch (fehler) {
        zeigeToast(fehler.message);
        return;
      }
    } else {
      lsSeite(modulId, form.dataset.seite).titel = esc(titel);
    }
    LERNSEITEN.umbenennen = "";
    await lsNeuLaden();
    return;
  }
  const wunsch = form.elements.wunsch.value.trim();
  if (!d.live || LERNSEITEN.laeuft || wunsch.length < 3) return;
  LERNSEITEN.laeuft = modulId;
  LERNSEITEN.wunsch[modulId] = wunsch;
  neuZeichnen();
  try {
    const r = await api("/api/lernseiten/erstellen", { method: "POST", body: { kurs: d.kurs, wunsch } });
    LERNSEITEN.wunsch[modulId] = "";
    zeigeToast(`„${lsRoh(r.titel)}“ ist fertig`);
    location.hash = `#/modul/${modulId}/seite-${r.id}`;
  } catch (fehler) {
    zeigeToast(`KI: ${fehler.message}`);
  } finally {
    LERNSEITEN.laeuft = "";
    await lsNeuLaden();
  }
});

document.addEventListener("input", (event) => {
  const feld = event.target.closest("textarea[data-fokus='ls-wunsch']");
  if (feld) LERNSEITEN.wunsch[feld.dataset.modul] = feld.value;
});
