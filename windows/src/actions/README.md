# actions: doing things on the computer

Everything that changes the computer goes through here, and so does the **Safety Lock**: no
irreversible action (send, delete, pay, submit...) runs without the user confirming.
May import: **core**, **screen**, **safety** (the Safety Lock rules come from `safety`; the executor enforces them).

| File | What it is |
|---|---|
| `executor.py` | `Executor.execute(plan)`: click / type / scroll / keys / hotkey / switch window / open app / open URL / MCP call, with highlight and Safety Lock (`is_high_risk`, `pending`, `confirm_pending`, `cancel_pending`). A click whose target is covered by another window (Inzwi's own panel over a dialog button) uses UI Automation (Invoke / Select / Toggle / Expand) instead of the mouse, and fails honestly when it can't. |
| `desktop.py` | `Desktop`: launch or focus apps, open URLs in Chrome, keys, screenshots, wait for page load, `hotkey(name)` (named shortcuts in `HOTKEYS`), `focus_control(c)`, `show_control(c)` (scroll into view and focus), `find_window_titled(text)`; helpers `window_title`, `foreground_hwnd`, `top_level_windows`; `key_code(spoken)` ("control s", "alt f4"); typing: `paste_text(text)` (one paste, clipboard given back; never when it holds a picture or files: apps' autocorrect garbles machine-speed typing) and `send_text(text)` (one atomic SendInput of Unicode characters). Focusing a window uses an empty mouse input, not an Alt tap (that left Notepad's menu key tips on and ate the first letters typed). |
| `mcp_hub.py` | `McpHub`: starts the MCP tool servers in `mcp_servers.json`, lists and calls their tools. |

| `inputs.py` | `normalize_url`, `normalize_key`, `normalize_hotkey`: validation of action arguments. |

**Public API:** `Executor`, `Desktop`, `window_title`, `foreground_hwnd`, `McpHub`,
`normalize_url`, `normalize_key`, `normalize_hotkey`. Which of these the agent uses, and in what order, is decided in `control`.

**Tests:** `test_os_automation.py`, `test_mcp.py`.
