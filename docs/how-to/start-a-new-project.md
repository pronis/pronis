# Start a new project with Pronis

This guide shows how to build something new with Pronis's engineering rules and your local models, without working inside Pronis itself. It assumes a box that already runs.

## Decide where it lives

- **It adds something to Pronis** (a panel, a tool the assistant uses, a job): build an addon. It gets its own repository with an `addon.toml`; [Writing an addon](../addons.md) covers the rest.
- **It is useful without Pronis**: build a standalone project in a folder of its own, outside the Pronis checkout. The steps below are for this case. An addon can follow steps 1 to 3 as well; write its `addon.toml` first, because that file is how the coding lane knows to apply the rules for Pronis too.

## 1. Check that it does not exist yet

Search GitHub, the web and your own repositories before you write anything. Then write a short `WHY.md`: the problem, who has it, what finished looks like, and the closest thing you found. If you use the `batman` plugin for Claude Code, its `batman-new` skill does both.

## 2. Create the folder

```sh
mkdir ~/my-project && cd ~/my-project && git init
```

Start your agents in this folder. An agent started in the Pronis checkout also loads the rules for working on Pronis (its restarts, its releases, other people's boxes), which a separate project does not need.

## 3. Bring in the engineering rules

Put this line in the project's `CLAUDE.md`, and the project's own rules under it:

```
@~/.local/share/pronis/root/machine/alignment/ENGINEERING.md
```

The first time you start Claude Code there, it asks whether to allow an import from outside the folder. Allow it: if you decline, the rules are left out and nothing says so later. Run `/context` to check; `ENGINEERING.md` is listed under the memory files.

The sections of that file ending in "in this system" are for Pronis, its sidecars and its addons, and the file tells an agent building anything else to skip them. An agent that does not follow `@` imports needs to be told to read the file. Someone without a Pronis box has no such file, so copy the general sections into the project if you share it.

## 4. Choose who writes the code

- **An agent you watch:** open a tab in the project's folder from the cockpit's [terminal](../terminal.md), with Claude Code or with the local model.
- **The coding lane:** a strong model plans, a cheaper or local one does each task, and every task is checked and judged. Give it the folder as `--cwd`; [The coding lane](../coding-lane.md) has the command. It works on a branch of its own, accepts a repository with no commit yet, and gives its agents the rules without step 3 (the general ones, plus those for Pronis if the folder holds an `addon.toml`).

Local models do best on small tasks with a test written first. So far none has built a whole graphics program from an empty folder ([what was tried](../research/2026-12-02-pbr-greenfield-harnesses.md)), so let a strong model plan the first version and review it.

## 5. Let the project call the local models

Skip this step if only your agents use a model and the program itself does not.

**The token opens more than the models.** Pronis has no token limited to models yet. Any valid token can also search your stored conversations through context and read its cloud spending record, and the engine, the cockpit and senses accept it too once they have restarted. Through the engine it can approve an ordinary permission prompt raised by another agent, and may reach the paid cloud models that context refuses it. Make one only for a program you trust as much as Pronis itself, which runs on this box under your own account. Never put it in a container, on another machine, or in anything you share.

Every caller has its own token, and the file's name is the caller's name. Make one for the project:

```sh
(umask 077; python3 -c 'import secrets, sys; sys.stdout.write(secrets.token_hex(32))' > ~/.config/pronis/tokens/my-project)
```

context reads the tokens when it starts, so restart it once, at a moment when no chat or coding run is using a model:

```sh
systemctl --user restart pronis-context.service
```

The project then talks to an OpenAI-compatible API at `http://127.0.0.1:18701/v1`, with the content of that file as its API key. Read the file when the program runs, and never copy the token into the repository. To check it:

```sh
python3 - <<'PY'
import json, pathlib, urllib.request
token = (pathlib.Path.home() / ".config/pronis/tokens/my-project").read_text().strip()
request = urllib.request.Request("http://127.0.0.1:18701/v1/models", headers={"Authorization": f"Bearer {token}"})
print([model["id"] for model in json.load(urllib.request.urlopen(request, timeout=30))["data"]])
PY
```

It prints `any-local` and the models this computer runs itself; add `?shared=boxes` to the address for those on an AI box plugged into it. The request waits while a model is busy, so a timeout here can mean only that. `401` means context has not been restarted since you made the token.

- Ask for the model `any-local` to get whichever local model is available, instead of naming one that another box may not have.
- The project's calls count as background work: they wait while you are using the model. Give the client a timeout of several minutes, and when a call answers `502` or `503` (no model is reachable, or the box is busy), wait a minute and try again.
- Do not ask for a cloud model. The ones Pronis passes through answer `403` to this token; any other name may be answered by a local model instead, with no error to tell you.

To take the access away, delete the token file and restart context, then the engine, the cockpit and senses (`pronis-gateway.service`, `pronis-surface.service`, `pronis-senses.service`) if they have restarted since you made it.
