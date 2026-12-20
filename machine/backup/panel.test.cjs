const assert = require("node:assert/strict");
const fs = require("node:fs");
const [scenario, conflict] = process.argv.slice(2);
const compatibility = scenario?.startsWith("--");
const view = scenario && !compatibility ? null : JSON.parse(fs.readFileSync(0));
class Element {
  constructor(tag) { this.tag = tag; this.children = []; this.textContent = ""; this.dataset = {}; }
  append(...items) { this.children.push(...items); }
  replaceChildren(...items) { this.children = items; }
  setAttribute() {}
  all() { return [this, ...this.children.flatMap(n => typeof n === "string" ? [] : n.all())]; }
}
const root = new Element("div");
const panel = new Element("section");
panel.hidden = false;
root.closest = selector => selector === "section[data-surface]" ? panel : null;
const listeners = {};
global.document = {hidden: false, getElementById: () => root, createElement: tag => new Element(tag), addEventListener(name, fn) { listeners[name] = fn; }};
function layout(id, hidden) {
  panel.hidden = hidden;
  listeners["pronis:layout"]?.({detail: {current: id === null ? null : {id}}});
}
const sent = [];
let receiveFrame;
global.window = {pronisSeam: {socket: {
  on(name, fn) { assert.equal(name, "backup.read"); receiveFrame = fn; },
  onOpen(fn) { fn(); }, send(msg) { sent.push(msg); return true; },
}}};
function receive(data, request = sent.at(-1)) {
  receiveFrame(!data.summary && request?.requestId != null ? {...data, requestId: request.requestId} : data);
}
const control = text => root.all().find(n => n.tag === "button" && n.textContent === text);
const click = text => { assert(control(text), `Missing button: ${text}`); control(text).onclick(); };
const visible = text => root.all().some(n => n.textContent.toString().includes(text));
require("./panel.js");
if (compatibility) {
  compatibilityJourney();
  return;
}
if (scenario) {
  interviewJourney();
  return;
}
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
assert.deepEqual(Object.keys(sent.at(-1)).filter(key => key !== "requestId").sort(), ["action", "revision", "type"]);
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

click("Storage");
const rpo = root.all().find(n => n.tag === "label" && n.children[0].textContent.startsWith("Hours of work")).children[1];
rpo.value = "401";
rpo.oninput();
layout("trust", false);  // Same page, already placed again.
assert.equal(rpo.value, "401");
assert(root.all().includes(rpo));
layout(null, true);  // Layout document announced before any page is placed.
assert(root.all().includes(rpo));
layout("home", true);
assert(!root.all().includes(rpo) && control("Open privately"), "Layout departure did not clear the private draft");
layout("trust", false);
assert(control("Open privately") && !control("Storage"));
click("Open privately");
receive(view);
click("Storage");
const reopenedRpo = root.all().find(n => n.tag === "label" && n.children[0].textContent.startsWith("Hours of work")).children[1];
assert.equal(reopenedRpo.value, view.answers.rpo);
click("Refresh");
const staleStatus = sent.at(-1);
layout("home", true);
layout("trust", false);
click("Open privately");
receive(view, staleStatus);
assert(!control("Storage"), "An old private reply was accepted after reopening");
receive(view);
assert(control("Storage"));

function compatibilityJourney() {
  const operational = {summary: true, stage: "operational", automatic: true, checked: 260, lastAutomatic: 250};
  const paused = {...view, scheduled: false};
  const marker = "unmatched payload must stay private";
  if (scenario === "--legacy") {
    receiveFrame({error: marker});
    assert(!visible(marker) && !visible("Reconnect"));
    click("Open privately");
    const statusRequest = sent.at(-1), before = sent.length;
    receiveFrame(operational);
    assert(visible("Checking…"));
    receiveFrame({...view, alerts: [marker]}); // Main's legacy status response has no requestId.
    assert(visible("Reconnect") && visible("update"), "An unnumbered status reply left the desk stuck at Checking");
    assert(!visible(marker) && !control("Storage") && sent.length === before);
    receive({...view, scheduled: true}, statusRequest);
    assert(control("Storage") && !visible("Reconnect"));
    receiveFrame({error: marker});
    assert(!visible(marker) && !visible("Reconnect"));

    click("Pause automation");
    click("Press again · Pause automation");
    const pauseRequest = sent.at(-1), submitted = sent.length;
    assert.equal(pauseRequest.action, "pause");
    receiveFrame({error: marker});
    assert(visible("Reconnect") && !visible(marker) && sent.length === submitted);
    receive(paused, pauseRequest);
    assert(!control("Pause automation") && !visible("Reconnect"));
    return;
  }
  if (scenario === "--missing") {
    const timers = new Map();
    global.setTimeout = (fn, delay) => {
      const handle = {};
      timers.set(handle, {fn, delay});
      return handle;
    };
    global.clearTimeout = handle => timers.delete(handle);
    function expire() {
      assert.equal(timers.size, 1, "A missing ordinary reply has no bounded wait");
      const [[handle, {fn, delay}]] = timers;
      assert(delay > 0 && delay <= 30000);
      timers.delete(handle);
      fn();
    }
    click("Open privately");
    let before = sent.length;
    expire();
    assert(visible("Reconnect") && !visible("Checking…") && sent.length === before);
    receive({...view, scheduled: true});
    click("Pause automation");
    click("Press again · Pause automation");
    before = sent.length;
    expire();
    assert(visible("Reconnect") && sent.length === before, "A missing mutation reply must not send another request");
    receive(paused);
    assert(!control("Pause automation") && !visible("Reconnect"));

    click("Refresh");
    assert.equal(timers.size, 1);
    click("Refresh");
    assert.equal(timers.size, 1, "A newer request did not cancel the old timer");
    receive(paused);
    assert.equal(timers.size, 0, "The matching reply did not clear its timer");
    click("Refresh");
    click("Hide");
    assert.equal(timers.size, 0, "Closing did not clear the pending timer");
    return;
  }

  receiveFrame(operational);
  assert(visible("Backups are running"));
  click("Open privately");
  receive({...view, scheduled: true});
  click("Pause automation");
  click("Press again · Pause automation");
  receive(paused);
  const before = sent.length;
  layout("home", true);
  assert.equal(sent.length, before + 1, "Leaving the page did not refresh the public summary");
  assert.equal(sent.at(-1).action, "summary");
  layout("trust", false);
  assert(control("Open privately") && !visible("Backups are running") && !visible("Last automatic backup"));
  receiveFrame({...operational, stage: "paused", automatic: false});
  assert(visible("Automatic backup is paused") && !visible("Backups are running"));
}

// Socket transport is a pipe to the Python test's registered backup handler.
function interviewJourney() {
  let cursor = 0;
  function flush() {
    while (cursor < sent.length) {
      fs.writeSync(1, JSON.stringify(sent[cursor++]) + "\n");
      const byte = Buffer.alloc(1), chars = [];
      while (fs.readSync(0, byte, 0, 1, null) === 1 && byte[0] !== 10) chars.push(byte[0]);
      receiveFrame(JSON.parse(Buffer.from(chars).toString()));
    }
  }
  const inputs = label => root.all().filter(node => node.tag === "label" && node.children[0]?.textContent.startsWith(label));
  function choose(label, value, index = 0) {
    const input = inputs(label)[index]?.children[1];
    assert(input, `Missing field: ${label}`);
    input.value = value;
    input.oninput();
  }
  function next(label) { click(label); flush(); }
  function double(label, action) {
    const before = sent.length;
    click(label);
    assert.equal(sent.length, before);
    click(`Press again · ${label}`);
    assert.equal(sent.at(-1).action, action);
    flush();
  }
  flush();
  assert(!control("Guided planning"));
  next("Open privately");
  click("Guided planning");
  click("Documents on this computer");
  if (scenario === "two-offsite") click("Photos and videos on my phone");
  choose("Existing copies", "none");
  if (scenario === "zero") {
    click("Start interview");
    layout("trust", false);
    assert(visible("Checking your choices"));
    layout("home", true);  // This is a grid switch, not a document visibility change.
    assert(!document.hidden);
    layout("trust", false); // Return before the outstanding reply arrives.
    flush();
    assert(control("Open privately") && !visible("What could stay on"), "Late turn reopened a desk left via layout navigation");
    next("Open privately");
    click("Guided planning");
    const before = sent.length;
    click("Start interview");
    assert.equal(sent.length, before, "Answers survived leaving the cockpit page");
    click("Documents on this computer");
    choose("Existing copies", "none");
  }
  next("Start interview");
  if (scenario === "two-offsite") {
    next("They stay on the phone");
    next("Yes, I checked");
  }
  next("An existing computer");
  next("No, keep maintenance low");
  const drives = {zero: "None yet", one: "One drive", "two-local": "Two separate drives", "two-offsite": "Two separate drives"};
  next(drives[scenario]);
  if (scenario === "two-local") next("No reliable place or way to rotate it");
  if (scenario === "two-offsite") next("Yes, a trusted place I can revisit");
  next("About a day");
  next("I could wait for a drive or replacement computer");
  const titles = {zero: "No external drive yet", one: "One external drive", "two-local": "Two drives at the same site",
    "two-offsite": "Two drives with trusted offsite rotation"};
  assert(visible(titles[scenario]));
  assert(!control("Open local setup") && !sent.some(msg => msg.action === "plan"));
  if (scenario === "zero") {
    assert(!control("Continue with this draft"));
    assert(visible("No new protection"));
    click("Change answers");
    click("Start interview");  // Hide with a reply still in flight.
    document.hidden = true;
    listeners.visibilitychange();
    flush();
    assert(!visible("What could stay on") && !control("Guided planning"));
    return;
  }
  if (scenario === "two-local") assert(visible("unused spare") && visible("no independent offsite copy"));
  click("Continue with this draft");
  assert(!sent.some(msg => msg.action === "plan"));
  assert(visible("Device 1"));
  choose("Who can authorise", "mine");
  if (scenario === "two-offsite") {
    choose("Who can authorise", "mine", 1);
    choose("Availability", "here", 1);
  }
  click("Data");
  for (const [i] of inputs("Capture limit").entries()) {
    choose("Capture limit", "4", i);
    choose("Can you recreate", "unique", i);
  }
  click("Storage");
  const offsite = scenario === "two-offsite";
  assert.equal(visible("Offsite loss window"), offsite);
  assert(visible("About a day") && visible("I could wait for a drive or replacement computer"),
    "The handoff lost the user's qualitative recovery goals");
  assert.equal(inputs("Hours of work")[0].children[1].value, "");
  assert.equal(inputs("Hours to get")[0].children[1].value, "");
  if (offsite) assert.equal(inputs("Offsite loss window")[0].children[1].value, "");
  if (offsite) choose("Offsite loss window", "168");
  choose("Also checked", "checked");
  choose("Hours of work", "24");
  choose("Hours to get", "48");
  click("Access");
  choose("Recovery credentials", "offline");
  choose("Independent access", "tested");
  choose("Who can help", "trusted");
  assert(!control("Open local setup"));
  double("Review plan", "plan");
  assert(!control("Open local setup"));
  if (conflict) {
    assert(visible("Another change arrived"));
    next("Hide");
    next("Open privately");
    assert(!control("Guided planning") && control("Open local setup"));
    return;
  }
  assert(visible(offsite ? "2 copies" : "1 copy"));
  const decisions = root.all().filter(node => node.tag === "select");
  assert(decisions.length > 0);
  for (const decision of decisions) { decision.value = "accept"; decision.oninput(); }
  double("Save decisions", "decide");
  next("Open local setup");
  assert(visible("Look for Recovery setup"));
  next("Hide");
  next("Open privately");
  assert(!control("Guided planning") && control("Open local setup"));
}
