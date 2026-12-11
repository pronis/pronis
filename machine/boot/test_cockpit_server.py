import io
import json
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

import pytest

from machine.boot.cockpit_server import make_server
from machine.name import NAME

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


def get(port, path, host=None, token=None, header="x-pronis-token"):
    headers = {"Host": host or f"127.0.0.1:{port}"}
    if token is not None:
        headers[header] = token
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


def test_data_takes_the_token_under_the_new_header_spelling(served):
    assert get(served, "/data/snapshot.json", token=SECRET, header="x-hai-token") == (200, b'{"board": 1}')
    assert get(served, "/data/snapshot.json", token="wrong", header="x-hai-token")[0] == 401


def doctor_report(tmp_path, **row):
    """The report where the unit links it, holding the doctor's own row for a folder every checkout has."""
    report = tmp_path / "last.json"
    report.write_text(json.dumps({"generated_at": "2026-12-11T16:54:59+0100", "parts": [
        {"name": "background", "status": "up", "wired": True, "off": False, "output": "then", **row}]}))
    (tmp_path / "data" / "doctor.json").symlink_to(report)
    return report


def test_a_red_part_that_came_back_is_up_in_the_report_the_page_reads(served, tmp_path):
    """Through the real hai-doctor: the page read an outage's report for 85 minutes after it ended (2026-12-11)."""
    doctor_report(tmp_path, status="absent")
    status, body = get(served, "/data/doctor.json", token=SECRET)
    assert status == 200
    assert [(p["name"], p["status"]) for p in json.loads(body)["parts"]] == [("background", "up")]


@pytest.mark.parametrize("row, token", [
    ({"status": "up"}, SECRET), ({"status": "absent", "off": True}, SECRET), ({"status": "absent"}, "wrong")])
def test_nothing_red_or_no_token_runs_no_doctor(served, tmp_path, monkeypatch, row, token):
    ran = []
    monkeypatch.setattr("machine.boot.cockpit_server.subprocess.run", lambda *a, **k: ran.append(a))
    before = doctor_report(tmp_path, **row).read_bytes()
    assert get(served, "/data/doctor.json", token=token) == ((200, before) if token == SECRET else (401, b""))
    assert ran == []


def test_a_doctor_that_hangs_or_is_gone_still_serves_the_last_report(served, tmp_path, monkeypatch):
    before = doctor_report(tmp_path, status="absent").read_bytes()
    for error in (subprocess.TimeoutExpired("hai-doctor", 1), OSError("gone")):
        monkeypatch.setattr("machine.boot.cockpit_server.subprocess.run", mock.Mock(side_effect=error))
        assert get(served, "/data/doctor.json", token=SECRET) == (200, before)


def test_pages_asking_at_once_share_one_recheck(served, tmp_path, monkeypatch):
    report, ran = doctor_report(tmp_path, status="absent"), []

    def slow_doctor(*a, **k):
        ran.append(a)
        started.set()
        release.wait(5)
        report.write_text(report.read_text())  # still down, looked at just now

    started, release = threading.Event(), threading.Event()
    monkeypatch.setattr("machine.boot.cockpit_server.subprocess.run", slow_doctor)
    pages = [threading.Thread(target=get, args=(served, "/data/doctor.json"), kwargs={"token": SECRET}) for _ in range(3)]
    pages[0].start()
    assert started.wait(5)
    for page in pages[1:]:
        page.start()
    release.set()
    for page in pages:
        page.join(5)
    assert len(ran) == 1


def test_a_missing_token_file_refuses_data(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "snapshot.json").write_text("{}")
    server = make_server(0, str(tmp_path), tmp_path / "absent")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        assert get(server.server_port, "/data/snapshot.json", token="")[0] == 401
    finally:
        server.shutdown()


@mock.patch.dict(sys.modules)  # the copied package must not stay imported for the tests after it
@pytest.mark.parametrize("pkg", ["surface", "hai_surface"])
def test_addons_route_serves_only_what_an_enabled_addon_declares(tmp_path, monkeypatch, pkg):
    """`/addons/` goes through hai-surface's addon_routes.py against the real addons.py (D.152),
    under the package's name before and after rename R2."""
    import json
    import shutil
    from pathlib import Path

    real = Path(__file__).resolve().parents[2]
    root = tmp_path / "root"
    for rel in ("machine/addons/addons.py", "machine/install/companions.py", "machine/pronis_env.py"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(real / rel, root / rel)
    source = next(d for d in (real / "surface/src/surface", real / "surface/src/hai_surface")
                  if (d / "addon_routes.py").is_file())
    (root / "surface/src" / pkg).mkdir(parents=True)
    for name in ("addon_routes.py", "addon_seam.py", "pronis_env.py"):
        if (source / name).is_file():  # pronis_env.py arrived with the PRONIS_* readers
            shutil.copy(source / name, root / "surface/src" / pkg / name)
    (root / "surface/cockpit").mkdir()
    addon = tmp_path / "repos/hai-demo"
    (addon / "cockpit").mkdir(parents=True)
    (addon / "cockpit/demo.js").write_text("console.log(1)")
    (addon / "cockpit/secret.js").write_text("undeclared")
    (addon / "hai-addon.toml").write_text(
        'id = "demo"\ncore_api = 1\nname = "Demo"\nslots = ["surface"]\ntier = "supported"\n'
        '[[panels]]\nid = "demo"\ncategory = "world"\njs = "cockpit/demo.js"\n')
    catalogue = tmp_path / "catalogue.toml"
    catalogue.write_text('[addons.demo]\nrepo = "https://x/demo.git"\ncommit = ""\ndir = "hai-demo"\ndefault = true\n')
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("PRONIS_ADDONS_CATALOGUE", str(catalogue))
    monkeypatch.setenv("PRONIS_REPOS", str(tmp_path / "repos"))
    token_file = tmp_path / "token"
    token_file.write_text(SECRET)
    server = make_server(0, str(root / "surface/cockpit"), token_file)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_port
    try:
        assert get(port, "/addons/panels.json")[0] == 401
        status, body = get(port, "/addons/panels.json", token=SECRET)
        assert status == 200
        assert json.loads(body) == [{"addon": "demo", "id": "demo", "category": "world", "html": None,
                                     "js": "/addons/demo/demo.js", "css": None}]
        assert get(port, "/addons/demo/demo.js") == (200, b"console.log(1)")
        assert get(port, "/addons/demo/secret.js")[0] == 404
        assert get(port, "/addons/demo/..%2fhai-addon.toml")[0] == 404
        assert get(port, "/addons/demo/demo.js", host="evil.example:1")[0] == 403
    finally:
        server.shutdown()


@pytest.mark.parametrize("prefix, where", [("/companion-images/", "machine/install/companion-images"),
                                           ("/addon-art/", "machine/addons/art")])
def test_card_pictures_serve_only_their_flat_picture_folder(tmp_path, prefix, where):
    root = tmp_path / "root"
    (root / "surface/cockpit").mkdir(parents=True)
    folder = root / where
    folder.mkdir(parents=True)
    (folder / "app.png").write_bytes(b"\x89PNG app")
    (folder / "notes.txt").write_text("not a picture")
    (root / "machine/secret.png").write_bytes(b"outside the folder")
    token_file = tmp_path / "token"
    token_file.write_text(SECRET)
    server = make_server(0, str(root / "surface/cockpit"), token_file)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_port
    try:
        assert get(port, prefix + "app.png") == (200, b"\x89PNG app")
        for miss in ("notes.txt", "gone.png", "..%2fsecret.png", "../secret.png", "sub/app.png"):
            assert get(port, prefix + miss)[0] == 404, miss
        assert get(port, prefix + "app.png", host="evil.example:1")[0] == 403
    finally:
        server.shutdown()


def test_name_js_serves_the_display_name_without_a_token(served):
    status, body = get(served, "/name.js")
    assert status == 200
    assert body == f"export const NAME = {json.dumps(NAME)};\n".encode()
    assert get(served, "/name.js", host="evil.example:1")[0] == 403


def test_app_icons_serve_only_an_installed_companions_own_icon(tmp_path, monkeypatch):
    """The real companions table: Thunderbird's own icon is served (the box's snap or flatpak copy where one is
    installed, else the tarball icon the test puts in HOME), a row without `icon` and an unknown id are not."""
    import importlib.util
    from pathlib import Path
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path / "none"))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("companions_for_test", root / "machine/install/companions.py")
    comp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(comp)
    expected = comp.app_icon(next(r for r in comp.TABLE if r["id"] == "thunderbird"))
    if expected is None:
        expected = home / ".local/thunderbird/chrome/icons/default/default128.png"
        expected.parent.mkdir(parents=True)
        expected.write_bytes(b"\x89PNG tb")
    server = make_server(0, str(root / "surface/cockpit"), tmp_path / "token")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_port
    try:
        assert get(port, "/app-icons/thunderbird") == (200, expected.read_bytes())
        for miss in ("syncthing", "nope", "..%2fthunderbird"):
            assert get(port, "/app-icons/" + miss)[0] == 404, miss
        assert get(port, "/app-icons/thunderbird", host="evil.example:1")[0] == 403
    finally:
        server.shutdown()


def test_runs_as_the_unit_starts_it(tmp_path):
    """pronis-cockpit.service runs `python3 cockpit_server.py PORT DIR` from no particular folder: the
    repo root is not on sys.path, so an import of `machine.*` must put it there itself (2026-12-11 outage)."""
    script = Path(__file__).resolve().parent / "cockpit_server.py"
    probe = f"import runpy, sys; sys.argv = [{str(script)!r}]; runpy.run_path({str(script)!r}, run_name='not_main')"
    done = subprocess.run([sys.executable, "-I", "-c", probe], cwd=tmp_path, capture_output=True, text=True, timeout=30, check=False)
    assert done.returncode == 0, done.stderr
