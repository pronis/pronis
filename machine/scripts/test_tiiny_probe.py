"""tiiny_probe.py against a fake Tiiny shaped from the third-party clients (a guess, as
context's own fake is, until a real unit has answered)."""

import ipaddress
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import ClassVar

import pytest

import tiiny_probe

KEY = "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0"


class FakeTiiny(BaseHTTPRequestHandler):
    running: ClassVar[list[str]] = ["Qwen3-8B"]
    busy = threading.Lock()

    def log_message(self, format, *args):
        pass

    def _send(self, status, payload, kind="application/json"):
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/device.json":
            return self._send(200, {"serial_number": "T-1"})
        if self.headers.get("authorization") != f"Bearer {KEY}":
            return self._send(401, {"error": {"message": f"bad key {self.headers.get('authorization')}"}})
        if self.path.startswith("/api/v1/models/running"):
            return self._send(200, {"instances": {"running": [
                {"model_id": m, "type": "main"} for m in self.running]}})
        if self.path.startswith("/api/v1/models/"):
            return self._send(200, {"data": [{"id": "Qwen3-8B", "type": "main"},
                                             {"id": "Qwen3-30B", "type": "main"}]})
        if self.path == "/v1/models":
            return self._send(200, {"data": [{"id": m} for m in self.running]})
        self._send(404, {})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        if self.path.endswith("/launch"):
            return self._send(404, {})
        if self.path.endswith("/start"):
            type(self).running = [*self.running, "Qwen3-30B"]
            return self._send(200, {"ok": True})
        if body["model"] not in self.running:
            return self._send(400, {"error": {"message": "model not running"}})
        if not self.busy.acquire(blocking=False):
            return self._send(200, {"code": 150004, "message": "busy"})
        # Freed before the answer is sent: a client that has its answer must find the box free, or the
        # probe's next call raced this thread's release and read "busy" (flaky under a loaded gate).
        try:
            if body["max_tokens"] == 64:
                time.sleep(0.3)
        finally:
            self.busy.release()
        if body.get("stream"):
            chunks = [{"choices": [{"delta": {"content": "Rivers"}}]},
                      {"choices": [], "usage": {"completion_tokens": 1}}]
            raw = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
            return self._send(200, raw.encode(), "text/event-stream")
        self._send(200, {"choices": [{"message": {"content": "Rivers"}}],
                         "usage": {"completion_tokens": body["max_tokens"]}})


@pytest.fixture
def box(monkeypatch, tmp_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeTiiny)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    monkeypatch.setattr(tiiny_probe, "USB_NET", ipaddress.ip_network("127.0.0.0/8"))
    monkeypatch.setattr(tiiny_probe, "DEVICE_PORT", port)
    monkeypatch.setattr(FakeTiiny, "running", ["Qwen3-8B"])
    (tmp_path / "boxes.json").write_text(json.dumps(
        {"boxes": {"tiiny": {"url": f"http://127.0.0.1:{port}"}}}))
    (tmp_path / "box-tiiny").write_text(KEY + "\n")
    monkeypatch.setenv("PRONIS_BOXES_FILE", str(tmp_path / "boxes.json"))
    monkeypatch.setenv("PRONIS_BOX_KEY_DIR", str(tmp_path))
    yield tmp_path
    server.shutdown()


def test_every_open_point_gets_an_answer_and_the_key_is_never_shown(box, capsys):
    assert tiiny_probe.main(["--box", "tiiny", "--load", "Qwen3-30B"]) == 0
    out = capsys.readouterr().out
    report = json.loads(out)
    assert KEY not in out
    assert report["device"]["status"] == 200
    assert report["models"]["installed"] == ["Qwen3-8B", "Qwen3-30B"]
    assert set(report["load"]["verbs"]) == {"launch", "start"}
    assert report["load"]["loaded"] is True
    assert report["host_header"]["needed"] is False
    assert report["stream"]["usage"] == {"completion_tokens": 1}
    assert 150004 in report["two_at_once"]["codes"]
    assert report["speed"]["tokens_per_second"] > 0


def test_a_refused_key_is_scrubbed_from_what_the_box_echoes(box, capsys):
    (box / "box-tiiny").write_text("a-wrong-key-123\n")
    tiiny_probe.main(["--box", "tiiny"])
    out = capsys.readouterr().out
    assert json.loads(out)["catalogue"]["status"] == 401
    assert "stopped" in json.loads(out)
    # The fake echoes the key it was sent, as a careless box could.
    assert "a-wrong-key-123" not in out


def test_an_address_off_the_usb_link_is_refused_before_any_call(box, monkeypatch):
    monkeypatch.setattr(tiiny_probe, "USB_NET", ipaddress.ip_network("172.16.0.0/12"))
    with pytest.raises(SystemExit, match="not plain HTTP on the USB link"):
        tiiny_probe.main(["--box", "tiiny"])
