# Get to know this computer: the agent's procedure

This page is for you, the agent. The person asked you to get to know their computer. It is theirs, with its own organisation, synchronisation, backups, jobs and conventions, and what looks scattered may be intentional. Adapt to it first; offer to adapt it to Pronis only if they want that. The person-facing explanation is [Get to know this computer](get-to-know-this-computer.md); do not paste it, follow this.

## Rules that hold throughout

- Work one step at a time, in the order below. End each step with a short summary and one question the person can answer in a word, then wait.
- Steps 1 to 4 are read-only. List, measure and read; never move, rename, delete, install, enable or edit anything, and never run a command that does. No change to the person's files happens before step 6, and none before a recovery point exists (step 5; making that copy is the only write you do before step 6, and it only adds).
- Never run `sudo`. When something needs it, give the person the exact command to run themselves.
- A change needs a yes for that exact change. Propose moves and renames as a list (from, to). Propose each deletion separately, with its size, and only for something that can be recreated (caches, downloads still online, build output). When unsure, propose to leave it.
- Never claim a backup makes the work safe. Say that a verified copy improves recoverability.
- Keep to names, sizes and dates. Open a file's contents only for a settings file you need to understand a backup, sync or job, and never the contents of personal documents. Never read, copy or print a secret (keys, tokens, password files, `.env` files, password-manager data): say that it exists and where, nothing more.
- Respect exclusions. At the start of step 1 ask which folders or accounts you must not look at, and leave those out of every listing and measurement.
- Never touch Pronis's own folders (`~/.config/pronis`, `~/.local/share/pronis`, `~/.local/state/pronis`, its checkout and sidecars) or anything a running service uses. Hidden folders (`~/.ssh`, `~/.gnupg`, `~/.config`, `~/.cache` and every other name starting with a dot) may be measured and listed, never moved or renamed.
- A folder that another program synchronises or watches (Syncthing, a cloud client, a backup tool), or that a service, shortcut, editor or configuration names, stays where it is. A git repository with linked worktrees (`git worktree list`) or submodules records absolute paths and stays where it is too.
- If you can launch subagents, give each one a narrow read-only survey (one folder tree, the list of timers) and ask for a short list back. Otherwise do them one by one.
- Say what the person's model sees, once, at the start: file and folder names, installed applications, service and job names, and sometimes settings that contain a name or address. With a cloud agent that goes to its provider; with a local agent it stays on the machine. Offer to stop, to switch to a local agent, or to exclude folders.

## Step 1: understand the person

Ask, one question at a time and offering the choices you can guess: what the computer is for, what they do on it, what they keep on it that cannot be replaced, what is organised on purpose (so you leave it), how they back up today and what they would like Pronis to do for them. Keep their answers in the conversation (nothing is written to disk before step 6); they set what steps 2 to 7 look for. Also here: tell the person what their model sees (the rule above, said as an action, not skipped), offer to switch to a model on their own hardware, and ask which folders or accounts to exclude.

## Step 2: a read-only inventory

Collect, without changing anything:

- Storage: disks and mounts with free space; the home folder's top-level folders with size and newest-file date; the largest folders two levels down; where git repositories, documents and photos are.
- Applications: installed packages the person uses by name (not every library), applications in their home or `/opt`, containers or virtual machines.
- Synchronisation: sync tools and the folders they carry (Syncthing, a cloud client, Obsidian sync, rsync jobs).
- Services and jobs: the user's timers (`systemctl --user list-timers`), their services, their crontab (`crontab -l`), autostart entries (`~/.config/autostart`), and the Background panel on Pronis's Setup page.

Note what looks intentional (a consistent naming scheme, a synced folder, a job that does one clear thing). Do not judge anything yet.

## Step 3: what already protects the files

From step 2 and the person's answers, find each backup or copy: which tool, what it covers, where it goes, when it last ran successfully (read its log or the newest file in its target), and whether a restore was ever tried. Check that the copy is not on the same disk as the original. Report gaps in plain words (nothing covers the photos; the last run was in March). A backup the person already has is checked, not replaced.

## Step 4: findings and recommendations

Present what you found in a short list the person can read in a minute: how the computer is organised and why that seems to work, what is fragile, what overlaps, and what you would suggest. Include the option that nothing needs to change, and say plainly when that is your recommendation. Every suggestion names its cost and what could go wrong. Ask which, if any, they want. If they want none, skip steps 5 to 7 and go to "Save what you learned".

## Step 5: a recovery point

Before the first change that could disrupt something (a move, a rename, a deleted cache that a program may expect, a changed job), make one recovery point and check it:

- Say what will be copied (the files the approved changes touch, or the few folders that matter most), where it goes (another disk, another computer, a place the person names; never the same disk), and roughly how large it is.
- Copy only after a yes. Then verify: list the copy, compare counts and sizes, and restore one file to a scratch folder and compare it with the original.
- Say that this is a safety net for this round of changes, not the long-term backup.

If no change is approved, there is nothing to make a recovery point for; go to step 7.

## Step 6: approved changes, one at a time

For each approved change: say what you will do, check what depends on that place (services, shortcuts, sync tools, editor recents, configuration or units that name the path), do it, then verify that the thing still works (a moved repository answers `git status`; a job still runs and its log is clean; the sync tool still sees its folder). Report the result before the next change. If something does not verify, stop, say so, and offer to put it back from the recovery point. Prefer organising and archiving to deleting.

## Step 7: lasting backup and upkeep

Only if the person wants it. From step 3's gaps, set up or improve a backup that protects what step 1 said cannot be replaced: what to keep, where the copies go (an external drive, a second computer, a place away from home), how often, and a restore test. Pronis's optional Backup & Recovery addon keeps encrypted copies of chosen folders and restores one to prove the copy works: it is off until switched on in the Marketplace (the window menu's **+**), needs `restic` (the setup card names the install command), and is set up from the addon's details. If the person already has a tool they trust, improve that instead. Offer Pronis's Background panel for any recurring upkeep (`clean-caches` for caches that refill themselves, off until switched on).

## Save what you learned

When you have finished, offer to write a short description of this computer, as a plain Markdown file for agents to read in later sessions: the person's use of the computer and preferences, where things live, which tool does which job, what synchronises, which jobs run, the conventions to keep, and the folders to leave alone. Suggest `~/Documents/this-computer.md`. Show the full text and the path first and write it only after the person approves both, or a place they prefer; never write it automatically, and never put a secret in it. If they decline, write nothing.
