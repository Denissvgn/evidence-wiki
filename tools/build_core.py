#!/usr/bin/env python3
"""Build the ``evidence-wiki-core`` distribution from the workspace scripts.

The flat scripts in ``workspace-template/scripts/`` stay the single source of
truth. ``tools/core-distribution/`` holds only metadata; its ``module-map.json``
lists the scripts that ship and the public modules over them. Each script becomes
a private module of the same name, with its sibling imports made relative and
every other byte unchanged; each public module is a generated re-export. The
files in ``tools/core-distribution/package/`` are the hand-written part of the
package. The generated ``_build`` module records which script source was built.

The command ``python -m evidence_wiki_core`` describes its operations. The build
runs it from the planned tree, in a temporary folder outside the repository, and
ships the answer as ``operations.json`` for hosts that do not run Python.

Usage:

    python3 tools/build_core.py --check          # validate, write nothing
    python3 tools/build_core.py --tree DIR       # write the build tree into a new or empty DIR
    python3 tools/build_core.py --outdir DIR     # build the wheel and source archive into DIR

``--outdir`` needs ``build`` and the pinned ``hatchling`` in this interpreter.
"""

from __future__ import annotations

import argparse
import ast
import codecs
import functools
import json
import keyword
import os
import re
import runpy
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = "workspace-template/scripts"
DISTRIBUTION = "tools/core-distribution"
PACKAGE = "evidence_wiki_core"
PACKAGE_FILES = f"{DISTRIBUTION}/package"
# What the package folder must hold; it may hold further modules.
REQUIRED_PACKAGE_FILES = ("__init__.py", "__main__.py", "py.typed")
# The generated module that records what was built.
BUILD_MODULE = "_build"
# The generated file that holds what the command's ``describe`` answers.
OPERATIONS_FILE = "operations.json"
# How long the command may take to describe itself.
DESCRIBE_SECONDS = 60
# The script that declares the snapshot contracts a build verifies.
VERIFIER_STEM = "_snapshot_verifier"
SNAPSHOT_CONTRACT_PREFIX = "evidence-snapshot-contract/"
# ``evidence_wiki.contract()`` computes the same digest with the same function.
SOURCE_DIGEST = runpy.run_path(str(REPO_ROOT / "src/evidence_wiki/_core_source.py"))["source_digest"]
MAP_SCHEMA = "evidence-core-module-map/v1"
# The one script that may name the packet engine; it imports it by name at run time.
ENGINE_STEM = "_packet_engine"
ENGINE_PACKAGE = "llm_wiki_engine"
ENGINE_DISTRIBUTION = "llm-wiki-engine"
# Imports that need an installed distribution; ``zoneinfo`` needs zone data, which not every system has.
IMPORT_NEEDS = {"yaml": "pyyaml", ENGINE_PACKAGE: ENGINE_DISTRIBUTION, "zoneinfo": "tzdata"}
THIRD_PARTY_ALLOWED = ("yaml",)
# The public names that differ from the script's own name; any other difference is a wrong map entry.
RENAMED = {
    ("quotes", "resolve_location_hint"): ("_core_quotes", "resolve_anchor"),
    ("structured", "anchor_value_matches"): ("_core_structured", "expected_matches"),
}
# A fixed time for archive members, whatever the caller's environment says.
SOURCE_DATE_EPOCH = "1580601600"


class Refusal(Exception):
    """The inputs cannot be built; ``problems`` says why."""

    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    keys = [key for key, _ in pairs]
    repeated = sorted({key for key in keys if keys.count(key) > 1})
    if repeated:
        raise ValueError(f"duplicate name {', '.join(repeated)}")
    return dict(pairs)


def load_map(root: Path) -> dict:
    path = root / DISTRIBUTION / "module-map.json"
    try:
        document = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_keys)
        valid = (document["schema_version"] == MAP_SCHEMA
                 and all(isinstance(stem, str) for stem in document["scripts"])
                 # The summary becomes a docstring, so it must not end or escape one.
                 and all(re.fullmatch(r'[^"\\\n]+', module["summary"])
                         and (module["extra"] is None or isinstance(module["extra"], str))
                         and module["names"]
                         and all(name.isidentifier() and len(target) == 2 and all(isinstance(part, str) for part in target)
                                 for name, target in module["names"].items())
                         for module in document["modules"].values()))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise Refusal([f"{DISTRIBUTION}/module-map.json: unreadable: {error}"]) from error
    if not valid:
        raise Refusal([f"{DISTRIBUTION}/module-map.json: not a {MAP_SCHEMA} document"])
    return document


def _nested_imports(tree: ast.Module) -> set[int]:
    """Identities of the import statements inside a function or class body."""
    scopes = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    return {id(node) for scope in ast.walk(tree) if isinstance(scope, scopes)
            for node in ast.walk(scope) if isinstance(node, (ast.Import, ast.ImportFrom))}


def inspect_script(stem: str, source: bytes, siblings: set[str]) -> tuple[list[ast.stmt], set[str], set[str], list[str]]:
    """Return the sibling imports to rewrite, the siblings, the distributions needed and the problems."""
    try:
        if source.startswith(codecs.BOM_UTF8):
            raise ValueError("starts with a byte order mark")
        source.decode("utf-8")
        tree = ast.parse(source)
    except (SyntaxError, ValueError) as error:
        return [], set(), set(), [f"{stem}.py: cannot be parsed: {error}"]
    top, nested = {id(node) for node in tree.body}, _nested_imports(tree)
    rewrites, used, needs, problems = [], set(), set(), []
    if stem == ENGINE_STEM:
        needs.add(ENGINE_DISTRIBUTION)
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == "__import__":
            problems.append(f"{stem}.py:{node.lineno}: dynamic import")
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        where = f"{stem}.py:{node.lineno}"
        if isinstance(node, ast.ImportFrom):
            if node.level:
                problems.append(f"{where}: relative import")
                continue
            modules = [node.module]
        else:
            modules = [alias.name for alias in node.names]
        roots = [module.split(".")[0] for module in modules]
        needs.update(IMPORT_NEEDS[root] for root in roots if root in IMPORT_NEEDS)
        # A module loaded by name keeps its flat name, which the package does not have.
        if stem != ENGINE_STEM and "importlib" in roots:
            problems.append(f"{where}: dynamic import")
        outside = [root for root in roots
                   if root in siblings or (root != "__future__" and root not in sys.stdlib_module_names)]
        if not outside:
            continue
        if len(modules) > 1:
            problems.append(f"{where}: one statement imports several modules; import each on its own line")
            continue
        root, module = roots[0], modules[0]
        if any(alias.name == "*" for alias in node.names):
            problems.append(f"{where}: star import of {module}")
        elif root == ENGINE_PACKAGE and root not in siblings:
            if stem != ENGINE_STEM:
                problems.append(f"{where}: only {ENGINE_STEM}.py may import {ENGINE_PACKAGE}")
        elif module != root:
            problems.append(f"{where}: dotted import of {module}")
        elif root in siblings:
            if id(node) not in top:
                problems.append(f"{where}: import of {module} is not a top-level statement")
            else:
                used.add(root)
                rewrites.append(node)
        elif root not in THIRD_PARTY_ALLOWED:
            problems.append(f"{where}: third-party import of {module}")
        elif id(node) in nested:
            problems.append(f"{where}: import of {module} inside a function or class")
    return rewrites, used, needs, problems


def rewrite(stem: str, source: bytes, rewrites: list[ast.stmt]) -> bytes:
    """Make the given sibling imports relative by inserting bytes; refuse any other difference."""
    starts = [0]
    for line in source.splitlines(keepends=True):
        starts.append(starts[-1] + len(line))
    insertions = []
    for node in rewrites:
        start = starts[node.lineno - 1] + node.col_offset
        if isinstance(node, ast.Import):
            insertions.append((start, b"from . "))
            continue
        head = re.compile(rb"from[ \t]+(?=" + node.module.encode() + rb")").match(source, start)
        if head is None:
            raise Refusal([f"{stem}.py:{node.lineno}: cannot rewrite the import of {node.module}"])
        insertions.append((head.end(), b"."))
    result = source
    for offset, text in sorted(insertions, reverse=True):
        result = result[:offset] + text + result[offset:]

    expected, targets = ast.parse(source), {(node.lineno, node.col_offset) for node in rewrites}
    for index, node in enumerate(expected.body):
        if (node.lineno, node.col_offset) in targets:
            module = node.module if isinstance(node, ast.ImportFrom) else None
            expected.body[index] = ast.ImportFrom(module=module, names=node.names, level=1)
    if ast.dump(expected) != ast.dump(ast.parse(result)):
        raise Refusal([f"{stem}.py: rewriting changed more than the sibling imports"])
    return result


def module_names(source: bytes) -> tuple[set[str], set[str]]:
    """Return the names a script always defines itself, and every name it may bind at module level."""
    defined: set[str] = set()
    bound: set[str] = set()
    deleted: set[str] = set()
    body = ast.parse(source).body
    top, pending = {id(node) for node in body}, list(body)
    while pending:
        node = pending.pop()
        names: set[str] = set()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names = {node.name}
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            bound.update(alias.asname or alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target] if node.value else []
            names = {part.id for target in targets for part in ast.walk(target)
                     if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Store)}
        elif isinstance(node, ast.Delete):
            deleted.update(target.id for target in node.targets if isinstance(target, ast.Name))
        else:
            pending.extend(child for child in ast.iter_child_nodes(node)
                           if isinstance(child, (ast.stmt, ast.excepthandler)))
        bound |= names
        if id(node) in top:
            defined |= names
    return defined - deleted, bound - deleted


def _distribution_name(specifier: str) -> str:
    return re.match(r"[A-Za-z0-9._-]*", specifier).group().lower().replace("_", "-")


def _engine_version(source: bytes) -> str | None:
    for node in ast.parse(source).body:
        if (isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant)
                and any(isinstance(target, ast.Name) and target.id == "ENGINE_VERSION" for target in node.targets)):
            return node.value.value
    return None


def _snapshot_contracts(source: bytes) -> tuple[list[str], list[str]]:
    """Return the snapshot contracts a script declares, and the names of contract constants that hold something else."""
    contracts, others = [], []
    for node in ast.parse(source).body:
        if not isinstance(node, ast.Assign | ast.AnnAssign):
            continue
        for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
            if not isinstance(target, ast.Name) or not (target.id == "CONTRACT" or target.id.endswith("_CONTRACT")):
                continue
            value = node.value.value if isinstance(node.value, ast.Constant) else None
            if isinstance(value, str) and value.startswith(SNAPSHOT_CONTRACT_PREFIX):
                contracts.append(value)
            else:
                others.append(target.id)
    return sorted(contracts), others


def _foreign_imports(source: bytes, siblings: set[str], package: set[str] | None) -> list[str]:
    """Imports of a hand-written package file that are neither standard library nor in the package."""
    foreign = set()
    # ``package`` holds the names that ``__init__.py`` defines, which ``from . import`` reaches too.
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names, known = [alias.name for alias in node.names], sys.stdlib_module_names
        elif isinstance(node, ast.ImportFrom) and node.level:
            names, known = [node.module], siblings
            if not node.module:
                names = [alias.name for alias in node.names]
                # Without a readable ``__init__.py``, which is reported itself, its names cannot be checked.
                known = siblings | (set(names) if package is None else package)
            if node.level > 1:
                known = frozenset()
        elif isinstance(node, ast.ImportFrom):
            names, known = [node.module], sys.stdlib_module_names | {"__future__"}
        else:
            continue
        foreign.update(name for name in names if name.split(".")[0] not in known)
    return sorted(foreign)


def package_files(root: Path, scripts: set[str], public: set[str]) -> tuple[dict[str, bytes], list[str]]:
    """Return the hand-written package files and what is wrong with them."""
    files, problems = {}, []
    directory = root / PACKAGE_FILES
    generated = scripts | public | {BUILD_MODULE}
    siblings = generated | {path.stem for path in directory.glob("*.py")}
    try:
        package = module_names((directory / "__init__.py").read_bytes())[0]
    except (OSError, SyntaxError, ValueError):
        package = None  # reported below as missing or as a file that cannot be compiled
    for path in sorted(directory.iterdir() if directory.is_dir() else ()):
        where = f"{PACKAGE_FILES}/{path.name}"
        if path.name == "__pycache__":
            continue
        if not path.is_file() or (path.suffix != ".py" and path.name != "py.typed"):
            problems.append(f"{where}: unexpected; the folder holds Python modules and py.typed")
            continue
        files[path.name] = path.read_bytes()
        if path.suffix != ".py":
            continue
        if not path.stem.isidentifier():
            problems.append(f"{where}: not a module name")
        # Some file systems treat names that differ only by case as one file.
        if path.stem.casefold() in {name.casefold() for name in generated}:
            problems.append(f"{where}: collides with a script, a public module or a generated module")
        try:
            compile(files[path.name], where, "exec", dont_inherit=True)
            _, bound = module_names(files[path.name])
        except (SyntaxError, ValueError) as error:
            problems.append(f"{where}: cannot be compiled: {error}")
            continue
        problems += [f"{where}: imports {name}, which is neither standard library nor in the package"
                     for name in _foreign_imports(files[path.name], siblings, package)]
        if path.name == "__init__.py":
            problems += [f"{where}: defines {name}, which collides with a generated name"
                         for name in sorted(bound & (generated | {"__version__"}))]
    problems += [f"{PACKAGE_FILES}/{name}: missing" for name in REQUIRED_PACKAGE_FILES if name not in files]
    return files, problems


def metadata_problems(root: Path, core: dict, engine_version: str | None) -> list[str]:
    """Differences between the distribution's pyproject, the repository's and the engine pin."""
    repository = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    project, problems = core["project"], []
    where = f"{DISTRIBUTION}/pyproject.toml"
    if project["name"] != "evidence-wiki-core":
        problems.append(f"{where}: the distribution must be named evidence-wiki-core")
    if project.get("dependencies"):
        problems.append(f"{where}: the base install must have no dependencies")
    if project["requires-python"] != repository["project"]["requires-python"]:
        problems.append(f"{where}: requires-python differs from the root pyproject")
    if core["build-system"]["requires"] != repository["build-system"]["requires"]:
        problems.append(f"{where}: the build requirement differs from the root pyproject")
    for extra, specifiers in project.get("optional-dependencies", {}).items():
        for specifier in specifiers:
            if _distribution_name(specifier) == ENGINE_DISTRIBUTION:
                if specifier != f"{ENGINE_DISTRIBUTION}=={engine_version}":
                    problems.append(f"{where}: extra {extra!r} pins {specifier!r}, "
                                    f"but {ENGINE_STEM}.py accepts only version {engine_version}")
            if specifier not in repository["project"]["dependencies"]:
                problems.append(f"{where}: extra {extra!r} has {specifier!r}, which is not a root pyproject dependency")
    return problems


def public_module(public: str, module: dict, third_party: list[str]) -> bytes:
    """Re-export the module's names; name the extra when one of its ``third_party`` imports is not installed."""
    lines = [f'"""{module["summary"]}']
    if module["extra"]:
        lines += ["", f'Needs the ``{module["extra"]}`` extra of ``evidence-wiki-core``.']
    lines += ['"""', ""]
    imports = [f"from .{stem} import {name}" + ("" if alias == name else f" as {alias}")
               for alias, (stem, name) in module["names"].items()]
    if third_party:
        missing = f"install evidence-wiki-core[{module['extra']}]"
        lines += [
            "try:",
            *(f"    {line}" for line in imports),
            "except ModuleNotFoundError as error:",
            f"    if error.name not in {{{', '.join(map(json.dumps, third_party))}}}:",
            "        raise",
            "    raise ModuleNotFoundError(",
            f'        f"No module named {{error.name!r}}, which {PACKAGE}.{public} needs; {missing}",',
            "        name=error.name,",
            "    ) from error",
        ]
    else:
        lines += imports
    lines += ["", "__all__ = [", *(f"    {json.dumps(alias)}," for alias in sorted(module["names"])), "]", ""]
    return "\n".join(lines).encode("utf-8")


def build_module(version: str, digest: str, contracts: list[str]) -> bytes:
    lines = ['"""What this build was generated from; written by ``tools/build_core.py``."""', "",
             f"VERSION = {json.dumps(version)}", f"SOURCE_DIGEST = {json.dumps(digest)}", "SNAPSHOT_CONTRACTS = (",
             *(f"    {json.dumps(contract)}," for contract in contracts), ")", ""]
    return "\n".join(lines).encode("utf-8")


@functools.lru_cache(maxsize=4)  # one plan is made many times, and an equal tree gives an equal answer
def _described_operations(files: tuple[tuple[str, bytes], ...]) -> bytes:
    """What ``describe`` of the command in these files of a build tree answers, as canonical JSON."""
    program = ("import runpy, sys; sys.path.insert(0, sys.argv.pop(1)); "
               f"runpy.run_module({PACKAGE!r}, run_name='__main__', alter_sys=True)")
    with tempfile.TemporaryDirectory(prefix="evidence-wiki-core-describe-") as directory:
        source = Path(directory).resolve()
        if source.is_relative_to(REPO_ROOT):
            raise Refusal([f"{source}: the temporary directory must be outside the repository"])
        write_tree(dict(files), source)
        try:
            completed = subprocess.run(  # noqa: S603 -- this interpreter, isolated, on the files that were just planned.
                [sys.executable, "-I", "-S", "-B", "-c", program, str(source)], cwd=source, env={}, check=False,
                input=b'{"operation":"describe","request":{}}', capture_output=True, timeout=DESCRIBE_SECONDS)
        except subprocess.TimeoutExpired:
            raise _undescribed(f"it did not end within {DESCRIBE_SECONDS} seconds") from None
    errors = completed.stderr.decode("utf-8", "replace").strip().splitlines()
    if completed.returncode != 0:
        said = errors or completed.stdout.decode("utf-8", "replace").strip().splitlines()
        raise _undescribed(f"exit code {completed.returncode}: {said[-1] if said else 'no output'}")
    if completed.stderr:
        raise _undescribed(f"it wrote to standard error: {errors[-1] if errors else 'blank lines'}")
    try:
        result = json.loads(completed.stdout)["result"]
        refused = result["refusal"]
        operations = None if refused is not None else result["operations"]
    except (ValueError, KeyError, TypeError) as error:
        raise _undescribed(f"its output is not the answer of describe: {type(error).__name__}: {error}") from error
    if refused is not None:
        raise _undescribed(f"it refused: {json.dumps(refused)}")
    if not operations:
        raise _undescribed("it names no operation")
    # The same form as ``canonical_bytes``, which the command itself writes.
    return (json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")


def _undescribed(why: str) -> Refusal:
    return Refusal([f"{PACKAGE}/{OPERATIONS_FILE}: the command cannot describe itself, {why}"])


def plan(root: Path = REPO_ROOT) -> dict[str, bytes]:
    """Return the build tree as ``path: bytes``, or raise :class:`Refusal` with every problem found."""
    module_map = load_map(root)
    scripts_dir = root / SCRIPTS
    siblings = {path.stem for path in scripts_dir.glob("*.py")}
    core = tomllib.loads((root / DISTRIBUTION / "pyproject.toml").read_text(encoding="utf-8"))
    extras = {extra: {_distribution_name(specifier) for specifier in specifiers}
              for extra, specifiers in core["project"].get("optional-dependencies", {}).items()}
    mapped, modules = module_map["scripts"], module_map["modules"]
    problems = [f"module-map.json: duplicate script {stem}" for stem in sorted({s for s in mapped if mapped.count(s) > 1})]

    sources, imports, needs, rewrites, definitions, bindings = {}, {}, {}, {}, {}, {}
    for stem in dict.fromkeys(mapped):
        path = scripts_dir / f"{stem}.py"
        if not stem.isidentifier() or not path.is_file():
            problems.append(f"module-map.json: script {stem} is missing from {SCRIPTS}")
            continue
        sources[stem] = path.read_bytes()
        rewrites[stem], imports[stem], needs[stem], found = inspect_script(stem, sources[stem], siblings)
        problems += found
        try:
            definitions[stem], bindings[stem] = module_names(sources[stem])
        except (SyntaxError, ValueError):
            pass  # already reported as unparseable
        problems += [f"{stem}.py imports {other}, which module-map.json does not list"
                     for other in sorted(imports[stem] - set(mapped))]

    problems += [f"{stem}.py:{node.lineno}: {node.module}.py does not define {alias.name}"
                 for stem, nodes in rewrites.items() for node in nodes if isinstance(node, ast.ImportFrom)
                 for alias in node.names if node.module in bindings and alias.name not in bindings[node.module]]

    reached: set[str] = set()
    for public, module in modules.items():
        if not public.isidentifier() or keyword.iskeyword(public) or public.startswith("_"):
            problems.append(f"module-map.json: {public!r} cannot be a public module name")
        closure, pending = set(), [stem for stem, _ in module["names"].values()]
        while pending:
            stem = pending.pop()
            if stem in sources and stem not in closure:
                closure.add(stem)
                pending += imports[stem]
        reached |= closure
        for name, (stem, original) in module["names"].items():
            if stem not in mapped:
                problems.append(f"{public}.{name}: script {stem} is not listed in module-map.json")
            elif stem in definitions and original not in definitions[stem]:
                problems.append(f"{public}.{name}: {stem}.py does not define {original}")
            elif name != original and RENAMED.get((public, name)) != (stem, original):
                problems.append(f"{public}.{name}: is not the name of {stem}.{original}, and build_core.py lists "
                                "no such renaming")
        if module["extra"] is not None and module["extra"] not in extras:
            problems.append(f"{public}: extra {module['extra']!r} is not declared in the distribution's pyproject")
            continue
        for stem in sorted(closure):
            for missing in sorted(needs[stem] - extras.get(module["extra"], set())):
                problems.append(f"{public}: {stem}.py needs {missing}, which "
                                + (f"extra {module['extra']!r}" if module["extra"] else "the base install")
                                + " does not provide")
    problems += [f"{stem}.py: no public module reaches it" for stem in sorted(set(sources) - reached)]
    engine = scripts_dir / f"{ENGINE_STEM}.py"
    problems += metadata_problems(root, core, _engine_version(engine.read_bytes()) if engine.is_file() else None)
    handwritten, found = package_files(root, siblings, set(modules))
    problems += found
    contracts = []
    if VERIFIER_STEM in definitions:
        contracts, others = _snapshot_contracts(sources[VERIFIER_STEM])
        problems += [f"{VERIFIER_STEM}.py: {name} is not the text of a snapshot contract" for name in others]
        if not contracts:
            problems.append(f"{VERIFIER_STEM}.py: declares no snapshot contract")
    if problems:
        raise Refusal(problems)

    tree = {name: (root / DISTRIBUTION / name).read_bytes() for name in ("pyproject.toml", "README.md", "CHANGELOG.md")}
    tree["LICENSE"] = (root / "LICENSE").read_bytes()
    tree.update((f"{PACKAGE}/{name}", content) for name, content in handwritten.items())
    # The version has one source, the distribution's pyproject.
    version = core["project"]["version"]
    tree[f"{PACKAGE}/__init__.py"] += f'\n__version__ = {json.dumps(version)}\n'.encode()
    tree[f"{PACKAGE}/{BUILD_MODULE}.py"] = build_module(version, SOURCE_DIGEST(sources), contracts)
    for stem, source in sources.items():
        tree[f"{PACKAGE}/{stem}.py"] = rewrite(stem, source, rewrites[stem])
    for public, module in modules.items():
        # What the module's extra installs that is imported by name; ``tzdata`` is only read by ``zoneinfo``.
        third_party = sorted(name for name, distribution in IMPORT_NEEDS.items()
                             if distribution in extras.get(module["extra"], ()) and name not in sys.stdlib_module_names)
        tree[f"{PACKAGE}/{public}.py"] = public_module(public, module, third_party)
    for path, content in tree.items():
        if path.endswith(".py"):
            try:
                compile(content, path, "exec", dont_inherit=True)
            except (SyntaxError, ValueError) as error:
                problems.append(f"{path}: the generated module does not compile: {error}")
    if problems:
        raise Refusal(problems)
    package = tuple(sorted((path, content) for path, content in tree.items() if path.startswith(f"{PACKAGE}/")))
    tree[f"{PACKAGE}/{OPERATIONS_FILE}"] = _described_operations(package)
    return tree


def write_tree(tree: dict[str, bytes], directory: Path) -> None:
    if directory.exists() and (not directory.is_dir() or any(directory.iterdir())):
        raise Refusal([f"{directory}: the build tree needs a new or empty directory"])
    for relative, content in tree.items():
        target = directory / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)


def build(tree: dict[str, bytes], outdir: Path, root: Path = REPO_ROOT) -> None:
    """Build the wheel and the source archive of ``tree`` into ``outdir``."""
    outdir = outdir.resolve()
    environment = {key: value for key, value in os.environ.items()
                   if not key.startswith(("HATCH_", "PYTHON"))}
    environment["SOURCE_DATE_EPOCH"] = SOURCE_DATE_EPOCH
    with tempfile.TemporaryDirectory(prefix="evidence-wiki-core-") as directory:
        source = Path(directory).resolve() / "tree"
        if source.is_relative_to(root.resolve()):
            raise Refusal([f"{source}: the temporary directory must be outside the repository"])
        write_tree(tree, source)
        # hatchling copies the nearest ignore file above the project into the source archive; stop that search here.
        for boundary in (".git", ".hg"):
            (source / boundary).mkdir()
        subprocess.run(  # noqa: S603 -- this interpreter and fixed arguments.
            [sys.executable, "-I", "-m", "build", "--no-isolation", "--sdist", "--wheel", "--outdir", str(outdir),
             str(source)], cwd=directory, env=environment, check=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the evidence-wiki-core distribution from the workspace scripts.")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true", help="Validate the module map and scripts; write nothing.")
    action.add_argument("--tree", type=Path, help="Write the build tree into a new or empty directory.")
    action.add_argument("--outdir", type=Path, help="Build the wheel and source archive into this directory.")
    args = parser.parse_args(argv)

    try:
        tree = plan()
        if args.tree is not None:
            write_tree(tree, args.tree)
            print(f"Wrote the build tree to {args.tree}.")
        elif args.outdir is not None:
            build(tree, args.outdir)
        else:
            print("The core distribution can be built from the workspace scripts.")
    except Refusal as refusal:
        print("The core distribution cannot be built:")
        for problem in refusal.problems:
            print(f"  - {problem}")
        return 1
    except subprocess.CalledProcessError as error:
        print(f"The build failed with exit code {error.returncode}.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
