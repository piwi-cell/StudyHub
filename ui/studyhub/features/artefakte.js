// =====================================================
// Baustein „Artefakte & Links“: eigene Claude-Artefakte und andere Lernseiten je Kurs als Knöpfe
//
// Daten: /api/studyhub → details[<Modul>].features.artefakte = { links: [{ id, titel, url, host, notiz, art }] }
// (server/features/artefakte/, Texte HTML-maskiert). Ein Klick öffnet die Seite im Standardbrowser
// (POST /api/artefakte/<id>/oeffnen); StudyHub speichert nur den Verweis.
// Kachel in der Übersicht des Kurses, Abschnitt im Tab „+“ (hinzufügen, entfernen), Seite #/artefakte mit allen
// Kursen. Einträge legt auch Claude Desktop über MCP an (add_course_link).
// =====================================================

const ARTEFAKTE = {
  loeschen: "", // "<modul>/<id>", solange „Wirklich entfernen?“ wartet
};

const artLinks = (d) => (d?.live ? d.features?.artefakte?.links : null) || [];

function artKnopf(m, l) {
  return `
    <li>
      <button class="zeile dok-zeile" data-aktion="art-oeffnen" data-modul="${m.id}" data-id="${l.id}" title="${l.url} im Browser öffnen">
        <span class="datei-icon" aria-hidden="true">${icon(l.art === "artefakt" ? "funken" : "link", 18)}</span>
        <span class="zeile-text"><span class="zeile-titel">${l.titel}</span><span class="klein">${l.notiz || l.host}</span></span>
      </button>
    </li>`;
}

// Kachel im Tab „Übersicht“ des Kurses
function widgetArtefakte(m, d) {
  const links = artLinks(d);
  return `
    <article class="widget glas">
      ${widgetKopf("Artefakte & Links", "link", m.id, "bausteine")}
      ${links.length
        ? `<ul class="liste-zeilen">${links.map((l) => artKnopf(m, l)).join("")}</ul><p class="klein">Klick öffnet den Browser</p>`
        : `<p class="klein">Noch nichts hinterlegt. Unter „+“ einen Link eintragen oder Claude Desktop sagen: „Ordne meine Artefakte den Kursen in StudyHub zu.“</p>`}
    </article>`;
}

// Abschnitt im Tab „+“: hinzufügen und entfernen
function abschnittArtefakte(m, d) {
  const links = artLinks(d);
  const zeile = (l) => {
    const wartet = ARTEFAKTE.loeschen === `${m.id}/${l.id}`;
    return `
      <li class="art-zeile">
        <button class="zeile dok-zeile" data-aktion="art-oeffnen" data-modul="${m.id}" data-id="${l.id}" title="${l.url}">
          <span class="datei-icon" aria-hidden="true">${icon(l.art === "artefakt" ? "funken" : "link", 18)}</span>
          <span class="zeile-text"><span class="zeile-titel">${l.titel}</span><span class="klein">${l.host}</span></span>
        </button>
        <button class="knopf-hell" data-aktion="art-loeschen" data-modul="${m.id}" data-id="${l.id}" data-wert="${wartet ? "ja" : ""}">${wartet ? "Wirklich entfernen?" : "Entfernen"}</button>
      </li>`;
  };
  return `
    <section class="glas art-neu">
      <h2>${icon("link", 22)} Artefakte & Links</h2>
      <p>Eigene Claude-Artefakte oder andere Lernseiten für ${m.name} hier ablegen. Sie erscheinen als Knöpfe in der Übersicht; ein Klick öffnet sie im Browser. StudyHub speichert nur den Link, dein Lernstand bleibt im Artefakt.</p>
      ${d.live ? `
        <form data-form="art-neu" data-modul="${m.id}" class="art-form">
          <input class="tutor-feld" name="titel" maxlength="120" placeholder="Titel, z. B. Altklausuren nach Kapiteln" required>
          <input class="tutor-feld" name="url" type="url" maxlength="2000" placeholder="https://claude.ai/…" required>
          <button class="pille">${icon("plus", 18)} Hinzufügen</button>
        </form>` : `<p class="klein">Nur in der App.</p>`}
      ${links.length ? `<ul class="liste-zeilen">${links.map(zeile).join("")}</ul>` : ""}
      <p class="klein">Mit Claude Desktop (StudyHub verbunden) geht es auch so: „Ordne meine Claude-Artefakte den passenden Kursen in StudyHub zu.“</p>
    </section>`;
}

// Seite #/artefakte: alles an einem Ort, nach Kurs
function seiteArtefakte() {
  const gruppen = alleModule()
    .map((m) => ({ m, links: artLinks(MODUL_DETAILS[m.id]) }))
    .filter((g) => g.links.length);
  const kopf = `
    <header class="modul-kopf mit-aura">
      <div class="aura aura-klein" aria-hidden="true"></div>
      <div><p class="eyebrow">Alle Kurse</p><h1>Artefakte & Links</h1></div>
    </header>`;
  if (!gruppen.length) {
    return `${kopf}<div class="platzhalter glas"><h2>Noch nichts hinterlegt</h2>
      <p>Im Kurs unter „+“ einen Link eintragen oder Claude Desktop sagen: „Ordne meine Claude-Artefakte den passenden Kursen in StudyHub zu.“</p></div>`;
  }
  return `${kopf}<div class="art-gruppen">${gruppen.map(({ m, links }) => `
    <section class="widget glas">
      <div class="widget-kopf"><h2><a href="#/modul/${m.id}">${m.name}</a></h2><span class="klein">${anzahl(links.length, "Eintrag", "Einträge")}</span></div>
      <ul class="liste-zeilen">${links.map((l) => artKnopf(m, l)).join("")}</ul>
    </section>`).join("")}</div>`;
}

async function artNeuLaden() {
  if (LIVE.aktiv) await LIVE.laden();
  neuZeichnen();
}

FEATURES.register({
  id: "artefakte",
  name: "Artefakte & Links",
  widgets: [{ id: "artefakte", rang: 18, zeichnen: widgetArtefakte }],
  plusAbschnitte: [{ rang: 20, zeichnen: abschnittArtefakte }],
  seiten: [{ id: "artefakte", name: "Artefakte", icon: "link", zeichnen: seiteArtefakte }],
  aktionen: {
    "art-oeffnen": async (ds) => {
      const d = MODUL_DETAILS[ds.modul];
      if (!d?.live) return;
      try {
        await api(`/api/artefakte/${encodeURIComponent(ds.id)}/oeffnen`, { method: "POST", body: { kurs: d.kurs } });
        zeigeToast("Wird im Browser geöffnet …");
      } catch (fehler) {
        zeigeToast(fehler.message);
      }
    },
    "art-loeschen": async (ds) => {
      const schluessel = `${ds.modul}/${ds.id}`;
      if (ds.wert !== "ja") {
        ARTEFAKTE.loeschen = schluessel;
        neuZeichnen();
        setTimeout(() => { if (ARTEFAKTE.loeschen === schluessel) { ARTEFAKTE.loeschen = ""; neuZeichnen(); } }, 4000);
        return;
      }
      ARTEFAKTE.loeschen = "";
      const d = MODUL_DETAILS[ds.modul];
      try {
        await api(`/api/artefakte/${encodeURIComponent(ds.id)}?kurs=${encodeURIComponent(d.kurs)}`, { method: "DELETE" });
      } catch (fehler) {
        zeigeToast(fehler.message);
        return;
      }
      await artNeuLaden();
    },
  },
  tour: [{ ziel: 'a[href="#/artefakte"]', text: "Deine Claude-Artefakte und Lernseiten, nach Kurs sortiert." }],
});

document.addEventListener("submit", async (event) => {
  const form = event.target.closest("[data-form='art-neu']");
  if (!form) return;
  event.preventDefault();
  const d = MODUL_DETAILS[form.dataset.modul];
  const titel = form.elements.titel.value.trim();
  const url = form.elements.url.value.trim();
  if (!d?.live || !titel || !url) return;
  try {
    await api("/api/artefakte", { method: "POST", body: { kurs: d.kurs, titel, url } });
    zeigeToast(`„${titel}“ hinzugefügt`);
  } catch (fehler) {
    zeigeToast(fehler.message);
    return;
  }
  await artNeuLaden();
});
