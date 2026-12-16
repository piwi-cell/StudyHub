// =====================================================
// Baustein „ecoreps“ (Tab im Kurs): Kursseite mit aufklappbaren Videos, offline
//
// Daten: /api/studyhub → details[<Modul>].features.ecoreps = { kurs } (server/features/ecoreps/), nur bei
// Kursordnern mit zugeordnetem ecoreps-Kurs; sonst gibt es den Tab nicht. Die Seite selbst kommt fertig vom
// Server (GET /api/ecoreps/seite/<kurs>, ecoreps/site.py) und läuft in einem iframe; Bilder und Videos über
// /api/ecoreps/medien/… Dieselbe Seite liegt als Datei Kursseite.html im Zielordner.
// Klick auf eine Videokarte im PDF mit Einstellung „StudyHub“: main.py ruft ecorepsOeffnen(Kursordner, Video).
// =====================================================

const ECOREPS_SEITE = { video: "" }; // Sprungziel für die nächste Anzeige (#v-<vimeo-id>)

function tabEcoreps(m, d) {
  const kurs = d.features.ecoreps.kurs;
  const ziel = ECOREPS_SEITE.video ? `#v-${encodeURIComponent(ECOREPS_SEITE.video)}` : "";
  ECOREPS_SEITE.video = "";
  const src = `/api/ecoreps/seite/${encodeURIComponent(kurs)}?t=${encodeURIComponent(LIVE.token)}${ziel}`;
  return `
    <section class="ecoreps-tab">
      <iframe class="ecoreps-rahmen" src="${esc(src)}" title="ecoreps-Kursseite ${esc(m.name)}"></iframe>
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
  kursTabs: [{
    id: "ecoreps", name: "ecoreps", icon: "probeklausur", gruppe: "Grundlage", rang: 20, nurLive: true,
    fuer: (d) => Boolean(d?.features?.ecoreps?.kurs), zeichnen: tabEcoreps,
  }],
});
