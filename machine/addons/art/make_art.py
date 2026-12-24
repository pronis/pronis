"""Make the Marketplace's addon card art with the local picture model, through context.

    engine/.venv/bin/python machine/addons/art/make_art.py [addon-id ...]

Each picture is drawn by the box that makes pictures (the Tiiny's Z-Image-Turbo), reached
through context on this computer (:18701) as `evals`, then cut to 640x360 WebP beside this
script. The catalogue's `art` key names the file. Without ids it redraws every addon below;
the model is not seeded, so a rerun gives a new picture: look at each before committing it.
"""
import base64
import io
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from openjarvis.core.pronis import home as pronis_home

from PIL import Image

HERE = Path(__file__).resolve().parent
URL = "http://127.0.0.1:18701/v1/images/generations"
SIZE = (1024, 576)  # 16:9, multiples of 16, ~60-90 s on the Tiiny
CARD = (640, 360)
STYLE = ("Minimal isometric illustration, fine glowing teal and cyan line art with soft amber highlights, deep midnight "
         "blue background, soft volumetric light, subtle film grain, centered subject with generous empty space around "
         "it, calm and precise, no text, no letters, no numbers, no logos")
SUBJECTS = {
    "money": "A neat stack of paper bank statements beside a small pile of coins, a thin line of light sorting the "
             "sheets into labelled trays",
    "research": "A magnifying glass hovering over an open book, threads of light linking it to small floating note cards",
    "hands": "A slender robotic hand hovering just above a computer keyboard and a mouse, a small shield of light "
             "between them",
    "morning": "A coffee cup standing beside a small neat stack of sealed envelopes on a table, a soft sunrise glowing "
               "on the horizon behind them",
    "senses-sources": "A calm glass lens floating above small application windows and folders, faint light beams gently "
                      "reading them",
    "prospects": "A folded newspaper and a wall calendar with a small map pin on one day, light rising from the pin",
    "voice": "A vintage studio microphone emitting gentle concentric sound waves that turn into a flowing ribbon of light",
    "messages": "Three speech bubbles linked by thin threads of light between two phones and a laptop",
    "photos": "A loose fan of printed photographs beside a phone on a cable, soft rings of light around the faces in "
              "them, without any recognisable face",
    "backup": "A small house beside a sturdy closed vault box, a thin thread of light carrying folders from the house "
              "into the vault, a padlock glowing softly on its door",
}


def draw(subject: str) -> Image.Image:
    token = (pronis_home("config") / "tokens/evals").read_text().strip()
    body = json.dumps({"prompt": f"{subject}. {STYLE}", "size": f"{SIZE[0]}x{SIZE[1]}"}).encode()
    req = urllib.request.Request(URL, data=body, method="POST", headers={
        "Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as answer:
        png = base64.b64decode(json.load(answer)["data"][0]["b64_json"])
    return Image.open(io.BytesIO(png)).convert("RGB")


def main(ids: list[str]) -> int:
    failed = 0
    for aid in ids or list(SUBJECTS):
        try:
            picture = draw(SUBJECTS[aid]).resize(CARD, Image.Resampling.LANCZOS)
        except (KeyError, OSError, urllib.error.URLError, ValueError) as exc:
            print(f"{aid}: {exc}", file=sys.stderr)
            failed += 1
            continue
        out = HERE / f"{aid}.webp"
        picture.save(out, "WEBP", quality=82, method=6)
        print(f"{out.name} {out.stat().st_size // 1024} KB")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
