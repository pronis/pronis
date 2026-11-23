# The Marketplace

The Marketplace is a panel that opens on top of the cockpit and lists what you can add to your box. It has two tabs, because HAI OS offers two different kinds of extra.

An addon is a feature that is not part of the core. A fresh install runs only the core (the engine, the shell, the background runner and the memory), and the rest, such as messages with @jarvis, voice, events and news, or money, comes as addons. Each addon is a repository with a `hai-addon.toml` that says which panels, jobs and units it brings. The Addons tab lists them with a one-sentence description, the blueprint slots they fill, a tier badge, whether they are on in a fresh install, and a switch. An addon is meant to be switched on and off, so the box is yours to shape.

An app is a companion program installed next to HAI OS, such as a desktop client. The Apps tab is the same picker the setup card shows: tick what you want and press "Save and install". Apps already installed are not listed.

## Open it

Three places open it. The "Marketplace" button on the setup card, next to "Save and install". The Jump button (⌘K) in the header: type "market" and it opens on top of the page you are on. And the "add a panel" picker, where it is listed like any other panel. The question mark on the panel opens this page.

## What switching an addon on does

Pressing the switch on an addon sends the change to the gateway, which does three things in order.

1. It downloads the addon's repository next to the HAI OS checkout, at the commit the catalogue pins, if it is not on the box yet. A download that fails, or an addon whose manifest does not validate, leaves nothing behind and the row shows the reason beside it.
2. It records the choice in `~/.config/hai/addons`.
3. It opens a terminal tab named "addons" that runs `machine/addons/apply.sh`. That script downloads anything still missing, links the addon's panels, jobs, plugins and services into place, starts its services, and then asks "Restart hai-gateway now so the engine loads the change? [y/N]". Answer `y` to restart the gateway at once; any other answer leaves the box running and prints the command to run later. The cockpit shows the addon's panel without a restart, but the engine only loads a new plugin or tool when the gateway restarts.

## New addons

An addon your box has never looked at is called new. While any exist, the setup card shows a "new addons" step listing each with its name, what it does and a switch already set to whether it is on, and the Addons tab marks the same rows with "new". Flipping a switch, switching an addon in the Marketplace, or pressing "Keep as is" on the step counts as looking at it: the mark and the listing go away, and the step disappears when none are left. "Keep as is" changes nothing on the box.

## Switching it off

Switching an addon off stops the box using it, and it never deletes the checkout. That is why the switch needs one press and no confirmation: turning it on again later is instant and needs no download.

## Each box keeps its own pins

The catalogue says which commit of an addon to download the first time. A checkout that already exists is never moved afterwards, so what you run is what was on your box when you switched it on, and updating it is your decision. Two boxes can therefore run different versions of the same addon.

## Where this is built

The panel is `cockpit/marketplace.js` in hai-surface, over the socket routes `addons` and `addons.change` (`marketplace.py`). The mechanism it drives is `machine/addons/addons.py`; its manifest format and commands are in `machine/addons/README.md`, and the reasoning is decision D.152 in `DECISIONS.md`.
