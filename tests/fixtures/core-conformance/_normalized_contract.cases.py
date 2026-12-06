"""Conformance cases for ``_normalized_contract``: inputs and the intended outcome of each.

The record checks return lists of ``Violation`` objects rather than raising, so almost
every case is a value case: capture stores the exact codes, messages, fields, expected
and actual texts and remediations, in order. A refusal case names the class reference and
message it expects and, as ``guard``, the expression or statement of the stem the
exception comes from; the stem lets built-in errors escape for arguments of the wrong
type, and those are frozen as they are. Records are built here from small literal texts
and mappings, never read from disk.

Two groups of names touch the outside world. The function that reads a record from disk
is excluded. The sidecar check and the manifest check are covered only up to the point
where they first read anything outside their arguments; the statements from there on are
declared unreached as effectful, and the refusals of those functions say so with
``beyond``. The entry point that runs every check on a parsed record is covered for the
records whose checks of a sidecar and of the manifest read nothing, those without a usable
source id. The five hooks that load a validator module from the scripts directory, and
the entry point's dispatch to them, are covered with no project root: loading a sibling
script is not an outside read, and without a root every validator answers from its
arguments alone. The one call left without a vector is a usage check of a record with no
claim, no usage configuration and no usage state selected by the host, because that
asks the environment whether the host selected a state. Comments say why an input was
chosen.
"""

import datetime
from decimal import Decimal
from pathlib import Path, PurePosixPath, PureWindowsPath

from tests._conformance_cases import Cases, new

CASES = Cases("_normalized_contract")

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
for name in ("NORMALIZED_FORMAT_VERSION", "ACCEPTED_NORMALIZED_FORMATS", "LEGACY_NORMALIZED_FORMAT_VERSION",
             "NATIVE_NORMALIZER_NAMES", "RECORD_TYPE", "ALLOWED_STATUSES", "REQUIRED_SECTIONS",
             "PARSE_WARNINGS_SECTION", "FRONTMATTER_MISSING", "FRONTMATTER_INVALID", "FORMAT_VERSION_UNSUPPORTED",
             "SECTIONS_INVALID", "MANIFEST_MISMATCH", "WARNINGS_INCONSISTENT", "RENDERED_COVERAGE_INVALID",
             "STRUCTURED_VIEW_INVALID", "QUALIFIED_PACKET_INVALID", "EXECUTION_EVIDENCE_INVALID",
             "MARKET_EVIDENCE_INVALID", "USAGE_EVIDENCE_INVALID", "HOST_CAPTURE_INVALID", "VIOLATION_CODES",
             "ADAPTER_EXTRACTION_METHOD", "RENDERED_COVERAGE_KEYS", "RENDERED_COVERAGE_SECTION_KEYS",
             "RENDERED_COVERAGE_RATIO_TOLERANCE", "STRUCTURED_VIEW_KEYS", "STRUCTURED_VIEW_SUFFIX",
             "STRUCTURED_VIEW_MAX_DEPTH", "CONTENT_HASH_RE", "CONTRACT_DOCUMENT", "DEFAULT_REMEDIATION"):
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

# ----------------------------------------------------------------------------- content_hash
for slug, data in (("empty", b""), ("ascii", b"abc"), ("one-zero-byte", b"\x00"), ("every-byte", bytes(range(256))),
                   ("utf-8-text", "é日本\r\n\ud7ff".encode()), ("crlf", b"a\r\nb\r\n"), ("a-thousand-bytes", b"x" * 1_000),
                   ("bytearray", bytearray(b"abc")), ("empty-bytearray", bytearray())):
    CASES.value("content_hash", slug, args=[data])
for slug, data, message in (("text", "abc", "Strings must be encoded before hashing"),
                            ("empty-text", "", "Strings must be encoded before hashing"),
                            ("none", None, "object supporting the buffer API required"),
                            ("int", 5, "object supporting the buffer API required"),
                            ("list", [1, 2], "object supporting the buffer API required")):
    CASES.refusal("content_hash", f"not-bytes-{slug}", args=[data], raises="builtins.TypeError", message=message,
                  guard="hashlib.sha256(data)")

# ----------------------------------------------------------------------------- safe_source_id
for slug, source_id in (
        ("plain", "abc"), ("manifest-id", "data:keepa-b0abc123"), ("upper-is-lowered", "Data:Keepa-B0ABC123"),
        ("colon-becomes-two-hyphens", "a:b"), ("two-colons", "a::b"), ("only-colons", "::"), ("leading-colon", ":a"),
        ("trailing-colon", "a:"), ("three-colons", "a:b:c"), ("colon-and-hyphen", "a-:b"), ("colon-then-dot", "a.:b"),
        ("colon-then-only-dot", ":."), ("hyphen-run-is-collapsed", "a---b"), ("hyphen-then-dot", "a-."),
        ("dot-then-hyphen", "a.-b"), ("hyphens-then-dot", "a--."), ("edge-hyphens-are-stripped", "-a-"),
        ("only-hyphens", "---"), ("empty-is-source", ""), ("space-is-source", " "), ("only-dots", "..."),
        ("leading-dot", ".a"), ("trailing-dot", "a."), ("underscores", "_a_b_"), ("literal-colon-marker", "a__colon__b"),
        ("upper-colon-marker", "A__COLON__B"), ("marker-and-colon", "a__colon__:b"), ("space", "a b"),
        ("space-run", "a   b"), ("tab", "a\tb"), ("lf", "a\nb"), ("crlf", "a\r\nb"), ("cr", "a\rb"),
        ("no-break-space", "a\u00a0b"), ("ideographic-space", "a\u3000b"), ("zero-width-space", "a\u200bb"),
        ("slash", "a/b"), ("slash-run", "a//b"), ("slash-colon-space", "a/: b"), ("backslash", "a\\b"),
        ("question-mark", "a?b=c&d"), ("percent", "50%"), ("plus", "a+b"), ("at-sign", "a@b.c"),
        ("non-ascii", "é"), ("non-ascii-between", "aéb"), ("cjk", "日本語"), ("dotted-capital-i", "İ"),
        ("sharp-s", "ß"), ("final-sigma", "ΑΣ"), ("lone-surrogate", "\ud800"), ("surrogate-between", "a\ud800b"),
        ("astral", "\U0001f600"), ("nul", "a\x00b"), ("digits", "0123456789"), ("long", "A:" * 500),
        ("long-hyphens", "-" * 1_000), ("long-with-letters", "a" + "-" * 1_000 + "b"),
        ("url", "https://example.com/a b?c=d#e")):
    CASES.value("safe_source_id", slug, args=[source_id])
for slug, source_id, message in (("none", None, NO_GET.format("NoneType").replace("get", "lower")),
                                 ("int", 5, "'int' object has no attribute 'lower'"),
                                 ("list", ["a"], "'list' object has no attribute 'lower'"),
                                 ("float", 1.5, "'float' object has no attribute 'lower'")):
    CASES.refusal("safe_source_id", f"not-text-{slug}", args=[source_id], raises="builtins.AttributeError",
                  message=message, guard="source_id.lower()")
CASES.refusal("safe_source_id", "bytes", args=[b"A:b"], raises="builtins.TypeError",
              message="a bytes-like object is required, not 'str'", guard='source_id.lower().replace(":", "__colon__")')

# ----------------------------------------------------------------------------- expected_record_path
for slug, root, source_id in (
        ("relative", Path("sources/normalized"), "data:keepa-b0abc123"), ("absolute", Path("/ws/sources/normalized"), "a"),
        ("empty-path", Path(""), "a"), ("dot", Path("."), "a"), ("trailing-slash", Path("a/b/"), "a"),
        ("dot-dot-is-kept", Path("a/../b"), "a"), ("empty-id", Path("n"), ""), ("whitespace-id", Path("n"), " \t"),
        ("slash-id", Path("n"), "a/b"), ("upper-id", Path("n"), "A:B"), ("non-ascii-root", Path("é/日本"), "a"),
        ("surrogate-root", Path("\ud800"), "a"), ("surrogate-id", Path("n"), "\ud800"), ("space-root", Path("a b"), "c"),
        ("pure-posix", PurePosixPath("a/b"), "c"), ("pure-windows", PureWindowsPath("C:\\a\\b"), "c"),
        ("pure-windows-relative", PureWindowsPath("a\\b"), "C:D"), ("long-id", Path("n"), "x" * 1_000),
        ("id-with-extension", Path("n"), "report.md")):
    CASES.value("expected_record_path", slug, args=[root, source_id])
for slug, root, kind in (("str", "sources", "str"), ("none", None, "NoneType"), ("int", 5, "int"), ("bytes", b"x", "bytes")):
    CASES.refusal("expected_record_path", f"root-is-{slug}", args=[root, "a"], raises="builtins.TypeError",
                  message=f"unsupported operand type(s) for /: '{kind}' and 'str'",
                  guard='normalized_root / f"{safe_source_id(source_id)}.md"')
CASES.refusal("expected_record_path", "id-is-none", args=[Path("n"), None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'lower'", guard="source_id.lower()")
CASES.refusal("expected_record_path", "id-is-bytes", args=[Path("n"), b"a"], raises="builtins.TypeError",
              message="a bytes-like object is required, not 'str'", guard='source_id.lower().replace(":", "__colon__")')

# ----------------------------------------------------------------------------- expected_structured_path
for slug, root, source_id in (
        ("relative", Path("sources/normalized"), "data:keepa-b0abc123"), ("absolute", Path("/ws/sources/normalized"), "a"),
        ("empty-path", Path(""), "a"), ("trailing-slash", Path("a/b/"), "a"), ("empty-id", Path("n"), ""),
        ("whitespace-id", Path("n"), " \t"), ("upper-id", Path("n"), "A:B"), ("non-ascii-root", Path("é/日本"), "a"),
        ("surrogate-id", Path("n"), "\ud800"), ("pure-posix", PurePosixPath("a/b"), "c"),
        ("pure-windows", PureWindowsPath("C:\\a"), "c"), ("id-with-extension", Path("n"), "x.structured.json"),
        ("long-id", Path("n"), "y" * 1_000)):
    CASES.value("expected_structured_path", slug, args=[root, source_id])
for slug, root, kind in (("str", "sources", "str"), ("none", None, "NoneType"), ("int", 5, "int")):
    CASES.refusal("expected_structured_path", f"root-is-{slug}", args=[root, "a"], raises="builtins.TypeError",
                  message=f"unsupported operand type(s) for /: '{kind}' and 'str'",
                  guard='normalized_root / f"{safe_source_id(source_id)}{STRUCTURED_VIEW_SUFFIX}"')
CASES.refusal("expected_structured_path", "id-is-int", args=[Path("n"), 5], raises="builtins.AttributeError",
              message="'int' object has no attribute 'lower'", guard="source_id.lower()")

# ----------------------------------------------------------------------------- split_record
YAML = "type: normalized_source\nsource_id: a\n"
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
        ("multiple-lines-in-error-mark", "---\na: 'x\ny\nz\n---\nbody"), ("tab-and-lone-colon", "---\n\t:\n---\n")):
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

# ----------------------------------------------------------------------------- declares_foreign_normalizer
for slug, name in (("package-normalizer", "normalize_sources.py"), ("manual", "manual"), ("manual-stripped", "\tmanual "),
                   ("foreign", "autoseller-normalize"), ("foreign-stripped", "  tool\r\n"), ("foreign-upper-manual", "MANUAL"),
                   ("non-ascii", "é"), ("surrogate", "\ud800"), ("empty", ""), ("blank", " \t"), ("int", 5), ("none", None),
                   ("list", ["tool"]), ("bytes", b"tool")):
    CASES.value("declares_foreign_normalizer", f"name-{slug}", args=[{"normalizer": {"name": name}}])
for slug, front in (("no-normalizer", {}), ("normalizer-text", {"normalizer": "tool"}), ("normalizer-none", {"normalizer": None}),
                    ("no-name", {"normalizer": {"version": 1}}), ("empty-normalizer", {"normalizer": {}})):
    CASES.value("declares_foreign_normalizer", slug, args=[front])
for slug, front, kind in (("none", None, "NoneType"), ("list", [], "list"), ("int", 5, "int")):
    CASES.refusal("declares_foreign_normalizer", f"has-no-get-{slug}", args=[front], raises="builtins.AttributeError",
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
        CASES.value("check_frontmatter", f"{name.replace('_', '-')}-{slug}", args=[frontmatter(**{name: value})])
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
                  backstop=[('frontmatter.get(name)', 1), 'frontmatter.get("status")', 'frontmatter.get("evidence_usable")', ('frontmatter.get(name)', 2), ('frontmatter.get(name)', 3), ('frontmatter.get(name)', 4), ('frontmatter.get("normalizer")', 2), 'evaluate_html_usability(frontmatter)'])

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
        ("long-title", "## " + "t" * 1_000 + "\n"), ("record-body", FULL_BODY)):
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

# ----------------------------------------------------------------------------- check_structured_view
# Only the calls that finish before anything outside the arguments is looked at: the argument
# checks and the comparison of the declared path with the record's own sidecar name. A call
# that finds a sidecar to read, or has to ask whether one exists, is not written here.
SV = "check_structured_view"
RECORD = Path("sources/normalized/a.md")
ROOT = Path("sources/normalized")
SV_ID = "data:keepa-b0abc123"


def declared(path, **front):
    return {"source_id": SV_ID, "structured_view": {"path": path, "content_hash": HASH}, **front}


# No block declared and no usable source id: nothing to compare, nothing to look at.
for slug, source_id in (("absent", KEY_REMOVED), ("none", None), ("empty", ""), ("space", " "), ("whitespace", " \t\r\n"),
                        ("no-break-space", "\u00a0"), ("int", 5), ("zero", 0), ("list", ["a"]), ("bytes", b"a"), ("true", True)):
    CASES.value(SV, f"no-block-and-source-id-{slug}", args=[RECORD, {} if source_id is KEY_REMOVED else {"source_id": source_id}, ROOT])
CASES.value(SV, "no-block-and-no-source-id-root-is-not-used", args=[RECORD, {}, None])
CASES.value(SV, "no-block-and-no-source-id-path-is-not-used", args=[None, {"other": 1}, ROOT])
# A block that is not a valid binding is reported whatever the source id is.
for slug, view in (("path-is-an-int", {"path": 5}), ("text", "x"), ("list", [GOOD_VIEW]), ("int", 5), ("empty-text", ""),
                   ("zero", 0), ("false", False), ("empty-mapping", {}), ("path-only", {"path": "p"}), ("hash-only", {"content_hash": HASH}),
                   ("blank-path", {"path": " ", "content_hash": HASH}), ("bad-hash", {"path": "p", "content_hash": "sha256:short"}),
                   ("unknown-key", {**GOOD_VIEW, "extra": 1}), ("everything-wrong", {"zeta": 1})):
    CASES.value(SV, f"invalid-block-{slug}", args=[RECORD, {"source_id": SV_ID, "structured_view": view}, ROOT])
    CASES.value(SV, f"invalid-block-{slug}-without-source-id", args=[RECORD, {"structured_view": view}, ROOT])
CASES.value(SV, "invalid-block-with-a-blank-source-id", args=[RECORD, {"source_id": " ", "structured_view": {}}, ROOT])
# A valid block without a source id has no location to be compared with.
for slug, source_id in (("absent", KEY_REMOVED), ("none", None), ("empty", ""), ("blank", " \t"), ("int", 5)):
    CASES.value(SV, f"valid-block-and-source-id-{slug}", args=[RECORD, {"structured_view": GOOD_VIEW} | ({} if source_id is KEY_REMOVED else {"source_id": source_id}), ROOT])
CASES.value(SV, "valid-block-and-no-source-id-root-is-not-used", args=[RECORD, {"structured_view": GOOD_VIEW}, None])
# A declared path that is not this record's own sidecar. The sidecar is named for the id and sits in the root.
EXPECTED_NAME = "data--keepa-b0abc123.structured.json"
for slug, path in (
        ("absolute", "/sources/normalized/" + EXPECTED_NAME), ("absolute-only-name", "/" + EXPECTED_NAME),
        ("parent-segment", "sources/../normalized/" + EXPECTED_NAME), ("leading-parent-segment", "../" + EXPECTED_NAME),
        ("only-parent-segment", ".."), ("parent-segment-at-the-end", "sources/normalized/.."),
        ("parent-segment-with-backslash", "sources\\..\\" + EXPECTED_NAME), ("leading-backslash-becomes-absolute", "\\sources\\normalized\\" + EXPECTED_NAME),
        ("other-name", "sources/normalized/other.structured.json"), ("other-name-no-directory", "other.structured.json"),
        ("colon-name", "sources/normalized/data:keepa-b0abc123.structured.json"),
        ("name-without-suffix", "sources/normalized/data--keepa-b0abc123"), ("record-name", "sources/normalized/data--keepa-b0abc123.md"),
        ("upper-case-name", "sources/normalized/DATA--KEEPA-B0ABC123.structured.json"),
        ("name-with-trailing-text", "sources/normalized/" + EXPECTED_NAME + ".bak"),
        ("other-directory", "sources/other/" + EXPECTED_NAME), ("other-directory-no-parent", "other/" + EXPECTED_NAME),
        ("one-directory-up", "sources/" + EXPECTED_NAME), ("deeper-directory", "x/sources/normalized/" + EXPECTED_NAME),
        ("much-deeper-directory", "a/b/c/d/e/sources/normalized/" + EXPECTED_NAME),
        ("backslash-other-directory", "sources\\other\\" + EXPECTED_NAME), ("windows-drive", "C:\\ws\\sources\\normalized\\" + EXPECTED_NAME),
        ("windows-drive-forward-slashes", "C:/ws/sources/normalized/" + EXPECTED_NAME),
        ("padded-other-name", "  sources/normalized/other.structured.json \r\n"),
        ("padded-other-directory", "\tsources/other/" + EXPECTED_NAME + "  "),
        ("non-ascii-name", "sources/normalized/é.structured.json"), ("non-ascii-directory", "sources/é/" + EXPECTED_NAME),
        ("surrogate-name", "sources/normalized/\ud800.structured.json"), ("name-only-other-case-suffix", "sources/normalized/data--keepa-b0abc123.STRUCTURED.json"),
        ("directory-in-the-name", "sources/normalized/" + EXPECTED_NAME + "/x"), ("backslash-in-the-name", "sources/normalized/a\\" + EXPECTED_NAME),
        ("long-path", "p/" * 200 + EXPECTED_NAME)):
    CASES.value(SV, f"declared-path-{slug}", args=[RECORD, declared(path), ROOT])
CASES.value(SV, "declared-path-differs-for-an-absolute-root", args=[RECORD, declared("sources/other/" + EXPECTED_NAME), Path("/ws/sources/normalized")])
CASES.value(SV, "declared-path-differs-from-the-parent-root", args=[RECORD, declared("normalized/" + EXPECTED_NAME), Path("/ws/sources/other")])
CASES.value(SV, "declared-path-differs-with-an-empty-root", args=[RECORD, declared("x/" + EXPECTED_NAME), Path("")])
CASES.value(SV, "declared-path-is-longer-than-the-expected-path", args=[RECORD, declared("a/b/c/" + EXPECTED_NAME), Path("n")])
CASES.value(SV, "declared-path-longer-than-an-empty-root", args=[RECORD, declared("n/" + EXPECTED_NAME), Path("")])
CASES.value(SV, "declared-path-names-another-id", args=[RECORD, {"source_id": " Data:Keepa-B0ABC123 ", "structured_view": {"path": "sources/normalized/x.structured.json", "content_hash": HASH}}, ROOT])
CASES.value(SV, "source-id-is-stripped-and-made-safe", args=[RECORD, {"source_id": "  A B/C:D\n", "structured_view": {"path": "sources/normalized/a b/c:d.structured.json", "content_hash": HASH}}, ROOT])
CASES.value(SV, "source-id-non-ascii", args=[RECORD, {"source_id": "é:日本", "structured_view": {"path": "sources/normalized/x.structured.json", "content_hash": HASH}}, ROOT])
CASES.value(SV, "source-id-surrogate", args=[RECORD, {"source_id": "\ud800", "structured_view": {"path": "sources/normalized/x.structured.json", "content_hash": HASH}}, ROOT])
CASES.value(SV, "source-id-makes-the-fallback-name", args=[RECORD, {"source_id": ":::", "structured_view": {"path": "sources/normalized/x.structured.json", "content_hash": HASH}}, ROOT])
CASES.value(SV, "path-padded-hash-padded-is-still-shape-valid", args=[RECORD, {"source_id": SV_ID, "structured_view": {"path": "  /abs.json ", "content_hash": "  " + HASH + "\n"}}, ROOT])
CASES.value(SV, "pure-posix-root", args=[RECORD, declared("other/" + EXPECTED_NAME), PurePosixPath("sources/normalized")])
CASES.value(SV, "pure-windows-root", args=[RECORD, declared("other/" + EXPECTED_NAME), PureWindowsPath("sources\\normalized")])
CASES.value(SV, "record-path-is-not-used", args=[None, declared("other.json"), ROOT])
for slug, front, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "structured_view", "str"), ("int", 5, "int")):
    CASES.refusal(SV, f"has-no-get-{slug}", args=[RECORD, front, ROOT], raises="builtins.AttributeError", message=NO_GET.format(kind),
                  guard='frontmatter.get("structured_view")',
                  beyond="effectful: a record with a usable source id and no declared block goes on to ask whether its sidecar exists")
for slug, view, root, kind in (("str", GOOD_VIEW, "sources/normalized", "str"), ("none", GOOD_VIEW, None, "NoneType"), ("int", GOOD_VIEW, 5, "int"),
                               ("none-with-an-invalid-block", "x", None, "NoneType"), ("str-with-an-invalid-block", [], "sources", "str")):
    CASES.refusal(SV, f"root-is-{slug}", args=[RECORD, {"source_id": SV_ID, "structured_view": view}, root], raises="builtins.TypeError",
                  message=f"unsupported operand type(s) for /: '{kind}' and 'str'",
                  guard='normalized_root / f"{safe_source_id(source_id)}{STRUCTURED_VIEW_SUFFIX}"',
                  beyond="effectful: a record with a usable source id and no declared block goes on to ask whether its sidecar exists")

# ----------------------------------------------------------------------------- check_manifest_agreement
# Only the calls that finish on the source id: a record without a usable one is not compared with
# the manifest. Any other id makes the check resolve the record's path on the file system.
MA = "check_manifest_agreement"
for slug, source_id in (("absent", KEY_REMOVED), ("none", None), ("empty", ""), ("space", " "), ("whitespace", " \t\r\n"),
                        ("no-break-space", "\u00a0"), ("line-separator", "\u2028"), ("int", 5), ("zero", 0), ("true", True),
                        ("list", ["a"]), ("bytes", b"a"), ("mapping", {"a": 1})):
    CASES.value(MA, f"source-id-{slug}", args=[RECORD, {} if source_id is KEY_REMOVED else {"source_id": source_id}],
                kwargs={"manifest_by_id": {"a": {"raw_paths": ["x"]}}, "normalized_root": ROOT})
CASES.value(MA, "source-id-blank-and-nothing-else-is-used", args=[None, {"source_id": ""}], kwargs={"manifest_by_id": None, "normalized_root": None})
CASES.value(MA, "other-fields-are-not-read-without-a-source-id", args=[RECORD, {"raw_paths": 5, "raw_fingerprint": 5}],
            kwargs={"manifest_by_id": {}, "normalized_root": ROOT})
for slug, front, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "source_id", "str"), ("int", 5, "int")):
    CASES.refusal(MA, f"has-no-get-{slug}", args=[RECORD, front], kwargs={"manifest_by_id": {}, "normalized_root": ROOT},
                  raises="builtins.AttributeError", message=NO_GET.format(kind), guard=('frontmatter.get("source_id")', 2),
                  beyond="effectful: every usable source id goes on to resolve the record's path on the file system")
for slug, root, kind in (("str", "sources/normalized", "str"), ("none", None, "NoneType"), ("int", 5, "int")):
    CASES.refusal(MA, f"root-is-{slug}", args=[RECORD, {"source_id": "a"}], kwargs={"manifest_by_id": {}, "normalized_root": root},
                  raises="builtins.TypeError", message=f"unsupported operand type(s) for /: '{kind}' and 'str'",
                  guard='normalized_root / f"{safe_source_id(source_id)}.md"',
                  beyond="effectful: every usable source id goes on to resolve the record's path on the file system")

# ----------------------------------------------------------------------------- the hooks that load a validator module
# Each hook first decides from the frontmatter, the manifest record and the configuration whether
# the record is subject to its validator, and returns nothing when it is not. Only those calls are
# written here: a subject record loads a module from the scripts directory and runs it.
CASES.value("check_host_capture", "plain-record", args=[None, {}, {}, ""])
CASES.value("check_host_capture", "plain-record-with-a-manifest-entry", args=[None, {"a": {"kind": "pdf"}}, {"source_id": "a"}, "body"])
CASES.value("check_host_capture", "manifest-entry-without-a-kind", args=[None, {"a": {}}, {"source_id": "a"}, ""])
CASES.value("check_host_capture", "another-method", args=[None, {}, {"extraction_method": "pdf_text"}, ""])
CASES.value("check_host_capture", "method-is-compared-exactly", args=[None, {}, {"extraction_method": "Host_Text"}, ""])
CASES.value("check_host_capture", "method-is-padded", args=[None, {}, {"extraction_method": "host_text "}, ""])
CASES.value("check_host_capture", "kind-is-compared-exactly", args=[None, {"a": {"kind": "Host_Capture"}}, {"source_id": "a"}, ""])
CASES.value("check_host_capture", "kind-is-padded", args=[None, {"a": {"kind": " host_capture"}}, {"source_id": "a"}, ""])
CASES.value("check_host_capture", "kind-is-not-text", args=[None, {"a": {"kind": ["host_capture"]}}, {"source_id": "a"}, ""])
CASES.value("check_host_capture", "unknown-source-id", args=[None, {"b": {"kind": "host_capture"}}, {"source_id": "a"}, ""])
CASES.value("check_host_capture", "source-id-is-not-text-so-the-manifest-is-not-read", args=[None, None, {"source_id": 5}, ""])
CASES.value("check_host_capture", "source-id-is-bytes", args=[None, {"a": {"kind": "host_capture"}}, {"source_id": b"a"}, ""])
CASES.value("check_host_capture", "source-id-is-none", args=[None, [], {"source_id": None}, ""])
CASES.value("check_host_capture", "source-id-is-padded-so-it-misses-the-entry", args=[None, {"a": {"kind": "host_capture"}}, {"source_id": " a"}, ""])
CASES.value("check_host_capture", "source-id-non-ascii", args=[None, {"é": {"kind": "pdf"}}, {"source_id": "é"}, ""])
CASES.value("check_host_capture", "source-id-surrogate", args=[None, {"\ud800": {}}, {"source_id": "\ud800"}, ""])
CASES.value("check_host_capture", "other-keys-do-not-matter", args=[None, {}, {"host_capture_note": 1, "extraction": "host_text", "x": None}, ""])
CASES.value("check_host_capture", "similar-key", args=[None, {}, {"Host_Capture": {}, "host-capture": {}}, ""])
CASES.value("check_host_capture", "arguments-that-are-not-read", args=[5, {}, {}, None])
for slug, front, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "source_id", "str")):
    CASES.refusal("check_host_capture", f"frontmatter-has-no-get-{slug}", args=[None, {}, front, ""], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=('frontmatter.get("source_id")', 3),
                  backstop=('frontmatter.get("extraction_method")', 2))
for slug, manifest, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "a", "str")):
    CASES.refusal("check_host_capture", f"manifest-has-no-get-{slug}", args=[None, manifest, {"source_id": "a"}, ""],
                  raises="builtins.AttributeError", message=NO_GET.format(kind), guard=('manifest_by_id.get(source_id, {})', 1))
for slug, entry, kind in (("none", None, "NoneType"), ("text", "kind", "str"), ("list", [], "list"), ("int", 5, "int")):
    CASES.refusal("check_host_capture", f"manifest-entry-has-no-get-{slug}", args=[None, {"a": entry}, {"source_id": "a"}, ""],
                  raises="builtins.AttributeError", message=NO_GET.format(kind), guard=('record.get("kind")', 1))

# A record is a capture subject by its manifest kind, by its extraction method or by carrying the block; the
# validator then answers without a project root, so each reason it gives becomes a violation with the capture field.
HC = "check_host_capture"
HC_FAILED = {"status": "failed", "evidence_usable": False, "host_capture": None, "unusable_evidence_reasons": ["host_capture_invalid"]}
CASES.value(HC, "subject-by-manifest-kind", args=[None, {"a": {"kind": "host_capture"}}, {"source_id": "a"}, ""])
CASES.value(HC, "subject-by-extraction-method", args=[None, {}, {"extraction_method": "host_text"}, ""])
CASES.value(HC, "subject-by-the-block", args=[None, {}, {"host_capture": {}}, ""])
CASES.value(HC, "subject-by-the-block-set-to-none", args=[None, {}, {"host_capture": None}, ""])
CASES.value(HC, "subject-by-the-block-set-to-false", args=[None, {}, {"host_capture": False}, "text"])
CASES.value(HC, "subject-by-the-manifest-kind-with-another-method", args=[None, {"a": {"kind": "host_capture"}}, {"source_id": "a", "extraction_method": "pdf_text"}, ""])
CASES.value(HC, "subject-by-the-method-with-another-manifest-kind", args=[None, {"a": {"kind": "pdf"}}, {"source_id": "a", "extraction_method": "host_text"}, ""])
CASES.value(HC, "subject-by-all-three", args=[None, {"a": {"kind": "host_capture"}}, {"source_id": "a", "extraction_method": "host_text", "host_capture": {}}, ""])
CASES.value(HC, "subject-with-a-source-id-that-is-not-text", args=[None, {}, {"source_id": 5, "host_capture": {}}, ""])
# A failed record that says why it has no capture block is accepted, though it is a subject.
CASES.value(HC, "failed-record-naming-the-reason", args=[None, {}, {"extraction_method": "host_text", **HC_FAILED}, ""])
CASES.value(HC, "failed-record-naming-the-reason-among-others", args=[None, {}, {**HC_FAILED, "unusable_evidence_reasons": ["x", "host_capture_invalid", "y"]}, ""])
CASES.value(HC, "failed-record-by-the-manifest-kind", args=[None, {"a": {"kind": "host_capture"}}, {"source_id": "a", **HC_FAILED}, ""])
CASES.value(HC, "failed-record-that-is-still-usable", args=[None, {}, {**HC_FAILED, "evidence_usable": True}, ""])
CASES.value(HC, "failed-record-without-the-usable-flag", args=[None, {}, {k: v for k, v in HC_FAILED.items() if k != "evidence_usable"}, ""])
CASES.value(HC, "record-that-is-only-partial", args=[None, {}, {**HC_FAILED, "status": "partial"}, ""])
CASES.value(HC, "failed-record-with-the-block", args=[None, {}, {**HC_FAILED, "host_capture": {}}, ""])
CASES.value(HC, "failed-record-with-another-reason", args=[None, {}, {**HC_FAILED, "unusable_evidence_reasons": ["host_capture_missing"]}, ""])
CASES.value(HC, "failed-record-with-no-reasons", args=[None, {}, {k: v for k, v in HC_FAILED.items() if k != "unusable_evidence_reasons"}, ""])
CASES.value(HC, "failed-record-with-reasons-set-to-none", args=[None, {}, {**HC_FAILED, "unusable_evidence_reasons": None}, ""])
CASES.value(HC, "failed-record-with-the-reason-padded", args=[None, {}, {**HC_FAILED, "unusable_evidence_reasons": ["host_capture_invalid "]}, ""])

def hook_rows(prefix, *, profile, kind, settings=False):
    """Records a hook leaves alone, for the hook whose frontmatter key is ``prefix`` and whose manifest kind and metadata key are given."""
    rows = [
        ("plain-record", {}, {}, {}), ("manifest-entry-without-metadata", {}, {"a": {}}, {"source_id": "a"}),
        ("explicit-null-block", {}, {}, {prefix: None}), ("other-kind", {}, {"a": {"kind": "pdf"}}, {"source_id": "a"}),
        ("kind-is-compared-exactly", {}, {"a": {"kind": kind.title()}}, {"source_id": "a"}),
        ("kind-is-padded", {}, {"a": {"kind": kind + " "}}, {"source_id": "a"}),
        ("kind-is-not-text", {}, {"a": {"kind": [kind]}}, {"source_id": "a"}),
        ("kind-is-none", {}, {"a": {"kind": None}}, {"source_id": "a"}),
        ("unknown-source-id", {}, {"b": {"kind": kind}}, {"source_id": "a"}),
        ("source-id-is-padded", {}, {"a": {"kind": kind}}, {"source_id": " a"}),
        ("source-id-is-not-text", {}, {"5": {"kind": kind}}, {"source_id": 5}),
        ("source-id-is-bytes", {}, {"a": {"kind": kind}}, {"source_id": b"a"}),
        ("source-id-is-none", {}, {"None": {"kind": kind}}, {"source_id": None}),
        ("source-id-non-ascii", {}, {"é": {"kind": "pdf"}}, {"source_id": "é"}),
        ("source-id-surrogate", {}, {"\ud800": {}}, {"source_id": "\ud800"}),
        ("empty-metadata", {}, {"a": {"metadata": {}}}, {"source_id": "a"}),
        ("metadata-without-the-profile", {}, {"a": {"metadata": {"other": 1}}}, {"source_id": "a"}),
        ("metadata-key-is-case-sensitive", {}, {"a": {"metadata": {profile.title(): 1, profile.upper(): 2}}}, {"source_id": "a"}),
        ("metadata-key-is-padded", {}, {"a": {"metadata": {" " + profile: 1}}}, {"source_id": "a"}),
        ("metadata-is-none", {}, {"a": {"metadata": None}}, {"source_id": "a"}),
        ("metadata-is-empty-text", {}, {"a": {"metadata": ""}}, {"source_id": "a"}),
        ("metadata-is-zero", {}, {"a": {"metadata": 0}}, {"source_id": "a"}),
        ("metadata-is-false", {}, {"a": {"metadata": False}}, {"source_id": "a"}),
        ("metadata-is-the-profile-name", {}, {"a": {"metadata": profile}}, {"source_id": "a"}),
        ("metadata-is-a-list-of-the-profile-name", {}, {"a": {"metadata": [profile]}}, {"source_id": "a"}),
        ("metadata-is-an-int", {}, {"a": {"metadata": 5}}, {"source_id": "a"}),
        ("metadata-is-a-tuple", {}, {"a": {"metadata": (profile,)}}, {"source_id": "a"}),
        ("block-key-is-case-sensitive", {}, {}, {prefix.title(): {}, prefix.upper(): 1}),
        ("block-key-is-padded", {}, {}, {" " + prefix: {}}),
        ("other-keys", {}, {}, {"x": 1, "source_kind": kind, "kind": kind}),
        ("kind-in-the-frontmatter-is-not-read", {}, {"a": {}}, {"source_id": "a", "kind": kind}),
        ("long-source-id", {}, {"a" * 1_000: {"kind": "pdf"}}, {"source_id": "a" * 1_000}),
    ]
    if settings:
        rows += [
            ("config-without-integrations", {"other": 1}, {"a": {"kind": "codebase_architecture"}}, {"source_id": "a"}),
            ("integrations-is-none", {"integrations": None}, {"a": {"kind": "codebase_architecture"}}, {"source_id": "a"}),
            ("integrations-is-empty", {"integrations": {}}, {"a": {"kind": "codebase_architecture"}}, {"source_id": "a"}),
            ("integrations-is-a-list", {"integrations": ["codebase_analysis"]}, {"a": {"kind": "codebase_architecture"}}, {"source_id": "a"}),
            ("integrations-is-text", {"integrations": "intake_profile"}, {"a": {"kind": "codebase_architecture"}}, {"source_id": "a"}),
            ("integrations-is-an-int", {"integrations": 5}, {"a": {"kind": "codebase_architecture"}}, {"source_id": "a"}),
            ("integrations-is-false", {"integrations": False}, {"a": {"kind": "codebase_architecture"}}, {"source_id": "a"}),
            ("analysis-is-none", {"integrations": {"codebase_analysis": None}}, {"a": {"kind": "codebase_architecture"}}, {"source_id": "a"}),
            ("analysis-is-empty", {"integrations": {"codebase_analysis": {}}}, {"a": {"kind": "codebase_architecture"}}, {"source_id": "a"}),
            ("analysis-without-the-profile", {"integrations": {"codebase_analysis": {"enabled": True}}}, {"a": {"kind": "codebase_architecture"}}, {"source_id": "a"}),
            ("analysis-is-text", {"integrations": {"codebase_analysis": "intake_profile"}}, {"a": {"kind": "codebase_architecture"}}, {"source_id": "a"}),
            ("analysis-is-a-list", {"integrations": {"codebase_analysis": ["intake_profile"]}}, {"a": {"kind": "codebase_architecture"}}, {"source_id": "a"}),
            ("analysis-is-zero", {"integrations": {"codebase_analysis": 0}}, {"a": {"kind": "codebase_architecture"}}, {"source_id": "a"}),
            ("analysis-profile-key-is-case-sensitive", {"integrations": {"codebase_analysis": {"Intake_Profile": 1}}}, {"a": {"kind": "codebase_architecture"}}, {"source_id": "a"}),
            ("profile-set-but-another-kind", {"integrations": {"codebase_analysis": {"intake_profile": 1}}}, {"a": {"kind": "pdf"}}, {"source_id": "a"}),
            ("profile-set-but-no-manifest-entry", {"integrations": {"codebase_analysis": {"intake_profile": 1}}}, {}, {"source_id": "a"}),
            ("profile-set-but-no-source-id", {"integrations": {"codebase_analysis": {"intake_profile": 1}}}, {"a": {"kind": "codebase_architecture"}}, {}),
            ("profile-set-but-kind-is-cased", {"integrations": {"codebase_analysis": {"intake_profile": 1}}}, {"a": {"kind": "Codebase_Architecture"}}, {"source_id": "a"}),
            ("profile-set-but-kind-is-padded", {"integrations": {"codebase_analysis": {"intake_profile": 1}}}, {"a": {"kind": "codebase_architecture "}}, {"source_id": "a"}),
            ("profile-set-but-source-id-is-not-text", {"integrations": {"codebase_analysis": {"intake_profile": 1}}}, {"a": {"kind": "codebase_architecture"}}, {"source_id": ["a"]}),
            ("other-integrations", {"integrations": {"market": {"intake_profile": 1}, "other": {}}}, {"a": {"kind": "codebase_architecture"}}, {"source_id": "a"}),
            ("config-with-other-keys", {"project": {"name": "x"}, "integrations": {"codebase_analysis": {"x": 1}}}, {"a": {"kind": "codebase_architecture"}}, {"source_id": "a"}),
        ]
    return rows


def hook_rows_for(prefix, *, profile, kind):
    return hook_rows(prefix, profile=profile, kind=kind, settings=prefix == "qualified_context")


# ----------------------------------------------------------------------------- check_qualified_packet
QP = "check_qualified_packet"
for slug, config, manifest, front in hook_rows_for("qualified_context", profile="codebase_intake_profile", kind="codebase_architecture"):
    CASES.value(QP, slug, args=[None, config, manifest, front])
CASES.value(QP, "project-root-is-not-read", args=[Path("/ws"), {}, {}, {}])

# A record is a packet subject by its block, by the profile its manifest metadata declares or, for a codebase
# architecture, by the profile the configuration selects; each profile that is not the supported one, and each
# block that does not name it, is refused, and the supported one is refused for lack of the original evidence.
QPROFILE = "qualified_context_packet/v1"
CODEBASE = {"a": {"kind": "codebase_architecture"}}
SELECTED = {"integrations": {"codebase_analysis": {"intake_profile": QPROFILE}}}
for slug, config, manifest, front in (
        ("subject-by-a-block-naming-the-profile", {}, {}, {"qualified_context": {"profile": QPROFILE}}),
        ("subject-by-a-block-naming-another-profile", {}, {}, {"qualified_context": {"profile": "other"}}),
        ("subject-by-an-empty-block", {}, {}, {"qualified_context": {}}),
        ("subject-by-a-block-that-is-false", {}, {}, {"qualified_context": False}),
        ("subject-by-a-block-that-is-text", {}, {}, {"qualified_context": QPROFILE}),
        ("subject-by-metadata-naming-the-profile", {}, {"a": {"metadata": {"codebase_intake_profile": QPROFILE}}}, {"source_id": "a"}),
        ("subject-by-metadata-naming-another-profile", {}, {"a": {"metadata": {"codebase_intake_profile": "other"}}}, {"source_id": "a"}),
        ("subject-by-metadata-naming-nothing", {}, {"a": {"metadata": {"codebase_intake_profile": None}}}, {"source_id": "a"}),
        ("subject-by-the-selected-profile", SELECTED, CODEBASE, {"source_id": "a"}),
        ("subject-by-a-selected-profile-that-is-another", {"integrations": {"codebase_analysis": {"intake_profile": "other"}}}, CODEBASE, {"source_id": "a"}),
        ("subject-by-a-selected-profile-set-to-none", {"integrations": {"codebase_analysis": {"intake_profile": None}}}, CODEBASE, {"source_id": "a"}),
        ("block-and-metadata-agree", {}, {"a": {"metadata": {"codebase_intake_profile": QPROFILE}}},
         {"source_id": "a", "qualified_context": {"profile": QPROFILE}}),
        ("block-and-metadata-disagree", {}, {"a": {"metadata": {"codebase_intake_profile": "other"}}},
         {"source_id": "a", "qualified_context": {"profile": QPROFILE}}),
        ("metadata-and-the-selected-profile-agree", SELECTED, {"a": {"kind": "codebase_architecture", "metadata": {"codebase_intake_profile": QPROFILE}}}, {"source_id": "a"}),
        ("metadata-and-the-selected-profile-disagree", SELECTED, {"a": {"kind": "codebase_architecture", "metadata": {"codebase_intake_profile": "other"}}}, {"source_id": "a"}),
        ("selected-profile-and-block-agree", SELECTED, CODEBASE, {"source_id": "a", "qualified_context": {"profile": QPROFILE}}),
        ("selected-profile-and-block-disagree", SELECTED, CODEBASE, {"source_id": "a", "qualified_context": {}}),
        ("selected-profile-of-another-kind-is-ignored-beside-a-block", SELECTED, {"a": {"kind": "pdf"}}, {"source_id": "a", "qualified_context": {"profile": QPROFILE}}),
        ("selected-profile-of-another-kind-is-not-a-subject", SELECTED, {"a": {"kind": "pdf"}}, {"source_id": "a"})):
    CASES.value(QP, slug, args=[None, config, manifest, front])
CASES.value(QP, "project-root-is-anything", args=[5, {}, {}, {}])
for slug, config, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "integrations", "str"), ("int", 5, "int"),
                           ("tuple", (), "tuple")):
    CASES.refusal(QP, f"config-has-no-get-{slug}", args=[None, config, {}, {}], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard='config.get("integrations")')
for slug, front, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "source_id", "str"), ("int", 5, "int")):
    CASES.refusal(QP, f"frontmatter-has-no-get-{slug}", args=[None, {}, {}, front], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=('frontmatter.get("source_id")', 4),
                  backstop='frontmatter.get("qualified_context")')
for slug, manifest, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "a", "str")):
    CASES.refusal(QP, f"manifest-has-no-get-{slug}", args=[None, {}, manifest, {"source_id": "a"}], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=("manifest_by_id.get(source_id, {})", 2))
for slug, entry, kind in (("none", None, "NoneType"), ("text", "metadata", "str"), ("list", [], "list"), ("int", 5, "int")):
    CASES.refusal(QP, f"manifest-entry-has-no-get-{slug}", args=[None, {}, {"a": entry}, {"source_id": "a"}],
                  raises="builtins.AttributeError", message=NO_GET.format(kind), guard=('record.get("metadata")', 1),
                  backstop=('record.get("kind")', 2))

# ----------------------------------------------------------------------------- check_execution_evidence
EE = "check_execution_evidence"
for slug, config, manifest, front in hook_rows_for("execution_evidence", profile="execution_profile", kind="execution_evidence"):
    CASES.value(EE, slug, args=[None, config, manifest, front])
CASES.value(EE, "config-is-not-read", args=[None, None, {}, {}])
CASES.value(EE, "config-is-anything", args=[None, "x", {"a": {"kind": "pdf"}}, {"source_id": "a"}])
CASES.value(EE, "project-root-is-not-read", args=[Path("/ws"), {}, {}, {}])

# A record is an execution subject by its block, by its manifest kind or by the profile its metadata declares.
# The profile it names, or the kind alone, is refused for lack of the original evidence; any other profile is refused.
EPROFILE = "execution_evidence/v1"
for slug, manifest, front in (
        ("subject-by-a-block-naming-the-profile", {}, {"execution_evidence": {"profile": EPROFILE}}),
        ("subject-by-a-block-naming-another-profile", {}, {"execution_evidence": {"profile": "other"}}),
        ("subject-by-an-empty-block", {}, {"execution_evidence": {}}),
        ("subject-by-a-block-that-is-zero", {}, {"execution_evidence": 0}),
        ("subject-by-a-block-that-is-text", {}, {"execution_evidence": EPROFILE}),
        ("subject-by-the-manifest-kind", {"a": {"kind": "execution_evidence"}}, {"source_id": "a"}),
        ("subject-by-metadata-naming-the-profile", {"a": {"metadata": {"execution_profile": EPROFILE}}}, {"source_id": "a"}),
        ("subject-by-metadata-naming-another-profile", {"a": {"metadata": {"execution_profile": "other"}}}, {"source_id": "a"}),
        ("subject-by-metadata-naming-nothing", {"a": {"metadata": {"execution_profile": None}}}, {"source_id": "a"}),
        ("kind-and-metadata-agree", {"a": {"kind": "execution_evidence", "metadata": {"execution_profile": EPROFILE}}}, {"source_id": "a"}),
        ("kind-and-metadata-disagree", {"a": {"kind": "execution_evidence", "metadata": {"execution_profile": "other"}}}, {"source_id": "a"}),
        ("kind-and-block-disagree", {"a": {"kind": "execution_evidence"}}, {"source_id": "a", "execution_evidence": {"profile": "other"}}),
        ("block-and-metadata-agree", {"a": {"metadata": {"execution_profile": EPROFILE}}}, {"source_id": "a", "execution_evidence": {"profile": EPROFILE}}),
        ("subject-by-the-kind-with-metadata-that-is-not-a-mapping", {"a": {"kind": "execution_evidence", "metadata": ["x"]}}, {"source_id": "a"}),
        ("subject-by-a-block-with-metadata-that-is-not-a-mapping", {"a": {"metadata": "x"}}, {"source_id": "a", "execution_evidence": {"profile": EPROFILE}})):
    CASES.value(EE, slug, args=[None, {}, manifest, front])
for slug, front, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "source_id", "str"), ("int", 5, "int")):
    CASES.refusal(EE, f"frontmatter-has-no-get-{slug}", args=[None, {}, {}, front], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=('frontmatter.get("source_id")', 5),
                  backstop=['frontmatter.get("execution_evidence")'] + (
                      [] if slug == "none" else ["execution.normalized_issues(project_root, config, record, frontmatter)"]))
for slug, manifest, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "a", "str")):
    CASES.refusal(EE, f"manifest-has-no-get-{slug}", args=[None, {}, manifest, {"source_id": "a"}], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=("manifest_by_id.get(source_id, {})", 3))
for slug, entry, kind in (("none", None, "NoneType"), ("text", "metadata", "str"), ("list", [], "list"), ("int", 5, "int")):
    CASES.refusal(EE, f"manifest-entry-has-no-get-{slug}", args=[None, {}, {"a": entry}, {"source_id": "a"}],
                  raises="builtins.AttributeError", message=NO_GET.format(kind), guard=('record.get("metadata")', 2),
                  backstop=('record.get("kind")', 3))

# ----------------------------------------------------------------------------- check_market_evidence
ME = "check_market_evidence"
for slug, config, manifest, front in hook_rows_for("market_evidence", profile="market_profile", kind="market_evidence"):
    CASES.value(ME, slug, args=[None, config, manifest, front])
CASES.value(ME, "config-is-not-read", args=[None, None, {}, {}])
CASES.value(ME, "config-is-anything", args=[None, "x", {"a": {"kind": "pdf"}}, {"source_id": "a"}])
CASES.value(ME, "project-root-is-not-read", args=[Path("/ws"), {}, {}, {}])

# A record is a market subject by its block, by its manifest kind or by the profile its metadata declares.
# The profile it names, or the kind alone, is refused for lack of the original evidence; any other profile is refused.
MPROFILE = "market_evidence/v1"
for slug, manifest, front in (
        ("subject-by-a-block-naming-the-profile", {}, {"market_evidence": {"profile": MPROFILE}}),
        ("subject-by-a-block-naming-another-profile", {}, {"market_evidence": {"profile": "other"}}),
        ("subject-by-an-empty-block", {}, {"market_evidence": {}}),
        ("subject-by-a-block-that-is-zero", {}, {"market_evidence": 0}),
        ("subject-by-a-block-that-is-text", {}, {"market_evidence": MPROFILE}),
        ("subject-by-the-manifest-kind", {"a": {"kind": "market_evidence"}}, {"source_id": "a"}),
        ("subject-by-metadata-naming-the-profile", {"a": {"metadata": {"market_profile": MPROFILE}}}, {"source_id": "a"}),
        ("subject-by-metadata-naming-another-profile", {"a": {"metadata": {"market_profile": "other"}}}, {"source_id": "a"}),
        ("subject-by-metadata-naming-nothing", {"a": {"metadata": {"market_profile": None}}}, {"source_id": "a"}),
        ("kind-and-metadata-agree", {"a": {"kind": "market_evidence", "metadata": {"market_profile": MPROFILE}}}, {"source_id": "a"}),
        ("kind-and-metadata-disagree", {"a": {"kind": "market_evidence", "metadata": {"market_profile": "other"}}}, {"source_id": "a"}),
        ("kind-and-block-disagree", {"a": {"kind": "market_evidence"}}, {"source_id": "a", "market_evidence": {"profile": "other"}}),
        ("block-and-metadata-agree", {"a": {"metadata": {"market_profile": MPROFILE}}}, {"source_id": "a", "market_evidence": {"profile": MPROFILE}}),
        ("subject-by-the-kind-with-metadata-that-is-not-a-mapping", {"a": {"kind": "market_evidence", "metadata": ["x"]}}, {"source_id": "a"})):
    CASES.value(ME, slug, args=[None, {}, manifest, front])
for slug, front, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "source_id", "str"), ("int", 5, "int")):
    CASES.refusal(ME, f"frontmatter-has-no-get-{slug}", args=[None, {}, {}, front], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=('frontmatter.get("source_id")', 6),
                  backstop=['frontmatter.get("market_evidence")'] + (
                      ["market.normalized_issues(project_root, config, record, frontmatter)"] if slug in ("text", "int") else []))
for slug, manifest, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "a", "str")):
    CASES.refusal(ME, f"manifest-has-no-get-{slug}", args=[None, {}, manifest, {"source_id": "a"}], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=("manifest_by_id.get(source_id, {})", 4))
for slug, entry, kind in (("none", None, "NoneType"), ("text", "metadata", "str"), ("list", [], "list"), ("int", 5, "int")):
    CASES.refusal(ME, f"manifest-entry-has-no-get-{slug}", args=[None, {}, {"a": entry}, {"source_id": "a"}],
                  raises="builtins.AttributeError", message=NO_GET.format(kind), guard=('record.get("metadata")', 3),
                  backstop=('record.get("kind")', 4))

# ----------------------------------------------------------------------------- check_usage_evidence
UE = "check_usage_evidence"
for slug, front, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "source_id", "str"), ("int", 5, "int")):
    CASES.refusal(UE, f"frontmatter-has-no-get-{slug}", args=[None, {}, {}, front], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=('frontmatter.get("source_id")', 7))
for slug, manifest, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "a", "str")):
    CASES.refusal(UE, f"manifest-has-no-get-{slug}", args=[None, {}, manifest, {"source_id": "a"}], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=("manifest_by_id.get(source_id, {})", 5))

# The usage validator reads a claim anywhere in the manifest entry, its metadata or provenance, or the frontmatter,
# and refuses it without asking anyone; a record with no claim is refused only where the host configured usage.
# Without a configuration key the validator asks the environment whether the host selected a usage state, so a
# record with no claim and no configuration key is not given a vector.
CONFIGURED = {"evidence_usage": {}}
REVISION = "sha256:" + "1" * 64
OTHER_REVISION = "sha256:" + "2" * 64
for slug, config, manifest, front in (
        ("policy-label-in-the-manifest-entry", {}, {"a": {"usage_policy": {"x": 1}}}, {"source_id": "a"}),
        ("policy-label-in-the-frontmatter", {}, {}, {"usage_policy": 1}),
        ("policy-label-in-the-manifest-metadata", {}, {"a": {"metadata": {"usage_policy": 1}}}, {"source_id": "a"}),
        ("policy-label-in-the-manifest-provenance", {}, {"a": {"provenance": {"usage_policy": 1}}}, {"source_id": "a"}),
        ("policy-label-in-the-frontmatter-metadata", {}, {}, {"metadata": {"usage_policy": 1}}),
        ("policy-label-is-none", {}, {}, {"usage_policy": None}),
        ("policy-label-nested-deeper-is-not-read", CONFIGURED, {}, {"metadata": {"inner": {"usage_policy": 1}}}),
        ("retrieval-denied", {}, {}, {"retrieval_eligible": False}),
        ("retrieval-denied-in-the-manifest-entry", {}, {"a": {"retrieval_eligible": False}}, {"source_id": "a"}),
        ("retrieval-not-a-boolean", {}, {}, {"retrieval_eligible": "yes"}),
        ("retrieval-is-one", {}, {}, {"retrieval_eligible": 1}),
        ("retrieval-is-none", {}, {}, {"retrieval_eligible": None}),
        ("revision-claim-is-not-a-digest", {}, {}, {"usage_revision_id": "x"}),
        ("revision-claim-is-not-text", {}, {}, {"usage_revision_id": 5}),
        ("revision-claims-conflict", {}, {"a": {"usage_revision_id": REVISION}}, {"source_id": "a", "usage_revision_id": OTHER_REVISION}),
        ("revision-claims-conflict-through-metadata", {}, {"a": {"metadata": {"usage_revision_id": REVISION}}},
         {"source_id": "a", "provenance": {"usage_revision_id": OTHER_REVISION}}),
        ("several-reasons-come-sorted", {}, {}, {"retrieval_eligible": False, "usage_policy": 1, "usage_revision_id": "x"}),
        ("reasons-are-listed-once", {}, {"a": {"usage_policy": 1}}, {"source_id": "a", "usage_policy": 2}),
        ("reasons-win-over-the-configuration", CONFIGURED, {}, {"usage_policy": 1}),
        ("retrieval-denied-in-a-configured-workspace", CONFIGURED, {}, {"retrieval_eligible": False}),
        ("configured-record-with-no-claim", CONFIGURED, {}, {}),
        ("configured-record-with-a-manifest-entry", CONFIGURED, {"a": {"kind": "pdf"}}, {"source_id": "a"}),
        ("configured-by-a-key-set-to-none", {"evidence_usage": None}, {}, {}),
        ("configured-record-allowing-retrieval", CONFIGURED, {}, {"retrieval_eligible": True}),
        ("configured-record-with-one-revision-claimed-twice", CONFIGURED, {"a": {"usage_revision_id": REVISION}},
         {"source_id": "a", "usage_revision_id": REVISION}),
        ("configured-record-with-a-revision", CONFIGURED, {}, {"usage_revision_id": REVISION}),
        ("configured-record-with-another-use-denied", CONFIGURED, {}, {"export_eligible": False}),
        ("configured-record-with-a-market-block", CONFIGURED, {}, {"market_evidence": {}})):
    CASES.value(UE, slug, args=[None, config, manifest, front])

# ----------------------------------------------------------------------------- packet_validator_remediation
PR = "packet_validator_remediation"
for reason in ("packet_validator_missing", "packet_validator_version_mismatch", "packet_validator_code_mismatch"):
    CASES.value(PR, f"unusable-installation-{reason.replace('_', '-')}", args=[reason])
for slug, reason in (("empty", ""), ("other-reason", "packet_validator_invalid"), ("upper", "PACKET_VALIDATOR_MISSING"),
                     ("padded", " packet_validator_missing"), ("trailing-lf", "packet_validator_missing\n"),
                     ("prefix-only", "packet_validator"), ("longer", "packet_validator_missing_x"), ("non-ascii", "packet_validator_missíng"),
                     ("surrogate", "\ud800"), ("crlf", "a\r\nb"), ("none", None), ("int", 5), ("bytes", b"packet_validator_missing"),
                     ("tuple", ("packet_validator_missing",)), ("long", "x" * 1_000), ("a-sentence", "the packet validator is missing")):
    CASES.value(PR, f"other-{slug}", args=[reason])
CASES.value(PR, "other-set-is-hashed-as-a-frozenset", args=[{"packet_validator_missing"}])
CASES.value(PR, "other-empty-set", args=[set()])
for slug, reason, kind in (("list", ["packet_validator_missing"], "list"), ("dict", {"a": 1}, "dict")):
    CASES.refusal(PR, f"unhashable-{slug}", args=[reason], raises="builtins.TypeError",
                  message=f"cannot use '{kind}' as a set element (unhashable type: '{kind}')",
                  guard="reason in PACKET_VALIDATOR_UNAVAILABLE")

# ----------------------------------------------------------------------------- validate_document
# A record whose source id is not usable text gets no check of a sidecar or of the manifest that could read anything, so
# every check can be seen at its place in the order, and each dispatch to a validator module with it.
VD = "validate_document"


def validate(slug, front, *, text=FULL_BODY, config=None, manifest=None):
    CASES.value(VD, slug, args=[RECORD, front, text], kwargs={"manifest_by_id": {} if manifest is None else manifest, "normalized_root": ROOT,
                                                               "project_root": None, "config": config})


NO_ID = {"source_id": KEY_REMOVED}
validate("record-with-no-source-id", frontmatter(**NO_ID), config=CONFIGURED)
validate("record-with-a-blank-source-id", frontmatter(source_id="  "), config=CONFIGURED)
validate("record-with-a-source-id-that-is-not-text", frontmatter(source_id=5), config=CONFIGURED)
validate("no-configuration-given", frontmatter(**NO_ID, retrieval_eligible=False))
validate("empty-configuration-given", frontmatter(**NO_ID, retrieval_eligible=False), config={})
validate("host-capture-block", frontmatter(**NO_ID, host_capture={}), config=CONFIGURED)
validate("host-capture-method", frontmatter(**NO_ID, extraction_method="host_text"), config=CONFIGURED)
validate("qualified-context-block", frontmatter(**NO_ID, qualified_context={"profile": QPROFILE}), config=CONFIGURED)
validate("execution-evidence-block", frontmatter(**NO_ID, execution_evidence={"profile": EPROFILE}), config=CONFIGURED)
validate("market-evidence-block", frontmatter(**NO_ID, market_evidence={"profile": MPROFILE}), config=CONFIGURED)
validate("usage-claim", frontmatter(**NO_ID, usage_policy=1))
validate("every-validator-in-turn", frontmatter(**NO_ID, host_capture={}, qualified_context={}, execution_evidence={}, market_evidence={},
                                                usage_policy=1))
validate("validators-then-the-format-the-sections-and-the-warnings",
         frontmatter(**NO_ID, normalized_format=99, host_capture={}, qualified_context={}, execution_evidence={}, market_evidence={},
                     usage_policy=1, parse_warnings=["lost a table"]),
         text=body("Citation Metadata"), config=CONFIGURED)
validate("parse-warnings-the-body-does-not-list", frontmatter(**NO_ID, parse_warnings=["lost a table"]), config=CONFIGURED)
validate("rendered-coverage-that-is-not-a-block", frontmatter(**NO_ID, rendered_coverage=5), config=CONFIGURED)
validate("structured-view-block-without-a-source-id", frontmatter(**NO_ID, structured_view={}), config=CONFIGURED)
validate("manifest-is-not-read-without-a-source-id", frontmatter(**NO_ID), manifest={"a": {"kind": "host_capture", "raw_paths": ["x"]}}, config=CONFIGURED)

# With no project root and no usable source id the original evidence of every profile is out of reach, so a record that claims one
# is refused for lack of it (``..._original_context_required``), a block that names another profile is refused as unsupported, and a
# claim that is not a block is no claim. The workspace is configured for usage, so that the usage validator, which asks the
# environment whether the host selected a usage state when there is neither a configuration nor a usage claim, asks nothing; the
# records that make a usage claim are seen without a configuration as well.
for slug, extra in (
        ("qualified-context-naming-the-profile", {"qualified_context": {"profile": QPROFILE}}),
        ("qualified-context-naming-another-profile", {"qualified_context": {"profile": "other"}}),
        ("qualified-context-block-that-is-empty", {"qualified_context": {}}),
        ("qualified-context-that-is-text", {"qualified_context": QPROFILE}),
        ("qualified-context-set-to-none", {"qualified_context": None}),
        ("execution-evidence-naming-the-profile", {"execution_evidence": {"profile": EPROFILE}}),
        ("execution-evidence-naming-another-profile", {"execution_evidence": {"profile": "other"}}),
        ("execution-evidence-block-that-is-empty", {"execution_evidence": {}}),
        ("execution-evidence-that-is-zero", {"execution_evidence": 0}),
        ("execution-evidence-set-to-none", {"execution_evidence": None}),
        ("market-evidence-naming-the-profile", {"market_evidence": {"profile": MPROFILE}}),
        ("market-evidence-naming-another-profile", {"market_evidence": {"profile": "other"}}),
        ("market-evidence-block-that-is-empty", {"market_evidence": {}}),
        ("market-evidence-set-to-none", {"market_evidence": None}),
        ("host-capture-set-to-none", {"host_capture": None}),
        ("host-capture-that-is-text", {"host_capture": "x"}),
        ("host-capture-method-in-another-case", {"extraction_method": "Host_Text"}),
        ("another-extraction-method", {"extraction_method": "pdf_text"}),
        ("usage-policy-label", {"usage_policy": {}}),
        ("usage-retrieval-denied", {"retrieval_eligible": False}),
        ("usage-retrieval-allowed", {"retrieval_eligible": True}),
        ("usage-revision-that-is-not-a-digest", {"usage_revision_id": "x"}),
        ("usage-revision-digest", {"usage_revision_id": REVISION}),
        ("every-block-names-another-profile", {"qualified_context": {"profile": "other"}, "execution_evidence": {"profile": "other"},
                                               "market_evidence": {"profile": "other"}, "host_capture": {}}),
        ("every-block-names-its-profile", {"qualified_context": {"profile": QPROFILE}, "execution_evidence": {"profile": EPROFILE},
                                           "market_evidence": {"profile": MPROFILE}, "host_capture": {}, "extraction_method": "host_text"})):
    validate(slug, frontmatter(**NO_ID, **extra), config=CONFIGURED)
    if slug in ("usage-policy-label", "usage-retrieval-denied", "usage-revision-that-is-not-a-digest"):
        validate(f"{slug}-without-configuration", frontmatter(**NO_ID, **extra))
# Falsy configurations are the same as none; one that is not a mapping is refused where the first validator that reads it does.
for slug, config in (("false", False), ("zero", 0), ("empty-text", ""), ("empty-list", [])):
    validate(f"configuration-that-is-{slug}", frontmatter(**NO_ID, qualified_context={"profile": QPROFILE}, usage_policy=1), config=config)
for slug, config, kind in (("list", [1], "list"), ("text", "integrations", "str"), ("int", 5, "int"), ("tuple", (1,), "tuple"), ("true", True, "bool")):
    CASES.refusal(VD, f"configuration-has-no-get-{slug}", args=[RECORD, frontmatter(**NO_ID), FULL_BODY],
                  kwargs={"manifest_by_id": {}, "normalized_root": ROOT, "project_root": None, "config": config},
                  raises="builtins.AttributeError", message=NO_GET.format(kind), guard='config.get("integrations")')
# Neither the record's path nor the normalized directory is looked at without a usable source id.
CASES.value(VD, "path-and-directory-are-not-read-without-a-source-id", args=[None, frontmatter(**NO_ID, usage_policy=1), FULL_BODY],
            kwargs={"manifest_by_id": None, "normalized_root": None, "project_root": None, "config": None})
CASES.value(VD, "project-root-is-not-read-without-a-source-id", args=[RECORD, frontmatter(**NO_ID), FULL_BODY],
            kwargs={"manifest_by_id": {}, "normalized_root": ROOT, "project_root": Path("/ws"), "config": CONFIGURED})
CASES.value(VD, "keyword-arguments-in-another-order", args=[RECORD, frontmatter(**NO_ID), FULL_BODY],
            kwargs={"config": CONFIGURED, "project_root": None, "normalized_root": ROOT, "manifest_by_id": {}})
for slug, text, reason in (("none", None, "expected string or bytes-like object, got 'NoneType'"),
                           ("bytes", b"## A", "cannot use a string pattern on a bytes-like object")):
    CASES.refusal(VD, f"body-is-{slug}", args=[RECORD, frontmatter(**NO_ID), text],
                  kwargs={"manifest_by_id": {}, "normalized_root": ROOT, "project_root": None, "config": CONFIGURED},
                  raises="builtins.TypeError", message=reason, guard=("_SECTION_HEADING_RE.finditer(body)", 1))

# ----------------------------------------------------------------------------- names that touch the outside
CASES.exclude("validate_record", "effectful: reads the record file from disk before it checks anything; it, the sidecar branches and the manifest agreement are checked by tests/test_normalized_record_files.py, which writes the files")

CASES.unreached("def _check_sidecar_file(", "effectful: reads the sidecar file from disk; only the structured-view check calls it, "
                                            "once a declared path names the record's own sidecar")
CASES.unreached("def _resolved(", "effectful: resolves a path on the file system; only the manifest check calls it, after its argument checks")
CASES.unreached("def _check_raw_paths(", "excluded: check_manifest_agreement calls it only on a line declared unreached, after it has resolved the record's path on the file system")
CASES.unreached("def _check_fingerprint(", "excluded: check_manifest_agreement calls it only on a line declared unreached, after it has resolved the record's path on the file system")
CASES.unreached(("return [", 27), "effectful: reached only when the record's sidecar file exists, which is a question put to the file system")
CASES.unreached("return _check_sidecar_file(expected, block, declared_path, path)",
                "effectful: every declared path that names the record's own sidecar goes on to read it")
CASES.unreached(("return None", 12), "effectful: a declared path that names the record's own sidecar is followed at once by reading it")
CASES.unreached("if _resolved(path) != _resolved(expected_path):", "effectful: resolves the record's path and the expected path on the file system")
CASES.unreached("record = manifest_by_id.get(source_id)", "effectful: follows the resolution of the record's path on the file system")
CASES.unreached("if record is None:", "effectful: follows the resolution of the record's path on the file system")
CASES.unreached("violations.extend(_check_raw_paths(frontmatter, record))", "effectful: follows the resolution of the record's path on the file system")
CASES.unreached("violations.extend(_check_fingerprint(frontmatter, record))", "effectful: follows the resolution of the record's path on the file system")
CASES.unreached(("return violations", 8), "effectful: follows the resolution of the record's path on the file system")
