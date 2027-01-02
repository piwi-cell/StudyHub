// =====================================================
// StudyHub – geführte Tour (einmal nach der Einrichtung, sonst über Einstellungen › Über die App)
//
// Schritte: ein paar feste des Kerns, danach die der eingeschalteten Bausteine (FEATURES.tour(), Feld `tour`
// in FEATURES.register). Ein Schritt erscheint nur, wenn sein Ziel auf der aktuellen Seite sichtbar ist.
// Jederzeit: Knopf „?“ oben rechts (#tour-knopf), Einstellungen › Über die App, Adresse #/tour (Menüleiste).
// Gesehen merkt sich der Server (config.json → tour_gesehen, PATCH /api/settings).
// Bedienung: „Weiter“ bzw. Enter/→, „Zurück“ bzw. ←, „Beenden“ bzw. Esc.
// =====================================================

const TOUR = (() => {
  const KERN = [
    { ziel: "#sidebar .modul-link", text: "Deine Kurse aus ILIAS: je Kurs Dokumente, Zusammenfassungen und Lernplan." },
    { ziel: "#suche", text: "Suche in allen Dokumenten, auch im Text der PDFs." },
    { ziel: "#sync-knopf", text: "Abgleich mit ILIAS von Hand starten. Automatische Abgleiche kannst du unter Einstellungen aktivieren." },
    { ziel: ".tab-plus", ort: () => kursOrt("dokumente"), text: "Das „+“ in jedem Kurs: neue Lernseite mit einem Satz bestellen (Formelsammlung, Übungen, Mindmap) und Bausteine je Kurs ein- oder ausblenden." },
    { ziel: "#avatar", text: "Einstellungen: Zugang, Zielordner, KI und Bausteine zum Dazuschalten." },
    { ziel: "#tour-knopf", text: "Hinter dem ? steht alles, was StudyHub kann: zum Ausprobieren, und wie du Claude danach fragst." },
  ];
  let schritte = [];
  let nr = 0;
  let angeboten = false; // automatisch höchstens einmal je Sitzung

  const sichtbar = (el) => el && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== "hidden";

  // Kurs zum Zeigen und Ausprobieren: der erste mit echten Daten
  function beispielKurs() {
    const module = alleModule();
    return (module.find((m) => MODUL_DETAILS[m.id]?.live) || module[0])?.id;
  }

  const kursOrt = (tab) => (beispielKurs() ? `#/modul/${beispielKurs()}/${tab}` : null);

  // Schritte mit `ort` liegen auf einer anderen Seite und werden dort erst beim Zeigen gesucht
  function sammeln() {
    const eigene = FEATURES.tour();
    return [...KERN.slice(0, 3), ...eigene, ...KERN.slice(3)]
      .filter((s) => (s.ort ? s.ort() : sichtbar(document.querySelector(s.ziel))));
  }

  function zeichnen() {
    const schritt = schritte[nr];
    const ort = schritt.ort ? schritt.ort() : "#/";
    if ((location.hash || "#/") !== ort) {
      location.hash = ort;
      setTimeout(() => { if (schritte[nr] === schritt) zeichnen(); }, 250);
      return;
    }
    const ziel = document.querySelector(schritt.ziel);
    if (!sichtbar(ziel)) { // Ziel fehlt doch (z. B. Kurs ohne Tabs): Schritt auslassen
      schritte.splice(nr, 1);
      if (!schritte.length) return void beenden();
      nr = Math.min(nr, schritte.length - 1);
      return zeichnen();
    }
    let ebene = document.getElementById("tour");
    if (!ebene) {
      ebene = document.createElement("div");
      ebene.id = "tour";
      ebene.className = "tour";
      ebene.setAttribute("role", "dialog");
      ebene.setAttribute("aria-modal", "true");
      ebene.setAttribute("aria-label", "Kurze Tour durch StudyHub");
      document.body.appendChild(ebene);
    }
    const s = schritt;
    ziel.scrollIntoView({ block: "nearest" });
    const r = ziel.getBoundingClientRect();
    const rand = 6;
    const unten = r.bottom + 180 < window.innerHeight; // Blase unter dem Ziel, sonst darüber
    const links = Math.min(Math.max(12, r.left), window.innerWidth - 372);
    ebene.innerHTML = `
      <div class="tour-loch" style="top:${r.top - rand}px;left:${r.left - rand}px;width:${r.width + 2 * rand}px;height:${r.height + 2 * rand}px"></div>
      <div class="tour-blase glas-stark" style="left:${links}px;${unten ? `top:${r.bottom + 14}px` : `bottom:${window.innerHeight - r.top + 14}px`}">
        <p>${esc(s.text)}</p>
        <div class="tour-knoepfe">
          <span class="klein">${nr + 1} von ${schritte.length}</span>
          <button class="knopf-hell" data-tour="ende">Beenden</button>
          ${nr > 0 ? '<button class="knopf-hell" data-tour="zurueck">Zurück</button>' : ""}
          <button class="pille" data-tour="weiter">${nr + 1 < schritte.length ? "Weiter" : "Fertig"}</button>
        </div>
      </div>`;
    ebene.querySelector('[data-tour="weiter"]').focus();
  }

  // Der Guide funktioniert auch vor dem ersten Abgleich und ohne aktive Bausteine.
  function wege() {
    return [
      { titel: "Den ersten Kurs einrichten", bild: "dokument", kurz: "ILIAS, eigene Dateien und Suche", tipps: [
        ["Mit einem Kurs anfangen", "Melde dich mit deinem ILIAS-Zugang der Uni Mannheim an. Wähle zunächst einen Kurs, einen Zielordner und starte den Abgleich. KI kannst du überspringen."],
        ["ILIAS von zu Hause", 'Vom 23.12.2026 bis einschließlich 10.01.2027 ist ILIAS nur im Campusnetz oder mit Uni-VPN erreichbar. Bei erkanntem VPN-Hinweis prüft die geöffnete App alle zwei Minuten, ob sie den Abgleich fortsetzen kann. Lokale Dateien bleiben verfügbar. <a href="https://www.uni-mannheim.de/it/services-anleitungen/vpn/" target="_blank" rel="noopener noreferrer">Uni-VPN einrichten</a>'],
        ["Die nächste Vorlesung finden", "Öffne den Kurs und wähle Dokumente. Ein Klick auf die Zahl neuer Dateien auf der Startseite zeigt nur die Neuzugänge. Über die Suche findest du Begriffe in durchsuchbaren PDFs."],
        ["Eigene Unterlagen ergänzen", "Lege zum Beispiel dein Übungsblatt im Kurs unter Eigene Dateien ab. Für zusätzliche Materialien von ecoreps brauchst du dort einen eigenen Zugang.", "ecoreps"],
      ] },
      { titel: "Aus einem Skript lernen", bild: "karten", kurz: "Reader, Karteikarten und Wiederholung", tipps: [
        ["Eine Seite verstehen", "Öffne eine PDF im Reader. Unter „Fragen“ erklärt dir eine eingerichtete KI die Seite, unter „Teste mich“ stellt sie dir Fragen dazu. Beantworte sie zuerst aus dem Gedächtnis.", "reader"],
        ["Fehler gezielt üben", "Öffne im Reader die Fehlerliste. Versuche dieselbe Frage noch einmal und prüfe danach die Erklärung. Für Fachbegriffe kannst du eigene Karteikarten anlegen oder Anki-Karten importieren.", "cards"],
        ["Claude in StudyHub nutzen", "Wähle unter Einstellungen › KI „Claude (Abo)“, melde dich mit einem passenden Claude-Konto an und wähle „Prüfen“. Dieser Weg nutzt Claude Code. Externe KI kann Text oder PDFs erhalten. Teile nur freigegebene Inhalte."],
      ] },
      { titel: "Für eine Klausur üben", bild: "probeklausur", kurz: "Originalaufgaben, Klausur-Radar und Claude Desktop", tipps: [
        ["Schwerpunkte entdecken", "Öffne im Kurs „Probeklausur“. Das Radar zeigt bei importierten Altklausuren mit Themen, wie oft etwas vorkam. Deine bisherigen Ergebnisse zeigen, was du noch üben kannst.", "reader"],
        ["Eine kurze Runde starten", "Wenn Originalaufgaben mit Auswahlantworten und belegten Lösungen vorliegen, wähle bei „Heute lernen“ eine Dauer. Du bekommst sofort Feedback. Markiere Geratenes für die Wiederholung. Für eine Prüfung mit Timer brauchst du einen passenden Klausurentwurf."],
        ["Einen Lernplan mit Claude erstellen", "Verbinde unter Einstellungen › KI Claude Desktop. Frage dann in einem neuen Chat zum Beispiel „Lies meinen Lernstand für Analysis in StudyHub und schlage mir 30 Minuten Übung vor. Speichere erst nach meiner Bestätigung.“ Ersetze Analysis durch deinen Kurs."],
      ] },
    ];
  }

  function hinweis(id) {
    if (!id) return "";
    const name = { cards: "Karteikarten", reader: "Reader", ecoreps: "ecoreps" }[id];
    const status = !LIVE.aktiv || LIVE.sync?.demo ? "Optional"
      : FEATURES.eingeschaltet(id) ? "Aktiv" : "In Einstellungen › Bausteine einschalten";
    return `<div class="klein">${name} · ${status}</div>`;
  }

  // Fragen zum Kopieren für Claude Desktop (dort hat Claude über MCP die Einweisung zu StudyHub)
  const PROMPTS = [
    ["Erklär mir StudyHub", "Was kann StudyHub alles?", "Rufe zuerst studyhub_guide und studyhub_status auf. Erkläre mir dann kurz, was StudyHub auf meinem Mac kann, was davon ich schon nutze und welche drei Dinge sich für mich lohnen. Ändere nichts."],
    ["Eine Lernseite bestellen", "Formelsammlung, Übungen, Mindmap", "Lies studyhub_guide. Frage mich nach Kurs und Wunsch und lege mir dann in StudyHub eine passende Lernseite an."],
    ["StudyHub anpassen", "Nur mit Claude Code im Programmordner", "Lies docs/ki-einweisung.md, besonders „Was du ändern darfst“. Ich möchte StudyHub anpassen. Frage mich, was dich stört, schlage die Änderung vor und setze sie erst nach meinem Ja um, mit Sicherung als Patch."],
  ];

  let bausteine = []; // Katalog vom Server, beim Öffnen der Übersicht geladen

  function alles() {
    const kern = `<p>Immer dabei: Abgleich mit ILIAS, Suche auch im Text der PDFs, eigene Dateien, Lernplan, Zusammenfassungen (mit eingerichteter KI) und Weitergabe an Telegram, reMarkable, GoodNotes und Notion.</p>`;
    if (!bausteine.length) return kern + `<p class="klein">Die Bausteine zum Dazuschalten stehen in den Einstellungen.</p>`;
    return kern + `<p>Dazu diese Bausteine. „Ausprobieren“ schaltet ein und führt hin; „Ausschalten“ löscht nichts, deine Daten bleiben.</p>
      <ul class="einst-liste">${bausteine.map((b) => `
        <li class="einst-zeile"><div class="einst-text"><span class="einst-titel">${esc(b.name)}</span>
          <span class="klein">${esc(b.description)}</span></div>
          <div class="einst-rechts">${b.missing.length ? '<span class="klein">auf diesem Mac nicht verfügbar</span>'
            : `${b.enabled ? `<button class="knopf-hell knopf-kompakt" data-baustein-aus="${b.id}">Ausschalten</button> ` : ""}
            <button class="knopf-hell knopf-kompakt" data-probieren="${b.id}">Ausprobieren</button>`}</div></li>`).join("")}</ul>`;
  }

  function claude() {
    return `<p>Ist Claude Desktop mit StudyHub verbunden, kennt dein Claude die App und deine Kurse. Du musst nichts auswendig wissen: frag einfach.</p>
      <ul class="einst-liste">${PROMPTS.map(([titel, kurz], i) => `
        <li class="einst-zeile"><div class="einst-text"><span class="einst-titel">${titel}</span><span class="klein">${kurz}</span></div>
          <div class="einst-rechts">${i < 2 && LIVE.aktiv ? `<button class="knopf-hell knopf-kompakt" data-claude-frage="${i}">In Claude öffnen</button> ` : ""}
            <button class="knopf-hell knopf-kompakt" data-prompt="${i}">Kopieren</button></div></li>`).join("")}</ul>
      <p class="klein">Claude Desktop liest Unterlagen und legt Lernseiten, Karten, Zusammenfassungen und Links an. Einstellungen ändern und Dateien verschieben kann es nicht. Der Chat in StudyHub beantwortet Fragen zu deinen Unterlagen und ändert nichts.</p>
      <div class="guide-kopf"><span class="klein">Noch nicht verbunden?</span><button class="knopf-hell" data-guide="ende" data-claude-verbinden>Claude Desktop verbinden</button></div>`;
  }

  async function ausprobieren(id) {
    const wie = FEATURES.probieren(id);
    if (!wie) return;
    if (wie.kurs && !beispielKurs()) return zeigeToast("Richte zuerst einen Kurs ein");
    try {
      if (!FEATURES.eingeschaltet(id)) {
        await bausteineUebernehmen(await api(`/api/features/${id}`, { method: "PATCH", body: { enabled: true } }));
      }
    } catch (fehler) {
      return zeigeToast(fehler.message);
    }
    await beenden();
    location.hash = wie.ziel(beispielKurs());
    if (wie.hinweis) zeigeToast(wie.hinweis);
    if (wie.danach) setTimeout(wie.danach, 400);
  }

  async function ausschalten(id) {
    try {
      const katalog = await api(`/api/features/${id}`, { method: "PATCH", body: { enabled: false } });
      await bausteineUebernehmen(katalog);
      bausteine = katalog.features;
    } catch (fehler) {
      return zeigeToast(fehler.message);
    }
    const oben = document.getElementById("startguide")?.scrollTop;
    guide("alles");
    const dialog = document.getElementById("startguide");
    dialog.scrollTop = oben;
  }

  const EXTRA = { alles: ["Was StudyHub alles kann", alles], claude: ["Claude und StudyHub", claude] };

  function guide(index) {
    let dialog = document.getElementById("startguide");
    if (!dialog) {
      dialog = document.createElement("dialog");
      dialog.id = "startguide";
      dialog.className = "glas-stark";
      dialog.setAttribute("aria-labelledby", "guide-titel");
      document.body.appendChild(dialog);
      dialog.addEventListener("cancel", event => { event.preventDefault(); beenden(); });
    }
    const liste = wege(), weg = liste[index], extra = EXTRA[index];
    dialog.innerHTML = `
      <div class="guide-kopf"><span class="eyebrow">StudyHub · Startguide</span>
        <button class="knopf-hell" data-guide="ende">Schließen</button></div>
      <h2 tabindex="-1" id="guide-titel">${weg ? weg.titel : extra ? extra[0] : "Was möchtest du zuerst machen?"}</h2>
      ${extra ? `${extra[1]()}<div class="guide-kopf"><button class="knopf-hell" data-guide="menue">Zur Übersicht</button></div>` : weg ? `<ol>${weg.tipps.map(([titel, text, baustein]) =>
        `<li><strong>${titel}</strong>${hinweis(baustein)}<p>${text}</p></li>`).join("")}</ol>
        <div class="guide-kopf"><button class="knopf-hell" data-guide="menue">Zur Übersicht</button>
        ${LIVE.aktiv && !LIVE.sync?.demo ? `<button class="pille" data-guide="${index === 0 ? "kurse" : "einstellungen"}">${index === 0 ? "Kurse ansehen" : "Einstellungen öffnen"}</button>` : ""}</div>`
        : `<p>StudyHub sammelt deine Kursunterlagen auf dem Mac. Du kannst direkt mit dem Lesen beginnen und später Lernhilfen dazuschalten.</p>
        ${liste.map((w, i) => `<button class="guide-weg" data-guide="${i}">${icon(w.bild, 22)}<span><strong>${w.titel}</strong><small>${w.kurz}</small></span>${icon("pfeil", 16)}</button>`).join("")}
        <button class="guide-weg" data-guide="alles">${icon("uebersicht", 22)}<span><strong>Was StudyHub alles kann</strong><small>Alle Bausteine ansehen und ausprobieren</small></span>${icon("pfeil", 16)}</button>
        <button class="guide-weg" data-guide="claude">${icon("funken", 22)}<span><strong>Claude und StudyHub</strong><small>Frag Claude, statt zu suchen</small></span>${icon("pfeil", 16)}</button>
        <div class="guide-kopf"><span class="klein">Über das ? jederzeit wieder öffnen</span>
        <button class="knopf-hell" data-guide="tour">Kurzer Rundgang</button></div>`}
    `;
    if (!dialog.open) dialog.showModal();
    dialog.querySelector("h2").focus();
    dialog.scrollTop = 0;
  }

  function schliessen() {
    const dialog = document.getElementById("startguide");
    dialog?.close();
    dialog?.remove();
  }

  function starten() { guide(); }

  function rundgang() {
    schritte = sammeln();
    if (!schritte.length) {
      zeigeToast("Auf dieser Seite gibt es nichts zu zeigen");
      return;
    }
    nr = 0;
    zeichnen();
  }

  async function beenden() {
    const lief = document.getElementById("tour");
    schliessen();
    lief?.remove();
    schritte = [];
    if (lief && (location.hash || "#/") !== "#/") location.hash = "#/"; // zurück zum Start des Rundgangs
    if (LIVE.aktiv) await api("/api/settings", { method: "PATCH", body: { tour_gesehen: true } }).catch(() => {});
  }

  function gehe(richtung) {
    nr += richtung;
    if (nr < 0) nr = 0;
    if (nr >= schritte.length) beenden();
    else zeichnen();
  }

  // Nach dem Laden der App-Daten (live.js): einmal anbieten, wenn eingerichtet und noch nicht gesehen
  function anbieten(studyhub) {
    if (angeboten || studyhub.tour_gesehen || !studyhub.sync?.configured || studyhub.sync?.demo) return;
    angeboten = true;
    setTimeout(() => { if (aktuelleRoute().seite === "start" && !document.querySelector("#tour, #startguide")) starten(); }, 600);
  }

  document.addEventListener("click", (event) => {
    if (event.target.closest("[data-tour-start]")) {
      starten();
      return;
    }
    const probe = event.target.closest("[data-probieren]")?.dataset.probieren;
    if (probe) return void ausprobieren(probe);
    const aus = event.target.closest("[data-baustein-aus]")?.dataset.bausteinAus;
    if (aus) return void ausschalten(aus);
    const frage = event.target.closest("[data-claude-frage]");
    if (frage) { // Rückmeldung am Knopf, ein Toast läge hinter dem Dialog
      api("/api/claude/frage", { method: "POST", body: { frage: PROMPTS[frage.dataset.claudeFrage][2] } })
        .then(() => { frage.textContent = "Steht in Claude, dort absenden"; })
        .catch(() => { frage.textContent = "Öffnen nicht möglich"; });
      return;
    }
    const prompt = event.target.closest("[data-prompt]")?.dataset.prompt;
    if (prompt !== undefined) {
      const knopf = event.target.closest("[data-prompt]"); // Rückmeldung am Knopf: ein Toast läge hinter dem Dialog
      navigator.clipboard.writeText(PROMPTS[prompt][2])
        .then(() => { knopf.textContent = "Kopiert, in Claude einfügen"; })
        .catch(() => { knopf.textContent = "Kopieren nicht möglich"; });
      return;
    }
    const auswahl = event.target.closest("[data-guide]")?.dataset.guide;
    if (auswahl !== undefined) {
      if (auswahl === "menue") guide();
      else if (auswahl === "alles") {
        api("/api/features").then((k) => { bausteine = k.features; }).catch(() => { bausteine = []; }).finally(() => guide("alles"));
      } else if (auswahl === "claude") guide("claude");
      else if (auswahl === "tour") {
        schliessen();
        location.hash = "#/";
        setTimeout(rundgang, 300);
      } else if (["ende", "kurse", "einstellungen"].includes(auswahl)) {
        beenden();
        if (auswahl !== "ende") location.hash = "#/" + auswahl;
      } else guide(Number(auswahl));
      return;
    }
    const knopf = event.target.closest("[data-tour]");
    if (!knopf) return;
    ({ weiter: () => gehe(1), zurueck: () => gehe(-1), ende: beenden })[knopf.dataset.tour]();
  });

  document.addEventListener("keydown", (event) => {
    if (document.getElementById("startguide")) {
      event.stopImmediatePropagation();
      return;
    }
    if (!document.getElementById("tour")) return;
    if (event.key === "Enter" && event.target.closest?.("[data-tour]")) return;
    const taste = { Escape: beenden, Enter: () => gehe(1), ArrowRight: () => gehe(1), ArrowLeft: () => gehe(-1) }[event.key];
    if (!taste) return;
    event.preventDefault();
    event.stopImmediatePropagation(); // nicht auch die Tastenkürzel der App
    taste();
  }, true);

  // #/tour (z. B. aus der Menüleiste): zur Startseite und Tour zeigen
  function perAdresse() {
    if (location.hash !== "#/tour") return;
    location.hash = "#/";
    setTimeout(starten, 600);
  }
  window.addEventListener("hashchange", perAdresse);
  perAdresse();

  window.addEventListener("resize", () => { if (document.getElementById("tour")) zeichnen(); });

  return { starten, beenden, anbieten };
})();
