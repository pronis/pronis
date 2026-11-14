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
    base, auth, login = found
    assert login == "ann"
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


def pull_thread(id_, comment_id=None):
    t = thread(id_)
    t["subject"]["url"] = f"https://forge/api/v1/repos/hai/hai-os/issues/{id_}"
    if comment_id:
        t["subject"]["latest_comment_url"] = f"https://forge/api/v1/repos/hai/hai-os/issues/comments/{comment_id}"
        t["subject"]["latest_comment_html_url"] = f"https://forge/hai/hai-os/pulls/{id_}#issuecomment-{comment_id}"
    return t


def issue_thread(id_, comment_id):
    t = pull_thread(id_, comment_id)
    t["subject"]["type"], t["subject"]["title"] = "Issue", "Broken"
    return t


def test_a_collaborator_hears_only_comments_others_leave_on_what_they_opened():
    pulls = {"https://forge/api/v1/repos/hai/hai-os/issues/1": "ann",
             "https://forge/api/v1/repos/hai/hai-os/issues/2": "owner",
             "https://forge/api/v1/repos/hai/hai-os/issues/3": "ann",
             "https://forge/api/v1/repos/hai/hai-os/issues/6": "ann",
             "https://forge/api/v1/repos/hai/hai-os/issues/7": "ann"}
    comments = {"https://forge/api/v1/repos/hai/hai-os/issues/comments/10": "owner",
                "https://forge/api/v1/repos/hai/hai-os/issues/comments/20": "owner",
                "https://forge/api/v1/repos/hai/hai-os/issues/comments/30": "ann",
                "https://forge/api/v1/repos/hai/hai-os/issues/comments/60": "owner",
                "https://forge/api/v1/repos/hai/hai-os/issues/comments/70": "ann"}

    def get(url):
        who = pulls.get(url) or comments[url]
        return {"user": {"login": who}}

    threads = [pull_thread(1, 10),  # owner on ann's pull: heard
               pull_thread(2, 20),  # owner on his own pull: not ann's
               pull_thread(3, 30),  # ann on her own pull
               pull_thread(4),  # a pull opened, no comment
               thread(5, "Issue"),  # an issue opened, no comment
               issue_thread(6, 60),  # owner on ann's issue: heard
               issue_thread(7, 70)]  # ann on her own issue
    calls = []
    sent = fn.announce_replies(threads, set(), lambda title, body, *a, **k: calls.append((title, body)), "ann", get)
    assert sent == {"https://forge/api/v1/repos/hai/hai-os/issues/comments/10",
                    "https://forge/api/v1/repos/hai/hai-os/issues/comments/60"}
    assert calls == [("owner commented on your pull request: Fix it",
                      "hai/hai-os · https://forge/hai/hai-os/pulls/1#issuecomment-10"),
                     ("owner commented on your issue: Broken",
                      "hai/hai-os · https://forge/hai/hai-os/pulls/6#issuecomment-60")]
    assert fn.announce_replies(threads, sent, lambda *a, **k: calls.append(a), "ann", get) == set()


def test_admin_is_read_from_user_and_a_refused_user_is_not_admin():
    import io
    import urllib.error

    assert fn.is_admin(lambda path: {"login": "owner", "is_admin": True}) is True
    assert fn.is_admin(lambda path: {"login": "ann", "is_admin": False}) is False

    def refused(path):
        raise urllib.error.HTTPError(path, 403, "Forbidden", {}, io.BytesIO(b"{}"))  # type: ignore[arg-type]

    assert fn.is_admin(refused) is False
