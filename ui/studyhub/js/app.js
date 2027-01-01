// =====================================================
// StudyHub – App-Logik (ohne Framework, bewusst einfach)
//
// Aufbau:
//   1) Zustand & Konstanten
//   2) Hilfsfunktionen (Ring, Datum, Toast, Vorlesen …)
//   3) Lernplan-Logik (Status, Fortschritt)
//   4) Register (Sidebar)
//   5) Seiten: Startseite, Modulseite
//   6) Tabs: Dokumente, Lernplan, Zusammenfassung,
//            Karteikarten; Lernseiten kommen als Baustein (features/lernseiten.js)
//   7) Router (welche Seite?) & Klicks
//
// Navigation läuft über den Teil der URL hinter dem #:
//   #/                          → Startseite
//   #/modul/fima/dokumente      → Modul Finanzmathematik, Tab Dokumente (erster Tab)
// =====================================================

// ---------- 1) Zustand & Konstanten ----------

const $ = (selektor) => document.querySelector(selektor);

const UEBERSPRUNGEN_KEY = "studyhub.weiterlernen.uebersprungen";
function uebersprungeneLaden() {
  try { return new Set(JSON.parse(localStorage.getItem(UEBERSPRUNGEN_KEY) || "[]")); } catch (_) { return new Set(); }
}

const zustand = {
  // Welche Semester im Register aufgeklappt sind (aktuelle offen, alte zu)
  offeneSemester: new Set(DATEN.semester.filter((s) => s.status === "aktuell").map((s) => s.id)),
  animieren: true, // Seite beim nächsten Zeichnen einblenden (nur bei Seitenwechsel)
  features: {}, // eigener Zustand der Bausteine (features.js), je Baustein-ID

  // Lernplan
  auswahlModus: false, // Tab „Dokumente“: Dateien markieren und gemeinsam einer Art zuordnen
  auswahl: new Set(), // markierte Pfade (unabhängig vom Erledigt-Haken)
  sichtbarePfade: [], // Pfade in der gezeichneten Reihenfolge (für „Alle“ und Shift-Klick)
  gruppenPfade: {}, // Gruppen-Schlüssel → Pfade der Gruppe
  letzteMarkierung: null,
  auswahlZiel: "", // gewählte Art in der Leiste ("" = noch keine, "auto" = automatische Zuordnung)
  uebersprungen: uebersprungeneLaden(), // Pfade, die „Weiterlernen“ nicht mehr vorschlägt (nur in diesem Browser/Fenster)
  lernplanFilter: "alles", // alles | nochmal | offen
  offeneBereiche: new Set(["tut3"]),
  offeneNotizen: new Set(),
  ausgeblendetOffen: new Set(), // Module, deren Liste „Ausgeblendet“ aufgeklappt ist
  // Tab „Dokumente“: zugeklappte Dokumentgruppen ("<Modul>|<Gruppe>") und Lernplan-Karten ("<Modul>|lernplan"),
  // merkt sich der Server (config.json → zugeklappt), weil das App-Fenster localStorage nicht behält
  zugeklappt: new Set(),

  // Zusammenfassung
  thema: { fima: 3 }, // gerade geöffnetes Thema pro Modul
  einfach: new Set(), // Themen in „Einfacher erklären“-Ansicht, z. B. "fima-3"
  zfLaedt: null, // "karten" | "einfach" während einer simulierten KI-Aktion
  zfEditor: null, // Modul-ID, solange dort eine eigene Zusammenfassung geschrieben wird
};

const STATUS = {
  offen: { label: "offen", klasse: "status-offen" },
  inArbeit: { label: "in Arbeit", klasse: "status-arbeit" },
  erledigt: { label: "erledigt", klasse: "status-erledigt" },
  nochmal: { label: "nochmal üben", klasse: "status-nochmal" },
};
// Antippen schaltet in dieser Reihenfolge weiter
const STATUS_REIHENFOLGE = ["offen", "inArbeit", "erledigt", "nochmal"];

const AMPEL = { sitzt: "sitzt", unsicher: "unsicher", offen: "offen" };

// Tabs der Modulseite in zwei Gruppen (Grundlage │ Lernen); die frühere Übersicht ist das Kopfband über den Tabs. Lernseiten (Baustein) reihen sich in „Lernen“ ein.
function tabGruppen(modulId) {
  // Echte Kurse: Lernplan steckt im Tab „Dokumente“ (jede Datei direkt abhaken)
  const live = Boolean(MODUL_DETAILS[modulId]?.live);
  const grundlage = live
    ? [{ id: "dokumente", name: "Dokumente", icon: "dokument" }]
    : [{ id: "dokumente", name: "Dokumente", icon: "dokument" }, { id: "lernplan", name: "Lernplan", icon: "lernplan" }];

  return [
    { label: "Grundlage", tabs: [...grundlage, ...FEATURES.kursTabs("Grundlage", live, MODUL_DETAILS[modulId])] },
    {
      label: "Lernen",
      tabs: [
        { id: "zusammenfassung", name: "Zusammenfassung", icon: "zusammenfassung" },
        ...FEATURES.kursTabs("Lernen", live, MODUL_DETAILS[modulId]), // Tabs der Bausteine (features.js)
        { id: "bausteine", name: "Bausteine in diesem Fach", icon: "plus", nurIcon: true },
      ],
    },
  ];
}

// ---------- 2) Hilfsfunktionen ----------

// Alle Module aus allen Semestern (Kopie mit Verweis aufs Semester)
function alleModule() {
  return DATEN.semester.flatMap((sem) => sem.module.map((m) => ({ ...m, semester: sem })));
}

function findeModul(id) {
  return alleModule().find((m) => m.id === id);
}

// Das Original-Objekt in DATEN (zum Ändern, z. B. Fortschritt)
function modulDaten(id) {
  return DATEN.semester.flatMap((s) => s.module).find((m) => m.id === id);
}

// „1 Datei“, „3 Dateien“
function anzahl(n, eins, mehr) {
  return `${n} ${n === 1 ? eins : mehr}`;
}

function begruessung() {
  const stunde = new Date().getHours();
  if (stunde < 11) return "Guten Morgen";
  if (stunde < 18) return "Guten Tag";
  return "Guten Abend";
}

// "2026-10-21" → "21. Okt.", länger als etwa zehn Monate her: "21. Okt. 2025"
function datumKurz(iso, jetzt = new Date()) {
  const alt = Math.abs(jetzt - new Date(iso)) > 300 * 864e5;
  return new Date(iso).toLocaleDateString("de-DE", { day: "numeric", month: "short", ...(alt ? { year: "numeric" } : {}) });
}

function heuteLang() {
  return new Date().toLocaleDateString("de-DE", { weekday: "long", day: "numeric", month: "long" });
}

const pause = (ms) => new Promise((r) => setTimeout(r, ms));

// Fortschrittsring als SVG. prozent = null bedeutet "noch nicht gestartet"
function ring(prozent, groesse = 44, dicke = 4, mitText = true) {
  const radius = (groesse - dicke) / 2;
  const umfang = 2 * Math.PI * radius;
  const versatz = umfang * (1 - (prozent ?? 0) / 100);
  const mitte = groesse / 2;
  const text = prozent == null ? "–" : `${prozent}\u202f%`;
  const ariaText = prozent == null ? "Lernstand: noch nicht gestartet" : `Lernstand ${prozent} Prozent`;

  return `
    <span class="ring-wrap" role="img" aria-label="${ariaText}">
      <svg width="${groesse}" height="${groesse}" viewBox="0 0 ${groesse} ${groesse}" aria-hidden="true">
        <circle class="ring-spur" cx="${mitte}" cy="${mitte}" r="${radius}" fill="none" stroke-width="${dicke}"/>
        <circle class="ring-wert" cx="${mitte}" cy="${mitte}" r="${radius}" fill="none" stroke-width="${dicke}"
          stroke-linecap="round" stroke-dasharray="${umfang}" stroke-dashoffset="${versatz}"
          transform="rotate(-90 ${mitte} ${mitte})"/>
      </svg>
      ${mitText ? `<span class="ring-text" style="font-size:${Math.round(groesse * 0.27)}px">${text}</span>` : ""}
    </span>`;
}

// Formel als HTML: entweder einfacher Text oder mit echtem Bruch (Zähler über Nenner)
function formelAusdruck(f) {
  if (f.bruch) {
    return `${f.vor || ""} <span class="bruch"><span>${f.bruch[0]}</span><span>${f.bruch[1]}</span></span>`;
  }
  return f.text;
}

// Kurze Meldung unten einblenden
let toastTimer;
function zeigeToast(text) {
  const toast = $("#toast");
  toast.textContent = text;
  toast.classList.add("sichtbar");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove("sichtbar"), 2800);
}

// HTML-Tags und Zeichen-Codes (&amp; …) entfernen, z. B. fürs Vorlesen
function nurText(html) {
  const el = document.createElement("textarea");
  el.innerHTML = String(html).replace(/<[^>]+>/g, " ");
  return el.value.replace(/\s+/g, " ").trim();
}

// Vorlesen mit der Stimme des Systems (Browser-Sprachausgabe).
// Gibt ein Promise zurück, das fertig ist, wenn der Text zu Ende gesprochen wurde.
function sprich(text, optionen = {}) {
  return sprichBrowser(text, optionen);
}

function sprichBrowser(text, { stumm = false } = {}) {
  return new Promise((fertig) => {
    const schaetzung = Math.min(12000, 800 + text.length * 55); // falls es keine Stimme gibt
    if (stumm || !("speechSynthesis" in window)) {
      setTimeout(fertig, schaetzung);
      return;
    }
    speechSynthesis.cancel();
    const satz = new SpeechSynthesisUtterance(nurText(text));
    satz.lang = "de-DE";
    const stimme = speechSynthesis.getVoices().find((v) => v.lang.startsWith("de"));
    if (stimme) satz.voice = stimme;
    let erledigt = false;
    const ende = () => { if (!erledigt) { erledigt = true; fertig(); } };
    satz.onend = ende;
    satz.onerror = ende;
    setTimeout(ende, schaetzung + 8000); // Sicherheitsnetz, falls onend nie kommt
    speechSynthesis.speak(satz);
  });
}

function vorlesen(text) {
  zeigeToast("Wird vorgelesen …");
  sprich(text);
}

// Füllt alle Elemente mit data-icon="…" mit dem passenden Icon (für die Top-Bar)
function iconsEinsetzen() {
  document.querySelectorAll("[data-icon]").forEach((el) => {
    el.innerHTML = icon(el.dataset.icon, el.dataset.icon === "logo" ? 22 : 18);
  });
}

// ---------- 3) Lernplan-Logik ----------

function alleEintraege(lp) {
  return [...lp.kapitel.flatMap((k) => k.eintraege), ...lp.bereiche.flatMap((b) => b.aufgaben)];
}

function zaehleStatus(liste) {
  const zahl = (status) => liste.filter((e) => e.status === status).length;
  return { erledigt: zahl("erledigt"), nochmal: zahl("nochmal"), gesamt: liste.length };
}

// Stand beim Laden merken, damit Änderungen die Gesamtzahlen (52 von 217) verschieben
const LERNPLAN_START = {};
for (const [id, d] of Object.entries(MODUL_DETAILS)) {
  LERNPLAN_START[id] = zaehleStatus(alleEintraege(d.lernplan));
}

// Gesamtfortschritt: Mock-Gesamtzahlen + alles, was in der Demo geändert wurde
function lernstand(modulId) {
  const lp = MODUL_DETAILS[modulId].lernplan;
  const jetzt = zaehleStatus(alleEintraege(lp));
  if (!lp.basis) {
    // Echte Kurse: nur das zählen, was wirklich da ist
    return {
      erledigt: jetzt.erledigt,
      nochmal: jetzt.nochmal,
      offen: jetzt.gesamt - jetzt.erledigt - jetzt.nochmal,
      gesamt: jetzt.gesamt,
      prozent: jetzt.gesamt ? Math.round((jetzt.erledigt / jetzt.gesamt) * 100) : 0,
    };
  }
  const start = LERNPLAN_START[modulId];
  const erledigt = lp.basis.erledigt + jetzt.erledigt - start.erledigt;
  const nochmal = lp.basis.nochmal + jetzt.nochmal - start.nochmal;
  return {
    erledigt,
    nochmal,
    offen: lp.basis.gesamt - erledigt - nochmal,
    gesamt: lp.basis.gesamt,
    prozent: Math.round((erledigt / lp.basis.gesamt) * 100),
  };
}

function findeEintrag(modulId, eintragId) {
  return alleEintraege(MODUL_DETAILS[modulId].lernplan).find((e) => e.id === eintragId);
}

function setzeStatus(modulId, eintragId, status) {
  const e = findeEintrag(modulId, eintragId);
  if (!e) return;
  e.status = status;
  LIVE.eintragGeaendert(e); // bei echten Kursen im Browser speichern
  const stand = lernstand(modulId);
  const m = modulDaten(modulId);
  m.fortschritt = stand.prozent;
  m.zeile = `${stand.erledigt} von ${stand.gesamt} ${MODUL_DETAILS[modulId].live ? "erledigt" : "Einträgen"}`;
}

// Der nächste Eintrag aus der Vorlesung, der noch nicht erledigt ist (Knopf „Weiterlernen“ im Kopfband)
function naechsteAufgaben(lp, anzahl = 1) {
  return lp.kapitel
    .flatMap((k) => k.eintraege.map((e) => ({ ...e, kapitel: `${k.nr} ${k.titel}` })))
    .filter((e) => e.status !== "erledigt")
    .slice(0, anzahl);
}

function statusKnopf(modulId, e) {
  const s = STATUS[e.status];
  return `<button class="status ${s.klasse}" data-aktion="status-weiter" data-modul="${modulId}" data-id="${e.id}"
    data-fokus="status-${e.id}" aria-label="${e.titel}: Status ${s.label}. Antippen zum Weiterschalten">${s.label}</button>`;
}

// ---------- 4) Register (Sidebar) ----------

function renderSidebar(aktivesModulId, seite = "start") {
  const istStart = !aktivesModulId && seite === "start";
  const navLink = (ziel, iconName, text) => {
    const aktiv = seite === ziel;
    return `<a href="#/${ziel}" class="nav-start nav-unten ${aktiv ? "aktiv" : ""}" ${aktiv ? 'aria-current="page"' : ""}>${icon(iconName)} ${text}</a>`;
  };

  const semesterHtml = DATEN.semester
    .map((sem) => {
      const offen = zustand.offeneSemester.has(sem.id);
      const module = sem.module
        .map((m) => {
          const aktiv = m.id === aktivesModulId;
          return `
            <li>
              <a href="#/modul/${m.id}/dokumente" class="modul-link ${aktiv ? "aktiv" : ""}" ${aktiv ? 'aria-current="page"' : ""}>
                ${ring(m.fortschritt, 26, 3, false)}
                <span class="modul-name">${silben(m.name)}${m.beispiel && LIVE.aktiv ? ' <span class="mini">Beispiel</span>' : ""}</span>
                <span class="modul-prozent">${m.fortschritt == null ? "–" : m.fortschritt + " %"}</span>
              </a>
            </li>`;
        })
        .join("");

      return `
        <section class="semester">
          <button class="semester-kopf" data-aktion="semester-umschalten" data-id="${sem.id}" data-fokus="sem-${sem.id}"
            aria-expanded="${offen}" aria-controls="sem-${sem.id}">
            <span>${sem.name} · ${sem.status}</span>${icon("chevron", 16)}
          </button>
          <ul id="sem-${sem.id}" ${offen ? "" : "hidden"}>${module}</ul>
        </section>`;
    })
    .join("");

  $("#sidebar").innerHTML = `
    <a href="#/" class="nav-start ${istStart ? "aktiv" : ""}" ${istStart ? 'aria-current="page"' : ""}>
      ${icon("start")} Startseite
    </a>
    <div class="sidebar-trenner" role="separator"></div>
    ${semesterHtml}
    <div class="sidebar-unten">
      ${FEATURES.seiten().map((s) => navLink(s.id, s.icon, s.name)).join("")}
      ${navLink("kurse", "glossar", "Kurse")}
      ${navLink("einstellungen", "einstellungen", "Einstellungen")}
    </div>`;
}

// ---------- 5a) Startseite ----------

function seiteStart() {
  // Mit echten Daten gibt es keinen Klausurtermin (ILIAS kennt keinen) und keinen Vornamen
  const klausurModul = DATEN.naechsteKlausur ? findeModul(DATEN.naechsteKlausur.modulId) : null;
  const aktuell = DATEN.semester.find((s) => s.status === "aktuell") || DATEN.semester[0];
  const name = DATEN.nutzer.vorname ? `, ${DATEN.nutzer.vorname}` : "";
  const unterzeile = klausurModul
    ? `${icon("kalender", 18)}<span>Klausur ${klausurModul.name} in <strong>${DATEN.naechsteKlausur.tage} Tagen</strong>`
    : `${icon("uebersicht", 18)}<span><strong>${anzahl(aktuell.module.filter((m) => !m.beispiel).length, "Modul", "Module")}</strong> in ${aktuell.name}`;
  const weiterModul = klausurModul || findeModul(DATEN.heuteDran[0]?.modulId) || aktuell.module[0];
  const lernTab = FEATURES.kursTab("karteikarten") ? "karteikarten" : "dokumente"; // vor der Klausur: Karten
  const weiterTab = klausurModul ? lernTab : DATEN.heuteDran[0]?.tab || "dokumente";

  const lernKurse = FEATURES.kursTab("probeklausur") ? aktuell.module.filter(m =>
    MODUL_DETAILS[m.id]?.live && MODUL_DETAILS[m.id]?.features?.reader?.training) : [];
  const heuteChips = DATEN.heuteDran
    .map((a) => {
      const filter = a.filter === "neu" ? "/neu" : "";
      return `<a class="chip" href="#/modul/${a.modulId}/${a.tab}${filter}">${icon(a.icon, 18)}${a.text}</a>`;
    })
    .join("");

  return `
    <div data-update-view="home">${typeof UPDATES !== "undefined" ? UPDATES.view() : ""}</div>
    <section hidden id="eco-lauf" role="status" class="glas hinweis-leiste"></section>
    ${vpnHinweis()}
    ${LIVE.aktiv && LIVE.abgleichFehlgeschlagen() ? `
      <section role="status" class="hinweis-leiste glas hinweis-fehler">
        <p><b>Der letzte ILIAS-Abgleich ist fehlgeschlagen.</b> ${esc(abgleichText(LIVE.sync.letzter))}</p>
        <button class="knopf-hell" data-aktion="live-protokoll">Protokoll ansehen</button>
      </section>` : ""}
    <section class="hero mit-aura">
      <div class="aura" aria-hidden="true"></div>
      <p class="eyebrow">${heuteLang()}</p>
      <h1>${begruessung()}${name}</h1>
      <p class="hero-sub">${unterzeile}</span></p>
    </section>

    ${LIVE.aktiv && !LIVE.sync.demo && !LIVE.sync.configured ? `
      <section class="hinweis-leiste glas">
        <p><b>ILIAS ist noch nicht verbunden.</b> Melde dich einmal mit deiner Uni-ID an, dann holt StudyHub deine Kurse.</p>
        <a class="pille" href="#/einrichtung">Mit Uni-Login verbinden</a>
      </section>` : ""}

    <section class="heute glas ${lernKurse.length ? "heute-gruppen" : ""}" aria-labelledby="heute-titel">
      <h2 id="heute-titel" class="mini-titel">Heute dran</h2>
      <div class="heute-liste">${heuteChips || '<p class="klein">Gerade ist nichts fällig. Neue Dateien und Fälliges erscheinen hier.</p>'}</div>
      ${lernKurse.length ? `<h3 class="mini-titel">Heute lernen</h3><div class="heute-liste">
        ${lernKurse.map(m => `<a class="chip" href="#/modul/${m.id}/probeklausur">${icon("probeklausur", 18)}${m.name} · Einheit wählen</a>`).join("")}
      </div>` : ""}
      ${weiterModul ? `<a class="pille" href="#/modul/${weiterModul.id}/${weiterTab}">Weiterlernen ${icon("pfeil", 18)}</a>` : ""}
    </section>

    <section aria-labelledby="module-titel">
      <div class="abschnitt-kopf">
        <h2 id="module-titel">${aktuell.name} · aktuell</h2>
      </div>
      <div class="kachel-raster">
        ${aktuell.module.map(modulKachel).join("")}
        <button class="kachel-neu" data-aktion="modul-hinzufuegen">
          <span>${icon("plus", 24)}<br>Modul aus ILIAS hinzufügen</span>
        </button>
      </div>
    </section>`;
}

// Startseite: Uni-VPN steht → nur die Marke „verbunden“; sonst der Hinweis (Pause oder Sperrzeitraum)
function vpnHinweis() {
  const s = LIVE.sync;
  if (!LIVE.aktiv || !s || s.demo) return "";
  if (LIVE.vpnSteht) {
    return `<p role="status" class="vpn-marke glas">Uni-VPN verbunden${s.vpn
      ? " · ILIAS-Abgleich noch pausiert, neuer Versuch alle zwei Minuten" : ""}</p>`;
  }
  // Ohne Pause erst nach der VPN-Abfrage zeigen, sonst blitzt der Hinweis bei stehendem VPN kurz auf
  if (!s.vpn && (!s.vpn_zeitraum || (s.vpn_client && LIVE.vpnSteht === null))) return "";
  return `
      <section role="status" class="hinweis-leiste glas">
        <p>${s.vpn
          ? "<b>ILIAS-Abgleich pausiert.</b> Verbinde dich mit dem Uni-VPN oder Campusnetz. Lass StudyHub geöffnet. Alle zwei Minuten prüfen wir den Zugang und starten den Abgleich automatisch neu."
          : "<b>ILIAS vom 23.12.2026 bis 10.01.2027</b> · Außerhalb des Campusnetzes brauchst du das Uni-VPN."}
          Deine lokalen Dateien bleiben verfügbar. <a href="https://www.uni-mannheim.de/it/services-anleitungen/vpn/" target="_blank" rel="noopener noreferrer">Uni-VPN einrichten</a></p>
        ${s.vpn && s.vpn_client ? `<button class="pille" data-aktion="live-vpn-verbinden">Uni-VPN verbinden</button>` : ""}
      </section>`;
}

// Modul-Kachel auf der Startseite; Klick öffnet das Modul (erster Tab: Dokumente)
function modulKachel(m) {
  const neuBadge = m.neu ? `<span class="badge badge-neu">${m.neu} neu</span>` : "";
  return `
    <a class="kachel glas" href="#/modul/${m.id}/dokumente" aria-label="${m.name} öffnen">
      <div class="kachel-kopf">
        ${ring(m.fortschritt, 60, 5)}
        <span class="kachel-pfeil">${icon("pfeil", 16)}</span>
      </div>
      <h3>${m.name}</h3>
      <p class="kachel-info">${m.info}</p>
      <div class="kachel-fuss">
        <span class="klein">${m.zeile}</span>
        ${neuBadge}
      </div>
    </a>`;
}

// ---------- 5b) Modulseite ----------

function seiteModul(modulId, tabId) {
  const m = findeModul(modulId);
  if (!m) return seiteNichtGefunden();

  const d = MODUL_DETAILS[modulId];
  if (d?.live && tabId === "lernplan") tabId = "dokumente";
  const alleTabs = tabGruppen(modulId).flatMap((g) => g.tabs);
  const tab = alleTabs.find((t) => t.id === tabId) || alleTabs[0];

  let inhalt;
  if (!d) inhalt = hinweisKeineDaten(m);
  else if (d.live && tab.id === "zusammenfassung") inhalt = LIVE.tabZusammenfassung(m, d);
  else if (TAB_INHALT[tab.id]) inhalt = TAB_INHALT[tab.id](m, d);
  else inhalt = (tab.zeichnen || FEATURES.kursTab(tab.id).zeichnen)(m, d, tab); // Tab eines Bausteins

  // Echte Kurse: Termin von Hand (m.klausur), anklickbar zum Ändern; Beispielmodul: Mock-Termin
  const klausur = d?.live ? LIVE.klausurBadge(m)
    : DATEN.naechsteKlausur?.modulId === m.id
      ? `<span class="badge">${icon("kalender", 14)} Klausur in ${DATEN.naechsteKlausur.tage} Tagen</span>` : "";
  const neu = m.neu ? `<span class="badge badge-neu">${anzahl(m.neu, "neue Datei", "neue Dateien")}</span>` : "";
  const herkunft = !d?.live && m.beispiel && LIVE.aktiv ? `<span class="badge">Beispieldaten</span>` : "";

  // Echte Kurse: Fortschritt oben rechts neben dem Kursnamen statt als große Karte im Tab „Dokumente“
  const stand = d?.live && d.lernplan ? lernstand(m.id) : null;
  const fortschritt = stand?.gesamt ? `
      <div class="modul-fortschritt" title="${stand.erledigt} von ${stand.gesamt} Dateien erledigt · ${stand.nochmal} nochmal üben">
        ${ring(stand.prozent, 56, 5)}
        <span class="klein">${stand.erledigt} von ${stand.gesamt}<br>erledigt</span>
      </div>` : "";
  const chips = d ? FEATURES.kopfChips(m, d) : "";

  return `
    <header class="modul-kopf">
      <div>
        <p class="eyebrow">${m.semester.name} · ${m.semester.status}</p>
        <h1>${m.name}</h1>
        <div class="modul-kopf-infos">${herkunft}${klausur}${neu}${fortschritt ? "" : `<span class="badge">${m.zeile}</span>`}${chips}</div>
      </div>
      <div class="modul-kopf-rechts">${d ? weiterlernen(m, d) : ""}${fortschritt}</div>
    </header>

    ${tabbar(m.id, tab.id)}

    <div role="tabpanel" aria-label="${tab.name}">${inhalt}</div>`;
}

// Knopf „Weiterlernen“ im Kopfband: öffnet die nächste sinnvolle Datei. Vorlesungen und Übungen aus ILIAS kommen vor
// Lösungen, Altklausuren, eigenen Dateien und Organisatorischem; „Überspringen“ merkt sich die Datei und schlägt die nächste vor.
function weiterlernenWahl(d) {
  const nachPfad = new Map(alleDateien(d).map((f) => [f.pfad, f]));
  const wert = (e) => {
    const f = nachPfad.get(e.pfad);
    if (!f) return 2;
    if (!["Vorlesung", "Übung"].includes(f.rubrik)) return 3;
    return f.loesung || f.eigen ? 1 : 0;
  };
  const offen = naechsteAufgaben(d.lernplan, Infinity).filter((e) => !zustand.uebersprungen.has(e.pfad));
  return offen.reduce((beste, e) => (!beste || wert(e) < wert(beste) ? e : beste), null);
}

function weiterlernen(m, d) {
  const e = d.lernplan ? weiterlernenWahl(d) : null;
  if (!e) return "";
  const ziel = d.live
    ? `<button class="pille weiter-knopf" data-aktion="live-dokument" data-id="${e.id}"`
    : `<a class="pille weiter-knopf" href="#/modul/${m.id}/lernplan"`;
  const ueberspringen = d.live ? `
    <button class="icon-knopf klein-knopf weiter-weg" data-aktion="weiter-ueberspringen" data-id="${e.id}"
      aria-label="${e.titel} überspringen" title="Überspringen: nächste Datei vorschlagen (der Haken im Tab Dokumente setzt eine Datei auf erledigt)">${icon("weiter", 16)}</button>` : "";
  return `<div class="weiter-gruppe">${ziel} title="Nächster Eintrag: ${e.nr} ${e.titel}">
    <span class="weiter-text"><span class="weiter-titel">Weiterlernen</span><span class="weiter-ziel">${e.titel}</span></span>
    ${icon("pfeil", 18)}${d.live ? "</button>" : "</a>"}${ueberspringen}</div>`;
}

// Tabbar mit den Gruppen Start │ Grundlage ┃ Lernen
function tabbar(modulId, aktiverTab) {
  const gruppen = tabGruppen(modulId).map((gruppe, i) => {
    const tabs = gruppe.tabs
      .map((t) => {
        const aktiv = t.id === aktiverTab;
        const inhalt = t.nurIcon ? icon(t.icon, 18) : t.name;
        return `<a class="tab ${t.nurIcon ? "tab-plus" : ""}" role="tab" href="#/modul/${modulId}/${t.id}"
          aria-selected="${aktiv}" ${t.nurIcon ? `aria-label="${t.name}"` : ""}>${inhalt}</a>`;
      })
      .join("");

    // Trenner VOR der Gruppe: dünn nach "Start", kräftig vor "Lernen"
    const trenner = i === 0 ? "" : `<span class="tab-trenner ${gruppe.label === "Lernen" ? "stark" : ""}" aria-hidden="true"></span>`;

    return `${trenner}
      <div class="tab-gruppe">
        <div class="tab-gruppe-tabs">${tabs}</div>
        <span class="tab-gruppe-label" aria-hidden="true">${gruppe.label}</span>
      </div>`;
  }).join("");

  return `<nav class="tabbar glas" role="tablist" aria-label="Bereiche des Moduls">${gruppen}</nav>`;
}

// ---------- 6a) Hilfen für Dokumente und Kopfband ----------

function alleDateien(d) {
  return d.dokumente.flatMap((g) => g.dateien.map((f) => ({ ...f, gruppe: g.gruppe, eigen: Boolean(g.eigen) })));
}

// ---------- 6b) Tab „Dokumente“ ----------

function tabDokumente(m, d) {
  if (d.live) return tabDokumenteLernplan(m, d);
  const dateien = alleDateien(d);
  const neu = dateien.filter((f) => f.neu).length;

  const gruppen = d.dokumente
    .map((g) => {
      const zeilen = g.dateien
        .map((f) => `
          <li>
            <button class="zeile dok-zeile" ${d.live ? `data-aktion="live-dokument" data-id="${f.id}"` : `data-aktion="dokument-oeffnen" data-name="${f.name}"`}>
              <span class="datei-icon">${icon("dokument", 18)}</span>
              <span class="zeile-text">
                <span class="zeile-titel">${f.name}</span>
                <span class="klein">${f.art || "PDF"} · ${f.seiten ? `${f.seiten} Seiten` : f.groesse} · ${datumKurz(f.datum)}</span>
              </span>
              ${f.loesung ? '<span class="badge" title="Lösung zur Aufgabe oder Klausur">Lösung</span>' : ""}
        ${f.eigen ? '<span class="badge" title="Selbst hinzugefügt, nicht aus ILIAS">eigen</span>' : ""}
        ${f.zusammengefasst ? `<span class="dok-status">${icon("haken", 14)} In Zusammenfassung</span>` : ""}
              ${f.neu ? '<span class="badge badge-neu">neu</span>' : ""}
            </button>
          </li>`)
        .join("");

      return `
        <section class="dok-gruppe" aria-labelledby="grp-${g.gruppe}">
          <div class="abschnitt-kopf">
            <h2 id="grp-${g.gruppe}">${g.gruppe}</h2>
            <span class="klein">${anzahl(g.dateien.length, "Datei", "Dateien")}</span>
          </div>
          <ul class="glas liste-karte">${zeilen}</ul>
        </section>`;
    })
    .join("");

  return `
    <div class="tab-inhalt">
      <div class="info-leiste mit-aura">
        <div class="aura aura-klein" aria-hidden="true"></div>
        <p><b>${anzahl(dateien.length, "Datei", "Dateien")}</b> aus ILIAS · ${neu} neu${d.live ? " · Klick öffnet die Datei" : ""}</p>
        <p class="klein">Automatisch sortiert nach Vorlesung, Tutorium und Übung</p>
        ${d.live ? `<div class="hochladen-zeile">
          <button class="knopf-hell" data-aktion="live-hochladen" data-modul="${m.id}">${icon("plus", 18)} Eigene Dateien hinzufügen</button>
          <span class="klein">oder Dateien ins Fenster ziehen · landen unter „Eigene Dateien“</span>
        </div>` : ""}
      </div>
      ${gruppen}
    </div>`;
}

// Echte Kurse: Dokumente und Lernplan in einem. Jede Datei ist ein Lernplan-Eintrag (gleiche Kurz-ID,
// siehe aufbereiten() in live.js): Haken setzen = erledigt, Status-Chip für „in Arbeit“ und „nochmal üben“.
function kategorieWahl(f) {
  const teile = (f.pfad || "").split("/");
  if (teile[1] !== "Eigene Dateien" || ![3, 4].includes(teile.length)) return "";
  const aktuell = teile.length === 4 ? teile[2] : "";
  const optionen = (DATEN.kategorien || []).map((k) => `<option ${k === aktuell ? "selected" : ""}>${k}</option>`).join("");
  return `<select class="kategorie-wahl" data-pfad="${esc(f.pfad)}" aria-label="Kategorie von ${f.name} ändern"
    title="Falsch einsortiert? Kategorie ändern verschiebt die Datei">${aktuell ? "" : "<option value=\"\" selected disabled>Einsortieren …</option>"}${optionen}</select>`;
}

// Arten der Gliederung (Bezeichner wie server/ordnung.py ARTEN); die Reihenfolge ist die der Kacheln
const ART_REIHENFOLGE = ["Vorlesung", "Übung", "Altklausur", "Organisatorisches", "Formelsammlung", "Lernstrategie", "ecoreps",
  "Import", "Zusammenfassung", "Nicht einsortiert", "Sonstiges"];
const ART_NAME = { Vorlesung: "Vorlesungen", Übung: "Übungen", Altklausur: "Altklausuren", Organisatorisches: "Organisatorisches",
  Formelsammlung: "Formelsammlungen", Lernstrategie: "Lernstrategien", ecoreps: "ecoreps", Import: "Importierte Ordner",
  Zusammenfassung: "Eigene Zusammenfassungen", "Nicht einsortiert": "Nicht einsortiert", Sonstiges: "Sonstiges" };
const ART_SLUG = { Vorlesung: "vorlesung", Übung: "uebung", Altklausur: "altklausur", Organisatorisches: "organisatorisches",
  Formelsammlung: "formelsammlung", Lernstrategie: "lernstrategie", ecoreps: "ecoreps", Import: "import",
  Zusammenfassung: "zusammenfassung", "Nicht einsortiert": "nicht-einsortiert", Sonstiges: "sonstiges" };
const ART_ICON = { Vorlesung: "dokument", Übung: "lernplan", Altklausur: "probeklausur", Organisatorisches: "kalender",
  Formelsammlung: "formel", Lernstrategie: "einfach", ecoreps: "karten", Import: "ordner", Zusammenfassung: "zusammenfassung",
  "Nicht einsortiert": "plus", Sonstiges: "dokument" };

// Nur lange Wörter dürfen getrennt werden: Die Seite ist deutsch, englische Kursnamen würden sonst zu „Accoun-ting“
const silben = (name) => name.replace(/\p{L}{14,}/gu, '<span class="silben">$&</span>');

// Leiste unten, solange „Auswählen“ an ist: Auswahl vergrößern, Art wählen, gemeinsam zuordnen
function auswahlLeiste() {
  const n = zustand.auswahl.size;
  const ziel = zustand.auswahlZiel;
  const arten = (DATEN.rubriken || ART_REIHENFOLGE)
    .map((a) => `<option value="${a}" ${ziel === a ? "selected" : ""}>${ART_NAME[a] || a}</option>`).join("");
  return `
    <div class="auswahl-leiste glas" role="region" aria-label="Auswahl">
      <span class="auswahl-zahl"><b>${n}</b> ausgewählt</span>
      ${zustand.sichtbarePfade.every((p) => zustand.auswahl.has(p)) ? "" : `<button class="knopf-hell knopf-kompakt" data-aktion="auswahl-alle" title="Alle Dateien in dieser Ansicht">Alle ${zustand.sichtbarePfade.length} wählen</button>`}
      ${n ? '<button class="knopf-hell knopf-kompakt" data-aktion="auswahl-leeren" title="Auswahl aufheben">Aufheben</button>' : ""}
      <label class="auswahl-ziel">
        <select id="auswahl-ziel" data-fokus="auswahl-ziel" aria-label="Art für die ausgewählten Dateien">
          <option value="" disabled ${ziel ? "" : "selected"}>Art wählen …</option>${arten}
          <option value="auto" ${ziel === "auto" ? "selected" : ""}>↺ Automatisch (Wahl zurücknehmen)</option>
        </select>
      </label>
      <button class="pille" data-aktion="auswahl-verschieben" ${n && ziel ? "" : "disabled"}>Zuordnen</button>
      <button class="icon-knopf klein-knopf" data-aktion="auswahl-umschalten" aria-label="Auswählen beenden" title="Fertig">${icon("schliessen", 16)}</button>
    </div>`;
}

// Kachel einer Art im Tab „Dokumente“: Anzahl, Stand und Neues; Klick zeigt die Liste
function artKachel(m, d, art) {
  const gruppen = d.dokumente.map((g) => ({ eigen: g.eigen, dateien: g.dateien.filter((f) => f.rubrik === art) }));
  const dateien = gruppen.flatMap((g) => g.dateien);
  const z = zaehleStatus(dateien.map((f) => findeEintrag(m.id, f.id)).filter(Boolean));
  const eigen = gruppen.filter((g) => g.eigen).reduce((n, g) => n + g.dateien.length, 0);
  const neu = dateien.filter((f) => f.neu).length;
  const loesungen = dateien.filter((f) => f.loesung).length;
  const info = [anzahl(dateien.length, "Datei", "Dateien"), loesungen ? `davon ${anzahl(loesungen, "Lösung", "Lösungen")}` : "", eigen ? `${eigen} eigen` : ""]
    .filter(Boolean).join(" · ");
  return `
    <a class="kachel glas art-kachel" href="#/modul/${m.id}/dokumente/${ART_SLUG[art]}" aria-label="${ART_NAME[art]} öffnen">
      <div class="kachel-kopf"><span class="art-icon" aria-hidden="true">${icon(ART_ICON[art], 26)}</span>
        <span class="kachel-pfeil">${icon("pfeil", 16)}</span></div>
      <h3>${ART_NAME[art]}</h3>
      <p class="kachel-info">${info}</p>
      <div class="kachel-fuss">
        <span class="klein">${z.gesamt ? `${z.erledigt} von ${z.gesamt} erledigt` : ""}</span>
        ${neu ? `<span class="badge badge-neu">${neu} neu</span>` : ""}
      </div>
    </a>`;
}

function dokumentZeile(m, f, d) {
  const e = findeEintrag(m.id, f.id); // eigene Zusammenfassungen haben keinen Eintrag
  const erledigt = e?.status === "erledigt";
  const notizOffen = e && zustand.offeneNotizen.has(e.id);
  const gewaehlt = zustand.auswahl.has(f.pfad);
  const auswahlFeld = `<button class="auswahl-box" data-aktion="auswahl-datei" data-pfad="${esc(f.pfad)}" data-fokus="auswahl-${esc(f.pfad)}" role="checkbox"
        aria-checked="${gewaehlt}" aria-label="${f.name} auswählen" title="Auswählen (Shift-Klick wählt einen Bereich)">${gewaehlt ? icon("haken", 14) : ""}</button>`;
  const haken = zustand.auswahlModus ? auswahlFeld : e
    ? `<button class="abhaken" data-aktion="abhaken" data-modul="${m.id}" data-id="${e.id}" data-fokus="abhaken-${e.id}"
        role="checkbox" aria-checked="${erledigt}" aria-label="${e.titel}: ${erledigt ? "erledigt" : "als erledigt abhaken"}"
        title="${erledigt ? "Erledigt · antippen für offen" : "Als erledigt abhaken"}">${erledigt ? icon("haken", 16) : ""}</button>`
    : `<span class="abhaken-platz" aria-hidden="true"></span>`;
  return `
    <li class="lp-eintrag dok-eintrag ${erledigt ? "ist-erledigt" : ""} ${gewaehlt ? "ist-gewaehlt" : ""}">
      <div class="zeile">
        ${haken}
        <button class="dok-zeile dok-oeffnen" ${zustand.auswahlModus ? `data-aktion="auswahl-datei" data-pfad="${esc(f.pfad)}"` : `data-aktion="live-dokument" data-id="${f.id}"`} title="${zustand.auswahlModus ? "Auswählen" : `${f.name} öffnen`}">
          <span class="datei-icon">${icon("dokument", 18)}</span>
          <span class="zeile-text">
            <span class="zeile-titel">${f.name}</span>
            <span class="klein">${f.anker ? `<span class="anker" title="Fester Anker für Claude, z. B. [${f.anker} · S1]">${f.anker}</span> · ` : ""}${f.art || "PDF"} · ${f.groesse} · ${datumKurz(f.datum)}</span>
          </span>
        </button>
        ${f.loesung ? '<span class="badge" title="Lösung zur Aufgabe oder Klausur">Lösung</span>' : ""}
        ${f.eigen ? '<span class="badge" title="Selbst hinzugefügt, nicht aus ILIAS">eigen</span>' : ""}
        ${f.zusammengefasst ? `<span class="dok-status">${icon("haken", 14)} In Zusammenfassung</span>` : ""}
        ${typeof readerChip === "function" ? readerChip(m, f) : ""}
        ${f.neu ? '<span class="badge badge-neu">neu</span>' : ""}
        ${kategorieWahl(f)}
        <button class="icon-knopf klein-knopf dok-ausblenden" data-aktion="live-ausblenden" data-id="${f.id}" data-name="${f.name}"
          aria-label="${f.name} in der App ausblenden" title="In der App ausblenden (bleibt auf dem Mac)">${icon("ausblenden", 16)}</button>
        ${e ? `
          <button class="icon-knopf klein-knopf ${e.notiz ? "hat-notiz" : ""}" data-aktion="notiz-umschalten" data-id="${e.id}"
            data-fokus="notiz-${e.id}" aria-label="Notiz zu ${e.titel}" aria-expanded="${notizOffen}">${icon("notiz", 16)}</button>
          ${statusKnopf(m.id, e)}` : ""}
      </div>
      ${d ? FEATURES.dateiHinweise(m, d, f) : ""}
      ${notizOffen ? `
        <label class="notiz">
          <span class="sr-only">Notiz zu ${e.titel}</span>
          <textarea data-notiz="${e.id}" data-modul="${m.id}" rows="2" placeholder="Notiz, z. B. was du nochmal ansehen willst …">${e.notiz}</textarea>
        </label>` : ""}
    </li>`;
}

function tabDokumenteLernplan(m, d) {
  const route = aktuelleRoute();
  zustand.sichtbarePfade = [];
  zustand.gruppenPfade = {};
  const nurNeu = route.filter === "neu";
  const aktiverFilter = nurNeu ? "neu" : zustand.lernplanFilter;
  const dateien = alleDateien(d);
  const neu = dateien.filter((f) => f.neu).length;
  const eigene = dateien.filter((f) => f.eigen).length;
  const stand = lernstand(m.id);
  const filter = [
    { id: "alles", name: "Alles" },
    { id: "neu", name: "Neu" },
    { id: "offen", name: "Offen" },
    { id: "nochmal", name: "Nochmal üben" },
  ]
    .map((f) => `<button class="segment-knopf" data-aktion="dokumente-filter" data-wert="${f.id}" data-fokus="filter-${f.id}"
      aria-pressed="${aktiverFilter === f.id}">${f.name}</button>`)
    .join("");

  const gruppeZeigen = (g, _nr, alle) => {
      const eintraege = g.dateien.map((f) => findeEintrag(m.id, f.id)).filter(Boolean);
      const sichtbar = (nurNeu || aktiverFilter === "alles") ? g.dateien
        : g.dateien.filter((f) => { const e = findeEintrag(m.id, f.id); return e && passtZumFilter(e); });
      if (!sichtbar.length) return "";
      zustand.sichtbarePfade.push(...sichtbar.map((f) => f.pfad));
      zustand.gruppenPfade[`${m.id}|${g.gruppe}`] = sichtbar.map((f) => f.pfad);
      const z = zaehleStatus(eintraege);
      const zahl = z.gesamt
        ? `<span class="mini-balken" aria-hidden="true"><span style="width:${(z.erledigt / z.gesamt) * 100}%"></span></span>
           <span class="klein">${z.erledigt} / ${z.gesamt} erledigt</span>`
        : `<span class="klein">${g.dateien.length} ${g.dateien.length === 1 ? "Datei" : "Dateien"}</span>`;
      const schluessel = `${m.id}|${g.gruppe}`;
      const titel = g.eigen && g.gruppe.startsWith("Eigene Dateien") ? g.gruppe.replace(/^Eigene Dateien\/?/, "") || "Nicht einsortiert" : g.gruppe;
      const klappSchluessel = nurNeu ? `neu|${schluessel}` : schluessel;
      // Eine einzige Gruppe, die wie ihre Art heißt: Der Titel steht schon darüber, hier nur die Liste
      const ohneKopf = alle.length === 1 && alle[0].dateien.every((f) => titel === f.rubrik || titel === ART_NAME[f.rubrik]);
      const offen = ohneKopf || !zustand.zugeklappt.has(klappSchluessel);
      const gruppeWaehlen = zustand.auswahlModus && !(ohneKopf && gewaehlt)
        ? `<button class="knopf-hell knopf-kompakt" data-aktion="auswahl-gruppe" data-gruppe="${esc(`${m.id}|${g.gruppe}`)}">Alle ${sichtbar.length} in dieser Gruppe wählen</button>` : "";
      const aktionen = gruppeWaehlen + (offen && g.eigen && g.gruppe === "Eigene Dateien" ? FEATURES.dokumentKnoepfe(m, d, g) : ""); // lose Dateien
      const listeId = `gruppe-${m.id}-${g.gruppe.replace(/[^\p{L}\p{N}]+/gu, "-")}`;
      return `
        <section class="dok-gruppe" aria-label="${g.gruppe}">
          ${ohneKopf ? "" : `<button class="abschnitt-kopf dok-gruppe-kopf klapp-kopf" data-aktion="klappen" data-schluessel="${esc(klappSchluessel)}"
            data-fokus="klapp-${listeId}" aria-expanded="${offen}" aria-controls="${listeId}">
            <h2>${icon("chevron", 16)} ${titel}</h2>
            <span class="dok-gruppe-stand">${zahl}</span>
          </button>`}
          ${aktionen ? `<div class="dok-gruppe-aktionen">${aktionen}</div>` : ""}
          <ul class="glas liste-karte liste-zeilen" id="${listeId}" ${offen ? "" : "hidden"}>${offen ? sichtbar.map((f) => dokumentZeile(m, { ...f, eigen: g.eigen }, d)).join("") : ""}</ul>
        </section>`;
  };

  const dokumentGruppen = nurNeu
    ? d.dokumente.map((g) => ({ ...g, dateien: g.dateien.filter((f) => f.neu) }))
    : d.dokumente;
  // Gliederung nach Art (server/ordnung.py, gleiche Regeln für alle Kurse): Kacheln, die Liste kommt erst nach dem Klick.
  // Mit Filter oder „Neu“ gibt es keine Kacheln, sondern die Treffer aller Arten untereinander.
  const gruppenDerArt = (art) => dokumentGruppen
    .map((g) => ({ ...g, dateien: g.dateien.filter((f) => f.rubrik === art) }))
    .filter((g) => g.dateien.length);
  const arten = ART_REIHENFOLGE.filter((art) => d.dokumente.some((g) => g.dateien.some((f) => f.rubrik === art)));
  const gewaehlt = ART_REIHENFOLGE.find((art) => ART_SLUG[art] === route.art && arten.includes(art)); // leer geworden: zurück zu den Kacheln
  const kacheln = !nurNeu && aktiverFilter === "alles" && !gewaehlt;

  let gruppen;
  if (kacheln) {
    gruppen = `<div class="kachel-raster art-raster">${arten.map((art) => artKachel(m, d, art)).join("")}</div>`;
  } else if (gewaehlt) {
    const liste = gruppenDerArt(gewaehlt).flatMap((g) => g.dateien);
    const z = zaehleStatus(liste.map((f) => findeEintrag(m.id, f.id)).filter(Boolean));
    gruppen = `
      <nav class="dok-krumen" aria-label="Pfad">
        <a href="#/modul/${m.id}/dokumente" class="knopf-hell knopf-kompakt dok-zurueck">${icon("pfeil", 16)} Alle Unterlagen</a>
        <h2>${ART_NAME[gewaehlt]}</h2>
        <span class="klein">${anzahl(liste.length, "Datei", "Dateien")}${z.gesamt ? ` · ${z.erledigt} von ${z.gesamt} erledigt` : ""}</span>
      </nav>
      ${gruppenDerArt(gewaehlt).map(gruppeZeigen).join("")}`;
  } else {
    gruppen = arten.map((art) => {
      const html = gruppenDerArt(art).map(gruppeZeigen).join("");
      return html ? `<section class="dok-art"><h2 class="dok-art-titel">${ART_NAME[art]}</h2>${html}</section>` : "";
    }).join("");
  }

  const versteckt = d.ausgeblendet || [];
  const verstecktOffen = zustand.ausgeblendetOffen.has(m.id);
  const ausgeblendet = versteckt.length ? `
    <section class="dok-gruppe dok-ausgeblendet">
      <button class="bereich-kopf" data-aktion="ausgeblendet-umschalten" data-modul="${m.id}" data-fokus="ausgeblendet-${m.id}"
        aria-expanded="${verstecktOffen}" aria-controls="ausgeblendet-${m.id}">
        ${icon("ausblenden", 16)} <span class="bereich-titel">Ausgeblendet</span>
        <span class="klein bereich-zahl">${versteckt.length} ${versteckt.length === 1 ? "Datei" : "Dateien"} · nur in der App, auf dem Mac noch da</span>
        ${icon("chevron", 16)}
      </button>
      <ul class="glas liste-karte liste-zeilen" id="ausgeblendet-${m.id}" ${verstecktOffen ? "" : "hidden"}>
        ${versteckt.map((f) => `
          <li class="zeile">
            <span class="datei-icon">${icon("dokument", 18)}</span>
            <span class="zeile-text"><span class="zeile-titel">${f.name}</span><span class="klein">${f.ordner}</span></span>
            <button class="knopf-hell" data-aktion="live-einblenden" data-id="${f.id}" data-name="${f.name}">${icon("einblenden", 16)} Einblenden</button>
          </li>`).join("")}
      </ul>
    </section>` : "";

  const leer = gruppen ? "" : `<div class="platzhalter glas"><h2>Nichts gefunden</h2><p>${dateien.length
    ? "Für diesen Filter gibt es gerade keine Dateien." : "Noch keine Dateien. Sie erscheinen nach dem nächsten Abgleich mit ILIAS."}</p></div>`;

  // Eine Werkzeugzeile: Zählung, Filter und kleine Symbolknöpfe nebeneinander, damit die Dateien oben beginnen
  const projektLaeuft = zustand.projektpaketLaeuft;
  return `
    <div class="tab-inhalt">
      <div class="dok-leiste">
        <p class="klein dok-stand">${[`${anzahl(dateien.length - eigene, "Datei", "Dateien")} aus ILIAS`, eigene ? `${eigene} eigene` : "",
    neu ? `${neu} neu` : "", stand.nochmal ? `${stand.nochmal} nochmal üben` : ""].filter(Boolean).join(" · ")}</p>
        <div class="segment" role="group" aria-label="Dateien filtern"
          title="Haken setzen: erledigt · Chip antippen: offen → in Arbeit → erledigt → nochmal üben · Name öffnet die Datei">${filter}</div>
        <div class="dok-aktionen">
          ${kacheln ? "" : `<button class="knopf-hell knopf-kompakt" data-aktion="auswahl-umschalten" aria-pressed="${zustand.auswahlModus}"
            title="Mehrere Dateien markieren und gemeinsam einer Art zuordnen">${icon("haken", 16)} ${zustand.auswahlModus ? "Fertig" : "Auswählen"}</button>`}
          <button class="icon-knopf klein-knopf" data-aktion="live-hochladen" data-modul="${m.id}" aria-label="Eigene Dateien hinzufügen"
            title="Eigene Dateien hinzufügen (oder ins Fenster ziehen) · landen unter „Eigene Dateien“">${icon("plus", 18)}</button>
          <button class="icon-knopf klein-knopf" data-aktion="live-projektpaket" data-modul="${m.id}" ${projektLaeuft ? "disabled" : ""}
            aria-label="Projektpaket für Claude erstellen"
            title="${projektLaeuft ? "Projektpaket wird erstellt …" : "Projektpaket für Claude: alle Unterlagen vollständig als Markdown mit Ankern wie [VL03 · F12]; den Kursordner in ein Claude-Projekt laden"}">${icon("funken", 18)}</button>
          <button class="icon-knopf klein-knopf" data-aktion="live-projektpaket-zeigen" data-modul="${m.id}"
            aria-label="Projektpaket im Finder zeigen" title="Projektpaket im Finder zeigen">${icon("ordner", 18)}</button>
        </div>
      </div>
      ${kacheln ? LERNPLAN.karte(m, d) : ""}
      ${gruppen}${leer}${nurNeu ? "" : ausgeblendet}
      ${zustand.auswahlModus && !kacheln ? auswahlLeiste() : ""}
    </div>`;
}

// ---------- 6c) Tab „Lernplan“ ----------

function passtZumFilter(e) {
  if (zustand.lernplanFilter === "nochmal") return e.status === "nochmal";
  if (zustand.lernplanFilter === "offen") return e.status !== "erledigt";
  return true;
}

function lernplanZeile(modulId, e) {
  const notizOffen = zustand.offeneNotizen.has(e.id);
  return `
    <li class="lp-eintrag">
      <div class="zeile">
        <span class="nr">${e.nr}</span>
        <span class="zeile-text"><span class="zeile-titel">${e.titel}</span></span>
        <button class="icon-knopf klein-knopf ${e.notiz ? "hat-notiz" : ""}" data-aktion="notiz-umschalten" data-id="${e.id}"
          data-fokus="notiz-${e.id}" aria-label="Notiz zu ${e.nr} ${e.titel}" aria-expanded="${notizOffen}">${icon("notiz", 16)}</button>
        ${statusKnopf(modulId, e)}
      </div>
      ${notizOffen ? `
        <label class="notiz">
          <span class="sr-only">Notiz zu ${e.titel}</span>
          <textarea data-notiz="${e.id}" data-modul="${modulId}" rows="2" placeholder="Notiz, z. B. was du nochmal ansehen willst …">${e.notiz}</textarea>
        </label>` : ""}
    </li>`;
}

function tabLernplan(m, d) {
  const lp = d.lernplan;
  const stand = lernstand(m.id);

  const filter = [
    { id: "alles", name: "Alles" },
    { id: "nochmal", name: "Nochmal üben" },
    { id: "offen", name: "Offen" },
  ]
    .map((f) => `<button class="segment-knopf" data-aktion="lernplan-filter" data-wert="${f.id}" data-fokus="filter-${f.id}"
      aria-pressed="${zustand.lernplanFilter === f.id}">${f.name}</button>`)
    .join("");

  // Vorlesung: Kapitel mit Einträgen
  const kapitel = lp.kapitel
    .map((k) => {
      const eintraege = k.eintraege.filter(passtZumFilter);
      if (!eintraege.length) return "";
      const z = zaehleStatus(k.eintraege);
      return `
        <section class="lp-kapitel">
          <div class="lp-kapitel-kopf">
            <h3>${k.nr} ${k.titel}</h3>
            <span class="klein">${z.erledigt} / ${z.gesamt}</span>
          </div>
          <ul class="liste-zeilen">${eintraege.map((e) => lernplanZeile(m.id, e)).join("")}</ul>
        </section>`;
    })
    .join("");

  // Tutorien & Übungen: aufklappbar mit Mini-Fortschrittsbalken
  const bereiche = lp.bereiche
    .map((b) => {
      const aufgaben = b.aufgaben.filter(passtZumFilter);
      if (!aufgaben.length) return "";
      const z = zaehleStatus(b.aufgaben);
      const offen = zustand.offeneBereiche.has(b.id);
      return `
        <div class="bereich glas">
          <button class="bereich-kopf" data-aktion="bereich-umschalten" data-id="${b.id}" data-fokus="bereich-${b.id}"
            aria-expanded="${offen}" aria-controls="ber-${b.id}">
            <span class="bereich-titel">${b.titel}</span>
            <span class="mini-balken" aria-hidden="true"><span style="width:${(z.erledigt / z.gesamt) * 100}%"></span></span>
            <span class="klein bereich-zahl">${z.erledigt}/${z.gesamt}</span>
            ${icon("chevron", 16)}
          </button>
          <ul class="liste-zeilen bereich-liste" id="ber-${b.id}" ${offen ? "" : "hidden"}>
            ${aufgaben.map((e) => lernplanZeile(m.id, e)).join("")}
          </ul>
        </div>`;
    })
    .join("");

  const leer = !kapitel && !bereiche
    ? `<div class="platzhalter glas"><h2>Nichts gefunden</h2><p>Für diesen Filter gibt es gerade keine Einträge.</p></div>` : "";

  return `
    <div class="tab-inhalt">
      <section class="lp-kopf glas mit-aura">
        <div class="aura" aria-hidden="true"></div>
        ${ring(stand.prozent, 96, 8)}
        <div class="lp-kopf-text">
          <h2>Gesamtfortschritt</h2>
          <p class="lp-kopf-zahl"><b>${stand.prozent} %</b> · ${stand.erledigt} von ${stand.gesamt} Einträgen</p>
          <div class="lp-kopf-chips">
            <span class="status status-erledigt">${stand.erledigt} erledigt</span>
            <span class="status status-offen">${stand.offen} offen</span>
            <span class="status status-nochmal">${stand.nochmal} nochmal üben</span>
          </div>
        </div>
      </section>

      <div class="lp-werkzeuge">
        <div class="segment" role="group" aria-label="Lernplan filtern">${filter}</div>
        <p class="klein">Status antippen: offen → in Arbeit → erledigt → nochmal üben</p>
      </div>

      ${kapitel ? `<section><h2 class="abschnitt-titel">${d.live ? "Unterlagen" : "Vorlesung"}</h2>${kapitel}</section>` : ""}
      ${bereiche ? `<section><h2 class="abschnitt-titel">Tutorien & Übungen</h2><div class="bereich-liste-aussen">${bereiche}</div></section>` : ""}
      ${leer}
    </div>`;
}

// ---------- 6d) Tab „Zusammenfassung“ ----------

function tabZusammenfassung(m, d) {
  const nr = zustand.thema[m.id] || d.themen[0].nr;
  const t = d.themen.find((x) => x.nr === nr);
  const schluessel = `${m.id}-${t.nr}`;
  const einfach = zustand.einfach.has(schluessel);

  const liste = d.themen
    .map((x) => `
      <li>
        <button class="thema-knopf" data-aktion="thema-waehlen" data-modul="${m.id}" data-nr="${x.nr}" data-fokus="thema-${x.nr}"
          aria-current="${x.nr === t.nr}">
          <span class="nr">${x.nr}</span>
          <span class="zeile-text"><span class="zeile-titel">${x.titel}</span></span>
          <span class="ampel-punkt ampel-${x.stand}" aria-label="${AMPEL[x.stand]}"></span>
        </button>
      </li>`)
    .join("");

  // Kernidee: normal oder „einfacher erklärt“ (mit kurzem Lade-Schimmer)
  let kernidee;
  if (zustand.zfLaedt === "einfach") {
    kernidee = `<div class="schimmer" aria-label="Wird einfacher erklärt"><span></span><span></span><span></span></div>`;
  } else if (einfach) {
    kernidee = `<p class="zf-text"><span class="badge badge-neu">${icon("einfach", 12)} einfacher erklärt</span><br>${t.einfacher}</p>`;
  } else {
    kernidee = `<p class="zf-text">${t.kernidee}</p>`;
  }

  const formeln = t.formeln
    .map((f) => `
      <div class="formel glas-stark">
        <span class="mini">${f.name}</span>
        <div class="formel-ausdruck">${formelAusdruck(f)}</div>
      </div>`)
    .join("");

  return `
    <div class="zf-layout">
      <nav class="zf-themen glas" aria-label="Themen">
        <h2 class="mini-titel">Themen</h2>
        <ul>${liste}</ul>
        <div class="ampel-legende zf-legende">
          <span><i class="ampel-punkt ampel-sitzt"></i>sitzt</span>
          <span><i class="ampel-punkt ampel-unsicher"></i>unsicher</span>
          <span><i class="ampel-punkt ampel-offen"></i>offen</span>
        </div>
      </nav>

      <article class="zf-detail mit-aura">
        <div class="aura" aria-hidden="true"></div>
        <header class="zf-kopf">
          <p class="eyebrow">Thema ${t.nr} · aus ${t.quelle.split(",")[0]}</p>
          <div class="zf-titelzeile">
            <h2>${t.titel}</h2>
            <span class="ampel ampel-${t.stand}">${AMPEL[t.stand]}</span>
          </div>
        </header>

        <div class="zf-aktionen">
          ${FEATURES.themaKnoepfe("aktionen", m, d, t)}
          <button class="knopf-hell" data-aktion="einfacher-erklaeren" data-schluessel="${schluessel}" data-fokus="einfacher"
            aria-pressed="${einfach}">${icon("einfach", 18)} ${einfach ? "Original anzeigen" : "Einfacher erklären"}</button>
          <button class="knopf-hell" data-aktion="vorlesen-thema" data-modul="${m.id}" data-nr="${t.nr}">${icon("lautsprecher", 18)} Vorlesen</button>
        </div>

        <section class="zf-abschnitt">
          <h3 class="mini-titel">Kernidee</h3>
          ${kernidee}
        </section>

        <section class="zf-abschnitt">
          <h3 class="mini-titel">Formeln</h3>
          <div class="formel-raster">${formeln}</div>
        </section>

        <section class="falle">
          <h3>${icon("flagge", 18)} Typische Klausurfalle</h3>
          <p>${t.falle}</p>
        </section>

        <p class="quelle">${icon("dokument", 14)} Quelle: ${t.quelle}</p>
      </article>
    </div>`;
}

// ---------- 6g) Tab „+“: Abschnitte der Bausteine (z. B. neue Lernseite) und Bausteine in diesem Fach ----------

function tabBausteine(m, d) {
  return `
    <div class="tab-inhalt">
      ${FEATURES.plusAbschnitte(d).map((a) => a.zeichnen(m, d)).join("")}
      ${d.live ? bausteineImFach(m, d) : '<p class="klein">Bausteine je Fach ein- und ausblenden geht nur mit echten Kursen.</p>'}
    </div>`;
}

// Bausteine (Einstellungen › Bausteine) in diesem Kurs ein- und ausblenden; Schalter: einstellungen.js
function bausteineImFach(m, d) {
  const zeilen = FEATURES.fuerKurse().map((f) => {
    const an = FEATURES.imKurs(f.id, d);
    const fehlt = an && f.fehltImKurs?.(d);
    return zeile(f.name || f.id, fehlt || "", schalter(`baustein-kurs:${f.id}:${encodeURIComponent(d.kurs)}`, an, `${f.name || f.id} in ${m.name}`));
  }).join("");
  return `
    <section class="einst-karte glas fach-bausteine">
      <div class="einst-kopf"><h2>Bausteine in diesem Fach</h2>
        <p class="klein">Ausgeblendete Bausteine verschwinden nur hier, ihre Daten bleiben.</p></div>
      ${zeilen || '<p class="klein">Noch kein Baustein eingeschaltet.</p>'}
      <a class="link-alle" href="#/einstellungen">Alle Bausteine in den Einstellungen ${icon("pfeil", 16)}</a>
    </section>`;
}

// ---------- 6i) Platzhalter & Hinweise ----------

function hinweisKeineDaten(m) {
  return `
    <div class="platzhalter glas">
      <div class="platzhalter-icon">${icon("uebersicht", 28)}</div>
      <h2>${m.name}</h2>
      ${LIVE.aktiv ? `<p>Für diesen Kurs gibt es noch keine Unterlagen. Sie erscheinen nach dem nächsten Abgleich mit ILIAS.</p>`
        : `<p>Für die Demo ist nur Finanzmathematik ausgearbeitet.</p>
      <a class="knopf-hell" href="#/modul/fima/dokumente">Finanzmathematik öffnen</a>`}
    </div>`;
}

function seiteNichtGefunden() {
  return `
    <div class="platzhalter glas">
      <h2>Seite nicht gefunden</h2>
      <a class="knopf-hell" href="#/">Zur Startseite</a>
    </div>`;
}

// Welche Funktion zeichnet welchen Tab?
const TAB_INHALT = {
  dokumente: tabDokumente,
  lernplan: tabLernplan,
  zusammenfassung: tabZusammenfassung,
  bausteine: tabBausteine,
};

// ---------- 7) Router & Klicks ----------

function aktuelleRoute() {
  const teile = (location.hash || "#/").replace(/^#\/?/, "").split("/");
  if (teile[0] === "modul") {
    const tab = teile[2] || "dokumente"; // alte Links auf „uebersicht“ landen im ersten Tab (seiteModul)
    const dok = tab === "dokumente" ? teile[3] : undefined; // „neu“ oder die Art (Kachel) im Tab „Dokumente“
    return { modul: teile[1], tab, filter: dok === "neu" ? "neu" : undefined, art: dok && dok !== "neu" ? dok : undefined };
  }
  if (["kurse", "einstellungen", "einrichtung"].includes(teile[0]) || FEATURES.seite(teile[0])) {
    return { modul: null, seite: teile[0] };
  }
  return { modul: null, seite: "start" };
}

// Liest die URL und zeichnet die passende Seite
function route() {
  if (LIVE.wartet()) { // mit Token nie Beispieldaten zeigen (live.js)
    $("#inhalt").innerHTML = `<div class="seite">${LIVE.wartenSeite()}</div>`;
    $("#sidebar").innerHTML = "";
    return;
  }
  const r = aktuelleRoute();
  const html = r.modul ? seiteModul(r.modul, r.tab)
    : r.seite === "kurse" ? EINSTELLUNGEN.seiteKurse()
      : r.seite === "einstellungen" ? EINSTELLUNGEN.seiteEinstellungen()
        : r.seite === "einrichtung" ? EINSTELLUNGEN.seiteEinrichtung()
        : FEATURES.seite(r.seite) ? FEATURES.seite(r.seite).zeichnen()
        : seiteStart();
  // Dieselbe Seite neu (Hintergrund, Schalter, Fortschritt): Getipptes und Aufgeklapptes behalten (eingaben.js)
  const inhalt = $("#inhalt");
  const wiederherstellen = inhalt.dataset.ort === location.hash ? EINGABEN.sichern(inhalt) : null;
  inhalt.innerHTML = `<div class="seite ${zustand.animieren ? "einblenden" : ""}">${html}</div>`;
  inhalt.dataset.ort = location.hash;
  wiederherstellen?.();
  zustand.animieren = false;
  renderSidebar(r.modul, r.seite);
  FEATURES.beiRoute(r); // Panels der Bausteine folgen der Ansicht

  // Auf schmalen Bildschirmen den aktiven Tab in der Tabbar sichtbar machen
  const tabbarEl = document.querySelector(".tabbar");
  const aktiv = document.querySelector('.tab[aria-selected="true"]');
  if (tabbarEl && aktiv) tabbarEl.scrollLeft = aktiv.offsetLeft - tabbarEl.clientWidth / 2 + aktiv.offsetWidth / 2;
}

// Neu zeichnen und den Fokus auf denselben Knopf zurücksetzen (für Tastatur-Nutzung)
function neuZeichnen(fokusErsatz) {
  const fokus = document.activeElement?.getAttribute("data-fokus");
  route();
  const ziel = (fokus && document.querySelector(`[data-fokus="${fokus}"]`))
    || (fokusErsatz && document.querySelector(`[data-fokus="${fokusErsatz}"]`));
  ziel?.focus({ preventScroll: true });
}

window.addEventListener("hashchange", () => {
  zustand.animieren = true;
  route();
  sidebarMobil(false);
  window.scrollTo({ top: 0 });
  $("#inhalt").focus({ preventScroll: true }); // Screenreader landen auf dem neuen Inhalt
});

// Ausgewählte Dateien gemeinsam einer Art zuordnen (nur Anzeige; Dateien bleiben liegen, siehe server/studyhub.py)
async function auswahlZuordnen(rubrik) {
  const pfade = [...zustand.auswahl];
  if (!pfade.length) return;
  try {
    await api("/api/studyhub/rubrik", { method: "PATCH", body: { pfade, rubrik: rubrik === "auto" ? null : rubrik } });
    zustand.auswahl.clear();
    zustand.auswahlModus = false;
    await LIVE.laden();
    route();
    zeigeToast(rubrik !== "auto" ? `${anzahl(pfade.length, "Datei", "Dateien")} zugeordnet: ${ART_NAME[rubrik] || rubrik}` : "Automatische Zuordnung wiederhergestellt");
  } catch (fehler) {
    zeigeToast(fehler.message);
  }
}

document.addEventListener("change", (e) => {
  if (e.target.id !== "auswahl-ziel") return;
  zustand.auswahlZiel = e.target.value;
  neuZeichnen("auswahl-ziel"); // „Zuordnen“ wird erst mit gewählter Art frei
});

// Ein zentraler Klick-Handler für alle Elemente mit data-aktion="…"
document.addEventListener("click", (event) => {
  const el = event.target.closest("[data-aktion]");
  if (!el) return;
  const ds = el.dataset;
  if (FEATURES.aktion(ds.aktion, ds, event)) return; // Aktionen der Bausteine zuerst

  switch (ds.aktion) {
    case "semester-umschalten":
      zustand.offeneSemester.has(ds.id) ? zustand.offeneSemester.delete(ds.id) : zustand.offeneSemester.add(ds.id);
      neuZeichnen();
      break;

    case "modul-hinzufuegen":
      // Mit laufender App: Kurse werden auf der Seite „Kurse“ ausgewählt
      if (LIVE.aktiv) location.hash = "#/kurse";
      else zeigeToast("ILIAS-Import kommt mit dem Onboarding-Screen");
      break;

    // --- Lernplan ---
    case "status-weiter": {
      const e = findeEintrag(ds.modul, ds.id);
      const pos = STATUS_REIHENFOLGE.indexOf(e.status);
      const neu = STATUS_REIHENFOLGE[(pos + 1) % STATUS_REIHENFOLGE.length];
      setzeStatus(ds.modul, ds.id, neu);
      neuZeichnen();
      break;
    }
    case "abhaken": {
      const e = findeEintrag(ds.modul, ds.id);
      setzeStatus(ds.modul, ds.id, e.status === "erledigt" ? "offen" : "erledigt");
      neuZeichnen();
      break;
    }
    case "auswahl-umschalten":
      zustand.auswahlModus = !zustand.auswahlModus;
      if (!zustand.auswahlModus) zustand.auswahl.clear();
      zustand.letzteMarkierung = null;
      neuZeichnen();
      break;
    case "auswahl-datei": {
      const pfad = ds.pfad;
      const liste = zustand.sichtbarePfade;
      if (event.shiftKey && zustand.letzteMarkierung && liste.includes(zustand.letzteMarkierung) && liste.includes(pfad)) {
        const [a, b] = [liste.indexOf(zustand.letzteMarkierung), liste.indexOf(pfad)].sort((x, y) => x - y);
        for (const p of liste.slice(a, b + 1)) zustand.auswahl.add(p); // Bereich wie im Finder
      } else if (zustand.auswahl.has(pfad)) zustand.auswahl.delete(pfad);
      else zustand.auswahl.add(pfad);
      zustand.letzteMarkierung = pfad;
      neuZeichnen(`auswahl-${pfad}`);
      break;
    }
    case "auswahl-gruppe": {
      const pfade = zustand.gruppenPfade[ds.gruppe] || [];
      const alle = pfade.every((p) => zustand.auswahl.has(p));
      for (const p of pfade) alle ? zustand.auswahl.delete(p) : zustand.auswahl.add(p);
      neuZeichnen();
      break;
    }
    case "auswahl-alle":
      for (const p of zustand.sichtbarePfade) zustand.auswahl.add(p);
      neuZeichnen();
      break;
    case "auswahl-leeren":
      zustand.auswahl.clear();
      neuZeichnen();
      break;
    case "auswahl-verschieben":
      auswahlZuordnen(zustand.auswahlZiel);
      break;
    case "weiter-ueberspringen": {
      const pfad = LIVE.pfade[ds.id];
      if (pfad) {
        zustand.uebersprungen.add(pfad);
        try { localStorage.setItem(UEBERSPRUNGEN_KEY, JSON.stringify([...zustand.uebersprungen])); } catch (_) { /* ohne Speicher: gilt nur bis zum Neuladen */ }
      }
      neuZeichnen();
      break;
    }
    case "klappen": // Dokumentgruppe oder Lernplan-Karte im Tab „Dokumente“
      zustand.zugeklappt.has(ds.schluessel) ? zustand.zugeklappt.delete(ds.schluessel) : zustand.zugeklappt.add(ds.schluessel);
      if (LIVE.aktiv) api("/api/settings", { method: "PATCH", body: { zugeklappt: [...zustand.zugeklappt] } }).catch(() => {});
      neuZeichnen();
      break;
    case "ausgeblendet-umschalten":
      zustand.ausgeblendetOffen.has(ds.modul) ? zustand.ausgeblendetOffen.delete(ds.modul) : zustand.ausgeblendetOffen.add(ds.modul);
      neuZeichnen();
      break;
    case "dokumente-filter": {
      const { modul, filter } = aktuelleRoute();
      if (ds.wert !== "neu") zustand.lernplanFilter = ds.wert;
      if (ds.wert === "neu" || filter === "neu") {
        const ziel = `#/modul/${modul}/dokumente${ds.wert === "neu" ? "/neu" : ""}`;
        history.replaceState(null, "", ziel);
      }
      neuZeichnen();
      break;
    }
    case "lernplan-filter":
      zustand.lernplanFilter = ds.wert;
      neuZeichnen();
      break;
    case "bereich-umschalten":
      zustand.offeneBereiche.has(ds.id) ? zustand.offeneBereiche.delete(ds.id) : zustand.offeneBereiche.add(ds.id);
      neuZeichnen();
      break;
    case "notiz-umschalten":
      zustand.offeneNotizen.has(ds.id) ? zustand.offeneNotizen.delete(ds.id) : zustand.offeneNotizen.add(ds.id);
      neuZeichnen();
      if (zustand.offeneNotizen.has(ds.id)) document.querySelector(`[data-notiz="${ds.id}"]`)?.focus();
      break;

    // --- Dokumente ---
    case "dokument-oeffnen":
      zeigeToast(`${ds.name} wird geöffnet …`);
      break;

    // --- Zusammenfassung ---
    case "thema-waehlen":
      zustand.thema[ds.modul] = Number(ds.nr);
      if (el.tagName === "BUTTON") neuZeichnen();
      break;
    case "einfacher-erklaeren":
      if (zustand.einfach.has(ds.schluessel)) {
        zustand.einfach.delete(ds.schluessel);
        neuZeichnen();
      } else {
        zustand.einfach.add(ds.schluessel);
        zustand.zfLaedt = "einfach"; // kurz „denken“ lassen
        neuZeichnen();
        setTimeout(() => { zustand.zfLaedt = null; neuZeichnen(); }, 1100);
      }
      break;
    case "vorlesen-thema": {
      const t = MODUL_DETAILS[ds.modul].themen.find((x) => x.nr === Number(ds.nr));
      const einfach = zustand.einfach.has(`${ds.modul}-${t.nr}`);
      vorlesen(`${t.titel}. ${einfach ? t.einfacher : t.kernidee} Typische Klausurfalle: ${t.falle}`);
      break;
    }

    // Alles, was mit der echten App spricht, steht in live.js
    default:
      if (ds.aktion.startsWith("live-")) LIVE.klick(ds);
  }
});

// Notizen direkt beim Tippen speichern (ohne neu zu zeichnen, sonst springt der Cursor)
document.addEventListener("input", (event) => {
  const feld = event.target.closest("[data-notiz]");
  if (!feld) return;
  const eintrag = findeEintrag(feld.dataset.modul, feld.dataset.notiz);
  eintrag.notiz = esc(feld.value); // maskiert, weil die Notiz beim Neuzeichnen als HTML eingesetzt wird
  LIVE.eintragGeaendert(eintrag, true);
  document.querySelector(`[data-fokus="notiz-${feld.dataset.notiz}"]`)?.classList.toggle("hat-notiz", feld.value.trim() !== "");
});

// "Synchronisieren": mit laufender App echt, sonst nur simuliert (Beispieldaten und Demo-Modus)
$("#sync-knopf").addEventListener("click", () => {
  if (LIVE.aktiv && !LIVE.sync.demo) {
    LIVE.synchronisieren();
    return;
  }
  if (LIVE.wartet()) {
    zeigeToast("Noch keine Verbindung zur App");
    return;
  }
  const knopf = $("#sync-knopf");
  const status = $("#sync-status");
  knopf.disabled = true;
  knopf.classList.add("laedt");
  status.classList.add("laedt");
  $("#sync-text").textContent = "Synchronisiere mit ILIAS …";

  setTimeout(() => {
    knopf.disabled = false;
    knopf.classList.remove("laedt");
    status.classList.remove("laedt");
    $("#sync-text").textContent = "ILIAS verbunden · Sync gerade eben";
    zeigeToast("Alles aktuell · 3 neue Dateien in Finanzmathematik");
  }, 1800);
});

// Register auf dem Handy ein-/ausklappen
function sidebarMobil(offen) {
  $("#sidebar").classList.toggle("offen", offen);
  $("#menue-knopf").setAttribute("aria-expanded", String(offen));
}
$("#menue-knopf").addEventListener("click", () => {
  sidebarMobil(!$("#sidebar").classList.contains("offen"));
});

// Tastatur: ⌘K = Suche; übrige Kürzel gehören den Bausteinen (z. B. Karteikarten: Leertaste, 1/2/3)
document.addEventListener("keydown", (event) => {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    $("#suche").focus();
    return;
  }

  FEATURES.tasten(event, aktuelleRoute()); // Tastenkürzel der Bausteine, z. B. Karteikarten
});

// Start: ohne Token sofort die Beispieldaten zeichnen; mit Token erst „Lädt …“, dann die echten Daten
iconsEinsetzen();
FEATURES.knoepfeZeichnen();
route();
LIVE.start();

// Nur auf der Startseite. Der Zähler des Jobs bezeichnet das aktuelle Kapitel.
async function zeigeEcoLauf() {
  const box = document.getElementById("eco-lauf");
  if (!box || document.hidden || !LIVE.aktiv) return;
  try {
    const { laeuft, aufgabe } = await api("/api/ecoreps");
    const p = aufgabe?.fortschritt || {};
    const aktiv = laeuft && aufgabe?.aufgabe === "abgleich";
    box.hidden = !aktiv;
    box.style.display = aktiv ? "flex" : "none";
    box.textContent = aktiv ? [
      "ecoreps", aufgabe.kurs, p.gesamt && `Kapitel ${p.fertig} von ${p.gesamt}`,
      p.kapitel || "Kurs wird geladen", "StudyHub offen lassen. Schließen unterbricht den Abruf."
    ].filter(Boolean).join(" · ") : "";
  } catch { box.textContent = ""; box.style.display = "none"; }
}
setInterval(zeigeEcoLauf, 10000);
window.addEventListener("hashchange", zeigeEcoLauf);
window.addEventListener("focus", zeigeEcoLauf);
