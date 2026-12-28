const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const code = fs.readFileSync("ui/studyhub/js/updates.js", "utf8");

async function card(answer) {
  const app = vm.runInNewContext(code + "\nUPDATES", {
    document: { addEventListener() {}, querySelectorAll: () => [] },
    setInterval() {}, LIVE: { aktiv: true, sync: {} },
    esc: (s) => String(s ?? ""), api: async () => ({ enabled: true, connected: true, message: "", notice: "", ...answer }),
  });
  app.start();
  await new Promise(setImmediate);
  return { home: app.view(), settings: app.view(true) };
}

test("Ohne Update keine Karte auf der Startseite und kein Installationsknopf", async () => {
  const { home, settings } = await card({ update: null, message: "StudyHub ist aktuell." });
  assert.equal(home, "");
  assert.match(settings, /StudyHub ist aktuell/);
  assert.doesNotMatch(settings, /ist verfügbar|data-upgrade="install"/);
});

test("Mit Update stehen Version, Neuerung und Knopf auf der Karte", async () => {
  const { home } = await card({ update: { build: "a", version: "1.2.19", news: "Neues" } });
  assert.match(home, /StudyHub 1\.2\.19 ist verfügbar/);
  assert.match(home, /Neues/);
  assert.match(home, /data-upgrade="install"/);
});

test("Ein zurückgenommenes Update wird auf der Startseite gemeldet", async () => {
  const { home } = await card({ update: null, notice: "Das Update ist fehlgeschlagen." });
  assert.match(home, /fehlgeschlagen/);
  assert.match(home, /Schließen/);
});
