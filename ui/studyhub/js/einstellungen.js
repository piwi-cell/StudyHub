// =====================================================
// StudyHub – Seiten „Kurse“ und „Einstellungen“
//
// Kurse und Einstellungen der App im StudyHub-Design.
// Sie sprechen dieselben Endpunkte an wie ui/app.js:
//   /api/courses (Kurse an/aus, umbenennen), /api/settings, /api/account, /api/ai/providers,
//   /api/telegram/connect|test|disconnect, /api/ecoreps (Kurse, Kursliste aus dem Konto, Anmeldung, Abgleich einzeln/alle, Lösungen),
//   /api/features (Bausteine ein/aus, Startpakete)
// Ohne laufende App (kein Token) zeigen sie nur einen Hinweis.
// Zugangsdaten und API-Keys gehen nur an den lokalen Server (der legt sie im Schlüsselbund ab)
// und werden nie angezeigt.
// =====================================================

const EINSTELLUNGEN = {
  settings: null, // Antwort von /api/settings
  providers: null, // Antwort von /api/ai/providers
  kurse: null, // Antwort von /api/courses
  laedt: false,
  busy: "", // gerade laufende Aktion, z. B. "account"
  umbenennen: null, // Kurs-Titel, der gerade umbenannt wird
  ecoreps: null, // Antwort von /api/ecoreps
  bausteine: null, // Liste aus /api/features (Katalog)
  protokoll: null, // Zeilen aus /api/log
  zumProtokoll: false, // einmal zum Protokoll springen (Knopf auf der Startseite)
};

const KI_NAMEN = { "claude-abo": "Claude (Abo)", claude: "Claude (API-Key)", openai: "ChatGPT", gemini: "Gemini", gemma: "Gemma" };

// „&amp;“ → „&“ usw. (Kurstitel stehen maskiert in HTML-Attributen)
function entschluesseln(text) {
  const el = document.createElement("textarea");
  el.innerHTML = text;
  return el.value;
}

async function einstellungenLaden() {
  if (EINSTELLUNGEN.laedt) return;
  EINSTELLUNGEN.laedt = true;
  try {
    const [settings, providers, kurse, nutzung, ecoreps, katalog, log] = await Promise.all([api("/api/settings"), api("/api/ai/providers"),
      api("/api/courses"), api("/api/ai/usage").catch(() => null), api("/api/ecoreps").catch(() => null),
      api("/api/features").catch(() => null), api("/api/log").catch(() => null)]);
    EINSTELLUNGEN.protokoll = log?.lines || null;
    Object.assign(EINSTELLUNGEN, { settings, providers, kurse, nutzung, ecoreps, bausteine: katalog?.features || null, fehler: null });
    if (ecoreps?.laeuft) ecorepsBeobachten();
  } catch (fehler) {
    EINSTELLUNGEN.fehler = fehler.message; // nicht endlos neu versuchen
  }
  EINSTELLUNGEN.laedt = false;
  neuZeichnen();
  zumProtokollSpringen();
}

// Protokoll der letzten Ereignisse, neueste zuerst; Fehlerzeilen hervorgehoben
const PROTOKOLL_FEHLER = /fehler|fehlgeschlagen|abgelehnt|nicht erreichbar|nicht kopiert|nicht aktualisiert|traceback|error/i;

function protokollKarte() {
  const zeilen = EINSTELLUNGEN.protokoll;
  if (!zeilen) return "";
  const liste = zeilen.slice().reverse()
    .map((z) => `<span${PROTOKOLL_FEHLER.test(z) ? ' class="protokoll-fehler"' : ""}>${esc(z)}</span>`).join("\n");
  return karte("Protokoll", "dokument", `
    <details class="protokoll"><summary>Letzte Ereignisse anzeigen</summary>
      ${zeilen.length ? `<pre>${liste}</pre>` : '<p class="klein">Noch keine Einträge.</p>'}
    </details>`, "Was Abgleich und Hintergrundaufgaben zuletzt gemeldet haben, neueste Einträge oben.");
}

function zumProtokollSpringen() {
  const el = EINSTELLUNGEN.zumProtokoll && document.querySelector("details.protokoll");
  if (!el) return;
  EINSTELLUNGEN.zumProtokoll = false;
  el.open = true;
  setTimeout(() => el.scrollIntoView({ block: "center" }), 0); // nach dem Verteilen der Spalten
}

EINSTELLUNGEN.protokollZeigen = function () {
  EINSTELLUNGEN.zumProtokoll = true;
  EINSTELLUNGEN.settings = null; // frisch laden, sonst fehlt der letzte Fehler
  location.hash = "#/einstellungen";
};

// Gemeinsamer Rahmen: ohne App ein Hinweis, beim ersten Öffnen kurz „Lade …“
function rahmen(titel, unterzeile, inhalt) {
  if (!LIVE.token) {
    return `
      <header class="modul-kopf"><div><h1>${titel}</h1></div></header>
      <div class="platzhalter glas">
        <div class="platzhalter-icon">${icon("einstellungen", 28)}</div>
        <h2>Nur in der App</h2>
        <p>Diese Seite braucht die laufende App. Öffne dazu StudyHub.app.</p>
      </div>`;
  }
  if (EINSTELLUNGEN.fehler) {
    return `<header class="modul-kopf"><div><h1>${titel}</h1></div></header>
      <div class="platzhalter glas"><h2>Konnte nicht geladen werden</h2><p>${esc(EINSTELLUNGEN.fehler)}</p>
      <button class="knopf-hell" data-aktion="live-e-neu">Nochmal versuchen</button></div>`;
  }
  if (!EINSTELLUNGEN.settings) {
    einstellungenLaden();
    return `<header class="modul-kopf"><div><h1>${titel}</h1></div></header>
      <div class="schimmer"><span></span><span></span><span></span></div>`;
  }
  return `
    <header class="modul-kopf mit-aura">
      <div class="aura aura-klein" aria-hidden="true"></div>
      <div><p class="eyebrow">${EINSTELLUNGEN.settings.demo ? "Demo-Modus" : "StudyHub"}</p><h1>${titel}</h1>
      <p class="klein">${unterzeile}</p></div>
    </header>
    ${inhalt()}`;
}

const karte = (titel, iconName, inhalt, unter = "") => `
  <section class="einst-karte glas">
    <div class="einst-kopf"><h2>${icon(iconName, 20)} ${titel}</h2>${unter ? `<p class="klein">${unter}</p>` : ""}</div>
    ${inhalt}
  </section>`;

const zeile = (titel, unter, rechts) => `
  <div class="einst-zeile">
    <div class="einst-text"><span class="einst-titel">${titel}</span>${unter ? `<span class="klein">${unter}</span>` : ""}</div>
    <div class="einst-rechts">${rechts}</div>
  </div>`;

const schalter = (name, an, beschriftung, gesperrt = false) => `
  <label class="schalter ${gesperrt ? "gesperrt" : ""}">
    <input type="checkbox" data-einst="${name}" ${an ? "checked" : ""} ${gesperrt ? "disabled" : ""}>
    <span class="schalter-bahn" aria-hidden="true"></span><span class="sr-only">${beschriftung}</span>
  </label>`;

const auswahl = (name, aktuell, optionen) => `
  <div class="segment" role="group">${Object.entries(optionen).map(([wert, text]) => `
    <button class="segment-knopf" data-aktion="live-e-setzen" data-name="${name}" data-wert="${wert}" data-fokus="e-${name}-${wert}"
      aria-pressed="${String(aktuell) === wert}">${text}</button>`).join("")}</div>`;

const geheim = (name, gespeichert, platzhalter) => `
  <form class="einst-form" data-form="einst-geheim" data-name="${name}">
    <input class="tutor-feld" type="password" name="wert" autocomplete="off" placeholder="${gespeichert ? "Gespeichert ✓ – zum Ändern neu eingeben" : platzhalter}">
    <button class="knopf-hell">Speichern</button>
  </form>`;

// Geschätzte Kosten in US-Dollar, z. B. „0,84 $“ oder „unter 0,01 $“
const dollar = (betrag) => betrag > 0 && betrag < 0.01 ? "unter 0,01 $"
  : `${betrag.toLocaleString("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} $`;

// ---------- Bausteine (Katalog) ----------

function bausteineKarte() {
  const liste = EINSTELLUNGEN.bausteine;
  if (!liste) return "";
  const zeilen = liste.map((b) => zeile(
    esc(b.name),
    esc(b.description) + (b.missing.length ? ` · Auf diesem Gerät nicht verfügbar (${esc(b.missing.join(", "))})` : ""),
    schalter(`baustein:${b.id}`, b.enabled, `${esc(b.name)} einschalten`, b.missing.length > 0 && !b.enabled),
  )).join("");
  return karte("Bausteine", "uebersicht", zeilen || '<p class="klein">Noch keine Bausteine vorhanden.</p>',
    "StudyHub startet schlank. Schalte dazu, was du brauchst; ausgeschaltete Bausteine verschwinden aus der App, ihre Daten bleiben.");
}

// Nach einer Änderung: aktive Liste setzen und die App-Daten neu laden (Tabs, Seiten, Knöpfe der Bausteine)
async function bausteineUebernehmen(katalog) {
  EINSTELLUNGEN.bausteine = katalog.features;
  FEATURES.setzeAktive(katalog.features.filter((b) => b.active).map((b) => b.id));
  neuZeichnen();
  await LIVE.laden().catch(() => {});
  neuZeichnen();
}

const bereit = (ja, text = "bereit") => `<span class="status ${ja ? "status-erledigt" : "status-offen"}">${ja ? text : "nicht eingerichtet"}</span>`;

// ---------- Seite „Kurse“ ----------

EINSTELLUNGEN.seiteKurse = function () {
  return rahmen("Kurse", "Welche ILIAS-Kurse StudyHub abgleicht und wie sie heißen.", () => {
    const { kurse } = EINSTELLUNGEN;
    const liste = kurse.courses.map((k) => {
      const umbenennen = EINSTELLUNGEN.umbenennen === k.title;
      return `
        <li class="einst-zeile">
          <div class="einst-text">
            <span class="einst-titel">${esc(k.group ? k.name.replace(/\/Übungsgruppe$/, "") : k.name)}${k.group ? ' <span class="mini">Übungsgruppe</span>' : ""}</span>
            <span class="klein">${esc(k.title)}${k.files != null ? ` · ${anzahl(k.files, "Datei", "Dateien")}` : ""}</span>
            ${umbenennen ? `
              <form class="einst-form" data-form="einst-umbenennen" data-titel="${esc(k.title)}">
                <input class="tutor-feld" name="wert" value="${esc(k.name)}" aria-label="Neuer Name">
                <button class="knopf-hell">Umbenennen</button>
              </form>` : ""}
          </div>
          <div class="einst-rechts">
            <button class="icon-knopf klein-knopf" data-aktion="live-e-umbenennen" data-titel="${esc(k.title)}" aria-label="${esc(k.name)} umbenennen">${icon("notiz", 16)}</button>
            ${schalter(`kurs:${esc(k.title)}`, k.sync, `${esc(k.name)} abgleichen`)}
          </div>
        </li>`;
    }).join("");

    return `
      ${karte("Deine Kurse", "glossar", kurse.courses.length
        ? `<ul class="einst-liste">${liste}</ul>`
        : `<p>Noch keine Kurse. Melde dich unter Einstellungen › ILIAS-Zugang an, dann erscheinen hier deine Kurse.</p>`,
      `${kurse.courses.filter((k) => k.sync).length} von ${kurse.courses.length} werden abgeglichen`)}
      ${karte("Neue Kurse", "plus", zeile("Neue Kurse automatisch übernehmen", "z. B. zu Semesterbeginn", schalter("include_new", kurse.include_new, "Neue Kurse automatisch übernehmen")))}`;
  });
};

// ---------- Seite „Einstellungen“ ----------

EINSTELLUNGEN.seiteEinstellungen = function () {
  return rahmen("Einstellungen", "ILIAS-Zugang, Abgleich, KI und Weitergabe.", () => {
    const s = EINSTELLUNGEN.settings;
    const p = EINSTELLUNGEN.providers;
    const busy = (art) => EINSTELLUNGEN.busy === art;

    const zugang = karte("ILIAS-Zugang", "schloss", `
      ${zeile(s.uni_id ? `Angemeldet als <b>${esc(s.uni_id)}</b>` : "Noch nicht angemeldet", s.has_password ? "Passwort im Schlüsselbund gespeichert" : "", bereit(s.has_password, "verbunden"))}
      ${s.demo ? `<p class="klein">Im Demo-Modus wird ILIAS nicht abgefragt.</p>` : `
        <form class="einst-form einst-form-zugang" data-form="einst-zugang">
          <input class="tutor-feld" name="uni_id" autocomplete="username" placeholder="Uni-ID" value="${esc(s.uni_id || "")}" aria-label="Uni-ID">
          <input class="tutor-feld" name="passwort" type="password" autocomplete="current-password" placeholder="Passwort" aria-label="Passwort">
          <button class="pille" ${busy("account") ? "disabled" : ""}>${busy("account") ? "Prüfe bei ILIAS …" : "Anmelden"}</button>
        </form>`}
      ${s.demo ? "" : `<a class="link-leise" href="#/einrichtung">${s.uni_id && s.has_password ? "Einrichtung erneut durchlaufen (Kurse, Umfang, KI, Zielordner)" : "Einrichtung Schritt für Schritt (Anmelden, Kurse, erster Abgleich)"}</a>`}`,
    "Deine Uni-ID und dein Passwort bleiben auf diesem Mac (Schlüsselbund).");

    const abgleich = karte("Abgleich", "sync", `
      <form class="einst-form" data-form="einst-ordner">
        <input class="tutor-feld" name="wert" value="${esc(s.target_dir || "")}" placeholder="Zielordner, z. B. ~/Documents/ILIAS" aria-label="Zielordner">
        <button class="knopf-hell">Speichern</button>
      </form>
      <div class="einst-chips">${s.folder_suggestions.map((f) => `
        <button class="chip chip-klein" data-aktion="live-e-ordner" data-pfad="${esc(f.path)}" title="${esc(f.hint)}">${esc(f.label)}</button>`).join("")}</div>
      ${zeile("Wie oft", "", auswahl("interval", s.interval, { 30: "alle 30 Min.", 60: "stündlich" }))}
      ${zeile("Automatisch im Hintergrund", s.demo ? "im Demo-Modus nicht verfügbar" : "auch wenn die App zu ist", schalter("schedule_active", s.schedule_active, "Automatisch abgleichen", s.demo))}`,
    "Wohin die Dateien aus ILIAS kopiert werden.");

    const vpn = !s.vpn_client ? "" : karte("Uni-VPN", "sync", `
      ${s.vpn_fehler && !LIVE.vpnSteht ? `<p class="klein" role="status"><b>${esc(s.vpn_fehler)}</b></p>` : ""}
      ${zeile("Automatisch verbinden", "wenn ILIAS beim Abgleich nur mit VPN erreichbar ist; die Verbindung bleibt danach bestehen",
        schalter("vpn_auto", s.vpn_auto, "Uni-VPN automatisch verbinden"))}
      ${LIVE.vpnSteht
        ? zeile("Verbindung", "trennen kannst du im Cisco-Client", `<span class="vpn-marke">Verbunden</span>`)
        : zeile("Jetzt verbinden", "schließt vorher das Fenster des Cisco-Clients",
          `<button class="knopf-hell" data-aktion="live-e-vpn" ${busy("vpn") ? "disabled" : ""}>${busy("vpn") ? "Verbinde …" : "Verbinden"}</button>`)}
      ${zeile("Eigenes VPN-Passwort", s.has_vpn_password ? "wird statt des ILIAS-Passworts benutzt" : "nur nötig, wenn du bei der Uni ein WLAN-/VPN-Passwort gesetzt hast",
        s.has_vpn_password ? `<button class="knopf-hell" data-aktion="live-e-vpn-passwort-weg">Entfernen</button>` : "")}
      ${geheim("vpn_password", s.has_vpn_password, "WLAN-/VPN-Passwort")}`,
    "Verbindet über den Cisco Secure Client mit deiner Uni-ID (Gruppe WebVPN-Split, nur Uni-Verkehr). Lehnt die Uni die Anmeldung ab, schaltet sich die Automatik aus, damit dein Konto nicht gesperrt wird.");

    const modelle = (anbieter) => Object.fromEntries(Object.entries(p[anbieter].models || {}).map(([id, name]) => [id, name.split(" (")[0]]));
    const claudeModelle = auswahl("claude_model", s.claude_model, modelle("claude")); // gilt für Abo und API-Key
    // Nur der gewählte Anbieter ist aufgeklappt, die übrigen zeigen eine Zeile mit ihrem Stand
    const kiAnbieter = (id, fertig, inhalt) => `
      <details class="einst-unter ki-anbieter${s.ai_provider === id ? " gewaehlt" : ""}" ${s.ai_provider === id ? "open" : ""}>
        <summary><span class="einst-titel">${KI_NAMEN[id]}</span>${bereit(fertig)}</summary>${inhalt}</details>`;
    const ki = karte("KI", "funken", `
      ${zeile("Anbieter", "für Zusammenfassungen, Karteikarten und Lernseiten", auswahl("ai_provider", s.ai_provider, KI_NAMEN))}
      ${claudeDesktopHilfe(s, EINSTELLUNGEN.claudeZeigen)}
      ${kiAnbieter("claude-abo", p["claude-abo"].ready, `${claudeAboZeile(p["claude-abo"], "Anmeldung")}
        ${s.ai_provider === "claude" ? "" : claudeModelle}`)}
      ${kiAnbieter("claude", p.claude.ready, `${p.claude.ready ? "" : '<p class="klein">API-Key von console.anthropic.com</p>'}
        ${s.ai_provider === "claude" ? claudeModelle : ""}
        ${geheim("api_key", s.has_api_key, "Anthropic-API-Key")}`)}
      ${kiAnbieter("openai", p.openai.ready, `${p.openai.ready ? "" : '<p class="klein">API-Key von platform.openai.com</p>'}
        ${auswahl("openai_model", s.openai_model, modelle("openai"))}
        ${geheim("openai_key", s.has_openai_key, "OpenAI-API-Key")}`)}
      ${kiAnbieter("gemini", p.gemini.ready, `${p.gemini.ready ? "" : '<p class="klein">API-Key von aistudio.google.com</p>'}
        ${auswahl("gemini_model", s.gemini_model, modelle("gemini"))}
        ${geheim("google_key", s.has_google_key, "Google-AI-API-Key")}`)}
      ${kiAnbieter("gemma", p.gemma.local || p.gemma.api, `
        ${zeile("Auf dem Mac", p.gemma.ollama ? `Modell ${esc(p.gemma.model)}` : "Ollama-App von ollama.com/download installieren und starten", bereit(p.gemma.local))}
        ${zeile("Über die Gemini API", p.gemma.local ? "wird genutzt, wenn Ollama nicht läuft" : "mit demselben Google-AI-API-Key wie Gemini, im kostenlosen Kontingent", bereit(p.gemma.api))}
        ${auswahl("gemma_api_model", s.gemma_api_model, modelle("gemma"))}`)}
      ${zeile("Markdown für KI-Werkzeuge", "jedes Dokument zusätzlich als schlanke Textfassung, auch für andere KI-Programme",
        `<button class="knopf-hell" data-aktion="live-e-markdown">Ordner öffnen</button>`)}
      ${kostenZeile()}`,
    "Mit dem Claude-Abo entstehen keine Kosten pro Anfrage, es zählt dein Abo-Kontingent. Mit API-Keys entstehen Kosten pro Nutzung beim Anbieter. Gemma läuft kostenlos auf dem Mac oder im kostenlosen Kontingent von Google AI Studio.");

    const weitergabe = karte("Weitergabe", "senden", `
      ${zeile("Telegram", s.telegram ? "Zusammenfassungen und Karten aufs Handy" : "Bot bei @BotFather anlegen, Token hier einfügen",
        s.telegram ? `<button class="knopf-hell" data-aktion="live-e-telegram-test">Test</button> <button class="knopf-hell" data-aktion="live-e-telegram-aus">Trennen</button>` : bereit(false))}
      ${s.telegram ? "" : `
        <form class="einst-form" data-form="einst-telegram">
          <input class="tutor-feld" name="wert" type="password" autocomplete="off" placeholder="Bot-Token, z. B. 123456789:ABC…" aria-label="Telegram-Bot-Token">
          <button class="knopf-hell" ${busy("telegram") ? "disabled" : ""}>${busy("telegram") ? "Schreib deinem Bot in Telegram …" : "Verbinden"}</button>
        </form>`}
      ${zeile("reMarkable", s.remarkable.usb ? "per USB verbunden" : s.remarkable.app ? "über die reMarkable-App" : "Tablet per USB anschließen oder reMarkable-App installieren", bereit(s.remarkable.usb || s.remarkable.app, "bereit"))}
      ${s.goodnotes_available
        ? zeile("GoodNotes", "einzelne PDFs und Zusammenfassungen im Thema unter „an GoodNotes“; hier zusätzlich jede neue PDF aus ILIAS automatisch",
          schalter("goodnotes", s.goodnotes, "Neue PDFs automatisch an GoodNotes"))
        : zeile("GoodNotes", "GoodNotes für Mac nicht gefunden: aus dem App Store installieren (ab macOS 15.7), dann StudyHub neu öffnen. Ohne Mac-App: Zielordner in iCloud Drive legen und in GoodNotes über „Importieren“ holen",
          bereit(false))}`);

    const darstellung = karte("Darstellung", "einstellungen", `
      ${zeile("Erscheinungsbild", "„Wie macOS“ folgt der Systemeinstellung", auswahl("theme", s.theme || "system", { system: "Wie macOS", hell: "Hell", dunkel: "Dunkel" }))}
      ${zeile("Oberfläche", "„Nur Menüleiste“: Symbol oben rechts mit Abgleich und Ordner, kein Fenster; StudyHub selbst öffnet dann im Browser. Gilt ab dem nächsten Start",
        auswahl("oberflaeche", s.oberflaeche || "fenster", { fenster: "Fenster", menueleiste: "Nur Menüleiste" }))}`);

    const info = karte("Über die App", "logo", `
      ${zeile("Version", esc(s.version), "")}
      ${s.build_id ? zeile("Build-Kennung", esc(s.build_id), "") : ""}
      <div data-update-view="settings">${typeof UPDATES !== "undefined" ? UPDATES.view(true) : ""}</div>
      ${zeile("Programmordner", esc(s.code_dir), "")}
      ${zeile("Datenordner", esc(s.data_dir), "")}
      ${zeile("Startguide", "Kurse einrichten, mit Unterlagen lernen und Klausuren üben",
        '<button class="knopf-hell" data-tour-start>Startguide öffnen</button>')}`);

    return `<div class="einst-raster">${zugang}${abgleich}${vpn}${bausteineKarte()}${ecorepsKarte()}${ki}${LERNKONTEXT.karte()}${weitergabe}${importKarte()}${darstellung}${info}${protokollKarte()}</div>`;
  });
};

// Eigene Downloads (Ordner oder ZIP, z. B. selbst geladene ecoreps-Kapitel und -Videos) in einen Kurs übernehmen
function importKarte() {
  const kurse = (EINSTELLUNGEN.kurse?.courses || []).map((k) => `<option value="${esc(k.name)}">`).join("");
  const nativ = Boolean(window.pywebview?.api?.pick_folder);
  const laeuft = EINSTELLUNGEN.busy === "import";
  const r = EINSTELLUNGEN.importErgebnis;
  const ergebnis = !r ? "" : `<p class="klein">Übernommen nach ${esc(r.ordner)}: ${anzahl(r.dokumente, "Unterlage", "Unterlagen")}`
    + (r.videos ? `, ${anzahl(r.videos, "Video", "Videos")} (im Zielordner unter Videos)` : "")
    + (r.vorhanden ? `, ${r.vorhanden} schon vorhanden` : "")
    + (r.fehler.length ? `. Übersprungen: ${r.fehler.slice(0, 3).map(esc).join("; ")}${r.fehler.length > 3 ? ` und ${r.fehler.length - 3} weitere` : ""}` : "")
    + "</p>";
  return karte("Eigene Downloads importieren", "plus", `
    <form class="einst-form" data-form="einst-import">
      <input class="tutor-feld" name="kurs" list="import-kurse" placeholder="Kursordner" aria-label="Kursordner" value="${esc(EINSTELLUNGEN.importKurs || "")}">
      <datalist id="import-kurse">${kurse}</datalist>
      <input class="tutor-feld" name="wert" placeholder="Ordner oder ZIP, z. B. ~/Downloads/ecoreps-FIMA" aria-label="Ordner oder ZIP" value="${esc(EINSTELLUNGEN.importPfad || "")}">
    </form>
    <div class="einst-chips">
      ${nativ ? `<button class="knopf-hell" data-aktion="live-e-import-ordner">Ordner wählen …</button>
      <button class="knopf-hell" data-aktion="live-e-import-zip">ZIP wählen …</button>` : ""}
      <button class="pille" data-aktion="live-e-import" ${laeuft ? "disabled" : ""}>${laeuft ? "Importiere …" : "Importieren"}</button>
    </div>
    ${ergebnis}`,
  "Ganzer Ordner oder ZIP, die Gliederung bleibt: Unterlagen unter Kursordner/Eigene Dateien/‹Name›, Videos im Zielordner unter Kursordner/Videos/‹Name›. Erneut importieren überspringt Vorhandenes.");
}

async function importStarten() {
  const form = document.querySelector('[data-form="einst-import"]');
  const kurs = form.elements.kurs.value.trim(), pfad = form.elements.wert.value.trim();
  Object.assign(EINSTELLUNGEN, { importKurs: kurs, importPfad: pfad });
  if (!kurs || !pfad) return zeigeToast("Bitte Kursordner und Ordner bzw. ZIP angeben");
  EINSTELLUNGEN.busy = "import";
  neuZeichnen();
  try {
    EINSTELLUNGEN.importErgebnis = await api("/api/import/takeout", { method: "POST", body: { course: kurs, path: pfad } });
    zeigeToast("Import fertig");
    await LIVE.laden().catch(() => {});
  } catch (fehler) {
    zeigeToast(fehler.message);
  }
  EINSTELLUNGEN.busy = "";
  neuZeichnen();
}

const gb = (b) => (b >= 1e9 ? (b / 1e9).toFixed(1).replace(".", ",") + " GB" : Math.max(1, Math.round(b / 1e6)) + " MB");

// Link von der ecoreps-Karte in das Fach; ist der Baustein aus, gibt es dort noch nichts zu sehen
function ecorepsImFach(ordner) {
  const m = alleModule().find((x) => x.kurs === ordner);
  return m && FEATURES.eingeschaltet("ecoreps") ? `<a class="knopf-hell" href="#/modul/${m.id}/ecoreps">Im Fach öffnen</a>` : "";
}

// ecoreps als Quelle: Kapitel als saubere PDFs unter <Kurs>/ecoreps/ (server/ecoreps/)
function ecorepsKarte() {
  const e = EINSTELLUNGEN.ecoreps;
  if (!e) return "";
  const a = e.aufgabe || {};
  const laeuft = e.laeuft;
  let stand = "";
  const anmeldung = laeuft && a.aufgabe === "anmeldung"; // Stand steht dann oben, direkt am Knopf
  if (laeuft) stand = ""; // Fortschritt und „Anhalten“ stehen beim Kurs, direkt am Knopf
  else if (a.fehler) stand = `<span class="chat-fehler">${esc(a.fehler)}</span>`;
  else if (a.aufgabe === "abgleich" && a.ergebnis) {
    const r = a.ergebnis;
    stand = `Fertig${r.kurse !== undefined ? ` (${anzahl(r.kurse, "Kurs", "Kurse")})` : ""}: ${anzahl(r.neu.length, "PDF", "PDFs")} neu oder geändert, ${r.unveraendert} unverändert`
      + (r.abgeschrieben ? `, ${anzahl(r.abgeschrieben, "Bild", "Bilder")} abgeschrieben` : "")
      + (r.videos?.length ? `, ${anzahl(r.videos.length, "Video", "Videos")} geladen` : "")
      + (r.fehler.length ? `, ${r.fehler.length} mit Fehler (siehe Protokoll)` : "");
  } else if (a.aufgabe === "paket-export" && a.ergebnis) {
    stand = `Paket geschrieben: ${esc(a.ergebnis.datei)} (${anzahl(a.ergebnis.dateien, "Datei", "Dateien")}, ${gb(a.ergebnis.bytes)})`;
  } else if (a.aufgabe === "paket-import" && a.ergebnis) {
    const r = a.ergebnis;
    stand = `Eingelesen: ${anzahl(r.neu, "Datei", "Dateien")} neu, ${r.vorhanden} schon vorhanden`
      + (r.ohne_videos ? "; Videos übersprungen, erst einen Zielordner wählen und erneut einlesen" : "")
      + (r.fehler.length ? `. Fehler: ${r.fehler.slice(0, 3).map(esc).join("; ")}${r.fehler.length > 3 ? ` und ${r.fehler.length - 3} weitere` : ""}` : "");
  } else if (a.aufgabe === "kursliste" && a.ergebnis) stand = `${anzahl(a.ergebnis.kurse, "Kurs", "Kurse")} in deinem ecoreps-Konto gefunden`;
  else if (a.aufgabe === "anmeldung" && a.ergebnis) stand = "Angemeldet";
  const gesperrt = e.demo || laeuft ? "disabled" : "";
  const paketLaeuft = laeuft && /^paket-/.test(a.aufgabe || "");
  const paketStand = paketLaeuft
    ? `<b>${a.aufgabe === "paket-export" ? "Sichere" : "Lese ein"}${a.fortschritt ? ` ${a.fortschritt.fertig} von ${a.fortschritt.gesamt}: ${esc(a.fortschritt.kapitel)}` : " …"}</b>`
    : "";
  const nativ = Boolean(window.pywebview?.api?.pick_folder);
  const kurse = e.kurse.map((k) => {
    const letzter = k.letzter ? `zuletzt ${new Date(k.letzter.zeit * 1000).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" })}, ${k.letzter.kapitel} Kapitel` : "noch nicht abgeglichen";
    const videos = k.videos?.anzahl ? ` · ${anzahl(k.videos.anzahl, "Video", "Videos")} (${gb(k.videos.bytes)})` : "";
    const bereiche = e.einstellungen.videos ? (k.bereiche || []).map((b) => zeile(`Videos: ${esc(b.titel)}`, "",
      schalter(`eco-video:${encodeURIComponent(k.slug)}:${encodeURIComponent(b.titel)}`, b.videos, `Videos aus ${esc(b.titel)} laden`))).join("") : "";
    const aktiv = laeuft && a.aufgabe === "abgleich" && a.kurs === k.slug;
    const kursNr = aktiv && a.fortschritt?.kurse ? `<br><b>Kurs ${a.fortschritt.kurs_nr} von ${a.fortschritt.kurse}</b>` : "";
    const fortschritt = !aktiv ? "" : kursNr + (a.fortschritt?.gesamt
      ? `<br><b>Kapitel ${a.fortschritt.fertig} von ${a.fortschritt.gesamt}</b>: ${esc(a.fortschritt.kapitel)}`
      : "<br><b>Verbinde mit ecoreps …</b>");
    const knoepfe = aktiv
      ? `<button class="knopf-hell" data-aktion="live-e-eco-stopp">Anhalten</button>`
      : `${k.letzter || k.videos?.anzahl ? ecorepsImFach(k.ordner) : ""}
      <button class="knopf-hell" data-aktion="live-e-eco-abgleich" data-kurs="${esc(k.slug)}" ${gesperrt}>Abgleichen</button>
      <button class="knopf-hell" data-aktion="live-e-eco-pdf" data-kurs="${esc(k.slug)}" ${gesperrt}
        title="Einmal ohne Videodownloads und neue KI-Abschriften">Nur PDFs</button>
      <button class="knopf-hell" data-aktion="live-e-eco-entfernen" data-kurs="${esc(k.slug)}" ${laeuft ? "disabled" : ""}>Entfernen</button>`;
    return zeile(esc(k.slug), `→ ${esc(k.ordner)}/ecoreps · ${letzter}${videos}${fortschritt}`, knoepfe) + bereiche;
  }).join("");
  // StudyHub lädt nichts von selbst: nach der Anmeldung sagen, was als Nächstes zu tun ist
  const verfuegbar = e.verfuegbar || [];
  const hinweis = e.angemeldet && !laeuft && (verfuegbar.length || !e.kurse.some((k) => k.letzter))
    ? "<b>Angemeldet.</b> StudyHub lädt nichts automatisch: Kurse unter „In deinem ecoreps-Konto“ übernehmen, dann je Kurs „Abgleichen“ klicken, ab zwei Kursen geht auch „Alle abgleichen“."
    : "";
  // Kurse aus dem ecoreps-Konto (/v2/profile/courses), die noch keinem Kursordner zugeordnet sind
  const kursNamen = (EINSTELLUNGEN.kurse?.courses || []).map((k) => k.name);
  const vorschlag = (titel) => {
    const t = titel.toLowerCase();
    return kursNamen.find((n) => n.toLowerCase() === t)
      || kursNamen.find((n) => n.toLowerCase().includes(t) || t.includes(n.toLowerCase())) || titel;
  };
  // ecoreps meldet manche Kurse als nicht gekauft, die trotzdem laden (Mac-Test 20.12.): übernehmen lassen, nur hinweisen
  const konto = verfuegbar.map((k) => `<form class="einst-form" data-form="einst-eco-kurs">
      <input type="hidden" name="kurs" value="${esc(k.slug)}">
      <span class="eco-konto-titel"><b>${esc(k.titel)}</b>${k.offen ? "" : ` <span class="klein">· Zugang laut ecoreps abgelaufen: nur Vorschau-Kapitel, erst auf ecoreps.de „Kurs reaktivieren“</span>`}</span>
      <input class="tutor-feld" name="ordner" list="eco-ordner" value="${esc(vorschlag(k.titel))}" aria-label="Kursordner für ${esc(k.titel)}">
      <button class="knopf-hell" ${gesperrt}>Übernehmen</button>
    </form>`).join("");
  const kontoBlock = e.demo ? "" : zeile("In deinem ecoreps-Konto",
    e.kursliste_zeit ? (verfuegbar.length ? "noch nicht zugeordnet; Kursordner prüfen und übernehmen" : "alle Kurse sind zugeordnet") : "nach der Anmeldung liest StudyHub hier deine Kurse",
    `<button class="knopf-hell" data-aktion="live-e-eco-kursliste" ${gesperrt || (e.angemeldet ? "" : "disabled")}>${a.aufgabe === "kursliste" && laeuft ? "Suche …" : "Kurse suchen"}</button>`) + konto;
  const alleLaeuft = laeuft && a.aufgabe === "abgleich" && Boolean(a.fortschritt?.kurse);
  const ordner = (EINSTELLUNGEN.kurse?.courses || []).map((k) => `<option value="${esc(k.name)}">`).join("");
  return karte("ecoreps", "dokument", `
    ${zeile("Anmeldung", e.demo ? "im Demo-Modus nicht verfügbar" : anmeldung ? `<b>${esc(a.fortschritt?.text || "Browserfenster öffnet sich …")}</b>` : e.angemeldet ? "angemeldet; läuft die Sitzung ab, hier neu anmelden" : "einmal im Browserfenster bei ecoreps anmelden",
      `${e.angemeldet ? bereit(true, "angemeldet") : ""} <button class="knopf-hell" data-aktion="live-e-eco-anmelden" ${anmeldung ? "" : gesperrt}>${anmeldung ? "Fenster zeigen" : "Anmelden"}</button>`)}
    ${hinweis ? `<p class="klein">${hinweis}</p>` : ""}
    ${kontoBlock}
    ${kurse || `<p class="klein">Noch kein Kurs zugeordnet. Kurse aus deinem ecoreps-Konto übernehmen oder unten eine Kursadresse eintragen.</p>`}
    ${e.kurse.length > 1 ? zeile("Alle Kurse", "nacheinander abgleichen; „Anhalten“ beendet den ganzen Lauf",
      alleLaeuft ? `<button class="knopf-hell" data-aktion="live-e-eco-stopp">Anhalten</button>`
        : `<button class="knopf-hell" data-aktion="live-e-eco-abgleich-alle" ${gesperrt}>Alle abgleichen</button>`) : ""}
    <form class="einst-form" data-form="einst-eco-kurs">
      <input class="tutor-feld" name="kurs" placeholder="Kursadresse, z. B. https://ecoreps.de/courses/course/fima" aria-label="ecoreps-Kursadresse">
      <input class="tutor-feld" name="ordner" list="eco-ordner" placeholder="Kursordner" aria-label="Kursordner">
      <datalist id="eco-ordner">${ordner}</datalist>
      <button class="knopf-hell">Hinzufügen</button>
    </form>
    <details class="einst-mehr"><summary>PDFs, Videos und Sicherung</summary>
    ${zeile("Lösungen im PDF", "", `<div class="segment" role="group">${Object.entries({ inline: "unter der Aufgabe", ende: "am Kapitelende" }).map(([wert, text]) => `
      <button class="segment-knopf" data-aktion="live-e-eco-loesungen" data-wert="${wert}" aria-pressed="${e.einstellungen.loesungen === wert}">${text}</button>`).join("")}</div>`)}
    ${zeile("Abschrift durch Claude", "schreibt jedes Bild einmal ab: Text im PDF durchsuchbar, Kapitel als Markdown für Chat, Suche und Projektpaket. Verbraucht Abo-Kontingent (FIMA: rund 1000 Bilder), Formeln können Abschreibfehler haben",
      schalter("eco-abschrift", e.einstellungen.abschrift, "Abschrift durch Claude"))}
    ${zeile("Videos herunterladen", "direkt im Zielordner unter Kursordner/ecoreps/Videos, gegliedert wie die PDFs; Videokarten im PDF und die Kursseite spielen dann das lokale Video. Gehen nie an GoodNotes oder reMarkable. Braucht viel Platz; Bereiche einzeln abwählbar",
      schalter("eco-videos", e.einstellungen.videos, "Videos herunterladen"))}
    ${e.einstellungen.videos ? zeile("Videoqualität", "gilt für neu geladene Videos; kleiner spart viel Platz, Folien bleiben ab 540p lesbar",
      `<div class="segment" role="group">${Object.entries({ 360: "360p", 540: "540p", 720: "720p", beste: "beste" }).map(([wert, text]) => `
      <button class="segment-knopf" data-aktion="live-e-eco-qualitaet" data-wert="${wert}" aria-pressed="${(e.einstellungen.videoqualitaet || "540") === wert}">${text}</button>`).join("")}</div>`) : ""}
    ${zeile("Videokarte im PDF öffnet", "Klick in Vorschau oder Browser, solange StudyHub läuft. Kursseite: Kursordner/ecoreps/Kursseite.html mit allen Kapiteln, Video aufgeklappt",
      `<div class="segment" role="group">${Object.entries({ kursseite: "Kursseite", studyhub: "StudyHub", video: "nur Video" }).map(([wert, text]) => `
      <button class="segment-knopf" data-aktion="live-e-eco-videolink" data-wert="${wert}" aria-pressed="${(e.einstellungen.videolink || "kursseite") === wert}">${text}</button>`).join("")}</div>`)}
    ${zeile("Paket sichern", paketStand || "ganzer ecoreps-Bestand (Rohdaten, PDFs, Original-Videos) als eine ZIP-Datei, ohne Anmeldedaten. Nur zur eigenen Sicherung: die Inhalte gehören ecoreps und den Dozenten, nicht weitergeben",
      paketLaeuft ? `<button class="knopf-hell" data-aktion="live-e-eco-stopp">Anhalten</button>`
        : `<button class="knopf-hell" data-aktion="live-e-eco-paket-export" data-videos="1" ${gesperrt || (e.kurse.length && nativ ? "" : "disabled")}>Mit Videos …</button>
      <button class="knopf-hell" data-aktion="live-e-eco-paket-export" data-videos="0" ${gesperrt || (e.kurse.length && nativ ? "" : "disabled")}>Ohne Videos …</button>`)}
    ${zeile("Paket einlesen", "ZIP von einem anderen Rechner wählen: Kurse, PDFs und Videos sind danach ohne Download und Anmeldung lesbar. Vorhandenes wird nie überschrieben",
      `<button class="knopf-hell" data-aktion="live-e-eco-paket-import" ${gesperrt || (nativ ? "" : "disabled")}>ZIP wählen …</button>`)}
    </details>
    ${stand ? `<p class="klein">${stand}</p>` : ""}`,
  "Kapitel als PDF mit echten Abschnittsbildern und anklickbaren Videokarten (QR-Code fürs Tablet), ohne Menüs und Linklisten. Login im Browserfenster, StudyHub sieht kein Passwort.");
}

// Während einer ecoreps-Aufgabe alle 2 Sekunden den Stand holen
let ecorepsTimer = null;
function ecorepsBeobachten() {
  if (ecorepsTimer) return;
  ecorepsTimer = setInterval(async () => {
    try {
      EINSTELLUNGEN.ecoreps = await api("/api/ecoreps");
    } catch (_) {
      return;
    }
    if (!EINSTELLUNGEN.ecoreps.laeuft) {
      clearInterval(ecorepsTimer);
      ecorepsTimer = null;
    }
    // Nur die Einstellungen neu zeichnen: anderswo (Tab „ecoreps“) liefe sonst ein Video alle 2 s neu an
    if (aktuelleRoute().seite === "einstellungen") neuZeichnenMitEingaben();
  }, 2000);
}

// Solange ein Textfeld den Fokus hat, wartet der Fortschritt (sonst schlösse die Vorschlagsliste).
// Getippte Werte bleiben beim Neuzeichnen ohnehin stehen (eingaben.js).
function neuZeichnenMitEingaben() {
  const aktiv = document.activeElement;
  if (aktiv?.matches?.("input:not([type=hidden]):not([type=checkbox]), textarea, select")) return;
  neuZeichnen();
}

async function ecorepsAktion(pfad, optionen, meldung) {
  try {
    await api(pfad, optionen);
    if (meldung) zeigeToast(meldung);
  } catch (fehler) {
    zeigeToast(fehler.message);
  }
  EINSTELLUNGEN.ecoreps = await api("/api/ecoreps").catch(() => EINSTELLUNGEN.ecoreps);
  if (EINSTELLUNGEN.ecoreps?.laeuft) ecorepsBeobachten();
  neuZeichnen();
}

// Claude über das Abo (Claude Code headless): installiert? angemeldet? Anmeldung öffnet Terminal und Browser
// Nur lokale Pfade zum Kopieren. Bestehende Claude-Einstellungen bleiben unangetastet.
function claudeDesktopHilfe(s, offen) {
  if (s.demo || !s.code_dir) return "";
  const config = { mcpServers: { studyhub: {
    command: s.code_dir + "/.venv/bin/python", args: [s.code_dir + "/server/mcp_server.py"],
  } } };
  return `<details class="claude-hilfe" ${offen ? "open" : ""}><summary>Claude Desktop verbinden</summary>
    <p>Damit kann Claude aus einem neuen Chat auf deine Kurse zugreifen und Lerneinheiten speichern.
    Das funktioniert unabhängig vom oben gewählten KI-Anbieter.</p>
    <ol><li>Installiere Claude Desktop von claude.com/download und melde dich an.</li>
    <li>Öffne in Claude Desktop „Einstellungen › Entwickler › Konfiguration bearbeiten“.
    Sichere eine vorhandene Konfiguration zuerst.</li>
    <li>Bei leerer Datei oder nur {} kannst du den ganzen Text einfügen. Gibt es bereits Einstellungen,
    ergänze nur den Eintrag „studyhub“ unter „mcpServers“. Ist StudyHub schon als „ilias-lerner“
    mit denselben Pfaden eingetragen, brauchst du keinen zweiten Eintrag.</li></ol>
    <textarea readonly rows="9" class="tutor-feld" aria-label="Claude Desktop Konfiguration">${esc(JSON.stringify(config, null, 2))}</textarea>
    <button class="knopf-hell" type="button" data-claude-kopie>Konfiguration kopieren</button>
    <p>Speichern, Claude Desktop mit ⌘Q beenden und neu öffnen. Frage in einem neuen Chat
    „Lies über StudyHub nur meinen Lernstand für [Kursname]. Nutze read_course_context und ändere nichts.“
    Setze deinen genauen Kursnamen ein.</p>
    <p class="klein">Über die lokale Verbindung (MCP) kann Claude auch Dokumente lesen und Daten ändern.
    Prüfe die angeforderten Zugriffe. Abgerufene Inhalte können an Anthropic übermittelt werden.</p></details>`;
}

document.addEventListener("click", async event => {
  const button = event.target.closest("[data-claude-kopie]");
  if (!button) return;
  const field = button.closest("details").querySelector("textarea");
  try {
    await navigator.clipboard.writeText(field.value);
    zeigeToast("Konfiguration kopiert");
  } catch {
    field.focus();
    field.select();
    zeigeToast("Mit ⌘C kopieren");
  }
});

function claudeAboZeile(c, titel = "Claude (Abo)") {
  if (!c.installed) return zeile(titel, "Claude Code fehlt: StudyHub-Installer erneut ausführen", bereit(false));
  if (c.ready) return zeile(titel, c.email ? `angemeldet als ${esc(c.email)}` : "angemeldet, ohne API-Key", bereit(true));
  const unter = c.expired ? "Anmeldung abgelaufen: Claude hat den letzten Auftrag abgelehnt. Neu anmelden, danach „Prüfen“"
    : "einmal mit deinem Claude-Konto anmelden (öffnet Terminal und Browser), danach „Prüfen“";
  return zeile(titel, unter,
    `<button class="knopf-hell" data-aktion="live-e-claude-login">Anmelden</button> <button class="knopf-hell" data-aktion="live-e-claude-pruefen">Prüfen</button>`);
}

// Geschätzte Kosten des Monats aus GET /api/ai/usage (Listenpreise, gespeicherte Ergebnisse)
function kostenZeile() {
  const n = EINSTELLUNGEN.nutzung;
  if (!n) return "";
  const ohne = n.ohne_preis ? `, ${n.ohne_preis} ohne Preis (z. B. über Claude Desktop)` : "";
  return zeile("Kosten diesen Monat", `${n.ergebnisse} Ergebnisse${ohne}. Schätzung nach Listenpreisen`,
    `<span class="einst-titel">ca. ${dollar(n.kosten_usd)}</span>`);
}

// ---------- Aktionen ----------

async function speichern(body, meldung = "Gespeichert") {
  try {
    EINSTELLUNGEN.settings = await api("/api/settings", { method: "PATCH", body });
    EINSTELLUNGEN.providers = await api("/api/ai/providers");
    zeigeToast(meldung);
  } catch (fehler) {
    zeigeToast(fehler.message);
  }
  neuZeichnen();
}

async function kurseNeuLaden() {
  EINSTELLUNGEN.kurse = await api("/api/courses");
  await LIVE.laden(); // Register links aktualisieren
  neuZeichnen();
}

EINSTELLUNGEN.klick = async function (ds) {
  switch (ds.aktion) {
    case "live-e-neu":
      EINSTELLUNGEN.fehler = null;
      einstellungenLaden();
      neuZeichnen();
      break;
    case "live-e-setzen": {
      const zahl = ds.name === "interval";
      if (ds.name === "theme") window.erscheinungsbild(ds.wert); // sofort, nicht erst nach der Antwort
      await speichern({ [ds.name]: zahl ? Number(ds.wert) : ds.wert });
      break;
    }
    case "live-e-vpn":
      EINSTELLUNGEN.busy = "vpn";
      neuZeichnen();
      await LIVE.vpnVerbinden();
      EINSTELLUNGEN.settings = await api("/api/settings").catch(() => EINSTELLUNGEN.settings);
      EINSTELLUNGEN.busy = "";
      neuZeichnen();
      break;
    case "live-e-vpn-passwort-weg":
      await speichern({ vpn_password: "" }, "VPN-Passwort entfernt");
      break;
    case "live-e-ordner":
      await speichern({ target_dir: ds.pfad }, "Zielordner gespeichert");
      break;
    case "live-e-umbenennen":
      EINSTELLUNGEN.umbenennen = EINSTELLUNGEN.umbenennen === ds.titel ? null : ds.titel;
      neuZeichnen();
      document.querySelector('[data-form="einst-umbenennen"] input')?.select();
      break;
    case "live-e-claude-login":
      try {
        await api("/api/ai/claude-login", { method: "POST" });
        zeigeToast("Im Terminal bestätigen und im Browser anmelden, danach hier „Prüfen“");
      } catch (fehler) {
        zeigeToast(fehler.message);
      }
      break;
    case "live-e-claude-pruefen": {
      const status = await api("/api/ai/claude-status").catch((f) => (zeigeToast(f.message), null));
      if (!status) break;
      EINSTELLUNGEN.providers = await api("/api/ai/providers");
      zeigeToast(status.logged_in ? "Claude ist angemeldet" : status.expired ? "Anmeldung weiter abgelaufen" : "Noch nicht angemeldet");
      neuZeichnen();
      break;
    }
    case "live-e-import-ordner":
    case "live-e-import-zip": {
      const form = document.querySelector('[data-form="einst-import"]');
      EINSTELLUNGEN.importKurs = form.elements.kurs.value;
      const gewaehlt = ds.aktion === "live-e-import-ordner"
        ? await window.pywebview.api.pick_folder()
        : (await window.pywebview.api.pick_files())?.find((p) => /\.zip$/i.test(p));
      if (gewaehlt) EINSTELLUNGEN.importPfad = gewaehlt;
      else if (ds.aktion === "live-e-import-zip") zeigeToast("Keine ZIP-Datei gewählt");
      neuZeichnen();
      break;
    }
    case "live-e-import":
      await importStarten();
      break;
    case "live-e-markdown":
      api("/api/markdown/zeigen", { method: "POST" }).catch((f) => zeigeToast(f.message));
      break;
    case "live-e-telegram-test":
      api("/api/telegram/test", { method: "POST" }).then(() => zeigeToast("Testnachricht gesendet")).catch((f) => zeigeToast(f.message));
      break;
    case "live-e-eco-anmelden":
      await ecorepsAktion("/api/ecoreps/anmelden", { method: "POST", body: {} }, EINSTELLUNGEN.ecoreps.laeuft ? "" : "Browserfenster öffnet sich");
      break;
    case "live-e-eco-pdf":
      await ecorepsAktion("/api/ecoreps/abgleich?nur_pdf=true", { method: "POST", body: { kurs: ds.kurs } }, "PDF-Abgleich gestartet");
      break;
    case "live-e-eco-abgleich":
      await ecorepsAktion("/api/ecoreps/abgleich", { method: "POST", body: { kurs: ds.kurs } }, "ecoreps-Abgleich gestartet");
      break;
    case "live-e-eco-kursliste":
      await ecorepsAktion("/api/ecoreps/kursliste", { method: "POST" }, "Suche deine Kurse bei ecoreps");
      break;
    case "live-e-eco-abgleich-alle":
      await ecorepsAktion("/api/ecoreps/abgleich/alle", { method: "POST" }, "Abgleich aller ecoreps-Kurse gestartet");
      break;
    case "live-e-eco-paket-export": {
      const ziel = await window.pywebview.api.pick_folder(); // Zielordner; Abbruch im Dialog = nichts tun
      if (ziel) await ecorepsAktion("/api/ecoreps/paket/export", { method: "POST", body: { ziel, videos: ds.videos === "1" } }, "Paket wird geschrieben");
      break;
    }
    case "live-e-eco-paket-import": {
      const zip = (await window.pywebview.api.pick_files())?.find((p) => /\.zip$/i.test(p));
      if (zip) await ecorepsAktion("/api/ecoreps/paket/import", { method: "POST", body: { pfad: zip } }, "Paket wird eingelesen");
      else zeigeToast("Keine ZIP-Datei gewählt");
      break;
    }
    case "live-e-eco-stopp":
      await ecorepsAktion("/api/ecoreps/stopp", { method: "POST" }, "Hält nach dem aktuellen Kapitel bzw. Video an");
      break;
    case "live-e-eco-entfernen":
      await ecorepsAktion(`/api/ecoreps/kurse/${encodeURIComponent(ds.kurs)}`, { method: "DELETE" }, "Zuordnung entfernt, PDFs bleiben erhalten");
      break;
    case "live-e-eco-videolink":
      await ecorepsAktion("/api/ecoreps/einstellungen", { method: "PATCH", body: { videolink: ds.wert } }, "Gilt sofort, auch für vorhandene PDFs");
      break;
    case "live-e-eco-qualitaet":
      await ecorepsAktion("/api/ecoreps/einstellungen", { method: "PATCH", body: { videoqualitaet: ds.wert } }, "Gilt für neu geladene Videos");
      break;
    case "live-e-eco-loesungen":
      await ecorepsAktion("/api/ecoreps/einstellungen", { method: "PATCH", body: { loesungen: ds.wert } }, "Gilt ab dem nächsten Abgleich");
      break;
    case "live-e-telegram-aus":
      await api("/api/telegram/disconnect", { method: "POST" }).catch((f) => zeigeToast(f.message));
      EINSTELLUNGEN.settings = await api("/api/settings");
      neuZeichnen();
      break;
  }
};

// Schalter (Checkboxen)
document.addEventListener("change", async (e) => {
  const feld = e.target.closest("[data-einst]");
  if (!feld) return;
  const name = feld.dataset.einst;
  try {
    if (name === "eco-videos") {
      EINSTELLUNGEN.ecoreps.einstellungen = await api("/api/ecoreps/einstellungen", { method: "PATCH", body: { videos: feld.checked } });
      zeigeToast(feld.checked ? "Videos beim nächsten Abgleich" : "Videos aus");
      neuZeichnen();
    } else if (name.startsWith("eco-video:")) {
      const [, kurs, bereich] = name.split(":");
      EINSTELLUNGEN.ecoreps.einstellungen = await api(`/api/ecoreps/kurse/${kurs}/videos`, { method: "PATCH", body: { bereich: decodeURIComponent(bereich), videos: feld.checked } });
      EINSTELLUNGEN.ecoreps = await api("/api/ecoreps");
      neuZeichnen();
    } else if (name === "eco-abschrift") {
      EINSTELLUNGEN.ecoreps.einstellungen = await api("/api/ecoreps/einstellungen", { method: "PATCH", body: { abschrift: feld.checked } });
      zeigeToast(feld.checked ? "Abschrift beim nächsten Abgleich" : "Abschrift aus");
    } else if (name === "lernkontext") {
      await api("/api/lernkontext", { method: "PATCH", body: { an: feld.checked } });
      zeigeToast(feld.checked ? "Lernstand und Angaben gehen mit" : "Lernstand und Angaben bleiben hier");
      await LERNKONTEXT.laden();
    } else if (name.startsWith("baustein:")) {
      const katalog = await api(`/api/features/${name.slice(9)}`, { method: "PATCH", body: { enabled: feld.checked } });
      zeigeToast(`${katalog.features.find((b) => b.id === name.slice(9))?.name || "Baustein"} ${feld.checked ? "eingeschaltet" : "ausgeschaltet"}`);
      await bausteineUebernehmen(katalog);
    } else if (name.startsWith("baustein-kurs:")) { // Tab „+“ im Kurs (bausteineImFach in app.js)
      const [, id, kurs] = name.split(":");
      await api(`/api/features/${id}/kurse`, { method: "PATCH", body: { kurs: decodeURIComponent(kurs), enabled: feld.checked } });
      await LIVE.laden();
      neuZeichnen();
    } else if (name.startsWith("kurs:")) {
      await api("/api/courses", { method: "PATCH", body: { title: entschluesseln(name.slice(5)), sync: feld.checked } });
      await kurseNeuLaden();
    } else if (name === "include_new") {
      await api("/api/courses/include-new", { method: "POST", body: { include_new: feld.checked } });
      EINSTELLUNGEN.kurse.include_new = feld.checked;
    } else {
      await speichern({ [name]: feld.checked });
    }
  } catch (fehler) {
    feld.checked = !feld.checked;
    zeigeToast(fehler.message);
  }
});

// Formulare
document.addEventListener("submit", async (e) => {
  const form = e.target.closest('[data-form^="einst-"]');
  if (!form) return;
  e.preventDefault();
  const wert = form.elements.wert?.value ?? "";
  switch (form.dataset.form) {
    case "einst-import":
      await importStarten();
      break;
    case "einst-geheim":
      if (!wert.trim()) return;
      await speichern({ [form.dataset.name]: wert.trim() }, form.dataset.name === "vpn_password" ? "Passwort im Schlüsselbund gespeichert" : "Key im Schlüsselbund gespeichert");
      break;
    case "einst-text":
      await speichern({ [form.dataset.name]: wert });
      break;
    case "einst-ordner":
      await speichern({ target_dir: wert }, "Zielordner gespeichert");
      break;
    case "einst-umbenennen":
      try {
        await api("/api/courses", { method: "PATCH", body: { title: entschluesseln(form.dataset.titel), name: wert } });
        EINSTELLUNGEN.umbenennen = null;
        await kurseNeuLaden();
        zeigeToast("Kurs umbenannt");
      } catch (fehler) {
        zeigeToast(fehler.message);
      }
      break;
    case "einst-zugang": {
      const eingaben = EINGABEN.festhalten(form); // nach einem Fehler nicht alles neu tippen
      let fehlgeschlagen = false;
      EINSTELLUNGEN.busy = "account";
      neuZeichnen();
      try {
        const r = await api("/api/account", { method: "POST", body: { uni_id: form.elements.uni_id.value, password: form.elements.passwort.value } });
        zeigeToast(`Angemeldet · ${r.courses} Kurse gefunden`);
        EINSTELLUNGEN.settings = await api("/api/settings");
        if (form.dataset.weiter) EINRICHTUNG.schritt = Number(form.dataset.weiter); // in der Einrichtung: weiter zu „Kurse“
        await kurseNeuLaden();
      } catch (fehler) {
        fehlgeschlagen = true;
        zeigeToast(fehler.message);
      }
      EINSTELLUNGEN.busy = "";
      neuZeichnen();
      if (fehlgeschlagen) eingaben();
      break;
    }
    case "einst-eco-kurs":
      await ecorepsAktion("/api/ecoreps/kurse", { method: "POST", body: { kurs: form.elements.kurs.value, ordner: form.elements.ordner.value } }, "ecoreps-Kurs zugeordnet");
      break;
    case "einst-telegram":
      if (!wert.trim()) return;
      EINSTELLUNGEN.busy = "telegram";
      neuZeichnen();
      try {
        const r = await api("/api/telegram/connect", { method: "POST", body: { token: wert.trim() } });
        zeigeToast(`Verbunden mit @${r.bot}`);
        EINSTELLUNGEN.settings = await api("/api/settings");
      } catch (fehler) {
        zeigeToast(fehler.message);
      }
      EINSTELLUNGEN.busy = "";
      neuZeichnen();
      break;
  }
});

// ---------- Karten gleichmäßig auf Spalten verteilen ----------
// CSS-Spalten füllen links voll, wenn einzelne Karten lang sind (KI, Bausteine). Hier kommt jede Karte der
// Reihe nach in die gerade kürzeste Spalte; Spaltenzahl nach Breite (ab 380 px je Spalte, höchstens 3).
// Karte → Spalte: einmal verteilt bleibt jede Karte, wo sie ist, auch wenn jemand Abschnitte auf- oder zuklappt
const einstSpalten = { anzahl: 0, platz: new Map() };

function einstellungenAusgleichen() {
  const raster = document.querySelector(".einst-raster");
  if (!raster) return;
  const karten = [...raster.querySelectorAll(".einst-karte")];
  karten.forEach((k, i) => { if (!k.dataset.reihe) k.dataset.reihe = i; });
  karten.sort((a, b) => a.dataset.reihe - b.dataset.reihe);
  const breite = raster.clientWidth;
  const anzahl = Math.max(1, Math.min(3, Math.floor((breite + 16) / (380 + 16))));
  if (raster.dataset.spalten === String(anzahl) && raster.dataset.breite === String(breite)) return;
  const fokus = document.activeElement;
  const spalten = Array.from({ length: anzahl }, () => Object.assign(document.createElement("div"), { className: "einst-spalte" }));
  const hoehe = new Array(anzahl).fill(0);
  if (einstSpalten.anzahl !== anzahl) Object.assign(einstSpalten, { anzahl, platz: new Map() });
  const hoehen = karten.map((k) => k.offsetHeight); // vor dem Umhängen messen (gleiche Breite je Spalte)
  karten.forEach((k, i) => {
    const name = k.querySelector("h2")?.textContent.trim();
    const ziel = einstSpalten.platz.get(name) ?? hoehe.indexOf(Math.min(...hoehe));
    einstSpalten.platz.set(name, ziel);
    spalten[ziel].appendChild(k);
    hoehe[ziel] += hoehen[i] + 16;
  });
  raster.replaceChildren(...spalten);
  raster.classList.add("verteilt");
  raster.dataset.spalten = anzahl;
  raster.dataset.breite = breite;
  if (fokus && fokus !== document.activeElement && document.contains(fokus)) fokus.focus({ preventScroll: true });
}

// Von anderen Seiten direkt zur Anleitung „Claude Desktop verbinden“
document.addEventListener("click", (event) => {
  if (!event.target.closest("[data-claude-verbinden]")) return;
  EINSTELLUNGEN.claudeZeigen = true;
  location.hash = "#/einstellungen";
});

new MutationObserver(() => {
  const raster = document.querySelector(".einst-raster:not(.verteilt)");
  if (raster) einstellungenAusgleichen();
  const hilfe = EINSTELLUNGEN.claudeZeigen && document.querySelector(".claude-hilfe");
  if (hilfe) {
    EINSTELLUNGEN.claudeZeigen = false;
    hilfe.scrollIntoView({ block: "start" });
  }
}).observe(document.getElementById("inhalt"), { childList: true, subtree: true });
window.addEventListener("resize", einstellungenAusgleichen);
