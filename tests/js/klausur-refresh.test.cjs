const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const code = fs.readFileSync("ui/studyhub/features/probeklausur.js", "utf8");

test("Externer Import aktualisiert nur die sichtbare, ruhende Übersicht", async () => {
  const events = {}, timer = {};
  const view = { dataset: { klausurVorlage: "Test" }, open: false };
  let reads = 0, renders = 0, title = "", pending;
  const target = { addEventListener(name, fn) { events[name] = fn; } };
  const document = { ...target, querySelector: () => view };
  const app = vm.runInNewContext(code + "\nPROBEKLAUSUR", {
    document, window: target, setTimeout: fn => fn(), performance, esc: String,
    aktuelleRoute: () => ({ tab: "probeklausur", modul: "test" }),
    MODUL_DETAILS: { test: { kurs: "Test" } },
    neuZeichnen() { renders++; },
    setInterval(fn, ms) { timer[ms] = fn; },
    async api() {
      reads++;
      await pending;
      return { versuch: null, vorlage: {}, kacheln: [],
        altklausuren: title ? [{ titel: title, aufgaben: 2, belegt: 2 }] : [] };
    },
  });
  const render = () => app.zeichnen(null, { kurs: "Test" });
  render();
  await new Promise(setImmediate);
  title = "Testjahr";
  await events.focus();
  assert.match(render(), /Testjahr/);
  await timer[30000]();
  assert.equal(renders, 2);
  view.open = true;
  await events.focus();
  view.open = false;
  document.hidden = true;
  await timer[30000]();
  assert.equal(reads, 3);
  document.hidden = false;
  title = "Weiterer Import";
  pending = Promise.resolve().then(() => { view.open = true; });
  await events.focus();
  assert.doesNotMatch(render(), /Weiterer Import/);
  view.open = false;
  await events.hashchange();
  assert.match(render(), /Weiterer Import/);
});
