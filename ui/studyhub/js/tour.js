// =====================================================
// StudyHub – Rundgang (einmal von selbst nach der Einrichtung) und Hilfe hinter dem „?“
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
    { ziel: "#tour-knopf", text: "Hinter dem ? findest du alles wieder: Rundgang, Bausteine zum Ausprobieren und wie Claude übernimmt, was du schon hast." },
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

  // Fragen und Aufträge für Claude. wo: "desktop" (Chat, direkt zu öffnen), "projekt" (ins Kurs-Projekt einfügen),
  // "code" (Claude Code, darf Dateien kopieren). baustein: wird beim Klick mit eingeschaltet.
  const PROMPTS = [
    { gruppe: "Übernimm, was du schon hast", titel: "Unterlagen einsortieren", kurz: "z. B. Export aus GoodNotes · in Claude Code einfügen", wo: "code", baustein: "eingang",
      text: () => `Sortiere meine vorhandenen Unterlagen in StudyHub ein. Frage mich, in welchem Ordner sie liegen. Nenne mir Anzahl und Namen der passenden Dateien (PDF, Office, Text, Bilder) und warte auf mein Ja. Kopiere sie dann (nicht verschieben, Originale bleiben) ohne Unterordner nach „${zielordner}/Eingang“; bei gleichen Namen stell den Ordnernamen voran. Die geöffnete StudyHub-App holt sie dort ab und sortiert sie nach Kurs und Kategorie, Unsicheres wartet in StudyHub unter „Eingang“.` },
    { titel: "Artefakte und Lernseiten einsortieren", kurz: "Nach Kursen, mit deiner Bestätigung", wo: "desktop", baustein: "artefakte",
      text: () => "Sortiere meine bisherigen Claude-Artefakte und Lernseiten in StudyHub ein. Lies zuerst studyhub_guide, list_courses und list_course_links. Kannst du meine Artefakte auflisten, nutze das, sonst bitte mich um die Links. Ordne jedes einem Kurs zu, zeig mir die Zuordnung und trage sie nach meinem Ja mit add_course_link ein. Lernmaterial, das ich dir als Text oder Datei gebe, legst du mit save_learning_page als Lernseite an." },
    { titel: "Lernstand übernehmen", kurz: "Einmal je Kurs-Projekt in Claude einfügen", wo: "projekt", baustein: "reader",
      text: () => "Übernimm meinen Lernstand aus diesem Projekt nach StudyHub (MCP-Server „studyhub“). Lies zuerst studyhub_guide, list_courses, read_learning_state und read_learning_profile. Fasse für den passenden Kurs zusammen: was schon bearbeitet ist, offene Fehler und Unsicherheiten, aktueller Stand und wie ich arbeiten möchte. Nur was hier belegt ist, nichts schätzen. Zeig mir den Entwurf. Nach meinem Ja speicherst du Stand und Arbeitsweise mit update_learning_profile im Abschnitt mit dem Kursnamen (anhängen). Falsch beantwortete Aufgaben, bei denen Frage, meine Antwort und Dokument feststehen, meldest du mit save_study_result." },
    { gruppe: "Fragen und anpassen", titel: "Erklär mir StudyHub", kurz: "Was kann es, was lohnt sich für mich?", wo: "desktop",
      text: () => "Rufe zuerst studyhub_guide und studyhub_status auf. Erkläre mir dann kurz, was StudyHub auf meinem Mac kann, was davon ich schon nutze und welche drei Dinge sich für mich lohnen. Ändere nichts." },
    { titel: "Eine Lernseite bestellen", kurz: "Formelsammlung, Übungen, Mindmap", wo: "desktop",
      text: () => "Lies studyhub_guide. Frage mich nach Kurs und Wunsch und lege mir dann in StudyHub eine passende Lernseite an." },
    { titel: "StudyHub umbauen", kurz: "In Claude Code im Programmordner einfügen", wo: "code",
      text: () => "Lies docs/ki-einweisung.md, besonders „Was du ändern darfst“. Ich möchte StudyHub anpassen. Frage mich, was mich stört, schlage die Änderung vor und setze sie erst nach meinem Ja um, mit Sicherung als Patch." },
  ];
  let zielordner = ""; // für den Auftrag zum Einsortieren, beim Öffnen der Claude-Seite geladen

  let bausteine = []; // Katalog vom Server, beim Öffnen der Übersicht geladen

  function alles() {
    const kern = `<p>Immer dabei: ILIAS-Abgleich, Suche in PDFs, Lernplan und Weitergabe (Telegram, reMarkable, GoodNotes, Notion).</p>`;
    if (!bausteine.length) return kern + `<p class="klein">Die Bausteine zum Dazuschalten stehen in den Einstellungen.</p>`;
    return kern + `<p class="klein">„Ausprobieren“ schaltet ein und führt hin. „Aus“ löscht nichts.</p>
      <ul class="einst-liste">${bausteine.map((b) => `
        <li class="einst-zeile"><div class="einst-text"><span class="einst-titel">${esc(b.name)}</span>
          <span class="klein">${esc(FEATURES.probieren(b.id)?.kurz || b.description)}</span></div>
          <div class="einst-rechts">${b.missing.length ? '<span class="klein">auf diesem Mac nicht verfügbar</span>'
            : `${b.enabled ? `<button class="knopf-hell knopf-kompakt" data-baustein-aus="${b.id}">Aus</button> ` : ""}
            <button class="knopf-hell knopf-kompakt" data-probieren="${b.id}">Ausprobieren</button>`}</div></li>`).join("")}</ul>`;
  }

  function claude() {
    return `<p>Einmal verbunden, kennt dein Claude die App und deine Kurse. Frag einfach.</p>
      <div class="guide-kopf"><span class="klein">Noch nicht verbunden?</span><button class="knopf-hell knopf-kompakt" data-guide="ende" data-claude-verbinden>Claude Desktop verbinden</button></div>
      ${PROMPTS.map((p, i) => `${p.gruppe ? `${i ? "</ul>" : ""}<h3>${p.gruppe}</h3><ul class="einst-liste">` : ""}
        <li class="einst-zeile"><div class="einst-text"><span class="einst-titel">${p.titel}</span><span class="klein">${p.kurz}</span></div>
          <div class="einst-rechts">${p.wo === "desktop" && LIVE.aktiv ? `<button class="knopf-hell knopf-kompakt" data-claude-frage="${i}">In Claude öffnen</button> ` : ""}
            <button class="knopf-hell knopf-kompakt" data-prompt="${i}">Kopieren</button></div></li>`).join("")}</ul>`;
  }

  // Baustein zum Auftrag mit einschalten; läuft nebenher, damit Kopieren noch als Klick der Person gilt
  function bausteinDazu(id) {
    if (!id || !LIVE.aktiv || FEATURES.eingeschaltet(id)) return;
    api(`/api/features/${id}`, { method: "PATCH", body: { enabled: true } })
      .then(bausteineUebernehmen).catch((fehler) => zeigeToast(fehler.message));
  }

  async function claudeSeite() {
    zielordner = (await api("/api/settings").catch(() => ({}))).target_dir || "";
    guide("claude");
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

  const SEITEN = { alles: ["Bausteine", alles], claude: ["Claude und StudyHub", claude] };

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
    const seite = SEITEN[index];
    const weg = (ziel, bild, titel, kurz) => `<button class="guide-weg" data-guide="${ziel}">${icon(bild, 22)}<span><strong>${titel}</strong><small>${kurz}</small></span>${icon("pfeil", 16)}</button>`;
    dialog.innerHTML = `
      <div class="guide-kopf"><span class="eyebrow">StudyHub · Hilfe</span>
        <button class="knopf-hell" data-guide="ende">Schließen</button></div>
      <h2 tabindex="-1" id="guide-titel">${seite ? seite[0] : "So funktioniert StudyHub"}</h2>
      ${seite ? `${seite[1]()}<div class="guide-kopf"><button class="knopf-hell" data-guide="menue">Zur Übersicht</button></div>`
        : `${weg("tour", "uebersicht", "Rundgang", "Zeigt in der App, was wo ist")}
        ${weg("alles", "plus", "Bausteine", "Alles ansehen, ausprobieren, ein- und ausschalten")}
        ${weg("claude", "funken", "Claude und StudyHub", "Vorhandenes übernehmen, fragen, anpassen")}`}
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

  // Beim ersten Start (live.js) oder nach der Einrichtung auf der Startseite: Rundgang einmal von selbst
  function anbieten(studyhub) {
    if (angeboten || studyhub.tour_gesehen || !studyhub.sync?.configured || studyhub.sync?.demo) return;
    setTimeout(() => {
      if (angeboten || aktuelleRoute().seite !== "start" || document.querySelector("#tour, #startguide")) return;
      angeboten = true;
      rundgang();
    }, 600);
  }
  window.addEventListener("hashchange", () => {
    if (LIVE.aktiv) anbieten({ tour_gesehen: LIVE.tourGesehen, sync: LIVE.sync });
  });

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
      const p = PROMPTS[frage.dataset.claudeFrage];
      bausteinDazu(p.baustein);
      api("/api/claude/frage", { method: "POST", body: { frage: p.text() } })
        .then(() => { frage.textContent = "Steht in Claude, dort absenden"; })
        .catch(() => { frage.textContent = "Öffnen nicht möglich"; });
      return;
    }
    const kopie = event.target.closest("[data-prompt]");
    if (kopie) {
      const p = PROMPTS[kopie.dataset.prompt];
      if (p.baustein === "eingang" && !zielordner) {
        kopie.textContent = "Erst Zielordner wählen";
        return;
      }
      bausteinDazu(p.baustein);
      navigator.clipboard.writeText(p.text())
        .then(() => { kopie.textContent = "Kopiert, in Claude einfügen"; })
        .catch(() => { kopie.textContent = "Kopieren nicht möglich"; });
      return;
    }
    const auswahl = event.target.closest("[data-guide]")?.dataset.guide;
    if (auswahl !== undefined) {
      if (auswahl === "menue") guide();
      else if (auswahl === "alles") {
        api("/api/features").then((k) => { bausteine = k.features; }).catch(() => { bausteine = []; }).finally(() => guide("alles"));
      } else if (auswahl === "claude") claudeSeite();
      else if (auswahl === "tour") {
        schliessen();
        location.hash = "#/";
        setTimeout(rundgang, 300);
      } else if (auswahl === "ende") beenden();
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
    angeboten = true;
    setTimeout(rundgang, 600);
  }
  window.addEventListener("hashchange", perAdresse);
  perAdresse();

  window.addEventListener("resize", () => { if (document.getElementById("tour")) zeichnen(); });

  return { starten, beenden, anbieten };
})();
