#!/usr/bin/env python3
"""The *Messages* answer (D.76), read and written outside `install.sh`.

`install.sh --messages` stores the answer in `~/.config/hai/messages` and every
later run reads it back (`messages.sh`). The cockpit's setup card asks the same
question; this script is how its answer lands in the same file, so the next
`install.sh` run — which the card starts itself for *own* — acts on it.

    machine/install/messages_choice.py              # {"messages": "own" | null}
    machine/install/messages_choice.py choose off   # stores it, prints the same
    machine/install/messages_choice.py choose-bridges signal,whatsapp   # "" for none
    machine/install/messages_choice.py choose-other yes   # "Do you already have a Matrix account?"

The bridges (B5) are a second answer, in `~/.config/hai/bridges`: the networks
`install.sh` enables when Messages is *own*, checked against hai-texting's catalogue.

The *other account* answer (B11), in `~/.config/hai/matrix_other`, only decides whether
the cockpit's Messages dialog offers the second Cinny; the second Cinny itself is
installed for everyone (`hai-texting matrix install-cinny`).

Stdlib only; one JSON object on stdout, exit 2 on a value it does not know.
"""

from __future__ import annotations

import json
import re
import sys
import tomllib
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


def other_path() -> Path:
    return Path.home() / ".config/hai/matrix_other"


def other_read() -> bool | None:
    """True / False for the stored yes / no; None while the owner has not answered."""
    try:
        return {"yes": True, "no": False}.get(other_path().read_text(encoding="utf-8").strip())
    except OSError:
        return None


def choose_other(value: str) -> bool:
    if value not in ("yes", "no"):
        raise ValueError(f"matrix account needs yes or no, not {value!r}")
    target = other_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(value + "\n", encoding="utf-8")
    tmp.replace(target)
    return value == "yes"


def catalogue() -> dict[str, bool]:
    """hai-texting's networks, each True when it has a pinned release to enable."""
    toml = Path(__file__).resolve().parents[2] / "hai-texting/src/hai_texting/bridges.toml"
    return {k: bool(t.get("tag")) for k, t in tomllib.loads(toml.read_text(encoding="utf-8")).items()}


def bridges_path() -> Path:
    return Path.home() / ".config/hai/bridges"


def bridges_read() -> list[str]:
    try:
        return bridges_path().read_text(encoding="utf-8").split()
    except OSError:
        return []


def bridges_parse(value: str) -> list[str]:
    """The networks a comma or space list names; an unknown or unavailable one is refused."""
    known = catalogue()
    nets = list(dict.fromkeys(n for n in re.split(r"[,\s]+", value) if n))
    for net in nets:
        if net not in known:
            raise ValueError(f"bridges: unknown network {net!r}; known: {', '.join(sorted(known))}")
        if not known[net]:
            raise ValueError(f"bridges: {net} cannot be enabled yet (see the catalogue's reason)")
    return nets


def choose_bridges(value: str) -> list[str]:
    nets = bridges_parse(value)
    target = bridges_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(" ".join(nets) + "\n" if nets else "", encoding="utf-8")
    tmp.replace(target)
    return nets


def main(argv: list[str]) -> int:
    try:
        if argv[:1] == ["choose"] and len(argv) == 2:
            choose(argv[1])
        elif argv[:1] == ["choose-other"] and len(argv) == 2:
            choose_other(argv[1])
        elif argv[:1] == ["choose-bridges"] and len(argv) == 2:
            choose_bridges(argv[1])
        elif argv[:1] == ["check-bridges"] and len(argv) == 2:  # install.sh --bridges
            print(" ".join(bridges_parse(argv[1])))
            return 0
        elif argv:
            print("usage: messages_choice.py [choose off|own|friend | choose-bridges LIST | choose-other yes|no]",
                  file=sys.stderr)
            return 2
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(json.dumps({"messages": read(), "bridges": bridges_read(), "other": other_read()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
