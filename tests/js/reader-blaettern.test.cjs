// Blättern im Reader: gehaltene Pfeiltaste darf nicht je Seite einen eigenen PDF-Rahmen laden (H85, Folien wurden weiß)
const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");

const code = fs.readFileSync("ui/studyhub/features/reader.js", "utf8");

function reader() {
  const warten = [];
  const rahmen = [];
  const platz = {
    dataset: {}, children: [], isConnected: true,
    append(r) { this.children.push(r); }, replaceChildren(...neu) { this.children = neu; },
  };
  const feld = { value: 1 };
  const document = {
    activeElement: null, addEventListener() {}, querySelectorAll: () => [],
    getElementById: (id) => ({ "reader-seite": platz, "reader-seitenfeld": feld })[id] || null,
    createElement: () => {
      const r = { addEventListener(_, f) { this.geladen = f; } };
      rahmen.push(r);
      return r;
    },
  };
  const ctx = {
    document, LIVE: { token: "t" }, FEATURES: { register() {} }, window: { addEventListener() {} },
    setTimeout: (f, ms) => warten.push({ f, ms }), clearTimeout: (id) => { if (id) warten[id - 1].f = () => {}; },
  };
  const READER = vm.runInNewContext(code.slice(0, code.indexOf("FEATURES.register(")) + "\nREADER", ctx);
  let leiste = 0;
  Object.assign(READER, { offen: true, pfad: "Kurs/VL.pdf", seiten: 44, leisteZeichnen() { leiste += 1; } });
  const ablaufen = (ms) => { for (const t of warten) if (t.ms === ms) { const f = t.f; t.f = () => {}; f(); } };
  const taste = (key, repeat) => READER.taste({ key, repeat, target: {}, preventDefault() {} });
  return { READER, platz, rahmen, feld, ablaufen, taste, leiste: () => leiste };
}

test("Gehaltene Pfeiltaste: ein Rahmen lädt, danach nur die zuletzt gewählte Seite", () => {
  const r = reader();
  r.taste("ArrowRight", false);
  for (let i = 0; i < 35; i++) r.taste("ArrowRight", true);
  assert.equal(r.READER.seite, 37);
  assert.equal(r.feld.value, 37);
  assert.equal(r.rahmen.length, 1);
  assert.equal(r.leiste(), 1); // die Leiste zeichnet beim Halten nicht je Seite neu
  r.ablaufen(150);
  assert.equal(r.leiste(), 2);
  r.rahmen[0].geladen();
  r.ablaufen(120);
  assert.equal(r.rahmen.length, 2);
  assert.match(r.rahmen[1].src, /#page=37$/);
  assert.equal(r.platz.children.length, 2); // die alte Folie bleibt stehen, bis die neue da ist
  r.rahmen[1].geladen();
  r.ablaufen(120);
  assert.deepEqual(r.platz.children, [r.rahmen[1]]);
  assert.equal(r.rahmen.length, 2);
});

test("Meldet die PDF-Anzeige das Laden nie, geht es nach der Frist weiter", () => {
  const r = reader();
  r.taste("ArrowRight", false);
  r.taste("ArrowRight", false);
  r.ablaufen(8000);
  assert.match(r.rahmen[1].src, /#page=3$/);
});
