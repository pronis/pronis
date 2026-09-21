"""One constitution, composed for the audience that is about to read it.

`SOUL.md` and `USER.md` are the whole persona the engine's `SystemPromptBuilder`
loads, and it loads them whole: its only filter is `private_session`, which
drops MEMORY for an unknown sender and nothing else. So today every caller gets
every section — a stranger included, who therefore receives both "What you are
running on" (the box's memory tiers and its three outward-reaching tools) and
the owner's entire user model. SOUL's own "Principal hierarchy" says that must
not happen. This module is what makes it true rather than written down.

Each `##` section carries an `**Audience:**` line naming who receives it, and
composing for one audience keeps that audience's sections and drops the rest.
The vocabulary is the fork's own `security.trust.TrustTier` — owner, trusted,
unknown — plus the two lanes that call a model with no agent loop behind them
and so have no persona at all today: the coding judge and the research
synthesiser.

Composition, not retrieval. `hai-context`'s `concepts.py` already answers "is
this block relevant to this request?" from evidence, and `instructions.py`
answers "how much detail does this model need?" from its size. Audience is
neither: relevance being wrong costs a missed hint, audience being wrong leaks
the owner's data to a stranger, so it is resolved once when the file is written
and never re-guessed per request.

Output goes to `~/.openjarvis/personas/<audience>/`, which is the engine's own
`persona_name` seam (`prompt/builder.py:_resolve_persona`) — so an agent selects
its audience by name, with no change to the fork.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOUL_MD = HERE / "proposals" / "SOUL.md"
#: The constitution is split by who owns each section. `SOUL.shared.md` is
#: tracked and identical on every box; the per-owner sections are shaped by
#: `SOUL.local.template.md` and filled in locally. `SOUL.md` is the two joined,
#: and is not tracked — see the comment at the top of it.
SOUL_SHARED = HERE / "proposals" / "SOUL.shared.md"
SOUL_LOCAL_TEMPLATE = HERE / "proposals" / "SOUL.local.template.md"
USER_MD = HERE / "proposals" / "USER.md"
#: `USER.md` describes one particular person, so it is not tracked by git and a
#: fresh checkout does not have one. The template is: it carries every heading
#: and audience line with the bodies unfilled, which composes to a persona that
#: is honest about knowing nothing rather than to a crash at import time.
USER_TEMPLATE = HERE / "proposals" / "USER.template.md"

#: `security.trust.TrustTier` values, then the two loopless lanes. Restated
#: rather than imported: this runs under the composition's interpreter, not the
#: fork's, the same reason `dial.py` restates the trust dial's names.
AUDIENCES = ("owner", "trusted", "unknown", "judge", "synth")

#: Written under each `##` heading, dropped from every composed file: it is
#: filing, not instruction, and a model told "Audience: owner" learns nothing it
#: can act on.
AUDIENCE_LINE = re.compile(r"^\*\*Audience:\*\*\s*(.+?)\.?\s*$", re.MULTILINE)
NOBODY = "none"

#: The engine's config dir, where `_resolve_persona` looks for a named persona.
PERSONAS = Path.home() / ".openjarvis" / "personas"


class ComposeError(ValueError):
    """A section names no audience, or names one that does not exist."""


@dataclass(frozen=True)
class Section:
    heading: str
    body: str
    #: Verbatim, for the error message; parsed by `audiences_of`.
    audience_line: str | None


def sections(text: str) -> list[Section]:
    """Every `##` section of the file, in order. Text above the first heading is
    the preamble and is not a section — `compose` handles it separately."""
    out: list[Section] = []
    heading: str | None = None
    body: list[str] = []

    def flush() -> None:
        if heading is None:
            return
        raw = "\n".join(body)
        found = AUDIENCE_LINE.search(raw)
        out.append(Section(heading, AUDIENCE_LINE.sub("", raw).strip("\n"),
                           found.group(1) if found else None))

    for line in text.splitlines():
        if line.startswith("## "):
            flush()
            heading, body = line[3:].strip(), []
            continue
        if heading is not None:
            body.append(line)
    flush()
    return out


def audiences_of(section: Section) -> frozenset[str]:
    """Who receives this section. Raises on an untagged section rather than
    guessing: a new section nobody tagged must not silently reach everyone, and
    must not silently reach nobody either."""
    if section.audience_line is None:
        raise ComposeError(f"section {section.heading!r} has no **Audience:** line")
    named = [n.strip() for n in section.audience_line.split(",") if n.strip()]
    if named == [NOBODY]:
        return frozenset()
    unknown = [n for n in named if n not in AUDIENCES]
    if unknown or not named:
        raise ComposeError(
            f"section {section.heading!r} names {unknown or ['nothing']}, which is "
            f"not an audience — expected some of {list(AUDIENCES)} or {NOBODY!r}"
        )
    return frozenset(named)


#: HTML comments explain the file to whoever edits it and must never reach the
#: model: the preamble is shipped verbatim at the top of the prompt, so a note
#: about which file is tracked would be read as an instruction.
COMMENT = re.compile(r"<!--.*?-->", re.S)


def preamble(text: str) -> str:
    """Everything above the first `##` heading — the file's title and the line
    that says what it is, with any editing note stripped out."""
    head, _, _ = text.partition("\n## ")
    return re.sub(r"\n{3,}", "\n\n", COMMENT.sub("", head)).strip("\n")


def compose(text: str, audience: str) -> str:
    """The file as one audience receives it.

    Empty when no section is for them, preamble included: an audience that gets
    no section gets no file, rather than a title page explaining a document it
    was not given. That is what leaves a stranger with no user model at all.
    """
    if audience not in AUDIENCES:
        raise ComposeError(f"{audience!r} is not an audience — expected {list(AUDIENCES)}")
    # Parsed before anything is selected, so a malformed section fails the whole
    # compose rather than being quietly dropped from one audience's copy.
    kept = [s for s in sections(text) if audience in audiences_of(s)]
    if not kept:
        return ""
    parts = [preamble(text)] + [f"## {s.heading}\n\n{s.body}".strip() for s in kept]
    return "\n\n".join(p for p in parts if p) + "\n"


def soul_text() -> str:
    """The constitution as this box has it.

    A box whose owner has not written their own sections yet still gets a
    working constitution: the shared file joined to the unfilled template,
    which composes rather than raising.
    """
    if SOUL_MD.exists():
        return SOUL_MD.read_text(encoding="utf-8")
    shared = SOUL_SHARED.read_text(encoding="utf-8")
    return shared.rstrip("\n") + "\n\n" + _local_sections(SOUL_LOCAL_TEMPLATE)


def _local_sections(path: Path) -> str:
    """The local file from its first `##`, dropping its own title and preamble.

    The template opens with an `# ` title and an HTML comment telling whoever
    fills it in what to keep. Neither is part of the constitution, and joining
    the file whole put both inside the last *shared* section's body — so the
    composed persona carried instructions addressed to the template's editor,
    and `shared_sections_drifted()` reported "Scope of this file" the moment a
    box materialised SOUL.md from this fallback (measured 2026-09-19).
    """
    text = path.read_text(encoding="utf-8")
    at = text.find("\n## ")
    return text if at == -1 else text[at + 1:]


def shared_sections_drifted() -> list[str]:
    """Shared sections whose text in SOUL.md no longer matches SOUL.shared.md.

    The point of the split: a section that is the same on every box cannot be
    edited on one of them without the suite saying so. Returns the headings
    that differ, empty when the box is faithful.
    """
    if not SOUL_MD.exists():
        return []
    canonical = {s.heading: (s.body, s.audience_line)
                 for s in sections(SOUL_SHARED.read_text(encoding="utf-8"))}
    mine = {s.heading: (s.body, s.audience_line)
            for s in sections(SOUL_MD.read_text(encoding="utf-8"))}
    return [h for h, want in canonical.items() if mine.get(h) != want]


def user_source() -> Path:
    """The user model to compose from: the owner's own file, else the template."""
    return USER_MD if USER_MD.exists() else USER_TEMPLATE


def write_personas(root: Path = PERSONAS) -> dict[str, list[str]]:
    """Write every audience's persona directory. Returns what each one got.

    A file an audience receives nothing of is *removed*, not left behind: a
    stale USER.md under `unknown/` from a previous composition would be loaded
    by the builder exactly as if it had been composed today.
    """
    written: dict[str, list[str]] = {}
    soul = soul_text()
    user = user_source().read_text(encoding="utf-8")
    for audience in AUDIENCES:
        directory = root / audience
        directory.mkdir(parents=True, exist_ok=True)
        got = []
        for name, text in (("SOUL.md", soul), ("USER.md", user)):
            target, body = directory / name, compose(text, audience)
            if body:
                tmp = target.with_suffix(".md.tmp")
                tmp.write_text(body, encoding="utf-8")
                tmp.replace(target)
                got.append(name)
            elif target.exists():
                target.unlink()
        written[audience] = got
    return written


def check(text: str) -> None:
    """Raise unless `text` composes for every audience.

    The editor calls this *before* writing, because the alternative is worse
    than a refusal: a constitution saved with an untagged section leaves the
    file on disk and every persona directory stale at the previous edit, and
    nothing in a turn can see that the two disagree.
    """
    for audience in AUDIENCES:
        compose(text, audience)


if __name__ == "__main__":
    import sys

    if "--check" in sys.argv[1:]:
        try:
            check(sys.stdin.read())
        except ComposeError as exc:
            print(exc, file=sys.stderr)
            raise SystemExit(1) from None
        raise SystemExit(0)
    for audience, got in write_personas().items():
        print(f"{audience:<8} {', '.join(got) or '(nothing)'}")
