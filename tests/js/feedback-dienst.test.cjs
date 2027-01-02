// Feedback-Dienst gegen eine SQLite-Datenbank im Speicher (D1 ist SQLite).
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { DatabaseSync } = require("node:sqlite");

function d1() {
  const db = new DatabaseSync(":memory:");
  db.exec(fs.readFileSync("tools/feedback/schema.sql", "utf8"));
  const prepare = (sql) => {
    let werte = [];
    const befehl = {
      bind(...neu) { werte = neu; return befehl; },
      async first() { return db.prepare(sql).get(...werte) ?? null; },
      async all() { return { results: db.prepare(sql).all(...werte) }; },
      async run() { return { meta: { changes: Number(db.prepare(sql).run(...werte).changes) } }; },
    };
    return befehl;
  };
  return { prepare, roh: db };
}

const passwort = "geheim-nur-im-test";
const anmeldung = (p) => ({ authorization: `Basic ${Buffer.from(`ich:${p}`).toString("base64")}` });

async function dienst() {
  const { default: worker, LIMITS } = await import("../../tools/feedback/worker.mjs");
  const env = { DB: d1(), PASSWORT: passwort };
  const ruf = (method, weg, { body, kopf = {} } = {}) => {
    const headers = { ...kopf };
    if (body !== undefined) headers["content-length"] = String(Buffer.byteLength(body));
    return worker.fetch(new Request(`https://feedback.test${weg}`, { method, headers, body }), env);
  };
  const senden = (daten, kopf = {}) => ruf("POST", "/v1/feedback",
    { body: JSON.stringify(daten), kopf: { "content-type": "application/json", ...kopf } });
  const zeilen = () => env.DB.roh.prepare("SELECT * FROM feedback").all();
  return { ruf, senden, zeilen, env, LIMITS };
}

test("Feedback wird ohne Kennung gespeichert, Ungültiges abgewiesen", async () => {
  const { senden, zeilen, LIMITS } = await dienst();
  assert.equal((await senden({ text: " Mir fehlt X ", kontakt: "a@b.de", version: "1.2.90" })).status, 201);
  assert.deepEqual(Object.keys(zeilen()[0]), ["id", "zeit", "text", "kontakt", "version"]);
  assert.equal(zeilen()[0].text, "Mir fehlt X");
  for (const daten of [{}, { text: "  " }, { text: "x".repeat(LIMITS.text + 1) }, { text: "x", kontakt: 5 }]) {
    assert.equal((await senden(daten)).status, 400);
  }
  assert.equal((await senden({ text: "x" }, { origin: "https://fremd.example" })).status, 403);
  assert.equal(zeilen().length, 1);
});

test("Tagesgrenze gegen Spam", async () => {
  const { senden, LIMITS } = await dienst();
  for (let i = 0; i < LIMITS.proTag; i++) await senden({ text: `n${i}` });
  assert.equal((await senden({ text: "eins zu viel" })).status, 429);
});

test("Lesen und Löschen nur mit Passwort, Text bleibt Text", async () => {
  const { ruf, senden, zeilen, env } = await dienst();
  await senden({ text: "<script>alert(1)</script>" });
  assert.equal((await ruf("GET", "/")).status, 401);
  assert.equal((await ruf("GET", "/", { kopf: anmeldung("falsch") })).status, 401);
  const seite = await (await ruf("GET", "/", { kopf: anmeldung(passwort) })).text();
  assert.match(seite, /&lt;script&gt;/);
  assert.doesNotMatch(seite, /<script/);
  const body = `id=${zeilen()[0].id}`;
  const fremd = { ...anmeldung(passwort), origin: "https://fremd.example" };
  assert.equal((await ruf("POST", "/loeschen", { body, kopf: fremd })).status, 403);
  const eigen = { ...anmeldung(passwort), origin: "https://feedback.test" };
  assert.equal((await ruf("POST", "/loeschen", { body, kopf: eigen })).status, 303);
  assert.equal(zeilen().length, 0);
  env.PASSWORT = "";
  assert.equal((await ruf("GET", "/", { kopf: anmeldung("") })).status, 401);
});
