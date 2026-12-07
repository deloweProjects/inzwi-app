# screen: what is on the screen

Reads the target window through the Windows accessibility tree (UI Automation). Read-only:
**screen never clicks or types**; that's `actions`.

| File | What it is |
|---|---|
| `screen_reader.py` | `ScreenReader`: `remember_foreground_window()` (tracks the last non-Inzwi window), `capture()` -> `ScreenSnapshot` (filtered elements + page text, sensitive fields redacted), `get_element(id)`, `get_control(id)`, `window_control()`, `last_hwnd`, `add_ignored_hwnd()`, `is_inzwi_window(hwnd)`, `headings()` -> `[Heading]` (document order, with levels 1-9 or 0 if unknown), `heading_control(id)`. `heading_level(node)` reads the level from UIA. |

**Public API:** `ScreenReader`, `Heading`, `heading_level`. Private-field rules (`ScreenReader.is_sensitive`, redaction) come from `safety.privacy`. May import: **core**, **safety**.

**Tests:** `test_os_automation.py` (shared with actions); heading levels in `test_access.py`.
