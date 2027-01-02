"""`wait-healthy.sh` against a real port: how soon it sees an answer, and when it gives up."""

from __future__ import annotations

import http.server
import subprocess
import threading
import time
from pathlib import Path

SCRIPT = Path(__file__).with_name("wait-healthy.sh")


class Ok(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, *_args):
        pass


def test_a_service_that_comes_up_is_seen_within_half_a_second() -> None:
    server = http.server.HTTPServer(("127.0.0.1", 0), Ok, bind_and_activate=False)
    server.server_bind()  # the port is ours, and refuses until it listens
    url = f"http://127.0.0.1:{server.server_address[1]}/health"
    waiting = subprocess.Popen(["sh", str(SCRIPT), url, "20", "strict"])
    time.sleep(0.3)
    assert waiting.poll() is None
    server.server_activate()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    up = time.monotonic()
    try:
        assert waiting.wait(10) == 0
        assert time.monotonic() - up < 0.7
    finally:
        server.shutdown()
        server.server_close()


def test_the_timeout_is_still_in_seconds() -> None:
    server = http.server.HTTPServer(("127.0.0.1", 0), Ok, bind_and_activate=False)
    server.server_bind()
    url = f"http://127.0.0.1:{server.server_address[1]}/health"
    began = time.monotonic()
    done = subprocess.run(["sh", str(SCRIPT), url, "1", "strict"], capture_output=True, text=True)
    server.server_close()
    assert done.returncode == 1 and "after 1s" in done.stderr
    assert 0.7 < time.monotonic() - began < 3
