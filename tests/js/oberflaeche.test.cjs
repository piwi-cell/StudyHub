// Neuzeichnen ohne Verlust (js/eingaben.js) und Anzeige des letzten Abgleichs (js/live.js)
const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const code = name => fs.readFileSync("ui/studyhub/js/" + name + ".js", "utf8");

// Kleinstes Feld bzw. Dokument, wie eingaben.js es benutzt
const feld = (name, defaultValue, value = defaultValue) => ({
  tagName: "INPUT", id: "", name, value, defaultValue, dataset: {}, form: null,
  closest: () => null, matches: () => false, getAttribute: () => null,
});
const seite = felder => ({ querySelectorAll: s => (s.startsWith("input") ? felder() : []), contains: () => false });

function eingaben() {
  const ctx = { document: { addEventListener() {}, activeElement: null } };
  return vm.runInNewContext(code("eingaben") + "\nEINGABEN", ctx);
}

test("Getipptes überlebt das Neuzeichnen, ein neuer Wert der App gewinnt", () => {
  let felder = [feld("ordner", "/alt", "/getippt"), feld("kurs", "", "halb"), feld("wunsch", "")];
  const zurueck = eingaben().sichern(seite(() => felder));
  felder = [feld("ordner", "/alt"), feld("kurs", "Vorschlag"), feld("wunsch", "")];
  zurueck();
  assert.deepEqual(felder.map(f => f.value), ["/getippt", "Vorschlag", ""]);
});

test("Gleich benannte Felder werden nicht vertauscht", () => {
  let felder = [feld("x", "", "eins"), feld("x", "", "")];
  const zurueck = eingaben().sichern(seite(() => felder));
  felder = [feld("x", ""), feld("x", "")];
  zurueck();
  assert.deepEqual(felder.map(f => f.value), ["", ""]);
});

test("Letzter Abgleich mit „heute“ und „gestern“ statt ISO-Datum", () => {
  const src = code("live");
  const start = src.indexOf("function abgleichText");
  const ende = src.indexOf("\n}\n", start) + 3;
  const text = vm.runInNewContext(src.slice(start, ende) + "\nabgleichText", { Date });
  const jetzt = new Date(2026, 11, 28, 9, 0);
  assert.equal(text("2026-12-28 01:00 · abgeglichen, 2 neu", jetzt), "heute 01:00 · abgeglichen, 2 neu");
  assert.equal(text("2026-12-27 23:30 · Anmeldung abgelehnt", jetzt), "gestern 23:30 · Anmeldung abgelehnt");
  assert.equal(text("noch keiner", jetzt), "noch keiner");
});

test("Dateidatum nennt das Jahr erst, wenn es sonst mehrdeutig wäre", () => {
  const src = code("app");
  const start = src.indexOf("function datumKurz");
  const kurz = vm.runInNewContext(src.slice(start, src.indexOf("\n}\n", start) + 3) + "\ndatumKurz", { Date });
  const jetzt = new Date("2027-01-01T12:00:00");
  assert.equal(kurz("2026-12-29", jetzt), "29. Dez.");
  assert.equal(kurz("2025-12-29", jetzt), "29. Dez. 2025");
});

test("Formeln bekommen Hoch- und Tiefstellung, Dateinamen und Code bleiben", () => {
  const f = vm.runInNewContext(code("formeltext") + "\nformelText", {});
  assert.equal(f("e^{x·ln a}"), "e<sup>x·ln a</sup>");
  assert.equal(f("lim_{x→x₀} (2x − 5)^4"), "lim<sub>x→x₀</sub> (2x − 5)<sup>4</sup>");
  assert.equal(f("K_n = K_0 · q^n"), "K<sub>n</sub> = K<sub>0</sub> · q<sup>n</sup>");
  assert.equal(f("x_1^2"), "x<sub>1</sub><sup>2</sup>");
  assert.equal(f("Klausur_GVWL_2019_T2.pdf a_teil <code>x^2</code>"), "Klausur_GVWL_2019_T2.pdf a_teil <code>x^2</code>");
});
