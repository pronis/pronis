"""The cockpit's static server: `python3 -m http.server` minus the query in its log.

The window opens the page as `index.html?token=...`, and the stdlib server logs
every request line whole to stderr, so the journal kept the cockpit token.
Usage: cockpit_server.py PORT DIRECTORY (binds 127.0.0.1 only).

Two refusals, because loopback is reachable by more than the window: a `Host`
other than this server's own is a DNS-rebinding page (403, for every file), and
`data/` (the board snapshot) needs the cockpit's token (401).
"""

import functools
import hmac
import posixpath
import re
import sys
import urllib.parse
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

QUERY = re.compile(r"\?\S*")


# Same choice as the window (hai_window.default_token_file): the cockpit's own
# token, else the pre-migration shared file on a box that has not re-run install.sh.
TOKEN_DIR = Path("~/.config/hai/tokens/cockpit").expanduser()
TOKEN_LEGACY = Path("~/.config/hai/token").expanduser()


def default_token_file() -> Path:
    return TOKEN_DIR if TOKEN_DIR.is_file() else TOKEN_LEGACY


def presented_token(headers) -> str:
    """The `x-hai-token` header, or an `Authorization: Bearer` value, else "" (hai-senses/auth.py)."""
    value = (headers.get("x-hai-token") or "").strip()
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
        if path.lstrip("/").split("/")[0] == "data" and not self.token_ok():
            self.send_error(HTTPStatus.UNAUTHORIZED)
            return None
        return super().send_head()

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
    return server


def main(port: int, directory: str) -> None:
    make_server(port, directory).serve_forever()


if __name__ == "__main__":
    main(int(sys.argv[1]), sys.argv[2])
