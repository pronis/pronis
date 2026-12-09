"""Every reader of a `HAI_X` variable in the composition root also takes `PRONIS_X`, the new name first.

The property is checked over every tracked-style source under `machine/`, `background/`, `memory/`
and `scripts/`: a reader added later without the helper (`pronis.env` in Python, `${PRONIS_X:-${HAI_X:-d}}`
in shell, `env.PRONIS_X ?? env.HAI_X` in JavaScript) turns it red. Writers (an `export`, an
`Environment=`, an `env={...}` handed to a child) are not readers and are not matched.
"""

from __future__ import annotations

import inspect
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "background"))
sys.path.insert(0, str(ROOT / "machine" / "policy"))

SCAN_DIRS = ("machine", "background", "memory", "scripts")
SUFFIXES = {".py", ".sh", ".js", ".mjs", ".service"}
EXTRA_NAMES = {"hai-doctor", "hai-smoke"}
SKIP_PARTS = {"__pycache__", "node_modules", ".venv", "omp-hooks", "fixtures"}


def sources() -> list[Path]:
    found = []
    for top in SCAN_DIRS:
        for path in (ROOT / top).rglob("*"):
            if not path.is_file() or SKIP_PARTS & set(path.relative_to(ROOT).parts):
                continue
            name = path.name
            if name.startswith(("test_", "conftest")) or name.endswith("_cases.mjs") or path.is_symlink():
                continue
            if path.suffix in SUFFIXES or name in EXTRA_NAMES:
                found.append(path)
    return found


PY_READERS = [
    re.compile(r"""os\.environ\.get\(\s*["']HAI_"""),
    re.compile(r"""os\.getenv\(\s*["']HAI_"""),
    re.compile(r"""os\.environ\[\s*["']HAI_\w+["']\s*\](?!\s*=)"""),
    re.compile(r"""["']HAI_\w+["']\s+in\s+os\.environ"""),
    re.compile(r"""\.startswith\(\s*["']HAI_"""),
]
SH_READER = re.compile(r"\$\{?\$?\{?HAI_(\w+)")
JS_READER = re.compile(r"\benv\.HAI_(\w+)")


def violations(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    bad = []
    py_consts = set(re.findall(r"""^(\w+)\s*=\s*["']HAI_""", text, re.M)) if path.suffix == ".py" or path.name == "hai-doctor" else set()
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.lstrip()
        if stripped.startswith(("#", "//", "*", "/*")):
            continue
        hit = False
        if path.suffix == ".py" or path.name == "hai-doctor":
            hit = any(p.search(line) for p in PY_READERS)
            hit = hit or any(re.search(rf"os\.environ\.get\(\s*{c}\b", line) for c in py_consts)
        elif path.suffix in (".js", ".mjs"):
            for m in JS_READER.finditer(line):
                hit = hit or f"env.PRONIS_{m.group(1)}" not in line[: m.start()]
        else:
            for m in SH_READER.finditer(line):
                before = line[: m.start()]
                # a variable the script assigns itself is its own local, not an env read
                if re.search(rf"(?:^|[\s'\";])HAI_{m.group(1)}=", text):
                    continue
                hit = hit or not re.search(rf"PRONIS_{m.group(1)}:?-$", before)
        if hit:
            bad.append(f"{path.relative_to(ROOT)}:{number}: {line.strip()[:110]}")
    return bad


def test_every_reader_takes_the_new_name_first():
    files = sources()
    suffixes = {p.suffix for p in files}
    assert len(files) > 100 and {".py", ".sh", ".js", ".service"} <= suffixes, "the scan found no real tree"
    bad = [line for path in files for line in violations(path)]
    assert not bad, "a HAI_ reader without PRONIS_ first:\n" + "\n".join(bad)


def test_the_enumerator_sees_a_raw_reader(tmp_path):
    py = tmp_path / "x.py"
    py.write_text('import os\nv = os.environ.get("HAI_X", "d")\n')
    sh = tmp_path / "x.sh"
    sh.write_text('v="${HAI_X:-d}"\nw="${PRONIS_Y:-${HAI_Y:-d}}"\n')
    js = tmp_path / "x.js"
    js.write_text("const a = env.HAI_X;\nconst b = env.PRONIS_Y ?? env.HAI_Y;\n")
    # `violations` reports paths relative to ROOT, so ask the matcher directly.
    assert len(violations_in(py)) == 1 and len(violations_in(sh)) == 1 and len(violations_in(js)) == 1


def violations_in(path: Path) -> list[str]:
    global ROOT
    saved, ROOT = ROOT, path.parent
    try:
        return violations(path)
    finally:
        ROOT = saved


def test_the_copy_is_the_engines_function(monkeypatch):
    from machine.pronis_env import env as copy

    pronis = pytest.importorskip("openjarvis.core.pronis")
    assert inspect.getsource(copy) == inspect.getsource(pronis.env)
    monkeypatch.delenv("PRONIS_Z", raising=False)
    monkeypatch.setenv("HAI_Z", "old")
    assert copy("HAI_Z") == "old"
    monkeypatch.setenv("PRONIS_Z", "")
    assert copy("HAI_Z") == ""
    monkeypatch.delenv("PRONIS_Z")
    monkeypatch.delenv("HAI_Z")
    assert copy("HAI_Z", "d") == "d"


def test_only_pronis_set_reaches_python_readers(monkeypatch, tmp_path):
    for name in ("HAI_VAULTS_FILE", "HAI_PROPOSALS_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PRONIS_VAULTS_FILE", str(tmp_path / "vaults.toml"))
    monkeypatch.setenv("PRONIS_PROPOSALS_DIR", str(tmp_path / "proposals"))
    import proposals
    import vault_paths

    assert vault_paths._file.__module__ == "vault_paths"
    assert proposals.proposals_dir() == tmp_path / "proposals"
    (tmp_path / "vaults.toml").write_text('private = "/somewhere/vault"\n')
    assert vault_paths._file() == {"private": "/somewhere/vault"}


def test_only_pronis_set_reaches_tab_sandbox(monkeypatch):
    import tab_sandbox

    assert tab_sandbox.PASSED.match("PRONIS_TOKEN") and tab_sandbox.PASSED.match("HAI_TOKEN")
    assert not tab_sandbox.PASSED.match("PRONIS_SURFACE_UPSTREAM_KEY")
    found = tab_sandbox.ports(ROOT / "nowhere", {"PRONIS_POLICY_URL": "http://127.0.0.1:9123"})
    assert 9123 in found and 8000 not in found


def test_only_pronis_set_reaches_a_shell_reader(tmp_path):
    log = tmp_path / "state.log"
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "TMUX_PANE": "%9",
           "PRONIS_PANE_STATE_LOG": str(log), "PRONIS_SUBAGENT_DIR": str(tmp_path / "sub")}
    subprocess.run(["sh", str(ROOT / "machine/policy/pane_state.sh"), "working"], env=env, stdin=subprocess.DEVNULL, check=False)
    assert log.exists() and log.read_text().split()[1:3] == ["%9", "working"]


def test_only_pronis_set_reaches_the_javascript_hook():
    import bun_runtime

    if bun_runtime.RUNTIME is None:
        pytest.skip("no bun runtime")
    script = """
import { decide } from "%s";
const seen = [];
const fetch = async (url, init) => { seen.push([url, init.headers.authorization ?? init.headers.Authorization]); throw new Error("stop"); };
const out = await decide({ toolName: "bash", input: {} }, { env: { PRONIS_POLICY_URL: "http://127.0.0.1:1", PRONIS_TOKEN: "newtok" }, fetch, budgetMs: 500 });
console.log(JSON.stringify({ seen, out }));
""" % (ROOT / "machine/policy/omp_hook.js")
    done = subprocess.run(bun_runtime.argv("--eval", script), env=bun_runtime.env(), capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    assert '"seen":[["http://127.0.0.1:1' in done.stdout and "newtok" in done.stdout, done.stdout


#: What runs before the engine can be imported: install.sh's `python3` steps, and git_sync with what it
#: imports, which must still start on a box whose engine predates `openjarvis.core.pronis` to pull it.
WITHOUT_ENGINE = [
    ("machine/sync", "git_sync"), ("machine", "notify"), ("machine/install", "setup_state"),
    ("machine/install", "engine_config"), ("machine/install", "companions"), ("machine/install", "rename_folders"),
    ("machine/install", "migrate_pronis"), ("machine/install", "rename_runtime"), ("machine/addons", "addons"), ("background", "vault_paths"),
    ("machine/policy", "tab_sandbox"),
]


@pytest.mark.parametrize(("where", "module"), WITHOUT_ENGINE)
def test_what_runs_before_the_engine_imports_without_it(where, module):
    # -S keeps site-packages out, so openjarvis is unreachable whichever python runs the test.
    run = subprocess.run([sys.executable, "-I", "-S", "-c",
                          f"import sys; sys.path[:0] = [{str(ROOT)!r}, {str(ROOT / where)!r}]; import {module}"],
                         capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr[-400:]
