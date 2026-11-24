#!/usr/bin/env python3
"""Draws the Marketplace card picture of an addon: a tile, not a screenshot of its panel.

    scripts/addon_card_images.py <addon-id> <out.png>

A 640x360 tile in the cockpit's own dark ground and teal, one stroked glyph and the addon's name,
rendered by headless Chrome (no window). The picture is a manifest `image` (addons.py: png, at most
150 KB). A tile reads the same for an addon with no panel (voice, research) and for one whose panel needs a live service to draw.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

NAMES = {"messages": "Messages", "prospects": "Events and news", "voice": "Voice", "money": "Bank statements", "research": "Research", "hands": "Desktop control"}
#: 64x64 stroked glyphs, one per addon.
GLYPHS = {
    "messages": '<path d="M10 12h44v30H30L18 54V42h-8z"/><path d="M20 24h24M20 32h14"/>',
    "prospects": '<rect x="10" y="14" width="44" height="40" rx="4"/><path d="M10 26h44M22 8v10M42 8v10M20 36h8M36 36h8M20 45h8"/>',
    "voice": '<rect x="25" y="8" width="14" height="30" rx="7"/><path d="M16 30a16 16 0 0 0 32 0M32 46v10M24 56h16"/>',
    "money": '<ellipse cx="32" cy="16" rx="18" ry="7"/><path d="M14 16v14c0 4 8 7 18 7s18-3 18-7V16M14 30v14c0 4 8 7 18 7s18-3 18-7V30"/>',
    "research": '<circle cx="27" cy="27" r="16"/><path d="M39 39l17 17M20 27h14M27 20v14"/>',
    "hands": '<path d="M16 8l32 26-14 3 9 17-7 3-9-17-11 10z"/>',
}
PAGE = """<!doctype html><meta charset=utf-8><style>
html,body{margin:0;width:640px;height:360px;overflow:hidden}
body{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:22px;
  background:radial-gradient(circle at 50% 40%,#10242a 0,#090c10 70%);
  font:600 30px/1 system-ui,sans-serif;color:#d9e1e8}
svg{width:120px;height:120px;fill:none;stroke:#00e5cc;stroke-width:2.4;stroke-linecap:round;stroke-linejoin:round;
  filter:drop-shadow(0 0 14px rgba(0,229,204,.45))}
</style><svg viewBox="0 0 64 64">GLYPH</svg><div>NAME</div>"""


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in GLYPHS:
        print(__doc__, file=sys.stderr)
        return 2
    out = Path(argv[1]).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "card.html"
        page.write_text(PAGE.replace("GLYPH", GLYPHS[argv[0]]).replace("NAME", NAMES[argv[0]]))
        subprocess.run(["google-chrome", "--headless=new", "--disable-gpu", "--mute-audio", f"--user-data-dir={tmp}/p",
                        "--window-size=640,360", "--hide-scrollbars", f"--screenshot={out}", page.as_uri()],
                       check=True, capture_output=True, timeout=60)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
