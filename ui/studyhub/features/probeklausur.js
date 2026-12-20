const PROBEKLAUSUR = (() => {
  const kurse = new Map();
  const url = (kurs, aktion = "") => `/api/reader/probeklausur${aktion}?kurs=${encodeURIComponent(kurs)}`;
  const aktiv = (kurs) => {
    const route = aktuelleRoute();
    return route.tab === "probeklausur" && MODUL_DETAILS[route.modul]?.kurs === kurs;
  };
  const zeichneNeu = (kurs) => { if (aktiv(kurs)) neuZeichnen(); };
  const sekunden = (stand) => stand.versuch?.modus === "sofort"
    ? Infinity : Math.max(0, Math.ceil((stand.frist - performance.now()) / 1000));
  function uebernehmen(stand, antwort) {
    stand.versuch = antwort.versuch;
    if (antwort.vorlage) stand.vorlage = antwort.vorlage;
    if (antwort.kacheln) stand.kacheln = antwort.kacheln;
    stand.frist = performance.now() + (antwort.versuch?.ende - antwort.serverzeit) * 1000;
  }
  const zeit = (rest) => `${Math.floor(rest / 60)}:${String(rest % 60).padStart(2, "0")}`;
  const urteile = { richtig: "Richtig", teilweise: "Teilweise richtig", falsch: "Falsch", offen: "Offen" };

  async function laden(kurs, stand) {
    try {
      uebernehmen(stand, await api(url(kurs)));
    } catch (error) {
      stand.fehler = error.message;
    } finally {
      stand.laden = false;
      zeichneNeu(kurs);
    }
  }

  function zeichnen(_modul, details) {
    const kurs = details.kurs;
    if (!kurse.has(kurs)) {
      const stand = { laden: true, versuch: null, fehler: "", beschaeftigt: false, modus: "klausur",
        entwurf: Promise.resolve() };
      kurse.set(kurs, stand);
      laden(kurs, stand);
    }
    const stand = kurse.get(kurs);
    const v = stand.versuch;
    const fehler = stand.fehler ? `<p role="alert">${esc(stand.fehler)}</p>` : "";
    if (stand.laden) return '<div class="platzhalter glas"><p>Probeklausur lädt …</p></div>';
    const ansicht = stand.ansicht ?? (v && !v.bewertung ? "versuch" : "uebersicht");
    if (!v || ansicht === "uebersicht") return uebersicht(kurs, stand, fehler);
    const rest = sekunden(stand);
    const abgelaufen = rest === 0;
    const sofort = v.modus === "sofort";
    const fertig = v.bewertung !== null;
    const aufgaben = v.aufgaben.map((aufgabe, index) => {
      const note = v.bewertung?.[index] || v.sofortfeedback?.[index];
      const editierbar = !v.abgegeben && !abgelaufen && !stand.beschaeftigt && !note;
      return `<li class="glas klausur-karte klausur-aufgabe" data-klausur-aufgabe="${index}">
        <header class="klausur-kopf"><h3>Aufgabe ${index + 1}</h3>
          ${aufgabe.punkte ? `<span class="badge">${aufgabe.punkte} Punkte</span>` : ""}</header>
        <p class="klausur-frage">${esc(aufgabe.frage)}</p>
        ${(note || v.abgegeben || abgelaufen) && aufgabe.quelle ? `<p class="klein">Quelle: ${esc(aufgabe.quelle)}</p>` : ""}
        ${aufgabe.optionen?.length ? `<fieldset class="klausur-optionen" ${editierbar ? "" : "disabled"}>
          <legend class="sr-only">Antwortoptionen für Aufgabe ${index + 1}</legend>
          ${aufgabe.optionen.map((option, number) => `<label class="klausur-option">
            <input type="checkbox" data-klausur-antwort="${index}" value="${number}"
              ${v.antworten[index].split(",").includes(String(number)) ? "checked" : ""}>
            ${esc(option)}</label>`).join("")}</fieldset>`
          : `<label>Antwort zu Aufgabe ${index + 1}
            <textarea class="eingabe" rows="4" maxlength="4000" data-klausur-antwort="${index}" ${editierbar ? "" : "readonly"}>${esc(v.antworten[index])}</textarea>
          </label>`}
        ${sofort && !note && !v.abgegeben ? `<button class="knopf-hell" data-klausur-pruefen="${index}" ${stand.beschaeftigt ? "disabled" : ""}>Antwort prüfen</button>` : ""}
        ${note ? `<div class="reader-urteil urteil-${esc(note.urteil)}" tabindex="-1">
          <p><b>${urteile[note.urteil]}</b> · ${esc(note.rueckmeldung || "")}
            ${note.max_punkte ? ` · ${note.punkte}/${note.max_punkte} Punkte` : ""}</p>
          ${note.musterantwort ? `<p><b>Lösungsweg</b> ${esc(note.musterantwort)}</p>` : ""}
          ${note.fehlerpool ? '<p class="klein">Im Fehlerpool gespeichert und für verbundene KI-Clients verfügbar.</p>' : ""}
        </div>` : ""}
      </li>`;
    }).join("");
    const status = fertig
      ? `${v.bewertung.filter((item) => item.urteil === "richtig").length} von ${v.aufgaben.length} richtig${v.gesamtpunkte ? ` · ${v.bewertung.reduce((sum, item) => sum + item.punkte, 0)}/${v.gesamtpunkte} Punkte` : ""}`
      : v.abgegeben ? "Abgegeben" : sofort
        ? `${Object.keys(v.sofortfeedback || {}).length} von ${v.aufgaben.length} geprüft`
        : abgelaufen ? "Zeit abgelaufen" : `Restzeit <b data-klausur-uhr>${zeit(rest)}</b>`;
    return `<section class="tab-inhalt klausur" data-klausur-kurs="${esc(kurs)}">
      <header class="klausur-karte klausur-kopf glas">
        <button class="knopf-hell" data-klausur-zurueck title="${sofort ? "Antworten bleiben gespeichert" : "Die Zeit läuft weiter"}">← Übersicht</button>
        <h2>${icon("probeklausur", 22)} ${esc(v.titel || (sofort ? "Sofortfeedback" : "Probeklausur"))}</h2><span class="badge">${status}</span>
      </header>
      <ol class="klausur-aufgaben">${aufgaben}</ol>
      ${fehler}<p role="status" data-klausur-speicher></p>
      ${fertig
        ? `<button class="knopf-hell" data-klausur-zurueck>← Zurück zur Übersicht</button>`
        : `<form data-klausur-auswerten><button class="pille" ${stand.beschaeftigt ? "disabled" : ""}>
          ${stand.beschaeftigt ? "Wird ausgewertet …" : v.abgegeben || abgelaufen ? "Auswerten" : sofort ? "Übung abschließen" : "Abgeben und auswerten"}
        </button></form>`}
    </section>`;
  }

  function kachel(kurs, stand, k, gesperrt) {
    const prozent = (wert) => (wert == null ? "–" : `${wert} %`);
    const status = k.laufend
      ? `<progress max="${k.gesamt}" value="${k.beantwortet}"></progress>
         <p class="kachel-info">Läuft: ${k.beantwortet} von ${k.gesamt} Aufgaben beantwortet</p>`
      : k.versuche
        ? `<p class="kachel-info"><b>Bestes ${prozent(k.bester)}</b> · Letztes ${prozent(k.letzter)}<br>
           ${k.versuche} ${k.versuche === 1 ? "Versuch" : "Versuche"}</p>`
        : '<p class="kachel-info">Noch nicht gemacht</p>';
    const grund = !k.passt ? "Passt nicht zum aktuellen Layout" : gesperrt ? "Erst die laufende Probeklausur beenden" : "";
    const knopf = k.laufend
      ? '<button class="knopf-hell" data-klausur-zeigen>Fortsetzen</button>'
      : `<form data-klausur-start data-kurs="${esc(kurs)}" data-entwurf="${esc(k.id)}">
          <button class="knopf-hell" ${grund || stand.beschaeftigt ? "disabled" : ""} ${grund ? `title="${esc(grund)}"` : ""}>
            ${k.versuche ? "Nochmal" : "Starten"}</button></form>`;
    return `<article class="kachel glas" data-klausur-kurs="${esc(kurs)}">
      <h3>${esc(k.titel)}</h3>
      <p class="kachel-info">${k.aufgaben} ${k.aufgaben === 1 ? "Aufgabe" : "Aufgaben"}</p>
      ${status}${grund && !k.laufend ? `<p class="klein">${esc(grund)}</p>` : ""}
      <div class="kachel-fuss">${knopf}</div></article>`;
  }

  function uebersicht(kurs, stand, fehler) {
    const v = stand.versuch;
    const vorlage = stand.vorlage;
    const layout = vorlage?.layout;
    const kacheln = stand.kacheln ?? [];
    const laufend = v && !v.bewertung;
    const fremdLaufend = laufend && !kacheln.some((k) => k.laufend);
    const zeile = fremdLaufend
      ? `<p><b>${v.modus === "sofort" ? "Eine Übung" : "Eine Probeklausur"} läuft${v.abgegeben ? " (abgegeben, noch nicht ausgewertet)" : ""}.</b></p>
         <button class="knopf-hell" data-klausur-zeigen>${v.abgegeben ? "Auswerten" : "Fortsetzen"}</button>`
      : v?.bewertung ? `<p>${v.modus === "sofort" ? "Letzte Übung" : "Letzte Probeklausur"}: ${esc(ergebnis(v))}</p>
         <button class="knopf-hell" data-klausur-zeigen>Ergebnis ansehen</button>` : "";
    return `<section class="platzhalter glas" data-klausur-kurs="${esc(kurs)}"><h2>Probeklausur</h2>
      ${layout ? `<p>${layout.minuten} Minuten · ${layout.punkte} Punkte · Layoutversion ${vorlage.revision}</p>`
        : '<p>Für diesen Kurs fehlt ein belegtes Klausurlayout. Gib Claude oder einem anderen MCP-Client die Altklausur, das Mock-Examen und deine Lernstrategie. Fehlende Angaben kann der Client bei dir erfragen.</p>'}
      ${layout && !kacheln.length ? '<p>Das Layout ist bereit. Lass im KI-Client einen dazu passenden Klausurentwurf speichern. Jeder Entwurf erscheint hier als eigene Probeklausur.</p>' : ""}
      ${!laufend && kacheln.length ? `<div class="klausur-modus">
        <div class="segment" role="group" aria-label="Übungsmodus">
          <button type="button" class="segment-knopf" data-klausur-modus="klausur" aria-pressed="${stand.modus === "klausur"}">Klausurmodus</button>
          <button type="button" class="segment-knopf" data-klausur-modus="sofort" aria-pressed="${stand.modus === "sofort"}">Sofortfeedback</button>
        </div>
        <p class="klein">${stand.modus === "sofort" ? "Ohne Zeitlimit. Lösungswege nach jeder geprüften Antwort." : "Mit Timer. Lösungswege und Punkte nach Abgabe."}</p>
      </div>` : ""}
      ${zeile}${fehler}
      ${kacheln.length ? `<div class="kachel-raster">${kacheln.map((k) => kachel(kurs, stand, k, laufend)).join("")}</div>` : ""}
      <details class="klausur-erweitert" data-klausur-vorlage="${esc(kurs)}">
        <summary>Erweitert</summary>
        <p class="klein">Seltene Werkzeuge für den Austausch mit einem KI-Client. Für den normalen Ablauf brauchst du sie nicht.</p>
        <div class="klausur-werkzeug"><button class="knopf-hell" data-klausur-aktualisieren>Vorlage neu laden</button>
          <span class="klein">Liest Layout und Entwürfe neu ein, wenn du sie gerade im KI-Client geändert hast.</span></div>
        ${layout ? `<div class="klausur-werkzeug"><button class="knopf-hell" data-klausur-export>Layout exportieren</button>
          <span class="klein">Speichert Zeit, Punkte und Abschnitte der Klausur als JSON-Datei, z. B. für einen KI-Client.</span></div>` : ""}
        <div class="klausur-werkzeug"><label class="knopf-hell">Layout importieren
          <input data-klausur-import="klausurlayout" type="file" accept=".json,application/json" hidden></label>
          <span class="klein">Lädt eine JSON-Datei mit Zeit, Punkten und Abschnitten ein, die ein KI-Client erstellt hat.</span></div>
        ${layout ? `<div class="klausur-werkzeug"><label class="knopf-hell">Entwurf importieren
          <input data-klausur-import="klausurentwurf" type="file" accept=".json,application/json" hidden></label>
          <span class="klein">Lädt eine JSON-Datei mit fertigen Aufgaben samt Lösungen als weitere Probeklausur ein. Sie muss zum Layout passen.</span></div>` : ""}
      </details></section>`;
  }

  function ergebnis(v) {
    const richtig = v.bewertung.filter((item) => item.urteil === "richtig").length;
    const punkte = v.gesamtpunkte ? ` · ${v.bewertung.reduce((sum, item) => sum + item.punkte, 0)}/${v.gesamtpunkte} Punkte` : "";
    return `${richtig} von ${v.aufgaben.length} richtig${punkte}`;
  }

  function speichern(kurs, stand) {
    if (!stand.entwurfUhr) return;
    clearTimeout(stand.entwurfUhr);
    stand.entwurfUhr = null;
    const v = stand.versuch;
    const body = { id: v.id, antworten: [...v.antworten] };
    stand.entwurf = stand.entwurf.then(() => api(url(kurs), { method: "PATCH", body })).then(() => {
      const status = aktiv(kurs) && document.querySelector("[data-klausur-speicher]");
      if (status) status.textContent = "";
    }).catch(() => {
      const status = aktiv(kurs) && document.querySelector("[data-klausur-speicher]");
      if (status) status.textContent = "Zwischenspeichern fehlgeschlagen. Die Eingabe bleibt in diesem Fenster erhalten.";
    });
  }

  document.addEventListener("input", (event) => {
    const feld = event.target.closest("[data-klausur-antwort]");
    if (!feld) return;
    const kurs = feld.closest("[data-klausur-kurs]").dataset.klausurKurs;
    const stand = kurse.get(kurs);
    const index = Number(feld.dataset.klausurAntwort);
    stand.versuch.antworten[index] = feld.type === "checkbox"
      ? [...feld.closest("fieldset").querySelectorAll(":checked")].map((option) => option.value).join(",")
      : feld.value;
    clearTimeout(stand.entwurfUhr);
    stand.entwurfUhr = setTimeout(() => speichern(kurs, stand), sekunden(stand) <= 1 ? 0 : 350);
  });

  document.addEventListener("focusout", (event) => {
    const feld = event.target.closest("[data-klausur-antwort]");
    if (!feld) return;
    const kurs = feld.closest("[data-klausur-kurs]").dataset.klausurKurs;
    speichern(kurs, kurse.get(kurs));
  });

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      for (const [kurs, stand] of kurse) speichern(kurs, stand);
    }
  });

  document.addEventListener("submit", async (event) => {
    const form = event.target.closest("[data-klausur-start], [data-klausur-auswerten]");
    if (!form) return;
    event.preventDefault();
    const start = form.hasAttribute("data-klausur-start");
    const kurs = start ? form.dataset.kurs : form.closest("[data-klausur-kurs]").dataset.klausurKurs;
    const stand = kurse.get(kurs);
    if (stand.beschaeftigt) return;
    const body = start ? { modus: stand.modus } : { id: stand.versuch.id, antworten: [...stand.versuch.antworten] };
    speichern(kurs, stand);
    Object.assign(stand, { beschaeftigt: true, fehler: "" });
    zeichneNeu(kurs);
    try {
      await stand.entwurf;
      if (start) {
        stand.vorlage = await api(`/api/reader/klausurlayout?kurs=${encodeURIComponent(kurs)}`);
        if (!stand.vorlage.entwurf) throw new Error("Für das aktuelle Layout fehlt ein passender Entwurf.");
        body.layout_revision = stand.vorlage.revision;
        if (form.dataset.entwurf) body.entwurf_id = form.dataset.entwurf;
      }
      uebernehmen(stand, await api(url(kurs, start ? "" : "/auswerten"), { method: "POST", body }));
      stand.ansicht = "versuch";
    } catch (error) {
      stand.fehler = error.message;
      if (!start) {
        try {
          uebernehmen(stand, await api(url(kurs)));
        } catch { /* ursprünglichen Fehler sichtbar lassen */ }
      }
    } finally {
      stand.beschaeftigt = false;
      zeichneNeu(kurs);
    }
  });

  document.addEventListener("click", (event) => {
    const knopf = event.target.closest("[data-klausur-zurueck], [data-klausur-zeigen]");
    if (!knopf) return;
    const kurs = knopf.closest("[data-klausur-kurs]").dataset.klausurKurs;
    const stand = kurse.get(kurs);
    speichern(kurs, stand);
    const zurueck = !knopf.hasAttribute("data-klausur-zeigen");
    stand.ansicht = zurueck ? "uebersicht" : "versuch";
    zeichneNeu(kurs);
    window.scrollTo({ top: 0 });
    if (zurueck) aktualisieren(kurs, stand);
  });

  document.addEventListener("click", async (event) => {
    const mode = event.target.closest("[data-klausur-modus]");
    if (mode) {
      const kurs = mode.closest("[data-klausur-kurs]").dataset.klausurKurs;
      kurse.get(kurs).modus = mode.dataset.klausurModus;
      zeichneNeu(kurs);
      document.querySelector(`[data-klausur-modus="${mode.dataset.klausurModus}"]`)?.focus();
      return;
    }
    const check = event.target.closest("[data-klausur-pruefen]");
    if (!check) return;
    const kurs = check.closest("[data-klausur-kurs]").dataset.klausurKurs;
    const stand = kurse.get(kurs);
    if (stand.beschaeftigt) return;
    const aufgabe = Number(check.dataset.klausurPruefen);
    const antwort = stand.versuch.antworten[aufgabe];
    if (!antwort.trim()) {
      check.closest("[data-klausur-aufgabe]").querySelector("[data-klausur-antwort]")?.focus();
      const status = document.querySelector("[data-klausur-speicher]");
      if (status) status.textContent = "Gib zuerst eine Antwort ein oder wähle eine Option.";
      return;
    }
    speichern(kurs, stand);
    Object.assign(stand, { beschaeftigt: true, fehler: "" });
    zeichneNeu(kurs);
    try {
      await stand.entwurf;
      const body = { id: stand.versuch.id, aufgabe, antwort };
      uebernehmen(stand, await api(url(kurs, "/feedback"), { method: "POST", body }));
    } catch (error) {
      stand.fehler = error.message;
    } finally {
      stand.beschaeftigt = false;
      zeichneNeu(kurs);
      if (aktiv(kurs)) document.querySelector(`[data-klausur-aufgabe="${aufgabe}"] .reader-urteil`)?.focus();
    }
  });

  async function aktualisieren(kurs, stand) {
    try {
      await stand.entwurf;
      uebernehmen(stand, await api(url(kurs)));
    } catch { /* Die Kacheln behalten ihren letzten Stand. */ }
    zeichneNeu(kurs);
  }

  async function vorlageLaden(kurs, operation) {
    const stand = kurse.get(kurs);
    stand.laden = true;
    stand.fehler = "";
    zeichneNeu(kurs);
    try {
      await operation();
      uebernehmen(stand, await api(url(kurs)));
    } catch (error) {
      stand.fehler = error.message;
    } finally {
      stand.laden = false;
      zeichneNeu(kurs);
    }
  }

  document.addEventListener("change", (event) => {
    const field = event.target.closest("[data-klausur-import]");
    if (!field?.files?.length) return;
    const kurs = field.closest("[data-klausur-vorlage]").dataset.klausurVorlage;
    const file = field.files[0];
    const kind = field.dataset.klausurImport;
    vorlageLaden(kurs, async () => {
      if (file.size > 500000) throw new Error("Die JSON-Datei ist größer als 500 KB.");
      const body = JSON.parse(await file.text());
      return api(`/api/reader/${kind}?kurs=${encodeURIComponent(kurs)}`, { method: "PUT", body });
    });
  });

  document.addEventListener("click", (event) => {
    const target = event.target.closest("[data-klausur-aktualisieren], [data-klausur-export]");
    if (!target) return;
    const kurs = target.closest("[data-klausur-vorlage]").dataset.klausurVorlage;
    if (target.hasAttribute("data-klausur-aktualisieren")) {
      vorlageLaden(kurs, () => api(`/api/reader/klausurlayout?kurs=${encodeURIComponent(kurs)}`));
      return;
    }
    const { revision, layout } = kurse.get(kurs).vorlage;
    const datei = new Blob([JSON.stringify({ revision, layout }, null, 2)], { type: "application/json" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(datei);
    link.download = "klausurlayout.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  });

  setInterval(() => {
    const uhr = document.querySelector("[data-klausur-uhr]");
    if (!uhr) return;
    const kurs = uhr.closest("[data-klausur-kurs]").dataset.klausurKurs;
    const rest = sekunden(kurse.get(kurs));
    if (rest) uhr.textContent = zeit(rest);
    else zeichneNeu(kurs);
  }, 250);

  return { zeichnen };
})();
