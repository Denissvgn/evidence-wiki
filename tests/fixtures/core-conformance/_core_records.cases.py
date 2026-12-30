"""Conformance cases for ``_core_records``: inputs and the intended outcome of each.

The normalized-record checks that need no workspace: splitting a record, its frontmatter,
format version, sections, parse warnings, rendered coverage and structured-view block, its
manifest entry, the usage claims it carries, the execution, market and packet profiles it
declares, and the one entry point that runs them all on a record's text. The checks
return lists of ``Violation`` objects rather than raising, so almost every case is a value
case: capture stores the exact codes, messages, fields, expected and actual texts and
remediations, in order. A refusal case names the class reference and message it expects
and, as ``guard``, the expression or statement of the stem the exception comes from; the
stem lets built-in errors escape for arguments of the wrong type, and those are frozen as
they are. Records are built here from small literal texts and mappings, never read from
disk. The splitting, frontmatter, format, section, warning, coverage and structured-view
vectors were first captured from ``_normalized_contract``, the usage-claim vectors from
``_usage_gate``, which defined this code before it moved here; each keeps its id, and that
stem's ledger retires it there. Comments say why an input was chosen.
"""

import datetime
import json
from decimal import Decimal
from pathlib import Path

from tests._conformance_cases import Cases, new

CASES = Cases("_core_records")

# ----------------------------------------------------------------------------- shared inputs

CODE = "NORMALIZED_CONTRACT_FRONTMATTER_INVALID"
HASH = "sha256:" + "ab" * 32
BOUND = 4300  # the longest integer that converts to text by default
NO_GET = "'{}' object has no attribute 'get'"


def frontmatter(**changes):
    """A frontmatter mapping that passes every check, with ``changes`` applied (``None`` removes a key)."""
    base = {
        "type": "normalized_source",
        "normalized_format": 1,
        "source_id": "data:keepa-b0abc123",
        "source_kind": "structured_data",
        "status": "content_extracted",
        "evidence_usable": True,
        "created": "2026-08-07",
        "updated": "2026-08-07",
        "raw_paths": ["raw/data/keepa-b0abc123.json"],
        "manifest_path": "sources/manifest.jsonl",
        "normalizer": {"name": "autoseller-normalize", "version": "1.4.0"},
        "parse_warnings": [],
    }
    for key, value in changes.items():
        if value is KEY_REMOVED:
            base.pop(key, None)
        else:
            base[key] = value
    return base


KEY_REMOVED = object()

SECTIONS = ("Citation Metadata", "Abstract", "Outline", "Extracted Text", "Figures and Tables", "Links",
            "Raw Source Paths", "Parse Warnings")


def body(*titles, text="x"):
    """A record body with one level-two section per title, each holding ``text``."""
    return "\n# Title\n\n" + "".join(f"## {title}\n\n{text}\n\n" for title in titles)


FULL_BODY = body(*SECTIONS)
WARNING_BODY = (
    "\n## Citation Metadata\n\nc\n\n## Abstract\n\na\n\n## Outline\n\no\n\n## Extracted Text\n\n### Facet\n\nt\n\n"
    "## Figures and Tables\n\nf\n\n## Links\n\nl\n\n## Raw Source Paths\n\nr\n\n## Parse Warnings\n\n"
    "- table 2 was truncated\n- caption missing\n"
)

# ----------------------------------------------------------------------------- constants
for name in ("NORMALIZED_FORMAT_VERSION", "ACCEPTED_NORMALIZED_FORMATS", "LEGACY_NORMALIZED_FORMAT_VERSION", "NATIVE_NORMALIZER_NAMES",
             "RECORD_TYPE", "ALLOWED_STATUSES", "REQUIRED_SECTIONS", "PARSE_WARNINGS_SECTION",
             "FRONTMATTER_MISSING", "FRONTMATTER_INVALID", "FORMAT_VERSION_UNSUPPORTED", "SECTIONS_INVALID",
             "MANIFEST_MISMATCH", "WARNINGS_INCONSISTENT", "RENDERED_COVERAGE_INVALID", "STRUCTURED_VIEW_INVALID",
             "QUALIFIED_PACKET_INVALID", "EXECUTION_EVIDENCE_INVALID", "MARKET_EVIDENCE_INVALID", "USAGE_EVIDENCE_INVALID",
             "HOST_CAPTURE_INVALID", "VIOLATION_CODES", "ADAPTER_EXTRACTION_METHOD", "RENDERED_COVERAGE_KEYS",
             "RENDERED_COVERAGE_SECTION_KEYS", "RENDERED_COVERAGE_RATIO_TOLERANCE", "STRUCTURED_VIEW_KEYS", "STRUCTURED_VIEW_MAX_DEPTH",
             "CONTENT_HASH_RE", "CONTRACT_DOCUMENT", "DEFAULT_REMEDIATION"):
    CASES.constant(name)

# ----------------------------------------------------------------------------- Violation
CASES.value("Violation", "code-and-message", args=["C", "m"])
CASES.value("Violation", "every-field", args=["C", "m", "f", "e", "a", "r"])
CASES.value("Violation", "by-keyword", kwargs={"remediation": "r", "actual": "a", "expected": "e", "field": "f",
                                              "message": "m", "code": "C"})
CASES.value("Violation", "fields-are-not-checked", args=[None, 5, b"x", [1], {"a": 1}, Decimal("1.0")])
CASES.value("Violation", "non-ascii-and-surrogate", args=["é", "日本\r\n", "\ud800", "\t", "\U0001f600", "\x00"])
CASES.value("Violation", "default-remediation-is-the-contract-text", args=["C", "m", None, None, None])
CASES.value("Violation.to_dict", "defaults", receiver=new("C", "m"))
CASES.value("Violation.to_dict", "every-field", receiver=new("C", "m", "f", "e", "a", "r"))
CASES.value("Violation.to_dict", "non-text-fields-are-kept", receiver=new(1, [2], 3.5, b"x", None, {"k": "v"}))
CASES.value("Violation.to_dict", "non-ascii-and-surrogate", receiver=new("é", "日本\r\n", "\ud800", "\t", "\U0001f600", "\x00"))

# ----------------------------------------------------------------------------- split_record
YAML = "type: normalized_source\nsource_id: a\n"
# Each line repeats the one before it ten times: written out, the last holds 100,000 values.
LEVELS = list(zip("abcd", "bcde", strict=True))
GROWN = ("---\ngrown_a: &a [x, x, x, x, x, x, x, x, x, x]\n"
         + "".join(f"grown_{name}: &{name} [{', '.join([f'*{before}'] * 10)}]\n" for before, name in LEVELS) + "---\nbody\n")
MERGED = ("---\ngrown_a: &a {x: 1}\n"
          + "".join(f"grown_{name}: &{name} {{<<: [{', '.join([f'*{before}'] * 10)}]}}\n" for before, name in [*LEVELS, ("e", "f")]) + "---\nbody\n")
for slug, text in (
        # The frontmatter must open on the first line; only the delimiter line is stripped.
        ("empty-text", ""), ("no-frontmatter", "# Title\n\n## Abstract\n"), ("blank-first-line", "\n---\na: 1\n---\nb"),
        ("bom-before-delimiter", "\ufeff---\na: 1\n---\nbody"), ("zero-width-space-before", "\u200b---\na: 1\n---\n"),
        ("four-dashes-open", "----\na: 1\n----\nb"), ("two-dashes-open", "--\na: 1\n--\nb"),
        ("dashes-and-text-open", "--- a\na: 1\n---\nb"), ("yaml-document-start-comment", "--- # c\na: 1\n---\n"),
        ("text-before-delimiter", "x\n---\na: 1\n---\nb"),
        # Trailing and leading whitespace on the delimiter lines is ignored.
        ("space-before-open", "  ---\na: 1\n---\nb"), ("space-after-open", "---  \na: 1\n---\nb"),
        ("tab-after-open", "---\t\na: 1\n---\nb"), ("space-around-close", "---\na: 1\n \t--- \t\nb"),
        ("no-break-space-after-open", "---\u00a0\na: 1\n---\nb"), ("line-separator-after-open", "---\u2028\na: 1\n---\nb"),
        ("form-feed-after-close", "---\na: 1\n---\x0c\nb"), ("vertical-tab-after-open", "---\x0b\na: 1\n---\nb"),
        # LF, CRLF and CR are all line ends; the body comes back with LF only.
        ("lf", "---\na: 1\n---\nx\ny\n"), ("crlf", "---\r\na: 1\r\n---\r\nx\r\ny\r\n"), ("cr", "---\ra: 1\r---\rx\ry\r"),
        ("mixed-line-ends", "---\r\na: 1\r---\nx\r\ny\rz\n"), ("cr-cr-lf", "---\r\r\na: 1\n---\nx\r\r\ny"),
        ("crlf-delimiter-with-spaces", "--- \r\na: 1\r\n--- \r\nb"), ("lone-cr-in-value", "---\na: 'x\ry'\n---\nb"),
        ("crlf-in-quoted-value", "---\r\na: 'x\r\ny'\r\n---\r\nb"), ("trailing-cr-only", "---\na: 1\n---\n\r"),
        ("next-line-character", "---\na: 1\n---\nx\x85y"), ("unicode-line-separator-in-body", "---\na: 1\n---\nx\u2028y"),
        # Closing: the first line that is exactly `---` once stripped.
        ("close-without-final-newline", "---\na: 1\n---"), ("close-with-final-newline", "---\na: 1\n---\n"),
        ("empty-body", "---\na: 1\n---\n\n"), ("body-starts-at-once", "---\na: 1\n---body"),
        ("four-dash-line-is-not-closing", "---\na: 1\n----\n---\nb"), ("rule-in-body", "---\na: 1\n---\nx\n---\ny\n---\n"),
        ("dash-prefixed-value", "---\na: ---x\nb: --- y\n---\nz"), ("rule-in-literal-block", "---\na: |\n  x\n---\n  y\n---\nz"),
        ("second-delimiter-is-first-close", "---\n---\n---\nx"), ("open-only", "---"), ("open-and-lf", "---\n"),
        ("open-and-crlf", "---\r\n"), ("open-and-yaml", "---\na: 1\n"), ("open-and-yaml-no-final-newline", "---\na: 1"),
        ("only-dash-lines-after-open", "---\n----\n--\n"), ("space-only-closing-lookalike", "---\na: 1\n- --\nb"),
        # Frontmatter that parses to nothing is an empty mapping.
        ("empty-mapping-text", "---\n---\nbody"), ("whitespace-only", "---\n \n\t\n---\nbody"),
        ("comment-only", "---\n# nothing here\n---\nbody"), ("null", "---\nnull\n---\nbody"), ("tilde", "---\n~\n---\nbody"),
        ("empty-flow-mapping", "---\n{}\n---\nbody"), ("document-end-marker", "---\n...\n---\nbody"),
        # Mappings, in the shapes a record uses.
        ("typical", f"---\n{YAML}---\n\n## Abstract\n\ntext\n"), ("duplicate-keys-last-wins", "---\na: 1\na: 2\nb: 3\na: 4\n---\n"),
        ("key-order-is-kept", "---\nz: 1\ny: 2\nx: 3\n---\n"), ("date", "---\ncreated: 2026-05-09\nupdated: '2026-05-09'\n---\n"),
        ("timestamp", "---\nat: 2026-05-09T10:11:12Z\nlocal: 2026-05-09 10:11:12\nzoned: 2026-05-09T10:11:12+02:00\n---\n"),
        ("numbers", "---\ni: 007\nf: 1.50\ne: 1e3\nh: 0x1F\no: 0o17\nb: 0b11\nu: 1_000\nbig: 123456789012345678901234567890\n---\n"),
        ("special-floats", "---\nn: .nan\np: .inf\nm: -.inf\nz: -0.0\n---\n"),
        ("booleans-and-null", "---\na: yes\nb: No\nc: on\nd: OFF\ne: true\nf: ~\ng: null\nh:\n---\n"),
        ("quoted-numbers", "---\na: '1'\nb: \"1.0\"\nc: '2026-05-09'\nd: 'true'\n---\n"),
        ("nested", "---\nnormalizer:\n  name: tool\n  version: 3\nraw_paths:\n  - a\n  - b\nempty: []\nflow: {k: [1, 2]}\n---\n"),
        ("multiline-strings", "---\na: |\n  x\n  y\nb: >\n  p\n  q\nc: 'one\n  two'\n---\n"),
        ("non-string-keys", "---\n1: a\n2.5: b\ntrue: c\nnull: d\n---\n"), ("python-tuple-tag", "---\n? !!python/tuple [x, y]\n: e\n---\n"),
        ("space-only-lines", "---\n \n  \n---\nbody"), ("tab-inside-quoted-value", "---\na: \x27x\ty\x27\n---\n"), ("tab-in-comment", "---\na: 1 # c\td\n---\n"),
        ("anchor-and-alias", "---\na: &x [1, 2]\nb: *x\n---\n"), ("merge-key", "---\nbase: &b {p: 1}\nd:\n  <<: *b\n  q: 2\n---\n"),
        ("binary-and-set", "---\nb: !!binary aGk=\ns: !!set {a, b}\n---\n"), ("ordered-pairs", "---\no: !!omap [a: 1, b: 2]\n---\n"),
        ("non-ascii", "---\ntitle: é日本語 \U0001f600\nkéy: ünï\n---\nbödy é\n"),
        ("escaped-lone-surrogate", '---\na: "\\ud800"\nb: "\\x00\\u00e9"\n---\n'), ("tab-in-value", "---\na:\tb\n---\n"),
        ("tab-after-key-indentation", "---\na:\n\t- b\n---\n"), ("yaml-directive-text", "---\na: '%YAML 1.1'\n---\n"),
        ("long-value", "---\na: " + "x" * 1_000 + "\n---\n"), ("many-keys", "---\n" + "".join(f"k{i}: {i}\n" for i in range(200)) + "---\n"),
        ("long-body", "---\na: 1\n---\n" + "line\r\n" * 100),
        # Frontmatter that is valid YAML but not a mapping.
        ("sequence", "---\n- a\n- b\n---\nbody"), ("flow-sequence", "---\n[]\n---\nbody"), ("scalar", "---\nplain text\n---\nbody"),
        ("integer", "---\n0\n---\nbody"), ("true", "---\ntrue\n---\nbody"), ("empty-string", "---\n''\n---\nbody"),
        ("float", "---\n1.5\n---\nbody"), ("quoted-scalar", "---\n\"a: b\"\n---\nbody"), ("date-scalar", "---\n2026-05-09\n---\nbody"),
        ("sequence-of-mappings", "---\n- a: 1\n- b: 2\n---\n"), ("document-separator-twice-in-text", "---\n- a\n---\n- b\n---\nz"),
        # Frontmatter that is not valid YAML: the message carries the parser's own text.
        ("unclosed-flow", "---\na: [\n---\nbody"), ("nested-mapping-on-one-line", "---\na: b: c\n---\nbody"),
        ("unterminated-quote", "---\na: 'x\n---\nbody"), ("missing-key", "---\n: x\n---\nbody"),
        ("bad-indentation", "---\na: 1\n b: 2\n---\nbody"), ("undefined-alias", "---\na: *missing\n---\nbody"),
        ("python-object-tag", "---\na: !!python/object:os.system {}\n---\nbody"), ("unknown-tag", "---\na: !nope 1\n---\nbody"),
        ("unhashable-key", "---\n? [a]\n: b\n---\nbody"), ("nul-character", "---\na: \x00\n---\nbody"),
        ("lone-surrogate-in-body", "---\na: 1\n---\nbody \ud800"), ("control-character", "---\na: \x01\n---\nbody"),
        ("directive-without-document", "---\n%YAML 1.1\na: 1\n---\nbody"), ("tab-indented-mapping", "---\n\ta: 1\n---\nbody"),
        ("block-mapping-in-flow", "---\n{a: 1\n---\nbody"), ("duplicate-anchor-then-bad", "---\na: &x 1\nb: &x 2\nc: [\n---\n"),
        ("invalid-after-long-valid-prefix", "---\n" + "k: v\n" * 100 + "bad: [\n---\nbody"),
        ("invalid-body-is-returned", "---\na: [\n---\nx\r\ny\rz"), ("non-ascii-in-error-line", "---\nkéy: [é\n---\nbody"),
        ("multiple-lines-in-error-mark", "---\na: 'x\ny\nz\n---\nbody"), ("tab-and-lone-colon", "---\n\t:\n---\n"),
        # What a loader raises besides its own errors is reported the same way.
        ("impossible-date", "---\na: 2026-02-31\n---\nbody"), ("integer-past-the-digit-limit", "---\na: " + "9" * 4_301 + "\n---\nbody"),
        ("base-60-float-too-large", "---\na: " + "1:" * 200 + "1.5\n---\nbody"), ("tag-its-value-does-not-fit", "---\na: !!bool maybe\n---\nbody"),
        # Aliases that grow out of proportion to the text are refused before the value is built.
        ("nested-aliases-past-the-limit", GROWN), ("nested-merge-keys-past-the-limit", MERGED), ("aliases-below-the-limit", "---\n" + "\n".join(GROWN.split("\n")[1:3]) + "\n---\nbody"),
        ("growing-text-after-the-frontmatter-is-body", "---\na: 1\n" + GROWN), ("merge-of-the-mapping-itself", "---\na: &x {<<: *x}\n---\nbody")):
    CASES.value("split_record", slug, args=[text])
for slug, text, message in (("none", None, "'NoneType' object has no attribute 'replace'"),
                            ("int", 5, "'int' object has no attribute 'replace'"),
                            ("list", ["---"], "'list' object has no attribute 'replace'"),
                            ("bytes", b"---\na: 1\n---\n", "a bytes-like object is required, not 'str'")):
    CASES.refusal("split_record", f"not-text-{slug}", args=[text],
                  raises="builtins.TypeError" if slug == "bytes" else "builtins.AttributeError", message=message,
                  guard='text.replace("\\r\\n", "\\n")')

# ----------------------------------------------------------------------------- effective_format_version
for slug, front in (("absent", {}), ("one", {"normalized_format": 1}), ("zero", {"normalized_format": 0}),
                    ("two", {"normalized_format": 2}), ("negative", {"normalized_format": -1}),
                    ("large", {"normalized_format": 10**30}), ("true", {"normalized_format": True}),
                    ("false", {"normalized_format": False}), ("float", {"normalized_format": 1.0}),
                    ("float-fraction", {"normalized_format": 1.5}), ("text", {"normalized_format": "1"}),
                    ("empty-text", {"normalized_format": ""}), ("none", {"normalized_format": None}),
                    ("list", {"normalized_format": [1]}), ("mapping", {"normalized_format": {"v": 1}}),
                    ("decimal", {"normalized_format": Decimal("1")}), ("bytes", {"normalized_format": b"1"}),
                    ("other-keys-are-ignored", {"normalizer": {"name": "manual"}, "type": "x"}),
                    ("similar-key", {"Normalized_Format": 1}), ("padded-key", {" normalized_format": 1}),
                    ("empty-list-is-not-a-mapping", []), ("empty-text-is-not-a-mapping", ""), ("empty-tuple", ())):
    CASES.value("effective_format_version", slug, args=[front])
for slug, front, kind in (("none", None, "NoneType"), ("int", 5, "int"), ("float", 1.5, "float"), ("bool", True, "bool")):
    CASES.refusal("effective_format_version", f"not-iterable-{slug}", args=[front], raises="builtins.TypeError",
                  message=f"argument of type '{kind}' is not a container or iterable", guard=('"normalized_format" not in frontmatter', 1))
for slug, front, kind in (("list", ["normalized_format"], "list"), ("text", "normalized_format", "str"),
                          ("tuple", ("normalized_format",), "tuple"), ("set", {"normalized_format"}, "set")):
    CASES.refusal("effective_format_version", f"has-no-get-{slug}", args=[front], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=('frontmatter.get("normalized_format")', 1))

# ----------------------------------------------------------------------------- normalizer_name
for slug, front in (("plain", {"normalizer": {"name": "tool"}}), ("stripped", {"normalizer": {"name": "  tool \t\r\n"}}),
                    ("no-break-space-is-stripped", {"normalizer": {"name": "\u00a0tool\u00a0"}}),
                    ("inner-space-is-kept", {"normalizer": {"name": "my tool"}}), ("native", {"normalizer": {"name": "manual"}}),
                    ("non-ascii", {"normalizer": {"name": "é日本"}}), ("surrogate", {"normalizer": {"name": "\ud800"}}),
                    ("version-is-ignored", {"normalizer": {"name": "t", "version": 3}}),
                    ("empty-name", {"normalizer": {"name": ""}}), ("blank-name", {"normalizer": {"name": " \t\r\n"}}),
                    ("no-break-space-name", {"normalizer": {"name": "\u00a0"}}), ("zero-width-space-name", {"normalizer": {"name": "\u200b"}}),
                    ("int-name", {"normalizer": {"name": 5}}), ("none-name", {"normalizer": {"name": None}}),
                    ("bytes-name", {"normalizer": {"name": b"tool"}}), ("list-name", {"normalizer": {"name": ["tool"]}}),
                    ("no-name", {"normalizer": {"version": 1}}), ("empty-normalizer", {"normalizer": {}}),
                    ("normalizer-text", {"normalizer": "tool"}), ("normalizer-list", {"normalizer": [{"name": "t"}]}),
                    ("normalizer-none", {"normalizer": None}), ("normalizer-int", {"normalizer": 5}), ("no-normalizer", {}),
                    ("empty-key-name", {"normalizer": {"": "tool"}}), ("upper-key", {"Normalizer": {"name": "t"}})):
    CASES.value("normalizer_name", slug, args=[front])
for slug, front, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "normalizer", "str"), ("int", 5, "int")):
    CASES.refusal("normalizer_name", f"has-no-get-{slug}", args=[front], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=('frontmatter.get("normalizer")', 1))

# ----------------------------------------------------------------------------- is_native_record
for slug, name in (("package-normalizer", "normalize_sources.py"), ("manual", "manual"), ("manual-stripped", " manual\n"),
                   ("manual-upper", "Manual"), ("package-normalizer-upper", "Normalize_Sources.py"), ("foreign", "autoseller-normalize"),
                   ("script-path", "scripts/normalize_sources.py"), ("empty", ""), ("blank", "  "), ("non-ascii", "mánual"),
                   ("surrogate", "\ud800"), ("int", 5), ("none", None), ("list", ["manual"]), ("bytes", b"manual")):
    CASES.value("is_native_record", f"name-{slug}", args=[{"normalizer": {"name": name}}])
for slug, front in (("no-normalizer", {}), ("normalizer-text", {"normalizer": "manual"}), ("normalizer-list", {"normalizer": ["manual"]}),
                    ("normalizer-none", {"normalizer": None}), ("no-name", {"normalizer": {"version": 1}}),
                    ("other-fields", {"source_id": "manual", "normalizer": {"name": "manual", "version": 1}})):
    CASES.value("is_native_record", slug, args=[front])
for slug, front, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "manual", "str")):
    CASES.refusal("is_native_record", f"has-no-get-{slug}", args=[front], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=('frontmatter.get("normalizer")', 1))

# ----------------------------------------------------------------------------- check_frontmatter
REMOVED = KEY_REMOVED
CASES.value("check_frontmatter", "valid", args=[frontmatter()])
CASES.value("check_frontmatter", "valid-with-every-optional-key", args=[frontmatter(
    evidence_usable=False, unusable_evidence_reasons=["x"], raw_fingerprint="sha256:abc", rendered_coverage={"x": 1},
    structured_view={"path": 1}, extraction_method="adapter", **{"x-experiment": [1]})])
CASES.value("check_frontmatter", "valid-native", args=[frontmatter(normalizer={"name": "normalize_sources.py", "version": 4})])
CASES.value("check_frontmatter", "empty-mapping", args=[{}])
CASES.value("check_frontmatter", "violations-keep-the-field-order", args=[{
    "normalizer": 5, "parse_warnings": "x", "raw_paths": 3, "updated": None, "created": 5, "evidence_usable": "yes",
    "status": "done", "manifest_path": 1, "source_kind": 2, "source_id": 3, "type": 4}])
for status in ("stubbed", "content_extracted", "partial", "failed"):
    CASES.value("check_frontmatter", f"status-{status.replace('_', '-')}", args=[frontmatter(status=status)])
for slug, value in (("none", None), ("absent", REMOVED), ("other-word", "done"), ("empty", ""), ("upper", "Stubbed"),
                    ("padded", " stubbed"), ("trailing-lf", "failed\n"), ("int", 5), ("true", True), ("float", 1.5),
                    ("bytes", b"failed"), ("non-ascii", "é"), ("surrogate", "\ud800"), ("hyphenated", "content-extracted"),
                    ("set-of-a-valid-status", {"failed"}), ("empty-set", set()), ("frozenset", frozenset({"failed"}))):
    CASES.value("check_frontmatter", f"status-invalid-{slug}", args=[frontmatter(status=value)])
for slug, value, kind in (("list", ["failed"], "list"), ("dict", {"a": 1}, "dict")):
    CASES.refusal("check_frontmatter", f"status-unhashable-{slug}", args=[frontmatter(status=value)],
                  raises="builtins.TypeError", message=f"cannot use '{kind}' as a set element (unhashable type: '{kind}')",
                  guard="status not in ALLOWED_STATUSES")
for slug, value in (("matches", "normalized_source"), ("none", None), ("absent", REMOVED), ("other", "article"),
                    ("upper", "NORMALIZED_SOURCE"), ("camel", "Normalized_Source"), ("padded", " normalized_source"),
                    ("trailing-lf", "normalized_source\n"), ("hyphenated", "normalized-source"), ("empty", ""), ("int", 5),
                    ("false", False), ("list", ["normalized_source"]), ("mapping", {"a": 1}), ("non-ascii", "normalizéd"),
                    ("surrogate", "\ud800"), ("crlf", "a\r\nb"), ("long", "n" * 500)):
    CASES.value("check_frontmatter", f"type-{slug}", args=[frontmatter(type=value)])
for name in ("source_id", "source_kind", "manifest_path"):
    for slug, value in (("absent", REMOVED), ("none", None), ("empty", ""), ("space", " "), ("whitespace", " \t\r\n"),
                        ("no-break-space", " "), ("line-separator", " "), ("int", 5), ("zero", 0), ("true", True),
                        ("false", False), ("float", 1.5), ("list", ["a"]), ("empty-list", []), ("mapping", {"a": 1}),
                        ("bytes", b"a"), ("decimal", Decimal("1.0")), ("non-ascii-is-valid", "é日本"),
                        ("zero-width-space-is-valid", "​"), ("padded-is-valid", "  a\n"), ("surrogate-is-valid", "\ud800"),
                        ("crlf-is-valid", "a\r\nb"), ("long-is-valid", "a" * 500)):
        if (name, slug) == ("source_id", "padded-is-valid"):
            continue  # a padded source id is refused; its vector is withdrawn in _normalized_contract's ledger
        CASES.value("check_frontmatter", f"{name.replace('_', '-')}-{slug}", args=[frontmatter(**{name: value})])
# A source id is matched to its manifest entry exactly, so one with surrounding whitespace is refused; whitespace inside
# it, and a character str.strip keeps, are not padding. A blank id is refused as empty, not as padded.
for slug, value in (("padded-is-refused", "  a\n"), ("leading-space-is-refused", " a"), ("trailing-space-is-refused", "a "),
                    ("trailing-lf-is-refused", "a\n"), ("trailing-crlf-is-refused", "a\r\n"), ("leading-tab-is-refused", "\ta"),
                    ("no-break-space-padding-is-refused", "\u00a0a"), ("line-separator-padding-is-refused", "a\u2028"),
                    ("ideographic-space-padding-is-refused", "\u3000a"), ("inner-space-is-valid", "a b"),
                    ("zero-width-space-padding-is-valid", "\u200ba\u200b"), ("padded-manual-id-is-refused", " manual:notes"),
                    ("padded-long-id-is-refused", "a" * 500 + " ")):
    CASES.value("check_frontmatter", f"source-id-{slug}", args=[frontmatter(source_id=value)])
CASES.value("check_frontmatter", "padded-source-id-keeps-the-field-order", args=[frontmatter(source_id=" a", status="done", type="x")])
for name in ("created", "updated"):
    for slug, value in (("date", datetime.date(2026, 5, 9)), ("datetime", datetime.datetime(2026, 5, 9, 10, 11, 12)),
                        ("aware-datetime", datetime.datetime(2026, 5, 9, 10, 11, 12, tzinfo=datetime.timezone.utc)),
                        ("text", "2026-05-09"), ("padded-text", " 2026-05-09 "), ("not-a-date-is-valid", "yesterday"),
                        ("non-ascii-is-valid", "é"), ("surrogate-is-valid", "\ud800"),
                        ("absent", REMOVED), ("none", None), ("empty", ""), ("space", " "), ("whitespace", "\t\r\n"),
                        ("no-break-space", " "), ("int", 20260509), ("zero", 0), ("float", 1.5), ("true", True),
                        ("list", ["2026-05-09"]), ("mapping", {"y": 2026}), ("bytes", b"2026-05-09"),
                        ("decimal", Decimal("20260509")), ("tuple", (2026, 5, 9))):
        CASES.value("check_frontmatter", f"{name.replace('_', '-')}-{slug}", args=[frontmatter(**{name: value})])
CASES.value("check_frontmatter", "created-and-updated-both-bad", args=[frontmatter(created=None, updated=5)])
CASES.value("check_frontmatter", "evidence-usable-true", args=[frontmatter(evidence_usable=True)])
CASES.value("check_frontmatter", "evidence-usable-false", args=[frontmatter(evidence_usable=False)])
for slug, value in (("absent", REMOVED), ("none", None), ("one", 1), ("zero", 0), ("text-true", "true"), ("text-false", "false"),
                    ("text-yes", "yes"), ("empty-text", ""), ("empty-list", []), ("list-true", [True]), ("float", 1.0),
                    ("bytes", b"true"), ("mapping", {})):
    CASES.value("check_frontmatter", f"evidence-usable-invalid-{slug}", args=[frontmatter(evidence_usable=value)])
for name in ("raw_paths", "parse_warnings"):
    for slug, value in (("empty", []), ("one", ["a"]), ("empty-strings-are-strings", ["", " "]), ("non-ascii", ["é", "日本"]),
                        ("surrogate", ["\ud800"]), ("crlf", ["a\r\nb"]), ("duplicates", ["a", "a"]), ("many", ["p"] * 1000),
                        ("absent", REMOVED), ("none", None), ("text", "a"), ("empty-text", ""), ("tuple", ("a",)),
                        ("empty-tuple", ()), ("set", {"a"}), ("mapping", {"a": "b"}), ("int", 5), ("true", True),
                        ("bytes", b"a"), ("int-item", [1]), ("none-item", ["a", None]), ("nested-list-item", [["a"]]),
                        ("bytes-item", [b"a"]), ("mapping-item", [{"a": "b"}]), ("bool-item", ["a", False]),
                        ("late-bad-item", ["a"] * 500 + [0]), ("surrogate-text-repr", "\ud800é")):
        CASES.value("check_frontmatter", f"{name.replace('_', '-')}-{slug}", args=[frontmatter(**{name: value})])
CASES.value("check_frontmatter", "raw-paths-and-warnings-both-bad", args=[frontmatter(raw_paths=None, parse_warnings=[1])])
for slug, value in (("absent", REMOVED), ("none", None), ("text", "tool"), ("list", [{"name": "t", "version": 1}]),
                    ("int", 5), ("true", True), ("empty-text", ""), ("bytes", b"x")):
    CASES.value("check_frontmatter", f"normalizer-not-a-mapping-{slug}", args=[frontmatter(normalizer=value)])
for slug, value in (("name-and-version-absent", {}), ("version-absent", {"name": "t"}), ("name-absent", {"version": 1}),
                    ("extra-keys-are-ignored", {"name": "t", "version": 1, "build": "x"})):
    CASES.value("check_frontmatter", f"normalizer-{slug}", args=[frontmatter(normalizer=value)])
for slug, value in (("plain", "t"), ("padded", "  t "), ("non-ascii", "é日本"), ("surrogate", "\ud800"), ("manual", "manual"),
                    ("empty", ""), ("space", " "), ("whitespace", "\t\r\n"), ("no-break-space", " "), ("none", None),
                    ("int", 5), ("true", True), ("list", ["t"]), ("bytes", b"t"), ("mapping", {"a": 1})):
    CASES.value("check_frontmatter", f"normalizer-name-{slug}", args=[frontmatter(normalizer={"name": value, "version": 1})])
for slug, value in (("int", 3), ("zero", 0), ("negative", -1), ("huge", 10**30), ("text", "1.4.0"), ("padded-text", " 2 "),
                    ("non-ascii", "é"), ("surrogate", "\ud800"), ("numeric-text", "3"),
                    ("empty", ""), ("space", " "), ("whitespace", "\t\r\n"), ("no-break-space", " "), ("none", None),
                    ("true", True), ("false", False), ("float", 1.4), ("float-whole", 3.0), ("list", [1]), ("bytes", b"1"),
                    ("mapping", {"a": 1}), ("decimal", Decimal("1")), ("tuple", (1,))):
    CASES.value("check_frontmatter", f"normalizer-version-{slug}", args=[frontmatter(normalizer={"name": "t", "version": value})])
HTML = {"source_kind": "html", "extraction_method": "html_text", "normalizer": {"name": "normalize_sources.py", "version": 1}}
CASES.value("check_frontmatter", "html-current-revision", args=[frontmatter(**HTML, html_usability_version=2)])
CASES.value("check_frontmatter", "html-older-revision", args=[frontmatter(**HTML, html_usability_version=1)])
CASES.value("check_frontmatter", "html-newer-revision", args=[frontmatter(**HTML, html_usability_version=3)])
CASES.value("check_frontmatter", "html-huge-revision", args=[frontmatter(**HTML, html_usability_version=10**30)])
CASES.value("check_frontmatter", "html-without-revision", args=[frontmatter(**HTML)])
for slug, value in (("zero", 0), ("negative", -1), ("true", True), ("false", False), ("text", "2"), ("float", 2.0),
                    ("none", None), ("list", [2]), ("empty-text", ""), ("mapping", {"v": 2}), ("surrogate", "\ud800"),
                    ("bytes", b"2")):
    CASES.value("check_frontmatter", f"html-revision-invalid-{slug}", args=[frontmatter(**HTML, html_usability_version=value)])
CASES.value("check_frontmatter", "html-manual-normalizer-bad-revision", args=[frontmatter(
    source_kind="html", extraction_method="html_text", normalizer={"name": "manual", "version": 1}, html_usability_version=0)])
CASES.value("check_frontmatter", "html-manual-normalizer-without-revision", args=[frontmatter(
    source_kind="html", extraction_method="html_text", normalizer={"name": "manual", "version": 1})])
CASES.value("check_frontmatter", "html-foreign-normalizer-bad-revision", args=[frontmatter(
    source_kind="html", extraction_method="html_text", html_usability_version=0)])
CASES.value("check_frontmatter", "html-not-html-bad-revision", args=[frontmatter(html_usability_version=0)])
CASES.value("check_frontmatter", "html-other-kind-native-bad-revision", args=[frontmatter(
    source_kind="pdf", normalizer={"name": "normalize_sources.py", "version": 1}, html_usability_version="x")])
CASES.value("check_frontmatter", "html-method-only-bad-revision", args=[frontmatter(
    source_kind="pdf", extraction_method="html_text", normalizer={"name": "normalize_sources.py", "version": 1},
    html_usability_version=0)])
CASES.value("check_frontmatter", "html-without-normalizer-bad-revision", args=[frontmatter(
    source_kind="html", normalizer=REMOVED, html_usability_version=0)])
CASES.value("check_frontmatter", "html-wrong-method-bad-revision", args=[frontmatter(
    source_kind="html", extraction_method="pdf_text", normalizer={"name": "normalize_sources.py", "version": 1},
    html_usability_version=0)])
CASES.value("check_frontmatter", "html-without-method-bad-revision", args=[frontmatter(
    source_kind="html", normalizer={"name": "normalize_sources.py", "version": 1}, html_usability_version=0)])
CASES.value("check_frontmatter", "html-with-every-other-violation", args=[{
    "source_kind": "html", "html_usability_version": -1, "normalizer": {"name": "manual"}}])
for slug, front, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "type", "str"), ("int", 5, "int"),
                          ("tuple", (), "tuple")):
    CASES.refusal("check_frontmatter", f"has-no-get-{slug}", args=[front], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard='frontmatter.get("type")',
                  backstop=[('frontmatter.get(name)', 1), ('frontmatter.get("source_id")', 1), ('frontmatter.get("status")', 1), ('frontmatter.get("evidence_usable")', 1), ('frontmatter.get(name)', 2), ('frontmatter.get(name)', 3), ('frontmatter.get(name)', 4), ('frontmatter.get("normalizer")', 2), 'evaluate_html_usability(frontmatter)'])

# ----------------------------------------------------------------------------- check_format_version
NATIVE = {"name": "normalize_sources.py", "version": 1}
MANUAL = {"name": "manual", "version": 1}
FOREIGN = {"name": "autoseller-normalize", "version": "1.4.0"}
for slug, front in (
        ("accepted", {"normalized_format": 1}), ("accepted-foreign", {"normalized_format": 1, "normalizer": FOREIGN}),
        ("accepted-native", {"normalized_format": 1, "normalizer": NATIVE}),
        # An absent field reads as the legacy version, which only the package's own tools may claim.
        ("absent-native", {"normalizer": NATIVE}), ("absent-manual", {"normalizer": MANUAL}),
        ("absent-native-padded-name", {"normalizer": {"name": "  manual \n"}}),
        ("absent-foreign", {"normalizer": FOREIGN}), ("absent-no-normalizer", {}), ("absent-normalizer-text", {"normalizer": "manual"}),
        ("absent-normalizer-none", {"normalizer": None}), ("absent-nameless-normalizer", {"normalizer": {"version": 1}}),
        ("absent-blank-name", {"normalizer": {"name": " "}}), ("absent-name-case", {"normalizer": {"name": "Manual"}}),
        ("legacy-native", {"normalized_format": 0, "normalizer": NATIVE}), ("legacy-manual", {"normalized_format": 0, "normalizer": MANUAL}),
        ("legacy-foreign", {"normalized_format": 0, "normalizer": FOREIGN}), ("legacy-no-normalizer", {"normalized_format": 0}),
        ("future", {"normalized_format": 2}), ("future-native", {"normalized_format": 2, "normalizer": NATIVE}),
        ("negative", {"normalized_format": -1, "normalizer": NATIVE}), ("huge", {"normalized_format": 10**30}),
        ("true", {"normalized_format": True, "normalizer": NATIVE}), ("false", {"normalized_format": False, "normalizer": NATIVE}),
        ("text-one", {"normalized_format": "1", "normalizer": NATIVE}), ("float-one", {"normalized_format": 1.0}),
        ("float", {"normalized_format": 0.5, "normalizer": MANUAL}), ("none", {"normalized_format": None, "normalizer": NATIVE}),
        ("none-foreign", {"normalized_format": None}), ("list", {"normalized_format": [1]}), ("mapping", {"normalized_format": {}}),
        ("empty-text", {"normalized_format": ""}), ("surrogate-text", {"normalized_format": "\ud800"}),
        ("non-ascii-text", {"normalized_format": "é"}), ("bytes", {"normalized_format": b"1"}),
        ("decimal", {"normalized_format": Decimal("1")})):
    CASES.value("check_format_version", slug, args=[front])
for slug, front, kind in (("none", None, "NoneType"), ("int", 5, "int")):
    CASES.refusal("check_format_version", f"not-iterable-{slug}", args=[front], raises="builtins.TypeError",
                  message=f"argument of type '{kind}' is not a container or iterable",
                  guard=('"normalized_format" not in frontmatter', 1))
for slug, front, kind in (("list", ["normalized_format"], "list"), ("text", "normalized_format", "str")):
    CASES.refusal("check_format_version", f"has-no-get-{slug}", args=[front], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=('frontmatter.get("normalized_format")', 1),
                  backstop=('frontmatter.get("normalized_format")', 2))
for slug, front, kind in (("empty-list", [], "list"), ("empty-text", "", "str"), ("empty-tuple", (), "tuple")):
    CASES.refusal("check_format_version", f"legacy-needs-a-mapping-{slug}", args=[front], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=('frontmatter.get("normalizer")', 1))

# ----------------------------------------------------------------------------- section_order
for slug, text in (
        ("empty", ""), ("no-headings", "just text\n"), ("one", "## A\n"), ("two", "## A\n\n## B\n"), ("no-final-newline", "## A"),
        ("level-one-is-not-a-section", "# A\n## B\n"), ("level-three-is-not-a-section", "### A\n## B\n####### C\n"),
        ("level-three-after-two", "## A\n### Sub\n"), ("no-space-after-hashes", "##A\n## B\n"), ("space-only-title", "## \n"),
        ("two-spaces-title", "##  \n"), ("tab-after-hashes", "##\tA\n"), ("many-spaces-after-hashes", "##    A\n"),
        ("title-is-stripped", "## A \t \n"), ("title-keeps-inner-space", "## A   B\n"), ("indented-heading", " ## A\n"),
        ("heading-inside-line", "x ## A\n"), ("trailing-hashes-are-kept", "## A ##\n"), ("duplicates-are-kept", "## A\n## A\n"),
        ("case-is-kept", "## aBc\n## ABC\n"), ("crlf", "## A\r\n\r\n## B\r\n"), ("cr-only", "## A\r## B\r"),
        ("cr-before-end-of-line", "## A\r\ntext\r\n"), ("lf-and-cr", "text\r## A\n## B\r\n"),
        ("non-ascii", "## Résumé\n## 日本語\n"), ("no-break-space-title", "## A\n##  B \n"),
        ("no-break-space-only", "##  \n"), ("zero-width-space", "## ​A\n"), ("surrogate", "## \ud800\n"),
        ("astral", "## \U0001f600\n"), ("line-separator-in-title", "## A B\n"), ("next-line-in-title", "## A\x85B\n"),
        ("form-feed", "## A\x0c\n## B\n"), ("tab-inside", "## A\tB\n"), ("hash-in-title", "## A # B\n"),
        ("code-fence-is-not-special", "```\n## A\n```\n"), ("many", "".join(f"## S{i}\n" for i in range(100))),
        ("long-title", "## " + "t" * 1_000 + "\n"),
        ("many-blanks-before-the-title", "##" + " \t" * 200 + "A\n"), ("many-blanks-after-the-title", "## A" + " \t" * 200 + "\n## B\n"),
        ("many-blanks-inside-the-title", "## A" + " \t" * 200 + "B" + " " * 300 + "\n"), ("many-short-runs-inside-the-title", "##" + " a" * 200 + "\n"),
        ("only-many-blanks", "##" + " \t" * 200 + "\n## A\n"), ("one-blank-then-nothing", "## \n## A\n"), ("title-on-the-next-line", "##\n A\n"),
        ("many-blanks-then-a-carriage-return", "## A" + " " * 300 + "\r\n"), ("record-body", FULL_BODY)):
    CASES.value("section_order", slug, args=[text])
CASES.refusal("section_order", "none", args=[None], raises="builtins.TypeError",
              message="expected string or bytes-like object, got 'NoneType'", guard=("_SECTION_HEADING_RE.finditer(body)", 1))
CASES.refusal("section_order", "bytes", args=[b"## A"], raises="builtins.TypeError",
              message="cannot use a string pattern on a bytes-like object", guard=("_SECTION_HEADING_RE.finditer(body)", 1))
CASES.refusal("section_order", "list", args=[["## A"]], raises="builtins.TypeError",
              message="expected string or bytes-like object, got 'list'", guard=("_SECTION_HEADING_RE.finditer(body)", 1))

# ----------------------------------------------------------------------------- section_body
DOC = "preface\n## One\nfirst\n## Two\nsecond\n### Deep\nstill two\n## one\nagain\n## Last\nend"
for slug, text, heading in (
        ("first-section", DOC, "One"), ("middle-section", DOC, "Two"), ("last-section-runs-to-the-end", DOC, "Last"),
        ("first-match-wins", DOC, "one"), ("case-is-ignored", DOC, "tWo"), ("heading-is-normalized", DOC, "  T\tw  o "),
        ("deeper-heading-stays-inside", DOC, "Deep"), ("missing", DOC, "Three"), ("empty-heading-is-missing", DOC, ""),
        ("empty-text", "", "One"), ("no-headings", "text", "One"), ("only-heading", "## One", "One"),
        ("only-heading-and-newline", "## One\n", "One"), ("adjacent-sections", "## A\n## B\nx\n", "A"),
        ("section-keeps-its-line-ends", "## A\r\nx\r\n## B\r\n", "A"), ("cr-only-text", "## A\rx\r## B\r", "A"),
        ("heading-with-crlf-matches", "## A\r\nx\r\n", "A"), ("casefold-sharp-s", "## Straße\nx\n", "STRASSE"),
        ("casefold-sharp-s-reverse", "## STRASSE\nx\n", "straße"), ("casefold-final-sigma", "## ΟΔΟΣ\nx\n", "οδοσ"),
        ("dotted-capital-i", "## İ\nx\n", "i̇"), ("turkish-i-is-not-special", "## I\nx\n", "ı"),
        ("no-break-space-is-whitespace", "## A B\nx\n", "A B"), ("many-whitespace-kinds", "## A \t　B\nx\n", "a b"),
        ("zero-width-space-is-not", "## A​B\nx\n", "AB"), ("non-ascii", "## Résumé\nx\n", "RÉSUMÉ"),
        ("surrogate", "## \ud800\nx\n", "\ud800"), ("target-with-newline", "## A\nx\n", "A\nB"),
        ("level-one-is-not-a-section", "# A\nx\n## B\ny\n", "A"), ("level-three-is-not-a-section", "### A\nx\n", "A"),
        ("record-parse-warnings", WARNING_BODY, "Parse Warnings"), ("record-extracted-text", WARNING_BODY, "Extracted Text"),
        ("many-blanks-around-the-title", "##" + " " * 300 + "A" + "\t" * 300 + "\nx\n## B\n", "A"),
        ("blank-heading-is-an-empty-title", "##  \nx\n## B\n", ""), ("ends-at-a-blank-heading", "## A\nx\n##  \ny\n", "A"),
        ("long-section", "## A\n" + "line\n" * 200 + "## B\n", "A")):
    CASES.value("section_body", slug, args=[text, heading])
CASES.refusal("section_body", "text-is-none", args=[None, "A"], raises="builtins.TypeError",
              message="expected string or bytes-like object, got 'NoneType'", guard="list(_SECTION_HEADING_RE.finditer(body))")
CASES.refusal("section_body", "heading-is-none", args=["## A\n", None], raises="builtins.TypeError",
              message="expected string or bytes-like object, got 'NoneType'", guard='re.sub(r"\\s+", " ", title)')
CASES.refusal("section_body", "heading-is-bytes", args=["## A\n", b"A"], raises="builtins.TypeError",
              message="cannot use a string pattern on a bytes-like object", guard='re.sub(r"\\s+", " ", title)')
CASES.refusal("section_body", "heading-is-int", args=["", 5], raises="builtins.TypeError",
              message="expected string or bytes-like object, got 'int'", guard='re.sub(r"\\s+", " ", title)')

# ----------------------------------------------------------------------------- check_sections
GOOD_ORDER = list(SECTIONS)


def reorder(*indexes):
    return body(*[SECTIONS[index] for index in indexes])


CASES.value("check_sections", "all-sections", args=[FULL_BODY])
CASES.value("check_sections", "no-body", args=[""])
CASES.value("check_sections", "no-headings", args=["just text\n"])
CASES.value("check_sections", "only-level-three-headings", args=["\n".join(f"### {title}\n" for title in SECTIONS)])
CASES.value("check_sections", "level-one-headings-do-not-count", args=["\n".join(f"# {title}\n" for title in SECTIONS)])
for slug, titles in (
        ("case-and-spacing-are-ignored", ("CITATION   metadata", "abstract", "OUTLINE", "extracted\ttext", "Figures  AND Tables",
                                          "links", "raw source PATHS", "parse   warnings")),
        ("no-break-space-is-whitespace", ("Citation Metadata", *SECTIONS[1:])),
        ("trailing-whitespace", tuple(title + " \t" for title in SECTIONS)),
        ("unknown-sections-between", (SECTIONS[0], "Notes", SECTIONS[1], SECTIONS[2], "Appendix", *SECTIONS[3:])),
        ("unknown-section-first", ("Preface", *SECTIONS)), ("unknown-section-last", (*SECTIONS, "Appendix")),
        ("extracted-text-repeats-a-name", (*SECTIONS[:4], "Links", *SECTIONS[4:])),
        ("duplicate-first-section", (SECTIONS[0], SECTIONS[0], *SECTIONS[1:])),
        ("duplicate-last-section", (*SECTIONS, SECTIONS[-1])),
        ("every-section-twice", (*SECTIONS, *SECTIONS)), ("earlier-heading-repeats-at-the-end", (*SECTIONS, "Abstract")),
        ):
    CASES.value("check_sections", slug, args=[body(*titles)])
# Missing sections are reported alone, in the documented order, whatever else is wrong.
for index, title in enumerate(SECTIONS):
    CASES.value("check_sections", f"missing-{title.lower().replace(' ', '-')}",
                args=[body(*SECTIONS[:index], *SECTIONS[index + 1:])])
CASES.value("check_sections", "missing-two", args=[body(*SECTIONS[:2], *SECTIONS[3:5], *SECTIONS[6:])])
CASES.value("check_sections", "missing-all-but-one", args=[body("Links")])
CASES.value("check_sections", "missing-all-with-unknown-headings", args=[body("Preface", "Appendix")])
CASES.value("check_sections", "missing-and-out-of-order", args=[body(*reversed(SECTIONS[1:]))])
CASES.value("check_sections", "missing-lists-the-written-titles-as-written", args=[body("Abstract  ", "LINKS", "Raw   Source Paths")])
CASES.value("check_sections", "missing-with-crlf", args=[FULL_BODY.replace("\n", "\r\n").replace("Links", "Lynx")])
CASES.value("check_sections", "missing-non-ascii-titles", args=[body("Résumé", "日本語", "\ud800")])
CASES.value("check_sections", "heading-names-with-trailing-text-are-other-sections", args=[body(*(title + " (draft)" for title in SECTIONS))])
# Present but out of order: the message names the first section the greedy match could not place.
for slug, indexes in (("first-two-swapped", (1, 0, 2, 3, 4, 5, 6, 7)), ("last-two-swapped", (0, 1, 2, 3, 4, 5, 7, 6)),
                      ("last-first", (7, 0, 1, 2, 3, 4, 5, 6)), ("first-last", (1, 2, 3, 4, 5, 6, 7, 0)),
                      ("reversed", tuple(reversed(range(8)))), ("middle-swapped", (0, 1, 2, 4, 3, 5, 6, 7)),
                      ("links-before-figures", (0, 1, 2, 3, 5, 4, 6, 7)), ("raw-paths-before-links", (0, 1, 2, 3, 4, 6, 5, 7))):
    CASES.value("check_sections", f"out-of-order-{slug}", args=[reorder(*indexes)])
CASES.value("check_sections", "out-of-order-with-unknown-sections", args=[body("Notes", *SECTIONS[1:], "Citation Metadata", "Appendix")])
CASES.value("check_sections", "out-of-order-written-titles", args=[body("PARSE  WARNINGS", *SECTIONS[:-1])])
CASES.value("check_sections", "out-of-order-with-lf-crlf", args=[reorder(1, 0, 2, 3, 4, 5, 6, 7).replace("\n", "\r\n")])
CASES.value("check_sections", "out-of-order-non-ascii", args=[body("é", "Parse Warnings", *SECTIONS[:-1], "日本語")])
CASES.value("check_sections", "long-body", args=[FULL_BODY + "filler\n" * 500])
CASES.refusal("check_sections", "none", args=[None], raises="builtins.TypeError",
              message="expected string or bytes-like object, got 'NoneType'", guard=("_SECTION_HEADING_RE.finditer(body)", 1))
CASES.refusal("check_sections", "bytes", args=[b"## A"], raises="builtins.TypeError",
              message="cannot use a string pattern on a bytes-like object", guard=("_SECTION_HEADING_RE.finditer(body)", 1))

# ----------------------------------------------------------------------------- check_parse_warnings
CASES.value("check_parse_warnings", "all-warnings-restated", args=[{"parse_warnings": ["table 2 was truncated", "caption missing"]}, WARNING_BODY])
CASES.value("check_parse_warnings", "one-restated", args=[{"parse_warnings": ["caption missing"]}, WARNING_BODY])
CASES.value("check_parse_warnings", "none-restated", args=[{"parse_warnings": ["not there"]}, WARNING_BODY])
CASES.value("check_parse_warnings", "one-of-two-hidden", args=[{"parse_warnings": ["caption missing", "not there"]}, WARNING_BODY])
CASES.value("check_parse_warnings", "first-hidden-is-reported", args=[{"parse_warnings": ["ok", "z first", "a second", "caption missing"]}, WARNING_BODY])
CASES.value("check_parse_warnings", "three-hidden", args=[{"parse_warnings": ["x1", "y2", "z3", "caption missing"]}, WARNING_BODY])
CASES.value("check_parse_warnings", "duplicate-hidden-warnings-count-twice", args=[{"parse_warnings": ["x", "x"]}, WARNING_BODY])
CASES.value("check_parse_warnings", "warning-is-a-substring-match", args=[{"parse_warnings": ["table", "was", "truncated", "ca"]}, WARNING_BODY])
CASES.value("check_parse_warnings", "case-matters", args=[{"parse_warnings": ["Caption missing"]}, WARNING_BODY])
CASES.value("check_parse_warnings", "warning-is-stripped-before-the-search", args=[{"parse_warnings": ["  caption missing \t\r\n"]}, WARNING_BODY])
CASES.value("check_parse_warnings", "hidden-warning-keeps-its-whitespace", args=[{"parse_warnings": ["  not there \t"]}, WARNING_BODY])
CASES.value("check_parse_warnings", "blank-warnings-are-ignored", args=[{"parse_warnings": ["", " ", "\t\r\n", " "]}, WARNING_BODY])
CASES.value("check_parse_warnings", "blank-and-hidden", args=[{"parse_warnings": ["", "not there", " "]}, WARNING_BODY])
CASES.value("check_parse_warnings", "zero-width-space-is-not-blank", args=[{"parse_warnings": ["​"]}, WARNING_BODY])
CASES.value("check_parse_warnings", "inner-whitespace-must-match", args=[{"parse_warnings": ["caption  missing"]}, WARNING_BODY])
CASES.value("check_parse_warnings", "warning-spanning-lines", args=[{"parse_warnings": ["table 2 was truncated\n- caption missing"]}, WARNING_BODY])
CASES.value("check_parse_warnings", "crlf-warning-against-crlf-body", args=[{"parse_warnings": ["table 2 was truncated\r\n- caption missing"]}, WARNING_BODY.replace("\n", "\r\n")])
CASES.value("check_parse_warnings", "crlf-body-lf-warning", args=[{"parse_warnings": ["caption missing"]}, WARNING_BODY.replace("\n", "\r\n")])
CASES.value("check_parse_warnings", "non-ascii-restated", args=[{"parse_warnings": ["tabla é truncada", "日本語"]}, body(*SECTIONS[:-1]) + "## Parse Warnings\n\ntabla é truncada; 日本語\n"])
CASES.value("check_parse_warnings", "non-ascii-hidden", args=[{"parse_warnings": ["é", "日本語"]}, WARNING_BODY])
CASES.value("check_parse_warnings", "surrogate-restated", args=[{"parse_warnings": ["\ud800 bad"]}, WARNING_BODY + "\ud800 bad\n"])
CASES.value("check_parse_warnings", "surrogate-hidden", args=[{"parse_warnings": ["\ud800"]}, WARNING_BODY])
CASES.value("check_parse_warnings", "warning-in-another-section-is-hidden", args=[{"parse_warnings": ["Abstract"]}, WARNING_BODY.replace("a\n\n## Outline", "Abstract only here\n\n## Outline")])
CASES.value("check_parse_warnings", "warning-after-the-section-ends-is-hidden", args=[
    {"parse_warnings": ["late"]}, "## Parse Warnings\n\nearly\n\n## Notes\n\nlate\n"])
CASES.value("check_parse_warnings", "warning-in-a-subsection-is-found", args=[
    {"parse_warnings": ["deep"]}, "## Parse Warnings\n\n### Why\n\ndeep\n\n## Notes\n"])
CASES.value("check_parse_warnings", "first-duplicate-heading-is-used", args=[
    {"parse_warnings": ["second"]}, "## Parse Warnings\n\nfirst\n\n## Parse Warnings\n\nsecond\n"])
CASES.value("check_parse_warnings", "first-duplicate-heading-holds-it", args=[
    {"parse_warnings": ["first"]}, "## Parse Warnings\n\nfirst\n\n## Parse Warnings\n\nsecond\n"])
CASES.value("check_parse_warnings", "heading-case-and-spacing-are-ignored", args=[{"parse_warnings": ["w"]}, "## PARSE   warnings\nw\n"])
CASES.value("check_parse_warnings", "heading-with-nothing-below", args=[{"parse_warnings": ["w"]}, "## Parse Warnings"])
CASES.value("check_parse_warnings", "empty-section", args=[{"parse_warnings": ["w"]}, "## Parse Warnings\n\n## Next\n"])
CASES.value("check_parse_warnings", "warning-in-the-heading-line-is-not-found", args=[{"parse_warnings": ["Parse"]}, "## Parse Warnings\n"])
CASES.value("check_parse_warnings", "section-is-missing", args=[{"parse_warnings": ["w"]}, "## Abstract\nw\n"])
CASES.value("check_parse_warnings", "section-is-missing-empty-body", args=[{"parse_warnings": ["w"]}, ""])
CASES.value("check_parse_warnings", "section-is-level-three", args=[{"parse_warnings": ["w"]}, "### Parse Warnings\nw\n"])
CASES.value("check_parse_warnings", "long-warning-list", args=[{"parse_warnings": [f"warning {index}" for index in range(50)]},
                                                               "## Parse Warnings\n" + "".join(f"warning {index}\n" for index in range(499))])
CASES.value("check_parse_warnings", "long-warning", args=[{"parse_warnings": ["w" * 1_000]}, "## Parse Warnings\n" + "w" * 999])
# Nothing is checked when the frontmatter declares no usable list.
for slug, value in (("empty-list", []), ("none", None), ("text", "w"), ("empty-text", ""), ("tuple", ("w",)), ("mapping", {"w": 1}),
                    ("int", 5), ("true", True), ("list-with-int", ["w", 1]), ("list-with-none", [None]),
                    ("list-with-list", [["w"]]), ("list-with-bytes", [b"w"])):
    CASES.value("check_parse_warnings", f"unusable-list-{slug}", args=[{"parse_warnings": value}, "## Parse Warnings\n\nnot w\n"])
CASES.value("check_parse_warnings", "no-parse-warnings-key", args=[{}, "## Abstract\n"])
CASES.value("check_parse_warnings", "empty-list-needs-no-body", args=[{"parse_warnings": []}, None])
CASES.value("check_parse_warnings", "unusable-list-needs-no-body", args=[{"parse_warnings": "w"}, 5])
CASES.value("check_parse_warnings", "other-keys-are-ignored", args=[{"parse_warnings": ["w"], "x": 1, "raw_paths": 5}, "## Parse Warnings\nw\n"])
for slug, front, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "parse_warnings", "str")):
    CASES.refusal("check_parse_warnings", f"has-no-get-{slug}", args=[front, ""], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard='frontmatter.get("parse_warnings")')
CASES.refusal("check_parse_warnings", "body-is-none", args=[{"parse_warnings": ["w"]}, None], raises="builtins.TypeError",
              message="expected string or bytes-like object, got 'NoneType'", guard="list(_SECTION_HEADING_RE.finditer(body))")
CASES.refusal("check_parse_warnings", "body-is-bytes", args=[{"parse_warnings": ["w"]}, b"## Parse Warnings"],
              raises="builtins.TypeError", message="cannot use a string pattern on a bytes-like object",
              guard="list(_SECTION_HEADING_RE.finditer(body))")

# ----------------------------------------------------------------------------- validate_rendered_coverage_block
COVERAGE_BODY = "\n## Extracted Text\n\n### Facet A\n\nx\n\n#### Deep Facet\n\ny\n\n## Links\n\nz\n"


def block(**changes):
    base = {"total_values": 10, "rendered_values": 5, "ratio": 0.5}
    for key, value in changes.items():
        if value is KEY_REMOVED:
            base.pop(key, None)
        else:
            base[key] = value
    return base


def section(**changes):
    base = {"heading": "Facet A", "total": 4, "rendered": 2}
    for key, value in changes.items():
        if value is KEY_REMOVED:
            base.pop(key, None)
        else:
            base[key] = value
    return base


COVER = "validate_rendered_coverage_block"
# The statement that reports unknown keys is where an unorderable or non-text key fails: two of its
# lines join the keys, and either would fail the same way, so the whole statement is the guard.
UNKNOWN_COVERAGE_KEYS = "\n".join([
    "violations.append(",
    "            _coverage_violation(",
    "                f\"`rendered_coverage` has unknown keys: {', '.join(unknown)}.\",",
    "                field=field,",
    "                expected=\", \".join(sorted(RENDERED_COVERAGE_KEYS)),",
    "                actual=\", \".join(unknown),",
    "            )",
    "        )"])
UNKNOWN_SECTION_KEYS = "\n".join([
    "violations.append(",
    "                _coverage_violation(",
    "                    f\"{label} has unknown keys: {', '.join(unknown)}.\",",
    "                    field=label,",
    "                    expected=\", \".join(sorted(RENDERED_COVERAGE_SECTION_KEYS)),",
    "                    actual=\", \".join(unknown),",
    "                )",
    "            )"])
UNKNOWN_VIEW_KEYS = "\n".join([
    "violations.append(",
    "            _structured_violation(",
    "                f\"`structured_view` has unknown keys: {', '.join(unknown)}.\",",
    "                field=field,",
    "                expected=\", \".join(sorted(STRUCTURED_VIEW_KEYS)),",
    "                actual=\", \".join(unknown),",
    "            )",
    "        )"])
CASES.value(COVER, "valid", args=[block(), COVERAGE_BODY])
CASES.value(COVER, "valid-with-sections", args=[block(sections=[section(), section(heading="Deep Facet", total=3, rendered=3, note="capped")]), COVERAGE_BODY])
CASES.value(COVER, "valid-nothing-considered", args=[block(total_values=0, rendered_values=0, ratio=1.0), ""])
CASES.value(COVER, "valid-everything-rendered", args=[block(total_values=7, rendered_values=7, ratio=1), ""])
CASES.value(COVER, "valid-custom-field", args=[block(), "", ], kwargs={"field": "other"})
CASES.value(COVER, "field-is-used-in-every-message", args=[
    {"total_values": -1, "rendered_values": "x", "ratio": None, "extra": 1, "sections": [5]}, "", ], kwargs={"field": "frontmatter.cov"})
CASES.value(COVER, "field-non-text", args=[{"total_values": None}, ""], kwargs={"field": None})
for slug, value in (("none", None), ("list", [block()]), ("text", "rendered_coverage"), ("int", 5), ("true", True),
                    ("empty-list", []), ("empty-text", ""), ("tuple", ()), ("bytes", b"x"), ("float", 0.5)):
    CASES.value(COVER, f"not-a-mapping-{slug}", args=[value, COVERAGE_BODY])
CASES.value(COVER, "not-a-mapping-custom-field", args=[[1], ""], kwargs={"field": "structured.cov"})
CASES.value(COVER, "unknown-key", args=[block(extra=1), ""])
CASES.value(COVER, "unknown-keys-are-sorted", args=[block(zeta=1, alpha=2, mid=3), ""])
CASES.value(COVER, "experiment-keys-are-ignored", args=[block(**{"x-note": 1, "x-": 2, "x": 3}), ""])
CASES.value(COVER, "upper-experiment-prefix-is-unknown", args=[block(**{"X-note": 1}), ""])
CASES.value(COVER, "non-ascii-unknown-keys", args=[block(**{"é": 1, "日本": 2, "\ud800": 3}), ""])
CASES.value(COVER, "key-names-are-case-sensitive", args=[{"Total_Values": 1, "TOTAL_VALUES": 2, "rendered_values": 1, "ratio": 1}, ""])
CASES.value(COVER, "every-key-missing", args=[{}, ""])
for name in ("total_values", "rendered_values"):
    for slug, value in (("zero", 0), ("one", 1), ("large", 10**30), ("absent", KEY_REMOVED), ("none", None), ("negative", -1),
                        ("minus-zero-float", -0.0), ("float", 5.0), ("float-fraction", 0.5), ("true", True), ("false", False),
                        ("text", "5"), ("empty-text", ""), ("list", [5]), ("mapping", {"v": 5}), ("decimal", Decimal("5")),
                        ("bytes", b"5"), ("nan", float("nan")), ("inf", float("inf"))):
        counts = {"total_values": 10, "rendered_values": 10, "ratio": 1}
        if value is KEY_REMOVED:
            del counts[name]
        else:
            counts[name] = value
        CASES.value(COVER, f"{name.replace('_', '-')}-{slug}", args=[counts, ""])
CASES.value(COVER, "both-counts-bad", args=[{"total_values": "a", "rendered_values": None, "ratio": 1}, ""])
CASES.value(COVER, "total-bad-rendered-fine-skips-the-ratio", args=[{"total_values": "a", "rendered_values": 3, "ratio": "bad"}, ""])
CASES.value(COVER, "rendered-bad-total-fine-skips-the-ratio", args=[{"total_values": 3, "rendered_values": -3, "ratio": "bad"}, ""])
# Comparison of the two counts: below, at and above equality.
CASES.value(COVER, "rendered-below-total", args=[block(total_values=3, rendered_values=2, ratio=0.67), ""])
CASES.value(COVER, "rendered-equals-total", args=[block(total_values=3, rendered_values=3, ratio=1.0), ""])
CASES.value(COVER, "rendered-one-over-total", args=[block(total_values=3, rendered_values=4, ratio=1.0), ""])
CASES.value(COVER, "rendered-far-over-total", args=[block(total_values=0, rendered_values=10**30, ratio=1.0), ""])
CASES.value(COVER, "rendered-over-total-skips-the-ratio", args=[block(total_values=3, rendered_values=4, ratio="bad"), ""])
CASES.value(COVER, "huge-counts-at-equality", args=[block(total_values=10**400, rendered_values=10**400, ratio=1.0), ""])
CASES.value(COVER, "huge-counts-one-below", args=[block(total_values=10**400, rendered_values=10**400 - 1, ratio=1.0), ""])
CASES.value(COVER, "huge-total-small-rendered", args=[block(total_values=10**400, rendered_values=1, ratio=0.0), ""])
# The ratio: type, tolerance and the empty-denominator rule.
for slug, ratio in (("absent", KEY_REMOVED), ("none", None), ("true", True), ("false", False), ("text", "0.5"), ("empty-text", ""),
                    ("list", [0.5]), ("mapping", {"r": 0.5}), ("decimal", Decimal("0.5")), ("bytes", b"0.5")):
    CASES.value(COVER, f"ratio-{slug}", args=[block(ratio=ratio), ""])
for slug, ratio in (("exact", 0.5), ("integer-zero-when-half-is-wrong", 0), ("one", 1), ("above-by-point-zero-five", 0.55),
                    ("below-by-point-zero-five", 0.45), ("far-above", 5), ("negative", -0.5), ("huge", 1e300), ("tiny-negative", -1e-300),
                    ("infinite", float("inf")), ("minus-infinite", float("-inf")), ("not-a-number-passes", float("nan")),
                    ("two-decimals", 0.50), ("float-noise", 0.5 + 1e-12)):
    CASES.value(COVER, f"ratio-value-{slug}", args=[block(ratio=ratio), ""])
for slug, total, rendered, ratio in (
        ("at-the-tolerance-above", 5, 0, 0.01), ("just-over-the-tolerance-above", 5, 0, 0.010000000000000002),
        ("at-the-tolerance-below", 5, 0, -0.01), ("just-over-the-tolerance-below", 5, 0, -0.010000000000000002),
        ("just-inside-the-tolerance", 5, 0, 0.009999999999999998), ("third-rounded-down", 3, 1, 0.33), ("third-rounded-up", 3, 1, 0.34),
        ("third-too-far", 3, 1, 0.35), ("third-too-low", 3, 1, 0.32), ("two-thirds", 3, 2, 0.67), ("half-exact", 4, 2, 0.5),
        ("nothing-considered-is-full", 0, 0, 1), ("nothing-considered-float-full", 0, 0, 1.0),
        ("nothing-considered-at-tolerance", 0, 0, 0.99), ("nothing-considered-over-tolerance", 0, 0, 0.989),
        ("nothing-considered-zero", 0, 0, 0), ("nothing-considered-half", 0, 0, 0.5),
        ("everything-rendered", 8, 8, 1.0), ("everything-rendered-at-tolerance", 8, 8, 1.01), ("everything-rendered-over", 8, 8, 1.0100001),
        ("one-of-a-million", 1_000_000, 1, 0.0), ("one-of-a-million-at-tolerance", 1_000_000, 1, 0.01),
        ("expected-formatted-to-four-places", 7, 1, 0.5), ("expected-rounds-up", 2999, 2000, 0.0), ("expected-rounds-down", 3, 1, 0.9),
        ("huge-total", 10**30, 10**29, 0.1), ("huge-total-wrong", 10**30, 10**29, 0.5), ("rendered-nothing", 9, 0, 0.0),
        ("rendered-nothing-wrong", 9, 0, 0.5), ("tiny-ratio-boundary", 10**6, 1, 0.011)):
    CASES.value(COVER, f"ratio-{slug}", args=[block(total_values=total, rendered_values=rendered, ratio=ratio), ""])
# The unusable-ratio and the bad-counts cases show that every message is built from the same field name.
CASES.value(COVER, "ratio-bad-in-custom-field", args=[block(ratio="x"), ""], kwargs={"field": "cov"})
# Sections.
for slug, value in (("none", None), ("absent", KEY_REMOVED), ("empty-list", []), ("text", "Facet A"), ("mapping", {"heading": "A"}),
                    ("tuple", ()), ("int", 0), ("false", False), ("true", True), ("empty-text", ""), ("bytes", b"x")):
    CASES.value(COVER, f"sections-{slug}", args=[block(sections=value) if value is not KEY_REMOVED else block(), COVERAGE_BODY])
for slug, item in (("none", None), ("text", "Facet A"), ("list", [section()]), ("int", 5), ("true", True), ("empty-text", ""),
                   ("tuple", ()), ("bytes", b"x"), ("float", 1.5)):
    CASES.value(COVER, f"section-not-a-mapping-{slug}", args=[block(sections=[item]), COVERAGE_BODY])
CASES.value(COVER, "section-not-a-mapping-then-valid", args=[block(sections=[5, section()]), COVERAGE_BODY])
CASES.value(COVER, "section-not-a-mapping-is-not-summed", args=[block(total_values=1, rendered_values=1, ratio=1, sections=[5]), ""])
CASES.value(COVER, "sections-are-indexed", args=[block(sections=[section(), section(total="x"), section(), section(rendered=None)]), COVERAGE_BODY])
CASES.value(COVER, "section-unknown-key", args=[block(sections=[section(extra=1)]), COVERAGE_BODY])
CASES.value(COVER, "section-unknown-keys-are-sorted", args=[block(sections=[section(zeta=1, alpha=2)]), COVERAGE_BODY])
CASES.value(COVER, "section-experiment-keys", args=[block(sections=[section(**{"x-why": 1})]), COVERAGE_BODY])
CASES.value(COVER, "section-upper-experiment-key", args=[block(sections=[section(**{"X-why": 1})]), COVERAGE_BODY])
CASES.value(COVER, "section-unknown-key-in-custom-field", args=[block(sections=[section(a=1)]), COVERAGE_BODY], kwargs={"field": "cov"})
CASES.value(COVER, "section-empty", args=[block(sections=[{}]), COVERAGE_BODY])
for slug, heading, rendered in (
        ("present", "Facet A", 2), ("case-and-spacing-are-ignored", "  FACET   a ", 2), ("deeper-level-counts", "Deep Facet", 2),
        ("level-two-counts", "Links", 2), ("absent-from-the-body", "Facet Z", 2), ("absent-but-nothing-rendered", "Facet Z", 0),
        ("absent-heading-case", "facet a b", 1), ("title-is-absent", "Title", 1),
        ("no-break-space-is-whitespace", "Facet A", 1), ("zero-width-space-is-not", "Facet​A", 1),
        ("non-ascii-absent", "Résumé", 1), ("non-ascii-absent-nothing-rendered", "Résumé", 0), ("surrogate-absent", "\ud800", 3),
        ("casefold-matches", "FACET A", 1), ("heading-with-newline", "Facet\nA", 1), ("one-rendered-is-enough", "Gone", 1),
        ("huge-rendered", "Gone", 10**30)):
    CASES.value(COVER, f"section-heading-{slug}", args=[block(total_values=10**30, rendered_values=10**30, ratio=1,
                                                              sections=[section(heading=heading, total=10**30, rendered=rendered)]), COVERAGE_BODY])
for slug, heading in (("absent", KEY_REMOVED), ("none", None), ("empty", ""), ("space", " "), ("whitespace", " \t\r\n"),
                      ("no-break-space", " "), ("int", 5), ("true", True), ("list", ["Facet A"]), ("mapping", {"h": 1}),
                      ("bytes", b"Facet A")):
    CASES.value(COVER, f"section-heading-invalid-{slug}", args=[block(sections=[section(heading=heading)]), COVERAGE_BODY])
CASES.value(COVER, "section-heading-invalid-and-unrendered", args=[block(sections=[section(heading=5, rendered=0)]), COVERAGE_BODY])
for name in ("total", "rendered"):
    for slug, value in (("absent", KEY_REMOVED), ("none", None), ("negative", -1), ("float", 2.0), ("true", True), ("false", False),
                        ("text", "2"), ("list", [2]), ("mapping", {"v": 2}), ("decimal", Decimal("2")), ("bytes", b"2")):
        CASES.value(COVER, f"section-{name}-{slug}", args=[block(sections=[section(**{name: value})]), COVERAGE_BODY])
    CASES.value(COVER, f"section-{name}-bad-in-custom-field", args=[block(sections=[section(**{name: None})]), COVERAGE_BODY], kwargs={"field": "cov"})
CASES.value(COVER, "section-rendered-bad-and-heading-absent", args=[block(sections=[section(heading="Gone", rendered="x")]), COVERAGE_BODY])
CASES.value(COVER, "section-rendered-bad-and-total-bad", args=[block(sections=[section(total=None, rendered=None)]), COVERAGE_BODY])
CASES.value(COVER, "section-rendered-below-total", args=[block(sections=[section(total=4, rendered=3)]), COVERAGE_BODY])
CASES.value(COVER, "section-rendered-equals-total", args=[block(sections=[section(total=4, rendered=4)]), COVERAGE_BODY])
CASES.value(COVER, "section-rendered-one-over-total", args=[block(sections=[section(total=4, rendered=5)]), COVERAGE_BODY])
CASES.value(COVER, "section-rendered-over-total-is-still-summed", args=[block(total_values=4, rendered_values=4, ratio=1, sections=[section(total=2, rendered=5)]), COVERAGE_BODY])
CASES.value(COVER, "section-zero-total-zero-rendered", args=[block(sections=[section(total=0, rendered=0)]), COVERAGE_BODY])
CASES.value(COVER, "section-bad-count-is-not-summed", args=[block(total_values=1, rendered_values=1, ratio=1, sections=[section(total=5, rendered=None)]), COVERAGE_BODY])
CASES.value(COVER, "section-huge-counts", args=[block(total_values=10**400, rendered_values=10**400, ratio=1, sections=[section(total=10**400, rendered=10**400)]), COVERAGE_BODY])
for slug, note in (("text", "capped at 50"), ("padded-text", " capped "), ("non-ascii", "é日本"), ("surrogate", "\ud800"), ("absent", KEY_REMOVED),
                   ("none-is-fine", None), ("empty", ""), ("space", " "), ("whitespace", "\t\r\n"), ("no-break-space", " "),
                   ("zero-width-space-is-text", "​"), ("int", 5), ("zero", 0), ("false", False), ("list", ["n"]), ("mapping", {"n": 1}),
                   ("bytes", b"n")):
    CASES.value(COVER, f"section-note-{slug}", args=[block(sections=[section(note=note)]), COVERAGE_BODY])
CASES.value(COVER, "section-note-bad-in-custom-field", args=[block(sections=[section(note="")]), COVERAGE_BODY], kwargs={"field": "cov"})
# Section totals against the record's own totals: below, at and above equality.
CASES.value(COVER, "sections-total-below", args=[block(total_values=10, rendered_values=5, ratio=0.5, sections=[section(total=4, rendered=2), section(total=5, rendered=2)]), COVERAGE_BODY])
CASES.value(COVER, "sections-total-at-the-total", args=[block(total_values=10, rendered_values=5, ratio=0.5, sections=[section(total=4, rendered=2), section(total=6, rendered=3)]), COVERAGE_BODY])
CASES.value(COVER, "sections-total-one-over", args=[block(total_values=10, rendered_values=5, ratio=0.5, sections=[section(total=4, rendered=2), section(total=7, rendered=3)]), COVERAGE_BODY])
CASES.value(COVER, "sections-rendered-at-the-rendered", args=[block(total_values=10, rendered_values=5, ratio=0.5, sections=[section(total=4, rendered=2), section(total=4, rendered=3)]), COVERAGE_BODY])
CASES.value(COVER, "sections-rendered-one-over", args=[block(total_values=10, rendered_values=5, ratio=0.5, sections=[section(total=4, rendered=3), section(total=4, rendered=3)]), COVERAGE_BODY])
CASES.value(COVER, "sections-both-sums-over", args=[block(total_values=2, rendered_values=1, ratio=0.5, sections=[section(total=2, rendered=1), section(total=2, rendered=1)]), COVERAGE_BODY])
CASES.value(COVER, "sections-over-when-total-is-bad", args=[{"total_values": None, "rendered_values": 1, "ratio": 1, "sections": [section(total=9, rendered=2)]}, COVERAGE_BODY])
CASES.value(COVER, "sections-over-when-rendered-is-bad", args=[{"total_values": 1, "rendered_values": None, "ratio": 1, "sections": [section(total=9, rendered=2)]}, COVERAGE_BODY])
CASES.value(COVER, "sections-over-when-rendered-is-over", args=[block(total_values=2, rendered_values=3, ratio=1, sections=[section(total=2, rendered=2)]), COVERAGE_BODY])
CASES.value(COVER, "sections-over-in-custom-field", args=[block(total_values=1, rendered_values=1, ratio=1, sections=[section(total=4, rendered=2)]), COVERAGE_BODY], kwargs={"field": "cov"})
CASES.value(COVER, "sections-without-counts-are-unconstrained", args=[block(sections=[{"heading": "Facet A"}, {"heading": "Facet A", "total": 1}]), COVERAGE_BODY])
CASES.value(COVER, "sections-many", args=[block(total_values=50, rendered_values=50, ratio=1, sections=[section(total=1, rendered=1)] * 50), COVERAGE_BODY])
CASES.value(COVER, "sections-many-one-over", args=[block(total_values=49, rendered_values=49, ratio=1, sections=[section(total=1, rendered=1)] * 50), COVERAGE_BODY])
CASES.value(COVER, "everything-wrong-keeps-the-order", args=[{
    "zeta": 1, "total_values": None, "rendered_values": None, "sections": [
        5, {"heading": None, "total": "x", "rendered": -1, "note": " ", "q": 1}, section(heading="Gone", total=1, rendered=2)]}, ""])
CASES.value(COVER, "body-is-not-read-without-sections", args=[block(), None])
CASES.value(COVER, "body-is-not-read-with-empty-sections", args=[block(sections=None), 5])
CASES.value(COVER, "body-with-crlf-headings", args=[block(sections=[section(heading="Facet A")]), COVERAGE_BODY.replace("\n", "\r\n")])
CASES.value(COVER, "body-with-surrogate-heading", args=[block(sections=[section(heading="\ud800 x")]), "## \ud800 x\n"])
CASES.value(COVER, "body-with-non-ascii-heading", args=[block(sections=[section(heading="RÉSUMÉ")]), "## Résumé\n"])
CASES.value(COVER, "body-with-many-blanks-around-a-heading", args=[block(sections=[section(heading="Facet A")]), "###" + " \t" * 200 + "Facet" + " \t" * 150 + "A" + "\t" * 300 + "\n"])
CASES.value(COVER, "body-with-a-heading-of-one-character", args=[block(sections=[section(heading="A")]), "## A\n"])
CASES.value(COVER, "body-with-a-blank-heading", args=[block(sections=[section(heading="Facet A")]), "###" + " " * 300 + "\nFacet A\n"])
CASES.value(COVER, "body-level-one-heading-counts", args=[block(sections=[section(heading="Title")]), "\n# Title\n\n## Links\n"])
CASES.value(COVER, "body-level-one-heading-in-another-case-counts", args=[block(sections=[section(heading="TITLE  two")]), "# Title Two\n"])
CASES.value(COVER, "body-heading-inside-text-does-not-count", args=[block(sections=[section(heading="Facet A")]), "text ## Facet A\n"])
CASES.value(COVER, "body-hash-without-space-does-not-count", args=[block(sections=[section(heading="Facet A")]), "##Facet A\n"])
CASES.value(COVER, "body-seven-hashes-do-not-count", args=[block(sections=[section(heading="Facet A")]), "####### Facet A\n"])
CASES.value(COVER, "body-six-hashes-count", args=[block(sections=[section(heading="Facet A")]), "###### Facet A\n"])
CASES.value(COVER, "body-long", args=[block(sections=[section(heading="Last")]), "text\n" * 500 + "## Last\n"])
CASES.refusal(COVER, "body-is-none-with-sections", args=[block(sections=[section()]), None], raises="builtins.TypeError",
              message="expected string or bytes-like object, got 'NoneType'", guard="_ANY_HEADING_RE.finditer(body)")
CASES.refusal(COVER, "body-is-bytes-with-sections", args=[block(sections=[]), b"## A"], raises="builtins.TypeError",
              message="cannot use a string pattern on a bytes-like object", guard="_ANY_HEADING_RE.finditer(body)")
CASES.refusal(COVER, "unknown-key-is-an-int", args=[{1: "a", "total_values": 1, "rendered_values": 1, "ratio": 1}, ""],
              raises="builtins.TypeError", message="sequence item 0: expected str instance, int found",
              guard=UNKNOWN_COVERAGE_KEYS)
CASES.refusal(COVER, "unknown-keys-of-mixed-types", args=[{1: "a", "b": 2, "total_values": 1, "rendered_values": 1, "ratio": 1}, ""],
              raises="builtins.TypeError", message="'<' not supported between instances of 'str' and 'int'",
              guard="sorted(key for key in mapping if key not in allowed and not str(key).startswith(\"x-\"))")
CASES.refusal(COVER, "section-unknown-key-is-an-int", args=[block(sections=[{5: "a", "heading": "Facet A", "total": 1, "rendered": 1}]), COVERAGE_BODY],
              raises="builtins.TypeError", message="sequence item 0: expected str instance, int found",
              guard=UNKNOWN_SECTION_KEYS)
CASES.refusal(COVER, "ratio-is-a-huge-int", args=[block(total_values=3, rendered_values=3, ratio=10**400), ""],
              raises="builtins.OverflowError", message="int too large to convert to float",
              guard="float(ratio)")
CASES.refusal(COVER, "ratio-is-a-huge-negative-int", args=[block(total_values=0, rendered_values=0, ratio=-(10**400)), ""],
              raises="builtins.OverflowError", message="int too large to convert to float", guard="float(ratio)")
# ----------------------------------------------------------------------------- check_rendered_coverage
ADAPTER = {"extraction_method": "adapter"}
CASES.value("check_rendered_coverage", "adapter-without-a-block", args=[ADAPTER, COVERAGE_BODY])
CASES.value("check_rendered_coverage", "adapter-with-a-null-block", args=[{**ADAPTER, "rendered_coverage": None}, COVERAGE_BODY])
CASES.value("check_rendered_coverage", "adapter-with-a-valid-block", args=[{**ADAPTER, "rendered_coverage": block()}, COVERAGE_BODY])
CASES.value("check_rendered_coverage", "other-method-without-a-block", args=[{"extraction_method": "manual"}, COVERAGE_BODY])
CASES.value("check_rendered_coverage", "no-method-without-a-block", args=[{}, COVERAGE_BODY])
for slug, method in (("upper", "ADAPTER"), ("padded", " adapter"), ("trailing-lf", "adapter\n"), ("none", None), ("int", 5),
                     ("empty", ""), ("list", ["adapter"]), ("bytes", b"adapter"), ("non-ascii", "adaptér"), ("surrogate", "\ud800")):
    CASES.value("check_rendered_coverage", f"method-{slug}-without-a-block", args=[{"extraction_method": method}, ""])
CASES.value("check_rendered_coverage", "other-method-with-a-valid-block", args=[{"extraction_method": "manual", "rendered_coverage": block()}, ""])
CASES.value("check_rendered_coverage", "other-method-with-a-bad-ratio", args=[{"extraction_method": "manual", "rendered_coverage": block(ratio=0.95)}, ""])
CASES.value("check_rendered_coverage", "block-is-checked-against-the-body", args=[
    {"rendered_coverage": block(sections=[section(heading="Missing")])}, COVERAGE_BODY])
CASES.value("check_rendered_coverage", "block-is-checked-against-a-present-heading", args=[
    {"rendered_coverage": block(sections=[section(heading="Facet A")])}, COVERAGE_BODY])
for slug, value in (("empty-mapping", {}), ("text", "x"), ("empty-text", ""), ("list", []), ("zero", 0), ("false", False), ("true", True),
                    ("empty-tuple", ()), ("float", 0.5)):
    CASES.value("check_rendered_coverage", f"block-{slug}", args=[{"rendered_coverage": value}, ""])
CASES.value("check_rendered_coverage", "block-uses-the-default-field-name", args=[{"rendered_coverage": {"total_values": None}}, ""])
CASES.value("check_rendered_coverage", "body-is-not-read-when-there-are-no-sections", args=[{"rendered_coverage": block()}, None])
CASES.refusal("check_rendered_coverage", "body-is-none-with-sections", args=[{"rendered_coverage": block(sections=[])}, None],
              raises="builtins.TypeError", message="expected string or bytes-like object, got 'NoneType'",
              guard="_ANY_HEADING_RE.finditer(body)")
for slug, front, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "rendered_coverage", "str"), ("int", 5, "int")):
    CASES.refusal("check_rendered_coverage", f"has-no-get-{slug}", args=[front, ""], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard='frontmatter.get("rendered_coverage")')


# ----------------------------------------------------------------------------- validate_structured_payload
def chain(containers, *, kind="dict", leaf="x"):
    """``containers`` nested objects (lists below the first when ``kind`` is ``list``), the innermost holding ``leaf``."""
    value = leaf
    for level in range(containers):
        value = {"k": value} if (kind == "dict" or level == containers - 1) else [value]
    return value


PAYLOAD = "validate_structured_payload"
CASES.value(PAYLOAD, "empty-object", args=[{}])
CASES.value(PAYLOAD, "typical", args=[{"supplier_quote": {"price": "23.99 EUR", "amount": 23.99, "count": 3, "ok": True, "none": None, "tags": ["a", "b"]},
                                        "items": [{"sku": "x1", "qty": 2}, [10, 20]]}])
CASES.value(PAYLOAD, "every-scalar-kind", args=[{"s": "x", "i": 1, "f": 1.5, "t": True, "n": None, "z": -0.0, "big": 10**30, "e": 1e308}])
CASES.value(PAYLOAD, "special-keys", args=[{"": 1, " ": 2, "é": 3, "日本": 4, "\ud800": 5, "a\r\nb": 6, "\U0001f600": 7, "a/b": 8, "~1": 9}])
CASES.value(PAYLOAD, "special-values", args=[{"a": "\ud800", "b": "a\r\nb\r\n", "c": "\x00", "d": "é日本", "e": " "}])
CASES.value(PAYLOAD, "empty-containers", args=[{"a": {}, "b": [], "c": [[], {}]}])
CASES.value(PAYLOAD, "lists-of-lists", args=[{"a": [[1, [2, [3]]], []]}])
CASES.value(PAYLOAD, "many-members", args=[{f"k{i}": [i, {"v": i}] for i in range(50)}])
CASES.value(PAYLOAD, "long-text", args=[{"a": "x" * 1_000}])
CASES.value(PAYLOAD, "custom-field", args=[[1]], kwargs={"field": "other.view"})
CASES.value(PAYLOAD, "custom-field-valid", args=[{}], kwargs={"field": "other.view"})
CASES.value(PAYLOAD, "custom-field-empty", args=[5], kwargs={"field": ""})
CASES.value(PAYLOAD, "custom-field-non-text", args=[{1: 1}], kwargs={"field": None})
for slug, value in (("none", None), ("list", [{"a": 1}]), ("empty-list", []), ("text", "{}"), ("empty-text", ""), ("int", 5), ("zero", 0),
                    ("float", 1.5), ("true", True), ("false", False), ("bytes", b"{}"), ("tuple", ({"a": 1},)), ("empty-tuple", ()),
                    ("set", {1}), ("frozenset", frozenset()), ("decimal", Decimal("1")), ("date", datetime.date(2026, 5, 9)),
                    ("path", Path("a")), ("exception", ValueError("x")), ("nan", float("nan")), ("bytearray", bytearray(b"{}"))):
    CASES.value(PAYLOAD, f"not-an-object-{slug}", args=[value])
# Depth: counted in containers, the root being level one; a scalar below the last container adds nothing.
for slug, payload in (("one-level", chain(1)), ("thirty-two-levels", chain(32)), ("sixty-three-levels", chain(63)),
                      ("sixty-four-levels", chain(64)), ("sixty-four-levels-of-lists", chain(64, kind="list")),
                      ("sixty-four-levels-ending-empty", chain(64, leaf={})), ("sixty-three-levels-ending-empty", chain(63, leaf={})),
                      ("sixty-three-levels-ending-empty-list", chain(63, leaf=[])),
                      ("sixty-four-levels-wide-at-the-bottom", {"a": chain(63, leaf={"x": 1, "y": [1, 2]})}),
                      ("wide-and-shallow", {f"k{i}": chain(10) for i in range(20)})):
    CASES.value(PAYLOAD, f"depth-ok-{slug}", args=[payload])
for slug, payload in (("sixty-five-levels", chain(65)), ("sixty-five-levels-of-lists", chain(65, kind="list")),
                      ("sixty-five-levels-ending-empty", chain(65, leaf={})), ("sixty-four-levels-ending-empty-list", chain(64, leaf=[])),
                      ("sixty-five-levels-ending-empty-list", chain(65, leaf=[])), ("sixty-six-levels", chain(66)),
                      ("hundred-levels", chain(100)), ("two-hundred-levels", chain(200)),
                      ("one-deep-branch-among-many", {"a": chain(10), "b": chain(65), "c": chain(10)}),
                      ("deep-in-a-list", {"items": [chain(1), chain(65)]}),
                      ("deep-below-wide", {f"k{i}": chain(3) for i in range(100)} | {"deep": chain(65)})):
    CASES.value(PAYLOAD, f"depth-too-deep-{slug}", args=[payload])
CASES.value(PAYLOAD, "depth-custom-field", args=[chain(65)], kwargs={"field": "view"})
# Keys: every mapping key must be a string, wherever the mapping sits.
for slug, key in (("int", 1), ("zero", 0), ("true", True), ("none", None), ("float", 1.5), ("tuple", (1, 2)), ("bytes", b"k"),
                  ("decimal", Decimal("1.5")), ("date", datetime.date(2026, 5, 9)), ("frozenset", frozenset({1})),
                  ("negative", -1), ("huge-int", 10**30), ("nan", float("nan")), ("empty-tuple", ()), ("surrogate-bytes", b"\xff")):
    CASES.value(PAYLOAD, f"key-not-a-string-{slug}", args=[{key: 1}])
CASES.value(PAYLOAD, "key-not-a-string-nested", args=[{"a": {"b": {1: "x"}}}])
CASES.value(PAYLOAD, "key-not-a-string-in-a-list", args=[{"a": [{"ok": 1}, {2: "x"}]}])
CASES.value(PAYLOAD, "key-not-a-string-after-string-keys", args=[{"a": 1, "b": 2, 3: 4, "c": 5}])
CASES.value(PAYLOAD, "key-not-a-string-reports-the-first-one", args=[{"a": 1, 2: 1, 3: 1}])
CASES.value(PAYLOAD, "key-not-a-string-beats-depth-at-the-root", args=[{"deep": chain(65), 1: "x"}])
CASES.value(PAYLOAD, "key-not-a-string-in-the-last-branch-is-found-first", args=[{"deep": chain(65), "bad": {1: "x"}}])
CASES.value(PAYLOAD, "depth-in-the-last-branch-is-found-first", args=[{"bad": {1: "x"}, "deep": chain(65)}])
CASES.value(PAYLOAD, "key-not-a-string-and-nan", args=[{"a": float("nan"), 1: "x"}])
CASES.value(PAYLOAD, "key-repr-non-ascii", args=[{"a": {"é": 1, "é".encode(): 2}}])
CASES.value(PAYLOAD, "key-repr-text-like-bytes", args=[{b"a\r\n": 1}])
# Tuples are not walked, so what is inside them is checked only by the JSON encoder.
CASES.value(PAYLOAD, "tuple-value-is-not-walked", args=[{"a": (1, 2), "b": ({"c": chain(80)},)}])
CASES.value(PAYLOAD, "tuple-hides-a-non-string-key", args=[{"a": ({1: "x"},)}])
CASES.value(PAYLOAD, "tuple-holds-a-tuple-key", args=[{"a": ({(1, 2): "x"},)}])
CASES.value(PAYLOAD, "tuple-holds-a-bytes-key", args=[{"a": ({b"k": "x"},)}])
CASES.value(PAYLOAD, "tuple-holds-a-nan", args=[{"a": (float("nan"),)}])
CASES.value(PAYLOAD, "tuple-holds-a-set", args=[{"a": ({1},)}])
# What the JSON round trip refuses.
for slug, value in (("nan", float("nan")), ("infinity", float("inf")), ("minus-infinity", float("-inf"))):
    CASES.value(PAYLOAD, f"json-{slug}", args=[{"a": value}])
    CASES.value(PAYLOAD, f"json-{slug}-nested", args=[{"a": [{"b": [value]}]}])
CASES.value(PAYLOAD, "json-nan-after-a-valid-value", args=[{"a": 1.5, "b": float("nan"), "c": float("inf")}])
for slug, value in (("set", {1, 2}), ("empty-set", set()), ("frozenset", frozenset({1})), ("bytes", b"x"), ("bytearray", bytearray(b"x")),
                    ("decimal", Decimal("1.5")), ("date", datetime.date(2026, 5, 9)),
                    ("datetime", datetime.datetime(2026, 5, 9, 1, 2, 3)), ("path", Path("a/b")), ("exception", ValueError("x")),
                    ("nested-set", [{"x": {1}}])):
    CASES.value(PAYLOAD, f"json-not-serializable-{slug}", args=[{"a": value}])
CASES.value(PAYLOAD, "json-unserializable-before-a-nan", args=[{"a": {1}, "b": float("nan")}])
CASES.value(PAYLOAD, "json-nan-before-unserializable", args=[{"a": float("nan"), "b": {1}}])
CASES.value(PAYLOAD, "json-integer-at-the-text-limit", args=[{"a": 10**(BOUND - 1)}])
CASES.value(PAYLOAD, "json-integer-one-digit-over-the-text-limit", args=[{"a": 10**BOUND}])
CASES.value(PAYLOAD, "json-negative-integer-at-the-text-limit", args=[{"a": -(10**(BOUND - 1))}])
CASES.value(PAYLOAD, "json-negative-integer-one-digit-over-the-text-limit", args=[{"a": -(10**BOUND)}])
CASES.value(PAYLOAD, "json-integer-far-over-the-text-limit", args=[{"a": 10**5000}])
CASES.value(PAYLOAD, "json-integer-over-the-text-limit-in-a-list", args=[{"a": [1, [10**BOUND]]}])
CASES.value(PAYLOAD, "json-large-integer-below-the-text-limit", args=[{"a": 9 * 10**(BOUND - 2)}])
CASES.value(PAYLOAD, "key-integer-at-the-text-limit", args=[{10**(BOUND - 1): 1}])
CASES.refusal(PAYLOAD, "key-integer-one-digit-over-the-text-limit", args=[{10**BOUND: 1}], raises="builtins.ValueError",
              message="Exceeds the limit (4300 digits) for integer string conversion; use sys.set_int_max_str_digits() to increase the limit",
              guard='return f"has a non-string mapping key ({key!r})"')
CASES.value(PAYLOAD, "json-lone-surrogate-text-is-fine", args=[{"a": "\ud800", "\udfff": "\udc00"}])
CASES.value(PAYLOAD, "json-control-characters-are-fine", args=[{"a": "\x00\x1f\x7f "}])

# ----------------------------------------------------------------------------- validate_structured_view_block
VIEW = "validate_structured_view_block"
GOOD_VIEW = {"path": "sources/normalized/a.structured.json", "content_hash": HASH}
CASES.value(VIEW, "valid", args=[GOOD_VIEW])
CASES.value(VIEW, "valid-custom-field", args=[GOOD_VIEW], kwargs={"field": "other"})
CASES.value(VIEW, "valid-with-experiment-keys", args=[{**GOOD_VIEW, "x-note": 1}])
CASES.value(VIEW, "empty-mapping", args=[{}])
CASES.value(VIEW, "empty-mapping-custom-field", args=[{}], kwargs={"field": "other"})
for slug, value in (("none", None), ("list", [GOOD_VIEW]), ("text", "structured_view"), ("empty-text", ""), ("int", 5), ("true", True),
                    ("tuple", ()), ("bytes", b"x"), ("float", 1.5), ("set", {"path"}), ("decimal", Decimal("1"))):
    CASES.value(VIEW, f"not-a-mapping-{slug}", args=[value])
CASES.value(VIEW, "not-a-mapping-custom-field", args=[5], kwargs={"field": "other"})
CASES.value(VIEW, "unknown-key", args=[{**GOOD_VIEW, "extra": 1}])
CASES.value(VIEW, "unknown-keys-are-sorted", args=[{**GOOD_VIEW, "zeta": 1, "alpha": 2, "Path": 3}])
CASES.value(VIEW, "experiment-prefix-is-ignored", args=[{**GOOD_VIEW, "x-a": 1, "x-": 2}])
CASES.value(VIEW, "upper-experiment-prefix-is-unknown", args=[{**GOOD_VIEW, "X-a": 1}])
CASES.value(VIEW, "non-ascii-unknown-keys", args=[{**GOOD_VIEW, "é": 1, "日本": 2, "\ud800": 3}])
CASES.value(VIEW, "unknown-key-custom-field", args=[{**GOOD_VIEW, "a": 1}], kwargs={"field": "other"})
for slug, path in (("relative", "a.structured.json"), ("nested", "sources/normalized/a.structured.json"), ("padded", " a "),
                   ("any-text", "not a path"), ("non-ascii", "é/日本.json"), ("surrogate", "\ud800"), ("backslashes", "a\\b"),
                   ("zero-width-space", "​"), ("absolute", "/etc/passwd"), ("dot-dot", "../a"), ("crlf-inside", "a\r\nb"),
                   ("long", "p" * 1_000)):
    CASES.value(VIEW, f"path-{slug}", args=[{"path": path, "content_hash": HASH}])
for slug, path in (("absent", KEY_REMOVED), ("none", None), ("empty", ""), ("space", " "), ("whitespace", " \t\r\n"),
                   ("no-break-space", " "), ("line-separator", " "), ("int", 5), ("zero", 0), ("true", True),
                   ("false", False), ("float", 1.5), ("list", ["a"]), ("empty-list", []), ("mapping", {"a": 1}), ("bytes", b"a"),
                   ("decimal", Decimal("1"))):
    CASES.value(VIEW, f"path-invalid-{slug}", args=[{"content_hash": HASH} if path is KEY_REMOVED else {"path": path, "content_hash": HASH}])
CASES.value(VIEW, "path-invalid-custom-field", args=[{"path": "", "content_hash": HASH}], kwargs={"field": "other"})
for slug, digest in (
        ("lowercase", "sha256:" + "0123456789abcdef" * 4), ("all-zero", "sha256:" + "0" * 64), ("all-f", "sha256:" + "f" * 64),
        ("padded", "  sha256:" + "a" * 64 + " \t"), ("padded-with-newlines", "\r\nsha256:" + "a" * 64 + "\n"),
        ("padded-with-no-break-space", " sha256:" + "a" * 64 + " ")):
    CASES.value(VIEW, f"hash-valid-{slug}", args=[{"path": "p", "content_hash": digest}])
for slug, digest in (
        ("absent", KEY_REMOVED), ("none", None), ("empty", ""), ("space", " "), ("whitespace", "\t\r\n"), ("int", 5), ("true", True),
        ("list", [HASH]), ("mapping", {"h": HASH}), ("bytes", HASH.encode()), ("decimal", Decimal("1")),
        ("uppercase-hex", "sha256:" + "A" * 64), ("mixed-case-hex", "sha256:" + "aB" * 32), ("uppercase-prefix", "SHA256:" + "a" * 64),
        ("sixty-three-digits", "sha256:" + "a" * 63), ("sixty-five-digits", "sha256:" + "a" * 65), ("no-digits", "sha256:"),
        ("one-digit", "sha256:a"), ("no-prefix", "a" * 64), ("other-algorithm", "sha1:" + "a" * 64), ("md5", "md5:" + "a" * 32),
        ("hex-prefix", "sha256:0x" + "a" * 62), ("non-hex-letter", "sha256:" + "g" * 64), ("one-non-hex-letter", "sha256:" + "a" * 63 + "g"),
        ("inner-space", "sha256: " + "a" * 63), ("inner-newline", "sha256:" + "a" * 32 + "\n" + "a" * 32), ("trailing-text", HASH + "x"),
        ("two-digests", HASH + HASH), ("fullwidth-digits", "sha256:" + "０" * 64), ("arabic-indic-digits", "sha256:" + "٠" * 64),
        ("zero-width-space", "sha256:" + "a" * 64 + "​"), ("surrogate", "sha256:" + "\ud800" * 64), ("non-ascii", "é"),
        ("colon-missing", "sha256" + "a" * 64), ("double-colon", "sha256::" + "a" * 64), ("long", "sha256:" + "a" * 1_000)):
    CASES.value(VIEW, f"hash-invalid-{slug}", args=[{"path": "p"} if digest is KEY_REMOVED else {"path": "p", "content_hash": digest}])
CASES.value(VIEW, "hash-invalid-custom-field", args=[{"path": "p", "content_hash": "x"}], kwargs={"field": "other"})
CASES.value(VIEW, "everything-wrong-keeps-the-order", args=[{"zeta": 1, "alpha": 2}])
CASES.value(VIEW, "everything-wrong-custom-field", args=[{"zeta": 1, "path": 5, "content_hash": 6}], kwargs={"field": "other"})
CASES.refusal(VIEW, "unknown-key-is-an-int", args=[{**GOOD_VIEW, 1: "a"}], raises="builtins.TypeError",
              message="sequence item 0: expected str instance, int found", guard=UNKNOWN_VIEW_KEYS)
CASES.refusal(VIEW, "unknown-keys-of-mixed-types", args=[{**GOOD_VIEW, 1: "a", "b": 2}], raises="builtins.TypeError",
              message="'<' not supported between instances of 'str' and 'int'",
              guard='sorted(key for key in mapping if key not in allowed and not str(key).startswith("x-"))')

# ----------------------------------------------------------------------------- constants of the core alone
for name in ("CLAIM_KEYS", "EXECUTION_PROFILE", "MARKET_PROFILE", "PACKET_PROFILE", "HOST_CAPTURE_REMEDIATION",
             "QUALIFIED_PACKET_REMEDIATION", "EXECUTION_EVIDENCE_REMEDIATION", "MARKET_EVIDENCE_REMEDIATION",
             "USAGE_EVIDENCE_REMEDIATION"):
    CASES.constant(name)
CASES.exclude("IntakeInvalid", "exception-class: the packet profile's refusal vectors raise it, and each records its attributes")

# ----------------------------------------------------------------------------- the applicability tests
# Each says whether a record is held to a profile check at all. They are broader than the profile functions: a
# declaration is enough, whatever it declares, so a record that declares something unsupported is refused for it.
KIND_GET = ("record.get(\"kind\")", 4)  # the host-capture test reads the manifest kind first
EXTRACTION_GET = ("frontmatter.get(\"extraction_method\")", 2)
for slug, record, front in (
        ("nothing", {}, {}), ("kind", {"kind": "host_capture"}, {}), ("extraction-method", {}, {"extraction_method": "host_text"}),
        ("block", {}, {"host_capture": {"profile": 1}}), ("block-that-is-null", {}, {"host_capture": None}),
        ("block-that-is-false", {}, {"host_capture": False}), ("other-kind", {"kind": "pdf"}, {}),
        ("other-extraction-method", {}, {"extraction_method": "html_text"}), ("kind-is-compared-exactly", {"kind": "Host_Capture"}, {}),
        ("extraction-method-is-padded", {}, {"extraction_method": "host_text "}), ("kind-in-the-frontmatter", {}, {"kind": "host_capture"}),
        ("block-in-the-manifest-entry", {"host_capture": {}}, {}), ("kind-is-not-text", {"kind": ["host_capture"]}, {})):
    CASES.value("declares_host_capture", slug, args=[record, front])
# The manifest kind decides first: a frontmatter that is not a mapping is not read once the kind says yes.
CASES.value("declares_host_capture", "kind-before-an-unreadable-frontmatter", args=[{"kind": "host_capture"}, None])
for slug, record, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "kind", "str")):
    CASES.refusal("declares_host_capture", f"record-has-no-get-{slug}", args=[record, {}], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=KIND_GET)
for slug, front, kind in (("none", None, "NoneType"), ("list", ["host_capture"], "list"), ("int", 5, "int")):
    CASES.refusal("declares_host_capture", f"frontmatter-has-no-get-{slug}", args=[{}, front], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=EXTRACTION_GET)

SELECT = {"integrations": {"codebase_analysis": {"intake_profile": "qualified_context_packet/v1"}}}
ARCHITECTURE = {"kind": "codebase_architecture"}
for slug, config, record, front in (
        ("nothing", {}, {}, {}), ("block", {}, {}, {"qualified_context": {"profile": "x"}}),
        ("block-that-is-null", {}, {}, {"qualified_context": None}), ("block-that-is-false", {}, {}, {"qualified_context": False}),
        ("metadata", {}, {"metadata": {"codebase_intake_profile": None}}, {}),
        ("metadata-not-a-mapping", {}, {"metadata": ["codebase_intake_profile"]}, {}),
        ("metadata-is-null", {}, {"metadata": None}, {}), ("metadata-is-empty-text", {}, {"metadata": ""}, {}),
        ("setting-of-an-architecture", SELECT, ARCHITECTURE, {}), ("setting-of-another-kind", SELECT, {"kind": "pdf"}, {}),
        ("setting-that-is-null", {"integrations": {"codebase_analysis": {"intake_profile": None}}}, ARCHITECTURE, {}),
        ("architecture-without-the-setting", {"integrations": {"codebase_analysis": {}}}, ARCHITECTURE, {}),
        ("analysis-not-a-mapping", {"integrations": {"codebase_analysis": ["intake_profile"]}}, ARCHITECTURE, {}),
        ("analysis-is-null", {"integrations": {"codebase_analysis": None}}, ARCHITECTURE, {}),
        ("integrations-not-a-mapping", {"integrations": ["codebase_analysis"]}, ARCHITECTURE, {}),
        ("integrations-is-null", {"integrations": None}, ARCHITECTURE, {}),
        ("kind-in-the-frontmatter", SELECT, {}, {"kind": "codebase_architecture"}),
        ("everything", SELECT, {**ARCHITECTURE, "metadata": {"codebase_intake_profile": 1}}, {"qualified_context": {}})):
    CASES.value("declares_qualified_packet", slug, args=[config, record, front])
for slug, record, kind in (("none", None, "NoneType"), ("list", [], "list")):
    CASES.refusal("declares_qualified_packet", f"record-has-no-get-{slug}", args=[{}, record, {}], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=("record.get(\"metadata\")", 4), backstop=("record.get(\"kind\")", 5))
for slug, config, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "integrations", "str")):
    CASES.refusal("declares_qualified_packet", f"config-has-no-get-{slug}", args=[config, {}, {}], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=("config.get(\"integrations\")", 2))
for slug, front, kind in (("none", None, "NoneType"), ("list", [], "list")):
    CASES.refusal("declares_qualified_packet", f"frontmatter-has-no-get-{slug}", args=[{}, {}, front], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard='frontmatter.get("qualified_context")')

for target, block, kind, key in (("declares_execution_evidence", "execution_evidence", "execution_evidence", "execution_profile"),
                                 ("declares_market_evidence", "market_evidence", "market_evidence", "market_profile")):
    for slug, record, front in (
            ("nothing", {}, {}), ("block", {}, {block: {"profile": "x"}}), ("block-that-is-null", {}, {block: None}),
            ("block-that-is-false", {}, {block: False}), ("kind", {"kind": kind}, {}), ("other-kind", {"kind": "pdf"}, {}),
            ("kind-is-compared-exactly", {"kind": kind.upper()}, {}), ("metadata", {"metadata": {key: None}}, {}),
            ("metadata-without-the-key", {"metadata": {"other": 1}}, {}), ("metadata-not-a-mapping", {"metadata": [key]}, {}),
            ("metadata-is-null", {"metadata": None}, {}), ("kind-in-the-frontmatter", {}, {"kind": kind}),
            ("key-in-the-frontmatter", {}, {key: 1})):
        CASES.value(target, slug, args=[record, front])
    occurrence, kind_occurrence = (5, 6) if kind == "execution_evidence" else (6, 7)
    for slug, record, name in (("none", None, "NoneType"), ("list", [], "list")):
        CASES.refusal(target, f"record-has-no-get-{slug}", args=[record, {}], raises="builtins.AttributeError",
                      message=NO_GET.format(name), guard=("record.get(\"metadata\")", occurrence),
                      backstop=("record.get(\"kind\")", kind_occurrence))
    for slug, front, name in (("none", None, "NoneType"), ("list", [], "list")):
        CASES.refusal(target, f"frontmatter-has-no-get-{slug}", args=[{}, front], raises="builtins.AttributeError",
                      message=NO_GET.format(name), guard=f'frontmatter.get("{block}")')

CASES.unreached(("return []", 17), "unreachable: the record entry point asks a profile function only after the matching "
                "applicability test said yes, and whenever a test says yes its profile function finds a declaration or refuses")

# ----------------------------------------------------------------------------- unattested_host_capture_issues
# Without its original capture a host-capture record is refused, except the placeholder the normalizer writes for a
# capture it already refused, and except a version-2 capture, which is refused for its stored consistency instead.
PLACEHOLDER = {"status": "failed", "evidence_usable": False, "unusable_evidence_reasons": ["host_capture_invalid"]}
V2 = {"provenance": {"host_capture": {"schema_version": "evidence-host-capture/v2"}}}
for slug, record, front in (
        ("placeholder", {}, PLACEHOLDER), ("placeholder-with-other-reasons", {}, {**PLACEHOLDER, "unusable_evidence_reasons": ["a", "host_capture_invalid"]}),
        ("placeholder-with-an-explicit-null-block", {}, {**PLACEHOLDER, "host_capture": None}),
        ("not-failed", {}, {**PLACEHOLDER, "status": "partial"}), ("usable", {}, {**PLACEHOLDER, "evidence_usable": True}),
        ("usability-is-not-false", {}, {**PLACEHOLDER, "evidence_usable": 0}), ("usability-missing", {}, {k: v for k, v in PLACEHOLDER.items() if k != "evidence_usable"}),
        ("block-present", {}, {**PLACEHOLDER, "host_capture": {"profile": 1}}), ("other-reason", {}, {**PLACEHOLDER, "unusable_evidence_reasons": ["x"]}),
        ("no-reasons", {}, {**PLACEHOLDER, "unusable_evidence_reasons": None}), ("empty-reasons", {}, {**PLACEHOLDER, "unusable_evidence_reasons": []}),
        # A text holding the reason passes the membership test as a substring: frozen as it is.
        ("reasons-as-text", {}, {**PLACEHOLDER, "unusable_evidence_reasons": "host_capture_invalid"}),
        ("empty-frontmatter", {}, {}), ("v2", V2, {}), ("v2-placeholder", V2, PLACEHOLDER),
        ("v1-schema", {"provenance": {"host_capture": {"schema_version": "evidence-host-capture/v1"}}}, PLACEHOLDER),
        ("provenance-without-a-capture", {"provenance": {}}, {}), ("provenance-not-a-mapping", {"provenance": ["host_capture"]}, PLACEHOLDER),
        ("provenance-is-null", {"provenance": None}, {})):
    CASES.value("unattested_host_capture_issues", slug, args=[record, front])
CASES.refusal("unattested_host_capture_issues", "capture-provenance-not-a-mapping", args=[{"provenance": {"host_capture": "v2"}}, {}],
              raises="builtins.AttributeError", message=NO_GET.format("str"), guard='record["provenance"].get("host_capture", {}).get("schema_version")')
CASES.refusal("unattested_host_capture_issues", "record-has-no-get", args=[None, PLACEHOLDER], raises="builtins.AttributeError",
              message=NO_GET.format("NoneType"), guard='record.get("provenance")')
CASES.refusal("unattested_host_capture_issues", "frontmatter-has-no-get", args=[{}, None], raises="builtins.AttributeError",
              message=NO_GET.format("NoneType"), guard=('frontmatter.get("status")', 2))
CASES.refusal("unattested_host_capture_issues", "reasons-not-a-container", args=[{}, {**PLACEHOLDER, "unusable_evidence_reasons": 5}],
              raises="builtins.TypeError", message="argument of type 'int' is not a container or iterable",
              guard='"host_capture_invalid" in (frontmatter.get("unusable_evidence_reasons") or [])')

# ----------------------------------------------------------------------------- unattested_usage_issues
# Without the host authorization a record is refused for any usage claim it carries; with none, it is refused only
# when usage control is configured for its workspace or it declares a market profile.
for slug, record, normalized, configured in (
        ("nothing", {}, {}, False), ("nothing-configured", {}, {}, True), ("allowed", {}, {"retrieval_eligible": True}, False),
        ("denied", {}, {"retrieval_eligible": False}, False), ("denied-configured", {}, {"retrieval_eligible": False}, True),
        ("not-boolean", {"metadata": {"retrieval_eligible": "yes"}}, {}, False), ("revision", {}, {"usage_revision_id": "sha256:" + "a" * 64}, False),
        ("bad-revision", {"usage_revision_id": "x"}, {}, False), ("policy", {}, {"usage_policy": {}}, False),
        ("other-use-is-not-asked", {}, {"training_eligible": False}, False), ("market-kind", {"kind": "market_evidence"}, {}, False),
        ("market-key-in-the-record", {}, {"market_profile": 1}, False),
        # The flag is not checked here: anything truthy counts as configured.
        ("configured-is-truthy", {}, {}, 1), ("configured-is-falsy", {}, {}, "")):
    CASES.value("unattested_usage_issues", slug, args=[record, normalized], kwargs={"usage_configured": configured})
# A normalized record that is not a mapping is skipped like any other non-mapping document.
CASES.value("unattested_usage_issues", "normalized-not-a-mapping", args=[{"usage_policy": 1}, None], kwargs={"usage_configured": False})

# ----------------------------------------------------------------------------- check_manifest_entry
MANIFEST_ID = "data:keepa-b0abc123"
ENTRY = {"id": MANIFEST_ID, "raw_paths": ["raw/data/keepa-b0abc123.json"]}
FINGERPRINT = "sha256:" + "1" * 64
for slug, front, manifest in (
        ("agrees", frontmatter(), {MANIFEST_ID: ENTRY}), ("entry-missing", frontmatter(), {}),
        ("entry-of-another-source", frontmatter(), {"other": ENTRY}), ("entry-is-null", frontmatter(), {MANIFEST_ID: None}),
        ("manual-id-without-an-entry", frontmatter(source_id="manual:notes"), {}),
        ("manual-prefix-is-compared-exactly", frontmatter(source_id="Manual:notes"), {}),
        ("padded-id-is-looked-up-stripped", frontmatter(source_id=" " + MANIFEST_ID + "\n"), {MANIFEST_ID: ENTRY}),
        ("padded-id-without-an-entry", frontmatter(source_id=" x "), {" x ": ENTRY}),
        ("no-source-id", frontmatter(source_id=KEY_REMOVED), {}), ("blank-source-id", frontmatter(source_id=" \t"), {}),
        ("source-id-not-text", frontmatter(source_id=5), {5: ENTRY}),
        ("non-ascii-id", frontmatter(source_id="data:é\ud800"), {}),
        # Every path the manifest names must be in the record; the record may name more.
        ("path-omitted", frontmatter(), {MANIFEST_ID: {**ENTRY, "raw_paths": ["raw/a.json", "raw/b.json"]}}),
        ("record-names-more-paths", frontmatter(raw_paths=["raw/data/keepa-b0abc123.json", "raw/x.pdf"]), {MANIFEST_ID: ENTRY}),
        ("record-names-no-paths", frontmatter(raw_paths=[]), {MANIFEST_ID: ENTRY}),
        ("record-paths-not-a-list", frontmatter(raw_paths="raw/data/keepa-b0abc123.json"), {MANIFEST_ID: {**ENTRY, "raw_paths": ["x"]}}),
        ("manifest-paths-not-a-list", frontmatter(), {MANIFEST_ID: {**ENTRY, "raw_paths": "raw/x"}}),
        ("manifest-paths-missing", frontmatter(), {MANIFEST_ID: {"id": MANIFEST_ID}}),
        ("manifest-paths-hold-a-non-text", frontmatter(), {MANIFEST_ID: {**ENTRY, "raw_paths": ["raw/x", 5]}}),
        ("fingerprints-agree", frontmatter(raw_fingerprint=FINGERPRINT), {MANIFEST_ID: {**ENTRY, "raw_fingerprint": FINGERPRINT}}),
        ("fingerprints-differ", frontmatter(raw_fingerprint=FINGERPRINT), {MANIFEST_ID: {**ENTRY, "raw_fingerprint": "sha256:" + "2" * 64}}),
        ("fingerprint-only-in-the-record", frontmatter(raw_fingerprint=FINGERPRINT), {MANIFEST_ID: ENTRY}),
        ("fingerprint-only-in-the-manifest", frontmatter(), {MANIFEST_ID: {**ENTRY, "raw_fingerprint": FINGERPRINT}}),
        ("fingerprint-not-text", frontmatter(raw_fingerprint=1), {MANIFEST_ID: {**ENTRY, "raw_fingerprint": 1}}),
        ("path-and-fingerprint-both-wrong", frontmatter(raw_fingerprint=FINGERPRINT),
         {MANIFEST_ID: {"raw_paths": ["raw/other.json"], "raw_fingerprint": "sha256:" + "2" * 64}})):
    CASES.value("check_manifest_entry", slug, args=[front, manifest])
for slug, front, kind in (("none", None, "NoneType"), ("list", [], "list")):
    CASES.refusal("check_manifest_entry", f"frontmatter-has-no-get-{slug}", args=[front, {}], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=('frontmatter.get("source_id")', 2))
for slug, manifest, kind in (("none", None, "NoneType"), ("list", [], "list")):
    CASES.refusal("check_manifest_entry", f"manifest-has-no-get-{slug}", args=[frontmatter(), manifest], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard="manifest_by_id.get(source_id)")
CASES.refusal("check_manifest_entry", "entry-has-no-get-with-paths", args=[frontmatter(), {MANIFEST_ID: ["raw/x"]}],
              raises="builtins.AttributeError", message=NO_GET.format("list"), guard='record.get("raw_paths")',
              backstop='record.get("raw_fingerprint")')
CASES.refusal("check_manifest_entry", "entry-has-no-get-without-paths", args=[frontmatter(raw_paths=KEY_REMOVED), {MANIFEST_ID: "x"}],
              raises="builtins.AttributeError", message=NO_GET.format("str"), guard='record.get("raw_fingerprint")')

# ----------------------------------------------------------------------------- validate_normalized_record
# The whole record contract that needs no workspace, run on a record's text. Records are written as JSON, which is
# YAML, so the frontmatter reads back exactly as it was built.
VN = "validate_normalized_record"
MANIFEST = {MANIFEST_ID: ENTRY}


def record(front=None, text=FULL_BODY):
    return "---\n" + json.dumps(frontmatter() if front is None else front, ensure_ascii=False) + "\n---\n" + text


def vn(slug, text, *, manifest=MANIFEST, config=None, configured=False):
    kwargs = {"usage_configured": configured}
    if manifest is not None:
        kwargs["manifest_by_id"] = manifest
    if config is not None:
        kwargs["config"] = config
    CASES.value(VN, slug, args=[text], kwargs=kwargs)


vn("conforming", record())
vn("conforming-crlf", record().replace("\n", "\r\n"))
vn("no-manifest-refuses-an-inventoried-record", record(), manifest=None)
vn("empty-manifest", record(), manifest={})
vn("manual-record-without-a-manifest", record(frontmatter(source_id="manual:notes")), manifest=None)
vn("no-frontmatter", "# Title\n\nNo frontmatter.\n")
vn("unterminated-frontmatter", "---\ntype: normalized_source\n")
vn("frontmatter-not-a-mapping", "---\n- a\n---\nbody\n")
vn("invalid-yaml", "---\ntype: [unclosed\n---\nbody\n")
vn("aliases-past-the-limit", GROWN)
# The frontmatter of a record here is one flow mapping, so the levels go inside it.
for slug, levels in (("below-the-limit", 2), ("past-the-limit", 5)):
    fields = [line.replace("grown_", '"grown_').replace(": ", '": ', 1) for line in GROWN.split("\n")[1:1 + levels]]
    vn(f"record-with-fields-of-aliases-{slug}", record().replace("{", "{" + ", ".join(fields) + ", ", 1))
# A key that one mapping holds twice is named, for loading keeps the last value without a word.
vn("repeated-key", record().replace("{", '{"status": "failed", ', 1))
vn("repeated-key-with-windows-line-ends", record().replace("{", '{"status": "failed", ', 1).replace("\n", "\r\n"))
vn("repeated-key-of-an-inner-mapping", record().replace('"normalizer": {', '"normalizer": {"name": "x", ', 1))
vn("repeated-keys-inside-a-list", record().replace("{", '{"authors": [{"name": "A", "name": "B"}, {"name": "C"}], ', 1))
vn("repeated-key-behind-an-alias", "---\na: &x {k: 1, k: 2}\nb: *x\n---\nbody\n")
vn("repeated-merge-keys", "---\na: &x {k: 1}\nb: {<<: *x, <<: *x}\n---\nbody\n")
vn("one-key-in-two-spellings", "---\n1: a\n0x1: b\n---\nbody\n")
vn("one-key-of-two-types", '---\n1: a\n"1": b\n---\nbody\n')
vn("a-key-that-is-a-list", "---\n? [a, b]\n: 1\n---\nbody\n")
vn("more-repeated-keys-than-are-named", "---\n" + "".join(f"k{number}: 1\nk{number}: 2\n" for number in range(25)) + "---\nbody\n")
vn("repeated-key-below-long-names", "---\n" + f"{'a' * 80}: {{{'b' * 80}: {{k: 1, k: 2}}}}" + "\n---\nbody\n")
vn("empty-text", "")
vn("empty-frontmatter", "---\n---\nbody\n")
vn("wrong-type-and-format", record(frontmatter(type="other", normalized_format=9)))
vn("missing-sections", record(text="# Only a title\n"))
vn("parse-warnings-inconsistent", record(frontmatter(parse_warnings=["late"])))
vn("rendered-coverage-bad", record(frontmatter(extraction_method="adapter", rendered_coverage={"ratio": 2})))
vn("structured-block-valid", record(frontmatter(structured_view={"path": "sources/normalized/a.structured.json", "content_hash": HASH})))
vn("structured-block-bad", record(frontmatter(structured_view={"path": 3})))
vn("path-omitted-from-the-record", record(), manifest={MANIFEST_ID: {**ENTRY, "raw_paths": ["raw/a.json"]}})
# A padded id is refused, and every check still reads the entry it names once stripped; a blank id reads none.
vn("padded-id-is-refused-and-its-entry-agrees", record(frontmatter(source_id=" " + MANIFEST_ID + "\n")))
vn("padded-id-whose-entry-disagrees", record(frontmatter(source_id=MANIFEST_ID + " ")), manifest={MANIFEST_ID: {**ENTRY, "raw_paths": ["raw/a.json"]}})
vn("padded-id-reaches-a-host-capture-entry", record(frontmatter(source_id="\t" + MANIFEST_ID)), manifest={MANIFEST_ID: {**ENTRY, "kind": "host_capture"}})
vn("padded-id-reaches-a-usage-denial", record(frontmatter(source_id=MANIFEST_ID + "\r\n")), manifest={MANIFEST_ID: {**ENTRY, "retrieval_eligible": False}})
vn("no-break-space-padded-id-reaches-a-host-capture-entry", record(frontmatter(source_id="\u00a0" + MANIFEST_ID)),
   manifest={MANIFEST_ID: {**ENTRY, "kind": "host_capture"}})
vn("blank-id-reaches-no-entry", record(frontmatter(source_id=" ")), manifest={" ": {**ENTRY, "kind": "host_capture"}, "": {**ENTRY, "kind": "host_capture"}})
vn("fingerprints-differ", record(frontmatter(raw_fingerprint=FINGERPRINT)), manifest={MANIFEST_ID: {**ENTRY, "raw_fingerprint": "sha256:" + "2" * 64}})
# A record that declares what only its originals can confirm is refused for want of them, or for what it declares.
vn("host-capture-by-kind", record(), manifest={MANIFEST_ID: {**ENTRY, "kind": "host_capture"}})
vn("host-capture-by-extraction", record(frontmatter(extraction_method="host_text")))
vn("host-capture-v2", record(), manifest={MANIFEST_ID: {**ENTRY, **V2}})
vn("host-capture-placeholder", record(frontmatter(status="failed", evidence_usable=False, unusable_evidence_reasons=["host_capture_invalid"])),
   manifest={MANIFEST_ID: {**ENTRY, "kind": "host_capture"}})
vn("packet-by-block", record(frontmatter(qualified_context={"profile": "qualified_context_packet/v1"})))
vn("packet-by-block-unsupported", record(frontmatter(qualified_context={"profile": "other/v1"})))
vn("packet-by-configuration", record(), manifest={MANIFEST_ID: {**ENTRY, **ARCHITECTURE}}, config=SELECT)
vn("packet-configuration-conflicts", record(frontmatter(qualified_context={"profile": "qualified_context_packet/v1"})),
   manifest={MANIFEST_ID: {**ENTRY, **ARCHITECTURE}}, config={"integrations": {"codebase_analysis": {"intake_profile": "other"}}})
vn("execution-by-kind", record(), manifest={MANIFEST_ID: {**ENTRY, "kind": "execution_evidence"}})
vn("execution-unsupported", record(frontmatter(execution_evidence={"profile": "other"})))
vn("execution-metadata-not-a-mapping", record(), manifest={MANIFEST_ID: {**ENTRY, "kind": "execution_evidence", "metadata": "x"}})
vn("market-by-metadata", record(), manifest={MANIFEST_ID: {**ENTRY, "metadata": {"market_profile": "market_evidence/v1"}}})
vn("market-unsupported", record(frontmatter(market_evidence={"profile": "other"})))
vn("usage-denied", record(frontmatter(retrieval_eligible=False)))
vn("usage-claim-allowed", record(frontmatter(retrieval_eligible=True)))
vn("usage-configured", record(), configured=True)
vn("usage-revisions-conflict", record(frontmatter(usage_revision_id="sha256:" + "a" * 64)),
   manifest={MANIFEST_ID: {**ENTRY, "metadata": {"usage_revision_id": "sha256:" + "b" * 64}}})
vn("everything-at-once", record(frontmatter(qualified_context={"profile": "x"}, execution_evidence={"profile": "x"}, retrieval_eligible=False,
                                            normalized_format=7, extraction_method="host_text", structured_view="x")),
   manifest={MANIFEST_ID: {"kind": "market_evidence", "raw_paths": ["other"]}}, config={"evidence_usage": {}}, configured=True)
# A structured-view block is checked whenever it is present, falsy or not.
for slug, value in (("empty-mapping", {}), ("empty-text", ""), ("zero", 0), ("false", False)):
    vn(f"structured-block-{slug}", record(frontmatter(structured_view=value)))
CASES.value(VN, "keyword-arguments-in-another-order", kwargs={"usage_configured": False, "config": {}, "manifest_by_id": MANIFEST,
                                                             "text": record()})
for slug, value in (("none", None), ("int", 1), ("text", "true"), ("zero", 0)):
    CASES.refusal(VN, f"usage-configured-not-a-bool-{slug}", args=[record()], kwargs={"usage_configured": value},
                  raises="builtins.TypeError", message="usage_configured must be a bool",
                  guard='raise TypeError("usage_configured must be a bool")')
for slug, text, kind in (("none", None, "NoneType"), ("int", 5, "int")):
    CASES.refusal(VN, f"text-not-text-{slug}", args=[text], kwargs={"usage_configured": False}, raises="builtins.AttributeError",
                  message=f"'{kind}' object has no attribute 'replace'", guard='text.replace("\\r\\n", "\\n")')
# A null entry is not the missing one: the applicability tests read it as a mapping.
CASES.refusal(VN, "manifest-entry-is-null", args=[record()], kwargs={"usage_configured": False, "manifest_by_id": {MANIFEST_ID: None}},
              raises="builtins.AttributeError", message=NO_GET.format("NoneType"), guard=KIND_GET,
              # Each later applicability test reads the null entry the same way.
              backstop=[("record.get(\"metadata\")", 4), ("record.get(\"kind\")", 5), ("record.get(\"metadata\")", 5),
                        ("record.get(\"kind\")", 6), ("record.get(\"metadata\")", 6), ("record.get(\"kind\")", 7)])
CASES.refusal(VN, "manifest-has-no-get", args=[record()], kwargs={"usage_configured": False, "manifest_by_id": [1]},
              raises="builtins.AttributeError", message=NO_GET.format("list"), guard="manifest_by_id.get(source_id.strip(), {})")
CASES.refusal(VN, "config-has-no-get", args=[record()], kwargs={"usage_configured": False, "manifest_by_id": MANIFEST, "config": [1]},
              raises="builtins.AttributeError", message=NO_GET.format("list"), guard=("config.get(\"integrations\")", 2))

# The usage claims of a record's documents.
D1 = "sha256:" + "a" * 64
D2 = "sha256:" + "b" * 64
NOT_ITERABLE = "'{}' object is not iterable"
DOCUMENTS_LOOP = ("documents", 5)  # ``for document in documents`` in documents_with_metadata
DOCUMENTS_CALL = ("documents_with_metadata(documents)", 1)  # the loop header of ``claims``
USES_LOOP = ("uses", 2)  # ``for use in uses`` in claims
USE_KEY = 'use + "_eligible"'

# ----------------------------------------------------------------------------- documents_with_metadata
CASES.value("documents_with_metadata", "empty", args=[[]])
CASES.value("documents_with_metadata", "one-plain-document", args=[[{"a": 1}]])
CASES.value("documents_with_metadata", "empty-document", args=[[{}]])
CASES.value("documents_with_metadata", "metadata-follows-its-document", args=[[{"metadata": {"m": 1}, "d": 1}]])
CASES.value("documents_with_metadata", "provenance-follows-its-document", args=[[{"provenance": {"p": 1}}]])
CASES.value("documents_with_metadata", "metadata-before-provenance-whatever-the-key-order",
            args=[[{"provenance": {"p": 1}, "metadata": {"m": 1}}]])
CASES.value("documents_with_metadata", "each-document-then-its-own-blocks",
            args=[[{"id": 1, "metadata": {"m": 1}}, {"id": 2, "provenance": {"p": 2}}, {"id": 3}]])
CASES.value("documents_with_metadata", "empty-blocks-are-dicts-too", args=[[{"metadata": {}, "provenance": {}}]])
# Only a dict is a block: every other value is left out, and so is a block of a block.
for slug, block in (("none", None), ("list", [1]), ("string", "metadata"), ("int", 5), ("true", True), ("tuple", ()),
                    ("bytes", b"x"), ("set", {1})):
    CASES.value("documents_with_metadata", f"metadata-of-type-{slug}-is-left-out", args=[[{"metadata": block, "k": 1}]])
CASES.value("documents_with_metadata", "block-of-a-block-is-not-followed",
            args=[[{"metadata": {"metadata": {"deep": 1}, "provenance": {"deep": 2}}}]])
# Only a dict is a document: the other items are skipped, whatever they hold.
for slug, item in (("none", None), ("list", [{"metadata": {"m": 1}}]), ("string", "metadata"), ("int", 0),
                   ("false", False), ("tuple", ({"a": 1},)), ("bytes", b"{}"), ("float", 1.5)):
    CASES.value("documents_with_metadata", f"item-of-type-{slug}-is-skipped", args=[[item, {"after": 1}]])
CASES.value("documents_with_metadata", "non-ascii-and-surrogate-keys",
            args=[[{"é": 1, "\ud800": 2, "metadata": {"日本": 3, "\U0001f600": 4}}]])
CASES.value("documents_with_metadata", "cr-lf-tab-keys", args=[[{"a\r\nb": 1, "t\t": 2, "metadata": {"l\n": 3}}]])
# The argument is only iterated: other iterables work, and what they yield is filtered the same way.
CASES.value("documents_with_metadata", "tuple-argument", args=[({"a": 1}, {"provenance": {"p": 1}})])
CASES.value("documents_with_metadata", "set-argument-of-frozensets", args=[{frozenset({1}), frozenset({2})}])
CASES.value("documents_with_metadata", "string-argument-yields-no-document", args=["abc"])
CASES.value("documents_with_metadata", "dict-argument-iterates-its-keys", args=[{"metadata": 1, "b": 2}])
CASES.value("documents_with_metadata", "bytes-argument-yields-ints", args=[b"ab"])
for slug, argument, kind in (("none", None, "NoneType"), ("int", 5, "int"), ("float", 1.5, "float")):
    CASES.refusal("documents_with_metadata", f"argument-not-iterable-{slug}", args=[argument], raises="builtins.TypeError",
                  message=NOT_ITERABLE.format(kind), guard=DOCUMENTS_LOOP)

# ----------------------------------------------------------------------------- requires_authority
CASES.value("requires_authority", "no-documents", args=[[]])
CASES.value("requires_authority", "plain-document", args=[[{"id": "a"}]])
CASES.value("requires_authority", "kind-market-evidence", args=[[{"kind": "market_evidence"}]])
CASES.value("requires_authority", "market-profile-key", args=[[{"market_profile": "market_evidence/v1"}]])
CASES.value("requires_authority", "market-evidence-key", args=[[{"market_evidence": {}}]])
CASES.value("requires_authority", "market-profile-key-with-falsy-value", args=[[{"market_profile": None}]])
CASES.value("requires_authority", "market-evidence-key-with-falsy-value", args=[[{"market_evidence": 0}]])
CASES.value("requires_authority", "kind-is-another-kind", args=[[{"kind": "codebase_architecture"}]])
CASES.value("requires_authority", "kind-differs-in-case", args=[[{"kind": "Market_Evidence"}]])
CASES.value("requires_authority", "kind-with-a-trailing-space", args=[[{"kind": "market_evidence "}]])
CASES.value("requires_authority", "kind-is-a-list", args=[[{"kind": ["market_evidence"]}]])
CASES.value("requires_authority", "kind-is-none", args=[[{"kind": None}]])
CASES.value("requires_authority", "market-key-in-metadata", args=[[{"metadata": {"market_profile": "x"}}]])
CASES.value("requires_authority", "market-key-in-provenance", args=[[{"provenance": {"market_evidence": 1}}]])
CASES.value("requires_authority", "kind-in-metadata", args=[[{"metadata": {"kind": "market_evidence"}}]])
CASES.value("requires_authority", "kind-in-provenance", args=[[{"provenance": {"kind": "market_evidence"}}]])
CASES.value("requires_authority", "market-key-in-a-block-of-a-block", args=[[{"metadata": {"metadata": {"market_profile": 1}}}]])
CASES.value("requires_authority", "market-key-in-the-second-document", args=[[{"id": 1}, {"kind": "market_evidence"}]])
CASES.value("requires_authority", "market-key-in-a-skipped-item", args=[[["market_profile"], "market_evidence", None]])
CASES.value("requires_authority", "metadata-is-not-a-dict", args=[[{"metadata": ["market_profile"], "provenance": "market_evidence"}]])
CASES.value("requires_authority", "usage-claims-are-not-market-claims",
            args=[[{"usage_revision_id": D1, "retrieval_eligible": True, "usage_policy": "x"}]])
CASES.value("requires_authority", "tuple-argument", args=[({"kind": "market_evidence"},)])
CASES.value("requires_authority", "empty-string-argument", args=[""])
for slug, argument, kind in (("none", None, "NoneType"), ("int", 5, "int")):
    CASES.refusal("requires_authority", f"argument-not-iterable-{slug}", args=[argument], raises="builtins.TypeError",
                  message=NOT_ITERABLE.format(kind), guard=("documents_with_metadata(documents)", 2))

# ----------------------------------------------------------------------------- claims
# What a call returns: the sorted reasons, the revision claimed (or None), and whether any claim key was present.
CASES.value("claims", "no-documents-no-uses", args=[[], []])
CASES.value("claims", "no-documents", args=[[], ["retrieval"]])
CASES.value("claims", "document-without-claims", args=[[{"id": "a"}], ["retrieval"]])
CASES.value("claims", "no-uses-still-sees-presence", args=[[{"retrieval_eligible": False}], []])
# CLAIM_KEYS, one key at a time: it makes the claim present and nothing else follows from it when the value is fine.
CASES.value("claims", "key-usage-revision-id-valid", args=[[{"usage_revision_id": D1}], ["retrieval"]])
CASES.value("claims", "key-retrieval-eligible-true", args=[[{"retrieval_eligible": True}], ["retrieval"]])
CASES.value("claims", "key-training-eligible-true-use-not-asked", args=[[{"training_eligible": True}], ["retrieval"]])
CASES.value("claims", "key-training-eligible-false-use-not-asked", args=[[{"training_eligible": False}], ["retrieval"]])
CASES.value("claims", "key-training-eligible-non-bool-use-not-asked", args=[[{"training_eligible": "yes"}], ["retrieval"]])
CASES.value("claims", "key-export-eligible-true-use-not-asked", args=[[{"export_eligible": True}], ["retrieval"]])
CASES.value("claims", "key-export-eligible-false-use-not-asked", args=[[{"export_eligible": False}], ["retrieval"]])
CASES.value("claims", "key-usage-policy", args=[[{"usage_policy": "open"}], ["retrieval"]])
CASES.value("claims", "all-five-keys-together",
            args=[[{"usage_revision_id": D1, "retrieval_eligible": True, "training_eligible": True,
                    "export_eligible": True, "usage_policy": "p"}], ["retrieval", "training", "export"]])
CASES.value("claims", "no-claim-key-present-but-look-alikes",
            args=[[{"usage_revision": D1, "retrieval_eligible_": True, "Usage_Policy": "x", "export-eligible": False,
                    "eligible": False, "usage": 1}], ["retrieval"]])
# A use is asked for through ``<use>_eligible``: only True passes; False and everything else is a different reason.
CASES.value("claims", "true-passes", args=[[{"retrieval_eligible": True}], ["retrieval"]])
CASES.value("claims", "false-is-denied", args=[[{"retrieval_eligible": False}], ["retrieval"]])
for slug, value in (("int-one", 1), ("int-zero", 0), ("float-one", 1.0), ("string-true", "true"), ("string-false", "false"),
                    ("empty-string", ""), ("none", None), ("list", [True]), ("dict", {"a": True}), ("bytes", b"x"),
                    ("tuple", (True,))):
    CASES.value("claims", f"{slug}-is-not-an-explicit-boolean", args=[[{"retrieval_eligible": value}], ["retrieval"]])
CASES.value("claims", "each-asked-use-is-looked-at",
            args=[[{"retrieval_eligible": True, "training_eligible": False, "export_eligible": 1}],
                  ["retrieval", "training", "export"]])
CASES.value("claims", "use-asked-twice-gives-one-reason", args=[[{"retrieval_eligible": False}], ["retrieval", "retrieval"]])
CASES.value("claims", "same-reason-from-two-documents", args=[[{"retrieval_eligible": False}, {"retrieval_eligible": False}], ["retrieval"]])
CASES.value("claims", "use-that-is-not-a-claim-key-is-still-checked", args=[[{"research_eligible": False}], ["research"]])
CASES.value("claims", "use-that-is-not-a-claim-key-does-not-make-a-claim-present", args=[[{"research_eligible": True}], ["research"]])
CASES.value("claims", "empty-use-looks-for-a-bare-suffix", args=[[{"_eligible": False}], [""]])
CASES.value("claims", "use-in-another-case-is-another-key", args=[[{"Retrieval_eligible": False, "retrieval_eligible": True}], ["Retrieval"]])
CASES.value("claims", "non-ascii-use", args=[[{"é_eligible": False}], ["é"]])
CASES.value("claims", "surrogate-use", args=[[{"\ud800_eligible": 2}], ["\ud800"]])
CASES.value("claims", "use-with-line-breaks", args=[[{"a\r\nb_eligible": False, "t\t_eligible": None}], ["a\r\nb", "t\t"]])
# The revision claim: one digest names it, an invalid one is its own reason, two different ones conflict.
CASES.value("claims", "revision-claimed", args=[[{"usage_revision_id": D1}], []])
CASES.value("claims", "revision-claimed-in-metadata", args=[[{"metadata": {"usage_revision_id": D2}}], []])
CASES.value("claims", "revision-claimed-in-provenance", args=[[{"provenance": {"usage_revision_id": D1}}], []])
CASES.value("claims", "same-revision-claimed-twice-is-one-claim", args=[[{"usage_revision_id": D1, "metadata": {"usage_revision_id": D1}}], []])
CASES.value("claims", "two-revisions-conflict", args=[[{"usage_revision_id": D1}, {"usage_revision_id": D2}], []])
CASES.value("claims", "two-revisions-conflict-across-blocks", args=[[{"usage_revision_id": D1, "provenance": {"usage_revision_id": D2}}], []])
CASES.value("claims", "three-revisions-conflict", args=[[{"usage_revision_id": D1}, {"usage_revision_id": D2}, {"usage_revision_id": "sha256:" + "c" * 64}], []])
CASES.value("claims", "invalid-revision-and-valid-one-do-not-conflict", args=[[{"usage_revision_id": "nope"}, {"usage_revision_id": D1}], []])
CASES.value("claims", "invalid-revision-with-a-conflict", args=[[{"usage_revision_id": "nope"}, {"usage_revision_id": D1, "metadata": {"usage_revision_id": D2}}], []])
for slug, value in (("empty", ""), ("none", None), ("int", 5), ("true", True), ("list", [D1]), ("bytes", D1.encode()),
                    ("prefix-only", "sha256:"), ("short", "sha256:" + "a" * 63), ("long", "sha256:" + "a" * 65),
                    ("upper-hex", "sha256:" + "A" * 64), ("other-algorithm", "sha512:" + "a" * 64),
                    ("no-prefix", "a" * 64), ("trailing-newline", D1 + "\n"), ("leading-space", " " + D1),
                    ("non-hex", "sha256:" + "g" * 64), ("non-ascii-digit", "sha256:" + "١" * 64),
                    ("surrogate", "sha256:" + "\ud800" * 64), ("dict", {"a": 1}), ("float", 1.5)):
    CASES.value("claims", f"revision-{slug}-is-invalid", args=[[{"usage_revision_id": value}], []])
# A workspace policy label never supplies authority, signed or not.
CASES.value("claims", "usage-policy-is-never-authority", args=[[{"usage_policy": {"signed": True, "sig": "x"}}], ["retrieval"]])
CASES.value("claims", "usage-policy-in-metadata", args=[[{"metadata": {"usage_policy": None}}], []])
CASES.value("claims", "usage-policy-in-provenance", args=[[{"provenance": {"usage_policy": ""}}], []])
CASES.value("claims", "usage-policy-falsy-value-still-counts", args=[[{"usage_policy": 0}], []])
# Reasons come back as a sorted, de-duplicated list: every reason at once, in a different order from the sorted one.
CASES.value("claims", "every-reason-at-once",
            args=[[{"usage_policy": "p", "usage_revision_id": "bad", "training_eligible": 1, "retrieval_eligible": False},
                   {"usage_revision_id": D1}, {"metadata": {"usage_revision_id": D2}}], ["training", "retrieval"]])
CASES.value("claims", "reasons-are-sorted-not-in-discovery-order",
            args=[[{"usage_policy": 1}, {"retrieval_eligible": 0}, {"retrieval_eligible": False}], ["retrieval"]])
CASES.value("claims", "revision-claim-with-a-reason-still-returned",
            args=[[{"usage_revision_id": D1, "retrieval_eligible": False}], ["retrieval"]])
CASES.value("claims", "blocks-of-a-block-are-not-looked-at", args=[[{"metadata": {"metadata": {"usage_policy": 1}}}], ["retrieval"]])
CASES.value("claims", "metadata-that-is-not-a-dict-is-not-looked-at", args=[[{"metadata": [{"usage_policy": 1}], "provenance": "retrieval_eligible"}], ["retrieval"]])
CASES.value("claims", "non-dict-items-are-skipped", args=[[None, "usage_policy", ["retrieval_eligible"], 5, {"retrieval_eligible": True}], ["retrieval"]])
CASES.value("claims", "keys-that-are-not-text", args=[[{1: 2, None: 3, "retrieval_eligible": True}], ["retrieval"]])
CASES.value("claims", "tuple-arguments", args=[({"retrieval_eligible": False},), ("retrieval",)])
CASES.value("claims", "string-uses-are-asked-per-character", args=[[{"r_eligible": False, "e_eligible": True}], "re"])
CASES.value("claims", "uses-as-a-set-of-one", args=[[{"retrieval_eligible": False}], {"retrieval"}])
CASES.value("claims", "market-keys-are-not-usage-claims", args=[[{"market_profile": "x", "market_evidence": 1, "kind": "market_evidence"}], ["retrieval"]])
for slug, argument, kind in (("none", None, "NoneType"), ("int", 5, "int"), ("float", 1.5, "float")):
    CASES.refusal("claims", f"documents-not-iterable-{slug}", args=[argument, ["retrieval"]], raises="builtins.TypeError",
                  message=NOT_ITERABLE.format(kind), guard=DOCUMENTS_CALL)
for slug, argument, kind in (("none", None, "NoneType"), ("int", 5, "int")):
    CASES.refusal("claims", f"uses-not-iterable-{slug}", args=[[{"a": 1}], argument], raises="builtins.TypeError",
                  message=NOT_ITERABLE.format(kind), guard=USES_LOOP)
for slug, use, message in (("int", 5, "unsupported operand type(s) for +: 'int' and 'str'"),
                           ("none", None, "unsupported operand type(s) for +: 'NoneType' and 'str'"),
                           ("bytes", b"r", "can't concat str to bytes"),
                           ("list", ["r"], 'can only concatenate list (not "str") to list')):
    CASES.refusal("claims", f"use-not-text-{slug}", args=[[{"a": 1}], [use]], raises="builtins.TypeError",
                  message=message, guard=USE_KEY)
# uses is only walked when there is a document to ask it of, so a bad one passes with no document.
CASES.value("claims", "bad-uses-with-no-document-is-not-looked-at", args=[[], 5])
CASES.value("claims", "bad-use-with-only-non-dict-items-is-not-looked-at", args=[[None, 3], [5]])
# ----------------------------------------------------------------------------- execution_profile_for
# The profile _execution_evidence declares, first captured there as ``profile_for``.
EXECUTION_INVALID = "stem.EvidenceInvalid"
EXECUTION_PROFILE = "execution_evidence/v1"
EXECUTION_CONFLICT = "unsupported_or_conflicting_execution_profile"
EXECUTION_ANY_DECLARED = "any(value != EXECUTION_PROFILE for value in declarations)"
for slug, record, normalized in (
        ("nothing-declared", {}, None), ("kind", {"kind": "execution_evidence"}, None),
        ("kind-and-metadata", {"kind": "execution_evidence", "metadata": {"execution_profile": EXECUTION_PROFILE}}, None),
        ("metadata-only", {"metadata": {"execution_profile": EXECUTION_PROFILE}}, None),
        ("normalized-only", {}, {"execution_evidence": {"profile": EXECUTION_PROFILE}}),
        ("all-three", {"kind": "execution_evidence", "metadata": {"execution_profile": EXECUTION_PROFILE}}, {"execution_evidence": {"profile": EXECUTION_PROFILE}}),
        ("another-kind", {"kind": "document"}, None), ("kind-none", {"kind": None}, None),
        ("metadata-none", {"metadata": None}, None), ("metadata-empty", {"metadata": {}}, None), ("metadata-without-the-key", {"metadata": {"a": 1}}, None),
        ("normalized-without-the-section", {}, {}), ("normalized-section-none", {}, {"execution_evidence": None}),
        ("normalized-empty", {"kind": "execution_evidence"}, {}), ("normalized-section-false-is-not-none", {"kind": "execution_evidence"}, None)):
    CASES.value("execution_profile_for", slug, args=[record, normalized])
CASES.value("execution_profile_for", "record-only", args=[{"kind": "execution_evidence"}])
CASES.value("execution_profile_for", "keyword-arguments", kwargs={"normalized": None, "record": {"kind": "execution_evidence"}})
for slug, record, normalized in (
        ("metadata", {"metadata": {"execution_profile": "other"}}, None),
        ("metadata-none", {"metadata": {"execution_profile": None}}, None),
        ("metadata-empty", {"metadata": {"execution_profile": ""}}, None),
        ("metadata-a-list", {"metadata": {"execution_profile": [EXECUTION_PROFILE]}}, None),
        ("metadata-case", {"metadata": {"execution_profile": EXECUTION_PROFILE.upper()}}, None),
        ("metadata-padded", {"metadata": {"execution_profile": EXECUTION_PROFILE + " "}}, None),
        ("kind-with-another-metadata", {"kind": "execution_evidence", "metadata": {"execution_profile": "other"}}, None),
        ("normalized", {}, {"execution_evidence": {"profile": "other"}}),
        ("normalized-without-a-profile", {}, {"execution_evidence": {}}),
        ("normalized-not-a-dict", {}, {"execution_evidence": "x"}),
        ("normalized-a-list", {}, {"execution_evidence": [EXECUTION_PROFILE]}),
        ("normalized-false", {}, {"execution_evidence": False}),
        ("normalized-zero", {}, {"execution_evidence": 0}),
        ("normalized-empty-dict", {}, {"execution_evidence": {}}),
        ("kind-then-normalized", {"kind": "execution_evidence"}, {"execution_evidence": {"profile": "other"}}),
        ("metadata-valid-normalized-wrong", {"metadata": {"execution_profile": EXECUTION_PROFILE}}, {"execution_evidence": {"profile": "x"}}),
        ("kind-and-normalized-without-profile", {"kind": "execution_evidence"}, {"execution_evidence": {}})):
    CASES.refusal("execution_profile_for", f"conflict-{slug}", args=[record, normalized], raises=EXECUTION_INVALID, message=EXECUTION_CONFLICT, guard=EXECUTION_ANY_DECLARED)
for slug, metadata in (("a-string", "execution_profile"), ("a-list", ["execution_profile"]), ("a-number", 1), ("true", True)):
    CASES.refusal("execution_profile_for", f"metadata-{slug}", args=[{"metadata": metadata}], raises=EXECUTION_INVALID, message="invalid_source_metadata",
                  guard=('isinstance(metadata, dict)', 1))
CASES.refusal("execution_profile_for", "metadata-a-string-before-the-kind", args=[{"kind": "execution_evidence", "metadata": "x"}], raises=EXECUTION_INVALID,
              message="invalid_source_metadata", guard=('isinstance(metadata, dict)', 1))
CASES.refusal("execution_profile_for", "record-is-a-list", args=[[]], raises="builtins.AttributeError", message="'list' object has no attribute 'get'",
              guard=('record.get("metadata")', 1))
CASES.refusal("execution_profile_for", "record-is-none", args=[None], raises="builtins.AttributeError", message="'NoneType' object has no attribute 'get'",
              guard=('record.get("metadata")', 1))
CASES.refusal("execution_profile_for", "normalized-is-a-number", args=[{}, 5], raises="builtins.AttributeError",
              message="'int' object has no attribute 'get'", guard='normalized.get("execution_evidence")')
CASES.refusal("execution_profile_for", "normalized-is-a-list", args=[{}, []], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard='normalized.get("execution_evidence")')

# ----------------------------------------------------------------------------- market_profile_for
# The profile _market_evidence declares, first captured there as ``profile_for``.
MARKET_RAISES = "stem.EvidenceInvalid"
MARKET_PROFILE = "market_evidence/v1"


def market_refuse(target, slug, reason, guard, *args, kw=None, **more):
    CASES.refusal(target, slug, args=list(args), kwargs=kw, raises=MARKET_RAISES, message=reason, guard=guard, **more)
MARKET_UNSUPPORTED = "unsupported_market_profile"
MARKET_ALL_MATCH = "all(choice == MARKET_PROFILE for choice in choices)"
CASES.value("market_profile_for", "nothing-selects-a-profile", args=[{}])
CASES.value("market_profile_for", "record-with-other-fields", args=[{"id": "s", "kind": "other", "metadata": {"x": 1}}])
CASES.value("market_profile_for", "kind-selects", args=[{"kind": "market_evidence"}])
CASES.value("market_profile_for", "metadata-profile-selects", args=[{"metadata": {"market_profile": MARKET_PROFILE}}])
CASES.value("market_profile_for", "normalized-profile-selects", args=[{}, {"market_evidence": {"profile": MARKET_PROFILE}}])
CASES.value("market_profile_for", "all-three-agree",
            args=[{"kind": "market_evidence", "metadata": {"market_profile": MARKET_PROFILE}},
                  {"market_evidence": {"profile": MARKET_PROFILE, "other": 1}}])
CASES.value("market_profile_for", "metadata-and-kind-agree", args=[{"kind": "market_evidence", "metadata": {"market_profile": MARKET_PROFILE}}])
CASES.value("market_profile_for", "kind-and-normalized-agree", args=[{"kind": "market_evidence"}, {"market_evidence": {"profile": MARKET_PROFILE}}])
CASES.value("market_profile_for", "empty-normalized-selects-nothing", args=[{}, {}])
CASES.value("market_profile_for", "normalized-without-the-key-selects-nothing", args=[{}, {"structured_view": {}}])
CASES.value("market_profile_for", "normalized-none-selects-nothing", args=[{}, None])
CASES.value("market_profile_for", "normalized-market-evidence-none-is-no-choice", args=[{}, {"market_evidence": None}])
CASES.value("market_profile_for", "metadata-none-is-empty", args=[{"metadata": None}])
CASES.value("market_profile_for", "metadata-empty", args=[{"metadata": {}}])
CASES.value("market_profile_for", "metadata-list-is-ignored", args=[{"metadata": ["market_profile"]}])
CASES.value("market_profile_for", "metadata-string-is-ignored", args=[{"metadata": "market_profile"}])
CASES.value("market_profile_for", "metadata-list-ignored-beside-kind", args=[{"metadata": ["x"], "kind": "market_evidence"}])
CASES.value("market_profile_for", "kind-in-another-case-is-not-selected", args=[{"kind": "Market_Evidence"}])
CASES.value("market_profile_for", "kind-in-metadata-is-not-selected", args=[{"metadata": {"kind": "market_evidence"}}])
CASES.value("market_profile_for", "profile-key-elsewhere-is-not-selected", args=[{"market_profile": "other"}])
market_refuse("market_profile_for", "metadata-profile-other", MARKET_UNSUPPORTED, MARKET_ALL_MATCH, {"metadata": {"market_profile": "market_evidence/v2"}})
market_refuse("market_profile_for", "metadata-profile-none", MARKET_UNSUPPORTED, MARKET_ALL_MATCH, {"metadata": {"market_profile": None}})
market_refuse("market_profile_for", "metadata-profile-empty", MARKET_UNSUPPORTED, MARKET_ALL_MATCH, {"metadata": {"market_profile": ""}})
market_refuse("market_profile_for", "metadata-profile-list", MARKET_UNSUPPORTED, MARKET_ALL_MATCH, {"metadata": {"market_profile": [MARKET_PROFILE]}})
market_refuse("market_profile_for", "metadata-profile-other-beside-kind", MARKET_UNSUPPORTED, MARKET_ALL_MATCH,
       {"kind": "market_evidence", "metadata": {"market_profile": "x"}})
market_refuse("market_profile_for", "normalized-profile-other", MARKET_UNSUPPORTED, MARKET_ALL_MATCH, {}, {"market_evidence": {"profile": "x"}})
market_refuse("market_profile_for", "normalized-profile-missing", MARKET_UNSUPPORTED, MARKET_ALL_MATCH, {}, {"market_evidence": {}})
market_refuse("market_profile_for", "normalized-market-evidence-not-a-dict", MARKET_UNSUPPORTED, MARKET_ALL_MATCH, {}, {"market_evidence": "x"})
market_refuse("market_profile_for", "normalized-market-evidence-false", MARKET_UNSUPPORTED, MARKET_ALL_MATCH, {}, {"market_evidence": False})
market_refuse("market_profile_for", "normalized-market-evidence-list", MARKET_UNSUPPORTED, MARKET_ALL_MATCH, {}, {"market_evidence": [MARKET_PROFILE]})
market_refuse("market_profile_for", "kind-agrees-but-normalized-does-not", MARKET_UNSUPPORTED, MARKET_ALL_MATCH,
       {"kind": "market_evidence"}, {"market_evidence": {"profile": "x"}})
market_refuse("market_profile_for", "normalized-agrees-but-metadata-does-not", MARKET_UNSUPPORTED, MARKET_ALL_MATCH,
       {"metadata": {"market_profile": "x"}}, {"market_evidence": {"profile": MARKET_PROFILE}})
CASES.refusal("market_profile_for", "record-is-a-list", args=[[]], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard=('record.get("metadata")', 2),
              backstop=('record.get("kind") == "market_evidence"', 1))
CASES.refusal("market_profile_for", "record-is-none", args=[None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=('record.get("metadata")', 2),
              backstop=('record.get("kind") == "market_evidence"', 1))
CASES.refusal("market_profile_for", "normalized-is-a-non-empty-list", args=[{}, [1]], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard='normalized.get("market_evidence") is not None')
CASES.refusal("market_profile_for", "normalized-is-a-non-empty-string", args=[{}, "x"], raises="builtins.AttributeError",
              message="'str' object has no attribute 'get'", guard='normalized.get("market_evidence") is not None')
CASES.value("market_profile_for", "normalized-is-an-empty-list-and-falsy", args=[{}, []])

# ----------------------------------------------------------------------------- packet_profile_for
# The profile _qualified_packet declares, first captured there as ``profile_for``.
PACKET_INVALID = "stem.IntakeInvalid"
PACKET_PROFILE = "qualified_context_packet/v1"
PACKET_NO_PROFILE = []
PACKET_CONFLICT = "unsupported_or_conflicting_intake_profile"
PACKET_ANY_DECLARED = "any(value != PACKET_PROFILE for value in declared)"
PACKET_CONFIG_GET = ('config.get("integrations")', 1)
PACKET_RECORD_META = ('record.get("metadata")', 3)


def packet_analysis(**settings):
    return {"integrations": {"codebase_analysis": settings}}


PACKET_ARCH = {"kind": "codebase_architecture"}
for slug, config, record in (
        ("nothing-declared", {}, {}),
        ("codebase-setting-of-an-architecture", packet_analysis(intake_profile=PACKET_PROFILE), PACKET_ARCH),
        ("metadata-declaration", {}, {"metadata": {"codebase_intake_profile": PACKET_PROFILE}}),
        ("both-declare-the-profile", packet_analysis(intake_profile=PACKET_PROFILE), {**PACKET_ARCH, "metadata": {"codebase_intake_profile": PACKET_PROFILE}}),
        # The codebase setting counts only for a record of kind codebase_architecture.
        ("codebase-setting-of-another-kind-is-ignored", packet_analysis(intake_profile="other"), {"kind": "document"}),
        ("codebase-setting-without-a-kind-is-ignored", packet_analysis(intake_profile="other"), {}),
        ("codebase-setting-of-another-kind-and-a-valid-metadata", packet_analysis(intake_profile="other"),
         {"kind": "x", "metadata": {"codebase_intake_profile": PACKET_PROFILE}}),
        ("architecture-without-the-setting", packet_analysis(), PACKET_ARCH),
        ("architecture-with-no-integrations", {}, PACKET_ARCH),
        # Metadata and configuration containers that are falsy or not dicts are treated as empty.
        ("metadata-none", {}, {"metadata": None}),
        ("metadata-empty-dict", {}, {"metadata": {}}),
        ("metadata-empty-list", {}, {"metadata": []}),
        ("metadata-a-string", {}, {"metadata": "codebase_intake_profile"}),
        ("metadata-a-list-is-not-searched", {}, {"metadata": ["codebase_intake_profile"]}),
        ("metadata-a-string-beside-a-codebase-setting", packet_analysis(intake_profile=PACKET_PROFILE), {**PACKET_ARCH, "metadata": "x"}),
        ("integrations-none", {"integrations": None}, PACKET_ARCH),
        ("integrations-a-list", {"integrations": [1]}, PACKET_ARCH),
        ("integrations-a-string", {"integrations": "codebase_analysis"}, PACKET_ARCH),
        ("integrations-a-dict-of-the-wrong-shape", {"integrations": {"codebase_analysis": "intake_profile"}}, PACKET_ARCH),
        ("codebase-analysis-a-list", {"integrations": {"codebase_analysis": ["intake_profile"]}}, PACKET_ARCH),
        ("codebase-analysis-none", {"integrations": {"codebase_analysis": None}}, PACKET_ARCH),
        ("codebase-analysis-empty", {"integrations": {"codebase_analysis": {}}}, PACKET_ARCH)):
    CASES.value("packet_profile_for", slug, args=[config, record])
CASES.value("packet_profile_for", "keyword-arguments", kwargs={"normalized": None, "record": {}, "config": {}})
for slug, normalized in (
        ("normalized-report-profile", {"qualified_context": {"profile": PACKET_PROFILE}}),
        ("normalized-without-the-section", {}),
        ("normalized-section-none", {"qualified_context": None}),
        ("normalized-is-an-empty-list", []),
        ("normalized-is-none", None)):
    CASES.value("packet_profile_for", slug, args=[{}, {}, normalized])
CASES.value("packet_profile_for", "all-three-sources-agree", args=[
    packet_analysis(intake_profile=PACKET_PROFILE), {**PACKET_ARCH, "metadata": {"codebase_intake_profile": PACKET_PROFILE}}, {"qualified_context": {"profile": PACKET_PROFILE}}])
for slug, config, record, normalized in (
        ("codebase-setting", packet_analysis(intake_profile="other"), PACKET_ARCH, None),
        ("codebase-setting-none", packet_analysis(intake_profile=None), PACKET_ARCH, None),
        ("codebase-setting-is-compared-exactly", packet_analysis(intake_profile=PACKET_PROFILE + " "), PACKET_ARCH, None),
        ("codebase-setting-case", packet_analysis(intake_profile=PACKET_PROFILE.upper()), PACKET_ARCH, None),
        ("codebase-setting-a-list", packet_analysis(intake_profile=[PACKET_PROFILE]), PACKET_ARCH, None),
        ("metadata", {}, {"metadata": {"codebase_intake_profile": "other"}}, None),
        ("metadata-none", {}, {"metadata": {"codebase_intake_profile": None}}, None),
        ("metadata-empty-string", {}, {"metadata": {"codebase_intake_profile": ""}}, None),
        ("metadata-a-number", {}, {"metadata": {"codebase_intake_profile": 1}}, None),
        ("normalized-profile", {}, {}, {"qualified_context": {"profile": "other"}}),
        ("normalized-report-without-a-profile", {}, {}, {"qualified_context": {}}),
        ("normalized-report-not-a-dict", {}, {}, {"qualified_context": "x"}),
        ("normalized-report-a-list", {}, {}, {"qualified_context": [PACKET_PROFILE]}),
        ("normalized-report-false", {}, {}, {"qualified_context": False}),
        ("normalized-report-empty-dict", {}, {}, {"qualified_context": {}}),
        # One valid declaration does not rescue another that is wrong, whichever comes first.
        ("codebase-wrong-metadata-valid", packet_analysis(intake_profile="other"), {**PACKET_ARCH, "metadata": {"codebase_intake_profile": PACKET_PROFILE}}, None),
        ("codebase-valid-metadata-wrong", packet_analysis(intake_profile=PACKET_PROFILE), {**PACKET_ARCH, "metadata": {"codebase_intake_profile": "other"}}, None),
        ("metadata-valid-normalized-wrong", {}, {"metadata": {"codebase_intake_profile": PACKET_PROFILE}}, {"qualified_context": {"profile": "other"}}),
        ("normalized-valid-last-wrong", packet_analysis(intake_profile=PACKET_PROFILE), {**PACKET_ARCH, "metadata": {"codebase_intake_profile": PACKET_PROFILE}},
         {"qualified_context": {}})):
    CASES.refusal("packet_profile_for", f"conflict-{slug}", args=[config, record, normalized], raises=PACKET_INVALID, message=PACKET_CONFLICT,
                  guard=PACKET_ANY_DECLARED)
# Values of the wrong type for the arguments themselves escape as they are.
CASES.refusal("packet_profile_for", "record-is-a-list", args=[{}, []], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard=PACKET_RECORD_META, backstop=('record.get("kind")', 3))
CASES.refusal("packet_profile_for", "record-is-none", args=[{}, None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=PACKET_RECORD_META, backstop=('record.get("kind")', 3))
CASES.refusal("packet_profile_for", "config-is-a-list", args=[[], {}], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard=PACKET_CONFIG_GET)
CASES.refusal("packet_profile_for", "config-is-none", args=[None, {}], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=PACKET_CONFIG_GET)
CASES.refusal("packet_profile_for", "normalized-is-a-list-with-the-name", args=[{}, {}, ["qualified_context"]], raises="builtins.TypeError",
              message="list indices must be integers or slices, not str", guard='normalized["qualified_context"] is not None',
              backstop=('normalized["qualified_context"]', 2))
CASES.refusal("packet_profile_for", "normalized-is-a-number", args=[{}, {}, 5], raises="builtins.TypeError",
              message="argument of type 'int' is not a container or iterable", guard='"qualified_context" in normalized')
CASES.refusal("packet_profile_for", "normalized-is-a-string-with-the-name", args=[{}, {}, "qualified_context"], raises="builtins.TypeError",
              message="string indices must be integers, not 'str'", guard='normalized["qualified_context"] is not None',
              backstop=('normalized["qualified_context"]', 2))
CASES.refusal("packet_profile_for", "conflict-metadata-a-dict", args=[{}, {"metadata": {"codebase_intake_profile": {}}}],
              raises=PACKET_INVALID, message=PACKET_CONFLICT, guard=PACKET_ANY_DECLARED)

# The refusal of a padded source_id added a read of it to check_frontmatter, which backs up that function's refusals
# and shifts the occurrence numbers after it, and the manifest-entry lookup moved into _manifest_entry, whose line
# now guards the lookup's refusal.
PADDED_GUARD = ("guards or backstops changed when the padded source_id refusal added a source_id read to check_frontmatter "
                "(a new backstop, and a shifted occurrence after it) and moved the manifest-entry lookup into _manifest_entry")
CASES.restate("check_frontmatter:has-no-get-none", PADDED_GUARD + "; guards were [[\"frontmatter.get(\\\"type\\\")\", null]]; backstops were [[\"frontmatter.get(name)\", 1], [\"frontmatter.get(\\\"status\\\")\", 1], [\"frontmatter.get(\\\"evidence_usable\\\")\", 1], [\"frontmatter.get(name)\", 2], [\"frontmatter.get(name)\", 3], [\"frontmatter.get(name)\", 4], [\"frontmatter.get(\\\"normalizer\\\")\", 2], [\"evaluate_html_usability(frontmatter)\", null]]")
CASES.restate("check_frontmatter:has-no-get-list", PADDED_GUARD + "; guards were [[\"frontmatter.get(\\\"type\\\")\", null]]; backstops were [[\"frontmatter.get(name)\", 1], [\"frontmatter.get(\\\"status\\\")\", 1], [\"frontmatter.get(\\\"evidence_usable\\\")\", 1], [\"frontmatter.get(name)\", 2], [\"frontmatter.get(name)\", 3], [\"frontmatter.get(name)\", 4], [\"frontmatter.get(\\\"normalizer\\\")\", 2], [\"evaluate_html_usability(frontmatter)\", null]]")
CASES.restate("check_frontmatter:has-no-get-text", PADDED_GUARD + "; guards were [[\"frontmatter.get(\\\"type\\\")\", null]]; backstops were [[\"frontmatter.get(name)\", 1], [\"frontmatter.get(\\\"status\\\")\", 1], [\"frontmatter.get(\\\"evidence_usable\\\")\", 1], [\"frontmatter.get(name)\", 2], [\"frontmatter.get(name)\", 3], [\"frontmatter.get(name)\", 4], [\"frontmatter.get(\\\"normalizer\\\")\", 2], [\"evaluate_html_usability(frontmatter)\", null]]")
CASES.restate("check_frontmatter:has-no-get-int", PADDED_GUARD + "; guards were [[\"frontmatter.get(\\\"type\\\")\", null]]; backstops were [[\"frontmatter.get(name)\", 1], [\"frontmatter.get(\\\"status\\\")\", 1], [\"frontmatter.get(\\\"evidence_usable\\\")\", 1], [\"frontmatter.get(name)\", 2], [\"frontmatter.get(name)\", 3], [\"frontmatter.get(name)\", 4], [\"frontmatter.get(\\\"normalizer\\\")\", 2], [\"evaluate_html_usability(frontmatter)\", null]]")
CASES.restate("check_frontmatter:has-no-get-tuple", PADDED_GUARD + "; guards were [[\"frontmatter.get(\\\"type\\\")\", null]]; backstops were [[\"frontmatter.get(name)\", 1], [\"frontmatter.get(\\\"status\\\")\", 1], [\"frontmatter.get(\\\"evidence_usable\\\")\", 1], [\"frontmatter.get(name)\", 2], [\"frontmatter.get(name)\", 3], [\"frontmatter.get(name)\", 4], [\"frontmatter.get(\\\"normalizer\\\")\", 2], [\"evaluate_html_usability(frontmatter)\", null]]")
CASES.restate("check_manifest_entry:frontmatter-has-no-get-none", PADDED_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 1]]")
CASES.restate("check_manifest_entry:frontmatter-has-no-get-list", PADDED_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 1]]")
CASES.restate("validate_normalized_record:manifest-has-no-get", PADDED_GUARD + "; guards were [[\"manifest_by_id.get(source_id, {})\", null]]")
