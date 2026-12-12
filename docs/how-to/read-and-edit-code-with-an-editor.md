# How to read and edit code with an editor beside the cockpit

The cockpit's terminal runs your coding agents; an editor is where you read what they wrote. This guide connects the two: the folder and the files a tab names open in your editor, and a Claude Code or oh-my-pi session started from the editor shows up in the cockpit too. It uses Zed as the example editor, because the cockpit opens it on its own when it is installed; any editor works for the first three steps.

What each control does in detail is on [the terminal's page](../terminal.md), under "Using a tab".

## 1. Choose the editor files open in

Without a setting, a file opens in Zed at its line when Zed is installed, and otherwise in your desktop's default app for that kind of file, at its start.

To install Zed, open the Marketplace (the **+** in the cockpit's header), go to the Companions tab and press **Install** on Zed's card. It installs without sudo under your home folder, puts `zed` on your PATH, adds Zed to your app menu and adds the Pronis tasks of step 4. Zed updates itself after that.

To use another editor, add a line to `~/.config/pronis/surface.env` with `{path}` and `{line}` where the file and the line go:

```sh
PRONIS_EDITOR=kate --line {line} {path}
```

Then restart the cockpit's server, which reads the file only when it starts:

```sh
systemctl --user restart pronis-surface
```

## 2. Open the folder a tab is in

The folder path in the terminal's heading (`~/Documents/GitHub/...`) is a link: click it, or focus it and press Enter, and the folder opens in your file manager. From there, open it as a project in your editor.

## 3. Open a file a tab names

When an agent prints a path, such as `src/app.py:12` or `~/notes/plan.md`, hold **Ctrl** and click it. The file opens in your editor at that line. A plain click does nothing, so you can still select text.

- A path broken across two lines of the terminal is not recognised; widen the terminal (the **⛶** button) and the line usually fits.
- Only files inside your home folder open. A refusal is shown in the grey chip beside the heading.

## 4. Start an agent from Zed and see it in the cockpit

Open the project in Zed, run the command `task: spawn`, and pick one of the Pronis tasks:

- **Pronis: new Claude tab in this project** or **Pronis: new omp tab in this project** starts the agent in the project's folder as a cockpit tab, and shows it in a Zed terminal.
- **Pronis: join a cockpit tab in this project** shows a tab that is already running in that folder or below it. With several, it lists them and asks for a number.

The session lives in the cockpit: it is in the tab row, it comes back after a reboot, and closing Zed's terminal only leaves it. The session takes the size of whichever window you typed in last, so switching between the two may redraw it.

The installer and Zed's companion card add these tasks to `~/.config/zed/tasks.json`, next to any tasks of your own. If you installed Zed another way after Pronis, add them by running:

```sh
python3 ~/.local/share/pronis/root/machine/install/zed_tasks.py
```

If your `tasks.json` has trailing commas or comments inside lines, the script leaves it alone and prints the three tasks to paste in yourself.

## 5. Use Neovim inside the cockpit instead

The **nvim** launcher opens Neovim in a tab, in the folder the heading shows. It is hidden by default, because Neovim can run any shell command (`:!` and `:terminal`), so it counts as a shell. To show it, add this line to `~/.config/pronis/surface.env` and restart the cockpit's server as in step 1:

```sh
PRONIS_TERMINAL_SHELL=1
```

This also shows the plain **shell** launcher.

## When something does not open

- **Nothing happens on Ctrl+click.** The text was not recognised as a file: a single word with a dot needs a line number (`app.py:12`) or a folder in it (`src/app.py`).
- **Zed's task says "only under the home".** The project is outside your home folder; the cockpit starts tabs only inside it.
- **Zed's task says it could not open the cockpit tab.** The cockpit's server is not running: `systemctl --user status pronis-surface`.
- **The Pronis tasks are not in Zed's list.** Run the script from step 4, then reopen the task picker.
