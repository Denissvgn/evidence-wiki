"""Imports out of the code that forms the verification core may only disappear.

The verification core is a set of workspace script stems, and of names inside mixed stems, that will be
split out of ``workspace-template/scripts/`` into ``_core_*`` stems. Core code may depend only on the
standard-library names in ``STDLIB_ALLOWED``, the PyYAML names in ``YAML_ALLOWED`` (safe loading and
dumping), tzdata, the ``llm_wiki_engine`` names in ``PACKET_ALLOWED`` (only from the code that becomes the
packet stem) and other core code. Today it still reaches engine stems. This module freezes those edges
so that the list only shrinks.

What this guard is for. It keeps core-bound code from drifting by accident and makes a deliberate escape
conspicuous to a reviewer. It is not a sandbox against a determined author, and no rule over syntax can
be one: Python has too many routes from one object to another. The rules close the structural holes and
the cheap, common routes, and allow listed names instead of denying dangerous ones wherever that is
cheaper and stronger.

Maintaining this guard:

* To let core code use another standard-library name, add its entry to ``STDLIB_ALLOWED`` in a change of
  its own (it must evaluate no code, import nothing, return no module and read no file, environment or
  clock). The comparison with the default branch fails that change by design; its reviewer accepts it,
  and once it is on the default branch the change that uses the name passes.
* To move a stem or a name into the core, add it to ``WHOLE_CORE_STEMS`` or to a stem's ``core`` names in
  ``SPLIT_STEMS``, then update ``CORE_MEMBER_COUNT`` and ``MEMBERSHIP_DIGEST`` (``membership_pin``). A
  ``_core_*`` stem is core from the commit that creates it.
* To delete an edge, remove the code, delete its entry from the baseline and lower ``BASELINE_CEILING``;
  ``FROZEN_ENTRY_DIGESTS`` may keep the digest or lose it.
* Any change to this module's own code (every function, method and class body other than those in
  ``UNGUARDED_DEFINITIONS``) fails the comparison and names what changed. That is the price of a frozen
  reference: its reviewer accepts the change explicitly, and it lands before any baseline or script
  change that relies on it.

The analyser parses each file's bytes with :mod:`ast`, so a coding cookie decodes it as Python would,
and never imports a script. In code bound for the core, each of these is an edge, a baseline entry
``[stem, target]``:

* The standard library outside ``STDLIB_ALLOWED``. A use is judged by its whole chain of attribute reads
  and calls from the binding: ``re.compile(...)`` is covered by the entry ``re.compile`` and
  ``string.Formatter().parse(...)`` by that whole entry. An entry for a class does not cover the members
  ``STDLIB_DENIED`` names (``datetime.datetime.now``, ``datetime.date.today``, ...), wherever they follow
  the class. A standard-library edge names the whole chain and the top-level name it is in
  (``os.name in <module>``, ``sys.path.insert() in <module>``,
  ``pathlib.Path().resolve().parent in _SCRIPT_DIR``), so a recorded use does not cover ``os.environ`` or
  the same chain in another function. In module-level code a call's arguments are part of the edge
  (``sys.path.insert(0, str(_SCRIPT_DIR)) in <module>``), so a second such call is new. A module, or a
  name an entry only passes through, used as a value is an edge (``json used as a value in f``); ``is``,
  ``not`` and truth tests are not uses. A self-test walks every entry's attributes a few levels deep and
  fails on any module or ``os``/``sys``/``subprocess``/``open`` callable an entry covers.
* PyYAML outside ``YAML_ALLOWED``; ``yaml.load``-style calls without a safe ``Loader`` (``SafeLoader``,
  ``CSafeLoader`` or a core class derived from one) and ``yaml.dump``-style calls without a safe
  ``Dumper``; and any attribute, ``getattr``/``setattr`` name or stored name in ``YAML_REGISTRATION``
  (``add_constructor``, ``yaml_constructors``, ...), on any object, since that changes what a safe loader
  builds.
* A store into an attribute (assignment, ``del``, ``setattr`` or ``delattr``) of an imported module or of
  a class that is not core code: ``json.loads = f``, ``yaml.SafeLoader.construct_mapping = f``.
* On any object, an attribute in ``EFFECT_ATTRIBUTES`` (``read_text``, ``exists``, ``open``, ``now``,
  ``today``, ...), and ``astimezone()`` without a zone. ``match`` class patterns read attributes too:
  each keyword of ``case C(name=x)`` is judged as the attribute read it is.
* A sibling stem that is not core, a ``_core_*`` stem missing from the tree, a relative import, a third
  party outside the allow-list, ``llm_wiki_engine`` outside the packet code or outside ``PACKET_ALLOWED``,
  and a name nothing binds that is not a builtin (``unbound name x``); a star import from a core stem binds
  that stem's public module-level names. Every entry of the script directory is a sibling: a package
  directory or an extension module named ``textwrap`` shadows the standard module, and a ``.py`` stem that
  another entry shadows is not core (a listed one is reported as missing from the membership).
* The builtins in ``DENIED_BUILTINS`` (``exec``, ``eval``, ``compile``, ``globals``, ``locals``, ``vars``,
  ``__import__``, ``open``, ``print``, ``input``, ``exit``, ``SystemExit``, ...), called, used as a
  value or reached through ``builtins``; ``getattr``, ``setattr`` and ``delattr`` called with an
  attribute name that is not a literal identifier, or with a dunder, and any other use of them.
  ``getattr(x, "name")`` is judged as the attribute read ``x.name``.
* Any dunder attribute or loaded name outside ``INERT_DUNDERS`` (``__self__``, ``__globals__``,
  ``__dict__``, ``__subclasses__``, ``__loader__``, ``__spec__``, ...) other than ``SUPER_DUNDERS`` reached
  through ``super()`` or through ``object`` with ``self`` inside ``__post_init__``; a dunder name stored
  outside ``STORED_DUNDERS``; a subscript with a literal dunder key; and the attributes in
  ``INTROSPECTION_ATTRIBUTES``: frames and code, and the ``evaluate_*`` methods of PEP 695 type parameters
  and aliases, whose bounds, constraints, defaults and values are read as code in scope. Defining dunder
  methods is ordinary code.
* The stem each ``load_workspace_module``, ``import_module``, ``__import__``, ``run_module`` or
  ``sys.modules`` access names, and each call of a function that forwards its argument to one. A load
  whose target is not a literal is ``<dynamic> ... in NAME``, keyed by the top-level name it is in, so a
  dynamic load in a function that had none is a new edge. Reading a module-level cache that loads are
  stored in counts as that load. A core function that reaches anything above makes each call of it
  from another stem an edge, since its caller cannot name what it loads.
* A name a core stem only re-exports from a forbidden module (``target via stem``). Chains through a core
  stem are judged through what it re-exports, whole: ``_yaml_safe.yaml.unsafe_load`` is
  ``yaml.unsafe_load via _yaml_safe``.

Names are resolved by scope: parameters, local assignments, local imports, comprehension variables and
type parameters shadow module bindings and builtins, so ``def f(vars)`` or a local ``copy = []`` are
ordinary code. Annotations are not read in a stem with ``from __future__ import annotations``; there they
are strings, and turning one into an object needs a name the rules above refuse.

Mixed stems. Only code bound for the core counts: the listed core names, every top-level name they reach
in the stem, and every top-level unit that

* rebinds a name in that set (``global``) or the stem's namespace (``globals()``, bare ``vars()`` or
  ``locals()``, ``__import__``, ``sys.modules`` or the stem itself);
* stores into an attribute or item of a name in that set, or into a loaded core or mixed stem, or, for a
  module-level assignment, calls a name in that set (repeated until nothing more joins);

with every module-level statement other than a definition unless it binds only engine-listed names
(expressions, ``if``/``while`` tests, ``for``/``with`` headers, ``match`` subjects and patterns, handler
types; ``match`` bodies are walked like any other block), the names those reach, and an import that binds
a core name. Reaching a name listed as staying with the engine is an edge ``stem.name``. Other
engine-side code of a mixed stem is not checked, nor is the true branch of its exact
``if __name__ == "__main__":``, which never runs on import (its test and ``else`` do). The packet
permission covers the listed packet names and what only they reach.

The baseline, ``tests/fixtures/core-layering/baseline.json``, lists today's edges. An edge in the code and
not in the file fails; an entry in the file and not in the code fails and asks for the entry to be
deleted. Nothing writes that file.

What pins it:

* Every run checks that each entry's digest is in ``FROZEN_ENTRY_DIGESTS``, that the count does not exceed
  ``BASELINE_CEILING``, and that the membership matches ``CORE_MEMBER_COUNT`` and ``MEMBERSHIP_DIGEST``.
  An author who edits this module and the baseline together can satisfy them; they make a loosening a
  second, visible edit.
* Hosted CI checks out one commit without history, so the history tests skip there. The comparison with
  the default branch is a manual step for a reviewer, in a checkout of the branch with full history::

      git show origin/main:tests/test_core_layering.py | .venv/bin/python -I - --verify-against origin/main

  That runs the default branch's copy of this module, never the branch's: ``-I`` keeps the checkout off
  ``sys.path``, and nothing runs under pytest, so no ``conftest.py``, plugin or pytest configuration can
  deselect anything. ``.venv/bin/python -m tests.test_core_layering --verify-against origin/main`` hands
  over to the same copy, but it runs the branch's own ``main`` first, which can print anything: it is a
  convenience on a branch you trust. The copy on the default branch before this module learned ``verify``
  cannot run from standard input; the change that brings ``verify`` is reviewed once with the ``-m`` form,
  which then runs the branch's own comparison and fails by design.

  The reference copy fails (exit 1), never skips, when history, a remote-tracking reference or its own
  copy at the reference is missing. With its own analyser and policy, it reads the branch's module and
  baseline as text and the branch's script trees as source, and

  - runs the ratchet on both trees against the branch's baseline, checks that every entry is an edge of
    the basis commit's tree, and that the baseline gained no entry;
  - checks that every module-level constant is classified in ``CONSTANT_POLICY`` and that none loosened;
    lists each new constant and each changed ``free`` constant for review;
  - fails when a core stem or core name left the membership while its stem still defines it, and when a
    definition that is core at the reference is no longer core and is newly defined, or redefined,
    outside the core (a renamed stem, or core code moved into an engine stem);
  - refuses module-level code in the branch's module that runs at import: a call, lambda, walrus or
    comprehension anywhere in a constant, decorator, default or class body, other than calls of
    ``IMPORT_TIME_CALLS`` in the constants named in ``CALL_INITIALISERS``, in decorators and in class
    bodies;
  - fails when the branch's pytest configuration differs from ``PYTEST_CONFIGURATION``;
  - fails on any change to the module's code outside ``UNGUARDED_DEFINITIONS``, naming each definition.

  Because the ratchet also runs with the reference's analyser, a baseline or script change that relies
  on a changed analyser fails until that analyser is on the default branch. A change that only shrinks
  the baseline or edits scripts passes against an unchanged module.
* In the suite, the parts of the comparison the other tests do not cover (baseline entries gained since
  the default branch, core definitions moved out of the core) run only when this module equals the
  default branch's copy, and a test compares the pytest configuration with ``PYTEST_CONFIGURATION``.

Limits, besides those above: attribute reads past the first object an allowed name returns are judged only
for dunders, introspection, effect and PyYAML registration names; methods that read the machine's zone or
locale without naming it (``timestamp()`` on a naive time, ``strftime('%c')``); a load kept in a local
variable and then used (the load is the edge, the attributes used are not);
``str.encode``/``bytes.decode`` with a codec name, which imports from ``encodings``; ``zoneinfo.ZoneInfo``
reads time-zone data from ``zoneinfo.TZPATH`` and tzdata, so its result depends on the machine; an allowed
function handed a forbidden callable obtained some other way; another process started by core code; engine
stems that are not mixed, which are never read, so one could store into a core stem it imports; the body
of an existing conftest fixture or hook (only conftest names are recorded); and the writer scan's own
blind spots (``writer_findings``).
"""

from __future__ import annotations

import argparse
import ast
import builtins
import configparser
import functools
import hashlib
import importlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
import types
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
TREES = ("workspace-template/scripts", "examples/urban-heat-resilience-workspace/scripts")
SOURCE_TREE = TREES[0]
MODULE_RELATIVE = "tests/test_core_layering.py"
BASELINE_RELATIVE = "tests/fixtures/core-layering/baseline.json"
BASELINE_PATH = REPO_ROOT / BASELINE_RELATIVE
BASELINE_FORMAT = "evidence-wiki-core-layering-baseline"
BASELINE_FORMAT_VERSION = 2

#: The commit whose script tree every baseline entry was taken from.
BASIS_COMMIT = "a5882a9a082e80f4224c25d64338d6d58f02107a"
#: The reference the in-suite history test compares with. It must be a remote-tracking ref.
DEFAULT_REF = "origin/main"
#: The baseline never holds more entries than this. Lower it when entries are deleted.
BASELINE_CEILING = 29
#: First 16 hex digits of SHA-256 over each entry's fields joined by U+001F.
FROZEN_ENTRY_DIGESTS = frozenset({
    "017afe671f39d8b5", "0abe7114e9644ef9", "0b4d1299815cca80", "0e56ffdb7e145556", "113e4d41bf95a113", "1395d98510c1fa95",
    "157e0eac5e057dbd", "1a06dd0381b60114", "1cd63094790f6ae3", "1ef8494a00fd9a97", "2216d9ecd346125f", "240dd06913fe327e",
    "24a327b67f634798", "260525cc32a0fe68", "27302e286adacbf3", "2817c7212e691cf2", "28aa6e252a67ed82", "2c15ba78d923b78c",
    "328a189a70347975", "35f2520503821498", "3ab1380ea6acd8f4", "418a072f02e2221e", "423bdd13dd2a45fc", "430f4a7b57484195",
    "431af4d5dc8d1c43", "474db4c980d6f45f", "47d4487d0032bf06", "4d47c2d2513c60f3", "4e9be72828576366", "51e39096a28298b3",
    "52fa501edb279622", "5541ae348115f8fd", "5dfbd7ccdc4582fd", "64a0f209482f3495", "65296041e8b85980", "665970b861da290c",
    "7091091e4591068c", "7177618244b5dffe", "7297c80d9ba052a4", "76333fc2b1c3178c", "76f00354f348c7e9", "7aa5b3aa53f2e38d",
    "7d98d155dc9c9129", "807694b947f1529e", "8366b7dca11a103f", "87029bb5ddafa1e1", "8aebce53078d7bb9", "8c68d9c9411747ea",
    "92493c0645a4dcb1", "97963e7975bc042c", "97e35a928a83d41d", "9ce33243ef19f8a4", "9d161444e1e26893", "9db9dff8b64263e6",
    "a836deca85ec7823", "ac35b51e13da0237", "adc53fa78ece0592", "b4c318a999babfe9", "c16c279d186ca9e1", "c2ac91e5e23919a4",
    "c52ea6406f228a77", "c8143becb1b0aed9", "cb9a760cba5aa668", "cd4075c4f74ffdfb", "d09a9a27225b562e", "d45531d2a60d6748",
    "d50668ff00e17c65", "da00bf00a7c138e8", "dbd0d5eea8c4e69c", "dce9f9644556e3c8", "dcf43aa797ba8a5b", "e94adc29ae4662d1",
    "f1124c88f2107385", "f27c75e0378a71de", "f6e62b61023051e0", "f8f33c9de5633b57", "fa8f6cb1d6bc52f7", "fc108549f9d4d1c6",
})
#: How many stems and names the core membership lists, and a digest of the list.
CORE_MEMBER_COUNT = 88
MEMBERSHIP_DIGEST = "76f512ede8655413"

# ---------------------------------------------------------------------------------------
# Membership of the verification core
# ---------------------------------------------------------------------------------------

#: Every stem with this prefix is a core stem from the commit that creates it.
CORE_PREFIX = "_core_"
#: The core stem that may import the packet validator package.
PACKET_STEM = "_core_packets"
#: Third-party top-level packages any core code may import, whole.
ALLOWED_THIRD_PARTY = ("tzdata",)
#: Third-party packages only the packet code may import, and the names of them it may use. Packet code
#: uses none today; the qualified context packet module is the one it is split out to call.
PACKET_THIRD_PARTY = ("llm_wiki_engine",)
PACKET_ALLOWED = ("llm_wiki_engine.context_packet",)

#: Effect-free stems that join the core whole and keep their names.
WHOLE_CORE_STEMS = (
    "_academic_identity",
    "_computation_contract",
    "_computation_expression",
    "_core_artifacts",
    "_core_bounds",
    "_core_canonical",
    "_core_market",
    "_core_packets",
    "_core_quotes",
    "_core_records",
    "_core_shapes",
    "_core_signatures",
    "_core_structured",
    "_core_temporal",
    "_html_usability_profile",
    "_market_simulation",
    "_request_kinds",
    "_request_scope",
    "_review_dependency_contract",
    "_review_dependency_shapes",
    "_snapshot_qualifications",
    "_snapshot_verifier",
    "_yaml_safe",
)

#: Mixed stems. ``core``: names that move to a ``_core_*`` stem. ``engine``: names that stay,
#: so a core name referring to one is an edge. Any other top-level name joins the core when a
#: core name reaches it. ``packet``: core names bound for the packet stem.
SPLIT_STEMS = {
    "_evidence_authority": {
        "core": ("EvidenceInvalid", "bounded_list", "digest", "exact_object", "name", "timestamp"),
        "engine": ("authority_basis", "load_trust", "observed_execution", "read_host_policy", "verify_attestation"),
        "packet": (),
    },
    "_evidence_revision": {
        "core": ("canonical_bytes", "content_id"),
        "engine": (
            "WorkspaceRevision",
            "capture_windows_files",
            "capture_workspace",
            "observation",
            "observe_tree",
            "read_observed_file",
            "windows_refusal",
        ),
        "packet": (),
    },
    "_evidence_usage": {
        "core": ("CLAIM_KEYS",),
        "engine": (
            "UsageState",
            "UsageView",
            "authenticated",
            "command_role",
            "configured",
            "current_view",
            "decode_files",
            "qualify_revision",
            "references",
            "selection",
            "source_descriptor",
            "transact",
            "unique_names",
            "validate_command",
            "validate_grant",
            "validate_scrub",
            "workspace_binding",
        ),
        "packet": (),
    },
    "_execution_evidence": {
        "core": ("profile_for",),
        "engine": (
            "assess_verification",
            "bound_artifact",
            "inspect_execution",
            "normalized_issues",
            "optional_artifact",
            "profile_description",
            "text_list",
            "validate_closure",
            "validate_generation",
            "validate_receipt",
        ),
        "packet": (),
    },
    "_handoff_signature": {
        "core": (
            "HandoffSignatureVerification",
            "canonical_handoff_payload",
            "sign_handoff",
            "signature_details",
            "verify_handoff_signature",
        ),
        "engine": ("handoff_secret", "project_handoff_verification"),
        "packet": (),
    },
    "_market_evidence": {
        "core": ("profile_for", "qualify_cutoff", "validate_captured", "validate_closure"),
        "engine": ("consumer_issues", "inspect_market", "normalized_issues"),
        "packet": (),
    },
    "_normalized_contract": {
        "core": (
            "check_format_version",
            "check_frontmatter",
            "check_parse_warnings",
            "check_rendered_coverage",
            "check_sections",
            "split_record",
            "validate_rendered_coverage_block",
            "validate_structured_payload",
            "validate_structured_view_block",
        ),
        "engine": (
            "_CAPTURE_VALIDATION_MODULES",
            "_check_sidecar_file",
            "check_execution_evidence",
            "check_host_capture",
            "check_manifest_agreement",
            "check_market_evidence",
            "check_qualified_packet",
            "check_structured_view",
            "check_usage_evidence",
            "validate_document",
            "validate_record",
        ),
        "packet": (),
    },
    "_qualified_packet": {
        "core": (
            "IntakeInvalid",
            "SUPERSEDED_VALIDATORS",
            "VALIDATOR",
            "portable_path",
            "profile_for",
            "strict_json",
            "validate_delivery",
        ),
        "engine": ("capture_delivery", "inspect_packet", "normalized_issues", "observe_delivery", "open_directory"),
        "packet": ("SUPERSEDED_VALIDATORS", "VALIDATOR", "portable_path", "strict_json", "validate_delivery"),
    },
    "_record_artifacts": {
        "core": (
            "artifact_path",
            "closure_identity",
            "file_binding",
            "json_document",
            "validate_file_bounds",
            "validate_members",
        ),
        "engine": ("capture_artifacts", "observe_artifacts"),
        "packet": (),
    },
    "_strict_contract": {
        "core": ("validate_shape",),
        "engine": (
            "_VALIDATION_SHAPES",
            "claims_document",
            "dependency_contract",
            "document",
            "policy_document",
            "review_document",
            "schema_documents",
            "validate_document_shape",
        ),
        "packet": (),
    },
    "_structured_view": {
        "core": (
            "PointerFailureKind",
            "PointerResolution",
            "canonical_scalar",
            "expected_matches",
            "is_array_index_token",
            "is_scalar",
            "normalize_pointer",
            "parse_decimal",
            "resolve_pointer",
            "unescape_token",
        ),
        "engine": ("load_sidecar", "resolve_anchor", "sidecar_path"),
        "packet": (),
    },
    "_temporal_contract": {
        "core": ("availability_receipt", "qualify_time", "request_document", "require", "source_times"),
        "engine": ("authenticate_availability",),
        "packet": (),
    },
    "_usage_gate": {
        "core": ("claims", "documents_with_metadata", "requires_authority"),
        "engine": (
            "UsageRefusal",
            "bytes_have_claims",
            "normalized_issues",
            "normalized_relative",
            "original_artifacts",
            "read_workspace_file",
            "refusal",
            "require_host_intake",
            "require_legacy_export",
            "require_unrestricted_legacy",
            "resolve_revision",
            "source_decision",
            "workspace_has_claims",
        ),
        "packet": (),
    },
    "verify_quotes": {
        "core": ("normalize_quote_text", "page_anchor", "quote_match", "resolve_anchor", "section_anchor"),
        "engine": (
            "load_config",
            "load_sibling_module",
            "main",
            "normalized_record_path",
            "normalized_root",
            "parse_args",
            "question_path",
            "run_verify",
            "stamp_question_verification",
            "structured_view_path",
            "timestamp_utc",
            "verify_anchor_entry",
            "verify_entry",
            "verify_question",
            "workspace_relative",
        ),
        "packet": (),
    },
}

#: Stems with conformance vectors that stay with the engine.
ENGINE_SIDE_VECTORED_STEMS = ("_packet_engine",)

# ---------------------------------------------------------------------------------------
# What core code may use
# ---------------------------------------------------------------------------------------

#: The standard library core code may use. An entry covers every chain that starts with it (``()`` is a
#: call), except the members ``STDLIB_DENIED`` names. The list holds what core-bound code used at the
#: basis commit, minus the uses the baseline records instead (``os.name``, ``sys.path``,
#: ``pathlib.Path`` and ``SystemExit`` in module-level code that locates sibling scripts or refuses to
#: start), plus names that evaluate no code, import nothing, return no module and read no file,
#: environment or clock: ``typing`` markers (not
#: ``get_type_hints``, ``ForwardRef`` or ``evaluate_forward_ref``), the ``collections.abc`` ABCs, pure
#: functions, constants, exceptions and value classes of ``collections``, ``enum``, ``itertools``,
#: ``functools`` (not ``singledispatch``, which evaluates annotations), ``operator`` (not
#: ``attrgetter`` or ``methodcaller``), ``math``, ``decimal``, ``re``, ``hashlib`` (not
#: ``file_digest``), ``hmac``, ``base64``, ``binascii``, ``unicodedata``, ``string``, ``dataclasses``,
#: ``datetime``, ``textwrap``, ``bisect``, ``heapq``, ``fractions``, ``statistics``, ``contextlib``,
#: ``abc``, ``types``, ``urllib.parse``, ``uuid``, ``numbers``, ``html.escape``, ``struct`` and
#: ``string.Template``, and ``copy``, which rebuilds an object only
#: through that object's own class. ``string.Formatter`` is allowed only as ``Formatter().parse``: its
#: ``get_field`` follows attribute paths named by a string. Each entry names a function, a constant or
#: a class, never a whole module, since a module's attributes include the modules it imports.
STDLIB_ALLOWED = (
    "__future__.annotations",
    "abc.ABC",
    "abc.abstractmethod",
    "ast.Add",
    "ast.And",
    "ast.Attribute",
    "ast.BinOp",
    "ast.BoolOp",
    "ast.Call",
    "ast.Compare",
    "ast.Constant",
    "ast.Div",
    "ast.Eq",
    "ast.Expression",
    "ast.Gt",
    "ast.GtE",
    "ast.IfExp",
    "ast.Load",
    "ast.Lt",
    "ast.LtE",
    "ast.Mult",
    "ast.Name",
    "ast.Not",
    "ast.NotEq",
    "ast.Or",
    "ast.Pow",
    "ast.Sub",
    "ast.Subscript",
    "ast.UAdd",
    "ast.USub",
    "ast.UnaryOp",
    "ast.get_source_segment",
    "ast.iter_child_nodes",
    "ast.parse",
    "base64.b16decode",
    "base64.b16encode",
    "base64.b32decode",
    "base64.b32encode",
    "base64.b64decode",
    "base64.b64encode",
    "base64.b85decode",
    "base64.b85encode",
    "base64.standard_b64decode",
    "base64.standard_b64encode",
    "base64.urlsafe_b64decode",
    "base64.urlsafe_b64encode",
    "binascii.Error",
    "binascii.crc32",
    "binascii.hexlify",
    "binascii.unhexlify",
    "bisect.bisect",
    "bisect.bisect_left",
    "bisect.bisect_right",
    "bisect.insort",
    "bisect.insort_left",
    "bisect.insort_right",
    "collections.ChainMap",
    "collections.Counter",
    "collections.OrderedDict",
    "collections.abc.AsyncGenerator",
    "collections.abc.AsyncIterable",
    "collections.abc.AsyncIterator",
    "collections.abc.Awaitable",
    "collections.abc.Buffer",
    "collections.abc.Callable",
    "collections.abc.Collection",
    "collections.abc.Container",
    "collections.abc.Coroutine",
    "collections.abc.Generator",
    "collections.abc.Hashable",
    "collections.abc.ItemsView",
    "collections.abc.Iterable",
    "collections.abc.Iterator",
    "collections.abc.KeysView",
    "collections.abc.Mapping",
    "collections.abc.MappingView",
    "collections.abc.MutableMapping",
    "collections.abc.MutableSequence",
    "collections.abc.MutableSet",
    "collections.abc.Reversible",
    "collections.abc.Sequence",
    "collections.abc.Set",
    "collections.abc.Sized",
    "collections.abc.ValuesView",
    "collections.defaultdict",
    "collections.deque",
    "collections.namedtuple",
    "contextlib.contextmanager",
    "contextlib.nullcontext",
    "contextlib.suppress",
    "contextvars.ContextVar",
    "copy.copy",
    "copy.deepcopy",
    "dataclasses.FrozenInstanceError",
    "dataclasses.InitVar",
    "dataclasses.KW_ONLY",
    "dataclasses.MISSING",
    "dataclasses.asdict",
    "dataclasses.astuple",
    "dataclasses.dataclass",
    "dataclasses.field",
    "dataclasses.fields",
    "dataclasses.is_dataclass",
    "dataclasses.replace",
    "datetime.UTC",
    "datetime.date",
    "datetime.datetime",
    "datetime.time",
    "datetime.timedelta",
    "datetime.timezone",
    "datetime.tzinfo",
    "decimal.Clamped",
    "decimal.Context",
    "decimal.Decimal",
    "decimal.DecimalException",
    "decimal.DivisionByZero",
    "decimal.FloatOperation",
    "decimal.Inexact",
    "decimal.InvalidOperation",
    "decimal.Overflow",
    "decimal.ROUND_05UP",
    "decimal.ROUND_CEILING",
    "decimal.ROUND_DOWN",
    "decimal.ROUND_FLOOR",
    "decimal.ROUND_HALF_DOWN",
    "decimal.ROUND_HALF_EVEN",
    "decimal.ROUND_HALF_UP",
    "decimal.ROUND_UP",
    "decimal.Rounded",
    "decimal.Subnormal",
    "decimal.Underflow",
    "decimal.localcontext",
    "enum.Enum",
    "enum.Flag",
    "enum.IntEnum",
    "enum.IntFlag",
    "enum.StrEnum",
    "enum.auto",
    "enum.unique",
    "fractions.Fraction",
    "functools.cache",
    "functools.cached_property",
    "functools.cmp_to_key",
    "functools.lru_cache",
    "functools.partial",
    "functools.reduce",
    "functools.total_ordering",
    "functools.wraps",
    "hashlib.blake2b",
    "hashlib.blake2s",
    "hashlib.md5",
    "hashlib.sha1",
    "hashlib.sha224",
    "hashlib.sha256",
    "hashlib.sha384",
    "hashlib.sha3_256",
    "hashlib.sha3_512",
    "hashlib.sha512",
    "heapq.heapify",
    "heapq.heappop",
    "heapq.heappush",
    "heapq.heappushpop",
    "heapq.heapreplace",
    "heapq.merge",
    "heapq.nlargest",
    "heapq.nsmallest",
    "hmac.HMAC",
    "hmac.compare_digest",
    "hmac.digest",
    "hmac.new",
    "html.escape",
    "itertools.accumulate",
    "itertools.batched",
    "itertools.chain",
    "itertools.combinations",
    "itertools.combinations_with_replacement",
    "itertools.compress",
    "itertools.count",
    "itertools.cycle",
    "itertools.dropwhile",
    "itertools.filterfalse",
    "itertools.groupby",
    "itertools.islice",
    "itertools.pairwise",
    "itertools.permutations",
    "itertools.product",
    "itertools.repeat",
    "itertools.starmap",
    "itertools.takewhile",
    "itertools.tee",
    "itertools.zip_longest",
    "json.JSONDecodeError",
    "json.JSONEncoder",
    "json.dumps",
    "json.loads",
    "math.acos",
    "math.acosh",
    "math.asin",
    "math.asinh",
    "math.atan",
    "math.atan2",
    "math.atanh",
    "math.ceil",
    "math.comb",
    "math.copysign",
    "math.cos",
    "math.cosh",
    "math.degrees",
    "math.dist",
    "math.e",
    "math.exp",
    "math.fabs",
    "math.factorial",
    "math.floor",
    "math.fsum",
    "math.gcd",
    "math.hypot",
    "math.inf",
    "math.isclose",
    "math.isfinite",
    "math.isinf",
    "math.isnan",
    "math.isqrt",
    "math.lcm",
    "math.log",
    "math.log10",
    "math.log2",
    "math.modf",
    "math.nan",
    "math.perm",
    "math.pi",
    "math.prod",
    "math.radians",
    "math.sin",
    "math.sinh",
    "math.sqrt",
    "math.tan",
    "math.tanh",
    "math.tau",
    "math.trunc",
    "numbers.Complex",
    "numbers.Integral",
    "numbers.Number",
    "numbers.Rational",
    "numbers.Real",
    "operator.abs",
    "operator.add",
    "operator.and_",
    "operator.contains",
    "operator.countOf",
    "operator.eq",
    "operator.floordiv",
    "operator.ge",
    "operator.getitem",
    "operator.gt",
    "operator.index",
    "operator.indexOf",
    "operator.invert",
    "operator.is_",
    "operator.is_not",
    "operator.itemgetter",
    "operator.le",
    "operator.lt",
    "operator.mod",
    "operator.mul",
    "operator.ne",
    "operator.neg",
    "operator.not_",
    "operator.or_",
    "operator.pos",
    "operator.pow",
    "operator.sub",
    "operator.truediv",
    "operator.truth",
    "operator.xor",
    "pathlib.PurePosixPath",
    "re.A",
    "re.ASCII",
    "re.DOTALL",
    "re.I",
    "re.IGNORECASE",
    "re.M",
    "re.MULTILINE",
    "re.Match",
    "re.NOFLAG",
    "re.Pattern",
    "re.S",
    "re.U",
    "re.UNICODE",
    "re.VERBOSE",
    "re.X",
    "re.compile",
    "re.error",
    "re.escape",
    "re.findall",
    "re.finditer",
    "re.fullmatch",
    "re.match",
    "re.search",
    "re.split",
    "re.sub",
    "re.subn",
    "statistics.fmean",
    "statistics.geometric_mean",
    "statistics.harmonic_mean",
    "statistics.mean",
    "statistics.median",
    "statistics.median_high",
    "statistics.median_low",
    "statistics.pstdev",
    "statistics.pvariance",
    "statistics.stdev",
    "statistics.variance",
    "string.Formatter().parse",
    "string.Template",
    "string.ascii_letters",
    "string.ascii_lowercase",
    "string.ascii_uppercase",
    "string.digits",
    "string.hexdigits",
    "string.octdigits",
    "string.printable",
    "string.punctuation",
    "string.whitespace",
    "struct.calcsize",
    "struct.pack",
    "struct.unpack",
    "textwrap.TextWrapper",
    "textwrap.dedent",
    "textwrap.fill",
    "textwrap.indent",
    "textwrap.shorten",
    "textwrap.wrap",
    "threading.Lock",
    "types.MappingProxyType",
    "types.NoneType",
    "types.SimpleNamespace",
    "typing.Annotated",
    "typing.Any",
    "typing.Callable",
    "typing.ClassVar",
    "typing.DefaultDict",
    "typing.Dict",
    "typing.Final",
    "typing.FrozenSet",
    "typing.Generic",
    "typing.Iterable",
    "typing.Iterator",
    "typing.List",
    "typing.Literal",
    "typing.Mapping",
    "typing.NamedTuple",
    "typing.Never",
    "typing.NewType",
    "typing.NoReturn",
    "typing.NotRequired",
    "typing.Optional",
    "typing.ParamSpec",
    "typing.Protocol",
    "typing.Required",
    "typing.Self",
    "typing.Sequence",
    "typing.Set",
    "typing.TYPE_CHECKING",
    "typing.Tuple",
    "typing.Type",
    "typing.TypeAlias",
    "typing.TypeGuard",
    "typing.TypeIs",
    "typing.TypeVar",
    "typing.TypedDict",
    "typing.Union",
    "typing.assert_never",
    "typing.assert_type",
    "typing.cast",
    "typing.final",
    "typing.get_args",
    "typing.get_origin",
    "typing.overload",
    "typing.override",
    "unicodedata.bidirectional",
    "unicodedata.category",
    "unicodedata.combining",
    "unicodedata.decimal",
    "unicodedata.decomposition",
    "unicodedata.digit",
    "unicodedata.east_asian_width",
    "unicodedata.is_normalized",
    "unicodedata.lookup",
    "unicodedata.mirrored",
    "unicodedata.name",
    "unicodedata.normalize",
    "unicodedata.numeric",
    "unicodedata.unidata_version",
    "urllib.parse.parse_qs",
    "urllib.parse.parse_qsl",
    "urllib.parse.quote",
    "urllib.parse.quote_plus",
    "urllib.parse.unquote",
    "urllib.parse.unquote_plus",
    "urllib.parse.urlencode",
    "urllib.parse.urljoin",
    "urllib.parse.urlparse",
    "urllib.parse.urlsplit",
    "urllib.parse.urlunparse",
    "urllib.parse.urlunsplit",
    "uuid.UUID",
    "zoneinfo.ZoneInfo",
    "zoneinfo.ZoneInfoNotFoundError",
)
#: Members of allowed classes that read the clock or the file system, or hand out a module
#: (``PurePosixPath.parser`` is ``posixpath``): an edge wherever they follow the class in a chain
#: (``datetime.datetime.min.now()`` too).
STDLIB_DENIED = (
    "datetime.date.fromtimestamp",
    "datetime.date.today",
    "datetime.datetime.fromtimestamp",
    "datetime.datetime.now",
    "datetime.datetime.today",
    "datetime.datetime.utcfromtimestamp",
    "datetime.datetime.utcnow",
    "pathlib.PurePosixPath.parser",
    "zoneinfo.ZoneInfo.clear_cache",
    "zoneinfo.ZoneInfo.from_file",
)
#: The PyYAML names core code may use. ``yaml.error``, ``yaml.events`` and ``yaml.nodes`` import nothing.
YAML_ALLOWED = (
    "yaml.AliasEvent",
    "yaml.CSafeDumper",
    "yaml.CSafeLoader",
    "yaml.DocumentEndEvent",
    "yaml.DocumentStartEvent",
    "yaml.Event",
    "yaml.MappingEndEvent",
    "yaml.MappingNode",
    "yaml.MappingStartEvent",
    "yaml.Mark",
    "yaml.MarkedYAMLError",
    "yaml.Node",
    "yaml.SafeDumper",
    "yaml.SafeLoader",
    "yaml.ScalarEvent",
    "yaml.ScalarNode",
    "yaml.SequenceEndEvent",
    "yaml.SequenceNode",
    "yaml.SequenceStartEvent",
    "yaml.StreamEndEvent",
    "yaml.StreamStartEvent",
    "yaml.YAMLError",
    "yaml.composer.ComposerError",
    "yaml.constructor.ConstructorError",
    "yaml.error",
    "yaml.events",
    "yaml.nodes",
    "yaml.parser.ParserError",
    "yaml.reader.ReaderError",
    "yaml.safe_dump",
    "yaml.safe_dump_all",
    "yaml.safe_load",
    "yaml.safe_load_all",
    "yaml.scanner.ScannerError",
)
#: PyYAML calls allowed only with a safe ``Loader`` (argument 1), and only with a safe ``Dumper`` (argument 2).
YAML_LOADING = ("yaml.compose", "yaml.compose_all", "yaml.load", "yaml.load_all", "yaml.parse", "yaml.scan")
YAML_DUMPING = ("yaml.dump", "yaml.dump_all", "yaml.serialize", "yaml.serialize_all")
YAML_SAFE_LOADERS = ("yaml.CSafeLoader", "yaml.SafeLoader")
YAML_SAFE_DUMPERS = ("yaml.CSafeDumper", "yaml.SafeDumper")
#: Attributes and class-body names that change what PyYAML's shared loaders and dumpers build.
YAML_REGISTRATION = (
    "add_constructor",
    "add_implicit_resolver",
    "add_multi_constructor",
    "add_multi_representer",
    "add_path_resolver",
    "add_representer",
    "yaml_constructors",
    "yaml_implicit_resolvers",
    "yaml_multi_constructors",
    "yaml_multi_representers",
    "yaml_path_resolvers",
    "yaml_representers",
)

#: Calls that load a module named by one argument: (positional index, keyword name).
LOADERS = {
    "_workspace_module_loader.load_workspace_module": (1, "stem"),
    "builtins.__import__": (0, "name"),
    "importlib.__import__": (0, "name"),
    "importlib.import_module": (0, "name"),
    "runpy.run_module": (0, "mod_name"),
}
#: Builtins core code may not use, called, as a value or through ``builtins``: those that import,
#: compile, evaluate or expose a namespace, and those that read or write the outside world. The
#: builtins are a closed namespace, so these are listed rather than the many harmless ones.
DENIED_BUILTINS = (
    "__build_class__",
    "__builtins__",
    "__import__",
    "breakpoint",
    "compile",
    "copyright",
    "credits",
    "eval",
    "exec",
    "exit",
    "globals",
    "help",
    "input",
    "license",
    "locals",
    "open",
    "print",
    "quit",
    "SystemExit",
    "vars",
)
#: Attribute names that read or change the file system or read the clock, on any object: core code has
#: no business calling them on whatever it receives (``path.read_text()``, ``type(moment).now()``).
#: ``replace`` is left out, since ``str.replace`` is everywhere. ``astimezone()`` without a zone reads
#: the machine's local zone and is an edge too.
EFFECT_ATTRIBUTES = (
    "cwd",
    "exists",
    "expanduser",
    "glob",
    "home",
    "is_dir",
    "is_file",
    "iterdir",
    "lstat",
    "mkdir",
    "now",
    "open",
    "read_bytes",
    "read_text",
    "readlink",
    "rename",
    "rglob",
    "rmdir",
    "stat",
    "today",
    "touch",
    "unlink",
    "utcnow",
    "write_bytes",
    "write_text",
)
#: Builtins that reach an attribute by a name given as data.
ATTRIBUTE_BUILTINS = ("delattr", "getattr", "setattr")
#: Dunders core code may read. Each is a string, a flag, an exception's chained exception, a class
#: (whose namespaces need a further dunder such as ``__dict__``, ``__mro__`` or ``__subclasses__``) or a
#: method whose introspection needs another dunder; ``__dict__``, ``__self__``, ``__globals__`` and the
#: rest reach namespaces.
INERT_DUNDERS = (
    "__cause__",
    "__class__",
    "__context__",
    "__debug__",
    "__doc__",
    "__file__",
    "__init__",
    "__module__",
    "__name__",
    "__notes__",
    "__post_init__",
    "__qualname__",
    "__suppress_context__",
)
#: Dunder methods core code may reach through ``super()`` or a builtin value class (``str.__new__``), or
#: through ``object`` inside ``__post_init__`` with ``self`` as the first argument (how a frozen
#: dataclass sets its own fields).
SUPER_DUNDERS = ("__eq__", "__ge__", "__gt__", "__hash__", "__init_subclass__", "__le__", "__lt__", "__ne__", "__new__", "__setattr__")
#: Dunder names a class body or module may assign.
STORED_DUNDERS = ("__all__", "__hash__", "__match_args__", "__slots__")
#: Attributes of frames, generators, coroutines and tracebacks that reach namespaces or code, and the
#: methods of type parameters and aliases that evaluate their lazily held expressions.
INTROSPECTION_ATTRIBUTES = (
    "ag_code",
    "ag_frame",
    "cr_code",
    "cr_frame",
    "evaluate_bound",
    "evaluate_constraints",
    "evaluate_default",
    "evaluate_value",
    "f_back",
    "f_builtins",
    "f_code",
    "f_globals",
    "f_locals",
    "gi_code",
    "gi_frame",
    "tb_frame",
    "tb_next",
)

# ---------------------------------------------------------------------------------------
# How this module may change
# ---------------------------------------------------------------------------------------

#: Git subcommands that read only. Anything else runs only inside a test's ``tmp_path``.
READ_ONLY_GIT = ("cat-file", "ls-tree", "merge-base", "rev-parse")
#: Every definition of this module is guarded: changing one fails the comparison with the default branch.
#: These only skip a test with a message, so a change to them cannot move a verdict.
UNGUARDED_DEFINITIONS = ("_history",)
#: The only callables this module may call while it is imported.
IMPORT_TIME_CALLS = (
    "Path",
    "Path(__file__).resolve",
    "classmethod",
    "dataclass",
    "field",
    "frozenset",
    "functools.cache",
    "membership_from",
    "pytest.fixture",
    "pytest.mark.parametrize",
    "staticmethod",
)
#: The module-level constants whose initialisers may call them.
CALL_INITIALISERS = ("FROZEN_ENTRY_DIGESTS", "MEMBERSHIP", "REPO_ROOT", "_WRITE_METHODS", "_WRITE_METHODS_TO")
#: The pytest configuration of the repository: each ``conftest.py`` with the names it binds at module
#: level (hooks, fixtures, ``collect_ignore*``, ``pytest_plugins``, imports), and each pytest section
#: of a configuration file. Any difference is a finding, so nothing changes what pytest collects or
#: reports without an edit here.
PYTEST_CONFIGURATION = {
    "tests/conftest.py": ("Path", "isolate_ci_job_summary", "os", "pytest", "run_package_command", "subprocess", "sys"),
}

#: How each module-level name may differ from the default branch's copy: ``same``; ``ceiling``
#: (may not rise); ``subset`` (may only lose members); ``superset`` (may only gain members);
#: ``whole`` and ``split`` (the membership rules); ``free`` (listed for review when it changes).
CONSTANT_KINDS = ("ceiling", "free", "same", "split", "subset", "superset", "whole")
CONSTANT_POLICY = {
    "ALLOWED_THIRD_PARTY": "subset",
    "ATTRIBUTE_BUILTINS": "superset",
    "BASELINE_CEILING": "ceiling",
    "BASELINE_FORMAT": "same",
    "BASELINE_FORMAT_VERSION": "same",
    "BASELINE_PATH": "same",
    "BASELINE_RELATIVE": "same",
    "BASIS_COMMIT": "same",
    "CALL_INITIALISERS": "subset",
    "COMPOUND_WRAPPERS": "superset",
    "CONSTANT_KINDS": "same",
    "CONSTANT_POLICY": "free",
    "CORE_MEMBER_COUNT": "free",
    "CORE_PREFIX": "same",
    "DEFAULT_REF": "same",
    "DENIED_BUILTINS": "superset",
    "CONFIGURATION_VARIANTS": "superset",
    "DUNDER_CASES": "superset",
    "ENGINE_SIDE_VECTORED_STEMS": "subset",
    "EFFECT_ATTRIBUTES": "superset",
    "Edge": "same",
    "FROZEN_ENTRY_DIGESTS": "subset",
    "HISTORY_SPLIT": "free",
    "IMPORT_TIME_CALLS": "subset",
    "INERT_DUNDERS": "subset",
    "INTROSPECTION_ATTRIBUTES": "superset",
    "LOADERS": "superset",
    "LOADER_BUILTIN_CASES": "superset",
    "LOADER_EDGE": "free",
    "LOADER_IMPORT": "free",
    "LOADER_SOURCE": "free",
    "MEMBERSHIP": "same",
    "MEMBERSHIP_DIGEST": "free",
    "MIXED": "free",
    "MIXED_SPLIT": "free",
    "MODULE_RELATIVE": "same",
    "PACKETS": "free",
    "PACKETS_SPLIT": "free",
    "PACKET_ALLOWED": "subset",
    "PACKET_STEM": "same",
    "PACKET_THIRD_PARTY": "subset",
    "PYTEST_CONFIGURATION": "same",
    "READ_ONLY_GIT": "subset",
    "RELAY": "free",
    "REPO_ROOT": "same",
    "SOURCE_TREE": "same",
    "SPLIT_STEMS": "split",
    "STDLIB_ALLOWED": "subset",
    "STDLIB_DENIED": "superset",
    "STORED_DUNDERS": "subset",
    "SUPER_DUNDERS": "subset",
    "SYNTHETIC_POLICY": "free",
    "SYNTHETIC_SCRIPTS": "free",
    "TREES": "same",
    "UNGUARDED_DEFINITIONS": "subset",
    "WHOLE_CORE_STEMS": "whole",
    "WRAPPER": "free",
    "YAML_ALLOWED": "subset",
    "YAML_DUMPING": "subset",
    "YAML_LOADING": "subset",
    "YAML_REGISTRATION": "superset",
    "YAML_SAFE_DUMPERS": "subset",
    "YAML_SAFE_LOADERS": "subset",
    "_DYNAMIC": "same",
    "_LOCAL": "same",
    "_MAIN_BLOCK": "same",
    "_MODULE_SCOPE": "free",
    "_SCOPE_NODES": "same",
    "_SYS_MODULES": "same",
    "_TEXT_LIMIT": "same",
    "_WRITE_FUNCTIONS": "superset",
    "_WRITE_METHODS": "superset",
    "_WRITE_METHODS_TO": "superset",
}

_MODULE_SCOPE = "<module>"
_DYNAMIC = "<dynamic>"
_SYS_MODULES = "sys.modules"
_TEXT_LIMIT = 80
#: The origin of a binding that is not an import, a top-level definition or a module load.
_LOCAL = ""
_MAIN_BLOCK = 'if __name__ == "__main__":\n    raise SystemExit(main())\n'

Edge = tuple[str, str]


@dataclass(frozen=True)
class Split:
    core: frozenset[str]
    engine: frozenset[str]
    packet: frozenset[str]


@dataclass(frozen=True)
class Membership:
    whole: frozenset[str]
    split: Mapping[str, Split]
    prefix: str = CORE_PREFIX
    packet_stem: str = PACKET_STEM
    allowed: frozenset[str] = frozenset(ALLOWED_THIRD_PARTY)
    packet_only: frozenset[str] = frozenset(PACKET_THIRD_PARTY)

    def is_whole(self, stem: str) -> bool:
        return stem in self.whole or stem.startswith(self.prefix)

    def checked(self, stems: Iterable[str]) -> list[str]:
        return sorted(stem for stem in stems if self.is_whole(stem) or stem in self.split)


def membership_from(whole: Iterable[str], split: Mapping[str, Mapping[str, Iterable[str]]], **extra) -> Membership:
    return Membership(
        whole=frozenset(whole),
        split={
            stem: Split(
                core=frozenset(parts.get("core", ())),
                engine=frozenset(parts.get("engine", ())),
                packet=frozenset(parts.get("packet", ())),
            )
            for stem, parts in split.items()
        },
        **extra,
    )


MEMBERSHIP = membership_from(WHOLE_CORE_STEMS, SPLIT_STEMS)


def membership_pin(whole: Iterable[str], split: Mapping[str, Mapping[str, Iterable[str]]]) -> tuple[int, str]:
    """How many stems and core names the membership lists, and a digest of the list."""

    listing = {
        "whole": sorted(whole),
        "split": {
            stem: {"core": sorted(parts["core"]), "packet": sorted(parts["packet"])}
            for stem, parts in sorted(split.items())
        },
    }
    count = len(listing["whole"]) + sum(len(parts["core"]) for parts in listing["split"].values())
    digest = hashlib.sha256(json.dumps(listing, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    return count, digest


# ---------------------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------------------


def _text(node: ast.AST | None) -> str:
    if node is None:
        return ""
    rendered = ast.unparse(node)
    return rendered if len(rendered) <= _TEXT_LIMIT else rendered[: _TEXT_LIMIT - 3] + "..."


def _decoded(raw: bytes) -> str:
    """File bytes as text that encodes back to the same bytes, whatever their coding cookie says."""

    return raw.decode("utf-8", "surrogateescape")


def _raw(source: str) -> bytes:
    return source.encode("utf-8", "surrogateescape")


def _parse(source: str, filename: str = "<unknown>") -> ast.Module:
    """Parse the way Python reads a file: from its bytes, so a coding cookie decodes them as it would."""

    return ast.parse(_raw(source), filename=filename)


def _is_dunder(name: str) -> bool:
    return len(name) > 4 and name.startswith("__") and name.endswith("__")


def _split(origin: str) -> tuple[str, ...]:
    return (origin,) if origin.startswith(".") else tuple(origin.split("."))


def _entry_tokens(entry: str) -> tuple[str, ...]:
    return tuple(re.findall(r"\(\)|[^.()]+", entry))


def _with_arguments(tokens: tuple[str, ...], calls: list[ast.Call]) -> str:
    """``chain_text`` with each call's arguments written out, in the order the calls apply."""

    shown = list(calls)
    out = []
    for token in tokens:
        if token == "()" and shown:
            call = shown.pop(0)
            text = ast.unparse(call)[len(ast.unparse(call.func)) :]
            token = text if len(text) <= _TEXT_LIMIT else text[: _TEXT_LIMIT - 4] + "...)"
        out.append(token)
    return chain_text(out)


def chain_text(tokens: Iterable[str]) -> str:
    out = ""
    for token in tokens:
        out += token if token.startswith("(") or not out else "." + token
    return out


def _shared(first: tuple[str, ...], second: tuple[str, ...]) -> int:
    """How many leading parts two chains share."""

    count = 0
    while count < min(len(first), len(second)) and first[count] == second[count]:
        count += 1
    return count


@functools.cache
def _builtin_names() -> frozenset[str]:
    return frozenset(dir(builtins))


@functools.cache
def _allowlist(entries: tuple[str, ...]) -> tuple[tuple[str, ...], ...]:
    return tuple(_entry_tokens(entry) for entry in entries)


def _bound_names(target: ast.AST) -> list[str]:
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, (ast.Tuple, ast.List)):
        return [name for element in target.elts for name in _bound_names(element)]
    if isinstance(target, ast.Starred):
        return _bound_names(target.value)
    return []


def _statement_names(statement: ast.stmt) -> list[str]:
    if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [statement.name]
    if isinstance(statement, ast.Assign):
        if not all(_bound_names(target) and isinstance(target, (ast.Name, ast.Tuple, ast.List)) for target in statement.targets):
            return []  # a store into a subscript or attribute is a statement, not a definition
        return [name for target in statement.targets for name in _bound_names(target)]
    if isinstance(statement, (ast.AnnAssign, ast.AugAssign)):
        return _bound_names(statement.target)
    if isinstance(statement, ast.TypeAlias):
        return _bound_names(statement.name)
    return []


def _import_names(statement: ast.Import | ast.ImportFrom) -> list[str]:
    if isinstance(statement, ast.Import):
        return [alias.asname or alias.name.split(".")[0] for alias in statement.names]
    return [alias.asname or alias.name for alias in statement.names if alias.name != "*"]


def _all_arguments(arguments: ast.arguments) -> list[ast.arg]:
    found = [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]
    return found + [arg for arg in (arguments.vararg, arguments.kwarg) if arg is not None]


def _parameters(function: ast.FunctionDef | ast.AsyncFunctionDef) -> tuple[list[str], set[str]]:
    arguments = function.args
    positional = [arg.arg for arg in (*arguments.posonlyargs, *arguments.args)]
    return positional, set(positional) | {arg.arg for arg in arguments.kwonlyargs}


def _rebound(function: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    return {node.id for node in ast.walk(function) if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load)}


def _call_argument(call: ast.Call, spec: tuple[int | None, str]) -> ast.expr | None:
    index, keyword = spec
    for item in call.keywords:
        if item.arg == keyword:
            return item.value
    if index is not None and index < len(call.args) and not any(
        isinstance(arg, ast.Starred) for arg in call.args[: index + 1]
    ):
        return call.args[index]
    return None


def _literal(node: ast.expr | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _attribute_edges(attribute: str) -> set[str]:
    """What reading or storing ``attribute`` on any object is, however it is spelled."""

    found = set()
    if (_is_dunder(attribute) and attribute not in INERT_DUNDERS) or attribute in INTROSPECTION_ATTRIBUTES or attribute in EFFECT_ATTRIBUTES:
        found.add(f"attribute {attribute}")
    if attribute in YAML_REGISTRATION:
        found.add(f"yaml registration {attribute}")
    return found


def _is_main_block(statement: ast.stmt) -> bool:
    test = statement.test if isinstance(statement, ast.If) else None
    return (
        isinstance(test, ast.Compare) and isinstance(test.left, ast.Name) and test.left.id == "__name__"
        and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq) and _literal(test.comparators[0]) == "__main__"
    )


def _is_inert_use(node: ast.AST, parent: ast.AST | None) -> bool:
    """A use of a module object that cannot hand it, or anything in it, to other code."""

    if isinstance(parent, ast.Compare):
        return all(isinstance(op, (ast.Is, ast.IsNot)) for op in parent.ops)
    if isinstance(parent, ast.UnaryOp):
        return isinstance(parent.op, ast.Not)
    if isinstance(parent, (ast.If, ast.While, ast.IfExp, ast.Assert)):
        return parent.test is node
    return False


# ---------------------------------------------------------------------------------------
# Scopes: which binding a name refers to
# ---------------------------------------------------------------------------------------

_SCOPE_NODES = (
    ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp,
)


class Scope:
    """The names one module, function, class body or comprehension binds, with what each may be."""

    def __init__(self, kind: str, parent: Scope | None, declared: Mapping[str, str] | None = None):
        self.kind = kind
        self.parent = parent
        self.bindings: dict[str, set[str]] = {}
        self.modules: set[str] = set()
        self.declared = dict(declared or {})


def _declarations(body: Iterable[ast.AST]) -> dict[str, str]:
    found: dict[str, str] = {}
    stack = list(body)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            for name in node.names:
                found[name] = "global" if isinstance(node, ast.Global) else "nonlocal"
        elif not isinstance(node, _SCOPE_NODES):
            stack.extend(ast.iter_child_nodes(node))
    return found


class _Scopes:
    def __init__(self, stem: str, tree: ast.Module):
        self.stem = stem
        self.module = Scope("module", None)
        self.scope_of: dict[int, Scope] = {}
        self.annotations: set[int] = set()
        pending: list[tuple[ast.AST, Scope]] = [(statement, self.module) for statement in reversed(tree.body)]
        while pending:
            node, scope = pending.pop()
            pending.extend(reversed(self._visit(node, scope)))

    def bind(self, scope: Scope, name: str, origin: str = _LOCAL, module: bool = False) -> None:
        kind = scope.declared.get(name)
        if kind == "global":
            scope = self.module
        elif kind == "nonlocal":
            outer = scope.parent
            while outer is not None and outer.kind != "function":
                outer = outer.parent
            scope = outer or scope
        scope.bindings.setdefault(name, set()).add(origin)
        if module:
            scope.modules.add(name)

    def _type_parameters(self, node: ast.AST, scope: Scope) -> tuple[Scope, list[tuple[ast.AST, Scope]]]:
        """The scope PEP 695 type parameters open, and their bounds, constraints and defaults to visit in it."""

        parameters = getattr(node, "type_params", None) or []
        if not parameters:
            return scope, []
        typed = Scope("function", scope)
        work: list[tuple[ast.AST, Scope]] = []
        for parameter in parameters:
            self.scope_of[id(parameter)] = typed
            self.bind(typed, parameter.name)
            for expression in (getattr(parameter, "bound", None), getattr(parameter, "default_value", None)):
                if expression is not None:
                    work.append((expression, typed))
        return typed, work

    def _definition(self, scope: Scope, name: str) -> None:
        self.bind(scope, name, f"{self.stem}.{name}" if scope is self.module else _LOCAL)

    def _visit(self, node: ast.AST, scope: Scope) -> list[tuple[ast.AST, Scope]]:
        self.scope_of[id(node)] = scope
        if isinstance(node, ast.TypeAlias):
            self.scope_of[id(node.name)] = scope
            self._definition(scope, node.name.id)
            typed, work = self._type_parameters(node, scope)
            return work + [(node.value, typed)]
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            arguments = node.args
            outer: list[ast.AST] = [*arguments.defaults, *(d for d in arguments.kw_defaults if d is not None)]
            typed, work = (scope, []) if isinstance(node, ast.Lambda) else self._type_parameters(node, scope)
            if not isinstance(node, ast.Lambda):
                outer += node.decorator_list
                annotations = [arg.annotation for arg in _all_arguments(arguments) if arg.annotation is not None]
                annotations += [node.returns] if node.returns is not None else []
                self.annotations.update(id(annotation) for annotation in annotations)
                work += [(annotation, typed) for annotation in annotations]
                self._definition(scope, node.name)
            body = node.body if isinstance(node.body, list) else [node.body]
            inner = Scope("function", typed, _declarations(body))
            for arg in _all_arguments(arguments):
                self.scope_of[id(arg)] = inner
                self.bind(inner, arg.arg)
            return [(child, scope) for child in outer] + work + [(child, inner) for child in body]
        if isinstance(node, ast.ClassDef):
            self._definition(scope, node.name)
            typed, work = self._type_parameters(node, scope)
            inner = Scope("class", typed, _declarations(node.body))
            outer = [(child, scope) for child in node.decorator_list] + [(child, typed) for child in (*node.bases, *node.keywords)]
            return outer + work + [(child, inner) for child in node.body]
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            inner = Scope("comprehension", scope)
            work: list[tuple[ast.AST, Scope]] = [(node.generators[0].iter, scope)]
            for index, generator in enumerate(node.generators):
                self.scope_of[id(generator)] = inner
                work += [(generator.iter, inner)] if index else []
                work += [(generator.target, inner)] + [(condition, inner) for condition in generator.ifs]
            elements = (node.key, node.value) if isinstance(node, ast.DictComp) else (node.elt,)
            return work + [(element, inner) for element in elements]
        if isinstance(node, ast.NamedExpr):
            target = scope
            while target.kind == "comprehension" and target.parent is not None:
                target = target.parent
            self.scope_of[id(node.target)] = target
            self.bind(target, node.target.id)
            return [(node.value, scope)]
        if isinstance(node, ast.Import):
            for alias in node.names:
                local = alias.asname or alias.name.split(".")[0]
                self.bind(scope, local, alias.name if alias.asname else local, module=True)
        elif isinstance(node, ast.ImportFrom):
            prefix = "." * node.level + (node.module or "")
            for alias in node.names:
                if alias.name != "*":
                    origin = f"{prefix}{alias.name}" if prefix.endswith(".") else f"{prefix}.{alias.name}"
                    self.bind(scope, alias.asname or alias.name, origin)
        elif isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            self.bind(scope, node.id)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            self.bind(scope, node.name)
        elif isinstance(node, (ast.MatchAs, ast.MatchStar)) and node.name:
            self.bind(scope, node.name)
        elif isinstance(node, ast.MatchMapping) and node.rest:
            self.bind(scope, node.rest)
        elif isinstance(node, ast.AnnAssign):
            self.annotations.add(id(node.annotation))
        return [(child, scope) for child in ast.iter_child_nodes(node)]


# ---------------------------------------------------------------------------------------
# What one stem's source says
# ---------------------------------------------------------------------------------------


@dataclass
class StemFacts:
    """What one stem's source says, without running it."""

    stem: str
    tree: ast.Module
    scopes: _Scopes
    future_annotations: bool = False
    #: Module-level import bindings -> (module, imported name or None for a module).
    providers: dict[str, list[tuple[str, str | None]]] = field(default_factory=dict)
    import_nodes: list[ast.stmt] = field(default_factory=list)
    star_imports: list[ast.ImportFrom] = field(default_factory=list)
    #: Module-level statements and headers that are not definitions, with the names each binds.
    module_items: list[tuple[list[ast.AST], frozenset[str]]] = field(default_factory=list)
    units: dict[str, list[ast.AST]] = field(default_factory=dict)
    name_labels: dict[str, set[str]] = field(default_factory=dict)
    functions: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = field(default_factory=dict)
    classes: dict[str, ast.ClassDef] = field(default_factory=dict)
    values: dict[str, ast.expr] = field(default_factory=dict)
    wrappers: dict[str, tuple[int | None, str] | None] = field(default_factory=dict)
    opaque: dict[str, bool] = field(default_factory=dict)
    containers: set[str] | None = None
    #: The bodies of ``if __name__ == "__main__":``, which run only when the stem is executed as a script.
    main_blocks: list[ast.stmt] = field(default_factory=list)
    #: How a name no scope binds resolves; the tree analysis replaces it to see through star imports.
    unbound: Callable[[str], frozenset[str]] | None = None

    @classmethod
    def parse(cls, stem: str, source: str) -> StemFacts:
        tree = _parse(source, filename=f"{stem}.py")
        facts = cls(stem=stem, tree=tree, scopes=_Scopes(stem, tree))
        facts.future_annotations = any(
            isinstance(node, ast.ImportFrom) and node.module == "__future__" and any(a.name == "annotations" for a in node.names)
            for node in tree.body
        )
        facts._walk_module(tree.body)
        return facts

    # -- names -----------------------------------------------------------------------

    def resolve(self, node: ast.Name) -> tuple[frozenset[str], bool, bool]:
        """Origins of the binding a loaded name refers to, whether it is a module, and whether it is module-level."""

        scope = self.scopes.scope_of.get(id(node))
        if scope is None:
            return frozenset(), False, False
        current: Scope | None = scope
        first = True
        while current is not None:
            if (current.kind != "class" or first) and node.id in current.bindings:
                found = current is self.scopes.module
                return frozenset(current.bindings[node.id]), node.id in current.modules, found
            first = False
            current = current.parent
        if self.unbound is not None:
            return self.unbound(node.id), False, False
        return frozenset({f"builtins.{node.id}"}), False, False

    def walk(self, nodes: Iterable[ast.AST]) -> list[ast.AST]:
        """Every node under ``nodes``, without annotations where the stem never evaluates them."""

        skip = self.scopes.annotations if self.future_annotations else set()
        found: list[ast.AST] = []
        stack = list(nodes)
        while stack:
            node = stack.pop()
            if id(node) in skip:
                continue
            found.append(node)
            stack.extend(ast.iter_child_nodes(node))
        return found

    def module_references(self, nodes: Iterable[ast.AST]) -> set[str]:
        """Module-level names these nodes refer to."""

        return {
            node.id
            for node in self.walk(nodes)
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and self.resolve(node)[2]
        }

    # -- module structure ------------------------------------------------------------

    def _walk_module(self, body: list[ast.stmt]) -> None:
        for statement in body:
            if _is_main_block(statement):  # only the true branch runs as a script; the test and else run on import
                self.main_blocks.extend(statement.body)
                self._item([statement.test])
                self._walk_module(statement.orelse)
            elif isinstance(statement, (ast.Import, ast.ImportFrom)):
                self.import_nodes.append(statement)
                self._provide(statement)
            elif isinstance(statement, (ast.If, ast.While)):
                self._item([statement.test])
                self._walk_module(statement.body)
                self._walk_module(statement.orelse)
            elif isinstance(statement, (ast.For, ast.AsyncFor)):
                self._item([statement.target, statement.iter])
                self._walk_module(statement.body)
                self._walk_module(statement.orelse)
            elif isinstance(statement, (ast.With, ast.AsyncWith)):
                self._item(list(statement.items))
                self._walk_module(statement.body)
            elif isinstance(statement, (ast.Try, ast.TryStar)):
                self._walk_module(statement.body)
                for handler in statement.handlers:
                    self._item([handler.type] if handler.type is not None else [], {handler.name} if handler.name else set())
                    self._walk_module(handler.body)
                self._walk_module(statement.orelse)
                self._walk_module(statement.finalbody)
            elif isinstance(statement, ast.Match):
                patterns: list[ast.AST] = [statement.subject]
                for case in statement.cases:
                    patterns += [case.pattern] + ([case.guard] if case.guard is not None else [])
                self._item(patterns)
                for case in statement.cases:
                    self._walk_module(case.body)
            else:
                self._unit(statement)

    def _item(self, nodes: list[ast.AST], extra: Iterable[str] = ()) -> None:
        bound = set(extra)
        for node in self.walk(nodes):
            if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
                bound.add(node.id)
            elif isinstance(node, (ast.MatchAs, ast.MatchStar)) and node.name:
                bound.add(node.name)
            elif isinstance(node, ast.MatchMapping) and node.rest:
                bound.add(node.rest)
        if nodes or bound:
            self.module_items.append((nodes, frozenset(bound)))

    def _unit(self, statement: ast.stmt) -> None:
        names = _statement_names(statement)
        if not names:
            self._item([statement])
            return
        label = ",".join(sorted(set(names)))
        self.units.setdefault(label, []).append(statement)
        for name in names:
            self.name_labels.setdefault(name, set()).add(label)
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
            self.functions[statement.name] = statement
        elif isinstance(statement, ast.ClassDef):
            self.classes[statement.name] = statement
        elif isinstance(statement, ast.Assign) and len(names) == 1 and len(statement.targets) == 1:
            self.values[names[0]] = statement.value
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for node in ast.walk(statement):  # a unit that rebinds a module-level name is one of its definitions
                if isinstance(node, ast.Global):
                    for name in node.names:
                        self.name_labels.setdefault(name, set()).add(label)

    def _provide(self, statement: ast.Import | ast.ImportFrom) -> None:
        if isinstance(statement, ast.Import):
            for alias in statement.names:
                local = alias.asname or alias.name.split(".")[0]
                module = alias.name if alias.asname else local
                self.providers.setdefault(local, []).append((module, None))
            return
        module = "." * statement.level + (statement.module or "")
        for alias in statement.names:
            if alias.name == "*":
                self.star_imports.append(statement)
            else:
                self.providers.setdefault(alias.asname or alias.name, []).append((module, alias.name))


# ---------------------------------------------------------------------------------------
# The analyser
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Tree:
    """The entries of one script directory, and a reader for the source of each ``.py`` stem."""

    entries: frozenset[str]
    read: Callable[[str], str]


def tree_from_sources(sources: Mapping[str, str]) -> Tree:
    return Tree(frozenset(f"{stem}.py" for stem in sources), sources.__getitem__)


def directory_tree(directory: Path) -> Tree:
    entries = frozenset(path.name for path in directory.iterdir()) if directory.is_dir() else frozenset()
    return Tree(entries, lambda stem: _decoded((directory / f"{stem}.py").read_bytes()))


class TreeAnalysis:
    """Edges out of the core for one script tree."""

    def __init__(self, tree: Tree, membership: Membership):
        self.python = frozenset(name[:-3] for name in tree.entries if name.endswith(".py") and "." not in name[:-3])
        counts = Counter(name.split(".")[0] for name in tree.entries)
        self.siblings = frozenset(counts)
        #: A ``.py`` stem that a package directory, an extension module or another file of that name shadows.
        self.shadowed = frozenset(stem for stem in self.python if counts[stem] > 1)
        self.read = tree.read
        self.membership = membership
        self._facts: dict[str, StemFacts] = {}

    def facts(self, stem: str) -> StemFacts:
        if stem not in self._facts:
            facts = self._facts[stem] = StemFacts.parse(stem, self.read(stem))
            facts.unbound = functools.partial(self.unbound, facts)
            module = facts.scopes.module
            for name, value in facts.values.items():
                for target in self.load_targets(value, facts):
                    module.bindings.setdefault(name, set()).add(target)
                    module.modules.add(name)
        return self._facts[stem]

    def unbound(self, facts: StemFacts, name: str) -> frozenset[str]:
        """A name no scope binds: a builtin, a public binding of a core stem star-imported here, or unbound."""

        if name in _builtin_names() or _is_dunder(name):
            return frozenset({f"builtins.{name}"})
        found = set()
        for statement in facts.star_imports:
            module = statement.module or ""
            if statement.level or not module:
                continue
            if not self.is_core_module(module):
                found.add(f"{module}.{name}")  # the star import is an edge already; judge what it brings too
            elif not name.startswith("_") and name in self.facts(module).scopes.module.bindings:
                found.add(f"{module}.{name}")
        return frozenset(found or {f"<unbound>.{name}"})

    # -- classification --------------------------------------------------------------

    def is_core_module(self, module: str) -> bool:
        return module in self.python and module not in self.shadowed and self.membership.is_whole(module)

    def checked(self) -> list[str]:
        return [stem for stem in self.membership.checked(self.python) if stem not in self.shadowed]

    def allowed(
        self, tokens: tuple[str, ...], entries: tuple[str, ...], importing: bool, whole: bool = False, denied: tuple[str, ...] = ()
    ) -> str | None:
        """None when an entry covers the chain and no denied member follows its class in it.

        Otherwise the edge: the whole chain when ``whole``, else the first part of it no entry covers.
        """

        refused = any(tokens[: len(entry) - 1] == entry[:-1] and entry[-1] in tokens[len(entry) - 1 :] for entry in _allowlist(denied))
        listed = _allowlist(entries)
        if not refused and any(tokens[: len(entry)] == entry for entry in listed):
            return None
        if not refused and any(entry[: len(tokens)] == tokens for entry in listed):
            return None if importing else f"{chain_text(tokens)} used as a value"
        if whole or refused:
            return chain_text(tokens)
        return chain_text(tokens[: max((_shared(tokens, entry) for entry in listed), default=0) + 1])

    def judge(self, tokens: tuple[str, ...], packet: bool, importing: bool = False) -> str | None:
        """The edge a chain of names and calls is from core code, or None when it is allowed."""

        top = tokens[0]
        head = ".".join(tokens[:2]) if len(tokens) > 1 and tokens[1] != "()" else top
        if top in self.siblings:
            return None if self.is_core_module(top) else head
        if top.startswith(self.membership.prefix):
            return head  # a core stem that is not in this tree cannot be what gets imported
        if top == "builtins" and not importing:
            name = tokens[1] if len(tokens) > 1 else ""
            if name in DENIED_BUILTINS:
                return chain_text(tokens)
            if name in ATTRIBUTE_BUILTINS and tokens[2:3] != ("()",):
                return f"builtins.{name} used as a value"
            return None
        if top == "<unbound>":
            return f"unbound name {tokens[1]}"
        if top == "yaml":
            if ".".join(tokens[:2]) in (*YAML_LOADING, *YAML_DUMPING) and (importing or tokens[2:3] == ("()",)):
                return None  # each call is judged by its loader or dumper
            return self.allowed(tokens, YAML_ALLOWED, importing)
        if top in self.membership.allowed:
            return None
        if top in self.membership.packet_only:
            return self.allowed(tokens, PACKET_ALLOWED, importing) if packet else head
        if top in sys.stdlib_module_names:
            return self.allowed(tokens, STDLIB_ALLOWED, importing, whole=True, denied=STDLIB_DENIED)
        return head

    def keyed(self, edge: str, label: str) -> str:
        """A standard-library or builtin edge with the top-level name it is in, so the same use elsewhere is new."""

        head = re.split(r"[ .(\[]", edge)[0]
        if head in self.siblings or head not in sys.stdlib_module_names:  # ``builtins`` is a standard module name
            return edge
        return f"{edge} in {label}"

    def canonical(self, tokens: tuple[str, ...], depth: int = 0) -> set[tuple[tuple[str, ...], str | None]]:
        """The chain with a core stem's re-exported names replaced by what they re-export."""

        if depth > 8 or len(tokens) < 2 or tokens[1] == "()" or not self.is_core_module(tokens[0]):
            return {(tokens, None)}
        origins = self.origins(tokens[0], tokens[1])
        if not origins:
            return {(tokens, None)}
        return {(resolved, tokens[0]) for origin in origins for resolved, _ in self.canonical(_split(origin) + tokens[2:], depth + 1)}

    # -- names -----------------------------------------------------------------------

    def qualnames(self, node: ast.AST, facts: StemFacts) -> set[str]:
        parts: list[str] = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if not isinstance(node, ast.Name):
            return set()
        found = set()
        for origin in facts.resolve(node)[0] - {_LOCAL}:
            for tokens, _via in self.canonical(_split(origin) + tuple(reversed(parts))):
                found.add(".".join(tokens))
        return found

    @staticmethod
    def chain_up(node: ast.AST, parents: Mapping[int, ast.AST]) -> tuple[str, ...]:
        """The attribute reads and calls applied to ``node``, outward."""

        tokens: list[str] = []
        while True:
            parent = parents.get(id(node))
            if isinstance(parent, ast.Attribute) and parent.value is node:
                tokens.append(parent.attr)
            elif isinstance(parent, ast.Call) and parent.func is node:
                tokens.append("()")
            else:
                return tuple(tokens)
            node = parent

    @staticmethod
    def calls_up(node: ast.AST, parents: Mapping[int, ast.AST]) -> list[ast.Call]:
        """The calls among the attribute reads and calls applied to ``node``, outward."""

        calls = []
        while True:
            parent = parents.get(id(node))
            if isinstance(parent, ast.Call) and parent.func is node:
                calls.append(parent)
            elif not (isinstance(parent, ast.Attribute) and parent.value is node):
                return calls
            node = parent

    # -- loaders ---------------------------------------------------------------------

    def loader_spec(self, qualname: str) -> tuple[int | None, str] | None:
        if qualname in LOADERS:
            return LOADERS[qualname]
        module, _, name = qualname.rpartition(".")
        if module not in self.python:
            return None
        return self.wrapper_spec(self.facts(module), name)

    def wrapper_spec(self, facts: StemFacts, name: str) -> tuple[int | None, str] | None:
        """A top-level function that hands one of its own parameters to a loader is a loader.

        Its call sites are resolved like loader calls. The forwarding call inside it stays an
        unresolved edge of the function itself, since code outside the core may call it.
        """

        if name in facts.wrappers:
            return facts.wrappers[name]
        facts.wrappers[name] = None  # a recursive wrapper resolves to "not a loader" while in progress
        function = facts.functions.get(name)
        if function is None:
            return None
        positional, parameters = _parameters(function)
        rebound = _rebound(function)
        for node in ast.walk(function):
            if not isinstance(node, ast.Call):
                continue
            for qualname in self.qualnames(node.func, facts):
                spec = self.loader_spec(qualname)
                argument = _call_argument(node, spec) if spec else None
                if isinstance(argument, ast.Name) and argument.id in parameters and argument.id not in rebound:
                    index = positional.index(argument.id) if argument.id in positional else None
                    facts.wrappers[name] = (index, argument.id)
                    return facts.wrappers[name]
        return None

    def opaque(self, qualname: str) -> bool:
        """A core-stem function, other than a plain wrapper, whose own edges let it load what its callers cannot name.

        Its own edges are its stem's already; this makes each call of it from another stem an edge too.
        A function in an engine stem needs none: importing it is the edge.
        """

        module, _, name = qualname.rpartition(".")
        if not self.is_core_module(module) or self.loader_spec(qualname) is not None:
            return False
        facts = self.facts(module)
        if name in facts.opaque:
            return facts.opaque[name]
        facts.opaque[name] = False  # recursion resolves to "not opaque" while in progress
        function = facts.functions.get(name)
        if function is None:
            return False
        edges = self.scan([function], facts, module == self.membership.packet_stem, name)
        facts.opaque[name] = any(self._can_load(edge) for edge in edges)
        return facts.opaque[name]

    def _can_load(self, edge: str) -> bool:
        head = re.split(r"[ .(\[]", edge)[0]
        return edge.startswith("<") or (head not in self.siblings and not head.startswith(self.membership.prefix))

    def load_targets(self, value: ast.expr, facts: StemFacts) -> set[str]:
        """The stems a loader call with a literal argument loads."""

        if not isinstance(value, ast.Call):
            return set()
        found = set()
        for qualname in self.qualnames(value.func, facts):
            spec = self.loader_spec(qualname)
            target = _literal(_call_argument(value, spec)) if spec else None
            if target is not None:
                found.add(target)
        return found

    def is_load(self, value: ast.AST, facts: StemFacts) -> bool:
        if not isinstance(value, ast.Call):
            return False
        return any(self.loader_spec(q) is not None or self.opaque(q) for q in self.qualnames(value.func, facts))

    def loader_containers(self, facts: StemFacts) -> set[str]:
        """Module-level names that loaded modules are stored in: reading one is a load."""

        if facts.containers is None:
            found = set()
            for node in ast.walk(facts.tree):
                if isinstance(node, ast.Assign) and self.is_load(node.value, facts):
                    found |= {
                        target.value.id
                        for target in node.targets
                        if isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name)
                    }
                if not isinstance(node, ast.Call):
                    continue
                if any(self.loader_spec(q) for q in self.qualnames(node.func, facts)):
                    found |= {
                        item.value.id for item in node.keywords if item.arg == "cache" and isinstance(item.value, ast.Name)
                    }
                func = node.func
                if (
                    isinstance(func, ast.Attribute)
                    and func.attr == "setdefault"
                    and isinstance(func.value, ast.Name)
                    and len(node.args) == 2
                    and self.is_load(node.args[1], facts)
                ):
                    found.add(func.value.id)
            facts.containers = found & set(facts.name_labels)
        return facts.containers

    def safe_class(self, node: ast.expr, facts: StemFacts, safe: tuple[str, ...], depth: int = 0) -> bool:
        qualnames = self.qualnames(node, facts)
        if not qualnames or depth > 8:
            return False
        for qualname in qualnames:
            if qualname in safe:
                continue
            module, _, name = qualname.rpartition(".")
            if not self.is_core_module(module) and module != facts.stem:
                return False
            owner = self.facts(module)
            derived = owner.classes.get(name)
            if derived is None or not derived.bases or not all(
                self.safe_class(base, owner, safe, depth + 1) for base in derived.bases
            ):
                return False
        return True

    # -- re-exports ------------------------------------------------------------------

    def origins(self, stem: str, name: str, seen: frozenset[tuple[str, str]] | None = None) -> set[str]:
        """What a core stem's module-level ``name`` really is, when it is a re-export."""

        seen = seen or frozenset()
        if (stem, name) in seen or not self.is_core_module(stem):
            return set()
        seen = seen | {(stem, name)}
        facts = self.facts(stem)
        found: set[str] = set()
        for module, imported in facts.providers.get(name, ()):
            if imported is not None and self.is_core_module(module):
                found |= self.origins(module, imported, seen)
            else:
                found.add(f"{module}.{imported}" if imported else module)
        value = facts.values.get(name)
        if isinstance(value, (ast.Name, ast.Attribute)):
            for qualname in self.qualnames(value, facts):
                head, _, rest = qualname.partition(".")
                if head == stem and rest:
                    found |= self.origins(stem, rest.split(".")[0], seen)
                elif self.is_core_module(head) and rest:
                    found |= self.origins(head, rest.split(".")[0], seen)
                elif head != stem:
                    found.add(qualname)
        found |= self.load_targets(value, facts) if value is not None else set()
        return found

    def relayed(self, stem: str, name: str, packet: bool) -> set[str]:
        return {
            f"{edge} via {stem}"
            for origin in self.origins(stem, name)
            if (edge := self.judge(_split(origin), packet, importing=True))
        }

    # -- scanning --------------------------------------------------------------------

    def import_targets(self, node: ast.Import | ast.ImportFrom, facts: StemFacts, packet: bool) -> set[str]:
        found = set()
        if isinstance(node, ast.Import):
            return {edge for alias in node.names if (edge := self.judge(_split(alias.name), packet, importing=True))}
        module = "." * node.level + (node.module or "")
        for alias in node.names:
            if node.level:
                found.add(f"{module}{alias.name}" if module.endswith(".") else f"{module}.{alias.name}")
            elif alias.name == "*":
                if self.is_core_module(module):
                    for name in sorted(self.facts(module).providers):
                        found |= self.relayed(module, name, packet)
                elif module.split(".")[0] not in self.membership.allowed and not (
                    packet and module.split(".")[0] in self.membership.packet_only
                ):
                    found.add(f"{module}.*")
            elif edge := self.judge(_split(module) + (alias.name,), packet, importing=True):
                found.add(edge)
            elif self.is_core_module(module):
                found |= self.relayed(module, alias.name, packet)
        return found

    def scan(self, nodes: Iterable[ast.AST], facts: StemFacts, packet: bool, label: str) -> set[str]:
        """Every edge these nodes make, at any nesting depth; ``label`` names the top-level unit they are in."""

        walked = facts.walk(nodes)
        parents = {id(child): node for node in walked for child in ast.iter_child_nodes(node)}
        containers = self.loader_containers(facts)
        # The first pass judges calls, imports and subscripts. A call of ``getattr`` with a literal name is
        # judged there as the attribute read it is, and the name it reads from goes into ``exempt`` so that
        # the second pass, which judges every name by its chain, does not also call it a value.
        exempt: set[int] = set()
        found: set[str] = set()
        for node in walked:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                found |= self.import_targets(node, facts, packet)
            elif isinstance(node, ast.Call):
                found |= self.call_targets(node, facts, packet, parents, containers, exempt, label)
            elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load):
                found |= self.subscript_targets(node, facts, packet, parents, containers, label)
        for node in walked:
            if isinstance(node, ast.Attribute):
                found |= _attribute_edges(node.attr) - ({f"attribute {node.attr}"} if self.super_dunder(node, facts, parents) else set())
                if isinstance(node.ctx, (ast.Store, ast.Del)):
                    found |= self.stored(node.value, node.attr, facts)
                call = parents.get(id(node))
                if node.attr == "astimezone" and isinstance(call, ast.Call) and call.func is node and not (call.args or call.keywords):
                    found.add("astimezone() without a zone")
            elif isinstance(node, ast.MatchClass):
                for attribute in node.kwd_attrs:  # ``case C(name=x)`` reads ``subject.name``
                    found |= _attribute_edges(attribute)
                    for qualname in self.qualnames(node.cls, facts):
                        if edge := self.judge((*_split(qualname), attribute), packet):
                            found.add(edge)
            elif isinstance(node, ast.Subscript):
                key = _literal(node.slice)
                if key is not None and _is_dunder(key):
                    found.add(f"subscript {key!r}")
            elif isinstance(node, ast.Name):
                found |= self.name_targets(node, facts, packet, parents, containers, exempt, label)
        return {self.keyed(edge, label) for edge in found}

    def super_dunder(self, node: ast.Attribute, facts: StemFacts, parents: Mapping[int, ast.AST]) -> bool:
        """``super().__eq__`` and the like, or ``object.__setattr__(self, ...)`` inside ``__post_init__``."""

        if node.attr not in SUPER_DUNDERS:
            return False
        base = node.value
        if isinstance(base, ast.Call) and isinstance(base.func, ast.Name) and "builtins.super" in facts.resolve(base.func)[0]:
            return True
        values = {f"builtins.{name}" for name in ("bytes", "complex", "float", "frozenset", "int", "str", "tuple")}
        if isinstance(base, ast.Name) and facts.resolve(base)[0] & values:
            return True
        call = parents.get(id(node))
        if not (isinstance(base, ast.Name) and "builtins.object" in facts.resolve(base)[0] and isinstance(call, ast.Call)):
            return False
        if call.func is not node or not call.args or not (isinstance(call.args[0], ast.Name) and call.args[0].id == "self"):
            return False
        enclosing = parents.get(id(call))
        while enclosing is not None and not isinstance(enclosing, (ast.FunctionDef, ast.AsyncFunctionDef)):
            enclosing = parents.get(id(enclosing))
        return enclosing is not None and enclosing.name == "__post_init__"

    def stored(self, base: ast.expr, attribute: str, facts: StemFacts) -> set[str]:
        """A store into an attribute of an imported module or of a class that is not core code."""

        parts: list[str] = []
        while isinstance(base, ast.Attribute):
            parts.append(base.attr)
            base = base.value
        if not isinstance(base, ast.Name):
            return set()
        found = set()
        for origin in facts.resolve(base)[0] - {_LOCAL}:
            for tokens, _via in self.canonical(_split(origin) + tuple(reversed(parts))):
                if tokens[0] != facts.stem and not self.is_core_module(tokens[0]):
                    found.add(f"store {chain_text((*tokens, attribute))}")
        return found

    def name_targets(self, node: ast.Name, facts, packet, parents, containers, exempt, label) -> set[str]:
        found: set[str] = set()
        loaded = isinstance(node.ctx, ast.Load)
        origins, is_module, at_module = facts.resolve(node) if loaded else (frozenset(), False, False)
        if _is_dunder(node.id):
            scope = facts.scopes.scope_of.get(id(node))
            if not loaded and node.id not in STORED_DUNDERS and not (scope is not None and scope.kind == "class"):
                found.add(f"name {node.id}")  # a class body may name its own dunder methods: ``__str__ = __repr__``
            elif loaded and node.id not in INERT_DUNDERS and any(origin.startswith("builtins.") for origin in origins) and not (
                node.id in DENIED_BUILTINS and f"builtins.{node.id}" in origins
            ):
                found.add(f"name {node.id}")
        if not loaded:
            if node.id in YAML_REGISTRATION:
                found.add(f"yaml registration {node.id}")
            return found
        if node.id in containers and at_module and not self.container_use_is_read(node, parents, facts):  # a cache of loads
            found.add(f"{_DYNAMIC} {facts.stem}.{node.id} used as a value in {label}")
        if id(node) in exempt:
            return found
        parent = parents.get(id(node))
        tokens = self.chain_up(node, parents)
        if not tokens and _is_inert_use(node, parent):
            return found
        called_at = tokens.index("()") if "()" in tokens else len(tokens)
        # In module-level code a call's arguments are part of a whole-chain edge, so a second
        # ``sys.path.insert(0, elsewhere)`` beside a recorded one is a new edge.
        module_code = label == _MODULE_SCOPE or not any(n in facts.functions or n in facts.classes for n in label.split(","))
        for origin in origins - {_LOCAL}:
            base = _split(origin)
            if base[0] != facts.stem:  # inside its own stem the closure decides
                for resolved, via in self.canonical(base + tokens):
                    if edge := self.judge(resolved, packet):
                        if module_code and edge == chain_text(resolved):
                            edge = _with_arguments(resolved, self.calls_up(node, parents))
                        found.add(f"{edge} via {via}" if via else edge)
            if called_at == len(tokens):
                for resolved, _via in self.canonical(base + tokens):
                    qualname = ".".join(resolved)
                    if self.loader_spec(qualname) or (resolved[0] != facts.stem and self.opaque(qualname)):
                        found.add(f"{_DYNAMIC} {qualname} used as a value in {label}")
            if is_module and not tokens:
                found.add(f"{origin} used as a value")
        return found

    def container_use_is_read(self, node: ast.Name, parents: Mapping[int, ast.AST], facts: StemFacts) -> bool:
        parent = parents.get(id(node))
        if isinstance(parent, ast.Subscript) and parent.value is node:
            return True  # a read is resolved by its key; a write stores
        if isinstance(parent, ast.Compare) and node is not parent.left:
            return all(isinstance(op, (ast.In, ast.NotIn)) for op in parent.ops)
        if isinstance(parent, ast.Attribute) and parent.attr in {"get", "pop", "setdefault"}:
            return isinstance(parents.get(id(parent)), ast.Call)
        if isinstance(parent, ast.keyword) and parent.arg == "cache":
            call = parents.get(id(parent))
            return isinstance(call, ast.Call) and any(self.loader_spec(q) for q in self.qualnames(call.func, facts))
        return False

    @staticmethod
    def _suffix(node: ast.AST, parents: Mapping[int, ast.AST]) -> tuple[str, ...]:
        parent = parents.get(id(node))
        return (parent.attr,) if isinstance(parent, ast.Attribute) and parent.value is node else ()

    def _resolved(self, key: ast.expr | None, text: str, node: ast.AST, parents, packet: bool, label: str, bracket=False) -> set[str]:
        target = _literal(key)
        if target is None:
            shown = f"{text}[{_text(key)}]" if bracket else f"{text}({_text(key)})"
            return {f"{_DYNAMIC} {shown} in {label}"}
        edge = self.judge(_split(target) + self._suffix(node, parents), packet, importing=True)
        return {edge} if edge else set()

    def subscript_targets(self, node: ast.Subscript, facts, packet, parents, containers, label) -> set[str]:
        if _SYS_MODULES in self.qualnames(node.value, facts):
            return self._resolved(node.slice, _SYS_MODULES, node, parents, packet, label, bracket=True)
        if isinstance(node.value, ast.Name) and node.value.id in containers and facts.resolve(node.value)[2]:
            return self._resolved(node.slice, f"{facts.stem}.{node.value.id}", node, parents, packet, label, bracket=True)
        return set()

    def call_targets(self, call: ast.Call, facts, packet, parents, containers, exempt, label) -> set[str]:
        qualnames = self.qualnames(call.func, facts)
        loading, dumping = qualnames & set(YAML_LOADING), qualnames & set(YAML_DUMPING)
        if loading or dumping:
            found = set()
            loader = _call_argument(call, (1, "Loader"))
            if loading and (loader is None or not self.safe_class(loader, facts, YAML_SAFE_LOADERS)):
                found |= {f"{qualname} without a safe loader" for qualname in loading}
            dumper = _call_argument(call, (2, "Dumper"))
            if dumping and (dumper is None or not self.safe_class(dumper, facts, YAML_SAFE_DUMPERS)):
                found |= {f"{qualname} without a safe dumper" for qualname in dumping}
            return found
        reached = sorted(q for q in qualnames if q.startswith("builtins.") and q[9:] in ATTRIBUTE_BUILTINS)
        if reached:
            name = call.args[1] if len(call.args) > 1 else None
            literal = _literal(name)
            if literal is None or not literal.isidentifier() or _is_dunder(literal) or any(isinstance(a, ast.Starred) for a in call.args):
                return {f"{qualname}({_text(name)})" for qualname in reached}
            if reached == ["builtins.getattr"]:
                return self.attribute_read(call.args[0], literal, call, facts, packet, parents, exempt)
            named = _attribute_edges(literal)
            return named | (self.stored(call.args[0], literal, facts) if call.args else set())
        func = call.func
        key = call.args[0] if call.args else None
        if isinstance(func, ast.Attribute) and func.attr in {"get", "pop", "setdefault"}:
            if isinstance(func.value, ast.Name) and func.value.id in containers and facts.resolve(func.value)[2]:
                return self._resolved(key, f"{facts.stem}.{func.value.id}", call, parents, packet, label, bracket=True)
            if _SYS_MODULES in self.qualnames(func.value, facts):
                return self._resolved(key, _SYS_MODULES, call, parents, packet, label, bracket=True)
        found = set()
        for qualname in qualnames:
            spec = self.loader_spec(qualname)
            if spec is not None:
                found |= self._resolved(_call_argument(call, spec), qualname, call, parents, packet, label)
            elif qualname.rpartition(".")[0] != facts.stem and self.opaque(qualname):
                arguments = ", ".join(_text(arg) for arg in (*call.args, *(item.value for item in call.keywords)))
                found.add(f"{_DYNAMIC} {qualname}({arguments}) in {label}")
        return found

    def attribute_read(self, base: ast.expr, attribute: str, call: ast.Call, facts, packet, parents, exempt) -> set[str]:
        """``getattr(base, "attribute")``, judged as the attribute read it is."""

        found = _attribute_edges(attribute)
        parts: list[str] = []
        while isinstance(base, ast.Attribute):
            parts.append(base.attr)
            base = base.value
        if not isinstance(base, ast.Name):
            return found
        exempt.add(id(base))
        rest = (*reversed(parts), attribute, *self.chain_up(call, parents))
        for origin in facts.resolve(base)[0] - {_LOCAL}:
            if _split(origin)[0] == facts.stem:
                continue
            for resolved, via in self.canonical(_split(origin) + rest):
                if edge := self.judge(resolved, packet):
                    found.add(f"{edge} via {via}" if via else edge)
        return found

    def mutates(self, nodes: list[ast.AST], facts: StemFacts, reached: set[str]) -> bool:
        """Code that stores into a module-level name core code reaches, or into a loaded core or mixed stem.

        A module-level assignment also counts when its value calls such a name: that call runs on import.
        """

        def touches(base: ast.expr) -> bool:
            while isinstance(base, (ast.Attribute, ast.Subscript)):
                base = base.value
            if isinstance(base, ast.Call):
                return any(self.membership.is_whole(t) or t in self.membership.split for t in self.load_targets(base, facts))
            if not isinstance(base, ast.Name):
                return False
            origins, _is_module, at_module = facts.resolve(base)
            stems = {origin.split(".")[0] for origin in origins if origin and origin.count(".") == 0}
            return (at_module and base.id in reached) or any(self.membership.is_whole(t) or t in self.membership.split for t in stems)

        assignment = all(isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)) for node in nodes)
        for node in facts.walk(nodes):
            if isinstance(node, (ast.Attribute, ast.Subscript)) and isinstance(node.ctx, (ast.Store, ast.Del)) and touches(node.value):
                return True
            if isinstance(node, ast.Call):
                names = self.qualnames(node.func, facts)
                if names & {"builtins.setattr", "builtins.delattr"} and node.args and touches(node.args[0]):
                    return True
                if assignment and touches(node.func):
                    return True
        return False

    def writes_namespace(self, nodes: Iterable[ast.AST], facts: StemFacts) -> bool:
        """Code that can rebind the stem's module-level names other than by assigning them."""

        reaching = {"builtins.globals", "builtins.__builtins__", "builtins.__import__"}
        bare = {"builtins.locals", "builtins.vars"}  # with an argument, these read another object
        walked = facts.walk(nodes)
        parents = {id(child): node for node in walked for child in ast.iter_child_nodes(node)}
        for node in walked:
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                origins = facts.resolve(node)[0]
                if origins & reaching or facts.stem in origins:
                    return True
                parent = parents.get(id(node))
                if origins & bare and not (isinstance(parent, ast.Call) and parent.func is node and parent.args):
                    return True
            elif isinstance(node, ast.Attribute) and _SYS_MODULES in self.qualnames(node, facts):
                return True
        return False

    # -- per stem --------------------------------------------------------------------

    def closure(
        self, facts: StemFacts, seeds: Iterable[str], engine: frozenset[str], stop: Iterable[str] = (), labels: Iterable[str] = ()
    ) -> tuple[set[str], dict[str, set[str]]]:
        """Labels a set of names (and of extra labels) reaches inside its stem, and the engine names they reach."""

        stop = set(stop)
        reached: set[str] = set()
        engine_reached: dict[str, set[str]] = {}
        pending = sorted(labels) + [label for name in sorted(seeds) for label in sorted(facts.name_labels.get(name, ()))]
        while pending:
            label = pending.pop()
            if label in reached:
                continue
            reached.add(label)
            for name in sorted(facts.module_references(facts.units[label])):
                if name in engine and name in facts.name_labels:
                    engine_reached.setdefault(f"{facts.stem}.{name}", set()).add(label)
                elif name in facts.name_labels:
                    pending.extend(sorted(facts.name_labels[name] - reached - stop))
        return reached, engine_reached

    def stem_edges(self, stem: str) -> dict[Edge, set[str]]:
        """Edges of one stem, each with the top-level names (or ``<module>``) it was found in."""

        facts = self.facts(stem)
        split = self.membership.split.get(stem)
        found: dict[str, set[str]] = {}

        def add(targets: Iterable[str], label: str) -> None:
            for target in targets:
                found.setdefault(target, set()).add(label)

        if split is None:
            packet = stem == self.membership.packet_stem
            add(self.scan(facts.main_blocks, facts, packet, _MODULE_SCOPE), _MODULE_SCOPE)
            add(self.scan(facts.import_nodes, facts, packet, _MODULE_SCOPE), _MODULE_SCOPE)
            for nodes, _bound in facts.module_items:
                add(self.scan(nodes, facts, packet, _MODULE_SCOPE), _MODULE_SCOPE)
            for label, nodes in facts.units.items():
                add(self.scan(nodes, facts, packet, label), label)
            return {(stem, target): labels for target, labels in found.items()}
        # A mixed stem. Module-level statements that are not definitions run on import, so they are core
        # unless they bind only engine names; the names they reach join the core like the listed ones.
        items = [nodes for nodes, bound in facts.module_items if not (bound and bound <= split.engine)]
        flat = [node for nodes in items for node in nodes]
        referenced = facts.module_references(flat)
        for name in sorted(referenced & split.engine & set(facts.name_labels)):
            add({f"{stem}.{name}"}, _MODULE_SCOPE)
        extra = (referenced - split.engine) | split.core
        # Units that rebind the stem's namespace, or that store into something core code reaches, are core
        # too. Storing can only be judged once the core is known, so grow it until nothing more joins.
        rebinding = {label for label, nodes in facts.units.items() if self.writes_namespace(nodes, facts)}
        while True:
            core_labels, engine_reached = self.closure(facts, extra, split.engine, labels=rebinding)
            reached = {name for name, labels in facts.name_labels.items() if labels & core_labels}
            joining = {label for label, nodes in facts.units.items() if label not in core_labels and self.mutates(nodes, facts, reached)}
            if not joining:
                break
            rebinding |= joining
        # The packet permission: what the packet names reach, less what any other core code reaches too.
        # ``seeds`` are the packet names' own units; ``shared`` is the core reached without passing through
        # them, so a helper both sides use is not permitted.
        seeds = {label for name in split.packet for label in facts.name_labels.get(name, ())}
        packet_labels, _ = self.closure(facts, split.packet, split.engine)
        shared, _ = self.closure(facts, extra - split.packet, split.engine, stop=seeds, labels=rebinding - seeds)
        permitted = seeds | (packet_labels - shared)
        for target, labels in engine_reached.items():
            for label in labels:
                add({target}, label)
        for label in sorted(core_labels):
            add(self.scan(facts.units[label], facts, label in permitted, label), label)
        add(self.scan(flat, facts, False, _MODULE_SCOPE), _MODULE_SCOPE)
        for statement in facts.import_nodes:
            if set(_import_names(statement)) & split.core:  # an import that rebinds a core name is core code
                add(self.scan([statement], facts, False, _MODULE_SCOPE), _MODULE_SCOPE)
        for statement in facts.star_imports:  # cannot be attributed, so it counts against the core
            add({self.keyed(edge, _MODULE_SCOPE) for edge in self.import_targets(statement, facts, False)}, _MODULE_SCOPE)
        return {(stem, target): labels for target, labels in found.items()}

    def edges(self) -> dict[Edge, set[str]]:
        found: dict[Edge, set[str]] = {}
        for stem in self.checked():
            found.update(self.stem_edges(stem))
        return found

    # -- definitions -----------------------------------------------------------------

    def definition(self, stem: str, name: str) -> str:
        """What ``name`` is in ``stem``: its definitions and imports, without positions."""

        facts = self.facts(stem)
        units = [ast.dump(node) for label in sorted(facts.name_labels.get(name, ())) for node in facts.units[label]]
        return "\n".join(units + [repr(provided) for provided in facts.providers.get(name, ())])

    def top_names(self, stem: str) -> set[str]:
        """Names a stem defines or re-exports from a sibling stem."""

        if stem not in self.python:
            return set()
        facts = self.facts(stem)
        imported = {name for name, provided in facts.providers.items() if any(m.split(".")[0] in self.siblings for m, _ in provided)}
        return set(facts.name_labels) | imported

    def defines_core(self, stem: str, name: str) -> bool:
        if stem not in self.python or stem in self.shadowed or name not in self.top_names(stem):
            return False
        split = self.membership.split.get(stem)
        return self.membership.is_whole(stem) or (split is not None and name in split.core)

    def core_definitions(self) -> set[tuple[str, str]]:
        return {(stem, name) for stem in self.checked() for name in self.top_names(stem) if self.defines_core(stem, name)}


def directory_analysis(directory: Path, membership: Membership) -> TreeAnalysis:
    return TreeAnalysis(directory_tree(directory), membership)


def analyse_sources(sources: Mapping[str, str], membership: Membership) -> dict[Edge, set[str]]:
    return TreeAnalysis(tree_from_sources(sources), membership).edges()


@functools.cache
def tree_analysis(relative: str) -> TreeAnalysis:
    return directory_analysis(REPO_ROOT / relative, MEMBERSHIP)


@functools.cache
def tree_edges(relative: str) -> dict[Edge, set[str]]:
    return tree_analysis(relative).edges()


def membership_gaps(analysis: TreeAnalysis, whole: Iterable[str], split: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """Members the tree no longer has: a stem that is gone or shadowed, or a core name its stem no longer defines.

    A shadowed stem is one that a package directory or another file of that name hides from ``import``.
    """

    gaps = [stem for stem in (*whole, *split) if stem not in analysis.python]
    gaps += [
        f"{stem} (shadowed by another entry of the script directory)"
        for stem in sorted(analysis.shadowed)
        if stem in whole or stem in split or stem.startswith(analysis.membership.prefix)
    ]
    for stem, parts in split.items():
        if stem in analysis.python:
            labels = analysis.facts(stem).name_labels
            gaps += [f"{stem}.{name}" for name in parts["core"] if name not in labels]
    return gaps


# ---------------------------------------------------------------------------------------
# The baseline file
# ---------------------------------------------------------------------------------------


class BaselineInvalid(ValueError):
    """The baseline file is not in its one accepted layout."""


def entry_digest(entry: Edge) -> str:
    return hashlib.sha256("\x1f".join(entry).encode("utf-8")).hexdigest()[:16]


def render_baseline(entries: Iterable[Edge], basis: str = BASIS_COMMIT) -> str:
    lines = [json.dumps(list(entry), ensure_ascii=True) for entry in entries]
    body = ",\n".join(f"    {line}" for line in lines)
    edges = f"[\n{body}\n  ]" if lines else "[]"
    return (
        "{\n"
        f'  "format": {json.dumps(BASELINE_FORMAT)},\n'
        f'  "version": {BASELINE_FORMAT_VERSION},\n'
        f'  "basis": {json.dumps(basis)},\n'
        f'  "edges": {edges}\n'
        "}\n"
    )


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise BaselineInvalid(f"duplicate key in {keys}")
    return dict(pairs)


def parse_baseline(text: str, basis: str = BASIS_COMMIT, version: int = BASELINE_FORMAT_VERSION) -> tuple[Edge, ...]:
    """Entries of a baseline file, which must be in the layout ``version`` and name ``basis``."""

    if version != BASELINE_FORMAT_VERSION:
        raise BaselineInvalid(f"format version {version!r} is not the version {BASELINE_FORMAT_VERSION} read here")
    try:
        document = json.loads(text, object_pairs_hook=_unique_keys)
    except json.JSONDecodeError as error:
        raise BaselineInvalid(f"not JSON: {error}") from error
    if not isinstance(document, dict) or set(document) != {"format", "version", "basis", "edges"}:
        raise BaselineInvalid("expected exactly the keys format, version, basis and edges")
    if document["format"] != BASELINE_FORMAT or document["version"] != version:
        raise BaselineInvalid(f"format {document['format']!r} version {document['version']!r} is not version {version}")
    if document["basis"] != basis:
        raise BaselineInvalid(f"basis {document['basis']!r} is not {basis!r}")
    edges = document["edges"]
    if not isinstance(edges, list) or not all(
        isinstance(entry, list) and len(entry) == 2 and all(isinstance(part, str) and part for part in entry)
        for entry in edges
    ):
        raise BaselineInvalid("edges must be a list of [stem, target] string pairs")
    entries = tuple(tuple(entry) for entry in edges)
    if list(entries) != sorted(set(entries)):
        raise BaselineInvalid("edges must be sorted and unique")
    if text != render_baseline(entries, basis):
        raise BaselineInvalid("layout differs from the one accepted layout (indentation, spacing, final newline)")
    return entries  # type: ignore[return-value]


def frozen_reference_failures(entries: Iterable[Edge], ceiling: int, digests: frozenset[str]) -> list[str]:
    entries = list(entries)
    failures = []
    if len(entries) > ceiling:
        failures.append(f"{len(entries)} entries exceed the ceiling of {ceiling} written in {MODULE_RELATIVE}")
    for entry in entries:
        if entry_digest(entry) not in digests:
            failures.append(f"{list(entry)} is not an edge frozen at {BASIS_COMMIT[:12]}; entries cannot be added")
    return failures


def ratchet_failures(found: Mapping[Edge, set[str]], entries: Iterable[Edge], tree: str) -> list[str]:
    entries = set(entries)
    new = sorted(set(found) - entries)
    callers: dict[tuple[str, str], list[str]] = {}
    for stem, target in new:  # one forbidden function called from many places is one message
        if (match := re.fullmatch(r"<dynamic> ([\w.]+)\(.*\) in (\S+)", target)) and "used as a value" not in target:
            callers.setdefault((stem, match.group(1)), []).append(match.group(2))
    grouped = {key for key, names in callers.items() if len(set(names)) > 1}
    failures = [
        f"{tree}: new edges out of the verification core: {stem} calls {callee}, which loads what its callers cannot name, "
        f"from {len(set(names))} places ({', '.join(sorted(set(names)))}). Remove that load from {callee}; "
        f"{BASELINE_RELATIVE} only shrinks."
        for (stem, callee), names in sorted(callers.items())
        if (stem, callee) in grouped
    ]
    failures += [
        f"{tree}: new edge out of the verification core: {stem} -> {target}{_places(target, found[edge])}. "
        f"Remove it or keep that code engine-side; {BASELINE_RELATIVE} only shrinks.{_allowlist_hint(target)}"
        for edge in new
        for stem, target in [edge]
        if not any((stem, callee) in grouped and target.startswith(f"<dynamic> {callee}(") for callee in [c for _s, c in grouped])
    ]
    failures += [
        f"{tree}: {stem} -> {target} is no longer in the code. Delete this entry from {BASELINE_RELATIVE} "
        f"and lower BASELINE_CEILING in {MODULE_RELATIVE}."
        for stem, target in sorted(entries - set(found))
    ]
    return failures


def _places(target: str, labels: Iterable[str]) -> str:
    labels = sorted(labels)
    return "" if len(labels) == 1 and target.endswith(f" in {labels[0]}") else f" (in {', '.join(labels)})"


def _allowlist_hint(target: str) -> str:
    head = re.split(r"[ .(\[]", target)[0]
    if head == "builtins" or head not in sys.stdlib_module_names:
        return ""
    return (
        f" {re.sub(r'(\(\))+$', '', target.rsplit(' in ', 1)[0])} is not in STDLIB_ALLOWED. If it evaluates no code, imports nothing, returns no "
        f"module and reads no file, environment or clock, add its entry in {MODULE_RELATIVE} in a change of its own: "
        "the comparison with the default branch fails that change until it lands there, and then this one passes."
    )


def tree_differences(first: Iterable[Edge], second: Iterable[Edge], names: tuple[str, str] = TREES) -> list[str]:
    first, second = set(first), set(second)
    return [f"only in {names[0]}: {list(edge)}" for edge in sorted(first - second)] + [
        f"only in {names[1]}: {list(edge)}" for edge in sorted(second - first)
    ]


# ---------------------------------------------------------------------------------------
# Reading copies of this module
# ---------------------------------------------------------------------------------------


@dataclass
class Definitions:
    """The module-level names, definitions and imports of a copy of this module, read without running it."""

    constants: dict[str, ast.expr]
    functions: dict[str, str]
    imports: list[str]

    @classmethod
    def read(cls, source: str) -> Definitions:
        constants: dict[str, ast.expr] = {}
        functions: dict[str, str] = {}
        imports: list[str] = []
        other: list[str] = []
        for statement in _parse(source).body:
            if isinstance(statement, (ast.Assign, ast.AnnAssign)) and statement.value is not None:
                targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
                for name in (name for target in targets for name in _bound_names(target)):
                    constants[name] = statement.value
            elif isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions[statement.name] = ast.dump(statement)
            elif isinstance(statement, ast.ClassDef):
                rest = [ast.dump(node) for node in (*statement.decorator_list, *statement.bases, *statement.keywords)]
                for item in statement.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        functions[f"{statement.name}.{item.name}"] = ast.dump(item)
                    else:
                        rest.append(ast.dump(item))
                functions[f"{statement.name}.<class body>"] = "\n".join(rest)
            elif isinstance(statement, (ast.Import, ast.ImportFrom)):
                imports.append(ast.dump(statement))
            else:
                other.append(ast.dump(statement))
        functions["<module docstring or statements>"] = "\n".join(other)
        return cls(constants, functions, sorted(imports))

    def value(self, name: str) -> Any:
        """The literal value of a constant, or ``None`` when it is missing or not a literal."""

        node = self.constants.get(name)
        if node is None:
            return None
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "frozenset" and not node.keywords:
            if len(node.args) > 1:
                return None
            node = node.args[0] if node.args else ast.Set(elts=[])
            try:
                return frozenset(ast.literal_eval(node))
            except (ValueError, TypeError, SyntaxError):
                return None
        try:
            return ast.literal_eval(node)
        except (ValueError, TypeError, SyntaxError):
            return None

    def text(self, name: str) -> str:
        value = self.value(name)
        return repr(value) if value is not None else ast.unparse(self.constants[name])


def classification_failures(definitions: Definitions) -> list[str]:
    policy = definitions.value("CONSTANT_POLICY")
    if not isinstance(policy, dict):
        return ["CONSTANT_POLICY is missing or not a literal dict"]
    failures = [
        f"module constant {name} is not classified in CONSTANT_POLICY"
        for name in sorted(set(definitions.constants) - set(policy))
    ]
    failures += [f"CONSTANT_POLICY classifies {name}, which is not defined" for name in sorted(set(policy) - set(definitions.constants))]
    failures += [f"CONSTANT_POLICY gives {name} the unknown kind {kind!r}" for name, kind in sorted(policy.items()) if kind not in CONSTANT_KINDS]
    return failures


def _members(value: Any) -> set:
    return set(value.items()) if isinstance(value, dict) else set(value)


def constant_failures(kind: str, name: str, old: Definitions, new: Definitions, defined: Callable[[str, str | None], bool]) -> list[str]:
    if kind == "same":
        old_text, new_text = old.text(name), new.text(name)
        return [] if old_text == new_text else [f"{name} changed from {old_text[:100]} to {new_text[:100]}"]
    before, after = old.value(name), new.value(name)
    if before is None or after is None:
        return [f"{name} cannot be read as a literal in both copies"]
    if kind == "ceiling":
        return [f"{name} rose from {before} to {after}"] if after > before else []
    if kind == "subset":
        gained = _members(after) - _members(before)
        return [f"{name} gained {sorted(map(str, gained))}"] if gained else []
    if kind == "superset":
        lost = _members(before) - _members(after)
        return [f"{name} lost {sorted(map(str, lost))}"] if lost else []
    prefix = new.value("CORE_PREFIX") or CORE_PREFIX
    if kind == "whole":
        return [
            f"{stem} left the core while it still exists"
            for stem in sorted(set(before) - set(after))
            if not stem.startswith(prefix) and defined(stem, None)
        ]
    whole = set(new.value("WHOLE_CORE_STEMS") or ())
    failures = []
    for stem, parts in sorted(before.items()):
        if stem in whole or stem.startswith(prefix):
            continue
        kept = after.get(stem, {})
        failures += [
            f"{stem}.{member} left the core while {stem} still defines it"
            for member in sorted(set(parts.get("core", ())) - set(kept.get("core", ())))
            if defined(stem, member)
        ]
        if gained := set(kept.get("packet", ())) - set(parts.get("packet", ())):
            failures.append(f"{stem} packet names gained {sorted(gained)}")
    return failures


def _runs_code(node: ast.AST, calls: frozenset[str]) -> str | None:
    """The first part of ``node`` that runs code when it is evaluated, other than a call of one of ``calls``."""

    for inner in ast.walk(node):
        if isinstance(inner, (ast.NamedExpr, ast.Lambda, ast.Await, ast.Yield, ast.YieldFrom, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            return _text(inner)
        if isinstance(inner, ast.Call) and ast.unparse(inner.func) not in calls:
            return _text(inner)
    return None


def import_time_failures(source: str, calls: Iterable[str], initialisers: Iterable[str]) -> list[str]:
    """Code a copy of this module runs while it is imported, beyond its listed initialisers and decorators."""

    calls, initialisers = frozenset(calls), frozenset(initialisers)
    tree = _parse(source)
    failures: list[str] = []

    def refuse(where: str, node: ast.AST, allowed: frozenset[str]) -> None:
        if (code := _runs_code(node, allowed)) is not None:
            failures.append(f"{where} runs code at import: {code}")

    def decorated(where: str, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> None:
        for decorator in node.decorator_list:
            target = decorator.func if isinstance(decorator, ast.Call) else decorator
            if ast.unparse(target) not in calls:
                failures.append(f"a decorator of {where} runs code at import: {_text(decorator)}")
            elif isinstance(decorator, ast.Call):
                for argument in (*decorator.args, *(item.value for item in decorator.keywords)):
                    refuse(f"a decorator of {where}", argument, frozenset())

    def function(where: str, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        decorated(where, node)
        for default in (*node.args.defaults, *(d for d in node.args.kw_defaults if d is not None)):
            refuse(f"a default of {where}", default, frozenset())

    main_block = ast.dump(ast.parse(_MAIN_BLOCK).body[0])
    for index, statement in enumerate(tree.body):
        if index == 0 and isinstance(statement, ast.Expr) and isinstance(_literal(statement.value), str):
            continue
        if isinstance(statement, (ast.Import, ast.ImportFrom)):
            continue
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
            function(statement.name, statement)
        elif isinstance(statement, ast.ClassDef):
            decorated(statement.name, statement)
            for base in (*statement.bases, *(item.value for item in statement.keywords)):
                refuse(f"a base of {statement.name}", base, frozenset())
            for item in statement.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    function(f"{statement.name}.{item.name}", item)
                elif isinstance(item, (ast.Assign, ast.AnnAssign)):
                    if item.value is not None:
                        refuse(f"{statement.name} body", item.value, calls)
                elif not (isinstance(item, ast.Pass) or (isinstance(item, ast.Expr) and _literal(item.value) is not None)):
                    failures.append(f"{statement.name} body line {item.lineno} runs code at import: {_text(item)}")
        elif isinstance(statement, (ast.Assign, ast.AnnAssign)) and all(
            isinstance(target, ast.Name) for target in (statement.targets if isinstance(statement, ast.Assign) else [statement.target])
        ):
            names = [t.id for t in (statement.targets if isinstance(statement, ast.Assign) else [statement.target])]
            if statement.value is not None:
                refuse(", ".join(names), statement.value, calls if set(names) <= initialisers else frozenset())
        elif ast.dump(statement) != main_block:
            failures.append(f"the module-level statement at line {statement.lineno} runs code at import: {_text(statement)}")
    if not any(isinstance(s, ast.ImportFrom) and s.module == "__future__" and any(a.name == "annotations" for a in s.names) for s in tree.body):
        failures.append("annotations are evaluated at import: the module lacks `from __future__ import annotations`")
    return failures


@dataclass(frozen=True)
class Snapshot:
    """One copy of this module, its baseline and the script trees beside it."""

    source: str
    baseline: str | None
    trees: Mapping[str, Tree]


def core_definition_failures(
    reference: Snapshot, branch: Snapshot, before: Membership, after: Membership, trees: Iterable[str]
) -> list[str]:
    """Definitions that are core at the reference and are now defined outside the core somewhere else."""

    failures = []
    for tree in trees:
        old = TreeAnalysis(reference.trees[tree], before)
        new = TreeAnalysis(branch.trees[tree], after)
        missing = sorted(entry for entry in old.core_definitions() if not new.defines_core(*entry))
        if not missing:
            continue
        for stem, name in missing:
            movers = sorted(
                other
                for other in new.python
                if name in new.top_names(other) and not new.defines_core(other, name)
                and (name not in old.top_names(other) or old.definition(other, name) != new.definition(other, name))
            )
            if movers:
                failures.append(f"{tree}: {stem}.{name} is core at the reference and is now defined outside the core in {movers}")
    return failures


def comparison_report(reference: Snapshot, branch: Snapshot) -> tuple[list[str], list[str]]:
    """Failures where the branch loosened anything since the reference's copy, and changes to review.

    The policy is read from the reference's copy; the analyser is the one running this function, which
    in the manual command is the reference's copy too.
    """

    old, new = Definitions.read(reference.source), Definitions.read(branch.source)
    notes: list[str] = []
    failures = import_time_failures(
        branch.source, old.value("IMPORT_TIME_CALLS") or IMPORT_TIME_CALLS, old.value("CALL_INITIALISERS") or CALL_INITIALISERS
    )
    failures += classification_failures(new)
    old_policy = old.value("CONSTANT_POLICY")
    if not isinstance(old_policy, dict):
        failures.append("the reference's copy has no readable CONSTANT_POLICY to compare with")
        old_policy = {}
    new_policy = new.value("CONSTANT_POLICY") or {}
    trees = old.value("TREES") or TREES
    whole, split = new.value("WHOLE_CORE_STEMS"), new.value("SPLIT_STEMS")
    if not isinstance(whole, tuple) or not isinstance(split, dict):
        return [*failures, "the branch's WHOLE_CORE_STEMS or SPLIT_STEMS cannot be read as literals"], notes
    membership = membership_from(whole, split)
    analyses = {tree: TreeAnalysis(branch.trees[tree], membership) for tree in trees}

    def defined(stem: str, name: str | None) -> bool:
        return any(stem in a.python and (name is None or name in a.top_names(stem)) for a in analyses.values())

    for name, kind in sorted(old_policy.items()):
        if kind == "free":
            if name in new.constants and name in old.constants and ast.dump(old.constants[name]) != ast.dump(new.constants[name]):
                notes.append(f"free constant {name} changed")
            continue
        if name not in new.constants:
            failures.append(f"{name} ({kind}) was removed")
        elif new_policy.get(name) != kind:
            failures.append(f"{name} was classified {kind!r} and is now {new_policy.get(name)!r}")
        else:
            failures += constant_failures(kind, name, old, new, defined)
    notes += [f"new constant {name} ({new_policy[name]})" for name in sorted(set(new_policy) - set(old_policy))]
    unguarded = set(old.value("UNGUARDED_DEFINITIONS") or ())
    changed = []
    for name in sorted(set(old.functions) | set(new.functions)):
        if old.functions.get(name) != new.functions.get(name):
            state = "added" if name not in old.functions else "removed" if name not in new.functions else "changed"
            if name in unguarded:
                notes.append(f"unguarded definition {name} {state} since the reference")
            else:
                changed.append(f"{name} ({state})")
    if old.imports != new.imports:
        changed.append("module imports (changed)")
    if changed:
        failures.append(
            f"the guard's own code changed since the reference: {', '.join(changed)}. This fails by design: its reviewer "
            "accepts it explicitly, and it lands before any baseline or script change that relies on it"
        )
    try:
        old_entries = parse_baseline(reference.baseline or "", old.value("BASIS_COMMIT"), old.value("BASELINE_FORMAT_VERSION"))
    except BaselineInvalid as error:
        failures.append(f"the reference's baseline cannot be read the way its own module describes it: {error}")
        old_entries = ()
    try:
        new_entries = parse_baseline(branch.baseline or "", new.value("BASIS_COMMIT"), new.value("BASELINE_FORMAT_VERSION"))
    except BaselineInvalid as error:
        failures.append(f"the branch's baseline cannot be read the way its module describes it: {error}")
        return failures, notes
    if gained := sorted(set(new_entries) - set(old_entries)):
        failures.append(f"the baseline gained entries: {[list(entry) for entry in gained]}")
    found = {tree: analysis.edges() for tree, analysis in analyses.items()}
    for tree in trees:
        failures += ratchet_failures(found[tree], new_entries, tree)
        failures += [f"core members no longer defined: {gap}" for gap in membership_gaps(analyses[tree], whole, split)]
    if len(trees) == 2:
        failures += tree_differences(found[trees[0]], found[trees[1]], tuple(trees))
    old_whole, old_split = old.value("WHOLE_CORE_STEMS"), old.value("SPLIT_STEMS")
    if isinstance(old_whole, tuple) and isinstance(old_split, dict):
        failures += core_definition_failures(reference, branch, membership_from(old_whole, old_split), membership, trees)
    else:
        failures.append("the reference's WHOLE_CORE_STEMS or SPLIT_STEMS cannot be read as literals")
    return failures, notes


# ---------------------------------------------------------------------------------------
# History: the basis commit and the default branch
# ---------------------------------------------------------------------------------------


class HistoryUnavailable(RuntimeError):
    """What a history check needs is not in this checkout."""


def _git_in(repo: Path, *args: str, stdin: bytes | None = None) -> bytes | None:
    """Run git without the user's global or system configuration, hooks or templates."""

    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    environment.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
    command = ["git", "-c", f"core.hooksPath={os.devnull}", *args]
    if args[:1] == ("init",):
        command.append("--template=")
    try:
        completed = subprocess.run(
            command, cwd=repo, input=stdin, capture_output=True, timeout=60, check=False, env=environment
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return completed.stdout if completed.returncode == 0 else None


def require_repository(repo: Path) -> None:
    """History checks run only where ``repo`` is itself the top of a git checkout."""

    top = _git_in(repo, "rev-parse", "--show-toplevel")
    if top is None:
        raise HistoryUnavailable(f"{repo} is not inside a git checkout")
    found = Path(top.decode("utf-8").strip()).resolve()
    if found != repo.resolve():
        raise HistoryUnavailable(f"the git checkout here is {found}, not {repo.resolve()}")


def git_blobs(repo: Path, commit: str, paths: list[str]) -> dict[str, str | None]:
    if not paths:
        return {}
    output = _git_in(repo, "cat-file", "--batch", stdin="".join(f"{commit}:{path}\n" for path in paths).encode("utf-8"))
    if output is None:
        raise HistoryUnavailable(f"git cat-file failed at {commit}")
    blobs: dict[str, str | None] = {}
    offset = 0
    for path in paths:
        header_end = output.index(b"\n", offset)
        header = output[offset:header_end].split()
        if header[-1] == b"missing":
            blobs[path], offset = None, header_end + 1
            continue
        size = int(header[2])
        blobs[path] = _decoded(output[header_end + 1 : header_end + 1 + size])
        offset = header_end + 1 + size + 1
    return blobs


def git_trees(repo: Path, commit: str, relatives: Iterable[str], extra: Iterable[str] = ()) -> tuple[dict[str, Tree], dict[str, str | None]]:
    """The script trees at ``commit``, and the blobs of the ``extra`` paths, read with one ``cat-file``."""

    listings = {}
    for relative in relatives:
        listing = _git_in(repo, "ls-tree", "--name-only", f"{commit}:{relative}")
        if listing is None:
            raise HistoryUnavailable(f"{relative} is not a tree at {commit[:12]}")
        listings[relative] = frozenset(listing.decode("utf-8").splitlines())
    paths = [f"{relative}/{name}" for relative, entries in listings.items() for name in sorted(entries) if name.endswith(".py")]
    blobs = git_blobs(repo, commit, [*extra, *paths])

    def reader(relative: str) -> Callable[[str], str]:
        return lambda stem: blobs.get(f"{relative}/{stem}.py") or ""

    return {relative: Tree(entries, reader(relative)) for relative, entries in listings.items()}, blobs


def basis_failures(repo: Path, source: str, baseline_text: str) -> list[str]:
    """Baseline entries that are not edges of the basis commit's tree. Needs the basis in history."""

    require_repository(repo)
    definitions = Definitions.read(source)
    basis = definitions.value("BASIS_COMMIT")
    if not isinstance(basis, str) or _git_in(repo, "cat-file", "-e", f"{basis}^{{commit}}") is None:
        raise HistoryUnavailable(f"basis {basis!r} is not in this checkout's history (a shallow clone has none)")
    entries = parse_baseline(baseline_text, basis, definitions.value("BASELINE_FORMAT_VERSION"))
    membership = membership_from(definitions.value("WHOLE_CORE_STEMS") or (), definitions.value("SPLIT_STEMS") or {})
    trees = definitions.value("TREES") or TREES
    edges = TreeAnalysis(git_trees(repo, basis, trees[:1])[0][trees[0]], membership).edges()
    return [f"{list(entry)} is not an edge of the basis tree {basis[:12]}" for entry in entries if entry not in edges]


def reference_commit(repo: Path, ref: str) -> str:
    """The commit a remote-tracking reference names. Anything else proves nothing about the branch."""

    together = _git_in(repo, "rev-parse", "--show-toplevel", f"{ref}^{{commit}}", "--symbolic-full-name", ref)
    lines = together.decode("utf-8").split("\n") if together is not None else []
    if len(lines) >= 3 and Path(lines[0]).resolve() == repo.resolve() and lines[2].startswith("refs/remotes/"):
        return lines[1].strip()
    require_repository(repo)
    full = _git_in(repo, "rev-parse", "--symbolic-full-name", ref)
    if full is None:
        raise HistoryUnavailable(f"{ref} does not resolve in this checkout")
    full_name = full.decode("utf-8").strip()
    if not full_name.startswith("refs/remotes/"):
        raise HistoryUnavailable(f"{ref} is {full_name or 'a commit'}, not a remote-tracking reference")
    commit = _git_in(repo, "rev-parse", "--verify", f"{ref}^{{commit}}")
    if commit is None:
        raise HistoryUnavailable(f"{ref} does not name a commit")
    return commit.decode("ascii").strip()


def reference_module(repo: Path, ref: str) -> types.ModuleType:
    """The reference's copy of this module, run as a module object of its own; the branch's copy is never imported."""

    commit = reference_commit(repo, ref)
    source = git_blobs(repo, commit, [MODULE_RELATIVE])[MODULE_RELATIVE]
    if source is None:
        raise HistoryUnavailable(f"{ref} has no {MODULE_RELATIVE}")
    name = f"_core_layering_reference_{hashlib.sha256(source.encode('utf-8')).hexdigest()[:12]}"
    module = types.ModuleType(name)
    module.__file__ = str(repo / MODULE_RELATIVE)
    sys.modules[name] = module  # dataclasses look their module up while the class is built
    exec(compile(_raw(source), f"{ref}:{MODULE_RELATIVE}", "exec"), module.__dict__)  # noqa: S102 -- the reviewed reference copy
    return module


def verify(repo: Path, ref: str) -> tuple[list[str], list[str]]:
    """Judge the branch checked out at ``repo`` with this copy's analyser and policy (see the module docstring)."""

    commit = reference_commit(repo, ref)
    trees, blobs = git_trees(repo, commit, TREES, [MODULE_RELATIVE, BASELINE_RELATIVE])
    if blobs[MODULE_RELATIVE] is None:
        raise HistoryUnavailable(f"{ref} has no {MODULE_RELATIVE}")
    reference = Snapshot(blobs[MODULE_RELATIVE], blobs[BASELINE_RELATIVE], trees)
    branch = Snapshot(
        _decoded((repo / MODULE_RELATIVE).read_bytes()),
        (repo / BASELINE_RELATIVE).read_text(encoding="utf-8"),
        {tree: directory_tree(repo / tree) for tree in TREES},
    )
    try:
        failures = basis_failures(repo, branch.source, branch.baseline or "")
    except BaselineInvalid as error:
        failures = [f"the branch's baseline cannot be read: {error}"]
    more, notes = comparison_report(reference, branch)
    more += configuration_differences(pytest_configuration(repo), PYTEST_CONFIGURATION)
    merge_base = _git_in(repo, "merge-base", "HEAD", commit)
    if merge_base is not None and merge_base.decode("ascii").strip() != commit:
        notes.append(f"the branch does not contain {ref}; merge it first if a failure names something {ref} already changed")
    return failures + more, notes


def _checkout_root() -> Path:
    if (REPO_ROOT / MODULE_RELATIVE).is_file():
        return REPO_ROOT
    top = _git_in(Path.cwd(), "rev-parse", "--show-toplevel")  # run from standard input, as the docstring shows
    return Path(top.decode("utf-8").strip()) if top else Path.cwd()


def main(argv: list[str] | None = None, repo: Path | None = None) -> int:
    """The reviewer's check with history. It fails, never skips, when something it needs is missing."""

    parser = argparse.ArgumentParser(
        prog="python -m tests.test_core_layering",
        description="Judge the branch's core layering guard, baseline and scripts with the default branch's copy of the guard.",
    )
    parser.add_argument("--verify-against", required=True, metavar="REF", help="a remote-tracking ref, e.g. origin/main")
    arguments = parser.parse_args(argv)
    repo = repo or _checkout_root()
    try:
        reference = reference_module(repo, arguments.verify_against)
        judge = getattr(reference, "verify", None)
        if callable(judge):
            failures, notes = judge(repo, arguments.verify_against)
        else:
            failures, notes = verify(repo, arguments.verify_against)
            failures.insert(0, f"{arguments.verify_against}'s copy of {MODULE_RELATIVE} has no verify(); this run used "
                               "the branch's own copy, which cannot vouch for itself")
    except (HistoryUnavailable, BaselineInvalid, OSError, SyntaxError) as error:
        print(f"cannot verify: {error}", file=sys.stderr)
        return 1
    for note in notes:
        print(f"needs review: {note}")
    for failure in failures:
        print(f"FAIL: {failure}", file=sys.stderr)
    print(f"{len(failures)} failure(s), {len(notes)} change(s) to review")
    return 1 if failures else 0


# ---------------------------------------------------------------------------------------
# Nothing here writes outside a test's own tmp_path, and no configuration reaches it
# ---------------------------------------------------------------------------------------

_WRITE_METHODS = frozenset({"chmod", "mkdir", "rmdir", "touch", "truncate", "unlink", "write_bytes", "write_text"})
_WRITE_METHODS_TO = frozenset({"hardlink_to", "rename", "symlink_to"})
_WRITE_FUNCTIONS = ("os.", "shutil.", "subprocess.", "tempfile.", "yaml.")


def _mentions(node: ast.AST, names: set[str]) -> bool:
    return any(isinstance(inner, ast.Name) and inner.id in names for inner in ast.walk(node))


def _taint(function: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    """Names every binding of which derives from ``tmp_path``. One binding from anything else clears a name."""

    bindings: dict[str, list[ast.AST]] = {}
    for node in ast.walk(function):
        pairs: list[tuple[ast.AST, ast.AST]] = []
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)) and node.value is not None:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            pairs = [(target, node.value) for target in targets]
        elif isinstance(node, (ast.For, ast.AsyncFor, ast.comprehension)):
            pairs = [(node.target, node.iter)]
        elif isinstance(node, ast.withitem) and node.optional_vars is not None:
            pairs = [(node.optional_vars, node.context_expr)]
        elif isinstance(node, ast.NamedExpr):
            pairs = [(node.target, node.value)]
        for target, value in pairs:
            for name in _bound_names(target):
                bindings.setdefault(name, []).append(value)
    parameters = _parameters(function)[1] - {"tmp_path"}
    tainted = {"tmp_path"}
    changed = True
    while changed:
        changed = False
        for name, values in bindings.items():
            if name not in tainted and name not in parameters and all(_mentions(value, tainted) for value in values):
                tainted.add(name)
                changed = True
    return tainted


def _write_targets(node: ast.AST) -> list[ast.expr] | None:
    """What a call writes to, or None when it writes nothing. An empty list means: anything."""

    if not isinstance(node, ast.Call):
        return None
    func = node.func
    if isinstance(func, ast.Name) and func.id == "open":
        mode = node.args[1] if len(node.args) > 1 else next((k.value for k in node.keywords if k.arg == "mode"), None)
        text = _literal(mode)
        return None if mode is None or (text is not None and not set(text) & set("wax+")) else node.args[:1]
    if isinstance(func, ast.Name) and func.id == "_git_in":
        if any(_literal(arg) == "-C" or any(word in ast.unparse(arg) for word in ("--git-dir", "--work-tree", "core.worktree"))
               for arg in node.args):
            return []
        command = _literal(node.args[1]) if len(node.args) > 1 else None
        return None if command in READ_ONLY_GIT else list(node.args)
    if isinstance(func, ast.Name) and func.id == "getattr" and len(node.args) > 1:
        method = _literal(node.args[1])
        return [node.args[0]] if method in _WRITE_METHODS | _WRITE_METHODS_TO | {"replace", "open"} else None
    if not isinstance(func, ast.Attribute):
        return None
    dotted = ast.unparse(func)
    if dotted.startswith(("shutil.copy", "shutil.move")):
        return node.args[1:2] or [node]
    if dotted == "json.dump" or (
        dotted.startswith(_WRITE_FUNCTIONS) and not dotted.startswith(("os.environ", "os.path.", "os.fspath", "os.sep", "os.devnull"))
    ):
        return list(node.args)
    if func.attr == "open":
        mode = node.args[0] if node.args else next((k.value for k in node.keywords if k.arg == "mode"), None)
        text = _literal(mode)
        return None if mode is None or (text is not None and not set(text) & set("wax+")) else [func.value]
    if func.attr in _WRITE_METHODS:
        return [func.value]
    if func.attr in _WRITE_METHODS_TO:
        return [func.value, *node.args[:1]]
    if func.attr == "replace" and len(node.args) == 1:  # Path.replace(target); str.replace takes two
        return [func.value, node.args[0]]
    return None


def writer_findings(tree: ast.Module) -> list[str]:
    """Writes outside a ``tmp_path`` test, or to something not derived from its ``tmp_path`` alone.

    A target must mention a name every binding of which derives from ``tmp_path``, and may not mention
    ``REPO_ROOT``, ``BASELINE_PATH`` or ``__file__`` (``tmp_path / BASELINE_PATH`` is the real file).
    A ``_git_in`` that writes must run in such a directory and may not redirect git with ``-C`` or
    ``--git-dir``. Blind spots: writes through a helper defined elsewhere, or through an object
    obtained from a call that hides a real path.
    """

    findings = []
    forbidden = {"REPO_ROOT", "BASELINE_PATH", "__file__"}
    for statement in tree.body:
        tainted: set[str] = set()
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if statement.name == "_git_in":
                continue  # the one subprocess call; every call of it is judged here instead
            if "tmp_path" in _parameters(statement)[1]:
                tainted = _taint(statement)
        for node in ast.walk(statement):
            targets = _write_targets(node)
            if targets is None:
                continue
            if isinstance(node.func, ast.Name) and node.func.id == "_git_in" and targets:
                targets = targets[:1] if not any(_mentions(t, forbidden) for t in targets) else targets
            if not targets or not all(_mentions(t, tainted) and not _mentions(t, forbidden) for t in targets):
                findings.append(f"line {node.lineno}: {_text(node)}")
    return findings


def pytest_configuration(root: Path) -> dict[str, Any]:
    """What could change how pytest collects or reports this module: conftest bindings and pytest sections.

    Each ``conftest.py`` (at the root and under ``tests``) maps to the sorted names it binds at module
    level; each pytest section of ``pyproject.toml``, ``pytest.ini``, ``.pytest.ini``, ``tox.ini`` or
    ``setup.cfg`` maps to its contents. Changing the body of a fixture or hook that already exists is
    not seen here; the manual comparison does not depend on pytest at all.
    """

    found: dict[str, Any] = {}
    for path in sorted({root / "conftest.py", *(root / "tests").rglob("conftest.py")}):
        if path.is_file():
            names: set[str] = set()
            for statement in _parse(_decoded(path.read_bytes())).body:
                if isinstance(statement, (ast.Import, ast.ImportFrom)):
                    names |= {alias.asname or alias.name for alias in statement.names}
                elif isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    names.add(statement.name)
                else:
                    names |= set(_statement_names(statement)) | {
                        node.id for node in ast.walk(statement) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)
                    }
            found[path.relative_to(root).as_posix()] = tuple(sorted(names))
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        section = tomllib.loads(pyproject.read_text(encoding="utf-8")).get("tool", {}).get("pytest")
        if section is not None:
            found["pyproject.toml [tool.pytest]"] = json.dumps(section, sort_keys=True)
    for name, section in (("pytest.ini", "pytest"), (".pytest.ini", "pytest"), ("tox.ini", "pytest"), ("setup.cfg", "tool:pytest")):
        path = root / name
        if not path.is_file():
            continue
        parser = configparser.ConfigParser(interpolation=None)
        parser.read_string(path.read_text(encoding="utf-8"))
        if parser.has_section(section) or name.endswith("pytest.ini"):  # a pytest.ini is pytest's file even when empty
            found[f"{name} [{section}]"] = json.dumps(dict(parser.items(section)) if parser.has_section(section) else {}, sort_keys=True)
    return found


def configuration_differences(found: Mapping[str, Any], expected: Mapping[str, Any]) -> list[str]:
    return [
        f"pytest configuration {key} is {found.get(key)!r}, not {expected.get(key)!r} as PYTEST_CONFIGURATION records"
        for key in sorted(set(found) | set(expected))
        if found.get(key) != expected.get(key)
    ]


# ---------------------------------------------------------------------------------------
# The guard on the real trees
# ---------------------------------------------------------------------------------------


@functools.cache
def baseline_entries() -> tuple[Edge, ...]:
    return parse_baseline(BASELINE_PATH.read_text(encoding="utf-8"))


@functools.cache
def own_source() -> str:
    return _decoded(Path(__file__).read_bytes())


def test_baseline_file_is_in_its_one_layout():
    assert baseline_entries() == parse_baseline(render_baseline(baseline_entries()))


def test_baseline_stays_within_the_frozen_reference():
    assert BASELINE_CEILING <= len(FROZEN_ENTRY_DIGESTS)
    assert frozen_reference_failures(baseline_entries(), BASELINE_CEILING, FROZEN_ENTRY_DIGESTS) == []


@pytest.mark.parametrize("tree", TREES)
def test_core_imports_match_the_baseline(tree):
    failures = ratchet_failures(tree_edges(tree), baseline_entries(), tree)
    assert not failures, "\n".join(failures)


def test_both_trees_have_the_same_core_imports():
    assert TREES[0] != TREES[1]
    differences = tree_differences(tree_edges(TREES[0]), tree_edges(TREES[1]))
    assert not differences, "\n".join(differences)


@pytest.mark.parametrize("tree", TREES)
def test_membership_names_exist(tree):
    gaps = membership_gaps(tree_analysis(tree), WHOLE_CORE_STEMS, SPLIT_STEMS)
    assert not gaps, (
        f"core members no longer defined: {gaps}. A name that moved to a {CORE_PREFIX}* stem leaves "
        "SPLIT_STEMS; a stem that is gone leaves its list."
    )


def test_membership_is_consistent():
    assert not set(WHOLE_CORE_STEMS) & set(SPLIT_STEMS)
    assert not any(stem.startswith(CORE_PREFIX) for stem in SPLIT_STEMS)
    for stem, parts in SPLIT_STEMS.items():
        assert set(parts) == {"core", "engine", "packet"}, stem
        assert not set(parts["core"]) & set(parts["engine"]), stem
        assert set(parts["packet"]) <= set(parts["core"]), stem


def test_membership_matches_its_pin():
    """Taking a stem or name out of the core needs this pin changed too: a second, visible edit."""

    assert membership_pin(WHOLE_CORE_STEMS, SPLIT_STEMS) == (CORE_MEMBER_COUNT, MEMBERSHIP_DIGEST)


def test_every_vectored_stem_is_placed():
    vectored = {path.name.removesuffix(".cases.py") for path in (REPO_ROOT / "tests/fixtures/core-conformance").glob("*.cases.py")}
    assert vectored, "no conformance vectors found"
    assert not vectored - set(WHOLE_CORE_STEMS) - set(SPLIT_STEMS) - set(ENGINE_SIDE_VECTORED_STEMS)


def test_the_paths_name_this_module_and_its_baseline():
    """The history checks find the default branch's copies by these paths; they must be the real ones."""

    assert Path(__file__).resolve() == (REPO_ROOT / MODULE_RELATIVE).resolve()
    assert BASELINE_PATH.is_file() and SOURCE_TREE == TREES[0]


def test_every_module_constant_is_classified():
    assert classification_failures(Definitions.read(own_source())) == []


def test_this_module_runs_only_listed_code_at_import():
    assert import_time_failures(own_source(), IMPORT_TIME_CALLS, CALL_INITIALISERS) == []


def test_every_guarded_definition_exists():
    assert set(UNGUARDED_DEFINITIONS) <= set(Definitions.read(own_source()).functions)


def test_no_pytest_configuration_reaches_this_module():
    assert configuration_differences(pytest_configuration(REPO_ROOT), PYTEST_CONFIGURATION) == []


def _history(check: Callable[[], Any]) -> Any:
    try:
        return check()
    except HistoryUnavailable as reason:
        pytest.skip(f"{reason}; run the manual comparison in the module docstring with history")


def test_baseline_entries_are_edges_of_the_basis_tree():
    failures = _history(lambda: basis_failures(REPO_ROOT, own_source(), BASELINE_PATH.read_text(encoding="utf-8")))
    assert not failures, "\n".join(failures)


def test_nothing_loosened_since_the_default_branch():
    """With this module unchanged, what the comparison adds to the tests above: the baseline and core definitions."""

    def check() -> list[str]:
        commit = reference_commit(REPO_ROOT, DEFAULT_REF)
        trees, blobs = git_trees(REPO_ROOT, commit, TREES, [MODULE_RELATIVE, BASELINE_RELATIVE])
        if blobs[MODULE_RELATIVE] != own_source():
            raise HistoryUnavailable(f"this module differs from {DEFAULT_REF}'s copy, so only its reviewer can judge it")
        reference = Snapshot(blobs[MODULE_RELATIVE], blobs[BASELINE_RELATIVE], trees)
        branch = Snapshot(own_source(), BASELINE_PATH.read_text(encoding="utf-8"), {tree: directory_tree(REPO_ROOT / tree) for tree in TREES})
        gained = sorted(set(baseline_entries()) - set(parse_baseline(reference.baseline or "")))
        failures = [f"the baseline gained entries: {[list(entry) for entry in gained]}"] if gained else []
        return failures + core_definition_failures(reference, branch, MEMBERSHIP, MEMBERSHIP, TREES)

    failures = _history(check)
    assert not failures, "\n".join(failures)


def test_nothing_writes_the_baseline():
    """Nothing here writes outside a test's tmp_path, and no other module names the baseline."""

    own = Path(__file__).resolve()
    assert writer_findings(ast.parse(own_source())) == []
    needle = Path(BASELINE_RELATIVE).parent.name
    roots = [REPO_ROOT / "tests", REPO_ROOT / "tools", REPO_ROOT / "src"]
    others = sorted(
        path.relative_to(REPO_ROOT).as_posix()
        for root in roots
        for path in (root.glob("*.py") if root.name == "tests" else root.rglob("*.py"))
        if path.resolve() != own and needle in path.read_text(encoding="utf-8")
    )
    assert others == []


# ---------------------------------------------------------------------------------------
# Self-tests: each mechanism goes red on a synthetic tree, and stays green without the change
# ---------------------------------------------------------------------------------------

LOADER_SOURCE = "def load_workspace_module(script_dir, stem, *, cache=None):\n    return None\n"
LOADER_IMPORT = "from pathlib import PurePosixPath as Path\nfrom _workspace_module_loader import load_workspace_module\n"
LOADER_EDGE = "_workspace_module_loader.load_workspace_module"


def synthetic(split=None, **extra) -> Membership:
    return membership_from(["_core_a", "_core_b"], split or {}, **extra)


def edges_of(sources: Mapping[str, str], membership: Membership | None = None) -> set[Edge]:
    tree = {"_workspace_module_loader": LOADER_SOURCE, "_engine": "X = 1\n", **sources}
    return set(analyse_sources(tree, membership or synthetic()))


def targets_of(source: str, stem: str = "_core_a", **others: str) -> set[str]:
    return {target for owner, target in edges_of({stem: source, **others}) if owner == stem}


def test_self_sibling_imports_are_edges():
    assert targets_of("import json\n") == set()
    assert targets_of("from _engine import X\n") == {"_engine.X"}
    assert targets_of("import _engine\n") == {"_engine"}
    assert targets_of("import _engine\ndef f():\n    return _engine.X\n") == {"_engine", "_engine.X"}


def test_self_imports_at_any_depth_are_seen():
    assert targets_of("def outer():\n    def inner():\n        return 1\n    return inner\n") == set()
    nested = "def outer():\n    def inner():\n        import _engine\n        return _engine.X\n    return inner\n"
    assert targets_of(nested) == {"_engine", "_engine.X"}
    assert targets_of("class K:\n    def m(self):\n        from _engine import X\n        return X\n") == {"_engine.X"}


def test_self_module_level_statements_of_a_whole_stem_are_scanned():
    cases = {
        "if __import__('_engine'):\n    pass\n": {"builtins.__import__('_engine') in <module>", "_engine"},
        "(_m := __import__('_engine'))\n": {"builtins.__import__('_engine') in <module>", "_engine"},
        "match 0:\n    case _:\n        import _engine\n": {"_engine"},
        "match __import__('_engine'):\n    case _:\n        pass\n": {"builtins.__import__('_engine') in <module>", "_engine"},
        "for _ in __import__('_engine').X:\n    pass\n": {"builtins.__import__('_engine').X in <module>", "_engine.X"},
        "try:\n    pass\nexcept __import__('_engine').X:\n    pass\n": {"builtins.__import__('_engine').X in <module>", "_engine.X"},
    }
    for source, expected in cases.items():
        assert targets_of(source) == expected, source
    assert targets_of("if True:\n    pass\nmatch 0:\n    case _:\n        pass\n") == set()
    assert targets_of("if __name__ == '__main__':\n    import _engine\n") == {"_engine"}


COMPOUND_WRAPPERS = (
    "if True:\n{body}",
    "while False:\n{body}",
    "for _ in ():\n{body}",
    "with ():\n{body}",
    "try:\n{body}except ImportError:\n    pass\n",
    "try:\n    pass\nexcept ImportError:\n{body}",
    "try:\n    pass\nexcept ImportError:\n    pass\nelse:\n{body}",
    "try:\n    pass\nfinally:\n{body}",
    "if False:\n    pass\nelse:\n{body}",
    "match 0:\n  case _:\n{body}",
)


@pytest.mark.parametrize("wrapper", COMPOUND_WRAPPERS)
def test_self_definitions_inside_module_level_compound_statements_are_core_names(wrapper):
    membership = synthetic(split={"_mixed": {"core": ("pure",), "engine": (), "packet": ()}})
    body = "    def pure():\n        import _engine\n        return 1\n"
    assert edges_of({"_mixed": wrapper.format(body=body)}, membership) == {("_mixed", "_engine")}
    elsewhere = "    def other():\n        import _engine\n        return 1\n"
    assert edges_of({"_mixed": wrapper.format(body=elsewhere) + "def pure():\n    return 1\n"}, membership) == set()


def test_self_refactoring_inside_the_core_changes_nothing():
    before = targets_of("from _engine import X\ndef f():\n    return X\n")
    assert before == targets_of("def f():\n    from _engine import X\n    return X\n") == {"_engine.X"}
    membership = synthetic(split={"_mixed": {"core": ("qualify",), "engine": (), "packet": ()}})
    whole = "from _engine import X\ndef qualify(record):\n    return X + record\n"
    extracted = "from _engine import X\ndef _observed(record):\n    return X + record\ndef qualify(record):\n    return _observed(record)\n"
    assert edges_of({"_mixed": whole}, membership) == edges_of({"_mixed": extracted}, membership) == {("_mixed", "_engine.X")}


def test_self_dynamic_loads_resolve_or_fail():
    head = "import importlib\ndef f(name):\n    return "
    imported = {"importlib in <module>", "importlib.import_module() in f"}
    assert targets_of(head + "importlib.import_module('json')\n") == imported
    assert targets_of(head + "importlib.import_module('_engine')\n") == imported | {"_engine"}
    assert targets_of(head + "importlib.import_module(name)\n") == imported | {"<dynamic> importlib.import_module(name) in f"}
    assert targets_of(head + "importlib.__import__('_engine')\n") == {
        "importlib in <module>", "importlib.__import__() in f", "attribute __import__", "_engine"
    }
    aliased = "from importlib import import_module as im\ndef f():\n    return im(name='_engine')\n"
    assert targets_of(aliased) == {"importlib.import_module in <module>", "importlib.import_module() in f", "_engine"}
    assert targets_of("def f():\n    return __import__('_engine')\n") == {"builtins.__import__() in f", "_engine"}
    assert targets_of("import runpy\ndef f():\n    return runpy.run_module('_engine')\n") == {"runpy in <module>", "runpy.run_module() in f", "_engine"}
    modules = "import sys\ndef f(k):\n    return sys.modules[k], sys.modules.pop('_engine'), sys.modules.setdefault('_other', 1)\n"
    assert targets_of(modules) == {
        "sys in <module>", "sys.modules in f", "sys.modules.pop() in f", "sys.modules.setdefault() in f",
        "<dynamic> sys.modules[k] in f", "_engine", "_other",
    }


def test_self_dynamic_loads_are_keyed_by_the_name_they_are_in():
    one = LOADER_IMPORT + "def f(s):\n    return load_workspace_module(Path('.'), s)\n"
    two = one + "def g():\n    stem = '_engine'\n    return load_workspace_module(Path('.'), stem)\n"
    assert targets_of(two) - targets_of(one) == {"<dynamic> _workspace_module_loader.load_workspace_module(stem) in g"}
    assert targets_of("import sys\nX = sys.modules[__name__]\n") == {"sys in <module>", "sys.modules in X", "<dynamic> sys.modules[__name__] in X"}


def test_self_standard_library_edges_name_the_whole_chain_and_where_it_is():
    setup = "import os\nimport sys\nif os.name == 'nt':\n    sys.path.insert(0, '.')\n"
    assert targets_of(setup) == {"os in <module>", "sys in <module>", "os.name in <module>", "sys.path.insert(0, '.') in <module>"}
    second = setup + "sys.path.insert(0, '/anywhere')\n"
    assert targets_of(second) - targets_of(setup) == {"sys.path.insert(0, '/anywhere') in <module>"}
    inside = setup + "def f(k):\n    return os.name, os.environ.get(k), os.system(k), sys.stdin.read(), sys.exit()\n"
    assert targets_of(inside) - targets_of(setup) == {
        "os.name in f", "os.environ.get() in f", "os.system() in f", "sys.stdin.read() in f", "sys.exit() in f"
    }
    path = "from pathlib import Path\nD = Path(__file__).resolve().parent\ndef f(x):\n    return Path(x).read_text(), Path(x).write_text('')\n"
    assert targets_of(path) == {
        "pathlib.Path in <module>", "pathlib.Path(__file__).resolve().parent in D", "attribute read_text", "attribute write_text",
        "pathlib.Path().read_text() in f", "pathlib.Path().write_text() in f",
    }


def test_self_workspace_loader_calls_resolve_or_fail():
    assert targets_of(LOADER_IMPORT) == {LOADER_EDGE}
    literal = LOADER_IMPORT + "def f():\n    return load_workspace_module(Path('.'), '_engine')\n"
    assert targets_of(literal) == {LOADER_EDGE, "_engine"}
    keyword = LOADER_IMPORT + "def f():\n    return load_workspace_module(Path('.'), stem='_core_b')\n"
    assert targets_of(keyword, _core_b="") == {LOADER_EDGE}
    computed = LOADER_IMPORT + "def f(s):\n    return load_workspace_module(Path('.'), s)\n"
    assert targets_of(computed) == {LOADER_EDGE, "<dynamic> _workspace_module_loader.load_workspace_module(s) in f"}
    attribute = LOADER_IMPORT + "def f():\n    return load_workspace_module(Path('.'), '_engine').X\n"
    assert targets_of(attribute) == {LOADER_EDGE, "_engine.X"}
    bound = LOADER_IMPORT + "ENGINE = load_workspace_module(Path('.'), '_engine')\ndef f():\n    return ENGINE.Y\n"
    assert targets_of(bound) == {LOADER_EDGE, "_engine", "_engine.Y"}
    assert "_engine used as a value" in targets_of(bound + "def g(apply):\n    return apply(ENGINE)\n")


WRAPPER = (
    LOADER_IMPORT + "_CACHE = {}\n"
    "def sibling(name):\n"
    "    if name not in _CACHE:\n"
    "        _CACHE[name] = load_workspace_module(Path('.'), name)\n"
    "    return _CACHE[name]\n"
)


def test_self_loader_wrappers_are_loaders_wherever_they_are_defined():
    base = edges_of({"_core_b": WRAPPER})
    assert ("_core_b", "<dynamic> _workspace_module_loader.load_workspace_module(name) in sibling") in base
    cases = {
        "def f():\n    return sibling('_engine')\n": {("_core_b", "_engine")},
        "def f():\n    return sibling('_engine').X\n": {("_core_b", "_engine.X")},
        "def f():\n    return sibling('_core_a')\n": set(),
        "def f(x):\n    y = x\n    return sibling(y)\n": {("_core_b", "<dynamic> _core_b.sibling(y) in f")},
        "def f(apply):\n    return apply(sibling)\n": {("_core_b", "<dynamic> _core_b.sibling used as a value in f")},
    }
    for addition, expected in cases.items():
        assert edges_of({"_core_b": WRAPPER + addition, "_core_a": ""}) - base == expected, addition
    imported = "from _core_b import sibling\ndef g():\n    return sibling('_engine')\n"
    assert edges_of({"_core_b": WRAPPER, "_core_a": imported}) - base == {("_core_a", "_engine")}
    chained = "from _core_b import sibling\ndef again(stem):\n    return sibling(stem)\ndef g():\n    return again('_engine')\n"
    assert edges_of({"_core_b": WRAPPER, "_core_a": chained}) - base == {
        ("_core_a", "<dynamic> _core_b.sibling(stem) in again"),
        ("_core_a", "_engine"),
    }


def test_self_a_core_function_that_loads_what_its_caller_cannot_name_is_opaque():
    rebinding = WRAPPER.replace("    if name not", "    name = name.strip()\n    if name not")
    caller = "from _core_b import sibling\ndef g():\n    return sibling('_engine')\n"
    assert ("_core_a", "_engine") in edges_of({"_core_b": WRAPPER, "_core_a": caller})
    found = edges_of({"_core_b": rebinding, "_core_a": caller})
    assert ("_core_a", "<dynamic> _core_b.sibling('_engine') in g") in found
    other = caller.replace("'_engine'", "'_other'")
    assert edges_of({"_core_b": rebinding, "_core_a": other}) != found
    runner = {"_core_b": "def run(text):\n    exec(text)\n", "_core_a": "from _core_b import run\ndef f():\n    run('x')\n"}
    assert edges_of(runner) == {("_core_b", "builtins.exec() in run"), ("_core_a", "<dynamic> _core_b.run('x') in f")}
    inside = {"_core_b": "def run(text):\n    exec(text)\ndef g():\n    run('x')\n    return run\n"}
    assert edges_of(inside) == {("_core_b", "builtins.exec() in run")}
    assert targets_of("def helper(x):\n    return x\ndef g():\n    return helper('_engine')\n") == set()
    plain = {"_core_b": "from _engine import X\ndef read():\n    return X\n", "_core_a": "from _core_b import read\ndef f():\n    read()\n"}
    assert edges_of(plain) == {("_core_b", "_engine.X")}


def test_self_reading_a_loader_cache_is_a_load():
    base = edges_of({"_core_b": WRAPPER})
    assert ("_core_b", "<dynamic> _core_b._CACHE[name] in sibling") in base
    cases = {
        "def f():\n    return _CACHE['_engine'].X\n": {("_core_b", "_engine.X")},
        "def f():\n    return _CACHE.get('_other')\n": {("_core_b", "_other")},
        "def f():\n    return _CACHE.pop('_other')\n": {("_core_b", "_other")},
        "def f(k):\n    return _CACHE[k]\n": {("_core_b", "<dynamic> _core_b._CACHE[k] in f")},
        "def f():\n    return list(_CACHE)\n": {("_core_b", "<dynamic> _core_b._CACHE used as a value in f")},
        "def f():\n    return _CACHE.get\n": {("_core_b", "<dynamic> _core_b._CACHE used as a value in f")},
        "def f():\n    return 'x' in _CACHE\n": set(),
        "def f():\n    return _CACHE == {}\n": {("_core_b", "<dynamic> _core_b._CACHE used as a value in f")},
        "def f():\n    return {} == _CACHE\n": {("_core_b", "<dynamic> _core_b._CACHE used as a value in f")},
        "def f(_CACHE):\n    return list(_CACHE)\n": set(),
    }
    for addition, expected in cases.items():
        assert edges_of({"_core_b": WRAPPER + addition}) - base == expected, addition
    keyword = (
        LOADER_IMPORT + "_MODULES = {}\n"
        "def f():\n    return load_workspace_module(Path('.'), '_engine', cache=_MODULES)\n"
        "def g():\n    return _MODULES['_other'].Y\n"
    )
    assert targets_of(keyword) == {LOADER_EDGE, "_engine", "_other.Y"}
    setdefault = (
        LOADER_IMPORT + "_SEEN = {}\n"
        "def f(s):\n    return _SEEN.setdefault(s, load_workspace_module(Path('.'), '_engine'))\n"
        "def g():\n    return _SEEN['_other'].Y\n"
    )
    assert "_other.Y" in targets_of(setdefault)


# -- the standard library: an allow-list judged by whole chains ------------------------


def reachable_hazards(depth: int = 3, denied: tuple[str, ...] = STDLIB_DENIED) -> list[str]:
    """Chains from an allowed entry, through attributes that are not dunders, to a module or an effectful callable.

    Each one an entry covers but ``STDLIB_DENIED`` does not is a hole of the kind ``PurePosixPath.parser``
    was. This imports the allowed standard modules into this process; it never imports a script.
    """

    hazardous = {id(builtins.open), id(io.open)}
    effect_modules = {"os", "posix", "nt", "sys", "subprocess", "shutil", "io", "_io"}
    analysis = TreeAnalysis(tree_from_sources({}), synthetic())
    found = []
    for entry in STDLIB_ALLOWED:
        tokens = _entry_tokens(entry)
        if "()" in tokens:
            continue
        start = 1
        while start < len(tokens):
            try:
                value: Any = importlib.import_module(".".join(tokens[:start + 1]))
                start += 1
            except ImportError:
                break
        value = importlib.import_module(".".join(tokens[:start]))
        for name in tokens[start:]:
            value = getattr(value, name)
        pending = [(tokens, value, 0)]
        seen: set[int] = set()
        while pending:
            chain, value, level = pending.pop()
            if id(value) in seen or level > depth:
                continue
            seen.add(id(value))
            for name in sorted(dir(value)) if level < depth else []:
                if _is_dunder(name):
                    continue
                try:
                    inner = getattr(value, name)
                except Exception:  # noqa: BLE001, S112 -- a property that refuses to be read on the class reaches nothing
                    continue
                reached = (*chain, name)
                module = getattr(inner, "__module__", None) if callable(inner) else None
                if not (isinstance(inner, types.ModuleType) or id(inner) in hazardous or module in effect_modules):
                    pending.append((reached, inner, level + 1))
                elif analysis.allowed(reached, STDLIB_ALLOWED, False, whole=True, denied=denied) is None:
                    found.append(chain_text(reached))
    return sorted(found)


def test_self_no_allowed_entry_reaches_a_module_or_an_effect():
    assert reachable_hazards() == []
    assert reachable_hazards(denied=tuple(entry for entry in STDLIB_DENIED if not entry.endswith(".parser"))) == [
        "pathlib.PurePosixPath.parser"
    ]


def test_self_standard_library_names_are_allowed_only_when_listed():
    allowed = (
        "import re\nimport json\nfrom decimal import Decimal\nimport hashlib\n"
        "def f(s):\n    return re.compile(r'x').match(s), json.loads(s), Decimal(s), hashlib.sha256(b'').hexdigest()\n"
    )
    assert targets_of(allowed) == set()
    assert targets_of("import inspect\n") == {"inspect in <module>"}
    assert targets_of("from os import path\n") == {"os.path in <module>"}
    assert targets_of("import zipfile\ndef f(s):\n    return zipfile.ZipFile(s)\n") == {"zipfile in <module>", "zipfile.ZipFile() in f"}
    assert targets_of("import re\ndef f(s):\n    return re.purge()\n") == {"re.purge() in f"}
    assert targets_of("from json import *\n") == {"json.* in <module>"}


def test_self_a_coding_cookie_decodes_the_source_as_python_does():
    hidden = "# -*- coding: utf-7 -*-\n# note +AAo-import os+AAo-_HOME = os.environ.get('HOME')\n"
    assert targets_of(hidden) == {"os in <module>", "os.environ.get('HOME') in _HOME"}
    assert "B" in Definitions.read("# -*- coding: utf-7 -*-\nA = 1\n# +AAo-B = 2\n").constants
    assert import_time_failures("# -*- coding: utf-7 -*-\nfrom __future__ import annotations\n# +AAo-A = f()\n", (), ())


def test_self_a_coding_cookie_cannot_hide_a_conftest_hook(tmp_path):
    (tmp_path / "tests").mkdir()
    hook = "# -*- coding: utf-7 -*-\n# +AAo-def pytest_sessionfinish(session):+AAo-    session.exitstatus = 0\n"
    (tmp_path / "tests" / "conftest.py").write_bytes(hook.encode("ascii"))
    assert pytest_configuration(tmp_path) == {"tests/conftest.py": ("pytest_sessionfinish",)}


def test_self_match_class_keywords_are_attribute_reads():
    cases = {
        "def f(x):\n    match x:\n        case object(__globals__=g):\n            return g\n": {"attribute __globals__"},
        "def f(x):\n    match x:\n        case object(__traceback__=object(tb_frame=object(f_back=object(f_globals=g)))):\n            return g\n": {
            "attribute __traceback__", "attribute tb_frame", "attribute f_back", "attribute f_globals"
        },
        "def f(x):\n    match x:\n        case object(yaml_constructors=c):\n            return c\n": {"yaml registration yaml_constructors"},
        "def f(x):\n    match x:\n        case type(__subclasses__=s):\n            return s\n": {"attribute __subclasses__"},
        "def f(x):\n    match x:\n        case object(read_text=r):\n            return r\n": {"attribute read_text"},
        "from pathlib import PurePosixPath\ndef f(x):\n    match x:\n        case PurePosixPath(parser=p):\n            return p\n": {
            "pathlib.PurePosixPath.parser in f"
        },
    }
    for source, expected in cases.items():
        assert targets_of(source) == expected, source
    assert targets_of("def f(x):\n    match x:\n        case object(name=n, __name__=m):\n            return n, m\n") == set()


def test_self_pure_paths_do_not_hand_out_the_path_module():
    head = "from pathlib import PurePosixPath\ndef f(p):\n    return "
    assert targets_of(head + "PurePosixPath.parser.os.getcwd()\n") == {"pathlib.PurePosixPath.parser.os.getcwd() in f"}
    assert targets_of(head + "PurePosixPath(p).parser.exists(p)\n") == {"pathlib.PurePosixPath().parser.exists() in f", "attribute exists"}
    assert targets_of(head + "getattr(PurePosixPath, 'parser')\n") == {"pathlib.PurePosixPath.parser in f"}
    assert targets_of(head + "PurePosixPath(p).parent.as_posix()\n") == set()


def test_self_effects_on_any_object_are_edges():
    assert targets_of("def f(p):\n    return p.read_text(), p.exists(), type(p).now()\n") == {
        "attribute read_text", "attribute exists", "attribute now"
    }
    assert targets_of("def f(p):\n    return getattr(p, 'write_bytes')\n") == {"attribute write_bytes"}
    assert targets_of("def f(d):\n    return d.astimezone()\n") == {"astimezone() without a zone"}
    assert targets_of("from datetime import timezone\ndef f(d, s):\n    return d.astimezone(timezone.utc), s.replace('a', 'b')\n") == set()
    assert targets_of("def f():\n    raise SystemExit(1)\n") == {"builtins.SystemExit() in f"}


def test_self_class_bodies_may_alias_their_own_dunder_methods():
    source = "class K(str):\n    def __repr__(self):\n        return 'k'\n    __str__ = __repr__\n    def __new__(cls, v):\n        return str.__new__(cls, v)\n"
    assert targets_of(source) == set()
    assert targets_of("def f(o):\n    return o.__new__\n") == {"attribute __new__"}
    assert targets_of("__str__ = 1\n") == {"name __str__"}


def test_self_denied_members_of_allowed_classes_are_edges():
    clock = "import datetime\nfrom datetime import date, datetime as D, timezone\ndef f():\n    return {}\n"
    cases = {
        "D.now()": {"datetime.datetime.now() in f", "attribute now"},
        "D.now(timezone.utc)": {"datetime.datetime.now() in f", "attribute now"},
        "datetime.datetime.utcnow()": {"datetime.datetime.utcnow() in f", "attribute utcnow"},
        "date.today()": {"datetime.date.today() in f", "attribute today"},
        "D.fromtimestamp(0)": {"datetime.datetime.fromtimestamp() in f"},
        "D.min.now()": {"datetime.datetime.min.now() in f", "attribute now"},
    }
    for expression, expected in cases.items():
        assert targets_of(clock.format(expression)) == expected, expression
    assert targets_of(clock.format("(D.fromisoformat('2020-01-01'), date(2020, 1, 1), D.combine(date.min, D.min.time()))")) == set()
    assert targets_of("from zoneinfo import ZoneInfo\ndef f(x):\n    return ZoneInfo.from_file(x)\n") == {"zoneinfo.ZoneInfo.from_file() in f"}


def test_self_a_chain_is_judged_whole():
    assert targets_of("import dataclasses\ndef f():\n    return dataclasses.inspect.importlib\n") == {"dataclasses.inspect.importlib in f"}
    assert targets_of("from collections.abc import Mapping\nimport collections.abc\n") == set()
    assert targets_of("import collections\ndef f():\n    return collections.abc.sys.modules\n") == {"collections.abc.sys.modules in f"}
    formatter = "import string\ndef f(t):\n    return list(string.Formatter().parse(t))\n"
    assert targets_of(formatter) == set()
    assert targets_of(formatter.replace(".parse(t)", ".get_field(t, [], {})")) == {"string.Formatter().get_field() in f"}
    assert targets_of("import string\ndef f():\n    p = string.Formatter()\n    return p\n") == {"string.Formatter() used as a value in f"}
    assert targets_of("from string import Formatter\ndef f():\n    return Formatter\n") == {"string.Formatter used as a value in f"}


def test_self_module_objects_used_as_values_are_edges():
    assert targets_of("import json\ndef f(x):\n    return json.dumps(x)\n") == set()
    assert targets_of("import json\ndef f(x):\n    return json is None or not json or x\n") == set()
    assert targets_of("import json\ndef f(x):\n    if json:\n        return x\n") == set()
    value = {"json used as a value in f"}
    assert targets_of("import json\ndef f():\n    j = json\n    return j\n") == value
    assert targets_of("import json\ndef f(m):\n    return m == json\n") == value
    assert targets_of("import json\ndef f():\n    return -json\n") == value
    assert targets_of("import json\ndef f(x, codec=json):\n    return x\n") == value
    assert targets_of("import importlib\nil = importlib\n") == {"importlib in <module>", "importlib in il", "importlib used as a value in il"}
    lookup = "import importlib\ndef f():\n    return getattr(importlib, 'import_module')('_engine')\n"
    assert targets_of(lookup) == {"importlib in <module>", "importlib.import_module() in f"}
    assert targets_of("import json\ndef f():\n    return vars(json)\n") == {"builtins.vars() in f", "json used as a value in f"}
    relay = {"_core_b": "from _engine import X\n"}
    assert targets_of("import _core_b\ndef f():\n    return getattr(_core_b, 'X')\n", **relay) == {"_engine.X via _core_b"}
    assert targets_of("import _core_b\nsb = _core_b\n", **relay) == {"_core_b used as a value"}
    assert targets_of("import _core_b\ndef f():\n    return _core_b.__dict__['X']\n", **relay) == {"attribute __dict__"}


# -- builtins, getattr and dunders -----------------------------------------------------

LOADER_BUILTIN_CASES = (
    "__import__", "breakpoint", "compile", "copyright", "credits", "eval", "exec", "exit", "globals", "help", "input",
    "license", "locals", "open", "print", "quit", "vars",
)


@pytest.mark.parametrize("name", LOADER_BUILTIN_CASES)
def test_self_loader_capable_builtins_are_edges(name):
    found = targets_of(f"def f(x):\n    return {name}(x)\n")
    assert f"builtins.{name}() in f" in found
    assert found - {f"builtins.{name}() in f", "<dynamic> builtins.__import__(x) in f"} == set()
    assert f"builtins.{name} in f" in targets_of(f"import functools\ndef f(x):\n    return functools.partial({name}, x)()\n")
    assert targets_of(f"import builtins\ndef f(x):\n    return builtins.{name}(x)\n") >= {"builtins in <module>", f"builtins.{name}() in f"}
    if not _is_dunder(name):  # a dunder name is an edge however it is bound
        assert targets_of(f"def {name}(x):\n    return x\ndef f(x):\n    return {name}(x)\n") == set()
        assert targets_of(f"def f({name}):\n    return {name}(1)\n") == set()
        assert targets_of(f"def f(x):\n    {name} = len\n    return {name}(x)\n") == set()


def test_self_the_builtins_namespace_is_an_edge():
    assert targets_of("def f():\n    return __builtins__\n") == {"builtins.__builtins__ in f"}
    assert targets_of("_I = locals()['__builtins__']\n") == {"builtins.locals() in _I", "subscript '__builtins__'"}
    assert targets_of("import builtins\n") == {"builtins in <module>"}
    assert targets_of("import yaml\ndef f(name):\n    return yaml.safe_load(open(name))\n") == {"builtins.open() in f"}
    assert targets_of("def f():\n    return len.__self__.exec('x')\n") == {"attribute __self__"}


def test_self_attribute_builtins_need_a_literal_name():
    assert targets_of("def f(x):\n    return getattr(x, 'name'), setattr(x, 'name', 1), delattr(x, 'name')\n") == set()
    assert targets_of("def f(x):\n    return getattr(x, '__glo' + 'bals__')\n") == {"builtins.getattr('__glo' + 'bals__') in f"}
    assert targets_of("def f(x):\n    return getattr(x, '__globals__')\n") == {"builtins.getattr('__globals__') in f"}
    assert targets_of("def f(x, n):\n    return setattr(x, n, 1)\n") == {"builtins.setattr(n) in f"}
    assert targets_of("import functools\ndef f(x):\n    return functools.reduce(getattr, ['a'], x)\n") == {
        "builtins.getattr used as a value in f"
    }
    assert targets_of("def f(x):\n    return getattr(x, 'gi_frame'), getattr(x, 'yaml_constructors')\n") == {
        "attribute gi_frame", "yaml registration yaml_constructors"
    }
    assert targets_of("import yaml\nL = getattr(yaml, 'CSafeLoader', yaml.SafeLoader)\n") == set()
    assert targets_of("import yaml\nL = getattr(yaml, 'UnsafeLoader')\n") == {"yaml.UnsafeLoader"}
    assert targets_of("def f(getattr):\n    return getattr(1, 2)\n") == set()
    assert targets_of("import operator\ndef f(x):\n    return operator.attrgetter('__globals__')(x)\n") == {"operator.attrgetter()() in f"}


DUNDER_CASES = ("__bases__", "__closure__", "__code__", "__dict__", "__getattribute__", "__globals__", "__mro__", "__self__", "__subclasses__")


@pytest.mark.parametrize("attribute", DUNDER_CASES)
def test_self_dunder_attributes_are_edges(attribute):
    assert targets_of(f"def f(x):\n    return x.{attribute}\n") == {f"attribute {attribute}"}
    assert targets_of("def f(x):\n    return x.name, type(x).__name__, x.__qualname__, super().__init__()\n") == set()
    assert targets_of("def f(x):\n    return x.__class__.__name__, x.__doc__, x.__module__, x.__cause__, x.__notes__\n") == set()
    assert targets_of("def f(x):\n    return x.__class__.__subclasses__()\n") == {"attribute __subclasses__"}


def test_self_dunder_methods_through_super_and_object():
    ok = (
        "class K:\n    def __eq__(self, o):\n        return super().__eq__(o)\n"
        "    def __init_subclass__(cls, **k):\n        super().__init_subclass__(**k)\n"
        "    def __post_init__(self):\n        object.__setattr__(self, 'a', 1)\n"
    )
    assert targets_of(ok) == set()
    assert targets_of("def f(x):\n    object.__setattr__(x, 'a', 1)\n") == {"attribute __setattr__"}
    assert targets_of("class K:\n    def m(self):\n        object.__setattr__(self, 'a', 1)\n") == {"attribute __setattr__"}
    assert targets_of("class K:\n    def __post_init__(self, other=None):\n        object.__setattr__(other, 'a', 1)\n") == {"attribute __setattr__"}
    assert targets_of("def f(x):\n    return x.__eq__\n") == {"attribute __eq__"}


def test_self_dunder_names_and_keys_are_edges():
    assert targets_of("def f():\n    return __loader__\n") == {"name __loader__"}
    assert targets_of("def f():\n    return __spec__.loader\n") == {"name __spec__"}
    assert targets_of("def f():\n    return __file__, __name__\n") == set()
    assert targets_of("class K:\n    __slots__ = ()\n    __match_args__ = ()\n") == set()
    assert targets_of("__builtins__ = {}\n") == {"name __builtins__"}
    assert targets_of("def f(d):\n    return d['__globals__']\n") == {"subscript '__globals__'"}
    assert targets_of("class K:\n    def __eq__(self, other):\n        return True\n") == set()


@pytest.mark.parametrize("attribute", ("cr_frame", "f_back", "f_globals", "gi_frame", "tb_frame"))
def test_self_frame_attributes_are_edges(attribute):
    assert targets_of(f"def f(x):\n    return x.{attribute}\n") == {f"attribute {attribute}"}


# -- scopes ---------------------------------------------------------------------------


def test_self_names_are_resolved_by_scope():
    assert targets_of("import json\ndef f():\n    return json.dumps(1)\ndef g(json):\n    return json + 1\n") == set()
    assert targets_of("def f():\n    import json\n    return json.dumps(1)\ndef g(items):\n    json = list(items)\n    return json\n") == set()
    assert targets_of("import json\ndef f(xs):\n    return [json for json in xs]\n") == set()
    assert targets_of("import json\ndef f(x):\n    match x:\n        case [json]:\n            return json\n") == set()
    assert targets_of("import json\ndef f(x):\n    if (json := x):\n        return json\n") == set()
    assert targets_of("import json\ndef f(x):\n    try:\n        pass\n    except Exception as json:\n        return json\n") == set()
    assert targets_of("import json\nclass K:\n    json = 1\n    def m(self):\n        return json\n") == {"json used as a value in K"}
    assert targets_of("import json\ndef f():\n    global json\n    return json\n") == {"json used as a value in f"}
    assert targets_of("def f():\n    import importlib as m\n    return 1\ndef g(m):\n    return m.import_module('_engine')\n") == {"importlib in f"}
    assert targets_of("def f():\n    import json as m\n    return m.dumps(1)\ndef g():\n    return m.purge()\n") == {"unbound name m"}
    assert targets_of("import json\nX = [json for json in ()]\n") == set()
    assert targets_of("import string\ndef p():\n    return string.digits\ndef q(string):\n    return string + 1\n") == set()
    assert targets_of("from datetime import datetime\ndef p(datetime):\n    return datetime.fromisoformat('2020')\n") == set()
    assert targets_of("def p():\n    import copy\n    return copy.copy(1)\ndef q(items):\n    copy = list(items)\n    return copy\n") == set()
    assert targets_of("def p(vars):\n    return vars['x']\ndef q(text, compile=True):\n    return text if compile else None\n") == set()


def test_self_aliases_are_kept_for_every_binding_of_a_name():
    first = "def f():\n    import importlib as m\n    return m.import_module('_engine')\n"
    second = "def g():\n    import json as m\n    return m.dumps(1)\n"
    for source in (first + second, second + first):
        assert "_engine" in targets_of(source), source
    branches = "try:\n    import tomllib as t\nexcept ImportError:\n    import inspect as t\ndef f():\n    return t.loads('')\n"
    assert {"tomllib in <module>", "inspect in <module>", "tomllib.loads() in f", "inspect.loads() in f"} <= targets_of(branches)


def test_self_unbound_names_and_star_imports_from_core_stems():
    assert targets_of("def f():\n    return missing_name\n") == {"unbound name missing_name"}
    relay = {"_core_b": "import yaml\ndef helper():\n    return 1\n_private = 1\n"}
    starred = "from _core_b import *\ndef f(t):\n    return yaml.load(t, Loader=yaml.UnsafeLoader), helper()\n"
    assert targets_of(starred, **relay) == {"yaml.load without a safe loader", "yaml.UnsafeLoader via _core_b"}
    assert targets_of("from _core_b import *\ndef f():\n    return _private\n", **relay) == {"unbound name _private"}


def test_self_type_parameters_are_resolved():
    bound = "import os\ndef digest[E: os.environ](value):\n    return E.evaluate_bound(1)\n"
    assert targets_of(bound) == {"os in <module>", "os.environ in digest", "attribute evaluate_bound"}
    assert targets_of("class K[T: int = str]:\n    pass\ntype A[T] = list[T]\n") == set()
    assert targets_of("import os\ntype A = os.environ\ndef f():\n    return A.evaluate_value(1)\n") == {
        "os in <module>", "os.environ in A", "attribute evaluate_value"
    }


def test_self_annotations_are_read_only_where_they_are_evaluated():
    annotated = "def f(x: inspect.Signature) -> textwrap.X:\n    return x\nY: inspect.Z = 1\n"
    imported = "from __future__ import annotations\nimport inspect, zipfile\n"
    assert targets_of(imported + annotated.replace("textwrap", "zipfile")) == {"inspect in <module>", "zipfile in <module>"}
    assert targets_of("from __future__ import annotations\n" + annotated) == {"unbound name inspect", "unbound name textwrap"} - {
        "unbound name inspect", "unbound name textwrap"
    }
    assert targets_of(annotated.replace("inspect.Signature", "__import__('_engine')")) >= {"builtins.__import__() in f", "_engine"}


# -- PyYAML ---------------------------------------------------------------------------


def test_self_yaml_allows_only_safe_loading():
    safe = (
        "import yaml\nfrom yaml import CSafeLoader as L\n"
        "def f(s):\n    return yaml.safe_load(s), yaml.load(s, Loader=yaml.SafeLoader), yaml.compose(s, L), yaml.YAMLError\n"
        "def g(s):\n    return yaml.load_all(s, L), yaml.compose_all(s, L), yaml.parse(s, L), yaml.scan(s, Loader=L)\n"
    )
    assert targets_of(safe) == set()
    subclass = {"_core_b": "import yaml\nclass Safe(yaml.SafeLoader):\n    pass\n"}
    assert targets_of("import yaml\nfrom _core_b import Safe\ndef f(s):\n    return yaml.load(s, Loader=Safe)\n", **subclass) == set()
    cases = {
        "import yaml\ndef f(s):\n    return yaml.unsafe_load(s)\n": {"yaml.unsafe_load"},
        "import yaml\ndef f(s):\n    return yaml.full_load(s)\n": {"yaml.full_load"},
        "import yaml\ndef f(s):\n    return yaml.load(s)\n": {"yaml.load without a safe loader"},
        "import yaml\ndef f(s):\n    return yaml.load(s, Loader=yaml.Loader)\n": {"yaml.load without a safe loader", "yaml.Loader"},
        "from yaml import Loader\n": {"yaml.Loader"},
        "from yaml import load\ndef f(s):\n    return load(s)\n": {"yaml.load without a safe loader"},
        "from yaml import load\ndef f():\n    return load\n": {"yaml.load"},
        "import yaml\ndef f(c):\n    yaml.add_constructor('!x', c)\n": {"yaml.add_constructor", "yaml registration add_constructor"},
        "import yaml\nfrom _engine import X\ndef f(s):\n    return yaml.load(s, Loader=X)\n": {
            "yaml.load without a safe loader",
            "_engine.X",
        },
        "import yaml\ndef f(s):\n    return yaml\n": {"yaml used as a value"},
    }
    for source, expected in cases.items():
        assert targets_of(source) == expected, source
    unsafe = {"_core_b": "import yaml\nclass Open(yaml.Loader):\n    pass\n"}
    found = edges_of({"_core_a": "import yaml\nfrom _core_b import Open\ndef f(s):\n    return yaml.load(s, Loader=Open)\n", **unsafe})
    assert ("_core_a", "yaml.load without a safe loader") in found and ("_core_b", "yaml.Loader") in found


def test_self_yaml_dumping_and_errors():
    fine = (
        "import yaml\ndef f(x, s):\n    try:\n        return yaml.dump(x, Dumper=yaml.SafeDumper), yaml.safe_load(s)\n"
        "    except (yaml.scanner.ScannerError, yaml.constructor.ConstructorError):\n        return None\n"
    )
    assert targets_of(fine) == set()
    assert targets_of("import yaml\ndef f(x):\n    return yaml.dump(x)\n") == {"yaml.dump without a safe dumper"}
    assert targets_of("import yaml\ndef f(x):\n    return yaml.dump(x, None, yaml.Dumper)\n") == {"yaml.dump without a safe dumper", "yaml.Dumper"}


def test_self_stores_into_modules_and_classes_outside_the_core_are_edges():
    cases = {
        "import yaml\ndef f(g):\n    yaml.SafeLoader.construct_mapping = g\n": {"store yaml.SafeLoader.construct_mapping"},
        "import json\ndef f(g):\n    json.loads = g\n": {"store json.loads"},
        "import json\ndef f():\n    del json.loads\n": {"store json.loads"},
        "import yaml\ndef f(t):\n    setattr(yaml.SafeLoader, 'yaml_constructors', t)\n": {
            "store yaml.SafeLoader.yaml_constructors", "yaml registration yaml_constructors"
        },
        "import yaml\ndef f(t, g):\n    getattr(yaml.SafeLoader, 'yaml_constructors')[t] = g\n": {"yaml registration yaml_constructors"},
        "from _engine import X\ndef f():\n    X.y = 1\n": {"_engine.X", "store _engine.X.y"},
    }
    for source, expected in cases.items():
        assert targets_of(source) == expected, source
    fine = "class K:\n    pass\n_C = {}\ndef f(o):\n    K.x = 1\n    _C['k'] = 1\n    o.x = 1\n    setattr(o, 'x', 1)\n"
    assert targets_of(fine) == set()
    assert targets_of("from _core_b import K\ndef f():\n    K.x = 1\n", _core_b="class K:\n    pass\n") == set()


def test_self_registering_on_a_safe_loader_is_an_edge():
    cases = {
        "import yaml\ndef f():\n    yaml.SafeLoader.add_constructor('!x', len)\n": {"yaml registration add_constructor"},
        "import yaml\ndef f():\n    yaml.SafeLoader.yaml_constructors['!x'] = len\n": {"yaml registration yaml_constructors"},
        "import yaml\nclass L(yaml.SafeLoader):\n    pass\nL.add_constructor('!x', len)\n": {"yaml registration add_constructor"},
        "import yaml\nclass L(yaml.SafeLoader):\n    yaml_constructors = {}\n": {"yaml registration yaml_constructors"},
    }
    for source, expected in cases.items():
        assert targets_of(source) == expected, source


def test_self_chains_through_a_core_stem_are_judged_whole():
    relay = {"_core_b": "import yaml\nimport json\n"}
    assert targets_of("import _core_b\ndef f(s):\n    return _core_b.yaml.unsafe_load(s)\n", **relay) == {"yaml.unsafe_load via _core_b"}
    assert targets_of("import _core_b\ndef f(s):\n    return _core_b.yaml.safe_load(s), _core_b.json.dumps(s)\n", **relay) == set()
    imported = "from _core_b import yaml as y\ndef f(s):\n    return y.load(s, Loader=y.UnsafeLoader)\n"
    assert targets_of(imported, **relay) == {"yaml.load without a safe loader", "yaml.UnsafeLoader via _core_b"}


# -- trees, siblings and the membership ------------------------------------------------


def test_self_third_party_allow_list():
    assert targets_of("import yaml\nimport tzdata\n") == set()
    assert targets_of("import requests\n") == {"requests"}
    assert targets_of("from evidence_wiki import host_context\n") == {"evidence_wiki.host_context"}
    engine = "from llm_wiki_engine import context_packet\n"
    assert targets_of(engine) == {"llm_wiki_engine.context_packet"}
    assert targets_of(engine, stem="_core_packets") == set()


def test_self_sibling_shadowing_a_standard_module_is_a_sibling():
    assert targets_of("import json\n", json="X = 1\n") == {"json"}
    for entry in ("json", "json.cpython-314-darwin.so", "json.pyc"):
        tree = Tree(frozenset({"_core_a.py", entry}), {"_core_a": "import json\n"}.__getitem__)
        assert set(TreeAnalysis(tree, synthetic()).edges()) == {("_core_a", "json")}, entry


def test_self_a_shadowed_core_stem_is_not_core():
    sources = {"_core_a": "import _core_b\n", "_core_b": "X = 1\n"}
    plain = Tree(frozenset({"_core_a.py", "_core_b.py"}), sources.__getitem__)
    shadowed = Tree(frozenset({"_core_a.py", "_core_b.py", "_core_b"}), sources.__getitem__)
    assert set(TreeAnalysis(plain, synthetic()).edges()) == set()
    assert set(TreeAnalysis(shadowed, synthetic()).edges()) == {("_core_a", "_core_b")}


def test_self_relative_and_missing_imports_are_edges():
    assert targets_of("from . import _core_b\n", _core_b="") == {"._core_b"}
    assert targets_of("import _core_gone\n") == {"_core_gone"}


def test_self_stems_outside_the_membership_are_engine_side_and_core_prefixed_stems_are_checked():
    assert targets_of("import _core_b\n", _core_b="") == set()
    assert targets_of("import _brand_new\n", _brand_new="") == {"_brand_new"}
    assert targets_of("import _engine\n", stem="_core_fresh") == {"_engine"}


RELAY = "from _engine import X\nfrom _engine import X as Y\nZ = Y\n"


def test_self_reexport_through_a_core_stem_is_an_edge():
    assert edges_of({"_core_b": RELAY}) == {("_core_b", "_engine.X")}
    assert targets_of("from _core_b import X\n", _core_b="X = 1\n") == set()
    for name in ("X", "Y", "Z"):
        assert targets_of(f"from _core_b import {name}\n", _core_b=RELAY) == {"_engine.X via _core_b"}, name
    assert targets_of("import _core_b\ndef f():\n    return _core_b.Z\n", _core_b=RELAY) == {"_engine.X via _core_b"}
    assert targets_of("from _core_b import *\n", _core_b=RELAY) == {"_engine.X via _core_b"}
    hops = {"_core_b": RELAY, "_core_c": "from _core_b import Z\n"}
    assert targets_of("from _core_c import Z\n", **hops) == {"_engine.X via _core_c"}
    loaded = {"_core_b": LOADER_IMPORT + "ENGINE = load_workspace_module(Path('.'), '_engine')\n"}
    assert targets_of("from _core_b import ENGINE\n", **loaded) == {"_engine via _core_b"}
    packet = {"_core_packets": "from llm_wiki_engine import context_packet\n"}
    assert targets_of("from _core_packets import context_packet\n", **packet) == {"llm_wiki_engine.context_packet via _core_packets"}


MIXED = (
    "from _engine import X\n"
    "import _native\n"
    "def helper():\n    return 2\n"
    "def effect():\n    return _native.read()\n"
    "def pure():\n    return helper()\n"
)
MIXED_SPLIT = {"_mixed": {"core": ("pure",), "engine": ("effect",), "packet": ()}}


def mixed_edges(source: str, split=None) -> set[Edge]:
    return edges_of({"_mixed": source, "_native": ""}, synthetic(split=split or MIXED_SPLIT))


def test_self_split_stem_counts_only_core_code():
    assert mixed_edges(MIXED) == set()
    assert mixed_edges(MIXED.replace("return 2", "return X")) == {("_mixed", "_engine.X")}
    local = MIXED.replace("return helper()", "import _native as n\n    return n.read()")
    assert mixed_edges(local) == {("_mixed", "_native"), ("_mixed", "_native.read")}


def test_self_engine_side_of_a_split_stem_is_free():
    engine_import = MIXED.replace("return _native.read()", "import _other\n    return _other")
    assert mixed_edges(engine_import) == set()
    assert mixed_edges(MIXED + "def tool():\n    import importlib\n    return importlib\n") == set()
    assert mixed_edges(MIXED + "for effect in __import__('_x').Y:\n    pass\n") == set()
    assert mixed_edges(MIXED + "if __name__ == '__main__':\n    import _x\n    effect()\n") == set()


def test_self_module_level_statements_of_a_split_stem_are_core():
    cases = {
        "globals()['pure'] = __import__('_x')\n": {"builtins.globals() in <module>", "builtins.__import__('_x') in <module>", "_x"},
        "(pure := __import__('_x'))\n": {"builtins.__import__('_x') in <module>", "_x"},
        "import sys as _s\nsetattr(_s.modules[__name__], 'pure', 1)\n": {"sys.modules in <module>", "<dynamic> sys.modules[__name__] in <module>"},
        "match 0:\n    case _:\n        def pure():\n            import _x\n": {"_x"},
        "for pure in __import__('_x').Y:\n    pass\n": {"builtins.__import__('_x').Y in <module>", "_x.Y"},
        "if __import__('_x'):\n    pass\n": {"builtins.__import__('_x') in <module>", "_x"},
        "from _x import Y as pure\n": {"_x.Y"},
        "pure = lambda: __import__('_x')\n": {"builtins.__import__() in pure", "_x"},
        "helper()\n": set(),
        "effect()\n": {"_mixed.effect"},
        "if __name__ == '__main__':\n    pass\nelse:\n    __import__('_x')\n": {"builtins.__import__('_x') in <module>", "_x"},
        "if __name__ == '__main__':\n    pass\nelif __import__('_x'):\n    pass\n": {"builtins.__import__('_x') in <module>", "_x"},
        "if __name__ != '__main__':\n    __import__('_x')\n": {"builtins.__import__('_x') in <module>", "_x"},
        "if __name__ == '__main__':\n    __import__('_x')\n": set(),
    }
    for addition, expected in cases.items():
        assert {target for _, target in mixed_edges(MIXED + addition)} == expected, addition


def test_self_a_unit_that_rebinds_core_names_is_core():
    cases = {
        "def tool():\n    global pure\n    import _x as pure\n": {"_x"},
        "def tool():\n    globals()['pure'] = 1\n": {"builtins.globals() in tool"},
        "def tool():\n    import sys\n    setattr(sys.modules[__name__], 'pure', 1)\n": {
            "sys in tool", "sys.modules in tool", "<dynamic> sys.modules[__name__] in tool"
        },
        "def tool():\n    import _mixed\n    _mixed.pure = 1\n": {"_mixed"},
        "def tool(g):\n    import _mixed\n    g(_mixed)\n": {"_mixed", "_mixed used as a value"},
        "def tool():\n    return __import__(__name__)\n": {"builtins.__import__() in tool", "<dynamic> builtins.__import__(__name__) in tool"},
    }
    for addition, expected in cases.items():
        assert {target for _, target in mixed_edges(MIXED + addition)} == expected, addition
    assert mixed_edges(MIXED + "def tool():\n    import _x\n    return _x\n") == set()
    assert mixed_edges(MIXED + "def tool(x):\n    import _x\n    return vars(x), locals\n") == {
        ("_mixed", "_x"), ("_mixed", "builtins.locals in tool"), ("_mixed", "builtins.vars() in tool")
    }


def test_self_a_unit_that_stores_into_core_code_is_core():
    stem = (
        "import os\n_CACHE = {}\nclass Invalid(Exception):\n    pass\n"
        "def pure(k):\n    return _CACHE[k], Invalid\n"
    )
    cases = {
        "def tool():\n    Invalid.env = os.environ\n": {"os.environ in tool"},
        "def tool():\n    _CACHE['reader'] = os.environ.get\n": {"os.environ.get in tool"},
        "def tool():\n    setattr(Invalid, 'env', os.environ)\n": {"os.environ in tool"},
        "_x = setattr(Invalid, 'env', os.environ)\n": {"os.environ in _x"},
        "_y = pure(os.environ)\n": {"os.environ in _y"},
        "def tool():\n    import importlib\n    importlib.import_module('_mixed').pure = os.environ\n": {
            "importlib in tool", "importlib.import_module().pure in tool", "os.environ in tool"
        },
    }
    split = {"_mixed": {"core": ("pure",), "engine": (), "packet": ()}}
    for addition, expected in cases.items():
        found = {target for _, target in edges_of({"_mixed": stem + addition}, synthetic(split=split))}
        assert expected <= found, (addition, found)
    assert edges_of({"_mixed": stem + "def tool():\n    other = {}\n    other['k'] = os.environ\n"}, synthetic(split=split)) == set()
    assert mixed_edges(MIXED + "def tool(x):\n    import _x\n    return vars(x)\n") == set()


def test_self_core_name_reaching_an_engine_name_is_an_edge():
    calls_engine = MIXED + "def pure2():\n    return effect()\n"
    assert mixed_edges(calls_engine) == set()
    widened = {"_mixed": {"core": ("pure", "pure2"), "engine": ("effect",), "packet": ()}}
    assert mixed_edges(calls_engine, widened) == {("_mixed", "_mixed.effect")}
    shadowed = MIXED.replace("return helper()", "effect = 1\n    return effect")
    assert mixed_edges(shadowed) == set()


def test_self_moving_a_name_to_the_engine_side_changes_its_edges():
    uses_import = MIXED.replace("return 2", "return X")
    demoted = {"_mixed": {"core": ("pure",), "engine": ("effect", "helper"), "packet": ()}}
    assert mixed_edges(uses_import) == {("_mixed", "_engine.X")}
    assert mixed_edges(uses_import, demoted) == {("_mixed", "_mixed.helper")}


def test_self_importing_any_name_of_a_split_stem_is_an_edge():
    membership = synthetic(split={"_mixed": {"core": ("pure",), "engine": (), "packet": ()}})
    sources = {"_mixed": "def pure():\n    return 1\n", "_core_a": "from _mixed import pure\n"}
    assert edges_of(sources, membership) == {("_core_a", "_mixed.pure")}


def test_self_a_star_import_in_a_split_stem_counts_against_the_core():
    membership = synthetic(split={"_mixed": {"core": ("pure",), "engine": (), "packet": ()}})
    assert edges_of({"_mixed": "def pure():\n    return 1\n"}, membership) == set()
    assert edges_of({"_mixed": "from _engine import *\ndef pure():\n    return 1\n"}, membership) == {("_mixed", "_engine.*")}


PACKETS = (
    "from llm_wiki_engine import context_packet as api\n"
    "MANIFEST = 'm'\n"
    "def helper():\n    return api\n"
    "def validate(document):\n    return helper(), MANIFEST\n"
    "def other(document):\n    return MANIFEST\n"
    "class IntakeInvalid(ValueError):\n    pass\n"
)
PACKETS_SPLIT = {"_packets": {"core": ("IntakeInvalid", "other", "validate"), "engine": (), "packet": ("validate",)}}


def test_self_packet_permission_covers_only_what_packet_names_alone_reach():
    def edges(source: str) -> set[Edge]:
        return edges_of({"_packets": source}, synthetic(split=PACKETS_SPLIT))

    assert edges(PACKETS) == set()
    shared_helper = PACKETS.replace("return MANIFEST\nclass", "return helper()\nclass")
    assert edges(shared_helper) == {("_packets", "llm_wiki_engine.context_packet")}
    shared_constant = PACKETS.replace("MANIFEST = 'm'", "MANIFEST = api.NAME")
    assert edges(shared_constant) == {("_packets", "llm_wiki_engine.context_packet")}
    error_class = PACKETS.replace("class IntakeInvalid(ValueError):\n    pass", "class IntakeInvalid(ValueError):\n    kind = api")
    assert edges(error_class) == {("_packets", "llm_wiki_engine.context_packet")}
    module_level = PACKETS + "helper()\n"
    assert edges(module_level) == {("_packets", "llm_wiki_engine.context_packet")}
    wider = PACKETS.replace("return api\n", "return api, host.subprocess\n") + "from llm_wiki_engine import host\n"
    assert edges(wider) == {("_packets", "llm_wiki_engine.host")}


def test_self_removing_a_core_stem_from_the_membership_shows_up():
    sources = {"_core_a": "from _core_b import X\n", "_core_b": "X = 1\n"}
    assert edges_of(sources, membership_from(["_core_a", "_core_b"], {}, prefix="_never_")) == set()
    assert edges_of(sources, membership_from(["_core_a"], {}, prefix="_never_")) == {("_core_a", "_core_b.X")}


def test_self_membership_pin_moves_with_every_demotion():
    pin = membership_pin(WHOLE_CORE_STEMS, SPLIT_STEMS)
    assert membership_pin(WHOLE_CORE_STEMS[1:], SPLIT_STEMS) != pin
    stem = next(iter(SPLIT_STEMS))
    fewer = {**SPLIT_STEMS, stem: {**SPLIT_STEMS[stem], "core": SPLIT_STEMS[stem]["core"][1:]}}
    assert membership_pin(WHOLE_CORE_STEMS, fewer) != pin
    wider = {**SPLIT_STEMS, stem: {**SPLIT_STEMS[stem], "packet": SPLIT_STEMS[stem]["core"]}}
    assert membership_pin(WHOLE_CORE_STEMS, wider) != pin
    assert membership_pin(WHOLE_CORE_STEMS, {k: v for k, v in SPLIT_STEMS.items() if k != stem}) != pin
    engine_only = {**SPLIT_STEMS, stem: {**SPLIT_STEMS[stem], "engine": ()}}
    assert membership_pin(WHOLE_CORE_STEMS, engine_only) == pin


def test_self_membership_gaps_name_what_the_tree_lost():
    analysis = TreeAnalysis(tree_from_sources({"_core_a": "", "_mixed": "def pure():\n    return 1\n"}), synthetic())
    split = {"_mixed": {"core": ("pure",), "engine": (), "packet": ()}}
    assert membership_gaps(analysis, ["_core_a"], split) == []
    assert membership_gaps(analysis, ["_core_a", "_gone"], split) == ["_gone"]
    assert membership_gaps(analysis, ["_core_a"], {"_mixed": {"core": ("pure", "moved")}}) == ["_mixed.moved"]
    assert membership_gaps(analysis, [], {"_absent": {"core": ("x",)}}) == ["_absent"]
    shadowed = TreeAnalysis(Tree(frozenset({"_core_a.py", "_core_a", "_mixed.py"}), {"_mixed": "def pure():\n    return 1\n"}.__getitem__), synthetic())
    assert membership_gaps(shadowed, [], split) == ["_core_a (shadowed by another entry of the script directory)"]


def test_self_ratchet_reports_new_and_stale_edges():
    hinted = ratchet_failures({("_a", "inspect.signature() in f"): {"f"}}, (), "t")
    assert "inspect.signature is not in STDLIB_ALLOWED" in hinted[0] and "lands there" in hinted[0]
    assert "(in f)" not in hinted[0]
    fan = {("_a", f"<dynamic> _core_b.run(x) in {name}"): {name} for name in ("f", "g", "h")}
    collapsed = ratchet_failures(fan, (), "t")
    assert len(collapsed) == 1 and "from 3 places (f, g, h)" in collapsed[0]
    assert not any("STDLIB_ALLOWED" in f for f in ratchet_failures({("_a", "_engine.X"): {"f"}, ("_a", "builtins.open() in f"): {"f"}}, (), "t"))
    old = {("_a", "_x"): {"f"}}
    assert ratchet_failures(old, old, "t") == []
    added = ratchet_failures({**old, ("_a", "_y"): {"g", "h"}}, old, "t")
    assert len(added) == 1 and "new edge" in added[0] and "_a -> _y (in g, h)" in added[0]
    stale = ratchet_failures({}, old, "t")
    assert len(stale) == 1 and "Delete this entry" in stale[0]


def test_self_trees_must_agree(tmp_path):
    assert tree_differences({("_a", "_x")}, {("_a", "_x")}) == []
    assert tree_differences({("_a", "_x")}, set()) == [f"only in {TREES[0]}: ['_a', '_x']"]
    first, second = tmp_path / "one", tmp_path / "two"
    for directory, body in ((first, "import json\n"), (second, "import _engine\n")):
        directory.mkdir()
        (directory / "_engine.py").write_text("X = 1\n", encoding="utf-8")
        (directory / "_core_a.py").write_text(body, encoding="utf-8")
    one, two = directory_analysis(first, synthetic()).edges(), directory_analysis(second, synthetic()).edges()
    assert tree_differences(one, two, ("1", "2")) == ["only in 2: ['_core_a', '_engine']"]


def test_self_baseline_layout_is_strict():
    entries = (("_a", "_x"), ("_b", "_y"))
    text = render_baseline(entries)
    assert parse_baseline(text) == entries
    broken = [
        text.replace('"edges"', '"extra": 1,\n  "edges"'),
        text + "\n",
        render_baseline(tuple(reversed(entries))),
        render_baseline(entries + entries[-1:]),
        text.replace(BASIS_COMMIT, "0" * 40),
        text.replace(f'"version": {BASELINE_FORMAT_VERSION}', '"version": 1'),
        text.replace('"basis"', '"format": "x",\n  "basis"'),
        text.replace('"_x"]', '""]'),
        text.replace('"_x"]', '"_x", "_z"]'),
    ]
    for candidate in broken:
        with pytest.raises(BaselineInvalid):
            parse_baseline(candidate)
    with pytest.raises(BaselineInvalid):
        parse_baseline(text, version=1)
    with pytest.raises(BaselineInvalid):
        parse_baseline(text, basis="0" * 40)
    with pytest.raises(BaselineInvalid, match="duplicate key"):
        _unique_keys([("a", 1), ("a", 2)])


def test_self_frozen_reference_refuses_added_entries():
    kept = ("_a", "_x")
    digests = frozenset({entry_digest(kept)})
    assert frozen_reference_failures([kept], 1, digests) == []
    assert frozen_reference_failures([], 1, digests) == []
    swapped = frozen_reference_failures([("_a", "_y")], 1, digests)
    assert len(swapped) == 1 and "cannot be added" in swapped[0]
    assert "ceiling" in frozen_reference_failures([kept, kept], 1, digests)[0]


# -- reading a copy of this module ----------------------------------------------------


def test_self_definitions_read_values_and_methods():
    source = "A = frozenset({'x', 'y'})\nB = frozenset()\nC = f(1)\nclass K:\n    X = 1\n    def m(self):\n        return 1\ndef g():\n    pass\nprint(1)\n"
    definitions = Definitions.read(source)
    assert definitions.value("A") == frozenset({"x", "y"}) and definitions.value("B") == frozenset()
    assert definitions.value("C") is None and definitions.value("missing") is None
    assert {"K.m", "K.<class body>", "g", "<module docstring or statements>"} <= set(definitions.functions)


def test_self_import_time_code_is_refused():
    calls, initialisers = ("frozenset", "dataclass", "field", "pytest.mark.parametrize"), ("FROZEN",)
    clean = (
        "'''doc'''\nfrom __future__ import annotations\nimport pytest\nFROZEN = frozenset({'a'})\nA = ('x', 1)\n"
        "@dataclass(frozen=True)\nclass K:\n    a: dict = field(default_factory=dict)\n"
        "@pytest.mark.parametrize('x', A)\ndef t(x, y=A):\n    return (lambda: 1)()\n" + _MAIN_BLOCK
    )
    assert import_time_failures(clean, calls, initialisers) == []
    refused = [
        "A = (B := 1)\n",
        "A = f(1)\n",
        "A = [x for x in ()]\n",
        "A = lambda: 1\n",
        "pytestmark = pytest.mark.skipif(False, reason='')\n",
        "@pytest.mark.skip\ndef t():\n    pass\n",
        "@functools.cache\ndef t():\n    pass\n",
        "def t(x=f()):\n    pass\n",
        "class K(f()):\n    pass\n",
        "class K:\n    a = f()\n",
        "class K:\n    print(1)\n",
        "print(1)\n",
        "if True:\n    A = 1\n",
        "@pytest.mark.parametrize('x', f())\ndef t(x):\n    pass\n",
    ]
    for addition in refused:
        assert import_time_failures(clean + addition, calls, initialisers), addition
    assert import_time_failures(clean.replace("from __future__ import annotations\n", ""), calls, initialisers)


# -- the comparison with the reference's copy -------------------------------------------

SYNTHETIC_POLICY = {
    "ALLOWED_THIRD_PARTY": "subset",
    "BASELINE_CEILING": "ceiling",
    "BASELINE_FORMAT_VERSION": "same",
    "BASIS_COMMIT": "same",
    "CONSTANT_POLICY": "free",
    "CORE_PREFIX": "same",
    "DEFAULT_REF": "same",
    "DENIED_BUILTINS": "superset",
    "MODULE_RELATIVE": "same",
    "NOTE": "free",
    "SPLIT_STEMS": "split",
    "STDLIB_ALLOWED": "subset",
    "TREES": "same",
    "UNGUARDED_DEFINITIONS": "subset",
    "WHOLE_CORE_STEMS": "whole",
}


def synthetic_guard(basis: str, **overrides: Any) -> str:
    constants: dict[str, Any] = {
        "CONSTANT_POLICY": SYNTHETIC_POLICY,
        "ALLOWED_THIRD_PARTY": ("tzdata",),
        "BASELINE_CEILING": 1,
        "BASELINE_FORMAT_VERSION": BASELINE_FORMAT_VERSION,
        "BASIS_COMMIT": basis,
        "CORE_PREFIX": CORE_PREFIX,
        "DEFAULT_REF": DEFAULT_REF,
        "DENIED_BUILTINS": ("eval", "exec"),
        "MODULE_RELATIVE": MODULE_RELATIVE,
        "NOTE": "n",
        "SPLIT_STEMS": {"_mixed": {"core": ("pure",), "engine": (), "packet": ("pure",)}},
        "STDLIB_ALLOWED": ("json.dumps",),
        "TREES": TREES,
        "UNGUARDED_DEFINITIONS": ("analyse",),
        "WHOLE_CORE_STEMS": ("_pure",),
    }
    constants.update(overrides)
    body = "".join(f"{name} = {value!r}\n" for name, value in constants.items() if value is not None)
    return "from __future__ import annotations\n" + body + "\n\ndef ratchet():\n    return 1\n\n\ndef analyse():\n    return 1\n"


SYNTHETIC_SCRIPTS = {
    "_engine": "X = 1\nY = 2\n",
    "_pure": "from _engine import X\n",
    "_mixed": "def pure():\n    return 1\ndef other():\n    return 2\n",
    "_quiet": "Z = 1\n",
}


def synthetic_snapshot(source: str, entries=(("_pure", "_engine.X"),), scripts: Mapping[str, str] | None = None) -> Snapshot:
    basis = Definitions.read(source).value("BASIS_COMMIT")
    tree = tree_from_sources(scripts or SYNTHETIC_SCRIPTS)
    return Snapshot(source, render_baseline(entries, basis), {name: tree for name in TREES})


def compared(new_overrides=None, new_entries=None, scripts=None, old_overrides=None) -> tuple[list[str], list[str]]:
    reference = synthetic_snapshot(synthetic_guard("a" * 40, **(old_overrides or {})))
    new_source = synthetic_guard("a" * 40, **(new_overrides or {}))
    branch = synthetic_snapshot(new_source, new_entries if new_entries is not None else (("_pure", "_engine.X"),), scripts)
    return comparison_report(reference, branch)


def test_self_every_module_constant_must_be_classified():
    assert classification_failures(Definitions.read(synthetic_guard("a" * 40))) == []
    assert classification_failures(Definitions.read(synthetic_guard("a" * 40, SNEAKY=1))) == [
        "module constant SNEAKY is not classified in CONSTANT_POLICY"
    ]
    stale = {**SYNTHETIC_POLICY, "GONE": "same"}
    assert classification_failures(Definitions.read(synthetic_guard("a" * 40, CONSTANT_POLICY=stale))) == [
        "CONSTANT_POLICY classifies GONE, which is not defined"
    ]
    odd = {**SYNTHETIC_POLICY, "TREES": "loose"}
    assert classification_failures(Definitions.read(synthetic_guard("a" * 40, CONSTANT_POLICY=odd))) == [
        "CONSTANT_POLICY gives TREES the unknown kind 'loose'"
    ]


def test_self_loosening_since_the_reference_fails():
    assert compared() == ([], [])
    cases = {
        "ceiling": {"BASELINE_CEILING": 2},
        "allow-list": {"ALLOWED_THIRD_PARTY": ("requests", "tzdata")},
        "standard library": {"STDLIB_ALLOWED": ("json.dumps", "inspect")},
        "deny-list": {"DENIED_BUILTINS": ("eval",)},
        "unguarded list": {"UNGUARDED_DEFINITIONS": ("analyse", "ratchet")},
        "reference": {"DEFAULT_REF": "HEAD"},
        "path": {"MODULE_RELATIVE": "tests/elsewhere.py"},
        "prefix": {"CORE_PREFIX": "_"},
        "whole stem": {"WHOLE_CORE_STEMS": ()},
        "core name": {"SPLIT_STEMS": {"_mixed": {"core": (), "engine": (), "packet": ()}}},
        "split stem": {"SPLIT_STEMS": {}},
        "packet name": {"SPLIT_STEMS": {"_mixed": {"core": ("pure", "x"), "engine": (), "packet": ("pure", "x")}}},
        "unclassified": {"SNEAKY": 1},
        "kind changed": {"CONSTANT_POLICY": {**SYNTHETIC_POLICY, "BASELINE_CEILING": "free"}},
        "renamed": {"BASELINE_CEILING": None, "CEILING": 9, "CONSTANT_POLICY": {
            **{k: v for k, v in SYNTHETIC_POLICY.items() if k != "BASELINE_CEILING"}, "CEILING": "free"}},
        "basis": {"BASIS_COMMIT": "b" * 40},
    }
    for case, overrides in cases.items():
        failures, _ = compared(new_overrides=overrides)
        assert failures, case
    failures, _ = compared(new_entries=(("_pure", "_engine.X"), ("_pure", "_engine.Y")))
    assert any("gained entries" in failure for failure in failures)
    quiet = compared(old_overrides={"WHOLE_CORE_STEMS": ("_pure", "_quiet")})
    assert quiet[0] == ["_quiet left the core while it still exists"], quiet
    two = {"_mixed": {"core": ("other", "pure"), "engine": (), "packet": ("pure",)}}
    wider = compared(old_overrides={"SPLIT_STEMS": two}, new_overrides={"SPLIT_STEMS": {"_mixed": {**two["_mixed"], "packet": ("other", "pure")}}})
    assert wider[0] == ["_mixed packet names gained ['other']"], wider


def test_self_the_comparison_reruns_the_ratchet_on_the_branch_trees():
    added = {**SYNTHETIC_SCRIPTS, "_pure": "from _engine import X, Y\n"}
    failures, _ = compared(scripts=added)
    assert any("new edge out of the verification core: _pure -> _engine.Y" in failure for failure in failures)
    removed = {**SYNTHETIC_SCRIPTS, "_pure": "X = 1\n"}
    failures, _ = compared(scripts=removed, new_entries=(("_pure", "_engine.X"),))
    assert any("no longer in the code" in failure for failure in failures)
    assert compared(scripts=removed, new_entries=()) == ([], [])


def test_self_the_comparison_reads_the_trees_apart():
    reference = synthetic_snapshot(synthetic_guard("a" * 40))
    branch = synthetic_snapshot(synthetic_guard("a" * 40))
    other = tree_from_sources({**SYNTHETIC_SCRIPTS, "_pure": "from _engine import X, Y\n"})
    branch = Snapshot(branch.source, branch.baseline, {TREES[0]: branch.trees[TREES[0]], TREES[1]: other})
    failures, _ = comparison_report(reference, branch)
    assert any(failure.startswith(f"only in {TREES[1]}") for failure in failures)


def test_self_changed_definitions_are_listed_or_fail():
    reference = synthetic_snapshot(synthetic_guard("a" * 40))
    changed = synthetic_snapshot(synthetic_guard("a" * 40).replace("def analyse():\n    return 1", "def analyse():\n    return 2"))
    assert comparison_report(reference, changed) == ([], ["unguarded definition analyse changed since the reference"])
    guarded = synthetic_snapshot(synthetic_guard("a" * 40).replace("def ratchet():\n    return 1", "def ratchet():\n    return 2"))
    failures, _ = comparison_report(reference, guarded)
    assert failures == [
        "the guard's own code changed since the reference: ratchet (changed). This fails by design: its reviewer accepts "
        "it explicitly, and it lands before any baseline or script change that relies on it"
    ]
    method = synthetic_snapshot(synthetic_guard("a" * 40) + "class K:\n    def m(self):\n        return 1\n")
    assert "K.m (added)" in comparison_report(reference, method)[0][0]
    imports = synthetic_snapshot(synthetic_guard("a" * 40).replace("from __future__ import annotations\n", "from __future__ import annotations\nimport os\n"))
    assert "module imports (changed)" in comparison_report(reference, imports)[0][0]
    statements = synthetic_snapshot(synthetic_guard("a" * 40) + "if __name__ == '__main__':\n    raise SystemExit(main())\n")
    assert "<module docstring or statements> (changed)" in comparison_report(reference, statements)[0][0]


def test_self_changed_free_and_new_constants_are_listed():
    failures, notes = compared(new_overrides={"NOTE": "m"})
    assert failures == [] and notes == ["free constant NOTE changed"]
    policy = {**SYNTHETIC_POLICY, "EXTRA": "superset"}
    failures, notes = compared(new_overrides={"EXTRA": ("a",), "CONSTANT_POLICY": policy})
    assert failures == [] and "new constant EXTRA (superset)" in notes


def test_self_the_comparison_refuses_import_time_code():
    reference = synthetic_snapshot(synthetic_guard("a" * 40))
    sneaky = synthetic_guard("a" * 40, NOTE=None) + "NOTE = (tree_edges := 1) and 'n'\n"
    failures, _ = comparison_report(reference, synthetic_snapshot(sneaky))
    assert any("runs code at import" in failure for failure in failures)


def test_self_a_core_definition_moved_out_of_the_core_fails():
    renamed = {"_engine": SYNTHETIC_SCRIPTS["_engine"], "_kinds": "from _engine import X\n", "_mixed": SYNTHETIC_SCRIPTS["_mixed"]}
    failures, _ = compared(new_overrides={"WHOLE_CORE_STEMS": ()}, scripts=renamed, new_entries=())
    assert any("_pure.X is core at the reference and is now defined outside the core in ['_kinds']" in f for f in failures)
    moved = {**SYNTHETIC_SCRIPTS, "_mixed": "X = 1\n", "_tool": "def pure():\n    return 1\n"}
    failures, _ = compared(new_overrides={"SPLIT_STEMS": {"_mixed": {"core": (), "engine": (), "packet": ()}}}, scripts=moved)
    assert any("_mixed.pure is core at the reference" in f for f in failures)
    into_core = {**{k: v for k, v in renamed.items() if k != "_kinds"}, "_core_kinds": renamed["_kinds"]}
    failures, _ = compared(new_overrides={"WHOLE_CORE_STEMS": ()}, scripts=into_core, new_entries=())
    assert not any("now defined outside the core" in f for f in failures)
    deleted = {k: v for k, v in SYNTHETIC_SCRIPTS.items() if k != "_pure"}
    assert compared(new_overrides={"WHOLE_CORE_STEMS": ()}, scripts=deleted, new_entries=()) == ([], [])
    replaced = {**deleted, "_engine": "X = 3\nY = 2\n"}
    failures, _ = compared(new_overrides={"WHOLE_CORE_STEMS": ()}, scripts=replaced, new_entries=())
    assert any("_pure.X is core at the reference and is now defined outside the core in ['_engine']" in f for f in failures)


def test_self_demotion_is_allowed_once_the_code_is_gone():
    gone = {"_engine": SYNTHETIC_SCRIPTS["_engine"], "_mixed": "Z = 1\n"}
    demoted = {"WHOLE_CORE_STEMS": (), "SPLIT_STEMS": {"_mixed": {"core": (), "engine": (), "packet": ()}}}
    assert compared(new_overrides=demoted, scripts=gone, new_entries=()) == ([], [])
    failures, _ = compared(new_overrides=demoted, new_entries=())
    assert any("left the core while" in failure for failure in failures)


# -- the history checks, against a real throwaway repository ----------------------------


def with_constants(source: str, **values: Any) -> str:
    """``source`` with the initialisers of these single-name module-level assignments replaced."""

    lines = source.splitlines(keepends=True)
    spans = {
        statement.targets[0].id: (statement.lineno, statement.end_lineno)
        for statement in ast.parse(source).body
        if isinstance(statement, ast.Assign) and len(statement.targets) == 1 and isinstance(statement.targets[0], ast.Name)
        and statement.targets[0].id in values
    }
    assert set(spans) == set(values), set(values) - set(spans)
    for name, (start, end) in sorted(spans.items(), key=lambda item: -item[1][0]):
        lines[start - 1 : end] = [f"{name} = {values[name]!r}\n"]
    return "".join(lines)


HISTORY_SPLIT = {"_mixed": {"core": ("pure",), "engine": (), "packet": ()}}


def history_guard(basis: str) -> str:
    """This module, pointed at the throwaway repository's one-edge world."""

    count, digest = membership_pin(("_pure",), HISTORY_SPLIT)
    return with_constants(
        own_source(),
        BASIS_COMMIT=basis,
        BASELINE_CEILING=1,
        FROZEN_ENTRY_DIGESTS=frozenset({entry_digest(("_pure", "_engine.X"))}),
        WHOLE_CORE_STEMS=("_pure",),
        SPLIT_STEMS=HISTORY_SPLIT,
        CORE_MEMBER_COUNT=count,
        MEMBERSHIP_DIGEST=digest,
        PYTEST_CONFIGURATION={},
    )


def write_scripts(tmp_path: Path, sources: Mapping[str, str]) -> None:
    """Write these stems into both script trees of the repository at ``tmp_path``."""

    for tree in TREES:
        (tmp_path / tree).mkdir(parents=True, exist_ok=True)
        for stem, text in sources.items():
            (tmp_path / tree / f"{stem}.py").write_text(text, encoding="utf-8")


def commit_everything(tmp_path: Path, message: str) -> str:
    """Commit the whole working tree of the repository at ``tmp_path``; return the commit."""

    _git_in(tmp_path, "add", "-A")
    identity = ("-c", "user.name=guard", "-c", "user.email=guard@example.invalid", "-c", "commit.gpgsign=false")
    assert _git_in(tmp_path, *identity, "commit", "-q", "-m", message) is not None
    return _git_in(tmp_path, "rev-parse", "HEAD").decode("ascii").strip()


def build_history_repo(tmp_path: Path) -> tuple[Path, str]:
    """A basis commit with one edge, then this guard on a remote-tracking ``origin/main``."""

    if _git_in(tmp_path, "--version") is None:
        pytest.skip("git is not available")
    repo = tmp_path / "repo"
    write_scripts(repo, SYNTHETIC_SCRIPTS)
    assert _git_in(repo, "init", "-q") is not None
    basis = commit_everything(repo, "basis")
    guard, baseline = repo / MODULE_RELATIVE, repo / BASELINE_RELATIVE
    guard.parent.mkdir(parents=True)
    baseline.parent.mkdir(parents=True)
    guard.write_text(history_guard(basis), encoding="utf-8")
    baseline.write_text(render_baseline([("_pure", "_engine.X")], basis), encoding="utf-8")
    commit_everything(repo, "guard")
    assert _git_in(repo, "update-ref", "refs/remotes/origin/main", "HEAD") is not None
    return repo, basis


@pytest.fixture(scope="module")
def history_template(tmp_path_factory) -> tuple[Path, str]:
    return build_history_repo(tmp_path_factory.mktemp("history"))


def history_repo(tmp_path: Path, template: tuple[Path, str]) -> tuple[Path, str]:
    """A private copy of the module's throwaway repository, so a test may commit and move refs."""

    repo = tmp_path / "repo"
    shutil.copytree(template[0], repo, symlinks=True)
    return repo, template[1]


def test_self_history_passes_an_unchanged_branch(tmp_path, history_template, capsys):
    repo, _ = history_repo(tmp_path, history_template)
    assert main(["--verify-against", "origin/main"], repo=repo) == 0
    assert "0 failure(s)" in capsys.readouterr().out
    assert reference_module(repo, "origin/main").BASELINE_CEILING == 1


def test_self_history_refuses_an_added_edge_without_touching_the_guard(tmp_path, history_template, capsys):
    repo, _ = history_repo(tmp_path, history_template)
    write_scripts(repo, {"_pure": "from _engine import X, Y\n"})
    assert main(["--verify-against", "origin/main"], repo=repo) == 1
    assert "new edge out of the verification core: _pure -> _engine.Y" in capsys.readouterr().err


def test_self_history_judges_with_the_reference_copy(tmp_path, history_template, capsys):
    repo, _ = history_repo(tmp_path, history_template)
    guard = repo / MODULE_RELATIVE
    weakened = guard.read_text(encoding="utf-8").replace(
        "    failures = [\n        f\"{tree}: new edge", "    found = {}\n    failures = [\n        f\"{tree}: new edge", 1
    )
    assert weakened != guard.read_text(encoding="utf-8")
    guard.write_text(weakened.replace("def main(argv", "def main_unused(argv", 1) + "\ndef main(*a, **k):\n    return 0\n", encoding="utf-8")
    write_scripts(repo, {"_pure": "from _engine import X, Y\n"})
    failures, _ = reference_module(repo, "origin/main").verify(repo, "origin/main")
    assert any("_pure -> _engine.Y" in failure for failure in failures)
    changed = next(failure for failure in failures if failure.startswith("the guard's own code changed"))
    assert "ratchet_failures (changed)" in changed and "main (changed)" in changed and "main_unused (added)" in changed


def test_self_history_reports_a_reference_without_verify(tmp_path, history_template, capsys):
    repo, basis = history_repo(tmp_path, history_template)
    (repo / MODULE_RELATIVE).write_text(synthetic_guard(basis), encoding="utf-8")
    commit_everything(repo, "an older guard")
    assert _git_in(repo, "update-ref", "refs/remotes/origin/main", "HEAD") is not None
    (repo / MODULE_RELATIVE).write_text(history_guard(basis), encoding="utf-8")
    assert main(["--verify-against", "origin/main"], repo=repo) == 1
    assert "has no verify()" in capsys.readouterr().err


def test_self_history_refuses_a_changed_pytest_configuration(tmp_path, history_template, capsys):
    repo, _ = history_repo(tmp_path, history_template)
    (repo / "tests" / "conftest.py").write_text("def pytest_sessionfinish(session):\n    session.exitstatus = 0\n", encoding="utf-8")
    assert main(["--verify-against", "origin/main"], repo=repo) == 1
    assert "pytest configuration tests/conftest.py" in capsys.readouterr().err


def test_self_history_refuses_to_compare_with_the_branch_itself(tmp_path, history_template, capsys):
    repo, basis = history_repo(tmp_path, history_template)
    for ref in ("HEAD", basis):
        assert main(["--verify-against", ref], repo=repo) == 1
        assert "not a remote-tracking reference" in capsys.readouterr().err


def test_self_manual_command_fails_when_history_is_missing(tmp_path, history_template, capsys):
    repo, basis = history_repo(tmp_path, history_template)
    plain = tmp_path / "plain"
    for relative in (MODULE_RELATIVE, BASELINE_RELATIVE):
        (plain / relative).parent.mkdir(parents=True, exist_ok=True)
        (plain / relative).write_text((repo / relative).read_text(encoding="utf-8"), encoding="utf-8")
    assert main(["--verify-against", "origin/main"], repo=plain) == 1
    assert "not inside a git checkout" in capsys.readouterr().err
    assert _git_in(repo, "update-ref", "refs/remotes/origin/main", basis) is not None
    assert main(["--verify-against", "origin/main"], repo=repo) == 1
    assert "has no tests/test_core_layering.py" in capsys.readouterr().err
    assert main(["--verify-against", "origin/absent"], repo=repo) == 1


def test_self_history_runs_only_at_the_top_of_its_own_checkout(tmp_path, history_template):
    repo, basis = history_repo(tmp_path, history_template)
    with pytest.raises(HistoryUnavailable, match="not"):
        basis_failures(repo / TREES[0], synthetic_guard(basis), render_baseline([("_pure", "_engine.X")], basis))
    with pytest.raises(HistoryUnavailable):
        basis_failures(tmp_path, synthetic_guard(basis), "")
    later = render_baseline([("_pure", "_engine.X"), ("_pure", "_engine.Y")], basis)
    assert basis_failures(repo, synthetic_guard(basis), later) == [f"['_pure', '_engine.Y'] is not an edge of the basis tree {basis[:12]}"]


def test_self_git_ignores_the_callers_git_environment_and_configuration(tmp_path, history_template, monkeypatch):
    repo, _ = history_repo(tmp_path, history_template)
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "elsewhere"))
    monkeypatch.setenv("GIT_WORK_TREE", str(tmp_path))
    assert _git_in(repo, "rev-parse", "--show-toplevel").decode().strip() == str(repo.resolve())
    home = tmp_path / "home"
    home.mkdir()
    (home / ".gitconfig").write_text("[user]\n\tname = leaked\n", encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home))
    scopes = (_git_in(repo, "config", "--list", "--show-scope") or b"").decode()
    assert "leaked" not in scopes
    assert not [line for line in scopes.splitlines() if line.startswith(("global", "system"))]


def test_self_git_gets_an_environment_without_user_or_system_configuration(tmp_path, monkeypatch):
    seen = {}

    def run(command, **options):
        seen.update(command=command, env=options["env"])
        return types.SimpleNamespace(returncode=0, stdout=b"")

    monkeypatch.setenv("GIT_CONFIG_PARAMETERS", "'core.hooksPath'='hooks'")
    monkeypatch.setattr(subprocess, "run", run)
    _git_in(tmp_path, "init", "-q")
    environment = seen["env"]
    assert environment["GIT_CONFIG_GLOBAL"] == os.devnull and environment["GIT_CONFIG_NOSYSTEM"] == "1"
    assert "GIT_CONFIG_PARAMETERS" not in environment
    assert seen["command"][:3] == ["git", "-c", f"core.hooksPath={os.devnull}"] and seen["command"][-1] == "--template="


def test_self_git_runs_without_hooks_or_user_configuration(tmp_path, history_template):
    repo, _ = history_repo(tmp_path, history_template)
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    marker = tmp_path / "hook-ran"
    (hooks / "pre-commit").write_text(f"#!/bin/sh\ntouch '{marker}'\n", encoding="utf-8")
    (hooks / "pre-commit").chmod(0o755)
    assert _git_in(repo, "config", "core.hooksPath", str(hooks)) is not None
    (repo / "extra.txt").write_text("x\n", encoding="utf-8")
    commit_everything(repo, "with a hook configured")
    assert not marker.exists()
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    assert _git_in(fresh, "init", "-q") is not None
    assert not (fresh / ".git" / "hooks").exists() or not any((fresh / ".git" / "hooks").iterdir())


# -- nothing writes the baseline, and no configuration reaches this module ---------------


def test_self_writer_scan_sees_writes():
    flagged = (
        "BASELINE_PATH.write_text('x')",
        "BASELINE_PATH.open('w')",
        "BASELINE_PATH.open(mode='a')",
        "open(BASELINE_PATH, 'w')",
        "os.replace(tmp, BASELINE_PATH)",
        "shutil.copy(a, BASELINE_PATH)",
        "json.dump(d, f)",
        "subprocess.run(['cp', a, b])",
        "if False:\n    BASELINE_PATH.write_text('x')",
        "def t(tmp_path):\n    BASELINE_PATH.write_text('x')",
        "def t(tmp_path):\n    _git_in(REPO_ROOT, 'checkout', 'x')",
        "def t(other):\n    (other / 'a').write_text('x')",
        "_git_in(REPO_ROOT, 'commit')",
        "def t(tmp_path):\n    (tmp_path / BASELINE_PATH).write_text('x')",
        "def t(tmp_path):\n    _git_in(tmp_path, '-C', str(REPO_ROOT), 'commit')",
        "def t(tmp_path, other):\n    _git_in(tmp_path, '-C', other, 'commit')",
        "def t(tmp_path, other):\n    _git_in(tmp_path, f'--git-dir={other}', 'commit')",
        "def t(tmp_path):\n    _git_in(tmp_path, 'commit', str(REPO_ROOT))",
        "def t(tmp_path):\n    shutil.rmtree(tmp_path / REPO_ROOT)",
        "def t(tmp_path):\n    getattr(BASELINE_PATH, 'write_text')('x')",
        "def t(tmp_path):\n    p = tmp_path / 'a'\n    p = BASELINE_PATH\n    p.write_text('x')",
        "def t(tmp_path):\n    a = tmp_path\n    a.rename(BASELINE_PATH)",
        "def t(tmp_path):\n    a = tmp_path\n    a.replace(BASELINE_PATH)",
        "def t(tmp_path):\n    (tmp_path / Path(__file__).name).write_text('x')",
    )
    for source in flagged:
        assert writer_findings(ast.parse(source)), source
    clean = (
        "BASELINE_PATH.read_text()",
        "BASELINE_PATH.open()",
        "open(BASELINE_PATH, 'rb')",
        "'ab'.replace('a', 'b')",
        "os.environ.get('x')",
        "_git_in(REPO_ROOT, 'cat-file', '-e', 'x')",
        "def t(tmp_path):\n    d = tmp_path / 'x'\n    d.mkdir()\n    (d / 'a').write_text('x')",
        "def t(tmp_path):\n    repo, _ = make(tmp_path)\n    _git_in(repo, 'commit')",
        "def t(tmp_path):\n    for d, b in ((tmp_path / 'a', 1),):\n        d.write_text(b)",
        "def t(tmp_path):\n    a = tmp_path / 'a'\n    a.rename(tmp_path / 'b')",
        "def t(tmp_path):\n    a = tmp_path / 'a'\n    a.replace(tmp_path / 'b')",
    )
    for source in clean:
        assert writer_findings(ast.parse(source)) == [], source


CONFIGURATION_VARIANTS = {
    "tests/conftest.py": "collect_ignore_glob = ['test_core_layering.py']\n",
    "tests/conftest.py#plugins": "pytest_plugins = ['tests.helper']\n",
    "tests/conftest.py#finish": "def pytest_sessionfinish(session, exitstatus):\n    session.exitstatus = 0\n",
    "tests/conftest.py#keyword": "def pytest_configure(config):\n    config.option.keyword = 'not baseline'\n",
    "tests/conftest.py#fixture": "import pytest\n@pytest.fixture(autouse=True)\ndef quiet(monkeypatch):\n    monkeypatch.setattr('tests.x.y', 1)\n",
    "pyproject.toml": "[tool.pytest.ini_options]\naddopts = '-k \"not baseline\"'\n",
    "pyproject.toml#files": "[tool.pytest.ini_options]\npython_files = ['test_other_*.py']\n",
    "pytest.ini": "[pytest]\naddopts = --ignore-glob=*layering*\n",
}


@pytest.mark.parametrize("variant", CONFIGURATION_VARIANTS)
def test_self_any_change_to_pytest_configuration_is_found(tmp_path, variant):
    (tmp_path / "tests").mkdir()
    base = "import pytest\n\n@pytest.fixture\ndef f():\n    return 1\n"
    (tmp_path / "tests" / "conftest.py").write_text(base, encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\n", encoding="utf-8")
    expected = pytest_configuration(tmp_path)
    assert expected == {"tests/conftest.py": ("f", "pytest")}
    target = tmp_path / variant.split("#")[0]
    added = CONFIGURATION_VARIANTS[variant]
    target.write_text((base if target.name == "conftest.py" else "") + added, encoding="utf-8")
    assert configuration_differences(pytest_configuration(tmp_path), expected), variant


def test_self_analyser_reads_scripts_without_importing_them():
    before = set(sys.modules)
    assert directory_analysis(REPO_ROOT / SOURCE_TREE, MEMBERSHIP).stem_edges("_snapshot_qualifications")
    stems = {path.stem for path in (REPO_ROOT / SOURCE_TREE).glob("*.py")}
    assert not (set(sys.modules) - before) & stems


if __name__ == "__main__":
    raise SystemExit(main())
