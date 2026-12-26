// Gemeinsamer Aufgabenpool: Wer den Kurscode kennt, darf lesen, beitragen und melden.
// Gespeichert werden nur Aufgaben sowie Hashes von Code und Gerätekennung, keine Namen, Antworten oder IP-Adressen.
export const LIMITS = {
  body: 400_000, // Bytes je Anfrage
  proSendung: 40, // Aufgaben je Anfrage
  proTag: 400, // neue Aufgaben je Pool und Tag
  proPool: 3000,
  poolsProTag: 50,
  seite: 200, // Aufgaben je Abruf
  meldungenBisAus: 2, // so viele Geräte blenden eine Aufgabe für alle aus
};
const ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";
const HEADERS = {
  "content-type": "application/json; charset=utf-8",
  "cache-control": "no-store",
  "x-content-type-options": "nosniff",
};

class Fehler extends Error {
  constructor(status, text) { super(text); this.status = status; }
}
const json = (daten, status = 200) => new Response(JSON.stringify(daten), { status, headers: HEADERS });
const heute = () => new Date().toISOString().slice(0, 10);

async function sha256(text) {
  const bytes = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)));
  return [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
}

// --- Aufgabenformate. Neue Formate (z. B. Falltext mit Unterfragen) kommen als weitere Nummer dazu; vorhandene
// Aufgaben bleiben unverändert, ältere Apps überspringen unbekannte Nummern.

const text = (wert, max, min = 1) => typeof wert === "string" && wert.trim().length >= min && wert.length <= max;

function format1(a) {
  const felder = ["typ", "frage", "optionen", "richtig", "loesung", "thema", "herkunft"];
  if (Object.keys(a).length !== felder.length || felder.some((f) => !(f in a))) return false;
  if (!text(a.frage, 5000) || !text(a.loesung, 3000) || !text(a.thema, 80, 0)) return false;
  if (!["ki", "eigene"].includes(a.herkunft) || !Array.isArray(a.optionen) || !Array.isArray(a.richtig)) return false;
  if (a.typ === "freitext") return !a.optionen.length && !a.richtig.length;
  if (a.typ !== "einfachwahl" && a.typ !== "mehrfachwahl") return false;
  const n = a.optionen.length;
  return n >= 2 && n <= 10 && a.optionen.every((o) => text(o, 300)) && new Set(a.optionen).size === n
    && a.richtig.length > 0 && new Set(a.richtig).size === a.richtig.length
    && a.richtig.every((i) => Number.isInteger(i) && i >= 0 && i < n)
    && (a.typ !== "einfachwahl" || a.richtig.length === 1);
}
const FORMATE = { 1: format1 };

// Gleiche Frage mit gleichen Optionen ist dieselbe Aufgabe, auch bei anderer Schreibweise oder Reihenfolge.
const glatt = (s) => s.normalize("NFKC").toLowerCase().replace(/\s+/g, " ").trim();
async function kennung(format, a) {
  const optionen = (a.optionen || []).map(glatt).sort();
  return (await sha256(JSON.stringify([format, glatt(a.frage), optionen]))).slice(0, 32);
}

async function lesen(request) {
  if (request.headers.get("content-type") !== "application/json") throw new Fehler(415, "JSON erwartet");
  if (!(Number(request.headers.get("content-length")) <= LIMITS.body)) throw new Fehler(413, "Zu viele Daten auf einmal");
  const roh = await request.text();
  if (roh.length > LIMITS.body) throw new Fehler(413, "Zu viele Daten auf einmal");
  try {
    const daten = JSON.parse(roh);
    if (daten && typeof daten === "object" && !Array.isArray(daten)) return daten;
  } catch { /* unten */ }
  throw new Fehler(400, "Ungültige Anfrage");
}

async function zugang(request, db) {
  const code = (request.headers.get("authorization") || "").replace(/^Bearer /, "");
  const geraet = request.headers.get("x-geraet") || "";
  if (!/^[0-9A-HJKMNP-TV-Z]{12}$/.test(code) || !/^[0-9a-f]{32}$/.test(geraet)) throw new Fehler(401, "Kurscode ungültig");
  const pool = await sha256(code);
  if (!await db.prepare("SELECT 1 FROM pools WHERE id = ?").bind(pool).first()) throw new Fehler(401, "Diesen Kurscode gibt es nicht");
  return { pool, geraet: await sha256(geraet) };
}

async function anlegen(db) {
  const { n } = await db.prepare("SELECT COUNT(*) AS n FROM pools WHERE tag = ?").bind(heute()).first();
  if (n >= LIMITS.poolsProTag) throw new Fehler(429, "Heute lassen sich keine weiteren Pools anlegen");
  const code = [...crypto.getRandomValues(new Uint8Array(12))].map((b) => ALPHABET[b % 32]).join("");
  await db.prepare("INSERT INTO pools (id, tag) VALUES (?, ?)").bind(await sha256(code), heute()).run();
  return json({ code }, 201);
}

async function liste(db, { pool, geraet }, nach) {
  if (nach && !/^[0-9a-f]{32}$/.test(nach)) throw new Fehler(400, "Ungültige Anfrage");
  const { results } = await db.prepare(
    `SELECT id, format, inhalt, tag, geraet = ? AS eigene FROM aufgaben
     WHERE pool = ? AND id > ? AND meldungen < ?
       AND id NOT IN (SELECT aufgabe FROM meldungen WHERE pool = ? AND geraet = ?)
     ORDER BY id LIMIT ?`,
  ).bind(geraet, pool, nach || "", LIMITS.meldungenBisAus, pool, geraet, LIMITS.seite).all();
  return json({
    aufgaben: results.map((r) => ({ id: r.id, format: r.format, inhalt: JSON.parse(r.inhalt), tag: r.tag, eigene: !!r.eigene })),
    weiter: results.length === LIMITS.seite ? results.at(-1).id : null,
  });
}

async function beitragen(db, { pool, geraet }, daten) {
  const liste = daten.aufgaben;
  if (!Array.isArray(liste) || !liste.length || liste.length > LIMITS.proSendung) throw new Fehler(400, "Ungültige Anfrage");
  const zeilen = [];
  for (const eintrag of liste) {
    const { format, inhalt } = eintrag || {};
    if (!Object.hasOwn(FORMATE, format) || !inhalt || typeof inhalt !== "object" || !FORMATE[format](inhalt)) {
      throw new Fehler(400, "Eine Aufgabe hat ein ungültiges Format");
    }
    zeilen.push([await kennung(format, inhalt), format, JSON.stringify(inhalt)]);
  }
  const { alle, neu } = await db.prepare("SELECT COUNT(*) AS alle, COALESCE(SUM(tag = ?), 0) AS neu FROM aufgaben WHERE pool = ?")
    .bind(heute(), pool).first();
  if (alle + zeilen.length > LIMITS.proPool) throw new Fehler(409, "Dieser Pool ist voll");
  if (neu + zeilen.length > LIMITS.proTag) throw new Fehler(429, "Für heute ist die Höchstzahl neuer Aufgaben erreicht");
  const ergebnis = await db.batch(zeilen.map(([id, format, inhalt]) => db.prepare(
    "INSERT OR IGNORE INTO aufgaben (pool, id, geraet, tag, format, inhalt) VALUES (?, ?, ?, ?, ?, ?)",
  ).bind(pool, id, geraet, heute(), format, inhalt)));
  const angelegt = ergebnis.reduce((n, r) => n + (r.meta.changes ? 1 : 0), 0);
  return json({ neu: angelegt, doppelt: zeilen.length - angelegt });
}

async function entfernen(db, { pool, geraet }, id) {
  const { meta } = await db.prepare("DELETE FROM aufgaben WHERE pool = ? AND id = ? AND geraet = ?").bind(pool, id, geraet).run();
  if (!meta.changes) throw new Fehler(404, "Nur eigene Aufgaben lassen sich entfernen");
  await db.prepare("DELETE FROM meldungen WHERE pool = ? AND aufgabe = ?").bind(pool, id).run();
  return json({ ok: true });
}

async function melden(db, { pool, geraet }, id, daten) {
  if (!["falsch", "original", "unpassend"].includes(daten.grund)) throw new Fehler(400, "Ungültige Anfrage");
  if (!await db.prepare("SELECT 1 FROM aufgaben WHERE pool = ? AND id = ?").bind(pool, id).first()) {
    throw new Fehler(404, "Diese Aufgabe gibt es nicht mehr");
  }
  await db.batch([
    db.prepare("INSERT OR IGNORE INTO meldungen (pool, aufgabe, geraet, grund) VALUES (?, ?, ?, ?)").bind(pool, id, geraet, daten.grund),
    db.prepare(`UPDATE aufgaben SET meldungen = (SELECT COUNT(*) FROM meldungen WHERE pool = ?1 AND aufgabe = ?2)
                WHERE pool = ?1 AND id = ?2`).bind(pool, id),
  ]);
  return json({ ok: true });
}

export default {
  async fetch(request, env) {
    try {
      const url = new URL(request.url);
      // Nur die App spricht mit dem Dienst, nie eine Webseite.
      if (request.headers.has("origin")) throw new Fehler(403, "Nicht erlaubt");
      const weg = `${request.method} ${url.pathname}`;
      if (weg === "POST /v1/pools") return await anlegen(env.DB);
      const treffer = url.pathname.match(/^\/v1\/aufgaben(?:\/([0-9a-f]{32})(\/meldung)?)?$/);
      if (!treffer) throw new Fehler(404, "Nicht gefunden");
      const wer = await zugang(request, env.DB);
      const [, id, meldung] = treffer;
      if (!id && request.method === "GET") return await liste(env.DB, wer, url.searchParams.get("nach"));
      if (!id && request.method === "POST") return await beitragen(env.DB, wer, await lesen(request));
      if (id && !meldung && request.method === "DELETE") return await entfernen(env.DB, wer, id);
      if (id && meldung && request.method === "POST") return await melden(env.DB, wer, id, await lesen(request));
      throw new Fehler(405, "Nicht erlaubt");
    } catch (fehler) {
      if (fehler instanceof Fehler) return json({ fehler: fehler.message }, fehler.status);
      return json({ fehler: "Der Aufgabenpool antwortet gerade nicht" }, 503);
    }
  },
};
