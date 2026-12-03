"""Conformance cases for ``_execution_evidence``: inputs and the intended outcome of each.

The stem validates inert execution records: the shape of a generation record and of a
verification receipt, the closure of artifacts that holds them, and the assessment of
authenticated evaluation. The validators read only their arguments and sibling scripts, so
each has value and refusal vectors, built here from literals with the standard library
(content identities are the documented ``sha256(domain, NUL, canonical JSON)``).

``inspect_execution`` and ``normalized_issues`` are covered up to the point where a closure
is read: a configuration naming ``evidence_usage`` lets the usage gate decide without
reading anything, and a record that denies retrieval makes it refuse there. What follows the
read is declared unreached as effectful. ``assess_verification`` loads the host trust policy
from a file once a trust selection is well formed, and reads the host state to assess
historical inputs, so its vectors use configurations that name no trust selection or an
ill-formed one, records of the current mode, and a clock passed as an argument; the lines
that need authenticated receipts or historical inputs are declared unreached.

Generation records that name a qualified context packet are handed to the installed
validator, which begins by scanning ``sys.path``; vectors use contexts that are not packets
and refuse before that call. A value case names no value; capture stores what the basis
returns. A refusal case names the class reference and message it expects and, as ``guard``,
the expression or statement of the stem the exception comes from. Comments say why an input
was chosen.
"""

import copy
import hashlib
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path

from tests._conformance_cases import Cases

CASES = Cases("_execution_evidence")
INVALID = "stem.EvidenceInvalid"
PROFILE = "execution_evidence/v1"
SCHEMA = "execution-evidence/v1"
RECORD_FILE = "execution-record.json"
MISSING = object()  # a key an edit removes
UTC = timezone.utc

# ----------------------------------------------------------------------------- constants
for name in ("PROFILE", "SCHEMA", "RECORD_FILE", "OUTCOMES"):
    CASES.constant(name)


# ----------------------------------------------------------------------------- builders
def canon(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def cid(domain, value):
    return "sha256:" + hashlib.sha256(domain.encode("utf-8") + b"\x00" + canon(value)).hexdigest()


def h(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def binding(data):
    return {"content_hash": h(data), "size_bytes": len(data)}


def closure_id(files):
    return cid("evidence-artifact-closure/v1", {path: binding(data) for path, data in sorted(files.items())})


D1, D2, D3 = "sha256:" + "a" * 64, "sha256:" + "b" * 64, "sha256:" + "c" * 64
# Every artifact a record in these vectors may name, with the role its member declares.
FILES = {
    "inputs.txt": b"2\n3\n", "runner.txt": b"run\n", "environment.json": b'{"precision":"0.01"}\n', "suite.txt": b"suite\n",
    "result.txt": b"9.50\n", "run.log": b"done\n", "evaluation.log": b"eval\n", "patch.diff": b"- a\n+ b\n", "deps.txt": b"dep==1\n",
    "container.txt": b"image\n", "prompt.txt": b"prompt\n", "notes.md": b"# notes\n", "context.json": b'{"schema_version":"other/v1"}',
    "context.bin": b"\xff\x00", "second.txt": b"second\n", "result2.txt": b"9.60\n", "run2.log": b"done again\n",
    "failed-result.txt": b"10.00\n", "hypothesis.txt": b"cost\n", "eval2.log": b"eval 2\n", "env2.json": b'{"precision":"0.1"}\n',
    "near.json": b'{"schema_version":"llm-wiki-qualified-context-packet"}', "number.json": b'{"schema_version":5}',
}
ROLES = {"inputs.txt": "input", "runner.txt": "tool", "environment.json": "environment", "suite.txt": "suite", "result.txt": "output",
         "run.log": "log", "evaluation.log": "log", "patch.diff": "patch", "deps.txt": "dependency", "container.txt": "environment",
         "prompt.txt": "context", "notes.md": "context", "context.json": "context", "context.bin": "context", "second.txt": "input",
         "result2.txt": "output", "run2.log": "log", "failed-result.txt": "output", "hypothesis.txt": "output", "eval2.log": "log",
         "env2.json": "environment", "near.json": "context", "number.json": "context"}
BASE = ("inputs.txt", "runner.txt", "environment.json", "suite.txt", "result.txt", "run.log", "evaluation.log")


def world(*extra):
    """The members and the bytes of the base artifacts and any extra ones, as a record's closure carries them."""
    paths = [*BASE, *extra]
    return ({path: {"path": path, **binding(FILES[path]), "role": ROLES[path]} for path in paths}, {path: FILES[path] for path in paths})


MEMBERS, BYTES = world()
FULL, FULL_BYTES = world(*(path for path in FILES if path not in BASE))


def ref(path):
    return {"path": path, "content_hash": h(FILES[path])}


def edit(value, edits):
    """Apply dotted-path edits to a deep copy; MISSING deletes the key."""
    value = copy.deepcopy(value)
    for dotted, new in edits.items():
        parts = dotted.split(".")
        target = value
        for part in parts[:-1]:
            target = target[int(part)] if isinstance(target, list) else target[part]
        last = parts[-1]
        if new is MISSING:
            del target[int(last) if isinstance(target, list) else last]
        elif isinstance(target, list):
            target[int(last)] = new
        else:
            target[last] = new
    return value


def base_payload():
    return {
        "record_type": "observation", "episode_id": "ep", "task_id": "task", "run_id": "run", "problem_id": "prob",
        "input_group_id": "grp", "held_out_role": "held-out", "generating_agent": "runner", "predecessor": None, "hypothesis": None,
        "inputs": [{"source_id": "src:a", "revision_id": D1, "artifact": ref("inputs.txt")}],
        "patch": "not-applicable", "workspace": {"scope": "declared-input-artifacts", "content_hash": closure_id({"inputs.txt": FILES["inputs.txt"]})},
        "environment": ref("environment.json"), "dependencies": "not-applicable", "container": "not-applicable",
        "tool": {"name": "calc", "version": "1", "schema_version": "1", "artifact": ref("runner.txt")},
        "model": dict.fromkeys(("identity", "weights", "adapter", "quantization", "prompt", "context"), "not-applicable"),
        "parameters": {}, "seed": "not-applicable", "started_at": "2026-09-10T00:00:00Z", "finished_at": "2026-09-10T00:01:00Z",
        "outputs": [ref("result.txt")], "logs": [ref("run.log")], "outcome": "passed", "units": {}, "warnings": [], "limits": [],
        "verification_scope": {"suite_revision": "s/1", "suite": ref("suite.txt"), "checks": ["c1"], "environment": ref("environment.json")},
        "temporal": {"mode": "current", "cutoff": None, "limitations": []},
    }


def gen(edits=None, **more):
    """A generation payload with the edits applied; the workspace identity follows the inputs unless it is edited."""
    edits = {**(edits or {}), **more}
    payload = edit(base_payload(), edits)
    inputs = payload.get("inputs")
    if "workspace" not in edits and isinstance(inputs, list) and isinstance(payload.get("workspace"), dict):
        paths = {item["artifact"]["path"] for item in inputs
                 if isinstance(item, dict) and isinstance(item.get("artifact"), dict) and item["artifact"].get("path") in FILES}
        payload["workspace"]["content_hash"] = closure_id({path: FILES[path] for path in paths})
    return payload

# ----------------------------------------------------------------------------- profile_description
CASES.value("profile_description", "description")

# ----------------------------------------------------------------------------- profile_for
CONFLICT = "unsupported_or_conflicting_execution_profile"
ANY_DECLARED = "any(value != PROFILE for value in declarations)"
for slug, record, normalized in (
        ("nothing-declared", {}, None), ("kind", {"kind": "execution_evidence"}, None),
        ("kind-and-metadata", {"kind": "execution_evidence", "metadata": {"execution_profile": PROFILE}}, None),
        ("metadata-only", {"metadata": {"execution_profile": PROFILE}}, None),
        ("normalized-only", {}, {"execution_evidence": {"profile": PROFILE}}),
        ("all-three", {"kind": "execution_evidence", "metadata": {"execution_profile": PROFILE}}, {"execution_evidence": {"profile": PROFILE}}),
        ("another-kind", {"kind": "document"}, None), ("kind-none", {"kind": None}, None),
        ("metadata-none", {"metadata": None}, None), ("metadata-empty", {"metadata": {}}, None), ("metadata-without-the-key", {"metadata": {"a": 1}}, None),
        ("normalized-without-the-section", {}, {}), ("normalized-section-none", {}, {"execution_evidence": None}),
        ("normalized-empty", {"kind": "execution_evidence"}, {}), ("normalized-section-false-is-not-none", {"kind": "execution_evidence"}, None)):
    CASES.value("profile_for", slug, args=[record, normalized])
CASES.value("profile_for", "record-only", args=[{"kind": "execution_evidence"}])
CASES.value("profile_for", "keyword-arguments", kwargs={"normalized": None, "record": {"kind": "execution_evidence"}})
for slug, record, normalized in (
        ("metadata", {"metadata": {"execution_profile": "other"}}, None),
        ("metadata-none", {"metadata": {"execution_profile": None}}, None),
        ("metadata-empty", {"metadata": {"execution_profile": ""}}, None),
        ("metadata-a-list", {"metadata": {"execution_profile": [PROFILE]}}, None),
        ("metadata-case", {"metadata": {"execution_profile": PROFILE.upper()}}, None),
        ("metadata-padded", {"metadata": {"execution_profile": PROFILE + " "}}, None),
        ("kind-with-another-metadata", {"kind": "execution_evidence", "metadata": {"execution_profile": "other"}}, None),
        ("normalized", {}, {"execution_evidence": {"profile": "other"}}),
        ("normalized-without-a-profile", {}, {"execution_evidence": {}}),
        ("normalized-not-a-dict", {}, {"execution_evidence": "x"}),
        ("normalized-a-list", {}, {"execution_evidence": [PROFILE]}),
        ("normalized-false", {}, {"execution_evidence": False}),
        ("normalized-zero", {}, {"execution_evidence": 0}),
        ("normalized-empty-dict", {}, {"execution_evidence": {}}),
        ("kind-then-normalized", {"kind": "execution_evidence"}, {"execution_evidence": {"profile": "other"}}),
        ("metadata-valid-normalized-wrong", {"metadata": {"execution_profile": PROFILE}}, {"execution_evidence": {"profile": "x"}}),
        ("kind-and-normalized-without-profile", {"kind": "execution_evidence"}, {"execution_evidence": {}})):
    CASES.refusal("profile_for", f"conflict-{slug}", args=[record, normalized], raises=INVALID, message=CONFLICT, guard=ANY_DECLARED)
for slug, metadata in (("a-string", "execution_profile"), ("a-list", ["execution_profile"]), ("a-number", 1), ("true", True)):
    CASES.refusal("profile_for", f"metadata-{slug}", args=[{"metadata": metadata}], raises=INVALID, message="invalid_source_metadata",
                  guard='isinstance(metadata, dict)')
CASES.refusal("profile_for", "metadata-a-string-before-the-kind", args=[{"kind": "execution_evidence", "metadata": "x"}], raises=INVALID,
              message="invalid_source_metadata", guard="isinstance(metadata, dict)")
CASES.refusal("profile_for", "record-is-a-list", args=[[]], raises="builtins.AttributeError", message="'list' object has no attribute 'get'",
              guard='record.get("metadata")')
CASES.refusal("profile_for", "record-is-none", args=[None], raises="builtins.AttributeError", message="'NoneType' object has no attribute 'get'",
              guard='record.get("metadata")')
CASES.refusal("profile_for", "normalized-is-a-number", args=[{}, 5], raises="builtins.AttributeError",
              message="'int' object has no attribute 'get'", guard=('normalized.get("execution_evidence")', 1))
CASES.refusal("profile_for", "normalized-is-a-list", args=[{}, []], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard=('normalized.get("execution_evidence")', 1))

# ----------------------------------------------------------------------------- text_list
TEXT_BOUND = "invalid_list_bound"
TEXT_ITEM = "any(not isinstance(item, str) or len(item) > 4096 for item in values)"
TEXT_LIST = 'bounded_list(value, maximum=128)'
for slug, value in (("empty", []), ("one", ["a"]), ("empty-text", [""]), ("non-ascii", ["éé", "\ud800"]), ("control-characters", ["\r\n\t\x00"]),
                    ("order-is-kept", ["b", "a", "c"]), ("repeated", ["a", "a"]),
                    ("4096-characters", ["a" * 4096]), ("128-items", ["x"] * 128), ("128-items-with-a-long-last", ["x"] * 127 + ["a" * 4096])):
    CASES.value("text_list", slug, args=[value])
CASES.value("text_list", "keyword-argument", kwargs={"value": ["k"]})
for slug, value in (("129-items", ["x"] * 129), ("none", None), ("a-string", "abc"), ("a-tuple", ("a",)), ("a-dict", {"a": 1}), ("a-set", {"a"}),
                    ("a-number", 1), ("bytes", b"a")):
    CASES.refusal("text_list", f"list-{slug}", args=[value], raises=INVALID, message=TEXT_BOUND, guard=TEXT_LIST)
for slug, value in (("4097-characters", ["a" * 4097]), ("a-number", [1]), ("none", [None]), ("bytes", [b"a"]), ("a-list", [["a"]]),
                    ("second-item-a-number", ["a", 2]), ("long-after-short", ["a", "b" * 4097]), ("a-dict", [{}]), ("true", [True])):
    CASES.refusal("text_list", f"item-{slug}", args=[value], raises=INVALID, message="invalid_execution_text", guard=TEXT_ITEM)
CASES.refusal("text_list", "list-bound-before-items", args=[[1] * 129], raises=INVALID, message=TEXT_BOUND, guard=TEXT_LIST)

# ----------------------------------------------------------------------------- bound_artifact / optional_artifact
BOUND_FIELDS = 'exact_object(value, {"path", "content_hash"})'
BOUND_PATH = 'artifact_path(value["path"])'
BOUND_DIGEST = 'digest(value["content_hash"])'
BOUND_MISMATCH = 'path not in members or members[path]["content_hash"] != value["content_hash"] or members[path]["role"] not in roles'
BINDING = "execution_artifact_binding_mismatch"
OUT = {"output"}
CASES.value("bound_artifact", "output", args=[ref("result.txt"), FULL, OUT])
CASES.value("bound_artifact", "keyword-arguments", kwargs={"roles": {"log"}, "members": FULL, "value": ref("run.log")})
CASES.value("bound_artifact", "any-of-several-roles", args=[ref("notes.md"), FULL, {"input", "context", "context-packet"}])
CASES.value("bound_artifact", "a-role-set-with-the-role-among-others", args=[ref("run.log"), FULL, {"output", "log", "tool"}])
CASES.value("bound_artifact", "members-need-only-path-hash-and-role", args=[ref("run.log"), {"run.log": {"content_hash": h(FILES["run.log"]), "role": "log"}}, {"log"}])
for slug, value in (("missing-path", {"content_hash": D1}), ("missing-hash", {"path": "result.txt"}), ("extra-field", {**ref("result.txt"), "size_bytes": 1}),
                    ("empty-dict", {}), ("a-list", ["result.txt", D1]), ("a-string", "result.txt"), ("none", None), ("a-tuple", ("path", "content_hash"))):
    CASES.refusal("bound_artifact", f"shape-{slug}", args=[value, FULL, OUT], raises=INVALID, message="invalid_object_fields", guard=BOUND_FIELDS)
for slug, path in (("none", None), ("empty", ""), ("a-number", 1), ("absolute", "/result.txt"), ("parent", "../result.txt"), ("hidden", ".result.txt"),
                   ("backslash", "a\\b"), ("reserved", "con"), ("trailing-dot", "result."), ("empty-part", "a//b"), ("4097-characters", "a" * 4097)):
    CASES.refusal("bound_artifact", f"path-{slug}", args=[{"path": path, "content_hash": D1}, FULL, OUT], raises=INVALID,
                  message="unsafe_artifact_path", guard=BOUND_PATH)
for slug, value in (("none", None), ("empty", ""), ("a-number", 1), ("no-prefix", "a" * 64), ("short", "sha256:" + "a" * 63), ("long", "sha256:" + "a" * 65),
                    ("upper-case", "sha256:" + "A" * 64), ("md5", "md5:" + "a" * 32), ("trailing-lf", D1 + "\n"), ("padded", D1 + " ")):
    CASES.refusal("bound_artifact", f"digest-{slug}", args=[{"path": "result.txt", "content_hash": value}, FULL, OUT], raises=INVALID,
                  message="invalid_digest", guard=BOUND_DIGEST)
for slug, value, members, roles in (
        ("not-a-member", ref("run.log"), {k: v for k, v in FULL.items() if k != "run.log"}, {"log"}),
        ("no-members", ref("run.log"), {}, {"log"}),
        ("another-hash", {"path": "run.log", "content_hash": D1}, FULL, {"log"}),
        ("hash-of-another-member", {"path": "run.log", "content_hash": h(FILES["result.txt"])}, FULL, {"log"}),
        ("another-role", ref("run.log"), FULL, {"output"}), ("no-roles", ref("run.log"), FULL, set()),
        ("path-case", {"path": "RUN.LOG", "content_hash": h(FILES["run.log"])}, FULL, {"log"}),
        ("the-member-has-another-role-but-the-hash-matches", ref("result.txt"), FULL, {"log", "tool"})):
    CASES.refusal("bound_artifact", f"binding-{slug}", args=[value, members, roles], raises=INVALID, message=BINDING, guard=BOUND_MISMATCH)

for slug, value in (("not-applicable", "not-applicable"), ("unknown", "unknown")):
    CASES.value("optional_artifact", slug, args=[value, FULL, {"patch"}])
CASES.value("optional_artifact", "a-reference", args=[ref("patch.diff"), FULL, {"patch"}])
CASES.value("optional_artifact", "keyword-arguments", kwargs={"roles": {"patch"}, "members": FULL, "value": ref("patch.diff")})
for slug, value in (("another-text", "none"), ("case", "Not-Applicable"), ("padded", "unknown "), ("empty", ""), ("none", None), ("a-list", ["unknown"]),
                    ("a-number", 0), ("a-bare-path", "patch.diff")):
    CASES.refusal("optional_artifact", f"not-a-marker-{slug}", args=[value, FULL, {"patch"}], raises=INVALID, message="invalid_object_fields",
                  guard=BOUND_FIELDS)
CASES.refusal("optional_artifact", "reference-with-another-role", args=[ref("run.log"), FULL, {"patch"}], raises=INVALID, message=BINDING,
              guard=BOUND_MISMATCH)
CASES.refusal("optional_artifact", "reference-with-a-wrong-hash", args=[{"path": "patch.diff", "content_hash": D1}, FULL, {"patch"}],
              raises=INVALID, message=BINDING, guard=BOUND_MISMATCH)

# ----------------------------------------------------------------------------- validate_generation
# Every refusal of this function passes through lines declared unreached below, so each carries ``beyond``.
BEYOND = "effectful: the qualification of a context packet that follows calls the installed validator, so no guard is removed"
G_FIELDS = ('exact_object(payload, {\n        "record_type", "episode_id", "task_id", "run_id", "problem_id", "input_group_id", "held_out_role",\n'
            '        "generating_agent", "predecessor", "hypothesis", "inputs", "patch", "workspace",\n'
            '        "environment", "dependencies", "container", "tool", "model", "parameters", "seed",\n'
            '        "started_at", "finished_at", "outputs", "logs", "outcome", "units", "warnings", "limits",\n'
            '        "verification_scope", "temporal",\n    })')
G_TYPE = 'payload["record_type"] not in ("observation", "hypothesis")'
G_NAME = "name(payload[field])"
G_ROLE = 'payload["held_out_role"] not in ("training", "validation", "held-out", "unspecified")'
G_LINK = "digest(payload[field])"
G_INPUTS = 'bounded_list(payload["inputs"], minimum=1)'
G_ITEM = 'exact_object(item, {"source_id", "revision_id", "artifact"})'
G_ITEM_SOURCE = 'name(item["source_id"])'
G_ITEM_REVISION = 'digest(item["revision_id"])'
G_DUPLICATE_INPUT = "identity in source_revisions"
G_ITEM_ARTIFACT = 'bound_artifact(item["artifact"], members, {"input", "context", "context-packet"})'
G_WORKSPACE = 'exact_object(payload["workspace"], {"scope", "content_hash"})'
G_SCOPE = 'workspace["scope"] != "declared-input-artifacts"'
G_HASH = 'workspace["content_hash"] != closure_identity({path: files[path] for path in referenced})'
G_FILES_LOOKUP = "closure_identity({path: files[path] for path in referenced})"
G_OPTIONAL = "optional_artifact(payload[field], members, {role})"
G_TOOL = 'exact_object(payload["tool"], {"name", "version", "schema_version", "artifact"})'
G_TOOL_NAME = "name(tool[field])"
G_TOOL_ARTIFACT = 'bound_artifact(tool["artifact"], members, {"tool"})'
G_MODEL = 'exact_object(payload["model"], {"identity", "weights", "adapter", "quantization", "prompt", "context"})'
G_MODEL_NAME = "name(model[field])"
G_MODEL_ARTIFACT = 'optional_artifact(model[field], members, {"context", "context-packet", "input"})'
G_PARAMS_TYPE = 'not isinstance(payload["parameters"], dict)'
G_PARAMS_SIZE = 'len(payload["parameters"]) > 128'
G_SEED = 'not (type(payload["seed"]) is int or payload["seed"] in ("unknown", "not-applicable"))'
G_INTERVAL = 'timestamp(payload["finished_at"]) < timestamp(payload["started_at"])'
G_FINISHED = ('timestamp(payload["finished_at"])', 1)
G_LIST_BOUND = 'bounded_list(payload[field], minimum=1)'
G_LIST_ARTIFACT = "bound_artifact(item, members, {role})"
G_DUPLICATE_ARTIFACT = "len(paths) != len(set(paths))"
G_OUTCOME = ('payload["outcome"] not in OUTCOMES', 1)
G_HYPOTHESIS = 'payload["record_type"] == "hypothesis" and payload["outcome"] != "inconclusive"'
G_UNITS_TYPE = 'not isinstance(payload["units"], dict)'
G_UNITS_SIZE = 'len(payload["units"]) > 128'
G_UNITS_TEXT = "any(not isinstance(k, str) or not isinstance(v, str) for k, v in payload[\"units\"].items())"
G_SCOPE_FIELDS = 'exact_object(payload["verification_scope"], {"suite_revision", "suite", "checks", "environment"})'
G_SUITE_REVISION = 'name(scope["suite_revision"])'
G_SUITE = 'bound_artifact(scope["suite"], members, {"suite"})'
G_CHECKS = 'bounded_list(scope["checks"], minimum=1)'
G_CHECK_NAME = "not name(check)"
G_CHECK_TYPE = "not isinstance(check, str)"
G_CHECK_DUPLICATE = "len(checks) != len(set(checks))"
G_ENVIRONMENT = 'scope["environment"] != payload["environment"]'
G_TEMPORAL = 'exact_object(payload["temporal"], {"mode", "cutoff", "limitations"})'
G_MODE = 'temporal["mode"] not in ("current", "historical-audit", "historical-available")'
G_CUTOFF_TIME = ('timestamp(temporal["cutoff"])', 1)
G_CUTOFF_RULE = '(temporal["mode"] == "current") != (temporal["cutoff"] is None)'
G_CUTOFF_AFTER = 'timestamp(temporal["cutoff"]) > timestamp(payload["started_at"])'
G_HISTORICAL_CONTEXT = 'any(isinstance(model[field], dict) and model[field]["path"] not in input_paths for field in ("prompt", "context"))'
G_JSON = "json_document(files[path])"
G_SIMULATION = "inspect_market_simulation(payload, files)"
FIELD_ERROR = "invalid_object_fields"
NAME_ERROR = "invalid_identity"
DIGEST_ERROR = "invalid_digest"
LIST_ERROR = "invalid_list_bound"
BIND = "execution_artifact_binding_mismatch"
TEXT_ERROR = "invalid_execution_text"


def V(slug, edits=None, world_=None, target="validate_generation", **more):
    members, files = world_ or (MEMBERS, BYTES)
    CASES.value(target, slug, args=[gen(edits, **more), members, files])


def R(slug, edits, reason, guard, world_=None, **more):
    members, files = world_ or (MEMBERS, BYTES)
    CASES.refusal("validate_generation", slug, args=[gen(edits, **more), members, files], raises=INVALID, message=reason, guard=guard,
                  beyond=BEYOND)


V("base")
CASES.value("validate_generation", "keyword-arguments", kwargs={"files": BYTES, "members": MEMBERS, "payload": gen()})
V("hypothesis", {"record_type": "hypothesis", "outcome": "inconclusive"})
V("observation-inconclusive", {"outcome": "inconclusive"})
V("observation-failed", {"outcome": "failed"})
V("observation-skipped", {"outcome": "skipped"})
for role in ("training", "validation", "held-out", "unspecified"):
    V(f"held-out-role-{role}", {"held_out_role": role})
V("predecessor-and-hypothesis", {"predecessor": D1, "hypothesis": D2})
V("predecessor-only", {"predecessor": D1})
V("hypothesis-only", {"hypothesis": D2})
V("identities-of-256-characters", {"episode_id": "a" * 256, "task_id": "T" + "._:@/-" * 42 + "z" * 3, "run_id": "0", "problem_id": "a", "input_group_id": "a:b", "generating_agent": "agent@host"})
V("two-inputs", {"inputs": [{"source_id": "src:a", "revision_id": D1, "artifact": ref("inputs.txt")},
                            {"source_id": "src:b", "revision_id": D2, "artifact": ref("inputs.txt")}]})
V("same-source-two-revisions", {"inputs": [{"source_id": "src:a", "revision_id": D1, "artifact": ref("inputs.txt")},
                                            {"source_id": "src:a", "revision_id": D2, "artifact": ref("inputs.txt")}]})
V("same-revision-two-sources", {"inputs": [{"source_id": "src:a", "revision_id": D1, "artifact": ref("inputs.txt")},
                                            {"source_id": "src:b", "revision_id": D1, "artifact": ref("inputs.txt")}]})
INPUT_WORLD = world("second.txt", "notes.md", "context.json", "context.bin", "prompt.txt", "patch.diff", "deps.txt", "container.txt", "env2.json",
                    "result2.txt", "run2.log", "eval2.log", "near.json", "number.json")
V("inputs-with-other-input-artifacts", {"inputs": [{"source_id": "src:a", "revision_id": D1, "artifact": ref("inputs.txt")},
                                                   {"source_id": "src:b", "revision_id": D2, "artifact": ref("second.txt")}]}, INPUT_WORLD)
V("inputs-in-reverse-order-give-the-same-workspace", {"inputs": [{"source_id": "src:b", "revision_id": D2, "artifact": ref("second.txt")},
                                                                  {"source_id": "src:a", "revision_id": D1, "artifact": ref("inputs.txt")}]}, INPUT_WORLD)
V("input-with-the-context-role", {"inputs": [{"source_id": "src:a", "revision_id": D1, "artifact": ref("notes.md")}]}, INPUT_WORLD)
V("input-with-a-json-context-that-is-not-a-packet", {"inputs": [{"source_id": "src:a", "revision_id": D1, "artifact": ref("context.json")}]}, INPUT_WORLD)
# A schema name that only resembles a packet's is not a packet, whatever its type.
V("input-with-a-context-schema-lacking-the-version-separator", {"inputs": [{"source_id": "src:a", "revision_id": D1, "artifact": ref("near.json")}]}, INPUT_WORLD)
V("input-with-a-context-schema-that-is-a-number", {"inputs": [{"source_id": "src:a", "revision_id": D1, "artifact": ref("number.json")}]}, INPUT_WORLD)
V("input-with-a-binary-context-that-is-not-parsed", {"inputs": [{"source_id": "src:a", "revision_id": D1, "artifact": ref("context.bin")}]}, INPUT_WORLD)
V("several-contexts", {"inputs": [{"source_id": "src:a", "revision_id": D1, "artifact": ref("notes.md")},
                                  {"source_id": "src:b", "revision_id": D2, "artifact": ref("context.json")},
                                  {"source_id": "src:c", "revision_id": D3, "artifact": ref("context.bin")}]}, INPUT_WORLD)
many = [{"source_id": f"s{index}", "revision_id": D1, "artifact": ref("inputs.txt")} for index in range(256)]
V("256-inputs", {"inputs": many})
for field, path in (("patch", "patch.diff"), ("dependencies", "deps.txt"), ("container", "container.txt")):
    V(f"{field}-artifact", {field: ref(path)}, INPUT_WORLD)
    V(f"{field}-unknown", {field: "unknown"})
V("environment-artifact-is-also-the-scope-environment", {"environment": ref("env2.json"), "verification_scope.environment": ref("env2.json")}, INPUT_WORLD)
V("patch-environment-dependency-container-all-set", {"patch": ref("patch.diff"), "dependencies": ref("deps.txt"), "container": ref("container.txt")}, INPUT_WORLD)
V("tool-names-of-256-characters", {"tool.name": "a" * 256, "tool.version": "v1.0", "tool.schema_version": "x/1"})
V("model-names", {"model.identity": "m", "model.weights": "w:1", "model.adapter": "a", "model.quantization": "q"})
V("model-prompt-artifact", {"model.prompt": ref("prompt.txt")}, INPUT_WORLD)
V("model-context-artifact", {"model.context": ref("notes.md")}, INPUT_WORLD)
V("model-prompt-and-context", {"model.prompt": ref("prompt.txt"), "model.context": ref("notes.md")}, INPUT_WORLD)
V("model-prompt-with-the-input-role", {"model.prompt": ref("second.txt")}, INPUT_WORLD)
V("model-prompt-unknown", {"model.prompt": "unknown", "model.context": "unknown"})
V("model-prompt-with-a-json-context", {"model.prompt": ref("context.json")}, INPUT_WORLD)
V("parameters-128-entries", {"parameters": {f"p{index}": index for index in range(128)}})
V("parameters-nested", {"parameters": {"a": {"b": [1, 2, {"c": None}]}, "market_simulation_note": "x"}})
for slug, seed in (("zero", 0), ("negative", -7), ("huge", 10 ** 30), ("unknown", "unknown"), ("not-applicable", "not-applicable")):
    V(f"seed-{slug}", {"seed": seed})
V("interval-of-zero-length", {"finished_at": "2026-09-10T00:00:00Z"})
V("interval-with-offsets", {"started_at": "2026-09-10T05:30:00+05:30", "finished_at": "2026-09-10T00:00:01Z"})
V("interval-ends-in-another-zone-at-the-same-instant", {"started_at": "2026-09-10T00:00:00Z", "finished_at": "2026-09-10T01:00:00+01:00"})
V("fractional-seconds", {"started_at": "2026-09-10T00:00:00.5Z", "finished_at": "2026-09-10T00:00:00.500001Z"})
V("two-outputs", {"outputs": [ref("result.txt"), ref("result2.txt")]}, INPUT_WORLD)
V("two-logs", {"logs": [ref("run.log"), ref("run2.log")]}, INPUT_WORLD)
V("units-128-entries", {"units": {f"u{index}": "ratio" for index in range(128)}})
V("units", {"units": {"net": "USD", "": ""}})
V("warnings-and-limits", {"warnings": ["w1", "w2"], "limits": ["l" * 4096]})
V("warnings-128-entries", {"warnings": ["w"] * 128})
V("limits-128-entries", {"limits": ["l"] * 128})
V("several-checks", {"verification_scope.checks": ["c1", "c2", "c3"]})
V("256-checks", {"verification_scope.checks": [f"c{index}" for index in range(256)]})
V("check-names-are-compared-exactly", {"verification_scope.checks": ["c", "C", "c1", "c.1"]})
V("temporal-historical-audit", {"temporal.mode": "historical-audit", "temporal.cutoff": "2026-09-09T00:00:00Z"})
V("temporal-historical-available", {"temporal.mode": "historical-available", "temporal.cutoff": "2026-09-09T23:59:59Z", "temporal.limitations": ["l"]})
V("temporal-cutoff-at-the-start", {"temporal.mode": "historical-audit", "temporal.cutoff": "2026-09-10T00:00:00Z"})
V("temporal-cutoff-in-another-zone-at-the-start", {"temporal.mode": "historical-audit", "temporal.cutoff": "2026-09-10T01:00:00+01:00"})
V("temporal-historical-with-prompt-among-the-inputs", {"temporal.mode": "historical-audit", "temporal.cutoff": "2026-09-09T00:00:00Z",
                                                       "inputs": [{"source_id": "src:a", "revision_id": D1, "artifact": ref("inputs.txt")},
                                                                  {"source_id": "src:b", "revision_id": D2, "artifact": ref("prompt.txt")}],
                                                       "model.prompt": ref("prompt.txt")}, INPUT_WORLD)
V("temporal-historical-with-prompt-and-context-among-the-inputs", {"temporal.mode": "historical-audit", "temporal.cutoff": "2026-09-09T00:00:00Z",
                                                                   "inputs": [{"source_id": "src:a", "revision_id": D1, "artifact": ref("notes.md")},
                                                                              {"source_id": "src:b", "revision_id": D2, "artifact": ref("prompt.txt")}],
                                                                   "model.prompt": ref("prompt.txt"), "model.context": ref("notes.md")}, INPUT_WORLD)
V("temporal-historical-with-unknown-prompt", {"temporal.mode": "historical-available", "temporal.cutoff": "2026-09-09T00:00:00Z",
                                              "model.prompt": "unknown"})
V("temporal-current-with-a-prompt-outside-the-inputs", {"model.prompt": ref("prompt.txt")}, INPUT_WORLD)
V("temporal-limitations", {"temporal.limitations": ["a", "b"]})

# Refusals, in the order the checks run.
for slug, edits in (("missing-the-first-field", {"record_type": MISSING}), ("missing-the-last-field", {"temporal": MISSING}),
                    ("missing-a-middle-field", {"seed": MISSING}), ("an-extra-field", {"extra": 1}),
                    ("missing-one-and-an-extra", {"seed": MISSING, "extra": 1})):
    R(f"fields-{slug}", edits, FIELD_ERROR, G_FIELDS)
for slug, payload in (("none", None), ("a-list", []), ("a-string", "payload"), ("an-empty-dict", {}), ("a-tuple", ())):
    CASES.refusal("validate_generation", f"fields-payload-{slug}", args=[payload, MEMBERS, BYTES], raises=INVALID, message=FIELD_ERROR,
                  guard=G_FIELDS, beyond=BEYOND)
for slug, value in (("another", "verification-receipt"), ("none", None), ("a-number", 1), ("case", "Observation"), ("padded", "observation "),
                    ("empty", ""), ("a-list", ["observation"])):
    R(f"record-type-{slug}", {"record_type": value}, "unsupported_execution_record_type", G_TYPE)
for field in ("episode_id", "task_id", "run_id", "problem_id", "input_group_id", "generating_agent"):
    for slug, value in (("empty", ""), ("none", None), ("starts-with-a-dot", ".a"), ("a-space", "a b")):
        R(f"{field.replace('_', '-')}-{slug}", {field: value}, NAME_ERROR, G_NAME)
R("name-of-257-characters", {"run_id": "a" * 257}, NAME_ERROR, G_NAME)
R("name-with-a-number", {"task_id": 7}, NAME_ERROR, G_NAME)
R("name-with-a-trailing-newline-and-text", {"task_id": "a\nb"}, NAME_ERROR, G_NAME)
R("names-are-checked-in-field-order", {"episode_id": "", "generating_agent": ""}, NAME_ERROR, G_NAME)
for slug, value in (("another", "test"), ("empty", ""), ("none", None), ("case", "Held-out"), ("underscore", "held_out"), ("a-list", ["held-out"])):
    R(f"held-out-role-{slug}", {"held_out_role": value}, "invalid_held_out_role", G_ROLE)
for field in ("predecessor", "hypothesis"):
    for slug, value in (("not-a-digest", "x"), ("empty", ""), ("a-number", 1), ("upper-case", D1.upper()), ("short", "sha256:" + "a" * 63),
                        ("padded", D1 + " "), ("false", False)):
        R(f"{field}-{slug}", {field: value}, DIGEST_ERROR, G_LINK)
R("predecessor-is-checked-before-the-hypothesis", {"predecessor": "x", "hypothesis": "y"}, DIGEST_ERROR, G_LINK)
R("held-out-role-is-checked-before-the-links", {"held_out_role": "x", "predecessor": "x"}, "invalid_held_out_role", G_ROLE)
for slug, value in (("empty", []), ("none", None), ("a-string", "x"), ("a-dict", {}), ("a-tuple", ()), ("257-items", [None] * 257)):
    R(f"inputs-{slug}", {"inputs": value}, LIST_ERROR, G_INPUTS)
for slug, item in (("none", None), ("a-string", "x"), ("a-list", []), ("empty-dict", {}), ("missing-artifact", {"source_id": "s", "revision_id": D1}),
                   ("missing-source", {"revision_id": D1, "artifact": ref("inputs.txt")}), ("extra-field", {"source_id": "s", "revision_id": D1, "artifact": ref("inputs.txt"), "x": 1})):
    R(f"input-{slug}", {"inputs": [item], "workspace": gen()["workspace"]}, FIELD_ERROR, G_ITEM)
for slug, value in (("empty", ""), ("none", None), ("a-space", "a b"), ("a-number", 1), ("257-characters", "a" * 257)):
    R(f"input-source-{slug}", {"inputs.0.source_id": value}, NAME_ERROR, G_ITEM_SOURCE)
for slug, value in (("not-a-digest", "x"), ("none", None), ("short", "sha256:" + "a" * 63), ("upper-case", D1.upper()), ("a-number", 1)):
    R(f"input-revision-{slug}", {"inputs.0.revision_id": value}, DIGEST_ERROR, G_ITEM_REVISION)
two = [{"source_id": "src:a", "revision_id": D1, "artifact": ref("inputs.txt")}, {"source_id": "src:a", "revision_id": D1, "artifact": ref("inputs.txt")}]
R("input-repeated", {"inputs": two}, "duplicate_input_revision", G_DUPLICATE_INPUT)
R("input-repeated-with-another-artifact", {"inputs": [two[0], {**two[1], "artifact": ref("second.txt")}]}, "duplicate_input_revision",
  G_DUPLICATE_INPUT, INPUT_WORLD)
R("input-repeated-not-adjacent", {"inputs": [two[0], {"source_id": "src:b", "revision_id": D2, "artifact": ref("inputs.txt")}, two[1]]},
  "duplicate_input_revision", G_DUPLICATE_INPUT)
for slug, artifact in (("not-a-member", ref("notes.md")), ("another-hash", {"path": "inputs.txt", "content_hash": D1}),
                       ("output-role", ref("result.txt")), ("tool-role", ref("runner.txt")), ("log-role", ref("run.log")),
                       ("suite-role", ref("suite.txt")), ("environment-role", ref("environment.json")),
                       ("a-string", "inputs.txt"), ("none", None), ("extra-field", {**ref("inputs.txt"), "size_bytes": 4}),
                       ("unsafe-path", {"path": "../inputs.txt", "content_hash": D1})):
    reason = "unsafe_artifact_path" if slug == "unsafe-path" else FIELD_ERROR if slug in ("a-string", "none", "extra-field") else BIND
    guard = 'artifact_path(value["path"])' if slug == "unsafe-path" else BOUND_FIELDS if slug in ("a-string", "none", "extra-field") else BOUND_MISMATCH
    R(f"input-artifact-{slug}", {"inputs.0.artifact": artifact, "workspace": gen()["workspace"]}, reason, guard)
R("input-artifact-is-checked-after-the-source-and-revision", {"inputs.0.source_id": "", "inputs.0.artifact": None}, NAME_ERROR, G_ITEM_SOURCE)
for slug, value in (("none", None), ("empty", {}), ("a-list", []), ("missing-hash", {"scope": "declared-input-artifacts"}),
                    ("extra", {"scope": "declared-input-artifacts", "content_hash": D1, "x": 1}), ("a-string", "declared-input-artifacts")):
    R(f"workspace-{slug}", {"workspace": value}, FIELD_ERROR, G_WORKSPACE)
for slug, value in (("another-scope", "workspace"), ("none", None), ("case", "Declared-Input-Artifacts"), ("empty", "")):
    R(f"workspace-scope-{slug}", {"workspace": {"scope": value, "content_hash": gen()["workspace"]["content_hash"]}},
      "workspace_input_binding_mismatch", G_SCOPE)
for slug, value in (("another-digest", D1), ("none", None), ("empty", ""), ("not-a-digest", "x"), ("upper-case", gen()["workspace"]["content_hash"].upper()),
                    ("closure-of-other-bytes", closure_id({"inputs.txt": b"other"})), ("closure-with-another-name", closure_id({"input.txt": FILES["inputs.txt"]}))):
    R(f"workspace-hash-{slug}", {"workspace": {"scope": "declared-input-artifacts", "content_hash": value}}, "workspace_input_binding_mismatch", G_HASH)
R("workspace-covers-every-input", {"inputs": [{"source_id": "src:a", "revision_id": D1, "artifact": ref("inputs.txt")},
                                              {"source_id": "src:b", "revision_id": D2, "artifact": ref("second.txt")}],
                                   "workspace": {"scope": "declared-input-artifacts", "content_hash": closure_id({"inputs.txt": FILES["inputs.txt"]})}},
  "workspace_input_binding_mismatch", G_HASH, INPUT_WORLD)
R("workspace-covers-only-the-inputs", {"workspace": {"scope": "declared-input-artifacts", "content_hash": closure_id({"inputs.txt": FILES["inputs.txt"], "runner.txt": FILES["runner.txt"]})}},
  "workspace_input_binding_mismatch", G_HASH)
CASES.refusal("validate_generation", "workspace-bytes-missing-from-the-files", args=[gen(), MEMBERS, {k: v for k, v in BYTES.items() if k != "inputs.txt"}],
              raises="builtins.KeyError", message="'inputs.txt'", guard=G_FILES_LOOKUP, beyond=BEYOND)
for field, path in (("patch", "patch.diff"), ("environment", "environment.json"), ("dependencies", "deps.txt"), ("container", "container.txt")):
    for slug, value in (("another-text", "none"), ("none", None), ("a-number", 5), ("empty-dict", {}), ("a-string-path", path)):
        R(f"{field}-{slug}", {field: value}, FIELD_ERROR, BOUND_FIELDS, INPUT_WORLD)
    R(f"{field}-with-the-wrong-role", {field: ref("run.log")}, BIND, BOUND_MISMATCH, INPUT_WORLD)
    R(f"{field}-with-another-hash", {field: {"path": path, "content_hash": D1}}, BIND, BOUND_MISMATCH, INPUT_WORLD)
    R(f"{field}-not-a-member", {field: ref("second.txt")}, BIND, BOUND_MISMATCH, INPUT_WORLD)
R("patch-is-checked-before-the-environment", {"patch": None, "environment": None}, FIELD_ERROR, BOUND_FIELDS)
R("environment-is-checked-before-the-dependencies", {"environment": None, "dependencies": None}, FIELD_ERROR, BOUND_FIELDS)
R("dependencies-are-checked-before-the-container", {"dependencies": None, "container": None}, FIELD_ERROR, BOUND_FIELDS)
R("container-with-the-dependency-role", {"container": ref("deps.txt")}, BIND, BOUND_MISMATCH, INPUT_WORLD)
R("environment-with-the-patch-role", {"environment": ref("patch.diff")}, BIND, BOUND_MISMATCH, INPUT_WORLD)
for slug, value in (("none", None), ("empty", {}), ("a-list", []), ("missing-artifact", {"name": "a", "version": "1", "schema_version": "1"}),
                    ("extra", {"name": "a", "version": "1", "schema_version": "1", "artifact": ref("runner.txt"), "x": 1})):
    R(f"tool-{slug}", {"tool": value}, FIELD_ERROR, G_TOOL)
for field in ("name", "version", "schema_version"):
    for slug, value in (("empty", ""), ("none", None), ("a-space", "a b"), ("a-number", 1)):
        R(f"tool-{field.replace('_', '-')}-{slug}", {f"tool.{field}": value}, NAME_ERROR, G_TOOL_NAME)
for slug, artifact in (("not-a-member", ref("notes.md")), ("another-hash", {"path": "runner.txt", "content_hash": D1}), ("input-role", ref("inputs.txt")),
                       ("output-role", ref("result.txt"))):
    R(f"tool-artifact-{slug}", {"tool.artifact": artifact}, BIND, BOUND_MISMATCH)
R("tool-artifact-none", {"tool.artifact": None}, FIELD_ERROR, BOUND_FIELDS)
R("tool-names-are-checked-before-the-artifact", {"tool.version": "", "tool.artifact": None}, NAME_ERROR, G_TOOL_NAME)
for slug, value in (("none", None), ("empty", {}), ("missing-context", {k: v for k, v in gen()["model"].items() if k != "context"}),
                    ("extra", {**gen()["model"], "x": 1}), ("a-list", [])):
    R(f"model-{slug}", {"model": value}, FIELD_ERROR, G_MODEL)
for field in ("identity", "weights", "adapter", "quantization"):
    for slug, value in (("empty", ""), ("none", None), ("a-space", "a b"), ("a-number", 1), ("a-dict", {})):
        R(f"model-{field}-{slug}", {f"model.{field}": value}, NAME_ERROR, G_MODEL_NAME)
for field in ("prompt", "context"):
    for slug, value in (("another-text", "none"), ("none", None), ("a-number", 1), ("empty-dict", {}), ("a-bare-path", "prompt.txt")):
        R(f"model-{field}-{slug}", {f"model.{field}": value}, FIELD_ERROR, BOUND_FIELDS)
    R(f"model-{field}-with-the-output-role", {f"model.{field}": ref("result.txt")}, BIND, BOUND_MISMATCH)
    R(f"model-{field}-with-the-tool-role", {f"model.{field}": ref("runner.txt")}, BIND, BOUND_MISMATCH)
    R(f"model-{field}-not-a-member", {f"model.{field}": ref("prompt.txt")}, BIND, BOUND_MISMATCH)
    R(f"model-{field}-with-another-hash", {f"model.{field}": {"path": "notes.md", "content_hash": D1}}, BIND, BOUND_MISMATCH, INPUT_WORLD)
R("model-names-are-checked-before-the-prompt", {"model.quantization": "", "model.prompt": None}, NAME_ERROR, G_MODEL_NAME)
R("model-prompt-is-checked-before-the-context", {"model.prompt": None, "model.context": None}, FIELD_ERROR, BOUND_FIELDS)
for slug, value in (("none", None), ("a-list", []), ("a-string", "p"), ("a-tuple", ()), ("a-number", 1)):
    R(f"parameters-{slug}", {"parameters": value}, "invalid_execution_parameters", G_PARAMS_TYPE)
R("parameters-129-entries", {"parameters": {f"p{index}": 0 for index in range(129)}}, "invalid_execution_parameters", G_PARAMS_SIZE)
for slug, value in (("true", True), ("false", False), ("a-float", 1.0), ("none", None), ("case", "Unknown"), ("empty", ""), ("a-list", [1]),
                    ("bytes", b"1"), ("a-string-number", "1"), ("padded", "unknown ")):
    R(f"seed-{slug}", {"seed": value}, "invalid_execution_seed", G_SEED)
R("interval-ends-one-second-early", {"finished_at": "2026-09-09T23:59:59Z"}, "invalid_execution_interval", G_INTERVAL)
R("interval-ends-one-microsecond-early", {"started_at": "2026-09-10T00:00:00.000001Z", "finished_at": "2026-09-10T00:00:00Z"}, "invalid_execution_interval", G_INTERVAL)
R("interval-ends-early-in-another-zone", {"finished_at": "2026-09-10T00:30:00+01:00"}, "invalid_execution_interval", G_INTERVAL)
R("interval-begins-late-in-another-zone", {"started_at": "2026-09-10T02:00:00+01:00", "finished_at": "2026-09-10T00:59:00Z"}, "invalid_execution_interval", G_INTERVAL)
for field in ("started_at", "finished_at"):
    for slug, value, reason in (("no-zone", "2026-09-10T00:00:00", "timestamp_requires_explicit_timezone"), ("none", None, "timestamp_requires_explicit_timezone"),
                                ("date-only", "2026-09-10", "timestamp_requires_explicit_timezone"), ("month-thirteen", "2026-13-10T00:00:00Z", "invalid_timestamp"),
                                ("a-number", 1, "timestamp_requires_explicit_timezone")):
        R(f"{field.replace('_', '-')}-{slug}", {field: value}, reason, G_FINISHED if field == "finished_at" else ('timestamp(payload["started_at"])', 1))
R("finish-time-is-read-before-the-start-time", {"started_at": "x", "finished_at": "y"}, "timestamp_requires_explicit_timezone", G_FINISHED)
for field in ("outputs", "logs"):
    for slug, value in (("empty", []), ("none", None), ("a-string", "result.txt"), ("a-dict", {}), ("257-items", [None] * 257)):
        R(f"{field}-{slug}", {field: value}, LIST_ERROR, G_LIST_BOUND)
R("output-with-the-log-role", {"outputs": [ref("run.log")]}, BIND, BOUND_MISMATCH)
R("output-with-another-hash", {"outputs": [{"path": "result.txt", "content_hash": D1}]}, BIND, BOUND_MISMATCH)
R("output-not-a-member", {"outputs": [ref("result2.txt")]}, BIND, BOUND_MISMATCH)
R("output-a-string", {"outputs": ["result.txt"]}, FIELD_ERROR, BOUND_FIELDS)
R("output-second-is-bad", {"outputs": [ref("result.txt"), None]}, FIELD_ERROR, BOUND_FIELDS)
R("log-with-the-output-role", {"logs": [ref("result.txt")]}, BIND, BOUND_MISMATCH)
R("log-with-another-hash", {"logs": [{"path": "run.log", "content_hash": D1}]}, BIND, BOUND_MISMATCH)
R("log-not-a-member", {"logs": [ref("run2.log")]}, BIND, BOUND_MISMATCH)
R("log-a-string", {"logs": ["run.log"]}, FIELD_ERROR, BOUND_FIELDS)
R("outputs-are-checked-before-the-logs", {"outputs": None, "logs": None}, LIST_ERROR, G_LIST_BOUND)
R("outputs-repeated", {"outputs": [ref("result.txt"), ref("result.txt")]}, "duplicate_execution_artifact", G_DUPLICATE_ARTIFACT)
R("logs-repeated", {"logs": [ref("run.log"), ref("run.log")]}, "duplicate_execution_artifact", G_DUPLICATE_ARTIFACT)
R("outputs-repeated-before-the-logs-are-checked", {"outputs": [ref("result.txt"), ref("result.txt")], "logs": None}, "duplicate_execution_artifact", G_DUPLICATE_ARTIFACT)
for slug, value in (("another", "ok"), ("none", None), ("case", "Passed"), ("empty", ""), ("padded", "passed "), ("true", True)):
    R(f"outcome-{slug}", {"outcome": value}, "invalid_execution_outcome", G_OUTCOME)
for outcome in ("passed", "failed", "skipped"):
    R(f"hypothesis-asserts-{outcome}", {"record_type": "hypothesis", "outcome": outcome}, "hypothesis_cannot_assert_outcome", G_HYPOTHESIS)
CASES.refusal("validate_generation", "outcome-a-list", args=[gen({"outcome": ["passed"]}), MEMBERS, BYTES], raises="builtins.TypeError",
              message="cannot use 'list' as a set element (unhashable type: 'list')", guard=G_OUTCOME, beyond=BEYOND)
R("outcome-is-checked-before-the-hypothesis-rule", {"record_type": "hypothesis", "outcome": "bad"}, "invalid_execution_outcome", G_OUTCOME)
for slug, value in (("none", None), ("a-list", []), ("a-string", "u"), ("a-tuple", ())):
    R(f"units-{slug}", {"units": value}, "invalid_execution_units", G_UNITS_TYPE)
R("units-129-entries", {"units": {f"u{index}": "x" for index in range(129)}}, "invalid_execution_units", G_UNITS_SIZE)
for slug, value in (("value-a-number", {"a": 1}), ("value-none", {"a": None}), ("value-a-list", {"a": ["x"]}), ("key-a-number", {1: "x"}),
                    ("second-value-bad", {"a": "x", "b": 2}), ("key-none", {None: "x"})):
    R(f"units-{slug}", {"units": value}, "invalid_execution_units", G_UNITS_TEXT)
for field in ("warnings", "limits"):
    for slug, value in (("none", None), ("a-string", "w"), ("129-items", ["w"] * 129), ("a-tuple", ())):
        R(f"{field}-{slug}", {field: value}, LIST_ERROR, TEXT_LIST)
    for slug, value in (("item-a-number", [1]), ("item-too-long", ["w" * 4097]), ("item-none", [None])):
        R(f"{field}-{slug}", {field: value}, TEXT_ERROR, TEXT_ITEM)
R("warnings-are-checked-before-the-limits", {"warnings": None, "limits": None}, LIST_ERROR, TEXT_LIST)
R("warnings-items-are-checked-before-the-limits", {"warnings": [1], "limits": None}, TEXT_ERROR, TEXT_ITEM)
for slug, value in (("none", None), ("empty", {}), ("a-list", []), ("missing-suite", {"suite_revision": "s", "checks": ["c"], "environment": ref("environment.json")}),
                    ("extra", {**gen()["verification_scope"], "x": 1})):
    R(f"scope-{slug}", {"verification_scope": value}, FIELD_ERROR, G_SCOPE_FIELDS)
for slug, value in (("empty", ""), ("none", None), ("a-space", "a b"), ("a-number", 1)):
    R(f"scope-suite-revision-{slug}", {"verification_scope.suite_revision": value}, NAME_ERROR, G_SUITE_REVISION)
for slug, artifact in (("not-a-member", ref("notes.md")), ("another-hash", {"path": "suite.txt", "content_hash": D1}), ("tool-role", ref("runner.txt")),
                       ("input-role", ref("inputs.txt"))):
    R(f"scope-suite-{slug}", {"verification_scope.suite": artifact}, BIND, BOUND_MISMATCH)
R("scope-suite-none", {"verification_scope.suite": None}, FIELD_ERROR, BOUND_FIELDS)
for slug, value in (("empty", []), ("none", None), ("a-string", "c1"), ("257-items", ["c"] * 257)):
    R(f"scope-checks-{slug}", {"verification_scope.checks": value}, LIST_ERROR, G_CHECKS)
for slug, value in (("a-number", [1]), ("none", [None]), ("a-list", [["c"]]), ("second-a-number", ["c", 2])):
    R(f"scope-check-{slug}", {"verification_scope.checks": value}, "invalid_verification_scope", G_CHECK_TYPE)
for slug, value in (("empty", [""]), ("a-space", ["a b"]), ("starts-with-a-dot", [".c"]), ("257-characters", ["c" * 257])):
    R(f"scope-check-name-{slug}", {"verification_scope.checks": value}, NAME_ERROR, G_CHECK_NAME)
R("scope-checks-repeated", {"verification_scope.checks": ["c", "c"]}, "invalid_verification_scope", G_CHECK_DUPLICATE)
R("scope-checks-repeated-not-adjacent", {"verification_scope.checks": ["c", "d", "c"]}, "invalid_verification_scope", G_CHECK_DUPLICATE)
R("scope-checks-repeated-and-invalid-name-after", {"verification_scope.checks": ["c", "c", ""]}, NAME_ERROR, G_CHECK_NAME)
R("scope-suite-is-checked-before-the-checks", {"verification_scope.suite": None, "verification_scope.checks": []}, FIELD_ERROR, BOUND_FIELDS)
for slug, value in (("another-artifact", ref("env2.json")), ("none", None), ("unknown", "unknown"), ("another-hash", {"path": "environment.json", "content_hash": D1}),
                    ("a-string", "environment.json")):
    R(f"scope-environment-{slug}", {"verification_scope.environment": value}, "verification_environment_mismatch", G_ENVIRONMENT, INPUT_WORLD)
R("scope-environment-unknown-against-a-reference", {"environment": "unknown"}, "verification_environment_mismatch", G_ENVIRONMENT)
for slug, value in (("none", None), ("empty", {}), ("a-list", []), ("missing-limitations", {"mode": "current", "cutoff": None}),
                    ("extra", {"mode": "current", "cutoff": None, "limitations": [], "x": 1})):
    R(f"temporal-{slug}", {"temporal": value}, FIELD_ERROR, G_TEMPORAL)
for slug, value in (("another", "past"), ("none", None), ("case", "Current"), ("empty", ""), ("underscore", "historical_audit"), ("a-list", ["current"])):
    R(f"temporal-mode-{slug}", {"temporal.mode": value}, "invalid_temporal_mode", G_MODE)
for slug, value, reason in (("no-zone", "2026-09-09T00:00:00", "timestamp_requires_explicit_timezone"), ("a-number", 5, "timestamp_requires_explicit_timezone"),
                            ("month-thirteen", "2026-13-09T00:00:00Z", "invalid_timestamp")):
    R(f"temporal-cutoff-{slug}", {"temporal.mode": "historical-audit", "temporal.cutoff": value}, reason, G_CUTOFF_TIME)
R("temporal-current-with-a-cutoff", {"temporal.cutoff": "2026-09-09T00:00:00Z"}, "temporal_cutoff_required", G_CUTOFF_RULE)
R("temporal-historical-audit-without-a-cutoff", {"temporal.mode": "historical-audit"}, "temporal_cutoff_required", G_CUTOFF_RULE)
R("temporal-historical-available-without-a-cutoff", {"temporal.mode": "historical-available"}, "temporal_cutoff_required", G_CUTOFF_RULE)
R("temporal-cutoff-is-parsed-before-the-mode-rule", {"temporal.cutoff": "x"}, "timestamp_requires_explicit_timezone", G_CUTOFF_TIME)
R("temporal-cutoff-one-second-after-the-start", {"temporal.mode": "historical-audit", "temporal.cutoff": "2026-09-10T00:00:01Z"},
  "execution_input_cutoff_after_start", G_CUTOFF_AFTER)
R("temporal-cutoff-one-microsecond-after-the-start", {"temporal.mode": "historical-available", "temporal.cutoff": "2026-09-10T00:00:00.000001Z"},
  "execution_input_cutoff_after_start", G_CUTOFF_AFTER)
R("temporal-cutoff-after-the-start-in-another-zone", {"temporal.mode": "historical-audit", "temporal.cutoff": "2026-09-10T01:00:00.5+01:00"},
  "execution_input_cutoff_after_start", G_CUTOFF_AFTER)
for field in ("prompt", "context"):
    R(f"temporal-historical-{field}-outside-the-inputs", {"temporal.mode": "historical-audit", "temporal.cutoff": "2026-09-09T00:00:00Z",
                                                         f"model.{field}": ref("prompt.txt")}, "execution_historical_context_input_required",
      G_HISTORICAL_CONTEXT, INPUT_WORLD)
R("temporal-historical-prompt-among-the-inputs-but-context-outside", {
    "temporal.mode": "historical-audit", "temporal.cutoff": "2026-09-09T00:00:00Z",
    "inputs": [{"source_id": "src:a", "revision_id": D1, "artifact": ref("inputs.txt")}, {"source_id": "src:b", "revision_id": D2, "artifact": ref("prompt.txt")}],
    "model.prompt": ref("prompt.txt"), "model.context": ref("notes.md")}, "execution_historical_context_input_required", G_HISTORICAL_CONTEXT, INPUT_WORLD)
R("temporal-cutoff-after-start-is-checked-before-the-context", {"temporal.mode": "historical-audit", "temporal.cutoff": "2026-09-11T00:00:00Z",
                                                                 "model.prompt": ref("prompt.txt")}, "execution_input_cutoff_after_start", G_CUTOFF_AFTER, INPUT_WORLD)
for slug, value in (("none", None), ("a-string", "l"), ("129-items", ["l"] * 129)):
    R(f"temporal-limitations-{slug}", {"temporal.limitations": value}, LIST_ERROR, TEXT_LIST)
R("temporal-limitations-item-a-number", {"temporal.limitations": [1]}, TEXT_ERROR, TEXT_ITEM)
R("temporal-limitations-are-checked-after-the-historical-rules", {"temporal.mode": "historical-audit", "temporal.cutoff": "2026-09-11T00:00:00Z",
                                                                   "temporal.limitations": None}, "execution_input_cutoff_after_start", G_CUTOFF_AFTER)
# Context artifacts are parsed before the installed validator is asked about a packet.
for slug, path, role, data, reason, guard in (
        ("json-context-that-is-not-json", "context.json", "context", b"{", "invalid_evidence_json", G_JSON),
        ("json-context-that-is-an-array", "context.json", "context", b"[]", "invalid_evidence_document", G_JSON),
        ("json-context-with-a-duplicate-key", "context.json", "context", b'{"a":1,"a":2}', "invalid_evidence_json", G_JSON),
        ("json-context-that-is-a-string", "context.json", "context", b'"x"', "invalid_evidence_document", G_JSON),
        ("json-context-undecodable", "context.json", "context", b"\xff", "invalid_evidence_json", G_JSON),
        ("json-context-empty", "context.json", "context", b"", "invalid_evidence_json", G_JSON),
        ("packet-that-is-not-json", "context.bin", "context-packet", b"\xff", "invalid_evidence_json", G_JSON),
        ("packet-that-is-an-array", "context.bin", "context-packet", b"[1]", "invalid_evidence_document", G_JSON),
        ("packet-that-is-null", "context.bin", "context-packet", b"null", "invalid_evidence_document", G_JSON)):
    members, files = world(path)
    members = {**members, path: {**members[path], "role": role, **binding(data)}}
    files = {**files, path: data}
    R(f"context-{slug}", {"inputs": [{"source_id": "src:a", "revision_id": D1, "artifact": {"path": path, "content_hash": h(data)}}],
                          "workspace": {"scope": "declared-input-artifacts", "content_hash": closure_id({path: data})}}, reason, guard,
      (members, files))
members, files = world("context.json", "notes.md")
members["context.json"] = {**members["context.json"], **binding(b"["), "role": "context"}
files["context.json"] = b"["
R("context-parsing-follows-the-sorted-paths", {"inputs": [{"source_id": "src:a", "revision_id": D1, "artifact": {"path": "context.json", "content_hash": h(b"[")}},
                                                          {"source_id": "src:b", "revision_id": D2, "artifact": ref("notes.md")}],
                                                "workspace": {"scope": "declared-input-artifacts",
                                                              "content_hash": closure_id({"context.json": b"[", "notes.md": FILES["notes.md"]})}},
  "invalid_evidence_json", G_JSON, (members, files))
members, files = world("context.json", "context.bin")
members["context.json"] = {**members["context.json"], **binding(b"["), "role": "context"}
members["context.bin"] = {**members["context.bin"], **binding(b"[1]"), "role": "context-packet"}
files["context.json"], files["context.bin"] = b"[", b"[1]"
R("context-parsing-reports-the-first-bad-path-in-sorted-order",
  {"inputs": [{"source_id": "src:a", "revision_id": D1, "artifact": {"path": "context.json", "content_hash": h(b"[")}},
              {"source_id": "src:b", "revision_id": D2, "artifact": {"path": "context.bin", "content_hash": h(b"[1]")}}],
   "workspace": {"scope": "declared-input-artifacts", "content_hash": closure_id({"context.json": b"[", "context.bin": b"[1]"})}},
  "invalid_evidence_document", G_JSON, (members, files))
# Input checks run before the context is parsed.
R("context-bad-input-comes-first", {"inputs": [{"source_id": "", "revision_id": D1, "artifact": ref("inputs.txt")}]}, NAME_ERROR, G_ITEM_SOURCE)
# The market simulation is recomputed from the record only when the record asks for it.
R("market-simulation-asked-of-a-hypothesis", {"record_type": "hypothesis", "outcome": "inconclusive", "parameters": {"market_simulation": {}}},
  "simulation_observation_required", G_SIMULATION)
R("market-simulation-with-no-settings", {"parameters": {"market_simulation": {}}}, FIELD_ERROR, G_SIMULATION)
R("market-simulation-of-the-current-mode", {"parameters": {"market_simulation": {"schema_version": "market-simulation/v1", "plan": None, "prices": None, "result": None}}},
  "simulation_historical_inputs_required", G_SIMULATION)
R("market-simulation-with-another-schema", {"parameters": {"market_simulation": {"schema_version": "x", "plan": None, "prices": None, "result": None}}},
  "simulation_schema_unsupported", G_SIMULATION)
V("market-simulation-null-is-not-asked", {"parameters": {"market_simulation": None}})

# What follows in the qualification of a context packet runs the installed validator.
PACKET_REASON = "effectful: the installed validator, whose first step scans sys.path and reads the file system, is called for a context packet"
CASES.unreached('try:\n                    validated = validate_context_packet(files[path])\n                except PacketValidatorUnavailable:\n                    raise\n                except (ValueError, TypeError) as exc:\n                    raise EvidenceInvalid("execution_context_packet_invalid") from exc', PACKET_REASON)
CASES.unreached('qualified = validated.packet.to_payload()', PACKET_REASON)
CASES.unreached('omitted = []', PACKET_REASON)
CASES.unreached('if "content" in qualified["response"]:\n                    del qualified["response"]["content"]\n                    omitted.append("/response/content")', PACKET_REASON)
CASES.unreached('qualifications[path] = {"packet_id": validated.packet_id, "native_validation": validated.to_payload(),\n                                        "qualifications": qualified, "omitted_fields": omitted,\n                                        "original": file_binding(files[path]), "authority": "not_established"}', PACKET_REASON)

# ----------------------------------------------------------------------------- a recomputed market simulation
# A record that asks for the profile carries its plan, prices and result, and the validator recomputes the result.
# The documents are built here and the result is recomputed with exact rational arithmetic, not with the stem.
def simulation_documents():
    strategy = {"schema_version": "market-buy-hold/v1", "allocations": [{"listing_id": "issuer-a:venue-a", "weight": "0.5"},
                                                                     {"listing_id": "issuer-b:venue-a", "weight": "0.5"}]}
    universe = {"schema_version": "market-simulation-universe/v1", "as_of": "2026-09-10T02:00:00Z", "basis": "historical-membership",
                "complete": True, "members": [{"listing_id": "issuer-a:venue-a", "status": "active"},
                                              {"listing_id": "issuer-b:venue-a", "status": "delisted"}], "excluded": []}
    plan = {"schema_version": "market-simulation-plan/v1", "strategy": None, "universe": None, "evaluation": "held-out",
            "fold": {"index": 1, "count": 1}, "selected_at": "2026-09-10T00:30:00Z", "selection_cutoff": "2026-09-10T01:00:00Z",
            "training": {"start": "2026-09-01T00:00:00Z", "end": "2026-09-02T00:00:00Z"},
            "validation": {"start": "2026-09-02T00:00:00Z", "end": "2026-09-03T00:00:00Z"},
            "test": {"start": "2026-09-10T02:00:00Z", "end": "2026-09-10T04:00:00Z"},
            "selection_history": [{"trial_id": "discarded-fit", "evaluated_until": "2026-09-03T00:00:00Z", "outcome": "rejected"}],
            "benchmark": "benchmark:venue-a", "capital": "1000", "currency": "USD", "precision": {"money": "0.01", "ratio": "0.000001"},
            "costs": {"commission_bps": "50", "spread_bps": "30", "slippage_bps": "20"},
            "fill": {"model": "fractional-close", "max_volume_participation": "0.01", "cash_shortfall": "refuse"},
            "adjustment": {"basis": "split-dividend-adjusted", "lineage": ["split-a", "dividend-b"], "cash_distributions": "embedded"},
            "metric_definitions": {"net_profit": "liquidation-equity-minus-initial-capital/v1",
                                   "net_return": "net-profit-divided-by-initial-capital/v1",
                                   "benchmark_return": "gross-close-price-return/v1",
                                   "max_drawdown": "maximum-peak-to-liquidation-equity-decline/v1"},
            "excluded_data": [], "unresolved_bias": []}
    prices = {"schema_version": "market-simulation-prices/v1", "currency": "USD", "adjustment_lineage": ["split-a", "dividend-b"], "bars": []}
    for hour, values in ((2, ("100", "50", "100")), (3, ("110", "40", "103"))):
        for listing, value in zip(("issuer-a:venue-a", "issuer-b:venue-a", "benchmark:venue-a"), values, strict=True):
            prices["bars"].append({"listing_id": listing, "start": f"2026-09-10T0{hour}:00:00Z", "end": f"2026-09-10T0{hour + 1}:00:00Z",
                                   "close": value, "volume": "10000", "complete": True, "adjustment_basis": "split-dividend-adjusted"})
    return {"strategy.json": strategy, "universe.json": universe, "plan.json": plan, "prices.json": prices}


def simulation_result(data, payload):
    plan, strategy, prices = (data[name] for name in ("plan.json", "strategy.json", "prices.json"))
    capital = Fraction(plan["capital"])
    drag = sum(Fraction(value) for value in plan["costs"].values()) / 10000
    timeline = sorted({bar["end"] for bar in prices["bars"]})
    closes = {(bar["end"], bar["listing_id"]): Fraction(bar["close"]) for bar in prices["bars"]}
    cash, positions = capital, {}
    for allocation in strategy["allocations"]:
        listing, budget = allocation["listing_id"], capital * Fraction(allocation["weight"])
        cash -= budget
        positions[listing] = budget / closes[timeline[0], listing] / (1 + drag)
    amounts = []
    for instant in timeline:
        liquidation = cash
        for listing, units in positions.items():
            sale = units * closes[instant, listing]
            liquidation += sale - sale * drag
        amounts.append(liquidation)
    drawdowns = [(max([capital, *amounts[:index + 1]]) - value) / max([capital, *amounts[:index + 1]]) for index, value in enumerate(amounts)]

    def rounded(value, kind):
        with localcontext() as context:
            context.prec = 80
            context.rounding = "ROUND_HALF_EVEN"
            return str((Decimal(value.numerator) / Decimal(value.denominator)).quantize(Decimal(plan["precision"][kind])))

    settings = payload["parameters"]["market_simulation"]
    computation = cid("market-simulation/v1", {"settings": {key: value for key, value in settings.items() if key != "result"},
                                               "inputs": payload["inputs"], "seed": payload["seed"],
                                               "parameters": {key: value for key, value in payload["parameters"].items() if key != "market_simulation"}})
    return {"schema_version": "market-simulation-result/v1", "computation_id": computation, "evaluation": plan["evaluation"], "fold": plan["fold"],
            "currency": plan["currency"], "net_profit": rounded(amounts[-1] - capital, "money"),
            "net_return": rounded((amounts[-1] - capital) / capital, "ratio"),
            "benchmark_return": rounded(closes[timeline[-1], plan["benchmark"]] / closes[timeline[0], plan["benchmark"]] - 1, "ratio"),
            "max_drawdown": rounded(max(drawdowns), "ratio"),
            "equity_curve": [{"at": instant.replace("Z", "+00:00"), "liquidation_equity": rounded(value, "money")}
                             for instant, value in zip(timeline, amounts, strict=True)]}


def simulation(alter=None):
    """The payload, members and files of a record whose simulation result is recomputed from its plan and prices."""
    data = simulation_documents()
    files = {path: FILES[path] for path in BASE}
    for path in ("strategy.json", "universe.json"):
        files[path] = canon(data[path])
    base = gen()
    data["plan.json"]["run_configuration"] = {key: copy.deepcopy(base[key]) for key in (
        "seed", "tool", "model", "environment", "dependencies", "container", "patch", "verification_scope")}
    data["plan.json"]["run_configuration"]["parameters"] = {}
    data["plan.json"].update(strategy={"path": "strategy.json", "content_hash": h(files["strategy.json"])},
                             universe={"path": "universe.json", "content_hash": h(files["universe.json"])})
    files["plan.json"], files["prices.json"] = canon(data["plan.json"]), canon(data["prices.json"])

    def reference(path):
        return {"path": path, "content_hash": h(files[path])}

    names = ("strategy.json", "universe.json", "plan.json", "prices.json")
    payload = gen({"inputs": [{"source_id": f"sim:{path}", "revision_id": D1, "artifact": reference(path)} for path in names],
                   "temporal.mode": "historical-audit", "temporal.cutoff": "2026-09-10T04:30:00Z",
                   "started_at": "2026-09-10T04:50:00Z", "finished_at": "2026-09-10T04:51:00Z", "units": {"net_profit": "USD"}})
    payload["parameters"] = {"market_simulation": {"schema_version": "market-simulation/v1", "plan": reference("plan.json"),
                                                   "prices": reference("prices.json"), "result": None}}
    payload["workspace"]["content_hash"] = closure_id({path: files[path] for path in names})
    result = simulation_result(data, payload)
    if alter is not None:
        alter(result)
    files["result.txt"] = canon(result)
    payload["parameters"]["market_simulation"]["result"] = reference("result.txt")
    payload["outputs"] = [reference("result.txt")]
    members = {path: {"path": path, **binding(files[path]), "role": "input" if path in names else ROLES[path]} for path in files}
    return payload, members, files


CASES.value("validate_generation", "market-simulation-recomputed", args=list(simulation()))
CASES.value("validate_generation", "market-simulation-whose-result-differs", args=list(simulation(lambda result: result.update(net_profit="0.00"))))

# ----------------------------------------------------------------------------- validate_receipt
SCOPE = gen()["verification_scope"]
TARGET_ID = cid("evidence-execution-record/v1", gen())
FINISHED = "2026-09-10T00:01:00Z"


def target_record(**changes):
    """The validated record a receipt names: only the fields a receipt is compared with."""
    record = {"record_id": TARGET_ID, "record_type": "observation",
              "payload": {"episode_id": "ep", "task_id": "task", "run_id": "run", "verification_scope": SCOPE, "finished_at": FINISHED}}
    record.update(changes)
    return record


RECORDS = {TARGET_ID: target_record()}


def counts(**changes):
    value = {"passed": 1, "failed": 0, "skipped": 0, "inconclusive": 0}
    value.update(changes)
    return value


def assertion(check="c1", outcome="passed", **changes):
    value = {"check_id": check, "outcome": outcome, "expected": "9.50", "actual": "9.50", "comparison": "decimal-equality/1"}
    value.update(changes)
    return value


def receipt(edits=None, **more):
    edits = {**(edits or {}), **more}
    value = {"record_type": "verification-receipt", "target_record_id": TARGET_ID, "episode_id": "ep", "task_id": "task", "run_id": "run",
             "evaluator": "evaluator", "scope": copy.deepcopy(SCOPE), "started_at": "2026-09-10T00:02:00Z", "finished_at": "2026-09-10T00:03:00Z",
             "outcome": "passed", "assertions": [assertion()], "counts": counts(), "logs": [ref("evaluation.log")], "warnings": [], "limits": []}
    return edit(value, edits)


def RV(slug, edits=None, records=None, members=None, **more):
    CASES.value("validate_receipt", slug, args=[receipt(edits, **more), RECORDS if records is None else records, MEMBERS if members is None else members])


def RR(slug, edits, reason, guard, records=None, members=None, **more):
    CASES.refusal("validate_receipt", slug, args=[receipt(edits, **more), RECORDS if records is None else records, MEMBERS if members is None else members],
                  raises=INVALID, message=reason, guard=guard)


RV("passed")
CASES.value("validate_receipt", "keyword-arguments", kwargs={"members": MEMBERS, "records": RECORDS, "payload": receipt()})
RV("failed", {"outcome": "failed", "assertions": [assertion(outcome="failed")], "counts": counts(passed=0, failed=1)})
RV("failed-with-an-incomplete-scope", {"outcome": "failed", "scope.checks": ["c1", "c2"], "assertions": [assertion(outcome="failed")],
                                       "counts": counts(passed=0, failed=1)},
   {TARGET_ID: target_record(payload={**target_record()["payload"], "verification_scope": {**SCOPE, "checks": ["c1", "c2"]}})})
RV("failed-with-one-passed-and-one-failed", {"outcome": "failed", "scope.checks": ["c1", "c2"],
                                              "assertions": [assertion(), assertion("c2", "failed")], "counts": counts(passed=1, failed=1)},
   {TARGET_ID: target_record(payload={**target_record()["payload"], "verification_scope": {**SCOPE, "checks": ["c1", "c2"]}})})
RV("skipped-without-assertions", {"outcome": "skipped", "assertions": [], "counts": counts(passed=0)})
RV("inconclusive-with-an-inconclusive-assertion", {"outcome": "inconclusive", "assertions": [assertion(outcome="inconclusive")],
                                                    "counts": counts(passed=0, inconclusive=1)})
RV("skipped-with-a-passing-assertion", {"outcome": "skipped", "assertions": [assertion()], "counts": counts()})
RV("inconclusive-with-no-assertion-and-a-longer-scope", {"outcome": "inconclusive", "assertions": [], "counts": counts(passed=0), "scope.checks": ["c1", "c2"]},
   {TARGET_ID: target_record(payload={**target_record()["payload"], "verification_scope": {**SCOPE, "checks": ["c1", "c2"]}})})
two_scope = {**SCOPE, "checks": ["c1", "c2", "c3"]}
two_records = {TARGET_ID: target_record(payload={**target_record()["payload"], "verification_scope": two_scope})}
RV("three-checks-all-passed", {"scope.checks": ["c1", "c2", "c3"], "assertions": [assertion("c3"), assertion("c1"), assertion("c2")],
                               "counts": counts(passed=3)}, two_records)
RV("assertions-of-every-outcome", {"outcome": "failed", "scope.checks": ["c1", "c2", "c3", "c4"],
                                    "assertions": [assertion("c1"), assertion("c2", "failed"), assertion("c3", "skipped"), assertion("c4", "inconclusive")],
                                    "counts": {"passed": 1, "failed": 1, "skipped": 1, "inconclusive": 1}},
   {TARGET_ID: target_record(payload={**target_record()["payload"], "verification_scope": {**SCOPE, "checks": ["c1", "c2", "c3", "c4"]}})})
RV("receipt-starts-when-the-target-finished", {"started_at": FINISHED})
RV("receipt-starts-and-finishes-at-the-same-instant", {"started_at": "2026-09-10T00:02:00Z", "finished_at": "2026-09-10T00:02:00Z"})
RV("receipt-times-in-other-zones", {"started_at": "2026-09-10T01:02:00+01:00", "finished_at": "2026-09-09T20:03:00-04:00"})
RV("two-logs", {"logs": [ref("run.log"), ref("evaluation.log")]})
RV("two-logs-in-reverse-name-order", {"logs": [ref("evaluation.log"), ref("run.log")]})
RV("warnings-and-limits", {"warnings": ["w"], "limits": ["l"]})
RV("assertion-text-fields-are-free-form", {"assertions": [assertion(expected=[1, 2], actual={"a": None})]})
RV("evaluator-names", {"evaluator": "a" * 256})
RV("assertion-comparison-name", {"assertions": [assertion(comparison="exact-rational-reference/1")]})
RV("256-assertions", {"scope.checks": [f"c{index}" for index in range(256)], "assertions": [assertion(f"c{index}") for index in range(256)],
                      "counts": counts(passed=256)},
   {TARGET_ID: target_record(payload={**target_record()["payload"], "verification_scope": {**SCOPE, "checks": [f"c{index}" for index in range(256)]}})})
RV("another-target-among-records", records={TARGET_ID: target_record(), D2: target_record(record_id=D2, record_type="hypothesis")})
RV("the-target-record-id-is-reported-from-the-record", {"target_record_id": D2},
   {D2: target_record(record_id=D3)})

RECEIPT_FIELDS = ('exact_object(payload, {"record_type", "target_record_id", "episode_id", "task_id", "run_id", "evaluator",\n'
                  '                           "scope", "started_at", "finished_at", "outcome", "assertions", "counts", "logs", "warnings", "limits"})')
for slug, edits in (("missing-the-first", {"record_type": MISSING}), ("missing-the-last", {"limits": MISSING}), ("missing-a-middle-one", {"counts": MISSING}),
                    ("an-extra-field", {"x": 1})):
    RR(f"fields-{slug}", edits, FIELD_ERROR, RECEIPT_FIELDS)
for slug, payload in (("none", None), ("a-list", []), ("an-empty-dict", {}), ("a-string", "x")):
    CASES.refusal("validate_receipt", f"fields-payload-{slug}", args=[payload, RECORDS, MEMBERS], raises=INVALID, message=FIELD_ERROR, guard=RECEIPT_FIELDS)
for slug, value in (("another", "observation"), ("none", None), ("case", "Verification-Receipt"), ("empty", ""), ("a-list", ["verification-receipt"])):
    RR(f"record-type-{slug}", {"record_type": value}, "unsupported_execution_receipt_type", 'payload["record_type"] != "verification-receipt"')
for slug, value in (("not-a-digest", "x"), ("none", None), ("short", "sha256:" + "a" * 63), ("upper-case", TARGET_ID.upper()), ("a-number", 1)):
    RR(f"target-{slug}", {"target_record_id": value}, DIGEST_ERROR, 'digest(payload["target_record_id"])')
RR("target-missing", {"target_record_id": D1}, "receipt_target_missing_or_not_observation", 'target is None or target["record_type"] != "observation"')
RR("target-missing-among-no-records", {}, "receipt_target_missing_or_not_observation", 'target is None or target["record_type"] != "observation"', records={})
RR("target-is-a-hypothesis", {}, "receipt_target_missing_or_not_observation", 'target is None or target["record_type"] != "observation"',
   records={TARGET_ID: target_record(record_type="hypothesis")})
RR("target-has-no-type", {}, "receipt_target_missing_or_not_observation", 'target is None or target["record_type"] != "observation"',
   records={TARGET_ID: target_record(record_type="Observation")})
for key in ("episode_id", "task_id", "run_id"):
    RR(f"{key.replace('_', '-')}-differs", {key: "other"}, "receipt_target_binding_mismatch", 'any(payload[key] != original[key] for key in ("episode_id", "task_id", "run_id"))')
    RR(f"{key.replace('_', '-')}-is-none", {key: None}, "receipt_target_binding_mismatch", 'any(payload[key] != original[key] for key in ("episode_id", "task_id", "run_id"))')
RR("binding-is-checked-before-the-evaluator", {"run_id": "other", "evaluator": ""}, "receipt_target_binding_mismatch",
   'any(payload[key] != original[key] for key in ("episode_id", "task_id", "run_id"))')
for slug, value in (("empty", ""), ("none", None), ("a-space", "a b"), ("a-number", 1), ("257-characters", "a" * 257)):
    RR(f"evaluator-{slug}", {"evaluator": value}, NAME_ERROR, 'name(payload["evaluator"])')
RR("scope-another-suite-revision", {"scope.suite_revision": "s/2"}, "receipt_scope_binding_mismatch", 'payload["scope"] != original["verification_scope"]')
RR("scope-another-check", {"scope.checks": ["c1", "c2"]}, "receipt_scope_binding_mismatch", 'payload["scope"] != original["verification_scope"]')
RR("scope-another-suite", {"scope.suite": ref("evaluation.log")}, "receipt_scope_binding_mismatch", 'payload["scope"] != original["verification_scope"]')
RR("scope-none", {"scope": None}, "receipt_scope_binding_mismatch", 'payload["scope"] != original["verification_scope"]')
RR("scope-an-empty-dict", {"scope": {}}, "receipt_scope_binding_mismatch", 'payload["scope"] != original["verification_scope"]')
RR("scope-checks-in-another-order", {"scope.checks": ["c2", "c1"]}, "receipt_scope_binding_mismatch", 'payload["scope"] != original["verification_scope"]',
   records={TARGET_ID: target_record(payload={**target_record()["payload"], "verification_scope": {**SCOPE, "checks": ["c1", "c2"]}})})
INTERVAL = 'not timestamp(original["finished_at"]) <= timestamp(payload["started_at"]) <= timestamp(payload["finished_at"])'
RR("receipt-starts-before-the-target-finished", {"started_at": "2026-09-10T00:00:59Z"}, "invalid_receipt_interval", INTERVAL)
RR("receipt-starts-one-microsecond-before", {"started_at": "2026-09-10T00:00:59.999999Z"}, "invalid_receipt_interval", INTERVAL)
RR("receipt-finishes-before-it-starts", {"finished_at": "2026-09-10T00:01:59Z"}, "invalid_receipt_interval", INTERVAL)
RR("receipt-finishes-one-microsecond-before-it-starts", {"started_at": "2026-09-10T00:02:00.000001Z", "finished_at": "2026-09-10T00:02:00Z"}, "invalid_receipt_interval", INTERVAL)
RR("receipt-starts-early-in-another-zone", {"started_at": "2026-09-10T01:00:59+01:00"}, "invalid_receipt_interval", INTERVAL)
for slug, value, reason in (("no-zone", "2026-09-10T00:02:00", "timestamp_requires_explicit_timezone"), ("none", None, "timestamp_requires_explicit_timezone"),
                            ("month-thirteen", "2026-13-10T00:02:00Z", "invalid_timestamp")):
    RR(f"receipt-start-{slug}", {"started_at": value}, reason, ('timestamp(payload["started_at"])', 3))
    RR(f"receipt-finish-{slug}", {"finished_at": value}, reason, ('timestamp(payload["finished_at"])', 2))
for slug, value in (("another", "ok"), ("none", None), ("case", "Passed"), ("empty", ""), ("true", True)):
    RR(f"outcome-{slug}", {"outcome": value}, "invalid_receipt_outcome", ('payload["outcome"] not in OUTCOMES', 2))
CASES.refusal("validate_receipt", "outcome-a-list", args=[receipt({"outcome": ["passed"]}), RECORDS, MEMBERS], raises="builtins.TypeError",
              message="cannot use 'list' as a set element (unhashable type: 'list')", guard=('payload["outcome"] not in OUTCOMES', 2))
for slug, value in (("none", None), ("a-string", "a"), ("a-dict", {}), ("257-items", [None] * 257)):
    RR(f"assertions-{slug}", {"assertions": value}, LIST_ERROR, 'bounded_list(payload["assertions"])')
for slug, value in (("none", None), ("a-string", "x"), ("a-list", []), ("missing-comparison", {"check_id": "c1", "outcome": "passed", "expected": 1, "actual": 1}),
                    ("extra", {**assertion(), "x": 1}), ("empty", {})):
    RR(f"assertion-{slug}", {"assertions": [value]}, FIELD_ERROR, 'exact_object(assertion, {"check_id", "outcome", "expected", "actual", "comparison"})')
for slug, value in (("empty", ""), ("none", None), ("a-space", "a b"), ("a-number", 1)):
    RR(f"assertion-check-{slug}", {"assertions": [assertion(check=value)]}, NAME_ERROR, 'name(assertion["check_id"])')
RR("assertion-for-an-unknown-check", {"assertions": [assertion("c9")]}, "invalid_receipt_assertion",
   'check in seen or check not in expected_checks or assertion["outcome"] not in OUTCOMES')
RR("assertion-check-repeated", {"scope.checks": ["c1", "c2"], "assertions": [assertion(), assertion()]}, "invalid_receipt_assertion",
   'check in seen or check not in expected_checks or assertion["outcome"] not in OUTCOMES',
   records={TARGET_ID: target_record(payload={**target_record()["payload"], "verification_scope": {**SCOPE, "checks": ["c1", "c2"]}})})
for slug, value in (("another", "ok"), ("none", None), ("case", "Passed")):
    RR(f"assertion-outcome-{slug}", {"assertions": [assertion(outcome=value)]}, "invalid_receipt_assertion",
       'check in seen or check not in expected_checks or assertion["outcome"] not in OUTCOMES')
for slug, value in (("empty", ""), ("none", None), ("a-space", "a b"), ("a-number", 1)):
    RR(f"assertion-comparison-{slug}", {"assertions": [assertion(comparison=value)]}, NAME_ERROR, 'name(assertion["comparison"])')
RR("assertion-fields-before-the-check", {"assertions": [{**assertion(), "x": 1, "check_id": ""}]}, FIELD_ERROR,
   'exact_object(assertion, {"check_id", "outcome", "expected", "actual", "comparison"})')
RR("assertion-check-before-the-comparison", {"assertions": [assertion(check="", comparison="")]}, NAME_ERROR, 'name(assertion["check_id"])')
RR("assertion-check-set-before-the-comparison", {"assertions": [assertion(check="c9", comparison="")]}, "invalid_receipt_assertion",
   'check in seen or check not in expected_checks or assertion["outcome"] not in OUTCOMES')
COUNTS = 'not isinstance(payload["counts"], dict) or any(type(value) is not int for value in payload["counts"].values())\n            or payload["counts"] != counts'
for slug, value in (("none", None), ("a-list", []), ("a-string", "x"), ("an-empty-dict", {}), ("missing-a-key", {"passed": 1, "failed": 0, "skipped": 0}),
                    ("an-extra-key", {**counts(), "x": 0}), ("one-too-many", counts(passed=2)), ("one-too-few", counts(passed=0)), ("negative", counts(passed=2, failed=-1)),
                    ("a-float", counts(passed=1.0)), ("true-for-one", counts(passed=True)), ("false-for-zero", counts(failed=False)),
                    ("a-string-number", counts(passed="1")), ("none-value", counts(skipped=None)), ("the-wrong-outcome", counts(passed=0, failed=1))):
    RR(f"counts-{slug}", {"counts": value}, "receipt_assertion_count_mismatch", COUNTS)
RR("counts-are-checked-before-the-scope-completeness", {"outcome": "passed", "scope.checks": ["c1", "c2"], "counts": counts(passed=5)}, "receipt_assertion_count_mismatch", COUNTS,
   records={TARGET_ID: target_record(payload={**target_record()["payload"], "verification_scope": {**SCOPE, "checks": ["c1", "c2"]}})})
PASSING = 'payload["outcome"] == "passed" and (not complete or counts["passed"] != len(expected_checks))'
for slug, edits, scope in (
        ("a-check-has-no-assertion", {"scope.checks": ["c1", "c2"], "assertions": [assertion()], "counts": counts()}, ["c1", "c2"]),
        ("no-assertions", {"assertions": [], "counts": counts(passed=0)}, ["c1"]),
        ("an-assertion-failed", {"assertions": [assertion(outcome="failed")], "counts": counts(passed=0, failed=1)}, ["c1"]),
        ("an-assertion-was-skipped", {"assertions": [assertion(outcome="skipped")], "counts": counts(passed=0, skipped=1)}, ["c1"]),
        ("an-assertion-was-inconclusive", {"assertions": [assertion(outcome="inconclusive")], "counts": counts(passed=0, inconclusive=1)}, ["c1"]),
        ("one-of-two-failed", {"scope.checks": ["c1", "c2"], "assertions": [assertion(), assertion("c2", "failed")], "counts": counts(passed=1, failed=1)}, ["c1", "c2"])):
    RR(f"passed-but-{slug}", edits, "passing_receipt_scope_incomplete", PASSING,
       records={TARGET_ID: target_record(payload={**target_record()["payload"], "verification_scope": {**SCOPE, "checks": scope}})})
RR("failed-without-a-failed-assertion", {"outcome": "failed"}, "failed_receipt_has_no_failed_assertion", 'payload["outcome"] == "failed" and not counts["failed"]')
RR("failed-with-no-assertion", {"outcome": "failed", "assertions": [], "counts": counts(passed=0)}, "failed_receipt_has_no_failed_assertion",
   'payload["outcome"] == "failed" and not counts["failed"]')
RR("failed-with-a-skipped-assertion", {"outcome": "failed", "assertions": [assertion(outcome="skipped")], "counts": counts(passed=0, skipped=1)},
   "failed_receipt_has_no_failed_assertion", 'payload["outcome"] == "failed" and not counts["failed"]')
for slug, value in (("empty", []), ("none", None), ("a-string", "run.log"), ("257-items", [None] * 257)):
    RR(f"logs-{slug}", {"logs": value}, LIST_ERROR, 'bounded_list(payload["logs"], minimum=1)')
RR("log-with-the-output-role", {"logs": [ref("result.txt")]}, BIND, BOUND_MISMATCH)
RR("log-not-a-member", {"logs": [ref("run2.log")]}, BIND, BOUND_MISMATCH)
RR("log-with-another-hash", {"logs": [{"path": "run.log", "content_hash": D1}]}, BIND, BOUND_MISMATCH)
RR("log-a-string", {"logs": ["run.log"]}, FIELD_ERROR, BOUND_FIELDS)
RR("log-second-is-bad", {"logs": [ref("run.log"), None]}, FIELD_ERROR, BOUND_FIELDS)
RR("logs-repeated", {"logs": [ref("run.log"), ref("run.log")]}, "duplicate_receipt_log", "len(logs) != len(set(logs))")
RR("logs-repeated-not-adjacent", {"logs": [ref("run.log"), ref("evaluation.log"), ref("run.log")]}, "duplicate_receipt_log", "len(logs) != len(set(logs))")
for field in ("warnings", "limits"):
    for slug, value in (("none", None), ("a-string", "w"), ("129-items", ["w"] * 129)):
        RR(f"{field}-{slug}", {field: value}, LIST_ERROR, TEXT_LIST)
    for slug, value in (("item-a-number", [1]), ("item-too-long", ["w" * 4097])):
        RR(f"{field}-{slug}", {field: value}, TEXT_ERROR, TEXT_ITEM)
RR("warnings-are-checked-before-the-limits", {"warnings": None, "limits": None}, LIST_ERROR, TEXT_LIST)
RR("logs-are-checked-before-the-warnings", {"logs": None, "warnings": None}, LIST_ERROR, 'bounded_list(payload["logs"], minimum=1)')

# ----------------------------------------------------------------------------- validate_closure
SOURCE = "execution:lab"


def rid(payload):
    return cid("evidence-execution-record/v1", payload)


def rcid(payload):
    return cid("evidence-verification-receipt/v1", payload)


FAILED = gen({"run_id": "initial", "outcome": "failed", "outputs": [ref("failed-result.txt")],
              "started_at": "2026-09-09T23:50:00Z", "finished_at": "2026-09-09T23:51:00Z"})
PROPOSAL = gen({"record_type": "hypothesis", "run_id": "proposal", "outcome": "inconclusive", "predecessor": rid(FAILED),
                "outputs": [ref("hypothesis.txt")], "patch": ref("patch.diff"),
                "started_at": "2026-09-09T23:54:00Z", "finished_at": "2026-09-09T23:55:00Z"})
FINAL = gen({"predecessor": rid(FAILED), "hypothesis": rid(PROPOSAL), "patch": ref("patch.diff")})
SINGLE = gen()
SINGLE_PATHS = tuple(path for path in BASE if path != "evaluation.log")
CHAIN_PATHS = (*BASE, "failed-result.txt", "hypothesis.txt", "patch.diff")


def closure(records=(SINGLE,), receipts=(), *, paths=None, selected_record=None, selected_receipt="default", source=SOURCE,
            edits=None, roles=None, extra_files=None, raw=None):
    """The closure files of a record document: the document bytes and the artifact bytes."""
    paths = paths if paths is not None else (BASE if receipts else SINGLE_PATHS)
    members = [{"path": path, **binding(FILES[path]), "role": (roles or {}).get(path, ROLES[path])} for path in sorted(paths)]
    document = {"schema_version": SCHEMA, "profile": PROFILE, "source_id": SOURCE,
                "selected_record_id": selected_record if selected_record is not None else rid(records[-1]),
                "selected_receipt_id": (rcid(receipts[-1]) if receipts else None) if selected_receipt == "default" else selected_receipt,
                "artifacts": members, "records": [{"payload": item} for item in records], "receipts": [{"payload": item} for item in receipts]}
    document = edit(document, edits or {})
    files = {RECORD_FILE: raw if raw is not None else canon(document)}
    files.update({path: FILES[path] for path in paths})
    files.update(extra_files or {})
    return files


def receipt_for(payload, **more):
    return receipt({"target_record_id": rid(payload), **more})


SINGLE_RECEIPT = receipt_for(SINGLE)
FAILED_RECEIPT = receipt_for(FAILED, **{"run_id": "initial", "started_at": "2026-09-09T23:52:00Z", "finished_at": "2026-09-09T23:53:00Z",
                                         "outcome": "failed", "assertions": [assertion(outcome="failed")], "counts": counts(passed=0, failed=1)})
CHAIN = ((FAILED, PROPOSAL, FINAL), (FAILED_RECEIPT, receipt_for(FINAL)))


def CV(slug, *args, source=SOURCE, **kwargs):
    CASES.value("validate_closure", slug, args=[source, closure(*args, **kwargs)])


def CR(slug, reason, guard, *args, source=SOURCE, via_generation=False, backstop=(), **kwargs):
    CASES.refusal("validate_closure", slug, args=[source, closure(*args, **kwargs)], raises=INVALID, message=reason, guard=guard,
                  backstop=backstop, **({"beyond": BEYOND} if via_generation else {}))


CV("one-record-without-a-receipt")
CASES.value("validate_closure", "keyword-arguments", kwargs={"files": closure(), "source_id": SOURCE})
CV("one-record-with-a-receipt", (SINGLE,), (SINGLE_RECEIPT,))
CV("one-record-with-a-receipt-that-is-not-selected", (SINGLE,), (SINGLE_RECEIPT,), selected_receipt=None)
CV("a-failed-record-with-a-failed-receipt", (FAILED,), (FAILED_RECEIPT,), paths=(*(path for path in BASE if path != "result.txt"), "failed-result.txt"))
CV("history-of-three-records-and-two-receipts", *CHAIN, paths=CHAIN_PATHS)
CV("history-selecting-the-first-receipt-of-the-first-record", *CHAIN, paths=CHAIN_PATHS, selected_record=rid(FAILED), selected_receipt=rcid(FAILED_RECEIPT))
CV("history-with-no-selected-receipt", *CHAIN, paths=CHAIN_PATHS, selected_receipt=None)
CV("history-without-receipts", (FAILED, PROPOSAL, FINAL), (), paths=tuple(path for path in CHAIN_PATHS if path != "evaluation.log"))
PREVIOUS = gen({"run_id": "initial", "outcome": "failed", "outputs": [ref("failed-result.txt")],
                "started_at": "2026-09-09T23:59:00Z", "finished_at": "2026-09-10T00:00:00Z"})
CV("a-successor-starts-when-its-predecessor-finished", (PREVIOUS, gen({"predecessor": rid(PREVIOUS)})), (),
   paths=(*SINGLE_PATHS, "failed-result.txt"))
two_receipts = (receipt_for(SINGLE), receipt_for(SINGLE, **{"evaluator": "second", "limits": ["x"]}))
CV("two-receipts-for-one-record-with-the-second-selected", (SINGLE,), two_receipts)
CV("two-receipts-for-one-record-with-the-first-selected", (SINGLE,), two_receipts, selected_receipt=rcid(two_receipts[0]))
CV("envelopes-may-carry-an-authentication-claim", (SINGLE,), (SINGLE_RECEIPT,), edits={"records.0.authentication": {"anything": [1, 2]},
                                                                                     "receipts.0.authentication": "x"})
CV("document-with-extra-artifact-order", (SINGLE,), (SINGLE_RECEIPT,), edits={"artifacts": list(reversed(closure((SINGLE,), (SINGLE_RECEIPT,)) and
                                                                                                     json.loads(closure((SINGLE,), (SINGLE_RECEIPT,))[RECORD_FILE])["artifacts"]))})
CV("source-id-with-punctuation", (SINGLE,), (), source="a:b/c@d", edits={"source_id": "a:b/c@d"})
CV("a-selected-observation-among-observations", (FAILED, SINGLE), (), paths=(*BASE[:-1], "failed-result.txt"), selected_record=rid(SINGLE))
many = [gen({"run_id": f"run{index}"}) for index in range(128)]
CV("128-records", tuple(many), (), paths=SINGLE_PATHS)
manys = [receipt_for(SINGLE, **{"limits": [f"l{index}"]}) for index in range(128)]
CV("128-receipts", (SINGLE,), tuple(manys), paths=BASE)

# Refusals, in the order the checks run.
CLOSURE_FIELDS = 'exact_object(json_document(files[RECORD_FILE]), {"schema_version", "profile", "source_id", "selected_record_id", "selected_receipt_id", "artifacts", "records", "receipts"})'
BOUNDS = "validate_file_bounds(files)"
ENVELOPE = ('exact_object(envelope, {"payload"}, {"authentication"})', 1)
RECEIPT_ENVELOPE = ('exact_object(envelope, {"payload"}, {"authentication"})', 2)
LINK = 'link is not None and (link not in records or records[link]["record_type"] != expected_type'
LINK_MISSING = "link not in records"
LINK_TYPE = 'records[link]["record_type"] != expected_type'
LINK_EPISODE = 'records[link]["episode_id"] != record["episode_id"]'
LINK_TASK = 'records[link]["task_id"] != record["task_id"]'
LINK_TIME = 'timestamp(records[link]["payload"]["finished_at"]) > timestamp(record["payload"]["started_at"])'
LINK_REASON = "execution_history_link_invalid"
SELECTED = 'selected is None or selected["record_type"] != "observation"'
SELECTED_RECEIPT = ('not any(receipt["receipt_id"] == selected_receipt and receipt["target_record_id"] == selected["record_id"] for receipt in receipts)')
CASES.refusal("validate_closure", "files-is-not-a-dict", args=[SOURCE, [RECORD_FILE]], raises=INVALID, message="artifact_bound_exceeded", guard=BOUNDS)
CASES.refusal("validate_closure", "files-is-none", args=[SOURCE, None], raises=INVALID, message="artifact_bound_exceeded", guard=BOUNDS)
CASES.refusal("validate_closure", "no-files", args=[SOURCE, {}], raises=INVALID, message="artifact_bound_exceeded", guard=BOUNDS)
CASES.refusal("validate_closure", "257-files", args=[SOURCE, {f"f{index}": b"" for index in range(257)}], raises=INVALID, message="artifact_bound_exceeded", guard=BOUNDS)
CASES.refusal("validate_closure", "file-with-an-unsafe-path", args=[SOURCE, {**closure(), "../x": b""}], raises=INVALID, message="unsafe_artifact_path", guard=BOUNDS,
              backstop='validate_members(document["artifacts"], files, RECORD_FILE)')
CASES.refusal("validate_closure", "file-that-is-not-bytes", args=[SOURCE, {**closure(), "x.txt": "text"}], raises=INVALID, message="artifact_bound_exceeded", guard=BOUNDS,
              backstop='validate_members(document["artifacts"], files, RECORD_FILE)')
CASES.refusal("validate_closure", "file-that-is-a-bytearray", args=[SOURCE, {**closure(), "x.txt": bytearray(b"x")}], raises=INVALID,
              message="artifact_bound_exceeded", guard=BOUNDS, backstop='validate_members(document["artifacts"], files, RECORD_FILE)')
CASES.refusal("validate_closure", "no-record-file", args=[SOURCE, {path: FILES[path] for path in SINGLE_PATHS}], raises=INVALID,
              message="execution_record_missing", guard="RECORD_FILE not in files")
CASES.refusal("validate_closure", "record-file-named-in-another-case", args=[SOURCE, {"Execution-Record.json": closure()[RECORD_FILE]}], raises=INVALID,
              message="execution_record_missing", guard="RECORD_FILE not in files")
for slug, data, reason in (("not-json", b"{", "invalid_evidence_json"), ("empty", b"", "invalid_evidence_json"), ("duplicate-key", b'{"a":1,"a":2}', "invalid_evidence_json"),
                           ("undecodable", b"\xff", "invalid_evidence_json"), ("an-array", b"[]", "invalid_evidence_document"),
                           ("a-string", b'"x"', "invalid_evidence_document"), ("null", b"null", "invalid_evidence_document"),
                           ("too-deep", b"[" * 66 + b"]" * 66, "invalid_evidence_json")):
    CASES.refusal("validate_closure", f"record-file-{slug}", args=[SOURCE, {RECORD_FILE: data}], raises=INVALID, message=reason,
                  guard="json_document(files[RECORD_FILE])")
for slug, edits in (("missing-the-first-field", {"schema_version": MISSING}), ("missing-the-last-field", {"receipts": MISSING}),
                    ("missing-selected-receipt", {"selected_receipt_id": MISSING}), ("an-extra-field", {"x": 1})):
    CR(f"fields-{slug}", FIELD_ERROR, CLOSURE_FIELDS, edits=edits)
for slug, value in (("another", "execution-evidence/v2"), ("none", None), ("empty", ""), ("case", "Execution-Evidence/v1"), ("a-number", 1)):
    CR(f"schema-{slug}", "execution_schema_unsupported", 'document["schema_version"] != SCHEMA', edits={"schema_version": value})
for slug, value in (("another", "execution_evidence/v2"), ("none", None), ("empty", ""), ("case", "Execution_Evidence/v1"), ("the-schema-text", SCHEMA)):
    CR(f"profile-{slug}", "execution_schema_unsupported", 'document["profile"] != PROFILE', edits={"profile": value})
CR("schema-is-checked-before-the-profile-and-both-before-the-source", "execution_schema_unsupported", 'document["schema_version"] != SCHEMA',
   edits={"schema_version": "x", "profile": "x", "source_id": "x"}, backstop='document["profile"] != PROFILE')
for slug, value in (("another", "execution:other"), ("none", None), ("empty", ""), ("case", "EXECUTION:LAB"), ("padded", SOURCE + " ")):
    CR(f"source-{slug}", "execution_source_binding_mismatch", 'document["source_id"] != source_id', edits={"source_id": value})
CR("source-argument-differs", "execution_source_binding_mismatch", 'document["source_id"] != source_id', source="other")
CR("source-argument-is-none", "execution_source_binding_mismatch", 'document["source_id"] != source_id', source=None)
for slug, value in (("none", None), ("a-dict", {}), ("a-string", "x")):
    CR(f"artifacts-{slug}", LIST_ERROR, "validate_members(document[\"artifacts\"], files, RECORD_FILE)", edits={"artifacts": value})
CR("artifact-with-an-unknown-role", "invalid_artifact_role", 'validate_members(document["artifacts"], files, RECORD_FILE)', edits={"artifacts.0.role": "other"})
CR("artifact-with-another-hash", "artifact_content_mismatch", 'validate_members(document["artifacts"], files, RECORD_FILE)', edits={"artifacts.0.content_hash": D1})
CR("file-the-document-does-not-list", "artifact_closure_incomplete", 'validate_members(document["artifacts"], files, RECORD_FILE)', extra_files={"extra.txt": b"x"})
CR("artifact-that-is-the-record-file", "artifact_membership_mismatch", 'validate_members(document["artifacts"], files, RECORD_FILE)',
   edits={"artifacts.0.path": RECORD_FILE})
CR("artifact-listed-twice", "artifact_membership_mismatch", 'validate_members(document["artifacts"], files, RECORD_FILE)',
   edits={"artifacts.1": json.loads(closure()[RECORD_FILE])["artifacts"][0]})
for slug, value in (("none", None), ("empty", []), ("a-string", "x"), ("129-items", [None] * 129)):
    CR(f"records-{slug}", LIST_ERROR, 'bounded_list(document["records"], maximum=128, minimum=1)', edits={"records": value})
for slug, value in (("none", None), ("a-string", "x"), ("a-list", []), ("empty", {}), ("extra-field", {"payload": SINGLE, "x": 1}),
                    ("authentication-only", {"authentication": {}})):
    CR(f"record-envelope-{slug}", FIELD_ERROR, ENVELOPE, edits={"records.0": value})
CR("record-from-the-generation-checks", "invalid_execution_outcome", "validate_generation(envelope[\"payload\"], members, files)",
   (gen({"outcome": "bad"}),), paths=SINGLE_PATHS, via_generation=True)
CR("record-payload-that-is-not-a-dict", FIELD_ERROR, "validate_generation(envelope[\"payload\"], members, files)", edits={"records.0.payload": None}, via_generation=True)
CR("record-listing-an-artifact-the-document-does-not", BIND, "validate_generation(envelope[\"payload\"], members, files)",
   (gen({"outputs": [ref("result2.txt")]}),), paths=SINGLE_PATHS, via_generation=True)
CR("second-record-from-the-generation-checks", "invalid_execution_outcome", "validate_generation(envelope[\"payload\"], members, files)",
   (SINGLE, gen({"run_id": "r2", "outcome": "bad"})), paths=SINGLE_PATHS, via_generation=True)
CR("record-twice", "duplicate_execution_record", 'record["record_id"] in records', (SINGLE, SINGLE))
CR("record-twice-not-adjacent", "duplicate_execution_record", 'record["record_id"] in records', (SINGLE, gen({"run_id": "r2"}), SINGLE))
CR("predecessor-not-in-the-document", LINK_REASON, LINK_MISSING, (FINAL,), paths=CHAIN_PATHS)
CR("predecessor-comes-later", LINK_REASON, LINK_MISSING, (FINAL, FAILED, PROPOSAL), paths=CHAIN_PATHS)
CR("predecessor-is-a-hypothesis", LINK_REASON, LINK_TYPE, (FAILED, PROPOSAL, gen({"predecessor": rid(PROPOSAL)})), paths=CHAIN_PATHS)
CR("hypothesis-link-is-an-observation", LINK_REASON, LINK_TYPE, (FAILED, PROPOSAL, gen({"predecessor": rid(FAILED), "hypothesis": rid(FAILED), "patch": ref("patch.diff")})),
   paths=CHAIN_PATHS)
CR("hypothesis-not-in-the-document", LINK_REASON, LINK_MISSING, (FAILED, gen({"predecessor": rid(FAILED), "hypothesis": D1, "patch": ref("patch.diff")})),
   paths=CHAIN_PATHS)
OTHER_EPISODE = gen({"run_id": "initial", "outcome": "failed", "outputs": [ref("failed-result.txt")], "episode_id": "other",
                     "started_at": "2026-09-09T23:50:00Z", "finished_at": "2026-09-09T23:51:00Z"})
CR("predecessor-from-another-episode", LINK_REASON, LINK_EPISODE, (OTHER_EPISODE, gen({"predecessor": rid(OTHER_EPISODE)})), paths=(*SINGLE_PATHS, "failed-result.txt"))
OTHER_TASK = gen({"run_id": "initial", "outcome": "failed", "outputs": [ref("failed-result.txt")], "task_id": "other",
                  "started_at": "2026-09-09T23:50:00Z", "finished_at": "2026-09-09T23:51:00Z"})
CR("predecessor-from-another-task", LINK_REASON, LINK_TASK, (OTHER_TASK, gen({"predecessor": rid(OTHER_TASK)})), paths=(*SINGLE_PATHS, "failed-result.txt"))
LATE = gen({"run_id": "initial", "outcome": "failed", "outputs": [ref("failed-result.txt")],
            "started_at": "2026-09-09T23:59:00Z", "finished_at": "2026-09-10T00:00:01Z"})
CR("predecessor-finishes-one-second-after-the-record-starts", LINK_REASON, LINK_TIME, (LATE, gen({"predecessor": rid(LATE)})), paths=(*SINGLE_PATHS, "failed-result.txt"))
LATER = gen({"run_id": "initial", "outcome": "failed", "outputs": [ref("failed-result.txt")],
             "started_at": "2026-09-09T23:59:00Z", "finished_at": "2026-09-10T00:00:00.000001Z"})
CR("predecessor-finishes-one-microsecond-after-the-record-starts", LINK_REASON, LINK_TIME, (LATER, gen({"predecessor": rid(LATER)})), paths=(*SINGLE_PATHS, "failed-result.txt"))
ZONED = gen({"run_id": "initial", "outcome": "failed", "outputs": [ref("failed-result.txt")],
             "started_at": "2026-09-09T23:59:00Z", "finished_at": "2026-09-10T01:00:01+01:00"})
CR("predecessor-finishes-after-the-start-in-another-zone", LINK_REASON, LINK_TIME, (ZONED, gen({"predecessor": rid(ZONED)})), paths=(*SINGLE_PATHS, "failed-result.txt"))
CR("hypothesis-from-another-episode", LINK_REASON, LINK_EPISODE,
   (gen({"record_type": "hypothesis", "outcome": "inconclusive", "run_id": "h", "episode_id": "other", "outputs": [ref("hypothesis.txt")],
         "started_at": "2026-09-09T23:50:00Z", "finished_at": "2026-09-09T23:51:00Z"}),
    gen({"hypothesis": rid(gen({"record_type": "hypothesis", "outcome": "inconclusive", "run_id": "h", "episode_id": "other", "outputs": [ref("hypothesis.txt")],
                                "started_at": "2026-09-09T23:50:00Z", "finished_at": "2026-09-09T23:51:00Z"}))})),
   paths=(*SINGLE_PATHS, "hypothesis.txt"))
CR("hypothesis-predecessor-does-not-match", "execution_hypothesis_predecessor_mismatch",
   'records[hypothesis]["payload"]["predecessor"] != record["payload"]["predecessor"]',
   (FAILED, PROPOSAL, gen({"hypothesis": rid(PROPOSAL), "patch": ref("patch.diff")})), paths=CHAIN_PATHS)
CR("hypothesis-has-no-predecessor-but-the-record-has-one", "execution_hypothesis_predecessor_mismatch",
   'records[hypothesis]["payload"]["predecessor"] != record["payload"]["predecessor"]',
   (FAILED, gen({"record_type": "hypothesis", "outcome": "inconclusive", "run_id": "proposal", "outputs": [ref("hypothesis.txt")], "patch": ref("patch.diff"),
                 "started_at": "2026-09-09T23:54:00Z", "finished_at": "2026-09-09T23:55:00Z"}),
    gen({"predecessor": rid(FAILED), "hypothesis": rid(gen({"record_type": "hypothesis", "outcome": "inconclusive", "run_id": "proposal",
                                                              "outputs": [ref("hypothesis.txt")], "patch": ref("patch.diff"),
                                                              "started_at": "2026-09-09T23:54:00Z", "finished_at": "2026-09-09T23:55:00Z"})), "patch": ref("patch.diff")})),
   paths=CHAIN_PATHS)
CR("predecessor-link-is-checked-before-the-hypothesis-link", LINK_REASON, LINK_MISSING, (FAILED, PROPOSAL, gen({"predecessor": D1, "hypothesis": D2})), paths=CHAIN_PATHS)
CR("predecessor-link-type-is-checked-before-the-episode", LINK_REASON, LINK_TYPE, (FAILED, PROPOSAL, gen({"predecessor": rid(PROPOSAL), "hypothesis": D1})), paths=CHAIN_PATHS,
   backstop=LINK_MISSING)
for slug, value, reason, guard in (("not-a-digest", "x", DIGEST_ERROR, 'digest(document["selected_record_id"])'),
                                   ("none", None, DIGEST_ERROR, 'digest(document["selected_record_id"])'),
                                   ("not-in-the-document", D1, "selected_execution_record_missing", SELECTED)):
    CR(f"selected-record-{slug}", reason, guard, edits={"selected_record_id": value})
CR("selected-record-is-a-hypothesis", "selected_execution_record_missing", SELECTED, (FAILED, PROPOSAL, FINAL), paths=CHAIN_PATHS, selected_record=rid(PROPOSAL))
for slug, value in (("none", None), ("a-string", "x"), ("129-items", [None] * 129)):
    CR(f"receipts-{slug}", LIST_ERROR, 'bounded_list(document["receipts"], maximum=128)', edits={"receipts": value})
for slug, value in (("none", None), ("a-string", "x"), ("a-list", []), ("extra-field", {"payload": SINGLE_RECEIPT, "x": 1})):
    CR(f"receipt-envelope-{slug}", FIELD_ERROR, RECEIPT_ENVELOPE, (SINGLE,), (SINGLE_RECEIPT,), edits={"receipts.0": value})
CR("receipt-for-another-record", "receipt_target_missing_or_not_observation", 'target is None or target["record_type"] != "observation"',
   (SINGLE,), (receipt({"target_record_id": D1}),))
CR("receipt-for-a-hypothesis", "receipt_target_missing_or_not_observation", 'target is None or target["record_type"] != "observation"',
   (FAILED, PROPOSAL, FINAL), (receipt_for(PROPOSAL, run_id="proposal"),), paths=CHAIN_PATHS)
CR("receipt-binding-differs", "receipt_target_binding_mismatch", 'any(payload[key] != original[key] for key in ("episode_id", "task_id", "run_id"))',
   (SINGLE,), (receipt_for(SINGLE, run_id="other"),))
CR("receipt-with-an-incomplete-passing-scope", "passing_receipt_scope_incomplete", PASSING, (SINGLE,),
   (receipt_for(SINGLE, assertions=[], counts=counts(passed=0)),))
CR("receipt-twice", "duplicate_verification_receipt", "receipt[\"receipt_id\"] in receipt_ids", (SINGLE,), (SINGLE_RECEIPT, SINGLE_RECEIPT))
CR("receipt-twice-not-adjacent", "duplicate_verification_receipt", "receipt[\"receipt_id\"] in receipt_ids", (SINGLE,),
   (SINGLE_RECEIPT, receipt_for(SINGLE, evaluator="second"), SINGLE_RECEIPT))
for slug, value in (("not-a-digest", "x"), ("upper-case", rcid(SINGLE_RECEIPT).upper()), ("a-number", 1)):
    CR(f"selected-receipt-{slug}", DIGEST_ERROR, "digest(selected_receipt)", (SINGLE,), (SINGLE_RECEIPT,), selected_receipt=value)
CR("selected-receipt-not-in-the-document", "selected_verification_receipt_missing", SELECTED_RECEIPT, (SINGLE,), (SINGLE_RECEIPT,), selected_receipt=D1)
CR("selected-receipt-names-no-receipt-but-there-are-none", "selected_verification_receipt_missing", SELECTED_RECEIPT, selected_receipt=D1)
CR("selected-receipt-targets-another-record", "selected_verification_receipt_missing", SELECTED_RECEIPT, *CHAIN, paths=CHAIN_PATHS,
   selected_receipt=rcid(FAILED_RECEIPT))
CR("selected-receipt-is-a-digest-of-the-record", "selected_verification_receipt_missing", SELECTED_RECEIPT, (SINGLE,), (SINGLE_RECEIPT,),
   selected_receipt=rid(SINGLE))
CR("artifact-nothing-refers-to", "execution_unreferenced_artifacts", "used != set(members)", paths=(*SINGLE_PATHS, "notes.md"))
CR("artifact-only-a-receipt-log-would-use", "execution_unreferenced_artifacts", "used != set(members)", (SINGLE,), (SINGLE_RECEIPT,), paths=(*BASE, "eval2.log"))
CR("receipt-log-the-record-does-not-list-is-a-member-problem", "execution_unreferenced_artifacts", "used != set(members)", (SINGLE,), (SINGLE_RECEIPT,),
   paths=(*BASE, "run2.log"))
CR("artifact-missing-from-the-members", BIND, 'path not in members or members[path]["content_hash"] != value["content_hash"] or members[path]["role"] not in roles',
   (SINGLE,), paths=tuple(path for path in SINGLE_PATHS if path != "suite.txt"), via_generation=True)

# ----------------------------------------------------------------------------- inspect_execution
# A configuration naming ``evidence_usage`` lets the usage gate decide without reading anything, and a
# record that denies retrieval makes it refuse, so these vectors end in a report built from the arguments.
HOST = {"evidence_usage": {"state_id": "host"}}
DENIED = {"retrieval_eligible": False}
ROOT = Path("conformance-root-that-is-never-read")
NOT_VALID = "execution-evidence-validation/v1"
INSPECT_BEYOND = "effectful: the lines that follow read the closure, so the guard is not removed"


def claim(**fields):
    return {"id": "execution:lab", "kind": "execution_evidence", "metadata": {**DENIED}, **fields}


CASES.value("inspect_execution", "profile-not-selected", args=[ROOT, {}, {"id": "execution:lab"}])
CASES.value("inspect_execution", "profile-not-selected-for-another-kind", args=[ROOT, HOST, {"id": "x", "kind": "document", "metadata": {**DENIED}}])
CASES.value("inspect_execution", "keyword-arguments", kwargs={"record": {"id": "k"}, "config": {}, "root": ROOT})
CASES.value("inspect_execution", "profile-conflicting", args=[ROOT, HOST, claim(metadata={"execution_profile": "other"})])
CASES.value("inspect_execution", "metadata-not-a-dict", args=[ROOT, HOST, claim(metadata="x")])
CASES.value("inspect_execution", "metadata-a-list", args=[ROOT, HOST, claim(metadata=["execution_profile"])])
CASES.value("inspect_execution", "no-id", args=[ROOT, HOST, {"kind": "execution_evidence", "metadata": {**DENIED}}])
CASES.value("inspect_execution", "id-a-number", args=[ROOT, HOST, claim(id=5)])
CASES.value("inspect_execution", "id-none", args=[ROOT, HOST, claim(id=None)])
CASES.value("inspect_execution", "config-none", args=[ROOT, None, claim()])
CASES.value("inspect_execution", "config-a-number", args=[ROOT, 5, claim()])
CASES.value("inspect_execution", "config-a-string", args=[ROOT, "evidence_usage", claim()])
CASES.value("inspect_execution", "kind-and-the-profile-in-the-metadata", args=[ROOT, HOST, claim(metadata={"execution_profile": PROFILE, **DENIED})])
for slug, fields in (("denied-in-the-metadata", {}), ("denied-at-the-top", {"retrieval_eligible": False, "metadata": {}}),
                     ("not-a-boolean", {"metadata": {"retrieval_eligible": "yes"}}), ("a-number", {"metadata": {"retrieval_eligible": 1}}),
                     ("none", {"metadata": {"retrieval_eligible": None}}),
                     ("bad-revision-claim", {"metadata": {"usage_revision_id": "x", **DENIED}}),
                     ("policy-label", {"metadata": {"usage_policy": {}}}),
                     ("denied-in-the-provenance", {"metadata": {}, "provenance": {"retrieval_eligible": False}}),
                     ("conflicting-revisions", {"metadata": {"usage_revision_id": "sha256:" + "a" * 64}, "usage_revision_id": "sha256:" + "b" * 64})):
    CASES.value("inspect_execution", f"usage-{slug}", args=[ROOT, HOST, claim(**fields)])
CASES.value("inspect_execution", "usage-denial-for-an-id-that-needs-sanitizing", args=[ROOT, HOST, claim(id="Execution:Lab/ONE two")])
CASES.value("inspect_execution", "usage-denial-with-metadata-none", args=[ROOT, HOST, claim(metadata=None, retrieval_eligible=False)])
CASES.refusal("inspect_execution", "record-is-a-list", args=[ROOT, {}, []], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard='record.get("id")', beyond=INSPECT_BEYOND)
CASES.refusal("inspect_execution", "record-is-none", args=[ROOT, HOST, None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard='record.get("id")', beyond=INSPECT_BEYOND)
CASES.unreached("if files is None:", "effectful: reads the evidence directory when the usage gate has no files to give")
CASES.unreached("return validate_closure(record[\"id\"], files)", "effectful: reached only with the closure's files, which are read from the workspace or the evidence directory")
CASES.unreached(("raise", 46), "effectful: raised only by the installed validator, whose use follows the read of the closure")

# ----------------------------------------------------------------------------- assess_verification
# The clock is always passed. No configuration here selects a trust policy that could be read, so the host
# trust is unavailable and no receipt is authenticated; the lines that need an authenticated receipt, a
# trust policy or historical inputs are declared unreached below.
NOW = datetime(2026, 9, 10, 12, tzinfo=UTC)
AUTH = {"schema_version": "evidence-authentication/v1", "scheme": "hmac-sha256", "principal": "evaluator", "key_id": "evaluator-key", "role": "evaluator",
        "policy_id": "lab-authority", "policy_revision": "1", "issued_at": "2026-09-10T00:10:00Z", "expires_at": "2027-01-01T00:00:00Z",
        "signature": "0" * 64}


def rec(record_id=D1, agent="runner", finished="2026-09-10T00:01:00Z", outcome="passed", mode="current", **extra):
    return {"record_id": record_id, "outcome": outcome, "payload": {"generating_agent": agent, "finished_at": finished}, "temporal": {"mode": mode}, **extra}


def rcp(receipt_id=D2, target=D1, evaluator="evaluator", finished="2026-09-10T00:03:00Z", outcome="passed", complete=True):
    return {"receipt_id": receipt_id, "target_record_id": target, "outcome": outcome, "scope_complete": complete,
            "payload": {"evaluator": evaluator, "finished_at": finished}}


def env(payload, authentication=MISSING):
    value = {"payload": payload}
    if authentication is not MISSING:
        value["authentication"] = authentication
    return value


def rep(records, receipts, *, record_envelopes=None, receipt_envelopes=None, selected=D2, valid=True):
    return {"valid": valid, "selected_receipt_id": selected, "records": records, "receipts": receipts,
            "document": {"records": record_envelopes if record_envelopes is not None else [env(item["payload"]) for item in records],
                         "receipts": receipt_envelopes if receipt_envelopes is not None else [env(item["payload"]) for item in receipts]}}


def AV(slug, report, config=None, now=NOW, **kwargs):
    CASES.value("assess_verification", slug, args=[report, ROOT, {} if config is None else config, now], kwargs=kwargs)


for slug, report in (("empty-report", {}), ("not-valid", {"valid": False}), ("valid-is-none", {"valid": None}), ("valid-is-zero", {"valid": 0}),
                     ("valid-is-an-empty-string", {"valid": ""}), ("not-valid-with-a-document", rep([rec()], [rcp()], valid=False))):
    AV(f"report-{slug}", report)
AV("report-not-valid-with-a-clock-in-another-zone", {}, now=datetime(2026, 9, 10, 17, 30, tzinfo=timezone(timedelta(hours=5, minutes=30))))
AV("report-not-valid-with-a-naive-clock", {}, now=datetime(2026, 9, 10, 12, 0, 0, 123456))
AV("report-not-valid-with-the-earliest-clock", {}, now=datetime(1, 1, 1, tzinfo=UTC))
CASES.value("assess_verification", "keyword-arguments", kwargs={"now": NOW, "config": {}, "root": ROOT, "report": {}, "source_record": None})
CASES.value("assess_verification", "source-record-argument", args=[{}, ROOT, {}, NOW], kwargs={"source_record": {"id": "execution:lab"}})
CASES.value("assess_verification", "no-receipts", args=[rep([rec()], [], selected=None), ROOT, {}, NOW])
CASES.value("assess_verification", "no-receipts-and-no-records", args=[rep([], [], selected=None), ROOT, {}, NOW])
CASES.value("assess_verification", "no-receipts-and-two-records", args=[rep([rec(), rec(D3, "other")], [], selected=None), ROOT, {}, NOW])
CASES.value("assess_verification", "a-receipt-without-authentication", args=[rep([rec()], [rcp()]), ROOT, {}, NOW])
CASES.value("assess_verification", "the-clock-is-reported-in-its-own-zone", args=[rep([rec()], [rcp()]), ROOT, {}, datetime(2026, 9, 10, 17, 30, tzinfo=timezone(timedelta(hours=5, minutes=30)))])
for slug, authentication in (
        ("fields-missing", {"schema_version": "evidence-authentication/v1"}), ("not-an-object", "x"), ("none", None), ("a-list", []),
        ("another-schema", {**AUTH, "schema_version": "x"}), ("another-scheme", {**AUTH, "scheme": "rsa"}), ("another-role", {**AUTH, "role": "generator"}),
        ("bad-principal", {**AUTH, "principal": ""}), ("bad-key", {**AUTH, "key_id": " "}), ("bad-policy", {**AUTH, "policy_id": 1}),
        ("bad-revision", {**AUTH, "policy_revision": None}), ("short-signature", {**AUTH, "signature": "0" * 63}), ("upper-signature", {**AUTH, "signature": "A" * 64}),
        ("signature-not-text", {**AUTH, "signature": 5}), ("issued-without-a-zone", {**AUTH, "issued_at": "2026-09-10T00:10:00"}),
        ("issued-in-the-future", {**AUTH, "issued_at": "2026-09-10T12:00:01Z"}), ("issued-exactly-now", {**AUTH, "issued_at": "2026-09-10T12:00:00Z"}),
        ("expired-exactly-now", {**AUTH, "expires_at": "2026-09-10T12:00:00Z"}), ("expired-before-now", {**AUTH, "expires_at": "2026-09-10T11:59:59Z"}),
        ("valid-until-after-now", {**AUTH, "expires_at": "2026-09-10T12:00:01Z"}), ("well-formed", AUTH),
        ("an-extra-field", {**AUTH, "x": 1})):
    CASES.value("assess_verification", f"receipt-authentication-{slug}", args=[rep([rec()], [rcp()], receipt_envelopes=[env(rcp()["payload"], authentication)]), ROOT, {}, NOW])
CASES.value("assess_verification", "receipt-envelope-not-an-object", args=[rep([rec()], [rcp()], receipt_envelopes=["x"]), ROOT, {}, NOW])
CASES.value("assess_verification", "receipt-envelope-payload-not-an-object", args=[rep([rec()], [rcp()], receipt_envelopes=[{"payload": 5}]), ROOT, {}, NOW])
CASES.value("assess_verification", "receipt-envelope-with-an-extra-field", args=[rep([rec()], [rcp()], receipt_envelopes=[{"payload": {}, "x": 1}]), ROOT, {}, NOW])
CASES.value("assess_verification", "generator-authentication-well-formed", args=[rep([rec()], [rcp()], record_envelopes=[env(rec()["payload"], {**AUTH, "role": "generator"})]), ROOT, {}, NOW])
CASES.value("assess_verification", "record-envelope-without-a-payload", args=[rep([rec()], [rcp()], record_envelopes=[{}]), ROOT, {}, NOW])
CASES.value("assess_verification", "two-records-two-receipts", args=[
    rep([rec(), rec(D3, "other")], [rcp(), rcp(D1, D3, "second")], selected=D1), ROOT, {}, NOW])
CASES.value("assess_verification", "three-receipts-for-one-record", args=[
    rep([rec()], [rcp(), rcp(D1, D1, "second"), rcp(D3, D1, "third", outcome="failed", complete=False)], selected=D3), ROOT, {}, NOW])
CASES.value("assess_verification", "receipt-of-a-failed-record", args=[rep([rec(outcome="failed")], [rcp(outcome="failed")]), ROOT, {}, NOW])
CASES.value("assess_verification", "receipt-with-an-incomplete-scope", args=[rep([rec()], [rcp(complete=False)]), ROOT, {}, NOW])
CASES.value("assess_verification", "selected-receipt-not-among-the-receipts", args=[rep([rec()], [rcp()], selected=D3), ROOT, {}, NOW])
for slug, config in (("an-empty-selection", {"evidence_trust": {}}), ("a-selection-that-is-not-an-object", {"evidence_trust": 5}),
                     ("a-selection-without-a-revision", {"evidence_trust": {"policy_id": "lab"}}),
                     ("a-selection-with-an-extra-field", {"evidence_trust": {"policy_id": "lab", "policy_revision": "1", "x": 1}}),
                     ("a-selection-naming-a-bad-policy", {"evidence_trust": {"policy_id": "", "policy_revision": "1"}}),
                     ("a-selection-naming-a-bad-revision", {"evidence_trust": {"policy_id": "lab", "policy_revision": 1}}),
                     ("a-selection-that-is-a-list", {"evidence_trust": []}), ("no-selection-and-other-settings", {"other": {"evidence_trust": 1}})):
    CASES.value("assess_verification", f"trust-{slug}", args=[rep([rec()], [rcp()]), ROOT, config, NOW])

AUTHENTICATED = "effectful: needs a receipt the host trust policy authenticates, and that policy is read from a file"
HISTORICAL = "effectful: the assessment of historical inputs reads the host state and the workspace"
CASES.unreached('elif authentication["authenticated"] and timestamp(authentication["issued_at"]) < timestamp(record["payload"]["finished_at"]):\n            authentication = {"authenticated": False, "reason": "generator_receipt_predates_completion"}', AUTHENTICATED)
CASES.unreached('elif auth["principal"] != receipt["payload"]["evaluator"]:\n            reason = "evaluator_principal_mismatch"\n        elif not generator["authenticated"]:\n            reason = "generator_authentication_required"\n        elif auth["controller"] == generator["controller"]:\n            reason = "self_certification_not_independent"\n        elif timestamp(auth["issued_at"]) < timestamp(receipt["payload"]["finished_at"]):\n            reason = "evaluator_receipt_predates_completion"', AUTHENTICATED)
CASES.unreached("eligible = False", AUTHENTICATED)
CASES.unreached('reason = (simulation["evidence"]["gaps"] or [simulation["calculation"]["reason"]])[0]', AUTHENTICATED)
CASES.unreached('temporal = load_workspace_module(Path(__file__).resolve().parent, "_execution_temporal")', HISTORICAL)
CASES.unreached('result["historical_inputs"] = temporal.assess_inputs(root, config, report, trust, now, source_record)', HISTORICAL)
CASES.unreached('if not result["historical_inputs"]["eligible"]:\n            result.update(eligible=False, reason=result["historical_inputs"]["reason"])\n            for receipt in result["receipts"]:\n                receipt["positive_eligible"] = False', HISTORICAL)

# The assessment's refusals all pass through lines declared unreached above.
ASSESS_BEYOND = "effectful: the lines that follow need an authenticated receipt or historical inputs, so no guard is removed"
CASES.refusal("assess_verification", "config-is-a-list", args=[rep([rec()], [rcp()]), ROOT, [], NOW], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard="load_trust(root, config, now)", beyond=ASSESS_BEYOND)
CASES.refusal("assess_verification", "config-is-none", args=[rep([rec()], [rcp()]), ROOT, None, NOW], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard="load_trust(root, config, now)", beyond=ASSESS_BEYOND)
CASES.refusal("assess_verification", "report-without-a-document", args=[{"valid": True}, ROOT, {}, NOW], raises="builtins.KeyError",
              message="'document'", guard='report["document"]', beyond=ASSESS_BEYOND)
CASES.refusal("assess_verification", "document-without-records", args=[{"valid": True, "document": {}, "records": [], "receipts": []}, ROOT, {}, NOW],
              raises="builtins.KeyError", message="'records'", guard=('document["records"]', 2), beyond=ASSESS_BEYOND)
CASES.refusal("assess_verification", "more-records-than-envelopes", args=[{**rep([rec()], []), "document": {"records": [], "receipts": []}}, ROOT, {}, NOW],
              raises="builtins.ValueError", message="zip() argument 2 is longer than argument 1",
              guard='zip(document["records"], report["records"], strict=True)', beyond=ASSESS_BEYOND)
CASES.refusal("assess_verification", "more-envelopes-than-records", args=[{**rep([], []), "document": {"records": [env({})], "receipts": []}}, ROOT, {}, NOW],
              raises="builtins.ValueError", message="zip() argument 2 is shorter than argument 1",
              guard='zip(document["records"], report["records"], strict=True)', beyond=ASSESS_BEYOND)
CASES.refusal("assess_verification", "more-receipts-than-envelopes", args=[{**rep([rec()], [rcp()]), "document": {"records": [env({})], "receipts": []}}, ROOT, {}, NOW],
              raises="builtins.ValueError", message="zip() argument 2 is longer than argument 1",
              guard='zip(document["receipts"], report["receipts"], strict=True)', beyond=ASSESS_BEYOND)
CASES.refusal("assess_verification", "record-without-a-payload", args=[rep([{"record_id": D1}], [], record_envelopes=[{}]), ROOT, {}, NOW],
              raises="builtins.KeyError", message="'payload'", guard='record["payload"]["generating_agent"]', beyond=ASSESS_BEYOND)
CASES.refusal("assess_verification", "receipt-for-an-unknown-record", args=[rep([rec()], [rcp(target=D3)]), ROOT, {}, NOW],
              raises="builtins.KeyError", message=f"{D3!r}", guard='generators[receipt["target_record_id"]]', beyond=ASSESS_BEYOND)
CASES.refusal("assess_verification", "receipt-without-an-outcome-key", args=[rep([rec()], [{k: v for k, v in rcp().items() if k != "outcome"}]), ROOT, {}, NOW],
              raises="builtins.KeyError", message="'outcome'", guard=('receipt["outcome"]', 2), beyond=ASSESS_BEYOND)
CASES.refusal("assess_verification", "record-without-a-temporal-section", args=[rep([{k: v for k, v in rec().items() if k != "temporal"}], []), ROOT, {}, NOW],
              raises="builtins.KeyError", message="'temporal'", guard='record["temporal"]["mode"] != "current"', beyond=ASSESS_BEYOND)

# ----------------------------------------------------------------------------- normalized_issues
# The profile is decided first, then a missing root, then the report is built again and compared with the
# stored one; a report that is not valid names its own reason.
NORMALIZED_BEYOND = "effectful: the lines that follow need a valid closure read from the workspace, so no guard is removed"


def refused_report(reason, source="execution:lab"):
    return {"schema_version": NOT_VALID, "profile": PROFILE, "source_id": source, "valid": False, "reason": reason, "authority": "not_evaluated"}


DENIAL = refused_report("usage_permission_denied")
CASES.value("normalized_issues", "no-profile", args=[ROOT, {}, {"id": "execution:lab"}, {}])
CASES.value("normalized_issues", "no-profile-and-no-root", args=[None, {}, {"id": "execution:lab"}, {}])
CASES.value("normalized_issues", "no-profile-with-an-empty-section", args=[ROOT, {}, {"id": "execution:lab"}, {"execution_evidence": None}])
CASES.value("normalized_issues", "keyword-arguments", kwargs={"normalized": {}, "record": {}, "config": {}, "root": None})
CASES.value("normalized_issues", "conflicting-profile", args=[ROOT, HOST, claim(metadata={"execution_profile": "other"}), {}])
CASES.value("normalized_issues", "conflicting-profile-without-a-root", args=[None, HOST, claim(metadata={"execution_profile": "other"}), {}])
CASES.value("normalized_issues", "conflicting-profile-in-the-normalized-record", args=[ROOT, HOST, {"id": "x"}, {"execution_evidence": {"profile": "other"}}])
CASES.value("normalized_issues", "invalid-metadata", args=[ROOT, HOST, claim(metadata="x"), {}])
CASES.value("normalized_issues", "invalid-metadata-without-a-root", args=[None, HOST, claim(metadata="x"), {}])
CASES.value("normalized_issues", "no-root-for-a-kind", args=[None, HOST, claim(), {}])
CASES.value("normalized_issues", "no-root-for-the-metadata-profile", args=[None, {}, {"id": "x", "metadata": {"execution_profile": PROFILE}}, {}])
CASES.value("normalized_issues", "no-root-for-the-normalized-profile", args=[None, {}, {"id": "x"}, {"execution_evidence": {"profile": PROFILE}}])
CASES.value("normalized_issues", "stored-report-missing", args=[ROOT, HOST, claim(), {}])
CASES.value("normalized_issues", "stored-report-none", args=[ROOT, HOST, claim(), {"execution_evidence": None}])
CASES.value("normalized_issues", "stored-report-empty", args=[ROOT, HOST, claim(), {"execution_evidence": {}}])
CASES.value("normalized_issues", "stored-report-of-another-reason", args=[ROOT, HOST, claim(), {"execution_evidence": refused_report("invalid_execution_evidence")}])
CASES.value("normalized_issues", "stored-report-of-another-source", args=[ROOT, HOST, claim(), {"execution_evidence": refused_report("usage_permission_denied", "other")}])
CASES.value("normalized_issues", "stored-report-claims-validity", args=[ROOT, HOST, claim(), {"execution_evidence": {**DENIAL, "valid": True}}])
CASES.value("normalized_issues", "stored-report-has-an-extra-field", args=[ROOT, HOST, claim(), {"execution_evidence": {**DENIAL, "x": 1}}])
CASES.value("normalized_issues", "stored-report-lacks-the-authority", args=[ROOT, HOST, claim(), {"execution_evidence": {k: v for k, v in DENIAL.items() if k != "authority"}}])
CASES.value("normalized_issues", "stored-report-is-a-string", args=[ROOT, HOST, claim(), {"execution_evidence": "x"}])
CASES.value("normalized_issues", "stored-report-matches-an-invalid-report", args=[ROOT, HOST, claim(), {"execution_evidence": DENIAL}])
CASES.value("normalized_issues", "stored-report-matches-with-reordered-keys", args=[ROOT, HOST, claim(), {"execution_evidence": dict(reversed(list(DENIAL.items())))}])
CASES.value("normalized_issues", "stored-report-matches-when-the-profile-is-in-the-metadata", args=[
    ROOT, HOST, {"id": "execution:lab", "metadata": {"execution_profile": PROFILE, **DENIED}}, {"execution_evidence": DENIAL}])
CASES.value("normalized_issues", "stored-report-matches-an-unreadable-record", args=[
    ROOT, HOST, {"kind": "execution_evidence", "metadata": {**DENIED}}, {"execution_evidence": refused_report("invalid_execution_evidence", None)}])
CASES.value("normalized_issues", "stored-report-of-a-profile-that-is-not-selected", args=[
    ROOT, {}, {"id": "execution:lab"}, {"execution_evidence": {**refused_report("execution_profile_not_selected"), "profile": PROFILE}}])
CASES.value("normalized_issues", "stored-report-of-a-conflicting-profile-in-the-record", args=[
    ROOT, HOST, claim(metadata={"execution_profile": PROFILE, **DENIED}), {"execution_evidence": DENIAL}])
CASES.refusal("normalized_issues", "record-is-none", args=[ROOT, {}, None, {}], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard='record.get("metadata")', beyond=NORMALIZED_BEYOND)
CASES.refusal("normalized_issues", "normalized-is-none", args=[ROOT, HOST, claim(), None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=('normalized.get("execution_evidence")', 2), beyond=NORMALIZED_BEYOND)
CASES.refusal("normalized_issues", "record-is-a-list-when-the-report-is-built", args=[ROOT, HOST, [], {}], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard='record.get("metadata")', beyond=NORMALIZED_BEYOND)
CASES.unreached(("return [str(exc)]", 2), "effectful: raised only by the installed validator, whose use follows the read of the closure")
