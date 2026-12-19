"""Local owner workflow. Web requests can only open the first page, never drive it."""

import hashlib
import json
import os
import secrets
import shutil
import subprocess
import threading
import time
from pathlib import Path

from . import capture, desk, lifecycle, owner, routes, worker
from .policy import require

child = None
launch_lock = threading.Lock()


def launch(message):
    global child
    require(set(message) <= {"type", "action", "revision"}, "Open the local guide without arguments.")
    with launch_lock, desk.locked() as state:
        require(message.get("revision") == state["revision"] and desk.approved(state),
                "Accept the current plan in Risks and refresh first.")
        require(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"),
                "Sign in to the local desktop, then reopen from the cockpit.")
        if child is None or child.poll() is not None:
            env = {k: os.environ[k] for k in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "LANG",
                   "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS") if k in os.environ}
            env.update(HOME=str(Path.home()), PATH="/usr/bin:/bin")
            script = Path(__file__).resolve().parents[1] / "backup.py"
            child = subprocess.Popen(["/usr/bin/python3", "-I", "-B", str(script), "guide"],
                                     env=env, cwd=desk.root(), start_new_session=True,
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"launch": "Look for Recovery setup on this desktop. Refresh Status after changes. If no window appears, check GTK 3 and the desktop session."}


def software():
    if not os.path.lexists("/usr/bin/restic"):
        return False
    routes.binary()
    return True


class Guide:
    """Transient desktop session. Never keep a state lock while awaiting a human."""

    def __init__(self):
        with desk.locked() as state:
            self.revision = state["revision"]
            self.initial = state.get("firstMapping")
            self.check(state)
            self.plan = desk.report(state)
            self.inputs = {}
            self.exports = []
            for i in self.plan["required"]:
                item = state["answers"]["sets"][i - 1]
                if item["method"] == "export":
                    self.exports.append(str(i))
                what = f"Set {i} · Device {item['device']} · {item['kind']} · {item['method']}"
                self.inputs[str(i)] = (what, "file" if item["method"] == "sqlite" else "folder")
            for name in ("primary", "second")[:self.plan["copies"]]:
                role = state["answers"]["target" if name == "primary" else "second"]
                self.inputs[name] = (f"{name.title()} · {role} · private destination", "folder")

    def check(self, state):
        require(self.revision == state["revision"] and desk.approved(state),
                "Current plan not approved or changed. Reopen from the private desk.")

    def saved(self):
        path = routes.mapping(self.revision, self.initial)
        if not os.path.lexists(path):
            return None
        desk.private(path)
        spec = json.loads(path.read_bytes())
        if set(spec["sources"]) | (set(spec) - {"sources"}) != self.inputs.keys():
            return None
        return spec

    def inspect(self, spec):
        with desk.locked() as state:
            self.check(state)
            recipe = routes.preview(state, proposed=spec)
            lines = []
            for name, (label, _) in self.inputs.items():
                path = spec[name] if name in recipe["keys"] else spec["sources"][name]
                lines.append(f"{label}\n{path}")
                if name in recipe["keys"]:
                    free = shutil.disk_usage(path).free // routes.GIB
                    lines.append(f"{recipe['markers'][name][1]} · {free} GiB free")
            return dict(summary="\n".join(lines), ticket=desk.digest(recipe))

    def save(self, spec, ticket):
        with desk.locked() as state:
            self.check(state)
            require(self.saved() is None, "Routes are already saved. Reopen to resume.")
            recipe = routes.preview(state, proposed=spec)
            require(ticket == desk.digest(recipe), "Mapping or storage changed. Review again.")
            for name, key in recipe["keys"].items():
                if key is None:
                    owner.create(desk.root() / (name + ".key"), secrets.token_urlsafe(48) + "\n")
            complete = routes.preview(state, proposed=spec)
            require(all(complete["keys"].values()), "Password generation incomplete. Retry.")
            self.initial = state.setdefault("firstMapping", self.revision)
            desk.store(state)
            path = routes.mapping(self.revision, self.initial)
            if os.path.lexists(path):
                path = desk.root() / f"routes-{self.revision}.json"
            owner.create(path, json.dumps(spec, indent=2) + "\n")

    def handoff(self, number, consent):
        with desk.locked() as state:
            self.check(state)
            require(consent is True and number in self.inputs and number.isdigit())
            row = state["answers"]["sets"][int(number) - 1]
            require(row["method"] == "export")
            recipe = state.get("deployment") or routes.preview(state)
            path = routes.clean(recipe["spec"]["sources"][number])
            require(routes.volume(path) == recipe["markers"][number])
            routes.validate_source(path, row["method"])
            stamp = int(time.time())
            summary = capture.tree(path, fresh=True, limit=row["gib"] * routes.GIB)
            state.setdefault("handoffs", {})[number] = dict(at=stamp, hash=summary["hash"])
            desk.store(state)

    def confirm_offline(self, ticket, confirmed):
        with desk.locked() as state:
            self.check(state)
            recipe = routes.preview(state)
            require(confirmed and ticket == desk.digest(recipe), "Verify current offline passwords first.")
            state.setdefault("firstMapping", self.revision)
            owner.attest(state, recipe)

    def copy_keys(self, destination, ticket):
        """Explicit desktop action only; no automatic attestation after copying."""
        with desk.locked() as state:
            self.check(state)
            recipe = routes.preview(state)
            require(ticket == desk.digest(recipe), "Storage changed. Review again.")
            target = routes.clean(destination)
            desk.private(target, True)
            marker = routes.volume(target)
            separate = all(marker[0] != other[0] for other in recipe["markers"].values())
            require(marker[1] in ("ext4", "btrfs", "xfs", "ext3", "f2fs") and separate and
                    marker[0] != routes.volume(desk.root())[0],
                    "Choose a private folder on a separate encrypted local disk with Unix permissions.")
            folder = target / ("Recovery-keys-" + secrets.token_hex(6))
            with routes.attached(target, marker) as fd:
                os.mkdir(folder.name, mode=0o700, dir_fd=fd)
                os.fsync(fd)
            desk.private(folder, True)
            for name, fingerprint in recipe["keys"].items():
                file = name + ".key"
                data = (desk.root() / file).read_bytes()
                require(hashlib.sha256(data.strip()).hexdigest() == fingerprint, "Password changed. Review again.")
                with routes.attached(folder, marker) as fd:
                    owner.create(file, data.decode("ascii"), dir_fd=fd)
                    os.fsync(fd)
                desk.private(folder / file)
                require((folder / file).read_bytes() == data, "Key copy failed. Keep the originals and retry.")
            return folder

    def install(self, consent):
        with desk.locked() as state:
            self.check(state)
            require(consent is True and not software(), "System installation not approved or already present.")
        # Never pass a path, repository, credential or option supplied by the UI.
        subprocess.run(["/usr/bin/pkexec", "--disable-internal-agent", "/usr/bin/dnf", "-y",
                        "--repo=fedora", "--repo=updates",
                        "--setopt=gpgcheck=1", "--setopt=*.gpgcheck=1", "install", "restic"],
                       cwd="/", stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=900)
        require(software(), "System Restic not available. Ask the administrator for the signed distribution package.")

    def activate(self, ticket, consent):
        # The addon owns the timer. This choice grants permission to an
        # already running schedule; it never installs or enables another.
        with desk.locked() as state:
            self.check(state)
            require(consent is True and ticket and ticket == desk.view(state)["arm"] and not state.get("schedule"),
                    "Review a fresh proof and approve activation separately.")
            worker.validate_arm(state, ticket)
            require(lifecycle.installed() and lifecycle.observe()[0] == "active",
                    "Check the addon links and active timer. Reapply the addon before retrying.")
            worker.authorize(state)

    def review(self):
        require(software(), "Install the distribution version of Restic first.")
        with desk.locked() as state:
            self.check(state)
            recipe = worker.reviewed(state)
        proposal = self.inspect(recipe["spec"])
        require(proposal["ticket"] == desk.digest(recipe), "Storage changed. Review mappings again.")
        proposal["legacy"] = desk.request({"action": "status"})["alerts"].count("review-legacy-timer")
        return proposal

    def set_aside(self, attempt):
        with desk.locked() as state:
            self.check(state)
            require(not state.get("schedule") and state.get("pending") and attempt == desk.digest(state["pending"]),
                    "Pause and check the current attempt first.")
            del state["pending"]
            state["failure"] = "new-proof-required"
            desk.store(state)

    def adopt(self, ticket, consent):
        """The former marker used device letters; rebind only the same unlocked repositories."""
        with desk.locked() as state:
            self.check(state)
            recipe = worker.reviewed(state)
            require(consent is True and state.get("legacy") and ticket == desk.digest(recipe))
            for name, repo in state.get("repos", {}).items():
                require(name in recipe["keys"], "Recreate the original destination layout first.")
                path = Path(recipe["spec"][name]) / state["client"]
                require(str(path) == repo["path"] and routes.destination(path) == recipe["markers"][name]
                        and worker.identity(worker.Repository(path, recipe["markers"][name]), name) == repo["id"], "Original repository not found.")
                repo["marker"] = recipe["markers"][name]
            del state["legacy"]
            desk.store(state)

    def prove(self, ticket, consent):
        require(consent is True and ticket == self.review()["ticket"], "Review the current backup first.")
        return self.submit("proof", ticket)

    def submit(self, action, ticket):
        nonce = secrets.token_hex(16)
        unit = f"pronis-backup@{nonce}.service"
        with desk.locked() as state:
            self.check(state)
            require(lifecycle.installed() and lifecycle.loaded(lifecycle.JOB, lifecycle.show_unit(unit)),
                    "Reapply the addon and check your login manager. No inline backup was started.")
            state["request"] = dict(action=action, nonce=nonce, ticket=ticket, expires=time.time() + 300)
            desk.store(state)
        try:
            lifecycle.start_job(unit)
        finally:
            with desk.locked() as state:
                if state.get("request", {}).get("nonce") == nonce:
                    del state["request"]
                    desk.store(state)
        return desk.request({"action": "status"})

    def kit(self):
        with desk.locked() as state:
            self.check(state)
        return Path(owner.kit()["kit"])
