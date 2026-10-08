"""The cockpit's static server: `python3 -m http.server` minus the query in its log.

The window opens the page as `index.html?token=...`, and the stdlib server logs
every request line whole to stderr, so the journal kept the cockpit token.
Usage: cockpit_server.py PORT DIRECTORY (binds 127.0.0.1 only).
"""

import functools
import re
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

QUERY = re.compile(r"\?\S*")


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        super().log_message(format, *(QUERY.sub("?…", a) if isinstance(a, str) else a for a in args))


def main(port: int, directory: str) -> None:
    handler = functools.partial(Handler, directory=directory)
    ThreadingHTTPServer(("127.0.0.1", port), handler).serve_forever()


if __name__ == "__main__":
    main(int(sys.argv[1]), sys.argv[2])
