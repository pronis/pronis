// One private socket reply. Nothing in page storage, logs, clipboard or generated markup.
const root = document.getElementById("backup-desk");
const socket = window.pronisSeam.socket;
const pages = ["Status", "Devices", "Data", "Storage", "Access", "Risks", "Runbook"];
const REPLY_TIMEOUT_MS = 25000;
// The closed panel's headline for each stage of lifecycle.py's describe().
const HEADLINES = {
  "not planned": "Nothing is backed up yet",
  "planned": "Setup is started, nothing is backed up yet",
  "prepared": "Ready for the first backup",
  "verified": "Backed up once and checked, not automatic",
  "awaiting activation": "Automatic backup has not started",
  "awaiting first run": "Automatic backup is on, first run still to come",
  "operational": "Backups are running",
  "paused": "Automatic backup is paused",
  "degraded": "Automatic backup needs a look",
  "at risk": "Do not rely on the backup yet",
  "busy": "A backup or a check is running",
};
// What a person asks before starting: the rules the worker applies (routes.preview, worker.tick), then
// this plan's own numbers once there is one. Counts and sizes only, never a name or a place.
function facts(plan) {
  const every = plan && (plan.everyHours >= 1 ? `${plan.everyHours} ${plan.everyHours === 1 ? "hour" : "hours"}` : "30 minutes");
  return [
    ["What is copied", plan ? `${plan.sets} ${plan.sets === 1 ? "set" : "sets"} of data you chose. Open to see which.` :
      "Only what you pick: for example photos, documents, a project folder, or an export from your phone. Nothing is picked for you. Do not pick password files: it cannot recognise every one."],
    ["Where it goes", plan ? (plan.copies > 1 ? "Two separate places you chose." : "One place you chose. A fire or theft there could take it too.") :
      "A different disk from the originals: a USB disk, a second disk, or another computer mounted here. You can add a second place."],
    ["Space", plan ? `Up to ${plan.gib} GiB for the first copy, then what changed each time. This computer needs ${2 * plan.gib + 1} GiB free to set it up.` :
      "The first copy is about the size of what you pick, and later ones add what changed. Old copies are never deleted, so leave room to grow. This computer also needs twice that size free to test the copy."],
    ["How often", plan ? (brief.automatic ? `About every ${every}, while you are signed in and the disk is connected.` : `About every ${every} once you allow automatic backups. Until then, only when you start one.`) :
      "You say how many hours of work you could lose, and it runs twice in that time: 24 hours means about every 12. Nothing runs on its own until you allow it."],
  ];
}
let brief = null;
let open = false, view, draft, draftGoals, choices, dirty, page, after, note;
let interview, requestNumber = 0, pendingReply = null;

function el(tag, text = "", cls = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = cls;
  return node;
}
function button(text, fn, cls) {
  const node = el("button", text, cls);
  node.type = "button";
  node.onclick = fn;
  return node;
}
function arm(text, act, cls) {
  let timeout;
  const node = button(text, () => {
    if (timeout) {
      clearTimeout(timeout);
      timeout = null;
      node.textContent = text;
      act();
      return;
    }
    node.textContent = `Press again · ${text}`;
    timeout = setTimeout(() => { node.textContent = text; timeout = null; }, 5000);
  }, cls);
  return node;
}
function card(title, body = "") {
  const box = el("div", "", "br-card");
  box.append(el("strong", title));
  if (body) box.append(el("p", body));
  return box;
}
function stopWaiting() {
  clearTimeout(pendingReply?.timer);
  pendingReply = null;
}
function send(action, extra = {}, next = page) {
  stopWaiting();
  after = next;
  const requestId = ++requestNumber;
  const sent = socket.send({type: "backup.request", action, requestId, revision: view?.revision, ...extra});
  if (sent) pendingReply = {id: requestId, timer: setTimeout(() => {
    if (pendingReply?.id !== requestId || pendingReply.timer === null) return;
    pendingReply.timer = null;
    note.textContent = "No private reply arrived. Reconnect by closing and reopening the cockpit, then check Status before repeating any action.";
  }, REPLY_TIMEOUT_MS)};
  note.textContent = sent ? "Checking…" : "Not connected. Reopen after the gateway reconnects.";
}
function askBrief() { socket.send({type: "backup.request", action: "summary"}); }
function closeDesk() { brief = null; hide(); askBrief(); }
function hide() {
  stopInterview();
  stopWaiting();
  open = dirty = false;
  view = draft = draftGoals = choices = null;
  page = after = null;
  note = el("p", "", "br-note");
  note.setAttribute("role", "status");
  const started = brief?.checked;
  const box = card(HEADLINES[brief?.stage] || (brief?.needsReview ? "The backup needs your review" : "Encrypted backups you can restore"),
    started || brief?.stage === "busy" ? brief.next : "Keeps encrypted copies of the folders, databases and phone exports you choose, and restores one to prove it works.");
  if (started) {
    box.append(el("p", `Last checked ${date(brief.checked)}`),
      el("p", brief.lastAutomatic ? `Last automatic backup ${date(brief.lastAutomatic)}` : brief.automatic ? "No automatic backup yet" : "Automatic backup is off"));
  }
  if (brief?.stage !== "busy") {
    const list = el("dl", "", "br-facts");
    for (const [name, text] of facts(brief?.plan)) list.append(el("dt", name), el("dd", text));
    box.append(list);
  }
  if (!started && brief?.stage !== "busy")
    box.append(el("p", "No rush: nothing is copied or changed until you start, and the add-on can stay on meanwhile. Close this and come back to it whenever suits you."));
  box.append(button("Open privately", () => { open = true; send("status", {}, "Status"); }, "br-main"),
    el("small", "The names of your devices and data show only once it is open. Open it when no one else can see this screen."), note);
  root.replaceChildren(box);
}
function nav(name) {
  return button(name, () => render(name), name === page ? "br-current" : "");
}
function field(row, key, [title, ...options], transient = false, labels = {}) {
  const wrap = el("label", "", "br-field");
  wrap.append(el("span", title));
  function update(value) { row[key] = value; if (!transient) dirty = true; }
  {
    const numeric = typeof options[0] === "number";
    const node = el(numeric ? "input" : "select");
    if (numeric) {
      node.type = "number";
      [node.min, node.max] = options;
      node.placeholder = `${node.min}–${node.max}`;
    } else {
      for (const item of ["", ...options]) {
        const opt = el("option", labels[item] || item || "Choose…");
        opt.value = item;
        node.append(opt);
      }
    }
    node.value = row[key] ?? "";
    node.oninput = () => {
      update(numeric && node.value ? Number(node.value) : node.value);
      if (key === "offsiteHours" && !node.value) delete row.offsiteHours;
      if (key === "second") {
        if (node.value !== "rotation") delete row.offsiteHours;
        render("Storage");
      }
    };
    wrap.append(node);
  }
  return wrap;
}
function fields(row, spec) {
  const group = el("div", "", "br-grid");
  for (const [key, choices] of Object.entries(spec)) group.append(field(row, key, choices));
  return group;
}

const FILE_OPTIONS = {
  docs: "Documents on this computer", photos: "Photos and videos on this computer", phone: "Photos and videos on my phone",
};
const COPY_OPTIONS = {none: "No copy", sync: "Files synced elsewhere", snapshots: "Older versions saved",
  untested: "An untested backup", restored: "I’ve restored from a backup"};
function stopInterview() {
  clearTimeout(interview?.timer);
  interview = null;
}
function startInterview() {
  if (!open || document.hidden || page !== "Status" || interview || !view || dirty || view.answers) return;
  stopWaiting();
  interview = {facts: {files: [], existing: ""}};
  renderInterview();
}
function askInterview() {
  const current = interview;
  const requestId = current.requestId = ++requestNumber;
  renderInterview(null);
  const sent = socket.send({type: "backup.request", action: "interview", requestId,
    facts: {...current.facts, files: [...current.facts.files]}});
  if (!sent) return finishInterview({requestId});
  current.timer = setTimeout(() => finishInterview({requestId}), 10000);
}
function finishInterview(data) {
  if (!interview || document.hidden || data.requestId !== interview.requestId) return;
  clearTimeout(interview.timer);
  interview.requestId = null;
  renderInterview(data.turn || {});
}
function useInterviewDraft(facts, drive) {
  if (view.answers || dirty) return;
  const local = facts.files.some(id => id !== "phone");
  const devices = local ? [{kind: "computer", seen: "here"}] : [];
  if (facts.files.includes("phone")) devices.push({kind: "phone"});
  const sets = facts.files.map(id => ({device: id === "phone" ? devices.length : 1,
    kind: id === "docs" ? "papers" : "photos", method: id === "phone" ? "export" : "files"}));
  draft = {devices, sets, target: "local", second: drive === "two-offsite" ? "rotation" : "none",
    privacy: "self", existing: facts.existing};
  draftGoals = interview.goals;
  dirty = true;
  render("Devices");
  note.textContent = "Unsaved draft. Complete Devices, Data, Storage and Access. Press Review plan twice in Access to save it and see the risks.";
}
function renderInterview(turn) {
  const current = interview, {facts} = current;
  const bar = el("nav", "", "br-flex");
  const box = card("Guided planning · no AI", "Only choices go to the private desk. No paths or passwords; nothing is saved here.");
  const title = el("h3");
  title.tabIndex = -1;
  const frame = note = el("p", "", "br-note");
  note.setAttribute("role", "status");
  const actions = el("div", "", "br-flex");
  function action(label, fn, cls) {
    return button(label, () => {
      if (open && !document.hidden && interview === current && note === frame) fn();
    }, cls);
  }
  bar.append(action("Cancel planning", () => render("Status")), action("Hide", closeDesk));
  box.append(title, note);
  if (turn === undefined) {
    title.textContent = "What do you want to back up? Choose all that apply.";
    for (const [id, label] of Object.entries(FILE_OPTIONS)) {
      const option = action(label, () => {
        facts.files = facts.files.includes(id) ? facts.files.filter(key => key !== id) : [...facts.files, id];
        mark();
      });
      function mark() {
        const selected = facts.files.includes(id);
        option.setAttribute("aria-pressed", String(selected));
        option.className = selected ? "br-current" : "";
      }
      mark();
      actions.append(option);
    }
    box.append(actions, field(facts, "existing", ["Existing copies", ...Object.keys(COPY_OPTIONS)], true, COPY_OPTIONS));
    box.append(action("Start interview", () => {
      if (facts.files.length && facts.existing) askInterview();
      else note.textContent = "Choose at least one type of file and say whether you have a copy.";
    }, "br-main"));
  } else if (!turn) {
    title.textContent = "Checking your choices…";
  } else if (!turn.topic) {
    title.textContent = "The next question did not arrive";
    actions.append(action("Retry", askInterview));
  } else {
    title.textContent = turn.title;
    if (turn.topic === "proposal") {
      const selected = facts.files.map(key => FILE_OPTIONS[key]);
      box.append(el("p", turn.first), card("You said", [...selected, COPY_OPTIONS[facts.existing], ...turn.assumptions].join(" · ")));
      for (const text of turn.notes) box.append(el("p", text));
      if (turn.drive !== "zero") actions.append(action("Continue with this draft", () => useInterviewDraft(facts, turn.drive), "br-main"));
    } else {
      for (const [code, text] of Object.entries(turn.choices)) actions.append(action(text, () => {
        facts[turn.topic] = code;
        if (turn.topic === "loss" || turn.topic === "restore") (current.goals ??= {})[turn.topic] = text;
        askInterview();
      }));
    }
    actions.append(action("Change answers", () => {
      interview = {facts: {files: facts.files, existing: facts.existing}};
      renderInterview();
    }));
  }
  if (turn !== undefined) box.append(actions);
  root.replaceChildren(bar, box);
  title.focus?.();
}

function inventory(devices) {
  const key = devices ? "devices" : "sets", rows = draft[key], title = devices ? "Device" : "Set";
  root.append(el("p", devices ? "Choose iPhone/iPad or Android where known. Include absent devices and other owners with permission. Check photos, local files, contacts, messages and authenticator access separately." :
    "One set per handoff. Files = curated folder; SQLite = one database; export = fresh app or device export. Manual and rebuild leave a gap."));
  if (!devices) root.append(el("p", draft.devices.map((d,i) => `${i+1} · ${d.kind || "?"}`).join(" / ")));
  rows.forEach((row, i) => {
    const box = card(`${title} ${i+1}`);
    box.append(fields(row, view.schema[key]));
    if (i === rows.length-1 && i > 0) box.append(button("Remove last", () => {
      if (devices && draft.sets.some(s => s.device === i+1)) { note.textContent = "Reassign this device’s sets first."; return; }
      rows.pop(); dirty = true; render(page);
    }));
    root.append(box);
  });
  root.append(button(`Add ${title.toLowerCase()}`, () => { rows.push({}); dirty = true; render(page); }), nav(devices ? "Data" : "Storage"));
}
function storageSpec() {
  const schema = view.schema;
  return draft.second === "rotation" ? {...schema.resources, ...schema.rotation} : schema.resources;
}
function review() {
  const schema = view.schema;
  const sections = [
    ...draft.devices.map((d,i) => ["Devices", `Device ${i+1}`, d, schema.devices]),
    ...draft.sets.map((s,i) => ["Data", `Set ${i+1}`, s, schema.sets]),
    ["Storage", "Storage", draft, storageSpec()], ["Access", "Access", draft, schema.access],
  ];
  for (const [section, title, row, spec] of sections) {
    for (const [key, [question, low, high]] of Object.entries(spec)) {
      const value = row[key];
      if (key === "offsiteHours" && value == null) continue;
      const valid = typeof low === "number" ? Number.isInteger(value) && value >= low && value <= high : value?.length;
      if (!valid) {
        render(section);
        note.textContent = `${title} · Choose a valid answer: ${question}`;
        note.scrollIntoView?.({block: "nearest"});
        return;
      }
    }
  }
  send("plan", {answers: draft}, "Risks");
}
function warnDraft() { note.textContent = "Review the edited interview in Access first, or hide to discard changes."; }
function consequence(id) {
  if (id.startsWith("access-") || id === "private") return "lockout";
  if (id === "succession") return "succession";
  if (["online", "maintenance"].includes(id)) return "ransomware";
  if (["sync", "baseline", "existing-conflict"].includes(id)) return "deletion";
  if (["site", "remote-host", "rotation", "budget", "hardware", "space"].includes(id)) return "site";
  return "device";
}
function decisionGroups(plan) {
  const queue = [], counts = el("p", "", "br-note");
  counts.setAttribute("role", "status");
  const next = () => queue.find(item => !item.input.value) || queue.find(item => item.input.value === "defer");
  function jump() {
    const item = next();
    if (!item) { note.textContent = "All decisions answered. Check your choices before saving."; return; }
    item.input.focus?.();
    item.label.scrollIntoView?.({block: "center"});
  }
  function recount() {
    const outstanding = queue.filter(item => !item.input.value).length;
    const deferred = queue.filter(item => item.input.value === "defer").length;
    counts.textContent = `${outstanding} unanswered · ${deferred} deferred · ${queue.length - outstanding - deferred} accepted`;
    for (const {label, input} of queue) label.dataset.decision = input.value || "open";
  }
  function save() {
    if (queue.some(item => !item.input.value)) {
      note.textContent = "Choose accept or defer for every risk. Defer keeps the plan on hold.";
      jump();
      return;
    }
    send("decide", {choices}, "Status");
  }
  const overview = card("Your decisions", "Accept means you understand the remaining loss. Defer holds the whole plan. Changing decisions pauses automation; it never installs or starts anything.");
  overview.append(counts, button("Next decision", jump));
  root.append(overview);
  const groups = [
    ["device", "Lost device", `Planned: ${plan.required.length} automatic data set${plan.required.length === 1 ? "" : "s"}. Refresh exports by hand; test imports on a spare.`, "Data"],
    ["site", "Site loss", plan.copies === 1 ? "No independent offsite copy planned. Add a disk and allow time for rotation." :
      "A second destination is planned. Check its location yourself. A remote host costs more; a rotated disk needs regular trips.", "Storage"],
    ["deletion", "Accidental deletion", "Older snapshots can help after capture. Keep them separate from sync and allow space for history.", "Storage"],
    ["ransomware", "Ransomware", "Encryption alone cannot stop deletion. Disconnect a copy or have the server retain protected versions. This means more upkeep.", "Storage"],
    ["lockout", "Account access", "File backups cannot restore access by themselves. Test independent recovery offline. Keep the extra kit secure.", "Access"],
    ["succession", "If you cannot act", "A trusted helper needs instructions and permission. Balance access against privacy; rehearse together.", "Access"],
  ];
  for (const [key, title, action, section] of groups) {
    const box = card(title, action);
    if (plan.losses[key]) box.append(el("p", `Still exposed · ${plan.losses[key]}`));
    for (const [id, text] of Object.entries(plan.risks)) {
      if (consequence(id) !== key) continue;
      const label = field(choices, id, [text, "accept", "defer"], true);
      const input = label.children[1], update = input.oninput;
      input.oninput = () => { update(); recount(); };
      queue.push({label, input});
      box.append(label);
    }
    box.append(button(`Edit ${section}`, () => render(section)));
    root.append(box);
  }
  recount();
  root.append(arm("Save decisions", save, "br-main"));
}
function risks() {
  const plan = view.plan;
  if (dirty || !plan.losses) { root.append(card("Review required", "Finish the interview through Access first."), nav("Access")); return; }
  const top = card(`${plan.capacity} GiB per destination · ${plan.copies} ${plan.copies === 1 ? "copy" : "copies"}`,
    "Capacity check uses your hard limits plus 1 GiB. Keep space for growth. No automatic deletion.");
  top.append(el("p", goals(view)), arm("Suggest a drill locally", () => send("advice")),
    el("small", "Sends counts and loss window only to the local model. It can only pick a scenario."));
  root.append(top);
  for (const text of plan.blocks) root.append(el("p", text, "br-note"));
  decisionGroups(plan);
}
function date(seconds) { return new Date(seconds * 1000).toLocaleString(); }
function goals(data) {
  const {primaryHours, offsiteHours} = data.goals || data.plan.goals;
  return `Loss goals · primary ${primaryHours} h · ${offsiteHours ? `offsite ${offsiteHours} h` : "no offsite copy"}`;
}
function openGuide() {
  return button("Open local setup", () => dirty ? warnDraft() : send("launch"), "br-main");
}
function status() {
  const life = view.lifecycle;
  const box = life ? card(`Recovery · ${life.stage}`, view.approved || !view.answers ? life.next : "Review the decisions in Risks before setup.") : card("Review needed", "Refresh to check automation.");
  if (life) {
    box.append(el("p", `Plan ${view.approved ? "accepted" : "not approved"} · ${life.fresh ? "primary check current" : "no current primary check"}`),
      el("p", `${life.armed ? "Armed" : "Not armed"} · timer files ${life.installed ? "installed" : "not verified"} · timer ${life.timer}`),
      el("p", life.lastAutomatic ? `Last automatic primary backup ${date(life.lastAutomatic)}` : "No automatic backup recorded"));
  }
  if (view.approved) box.append(openGuide());
  if (!view.answers && !dirty) box.append(button("Guided planning", startInterview));
  if (view.answers) box.append(el("p", goals(view)), el("p", `Site loss · ${view.plan.losses.site}`));
  const proof = view.proof;
  if (proof.checked) {
    const verified = proof.verified.includes("primary");
    box.append(el("p", `Primary · captured ${date(proof.captured)} · ${verified ? "restored and compared" : "metadata only"}`));
    for (const [destination, id] of Object.entries(view.lastRestored || {})) {
      box.append(el("p", `Last restore check · ${destination} · ${id.slice(0,12)}`));
    }
    if (proof.full) box.append(el("p", `Last full check ${date(proof.full)}`));
    for (const [id, count] of Object.entries(proof.sets)) box.append(el("p", `Set ${id} · ${count} ${count === 1 ? "file" : "files"} captured`));
    for (const [id, row] of Object.entries(view.coverage || {})) {
      box.append(card(`Set ${id} · ${row.missing ? "missing · last available" : "captured"}`,
        `Data as of ${date(row.effective)} · due ${date(row.due)} · ${row.restored ? "restore checked" : "metadata only"} · ${row.snapshot.slice(0,12)}`));
    }
    const second = view.secondary;
    if (second?.checked) {
      const copy = second.clockInvalid ? card("Second copy · Check clock", "Future timestamps. Age and deadline unknown.") :
        second.due == null ? card("Second copy · freshness unknown", "Refresh before relying on the due date.") :
        card(`Second copy · data ${second.ageHours} h old`, `Captured ${date(second.captured)} · ${second.overdue ? "overdue since" : "due"} ${date(second.due)}`);
      for (const [id, at] of Object.entries(second.exports || {})) copy.append(el("p", `Set ${id} · oldest export ${date(at)}`));
      copy.append(el("p", `${second.restored ? "Restored and compared" : "Checked metadata only"} · last full check ${date(second.full)}`));
      for (const [id, count] of Object.entries(second.sets)) copy.append(el("p", `Set ${id} · ${count} ${count === 1 ? "file" : "files"} at capture`));
      for (const id of second.missing || []) {
        const row = second.coverage?.[id];
        const previous = row ? `Use the older snapshot from ${date(row.effective)} · ${row.snapshot.slice(0,12)} · ${row.restored ? "restore checked" : "metadata only"}` : "No earlier coverage recorded.";
        copy.append(el("p", `Set ${id} · missing from second copy. ${previous}`));
      }
      if (view.answers.second === "rotation") copy.append(el("p", "Primary runs continue while this disk is away. Reconnect, choose Review rotation refresh in local setup, then return it offsite."));
      box.append(copy);
    }
    for (const [id, at] of Object.entries(proof.exports || {})) box.append(el("p", `Set ${id} · handoff date ${date(at)}`));
    for (const [key, at] of Object.entries(view.evidence)) box.append(el("p", `${key} · ${date(at)}`));
    const ticket = view.evidenceTicket;
    if (ticket && second?.checked) box.append(arm("I checked this copy is offsite", () => send("away", {proof: ticket})));
    if (ticket) box.append(arm("I tested recovery and app imports", () => send("drill", {proof: ticket})));
  }
  const help = {
    "automation-interrupted": "Backups stopped after changes. Review, verify and restart in setup or pause to dismiss.",
    "review-legacy-timer": "Retire the old recovery timer before using this version. See offline help.",
    "partial": "Incomplete coverage · reconnect missing sources and refresh exports. Use older snapshots for missing sets.",
    "second-retry-held": "Second check failed repeatedly. Check the server before the next primary generation.",
    "retry-held": "Retries stopped. Check storage and credentials. Pause and verify again in setup.",
    "verification-pending": "A snapshot may exist but is not proven. Keep storage connected for the next check.",
    "drift": "Check the original destination, mount and permissions. Reconnect the approved disk for automatic retry.",
    "export-stale": "Refresh the complete export. Use setup to confirm newly transferred files with old dates.",
    "capacity": "Check free space on the backup disk and this computer. Do not delete the last good copy.",
    "owner-drill-due": "Try an independent restore, then record it above.",
  };
  for (const alert of view.alerts) box.append(el("p", help[alert] || alert.replaceAll("-", " "), "br-note"));
  if (view.scheduled || view.alerts.includes("automation-interrupted")) box.append(arm("Pause automation", () => send("pause")));
  root.append(box, nav(view.approved ? "Runbook" : view.answers ? "Risks" : "Devices"));
}
function render(name) {
  stopInterview();
  page = name;
  const bar = el("nav", "", "br-flex");
  bar.append(...pages.map(nav), button("Refresh", () => dirty ? warnDraft() : send("status")), button("Hide", closeDesk));
  note = el("p", "", "br-note");
  note.setAttribute("role", "status");
  root.replaceChildren(bar, note);
  if (page === "Status") status();
  if (page === "Devices" || page === "Data") inventory(page === "Devices");
  if (page === "Storage") {
    if (draftGoals) root.append(card("From guided planning",
      `Work you could lose: ${draftGoals.loss}. Time to get files back: ${draftGoals.restore}. Enter exact hours below.`));
    root.append(fields(draft, storageSpec()), nav("Access"));
  }
  if (page === "Access") root.append(card("Private recovery", "Never enter secrets. Keep credentials outside handoffs."),
    fields(draft, view.schema.access),
    el("p", "Saving changes interrupts automation until you approve, verify and restart. An unchanged plan keeps running."),
    arm("Review plan", review, "br-main"));
  if (page === "Risks") risks();
  if (page === "Runbook") {
    root.append(card("1 · Prepare privately", `Required sets: ${view.plan.required?.join(", ") || "not selected"}. Attach your disks and prepare exports. Open setup on the owner desktop to choose folders, protect passwords and check free space.`));
    root.append(view.approved ? openGuide() : nav("Risks"));
    root.append(card("2 · Verify", "Approve the exact backup in the desktop window. Review the restore result and save the private kit away from this device. Test app imports independently."),
      card("3 · Keep checking", "Allow automatic backups separately. Wait for a recorded automatic backup. Closing the cockpit does not stop the timer. Switching off the addon stops its units; Pause revokes consent. Open ? for offline recovery."));
  }
}
socket.on("backup.read", data => {
  if (data.summary) {
    brief = data;
    if (!open) hide();
    return;
  }
  if (!open) return;
  if (data.requestId == null) {
    const waiting = pendingReply || (interview?.requestId != null ? interview : null);
    if (waiting) {
      clearTimeout(waiting.timer);
      waiting.timer = null; // Keep the request ID: its matching reply can still arrive.
      note.textContent = "The gateway reply could not be matched. Reconnect by closing and reopening the cockpit. " +
        "If this keeps happening, update the box. Check Status before repeating any action.";
    }
    return;
  }
  if (interview?.requestId != null && data.requestId === interview.requestId) { finishInterview(data); return; }
  if (data.requestId !== pendingReply?.id) return;
  stopWaiting();
  if (data.launch) { note.textContent = data.launch; return; }
  if (data.error || data.advice) { note.textContent = data.error || `${data.scenario} · ${data.advice}`; return; }
  view = data;
  draft = JSON.parse(JSON.stringify(view.answers || {devices: [{}], sets: [{device: 1}]}));
  draftGoals = null;
  choices = {...view.choices}; dirty = false;
  render(after || "Status");
});
document.addEventListener("pronis:layout", ({detail}) => {
  // showPage emits after placing the grid. A reflow can hide all panels briefly,
  // and a layout document without a current page does not report visibility.
  if (open && detail?.current && root.closest("section[data-surface]")?.hidden === true) closeDesk();
});
document.addEventListener("visibilitychange", () => { if (document.hidden) hide(); else if (!open) askBrief(); });
socket.onOpen(() => { hide(); askBrief(); });
hide();