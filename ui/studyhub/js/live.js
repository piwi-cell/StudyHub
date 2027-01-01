// =====================================================
// StudyHub – Anbindung an die echte App (server/app.py)
//
// Läuft nur, wenn StudyHub mit Sitzungs-Token geöffnet wird:
//   http://127.0.0.1:<port>/ui/studyhub/index.html?t=<token>
// Ohne Token (z. B. Doppelklick auf index.html) bleibt alles bei den Beispieldaten.
// Mit Token zeigt StudyHub nie Beispieldaten: bis die App antwortet „Lädt …“, bei einem Fehler eine Meldung.
//
// Die Daten kommen fertig aus GET /api/studyhub (server/studyhub.py, siehe docs/studyhub-api.md):
// DATEN und MODUL_DETAILS werden damit ersetzt. Lernplan-Status und Notizen speichert der
// Server (PATCH /api/studyhub/lernplan). KI-Aufgaben laufen über POST /api/ai/run.
// Finanzmathematik bleibt im Demo-Modus (--demo) als Beispielmodul drin, im normalen Programm nicht.
// =====================================================

const LIVE = {
  token: new URLSearchParams(location.search).get("t") || "",
  aktiv: false, // true, sobald die API geantwortet hat
  fehler: null, // Meldung, wenn die App beim Start nicht geantwortet hat
  abgleich: false, // true, solange LIVE.synchronisieren() einen Abgleich verfolgt
  sync: null, // { configured, demo, running, letzter, fehler } aus /api/studyhub
  vpnSteht: null, // Uni-VPN verbunden? null: noch nicht abgefragt
  laedt: null, // laufende KI-Aktion, z. B. "thema-<dateiId>"
  klausurEdit: null, // Modul-ID, solange dort der Klausurtermin bearbeitet wird
  pfade: {}, // Kurz-ID → Dateipfad (Pfade nie direkt ins HTML schreiben)
};

// Statische Platzhalter der Kopfzeile (Beispieldaten) gleich ersetzen
if (LIVE.token) {
  document.getElementById("sync-text").textContent = "Verbinde mit der App …";
  document.getElementById("avatar").textContent = "";
}

// Mit Token, aber noch ohne Antwort der App: route() zeigt dann LIVE.wartenSeite() statt Beispieldaten
LIVE.wartet = () => Boolean(LIVE.token) && !LIVE.aktiv;

LIVE.wartenSeite = function () {
  if (!LIVE.fehler) {
    return `<div class="platzhalter"><div class="platzhalter-icon">${icon("sync", 28)}</div><h2>Lädt deine Kurse …</h2></div>`;
  }
  return `
    <div class="platzhalter glas">
      <div class="platzhalter-icon">${icon("logo", 28)}</div>
      <h2>Keine Verbindung zur App</h2>
      <p>${esc(LIVE.fehler)}. Läuft StudyHub noch? Sonst die App beenden (⌘Q) und neu öffnen.</p>
      <button class="pille" data-aktion="live-neu-laden">Erneut versuchen</button>
    </div>`;
};

// Beispielmodul merken, bevor DATEN mit echten Kursen überschrieben wird
const BEISPIEL_MODUL = { ...DATEN.semester[0].module.find((m) => m.id === "fima"), beispiel: true };

// Text sicher ins HTML schreiben (für Texte, die nicht schon vom Server maskiert sind)
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

async function api(pfad, { method = "GET", body } = {}) {
  const antwort = await fetch(pfad, {
    method,
    headers: { "x-app-token": LIVE.token, ...(body ? { "content-type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  const daten = await antwort.json().catch(() => ({}));
  if (!antwort.ok) throw new Error(daten.detail || `Fehler ${antwort.status}`);
  return daten;
}

// Kleiner Markdown-Umbau für KI-Antworten
function inline(text) {
  return formelText(esc(text).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`(.+?)`/g, "<code>$1</code>"));
}
function markdown(md) {
  let html = "";
  let liste = false;
  for (const roh of String(md || "").split("\n")) {
    const zeile = roh.trim();
    const punkt = zeile.match(/^[-*•]\s+(.*)/) || zeile.match(/^\d+[.)]\s+(.*)/);
    if (punkt) {
      if (!liste) { html += "<ul>"; liste = true; }
      html += `<li>${inline(punkt[1])}</li>`;
      continue;
    }
    if (liste) { html += "</ul>"; liste = false; }
    const titel = zeile.match(/^#{1,4}\s+(.*)/);
    if (titel) html += `<h4>${inline(titel[1])}</h4>`;
    else if (zeile) html += `<p>${inline(zeile)}</p>`;
  }
  return html + (liste ? "</ul>" : "");
}

const titelAus = (name) => name.replace(/\.[^.]+$/, "").replace(/[_]+/g, " ").trim();
const groesse = (b) => (b > 1e6 ? (b / 1e6).toFixed(1).replace(".", ",") + " MB" : Math.max(1, Math.round(b / 1e3)) + " KB");
const LERNBAR = /\.(pdf|txt|md|pptx|docx)$/i;

// ---------- Daten laden ----------

// Server-Daten so ergänzen, dass app.js sie wie die Mock-Daten zeichnen kann.
// Dateipfade bekommen Kurz-IDs, damit sie nie roh in HTML-Attributen landen.
function aufbereiten(modulId, d) {
  d.live = true;
  // d.kurs: Kursordner, kommt vom Server
  const idVonPfad = {};
  let n = 0;
  const kurzId = (pfad) => {
    if (!idVonPfad[pfad]) {
      idVonPfad[pfad] = `${modulId}-d${n++}`;
      LIVE.pfade[idVonPfad[pfad]] = pfad;
    }
    return idVonPfad[pfad];
  };

  for (const g of d.dokumente) {
    for (const f of g.dateien) {
      f.id = kurzId(f.pfad);
      f.art = f.typ;
      f.bytes = f.groesse;
      f.groesse = groesse(f.bytes);
      f.lernbar = LERNBAR.test(f.pfad);
    }
  }
  for (const e of [...d.lernplan.kapitel.flatMap((k) => k.eintraege), ...d.lernplan.bereiche.flatMap((b) => b.aufgaben)]) {
    e.pfad = e.id;
    e.id = kurzId(e.pfad);
  }
  for (const f of d.ausgeblendet || []) f.id = kurzId(f.pfad);
  for (const t of d.themen) t.dateiId = kurzId(t.pfad);
  // Stand beim Laden merken (für Fortschritt nach Klicks, siehe lernstand() in app.js)
  LERNPLAN_START[modulId] = zaehleStatus(alleEintraege(d.lernplan));
}

LIVE.laden = async function () {
  const studyhub = await api("/api/studyhub");
  LIVE.sync = studyhub.sync;
  FEATURES.setzeAktive(studyhub.features || []); // eingeschaltete Bausteine (server/features/)
  window.erscheinungsbild(studyhub.theme); // Hell/Dunkel aus den Einstellungen (index.html)
  LIVE.tourGesehen = studyhub.tour_gesehen; // geführte Tour (tour.js)
  zustand.zugeklappt = new Set(studyhub.zugeklappt || []); // Tab „Dokumente“ (app.js)
  LIVE.pfade = {};

  for (const id of Object.keys(MODUL_DETAILS)) if (id !== "fima") delete MODUL_DETAILS[id];
  for (const [id, d] of Object.entries(studyhub.details)) {
    aufbereiten(id, d);
    MODUL_DETAILS[id] = d;
  }

  const daten = studyhub.daten;
  DATEN.nutzer = { ...daten.nutzer, vorname: null }; // der Server kennt nur die Uni-ID, keinen Vornamen
  DATEN.naechsteKlausur = daten.naechsteKlausur; // null: ILIAS kennt keine Klausurtermine
  DATEN.heuteDran = daten.heuteDran;
  DATEN.rubriken = studyhub.rubriken || null; // Ziele für „Zuordnen zu“ (Mehrfachauswahl im Tab Dokumente)
  DATEN.kategorien = studyhub.kategorien || []; // Ziele für „Neu einsortieren“ (Tab Dokumente)
  DATEN.semester = daten.semester.length ? daten.semester : [{ id: "meine-kurse", name: "Meine Kurse", status: "aktuell", module: [] }];
  for (const m of DATEN.semester.flatMap((s) => s.module)) m.live = true;
  // Beispielmodul nur im Demo-Modus (--demo); im normalen Programm erscheinen nur echte Kurse
  if (LIVE.sync.demo) {
    const aktuell = DATEN.semester.find((s) => s.status === "aktuell") || DATEN.semester[0];
    aktuell.module.push(BEISPIEL_MODUL);
  } else {
    delete MODUL_DETAILS.fima;
  }
  for (const s of DATEN.semester) if (s.status === "aktuell") zustand.offeneSemester.add(s.id);

  $("#avatar").textContent = DATEN.nutzer.initialen;
  LIVE.statusZeigen();
};

LIVE.statusZeigen = function () {
  const s = LIVE.sync;
  if (!s) return;
  document.body.classList.toggle("ist-demo", Boolean(s.demo)); // Marke „DEMO“ und Hinweisband
  document.title = s.demo ? "StudyHub · Demo" : "StudyHub";
  const fehlt = LIVE.abgleichFehlgeschlagen();
  $("#sync-text").textContent = s.demo ? "Demo-Modus · Beispielkurse"
    : s.running ? "Synchronisiere mit ILIAS …"
      : s.vpn ? (LIVE.vpnSteht ? "ILIAS pausiert · neuer Versuch folgt" : "ILIAS pausiert · Uni-VPN oder Campusnetz prüfen")
      : fehlt ? "ILIAS-Abgleich fehlgeschlagen"
      : s.configured ? `ILIAS verbunden · ${abgleichText(s.letzter)}` : "ILIAS noch nicht verbunden";
  // In kleineren Fenstern ist die Statuszeile ausgeblendet: der Punkt am Knopf und der Tooltip bleiben
  $("#sync-knopf").title = $("#sync-text").textContent;
  $("#sync-knopf").classList.toggle("fehler", fehlt);
  $("#sync-status").classList.toggle("fehler", fehlt);
};

LIVE.abgleichFehlgeschlagen = () => Boolean(LIVE.sync && !LIVE.sync.demo && !LIVE.sync.running && !LIVE.sync.vpn && LIVE.sync.fehler > 0);

// „2026-12-27 14:05 · abgeglichen, …“ aus dem Protokoll → „heute 14:05 · abgeglichen, …“
function abgleichText(zeile, jetzt = new Date()) {
  const teile = /^(\d{4})-(\d{2})-(\d{2}) (\d{2}:\d{2}) · (.*)$/.exec(zeile || "");
  if (!teile) return zeile || "";
  const [, jahr, monat, tag, uhr, text] = teile;
  const datum = new Date(Number(jahr), Number(monat) - 1, Number(tag));
  const alter = Math.round((new Date(jetzt.getFullYear(), jetzt.getMonth(), jetzt.getDate()) - datum) / 86400000);
  const wann = alter === 0 ? "heute" : alter === 1 ? "gestern" : datum.toLocaleDateString("de-DE", { day: "numeric", month: "short" });
  return `${wann} ${uhr} · ${text}`;
}

LIVE.start = async function () {
  if (!LIVE.token) return;
  LIVE.fehler = null;
  try {
    await LIVE.laden();
    LIVE.aktiv = true;
    if (!LIVE.sync.demo && typeof UPDATES !== "undefined") UPDATES.start();
    document.body.classList.add("ist-live");
    zustand.animieren = true;
    // Noch nicht eingerichtet (erster Start): direkt zur Einrichtung „Mit Uni-Login verbinden“
    if (!LIVE.sync.demo && !LIVE.sync.configured && aktuelleRoute().seite === "start") {
      location.hash = "#/einrichtung";
      return;
    }
    route();
    LIVE.vpnBeobachten();
    if (typeof TOUR !== "undefined") TOUR.anbieten({ tour_gesehen: LIVE.tourGesehen, sync: LIVE.sync });
    if (LIVE.sync.running && !LIVE.sync.demo) LIVE.synchronisieren(true); // läuft schon: Fortschritt zeigen
  } catch (fehler) {
    LIVE.fehler = fehler.message;
    $("#sync-text").textContent = "Keine Verbindung zur App";
    route();
  }
};

// ---------- Speichern ----------

// Lernplan-Status und Notiz an den Server (Notizen gesammelt, damit nicht jeder Tastendruck einzeln geht)
const notizTimer = {};
LIVE.eintragGeaendert = function (eintrag, nurNotiz = false) {
  if (!LIVE.aktiv || !eintrag?.pfad) return;
  const senden = (body) => api("/api/studyhub/lernplan", { method: "PATCH", body: { pfad: eintrag.pfad, ...body } })
    .catch((f) => zeigeToast(`Speichern fehlgeschlagen: ${f.message}`));
  if (nurNotiz) {
    clearTimeout(notizTimer[eintrag.pfad]);
    notizTimer[eintrag.pfad] = setTimeout(() => senden({ notiz: nurText(eintrag.notiz) }), 600);
  } else {
    senden({ status: eintrag.status });
    // Ampel des passenden Themas gleich mitziehen (wie server/studyhub.py)
    for (const d of Object.values(MODUL_DETAILS)) {
      const thema = d.live && d.themen.find((t) => t.pfad === eintrag.pfad);
      if (thema) thema.stand = { erledigt: "sitzt", nochmal: "unsicher", inArbeit: "unsicher" }[eintrag.status] || "offen";
    }
  }
};

// ---------- Aktionen ----------

// Der VPN kann auch im Cisco-Client verbunden oder getrennt werden: Stand regelmäßig und beim Zurückkehren abfragen
LIVE.vpnPruefen = async function () {
  if (!LIVE.sync?.vpn_client || LIVE.vpnFragt || document.hidden) return;
  LIVE.vpnFragt = true;
  let steht = false;
  try {
    steht = Boolean((await api("/api/vpn/status")).verbunden);
  } catch {
    // ohne Antwort wie nicht verbunden: der Hinweis bleibt sichtbar
  } finally {
    LIVE.vpnFragt = false;
  }
  LIVE.vpnStand(steht);
};

LIVE.vpnStand = function (steht) {
  if (steht === LIVE.vpnSteht) return;
  const ebenVerbunden = LIVE.vpnSteht === false && steht;
  LIVE.vpnSteht = steht;
  LIVE.statusZeigen();
  const { seite, modul } = aktuelleRoute(); // nur wo der Stand zu sehen ist, sonst bleibt die Seite unberührt
  if (!modul && (seite === "start" || seite === "einstellungen")) neuZeichnen();
  if (ebenVerbunden && LIVE.sync?.vpn && !LIVE.sync.running) LIVE.synchronisieren(); // pausierten Abgleich nachholen
};

LIVE.vpnBeobachten = function () {
  if (LIVE.vpnTakt) return;
  LIVE.vpnTakt = setInterval(LIVE.vpnPruefen, 30000);
  window.addEventListener("focus", LIVE.vpnPruefen);
  document.addEventListener("visibilitychange", LIVE.vpnPruefen);
  LIVE.vpnPruefen();
};

// Uni-VPN über den Cisco-Client verbinden; ein pausierter Abgleich läuft danach gleich weiter
LIVE.vpnVerbinden = async function () {
  if (LIVE.vpnLaeuft) return false;
  LIVE.vpnLaeuft = true;
  zeigeToast("Uni-VPN wird verbunden …");
  try {
    const r = await api("/api/vpn/connect", { method: "POST" });
    zeigeToast("Uni-VPN ist verbunden");
    LIVE.vpnSteht = true;
    LIVE.statusZeigen();
    neuZeichnen();
    if (r.pausiert) LIVE.synchronisieren();
    return true;
  } catch (fehler) {
    zeigeToast(fehler.message);
    return false;
  } finally {
    LIVE.vpnLaeuft = false;
  }
};

// Abgleich starten und verfolgen; laeuftSchon: nur verfolgen (z. B. Hintergrund-Job beim Öffnen der App)
LIVE.synchronisieren = async function (laeuftSchon = false) {
  if (LIVE.abgleich) return;
  LIVE.abgleich = true;
  const knopf = $("#sync-knopf");
  const statusEl = $("#sync-status");
  const vorher = Object.keys(LIVE.pfade).length;
  const anzeigen = (an) => {
    knopf.disabled = an;
    knopf.classList.toggle("laedt", an);
    statusEl.classList.toggle("laedt", an);
  };
  try {
    if (!laeuftSchon) {
      const r = await api("/api/sync", { method: "POST" });
      if (!r.started) {
        zeigeToast(r.message || "Abgleich nicht gestartet");
        return;
      }
    }
    anzeigen(true);
    $("#sync-text").textContent = "Synchronisiere mit ILIAS …";
    // Fortschritt aus /api/status, z. B. „3 von 8 Kursen fertig · 1:20“; die App bricht nach 45 Minuten ab
    for (let i = 0; i < 1000; i++) {
      await pause(3000);
      const status = await api("/api/status");
      if (!status.running) break;
      $("#sync-text").textContent = `Synchronisiere … ${status.progress?.text || ""}`.trim();
      knopf.title = $("#sync-text").textContent; // in kleineren Fenstern ist die Statuszeile ausgeblendet
    }
    await LIVE.laden();
    route();
    const neu = Object.keys(LIVE.pfade).length - vorher;
    // fehler = Zahl der fehlgeschlagenen Abrufe in Folge (state.json „crawl_failures“), 0 nach Erfolg
    zeigeToast(LIVE.sync.vpn ? "Abgleich pausiert · Uni-VPN oder Campusnetz erforderlich"
      : LIVE.sync.fehler > 0 ? "ILIAS-Abgleich fehlgeschlagen: kein Netz oder Anmeldung abgelehnt (Einstellungen › ILIAS-Zugang)"
      : `Abgleich fertig · ${Math.max(0, neu)} neue Dateien`);
  } catch (fehler) {
    zeigeToast(fehler.message);
  } finally {
    LIVE.abgleich = false;
    anzeigen(false);
    LIVE.statusZeigen();
  }
};

// KI-Aufgabe für eine Datei ("thema" | "flashcards"), danach alles neu laden.
// Gibt die Nummer des Themas zurück, das zu dieser Datei gehört (die Reihenfolge kann sich ändern).
async function kiAusfuehren(modulId, dateiId, aufgabe) {
  const pfad = LIVE.pfade[dateiId];
  LIVE.laedt = `${aufgabe}-${dateiId}`;
  neuZeichnen();
  try {
    await api("/api/ai/run", { method: "POST", body: { path: pfad, task: aufgabe } });
    await LIVE.laden();
    const thema = MODUL_DETAILS[modulId].themen.find((t) => t.pfad === pfad);
    if (thema) zustand.thema[modulId] = thema.nr;
    return thema?.nr || null;
  } catch (fehler) {
    zeigeToast(`KI: ${fehler.message}`);
    return null;
  } finally {
    LIVE.laedt = null;
    neuZeichnen();
  }
}

// Alle Klicks auf data-aktion="live-…" landen hier (siehe app.js)
LIVE.klick = async function (ds) {
  const d = MODUL_DETAILS[ds.modul];
  const thema = d?.themen.find((t) => t.nr === Number(ds.nr));
  switch (ds.aktion) {
    case "live-neu-laden":
      LIVE.fehler = null;
      $("#sync-text").textContent = "Verbinde mit der App …";
      route();
      LIVE.start();
      break;

    case "live-protokoll":
      EINSTELLUNGEN.protokollZeigen();
      break;

    case "live-vpn-verbinden":
      await LIVE.vpnVerbinden();
      break;

    case "live-dokument":
      if (typeof READER !== "undefined" && READER.kannOeffnen(LIVE.pfade[ds.id])) { // Baustein Reader: im App-Fenster statt in der Vorschau
        READER.oeffnen(LIVE.pfade[ds.id]);
        break;
      }
      zeigeToast("Wird in der Vorschau geöffnet …");
      api("/api/open", { method: "POST", body: { path: LIVE.pfade[ds.id] } }).catch((f) => zeigeToast(f.message));
      break;

    case "live-suche-oeffnen":
      sucheSchliessen();
      if (typeof READER !== "undefined" && READER.kannOeffnen(ds.pfad)) {
        READER.oeffnen(ds.pfad);
        break;
      }
      zeigeToast("Wird in der Vorschau geöffnet …");
      api("/api/open", { method: "POST", body: { path: ds.pfad } }).catch((f) => zeigeToast(f.message));
      break;

    case "live-finder":
      api("/api/reveal", { method: "POST", body: { path: LIVE.pfade[ds.id] } }).catch((f) => zeigeToast(f.message));
      break;

    case "live-teilen": {
      const ziel = { telegram: "Telegram", remarkable: "reMarkable", goodnotes: "GoodNotes" }[ds.ziel];
      zeigeToast(`Wird an ${ziel} geschickt …`);
      try {
        const r = await api("/api/share", { method: "POST", body: { path: LIVE.pfade[ds.id], task: ds.aufgabe, target: ds.ziel } });
        zeigeToast(`An ${ziel} geschickt${r.via && r.via !== ziel ? ` (${r.via})` : ""}`);
      } catch (fehler) {
        zeigeToast(fehler.message);
      }
      break;
    }

    case "live-thema-erstellen":
      if (await kiAusfuehren(ds.modul, ds.id, "thema")) zeigeToast("Lernthema fertig");
      break;

    case "live-einfacher": {
      const schluessel = `${ds.modul}-${thema.nr}`;
      if (zustand.einfach.has(schluessel)) {
        zustand.einfach.delete(schluessel);
        neuZeichnen();
        return;
      }
      // „Einfacher erklärt“ steckt im strukturierten Thema; fehlt es, erst erzeugen
      if (!thema.einfacher) {
        const nr = await kiAusfuehren(ds.modul, thema.dateiId, "thema");
        if (!nr) return;
        zustand.einfach.add(`${ds.modul}-${nr}`);
      } else {
        zustand.einfach.add(schluessel);
      }
      neuZeichnen();
      break;
    }

    case "live-ausblenden":
    case "live-einblenden": {
      const ausblenden = ds.aktion === "live-ausblenden";
      try {
        await api("/api/studyhub/ausblenden", { method: "PATCH", body: { pfad: LIVE.pfade[ds.id], ausgeblendet: ausblenden } });
        await LIVE.laden();
        route();
        zeigeToast(ausblenden ? `„${ds.name}“ ausgeblendet · unten unter „Ausgeblendet“ wieder einblenden`
          : `„${ds.name}“ wieder eingeblendet`);
      } catch (fehler) {
        zeigeToast(fehler.message);
      }
      break;
    }

    case "live-hochladen":
      dateiAuswahl(ds.modul); // ohne await davor: der Dateidialog braucht den Klick als Auslöser
      break;

    // --- Projektpaket für Claude-Projekte (INHALT.md, Markdown mit Ankern) ---
    case "live-projektpaket": {
      zustand.projektpaketLaeuft = true;
      neuZeichnen();
      try {
        const r = await api("/api/projektpaket", { method: "POST", body: { kurs: d.kurs } });
        zeigeToast(`Projektpaket fertig: ${r.dateien} Dateien, ${r.markdown} als Markdown${r.gescannt ? `, ${r.gescannt} gescannt` : ""} · Ordner-Symbol zeigt es im Finder`);
      } catch (fehler) {
        zeigeToast(fehler.message);
      } finally {
        zustand.projektpaketLaeuft = false;
        neuZeichnen();
      }
      break;
    }
    case "live-projektpaket-zeigen":
      api("/api/projektpaket/zeigen", { method: "POST", body: { kurs: d.kurs } }).catch((f) => zeigeToast(f.message));
      break;

    // --- Klausurtermin ---
    case "live-klausur":
      LIVE.klausurEdit = ds.modul;
      neuZeichnen("klausur-datum");
      break;
    case "live-klausur-loeschen":
      klausurSpeichern(ds.modul, "");
      break;

    // --- Eigene Zusammenfassungen ---
    case "live-zf-hochladen":
      dateiAuswahl(ds.modul, "zusammenfassung");
      break;
    case "live-zf-schreiben":
      zustand.zfEditor = ds.modul;
      neuZeichnen("zf-titel");
      break;
    case "live-zf-abbrechen":
      zustand.zfEditor = null;
      neuZeichnen();
      break;
    case "live-zf-speichern": {
      const titel = $("#zf-titel").value.trim();
      const text = $("#zf-text").value;
      try {
        const r = await api("/api/summaries", { method: "POST", body: { kurs: d.kurs, titel, text } });
        zustand.zfEditor = null;
        await LIVE.laden();
        const neu = MODUL_DETAILS[ds.modul].themen.find((t) => t.pfad === r.pfad);
        if (neu) zustand.thema[ds.modul] = neu.nr;
        neuZeichnen();
        zeigeToast("Zusammenfassung gespeichert");
      } catch (fehler) {
        zeigeToast(fehler.message);
      }
      break;
    }

    case "live-vorlesen": {
      const einfach = zustand.einfach.has(`${ds.modul}-${thema.nr}`) && thema.einfacher;
      vorlesen(`${nurText(thema.titel)}. ${nurText(einfach || thema.kernidee)} ${thema.falle ? `Typische Klausurfalle: ${nurText(thema.falle)}` : ""}`);
      break;
    }

    default:
      EINSTELLUNGEN.klick?.(ds);
  }
};

// ---------- Klausurtermin (ILIAS kennt keinen) ----------

LIVE.klausurBadge = function (m) {
  if (LIVE.klausurEdit === m.id) {
    return `<span class="badge badge-edit">${icon("kalender", 14)} Klausur am
      <input type="date" id="klausur-datum" data-modul="${m.id}" value="${m.klausur?.datum || ""}" data-fokus="klausur-datum">
      ${m.klausur ? `<button class="link-leise" data-aktion="live-klausur-loeschen" data-modul="${m.id}">entfernen</button>` : ""}</span>`;
  }
  const text = !m.klausur ? "Klausurtermin eintragen"
    : m.klausur.tage === 0 ? "Klausur heute" : `Klausur in ${m.klausur.tage} ${m.klausur.tage === 1 ? "Tag" : "Tagen"}`;
  return `<button class="badge badge-knopf" data-aktion="live-klausur" data-modul="${m.id}">${icon("kalender", 14)} ${text}</button>`;
};

async function klausurSpeichern(modulId, datum) {
  const d = MODUL_DETAILS[modulId];
  try {
    await api("/api/studyhub/klausur", { method: "PATCH", body: { kurs: d.kurs, datum: datum || null } });
    LIVE.klausurEdit = null;
    await LIVE.laden();
    LERNPLAN.neu(d.kurs); // Plan rechnet ab dem neuen Termin
    neuZeichnen();
    zeigeToast(datum ? "Klausurtermin gespeichert" : "Klausurtermin entfernt");
  } catch (fehler) {
    zeigeToast(fehler.message);
  }
}

document.addEventListener("change", async (e) => {
  if (e.target.classList?.contains("kategorie-wahl")) { // eigene Datei neu einsortieren
    try {
      await api("/api/studyhub/kategorie", { method: "PATCH", body: { pfad: e.target.dataset.pfad, kategorie: e.target.value } });
      await LIVE.laden();
      route();
      zeigeToast(`Verschoben nach „${e.target.value}“`);
    } catch (fehler) {
      zeigeToast(fehler.message);
      route();
    }
    return;
  }
  if (e.target.id === "klausur-datum" && e.target.value) klausurSpeichern(e.target.dataset.modul, e.target.value);
});

// ---------- Tab „Zusammenfassung“ mit echten KI-Ergebnissen ----------

LIVE.tabZusammenfassung = function (m, d) {
  const laedt = (aufgabe, dateiId) => LIVE.laedt === `${aufgabe}-${dateiId}`;
  const offen = d.dokumente.flatMap((g) => g.dateien).filter((f) => f.lernbar && !d.themen.some((t) => t.pfad === f.pfad));

  const themenListe = d.themen.map((x) => `
    <li>
      <button class="thema-knopf" data-aktion="thema-waehlen" data-modul="${m.id}" data-nr="${x.nr}" data-fokus="thema-${x.nr}"
        aria-current="${x.nr === (zustand.thema[m.id] || d.themen[0]?.nr)}">
        <span class="nr">${x.nr}</span>
        <span class="zeile-text"><span class="zeile-titel">${x.titel}</span></span>
        <span class="ampel-punkt ampel-${x.stand}" aria-label="${AMPEL[x.stand]}"></span>
      </button>
    </li>`).join("");

  // Zuerst die Vorlesungen; Übungen, Lösungen und Organisatorisches stehen eingeklappt darunter
  const vorlesungen = offen.filter((f) => f.rubrik === "Vorlesung" && !f.loesung);
  const haupt = vorlesungen.length ? vorlesungen : offen;
  const uebrige = offen.filter((f) => !haupt.includes(f));
  const offenEintrag = (f) => `
    <li>
      <button class="thema-knopf thema-neu" data-aktion="live-thema-erstellen" data-modul="${m.id}" data-id="${f.id}"
        data-fokus="neu-${f.id}" aria-label="Lernthema aus ${f.name} erstellen" title="Lernthema aus ${f.name} erstellen" ${LIVE.laedt ? "disabled" : ""}>
        <span class="nr">${icon(laedt("thema", f.id) ? "sync" : "plus", 14)}</span>
        <span class="zeile-text"><span class="zeile-titel">${titelAus(f.name)}</span>
          ${laedt("thema", f.id) ? '<span class="mini">KI liest das Dokument …</span>' : ""}</span>
      </button>
    </li>`;
  const offenListe = haupt.map(offenEintrag).join("");
  const uebrigeListe = uebrige.map(offenEintrag).join("");

  const nav = `
    <nav class="zf-themen glas" aria-label="Themen">
      ${themenListe ? `<h2 class="mini-titel">Themen</h2><ul>${themenListe}</ul>` : ""}
      ${offenListe ? `<h2 class="mini-titel">Noch ohne Zusammenfassung</h2><ul>${offenListe}</ul>` : ""}
      ${uebrigeListe ? `<details class="zf-uebrige"><summary class="klein">Weitere Unterlagen (${uebrige.length})</summary><ul>${uebrigeListe}</ul></details>` : ""}
      <h2 class="mini-titel">Eigene Zusammenfassung</h2>
      <div class="zf-eigene">
        <button class="knopf-hell" data-aktion="live-zf-schreiben" data-modul="${m.id}">${icon("notiz", 16)} Schreiben</button>
        <button class="knopf-hell" data-aktion="live-zf-hochladen" data-modul="${m.id}">${icon("plus", 16)} Hochladen</button>
      </div>
    </nav>`;

  if (zustand.zfEditor === m.id) {
    return `
      <div class="zf-layout">
        ${nav}
        <form class="zf-detail zf-editor glas" onsubmit="return false">
          <p class="eyebrow">Eigene Zusammenfassung · ${m.name}</p>
          <label class="mini-titel" for="zf-titel">Titel</label>
          <input id="zf-titel" class="eingabe" maxlength="120" placeholder="z. B. Kapitel 3 – Renten" data-fokus="zf-titel">
          <label class="mini-titel" for="zf-text">Text</label>
          <textarea id="zf-text" class="eingabe" rows="16" placeholder="# Überschrift&#10;- Stichpunkt&#10;**fett** für Wichtiges"></textarea>
          <p class="klein">Wird als Markdown-Datei unter „Eigene Zusammenfassungen“ im Kurs gespeichert. Daraus lassen sich danach Karten erstellen.</p>
          <div class="zf-aktionen">
            <button class="pille" data-aktion="live-zf-speichern" data-modul="${m.id}">${icon("haken", 18)} Speichern</button>
            <button class="knopf-hell" data-aktion="live-zf-abbrechen">Abbrechen</button>
          </div>
        </form>
      </div>`;
  }

  if (!d.themen.length) {
    return `
      <div class="zf-layout">
        ${nav}
        <div class="leer-karte glas">
          <h2>Noch keine Zusammenfassung</h2>
          <p>${offen.length ? "Wähle links ein Dokument: Die KI macht daraus ein Lernthema mit Kernidee, Formeln und typischer Klausurfalle." : "Nach dem ersten Abgleich mit ILIAS erscheinen hier deine Unterlagen."}</p>
        </div>
      </div>`;
  }

  const t = d.themen.find((x) => x.nr === zustand.thema[m.id]) || d.themen[0];
  const schluessel = `${m.id}-${t.nr}`;
  const einfach = zustand.einfach.has(schluessel) && t.einfacher;
  const themaLaedt = laedt("thema", t.dateiId);
  const frageLaedt = laedt("frage", t.dateiId);
  const zfAufgabe = t.strukturiert ? "thema" : "summary"; // was als „Zusammenfassung“ weitergegeben wird

  const kern = themaLaedt
    ? `<div class="schimmer" aria-label="KI arbeitet"><span></span><span></span><span></span></div>`
    : einfach
      ? `<p class="zf-text"><span class="badge badge-neu">${icon("einfach", 12)} einfacher erklärt</span><br>${t.einfacher}</p>`
      : `<p class="zf-text">${t.kernidee}</p>`;

  const formeln = t.formeln.map((f) => `
    <div class="formel glas-stark">
      <span class="mini">${f.name}</span>
      <div class="formel-ausdruck ${t.strukturiert ? "" : "begriff-text"}">${f.text}</div>
    </div>`).join("");

  return `
    <div class="zf-layout">
      ${nav}
      <article class="zf-detail mit-aura">
        <div class="aura" aria-hidden="true"></div>
        <header class="zf-kopf">
          <p class="eyebrow">${t.eigene ? t.quelle : `Thema ${t.nr} · aus ${t.quelle}`}</p>
          <div class="zf-titelzeile">
            <h2>${t.titel}</h2>
            <span class="ampel ampel-${t.stand}">${AMPEL[t.stand]}</span>
          </div>
        </header>

        <div class="zf-aktionen">
          ${FEATURES.themaKnoepfe("aktionen", m, d, t)}
          ${t.eigene ? "" : `<button class="knopf-hell" data-aktion="live-einfacher" data-modul="${m.id}" data-nr="${t.nr}" data-fokus="einfacher"
            aria-pressed="${Boolean(einfach)}" ${themaLaedt ? "disabled" : ""}>${icon("einfach", 18)} ${einfach ? "Original anzeigen" : "Einfacher erklären"}</button>`}
          <button class="knopf-hell" data-aktion="live-vorlesen" data-modul="${m.id}" data-nr="${t.nr}">${icon("lautsprecher", 18)} Vorlesen</button>
        </div>

        <section class="zf-abschnitt"><h3 class="mini-titel">${t.eigene ? "Deine Notizen" : "Kernidee"}</h3>${kern}</section>
        ${formeln ? `<section class="zf-abschnitt"><h3 class="mini-titel">${t.strukturiert ? "Formeln" : "Wichtige Begriffe"}</h3>
          <div class="formel-raster">${formeln}</div></section>` : ""}
        ${t.falle ? `<section class="falle"><h3>${icon("flagge", 18)} ${t.strukturiert ? "Typische Klausurfalle" : "Prüfungsrelevant"}</h3><p>${t.falle}</p></section>` : ""}
        ${!t.strukturiert && !t.eigene && !themaLaedt ? `
          <div class="hinweis-leiste glas">
            <p>Aus der einfachen Zusammenfassung abgeleitet. Als Lernthema aufbereitet gibt es Formeln, Klausurfalle und „Einfacher erklären“.</p>
            <button class="knopf-hell" data-aktion="live-thema-erstellen" data-modul="${m.id}" data-id="${t.dateiId}">${icon("funken", 16)} Als Lernthema aufbereiten</button>
          </div>` : ""}

        <section class="zf-abschnitt">
          <h3 class="mini-titel">Frage zu diesem Dokument</h3>
          <form class="frage-form" data-form="live-frage" data-modul="${m.id}" data-id="${t.dateiId}">
            <input class="eingabe" name="frage" maxlength="500" autocomplete="off" data-fokus="frage-${t.dateiId}"
              placeholder="z. B. „Was ist der Unterschied zwischen … und …?“" ${frageLaedt ? "disabled" : ""}>
            <button class="knopf-hell" ${frageLaedt || themaLaedt ? "disabled" : ""}>${icon(frageLaedt ? "sync" : "funken", 16)} ${frageLaedt ? "KI liest …" : "Fragen"}</button>
          </form>
          ${t.fragen.map((q, i) => `
            <details class="frage-antwort" ${i === 0 ? "open" : ""}>
              <summary>${q.frage}</summary>
              <p class="zf-text">${q.antwort}</p>
            </details>`).join("")}
        </section>

        <p class="quelle">${icon("dokument", 14)} Quelle: ${t.quelle} ·
          <button class="link-leise" data-aktion="live-dokument" data-id="${t.dateiId}">Original öffnen</button> ·
          <button class="link-leise" data-aktion="live-finder" data-id="${t.dateiId}">Im Finder zeigen</button></p>
        ${t.eigene ? "" : `
          <p class="quelle">${icon("pfeil", 14)} Zusammenfassung an:
            <button class="link-leise" data-aktion="live-teilen" data-id="${t.dateiId}" data-aufgabe="${zfAufgabe}" data-ziel="telegram">Telegram</button>
            · <button class="link-leise" data-aktion="live-teilen" data-id="${t.dateiId}" data-aufgabe="${zfAufgabe}" data-ziel="remarkable">reMarkable</button>
            · <button class="link-leise" data-aktion="live-teilen" data-id="${t.dateiId}" data-aufgabe="${zfAufgabe}" data-ziel="goodnotes">GoodNotes</button>
            ${FEATURES.themaKnoepfe("weitergabe", m, d, t)}
          </p>
          ${/\.pdf$/i.test(t.pfad) ? `
          <p class="quelle">${icon("dokument", 14)} Original-PDF an:
            <button class="link-leise" data-aktion="live-teilen" data-id="${t.dateiId}" data-aufgabe="original" data-ziel="remarkable">reMarkable</button>
            · <button class="link-leise" data-aktion="live-teilen" data-id="${t.dateiId}" data-aufgabe="original" data-ziel="goodnotes">GoodNotes</button>
          </p>` : ""}`}
      </article>
    </div>`;
};

// Frage zu einem Dokument (KI-Aufgabe „qa“); die Antwort erscheint im Lernthema unter der Frage
LIVE.frageStellen = async function (modulId, dateiId, frage) {
  if (!frage.trim() || LIVE.laedt) return;
  const pfad = LIVE.pfade[dateiId];
  LIVE.laedt = `frage-${dateiId}`;
  neuZeichnen();
  try {
    await api("/api/ai/run", { method: "POST", body: { path: pfad, task: "qa", question: frage.trim() } });
    await LIVE.laden();
    const thema = MODUL_DETAILS[modulId].themen.find((t) => t.pfad === pfad);
    if (thema) zustand.thema[modulId] = thema.nr;
  } catch (fehler) {
    zeigeToast(`KI: ${fehler.message}`);
  } finally {
    LIVE.laedt = null;
    neuZeichnen();
  }
};

// ---------- Suche oben (GET /api/search): Dateinamen und Text der Unterlagen ----------

let suchTimer = null;
let suchLauf = 0;

function sucheSchliessen() {
  const liste = $("#such-ergebnisse");
  if (liste) liste.hidden = true;
}

async function suchen(text) {
  const liste = $("#such-ergebnisse");
  if (text.trim().length < 2) return sucheSchliessen();
  const zeigen = (html) => { liste.innerHTML = html; liste.hidden = false; };
  if (!LIVE.aktiv) return zeigen('<p class="klein such-hinweis">Die Suche gibt es in der laufenden App.</p>');
  const lauf = ++suchLauf;
  try {
    const r = await api(`/api/search?q=${encodeURIComponent(text.trim())}`);
    if (lauf !== suchLauf) return; // inzwischen weitergetippt
    const treffer = r.treffer.map((h) => `
      <button class="such-treffer" role="option" data-aktion="live-suche-oeffnen" data-pfad="${esc(h.pfad)}">
        <span class="zeile-titel">${h.name}${h.seite ? ` · S. ${h.seite}` : ""}</span>
        <span class="mini">${h.kurs}</span>
        ${h.ausschnitt ? `<span class="klein such-ausschnitt">${h.ausschnitt}</span>` : ""}
      </button>`).join("");
    const hinweis = r.ausstehend
      ? `<p class="mini such-hinweis">${anzahl(r.ausstehend, "Datei wird", "Dateien werden")} noch für die Suche vorbereitet.</p>` : "";
    zeigen((treffer || '<p class="klein such-hinweis">Nichts gefunden.</p>') + hinweis);
  } catch (fehler) {
    zeigen(`<p class="klein such-hinweis">${esc(fehler.message)}</p>`);
  }
}

document.addEventListener("input", (e) => {
  if (e.target.id !== "suche") return;
  clearTimeout(suchTimer);
  suchTimer = setTimeout(() => suchen(e.target.value), 250);
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape") sucheSchliessen(); });
document.addEventListener("click", (e) => { if (!e.target.closest(".suche-rahmen")) sucheSchliessen(); });

document.addEventListener("submit", (e) => {
  const frage = e.target.closest('[data-form="live-frage"]');
  if (frage) {
    e.preventDefault();
    LIVE.frageStellen(frage.dataset.modul, frage.dataset.id, frage.elements.frage.value);
    return;
  }
});

// ---------- Eigene Dateien hochladen (POST /api/upload, siehe server/uploads.py) ----------

const UPLOAD_TYPEN = ".pdf,.txt,.md,.csv,.tex,.rtf,.doc,.docx,.ppt,.pptx,.xls,.xlsx,.odt,.odp,.ods,"
  + ".pages,.key,.numbers,.png,.jpg,.jpeg,.gif,.heic,.zip";

// dateien: File-Objekte (Browser, Ziehen und Ablegen) oder Pfade aus dem nativen Dialog der App
LIVE.hochladen = async function (modulId, dateien, art = "material") {
  const d = MODUL_DETAILS[modulId];
  if (!d?.live || !dateien.length) return;
  const name = (x) => (typeof x === "string" ? x.split("/").pop() : x.name);
  zeigeToast(dateien.length === 1 ? `${name(dateien[0])} wird hinzugefügt …` : `${dateien.length} Dateien werden hinzugefügt …`);
  try {
    let r;
    if (typeof dateien[0] === "string") {
      r = await api("/api/upload/paths", { method: "POST", body: { course: d.kurs, paths: dateien, art } });
    } else {
      const form = new FormData();
      form.append("course", d.kurs);
      form.append("art", art);
      for (const datei of dateien) form.append("files", datei, datei.name);
      const antwort = await fetch("/api/upload", { method: "POST", headers: { "x-app-token": LIVE.token }, body: form });
      r = await antwort.json().catch(() => ({}));
      if (!antwort.ok) throw new Error(r.detail || `Fehler ${antwort.status}`);
    }
    await LIVE.laden();
    route();
    const abgelehnt = r.errors.length ? ` · ${r.errors.length} abgelehnt (${r.errors[0]})` : "";
    const ordner = art === "zusammenfassung" ? "Eigene Zusammenfassungen" : "Eigene Dateien";
    zeigeToast(`${r.saved.length} ${r.saved.length === 1 ? "Datei" : "Dateien"} unter „${ordner}“ hinzugefügt${abgelehnt}`);
  } catch (fehler) {
    zeigeToast(`Hinzufügen fehlgeschlagen: ${fehler.message}`);
  }
};

function dateiAuswahl(modulId, art = "material") {
  // App-Fenster: nativer macOS-Dialog über pywebview (main.py, Bridge.pick_files)
  if (window.pywebview?.api?.pick_files) {
    window.pywebview.api.pick_files()
      .then((pfade) => LIVE.hochladen(modulId, pfade || [], art))
      .catch((f) => zeigeToast(`Dateiauswahl fehlgeschlagen: ${f.message || f}`));
    return;
  }
  // Browser: Dateifeld; im Dokument verankert, sonst verliert WebKit es teils vor dem „change“
  const eingabe = document.createElement("input");
  eingabe.type = "file";
  eingabe.multiple = true;
  eingabe.accept = UPLOAD_TYPEN;
  eingabe.hidden = true;
  document.body.append(eingabe);
  eingabe.addEventListener("change", () => {
    LIVE.hochladen(modulId, [...eingabe.files], art);
    eingabe.remove();
  });
  eingabe.click();
}

// Ziehen und Ablegen: Auf einer Modulseite landen Dateien in diesem Kurs, sonst in einem Baustein mit ablage
// (Eingang), wenn eingeschaltet. Sonst nur abfangen,
// denn WebKit würde eine abgelegte Datei sonst anstelle der App im Fenster öffnen.
const zieltDatei = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
document.addEventListener("dragover", (e) => {
  if (!zieltDatei(e)) return;
  e.preventDefault();
  const r = aktuelleRoute();
  const imModul = LIVE.aktiv && r.modul && MODUL_DETAILS[r.modul]?.live;
  const ablage = LIVE.aktiv && !imModul ? FEATURES.ablage(r) : null;
  // Hinweisfeld über dem Inhalt (CSS body.ablegen::after mit data-ablage als Text)
  document.body.dataset.ablage = imModul ? `Hier ablegen: kommt in „${MODUL_DETAILS[r.modul].kurs}“ unter „Eigene Dateien“`
    : ablage ? ablage.text || "Hier ablegen" : "";
  document.body.classList.toggle("ablegen", Boolean(imModul || ablage));
});
document.addEventListener("dragleave", (e) => { if (!e.relatedTarget) document.body.classList.remove("ablegen"); });
document.addEventListener("dragend", () => document.body.classList.remove("ablegen"));
document.addEventListener("drop", (e) => {
  if (!zieltDatei(e)) return;
  e.preventDefault();
  document.body.classList.remove("ablegen");
  const r = aktuelleRoute();
  const ablage = LIVE.aktiv ? FEATURES.ablage(r) : null; // z. B. Eingang: KI sortiert ein
  if (LIVE.aktiv && r.modul && MODUL_DETAILS[r.modul]?.live) LIVE.hochladen(r.modul, [...e.dataTransfer.files]);
  else if (ablage) ablage.ablegen([...e.dataTransfer.files], r);
  else zeigeToast("Zum Hinzufügen erst ein Modul öffnen");
});

// ---------- Automatisch neu laden ----------
// Ergebnisse, die außerhalb von StudyHub entstehen (z. B. Markdown-Fassungen und Suchindex aus dem
// Hintergrund), erscheinen ohne Neustart: beim
// Zurückwechseln ins Fenster und alle 30 Sekunden. Gezeichnet wird nur, wenn sich etwas geändert hat,
// und nie während einer Lernrunde, eines Gesprächs, einer KI-Aktion oder in Formularen.

const NEULADEN_ABSTAND = 4000; // ms, Mindestabstand zwischen zwei Abfragen
let zuletztGeladen = Date.now();

const datenStand = () => JSON.stringify([
  LIVE.sync?.vpn, LIVE.sync?.vpn_zeitraum, LIVE.abgleichFehlgeschlagen(),
  DATEN.semester.flatMap((s) => s.module.map((m) => [m.id, m.fortschritt, m.info, m.zeile, m.neu])),
  Object.entries(MODUL_DETAILS).map(([id, d]) => [id, d.themen, d.features?.cards?.gesamt,
    d.dokumente?.reduce((n, g) => n + g.dateien.length, 0)]),
]);

function ruhig() {
  if (!LIVE.aktiv || LIVE.laedt || document.hidden || $("#sync-knopf")?.disabled) return false;
  const r = aktuelleRoute();
  if (r.seite && r.seite !== "start") return false; // Kurse, Einstellungen, Einrichtung: Eingaben nicht verwerfen
  if (r.tab === "karteikarten") return false; // Lernrunde nicht stören
  const feld = document.activeElement;
  return !(feld?.matches("input, textarea, [contenteditable]") && (feld.value || feld.textContent));
}

async function stillNeuLaden() {
  if (!ruhig() || Date.now() - zuletztGeladen < NEULADEN_ABSTAND) return;
  zuletztGeladen = Date.now();
  const vorher = datenStand();
  try {
    await LIVE.laden();
  } catch {
    return; // Server kurz nicht erreichbar: beim nächsten Mal wieder versuchen
  }
  if (datenStand() !== vorher && ruhig()) {
    neuZeichnen();
    zeigeToast("Neue Ergebnisse geladen");
  }
}

window.addEventListener("focus", stillNeuLaden);
document.addEventListener("visibilitychange", () => { if (!document.hidden) stillNeuLaden(); });
setInterval(stillNeuLaden, 30000);
