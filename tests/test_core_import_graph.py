"""Core stems import only core stems, and the core stems do not import each other in a cycle."""

from __future__ import annotations

import ast
from pathlib import Path

from tests.test_core_layering import WHOLE_CORE_STEMS

SCRIPTS = Path(__file__).resolve().parents[1] / "workspace-template" / "scripts"


def sibling_imports(source: str, siblings: set[str]) -> set[str]:
    """The stems of ``siblings`` that ``source`` imports, wherever in the module the import stands."""
    found = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.add(node.module.split(".")[0])
    return found & siblings


def violations(sources: dict[str, str], core: set[str]) -> tuple[list[str], list[str]]:
    """Core-to-engine imports, and the first import cycle among the core stems, if any."""
    graph = {stem: sibling_imports(sources[stem], set(sources)) for stem in sorted(core)}
    engine = [f"{stem} imports {other}" for stem, others in graph.items() for other in sorted(others - core)]
    state: dict[str, int] = {}
    cycle: list[str] = []

    def visit(stem: str, path: list[str]) -> None:
        state[stem] = 1
        for other in sorted(graph[stem] & core):
            if cycle:
                return
            if state.get(other) == 1:
                cycle.extend(path[path.index(other):] + [stem, other] if other in path else [stem, other])
                return
            if other not in state:
                visit(other, [*path, stem])
        state[stem] = 2

    for stem in graph:
        if stem not in state and not cycle:
            visit(stem, [])
    return engine, cycle


def test_core_stems_import_only_core_stems_and_form_no_cycle():
    sources = {path.stem: path.read_text(encoding="utf-8") for path in SCRIPTS.glob("*.py")}
    core = set(WHOLE_CORE_STEMS) | {stem for stem in sources if stem.startswith("_core_")}
    assert core <= set(sources)
    engine, cycle = violations(sources, core)
    assert engine == [], engine
    assert cycle == [], " -> ".join(cycle)


def test_the_check_reports_a_cycle_and_a_core_import_of_an_engine_stem():
    cyclic = {"_core_a": "import _core_b\n", "_core_b": "from _core_c import x\n", "_core_c": "def f():\n    import _core_a\n"}
    engine, cycle = violations(cyclic, set(cyclic))
    assert engine == [] and cycle and cycle[0] == cycle[-1]
    leaking = {"_core_a": "from _engine_part import x\n", "_engine_part": "import _core_a\n"}
    engine, cycle = violations(leaking, {"_core_a"})
    assert engine == ["_core_a imports _engine_part"] and cycle == []
    clean = {"_core_a": "import _core_b\n", "_core_b": "import os\n"}
    assert violations(clean, set(clean)) == ([], [])
