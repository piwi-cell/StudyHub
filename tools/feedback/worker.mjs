// Feedback aus der App: Jeder darf senden, nur mit dem Passwort (Secret PASSWORT) lässt sich lesen und löschen.
// Gespeichert werden Text, freiwilliger Kontakt, App-Version und Zeit, keine Kennung und keine IP-Adresse.
export const LIMITS = {
  body: 20_000, // Bytes je Anfrage
  text: 4000,
  kontakt: 200,
  proTag: 100, // Obergrenze gegen Spam, für alle zusammen
  gesamt: 2000,
};

class Fehler extends Error {
  constructor(status, text) { super(text); this.status = status; }
}
const json = (daten, status = 200) => new Response(JSON.stringify(daten), {
  status,
  headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", "x-content-type-options": "nosniff" },
});
const esc = (s) => s.replace(/[&<>"']/g, (z) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[z]);

async function annehmen(request, db) {
  if (request.headers.get("content-type") !== "application/json") throw new Fehler(415, "JSON erwartet");
  if (!(Number(request.headers.get("content-length")) <= LIMITS.body)) throw new Fehler(413, "Die Nachricht ist zu lang");
  let daten;
  try { daten = JSON.parse(await request.text()); } catch { daten = null; }
  const { text, kontakt = "", version = "" } = daten || {};
  const passt = (wert, max) => typeof wert === "string" && wert.length <= max;
  if (!passt(text, LIMITS.text) || !text.trim() || !passt(kontakt, LIMITS.kontakt) || !passt(version, 20)) {
    throw new Fehler(400, "Ungültige Anfrage");
  }
  const zeit = new Date().toISOString();
  const { alle, heute } = await db.prepare("SELECT COUNT(*) AS alle, COALESCE(SUM(zeit >= ?), 0) AS heute FROM feedback")
    .bind(zeit.slice(0, 10)).first();
  if (heute >= LIMITS.proTag || alle >= LIMITS.gesamt) throw new Fehler(429, "Gerade wird kein weiteres Feedback angenommen");
  await db.prepare("INSERT INTO feedback (zeit, text, kontakt, version) VALUES (?, ?, ?, ?)")
    .bind(zeit, text.trim(), kontakt.trim(), version).run();
  return json({ ok: true }, 201);
}

// --- Private Ansicht (Anmeldung über den Dialog des Browsers, Benutzername beliebig) ---------------

const hash = async (s) => new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s)));

async function angemeldet(request, passwort) {
  if (!passwort) return false;
  const kopf = request.headers.get("authorization") || "";
  if (!kopf.startsWith("Basic ")) return false;
  let klar;
  try { klar = new TextDecoder().decode(Uint8Array.from(atob(kopf.slice(6)), (z) => z.charCodeAt(0))); } catch { return false; }
  const [a, b] = await Promise.all([hash(klar.slice(klar.indexOf(":") + 1)), hash(passwort)]);
  return a.reduce((diff, wert, i) => diff | (wert ^ b[i]), 0) === 0; // Vergleich in gleichbleibender Zeit
}

async function ansicht(db) {
  const { results } = await db.prepare("SELECT * FROM feedback ORDER BY id DESC LIMIT ?").bind(LIMITS.gesamt).all();
  const eintraege = results.map((r) => `<article><small>${esc(r.zeit.slice(0, 16).replace("T", " "))} UTC · Version ${esc(r.version || "?")}${
    r.kontakt ? ` · ${esc(r.kontakt)}` : ""}</small><p>${esc(r.text)}</p>
    <form method="post" action="/loeschen"><input type="hidden" name="id" value="${Number(r.id)}"><button>Löschen</button></form></article>`).join("");
  return new Response(`<!doctype html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>StudyHub-Feedback</title><style>
:root{color-scheme:light dark}body{font:16px/1.5 -apple-system,sans-serif;max-width:640px;margin:0 auto;padding:24px 16px}
article{border-top:1px solid #8884;padding:14px 0}small{opacity:.7}p{white-space:pre-wrap;overflow-wrap:anywhere;margin:6px 0 10px}
</style><h1>Feedback (${results.length})</h1>${eintraege || "<p>Noch nichts eingegangen.</p>"}</html>`, {
    headers: {
      "content-type": "text/html; charset=utf-8",
      "cache-control": "no-store",
      "x-content-type-options": "nosniff",
      "referrer-policy": "same-origin",
      "content-security-policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'",
    },
  });
}

export default {
  async fetch(request, env) {
    try {
      const url = new URL(request.url);
      const weg = `${request.method} ${url.pathname}`;
      if (weg === "POST /v1/feedback") {
        // Nur die App sendet, nie eine Webseite.
        if (request.headers.has("origin")) throw new Fehler(403, "Nicht erlaubt");
        return await annehmen(request, env.DB);
      }
      if (weg !== "GET /" && weg !== "POST /loeschen") throw new Fehler(404, "Nicht gefunden");
      if (!await angemeldet(request, env.PASSWORT)) {
        return new Response("Anmeldung nötig", { status: 401, headers: { "www-authenticate": 'Basic realm="StudyHub", charset="UTF-8"' } });
      }
      if (weg === "GET /") return await ansicht(env.DB);
      // Das Löschformular kommt nur von der Seite selbst (der Browser schickt die Anmeldung auch an fremde Formulare).
      if (request.headers.get("origin") !== url.origin) throw new Fehler(403, "Nicht erlaubt");
      const id = Number(new URLSearchParams(await request.text()).get("id"));
      await env.DB.prepare("DELETE FROM feedback WHERE id = ?").bind(id).run();
      return new Response(null, { status: 303, headers: { location: "/" } });
    } catch (fehler) {
      if (fehler instanceof Fehler) return json({ fehler: fehler.message }, fehler.status);
      return json({ fehler: "Der Feedback-Dienst antwortet gerade nicht" }, 503);
    }
  },
};
