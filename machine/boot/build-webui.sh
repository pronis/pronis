#!/bin/sh
# build-webui — build the EvolveJarvis frontend into OUTDIR, only when its source or the build's
# settings changed since the last build there.
#
#   [PRONIS_PUBLIC_BUILD=1] build-webui.sh OUTDIR [VITE_NAME=value ...]
#
# The settings are the frontend's VITE_ variables: openjarvis-open.sh builds the engine's own page
# with VITE_GUEST_MODE=1; machine/install/web.sh builds the browser site (D.209) as the phone
# app's view, VITE_REMOTE_AGENT=1 with VITE_API_URL=https://<domain>/agent. One build step for
# both, so a frontend change reaches both the same way. Exit 0 with "web UI up to date" or
# "web UI built"; non-zero with the reason, and the failed build's log, on stdout.
set -eu
OUT="$1"; shift
ENGINE="$(cd "$(dirname "$0")/../.." && pwd)/EvolveJarvis"
STAMP="$OUT/.built-from"
for kv in "$@"; do
  case "$kv" in VITE_[A-Z_]*=*) ;; *) echo "build-webui: $kv is not a VITE_NAME=value setting"; exit 2 ;; esac
done
# a VITE_ variable of the caller's shell would be baked into a public bundle: only the settings given here reach the build
for v in $(env | sed -n 's/^\(VITE_[A-Za-z0-9_]*\)=.*/\1/p'); do unset "$v"; done
# Vite also reads frontend/.env, .env.local and .env.<mode>[.local] itself and bakes every VITE_ key in them into the
# bundle; the browser site is public, so for it (web.sh and git_sync set PRONIS_PUBLIC_BUILD=1) a file that defines one
# stops the build (the key is named, never its value). The engine's own local page is not public: a developer's .env stays theirs.
# A public build reads only the committed files, so it checks the exported copy of them (below), not the working tree.
env_keys_refused() { # DIR: refuse a frontend .env* file under DIR that defines a VITE_ key
  for f in "$1"/.env*; do
    [ -f "$f" ] || continue
    keys="$(sed -n 's/^[[:space:]]*\(export[[:space:]][[:space:]]*\)\{0,1\}\(VITE_[A-Za-z0-9_]*\)[[:space:]]*=.*/\2/p' "$f" | tr '\n' ' ')"
    [ -z "$keys" ] || { echo "build-webui: frontend/$(basename "$f") defines $keys; Vite would bake it into the public site. Remove it, or pass the setting as VITE_NAME=value to this script"; return 2; }
  done
}
# The public site names the engine commit it was built from (Settings, and build.json at the site root) so a visitor can
# rebuild that commit and compare (EvolveJarvis/scripts/verify-website.sh). So a public build never reads the working
# tree: it exports the commit's frontend/ into a private folder and builds that, and its output is the commit's by
# construction (an uncommitted or gitignored file under frontend/, which nobody else has, cannot reach the site). The
# commit is the newest published one, the merge-base of HEAD and its upstream: a visitor clones the public repository, so
# a local commit that is not pushed yet is not served, and a local frontend edit reaches the site once it is pushed. With
# no upstream it is HEAD, with a warning, since the site then may name a commit visitors cannot find. The rebuild stamp is
# the tree hash of <commit>:frontend plus the settings, so a commit that touches nothing under frontend/ does not
# rebuild; build.json then keeps naming the commit the files were really built from, which reproduces them.
if [ "${PRONIS_PUBLIC_BUILD:-}" = 1 ]; then
  # a shell's build mode changes the Vite output (TAURI_ENV_PLATFORM turns the PWA plugin off), and a visitor's has neither
  unset TAURI_ENV_PLATFORM NODE_ENV
  COMMIT="$(git -C "$ENGINE" merge-base HEAD '@{upstream}' 2>/dev/null)" || COMMIT=""
  if [ -z "$COMMIT" ]; then
    COMMIT="$(git -C "$ENGINE" rev-parse HEAD)"
    echo "build-webui: warning: the engine has no upstream, so the site names commit $COMMIT, which visitors may not find"
  fi
  TREE="$(git -C "$ENGINE" rev-parse -q --verify "$COMMIT:frontend")" || { echo "build-webui: engine commit $COMMIT has no frontend/"; exit 1; }
  SOURCE="$TREE $*"
  set -- "$@" "VITE_BUILD_COMMIT=$COMMIT"
else
  # the frontend's committed tree plus any uncommitted edit under it, and the settings: any one changing means a rebuild
  SOURCE="$(git -C "$ENGINE" rev-parse HEAD:frontend)$(git -C "$ENGINE" status --porcelain -- frontend/src frontend/index.html frontend/package.json | sha1sum | cut -c1-12) $*"
fi
if [ -f "$OUT/index.html" ] && [ "$(cat "$STAMP" 2>/dev/null)" = "$SOURCE" ]; then
  echo "web UI up to date"; exit 0
fi
echo "web UI missing or older than the frontend source — building it"
command -v npx >/dev/null 2>&1 || { echo "cannot build the web UI: node is missing (sudo apt install nodejs npm, or sudo pacman -S nodejs npm)"; exit 1; }
# the frontend's engines.node is newer than some distros' nodejs (Ubuntu 24.04: 18); use nvm/mise/fnm's when PATH's is too old
NODE_BIN="$("$(dirname "$0")/modern-node.sh")" || { echo "cannot build the web UI: node $(node -v) is older than the frontend's engines.node (engine/frontend/package.json); install a newer one without sudo: nvm install --lts"; exit 1; }
PATH="$NODE_BIN:$PATH"
# node_modules is not synced between boxes, so a box can lack it or hold one
# older than the lockfile (a dependency added since); npm records the installed
# tree in node_modules/.package-lock.json. The frontend's .npmrc is
# engine-strict and asks for an npm newer than node ships.
NPM='npx -y npm@^11.19.0'
# a good build prints its chunk-size and PWA warnings every time and they are upstream's; only a failed one is shown
BUILD_LOG="$(mktemp)"
# npm and vite are each bounded so the lock wait plus both fit inside git_sync's 900 s, and a hung one fails the build
LIMIT="${PRONIS_WEB_BUILD_TIMEOUT:-400}"
if [ "${PRONIS_PUBLIC_BUILD:-}" = 1 ]; then
  # The private build folder holds the exported commit (replaced each build) and its own node_modules, which npm ci
  # refills only when the hash of the lockfile and node's version differs from the one recorded at the last good install
  # (or it is missing), so an unchanged lockfile needs no network and the checkout's node_modules, which the desktop and
  # phone builds use, is never touched. Every command that can hang runs with fd 9 (the lock) closed: a child orphaned by a
  # killed build must not keep later builds waiting.
  BUILD="${XDG_CACHE_HOME:-$HOME/.cache}/pronis/web-build"
  SRC="$BUILD/src"
  mkdir -p "$SRC"
  if command -v flock >/dev/null 2>&1; then
    exec 9>"$BUILD/lock"
    flock -w "${PRONIS_WEB_BUILD_LOCK_WAIT:-60}" 9 || { echo "web UI build busy: another build holds the lock"; exit 1; }
  fi
  if ! {
    find "$SRC" -mindepth 1 -maxdepth 1 ! -name node_modules -exec rm -rf {} + &&
    git -C "$ENGINE" archive "$COMMIT:frontend" | tar -x -C "$SRC"
  } >"$BUILD_LOG" 2>&1; then
    cat "$BUILD_LOG"; rm -f "$BUILD_LOG"; echo "web UI build failed"; exit 1
  fi
  # a refused key ends the build with its own message as the last line (git_sync shows that line)
  env_keys_refused "$SRC" || { rm -f "$BUILD_LOG"; exit 2; }
  if ! {
    LOCK="$({ cat "$SRC/package-lock.json"; node -v 2>/dev/null; } | sha256sum | cut -d' ' -f1)" &&
    { [ -d "$SRC/node_modules" ] && [ "$(cat "$BUILD/lock-hash" 2>/dev/null)" = "$LOCK" ] || {
        rm -f "$BUILD/lock-hash"; (cd "$SRC" && timeout -k 10 "$LIMIT" $NPM ci --no-audit --no-fund) 9>&- && printf '%s\n' "$LOCK" > "$BUILD/lock-hash"; }; } &&
    (cd "$SRC" && env "$@" timeout -k 10 "$LIMIT" $NPM run build -- --outDir "$OUT" --emptyOutDir) 9>&-
  } >"$BUILD_LOG" 2>&1; then
    cat "$BUILD_LOG"; rm -f "$BUILD_LOG"; echo "web UI build failed"; exit 1
  fi
elif ! (cd "$ENGINE/frontend" && { [ node_modules/.package-lock.json -nt package-lock.json ] || $NPM ci --no-audit --no-fund; } && env "$@" $NPM run build -- --outDir "$OUT" --emptyOutDir) >"$BUILD_LOG" 2>&1; then
  cat "$BUILD_LOG"; rm -f "$BUILD_LOG"; echo "web UI build failed"; exit 1
fi
rm -f "$BUILD_LOG"
printf '%s\n' "$SOURCE" > "$STAMP"
echo "web UI built"
