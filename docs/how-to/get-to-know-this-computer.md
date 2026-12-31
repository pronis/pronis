# Get to know this computer

A new Pronis install is not necessarily a new computer. Yours may already have its own organisation, its own synchronisation and backups, scheduled jobs and habits, and what looks scattered to an outsider may be intentional. So Pronis first adapts to your computer, and only offers to adapt the computer to Pronis when you want that. "Get to know this computer" is a conversation with the agent you picked in the Terminal panel in which it looks at how the computer is set up, tells you what it found, and changes nothing unless you say yes to that exact change.

This page explains what it does, what it will not do, and what the agent gets to see. The agent follows a separate page, [the agent's procedure](get-to-know-this-computer.agent.md), written for it rather than for you.

## What happens

The agent works through seven steps, in this order, and stops after each one for you to answer.

1. **It asks you first.** How you use this computer and what you want from it: work, photos, a server, a laptop that travels. Nothing is looked at before you have said.
2. **It looks, read-only.** It lists your storage, your applications, what synchronises, the services that run and the jobs scheduled on a timer. It measures and reads names; it moves, renames and deletes nothing. It also offers to have your AI models judged: which suits which work on this computer, and which adds nothing. You start that yourself with **Judge my models** in the Local model panel (on the Setup page), which shows an estimate of the cost before it runs ([how it works](../models.md#ask-a-model-what-fits)), and the result joins the findings in step 4.
3. **It checks what already protects your files.** Which backups exist, what they cover, when they last ran, and whether a restore has ever been tried.
4. **It tells you what it found and what it would suggest**, including that nothing may need changing. If your setup works, the right outcome is to leave it alone.
5. **It makes a recovery point before any change that could disrupt something.** A copy of the files the change touches, or of the few folders that matter most, made before the first change, only once you say yes, and checked once.
6. **It applies the changes you approved, one at a time**, and after each one checks that the programs and jobs that depended on that place still work.
7. **It helps you set up or improve a lasting backup and some upkeep**, only if you want that. This is a different thing from step 5: the recovery point is a safety net for one change; the long-term backup is the habit that protects you afterwards. Pronis's optional Backup & Recovery addon is one way to keep it. It is off until you switch it on.

You can stop after any step and come back another day.

## What it will not do

- It will not change anything while it is only looking (steps 1 to 4).
- It will not change anything you have not approved, and it asks for each change separately. A deletion is a question of its own, with the size of what would go.
- It is told not to touch Pronis's own folders, what a running service uses, or what another program synchronises or watches, unless you ask.
- It is told not to open your keys, tokens and password files. It may say that one exists and where.
- It will not claim that a backup makes the work risk-free. A verified backup lets you recover your files if something goes wrong; it does not remove every risk of letting an AI agent act on a computer, which is why every change waits for your yes.

## What the agent sees

To describe the computer, the agent reads names: the files and folders on it, the applications installed, the names of services and scheduled jobs. It may open a small settings file to understand how a backup or a sync tool is configured, and it is told not to open the contents of your personal documents. Some contents can still reach it, for example a setting that contains a folder name or an address.

Where that goes depends on the model your agent uses, not on the agent's name, because several agents in the Terminal panel can run either kind of model ([the terminal's page](../terminal.md) describes each launcher):

- **A model run by a provider in the cloud** receives what the agent reads, as part of the conversation. Everything above, names included, leaves the computer.
- **A model running on your own hardware** keeps everything on your machines.

Judging your models is separate from the agent's own model. The judge is a cloud model (DeepSeek) unless you pick another beside the button. A cloud judge needs an OpenRouter key, and OpenRouter and the model's provider receive this computer's memory, processor count, graphics and free disk, the path of your models folder (it can contain your account name), your model boxes' names and what they report about themselves, and your models with their sizes, their kinds of work and measured results, even when your agent runs locally. Pick this computer's model, or one on your own box, to keep all of that on your machines; the names of models Pronis does not know yet are still searched on the web. Or skip it.

What you can do about it: pick an agent that uses a model on your own hardware for this conversation; tell the agent at the start which folders it must not look at ("never look in `~/Private`"), and it leaves them out, measuring nothing in them; or stop at step 1 and do the survey yourself with the list below. All of these combine.

### Doing the survey yourself

You need no commands, only to look in the usual places:

- **Storage:** your file manager's list of drives and their free space, and which top-level folders in your home folder are largest.
- **Applications:** the software centre or package manager's list of what you installed, plus any programs you keep in your home folder.
- **Synchronisation:** the settings of any sync or cloud-drive program you run, and which folders each one carries.
- **Jobs and services:** your system's list of scheduled tasks and start-up programs, and Pronis's Background panel.
- **Backups:** for each backup tool, what it covers, where its copies go, when it last ran, and whether you ever restored a file from it.

## Keeping what it learned

When it has looked, the agent can offer to write down what it learned as a short description of this computer: where things live, which tools do which job, what synchronises, which jobs run, and the conventions you follow. It is a plain Markdown file, suggested at `~/Documents/this-computer.md`, which agents read in later sessions so you do not have to explain the setup again. The agent shows you the text and writes it only if you approve the file and the place; if you decline, nothing is saved. You can edit or delete the file whenever you like.

## How to start

Each time the cockpit service starts on a box (after a reboot, say), one quiet line arrives in the Activity panel, "Get to know this computer", until you click it or mark every line read. Double-click it. A tab opens in the Terminal panel with your agent, and one line is typed in, not sent, that asks the agent to follow the procedure. Read it, change it if you like, and press Enter. You can also type the request yourself at any time:

```text
Follow docs/how-to/get-to-know-this-computer.agent.md with me: look first without changing anything, ask before every change.
```

The line may wait in the Activity panel for a while. If a reboot clears it before you used it, the next start brings it back; once you have clicked it (a double-click included) or marked every line read, it does not come again. This page stays in the library under How-to.
