const PROBEKLAUSUR = (() => {
  const kurse = new Map();
  const url = (kurs, aktion = "") => `/api/reader/probeklausur${aktion}?kurs=${encodeURIComponent(kurs)}`;
  const aktiv = (kurs) => {
    const route = aktuelleRoute();
    return route.tab === "probeklausur" && MODUL_DETAILS[route.modul]?.kurs === kurs;
  };
  const zeichneNeu = (kurs) => { if (aktiv(kurs)) neuZeichnen(); };
  const sekunden = (stand) => Math.max(0, Math.ceil((stand.frist - performance.now()) / 1000));
  function uebernehmen(stand, antwort) {
    stand.versuch = antwort.versuch;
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
      const stand = { laden: true, versuch: null, fehler: "", beschaeftigt: false, entwurf: Promise.resolve() };
      kurse.set(kurs, stand);
      laden(kurs, stand);
    }
    const stand = kurse.get(kurs);
    const v = stand.versuch;
    const fehler = stand.fehler ? `<p role="alert">${esc(stand.fehler)}</p>` : "";
    if (stand.laden) return '<div class="platzhalter glas"><p>Probeklausur lädt …</p></div>';
    if (!v) {
      return `<section class="platzhalter glas"><h2>Probeklausur</h2>
        <p>Bis zu drei Originalaufgaben aus deinem Kurs. Die Zeit läuft auch weiter, wenn du den Tab verlässt.</p>
        ${fehler}
        <form data-klausur-start data-kurs="${esc(kurs)}">
          <label>Bearbeitungszeit <select name="minuten" ${stand.beschaeftigt ? "disabled" : ""}>
            <option value="15">15 Minuten</option><option value="30" selected>30 Minuten</option>
            <option value="45">45 Minuten</option><option value="60">60 Minuten</option>
          </select></label>
          <button class="knopf-hell" ${stand.beschaeftigt ? "disabled" : ""}>Klausur starten</button>
        </form></section>`;
    }
    const rest = sekunden(stand);
    const abgelaufen = rest === 0;
    const editierbar = !v.abgegeben && !abgelaufen && !stand.beschaeftigt;
    const aufgaben = v.aufgaben.map((aufgabe, index) => {
      const note = v.bewertung?.[index];
      return `<li class="glas reader-runde">
        <p class="reader-frage-text">${esc(aufgabe.frage)}</p>
        ${v.abgegeben || abgelaufen ? `<p class="klein">Quelle: ${esc(aufgabe.quelle)}</p>` : ""}
        <label>Antwort zu Aufgabe ${index + 1}
          <textarea class="eingabe" rows="4" maxlength="4000" data-klausur-antwort="${index}" ${editierbar ? "" : "readonly"}>${esc(v.antworten[index])}</textarea>
        </label>
        ${note ? `<p><b>${urteile[note.urteil]}</b> · ${esc(note.rueckmeldung || "")}</p>
          ${note.musterantwort ? `<p>Musterantwort: ${esc(note.musterantwort)}</p>` : ""}` : ""}
      </li>`;
    }).join("");
    const status = v.bewertung
      ? `${v.bewertung.filter((item) => item.urteil === "richtig").length} von ${v.aufgaben.length} richtig`
      : v.abgegeben ? "Abgegeben" : abgelaufen ? "Zeit abgelaufen" : `Restzeit <b data-klausur-uhr>${zeit(rest)}</b>`;
    return `<section class="tab-inhalt" data-klausur-kurs="${esc(kurs)}">
      <h2>Probeklausur</h2><p>${status}</p>
      <ol class="reader-fragen">${aufgaben}</ol>
      ${fehler}<p role="status" data-klausur-speicher></p>
      ${v.bewertung
        ? `<button class="knopf-hell" data-klausur-neu>Weitere Probeklausur</button>`
        : `<form data-klausur-auswerten><button class="knopf-hell" ${stand.beschaeftigt ? "disabled" : ""}>
          ${stand.beschaeftigt ? "Wird ausgewertet …" : v.abgegeben || abgelaufen ? "Auswerten" : "Abgeben und auswerten"}
        </button></form>`}
    </section>`;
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
    stand.versuch.antworten[Number(feld.dataset.klausurAntwort)] = feld.value;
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
    const body = start ? { minuten: Number(form.elements.minuten.value) }
      : { id: stand.versuch.id, antworten: [...stand.versuch.antworten] };
    speichern(kurs, stand);
    Object.assign(stand, { beschaeftigt: true, fehler: "" });
    zeichneNeu(kurs);
    try {
      await stand.entwurf;
      uebernehmen(stand, await api(url(kurs, start ? "" : "/auswerten"), { method: "POST", body }));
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
    const knopf = event.target.closest("[data-klausur-neu]");
    if (!knopf) return;
    const kurs = knopf.closest("[data-klausur-kurs]").dataset.klausurKurs;
    kurse.get(kurs).versuch = null;
    zeichneNeu(kurs);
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
