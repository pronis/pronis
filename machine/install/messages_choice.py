#!/usr/bin/env python3
"""The *Messages* answer (D.76), read and written outside `install.sh`.

`install.sh --messages` stores the answer in `~/.config/hai/messages` and every
later run reads it back (`messages.sh`). The cockpit's setup card asks the same
question; this script is how its answer lands in the same file, so the next
`install.sh` run — which the card starts itself for *own* — acts on it.

    machine/install/messages_choice.py              # {"messages": "own" | null}
    machine/install/messages_choice.py choose off   # stores it, prints the same

Stdlib only; one JSON object on stdout, exit 2 on a value it does not know.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

#: The three answers `messages.sh` accepts, default first.
CHOICES = ("off", "own", "friend")


def path() -> Path:
    """`messages.sh`'s `$HOME/.config/hai/messages`, read when called."""
    return Path.home() / ".config/hai/messages"


def read() -> str | None:
    """The stored answer, or None while the owner has not given one."""
    try:
        value = path().read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return value if value in CHOICES else None


def choose(value: str) -> str:
    if value not in CHOICES:
        raise ValueError(f"messages needs one of {', '.join(CHOICES)}, not {value!r}")
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(value + "\n", encoding="utf-8")
    tmp.replace(target)
    return value


def main(argv: list[str]) -> int:
    if argv[:1] == ["choose"] and len(argv) == 2:
        try:
            choose(argv[1])
        except ValueError as exc:
            print(exc, file=sys.stderr)
            return 2
    elif argv:
        print("usage: messages_choice.py [choose off|own|friend]", file=sys.stderr)
        return 2
    print(json.dumps({"messages": read()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
