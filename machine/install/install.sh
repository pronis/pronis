#!/bin/sh
# hai-install — the one command that turns a fresh Ubuntu user account into a
# HAI OS box. No sudo: everything it writes is under $HOME.
#
#   machine/install/install.sh --dry-run                  # print, execute nothing
#   machine/install/install.sh --trust observer|assistant|partner  # do it
#   machine/install/install.sh                             # do it (--trust assistant)
#
# --trust chooses the autonomy preset once, the run that first writes the
# engine config; change it later by hand, not by a different --trust.
#
# What it leaves behind, and nothing else the owner must learn:
#   one command   this script
#   one config    ~/.config/hai/tokens/ (one per caller), plus ~/.openjarvis/config.toml
#   one secret    ~/.config/hai/credentials/openrouter (asked for once, 0400)
#   one status    machine/doctor/hai-doctor, run last and printed here
# Idempotent: safe to re-run — reports "unchanged" for token, config, units.
set -eu
unset DISPLAY WAYLAND_DISPLAY

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
DREAM_TOML="${HAI_DREAM_TOML:-$ROOT/background/dream.toml}"

# Where the checkouts live, where they come from, and the interpreter every one
# of them is built against. 3.12 is inside every repo's requires-python.
# The sidecars are peers of machine/ inside the composition root since the
# 2026-09-08 relocation, so $ROOT is the default rather than a fixed path: this
# script is always run from inside the checkout the sidecars sit in. Hardcoding
# ~/Documents/GitHub here would make step 3 `uv sync` the pre-relocation copies
# still on disk as a rollback (DECISIONS.md B.15).
REPOS="${HAI_REPOS:-$ROOT}"
GIT_BASE="${HAI_GIT_BASE:-https://github.com/Hurleveur}"
PYTHON_PIN="${HAI_PYTHON:-3.12}"

# "<directory>:<branch>", the engine first — the sidecars are peers.
REPO_LIST="EvolveJarvis:evolve hai-context:main hai-surface:main hai-senses:main
hai-voice:main hai-texting:main hai-research:main hai-hands:main"

# Extras a repo needs beyond its default dependency set. EvolveJarvis without
# `server` installs, imports and tests fine — and then `jarvis serve` exits 1
# with "Server dependencies not installed", so hai-gateway.service crash-loops
# on a box where nobody ever ran the extra by hand (seen 2026-09-08).
extras_for() {
  case "$1" in
    EvolveJarvis) echo "--extra server" ;;
    *) echo "" ;;
  esac
}

TOKEN="$HOME/.config/hai/token"
TOKEN_DIR="$HOME/.config/hai/tokens"
# One token per caller, not one for all: hai-context resolves the caller's name from
# the token it presents, and refuses the cloud escalation lane to anything but the
# gateway (hai_context/app.py, escalate()). Adding a caller means adding it here.
# `claude-code` is the coding agent's permission hook, and the one principal
# whose secret a coding agent's own tool calls can read off disk: it relays
# questions onto the approvals queue and may withdraw its own rows, never
# answer them (approval_routes.py's `_refuse_own_relay`).
PRINCIPALS="gateway surface senses scheduler doctor evals cockpit research claude-code"
# The name after the colon in hai-context.service's LoadCredential= is what
# read_api_key looks for under $CREDENTIALS_DIRECTORY (cloud.py DEFAULT_CREDENTIAL).
CLOUD_CRED_DIR="$HOME/.config/hai/credentials"
CLOUD_CRED="$CLOUD_CRED_DIR/openrouter"
PROXY="http://127.0.0.1:18701"
# ENGINE_CONFIG is resolved at step 5, from OpenJarvis itself — see engine_config().

DRY=0
TRUST=assistant
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1; shift ;;
    --trust)
      shift
      case "${1:-}" in
        observer|assistant|partner|experimental) TRUST="$1" ;;
        *) echo "hai-install: --trust needs observer, assistant, partner, or experimental" >&2; exit 2 ;;
      esac
      shift ;;
    -h|--help) sed -n '2,16p' "$0" | cut -c3- ; exit 0 ;;
    *) echo "hai-install: unknown option: $1 (try --help)" >&2; exit 2 ;;
  esac
done

step() { echo; echo "== $*"; }
note() { echo "   $*"; }
fail() { echo "hai-install: FAIL — $*" >&2; exit 1; }

# Every mutating action goes through run(): one string, printed either way, and
# executed only when this is not a dry run. Nothing else in this script writes.
run() {
  if [ "$DRY" = 1 ]; then
    echo "   would: $1"
  else
    echo "   + $1"
    sh -c "$1" || fail "command failed: $1"
  fi
}

[ "$DRY" = 1 ] && echo "hai-install: DRY RUN — nothing below is executed"
echo "hai-install: checkouts in $REPOS, python $PYTHON_PIN, config in $HOME/.config/hai, trust dial: $TRUST"

# --------------------------------------------------------------------------
step "1/6  tools"
command -v git >/dev/null || fail "git is not installed (apt install git — needs an admin)"
command -v python3 >/dev/null || fail "python3 is not installed"
note "git      $(git --version)"
note "python3  $(python3 --version 2>&1)"
# pygobject (hai-hands) publishes no wheel, so step 3's `uv sync` builds it —
# and pycairo under it — from source against the system cairo and
# gobject-introspection headers. A stock Ubuntu/Mint desktop has neither, and
# the failure otherwise lands deep in step 3 as
# `meson.build:31:12: ERROR: Dependency "cairo" not found (tried pkg-config)`
# (reported 2026-09-18 on Linux Mint 22). Checked here so it costs a second,
# not seven syncs.
MISSING=""
if command -v pkg-config >/dev/null 2>&1; then
  for mod in cairo gobject-introspection-1.0; do
    pkg-config --exists "$mod" 2>/dev/null || MISSING="$MISSING $mod"
  done
else
  MISSING=" pkg-config"
fi
if [ -n "$MISSING" ]; then
  fail "missing build dependencies for pygobject (hai-hands):$MISSING
   These are system packages, so this is the one step that needs an admin:
     sudo apt install libcairo2-dev libgirepository1.0-dev pkg-config python3-dev
   (or your distribution's equivalent). Then re-run this script."
fi
note "headers  cairo, gobject-introspection-1.0 — pygobject builds from source"

UV="$(command -v uv || true)"
if [ -z "$UV" ] && [ -x "$HOME/.local/bin/uv" ]; then UV="$HOME/.local/bin/uv"; fi
if [ -n "$UV" ]; then
  note "uv       $("$UV" --version 2>&1) at $UV"
else
  note "uv is missing — installing it user-locally (no sudo, lands in ~/.local/bin)"
  run "curl -LsSf https://astral.sh/uv/install.sh | sh"
  UV="$HOME/.local/bin/uv"
fi

# --------------------------------------------------------------------------
step "2/6  repositories"
# The remote is named `forgejo`, not `origin`: machine/sync/git_sync.py syncs a
# repository only when it has a remote by that name, and reports "no forgejo
# remote, skipped" for anything else — so a box cloned as `origin` looks healthy
# in the timer's log while never fetching or pushing anything.
for entry in $REPO_LIST; do
  name="${entry%%:*}"; branch="${entry#*:}"; dir="$REPOS/$name"
  if [ ! -d "$dir/.git" ]; then
    run "git clone --origin forgejo --branch $branch $GIT_BASE/$name.git $dir"
    continue
  fi
  # A checkout cloned before 2026-09-18 calls that same remote `origin`. Rename
  # it, but only when it points at $GIT_BASE — a checkout whose origin is GitHub
  # is somebody else's remote and git_sync is right to leave it alone.
  if ! git -C "$dir" remote get-url forgejo >/dev/null 2>&1 \
     && [ "$(git -C "$dir" remote get-url origin 2>/dev/null)" = "$GIT_BASE/$name.git" ]; then
    run "git -C $dir remote rename origin forgejo"
  fi
  if git -C "$dir" remote get-url forgejo >/dev/null 2>&1; then
    remote=forgejo
  else
    remote=origin
  fi
  if [ "$remote" = forgejo ]; then PUSH_PROBE="${PUSH_PROBE:-$dir}"; fi
  if ! git -C "$dir" remote get-url "$remote" >/dev/null 2>&1; then
    # The checkouts on the owner's boxes are carried by Syncthing and have no
    # remote to fetch from — their content is already whatever the other box has.
    note "$name has no remote (Syncthing checkout) — left as is"
  else
    run "git -C $dir fetch --quiet $remote $branch && git -C $dir checkout --quiet $branch && git -C $dir merge --ff-only --quiet $remote/$branch"
  fi
done

# The composition root is cloned by hand before this script exists on the box
# (docs/tutorials/first-box.md), so it is the one checkout the loop never sees —
# and the one whose commits matter most. Same rename, same rule.
if ! git -C "$ROOT" remote get-url forgejo >/dev/null 2>&1 \
   && [ "$(git -C "$ROOT" remote get-url origin 2>/dev/null)" = "$GIT_BASE/hai-os.git" ]; then
  run "git -C $ROOT remote rename origin forgejo"
fi

# The shared memoryfield (D.52): learned pages every instance on this Forgejo
# reads and writes. Not in REPO_LIST — it has no code to `uv sync`, and it exists
# only on the Forgejo instance, so a base without it is a note, not a failure;
# pages stay local until it is cloned.
if [ ! -d "$REPOS/hai-memoryfield/.git" ]; then
  run "GIT_TERMINAL_PROMPT=0 git clone --quiet --origin forgejo $GIT_BASE/hai-memoryfield.git $REPOS/hai-memoryfield 2>/dev/null || echo '   no hai-memoryfield at $GIT_BASE — learned pages stay on this box'"
fi

# Whether the server accepts a push from this box is invisible until something
# pushes, and the first push is the sync timer's, fifteen minutes after everyone
# has stopped watching — so ask now. `push --dry-run` sends no objects and still
# runs the server's receive-pack authorization, which is the part a read-only
# access token fails. A server that does not answer is the ordinary case (it is
# a laptop) and never fails the install.
if [ "$DRY" = 0 ] && [ -n "${PUSH_PROBE:-}" ]; then
  probe_out="$(GIT_TERMINAL_PROMPT=0 git -C "$PUSH_PROBE" push --dry-run forgejo HEAD 2>&1)" && probe=0 || probe=$?
  dashboard="$(git -C "$PUSH_PROBE" remote get-url forgejo | sed 's|/[^/]*/[^/]*$||')/user/settings/applications"
  if [ "$probe" = 0 ]; then
    note "forgejo accepts a push from this box — the sync can move commits both ways"
  elif echo "$probe_out" | grep -qiE "could not resolve|couldn't connect|failed to connect|timed out|no route to host"; then
    note "forgejo did not answer — asleep or off the tailnet; the sync will catch up later"
  else
    note "forgejo refuses a push from this box:"
    echo "$probe_out" | sed 's/^/     /'
    note "that is usually a read-only or missing access token. Mint one with write"
    note "scope at $dashboard, then store it and re-run this script:"
    note "  git config --global credential.helper store && git -C $PUSH_PROBE fetch forgejo"
  fi
fi

# --------------------------------------------------------------------------
step "3/6  dependencies (uv sync --locked, python $PYTHON_PIN)"
note "--locked: the committed uv.lock decides every version, never the resolver"
for entry in $REPO_LIST; do
  name="${entry%%:*}"; dir="$REPOS/$name"
  if [ "$DRY" = 0 ] && [ ! -f "$dir/pyproject.toml" ]; then
    fail "$dir has no pyproject.toml — step 2 did not produce a checkout"
  fi
  run "cd $dir && $UV sync --locked --python $PYTHON_PIN $(extras_for "$name")"
done

# --------------------------------------------------------------------------
step "4/6  local tokens (one per principal)"
note "one file per caller under $TOKEN_DIR, mode 0600, minted once and never rotated"
run "mkdir -p $TOKEN_DIR && chmod 700 $TOKEN_DIR"
for principal in $PRINCIPALS; do
  file="$TOKEN_DIR/$principal"
  if [ -s "$file" ]; then
    note "$file exists and is non-empty — unchanged"
  elif [ "$principal" = gateway ] && [ -s "$TOKEN" ]; then
    # An already-installed box: the one shared secret becomes the gateway's, so
    # everything still reading $TOKEN — the engine's LLAMACPP_API_KEY, hai-research,
    # the cockpit URL in the docs — keeps authenticating exactly as it does today.
    # Only the other principals get a secret of their own, and only they lose the
    # cloud escalation lane.
    run "umask 077 && cp $TOKEN $file && chmod 600 $file"
    note "seeded $file from the existing shared token — nothing that reads it breaks"
  else
    # Written by python under umask 077 so the bytes are never on a command line
    # and the file is never briefly world-readable (Spec 2 rule 5).
    run "umask 077 && python3 -c 'import secrets,sys;sys.stdout.write(secrets.token_hex(32))' > $file"
    run "chmod 600 $file"
  fi
done
# The pre-migration path stays: a sidecar reads $TOKEN_DIR when it exists and falls
# back to this file when it does not, so a box between the two states still starts.
if [ -s "$TOKEN" ]; then
  note "$TOKEN exists and is non-empty — unchanged"
else
  run "umask 077 && cp $TOKEN_DIR/gateway $TOKEN && chmod 600 $TOKEN"
fi
note "every sidecar reads $TOKEN_DIR by default (HAI_TOKEN_DIR overrides it);"
note "the gateway unit exports its own token as LLAMACPP_API_KEY for the engine"

# The cloud escalation key. hai-context.service loads it as a systemd credential
# (LoadCredential=openrouter:...), which read_api_key finds at
# $CREDENTIALS_DIRECTORY/openrouter — so the bytes never sit in a unit file, a
# repo, or the process environment of anything but the proxy.
# systemd fails a unit whose LoadCredential source is missing (exit 243, verified
# on systemd 255), while cloud.py treats an absent key as "lane unconfigured" and
# not an error. Both hold only if the file always exists: an empty one loads
# fine and read_api_key returns "", so a skipped prompt writes the empty file
# rather than nothing.
echo
note "cloud escalation key (OpenRouter) — $CLOUD_CRED, mode 0400"
if [ -s "$CLOUD_CRED" ]; then
  note "$CLOUD_CRED exists and is non-empty — unchanged"
elif [ "$DRY" = 1 ]; then
  echo "   would: prompt for the OpenRouter key and write $CLOUD_CRED (mode 0400)"
elif [ -t 0 ]; then
  run "mkdir -p $CLOUD_CRED_DIR && chmod 700 $CLOUD_CRED_DIR"
  # The only write in this script that does not go through run(): run() prints
  # the command it executes, and this one carries the key.
  printf '   OpenRouter API key (paste, or press enter to skip — input is hidden): '
  trap 'stty echo 2>/dev/null; exit 130' INT
  stty -echo 2>/dev/null || true
  IFS= read -r CLOUD_KEY || CLOUD_KEY=""
  stty echo 2>/dev/null || true
  trap - INT
  echo
  # rm first: a 0400 file cannot be truncated even by its owner, and the only
  # file that reaches here is an empty placeholder from an earlier run.
  (umask 077; rm -f "$CLOUD_CRED"; printf '%s' "$CLOUD_KEY" > "$CLOUD_CRED")
  chmod 400 "$CLOUD_CRED"
  if [ -s "$CLOUD_CRED" ]; then
    note "wrote $CLOUD_CRED (${#CLOUD_KEY} chars), mode 0400 — the lane is configured"
  else
    note "no key entered — the cloud escalation lane stays unconfigured"
  fi
  unset CLOUD_KEY
else
  run "mkdir -p $CLOUD_CRED_DIR && chmod 700 $CLOUD_CRED_DIR"
  run "umask 077 && rm -f $CLOUD_CRED && : > $CLOUD_CRED && chmod 400 $CLOUD_CRED"
  note "not a terminal — no prompt; the cloud escalation lane stays unconfigured"
  note "to configure it, from a terminal: re-run this script, or write the key yourself:"
  note "    (umask 077; printf %s '<key>' > $CLOUD_CRED) && chmod 400 $CLOUD_CRED"
fi

# --------------------------------------------------------------------------
step "5/6  systemd --user units + engine config"
run "sh $ROOT/machine/boot/install.sh"

# One command on PATH, matching the header's "one command" promise — a
# two-line wrapper rather than a symlink because haictl.py's own shebang is
# plain `env python3` and RULES.md's hai-os python runs under EvolveJarvis's
# venv. Bypasses run() the same way the cloud key below does: it writes
# content, not a single command line.
HAICTL_BIN="$HOME/.local/bin/haictl"
case ":$PATH:" in
  *":$HOME/.local/bin:"*) ;;
  *) note "$HOME/.local/bin is not on PATH — haictl will still be written there; add it to your shell rc yourself, this script never edits one" ;;
esac
if [ -f "$HAICTL_BIN" ] && grep -qF "$ROOT/machine/boot/haictl.py" "$HAICTL_BIN" 2>/dev/null; then
  note "$HAICTL_BIN exists and already points at this checkout — unchanged"
elif [ "$DRY" = 1 ]; then
  echo "   would: write $HAICTL_BIN (wrapper to $ROOT/machine/boot/haictl.py under EvolveJarvis's venv)"
else
  mkdir -p "$HOME/.local/bin"
  printf '#!/bin/sh\nexec "%s/EvolveJarvis/.venv/bin/python" "%s/machine/boot/haictl.py" "$@"\n' "$ROOT" "$ROOT" > "$HAICTL_BIN"
  chmod +x "$HAICTL_BIN"
  echo "   + wrote $HAICTL_BIN"
fi

# The one unit this script does enable. Everything else waits for the owner,
# because starting the composition is their call — but a box whose repositories
# live on someone else's server is behind from the moment it is built, and a
# sync that only fetches and pushes commits decides nothing. It is also the unit
# nothing else pulls up: hai-git-sync.service is deliberately not PartOf=
# hai.target, so without this line it would sit installed and idle.
if [ -n "${PUSH_PROBE:-}" ]; then
  run "systemctl --user enable --now hai-git-sync.timer"
fi

# Where OpenJarvis reads its config is NOT a fixed path: get_config_dir()
# takes $OPENJARVIS_HOME, then $XDG_DATA_HOME/openjarvis, then ~/.openjarvis.
# A box that exports XDG_DATA_HOME (Arch/Omarchy does, and so does its systemd
# --user manager) reads ~/.local/share/openjarvis/config.toml, so writing
# ~/.openjarvis/config.toml there leaves the engine on its localhost:8080
# default and hai-gateway crash-loops with "Requested engine 'llamacpp' is
# unavailable" (seen 2026-09-08). Ask the engine instead of guessing.
engine_config() {
  ENGINE_PY="$REPOS/EvolveJarvis/.venv/bin/python"
  if [ -x "$ENGINE_PY" ]; then
    "$ENGINE_PY" -c 'from openjarvis.core.paths import get_config_path; print(get_config_path())' 2>/dev/null && return 0
  fi
  # Dry run on a box where step 3 has not built the venv yet: mirror
  # get_config_dir()'s precedence by hand so the transcript is still readable.
  if [ -n "${OPENJARVIS_HOME:-}" ]; then
    echo "$OPENJARVIS_HOME/config.toml"
  elif [ -n "${XDG_DATA_HOME:-}" ]; then
    echo "$XDG_DATA_HOME/openjarvis/config.toml"
  else
    echo "$HOME/.openjarvis/config.toml"
  fi
}
ENGINE_CONFIG="$(engine_config)"
note "engine config: $ENGINE_CONFIG"

# matrix.plugin lives at hai-senses/matrix/, outside src/, so the gateway's
# PYTHONPATH can't reach it yet. hai_context.memory.plugin is in: D.9 closed on
# 2026-09-08 with a store of its own under XDG state, which the gateway unit
# creates and points the plugin at — never the owner's, which their editor's
# own anneal server is holding open.
PLUGIN_MODULES='["hai_senses.plugin", "hai_context.memory.plugin", "hai_research.plugin", "background.plugin"]'
# Registering a tool is not offering it. `ToolRegistry.register` puts a tool in
# the process; `cli/serve.py::_resolve_allowed_tools` decides what the agent is
# handed, and with no [tools] section it falls back to its own default
# ({think, calculator, web_search}). With all three plugins loaded and all three
# tools registered, the engine still answered "I cannot call the notify tool
# because it is not available in my current toolset" (2026-09-14). This list
# replaces that default rather than extending it, so the defaults are named again.
ENABLED_TOOLS='["think", "calculator", "web_search", "research", "notify", "code"]'
# The dial's approval bars, rendered by the one place they are allowed to
# live (background/trust.py) — never a second copy of the table in shell.
SECURITY_TOML="$(PYTHONPATH="$ROOT/background" python3 -c '
import sys
from trust import Dial, security_toml
sys.stdout.write(security_toml(Dial(sys.argv[1])))
' "$TRUST")"

FRESH_CONFIG=0
if [ ! -f "$ENGINE_CONFIG" ]; then
  FRESH_CONFIG=1
  run "mkdir -p $(dirname "$ENGINE_CONFIG")"
  # hai-context/examples/config.toml is where this block comes from; only the
  # hop itself is written here, so the file stays one screen for a cold reader.
  run "cat > $ENGINE_CONFIG <<'TOML'
# OpenJarvis engine config, written by hai-os/machine/install/install.sh.
# The hop is: OpenJarvis -> hai-context ($PROXY) -> llama-server (:18703).
# Pointing the engine host at the proxy is the whole integration: the proxy
# authenticates the call, records the exchange verbatim and keeps the scroll.
# Everything else it can do (cloud escalation, privacy mode) is documented in
# hai-context/examples/config.toml.

[engine.llamacpp]
host = \"$PROXY\"

# hai-context and hai-senses register through OpenJarvis's plugin loader —
# SYSTEM.md's how-it-enters cells for both name this module list. modules
# alone does nothing for the channel: serve() also needs [channel] below,
# or _resolve_channel returns None and the senses queue never drains.
[tools]
enabled = $ENABLED_TOOLS

[plugins]
modules = $PLUGIN_MODULES

[channel]
enabled = true
default_channel = \"senses\"

# THREAT_MODEL T19: upstream ships anonymous usage analytics switched on,
# pointed at the OpenJarvis project's own PostHog server (AnalyticsConfig in
# openjarvis/core/config.py). Every HAI OS install opts out here rather than
# diverging the public fork's default. Delete this section for upstream.
[analytics]
enabled = false
TOML"
  # The file is ours, just created — append is completing it, not editing a
  # hand-maintained one, so this is the one case that writes unconditionally.
  run "cat >> $ENGINE_CONFIG <<'TOML'

$SECURITY_TOML
TOML"
else
  if grep -q '18701' "$ENGINE_CONFIG" 2>/dev/null; then
    note "$ENGINE_CONFIG already points the engine at $PROXY — unchanged"
  else
    note "$ENGINE_CONFIG exists and does not name the proxy — not overwritten."
    note "Add this to it by hand, then re-run:"
    note "    [engine.llamacpp]"
    note "    host = \"$PROXY\""
  fi
  if grep -q '^\[tools\]' "$ENGINE_CONFIG" 2>/dev/null; then
    note "$ENGINE_CONFIG already has a [tools] section — unchanged"
  else
    note "$ENGINE_CONFIG exists and has no [tools] section — not overwritten."
    note "Without one the agent is offered the engine's default three tools only,"
    note "and research/notify/code are registered but never reachable. Add:"
    note "    [tools]"
    note "    enabled = $ENABLED_TOOLS"
  fi
  if grep -q '^\[plugins\]' "$ENGINE_CONFIG" 2>/dev/null; then
    note "$ENGINE_CONFIG already has a [plugins] section — unchanged"
  else
    note "$ENGINE_CONFIG exists and has no [plugins] section — not overwritten."
    note "Add this to it by hand, then re-run:"
    note "    [plugins]"
    note "    modules = $PLUGIN_MODULES"
  fi
  if grep -q '^\[channel\]' "$ENGINE_CONFIG" 2>/dev/null; then
    note "$ENGINE_CONFIG already has a [channel] section — unchanged"
  else
    note "$ENGINE_CONFIG exists and has no [channel] section — not overwritten."
    note "Add this to it by hand, then re-run:"
    note "    [channel]"
    note "    enabled = true"
    note "    default_channel = \"senses\""
  fi
  if grep -q '^\[analytics\]' "$ENGINE_CONFIG" 2>/dev/null; then
    note "$ENGINE_CONFIG already has an [analytics] section — unchanged"
  else
    note "$ENGINE_CONFIG exists and has no [analytics] section — not overwritten."
    note "Upstream ships usage analytics on; add this to opt out, then re-run:"
    note "    [analytics]"
    note "    enabled = false"
  fi
  if grep -q '^\[security\.approval_policy\]' "$ENGINE_CONFIG" 2>/dev/null; then
    note "$ENGINE_CONFIG already has a [security.approval_policy] section — unchanged"
  else
    note "$ENGINE_CONFIG exists and has no [security.approval_policy] section — not overwritten."
    note "Add this to it by hand, then re-run:"
    printf '%s\n' "$SECURITY_TOML" | while IFS= read -r line; do note "    $line"; done
  fi
  # A config written before 2026-09-08 has the approval policy and neither of
  # these, so the check above passes while the box runs without them. Both
  # default to false upstream, and off is not a control (THREAT_MODEL T01, T11).
  if grep -q '^taint_tracking' "$ENGINE_CONFIG" 2>/dev/null; then
    note "$ENGINE_CONFIG already sets taint_tracking — unchanged"
  else
    note "$ENGINE_CONFIG does not set taint_tracking — external content is not stamped."
    note "Add this to it by hand, under a [security] section, then re-run:"
    note "    taint_tracking = true"
  fi
  if grep -q '^sink_policy_asks' "$ENGINE_CONFIG" 2>/dev/null; then
    note "$ENGINE_CONFIG already sets sink_policy_asks — unchanged"
  else
    note "$ENGINE_CONFIG does not set sink_policy_asks — a sink-policy hit is refused"
    note "outright rather than put to you. Add this under [security]:"
    note "    sink_policy_asks = true"
  fi
  if grep -q '^trust_local_mcp' "$ENGINE_CONFIG" 2>/dev/null; then
    note "$ENGINE_CONFIG already sets trust_local_mcp — unchanged"
  else
    note "$ENGINE_CONFIG does not set trust_local_mcp — every MCP result is external,"
    note "so an anneal recall widens the turn's taint set. Add this under [security]:"
    note "    trust_local_mcp = true"
  fi
  # A config written before 2026-09-11 has neither of these: without the first
  # the engine attaches no auth middleware at all and any process on the box can
  # answer the approval that was gating it (D.17); the second is what lets a
  # coding agent's pre-tool hook ask these same bars, and is useless alone.
  if grep -q '^require_auth' "$ENGINE_CONFIG" 2>/dev/null; then
    note "$ENGINE_CONFIG already sets require_auth — unchanged"
  else
    note "$ENGINE_CONFIG does not set require_auth — with no api_key the engine"
    note "serves every /v1/* path to any local process, /v1/approvals/<id>/approve"
    note "included. Add this under [security], then restart hai-gateway:"
    note "    require_auth = true"
  fi
  if grep -q '^policy_decide_endpoint' "$ENGINE_CONFIG" 2>/dev/null; then
    note "$ENGINE_CONFIG already sets policy_decide_endpoint — unchanged"
  else
    note "$ENGINE_CONFIG does not set policy_decide_endpoint — a coding agent's"
    note "pre-tool hook has no gate to ask, so the omp-hai launcher blocks every"
    note "tool call. Add this under [security] (with require_auth, never alone):"
    note "    policy_decide_endpoint = true"
  fi
  if grep -q '^policy_write_principals' "$ENGINE_CONFIG" 2>/dev/null; then
    note "$ENGINE_CONFIG already sets policy_write_principals — unchanged"
  else
    note "$ENGINE_CONFIG does not set policy_write_principals — the cockpit's gate"
    note "panel shows omp-hai's bar and rules but cannot change them. Add this under"
    note "[security], then restart hai-gateway:"
    note '    policy_write_principals = ["cockpit"]'
  fi
  if grep -q '^memory_wrap_principals' "$ENGINE_CONFIG" 2>/dev/null; then
    note "$ENGINE_CONFIG already sets memory_wrap_principals — unchanged"
  else
    note "$ENGINE_CONFIG does not set memory_wrap_principals — the dream tick"
    note "cannot land its anneal wrap. Add this under [security], then restart hai-gateway:"
    note '    memory_wrap_principals = ["scheduler"]'
  fi
  # A config written before 2026-09-27 has no sandboxed bar, and the engine then
  # asks about every call the coder lane's bwrap run makes (D.51). The value is
  # the dial's, taken from the same rendering a fresh config gets.
  if grep -q '^sandboxed' "$ENGINE_CONFIG" 2>/dev/null; then
    note "$ENGINE_CONFIG already sets a sandboxed bar — unchanged"
  else
    note "$ENGINE_CONFIG sets no sandboxed bar — the coder lane's sandboxed runs ask"
    note "you about every call. Add this under [security.approval_policy], then restart hai-gateway:"
    note "    $(printf '%s\n' "$SECURITY_TOML" | grep '^sandboxed')"
  fi
  if grep -q '^\[channel\.identity\]' "$ENGINE_CONFIG" 2>/dev/null; then
    note "$ENGINE_CONFIG already has a [channel.identity] section — unchanged"
  else
    note "$ENGINE_CONFIG has no [channel.identity] section — a stranger and the owner"
    note "are the same principal. Add this to it by hand, then re-run:"
    note "    [channel.identity]"
    note "    enabled = true"
    note "    owner = []"
    note "    trusted = []"
  fi
fi

if [ "$FRESH_CONFIG" = 1 ]; then
  # The dial is chosen once, on the run that creates the engine config; a
  # later --trust never rewrites it out from under a hand edit.
  #
  # This is the only thing the installer writes outside $HOME, so it is the
  # only one a redirected home does not make harmless: $ROOT is the script's
  # own checkout whatever the environment says. DREAM_TOML is what a test box
  # points somewhere else — without it, the suite reset the owner's live dial
  # on every run.
  run "sed -i 's/^dial = .*/dial = \"$TRUST\"/' $DREAM_TOML"
fi

# The coding lane's omp profile. `background/coder.py` and the cockpit's
# "omp — through hai-context" terminal both spawn omp with `--profile hai
# --model hai/hai-local`, and omp routes a turn by the model name its profile
# carries: with no such profile on disk both fail inside omp on a fresh box.
# The template is the repo's own, copied verbatim — `hai-local` is the alias
# hai-llama-server.service serves under, so nothing in it is box-specific.
# Never overwritten: the file may carry a second provider the owner added.
OMP_PROFILE="$HOME/.omp/profiles/hai/agent/models.yml"
echo
note "omp coding profile — $OMP_PROFILE"
if [ -f "$OMP_PROFILE" ]; then
  note "$OMP_PROFILE exists — unchanged"
  if ! grep -q 'id: hai-local' "$OMP_PROFILE" 2>/dev/null; then
    note "it does not carry the model id \`hai-local\`, which is what the coding lane"
    note "and the gated terminal ask for. Compare it with $REPOS/hai-surface/omp-hai-models.yml"
  fi
elif [ "$DRY" = 0 ] && [ ! -f "$REPOS/hai-surface/omp-hai-models.yml" ]; then
  note "no template at $REPOS/hai-surface/omp-hai-models.yml — the coding lane has no profile"
else
  run "mkdir -p $(dirname "$OMP_PROFILE") && cp $REPOS/hai-surface/omp-hai-models.yml $OMP_PROFILE"
fi

# A re-run on a box that is already up: every running unit whose code moved after
# it started comes back on the new code, and a stopped one stays stopped — the
# same step hai-git-sync.timer takes after each pull (machine/sync/README.md).
if [ -x "$REPOS/EvolveJarvis/.venv/bin/python" ]; then
  run "$REPOS/EvolveJarvis/.venv/bin/python $ROOT/machine/sync/git_sync.py --restart-only"
fi

# --------------------------------------------------------------------------
step "6/6  hai-doctor"
if [ "$DRY" = 1 ]; then
  echo "   would: $ROOT/machine/doctor/hai-doctor"
  echo
  echo "hai-install: dry run complete — nothing was written"
  exit 0
fi
# Red lines here are expected on a first install: nothing is started yet, and
# starting it is the owner's call, not the installer's. The doctor's own exit
# code is reported, never inherited.
"$ROOT/machine/doctor/hai-doctor" || note "(doctor found red lines — expected until the target is started)"

echo
echo "hai-install: done"
if command -v haictl >/dev/null 2>&1; then
  echo "  up:      haictl up   (down/restart/status also work; haictl.py start still does)"
else
  echo "  up:      $ROOT/machine/boot/haictl.py start   ($HOME/.local/bin/haictl was written but is not on PATH yet — open a new shell)"
fi
echo "  status:  $ROOT/machine/doctor/hai-doctor"
if [ -n "${PUSH_PROBE:-}" ]; then
  echo "  sync:    enabled — journalctl --user -u hai-git-sync.service -n 20"
fi
# The model backend is not installed here on purpose — see model-backend.sh's
# header. Without it hai-llama-server.service skips silently (its own
# ConditionPathExists) and the box comes up with no model behind the proxy, so
# a cold reader has to be told the step exists.
if [ ! -x "$HOME/Documents/GitHub/llama.cpp/build/bin/llama-server" ]; then
  echo
  echo "  no model backend on this box yet — hai-llama-server will skip."
  echo "  size first:  $ROOT/machine/install/model-backend.sh --dry-run"
  echo "  then:        $ROOT/machine/install/model-backend.sh"
fi
