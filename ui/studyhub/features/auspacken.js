// Ergebnis einer Probeklausur auspacken: Karte umdrehen, Prozentzahl hochzählen, Platz unter den eigenen Klausuren.
// Genutzt vom Tab „Probeklausur“ und vom Klausurfenster (klausur.html). Braucht nur esc() von der Seite.
const AUSPACKEN = (() => {
  const zahl = (wert) => String(Math.round(wert * 10) / 10).replace(".", ",");
  const ruhig = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const UMFANG = 2 * Math.PI * 88;
  const INNEN = 2 * Math.PI * 72;
  const ring = (radius, umfang, wert, klasse) => `<circle class="${klasse}" cx="100" cy="100" r="${radius}"
    stroke-dasharray="${umfang}" stroke-dashoffset="${umfang * (1 - Math.min(100, wert) / 100)}"/>`;
  const stufe = (prozent) => (prozent >= 80 ? "gut" : prozent >= 50 ? "mittel" : "knapp");

  function verdeckt(ergebnis, id) {
    return `<div class="ausp" data-ausp="${esc(id)}">
      <button type="button" class="ausp-deckel" data-ausp-oeffnen>
        <span class="ausp-titel">${esc(ergebnis.titel || "Probeklausur")}</span>
        <span class="ausp-stempel">bewertet</span>
        <span class="ausp-tipp">Zum Auspacken klicken</span>
      </button></div>`;
  }

  function rangliste(rang, ohne) {
    if (!rang) return "";
    const wert = (k) => (ohne ? k.prozent_ohne : k.prozent);
    const liste = [...rang.klausuren].sort((a, b) => wert(b) - wert(a) || a.zeit - b.zeit);
    const platz = ohne ? rang.platz_ohne : rang.platz;
    if (rang.von < 2) return '<p class="klein">Deine erste Klausur in diesem Kurs. Ab der zweiten gibt es hier eine Rangliste.</p>';
    const vorher = !ohne && rang.vorher != null ? rang.klausuren.find((k) => k.diese).prozent - rang.vorher : null;
    return `<h3>Platz ${platz} von ${rang.von} deiner Klausuren</h3>
      ${vorher == null ? "" : `<p class="klein">${vorher > 0 ? `${vorher} Prozentpunkte besser als` : vorher < 0
        ? `${-vorher} Prozentpunkte unter` : "Gleichauf mit"} der vorigen Klausur</p>`}
      <ol class="ausp-rang">${liste.map((k) => {
        const p = 1 + liste.filter((x) => wert(x) > wert(k)).length;
        return `<li class="${k.diese ? "diese" : ""}"><span>${p}.</span>
          <span class="ausp-name">${esc(k.titel)}<small>${new Date(k.zeit * 1000).toLocaleDateString("de-DE")}</small></span>
          <meter min="0" max="100" value="${wert(k)}" aria-hidden="true"></meter><b>${wert(k)} %</b></li>`;
      }).join("")}</ol>`;
  }

  function dauer(e) {
    const min = Math.round((e.sekunden || 0) / 60);
    if (!min) return "";
    const mehr = e.minuten ? min - e.minuten : 0;
    return ` · ${min} ${min === 1 ? "Minute" : "Minuten"}${mehr > 0 ? `, ${mehr} über der Zeit` : ""}`;
  }

  function offen(e, ohne = false) {
    const prozent = ohne ? e.prozent_ohne : e.prozent;
    const punkte = ohne ? e.punkte_ohne : e.punkte;
    return `<div class="ausp-offen ${stufe(prozent)}">
      <div class="ausp-kopf">
        <div class="ausp-ring" role="img" aria-label="${e.prozent} Prozent${e.folgefehler ? `, ohne Folgefehler ${e.prozent_ohne} Prozent` : ""}">
          <svg viewBox="0 0 200 200" aria-hidden="true"><circle class="spur" cx="100" cy="100" r="88"/>
            ${ring(88, UMFANG, e.prozent, "aussen")}${e.folgefehler ? ring(72, INNEN, e.prozent_ohne, "innen") : ""}</svg>
          <b data-ausp-zahl="${prozent}">${prozent} %</b></div>
        <div><p class="ausp-spruch">${esc(e.spruch)}</p>
          <p>${punkte == null ? "" : `<b>${zahl(punkte)} von ${zahl(e.max_punkte)} Punkten</b>`}${dauer(e)}</p>
          ${e.folgefehler ? `<div class="segment" role="group" aria-label="Wertung">
            <button type="button" class="segment-knopf" data-ausp-wertung="mit" aria-pressed="${!ohne}">Mit Folgefehlern ${e.prozent} %</button>
            <button type="button" class="segment-knopf" data-ausp-wertung="ohne" aria-pressed="${ohne}">Ohne ${e.prozent_ohne} %</button></div>
            <p class="klein">${ohne ? "Nur Punkte, die ohne die Folgefehler-Regel stehen bleiben." : "Richtig weitergerechnet zählt voll, wie bei der Korrektur mit Folgefehlern."}</p>` : ""}
          ${e.abschnitte?.length ? `<ul class="ausp-teile">${e.abschnitte.map((a) =>
            `<li>${esc(a.titel)} <b>${zahl(a.punkte)}/${zahl(a.max_punkte)}</b></li>`).join("")}</ul>` : ""}</div>
      </div>${rangliste(e.rang, ohne)}</div>`;
  }

  // Zahl und Ringe laufen gemeinsam hoch, der Spruch kommt zum Schluss
  const hochzaehlen = (karte) => new Promise((ende) => {
    const feld = karte.querySelector("[data-ausp-zahl]");
    const ziel = Number(feld.dataset.auspZahl);
    const ringe = [...karte.querySelectorAll("circle:not(.spur)")].map((el) => ({
      el, umfang: Number(el.getAttribute("stroke-dasharray")), ende: Number(el.getAttribute("stroke-dashoffset")) }));
    const beginn = performance.now();
    karte.classList.add("zaehlt");
    const schritt = (jetzt) => {
      const t = Math.min(1, (jetzt - beginn) / 1600);
      const weg = 1 - (1 - t) ** 3;
      feld.textContent = `${Math.round(ziel * weg)} %`;
      ringe.forEach((r) => r.el.setAttribute("stroke-dashoffset", r.umfang + (r.ende - r.umfang) * weg));
      if (t < 1) return requestAnimationFrame(schritt);
      karte.classList.remove("zaehlt");
      if (ziel >= 85) konfetti(karte);
      ende();
    };
    requestAnimationFrame(schritt);
  });

  function konfetti(karte) {
    const lage = document.createElement("div");
    lage.className = "ausp-konfetti";
    lage.setAttribute("aria-hidden", "true");
    lage.innerHTML = Array.from({ length: 36 }, (_, n) =>
      `<i style="left:${(n * 61) % 100}%;--dreh:${(n * 137) % 360}deg;--weg:${120 + (n * 53) % 160}px;animation-delay:${(n % 9) * 40}ms"></i>`).join("");
    karte.append(lage);
    setTimeout(() => lage.remove(), 2600);
  }

  // Klick auf die verdeckte Karte. `laden(id)` deckt auf dem Server auf und liefert das Ergebnis, `fertig()` folgt danach.
  async function oeffnen(knopf, laden, fertig) {
    const huelle = knopf.closest("[data-ausp]");
    if (huelle.dataset.laeuft) return;
    huelle.dataset.laeuft = "1";
    try {
      const ergebnis = await laden(huelle.dataset.ausp);
      if (!ruhig()) {
        huelle.classList.add("dreht");
        await new Promise((weiter) => setTimeout(weiter, 380)); // Karte steht hochkant
      }
      huelle.innerHTML = offen(ergebnis);
      huelle.ergebnis = ergebnis;
      huelle.classList.replace("dreht", "gedreht");
      if (!ruhig()) await hochzaehlen(huelle.firstElementChild);
      fertig?.();
    } catch (error) {
      huelle.classList.remove("dreht");
      delete huelle.dataset.laeuft;
      throw error;
    }
  }

  const karte = (ergebnis, id) => (ergebnis.verdeckt ? verdeckt(ergebnis, id) : `<div class="ausp" data-ausp="${esc(id)}">${offen(ergebnis)}</div>`);

  // Wertung mit/ohne Folgefehler umschalten. `ergebnisZu(id)` liefert das Ergebnis der Karte.
  function umschalten(knopf, ergebnisZu) {
    const huelle = knopf.closest("[data-ausp]");
    const ergebnis = huelle.ergebnis || ergebnisZu(huelle.dataset.ausp);
    huelle.innerHTML = offen(ergebnis, knopf.dataset.auspWertung === "ohne");
    huelle.querySelector('[aria-pressed="true"]').focus();
  }

  return { karte, oeffnen, umschalten };
})();
