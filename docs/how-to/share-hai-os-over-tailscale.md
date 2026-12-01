# Sharing Pronis over Tailscale with Forgejo

The goal: the nine git repositories that make up Pronis become pullable by a small number of trusted people, over a private network, without touching the public internet and without the code travelling through anyone else's infrastructure.

This recipe was run on one box; [As built](#as-built-2026-09-17) records where that install differs from the recipe. Every command is written to run on the machine named in its heading. Facts were checked against live Tailscale and Forgejo documentation; the version numbers and config keys below are not from memory.

This recipe describes the self-hosted Forgejo server as it runs today. Pronis is moving its git hosting to GitHub, to the `pronis` organisation: until the cutover lands, boxes keep syncing with their `forgejo` remote and everything below holds. After the move to GitHub the repositories under `github.com/pronis` are the only history, Forgejo is no longer the server boxes sync with, and a collaborator's access is a GitHub login instead of a Forgejo account and a Tailscale grant. The sync mechanism is described in `machine/sync/README.md`, "Moving to GitHub". The private addons (texting, money, prospects, memoryfield) are private repositories in the same organisation, readable by its members.

## The two machines

| Name here | Tailscale name | Tailscale IP | Role |
| --- | --- | --- | --- |
| `omarchy` | `omarchy` | `100.64.0.2` | Arch workstation. Where the code is written. Syncthing device `DEVICE1`. |
| `box1` | `hai` | `100.64.0.1` | Ubuntu 24.04.4. Hosts Forgejo. Syncthing device `DEVICE2`. |

Tailnet suffix: `example.ts.net`.

## The shape

Forgejo listens on `127.0.0.1:18705` on `box1` and is not reachable on any network interface. `tailscale serve` fronts it with real HTTPS on the box's Tailscale name, on port 443. The tailnet access policy then permits exactly two things: the owner's own devices talking to each other on any port, and collaborators reaching port 443 on `box1` and nothing else, anywhere.

Three independent layers must fail before anything leaks: the Tailscale policy, the `serve` proxy, and Forgejo's own bind address. The redundancy is deliberate, since each layer is one config line away from being wrong.

## Part 1 — Tailscale

### 1.1 Rename the server node first

Before enabling HTTPS certificates, rename `my-laptop` to something neutral, such as `hai`, either in the admin console under **Machines** or with `tailscale set --hostname=hai` on the machine itself (no root needed when your user is the Tailscale operator). Do this before the certificate is issued: renaming afterwards does not retract the log entry.

The reason is not cosmetic. Enabling HTTPS on a tailnet issues a Let's Encrypt certificate for the machine's name, and every certificate ever issued is recorded permanently in public Certificate Transparency logs. Tailscale's own documentation warns against enabling HTTPS when machine names contain sensitive information. The tailnet suffix (`example`) is a random string that reveals nothing, but `my-laptop` publishes a first name and a laptop model to a permanent public record. `hai.example.ts.net` publishes nothing.

### 1.2 The access policy

Admin console → **Access controls**. This replaces the file entirely.

```json
{
  "hosts": {
    "forgejo": "100.64.0.1"
  },

  "groups": {
    "group:owner": ["your-login@github"],
    "group:collab": ["collaborator-login@github"],
    // Only for a guest who was invited as a member before guests moved to
    // share links (2026-11-10). Empty it as each one moves; new guests
    // never go here.
    "group:staff": ["staff-login@example.com"]
  },

  "grants": [
    // The owner's own devices reach each other on every port.
    // This is the grant that keeps Syncthing working between the two boxes.
    { "src": ["group:owner"], "dst": ["*"], "ip": ["*"] },

    // Every other member reaches only devices they themselves own.
    // Never widen this to "dst": ["*"] — invited users land in
    // autogroup:member exactly like the owner does.
    { "src": ["autogroup:member"], "dst": ["autogroup:self"], "ip": ["*"] },

    // Collaborators: the git server over HTTPS. Nothing else, nowhere else.
    { "src": ["group:collab"], "dst": ["forgejo"], "ip": ["tcp:443"] },

    // Guests: everyone who accepted a share link of this machine reaches the
    // model-sharing door (docs/sharing.md) and no other port. Only logins
    // listed in the Sharing panel get an answer; everyone else gets 403.
    { "src": ["autogroup:shared"], "dst": ["forgejo"], "ip": ["tcp:18710"] },

    // Members who also borrow the model.
    { "src": ["group:collab"], "dst": ["forgejo"], "ip": ["tcp:18710"] },
    { "src": ["group:staff"], "dst": ["forgejo"], "ip": ["tcp:18710"] }
  ],

  // An empty ssh block denies Tailscale SSH everywhere. Stated rather than
  // omitted so that an audit of this file finds an answer, not a silence.
  "ssh": []
}
```

Tailscale denies by default, so there is no rule to write for everything that is not listed. The two ways of letting a person in produce different sources, and the policy gives each one job:

- A tailnet user invite makes a member. They take one of the plan's user seats, land in `autogroup:member`, and reach nothing of yours until their login is added to `group:collab` by hand (accepting the invite does not add it). That route is for collaborators, who need the git server.
- A node-share link makes a guest. They stay on their own free tailnet, take no seat, see this one machine, and become `autogroup:shared`, which the policy admits on the door's port 18710 and nowhere else. That route is for everyone who only borrows the model.

So a collaborator is never sent a share link (it would not open the git server to them), and a guest is never invited (it would spend a seat for nothing).

Two notes on what is deliberately absent:

**No tags.** An earlier draft tagged `box1` with `tag:forgejo`. Tagging transfers ownership of a node from the user to the tailnet, which would remove `box1` from the owner's own devices. Then `box1` could no longer open a connection back to `omarchy`, because no grant would name it as a source, and Syncthing needs that return path. Tags suit single-purpose servers; `box1` is a laptop and a git server at once, so a host alias pinned to its Tailscale IP is the right tool. Update the alias if the node is ever deleted and re-added to the tailnet, since that reassigns the IP.

**Port 3000 is not granted.** Collaborators reach 443, and 18710 for the model-sharing door, which answers only friends listed in its Sharing panel. Forgejo's own port is never exposed to the tailnet at all — see 2.2.

#### Adding a guest

1. In the admin console, open **Machines**, find this machine, open its menu and choose **Share**. Send the invitation by email from that dialog, or copy an invite link and send it yourself. A link works once unless you make it reusable, and an unused one expires after 30 days. Treat it like a password.
2. The guest opens the link, signs in to their own Tailscale account (creating a free one there if they have none) and accepts. They can accept from any account, not only the address you mailed.
3. The **Share** dialog now shows the login they accepted with. Add exactly that login to the Sharing panel's guest list (`docs/sharing.md`), with their daily limit. The panel then reads "admitted" beside them once one of their devices is online.

To take the access back, remove them from the Sharing panel (the door refuses their next request) and revoke the share from the same **Share** dialog (their devices can no longer reach the machine at all).

#### Moving an invited guest to a share link

A guest invited as a member before guests moved to share links holds a seat. Tailscale lets only the owner or an admin of a tailnet accept a share, so a member of yours cannot accept one while still a member. The steps below follow from that rule and have not been run here yet; do the first move with the person beside you.

1. Remove them on the **Users** page of the admin console. Their devices leave your tailnet and the seat is free.
2. On their device they sign in to Tailscale again with the same account, which now opens a tailnet of their own.
3. Send them a share link and continue as in "Adding a guest". Their login is unchanged, so their row in the Sharing panel and their usage stay as they were.
4. Take their login out of `group:staff`.

### 1.3 HTTPS and the proxy, on box1

Enable MagicDNS and HTTPS certificates in the admin console under **DNS**, then on `box1`:

```sh
tailscale serve --bg --https=443 localhost:18705
```

`--bg` is required. Without it the proxy configuration does not survive a reboot or a Tailscale restart, and has to be re-entered by hand.

Do not set `--shields-up` on this machine. It blocks all inbound connections from other tailnet devices, which is what `serve` needs to accept.

### 1.4 Verify

On `box1`:

```sh
tailscale funnel status     # must read "tailnet only" — this is the proof that
                            # nothing is published to the public internet
ss -ltnp | grep 18705       # must show 127.0.0.1:18705, never 0.0.0.0
                            # run this OUTSIDE the bash sandbox: a sandboxed ss
                            # has its own netns and reports an empty table
```

From `omarchy`:

```sh
curl -sI https://hai.example.ts.net/     # expect 200 with a valid certificate
```

---

## Part 2 — Forgejo on box1

### 2.1 Version and install method

Use the **LTS release, v15.0.8** (supported to 2027-07-15) rather than current stable v16.0.4 (supported to 2026-10-29). Stable takes a new minor roughly every seven weeks; LTS takes backports only. This machine will not be tended weekly.

Ubuntu ships no official Forgejo package. Install the official binary with a systemd unit rather than Docker: the only route into this box is Tailscale, so Docker's daemon and extra network layer would add attack surface for no benefit at this scale.

```sh
# system user
sudo adduser --system --shell /bin/bash --gecos 'Git Version Control' \
  --group --disabled-password --home /home/git git

# data and config directories
sudo mkdir /var/lib/forgejo
sudo chown git:git /var/lib/forgejo && sudo chmod 750 /var/lib/forgejo
sudo mkdir /etc/forgejo
sudo chown root:git /etc/forgejo && sudo chmod 770 /etc/forgejo

# binary — download the v15.0.8 asset plus its .asc and .sha256 from
# https://codeberg.org/forgejo/forgejo/releases and verify both before this step
sudo cp forgejo-15.0.8-linux-amd64 /usr/local/bin/forgejo
sudo chmod 755 /usr/local/bin/forgejo

# service
sudo wget -O /etc/systemd/system/forgejo.service \
  https://codeberg.org/forgejo/forgejo/raw/branch/forgejo/contrib/systemd/forgejo.service
sudo systemctl daemon-reload
sudo systemctl enable forgejo.service
```

Before starting it, check that nothing on `box1` already holds port 3000 (`ss -ltnp | grep 3000`). The v0.3 prototype in `nexus` claims 3001 and 3002, and 3000 sits next to them. If it is taken, use `18705`, inside the block `RULES.md` already reserves for HAI services, and change `HTTP_PORT` and the `serve` command together.

### 2.2 The configuration

`/etc/forgejo/app.ini`, owned `root:git`, mode `640`.

```ini
[server]
PROTOCOL   = http
DOMAIN     = hai.example.ts.net
ROOT_URL   = https://hai.example.ts.net/
HTTP_ADDR  = 127.0.0.1
HTTP_PORT  = 18705
DISABLE_SSH      = true
START_SSH_SERVER = false
OFFLINE_MODE     = true
LFS_START_SERVER = false
```

Four of those need an explanation, because getting them wrong makes this setup fail quietly rather than loudly.

`PROTOCOL = http` with `ROOT_URL = https://...` is correct, not a contradiction. `tailscale serve` terminates TLS and forwards plain HTTP to localhost, so Forgejo speaks HTTP on the wire. But `ROOT_URL` is what Forgejo uses to build every link, every clone URL and every CSRF check, and it must match exactly what a user types into a browser. Users type `https://` on port 443. A `ROOT_URL` of `http://...:3000/` would produce broken clone URLs and failing CSRF validation from the first page load.

`HTTP_ADDR = 127.0.0.1` rather than the Tailscale IP. Binding to the Tailscale address would make Forgejo directly reachable on port 3000 by anyone on the tailnet. The access policy in 1.2 already denies that, but a bind to localhost means the policy is not the only thing standing in the way. The proxy runs on the same machine, so localhost is all it needs.

`DISABLE_SSH = true` follows from the access policy, not from preference. The policy grants collaborators `tcp:443` and the model door's `tcp:18710`, so port 22 is unreachable for them regardless of what Forgejo offers. Advertising SSH clone URLs would hand people a protocol that cannot work. Everyone authenticates over HTTPS with a personal access token as the password.

`OFFLINE_MODE = true` stops Forgejo fetching anything from a CDN or an avatar service. No request leaves the box to render a page.

```ini
[database]
DB_TYPE = sqlite3
```

SQLite is a supported production backend for Forgejo and defaults to WAL mode. At five users and under a hundred megabytes of git data, PostgreSQL would be a second service to patch and back up, for no measurable benefit. Reconsider if Actions is ever turned on, since CI means heavier concurrent writes.

```ini
[security]
INSTALL_LOCK       = true
SECRET_KEY_URI     = file:/etc/forgejo/secret_key
INTERNAL_TOKEN_URI = file:/etc/forgejo/internal_token
PASSWORD_HASH_ALGO = pbkdf2
MIN_PASSWORD_LENGTH = 12
PASSWORD_COMPLEXITY = lower,upper,digit,spec
DISABLE_GIT_HOOKS   = true
DISABLE_WEBHOOKS    = true
ONLY_ALLOW_PUSH_IF_GITEA_ENVIRONMENT_SET = true
IMPORT_LOCAL_PATHS  = false
GLOBAL_TWO_FACTOR_REQUIREMENT = all
```

Generate the two secrets rather than inventing them:

```sh
sudo -u git forgejo generate secret SECRET_KEY     > /etc/forgejo/secret_key
sudo -u git forgejo generate secret INTERNAL_TOKEN > /etc/forgejo/internal_token
sudo chmod 600 /etc/forgejo/secret_key /etc/forgejo/internal_token
sudo chown git:git /etc/forgejo/secret_key /etc/forgejo/internal_token
```

`INSTALL_LOCK = true` closes the web installation wizard. An open installer on a reachable Forgejo lets whoever finds it take over the instance completely.

`DISABLE_GIT_HOOKS = true` blocks custom server-side git hooks. They run arbitrary code as the `git` user and can write directly to Forgejo's own database, including granting administrator rights.

`GLOBAL_TWO_FACTOR_REQUIREMENT = all` forces every account to enrol TOTP or a WebAuthn key at next sign-in. **Save the recovery codes somewhere outside this machine when you enrol.** No SMTP relay is configured, so there is no email-based account recovery path: a lost second factor means repairing the database by hand.

The entire `REVERSE_PROXY_*` block stays unset, and `ENABLE_REVERSE_PROXY_AUTHENTICATION` stays off. That feature treats an `X-WEBAUTH-USER` header as proof of identity, with no signature and no shared secret. It is safe only when a proxy is the single network path in and overwrites that header on every request. Otherwise anyone able to reach Forgejo directly could set the header themselves and log in as any user.

```ini
[service]
DISABLE_REGISTRATION              = true
REQUIRE_SIGNIN_VIEW               = true
DEFAULT_KEEP_EMAIL_PRIVATE        = true
DEFAULT_ALLOW_CREATE_ORGANIZATION = false
ENABLE_NOTIFY_MAIL                = false
DEFAULT_USER_VISIBILITY           = private
DEFAULT_ORG_VISIBILITY            = private

[repository]
ENABLE_PUSH_CREATE_USER = false
ENABLE_PUSH_CREATE_ORG  = false

[picture]
DISABLE_GRAVATAR        = true
ENABLE_FEDERATED_AVATAR = false

[log]
MODE  = console
LEVEL = Info
LOGGER_ROUTER_MODE =
LOGGER_ACCESS_MODE = access
ACCESS_LOG_TEMPLATE = {{.Ctx.RemoteHost}} {{.Identity}} tailnet={{.Ctx.Req.Header.Get "Tailscale-User-Login"}} {{.Start.Format "[2006-01-02 15:04:05 -0700]"}} "{{.Ctx.Req.Method}} {{.Ctx.Req.URL.RequestURI}}" {{.ResponseWriter.Status}} {{.ResponseWriter.Size}} "{{.Ctx.Req.UserAgent}}"

[log.access]
MODE      = file
FILE_NAME = access.log
FLAGS     = none
MAX_DAYS  = 90

[metrics]
ENABLED = false
```

An empty `LOGGER_ROUTER_MODE` silences the router logger, which writes every request to the journal with no user attached. (The key often quoted for this, `DISABLE_ROUTER_LOG`, does not exist in current Forgejo; it is a Gitea-era name.) The access logger replaces it with one line per request in `$WORK_PATH/log/access.log`, rotated daily and kept 90 days. Each line names the client's tailnet IP (`tailscale serve` sends `X-Forwarded-For` from loopback, which Forgejo trusts by default), the Forgejo user, and the tailnet login that `tailscale serve` attaches. Everything else still goes to the journal: `journalctl --user -u forgejo`.

Git traffic is recognisable by its path: `info/refs?service=git-upload-pack` followed by `POST .../git-upload-pack` is a clone or fetch, and `POST .../git-receive-pack` is a push. A `401` with user `-` right before a `200` is git's normal unauthenticated first try, not a failed login. To see who touched a repository: `grep -E 'git-(upload|receive)-pack' ~/.local/share/forgejo/log/access.log`.

### 2.3 Switching off what is not used

```ini
[packages]
ENABLED = false

[actions]
ENABLED = false

[mirror]
ENABLED = false

[oauth2]
ENABLED = false

[federation]
ENABLED = false

[api]
ENABLE_SWAGGER = false

[migrations]
ALLOW_LOCALNETWORKS = false

[webhook]
ALLOWED_HOST_LIST = loopback
```

`[actions] ENABLED` defaults to **true** in current Forgejo. It is the one entry on this list that is on unless switched off, and the one most worth switching off while there is no CI, because it is the path by which pushed repository content becomes executed code.

`[migrations] ALLOW_LOCALNETWORKS = false` matters more than it looks. Repo import fetches a URL that the _server_ resolves, which makes it a server-side-request-forgery primitive: a user could otherwise ask Forgejo to fetch an address on the tailnet or the local network and report what came back. A residual remains: `ALLOWED_DOMAINS` is blank, which permits any public domain as an import source. That is acceptable here because every account is created by hand for someone trusted. It is the loosest setting in this file and worth revisiting if the user list ever grows.

---

## Part 3 — Accounts

### 3.1 The admin

```sh
sudo -u git forgejo migrate --config /etc/forgejo/app.ini

sudo -u git forgejo admin user create \
  --config /etc/forgejo/app.ini \
  --username alexandre \
  --email <your-address> \
  --random-password \
  --must-change-password=false \
  --admin
```

The generated password is printed once. Store it before the terminal scrolls.

Forgejo has no scoped administrator role: `is_admin` is a single global bit, site administrator or not. The way to limit blast radius is therefore to keep this flag on exactly one account and express everything else through teams.

### 3.2 The other people

With registration disabled there is no self-service signup or email invite — the administrator creates each account directly:

```sh
sudo -u git forgejo admin user create --config /etc/forgejo/app.ini \
  --username <name> --email <email> --random-password --must-change-password
```

Hand the generated password over out of band, once. They change it on first login and enrol a second factor at the same time.

On the as-built box, one command does this and the team step below (it is removed at the move to GitHub): `python3 machine/scripts/forgejo_add_collaborator.py <name> <email> [--write]` (run it outside any sandbox, since it reaches Forgejo on localhost and its database). It creates a restricted account with a random 24-character password that must be changed at first login, adds it to the `collaborators` team (read access over every repository, present and future), with `--write` also gives write on `hai/hai-os`, checks the permission Forgejo reports there, and prints the password once. It works through an admin token the Forgejo CLI mints for that run and deletes afterwards, because the token git pushes with has no organization scope. Write on the other repositories a box syncs, and the person's Tailscale login in `group:collab`, are still separate steps.

The web interface does the same: Site administration, then User accounts, then Create user account, with "must change password" ticked, followed by adding the person to the team.

#### Adding someone, start to finish

A second collaborator hit five walls in one evening, none a fault in the setup. Check them in this order:

1. **Their Tailscale login is in `group:collab`.** They had joined as a full tailnet member, so the site simply hung for them. Edit the access policy in the admin console, then check the change is live on this box rather than trusting the console: run `tailscale debug netmap` (outside the sandbox), find the `PacketFilter` rule whose destination is `100.64.0.1/32` port 443, and look for their device's IP among its sources.
2. **Their Forgejo account exists:** `forgejo_add_collaborator.py`, above. If they will run a box, give write straight away on `hai/hai-os` and on every repository a box syncs (EvolveJarvis, hai-context, hai-surface, hai-senses, hai-voice, hai-texting, and the addons hai-hands and hai-research): the sync pushes that box's commits back, and a read-only account fails there. Write on any of these lets them push code that every box, yours included, pulls and runs on the next sync tick. Write on `hai-memoryfield` is a separate choice: anyone who can push there has their pages read like yours on every box (D.52).
3. **This box stays awake while they work.** On battery it suspends after 30 minutes idle (PowerDevil, `[Battery] AutoSuspendIdleTimeoutSec=1800`), and to them that is a timeout with no explanation. Keep it plugged in for an onboarding session.
4. **They sign in in a browser first** and change the password; until then every clone is a 403.
5. **They clone with a token, and on Windows tell Git Credential Manager not to use OAuth.** `[oauth2] ENABLED = false` (Part 2.3) makes its sign-in page answer a bare `Forbidden`. The client-side fix is in the tutorial; turning OAuth on server-wide was considered and not done, since it makes Forgejo an OAuth provider for the whole tailnet to fix one client.

The newcomer's half of this, including a Linux machine that cannot resolve `*.ts.net` names and why they see machines they cannot reach, is in [the tutorial](../tutorials/first-box.md#if-the-repositories-are-hosted-on-someone-elses-machine). Point them there before the first attempt, not after it.

The first collaborator's account also holds direct write access on `hai/hai-os`, on top of the team's read access to the other repositories. The owner wants it that way; the "Read, not write" record under "As built" describes how the account started.

### 3.3 Org and team

Create one organisation (`hai`) and add the nine repositories to it. The automatic **Owners** team has full administrative access to every repository — keep it to yourself alone.

Create one further team, `devs`, and set its permissions per unit:

| Unit          | Access    |
| ------------- | --------- |
| Code          | Write     |
| Issues        | Write     |
| Pull Requests | Write     |
| Releases      | Read      |
| Wiki          | Write     |
| Packages      | No access |
| Actions       | No access |

Add the collaborators to `devs` and add the repositories they should see. A repository that should stay private to you is never added to the team. Do not give the team Admin-level access instead: that grants every unit at once and disables the per-unit control above.

For anything automated that only needs to clone one repository (a backup job, a build machine), use a per-repository **deploy key** rather than a personal access token. A token carries everything its owner can reach; a deploy key carries one repository, read-only unless explicitly granted write.

---

## Part 4 — Moving the nine repositories

The repositories are `hai-os` itself plus the eight that live inside it with their own histories: `EvolveJarvis`, `hai-context`, `hai-hands`, `hai-research`, `hai-senses`, `hai-surface`, `hai-texting`, `hai-voice`.

The whole tree is 7.6 GB on disk, but that is virtual environments and model weights. The git content is about 85 MB, and 81 MB of that is the EvolveJarvis fork's history. Forgejo carries all of it comfortably.

`ENABLE_PUSH_CREATE_*` is off, so each repository is created deliberately first — through the web interface, or with the admin's token against the API. Then, from `omarchy`:

```sh
cd ~/.local/share/hai/root
for r in . EvolveJarvis hai-context hai-hands hai-research \
         hai-senses hai-surface hai-texting hai-voice; do
  name=$([ "$r" = "." ] && echo hai-os || echo "$r")
  git -C "$r" remote add forgejo \
    "https://hai.example.ts.net/hai/$name.git"
  git -C "$r" push forgejo --all && git -C "$r" push forgejo --tags
done
```

Authentication is the personal access token as the password, scoped to `repository` read/write — not `all`.

`EvolveJarvis` already has two remotes (`origin` pointing at the upstream OpenJarvis project, `upstream` likewise). Adding `forgejo` as a third is fine and changes nothing about the existing ones.

---

## Part 5 — What Syncthing still carries

Forgejo replaces only the tracked contents of one of the nine Syncthing folders. "Move to git" sounds like it retires Syncthing; it does not.

| Syncthing folder | After Forgejo |
| --- | --- |
| `hai-os` | Tracked files move to git. The folder itself still syncs everything git ignores. |
| `models` | Stays. Model weights do not belong in git. |
| `dot-claude`, `dot-levain`, `dot-openjarvis`, `dot-config-nvim` | Stay. Not git repositories. |
| `HAI`, `conductor` | Stay. |
| `dot-omp` | Stays. It carries omp's session transcripts and nothing else, so a coding tab can be resumed on either box. |

Inside the `hai-os` tree specifically, git will not carry: every `.venv` (rebuilt per machine, and the bulk of the 7.6 GB), the whisper and llama model files, `local.env` and every other `*.env`, `.hai-shared/`, the generated `.codegraph/` index, and `EvolveJarvis`'s `PATCHES.md` and `PROGRESS.md` — which are gitignored there and exist on both machines only because Syncthing carries them.

So Syncthing goes from nine folders to nine folders carrying less. Retiring it entirely is a separate piece of work and a separate decision: model weights would move to a periodic `rsync` over the tailnet, `~/.claude` would need to become its own repository, and virtual environments would no longer be synced and would be rebuilt on each machine.

Two of those folders sync only a sliver of the directory they point at, through a `.stignore` that is a fail-closed allowlist: a few `!` patterns, then `**`. `dot-openjarvis` carries `config.toml` and its backups; `dot-omp` carries `agent/sessions/` and `profiles/*/agent/sessions/`. Everything else in those directories is excluded: omp's credential vault (`config.yml`, `agent.db`), every live SQLite database and its `-wal`, and anything those programs add in future until someone lists it on purpose. The order matters. Syncthing stops at the first matching pattern and only descends into an ignored directory when a negation above it forces the traversal, so a `**` placed first would sync nothing at all.

**A `.stignore` is not itself synced.** Each box needs its own copy, and a box that accepts the `dot-omp` folder offer without one will send its whole `~/.omp`, credential vault included, to the other machine. The file to copy is kept in this repository, which does sync:

```bash
cp ~/.local/share/hai/root/machine/boot/omp.stignore ~/.omp/.stignore
```

Do that _before_ accepting the folder in the Syncthing GUI. Afterwards, check that the allowlist held: `syncthing cli debug file dot-omp config.yml` should report an empty record with `size` 0, while a real transcript under `agent/sessions/` reports its true size.

### Pinning Syncthing to the tailnet

This is independent of Forgejo and worth doing regardless. Syncthing is currently configured with `listenAddress = default`, global announce on, relaying on and NAT traversal on. So the two machines find each other through Syncthing's public discovery servers, may move data through third-party relay servers, and have opened a port on the router by UPnP. The traffic is encrypted and device-authenticated throughout, so this exposes metadata and depends on other people's infrastructure, but is not a hole. It is still the loosest part of the current setup.

On both machines, in the web interface at `http://127.0.0.1:8384`:

| Setting | On omarchy | On box1 |
| --- | --- | --- |
| Listen address | `tcp://100.64.0.2:22000` | `tcp://100.64.0.1:22000` |
| Other device's address | `tcp://100.64.0.1:22000` | `tcp://100.64.0.2:22000` |
| Global discovery | off | off |
| Local discovery | off | off |
| Relaying | off | off |
| NAT traversal | off | off |

**Do this in two passes.** First set only the static device addresses on both machines and confirm the two still connect. Only then switch off discovery, relaying and NAT traversal. Changing everything at once, on one machine, while the other is offline, removes every fallback path the two have for finding each other, and the repair has to happen by hand on both.

The trade being accepted: Syncthing then requires Tailscale to be up on both ends. Two machines on the same physical network with no tailnet will no longer sync.

#### What was actually done, 2026-09-18

Measuring the live connection before changing it showed that the two machines were not talking over the tailnet at all. They were connected directly over a public IPv6 address on the same home network, flagged `isLocal`, found by local discovery. Nothing was relayed and nothing needed the tailnet, because the machines were side by side.

Local discovery is therefore the path actually carrying the sync, so it was left **on**, against the table above. It is a broadcast on the local network; it reaches no third party and leaks nothing off the wire. The table's "off" was written for two machines that are always apart.

On box1, four settings were changed and one deliberately was not:

```sh
syncthing cli config options global-ann-enabled set false
syncthing cli config options relays-enabled     set false
syncthing cli config options natenabled         set false
syncthing cli config options uraccepted         set -- -1
```

`syncthing cli` reads the instance's own API key, so none of this needs a secret on the command line. No restart is required (`syncthing cli show config-status` reported `requiresRestart: false`), and the connection to omarchy stayed up through all four.

`listenAddresses` was left alone, still `default`. Narrowing it to the Tailscale address would drop the local-network path that is doing the work, and it buys nothing once relaying is off: `relays-enabled false` already stops this machine from listening on or dialling through a relay. The only reason to narrow it would be to stop listening on the LAN, which is not the threat here.

Both fallbacks were then checked rather than assumed. The static Tailscale address is in omarchy's device entry (`['dynamic', 'tcp://100.64.0.2:22000']`), and a connection to `100.64.0.2:22000` over the tailnet succeeds, so if the two machines are ever apart, box1 can still reach omarchy without any discovery server. That also confirms the access policy from Part 1 is live and still grants an owner's devices every port to each other.

**omarchy's half is not done.** It still announces globally, still allows relaying and NAT traversal, still has usage reporting on, and does not have box1's static address. Until both sides carry the other's address, the two are one network change away from needing a repair by hand. On omarchy:

```sh
syncthing cli config options global-ann-enabled set false
syncthing cli config options relays-enabled     set false
syncthing cli config options natenabled         set false
syncthing cli config options uraccepted         set -- -1
syncthing cli config devices AAAAAAA-BBBBBBB-CCCCCCC-DDDDDDD-EEEEEEE-FFFFFFF-GGGGGGG-HHHHHHH \
  addresses add tcp://100.64.0.1:22000
```

Run `syncthing cli show connections` afterwards and confirm box1 is still `connected: true` before walking away from it.

---

## Part 6 — Backups

```sh
sudo -u git forgejo dump --config /etc/forgejo/app.ini \
  -f /var/backups/forgejo/forgejo-$(date +%F).zip --skip-log
```

The dump contains the database, the git repositories, LFS data, attachments, avatars and the custom directory. It does **not** contain `app.ini`, nor the `secret_key` and `internal_token` files. Back those up separately: losing `SECRET_KEY` makes stored two-factor secrets unrecoverable, and a dump without it will not restore into a working instance.

As a cron entry for the `git` user:

```
0 3 * * * forgejo dump -c /etc/forgejo/app.ini -f /var/backups/forgejo/forgejo-$(date +\%F).zip --skip-log
```

A dump that has never been restored is a hypothesis. Restore one into a throwaway directory once, before trusting the schedule.

---

## As built, 2026-09-17

This section records what is actually on the machine where it differs from the recipe above. The recipe is kept as written because it suits a machine where you have root; four things changed in practice.

**The install is user-level, with no root anywhere.** No `sudo` was used, so there is no `git` system user and nothing under `/etc`. Everything runs as the owner's own user through `systemctl --user`, which survives logout because `Linger=yes` is already set on the account.

| Recipe path | Actually |
| --- | --- |
| `/usr/local/bin/forgejo` | `~/.local/bin/forgejo` |
| `/etc/forgejo/app.ini` | `~/.config/forgejo/app.ini` (mode 600) |
| `/etc/forgejo/secret_key`, `internal_token` | same names under `~/.config/forgejo/` (mode 600) |
| `/var/lib/forgejo` | `~/.local/share/forgejo/` |
| `/etc/systemd/system/forgejo.service` | `~/.config/systemd/user/forgejo.service` |
| `sudo -u git forgejo …` | `forgejo -c ~/.config/forgejo/app.ini …` |

**The port is 18705, not 3000.** Port 3000 on this machine is held by `cyberspace/dashboard/server.js`. `RULES.md` reserves `18700`–`18705` for HAI services and `18705` was free, which is the fallback section 2.1 already names.

**The node is named `hai`.** Renamed with `tailscale set --hostname=hai` before any certificate was issued, so no earlier name reached a transparency log. `ROOT_URL` is `https://hai.example.ts.net/`.

**The binary's GPG signature is verified.** The install run could only check the SHA256, and a checksum fetched from the same host as the binary proves the download was not corrupted without proving who built it. The signature was checked on 2026-09-18:

```sh
gpg --keyserver keys.openpgp.org --recv-keys EB114F5E6C0DC2BCDD183550A4B61A2DC5923710
gpg --verify forgejo-15.0.8-linux-amd64.asc forgejo-15.0.8-linux-amd64
```

`gpg: Good signature from "Forgejo <contact@forgejo.org>"`, and the primary key fingerprint it reports matches the one published on <https://forgejo.org/download/>. The fingerprint match is what matters, since anyone can upload a key to a keyserver under any name. The installed `~/.local/bin/forgejo` was then compared to the signed file by SHA256 and is byte-identical, so the verification covers the binary that actually runs.

Verified on the machine after install: the service is `active`, it listens on `127.0.0.1:18705` and not `0.0.0.0`, `curl` returns 200, and the journal has no error or warning lines.

### Second pass, 2026-09-18

The instance is serving. What changed from the recipe on this pass:

**Two-factor authentication is not enforced yet.** `GLOBAL_TWO_FACTOR_REQUIREMENT` was set to `all` during the install. That setting refuses every API request from an account that has not enrolled a TOTP device, including requests made with a valid token, so nothing could be created through the API until it was relaxed. It is `none` for now. Turning it back on is a one-line edit followed by a service restart, and should happen before anyone other than the owner has an account:

```ini
GLOBAL_TWO_FACTOR_REQUIREMENT = all
```

Enrol the owner's own device in the web interface first, or the same lock applies to him.

With a second person holding an account, `GLOBAL_TWO_FACTOR_REQUIREMENT` is no longer a formality: it is what keeps a stolen password from being enough.

**A certificate has to be requested once for a renamed node.** After the rename to `hai`, `tailscale serve` answered TLS handshakes with `tlsv1 alert internal error` because no certificate existed for the new name. One `tailscale cert hai.example.ts.net` fixed it permanently. That command also writes a copy of the certificate and its private key into the working directory; delete both, since the proxy keeps its own copy.

**Both services share port 443 by name, not by number.** Forgejo is published at `https://hai.example.ts.net/` and the hyperscope development server moved to `https://hai.example.ts.net:8443/`. A `serve` entry created under the old machine name still appears in `tailscale serve status` pointing at `my-laptop`. That name no longer resolves, so the entry is inert but untidy, and only `tailscale serve reset` clears it, which would remove the two working entries as well.

**The nine repositories are pushed.** They live in a private organisation called `hai`, and every one of them was verified afterwards by comparing the commit at `main` on the server against the local one. The eight sidecars are directories inside the `hai-os` checkout, not siblings of it, which is worth knowing before copying the push loop below.

**The first collaborator is set up.** The account is the collaborator's own, and its tailnet login (`<login>@github`) is the string `group:collab` needs.

Three things were chosen for that account, each of which can be widened later:

_Restricted._ A restricted user sees only what they are explicitly given and nothing else on the instance — no other user's profile, no repository outside their teams. On an instance whose whole purpose is one shared org, that costs nothing.

_Read, not write._ The team `collaborators` has `permission: read` over `repo.code`, `repo.issues`, `repo.pulls` and `repo.releases`, with `includes_all_repositories: true` so a tenth repository is covered the day it exists, and `can_create_org_repo: false`. Read is what lets someone clone the composition and build a box, which is what this instance was set up for. Contributing needs `write`, which is one field on the team.

_Forced password change._ The account was created with a random 24-character password and `--must-change-password`. Note what that implies: **until the password is changed in the web interface, the account cannot do anything at all** — an API call returns 403 `You must change your password`, and a clone fails the same way. The first step for a new collaborator is a browser, not a terminal.

The permission was verified from the server's own model rather than from the team settings that produced it: `/api/v1/repos/hai/<repo>/collaborators/<login>/permission` answers `read` with `is_admin: false` and `restricted: true` on every repository checked.

**Backups run daily and were proved by restoring one.** A daily command job in the Background panel (`forgejo-backup`, added on the server box with **Add a job**) runs `forgejo dump` once a day into `~/.local/state/forgejo-backups/`, keeping the last seven archives and deleting older ones. One archive was about 79 MB compressed at first and 270 MB by 2026-11-15.

The archive is not a database file — it holds `forgejo-db.sql`, the `app.ini`, the uploaded data and a bare copy of every repository. That was checked rather than assumed: the first archive was extracted, all nine repositories were present, cloning `hai-os.git` out of it produced the current commit, and `git fsck` on the result reported nothing.

An archive contains the configuration, the password hashes and every access token, so it is written mode 600 and belongs nowhere that syncs to another machine. Extract one only somewhere private, and delete the extraction afterwards.

**Pushing from this machine uses git's credential store.** A scoped access token (`write:organization`, `write:repository`, `write:user`) sits in `~/.git-credentials` at mode 600, and `credential.helper=store` is set globally. Revoking it is a matter of deleting the line and deleting the token in the web interface under **Settings → Applications**.

---

## Open questions this file does not answer

**The git server is a laptop.** `box1` was offline for a day at the time of writing. Collaborators can only fetch while it is awake and on the tailnet, and that will be the first complaint. Either stop it suspending (disable suspend-on-lid, `systemd-inhibit`) or move Forgejo to something always on. Nothing else in this document fixes that.

**Port 443 is contested on both machines.** Each box carries a `tailscale serve` entry proxying 443 to `127.0.0.1:8471` — that is `hyperscope`'s dev server (`hyperscope/serve.sh`, `.conductor-check`), published to the tailnet on purpose, not leftover junk. Renaming this node to `hai` orphaned its entry here, since a serve entry is keyed to the DNS name it was created under. Forgejo needs the same slot. Resolving it means one of the two moves to another HTTPS port (`tailscale serve --bg --https=8443 localhost:8471`), which gives that service a new origin and so a cold service-worker cache.

**Seat count.** Adding collaborators as tailnet users consumes user seats, which the free Personal plan limits. Check the **Users** page in the admin console before assuming four invitations will land. Node sharing has no such cost and scopes a person to a single machine automatically. It is the route for guests who only borrow the model (Part 1.2, "Adding a guest"); collaborators are still invited, because they need the git server and a share link no longer opens it.

## Technical details

**Intro.** The recipe was run on one box on 2026-09-17 and 2026-09-18, and its facts were checked against live Tailscale and Forgejo documentation on 2026-09-17 (the version numbers and config keys are from that date).

**The two machines.** The `box1` node was renamed from `my-laptop` to `hai` (on 2026-09-17).

**Moving an invited guest to a share link.** Guests moved to share links on 2026-11-10; the same date applies to "Adding a guest" and to the seat count under "Open questions this file does not answer" (node sharing has been the route for guests who only borrow the model since 2026-11-10).

**Adding someone, start to finish.** The second collaborator hit the five walls (2026-10-23). As of 2026-10-23, the first collaborator's account also holds direct write access on `hai/hai-os`.

**Part 5 — What Syncthing still carries.** The `dot-omp` folder was added (2026-09-17).
