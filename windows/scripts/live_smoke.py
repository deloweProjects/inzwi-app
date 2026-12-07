"""Live end-to-end smoke test on the real desktop (opens Google Chrome!). No audio is played.

  .venv\\Scripts\\python scripts\\live_smoke.py            # UIA pipeline + full agent flow
  .venv\\Scripts\\python scripts\\live_smoke.py --uia      # UIA pipeline only (no CAIMEx calls)
  .venv\\Scripts\\python scripts\\live_smoke.py --mail     # also run the "Any new mail?" intent

Exit code 0 = every check passed.
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.actions.desktop import Desktop, ensure_dpi_aware, foreground_hwnd, window_title  # noqa: E402
from src.core.contracts import ActionPlan, LanguageMode, ModelTier, RiskLevel  # noqa: E402
from src.actions.executor import Executor  # noqa: E402
from src.screen.screen_reader import ScreenReader  # noqa: E402

GOAL = "Open Chrome, go to google.com, search for Bulawayo weather, and tell me what you see"
RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    RESULTS.append((name, ok, detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""), flush=True)
    return ok


class _NoHighlight:
    def show(self, rect, ms):  # noqa: ANN001
        print(f"    (highlight {rect})")


def uia_pipeline() -> None:
    print("\n== 1. UIA pipeline: launch/focus Chrome -> omnibox -> type in page -> Enter -> observe")
    desktop, reader = Desktop(), ScreenReader()
    ex = Executor(reader, highlight_ms=0, highlighter=_NoHighlight(), desktop=desktop)

    t = time.monotonic()
    hwnd = desktop.launch_or_focus("chrome")
    check("Chrome launched or focused", bool(hwnd), f"{window_title(hwnd or 0)!r} in {time.monotonic()-t:.1f}s")
    if not hwnd:
        return
    check("Chrome is the foreground window", foreground_hwnd() == hwnd)

    t = time.monotonic()
    result = ex.execute(ActionPlan("open_url", None, "https://www.google.com/?hl=en", "", None, RiskLevel.LOW,
                                   ModelTier.FAST, "", done=False))
    title = window_title(hwnd)
    check("open_url google.com via the address bar", result.executed and "google" in title.lower(),
          f"title {title!r} in {time.monotonic()-t:.1f}s")

    t = time.monotonic()
    snap = reader.capture()
    check("UIA read the Google page", len(snap.elements) >= 3,
          f"{len(snap.elements)} elements, {len(snap.page_text)} chars in {time.monotonic()-t:.1f}s")
    box = next((e for e in snap.elements if e.control_type in ("ComboBoxControl", "EditControl")
                and "search" in e.name.lower() and "address" not in e.name.lower()), None)
    if not check("found Google's own search box on the page", box is not None,
                 f"{box.name!r} ({box.control_type}, id {box.id})" if box else
                 str([(e.name, e.control_type) for e in snap.elements[:15]])):
        return

    old = window_title(hwnd)
    result = ex.execute(ActionPlan("type", box.id, "Bulawayo weather", "", None, RiskLevel.LOW,
                                   ModelTier.FAST, "", done=False, press_enter=True))
    new_title = desktop.wait_for_title_change(hwnd, old, timeout=10)
    check("typed query + Enter submitted the search", result.executed and "bulawayo" in new_title.lower(),
          repr(new_title))

    t = time.monotonic()
    snap = reader.capture()
    text = snap.page_text.lower()
    check("observation is the fresh results page (weather data, not the old page)",
          "bulawayo" in text and any(w in text for w in ("humidity", "precipitation", "wind", "°")),
          f"{len(snap.elements)} elements, {len(snap.page_text)} chars in {time.monotonic()-t:.1f}s")
    print("    page_text sample:", snap.page_text[:300].replace("\n", " | "))
    png = desktop.screenshot(hwnd)
    check("screenshot for the vision fallback", png[:4] == b"\x89PNG" and len(png) > 10_000, f"{len(png)} bytes")


def agent_flow() -> None:
    print(f"\n== 2. Full agent loop with CAIMEx: {GOAL!r}")
    from src.brain.online.agent_loop import AgentLoop
    from src.brain.online.client import CaimexClient

    desktop, reader = Desktop(), ScreenReader()
    brain = CaimexClient()
    if not check("CAIMEx client configured", brain.openai is not None, brain.last_error or ""):
        return
    # Start from a non-Chrome window so the agent must really open/focus Chrome itself.
    np_hwnd = desktop.launch_or_focus("notepad")
    reader.set_target(np_hwnd)
    ex = Executor(reader, highlight_ms=0, highlighter=_NoHighlight(), desktop=desktop)
    loop = AgentLoop(brain, reader, ex, desktop)

    t = time.monotonic()
    outcome = loop.run(GOAL, LanguageMode.EN,
                       on_step=lambda s, p: print(f"    step {s}: {p.action} {p.text_input or p.element_id or ''}"
                                                  f" done={p.done} | {p.reply[:90]}"))
    elapsed = time.monotonic() - t
    for line in outcome.steps:
        print("    history:", line)
    print(f"    SPOKEN REPLY ({elapsed:.1f}s): {outcome.reply}")
    title = window_title(reader.last_hwnd or 0)
    check("agent ended on a Bulawayo weather results page", "bulawayo" in title.lower(), repr(title))
    check("agent finished with a spoken answer", bool(outcome.reply) and not outcome.cancelled
          and outcome.pending is None and outcome.succeeded)
    check("answer describes what is on screen", any(w in outcome.reply.lower()
                                                     for w in ("bulawayo", "weather", "°", "degrees")))


def mail_flow() -> None:
    print("\n== 3. 'Any new mail?' intent")
    from src.brain.online.client import CaimexClient
    from src.brain.offline.intents import check_mail

    desktop, reader = Desktop(), ScreenReader()
    t = time.monotonic()
    reply = check_mail(desktop, reader, CaimexClient(), LanguageMode.EN)
    # Privacy: never print mail content from a smoke test - only sizes.
    from src.brain.offline.intents import unread_rows
    print(f"    reply: {len(reply)} chars, {reply.count('.')} sentences in {time.monotonic()-t:.1f}s")
    print(f"    rows read via UIA: {len(reader.last_rows)} ({len(unread_rows(reader.last_rows))} unread)")
    check("mail intent produced a spoken summary", bool(reply))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--uia", action="store_true", help="UIA pipeline only")
    ap.add_argument("--mail", action="store_true", help="also run the Gmail intent")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING, format="    %(levelname)s %(name)s: %(message)s")
    ensure_dpi_aware()
    uia_pipeline()
    if not args.uia:
        agent_flow()
    if args.mail:
        mail_flow()
    failed = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} live checks passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
