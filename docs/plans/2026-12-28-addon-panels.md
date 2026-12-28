# Addon panels in the Marketplace, placed only when the person asks

Origin: the first-steps pull request carried two Marketplace changes (2026-12-26). Its review accepted the Marketplace improvements (configure an addon from its details, see its panels there) but not a layout that changes by itself when an addon is switched on, and asked that the two features be independent. They now travel as their own pair: this plan's pronis docs and surface's `addon-panels` branch, merged together.

Owner decisions (2026-12-28):

- An addon's panels show inside its Marketplace details while it is switched on.
- Switching an addon on never edits a page. A panel that no page names gets an explicit "Add to dashboard" button in the details and on the card; pressing it places the panel and says where.
- Placement is the same as the first design: the last page at the first free spot that fits four cells by four, else a new page after the last one named after the addon. While edit mode is on the press places nothing and says so; it does not wait and place later. The line under the pressed button names the page, or the reason nothing moved (edit mode, already on a page, layout not loaded, save not taken), and goes when it stops being true.
- Addons bringing whole pages of their own: not built (nothing needs it).

## Usage list

- Someone switches Backup & Recovery on in the Marketplace: its panel shows in its details at once; their pages are unchanged; they press Add to dashboard and the panel lands on a page with room, or a new last page.
- They never press it: the panel stays in the picker's list of panels on no page, after a reload too.
- Edit mode is open when they press: nothing moves and the line under the button says to leave edit mode first; after leaving it the line is gone and a second press places the panel. A press from a stale button (the panel was placed meanwhile) says which page already holds it.
- The gateway does not take the save: the line says the layout could not be saved, never "Added" alone.
- Keyboard: after the press the focus moves to the result line (a status line a screen reader announces), not to the first chip.
- A panel already on a page: no button.
- Switching off changes no page.
- A narrow window or a phone: the details stack; the panel inside stays usable.

## How it breaks

- An old surface with these docs: the details have no button and a switched-on panel stays unplaced (the pre-change behaviour); the docs describe the new one only after both merge, which is why the pull requests merge together.
- A box that already had a panel placed by an earlier build keeps it: layout is stored, nothing is removed.
- A panel whose script failed to load: the details show the addon's page alone (named skip, logged).

## Chunks

1. Surface `cockpit/marketplace.js`, `cockpit/layout.js` and `cockpit/selftest_addon_panels.py`: panels in details, the Add to dashboard control, selftest legs for switch-on leaving the layout unchanged and the press placing the panel. Pronis `docs/marketplace.md`, `docs/surface.md`. Done: both gates green.
