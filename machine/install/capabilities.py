#!/usr/bin/env python3
"""The one writer of the owner's `capabilities.json`: which kinds of work a model may take.

hai-context reads `~/.config/hai/capabilities.json` on every request (`HAI_CAPABILITIES_FILE`
moves it), so a write here takes effect with no restart. The file is
`{"models": {"<model id>": ["human", ...]}}`, keyed by the id's last path part in lower case,
the key hai-context matches (`modeltier._name`). Nothing else writes it: the cockpit's
Local model panel and a person at a shell both come through this tool.

    capabilities.py list [ID ...]      # JSON, one object per model: id, kinds, source, params_b
    capabilities.py set ID [KIND ...]  # that model's kinds; none at all clears it for nothing
    capabilities.py reset ID           # drop the entry, so the table or the size rule applies again

`source` is the rule that decided: `yours` (this file), `table` (hai-context's built-in row),
`size` (an unlisted model whose id names a size) or `default`. `params_b` is the size it
judged from (the table row's, else the id's named size, else null). `list` with no ids names the
models in the file. A write copies the file whole and renames it into place; a file that does
not parse is refused (exit 1) and left as it is, and an unknown kind is refused (exit 2).

Stdlib and hai-context's `src`; runs on `EvolveJarvis/.venv/bin/python`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hai-context" / "src"))

from hai_context import modeltier  # noqa: E402
from hai_context.identity import KINDS  # noqa: E402


class FileError(Exception):
    """The existing file cannot be trusted as a base for a write."""


def read(path: Path) -> dict:
    """The file's content, `{"models": {}}` when there is none. A corrupt one is an error,
    never empty: a write would replace the owner's entries with nothing."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"models": {}}
    except (OSError, ValueError) as exc:
        raise FileError(f"{path} is unreadable ({exc}); fix or remove it first") from exc
    if not isinstance(raw, dict) or not isinstance(raw.get("models", {}), dict):
        raise FileError(f"{path} is not an object with a `models` object; fix or remove it first")
    raw.setdefault("models", {})
    return raw


def write(path: Path, content: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(content, fh, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _params_b(model: str) -> float | None:
    """The size the rules judge from: hai-context's public helper when it has one, else the
    table row's count, else the size the id names."""
    public = getattr(modeltier, "params_b", None)
    if public:
        return public(model)
    spec = modeltier.spec_for(model)
    return spec.parameter_count_b if spec else modeltier._named_size(modeltier._name(model))


def describe(model: str) -> dict:
    kinds, source = modeltier.clearance(model)
    return {"id": model, "kinds": [k for k in KINDS if k in kinds], "source": source,
            "params_b": _params_b(model)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], usage=__doc__.split("\n\n")[1].strip())
    parser.add_argument("command", choices=("list", "set", "reset"))
    parser.add_argument("args", nargs="*")
    args = parser.parse_args(argv)
    path = modeltier.capabilities_path()
    try:
        content = read(path)
        if args.command == "list":
            ids = args.args or list(content["models"])
            print(json.dumps([describe(m) for m in ids]))
            return 0
        if not args.args:
            print(f"capabilities: {args.command} needs a model id", file=sys.stderr)
            return 2
        model, rest = args.args[0], args.args[1:]
        key = modeltier._name(model)
        # hai-context matches any spelling of the id (`Org/Model-35B`), so every one goes.
        for written in [k for k in content["models"] if modeltier._name(k) == key]:
            del content["models"][written]
        if args.command == "reset":
            if rest:
                print("capabilities: reset takes one model id", file=sys.stderr)
                return 2
        else:
            bad = [k for k in rest if k not in KINDS]
            if bad:
                print(f"capabilities: unknown kind {', '.join(bad)}; kinds are {', '.join(KINDS)}",
                      file=sys.stderr)
                return 2
            content["models"][key] = [k for k in KINDS if k in rest]
        write(path, content)
        print(json.dumps(describe(model)))
        if args.command == "set" and not rest:
            print(f"capabilities: {key} is cleared for nothing", file=sys.stderr)
        return 0
    except (FileError, OSError) as exc:
        print(f"capabilities: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
