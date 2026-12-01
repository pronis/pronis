# Companion card pictures

Where each picture on the Marketplace's companion cards comes from. Each was downloaded on 2026-11-24 from the project's own repository, then resized with Pillow (aspect kept, at most 150 KB). The licence column is the licence of the repository the file sits in; a logo is also a trademark of its project, and Pronis shows it only to name the app on its card.

| File | App | Source | Licence | Retrieved | Note |
| --- | --- | --- | --- | --- | --- |
| `syncthing.png` | Syncthing | https://github.com/syncthing/syncthing (assets/logo-only.svg) | MPL-2.0 | earlier than 2026-11-24 | Rasterised to 256 px; not re-downloaded in this pass. |
| `activitywatch.png` | ActivityWatch | https://github.com/ActivityWatch/media (logo/logo.png) | MPL-2.0 | 2026-11-24 | The project's media repository; 512 px reduced to 256 px. |
| `omp.png` | oh-my-pi (omp) | https://github.com/can1357/oh-my-pi (packages/collab-web/public/favicon-512x512.png) | MIT | 2026-11-24 | The project's app icon; 512 px reduced to 256 px. |
| `openjarvis.png` | OpenJarvis desktop, and its upstream row | https://github.com/open-jarvis/OpenJarvis (frontend/src-tauri/icons/256x256.png) | Apache-2.0 | 2026-11-24 | The desktop app's own icon; Apache-2.0 grants no trademark right. Both OpenJarvis rows share it. |
| `tailscale.png` | Tailscale | https://github.com/tailscale/tailscale (release/dist/synology/files/PACKAGE_ICON_256.PNG) | BSD-3-Clause | 2026-11-24 | The repository's 256 px app icon. The licence covers the code; the Tailscale name and logo are trademarks of Tailscale Inc. |
| `anneal-memory.png` | anneal-memory | https://github.com/phillipclapham/anneal-memory (logo-400.png) | MIT | 2026-11-24 | 400 px reduced to 256 px. |
| `polybar.png` | Polybar | https://github.com/polybar/polybar (doc/_static/banner.png) | MIT | 2026-11-24 | The project's banner, 640x173, unchanged in size; the project has no square icon. |
| `actual.png` | Actual Budget | The app's own icon inside the Actual-linux-x86_64.AppImage v26.11.0 this row installs (`usr/share/icons/hicolor/1024x1024/apps/actual.png`); the project's repository is https://github.com/actualbudget/actual | MIT (Copyright James Long) | 2026-11-28 | Only reduced from 1024 to 256 px with Pillow (LANCZOS), otherwise unchanged; shown only to name the app on its card. |
| `claude-code.png` | Claude Code | Drawn for Pronis: a terminal prompt (`>_`) on a dark tile, by the script below | Part of Pronis | 2026-11-25 | Not Anthropic's logo: Anthropic's trademark guidelines (https://www.anthropic.com/legal/trademark-guidelines) allow its marks only with its prior approval, so the card uses a generic picture of what the app is. |
| `gliner.png` | The three GLiNER PII rows | https://github.com/urchade/GLiNER (assets/banner.png) | Apache-2.0 | 2026-11-24 | The banner of the GLiNER library the models run on, 2172x510 reduced to 640x150. The model repositories on Hugging Face carry no picture of their own. |

## Apps with no picture

The cards of these apps show the initial-letter placeholder.

- Thunderbird: Mozilla's trademark policy (https://www.mozilla.org/en-US/foundation/trademarks/policy/, read 2026-11-28) lets anyone use its logos to truthfully refer to Mozilla products, but grants no licence to reuse the logo file, so no picture is shipped until a licence is clearly stated. Once Thunderbird is installed, its card shows the icon of that copy, read at runtime from its desktop entry or its own folder (companions.py `app_icon`), so the logo never enters this repository.
- Obsidian: its brand page (https://obsidian.md/brand) asks that the logo is not edited or recoloured and that commercial use is cleared with them, so no picture is shipped; the card shows the initial letter.
- Zed: the Zed name and logo are trademarks of Zed Industries and the repository is GPL-3.0 and AGPL-3.0, so no picture is shipped; the card shows the initial letter.
- Sunshine: the logo is artwork in a GPL-3.0 repository (LizardByte/Sunshine) with no separate terms, so no picture is shipped; the card shows the initial letter.
- Cinny: the project (https://github.com/cinnyapp/cinny) is AGPL-3.0 and states no separate terms for its logo, so none is shipped until they are clear; its card shows the initial letter.

- Voice: Pronis's own package of several third-party engines has no logo of its own. It belongs to the Voice addon, so it has no companion card anyway.

## How `claude-code.png` was made

Run with EvolveJarvis's interpreter (Pillow) inside this folder:

```python
from PIL import Image, ImageDraw
S = 4 * 256  # drawn at 4x, then reduced, for smooth edges
im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(im)
d.rounded_rectangle((0, 0, S - 1, S - 1), radius=56 * 4, fill=(34, 38, 46, 255))
d.line([(70 * 4, 82 * 4), (126 * 4, 128 * 4), (70 * 4, 174 * 4)], fill=(240, 240, 236, 255), width=26 * 4, joint="curve")
for x, y in [(70, 82), (126, 128), (70, 174)]:
    d.ellipse(((x - 13) * 4, (y - 13) * 4, (x + 13) * 4, (y + 13) * 4), fill=(240, 240, 236, 255))
d.rounded_rectangle((140 * 4, 162 * 4, 192 * 4, 186 * 4), radius=12 * 4, fill=(0, 196, 170, 255))
im.resize((256, 256), Image.LANCZOS).save("claude-code.png", optimize=True)
```
