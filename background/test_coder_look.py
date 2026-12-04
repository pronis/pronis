"""The coding lane's look step: a goal in an empty repository looks for a project to
build on before the planner runs (docs/coding-lane.md, "Looking first"; D.184).

Nothing here reaches the network: every GitHub answer comes from a fake `http`."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import coder  # noqa: E402


def git_repo(tmp_path: Path, files: dict[str, str]) -> tuple[Path, str]:
    root = tmp_path / "repo"
    root.mkdir()
    coder.git(root, "init", "-q")
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    if files:
        return root, coder.commit(root, "start")
    return root, coder.git(root, "commit-tree", coder.EMPTY_TREE, "-m", "empty").strip()


# --- the trigger -------------------------------------------------------------------


def test_an_empty_start_looks_first(tmp_path: Path) -> None:
    root, base = git_repo(tmp_path, {})
    assert coder.is_empty_start(root, base)


def test_a_readme_licence_and_git_dotfiles_still_count_as_empty(tmp_path: Path) -> None:
    root, base = git_repo(tmp_path, {"README.md": "# pbr\n", "LICENSE": "MIT\n", ".gitignore": "build/\n"})
    assert coder.is_empty_start(root, base)


def test_a_repository_with_code_never_looks(tmp_path: Path) -> None:
    root, base = git_repo(tmp_path, {"README.md": "# pbr\n", "src/main.cpp": "int main() {}\n"})
    assert not coder.is_empty_start(root, base)


# --- the answer --------------------------------------------------------------------


GOOD = "https://github.com/acme/vk-pbr"


def answer(verdict: str = "FORK", chosen: str = GOOD, candidates: list[dict] | None = None) -> str:
    """A reply shaped like a local model's: prose, then the JSON object last."""
    if candidates is None:
        candidates = [
            {"url": GOOD, "licence": "MIT", "covers": "Vulkan setup, glTF loading", "lacks": "IBL"},
            {"url": "https://github.com/other/renderer", "licence": "Apache-2.0", "covers": "PBR", "lacks": "Vulkan"},
            {"url": "https://example.org/vulkan-tutorial", "licence": "CC0", "covers": "a tutorial", "lacks": "code"},
        ]
    return "I searched GitHub.\n" + json.dumps({"candidates": candidates, "verdict": verdict, "chosen": chosen})


def test_a_good_answer_parses() -> None:
    parsed = coder.parse_look(answer())
    assert parsed["verdict"] == "FORK" and parsed["chosen"] == GOOD
    assert len(parsed["candidates"]) == 3
    assert parsed["candidates"][0] == {"url": GOOD, "licence": "MIT", "covers": "Vulkan setup, glTF loading",
                                       "lacks": "IBL"}


@pytest.mark.parametrize(("text", "reason"), [
    ("no JSON at all", "no JSON object"),
    (answer(candidates=[{"url": GOOD, "licence": "MIT", "covers": "a", "lacks": "b"}]), "three candidates"),
    (answer(verdict="ADOPT"), "verdict"),
    (answer(chosen="https://github.com/elsewhere/thing"), "one of the three"),
])
def test_a_malformed_answer_is_refused_with_its_reason(text: str, reason: str) -> None:
    with pytest.raises(coder.CoderError, match=reason):
        coder.parse_look(text)


def test_build_needs_no_chosen_url() -> None:
    assert coder.parse_look(answer(verdict="BUILD", chosen=""))["verdict"] == "BUILD"


# --- the checks against GitHub -----------------------------------------------------


def github(repos: dict[str, dict], pages: tuple[str, ...] = ("https://example.org/vulkan-tutorial",)):
    """GitHub's API for `repos` (`owner/name` -> its fields) and any other page in `pages`."""
    asked: list[str] = []

    def http(url: str) -> tuple[int, bytes]:
        asked.append(url)
        prefix = "https://api.github.com/repos/"
        if url.startswith(prefix):
            name = url.removeprefix(prefix)
            if name in repos:
                return 200, json.dumps({"full_name": name, "default_branch": "main",
                                        "clone_url": f"https://github.com/{name}.git", **repos[name]}).encode()
            return 404, b'{"message": "Not Found"}'
        return (200, b"<html>") if url in pages else (404, b"")

    http.asked = asked  # type: ignore[attr-defined]
    return http


MIT = {"license": {"spdx_id": "MIT"}, "size": 2_000}
RULES = coder.LookRules()


def test_a_good_fork_is_checked_against_github_and_keeps_githubs_licence() -> None:
    http = github({"acme/vk-pbr": MIT, "other/renderer": {"license": {"spdx_id": "Apache-2.0"}, "size": 9}})
    checked = coder.check_look(coder.parse_look(answer()), RULES, http=http)
    assert checked["repo"] == {"full_name": "acme/vk-pbr", "licence": "MIT", "size_kb": 2_000,
                               "default_branch": "main", "clone_url": "https://github.com/acme/vk-pbr.git"}
    # Every candidate was looked up, and none twice.
    asked = http.asked  # type: ignore[attr-defined]
    assert len(asked) == len(set(asked)) == 3


def test_a_candidate_url_that_does_not_resolve_is_refused() -> None:
    http = github({"acme/vk-pbr": MIT})  # other/renderer answers 404
    with pytest.raises(coder.CoderError, match="other/renderer.*does not resolve"):
        coder.check_look(coder.parse_look(answer()), RULES, http=http)


def test_a_gpl_repository_is_refused_whatever_the_model_said_its_licence_was() -> None:
    http = github({"acme/vk-pbr": {"license": {"spdx_id": "GPL-3.0"}, "size": 10}, "other/renderer": MIT})
    with pytest.raises(coder.CoderError, match="GPL-3.0.*not one of"):
        coder.check_look(coder.parse_look(answer()), RULES, http=http)


def test_a_repository_with_no_licence_is_refused() -> None:
    http = github({"acme/vk-pbr": {"license": None, "size": 10}, "other/renderer": MIT})
    with pytest.raises(coder.CoderError, match="no licence"):
        coder.check_look(coder.parse_look(answer()), RULES, http=http)


def test_a_repository_over_the_size_limit_is_refused() -> None:
    http = github({"acme/vk-pbr": {**MIT, "size": 900_000}, "other/renderer": MIT})
    with pytest.raises(coder.CoderError, match="900000 KB.*limit"):
        coder.check_look(coder.parse_look(answer()), coder.LookRules(max_size_mb=100), http=http)


def test_a_chosen_project_off_github_is_refused() -> None:
    off = "https://example.org/vulkan-tutorial"
    http = github({"acme/vk-pbr": MIT, "other/renderer": MIT})
    with pytest.raises(coder.CoderError, match="not a GitHub repository"):
        coder.check_look(coder.parse_look(answer(chosen=off)), RULES, http=http)


def test_build_still_checks_its_candidates_resolve_and_names_no_repo() -> None:
    http = github({"acme/vk-pbr": MIT, "other/renderer": MIT})
    checked = coder.check_look(coder.parse_look(answer(verdict="BUILD", chosen="")), RULES, http=http)
    assert checked["verdict"] == "BUILD" and "repo" not in checked


def test_the_permissive_set_and_size_limit_are_catalogue_settings(tmp_path: Path) -> None:
    text = coder.TIERS.read_text(encoding="utf-8")
    edited = re.sub(r"(?m)^licences = .*$", 'licences = ["MIT"]', text.replace("max_size_mb = 100", "max_size_mb = 5"))
    assert edited.count("max_size_mb = 5") == 1 and edited.count('licences = ["MIT"]') == 1
    path = tmp_path / "tiers.toml"
    path.write_text(edited, encoding="utf-8")
    look = coder.load_catalogue(path).look
    assert look == coder.LookRules(licences=("MIT",), max_size_mb=5)
    # The tracked catalogue keeps the defaults.
    assert coder.load_catalogue(coder.TIERS).look == coder.LookRules()
    assert {"MIT", "Apache-2.0", "BSD-3-Clause"} <= set(coder.LookRules().licences)
    assert "GPL-3.0" not in coder.LookRules().licences
