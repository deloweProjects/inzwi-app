# control: how Inzwi controls the device

One place for **every way of controlling the computer**, ordered so the agent always picks the
best one and falls back cleanly. May import: **core**, **screen**, **actions**, **safety**.

`actions` stays the low-level "hands" (the executor with the Safety Lock, `Desktop`, `McpHub`).
`control` decides *which* hands to use and gives the brain a simple, ordered toolset.

## The channels (`channels.py`)

| Order online | Order offline | Channel | What it is |
|---|---|---|---|
| 1 | - | **MCP** | MCP tool servers (`mcp_servers.json`): files, web pages, time... Exact, needs no screen. |
| 2 | 1 | **TREE** | The Windows accessibility tree: click / type into a named element. (Offline, `offline/access/` adds Voice Access + NVDA commands on top.) |
| 3 | 2 | **KEYBOARD** | Named shortcuts (`hotkey`: copy, paste, new tab, back...) and single keys. |
| 4 | 3 | **APPS** | Launch or focus apps, switch windows by title, open web addresses, list open windows. |
| - | 4 | **SYSTEM** | Volume, battery, Wi-Fi, folders and files. |
| 5 | - | **VISION** | A screenshot described by a vision model. Last resort: slow, online only. |

`Channel`, `ONLINE_ORDER`, `OFFLINE_ORDER`, `priority_rules(order)` (the prompt paragraph that
tells the agent this order).

## Files

| File | What it is |
|---|---|
| `channels.py` | The channels and their order. |
| `online/tools.py` | The agent's control tools per channel; `control_tools(hub)` -> (schemas best channel first, MCP names); `plan_data(name, args, mcp_names)` -> plan dict or None; `run_info(name, args)` for read-only tools (`list_windows`); `mcp_tools(hub)`; shared schema pieces `SAY`, `TASKS`, `fn_schema`, `act_schema`; `PRIORITY_RULES`. |
| `offline/access/` | The Voice Access + NVDA hybrid: `match`, `run`, `AccessSession`, `ScreenWatcher`, `where_am_i`, `describe_window` (see its own README). |
| `offline/system.py` | `battery_status()`, `send_volume_key(kind)`, `wifi_status()`. |
| `offline/files.py` | `known_folder(name)`, `find_files(name, roots)`, `list_folder(path)`, `open_path(path)`. |
| `offline/windows.py` | `open_windows(ignore)`, `window_titles(ignore)`, `close_window(hwnd)`. |

Offline helpers need no internet, so the online side uses them too (`list_windows`).

**Public API:** everything named above.

## Adding a control option

1. Pick its channel. If it does something on the computer, the doing part goes in `actions`
   (executor or `Desktop`) so the Safety Lock sees it; the tool schema and mapping go here.
2. Online: add the schema to the channel's list in `online/tools.py` and a branch in `plan_data`
   (or `run_info` if it only reads). New executor actions need a name in `core.contracts.ACTIONS`
   (a core change) and a branch in the brain's plan parser.
3. Offline: add the helper under `offline/` and call it from the brain's offline commands.
4. Test it in `tests/test_control.py`.

**Wired in by:** `brain/online/tool_agent.py` (tools, mapping, priority rules) and
`brain/offline/commands.py` (offline helpers).

**Tests:** `tests/test_control.py`, `tests/test_access.py` (the access layer).
