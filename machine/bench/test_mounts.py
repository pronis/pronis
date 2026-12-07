"""Run K's reference mounts: cut at the task's start, read-only inside bwrap, named to the agent.

The repos here are throwaway git repos with fixed commit dates; nothing reads the real
memoryfield or reaches a model.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import candidate as cand
import mounts
import pytest
import sandbox
from candidate import AgentCandidate
from machine.name import NAME
from plan import PlanError, harness_candidate, load_plan
from test_sandbox_escape import _skip_if_bwrap_unusable

coder = cand._coder()
BEFORE, START, AFTER = "2026-11-01T10:00:00+01:00", "2026-11-05T10:00:00+01:00", "2026-11-09T10:00:00+01:00"


def _commit(repo: Path, files: dict[str, str], when: str) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    if not (repo / ".git").exists():
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)
    env = {**os.environ, "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "c"],
                   check=True, env=env)


@pytest.fixture
def world(tmp_path: Path) -> tuple[Path, Path]:
    """A composition root with a sidecar and a memoryfield, each changed after the task's start."""
    root = tmp_path / "root"  # the deployed checkout's folder name, not hai-os
    _commit(root, {"docs/coding.md": "old page\n", "WHERE.md": "where\n", "machine/x.py": "code\n",
                   "docs/research/data/run/results.jsonl": "test_the_fix\n"}, BEFORE)
    _commit(root, {"docs/coding.md": "describes the fix\n", "docs/new.md": "new\n"}, AFTER)
    _commit(root / "hai-x", {"CLAUDE.md": "rules\n", "src/a.py": "code\n"}, BEFORE)
    _commit(root / "hai-x", {"README.md": "written later\n"}, AFTER)
    _commit(root / "memoryfield", {"pages/old.md": "a fact\n", "claude/skill.md": "s\n"}, BEFORE)
    _commit(root / "memoryfield", {"pages/fix.md": "the fix\n"}, AFTER)
    task = tmp_path / "cell" / "repo"
    _commit(task, {"src.py": "x = 1\n"}, START)
    return root, task


def _files(folder: Path) -> dict[str, str]:
    return {str(p.relative_to(folder)): p.read_text() for p in sorted(folder.rglob("*")) if p.is_file()}


def test_sidecars_are_listed_once_by_their_real_folder_even_with_a_link_at_the_old_name(world):
    root, _ = world
    _commit(root / "surface", {"CLAUDE.md": "s\n"}, BEFORE)
    (root / "hai-surface").symlink_to("surface")
    assert [p.name for p in mounts.sidecars(root)] == ["hai-x", "memoryfield", "surface"]


def test_with_an_origin_only_the_projects_own_checkouts_are_sidecars(world):
    root, _ = world
    for repo, url in ((root, "https://git.example/pronis/pronis.git"), (root / "memoryfield", "https://git.example/pronis/memoryfield.git"),
                      (root / "hai-x", "https://git.example/someone/x.git")):
        subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", url], check=True)
    _commit(root / "photos", {"a.txt": "mine\n"}, BEFORE)  # a person's own repo, no remote
    assert [p.name for p in mounts.sidecars(root)] == ["memoryfield"]


def test_each_mount_holds_its_pages_as_they_stood_before_the_task_started(world):
    """And never the bench's own published rows, which name each task's golden tests."""
    root, task = world
    with mounts.time_cut(("docs", "memory"), task, root) as cut:
        (docs, docs_at, _), (memory, memory_at, _) = cut
        assert (docs_at, memory_at) == ("/docs", "/memory")
        assert _files(docs) == {"hai-os/WHERE.md": "where\n", "hai-os/docs/coding.md": "old page\n",
                                "hai-x/CLAUDE.md": "rules\n"}
        assert _files(memory) == {"old.md": "a fact\n"}
    assert not docs.exists() and not memory.exists(), "a cell's mounts are removed with it"


def test_a_repo_whose_history_starts_after_the_task_contributes_nothing(world, tmp_path):
    root, _ = world
    early = tmp_path / "early"
    _commit(early, {"src.py": "x\n"}, "2026-09-01T10:00:00+02:00")
    with mounts.time_cut(("memory", "docs"), early, root) as cut:
        assert [_files(folder) for folder, _, _ in cut] == [{}, {}]


def test_a_mounted_folder_is_readable_and_read_only_inside_bwrap(world):
    _skip_if_bwrap_unusable()
    root, task = world
    with mounts.time_cut(("memory",), task, root) as [(folder, target, _)]:
        argv = sandbox.bwrap_argv(
            ["sh", "-c", f"cat {target}/old.md; ls {target}; touch {target}/planted && echo WROTE"],
            task, ro_binds=[(folder, target)])
        assert ("--ro-bind", str(folder.resolve()), target) in list(zip(argv, argv[1:], argv[2:]))
        done = subprocess.run(argv, capture_output=True, text=True, timeout=30, check=False)
        assert done.stdout.split() == ["a", "fact", "old.md"], done
        assert "WROTE" not in done.stdout and "Read-only file system" in done.stderr
        assert not (folder / "planted").exists()


def test_a_sidecar_in_the_sandbox_finds_the_name_where_its_checkout_would(tmp_path):
    # A sidecar's name module reads `<hai-os root>/NAME` three levels above
    # `src/<pkg>/name.py`; at /repo that is `/NAME`, so a lane run's imports fail without it.
    _skip_if_bwrap_unusable()
    module = tmp_path / "src" / "pkg" / "name.py"
    module.parent.mkdir(parents=True)
    module.write_text("from pathlib import Path\nprint((Path(__file__).resolve().parents[3] / 'NAME').read_text().strip())\n")
    done = subprocess.run(sandbox.bwrap_argv(["python3", "src/pkg/name.py"], tmp_path),
                          capture_output=True, text=True, timeout=30, check=False)
    assert done.stdout.strip() == NAME, done.stderr


def test_an_omp_sandbox_binds_each_mount_read_only(tmp_path):
    folder = tmp_path / "pages"
    folder.mkdir()
    argv = coder.sandbox_argv("x", session_dir=tmp_path / "s", cwd=tmp_path, max_time_s=60, model=coder.MODEL,
                              profile_root=coder.sandbox_profile(tmp_path / "home"), mounts=[(folder, "/memory")])
    assert ("--ro-bind", str(folder), "/memory") in list(zip(argv, argv[1:], argv[2:]))


def test_only_an_omp_tier_takes_mounts(tmp_path):
    tier = next(t for t in coder.load_catalogue().tiers.values() if t.runner != "omp")
    with pytest.raises(coder.CoderError, match="read-only mounts"):
        coder.run_tier(tier, "x", cwd=tmp_path, session_dir=tmp_path / "s", mounts=[(tmp_path, "/memory")])


def _plan(tmp_path: Path, variant: str) -> Path:
    path = tmp_path / "plan.toml"
    path.write_text(f'[plan]\ntaskset = "t.json"\nself_comparison = false\n[variants.v]\nagent = "tiiny"\n{variant}\n')
    return path


def test_a_mounted_agent_is_told_each_mount_and_its_sandbox_gets_the_cut_folders(world, tmp_path, monkeypatch):
    root, task = world
    monkeypatch.setattr(mounts, "ROOT", root)
    (variant,) = load_plan(_plan(tmp_path, 'context = true\nmounts = ["docs", "memory"]')).variants
    made = harness_candidate(variant)
    assert isinstance(made, AgentCandidate) and made.mounts == ("docs", "memory")
    assert made.name.endswith("+context+docs+memory")
    seen: dict = {}

    def run_tier(tier, prompt, *, mounts, **kwargs):
        seen.update(prompt=prompt, mounts=[(target, _files(folder)) for folder, target in mounts])
        return coder.StepResult(prompt, True, "s", None, "", 0, cost_usd=0.0)

    monkeypatch.setattr(coder, "prepare_repo", lambda cwd, **k: "")
    monkeypatch.setattr(coder, "run_tier", run_tier)
    made.run(task, "the goal")
    assert f"Mounted read-only at `/docs`: {NAME}'s help pages" in seen["prompt"]
    assert "Mounted read-only at `/memory`: the project's memoryfield" in seen["prompt"]
    assert seen["mounts"][1] == ("/memory", {"old.md": "a fact\n"})


@pytest.mark.parametrize(
    "variant, message",
    [
        ('context = false\nmounts = ["memory"]', "needs `context = true`"),
        ('context = true\nmounts = ["vault"]', "distinct names"),
        ('context = true\nmounts = ["memory", "memory"]', "distinct names"),
        ('context = true\nmounts = "memory"', "distinct names"),
        ('context = true\nmounts = [{ a = 1 }]', "distinct names"),
    ],
)
def test_a_bad_mounts_key_is_refused_at_load(tmp_path, variant, message):
    with pytest.raises(PlanError, match=message):
        load_plan(_plan(tmp_path, variant))


def test_the_leak_check_finds_a_new_identifier_only_in_pages_from_before_the_cut(world):
    import leak_check

    root, task = world
    _commit(root / "memoryfield", {"pages/plan.md": "add early_name\n"}, BEFORE)
    _commit(root / "memoryfield", {"pages/later.md": "it was late_name\n"}, AFTER)
    start = subprocess.run(["git", "-C", str(task), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    _commit(task, {"src.py": "x = 1\nearly_name = late_name = x_existing = 2\nplain = 3\n"}, AFTER)
    golden = subprocess.run(["git", "-C", str(task), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout
    task_row = {"repo": str(task), "start_sha": start, "golden_commit": golden.strip()}
    rows = leak_check.check([task_row], ("memory", "docs"), root)
    assert [(kind, count, found) for _, kind, count, found in rows] == [
        ("memory", 3, ["plan.md:early_name"]), ("docs", 3, [])]
