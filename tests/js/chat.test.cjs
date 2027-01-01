// Tab „Fragen“: Umfang, Modell und Notiz in der Anzeige (features/chat.js)
const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");

function chat() {
  const ctx = {
    document: { addEventListener() {} }, FEATURES: { register() {}, eingeschaltet: () => true },
    esc: (s) => String(s ?? "").replace(/</g, "&lt;"), markdown: (s) => s, icon: () => "",
  };
  return vm.runInNewContext(fs.readFileSync("ui/studyhub/features/chat.js", "utf8") + "\nCHAT", ctx);
}
const k = { schluessel: "K/a.pdf", kurs: "K", pfad: "K/a.pdf" };

test("Frage zeigt ihren Umfang, ältere Fragen ohne Umfang nur die Seite", () => {
  const C = chat();
  const frage = (mehr) => C.beitrag({ id: "1", rolle: "nutzer", text: "?", seite: 3, ...mehr }, k);
  assert.match(frage({ umfang: "kurs" }), /Ganzer Kurs/);
  assert.match(frage({ umfang: "dokument" }), /Ganzes Dokument/);
  assert.doesNotMatch(frage({}), /Ganze/);
});

test("Antwort nennt das Modell; „Merken“ verschwindet, sobald die Notiz übernommen ist", () => {
  const C = chat();
  const antwort = { id: "1", rolle: "claude", text: "ja", modell: "Claude Opus 5.5", merken: "Kann <b>" };
  const html = C.beitrag(antwort, k, { text: "?" });
  assert.match(html, /Claude Opus 5\.5/);
  assert.match(html, /data-aktion="chat-merken"/);
  assert.doesNotMatch(html, /Im Lernstand|<b>/);
  assert.doesNotMatch(C.beitrag({ ...antwort, gemerkt: true }, k), /data-aktion="chat-merken"/);
});

test("Wartetext nennt, was Claude gerade liest", () => {
  const C = chat();
  assert.equal(C.liest(k, { seite: 3, umfang: "seite" }), "Seite 3");
  assert.equal(C.liest(k, { seite: 3, umfang: "dokument" }), "das Dokument");
  assert.equal(C.liest(k, { seite: 3, umfang: "kurs" }), "die Kursunterlagen");
  assert.equal(C.liest({ kurs: "K", pfad: null }, {}), "die Kursunterlagen");
});
