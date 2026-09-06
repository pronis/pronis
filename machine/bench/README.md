# machine/bench — measured, not assumed

## Does bwrap actually run here? (Bench X0, measured 2026-09-06)

Yes, and the recorded blocker that said otherwise was a misreading.

Measured by hand from an unsandboxed shell on `my-laptop` — Ubuntu
24.04.4 LTS, kernel 7.0.0-30-generic, bubblewrap 0.9.0 at `/usr/bin/bwrap`.
The other box (Arch/Omarchy) is a different measurement and is not covered
here; the AppArmor sysctl below is a Debian/Ubuntu patch that does not exist
there at all.

### The blocker was an empty filesystem, not a permission denial

`machine/DRYRUN.md` recorded, on 2026-08-31, that `bwrap --unshare-all true`
fails and concluded "bwrap cannot execute anything in this sandbox", with
AppArmor's unprivileged-userns restriction as the suspected cause. The command
does fail, and so do the two controls that note cites, but all three fail for a
mundane reason the error message states outright:

```
$ bwrap --unshare-all true      ; # exit 1
bwrap: execvp true: No such file or directory
$ bwrap true                    ; # exit 1 — same
$ bwrap --unshare-user true     ; # exit 1 — same
```

`execvp: No such file or directory` is ENOENT — a missing file, not EPERM.
bwrap always creates a fresh mount namespace, so with no bind arguments the
sandbox has an empty root and there is no `true` inside it to exec. The three
probes agreeing was read as "the unshare flag is irrelevant, so it must be the
kernel"; they agree because none of them mounted a filesystem. Bind one and the
same command passes:

```
$ bwrap --unshare-all --ro-bind / / /bin/true   ; # exit 0
```

AppArmor's restriction is in fact **on** here and does not block this:
`/proc/sys/kernel/apparmor_restrict_unprivileged_userns` is present and set to
`1`, `unprivileged_userns_clone` is `1`, and `/etc/apparmor.d/bwrap` exists —
bwrap is profiled rather than denied (the profile was installed 2026-08-08 for
exactly this reason). So the sysctl being `1` is not evidence of a block. Read
the errno, not the sysctl.

### `sandbox.py` executes for real, and the containment holds

Until now `sandbox.py` had only ever been asserted at the argv level. Run for
real via `bwrap_run` over a scratch repo copy under `/var/tmp`:

| Check | Result |
| --- | --- |
| `bwrap_run(["/bin/true"], repo)` | exit 0, no stderr |
| Mount set inside | exactly `bin dev etc lib lib64 proc repo sbin tmp usr` |
| Working dir and repo | `/repo`, the copy's own file readable |
| Writes | land in the copy and are visible to the host afterwards |
| `$HOME` | gone — `cat ~/.claude/CLAUDE.md` returns `No such file or directory` |
| Network under `--unshare-net` | none — `getent hosts github.com` returns rc 2 |
| `SandboxRefused` | fires on `~/Documents/vault`, naming the offending root |

The `$HOME` result is the one worth reading twice: it is ENOENT rather than a
permission error, because home is not mounted at all. There is nothing to
deny access to.

### bwrap does nest inside a conductor child's sandbox

`RULES.md` (Tool notes, "verified RUN-26") said bwrap cannot exec inside a
task's sandbox and told authors not to design tests around nested sandboxing.
That followed from the DRYRUN.md misreading above, and a landed test file in
this repo already contradicted it: `test_sandbox_escape.py` probes bwrap for
real (`_bwrap_probe_reason` runs a trivial `bwrap_argv` and reports the failure
text unless it exits 0) and skips its live half when the probe fails. The
conductor child that wrote it reported all five live checks running and
`conftest.py`'s live-skip counter at 0 — from inside its own sandbox.

That is a report, so it was re-checked directly rather than taken on trust:
from a sandboxed Claude Code Bash call with its own user and network namespace
(`/proc/self/ns/user`, `/proc/self/ns/net` both distinct from the host's), both
`bwrap --unshare-all --ro-bind / / /bin/true` and a full hand-written
`bwrap_argv`-shaped invocation — every `--unshare-*` flag this module passes,
`--proc`, `--dev`, `--tmpfs`, the ro-binds, the merged-`/usr` symlinks, the
repo `--bind`, `--clearenv` — exit 0 and read the bound repo from `/repo`.
bwrap nests. `sandbox.py`, `candidate.py`, `test_sandbox_escape.py` and
`RULES.md` are corrected in the same change as this note; the `PROGRESS.md`
entries that repeat the old claim are left as written, being a dated log of
what was believed at the time.

The practical consequence: `HarnessCandidate` and `plan.py` are not restricted
to an unsandboxed parent. A conductor task can run a bench cell. What still
keeps live `claude -p` out of the test suite is cost, not capability.
