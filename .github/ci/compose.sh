#!/bin/sh
# Make this checkout a composition the gate can run in, on a fresh CI runner: the public sidecars
# at their main, the engine's environment and the pinned programs the tests start. Not for a box:
# install.sh sets one up.
set -eu
[ "${CI:-}" = true ] || { echo "compose.sh: for CI only; a box is set up by machine/install/install.sh" >&2; exit 1; }
cd "$(dirname "$0")/../.."
ROOT=$PWD
BIN="$HOME/.local/bin"
mkdir -p "$BIN" "$HOME/.local/share/pronis"
# What a box has and a guest's sandbox must hide: context's sandbox tests prove a guest cannot see it.
mkdir -p -m 700 "$HOME/.ssh"
export PATH="$BIN:$PATH"

PASST_URL="https://snapshot.debian.org/archive/debian/20260127T023013Z/pool/main/p/passt/passt_0.0~git20250503.587980c-2+deb13u1_amd64.deb"
PASST_SHA256=dfbca023b20c84a3345e36bbbe182c18bf262583d31386fc7e3050a708850f0d
# The sandbox tests run the real bubblewrap and pasta; Ubuntu 24.04 refuses them user namespaces by default. The test map is recorded with strace.
if command -v sudo >/dev/null; then
  sudo apt-get update -qq
  sudo apt-get install -y -qq bubblewrap strace tmux >/dev/null
  # Debian's passt: the sandbox needs --map-host-loopback, which Ubuntu 24.04's does not have.
  tmp=$(mktemp -d)
  curl -fsSL --retry 3 -o "$tmp/passt.deb" "$PASST_URL"
  echo "$PASST_SHA256  $tmp/passt.deb" | sha256sum -c --quiet
  sudo dpkg -i "$tmp/passt.deb" >/dev/null
  rm -r "$tmp"
  sudo sysctl -q kernel.apparmor_restrict_unprivileged_userns=0
  # Where a box's package manager puts it; the runner's is in /usr/local.
  [ -e /usr/bin/node ] || sudo ln -s "$(command -v node)" /usr/bin/node
fi

UV_VERSION=0.12.16
UV_SHA256=8e5c6e5523dffc2dcf615bd995554c84c9feb4e577808a3fb8698a639d3f8d9c
if [ ! -x "$BIN/uv" ]; then
  tmp=$(mktemp -d)
  curl -fsSL -o "$tmp/uv.tar.gz" "https://github.com/astral-sh/uv/releases/download/$UV_VERSION/uv-x86_64-unknown-linux-gnu.tar.gz"
  echo "$UV_SHA256  $tmp/uv.tar.gz" | sha256sum -c --quiet
  tar -xzf "$tmp/uv.tar.gz" -C "$BIN" --strip-components=1
  rm -r "$tmp"
fi

# Each under its GitHub name (engine also as EvolveJarvis, as a box has it). A pull request is
# checked against the sidecar branch of the same name when there is one (a change spanning repos), else main.
for repo in engine context surface research senses voice hands; do
  url="https://github.com/pronis/$repo.git"
  if [ ! -d "$repo" ]; then
    branch=main
    if [ -n "${GITHUB_HEAD_REF:-}" ]; then
      found=0
      # Exit 2 is "no such branch"; any other failure (network, auth) must stop the run, not fall back to main.
      git ls-remote --exit-code --heads "$url" "refs/heads/$GITHUB_HEAD_REF" >/dev/null || found=$?
      case "$found" in
        0) branch=$GITHUB_HEAD_REF ;;
        2) ;;
        *) echo "compose.sh: cannot list the branches of $url" >&2; exit 1 ;;
      esac
    fi
    git clone -q --depth 1 --branch "$branch" "$url" "$repo"
  fi
  [ "$repo" != engine ] || ln -sfn "$repo" EvolveJarvis
  echo "$repo at $(git -C "$repo" rev-parse --short HEAD) ($(git -C "$repo" rev-parse --abbrev-ref HEAD))"
done
ln -sfn "$ROOT" "$HOME/.local/share/pronis/root"

# The extras install.sh gives each.
(cd engine && uv sync --locked -q --python 3.12 --extra server --extra dev --extra documents --extra browser)
(cd context && uv sync --locked -q --python 3.12 --extra dev)

# omp and anneal-memory at the releases a box gets, checked by sha256. No test calls a model, so
# claude only has to be found.
python3 machine/install/companions.py add omp,anneal >/dev/null
machine/install/companions.sh
[ -e "$BIN/claude" ] || { printf '#!/bin/sh\nexit 1\n' >"$BIN/claude"; chmod +x "$BIN/claude"; }

# A box's own persona files, from the tracked templates.
engine/.venv/bin/python - <<'PY'
import sys

sys.path.insert(0, "machine/alignment")
import compose

compose.SOUL_MD.write_text(compose.soul_text(), encoding="utf-8")
compose.USER_MD.write_text(compose.USER_TEMPLATE.read_text(encoding="utf-8"), encoding="utf-8")
PY
[ -z "${GITHUB_PATH:-}" ] || echo "$BIN" >>"$GITHUB_PATH"
