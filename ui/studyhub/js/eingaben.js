// =====================================================
// StudyHub – Neuzeichnen, ohne dass etwas verloren geht
//
// route() (app.js) ersetzt den ganzen Seiteninhalt, auch im Hintergrund (Neuladen alle 30 Sekunden, Fortschritt
// einer Aufgabe, ein umgelegter Schalter). EINGABEN merkt sich davor, was die Person auf derselben Seite schon
// getan hat, und stellt es danach wieder her:
//   - getippte, noch nicht gespeicherte Werte in Feldern und Auswahllisten,
//   - auf- und zugeklappte Abschnitte (<details>),
//   - waagerecht gescrollte Leisten, Fokus und Cursor im Feld.
// Ein Wert kommt nur zurück, wenn die Vorgabe des Feldes gleich geblieben ist: Hat die App selbst einen neuen Wert
// gesetzt (z. B. einen gewählten Vorschlag), gilt der neue. Abgeschickte Formulare werden nach Erfolg leer;
// schlägt das Senden fehl, holt festhalten(form) die Eingaben zurück.
// Probeklausur und Aufgabenpool verwalten ihre Felder und Klappen selbst und bleiben außen vor.
// =====================================================

const EINGABEN = (() => {
  const FELDER = "input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=file]), textarea:not([readonly]), select";
  // Diese Listen speichern sofort beim Ändern; ein fehlgeschlagener Wert soll nicht stehen bleiben
  const SOFORT = ".kategorie-wahl, #auswahl-ziel, #bib-schwelle";
  const EIGENE = ".klausur, .pool, .reader";
  const LEISTEN = ".segment-scroll, .zf-themen, .zf-themen ul";
  const gesendet = new WeakSet(); // abgeschickte Formulare: ihre Werte nicht wieder einsetzen

  const daten = (el) => (el ? Object.entries(el.dataset).map(([k, v]) => `${k}=${v}`).sort().join("&") : "");
  const schluessel = (f) => [daten(f.closest("form")), daten(f), f.id, f.name, f.getAttribute("aria-label") || ""].join("|");
  const vorgabe = (f) => (f.tagName === "SELECT"
    ? ([...f.options].find((o) => o.defaultSelected) || f.options[0])?.value ?? "" : f.defaultValue);
  const felder = (wurzel) => [...wurzel.querySelectorAll(FELDER)].filter((f) => !f.matches(SOFORT) && !f.closest(EIGENE));

  // Zahlen im Titel ändern sich („Altklausuren (3)“); gleiche Titel unterscheidet die laufende Nummer
  function klappen(wurzel) {
    const gezaehlt = {};
    return [...wurzel.querySelectorAll("details")].filter((d) => !d.closest(EIGENE)).map((d) => {
      const titel = `${d.className}|${(d.querySelector("summary")?.textContent || "").replace(/\d+/g, "#").trim()}`;
      gezaehlt[titel] = (gezaehlt[titel] || 0) + 1;
      return [`${titel}|${gezaehlt[titel]}`, d];
    });
  }

  function einsetzen(wurzel, werte) {
    for (const f of felder(wurzel)) {
      const alt = werte.get(schluessel(f));
      if (alt && alt.vorgabe === vorgabe(f)) f.value = alt.wert;
    }
  }

  // Vor dem Zeichnen aufrufen; die Antwort nach dem Zeichnen aufrufen
  function sichern(wurzel) {
    const werte = new Map();
    const doppelt = new Set();
    for (const f of felder(wurzel)) {
      const s = schluessel(f);
      if (werte.has(s)) doppelt.add(s);
      const geaendert = f.value !== vorgabe(f) && !gesendet.has(f.closest("form"));
      werte.set(s, geaendert ? { wert: f.value, vorgabe: vorgabe(f) } : null);
    }
    for (const s of doppelt) werte.delete(s); // nicht eindeutig: lieber nichts als ein falsches Feld füllen
    const offen = new Map(klappen(wurzel).map(([s, d]) => [s, d.open]));
    const gescrollt = [...wurzel.querySelectorAll(LEISTEN)].map((l) => [l.scrollLeft, l.scrollTop]);
    const aktiv = document.activeElement;
    const fokus = aktiv && wurzel.contains(aktiv) && aktiv.matches(FELDER) ? schluessel(aktiv) : null;
    let cursor = null;
    try { cursor = fokus && [aktiv.selectionStart, aktiv.selectionEnd]; } catch (_) { /* Datum u. Ä. haben keinen Cursor */ }

    return () => {
      einsetzen(wurzel, werte);
      for (const [s, d] of klappen(wurzel)) if (offen.has(s)) d.open = offen.get(s);
      wurzel.querySelectorAll(LEISTEN).forEach((l, i) => { if (gescrollt[i]) [l.scrollLeft, l.scrollTop] = gescrollt[i]; });
      const ziel = fokus && felder(wurzel).find((f) => schluessel(f) === fokus);
      if (!ziel) return;
      ziel.focus({ preventScroll: true });
      try { if (cursor?.[0] != null) ziel.setSelectionRange(...cursor); } catch (_) { /* siehe oben */ }
    };
  }

  // Werte eines Formulars vor dem Senden festhalten; die Antwort setzt sie nach einem Fehler wieder ein
  function festhalten(form) {
    const werte = new Map(felder(form).map((f) => [schluessel(f), { wert: f.value, vorgabe: vorgabe(f) }]));
    return () => {
      gesendet.delete(form);
      einsetzen(document.getElementById("inhalt"), werte);
    };
  }

  document.addEventListener("submit", (e) => gesendet.add(e.target), true);
  document.addEventListener("input", (e) => { if (e.target.form) gesendet.delete(e.target.form); }, true);

  return { sichern, festhalten };
})();
