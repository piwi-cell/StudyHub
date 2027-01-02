// =====================================================
// Einstellungen, Karte „Was die KI über dich weiß“ (GET/PUT/PATCH/DELETE /api/lernkontext, server/lernkontext.py)
//
// Freiwillige Angaben zum Lernen, der Schalter dafür und der Text, der wirklich mitgeht. Alle Angaben landen im
// Lernprofil auf diesem Rechner; der Lernstand kommt aus den bewerteten Antworten („Meine Fehler“).
// =====================================================

const LERNKONTEXT = { daten: null, kurs: "", laedt: false, fehler: "", zeigen: false, loeschen: false };

LERNKONTEXT.laden = async function (kurs = LERNKONTEXT.kurs) {
  if (LERNKONTEXT.laedt) return;
  LERNKONTEXT.laedt = true;
  LERNKONTEXT.kurs = kurs;
  try {
    LERNKONTEXT.daten = await api(`/api/lernkontext?kurs=${encodeURIComponent(kurs)}`);
    LERNKONTEXT.fehler = "";
  } catch (fehler) {
    LERNKONTEXT.fehler = fehler.message; // nicht endlos neu versuchen
  }
  LERNKONTEXT.laedt = false;
  neuZeichnen();
};

// Kursordner mit Live-Daten, wie in der Übersicht
LERNKONTEXT.kurse = () => [...new Set(Object.values(MODUL_DETAILS).filter((d) => d.live && d.kurs).map((d) => d.kurs))].sort();

LERNKONTEXT.karte = function () {
  const titel = "Was die KI über dich weiß";
  const unter = "Hilft beim Erklären und beim Aussuchen von Übungsfragen. Alles freiwillig, es bleibt auf diesem Rechner und geht nur mit deinen Fragen an den gewählten KI-Anbieter.";
  if (LERNKONTEXT.fehler) return karte(titel, "funken", `<p class="reader-fehler" role="alert">${esc(LERNKONTEXT.fehler)}</p>`, unter);
  const d = LERNKONTEXT.daten;
  if (!d) {
    LERNKONTEXT.laden();
    return karte(titel, "funken", `<p class="klein" role="status">Lädt …</p>`, unter);
  }
  const feld = (name, beschriftung, beispiel) => `
    <label>${beschriftung}<input class="tutor-feld" name="${name}" maxlength="200" value="${esc(d.felder[name])}" placeholder="${beispiel}"></label>`;
  const text = (name, beschriftung, beispiel) => `
    <label>${beschriftung}<textarea class="tutor-feld" name="${name}" maxlength="5000" rows="2" placeholder="${beispiel}">${esc(d[name])}</textarea></label>`;
  const kurse = LERNKONTEXT.kurse();
  const vorschau = d.vorschau.map((v) => `
    <p class="einst-titel">${esc(v.titel)}</p>
    <div class="lernkontext-text">${v.kontext ? esc(v.kontext) : v.aufgabe === "bewerten" ? "Keine Angaben über dich, damit sie das Urteil nicht färben."
      : !d.an ? "Nichts über dich: ausgeschaltet." : d.kurs ? "Zu diesem Kurs ist noch nichts bekannt." : "Wähle oben einen Kurs."}</div>
    <details><summary class="klein">Arbeitsregeln dafür (für alle gleich)</summary><div class="lernkontext-text">${esc(v.regeln)}</div></details>`).join("");
  return karte(titel, "funken", `
    ${zeile("Beim Antworten berücksichtigen", "aus: Die KI bekommt weder deinen Lernstand noch deine Angaben, nur Arbeitsregeln und Klausurtermin",
      schalter("lernkontext", d.an, "Lernstand und Angaben berücksichtigen"))}
    ${zeile("Kurs", "", `<select class="tutor-feld" data-lernkontext-kurs aria-label="Kurs für Vorwissen und Vorschau">
      <option value="">alle Kurse</option>${kurse.map((k) => `<option ${k === d.kurs ? "selected" : ""}>${esc(k)}</option>`).join("")}</select>`)}
    <form class="einst-form einst-form-spalte" data-form="lernkontext" data-kurs="${esc(d.kurs)}">
      ${feld("studiengang", "Studiengang und Semester", "z. B. B.Sc. BWL, 3. Semester")}
      ${feld("erklaerung", "So hilft mir eine Erklärung", "z. B. erst ein Beispiel, dann die Regel")}
      ${feld("sprache", "Sprache der Erklärungen", "z. B. Deutsch, Fachbegriffe Englisch")}
      ${text("notizen", "Notizen für alle Kurse", "was die KI sonst wissen soll")}
      ${d.kurs ? feld("vorwissen", `Vorwissen in ${esc(d.kurs)}`, "z. B. Schulstoff sitzt, Beweise sind neu") + text("kursnotizen", `Notizen zu ${esc(d.kurs)}`, "nur für diesen Kurs") : ""}
      <button class="pille">Speichern</button>
    </form>
    <details class="lernkontext-vorschau"><summary>Was wirklich mitgeht</summary>
      <p class="klein">Höchstens ${d.zeichen} Zeichen. Bei einer konkreten Frage steht das passende Thema vorn. Der Lernstand entsteht aus deinen bewerteten Antworten; ändern kannst du ihn unter <a href="#/fehler">Meine Fehler</a>.</p>
      ${vorschau}</details>
    ${LERNKONTEXT.loeschen
      ? zeile("Alle Angaben und ihre Sicherungen löschen?", "für alle Kurse, nicht rückgängig zu machen; der Lernstand bleibt",
        `<button class="knopf-hell" data-lernkontext="abbrechen">Abbrechen</button> <button class="knopf-hell" data-lernkontext="weg">Endgültig löschen</button>`)
      : `<button class="link-leise" data-lernkontext="loeschen">Meine Angaben löschen …</button>`}`, unter);
};

LERNKONTEXT.senden = async function (optionen, meldung) {
  try {
    LERNKONTEXT.daten = await api("/api/lernkontext", optionen);
    LERNKONTEXT.kurs = LERNKONTEXT.daten.kurs;
    zeigeToast(meldung);
    return true;
  } catch (fehler) {
    zeigeToast(fehler.message);
    return false;
  }
};

document.addEventListener("submit", async (e) => {
  const form = e.target.closest('[data-form="lernkontext"]');
  if (!form) return;
  e.preventDefault();
  const eingaben = EINGABEN.festhalten(form); // nach einem Fehler nicht alles neu tippen
  const wert = (name) => form.elements[name]?.value || "";
  const felder = Object.fromEntries(["studiengang", "erklaerung", "sprache", "vorwissen"].map((n) => [n, wert(n)]));
  const ok = await LERNKONTEXT.senden({ method: "PUT", body: { kurs: form.dataset.kurs, felder, notizen: wert("notizen"), kursnotizen: wert("kursnotizen") } }, "Gespeichert");
  neuZeichnen();
  if (!ok) eingaben();
});

document.addEventListener("change", (e) => {
  if (e.target.matches?.("[data-lernkontext-kurs]")) LERNKONTEXT.laden(e.target.value);
});

document.addEventListener("click", async (e) => {
  const link = e.target.closest?.("[data-lernkontext-zeigen]");
  if (link) { // von „Meine Fehler“: Karte mit diesem Kurs und offener Vorschau
    LERNKONTEXT.zeigen = true;
    LERNKONTEXT.daten = null;
    LERNKONTEXT.kurs = link.dataset.lernkontextZeigen;
  }
  const knopf = e.target.closest?.("[data-lernkontext]");
  if (!knopf) return;
  LERNKONTEXT.loeschen = knopf.dataset.lernkontext === "loeschen";
  if (knopf.dataset.lernkontext === "weg") await LERNKONTEXT.senden({ method: "DELETE" }, "Angaben gelöscht");
  neuZeichnen();
});

// Beim Verlassen der Einstellungen vergessen: Der Lernstand ändert sich beim Üben, die Vorschau soll aktuell sein
window.addEventListener("hashchange", () => {
  if (!location.hash.startsWith("#/einstellungen")) Object.assign(LERNKONTEXT, { daten: null, fehler: "", loeschen: false });
});

new MutationObserver(() => {
  const vorschau = LERNKONTEXT.zeigen && document.querySelector(".verteilt .lernkontext-vorschau");
  if (!vorschau) return;
  LERNKONTEXT.zeigen = false;
  vorschau.open = true;
  vorschau.closest(".einst-karte").scrollIntoView({ block: "start" });
}).observe(document.getElementById("inhalt"), { childList: true, subtree: true });
