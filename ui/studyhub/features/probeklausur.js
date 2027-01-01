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
    if (stand.verworfen && antwort.versuch?.id === stand.verworfen) return; // Antwort von vor dem Verwerfen
    stand.versuch = antwort.versuch;
    if ("ergebnis" in antwort) stand.ergebnis = antwort.ergebnis;
    if (antwort.vorlage) stand.vorlage = antwort.vorlage;
    if (antwort.kacheln) stand.kacheln = antwort.kacheln;
    if (antwort.training) stand.training = antwort.training;
    if (antwort.radar) stand.radar = antwort.radar;
    if (antwort.altklausuren) stand.altklausuren = antwort.altklausuren;
    stand.frist = performance.now() + (antwort.versuch?.ende - antwort.serverzeit) * 1000;
  }
  const ablauf = (stand) => Boolean(stand.versuch?.ende) && !stand.versuch.bewertung && performance.now() >= stand.frist;
  // Ohne Entwurf erklärt die Seite den Weg in Klartext: verbinden, Bitte kopieren, in Claude einfügen
  function claudeBitte(kurs, lage, bitte, danach) {
    const verbinden = typeof LIVE !== "undefined" && !LIVE.sync?.demo;
    return `<p>${esc(lage)}</p>
      <blockquote class="klausur-bitte">${esc(bitte)}</blockquote>
      <p><button type="button" class="pille" data-klausur-bitte="${esc(bitte)}">Bitte kopieren</button>
        ${verbinden ? '<button type="button" class="knopf-hell" data-claude-verbinden>Claude Desktop verbinden</button>' : ""}</p>
      <p class="klein">${esc(danach)} Claude Desktop muss dafür einmal mit StudyHub verbunden sein.</p>`;
  }

  document.addEventListener("click", async (event) => {
    const knopf = event.target.closest("[data-klausur-bitte]");
    if (!knopf) return;
    try {
      await navigator.clipboard.writeText(knopf.dataset.klausurBitte);
      zeigeToast("Kopiert. Füge es in Claude Desktop ein");
    } catch {
      getSelection().selectAllChildren(knopf.closest("[data-klausur-kurs]").querySelector(".klausur-bitte"));
      zeigeToast("Mit ⌘C kopieren");
    }
  });

  // Die Rückfrage steht im Stand: Ein Neuzeichnen zwischen den Klicks setzt sie sonst zurück
  function verwerfen(stand) {
    const v = stand.versuch;
    const sicher = v && stand.sicher === v.id;
    const zahl = v?.antworten.filter((antwort) => antwort.trim()).length;
    const text = stand.wirdVerworfen ? "Wird verworfen …" : !sicher ? "Verwerfen"
      : v.papier?.abgabe ? "Wirklich verwerfen? Die Abgabe geht verloren."
        : zahl ? `Wirklich verwerfen? ${zahl === 1 ? "1 Antwort geht" : `${zahl} Antworten gehen`} verloren.` : "Wirklich verwerfen?";
    return `<button type="button" class="knopf-hell ${sicher ? "knopf-warnung" : ""}" data-klausur-verwerfen
      ${stand.beschaeftigt || stand.wirdVerworfen ? "disabled" : ""} title="Entfernt den Versuch ohne Wertung">${text}</button>`;
  }
  const zeit = (rest) => `${Math.floor(rest / 60)}:${String(rest % 60).padStart(2, "0")}`;
  const urteile = { richtig: "Richtig", teilweise: "Teilweise richtig", falsch: "Falsch", offen: "Offen" };

  function pdfSeite(quelle, label, klasse = "") {
    if (!quelle?.pfad || !quelle.seite) return "";
    const adresse = `/api/file?path=${encodeURIComponent(quelle.pfad)}&t=${encodeURIComponent(LIVE.token)}#page=${quelle.seite}`;
    return `<details class="klausur-pdf ${klasse}">
      <summary>${esc(label)} · Seite ${quelle.seite}</summary>
      <iframe title="${esc(label)}" data-klausur-pdf="${esc(adresse)}"></iframe>
    </details>`;
  }

  function ausschnitt(aufgabe) {
    if (!aufgabe.ausschnitt) return "";
    const params = new URLSearchParams({ pfad: aufgabe.pfad, seite: aufgabe.seite, ...aufgabe.ausschnitt, t: LIVE.token });
    const hoehe = aufgabe.ausschnitt.oben - aufgabe.ausschnitt.unten;
    return `<iframe class="klausur-ausschnitt" title="Aufgabe ${esc(aufgabe.nummer)} im Original" loading="lazy"
      style="aspect-ratio: 612 / ${Number(hoehe) + 60}"
      src="/api/reader/aufgabenausschnitt?${esc(params.toString())}#toolbar=0&view=FitH"></iframe>`;
  }

  // Gemeinsamer Falltext, steht einmal über seinen Unterfragen
  function fallAnsicht(gruppe) {
    return `<li class="glas klausur-karte klausur-fall">
      ${gruppe.titel ? `<h3>${esc(gruppe.titel)}</h3>` : ""}<p class="klausur-frage">${esc(gruppe.kontext)}</p>
      ${(gruppe.tabellen || []).map((t) => `<div class="klausur-tabelle"><table>
        ${t.titel ? `<caption>${esc(t.titel)}</caption>` : ""}
        <thead><tr>${t.spalten.map((s) => `<th scope="col">${esc(s)}</th>`).join("")}</tr></thead>
        <tbody>${t.zeilen.map((z) => `<tr>${z.map((w) => `<td>${esc(w)}</td>`).join("")}</tr>`).join("")}</tbody>
      </table></div>`).join("")}</li>`;
  }

  const fallText = (gruppe) => !gruppe ? [] : [gruppe.titel || "", gruppe.kontext,
    ...(gruppe.tabellen || []).flatMap((t) => [t.titel || "", ...[t.spalten, ...t.zeilen].map((z) => z.join(" | "))])]
    .filter(Boolean);

  const punkteText = (wert) => String(wert).replace(".", ",");

  function schritteAnsicht(note) {
    if (!note.schritte?.length) return "";
    return `<details open><summary>Punkte je Schritt</summary><ul class="klausur-schritte">
      ${note.schritte.map((s) => `<li>${esc(s.schritt)}: <b>${punkteText(s.punkte)}/${punkteText(s.max_punkte)}</b>
        ${s.folgefehler ? '<span class="badge">Folgefehler, Punkte zählen</span>' : ""}
        ${s.grund ? `<span class="klein">${esc(s.grund)}</span>` : ""}</li>`).join("")}
      ${note.abzug ? `<li>Abzug laut Kursregel: <b>−${punkteText(note.abzug)}</b></li>` : ""}</ul></details>`;
  }

  async function laden(kurs, stand) {
    try {
      uebernehmen(stand, await api(url(kurs)));
      stand.modus ??= stand.vorlage?.papier ? "papier" : "klausur";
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
      const stand = { laden: true, versuch: null, fehler: "", beschaeftigt: false, modus: null,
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
    if (v.papier && !v.bewertung) return papierLaeuft(kurs, v, fehler);
    if (v.bewertung && stand.ergebnis?.verdeckt) {
      return `<section class="tab-inhalt klausur" data-klausur-kurs="${esc(kurs)}">
        <p><button class="knopf-hell" data-klausur-zurueck>← Übersicht</button></p>${AUSPACKEN.karte(stand.ergebnis, v.id)}${fehler}</section>`;
    }
    const rest = sekunden(stand);
    const abgelaufen = rest === 0;
    const sofort = v.modus === "sofort";
    const fertig = v.bewertung !== null;
    const aufgaben = v.aufgaben.map((aufgabe, index) => {
      const note = v.bewertung?.[index] || v.sofortfeedback?.[index];
      const editierbar = !v.abgegeben && !abgelaufen && !stand.beschaeftigt && !note;
      const neuerFall = aufgabe.gruppe && aufgabe.gruppe.id !== v.aufgaben[index - 1]?.gruppe?.id;
      return `${neuerFall ? fallAnsicht(aufgabe.gruppe) : ""}<li class="glas klausur-karte klausur-aufgabe" data-klausur-aufgabe="${index}">
        <header class="klausur-kopf"><h3>Aufgabe ${esc(aufgabe.nummer || index + 1)}</h3>
          ${aufgabe.punkte ? `<span class="badge">${punkteText(aufgabe.punkte)} Punkte</span>` : ""}</header>
        <div class="klausur-aufgabenkoerper">
        <div class="klausur-inhalt"><p class="klausur-frage">${formelText(esc(aufgabe.frage))}</p>
        ${ausschnitt(aufgabe)}
        ${(note || v.abgegeben || abgelaufen) && aufgabe.quelle ? `<p class="klein">Quelle: ${esc(aufgabe.quelle)}</p>` : ""}
        ${aufgabe.optionen?.length ? `<fieldset class="klausur-optionen" ${editierbar ? "" : "disabled"}>
          <legend class="sr-only">Antwortoptionen für Aufgabe ${index + 1}</legend>
          ${aufgabe.optionen.map((option, number) => `<label class="klausur-option">
            <input type="checkbox" data-klausur-antwort="${index}" value="${number}"
              ${v.antworten[index].split(",").includes(String(number)) ? "checked" : ""}>
            ${formelText(esc(option))}</label>`).join("")}</fieldset>`
          : aufgabe.zahl ? `<label>Ergebnis als Zahl${aufgabe.zahl.einheit ? ` in ${esc(aufgabe.zahl.einheit)}` : ""}
            <input class="eingabe" inputmode="decimal" maxlength="60" data-klausur-antwort="${index}"
              value="${esc(v.antworten[index])}" ${editierbar ? "" : "readonly"}></label>`
          : `<label>Antwort zu Aufgabe ${esc(aufgabe.nummer || index + 1)}
            <textarea class="eingabe" rows="4" maxlength="4000" data-klausur-antwort="${index}" ${editierbar ? "" : "readonly"}>${esc(v.antworten[index])}</textarea>
          </label>`}
        <label><input type="checkbox" data-geraten="${index}" ${v.geraten?.includes(index) ? "checked" : ""}
          ${editierbar ? "" : "disabled"}> Geraten · nochmal üben</label>
        ${sofort && !note && !v.abgegeben ? `<button class="knopf-hell" data-klausur-pruefen="${index}" ${stand.beschaeftigt ? "disabled" : ""}>Antwort prüfen</button>` : ""}
        ${note ? `<div class="reader-urteil urteil-${esc(note.urteil)}" tabindex="-1">
          <p><b>${urteile[note.urteil]}</b> · ${esc(note.rueckmeldung || "")}
            ${note.max_punkte ? ` · ${punkteText(note.punkte)}/${punkteText(note.max_punkte)} Punkte` : ""}</p>
          ${schritteAnsicht(note)}
          ${note.musterantwort ? `<p class="klausur-loesung"><b>${aufgabe.original ? "Lösung" : "Lösungsweg"}</b> ${esc(note.musterantwort)}</p>` : ""}
          ${note.einspruch ? `<p class="klein">Nach Einspruch ${note.einspruch.vorher.punkte != null && note.einspruch.vorher.punkte === note.punkte ? "geprüft, es bleibt dabei"
            : `neu bewertet${note.einspruch.vorher.punkte == null ? "" : `, vorher ${punkteText(note.einspruch.vorher.punkte)} Punkte`}`}</p>` : ""}
          ${note.folgepruefung ? `<p class="klein">Folgefehler neu geprüft nach Einspruch zu Aufgabe ${esc(note.folgepruefung.aufgabe)}, vorher ${punkteText(note.folgepruefung.vorher.punkte)} Punkte</p>` : ""}
          ${fertig && !sofort && !aufgabe.optionen?.length && !aufgabe.zahl && !aufgabe.original ? `<details><summary>Einspruch einlegen</summary>
            ${v.papier ? '<p class="klein">Ist deine Schrift falsch gelesen, berichtige sie über „Korrigierte Klausur ansehen“.</p>' : ""}
            <form data-klausur-einspruch="${index}"><label>Was stimmt an der Bewertung nicht?
              <textarea class="eingabe" name="grund" rows="3" maxlength="1000" required></textarea></label>
            <p class="klein">Die neue Bewertung zählt, auch wenn sie niedriger ausfällt. Spätere Teilaufgaben desselben Falls werden auf Folgefehler mitgeprüft.</p>
            <button class="knopf-hell">Neu bewerten</button></form></details>` : ""}
          ${["falsch", "teilweise"].includes(note.urteil) ? `<label>Fehlerart${note.fehlerart_von === "ki" ? " (Vorschlag der KI)" : ""}
            <select data-fehlerart="${index}"><option disabled ${note.fehlerart ? "" : "selected"}>Einordnen</option>
            ${["Rechenfehler", "Verständnis", "Anwendung", "Flüchtigkeit", "Format", "Wissenslücke", "Unklar"].map(k =>
              `<option ${note.fehlerart === k ? "selected" : ""}>${k}</option>`).join("")}</select></label>` : ""}
          ${sofort || v.abgegeben ? `<details><summary>Mit Claude besprechen</summary>
            <p>Lokale Vorlage zum Kopieren. Das Original-PDF bei Bedarf selbst ergänzen.</p>
            <textarea readonly rows="6" class="eingabe">${esc([
              "Erkläre mir meinen Lösungsansatz und gib einen Hinweis.",
              ...fallText(aufgabe.gruppe), aufgabe.frage, aufgabe.quelle || "", ...(aufgabe.optionen || []).map((o,i) => (i+1)+". "+o),
              "Meine Antwort: " + (aufgabe.optionen?.length ? v.antworten[index].split(",").filter(Boolean).map(i => aufgabe.optionen[i]).join(", ") : v.antworten[index]),
              "Bewertung: " + note.urteil, note.musterantwort || ""
            ].join("\n"))}</textarea></details>` : ""}
          ${fertig && aufgabe.original && aufgabe.themen?.length ? `<button type="button" class="knopf-hell" data-aehnlich="${index}">Ähnliche Originalaufgabe aus anderem Jahr üben</button>` : ""}
          ${(aufgabe.themen || []).map(t => fundstelle(t.thema_id, "Wo wurde das erklärt? · " + t.thema_id)).join("")}
          ${pdfSeite(note.loesungsquelle, "Lösungsbeleg")}
          ${note.fehlerpool ? '<p class="klein">Im Fehlerpool gespeichert und für verbundene KI-Clients verfügbar.</p>' : ""}
        </div>` : ""}
        </div>
        ${aufgabe.original ? (aufgabe.seiten || [aufgabe.seite]).map(seite =>
          pdfSeite({ pfad: aufgabe.pfad, seite }, "Original-PDF", "klausur-original")).join("") : ""}
        </div>
      </li>`;
    }).join("");
    const status = fertig
      ? esc(ergebnis(v))
      : v.abgegeben ? "Abgegeben" : sofort
        ? `${Object.keys(v.sofortfeedback || {}).length} von ${v.aufgaben.length} geprüft`
        : abgelaufen ? "Zeit abgelaufen" : `Restzeit <b data-klausur-uhr>${zeit(rest)}</b>`;
    return `<section class="tab-inhalt klausur" data-klausur-kurs="${esc(kurs)}">
      <header class="klausur-karte klausur-kopf glas">
        <button class="knopf-hell" data-klausur-zurueck title="${sofort ? "Antworten bleiben gespeichert" : "Die Zeit läuft weiter"}">← Übersicht</button>
        <h2>${icon("probeklausur", 22)} ${esc(v.titel || (sofort ? "Sofortfeedback" : "Probeklausur"))}</h2><span class="badge">${status}</span>
      </header>
      ${fertig && stand.ergebnis ? AUSPACKEN.karte(stand.ergebnis, v.id) : ""}
      ${fertig && v.papier ? `<p><button class="knopf-hell" data-klausur-fenster>Korrigierte Klausur ansehen</button></p>` : ""}
      <ol class="klausur-aufgaben">${aufgaben}</ol>
      ${fehler}<p role="status" data-klausur-speicher></p>
      ${fertig
        ? `<div class="klausur-aktionen">
          <button class="knopf-hell" data-klausur-zurueck>← Zurück zur Übersicht</button>
          ${v.geraten?.length || v.bewertung.some((note) => ["falsch", "teilweise"].includes(note.urteil))
            ? `<form data-klausur-sonder="fehler"><button class="pille" ${stand.beschaeftigt ? "disabled" : ""}>${v.geraten?.length ? "Fehler und Geratenes üben" : "Meine Fehler üben"}</button></form>`
            : ""}
          </div>`
        : `<form data-klausur-auswerten><button class="pille" ${stand.beschaeftigt ? "disabled" : ""}>
          ${stand.beschaeftigt ? "Wird ausgewertet …" : v.abgegeben || abgelaufen ? "Auswerten" : sofort ? "Übung abschließen" : "Abgeben und auswerten"}
        </button></form>${abgelaufen ? `<p>${verwerfen(stand)}</p>` : ""}`}
    </section>`;
  }

  // Papier-Klausuren laufen im eigenen Fenster (klausur.html)
  function papierLaeuft(kurs, v, fehler) {
    const p = v.papier;
    const stufe = p.lesung ? "Deine Handschrift ist gelesen. Kontrolliere sie, dann wird bewertet."
      : p.abgabe ? "Abgegeben, aber noch nicht gelesen." : p.start ? "Die Uhr läuft." : "Bereit. Die Uhr startet erst, wenn du sie startest.";
    return `<section class="platzhalter glas" data-klausur-kurs="${esc(kurs)}"><h2>${esc(v.titel || "Probeklausur")}</h2>
      <p>${stufe}</p><p><button class="pille" data-klausur-fenster>Klausurfenster öffnen</button></p>
      <p><button class="knopf-hell" data-klausur-zurueck>← Übersicht</button></p>${fehler}</section>`;
  }
  function fensterOeffnen(kurs) {
    if (window.pywebview?.api?.open_exam) return window.pywebview.api.open_exam(kurs);
    const query = new URLSearchParams({ t: LIVE.token, kurs, theme: window.erscheinungsbild?.wahl || "system" });
    window.open(`klausur.html?${query}`, "studyhub-klausur");
  }

  function pruefStand(pruefung) {
    if (!pruefung) return "";
    const liste = (nummern) => `Aufgabe ${nummern.map(esc).join(", ")}`;
    const offen = pruefung.ungeprueft?.length
      ? ` Noch ungeprüft: ${liste(pruefung.ungeprueft)}, „Lösungen prüfen“ erneut starten.` : "";
    if (pruefung.stand === "abweichung") {
      return `<p class="klein"><b>Musterlösung unsicher:</b> Zweitlösung weicht ab bei ${liste(pruefung.aufgaben)}.
        Vor dem Üben in Claude mit „Korrigiere den Entwurf in StudyHub“ klären.${offen}</p>`;
    }
    return `<p class="klein">Zweitlösung stimmt ${offen ? "bisher " : ""}überein.${offen}${pruefung.unklar.length
      ? ` Möglicherweise mehrdeutig: ${liste(pruefung.unklar)}.` : ""}</p>`;
  }

  function kachel(kurs, stand, k, gesperrt) {
    const prozent = (wert) => (wert == null ? "–" : `${wert} %`);
    const status = k.laufend
      ? `<progress max="${k.gesamt}" value="${k.beantwortet}"></progress>
         <p class="kachel-info">${ablauf(stand) ? "Zeit abgelaufen" : "Läuft"}: ${k.beantwortet} von ${k.gesamt} Aufgaben beantwortet</p>`
      : k.versuche
        ? `<p class="kachel-info"><b>Bestes ${prozent(k.bester)}</b> · Letztes ${prozent(k.letzter)}<br>
           ${k.versuche} ${k.versuche === 1 ? "Versuch" : "Versuche"}</p>`
        : '<p class="kachel-info">Noch nicht gemacht</p>';
    const grund = !k.passt ? "Passt nicht zum aktuellen Layout" : gesperrt ? "Erst die laufende Probeklausur beenden" : "";
    const knopf = k.laufend
      ? `<button class="knopf-hell" data-klausur-zeigen>${ablauf(stand) ? "Ansehen" : "Fortsetzen"}</button>${verwerfen(stand)}`
      : `<form data-klausur-start data-kurs="${esc(kurs)}" data-entwurf="${esc(k.id)}">
          <button class="knopf-hell" ${grund || stand.beschaeftigt ? "disabled" : ""} ${grund ? `title="${esc(grund)}"` : ""}>
            ${stand.beschaeftigt && stand.modus === "papier" ? "Bogen wird erstellt …" : k.versuche ? "Nochmal" : "Starten"}</button></form>`;
    return `<article class="kachel glas" data-klausur-kurs="${esc(kurs)}">
      <h3>${esc(k.titel)}</h3>
      <p class="kachel-info">${k.aufgaben} ${k.aufgaben === 1 ? "Aufgabe" : "Aufgaben"}</p>
      ${status}${pruefStand(k.pruefung)}${grund && !k.laufend ? `<p class="klein">${esc(grund)}</p>` : ""}
      <div class="kachel-fuss">${knopf}</div>
      <details class="kachel-verwalten"><summary class="klein">Verwalten</summary>
        <form data-klausur-umbenennen data-entwurf="${esc(k.id)}">
          <input class="eingabe" name="titel" maxlength="80" value="${esc(k.titel)}" aria-label="Name der Probeklausur">
          <button class="knopf-hell">Umbenennen</button></form>
        ${k.passt ? `<button class="knopf-hell" data-klausur-gegenpruefen="${esc(k.id)}" ${stand.pruefe ? "disabled" : ""}
          title="Eine zweite KI löst die Aufgaben ohne Musterlösung und vergleicht. Braucht mehrere KI-Anfragen.">
          ${stand.pruefe === k.id ? "Wird geprüft …" : "Lösungen prüfen"}</button>` : ""}
        <button class="knopf-hell" data-klausur-loeschen="${esc(k.id)}"
          title="Entfernt diese Probeklausur samt Kachel. Ein laufender Versuch bleibt erhalten.">Entfernen</button>
      </details></article>`;
  }

  function fundstelle(id, label) {
    return `<button class="knopf-hell" type="button" data-fundstelle="${esc(id)}">${esc(label)}</button>
      <div role="status"></div>`;
  }

  function trainingAnsicht(t, gesperrt) {
    if (!t || !(t.neu || t.faellig || t.plaene.length || t.naechste)) return "";
    const anzahl = t.neu + t.faellig;
    return `<section class="klausur-archiv"><h3>Heute lernen</h3>
      <p class="klein">${t.faellig} fällig · ${t.neu} neu · Originalaufgaben mit Sofortfeedback</p>
      ${t.naechste ? `<p class="klein">Nächste Wiederholung ab ${new Date(t.naechste * 1000).toLocaleString("de-DE", {dateStyle:"short", timeStyle:"short"})}</p>` : ""}
      ${anzahl ? `<form class="lernzeiten" data-klausur-sonder="lernen">
        ${t.faellig ? `<button class="pille" value="faellig" ${gesperrt}>Nur fällige · ${Math.min(30,t.faellig)}</button>` : ""}
        ${[15,30,60,90].filter((m,i) => !i || anzahl > [0,5,10,20][i]).map(m =>
          `<button class="knopf-hell" value="${m}" ${gesperrt}>${Math.min(anzahl,m/3)*3} Min. · ${Math.min(anzahl,m/3)} Aufg.</button>`).join("")}
      </form><p class="klein">Richtzeiten ohne Timer. Fälliges zuerst, dann neue Aufgaben mit Vorrang für unsichere und häufige Themen.</p>` : ""}
      ${t.plaene.length ? `<h4>Gespeicherte Einheiten</h4>${t.plaene.map(p =>
        `<form class="lernzeiten" data-klausur-sonder="lernen" data-plan="${esc(p.id)}">
          <strong>${esc(p.titel)}</strong> · ${p.anzahl} Aufg.
          ${p.aktuell ? `<button class="knopf-hell" ${gesperrt}>Einheit starten</button>` : "Quelle geändert · Bitte neu zusammenstellen"}
        </form>`).join("")}` : ""}
    </section>`;
  }

  function radarAnsicht(r, gesperrt) {
    if (!r?.themen?.length) return "";
    return `<section class="klausur-archiv"><h3>Klausur-Radar</h3>
      <p class="klein">${r.erfasst} von ${r.gesamt} Klausuren mit Themen. Häufigkeit im Archiv, keine Prognose.
        Jede Klausur zählt je Thema einmal. Lernstand aus eigenen Bewertungen.</p>
      ${r.themen.map((t, i) => {
        const l = t.lernen, u = l?.urteile || {};
        const stand = l ? `${l.aufgaben} verschiedene bewertete Aufgaben · ${u.richtig || 0} richtig · ${u.falsch || 0} falsch · ${u.teilweise || 0} teilweise · ${l.geraten} geraten` : "Noch keine Bewertung";
        return `${i === 5 ? "<details><summary>Weitere Themen</summary>" : ""}
          <details class="radar-zeile"><summary>${esc(t.name)}${t.training?.faellig ? ` · ${t.training.faellig} fällig` : ""}${t.training?.unsicher ? ` · ${t.training.unsicher} zuletzt falsch, teilweise richtig oder geraten` : ""} · ${t.quellen.length}/${r.erfasst} Klausuren · ${t.anzahl} Aufgaben
          ${t.vorschlaege ? " · vorläufig" : ""}</summary>
          <p>${stand}</p><p class="klein">${t.vorschlaege} unbestätigte Zuordnungen</p>
          <ul>${t.quellen.map(q => `<li>${esc(q)}</li>`).join("")}</ul>
          ${t.training?.faellig || t.training?.neu ? `<form data-klausur-sonder="lernen" data-thema="${esc(t.id)}">
            <button class="knopf-hell" ${gesperrt}>Thema üben · bis zu 5 Aufgaben</button>
            <span class="klein">${t.training.faellig || 0} fällig · ${t.training.neu || 0} neu</span></form>` : ""}
          ${fundstelle(t.id, "Wo wurde das erklärt?")}</details>`;
      }).join("")}${r.themen.length > 5 ? "</details>" : ""}</section>`;
  }

  document.addEventListener("click", async event => {
    const button = event.target.closest("[data-fundstelle]");
    if (!button) return;
    const kurs = button.closest("[data-klausur-kurs]").dataset.klausurKurs;
    const output = button.nextElementSibling;
    button.disabled = true;
    output.textContent = "Suche in den lokalen Kursunterlagen …";
    try {
      const params = new URLSearchParams({ kurs, thema: button.dataset.fundstelle });
      const { treffer } = await api("/api/reader/fundstellen?" + params);
      output.innerHTML = treffer.map(hit => `<blockquote>${esc(hit.text)}</blockquote>
        ${pdfSeite(hit, hit.titel)}`).join("") || "Keine passende Textstelle in den indexierten Unterlagen gefunden.";
    } catch (error) { output.textContent = error.message; }
    finally { button.disabled = false; }
  });

  function uebersicht(kurs, stand, fehler) {
    const v = stand.versuch;
    const vorlage = stand.vorlage;
    const layout = vorlage?.layout;
    const kacheln = stand.kacheln ?? [];
    const laufend = v && !v.bewertung;
    const alt = (stand.altklausuren || []).map((exam) => `<article class="kachel glas">
      <h3>${esc(exam.titel)}</h3>
      ${exam.ki ? '<p class="klein"><b>KI-Übung, keine Klausur.</b> Fragen von der KI zu Folien, Antwort mit Zitat belegt.</p>' : ""}
      <p class="kachel-info">${exam.aufgaben} ${exam.aufgaben === 1 ? "Aufgabe" : "Aufgaben"} · ${exam.belegt} mit belegter Lösung</p>
      <div class="kachel-fuss"><form data-klausur-sonder="alt" data-archiv="${esc(exam.id)}">
        <button class="knopf-hell" ${laufend || stand.beschaeftigt ? "disabled" : ""}>Altklausur üben</button>
      </form>${exam.ki ? "" : `<form data-klausur-papier="${esc(exam.id)}"><button class="knopf-hell" ${laufend || stand.beschaeftigt ? "disabled" : ""}>Auf Papier</button></form>`}</div></article>`).join("");
    const gesperrt = laufend || stand.beschaeftigt ? "disabled" : "";
    const fremdLaufend = laufend && !kacheln.some((k) => k.laufend);
    const zeile = fremdLaufend
      ? `<p><b>${v.modus === "sofort" ? "Eine Übung" : "Eine Probeklausur"} läuft${v.abgegeben ? " (abgegeben, noch nicht ausgewertet)" : ""}.</b></p>
         <button class="knopf-hell" data-klausur-zeigen>${v.abgegeben ? "Auswerten" : "Fortsetzen"}</button> ${verwerfen(stand)}`
      : v?.bewertung && stand.ergebnis?.verdeckt ? `<p>Dein Ergebnis liegt bereit.</p>
         <button class="pille" data-klausur-zeigen>Auspacken</button>`
      : v?.bewertung ? `<p>${v.modus === "sofort" ? "Letzte Übung" : "Letzte Probeklausur"}: ${esc(ergebnis(v))}</p>
         <button class="knopf-hell" data-klausur-zeigen>Ergebnis ansehen</button>` : "";
    return `<section class="platzhalter glas" data-klausur-kurs="${esc(kurs)}"><h2>Probeklausur</h2>
      ${trainingAnsicht(stand.training, gesperrt)}
      ${layout ? `<p>${layout.minuten} Minuten · ${layout.punkte} Punkte · Layoutversion ${vorlage.revision}</p>
        ${vorlage.profil ? `<p class="klein" title="${esc(vorlage.profil.hinweis)}">Kursprofil: ${esc(vorlage.profil.name)}, Stand ${esc(vorlage.profil.stand)}, nicht belegt</p>` : ""}`
        : claudeBitte(kurs, "In diesem Kurs gibt es noch keine Probeklausur. Claude erstellt sie aus einer Altklausur oder Beispielklausur der Uni.",
          `Lege in StudyHub für den Kurs „${kurs}“ das Klausurlayout und einen Klausurentwurf an. Nutze dafür die Klausur, die ich hier anhänge.`,
          "Hänge die Klausur an, füge die Bitte ein und beantworte Rückfragen, etwa zur Bearbeitungszeit.")}
      ${layout && !kacheln.length ? claudeBitte(kurs, "Zeit und Punkte stehen fest, es fehlt noch die Klausur selbst.",
        `Speichere in StudyHub einen Klausurentwurf für den Kurs „${kurs}“, passend zum Klausurlayout.`, "Füge die Bitte in einen Chat ein.") : ""}
      ${!laufend && kacheln.length ? `<div class="klausur-modus">
        <div class="segment" role="group" aria-label="Übungsmodus">
          <button type="button" class="segment-knopf" data-klausur-modus="papier" aria-pressed="${stand.modus === "papier"}">Papier und iPad</button>
          <button type="button" class="segment-knopf" data-klausur-modus="klausur" aria-pressed="${stand.modus === "klausur"}">Am Mac tippen</button>
          <button type="button" class="segment-knopf" data-klausur-modus="sofort" aria-pressed="${stand.modus === "sofort"}">Sofortfeedback</button>
        </div>
        <p class="klein">${stand.modus === "papier" ? "Bogen drucken oder auf dem Tablet beschreiben, abgeben, bewerten lassen. Öffnet ein eigenes Fenster." : stand.modus === "sofort" ? "Ohne Zeitlimit. Lösungswege nach jeder geprüften Antwort." : "Mit Timer. Lösungswege und Punkte nach Abgabe."}</p>
      </div>` : ""}
      ${zeile}${fehler}
      ${kacheln.length ? `<div class="kachel-raster">${kacheln.map((k) => kachel(kurs, stand, k, laufend)).join("")}</div>` : ""}
      ${radarAnsicht(stand.radar, gesperrt)}
      <section class="klausur-archiv" aria-label="Altklausuren"><h3>Altklausuren</h3>
        ${alt ? `<div class="kachel-raster">${alt}</div>`
          : '<p class="klein">Für diesen Kurs ist noch keine Altklausur mit Aufgaben und PDF-Seiten hinterlegt.</p>'}
      </section>
      <details class="klausur-erweitert" data-klausur-vorlage="${esc(kurs)}">
        <summary>Erweitert</summary>
        <p class="klein">Seltene Werkzeuge für den Austausch mit einem KI-Client. Für den normalen Ablauf brauchst du sie nicht.</p>
        <div class="klausur-werkzeug"><button class="knopf-hell" data-klausur-aktualisieren>Vorlage neu laden</button>
          <span class="klein">Liest Layout, Entwürfe und Altklausuren neu ein, wenn du sie gerade im KI-Client geändert hast.</span></div>
        ${layout ? `<div class="klausur-werkzeug"><button class="knopf-hell" data-klausur-export>Layout exportieren</button>
          <span class="klein">Speichert Zeit, Punkte und Abschnitte der Klausur als JSON-Datei, z. B. für einen KI-Client.</span></div>` : ""}
        <div class="klausur-werkzeug"><label class="knopf-hell">Layout importieren
          <input data-klausur-import="klausurlayout" type="file" accept=".json,application/json" hidden></label>
          <span class="klein">Lädt eine JSON-Datei mit Zeit, Punkten und Abschnitten ein, die ein KI-Client erstellt hat.</span></div>
        ${layout ? `<div class="klausur-werkzeug"><label class="knopf-hell">Entwurf importieren
          <input data-klausur-import="klausurentwurf" type="file" accept=".json,application/json" hidden></label>
          <span class="klein">Lädt eine JSON-Datei mit fertigen Aufgaben samt Lösungen als weitere Probeklausur ein. Sie muss zum Layout passen.</span></div>` : ""}
        <div class="klausur-werkzeug"><label class="knopf-hell">Altklausur importieren
          <input data-klausur-import="altklausuren" type="file" accept=".json,application/json" hidden></label>
          <span class="klein">Lädt eine vorbereitete Originalklausur mit PDF-Seiten und gegebenenfalls Lösungsbelegen.</span></div>
      </details></section>`;
  }

  function ergebnis(v) {
    const richtig = v.bewertung.filter((item) => item.urteil === "richtig").length;
    const punkte = v.gesamtpunkte ? ` · ${punkteText(v.bewertung.reduce((sum, item) => sum + item.punkte, 0))}/${v.gesamtpunkte} Punkte` : "";
    const ohneBeleg = v.aufgaben.filter((task, index) => task.original && v.bewertung[index].urteil === "offen"
      && !v.bewertung[index].loesungsquelle).length;
    const bewertet = v.aufgaben.length - ohneBeleg;
    const stand = bewertet ? `${richtig} von ${bewertet} richtig${punkte}` : "Keine Aufgabe bewertet";
    return ohneBeleg ? `${stand} · ${ohneBeleg} ohne Lösungsbeleg` : stand;
  }

  function speichern(kurs, stand) {
    if (!stand.entwurfUhr) return;
    clearTimeout(stand.entwurfUhr);
    stand.entwurfUhr = null;
    const v = stand.versuch;
    const body = { id: v.id, antworten: [...v.antworten], geraten: v.geraten || [] };
    stand.entwurf = stand.entwurf.then(() => api(url(kurs), { method: "PATCH", body })).then(() => {
      const status = aktiv(kurs) && document.querySelector("[data-klausur-speicher]");
      if (status) status.textContent = "";
    }).catch(() => {
      const status = aktiv(kurs) && document.querySelector("[data-klausur-speicher]");
      if (status) status.textContent = "Zwischenspeichern fehlgeschlagen. Die Eingabe bleibt in diesem Fenster erhalten.";
    });
  }

  document.addEventListener("input", (event) => {
    const mark = event.target.closest("[data-geraten]");
    if (mark) {
      const kurs = mark.closest("[data-klausur-kurs]").dataset.klausurKurs;
      const stand = kurse.get(kurs);
      const ids = new Set(stand.versuch.geraten || []);
      if (mark.checked) ids.add(Number(mark.dataset.geraten));
      else ids.delete(Number(mark.dataset.geraten));
      stand.versuch.geraten = [...ids];
      clearTimeout(stand.entwurfUhr);
      stand.entwurfUhr = setTimeout(() => speichern(kurs, stand), 0);
      return;
    }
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
    if (!document.hidden) return archivAbgleichen();
    for (const [kurs, stand] of kurse) speichern(kurs, stand);
  });

  async function papierStarten(kurs, stand, body) {
    uebernehmen(stand, await api(`/api/reader/klausurbogen/start?kurs=${encodeURIComponent(kurs)}`, { method: "POST", body }));
    stand.ansicht = "versuch";
    fensterOeffnen(kurs);
  }
  // Das Klausurfenster ist zu oder die App wieder vorn: Stand neu holen
  function abgleichen() {
    for (const [kurs, stand] of kurse) if (stand.versuch?.papier && !stand.beschaeftigt && aktiv(kurs)) laden(kurs, stand);
  }
  window.klausurAbgleichen = abgleichen;
  window.addEventListener("focus", abgleichen);

  document.addEventListener("submit", async (event) => {
    const form = event.target.closest("[data-klausur-einspruch]");
    if (!form) return;
    event.preventDefault();
    const kurs = form.closest("[data-klausur-kurs]").dataset.klausurKurs;
    const stand = kurse.get(kurs);
    const knopf = form.querySelector("button");
    knopf.disabled = true;
    knopf.textContent = "Wird neu bewertet, bis zu 20 Sekunden …";
    try {
      await api(`/api/reader/klausurbogen/einspruch?kurs=${encodeURIComponent(kurs)}`, { method: "POST",
        body: { id: stand.versuch.id, aufgabe: Number(form.dataset.klausurEinspruch), grund: form.elements.grund.value } });
      uebernehmen(stand, await api(url(kurs)));
      zeichneNeu(kurs);
    } catch (error) {
      zeigeToast(error.message);
      knopf.disabled = false;
      knopf.textContent = "Neu bewerten";
    }
  });
  document.addEventListener("submit", async (event) => {
    const form = event.target.closest("[data-klausur-papier]");
    if (!form) return;
    event.preventDefault();
    const kurs = form.closest("[data-klausur-kurs]").dataset.klausurKurs;
    const stand = kurse.get(kurs);
    if (stand.beschaeftigt) return;
    Object.assign(stand, { beschaeftigt: true, fehler: "" });
    zeichneNeu(kurs);
    try { await papierStarten(kurs, stand, { altklausur: form.dataset.klausurPapier }); }
    catch (error) { stand.fehler = error.message; }
    finally { stand.beschaeftigt = false; zeichneNeu(kurs); }
  });
  document.addEventListener("click", async (event) => {
    const el = event.target.closest("[data-klausur-fenster], .klausur [data-ausp-oeffnen], .klausur [data-ausp-wertung]");
    if (!el) return;
    const kurs = el.closest("[data-klausur-kurs]").dataset.klausurKurs;
    const stand = kurse.get(kurs);
    if (el.hasAttribute("data-klausur-fenster")) return fensterOeffnen(kurs);
    if (el.dataset.auspWertung) return AUSPACKEN.umschalten(el, () => stand.ergebnis);
    try {
      await AUSPACKEN.oeffnen(el, async (id) => {
        await api(`/api/reader/klausurbogen/auspacken?kurs=${encodeURIComponent(kurs)}`, { method: "POST", body: { id } });
        uebernehmen(stand, await api(url(kurs)));
        return stand.ergebnis;
      }, () => setTimeout(() => zeichneNeu(kurs), 1500)); // danach stehen Aufgaben und Lösungen darunter
    } catch (error) { zeigeToast(error.message); }
  });

  document.addEventListener("submit", async (event) => {
    const form = event.target.closest("[data-klausur-start], [data-klausur-auswerten]");
    if (!form) return;
    event.preventDefault();
    const start = form.hasAttribute("data-klausur-start");
    const kurs = start ? form.dataset.kurs : form.closest("[data-klausur-kurs]").dataset.klausurKurs;
    const stand = kurse.get(kurs);
    if (stand.beschaeftigt) return;
    const body = start ? { modus: stand.modus } : { id: stand.versuch.id, antworten: [...stand.versuch.antworten], geraten: stand.versuch.geraten || [] };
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
        if (body.modus === "papier") {
          await papierStarten(kurs, stand, { layout_revision: body.layout_revision, entwurf_id: body.entwurf_id });
          return;
        }
      }
      uebernehmen(stand, await api(url(kurs, start ? "" : "/auswerten"), { method: "POST", body }));
      if (!start) uebernehmen(stand, await api(url(kurs)));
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

  document.addEventListener("submit", async (event) => {
    const form = event.target.closest("[data-klausur-sonder]");
    if (!form) return;
    event.preventDefault();
    const kurs = form.closest("[data-klausur-kurs]").dataset.klausurKurs;
    const stand = kurse.get(kurs);
    if (stand.beschaeftigt) return;
    const alt = form.dataset.klausurSonder === "alt";
    const lernen = form.dataset.klausurSonder === "lernen";
    const wahl = event.submitter?.value;
    const path = lernen ? "/api/reader/probeklausur/lernen" : alt ? "/api/reader/altklausuren/start" : "/api/reader/probeklausur/fehler-ueben";
    const body = lernen ? { plan: form.dataset.plan || "", thema: form.dataset.thema || "",
      minuten: wahl === "faellig" ? 90 : Number(wahl || 15), faellig: wahl === "faellig" }
      : { id: alt ? form.dataset.archiv : stand.versuch.id };
    Object.assign(stand, { beschaeftigt: true, fehler: "" });
    zeichneNeu(kurs);
    try {
      uebernehmen(stand, await api(`${path}?kurs=${encodeURIComponent(kurs)}`, { method: "POST", body }));
      stand.ansicht = "versuch";
      window.scrollTo({ top: 0 });
    } catch (error) {
      stand.fehler = error.message;
    } finally {
      stand.beschaeftigt = false;
      zeichneNeu(kurs);
    }
  });

  document.addEventListener("toggle", (event) => {
    if (!event.target.matches?.(".klausur-pdf[open]")) return;
    const frame = event.target.querySelector("[data-klausur-pdf]");
    if (frame && !frame.hasAttribute("src")) frame.src = frame.dataset.klausurPdf;
  }, true);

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

  // Versuch ohne Wertung entfernen: Er zählt nicht in Versuchen und Rangliste
  document.addEventListener("click", async (event) => {
    const knopf = event.target.closest("[data-klausur-verwerfen]");
    if (!knopf) return;
    const kurs = knopf.closest("[data-klausur-kurs]").dataset.klausurKurs;
    const stand = kurse.get(kurs);
    const id = stand.versuch.id;
    if (stand.sicher !== id) {
      stand.sicher = id;
      zeichneNeu(kurs);
      document.querySelector("[data-klausur-verwerfen]")?.focus();
      return;
    }
    clearTimeout(stand.entwurfUhr);
    Object.assign(stand, { entwurfUhr: null, wirdVerworfen: true, fehler: "" });
    zeichneNeu(kurs);
    try {
      await stand.entwurf; // sonst käme ein laufendes Zwischenspeichern nach dem Löschen an
      await api(`/api/reader/klausurbogen?${new URLSearchParams({ kurs, id })}`, { method: "DELETE" });
      Object.assign(stand, { verworfen: id, versuch: null, ergebnis: null, ansicht: "uebersicht",
        kacheln: stand.kacheln?.map((k) => ({ ...k, laufend: false })) });
    } catch (error) { stand.fehler = error.message; }
    Object.assign(stand, { wirdVerworfen: false, sicher: null });
    zeichneNeu(kurs);
    try { // Kacheln und Radar nachziehen, außer es wurde inzwischen etwas Neues gestartet
      const antwort = await api(url(kurs));
      if (!stand.beschaeftigt && (stand.fehler || !stand.versuch)) uebernehmen(stand, antwort);
    } catch { /* ursprünglichen Fehler sichtbar lassen */ }
    zeichneNeu(kurs);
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

  // Externe Importe (z. B. MCP) ändern den allgemeinen StudyHub-Datenstand nicht.
  async function archivAbgleichen() {
    const feld = document.querySelector("[data-klausur-vorlage]");
    const kurs = feld?.dataset.klausurVorlage;
    const stand = kurse.get(kurs);
    const bereit = () => !document.hidden && !feld.open && aktiv(kurs)
      && !stand.laden && !stand.beschaeftigt && (!stand.versuch || stand.versuch.bewertung);
    if (!stand || stand.abgleich || !bereit()) return;
    stand.abgleich = true;
    try {
      const daten = await api(url(kurs));
      if (!bereit() || document.querySelector("[data-klausur-vorlage]") !== feld) return;
      // Weder Antworten noch Frist aus einem Hintergrundabruf übernehmen.
      const { vorlage, kacheln, altklausuren, radar, training } = daten;
      const neu = { vorlage, kacheln, altklausuren, radar, training };
      if (Object.keys(neu).some(key => JSON.stringify(stand[key]) !== JSON.stringify(neu[key]))) {
        Object.assign(stand, neu);
        zeichneNeu(kurs);
      }
    } catch { /* Bei einem Verbindungsfehler bleibt die Übersicht benutzbar. */ }
    finally { stand.abgleich = false; }
  }

  window.addEventListener("focus", archivAbgleichen);
  window.addEventListener("hashchange", () => setTimeout(archivAbgleichen, 0));
  setInterval(archivAbgleichen, 30000);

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

  async function vertiefen(el, index, art) {
    const kurs = el.closest("[data-klausur-kurs]").dataset.klausurKurs;
    const stand = kurse.get(kurs);
    if (stand.beschaeftigt) return;
    stand.beschaeftigt = true;
    el.disabled = true;
    try {
      const body = { id: stand.versuch.id, aufgabe: Number(index), art };
      const result = await api(url(kurs, "/vertiefen"), { method: "POST", body });
      if (art) {
        const v = stand.versuch;
        for (const note of [v.bewertung?.[index], v.sofortfeedback?.[index]]) if (note) {
          note.fehlerart = art;
          note.fehlerart_von = "manuell";
        }
      } else {
        uebernehmen(stand, result);
        stand.fehler = "";
        stand.beschaeftigt = false;
        zeichneNeu(kurs);
        window.scrollTo({ top: 0 });
      }
    } catch (error) {
      zeigeToast(error.message);
      if (art) zeichneNeu(kurs);
    } finally { stand.beschaeftigt = false; el.disabled = false; }
  }
  document.addEventListener("change", e => {
    if (e.target.matches("[data-fehlerart]")) vertiefen(e.target, e.target.dataset.fehlerart, e.target.value);
  });
  document.addEventListener("click", e => {
    if (e.target.matches("[data-aehnlich]")) vertiefen(e.target, e.target.dataset.aehnlich);
  });
  async function entwurfAendern(kurs, aktion, danach = () => {}) {
    const stand = kurse.get(kurs);
    try {
      await aktion();
      const daten = await api(url(kurs));
      // Ein inzwischen laufender Versuch behält seine Eingaben und seine Frist.
      if (stand.versuch && !stand.versuch.bewertung) Object.assign(stand, { vorlage: daten.vorlage, kacheln: daten.kacheln });
      else uebernehmen(stand, daten);
      stand.fehler = "";
    } catch (error) {
      zeigeToast(error.message);
    } finally { danach(); }
    zeichneNeu(kurs);
  }
  const entwurfUrl = (kurs, id) => `/api/reader/klausurentwurf?kurs=${encodeURIComponent(kurs)}&id=${encodeURIComponent(id)}`;
  document.addEventListener("submit", (event) => {
    const form = event.target.closest("[data-klausur-umbenennen]");
    if (!form) return;
    event.preventDefault();
    const kurs = form.closest("[data-klausur-kurs]").dataset.klausurKurs;
    const titel = form.elements.titel.value.trim();
    if (titel) entwurfAendern(kurs, () => api(entwurfUrl(kurs, form.dataset.entwurf), { method: "PATCH", body: { titel } }));
  });
  document.addEventListener("click", async (event) => {
    const knopf = event.target.closest("[data-klausur-gegenpruefen]");
    if (!knopf) return;
    const kurs = knopf.closest("[data-klausur-kurs]").dataset.klausurKurs;
    const stand = kurse.get(kurs);
    if (stand.pruefe) return;
    const id = knopf.dataset.klausurGegenpruefen;
    stand.pruefe = id;
    knopf.disabled = true;
    knopf.textContent = "Wird geprüft …";
    await entwurfAendern(kurs, () => api(`/api/reader/klausurentwurf/pruefen?kurs=${encodeURIComponent(kurs)}&id=${encodeURIComponent(id)}`,
      { method: "POST" }), () => { stand.pruefe = null; });
  });
  document.addEventListener("click", (event) => {
    const knopf = event.target.closest("[data-klausur-loeschen]");
    if (!knopf) return;
    if (!knopf.dataset.sicher) {
      knopf.dataset.sicher = "1";
      knopf.textContent = "Wirklich entfernen?";
      return;
    }
    const kurs = knopf.closest("[data-klausur-kurs]").dataset.klausurKurs;
    entwurfAendern(kurs, () => api(entwurfUrl(kurs, knopf.dataset.klausurLoeschen), { method: "DELETE" }));
  });

  // Ein anderer Tab hat einen Versuch gestartet: beim nächsten Zeichnen frisch laden
  const vergessen = (kurs) => kurse.delete(kurs);

  return { zeichnen, vergessen };
})();
