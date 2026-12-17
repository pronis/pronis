// One private socket reply. Nothing in page storage, logs, clipboard or generated markup.
const root = document.getElementById("backup-desk");
const socket = window.pronisSeam.socket;
const inventoryPages = ["Devices", "Data", "Storage", "Access"];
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
let open = false, view, draft, choices, dirty, page, after, note;
let sequence = 0, pending, returnRead, decisionsDirty, returning = false;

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
  pending = ++sequence;
  const sent = socket.send({type: "backup.request", action, requestId: pending, revision: view?.revision, ...extra});
  if (!sent) pending = null;
  note.className = sent ? "br-info" : "br-note";
  note.textContent = sent ? "Checking…" : "Not connected. Reopen after the gateway reconnects.";
}
function closeDesk() { hide(); send("summary"); }
function hide(message = "") {
  stopAdvice();
  endSetup();
  open = returning = false;
  pending = null;
  page = view = draft = choices = household = deferredPlan = null;
  note = el("p", "", "br-note");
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
  box.append(button("Open privately", () => { open = true; send("status", {}, "Status"); }, "br-main"),
    el("small", "The names of your devices and data show only once it is open. Open it when no one else can see this screen."), note);
  if (message) note.textContent = message;
  root.replaceChildren(box);
}
function nav(name) {
  return button(name, () => {
    if (name === page) return;
    // Only a return read can be superseded by another on navigation.
    const canRefresh = !pending || pending === returnRead;
    render(name);
    if (canRefresh) checkReturn();
  }, name === page ? "br-current" : "");
}
// This draft exists only until Hide, disconnect or an acknowledged plan write.
let household, deferredPlan;
const categories = [
  ["docs", "Documents on this computer", "Letters, invoices and other files in your folders."],
  ["photos", "Photos and videos on this computer", "Pictures you’ve already saved here."],
  ["phone", "Photos and videos on my phone", "You’ll need to transfer them to a folder here first."],
];
const existingCopies = {none:"No copy", sync:"Files synced elsewhere", snapshots:"Older versions saved",
  untested:"An untested backup", restored:"I’ve restored from a backup"};
// Each rule-based turn stands alone; no discussion is saved.
let discussion;
function stopAdvice() {
  clearTimeout(discussion?.timer);
  discussion = pending = deferredPlan = null;
}
function startAdvice() {
  const files = categories.filter(([id]) => household[id]).map(([id]) => id);
  discussion = {facts:{files, existing:household.existing}};
  askAdvisor();
}
function askAdvisor() {
  const {facts} = discussion;
  adviceScreen(null);
  send("interview", {mode:"manual", facts:{...facts}});
  if (!pending) return adviceScreen({});
  const number = pending;
  discussion.timer = setTimeout(() => {
    if (pending === number && !deferredPlan) receive({requestId:number});
  }, 25000);
}
function adviceScreen(turn) {
  const current = discussion;
  clearTimeout(current.timer);
  const {facts} = current;
  const body = el("div", "", "br-interview"), head = el("div", "", "br-flex");
  const title = el("h3"), actions = el("div", "", "br-flex br-actions");
  title.tabIndex = -1;
  note = el("p", "", "br-note");
  note.setAttribute("role", "status");
  const frame = note;
  function action(label, fn, cls) {
    return button(label, () => {
      if (discussion === current && frame === note && visible()) fn();
    }, cls);
  }
  function leave() { stopAdvice(); interview("files"); }
  const status = el("span", "Guided planning · no AI", "br-info");
  head.append(status, button("Hide", closeDesk));
  body.append(head, title, note);
  if (!turn) {
    title.textContent = "Checking your choices…";
    actions.append(action("Stop advice", leave));
  } else if (!turn.topic) {
    title.textContent = "Advice didn’t arrive";
    note.textContent = "No plan was saved. You can still choose drives and plan directly.";
    actions.append(action("Back to files", leave));
  } else {
    title.textContent = turn.title;
    if (turn.topic === "proposal") {
      const files = categories.filter(([key]) => facts.files.includes(key)).map(([,label]) => label);
      body.append(el("p", turn.first, "br-info"), card("You said", [...files, existingCopies[facts.existing], ...turn.assumptions].join(" · ")));
      for (const text of turn.notes) body.append(el("p", text));
      body.append(card("What this desk can do", "Plan encrypted drive backups and test a restore. You choose the folders, confirm exact loss and recovery times, and approve each step. No service setup or purchases."));
      if (turn.drive !== "zero") {
        actions.append(action(`Plan with ${turn.drive === "two" ? "two drives" : "one drive"}`, () => {
          household.drive = turn.drive;
          stopAdvice();
          interview(household.phone ? "phone" : "drive");
        }, "br-main"));
      } else actions.append(action("Check drive needs", () => { stopAdvice(); interview("drive"); }, "br-main"));
    } else {
      if (current.last) body.append(el("p", `You said: ${current.last}`, "br-info"));
      const why = {
        upload:"Let’s follow a new picture from the camera to a place you can recover it from.",
        originals:"A thumbnail can look fine on screen even if the original isn’t here.",
        received:facts.upload === "nextcloud" ? "Nextcloud gets the files off the phone. That’s delivery, not a backup." : "Sync is not a backup. Check both ends of the transfer.",
        delay:"A missed upload can put your recovery goal out of reach, even with regular backups.",
        host:"A shared hub is optional. It can collect files while this computer sleeps.",
        upkeep:"A server takes regular maintenance. You can also back up folders directly.",
        budget:"Even a reused computer may cost more to run than a drive you connect occasionally.",
        drives:"A separate drive can survive a computer failure. Two folders on one disk can’t do that.",
        offsite:"Keeping both of your two drives together leaves both exposed to fire or theft.",
        loss:"Think about the last changes you couldn’t replace. Include time waiting for transfers.",
        restore:"Finding a spare, getting the keys and opening the files can take longer than copying them.",
      };
      body.append(el("p", why[turn.topic]));
      const answers = el("div", "", "br-replies");
      for (const [code, text] of Object.entries(turn.choices)) {
        answers.append(action(text, () => {
          facts[turn.topic] = code;
          current.last = text;
          askAdvisor();
        }));
      }
      body.append(answers);
    }
    actions.append(action("Change answers", () => { stopAdvice(); interview("copies"); }), action("Back to files", leave));
  }
  body.append(actions);
  root.replaceChildren(body);
  title.focus?.({preventScroll:true});
  head.scrollIntoView?.({block:"nearest"});
}

function duration(hours) {
  const days = hours % 24 === 0;
  const count = days ? hours / 24 : hours;
  return `${count} ${days ? "day" : "hour"}${count === 1 ? "" : "s"}`;
}
function interview(stage) {
  const h = household;
  page = "Planning";
  function route() {
    const rest = h.drive === "zero" ? ["advice"] : ["permission", "size", "time", "safety", "access", "summary"];
    return ["files", ...(h.phone ? ["phone"] : []), "drive", ...rest];
  }
  const local = h.docs || h.photos;
  const include = categories.filter(([id]) => id === "phone" ? h.transfer === "export" : h[id]);
  const two = h.drive === "two";
  const checks = [];
  const index = route().indexOf(stage);
  const body = el("div", "", "br-interview"), head = el("div", "", "br-flex");
  const title = el("h3"), hint = el("p"), form = el("fieldset"), foot = el("div", "", "br-flex br-actions");
  const names = {files:"Files", phone:"Phone", drive:"Storage", advice:"Drive advice", permission:"Permission",
    size:"Space", time:"Priorities", safety:"Existing copies", access:"Access", summary:"Review"};
  const progress = el("span", "", "br-info");
  progress.setAttribute("aria-current", "step");
  head.append(progress, button("Hide", closeDesk));
  title.id = "backup-question";
  title.tabIndex = -1;
  form.setAttribute("aria-labelledby", title.id);
  note = el("p", "", "br-note");
  note.setAttribute("role", "alert");
  const feedback = note;
  body.append(head, title, hint, form, note, foot);
  root.replaceChildren(body);
  function question(text, detail) {
    title.textContent = text;
    hint.textContent = detail;
  }
  function changed() {
    note.textContent = "";
    progress.textContent = stage === "files" ? "Planning · Files" : stage === "copies" ? "Planning · Current copies" :
      `Planning · ${names[stage]} · ${index + 1} of ${route().length}`;
    if (stage === "files") next.textContent = "Talk it through";
    if (stage === "drive") next.textContent = h.drive === "zero" ? "See what I need" : "Check access";
  }
  function options(rows, multiple = false) {
    for (const [key, name, detail] of rows) {
      const label = el("label", "", "br-option"), input = el("input"), text = el("span");
      input.type = multiple ? "checkbox" : "radio";
      input.name = `backup-${stage}`;
      input.dataset.field = key;
      input.checked = multiple ? !!h[key] : h[stage === "phone" ? "transfer" : stage] === key;
      input.oninput = () => {
        if (multiple) {
          h[key] = input.checked;
          if (key === "phone" && !input.checked) delete h.transfer;
        } else h[stage === "phone" ? "transfer" : stage] = key;
        changed();
      };
      text.append(el("strong", name), el("small", detail));
      label.append(input, text);
      form.append(label);
    }
  }
  // Only codes from the existing inventory schema are written, never the friendly labels.
  function ask(key, label, values) {
    const wrap = el("label", "", "br-field");
    const numeric = typeof values === "number";
    const node = el(numeric ? "input" : "select");
    node.dataset.field = key;
    if (numeric) {
      node.type = "number";
      node.min = 1; node.max = values;
      node.placeholder = `1–${values}`;
    } else {
      for (const [value, text] of Object.entries({"": "Choose…", ...values})) {
        const option = el("option", text);
        option.value = value;
        node.append(option);
      }
    }
    node.value = h[key] ?? "";
    node.oninput = () => {
      h[key] = numeric && node.value ? Number(node.value) : node.value;
      changed();
    };
    checks.push(() => {
      if (numeric ? Number.isInteger(h[key]) && h[key] >= 1 && h[key] <= values : !!values[h[key]]) return true;
      note.textContent = numeric ? `Enter a whole number from 1 to ${values}.` : "Choose an answer for each question.";
      node.focus?.();
      return false;
    });
    wrap.append(el("span", label), node);
    form.append(wrap);
  }
  function answers() {
    const devices = [];
    if (local) devices.push({kind:"computer", owner:h.computerOwner, seen:"here"});
    if (h.phone) devices.push({kind:"phone", owner:h.transfer === "later" ? "exclude" : h.phoneOwner, seen:h.seen});
    const sets = include.map(([id]) => ({device:id === "phone" ? devices.length : 1,
      kind:id === "docs" ? "papers" : "photos", method:id === "phone" ? "export" : "files",
      loss:h[id + "Loss"], gib:h[id + "Size"]}));
    return {devices, sets, target:"local", second:two ? "rotation" : "none", privacy:"self",
      ...(two ? {offsiteHours:h.offsiteDays * 24} : {}), rpo:h.rpo, rto:h.rto,
      existing:h.existing, absent:h.absent, fallback:h.fallback, kit:h.kit, contacts:h.contacts};
  }
  function advance(option) {
    if (page !== "Planning" || household !== h || note !== feedback || pending || !visible()) return;
    if (stage === "files" && !categories.some(([key]) => h[key])) note.textContent = "Choose at least one type of file to continue.";
    else if (stage === "files" && option !== "skip") interview("copies");
    else if (stage === "copies") {
      if (checks.every(check => check())) startAdvice();
    }
    else if (stage === "phone" && !h.transfer) note.textContent = "Choose how to handle your phone photos.";
    else if (stage === "phone" && h.transfer === "later" && !h.docs && !h.photos)
      note.textContent = "That leaves nothing to back up. Go back to add files or choose to transfer your photos.";
    else if (stage === "drive" && !h.drive) note.textContent = "Choose a drive option, even if you don’t have one yet.";
    else if (stage === "advice") interview("files");
    else if (stage === "summary") {
      send("plan", {answers: answers()}, "Risks");
      if (pending) {
        next.disabled = true;
        next.textContent = "Saving plan…";
        foot.replaceChildren(next);
        hint.textContent = "Saving only the plan. No backup or automatic schedule will start.";
        limit.textContent = "Hiding does not undo a submitted change.";
      }
    } else if (checks.every(check => check())) interview(route()[index + 1]);
  }
  const next = button("Choose where to keep a copy", () => advance(), "br-main");
  if (stage === "files") {
    question("What do you want to back up?", "Choose all that apply. You’ll pick the exact folders later in a private dialog.");
    options(categories, true);
    form.append(el("p", "Answer a few questions to compare your options. Already know what you need? Skip advice to plan a drive backup directly."));
  } else if (stage === "copies") {
    question("What already happens to these files?", "Keep your existing copies. Uploads and sync alone can spread a deletion.");
    ask("existing", "Which best describes them?", existingCopies);
    form.append(card("Guided planning", "Your answers shape the next questions. AI is disabled because private, on-device processing cannot be guaranteed. No answers go to a model."));
    foot.append(button("Back", () => interview("files")));
    next.textContent = "Continue planning";
  } else if (stage === "phone") {
    question("How will the photos get here?", "This backup can’t read your phone directly.");
    options([["export", "I’ll copy them to this computer", "Transfer new photos and videos to a separate folder before each backup."],
      ["later", "Leave phone photos out for now", "Anything only on your phone could be lost if it breaks."]]);
  } else if (stage === "drive") {
    question("Where can you keep a copy?", "Choose drives you control, separate from this computer. Use Advanced inventory for a server.");
    options([["one", "I have one external drive", "Fire or theft could take both the computer and the drive."],
      ["two", "I have two external drives", "Keep one away from home. Bring it back regularly to update it, then take it away again."],
      ["zero", "I don’t have a drive yet", "Show me what I’ll need before I buy one."]]);
  } else if (stage === "advice") {
    question("Before you buy a drive", "Until you make a backup, these files have no new protection.");
    if (h.transfer === "later") form.append(el("p", "Phone photos are left out.", "br-note"));
    form.append(card("Check the size of your folders", "Open their properties and add up the sizes, including any phone transfers. Leave extra room for growth and older versions."),
      card("Choose a separate external drive", "A second folder on this computer won’t help if it breaks. A second drive stored elsewhere also helps if you lose everything at home."));
    next.textContent = "Change files";
  } else if (stage === "permission") {
    question("Whose files are these?", "Only include files you’re allowed to copy. If you’re unsure, you can still plan, but setup must wait.");
    const owners = {mine:"Mine", permission:"I have permission", unknown:"I’m not sure"};
    if (local) ask("computerOwner", "Files on this computer", owners);
    if (h.transfer === "export") ask("phoneOwner", "Phone photos and videos", owners);
    if (h.phone) ask("seen", "Where is the phone now?", {here:"Here", away:"Somewhere else", offline:"Offline", lost:"Lost"});
    next.textContent = "Plan space";
  } else if (stage === "size") {
    question("How much space do your files need?", "Check each folder’s properties. Round up to whole GiB and allow for growth. If a folder exceeds its limit, it won’t be backed up.");
    for (const [id, label] of include) {
      form.append(el("strong", id === "phone" ? "Your phone transfer folder" : label));
      ask(id + "Size", "Size limit in GiB", view.schema.sets.gib[2]);
      ask(id + "Loss", "Could you recreate those files?", {unique:"No, they’re irreplaceable", rebuildable:"Yes, I could recreate them"});
    }
    next.textContent = "Choose priorities";
  } else if (stage === "time") {
    question("How much work could you afford to lose?", "These are goals, not a schedule or a guarantee. A day is 24 hours. Sleeping computers and old exports can leave gaps.");
    ask("rpo", "If this computer breaks, how many hours of changes could you lose?", view.schema.resources.rpo[2]);
    ask("rto", "How many hours can you wait to get back to work?", view.schema.resources.rto[2]);
    if (two) ask("offsiteDays", "If you lose everything at home, how many days of changes could you lose?", 365);
    next.textContent = "Check existing copies";
  } else if (stage === "safety") {
    question("What already protects your files?", "Keep your existing copies. Sync can repeat a deletion on every device.");
    ask("existing", "Which best describes your current protection?", existingCopies);
    ask("absent", "Have you also checked devices that aren’t here, removable drives and cloud accounts?", {checked:"Yes, I checked", unsure:"No or not sure"});
    next.textContent = "Plan recovery";
  } else if (stage === "access") {
    question("Can you get back in without this computer?", "Think about account passwords and recovery codes, not the new backup password you’ll create later. Never enter a secret here.");
    ask("fallback", "Can you reach what you need without this device or its accounts?", {offline:"Yes, independently offline", dependent:"I rely on them", unknown:"I’m not sure"});
    ask("kit", "Have you tried that independent access?", {tested:"Yes, I tested it", prepared:"Prepared but not tested", missing:"Not prepared"});
    ask("contacts", "Who can help if you’re unavailable?", {trusted:"A trusted person", nobody:"Nobody", undecided:"Not decided"});
    next.textContent = "Review my choices";
  } else if (stage === "summary") {
    question("Here’s what your plan would cover", "No backup has started. Check the plan before saving it on this computer.");
    const total = include.reduce((sum, [id]) => sum + h[id + "Size"], 1);
    for (const [id, label] of include) {
      const loss = h[id + "Loss"] === "unique" ? "irreplaceable" : "you can recreate these";
      form.append(el("p", `${id === "phone" ? "Phone transfer folder" : label} · ${h[id + "Size"]} GiB limit · ${loss}`));
    }
    if (h.transfer === "later") form.append(el("p", "Phone photos are left out. This backup won’t bring them back.", "br-note"));
    if (h.transfer === "export") form.append(el("p", "Transfer new photos before each backup. Pictures only on your phone won’t be included.", "br-note"));
    form.append(card(two ? "Two encrypted copies on separate drives" : "One encrypted copy on an external drive",
      `Allow at least ${total} GiB per drive, plus room for older versions. Only drives you control, not a provider.`));
    form.append(el("p", `Aim to lose no more than ${duration(h.rpo)} of work and get back to work within ${duration(h.rto)}.`));
    form.append(el("p", two ? `Bring the second drive back to update it at least every ${duration(h.offsiteDays * 24)}, then take it away again.` :
      "A fire or theft at home could take both the computer and this drive.", "br-note"));
    if (answers().devices.some(d => d.owner === "unknown")) form.append(el("p", "Setup must wait until you have permission to copy these files.", "br-note"));
    if (h.fallback !== "offline" || h.kit !== "tested") form.append(el("p", "Setup must wait until you test independent offline access. Try recovering your accounts without this computer.", "br-note"));
    if (h.contacts !== "trusted") form.append(el("p", "You have no confirmed helper if you can’t recover the files yourself."));
    if (h.absent !== "checked") form.append(el("p", "Check for files on other devices and in cloud accounts before relying on this plan."));
    if (h.existing !== "restored") form.append(el("p", h.existing === "sync" ? "Sync can spread deletions. Keep a separate copy." : "You don’t have a tested fallback yet. Keep any existing copies."));
    if (h.fallback === "offline" && h.kit === "tested") form.append(el("p", "You said you’ve tested independent offline access. You’ll still need to test the new backup password separately."));
    form.append(card("What happens next?", "Review each risk separately. Then choose a separate folder for each item and pick the drives privately. Keep an offline password copy and approve a backup and restore test. Automatic backups need separate approval."));
    next.textContent = "Save plan and review risks";
  }
  changed();
  if (index > 0) foot.append(button("Back", () => interview(route()[index - 1])));
  if (stage === "summary") foot.append(button("Change files", () => interview("files")));
  foot.append(next);
  if (stage === "files") foot.append(button("Skip advice", () => advance("skip")));
  const limit = el("p", "Planning only. No files copied or plan saved. Hide discards unsaved answers.");
  foot.append(button("Cancel planning", () => hide()));
  body.append(limit);
  if (stage === "files") body.append(button("Advanced inventory", () => render("Devices")));
  title.focus?.({preventScroll:true});
  head.scrollIntoView?.({block:"nearest"});
}
function planError() {
  interview("summary");
  root.append(button("Reload saved plan", () => send("status", {}, "Status")));
}
function field(row, key, [title, ...options], decision = false) {
  const wrap = el("label", "", "br-field");
  wrap.append(el("span", title));
  function update(value) {
    pending = null;
    row[key] = value;
    if (decision) decisionsDirty = true;
    else dirty = true;
  }
  {
    const numeric = typeof options[0] === "number";
    const node = el(numeric ? "input" : "select");
    if (numeric) {
      node.type = "number";
      [node.min, node.max] = options;
      node.placeholder = `${node.min}–${node.max}`;
    } else {
      for (const item of ["", ...options]) {
        const text = decision && item ? (item === "accept" ? "I understand and accept" : "Not yet · defer") : item;
        const opt = el("option", text || "Choose…");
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
function warnDraft() {
  note.className = "br-note";
  note.textContent = dirty ? "Review the edited interview in Access first, or hide to discard changes." :
    "Save your choices in Risks first, or hide to discard changes.";
}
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
      const source = /^(?:handoff|gap)-(\d+)$/.exec(id);
      const description = source ? `${sourceLabel(source[1])} · ${text}` : text;
      const label = field(choices, id, [description, "accept", "defer"], true);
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
function focusHeading(node) {
  node.setAttribute("role", "heading");
  node.setAttribute("aria-level", "3");
  node.tabIndex = -1;
  node.focus?.({preventScroll:true});
  node.scrollIntoView?.({block:"nearest"});
}
function risks() {
  const plan = view.plan;
  if (dirty || !plan.losses) { root.append(card("Review required", "Finish the interview through Access first."), nav("Access")); return; }
  const top = card(`${plan.capacity} GiB per destination · ${plan.copies} ${plan.copies === 1 ? "copy" : "copies"}`,
    "Capacity check uses your hard limits plus 1 GiB. Keep space for growth. No automatic deletion.");
  top.append(el("p", goals(view)), button("Practise site loss", () => {
    note.className = "br-info";
    note.textContent = `Retrieval drill · ${plan.losses.site} Assume the entire site is unavailable, including every device and key there. ` +
      "Retrieve an offsite copy and its separately held key, both from outside the site. " +
      "Without both, you cannot complete this drill. Restore on a clean spare elsewhere and check the files.";
  }));
  const heading = el("h3", "Review the risks");
  root.append(heading, top);
  if (plan.blocks.length) {
    root.append(card("Setup is on hold", "Edit your answers in Advanced inventory, then choose Review plan in Access. Accepting risks cannot remove these blocks."));
    for (const text of plan.blocks) root.append(el("p", text, "br-note"));
  } else if (!view.approved) {
    root.append(el("p", "Plan saved. No backup has started for this plan. Review the risks, then choose Save decisions.", "br-info"));
  }
  decisionGroups(plan);
  focusHeading(heading);
}
const date = seconds => new Date(seconds * 1000).toLocaleString();
function goals(data) {
  const {primaryHours, offsiteHours} = data.goals || data.plan.goals;
  return `Loss goals · primary ${primaryHours} h · ${offsiteHours ? `offsite ${offsiteHours} h` : "no offsite copy"}`;
}
// Only the current private page can advance. The backend owns all selected paths.
let flow;
function beginSetup() {
  if (dirty || decisionsDirty) return warnDraft();
  if (!open || pending || flow || !setupPage() || !visible()) return;
  returning = false;
  flow = {session: sequence + 1};
  page = "Setup";
  step("begin");
}
function endSetup() {
  if (!flow) return;
  const {session} = flow;
  clearTimeout(flow.timer);
  flow = null;
  pending = null;
  socket.send({type: "backup.request", action: "setup", requestId: ++sequence,
    revision: view.revision, session, step: "cancel"});
}
function leaveSetup(next = "Status") {
  if (!flow) return;
  endSetup();
  render(next);
  send("status");
}
function step(id) {
  const extra = {step: id};
  if (id !== "begin") extra.session = flow.session;
  if (id !== "begin" && id !== "poll") extra.turn = flow.turn;
  send("setup", extra);
  if (!pending) return hide("Disconnected. Reopen privately after reconnecting.");
  if (id !== "poll") setupScreen(null, "Checking this step…");
  const request = pending;
  flow.timer = setTimeout(() => {
    if (!flow || pending !== request) return;
    hide("Setup stopped responding. Open privately to check the latest saved result.");
  }, 30000);
}
function setupScreen(screen, message) {
  const current = flow;
  current.screen = screen;
  const bar = el("nav", "", "br-flex");
  bar.append(button("Cancel setup", () => leaveSetup()), button("Runbook", () => leaveSetup("Runbook")),
    button("Hide", closeDesk));
  note = el("p", message || screen?.notice || "", "br-info");
  note.setAttribute("role", "status");
  root.replaceChildren(bar, note);
  if (!screen) {
    root.append(el("p", "Keep storage connected. Cancelling won’t undo saved steps or stop a job already submitted."));
    return;
  }
  function control(id, label, cls) {
    const node = button(label, () => {
      if (current === flow && current.screen === screen && !pending && visible() && !node.disabled) step(id);
    }, cls);
    node.dataset.setup = id;
    return node;
  }
  const header = el("div", "", "br-step");
  const title = el("strong", screen.title);
  title.setAttribute("role", "heading");
  title.setAttribute("aria-level", "3");
  title.tabIndex = -1;
  if (screen.step) header.append(el("span", `Step ${screen.step} of 6`, "br-info"));
  header.append(title);
  root.append(header, el("p", screen.body));
  let group, box;
  for (const row of screen.rows) {
    if (group !== row.group) {
      group = row.group;
      box = card(group);
      root.append(box);
    }
    const line = el("div", "", "br-place"), description = el("div");
    description.append(el("b", row.title), el("p", row.detail));
    line.append(description);
    if (row.pick) {
      const pick = control(row.pick, row.selected ? "Change…" : "Choose…");
      pick.setAttribute("aria-label", `${pick.textContent} ${row.title} · ${row.detail}`);
      if (row.selected) description.append(el("span", "Selected privately", "br-info"));
      line.append(pick);
    }
    box.append(line);
  }
  for (const text of screen.notes) root.append(el("p", text));
  if (screen.buttons.some(b => b.local) || screen.rows.some(row => row.pick)) {
    root.append(el("p", "Use the private dialog on this desktop to choose or confirm. Check the exact paths there.", "br-info"));
  }
  const actions = el("div", "", "br-flex br-actions");
  for (const item of screen.buttons) {
    const node = control(item.id, item.label, item.primary ? "br-main" : "");
    node.disabled = item.disabled;
    actions.append(node);
  }
  root.append(actions);
  if (screen.step === 6) root.append(button("Return to Status", () => leaveSetup()));
  title.focus?.({preventScroll: true});
  bar.scrollIntoView?.({block: "nearest"});
}
function openGuide() {
  const box = card(view.title || "Backup & Recovery");
  if (!view.proof.checked) box.append(el("p", view.lifecycle?.stage === "prepared" ?
    "Locations saved. Check your offline passwords before the first backup." : "Plan accepted. Review your locations before the first backup."));
  box.append(el("p", "A private window keeps folder paths and passwords out of the cockpit. It needs GTK 4, libadwaita 1.7 or later and system Python bindings."),
    el("p", "GTK 3 only? Expand the separate desktop guide below and choose Open local setup instead."));
  const label = view.proof.checked ? "Manage backups" : view.lifecycle?.stage === "prepared" ? "Resume setup" : "Set up backups";
  box.append(button(label, beginSetup, "br-main"));
  const fallback = el("details");
  fallback.append(el("summary", "Prefer the separate desktop guide?"), button("Open local setup", () => {
    if (dirty || decisionsDirty) return warnDraft();
    const {theme, mode} = document.documentElement.dataset;
    send("launch", {theme: ["pronis", "synthwave", "cyberpunk"].includes(theme) ? theme : "default",
      mode: mode === "light" ? "light" : "dark"});
  }), el("p", "Return to Status to check the restore result and automatic backups."));
  box.append(fallback);
  return box;
}
const copyWarnings = {
  "second-clock-invalid": "Second copy: check the clock. Dates are unreliable.",
  "second-freshness-unknown": "Second copy: age unknown. Refresh before relying on it.",
  "second-full-check-due": "Second copy: full restore check due.",
  "full-check-due": "Primary copy: full restore check due.",
};
function sourceLabel(id) {
  const set = view.answers?.sets[Number(id) - 1];
  if (!set) return `Set ${id}`;
  const device = view.answers.devices[set.device - 1]?.kind;
  if (set.kind === "photos" && ["phone", "iphone", "android-phone"].includes(device)) return `Phone photos · Set ${id}`;
  const names = {papers:"Documents", photos:"Photos and videos", mail:"Mail", database:"Database"};
  return `${names[set.kind] || set.kind} · Set ${id}`;
}
function coverageScope(box) {
  const {answers, proof} = view;
  if (!answers) return;
  const included = Object.keys(proof.sets || {}).map(sourceLabel);
  if (included.length) box.append(el("p", `Captured files: ${included.join(", ")}.`));
  answers.devices.forEach(({kind, owner}, i) => {
    const device = `${kind[0].toUpperCase()}${kind.slice(1)} · Device ${i + 1}`;
    if (owner === "exclude") {
      box.append(el("p", `${device} is excluded. Files kept only there won’t be recovered.`, "br-note"));
    } else if (!answers.sets.some(row => row.device === i + 1)) {
      box.append(el("p", `${device} has no files in this plan.`, "br-note"));
    }
  });
  answers.sets.forEach(({method}, i) => {
    if (method === "manual" || method === "rebuild")
      box.append(el("p", `${sourceLabel(i + 1)} is outside this backup. Test its separate recovery.`, "br-note"));
  });
}
function warnings(box) {
  const rotation = view.answers?.second === "rotation";
  const help = {
    ...copyWarnings,
    "stale": "Your primary backup is past your goal or dated in the future. Check the clock, then make a fresh backup.",
    "primary-clock-invalid": "Check the clock. The dates on the primary copy aren’t reliable.",
    "second-overdue": view.secondary?.due == null ? "Update the second copy before relying on it. Its deadline is unknown." :
      rotation ? "Bring back the second drive and update it. It’s overdue." : "The second copy is overdue. Check the connection and update it.",
    "second-behind": "Newer files on the primary haven’t reached the second copy yet.",
    "second-partial": "The second copy is incomplete. Keep older copies for the missing files.",
    "offsite-unconfirmed": "Storage away from home is not confirmed. Check the copy before recording its location in Status.",
    "not-scheduled": "Automatic backups are off. Choose Manage backups to review them separately.",
    "automatic-backup-unseen": "No recent automatic backup confirmed. Keep the computer awake and check again.",
    "timer-unseen": "No recent automatic check recorded. Stay signed in and refresh Status.",
    "check-exceeds-recovery-goal": "Verification took longer than your recovery goal. Time a full rehearsal.",
    "capture-failed": "Some files couldn’t be read. Check access, folder limits and exports, then retry.",
    "repository-failed": "The backup storage check failed. Reconnect the original drive and check access.",
    "primary-integrity-or-restore-failed": "A primary check failed. Keep the other copy safe and check storage before retrying.",
    "second-copy-failed": "The second backup failed. Check that destination and repeat verification.",
    "second-refresh-failed": "The second copy didn’t update. Check it before relying on it.",
    "not-proven": "No restore test recorded yet. Opening setup does not start a backup.",
    "automation-interrupted": "Backups stopped after changes. Review, verify and restart in setup or pause to dismiss.",
    "review-legacy-timer": "Retire the old recovery timer before using this version. See offline help.",
    "partial": "Incomplete coverage · reconnect missing sources and refresh exports. Use older snapshots for missing sets.",
    "second-retry-held": "Second check failed repeatedly. Check the server before the next primary generation.",
    "retry-held": "Retries stopped. Check storage and credentials. Pause and verify again in setup.",
    "verification-pending": "A snapshot may exist but is not proven. Keep storage connected for the next check.",
    "drift": "Check the original destination, mount and permissions. Reconnect the approved disk for automatic retry.",
    "export-stale": "Refresh the complete export. Use setup to confirm newly transferred files with old dates.",
    "capacity": "Check free space on the backup disk and this computer. Do not delete the last good copy.",
    "owner-drill-due": "Try an independent restore, then record it in Status.",
  };
  for (const alert of view.alerts) box.append(el("p", help[alert] || alert.replaceAll("-", " "), "br-note"));
  const missing = new Set((view.proof.missing || []).map(String));
  for (const [id, row] of Object.entries(view.coverage || {})) if (row.missing) missing.add(id);
  for (const id of missing) {
    const row = view.coverage?.[id];
    const captured = row?.captured == null ? "" : ` captured ${date(row.captured)}`;
    const prior = row ? `Try the older backup${captured} · data as of ${date(row.effective)}.` : "No earlier copy recorded.";
    box.append(el("p", `${sourceLabel(id)} missing. ${prior}`, "br-note"));
  }
  for (const id of view.secondary?.missing || []) box.append(el("p", `${sourceLabel(id)} missing from the second copy.`, "br-note"));
}
function status() {
  const {proof, lifecycle:life, secondary:second} = view;
  const first = view.approved && !proof.checked && ["planned", "prepared"].includes(life?.stage);
  const verified = proof.verified?.includes("primary");
  const details = el("details");
  details.append(el("summary", "Technical details"));
  let box;
  if (!view.answers) box = card("Before you make a plan", "Check the warnings and recovery steps in Runbook. Keep your existing copies and passwords. Choose Guided planning when ready.");
  else if (first) box = openGuide();
  else if (!view.approved) box = card("Review needed", "Review the decisions in Risks before setup.");
  else if (!proof.checked) box = card("No restore test recorded", "Check the problem below before trying again.");
  else {
    const headline = view.alerts.includes("partial") ? "Some files are missing" :
      !verified ? "No restore comparison for the latest backup" :
      !life?.fresh || life.stage === "at risk" ? "Your backup needs attention" : "Captured files restored and compared";
    box = card(headline, `Primary · captured ${date(proof.captured)} · ${verified ? "restored and compared" : "metadata only"}`);
    if (!verified) box.append(el("p", "Test a restore of this backup before relying on it.", "br-note"));

    if (second?.checked) {
      const copy = second.clockInvalid ? card("Second copy · Check clock", "Future timestamps. Age and deadline unknown.") :
        second.due == null ? card("Second copy · freshness unknown", "Refresh before relying on the due date.") :
        card(`Second copy · data ${second.ageHours} h old`, `Captured ${date(second.captured)} · ${second.overdue ? "overdue since" : "due"} ${date(second.due)}`);
      copy.append(el("p", second.restored ? "Restored and compared" : "Checked metadata only"));
      if (view.answers.second === "rotation") copy.append(el("p", "Reconnect, choose Manage backups → Update the second disk, then return it offsite."));
      box.append(copy);
    }
  }
  if (proof.checked || view.scheduled) {
    box.append(el("p", life?.lastAutomatic ? `Last automatic primary backup ${date(life.lastAutomatic)}` : "No automatic backup recorded"));
    if (life && ["degraded", "awaiting activation", "awaiting first run", "paused", "at risk"].includes(life.stage))
      box.append(el("p", life.next, "br-note"));
  }
  coverageScope(box);
  warnings(box);
  if (view.answers && !view.approved) {
    for (const text of view.plan.blocks) box.append(el("p", text, "br-note"));
    box.append(button("Review risks", () => render("Risks"), "br-main"));
  }
  if (view.answers) box.append(button("How to recover files", () => render("Runbook")));
  if (proof.checked && view.approved) box.append(el("p", "Need instructions offline? Choose Manage backups → Continue → Create recovery card. Keep it separate from passwords."));
  if (view.approved && !first) box.append(openGuide());
  if (life && (proof.checked || view.scheduled)) {
    details.append(el("p", `Recovery · ${life.stage} · Plan ${view.approved ? "accepted" : "not approved"} · ${life.fresh ? "primary check current" : "no current primary check"}`),
      el("p", `${life.armed ? "Armed" : "Not armed"} · timer files ${life.installed ? "installed" : "not verified"} · timer ${life.timer}`));
  }
  if (view.answers) details.append(el("p", goals(view)), el("p", `Site loss · ${view.plan.losses.site}`));
  if (proof.checked) {
    for (const [destination, id] of Object.entries(view.lastRestored || {})) {
      details.append(el("p", `Last restore check · ${destination} · ${id.slice(0,12)}`));
    }
    if (proof.full) details.append(el("p", `Last full check ${date(proof.full)}`));
    for (const [id, count] of Object.entries(proof.sets)) details.append(el("p", `${sourceLabel(id)} · ${count} ${count === 1 ? "file" : "files"} captured`));
    for (const [id, row] of Object.entries(view.coverage || {})) {
      details.append(card(`Set ${id} · ${row.missing ? "missing · last available" : "captured"}`,
        `Data as of ${date(row.effective)} · due ${date(row.due)} · ${row.restored ? "restore checked" : "metadata only"} · ${row.snapshot.slice(0,12)}`));
    }
    if (second?.checked) {
      const copy = card("Second copy", `Last full check ${date(second.full)}`);
      for (const [id, at] of Object.entries(second.exports || {})) copy.append(el("p", `Set ${id} · oldest export ${date(at)}`));
      for (const [id, count] of Object.entries(second.sets)) copy.append(el("p", `Set ${id} · ${count} ${count === 1 ? "file" : "files"} at capture`));
      for (const id of second.missing || []) {
        const row = second.coverage?.[id];
        const previous = row ? `Use the older snapshot · data as of ${date(row.effective)} · ${row.snapshot.slice(0,12)} · ${row.restored ? "restore checked" : "metadata only"}` : "No earlier coverage recorded.";
        copy.append(el("p", `Set ${id} · missing from second copy. ${previous}`));
      }
      details.append(copy);
    }
    for (const [id, at] of Object.entries(proof.exports || {})) details.append(el("p", `Set ${id} · handoff date ${date(at)}`));
    for (const [key, at] of Object.entries(view.evidence)) box.append(el("p", `${key} · ${date(at)}`));
    const ticket = view.evidenceTicket;
    if (ticket && second?.checked) box.append(arm("I checked this copy is offsite", () => send("away", {proof: ticket})));
    if (ticket) box.append(arm("I tested recovery and app imports", () => send("drill", {proof: ticket})));
  }
  if (view.scheduled || view.alerts.includes("automation-interrupted")) box.append(arm("Pause automation", () => send("pause")));
  if (view.answers) box.append(details);
  root.append(box);
  focusHeading(box.children[0]);
}
function render(name) {
  pending = null; // A late reply cannot navigate away from a newer view.
  page = name;
  const bar = el("nav", "", "br-flex");
  const advanced = el("details");
  advanced.open = inventoryPages.includes(page);
  const tabs = el("div", "", "br-flex");
  tabs.append(...inventoryPages.map(nav));
  advanced.append(el("summary", "Advanced inventory"), tabs);
  bar.append(nav("Status"), nav("Risks"), nav("Runbook"),
    button("Refresh", () => dirty || decisionsDirty ? warnDraft() : send("status")), button("Hide", closeDesk), advanced);
  note = el("p", "", "br-note");
  note.setAttribute("role", "status");
  root.replaceChildren(bar, note);
  if (!view.answers) bar.append(button("Guided planning", () => {
    if (dirty || decisionsDirty) return warnDraft();
    if (!pending) interview("files");
  }));
  const progress = {
    running: "Setup process running. Continue in the private window.",
    requested: "Setup requested. Look for the private window on this desktop.",
    closed: "Setup closed. Check the latest result below.",
    failed: "Could not finish setup. Sign in locally. Check system Python bindings and GTK 3 or GTK 4 with libadwaita 1.7 or later.",
  };
  if (setupPage() && progress[view.setup]) {
    note.className = view.setup === "failed" ? "br-note" : "br-info";
    note.textContent = progress[view.setup];
  }
  if (page === "Status") status();
  if (page === "Devices" || page === "Data") inventory(page === "Devices");
  if (page === "Storage") root.append(fields(draft, storageSpec()), nav("Access"));
  if (page === "Access") root.append(card("Private recovery", "Never enter secrets. Keep credentials outside handoffs."),
    fields(draft, view.schema.access),
    el("p", "Saving changes interrupts automation until you approve, verify and restart. An unchanged plan keeps running."),
    arm("Review plan", review, "br-main"));
  if (page === "Risks") risks();
  if (page === "Runbook") {
    const proof = view.proof;
    if (proof.checked) root.append(card("Latest primary backup",
      `${date(proof.captured)} · ${proof.verified.includes("primary") ? "restored and compared" : "metadata only"}. See Status for coverage and automation.`));
    coverageScope(root);
    root.append(card("How to recover files", "Keep sync off. Get your separate password copy and recovery card. Choose a snapshot from before the loss and restore to a new empty folder. Never overwrite your working files."),
      el("p", "Open ? → Recover without this application for the offline steps. Check dates, open samples and test imports separately before switching over."));
    warnings(root);
    root.append(card("1 · Prepare privately", `Required sets: ${view.plan.required?.join(", ") || "not selected"}. Attach your disks and prepare exports on the owner desktop.`));
    root.append(view.approved ? openGuide() : nav("Risks"));
    root.append(card("2 · Verify", "Check the exact paths in each private dialog. Approve the backup and restore test separately from automatic backups. Keep the recovery card offline and test app imports independently."),
      card("3 · Keep checking", "Allow automatic backups separately. Wait for a recorded automatic backup. Closing the cockpit does not stop the timer. Switching off the addon stops its units; Pause revokes consent. Open ? for offline recovery."));
  }
}
// One foreground read on return from setup; never poll or reopen a hidden desk.
const setupPage = () => page === "Status" || page === "Runbook";
const visible = () => !document.hidden && root.getClientRects().length &&
  root.checkVisibility?.({visibilityProperty: true, opacityProperty: true}) !== false;
function reconcilePlan() {
  if (!deferredPlan || !visible()) return;
  const reply = deferredPlan;
  deferredPlan = null;
  if (open && page === "Planning" && pending === reply.number) receive(reply.data);
}
document.addEventListener("pronis:layout", reconcilePlan);
function checkReturn() {
  reconcilePlan();
  if (returning && open && !pending && !dirty && !decisionsDirty && setupPage() && visible()) {
    send("status");
    returnRead = pending;
  }
}
window.addEventListener("focus", checkReturn);
window.addEventListener("pagehide", () => hide());
if (window.ResizeObserver) {
  new window.ResizeObserver(() => {
    if (flow && !visible()) hide();
    else reconcilePlan();
  }).observe(root);
}
socket.on("backup.read", receive);
function receive(data) {
  if (!pending || deferredPlan) return;
  if (data?.requestId != null && data.requestId !== pending) return;
  // Layout changes can hide a submitted form without closing the private desk.
  // Keep the first correlated result, never replay the write or cache a legacy payload.
  if (open && page === "Planning" && !visible()) {
    deferredPlan = {number: pending, data: data?.requestId == null ? null : data};
    return;
  }
  if (discussion) {
    pending = null;
    adviceScreen(data?.requestId != null && data.turn || {});
    return;
  }
  if (data?.requestId == null) {
    // Old gateways cannot identify the request. Never display their payload.
    pending = null;
    returning = false;
    if (flow) { endSetup(); render("Status"); }
    if (page === "Planning" && visible()) planError();
    note.className = "br-note";
    note.textContent = "Backup versions may differ. Update the addon, restart the gateway and reload the cockpit.";
    return;
  }
  pending = null;
  if (data.summary) {
    brief = data;
    if (!open) hide();
    return;
  }
  if (!open || !visible()) {
    if (flow) hide();
    return;
  }
  if (flow) {
    clearTimeout(flow.timer);
    if (data.busy) {
      note.textContent = data.busy;
      const current = flow;
      current.timer = setTimeout(() => {
        if (flow !== current) return;
        if (!visible()) return hide();
        step("poll");
      }, 650);
    } else if (data.screen && data.turn) {
      flow.turn = data.turn;
      setupScreen(data.screen);
    } else {
      endSetup();
      render("Status");
      note.textContent = data.error || "Setup unavailable. Refresh to check the latest result.";
    }
    return;
  }
  if (data.launch) {
    returning = true;
    view.setup = data.setup;
    note.className = "br-info";
    note.textContent = (data.setup === "running" ? "Setup is already running. " : "Setup requested. ") + data.launch;
    return;
  }
  if (data.error) {
    note.className = "br-note";
    if (page === "Planning") planError();
    note.textContent = data.error;
    return;
  }
  returning = data.setup === "running";
  view = data;
  draft = JSON.parse(JSON.stringify(view.answers || {devices: [{}], sets: [{device: 1}]}));
  choices = {...view.choices}; dirty = decisionsDirty = false;
  const entering = !household || page === "Planning";
  household = view.answers ? null : household || {};
  // An upgrade can retire the interview while leaving earlier recovery obligations.
  if (!view.answers && entering && after === "Status" && view.alerts.every(id => id === "not-proven")) {
    interview("files");
  } else render(after || "Status");
}
document.addEventListener("visibilitychange", () => { if (document.hidden) hide(); else if (!open) send("summary"); });
document.addEventListener("pronis:link", event => {
  if (event.detail.status !== "live") hide("Disconnected. Reopen privately after reconnecting.");
});
hide();
socket.onOpen(() => { brief = null; hide(); send("summary"); });
