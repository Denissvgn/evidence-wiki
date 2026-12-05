"""Imports out of the stems that form the verification core may only disappear.

The verification core is a set of workspace script stems, and of names inside mixed stems,
that will be split out of ``workspace-template/scripts/`` into ``_core_*`` stems. A core stem
may import only the standard library, PyYAML, tzdata, ``llm_wiki_engine`` (only from the code
that becomes the packet stem) and other core stems. Today the stems that will form the core
still import engine stems. This module freezes those imports so that their number can only
go down:

* The analyser reads source text with :mod:`ast`; it never imports a script. It sees
  imports at any depth, ``importlib.import_module``, ``__import__``, ``sys.modules``,
  ``exec``/``eval``, the workspace loader ``load_workspace_module`` and every function
  that passes its own argument through to a loader (``load_sibling_module``, ``sibling``),
  wherever that function is defined. A load whose target is not a string literal is an
  unresolved edge, and is forbidden like any other.
* An edge is ``(stem, scope, target)``. The scope is ``core:`` or ``engine:`` followed by
  the top-level function, class or assigned name that holds the import, or ``<module>``.
  A stem that joins the core whole has only ``core:`` scopes. In a mixed stem, a name is
  bound for the core when it is listed as such or a core name reaches it; a module-level
  import counts once per core name that uses it, and once as ``engine:<module>`` when
  engine code uses it or nothing does. A core name referring to a name listed as staying
  with the engine is an edge (``stem.name``). Moving a name between sides changes its edges.
* Importing a name from a core stem that the core stem itself only re-exports from a
  forbidden module is an edge too (``target via stem``).
* ``tests/fixtures/core-layering/baseline.json`` lists today's edges. An edge in the code
  and not in the file fails; an entry in the file and not in the code fails and asks for
  the entry to be deleted. Nothing here or elsewhere writes that file.
* The file is pinned three ways: every entry's digest must be in ``FROZEN_ENTRY_DIGESTS``
  and the count may not exceed ``BASELINE_CEILING`` (both hold on a shallow checkout);
  with history, every entry must be an edge of the basis commit's tree, and nothing that
  this module or the file loosens may differ from where the branch left the default branch.
* Both script trees are analysed and must produce the same edges.

What this does not see: a module object obtained by a load and then reached through an
attribute (``usage = load(...); usage.name``) is the load's edge only; a ``getattr`` on a
module with a computed name; code that ``compile``s text it builds; changes to this
analyser itself, which only review and the self-tests below guard.
"""

from __future__ import annotations

import ast
import functools
import hashlib
import json
import subprocess
import sys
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
BASELINE_FORMAT_VERSION = 1

#: The commit whose script tree every baseline entry was taken from.
BASIS_COMMIT = "a5882a9a082e80f4224c25d64338d6d58f02107a"
#: Where the branch is compared with, for anything that may only tighten.
DEFAULT_REF = "origin/main"
#: The baseline never holds more entries than this. Lower it when entries are deleted.
BASELINE_CEILING = 248
#: First 16 hex digits of SHA-256 over each entry's fields joined by U+001F. An entry whose
#: digest is missing here is not a basis edge, whatever the file says.
FROZEN_ENTRY_DIGESTS = frozenset({
    "017c9482af51166c", "05ec59cef5856ee7", "063543c6e8c002c6", "066c23ca1e84c368", "067f2d233749faee", "072c728beda47027",
    "078f0d687c4803fd", "0806a83a9d1e4121", "083dd43a20c8e946", "08f9858221ae2ddd", "08fa7d5d836964ca", "09090e2f302bd53a",
    "099336681a5af586", "09ea8ac4cc76bc6a", "0b642fac55d11f12", "0c96b556cad04284", "0eef508df52f70ef", "0f28387ac76dddbd",
    "0fd1abda668c42f0", "100ff1c7d04e6bc1", "1207747c5ec55667", "129f7d95ee2f0086", "12f6c3f2599ffa2b", "130f70cc0409ea23",
    "14f32c54d1c272de", "14ffcb2070584941", "158aeb040012d292", "16672b0d7a16b761", "1676ba7fe035b020", "179fc8ad9e0a727f",
    "17a3fe73fa19038b", "18bf14f0ac8fddd5", "18d65c60bd6a0cb2", "19168cc8ef0bb36c", "198e035984b4a0ce", "19cba347633061a2",
    "1a6bd2b8e0603671", "1ac635061b32e612", "201f1ff31def8382", "21f9c47294dd0361", "22abcfa5afc100c2", "22cd88927ab5d074",
    "234b7ffa9d8707fc", "2441db965135c674", "2452619484494ac8", "2636f67f569bbbf0", "26710b1ce721ad0e", "27347050fbb41031",
    "2811fec3af91e1af", "28a044ca52c886aa", "28cebe9b1d7d0ef1", "2a2d66084c7d47e8", "2cacc1bd36134f82", "2ce3ad474fcd280d",
    "2e97cb5657df4a57", "2ef4a278e5998228", "2ffd889377962579", "3089ec8db5417aa5", "31222617f13621c2", "347ca8f41129b03e",
    "37906843b4dc4cb0", "380f0826e9dff388", "398e083caa99eedd", "3b4ad126aba5946c", "3d90b83772f9aff7", "3e758e413ec3773a",
    "3f03483c206eb714", "3f075611433581b7", "401e2ddae2c826c7", "409b7eda48a2d993", "40db0e31d946220a", "4293c2d8c8f68d77",
    "430d9cd6b87e114d", "432b9643999e117d", "438ebcb0a9e8d08e", "44c2d40ba24ab8a3", "478a1f341830b54f", "49e82843813a4466",
    "4bdff0e15d7fa68c", "4ccf90728887d224", "50934507a4661f29", "51ac8354b0e8b64b", "51ae01210dfb19a8", "51dfec4ad90ed769",
    "5319ce16defa4827", "542d7f48041ead02", "5654d41919d3ae65", "56f1fee141401ff2", "581ad370680b78cf", "5827b14dc1202e11",
    "587b0b92d294ba72", "593cf1f22f726195", "597dd6802d22eee9", "5ae24dd732bc91c0", "5ce9f80a24facee8", "5dbe267d7867bf4e",
    "5fec5d30fbd791e5", "602942da336512f6", "603b60850b3aaa4f", "60d544d3505c0fc0", "621786655a32c767", "6272a00f89006946",
    "628dae2103cbd336", "632cdc1bdd820c73", "65f09cc550d27cb5", "66f63f2ce4709beb", "675bdb165c7e3dff", "6a24bf8d42321481",
    "6ba996692465ba70", "6bc9f9bd268eb8a4", "6c6b3f74141b9bdf", "6d68ec3210a18439", "6e473696acc2ee0d", "6e59db85526e9149",
    "6f95afa0ce4b3a48", "6f967d7a8690ae14", "7063d9e08f109ca9", "733ee4c7051e834a", "7378da4e4a75f89b", "7447ff9618fd70d4",
    "74b08cbcf60feebc", "7560cd399148e82a", "778b92375a92f8e0", "7a229a1f28f0cc6d", "7b3372ae24eed9a8", "7c9005e81b1548be",
    "7e4a5acd495b9acc", "7f8386711c81f71c", "80bd680569fc9c0e", "8144e0f02b229572", "82632a75ef12db9d", "8465532152759937",
    "847df088b7423abf", "85066d706efcbdfb", "85ada9c8b57ce26b", "85e41ad17087d7ec", "86f0a18c3783252c", "86f53d229a54fe91",
    "8ae3ef4abd75ef9e", "8b0df3abbb0f384d", "8b4edae0d9aec056", "8c4e0cfa13e9a1d0", "8d4b33704d9c5756", "906ddb8f29316fff",
    "90bb9d43c7c58fe9", "9144611b8d4cd71c", "9158f73a5eadb78d", "91d18392eacc46fe", "94e5a48b51883326", "94e836c9347a447c",
    "95648f59bd547cf4", "965f1ef12d062732", "9812bcbd5050e8e5", "98b53d36bf496119", "9bb812b987c63ffe", "9cc7f019ef619e5b",
    "9f3448e1ae45bbcd", "a068fd13a32acafc", "a0839dd06de05fe6", "a1637d44372c81a6", "a176dbdd9e81fb55", "a190252d6f14ac46",
    "a413d4685a974ad2", "a4a20c8af8b7ec10", "a5e212b6f169329b", "a62c591ca6246c01", "a6a9b90a699fc57a", "a7dd52e8a63b0289",
    "a8275acee630abf8", "aa83978b26f323f2", "ab5ac735fa322554", "ae69fddd8b86b21f", "af247f434a190df0", "b0cdcbfec541650a",
    "b24337c6751c7c7d", "b7eace0a77769605", "b80bdabeef73af0d", "b87a1345279598bf", "b8fa247d286c7af1", "b90ca87239c01a60",
    "b9f52f12730c527f", "ba1192ef8501cca0", "ba130789ad594767", "ba9023d42826855d", "bc4bbe92844d2e13", "bc632802b8d40f57",
    "bda108b69da55faa", "bfd6afe2e00475bc", "c1e6a9365ad8909d", "c4a4bcf058070f27", "c53f5836742d4d95", "c59082425d2e81c1",
    "c67110c3de2e5d70", "c676b8237b86ea77", "c6d2b45004203142", "c7849cebf8214887", "ca11d6f1f2831fa9", "cbb187a9dcb90aa1",
    "cdc6b1e5f22ffcd3", "ce210608a258b87b", "cf9376f772fbca02", "d15808074645eef4", "d1e4795cfb6b738c", "d2f47306b4fd8455",
    "d3f5b56864090521", "d8e1d56fda1fc8cb", "da14ee710006f472", "dba1a25b64f61cc0", "dcc360a3bafc44d6", "dd3d8e0a6ed6477c",
    "dd5a1e7dd56200a7", "de2885ccd0e73bfe", "df02923b486e9448", "e2cba6a8507373f1", "e34650ab3d0f93ff", "e3b7791047cec176",
    "e487aea7f842abfe", "e6f3bddaa17d9ef9", "e7bc698de58f732b", "e7f06d235dfb4a3b", "e80168904b6097ac", "e82de9660606caed",
    "e9315d347d8b6c73", "e943711d2b8379d0", "ea57803c84ee9605", "ea76ddecf4b79d34", "ea78942fcaa61db9", "eab51b08b2d5f850",
    "ee1f3714b7168c23", "eee09d1f1c3755ba", "efe1ca11bdc2e42f", "f12234d87c902f34", "f3134711166544a3", "f355dc28886208ca",
    "f6a52ea3d603ef4a", "f6fda772adfb02bd", "f7032653904b36fe", "f88c2e46487d3752", "f971c249379097db", "f974c8fb61820b79",
    "fa054c275be6d74a", "fa9e3aeee64cceb8", "fafa16d084db413e", "fbbe5e02feda2faa", "fbdc3c712a5eef3b", "fc16f9cf0b55d47c",
    "fd1c2b597c770053", "fe566b82827f05c9",
})

# ---------------------------------------------------------------------------------------
# Membership of the verification core
# ---------------------------------------------------------------------------------------

#: Every stem with this prefix is a core stem from the commit that creates it.
CORE_PREFIX = "_core_"
#: The core stem that may import the packet validator package.
PACKET_STEM = "_core_packets"
#: Third-party top-level packages any core code may import.
ALLOWED_THIRD_PARTY = ("tzdata", "yaml")
#: Third-party packages only the packet code may import.
PACKET_THIRD_PARTY = ("llm_wiki_engine",)

#: Effect-free stems that join the core whole and keep their names.
WHOLE_CORE_STEMS = (
    "_academic_identity",
    "_computation_contract",
    "_computation_expression",
    "_html_usability_profile",
    "_market_simulation",
    "_request_kinds",
    "_request_scope",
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

#: Calls that load a module named by one argument: (positional index, keyword name).
LOADERS = {
    "_workspace_module_loader.load_workspace_module": (1, "stem"),
    "builtins.__import__": (0, "name"),
    "importlib.__import__": (0, "name"),
    "importlib.import_module": (0, "name"),
    "runpy.run_module": (0, "mod_name"),
}
#: Calls that load or run code from something the analyser cannot name. Always an edge.
OPAQUE_LOADERS = (
    "builtins.eval",
    "builtins.exec",
    "importlib.machinery.ExtensionFileLoader",
    "importlib.machinery.SourceFileLoader",
    "importlib.machinery.SourcelessFileLoader",
    "importlib.reload",
    "importlib.util.module_from_spec",
    "importlib.util.spec_from_file_location",
    "importlib.util.spec_from_loader",
    "pkgutil.resolve_name",
    "runpy.run_path",
    "zipimport.zipimporter",
)
#: Builtins resolved when a bare name is not bound by the module.
_BUILTIN_LOADERS = frozenset({"__import__", "eval", "exec"})
_SYS_MODULES = "sys.modules"
_MODULE_SCOPE = "<module>"
#: Scope prefixes: code bound for the core, and code of a mixed stem that stays with the engine.
CORE_SIDE = "core:"
ENGINE_SIDE = "engine:"
_DYNAMIC = "<dynamic>"
_TEXT_LIMIT = 80

Edge = tuple[str, str, str]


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

    def checked(self, siblings: Iterable[str]) -> list[str]:
        return sorted(stem for stem in siblings if self.is_whole(stem) or stem in self.split)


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


# ---------------------------------------------------------------------------------------
# The analyser
# ---------------------------------------------------------------------------------------


def _text(node: ast.AST | None) -> str:
    if node is None:
        return ""
    rendered = ast.unparse(node)
    return rendered if len(rendered) <= _TEXT_LIMIT else rendered[: _TEXT_LIMIT - 3] + "..."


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
        return [name for target in statement.targets for name in _bound_names(target)]
    if isinstance(statement, (ast.AnnAssign, ast.AugAssign)):
        return _bound_names(statement.target)
    if isinstance(statement, ast.TypeAlias):
        return _bound_names(statement.name)
    return []


@dataclass
class StemFacts:
    """What one stem's source says, without running it."""

    stem: str
    tree: ast.Module
    #: Local name -> dotted origin, from every import anywhere in the stem and its top-level defs.
    aliases: dict[str, str] = field(default_factory=dict)
    #: Module-level import binding -> (module, imported name or None for a module).
    providers: dict[str, tuple[str, str | None]] = field(default_factory=dict)
    import_nodes: list[ast.stmt] = field(default_factory=list)
    star_imports: list[ast.ImportFrom] = field(default_factory=list)
    module_nodes: list[ast.AST] = field(default_factory=list)
    units: dict[str, list[ast.AST]] = field(default_factory=dict)
    name_labels: dict[str, set[str]] = field(default_factory=dict)
    functions: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = field(default_factory=dict)
    values: dict[str, ast.expr] = field(default_factory=dict)
    wrappers: dict[str, tuple[int | None, str] | None] = field(default_factory=dict)
    opaque: dict[str, bool] = field(default_factory=dict)

    @classmethod
    def parse(cls, stem: str, source: str) -> StemFacts:
        facts = cls(stem=stem, tree=ast.parse(source, filename=f"{stem}.py"))
        for node in ast.walk(facts.tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    local = alias.asname or alias.name.split(".")[0]
                    facts.aliases[local] = alias.name if alias.asname else local
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                for alias in node.names:
                    if alias.name != "*":
                        facts.aliases[alias.asname or alias.name] = f"{node.module}.{alias.name}"
        facts._walk_module(facts.tree.body)
        return facts

    def _walk_module(self, body: list[ast.stmt]) -> None:
        for statement in body:
            if isinstance(statement, (ast.Import, ast.ImportFrom)):
                self.import_nodes.append(statement)
                self._provide(statement)
            elif isinstance(statement, (ast.If, ast.While)):
                self.module_nodes.append(statement.test)
                self._walk_module(statement.body)
                self._walk_module(statement.orelse)
            elif isinstance(statement, (ast.For, ast.AsyncFor)):
                self.module_nodes.extend((statement.target, statement.iter))
                self._walk_module(statement.body)
                self._walk_module(statement.orelse)
            elif isinstance(statement, (ast.With, ast.AsyncWith)):
                self.module_nodes.extend(statement.items)
                self._walk_module(statement.body)
            elif isinstance(statement, (ast.Try, ast.TryStar)):
                self._walk_module(statement.body)
                for handler in statement.handlers:
                    if handler.type is not None:
                        self.module_nodes.append(handler.type)
                    self._walk_module(handler.body)
                self._walk_module(statement.orelse)
                self._walk_module(statement.finalbody)
            else:
                names = _statement_names(statement)
                if not names:
                    self.module_nodes.append(statement)
                    continue
                label = ",".join(sorted(set(names)))
                self.units.setdefault(label, []).append(statement)
                for name in names:
                    self.name_labels.setdefault(name, set()).add(label)
                if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self.functions[statement.name] = statement
                    self.aliases.setdefault(statement.name, f"{self.stem}.{statement.name}")
                elif isinstance(statement, ast.ClassDef):
                    self.aliases.setdefault(statement.name, f"{self.stem}.{statement.name}")
                elif isinstance(statement, ast.Assign) and len(names) == 1 and len(statement.targets) == 1:
                    self.values[names[0]] = statement.value

    def _provide(self, statement: ast.Import | ast.ImportFrom) -> None:
        if isinstance(statement, ast.Import):
            for alias in statement.names:
                if alias.asname:
                    self.providers[alias.asname] = (alias.name, None)
                else:
                    top = alias.name.split(".")[0]
                    self.providers[top] = (top, None)
            return
        module = "." * statement.level + (statement.module or "")
        for alias in statement.names:
            if alias.name == "*":
                self.star_imports.append(statement)
            else:
                self.providers[alias.asname or alias.name] = (module, alias.name)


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


def _parameters(function: ast.FunctionDef | ast.AsyncFunctionDef) -> tuple[list[str], set[str]]:
    arguments = function.args
    positional = [arg.arg for arg in (*arguments.posonlyargs, *arguments.args)]
    return positional, set(positional) | {arg.arg for arg in arguments.kwonlyargs}


def _rebound(function: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    return {node.id for node in ast.walk(function) if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load)}


def _literal(node: ast.expr | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


class TreeAnalysis:
    """Edges out of the core for one script tree, given its stem names and a source reader."""

    def __init__(self, siblings: Iterable[str], read: Callable[[str], str], membership: Membership):
        self.siblings = frozenset(siblings)
        self.read = read
        self.membership = membership
        self._facts: dict[str, StemFacts] = {}

    def facts(self, stem: str) -> StemFacts:
        if stem not in self._facts:
            self._facts[stem] = StemFacts.parse(stem, self.read(stem))
        return self._facts[stem]

    # -- classification --------------------------------------------------------------

    def forbidden(self, module: str, packet: bool) -> bool:
        if module.startswith("."):
            return True
        top = module.split(".")[0]
        if top in self.siblings:
            return not self.membership.is_whole(top)
        if top.startswith(self.membership.prefix):
            return True  # a core stem that is not in this tree cannot be what gets imported
        if top == "__future__" or top in sys.stdlib_module_names or top in self.membership.allowed:
            return False
        if top in self.membership.packet_only:
            return not packet
        return True

    def is_core_module(self, module: str) -> bool:
        return module in self.siblings and self.membership.is_whole(module)

    # -- loaders ---------------------------------------------------------------------

    def qualified(self, node: ast.AST, facts: StemFacts) -> str | None:
        parts: list[str] = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if not isinstance(node, ast.Name):
            return None
        base = facts.aliases.get(node.id)
        if base is None:
            if node.id not in _BUILTIN_LOADERS:
                return None
            base = f"builtins.{node.id}"
        return ".".join([base, *reversed(parts)])

    def loader_spec(self, qualname: str | None) -> tuple[int | None, str] | None:
        if qualname is None:
            return None
        if qualname in LOADERS:
            return LOADERS[qualname]
        module, _, name = qualname.rpartition(".")
        if module not in self.siblings:
            return None
        return self.wrapper_spec(self.facts(module), name)

    def wrapper_spec(self, facts: StemFacts, name: str) -> tuple[int | None, str] | None:
        """A top-level function that hands one of its own parameters to a loader is a loader.

        Its call sites are resolved like loader calls. The forwarding call inside it is still
        an unresolved edge of the function itself: anything outside the core may call it.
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
            spec = self.loader_spec(self.qualified(node.func, facts))
            argument = _call_argument(node, spec) if spec else None
            if isinstance(argument, ast.Name) and argument.id in parameters and argument.id not in rebound:
                index = positional.index(argument.id) if argument.id in positional else None
                facts.wrappers[name] = (index, argument.id)
                return facts.wrappers[name]
        return None

    def opaque(self, qualname: str | None) -> bool:
        """A core-stem function that loads something its callers cannot name, other than a plain wrapper.

        Its own unresolved load is already an edge of its scope; this makes each new call site of it
        an edge as well. A function in an engine stem needs no such marking: importing it is the edge.
        """

        if qualname is None:
            return False
        if qualname in OPAQUE_LOADERS:
            return True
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
        for node in ast.walk(function):
            if isinstance(node, ast.Call):
                inner = self.qualified(node.func, facts)
                spec = self.loader_spec(inner)
                if (spec is not None and _literal(_call_argument(node, spec)) is None) or self.opaque(inner):
                    facts.opaque[name] = True
                    return True
        return False

    # -- re-exports ------------------------------------------------------------------

    def origins(self, stem: str, name: str, seen: frozenset[tuple[str, str]] = frozenset()) -> list[tuple[str, str | None]]:
        """Where a core stem's module-level ``name`` really comes from, if it is a re-export."""

        if (stem, name) in seen or not self.is_core_module(stem):
            return []
        seen = seen | {(stem, name)}
        facts = self.facts(stem)
        if name in facts.providers:
            module, imported = facts.providers[name]
            if imported is not None and self.is_core_module(module):
                return self.origins(module, imported, seen)
            return [(module, imported)]
        value = facts.values.get(name)
        if isinstance(value, ast.Name):
            return self.origins(stem, value.id, seen)
        if isinstance(value, ast.Attribute) and isinstance(value.value, ast.Name):
            found = []
            for module, imported in self.origins(stem, value.value.id, seen):
                if imported is None and self.is_core_module(module):
                    found.extend(self.origins(module, value.attr, seen))
                else:
                    found.append((module, f"{imported}.{value.attr}" if imported else value.attr))
            return found
        if isinstance(value, ast.Call):
            spec = self.loader_spec(self.qualified(value.func, facts))
            target = _literal(_call_argument(value, spec)) if spec else None
            if target is not None:
                return [(target, None)]
        return []

    def relayed(self, stem: str, name: str, packet: bool) -> set[str]:
        found = set()
        for module, imported in self.origins(stem, name):
            if self.forbidden(module, packet):
                found.add(f"{module}.{imported} via {stem}" if imported else f"{module} via {stem}")
        return found

    # -- scanning --------------------------------------------------------------------

    def import_targets(self, node: ast.Import | ast.ImportFrom, facts: StemFacts, packet: bool) -> set[str]:
        found = set()
        if isinstance(node, ast.Import):
            for alias in node.names:
                if self.forbidden(alias.name, packet):
                    found.add(alias.name)
            return found
        module = "." * node.level + (node.module or "")
        for alias in node.names:
            if self.forbidden(module, packet):
                found.add(f"{module}{alias.name}" if module.endswith(".") else f"{module}.{alias.name}")
            elif node.level == 0 and self.is_core_module(module):
                if alias.name == "*":
                    for name in sorted(self.facts(module).providers):
                        found |= self.relayed(module, name, packet)
                else:
                    found |= self.relayed(module, alias.name, packet)
        return found

    def scan(self, nodes: Iterable[ast.AST], facts: StemFacts, packet: bool) -> set[str]:
        """Every forbidden target reached by these nodes, at any nesting depth."""

        found: set[str] = set()
        walked = [inner for node in nodes for inner in ast.walk(node)]
        called = {id(node.func) for node in walked if isinstance(node, ast.Call)}
        for node in walked:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                found |= self.import_targets(node, facts, packet)
            elif isinstance(node, ast.Call):
                found |= self._call_targets(node, facts, packet)
            elif isinstance(node, ast.Subscript) and self.qualified(node.value, facts) == _SYS_MODULES:
                target = _literal(node.slice)
                if target is None:
                    found.add(f"{_DYNAMIC} sys.modules[{_text(node.slice)}]")
                elif self.forbidden(target, packet):
                    found.add(target)
            if isinstance(node, (ast.Name, ast.Attribute)) and id(node) not in called:
                qualname = self.qualified(node, facts)
                loads = self.loader_spec(qualname) is not None or self.opaque(qualname)
                if loads and not isinstance(getattr(node, "ctx", None), ast.Store):
                    found.add(f"{_DYNAMIC} {qualname} used as a value")
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                origin = facts.aliases.get(node.value.id)
                if origin is not None and self.is_core_module(origin):
                    found |= self.relayed(origin, node.attr, packet)
        return found

    def _call_targets(self, call: ast.Call, facts: StemFacts, packet: bool) -> set[str]:
        qualname = self.qualified(call.func, facts)
        if qualname is None:
            return set()
        if qualname in OPAQUE_LOADERS:
            return {f"{_DYNAMIC} {qualname}({_text(call.args[0] if call.args else None)})"}
        module, _, method = qualname.rpartition(".")
        if module == _SYS_MODULES and method in {"get", "pop", "setdefault"}:
            target = _literal(call.args[0] if call.args else None)
            if target is None:
                return {f"{_DYNAMIC} {qualname}({_text(call.args[0] if call.args else None)})"}
            return {target} if self.forbidden(target, packet) else set()
        spec = self.loader_spec(qualname)
        if spec is not None:
            argument = _call_argument(call, spec)
            target = _literal(argument)
            if target is not None:
                return {target} if self.forbidden(target, packet) else set()
            return {f"{_DYNAMIC} {qualname}({_text(argument)})"}
        if self.opaque(qualname):
            arguments = ", ".join(_text(arg) for arg in (*call.args, *(item.value for item in call.keywords)))
            return {f"{_DYNAMIC} {qualname}({arguments})"}
        return set()

    # -- per stem --------------------------------------------------------------------

    def stem_edges(self, stem: str) -> set[Edge]:
        """Edges of one stem. The scope says which side the code is bound for: ``core:`` or ``engine:``."""

        facts = self.facts(stem)
        split = self.membership.split.get(stem)
        if split is None:
            packet = stem == self.membership.packet_stem
            module_scope = f"{CORE_SIDE}{_MODULE_SCOPE}"
            edges = {(stem, module_scope, target) for target in self.scan(facts.import_nodes, facts, packet)}
            edges |= {(stem, module_scope, target) for target in self.scan(facts.module_nodes, facts, packet)}
            for label, nodes in facts.units.items():
                edges |= {(stem, f"{CORE_SIDE}{label}", target) for target in self.scan(nodes, facts, packet)}
            return edges
        core_labels, edges = self.closure(facts, split.core, split.engine)
        packet_labels, _ = self.closure(facts, split.packet, split.engine)
        engine_used: set[str] = set()
        for label, nodes in facts.units.items():
            if label not in core_labels:
                engine_used |= self.references(nodes) & set(facts.providers)
                edges |= {(stem, f"{ENGINE_SIDE}{label}", t) for t in self.scan(nodes, facts, False)}
                continue
            packet = label in packet_labels
            targets = self.scan(nodes, facts, packet)
            for name in self.references(nodes) & set(facts.providers):
                targets |= self.provided(facts, name, packet)
            edges |= {(stem, f"{CORE_SIDE}{label}", target) for target in targets}
        # Module-level imports count once for the engine half when engine code, module-level code or
        # nothing uses them; each core name that uses one carries its own edge above.
        core_used = {name for label in core_labels for name in self.references(facts.units[label])}
        rest = self.scan(facts.module_nodes, facts, False)
        for name in sorted(set(facts.providers)):
            if name in engine_used or name not in core_used:
                rest |= self.provided(facts, name, False)
        edges |= {(stem, f"{ENGINE_SIDE}{_MODULE_SCOPE}", target) for target in rest}
        # A star import cannot be attributed to the names that use it, so it counts against the core.
        for statement in facts.star_imports:
            edges |= {(stem, f"{CORE_SIDE}{_MODULE_SCOPE}", t) for t in self.import_targets(statement, facts, False)}
        return edges

    def provided(self, facts: StemFacts, name: str, packet: bool) -> set[str]:
        """The forbidden targets behind one module-level import binding of a stem."""

        module, imported = facts.providers[name]
        if self.forbidden(module, packet):
            return {f"{module}.{imported}" if imported else module}
        if imported is not None and self.is_core_module(module):
            return self.relayed(module, imported, packet)
        return set()

    @staticmethod
    def references(nodes: Iterable[ast.AST]) -> set[str]:
        return {
            inner.id
            for node in nodes
            for inner in ast.walk(node)
            if isinstance(inner, ast.Name) and not isinstance(inner.ctx, ast.Store)
        }

    def closure(self, facts: StemFacts, seeds: Iterable[str], engine: frozenset[str]) -> tuple[set[str], set[Edge]]:
        """Labels a set of names reaches inside its stem, and its references to engine names."""

        labels: set[str] = set()
        edges: set[Edge] = set()
        pending = [label for name in sorted(seeds) for label in sorted(facts.name_labels.get(name, ()))]
        while pending:
            label = pending.pop()
            if label in labels:
                continue
            labels.add(label)
            for name in sorted(self.references(facts.units[label])):
                if name in engine and name in facts.name_labels:
                    edges.add((facts.stem, f"{CORE_SIDE}{label}", f"{facts.stem}.{name}"))
                elif name in facts.name_labels:
                    pending.extend(sorted(facts.name_labels[name] - labels))
        return labels, edges

    def edges(self) -> frozenset[Edge]:
        found: set[Edge] = set()
        for stem in self.membership.checked(self.siblings):
            found |= self.stem_edges(stem)
        return frozenset(found)


def analyse_directory(directory: Path, membership: Membership = MEMBERSHIP) -> frozenset[Edge]:
    siblings = {path.stem for path in directory.glob("*.py")}
    return TreeAnalysis(siblings, lambda stem: (directory / f"{stem}.py").read_text(encoding="utf-8"), membership).edges()


def analyse_sources(sources: Mapping[str, str], membership: Membership) -> frozenset[Edge]:
    return TreeAnalysis(sources, sources.__getitem__, membership).edges()


@functools.cache
def tree_analysis(relative: str) -> TreeAnalysis:
    directory = REPO_ROOT / relative
    siblings = {path.stem for path in directory.glob("*.py")}
    return TreeAnalysis(siblings, lambda stem: (directory / f"{stem}.py").read_text(encoding="utf-8"), MEMBERSHIP)


@functools.cache
def tree_edges(relative: str) -> frozenset[Edge]:
    return tree_analysis(relative).edges()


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


def parse_baseline(text: str) -> tuple[Edge, ...]:
    try:
        document = json.loads(text, object_pairs_hook=_unique_keys)
    except json.JSONDecodeError as error:
        raise BaselineInvalid(f"not JSON: {error}") from error
    if not isinstance(document, dict) or set(document) != {"format", "version", "basis", "edges"}:
        raise BaselineInvalid("expected exactly the keys format, version, basis and edges")
    if document["format"] != BASELINE_FORMAT or document["version"] != BASELINE_FORMAT_VERSION:
        raise BaselineInvalid(f"unknown format {document['format']!r} version {document['version']!r}")
    if document["basis"] != BASIS_COMMIT:
        raise BaselineInvalid(f"basis {document['basis']!r} is not {BASIS_COMMIT}")
    edges = document["edges"]
    if not isinstance(edges, list) or not all(
        isinstance(entry, list) and len(entry) == 3 and all(isinstance(part, str) and part for part in entry)
        for entry in edges
    ):
        raise BaselineInvalid("edges must be a list of [stem, scope, target] string triples")
    entries = tuple(tuple(entry) for entry in edges)
    if list(entries) != sorted(set(entries)):
        raise BaselineInvalid("edges must be sorted and unique")
    if text != render_baseline(entries):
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


def ratchet_failures(found: Iterable[Edge], entries: Iterable[Edge], tree: str) -> list[str]:
    found, entries = set(found), set(entries)
    failures = [
        f"{tree}: new import out of the verification core: {list(edge)}. Remove the import or move the code "
        f"engine-side; {BASELINE_RELATIVE} only shrinks."
        for edge in sorted(found - entries)
    ]
    failures += [
        f"{tree}: {list(edge)} is no longer in the code. Delete this entry from {BASELINE_RELATIVE} "
        f"and lower BASELINE_CEILING in {MODULE_RELATIVE}."
        for edge in sorted(entries - found)
    ]
    return failures


def tree_differences(first: Iterable[Edge], second: Iterable[Edge], names: tuple[str, str] = TREES) -> list[str]:
    first, second = set(first), set(second)
    return [f"only in {names[0]}: {list(edge)}" for edge in sorted(first - second)] + [
        f"only in {names[1]}: {list(edge)}" for edge in sorted(second - first)
    ]


# ---------------------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------------------


def _git(*args: str, stdin: bytes | None = None) -> bytes | None:
    try:
        completed = subprocess.run(
            ["git", *args], cwd=REPO_ROOT, input=stdin, capture_output=True, timeout=60, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return completed.stdout if completed.returncode == 0 else None


def git_tree_analysis(commit: str, relative: str, membership: Membership) -> TreeAnalysis | None:
    listing = _git("ls-tree", "--name-only", f"{commit}:{relative}")
    if listing is None:
        return None
    siblings = {name[:-3] for name in listing.decode("utf-8").splitlines() if name.endswith(".py")}
    blobs = _git_blobs(commit, [f"{relative}/{stem}.py" for stem in sorted(siblings)])
    return TreeAnalysis(siblings, lambda stem: blobs[f"{relative}/{stem}.py"], membership)


def _git_blobs(commit: str, paths: list[str]) -> dict[str, str]:
    output = _git("cat-file", "--batch", stdin="".join(f"{commit}:{path}\n" for path in paths).encode("utf-8"))
    if output is None:
        raise RuntimeError(f"git cat-file failed at {commit}")
    blobs, offset = {}, 0
    for path in paths:
        header_end = output.index(b"\n", offset)
        header = output[offset:header_end].split()
        if header[-1] == b"missing":
            raise RuntimeError(f"{path} missing at {commit}")
        size = int(header[2])
        blobs[path] = output[header_end + 1 : header_end + 1 + size].decode("utf-8")
        offset = header_end + 1 + size + 1
    return blobs


def module_constants(source: str) -> dict[str, Any]:
    """The literal constants a copy of this module declares, read without running it."""

    wanted = {
        "ALLOWED_THIRD_PARTY",
        "BASELINE_CEILING",
        "BASIS_COMMIT",
        "CORE_PREFIX",
        "FROZEN_ENTRY_DIGESTS",
        "LOADERS",
        "OPAQUE_LOADERS",
        "PACKET_STEM",
        "PACKET_THIRD_PARTY",
        "SPLIT_STEMS",
        "TREES",
        "WHOLE_CORE_STEMS",
    }
    found: dict[str, Any] = {}
    for statement in ast.parse(source).body:
        if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
            target = statement.targets[0]
            if isinstance(target, ast.Name) and target.id in wanted:
                value = statement.value
                if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == "frozenset":
                    found[target.id] = frozenset(ast.literal_eval(value.args[0])) if value.args else frozenset()
                else:
                    found[target.id] = ast.literal_eval(value)
    return found


def current_constants() -> dict[str, Any]:
    return module_constants(Path(__file__).read_text(encoding="utf-8"))


def loosening_failures(
    old: Mapping[str, Any],
    new: Mapping[str, Any],
    old_entries: Iterable[Edge],
    new_entries: Iterable[Edge],
    defined: Callable[[str, str | None], bool],
) -> list[str]:
    """What the branch loosened since it left the default branch.

    ``defined(stem, None)`` says whether a stem exists in the template tree now, and
    ``defined(stem, name)`` whether the stem still defines that top-level name. Membership may
    lose a stem or a name only once the code no longer has it there.
    """

    failures = []
    for name in ("BASIS_COMMIT", "CORE_PREFIX", "PACKET_STEM", "TREES"):
        if old.get(name) != new.get(name):
            failures.append(f"{name} changed from {old.get(name)!r} to {new.get(name)!r}")
    for name in ("ALLOWED_THIRD_PARTY", "PACKET_THIRD_PARTY"):
        if extra := set(new.get(name, ())) - set(old.get(name, ())):
            failures.append(f"{name} gained {sorted(extra)}")
    for name in ("LOADERS", "OPAQUE_LOADERS"):
        if lost := set(old.get(name, ())) - set(new.get(name, ())):
            failures.append(f"{name} lost {sorted(lost)}")
    if new.get("LOADERS") is not None and old.get("LOADERS") is not None:
        for key in set(old["LOADERS"]) & set(new["LOADERS"]):
            if old["LOADERS"][key] != new["LOADERS"][key]:
                failures.append(f"LOADERS[{key!r}] changed")
    if new.get("BASELINE_CEILING", 0) > old.get("BASELINE_CEILING", 0):
        failures.append(f"BASELINE_CEILING rose from {old.get('BASELINE_CEILING')} to {new.get('BASELINE_CEILING')}")
    if extra := set(new.get("FROZEN_ENTRY_DIGESTS", ())) - set(old.get("FROZEN_ENTRY_DIGESTS", ())):
        failures.append(f"FROZEN_ENTRY_DIGESTS gained {sorted(extra)}")
    if extra := set(new_entries) - set(old_entries):
        failures.append(f"baseline gained entries: {sorted(map(list, extra))}")
    prefix = new.get("CORE_PREFIX", CORE_PREFIX)
    new_whole = set(new.get("WHOLE_CORE_STEMS", ()))
    new_split = new.get("SPLIT_STEMS", {})
    for stem in sorted(set(old.get("WHOLE_CORE_STEMS", ())) - new_whole):
        if not stem.startswith(prefix) and defined(stem, None):
            failures.append(f"{stem} left the core while it still exists")
    for stem, parts in sorted(old.get("SPLIT_STEMS", {}).items()):
        if stem in new_whole or stem.startswith(prefix):
            continue
        kept = set(new_split.get(stem, {}).get("core", ()))
        for name in sorted(set(parts.get("core", ())) - kept):
            if defined(stem, name):
                failures.append(f"{stem}.{name} left the core while {stem} still defines it")
        if extra := set(new_split.get(stem, {}).get("packet", ())) - set(parts.get("packet", ())):
            failures.append(f"{stem} packet names gained {sorted(extra)}")
    return failures


# ---------------------------------------------------------------------------------------
# The guard on the real trees
# ---------------------------------------------------------------------------------------


@functools.cache
def baseline_entries() -> tuple[Edge, ...]:
    return parse_baseline(BASELINE_PATH.read_text(encoding="utf-8"))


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
    differences = tree_differences(tree_edges(TREES[0]), tree_edges(TREES[1]))
    assert not differences, "\n".join(differences)


@pytest.mark.parametrize("tree", TREES)
def test_membership_names_exist(tree):
    analysis = tree_analysis(tree)
    missing = [stem for stem in (*WHOLE_CORE_STEMS, *SPLIT_STEMS) if stem not in analysis.siblings]
    for stem, parts in SPLIT_STEMS.items():
        if stem in analysis.siblings:
            labels = analysis.facts(stem).name_labels
            missing += [f"{stem}.{name}" for name in parts["core"] if name not in labels]
    assert not missing, (
        f"core members no longer defined: {missing}. A name that moved to a {CORE_PREFIX}* stem leaves "
        "SPLIT_STEMS; a stem that is gone leaves its list."
    )


def test_membership_is_consistent():
    assert not set(WHOLE_CORE_STEMS) & set(SPLIT_STEMS)
    assert not any(stem.startswith(CORE_PREFIX) for stem in SPLIT_STEMS)
    for stem, parts in SPLIT_STEMS.items():
        assert set(parts) == {"core", "engine", "packet"}, stem
        assert not set(parts["core"]) & set(parts["engine"]), stem
        assert set(parts["packet"]) <= set(parts["core"]), stem


def test_every_vectored_stem_is_placed():
    """Each stem with conformance vectors is core, split, or a named engine-side exception."""

    engine_side = {"_packet_engine"}  # owns the installed-package check; the packet stem will import the package
    vectored = {path.name.removesuffix(".cases.py") for path in (REPO_ROOT / "tests/fixtures/core-conformance").glob("*.cases.py")}
    assert vectored, "no conformance vectors found"
    unplaced = vectored - set(WHOLE_CORE_STEMS) - set(SPLIT_STEMS) - engine_side
    assert not unplaced


def test_baseline_entries_are_edges_of_the_basis_tree():
    if _git("cat-file", "-e", f"{BASIS_COMMIT}^{{commit}}") is None:
        pytest.skip(f"basis {BASIS_COMMIT[:12]} is not in this checkout's history (shallow clone)")
    analysis = git_tree_analysis(BASIS_COMMIT, SOURCE_TREE, MEMBERSHIP)
    assert analysis is not None
    missing = sorted(set(baseline_entries()) - analysis.edges())
    assert not missing, f"entries that are not edges at {BASIS_COMMIT[:12]}: {missing}"


def test_nothing_loosened_since_the_default_branch():
    if _git("rev-parse", "--verify", "--quiet", f"{DEFAULT_REF}^{{commit}}") is None:
        pytest.skip(f"{DEFAULT_REF} is not available in this checkout")
    merge_base = _git("merge-base", "HEAD", DEFAULT_REF)
    if merge_base is None:
        pytest.skip(f"no merge base with {DEFAULT_REF} (shallow clone)")
    base = merge_base.decode("ascii").strip()
    if _git("cat-file", "-e", f"{base}:{MODULE_RELATIVE}") is None:
        pytest.skip(f"the guard is not on {DEFAULT_REF} at the merge base yet")
    blobs = _git_blobs(base, [MODULE_RELATIVE, BASELINE_RELATIVE])
    analysis = tree_analysis(SOURCE_TREE)

    def defined(stem: str, name: str | None) -> bool:
        if stem not in analysis.siblings:
            return False
        return name is None or name in analysis.facts(stem).name_labels

    failures = loosening_failures(
        module_constants(blobs[MODULE_RELATIVE]),
        current_constants(),
        parse_baseline(blobs[BASELINE_RELATIVE]),
        baseline_entries(),
        defined,
    )
    assert not failures, "\n".join(failures)


def _writes(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name):
        return func.id == "open"
    if not isinstance(func, ast.Attribute):
        return False
    if func.attr == "replace":
        return len(node.args) == 1  # Path.replace(target); str.replace takes two
    return func.attr in {"write_text", "write_bytes", "touch", "unlink", "rename", "mkdir", "dump", "rmtree"}


def test_nothing_writes_the_baseline():
    """No code here writes outside a test's own ``tmp_path``, and no other module names the baseline."""

    own = Path(__file__).resolve()
    tree = ast.parse(own.read_text(encoding="utf-8"))
    writers = []
    for statement in tree.body:
        if isinstance(statement, ast.FunctionDef) and "tmp_path" in _parameters(statement)[1]:
            continue
        writers += [f"line {node.lineno}" for node in ast.walk(statement) if _writes(node)]
    assert writers == []
    needle = Path(BASELINE_RELATIVE).parent.name
    roots = [REPO_ROOT / "tests", REPO_ROOT / "tools", REPO_ROOT / "src"]
    others = sorted(
        path.relative_to(REPO_ROOT).as_posix()
        for root in roots
        for path in (root.glob("*.py") if root.name == "tests" else root.rglob("*.py"))
        if path.resolve() != own and needle in path.read_text(encoding="utf-8")
    )
    assert others == []


def test_self_writer_scan_sees_writes(tmp_path):
    for source in ("open('x', 'w')", "p.write_text('x')", "p.replace(q)", "json.dump(d, f)", "p.unlink()"):
        assert _writes(ast.parse(source).body[0].value), source
    assert not _writes(ast.parse("'ab'.replace('a', 'b')").body[0].value)
    assert not _writes(ast.parse("p.read_text()").body[0].value)


# ---------------------------------------------------------------------------------------
# Self-tests: each mechanism goes red on a synthetic tree, and stays green without the change
# ---------------------------------------------------------------------------------------

LOADER_SOURCE = "def load_workspace_module(script_dir, stem, *, cache=None):\n    return None\n"
TOP = f"{CORE_SIDE}{_MODULE_SCOPE}"
ENGINE_TOP = f"{ENGINE_SIDE}{_MODULE_SCOPE}"
IMPORTS_LOADER = ("_core_a", TOP, "_workspace_module_loader.load_workspace_module")


def core(label: str) -> str:
    return f"{CORE_SIDE}{label}"


def synthetic(split=None, **extra) -> Membership:
    return membership_from(["_core_a", "_core_b"], split or {}, **extra)


def edges_of(sources: Mapping[str, str], membership: Membership | None = None) -> set[Edge]:
    tree = {"_workspace_module_loader": LOADER_SOURCE, "_engine": "X = 1\n", **sources}
    return set(analyse_sources(tree, membership or synthetic()))


def test_self_top_level_sibling_import_is_an_edge():
    assert edges_of({"_core_a": "import json\n"}) == set()
    assert edges_of({"_core_a": "import json\nfrom _engine import X\n"}) == {("_core_a", TOP, "_engine.X")}
    assert edges_of({"_core_a": "import _engine\n"}) == {("_core_a", TOP, "_engine")}


def test_self_import_in_a_nested_function_is_an_edge_of_its_top_level_scope():
    clean = "def outer():\n    def inner():\n        return 1\n    return inner\n"
    nested = "def outer():\n    def inner():\n        import _engine\n        return _engine\n    return inner\n"
    assert edges_of({"_core_a": clean}) == set()
    assert edges_of({"_core_a": nested}) == {("_core_a", core("outer"), "_engine")}
    in_class = "class K:\n    def m(self):\n        from _engine import X\n        return X\n"
    assert edges_of({"_core_a": in_class}) == {("_core_a", core("K"), "_engine.X")}
    in_branch = "import sys\nif sys.platform:\n    try:\n        import _engine\n    except ImportError:\n        pass\n"
    assert edges_of({"_core_a": in_branch}) == {("_core_a", TOP, "_engine")}


def test_self_moving_an_import_between_scopes_changes_the_edge():
    before = edges_of({"_core_a": "import _engine\ndef f():\n    return _engine.X\n"})
    after = edges_of({"_core_a": "def f():\n    import _engine\n    return _engine.X\n"})
    assert before == {("_core_a", TOP, "_engine")}
    assert after == {("_core_a", core("f"), "_engine")}
    assert len(ratchet_failures(after, before, "t")) == 2


def test_self_import_module_and_dunder_import():
    allowed = "import importlib\ndef f():\n    return importlib.import_module('json')\n"
    literal = "import importlib\ndef f():\n    return importlib.import_module('_engine')\n"
    aliased = "from importlib import import_module as im\ndef f():\n    return im(name='_engine')\n"
    dunder = "def f():\n    return __import__('_engine')\n"
    assert edges_of({"_core_a": allowed}) == set()
    for source in (literal, aliased, dunder):
        assert edges_of({"_core_a": source}) == {("_core_a", core("f"), "_engine")}, source


def test_self_unresolvable_dynamic_import_is_an_edge():
    computed = "import importlib\ndef f(name):\n    return importlib.import_module(name)\n"
    assert edges_of({"_core_a": computed}) == {("_core_a", core("f"), "<dynamic> importlib.import_module(name)")}
    dunder = "def f(name):\n    return __import__(name)\n"
    assert edges_of({"_core_a": dunder}) == {("_core_a", core("f"), "<dynamic> builtins.__import__(name)")}
    executed = "def f(text):\n    exec(text)\n"
    assert edges_of({"_core_a": executed}) == {("_core_a", core("f"), "<dynamic> builtins.exec(text)")}
    spec = "import importlib.util\ndef f(p):\n    return importlib.util.spec_from_file_location('m', p)\n"
    assert edges_of({"_core_a": spec}) == {
        ("_core_a", core("f"), "<dynamic> importlib.util.spec_from_file_location('m')")
    }
    modules = "import sys\ndef f(k):\n    return sys.modules[k], sys.modules.get('_engine'), sys.modules['json']\n"
    assert edges_of({"_core_a": modules}) == {
        ("_core_a", core("f"), "<dynamic> sys.modules[k]"),
        ("_core_a", core("f"), "_engine"),
    }
    passed = "import importlib\ndef f(apply):\n    return apply(importlib.import_module)\n"
    assert edges_of({"_core_a": passed}) == {("_core_a", core("f"), "<dynamic> importlib.import_module used as a value")}


def test_self_workspace_loader_calls_resolve_or_fail():
    head = "from pathlib import Path\nfrom _workspace_module_loader import load_workspace_module\n"
    literal = head + "def f():\n    return load_workspace_module(Path('.'), '_engine')\n"
    keyword = head + "def f():\n    return load_workspace_module(Path('.'), stem='_core_b')\n"
    computed = head + "def f(s):\n    return load_workspace_module(Path('.'), s)\n"
    assert edges_of({"_core_a": head, "_core_b": ""}) == {IMPORTS_LOADER}
    assert edges_of({"_core_a": literal, "_core_b": ""}) == {IMPORTS_LOADER, ("_core_a", core("f"), "_engine")}
    assert edges_of({"_core_a": keyword, "_core_b": ""}) == {IMPORTS_LOADER}
    assert edges_of({"_core_a": computed}) == {
        IMPORTS_LOADER,
        ("_core_a", core("f"), "<dynamic> _workspace_module_loader.load_workspace_module(s)"),
    }
    module_level = head + "ENGINE = load_workspace_module(Path('.'), '_engine')\n"
    assert edges_of({"_core_a": module_level}) == {IMPORTS_LOADER, ("_core_a", core("ENGINE"), "_engine")}


WRAPPER = (
    "from pathlib import Path\nfrom _workspace_module_loader import load_workspace_module\n"
    "_CACHE = {}\n"
    "def sibling(name):\n"
    "    if name not in _CACHE:\n"
    "        _CACHE[name] = load_workspace_module(Path('.'), name)\n"
    "    return _CACHE[name]\n"
)


def test_self_loader_wrappers_are_loaders_wherever_they_are_defined():
    forwarding = ("_core_b", core("sibling"), "<dynamic> _workspace_module_loader.load_workspace_module(name)")
    base = edges_of({"_core_b": WRAPPER})
    assert base == {("_core_b", TOP, "_workspace_module_loader.load_workspace_module"), forwarding}
    local = WRAPPER + "def f():\n    return sibling('_engine')\n"
    assert edges_of({"_core_b": local}) - base == {("_core_b", core("f"), "_engine")}
    allowed = WRAPPER + "def f():\n    return sibling('_core_a')\n"
    assert edges_of({"_core_b": allowed, "_core_a": ""}) - base == set()
    computed = WRAPPER + "def f(x):\n    y = x\n    return sibling(y)\n"
    assert edges_of({"_core_b": computed}) - base == {("_core_b", core("f"), "<dynamic> _core_b.sibling(y)")}
    passed = WRAPPER + "def f(apply):\n    return apply(sibling)\n"
    assert edges_of({"_core_b": passed}) - base == {("_core_b", core("f"), "<dynamic> _core_b.sibling used as a value")}
    imported = "from _core_b import sibling\ndef g():\n    return sibling('_engine')\n"
    assert edges_of({"_core_b": WRAPPER, "_core_a": imported}) - base == {("_core_a", core("g"), "_engine")}
    chained = "from _core_b import sibling\ndef again(stem):\n    return sibling(stem)\ndef g():\n    return again('_engine')\n"
    assert edges_of({"_core_b": WRAPPER, "_core_a": chained}) - base == {
        ("_core_a", core("again"), "<dynamic> _core_b.sibling(stem)"),
        ("_core_a", core("g"), "_engine"),
    }


def test_self_a_function_that_loads_what_its_caller_cannot_name_is_opaque():
    rebinding = WRAPPER.replace("    if name not", "    name = name.strip()\n    if name not")
    caller = "from _core_b import sibling\ndef g():\n    return sibling('_engine')\n"
    assert ("_core_a", core("g"), "_engine") in edges_of({"_core_b": WRAPPER, "_core_a": caller})
    found = edges_of({"_core_b": rebinding, "_core_a": caller})
    assert ("_core_a", core("g"), "<dynamic> _core_b.sibling('_engine')") in found
    other = caller.replace("'_engine'", "'_other'")
    assert edges_of({"_core_b": rebinding, "_core_a": other}) != found
    plain = "def helper(x):\n    return x\ndef g():\n    return helper('_engine')\n"
    assert edges_of({"_core_a": plain}) == set()


def test_self_third_party_allow_list():
    allowed = "import yaml\nimport tzdata\nfrom zoneinfo import ZoneInfo\nfrom yaml import CSafeLoader\n"
    assert edges_of({"_core_a": allowed}) == set()
    assert edges_of({"_core_a": "import requests\n"}) == {("_core_a", TOP, "requests")}
    assert edges_of({"_core_a": "from evidence_wiki import host_context\n"}) == {
        ("_core_a", TOP, "evidence_wiki.host_context")
    }
    engine = "from llm_wiki_engine import context_packet\n"
    assert edges_of({"_core_a": engine}) == {("_core_a", TOP, "llm_wiki_engine.context_packet")}
    assert edges_of({"_core_packets": engine}) == set()


def test_self_sibling_shadowing_a_standard_module_is_a_sibling():
    assert edges_of({"_core_a": "import json\n"}) == set()
    assert edges_of({"_core_a": "import json\n", "json": "X = 1\n"}) == {("_core_a", TOP, "json")}


def test_self_relative_and_missing_imports_are_edges():
    assert edges_of({"_core_a": "from . import _core_b\n", "_core_b": ""}) == {("_core_a", TOP, "._core_b")}
    assert edges_of({"_core_a": "import _core_gone\n"}) == {("_core_a", TOP, "_core_gone")}


def test_self_new_stem_outside_the_membership_is_engine_side():
    assert edges_of({"_core_a": "import _core_b\n", "_core_b": ""}) == set()
    assert edges_of({"_core_a": "import _brand_new\n", "_brand_new": ""}) == {("_core_a", TOP, "_brand_new")}


def test_self_new_core_prefixed_stem_is_checked_from_birth():
    assert edges_of({"_core_fresh": "import json\n"}) == set()
    assert edges_of({"_core_fresh": "import _engine\n"}) == {("_core_fresh", TOP, "_engine")}


RELAY = "from _engine import X\nfrom _engine import X as Y\nZ = Y\n"
RELAY_EDGES = {("_core_b", TOP, "_engine.X")}


def test_self_reexport_through_a_core_stem_is_an_edge():
    assert edges_of({"_core_b": RELAY}) == RELAY_EDGES
    assert edges_of({"_core_b": "X = 1\n", "_core_a": "from _core_b import X\n"}) == set()
    for name in ("X", "Y", "Z"):
        found = edges_of({"_core_b": RELAY, "_core_a": f"from _core_b import {name}\n"}) - RELAY_EDGES
        assert found == {("_core_a", TOP, "_engine.X via _core_b")}, name
    attribute = "import _core_b\ndef f():\n    return _core_b.Z\n"
    assert edges_of({"_core_b": RELAY, "_core_a": attribute}) - RELAY_EDGES == {
        ("_core_a", core("f"), "_engine.X via _core_b")
    }
    star = "from _core_b import *\n"
    assert edges_of({"_core_b": RELAY, "_core_a": star}) - RELAY_EDGES == {("_core_a", TOP, "_engine.X via _core_b")}
    two_hops = {"_core_b": RELAY, "_core_c": "from _core_b import Z\n", "_core_a": "from _core_c import Z\n"}
    assert ("_core_a", TOP, "_engine.X via _core_c") in edges_of(two_hops, synthetic(prefix="_core_"))
    packet = "from llm_wiki_engine import api\n"
    assert edges_of({"_core_packets": packet, "_core_a": "from _core_packets import api\n"}) == {
        ("_core_a", TOP, "llm_wiki_engine.api via _core_packets")
    }


MIXED = (
    "from _engine import X\n"
    "import _native\n"
    "def helper():\n    return 2\n"
    "def effect():\n    return _native.read()\n"
    "def pure():\n    return helper()\n"
)
MIXED_SPLIT = {"_mixed": {"core": ("pure",), "engine": ("effect",), "packet": ()}}
MIXED_ENGINE = {("_mixed", ENGINE_TOP, "_engine.X"), ("_mixed", ENGINE_TOP, "_native")}


def test_self_split_stem_records_both_sides_distinctly():
    membership = synthetic(split=MIXED_SPLIT)
    assert edges_of({"_mixed": MIXED, "_native": ""}, membership) == MIXED_ENGINE
    uses_import = MIXED.replace("return 2", "return X")
    assert edges_of({"_mixed": uses_import, "_native": ""}, membership) == {
        ("_mixed", core("helper"), "_engine.X"),
        ("_mixed", ENGINE_TOP, "_native"),
    }
    local = MIXED.replace("return helper()", "import _native as n\n    return n")
    assert edges_of({"_mixed": local, "_native": ""}, membership) - MIXED_ENGINE == {("_mixed", core("pure"), "_native")}
    engine_local = MIXED.replace("return _native.read()", "import _engine\n    return _engine")
    assert edges_of({"_mixed": engine_local, "_native": ""}, membership) - MIXED_ENGINE == {
        ("_mixed", "engine:effect", "_engine")
    }


def test_self_core_name_reaching_an_engine_name_is_an_edge():
    calls_engine = MIXED + "def pure2():\n    return effect()\n"
    assert edges_of({"_mixed": calls_engine, "_native": ""}, synthetic(split=MIXED_SPLIT)) == MIXED_ENGINE
    widened = synthetic(split={"_mixed": {"core": ("pure", "pure2"), "engine": ("effect",), "packet": ()}})
    assert edges_of({"_mixed": calls_engine, "_native": ""}, widened) - MIXED_ENGINE == {
        ("_mixed", core("pure2"), "_mixed.effect")
    }


def test_self_moving_a_name_to_the_engine_side_changes_its_edges():
    uses_import = MIXED.replace("return 2", "return X")
    as_core = edges_of({"_mixed": uses_import, "_native": ""}, synthetic(split=MIXED_SPLIT))
    demoted = {"_mixed": {"core": ("pure",), "engine": ("effect", "helper"), "packet": ()}}
    as_engine = edges_of({"_mixed": uses_import, "_native": ""}, synthetic(split=demoted))
    assert ("_mixed", core("helper"), "_engine.X") in as_core
    assert ("_mixed", core("pure"), "_mixed.helper") in as_engine
    assert ratchet_failures(as_engine, as_core, "t")


def test_self_importing_any_name_of_a_split_stem_is_an_edge():
    membership = synthetic(split={"_mixed": {"core": ("pure",), "engine": (), "packet": ()}})
    sources = {"_mixed": "def pure():\n    return 1\n", "_core_a": "from _mixed import pure\n"}
    assert edges_of(sources, membership) == {("_core_a", TOP, "_mixed.pure")}


def test_self_packet_names_alone_may_use_the_validator_package():
    split = {"_packets": {"core": ("validate", "other"), "engine": (), "packet": ("validate",)}}
    source = (
        "from llm_wiki_engine import context_packet\n"
        "def validate(doc):\n    return context_packet.check(doc)\n"
        "def other(doc):\n    return 1\n"
    )
    assert edges_of({"_packets": source}, synthetic(split=split)) == set()
    leaking = source.replace("return 1", "return context_packet")
    assert edges_of({"_packets": leaking}, synthetic(split=split)) == {
        ("_packets", core("other"), "llm_wiki_engine.context_packet")
    }


def test_self_removing_a_core_stem_from_the_membership_shows_up():
    sources = {"_core_a": "from _core_b import X\n", "_core_b": "X = 1\n"}
    assert edges_of(sources, membership_from(["_core_a", "_core_b"], {}, prefix="_never_")) == set()
    demoted = membership_from(["_core_a"], {}, prefix="_never_")
    assert edges_of(sources, demoted) == {("_core_a", TOP, "_core_b.X")}


def test_self_ratchet_reports_new_and_stale_edges():
    old = {("_a", TOP, "_x")}
    assert ratchet_failures(old, old, "t") == []
    added = ratchet_failures(old | {("_a", core("f"), "_y")}, old, "t")
    assert len(added) == 1 and "new import" in added[0]
    stale = ratchet_failures(set(), old, "t")
    assert len(stale) == 1 and "Delete this entry" in stale[0]


def test_self_trees_must_agree():
    assert tree_differences({("_a", "s", "_x")}, {("_a", "s", "_x")}) == []
    assert tree_differences({("_a", "s", "_x")}, set()) == [f"only in {TREES[0]}: ['_a', 's', '_x']"]


def test_self_trees_are_analysed_separately(tmp_path):
    first, second = tmp_path / "one", tmp_path / "two"
    for directory, body in ((first, "import json\n"), (second, "import _engine\n")):
        directory.mkdir()
        (directory / "_engine.py").write_text("X = 1\n", encoding="utf-8")
        (directory / "_core_a.py").write_text(body, encoding="utf-8")
    membership = synthetic()
    assert tree_differences(analyse_directory(first, membership), analyse_directory(second, membership), ("1", "2")) == [
        "only in 2: ['_core_a', 'core:<module>', '_engine']"
    ]


def test_self_baseline_layout_is_strict():
    entries = (("_a", TOP, "_x"), ("_b", core("f"), "_y"))
    text = render_baseline(entries)
    assert parse_baseline(text) == entries
    broken = [
        text.replace('"edges"', '"extra": 1,\n  "edges"'),
        text + "\n",
        render_baseline(tuple(reversed(entries))),
        render_baseline(entries + entries[-1:]),
        text.replace(BASIS_COMMIT, "0" * 40),
        text.replace('"version": 1', '"version": 2'),
        text.replace('"basis"', '"format": "x",\n  "basis"'),
        text.replace('"_x"]', '""]'),
        text.replace('"_x"]', '"_x", "_z"]'),
    ]
    for candidate in broken:
        with pytest.raises(BaselineInvalid):
            parse_baseline(candidate)


def test_self_frozen_reference_refuses_added_entries():
    kept = ("_a", TOP, "_x")
    digests = frozenset({entry_digest(kept)})
    assert frozen_reference_failures([kept], 1, digests) == []
    assert frozen_reference_failures([], 1, digests) == []
    swapped = frozen_reference_failures([("_a", TOP, "_y")], 1, digests)
    assert len(swapped) == 1 and "cannot be added" in swapped[0]
    assert "ceiling" in frozen_reference_failures([kept, kept], 1, digests)[0]


def test_self_loosening_since_the_default_branch_fails():
    old = current_constants()
    entries = [("_a", TOP, "_x")]

    def defined(stem, name):
        return stem != "_gone" and name != "moved"

    assert loosening_failures(old, old, entries, entries, defined) == []
    assert loosening_failures(old, old, entries, [], defined) == []
    assert loosening_failures(old, old, entries, [*entries, ("_a", core("f"), "_y")], defined)

    def changed(**updates):
        return loosening_failures(old, {**old, **updates}, entries, entries, defined)

    assert changed(BASELINE_CEILING=old["BASELINE_CEILING"] + 1)
    assert changed(FROZEN_ENTRY_DIGESTS=old["FROZEN_ENTRY_DIGESTS"] | {"f" * 16})
    assert changed(ALLOWED_THIRD_PARTY=(*old["ALLOWED_THIRD_PARTY"], "requests"))
    assert changed(PACKET_THIRD_PARTY=(*old["PACKET_THIRD_PARTY"], "other"))
    assert changed(BASIS_COMMIT="0" * 40)
    assert changed(CORE_PREFIX="_")
    assert changed(PACKET_STEM="_core_a")
    assert changed(LOADERS={k: v for k, v in old["LOADERS"].items() if k != "importlib.import_module"})
    assert changed(LOADERS={**old["LOADERS"], "importlib.import_module": (5, "x")})
    assert changed(OPAQUE_LOADERS=old["OPAQUE_LOADERS"][1:])
    assert changed(WHOLE_CORE_STEMS=old["WHOLE_CORE_STEMS"][1:])
    stem = next(iter(old["SPLIT_STEMS"]))
    parts = old["SPLIT_STEMS"][stem]
    assert changed(SPLIT_STEMS={**old["SPLIT_STEMS"], stem: {**parts, "core": parts["core"][1:]}})
    assert changed(SPLIT_STEMS={key: value for key, value in old["SPLIT_STEMS"].items() if key != stem})
    assert changed(SPLIT_STEMS={**old["SPLIT_STEMS"], stem: {**parts, "packet": ("anything",)}})

    gone = {**old, "WHOLE_CORE_STEMS": (*old["WHOLE_CORE_STEMS"], "_gone")}
    assert loosening_failures(gone, old, entries, entries, defined) == []
    moved = {**old, "SPLIT_STEMS": {**old["SPLIT_STEMS"], "_x": {"core": ("moved",), "engine": (), "packet": ()}}}
    assert loosening_failures(moved, old, entries, entries, defined) == []
    renamed = {**old, "WHOLE_CORE_STEMS": (*old["WHOLE_CORE_STEMS"], "_core_x")}
    assert loosening_failures(renamed, old, entries, entries, defined) == []


def test_self_module_constants_are_read_from_source():
    constants = current_constants()
    assert constants["SPLIT_STEMS"] == SPLIT_STEMS
    assert constants["WHOLE_CORE_STEMS"] == WHOLE_CORE_STEMS
    assert constants["FROZEN_ENTRY_DIGESTS"] == FROZEN_ENTRY_DIGESTS
    assert constants["BASELINE_CEILING"] == BASELINE_CEILING
    assert constants["LOADERS"] == LOADERS
    assert constants["OPAQUE_LOADERS"] == OPAQUE_LOADERS


def test_self_analyser_reads_scripts_without_importing_them():
    before = set(sys.modules)
    edges = analyse_directory(REPO_ROOT / SOURCE_TREE)
    assert edges
    stems = {path.stem for path in (REPO_ROOT / SOURCE_TREE).glob("*.py")}
    assert not (set(sys.modules) - before) & stems
