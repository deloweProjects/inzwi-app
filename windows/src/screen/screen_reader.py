"""Windows UI Automation reader + password masking + token-saving filter. Owner: Local Agent.

Implements contracts.Reader.

Pipeline for one `capture()`:
  remembered foreground window (never an Inzwi window)
    -> ONE cross-process UIA call fetches the whole on-screen subtree with the properties we read
       cached (CacheRequest, TreeScope_Subtree, on-screen filter): ~0.2 s on Gmail instead of ~4 s
       of per-property round trips; the walk below then runs in-process
    -> depth-limited walk (<= MAX_TREE_DEPTH, bounded node budget)
    -> open dialogs (Gmail's New Message, confirm boxes, menus) come FIRST: elements and text
    -> keep visible, useful controls only (interactive first, then non-empty text)
    -> privacy mask: sensitive fields get `is_sensitive=True` and a redacted name
    -> cap at MAX_ELEMENTS, ids "0".."49", id -> live control map for the executor
    -> page text (non-sensitive visible text only) truncated to MAX_PAGE_TEXT_CHARS
"""

from __future__ import annotations

import logging
import os
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Iterator

from src.safety.privacy import is_sensitive_field, redacted_name  # private-field rules: src/safety
from src.core.contracts import (
    MAX_ELEMENTS,
    MAX_PAGE_TEXT_CHARS,
    MAX_TREE_DEPTH,
    REDACTED_PLACEHOLDER,
    ScreenSnapshot,
    UIElement,
)

try:  # Windows-only dependency; keep the module importable everywhere (tests, CI).
    import uiautomation as auto  # type: ignore
except Exception:  # pragma: no cover - depends on platform
    auto = None

log = logging.getLogger("inzwi.screen_reader")

# Controls the LLM can act on.
INTERACTIVE_TYPES: frozenset[str] = frozenset({
    "ButtonControl",
    "HyperlinkControl",
    "EditControl",
    "CheckBoxControl",
    "RadioButtonControl",
    "ComboBoxControl",
    "MenuItemControl",
    "TabItemControl",
    "SplitButtonControl",
})
# Structural text: only kept when it has text, and only after interactive controls.
TEXT_TYPES: frozenset[str] = frozenset({"TextControl"})
# Row-like web items (Gmail inbox rows, result lists): their names feed page_text / last_rows.
ROW_TYPES: frozenset[str] = frozenset({"DataItemControl", "ListItemControl"})

# Upper bound on nodes visited per capture: browser trees can hold thousands of nodes.
MAX_NODES_VISITED = 6000
# Web pages nest deeply: below a DocumentControl the depth budget restarts with this limit.
WEB_MAX_DEPTH = 28
# A web page whose document is still empty (Chrome builds the tree after the title changes) is
# re-read a few times before giving up.
DOCUMENT_RETRIES = 5
DOCUMENT_RETRY_SECONDS = 0.5
# Unnamed controls of these types are still useful (an input can be found by position/type).
KEEP_UNNAMED = frozenset({"EditControl", "ComboBoxControl"})
MAX_NAME_CHARS = 120



def _safe(getter: Callable[[], Any], default: Any = None) -> Any:
    """UIA properties throw COM errors on stale/dying elements: never let that escape."""
    try:
        return getter()
    except Exception:
        return default


def _rect_of(control: Any) -> tuple[int, int, int, int]:
    r = _safe(lambda: control.BoundingRectangle)
    if r is None:
        return (0, 0, 0, 0)
    try:
        return (int(r.left), int(r.top), int(r.right), int(r.bottom))
    except Exception:
        try:
            left, top, right, bottom = r
            return (int(left), int(top), int(right), int(bottom))
        except Exception:
            return (0, 0, 0, 0)


# UIA property ids fetched in the single cached read.
_PROPS = {"BoundingRectangle": 30001, "ControlType": 30003, "LocalizedControlType": 30004, "Name": 30005,
          "AutomationId": 30011, "IsPassword": 30019, "IsOffscreen": 30022, "AriaRole": 30101}
_IS_DIALOG = 30174  # Windows 10 1903+
_HEADING_LEVEL = 30173  # UIA_HeadingLevelPropertyId: 80050 = none, 80051..80059 = heading level 1..9
MAX_HEADINGS = 200
DIALOG_ROLES = frozenset({"dialog", "alertdialog", "menu"})  # open popups the user must deal with first
FAST_READ = os.getenv("INZWI_FAST_UIA", "1") != "0"


class _CachedNode:
    """A UIA element read through a CacheRequest: properties come from the cache (no cross-process
    call). Looks like the uiautomation Control attributes this module reads; ``control()`` gives the
    live uiautomation Control for the executor (made only when needed)."""

    __slots__ = ("elem", "_control", "_kids")

    def __init__(self, elem: Any) -> None:
        self.elem = elem
        self._control: Any | None = None
        self._kids: list[_CachedNode] | None = None

    @property
    def ControlTypeName(self) -> str:  # noqa: N802 - uiautomation naming
        return auto.ControlTypeNames.get(self.elem.CachedControlType, "") if auto else ""

    @property
    def Name(self) -> str:  # noqa: N802
        return self.elem.CachedName or ""

    @property
    def AutomationId(self) -> str:  # noqa: N802
        return self.elem.CachedAutomationId or ""

    @property
    def IsPassword(self) -> bool:  # noqa: N802
        return bool(self.elem.CachedIsPassword)

    @property
    def IsOffscreen(self) -> bool:  # noqa: N802
        return bool(self.elem.CachedIsOffscreen)

    @property
    def AriaRole(self) -> str:  # noqa: N802
        return self.elem.CachedAriaRole or ""

    @property
    def IsDialog(self) -> bool:  # noqa: N802
        try:
            return self.elem.GetCachedPropertyValue(_IS_DIALOG) is True
        except Exception:
            return False

    @property
    def HeadingLevel(self) -> int:  # noqa: N802 - raw UIA value (80050 = none)
        try:
            return int(self.elem.GetCachedPropertyValue(_HEADING_LEVEL) or 0)
        except Exception:
            return 0

    @property
    def LocalizedControlType(self) -> str:  # noqa: N802
        try:
            return self.elem.CachedLocalizedControlType or ""
        except Exception:
            return ""

    @property
    def BoundingRectangle(self) -> tuple[int, int, int, int]:  # noqa: N802
        r = self.elem.CachedBoundingRectangle
        return (r.left, r.top, r.right, r.bottom)

    def GetChildren(self) -> list["_CachedNode"]:  # noqa: N802
        if self._kids is None:
            kids = self.elem.GetCachedChildren()
            self._kids = [_CachedNode(kids.GetElement(i)) for i in range(kids.Length)] if kids else []
        return self._kids

    def control(self) -> Any | None:
        if self._control is None and auto is not None:
            self._control = _safe(lambda: auto.Control.CreateControlFromElement(self.elem))
        return self._control


def _cached_tree(root: Any, offscreen: bool = False) -> _CachedNode | None:
    """The window's control-view subtree in one UIA call, or None (then the slow path).
    ``offscreen``: also elements scrolled out of view (heading navigation covers the whole page)."""
    if not FAST_READ or auto is None:
        return None
    element = getattr(root, "Element", None)
    if element is None:
        return None
    try:
        import uiautomation.uiautomation as uia_mod

        ua = uia_mod._AutomationClient.instance().IUIAutomation
        request = ua.CreateCacheRequest()
        for pid in _PROPS.values():
            request.AddProperty(pid)
        for extra in (_IS_DIALOG, _HEADING_LEVEL):
            try:
                request.AddProperty(extra)
            except Exception:
                pass  # older Windows: dialogs are found by AriaRole only, headings by role
        request.TreeScope = 7  # element + children + descendants
        request.TreeFilter = (ua.ControlViewCondition if offscreen else
                              ua.CreateAndCondition(ua.ControlViewCondition,
                                                    ua.CreatePropertyCondition(_PROPS["IsOffscreen"], False)))
        return _CachedNode(element.BuildUpdatedCache(request))
    except Exception as exc:
        log.debug("cached UIA read failed, using the slow walk: %s", exc)
        return None


def _is_dialog(control: Any) -> bool:
    if _safe(lambda: control.IsDialog, False) is True:
        return True
    role = (_safe(lambda: control.AriaRole, "") or "").lower()
    return role in DIALOG_ROLES


_INVISIBLE = dict.fromkeys([0x200B, 0x200C, 0x200D, 0x200E, 0x200F, 0x202A, 0x202B, 0x202C, 0x202D, 0x202E,
                             0x2066, 0x2067, 0x2068, 0x2069, 0xFEFF])  # bidi / zero-width marks


def _clean(text: str | None) -> str:
    return " ".join(str(text or "").translate(_INVISIBLE).split())


class ScreenReader:
    def __init__(
        self,
        ignore_hwnds: set[int] | None = None,
        root_provider: Callable[[], Any | None] | None = None,
    ) -> None:
        """`ignore_hwnds`: Inzwi's own windows (HUD, overlay) to never read.

        `root_provider` (optional, mainly for tests): returns the window control to read,
        overriding the remembered foreground window.
        """
        self._ignore_hwnds: set[int] = set(ignore_hwnds or ())
        self._root_provider = root_provider
        self._own_pid = os.getpid()
        self._last_hwnd: int | None = None
        self._controls: dict[str, Any] = {}
        self._elements: dict[str, UIElement] = {}
        self._window_control: Any | None = None
        self.last_rows: list[str] = []
        self._doc_found = False
        self._doc_items = 0
        self._sleep = time.sleep

    # ------------------------------------------------------------------ window tracking
    def set_target(self, hwnd: int | None) -> None:
        """Point the reader at a window the agent just opened/focused (e.g. Chrome)."""
        if hwnd and not self._is_inzwi_window(int(hwnd)):
            self._last_hwnd = int(hwnd)

    def add_ignored_hwnd(self, hwnd: int) -> None:
        if hwnd:
            self._ignore_hwnds.add(int(hwnd))

    @property
    def last_hwnd(self) -> int | None:
        return self._last_hwnd

    def _is_inzwi_window(self, hwnd: int) -> bool:
        if not hwnd or hwnd in self._ignore_hwnds:
            return True
        return _window_pid(hwnd) == self._own_pid

    def is_inzwi_window(self, hwnd: int) -> bool:
        """True for Inzwi's own windows (HUD, overlays): other modules skip them."""
        return self._is_inzwi_window(hwnd)

    def is_inzwi_at(self, x: int, y: int) -> bool:
        """True when the screen point is on one of Inzwi's own windows (the panel, the corner dot)."""
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            user32.WindowFromPoint.restype = wintypes.HWND
            user32.GetAncestor.restype = wintypes.HWND
            hit = user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
            if not hit:
                return False
            root = user32.GetAncestor(hit, 2)  # GA_ROOT
            return self._is_inzwi_window(int(root or hit)) or self._is_inzwi_window(int(hit))
        except Exception:
            return False

    def remember_foreground_window(self) -> None:
        """Track the last non-Inzwi foreground window handle.

        Cheap (one Win32 call): safe to poll every ~250 ms from a QTimer so the HUD
        taking focus never makes Inzwi read itself."""
        try:
            hwnd = _foreground_hwnd()
            if hwnd and not self._is_inzwi_window(hwnd):
                self._last_hwnd = hwnd
        except Exception as exc:  # pragma: no cover - Win32 failure
            log.warning("remember_foreground_window failed: %s", exc)

    def window_control(self) -> Any | None:
        """The window control read by the last capture (used by the executor for scrolling)."""
        return self._window_control

    def focused_element(self) -> tuple[str, str] | None:
        """(name, control type) of the element with keyboard focus, or None. Sensitive fields come
        back with a redacted name. Read-only. None while Inzwi's own window has the keyboard (the
        user typed a command in the panel): Inzwi never describes itself as "the focus"."""
        if auto is None:
            return None
        try:
            fg = _foreground_hwnd()
            if fg and self._is_inzwi_window(fg):
                return None
            with auto.UIAutomationInitializerInThread(debug=False):
                ctl = auto.GetFocusedControl()
                if ctl is None:
                    return None
                name = _safe(lambda: ctl.Name, "") or ""
                ctype = _safe(lambda: ctl.ControlTypeName, "") or ""
                is_password = bool(_safe(lambda: ctl.IsPassword, False))
                if self.is_sensitive(name, _safe(lambda: ctl.AutomationId, "") or "", is_password):
                    name = REDACTED_PLACEHOLDER
                return name.strip(), ctype
        except Exception as exc:
            log.debug("focused_element failed: %s", exc)
            return None

    def _resolve_root(self) -> Any | None:
        if self._root_provider is not None:
            return self._root_provider()
        if auto is None:
            return None
        if self._last_hwnd is None:
            self.remember_foreground_window()
        if self._last_hwnd is None:
            return None
        root = _safe(lambda: auto.ControlFromHandle(self._last_hwnd))
        if root is None or not _safe(lambda: root.Exists(0, 0), True):
            return None
        return root

    # ------------------------------------------------------------------ capture
    def capture(self) -> ScreenSnapshot:
        """Read the remembered window: depth<=MAX_TREE_DEPTH, redact sensitive fields,
        keep visible useful controls, cap at MAX_ELEMENTS, page text <= MAX_PAGE_TEXT_CHARS.
        Rebuilds the id -> control lookup map. Never raises (returns empty snapshot on error)."""
        self._controls = {}
        self._elements = {}
        self._window_control = None
        self.last_rows = []
        try:
            if auto is not None and self._root_provider is None:
                with auto.UIAutomationInitializerInThread(debug=False):
                    return self._capture_with_retry()
            return self._capture_with_retry()
        except Exception as exc:
            log.warning("capture failed: %s", exc)
            self._controls, self._elements = {}, {}
            return ScreenSnapshot(window_title="")

    def _capture_with_retry(self) -> ScreenSnapshot:
        snap = self._capture_root(self._resolve_root())
        for _ in range(DOCUMENT_RETRIES):
            if not (self._doc_found and self._doc_items == 0):
                break
            log.debug("web document still empty; re-reading")
            self._sleep(DOCUMENT_RETRY_SECONDS)
            snap = self._capture_root(self._resolve_root())
        return snap

    def _capture_root(self, root: Any | None) -> ScreenSnapshot:
        self._controls, self._elements, self.last_rows = {}, {}, []
        self._doc_found, self._doc_items = False, 0
        if root is None:
            return ScreenSnapshot(window_title="")
        self._window_control = root
        title = _clean(_safe(lambda: root.Name, ""))[:MAX_NAME_CHARS]
        walk_root = _cached_tree(root) or root

        dialog_interactive: list[tuple[Any, UIElement]] = []  # an open dialog / menu first...
        dialog_texts: list[tuple[Any, UIElement]] = []
        dialog_parts: list[str] = []
        doc_interactive: list[tuple[Any, UIElement]] = []  # ...then web page content...
        interactive: list[tuple[Any, UIElement]] = []  # ...then app/browser chrome
        texts: list[tuple[Any, UIElement]] = []
        page_parts: list[str] = []  # app / browser chrome text
        doc_parts: list[str] = []  # web page text: goes first
        page_len = 0
        dialog_len = 0  # a dialog late in tree order still gets its text in (own budget)

        for control, in_doc, in_dialog in self._walk(walk_root):
            ctype = _safe(lambda: control.ControlTypeName, "") or ""
            if ctype == "DocumentControl":
                self._doc_found = True
            is_interactive = ctype in INTERACTIVE_TYPES
            if ctype in ROW_TYPES:
                if self._is_visible(control):
                    row = _clean(_safe(lambda: control.Name, ""))
                    if row and not self.is_sensitive(row, "", False) and len(self.last_rows) < 100:
                        self.last_rows.append(row[:300])
                continue
            if not is_interactive and ctype not in TEXT_TYPES:
                continue
            if not self._is_visible(control):
                continue

            name = _clean(_safe(lambda: control.Name, ""))
            automation_id = _clean(_safe(lambda: control.AutomationId, ""))
            is_password = bool(_safe(lambda: control.IsPassword, False))
            sensitive = self.is_sensitive(name, automation_id, is_password)

            parts = dialog_parts if in_dialog else doc_parts if in_doc else page_parts
            used = dialog_len if in_dialog else page_len
            if not sensitive and name and used < MAX_PAGE_TEXT_CHARS and (not parts or parts[-1] != name):
                parts.append(name)  # Chrome often exposes a label twice (link + its text)
                if in_dialog:
                    dialog_len += len(name) + 1
                else:
                    page_len += len(name) + 1

            if not name and (not is_interactive or ctype not in KEEP_UNNAMED):
                continue  # empty text nodes / unnamed buttons are noise
            if in_doc:
                self._doc_items += 1

            element = UIElement(
                id="",
                name=self._redacted_name(name, automation_id) if sensitive else name[:MAX_NAME_CHARS],
                control_type=ctype,
                rect=_rect_of(control),
                is_sensitive=sensitive,
            )
            if is_interactive:
                bucket = dialog_interactive if in_dialog else doc_interactive if in_doc else interactive
                if len(bucket) < MAX_ELEMENTS:
                    bucket.append((control, element))
            else:
                bucket = dialog_texts if in_dialog else texts
                if len(bucket) < MAX_ELEMENTS:
                    bucket.append((control, element))

        if self.last_rows:
            self._doc_items += 1
            if page_len < MAX_PAGE_TEXT_CHARS:
                doc_parts.extend(self.last_rows)
        if dialog_parts:
            dialog_parts.insert(0, "[Open dialog]")
        page_parts = dialog_parts + doc_parts + page_parts
        kept = (dialog_interactive + dialog_texts + doc_interactive + interactive + texts)[:MAX_ELEMENTS]
        elements: list[UIElement] = []
        for idx, (control, element) in enumerate(kept):
            element.id = str(idx)
            self._controls[element.id] = control
            self._elements[element.id] = element
            elements.append(element)

        page_text = "\n".join(page_parts)[:MAX_PAGE_TEXT_CHARS]
        return ScreenSnapshot(window_title=title, elements=elements, page_text=page_text)

    def _walk(self, root: Any) -> Iterator[tuple[Any, bool, bool]]:
        """Depth-first, document order, bounded node budget.
        Yields (control, inside_web_page, inside_dialog).

        Depth <= MAX_TREE_DEPTH from the window; below a DocumentControl (web page / PDF) the
        depth budget restarts at WEB_MAX_DEPTH because page content nests deeply."""
        budget = MAX_NODES_VISITED
        stack: list[tuple[Any, int, int, bool, bool]] = [(root, 0, MAX_TREE_DEPTH, False, False)]
        while stack and budget > 0:
            control, depth, limit, in_doc, in_dialog = stack.pop()
            budget -= 1
            if control is not root:
                in_dialog = in_dialog or _is_dialog(control)
                yield control, in_doc, in_dialog
            if depth >= limit:
                continue
            if not in_doc and _safe(lambda: control.ControlTypeName, "") == "DocumentControl":
                depth, limit, in_doc = 0, WEB_MAX_DEPTH, True
            children = _safe(lambda: control.GetChildren(), []) or []
            for child in reversed(children):
                stack.append((child, depth + 1, limit, in_doc, in_dialog))

    @staticmethod
    def _is_visible(control: Any) -> bool:
        if _safe(lambda: control.IsOffscreen, False):
            return False
        left, top, right, bottom = _rect_of(control)
        return right > left and bottom > top

    @staticmethod
    def _redacted_name(name: str, automation_id: str) -> str:
        return redacted_name(name, automation_id)

    # ------------------------------------------------------------------ lookups
    def get_control(self, element_id: str) -> Any | None:
        """Return the live uiautomation control for an element id from the last capture."""
        node = self._controls.get(str(element_id)) if element_id is not None else None
        return node.control() if isinstance(node, _CachedNode) else node

    def get_element(self, element_id: str) -> UIElement | None:
        """Return the UIElement for an id from the last capture."""
        return self._elements.get(str(element_id)) if element_id is not None else None

    # ------------------------------------------------------------------ headings
    def headings(self) -> list[Heading]:
        """Every heading in the target window, in reading order, including ones scrolled out of
        view: the page's outline for NVDA-style heading navigation. Read-only, never raises.
        ``heading_control(id)`` gives the live control for an id from this list."""
        self._heading_controls = {}
        try:
            if auto is not None and self._root_provider is None:
                with auto.UIAutomationInitializerInThread(debug=False):
                    return self._read_headings()
            return self._read_headings()
        except Exception as exc:
            log.warning("heading read failed: %s", exc)
            return []

    def heading_control(self, heading_id: str) -> Any | None:
        node = getattr(self, "_heading_controls", {}).get(str(heading_id))
        return node.control() if isinstance(node, _CachedNode) else node

    def _read_headings(self) -> list[Heading]:
        root = self._resolve_root()
        if root is None:
            return []
        tree = _cached_tree(root, offscreen=True) or root
        out: list[Heading] = []
        stack, visited = [tree], 0
        while stack and visited < MAX_NODES_VISITED and len(out) < MAX_HEADINGS:
            node = stack.pop()
            visited += 1
            level = heading_level(node)
            if level is not None:
                name = _clean(_safe(lambda: node.Name, ""))[:MAX_NAME_CHARS]
                if name:
                    hid = f"h{len(out)}"
                    offscreen = bool(_safe(lambda: node.IsOffscreen, False))
                    out.append(Heading(hid, name, level, _rect_of(node), offscreen))
                    self._heading_controls[hid] = node
                continue  # a heading's children are its own text
            kids = _safe(lambda: node.GetChildren(), []) or []
            stack.extend(reversed(kids))  # depth-first, document order
        return out

    @staticmethod
    def is_sensitive(name: str, automation_id: str, is_password: bool) -> bool:
        return is_sensitive_field(name, automation_id, is_password)


# ---------------------------------------------------------------------- headings
@dataclass
class Heading:
    """One heading on the page. ``level`` 1..9, or 0 when the app says "heading" without a level."""
    id: str
    name: str
    level: int
    rect: tuple[int, int, int, int] = (0, 0, 0, 0)
    offscreen: bool = False


_LEVEL_IN_TEXT = re.compile(r"heading\s*(?:level\s*)?(\d)", re.I)


def heading_level(node: Any) -> int | None:
    """The heading level of a UIA node: 1..9, 0 for a heading without a level, None if not a heading.
    Uses UIA HeadingLevel first (Chrome, Edge, Firefox, Word), then the ARIA role / localized type."""
    raw = _safe(lambda: node.HeadingLevel, 0) or 0
    try:
        raw = int(raw)
    except (TypeError, ValueError):
        raw = 0
    if 80051 <= raw <= 80059:
        return raw - 80050
    if 1 <= raw <= 9:  # fakes / wrappers that already give the plain level
        return raw
    role = (_safe(lambda: node.AriaRole, "") or "").lower()
    localized = (_safe(lambda: node.LocalizedControlType, "") or "").lower()
    if role == "heading" or localized.startswith("heading"):
        m = _LEVEL_IN_TEXT.search(localized) or _LEVEL_IN_TEXT.search(role)
        return int(m.group(1)) if m else 0
    return None


# ---------------------------------------------------------------------- Win32 helpers
def _foreground_hwnd() -> int:
    if os.name != "nt":
        return 0
    import ctypes

    return int(ctypes.windll.user32.GetForegroundWindow() or 0)


def _window_pid(hwnd: int) -> int:
    if os.name != "nt" or not hwnd:
        return 0
    try:
        import ctypes
        from ctypes import wintypes

        pid = wintypes.DWORD()
        ctypes.windll.user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        return int(pid.value)
    except Exception:
        return 0
