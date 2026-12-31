"""One turn, one candidate, one row: the whole v1 loop.

reconstruct -> check the repo out at the start SHA into a writable copy -> run the
candidate -> score the *end state* by re-executing the repo's own
`.conductor-check` and, where the golden commit changed tests, those tests (see
`score`) -> append a
row to `results.jsonl`, which is where the router reads.

Scoring never replays the transcript. A candidate that solves the task a different
way scores the same as one that reproduces the golden patch, which is the point.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from pathlib import Path

from candidate import Candidate, StubCandidate
from reconstruct import Reconstructed, is_golden_test, reconstruct_task, reconstruct_turn, safe_tracking_path, turns
from sandbox import SandboxRefused, bwrap_run, denied_root

RESULTS = Path(__file__).resolve().parent / "results.jsonl"
GATE = ".conductor-check"
#: Caches a candidate's own test or lint run leaves, and a harness's own state (Villani Code's
#: repo map and sessions): derived, never its work. A start commit that does not ignore them
#: would commit them into the grade (pytest's README failed prettier) and count them as its files.
RUN_CACHES = (".pytest_cache", ".ruff_cache", ".villani", ".villani_code")
# Characters of a failing gate's output kept in its row: enough for the failure summary.
GATE_TAIL = 2000
# Seconds a gate run or the golden tests may take before their process group is
# killed and the grade fails: a leg that hangs (a deadlocked player, measured
# 2026-10-23) would otherwise stall the whole bench. Gates here take minutes.
CHECK_TIMEOUT = 3600
# The copy is scratch, so an identity is needed and none of his is used.
GIT_ID = ["-c", "user.name=pronis-bench", "-c", "user.email=bench@localhost"]
# Host git runs over a `.git` the candidate wrote: its fsmonitor and hooks would run as him.
GIT_SAFE = ["-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null"]
# What `uv sync` in a gate contacts: the index and its file host. sandbox.py hands this list to
# the child but enforces nothing by host (its docstring): what holds is the mount set and an
# environment with no token in it.
EGRESS = ("pypi.org", "files.pythonhosted.org")
# Where the sandbox finds `uv`, which lives under the owner's home on both boxes.
SANDBOX_BIN = "/opt/pronis-bin"
# Gate inputs a copied-in link may name: a sibling is bound only if one of these mentions it.
_MANIFESTS = (GATE, "uv.lock", "pyproject.toml")
# v1 wrote {model, task_type, repo, turn_id, resolved, fidelity, cost_usd, turns, ts}.
# v2 adds the observables that rank passing variants instead of just gating them.
SCHEMA = 2


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *GIT_SAFE, "-C", str(repo), *args], capture_output=True, text=True, check=check
    )


def _link_targets(copy: Path) -> list[Path]:
    """The host paths the copy's links name that the gate may read: `_link_ignored`'s links
    inside it, and the siblings `_link_siblings` put beside it that a manifest mentions (the
    rest of the owner's checkouts stay unmounted). An `.env*` file is never one of them."""
    manifests = "".join((copy / m).read_text(errors="replace") for m in _MANIFESTS if (copy / m).is_file())
    links = [(e, True) for e in copy.parent.iterdir() if e.is_symlink()]
    for root, dirs, files in os.walk(copy):
        dirs[:] = [d for d in dirs if d != ".git"]
        links += [(Path(root, n), False) for n in (*dirs, *files) if Path(root, n).is_symlink()]
    found = []
    for link, sibling in links:
        target = link.resolve()
        if not target.exists() or target.name.startswith(".env") or copy in (target, *target.parents):
            continue
        if (sibling and link.name not in manifests) or denied_root(target):
            continue
        found.append(target)
    return found


def _interpreter_roots(exe: str) -> list[Path]:
    """The trees outside `/usr` a program needs to start: a venv's own, and the
    interpreter it points at (a uv-managed python lives under the owner's home)."""
    path = Path(exe)
    if not path.is_absolute():
        return []
    roots = [path.parent.parent, Path(os.path.realpath(path)).parent.parent]
    if path.is_symlink():
        # uv names its pythons through a symlinked directory (`cpython-3.12-…`): a link can
        # not be mounted, so the directory holding it and its target is.
        hop = Path(os.path.normpath(path.parent / os.readlink(path)))
        roots += [a.parent for a in hop.parents if a.is_symlink()]
    # A link to `/bin/python3` leads to `/`, as `/bin` is itself a link: the system's own, mounted already.
    return [r for r in dict.fromkeys(roots) if not r.is_relative_to("/usr") and r != Path("/")]


def _uv() -> Path | None:
    """The first `uv` on PATH that is uv itself. `/snap/bin/uv` is a link to `snap`, which
    runs nothing in a sandbox, and the systemd user PATH lists it before ~/.local/bin."""
    for directory in os.environ.get("PATH", "").split(os.pathsep):
        candidate = Path(directory or ".") / "uv"
        if candidate.is_file() and os.access(candidate, os.X_OK) and candidate.resolve().name == "uv":
            return candidate.resolve()
    return None


def _check(
    argv: list[str],
    cwd: Path,
    env: Mapping[str, str] | None = None,
    *,
    egress: tuple[str, ...] = (),
    timeout: int | None = None,
) -> subprocess.CompletedProcess:
    """A gate or test run over code the candidate wrote, in `sandbox.py`: the copy writable
    at its own path (the gate finds itself by directory name), what it links to read-only,
    and only `env` beside PATH and a tmpfs HOME — no token. Killed with everything it started
    after `CHECK_TIMEOUT`; a killed run fails, its output ending in why."""
    copy = Path(cwd).resolve()
    timeout = timeout or CHECK_TIMEOUT
    # Normalised, as only the venv's own tree is mounted: a `..` in it would not resolve.
    argv = [os.path.normpath(argv[0]) if os.path.isabs(argv[0]) else argv[0], *argv[1:]]
    linked = _link_targets(copy)
    # pronis's gate runs on its linked engine's venv, so that venv's interpreter is mounted too.
    programs = [*argv[:1], *(str(t / ".venv/bin/python") for t in linked if (t / ".venv/bin/python").exists())]
    binds = [copy.parent, *linked, *(r for p in programs for r in _interpreter_roots(p))]
    ro = [(b, str(b)) for b in dict.fromkeys(b for b in binds if copy not in b.parents)]
    uv = _uv()
    if uv:
        # Also where the sidecars' gates call it, `$HOME/.local/bin/uv`, with HOME the tmpfs below.
        ro += [(uv, f"{SANDBOX_BIN}/uv"), (uv, "/tmp/.local/bin/uv")]
    sandbox_env = {"PATH": f"{SANDBOX_BIN}:/usr/bin:/bin:/usr/sbin:/sbin", "HOME": "/tmp", **(env or {})}
    inside = ["/bin/sh", "-c", 'cd "$1" && shift && exec "$@"', "sh", str(copy), *argv]
    try:
        return bwrap_run(inside, copy, egress, env=sandbox_env, ro_binds=ro, rw_binds=[(copy, str(copy))], timeout=timeout)
    except subprocess.TimeoutExpired as hung:
        return subprocess.CompletedProcess(
            argv, -9, hung.stdout or "", f"{hung.stderr or ''}\nkilled: still running after {timeout} s\n")


def checkout(
    repo: Path, start_sha: str, dest: Path, overlay: dict[str, bytes] | None = None
) -> Path:
    """A writable clone of `repo`, detached at `start_sha`, with `overlay` laid on
    top — the uncommitted working state a turn's file-history recovers. Runs in the
    unsandboxed parent, before any bwrap sandbox is built around `dest`. Only `start_sha`'s
    history is fetched: a clone keeps every branch, and the agent could read the fix it is
    graded on (`git log main`). `score` fetches the golden commit once the agent is done."""
    dest.mkdir(parents=True, exist_ok=True)
    _git(dest, "init", "--quiet")
    _git(dest, "fetch", "--quiet", "--no-tags", str(Path(repo).resolve()), start_sha)
    _git(dest, "checkout", "--quiet", "--detach", start_sha)
    for tracking_path, content in (overlay or {}).items():
        target = safe_tracking_path(dest, tracking_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    return dest


def golden_patch(repo: Path, start_sha: str, golden_commit: str) -> str:
    """The known-good diff — the reference, never the grader."""
    return _git(repo, "diff", f"{start_sha}..{golden_commit}").stdout


def _changed_files(repo: Path, commit: str) -> set[str]:
    """Paths touched by `commit`, relative to its own parent."""
    out = _git(repo, "show", "--name-only", "--pretty=format:", commit).stdout
    return {line for line in out.split() if line}


def _drop_run_caches(repo_copy: Path) -> None:
    for cache in [p for name in RUN_CACHES for p in repo_copy.rglob(name) if p.is_dir()]:
        shutil.rmtree(cache, ignore_errors=True)


def _diff_stat(repo_copy: Path) -> tuple[set[str], int]:
    """Files touched and total added+deleted lines in the copy's staged diff
    against HEAD (the start SHA the copy was checked out at) — the candidate's
    own change, before `score()`'s commit folds it into history."""
    _git(repo_copy, "add", "-A")
    out = _git(repo_copy, "diff", "--cached", "--numstat").stdout
    files: set[str] = set()
    lines = 0
    for row in out.splitlines():
        parts = row.split("\t")
        if len(parts) != 3:
            continue
        added, removed, path = parts
        files.add(path)
        for count in (added, removed):
            if count.isdigit():
                lines += int(count)
    return files, lines


def _overlap(candidate_files: set[str], golden_files: set[str]) -> tuple[float | None, float | None]:
    """Precision/recall of `candidate_files` against `golden_files` — `None` where
    the denominator is empty rather than a misleading 0.0 or 1.0."""
    if not candidate_files or not golden_files:
        return None, None
    hit = len(candidate_files & golden_files)
    return hit / len(candidate_files), hit / len(golden_files)


def score(
    repo_copy: Path,
    golden_commit: str | None = None,
    source: Path | None = None,
    *,
    baseline: Iterable[str] = (),
    reference: bool = False,
    gate_output: list[str] | None = None,
) -> tuple[bool, str, list[str] | None]:
    """`(passed, grader, gate_failing)`. Where the golden commit changed test files
    the grade is fail-to-pass: the gate (no regressions) AND those tests, checked
    out onto the end state, must pass. A gate alone is not a grade — the start
    state of a past turn usually passes it, so a candidate that changes nothing
    would "resolve". With no golden test file it falls back to the gate alone
    ("gate-only"). `source` is the repo the copy came from; its `.venv` runs the
    golden tests.

    A gate replayed at a past commit fails tests that read today's box (a live
    `~/.claude/CLAUDE.md`, a sidecar at today's HEAD, a home path in a config), so
    a regression is pass-to-pass, as in SWE-bench: a test the gate fails that is
    not in `baseline`, the tests it failed on the golden patch in this same copy.
    `reference` grades the golden patch itself: its failing tests become that
    baseline (`gate_failing`) instead of failing it. A gate that fails without
    naming a test or a lint finding (a lock, a dirty tree) has no baseline:
    `gate_failing` is None and the grade fails. The output tail of whatever failed
    the grade, the gate or the golden tests, is appended to `gate_output`, so a
    grade can be read without replaying it."""
    _drop_run_caches(repo_copy)
    # A gate may guard against a dirty tree, so the candidate's work is committed
    # first — the same shape as a session ending in a commit.
    _git(repo_copy, "add", "-A")
    _git(repo_copy, *GIT_ID, "commit", "--quiet", "--allow-empty", "-m", "candidate", check=False)
    tests = []
    if golden_commit:
        if source:
            # The copy was cut at the start commit (`checkout`); the grade needs the fix's tests.
            _git(repo_copy, "fetch", "--quiet", "--no-tags", str(Path(source).resolve()), golden_commit)
        tests = [p for p in _changed_files(repo_copy, golden_commit) if is_golden_test(p)]
    grader = "fail-to-pass" if tests else "gate-only"
    gate = repo_copy / GATE
    if source:
        _link_siblings(Path(source), repo_copy)
        _link_ignored(Path(source), repo_copy)
    failing: list[str] | None = []
    # The gate is the slow half (minutes for pronis). Where it builds no venv the
    # golden tests run on the same interpreter either side of it, so they run first
    # and a candidate failing them never waits for it. `gate_failing` is then None.
    early = bool(tests) and not reference and not (repo_copy / "pyproject.toml").exists()
    if early:
        passed = _golden_tests_pass(repo_copy, golden_commit, tests, source, baseline, gate_output)
        # Back to the candidate's commit: the gate fails a dirty tree.
        _git(repo_copy, "reset", "--quiet", "--hard", "HEAD")
        _git(repo_copy, "clean", "-fdq")
        if not passed:
            return False, grader, None
    if gate.is_file():
        done = _check([str(gate)], repo_copy, egress=EGRESS)
        if done.returncode != 0:
            failing = _failed_tests(done.stdout + done.stderr)
            if gate_output is not None:
                gate_output.append((done.stdout + done.stderr)[-GATE_TAIL:])
            legs = _failed_legs(done.stdout)
            if legs is not None:
                if not _legs_pass_alone(gate, repo_copy, [leg for leg in legs if leg != "python"], gate_output):
                    return False, grader, None
                if "python" not in legs:
                    failing = []
            if failing is None or not (reference or set(failing) <= set(baseline)):
                return False, grader, failing
    elif not tests:
        return False, grader, failing
    if not tests or early:
        return True, grader, failing
    # A golden test the gate fails on the golden patch too reads the box, not the
    # change: as in SWE-bench it is not fail-to-pass.
    skip = (failing or []) if reference else list(baseline)
    return _golden_tests_pass(repo_copy, golden_commit, tests, source, skip, gate_output), grader, failing


def _golden_tests_pass(
    repo_copy: Path,
    golden_commit: str,
    tests: list[str],
    source: Path | None,
    skip: Iterable[str],
    output: list[str] | None = None,
) -> bool:
    """Whether the golden commit's test files pass on the copy's end state, less
    the nodeids in `skip`. All of them skipped leaves pytest nothing to collect,
    and that fails. The files are put back as they were after, so the row's
    `tree_dirty` reports what the gate left, not the grader's own checkout."""
    # SWE-bench's shape: the reference *tests* land on the candidate's end state.
    _git(repo_copy, "checkout", golden_commit, "--", *tests, check=False)
    # The gate's `uv sync` builds the copy its own venv; the source's holds the source
    # installed editable, so its `src/` would shadow the candidate's without PYTHONPATH.
    venvs = [repo_copy / ".venv/bin/python"] + ([Path(source) / ".venv/bin/python"] if source else [])
    python = next((str(v) for v in venvs if v.exists()), sys.executable)
    # No bytecode or cache left behind for `tree_dirty` or a dirty-tree gate to see.
    env = {"PYTHONDONTWRITEBYTECODE": "1"}
    if (repo_copy / "src").is_dir():
        env["PYTHONPATH"] = str(repo_copy / "src")
    deselect = [arg for nodeid in skip if nodeid.split("::")[0] in tests for arg in ("--deselect", nodeid)]
    done = _check([python, "-m", "pytest", "-q", "-p", "no:cacheprovider", *deselect, *tests], repo_copy, env)
    _git(repo_copy, "reset", "--quiet", "HEAD", "--", *tests, check=False)
    for path in tests:
        if _git(repo_copy, "cat-file", "-e", f"HEAD:{path}", check=False).returncode == 0:
            _git(repo_copy, "checkout", "HEAD", "--", path)
        else:
            (repo_copy / path).unlink(missing_ok=True)
    if done.returncode != 0 and output is not None:
        output.append((done.stdout + done.stderr)[-GATE_TAIL:])
    return done.returncode == 0


def _failed_tests(output: str) -> list[str] | None:
    """The nodeids of pytest's `FAILED`/`ERROR` summary lines, and one id per ruff
    finding, or None when the output names none: the gate then failed on
    something other than a test or a lint finding.

    Past commits often carry lint debt, and a gate stops at ruff before pytest, so
    a ruff finding is a baselined failure like a test. It is named by file and
    rule, numbered per occurrence (`ruff a.py E501 #2`): line numbers shift with
    any edit above them, while a new finding of a rule in a file still adds an id."""
    found = {
        line.split(" - ", 1)[0].split(" ", 1)[1]
        for line in output.splitlines()
        if line.startswith(("FAILED ", "ERROR ")) and " " in line.split(" - ", 1)[0]
    }
    lines = output.splitlines()
    seen: dict[tuple[str, str], int] = {}
    for above, line in zip(["", *lines], lines):
        # ruff's full format: "E501 Line too long" then "  --> path:line:col".
        where = _RUFF_ARROW.match(line)
        rule = _RUFF_RULE.match(above)
        if where and rule:
            key = (where.group(1), rule.group(1))
            seen[key] = seen.get(key, 0) + 1
            found.add(f"ruff {key[0]} {key[1]} #{seen[key]}")
    return sorted(found) or None


def _failed_legs(output: str) -> list[str] | None:
    """The legs a gate that runs them at once (surface's) names on its closing
    `FAIL: cockpit python` line, or None for a gate that does not."""
    if "--- running at once:" not in output:
        return None
    closing = [m.group(1).split() for m in _LEGS_FAILED.finditer(output)]
    return closing[-1] if closing else None


def _legs_pass_alone(gate: Path, repo_copy: Path, legs: list[str], gate_output: list[str] | None) -> bool:
    """Whether each leg passes run on its own, one after another. Browser legs run
    at once stall each other's page timers and fail with no test named; alone,
    a leg fails only on what it grades. A leg failing alone also fails the grade,
    even where the python leg's named failures are all baselined. The gate's own
    dirty-tree check never ran (it stops at a failed leg), so it is checked here."""
    for leg in legs:
        done = _check([str(gate), leg], repo_copy, egress=EGRESS)
        if done.returncode != 0:
            if gate_output is not None:
                gate_output.append((done.stdout + done.stderr)[-GATE_TAIL:])
            return False
    dirty = _git(repo_copy, "status", "--porcelain").stdout.strip()
    if dirty and gate_output is not None:
        gate_output.append(f"the gate left the tree dirty: {dirty[:GATE_TAIL]}")
    return not dirty


_LEGS_FAILED = re.compile(r"^FAIL:((?: [\w/.-]+)+)$", re.MULTILINE)
_RUFF_RULE = re.compile(r"([A-Z]+[0-9]+) ")
_RUFF_ARROW = re.compile(r"\s+--> (\S+?):\d+:\d+$")


# Ignored state a gate may read (sidecars nested in the composition root, a local
# SOUL.md) is linked in; a venv is not, as the gate's `uv sync` would rewrite the
# source's, and caches would only be stale.
_NOT_LINKED = {".venv", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".codegraph"}


def _link_ignored(source: Path, repo_copy: Path) -> None:
    """Link the source's gitignored paths the copy lacks. Done at grading, after
    the candidate ran, so the candidate never sees them. Some are ignored only by
    the source's own `.git/info/exclude` or the global excludes, which a clone
    lacks, so each link is excluded in the copy too: a gate that fails on a dirty
    tree would otherwise fail on the links."""
    out = _git(source, "ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z").stdout
    linked = []
    for rel in filter(None, out.split("\0")):
        rel = rel.rstrip("/")
        if _NOT_LINKED & set(Path(rel).parts):
            continue
        link = repo_copy / rel
        if not link.parent.resolve().is_relative_to(repo_copy.resolve()):
            continue  # The candidate made a folder a link out of the copy: nothing is changed there.
        if link.is_dir() and not link.is_symlink() and not any(link.iterdir()):
            link.rmdir()  # The mount point the agent's sandbox left where the repo was mounted.
        if link.parent.is_dir() and not link.exists() and not link.is_symlink():
            link.symlink_to(source.resolve() / rel)
            linked.append(rel)
    if linked:
        exclude = repo_copy / ".git" / "info" / "exclude"
        exclude.parent.mkdir(parents=True, exist_ok=True)
        with exclude.open("a") as fh:
            fh.writelines(f"/{rel}\n" for rel in linked)


def _link_siblings(source: Path, repo_copy: Path) -> None:
    """A gate may reach a path dependency beside its repo (`../EvolveJarvis` in a
    sidecar's uv.lock); the copy's parent gets a link to each of the source's siblings."""
    for sibling in Path(source).resolve().parent.iterdir():
        link = repo_copy.parent / sibling.name
        if sibling.name != Path(source).resolve().name and not link.exists() and not link.is_symlink():
            link.symlink_to(sibling)


def append_row(row: dict, results: Path = RESULTS) -> dict:
    results.parent.mkdir(parents=True, exist_ok=True)
    with results.open("a+") as fh:
        # A run killed mid-write leaves a last line with no newline. Appending
        # straight onto it would fuse the two and lose *both* rows, so the next
        # writer closes it first — the torn half stays unreadable, the new row
        # does not join it.
        if fh.tell():
            fh.seek(fh.tell() - 1)
            if fh.read(1) != "\n":
                fh.write("\n")
        fh.write(json.dumps(row, sort_keys=True) + "\n")
    return row


def bench(
    transcript: Path | None,
    repo: Path,
    candidate: Candidate,
    *,
    task_type: str = "code",
    turn_id: str | None = None,
    results: Path = RESULTS,
    workdir: Path | None = None,
    file_history_root: Path | None = None,
    extra: Mapping[str, object] | None = None,
    baseline: Iterable[str] = (),
    reference: bool = False,
    prompt: str | None = None,
) -> dict:
    """Run one turn against one candidate and return the row that was stored.

    With no `transcript`, `turn_id` names a commit of `repo` and the task is that
    commit (`reconstruct_commit`). `extra` is merged into the row — `plan.py` stamps the matrix cell
    (plan, variant, repeat) it ran, which is what a resume reads back.
    `baseline` and `reference` are `score`'s. `prompt` replaces the task's own: a bug
    reported as its symptom rather than as the commit that fixed it."""
    if transcript is None:
        plan: Reconstructed = reconstruct_task(None, repo, turn_id=turn_id)
    else:
        found = turns(transcript)
        if not found:
            raise ValueError(f"{transcript} holds no string-content user turn")
        turn = next((t for t in found if t.turn_id == turn_id), None) if turn_id else found[0]
        if turn is None:
            raise ValueError(f"{transcript} holds no turn {turn_id}")
        turn_id = turn.turn_id
        plan = reconstruct_turn(turn, repo, file_history_root=file_history_root)
    if prompt:
        plan = plan._replace(prompt=prompt)

    base = Path(workdir) if workdir else Path(tempfile.mkdtemp(prefix="pronis-bench-"))
    # Each copy is a whole clone (~400 MB for a sidecar) on a tmpfs /tmp; one left per
    # row filled it within a run and every later grade failed on ENOSPC.
    try:
        # Named as its source: pronis's own tests find themselves by directory name.
        copy = checkout(repo, plan.start_sha, base / Path(repo).resolve().name, plan.overlay)
        started, started_at = time.monotonic(), datetime.now(timezone.utc).isoformat()
        result = candidate.run(copy, plan.prompt)
        wall_clock_s = time.monotonic() - started
        candidate_files: set[str] = set()
        diff_lines = 0
        precision = recall = grader = gate_failing = error = None
        resolved = tree_dirty = False
        gate_output: list[str] = []
        # The candidate has been paid for by now: a grade that raises (it corrupted its own
        # `.git`, a refused mount set) is a failed row, or a plan resume pays for it again.
        try:
            _drop_run_caches(copy)
            candidate_files, diff_lines = _diff_stat(copy)
            golden_files = _changed_files(repo, plan.golden_commit) if plan.golden_commit else set()
            precision, recall = _overlap(candidate_files, golden_files)
            resolved, grader, gate_failing = score(
                copy, plan.golden_commit, repo, baseline=baseline, reference=reference, gate_output=gate_output
            )
            tree_dirty = bool(_git(copy, "status", "--porcelain").stdout.strip())
            if result.rejected:
                # The undone work, graded the same way; the end state above stays the row's grade.
                _git(copy, "reset", "-q", "--hard", result.rejected)
                _git(copy, "clean", "-fdq")
                rejected = score(copy, plan.golden_commit, repo, baseline=baseline, reference=reference)
                extra = {**(extra or {}), "rejected_resolved": rejected[0], "rejected_gate_failing": rejected[2]}
        except (OSError, subprocess.SubprocessError, SandboxRefused) as err:
            resolved = False
            detail = getattr(err, "stderr", None) or ""
            error = f"{type(err).__name__}: {err} {detail}".strip()[-GATE_TAIL:]
        return append_row(
            {
                "schema": SCHEMA,
                "model": candidate.name,
                "task_type": task_type,
                "repo": str(Path(repo).resolve()),
                "turn_id": turn_id,
                "resolved": resolved,
                "grader": grader,
                "fidelity": plan.fidelity,
                "cost_usd": result.cost_usd,
                "turns": result.turns,
                # Why the candidate stopped (the lane's reason, claude's last output): the copy
                # and the cell's sessions are gone once the row is written.
                "candidate_tail": result.stdout[-GATE_TAIL:] or None,
                "wall_clock_s": wall_clock_s,
                # `ts` comes after grading; the candidate's own calls are placed from this (cells.py)
                "started_at": started_at,
                "diff_files_touched": len(candidate_files),
                "diff_lines_changed": diff_lines,
                "file_overlap_precision": precision,
                "file_overlap_recall": recall,
                "tree_dirty": tree_dirty,
                "gate_failing": gate_failing,
                "gate_tail": gate_output[0] if gate_output else None,
                **({"error": error} if error else {}),
                "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                **(extra or {}),
            },
            results,
        )
    finally:
        if not workdir:
            shutil.rmtree(base, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("transcript", type=Path)
    ap.add_argument("repo", type=Path)
    ap.add_argument("--turn-id")
    ap.add_argument("--task-type", default="code")
    ap.add_argument("--results", type=Path, default=RESULTS)
    # The default candidate needs a live key, so the CLI's own default is the
    # stub replaying the golden patch: a self-check of the loop, not a model run.
    ap.add_argument("--golden", action="store_true", help="replay the golden patch as the candidate")
    args = ap.parse_args(argv)
    if not args.golden:
        ap.error("v1 CLI runs only --golden; wire a model candidate in code")
    found = turns(args.transcript)
    turn = next((t for t in found if t.turn_id == args.turn_id), found[0]) if found else None
    if turn is None:
        ap.error("no string-content user turn in that transcript")
    plan = reconstruct_turn(turn, args.repo)
    stub = StubCandidate(golden_patch(args.repo, plan.start_sha, plan.golden_commit), name="golden")
    row = bench(
        args.transcript,
        args.repo,
        stub,
        task_type=args.task_type,
        turn_id=turn.turn_id,
        results=args.results,
    )
    print(json.dumps(row, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
