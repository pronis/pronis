# Sandbox dry run

Recorded from a conductor task's sandboxed Bash tool, 2026-08-31.

- `python3 --version`: Python 3.12.3
- `bwrap --unshare-all true`: fails — `execvp true: No such file or directory`
  (bubblewrap 0.9.0 installed at `/usr/bin/bwrap`). Same failure with no
  unshare flags at all, and with `--unshare-user` alone.
  **Corrected 2026-09-06 — this was misread.** The conclusion recorded here was
  "bwrap cannot execute anything in this sandbox", with AppArmor's
  unprivileged-userns restriction as the suspected cause. It is neither. The
  error is ENOENT, not EPERM: bwrap always creates a fresh mount namespace, so a
  command that binds nothing has an empty root and no `true` to exec. That is
  also why all three variants fail identically — none of them mounted anything.
  `bwrap --unshare-all --ro-bind / / /bin/true` exits 0, here and inside a
  task's sandbox. See `machine/bench/README.md`.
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
