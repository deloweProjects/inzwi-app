"""Module boundaries (docs/MODULES.md). If this fails, you reached into a module you may not use:
go through a module you're allowed to import, or move the code. Do not loosen the rules here
without updating docs/MODULES.md and agreeing it with the maintainers."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"

# module -> modules it may import (itself is always allowed). Mirrors docs/MODULES.md.
ALLOWED: dict[str, set[str]] = {
    "core": set(),
    "providers": {"core"},
    "safety": {"core"},
    "language": {"core"},
    "speech": {"core"},
    "screen": {"core", "safety"},
    "actions": {"core", "screen", "safety"},
    "memory": {"core"},
    "control": {"core", "screen", "actions", "safety"},
    "skills": {"core", "screen", "actions", "safety"},
    "brain": {"core", "providers", "screen", "actions", "memory", "control", "safety", "language", "sight"},
    "conversation": {"core"},
    "sight": {"core"},
    "ui": {"core"},
    "appui": {"core"},
}
APP_FILES = {"main.py", "__init__.py"}  # src/main.py is the app layer: it wires every module


def _src_imports(path: Path) -> set[str]:
    """Top-level module names this file imports from src (lazy imports inside functions count)."""
    out: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            parts = node.module.split(".")
            if parts[0] == "src":
                if len(parts) > 1:
                    out.add(parts[1])
                else:  # from src import x
                    out.update(a.name for a in node.names)
        elif isinstance(node, ast.Import):
            for a in node.names:
                parts = a.name.split(".")
                if parts[0] == "src" and len(parts) > 1:
                    out.add(parts[1])
    return out


def test_every_source_file_belongs_to_a_module() -> None:
    stray = [p.name for p in SRC.glob("*.py") if p.name not in APP_FILES]
    assert not stray, f"put these in a module folder (docs/MODULES.md): {stray}"
    folders = {p.name for p in SRC.iterdir() if p.is_dir() and not p.name.startswith("__")}
    assert folders == set(ALLOWED), f"module folders must match docs/MODULES.md: {sorted(folders ^ set(ALLOWED))}"


@pytest.mark.parametrize("module", sorted(ALLOWED))
def test_module_imports_only_what_it_may(module: str) -> None:
    bad: list[str] = []
    for path in (SRC / module).rglob("*.py"):
        for dep in _src_imports(path) - ALLOWED[module] - {module}:
            bad.append(f"{path.relative_to(SRC)} imports src.{dep}")
    assert not bad, f"{module} may only import {sorted(ALLOWED[module]) or 'nothing else'}:\n" + "\n".join(bad)


@pytest.mark.parametrize("module", sorted(ALLOWED))
def test_each_module_has_a_readme(module: str) -> None:
    assert (SRC / module / "README.md").exists(), f"src/{module}/README.md is missing (see docs/MODULES.md)"
