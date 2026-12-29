"""The ``evidence-wiki-core`` distribution is generated from the workspace scripts and nothing else."""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path

import pytest

import evidence_wiki
from evidence_wiki import _core_source
from tests._script_loader import load_module, load_module_uncached
from tests.test_core_layering import WHOLE_CORE_STEMS

ROOT = Path(__file__).resolve().parents[1]
TOOL = load_module("build_core_under_test", ROOT / "tools/build_core.py")
SCRIPTS = ROOT / TOOL.SCRIPTS
MAP = TOOL.load_map(ROOT)
PYPROJECT = f"{TOOL.DISTRIBUTION}/pyproject.toml"
MODULE_MAP = f"{TOOL.DISTRIBUTION}/module-map.json"
VERSION = tomllib.loads((ROOT / PYPROJECT).read_text(encoding="utf-8"))["project"]["version"]
SNAPSHOT_CONTRACTS = [f"evidence-snapshot-contract/v{number}" for number in range(1, 5)]
# What a module with an extra says when PyYAML is not installed.
MISSING_YAML = "No module named 'yaml', which evidence_wiki_core.{0} needs; install evidence-wiki-core[{1}]"


# Core scripts that only the workspace's own commands use; no verification code reaches them.
WORKSPACE_ONLY = {"_academic_identity", "_request_kinds", "_request_scope"}


def test_the_map_ships_the_core_scripts_and_the_snapshot_qualifier():
    assert set(WHOLE_CORE_STEMS) >= WORKSPACE_ONLY
    expected = set(WHOLE_CORE_STEMS) - WORKSPACE_ONLY | {"_snapshot_qualifications", "_packet_engine"}
    assert sorted(MAP["scripts"]) == sorted(expected)


def test_the_repository_passes_the_check(capsys):
    assert TOOL.main(["--check"]) == 0
    assert "can be built" in capsys.readouterr().out


def test_the_installed_package_lists_the_scripts_the_map_ships():
    assert sorted(_core_source.CORE_STEMS) == sorted(MAP["scripts"])


@pytest.fixture(scope="module")
def repository(tmp_path_factory) -> Path:
    """The files the tool reads, copied so that a test may damage them."""
    root = tmp_path_factory.mktemp("repository")
    shutil.copytree(SCRIPTS, root / TOOL.SCRIPTS, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / TOOL.DISTRIBUTION, root / TOOL.DISTRIBUTION)
    for name in ("pyproject.toml", "LICENSE"):
        shutil.copy(ROOT / name, root / name)
    return root


@pytest.fixture
def damaged(repository, tmp_path) -> Path:
    return Path(shutil.copytree(repository, tmp_path / "repository"))


def append(stem, text):
    def change(root):
        path = root / TOOL.SCRIPTS / f"{stem}.py"
        path.write_bytes(path.read_bytes() + b"\n" + text.encode() + b"\n")
    return change


def replace(relative, old, new):
    def change(root):
        path = root / relative
        text = path.read_text(encoding="utf-8")
        assert old in text, old
        path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="\n")
    return change


def edit_map(edit):
    def change(root):
        path = root / MODULE_MAP
        document = json.loads(path.read_text(encoding="utf-8"))
        edit(document)
        path.write_text(json.dumps(document), encoding="utf-8")
    return change


def package_file(name, text):
    def change(root):
        (root / TOOL.PACKAGE_FILES / name).write_text(text, encoding="utf-8")
    return change


def init_line(text):
    """Append ``text`` to the package's ``__init__.py``, so that the names the command imports stay."""
    def change(root):
        path = root / TOOL.PACKAGE_FILES / "__init__.py"
        path.write_text(path.read_text(encoding="utf-8") + text, encoding="utf-8")
    return change


def orphan(root):
    (root / TOOL.SCRIPTS / "_orphan.py").write_text("VALUE = 1\n", encoding="utf-8")
    edit_map(lambda m: m["scripts"].append("_orphan"))(root)


def set_name(module, public, stem, name):
    return edit_map(lambda m: m["modules"][module]["names"].__setitem__(public, [stem, name]))


def set_extra(module, extra):
    return edit_map(lambda m: m["modules"][module].__setitem__("extra", extra))


def declare(text):
    """Append ``text`` to a script and publish the name it seems to define."""
    def change(root):
        append("_core_canonical", text)(root)
        set_name("canonical", "GHOST", "_core_canonical", "GHOST")(root)
    return change


def prepend_mark(root):
    path = root / TOOL.SCRIPTS / "_core_canonical.py"
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())


# Each damage, and the text that every reported problem must hold: nothing else may be the reason.
REFUSALS = {
    "package-file-broken": (package_file("extra.py", "def (\n"), "package/extra.py: cannot be compiled"),
    "package-file-does-not-compile": (package_file("extra.py", "break\n"), "package/extra.py: cannot be compiled"),
    "package-file-named-as-script": (package_file("_core_bounds.py", ""), "package/_core_bounds.py: collides with"),
    "package-file-named-as-module": (package_file("quotes.py", ""), "package/quotes.py: collides with"),
    "package-file-named-as-generated": (package_file("_build.py", ""), "package/_build.py: collides with"),
    "package-file-not-a-module": (package_file("two-words.py", ""), "package/two-words.py: not a module name"),
    "package-file-unexpected": (package_file("notes.txt", ""), "package/notes.txt: unexpected"),
    "package-directory": (lambda root: (root / TOOL.PACKAGE_FILES / "data").mkdir(), "package/data: unexpected"),
    "package-without-marker": (lambda root: (root / TOOL.PACKAGE_FILES / "py.typed").unlink(), "package/py.typed: missing"),
    "package-file-named-as-module-in-other-case": (package_file("Quotes.py", ""), "package/Quotes.py: collides with"),
    "package-file-imports-a-distribution": (package_file("extra.py", "import json, requests.sessions\n"), "imports requests.sessions, which"),
    "package-file-imports-from-a-distribution": (package_file("extra.py", "from yaml import safe_load\n"), "imports yaml, which"),
    "package-file-imports-an-unknown-sibling": (package_file("extra.py", "from ._build import VERSION\nfrom . import _nope\n"), "imports _nope, which"),
    "package-file-imports-an-unknown-name-of-init": (package_file("extra.py", "from . import identity, nothing\n"),
                                                     "imports nothing, which"),
    "package-file-imports-a-module-of-an-init-name": (package_file("extra.py", "from .identity import x\n"),
                                                     "imports identity, which"),
    "package-file-imports-from-above": (package_file("extra.py", "from .. import json\n"), "imports json, which"),
    "package-without-init": (lambda root: (root / TOOL.PACKAGE_FILES / "__init__.py").unlink(), "package/__init__.py: missing"),
    "package-without-command": (lambda root: (root / TOOL.PACKAGE_FILES / "__main__.py").unlink(), "package/__main__.py: missing"),
    "package-defines-a-script-name": (init_line("_core_bounds = 1\n"), "defines _core_bounds, which collides"),
    "package-defines-the-version": (init_line('__version__ = "9"\n'), "defines __version__, which collides"),
    "package-defines-a-module-name": (init_line("def quotes():\n    pass\n"), "defines quotes, which collides"),
    "no-snapshot-contract": (lambda root: (root / TOOL.SCRIPTS / "_snapshot_verifier.py").write_bytes(
        (SCRIPTS / "_snapshot_verifier.py").read_bytes().replace(b'CONTRACT = "', b'AGREEMENT = "')),
        "declares no snapshot contract"),
    "snapshot-contract-not-text": (append("_snapshot_verifier", "NEXT_CONTRACT = 5"), "NEXT_CONTRACT is not the text of a snapshot contract"),
    "snapshot-contract-of-another-kind": (append("_snapshot_verifier", 'USAGE_CONTRACT = "evidence-usage/v1"'),
                                          "USAGE_CONTRACT is not the text of a snapshot contract"),
    "script-missing": (edit_map(lambda m: m["scripts"].append("_ghost")), "script _ghost is missing"),
    "sibling-not-mapped": (append("_core_canonical", "import _script_errors"),
                           "imports _script_errors, which module-map.json does not list"),
    "sibling-in-function": (append("_core_canonical", "def late():\n    import _core_bounds"), "not a top-level statement"),
    "sibling-in-block": (append("_core_canonical", "if True:\n    from _core_bounds import require"),
                         "not a top-level statement"),
    "two-modules": (append("_core_canonical", "import os, _core_bounds"), "imports several modules"),
    "star": (append("_core_canonical", "from _core_bounds import *"), "star import of _core_bounds"),
    "dotted-sibling": (append("_core_canonical", "import _core_bounds.require"), "dotted import of _core_bounds.require"),
    "dotted-third-party": (append("_computation_contract", "from yaml.loader import SafeLoader"),
                           "dotted import of yaml.loader"),
    "dynamic-importlib": (append("_core_canonical", "import importlib"), "dynamic import"),
    "dynamic-builtin": (append("_core_canonical", 'BOUNDS = __import__("_core_bounds")'), "dynamic import"),
    "sibling-name-undefined": (append("_core_canonical", "from _core_bounds import absent"),
                               "_core_bounds.py does not define absent"),
    "unparseable": (append("_core_canonical", "def ("), "_core_canonical.py: cannot be parsed"),
    "not-utf-8": (lambda root: (root / TOOL.SCRIPTS / "_core_canonical.py").write_bytes(b"# \xe9\n"),
                  "_core_canonical.py: cannot be parsed"),
    "byte-order-mark": (prepend_mark, "starts with a byte order mark"),
    "does-not-compile": (append("_core_canonical", "break"), "the generated module does not compile"),
    "relative": (append("_core_canonical", "from . import _core_bounds"), "relative import"),
    "third-party": (append("_core_canonical", "import requests"), "third-party import of requests"),
    "engine-outside": (append("_snapshot_qualifications", "import llm_wiki_engine"),
                       "only _packet_engine.py may import llm_wiki_engine"),
    "yaml-in-function": (append("_computation_contract", "def late():\n    import yaml"),
                         "inside a function or class"),
    "name-undefined": (set_name("canonical", "content_id", "_core_canonical", "absent"),
                       "_core_canonical.py does not define absent"),
    "name-annotated-only": (declare("GHOST: int"), "_core_canonical.py does not define GHOST"),
    "name-deleted": (declare("GHOST = 1\ndel GHOST"), "_core_canonical.py does not define GHOST"),
    "name-conditional": (declare("if False:\n    GHOST = 1"), "_core_canonical.py does not define GHOST"),
    "name-is-a-keyword": (set_name("canonical", "class", "_core_canonical", "content_id"), "lists no such renaming"),
    "name-of-another-function": (set_name("structured", "resolve_pointer", "_core_structured", "verify_anchor"),
                                 "structured.resolve_pointer: is not the name of _core_structured.verify_anchor"),
    "renaming-of-another-function": (set_name("quotes", "resolve_location_hint", "_core_quotes", "quote_match"),
                                     "lists no such renaming"),
    "module-is-a-keyword": (edit_map(lambda m: m["modules"].__setitem__("class", m["modules"]["errors"])),
                            "cannot be a public module name"),
    "schema": (replace(MODULE_MAP, "module-map/v1", "module-map/v2"), "not a evidence-core-module-map/v1 document"),
    "summary-ends-the-docstring": (edit_map(lambda m: m["modules"]["errors"].__setitem__("summary", 'x"""; y = 1; """')),
                                   "not a evidence-core-module-map/v1 document"),
    "distribution-name": (replace(PYPROJECT, 'name = "evidence-wiki-core"', 'name = "evidence-wiki"'),
                          "must be named evidence-wiki-core"),
    "name-only-imported": (set_name("packets", "IntakeInvalid", "_core_packets", "IntakeInvalid"),
                           "_core_packets.py does not define IntakeInvalid"),
    "name-script-unlisted": (set_name("canonical", "content_id", "_script_errors", "ScriptRefusal"),
                             "script _script_errors is not listed"),
    "duplicate-key": (replace(MODULE_MAP, '"content_id":', '"canonical_bytes":'), "duplicate name canonical_bytes"),
    "duplicate-script": (edit_map(lambda m: m["scripts"].append("_core_bounds")), "duplicate script _core_bounds"),
    "module-named-as-script": (edit_map(lambda m: m["modules"].__setitem__("_core_bounds", m["modules"]["errors"])),
                               "cannot be a public module name"),
    "unreached": (orphan, "_orphan.py: no public module reaches it"),
    "base-reaches-yaml": (append("_core_bounds", "import yaml"), "needs pyyaml, which the base install does not provide"),
    "extra-without-yaml": (set_extra("records", None), "needs pyyaml, which the base install does not provide"),
    "extra-without-zone-data": (set_extra("market", "records"), "needs tzdata, which extra 'records' does not provide"),
    "extra-without-engine": (replace(PYPROJECT, '  "llm-wiki-engine==6.2.0",\n', ""),
                             "needs llm-wiki-engine, which extra 'snapshots' does not provide"),
    "extra-undeclared": (set_extra("market", "zones"), "extra 'zones' is not declared"),
    "specifier": (replace(PYPROJECT, "tzdata>=2024.1", "tzdata>=2024.2"), "not a root pyproject dependency"),
    "base-dependency": (replace(PYPROJECT, "[project.optional-dependencies]",
                                'dependencies = ["PyYAML>=6.0"]\n[project.optional-dependencies]'),
                        "must have no dependencies"),
    "python-floor": (replace(PYPROJECT, ">=3.14", ">=3.13"), "requires-python differs"),
    "build-pin": (replace(PYPROJECT, "hatchling==1.30.1", "hatchling==1.30.0"), "build requirement differs"),
    "engine-pin": (replace(f"{TOOL.SCRIPTS}/_packet_engine.py", 'ENGINE_VERSION = "6.2.0"', 'ENGINE_VERSION = "6.3.0"'),
                   "accepts only version 6.3.0"),
}


@pytest.mark.parametrize("case", sorted(REFUSALS))
def test_each_fault_is_refused_for_its_own_reason(damaged, case):
    change, expected = REFUSALS[case]
    assert TOOL.plan(damaged)
    change(damaged)
    with pytest.raises(TOOL.Refusal) as refused:
        TOOL.plan(damaged)
    assert refused.value.problems
    assert all(expected in problem for problem in refused.value.problems), refused.value.problems


def test_every_listed_renaming_is_in_the_map():
    renamed = {(public, name): tuple(target) for public, module in MAP["modules"].items()
               for name, target in module["names"].items() if name != target[1]}
    assert renamed == TOOL.RENAMED


def test_the_check_reports_a_refusal_and_writes_nothing(damaged, monkeypatch, capsys):
    REFUSALS["star"][0](damaged)
    before = {path: path.stat().st_mtime_ns for path in damaged.rglob("*")}
    monkeypatch.setattr(TOOL, "plan", lambda plan=TOOL.plan: plan(damaged))
    assert TOOL.main(["--check"]) == 1
    assert "star import of _core_bounds" in capsys.readouterr().out
    assert {path: path.stat().st_mtime_ns for path in damaged.rglob("*")} == before


def test_the_build_tree_needs_a_new_or_empty_directory(tmp_path):
    tree = {"a/b.txt": b"b"}
    TOOL.write_tree(tree, tmp_path / "new")
    assert (tmp_path / "new/a/b.txt").read_bytes() == b"b"
    (tmp_path / "file").write_bytes(b"")
    for target in (tmp_path / "new", tmp_path / "file"):
        with pytest.raises(TOOL.Refusal, match="new or empty"):
            TOOL.write_tree(tree, target)


def test_rewriting_inserts_bytes_and_changes_nothing_else():
    source = ('"""Caf\u00e9."""\r\nfrom __future__ import annotations\r\n\r\nimport json\r\nimport _a\r\n'
              'X = "\u00e9"; import _b as other  # kept\r\nfrom  _c import (\r\n    one,\r\n    two,\r\n)\r\n').encode()
    rewrites, used, _needs, problems = TOOL.inspect_script("_x", source, {"_a", "_b", "_c"})
    assert (used, problems) == ({"_a", "_b", "_c"}, [])
    expected = (source.replace(b"import _a", b"from . import _a").replace(b"import _b", b"from . import _b")
                .replace(b"from  _c", b"from  ._c"))
    assert TOOL.rewrite("_x", source, rewrites) == expected
    continued = b"from \\\n_a import one\n"
    with pytest.raises(TOOL.Refusal, match="cannot rewrite"):
        TOOL.rewrite("_x", continued, TOOL.inspect_script("_x", continued, {"_a"})[0])


def test_rewriting_refuses_a_change_other_than_a_top_level_import():
    nested = b"if True:\n    import _a\n"
    with pytest.raises(TOOL.Refusal, match="changed more than the sibling imports"):
        TOOL.rewrite("_x", nested, [ast.parse(nested).body[0].body[0]])


def test_building_refuses_a_temporary_directory_inside_the_repository(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    with pytest.raises(TOOL.Refusal, match="outside the repository"):
        TOOL.build({}, tmp_path / "out", root=tmp_path)


def test_a_failed_build_is_reported(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(TOOL, "plan", lambda: {"pyproject.toml": b"[project]\n"})
    assert TOOL.main(["--outdir", str(tmp_path / "out")]) == 1
    assert "The build failed" in capsys.readouterr().out


def test_each_shipped_script_differs_from_its_source_only_in_sibling_imports():
    tree, rewritten = TOOL.plan(ROOT), 0
    for stem in MAP["scripts"]:
        source, built = (SCRIPTS / f"{stem}.py").read_bytes(), tree[f"{TOOL.PACKAGE}/{stem}.py"]
        for before, after in zip(source.splitlines(keepends=True), built.splitlines(keepends=True), strict=True):
            if before == after:
                continue
            rewritten += 1
            assert after in (b"from . " + before, before.replace(b"from _", b"from ._", 1)), (stem, before, after)
        assert not any(isinstance(node, ast.ImportFrom) and not node.level and (node.module or "").startswith("_core")
                       for node in ast.walk(ast.parse(built)))
    assert rewritten


def expected_modules() -> set[str]:
    return ({f"{TOOL.PACKAGE}/{stem}.py" for stem in ["__init__", "__main__", "_build", *MAP["scripts"], *MAP["modules"]]}
            | {f"{TOOL.PACKAGE}/py.typed", f"{TOOL.PACKAGE}/operations.json"})


def build_constants(root: Path) -> dict:
    values: dict = {}
    exec(TOOL.plan(root)[f"{TOOL.PACKAGE}/_build.py"], values)  # noqa: S102 -- the module the tool just generated
    return values


def digests(root: Path) -> tuple[str, str]:
    """The digest a core build of ``root`` records, and the one an installation with its scripts reports."""
    return build_constants(root)["SOURCE_DIGEST"], _core_source.installed_source_digest(root / TOOL.SCRIPTS)


def test_a_build_and_an_installation_report_the_same_digest():
    built, installed = digests(ROOT)
    contract = evidence_wiki.contract()
    assert built == installed == contract["verification_core"]["source_digest"]
    assert built.startswith("sha256:") and len(built) == 71
    assert list(build_constants(ROOT)["SNAPSHOT_CONTRACTS"]) == contract["evidence_snapshots"]["supported_contracts"]
    assert contract["evidence_snapshots"]["supported_contracts"] == SNAPSHOT_CONTRACTS


@pytest.mark.parametrize("stem", ["_core_canonical", "_yaml_safe"])
def test_one_byte_of_a_shipped_script_changes_both_digests(damaged, stem):
    before = digests(damaged)
    path = damaged / TOOL.SCRIPTS / f"{stem}.py"
    seen = [before[0]]
    for ending in (b"\n", b"\r\n"):
        original = path.read_bytes()
        path.write_bytes(original + b"#" + ending)
        after = digests(damaged)
        path.write_bytes(original)
        assert after[0] == after[1]
        seen.append(after[0])
    assert len(set(seen)) == 3


def test_an_annotated_snapshot_contract_is_recorded(damaged):
    append("_snapshot_verifier", 'NEXT_CONTRACT: str = "evidence-snapshot-contract/v5"')(damaged)
    assert list(build_constants(damaged)["SNAPSHOT_CONTRACTS"]) == [*SNAPSHOT_CONTRACTS, "evidence-snapshot-contract/v5"]


def test_a_script_that_does_not_ship_changes_neither_digest(damaged):
    before = digests(damaged)
    append("_request_kinds", "# changed")(damaged)
    assert digests(damaged) == before


def test_the_digest_does_not_depend_on_order_and_keeps_names_and_contents_apart():
    digest = _core_source.source_digest
    assert digest({"a": b"1", "b": b"2"}) == digest({"b": b"2", "a": b"1"})
    assert len({digest(sources) for sources in ({"ab": b"c"}, {"a": b"bc"}, {"a": b"", "b": b""}, {"ab": b""}, {"a": b"1:b"})}) == 5


def test_the_digest_of_a_fixed_input_never_changes():
    """Released versions are compared by this value, so its format is fixed."""
    encoded = b"evidence-wiki-core-source/v1\0" + b"2:_a" + b"4:x\r\ny" + b"2:_b" + b"0:"
    assert _core_source.source_digest({"_b": b"", "_a": b"x\r\ny"}) == "sha256:" + hashlib.sha256(encoded).hexdigest()


def test_every_public_function_and_class_with_methods_has_a_line_in_the_readme():
    lines = (ROOT / TOOL.DISTRIBUTION / "README.md").read_text(encoding="utf-8").splitlines()
    functions = {"identity()"}
    for public, module in MAP["modules"].items():
        for alias, (stem, name) in module["names"].items():
            tree = ast.parse((SCRIPTS / f"{stem}.py").read_bytes())
            defined = next((node for node in tree.body if getattr(node, "name", None) == name), None)
            methods = [node.name for node in getattr(defined, "body", []) if isinstance(node, ast.FunctionDef)]
            if isinstance(defined, ast.FunctionDef) or any(not method.startswith("_") for method in methods):
                functions.add(f"{public}.{alias}")
    listed, section = [], None
    for line in lines:
        if line.startswith("#"):
            section = line.strip("# `")
        elif line.startswith("- `"):
            name = line.split("`")[1]
            assert section == (name.rpartition(".")[0] or TOOL.PACKAGE), line
            listed.append(name)
    assert sorted(listed) == sorted(functions)


def test_every_public_function_and_class_describes_itself():
    # From the source: Python gives a dataclass without a docstring one that only repeats its fields.
    undescribed = []
    for public, module in MAP["modules"].items():
        for alias, (stem, name) in module["names"].items():
            tree = ast.parse((SCRIPTS / f"{stem}.py").read_bytes())
            defined = next((node for node in tree.body if getattr(node, "name", None) == name), None)
            if defined is not None and not ast.get_docstring(defined):
                undescribed.append(f"{public}.{alias}")
    assert undescribed == []


@pytest.fixture(scope="module")
def artifacts(tmp_path_factory) -> tuple[Path, Path]:
    directory = tmp_path_factory.mktemp("artifacts")
    TOOL.build(TOOL.plan(ROOT), directory)
    return directory / f"evidence_wiki_core-{VERSION}-py3-none-any.whl", directory / f"evidence_wiki_core-{VERSION}.tar.gz"


def test_the_artifacts_hold_exactly_the_generated_files(artifacts):
    wheel, sdist = artifacts
    with zipfile.ZipFile(wheel) as archive:
        info = f"evidence_wiki_core-{VERSION}.dist-info"
        assert set(archive.namelist()) == expected_modules() | {
            f"{info}/{name}" for name in ("METADATA", "WHEEL", "RECORD", "licenses/LICENSE")}
        metadata = archive.read(f"{info}/METADATA").decode("utf-8")
        assert archive.read(f"{info}/licenses/LICENSE") == (ROOT / "LICENSE").read_bytes()
    assert [line for line in metadata.splitlines() if line.startswith("Requires-Dist:")] == [
        "Requires-Dist: pyyaml>=6.0; extra == 'records'",
        "Requires-Dist: llm-wiki-engine==6.2.0; extra == 'snapshots'",
        "Requires-Dist: pyyaml>=6.0; extra == 'snapshots'",
        "Requires-Dist: tzdata>=2024.1; extra == 'snapshots'",
    ]
    prefix = f"evidence_wiki_core-{VERSION}/"
    with tarfile.open(sdist) as archive:
        assert sorted(archive.getnames()) == sorted(prefix + name for name in expected_modules() | {
            "CHANGELOG.md", "LICENSE", "PKG-INFO", "README.md", "pyproject.toml"})


def test_the_artifacts_do_not_depend_on_the_environment(artifacts, tmp_path, monkeypatch):
    # A different time, umask and locale, and a temporary directory below an ignore file that names everything.
    (tmp_path / ".gitignore").write_text("*\n", encoding="utf-8")
    (tmp_path / ".hgignore").write_text("syntax: glob\n*\n", encoding="utf-8")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")
    monkeypatch.setenv("LC_ALL", "C")
    previous = os.umask(0o077)
    try:
        TOOL.build(TOOL.plan(ROOT), tmp_path / "again")
        # The wheel built from the source archive alone is the same wheel.
        with tarfile.open(artifacts[1]) as archive:
            archive.extractall(tmp_path / "unpacked", filter="data")
        subprocess.run([sys.executable, "-I", "-m", "build", "--no-isolation", "--wheel", "--outdir",
                        str(tmp_path / "from-sdist"), str(tmp_path / "unpacked" / f"evidence_wiki_core-{VERSION}")],
                       check=True, capture_output=True, cwd=tmp_path,
                       env={**os.environ, "SOURCE_DATE_EPOCH": TOOL.SOURCE_DATE_EPOCH})
    finally:
        os.umask(previous)
    for artifact in artifacts:
        assert (tmp_path / "again" / artifact.name).read_bytes() == artifact.read_bytes(), artifact.name
    assert (tmp_path / "from-sdist" / artifacts[0].name).read_bytes() == artifacts[0].read_bytes()


@pytest.fixture(scope="module")
def installed(artifacts, tmp_path_factory) -> Path:
    directory = tmp_path_factory.mktemp("installed")
    with zipfile.ZipFile(artifacts[0]) as archive:
        archive.extractall(directory)  # noqa: S202 -- the wheel this module built
    return directory


def isolated(installed: Path, code: str, *dependencies: str) -> None:
    """Run ``code`` with only the unpacked wheel and the named installed packages added to the standard library."""
    directories = [str(Path(importlib.util.find_spec(name).origin).parents[1]) for name in dependencies]
    preamble = f"import sys\nsys.path[:0] = [{str(installed)!r}]\nsys.path += {directories!r}\n"
    result = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", preamble + code], cwd=installed,
                            capture_output=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr


def test_base_modules_work_without_any_installed_package(installed):
    base = sorted(name for name, module in MAP["modules"].items() if module["extra"] is None)
    isolated(installed, f"""
import importlib, importlib.util
assert importlib.util.find_spec("yaml") is None
import evidence_wiki_core
assert evidence_wiki_core.__version__ == {VERSION!r}
assert not [name for name in sys.modules if name.startswith("evidence_wiki_core.")]
for name in {base!r}:
    module = importlib.import_module("evidence_wiki_core." + name)
    assert all(hasattr(module, public) for public in module.__all__), name
from evidence_wiki_core import quotes
verdict = quotes.verify_quote({{}}, "The value was 23.99.", "value was 23.99", None)
assert verdict["result"] == "verified", verdict
assert quotes.verify_quote({{}}, "text", "absent", None)["result"] == "quote_not_found"
from evidence_wiki_core import passages
result = passages.find_passages({{"schema_version": "evidence-find-passages-request/v1", "texts": ["One two."],
                                 "query": "two", "width": 128, "count": 1}})
assert result["refusal"] is None and result["passages"][0]["matched_words"] == ["two"], result
""")


def test_operations_json_is_what_the_installed_command_describes(installed, tmp_path):
    name = f"{TOOL.PACKAGE}/operations.json"
    shipped = (installed / name).read_bytes()
    program = (f"import runpy, sys\nsys.path.insert(0, {str(installed)!r})\n"
               f"runpy.run_module({TOOL.PACKAGE!r}, run_name='__main__', alter_sys=True)")
    completed = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", program], cwd=tmp_path, check=True,
                               input=b'{"operation":"describe","request":{}}', capture_output=True)
    described = json.loads(completed.stdout)["result"]
    encoded = json.dumps(described, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"
    assert shipped == encoded.encode("utf-8")
    TOOL._described_operations.cache_clear()
    assert TOOL.plan(ROOT)[name] == shipped


DESCRIBED = '{"result":{"refusal":None,"operations":{"a":1}}}'
SILENT_COMMANDS = {
    "exit-code": ("raise SystemExit(3)", "exit code 3: no output"),
    "standard-error": (f"import sys\nprint('careful', file=sys.stderr)\nprint({DESCRIBED!r}.replace('None', 'null'))",
                       "wrote to standard error: careful"),
    "no-json": ("print('hello')", "is not the answer of describe"),
    "no-result": ("print('{}')", "is not the answer of describe"),
    "refused": ("""print('{"result":{"refusal":{"code":"x"}}}')""", 'it refused: {"code": "x"}'),
    "no-operation": ("""print('{"result":{"refusal":null,"operations":{}}}')""", "names no operation"),
    "too-slow": ("import time\ntime.sleep(30)", "did not end within 1 seconds"),
}


@pytest.mark.parametrize("case", sorted(SILENT_COMMANDS))
def test_a_command_that_does_not_answer_describe_is_refused(damaged, monkeypatch, case):
    command, expected = SILENT_COMMANDS[case]
    package_file("__main__.py", command + "\n")(damaged)
    if case == "too-slow":
        monkeypatch.setattr(TOOL, "DESCRIBE_SECONDS", 1)
    with pytest.raises(TOOL.Refusal) as refused:
        TOOL.plan(damaged)
    assert len(refused.value.problems) == 1 and expected in refused.value.problems[0], refused.value.problems


def test_a_command_that_cannot_describe_itself_is_refused(damaged):
    append("_core_passages", "raise RuntimeError('passages are broken')")(damaged)
    with pytest.raises(TOOL.Refusal, match="cannot describe itself.*passages are broken"):
        TOOL.plan(damaged)


def test_identity_works_without_any_installed_package(installed):
    expected = _core_source.installed_source_digest(SCRIPTS)
    isolated(installed, f"""
import json, platform, unicodedata
import evidence_wiki_core
first = evidence_wiki_core.identity()
assert json.loads(json.dumps(first)) == first == {{
    "version": {VERSION!r}, "source_digest": {expected!r}, "snapshot_contracts": {SNAPSHOT_CONTRACTS!r},
    "python_version": platform.python_version(), "unicode_version": unicodedata.unidata_version}}, first
first["snapshot_contracts"].clear()
assert evidence_wiki_core.identity()["snapshot_contracts"] == {SNAPSHOT_CONTRACTS!r}
assert sorted(name for name in sys.modules if name.startswith("evidence_wiki_core.")) == ["evidence_wiki_core._build"]
""")


@pytest.mark.parametrize("public", sorted(name for name, module in MAP["modules"].items() if module["extra"]))
def test_a_module_whose_extra_is_missing_names_the_extra(installed, public):
    message = MISSING_YAML.format(public, MAP["modules"][public]["extra"])
    isolated(installed, f"""
try:
    import evidence_wiki_core.{public}
except ModuleNotFoundError as error:
    assert str(error) == {message!r}, error
    assert error.name == "yaml" and isinstance(error.__cause__, ModuleNotFoundError), error.__cause__
    assert str(error.__cause__) == "No module named 'yaml'"
else:
    raise AssertionError("imported without PyYAML")
""")


@pytest.mark.parametrize("failure", [
    'ModuleNotFoundError("other", name="other_package")',
    'ModuleNotFoundError("part", name="yaml.part")',
    'ImportError("broken", name="yaml")',
])
def test_another_import_failure_passes_through(installed, failure):
    isolated(installed, f"""
failure = {failure}
class Finder:
    def find_spec(self, name, path=None, target=None):
        if name == "yaml":
            raise failure
sys.meta_path.insert(0, Finder())
try:
    import evidence_wiki_core.records
except ImportError as error:
    assert error is failure, error
else:
    raise AssertionError("imported")
""")


def test_every_public_module_works_from_the_installed_wheel(installed, tmp_path):
    cases_path = ROOT / "tests/fixtures/core-conformance/_snapshot_verifier.cases.py"
    cases = load_module_uncached("build_core_snapshot_cases", cases_path)
    bundles = {"plain": cases.bundle_of(1), "packet": cases.holding_packet("v1-json-without-knowledge")}
    for name, data in bundles.items():
        (tmp_path / name).write_bytes(data)
        (tmp_path / f"{name}.trust").write_bytes(cases.trust_for(data))
    isolated(installed, f"""
import importlib
from pathlib import Path
for name in {sorted(MAP["modules"])!r}:
    module = importlib.import_module("evidence_wiki_core." + name)
    assert all(hasattr(module, public) for public in module.__all__), name
    extra = {({name: module["extra"] for name, module in MAP["modules"].items()})!r}[name]
    assert ("Needs the" in module.__doc__) == bool(extra) and (extra or "") in module.__doc__, name
    assert Path(module.__file__).parent == Path({str(installed)!r}) / "evidence_wiki_core", module.__file__
assert not [name for name in sys.modules if name.startswith(("_core_", "_snapshot_", "_packet_"))]
from evidence_wiki_core import records, snapshots
violations = records.validate_normalized_record("no frontmatter", usage_configured=False)
assert [violation.code for violation in violations] == ["NORMALIZED_CONTRACT_FRONTMATTER_MISSING"], violations
def verify(name, qualify):
    directory = Path({str(tmp_path)!r})
    return snapshots.verify_snapshot((directory / name).read_bytes(),
                                     trust_policy_bytes=(directory / (name + ".trust")).read_bytes(),
                                     qualify_source=qualify, superseded_validators=snapshots.SUPERSEDED_VALIDATORS)
report = verify("plain", snapshots.qualify_source)
assert report["valid"], report
assert not verify("plain", None)["valid"]
# The qualifier validated the captured packet with the installed engine; the bundle records no such result.
report = verify("packet", snapshots.qualify_source)
assert report["reason"] == "snapshot_packet_qualifications_mismatch", report
""", "yaml", "tzdata", "llm_wiki_engine")
