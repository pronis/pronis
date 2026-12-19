"""Carry this box's settings for a renamed job over to its new id, before any job runs.

The Background panel's settings sit in `jobs.local.toml` under the job's id, and an id
`jobs.toml` no longer has is ignored (`trust.configured_jobs_table`): a job switched on under
its old name would fall back, unseen, to its shipped settings. `runner.py` calls this at the
start of every pass and of every Run now, so no job runs on those fallback settings. To rename
a job, add it to `JOB_RENAMES`.
"""

from __future__ import annotations

import fcntl
import os
import re
import tempfile
import tomllib
from pathlib import Path

#: old id -> (new id, {old env key: new env key}).
JOB_RENAMES = {"chat-text": ("trim-model-log", {"PRONIS_CHAT_TEXT_DAYS": "PRONIS_MODEL_LOG_DAYS"})}


def carry_over(overlay: Path) -> list[str]:
    """Rename the old ids in `overlay`, one line per job; a key set under both ids keeps the new id's value.

    Raises ValueError, the file untouched, when the rewrite would not hold exactly the same
    settings (a hand-written form it does not know). Holds the lock the panel's own writes
    take (surface `statefile.locked`).
    """
    if not overlay.is_file() or not _old_ids(overlay.read_text(encoding="utf-8")):
        return []
    with open(overlay.with_name(overlay.name + ".lock"), "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        text = overlay.read_text(encoding="utf-8")
        reports = []
        for old in _old_ids(text):
            new, env = JOB_RENAMES[old]
            wanted = _merged(tomllib.loads(text), old, new, env)
            text = _rewritten(text, old, new, env)
            try:
                same = tomllib.loads(text) == wanted
            except tomllib.TOMLDecodeError:
                same = False
            if not same:
                raise ValueError(f"{overlay}: job '{old}' is now '{new}' and its settings could not be "
                                 "moved; rename them by hand")
            reports.append(f"this box's settings for {old} now apply to its new name, {new}")
        if reports:
            _replace(overlay, text)
        return reports


def _old_ids(text: str) -> list[str]:
    jobs = tomllib.loads(text).get("jobs") or {}
    return [old for old in JOB_RENAMES if old in jobs]


def _merged(data: dict, old: str, new: str, env: dict[str, str]) -> dict:
    """`data` as it must read after the rename."""
    was, now = data["jobs"].pop(old), data["jobs"].get(new, {})
    merged = {**was, **now}
    if "env" in merged:
        moved = {env.get(key, key): value for key, value in was.get("env", {}).items()}
        merged["env"] = {**moved, **now.get("env", {})}
    data["jobs"][new] = merged
    return data


def _rewritten(text: str, old: str, new: str, env: dict[str, str]) -> str:
    """`text` with the old id's tables renamed, or folded into the new id's where it has them."""
    blocks = re.split(r"^(?=\[)", text if text.endswith("\n") else text + "\n", flags=re.MULTILINE)
    for suffix in ("", ".env"):
        source = next((b for b in blocks if b.startswith(f"[jobs.{old}{suffix}]")), None)
        if source is None:
            continue
        header, body = source.split("\n", 1)
        if suffix:
            for was, now in env.items():
                body = re.sub(rf'^([ \t]*"?){re.escape(was)}("?[ \t]*=)', rf"\g<1>{now}\2", body,
                              flags=re.MULTILINE)
        target = next((b for b in blocks if b.startswith(f"[jobs.{new}{suffix}]")), None)
        if target is None:
            blocks[blocks.index(source)] = header.replace(old, new, 1) + "\n" + body
            continue
        taken = set(re.findall(r'^[ \t]*"?([\w-]+)"?[ \t]*=', target, re.MULTILINE))
        kept = [line for line in body.splitlines(keepends=True)
                if not ((key := re.match(r'[ \t]*"?([\w-]+)"?[ \t]*=', line)) and key[1] in taken)]
        top, rest = target.split("\n", 1)
        blocks[blocks.index(target)] = top + "\n" + "".join(kept).strip("\n") + "\n" + rest
        blocks.remove(source)
    return "".join(blocks)


def _replace(path: Path, text: str) -> None:
    mode = path.stat().st_mode & 0o777
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            out.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise
