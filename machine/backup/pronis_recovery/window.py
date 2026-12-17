"""Owner desktop pages. No socket, web view, model or command entry."""

import os
import subprocess
import threading
from abc import ABC, abstractmethod
from datetime import datetime

from . import assistant, desk, policy, routes, worker


class Flow(ABC):
    @abstractmethod
    def page(self, title, body): ...

    @abstractmethod
    def button(self, name, label, action, primary=False): ...

    @abstractmethod
    def choose(self, name, label, kind, selected, callback): ...

    @abstractmethod
    def task(self, label, work, done): ...

    def failed(self, error):
        self.page("Setup needs attention", explain(error) + "\n\nKeep existing backups and key files. "
                  "Completed steps are not undone. Recheck the plan and locations before retrying.")
        if getattr(self, "paths", {}) and not os.path.lexists(desk.root() / "routes.json"):
            self.button("adjust", "Adjust selected locations", self.mapping)
        self.button("retry", "Recheck and resume", self.start)

    def start(self):
        self.guide = assistant.Guide()
        plan = self.guide.plan
        self.paths = {}
        self.page("1   Review the approved plan", "Stay on a private screen. Only this local window handles paths. "
                  "Closing stops setup, not an already completed action.\n\n" +
                  "\n".join(text for text, _ in self.guide.inputs.values()) +
                  f"\nAllow {plan['capacity']} GiB per destination.\n\n{plan['losses']['site']}\n\n"
                  "Restic encrypts your copies. Plan approval alone cannot start a backup or timer.")
        self.button("accept-plan", "This is my plan · continue", self.resume, True)

    def resume(self):
        current = desk.request({"action": "status"})
        policy.require(current["approved"] and current["revision"] == self.guide.revision,
                       "The plan changed. Reopen from the cockpit.")
        if current["proof"]:
            self.result(current)
        elif not assistant.software():
            self.page("Restic is missing", "On Fedora, ask the system to install Restic and dependencies from your "
                      "configured signed package repositories. This requires network access and system approval. "
                      "Authenticate only in the system dialog. On other systems ask an administrator to install "
                      "the distribution package, then check again.")
            self.button("retry", "Check again", self.resume)
            self.button("install", "Request signed system package", lambda: self.task("Installing Restic",
                        lambda: self.guide.install(True), lambda _: self.resume()))
        elif self.guide.saved() is not None:
            self.offline()
        else:
            self.mapping()

    def mapping(self):
        self.page("2   Match each handoff and disk", "Choose only prepared folders or one SQLite file. "
                  "Never choose your home, a wallet, passwords or live app folders. For a phone, use a fresh export. "
                  "Attach each disk and select a dedicated private folder on it. Servers must already be mounted. "
                  "Nothing will be formatted or paired here.")
        for name, (label, kind) in self.guide.inputs.items():
            self.choose(name, label, kind, self.paths.get(name), lambda value, k=name: self.paths.update({k: value}))
        self.button("inspect", "Check folders and free space", self.inspect, True)

    def inspect(self):
        policy.require(self.paths.keys() == self.guide.inputs.keys(), "Choose a path for every row first.")
        spec = {"sources": {}}
        for key, path in self.paths.items():
            if key.isdigit():
                spec["sources"][key] = path
            else:
                spec[key] = path

        def review(proposal):
            self.page("3   Confirm the exact locations", proposal["summary"] +
                      "\n\nSave these paths privately and generate any missing repository passwords. "
                      "No files will be overwritten. Disks and servers stay unchanged until you approve the backup.")
            self.button("back", "Change locations", self.mapping)
            self.button("save", "Save and prepare passwords", lambda: self.task("Preparing private files",
                        lambda: self.guide.save(spec, proposal["ticket"]), lambda _: self.offline()), True)

        self.task("Checking selected paths", lambda: self.guide.inspect(spec), review)

    def offline(self):
        self.task("Checking saved locations", lambda: self.guide.inspect(self.guide.saved()), self.keys)

    def keys(self, proposal):
        names = "primary.key and second.key" if self.guide.plan["copies"] == 2 else "primary.key"
        self.page("4   Protect the passwords offline", proposal["summary"] +
                  f"\n\nThe files {names} are in {desk.root()}. Without them you can lose every copy. "
                  "Use a separate encrypted removable disk, never one of the backup destinations. "
                  "Keep these files away from chat and sync. Check you can retrieve them independently before continuing.")
        self.button("copy-keys", "Make an offline copy…", lambda: self.key_destination(proposal))
        self.button("verify-keys", "I tested independent access to every password", lambda: self.task(
            "Checking the deployment", lambda: self.prepare(proposal), self.review))

    def key_destination(self, proposal):
        selected = {}
        self.page("Copy passwords to separate storage", "The key files themselves are not encrypted. "
                  "Choose a private folder on a separate encrypted local disk. We cannot verify hardware encryption. "
                  "This creates a new private subfolder, never replaces files, and does not confirm custody.")
        self.choose("key-disk", "Encrypted removable storage", "folder", None, lambda path: selected.update(path=path))

        def copy():
            policy.require(selected, "Select a folder first.")
            self.task("Writing and checking the password copies",
                      lambda: self.guide.copy_keys(selected["path"], proposal["ticket"]), self.copied)

        self.button("back", "Back without copying", self.offline)
        self.button("export-keys", "This disk is encrypted · copy passwords", copy)

    def copied(self, folder):
        self.page("Password copies written", f"{folder}\n\nSafely eject, reconnect and check independent access "
                  "before you confirm. Store them offline and separately from the repositories.")
        self.button("back", "Return to verification", self.offline)

    def prepare(self, proposal):
        self.guide.confirm_offline(proposal["ticket"], True)
        return self.guide.review()

    def review(self, review):
        self.page("5   Approve a real backup and restore", review["summary"] +
                  "\n\nCreate only missing client repositories. Append encrypted snapshots, read the data, "
                  "restore to a new temporary directory and compare each file. This can take hours. "
                  "Keep disks connected. The timer remains off until a separate decision.")
        self.button("prove", "Back up and verify now", lambda: self.task("Backing up and checking restores",
                    lambda: self.guide.prove(review["ticket"], True), self.result), True)

    def result(self, view):
        life, proof = view["lifecycle"], view["proof"]
        verified = ", ".join(proof["verified"]) or "metadata only on latest capture"
        when = datetime.fromtimestamp(proof["checked"]).strftime("%Y-%m-%d %H:%M")
        warnings = ", ".join(item.replace("-", " ") for item in view["alerts"])
        self.page(f"Recovery · {life['stage']}",
                  f"Last complete check: {when}. Restored and compared: {verified}.\n"
                  f"{life['next']}\n{warnings}\n\nByte checks cannot prove app imports or physical custody. "
                  "Review those in Status. Save the private recovery card away from this device.")
        self.button("kit", "Create and show recovery kit", lambda: self.task("Preparing your private card",
                    self.guide.kit, self.show_kit), True)
        if view.get("refresh") and view["answers"]["second"] == "rotation":
            self.button("rotation", "Review rotation refresh…", lambda: self.rotation(view))
        if view["scheduled"]:
            self.button("refresh", "Refresh status", self.resume)
        else:
            if view["arm"]:
                self.button("automation", "Review optional automation…", lambda: self.automation(view["arm"]))
            self.button("retry-proof", "Review another backup…", self.offline)

    def rotation(self, view):
        self.page("Refresh the rotated disk", "Reconnect the paired disk. This will copy the last primary "
                  "snapshot, not newer edits, and check a temporary restore. Offsite custody is cleared even on failure. "
                  "Return the verified disk to another site before recording custody in Status.")
        self.button("back", "Back without copying", self.resume)
        self.button("refresh-copy", "Refresh and verify the second copy", lambda: self.task("Checking the second copy",
                    lambda: worker.refresh(view["refresh"]), self.result))

    def show_kit(self, path):
        self.page("Private recovery kit", f"Saved: {path}\nPrint or copy it separately from the password files. "
                  "Update this card when your backups change.\n\n" + path.read_text())
        self.button("back", "Back to status", self.resume, True)

    def automation(self, ticket):
        self.page("6   Optional automation", "Install the private worker and a service and timer for your login. "
                  "This step does not enable them. A second approval lets the user manager check every 15 minutes "
                  "and back up when due, even with the panel closed. Sleep and logout can interrupt it. "
                  "No files will be overwritten.\n\n" + worker.TIMER + "\n" + worker.SERVICE)
        self.button("back", "Stay manual", self.resume)
        self.button("install-units", "Install files only", lambda: self.task("Checking proof and installing private files",
                    lambda: self.guide.install_units(ticket, True), lambda _: self.activation(ticket)))

    def activation(self, ticket):
        self.page("7   Start automatic backups?", "The files are installed, not armed. "
                  "Approving will reload your user manager, enable and start the recovery timer, and allow scheduled "
                  "backups after checking activation. A retry can clear the failed state of these two units. "
                  "This persists even if you disable the panel. Pause from Status. "
                  "Wait for an automatic backup before relying on the schedule.")
        self.button("back", "Keep automation off", self.resume)
        self.button("activate", "Enable and start my timer", lambda: self.task("Checking timer activation",
                    lambda: self.guide.activate(ticket, True), lambda _: self.resume()))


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


class Desktop(Flow):
    """GTK main-thread adapter. Waiting for disk or system actions never blocks redraw."""

    def __init__(self, Gtk, GLib, Pango):
        self.Gtk, self.GLib, self.Pango = Gtk, GLib, Pango
        self.busy = False
        self.window = Gtk.Window(title="Recovery setup")
        self.window.set_default_size(620, 640)
        self.window.connect("delete-event", lambda *_: self.busy)
        self.window.connect("destroy", lambda *_: Gtk.main_quit())
        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.content.set_border_width(24)
        self.scroll.add(self.content)
        self.window.add(self.scroll)

    def label(self, text):
        label = self.Gtk.Label(label=text, xalign=0)
        label.set_line_wrap(True)
        label.set_line_wrap_mode(self.Pango.WrapMode.WORD_CHAR)
        label.set_max_width_chars(68)
        label.set_selectable(True)
        self.content.pack_start(label, False, False, 0)
        return label

    def page(self, title, body):
        for item in self.content.get_children():
            item.destroy()
        heading = self.label(title)
        heading.set_markup("<b><big>" + self.GLib.markup_escape_text(title) + "</big></b>")
        self.label(body)
        if not self.busy:
            self.button("close", "Close setup", self.window.destroy)
        self.scroll.get_vadjustment().set_value(0)

    def render(self, action):
        try:
            action()
        except Exception as error:
            self.failed(error)
        self.window.show_all()

    def button(self, name, label, action, primary=False):
        control = self.Gtk.Button(label=label)
        control.set_name(name)
        control.get_child().set_line_wrap(True)
        control.set_size_request(-1, 38)
        if primary:
            control.get_style_context().add_class("suggested-action")
        if name == "close":
            control.connect("clicked", lambda *_: action())
        else:
            control.connect("clicked", lambda *_: self.render(action) if not self.busy else None)
        if name == "close":
            self.content.pack_end(control, False, False, 0)
        else:
            self.content.pack_start(control, False, False, 0)

    def choose(self, name, label, kind, selected, callback):
        Gtk = self.Gtk
        current = self.label(selected or "No location chosen")

        def browse():
            mode = Gtk.FileChooserAction.OPEN if kind == "file" else Gtk.FileChooserAction.SELECT_FOLDER
            dialog = Gtk.FileChooserDialog(title=label, transient_for=self.window, modal=True, action=mode)
            dialog.set_name("choose-" + name)
            dialog.set_local_only(True)
            dialog.set_select_multiple(False)
            dialog.set_create_folders(name in ("primary", "second", "key-disk"))
            dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Use this location", Gtk.ResponseType.ACCEPT)
            try:
                if dialog.run() == Gtk.ResponseType.ACCEPT:
                    path = dialog.get_filename()
                    if path:
                        callback(path)
                        current.set_text(path)
            finally:
                dialog.destroy()

        self.button("browse-" + name, label + "…", browse)
        self.content.reorder_child(current, len(self.content.get_children()) - 2)

    def task(self, label, work, done):
        self.busy = True
        self.page(label, "Working privately. Keep this window open and leave storage connected until this step finishes.")
        spinner = self.Gtk.Spinner()
        self.content.pack_start(spinner, False, False, 0)
        spinner.start()
        self.window.show_all()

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


def run():
    policy.require(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"),
                   "Use the local owner desktop for the graphical guide.")
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import GLib, Gtk, Pango
    except (ImportError, ValueError):
        raise policy.Refused("The desktop guide requires GTK 3 and system Python bindings.") from None
    policy.require(Gtk.init_check()[0], "Could not open the owner desktop display.")
    private_settings(Gtk)
    guide = Desktop(Gtk, GLib, Pango)
    guide.render(guide.start)
    Gtk.main()
    return "Closed."