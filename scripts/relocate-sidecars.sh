#!/bin/bash
# bash, not sh: the file walk reads NUL-delimited `git ls-files -z`, and dash's
# `read` has no -d. A path with a space in it is otherwise silently split.
#
# One-shot: rewrite the absolute paths left behind when the sidecar repos moved
# from ~/Documents/GitHub/<name> to ~/Documents/GitHub/hai-os/<name> on
# 2026-09-08, so the whole composition is one directory and one Syncthing folder.
#
# Kept in the repo rather than the scratchpad because the other box has to run
# the same rewrite after its own move, and because the list of places a path can
# hide is the useful part: tracked files in nine repos, the systemd drop-ins that
# are local-only and therefore invisible to git, the editable-install .pth inside
# EvolveJarvis's venv, and OpenJarvis's own config.
#
# Idempotent: the replacement already contains `hai-os/`, so a second run finds
# nothing left to match.
set -eu

GH="$HOME/Documents/GitHub"
REPOS="hai-context hai-hands hai-research hai-senses hai-surface hai-texting hai-voice EvolveJarvis"

# Build one sed program covering every sidecar name. `hai-os` is deliberately not
# in the list: it did not move, and rewriting it would give hai-os/hai-os.
program=""
for name in $REPOS; do
  program="${program}s|Documents/GitHub/${name}|Documents/GitHub/hai-os/${name}|g;"
done

rewrite() {
  # A file only gets written if the pattern is actually in it, so mtimes stay
  # honest and `git status` names only what really changed.
  [ -f "$1" ] || return 0
  grep -q "Documents/GitHub/hai-\|Documents/GitHub/EvolveJarvis" "$1" 2>/dev/null || return 0
  grep -qI . "$1" 2>/dev/null || return 0   # skip binaries
  sed -i "$program" "$1"
  echo "  rewrote $1"
}

echo "== tracked files in the nine repos =="
for repo in hai-os $REPOS; do
  [ -d "$GH/hai-os/$repo" ] && root="$GH/hai-os/$repo" || root="$GH/$repo"
  [ -d "$root" ] || continue
  # git ls-files, so generated trees (.venv, node_modules, rust/target) are out of
  # scope by construction rather than by an exclude list that has to stay correct.
  git -C "$root" ls-files -z | while IFS= read -r -d '' f; do
    rewrite "$root/$f"
  done
done

echo "== systemd drop-ins (local-only, no repo carries them) =="
find "$HOME/.config/systemd/user" -name '*.conf' -type f 2>/dev/null | while IFS= read -r f; do
  rewrite "$f"
done

echo "== OpenJarvis config =="
rewrite "$HOME/.openjarvis/config.toml"

echo "== editable install inside EvolveJarvis's venv =="
# A plain-path .pth: rewriting the line is exact and avoids a full `uv sync`,
# which has twice lost this venv's editable installs.
for f in "$GH"/hai-os/EvolveJarvis/.venv/lib/python*/site-packages/*.pth; do
  rewrite "$f"
done

echo "== venvs: console-script shebangs and activate =="
# A venv records its own absolute location in every console script's shebang and
# in `bin/activate`. `uv sync` does NOT repair this — it sees the lockfile
# satisfied and rewrites nothing, so `pytest` fails with exit 127 and the gate
# reads as a test failure. Rewriting the text is exact and cheap; recreating the
# venv would rebuild EvolveJarvis's maturin Rust extension for nothing.
for repo in hai-os $REPOS; do
  [ -d "$GH/hai-os/$repo" ] && root="$GH/hai-os/$repo" || root="$GH/$repo"
  venv="$root/.venv"
  [ -d "$venv" ] || continue
  n=0
  for f in "$venv"/bin/* "$venv"/pyvenv.cfg; do
    [ -f "$f" ] || continue
    grep -qI . "$f" 2>/dev/null || continue
    if grep -q "Documents/GitHub/hai-\|Documents/GitHub/EvolveJarvis" "$f" 2>/dev/null; then
      sed -i "$program" "$f"
      n=$((n + 1))
    fi
  done
  [ "$n" -gt 0 ] && echo "  $repo: $n file(s)"
done

echo "done"
