# Signed commits on the public Pronis repos

Status: open question, not built (2026-12-01). Its premise ends at the cutover in `2026-12-01-github-cutover.md`: from then on nothing is rewritten, commits land on the public history as made, so a commit signed on the owner's box stays signed and `main` can require signed commits without option 2. What remains to decide then is the key type, and whether every box that commits gets a key GitHub knows. The aim: every commit on github.com/pronis shows GitHub's "Verified" badge, proving the owner made it, and `main` could then require signed commits.

## How the public repos are made today

The private repos live on the owner's Forgejo. `machine/scripts/publish_public.py` copies each one, rewrites its whole history with git-filter-repo (personal names, private paths and addresses replaced, private folders dropped), checks the copy for leftovers, and pushes it to github.com/pronis.

Each run rewrites the history from the first commit again. filter-repo is deterministic, so an old commit comes out with the same content and the same id every time, and a new publish only adds commits on top of the public `main`. That is what lets it push without forcing; since 2026-12-01 every repo's `main` also refuses force pushes and deletion (ruleset "main").

## Why signing does not work with that

- **A signature made on the owner's box does not survive the rewrite.** It covers the commit's exact content, which the rewrite changes, so filter-repo strips it.
- **Signing after the rewrite breaks the next publish.** Signing changes a commit's id (the signature is part of the commit, with its own timestamp). The next run rewrites the same private commits again, unsigned, with the old ids, so the public `main` and the new copy no longer share history, and the push is refused (a force push would be needed, which the ruleset blocks).
- So "require signed commits from now on" would make every publish fail as it works today.

The ~1,800 commits already published stay unsigned in every option below.

## Options

1. **Signed release tags.** When a version is released, its tag is signed (`git tag -s`), and GitHub shows the tag as Verified. It proves the released code came from the owner. It works today, costs one command per release, and does not change the publish.
2. **Add-only publish.** The publish remembers the last private commit it published and the public commit it became (a small state file). Each run rewrites only the private commits since then, puts them on top of the public `main`, signs each one with the owner's key, and pushes. The public history is then built once and only ever extended, so "require signed commits" can be switched on. Cost: a real change to `publish_public.py` (incremental rewrite, the state file, recovery when it is lost) and its tests. The publish then needs the signing key, so it runs on the owner's box, not unattended elsewhere. A change to the scrub rules would only apply to new commits, unless the history is rebuilt once, by a force push past the ruleset.
3. **Leave commits unsigned.** Authorship rests on the GitHub account that pushes; only the org's members can push.

Suggested by Claude: option 1 now, and option 2 only if the Verified badge on every commit is worth that change.

## To decide

Which option, and with which key type (SSH signing with a key GitHub knows, or GPG).
