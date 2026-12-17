"""One transient, connection-owned setup. Only the current page can issue actions."""

import copy
import queue
import secrets
import threading
import time
from dataclasses import asdict

from . import assistant, desk, dialog, picker, routes, window
from .policy import require

LOCAL = {"save", "export-keys", "verify-keys", "prove", "confirm-export", "kit", "refresh-copy", "activate",
         "install", "adopt", "keep-history"}
NAVIGATION = {"back", "accept-plan", "inspect", "retry", "adjust", "copy-keys",
              "rotation", "automation", "refresh", "retry-proof", "set-aside", "show-keys"}

LOCK = threading.Lock()
EXPIRED = {"error": "Setup changed or expired. Refresh Status, then resume setup."}


class Session(window.Flow):
    def __init__(self, connection, number, revision):
        self.connection, self.number, self.revision = connection, number, revision
        self.deadline = time.monotonic() + 900
        self.actions = {}
        self.turn = None
        self.jobs = queue.SimpleQueue()
        self.reply = {"busy": "Checking the accepted plan…"}
        self.jobs.put(self.start)

    def live(self):
        state = getattr(self.connection, "state", None)
        return (time.monotonic() < self.deadline and self.connection.close_code is None and
                (state is None or state.name == "OPEN") and
                self.connection.backup_session is self)

    def run(self):
        # Never tie up the socket reader, the shared executor or a desk lock for a dialog.
        try:
            while self.live():
                try:
                    action = self.jobs.get(timeout=1)
                except queue.Empty:
                    continue
                if not self.live():
                    break
                try:
                    with desk.locked() as state:
                        if self.revision != state["revision"] or not desk.approved(state):
                            break
                    action()
                except Exception as error:
                    self.failed(error)
                with LOCK:
                    self.turn = secrets.token_hex(16)
                    self.reply = {"turn": self.turn, "screen": copy.deepcopy(self.screen)}
        except Exception:
            # Never return a local exception (including a Refused message).
            pass
        finally:
            with LOCK:
                if self.connection.backup_session is self:
                    self.connection.backup_session = None

    def busy(self, message):
        with LOCK:
            require(self.live())
            self.reply = {"busy": message}

    def local(self, kind, **data):
        self.busy("Check the private dialog on this desktop. Cancel there to keep the current step.")
        return dialog.ask(self.live, kind, **data)

    def page(self, title, body, *, step=0, icon=None, back=None):
        self.actions = {}
        self.missing = False
        self.private_rows = []
        self.screen: dict = dict(title=title, body=body, step=step, rows=[], notes=[], buttons=[])
        if back:
            self.button("back", "Back", back)

    def text(self, value):
        self.screen["notes"].append(value)

    def row(self, group, item, name=None, callback=None):
        self.private_rows.append(asdict(item))
        row: dict = dict(group=group, title=item.title, detail=item.detail)
        self.screen["rows"].append(row)
        if callback and name:
            def choose():
                value = self.local("pick", name=name, item=asdict(item))
                if value:
                    callback(str(picker.local_choice(value, item.kind)))
                    if name != "key-disk":
                        self.mapping()
                else:
                    self.screen["notice"] = "Selection cancelled. Previous choice kept."

            self.missing |= not item.path
            row.update(pick="browse-" + name, selected=bool(item.path))
            self.actions[row["pick"]] = choose

    def button(self, name, label, action, primary=False):
        local = name in LOCAL
        require(local or name in NAVIGATION or name.startswith("handoff-"))
        disabled = primary and self.missing
        if not disabled:
            self.actions[name] = (lambda: self.confirm(name, label, action)) if local else action
        self.screen["buttons"].append(dict(id=name, label=label, primary=primary, disabled=disabled, local=local))

    def password_files(self, item):
        # Even credential file names stay in the local dialog, not the public row model.
        self.private_rows.append(asdict(item))
        self.button("show-keys", "Show password file locations…", lambda: self.local(
            "receipt", title="On this computer", body="Keep these files offline and away from sync.",
            name="done", label="Close", rows=[asdict(item)], notes=[]))

    def key_destination(self, proposal, path=""):
        self.page("Copy passwords", "These are unencrypted password files. Only use a separate encrypted disk, "
                  "not a backup destination. We cannot check encryption.", step=4, back=self.offline)
        folder = routes.clean(path) if path else None
        expected = (routes.volume(folder), folder.stat().st_ino) if folder else None
        item = assistant.Location("Encrypted disk", "Private folder", "drive-removable-media-symbolic", path=path)
        self.row("Where to save", item, "key-disk", lambda choice: self.key_destination(proposal, choice))
        self.text("Creates a new private folder. You’ll still need to test access separately.")
        self.button("export-keys", "Disk is encrypted • Copy files", lambda: self.copied(
            self.guide.copy_keys(path, proposal["ticket"], expected=expected)), True)

    def copied(self, folder):
        super().copied(folder)
        self.local("receipt", title=self.screen["title"], body=self.screen["body"],
                   name="done", label="Close", rows=self.private_rows, notes=[])

    def saved_locations(self, copies_only=False):
        with desk.locked() as state:
            self.guide.check(state)
            spec = state["deployment"]["spec"]
            require(self.guide.saved() == spec)
        self.display_locations(spec, copies_only)

    def show_kit(self, path):
        card = assistant.Location("Private card", "Keep offline", "text-x-generic-symbolic", path=str(path))
        self.local("card", title="Your recovery card", body="Store separately from passwords.",
                   name="done", label="Close", rows=[asdict(card)], notes=[], document=path.read_text())
        self.resume()
        self.screen["notice"] = "Card created. Keep an offline copy and practise recovery separately."

    def document(self, value):
        raise ValueError("Local display required.")

    def confirm(self, name, label, action):
        if name == "kit":
            title, body = "Create a private card?", "Save recovery instructions on this computer and show them here."
            rows, notes = [], ["Store a copy separately from passwords. No backup will run."]
        else:
            title, body = self.screen["title"], self.screen["body"]
            rows, notes = self.private_rows, self.screen["notes"]
        allowed = self.local("confirm", name=name, label=label, rows=rows,
                             title=title, body=body, notes=notes)
        if allowed is True and self.live():
            action()
            if name == "confirm-export":
                self.screen["notice"] = "Export recorded. Coverage changes only after backup."
        else:
            self.screen["notice"] = "Cancelled. No permission granted."

    def failed(self, error):
        if isinstance(error, dialog.Unavailable):
            message = ("Sign in locally. Dialogs need GTK 4, libadwaita 1.7 or later and system Python bindings. "
                       "GTK 3 only? Choose Cancel setup, expand the separate desktop guide and choose Open local setup.")
        elif isinstance(error, BlockingIOError):
            message = "Another check is running. Wait for it to finish, then recheck Status."
        else:
            message = ("Check your selections, free space, disk identity, private permissions and addon status. "
                       "Keep existing copies and passwords. Completed steps have not been undone.")
        self.page("Setup needs attention", message)
        adjust = bool(getattr(self, "paths", {}) and not self.saved)
        if adjust:
            self.button("adjust", "Adjust locations", self.mapping, True)
        self.button("retry", "Recheck and resume", self.start, not adjust)

    def task(self, label, work, done):
        self.busy(label + "… Keep storage connected.")
        done(work())


def request(connection, packet, number):
    step = packet.get("step")
    revision = packet.get("revision")
    fields = {"type", "action", "step", "revision"}
    if step != "begin":
        fields.add("session")
        if step not in ("poll", "cancel"):
            fields.add("turn")
    if (packet.keys() != fields or packet["type"] != "backup.request" or packet["action"] != "setup" or
            not isinstance(revision, str) or len(revision) != 32 or not isinstance(step, str) or len(step) > 40 or
            type(number) is not int or not 0 < number < 2**53):
        return EXPIRED
    with LOCK:
        if number <= getattr(connection, "backup_number", 0) or connection.close_code is not None:
            return EXPIRED
        connection.backup_number = number
        current = getattr(connection, "backup_session", None)
        if step == "begin":
            if current and current.live():
                return EXPIRED
            connection.backup_session = current = Session(connection, number, revision)
            current.thread = threading.Thread(target=current.run, daemon=True)
            current.thread.start()
            return current.reply
        if (not current or not current.live() or current.revision != revision or
                type(packet["session"]) is not int or packet["session"] != current.number):
            return EXPIRED
        if step == "cancel":
            connection.backup_session = None
            return {"cancelled": True}
        if step == "poll":
            return current.reply
        if not current.turn or packet["turn"] != current.turn or step not in current.actions:
            return EXPIRED
        current.turn = None
        current.reply = {"busy": "Checking the current plan and storage…"}
        current.jobs.put(current.actions[step])
        return current.reply
