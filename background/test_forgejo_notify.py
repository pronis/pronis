import json
import subprocess

import forgejo_notify as fn


def thread(id_, kind="Pull", title="Fix it", repo="hai/hai-os"):
    return {"id": id_, "unread": True, "repository": {"full_name": repo},
            "subject": {"type": kind, "title": title, "html_url": f"https://forge/{repo}/pulls/{id_}"}}


def test_each_new_issue_or_pull_is_announced_once(tmp_path):
    state = tmp_path / "seen.json"
    threads = [thread(1), thread(2, "Issue", "Broken"), thread(3, "Commit")]
    assert len(threads) == 3
    calls = []

    def send(title, body, urgency, **kw):
        calls.append((title, body, kw["app_name"]))

    sent = fn.announce(threads, fn.load_seen(state), send)
    fn.save_seen(state, sent)
    assert sent == {1, 2}
    assert calls == [("New pull request: Fix it", "hai/hai-os · https://forge/hai/hai-os/pulls/1", "Forgejo"),
                     ("New issue: Broken", "hai/hai-os · https://forge/hai/hai-os/pulls/2", "Forgejo")]
    assert json.loads(state.read_text()) == [1, 2]

    calls.clear()
    assert fn.announce(threads, fn.load_seen(state), send) == set()
    assert calls == []


def test_a_notice_that_fails_to_send_is_retried():
    def broken(*a, **kw):
        raise OSError("no surface")

    assert fn.announce([thread(7)], set(), broken) == set()


def test_server_takes_the_remote_host_and_its_stored_login(tmp_path):
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "remote", "add", fn.REMOTE, "https://forge.example/hai/hai-os.git"],
                   check=True)
    creds = tmp_path / "creds"
    creds.write_text("https://me:gh@github.com\nhttps://ann:p%40ss@forge.example\n")
    found = fn.server(repo, creds)
    assert found is not None
    base, auth = found
    assert base == "https://forge.example/api/v1"
    assert auth == "Basic " + __import__("base64").b64encode(b"ann:p@ss").decode()

    creds.write_text("https://me:gh@github.com\n")
    assert fn.server(repo, creds) is None
    assert fn.server(tmp_path, creds) is None


def test_a_refusal_names_forgejos_own_reason():
    import io
    import urllib.error

    body = io.BytesIO(b'{"message":"token does not have at least one of required scope(s): [read:notification]"}')
    exc = urllib.error.HTTPError("u", 403, "Forbidden", {}, body)  # type: ignore[arg-type]
    assert fn.refusal(exc) == "token does not have at least one of required scope(s): [read:notification]"
    assert fn.refusal(urllib.error.HTTPError("u", 401, "x", {}, io.BytesIO(b"<html>"))) == "no reason given"  # type: ignore[arg-type]
