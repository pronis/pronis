import io
import threading
import urllib.request
from contextlib import redirect_stderr
from http.server import ThreadingHTTPServer
import functools

from machine.boot.cockpit_server import Handler


def test_the_request_log_never_carries_the_query(tmp_path):
    (tmp_path / "index.html").write_text("ok")
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(tmp_path)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log = io.StringIO()
    try:
        with redirect_stderr(log):
            body = urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/index.html?token=s3cret").read()
    finally:
        server.shutdown()
    assert body == b"ok"
    assert "GET /index.html?" in log.getvalue()
    assert "s3cret" not in log.getvalue()
