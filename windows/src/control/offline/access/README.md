# control/offline/access: the offline accessibility layer (Voice Access + NVDA hybrid)

For someone who can't see the screen, Inzwi has to *be* the interface. This module brings the
best of two tools into Inzwi itself, with **no internet**:

- **Windows Voice Access** (control by voice): "show numbers", then "click 4" (or just "4");
  "click it"; and shortcuts like "copy", "paste", "undo", "save", "new tab", "go back", "refresh".
- **NVDA** (the screen reader): "where am I", quick navigation ("next link", "previous button",
  "next text field", "first checkbox"...), headings ("next heading", "heading level 2", "next h2",
  "list the headings", "read this section"), and speaking up when a window or dialog appears on its
  own.

Everything is deterministic and instant. It **reads** through `screen` and **acts** through
`actions`, so the Safety Lock still guards anything irreversible. Part of **control** (same import rules:
**core**, **screen**, **actions**, **safety**).

| File | What it is |
|---|---|
| `grammar.py` | `match(text, numbers_showing)`: the spoken commands. `AccessCommand(kind, args)`. |
| `navigator.py` | `run(cmd, ctx, session)` -> `AccessResult(reply, pending)`; `AccessSession` (numbers shown, navigation and heading position); `where_am_i()`, `describe_window()`. |
| `profiles.py` | The five **access modes** and `match_profile(text)`: `quiet`, `voice_access`, `reader` (NVDA), `hybrid`, `smart` (default). `PROFILE` holds the current one and tells listeners (the app) when it changes. |
| `presence.py` | `MouseWatcher` (the user starts moving the mouse while Inzwi is idle: the app asks if they want to drive) and `FocusFollower` (reader / hybrid: says "Send, button" as the focus moves; silent when a real NVDA / Narrator / JAWS is running, or while Inzwi talks). `focus_line(name, role)`. |
| `watcher.py` | `ScreenWatcher`: notices a new foreground window or dialog and asks the app to announce it. Never announces Inzwi's own windows (`is_own(hwnd)`; the app passes a check for the `Inzwi.AppUI` process). Dialogs are always announced, even one Inzwi's own click opened ("Save as"), once Inzwi stops talking. |

**Public API** (`from src.control.offline.access import ...`): `match`, `run`, `AccessCommand`, `AccessContext`,
`AccessResult`, `AccessSession`, `ScreenWatcher`, `where_am_i`, `describe_window`; the modes `PROFILE`,
`PROFILES`, `Profile`, `ProfileState`, `match_profile`, `QUIET`, `VOICE_ACCESS`, `READER`, `HYBRID`, `SMART`;
`MouseWatcher`, `FocusFollower`, `focus_line`.

## Access modes

The conversation never stops: Ctrl+Space always reaches Inzwi and questions are always answered.
A mode only changes what Inzwi does **without being asked**, and whether the AI may drive.

| Mode | Say | Reads windows / dialogs | Reads the focus | AI clicks by itself | Window |
|---|---|---|---|---|---|
| quiet | "quiet mode", "go quiet", "don't interrupt me" | no | no | yes, when asked | as it was |
| voice access | "voice access mode", "just voice access" | no | no | no | corner |
| reader | "screen reader mode", "switch to NVDA" | yes | yes | no | corner |
| hybrid | "let me use the computer", "let me try using the computer", "I'll do it myself", "hybrid mode", "rega ndishandise komputa" | yes | yes | no | corner |
| smart (default) | "you take over", "back to normal", "smart mode", "itai imi", "thatha wena" | yes | no | yes | full panel |

"Which mode are you in?" says the mode. "Be quiet" and "shh" stay the **stop** command. In smart
mode, when the user starts moving the mouse while Inzwi is idle, Inzwi asks once whether they
want to use the computer themselves; "yes" switches to hybrid. It then waits 10 minutes before
asking again (1 minute after any mode change). Outside smart mode the agent is told the user is
driving: it answers and explains, and only clicks or types when clearly asked.

The brain matches the switches (`brain/offline/commands.py`, Shona and Ndebele words in
`language/offline_commands.py`) and replies in the user's language. The app (`main.py`) applies
a change: window to the corner or back, window announcements on or off, focus reading, check-ins.

**How it's wired:** the brain's offline commands (`brain/offline/commands.py`) try `access.match`
first and run it with `access.run`. The app layer (`main.py`) feeds window changes to
`ScreenWatcher`.

**Replies in Shona / Ndebele:** every spoken reply here is a `Phrase` (`core/phrases.py`) with an id; the
translations live in `language/access_phrases.py` under the same id. Add a row there when you add a reply
(`tests/test_access_phrases.py` checks). Screen names are passed as plain str and never translated.

**Not done yet:** dictation corrections ("correct that"); number labels drawn on screen for partially sighted users.

**Tested live (2026-12-06, offline, Shona):** "rega ndishandise komputa" and "hongu" after the
mouse check-in switch to hybrid and send the window to the corner. "itai imi" returns to smart.
"show numbers" numbers the window in front. Not yet tried with a real NVDA running.

**Tests:** `tests/test_access.py`.
