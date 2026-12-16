"""The stored conformance vectors, run through ``evidence_wiki.verification``.

The vector files under ``tests/fixtures/core-conformance/`` freeze what the packaged
scripts do. Here the vectors of every function the public module wraps, with the same
stored expectations, run against that module, so a wrong argument order, a dropped
argument or a rewritten result in the wrapper fails a vector the script itself passes.
Nothing in this module computes an expected value.

Only the files of the stems that are exposed are read, once. Each stem is presented to
the harness as a module holding an adapter under the script's own name. The adapter
maps the script's argument names, positional or keyword, onto the public signature and
rebuilds the script's result object from the returned plain data, so the vector compares
the whole result. The classes the encoder must recognise by identity come from the
loaded script.

When a vector file was captured under another dependency version, the harness reports a
group as skipped instead of running it. ``test_vectors_through_the_public_module_when_
the_environment_differs`` then runs every exposed vector through the public module once,
as the family modules do for the script trees; under another Python line or a missing
dependency the vectors mean nothing and that test skips as well.
"""

from __future__ import annotations

import collections
import dataclasses
import sys
from collections.abc import Callable
from functools import cache
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from evidence_wiki import verification  # noqa: E402
from evidence_wiki._script_host import load_packaged_script, shared_assets_root  # noqa: E402
from tests import _conformance as conformance  # noqa: E402

#: stem -> script function name -> the public function wrapping it.
FUNCTIONS = {
    "_core_quotes": {"quote_match": "quote_match", "resolve_anchor": "resolve_location_hint",
                     "verify_quote": "verify_quote"},
    "_core_structured": {"resolve_pointer": "resolve_pointer", "expected_matches": "anchor_value_matches",
                         "verify_anchor": "verify_anchor"},
    "_core_records": {"split_record": "split_record", "validate_normalized_record": "validate_normalized_record"},
}

#: script function name -> how the vectors' call maps onto the public function, given it and the script.
ADAPTERS: dict[str, Callable] = {
    "quote_match": lambda public, script: lambda text, quote: public(text, quote=quote),
    "resolve_anchor": lambda public, script: lambda frontmatter, body, location_hint: public(
        frontmatter, body, location_hint=location_hint),
    "resolve_pointer": lambda public, script: lambda obj, pointer: script.PointerResolution(**public(obj, pointer)),
    "expected_matches": lambda public, script: lambda target, expected: public(target, expected=expected),
    "verify_quote": lambda public, script: lambda frontmatter, body, quote, location_hint: public(
        frontmatter, body, quote=quote, location_hint=location_hint),
    "verify_anchor": lambda public, script: lambda document, pointer, expected: public(document, pointer, expected=expected),
    "split_record": lambda public, script: lambda text: public(text),
    "validate_normalized_record": lambda public, script: lambda text, *, manifest_by_id=None, config=None, usage_configured: [
        script.Violation(**violation)
        for violation in public(text, usage_configured=usage_configured, manifest_by_id=manifest_by_id, config=config)],
}


def public_functions() -> dict[str, dict[str, Callable]]:
    return {stem: {name: getattr(verification, public) for name, public in names.items()}
            for stem, names in FUNCTIONS.items()}


def identity_problems(exposed: dict[str, dict[str, Callable]]) -> list[str]:
    """Every entry of a target mapping must be the ``evidence_wiki.verification`` attribute itself."""
    return [f"{stem}.{name} is not verification.{public}" for stem, names in FUNCTIONS.items()
            for name, public in names.items() if exposed[stem][name] is not getattr(verification, public)]


@dataclasses.dataclass(frozen=True)
class PublicModule:
    """A conformance target whose stems are the public functions that wrap them."""

    name: str
    exposed: dict

    def load(self, stem: str) -> ModuleType:
        script = load_packaged_script(shared_assets_root(), stem)
        shim = ModuleType(f"verification_{stem}")
        for name, provided in self.exposed[stem].items():
            setattr(shim, name, ADAPTERS[name](provided, script))
        for name, value in vars(script).items():
            # Dataclasses the encoder names by identity, such as ``PointerResolution``: the script's own,
            # or one defined by a core script the script binds.
            own = isinstance(value, type) and (
                value.__module__ == script.__name__
                or (value.__module__.startswith("_core_") and isinstance(vars(script).get(value.__module__), ModuleType))
            )
            if own and not hasattr(shim, name):
                setattr(shim, name, value)
        return shim

    def fresh(self, stem: str) -> ModuleType:
        return self.load(stem)

    def source(self, stem: str) -> str | None:
        return None


TARGET = PublicModule("verification", public_functions())


@cache
def vector_files() -> tuple:
    """The vector files of the exposed stems, read once."""
    files = []
    for stem in FUNCTIONS:
        path = conformance.VECTOR_DIR / f"{stem}.json"
        files.append(conformance.VectorFile(path, conformance.parse_document(path.read_bytes(), name=path.name), None))
    return tuple(files)


def exposed_groups(target: PublicModule) -> list:
    """The vector groups of every function ``target`` exposes, run against it alone."""
    suite = conformance.Suite("tests/test_verification_conformance.py", list(vector_files()), targets=(target,))
    return [group for group in suite.vector_checks() if group.function in target.exposed[group.stem]]


GROUPS = exposed_groups(TARGET)


@dataclasses.dataclass
class FallbackRun:
    """What the fallback did: the differences it found, and what it ran to find them."""

    differing: list[str]
    #: (stem, script function) -> how many vectors ran.
    ran: collections.Counter
    #: stem -> the module the vectors of that stem ran on.
    modules: dict[str, ModuleType]


def run_fallback(target: PublicModule) -> FallbackRun:
    """Run every exposed vector through ``target`` when its file was captured under another build."""
    run = FallbackRun([], collections.Counter(), {})
    for item in vector_files():
        fatal, other = conformance.environment_differences(item.document["capture"])
        if fatal:
            pytest.skip("; ".join(fatal))
        if not other:
            continue
        module = conformance.target_module(target, item.stem)
        run.modules[item.stem] = module
        for vector in item.document["vectors"]:
            if vector["target"] not in target.exposed[item.stem]:
                continue
            run.ran[(item.stem, vector["target"])] += 1
            if found := conformance.observed_differences(module, vector):
                run.differing.append(f"{item.stem}/{vector['id']}: {found[0]}")
    return run


def counting_target(name: str) -> tuple[PublicModule, collections.Counter]:
    """A target whose functions call the public ones and count each call by public name."""
    calls: collections.Counter = collections.Counter()

    def counted(public: str) -> Callable:
        def call(*args, **kwargs):
            calls[public] += 1
            return getattr(verification, public)(*args, **kwargs)
        return call

    exposed = {stem: {function: counted(public) for function, public in names.items()}
               for stem, names in FUNCTIONS.items()}
    return PublicModule(name, exposed), calls


@pytest.mark.parametrize("group", GROUPS, ids=str)
def test_vectors_through_the_public_module(group):
    reason = group.check()
    if reason:
        pytest.skip(reason)


def test_vectors_through_the_public_module_when_the_environment_differs():
    differing = run_fallback(TARGET).differing
    assert not differing, f"{len(differing)} vectors differ, the first: {differing[0]}"


def test_a_skipped_environment_is_still_run_through_the_public_module(monkeypatch):
    """Simulated: with another dependency build named, groups report a skip and the fallback runs them all."""
    monkeypatch.setattr(conformance, "environment_differences", lambda capture: ([], ["captured with PyYAML 0, running 1"]))
    groups = exposed_groups(PublicModule("verification-environment", public_functions()))
    assert groups and all(isinstance(group.check(), str) for group in groups)
    target, calls = counting_target("verification-counting")
    run = run_fallback(target)
    assert run.differing == []
    # Every exposed vector ran, counted from the groups the suite itself builds from the stored files.
    expected = {(group.stem, group.function): len(group.vectors) for group in GROUPS}
    assert expected and all(expected.values())
    assert dict(run.ran) == expected
    # Each ran on the module the public functions are loaded into, and called a public function.
    assert run.modules == {stem: conformance.target_module(target, stem) for stem in FUNCTIONS}
    assert all(module.__name__ == f"verification_{stem}" for stem, module in run.modules.items())
    by_public = collections.Counter()
    for (stem, function), count in run.ran.items():
        by_public[FUNCTIONS[stem][function]] += count
    assert calls == by_public
    assert sorted(calls) == sorted(verification.__all__)


def test_every_public_function_runs_vectors():
    covered = {(group.stem, group.function) for group in GROUPS}
    assert covered == {(stem, name) for stem, names in FUNCTIONS.items() for name in names}
    assert sorted(public for names in FUNCTIONS.values() for public in names.values()) == sorted(verification.__all__)
    assert all(group.vectors for group in GROUPS)


def test_the_target_is_the_public_module_itself():
    assert identity_problems(public_functions()) == []
    script = load_packaged_script(shared_assets_root(), "_core_quotes")
    replaced = {**public_functions(), "_core_quotes": {**public_functions()["_core_quotes"],
                                                       "quote_match": script.quote_match}}
    assert identity_problems(replaced) == ["_core_quotes.quote_match is not verification.quote_match"]


@pytest.mark.parametrize("stem,name,wrong", [
    ("_core_quotes", "quote_match", lambda text, *, quote: verification.quote_match(quote, quote=text)),
    ("_core_quotes", "resolve_anchor",
     lambda frontmatter, body, *, location_hint: verification.resolve_location_hint(frontmatter, body, location_hint=None)),
    ("_core_quotes", "verify_quote", lambda frontmatter, body, *, quote, location_hint: verification.verify_quote(
        frontmatter, body, quote=quote, location_hint=None)),
    ("_core_structured", "resolve_pointer", lambda obj, pointer: verification.resolve_pointer(obj, "")),
    ("_core_structured", "expected_matches", lambda target, *, expected: True),
    ("_core_structured", "verify_anchor", lambda document, pointer, *, expected: verification.verify_anchor(
        document, pointer, expected=pointer)),
    ("_core_records", "split_record", lambda text: (None, text, "missing YAML frontmatter")),
    ("_core_records", "validate_normalized_record", lambda text, *, usage_configured, manifest_by_id=None, config=None:
     verification.validate_normalized_record(text, usage_configured=usage_configured, config=config)),
])
def test_a_wrong_wrapper_fails_its_vectors(stem, name, wrong):
    """Each kind of function can fail here: swapped arguments or a constant result turns its vectors red."""
    exposed = public_functions()
    exposed[stem] = {**exposed[stem], name: wrong}
    groups = [group for group in exposed_groups(PublicModule(f"verification-broken-{name}", exposed))
              if group.stem == stem and group.function == name]
    assert len(groups) == 1
    try:
        reason = groups[0].check()
    except AssertionError:
        return
    if reason:
        pytest.skip(reason)
    pytest.fail("the vectors did not notice the wrong wrapper")
