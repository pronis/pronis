# Protecting the public repos after the cutover

Status: started 2026-12-06, the cutover having run. Step 1 is built for this repository (`.github/workflows/gate.yml`, D.187); the sidecars follow. Of step 2, `main` already takes pull requests with one approval, admins able to bypass; the gate becomes a required check once it has run green for a while.

## Already in place

On every public repo in the `pronis` org: secret scanning with push protection (a push carrying a recognised token is refused, publishes included), Dependabot vulnerability alerts, private vulnerability reporting, a `main` ruleset that refuses deletion and force-push, and a `release tags` ruleset (`refs/tags/v*` cannot be moved or deleted, and only an admin creates one). In the organisation: two-factor authentication is required, only the two owners create repositories, members have read access and only the owners write, and Actions runs only GitHub's own actions, each pinned to a full commit SHA, with a read-only workflow token. Dependabot's version-update pull requests on `engine` are paused (`open-pull-requests-limit: 0`) until the cutover, so nothing is merged on GitHub that the publish would then refuse.

## After the cutover, in order

1. **CI on every repo.** One workflow per repo runs its `./.conductor-check` on each pull request and on `main`, on GitHub's runners, with `permissions: contents: read` and every action pinned to a full commit SHA. The checks that need a desktop session, a GPU or a model box stay on the owner's box and are skipped in CI by name, not silently.
2. **`main` takes pull requests only.** The `main` ruleset adds: a pull request before merging, the CI check green and up to date with `main`, conversations resolved, linear history. Admins keep a bypass for an emergency, and each use shows in the ruleset's history.
3. **Signed commits.** The `main` ruleset requires signed commits (`2026-12-01-signed-public-commits.md`: after the cutover nothing is rewritten, so a signature made on a box survives). Each member signs with an SSH key added to GitHub as a signing key; `install.sh` sets `gpg.format ssh` and `commit.gpgsign` for a box whose owner has one.
4. **Code owners.** A `CODEOWNERS` file asks the security reviewer for review on the engine's `security/` and `tools/_stubs.py`, hai-context's egress and sharing code, the sandbox, `install.sh`, `git_sync.py` and `.github/`. The ruleset requires a code owner's review on those paths.
5. **The engine's inherited workflows.** Before Actions is turned on for `engine`, the workflows inherited from the upstream project are reviewed one by one: the ones Pronis does not use are removed in the engine itself, together with the tests and docs that read them, and the rest are pinned and given read-only permissions. Actions stays off on `engine` until then.
6. **Dependencies.** Dependabot's version updates come back grouped, once a week, with a limit of a few open pull requests. A bump in EvolveJarvis relocks every sidecar that depends on it in the same pull request (a CI job runs `uv lock` in each and fails if a lock is stale). Dependency review on pull requests refuses a new dependency with a known high-severity vulnerability.
7. **Code scanning.** CodeQL (Python and JavaScript) on pull requests and weekly, and the OpenSSF Scorecard workflow on `main`, both read-only, their results in the Security tab.
8. **Releases.** A release is a signed `v*` tag made by an admin. A release workflow, triggered only by such a tag, builds the artifacts, attaches GitHub build provenance (`actions/attest-build-provenance`) and publishes the release; nothing else publishes.
9. **Organisation.** The actions the CI needs beyond GitHub's own (for example `astral-sh/setup-uv`) are added to the organisation's allowed list by name. Members contribute through pull requests from their forks; one who should push branches gets write on that repository.

## The private addons

Branch rules and required checks on private repos need a paid GitHub plan (Team, billed per member). Only the two owners can write to them, so what is left unguarded is an owner's own mistake (a force-push over `main`, a deleted branch); until the owner decides on that plan, the gates on the boxes are their only check.

## To decide

- The owner's go for steps 1–9, and who the code owners are.
- Whether the private addons move to the Team plan.
- Which checks are too slow or too box-bound for CI.
