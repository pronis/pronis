"""The cockpit's static server: `python3 -m http.server` minus the query in its log.

The window opens the page as `index.html?token=...`, and the stdlib server logs
every request line whole to stderr, so the journal kept the cockpit token.
Usage: cockpit_server.py PORT DIRECTORY (binds 127.0.0.1 only).

Two refusals, because loopback is reachable by more than the window: a `Host`
other than this server's own is a DNS-rebinding page (403, for every file), and
`data/` (the board snapshot) needs the cockpit's token (401).

`/addons/` is answered by hai-surface's `addon_routes.py` (D.152): the enabled
addons' panel list (token-gated) and only the panel files they declare. `/companion-images/<file>`
is a card picture from `machine/install/companion-images/` and `/addon-art/<file>` one from
`machine/addons/art/` (flat folders of png/webp/jpg; nothing else). `/app-icons/<companion>` is the icon of an
installed companion's own copy, for a row whose logo cannot ship (companions.py `app_icon`).

`data/doctor.json` is the doctor's last report; a red part in it is asked again before it is served, so a
part that came back is never shown as down.
"""

import functools
import hmac
import importlib.util
import io
import json
import posixpath
import re
import subprocess
import sys
import threading
import time
import urllib.parse
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # the unit runs this as a plain script
from machine.pronis_env import home as pronis_home  # noqa: E402

NAME_FILE = Path(__file__).resolve().parents[2] / "NAME"  # a plain script: machine.name is not importable here
QUERY = re.compile(r"\?\S*")
DOCTOR = Path(__file__).resolve().parents[1] / "doctor" / "hai-doctor"
DOCTOR_TIMEOUT_S = 30
RECHECK_EVERY_S = 10  # several pages (the window, a tab, a tunnel) share one recheck


# Same choice as the window (window.default_token_file): the cockpit's own
# token, else the pre-migration shared file on a box that has not re-run install.sh.
TOKEN_DIR = Path(str(pronis_home("config") / "tokens/cockpit")).expanduser()
TOKEN_LEGACY = Path(str(pronis_home("config") / "token")).expanduser()


def default_token_file() -> Path:
    return TOKEN_DIR if TOKEN_DIR.is_file() else TOKEN_LEGACY


def presented_token(headers) -> str:
    """The `x-pronis-token` or `x-hai-token` header, or an `Authorization: Bearer` value, else "" (senses/auth.py)."""
    value = (headers.get("x-pronis-token") or headers.get("x-hai-token") or "").strip()
    scheme, _, rest = (headers.get("authorization") or "").partition(" ")
    return value or (rest.strip() if scheme.lower() == "bearer" else "")


class Handler(SimpleHTTPRequestHandler):
    def send_head(self):
        # The DNS-rebinding guard is the host name; any port is allowed, since an SSH
        # tunnel from a machine already serving its own cockpit lands on another one.
        name, colon, port = (self.headers.get("Host") or "").rpartition(":")
        if name not in ("127.0.0.1", "localhost") or not (colon and port.isdigit()):
            self.send_error(HTTPStatus.FORBIDDEN)
            return None
        path = posixpath.normpath(urllib.parse.unquote(urllib.parse.urlsplit(self.path).path))
        if path == "/name.js":
            return self.name_answer()
        if path.startswith("/addons/"):
            return self.addon_answer()
        if path.startswith("/app-icons/"):
            return self.app_icon(path[len("/app-icons/"):])
        for prefix, folder in self.PICTURES.items():
            if path.startswith(prefix):
                return self.picture(folder, path[len(prefix):])
        if path.lstrip("/").split("/")[0] == "data" and not self.token_ok():
            self.send_error(HTTPStatus.UNAUTHORIZED)
            return None
        if path == "/data/doctor.json":
            self.recheck_doctor()
        return super().send_head()

    def recheck_doctor(self) -> None:
        """Have the doctor ask the report's red parts again. One that fails or hangs leaves the report, whose
        age the page shows."""
        report = (Path(self.directory) / "data/doctor.json").resolve()
        with self.server.recheck_lock:
            if time.monotonic() - self.server.rechecked_at < RECHECK_EVERY_S:
                return
            try:
                parts = json.loads(report.read_text(encoding="utf-8"))["parts"]
                if all(part["status"] == "up" or part.get("off") for part in parts):
                    return
                subprocess.run([str(DOCTOR), "--recheck", "--json", str(report)], stdout=subprocess.DEVNULL,
                               timeout=DOCTOR_TIMEOUT_S, check=False)
            except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
                self.log_error("doctor recheck: %s", error)
            self.server.rechecked_at = time.monotonic()

    def name_answer(self):
        """The system's display name as a module, so cockpit scripts import it (`NAME` file at the repo root)."""
        body = f"export const NAME = {json.dumps(NAME_FILE.read_text(encoding='utf-8').strip())};\n".encode()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/javascript")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")  # a rename shows on the next load
        self.end_headers()
        return io.BytesIO(body)

    def addon_answer(self):
        """An enabled addon's panel file or the panel list, decided by hai-surface's `addon_routes.py`.

        The cockpit directory is `<hai-os root>/surface/cockpit`, so the root is two up."""
        cockpit = Path(self.directory).resolve()
        # Loaded by path, so hai-surface's alias package cannot help: a checkout before rename R2 has the old folder.
        found = [p for p in (cockpit.parent / "src" / pkg / "addon_routes.py"
                             for pkg in ("surface", "hai_surface")) if p.is_file()]
        spec = importlib.util.spec_from_file_location("addon_routes", found[0]) if found else None
        if spec is None or spec.loader is None or not Path(spec.origin or "").is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return None
        routes = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(routes)
        status, kind, body = routes.respond(cockpit.parents[1], self.path, self.token_ok())
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")  # an enable or disable shows on the next load
        self.end_headers()
        return io.BytesIO(body)

    COMPANION_IMAGES = {".png": "image/png", ".webp": "image/webp", ".jpg": "image/jpeg"}
    #: URL prefix -> its flat picture folder under the composition root.
    PICTURES = {"/companion-images/": "machine/install/companion-images", "/addon-art/": "machine/addons/art"}

    def picture(self, where: str, name: str):
        """A Marketplace card picture. The folder is flat and the name is matched against its listing,
        so `..`, a subfolder or any other file type misses."""
        folder = Path(self.directory).resolve().parents[1] / where
        kind = self.COMPANION_IMAGES.get(Path(name).suffix)
        if not kind or "/" in name or not (folder / name).is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return None
        body = (folder / name).read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=3600")
        self.end_headers()
        return io.BytesIO(body)

    def app_icon(self, companion: str):
        """An installed companion's own icon (companions.py app_icon), for an app whose logo cannot ship. Only a row
        that names an `icon` answers, and only with the file its probes resolve to."""
        spec = importlib.util.spec_from_file_location(
            "hai_companions", Path(self.directory).resolve().parents[1] / "machine/install/companions.py")
        if spec is None or spec.loader is None or not Path(spec.origin or "").is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return None
        comp = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(comp)
        row = next((r for r in comp.table() if r["id"] == companion and r.get("icon")), None)
        found = comp.app_icon(row) if row else None
        if not found:
            self.send_error(HTTPStatus.NOT_FOUND)
            return None
        body = found.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", comp.ICON_TYPES[found.suffix])
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=3600")
        self.end_headers()
        return io.BytesIO(body)

    def token_ok(self) -> bool:
        presented = presented_token(self.headers)
        try:  # read per request: the file can be minted after the server starts
            secret = Path(self.server.token_file).read_text(encoding="utf-8").strip()
        except OSError:
            return False
        return bool(secret) and hmac.compare_digest(presented.encode(), secret.encode())

    def log_message(self, format, *args):
        super().log_message(format, *(QUERY.sub("?…", a) if isinstance(a, str) else a for a in args))


def make_server(port: int, directory: str, token_file=None) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), functools.partial(Handler, directory=directory))
    server.token_file = token_file or default_token_file()
    server.recheck_lock = threading.Lock()
    server.rechecked_at = float("-inf")
    return server


def main(port: int, directory: str) -> None:
    make_server(port, directory).serve_forever()


if __name__ == "__main__":
    main(int(sys.argv[1]), sys.argv[2])
