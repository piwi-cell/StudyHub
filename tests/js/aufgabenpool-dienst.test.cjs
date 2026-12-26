// Pool-Dienst gegen eine SQLite-Datenbank im Speicher (D1 ist SQLite). Aufruf: node --test tests/js/*.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { DatabaseSync } = require("node:sqlite");

function d1() {
  const db = new DatabaseSync(":memory:");
  db.exec(fs.readFileSync("tools/pool/schema.sql", "utf8"));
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
  return { prepare, batch: (befehle) => Promise.all(befehle.map((b) => b.run())), roh: db };
}

async function dienst() {
  const { default: worker, LIMITS } = await import("../../tools/pool/worker.mjs");
  const DB = d1();
  const ruf = async (method, weg, { code, geraet = "a".repeat(32), body, kopf = {} } = {}) => {
    const text = body === undefined ? undefined : JSON.stringify(body);
    const headers = { "content-type": "application/json", "x-geraet": geraet, ...kopf };
    if (code) headers.authorization = `Bearer ${code}`;
    if (text) headers["content-length"] = String(Buffer.byteLength(text));
    const antwort = await worker.fetch(new Request(`https://pool.test${weg}`, { method, headers, body: text }), { DB });
    return { status: antwort.status, ...(await antwort.json()) };
  };
  return { ruf, DB, LIMITS };
}
const aufgabe = (frage, mehr = {}) => ({ format: 1, inhalt: { typ: "einfachwahl", frage, optionen: ["1", "2"], richtig: [1],
  loesung: "Zwei.", thema: "Summe", herkunft: "ki", ...mehr } });

test("Teilen, laden, doppelte Aufgaben, eigene entfernen", async () => {
  const { ruf, DB } = await dienst();
  const { code, status } = await ruf("POST", "/v1/pools", { body: {} });
  assert.equal(status, 201);
  assert.match(code, /^[0-9A-HJKMNP-TV-Z]{12}$/);
  assert.ok(!JSON.stringify(DB.roh.prepare("SELECT * FROM pools").all()).includes(code));
  assert.deepEqual(await ruf("POST", "/v1/aufgaben", { code, body: { aufgaben: [aufgabe("1 + 1?")] } }), { status: 200, neu: 1, doppelt: 0 });
  const b = "b".repeat(32);
  const gleich = aufgabe(" 1  + 1? ", { optionen: ["2", "1"], richtig: [0] });
  assert.equal((await ruf("POST", "/v1/aufgaben", { code, geraet: b, body: { aufgaben: [gleich] } })).doppelt, 1);
  const { aufgaben } = await ruf("GET", "/v1/aufgaben", { code, geraet: b });
  assert.equal(aufgaben.length, 1);
  assert.equal(aufgaben[0].eigene, false);
  assert.equal((await ruf("DELETE", `/v1/aufgaben/${aufgaben[0].id}`, { code, geraet: b })).status, 404);
  assert.equal((await ruf("DELETE", `/v1/aufgaben/${aufgaben[0].id}`, { code })).status, 200);
  assert.equal((await ruf("GET", "/v1/aufgaben", { code })).aufgaben.length, 0);
});

test("Kurscodes trennen Pools, fremde Zugriffe werden abgewiesen", async () => {
  const { ruf } = await dienst();
  const eins = (await ruf("POST", "/v1/pools", { body: {} })).code;
  const zwei = (await ruf("POST", "/v1/pools", { body: {} })).code;
  await ruf("POST", "/v1/aufgaben", { code: eins, body: { aufgaben: [aufgabe("Nur eins")] } });
  assert.equal((await ruf("GET", "/v1/aufgaben", { code: zwei })).aufgaben.length, 0);
  assert.equal((await ruf("GET", "/v1/aufgaben", {})).status, 401);
  assert.equal((await ruf("GET", "/v1/aufgaben", { code: "AAAAAAAAAAAA" })).status, 401);
  assert.equal((await ruf("GET", "/v1/aufgaben", { code: eins, kopf: { origin: "https://fremd.test" } })).status, 403);
});

test("Ausgeblendet für die meldende Person, nach der zweiten Meldung für alle", async () => {
  const { ruf } = await dienst();
  const { code } = await ruf("POST", "/v1/pools", { body: {} });
  await ruf("POST", "/v1/aufgaben", { code, body: { aufgaben: [aufgabe("Falsch?")] } });
  const { id } = (await ruf("GET", "/v1/aufgaben", { code })).aufgaben[0];
  const melden = (geraet) => ruf("POST", `/v1/aufgaben/${id}/meldung`, { code, geraet, body: { grund: "falsch" } });
  const zahl = async (geraet) => (await ruf("GET", "/v1/aufgaben", { code, geraet })).aufgaben.length;
  await melden("b".repeat(32));
  await melden("b".repeat(32));
  assert.deepEqual([await zahl("b".repeat(32)), await zahl("a".repeat(32))], [0, 1]);
  await melden("c".repeat(32));
  assert.equal(await zahl("a".repeat(32)), 0);
});

test("Ungültige Inhalte und zu große Mengen", async () => {
  const { ruf, LIMITS } = await dienst();
  const { code } = await ruf("POST", "/v1/pools", { body: {} });
  for (const falsch of [aufgabe("x", { richtig: [2] }), aufgabe("x", { pfad: "Kurs/Datei.pdf" }), aufgabe("x", { typ: "freitext" }),
    aufgabe("x".repeat(5001)), { format: 99, inhalt: {} }, { format: "constructor", inhalt: {} }, null]) {
    assert.equal((await ruf("POST", "/v1/aufgaben", { code, body: { aufgaben: [falsch] } })).status, 400);
  }
  const viele = (von, n) => Array.from({ length: n }, (_, i) => aufgabe(`Frage ${von + i}`));
  assert.equal((await ruf("POST", "/v1/aufgaben", { code, body: { aufgaben: viele(0, 41) } })).status, 400);
  for (let i = 0; i < LIMITS.proTag / 40; i++) await ruf("POST", "/v1/aufgaben", { code, body: { aufgaben: viele(i * 40, 40) } });
  assert.equal((await ruf("POST", "/v1/aufgaben", { code, body: { aufgaben: [aufgabe("Eine zu viel")] } })).status, 429);
  const erste = await ruf("GET", "/v1/aufgaben", { code });
  const zweite = await ruf("GET", `/v1/aufgaben?nach=${erste.weiter}`, { code });
  assert.equal(new Set([...erste.aufgaben, ...zweite.aufgaben].map((a) => a.id)).size, 400);
});
