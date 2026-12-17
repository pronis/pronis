// One private socket reply. Nothing in page storage, logs, clipboard or generated markup.
const root = document.getElementById("backup-desk");
const socket = window.pronisSeam.socket;
const pages = ["Status", "Clues", "Devices", "Data", "Storage", "Access", "Risks", "Runbook"];
let open = false, view, draft, choices, dirty, page, after, note;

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
function send(action, extra = {}, next = page) {
  after = next;
  const sent = socket.send({type: "backup.request", action, revision: view?.revision, ...extra});
  note.textContent = sent ? "Checking…" : "Not connected. Reopen after the gateway reconnects.";
}
function hide(message = "Only open on a private screen. Hide before sharing.") {
  open = false;
  view = draft = choices = null;
  note = el("p", "", "br-note");
  const box = card("Recovery desk", message);
  box.append(button("Open privately", () => { open = true; send("status", {}, "Status"); }, "br-main"), note);
  root.replaceChildren(box);
}
function nav(name) {
  return button(name, () => render(name), name === page ? "br-current" : "");
}
function check(label, on, change) {
  const wrap = el("label", "", "br-option"), input = el("input");
  input.type = "checkbox";
  input.checked = on;
  input.onchange = () => change(input.checked);
  wrap.append(input, el("span", label));
  return wrap;
}
const labels = {
  software: "software · self-custody app", hardware: "hardware · physical signing device",
  multisig: "multisig · shared signing", exchange: "exchange · provider holds funds",
  account: "critical account · email or password manager", disk: "one usable disk",
  "two-disks": "two independent disks", "remote-space": "paired offsite storage",
};
function field(row, key, [title, ...options], decision = false) {
  const many = ["wallets", "gear"].includes(key);
  const wrap = el(many ? "fieldset" : "label", "", "br-field");
  wrap.append(el(many ? "legend" : "span", title));
  function update(value) { row[key] = value; if (!decision) dirty = true; }
  if (many) {
    const group = el("div", "", "br-flex");
    for (const item of options) group.append(check(labels[item] || item, row[key]?.includes(item), on => {
      const previous = row[key] || [];
      const exclusive = v => v === "none" || v === "skip";
      const selected = on ? (exclusive(item) ? [item] : [...previous.filter(v => !exclusive(v)), item]) : previous.filter(v => v !== item);
      update(selected);
      if (key === "wallets") {
        draft.checks = Object.fromEntries(Object.entries(draft.checks).filter(([k]) => selected.includes(k)));
      }
      render(page);
    }));
    wrap.append(group);
  } else {
    const numeric = typeof options[0] === "number";
    const node = el(numeric ? "input" : "select");
    if (numeric) {
      node.type = "number";
      [node.min, node.max] = options;
      node.placeholder = `${node.min}–${node.max}`;
    } else {
      for (const item of ["", ...options]) {
        const opt = el("option", item || "Choose…");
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
function hints() {
  const box = card("Unverified clues", "No permission implied. Match device numbers yourself. Similar devices can appear twice.");
  view.hints.forEach((v, i) => box.append(el("p", `${i+1} · ${v.source} / ${v.kind}${v.tool ? ` · ${v.tool}` : ""}${v.free == null ? "" : ` · ${v.free} GiB free`}${v.online == null ? "" : v.online ? " · online" : " · offline"}`)));
  return box;
}
function clues() {
  const box = card("Read once", "Optional. No scan. Use document in the owner terminal to select one Markdown file, or save an excerpt in backup/brief.md under private state. No secrets. Only categories survive.");
  const consent = new Set();
  for (const [key, label] of [["brief", "Read brief.md (64 KiB max)"], ["folders", "Check for Pictures, Documents and Videos"], ["storage", "Check free space on the home volume"],
    ["arrangements", "Check for known backup configuration folders only"],
    ["peers", "Read existing Tailscale peer status, including offline nodes"]]) {
    box.append(check(label, false, on => on ? consent.add(key) : consent.delete(key)));
  }
  box.append(el("p", "Replacing clues clears matches, approvals and automation. Select none to clear hints."),
    arm("Replace clues", () => dirty ? warnDraft() : send("clues", {consent: [...consent]})));
  root.append(box, hints(), nav("Devices"));
}
function inventory(devices) {
  const key = devices ? "devices" : "sets", rows = draft[key], title = devices ? "Device" : "Set";
  if (devices && view.hints.length) root.append(hints());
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
  root.append(button(`Add ${title.toLowerCase()}`, () => { rows.push(devices ? {clue: 0} : {}); dirty = true; render(page); }), nav(devices ? "Data" : "Storage"));
}
function readiness() {
  return Object.fromEntries(Object.entries(view.schema.checks).filter(([k]) => draft.wallets?.includes(k)));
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
    ["Access", "Private check", draft.checks, readiness()],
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
  const overview = card("Your decisions", "Accept means you understand the remaining loss. Defer holds the whole plan. Saving pauses automation; it never installs or starts anything.");
  overview.append(counts, button("Next decision", jump));
  root.append(overview);
  const groups = [
    ["device", "Lost device", `Planned: ${plan.required.length} automatic data set${plan.required.length === 1 ? "" : "s"}. Refresh exports by hand; test imports on a spare.`, "Data"],
    ["site", "Site loss", plan.copies === 1 ? "No independent offsite copy planned. Add a disk and allow time for rotation." :
      "A second destination is planned. Check its location yourself. A remote host costs more; a rotated disk needs regular trips.", "Storage"],
    ["deletion", "Accidental deletion", "Older snapshots can help after capture. Keep them separate from sync and allow space for history.", "Storage"],
    ["ransomware", "Ransomware", "Encryption alone cannot stop deletion. Disconnect a copy or have the server retain protected versions. This means more upkeep.", "Storage"],
    ["lockout", "Accounts and wallets", "File backups cannot restore access by themselves. Test independent recovery offline. Keep the extra kit secure.", "Access"],
    ["succession", "If you cannot act", "A trusted helper needs instructions and permission. Balance access against privacy; rehearse together.", "Access"],
  ];
  for (const [key, title, action, section] of groups) {
    const box = card(title, action);
    if (plan.losses[key]) box.append(el("p", `Still exposed · ${plan.losses[key]}`));
    if (key === "lockout") {
      for (const [kind, text] of Object.entries(plan.private)) box.append(el("p", `${kind} · ${text}`));
    }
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
    `About €${plan.estimate} up front + €${plan.monthly}/month. Planning estimates, not quotes. 30 days of changes + 25% margin, no automatic deletion.`);
  top.append(el("p", goals(view)), el("strong", "Suggested approach"), el("p", plan.recommendation));
  const alternatives = el("details");
  alternatives.append(el("summary", "Compare costs and alternatives"));
  plan.options.forEach(text => alternatives.append(el("p", text)));
  top.append(alternatives, arm("Suggest a drill locally", () => send("advice")),
    el("small", "Sends counts and loss window only to the local model. It can only pick a scenario."));
  root.append(top);
  for (const text of plan.blocks) root.append(el("p", text, "br-note"));
  decisionGroups(plan);
}
const date = seconds => new Date(seconds * 1000).toLocaleString();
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
  if (view.answers) box.append(el("p", goals(view)), el("p", `Site loss · ${view.plan.losses.site}`));
  const proof = view.proof;
  if (proof.checked) {
    const verified = proof.verified.includes("primary");
    box.append(el("p", `Primary · captured ${date(proof.captured)} · ${verified ? "restored and compared" : "metadata only"}`));
    if (proof.full) box.append(el("p", `Last full check ${date(proof.full)}`));
    for (const [id, count] of Object.entries(proof.sets)) box.append(el("p", `Set ${id} · ${count} ${count === 1 ? "file" : "files"} captured`));
    const second = view.secondary;
    if (second?.checked) {
      const copy = second.clockInvalid ? card("Second copy · Check clock", "Future timestamps. Age and deadline unknown.") :
        second.due == null ? card("Second copy · freshness unknown", "Refresh before relying on the due date.") :
        card(`Second copy · data ${second.ageHours} h old`, `Captured ${date(second.captured)} · ${second.overdue ? "overdue since" : "due"} ${date(second.due)}`);
      for (const [id, at] of Object.entries(second.exports || {})) copy.append(el("p", `Set ${id} · oldest export ${date(at)}`));
      copy.append(el("p", `${second.restored ? "Restored and compared" : "Checked metadata only"} · last full check ${date(second.full)}`));
      for (const [id, count] of Object.entries(second.sets)) copy.append(el("p", `Set ${id} · ${count} ${count === 1 ? "file" : "files"} at capture`));
      if (view.answers.second === "rotation") copy.append(el("p", "Primary runs continue while this disk is away. Reconnect, choose Review rotation refresh in local setup, then return it offsite."));
      box.append(copy);
    }
    for (const [id, at] of Object.entries(proof.exports || {})) box.append(el("p", `Set ${id} · oldest export file ${date(at)}`));
    for (const [key, at] of Object.entries(view.evidence)) box.append(el("p", `${key} · ${date(at)}`));
    const ticket = view.evidenceTicket;
    if (ticket && second?.checked) box.append(arm("I checked this copy is offsite", () => send("away", {proof: ticket})));
    if (ticket) box.append(arm("I tested recovery and app imports", () => send("drill", {proof: ticket})));
  }
  for (const alert of view.alerts) box.append(el("p", alert.replaceAll("-", " "), "br-note"));
  if (view.scheduled) box.append(arm("Pause automation", () => send("pause")));
  root.append(box, nav(view.approved ? "Runbook" : view.answers ? "Risks" : "Clues"));
}
function render(name) {
  page = name;
  const bar = el("nav", "", "br-flex");
  bar.append(...pages.map(nav), button("Refresh", () => dirty ? warnDraft() : send("status")), button("Hide", () => hide()));
  note = el("p", "", "br-note");
  note.setAttribute("role", "status");
  root.replaceChildren(bar, note);
  if (page === "Status") status();
  if (page === "Clues") clues();
  if (page === "Devices" || page === "Data") inventory(page === "Devices");
  if (page === "Storage") root.append(fields(draft, storageSpec()), nav("Access"));
  if (page === "Access") root.append(card("Private recovery", "Never enter secrets. No wallet files are sought. Keep them out of handoffs. Skip is a complete answer."),
    fields(draft, view.schema.access),
    fields(draft.checks, readiness()),
    el("p", "Review saves this interview locally and clears old approvals and automation."),
    arm("Review plan", review, "br-main"));
  if (page === "Risks") risks();
  if (page === "Runbook") {
    root.append(card("1 · Prepare privately", `Required sets: ${view.plan.required?.join(", ") || "not selected"}. Attach your disks and prepare exports. Open setup on the owner desktop to choose folders, protect passwords and check free space.`));
    root.append(view.approved ? openGuide() : nav("Risks"));
    root.append(card("2 · Verify", "Approve the exact backup in the desktop window. Review the restore result and save the private kit away from this device. Test app imports independently."),
      card("3 · Keep checking", "Installing files does not start the timer. Activation is a separate choice. Refresh Status after setup and wait for an automatic backup. The timer survives switching this panel off. Open ? for offline recovery and the optional terminal route."));
  }
}
socket.on("backup.read", data => {
  if (data.summary) {
    if (!open) hide(data.needsReview ? "Review needed. Open only on a private screen." : undefined);
    return;
  }
  if (!open) return;
  if (data.launch) { note.textContent = data.launch; return; }
  if (data.error || data.advice) { note.textContent = data.error || `${data.scenario} · ${data.advice}`; return; }
  view = data;
  draft = JSON.parse(JSON.stringify(view.answers || {devices: [{clue: 0}], sets: [{device: 1}], checks: {}}));
  choices = {...view.choices}; dirty = false;
  render(after || "Status");
});
document.addEventListener("visibilitychange", () => { if (document.hidden) hide(); });
socket.onOpen(() => { hide(); send("summary"); });
hide();
