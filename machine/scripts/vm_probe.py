"""Headless check that the cockpit of a fresh guest answers through an SSH tunnel.

Run by vm-fresh-install.sh: `vm_probe.py <page url> <gateway ws url>`, the cockpit
token in PRONIS_VM_TOKEN and PRONIS_VM_CHAT=1 to send one chat and wait for its
answer. Needs playwright in the interpreter; a throwaway browser profile, no window.
Exit 0 when every check passed, 1 otherwise.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time

# A 4 GB, 4-CPU guest read the gateway's 9,772-token prompt at 18 tokens a second: 558 s to its
# first answer (2026-12-08); 3 minutes on 2026-11-19, with a shorter prompt.
CHAT_DEADLINE_S = 900
PROMPT = "reply with the single word pong"


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: vm_probe.py <page url> <gateway ws url>", file=sys.stderr)
        return 2
    page_url, gw = argv[1], argv[2]
    token = os.environ["PRONIS_VM_TOKEN"]
    from playwright.sync_api import sync_playwright

    failures = 0

    def check(name: str, ok: bool, detail: str = "") -> None:
        nonlocal failures
        failures += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'} {name} {detail}".rstrip(), flush=True)

    # gw= points the page at the guest's live connection, not the host's own install on 18700.
    url = f"{page_url}/?token={token}&gw={gw}"
    with sync_playwright() as p, tempfile.TemporaryDirectory() as profile:
        ctx = p.chromium.launch_persistent_context(
            profile, headless=True, viewport={"width": 1400, "height": 900}
        )
        try:
            page = ctx.new_page()
            sockets: list[str] = []
            page.on("websocket", lambda w: sockets.append(w.url))
            page.goto(url)
            time.sleep(5)
            check("page loads", bool(page.title()), repr(page.title()))
            check("live connection to the guest", any(gw in s for s in sockets), str(sockets))
            body = page.inner_text("body")
            check("token accepted", "unauthorized" not in body.lower())
            page.get_by_text("COCKPIT", exact=False).first.click()
            time.sleep(2)
            check("chat box visible", page.is_visible("#compose-input"))
            if os.environ.get("PRONIS_VM_CHAT") == "1":
                page.fill("#compose-input", PROMPT)
                page.keyboard.press("Enter")
                start = time.time()
                answered = False
                while time.time() - start < CHAT_DEADLINE_S and not answered:
                    time.sleep(5)
                    text = page.evaluate(
                        "(document.querySelector('#transcript') || document.body).innerText"
                    )
                    # The prompt shows once; a second "pong" is the model's reply.
                    answered = text.lower().count("pong") >= 2
                check("chat answered", answered, f"after {time.time() - start:.0f} s")
        finally:
            ctx.close()
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
