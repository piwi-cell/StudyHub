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
    document, window: target, setTimeout: fn => fn(), performance, esc: String, formelText: String,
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

test("Heute lernen zeigt gespeicherte Pläne und übergibt die gewählte Einheit erst auf Klick", async () => {
  const handlers = [], posts = [];
  const target = { addEventListener(name, fn) { if (name === "submit") handlers.push(fn); } };
  const app = vm.runInNewContext(code + "\nPROBEKLAUSUR", {
    document: target, window: { ...target, scrollTo() {} }, performance, esc: String, formelText: String,
    aktuelleRoute: () => ({ tab: "probeklausur", modul: "test" }),
    MODUL_DETAILS: { test: { kurs: "Test" } }, neuZeichnen() {}, setInterval() {},
    async api(path, args) {
      if (args) posts.push([path, args.body]);
      return { versuch: null, vorlage: {}, training: { neu: 20, faellig: 2,
        plaene: [{ id: "p", titel: "Diagnose", anzahl: 3, aktuell: true }] },
        radar: { erfasst: 1, gesamt: 1, themen: [{ id: "t", name: "Test", quellen: ["Quelle"],
          anzahl: 1, training: { faellig: 1 } }] } };
    },
  });
  const render = () => app.zeichnen(null, { kurs: "Test" });
  render();
  await new Promise(setImmediate);
  assert.match(render(), /Diagnose/);
  assert.match(render(), /60 Min. · 20 Aufg./);
  assert.match(render(), /Test · 1 fällig/);
  assert.equal(posts.length, 0);
  for (const [data, value] of [[{plan:"p"}, ""], [{thema:"t"}, ""], [{}, "faellig"], [{}, "60"]]) {
    const form = { dataset: { klausurSonder: "lernen", ...data }, closest: () => ({ dataset: { klausurKurs: "Test" } }) };
    const event = { preventDefault() {}, submitter: { value },
      target: { closest: s => s === "[data-klausur-sonder]" ? form : null } };
    for (const handler of handlers) await handler(event);
  }
  assert.equal(posts[0][0], "/api/reader/probeklausur/lernen?kurs=Test");
  assert.equal(posts[0][1].plan, "p");
  assert.equal(posts[1][1].thema, "t");
  assert.equal(posts[2][1].faellig, true);
  assert.equal(posts[3][1].minuten, 60);
});

test("Startseite bietet nur Kurse mit geeigneten Aufgaben an", () => {
  const src = fs.readFileSync("ui/studyhub/js/app.js", "utf8");
  const section = src.slice(src.indexOf("function seiteStart()"), src.indexOf("function modulKachel("));
  const moduleList = [{id:"a", name:"A"}, {id:"b", name:"B"}];
  const render = vm.runInNewContext(section + "\nseiteStart", {
    DATEN: {semester:[{module:moduleList}], nutzer:{}, heuteDran:[]},
    MODUL_DETAILS: {a:{live:true,features:{reader:{training:true}}}, b:{live:true}},
    FEATURES: {kursTab: () => true}, LIVE:{aktiv:false}, icon:String, heuteLang:String,
    findeModul:()=>null, modulKachel:()=>"", begruessung:String, anzahl:(n, eins, mehr) => `${n} ${n === 1 ? eins : mehr}`,
  });
  assert.match(render(), /#\/modul\/a\/probeklausur/);
  assert.doesNotMatch(render(), /#\/modul\/b\/probeklausur/);
});

test("Falltext steht einmal über seinen Unterfragen, Prüfstand und Punkte je Schritt sind sichtbar", async () => {
  const target = { addEventListener() {} };
  const gruppe = { id: "g", titel: "Nova", kontext: "Falltext", tabellen: [{ spalten: ["A"], zeilen: [["7"]] }] };
  const aufgabe = (nummer) => ({ nummer, frage: "Frage " + nummer, gruppe, optionen: [], punkte: 2.5 });
  const note = { urteil: "teilweise", punkte: 1.5, max_punkte: 2.5, fehlerart: "Format", fehlerart_von: "ki",
    schritte: [{ schritt: "Ansatz", punkte: 1.5, max_punkte: 2.5, folgefehler: true, grund: "" }] };
  const app = vm.runInNewContext(code + "\nPROBEKLAUSUR", {
    document: target, window: target, performance, esc: String, formelText: String, icon: () => "",
    aktuelleRoute: () => ({ tab: "probeklausur", modul: "test" }),
    MODUL_DETAILS: { test: { kurs: "Test" } }, neuZeichnen() {}, setInterval() {},
    async api() {
      return { versuch: { modus: "sofort", titel: "T", aufgaben: [aufgabe("1a"), aufgabe("1b")], antworten: ["x", ""],
        abgegeben: false, bewertung: null, sofortfeedback: { 0: note } }, vorlage: {}, kacheln: [] };
    },
  });
  app.zeichnen(null, { kurs: "Test" });
  await new Promise(setImmediate);
  const html = app.zeichnen(null, { kurs: "Test" });
  assert.equal(html.split('klausur-fall"').length - 1, 1);
  assert.match(html, /<td>7<\/td>/);
  assert.match(html, /1,5\/2,5/);
  assert.match(html, /Folgefehler, Punkte zählen/);
  assert.match(html, /Vorschlag der KI/);
});

test("Ohne Entwurf nennt die Seite eine Bitte zum Kopieren statt Fachbegriffe", async () => {
  const target = { addEventListener() {} };
  const app = vm.runInNewContext(code + "\nPROBEKLAUSUR", {
    document: target, window: target, performance, esc: String, formelText: String, icon: () => "", LIVE: { sync: { demo: false } },
    aktuelleRoute: () => ({ tab: "probeklausur", modul: "test" }),
    MODUL_DETAILS: { test: { kurs: "Test" } }, neuZeichnen() {}, setInterval() {},
    async api() { return { versuch: null, vorlage: {}, kacheln: [] }; },
  });
  app.zeichnen(null, { kurs: "Test" });
  await new Promise(setImmediate);
  const html = app.zeichnen(null, { kurs: "Test" });
  assert.match(html, /data-klausur-bitte="Lege in StudyHub für den Kurs „Test“/);
  assert.match(html, /data-claude-verbinden/);
  assert.doesNotMatch(html, /MCP/);
});
