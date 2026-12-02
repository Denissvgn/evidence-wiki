"""Conformance cases for ``_qualified_packet``: inputs and the intended outcome of each.

The stem takes in a deposited qualified-context packet. Everything that decides from its
arguments alone is covered completely: the profile list and the profile test, the portable
path rule, the delivery directory name, the strict JSON reader, the validation of a
delivery's manifest against its files, and the unavailable-validator refusal. The two
functions that walk and capture a delivery directory read the file system from their first
statement and are excluded, and the opener of that directory returns a context manager.

``inspect_packet`` and ``normalized_issues`` are covered up to the point where a delivery
is read. A configuration that names ``evidence_usage`` makes the sibling usage gate decide
without reading anything, and a record that denies retrieval makes it refuse there, so
every vector ends in a report built from the arguments. What follows the read -- the
validation of the delivery, the call of the installed validator, and the policy -- is
declared unreached as effectful. A value case names no value; capture stores what the
basis returns. A refusal case names the class reference and message it expects and, as
``guard``, the expression or statement of the stem the exception comes from. Digests are
built here from literals with the standard library. Comments say why an input was chosen.
"""

import hashlib
import json
from pathlib import Path

from tests._conformance_cases import Cases, obj

CASES = Cases("_qualified_packet")
INVALID = "stem.IntakeInvalid"
PROFILE = "qualified_context_packet/v1"
VALIDATOR = "llm-wiki-engine/6.2.0:context-packet-validation/v1"
MANIFEST = "artifact-manifest.json"
UNSAFE = "unsafe_delivery_path"
MISSING = object()  # a key a manifest builder leaves out

# ----------------------------------------------------------------------------- constants
for name in ("PROFILE", "VALIDATOR", "SUPERSEDED_VALIDATORS", "MANIFEST", "MAX_FILES", "MAX_ENTRIES", "MAX_BYTES", "MAX_DEPTH"):
    CASES.constant(name)
CASES.exclude("IntakeInvalid", "exception-class: every refusal vector of this stem raises it, and each records its attributes")

# ----------------------------------------------------------------------------- the directory readers
CASES.exclude("open_directory", "unencodable: returns a context manager, and its body opens the delivery directory")
CASES.exclude("observe_delivery", "effectful: opens the delivery directory and reads every entry's metadata; nothing is checked first")
CASES.exclude("capture_delivery", "effectful: observes the delivery directory and reads every member, up to three times")

# ----------------------------------------------------------------------------- profiles
CASES.value("profiles", "list")

# ----------------------------------------------------------------------------- profile_for
NO_PROFILE = []
CONFLICT = "unsupported_or_conflicting_intake_profile"
ANY_DECLARED = "any(value != PROFILE for value in declared)"
CONFIG_GET = ('config.get("integrations")', 1)
RECORD_META = ('record.get("metadata")', 1)


def analysis(**settings):
    return {"integrations": {"codebase_analysis": settings}}


ARCH = {"kind": "codebase_architecture"}
for slug, config, record in (
        ("nothing-declared", {}, {}),
        ("codebase-setting-of-an-architecture", analysis(intake_profile=PROFILE), ARCH),
        ("metadata-declaration", {}, {"metadata": {"codebase_intake_profile": PROFILE}}),
        ("both-declare-the-profile", analysis(intake_profile=PROFILE), {**ARCH, "metadata": {"codebase_intake_profile": PROFILE}}),
        # The codebase setting counts only for a record of kind codebase_architecture.
        ("codebase-setting-of-another-kind-is-ignored", analysis(intake_profile="other"), {"kind": "document"}),
        ("codebase-setting-without-a-kind-is-ignored", analysis(intake_profile="other"), {}),
        ("codebase-setting-of-another-kind-and-a-valid-metadata", analysis(intake_profile="other"),
         {"kind": "x", "metadata": {"codebase_intake_profile": PROFILE}}),
        ("architecture-without-the-setting", analysis(), ARCH),
        ("architecture-with-no-integrations", {}, ARCH),
        # Metadata and configuration containers that are falsy or not dicts are treated as empty.
        ("metadata-none", {}, {"metadata": None}),
        ("metadata-empty-dict", {}, {"metadata": {}}),
        ("metadata-empty-list", {}, {"metadata": []}),
        ("metadata-a-string", {}, {"metadata": "codebase_intake_profile"}),
        ("metadata-a-list-is-not-searched", {}, {"metadata": ["codebase_intake_profile"]}),
        ("metadata-a-string-beside-a-codebase-setting", analysis(intake_profile=PROFILE), {**ARCH, "metadata": "x"}),
        ("integrations-none", {"integrations": None}, ARCH),
        ("integrations-a-list", {"integrations": [1]}, ARCH),
        ("integrations-a-string", {"integrations": "codebase_analysis"}, ARCH),
        ("integrations-a-dict-of-the-wrong-shape", {"integrations": {"codebase_analysis": "intake_profile"}}, ARCH),
        ("codebase-analysis-a-list", {"integrations": {"codebase_analysis": ["intake_profile"]}}, ARCH),
        ("codebase-analysis-none", {"integrations": {"codebase_analysis": None}}, ARCH),
        ("codebase-analysis-empty", {"integrations": {"codebase_analysis": {}}}, ARCH)):
    CASES.value("profile_for", slug, args=[config, record])
CASES.value("profile_for", "keyword-arguments", kwargs={"normalized": None, "record": {}, "config": {}})
for slug, normalized in (
        ("normalized-report-profile", {"qualified_context": {"profile": PROFILE}}),
        ("normalized-without-the-section", {}),
        ("normalized-section-none", {"qualified_context": None}),
        ("normalized-is-an-empty-list", []),
        ("normalized-is-none", None)):
    CASES.value("profile_for", slug, args=[{}, {}, normalized])
CASES.value("profile_for", "all-three-sources-agree", args=[
    analysis(intake_profile=PROFILE), {**ARCH, "metadata": {"codebase_intake_profile": PROFILE}}, {"qualified_context": {"profile": PROFILE}}])
for slug, config, record, normalized in (
        ("codebase-setting", analysis(intake_profile="other"), ARCH, None),
        ("codebase-setting-none", analysis(intake_profile=None), ARCH, None),
        ("codebase-setting-is-compared-exactly", analysis(intake_profile=PROFILE + " "), ARCH, None),
        ("codebase-setting-case", analysis(intake_profile=PROFILE.upper()), ARCH, None),
        ("codebase-setting-a-list", analysis(intake_profile=[PROFILE]), ARCH, None),
        ("metadata", {}, {"metadata": {"codebase_intake_profile": "other"}}, None),
        ("metadata-none", {}, {"metadata": {"codebase_intake_profile": None}}, None),
        ("metadata-empty-string", {}, {"metadata": {"codebase_intake_profile": ""}}, None),
        ("metadata-a-number", {}, {"metadata": {"codebase_intake_profile": 1}}, None),
        ("normalized-profile", {}, {}, {"qualified_context": {"profile": "other"}}),
        ("normalized-report-without-a-profile", {}, {}, {"qualified_context": {}}),
        ("normalized-report-not-a-dict", {}, {}, {"qualified_context": "x"}),
        ("normalized-report-a-list", {}, {}, {"qualified_context": [PROFILE]}),
        ("normalized-report-false", {}, {}, {"qualified_context": False}),
        ("normalized-report-empty-dict", {}, {}, {"qualified_context": {}}),
        # One valid declaration does not rescue another that is wrong, whichever comes first.
        ("codebase-wrong-metadata-valid", analysis(intake_profile="other"), {**ARCH, "metadata": {"codebase_intake_profile": PROFILE}}, None),
        ("codebase-valid-metadata-wrong", analysis(intake_profile=PROFILE), {**ARCH, "metadata": {"codebase_intake_profile": "other"}}, None),
        ("metadata-valid-normalized-wrong", {}, {"metadata": {"codebase_intake_profile": PROFILE}}, {"qualified_context": {"profile": "other"}}),
        ("normalized-valid-last-wrong", analysis(intake_profile=PROFILE), {**ARCH, "metadata": {"codebase_intake_profile": PROFILE}},
         {"qualified_context": {}})):
    CASES.refusal("profile_for", f"conflict-{slug}", args=[config, record, normalized], raises=INVALID, message=CONFLICT,
                  guard=ANY_DECLARED)
# Values of the wrong type for the arguments themselves escape as they are.
CASES.refusal("profile_for", "record-is-a-list", args=[{}, []], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard=RECORD_META, backstop='record.get("kind")')
CASES.refusal("profile_for", "record-is-none", args=[{}, None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=RECORD_META, backstop='record.get("kind")')
CASES.refusal("profile_for", "config-is-a-list", args=[[], {}], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard=CONFIG_GET)
CASES.refusal("profile_for", "config-is-none", args=[None, {}], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=CONFIG_GET)
CASES.refusal("profile_for", "normalized-is-a-list-with-the-name", args=[{}, {}, ["qualified_context"]], raises="builtins.TypeError",
              message="list indices must be integers or slices, not str", guard='normalized["qualified_context"] is not None',
              backstop=('normalized["qualified_context"]', 2))
CASES.refusal("profile_for", "normalized-is-a-number", args=[{}, {}, 5], raises="builtins.TypeError",
              message="argument of type 'int' is not a container or iterable", guard='"qualified_context" in normalized')
CASES.refusal("profile_for", "normalized-is-a-string-with-the-name", args=[{}, {}, "qualified_context"], raises="builtins.TypeError",
              message="string indices must be integers, not 'str'", guard='normalized["qualified_context"] is not None',
              backstop=('normalized["qualified_context"]', 2))
CASES.refusal("profile_for", "conflict-metadata-a-dict", args=[{}, {"metadata": {"codebase_intake_profile": {}}}],
              raises=INVALID, message=CONFLICT, guard=ANY_DECLARED)

# ----------------------------------------------------------------------------- portable_path
PATH_TYPE = "not isinstance(value, str)"
PATH_EMPTY = "not value"
PATH_LONG = "len(value) > 4096"
PATH_EMPTY_PART = "not part"
PATH_DOT = 'part.startswith(".")'
PATH_END = 'part.endswith((".", " "))'
PATH_CHARS = "any(character in part for character in '\\\\:<>\"|?*')"
PATH_CONTROL = "ord(character) < 32"
PATH_DELETE = "ord(character) == 127"
PATH_RESERVED = 're.fullmatch(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\\..*)?", part)'
for slug, text in (
        ("one-letter", "a"), ("nested", "a/b/c.json"), ("spaces-inside", "a b/c d"), ("dash-underscore-digits", "a-b_c/0.1"),
        ("non-ascii", "é/ü.md"), ("emoji", "\U0001f600"), ("lone-surrogate", "a\ud800b"), ("two-dots-inside", "a..b"),
        ("tilde-and-plus-and-equals", "a~+=b"), ("hash-percent-at", "#a%/@b"), ("brackets-braces-parens", "[a]{b}(c)"),
        ("comma-semicolon-quote", "a,b;c'd"), ("exclamation-ampersand-caret", "a!&^b"),
        ("the-first-printable-character", "a b"), ("the-last-ascii-character-before-delete", "a~"),
        ("the-first-non-control-above-delete", "a\x80b"), ("latin-one-no-break-space", "a\xa0b"),
        ("com-zero", "com0"), ("com-ten", "com10"), ("lpt-zero", "lpt0"), ("console", "console"), ("prefixed-reserved-name", "xcon"),
        ("reserved-name-with-a-suffix-letter", "cona"), ("reserved-name-inside-a-longer-first-part", "nulx.txt"),
        ("reserved-name-as-a-directory-prefix-in-a-longer-name", "auxiliary/x"), ("leading-space-before-a-reserved-name", " nul"),
        ("com-one-with-a-letter-after", "com1a"), ("hidden-in-the-middle-of-a-name", "a.b.c"),
        ("manifest-name", MANIFEST), ("4096-characters", "a" * 4096), ("4096-characters-in-parts", "/".join(["a" * 63] * 64)[:4096].rstrip("/")),
        ("a-slash-heavy-path-of-4095-characters", "/".join(["a"] * 2048))):
    CASES.value("portable_path", slug, args=[text])
CASES.value("portable_path", "keyword-argument", kwargs={"value": "a/b"})
for slug, item in (("none", None), ("int", 1), ("zero", 0), ("true", True), ("false", False), ("float", 1.5), ("bytes", b"a"),
                   ("bytearray", bytearray(b"a")), ("list", ["a"]), ("tuple", ("a",)), ("dict", {"a": 1}), ("empty-list", []),
                   ("path", Path("a/b")), ("set", {"a"})):
    CASES.refusal("portable_path", f"type-{slug}", args=[item], raises=INVALID, message=UNSAFE, guard=PATH_TYPE,
                  backstop=PATH_EMPTY if slug in ("none", "zero", "false", "empty-list") else [])
CASES.refusal("portable_path", "empty", args=[""], raises=INVALID, message=UNSAFE, guard=PATH_EMPTY, backstop=PATH_EMPTY_PART)
CASES.refusal("portable_path", "4097-characters", args=["a" * 4097], raises=INVALID, message=UNSAFE, guard=PATH_LONG)
CASES.refusal("portable_path", "very-long-in-parts", args=["/".join(["a" * 63] * 66)], raises=INVALID, message=UNSAFE, guard=PATH_LONG)
for slug, text in (("leading-slash", "/a"), ("trailing-slash", "a/"), ("double-slash", "a//b"), ("only-a-slash", "/"), ("two-slashes", "//")):
    CASES.refusal("portable_path", f"empty-part-{slug}", args=[text], raises=INVALID, message=UNSAFE, guard=PATH_EMPTY_PART)
for slug, text in (("hidden-file", ".a"), ("current-directory", "a/./b"), ("parent-directory", "a/../b"), ("single-dot", "."),
                   ("hidden-last-part", "a/.git"), ("hidden-first-part", ".git/a"), ("only-dots", "...")):
    CASES.refusal("portable_path", f"dot-{slug}", args=[text], raises=INVALID, message=UNSAFE, guard=PATH_DOT,
                  backstop=PATH_END if slug in ("current-directory", "parent-directory", "single-dot", "only-dots") else [])
for slug, text in (("trailing-dot", "a."), ("trailing-dot-in-the-middle", "a./b"), ("trailing-space", "a "), ("trailing-space-in-the-middle", "a /b"),
                   ("trailing-dot-after-extension", "a.json."), ("trailing-space-last", "a/b ")):
    CASES.refusal("portable_path", f"end-{slug}", args=[text], raises=INVALID, message=UNSAFE, guard=PATH_END)
for slug, character in (("backslash", "\\"), ("colon", ":"), ("less-than", "<"), ("greater-than", ">"), ("double-quote", '"'),
                        ("pipe", "|"), ("question-mark", "?"), ("asterisk", "*")):
    CASES.refusal("portable_path", f"character-{slug}", args=[f"a/b{character}c"], raises=INVALID, message=UNSAFE, guard=PATH_CHARS)
    CASES.refusal("portable_path", f"character-{slug}-alone", args=[character], raises=INVALID, message=UNSAFE, guard=PATH_CHARS)
for slug, character in (("nul", "\x00"), ("start-of-heading", "\x01"), ("tab", "\t"), ("lf", "\n"), ("vertical-tab", "\x0b"),
                        ("form-feed", "\x0c"), ("cr", "\r"), ("escape", "\x1b"), ("unit-separator", "\x1f")):
    CASES.refusal("portable_path", f"control-{slug}", args=[f"a/b{character}c"], raises=INVALID, message=UNSAFE, guard=PATH_CONTROL)
CASES.refusal("portable_path", "control-crlf", args=["a\r\nb"], raises=INVALID, message=UNSAFE, guard=PATH_CONTROL)
CASES.refusal("portable_path", "control-trailing-lf", args=["a\n"], raises=INVALID, message=UNSAFE, guard=PATH_CONTROL)
CASES.refusal("portable_path", "delete", args=["a\x7fb"], raises=INVALID, message=UNSAFE, guard=PATH_DELETE)
for slug, text in (("con", "con"), ("upper", "CON"), ("mixed-case", "Con"), ("prn", "prn"), ("aux", "aux"), ("nul", "nul"),
                   ("com1", "com1"), ("com9", "com9"), ("com5-upper", "COM5"), ("lpt1", "lpt1"), ("lpt9", "lpt9"), ("lpt3-mixed", "Lpt3"),
                   ("with-an-extension", "con.txt"), ("with-a-long-extension", "nul.tar.gz"), ("with-an-empty-extension-then-text", "aux.x"),
                   ("with-an-extension-of-dots", "prn.a.b"), ("in-a-directory", "a/con"), ("as-a-directory", "con/a"),
                   ("in-the-middle", "a/nul/b"), ("com-with-an-extension", "com2.json"), ("extension-with-a-space", "con.a b"),
                   ("extension-with-non-ascii", "con.é"), ("extension-with-a-dash", "lpt1.-")):
    CASES.refusal("portable_path", f"reserved-{slug}", args=[text], raises=INVALID, message=UNSAFE, guard=PATH_RESERVED)

# ----------------------------------------------------------------------------- artifact_relative
DIR_MISMATCH = "delivery_directory_mismatch"
OUTPUT_PORTABLE = ('portable_path(settings.get("output_dir", "sources/code_wikis"))')
OUTPUT_PREFIX = 'not output.startswith("sources/")'
EXPECTED_PORTABLE = "portable_path(f\"{output}/{safe_source_id(record['id'])}\")"
OUTPUT_MISMATCH = 'metadata.get("codebase_output_dir", expected) != expected'
RECORD_ID = "record['id']"


def out(directory):
    return analysis(output_dir=directory)


for slug, config, record in (
        ("default-directory", {}, {"id": "src-1"}),
        ("default-directory-with-empty-settings", analysis(), {"id": "src-1"}),
        ("custom-directory", out("sources/evidence/code"), {"id": "src-1"}),
        ("the-shortest-directory", out("sources/a"), {"id": "x"}),
        ("id-is-lowered", {}, {"id": "ABC"}),
        ("id-colon", {}, {"id": "a:b"}),
        ("id-slash-and-space", {}, {"id": "a/b c"}),
        ("id-runs-of-odd-characters", {}, {"id": "a!!!b###c"}),
        ("id-dash-dot", {}, {"id": "a-.b"}),
        ("id-with-dots-and-underscores", {}, {"id": "a.b_c"}),
        ("id-non-ascii", {}, {"id": "é"}),
        ("id-empty-becomes-source", {}, {"id": ""}),
        ("id-only-punctuation-becomes-source", {}, {"id": "!!!"}),
        ("metadata-directory-matches", {}, {"id": "src-1", "metadata": {"codebase_output_dir": "sources/code_wikis/src-1"}}),
        ("metadata-without-the-directory", {}, {"id": "src-1", "metadata": {"other": 1}}),
        ("metadata-none", {}, {"id": "src-1", "metadata": None}),
        ("metadata-a-string-is-ignored", {}, {"id": "src-1", "metadata": "codebase_output_dir"}),
        ("metadata-a-list-is-ignored", {}, {"id": "src-1", "metadata": [1]}),
        ("metadata-empty", {}, {"id": "src-1", "metadata": {}}),
        ("integrations-none", {"integrations": None}, {"id": "src-1"}),
        ("integrations-a-list", {"integrations": []}, {"id": "src-1"}),
        ("codebase-analysis-a-string", {"integrations": {"codebase_analysis": "x"}}, {"id": "src-1"}),
        ("codebase-analysis-none", {"integrations": {"codebase_analysis": None}}, {"id": "src-1"}),
        ("output-4094-characters", out("sources/" + "a" * 4086), {"id": "x"})):
    CASES.value("artifact_relative", slug, args=[config, record])
CASES.value("artifact_relative", "keyword-arguments", kwargs={"record": {"id": "k"}, "config": {}})
# The output directory is checked as a path first, then for its prefix, then with the id appended.
for slug, directory in (("none", None), ("empty", ""), ("a-number", 1), ("a-list", ["sources/a"]), ("a-leading-slash", "/sources/a"),
                        ("a-trailing-slash", "sources/a/"), ("a-hidden-part", "sources/.a"), ("a-parent-part", "sources/../a"),
                        ("a-reserved-part", "sources/con"), ("a-colon", "sources/a:b"), ("a-backslash", "sources\\a"),
                        ("4097-characters", "sources/" + "a" * 4089)):
    CASES.refusal("artifact_relative", f"output-{slug}", args=[out(directory), {"id": "x"}], raises=INVALID, message=UNSAFE,
                  guard=OUTPUT_PORTABLE)
for slug, directory in (("bare-sources", "sources"), ("another-root", "other/a"), ("upper-case-root", "Sources/a"),
                        ("root-without-a-slash-after", "sourcesx/a"), ("source-singular", "source/a"), ("nested-sources", "a/sources/b"),
                        ("a-name-with-no-root", "x")):
    CASES.refusal("artifact_relative", f"output-prefix-{slug}", args=[out(directory), {"id": "x"}], raises=INVALID, message=UNSAFE,
                  guard=OUTPUT_PREFIX)
# An id can make the full path unsafe although the directory is fine.
for slug, identifier in (("leading-dot", ".hidden"), ("trailing-dot", "a."), ("reserved-name", "con"), ("reserved-name-upper", "CON"),
                         ("reserved-name-with-extension", "nul.txt"), ("reserved-com", "com1"), ("reserved-lpt", "LPT9.x"),
                         ("only-dots", "..")):
    CASES.refusal("artifact_relative", f"id-{slug}", args=[{}, {"id": identifier}], raises=INVALID, message=UNSAFE,
                  guard=EXPECTED_PORTABLE)
CASES.refusal("artifact_relative", "full-path-4097-characters", args=[out("sources/" + "a" * 4087), {"id": "x"}], raises=INVALID,
              message=UNSAFE, guard=EXPECTED_PORTABLE)
CASES.refusal("artifact_relative", "full-path-4098-characters", args=[out("sources/" + "a" * 4088), {"id": "x"}], raises=INVALID,
              message=UNSAFE, guard=EXPECTED_PORTABLE)
for slug, value in (("another-directory", "sources/code_wikis/other"), ("none", None), ("empty", ""), ("a-number", 1),
                    ("a-list", ["sources/code_wikis/src-1"]), ("trailing-slash", "sources/code_wikis/src-1/"),
                    ("upper-case", "SOURCES/code_wikis/src-1"), ("the-output-directory-only", "sources/code_wikis")):
    CASES.refusal("artifact_relative", f"metadata-directory-{slug}", args=[{}, {"id": "src-1", "metadata": {"codebase_output_dir": value}}],
                  raises=INVALID, message=DIR_MISMATCH, guard=OUTPUT_MISMATCH)
CASES.refusal("artifact_relative", "no-id", args=[{}, {}], raises="builtins.KeyError", message="'id'", guard=RECORD_ID)
CASES.refusal("artifact_relative", "id-is-a-number", args=[{}, {"id": 1}], raises="builtins.AttributeError",
              message="'int' object has no attribute 'lower'", guard="safe_source_id(record['id'])")
CASES.refusal("artifact_relative", "id-is-none", args=[{}, {"id": None}], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'lower'", guard="safe_source_id(record['id'])")
CASES.refusal("artifact_relative", "record-is-a-list", args=[{}, []], raises="builtins.TypeError",
              message="list indices must be integers or slices, not str", guard=RECORD_ID)
CASES.refusal("artifact_relative", "config-is-a-list", args=[[], {"id": "x"}], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard=("config.get(\"integrations\")", 2))
CASES.refusal("artifact_relative", "missing-id-with-a-metadata-directory", args=[{}, {"metadata": {"codebase_output_dir": "sources/code_wikis/x"}}],
              raises="builtins.KeyError", message="'id'", guard=RECORD_ID)
CASES.refusal("artifact_relative", "unsafe-directory-before-missing-id", args=[out(1), {}], raises=INVALID, message=UNSAFE,
              guard=OUTPUT_PORTABLE)

# ----------------------------------------------------------------------------- strict_json
JSON_PARSE = 'json.loads(data.decode("utf-8"), object_pairs_hook=pairs, parse_constant=nonfinite)'
BAD_JSON = "invalid_delivery_json"
BOUND = "delivery_json_bound_exceeded"
DUPLICATE_KEY = 'raise IntakeInvalid("duplicate_delivery_key")'
NONFINITE = 'raise IntakeInvalid("nonfinite_delivery_number")'
NODE_BOUND = "count > 250_000"
DEPTH_BOUND = ("depth > MAX_DEPTH", 2)


def nest_lists(levels, leaf="0"):
    return ("[" * levels + leaf + "]" * levels).encode()


def nest_dicts(levels, leaf="0"):
    return ('{"a":' * levels + leaf + "}" * levels).encode()


for slug, data in (
        ("object", b'{"a": 1}'), ("empty-object", b"{}"), ("empty-array", b"[]"), ("array", b"[1, 2.5, true, null, \"x\"]"),
        ("string", b'"x"'), ("integer", b"7"), ("negative-zero", b"-0"), ("float-negative-zero", b"-0.0"), ("float", b"1.5"),
        ("true", b"true"), ("null", b"null"), ("padded-with-whitespace", b" \t\r\n{\"a\":1} \n"),
        ("overflowing-float-is-infinity", b"1e999"), ("huge-exponent-negative", b"-1e999"), ("tiny-float", b"1e-999"),
        ("big-integer", b"1" + b"0" * 300), ("integer-4300-digits", b"1" + b"0" * 4299),
        ("keys-keep-their-order", b'{"b":1,"a":2,"c":{"z":1,"y":2}}'),
        ("same-key-in-sibling-objects", b'[{"a":1},{"a":2}]'), ("keys-differing-in-case", b'{"a":1,"A":2}'),
        ("non-ascii-text", "{\"é\": \"ü\"}".encode()), ("escaped-text", b'{"a":"\\u00e9\\n\\t"}'), ("escaped-lone-surrogate", b'"\\ud800"'),
        ("escaped-surrogate-pair", b'"\\ud83d\\ude00"'), ("raw-astral-character", "\"\U0001f600\"".encode()),
        ("bytearray-input", bytearray(b'{"a":1}')), ("nan-as-a-string", b'"NaN"'), ("nan-as-a-key", b'{"NaN":1}'),
        ("depth-limit-lists", nest_lists(64)), ("depth-limit-dicts", nest_dicts(64)), ("depth-limit-mixed", b'[{"a":[{"a":' * 8 + b'0' + b'}]}]' * 8),
        ("depth-limit-empty-containers", b"[" * 64 + b"]" * 64),
        ("object-with-nested-containers-at-depth", b'{"a":' + nest_lists(63) + b"}"),
        ("wide-and-shallow", b"[" + b",".join([b"[]"] * 50) + b"]")):
    CASES.value("strict_json", slug, args=[data])
CASES.value("strict_json", "keyword-argument", kwargs={"data": b"[1]"})
# The count of nodes: the root plus every element and value; 250,000 are accepted and one more is not.
CASES.value("strict_json", "node-limit", args=[b"[" + b",".join([b"0"] * 249_999) + b"]"])
CASES.refusal("strict_json", "node-limit-plus-one", args=[b"[" + b",".join([b"0"] * 250_000) + b"]"], raises=INVALID, message=BOUND,
              guard=NODE_BOUND)
for slug, data in (("lists-65-deep-with-a-leaf", nest_lists(65)), ("lists-66-empty", b"[" * 66 + b"]" * 66),
                   ("dicts-65-deep-with-a-leaf", nest_dicts(65)), ("mixed-65-deep", b'[{"a":' * 32 + b"[0]" + b"}]" * 32),
                   ("lists-1000-deep", nest_lists(1000)), ("lists-2000-deep-empty", b"[" * 2000 + b"]" * 2000)):
    CASES.refusal("strict_json", f"depth-{slug}", args=[data], raises=INVALID, message=BOUND, guard=DEPTH_BOUND)
# Far past the depth the parser itself runs out of stack, and the error is reported as invalid JSON.
CASES.refusal("strict_json", "parser-recursion-lists", args=[b"[" * 150_000], raises=INVALID, message=BAD_JSON,
              guard=JSON_PARSE)
for slug, data in (("empty", b""), ("whitespace-only", b" \n"), ("truncated-object", b'{"a":'), ("unterminated-string", b'"a'),
                   ("trailing-comma", b"[1,]"), ("single-quotes", b"{'a':1}"), ("two-values", b"1 2"), ("trailing-text", b"{} x"),
                   ("leading-zero", b"01"), ("bare-word", b"nothing"), ("capital-true", b"True"), ("comment", b"[1] // x"),
                   ("unquoted-key", b"{a:1}"), ("plus-sign", b"+1"), ("hex-number", b"0x1"), ("lone-minus", b"-"),
                   ("raw-control-in-string", b'"a\nb"'), ("raw-tab-in-string", b'"a\tb"'), ("bad-escape", b'"\\x"'),
                   ("short-unicode-escape", b'"\\u12"'), ("byte-order-mark", b'\xef\xbb\xbf{"a":1}'),
                   ("integer-4301-digits", b"1" + b"0" * 4300), ("lone-open-bracket", b"["), ("only-a-comma", b","),
                   ("array-without-commas", b"[1 2]"), ("colon-without-a-key", b'{:1}')):
    CASES.refusal("strict_json", f"invalid-{slug}", args=[data], raises=INVALID, message=BAD_JSON, guard=JSON_PARSE)
for slug, data in (("invalid-start-byte", b"\xff"), ("truncated-sequence", b'"\xc3"'), ("overlong-nul", b"\xc0\x80"),
                   ("encoded-surrogate", b'"\xed\xa0\x80"'), ("latin-one-text", "\"é\"".encode("latin-1")),
                   ("utf-16-text", '{"a":1}'.encode("utf-16")), ("continuation-byte-alone", b"\x80"), ("beyond-unicode", b'"\xf4\x90\x80\x80"')):
    CASES.refusal("strict_json", f"undecodable-{slug}", args=[data], raises=INVALID, message=BAD_JSON, guard=JSON_PARSE)
# A repeated key and a non-finite constant are refused by hooks that raise inside the parser; the
# parser's caller treats that as invalid JSON, so the stable reason is the same.
for slug, data in (("top-level", b'{"a":1,"a":2}'), ("same-value", b'{"a":1,"a":1}'), ("nested", b'{"x":{"a":1,"a":2}}'),
                   ("inside-an-array", b'[{"a":1,"a":2}]'), ("deep", b'{"a":[{"b":{"c":1,"c":2}}]}'),
                   ("escaped-spelling", b'{"a":1,"\\u0061":2}'), ("empty-key", b'{"":1,"":2}'), ("three-times", b'{"a":1,"b":2,"a":3}')):
    CASES.refusal("strict_json", f"duplicate-{slug}", args=[data], raises=INVALID, message=BAD_JSON, guard=DUPLICATE_KEY)
for slug, data in (("nan", b"NaN"), ("infinity", b"Infinity"), ("negative-infinity", b"-Infinity"), ("nan-in-an-array", b"[NaN]"),
                   ("infinity-in-an-object", b'{"a":Infinity}'), ("nested-negative-infinity", b'{"a":[[-Infinity]]}')):
    CASES.refusal("strict_json", f"nonfinite-{slug}", args=[data], raises=INVALID, message=BAD_JSON, guard=NONFINITE)
# Arguments that are not bytes escape from the decode call.
for slug, item, kind in (("string", '{"a":1}', "str"), ("none", None, "NoneType"), ("int", 1, "int"), ("list", [b"{}"], "list"),
                         ("dict", {}, "dict")):
    CASES.refusal("strict_json", f"argument-{slug}", args=[item], raises="builtins.AttributeError",
                  message=f"'{kind}' object has no attribute 'decode'", guard='data.decode("utf-8")')

# ----------------------------------------------------------------------------- validate_delivery
SOURCE = "src-1"
PACKET = b'{"packet":1}'
INVALID_MANIFEST = "delivery_manifest_invalid"
INVALID_PROVENANCE = "delivery_provenance_invalid"
INVALID_MEMBERS = "delivery_members_invalid"
MEMBERS_MISMATCH = "delivery_members_mismatch"
CHECKSUM = "delivery_checksum_mismatch"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def entry(name_, data, **changes):
    value = {"path": name_, "size_bytes": len(data), "sha256": sha(data)}
    for key, new in changes.items():
        if new is MISSING:
            del value[key]
        else:
            value[key] = new
    return value


def invocation(**changes):
    value = {"executed_by": "external_worker", "argv": ["run"], "plugins_enabled": False, "hooks_enabled": False,
             "network_access": False}
    for key, new in changes.items():
        if new is MISSING:
            del value[key]
        else:
            value[key] = new
    return value


def manifest(**changes):
    value = {"schema_version": "1", "artifact_kind": "codebase_evidence", "source_id": SOURCE, "intake_profile": PROFILE,
             "generated_at": "2026-01-01T00:00:00Z", "producer": {"name": "p", "version": "1"}, "invocation": invocation(),
             "files": [entry("packet.json", PACKET)], "packet_path": "packet.json"}
    for key, new in changes.items():
        if new is MISSING:
            del value[key]
        else:
            value[key] = new
    return value


def render(value):
    return json.dumps(value).encode()


def files_of(value=None, **members):
    """A delivery: the manifest bytes and the packet, plus any named members."""
    result = {MANIFEST: render(manifest() if value is None else value), "packet.json": PACKET}
    result.update(members)
    return result


def refuse(slug, reason, guard, value=None, source=SOURCE, backstop=(), **members):
    CASES.refusal("validate_delivery", slug, args=[files_of(value, **members), source], raises=INVALID, message=reason, guard=guard,
                  backstop=backstop)


def accept(slug, value=None, source=SOURCE, **members):
    CASES.value("validate_delivery", slug, args=[files_of(value, **members), source])


accept("minimal-delivery")
CASES.value("validate_delivery", "keyword-arguments", kwargs={"source_id": SOURCE, "files": files_of()})
accept("extra-manifest-fields-are-kept", manifest(extra={"k": [1, 2]}, note="x"))
accept("another-source-id", manifest(source_id="other:id/1"), source="other:id/1")
accept("source-id-absent-from-the-manifest-and-none", {k: v for k, v in manifest().items() if k != "source_id"}, source=None)
accept("padded-provenance-text", manifest(generated_at="  t  ", producer={"name": " n ", "version": " v "}, invocation=invocation(argv=[" a "])))
accept("several-arguments", manifest(invocation=invocation(argv=["a", "b", "--c"])))
accept("producer-with-extra-fields", manifest(producer={"name": "p", "version": "1", "extra": 1}))
accept("invocation-with-extra-fields", manifest(invocation=invocation(extra=True)))
two = {"a/b.json": b"[1]", "c.md": b"# x", "d.txt": b""}
accept("three-nested-members", manifest(files=[entry("a/b.json", two["a/b.json"]), entry("c.md", two["c.md"]), entry("d.txt", two["d.txt"]),
                                               entry("packet.json", PACKET)]), **two)
accept("members-declared-in-any-order", manifest(files=[entry("d.txt", b""), entry("packet.json", PACKET)]), **{"d.txt": b""})
CASES.value("validate_delivery", "packet-is-a-nested-member", args=[
    {MANIFEST: render(manifest(files=[entry("a/p.json", b"{}")], packet_path="a/p.json")), "a/p.json": b"{}"}, SOURCE])
CASES.value("validate_delivery", "member-with-non-ascii-bytes", args=[
    {MANIFEST: render(manifest(files=[entry("packet.json", b"\xff\x00\xfe")])), "packet.json": b"\xff\x00\xfe"}, SOURCE])
CASES.value("validate_delivery", "member-is-a-bytearray", args=[
    {MANIFEST: render(manifest()), "packet.json": bytearray(PACKET)}, SOURCE])
CASES.value("validate_delivery", "files-128-entries", args=[
    {MANIFEST: render(manifest(files=[entry(f"f{i}.json", b"") for i in range(127)] + [entry("packet.json", PACKET)])),
     "packet.json": PACKET, **{f"f{i}.json": b"" for i in range(127)}}, SOURCE])

# The manifest itself.
CASES.refusal("validate_delivery", "no-files-at-all", args=[{}, SOURCE], raises=INVALID, message="delivery_manifest_missing",
              guard="MANIFEST not in files")
CASES.refusal("validate_delivery", "only-the-packet", args=[{"packet.json": PACKET}, SOURCE], raises=INVALID,
              message="delivery_manifest_missing", guard="MANIFEST not in files")
CASES.refusal("validate_delivery", "manifest-named-with-another-case", args=[{"Artifact-Manifest.json": render(manifest()), "packet.json": PACKET}, SOURCE],
              raises=INVALID, message="delivery_manifest_missing", guard="MANIFEST not in files")
for slug, data in (("invalid-json", b"{"), ("empty", b""), ("duplicate-key", b'{"a":1,"a":2}'), ("nan", b'{"a":NaN}'),
                   ("undecodable", b"\xff"), ("deep", nest_lists(65))):
    CASES.refusal("validate_delivery", f"manifest-{slug}", args=[{MANIFEST: data}, SOURCE], raises=INVALID,
                  message={"deep": BOUND}.get(slug, BAD_JSON), guard={"deep": DEPTH_BOUND}.get(slug, {"duplicate-key": DUPLICATE_KEY, "nan": NONFINITE}.get(slug, JSON_PARSE)))
for slug, data in (("array", b"[]"), ("string", b'"x"'), ("number", b"1"), ("null", b"null"), ("true", b"true"), ("empty-array-of-manifests", b"[{}]")):
    CASES.refusal("validate_delivery", f"manifest-is-{slug}", args=[{MANIFEST: data}, SOURCE], raises=INVALID, message=INVALID_MANIFEST,
                  guard="not isinstance(manifest, dict)")
CASES.refusal("validate_delivery", "manifest-is-a-string", args=[{MANIFEST: "{}"}, SOURCE], raises="builtins.AttributeError",
              message="'str' object has no attribute 'decode'", guard='data.decode("utf-8")')
CASES.refusal("validate_delivery", "files-is-none", args=[None, SOURCE], raises="builtins.TypeError",
              message="argument of type 'NoneType' is not a container or iterable", guard="MANIFEST not in files")
for slug, field, value in (("schema-missing", "schema_version", MISSING), ("schema-two", "schema_version", "2"), ("schema-number", "schema_version", 1),
                           ("schema-padded", "schema_version", "1 "), ("schema-none", "schema_version", None), ("schema-empty", "schema_version", ""),
                           ("schema-float", "schema_version", 1.0), ("schema-true", "schema_version", True)):
    refuse(slug, INVALID_MANIFEST, 'manifest.get("schema_version") != "1"', manifest(**{field: value}))
for slug, value in (("missing", MISSING), ("other", "document"), ("case", "Codebase_Evidence"), ("none", None), ("a-list", ["codebase_evidence"])):
    refuse(f"kind-{slug}", INVALID_MANIFEST, 'manifest.get("artifact_kind") != "codebase_evidence"', manifest(artifact_kind=value))
for slug, value, source in (("other", "other", SOURCE), ("case", "SRC-1", SOURCE), ("padded", "src-1 ", SOURCE), ("none-against-a-source", None, SOURCE),
                            ("missing-against-a-source", MISSING, SOURCE), ("a-number", 1, SOURCE), ("empty", "", SOURCE)):
    refuse(f"source-{slug}", INVALID_MANIFEST, 'manifest.get("source_id") != source_id', manifest(source_id=value), source=source)
refuse("source-argument-differs", INVALID_MANIFEST, 'manifest.get("source_id") != source_id', source="src-2")
refuse("source-argument-is-none-and-the-manifest-names-one", INVALID_MANIFEST, 'manifest.get("source_id") != source_id', source=None)
refuse("source-argument-is-a-number", INVALID_MANIFEST, 'manifest.get("source_id") != source_id', source=1)
for slug, value in (("missing", MISSING), ("other", "other_profile/v1"), ("case", PROFILE.upper()), ("padded", PROFILE + " "),
                    ("none", None), ("previous-version", "qualified_context_packet/v0")):
    refuse(f"profile-{slug}", INVALID_MANIFEST, 'manifest.get("intake_profile") != PROFILE', manifest(intake_profile=value))
# The checks of the first group run in this order; each case also breaks the next group, which is not reached.
refuse("manifest-checks-come-before-the-provenance-checks", INVALID_MANIFEST, 'manifest.get("schema_version") != "1"',
       manifest(schema_version="2", generated_at=MISSING, producer=None))
refuse("manifest-checks-come-before-the-members-checks", INVALID_MANIFEST, 'manifest.get("intake_profile") != PROFILE',
       manifest(intake_profile="x", files=[]))

# The provenance.
PROV_TIME_TYPE = 'not isinstance(manifest.get("generated_at"), str)'
PROV_TIME_BLANK = 'not manifest["generated_at"].strip()'
PROV_PRODUCER = "not isinstance(producer, dict)"
PROV_PRODUCER_TEXT = 'not all(isinstance(producer.get(key), str) and producer[key].strip() for key in ("name", "version"))'
PROV_INVOCATION = "not isinstance(invocation, dict)"
PROV_EXECUTED = 'invocation.get("executed_by") != "external_worker"'
PROV_ARGV_TYPE = 'not isinstance(invocation.get("argv"), list)'
PROV_ARGV_EMPTY = 'not invocation["argv"]'
PROV_ARGV_TEXT = "not all(isinstance(item, str) and item.strip() for item in invocation[\"argv\"])"
PROV_FLAGS = 'any(invocation.get(key) is not False for key in ("plugins_enabled", "hooks_enabled", "network_access"))'
for slug, value in (("missing", MISSING), ("none", None), ("a-number", 5), ("a-list", ["t"])):
    refuse(f"generated-at-{slug}", INVALID_PROVENANCE, PROV_TIME_TYPE, manifest(generated_at=value))
for slug, value in (("empty", ""), ("spaces", "   "), ("tab-and-newline", "\t\n"), ("no-break-space", "\xa0"), ("ideographic-space", "　"),
                    ("cr", "\r")):
    refuse(f"generated-at-blank-{slug}", INVALID_PROVENANCE, PROV_TIME_BLANK, manifest(generated_at=value))
for slug, value in (("missing", MISSING), ("none", None), ("a-string", "p"), ("a-list", [{"name": "p", "version": "1"}]), ("a-number", 0)):
    refuse(f"producer-{slug}", INVALID_PROVENANCE, PROV_PRODUCER, manifest(producer=value))
for slug, producer in (("empty", {}), ("no-name", {"version": "1"}), ("no-version", {"name": "p"}), ("blank-name", {"name": " ", "version": "1"}),
                       ("blank-version", {"name": "p", "version": "\t"}), ("name-a-number", {"name": 1, "version": "1"}),
                       ("version-a-number", {"name": "p", "version": 1}), ("name-none", {"name": None, "version": "1"}),
                       ("version-none", {"name": "p", "version": None}), ("empty-name", {"name": "", "version": "1"}),
                       ("empty-version", {"name": "p", "version": ""}), ("name-a-list", {"name": ["p"], "version": "1"}),
                       ("version-a-list", {"name": "p", "version": ["1"]})):
    refuse(f"producer-fields-{slug}", INVALID_PROVENANCE, PROV_PRODUCER_TEXT, manifest(producer=producer))
for slug, value in (("missing", MISSING), ("none", None), ("a-list", [invocation()]), ("a-string", "external_worker")):
    refuse(f"invocation-{slug}", INVALID_PROVENANCE, PROV_INVOCATION, manifest(invocation=value))
for slug, value in (("missing", MISSING), ("other", "internal"), ("none", None), ("case", "External_Worker"), ("padded", "external_worker "),
                    ("a-list", ["external_worker"])):
    refuse(f"executed-by-{slug}", INVALID_PROVENANCE, PROV_EXECUTED, manifest(invocation=invocation(executed_by=value)))
for slug, value in (("missing", MISSING), ("none", None), ("a-string", "run"), ("a-tuple-like-dict", {"0": "run"}), ("a-number", 1)):
    refuse(f"argv-{slug}", INVALID_PROVENANCE, PROV_ARGV_TYPE, manifest(invocation=invocation(argv=value)),
           backstop=PROV_ARGV_EMPTY if slug == "none" else [])
refuse("argv-empty", INVALID_PROVENANCE, PROV_ARGV_EMPTY, manifest(invocation=invocation(argv=[])))
for slug, argv in (("a-number", [1]), ("none", [None]), ("blank", [" "]), ("empty-string", [""]), ("tab", ["\t"]), ("second-blank", ["a", " "]),
                   ("second-a-number", ["a", 2]), ("a-list-item", [["a"]]), ("last-blank-after-many", ["a", "b", "c", ""])):
    refuse(f"argv-item-{slug}", INVALID_PROVENANCE, PROV_ARGV_TEXT, manifest(invocation=invocation(argv=argv)))
for flag in ("plugins_enabled", "hooks_enabled", "network_access"):
    for slug, value in (("true", True), ("missing", MISSING), ("none", None), ("zero", 0), ("empty-string", ""), ("string", "false"),
                        ("empty-list", [])):
        refuse(f"{flag.replace('_', '-')}-{slug}", INVALID_PROVENANCE, PROV_FLAGS, manifest(invocation=invocation(**{flag: value})))
# Ordering inside the provenance: the first failing check names nothing different, so only the later ones are pinned by acceptance above;
# a wrong provenance is reported before the members are looked at.
refuse("provenance-comes-before-the-members-checks", INVALID_PROVENANCE, PROV_TIME_TYPE, manifest(generated_at=None, files=[], packet_path=None))
refuse("provenance-type-error-order-producer-before-invocation", INVALID_PROVENANCE, PROV_PRODUCER, manifest(producer=None, invocation=None))

# The declared members.
MEMBER_LIST = "not isinstance(declared, list)"
MEMBER_COUNT = "not 1 <= len(declared) <= MAX_FILES"
MEMBER_ITEM = "not isinstance(item, dict)"
MEMBER_IS_MANIFEST = "path == MANIFEST"
MEMBER_DUPLICATE = "path in paths"
MEMBER_ABSENT = "path not in files"
SIZE_TYPE = 'type(item.get("size_bytes")) is not int'
SIZE_VALUE = 'item["size_bytes"] != len(files[path])'
DIGEST = 'item.get("sha256") != hashlib.sha256(files[path]).hexdigest()'
UNDECLARED = "paths != set(files) - {MANIFEST}"
for slug, value in (("missing", MISSING), ("none", None), ("a-dict", {"packet.json": 1}), ("a-string", "packet.json"), ("a-tuple-like", 1)):
    refuse(f"files-{slug}", INVALID_MEMBERS, MEMBER_LIST, manifest(files=value),
           backstop=MEMBER_ITEM if slug in ("a-dict", "a-string") else [])
refuse("files-empty", INVALID_MEMBERS, MEMBER_COUNT, manifest(files=[]))
CASES.refusal("validate_delivery", "files-129-entries", args=[files_of(manifest(files=[None] * 129)), SOURCE], raises=INVALID,
              message=INVALID_MEMBERS, guard=MEMBER_COUNT, backstop=MEMBER_ITEM)
CASES.refusal("validate_delivery", "files-129-entries-that-would-all-match", args=[
    {MANIFEST: render(manifest(files=[entry(f"f{i}.json", b"") for i in range(128)] + [entry("packet.json", PACKET)])), "packet.json": PACKET,
     **{f"f{i}.json": b"" for i in range(128)}}, SOURCE], raises=INVALID, message=INVALID_MEMBERS, guard=MEMBER_COUNT)
for slug, item in (("none", None), ("a-string", "packet.json"), ("a-list", ["packet.json"]), ("a-number", 1), ("true", True)):
    refuse(f"member-{slug}", INVALID_MEMBERS, MEMBER_ITEM, manifest(files=[item]))
refuse("member-after-a-valid-one-is-not-an-object", INVALID_MEMBERS, MEMBER_ITEM, manifest(files=[entry("packet.json", PACKET), 5]))
PATH_OF_MEMBER = 'portable_path(item.get("path"))'
for slug, value in (("missing", MISSING), ("none", None), ("a-number", 1), ("empty", ""), ("absolute", "/packet.json"), ("hidden", ".packet.json"),
                    ("parent", "../packet.json"), ("backslash", "a\\b.json"), ("reserved", "con.json"), ("trailing-dot", "packet."),
                    ("trailing-space", "packet.json "), ("a-list", ["packet.json"]), ("4097-characters", "a" * 4097)):
    refuse(f"member-path-{slug}", UNSAFE, PATH_OF_MEMBER, manifest(files=[entry("packet.json", PACKET, path=value)]))
refuse("member-path-unsafe-before-the-other-fields", UNSAFE, PATH_OF_MEMBER,
       manifest(files=[entry("packet.json", PACKET, path="..", size_bytes=1, sha256="x")]))
refuse("member-is-the-manifest", MEMBERS_MISMATCH, MEMBER_IS_MANIFEST, manifest(files=[entry(MANIFEST, b"x"), entry("packet.json", PACKET)]))
refuse("member-is-the-manifest-first-and-alone", MEMBERS_MISMATCH, MEMBER_IS_MANIFEST, manifest(files=[entry(MANIFEST, files_of()[MANIFEST])]))
refuse("member-listed-twice", MEMBERS_MISMATCH, MEMBER_DUPLICATE, manifest(files=[entry("packet.json", PACKET), entry("packet.json", PACKET)]))
refuse("member-listed-twice-not-adjacent", MEMBERS_MISMATCH, MEMBER_DUPLICATE,
       manifest(files=[entry("packet.json", PACKET), entry("a.txt", b"a"), entry("packet.json", PACKET)]), **{"a.txt": b"a"})
refuse("member-not-among-the-files", MEMBERS_MISMATCH, MEMBER_ABSENT, manifest(files=[entry("packet.json", PACKET), entry("gone.txt", b"")]))
refuse("member-path-differs-in-case", MEMBERS_MISMATCH, MEMBER_ABSENT, manifest(files=[entry("Packet.json", PACKET)]))
refuse("an-absent-member-before-a-bad-checksum", MEMBERS_MISMATCH, MEMBER_ABSENT,
       manifest(files=[entry("gone.txt", b""), entry("packet.json", PACKET, size_bytes=99)]))
refuse("a-bad-checksum-before-an-absent-member", CHECKSUM, SIZE_VALUE,
       manifest(files=[entry("packet.json", PACKET, size_bytes=99), entry("gone.txt", b"")]))
refuse("a-duplicate-before-a-bad-checksum", MEMBERS_MISMATCH, MEMBER_DUPLICATE,
       manifest(files=[entry("packet.json", PACKET), entry("packet.json", PACKET, size_bytes=1)]))
for slug, value in (("missing", MISSING), ("none", None), ("a-string", str(len(PACKET))), ("a-float", float(len(PACKET))), ("true", True),
                    ("false", False)):
    refuse(f"size-{slug}", CHECKSUM, SIZE_TYPE, manifest(files=[entry("packet.json", PACKET, size_bytes=value)]),
           backstop=SIZE_VALUE if slug in ("none", "a-string", "true", "false") else [])
# A boolean equals the integers 0 and 1, so only the exact type check refuses a one-byte and an empty member that declare it.
for slug, data, value in (("true-for-a-one-byte-member", b"x", True), ("false-for-an-empty-member", b"", False)):
    refuse(f"size-{slug}", CHECKSUM, SIZE_TYPE, manifest(files=[entry("packet.json", PACKET), entry("one.txt", data, size_bytes=value)]),
           backstop=[], **{"one.txt": data})
for slug, value in (("one-more", len(PACKET) + 1), ("one-less", len(PACKET) - 1), ("zero", 0), ("negative", -len(PACKET)), ("huge", 10 ** 30)):
    refuse(f"size-{slug}", CHECKSUM, SIZE_VALUE, manifest(files=[entry("packet.json", PACKET, size_bytes=value)]))
for slug, value in (("missing", MISSING), ("none", None), ("empty", ""), ("upper-case", sha(PACKET).upper()), ("of-other-bytes", sha(PACKET + b" ")),
                    ("with-a-prefix", "sha256:" + sha(PACKET)), ("truncated", sha(PACKET)[:-1]), ("with-a-trailing-space", sha(PACKET) + " "),
                    ("a-number", 5), ("a-list", [sha(PACKET)]), ("of-the-manifest", sha(b"x"))):
    refuse(f"sha256-{slug}", CHECKSUM, DIGEST, manifest(files=[entry("packet.json", PACKET, sha256=value)]))
refuse("the-second-member-has-the-bad-digest", CHECKSUM, DIGEST,
       manifest(files=[entry("a.txt", b"a"), entry("packet.json", PACKET, sha256="0" * 64)]), **{"a.txt": b"a"})
refuse("size-is-checked-before-the-digest-but-both-give-one-reason", CHECKSUM, SIZE_VALUE,
       manifest(files=[entry("packet.json", PACKET, size_bytes=1, sha256="x")]), backstop=DIGEST)
CASES.refusal("validate_delivery", "a-file-the-manifest-does-not-declare", args=[files_of(**{"extra.txt": b"x"}), SOURCE], raises=INVALID,
              message=MEMBERS_MISMATCH, guard=UNDECLARED)
CASES.refusal("validate_delivery", "an-undeclared-file-after-a-bad-checksum-is-not-reached", args=[
    files_of(manifest(files=[entry("packet.json", PACKET, size_bytes=1)]), **{"extra.txt": b"x"}), SOURCE], raises=INVALID, message=CHECKSUM,
    guard=SIZE_VALUE)
CASES.refusal("validate_delivery", "an-undeclared-file-before-the-packet-path-is-checked", args=[
    files_of(manifest(packet_path=None), **{"extra.txt": b"x"}), SOURCE], raises=INVALID, message=MEMBERS_MISMATCH, guard=UNDECLARED)

# The packet path.
PACKET_PATH = 'portable_path(manifest.get("packet_path"))'
for slug, value in (("missing", MISSING), ("none", None), ("a-number", 1), ("empty", ""), ("absolute", "/packet.json"), ("hidden", ".packet.json"),
                    ("reserved", "nul"), ("backslash", "a\\b"), ("a-list", ["packet.json"])):
    refuse(f"packet-path-{slug}", UNSAFE, PACKET_PATH, manifest(packet_path=value))
refuse("packet-path-is-not-a-declared-member", "delivery_packet_missing", "packet_path not in paths", manifest(packet_path="other.json"))
refuse("packet-path-differs-in-case", "delivery_packet_missing", "packet_path not in paths", manifest(packet_path="PACKET.json"))
refuse("packet-path-is-the-manifest", "delivery_packet_missing", "packet_path not in paths", manifest(packet_path=MANIFEST))
refuse("packet-path-with-a-trailing-slash", UNSAFE, PACKET_PATH, manifest(packet_path="packet.json/"))

# ----------------------------------------------------------------------------- validator_refusal
CASES.value("validator_refusal", "reason-only", args=[obj("PacketValidatorUnavailable", reason="packet_validator_missing")])
for slug, fields in (
        ("installed-version", {"installed": "6.1.1"}), ("detail", {"detail": "the files differ"}),
        ("remedy", {"remedy": "Restart the process."}),
        ("installed-and-detail", {"installed": "6.1.1", "detail": "d"}),
        ("everything", {"installed": "6.2.0", "detail": "d", "remedy": "r"}),
        ("empty-installed-is-not-reported", {"installed": ""}), ("empty-detail-is-not-reported", {"detail": ""}),
        ("empty-remedy-falls-back-to-the-install-instruction", {"remedy": ""}),
        ("none-everywhere", {"installed": None, "detail": None, "remedy": None}),
        ("version-mismatch-reason", {"reason": "packet_validator_version_mismatch", "installed": "6.1.1"}),
        ("code-mismatch-reason", {"reason": "packet_validator_code_mismatch", "installed": "6.2.0", "detail": "x", "remedy": "y"}),
        ("non-ascii-and-surrogate", {"installed": "é", "detail": "\ud800", "remedy": "\r\n"}),
        ("empty-reason", {"reason": ""})):
    CASES.value("validator_refusal", slug, args=[obj("PacketValidatorUnavailable", **{"reason": "packet_validator_missing", **fields})])
CASES.value("validator_refusal", "keyword-argument", kwargs={"exc": obj("PacketValidatorUnavailable", reason="r")})
CASES.refusal("validator_refusal", "an-exception-without-the-attributes", args=[ValueError("x")], raises="builtins.AttributeError",
              message="'ValueError' object has no attribute 'installed'", guard=("exc.installed", 2), backstop=("exc.installed", 1))
CASES.refusal("validator_refusal", "not-an-exception", args=[None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'installed'", guard=("exc.installed", 2), backstop=("exc.installed", 1))
CASES.refusal("validator_refusal", "the-other-packet-exception", args=[obj("PacketInvalid", code="c")], raises="builtins.AttributeError",
              message="'PacketInvalid' object has no attribute 'installed'", guard=("exc.installed", 2), backstop=("exc.installed", 1))

# ----------------------------------------------------------------------------- inspect_packet
# A configuration naming ``evidence_usage`` lets the sibling usage gate decide without reading
# anything, and a record that denies retrieval makes it refuse, so these vectors end in a report.
HOST = {"evidence_usage": {"state_id": "host"}}
DENIED = {"retrieval_eligible": False}
ROOT = Path("conformance-root-that-is-never-read")


def host(**settings):
    return {**HOST, "integrations": {"codebase_analysis": {"intake_profile": PROFILE, **settings}}}


def arch(**fields):
    return {"id": "src-1", "kind": "codebase_architecture", "metadata": {**DENIED}, **fields}


def refused_report(reason, source="src-1"):
    return {"profile": PROFILE, "validator": VALIDATOR, "source_id": source, "valid": False, "delivery_integrity": "not_validated",
            "native_validation": None, "host_reconciliation": {"state": "unevaluated", "reason": "no-live-source-or-trusted-reconciliation"},
            "worker_authentication": "not_established", "network_io_executed": False, "reason": reason}


UNREADABLE = "delivery_unreadable_or_invalid"
BEYOND = "effectful: the lines that follow read the delivery or run the installed validator, so the guard is not removed"
CASES.value("inspect_packet", "profile-not-enabled", args=[ROOT, {}, {"id": "src-1"}])
CASES.value("inspect_packet", "profile-not-enabled-for-another-kind", args=[ROOT, host(), {"id": "src-1", "kind": "document"}])
CASES.value("inspect_packet", "profile-conflicting", args=[ROOT, host(intake_profile="other"), arch()])
CASES.value("inspect_packet", "profile-conflicting-in-the-metadata", args=[ROOT, HOST, {"id": "src-1", "metadata": {"codebase_intake_profile": "other"}}])
CASES.value("inspect_packet", "keyword-arguments", kwargs={"record": {"id": "k"}, "config": {}, "root": ROOT})
CASES.value("inspect_packet", "root-is-not-used-before-the-read", args=[None, {}, {"id": "src-1"}])
CASES.value("inspect_packet", "no-id-in-the-report", args=[ROOT, {}, {}])
# The raw snapshot's own flag is honoured only when it is exactly False.
for slug, intake in (("false", {"bounded": False}), ("false-with-other-fields", {"bounded": False, "files": 3})):
    CASES.value("inspect_packet", f"raw-snapshot-{slug}", args=[ROOT, host(), arch(metadata={"codebase_intake": intake})])
for slug, intake in (("true", {"bounded": True}), ("missing", {}), ("none", {"bounded": None}), ("zero", {"bounded": 0}),
                     ("empty-string", {"bounded": ""}), ("a-string", {"bounded": "false"}), ("not-a-dict", "bounded"),
                     ("a-list", [False]), ("none-intake", None), ("a-number", 0)):
    CASES.value("inspect_packet", f"raw-snapshot-{slug}-goes-on", args=[ROOT, host(), arch(metadata={"codebase_intake": intake, **DENIED})])
CASES.value("inspect_packet", "raw-snapshot-bound-comes-before-the-directory-check", args=[
    ROOT, host(output_dir="other/x"), arch(metadata={"codebase_intake": {"bounded": False}})])
CASES.value("inspect_packet", "profile-check-comes-before-the-raw-snapshot-check", args=[
    ROOT, {}, {"id": "src-1", "metadata": {"codebase_intake": {"bounded": False}}}])
# The delivery directory is worked out before anything is read.
for slug, settings in (("another-root", {"output_dir": "other/x"}), ("bare-root", {"output_dir": "sources"}), ("hidden", {"output_dir": "sources/.x"}),
                       ("none", {"output_dir": None}), ("a-number", {"output_dir": 7})):
    CASES.value("inspect_packet", f"output-directory-{slug}", args=[ROOT, host(**settings), arch()])
CASES.value("inspect_packet", "directory-mismatch", args=[ROOT, host(), arch(metadata={"codebase_output_dir": "sources/elsewhere", **DENIED})])
CASES.value("inspect_packet", "reserved-name-id", args=[ROOT, host(), arch(id="con")])
CASES.value("inspect_packet", "id-with-a-leading-dot", args=[ROOT, host(), arch(id=".x")])
CASES.value("inspect_packet", "metadata-none-is-an-empty-mapping", args=[ROOT, host(), arch(metadata=None, retrieval_eligible=False)])
CASES.value("inspect_packet", "no-id-is-unreadable", args=[ROOT, host(), {"kind": "codebase_architecture", "metadata": {**DENIED}}])
CASES.value("inspect_packet", "id-a-number-is-unreadable", args=[ROOT, host(), arch(id=5)])
CASES.value("inspect_packet", "config-none-is-unreadable", args=[ROOT, None, {"id": "src-1"}])
CASES.value("inspect_packet", "config-a-list-is-unreadable", args=[ROOT, [], {"id": "src-1"}])
CASES.value("inspect_packet", "metadata-a-string-is-unreadable", args=[ROOT, host(), {"id": "src-1", "kind": "codebase_architecture", "metadata": "x"}])
CASES.value("inspect_packet", "metadata-a-list-is-unreadable", args=[ROOT, host(), {"id": "src-1", "kind": "codebase_architecture", "metadata": ["x"]}])
CASES.value("inspect_packet", "integrations-a-list-is-not-enabled", args=[ROOT, {"integrations": []}, arch()])
CASES.refusal("inspect_packet", "record-is-a-list", args=[ROOT, {}, []], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard='record.get("id")', beyond=BEYOND)
CASES.refusal("inspect_packet", "record-is-none", args=[ROOT, {}, None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard='record.get("id")', beyond=BEYOND)
# The usage gate refuses before any read. Each of its reasons is reported as it is.
for slug, fields in (("denied-in-the-metadata", {}), ("denied-at-the-top", {"retrieval_eligible": False, "metadata": {}}),
                     ("not-a-boolean", {"metadata": {"retrieval_eligible": "yes"}}), ("a-number", {"metadata": {"retrieval_eligible": 1}}),
                     ("none", {"metadata": {"retrieval_eligible": None}}),
                     ("bad-revision-claim", {"metadata": {"usage_revision_id": "x", **DENIED}}),
                     ("policy-label", {"metadata": {"usage_policy": {}}}),
                     ("denied-in-the-provenance", {"metadata": {}, "provenance": {"retrieval_eligible": False}}),
                     ("conflicting-revisions", {"metadata": {"usage_revision_id": "sha256:" + "a" * 64}, "usage_revision_id": "sha256:" + "b" * 64})):
    CASES.value("inspect_packet", f"usage-{slug}", args=[ROOT, host(), arch(**fields)])
CASES.value("inspect_packet", "usage-denial-through-the-metadata-profile", args=[
    ROOT, HOST, {"id": "src-1", "metadata": {"codebase_intake_profile": PROFILE, **DENIED}}])
CASES.value("inspect_packet", "usage-denial-with-a-custom-output-directory", args=[ROOT, host(output_dir="sources/x/y"), arch()])
CASES.value("inspect_packet", "usage-denial-with-the-live-reconciliation-setting", args=[ROOT, host(require_live_reconciliation=True), arch()])

# What follows the read of the delivery.
AFTER_READ = "effectful: reached only with the delivery's files, which are read from the workspace or the delivery directory"
for fragment in ("if files is None:",
                 "manifest, packet_path = validate_delivery(files, record[\"id\"])",
                 "report[\"delivery_integrity\"] = \"valid\"",
                 "report[\"delivery_manifest\"] = {",
                 "data = files[packet_path]",
                 "report[\"original\"] = {",
                 "validation = validate_context_packet(data)",
                 "payload = validation.packet.to_payload()",
                 "omitted = []",
                 "if \"content\" in payload[\"response\"]:",
                 "report.update(valid=True,",
                 "settings = (config.get(\"integrations\") or {}).get(\"codebase_analysis\") or {}",
                 "required = settings.get(\"require_live_reconciliation\", False)",
                 "if type(required) is not bool:",
                 "report[\"policy_satisfied\"] = not required",
                 "report[\"policy_reason\"] = \"live_reconciliation_required\" if required else \"structural_intake_accepted\"",
                 "report[\"reason\"] = exc.code"):
    CASES.unreached(fragment, AFTER_READ)

# ----------------------------------------------------------------------------- normalized_issues
# The profile is decided first, then a missing root, then the report is built again and compared with
# the stored one; a report that is not valid names its own reason.
DENIAL_REPORT = refused_report("usage_permission_denied")
CASES.value("normalized_issues", "no-profile", args=[ROOT, {}, {"id": "src-1"}, {}])
CASES.value("normalized_issues", "no-profile-and-no-root", args=[None, {}, {"id": "src-1"}, {}])
CASES.value("normalized_issues", "no-profile-with-an-unrelated-section", args=[ROOT, {}, {"id": "src-1"}, {"qualified_context": None}])
CASES.value("normalized_issues", "keyword-arguments", kwargs={"normalized": {}, "record": {}, "config": {}, "root": None})
CASES.value("normalized_issues", "conflicting-profile", args=[ROOT, host(intake_profile="other"), arch(), {}])
CASES.value("normalized_issues", "conflicting-profile-without-a-root", args=[None, host(intake_profile="other"), arch(), {}])
CASES.value("normalized_issues", "conflicting-profile-in-the-normalized-record", args=[ROOT, {}, {"id": "src-1"}, {"qualified_context": {"profile": "other"}}])
CASES.value("normalized_issues", "no-root-from-the-configuration", args=[None, host(), arch(), {}])
CASES.value("normalized_issues", "no-root-from-the-metadata", args=[None, {}, {"id": "src-1", "metadata": {"codebase_intake_profile": PROFILE}}, {}])
CASES.value("normalized_issues", "no-root-from-the-normalized-record", args=[None, {}, {"id": "src-1"}, {"qualified_context": {"profile": PROFILE}}])
CASES.value("normalized_issues", "stored-report-missing", args=[ROOT, host(), arch(), {}])
CASES.value("normalized_issues", "stored-report-none", args=[ROOT, host(), arch(), {"qualified_context": None}])
CASES.value("normalized_issues", "stored-report-empty", args=[ROOT, host(), arch(), {"qualified_context": {}}])
CASES.value("normalized_issues", "stored-report-of-another-reason", args=[ROOT, host(), arch(), {"qualified_context": refused_report("raw_snapshot_bound_exceeded")}])
CASES.value("normalized_issues", "stored-report-of-another-source", args=[ROOT, host(), arch(), {"qualified_context": refused_report("usage_permission_denied", "src-2")}])
CASES.value("normalized_issues", "stored-report-claims-validity", args=[ROOT, host(), arch(), {"qualified_context": {**DENIAL_REPORT, "valid": True}}])
CASES.value("normalized_issues", "stored-report-has-an-extra-field", args=[ROOT, host(), arch(), {"qualified_context": {**DENIAL_REPORT, "extra": 1}}])
CASES.value("normalized_issues", "stored-report-lacks-a-field", args=[ROOT, host(), arch(), {"qualified_context": {k: v for k, v in DENIAL_REPORT.items() if k != "reason"}}])
CASES.value("normalized_issues", "stored-report-is-a-string", args=[ROOT, host(), arch(), {"qualified_context": "x"}])
CASES.value("normalized_issues", "stored-report-matches-an-invalid-report", args=[ROOT, host(), arch(), {"qualified_context": DENIAL_REPORT}])
CASES.value("normalized_issues", "stored-report-matches-an-invalid-report-with-reordered-keys", args=[
    ROOT, host(), arch(), {"qualified_context": dict(reversed(list(DENIAL_REPORT.items())))}])
CASES.value("normalized_issues", "stored-report-matches-when-the-profile-is-in-the-metadata", args=[
    ROOT, HOST, {"id": "src-1", "metadata": {"codebase_intake_profile": PROFILE, **DENIED}}, {"qualified_context": DENIAL_REPORT}])
CASES.value("normalized_issues", "stored-report-matches-a-bound-report", args=[
    ROOT, host(), arch(metadata={"codebase_intake": {"bounded": False}}), {"qualified_context": refused_report("raw_snapshot_bound_exceeded")}])
CASES.value("normalized_issues", "stored-report-matches-a-directory-mismatch", args=[
    ROOT, host(), arch(metadata={"codebase_output_dir": "sources/x", **DENIED}), {"qualified_context": refused_report("delivery_directory_mismatch")}])
CASES.value("normalized_issues", "stored-report-matches-an-unreadable-record", args=[
    ROOT, host(), {"kind": "codebase_architecture", "metadata": {**DENIED}}, {"qualified_context": {
        **refused_report(UNREADABLE, None)}}])
# The profile is declared only by the normalized record, so the delivery is then not enabled for the report.
CASES.value("normalized_issues", "stored-report-of-a-profile-that-is-not-enabled", args=[
    ROOT, {}, {"id": "src-1"}, {"qualified_context": {"profile": PROFILE, **{k: v for k, v in refused_report("intake_profile_not_enabled").items() if k != "profile"}}}])
CASES.refusal("normalized_issues", "config-is-none", args=[ROOT, None, {"id": "src-1"}, {}], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=("config.get(\"integrations\")", 1), beyond=BEYOND)
CASES.refusal("normalized_issues", "record-is-none", args=[ROOT, {}, None, {}], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=RECORD_META, beyond=BEYOND)
CASES.refusal("normalized_issues", "normalized-is-none", args=[ROOT, host(), arch(), None],
              raises="builtins.AttributeError", message="'NoneType' object has no attribute 'get'", guard='normalized.get("qualified_context")', beyond=BEYOND)
CASES.refusal("normalized_issues", "record-is-a-list-when-the-report-is-built", args=[ROOT, host(), [], {}], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard=RECORD_META, beyond=BEYOND)
AFTER_REPORT = "effectful: reached only with a report whose delivery was read, validated and checked by the installed validator"
CASES.unreached(("return [str(exc)]", 2), "effectful: raised only by the installed validator's check, which follows the read of the delivery")
CASES.unreached('if not report["policy_satisfied"]:', AFTER_REPORT)
CASES.unreached(("return []", 2), AFTER_REPORT)
