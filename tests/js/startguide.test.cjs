const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const code = name => fs.readFileSync("ui/studyhub/js/" + name + ".js", "utf8");

test("Hilfe: Menü, Claude-Aufträge, Rückweg und Schließen", async () => {
  const events = {};
  let dialog, patches = 0;
  const document = {
    addEventListener(name, fn) { events[name] = fn; },
    body: { appendChild(d) { dialog = d; } },
    getElementById(id) { return id === "startguide" ? dialog : null; },
    createElement() { return { setAttribute(){}, addEventListener(){}, showModal(){this.open=true;},
      querySelector: () => ({focus(){}}), close(){}, remove(){dialog=null;} }; }
  };
  const ctx = { document, window:{addEventListener(){}}, location:{hash:"#/"}, LIVE:{aktiv:true},
    FEATURES:{eingeschaltet:() => true}, icon:String,
    api:async(_, options)=>{ if (options?.method === "PATCH") patches++; return {target_dir:"/tmp/Ziel"}; } };
  const tour = vm.runInNewContext(code("tour")+"\nTOUR", ctx);
  const click = guide => events.click({target:{closest:s => s === "[data-guide]" ? {dataset:{guide}} : null}});
  tour.starten();
  assert.match(dialog.innerHTML,/Rundgang[^]*Bausteine[^]*Claude und StudyHub/);
  click("claude");
  await new Promise(resolve => setImmediate(resolve));
  assert.match(dialog.innerHTML,/Unterlagen einsortieren[^]*Lernstand übernehmen/);
  click("menue");
  assert.match(dialog.innerHTML,/So funktioniert StudyHub/);
  assert.equal(patches,0);
  click("ende");
  assert.equal(dialog, null);
  assert.equal(patches,1);
});

test("Claude-Vorlage nutzt die lokalen Pfade und bleibt im Demo-Modus verborgen", () => {
  const src = code("einstellungen");
  const help = vm.runInNewContext(src.slice(src.indexOf("function claudeDesktopHilfe"),src.indexOf('document.addEventListener',src.indexOf("function claudeDesktopHilfe"))) + "\nclaudeDesktopHilfe", {esc:String});
  const code_dir='/Users/Test Name/StudyHub "Test"';
  const config=JSON.parse(help({code_dir}).match(/<textarea[^>]*>([^]*?)<\/textarea>/)[1]);
  assert.equal(config.mcpServers.studyhub.command,code_dir+"/.venv/bin/python");
  assert.deepEqual(config.mcpServers.studyhub.args,[code_dir+"/server/mcp_server.py"]);
  assert.equal(help({demo:true,code_dir}),"");
});
