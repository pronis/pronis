# Plan: the blueprint and the Marketplace catch up with the system

Owner's ask (2026-12-24): the blueprint (`docs/blueprint.json`, the Marketplace's Blueprint tab) and the Marketplace's Addons tab (`machine/addons/catalogue.toml`) show what was added since the blueprint was last checked (2026-11-18), new addons included even when experimental. Red Team stays out of both: it lives only in the owner's box-local `catalogue.local.toml`, so other people do not come across it.

## Decisions (owner, 2026-12-24)

- The two places are the catalogue and `docs/blueprint.json`; the README's blueprint picture stays as it is.
- Photos becomes a real addon (its plan's chunk 4) with an experimental catalogue row, off by default, while its repo stays private: on another box the card shows and the switch fails until the repo is public.
- Photos fills the `knowledge` slot.
- Backup & Recovery fills only the `machine` slot: its manifest's `slots` and the blueprint both say so. Every other addon fills one or two slots.

## Chunks

1. **Photos addon** (photos repo, its plan `docs/plans/2026-12-02-photos.md` chunk 4). Files: `addon.toml`, `scripts/addon-install.sh`, `src/photos/plugin.py` (engine tools `photos_people`, `photos_best`, `photos_scan`, stdlib only, calling the addon's CLI with `--json` in its own venv), `docs/pages/photos.md`, tests. Done: the photos suite green; the plugin imports under EvolveJarvis's interpreter with the gateway unit's PYTHONPATH; `addons.py` validates the manifest.
2. **Catalogue row and backup slot** (pronis). Files: `machine/addons/catalogue.toml` (`[addons.photos]`, `stability = "experimental"`, `default = false`), `machine/backup/addon.toml` (`slots = ["machine"]`), `machine/addons/art/make_art.py` (a photos subject). Done: `machine/addons/test_addons.py` green.
3. **Blueprint data** (pronis). File: `docs/blueprint.json`: the `addons` map gains photos; `knowledge.addons` gains photos and a photos option carrying `addon`; backup leaves `surface` and `security`; options added or rewritten for what landed since 2026-11-18 (the web door and guest apps, privacy mode, the talk limit ceiling, per-turn `best` routing, box pooling and the model box, job memory gating, machine health senses, the coding lane's project finding, Messages' room bots and Matrix network); stale text fixed (`pocketlab`'s unmeasured speed, gaps that no longer hold); the old `hai` option ids stay, since saved blueprint shares name them; `checked` set to the day it was checked. Done: surface's `tests/test_library.py` green and the Blueprint tab looked at on the running cockpit.
4. **Card art.** Photos gets its picture and Desktop senses is redrawn in the shared line-art style (`make_art.py`, on the model box once it is free). Done: `test_every_catalogue_addon_has_card_art` green and each picture looked at.

Not in scope: publishing the photos repo or choosing its licence (the owner's call), the README picture, Red Team anywhere outside the owner's box.
