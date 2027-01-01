// Kurs-Tab „Aufgabenpool“: einzelne Aufgaben mit anderen im Kurs teilen, laden und üben (server: shared_pool.py).
// Gehört zum Baustein „reader“; angemeldet wird der Tab in reader.js.
const AUFGABENPOOL = (() => {
  const kurse = new Map();
  const FRISCH = 600; // Sekunden, bis beim Öffnen des Tabs neu geladen wird
  const typen = { einfachwahl: "Eine Antwort", mehrfachwahl: "Mehrere Antworten", freitext: "Freitext" };
  const url = (kurs, aktion = "") => `/api/reader/pool${aktion}?kurs=${encodeURIComponent(kurs)}`;
  const aktiv = (kurs) => {
    const route = aktuelleRoute();
    return route.tab === "aufgabenpool" && MODUL_DETAILS[route.modul]?.kurs === kurs;
  };
  const zeichneNeu = (kurs) => { if (aktiv(kurs)) neuZeichnen(); };

  // Eine Anfrage nach der anderen; die Antwort ersetzt den Stand, wenn sie einer ist
  async function anfrage(kurs, stand, weg, method, body, danach) {
    if (stand.beschaeftigt) return;
    stand.beschaeftigt = true;
    stand.fehler = "";
    zeichneNeu(kurs);
    try {
      const antwort = await api(weg, { method, body });
      if (antwort.aufgaben) stand.pool = antwort;
      danach?.(antwort);
    } catch (error) {
      stand.fehler = error.message;
    } finally {
      stand.beschaeftigt = false;
      zeichneNeu(kurs);
    }
  }

  async function laden(kurs, stand) {
    await anfrage(kurs, stand, url(kurs), "GET");
    if (stand.pool?.verbunden && stand.pool.bereit && Date.now() / 1000 - (stand.pool.stand || 0) > FRISCH) {
      await anfrage(kurs, stand, url(kurs, "/aktualisieren"), "POST");
    }
  }

  function automatik(an, gesperrt) {
    return `<div class="glas klausur-karte pool-automatik">
      <label class="pool-zusage"><input type="checkbox" data-pool-automatisch ${an ? "checked" : ""} ${gesperrt}>
        <span><b>Neue Aufgaben automatisch teilen</b></span></label>
      <p class="klein">Solange StudyHub läuft, werden neue Aufgaben aus Probeklausur-Entwürfen und Folien-Übungen dieses Kurses hochgeladen:
        Frage, Antworten, Lösung und Thema, ohne deinen Namen. Lesen kann sie jeder mit dem Kurscode, gespeichert werden sie bei Cloudflare.
        Fast wörtlich aus deinen Unterlagen Übernommenes bleibt hier; Umformuliertes und Scans erkennt die Prüfung nicht.
        Schon vorhandene Aufgaben teilst du selbst. Löschen kannst du deine Aufgaben unter „Alle Aufgaben ansehen“, solange der Kurs verbunden ist.</p></div>`;
  }

  function verbinden(stand, gesperrt) {
    return `<p>Teile selbst erstellte Aufgaben mit anderen in deinem Kurs und übe ihre. Jede Aufgabe wird nur einmal erzeugt.</p>
      ${automatik(stand.automatisch, gesperrt)}
      <div class="pool-wege">
        <form class="glas klausur-karte" data-pool-beitreten><h3>Mit Kurscode beitreten</h3>
          <input class="eingabe" name="code" required maxlength="40" placeholder="ABCD-EFGH-1234" autocomplete="off"
            spellcheck="false" aria-label="Kurscode">
          <button class="pille" ${gesperrt}>Beitreten</button></form>
        <div class="glas klausur-karte"><h3>Neuen Pool anlegen</h3>
          <p class="klein">Du bekommst einen Kurscode zum Weitergeben. Wer ihn hat, sieht den Pool und kann Aufgaben beitragen.</p>
          <button class="knopf-hell" data-pool-anlegen ${gesperrt}>Pool anlegen</button></div>
      </div>`;
  }

  function aufgabe(t, gesperrt) {
    const knopf = t.eigene
      ? `<button class="knopf-hell" data-pool-entfernen="${esc(t.id)}" ${gesperrt}>Aus dem Pool entfernen</button>`
      : `<select class="eingabe auswahl" data-pool-melden="${esc(t.id)}" aria-label="Aufgabe melden" ${gesperrt}>
          <option value="">Melden …</option><option value="falsch">Lösung ist falsch</option>
          <option value="original">Aus Originalmaterial kopiert</option><option value="unpassend">Passt nicht zum Kurs</option></select>`;
    return `<li class="glas klausur-karte pool-aufgabe">
      <p class="klausur-frage">${formelText(esc(t.frage))}</p>
      <div class="klausur-aktionen"><span class="badge">${typen[t.typ]}</span>
        ${t.thema ? `<span class="badge">${esc(t.thema)}</span>` : ""}
        ${t.eigene ? '<span class="badge">Von dir</span>' : ""}
        ${t.geuebt ? '<span class="badge badge-neu">Geübt</span>' : ""}${knopf}</div></li>`;
  }

  function teilen(stand, gesperrt) {
    const { teilbar } = stand.pool;
    if (!teilbar.length) {
      return `<p class="klein">Es gibt hier gerade keine neuen eigenen Aufgaben. Teilbar sind Probeklausur-Entwürfe aus dem KI-Client
        und Übungsfragen aus Folien. Altklausuren und Fälle mit Unterfragen werden nicht angeboten.</p>`;
    }
    const gruppen = Map.groupBy ? Map.groupBy(teilbar, (t) => t.titel)
      : teilbar.reduce((m, t) => m.set(t.titel, [...(m.get(t.titel) || []), t]), new Map());
    return `<form data-pool-teilen>
      ${[...gruppen].map(([titel, liste]) => `<fieldset class="klausur-optionen"><legend><b>${esc(titel)}</b></legend>
        ${liste.map((t) => `<label class="klausur-option"><input type="checkbox" name="id" value="${esc(t.id)}"
          ${stand.wahl.has(t.id) ? "checked" : ""}><span class="klausur-frage">${formelText(esc(t.frage))}</span></label>`).join("")}</fieldset>`).join("")}
      <input class="eingabe" name="thema" maxlength="80" value="${esc(stand.thema)}" placeholder="Thema, z. B. Rentenrechnung (optional)" aria-label="Thema">
      <label class="pool-zusage"><input type="checkbox" name="eigenstaendig" required ${stand.zusage ? "checked" : ""}>
        <span>Diese Aufgaben habe ich selbst oder mit KI erstellt. Sie sind nicht aus Altklausuren, Folien oder anderen Quellen abgeschrieben.</span></label>
      <p class="klein">StudyHub vergleicht sie vorher mit deinen Kursunterlagen. Übertragen werden nur Aufgabe, Lösung und Thema.</p>
      <button class="pille" ${gesperrt}>${stand.beschaeftigt ? "Wird geprüft …" : "Ausgewählte teilen"}</button></form>`;
  }

  function verbunden(stand, gesperrt) {
    const { aufgaben, uebersprungen } = stand.pool;
    const themen = [...new Set(aufgaben.map((t) => t.thema).filter(Boolean))].sort((a, b) => a.localeCompare(b, "de"));
    if (!themen.includes(stand.filter)) stand.filter = "";
    const sichtbar = aufgaben.filter((t) => !stand.filter || t.thema === stand.filter);
    const neu = sichtbar.filter((t) => !t.geuebt).length;
    return `<p>${aufgaben.length ? `${sichtbar.length} ${sichtbar.length === 1 ? "Aufgabe" : "Aufgaben"}, davon ${neu} noch nicht geübt.
        Aufgaben und Lösungen im Pool sind ungeprüft.` : "Hier ist noch nichts. Teile die ersten Aufgaben und gib den Kurscode weiter."}</p>
      ${uebersprungen ? `<p class="klein">${uebersprungen} weitere brauchen eine neuere StudyHub-Version oder sind fehlerhaft.</p>` : ""}
      <div class="klausur-aktionen">
        ${themen.length ? `<select class="eingabe auswahl" data-pool-thema aria-label="Thema"><option value="">Alle Themen</option>
          ${themen.map((t) => `<option ${t === stand.filter ? "selected" : ""}>${esc(t)}</option>`).join("")}</select>` : ""}
        ${sichtbar.length ? `<button class="pille" data-pool-ueben ${gesperrt}>${sichtbar.length === 1 ? "1 Aufgabe" : `${Math.min(10, sichtbar.length)} Aufgaben`} üben</button>` : ""}
        <button class="knopf-hell" data-pool-code ${gesperrt}>Kurscode anzeigen</button>
        <button class="knopf-hell" data-pool-neu ${gesperrt}>Aktualisieren</button></div>
      ${stand.code ? `<p>Kurscode: <code class="pool-code">${esc(stand.code)}</code> <span class="klein">Nur an Leute aus deinem Kurs weitergeben.</span></p>` : ""}
      <details class="klausur-erweitert" data-pool-klappe="teilen" ${stand.offen.has("teilen") ? "open" : ""}><summary>Eigene Aufgaben teilen (${stand.pool.teilbar.length})</summary>${teilen(stand, gesperrt)}</details>
      <details class="klausur-erweitert" data-pool-klappe="liste" ${stand.offen.has("liste") ? "open" : ""}><summary>Alle Aufgaben ansehen</summary>
        <ul class="klausur-aufgaben">${sichtbar.map((t) => aufgabe(t, gesperrt)).join("")}</ul></details>
      ${automatik(stand.pool.automatisch, gesperrt)}
      <details class="klausur-erweitert" data-pool-klappe="trennen" ${stand.offen.has("trennen") ? "open" : ""}><summary>Verbindung</summary>
        <div class="klausur-werkzeug"><button class="knopf-hell" data-pool-trennen ${gesperrt}>Verbindung lösen</button>
        <span class="klein">Deine geteilten Aufgaben bleiben im Pool und lassen sich danach nicht mehr von dir entfernen.</span></div></details>`;
  }

  function zeichnen(_modul, details) {
    const kurs = details.kurs;
    if (!kurse.has(kurs)) {
      const neu = { pool: null, fehler: "", meldung: "", code: "", filter: "", thema: "", zusage: false, automatisch: true, wahl: new Set(), offen: new Set(), beschaeftigt: false };
      kurse.set(kurs, neu);
      setTimeout(() => laden(kurs, neu), 0);
    }
    const stand = kurse.get(kurs);
    const gesperrt = stand.beschaeftigt ? "disabled" : "";
    const inhalt = !stand.pool ? (stand.fehler ? '<button class="knopf-hell" data-pool-nochmal>Erneut versuchen</button>' : "<p>Aufgabenpool lädt …</p>")
      : stand.pool.verbunden ? verbunden(stand, gesperrt)
        : stand.pool.bereit ? verbinden(stand, gesperrt)
          : "<p>Der gemeinsame Aufgabenpool ist noch nicht freigeschaltet.</p>";
    return `<section class="platzhalter glas pool" data-pool-kurs="${esc(kurs)}"><h2>Aufgabenpool</h2>
      <div role="status">${stand.meldung ? `<p>${esc(stand.meldung)}</p>` : ""}</div>
      ${stand.fehler ? `<p role="alert">${esc(stand.fehler)}</p>` : ""}${inhalt}</section>`;
  }

  function ergebnis(antwort) {
    const teile = [`${antwort.neu} geteilt`];
    if (antwort.doppelt) teile.push(`${antwort.doppelt} gab es schon`);
    const quellen = antwort.abgelehnt.map((a) => `„${a.frage.slice(0, 60)}“ steht fast wörtlich in ${a.pfad.split("/").pop()}, S. ${a.seite}`);
    return teile.join(", ") + (quellen.length ? `. Nicht geteilt: ${quellen.join("; ")}.` : ".");
  }

  const kontext = (el) => {
    const kurs = el.closest("[data-pool-kurs]")?.dataset.poolKurs;
    return kurs ? [kurs, kurse.get(kurs)] : [];
  };

  document.addEventListener("submit", (event) => {
    const form = event.target.closest("[data-pool-beitreten], [data-pool-teilen]");
    if (!form) return;
    event.preventDefault();
    const [kurs, stand] = kontext(form);
    stand.meldung = "";
    if (form.matches("[data-pool-beitreten]")) {
      anfrage(kurs, stand, url(kurs), "POST", { code: form.elements.code.value, automatisch: stand.automatisch });
      return;
    }
    if (!stand.wahl.size) { zeigeToast("Wähle mindestens eine Aufgabe aus."); return; }
    anfrage(kurs, stand, url(kurs, "/teilen"), "POST",
      { ids: [...stand.wahl], thema: stand.thema, eigenstaendig: true }, (antwort) => {
        stand.pool = antwort.pool;
        stand.wahl.clear();
        stand.zusage = false;
        stand.meldung = ergebnis(antwort);
      });
  });

  document.addEventListener("input", (event) => {
    const el = event.target;
    if (!el.closest?.("[data-pool-teilen]")) return;
    const [, stand] = kontext(el);
    if (el.name === "id") stand.wahl[el.checked ? "add" : "delete"](el.value);
    if (el.name === "thema") stand.thema = el.value;
    if (el.name === "eigenstaendig") stand.zusage = el.checked;
  });

  document.addEventListener("change", (event) => {
    const el = event.target;
    const [kurs, stand] = el.matches?.("[data-pool-thema], [data-pool-melden], [data-pool-automatisch]") ? kontext(el) : [];
    if (!kurs) return;
    if (el.matches("[data-pool-thema]")) {
      stand.filter = el.value;
      zeichneNeu(kurs);
    } else if (el.matches("[data-pool-automatisch]")) {
      if (stand.pool.verbunden) anfrage(kurs, stand, url(kurs), "PATCH", { an: el.checked });
      else stand.automatisch = el.checked;
    } else if (el.value) {
      anfrage(kurs, stand, url(kurs, "/melden"), "POST", { id: el.dataset.poolMelden, grund: el.value }, () => {
        stand.meldung = "Gemeldet. Die Aufgabe ist bei dir ausgeblendet, nach einer zweiten Meldung für alle.";
      });
    }
  });

  document.addEventListener("toggle", (event) => {
    const klappe = event.target.dataset?.poolKlappe;
    if (klappe) kontext(event.target)[1]?.offen[event.target.open ? "add" : "delete"](klappe);
  }, true);

  document.addEventListener("click", (event) => {
    const el = event.target.closest("[data-pool-anlegen], [data-pool-ueben], [data-pool-code], [data-pool-neu], [data-pool-trennen], [data-pool-entfernen], [data-pool-nochmal]");
    if (!el) return;
    const [kurs, stand] = kontext(el);
    const ziel = aktuelleRoute().modul;
    stand.meldung = "";
    if (el.matches("[data-pool-nochmal]")) laden(kurs, stand);
    else if (el.matches("[data-pool-anlegen]")) anfrage(kurs, stand, url(kurs), "POST", { automatisch: stand.automatisch });
    else if (el.matches("[data-pool-neu]")) anfrage(kurs, stand, url(kurs, "/aktualisieren"), "POST");
    else if (el.matches("[data-pool-code]")) anfrage(kurs, stand, url(kurs, "/code"), "POST", undefined, (a) => { stand.code = a.code; });
    else if (el.matches("[data-pool-ueben]")) {
      anfrage(kurs, stand, url(kurs, "/ueben"), "POST", { anzahl: 10, thema: stand.filter }, () => {
        kurse.delete(kurs);
        PROBEKLAUSUR.vergessen(kurs);
        location.hash = `#/modul/${ziel}/probeklausur`;
      });
    } else if (!el.dataset.sicher) {
      el.dataset.sicher = "1";
      el.textContent = el.matches("[data-pool-trennen]") ? "Wirklich lösen?" : "Wirklich entfernen?";
    } else if (el.matches("[data-pool-trennen]")) {
      anfrage(kurs, stand, url(kurs), "DELETE", undefined, () => { stand.code = ""; });
    } else {
      anfrage(kurs, stand, `${url(kurs, "/aufgabe")}&id=${encodeURIComponent(el.dataset.poolEntfernen)}`, "DELETE");
    }
  });

  return { zeichnen };
})();
