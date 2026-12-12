"""Inside a sandbox: hand a harness hai-context without handing it the key.

Some harnesses (Villani Code's `villani run`) take the API key only as a command-line
argument, which every process on the host can read in /proc, and send no custom header,
so their calls would also lose the background priority. This listens on a loopback port
inside the sandbox, forwards each POST to hai-context's bridged port with the bearer
token and the priority header added and the tier's body fields (`extra`) set, and runs
the harness with the key removed from its environment.

    python3 -I header_relay.py <listen port> <upstream port> <extra json> <background 0|1> -- cmd...

The key is read from `PRONIS_TOKEN`; `background` 1 sends the priority header a lane job
sends (`coder.py`). Stdlib only: it runs on the sandbox's system Python.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def handler(upstream: str, token: str, background: bool, extra: dict) -> type[BaseHTTPRequestHandler]:
    class Relay(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            body.update(extra)
            headers = {"Content-Type": "application/json", "Authorization": f"Bearer {token}"}
            if background:
                headers["x-pronis-priority"] = "background"
            request = urllib.request.Request(upstream + self.path, json.dumps(body).encode(), headers)
            try:
                # No timeout of its own: the harness's client and the cell's wall clock own that.
                reply = urllib.request.urlopen(request)
            except urllib.error.HTTPError as err:
                data = err.read()
                self.send_response(err.code)
                self.send_header("Content-Type", err.headers.get("Content-Type") or "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            with reply:
                # Passed on as it arrives, the connection's close ending it: a harness client times
                # out per read (Villani's after 300 s), so a reply held back until complete kills a
                # long generation the stream would have kept alive.
                self.send_response(reply.status)
                self.send_header("Content-Type", reply.headers.get("Content-Type") or "application/json")
                self.end_headers()
                while chunk := reply.read1(65536):
                    self.wfile.write(chunk)
                    self.wfile.flush()

        def log_message(self, format: str, *args: object) -> None:
            pass  # the harness's own output is the cell's log

    return Relay


def main(argv: list[str]) -> int:
    split = argv.index("--")
    listen, upstream_port, extra, background = int(argv[0]), int(argv[1]), json.loads(argv[2]), argv[3] == "1"
    env = dict(os.environ)
    # Both spellings leave the harness's environment; PRONIS_TOKEN wins when set.
    new_token, old_token = env.pop("PRONIS_TOKEN", None), env.pop("HAI_TOKEN", "")
    token = old_token if new_token is None else new_token
    server = ThreadingHTTPServer(("127.0.0.1", listen), handler(
        f"http://127.0.0.1:{upstream_port}", token, background, extra))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        return subprocess.run(argv[split + 1:], env=env, check=False).returncode
    finally:
        server.shutdown()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
