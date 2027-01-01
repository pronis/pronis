#!/bin/sh
# install — the one command that turns a fresh Ubuntu user account into a
# pronis box. No sudo: everything it writes is under $HOME.
#
#   machine/install/install.sh --dry-run                  # print, execute nothing
#   machine/install/install.sh --trust observer|assistant|partner  # do it
#   machine/install/install.sh                             # do it (--trust assistant)
#   machine/install/install.sh --messages off|own|friend   # chat server, once (default off)
#   machine/install/install.sh --bridges signal,whatsapp   # apps to bridge when Messages is own ("" = none)
#   machine/install/install.sh --push on|off              # phone push for approvals, ntfy (default off)
#
# --trust chooses the autonomy preset once, the run that first writes the
# engine config; change it later by hand, not by a different --trust.
# --messages is stored in ~/.config/pronis/messages and kept by a re-run without
# the flag. Chat is the `messages` addon (texting): --messages own or friend also enables it (a re-run never does: the Marketplace switch stands), and its
# install hook then runs this box's Matrix server (own, D.76); off enables nothing.
#
# What it leaves behind, and nothing else the owner must learn:
#   one command   this script
#   one config    ~/.config/pronis/tokens/ (one per caller), plus ~/.openjarvis/config.toml
#   one secret    ~/.config/pronis/credentials/openrouter (asked for once, 0400)
#   one status    machine/doctor/doctor, run last and printed here
# Idempotent: safe to re-run — reports "unchanged" for token, config, units.
set -eu
unset DISPLAY WAYLAND_DISPLAY

HERE="$(cd "$(dirname "$0")" && pwd -P)"
# Every run is in the journal too: journalctl --user -t install
. "$HERE/../boot/journal-tee.sh"
journal_tee install
ROOT="$(cd "$HERE/../.." && pwd)"
# The shared folder this box has now: .pronis-shared once setup moved it (box_paths.shared_name), else .hai-shared.
if [ -d "$ROOT/.hai-shared" ] && [ ! -L "$ROOT/.hai-shared" ] && [ ! -d "$ROOT/.pronis-shared" ]; then SHARED=.hai-shared; else SHARED=.pronis-shared; fi
DREAM_TOML="${PRONIS_DREAM_TOML:-$ROOT/background/dream.toml}"
# The owner's overlay beside it (D.59): gitignored, synced by Syncthing, and
# the only file the dial is ever written to.
DREAM_LOCAL="${DREAM_TOML%.toml}.local.toml"

# Where the checkouts live, where they come from, and the interpreter every one
# of them is built against. 3.12 is inside every repo's requires-python.
# The sidecars are peers of machine/ inside the composition root since the
# 2026-09-08 relocation, so $ROOT is the default rather than a fixed path: this
# script is always run from inside the checkout the sidecars sit in. Hardcoding
# ~/Documents/GitHub here would make step 3 `uv sync` the pre-relocation copies
# still on disk as a rollback (DECISIONS.md B.15).
REPOS="${PRONIS_REPOS:-$ROOT}"
NAME="$(head -n 1 "$ROOT/NAME")"  # the system's display name, one file for every rename
# The server the checkout itself came from, so a box built from one server takes the rest from it too.
GIT_BASE="${PRONIS_GIT_BASE:-$(python3 "$ROOT/machine/install/companions.py" git-base)}"
GIT_BASE="${GIT_BASE:-https://github.com/pronis}"
# Column $2 of local name `$1` in $NAMES (step 2); a name not in it is its own.
named() { printf '%s\n' "$NAMES" | awk -v name="$1" -v col="$2" '$1 == name { print $col; found = 1 } END { if (!found) print name }'; }
# The checkout directory of local name `$1` as it is on disk now: its public name once rename_folders has moved
# it (step 2 below), the old one before, so a path is never written to a directory that is not there yet.
checkout() {
  _pub="$(named "$1" 2)"
  if [ -d "$REPOS/$_pub" ] && [ ! -L "$REPOS/$_pub" ]; then echo "$REPOS/$_pub"; else echo "$REPOS/$1"; fi
}
SYNC_REMOTE=origin
# Repositories step 2 did not get (not on the server, or private and refused for want of a login): later steps skip them.
ABSENT=""
PYTHON_PIN="${PRONIS_PYTHON:-3.12}"

# "<directory>:<branch>", the engine first — the sidecars are peers. voice stays core: Talk's
# speech in and out (surface's voice.py) and pronis-whisper.socket run its engines; only the wake word
# (pronis-wake.service, the voice addon) is optional.
REPO_LIST="EvolveJarvis:evolve context:main surface:main senses:main
voice:main texting:main"

# GPU transcription (pronis-whisper.socket) exists only where an NVIDIA GPU does; its CUDA
# wheels are voice's `gpu` group, which a plain sync would prune. A driver updated but not
# yet rebooted makes nvidia-smi answer only "version mismatch": the card is still there.
HAS_GPU=0
if nvidia-smi -L 2>&1 | grep -qE '^GPU|version mismatch'; then HAS_GPU=1; fi

# Extras a repo needs beyond its default dependency set. EvolveJarvis without
# `server` installs, imports and tests fine — and then `jarvis serve` exits 1
# with "Server dependencies not installed", so pronis-gateway.service crash-loops
# on a box where nobody ever ran the extra by hand (seen 2026-09-08).
# `dev` holds pytest: a sync without it uninstalls pytest, and every repo's test
# gate then fails on the next run (seen 2026-09-27). voice keeps pytest in a
# dependency group, which `uv sync` installs by default, so it names no extra.
extras_for() {
  case "$1" in
    # documents: Word and PDF for document_write, which the phone's engines run here.
    # browser: Playwright for the browser_* tools (its Chromium is downloaded below).
    EvolveJarvis) echo "--extra server --extra dev --extra documents --extra browser" ;;
    voice) [ "$HAS_GPU" = 1 ] && echo "--group gpu" || echo "" ;;
    # bridge: openjarvis, which senses-sources' tests import through senses.channel on this venv.
    senses) echo "--extra dev --extra bridge" ;;
    *) echo "--extra dev" ;;
  esac
}

# The box's folders are `pronis`. A box migrate_pronis has not moved yet (it runs in step 2) still holds them under their
# earlier name: resolved here and again after the move, so a write before it is carried along and none creates `pronis`
# beside it, which migrate would refuse as a pair of real folders. A box with neither takes `pronis`.
box_folders() {
  _folder() { if [ -d "$HOME/$1/hai" ] && [ ! -d "$HOME/$1/pronis" ]; then echo "$HOME/$1/hai"; else echo "$HOME/$1/pronis"; fi; }
  CFG="$(_folder .config)"; STATE="$(_folder .local/state)"; SHARE="$(_folder .local/share)"
  TOKEN="$CFG/token"
  TOKEN_DIR="$CFG/tokens"
  CLOUD_CRED_DIR="$CFG/credentials"
  CLOUD_CRED="$CLOUD_CRED_DIR/openrouter"
  ROOT_LINK="$SHARE/root"
  MESSAGES_FILE="$CFG/messages"
  BRIDGES_FILE="$CFG/bridges"
}
box_folders
# One token per caller, not one for all: context resolves the caller's name from
# the token it presents, and refuses the cloud escalation lane to anything but the
# gateway (context/app.py, escalate()). Adding a caller means adding it here.
# `claude-code` is the coding agent's permission hook, and the one principal
# whose secret a coding agent's own tool calls can read off disk: it relays
# questions onto the approvals queue and may withdraw its own rows, never
# answer them (approval_routes.py's `_refuse_own_row`). `omp` is the same for the
# omp agents (the omp-door tab, a Coder panel run, the engine's `code` tool): their
# PRONIS_TOKEN, which raises its own rows and may never answer them. `jarvis` runs the
# local agent turns an owner's `@jarvis` in a bridged chat starts (surface
# jarvis_turn.py): it writes no long-term memory (only `surface` is in
# memory_write_principals) and cannot approve `code`, an always-ask tool only
# `cockpit` approves.
PRINCIPALS="gateway surface senses scheduler doctor evals cockpit research claude-code omp jarvis phone redteam"
# The name after the colon in pronis-context.service's LoadCredential= is what
# read_api_key looks for under $CREDENTIALS_DIRECTORY (cloud.py DEFAULT_CREDENTIAL).
PROXY="http://127.0.0.1:18701"
# ENGINE_CONFIG is resolved at step 5, from OpenJarvis itself — see engine_config().

DRY=0
TRUST=assistant
MESSAGES_FLAG=""
PUSH_FLAG=""
BRIDGES_FLAG=""
BRIDGES_SET=0
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1; shift ;;
    --trust)
      shift
      case "${1:-}" in
        observer|assistant|partner|experimental) TRUST="$1" ;;
        *) echo "install: --trust needs observer, assistant, partner, or experimental" >&2; exit 2 ;;
      esac
      shift ;;
    --messages)
      shift
      case "${1:-}" in
        off|own|friend) MESSAGES_FLAG="$1" ;;
        *) echo "install: --messages needs off, own, or friend" >&2; exit 2 ;;
      esac
      shift ;;
    --push)
      shift
      case "${1:-}" in
        on|off) PUSH_FLAG="$1" ;;
        *) echo "install: --push needs on or off" >&2; exit 2 ;;
      esac
      shift ;;
    --bridges)
      shift
      # Only the shape is checked here; the addon's install hook says which names it cannot enable.
      BRIDGES_FLAG="$(printf '%s' "${1:-}" | tr ',' ' ' | xargs)"
      case "$BRIDGES_FLAG" in *[!a-z0-9_\ ]*) echo "install: --bridges needs network names such as signal,whatsapp" >&2; exit 2 ;; esac
      BRIDGES_SET=1
      shift ;;
    -h|--help) sed -n '2,20p' "$0" | cut -c3- ; exit 0 ;;
    *) echo "install: unknown option: $1 (try --help)" >&2; exit 2 ;;
  esac
done

# Detect a clean account before creating folders. A missing token/config on an old box
# must never change which process writes snapshots.
OBSERVER_SETUP=""
if [ -f "$ROOT/background/observe_timer.py" ] && python3 "$ROOT/background/observe_timer.py" --is-new; then
  OBSERVER_SETUP=" --new-box"
fi

# A box with neither folder gets `pronis` now: the Python readers (pronis_env.home) answer `pronis` only, so a first
# write by them would land in a folder this script no longer looks in. An unmoved earlier folder takes `pronis` as a
# second name until migrate moves it, for the same readers.
if [ "$DRY" != 1 ]; then
  python3 "$ROOT/machine/install/migrate_pronis.py" --bridge
  for _kind in .config .local/state .local/share; do
    [ -e "$HOME/$_kind/hai" ] || [ -e "$HOME/$_kind/pronis" ] || mkdir -p "$HOME/$_kind/pronis"
  done
  box_folders
fi

step() { echo; echo "== $*"; }
note() { echo "   $*"; }
# What did not finish but did not stop the install: named in the closing summary, tried again next run.
INCOMPLETE=""
fail() { echo "install: FAIL — $*" >&2; exit 1; }

# Every run points the box's root link and units at its own checkout, so one started from a
# worktree would move a live box onto a branch (a rename worktree with no engine broke every
# hook, 2026-12-09). A box with no root yet, or the root's own checkout, goes on.
if [ -f "$ROOT/.git" ] && [ -d "$ROOT_LINK" ] && [ "$(cd "$ROOT_LINK" && pwd -P)" != "$(cd "$ROOT" && pwd -P)" ] \
   && [ "${PRONIS_INSTALL_FROM_WORKTREE:-}" != 1 ]; then
  fail "$ROOT is a git worktree and this box runs $(cd "$ROOT_LINK" && pwd -P): run install.sh from that checkout (PRONIS_INSTALL_FROM_WORKTREE=1 to move the box onto this one)"
fi

# Every mutating action goes through run(): one string, printed either way, and
# executed only when this is not a dry run. Nothing else in this script writes.
run() {
  # The command without its `|| echo 'WARNING: ...'` fallback: printed, that read as the warning firing.
  shown=${1%%" || echo"*}
  shown=${shown%%" || {"*}
  if [ "$DRY" = 1 ]; then
    echo "   would: $shown"
  else
    echo "   + $shown"
    sh -c "$1" || fail "command failed: $1"
  fi
}

# The units and .mcp.json still name .hai-shared (a unit cannot pick): a box on the new folder keeps the old name as a link to it,
# so a fresh box (neither exists) gets the real .pronis-shared and that link, never a second real folder.
if [ "$SHARED" = .pronis-shared ] && [ ! -e "$ROOT/.hai-shared" ] && [ ! -L "$ROOT/.hai-shared" ]; then
  run "mkdir -p '$ROOT/.pronis-shared' && ln -s .pronis-shared '$ROOT/.hai-shared'"
fi

# MESSAGES_FLAG (from --messages) wins and is stored; with no flag the stored answer stands, and a
# missing or unreadable one means off. BRIDGES likewise (`~/.config/pronis/bridges`, space separated).
MESSAGES="${MESSAGES_FLAG:-$(cat "$MESSAGES_FILE" 2>/dev/null || true)}"
case "$MESSAGES" in off|own|friend) ;; *) MESSAGES=off ;; esac
if [ "$BRIDGES_SET" = 1 ]; then BRIDGES="$BRIDGES_FLAG"; else BRIDGES="$(cat "$BRIDGES_FILE" 2>/dev/null || true)"; fi
# F4d (D.195): a Docker container loses its `hai-` prefix. The new one is started on the old one's
# mounts and port and the old one is removed only once the new one answers, so the data is never
# left with no container and never lands in a new empty volume.
have_container() { docker inspect "$1" >/dev/null 2>&1; }
# answers CMD...: true once CMD succeeds, within PRONIS_ANSWER_TRIES tries a second apart.
answers() {
  _tries=0
  while [ "$_tries" -lt "${PRONIS_ANSWER_TRIES:-10}" ]; do
    "$@" >/dev/null 2>&1 && return 0
    _tries=$((_tries + 1))
    [ "$_tries" -lt "${PRONIS_ANSWER_TRIES:-10}" ] && sleep 1
  done
  return 1
}
# swap_container OLD NEW LABEL WANT DATA ANSWER RUN: make NEW run from the settings WANT (stored under
# LABEL), replacing OLD when it exists. DATA is the host folder the container keeps its data in
# ("" for none): it must hold something, or OLD would hand NEW an empty one. ANSWER is the shell
# command that succeeds once NEW serves; RUN starts NEW. Returns 1 when OLD was kept.
swap_container() {
  _old=$1 _new=$2 _label=$3 _want=$4 _data=$5 _answer=$6 _start=$7
  _had="$(docker inspect -f "{{index .Config.Labels \"$_label\"}}" "$_new" 2>/dev/null || true)"
  if [ "$_had" = "$_want" ]; then
    note "$_new already runs from these settings — unchanged"
    # Left behind by a run that stopped between the new container's start and the old one's removal.
    if have_container "$_old" && { [ "$DRY" = 1 ] || answers sh -c "$_answer"; }; then run "docker rm -f $_old"; fi
    return 0
  fi
  _kept=""
  if have_container "$_old"; then
    _kept=1
    note "$_old becomes $_new, on the same mounts and port"
    run "docker stop $_old"
    if [ "$DRY" != 1 ] && [ -n "$_data" ] && [ -z "$(ls -A "$_data" 2>/dev/null)" ]; then
      note "WARNING: $_data is empty or missing, so $_new would start without the data $_old keeps; $_old is running again and keeps its name"
      docker start "$_old" >/dev/null 2>&1
      INCOMPLETE="$INCOMPLETE
   $_old was not renamed to $_new: $_data is empty or missing (re-run when it holds the data)"
      return 1
    fi
  fi
  have_container "$_new" && run "docker rm -f $_new"
  if [ -n "$_kept" ]; then run "$_start || echo 'WARNING: docker run $_new failed'"; else run "$_start"; fi
  [ -n "$_kept" ] || return 0
  if [ "$DRY" = 1 ] || answers sh -c "$_answer"; then
    run "docker rm $_old"
  else
    note "WARNING: $_new did not answer, so it is removed and $_old is running again; the next run tries again"
    docker rm -f "$_new" >/dev/null 2>&1
    docker start "$_old" >/dev/null 2>&1
    INCOMPLETE="$INCOMPLETE
   $_old was not renamed to $_new: $_new did not answer (the next run tries again)"
    return 1
  fi
}
. "$HERE/push.sh"
push_resolve
. "$HERE/web.sh"
web_resolve

[ "$DRY" = 1 ] && echo "install: DRY RUN — nothing below is executed"
echo "install: checkouts in $REPOS, python $PYTHON_PIN, config in $CFG, trust dial: $TRUST, messages: $MESSAGES"

# --------------------------------------------------------------------------
step "1/6  tools"
command -v git >/dev/null || fail "git is not installed (apt install git — needs an admin)"
command -v python3 >/dev/null || fail "python3 is not installed"
note "git      $(git --version)"
note "python3  $(python3 --version 2>&1)"
# surface's window checks open the avatar window on a virtual X display
# under a window manager; without these they print SKIP and the gate passes
# the window ungraded. The box runs without them, so this warns, never fails.
MISSING=""
for t in xvfb-run xauth xprop xdotool; do
  command -v "$t" >/dev/null 2>&1 || MISSING="$MISSING $t"
done
# openbox is the window manager the checks start; kwin_x11 is accepted too.
command -v openbox >/dev/null 2>&1 || command -v kwin_x11 >/dev/null 2>&1 \
  || MISSING="$MISSING openbox"
if [ -n "$MISSING" ]; then
  note "WARNING: the window checks cannot run, missing:$MISSING"
  note "  sudo pacman -S xorg-server-xvfb xorg-xauth xorg-xprop xdotool openbox"
  note "  sudo apt install xvfb xauth x11-utils xdotool openbox"
else
  note "window   xvfb-run, xdotool, a window manager — the window checks can run"
fi
# The cockpit's "Turn on at" writes the RTC alarm just before powering off; the kernel makes
# the file root-only, and there is no sudo here, so this only warns. Setting the time is the owner's.
if [ ! -w /sys/class/rtc/rtc0/wakealarm ]; then
  note "WARNING: the scheduled turn-on cannot be set; once, as root:"
  note "  sudo install -m644 $ROOT/machine/install/90-pronis-wakealarm.rules /etc/udev/rules.d/ && sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=rtc"
fi
# The rule's old file name: once the pronis-named copy is installed too, the old one is the same rule twice, so it goes
# when this user may remove it (a file under /etc usually needs root, and then it is left and still works).
UDEV_DIR="${PRONIS_UDEV_RULES_DIR:-/etc/udev/rules.d}"
OLD_RULE="$UDEV_DIR/90-hai-wakealarm.rules"
if [ "$DRY" != 1 ] && [ -f "$OLD_RULE" ] && [ -f "$UDEV_DIR/90-pronis-wakealarm.rules" ] && [ -w "$UDEV_DIR" ] \
   && [ "$(grep -v '^#' "$OLD_RULE")" = "$(grep -v '^#' "$HERE/90-pronis-wakealarm.rules")" ]; then
  rm -f "$OLD_RULE" && note "removed $OLD_RULE, the same rule under its old name"
fi
# A sandbox with internet (the scout's install step, the bench candidates) runs
# in pasta's network namespace so the host's loopback services are out of its
# reach; without pasta machine/bench/sandbox.py refuses to start one.
if ! command -v ip >/dev/null 2>&1; then
  # The sandbox cuts the private networks off with routes set by `ip` (machine/bench/sandbox.py).
  note "WARNING: ip is missing; the scout, the bench candidates, guest assistants and omp-door tabs with internet will refuse to run"
  note "  sudo pacman -S iproute2"
  note "  sudo apt install iproute2"
fi
if command -v pasta >/dev/null 2>&1 && pasta --help 2>&1 | grep -q -- --map-host-loopback; then
  note "pasta    present — sandboxes with internet cannot reach this box's loopback"
elif command -v pasta >/dev/null 2>&1; then
  # Ubuntu 24.04's passt (2024-02) lacks the option, so a sandbox with internet refuses.
  note "WARNING: pasta is too old for --map-host-loopback; the scout and the bench candidates will refuse to run, and omp-door tabs have no internet"
  note "  install a newer passt (https://passt.top), one whose 'pasta --help' lists that option"
else
  note "WARNING: pasta is missing; the scout and the bench candidates will refuse to run, and omp-door tabs have no internet"
  note "  sudo pacman -S passt"
  note "  sudo apt install passt"
fi
# context turns a recording (a browser's webm, an mp3, a phone's m4a) into wav for
# the box's speech to text, which hears only wav; without ffmpeg such a clip is refused.
if command -v ffmpeg >/dev/null 2>&1; then
  note "ffmpeg   present — the box can transcribe any recording, and a made video says its length"
else
  note "WARNING: ffmpeg is missing; the box transcribes only wav clips (the app's mic is webm), and a saved video shows a wrong length"
  note "  sudo pacman -S ffmpeg"
  note "  sudo apt install ffmpeg"
fi
# Every repo's gate runs prettier through npx to keep Markdown prose unwrapped;
# without Node each gate stops at that line.
if command -v npx >/dev/null 2>&1; then
  note "node     present — the gates can check Markdown with prettier"
  if ! "$ROOT/machine/boot/modern-node.sh" >/dev/null; then
    note "WARNING: node $(node -v) is older than the OpenJarvis web UI's engines.node; the cockpit's openjarvis entry cannot build it"
    note "  nvm install --lts   (https://github.com/nvm-sh/nvm; the build finds nvm, mise and fnm nodes)"
  fi
else
  note "WARNING: node is missing; every repo's ./.conductor-check fails at its prettier line"
  note "  sudo pacman -S nodejs npm"
  note "  sudo apt install nodejs npm"
fi
# The sync timer merges a checkout that diverged from the server, and git refuses
# a merge commit with no author.
if [ -n "$(git config user.email 2>/dev/null)" ]; then
  note "git      has an author — the sync can merge a diverged checkout"
else
  note "WARNING: git has no author; the sync cannot merge a checkout that diverged from the server"
  note "  git config --global user.name 'Your Name' && git config --global user.email you@example.org"
fi
# Without linger the user's units stop at logout and wait for the next login after
# a reboot: a headless VM reached over SSH would serve nothing between sessions.
if [ "$(loginctl show-user "$USER" -p Linger --value 2>/dev/null)" = yes ]; then
  note "linger   on — the services run with nobody logged in"
else
  note "WARNING: linger is off; the services stop when you log out and do not start at boot"
  note "  sudo loginctl enable-linger $USER"
fi

# EvolveJarvis's memory store is a Rust extension (openjarvis_rust) that step 3
# builds after the sync; without it the engine's document tier never opens.
CARGO_BIN="$(dirname "$(command -v cargo || echo "$HOME/.cargo/bin/cargo")")"
[ -x "$CARGO_BIN/cargo" ] || fail "cargo is not installed — step 3 builds EvolveJarvis's Rust memory extension.
   rustup installs it without an admin (rustc >= 1.88):
     curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh"
# Not `cargo --version`: rustup's shim writes ~/.rustup, and a dry run writes nothing.
note "cargo    $CARGO_BIN/cargo"

UV="$(command -v uv || true)"
if [ -z "$UV" ] && [ -x "$HOME/.local/bin/uv" ]; then UV="$HOME/.local/bin/uv"; fi
if [ -n "$UV" ]; then
  note "uv       $("$UV" --version 2>&1) at $UV"
else
  note "uv is missing — installing it user-locally (no sudo, lands in ~/.local/bin)"
  run "curl -LsSf https://astral.sh/uv/install.sh | sh"
  UV="$HOME/.local/bin/uv"
fi
# maturin (step 3) and companions.sh call `uv` by name; a fresh account gets
# ~/.local/bin on its PATH only at the next login ("Failed to find pip", VM run 2026-11-19).
LOGIN_PATH="$PATH"  # what the person's own shell has, for the closing hints
PATH="$(dirname "$UV"):$PATH"
export PATH

# --------------------------------------------------------------------------
step "2/6  repositories"
# git_sync's timer fetches these same checkouts, and two fetches into one repo at
# once fail with `cannot lock ref`; wait out a running pass under its own lock
# (machine/sync/git_sync.py LOCK). Only a composition root has a timer pass to wait on.
if [ "$DRY" != 1 ] && [ -d "$REPOS/.git" ]; then
  # Both names: a pass started before the rename holds the old one.
  exec 9>"$REPOS/.git/git-sync.lock" 7>"$REPOS/.git/hai-git-sync.lock"
  flock -n 9 && flock -n 7 || { note "git sync is mid-pass — waiting for it (up to 5 minutes)"; flock -w 300 9 && flock -w 300 7; } \
    || fail "git sync still holds $REPOS/.git/git-sync.lock after 5 minutes"
fi
# Each checkout takes its GitHub name, a link left at the old one (D.180), in the run the setup card starts after
# naming the folders; the daily sync never renames anything. Before the loop below, which asks for the plain names.
run "python3 $ROOT/machine/install/rename_folders.py $REPOS"
# "<directory> <public name> <repository on $GIT_BASE> <its branch there>" a line, asked once: a python a lookup was a third of a run.
# shellcheck disable=SC2086
NAMES="$(python3 "$ROOT/machine/install/companions.py" names "$GIT_BASE" $REPO_LIST memoryfield:main)"
for entry in $REPO_LIST; do
  name="${entry%%:*}"; branch="$(named "$name" 4)"; dir="$REPOS/$name"; remote_name="$(named "$name" 3)"
  if [ ! -d "$dir/.git" ]; then
    if [ "$(python3 "$ROOT/machine/install/companions.py" is-private "$name")" = 1 ]; then
      # A private repository needs a GitHub login: refused, the box goes on without it.
      run "GIT_TERMINAL_PROMPT=0 GIT_ASKPASS=true SSH_ASKPASS=true git clone --quiet --origin $SYNC_REMOTE --branch $branch $GIT_BASE/$remote_name.git $dir || { echo '   $name is private and git has no GitHub login:'; python3 $ROOT/machine/install/companions.py login-help | sed 's/^/     /'; }"
      if [ "$DRY" != 1 ] && [ ! -d "$dir/.git" ]; then ABSENT="$ABSENT $name"; fi
    else
      run "git clone --origin $SYNC_REMOTE --branch $branch $GIT_BASE/$remote_name.git $dir"
      # The first rename pass had no engine to move on a fresh box. Give the gateway its
      # root/engine path and keep EvolveJarvis as a link before building the venv (D.180).
      if [ "$name" = EvolveJarvis ] && [ ! -e "$REPOS/engine" ] && [ ! -L "$REPOS/engine" ]; then
        run "python3 $ROOT/machine/install/rename_folders.py $REPOS"
      fi
    fi
    continue
  fi
  remote=origin
  if ! git -C "$dir" remote get-url "$remote" >/dev/null 2>&1; then
    # The checkouts on the owner's boxes are carried by Syncthing and have no
    # remote to fetch from — their content is already whatever the other box has.
    note "$name has no remote (Syncthing checkout) — left as is"
  else
    run "git -C $dir fetch --quiet $remote $branch"
    # Setup never pulls a checkout it already has: the setup card's Update (`pronis update`,
    # git_sync.py --update) takes code updates, and a pull that changed setup asks for this run (D.192).
    ahead="$(git -C "$dir" rev-list --count "$remote/$branch..$branch" 2>/dev/null || echo 0)"
    behind="$(git -C "$dir" rev-list --count "$branch..$remote/$branch" 2>/dev/null || echo 0)"
    if [ "$ahead" != 0 ] && [ "$behind" != 0 ]; then
      note "$name has $ahead commit(s) that are not on $remote/$branch, and $remote/$branch has $behind new one(s): left as it is until they are pushed or merged through a pull request"
    elif [ "$behind" != 0 ] && [ -n "${PRONIS_INSTALL_UPDATED:-}" ]; then
      # A pre-D.192 install.sh pulled the root, set this and started us, promising step 2 pulls the rest:
      # left behind, the new root's units start files the old addons lack (window.py, 2026-12-08).
      run "git -C $dir merge --ff-only --quiet $remote/$branch"
    elif [ "$behind" != 0 ]; then
      note "$name has $behind update(s) waiting: the setup card's Update (or pronis update) takes them"
    elif [ "$ahead" = 0 ]; then
      # The push probe below needs a checkout level with its server: any other is refused as a non-fast-forward.
      PUSH_PROBE="${PUSH_PROBE:-$dir}"; PROBE_REMOTE="${PROBE_REMOTE:-$remote}"
    fi
  fi
done

# The owner's settings and keys live under ~/.config/pronis: theirs alone, whatever the umask.
# git_sync.config_private does the same for a box installed before.
run "mkdir -p $CFG && chmod 700 $CFG"

# Chat is the `messages` addon. The answer is recorded here; own or friend given now also switches the addon on
# (cloned and linked just below), off leaves the addon as it is.
if [ "$(cat "$MESSAGES_FILE" 2>/dev/null || true)" != "$MESSAGES" ]; then
  run "mkdir -p $CFG && printf '%s\\n' $MESSAGES > $MESSAGES_FILE"
fi
if [ "$BRIDGES_SET" = 1 ] && [ "$(cat "$BRIDGES_FILE" 2>/dev/null || true)" != "$BRIDGES" ]; then
  run "mkdir -p $CFG && printf '%s\\n' '$BRIDGES' > $BRIDGES_FILE"
fi
# Only an answer given now (--messages): the stored one is no consent to undo the Marketplace switch, which
# every re-run turned back on (2026-12-08). The card's own answer belongs to the addon, so it is on already.
if [ -n "$MESSAGES_FLAG" ] && [ "$MESSAGES" != off ] && [ "$DRY" != 1 ]; then
  python3 "$ROOT/machine/addons/addons.py" enable messages >/dev/null || note "messages addon not enabled (see above); enable it in the Marketplace"
fi

# The enabled addons (machine/addons/addons.py): cloned beside the core, once, by the same
# function the marketplace's enable runs. An existing checkout is left as is, since each box
# keeps its own pin; the catalogue's commit is what a fresh box takes.
run "python3 $ROOT/machine/addons/addons.py clone"
# The box's own folders (config, state, share and cache) take the pronis name, a link left at the old one;
# the units that hold state stop for the move and start again. After the checkouts took their names (the moved
# units name `%h/.local/share/pronis/root/engine` and the like). The daily sync never runs it, so nothing on a box
# changes name unless the person started this run (the setup card names it first).
run "python3 $ROOT/machine/install/migrate_pronis.py"
box_folders; push_resolve; web_resolve

exec 9>&- 7>&-  # the lock goes with the descriptor; the timer may sync again

# The shared memoryfield (D.52): learned pages every instance on this git server
# reads and writes. Not in REPO_LIST — it has no code to `uv sync`, and it is private,
# so a clone refused for want of a login is a note, not a failure;
# pages stay local until it is cloned.
if [ ! -d "$(checkout memoryfield)/.git" ]; then
  run "GIT_TERMINAL_PROMPT=0 GIT_ASKPASS=true git clone --quiet --origin $SYNC_REMOTE $GIT_BASE/$(named memoryfield 3).git $(checkout memoryfield) 2>/dev/null || { echo '   no memoryfield at $GIT_BASE (or no GitHub login) — learned pages stay on this box'; python3 $ROOT/machine/install/companions.py login-help | sed 's/^/     /'; true; }"
fi
# The owner reads the memoryfield in Obsidian: a vault of symlinks in
# ~/Documents/memoryfield and a "Memoryfield" app-menu entry (D.58).
if [ -f "$(checkout memoryfield)/vault.py" ] || [ "$DRY" = 1 ]; then
  run "python3 $(checkout memoryfield)/vault.py --local-pages ${PRONIS_MEMORYFIELD_ROOT:-$ROOT/$SHARED/memoryfield}/pages"
fi
# The person's own vault, named once in ~/.config/pronis/vaults.toml when Obsidian knows exactly one
# vault holding an AGENTS.md; unnamed, briefings and prospects land in ~/Documents/vault and the
# doctor reads the vault as impaired. A vault already named is never changed.
run "python3 $ROOT/background/vault_paths.py detect"

# Whether the server accepts a push from this box is invisible until something
# pushes, and the first push is the sync timer's, a day after everyone
# has stopped watching — so ask now. `push --dry-run` sends no objects and still
# runs the server's receive-pack authorization, which is the part a read-only
# access token fails. A server that does not answer is the ordinary case (it is
# a laptop) and never fails the install.
# The pre-push hook: on every box, the composition's main takes only bug fixes (CONTRIBUTING.md, D.183);
# on a box holding the publish rules (the owner's), every checkout's push to GitHub is also
# checked for their values (D.179). A pre-push hook of the person's own is left in place and named.
check="$ROOT/machine/scripts/pre-push-check.sh"
for d in "$REPOS" "$REPOS"/*; do
  [ -e "$d/.git" ] || continue
  [ "$d" = "$REPOS" ] || [ -d "$CFG/publish" ] || continue
  hooks="$(git -C "$d" rev-parse --path-format=absolute --git-path hooks)" || continue
  if [ -e "$hooks/pre-push" ] && [ "$(readlink -f "$hooks/pre-push")" != "$(readlink -f "$check")" ]; then
    echo "install: $d has its own pre-push hook; the push checks are not installed there" >&2
    continue
  fi
  [ -L "$hooks/pre-push" ] || run "mkdir -p '$hooks' && ln -sfn '$check' '$hooks/pre-push'"
done

if [ "$DRY" = 0 ] && [ -n "${PUSH_PROBE:-}" ]; then
  probe_out="$(GIT_TERMINAL_PROMPT=0 GIT_ASKPASS=true git -C "$PUSH_PROBE" push --dry-run "$PROBE_REMOTE" HEAD 2>&1)" && probe=0 || probe=$?
  # Only GitHub has a token page to name.
  remote="$(git -C "$PUSH_PROBE" config --get "remote.$PROBE_REMOTE.url" | sed 's|//[^/@]*@|//|')"  # a token stored in the URL is never printed
  case "$remote" in
    https://github.com/*) dashboard="https://github.com/settings/personal-access-tokens" ;;
    *) dashboard="" ;;
  esac
  if [ "$probe" = 0 ]; then
    note "$PROBE_REMOTE accepts a push from this box — the sync can move commits both ways"
  elif echo "$probe_out" | grep -qiE "could not resolve|couldn't connect|failed to connect|timed out|no route to host"; then
    note "$PROBE_REMOTE did not answer — asleep or off the tailnet; the sync will catch up later"
  else
    note "$PROBE_REMOTE refuses a push from this box:"
    echo "$probe_out" | sed 's/^/     /'
    if [ -n "$dashboard" ]; then
      note "that is usually a read-only or missing access token. Mint one with write"
      note "scope at $dashboard, then store it and re-run this script:"
      note "  git config --global credential.helper store && git -C $PUSH_PROBE fetch $PROBE_REMOTE"
    else
      note "the remote is not an http(s) address, so this box only pulls; turn its pushes off per checkout:"
      note "  git -C $PUSH_PROBE config hai.push false"
    fi
  fi
fi

# --------------------------------------------------------------------------
step "3/6  dependencies (uv sync --locked, python $PYTHON_PIN)"
note "--locked: the committed uv.lock decides every version, never the resolver"
for entry in $REPO_LIST; do
  name="${entry%%:*}"; dir="$(checkout "$name")"
  case " $ABSENT " in *" $name "*) note "$name not installed — skipped"; continue ;; esac
  if [ "$DRY" = 0 ] && [ ! -f "$dir/pyproject.toml" ]; then
    fail "$dir has no pyproject.toml — step 2 did not produce a checkout"
  fi
  # An exact sync removes everything uv.lock does not name, the engine's Rust
  # extension included (it vanished that way on 2026-09-27), and forced a
  # release rebuild on every run; --inexact keeps it, as git_sync's sync does.
  inexact=""; [ "$name" = EvolveJarvis ] && inexact="--inexact"
  # An exact sync uninstalls a renamed package's old dist (git_sync's inexact syncs leave it beside the new
  # one), and the old dist's RECORD takes the old-name script the new dist still declares; the unit that
  # execs it then crash-loops (surface, 2026-12-07). Reinstalling the project here writes it back.
  reinstall=""
  if [ -z "$inexact" ] && [ -f "$dir/pyproject.toml" ]; then
    pkg="$(sed -n 's/^name *= *"\(.*\)"/\1/p' "$dir/pyproject.toml" | head -1)"
    [ -n "$pkg" ] && reinstall="--reinstall-package $pkg"
  fi
  run "cd $dir && $UV sync --locked${inexact:+ $inexact} --python $PYTHON_PIN $(extras_for "$name")${reinstall:+ $reinstall}"
  # Built only when missing or older than the checked-out rust/ (the stamp git_sync
  # reads too). --no-sync: a plain `uv run` would re-sync without the extras above
  # and drop pytest.
  if [ "$name" = EvolveJarvis ]; then
    tree="$(git -C "$dir" rev-parse HEAD:rust 2>/dev/null || true)"
    if [ -n "$tree" ] && [ "$tree" = "$(cat "$dir/.venv/.rust-build" "$dir/.venv/.hai-rust-build" 2>/dev/null | head -n 1)" ] \
       && ls -d "$dir"/.venv/lib/python*/site-packages/openjarvis_rust >/dev/null 2>&1; then
      note "openjarvis_rust is current with rust/ — not rebuilt"
    else
      run "cd $dir && PATH=$CARGO_BIN:\$PATH $UV run --no-sync maturin develop --release -m rust/crates/openjarvis-python/Cargo.toml"
      # Without a stamp the next run rebuilds once more, so failing to write it is harmless.
      run "git -C $dir rev-parse HEAD:rust > $dir/.venv/.rust-build 2>/dev/null || true"
    fi
    # The browser_* tools' headless Chromium (no-op once there). The stamp is what
    # git_sync's BROWSER_STAMP reads; a failed download only leaves those tools erroring.
    run "$dir/.venv/bin/python -m playwright install --only-shell chromium && ls -d $dir/.venv/lib/python*/site-packages/playwright-*.dist-info | sed 's/.*playwright-//; s/.dist-info//' > $dir/.venv/.browser || echo '   WARNING: the browser tools Chromium did not download; git_sync retries it'"
    if [ "$DRY" = 0 ] && ! "$dir/.venv/bin/python" -c "from playwright.sync_api import sync_playwright as p; b = p().start(); b.chromium.launch(headless=True).close(); b.stop()" >/dev/null 2>&1; then
      note "WARNING: the browser tools' Chromium does not start, most likely a missing system library; once, as root:"
      note "  sudo $dir/.venv/bin/python -m playwright install-deps chromium   (apt boxes)"
      note "  pacman boxes: install the libraries this names: $dir/.venv/bin/python -c 'from playwright.sync_api import sync_playwright as p; p().start().chromium.launch()'"
    fi
  fi
done

# voice's engines (the wake word, speech in and out) in their own environment:
# a plain sync of .venv would prune them (voice README). git_sync's ENVIRONMENTS.
# Optional (1.7 GB): kept current where it exists or Voice is ticked, never downloaded unasked.
if [ -d "$(checkout voice)/.venv-live" ] || grep -qw voice "$CFG/companions" 2>/dev/null; then
  run "cd $(checkout voice) && UV_PROJECT_ENVIRONMENT=.venv-live $UV sync --locked --inexact --python $PYTHON_PIN --group live --group stt"
  # Talk runs these engines with HF_HUB_OFFLINE=1 (surface's voice.py), so their
  # weights are fetched here or never; already cached, this is a load and nothing more.
  run "cd $(checkout voice) && .venv-live/bin/python -c 'from voice.engines import whisper, sherpa_onnx, kokoro; whisper.load(); sherpa_onnx.load(); kokoro.load()' >/dev/null 2>.venv-live/load-error.log || echo '   WARNING: the voice models did not load (a first load downloads them); Talk cannot hear or speak until a later install run loads them. The error: $(checkout voice)/.venv-live/load-error.log'"
else
  note "voice not installed (optional, 1.7 GB): tick Voice on the cockpit's setup card, or: machine/install/companions.py add voice && machine/install/companions.sh"
fi

# --------------------------------------------------------------------------
step "4/6  local tokens (one per principal)"
# A box with no token yet is a first install: the only kind privacy mode is switched on for.
FRESH_BOX=0
[ -s "$TOKEN_DIR/gateway" ] || [ -s "$TOKEN" ] || FRESH_BOX=1
# Privacy mode (D.199): on for the cloud only on a first install, so nothing leaves for a
# cloud model until the person says so; friends' boxes still answer. pronis-context.service
# reads this file (EnvironmentFile=-). An installed box keeps what it has: never switched here.
# Written before any token is minted: a first run dying between the two would leave the
# rerun reading the box as installed, and privacy mode off for good.
PRIVACY_ENV="$HOME/.config/pronis/privacy.env"
echo
if [ -e "$PRIVACY_ENV" ]; then
  note "privacy mode: $PRIVACY_ENV exists — unchanged"
elif [ "$FRESH_BOX" = 1 ]; then
  run "mkdir -p $(dirname $PRIVACY_ENV) && umask 077 && printf 'PRONIS_CONTEXT_LOCAL_ONLY=cloud\\n' > $PRIVACY_ENV"
  note "privacy mode is on for the cloud only: no cloud model is called, friends' boxes still"
  note "answer. Switch it on the cockpit's Trust panel (off, cloud only, strict)."
else
  note "privacy mode is off on this box, as before: the cockpit's Trust panel switches it on"
fi
note "one file per caller under $TOKEN_DIR, mode 0600, minted once and never rotated"
run "mkdir -p $TOKEN_DIR && chmod 700 $TOKEN_DIR"
for principal in $PRINCIPALS; do
  file="$TOKEN_DIR/$principal"
  if [ -s "$file" ]; then
    note "$file exists and is non-empty — unchanged"
  elif [ "$principal" = gateway ] && [ -s "$TOKEN" ]; then
    # An already-installed box: the one shared secret becomes the gateway's, so
    # everything still reading $TOKEN — the engine's LLAMACPP_API_KEY, research,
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
note "every sidecar reads $TOKEN_DIR by default (PRONIS_TOKEN_DIR overrides it);"
note "the gateway unit exports its own token as LLAMACPP_API_KEY for the engine"

# The cloud escalation key. pronis-context.service loads it as a systemd credential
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
# Every run, not only when the key is missing: the folder also holds the llama
# key and the Matrix owner secrets, and a box had it at 0775.
[ -d "$CLOUD_CRED_DIR" ] && run "chmod 700 $CLOUD_CRED_DIR"
if [ -s "$CLOUD_CRED" ]; then
  note "$CLOUD_CRED exists and is non-empty — unchanged"
elif [ "$DRY" = 1 ]; then
  echo "   would: prompt for the OpenRouter key and write $CLOUD_CRED (mode 0400)"
elif [ -t 0 ]; then
  run "mkdir -p $CLOUD_CRED_DIR && chmod 700 $CLOUD_CRED_DIR"
  # The cockpit's tab shows amber while this waits for an answer, violet again after it.
  sh "$ROOT/machine/policy/pane_state.sh" waiting </dev/null
  # The only write in this script that does not go through run(): run() prints
  # the command it executes, and this one carries the key.
  printf '   OpenRouter API key (paste, or press enter to skip — input is hidden): '
  trap 'stty echo 2>/dev/null; exit 130' INT
  stty -echo 2>/dev/null || true
  IFS= read -r CLOUD_KEY || CLOUD_KEY=""
  stty echo 2>/dev/null || true
  trap - INT
  sh "$ROOT/machine/policy/pane_state.sh" working </dev/null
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
[ "$FRESH_BOX" = 1 ] || OBSERVER_SETUP=""
run "sh $ROOT/machine/boot/install.sh$OBSERVER_SETUP"
# The addons' generated files (gateway PYTHONPATH, pronis.target drop-in) and their unit links.
# It exits 1 when a unit could not be stopped or started: the rest of the box (the box step, doctor, the summary)
# still runs, and the next run applies again.
if [ "$DRY" = 1 ]; then
  run "python3 $ROOT/machine/addons/addons.py apply"
else
  echo "   + python3 $ROOT/machine/addons/addons.py apply"
  python3 "$ROOT/machine/addons/addons.py" apply || INCOMPLETE="$INCOMPLETE
   an addon's units were not all stopped or started (see above); the next install run applies them again"
fi
# The box's own files take their pronis names: the old-named keys in the env files and drop-ins, drop-in folders (only now,
# with the new unit links in place), sharing.json's page names. The setup card named it (rename_box.pending).
run "python3 $ROOT/machine/install/rename_runtime.py --box"
# Services the folder move stopped whose old unit file was already gone: their new names are linked now.
run "python3 $ROOT/machine/install/migrate_pronis.py"
# With no desktop session to log in to (a server VM, WSL), the avatar window never
# gets a display and restarts every two seconds forever. --force: the line above
# just linked the unit, and a plain mask refuses to replace that link.
if ! ls ${PRONIS_DESKTOP_SESSIONS:-/usr/share/xsessions /usr/share/wayland-sessions} 2>/dev/null | grep -q '\.desktop$'; then
  note "no desktop session on this box — the avatar window (pronis-window.service) is masked"
  run "systemctl --user mask --force pronis-window.service"
fi

# The units are linked on every box and inert until enabled; the socket is enabled only
# where the worker can run. Not --now: pronis.target starts it, like the llama sockets.
if [ "$HAS_GPU" = 1 ]; then
  run "systemctl --user enable pronis-whisper.socket"
else
  note "no NVIDIA GPU listed by nvidia-smi -L: GPU transcription is skipped"
fi

# One command on PATH, matching the header's "one command" promise — a
# two-line wrapper rather than a symlink because pronis_cli.py's own shebang is
# plain `env python3` and RULES.md's composition python runs under EvolveJarvis's
# venv. Bypasses run() the same way the cloud key below does: it writes
# content, not a single command line. `pronis` is the name; `haictl`, the old
# one, stays as the same wrapper so scripts and fingers that know it still work.
case ":$PATH:" in
  *":$HOME/.local/bin:"*) ;;
  *) note "$HOME/.local/bin is not on PATH — pronis will still be written there; add it to your shell rc yourself, this script never edits one" ;;
esac
for CMD_BIN in "$HOME/.local/bin/pronis" "$HOME/.local/bin/haictl"; do
  if [ -f "$CMD_BIN" ] && grep -qF "$ROOT/machine/boot/pronis_cli.py" "$CMD_BIN" 2>/dev/null; then
    note "$CMD_BIN exists and already points at this checkout — unchanged"
  elif [ "$DRY" = 1 ]; then
    echo "   would: write $CMD_BIN (wrapper to $ROOT/machine/boot/pronis_cli.py under EvolveJarvis's venv)"
  else
    mkdir -p "$HOME/.local/bin"
    printf '#!/bin/sh\nexec "%s/.venv/bin/python" "%s/machine/boot/pronis_cli.py" "$@"\n' "$(checkout EvolveJarvis)" "$ROOT" > "$CMD_BIN"
    chmod +x "$CMD_BIN"
    echo "   + wrote $CMD_BIN"
  fi
done

# The one unit this script does enable. Everything else waits for the owner,
# because starting the composition is their call — but a box whose repositories
# live on someone else's server is behind from the moment it is built, and a
# sync that only fetches and pushes commits decides nothing. It is also the unit
# nothing else pulls up: pronis-git-sync.service is deliberately not PartOf=
# pronis.target, so without this line it would sit installed and idle.
if [ -n "${PUSH_PROBE:-}" ]; then
  run "systemctl --user enable --now pronis-git-sync.timer"
fi

# --------------------------------------------------------------------------
step "5b/6  addon hooks (messages: $MESSAGES)"
# What an enabled addon can do that its owner should know about (the catalogue's `warning`).
if [ "$DRY" != 1 ]; then
  python3 "$ROOT/machine/addons/addons.py" warnings 2>/dev/null | while IFS= read -r line; do echo "WARNING: $line"; done
fi

# The enabled addons' install hooks (their manifests' [install] script), after the units are linked (step 5), since an addon may start one:
# an addon's own dependency step, such as research's uv sync or money's npm ci. UV and
# PYTHON_PIN are the core's, so an addon syncs with the same uv and Python as the repos above.
# A dry run on a fresh box has no manifest to read yet, so it lists none.
if [ "$DRY" = 1 ]; then
  ADDON_HOOKS="$(python3 "$ROOT/machine/addons/addons.py" install-scripts 2>/dev/null || true)"
else
  ADDON_HOOKS="$(python3 "$ROOT/machine/addons/addons.py" install-scripts)"
fi
# A hook that fails does not stop the install: it is named in the closing summary and runs again on the next run.
for hook in $ADDON_HOOKS; do
  if [ "$DRY" = 1 ]; then
    run "UV=$UV PYTHON_PIN=$PYTHON_PIN sh $hook"
  else
    echo "   + UV=$UV PYTHON_PIN=$PYTHON_PIN sh $hook"
    UV="$UV" PYTHON_PIN="$PYTHON_PIN" sh "$hook" || INCOMPLETE="$INCOMPLETE
   addon hook $hook failed (it runs again on the next install run)"
  fi
done

# Pin the engine's home to ~/.openjarvis, where every reader on the box looks. Left
# to XDG_DATA_HOME it split by boot order: systemd's user manager learns that
# variable only once the desktop imports it, so a gateway started at boot wrote
# ~/.openjarvis and one restarted later wrote ~/.local/share/openjarvis
# (docs/plans/2026-10-21-engine-home-and-shared-stores.md). environment.d is read
# at the manager's start, before the desktop; set-environment reaches a live one.
# Exported here too, so engine_config below asks the engine the pinned question.
export OPENJARVIS_HOME="${OPENJARVIS_HOME:-$HOME/.openjarvis}"
OJ_ENV="$HOME/.config/environment.d/50-pronis-openjarvis.conf"
# The file an older run wrote under its old name holds the same line: removed once the new one is there, never another.
OJ_ENV_OLD="$HOME/.config/environment.d/50-hai-openjarvis.conf"
if [ "$(cat "$OJ_ENV" 2>/dev/null)" = "OPENJARVIS_HOME=$OPENJARVIS_HOME" ]; then
  note "$OJ_ENV pins OPENJARVIS_HOME — unchanged"
elif [ "$DRY" = 1 ]; then
  echo "   would: write $OJ_ENV (OPENJARVIS_HOME=$OPENJARVIS_HOME)"
else
  mkdir -p "$(dirname "$OJ_ENV")"
  printf 'OPENJARVIS_HOME=%s\n' "$OPENJARVIS_HOME" > "$OJ_ENV"
  echo "   + wrote $OJ_ENV"
fi
if [ "$DRY" != 1 ] && [ -f "$OJ_ENV_OLD" ] && [ "$(cat "$OJ_ENV_OLD")" = "OPENJARVIS_HOME=$OPENJARVIS_HOME" ]; then
  rm -f "$OJ_ENV_OLD" && echo "   + removed $OJ_ENV_OLD (now $OJ_ENV)"
fi
run "systemctl --user set-environment OPENJARVIS_HOME=$OPENJARVIS_HOME"
[ -d "${XDG_DATA_HOME:-$HOME/.local/share}/openjarvis" ] && [ "${XDG_DATA_HOME:-$HOME/.local/share}/openjarvis" != "$OPENJARVIS_HOME" ] \
  && note "a second engine home exists at ${XDG_DATA_HOME:-$HOME/.local/share}/openjarvis — merge it with scripts/merge_engine_home.py while the gateway is stopped"

# tmux puts each cockpit tab in a tmux-spawn-*.scope, and systemd's default
# OOMPolicy=stop ends a whole scope when the kernel OOM-kills one process in it:
# an emulator an agent started took the agent down with it (SIGTERM, 2026-12-09).
OOM_DROPIN="$HOME/.config/systemd/user/tmux-spawn-.scope.d/oom-policy.conf"
if [ "$(cat "$OOM_DROPIN" 2>/dev/null)" = "$(printf '[Scope]\nOOMPolicy=continue')" ]; then
  note "$OOM_DROPIN keeps a tab alive when one of its processes is OOM-killed — unchanged"
elif [ "$DRY" = 1 ]; then
  echo "   would: write $OOM_DROPIN (OOMPolicy=continue)"
else
  mkdir -p "$(dirname "$OOM_DROPIN")"
  printf '[Scope]\nOOMPolicy=continue\n' > "$OOM_DROPIN"
  echo "   + wrote $OOM_DROPIN"
  run "systemctl --user daemon-reload"
fi

# Where OpenJarvis reads its config is NOT a fixed path: get_config_dir()
# takes $OPENJARVIS_HOME, then $XDG_DATA_HOME/openjarvis, then ~/.openjarvis.
# A box that exports XDG_DATA_HOME (Arch/Omarchy does, and so does its systemd
# --user manager) reads ~/.local/share/openjarvis/config.toml, so writing
# ~/.openjarvis/config.toml there leaves the engine on its localhost:8080
# default and pronis-gateway crash-loops with "Requested engine 'llamacpp' is
# unavailable" (seen 2026-09-08). Ask the engine instead of guessing.
engine_config() {
  ENGINE_PY="$(checkout EvolveJarvis)/.venv/bin/python"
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

# matrix.plugin lives at senses/matrix/, outside src/, so the gateway's
# PYTHONPATH can't reach it yet. context.memory.plugin is in: D.9 closed on
# 2026-09-08 with a store of its own under XDG state, which the gateway unit
# creates and points the plugin at — never the owner's, which their editor's
# own anneal server is holding open.
# A dry run on a fresh box has no addon checkout to read yet, so the list stays empty there.
PLUGIN_MODULES="$(python3 "$HERE/engine_config.py" plugins)" || [ "$DRY" = 1 ] || fail "engine_config.py plugins failed"
IDENTITY_PROMPT="$(python3 "$HERE/engine_config.py" identity)" || [ "$DRY" = 1 ] || fail "engine_config.py identity failed"
# Registering a tool is not offering it. `ToolRegistry.register` puts a tool in
# the process; `cli/serve.py::_resolve_allowed_tools` decides what the agent is
# handed, and with no [tools] section it falls back to its own default
# ({think, calculator, web_search}). With all three plugins loaded and all three
# tools registered, the engine still answered "I cannot call the notify tool
# because it is not available in my current toolset" (2026-09-14). This list
# replaces that default rather than extending it, so the defaults are named again.
ENABLED_TOOLS="$(python3 "$HERE/engine_config.py" tools)" || [ "$DRY" = 1 ] || fail "engine_config.py tools failed"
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
  # A box with no engine config has nothing to adopt: mark the catalogue seen so the first sync
  # keeps only the default-on addons (an `adopts_all` row would otherwise switch itself on).
  run "python3 $ROOT/machine/addons/addons.py seen"
  run "mkdir -p $(dirname "$ENGINE_CONFIG")"
  # context/examples/config.toml is where this block comes from; only the
  # hop itself is written here, so the file stays one screen for a cold reader.
  run "cat > $ENGINE_CONFIG <<'TOML'
# OpenJarvis engine config, written by machine/install/install.sh.
# The hop is: OpenJarvis -> context ($PROXY) -> llama-server (:18703).
# Pointing the engine host at the proxy is the whole integration: the proxy
# authenticates the call, records the exchange verbatim and keeps the scroll.
# Everything else it can do (cloud escalation, privacy mode) is documented in
# context/examples/config.toml.

[engine.llamacpp]
host = \"$PROXY\"

# context and senses register through OpenJarvis's plugin loader —
# SYSTEM.md's how-it-enters cells for both name this module list. modules
# alone does nothing for the channel: serve() also needs [channel] below,
# or _resolve_channel returns None and the senses queue never drains.
[tools]
enabled = $ENABLED_TOOLS

[tools.web_search]
engine = \"searxng\"
searxng_url = \"http://127.0.0.1:18711\"

[plugins]
modules = $PLUGIN_MODULES

[channel]
enabled = true
default_channel = \"senses\"

# THREAT_MODEL T19: upstream ships anonymous usage analytics switched on,
# pointed at the OpenJarvis project's own PostHog server (AnalyticsConfig in
# openjarvis/core/config.py). Every install of this system opts out here rather than
# diverging the public fork's default. Delete this section for upstream.
[analytics]
enabled = false

# The chat agent's constitution: the owner persona machine/alignment/compose.py
# writes under personas/owner/ (run below, and on every SOUL save in the
# cockpit). Without it the engine reads a SOUL.md nothing creates, and answers
# as plain OpenJarvis knowing nothing of this machine. Upstream's caps would
# cut the composed files head and tail.
[memory_files]
persona_name = \"owner\"

[system_prompt]
soul_max_chars = 12000
memory_max_chars = 2500
user_max_chars = 3000
truncation_strategy = \"head_tail\"

# Retrieved memory goes in a message before the newest turn, not the system
# prompt, so the local model's prompt cache survives it changing (D.112).
[memory]
context_in_turn = true

# Upstream's 10 tool calls cut an answer off with nothing said; past the cap the
# engine asks the model once more, with no tools, for its answer.
# The model names itself after the system, not the engine (upstream says OpenJarvis).
[agent]
max_turns = 30
default_system_prompt = $IDENTITY_PROMPT

# Connected accounts sync when the engine starts and every 5 minutes after,
# not only when Sync is pressed on Data Sources.
[server]
connector_sync_minutes = 5
TOML"
  # The file is ours, just created — append is completing it, not editing a
  # hand-maintained one, so this is the one case that writes unconditionally.
  run "cat >> $ENGINE_CONFIG <<'TOML'

$SECURITY_TOML
TOML"
  # engine_config.py's `speech` key: with the GPU worker enabled above, the engine's speech
  # goes through the door to it (the proxy's bearer it already holds) instead of its own Whisper.
  if [ "$HAS_GPU" = 1 ]; then
    run "cat >> $ENGINE_CONFIG <<'TOML'

[speech]
backend = \"openai\"
TOML"
  fi
else
  # An existing config is never edited here: it may carry the owner's own
  # edits. engine_config.py holds the one table of keys a config can lack and
  # prints a block for each; the cockpit's setup card adds the ones he ticks.
  PRONIS_DREAM_TOML="$DREAM_TOML" python3 "$ROOT/machine/install/engine_config.py" \
      notes --config "$ENGINE_CONFIG" 2>&1 | while IFS= read -r line; do note "$line"; done
  # The one edit made to an existing config: an old runtime name (the plugin modules, today) takes its plain
  # spelling in place, every other line and comment kept. The setup card named it before this run (rename_runtime.py).
  run "python3 $ROOT/machine/install/rename_runtime.py --config $ENGINE_CONFIG"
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
  #
  # A dial already in the overlay is the owner's, arrived from his other box:
  # a fresh install on a second box must not turn it back to --trust's default.
  if grep -q '^dial = ' "$DREAM_LOCAL" 2>/dev/null; then
    note "dial: $DREAM_LOCAL already names one, --trust left it alone"
  elif grep -q '^\[operator\.gates\]' "$DREAM_LOCAL" 2>/dev/null; then
    run "sed -i '/^\[operator\.gates\]/a dial = \"$TRUST\"' $DREAM_LOCAL"
  else
    run "printf '[operator.gates]\\ndial = \"$TRUST\"\\n' >> $DREAM_LOCAL"
  fi
fi
if [ "$TRUST" = experimental ] && [ ! -e "${PRONIS_UNSAFE_UNLOCK_FILE:-$CFG/unsafe-unlocked}" ]; then
  note "dial: unsafe stays locked and runs as partner until you run: pronis trust unlock-unsafe"
fi

# The coding lane's omp profile. `background/coder.py` and the cockpit's
# "omp — through context" terminal both spawn omp with `--profile door
# --model hai/own-local`, and omp routes a turn by the model name its profile
# carries: with no such profile on disk both fail inside omp on a fresh box.
# `own-local` is a name context answers for the card (`hai-local`, the alias
# pronis-llama-server.service serves under, until R7), so nothing in
# the template is box-specific. Each composition-owned profile file is a link to
# its template, so a fix there reaches every box on its next pull (D.109); a copy
# found in its place is kept as `.bak`, as it may carry a provider the owner added.
link_profile_file() {  # <template> <profile file>
  if [ -L "$2" ] && [ "$(readlink "$2")" = "$1" ]; then
    note "$2 links to the template — unchanged"
  elif [ -L "$2" ] && [ -e "$1" ] && [ "$(readlink -f "$2")" = "$(readlink -f "$1")" ]; then
    # the same file under the checkout's older name: only the link's text changes (no .bak)
    run "ln -sfn $1 $2"
  elif [ "$DRY" = 0 ] && [ ! -f "$1" ]; then
    note "no template at $1 — the profile is not set up"
  else
    if [ -e "$2" ] || [ -L "$2" ]; then
      note "$2 is not a link to $1 — kept as $2.bak"
      run "mv --backup=numbered $2 $2.bak"
    fi
    run "mkdir -p $(dirname "$2") && ln -s $1 $2"
  fi
}
echo
# The profile folder an older run made under its old name moves to `door` first (it keeps a link at the old name), or the links
# below would create `door` beside it. The setup card named it before this run (rename_runtime.py).
run "python3 $ROOT/machine/install/rename_runtime.py --profiles"
note "omp coding profile — $HOME/.omp/profiles/door/agent"
link_profile_file "$(checkout surface)/omp-door-models.yml" "$HOME/.omp/profiles/door/agent/models.yml"
# Appended to omp's system prompt: what a local model measured it cannot do (the lane writes the same file).
link_profile_file "$(checkout surface)/omp-door-APPEND_SYSTEM.md" "$HOME/.omp/profiles/door/agent/APPEND_SYSTEM.md"
# context7 in every omp tab with nothing to set up: Claude Code's plugin URL carries
# `?client=claude-code-plugin`, which makes context7 demand an OAuth login omp would need
# once per profile; the plain URL answers without a key (2026-11-22). The template also
# turns the plugin's copy off. omp's own default profile gets it only where it has no
# mcp.json of the owner's yet.
link_profile_file "$(checkout surface)/omp-mcp.json" "$HOME/.omp/profiles/door/agent/mcp.json"
link_profile_file "$(checkout surface)/omp-mcp.json" "$HOME/.omp/profiles/cloud/agent/mcp.json"
# The theme omp-door-config.yml and omp-cloud-config.yml name: the owner's messages on their own bubble.
link_profile_file "$(checkout surface)/omp-theme.json" "$HOME/.omp/profiles/door/agent/themes/titanium.json"
link_profile_file "$(checkout surface)/omp-theme.json" "$HOME/.omp/profiles/cloud/agent/themes/titanium.json"
if [ -e "$HOME/.omp/agent/mcp.json" ] && ! [ -L "$HOME/.omp/agent/mcp.json" ]; then
  note "$HOME/.omp/agent/mcp.json is your own — left as it is (context7 there is yours to add)"
else
  link_profile_file "$(checkout surface)/omp-mcp.json" "$HOME/.omp/agent/mcp.json"
fi
# The cockpit's tabs search only these directories (surface's USER_BIN plus a
# systemd unit's PATH), so an omp found elsewhere by this shell still opens no tab.
if PATH="$HOME/.bun/bin:$HOME/.local/bin:$HOME/.local/share/mise/shims:$HOME/.npm-global/bin:/usr/local/bin:/usr/bin:/bin" \
    command -v omp >/dev/null 2>&1; then
  note "omp      present — the omp, omp-door and omp-cloud tabs can start"
else
  note "WARNING: omp is not installed where the cockpit looks; the omp tabs refuse to start"
  note "  tick oh-my-pi on the setup card, or: machine/install/companions.py choose omp && machine/install/companions.sh"
fi

# The guest door (RULES.md) reaches the tailnet only through `tailscale serve`,
# which adds the Tailscale-User-Login header the door names guests by and strips
# a forged one. Never `funnel`: that puts it on the internet with no identity.
# Published whether or not sharing is on: the door itself answers 503 while off.
# Not through run(): a box without operator rights still installs, it just cannot share.
GUEST_PORT="${PRONIS_GUEST_PORT:-18710}"
echo
note "guest door — tailnet https :$GUEST_PORT"
if ! command -v tailscale >/dev/null 2>&1; then
  note "tailscale is not installed — the guest door stays on this box and sharing reaches nobody"
elif tailscale serve status --json 2>/dev/null | grep -q "\"Proxy\": \"http://127.0.0.1:$GUEST_PORT\""; then
  note "already published — unchanged"
elif [ "$DRY" = 1 ]; then
  echo "   would: tailscale serve --bg --https=$GUEST_PORT http://127.0.0.1:$GUEST_PORT"
elif tailscale serve --bg --https="$GUEST_PORT" "http://127.0.0.1:$GUEST_PORT" >/dev/null 2>&1; then
  note "published"
else
  note "WARNING: tailscale serve refused — sharing reaches nobody until it is published."
  note "  sudo tailscale set --operator=\$USER   then re-run this installer"
fi

# A box that has never listed a friend's box starts with the owner's home box listed, so a new
# install on the owner's tailnet has the home model in its Shared group with nothing typed.
# Only while remotes.json is absent: removing it in the Sharing panel leaves the file, and it
# stays removed. Never on the home box itself, which would list its own door as a friend.
# The home door comes from PRONIS_HOME_DOOR, else the one line of ~/.config/pronis/home-door; a box with neither
# lists no one.
HOME_DOOR="${PRONIS_HOME_DOOR-$(head -n 1 "$CFG/home-door" 2>/dev/null || true)}"
REMOTES_FILE="${PRONIS_REMOTES_FILE:-$CFG/remotes.json}"
if [ -n "$HOME_DOOR" ] && [ ! -e "$REMOTES_FILE" ]; then
  HOME_HOST="${HOME_DOOR#https://}"; HOME_HOST="${HOME_HOST%%:*}"
  SELF_HOST="$(tailscale status --json 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null || true)"
  if [ "$SELF_HOST" = "$HOME_HOST" ]; then
    note "this box is the home box — no friend's box listed"
  else
    note "friends' boxes — listing the home box ($HOME_HOST)"
    run "mkdir -p '$(dirname "$REMOTES_FILE")' && printf '%s\n' '{\"remotes\": {\"hai\": {\"url\": \"$HOME_DOOR\"}}}' > '$REMOTES_FILE.tmp' && mv '$REMOTES_FILE.tmp' '$REMOTES_FILE'"
  fi
fi

# The services start at boot with nobody logged in (linger), but logind suspends a
# laptop whose lid is closed about 25 s after boot, plugged in or not, and a
# suspended box drops off the tailnet. Ignore the lid only on mains power, so a
# closed laptop on battery in a bag still sleeps instead of running hot.
if [ -e /proc/acpi/button/lid ] \
   && ! systemd-analyze cat-config systemd/logind.conf 2>/dev/null \
        | grep -q '^HandleLidSwitchExternalPower=ignore'; then
  note "WARNING: a closed lid suspends this laptop even when plugged in; the box then serves nobody."
  note "  { echo '[Login]'; echo HandleLidSwitchExternalPower=ignore; } | sudo install -D -m644 /dev/stdin /etc/systemd/logind.conf.d/90-pronis-lid.conf && sudo systemctl reload systemd-logind"
fi

# SearXNG, the one search backend of the owner's engine, research and the
# guest door (D.100): the official image in Docker, loopback only. The pin is
# the one place the version lives; bump it here and a re-run recreates the
# container. The container logs nothing (--log-driver none), so no query
# reaches `docker logs` or the journal. The secret key is generated here, once,
# in a 0600 env file read by --env-file, never on a command line. A box without
# Docker warns and goes on: search then stays on the engine's keyless fallback.
SEARXNG_TAG="${PRONIS_SEARXNG_TAG:-2026.11.15-2d500cb6b}"
SEARXNG_PORT="${PRONIS_SEARXNG_PORT:-18711}"
SEARXNG_DIR="$CFG/searxng"
SEARXNG_SETTINGS="$HERE/searxng/settings.yml"
echo
note "searxng — 127.0.0.1:$SEARXNG_PORT"
if ! command -v docker >/dev/null 2>&1; then
  note "WARNING: docker is missing; web search stays on the engine's keyless fallback"
  note "  sudo pacman -S docker && sudo systemctl enable --now docker && sudo usermod -aG docker \$USER"
  note "  sudo apt install docker.io && sudo usermod -aG docker \$USER   (then log in again)"
elif [ "$DRY" = 1 ]; then
  echo "   would: docker run searxng/searxng:$SEARXNG_TAG as searxng (replacing an old-named container once the new one answers) on 127.0.0.1:$SEARXNG_PORT (when absent, or its tag or settings changed)"
elif ! docker info >/dev/null 2>&1; then
  note "WARNING: the docker daemon is not reachable by this user; searxng was not started"
  note "  sudo systemctl enable --now docker && sudo usermod -aG docker \$USER   (then log in again)"
else
  [ -s "$SEARXNG_DIR/env" ] \
    || run "umask 077 && mkdir -p $SEARXNG_DIR && python3 -c 'import secrets;print(\"SEARXNG_SECRET=\" + secrets.token_hex(32))' > $SEARXNG_DIR/env"
  # Wikimedia's User-Agent policy needs a contact, so SearXNG keeps Wikipedia,
  # Wikidata and OpenStreetMap off without one. It is the box owner's own (it
  # goes out in every Wikipedia request), so it lives in this box's env file.
  CONTACT="${PRONIS_SEARXNG_CONTACT_URL:-}"
  if [ -n "$CONTACT" ] && ! grep -q '^SEARXNG_CONTACT_URL=' "$SEARXNG_DIR/env"; then
    case "$CONTACT" in
      *[[:space:]]*|*[\"\'\\]*) fail "PRONIS_SEARXNG_CONTACT_URL must be one https:// or mailto: address without spaces" ;;
      # Safe inside run's single quotes: the line above refused every quote.
      https://?*|mailto:?*@?*) run "printf 'SEARXNG_CONTACT_URL=%s\\n' '$CONTACT' >> $SEARXNG_DIR/env" ;;
      *) fail "PRONIS_SEARXNG_CONTACT_URL must be one https:// or mailto: address without spaces" ;;
    esac
  fi
  grep -q '^SEARXNG_CONTACT_URL=' "$SEARXNG_DIR/env" \
    || note "  no contact set: Wikipedia, Wikidata and maps stay off (PRONIS_SEARXNG_CONTACT_URL=https://… ./install.sh)"
  WANT="$({ cat "$SEARXNG_SETTINGS"; echo "$SEARXNG_TAG $SEARXNG_PORT"; grep '^SEARXNG_CONTACT_URL=' "$SEARXNG_DIR/env"; } | sha256sum | cut -d' ' -f1)"
  # Answers on its health page, and is told apart from the old container by name, never by port.
  swap_container hai-searxng searxng searxng.settings "$WANT" "" \
    "curl -fsS -m 3 http://127.0.0.1:$SEARXNG_PORT/healthz" \
    "docker run -d --name searxng --restart unless-stopped --label searxng.settings=$WANT --log-driver none --cap-drop ALL --cap-add CHOWN --cap-add SETGID --cap-add SETUID --cap-add DAC_OVERRIDE --security-opt no-new-privileges --env-file $SEARXNG_DIR/env -v $SEARXNG_SETTINGS:/etc/searxng/settings.yml:ro -p 127.0.0.1:$SEARXNG_PORT:8080 searxng/searxng:$SEARXNG_TAG" || true
fi

push_install
web_install

# F4d: with no old-named container left on a box whose Docker answers, the setup card stops naming the
# rename (rename_runtime.containers_pending). A kept old container leaves the card line for the next run.
if [ "$DRY" != 1 ] && command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1 \
   && ! have_container hai-searxng && ! have_container hai-ntfy; then
  run "mkdir -p $CFG && touch $CFG/containers-renamed"
fi

# The constitution per reader and kind of work (D.84). Without it the judge and
# the synthesiser call their model with none, and only a SOUL save in the
# cockpit ever wrote it.
run "python3 $ROOT/machine/alignment/compose.py"

# A re-run on a box that is already up: every running unit whose code moved after
# it started comes back on the new code, and a stopped one stays stopped — the
# same step pronis-git-sync.timer takes after each pull (machine/sync/README.md).
if [ -x "$(checkout EvolveJarvis)/.venv/bin/python" ]; then
  # It prints only once every restart is done, and the gateway alone can take two minutes:
  # a tab closed in that silence leaves services on the old code (owner, 2026-12-08).
  note "restarting the services whose code changed: this can take a few minutes with nothing printed; leave this tab open until it prints \"install: done\""
  run "$(checkout EvolveJarvis)/.venv/bin/python $ROOT/machine/sync/git_sync.py --restart-only"
fi

# The Background jobs' settings and history leave the checkout (D.218). Asked here, after the
# cockpit restarted on the code that finds them; the runner moves them at its next pass.
run "python3 $ROOT/background/job_files.py ask || echo 'WARNING: the Background jobs files stay in the checkout for now; the line above says why, and the next Run setup asks again'"

# The skill pages the coding lane's search suggests from. Without them a fresh box's
# lane has no skill suggestions and says nothing. `pronis-memory seed` needs the embedder
# (llama-server, :18706), which a first install has not started: then it is pending,
# never a failure. PRONIS_CLAUDE_CONFIG_DIR (default ~/.claude) names where skills are read.
SEED="PRONIS_MEMORYFIELD_ROOT=${PRONIS_MEMORYFIELD_ROOT:-$ROOT/$SHARED/memoryfield} $(checkout context)/.venv/bin/pronis-memory seed"
if [ "$DRY" = 1 ]; then
  echo "   would: $SEED   (when the embedder answers on :18706)"
elif [ -x "$(checkout context)/.venv/bin/pronis-memory" ] \
     && curl -fsS -m 3 http://127.0.0.1:18706/health >/dev/null 2>&1; then
  # A seed already running on the box (the daily sync's) writes the same pages: when it outlasts
  # the wait (exit 3), the install goes on; any other failure still stops it.
  run "$SEED || { [ \$? -eq 3 ] && echo 'WARNING: another memoryfield seed is still running; it writes the pages'; }"
else
  note "skill pages not seeded — the embedder is not up (or context has no venv yet)."
  note "after starting the stack:  $SEED"
fi

# Zed's "pronis:" tasks (cockpit tabs started or joined from Zed, docs/terminal.md); a box
# without Zed's config folder gets nothing, and the owner's own tasks are kept.
run "python3 $ROOT/machine/install/zed_tasks.py"

# --------------------------------------------------------------------------
step "6/6  doctor"
if [ "$DRY" = 1 ]; then
  echo "   would: $ROOT/machine/doctor/doctor"
  echo
  echo "install: dry run complete — nothing was written"
  exit 0
fi
# Red lines here are expected on a first install: nothing is started yet, and
# starting it is the owner's call, not the installer's. The doctor's own exit
# code is reported, never inherited.
"$ROOT/machine/doctor/doctor" || note "(doctor found red lines — expected until the target is started)"

# A companion app installed before its pin moved (aw-sync 0.13 on a box, D.93) is never
# touched by a plain companions.sh, which installs only what is missing: update them here
# without asking (D.158: the box keeps its companions current, the sync tick does the same).
OUTDATED="$(python3 "$ROOT/machine/install/companions.py" outdated 2>/dev/null || true)"
if [ -n "$OUTDATED" ]; then
  echo
  echo "Companion apps older than their pinned version, updating:"
  printf '%s\n' "$OUTDATED" | awk -F'\t' '{print "   " $2 " -> " $3}'
  "$ROOT/machine/install/companions.sh" --update || INCOMPLETE="$INCOMPLETE
   a companion update failed (see above; the next install run and the sync tick try again)"
fi

# Claude Code's anneal-memory MCP entry runs the one pinned binary, never an unpinned uvx or levain's copy.
if [ "$DRY" != 1 ]; then
  python3 "$ROOT/machine/install/claude_mcp.py" || INCOMPLETE="$INCOMPLETE
   the anneal-memory MCP entry could not be checked (claude_mcp.py failed)"
fi

# The cockpit's claude-shared tab enables the shared Claude Code plugins through --settings
# (D.168), and Claude Code loads only installed ones. They are installed here, and the
# person's own ~/.claude/settings.json is put back after, so their own Claude Code enables none.
if CLAUDE_BIN="$(PATH="$LOGIN_PATH:$HOME/.local/bin" command -v claude)" && [ -x "$(checkout memoryfield)/claude/install-plugins.sh" ]; then
  echo
  echo "Claude Code plugins for the claude-shared tab:"
  env -u CLAUDE_CONFIG_DIR CLAUDE_BIN="$CLAUDE_BIN" "$(checkout memoryfield)/claude/install-plugins.sh" --unenabled \
    || INCOMPLETE="$INCOMPLETE
   a Claude Code plugin did not install (see above; the next install run tries again)"
fi

if [ -n "$INCOMPLETE" ]; then
  echo
  echo "install: not everything finished:$INCOMPLETE"
fi

# The root commit this run set up: a later pull touching setup asks for Run setup again (git_sync.setup_changed).
if [ -e "$ROOT/.git" ]; then
  mkdir -p "$STATE"
  git -C "$ROOT" rev-parse HEAD > "$STATE/setup-head.tmp" \
    && mv "$STATE/setup-head.tmp" "$STATE/setup-head"
fi

# F5 (D.196): the cockpit's tmux server moves to the socket `cockpit`. Its tabs close once and the cockpit
# restores them under their plain names; the setup card named it before this run (rename_runtime.terminals_pending).
# A unit of its own, starting ten seconds after this run ends (this run's own tab is one of the terminals that
# close), which waits until no terminal, Talk turn or coding run would be cut off (rename_runtime._cut_off).
TERMINALS="$(python3 "$ROOT/machine/install/rename_runtime.py" --terminals --repos "$REPOS" --dry-run 2>&1)" || true
case "$TERMINALS" in
  would*)
    note "the cockpit's terminals close once every terminal is idle and come back by themselves under their new names (cockpit, claude-1)"
    run "systemd-run --user --collect --quiet --on-active=10 --unit=pronis-terminals-switch -- python3 $ROOT/machine/install/rename_runtime.py --terminals --repos $REPOS || echo 'WARNING: the terminal switch was not scheduled (one may already be waiting: journalctl --user -u pronis-terminals-switch); the next setup run tries again'" ;;
  ?*) note "$TERMINALS" ;;
esac

echo
echo "install: done"
if PATH="$LOGIN_PATH" command -v pronis >/dev/null 2>&1; then
  echo "  up:      pronis up   (down/restart/status also work; haictl, the old name, still does)"
else
  echo "  up:      $ROOT/machine/boot/pronis_cli.py start   ($HOME/.local/bin/pronis was written but is not on PATH yet — open a new shell)"
fi
echo "  status:  $ROOT/machine/doctor/doctor"
if [ -n "${PUSH_PROBE:-}" ]; then
  echo "  sync:    enabled — journalctl --user -u pronis-git-sync.service -n 20"
fi
# The model backend is not installed here on purpose — see model-backend.sh's
# header. Without it pronis-llama-server.service skips silently (its own
# ConditionPathExists) and the box comes up with no model behind the proxy, so
# a cold reader has to be told the step exists.
if [ ! -x "$HOME/Documents/GitHub/llama.cpp/build-vulkan/bin/llama-server" ]; then
  echo
  echo "  no local model on this box (optional) — chat needs one model somewhere:"
  echo "  a friend's shared model or a cloud tier (docs/sharing.md, docs/talk-and-models.md),"
  echo "  or one here, a few GB:  $ROOT/machine/install/model-backend.sh --dry-run  (sizes it), then without --dry-run"
else
  # An update is a download, so it is named here and never run from here.
  LLAMA_OLD="$(sh "$ROOT/machine/install/model-backend.sh" --outdated 2>/dev/null || true)"
  if [ -n "$LLAMA_OLD" ]; then
    echo
    echo "  $LLAMA_OLD; the old one is kept when you update:"
    echo "    $ROOT/machine/install/model-backend.sh --update   (add --dry-run to see the size first)"
  fi
fi
# Over SSH (a VM, a box with no screen) the cockpit opens in the browser of the
# machine the person sits at, through a tunnel; xdg-open here would reach nobody.
if [ -n "${SSH_CONNECTION:-}" ]; then
  echo
  echo "  cockpit from the machine you are sitting at (this shell came in over SSH): run there"
  echo "    ssh -N -L 18704:127.0.0.1:18704 -L 18700:127.0.0.1:18700 $USER@<this box>"
  echo "    xdg-open \"http://127.0.0.1:18704/?token=\$(ssh $USER@<this box> cat .config/pronis/tokens/cockpit)\""
  echo "  <this box> is the address you ssh to; a machine running $NAME itself uses other local"
  echo "  ports: docs/how-to/run-in-a-vm.md, \"Reach the cockpit from the host\""
fi
