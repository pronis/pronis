#!/bin/sh
# modern-node — print the bin dir of a Node that satisfies the EvolveJarvis
# frontend's engines.node (package.json), or exit 1. Looks at PATH first, then
# the version managers a user installs without sudo (nvm, mise, fnm), newest
# first: an apt box's nodejs (Ubuntu 24.04 ships 18) is too old for the build,
# and a systemd unit never loads a version manager's shell hook.
# Usage: machine/boot/modern-node.sh   (prints e.g. ~/.nvm/versions/node/v24.17.0/bin)
PKG="$(cd "$(dirname "$0")/../.." && pwd)/EvolveJarvis/frontend/package.json"
ok() {
  "$1/node" -e '
    const want = require(process.argv[1]).engines.node.replace(/[^0-9.]/g, "").split(".").map(Number);
    const have = process.versions.node.split(".").map(Number);
    for (let i = 0; i < 3; i++) if ((have[i] || 0) !== (want[i] || 0)) process.exit((have[i] || 0) > (want[i] || 0) ? 0 : 1);
  ' "$PKG" 2>/dev/null
}
for d in "$(dirname "$(command -v node 2>/dev/null || echo /nonexistent/node)")" \
  $(ls -d "$HOME"/.nvm/versions/node/*/bin "$HOME"/.local/share/mise/installs/node/*/bin \
    "$HOME"/.local/share/fnm/node-versions/*/installation/bin 2>/dev/null | sort -rV); do
  [ -x "$d/node" ] && ok "$d" && { echo "$d"; exit 0; }
done
exit 1
