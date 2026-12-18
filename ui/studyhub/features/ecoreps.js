// =====================================================
// Baustein „ecoreps“ (Tab im Kurs): Kursseite mit aufklappbaren Videos, offline
//
// Daten: /api/studyhub → details[<Modul>].features.ecoreps = { kurs, videos: [{ id, titel, bereich }] } (server/features/ecoreps/), nur bei
// Kursordnern mit zugeordnetem ecoreps-Kurs; sonst gibt es den Tab nicht. Die Seite selbst kommt fertig vom
// Server (GET /api/ecoreps/seite/<kurs>, ecoreps/site.py) und läuft in einem iframe; Bilder und Videos über
// /api/ecoreps/medien/… Dieselbe Seite liegt als Datei Kursseite.html im Zielordner.
// Kachel in der Übersicht und Leiste über der Seite: geladene Videos in QuickTime (POST …/video/<id>/oeffnen) und
// „Im Browser öffnen“ (POST /api/ecoreps/seite/<kurs>/browser: Kursseite.html, läuft auch ohne StudyHub).
// Klick auf eine Videokarte im PDF mit Einstellung „StudyHub“: main.py ruft ecorepsOeffnen(Kursordner, Video).
//
// Vollbild (Knopf in der Leiste, Esc beendet): nur noch der Kurs, ohne Register, Suche und Tabs. Im App-Fenster
// schaltet macOS dazu auf Vollbild (main.py, Bridge.fullscreen), im Browser die Seite selbst.
// =====================================================

const ECOREPS_VOLLBILD = { an: false, fenster: false }; // fenster: Vollbild kam von uns, also auch wieder beenden

const ECOREPS_SEITE = { video: "" }; // Sprungziel für die nächste Anzeige (#v-<vimeo-id>)

const ecorepsDa = (d) => Boolean(d?.features?.ecoreps?.kurs);

const ecorepsBrowserKnopf = (kurs) =>
  `<button class="knopf-hell" data-aktion="ecoreps-browser" data-kurs="${esc(kurs)}">Im Browser öffnen</button>`;

const ecorepsVideoZeile = (kurs, v) => `
  <li>
    <button class="zeile dok-zeile" data-aktion="ecoreps-video" data-kurs="${esc(kurs)}" data-video="${esc(v.id)}" title="In QuickTime öffnen">
      <span class="datei-icon" aria-hidden="true">▶</span>
      <span class="zeile-text"><span class="zeile-titel">${v.titel}</span><span class="klein">${v.bereich}</span></span>
    </button>
  </li>`;

function widgetEcoreps(m, d) {
  const { kurs, videos = [] } = d.features.ecoreps;
  return `
    <article class="widget glas">
      ${widgetKopf("ecoreps", "probeklausur", m.id, "ecoreps")}
      <p class="klein">${videos.length ? `${anzahl(videos.length, "Video", "Videos")} geladen · Klick öffnet QuickTime` : "Noch keine Videos geladen (Einstellungen › ecoreps)"}</p>
      ${videos.length ? `<ul class="liste-zeilen">${videos.slice(0, 4).map((v) => ecorepsVideoZeile(kurs, v)).join("")}</ul>` : ""}
      <div class="ecoreps-knoepfe"><a class="knopf-hell" href="#/modul/${m.id}/ecoreps">Kapitel ansehen</a>${ecorepsBrowserKnopf(kurs)}</div>
    </article>`;
}

const ecorepsVollbildText = () => (ECOREPS_VOLLBILD.an ? "Vollbild beenden" : "Vollbild");

// Nur Klasse und Knopf ändern, nicht neu zeichnen: Lesestelle und laufendes Video bleiben
async function ecorepsVollbild(an) {
  const v = ECOREPS_VOLLBILD;
  if (v.an === an) return;
  v.an = an;
  document.body.classList.toggle("ecoreps-vollbild", an);
  const knopf = document.getElementById("ecoreps-vollbild");
  if (knopf) knopf.textContent = ecorepsVollbildText();
  const fenster = window.pywebview?.api?.fullscreen;
  try {
    if (an) v.fenster = fenster ? await fenster(true) : (await document.documentElement.requestFullscreen(), true);
    else if (v.fenster) {
      v.fenster = false;
      if (fenster) await fenster(false);
      else if (document.fullscreenElement) await document.exitFullscreen();
    }
  } catch (_) {
    v.fenster = false; // ohne Vollbild des Fensters: die Ansicht füllt trotzdem das ganze Fenster
  }
}

function ecorepsEsc(e) {
  if (e.key !== "Escape" || e.target.closest?.("input") || e.target.ownerDocument?.fullscreenElement) return;
  if (ECOREPS_VOLLBILD.an) {
    e.preventDefault();
    ecorepsVollbild(false);
  }
}
document.addEventListener("keydown", ecorepsEsc);
// Tasten in der Kursseite (iframe) kommen hier sonst nicht an
window.ecorepsTasten = (rahmen) => rahmen.contentDocument?.addEventListener("keydown", ecorepsEsc);
// Browser: Esc beendet dort das Vollbild selbst
document.addEventListener("fullscreenchange", () => { if (!document.fullscreenElement) ecorepsVollbild(false); });
window.addEventListener("hashchange", () => { if (aktuelleRoute().tab !== "ecoreps") ecorepsVollbild(false); });

function tabEcoreps(m, d) {
  const { kurs, videos = [] } = d.features.ecoreps;
  const ziel = ECOREPS_SEITE.video ? `#v-${encodeURIComponent(ECOREPS_SEITE.video)}` : "";
  ECOREPS_SEITE.video = "";
  const src = `/api/ecoreps/seite/${encodeURIComponent(kurs)}?t=${encodeURIComponent(LIVE.token)}${ziel}`;
  return `
    <section class="ecoreps-tab">
      <div class="ecoreps-leiste">
        ${videos.length ? `<details class="ecoreps-videos"><summary class="knopf-hell">${anzahl(videos.length, "Video", "Videos")} in QuickTime</summary>
          <ul class="glas-stark liste-karte">${videos.map((v) => ecorepsVideoZeile(kurs, v)).join("")}</ul></details>`
    : '<span class="klein">Noch keine Videos geladen (Einstellungen › ecoreps)</span>'}
        <div class="ecoreps-knoepfe">${ecorepsBrowserKnopf(kurs)}
          <button class="knopf-hell" id="ecoreps-vollbild" data-aktion="ecoreps-vollbild">${ecorepsVollbildText()}</button></div>
      </div>
      <iframe class="ecoreps-rahmen" onload="ecorepsTasten(this)" src="${esc(src)}" title="ecoreps-Kursseite ${esc(m.name)}"></iframe>
    </section>`;
}

// Fenster nach vorn geholt (main.py): zum Tab „ecoreps“ des Kurses und dort zum Video
window.ecorepsOeffnen = (ordner, video) => {
  const m = alleModule().find((x) => x.kurs === ordner || x.name === ordner);
  if (!m) return;
  const r = aktuelleRoute();
  const rahmen = document.querySelector(".ecoreps-rahmen");
  if (r.modul === m.id && r.tab === "ecoreps" && rahmen?.contentWindow) {
    rahmen.contentWindow.location.hash = `v-${video}`; // Seite steht schon: nur springen, nicht neu laden
    return;
  }
  ECOREPS_SEITE.video = video;
  location.hash = `#/modul/${m.id}/ecoreps`;
};

FEATURES.register({
  id: "ecoreps",
  name: "ecoreps",
  fehltImKurs: (d) => (ecorepsDa(d) ? "" : "Noch kein abgeglichener ecoreps-Kurs für dieses Fach (Einstellungen › ecoreps)"),
  widgets: [{ id: "ecoreps", rang: 15, fuer: ecorepsDa, zeichnen: widgetEcoreps }],
  kursTabs: [{
    id: "ecoreps", name: "ecoreps", icon: "probeklausur", gruppe: "Grundlage", rang: 20, nurLive: true,
    fuer: ecorepsDa, zeichnen: tabEcoreps,
  }],
  aktionen: {
    "ecoreps-video": async (ds) => {
      try {
        await api(`/api/ecoreps/medien/${encodeURIComponent(ds.kurs)}/video/${encodeURIComponent(ds.video)}/oeffnen`, { method: "POST" });
      } catch (fehler) {
        zeigeToast(fehler.message);
      }
    },
    "ecoreps-vollbild": () => ecorepsVollbild(!ECOREPS_VOLLBILD.an),
    "ecoreps-browser": async (ds) => {
      zeigeToast("Kursseite wird im Browser geöffnet …");
      try {
        await api(`/api/ecoreps/seite/${encodeURIComponent(ds.kurs)}/browser`, { method: "POST" });
      } catch (fehler) {
        zeigeToast(fehler.message);
      }
    },
  },
});
