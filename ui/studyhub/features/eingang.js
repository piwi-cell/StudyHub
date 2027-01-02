// =====================================================
// Baustein „Eingang“ (Seite #/eingang): Dateien ablegen, die KI sortiert sie ein
//
// Daten: GET /api/eingang (server/features/eingang/). Dateien kommen per Ziehen und Ablegen (Startseite,
// Einstellungen, Eingang; auf einer Kursseite landen sie wie bisher direkt im Kurs), über den nativen Dialog
// (POST /api/eingang/pfade, auch Ordner) oder über den Eingangsordner <Zielordner>/Eingang (holt der Server ab). Die KI wählt im Hintergrund Kurs oder „Allgemein“ und eine Kategorie;
// Eindeutiges liegt danach unter <Kurs>/Eigene Dateien/<Kategorie>/, Unsicheres wartet hier mit dem Vorschlag.
// =====================================================

const EINGANG = {
  daten: null, // Antwort von /api/eingang
  laedt: false,
  fehler: "",
  timer: null, // Nachladen, solange die KI prüft
  stand: 0, // Zeitpunkt der letzten Antwort (ms)
  abgelegt: null, // Zahl der abgelegten Einträge beim letzten Laden
};

const egRoute = () => aktuelleRoute().seite === "eingang";

async function eingangLaden() {
  EINGANG.laedt = true;
  try {
    EINGANG.daten = await api("/api/eingang");
    EINGANG.fehler = "";
  } catch (fehler) {
    EINGANG.fehler = fehler.message;
  } finally {
    EINGANG.laedt = false;
    EINGANG.stand = Date.now();
  }
  clearTimeout(EINGANG.timer);
  const pruefe = EINGANG.daten?.eintraege.some((e) => e.status === "pruefe");
  if (pruefe) EINGANG.timer = setTimeout(eingangLaden, 2000);
  // Neu Einsortiertes erscheint gleich in der Kursliste (z. B. „Allgemein“ beim ersten Mal)
  const abgelegt = EINGANG.daten?.eintraege.filter((e) => e.status === "abgelegt").length ?? 0;
  if (abgelegt !== EINGANG.abgelegt) {
    EINGANG.abgelegt = abgelegt;
    await LIVE.laden().catch(() => {});
    if (aktuelleRoute().modul) route(); // z. B. Tab „Dokumente“ nach „Von Claude einsortieren lassen“
  }
  if (egRoute()) route();
}

async function eingangSenden(dateien) {
  if (!dateien.length) return;
  try {
    let r;
    if (typeof dateien[0] === "string") {
      r = await api("/api/eingang/pfade", { method: "POST", body: { paths: dateien } });
    } else {
      const form = new FormData();
      for (const datei of dateien) form.append("files", datei, datei.name);
      const antwort = await fetch("/api/eingang", { method: "POST", headers: { "x-app-token": LIVE.token }, body: form });
      r = await antwort.json().catch(() => ({}));
      if (!antwort.ok) throw new Error(r.detail || `Fehler ${antwort.status}`);
    }
    const abgelehnt = r.fehler.length ? ` · ${r.fehler.length} abgelehnt (${r.fehler[0]})` : "";
    zeigeToast(`${r.angenommen === 1 ? "1 Datei" : `${r.angenommen} Dateien`} im Eingang, die KI sortiert ein …${abgelehnt}`);
  } catch (fehler) {
    zeigeToast(`Eingang: ${fehler.message}`);
  }
  if (egRoute()) eingangLaden();
  else location.hash = "#/eingang";
}

function eingangWaehlen(ordner) {
  const bruecke = window.pywebview?.api;
  if (bruecke?.pick_files) {
    const wahl = ordner ? bruecke.pick_folder().then((p) => (p ? [p] : [])) : bruecke.pick_files();
    wahl.then((pfade) => eingangSenden(pfade || [])).catch((f) => zeigeToast(`Auswahl fehlgeschlagen: ${f.message || f}`));
    return;
  }
  const eingabe = document.createElement("input"); // Browser: nur Dateien (ZIP statt Ordner)
  eingabe.type = "file";
  eingabe.multiple = true;
  eingabe.hidden = true;
  document.body.append(eingabe);
  eingabe.addEventListener("change", () => {
    eingangSenden([...eingabe.files]);
    eingabe.remove();
  });
  eingabe.click();
}

const egZiel = (z) => (z.kategorie ? `${esc(z.kurs)} › ${esc(z.kategorie)}` : `${esc(z.kurs)} (Ordner mit Gliederung)`);

function egAuswahl(e, d) {
  const v = e.vorschlag || {};
  const kurse = d.kurse.map((k) => `<option ${k === v.kurs ? "selected" : ""}>${esc(k)}</option>`).join("");
  const kategorien = d.kategorien.map((k) => `<option ${k === (v.kategorie || "Sonstiges") ? "selected" : ""}>${esc(k)}</option>`).join("");
  return `
    <select class="eg-wahl" data-eg-kurs="${e.id}" aria-label="Kurs für ${esc(e.name)}">${kurse}</select>
    ${e.art === "ordner" ? "" : `<select class="eg-wahl" data-eg-kategorie="${e.id}" aria-label="Kategorie für ${esc(e.name)}">${kategorien}</select>`}
    <button class="pille" data-aktion="eg-ablegen" data-id="${e.id}">Ablegen</button>
    <button class="knopf-hell" data-aktion="eg-verwerfen" data-id="${e.id}">Verwerfen</button>`;
}

function seiteEingang() {
  const kopf = `
    <header class="modul-kopf mit-aura">
      <div class="aura aura-klein" aria-hidden="true"></div>
      <div><p class="eyebrow">Ablegen und sortieren lassen</p><h1>Eingang</h1>
        <p class="klein">Dateien irgendwo ins Fenster ziehen (außer in einen geöffneten Kurs, dort landen sie direkt im Kurs). Die KI legt sie in den passenden Kurs
        oder nach „Allgemein“, jeweils in eine Kategorie wie Altklausur oder Lernstrategie. Unsicheres wartet unten auf dich.</p></div>
    </header>
    <div class="einst-chips eg-knoepfe">
      <button class="knopf-hell" data-aktion="eg-dateien">Dateien wählen …</button>
      ${window.pywebview?.api?.pick_folder ? `<button class="knopf-hell" data-aktion="eg-ordner">Ordner wählen …</button>` : ""}
    </div>`;
  const ordner = EINGANG.daten?.ordner
    ? `<section class="eg-ordner glas"><div class="eg-text"><b>Eingangsordner</b>
        <span class="klein">Was in diesem Ordner landet, holt StudyHub automatisch ab, solange die App läuft, und die KI sortiert es ein.
        Tipp: im Browser als Download-Ordner wählen oder in die Finder-Seitenleiste ziehen.</span>
        <code class="klein">${esc(EINGANG.daten.ordner)}</code></div>
        <button class="knopf-hell" data-aktion="eg-ordner-zeigen">Im Finder öffnen</button></section>`
    : "";
  if (!LIVE.token) return `${kopf}<div class="platzhalter glas"><h2>Nur in der App</h2><p>Der Eingang braucht die laufende App.</p></div>`;
  const d = EINGANG.daten;
  if (d && !EINGANG.laedt && Date.now() - EINGANG.stand > 3000) eingangLaden(); // beim Öffnen auffrischen
  if (!d) {
    if (!EINGANG.laedt && !EINGANG.fehler) eingangLaden();
    return EINGANG.fehler ? `${kopf}<div class="platzhalter glas"><h2>Konnte nicht geladen werden</h2><p>${esc(EINGANG.fehler)}</p></div>`
      : `${kopf}<div class="schimmer"><span></span><span></span><span></span></div>`;
  }
  const nach = (status) => d.eintraege.filter((e) => e.status === status);
  const pruefe = nach("pruefe"), wartend = nach("wartend"), abgelegt = nach("abgelegt");

  const wartendHtml = wartend.map((e) => `
    <li class="eg-zeile glas">
      <div class="eg-text"><b>${esc(e.name)}</b>
        <span class="klein">${e.vorschlag ? `Vorschlag: ${egZiel({ ...e.vorschlag, kategorie: e.art === "ordner" ? "" : e.vorschlag.kategorie })} · ${esc(e.vorschlag.grund)}`
          : esc(e.fehler || "Noch kein Vorschlag")}</span></div>
      <div class="eg-aktionen">${egAuswahl(e, d)}</div>
    </li>`).join("");
  const abgelegtHtml = abgelegt.map((e) => `
    <li class="eg-zeile">
      <div class="eg-text"><b>${esc(e.name)}</b>
        <span class="klein">${icon("haken", 13)} ${egZiel(e.ziel)}${e.vorschlag?.grund ? ` · ${esc(e.vorschlag.grund)}` : ""}</span></div>
      <div class="eg-aktionen">${e.art === "datei" ? `<button class="knopf-hell" data-aktion="eg-zurueck" data-id="${e.id}">Rückgängig</button>` : ""}</div>
    </li>`).join("");

  return `${kopf}${ordner}
    ${pruefe.length ? `<p class="klein eg-pruefe">Die KI prüft ${pruefe.length === 1 ? "1 Datei" : `${pruefe.length} Dateien`} …</p>` : ""}
    <section class="eg-abschnitt"><h2>Wartet auf dich</h2>
      ${wartend.length ? `<ul class="eg-liste">${wartendHtml}</ul>` : `<p class="klein">Nichts offen.</p>`}</section>
    <section class="eg-abschnitt"><h2>Zuletzt einsortiert</h2>
      ${abgelegt.length ? `<ul class="eg-liste">${abgelegtHtml}</ul>` : `<p class="klein">Noch nichts einsortiert.</p>`}</section>`;
}

async function eingangKlick(ds) {
  const aktion = ds.aktion;
  if (aktion === "eg-dateien" || aktion === "eg-ordner") return eingangWaehlen(aktion === "eg-ordner");
  if (aktion === "eg-ordner-zeigen") {
    return api("/api/eingang/ordner/zeigen", { method: "POST" }).catch((f) => zeigeToast(f.message));
  }
  try {
    if (aktion === "eg-ablegen") {
      const kurs = document.querySelector(`[data-eg-kurs="${ds.id}"]`)?.value;
      const kategorie = document.querySelector(`[data-eg-kategorie="${ds.id}"]`)?.value || "Sonstiges";
      const e = await api(`/api/eingang/${ds.id}/ablegen`, { method: "POST", body: { kurs, kategorie } });
      zeigeToast(`Abgelegt: ${e.ziel.pfad}`);
      await LIVE.laden().catch(() => {});
    } else if (aktion === "eg-zurueck") {
      await api(`/api/eingang/${ds.id}/rueckgaengig`, { method: "POST" });
      zeigeToast("Zurück im Eingang");
      await LIVE.laden().catch(() => {});
    } else if (aktion === "eg-verwerfen") {
      await api(`/api/eingang/${ds.id}`, { method: "DELETE" });
    }
  } catch (fehler) {
    zeigeToast(fehler.message);
  }
  eingangLaden();
}

// Lose eigene Dateien eines Kurses (Gruppe „Nicht einsortiert“ im Tab „Dokumente“) von der KI sortieren lassen
async function eingangKursSortieren(ds) {
  try {
    const r = await api("/api/eingang/kurs", { method: "POST", body: { kurs: MODUL_DETAILS[ds.modul].kurs } });
    zeigeToast(`${r.angenommen === 1 ? "1 Datei" : `${r.angenommen} Dateien`} an Claude übergeben · Ergebnis und Rückgängig unter „Eingang“`);
    await LIVE.laden().catch(() => {});
    route();
    eingangLaden(); // prüft im Takt weiter, bis die KI fertig ist
  } catch (fehler) {
    zeigeToast(fehler.message);
  }
}

FEATURES.register({
  id: "eingang",
  probieren: { kurz: "Dateien reinziehen, die KI sortiert sie", ziel: () => "#/eingang" },
  dokumentKnoepfe: [{
    zeichnen: (m) => `<button class="knopf-hell knopf-kompakt" data-aktion="eg-kurs-sortieren" data-modul="${m.id}"
      title="Claude ordnet alle losen Dateien dieser Gruppe in Kategorien ein; Unsicheres wartet unter „Eingang“">${icon("funken", 16)} Von Claude einsortieren lassen</button>`,
  }],
  seiten: [{ id: "eingang", name: "Eingang", icon: "dokument", zeichnen: seiteEingang }],
  ablage: {
    ziel: (r) => !r.modul && r.seite !== "einrichtung",
    ablegen: (dateien) => eingangSenden(dateien),
    text: "Hier ablegen\nClaude sortiert in Kurs oder „Allgemein“ und Kategorie",
  },
  aktionen: Object.fromEntries(["eg-dateien", "eg-kurs-sortieren", "eg-ordner", "eg-ordner-zeigen", "eg-ablegen", "eg-zurueck", "eg-verwerfen"]
    .map((name) => [name, (ds) => (name === "eg-kurs-sortieren" ? eingangKursSortieren(ds) : eingangKlick(ds))])),
  tour: [{ ziel: 'a[href="#/eingang"]', text: "Dateien ablegen: Die KI sortiert sie in Kurs und Kategorie." }],
});
