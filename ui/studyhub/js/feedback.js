// StudyHub – Feedback an den Entwickler (Knopf oben rechts und Einstellungen › Über die App).
// Der Entwurf bleibt erhalten, bis er gesendet ist; gesendet wird nur, was im Fenster steht.
const FEEDBACK = (() => {
  const entwurf = { text: "", kontakt: "" };

  function oeffnen() {
    if (document.getElementById("feedback")) return;
    const dialog = document.createElement("dialog");
    dialog.id = "feedback";
    dialog.className = "glas-stark";
    dialog.setAttribute("aria-labelledby", "feedback-titel");
    dialog.innerHTML = `
      <h2 id="feedback-titel">Feedback</h2>
      <p>Fehlt dir etwas, oder läuft etwas nicht? Schreib es dem Entwickler von StudyHub.</p>
      <form>
        <textarea class="tutor-feld" name="text" rows="6" maxlength="4000" required aria-label="Deine Nachricht"
          placeholder="Mir fehlt …">${esc(entwurf.text)}</textarea>
        <input class="tutor-feld" name="kontakt" maxlength="200" value="${esc(entwurf.kontakt)}"
          aria-label="Kontakt für eine Antwort (freiwillig)" placeholder="E-Mail oder Name, falls du eine Antwort willst (freiwillig)">
        <p class="klein">Gesendet werden nur diese zwei Felder und die App-Version, keine Dateien, Kurse oder Protokolle.
          Bitte keine Passwörter hineinschreiben.</p>
        <p class="klein feedback-fehler" role="alert"></p>
        <div class="guide-kopf">
          <button type="button" class="knopf-hell" data-feedback="zu">Schließen</button>
          <button class="pille">Senden</button>
        </div>
      </form>`;
    document.body.appendChild(dialog);
    const form = dialog.querySelector("form");
    form.addEventListener("input", () => Object.assign(entwurf, { text: form.elements.text.value, kontakt: form.elements.kontakt.value }));
    form.addEventListener("submit", senden);
    dialog.addEventListener("close", () => dialog.remove());
    dialog.querySelector('[data-feedback="zu"]').addEventListener("click", () => dialog.close());
    // Tastenkürzel der App (z. B. Lernkarten) sollen beim Tippen nicht mitlaufen
    dialog.addEventListener("keydown", (event) => event.stopPropagation());
    dialog.showModal();
    form.elements.text.focus();
  }

  async function senden(event) {
    event.preventDefault();
    const form = event.target;
    const knopf = form.querySelector(".pille");
    const fehler = form.querySelector(".feedback-fehler");
    if (!entwurf.text.trim()) return form.elements.text.focus();
    if (!LIVE.aktiv) return void (fehler.textContent = "Senden geht nur in der laufenden App.");
    knopf.disabled = true;
    knopf.textContent = "Sende …";
    fehler.textContent = "";
    try {
      await api("/api/feedback", { method: "POST", body: { text: entwurf.text, contact: entwurf.kontakt } });
      Object.assign(entwurf, { text: "", kontakt: "" });
      form.closest("dialog").close();
      zeigeToast("Danke, dein Feedback ist angekommen");
    } catch (error) {
      knopf.disabled = false;
      knopf.textContent = "Senden";
      fehler.textContent = error.message;
    }
  }

  document.addEventListener("click", (event) => {
    if (event.target.closest("[data-feedback-start]")) oeffnen();
  });
  return { oeffnen };
})();
