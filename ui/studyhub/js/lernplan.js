// =====================================================
// Lernplan ab Klausurtermin (Karte im Tab „Dokumente“, Gegenstück zu server/lernplan.py).
// Gilt für jeden Kurs; neue Bausteine melden ihre Schrittarten serverseitig an. Der Plan sagt immer dazu, was belegt,
// aus einem Erfahrungsbericht oder nur vermutet ist.
// =====================================================

const LERNPLAN = (() => {
  const kurse = new Map(); // Kursordner → { daten, laden, fehler }
  const STATUS = { belegt: "belegt", erfahrungsbericht: "Erfahrungsbericht", vermutet: "vermutet", unbekannt: "unbekannt" };
  const datum = (iso) => new Date(iso + "T12:00:00").toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit" });
  const url = (kurs) => `/api/lernplan?kurs=${encodeURIComponent(kurs)}`;

  async function aufruf(kurs, pfad, optionen) {
    const stand = kurse.get(kurs);
    stand.beschaeftigt = true;
    stand.fehler = "";
    try {
      stand.daten = await api(pfad, optionen);
    } catch (fehler) {
      stand.fehler = fehler.message;
    }
    stand.beschaeftigt = false;
    stand.laden = false;
    neuZeichnen();
  }

  const laden = (kurs) => aufruf(kurs, url(kurs));

  function phase(m, p) {
    const heute = p.heute ? `<p class="klein lernplan-heute">${esc(p.heute.text)}${p.heute.tab
      ? ` · <a href="#/modul/${m.id}/${p.heute.tab}">öffnen</a>` : ""}</p>` : "";
    const beleg = p.beleg ? `<p class="klein" title="Wörtlich aus der Lernstrategie">„${esc(p.beleg)}“</p>` : "";
    return `<li class="lernplan-phase${p.aktuell ? " aktuell" : ""}${p.vergangen ? " vergangen" : ""}">
      <div><strong>${esc(p.name)}</strong> <span class="klein">${datum(p.von)} – ${datum(p.bis)}</span>
        ${p.aktuell ? '<span class="badge">heute</span>' : ""}</div>${heute}${beleg}</li>`;
  }

  function angaben(d) {
    return `<ul class="lernplan-angaben">${d.angaben.map((a) => `<li><span class="badge lernplan-${a.status}">${STATUS[a.status]}</span>
      ${esc(a.text)}${a.quelle ? ` <span class="klein">(${esc(a.quelle)})</span>` : ""}</li>`).join("")}</ul>`;
  }

  function einstellungen(m, d, stand) {
    const eigene = d.angaben.filter((a) => a.eigene);
    const zeilen = eigene.map((a, i) => `<li>${esc(a.feld)}: ${esc(a.text)} · ${STATUS[a.status]}
      <button class="link-leise" data-lernplan-weg="${i}" data-kurs="${esc(d.kurs)}">entfernen</button></li>`).join("");
    const dateien = d.dateien.map((f) => `<option value="${esc(f.pfad)}">${esc(f.name)} (${esc(f.gilt)})</option>`).join("");
    return `<details class="lernplan-einstellungen"><summary>Einstellungen und Quellen</summary>
      <form data-lernplan-vorlauf data-kurs="${esc(d.kurs)}"><label>Vorlauf in Tagen
        <input class="eingabe" type="number" min="7" max="120" name="vorlauf" value="${d.vorlauf_eigen ? d.vorlauf : ""}" placeholder="${d.vorlauf}"></label>
        <button class="knopf-hell" ${stand.beschaeftigt ? "disabled" : ""}>Speichern</button>
        <span class="klein">Leer lassen = Wert der Strategie oder Startwert (${d.vorlauf} Tage).</span></form>
      <h4>Strategie aus einer Lernstrategie ableiten</h4>
      ${dateien ? `<form data-lernplan-strategie data-kurs="${esc(d.kurs)}"><select class="eingabe" name="pfad">${dateien}</select>
        <button class="knopf-hell" ${stand.beschaeftigt ? "disabled" : ""}>Plan daraus erstellen</button></form>
        <p class="klein">Nur Schritte, die wörtlich im Text stehen, kommen in den Plan. Ein Erfahrungsbericht bleibt ein Erfahrungsbericht.</p>`
        : '<p class="klein">Keine Datei der Art „Lernstrategie“ gefunden. Leg eine im Kurs oder unter „Allgemein“ ab.</p>'}
      ${d.strategie.datei ? `<button class="link-leise" data-lernplan-strategie-weg data-kurs="${esc(d.kurs)}">Abgeleitete Strategie entfernen</button>` : ""}
      <h4>Eigene Angaben zur Klausur</h4>
      ${zeilen ? `<ul>${zeilen}</ul>` : ""}
      <form data-lernplan-angabe data-kurs="${esc(d.kurs)}">
        <select class="eingabe" name="feld"><option value="format">Format</option><option value="schwerpunkte">Schwerpunkte</option>
          <option value="hilfsmittel">Hilfsmittel</option><option value="sonstiges">Sonstiges</option></select>
        <input class="eingabe" name="text" maxlength="300" placeholder="Was ist bekannt?" required>
        <select class="eingabe" name="status"><option value="belegt">belegt (Lehrstuhl, ILIAS)</option>
          <option value="erfahrungsbericht">Erfahrungsbericht</option><option value="vermutet">vermutet</option></select>
        <input class="eingabe" name="quelle" maxlength="120" placeholder="Quelle (optional)">
        <button class="knopf-hell">Hinzufügen</button></form></details>`;
  }

  function karte(m, d) {
    if (!d?.live || !d.kurs) return "";
    const kurs = d.kurs;
    if (!kurse.has(kurs)) {
      kurse.set(kurs, { daten: null, laden: true, fehler: "", beschaeftigt: false });
      laden(kurs);
    }
    const stand = kurse.get(kurs);
    const p = stand.daten;
    if (!p) return stand.fehler ? `<p role="alert" class="klein">${esc(stand.fehler)}</p>` : "";
    const kopf = `<header class="lernplan-kopf"><h2>${icon("lernplan", 20)} Lernplan</h2>
      <span class="klein">Strategie: ${esc(p.strategie.quelle)} (${STATUS[p.strategie.status] || p.strategie.status})</span></header>`;
    const fehler = stand.fehler ? `<p role="alert">${esc(stand.fehler)}</p>` : "";
    const wissen = `<details><summary>Was über die Klausur bekannt ist</summary>${angaben(p)}</details>
      ${einstellungen(m, p, stand)}`;
    const vorbei = p.termin && !p.phasen.length && p.tage < 0;
    if (!p.termin || vorbei) { // ohne anstehenden Termin gibt es keinen Plan: nur eine Zeile, damit die Dateien oben beginnen
      return `<details class="glas lernplan-karte lernplan-ohne-termin" data-lernplan-kurs="${esc(kurs)}">
        <summary>${icon("lernplan", 18)} <b>Lernplan</b> <span class="klein">${vorbei ? `Die Klausur am ${datum(p.termin)} liegt hinter dir.` : "Mit Klausurtermin (oben eintragen) rechnet StudyHub rückwärts."}</span></summary>
        ${fehler}${wissen}</details>`;
    }
    let koerper;
    if (!p.phasen.length) {
      koerper = `<p class="klein">Heute ist Klausur.</p>`;
    } else {
      koerper = `${p.noch_nicht ? `<p class="klein">Der Plan beginnt am ${datum(p.start)} (${p.vorlauf} Tage vor der Klausur).</p>` : ""}
        ${p.verkuerzt ? `<p class="klein">Bis zur Klausur sind es weniger Tage als der Vorlauf (${p.vorlauf}). Der Plan ist verkürzt.</p>` : ""}
        <ol class="lernplan-phasen">${p.phasen.map((x) => phase(m, x)).join("")}</ol>`;
    }
    return `<section class="glas lernplan-karte" data-lernplan-kurs="${esc(kurs)}">${kopf}
      ${p.hinweis ? `<p class="lernplan-hinweis">${esc(p.hinweis)}</p>` : ""}${fehler}${koerper}
      ${wissen}</section>`;
  }

  const kursVon = (el) => el.dataset.kurs;
  document.addEventListener("submit", (e) => {
    const f = e.target;
    const kurs = f.dataset?.kurs;
    if (!kurs || !kurse.has(kurs)) return;
    const daten = kurse.get(kurs).daten;
    if (f.matches("[data-lernplan-vorlauf]")) {
      e.preventDefault();
      const v = f.elements.vorlauf.value;
      aufruf(kurs, "/api/lernplan", { method: "PUT", body: { kurs, vorlauf: v ? Number(v) : null,
        angaben: daten.angaben.filter((a) => a.eigene) } });
    } else if (f.matches("[data-lernplan-strategie]")) {
      e.preventDefault();
      aufruf(kurs, "/api/lernplan/strategie", { method: "POST", body: { kurs, pfad: f.elements.pfad.value } });
    } else if (f.matches("[data-lernplan-angabe]")) {
      e.preventDefault();
      const neu = Object.fromEntries(new FormData(f));
      aufruf(kurs, "/api/lernplan", { method: "PUT", body: { kurs, vorlauf: daten.vorlauf_eigen ? daten.vorlauf : null,
        angaben: [...daten.angaben.filter((a) => a.eigene), neu] } });
    }
  });
  document.addEventListener("click", (e) => {
    const weg = e.target.closest("[data-lernplan-weg]");
    if (weg) {
      const kurs = kursVon(weg);
      const daten = kurse.get(kurs).daten;
      const eigene = daten.angaben.filter((a) => a.eigene);
      eigene.splice(Number(weg.dataset.lernplanWeg), 1);
      aufruf(kurs, "/api/lernplan", { method: "PUT", body: { kurs, vorlauf: daten.vorlauf_eigen ? daten.vorlauf : null, angaben: eigene } });
    }
    const strategieWeg = e.target.closest("[data-lernplan-strategie-weg]");
    if (strategieWeg) {
      const kurs = kursVon(strategieWeg);
      const alle = kurse.get(kurs).daten.strategie.datei?.startsWith("Allgemein/");
      aufruf(kurs, `/api/lernplan/strategie?kurs=${encodeURIComponent(kurs)}&alle=${alle ? "true" : "false"}`, { method: "DELETE" });
    }
  });

  return { karte, neu: (kurs) => { if (kurse.has(kurs)) laden(kurs); } };
})();
