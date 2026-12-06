#!/usr/bin/env python3
"""Takes the Marketplace card picture of each catalogue addon: a headless screenshot of what it adds.

    scripts/addon_card_images.py [--only id,id] [--out DIR] [--list]

Each picture is the real cockpit page (hai-surface/cockpit, served by its own selftest harness) with
a fake gateway and FIXTURE data written below, never the owner's: Ada, example.org addresses and
invented numbers. Headless Chrome with a throwaway profile, no window. A picture is 640x360 and at
most 150 KB, the bound of a manifest `image` (machine/addons/addons.py), written to the path that
manifest names; `--out DIR` writes `<id>.png` there instead, for a look before replacing anything.

A card shows the part of the cockpit the addon adds: the panel it brings (prospects), the part of
the Morning page it draws (morning), the approval card its tool raises (hands), the notes it writes
(money), the answer its tools give (research), the dock button and dialog of its page (messages),
the composer's wake choice (voice), the rows its sources feed (senses-sources). Retake after a
change to any of those, then commit the picture in the addon's repo.
"""
from __future__ import annotations

import argparse
import base64
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SURFACE = ROOT / "hai-surface"
sys.path.insert(0, str(SURFACE / "cockpit"))
import selftest as st  # noqa: E402  (the cockpit's own browser harness: its fake gateway and CDP client)

W, H, LIMIT = 640, 360, 150 * 1024
#: addon id -> (checkout, the manifest's `image` path inside it). One place, so a retake lands where the manifest says.
TARGETS = {
    "hands": ("hai-hands", "docs/marketplace-card.png"),
    "money": ("hai-money", "docs/marketplace-card.png"),
    "prospects": ("hai-prospects", "docs/marketplace-card.png"),
    "research": ("hai-research", "docs/marketplace-card.png"),
    "messages": ("hai-texting", "docs/marketplace-card.png"),
    "voice": ("hai-voice", "docs/marketplace-card.png"),
    "morning": ("hai-surface/addons/morning", "docs/marketplace-card.png"),
    "senses-sources": ("hai-senses-sources", "docs/marketplace-card.png"),
}

NOW = time.time()


def ago(hours: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(NOW - hours * 3600))


# --- fixture data: what the fake gateway answers --------------------------------------------

MAIL = [
    {"from": "Grace Hopper", "subject": "Compiler notes for Thursday", "date": ago(1), "read": False},
    {"from": "Margaret Hamilton", "subject": "Flight software review: your sign-off", "date": ago(2), "read": False},
    {"from": "Katherine Johnson", "subject": "Trajectory figures, second pass", "date": ago(2.5), "read": False},
    {"from": "Linus", "subject": "Newsletter: ten new releases", "date": ago(3), "read": False},
]
PICKS = [m for m in MAIL if m["from"] in ("Margaret Hamilton", "Katherine Johnson")]
MORNING = {
    "owner": "Ada",
    "mail": {"profile": True, "accounts": [
        {"name": "ada@example.org", "offline": True, "synced": ago(0), "messages": MAIL}], "calendar_domains": []},
    "today": {"events": [{"title": "Standup", "all_day": False, "start": "09:00", "end": "09:15"},
                         {"title": "Design review", "all_day": False, "start": "14:00", "end": "15:00"}],
              "tasks": [{"text": "Send the quarterly figures", "due": "2026-11-27", "overdue": False}], "calendars": []},
    "weather": {"temp": 14, "sky": "overcast", "high": 16, "low": 9, "rain": 20, "sunset": "16:41"},
    "prospects": {"pending": [
        {"id": "p1", "title": "Open-source meetup", "url": "https://events.example/meetup", "date": "2026-11-28",
         "start": "19:00", "where": "Brussels", "cost": "free", "score": 9,
         "why": "Matches your interest in local-first software.", "status": "pending"},
        {"id": "p2", "title": "Jazz at the old market", "url": "https://events.example/jazz", "date": "2026-11-29",
         "start": "20:30", "where": "Brussels", "cost": "12 EUR", "score": 7,
         "why": "You marked jazz as a favourite.", "status": "pending"}], "accepted": []},
    "links": [], "inbox": {"waiting": 0, "threads": []},
}
BRIEF_DAWN = {"part": "dawn", "date": "2000-01-01", "text": "Two mails need an answer today, and the design review is at two.",
              "quote": {"text": "The best way to predict the future is to invent it.", "author": "Alan Kay", "work": ""}}

SOURCES = {
    "sources": [
        {"id": "s1aaaa11", "url": "https://events.example/agenda", "kind": "page", "for": "events", "tag": "HIGH",
         "last_checked": "2026-11-24", "last_new": 3, "total_new": 14, "error": None},
        {"id": "s2bbbb22", "url": "https://news.example/feed.xml", "kind": "rss", "for": "news", "tag": "MEDIUM",
         "last_checked": "2026-11-24", "last_new": 5, "total_new": 40, "error": None}],
    "categories": {"music": {"reserved": 2, "threshold": 6}, "tech": {"reserved": 3, "threshold": 7}},
    "report": {"run": "2026-11-24", "scored": 18, "kept": 5, "added": 3, "sources": [], "searches": [], "notes": []}}
EVENTS = {"total": 3, "events": [
    {"id": "e1", "title": "Open-source meetup", "url": "https://events.example/meetup", "date": "2026-11-28", "start": "19:00",
     "end": "21:30", "where": "Brussels", "score": 9, "category": "tech", "why": "Local-first software talks.", "kept": True,
     "source": "https://events.example/agenda", "status": "pending", "upcoming": True},
    {"id": "e2", "title": "Jazz at the old market", "url": "https://events.example/jazz", "date": "2026-11-29", "start": "20:30",
     "end": "23:00", "where": "Brussels", "score": 7, "category": "music", "why": "A favourite genre.", "kept": True,
     "source": "https://events.example/agenda", "status": "accepted", "upcoming": True},
    {"id": "e3", "title": "Winter market", "url": "https://events.example/market", "date": "2026-12-05", "start": "", "end": "",
     "where": "Ghent", "score": 6, "category": "", "why": "Seasonal.", "kept": True, "source": "", "status": "pending", "upcoming": True}]}
NEWS = {"total": 2, "feeds": [{"url": "https://news.example/feed.xml", "graded": 12, "kept": 2, "average": 6.1, "status": "kept"}],
        "items": [
            {"url": "https://news.example/a", "title": "A local-first sync engine reaches 1.0", "feed": "https://news.example/feed.xml",
             "published": "", "graded": "2026-11-24", "score": 9, "why": "On a topic you follow.", "kept": True, "same_as": ""},
            {"url": "https://news.example/b", "title": "Browser vendors agree on a new storage API", "feed": "https://news.example/feed.xml",
             "published": "", "graded": "2026-11-24", "score": 7, "why": "Web platform news.", "kept": True, "same_as": ""}]}
NEWS["drawer"] = {"day": "2026-11-24", "today": True, "items": NEWS["items"]}

DESKTOP_APPROVALS = [
    ("approval_requested", {
        "agent": "atlas", "approval_id": "h-1", "tool": "hands.click", "risk": "high",
        "arguments": "Click Save at (812, 436) in the window \"Quarterly figures - Spreadsheet\""}),
    ("approval_requested", {
        "agent": "atlas", "approval_id": "h-2", "tool": "hands.type", "risk": "high",
        "arguments": "Type \"Q4 summary\" into the focused field"})]

SENSES = [
    ("sense_triage_decided", {"channel": "senses", "source": src, "kind": kind, "taint": "TRUSTED", "subject": subject,
                              "action": "react", "score": score, "threshold": 0.3, "spike": False, "reason": reason})
    for src, kind, subject, score, reason in [
        ("activitywatch", "window", "Spreadsheet", 0.81, "a long session in one app"),
        ("watchdog", "file", "Notes/Quarterly figures.md", 0.66, "a note you work in changed"),
        ("dbus-notify", "toast", "Calendar", 0.72, "a reminder for 14:00"),
        ("watchdog", "file", "Notes/Reading list.md", 0.58, "a note you work in changed"),
        ("activitywatch", "window", "Browser", 0.44, "a long session in one app")]]
RESEARCH_LIST = {"pages": [
    {"slug": "sync-engines", "title": "Local-first sync engines compared", "updated": "2026-11-20T09:00:00",
     "status": "proposal", "claims": 3, "questions": 1},
    {"slug": "local-llm-eval", "title": "Local LLM eval frameworks", "updated": "2026-11-12T14:30:00",
     "status": "proposal", "claims": 2, "questions": 0},
    {"slug": "storage-api", "title": "New browser storage APIs", "updated": "2026-11-03T11:10:00",
     "status": "proposal", "claims": 4, "questions": 2}]}


def _text(text: str) -> dict:
    return {"component": "text", "props": {"text": text}}


RESEARCH_READ = {
    "slug": "sync-engines", "title": "Local-first sync engines compared", "updated": "2026-11-20T09:00:00",
    "markdown": "# Local-first sync engines compared\n\nCRDT engines merge offline edits without a server.\n",
    "panel": {"component": "panel", "children": [
        {"component": "heading", "props": {"text": "Local-first sync engines compared"}},
        {"component": "heading", "props": {"text": "Summary"}},
        {"component": "claim", "props": {"confidence": 0.9, "source": "docs.example/crdt"}, "children": [
            _text("CRDT engines merge edits made offline without a central server [1]."),
            {"component": "badge", "props": {"text": "conf 0.90"}}]},
        {"component": "heading", "props": {"text": "Sources"}},
        {"component": "list", "children": [
            {"component": "listItem", "children": [_text("[1] docs.example/crdt - How CRDTs merge")]},
            {"component": "listItem", "children": [_text("[2] blog.example/sync - Operation logs in practice")]}]}]}}
SPENDING = """# Spending, October 2026

Imported from two bank statements and sorted by the local model. Nothing left this computer.

| Category | Spent | Of budget |
| --- | ---: | ---: |
| Groceries | 412.60 | 82% |
| Rent and utilities | 1,180.00 | 100% |
| Transport | 96.40 | 64% |
| Eating out | 143.75 | 120% |
| Subscriptions | 38.97 | 78% |

**Total 1,871.72 EUR** across 63 transactions; 4 were sorted by hand.

## To check

- Eating out is over its budget by 23.75 EUR.
- One payment of 59.00 EUR has no category yet.
"""


class Shooter:
    """The cockpit under the selftest's fake gateway, one headless Chrome, and a way to clip a picture."""

    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.server = st.QuietServer(("127.0.0.1", st.PORT), st.Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.browser = subprocess.Popen(
            [st.chrome_binary(), "--headless=old", "--no-sandbox", "--disable-crash-reporter", "--mute-audio",
             "--disable-audio-output", "--ozone-platform=headless", "--disable-gpu", "--hide-scrollbars",
             "--window-size=1280,720", f"--user-data-dir={tmp / 'profile'}", f"--remote-debugging-port={st.DEBUG_PORT}",
             "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        target = st.until(st.devtools_target, bool, 20)
        if not target:
            raise SystemExit("devtools never came up")
        self.cdp = st.CDP(target)
        self.cdp.call("Page.enable")
        self.cdp.call("Runtime.enable")
        self.cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=720, deviceScaleFactor=1, mobile=False)
        self.cdp.call("Page.addScriptToEvaluateOnNewDocument", source="""
          try { localStorage.setItem("pronis.dawn", new Date().toDateString()); localStorage.setItem("pronis.phase", "dawn"); } catch {}
          try { localStorage.removeItem("pronis.layout"); } catch {}
          document.addEventListener("DOMContentLoaded", () => {
            const calm = document.createElement("style");
            calm.textContent = "*, *::backdrop { backdrop-filter: none !important; animation: none !important; transition: none !important; }";
            document.head.append(calm);
          });""")

    def close(self) -> None:
        self.browser.terminate()
        self.browser.wait(10)
        self.server.shutdown()

    def open(self, mode: str, wait: float = 4.0) -> None:
        self.cdp.call("Page.navigate", url=f"http://127.0.0.1:{st.PORT}/?gw=ws://127.0.0.1:{st.PORT}/ws&token=selftest&mode={mode}")
        time.sleep(wait)
        st.dismiss_setup(self.cdp)

    def js(self, expr: str):
        return self.cdp.evaluate(expr)

    def send(self, name: str, value) -> None:
        st.send_frame(st.PAGE_SOCKET[0], json.dumps({"type": "CUSTOM", "name": name, "value": value}).encode(), mask=False)

    def rect(self, selector: str) -> dict:
        r = self.js(f"(() => {{ const e = document.querySelector({json.dumps(selector)}); if (!e) return null;"
                    " const r = e.getBoundingClientRect(); return {x: r.x, y: r.y, w: r.width, h: r.height}; })()")
        if not r:
            raise SystemExit(f"nothing matches {selector}")
        return r

    def shot(self, selectors: list[str], out: Path, pad: int = 12) -> None:
        """Clip the union of the elements, widened to 16:9, scaled to 640 wide."""
        rs = [self.rect(s) for s in selectors]
        x0, y0 = min(r["x"] for r in rs) - pad, min(r["y"] for r in rs) - pad
        x1, y1 = max(r["x"] + r["w"] for r in rs) + pad, max(r["y"] + r["h"] for r in rs) + pad
        w, h = x1 - x0, y1 - y0
        if w / h < W / H:   # too tall: widen around the middle
            x0, w = x0 - (h * W / H - w) / 2, h * W / H
        else:
            y0, h = y0 - (w * H / W - h) / 2, w * H / W
        x0, y0 = max(0, x0), max(0, y0)
        data = base64.b64decode(self.cdp.call("Page.captureScreenshot", format="png", clip={
            "x": x0, "y": y0, "width": w, "height": h, "scale": W / w})["data"])
        out.write_bytes(data)


def small(s: Shooter, width: int = 820, height: int = 461) -> None:
    """A smaller window, so an overlay panel fills a 16:9 picture at a size its text can be read in."""
    s.cdp.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)
    time.sleep(1)


def patch_fixtures() -> None:
    """The fake gateway's globals, replaced in place by the clean fixtures above."""
    st.MORNING_VIEW.clear()
    st.MORNING_VIEW.update(MORNING)
    st.BRIEF["dawn"] = BRIEF_DAWN
    st.PROSPECT_SOURCES.clear()
    st.PROSPECT_SOURCES.update(SOURCES)
    st.PROSPECT_LOG.clear()
    st.PROSPECT_LOG.update(EVENTS)
    st.PROSPECT_NEWS.clear()
    st.PROSPECT_NEWS.update(NEWS)
    st.RESEARCH_LIST = RESEARCH_LIST
    st.RESEARCH_READ = RESEARCH_READ


# --- one function per addon: set the page up, then clip the part it adds ---------------------

def morning(s: Shooter, out: Path) -> None:
    st.FRAMES[:] = []
    s.open("morning")
    keys = [f"{m['date']}|{m['from']}|{m['subject']}" for m in PICKS]
    s.send("mail.ranked", {"keys": keys, "picks": PICKS})
    time.sleep(1)
    s.shot(['[data-surface="mail"]'], out)


def hands(s: Shooter, out: Path) -> None:
    st.FRAMES[:] = DESKTOP_APPROVALS
    s.open("cockpit")
    s.shot(['[data-surface="approvals"]'], out)


def senses_sources(s: Shooter, out: Path) -> None:
    st.FRAMES[:] = SENSES
    s.open("cockpit")
    s.js("document.getElementById('senses-drops')?.click()")
    # The grid gives the panel a fixed short height and neighbours sit beside it: lift it out on a clear page.
    s.js("""(() => {
      const style = document.createElement('style');
      style.textContent = 'body * {visibility:hidden !important} [data-surface="senses"], [data-surface="senses"] * {visibility:visible !important}';
      document.head.append(style);
      const me = document.querySelector('[data-surface="senses"]');
      let box = me; while (box && !box.classList.contains('grid-stack-item')) box = box.parentElement;
      box = box || me;
      Object.assign(box.style, {position: 'fixed', left: '40px', top: '110px', zIndex: '99', transform: 'none', inset: '110px auto auto 40px'});
      for (const [k, v] of [['width', '560px'], ['height', 'auto'], ['max-height', 'none'], ['overflow', 'visible']]) box.style.setProperty(k, v, 'important');
    })()""")
    time.sleep(1)
    # pad 16: pad 12 to 15 rounds the scaled picture to 359 px high
    s.shot(['[data-surface="senses"]'], out, pad=16)


def research(s: Shooter, out: Path) -> None:
    st.FRAMES[:] = []
    s.open("cockpit")
    small(s)
    s.js("window.haiPanels.open('research')")
    time.sleep(1)
    s.js("document.querySelector('#research-list .session').click()")
    time.sleep(1.5)
    s.shot(['dialog[data-panel="research"]'], out, pad=0)


def prospects(s: Shooter, out: Path) -> None:
    st.FRAMES[:] = []
    small(s)
    s.open("morning")
    s.js("window.haiPanels.open('prospects')")
    time.sleep(1)
    s.js("document.querySelector('#prospects-tabs [data-tab=\"events\"]').click()")
    time.sleep(1.5)
    s.shot(['[data-surface="prospects"]'], out)


def messages(s: Shooter, out: Path) -> None:
    st.FRAMES[:] = []
    small(s)
    s.open("morning")
    s.js("document.getElementById('chat-toggle').click()")
    time.sleep(1)
    s.js("document.getElementById('chat-connect').click()")
    time.sleep(2)
    s.js("document.querySelector('#connect ul li:last-child').style.display = 'none'")
    s.shot(['#chat h2', '#connect ul li:nth-child(3)'], out, pad=30)


def voice(s: Shooter, out: Path) -> None:
    st.FRAMES[:] = []
    s.open("cockpit")
    s.js("const w = document.getElementById('compose-wake'); w.hidden = false; w.value = '3';")
    small(s)
    s.js("window.haiPanels.open('talk')")
    time.sleep(1)
    s.js("document.querySelector('.lift-close').style.display = 'none'")
    s.shot(['dialog[data-panel="talk"]'], out, pad=0)


def money(s: Shooter, out: Path) -> None:
    st.FRAMES[:] = []
    st.LIBRARY_FILES["spending-2026-10"] = {"id": "spending-2026-10", "title": "Spending, October 2026", "kind": "md",
                                            "text": SPENDING, "editable": False, "path": "Spending/2026-10.md"}
    small(s, 760, 428)
    s.open("morning")
    s.js("document.dispatchEvent(new CustomEvent('pronis:library', {detail: {id: 'spending-2026-10', title: 'Spending, October 2026', blurb: ''}}))")
    time.sleep(1)
    s.shot(['#reader'], out, pad=0)


SHOTS = {"morning": morning, "hands": hands, "senses-sources": senses_sources, "research": research,
         "prospects": prospects, "messages": messages, "voice": voice, "money": money}


def finish(png: Path, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(png, out)
    size = out.stat().st_size
    if size > LIMIT:
        raise SystemExit(f"{out}: {size} bytes, over the {LIMIT // 1024} KB a manifest image may be")
    print(f"{out}  {size // 1024} KB")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", help="comma-separated addon ids (default: all)")
    ap.add_argument("--out", type=Path, help="write <id>.png into this directory instead of each addon repo")
    ap.add_argument("--list", action="store_true", help="print the addon ids and where each picture goes")
    a = ap.parse_args(argv)
    if a.list:
        for aid, (repo, rel) in TARGETS.items():
            print(f"{aid}\t{ROOT / repo / rel}")
        return 0
    ids = a.only.split(",") if a.only else list(SHOTS)
    for aid in ids:
        if aid not in SHOTS:
            print(f"unknown or not yet drawn addon {aid}", file=sys.stderr)
            return 2
    with tempfile.TemporaryDirectory(prefix="addon-card-") as tmp:
        tmp = Path(tmp)
        patch_fixtures()
        shooter = Shooter(tmp)
        try:
            for aid in ids:
                raw = tmp / f"{aid}.png"
                SHOTS[aid](shooter, raw)
                repo, rel = TARGETS[aid]
                finish(raw, a.out / f"{aid}.png" if a.out else ROOT / repo / rel)
        finally:
            shooter.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
