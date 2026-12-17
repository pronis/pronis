const assert = require("node:assert/strict");
const input = JSON.parse(require("node:fs").readFileSync(0));
const view = input.view || input;
class Element {
  constructor(tag) { this.tag = tag; this.children = []; this.textContent = ""; this.dataset = {}; }
  append(...items) { this.children.push(...items); }
  replaceChildren(...items) { this.children = items; }
  setAttribute(key, value) { this[key] = value; }
  focus() { global.document.activeElement = this; }
  all() { return [this, ...this.children.flatMap(n => typeof n === "string" ? [] : n.all())]; }
}
const root = new Element("div");
const html = {dataset: {}};
const listeners = {};
global.document = {documentElement: html, getElementById: () => root, createElement: tag => new Element(tag),
  addEventListener(name, fn) { listeners[name] = fn; }};
const sent = [];
let deliver;
const receive = data => deliver({requestId: sent.at(-1).requestId, ...data});
root.getClientRects = () => [{}];
global.window = {addEventListener: document.addEventListener, pronisSeam: {socket: {
  on(name, fn) { assert.equal(name, "backup.read"); deliver = fn; },
  onOpen(fn) { listeners.connect = fn; fn(); }, send(msg) { sent.push(msg); return true; },
}}};
const click = text => root.all().find(n => n.tag === "button" && n.textContent === text).onclick();
const visible = text => root.all().some(n => n.textContent.toString().includes(text));
require("./panel.js");
assert.equal(sent.at(-1).action, "summary");
// Raw legacy frames: bypass receive(), which supplies the current request ID.
deliver({summary: true, needsReview: true});
assert(visible("restart the gateway") && visible("reload the cockpit") && !visible("Checking…"));
assert(visible("Open privately") && !visible("Review needed"));
for (const raw of [view, {error: "private-marker"}]) {
  click("Open privately");
  deliver(raw);
  assert(visible("restart the gateway") && !visible("Checking…") && !visible("private-marker"));
  receive(view); // The failed request cannot be revived by a late numbered reply.
  assert(visible("Open privately") && !visible("Open local setup"));
}
listeners.connect();
// Closed: how far along it is and what to do next, before anything private is asked for.
listeners.connect();
receive({summary: true, needsReview: true, stage: "not planned", next: "Add"});
assert(visible("Nothing is backed up yet") && visible("USB disk") && visible("twice in that time") && visible("never deleted") && visible("Open privately"));
listeners.connect();
receive({summary: true, needsReview: false, stage: "operational", next: "Keep testing", automatic: true, checked: 260, lastAutomatic: 250,
  plan: {sets: 3, gib: 40, copies: 1, everyHours: 12}});
assert(visible("3 sets") && visible("Up to 40 GiB") && visible("81 GiB free") && visible("About every 12 hours, while"));
assert(visible("Backups are running") && visible("Last automatic backup") && !visible("USB disk"));
listeners.connect();
receive({summary: true, needsReview: false, stage: "busy", next: "Wait"});
assert(visible("is running") && visible("Wait"));
listeners.connect();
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
const empty = {schema: view.schema, revision:"", plan:{}, choices:{}, proof:{}, alerts:["not-proven"]};
// A retired interview has no answers. The backend reports migration and interruption via alerts.
for (const flags of [["review-legacy-timer"], ["automation-interrupted"], ["automation-interrupted","review-legacy-timer"]]) {
  const request = sent.at(-1);
  receive({...empty,revision:"c".repeat(32),lifecycle:{stage:"not planned"},alerts:[...flags,"not-proven"]});
  assert(visible("Guided planning") && !visible("What do you want to back up?") && visible("Runbook"));
  assert.equal(visible("Pause automation"),flags.includes("automation-interrupted"));
  for (const tab of ["Status","Runbook"]) {
    click(tab);
    assert.equal(visible("Retire the old recovery timer"),flags.includes("review-legacy-timer"));
    assert.equal(visible("Backups stopped after changes"),flags.includes("automation-interrupted"));
  }
  click("Guided planning");
  assert(visible("What do you want to back up?") && !root.all().some(n=>n.checked));
  assert.equal(sent.at(-1),request);
  click("Hide"); click("Open privately");
}
receive(empty);
const field = key => root.all().find(n=>n.dataset.field === key);
function choose(key, value = true) {
  const node = field(key);
  assert(node, key);
  if (node.type === "checkbox" || node.type === "radio") node.checked = value;
  else node.value = String(value);
  node.oninput();
}
const primary = () => root.all().find(n=>n.tag === "button" && n.className === "br-main").onclick();
// Exercise the direct route separately from the optional conversation.
const next = () => field("docs") && visible("Talk it through") ? click("Skip advice") : primary();
if (input.conversation) {
  const [,first,initialAnswer] = input.conversation[0];
  for (const opt of ["manual","stop","hide","disconnect","legacy"]) {
    choose("docs"); choose("phone"); primary(); choose("existing","sync");
    assert(visible("AI is disabled") && !visible("Use local AI"));
    click("Continue planning");
    const request = sent.at(-1);
    assert.equal(request.mode,"manual");
    if (["stop","hide","disconnect","legacy"].includes(opt)) {
      if (opt === "stop") click("Stop advice");
      if (opt === "hide") click("Hide");
      if (opt === "disconnect") listeners["pronis:link"]({detail:{status:"down"}});
      if (opt === "legacy") deliver({turn:first,error:"legacy-private"});
      deliver({requestId:request.requestId,turn:first});
      assert(!visible(first.title) && !visible("legacy-private"));
      if (opt === "stop" || opt === "legacy") click("Hide");
    } else {
      root.getClientRects = () => [];
      receive({turn:first});
      assert(!visible(first.title));
      root.getClientRects = () => [{}]; listeners["pronis:layout"]();
      assert(visible(first.title));
      assert(visible("Guided planning"));
      click(initialAnswer);
      assert.equal(sent.at(-1).mode,"manual");
      assert.equal(sent.at(-1).facts.upload,"nextcloud");
      click("Hide");
    }
    click("Open privately"); receive(empty);
    assert(!field("docs").checked && !field("phone").checked);
  }
  const start = sent.length;
  choose("docs"); choose("phone"); primary();
  assert(visible("What already happens") && visible("AI is disabled") && !visible("Use local AI"));
  click("Continue planning");
  assert.equal(sent.length,start); // no implied answer, no call even on an incomplete opt-in
  choose("existing","sync");
  assert.equal(sent.length,start);
  click("Continue planning");
  for (const [facts, turn, answer] of input.conversation) {
    const request = sent.at(-1);
    assert.deepEqual(request,{type:"backup.request",action:"interview",facts,mode:"manual",revision:"",requestId:request.requestId});
    assert(!visible("Save plan") && visible("Stop advice"));
    deliver({requestId:request.requestId-1,turn});
    assert(!visible(turn.title));
    receive({turn});
    assert(visible(turn.title) && visible("Guided planning") && !visible("Local AI"));
    if (turn.topic === "received") assert(visible("Nextcloud") && visible("not a backup"));
    if (turn.topic === "offsite") assert(visible("two drives") && visible("theft"));
    if (answer) click(answer);
  }
  assert(visible("Nextcloud") && visible("not a backup") && visible("configuration") && visible("offsite"));
  assert(visible("You said") && !visible("Save plan") && !visible("Set up backups"));
  assert(sent.slice(start).every(r=>r.action === "interview"));
  click("Plan with two drives");
  assert(field("export") && !field("export").checked);
  choose("export"); next();
  assert(field("two").checked); next();
  choose("computerOwner","mine"); choose("phoneOwner","permission"); choose("seen","away"); next();
  choose("docsSize",15); choose("phoneSize",10); choose("docsLoss","unique"); choose("phoneLoss","unique"); next();
  assert(!field("rpo").value && !field("rto").value);
  choose("rpo",4); choose("rto",8); choose("offsiteDays",7); next();
  assert.equal(field("existing").value,"sync"); choose("absent","checked"); next();
  choose("fallback","offline"); choose("kit","tested"); choose("contacts","trusted"); next();
  assert(visible("Phone transfer folder") && visible("7 days") && visible("No backup has started"));
  assert(sent.slice(start).every(r=>r.action === "interview"));
  next();
  const saved = sent.at(-1);
  assert.equal(saved.action,"plan");
  assert.equal(saved.answers.sets[1].method,"export");
  assert.equal(saved.answers.second,"rotation");
  assert(!/nextcloud|budget|own-local|originals|upload|received/.test(JSON.stringify(saved)));
  click("Hide"); click("Open privately"); receive(empty);
}
assert.equal(document.activeElement?.textContent,"What do you want to back up?");
assert(visible("Planning · Files"));
assert(visible("What do you want to back up?") && visible("exact folders") && !visible("Device 1"));
assert.deepEqual(root.all().filter(n=>n.tag === "input").map(n=>n.dataset.field),["docs","photos","phone"]);
assert(!root.all().some(n=>n.checked));
next();
assert(visible("Choose at least one") && !visible("Where can you keep"));
choose("phone");
assert(visible("Planning · Files") && !visible("1 of 9"));
assert(visible("Skip advice") && visible("Talk it through"));
next();
assert(visible("How will the photos get here?") && !field("export").checked);
next();
assert(visible("Choose how") && field("later"));
choose("later");
next();
assert(visible("nothing to back up"));
click("Back");
assert(field("phone").checked);
choose("docs");
next();
assert(field("later").checked);
next();
assert(visible("Where can you keep a copy?"));
next();
assert(visible("Choose a drive option"));
assert(visible("Planning · Storage · 3 of 9"));
choose("zero");
next();
assert(visible("Before you buy a drive") && visible("Phone photos are left out") && visible("older versions"));
assert(!visible("Save plan") && !visible("Set up backups"));
click("Back");
click("Back");
click("Back");
choose("phone",false);
next();
assert(visible("Where can you keep a copy?"));
click("Hide");
click("Open privately");
receive(empty);
assert(!field("docs").checked && !field("phone").checked);
assert.equal(sent.at(-1).action,"status");
choose("photos"); next(); choose("one"); next();
assert(field("computerOwner") && !field("phoneOwner") && !field("seen"));
choose("computerOwner","mine"); next();
assert(field("photosSize") && !field("docsSize") && !field("phoneSize"));
choose("photosSize",3); choose("photosLoss","unique"); next();
choose("rpo",24); choose("rto",24); next();
choose("existing","none"); choose("absent","checked"); next();
choose("fallback","offline"); choose("kit","tested"); choose("contacts","trusted"); next(); next();
assert.deepEqual(sent.at(-1).answers.sets,[{device:1,kind:"photos",method:"files",gib:3,loss:"unique"}]);
deliver({error:"do-not-show"});
assert(!visible("do-not-show") && visible("restart the gateway") && !visible("Saving plan…"));
click("Hide");
receive(view);
assert(visible("Open privately"));
click("Open privately"); receive(empty);
for (const leave of [() => click("Hide"), () => listeners.pagehide(), () => listeners.connect()]) {
  choose("docs"); next(); choose("one"); next(); choose("computerOwner","mine"); next();
  choose("docsSize",1); choose("docsLoss","unique"); next(); choose("rpo",24); choose("rto",24); next();
  choose("existing","none"); choose("absent","checked"); next();
  choose("fallback","offline"); choose("kit","tested"); choose("contacts","trusted"); next(); next();
  const id = sent.at(-1).requestId;
  root.getClientRects = () => [];
  receive({...view,approved:false,choices:{}});
  leave();
  root.getClientRects = () => [{}];
  listeners["pronis:layout"]?.();
  deliver({...view, requestId:id});
  assert(visible("Open privately") && !visible("Review the risks") && !visible("Set up backups"));
  click("Open privately"); receive(empty);
}
// A failed reopen after leaving the interview has no draft to render.
click("Hide");
click("Open privately");
receive({error:"Busy. Reopen when ready."});
assert(visible("Busy. Reopen when ready.") && visible("Open privately") && !visible("Here’s what your plan would cover"));
click("Open privately"); receive(empty);
const reads = sent.length;
choose("docs"); choose("phone"); next(); choose("export"); next(); choose("two"); next();
assert(visible("Whose files") && !field("computerOwner").value && !field("phoneOwner").value);
next();
assert(visible("Choose an answer"));
choose("computerOwner","mine"); choose("phoneOwner","permission"); choose("seen","away"); next();
assert(visible("How much space") && visible("phone transfer") && !field("photosSize"));
choose("docsSize",0); choose("phoneSize",10); choose("docsLoss","unique"); choose("phoneLoss","unique"); next();
assert(visible("whole number"));
choose("docsSize",15); next();
assert(visible("How much work") && field("offsiteDays") && !field("rpo").value);
choose("rpo",24); choose("rto",8); choose("offsiteDays",366); next();
assert(visible("whole number"));
choose("offsiteDays",7); next();
assert(visible("What already protects") && !field("absent").value);
choose("absent","checked"); choose("existing","sync"); next();
assert(visible("without this computer") && !field("kit").value);
choose("fallback","offline"); choose("kit","tested"); choose("contacts","trusted"); next();
assert(visible("Here’s what your plan would cover") && visible("26 GiB") && visible("7 days") && visible("8 hours"));
assert(visible("only on your phone") && visible("separate drives") && !visible("Set up backups"));
assert(visible("Change files") && visible("separate folder") && visible("offline access"));
click("Change files");
assert(field("docs").checked && field("phone").checked);
next(); next(); next(); next(); next(); next(); next(); next();
assert(visible("Save plan and review risks"));
assert.equal(sent.length,reads);
click("Back");
assert.equal(field("kit").value,"tested"); next();
click("Save plan and review risks");
assert.deepEqual(sent.at(-1),{action:"plan", type:"backup.request", requestId:sent.at(-1).requestId, revision:"",
  answers:{...view.answers,devices:[view.answers.devices[0],{kind:"phone",owner:"permission",seen:"away"}],offsiteHours:168}});
// Layout switches hide the panel, not the document. Consume the matching reply once on return.
root.getClientRects = () => [];
const savedRequest = sent.at(-1);
deliver({requestId:savedRequest.requestId - 1, error:"stale answer"});
receive({...view,choices:{},approved:false});
receive({error:"duplicate answer"});
listeners["pronis:layout"]?.();
assert(visible("Saving plan…") && !visible("Plan saved"));
root.getClientRects = () => [{}];
listeners["pronis:layout"]?.();
assert(!visible("Saving plan…") && !visible("duplicate answer") && !visible("stale answer"));
assert.equal(sent.at(-1),savedRequest);
assert.equal(document.activeElement?.textContent,"Review the risks");
assert(visible("Plan saved") && visible("Phone photos · Set 2") && visible("Save decisions"));
assert(visible("I understand and accept") && visible("Not yet") && visible("No backup has started"));
assert(root.all().some(n=>n.tag === "details" && n.children[0].textContent === "Advanced inventory"));
assert(visible("Your decisions") && !visible("Set up backups"));
assert(root.all().filter(n=>n.tag==="select").every(n=>!n.value));
click("Hide"); click("Open privately"); receive(empty);
// Revisiting earlier answers must not carry a second drive or an old export into this plan.
choose("docs"); choose("phone"); next(); choose("export"); next(); choose("two"); next();
click("Back"); click("Back"); choose("later"); next(); choose("one"); next();
assert(!field("phoneOwner"));
choose("computerOwner","unknown"); choose("seen","offline"); next();
assert(!field("phoneSize"));
choose("docsSize",1); choose("docsLoss","rebuildable"); next();
assert(!field("offsiteDays"));
choose("rpo",1); choose("rto",24); next();
choose("absent","unsure"); choose("existing","none"); next();
choose("fallback","dependent"); choose("kit","prepared"); choose("contacts","nobody"); next();
for (const label of ["Phone photos are left out","1 hour of work","1 day", "permission", "offline access", "no confirmed helper", "fire or theft", "recreate"]) assert(visible(label),label);
click("Save plan and review risks");
const held = sent.at(-1);
assert.equal(held.answers.devices[1].owner,"exclude");
assert.equal(held.answers.devices[0].owner,"unknown");
assert.equal(held.answers.second,"none");
assert.equal(held.answers.kit,"prepared");
assert(!Object.hasOwn(held.answers,"offsiteHours") && held.answers.sets.length === 1);
receive({...view,approved:false,answers:held.answers,choices:{},plan:{...view.plan,blocks:["Verify permission.","Test access first."]}});
assert(visible("Setup is on hold") && visible("Edit your answers"));
assert(visible("Verify permission.") && visible("Test access first.") && !visible("Set up backups"));
click("Status");
assert(visible("Verify permission.") && visible("Test access first.") && visible("Review risks"));
assert.equal(document.activeElement?.textContent,"Review needed");
assert(visible("How to recover files") && !visible("What do you want to back up?"));
click("Review risks");
assert(visible("Your decisions"));
click("Hide"); click("Open privately"); receive(empty);
// Phone-only maps to device 1. Review is the only guided write; stale buttons are inert.
choose("phone"); next(); choose("export"); next(); choose("one"); next();
assert(!field("computerOwner"));
choose("phoneOwner","mine"); choose("seen","here"); next();
choose("phoneSize",5); choose("phoneLoss","unique"); next();
choose("rpo",2); choose("rto",3); next();
choose("existing","restored"); choose("absent","checked"); next();
choose("fallback","offline"); choose("kit","tested"); choose("contacts","trusted"); next();
const savePlan = root.all().find(n=>n.textContent === "Save plan and review risks");
click("Back");
const preSave = sent.length;
savePlan.onclick();
assert.equal(sent.length,preSave);
next(); next();
const saving = sent.at(-1);
assert.equal(saving.action,"plan");
assert.deepEqual(saving.answers.sets,[{device:1,kind:"photos",loss:"unique",method:"export",gib:5}]);
assert.deepEqual(saving.answers.devices,[{kind:"phone",owner:"mine",seen:"here"}]);
assert(visible("Saving") && !visible("No files copied or plan saved"));
next();
assert.equal(sent.at(-1),saving);
root.getClientRects = () => [];
receive({error:"Another change arrived. Refresh and review again."});
assert(!visible("Another change"));
root.getClientRects = () => [{}];
listeners.focus();
assert(visible("Another change") && visible("Reload saved plan"));
click("Reload saved plan");
assert.equal(sent.at(-1).action,"status");
receive(view);
assert(!visible("What do you want to back up?") && visible("Set up backups"));
click("Hide"); click("Open privately"); receive(empty);
choose("photos");
click("Advanced inventory");
click("Guided planning");
assert(field("photos").checked);
click("Cancel planning");
assert(visible("Open privately") && !visible("Photos and videos"));
click("Open privately"); receive(empty);
click("Advanced inventory");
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
assert(visible("private dialog") && visible("recovery card") && visible("app imports"));


click("Hide");
click("Open privately");
const check = {...view, goals: {primaryHours: 24, offsiteHours: 2160},
  proof: {captured: 250, checked: 260, full: 100, verified: [], sets: {1: 2}},
  secondary: {captured: 100, checked: 105, full: 105, restored: true, sets: {1: 1},
              exports: {2: 20}, ageHours: 35, due: 777777}};
receive(check);
assert(visible("35 h old") && visible(new Date(777777000).toLocaleString()));
assert(visible("24 h") && visible("2160 h") && visible("oldest export"));
// Immediate safety advice, not a timer dashboard. Snapshot identifiers stay available on demand.
const detail = () => root.all().find(n=>n.tag === "details" && n.children[0].textContent === "Technical details");
const primaryText = () => root.all().filter(n=>!detail()?.all().includes(n)).map(n=>n.textContent).join(" ");
assert(primaryText().includes("No restore comparison for the latest backup"));
assert(detail() && !detail().open && !primaryText().includes("timer files"));
assert(primaryText().includes("How to recover files"));
click("How to recover files");
assert(visible("before the loss") && visible("empty folder") && visible("Never overwrite"));
assert.equal(sent.at(-1).action,"status");
click("Status");
click("Refresh");
const overdue = {...check, lifecycle:{...view.lifecycle,stage:"at risk",fresh:false},
  proof:{...check.proof,verified:["primary"],missing:["2"]},
  coverage:{2:{effective:20,due:100,restored:true,missing:true,snapshot:"cc".repeat(32)}},
  secondary:{...check.secondary,overdue:true}, alerts:["partial","export-stale","stale","second-overdue","offsite-unconfirmed","not-scheduled"]};
receive(overdue);
for (const label of ["Some files are missing", "Phone photos", "older", "Refresh the complete export", "past your goal", "second drive", "not confirmed", "Automatic backups are off"]) assert(primaryText().includes(label),label);
assert(!primaryText().includes("cccccccccccc") && detail().all().some(n=>n.textContent.includes("cccccccccccc")));
assert(primaryText().indexOf("Some files are missing") < primaryText().indexOf("Manage backups"));
assert(!primaryText().includes("Automatic backup recorded"));
click("Runbook");
assert(visible("Phone photos") && visible("past your goal"));
click("Status"); click("Refresh");
receive({...check, proof:{...check.proof,verified:["primary"]}, alerts:[], scheduled:true,
  lifecycle:{stage:"operational",fresh:true,armed:true,installed:true,timer:"active",lastAutomatic:250}});
assert(primaryText().includes("Captured files restored and compared") && primaryText().includes("Last automatic primary backup"));
assert(visible("Documents · Set 1") && visible("Create recovery card"));
assert(!primaryText().includes("timer files") && !primaryText().includes("No restore comparison"));
// Missing from the plan is not the same as a missing transfer or an absent device.
const documents = {...view,answers:{...view.answers,second:"none",sets:[view.answers.sets[0]]},
  plan:{...view.plan,copies:1,required:[1]},lifecycle:{stage:"verified",fresh:true},
  proof:{captured:250,checked:260,full:260,verified:["primary"],sets:{1:1}},alerts:["not-scheduled"]};
for (const [owner,seen] of [["exclude","here"],["exclude","away"],["mine","away"]]) {
  click("Refresh");
  receive({...documents,answers:{...documents.answers,devices:[view.answers.devices[0],{kind:"phone",owner,seen}]}});
  for (const tab of ["Status","Runbook"]) {
    click(tab);
    assert(primaryText().includes("Captured files: Documents · Set 1") && primaryText().includes("restored and compared"));
    assert(primaryText().includes(owner === "exclude" ? "Phone · Device 2 is excluded" : "Phone · Device 2 has no files in this plan"));
    assert(!primaryText().includes("Some files are missing") && !primaryText().includes("Phone photos · Set 2"));
    assert(!primaryText().includes("Latest primary backup restored and compared"));
  }
  click("Status");
}
click("Refresh");
receive({...documents,answers:view.answers,plan:view.plan,proof:{...documents.proof,sets:{1:1,2:1},exports:{2:200}}});
assert(primaryText().includes("Phone photos · Set 2") && !primaryText().includes("excluded") && !primaryText().includes("no files in this plan"));
click("Refresh"); receive(check);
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
// Older second copies can lack an export timestamp even when captured long ago.
for (const clockInvalid of [false,true]) {
  click("Refresh");
  receive({...check,secondary:{...check.secondary,sets:{1:1,2:1},exports:undefined,
    ageHours:null,due:null,overdue:true,freshnessUnknown:!clockInvalid,clockInvalid},
    alerts:[clockInvalid ? "second-clock-invalid" : "second-freshness-unknown","second-overdue"]});
  for (const tab of ["Status","Runbook"]) {
    click(tab);
    assert(visible(clockInvalid ? "check the clock" : "age unknown"));
    assert(!visible("overdue") && !visible("null h old") && visible("Update the second copy"));
  }
  click("Status");
}
click("Refresh");
receive({...check,secondary:{},alerts:["offsite-unconfirmed"]});
assert(visible("not confirmed") && !visible("age unknown") && !visible("overdue"));
click("Refresh");
receive({...check, lifecycle:{...view.lifecycle,stage:"verified",next:"A restore succeeded."},
  alerts:["owner-drill-due", "second-clock-invalid", "second-freshness-unknown", "second-full-check-due", "full-check-due"]});
for (const label of ["Second copy: check the clock", "Second copy: age unknown", "Second copy: full restore check due",
                     "Primary copy: full restore check due", "independent restore"]) assert(visible(label),label);
assert(!primaryText().includes("Last automatic primary backup") && visible("Second copy: check the clock"));
assert(!visible("A restore succeeded") && visible("metadata only"));
click("Runbook");
assert(visible("Second copy: age unknown") && visible("Primary copy: full restore check due"));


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
const drillStart = sent.length;
assert(!visible("local model") && !visible("Suggest a drill locally"));
click("Practise site loss");
const drill = root.all().find(n => n.textContent.startsWith("Retrieval drill"))?.textContent;
assert(drill?.includes("entire site is unavailable") && drill.includes("offsite copy"));
assert(drill.includes("separately held key") && drill.includes("outside the site"));
assert(drill.includes("cannot complete this drill") && sent.length === drillStart);
deliver({error: "private-marker"});
assert(!visible("private-marker"));
assert(visible("1 deferred") && root.all().includes(decisions[0]));
for (const item of decisions.slice(1)) { item.value = "accept"; item.oninput(); }
click("Save decisions");
click("Press again · Save decisions");
assert.equal(sent.at(-1).action, "decide");
assert.equal(Object.values(sent.at(-1).choices).filter(v => v === "defer").length, 1);


click("Hide");
click("Open privately");
const planned = {...view, title: "Studio · Backup & Recovery", setup: "unknown"};
// A busy foreground read must be retryable by switching result tabs, in either direction.
for (const [from, to] of [["Runbook", "Status"], ["Status", "Runbook"]]) {
  receive(planned);
  click(from);
  assert(visible("GTK 3") && visible("libadwaita 1.7") && visible("Open local setup"));
  click("Open local setup");
  receive({setup:"requested", launch:"Look for setup"});
  listeners.focus();
  const busy = sent.at(-1);
  assert.equal(busy.action, "status");
  receive({error:"A check is running. Refresh after it finishes."});
  assert(visible("A check is running"));
  const count = sent.length;
  click(to);
  assert.equal(sent.length, count + 1);
  assert.equal(sent.at(-1).action, "status");
  const fresh = sent.at(-1).requestId;
  click(to);
  listeners.focus();
  assert.equal(sent.length, count + 1);
  deliver({...check, requestId:busy.requestId});
  assert(!visible("metadata only"));
  receive({...planned, requestId:fresh, setup:"closed"});
  assert(visible("Setup closed") && (to === "Status" ? visible("No restore test") : visible("Keep checking")));
  click("Hide");
  click("Open privately");
}
receive(planned);
assert(visible(planned.title) && visible("private window") && visible("folder paths"));
assert(!visible("timer files") && !visible("not proven") && visible("No restore test"));
assert(visible("Plan accepted") && !visible("Recovery · planned"));
assert(!visible("Open local setup to choose folders"));
for (const [theme, mode, wanted, style] of [
  [undefined, undefined, "default", "dark"], ["cyberpunk", "light", "cyberpunk", "light"],
  ["pronis", undefined, "pronis", "dark"], ["synthwave", "light", "synthwave", "light"],
  ["file:///private", "script", "default", "dark"],
]) {
  html.dataset = {theme, mode};
  click("Open local setup");
  assert.deepEqual(sent.at(-1), {action: "launch", revision: view.revision, type: "backup.request",
    theme: wanted, mode: style, requestId: sent.at(-1).requestId});
  receive({setup: "requested", launch: "Look for Recovery setup"});
  assert(visible("Look for Recovery setup") && visible("Setup requested") && !visible("running"));
}
click("Open local setup");
const launching = sent.at(-1);
click("Runbook");
assert.equal(sent.at(-1), launching); // Do not turn a pending launch into a status request.
deliver({requestId:launching.requestId, launch:"stale launch"});
assert(!visible("stale launch"));
root.getClientRects = () => [];
click("Status");
assert.equal(sent.at(-1), launching);
root.getClientRects = () => [{}];
const count = sent.length;
listeners.focus();
const previous = sent.at(-1).requestId;
click("Runbook");
assert(visible("Open local setup"));
assert.equal(sent.length, count + 2);
deliver({...check, requestId:previous, setup:"closed"});
assert(!visible("Setup closed") && visible("Keep checking"));
listeners.focus();
assert.equal(sent.length, count + 2);
assert.equal(sent.at(-1).action, "status");
assert(Number.isSafeInteger(sent.at(-1).requestId));
receive({...check, setup:"running"});
assert(visible("Setup process running") && visible("metadata only") && visible("Keep checking"));
listeners.focus();
receive({...check, setup:"closed", proof:{...check.proof, verified:["primary"]}});
assert(visible("Setup closed") && visible("restored and compared") && visible("Keep checking"));
const finished = sent.length;
listeners.focus();
assert.equal(sent.length, finished);
click("Hide");
click("Open privately");
receive(one);
assert(!visible("Open local setup"));


click("Hide");
click("Open privately");
receive({...check, coverage: {2: {snapshot: "a".repeat(64), captured: 180, missing: true, restored: true, effective: 100, due: 200}},
  secondary: {...check.secondary, missing: ["2"], coverage: {2: {snapshot: "b".repeat(64), effective: 100, restored: false}}},
  alerts: ["partial", "second-partial", "automation-interrupted"]});
const cutoff = new Date(100000).toLocaleString(), captured = new Date(180000).toLocaleString();
assert(primaryText().includes(`older backup captured ${captured}`));
assert(primaryText().includes(`data as of ${cutoff}`));
assert(!visible(`older snapshot from ${cutoff}`) && !visible(`older copy from ${cutoff}`));
assert(visible(`older snapshot · data as of ${cutoff} · bbbbbbbbbbbb`));
click("Runbook");
assert(visible(`older backup captured ${captured}`) && visible(`data as of ${cutoff}`));
click("Status");
assert(visible("Set 2 · missing from second") && visible("bbbbbbbbbbbb · metadata only"));
assert(visible("Set 2 · missing") && visible("aaaaaaaa") && visible("reconnect"));
assert(visible("Pause automation") && visible("restart"));

// Return reads may not replace another page or its unsaved inputs.
click("Open local setup");
receive({setup:"requested", launch:"Look for setup"});
listeners.focus();
const late = sent.at(-1).requestId;
click("Devices");
const device = root.all().find(n=>n.tag==="select");
device.value="nas";
device.oninput();
receive({...check, requestId:late, setup:"closed"});
assert(visible("Add device") && root.all().includes(device));
click("Status");
let before = sent.length;
listeners.focus();
assert.equal(sent.length,before);
click("Hide");
click("Open privately");
receive({...planned, setup:"running"});
click("Risks");
const decision = root.all().find(n=>n.tag==="select");
decision.value="defer";
decision.oninput();
click("Runbook");
before = sent.length;
click("Refresh");
click("Open local setup");
assert.equal(sent.length,before);
listeners.focus();
assert.equal(sent.length,before);
click("Risks");
assert(visible("1 deferred"));
click("Hide");
click("Open privately");
receive({...planned, setup:"running"});
before = sent.length;
root.getClientRects = () => [];
listeners.focus();
root.getClientRects = () => [{}];
document.hidden = true;
listeners.focus();
document.hidden = false;
assert.equal(sent.length,before);
listeners.focus();
listeners.focus();
assert.equal(sent.length,before+1);
const old = sent.at(-1).requestId;
click("Hide");
assert.equal(sent.at(-1).action, "summary");
listeners.focus();
assert.equal(sent.length,before+2);
click("Open privately");
receive({...check,requestId:old});
assert(!visible("35 h old"));
receive({...planned,setup:"running"});
click("Devices");
before = sent.length;
listeners.focus();
assert.equal(sent.length,before);
click("Status");
assert.equal(sent.length,before+1);
root.getClientRects = () => [];
receive({...check,setup:"closed"});
root.getClientRects = () => [{}];
assert(!visible("35 h old"));
listeners["pronis:link"]({detail:{status:"offline"}});
before = sent.length;
listeners.focus();
assert.equal(sent.length,before);
assert(!visible("Open local setup"));


if (input.screens) {
  const {plan, choose, selected, review} = input.screens;
  listeners.connect();
  receive({summary:true});
  click("Open privately");
  receive(planned);
  const main = () => root.all().filter(n => n.tag === "button" && n.className === "br-main");
  click("Refresh");
  receive(check);
  assert.equal(main()[0].textContent,"Manage backups");
  assert(!visible("in local setup") && visible("Update the second disk"));
  click("Runbook");
  assert(visible("Manage backups") && visible("private dialog"));
  click("Refresh");
  receive({...planned,lifecycle:{...planned.lifecycle,stage:"prepared"}});
  assert.equal(main()[0].textContent,"Resume setup");
  click("Status");
  click("Refresh");
  receive(planned);
  assert.deepEqual(main().map(n => n.textContent), ["Set up backups"]);
  const start = main()[0];
  start.onclick();
  const begin = sent.at(-1);
  assert.deepEqual(begin,{action:"setup", step:"begin", type:"backup.request", revision:view.revision, requestId:begin.requestId});
  start.onclick();
  assert.equal(sent.at(-1),begin);
  receive({screen:plan,turn:"a"});
  assert(visible("Step 1 of 6") && visible("Your backup plan") && !visible("Open local setup"));
  click("Continue");
  assert.equal(sent.at(-1).turn,"a");
  assert.equal(sent.at(-1).session,begin.requestId);
  receive({screen:choose,turn:"b"});
  assert(visible("Choose locations") && main()[0].disabled);
  const browse = root.all().find(n=>n.dataset.setup === "browse-1");
  browse.onclick();
  assert.equal(sent.at(-1).step,"browse-1");
  assert(!Object.hasOwn(sent.at(-1),"path"));
  receive({screen:selected,turn:"c"});
  assert(visible("Selected") && !main()[0].disabled);
  const last = sent.length;
  browse.onclick();
  assert.equal(sent.length,last);
  click("Check locations and space");
  receive({screen:review,turn:"d"});
  assert(visible("Check your choices") && visible("private dialog"));
  assert.equal(main()[0].dataset.setup,"save");
  click("Back");
  assert.equal(sent.at(-1).step,"back");
  receive({screen:selected,turn:"e"});
  click("Cancel setup");
  assert.equal(sent.at(-2).step,"cancel");
  assert.equal(sent.at(-1).action,"status");
  receive(planned);
  assert(visible("Set up backups"));
  const timers = new Map();
  let tick = 0;
  global.setTimeout = fn => { timers.set(++tick,fn); return tick; };
  global.clearTimeout = id => timers.delete(id);
  function flush() {
    const jobs = [...timers.values()];
    timers.clear();
    jobs.forEach(fn => fn());
  }
  click("Runbook");
  click("Set up backups");
  const run = sent.at(-1);
  receive({busy:"Checking plan…"});
  assert(visible("Checking plan…") && visible("Cancel setup"));
  flush();
  assert.equal(sent.at(-1).step,"poll");
  assert.equal(sent.at(-1).session,run.requestId);
  receive({screen:review,turn:"r"});
  main()[0].onclick();
  const save = sent.at(-1);
  receive({busy:"Check the private dialog"});
  click("Hide");
  assert.equal(sent.at(-2).step,"cancel");
  assert.equal(sent.at(-1).action,"summary");
  const stopped = sent.length;
  flush();
  deliver({requestId:save.requestId,screen:review,turn:"s"});
  assert.equal(sent.length,stopped);
  assert(!visible("Check your choices") && visible("Open privately"));
  click("Open privately");
  receive(planned);
  click("Set up backups");
  receive({busy:"Waiting for the desktop"});
  root.getClientRects = () => [];
  flush();
  assert.equal(sent.at(-1).step,"cancel");
  root.getClientRects = () => [{}];
  assert(visible("Open privately"));
  click("Open privately");
  receive(planned);
  click("Set up backups");
  deliver({error:"untrusted"});
  assert(visible("restart the gateway") && !visible("untrusted") && visible("Set up backups"));
  click("Set up backups");
  receive({error:"Setup changed or expired"});
  assert(visible("Setup changed or expired") && visible("Set up backups"));
  click("Devices");
  const edit = root.all().find(n=>n.tag==="select");
  edit.value="nas";
  edit.oninput();
  click("Status");
  const blocked = sent.length;
  click("Set up backups");
  assert.equal(sent.length,blocked);
  assert(visible("edited interview"));
  click("Devices");
  assert.equal(root.all().find(n=>n.tag==="select").value,"nas");
}
