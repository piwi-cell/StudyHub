// Klausurfenster: schreiben auf Papier oder Tablet, abgeben, Abschrift kontrollieren, Ergebnis auspacken.
// Eigene Seite ohne die übrige App. Den Stand hält der Server (server/features/reader/paper_api.py), dieses Fenster
// darf jederzeit geschlossen und wieder geöffnet werden.
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

(() => {
  const suche = new URLSearchParams(location.search);
  const token = suche.get("t") || "";
  const kurs = suche.get("kurs") || "";
  const $ = (id) => document.getElementById(id);
  const haupt = $("kf-haupt");
  let stand = null; // Antwort des Servers
  let zeitversatz = 0; // Serverzeit minus eigene Uhr
  let arbeit = ""; // laufender langer Schritt: abgeben | lesen | bewerten
  let wege = {};
  let auswahl = 0; // Aufgabe in der Kontrolle
  let gesehen = new Set(); // Aufgaben, deren Abschrift schon offen war
  let speicherUhr = null;
  let speichern = Promise.resolve();

  const adresse = (aktion = "", extra = {}) =>
    `/api/reader/klausurbogen${aktion}?${new URLSearchParams({ kurs, ...extra })}`;
  const mitToken = (aktion, extra = {}) => adresse(aktion, { id: stand.versuch.id, t: token, ...extra });

  async function api(pfad, { method = "GET", body } = {}) {
    const datei = body instanceof FormData;
    const antwort = await fetch(pfad, { method, headers: { "x-app-token": token,
      ...(body && !datei ? { "content-type": "application/json" } : {}) }, body: datei ? body : body && JSON.stringify(body) });
    const daten = await antwort.json().catch(() => ({}));
    if (!antwort.ok) throw new Error(typeof daten.detail === "string" ? daten.detail : `Fehler ${antwort.status}`);
    return daten;
  }
  const senden = (aktion, body = {}) => api(adresse(aktion), { method: "POST", body: { id: stand.versuch.id, ...body } });

  function uebernehmen(neu) {
    stand = neu;
    zeitversatz = neu.serverzeit - Date.now() / 1000;
    zeichnen();
  }
  function melden(text, gut = false) {
    $("kf-meldung").classList.toggle("gut", gut);
    $("kf-meldung").textContent = text;
    $("kf-meldung").hidden = !text;
  }

  // Langer Schritt mit Anzeige. Fehler stehen unten im Fenster, der Stand auf dem Server bleibt gültig.
  async function ausfuehren(name, aktion) {
    if (arbeit) return;
    arbeit = name;
    melden("");
    zeichnen();
    let neu = null;
    try { neu = await aktion(); } catch (error) { melden(error.message); }
    arbeit = "";
    if (neu?.versuch !== undefined) uebernehmen(neu);
    else await laden();
  }
  async function laden() {
    try { uebernehmen(await api(adresse())); } catch (error) { melden(error.message); }
  }

  const phase = () => {
    const v = stand?.versuch;
    if (!v || v.modus === "sofort") return "leer";
    if (v.bewertung) return "ergebnis";
    if (!v.papier) return "leer";
    if (!v.papier.abgabe) return "schreiben";
    return v.papier.lesung ? "kontrolle" : "abgegeben";
  };

  // --- Uhr -------------------------------------------------------------------
  function uhr() {
    const p = stand?.versuch?.papier;
    const zeigen = Boolean(p) && phase() === "schreiben" && begonnen();
    $("kf-uhr").hidden = !zeigen;
    if (!zeigen) return;
    const verbraucht = p.summe + (p.start ? Date.now() / 1000 + zeitversatz - p.start : 0);
    const rest = p.minuten ? p.minuten * 60 - verbraucht : verbraucht;
    const s = Math.abs(p.minuten ? Math.ceil(rest) : Math.floor(rest));
    const text = `${rest < 0 ? "+" : ""}${s >= 3600 ? `${Math.floor(s / 3600)}:${String(Math.floor(s / 60) % 60).padStart(2, "0")}`
      : Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
    if ($("kf-zeit").textContent !== text) $("kf-zeit").textContent = text;
    $("kf-uhr").classList.toggle("knapp", Boolean(p.minuten) && rest < 300 && rest >= 0);
    $("kf-uhr").classList.toggle("drueber", rest < 0);
    $("kf-uhr").querySelector("button").textContent = p.start ? "Pause" : "Weiter";
    $("kf-uhr").querySelector("button").className = p.start ? "knopf-hell" : "pille";
  }

  // --- Ansichten ----------------------------------------------------------------
  const seite = (nr) => `<img src="${esc(mitToken("/seite", { nr, v: stand.versuch.papier.abgabe.zeit }))}" alt="Seite ${nr} deiner Abgabe" loading="lazy">`;
  // Rahmen nur bei PDF-Abgaben: Auf Fotos liegt das Blatt nie genau so wie auf dem Bogen
  function seiteMitFeld(nr, aufgabe) {
    const p = stand.versuch.papier;
    const hier = p.abgabe.pdf ? stand.felder.filter((f) => f.aufgabe === aufgabe && f.blatt === p.lesung.blaetter[nr]) : [];
    return `<div class="kf-bild">${seite(nr).replace('loading="lazy"', "")}${hier.map((f) =>
      `<span class="kf-feld" style="left:${f.x * 100}%;top:${f.y * 100}%;width:${f.b * 100}%;height:${f.h * 100}%"></span>`).join("")}</div>`;
  }
  const zone = (text) => `<div class="kf-zone" data-zone><p>${text}</p>
    <button type="button" class="pille" data-kf="datei">Datei auswählen</button>
    <p class="klein">PDF oder Fotos. Du kannst sie auch hierher ziehen.</p></div>`;

  const begonnen = () => { const p = stand.versuch.papier; return Boolean(p.start || p.summe); };
  // Wie im Hörsaal: Bis zum Beginn liegt nur das Deckblatt offen. Altklausuren haben keins, dort verdeckt die Karte alles.
  function deckblatt() {
    const p = stand.versuch.papier;
    return `<div class="kf-deckblatt ${p.original ? "voll" : ""}"><div>
      <h2>Bereit?</h2><p>Lege zuerst Papier oder iPad bereit. Die Aufgaben erscheinen hier, sobald die Uhr läuft.</p>
      <label class="kf-minuten">Zeit in Minuten <input class="eingabe" id="kf-minuten" type="number" min="0" max="600" step="1"
        value="${p.minuten || ""}" placeholder="ohne Limit"></label>
      <button type="button" class="pille" data-kf="uhr">Klausur beginnen</button></div></div>`;
  }
  function schreiben() {
    const fund = stand.gefunden;
    return `<section class="kf-papier ${begonnen() ? "" : "zu"}">${begonnen() ? "" : deckblatt()}<iframe title="Klausurbogen" src="${esc(mitToken("/bogen"))}"></iframe></section>
      <aside class="kf-seite">
        <section><h2>1. Schreiben</h2>
          <button type="button" class="knopf-hell" data-weg="oeffnen">Zum Drucken öffnen</button>
          <button type="button" class="knopf-hell" data-weg="tablet">Aufs iPad legen</button>
          ${wege.goodnotes ? '<button type="button" class="knopf-hell" data-weg="goodnotes">An GoodNotes schicken</button>' : ""}
          ${wege.remarkable ? '<button type="button" class="knopf-hell" data-weg="remarkable">Ans reMarkable schicken</button>' : ""}
          ${stand.versuch.papier.geteilt ? `<p class="klein">Liegt in <b>${esc(stand.ordner)}</b>. Öffne die Datei auf dem iPad in „Dateien“ und
            schreibe hinein, oder importiere sie in deine Notiz-App und exportiere sie danach als PDF in diesen Ordner. Lass
            <b>${esc(stand.versuch.papier.code)}</b> im Dateinamen stehen.</p>`
            : `<p class="klein">${stand.ordner ? `„Aufs iPad legen“ kopiert den Bogen nach <b>${esc(stand.ordner)}</b>.` : "Kein iCloud Drive gefunden. Wähle einen Ordner, den dein Tablet auch sieht, oder öffne den Bogen zum Drucken und schicke ihn in der Vorschau über „Teilen“ per AirDrop ans iPad."}</p>`}
          <button type="button" class="kf-link" data-weg="ordner">Anderen Ordner wählen</button></section>
        <section><h2>2. Abgeben</h2>
          ${fund ? `<div class="kf-fund"><p><b>Deine Klausur ist da</b><br><span class="klein">„${esc(fund.name)}“ in ${esc(fund.ordner)}, zuletzt geändert um
            ${new Date(fund.zeit * 1000).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" })} Uhr</span></p>
            <button type="button" class="pille" data-kf="gefunden">Diese abgeben</button></div>` : ""}
          ${zone("Fertig? Gib deine bearbeitete Klausur hier ab.")}
          ${stand.airdrop ? `<p class="klein"><b>Vom iPad per AirDrop:</b> In der Notiz-App als PDF exportieren, AirDrop wählen und an diesen Mac
              senden. StudyHub findet sie in „Downloads“ und fragt hier, ob du sie abgeben willst.</p>
            <button type="button" class="kf-link" data-weg="airdrop-aus">„Downloads“ nicht mehr durchsuchen</button>`
            : `<button type="button" class="knopf-hell" data-weg="airdrop">Vom iPad per AirDrop abgeben</button>
            <p class="klein">StudyHub sucht deine Klausur dann von selbst in „Downloads“. macOS fragt dafür einmal um Erlaubnis.</p>`}</section>
        <button type="button" class="kf-link" data-kf="verwerfen">Klausur verwerfen</button>
      </aside>`;
  }

  function warten(titel, text) {
    const anzahl = stand.versuch.papier?.abgabe?.seiten || 0;
    return `<section class="kf-warten"><div class="kf-stapel" aria-hidden="true">${anzahl ? Array.from({ length: Math.min(3, anzahl) }, (_, n) => seite(n + 1)).join("") : ""}</div>
      <h2 role="status">${titel}</h2><p>${text}</p></section>`;
  }

  function abgegeben() {
    const a = stand.versuch.papier.abgabe;
    return `<section class="kf-pruefen"><header><div><h2>Ist alles da?</h2>
        <p>${a.seiten} ${a.seiten === 1 ? "Seite" : "Seiten"} aus „${esc(a.name)}“. Prüfe, ob deine Schrift auf jeder Seite zu sehen ist. Die Reihenfolge ist egal.</p>
        ${a.leer ? '<p class="kf-warnung">Hier ist kaum Schrift zu sehen. Ist das der leere Bogen? Exportiere dann die beschriebene Fassung in deiner Notiz-App neu und gib sie unten noch einmal ab.</p>' : ""}</div>
        <button type="button" class="pille" data-kf="lesen">Handschrift lesen</button></header>
      <div class="kf-raster">${Array.from({ length: a.seiten }, (_, n) => `<figure>${seite(n + 1)}<figcaption>${n + 1}</figcaption></figure>`).join("")}</div>
      <details><summary>Etwas fehlt oder falsche Datei</summary>${zone("Neue Fassung abgeben. Sie ersetzt die bisherige.")}</details></section>`;
  }

  // Bogenblätter mit Schreibfeldern, die in der Abgabe nicht aufgetaucht sind. Ohne erkannte Blattnummern keine Aussage.
  function fehlendeBlaetter() {
    const gefunden = new Set(Object.values(stand.versuch.papier.lesung.blaetter));
    if (![...gefunden].some((b) => b > 0)) return [];
    return [...new Set(stand.felder.map((f) => f.blatt))].filter((b) => !gefunden.has(b)).sort((x, y) => x - y);
  }

  const nummer = (i) => esc(stand.versuch.aufgaben[i].nummer || i + 1);
  function kontrolle() {
    const v = stand.versuch;
    const lesung = v.papier.lesung;
    const offen = lesung.antworten.filter((a) => a.unsicher.length).length;
    const fehlend = fehlendeBlaetter();
    return `<nav class="kf-liste" aria-label="Aufgaben">${v.aufgaben.map((_, i) => {
      const a = lesung.antworten[i];
      return `<button type="button" data-aufgabe="${i}" aria-current="${i === auswahl}">${nummer(i)}
        ${a.unsicher.length ? '<span class="kf-marke unsicher" title="Unsicher gelesen">?</span>' : ""}
        ${a.gestrichen ? '<span class="kf-marke" title="Durchgestrichen">–</span>' : !v.antworten[i].trim() ? '<span class="kf-marke" title="Keine Antwort">leer</span>' : ""}</button>`;
    }).join("")}</nav>
    <section class="kf-blick" id="kf-blick"></section>
    <aside class="kf-seite">
      <section id="kf-antwort"></section>
      <section class="kf-schluss"><p class="klein">${offen ? `Bei ${offen} ${offen === 1 ? "Aufgabe war" : "Aufgaben war"} die Schrift unsicher. Schau dort zuerst hin.` : "Keine Stelle war unsicher."}
        Das Lesen von Handschrift ist neu und noch wenig erprobt. Vergleiche vor allem Zahlen, bewertet wird genau dieser Text.</p>
        ${fehlend.length ? `<p class="kf-warnung">${fehlend.length === 1 ? `Blatt ${fehlend[0]} fehlt` : `Die Blätter ${fehlend.join(", ")} fehlen`} in deiner Abgabe. Leer gelassen oder vergessen?</p>` : ""}
        ${lesung.fremd ? '<p class="kf-warnung">Auf den Blättern steht die Kennung einer anderen Klausur. Ist es die richtige Datei?</p>' : ""}
        <button type="button" class="pille" data-kf="bewerten">Stimmt so, bewerten</button>
        <details><summary>Neu abgeben oder neu lesen</summary><button type="button" class="knopf-hell" data-kf="lesen">Noch einmal lesen</button>
          ${zone("Neue Fassung abgeben. Deine Korrekturen gehen dabei verloren.")}</details></section>
    </aside>`;
  }
  function aufgabeZeigen(i) {
    auswahl = i;
    gesehen.add(i);
    const v = stand.versuch;
    const aufgabe = v.aufgaben[i];
    const a = v.papier.lesung.antworten[i];
    document.querySelectorAll(".kf-liste button").forEach((b) => b.setAttribute("aria-current", String(Number(b.dataset.aufgabe) === i)));
    $("kf-blick").innerHTML = a.bilder.length ? a.bilder.map((nr) => seiteMitFeld(nr, i)).join("")
      : `<p class="kf-hinweis">${v.antworten[i].trim() ? "Das Blatt zu dieser Antwort wurde nicht erkannt. Hier sind alle Seiten." : "Zu dieser Aufgabe wurde nichts gefunden. Steht sie doch auf einem Blatt?"}</p>${Array.from({ length: v.papier.abgabe.seiten }, (_, n) => seite(n + 1)).join("")}`;
    $("kf-blick").scrollTop = 0;
    // Direkt zum Antwortfeld springen, sobald die Seite geladen ist
    const feld = $("kf-blick").querySelector(".kf-feld");
    const bild = feld?.parentElement.querySelector("img");
    const springen = () => { $("kf-blick").scrollTop = Math.max(0, feld.getBoundingClientRect().top - $("kf-blick").getBoundingClientRect().top + $("kf-blick").scrollTop - 90); };
    if (feld) { if (bild.complete) springen(); else bild.addEventListener("load", springen, { once: true }); }
    const gewaehlt = v.antworten[i].split(",");
    $("kf-antwort").innerHTML = `<h2>Aufgabe ${nummer(i)}</h2><p class="kf-frage">${formelText(esc(aufgabe.frage))}</p>
      ${a.unsicher.length ? `<div class="kf-warnung"><b>Unsicher gelesen</b><ul>${a.unsicher.map((u) => `<li>${esc(u)}</li>`).join("")}</ul></div>` : ""}
      ${a.zeichnung ? '<p class="klein">Deine Zeichnung wird bei der Bewertung als Bild angesehen. Die Beschreibung hier muss nicht vollständig sein.</p>' : ""}
      ${a.gestrichen ? '<p class="klein">Als ganz durchgestrichen erkannt, zählt nicht. Trage den Text ein, falls das falsch ist.</p>' : ""}
      ${aufgabe.optionen?.length ? `<fieldset class="klausur-optionen"><legend class="sr-only">Angekreuzt</legend>${aufgabe.optionen.map((o, n) =>
        `<label class="klausur-option"><input type="checkbox" value="${n}" ${gewaehlt.includes(String(n)) ? "checked" : ""}> ${formelText(esc(o))}</label>`).join("")}</fieldset>`
        : `<label>${aufgabe.zahl ? "Dein Ergebnis" : "So wurde es gelesen"}
          <textarea class="eingabe" rows="${aufgabe.zahl ? 1 : 12}" maxlength="4000" spellcheck="false">${esc(v.antworten[i])}</textarea></label>`}
      <div class="kf-blaettern"><button type="button" class="knopf-hell" data-blaettern="-1" ${i ? "" : "disabled"}>Zurück</button>
        <button type="button" class="knopf-hell" data-blaettern="1" ${i < v.aufgaben.length - 1 ? "" : "disabled"}>Nächste Aufgabe</button></div>`;
  }

  function ergebnis() {
    const v = stand.versuch;
    const e = stand.ergebnis;
    return `<section class="kf-ergebnis">${AUSPACKEN.karte(e, v.id)}
      <div id="kf-danach" ${e.verdeckt ? "hidden" : ""}>${v.papier ? `<p class="kf-aktionen">
        <button type="button" class="pille" data-kf="korrektur">Korrigierte Klausur als PDF</button></p>
        <iframe class="kf-korrektur" title="Korrigierte Klausur" ${e.verdeckt ? "" : `src="${esc(mitToken("/korrektur"))}"`}></iframe>` : ""}
        <p class="klein">Fehlerarten, Musterlösungen und Nachüben findest du in StudyHub im Tab „Probeklausur“.</p></div></section>`;
  }

  let gezeigt = "";
  const beginn = () => Boolean(stand.versuch?.papier && begonnen());
  function zeichnen() {
    if (!stand) return;
    const v = stand.versuch;
    const p = phase();
    $("kf-titel").textContent = v?.titel || "Klausur";
    $("kf-kurs").textContent = [kurs, v?.papier?.code].filter(Boolean).join(" · ");
    document.title = `${v?.titel || "Klausur"} · StudyHub`;
    uhr();
    // Nur neu aufbauen, wenn sich etwas Sichtbares ändert: Der Bogen soll beim Lesen nicht zurückspringen
    const laeuft = arbeit || (stand.arbeitet && p !== "ergebnis" && v?.papier ? (v.abgegeben ? "bewerten" : "lesen") : "");
    const bild = JSON.stringify([p, laeuft, v?.id, v?.papier?.abgabe, v?.papier?.lesung?.zeit, v?.papier?.geteilt, stand.airdrop, stand.gefunden, stand.ordner, beginn(), wege, stand.ergebnis?.verdeckt]);
    if (bild === gezeigt) return;
    const seitenwechsel = JSON.parse(gezeigt || "[]")[0] !== p || JSON.parse(gezeigt || "[]")[1] !== laeuft;
    gezeigt = bild;
    if (p === "schreiben" && !laeuft && !seitenwechsel && begonnen() === !haupt.querySelector(".zu") && haupt.querySelector("iframe")) {
      const neu = document.createElement("div");
      neu.innerHTML = schreiben();
      haupt.querySelector(".kf-seite").replaceWith(neu.querySelector(".kf-seite"));
      return;
    }
    haupt.className = `kf-haupt ${laeuft ? "wartet" : p}`;
    document.querySelector('[data-kf="ruhe"]').hidden = p !== "schreiben" || Boolean(laeuft) || !begonnen();
    if (laeuft === "abgeben") haupt.innerHTML = warten("Klausur wird übernommen …", "Die Seiten werden vorbereitet.");
    else if (laeuft === "lesen") haupt.innerHTML = warten("Deine Handschrift wird gelesen …", "Bei langen Klausuren dauert das ein paar Minuten. Du kannst das Fenster schließen, es läuft weiter.");
    else if (laeuft === "bewerten") haupt.innerHTML = warten("Deine Klausur wird bewertet …", "Jeder Lösungsschritt wird einzeln geprüft. Gleich liegt dein Ergebnis hier, verdeckt.");
    else if (p === "schreiben") haupt.innerHTML = schreiben();
    else if (p === "abgegeben") haupt.innerHTML = abgegeben();
    else if (p === "kontrolle") {
      haupt.innerHTML = kontrolle();
      if (seitenwechsel) gesehen = new Set();
      const erste = v.papier.lesung.antworten.findIndex((a) => a.unsicher.length);
      aufgabeZeigen(seitenwechsel ? Math.max(0, erste) : Math.min(auswahl, v.aufgaben.length - 1));
    } else if (p === "ergebnis") haupt.innerHTML = ergebnis();
    else haupt.innerHTML = '<section class="kf-warten"><h2>Keine laufende Klausur</h2><p>Starte sie in StudyHub im Tab „Probeklausur“ mit „Papier und iPad“.</p></section>';
  }

  // --- Eingaben -------------------------------------------------------------------
  function abgeben(dateien) {
    const liste = [...dateien];
    if (!liste.length || !["schreiben", "abgegeben", "kontrolle"].includes(phase())) return;
    ausfuehren("abgeben", () => {
      const body = new FormData();
      liste.forEach((d) => body.append("files", d));
      return api(adresse("/abgeben", { id: stand.versuch.id }), { method: "POST", body });
    });
  }
  const lokal = (pfade) => ausfuehren("abgeben", () => senden("/abgeben-lokal", { pfade }));
  const lesen = () => ausfuehren("lesen", () => senden("/lesen"));

  async function dateiWaehlen() {
    if (window.pywebview?.api?.pick_files) {
      const pfade = await window.pywebview.api.pick_files();
      if (pfade?.length) lokal(pfade);
      return;
    }
    const feld = Object.assign(document.createElement("input"), { type: "file", multiple: true, accept: ".pdf,.jpg,.jpeg,.png,.heic", hidden: true });
    document.body.append(feld);
    feld.addEventListener("change", () => { abgeben(feld.files); feld.remove(); });
    feld.click();
  }

  function sichern() {
    clearTimeout(speicherUhr);
    if (!speicherUhr) return speichern;
    speicherUhr = null;
    const body = { id: stand.versuch.id, antworten: [...stand.versuch.antworten] };
    speichern = speichern.then(() => fetch(`/api/reader/probeklausur?${new URLSearchParams({ kurs })}`, { method: "PATCH",
      headers: { "x-app-token": token, "content-type": "application/json" }, body: JSON.stringify(body) }))
      .then((r) => { if (!r.ok) throw new Error(); }).catch(() => melden("Zwischenspeichern fehlgeschlagen. Die Eingabe bleibt in diesem Fenster erhalten."));
    return speichern;
  }
  async function bewerten(el) {
    // Bewertet wird der Text: unleserliche Stellen vorher einmal zeigen, aber nicht erzwingen
    const v = stand.versuch;
    const luecke = v.antworten.findIndex((a) => a.includes("[?]"));
    const ungesehen = v.papier.lesung.antworten.findIndex((a, i) => a.unsicher.length && !gesehen.has(i));
    const stelle = luecke >= 0 ? luecke : ungesehen;
    if (stelle >= 0 && !el.dataset.sicher) {
      aufgabeZeigen(stelle);
      if (luecke >= 0) { // ungesehene Stellen kommen beim nächsten Klick der Reihe nach
        el.dataset.sicher = "1";
        el.textContent = "Trotzdem bewerten";
      }
      const name = v.aufgaben[stelle].nummer || stelle + 1;
      melden(luecke >= 0 ? `Bei Aufgabe ${name} steht noch [?]. Trage ein, was du geschrieben hast, sonst zählt die Stelle als unlesbar.`
        : `Aufgabe ${name} war schwer zu lesen. Vergleiche sie kurz mit deiner Seite und klicke dann noch einmal auf „Stimmt so, bewerten“.`);
      return;
    }
    await sichern();
    ausfuehren("bewerten", async () => {
      await api(`/api/reader/probeklausur/auswerten?${new URLSearchParams({ kurs })}`, { method: "POST",
        body: { id: stand.versuch.id, antworten: stand.versuch.antworten, geraten: stand.versuch.geraten || [] } });
      return api(adresse());
    });
  }

  const KLICKS = {
    uhr: () => {
      const feld = $("kf-minuten");
      if (feld && !feld.reportValidity()) return;
      return senden("/uhr", { laeuft: !stand.versuch.papier.start, ...(feld ? { minuten: Number(feld.value) || 0 } : {}) }).then((neu) => {
        uebernehmen(neu);
        // Beim Beginn vom Deckblatt zum ersten Aufgabenblatt
        const rahmen = feld && haupt.querySelector(".kf-papier iframe");
        rahmen?.addEventListener("load", () => rahmen.contentDocument?.querySelectorAll(".blatt")[1]?.scrollIntoView(), { once: true });
      });
    },
    ruhe: (el) => el.setAttribute("aria-pressed", String(document.body.classList.toggle("kf-ruhe"))),
    vollbild: () => {
      const voll = document.body.classList.toggle("kf-voll");
      if (window.pywebview?.api?.fullscreen) return window.pywebview.api.fullscreen(voll);
      return voll ? document.documentElement.requestFullscreen() : document.exitFullscreen();
    },
    datei: dateiWaehlen,
    gefunden: () => lokal([]),
    lesen,
    bewerten,
    korrektur: async (el) => {
      el.disabled = true;
      try { await senden("/korrektur"); } finally { el.disabled = false; }
    },
    verwerfen: async (el) => {
      if (!el.dataset.sicher) {
        el.dataset.sicher = "1";
        el.textContent = "Wirklich verwerfen? Zeit und Abgabe gehen verloren.";
        return;
      }
      uebernehmen(await api(adresse("", { id: stand.versuch.id }), { method: "DELETE" }));
      window.pywebview?.api?.close?.();
    },
  };

  document.addEventListener("click", async (event) => {
    const el = event.target.closest("[data-kf], [data-weg], [data-aufgabe], [data-blaettern], [data-ausp-oeffnen], [data-ausp-wertung]");
    if (!el) return;
    try {
      if (el.dataset.kf) { if (el.dataset.kf !== "verwerfen") melden(""); await KLICKS[el.dataset.kf](el); }
      else if (el.dataset.weg) {
        el.disabled = true;
        melden("");
        try { uebernehmen(await senden("/weg", { weg: el.dataset.weg })); } finally { el.disabled = false; }
      } else if (el.hasAttribute("data-ausp-oeffnen")) {
        await AUSPACKEN.oeffnen(el, async () => {
          stand = await senden("/auspacken");
          return stand.ergebnis;
        }, () => {
          $("kf-danach").hidden = false;
          const korrektur = document.querySelector(".kf-korrektur");
          if (korrektur) korrektur.src = mitToken("/korrektur");
          gezeigt = "";
        });
      } else if (el.dataset.auspWertung) AUSPACKEN.umschalten(el, () => stand.ergebnis);
      else aufgabeZeigen(el.dataset.aufgabe != null ? Number(el.dataset.aufgabe) : auswahl + Number(el.dataset.blaettern));
    } catch (error) { melden(error.message); }
  });
  $("kf-haupt").addEventListener("input", (event) => {
    if (!event.target.closest("#kf-antwort")) return;
    const feld = event.target;
    stand.versuch.antworten[auswahl] = feld.type === "checkbox"
      ? [...feld.closest("fieldset").querySelectorAll(":checked")].map((o) => o.value).join(",") : feld.value;
    clearTimeout(speicherUhr);
    speicherUhr = setTimeout(sichern, 400);
  });
  // Abgelegte Dateien immer abfangen: WebKit würde sie sonst anstelle der Klausur öffnen
  document.addEventListener("dragover", (e) => { e.preventDefault(); document.body.classList.add("kf-zieht"); });
  document.addEventListener("dragleave", (e) => { if (!e.relatedTarget) document.body.classList.remove("kf-zieht"); });
  document.addEventListener("drop", (e) => {
    e.preventDefault();
    document.body.classList.remove("kf-zieht");
    abgeben(e.dataTransfer?.files || []);
  });
  window.addEventListener("pagehide", sichern);

  // Einspruch: Die Knöpfe stehen in der korrigierten Klausur (eigenes Dokument, gleiche Herkunft)
  const einspruch = $("kf-einspruch");
  function einspruchZeigen(i) {
    const v = stand.versuch;
    const auswahlAufgabe = Boolean(v.aufgaben[i].optionen?.length);
    einspruch.dataset.aufgabe = i;
    $("kf-einspruch-titel").textContent = `Einspruch zu Aufgabe ${v.aufgaben[i].nummer || i + 1}`;
    $("kf-einspruch-antwort").hidden = auswahlAufgabe;
    $("kf-einspruch-optionen").innerHTML = (v.aufgaben[i].optionen || []).map((o, n) => `<label class="klausur-option">
      <input type="checkbox" value="${n}" ${v.antworten[i].split(",").includes(String(n)) ? "checked" : ""}> ${formelText(esc(o))}</label>`).join("");
    $("kf-einspruch-text").value = v.antworten[i];
    $("kf-einspruch-grund").value = "";
    $("kf-einspruch-grund-feld").hidden = auswahlAufgabe || Boolean(v.aufgaben[i].zahl);
    $("kf-einspruch-fehler").textContent = "";
    einspruch.showModal();
  }
  haupt.addEventListener("load", (event) => {
    if (!event.target.classList?.contains("kf-korrektur")) return;
    event.target.contentDocument?.addEventListener("click", (klick) => {
      const knopf = klick.target.closest("[data-einspruch]");
      if (knopf) einspruchZeigen(Number(knopf.dataset.einspruch));
    });
  }, true);
  einspruch.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (event.submitter?.value === "abbrechen") return einspruch.close();
    const i = Number(einspruch.dataset.aufgabe);
    const knopf = event.submitter;
    const antwort = stand.versuch.aufgaben[i].optionen?.length
      ? [...$("kf-einspruch-optionen").querySelectorAll(":checked")].map((o) => o.value).join(",") : $("kf-einspruch-text").value;
    const vorher = stand.versuch.bewertung[i].punkte;
    const alt = stand.versuch.bewertung;
    knopf.disabled = true;
    knopf.textContent = "Wird neu bewertet, bis zu 20 Sekunden …";
    $("kf-einspruch-fehler").textContent = "";
    try {
      const neu = await senden("/einspruch", { aufgabe: i, antwort, grund: $("kf-einspruch-grund").value });
      const rahmen = document.querySelector(".kf-korrektur");
      const lage = rahmen.contentWindow.scrollY;
      stand = neu;
      document.querySelector(".kf-ergebnis > .ausp").outerHTML = AUSPACKEN.karte(neu.ergebnis, neu.versuch.id);
      rahmen.addEventListener("load", () => rahmen.contentWindow.scrollTo(0, lage), { once: true });
      rahmen.src = mitToken("/korrektur", { v: Date.now() });
      const jetzt = neu.versuch.bewertung[i].punkte;
      einspruch.close();
      const p = (wert) => String(wert).replace(".", ",");
      const folgen = neu.versuch.bewertung.flatMap((b, n) => n !== i && b.punkte !== alt[n].punkte
        ? [`Aufgabe ${neu.versuch.aufgaben[n].nummer || n + 1}: ${p(alt[n].punkte)} → ${p(b.punkte)}`] : []);
      melden((jetzt == null ? "Neu bewertet." : jetzt === vorher ? "Neu bewertet, die Punkte bleiben gleich."
        : `Neu bewertet: ${p(vorher)} → ${p(jetzt)} Punkte.`) + (folgen.length ? ` Folgefehler angepasst, ${folgen.join(", ")}.` : ""), true);
    } catch (error) { $("kf-einspruch-fehler").textContent = error.message; }
    knopf.disabled = false;
    knopf.textContent = "Neu bewerten";
  });

  setInterval(uhr, 250);
  // Lesen oder Bewerten läuft auf dem Server weiter, auch wenn das Fenster zwischendurch zu war
  setInterval(() => { if (!arbeit && stand?.arbeitet && phase() !== "ergebnis") laden(); }, 3000);
  // Beim Schreiben nachsehen, ob die beschriebene Fassung im Austauschordner oder in „Downloads“ angekommen ist
  const nachsehen = () => { if (stand && !arbeit && phase() === "schreiben" && (stand.versuch.papier.geteilt || stand.airdrop)) laden(); };
  setInterval(() => { if (!document.hidden) nachsehen(); }, 5000);
  window.addEventListener("focus", nachsehen); // zurück vom Finder: nicht erst auf die nächste Runde warten
  document.addEventListener("visibilitychange", () => { if (!document.hidden) nachsehen(); });
  api(adresse("/wege")).then((w) => { wege = w; zeichnen(); }).catch(() => {});
  laden();
})();
