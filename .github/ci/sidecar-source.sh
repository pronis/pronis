#!/bin/sh
# Print "<url> <branch>": where CI takes the sidecar $1 from. A change spanning repositories uses
# one branch name in each, so the pull request's branch name is looked for in its author's fork
# (HEAD_OWNER, set by gate.yml), then in ours; with neither, our main.
# shortcut: the author's repository is found by name, so a fork they renamed is missed; ask the API for its parent if that bites.
set -eu
repo=$1 branch=${GITHUB_HEAD_REF:-} owner=${HEAD_OWNER:-}
ours="https://github.com/pronis/$repo.git"

stop() { echo "sidecar-source.sh: $1" >&2; exit 1; }

try() {  # $1: url; prints it and ends the script when it has the branch
  found=0
  # Exit 2 is "no such branch"; any other failure (network, auth) must stop the run, not fall back to main.
  git ls-remote --exit-code --heads "$1" "refs/heads/$branch" >/dev/null || found=$?
  case "$found" in
    0) echo "$1 $branch"; exit 0 ;;
    2) ;;
    *) stop "cannot list the branches of $1" ;;
  esac
}

# A pull request from a fork's own main says nothing about its sidecars, whose main may be months old.
if [ -n "$branch" ] && [ "$branch" != main ]; then
  if [ -n "$owner" ] && [ "$owner" != pronis ]; then
    # Asked first: git answers a repository that does not exist like a network failure.
    status=$(curl -sSL --retry 3 -o /dev/null -w '%{http_code}' "https://github.com/$owner/$repo") || stop "cannot reach github.com/$owner/$repo"
    case "$status" in
      200) try "https://github.com/$owner/$repo.git" ;;
      404) ;;
      *) stop "github.com/$owner/$repo answered $status" ;;
    esac
  fi
  try "$ours"
fi
echo "$ours main"
