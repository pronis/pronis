"""Local owner workflow. Web requests can only open the first page, never drive it."""

import hashlib
import json
import os
import secrets
import shutil
import subprocess
import threading
from pathlib import Path

from . import desk, lifecycle, owner, routes, worker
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


def system_binary():
    path = Path("/usr/bin/restic")
    if not os.path.lexists(path):
        return False
    info = path.lstat()
    require(path.is_file() and not path.is_symlink() and info.st_uid == 0 and not info.st_mode & 0o022
            and os.access(path, os.X_OK), "Ask an administrator to verify the system Restic installation.")
    return True


def software():
    require(routes.binary() == Path("/usr/bin/restic"),
            "This machine has a private pinned Restic. Keep the pin and use the owner terminal instead.")
    return system_binary()


class Guide:
    """Transient desktop session. Never keep a state lock while awaiting a human."""

    def __init__(self):
        with desk.locked() as state:
            self.revision = state["revision"]
            self.check(state)
            self.plan = desk.report(state)
            self.inputs = {}
            for i in self.plan["required"]:
                item = state["answers"]["sets"][i - 1]
                what = f"Set {i} · Device {item['device']} · {item['kind']} · {item['method']}"
                self.inputs[str(i)] = (what, "file" if item["method"] == "sqlite" else "folder")
            for name in ("primary", "second")[:self.plan["copies"]]:
                role = state["answers"]["target" if name == "primary" else "second"]
                self.inputs[name] = (f"{name.title()} · {role} · private destination", "folder")

    def check(self, state):
        require(self.revision == state["revision"] and desk.approved(state),
                "Current plan not approved or changed. Reopen from the private desk.")

    def saved(self):
        path = desk.root() / "routes.json"
        if not os.path.lexists(path):
            return None
        desk.private(path)
        return json.loads(path.read_bytes())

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
            owner.create(desk.root() / "routes.json", json.dumps(spec, indent=2) + "\n")

    def confirm_offline(self, ticket, confirmed):
        with desk.locked() as state:
            self.check(state)
            recipe = routes.preview(state)
            require(confirmed and ticket == desk.digest(recipe), "Verify current offline passwords first.")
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
            folder.mkdir(mode=0o700)
            desk.private(folder, True)
            for name, fingerprint in recipe["keys"].items():
                file = name + ".key"
                data = (desk.root() / file).read_bytes()
                require(hashlib.sha256(data.strip()).hexdigest() == fingerprint, "Password changed. Review again.")
                owner.create(folder / file, data.decode("ascii"))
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

    def _activation_consent(self, state, ticket, consent):
        self.check(state)
        require(consent is True and ticket and ticket == desk.view(state)["arm"] and not state.get("schedule"),
                "Review a fresh proof and approve activation separately.")
        require(lifecycle.installed(), "Review and install the two timer files first.")
        require(worker.runtime_matches(), "Worker files changed. Review the installation before activation.")

    def activate(self, ticket, consent):
        with desk.locked() as state:
            self._activation_consent(state, ticket, consent)
            worker.validate_arm(state, ticket)
        # A persistent timer may start the worker synchronously. It must see
        # the unarmed state, not a held lock or provisional authorization.
        lifecycle.manager("daemon-reload")
        mode, _ = lifecycle.observe()
        if mode == "failed":
            # Only these two verified units, on an explicit activation request.
            with desk.locked() as state:
                self._activation_consent(state, ticket, consent)
            lifecycle.manager("reset-failed", lifecycle.SERVICE, lifecycle.TIMER)
            mode, _ = lifecycle.observe()
        require(mode in ("active", "inactive"), "Unexpected local unit settings. Check for overrides or a failed service.")
        if mode != "active":
            with desk.locked() as state:
                self._activation_consent(state, ticket, consent)
            lifecycle.manager("enable", "--now", lifecycle.TIMER)
        with desk.locked() as state:
            self._activation_consent(state, ticket, consent)
            worker.validate_arm(state, ticket)
            require(lifecycle.observe()[0] == "active", "Timer not confirmed active. Check the user manager before retrying.")
            worker.authorize(state)

    def review(self):
        require(software(), "Install the distribution version of Restic first.")
        with desk.locked() as state:
            self.check(state)
            recipe = worker.reviewed(state)
        proposal = self.inspect(recipe["spec"])
        require(proposal["ticket"] == desk.digest(recipe), "Storage changed. Review mappings again.")
        return proposal

    def prove(self, ticket, consent):
        require(consent is True and ticket == self.review()["ticket"], "Review the current backup first.")
        return worker.prove(ticket)

    def kit(self):
        with desk.locked() as state:
            self.check(state)
        return Path(owner.kit()["kit"])

    def install_units(self, ticket, consent):
        with desk.locked() as state:
            self.check(state)
            require(consent is True and software() and not state.get("schedule"),
                    "Review before installing. Pause an existing schedule first.")
            worker.validate_arm(state, ticket)
            worker.install_files()