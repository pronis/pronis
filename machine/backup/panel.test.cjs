const assert = require("node:assert/strict");
const view = JSON.parse(require("node:fs").readFileSync(0));
class Element {
  constructor(tag) { this.tag = tag; this.children = []; this.textContent = ""; this.dataset = {}; }
  append(...items) { this.children.push(...items); }
  replaceChildren(...items) { this.children = items; }
  setAttribute() {}
  all() { return [this, ...this.children.flatMap(n => typeof n === "string" ? [] : n.all())]; }
}
const root = new Element("div");
global.document = {getElementById: () => root, createElement: tag => new Element(tag), addEventListener() {}};
const sent = [];
let receive;
global.window = {pronisSeam: {socket: {
  on(name, fn) { assert.equal(name, "backup.read"); receive = fn; },
  onOpen(fn) { fn(); }, send(msg) { sent.push(msg); return true; },
}}};
const click = text => root.all().find(n => n.tag === "button" && n.textContent === text).onclick();
const visible = text => root.all().some(n => n.textContent.toString().includes(text));
require("./panel.js");
assert.equal(sent.at(-1).action, "summary");
// Closed: how far along it is and what to do next, before anything private is asked for.
receive({summary: true, needsReview: true, stage: "not planned", next: "Add"});
assert(visible("Nothing is backed up yet") && visible("USB disk") && visible("twice in that time") && visible("never deleted") && visible("No rush") && visible("Open privately"));
receive({summary: true, needsReview: false, stage: "operational", next: "Keep testing", automatic: true, checked: 260, lastAutomatic: 250,
  plan: {sets: 3, gib: 40, copies: 1, everyHours: 12}});
assert(visible("3 sets") && visible("Up to 40 GiB") && visible("81 GiB free") && !visible("No rush") && visible("About every 12 hours, while"));
assert(visible("Backups are running") && visible("Last automatic backup") && !visible("USB disk"));
receive({summary: true, needsReview: false, stage: "busy", next: "Wait"});
assert(visible("is running") && visible("Wait"));
receive({summary: true, needsReview: true});  // a gateway not restarted yet sends no stage
assert(visible("needs your review"));
click("Open privately");
assert.equal(sent.at(-1).type, "backup.request");
receive(view);
click("Access");
assert(!visible("multisig"));
assert(!visible("quorum"));
click("Review plan");
assert.equal(sent.at(-1).action, "status");
click("Press again · Review plan");
assert.deepEqual(sent.at(-1).answers, view.answers);
assert.equal(sent.at(-1).revision, view.revision);
receive(view);
click("Risks");
assert(!visible("quorum"));
click("Hide");
receive(view);
assert(!visible("multisig") && !visible("quorum"));


click("Open privately");
receive({schema: view.schema, revision: "", plan: {}, hints: [], choices: {}, proof: {}, alerts: ["not-proven"]});
click("Access");
click("Review plan");
click("Press again · Review plan");
assert(visible("Device 1") && visible("Choose"));
assert.equal(sent.at(-1).action, "status");


click("Hide");
click("Open privately");
receive({...view, proof: {captured: 250, checked: 260, full: 100, verified: [], sets: {1: 2}},
  secondary: {captured: 100, checked: 105, full: 105, restored: true, sets: {1: 1}},
  hints: [{source: "storage", kind: "scratch", free: 12}]});
assert(visible("metadata only") && visible("Second copy") && visible("due"));
assert(!visible("2 files restored"));
assert(!visible("Clues"));
click("Access");
assert(!visible("wallet") && visible("unchanged"));
click("Risks");
assert(!visible("€"));
click("Runbook");
assert(visible("setup") && visible("kit"));


click("Hide");
click("Open privately");
const check = {...view, goals: {primaryHours: 24, offsiteHours: 2160},
  proof: {captured: 250, checked: 260, full: 100, verified: [], sets: {1: 2}},
  secondary: {captured: 100, checked: 105, full: 105, restored: true, sets: {1: 1},
              exports: {2: 20}, ageHours: 35, due: 777777}};
receive(check);
assert(visible("35 h old") && visible(new Date(777777000).toLocaleString()));
assert(visible("24 h") && visible("2160 h") && visible("oldest export"));
click("Storage");
assert(visible("Offsite loss window"));
const horizon = root.all().find(n => n.tag === "input" && Number(n.max) === 8760);
horizon.value = "2160";
horizon.oninput();
click("Access");
click("Review plan");
click("Press again · Review plan");
assert.equal(sent.at(-1).answers.offsiteHours, 2160);
click("Hide");
click("Open privately");
receive({...check, secondary: {...check.secondary, clockInvalid: true, ageHours: null, due: null}});
assert(visible("Check clock") && !visible("null h old"));


click("Hide");
click("Open privately");
receive({...view, lifecycle: {stage: "awaiting activation", armed: true, installed: true, timer: "inactive",
  next: "Review the timer", lastAutomatic: null, fresh: true}, scheduled: true});
assert(visible("awaiting activation") && visible("Review the timer"));
assert(visible("installed") && visible("inactive") && visible("No automatic backup recorded"));
assert(visible("Pause automation"));


click("Hide");
click("Open privately");
const one = {...view, approved: false, choices: {}, plan: {...view.plan, copies: 1, required: [1]}};
receive(one);
click("Risks");
assert(visible("1 copy") && !visible("1 copies"));
assert(visible("1 automatic data set.") && !visible("1 automatic data sets"));
for (const name of ["Lost device", "Site loss", "Accidental deletion", "Ransomware", "Account access", "If you cannot act"]) assert(visible(name));
assert(visible("No independent offsite copy") && visible("Next decision"));
const decisions = root.all().filter(n => n.tag === "select");
assert.equal(decisions.length, Object.keys(one.plan.risks).length);
assert(decisions.every(item => !item.value));
decisions[0].value = "defer";
decisions[0].oninput();
assert(visible("1 deferred"));
click("Save decisions");
click("Press again · Save decisions");
assert(visible("Choose accept or defer") && sent.at(-1).action === "status");
for (const item of decisions.slice(1)) { item.value = "accept"; item.oninput(); }
click("Save decisions");
click("Press again · Save decisions");
assert.equal(sent.at(-1).action, "decide");
assert.equal(Object.values(sent.at(-1).choices).filter(v => v === "defer").length, 1);


click("Hide");
click("Open privately");
receive(view);
click("Open local setup");
assert.equal(sent.at(-1).action, "launch");
assert.deepEqual(Object.keys(sent.at(-1)).sort(), ["action", "revision", "type"]);
receive({launch: "Look for Recovery setup"});
assert(visible("Look for Recovery setup"));
click("Runbook");
assert(visible("Open local setup"));
click("Hide");
click("Open privately");
receive(one);
assert(!visible("Open local setup"));


click("Hide");
click("Open privately");
receive({...check, coverage: {2: {snapshot: "a".repeat(64), missing: true, restored: true, effective: 100, due: 200}},
  secondary: {...check.secondary, missing: ["2"], coverage: {2: {snapshot: "b".repeat(64), effective: 100, restored: false}}},
  alerts: ["partial", "second-partial", "automation-interrupted"]});
assert(visible("Set 2 · missing from second") && visible("bbbbbbbbbbbb · metadata only"));
assert(visible("Set 2 · missing") && visible("aaaaaaaa") && visible("reconnect"));
assert(visible("Pause automation") && visible("restart"));
