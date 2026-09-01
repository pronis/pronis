# Sandbox dry run

Recorded from a conductor task's sandboxed Bash tool, 2026-08-31.

- `python3 --version`: Python 3.12.3
- `bwrap --unshare-all true`: fails — `execvp true: No such file or directory`
  (bubblewrap 0.9.0 installed at `/usr/bin/bwrap`). Same failure with no
  unshare flags at all, and with `--unshare-user` alone, so it is not
  specific to `--unshare-all`: bwrap cannot execute anything in this sandbox.
  Apparmor's unprivileged-userns restriction is the suspected cause — bwrap
  needs to create a namespace for its own sandboxing before it can exec the
  target, and that step is what's blocked.
- 127.0.0.1 servers started outside the current sandboxed call: **not**
  reachable from inside it, as expected. Confirmed directly: a
  `python3 -m http.server` backgrounded and disowned in one Bash call (so it
  outlives that call) answers `curl` with `http_code:000` / exit 7 from a
  later, separate Bash call — each call gets its own network namespace. A
  server started and curled within the *same* call is reachable
  (`http_code:200`), which is the control case, not the one being tested.
- `uv --version`: fails — `/snap/bin/uv` is a snap package, and
  `snap-confine` refuses to run inside this sandbox (`required permitted
  capability cap_dac_override not found in current capabilities`). uv is not
  runnable here.
