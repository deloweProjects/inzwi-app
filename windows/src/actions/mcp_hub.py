"""MCP (Model Context Protocol) client hub: gives the CAIMEx brain extra tools from MCP servers.

Servers are listed in ``mcp_servers.json`` (project root, or %APPDATA%\\Inzwi\\mcp_servers.json,
or INZWI_MCP_CONFIG). Each enabled server is started over stdio in one background asyncio thread;
its tools are exposed to the brain as ``<server>__<tool>`` through the ``mcp_call`` action.

Safety: a tool runs without asking only when it is read-only (the server's ``readOnlyHint``, the
server's ``"read_only"`` list in the config, or a read-style name such as read_/list_/search_/get_).
Everything else is HIGH risk, so the executor's Safety Lock asks the user to confirm first.

Nothing here raises into the app: a missing ``npx``/``uvx``, a crashing server or a slow tool just
means fewer tools or a FAILED history line.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.safety.tools import tool_is_read_only

log = logging.getLogger("inzwi.mcp")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONNECT_TIMEOUT_S = 60.0  # first `npx -y` run downloads the package
CALL_TIMEOUT_S = 30.0
MAX_RESULT_CHARS = 2000
MAX_DESC_CHARS = 110
SEP = "__"

# Read-only vs changes-something rules live in src/safety/tools.py.


@dataclass
class McpTool:
    server: str
    name: str
    description: str
    schema: dict
    read_only: bool

    @property
    def full_name(self) -> str:
        return f"{self.server}{SEP}{self.name}"

    def signature(self) -> str:
        props = (self.schema or {}).get("properties") or {}
        required = set((self.schema or {}).get("required") or [])
        args = []
        for key, spec in list(props.items())[:8]:
            kind = (spec or {}).get("type", "any") if isinstance(spec, dict) else "any"
            args.append(f"{key}{'' if key in required else '?'}: {kind}")
        desc = " ".join((self.description or "").split())[:MAX_DESC_CHARS]
        flag = "" if self.read_only else " [needs confirm]"
        return f"- {self.full_name}({', '.join(args)}){flag}: {desc}"


@dataclass
class ServerConfig:
    name: str
    command: str
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    tools: list[str] | None = None  # allowlist; None = every tool the server offers
    read_only: list[str] = field(default_factory=list)  # tools that never need confirmation


def config_path() -> Path | None:
    override = os.getenv("INZWI_MCP_CONFIG")
    candidates = [Path(override)] if override else []
    appdata = os.getenv("APPDATA")
    if appdata:
        candidates.append(Path(appdata) / "Inzwi" / "mcp_servers.json")
    candidates.append(PROJECT_ROOT / "mcp_servers.json")
    return next((p for p in candidates if p.is_file()), None)


def _expand(value: str) -> str:
    return os.path.expandvars(os.path.expanduser(value))


def _is_path(arg: str) -> bool:
    return arg.startswith(("~", "%", "$")) or bool(re.match(r"^[A-Za-z]:[\\/]", arg))


def load_config(path: Path | None = None) -> list[ServerConfig]:
    path = path or config_path()
    if path is None:
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        log.warning("bad MCP config %s: %s", path, exc)
        return []
    servers = []
    for name, spec in (data.get("servers") or {}).items():
        if not isinstance(spec, dict) or not spec.get("enabled", True) or not spec.get("command"):
            continue
        raw_args = [str(a) for a in spec.get("args") or []]
        # Folder arguments that don't exist on this PC would make the filesystem server refuse to start.
        args = [str(Path(_expand(a))) if _is_path(a) else _expand(a) for a in raw_args
                if not (spec.get("existing_paths_only") and _is_path(a) and not Path(_expand(a)).exists())]
        servers.append(ServerConfig(
            name=re.sub(r"\W", "_", name),
            command=_expand(str(spec["command"])),
            args=args,
            env={k: _expand(str(v)) for k, v in (spec.get("env") or {}).items()},
            tools=list(spec["tools"]) if isinstance(spec.get("tools"), list) else None,
            read_only=list(spec.get("read_only") or []),
        ))
    return servers


def _is_read_only(cfg: ServerConfig, tool: Any) -> bool:
    ann = getattr(tool, "annotations", None)
    hint = _field(ann, "read_only_hint", "readOnlyHint") if ann is not None else None
    destructive = _field(ann, "destructive_hint", "destructiveHint") if ann is not None else None
    return tool_is_read_only(tool.name, cfg.read_only, hint, destructive)


def _field(obj: Any, snake: str, camel: str) -> Any:
    """mcp 2.x uses snake_case attributes, 1.x camelCase; accept both."""
    value = getattr(obj, snake, None)
    return value if value is not None else getattr(obj, camel, None)


def _result_text(result: Any) -> str:
    parts = []
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        if text:
            parts.append(text)
        elif getattr(block, "type", "") == "image":
            parts.append("[image]")
        elif getattr(block, "resource", None) is not None:
            parts.append(str(getattr(block.resource, "text", "") or "[resource]"))
    structured = _field(result, "structured_content", "structuredContent")
    if not parts and structured:
        parts.append(json.dumps(structured, ensure_ascii=False))
    return "\n".join(parts).strip()


class McpHub:
    """Owns the MCP sessions. ``start()`` returns at once; tools appear as servers connect."""

    def __init__(self, servers: list[ServerConfig] | None = None) -> None:
        self._servers = load_config() if servers is None else servers
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._sessions: dict[str, Any] = {}
        self._tools: dict[str, McpTool] = {}
        self._stop: asyncio.Event | None = None
        self._lock = threading.Lock()
        self.errors: dict[str, str] = {}

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> "McpHub":
        if not self._servers or self._thread is not None:
            return self
        self._thread = threading.Thread(target=self._run_loop, name="inzwi-mcp", daemon=True)
        self._thread.start()
        return self

    def _run_loop(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._main())
        except Exception as exc:  # pragma: no cover - defensive
            log.warning("MCP loop ended: %s", exc)

    async def _main(self) -> None:
        self._stop = asyncio.Event()
        tasks = [asyncio.create_task(self._serve(cfg)) for cfg in self._servers]
        await self._stop.wait()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _serve(self, cfg: ServerConfig) -> None:
        """One task per server: anyio needs its contexts entered and exited in the same task."""
        try:
            import anyio
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
        except Exception as exc:
            self.errors[cfg.name] = f"mcp package missing: {exc}"
            return
        command = shutil.which(cfg.command) or (cfg.command if Path(cfg.command).exists() else None)
        if command is None:
            self.errors[cfg.name] = f"'{cfg.command}' not found (install Node.js / uv)"
            log.info("[mcp] skip %s: %s", cfg.name, self.errors[cfg.name])
            return
        params = StdioServerParameters(command=command, args=cfg.args, env={**os.environ, **cfg.env})
        try:
            async with stdio_client(params, errlog=_devnull()) as (read, write):
                async with ClientSession(read, write) as session:
                    with anyio.fail_after(CONNECT_TIMEOUT_S):  # wraps only the handshake
                        await session.initialize()
                        listed = await session.list_tools()
                    self._register(cfg, session, listed.tools)
                    assert self._stop is not None
                    await self._stop.wait()
        except asyncio.CancelledError:
            pass
        except BaseException as exc:  # noqa: BLE001 - a bad server must never take the app down
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
                exc = exc.exceptions[0]  # anyio wraps the real error in task groups
            self.errors[cfg.name] = f"{type(exc).__name__}: {exc}"
            log.warning("[mcp] %s stopped: %s", cfg.name, self.errors[cfg.name])
        finally:
            with self._lock:
                self._sessions.pop(cfg.name, None)
                for key in [k for k, t in self._tools.items() if t.server == cfg.name]:
                    del self._tools[key]

    def _register(self, cfg: ServerConfig, session: Any, tools: list) -> None:
        with self._lock:
            self._sessions[cfg.name] = session
            for tool in tools:
                if cfg.tools is not None and tool.name not in cfg.tools:
                    continue
                t = McpTool(cfg.name, tool.name, tool.description or "", _field(tool, "input_schema", "inputSchema") or {},
                            _is_read_only(cfg, tool))
                self._tools[t.full_name] = t
            count = sum(1 for t in self._tools.values() if t.server == cfg.name)
        log.info("[mcp] %s connected (%d tools)", cfg.name, count)

    def stop(self) -> None:
        if self._loop is not None and self._stop is not None:
            self._loop.call_soon_threadsafe(self._stop.set)

    # ------------------------------------------------------------------ tools
    @property
    def tools(self) -> dict[str, McpTool]:
        with self._lock:
            return dict(self._tools)

    def get(self, full_name: str) -> McpTool | None:
        return self.tools.get((full_name or "").strip())

    def catalog(self) -> str:
        """Prompt text listing every tool (empty when no server is connected)."""
        tools = self.tools
        if not tools:
            return ""
        return "\n".join(t.signature() for t in sorted(tools.values(), key=lambda t: t.full_name))

    def is_read_only(self, full_name: str) -> bool:
        tool = self.get(full_name)
        return bool(tool and tool.read_only)

    def call(self, full_name: str, args: dict | None = None, timeout: float = CALL_TIMEOUT_S) -> tuple[bool, str]:
        """Run a tool synchronously. Returns (ok, text) and never raises."""
        tool = self.get(full_name)
        if tool is None:
            return False, f"there is no tool called '{full_name}'"
        session = self._sessions.get(tool.server)
        if session is None or self._loop is None:
            return False, f"the {tool.server} tools are not connected"
        try:
            fut = asyncio.run_coroutine_threadsafe(session.call_tool(tool.name, args or {}), self._loop)
            result = fut.result(timeout)
        except Exception as exc:
            log.warning("[mcp] %s failed: %s", full_name, exc)
            return False, f"{type(exc).__name__}: {exc}"[:300]
        text = _result_text(result)[:MAX_RESULT_CHARS]
        ok = not _field(result, "is_error", "isError")
        log.info("[mcp] %s -> %s (%d chars)", full_name, "OK" if ok else "ERROR", len(text))
        return ok, text or ("done" if ok else "the tool reported an error")


def describe_call(full_name: str, args: dict | None = None) -> str:
    """Plain spoken words for a tool call, e.g. 'write file inzwi-test.txt' (for the Safety Lock)."""
    name = full_name.split(SEP, 1)[-1].replace("_", " ").strip()
    args = args or {}
    target = ""
    def last_part(value: Any) -> str:
        parts = [p for p in re.split(r"[\\/]", str(value)) if p]
        return parts[-1] if parts else str(value)

    for key in ("path", "destination", "source", "url", "name", "title"):
        if args.get(key):
            target = last_part(args[key])
            break
    if full_name.endswith("move_file") and args.get("destination"):
        target = f"{last_part(args.get('source', ''))} to {last_part(args['destination'])}"
    return f"{name} {target}".strip()


def _devnull() -> Any:
    """Server stderr would otherwise spam the console (or crash a windowed exe with no console)."""
    return open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115 - lives as long as the process
