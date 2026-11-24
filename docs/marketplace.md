# The Marketplace

The Marketplace is a menu that opens on top of the cockpit and shows what you can add to your box. It has three tabs: Addons, Companions and Blueprint. Addons and Companions show each item as a card, with a picture, its name, a short plain description and its switch or install tick. The Blueprint tab is the one-page map of the whole system.

An addon is a feature that is not part of the core. A fresh install runs only the core (the engine, the shell, the background runner and the memory), and the rest, such as messages with @jarvis, voice, events and news, or money, comes as addons. Each addon is a repository with a `hai-addon.toml` that says which panels, jobs and units it brings. A card on the Addons tab shows the addon's picture, its name, one sentence about it, a tier badge, and a switch. An addon is meant to be switched on and off, so the box is yours to shape. The picture is a screenshot of the addon's own panel, shipped in the addon's repository through the manifest's `image` key; an addon that is not downloaded yet, or has no picture, shows its first letter on a coloured ground instead. Under each description a quiet line is kept free for ratings, which are not built yet.

A companion is a program installed next to HAI OS, such as a desktop client. The Companions tab is the same picker the setup card shows: tick what you want and press "Save and install". Installed companions stay on the tab, marked as installed. A companion's picture is its own icon where the project's license lets HAI OS ship it, otherwise its first letter.

The Blueprint tab shows `docs/hai-os-blueprint.html` the way the library's reader shows a page, and its "Ask an AI" button opens the Terminal panel on a question, exactly as it did from the library. The blueprint is no longer listed in the library, because this tab is where it is read; the handbook is still listed there.

## Open it

The "+" button in the header, just left of the pencil that edits the layout, opens it on the Addons tab (it hides on a phone and in edit mode, where the header has no room). The "Marketplace" button on the setup card, the Jump button (⌘K, type "market") and the "add a panel" picker open it too, always on the Addons tab; the Blueprint tab is one click away inside the menu. Clicking "hai" at the top left still opens the handbook, as before. The question mark on the menu opens this page.

It also opens by itself, once per box: right after the first installation has finished, and once on a box that was installed before the menu existed. The box remembers that it did, in a small file under `~/.config/hai/`, so a second browser or a restart never opens it again.

## What switching an addon on does

Pressing the switch on an addon sends the change to the gateway, which does three things in order.

1. It downloads the addon's repository next to the HAI OS checkout, at the commit the catalogue pins, if it is not on the box yet. A download that fails, or an addon whose manifest does not validate, leaves nothing behind and the row shows the reason beside it.
2. It records the choice in `~/.config/hai/addons`.
3. It opens a terminal tab named "addons" that runs `machine/addons/apply.sh`. That script downloads anything still missing, links the addon's panels, jobs, plugins and services into place, starts its services, and then asks "Restart hai-gateway now so the engine loads the change? [y/N]". Answer `y` to restart the gateway at once; any other answer leaves the box running and prints the command to run later. The cockpit shows the addon's panel without a restart, but the engine only loads a new plugin or tool when the gateway restarts.

## New addons

An addon your box has never looked at is called new. While any exist, the setup card shows a "new addons" step listing each with its name, what it does and a switch already set to whether it is on, and the Addons tab marks the same cards with "new". Flipping a switch, switching an addon in the Marketplace, or pressing "Keep as is" on the step counts as looking at it: the mark and the listing go away, and the step disappears when none are left. "Keep as is" changes nothing on the box.

## Switching it off

Switching an addon off stops the box using it, and it never deletes the checkout. That is why the switch needs one press and no confirmation: turning it on again later is instant and needs no download.

## Each box keeps its own pins

The catalogue says which commit of an addon to download the first time. A checkout that already exists is never moved afterwards, so what you run is what was on your box when you switched it on, and updating it is your decision. Two boxes can therefore run different versions of the same addon.

## Where this is built

The menu is `cockpit/marketplace.js` in hai-surface, over the socket routes `addons`, `addons.change` and `marketplace.intro` (`marketplace.py`); companion pictures are files in `machine/install/companion-images/`, served by the cockpit server. The mechanism it drives is `machine/addons/addons.py`; its manifest format and commands are in `machine/addons/README.md`, and the reasoning is decision D.152 in `DECISIONS.md`.
