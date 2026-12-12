"""One constitution, composed for the audience that is about to read it.

`SOUL.md` and `USER.md` are the whole persona the engine's `SystemPromptBuilder`
loads, and it loads them whole: its only filter is `private_session`, which
drops MEMORY for an unknown sender and nothing else. So today every caller gets
every section — a stranger included, who therefore receives both "What you are
running on" (the box's memory tiers and its three outward-reaching tools) and
the owner's entire user model. SOUL's own "Principal hierarchy" says that must
not happen. This module is what makes it true rather than written down.

A heading whose whole text is a comma list of tags (`### Code, Trusted`) marks
the block under it (DECISIONS D.84). Five tags name a kind of work, and the
lanes ask for one; at most one more says who may read it: `Owner`, or `Trusted`
(the owner and trusted senders). An untagged block is for every kind and for
everyone. Who-reads uses the fork's own `security.trust.TrustTier` names.

Composition, not retrieval. `hai-context`'s `concepts.py` already answers "is
this block relevant to this request?" from evidence, and `instructions.py`
answers "how much detail does this model need?" from its size. Audience is
neither: relevance being wrong costs a missed hint, audience being wrong leaks
the owner's data to a stranger, so it is resolved once when the file is written
and never re-guessed per request.

Output goes to `~/.openjarvis/personas/<audience>/`, which is the engine's own
`persona_name` seam (`prompt/builder.py:_resolve_persona`) — so an agent selects
its audience by name, with no change to the fork — and to
`<audience>/<kind>/` for the lanes that call a model with no agent loop.
"""

from __future__ import annotations

import re
import shutil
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

#: `security.trust.TrustTier` values. Restated rather than imported: this runs
#: under the composition's interpreter, not the fork's, the same reason `dial.py`
#: restates the trust dial's names.
AUDIENCES = ("owner", "trusted", "unknown")
#: The kinds of work a lane declares with `x-pronis-kind` (D.84).
KINDS = ("code", "research", "reasoning", "human", "memory")
#: Who-reads tags, at most one per heading. Neither means everyone.
#: hai-context's `memory/sections.py` restates this parser for memoryfield pages;
#: its `tests/test_sections.py` fails on any difference, so change both.
READERS = ("owner", "trusted")
TAGS = KINDS + READERS

#: D.30's per-section line, which D.84 replaced. Refused, so a file still in the
#: old form fails loudly instead of composing every section for everyone.
AUDIENCE_LINE = re.compile(r"^\*\*Audience:\*\*\s*(.+?)\.?\s*$", re.MULTILINE)
HEADING = re.compile(r"^(#{2,6})\s+(.+?)\s*#*\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")

#: The engine's config dir, where `_resolve_persona` looks for a named persona.
PERSONAS = Path.home() / ".openjarvis" / "personas"


class ComposeError(ValueError):
    """A file still carries D.30's audience lines, or a heading names two readers."""


@dataclass(frozen=True)
class Section:
    heading: str
    body: str


def sections(text: str) -> list[Section]:
    """Every `##` section of the file, in order. Text above the first heading is
    the preamble and is not a section — `compose` handles it separately."""
    out: list[Section] = []
    heading: str | None = None
    body: list[str] = []

    def flush() -> None:
        if heading is not None:
            out.append(Section(heading, "\n".join(body).strip("\n")))

    for line in text.splitlines():
        if line.startswith("## "):
            flush()
            heading, body = line[3:].strip(), []
            continue
        if heading is not None:
            body.append(line)
    flush()
    return out


def tags_of(heading: str) -> frozenset[str] | None:
    """The tags a heading's text names, or None when it is an ordinary heading.
    Only a heading made of nothing but tags is one, so `### Step 1` is text."""
    names = [n.strip().lower() for n in heading.split(",")]
    if not names or any(n not in TAGS for n in names):
        return None
    if sum(n in READERS for n in names) > 1:
        raise ComposeError(f"heading {heading!r} names two readers; one of {list(READERS)} at most")
    return frozenset(names)


def allows(tags: frozenset[str], kind: str | None, audience: str) -> bool:
    """Whether a block under these tags reaches this reader doing this work.
    No kind asked for (the agent loop) means every kind."""
    kinds = tags.intersection(KINDS)
    if kind is not None and kinds and kind not in kinds:
        return False
    if "owner" in tags and audience != "owner":
        return False
    return not ("trusted" in tags and audience == "unknown")


def select(text: str, kind: str | None = None, audience: str = "owner") -> str:
    """The blocks of `text` this reader gets, tag headings dropped.

    A tagged heading governs down to the next heading of its level or above.
    An ordinary heading left with nothing under it is dropped as well, so a
    stranger never sees a heading whose body was withheld. Fenced code is
    copied as it is: a `## ` inside a code block is not a heading.
    """
    out: list[str] = []
    stack: list[tuple[int, frozenset[str] | None]] = []
    pending: list[tuple[int, str]] = []
    fenced = False

    def visible() -> bool:
        return all(t is None or allows(t, kind, audience) for _, t in stack)

    for line in text.splitlines():
        found = None
        if FENCE.match(line):
            fenced = not fenced
        elif not fenced:
            found = HEADING.match(line)
        if found:
            level = len(found.group(1))
            while stack and stack[-1][0] >= level:
                stack.pop()
            pending = [p for p in pending if p[0] < level]
            tags = tags_of(found.group(2))
            stack.append((level, tags))
            if tags is None and visible():
                pending.append((level, line))
            continue
        if not visible():
            continue
        if line.strip():
            for _, heading in pending:
                out += [heading, ""]
            pending = []
            out.append(line)
        elif not pending:
            out.append(line)
    if fenced:
        # An open fence hides every later heading, owner-tagged ones included.
        raise ComposeError("a code fence is never closed; every later section would read as code")
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip("\n")


#: HTML comments explain the file to whoever edits it and must never reach the
#: model: the preamble is shipped verbatim at the top of the prompt, so a note
#: about which file is tracked would be read as an instruction.
COMMENT = re.compile(r"<!--.*?-->", re.S)


def preamble(text: str) -> str:
    """Everything above the first `##` heading — the file's title and the line
    that says what it is, with any editing note stripped out."""
    head, _, _ = text.partition("\n## ")
    return re.sub(r"\n{3,}", "\n\n", COMMENT.sub("", head)).strip("\n")


def compose(text: str, audience: str, kind: str | None = None) -> str:
    """The file as one reader doing one kind of work receives it.

    Empty when no section is for them, preamble included: a reader who gets no
    section gets no file, rather than a title page explaining a document it
    was not given. That is what leaves a stranger with no user model at all.
    """
    if audience not in AUDIENCES:
        raise ComposeError(f"{audience!r} is not an audience — expected {list(AUDIENCES)}")
    if kind is not None and kind not in KINDS:
        raise ComposeError(f"{kind!r} is not a kind of work — expected {list(KINDS)}")
    if AUDIENCE_LINE.search(text):
        raise ComposeError("an **Audience:** line is D.30's form; tag the heading instead (D.84)")
    kept = select(COMMENT.sub("", text), kind, audience)
    if not kept.partition("\n## ")[1]:
        return ""
    return kept + "\n"


def soul_text() -> str:
    """The constitution as this box has it.

    A box whose owner has not written their own sections yet still gets a
    working constitution: the shared file joined to the unfilled template,
    which composes rather than raising.
    """
    if SOUL_MD.exists():
        return with_shared(SOUL_MD.read_text(encoding="utf-8"))
    shared = SOUL_SHARED.read_text(encoding="utf-8")
    return shared.rstrip("\n") + "\n\n" + _local_sections(SOUL_LOCAL_TEMPLATE)


def with_shared(text: str) -> str:
    """A box's SOUL.md with each shared section's body taken from `SOUL.shared.md`.

    A SOUL.md is the join written out once (a cockpit save, a copy) and git never
    touches it again, so without this a shared change, such as a new tool's
    paragraph, never reached a box that had one (found 2026-11-12). Local
    sections and the preamble are kept as written.
    shortcut: a shared section added later that this SOUL.md lacks is not
    inserted; `shared_sections_drifted()` names it on the owner's box.
    """
    shared = {s.heading: s.body for s in sections(COMMENT.sub("", SOUL_SHARED.read_text(encoding="utf-8")))}
    out: list[str] = []
    skipping = False
    for line in text.splitlines():
        if line.startswith("## "):
            heading = line[3:].strip()
            skipping = heading in shared
            out.append(line)
            if skipping:
                out += ["", shared[heading], ""]
            continue
        if not skipping:
            out.append(line)
    return "\n".join(out) + "\n"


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
    """Shared sections whose text, as this box composes it, differs from SOUL.shared.md.

    Composing takes each shared section's body from SOUL.shared.md (`with_shared`), so a
    stale or locally edited body in SOUL.md never reaches a prompt and is not drift; a
    shared section SOUL.md lacks is. Returns those headings, empty when the box is faithful.
    """
    if not SOUL_MD.exists():
        return []
    # Compared as shipped: an editing note never reaches a prompt, and the local
    # file's closing note sits in the body of the last shared section.
    # Words, not line breaks: a box whose SOUL.md is still hard-wrapped (or was
    # reflowed by prettier before the template) holds the same section.
    flow = lambda body: " ".join(body.split())  # noqa: E731
    canonical = {s.heading: flow(s.body) for s in sections(COMMENT.sub("", SOUL_SHARED.read_text(encoding="utf-8")))}
    composed = with_shared(SOUL_MD.read_text(encoding="utf-8"))
    mine = {s.heading: flow(s.body) for s in sections(COMMENT.sub("", composed))}
    return [h for h, want in canonical.items() if mine.get(h) != want]


def user_source() -> Path:
    """The user model to compose from: the owner's own file, else the template."""
    return USER_MD if USER_MD.exists() else USER_TEMPLATE


#: D.30's lane audiences, now kinds; their directories are removed when found.
LEGACY = ("judge", "synth")


def write_personas(root: Path = PERSONAS) -> dict[str, list[str]]:
    """Write every audience's persona directory, and one per kind beneath it for
    the loopless lanes. Returns what each one got.

    A file a reader receives nothing of is *removed*, not left behind: a stale
    USER.md under `unknown/` from a previous composition would be loaded by the
    builder exactly as if it had been composed today.
    """
    written: dict[str, list[str]] = {}
    soul = soul_text()
    user = user_source().read_text(encoding="utf-8")
    for audience in AUDIENCES:
        for kind in (None, *KINDS):
            directory = root / audience / kind if kind else root / audience
            directory.mkdir(parents=True, exist_ok=True)
            got = []
            for name, text in (("SOUL.md", soul), ("USER.md", user)):
                target, body = directory / name, compose(text, audience, kind)
                if body:
                    tmp = target.with_suffix(".md.tmp")
                    tmp.write_text(body, encoding="utf-8")
                    tmp.replace(target)
                    got.append(name)
                elif target.exists():
                    target.unlink()
            written[f"{audience}/{kind}" if kind else audience] = got
    for name in LEGACY:
        if (root / name).is_dir():
            shutil.rmtree(root / name)
    return written


def check(text: str) -> None:
    """Raise unless `text` composes for every reader and kind.

    The editor calls this *before* writing, because the alternative is worse
    than a refusal: a constitution saved in a form that cannot compose leaves
    the file on disk and every persona directory stale at the previous edit,
    and nothing in a turn can see that the two disagree.
    """
    for audience in AUDIENCES:
        for kind in (None, *KINDS):
            compose(text, audience, kind)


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
        print(f"{audience:<18} {', '.join(got) or '(nothing)'}")
