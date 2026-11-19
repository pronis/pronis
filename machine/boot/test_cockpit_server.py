import io
import threading
import urllib.error
import urllib.request
from contextlib import redirect_stderr

import pytest

from machine.boot.cockpit_server import make_server

SECRET = "t0ken-for-the-test"


@pytest.fixture
def served(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "index.html").write_text("ok")
    (tmp_path / "data" / "snapshot.json").write_text('{"board": 1}')
    token_file = tmp_path / "token"
    token_file.write_text(SECRET + "\n")
    server = make_server(0, str(tmp_path), token_file)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port
    server.shutdown()


def get(port, path, host=None, token=None):
    headers = {"Host": host or f"127.0.0.1:{port}"}
    if token is not None:
        headers["x-hai-token"] = token
    try:
        with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers=headers)) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""


def test_the_request_log_never_carries_the_query(served):
    log = io.StringIO()
    with redirect_stderr(log):
        body = get(served, "/index.html?token=s3cret")[1]
    assert body == b"ok"
    assert "GET /index.html?" in log.getvalue()
    assert "s3cret" not in log.getvalue()


def test_a_foreign_host_gets_nothing_for_any_file(served):
    for path in ("/", "/index.html", "/data/snapshot.json"):
        assert get(served, path, host="evil.example", token=SECRET)[0] == 403
    assert get(served, "/index.html", host=f"evil.example:{served}")[0] == 403
    assert get(served, "/index.html", host=f"localhost:{served}")[0] == 200
    assert get(served, "/index.html", host="evil.example:28704")[0] == 403
    assert get(served, "/index.html", host="127.0.0.1")[0] == 403
    assert get(served, "/index.html", host="127.0.0.1.evil.example:28704")[0] == 403


def test_a_tunnel_on_another_local_port_is_served(served):
    """A host running its own cockpit tunnels a VM's to 28704 (VM run, 2026-11-19: 403)."""
    assert get(served, "/index.html", host="127.0.0.1:28704")[0] == 200


def test_data_needs_the_token(served):
    assert get(served, "/data/snapshot.json")[0] == 401
    assert get(served, "/data/snapshot.json", token="wrong")[0] == 401
    assert get(served, "/data/snapshot.json", token="")[0] == 401
    assert get(served, "//data/../data/snapshot.json")[0] == 401
    assert get(served, "/data/snapshot.json", token=SECRET) == (200, b'{"board": 1}')
    assert get(served, "/index.html")[0] == 200


def test_a_missing_token_file_refuses_data(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "snapshot.json").write_text("{}")
    server = make_server(0, str(tmp_path), tmp_path / "absent")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        assert get(server.server_port, "/data/snapshot.json", token="")[0] == 401
    finally:
        server.shutdown()
