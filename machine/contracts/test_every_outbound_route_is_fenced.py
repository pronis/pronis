"""Contract: route counting, standing (threat model T08).

The egress fence is the only thing deciding what leaves this box, and on 2026-09-06
a second route around it already existed: the outgoing-prompt "double shot" called
`CloudRefiner.refine` straight from the local proxy path, so it opened a socket to
OpenRouter without the provenance filter, the spend cap, the secret/PII rewrite or
the ledger descriptor. The route behaved correctly; it just was not the only route.
It now goes through `refine_outgoing_prompt` (`context/src/context/app.py:132`),
which applies the same four steps `escalate` does.

The finding was that route counting is the only method that finds this class, so this
test is the counting, done statically on every run. It parses context (the fence)
and research (which also touches the network), enumerates every call site that
constructs an outbound request, and requires each one to be classified in `ROUTES`
below. A call site that is not in the record fails the test by name — that is a
candidate T08 recurrence, and classifying it is a review, never a silent append.

The two cloud-bound sockets must additionally *resolve through the escalation branch*:
their method is reached from a function that applies all four fence steps. Before the
2026-09-06 fix, `refine` was reached from `proxy` instead and this assertion is what
would have gone red.

Scope is each repo's `src/` — the code the services run. `context/scripts/` is out:
`cloud_live_check.py` does reach OpenRouter, on purpose, through `CloudUpstream.complete`
with a fixed literal prompt and a throwaway ledger, and it runs by hand with the owner
present. A route added under `scripts/` and then imported by the service would be caught
here the moment `src/` calls it.

Scope note: research is only half in scope. Its model calls go through the context
proxy on loopback :18701 and are therefore fenced by construction; its web search and
page fetch are the ingress lane and deliberately outside the fence — they are stamped
EXTERNAL at entry (`research/taint.py`) rather than ledgered on the way out.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CONTEXT_SRC = ROOT / "context" / "src"
RESEARCH_SRC = ROOT / "research" / "src"

# Modules whose names, once bound, mean the network. A call on anything derived from
# one of these is an outbound route until the record says otherwise.
NET_MODULES = frozenset(
    {"httpx", "urllib", "requests", "aiohttp", "http", "ddgs", "socket", "websockets"}
)
# The verbs that put bytes on a wire, wherever the client came from.
VERBS = frozenset(
    {
        "post", "put", "patch", "delete", "send", "stream", "request", "build_request",
        "urlopen", "fetch_url", "connect", "create_connection", "sendall",
        # An MCP client is a transport too: stdio today, HTTP the moment a server moves.
        "call_tool",
    }
)
# Client constructors: not a request themselves (the request is the later call on the
# client), but what they return is still a network object — `DDGS(...).text(q)` counts.
CLIENT_CTORS = frozenset({"Client", "AsyncClient", "DDGS", "Session", "ClientSession"})
# Names on a network module that hand back something inert: parsing, exceptions, config.
# A chain through one of these is string work, not a route.
CHAIN_BREAKERS = frozenset(
    {
        "HTTPError", "URLError", "Timeout", "Limits", "URL", "Response", "Headers",
        "Cookies", "QueryParams", "ASGITransport", "MockTransport", "HTTPStatus",
        "urlsplit", "urlunsplit", "urlparse", "urlunparse", "urljoin", "urlencode", "quote",
        "parse_qs", "parse_qsl",
        "unquote", "error", "gethostname",
        # A listening socket sends nothing until a caller connects in: inbound, not a route.
        "create_server",
    }
)
NOT_A_REQUEST = CLIENT_CTORS | CHAIN_BREAKERS

# The four things context does before a cloud socket opens (THREAT_MODEL.md, "the
# sidecars' own boundaries"). A function that does all of them is a fence lane.
FENCE_CALLS = frozenset({"redact_secrets", "over_cap", "describe", "record_egress"})
FENCE_NAME = "CLOUD_EXCLUDED_PROVENANCE"
# Steps that live in a helper two lanes share (`context/egress.py`) rather than in each
# lane's own body. A lane that calls one is credited with the steps the helper's own
# definition calls, read from the source here, never from a table that could drift from it.
FENCE_HELPERS = frozenset({"announce_egress", "redact_messages"})

FENCED = "fenced"  # cloud-bound; must resolve through a fence lane
# Cloud-bound, metered, redacted and announced, but carrying a body this proxy did not
# assemble — an agent's own conversation, tool output included — so step 1, provenance at
# retrieval, has nothing to filter. The other four steps are asserted below exactly as for
# FENCED; what keeps a private file out of such a body is the sandbox the agent runs in
# (`background/coder.py`), not this fence (D.43).
METERED = "metered-no-provenance"
# A friend's box on the tailnet, reached through its guest door (`remotes.py`). The body is the
# owner's own agent's, so there is no provenance filter and no money to cap; the other three
# steps (redaction, descriptor, ledger row) are asserted below, and the credential never
# crossing is asserted by context's own tests, since a header list is not visible here.
PEER = "tailnet-peer"
# The same peers' model list: a GET with no body, no header and no credential of ours, so
# there is nothing to redact or describe. Asserted below to stay exactly that.
PEER_LISTING = "tailnet-peer-listing"
LOCAL = "local"  # loopback only; never leaves the box
# The owner's own inference box on its point-to-point USB link (`boxes.py`, D.105): counted
# local, so no fence step, which holds only while `boxes.json` takes nothing but an address on
# the USB range. Asserted below that every such route is in boxes.py and the URL is that one.
OWN_BOX = "own-usb-box"
# The owner's own other box on the tailnet (`own.py`, D.105 amended 2026-11-02): counted local
# like the USB box, so no fence step. That holds only while its URL is a node Tailscale says
# the same user owns; asserted below that every such route is in own.py and takes it from there.
OWN_PEER = "own-tailnet-peer"
UNFENCED_BY_DESIGN = "unfenced-by-design"  # leaves the box, fence deliberately not applied

# Every outbound route, keyed by (path relative to the repo's src/, enclosing qualname).
# A new key here is a new way off this machine: classify it deliberately or delete it.
ROUTES: dict[str, dict[tuple[str, str], tuple[str, str]]] = {
    "context": {
        ("context/cloud.py", "CloudUpstream.complete"): (
            FENCED,
            "the escalation POST to OpenRouter — the lane the fence was built for",
        ),
        ("context/app.py", "create_app.cloud_passthrough"): (
            METERED,
            "the pass-through lane's POST to OpenRouter: an agent's own body, with its"
            " tools and its stream, under the caps, the redaction pass, the descriptor"
            " and the ledger — but not the provenance filter, which needs a body this"
            " proxy assembled (D.43)",
        ),
        ("context/remotes.py", "RemoteLane.chat"): (
            PEER,
            "a chat on `shared/<name>/<model>` sent to a friend's guest door over the"
            " tailnet: the owner's agent body, redacted, described and ledgered before it"
            " leaves, carrying no credential of this box. No cap, no provenance filter"
            " (D.43). The URL comes only from remotes.json, https on *.ts.net",
        ),
        ("context/remotes.py", "RemoteLane.chat.open_remote"): (
            PEER,
            "sends the request RemoteLane.chat built, inside its wait for headers, so a"
            " caller who leaves cancels it; same body, URL and fences as RemoteLane.chat",
        ),
        ("context/boxes.py", "BoxLane.request"): (
            OWN_BOX,
            "builds the chat POST to the owner's box at its boxes.json URL, with that"
            " box's own key; sent by BoxLane._chat_once and the guest door",
        ),
        ("context/boxes.py", "BoxLane._chat_once"): (
            OWN_BOX,
            "sends the owner's chat on `box/<name>/<model>` to the box: local, so not"
            " redacted, described or ledgered",
        ),
        ("context/boxes.py", "BoxLane._get"): (
            OWN_BOX,
            "GET of the box's model lists (loaded, installed, running) with its key",
        ),
        ("context/boxes.py", "BoxLane._post"): (
            OWN_BOX,
            "POST that stops or starts a model on the box, with its key",
        ),
        ("context/boxes.py", "BoxLane._delete"): (
            OWN_BOX,
            "DELETE that removes an installed model from the box, with its key",
        ),
        ("context/boxes.py", "BoxLane._load"): (
            OWN_BOX,
            "the one-token chat that proves a model started on the box",
        ),
        ("context/boxes.py", "BoxLane._describe"): (
            OWN_BOX,
            "an image in the owner's or a lent guest's chat sent to the box's vision model"
            " for a text note, with that box's own key; nothing leaves the USB link",
        ),
        ("context/boxes.py", "BoxLane.speak"): (
            OWN_BOX,
            "text sent to the box's voice model for the owner's services or a guest he lends"
            " the box to; the audio comes back, nothing leaves the USB link",
        ),
        ("context/boxes.py", "BoxLane.image.draw"): (
            OWN_BOX,
            "a prompt sent to the box's image model for the owner's phone engine or a guest he"
            " lends images and the box to; a PNG comes back, never a cloud model",
        ),
        ("context/boxes.py", "BoxLane._film.submit"): (
            OWN_BOX,
            "a prompt and optional pictures sent to the box's video model for the owner or a"
            " friend he lends videos and the box to, with that box's own key; never a cloud model",
        ),
        ("context/boxes.py", "BoxLane._scored"): (
            OWN_BOX,
            "a music style sent to the box's music model for a video just made there, for the"
            " owner or a friend he lends videos and the box to; a WAV comes back, never a cloud"
            " model",
        ),
        ("context/boxes.py", "BoxLane._film.ask"): (
            OWN_BOX,
            "the status and MP4 of that video job read back from the box, with its own key",
        ),
        ("context/boxes.py", "BoxLane.transcribe.send"): (
            OWN_BOX,
            "a voice clip sent to the box's transcription model, for the owner's services or"
            " a guest he lends the box to",
        ),
        ("context/own.py", "OwnLane.chat"): (
            OWN_PEER,
            "a chat on `shared/<node>/<model>` sent to one of the owner's own nodes' door:"
            " local, so not redacted, described or ledgered, carrying no credential",
        ),
        ("context/own.py", "OwnLane.load"): (
            OWN_PEER,
            "POST /v1/load on the owner's own node's door: start a model on a box there",
        ),
        ("context/own.py", "OwnLane.image"): (
            OWN_PEER,
            "POST /v1/images/generations on the owner's own node's door: a picture his engine"
            " asked for, drawn by the box there, carrying no credential",
        ),
        ("context/own.py", "OwnLane.video"): (
            OWN_PEER,
            "POST /v1/videos/generations on the owner's own node's door: a video his engine"
            " asked for, made by the box there, carrying no credential",
        ),
        ("context/own.py", "OwnLane._load"): (
            PEER_LISTING,
            "GET /v1/models on the owner's own node's door, read for its gate's load when"
            " several nodes serve one model: no body, no header, no credential — only a"
            " timeout and auth=None",
        ),
        ("context/own.py", "OwnLane._listing"): (
            PEER_LISTING,
            "GET /v1/models on the owner's own node's door: no body, no header, no"
            " credential — only a timeout and auth=None",
        ),
        ("context/own.py", "OwnerDoor.chat"): (
            LOCAL,
            "the owner's chat from another of his nodes, to this box's own llama-server",
        ),
        ("context/own.py", "card_name"): (
            LOCAL,
            "GET /props on this box's own llama-server, only while it is awake, to name the"
            " loaded model in the owner's model list and footer",
        ),
        ("context/remotes.py", "RemoteLane._ask"): (
            PEER_LISTING,
            "GET /v1/models on a friend's door to list what it lends: no body, no"
            " header, no credential — only a timeout and auth=None",
        ),
        ("context/cloud.py", "CloudUpstream.passthrough_request"): (
            METERED,
            "builds that request and nothing else; it is opened by cloud_passthrough"
            " above, which is where the four fence steps are applied",
        ),
        ("context/refine.py", "CloudRefiner.refine"): (
            FENCED,
            "the double shot's POST to OpenRouter — T08 itself; reached only from"
            " refine_outgoing_prompt since 2026-09-06",
        ),
        ("context/app.py", "create_app.forward"): (
            LOCAL,
            "forwards to config.upstream, the local model server; a non-loopback"
            " upstream is refused at construction under PRONIS_CONTEXT_LOCAL_ONLY=1"
            " (app.py:336-339)",
        ),
        ("context/app.py", "create_app.forward.answer_without_thinking"): (
            LOCAL,
            "the same reply asked once more without thinking, to config.upstream"
            " under the same refusal as create_app.forward",
        ),
        ("context/tokens.py", "TokenCounter._upstream_count"): (
            LOCAL,
            "POST /tokenize on the same local upstream — no prompt leaves, it is the"
            " local tokenizer",
        ),
        ("context/tokens.py", "TokenCounter._asleep"): (
            LOCAL,
            "GET /props on the same local upstream, before a count, to skip a sleeping"
            " model — reads is_sleeping, sends no body",
        ),
        ("context/window.py", "WindowProbe._probe"): (
            LOCAL,
            "GET /props on the same local upstream — reads n_ctx, sends no body",
        ),
        ("context/slots.py", "SlotClient._action"): (
            LOCAL,
            "KV-slot save/restore on the same local upstream — a filename, no content",
        ),
        ("context/guests.py", "create_guest_app.loaded"): (
            LOCAL,
            "the guest door's GET /v1/models and /props on the same local upstream —"
            " reads which weights are loaded, sends no body",
        ),
        ("context/guests.py", "create_guest_app.door.answer_held"): (
            LOCAL,
            "a guest's chat sent once it holds the model: to the same local upstream, or to"
            " a box the owner lends through BoxLane.request (own-usb-box above). The body is"
            " the guest's own, rebuilt from an allowlist",
        ),
        ("context/guest_engines.py", "GuestEngines.proxy"): (
            LOCAL,
            "a guest's or the owner's app request on /agent forwarded to that login's own"
            " engine on 127.0.0.1, with the door's bearer in place of the phone's headers",
        ),
        ("context/guest_engines.py", "_free_port"): (
            LOCAL,
            "binds 127.0.0.1:0 to pick a port for a login's engine; sends nothing",
        ),
        ("context/guests.py", "create_guest_app.talk"): (
            LOCAL,
            "the owner's phone on /talk relayed to surface's socket on this box"
            " (PRONIS_SURFACE_URL, ws://127.0.0.1:18700/ by default) with the phone token;"
            " only the Talk kinds cross, nothing leaves the box",
        ),
        ("context/gpu_speech.py", "GpuSpeech._post"): (
            LOCAL,
            "a voice clip sent to the pronis-whisper worker on this card (127.0.0.1:18714 by"
            " default, PRONIS_SPEECH_GPU_URL); the text comes back, nothing leaves the box",
        ),
        ("context/guests.py", "google_token"): (
            UNFENCED_BY_DESIGN,
            "a friend's own Google sign-in finished or renewed (D.209 chunk 6): the friend's"
            " engine posts to the door's /as/<key>/google/token, and the door POSTs that form"
            " to Google's token endpoint (oauth2.googleapis.com) with the owner's web client"
            " secret added. Only the grant types authorization_code (with the site's own"
            " callback) and refresh_token pass, per login at most"
            " PRONIS_WEB_GOOGLE_TOKEN_CALLS_PER_HOUR. Nothing of the owner's but the client"
            " secret is in it; the tokens that come back are the friend's",
        ),
        ("context/guests.py", "create_guest_app.search"): (
            LOCAL,
            "a guest's web search, POSTed as a form to the owner's SearXNG (PRONIS_SEARXNG_URL,"
            " loopback on this box). Only the guest's own query, language and page go;"
            " SearXNG then forwards that query to public engines as it does the owner's."
            " Nothing of the owner's is in it, so there is nothing to redact",
        ),
        ("context/memory/anneal_backend.py", "build_backend_class.AnnealMemoryBackend._call"): (
            LOCAL,
            "the anneal MCP client, a stdio subprocess named by PRONIS_ANNEAL_MCP_COMMAND"
            " (RULES.md) — no socket. An MCP server moved to HTTP would be egress and"
            " belongs in the fence, so this entry is the place that would have to change",
        ),
        ("context/memory/bridge.py", "ask"): (
            LOCAL,
            "a coding session's `pronis-memory serve` handing its MCP message to context's own"
            " `POST /mcp` on loopback, with the `claude-code` token. A PRONIS_CONTEXT_URL that"
            " is not loopback is never dialled (context test_memory_bridge.py): the session"
            " then opens the memoryfield itself",
        ),
        ("context/memory/memoryfield.py", "ollama_embedder.embed"): (
            LOCAL,
            "the local embedding model, http://127.0.0.1:11434 by default; embedding is"
            " the one thing that must see unredacted text, which is why it stays local."
            " Opt-in since D.42 (PRONIS_MEMORYFIELD_EMBED_BACKEND=ollama) — llamacpp_embedder"
            " below is the default",
        ),
        ("context/memory/memoryfield.py", "llamacpp_embedder.embed"): (
            LOCAL,
            "the default local embedding model (D.42): a second llama-server, :18706 by"
            " default (pronis-llama-embed.service) — a fresh box needs no second model"
            " runtime beyond llama.cpp, which it already ships for chat. Same reason as"
            " ollama_embedder: embedding sees unredacted text and stays local",
        ),
    },
    "research": {
        ("research/synth.py", "proxy_chat"): (
            LOCAL,
            "every model call in this repo goes to the context proxy on 127.0.0.1:18701,"
            " so it is fenced by context rather than here",
        ),
        ("research/plugin.py", "start_run"): (
            LOCAL,
            "surface's own AG-UI socket on 127.0.0.1:18700, authenticated with this"
            " repo's principal token: the research tool hands the question to the"
            " gateway's existing research.run rather than starting a run of its own, so"
            " the single-slot guard and the panel broadcast stay in one place. Nothing"
            " leaves the box on this route — the web calls it leads to are fetch_page"
            " and _ddgs_text below, each fenced on its own line",
        ),
        ("research/fetch.py", "fetch_page"): (
            UNFENCED_BY_DESIGN,
            "ingress: a URL and a User-Agent go out, a page comes back and is stamped"
            " EXTERNAL at entry (taint.py). No owner context is in the request",
        ),
        ("research/fetch.py", "_check_public"): (
            UNFENCED_BY_DESIGN,
            "ingress: the DNS lookup of the host fetch_page is about to read, made to"
            " refuse loopback, private and link-local addresses first. It sends the"
            " host name the fetch itself would send; no owner context is in it",
        ),
        ("research/search.py", "_searxng_text"): (
            LOCAL,
            "GET /search on the owner's SearXNG (PRONIS_RESEARCH_SEARXNG_URL, loopback on"
            " this box). The socket stays on the box; SearXNG then forwards the query to"
            " public engines, which is why web_search runs redact_outbound on it first,"
            " exactly as for ddgs (tests/test_search_searxng.py pins that)",
        ),
        ("research/search.py", "_ddgs_text"): (
            UNFENCED_BY_DESIGN,
            "ingress: the search query string does leave the box, and is the one thing"
            " in either repo that crosses the boundary without redaction, a spend cap or"
            " a ledger row. Deliberate — the research stack has no API key and no proxy"
            " for search — but it is the fence's real edge, not an oversight",
        ),
    },
}


def _net_names(tree: ast.Module) -> set[str]:
    """The local names in this module that are bound to a network module."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in NET_MODULES:
                    names.add((alias.asname or alias.name).split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module.split(".")[0] in NET_MODULES:
                names.update(alias.asname or alias.name for alias in node.names)
    return names


def _chain(node: ast.expr) -> list[str]:
    """The names in an attribute/call/subscript chain, innermost last:
    `urlparse(u).netloc.lower()` -> ["lower", "netloc", "urlparse"]."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute | ast.Call | ast.Subscript):
        if isinstance(node, ast.Attribute):
            parts.append(node.attr)
        node = node.func if isinstance(node, ast.Call) else node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return parts


def _from_network(func: ast.expr, net: set[str]) -> bool:
    """True when this call is made on a value that is still a network object: rooted in
    a network module and not routed through a parser or an exception on the way."""
    parts = _chain(func)
    return bool(parts) and parts[-1] in net and not (set(parts) & CHAIN_BREAKERS)


def _qualnames(tree: ast.Module) -> dict[int, str]:
    """Innermost enclosing class/function qualname for every node in the tree."""
    out: dict[int, str] = {}

    def walk(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                name = f"{prefix}.{child.name}" if prefix else child.name
                out[id(child)] = name
                walk(child, name)
            else:
                out[id(child)] = prefix
                walk(child, prefix)

    walk(tree, "")
    return out


def _outbound_sites(src_root: Path) -> dict[tuple[str, str], list[int]]:
    """Every call site under `src_root` that constructs an outbound request, keyed by
    (relative path, enclosing qualname) with the line numbers that hit."""
    found: dict[tuple[str, str], list[int]] = {}
    for path in sorted(src_root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        source = path.read_text()
        tree = ast.parse(source, filename=str(path))
        net = _net_names(tree)
        where = _qualnames(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if isinstance(func, ast.Attribute):
                attr, receiver = func.attr, ast.get_source_segment(source, func.value) or ""
            elif isinstance(func, ast.Name):
                attr, receiver = func.id, ""
            else:
                continue
            if attr in NOT_A_REQUEST:
                continue
            from_net_module = _from_network(func, net)
            client_receiver = "client" in receiver.lower() or "session" in receiver.lower()
            keyworded = any(kw.arg in {"json", "data", "headers", "params"} for kw in node.keywords)
            if not (
                from_net_module
                or (attr in VERBS and (client_receiver or keyworded))
                or (attr == "get" and client_receiver)
            ):
                continue
            key = (path.relative_to(src_root).as_posix(), where.get(id(node), "<module>"))
            found.setdefault(key, []).append(node.lineno)
    return found


def _own_body(func: ast.AST):
    """Every node of `func`'s own body, not descending into a nested function."""
    stack = list(ast.iter_child_nodes(func))
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            stack.extend(ast.iter_child_nodes(node))


def _helper_steps(src_root: Path) -> dict[str, set[str]]:
    """For each shared fence helper, the fence steps its own definition calls."""
    steps: dict[str, set[str]] = {}
    for path in sorted(src_root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        for func in ast.walk(ast.parse(path.read_text(), filename=str(path))):
            if isinstance(func, ast.FunctionDef | ast.AsyncFunctionDef) and (
                func.name in FENCE_HELPERS
            ):
                callees = {
                    node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id
                    for node in _own_body(func)
                    if isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute | ast.Name)
                }
                steps.setdefault(func.name, set()).update(callees & FENCE_CALLS)
    return steps


def _fence_lanes(
    src_root: Path, require_provenance: bool = True, calls: frozenset[str] = FENCE_CALLS
) -> dict[str, set[str]]:
    """Functions applying all four fence steps, mapped to the method names they reach.

    A method is "reached" when the lane calls it or hands it to something that will
    (`asyncio.to_thread(refiner.refine, ...)`), which is how the double shot runs.

    Only a function's *own* body counts, never a nested one's: `create_app` contains
    both `escalate` and `proxy`, so crediting it with what its children do would let a
    socket called straight from `proxy` — the 2026-09-06 bug exactly — read as fenced.
    """
    lanes: dict[str, set[str]] = {}
    helpers = _helper_steps(src_root)
    for path in sorted(src_root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(), filename=str(path))
        where = _qualnames(tree)
        for func in ast.walk(tree):
            if not isinstance(func, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            called: set[str] = set()
            names: set[str] = set()
            for node in _own_body(func):
                if isinstance(node, ast.Name):
                    names.add(node.id)
                if not isinstance(node, ast.Call):
                    continue
                for callee in [node.func, *node.args]:
                    if isinstance(callee, ast.Attribute):
                        called.add(callee.attr)
                    elif isinstance(callee, ast.Name):
                        called.add(callee.id)
            called |= set().union(*(helpers.get(name, set()) for name in called))
            if calls <= called and (FENCE_NAME in names or not require_provenance):
                lanes[where[id(func)]] = called
    return lanes


@pytest.mark.parametrize("repo", sorted(ROUTES))
def test_every_outbound_route_is_recorded(repo: str) -> None:
    """The scan finds routes, and every route it finds is one the record classifies."""
    src_root = {"context": CONTEXT_SRC, "research": RESEARCH_SRC}[repo]
    assert src_root.is_dir(), f"{src_root} is missing — the scan would pass over nothing"
    sites = _outbound_sites(src_root)
    # T17: a scan over nothing passes vacuously. Assert the population before its contents.
    assert sites, f"no outbound call site found under {src_root} — the scanner is broken"
    assert len(sites) >= len(ROUTES[repo]), f"{repo}: scan found fewer routes than recorded"

    unrecorded = {key: lines for key, lines in sites.items() if key not in ROUTES[repo]}
    assert not unrecorded, (
        f"{repo}: outbound request call site(s) not in ROUTES — a candidate T08 recurrence,"
        " classify each one deliberately: "
        + ", ".join(f"{p}:{min(ls)} in {q}" for (p, q), ls in sorted(unrecorded.items()))
    )
    gone = set(ROUTES[repo]) - set(sites)
    assert not gone, f"{repo}: recorded route(s) no longer exist, drop them: {sorted(gone)}"


def test_cloud_sockets_resolve_through_the_escalation_branch() -> None:
    """Each cloud-bound socket in context is reached from a lane that fences it."""
    lanes = _fence_lanes(CONTEXT_SRC)
    # T17 again: no lane found would make every membership test below vacuous.
    assert lanes, (
        "no function in context applies all four fence steps"
        f" ({sorted(FENCE_CALLS)} + {FENCE_NAME}) — the fence itself moved or was renamed"
    )
    assert "refine_outgoing_prompt" in lanes, "the double shot's fence lane is gone (T08)"
    assert "create_app.escalate" in lanes, "the escalation lane is gone"

    reached = set().union(*lanes.values())
    fenced = [key for key, (verdict, _) in ROUTES["context"].items() if verdict == FENCED]
    assert fenced, "no cloud-bound route recorded — the record lost the fence's whole point"
    for path, qualname in fenced:
        method = qualname.rsplit(".", 1)[-1]
        assert method in reached, (
            f"{path} ({qualname}) opens a cloud socket but no fence lane reaches it:"
            f" it runs around the provenance filter, the spend cap, the redaction pass"
            f" and the ledger. Lanes today: {sorted(lanes)}"
        )


def test_metered_sockets_apply_every_fence_step_a_foreign_body_allows() -> None:
    """A `METERED` route is a cloud socket carrying a body this proxy did not assemble, so
    the provenance filter has nothing to run on. Every other step still holds, and this is
    what says so: drop the cap check or the ledger row from that lane and it goes red."""
    lanes = _fence_lanes(CONTEXT_SRC, require_provenance=False)
    assert lanes, "no function applies the four fence calls — the fence moved or was renamed"
    metered = [key for key, (verdict, _) in ROUTES["context"].items() if verdict == METERED]
    assert metered, "no metered route recorded — the pass-through lane lost its record"
    reached = set().union(*lanes.values())
    for path, qualname in metered:
        method = qualname.rsplit(".", 1)[-1]
        # Either the socket sits inside the lane that fences it, or a lane reaches it.
        assert qualname in lanes or method in reached, (
            f"{path} ({qualname}) opens a cloud socket with no lane applying"
            f" {sorted(FENCE_CALLS)}: it runs around the spend cap, the redaction pass,"
            f" the egress descriptor and the ledger. Lanes today: {sorted(lanes)}"
        )


def test_the_shared_fence_helpers_still_hold_the_steps_lanes_are_credited_for() -> None:
    """A lane is credited with a helper's steps, so the helper must still take them."""
    steps = _helper_steps(CONTEXT_SRC)
    assert set(steps) == FENCE_HELPERS, f"a fence helper moved or was renamed: {sorted(steps)}"
    assert steps["announce_egress"] == {"describe", "record_egress"}
    assert steps["redact_messages"] == {"redact_secrets"}


def test_tailnet_peer_sockets_redact_describe_and_ledger_their_body() -> None:
    """A `PEER` route leaves for a machine this box does not run, so its lane applies every
    step a body with no cap and no provenance allows: drop the redaction, the descriptor or
    the ledger row from `RemoteLane.chat` and this goes red."""
    steps = FENCE_CALLS - {"over_cap"}
    lanes = _fence_lanes(CONTEXT_SRC, require_provenance=False, calls=steps)
    assert lanes, "no function applies the peer fence steps — the fence moved or was renamed"
    peers = [key for key, (verdict, _) in ROUTES["context"].items() if verdict == PEER]
    assert peers, "no tailnet peer route recorded — the shared lane lost its record"
    reached = set().union(*lanes.values())
    for path, qualname in peers:
        method = qualname.rsplit(".", 1)[-1]
        assert qualname in lanes or method in reached, (
            f"{path} ({qualname}) sends a body to a tailnet peer with no lane applying"
            f" {sorted(steps)}: it runs around the redaction pass, the egress descriptor"
            f" and the ledger. Lanes today: {sorted(lanes)}"
        )


def test_the_peer_model_list_sends_nothing_but_a_timeout() -> None:
    """The listing is the one peer call with no fence: it may not grow a body, a header or a
    credential. Every request call in its function takes a URL, `timeout` and `auth`."""
    listings = [
        key for key, (verdict, _) in ROUTES["context"].items() if verdict == PEER_LISTING
    ]
    assert listings, "no peer listing route recorded"
    for path, qualname in listings:
        tree = ast.parse((CONTEXT_SRC / path).read_text())
        where = _qualnames(tree)
        funcs = [
            f
            for f in ast.walk(tree)
            if isinstance(f, ast.FunctionDef | ast.AsyncFunctionDef) and where[id(f)] == qualname
        ]
        assert len(funcs) == 1, f"{path}: {qualname} is gone or ambiguous"
        requests = [
            node
            for node in _own_body(funcs[0])
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and (node.func.attr in VERBS or node.func.attr == "get")
            and "client" in ast.unparse(node.func.value).lower()
        ]
        assert requests, f"{qualname} makes no request — the record is stale"
        for call in requests:
            assert call.func.attr == "get" and len(call.args) == 1, (
                f"{qualname} line {call.lineno}: the listing is a GET of one URL"
            )
            assert {kw.arg for kw in call.keywords} == {"timeout", "auth"}, (
                f"{qualname} line {call.lineno}: the listing may carry only timeout and"
                " auth=None, never a body, a header or a credential"
            )


def test_own_box_routes_stay_on_the_owners_own_boxes() -> None:
    """An `OWN_BOX` route skips the fence because its far end is the owner's own box: a Tiiny
    on a USB link, or a bare model server (`kind: "openai"`) on one of his own Tailscale nodes.
    That is true only while every such route lives in boxes.py, `read_boxes` takes a Tiiny's URL
    through `usb_url` (which checks `USB_NET`) and an openai box's through `tailnet_url`, and
    `BoxLane.owned` keeps an openai box only on a node `Tailnet.own_names` lists, since a node
    a friend shared in passes the `*.ts.net` check too. Move a route out, or let a URL past
    either check, and this goes red."""
    boxed = [key for key, (verdict, _) in ROUTES["context"].items() if verdict == OWN_BOX]
    assert boxed, "no own-box route recorded — the box lane lost its record"
    assert {path for path, _ in boxed} == {"context/boxes.py"}
    tree = ast.parse((CONTEXT_SRC / "context" / "boxes.py").read_text())
    funcs = {
        f.name: f for f in ast.walk(tree) if isinstance(f, ast.FunctionDef | ast.AsyncFunctionDef)
    }
    calls = {
        node.func.id
        for node in ast.walk(funcs["read_boxes"])
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    names_in_read = {n.id for n in ast.walk(funcs["read_boxes"]) if isinstance(n, ast.Name)}
    assert {"usb_url", "tailnet_url"} <= names_in_read, (
        "read_boxes no longer takes its URL through usb_url or tailnet_url")
    names = {n.id for n in ast.walk(funcs["usb_url"]) if isinstance(n, ast.Name)}
    assert "USB_NET" in names, "usb_url no longer checks the address against USB_NET"
    owned = {n.attr for n in ast.walk(funcs["owned"]) if isinstance(n, ast.Attribute)}
    assert "own_names" in owned, "BoxLane.owned no longer asks Tailnet.own_names"
    guarded = {n.attr for n in ast.walk(funcs["_get"]) if isinstance(n, ast.Attribute)}
    sent = {n.attr for n in ast.walk(funcs["_chat_once"]) if isinstance(n, ast.Attribute)}
    assert "owned" in guarded and "owned" in sent, (
        "a box's status read or chat no longer checks BoxLane.owned")


def test_own_peer_routes_reach_only_nodes_tailscale_says_the_owner_owns() -> None:
    """An `OWN_PEER` route skips the fence because its far end is one of the owner's own
    machines. That is true only while every such route lives in own.py, takes its URL from
    `OwnLane.nodes`, and `nodes` takes its hosts from `Tailnet.own_nodes`, which keeps a peer
    only when its owner (`_owner`: the UserID, never a tagged node's) is this node's."""
    owned = [key for key, (verdict, _) in ROUTES["context"].items() if verdict == OWN_PEER]
    assert owned, "no own-peer route recorded — the own lane lost its record"
    assert {path for path, _ in owned} == {"context/own.py"}
    tree = ast.parse((CONTEXT_SRC / "context" / "own.py").read_text())
    funcs = {
        f.name: f for f in ast.walk(tree) if isinstance(f, ast.FunctionDef | ast.AsyncFunctionDef)
    }

    def attributes(func: str) -> set[str]:
        return {n.attr for n in ast.walk(funcs[func]) if isinstance(n, ast.Attribute)}

    for _, qualname in owned:
        assert "nodes" in attributes(qualname.split(".")[-1]), f"{qualname} no longer asks nodes"
    assert "own_nodes" in attributes("nodes"), "OwnLane.nodes no longer asks Tailnet.own_nodes"
    assert "_owner" in attributes("own_nodes"), "own_nodes no longer compares each peer's owner"
    owner_names = {n.value for n in ast.walk(funcs["_owner"]) if isinstance(n, ast.Constant)}
    assert {"Tags", "UserID"} <= owner_names, "_owner no longer reads the UserID and the tags"


def test_cloud_bound_retrieval_cannot_default_its_provenance_filter() -> None:
    """Step 1 of the fence is enforced by a signature, not by a call order: an
    unfiltered cloud-bound retrieval must be a TypeError (THREAT_MODEL.md)."""
    tree = ast.parse((CONTEXT_SRC / "context" / "scroll.py").read_text())
    retrieves = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == "retrieve"
    ]
    assert retrieves, "ScrollStore.retrieve is gone — the provenance filter moved"
    for func in retrieves:
        kwonly = [arg.arg for arg in func.args.kwonlyargs]
        assert "exclude_provenance" in kwonly, "exclude_provenance is no longer keyword-only"
        default = func.args.kw_defaults[kwonly.index("exclude_provenance")]
        assert default is None, "exclude_provenance grew a default — unfiltered no longer raises"


def test_the_unfenced_routes_are_only_the_research_ingress_lane() -> None:
    """Four routes leave the box without the fence: three in research's ingress lane
    (the third is the DNS lookup that vets the host fetch_page reads), and the door's
    Google token call for a friend's own Google sign-in (D.209 chunk 6, decided by the
    owner 2026-12-22). Another one is a decision, not an edit."""
    unfenced = {
        (repo, key)
        for repo, routes in ROUTES.items()
        for key, (verdict, _) in routes.items()
        if verdict == UNFENCED_BY_DESIGN
    }
    assert unfenced == {
        ("research", ("research/fetch.py", "fetch_page")),
        ("research", ("research/fetch.py", "_check_public")),
        ("research", ("research/search.py", "_ddgs_text")),
        ("context", ("context/guests.py", "google_token")),
    }
