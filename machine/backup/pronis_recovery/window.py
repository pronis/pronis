"""Owner desktop pages. No socket, web view, model or command entry."""

import os
import subprocess
import threading
from pathlib import Path
from abc import ABC, abstractmethod
from dataclasses import replace
from datetime import datetime

from . import assistant, desk, policy, routes, worker
from .picker import Picker


def date(stamp):
    return datetime.fromtimestamp(stamp).strftime("%d %b %Y, %H:%M")


def duration(hours):
    count, unit = (hours // 24, "day") if hours % 24 == 0 else (hours, "hour")
    return f"{count} {unit}" + ("" if count == 1 else "s")


class Flow(ABC):
    @abstractmethod
    def page(self, title, body, *, step=0, icon=None, back=None): ...

    @abstractmethod
    def button(self, name, label, action, primary=False): ...

    @abstractmethod
    def row(self, group, item, name=None, callback=None): ...

    @abstractmethod
    def text(self, value): ...

    @abstractmethod
    def task(self, label, work, done): ...

    def document(self, value):
        self.text(value)

    def failed(self, error):
        self.page("Setup needs attention", explain(error), icon="dialog-warning-symbolic")
        self.text("Keep existing backups and passwords. Completed steps have not been undone.")
        if getattr(self, "paths", {}) and not self.saved:
            self.button("adjust", "Adjust locations", self.mapping, True)
            self.button("retry", "Recheck and resume", self.start)
        else:
            self.button("retry", "Recheck and resume", self.start, True)

    def locations(self, rows, choose=False):
        for name, row in rows.items():
            group = "What to protect" if name.isdigit() else "Where copies go"
            if choose:
                self.row(group, replace(row, path=self.paths.get(name, "")), name,
                         lambda path, key=name: self.paths.update({key: path}))
            else:
                self.row(group, row)

    def start(self):
        self.paths, self.saved = {}, False
        self.guide = assistant.Guide()
        self.plan()

    def plan(self):
        plan = self.guide.plan
        self.page("Your backup plan", f"Allow {plan['capacity']:,} GiB per destination. "
                  "Reviewing this plan won’t start a backup or turn on automatic copies.",
                  step=1, icon="document-save-symbolic")
        self.locations(self.guide.inputs)
        goals = plan["goals"]
        aim = f"Aim to keep the primary copy no more than {duration(goals['primaryHours'])} old"
        if goals["offsiteHours"]:
            self.text(f"{aim} and the offsite copy no more than {duration(goals['offsiteHours'])} old.")
        else:
            self.text(f"{aim}. No offsite copy is planned.")
        self.text("Use a private screen. Your paths and passwords stay out of the cockpit. "
                  "Closing setup does not cancel a backup or restore check already sent to the system.")
        self.button("accept-plan", "Continue", self.resume, True)

    def resume(self):
        self.task("Checking backup status", lambda: desk.request({"action": "status"}), self.route)

    def route(self, current):
        policy.require(current["approved"] and current["revision"] == self.guide.revision,
                       "The plan changed. Reopen from the cockpit.")
        if current["proof"]:
            self.result(current)
        elif current.get("attempt"):
            self.page("Interrupted verification", "Keep the original storage attached to retry the existing snapshot. "
                      "No successful restore has been recorded for it.", step=5, icon="dialog-warning-symbolic",
                      back=self.plan)
            self.button("retry-proof", "Review interrupted backup", self.offline, True)
            self.retry_options(current)
        elif not assistant.software():
            self.page("Install Restic", "Restic encrypts and checks your backups. Installing it needs a network "
                      "connection and system approval.", icon="system-software-install-symbolic", back=self.plan)
            self.row("On Fedora", assistant.Location("Signed system package", "Restic and its dependencies from your "
                                                      "configured repositories.", "package-x-generic-symbolic"))
            self.text("Authenticate only in the system dialog. On other systems ask an administrator to install "
                      "the distribution package, then check again.")
            self.button("install", "Request installation", lambda: self.task("Installing Restic",
                        lambda: self.guide.install(True), lambda _: self.resume()), True)
            self.button("retry", "Check again", self.resume)
        elif self.guide.saved() is not None:
            self.offline()
        else:
            self.mapping()

    def mapping(self):
        self.page("Choose locations", "Select prepared folders or a database file. For a phone, choose a fresh export. "
                  "Use a private folder on each disk or mounted server.", step=2, back=self.plan)
        self.locations(self.guide.inputs, choose=True)
        self.text("Leave out your home folder, passwords, wallets and live app folders. This check won’t change your disks.")
        self.button("inspect", "Check locations and space", self.inspect, True)

    def inspect(self):
        policy.require(self.paths.keys() == self.guide.inputs.keys(), "Choose a path for every row first.")
        spec = {"sources": {}}
        for key, path in self.paths.items():
            if key.isdigit():
                spec["sources"][key] = path
            else:
                spec[key] = path

        def review(proposal):
            self.page("Check your choices", "These locations passed the storage checks. Make sure each folder "
                      "is on the right disk.", step=3, back=self.mapping)
            self.locations(proposal["locations"])
            self.text("Save these paths privately and create any missing passwords on this computer. "
                      "No files will be overwritten and no backup will run yet.")
            self.button("save", "Save and prepare passwords", lambda: self.task("Preparing private files",
                        lambda: self.guide.save(spec, proposal["ticket"]), lambda _: self.offline()), True)

        self.task("Checking selected paths", lambda: self.guide.inspect(spec), review)

    def offline(self):
        self.saved = True
        self.task("Checking saved locations", lambda: self.guide.inspect(self.guide.saved()), self.keys)

    def keys(self, proposal):
        self.page("Keep passwords offline", "Without the password files you could lose every backup. "
                  "Keep a copy on a separate encrypted disk, away from sync and chat.",
                  step=4, icon="dialog-password-symbolic", back=self.plan)
        for name, row in proposal["locations"].items():
            if not name.isdigit():
                self.row("Your backups", row)
        names = "primary.key and second.key" if self.guide.plan["copies"] == 2 else "primary.key"
        self.password_files(assistant.Location(names, "Password files", "dialog-password-symbolic",
                                               path=str(desk.root())))
        self.button("copy-keys", "Copy passwords to another disk…", lambda: self.key_destination(proposal))
        self.text("Before continuing, retrieve every password from your offline copy without using this computer.")
        self.button("verify-keys", "I tested offline access", lambda: self.task(
            "Checking saved locations", lambda: self.prepare(proposal), self.review), True)

    def password_files(self, item):
        self.row("On this computer", item)

    def key_destination(self, proposal):
        selected = {}
        self.page("Copy passwords", "The files themselves are not encrypted. Use a separate encrypted disk, "
                  "never a backup destination. We can’t check the disk’s encryption.", step=4, back=self.offline)
        item = assistant.Location("Encrypted disk", "Private folder", "drive-removable-media-symbolic")
        self.row("Where to save", item, "key-disk", lambda path: selected.update(path=path))
        self.text("Creates a new private folder. You’ll still need to test access separately.")

        def copy():
            policy.require(selected, "Select a folder first.")
            self.task("Writing and checking the password copies",
                      lambda: self.guide.copy_keys(selected["path"], proposal["ticket"]), self.copied)

        self.button("export-keys", "Disk is encrypted • Copy files", copy, True)

    def copied(self, folder):
        self.page("Password files copied", "Safely eject the disk, reconnect it and check independent access "
                  "before you confirm. Store it separately from your backups.", step=4, icon="object-select-symbolic")
        self.row("Saved to", assistant.Location("Offline copies", "Keep this disk safe", "folder-symbolic", path=str(folder)))
        self.button("back", "Return to verification", self.offline, True)

    def prepare(self, proposal):
        self.guide.confirm_offline(proposal["ticket"], True)
        return self.guide.review()

    def review(self, review):
        if review.get("legacy"):
            self.page("Reconnect previous backups", "Retire the old recovery timer first. Only proceed if you "
                      "recognise the disks and have their passwords.", step=5, back=self.offline)
            self.locations(review["locations"])
            self.text("This checks the existing backup identities. You’ll still need a new restore test.")
            self.button("adopt", "Old timer retired • Check disks", lambda: self.task(
                        "Verifying storage", lambda: self.guide.adopt(review["ticket"], True), lambda _: self.resume()), True)
            return
        self.page("Back up and test recovery", "We’ll add encrypted copies, restore them to temporary storage "
                  "and compare the files. Keep disks connected. This can take hours.", step=5, back=self.offline)
        self.locations(review["locations"])
        self.handoffs(lambda: self.review(review))
        self.text("This creates any missing backup stores. Automatic backups need separate approval.")
        self.button("prove", "Back up and verify now", lambda: self.task("Backing up and checking restores",
                    lambda: self.guide.prove(review["ticket"], True), self.result), True)

    def handoffs(self, back):
        def confirm(number, row):
            path, marker = self.guide.export_review(number)
            self.page("Confirm a new export", "Only continue if you just made a complete export. "
                      "Old photo dates can stay. Never redate an old transfer.", back=back)
            self.row("Check this folder", replace(row, path=path))
            self.text("Records the transfer time and checksums, not a backup. Coverage changes after the next backup.")
            self.button("confirm-export", "I just exported these files", lambda: self.task(
                        "Checking export", lambda: self.guide.handoff(number, True, (path, marker)), lambda _: back()), True)

        for number in self.guide.exports:
            row = self.guide.inputs[number]
            self.button("handoff-" + number, f"New export with older files: {row.title}…",
                        lambda n=number, item=row: confirm(n, item))

    def result(self, view):
        life, proof = view["lifecycle"], view["proof"]
        stage = life["stage"]
        guidance = life["next"]
        if stage == "verified":
            guidance = ("The restore test passed. You can now choose whether to automate backups."
                        if view["arm"] else "Check the latest copies. A current restore test is required before automation.")
        self.page("Backup status", guidance, step=6, back=self.plan)
        alerts = view["alerts"]
        for name, record in (("primary", proof), ("second", view["secondary"])):
            if not record:
                continue
            verified = "primary" in record["verified"] if name == "primary" else record.get("restored")
            result = "restored and compared" if verified else "metadata only"
            detail = f"Checked {date(record['checked'])} · {result}"
            warnings = []
            if name == "primary" and "full-check-due" in alerts:
                warnings.append("Primary copy: full restore check due.")
            if name == "second":
                if "second-clock-invalid" in alerts:
                    warnings.append("Second copy: check the clock. Dates are unreliable.")
                if "second-freshness-unknown" in alerts:
                    warnings.append("Second copy: age unknown. Refresh before relying on it.")
                if not warnings and record.get("due"):
                    detail += f"\nOldest data: {date(record['effective'])} · Due {date(record['due'])}"
                if "second-full-check-due" in alerts:
                    warnings.append("Second copy: full restore check due.")
                if "second-behind" in alerts:
                    warnings.append("Contains an older primary backup.")
            item = self.guide.inputs[name]
            self.row("Latest checks", replace(item, detail="\n".join([detail, *warnings]),
                                              icon="dialog-warning-symbolic" if warnings else item.icon))
            missing = set(record.get("missing", []))
            if name == "primary":
                missing.update(k for k, row in view["coverage"].items() if row["missing"])
            for key in sorted(missing):
                row = self.guide.inputs[key]
                self.row("Missing or unavailable", replace(row, detail=f"{name.title()} copy · Check the card for older files."))
        last = life["lastAutomatic"]
        status = "Last automatic backup: " + date(last) if last else "No automatic backup recorded."
        state = stage.capitalize() if view["scheduled"] else ("Paused" if life["paused"] else "Not enabled")
        self.row("Automatic backups", assistant.Location(state, status, "alarm-symbolic"))
        notes = []
        action = next((text for code, text in worker.NOTICE_ACTIONS.items()
                       if code in alerts and code != "owner-drill-due"), None)
        if action:
            notes.append(action)
        if "offsite-unconfirmed" in alerts:
            notes.append("Confirm offsite storage in Status after moving the second copy.")
        notes.append("The recovery card is a guide. Practise restoring files and testing app imports regularly.")
        if "owner-drill-due" in alerts:
            notes.append("A practice restore is due.")
        notes.append("Return to Status in the cockpit to record your test.")
        self.text(" ".join(notes))
        self.button("kit", "Create recovery card", lambda: self.task("Preparing your private card",
                    self.guide.kit, self.show_kit), True)
        self.handoffs(self.resume)
        if view.get("refresh") and view["answers"]["second"] == "rotation":
            self.button("rotation", "Update the second disk…", lambda: self.rotation(view))
        if view["scheduled"]:
            self.button("refresh", "Refresh status", self.resume)
        else:
            if view["arm"]:
                self.button("automation", "Review automatic backups…", lambda: self.automation(view["arm"]))
            self.button("retry-proof", "Review another backup…", self.offline)
            self.retry_options(view)

    def retry_options(self, view):
        def explain_retry():
            self.page("Set aside this attempt?", "We will not delete any snapshots. Keep your older recovery card. "
                      "The next approved backup will capture current data rather than retry this check. "
                      "A damaged repository still needs independent attention.",
                      icon="dialog-warning-symbolic", back=self.resume)
            self.button("keep-history", "Set aside and keep history", lambda: self.task("Recording your choice",
                        lambda: self.guide.set_aside(view["attempt"]), lambda _: self.resume()), True)

        if view.get("attempt") and not view["scheduled"]:
            self.button("set-aside", "Cannot verify this generation?", explain_retry)

    def saved_locations(self, copies_only=False):
        spec = self.guide.saved()
        if not spec:
            raise policy.Refused("Check your saved locations before continuing.")
        self.display_locations(spec, copies_only)

    def display_locations(self, spec, copies_only):
        paths = {**spec["sources"], **spec}
        self.locations({name: replace(item, path=paths[name]) for name, item in self.guide.inputs.items()
                        if not copies_only or not name.isdigit()})

    def rotation(self, view):
        self.page("Refresh the second disk", "Reconnect your rotating disk. We’ll copy the last primary backup "
                  "and test a temporary restore. Newer edits won’t be included.", back=self.resume)
        self.row("Data from", assistant.Location(date(view["proof"]["captured"]), "Last primary backup",
                                                 "document-open-recent-symbolic"))
        for key in view["proof"].get("missing", []):
            self.row("Not included", self.guide.inputs[key])
        self.saved_locations(copies_only=True)
        self.text("This clears offsite custody even on failure. Take the verified disk offsite, then confirm in Status.")
        self.button("refresh-copy", "Refresh and verify", lambda: self.task("Checking the second copy",
                    lambda: self.guide.submit("refresh", view["refresh"]), self.result), True)

    def show_kit(self, path):
        self.page("Your recovery card", "Print or copy it separately from the password files. "
                  "Update it when your backups change.", back=self.resume)
        self.row("Saved on this computer", assistant.Location("Private card", "Keep a copy offline",
                                                             "text-x-generic-symbolic", path=str(path)))
        self.document(path.read_text())
        self.button("done", "Return to status", self.resume, True)

    def automation(self, ticket):
        self.page("Allow automatic backups?", "Every 15 minutes the addon checks whether a backup is due. "
                  "It runs without the cockpit or a model. Sleep and logout can delay a run.",
                  step=6, icon="alarm-symbolic", back=self.resume)
        self.saved_locations()
        self.text("Disabling the addon stops its jobs. Turning it back on resumes permission. "
                  "To revoke it, pause in Status. Wait for a recorded automatic backup before relying on it.")
        self.button("activate", "Allow automatic backups", lambda: self.task("Checking the timer and restore proof",
                    lambda: self.guide.activate(ticket, True), lambda _: self.resume()), True)


def explain(error):
    if isinstance(error, (policy.Refused, routes.CapacityError)):
        return str(error)
    if isinstance(error, BlockingIOError):
        return "Another operation is still running. Wait for it to finish, then reopen."
    if isinstance(error, subprocess.SubprocessError):
        return "System action failed or was cancelled. Check package approval, user manager and permissions before retrying."
    if isinstance(error, OSError):
        return "Check that every selected folder exists, disks are attached, and only your account can access private storage."
    return "Check saved mappings, package availability and permissions. Review Status before retrying."


def palette(key, high_contrast):
    # Surface cockpit/style.css: ground, panel, text, action. Never accept CSS.
    if high_contrast:
        return None
    return {
        "default:dark": ("090c10", "161c24", "e2e8ee", "00e5cc"),
        "default:light": ("eaf3fb", "ffffff", "16324a", "0a6b60"),
        "pronis:dark": ("0a1020", "121a30", "efe8d8", "7fd8c8"),
        "pronis:light": ("f4f0e6", "ffffff", "1b2440", "1f3f8f"),
        "synthwave:dark": ("0c0716", "1a0f2b", "f4ecff", "00f0ff"),
        "synthwave:light": ("f6eefb", "ffffff", "2b1242", "0a6f85"),
        "cyberpunk:dark": ("040a0c", "0b1618", "d6f7e6", "00f0a0"),
        "cyberpunk:light": ("e9f5ef", "ffffff", "0b2a22", "007052"),
    }.get(key)


def match_cockpit(window, Gtk, Adw):
    key = os.environ.get("BACKUP_PALETTE", "")
    colors = palette(key, False)
    if not colors:
        return
    bg, card, ink, accent = colors
    css = Gtk.CssProvider()
    css.load_from_string(f"""
      window.recovery {{
        --window-bg-color: #{bg}; --window-fg-color: #{ink};
        --headerbar-bg-color: #{card}; --headerbar-fg-color: #{ink};
        --headerbar-backdrop-color: #{card};
        --card-bg-color: #{card}; --card-fg-color: #{ink};
        --accent-bg-color: #{accent}; --accent-fg-color: #{bg}; --accent-color: #{accent};
      }}
      window.recovery windowtitle .title {{ font-family: monospace; }}
      window.recovery windowtitle .subtitle {{ opacity: 1; color: #{accent}; }}
    """)
    Gtk.StyleContext.add_provider_for_display(window.get_display(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    manager = Adw.StyleManager.get_default()

    def apply(*_):
        if palette(key, manager.get_high_contrast()):
            mode = Adw.ColorScheme.FORCE_LIGHT if key.endswith(":light") else Adw.ColorScheme.FORCE_DARK
            manager.set_color_scheme(mode)
            window.add_css_class("recovery")
        else:
            window.remove_css_class("recovery")
            manager.set_color_scheme(Adw.ColorScheme.DEFAULT)

    manager.connect("notify::high-contrast", apply)
    apply()


class Desktop(Flow):
    """Only this adapter has GTK objects. A page owns its callbacks until navigation."""

    def __init__(self, Gtk, Adw, GLib, Pango):
        self.Gtk, self.Adw, self.GLib, self.Pango = Gtk, Adw, GLib, Pango
        self.busy = False
        self.picker = None
        self.window = Adw.Window(title=assistant.TITLE, default_width=700, default_height=800)
        match_cockpit(self.window, Gtk, Adw)
        self.window.connect("close-request", lambda *_: self.busy or self.picker is not None)
        layout = Adw.ToolbarView()
        self.window.set_content(layout)
        self.header = Adw.HeaderBar()
        self.title = Adw.WindowTitle(title=assistant.TITLE)
        self.header.set_title_widget(self.title)
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 480sp"))
        narrow.add_setter(self.title, "title", f"{assistant.NAME} · Backup")
        self.window.add_breakpoint(narrow)
        layout.add_top_bar(self.header)
        self.scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        layout.set_content(self.scroll)
        self.clamp = Adw.Clamp(maximum_size=600, tightening_threshold=450)
        self.scroll.set_child(self.clamp)
        self.back = None

    def label(self, value, *styles, center=False, selectable=False):
        label = self.Gtk.Label(label=value, wrap=True, wrap_mode=self.Pango.WrapMode.WORD_CHAR,
                               xalign=0.5 if center else 0, selectable=selectable)
        # A soft wrap must never add a visible hyphen to a path, ID or command.
        attributes = self.Pango.AttrList()
        attributes.insert(self.Pango.attr_insert_hyphens_new(False))
        label.set_attributes(attributes)
        if center:
            label.set_justify(self.Gtk.Justification.CENTER)
        for style in styles:
            label.add_css_class(style)
        return label

    def page(self, title, body, *, step=0, icon=None, back=None):
        Gtk = self.Gtk
        if self.back:
            self.header.remove(self.back)
            self.back = None
        self.title.set_subtitle(f"Step {step} of 6" if step else "")
        self.groups, self.missing, self.primary, self.links = {}, set(), None, None
        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20, margin_start=20,
                               margin_end=20, margin_top=18, margin_bottom=28)
        if not step:
            self.content.set_valign(Gtk.Align.CENTER)
        self.clamp.set_child(self.content)
        self.scroll.get_vadjustment().set_value(0)
        if back:
            self.back = Gtk.Button(icon_name="go-previous-symbolic", tooltip_text="Back")
            self.bind(self.back, "back", back)
            self.header.pack_start(self.back)
        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        if icon:
            image = Gtk.Image(icon_name=icon, pixel_size=44, margin_bottom=4)
            image.add_css_class("warning" if icon == "dialog-warning-symbolic" else "accent")
            hero.append(image)
        hero.append(self.label(title, "title-1", center=True))
        hero.append(self.label(body, center=True))
        self.content.append(hero)

    def text(self, value):
        self.content.append(self.label(value, center=True))

    def document(self, value):
        self.content.append(self.label(value, "monospace", selectable=True))

    def render(self, action):
        try:
            action()
        except Exception as error:
            self.failed(error)

    def bind(self, control, name, action):
        page = self.content
        control.set_name(name)

        def clicked(button):
            if self.content is page and not self.busy and not self.picker and button.get_sensitive():
                self.render(action)

        control.connect("clicked", clicked)

    def button(self, name, label, action, primary=False):
        button = self.Gtk.Button(halign=self.Gtk.Align.CENTER)
        button.set_child(self.label(label, center=True))
        self.bind(button, name, action)
        if primary:
            button.add_css_class("suggested-action")
            button.add_css_class("pill")
            self.primary = button
            button.set_sensitive(not self.missing)
            self.content.append(button)
        else:
            button.add_css_class("flat")
            button.add_css_class("accent")
            if self.links is None or self.content.get_last_child() is not self.links:
                self.links = self.Adw.WrapBox(align=0.5, child_spacing=8, line_spacing=4)
                self.content.append(self.links)
            self.links.append(button)

    def row(self, group, item, name=None, callback=None):
        Gtk = self.Gtk
        if group not in self.groups:
            self.groups[group] = self.Adw.PreferencesGroup(title=group)
            self.content.append(self.groups[group])
        row = Gtk.ListBoxRow(activatable=False, selectable=False, focusable=False)
        line = Gtk.Box(spacing=14, margin_start=16, margin_end=14, margin_top=12, margin_bottom=12)
        row.set_child(line)
        icon = Gtk.Image(icon_name=item.icon, pixel_size=22)
        icon.add_css_class("warning" if item.icon == "dialog-warning-symbolic" else "accent")
        line.append(icon)
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True)
        line.append(info)
        info.append(self.label(item.title, "heading"))
        info.append(self.label(item.detail, "caption"))
        path = self.label(item.path, "caption", selectable=True)
        if item.path or callback:
            path.set_visible(bool(item.path))
            info.append(path)
        if callback and name:
            if not item.path:
                self.missing.add(name)
            browse = Gtk.Button(icon_name="folder-open-symbolic", valign=Gtk.Align.CENTER,
                                tooltip_text="Choose location for " + item.title)

            def selected(value):
                nonlocal item
                callback(value)
                item = replace(item, path=value)
                path.set_text(value)
                path.set_visible(True)
                self.missing.discard(name)
                self.primary.set_sensitive(not self.missing)

            self.bind(browse, "browse-" + name, lambda: self.browse(name, item, selected))
            line.append(browse)

        self.groups[group].add(row)

    def browse(self, name, item, callback):
        page = self.content

        def complete(path):
            if self.picker is picker:
                self.picker = None
                if path and self.content is page:
                    self.render(lambda: callback(path))

        self.picker = picker = Picker(self, name, item, complete)
        picker.present()

    def task(self, label, work, done):
        self.busy = True
        self.page(label, "Keep storage connected until this step finishes.")
        self.content.append(self.Gtk.Spinner(spinning=True, width_request=32, height_request=32))

        def finish(callback, result):
            self.busy = False
            self.render(lambda: callback(result))
            return False

        def background():
            try:
                result = work()
            except Exception as error:
                self.GLib.idle_add(finish, self.failed, error)
            else:
                self.GLib.idle_add(finish, done, result)

        threading.Thread(target=background).start()


def private_settings(Gtk):
    # Process-local GTK setting, not a desktop preference change.
    Gtk.Settings.get_default().set_property("gtk-recent-files-enabled", False)


class MissingToolkit(policy.Refused):
    """The modern dialogs are not installed; no display action has been attempted."""


def toolkit():
    policy.require(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"),
                   "Use the local owner desktop for the graphical guide.")
    try:
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from gi.repository import Adw, GLib, Gtk, Pango
    except (ImportError, ValueError):
        raise MissingToolkit("Dialogs require GTK 4, libadwaita and system Python bindings.") from None
    if Adw.get_minor_version() < 7:
        raise MissingToolkit("Dialogs require libadwaita 1.7 or newer.")
    policy.require(Gtk.init_check(), "Could not open the owner desktop display.")
    Adw.init()
    private_settings(Gtk)
    return Gtk, Adw, GLib, Pango


def run():
    try:
        Gtk, Adw, GLib, Pango = toolkit()
    except MissingToolkit:
        # Never mix two GTK ABIs in a process. Only the separate guide may
        # fall back; a request for a single dialog must not open a wizard.
        python = "/usr/bin/python3"
        os.execv(python, [python, "-I", "-B", str(Path(__file__).with_name("desktop3.py"))])
    guide = Desktop(Gtk, Adw, GLib, Pango)
    loop = GLib.MainLoop()
    guide.window.connect("close-request", lambda *_: loop.quit())
    guide.render(guide.start)
    guide.window.present()
    loop.run()
    return "Closed."
