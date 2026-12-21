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
    { ziel: "#sync-knopf", text: "Abgleich mit ILIAS von Hand starten. Bei einem VPN-Hinweis mit dem Uni-VPN oder Campusnetz verbinden und StudyHub geöffnet lassen. Die App prüft den Zugang alle zwei Minuten." },
    { ziel: "#tour-knopf", text: "Diese Tour kannst du hier jederzeit wieder ansehen." },
    { ziel: "#avatar", text: "Einstellungen: Zugang, Zielordner, KI und Bausteine zum Dazuschalten." },
  ];
  let schritte = [];
  let nr = 0;
  let angeboten = false; // automatisch höchstens einmal je Sitzung

  const sichtbar = (el) => el && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== "hidden";

  function sammeln() {
    return [...KERN, ...FEATURES.tour()]
      .map((s) => ({ ...s, el: document.querySelector(s.ziel) }))
      .filter((s) => sichtbar(s.el));
  }

  function zeichnen() {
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
    const s = schritte[nr];
    s.el.scrollIntoView({ block: "nearest" });
    const r = s.el.getBoundingClientRect();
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

  function starten() {
    schritte = sammeln();
    if (!schritte.length) {
      zeigeToast("Auf dieser Seite gibt es nichts zu zeigen");
      return;
    }
    nr = 0;
    zeichnen();
  }

  async function beenden() {
    document.getElementById("tour")?.remove();
    schritte = [];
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
    setTimeout(() => { if (aktuelleRoute().seite === "start" && !document.getElementById("tour")) starten(); }, 600);
  }

  document.addEventListener("click", (event) => {
    if (event.target.closest("[data-tour-start]")) {
      location.hash = "#/";
      setTimeout(starten, 300); // Startseite erst zeichnen lassen
      return;
    }
    const knopf = event.target.closest("[data-tour]");
    if (!knopf) return;
    ({ weiter: () => gehe(1), zurueck: () => gehe(-1), ende: beenden })[knopf.dataset.tour]();
  });

  document.addEventListener("keydown", (event) => {
    if (!document.getElementById("tour")) return;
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
