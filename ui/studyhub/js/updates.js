// Der Server entscheidet über Signatur, Reihenfolge und freie Installationszeit.
const UPDATES = (() => {
  let state = {}, waiting = false;
  function view(settings = false) {
    if (!state.enabled) return "";
    const u = state.update;
    if (!settings && ((!u || state.later) && !waiting && !state.notice)) return "";
    const button = (key, text, primary = false) =>
      `<button class="${primary ? "pille" : "knopf-hell"}" data-upgrade="${key}" ${waiting ? "disabled" : ""}>${text}</button>`;
    return `<section class="${settings ? "update-info" : "hinweis-leiste glas update-info"}" aria-live="polite">
      <div><strong>${u ? "StudyHub " + esc(u.version) + " ist verfügbar" : "Softwareupdate"}</strong>
      ${u ? `<p>${esc(u.news)}</p><small>Die App startet nach dem Update neu.</small>` : ""}
      <p>${esc(waiting || state.notice || state.message || "")}</p></div>
      <div class="update-actions">
      ${u ? button("install","Jetzt aktualisieren",true) : ""}
      ${settings ? (state.connected ? button("disconnect","Google trennen") : button("connect","Mit Google verbinden",true)) : ""}
      ${settings ? button("check","Nach Updates suchen") : button("later",u ? "Später" : "Schließen")}
      ${settings ? `<label><input type="checkbox" data-upgrade-auto ${state.auto ? "checked" : ""} ${waiting ? "disabled" : ""}> Updates beim nächsten Start installieren</label>` : ""}
      </div></section>`;
  }
  function draw() {
    document.querySelectorAll("[data-update-view]").forEach(el => {
      el.innerHTML = view(el.dataset.updateView === "settings");
    });
  }
  async function run(action) {
    if (waiting || LIVE.sync?.demo || !LIVE.aktiv) return;
    if (action === "later" && !state.update) {state.notice = "";draw();return;}
    waiting = action === "connect" ? "Im Browser das eingeladene Konto wählen und ggf. StudyHub-Startpaket.zip auswählen …" : action === "install" ? "Paket wird geladen und geprüft …" : "Bitte warten …";
    if (action !== "start" && action !== "checkSilent") draw();
    try {
      state = await api("/api/app-update/" + (action === "checkSilent" ? "check" : action)
        + "?build=" + encodeURIComponent(state.update?.build || ""), {method:"POST"});
    } catch {
      state.message = "Update-Dienst gerade nicht erreichbar.";
    } finally {waiting = false;draw();}
  }
  document.addEventListener("click", e => {
    const b = e.target.closest("[data-upgrade]");
    if (b) run(b.dataset.upgrade);
  });
  document.addEventListener("change", e => {
    if (e.target.matches("[data-upgrade-auto]")) run(e.target.checked ? "on" : "off");
  });
  return {view, start() {
    run("start");
    setInterval(() => {if (!document.hidden) run("checkSilent");}, 4*60*60*1000);
  }};
})();
