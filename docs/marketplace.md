# The Marketplace

The Marketplace is a menu that opens on top of the cockpit and shows what you can add to your box. It has three tabs: Addons, Companions and Blueprint. Addons and Companions show each item as a card, with a picture, its name, a short plain description and its switch or its Install button. The Blueprint tab is the one-page map of the whole system.

An addon is a feature that is not part of the core. A fresh install runs only the core (the engine, the shell, the background runner and the memory), and the rest, such as messages with @jarvis, voice, events and news, or money, comes as addons. Each addon is a repository with a `hai-addon.toml` that says which panels, jobs and units it brings. A card on the Addons tab shows the addon's picture, its name, its description (at most five lines; the details show the rest), a tier badge, and a switch. An addon is meant to be switched on and off, so the box is yours to shape. The picture is a screenshot of the addon's own panel, shipped in the addon's repository through the manifest's `image` key; an addon that is not downloaded yet, or has no picture, shows its first letter on a coloured ground instead. Under each description a quiet line is kept free for ratings, which are not built yet.

A companion is a program installed next to HAI OS, such as a desktop client. The Companions tab lists the same apps the setup card offers, one card each, and every card has a single action: "Install" for an app not on the box, "Update to" and the newer version for an installed app the catalogue has moved past, and a quiet "Installed" otherwise. The version the catalogue offers always sits at the card's top right. A companion's picture is its own icon where the project's license lets HAI OS ship it, otherwise its first letter. Companion cards are smaller than addon cards: the icon on a small tile beside the name, two lines of description and the action, so many fit on one screen. A card marked "sudo" ends with a command you run yourself. A companion card has no details view, because it would hold little beyond the card: beside the action, a "Docs" link opens the project's own documentation in a new browser tab, and a companion without documentation has no link. Pointing at a companion card, or reaching its action or its Docs link with Tab, draws the whole card the way an addon card is drawn.

The Blueprint tab shows `docs/hai-os-blueprint.html` the way the library's reader shows a page, and its "Ask an AI" button opens the Terminal panel on a question, exactly as it did from the library. The blueprint is no longer listed in the library, because this tab is where it is read; the handbook is still listed there.

## Open it

The "+" button in the header, just left of the pencil that edits the layout, opens it on the Addons tab (it hides on a phone and in edit mode, where the header has no room). The "Marketplace" button on the setup card, the Jump button (⌘K, type "market") and the "add a panel" picker open it too, always on the Addons tab; the Blueprint tab is one click away inside the menu. Clicking "hai" at the top left still opens the handbook, as before. The question mark on the menu opens this page.

It also opens by itself, once per box: right after the first installation has finished, and once on a box that was installed before the menu existed. The box remembers that it did, in a small file under `~/.config/hai/`, so a second browser or a restart never opens it again.

## What switching an addon on does

Pressing the switch on an addon sends the change to the gateway, which does three things in order, and you stay in the Marketplace the whole time.

1. It downloads the addon's repository next to the HAI OS checkout, at the commit the catalogue pins, if it is not on the box yet. A download that fails, or an addon whose manifest does not validate, leaves nothing behind and the row shows the reason beside it.
2. It records the choice in `~/.config/hai/addons`.
3. It applies the change in the background, with no terminal: it runs what `machine/addons/apply.sh` runs (download anything still missing, link the addon's panels, jobs, plugins and services into place, start its services). A line under the tabs says "installing…" while that runs, and the card of the addon you pressed says "Installing…". When it ends the line says "done" and the card shows its new state; if it fails the line says why, and its "Log" button shows the end of the output right there. Pressing another switch while a run is going makes the run go once more afterwards, so the last choice is the one applied.

The cockpit shows the addon's panel without a restart, but the engine only loads an addon's tools when the gateway restarts. So when an addon you switched in the Marketplace adds engine tools and the gateway has not restarted since, a "Restart engine" button appears at the right of the tabs, naming the addon. It does not appear for an addon without engine tools, nor because the gateway is waiting to restart for some other reason (a sync that held its restart back while a model test ran, say); the header's refresh covers that. The button is the header's refresh with the same safety: if something is running that a restart would cut (an open Talk exchange, a coding run), the first press only says what would be cut and a second press within a few seconds restarts anyway. The page reloads itself afterwards.

A companion installs the same way, straight from its card: pressing "Install" (or "Update to") starts it in the background at once, with no terminal and nothing to tick or save. While it runs, the card shows the step in plain words (Downloading, Checking the download, Unpacking, Setting up) over a bar: during the download the bar fills with the bytes received and the card says how many megabytes of how many, and during the other steps a short segment travels along the bar. Pressing Install on a second app while one is running queues it, and its card says "Waiting" until its turn. When the install ends the card says "Installed"; if it fails, the card says "The install did not finish.", followed by the reason when the installer gave one beyond an exit code, with a "Log" link that shows the end of the output and a "Try again" button. A companion that needs sudo prints its command in that log for you to run yourself. The setup card keeps its ticks and its own "Save and install" button.

## Card details

Pressing an addon card, either on its name or anywhere on it except its switch or button, opens its details in place of the grid. The whole card is one target: pointing at it, or reaching it with Tab, draws the whole card in the accent colour (its edge, and a ring around it when the keyboard has it), never only the name, and nothing on the page moves when it does. The heading carries the name, the tier, the state on this box and the same switch the card has. Below it, the picture, the full description and three facts sit on the left: what the addon adds (its panels, background jobs, services and engine tools), what it needs (other addons, companion apps) and whether it is on in a fresh install. "‹ All" goes back to the grid and puts the focus back on the card you came from. An addon that is not downloaded yet shows "Known once it is downloaded" where the manifest would tell you more.

The addon's own documentation page is shown on the right of the details, read in place, so reading it never leaves the Marketplace; on a narrow window it sits under the facts. The page is the file the addon's manifest names with its `docs` key, read again each time the details open, and is served only for a checked-out addon: an addon not downloaded yet says its documentation arrives with the download.

## New addons

An addon your box has never looked at is called new. While any exist, the setup card shows a "new addons" step listing each with its name, what it does and a switch already set to whether it is on, and the Addons tab marks the same cards with "new". Flipping a switch, switching an addon in the Marketplace, or pressing "Keep as is" on the step counts as looking at it: the mark and the listing go away, and the step disappears when none are left. "Keep as is" changes nothing on the box.

## Switching it off

Switching an addon off stops the box using it, and it never deletes the checkout. That is why the switch needs one press and no confirmation: turning it on again later is instant and needs no download.

## Each box keeps its own pins

The catalogue says which commit of an addon to download the first time. A checkout that already exists is never moved afterwards, so what you run is what was on your box when you switched it on, and updating it is your decision. Two boxes can therefore run different versions of the same addon.

## Where this is built

The menu is `cockpit/marketplace.js` in hai-surface, over the socket routes `addons`, `addons.change`, `addons.run` (the background run's state and log), `addons.doc` (an addon's page) and `marketplace.intro` (`marketplace.py`); a companion card's button sends `companions.install` (its id, and `update` for an update), and the progress comes back on `addons.run` as the companions run's `current` app (id, step, bytes and total) and `queue`; the setup card's install is still `setup.companions`; companion pictures are files in `machine/install/companion-images/`, served by the cockpit server. The mechanism it drives is `machine/addons/addons.py`; its manifest format and commands are in `machine/addons/README.md`, and the reasoning is decision D.152 in `DECISIONS.md`.
