// =====================================================
// Baustein „ecoreps“ (Tab im Kurs): Kursseite mit aufklappbaren Videos, offline
//
// Daten: /api/studyhub → details[<Modul>].features.ecoreps = { kurs, videos: [{ id, titel, bereich }] } (server/features/ecoreps/), nur bei
// Kursordnern mit zugeordnetem ecoreps-Kurs; sonst gibt es den Tab nicht. Die Seite selbst kommt fertig vom
// Server (GET /api/ecoreps/seite/<kurs>, ecoreps/site.py) und läuft in einem iframe; Bilder und Videos über
// /api/ecoreps/medien/… Dieselbe Seite liegt als Datei Kursseite.html im Zielordner.
// Leiste über der Seite: geladene Videos in QuickTime (POST …/video/<id>/oeffnen) und
// „Im Browser öffnen“ (POST /api/ecoreps/seite/<kurs>/browser: Kursseite.html, läuft auch ohne StudyHub).
// Klick auf eine Videokarte im PDF mit Einstellung „StudyHub“: main.py ruft ecorepsOeffnen(Kursordner, Video).
//
// Vollbild (Knopf in der Leiste, Esc beendet): nur noch der Kurs, ohne Register, Suche und Tabs. Im App-Fenster
// schaltet macOS dazu auf Vollbild (main.py, Bridge.fullscreen), im Browser die Seite selbst.
// =====================================================

const ECOREPS_VOLLBILD = { an: false, fenster: false }; // fenster: Vollbild kam von uns, also auch wieder beenden

const ECOREPS_SEITE = { video: "", kapitel: "" }; // Sprungziel für die nächste Anzeige (#v-<vimeo-id> bzw. #k-<kapitel-id>)

// Zuordnung Vorlesung ↔ Kapitel („dazu passt ecoreps-Kapitel 4“), Zustand des offenen Auswahlfelds
const ECOREPS_ZU = { offen: "", kapitel: null, vorschlag: [], laedt: false, meldung: "" };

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
  const ziel = ECOREPS_SEITE.video ? `#v-${encodeURIComponent(ECOREPS_SEITE.video)}`
    : ECOREPS_SEITE.kapitel ? `#k-${encodeURIComponent(ECOREPS_SEITE.kapitel)}` : "";
  ECOREPS_SEITE.video = ECOREPS_SEITE.kapitel = "";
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

// Zuordnung (Dokumente-Tab): Zeile unter der Vorlesung, siehe ecorepsHinweis und server/ecoreps/zuordnung.py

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

// Zeile unter einer Vorlesung: „Dazu passt ecoreps 04 …“ oder (beim Darüberfahren) „ecoreps-Kapitel zuordnen“.
// Texte kommen maskiert vom Server, der Pfad der Datei nur als Kurz-ID ins HTML.
function ecorepsHinweis(m, d, f) {
  if (!ecorepsDa(d) || !f.lernbar) return "";
  const z = d.features.ecoreps.zuordnung?.[LIVE.pfade[f.id]];
  const offen = ECOREPS_ZU.offen === f.id;
  const knopf = (aktion, text, extra = "") => `<button class="knopf-hell ecoreps-mini" data-aktion="${aktion}" data-id="${f.id}" data-modul="${m.id}" data-kurs="${esc(d.features.ecoreps.kurs)}" ${extra}>${text}</button>`;
  const kopf = z
    ? `<span class="klein">Dazu passt ecoreps <b>${z.nr} ${z.titel}</b>${z.von === "ki" ? " (KI-Vorschlag bestätigt)" : ""}</span>
       ${knopf("ecoreps-zu-oeffnen", "Im Kurs öffnen", `data-kapitel="${z.id}"`)}${knopf("ecoreps-zu-offen", "Ändern")}${knopf("ecoreps-zu-loesen", "Lösen")}`
    : offen ? "" : `<span class="ecoreps-zu-leer">${knopf("ecoreps-zu-offen", "ecoreps-Kapitel zuordnen")}</span>`;
  let feld = "";
  if (offen) {
    const gruppen = {};
    for (const k of ECOREPS_ZU.kapitel || []) (gruppen[k.bereich] ||= []).push(k);
    const optionen = Object.entries(gruppen).map(([bereich, liste]) => `<optgroup label="${bereich}">${liste.map((k) =>
      `<option value="${k.id}" ${z?.id === k.id ? "selected" : ""}>${k.nr} ${k.titel}</option>`).join("")}</optgroup>`).join("");
    const vorschlaege = ECOREPS_ZU.vorschlag.map((k) => `<button class="knopf-hell ecoreps-mini" data-aktion="ecoreps-zu-nimm" data-id="${f.id}" data-modul="${m.id}" data-kurs="${esc(d.features.ecoreps.kurs)}"
      data-kapitel="${k.id}" title="${k.grund}">${k.nr} ${k.titel}</button>`).join("");
    feld = `<div class="ecoreps-zu-feld">
      ${ECOREPS_ZU.kapitel ? `<select class="kategorie-wahl" id="ecoreps-zu-wahl" aria-label="ecoreps-Kapitel">${optionen}</select>
        ${knopf("ecoreps-zu-speichern", "Speichern")}
        ${knopf("ecoreps-zu-vorschlag", ECOREPS_ZU.laedt ? "KI sucht …" : "KI-Vorschlag", ECOREPS_ZU.laedt ? "disabled" : "")}
        ${knopf("ecoreps-zu-zu", "Abbrechen")}` : '<span class="klein">Lade Kapitel …</span>'}
      ${vorschlaege ? `<div class="klein">KI schlägt vor (antippen zum Übernehmen): ${vorschlaege}</div>` : ""}
      ${ECOREPS_ZU.meldung ? `<div class="klein">${esc(ECOREPS_ZU.meldung)}</div>` : ""}
    </div>`;
  }
  return kopf || feld ? `<div class="ecoreps-zuordnung">${kopf}${feld}</div>` : "";
}

async function ecorepsZuPut(kurs, id, kapitel, von = "manuell") {
  try {
    await api(`/api/ecoreps/zuordnung/${encodeURIComponent(kurs)}?by=${von}`, { method: "PUT", body: { datei: LIVE.pfade[id], kapitel } });
    Object.assign(ECOREPS_ZU, { offen: "", vorschlag: [], meldung: "" });
    await LIVE.laden();
  } catch (fehler) {
    ECOREPS_ZU.meldung = fehler.message;
  }
  neuZeichnen();
}

FEATURES.register({
  id: "ecoreps",
  probieren: { kurz: "ecoreps-Kurse offline als PDF mit Videos", ziel: () => "#/einstellungen", hinweis: "ecoreps braucht einen eigenen Zugang",
    danach: () => [...document.querySelectorAll("#inhalt h2")].find((h) => h.textContent.trim() === "ecoreps")?.scrollIntoView() },
  name: "ecoreps",
  fehltImKurs: (d) => (ecorepsDa(d) ? "" : "Noch kein abgeglichener ecoreps-Kurs für dieses Fach (Einstellungen › ecoreps)"),
  kursTabs: [{
    id: "ecoreps", name: "ecoreps", icon: "probeklausur", gruppe: "Grundlage", rang: 20, nurLive: true,
    fuer: ecorepsDa, zeichnen: tabEcoreps,
  }],
  dateiHinweise: [{ zeichnen: ecorepsHinweis }],
  aktionen: {
    "ecoreps-zu-offen": async (ds) => {
      Object.assign(ECOREPS_ZU, { offen: ds.id, vorschlag: [], meldung: "", kapitel: null });
      neuZeichnen();
      try {
        ECOREPS_ZU.kapitel = await api(`/api/ecoreps/zuordnung/${encodeURIComponent(ds.kurs)}/kapitel`);
      } catch (fehler) {
        ECOREPS_ZU.kapitel = [];
        ECOREPS_ZU.meldung = fehler.message;
      }
      neuZeichnen();
    },
    "ecoreps-zu-zu": () => {
      ECOREPS_ZU.offen = "";
      neuZeichnen();
    },
    "ecoreps-zu-speichern": (ds) => {
      const wahl = document.getElementById("ecoreps-zu-wahl")?.value;
      return wahl ? ecorepsZuPut(ds.kurs, ds.id, wahl) : undefined;
    },
    "ecoreps-zu-nimm": (ds) => ecorepsZuPut(ds.kurs, ds.id, ds.kapitel, "ki"),
    "ecoreps-zu-loesen": (ds) => ecorepsZuPut(ds.kurs, ds.id, null),
    "ecoreps-zu-vorschlag": async (ds) => {
      Object.assign(ECOREPS_ZU, { laedt: true, meldung: "", vorschlag: [] });
      neuZeichnen();
      try {
        const antwort = await api(`/api/ecoreps/zuordnung/${encodeURIComponent(ds.kurs)}/vorschlag`, { method: "POST", body: { datei: LIVE.pfade[ds.id] } });
        ECOREPS_ZU.vorschlag = antwort.vorschlaege;
        if (!antwort.vorschlaege.length) ECOREPS_ZU.meldung = "Die KI hat kein passendes Kapitel gefunden";
      } catch (fehler) {
        ECOREPS_ZU.meldung = fehler.message;
      }
      ECOREPS_ZU.laedt = false;
      neuZeichnen();
    },
    "ecoreps-zu-oeffnen": (ds) => {
      ECOREPS_SEITE.kapitel = ds.kapitel;
      location.hash = `#/modul/${ds.modul}/ecoreps`;
    },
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
