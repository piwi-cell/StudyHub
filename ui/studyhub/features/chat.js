// =====================================================
// Baustein „Chat mit Claude“ (Panel rechts, auf jeder Seite erreichbar; server/features/chat/).
// Der Kontext folgt der Ansicht: im Tab „Zusammenfassung“ das geöffnete Lernthema (ein Dokument),
// sonst auf einer Modulseite der ganze Kurs. Der Verlauf liegt pro Kurs bzw. Dokument auf dem Server
// (GET/POST/DELETE /api/chat). Im Reader steht dasselbe Gespräch als Tab „Fragen“ neben der Vorlesung und
// bezieht sich auf die aufgeschlagene Seite. Antworten der KI kommen nur über markdown() bzw. esc() ins HTML.
// =====================================================

const CHAT = {
  offen: false,
  kontext: null, // { schluessel, kurs, pfad, label } oder { grund } ohne Kurs
  gezeichnet: null, // Schlüssel des zuletzt gezeichneten Kontexts
  daten: {}, // Schlüssel → { verlauf, anmelden, fehler } (vom Server geladen)
  wartet: {}, // Schlüssel → { text, seite, umfang, ersetzt }, solange Claude antwortet
  aendern: {}, // Schlüssel → { id, seite, umfang, entwurf }: diese Frage wird gerade geändert (entwurf: was vorher im Feld stand)
  entwurf: {}, // Schlüssel → noch nicht abgeschickter Text
  loeschen: null, // Schlüssel, für den „Wirklich löschen?“ gerade gezeigt wird
};

// Welcher Kurs bzw. welches Dokument ist gerade zu sehen?
CHAT.kontextErmitteln = function () {
  if (!LIVE.aktiv) return { grund: "Den Chat gibt es in der laufenden App." };
  const r = aktuelleRoute();
  const d = r.modul && MODUL_DETAILS[r.modul];
  if (!d) return { grund: "Öffne einen Kurs oder ein Lernthema, dann kennt Claude den Kontext." };
  if (!d.live) return { grund: "Für das Beispielmodul gibt es keinen Chat." };
  let pfad = null;
  if (r.tab === "zusammenfassung" && d.themen.length) {
    pfad = (d.themen.find((t) => t.nr === zustand.thema[r.modul]) || d.themen[0]).pfad || null;
  }
  return { schluessel: pfad || d.kurs, kurs: d.kurs, pfad, label: pfad ? `${d.kurs} · ${pfad.split("/").pop()}` : d.kurs };
};

// Nach jedem Zeichnen der Seite (route() in app.js): bei neuem Kontext das Panel neu zeichnen
CHAT.aktualisieren = function () {
  const k = CHAT.kontextErmitteln();
  const schluessel = k.schluessel || `-${k.grund}`;
  if (schluessel === CHAT.gezeichnet) return;
  CHAT.entwurfMerken();
  CHAT.kontext = k;
  CHAT.loeschen = null;
  if (CHAT.offen) {
    CHAT.zeichnen();
    CHAT.laden(k);
  }
};

CHAT.entwurfMerken = function () {
  const feld = document.querySelector("#chat textarea");
  if (feld && CHAT.kontext?.schluessel) CHAT.entwurf[CHAT.kontext.schluessel] = feld.value;
};

const chatAbfrage = (k) => new URLSearchParams(k.pfad ? { kurs: k.kurs, pfad: k.pfad } : { kurs: k.kurs });

// Alle Ansichten dieses Gesprächs neu zeichnen: Panel und Tab „Fragen“ im Reader teilen sich Verlauf und Entwurf
CHAT.neu = function (k) {
  if (CHAT.offen && CHAT.kontext?.schluessel === k.schluessel) CHAT.zeichnen();
  if (CHAT.imReader(k)) CHAT.tabZeichnen();
};

CHAT.laden = async function (k) {
  if (!k?.schluessel || CHAT.daten[k.schluessel]?.verlauf) return;
  try {
    const antwort = await api(`/api/chat?${chatAbfrage(k)}`);
    CHAT.daten[k.schluessel] = { verlauf: antwort.verlauf, anmelden: antwort.anmelden, gescannt: antwort.gescannt };
    CHAT.modelle = antwort.modelle || [];
    CHAT.modell = CHAT.modell || antwort.modell;
  } catch (fehler) {
    CHAT.daten[k.schluessel] = { fehler: fehler.message };
  }
  CHAT.neu(k);
};

const UMFANG = { dokument: "Ganzes Dokument", kurs: "Ganzer Kurs" }; // „seite“ steht als Seitenzahl da

// Seitenzahl als Knopf, wenn der Reader dorthin springen kann, sonst als Text
CHAT.seitenKnopf = (k, nr) => (k.pfad && /\.pdf$/i.test(k.pfad) && FEATURES.eingeschaltet("reader")
  ? `<button class="chat-seite" data-aktion="reader-seite" data-pfad="${esc(k.pfad)}" data-seite="${nr}">Seite ${nr}</button>`
  : `<span>Seite ${nr}</span>`);

CHAT.beitrag = function (b, k, frage) {
  if (b.rolle === "nutzer") {
    return `<div class="chat-bezug" data-frage="${esc(b.id)}">${UMFANG[b.umfang] ? `<span>${UMFANG[b.umfang]}, offen:</span>` : ""}${b.seite ? CHAT.seitenKnopf(k, b.seite) : ""}
        <button class="icon-knopf klein-knopf" data-aktion="chat-aendern" data-id="${esc(b.id)}" aria-label="Frage ändern und neu stellen" title="Ändern und neu stellen">${icon("notiz", 14)}</button>
        <button class="icon-knopf klein-knopf" data-aktion="chat-frage-loeschen" data-id="${esc(b.id)}" aria-label="Frage und Antwort löschen" title="Frage und Antwort löschen, auch aus dem Lernstand">${icon("schliessen", 14)}</button></div>
      <div class="chat-beitrag chat-nutzer">${esc(b.text)}</div>`;
  }
  const seiten = b.seiten || [];
  const quellen = seiten.length
    ? seiten.map((nr) => `<li>${CHAT.seitenKnopf(k, nr)}</li>`).join("")
    : (b.quellen || []).map((q) => `<li>${esc(q)}</li>`).join("");
  const ueben = k.pfad && /\.pdf$/i.test(k.pfad) && FEATURES.eingeschaltet("reader") && b.lernfrage && frage;
  return `<div class="chat-beitrag chat-claude">
      <div class="zf-md">${markdown(b.text)}</div>
      ${quellen ? `<ul class="chat-quellen ${seiten.length ? "chat-seiten" : ""}" aria-label="Quellen">${quellen}</ul>` : ""}
      ${b.zusatz ? `<div class="chat-extra"><h4>Allgemeinwissen, nicht aus deinen Unterlagen</h4><div class="zf-md">${markdown(b.zusatz)}</div></div>` : ""}
      ${b.tipp ? `<div class="chat-extra chat-tipp"><h4>${b.tipp_quelle ? `Lerntipp nach Erfahrungsbericht (${esc(b.tipp_quelle)})` : "Lerntipp, allgemein"}</h4>
        <div class="zf-md">${markdown(b.tipp)}</div>${b.tipp_beleg ? `<blockquote>„${esc(b.tipp_beleg)}“</blockquote>` : ""}</div>` : ""}
      ${b.hinweis ? `<p class="klein">${esc(b.hinweis)}</p>` : ""}
      ${b.merken ? `<div class="chat-extra chat-merken"><h4>Fürs Lernprofil</h4><p>${esc(b.merken)}</p>
        ${b.gemerkt ? '<span class="klein">Gemerkt</span>' : `<button class="knopf-hell" data-aktion="chat-merken" data-id="${esc(b.id)}" title="Ins Lernprofil übernehmen. Dann kennt es auch Claude Desktop">Merken</button>`}</div>` : ""}
      ${b.lernfrage || b.modell ? `<div class="chat-fuss">
        ${ueben ? `<button class="knopf-hell" data-aktion="reader-ueben" data-pfad="${esc(k.pfad)}" data-seite="${frage.seite || seiten[0] || ""}" data-schwerpunkt="${esc(frage.text.slice(0, 200))}">Dazu üben</button>` : ""}
        ${b.lernfrage ? `<span title="Als Nachfrage vermerkt, nicht als Schwäche. Zuordnung ändern: Seite „Meine Fehler“">Im Lernstand${b.thema ? `: ${esc(b.thema)}` : ""}</span>` : ""}
        ${b.modell ? `<span>${esc(b.modell)}</span>` : ""}</div>` : ""}
    </div>`;
};

CHAT.liest = (k, w) => (w.umfang === "kurs" || !k.pfad ? "die Kursunterlagen"
  : w.seite && w.umfang !== "dokument" ? `Seite ${w.seite}` : "das Dokument");

// Inhalt des Gesprächs (Panel und Tab). `leer`: Text, solange noch nichts gefragt wurde
CHAT.gespraechHtml = function (k, leer) {
  const d = CHAT.daten[k.schluessel] || {};
  const wartet = CHAT.wartet[k.schluessel];
  const verlauf = d.verlauf || [];
  if (d.fehler && !d.verlauf) return `<p class="chat-leer">${esc(d.fehler)}</p>`;
  if (!d.verlauf) return '<p class="chat-leer">Lädt …</p>';
  const laeuft = wartet ? `<div class="chat-beitrag chat-nutzer">${esc(wartet.text)}</div>
    <div class="chat-beitrag chat-claude chat-wartet" role="status">${icon("sync", 14)} Claude liest ${CHAT.liest(k, wartet)} …</div>` : "";
  let html = "";
  let gezeigt = false;
  verlauf.forEach((b, i) => {
    if (wartet?.ersetzt && b.id === wartet.ersetzt) { // geänderte Frage: die neue Antwort kommt an dieselbe Stelle
      if (!gezeigt) html += laeuft;
      gezeigt = true;
    } else html += CHAT.beitrag(b, k, verlauf[i - 1]);
  });
  if (!gezeigt) html += laeuft;
  if (!html) html = `<p class="chat-leer">${leer}</p>`;
  if (d.fehler) html += `<p class="chat-fehler" role="alert">${esc(d.fehler)}</p>`;
  if (d.anmelden) html += `<p class="chat-fehler">${esc(d.anmelden)} <a href="#/einstellungen">Zu den Einstellungen</a></p>`;
  return html;
};

CHAT.aendernZeile = (k) => (CHAT.aendern[k.schluessel]
  ? `<div class="chat-umfang"><span>Frage ändern${CHAT.aendern[k.schluessel].seite ? ` (Seite ${CHAT.aendern[k.schluessel].seite})` : ""}</span>
      <button class="chat-text-knopf" data-aktion="chat-aendern-abbrechen">Abbrechen</button></div>` : "");

// kurz: im schmalen Tab nur das Symbol, damit Umfang, Modell und Löschen in eine Zeile passen
CHAT.loeschKnopf = (k, kurz) => (CHAT.daten[k.schluessel]?.verlauf?.length
  ? `<button class="chat-text-knopf" data-aktion="chat-loeschen" aria-label="${CHAT.loeschen === k.schluessel ? "Wirklich löschen?" : "Verlauf löschen"}" title="Verlauf löschen. Der Lernstand behält deine Fragen">${CHAT.loeschen === k.schluessel ? "Wirklich löschen?" : kurz ? icon("papierkorb", 15) : "Verlauf löschen"}</button>` : "");

// Nach dem Zeichnen: Anfang der neuesten Frage nach oben, damit lange Antworten von vorn gelesen werden.
// Solange Claude arbeitet oder ein Fehler gemeldet wird, ans Ende.
CHAT.scrollen = function (liste, k) {
  liste.scrollTop = liste.scrollHeight;
  const d = CHAT.daten[k.schluessel];
  if (!d?.verlauf?.length || d.fehler || CHAT.wartet[k.schluessel]) return;
  const neueste = d.verlauf.reduce((a, b) => ((b.zeit || 0) >= (a.zeit || 0) ? b : a));
  const frage = [...liste.querySelectorAll("[data-frage]")].find((f) => f.dataset.frage === neueste.id);
  if (frage) liste.scrollTop += frage.getBoundingClientRect().top - liste.getBoundingClientRect().top - 8;
};

CHAT.zeichnen = function () {
  const panel = $("#chat");
  const k = CHAT.kontext || CHAT.kontextErmitteln();
  CHAT.kontext = k;
  CHAT.gezeichnet = k.schluessel || `-${k.grund}`;
  const d = CHAT.daten[k.schluessel] || {};
  const mitte = k.schluessel
    ? CHAT.gespraechHtml(k, `Frag etwas ${k.pfad ? "zu diesem Dokument" : "zu diesem Kurs"}. Claude antwortet aus
        ${k.pfad ? "dem Dokument" : "den Kursunterlagen"} und nennt die Quelle. Allgemeinwissen und Lerntipps stehen getrennt darunter.`)
    : `<p class="chat-leer">${esc(k.grund)}</p>`;
  const sperre = !k.schluessel || !d.verlauf || Boolean(CHAT.wartet[k.schluessel]);
  panel.innerHTML = `
    <header class="chat-kopf">
      <div class="chat-titel">
        <h2>Chat mit Claude</h2>
        <p class="klein chat-kontext" title="${esc(k.label || "")}">${k.label ? `Kontext: ${esc(k.label)}` : "Kein Kontext"}</p>
      </div>
      ${CHAT.loeschKnopf(k)}
      <button class="icon-knopf klein-knopf" data-aktion="chat-umschalten" aria-label="Chat schließen">${icon("schliessen", 16)}</button>
    </header>
    <div class="chat-verlauf" id="chat-verlauf" aria-live="polite">${mitte}</div>
    ${CHAT.aendernZeile(k)}
    <form class="chat-form" data-form="chat">
      <textarea class="eingabe" name="text" rows="2" maxlength="4000" aria-label="Frage an Claude"
        placeholder="${k.schluessel ? "Frage stellen …" : "Erst einen Kurs öffnen"}" ${sperre ? "disabled" : ""}>${esc(CHAT.entwurf[k.schluessel] || "")}</textarea>
      <button class="pille" ${sperre ? "disabled" : ""} aria-label="Senden">${icon("senden", 16)}</button>
    </form>`;
  CHAT.scrollen($("#chat-verlauf"), k);
};

CHAT.umschalten = function (offen = !CHAT.offen) {
  CHAT.offen = offen;
  document.body.classList.toggle("chat-offen", offen);
  $("#chat").hidden = !offen;
  $("#chat-knopf").setAttribute("aria-expanded", String(offen));
  if (!offen) return CHAT.entwurfMerken();
  CHAT.kontext = CHAT.kontextErmitteln();
  CHAT.zeichnen();
  CHAT.laden(CHAT.kontext);
  document.querySelector("#chat textarea:not([disabled])")?.focus();
};

// ---------- Tab „Fragen“ im Reader (Andockstelle readerTabs in js/features.js) ----------

CHAT.tab = { el: null, k: null, seite: 1, umfang: "seite" }; // umfang: seite | dokument | kurs

const chatKontext = (pfad) => ({ schluessel: pfad, kurs: pfad.split("/")[0], pfad });

CHAT.imReader = (k) => Boolean(CHAT.tab.el?.isConnected && CHAT.tab.el.querySelector(".chat-form") && CHAT.tab.k.schluessel === k.schluessel);

// Zuletzt gestellte Frage zum Dokument: Der Reader öffnet dort, wenn danach nicht geübt wurde
CHAT.zuletzt = async function (pfad) {
  const k = chatKontext(pfad);
  await CHAT.laden(k);
  const fragen = (CHAT.daten[pfad]?.verlauf || []).filter((b) => b.rolle === "nutzer");
  const letzte = fragen.sort((a, b) => b.zeit - a.zeit)[0];
  return letzte ? { seite: letzte.seite, zeit: letzte.zeit } : null;
};

CHAT.gespraech = function (pfad) {
  const verlauf = CHAT.daten[pfad]?.verlauf || [];
  return verlauf.flatMap((b, i) => (b.rolle === "claude" && verlauf[i - 1]?.rolle === "nutzer"
    ? [{ frage: verlauf[i - 1].text, antwort: b.text.slice(0, 2000), seite: verlauf[i - 1].seite || null, eingetragen: Boolean(b.lernfrage) }] : [])).slice(-6);
};

CHAT.tabOeffnen = function (el, { pfad, seite }) {
  const t = CHAT.tab;
  const frisch = !el.querySelector(".chat-form") || t.k?.schluessel !== pfad;
  Object.assign(t, { el, seite, k: chatKontext(pfad), umfang: frisch ? "seite" : t.umfang });
  if (frisch) {
    el.innerHTML = `
      <div class="chat-verlauf" aria-live="polite"></div>
      <div class="chat-tab-umfang"></div>
      <form class="chat-form" data-form="chat-reader">
        <textarea class="eingabe" name="text" rows="2" maxlength="4000" aria-label="Frage an Claude">${esc(CHAT.entwurf[pfad] || "")}</textarea>
        <button class="pille" aria-label="Senden">${icon("senden", 16)}</button>
      </form>`;
    CHAT.laden(t.k);
  }
  CHAT.tabZeichnen(frisch);
};

// Nur Verlauf und Umfang neu, das Eingabefeld bleibt: Während Claude antwortet, lässt sich die nächste Frage tippen
CHAT.tabZeichnen = function (nachUnten) {
  const { el, k, seite } = CHAT.tab;
  const gescannt = Boolean(CHAT.daten[k.schluessel]?.gescannt); // ohne Textfassung nur seitenweise
  if (gescannt && CHAT.tab.umfang === "dokument") CHAT.tab.umfang = "seite";
  const { umfang } = CHAT.tab;
  const liste = el.querySelector(".chat-verlauf");
  const stand = CHAT.gespraechHtml(k, `Frag etwas zu Seite ${seite}. Claude sieht die Seite als Bild, auch Formeln, Grafiken und Gescanntes.
    Allgemeinwissen und Lerntipps stehen getrennt unter der Antwort.`);
  if (stand !== CHAT.tab.stand || nachUnten) { // beim Blättern bleibt der Scrollstand
    liste.innerHTML = stand;
    CHAT.scrollen(liste, k);
    CHAT.tab.stand = stand;
  }
  const aendern = CHAT.aendern[k.schluessel];
  const wahl = (wert, name, mehr) => `<button type="button" class="segment-knopf" data-aktion="chat-umfang" data-umfang="${wert}" aria-pressed="${umfang === wert}" ${mehr}>${name}</button>`;
  const modelle = CHAT.modelle || [];
  const imModell = el.querySelector(".chat-modell")?.matches(":focus");
  el.querySelector(".chat-tab-umfang").innerHTML = `
    <div class="chat-umfang">${aendern ? `<span>Frage ändern</span> <button class="chat-text-knopf" data-aktion="chat-aendern-abbrechen">Abbrechen</button>` : ""}
      <div class="segment" role="group" aria-label="Worauf sich die Frage bezieht">${wahl("seite", `Seite ${seite}`, 'title="Bild der Seite und Text drumherum"')}${wahl("dokument", "Dokument", gescannt ? 'disabled title="Gescanntes Dokument: Claude liest es nur seitenweise"' : 'title="Text des ganzen Dokuments, dazu das Bild der offenen Seite"')}${wahl("kurs", "Kurs", 'title="Alle Unterlagen des Kurses, dazu das Bild der offenen Seite. Dauert länger"')}</div>
      ${modelle.length ? `<label class="chat-modell-wahl"><select class="chat-modell" aria-label="Modell" title="${esc(modelle.find((m) => m.id === CHAT.modell)?.info || "")}">${modelle.map((m) => `<option value="${esc(m.id)}" title="${esc(m.info)}" ${m.id === CHAT.modell ? "selected" : ""}>${esc(m.name)}</option>`).join("")}</select>${icon("chevron", 12)}</label>` : ""}
      ${aendern ? "" : CHAT.loeschKnopf(k, true)}</div>`;
  if (imModell) el.querySelector(".chat-modell")?.focus(); // Tastatur bleibt an der Auswahl
  el.querySelector("textarea").placeholder = { dokument: "Frage zum ganzen Dokument …", kurs: "Frage zum ganzen Kurs …" }[umfang] || `Frage zu Seite ${seite} …`;
  el.querySelector(".chat-form .pille").disabled = Boolean(CHAT.wartet[k.schluessel]) || !CHAT.daten[k.schluessel]?.verlauf;
};

// Welches Gespräch meint ein Knopf? Im Reader das des Tabs, sonst das des Panels
CHAT.aktuell = (el) => (el?.closest?.("#reader") ? CHAT.tab.k : CHAT.kontext);

// Entwurf setzen und in beiden Ansichten zeigen
CHAT.entwurfSetzen = function (k, text, fokus) {
  CHAT.entwurf[k.schluessel] = text;
  const tab = CHAT.imReader(k) ? CHAT.tab.el.querySelector("textarea") : null;
  if (tab) tab.value = text;
  CHAT.neu(k);
  if (fokus) (tab || document.querySelector("#chat textarea:not([disabled])"))?.focus();
};

// ---------- Fragen stellen, ändern, löschen ----------

CHAT.senden = async function (k, text, seite, umfang = "", modell = "") {
  const frage = text.trim();
  if (!k?.schluessel || !frage || CHAT.wartet[k.schluessel]) return;
  const d = CHAT.daten[k.schluessel];
  if (!d?.verlauf) return;
  const aendern = CHAT.aendern[k.schluessel];
  delete CHAT.aendern[k.schluessel];
  CHAT.wartet[k.schluessel] = { text: frage, seite, umfang, ersetzt: aendern?.id };
  d.fehler = null;
  CHAT.entwurfSetzen(k, aendern?.entwurf || "");
  try {
    const a = await api("/api/chat", { method: "POST", body: { kurs: k.kurs, pfad: k.pfad, text: frage, seite: seite || null, umfang, modell, ersetzt: aendern?.id || "" } });
    const stelle = aendern ? d.verlauf.findIndex((b) => b.id === aendern.id) : -1;
    if (aendern) d.verlauf = d.verlauf.filter((b) => b.id !== aendern.id);
    d.verlauf.splice(stelle < 0 ? d.verlauf.length : stelle, 0, ...a.beitraege);
    d.anmelden = "";
  } catch (fehler) {
    d.fehler = fehler.message;
    if (!CHAT.entwurf[k.schluessel]) { // Frage nicht verlieren, aber auch nichts inzwischen Getipptes überschreiben
      if (aendern) CHAT.aendern[k.schluessel] = aendern;
      delete CHAT.wartet[k.schluessel];
      CHAT.entwurfSetzen(k, frage);
    } else d.fehler += ` (Deine Frage war: ${frage})`;
  } finally {
    delete CHAT.wartet[k.schluessel];
    CHAT.neu(k); // Inzwischen woanders: die Antwort steht im Verlauf, sobald der Kontext wieder gilt
    if (CHAT.offen && CHAT.kontext?.schluessel === k.schluessel && !CHAT.imReader(k)) document.querySelector("#chat textarea")?.focus();
  }
};

CHAT.aendernStarten = function (id, el) {
  const k = CHAT.aktuell(el);
  const frage = CHAT.daten[k.schluessel]?.verlauf?.find((b) => b.id === id && b.rolle === "nutzer");
  if (!frage || CHAT.wartet[k.schluessel]) return;
  CHAT.entwurfMerken();
  const vorher = CHAT.aendern[k.schluessel];
  CHAT.aendern[k.schluessel] = { id, seite: frage.seite || null, umfang: frage.umfang || (frage.seite ? "seite" : "dokument"), entwurf: vorher ? vorher.entwurf : CHAT.entwurf[k.schluessel] || "" };
  if (CHAT.imReader(k)) {
    CHAT.tab.umfang = CHAT.aendern[k.schluessel].umfang;
    if (frage.seite) FEATURES.aktion("reader-seite", { pfad: k.pfad, seite: frage.seite });
  }
  CHAT.entwurfSetzen(k, frage.text, true);
};

CHAT.aendernAbbrechen = function (k) {
  const aendern = CHAT.aendern[k.schluessel];
  if (!aendern) return;
  delete CHAT.aendern[k.schluessel];
  CHAT.entwurfSetzen(k, aendern.entwurf, true);
};

CHAT.frageLoeschen = async function (id, el) {
  const k = CHAT.aktuell(el);
  if (CHAT.wartet[k.schluessel]) return;
  const abfrage = chatAbfrage(k);
  abfrage.set("id", id);
  try {
    await api(`/api/chat?${abfrage}`, { method: "DELETE" });
    const d = CHAT.daten[k.schluessel];
    d.verlauf = d.verlauf.filter((b) => b.id !== id);
    if (CHAT.aendern[k.schluessel]?.id === id) CHAT.aendernAbbrechen(k);
  } catch (fehler) {
    zeigeToast(fehler.message);
  }
  CHAT.entwurfMerken();
  CHAT.neu(k);
};

// Vorgeschlagene Notiz ins Lernprofil übernehmen (nur auf Klick)
CHAT.merken = async function (id, el) {
  const k = CHAT.aktuell(el);
  try {
    await api("/api/chat/merken", { method: "POST", body: { kurs: k.kurs, pfad: k.pfad, id } });
    const b = CHAT.daten[k.schluessel].verlauf.find((x) => x.id === id && x.rolle === "claude");
    if (b) b.gemerkt = true;
  } catch (fehler) {
    zeigeToast(fehler.message);
  }
  CHAT.entwurfMerken();
  CHAT.neu(k);
};

CHAT.verlaufLoeschen = async function (el) {
  const k = CHAT.aktuell(el);
  if (!k?.schluessel || CHAT.wartet[k.schluessel]) return;
  CHAT.entwurfMerken();
  if (CHAT.loeschen !== k.schluessel) { // erster Klick fragt nach
    CHAT.loeschen = k.schluessel;
    return CHAT.neu(k);
  }
  CHAT.loeschen = null;
  try {
    await api(`/api/chat?${chatAbfrage(k)}`, { method: "DELETE" });
    CHAT.daten[k.schluessel].verlauf = [];
  } catch (fehler) {
    zeigeToast(fehler.message);
  }
  CHAT.neu(k);
};

document.addEventListener("submit", (e) => {
  const form = e.target.closest('[data-form="chat"], [data-form="chat-reader"]');
  if (!form) return;
  e.preventDefault();
  const text = form.elements.text.value;
  if (form.dataset.form === "chat-reader") CHAT.senden(CHAT.tab.k, text, CHAT.tab.seite, CHAT.tab.umfang, CHAT.modelle?.length ? CHAT.modell : "");
  else {
    const aendern = CHAT.aendern[CHAT.kontext?.schluessel];
    CHAT.senden(CHAT.kontext, text, aendern?.seite, aendern?.seite ? aendern.umfang : "");
  }
});

document.addEventListener("change", (e) => {
  if (!e.target.matches?.(".chat-modell")) return;
  CHAT.modell = e.target.value;
  e.target.title = CHAT.modelle.find((m) => m.id === CHAT.modell)?.info || "";
});

document.addEventListener("input", (e) => { // Entwurf des Tabs übersteht Schließen und Tabwechsel
  if (e.target.closest?.('[data-form="chat-reader"]')) CHAT.entwurf[CHAT.tab.k.schluessel] = e.target.value;
});

document.addEventListener("keydown", (e) => {
  const feld = e.target.closest?.('#chat textarea, [data-form="chat-reader"] textarea');
  if (feld && e.key === "Enter" && !e.shiftKey && !e.isComposing) { // Enter sendet, Umschalt+Enter macht eine neue Zeile
    e.preventDefault();
    feld.form.requestSubmit();
  } else if (feld && e.key === "Escape" && CHAT.aendern[CHAT.aktuell(feld)?.schluessel]) {
    CHAT.aendernAbbrechen(CHAT.aktuell(feld));
  } else if (e.key === "Escape" && CHAT.offen && e.target.closest?.("#chat")) {
    CHAT.umschalten(false);
    $("#chat-knopf").focus();
  }
});

FEATURES.register({
  id: "chat",
  panels: [{
    id: "chat", element: "#chat",
    knopf: { id: "chat-knopf", icon: "chat", label: "Chat mit Claude", aktion: "chat-umschalten" },
    beiRoute: () => CHAT.aktualisieren(), // Panel folgt dem gerade angesehenen Kurs bzw. Dokument
  }],
  readerTabs: [{
    id: "fragen", name: "Fragen", icon: "chat", rang: 10,
    zeichnen: CHAT.tabOeffnen, zuletzt: CHAT.zuletzt, gespraech: CHAT.gespraech,
  }],
  aktionen: {
    "chat-umschalten": () => CHAT.umschalten(),
    "chat-loeschen": (ds, e) => CHAT.verlaufLoeschen(e.target),
    "chat-frage-loeschen": (ds, e) => CHAT.frageLoeschen(ds.id, e.target),
    "chat-aendern": (ds, e) => CHAT.aendernStarten(ds.id, e.target),
    "chat-aendern-abbrechen": (ds, e) => CHAT.aendernAbbrechen(CHAT.aktuell(e.target)),
    "chat-umfang": (ds) => { CHAT.tab.umfang = ds.umfang; CHAT.tabZeichnen(); },
    "chat-merken": (ds, e) => CHAT.merken(ds.id, e.target),
  },
  tour: [{ ziel: "#chat-knopf", text: "Hier fragst du Claude zum gerade geöffneten Kurs oder Dokument." }],
});
