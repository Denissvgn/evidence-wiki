"""Conformance cases for ``_normalized_contract``: inputs and the intended outcome of each.

Splitting a record and the checks of its frontmatter, format version, sections, parse
warnings, rendered coverage, structured-view block and manifest entry are defined in
``_core_records`` and only passed on here; their vectors are in that stem's file, and the
ledger below retires them here. What stays is what needs a workspace or a sibling script:
the record and sidecar paths, the sidecar and manifest checks, the validator hooks and the
entry point that runs them all. The record checks return lists of ``Violation`` objects rather than raising, so almost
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

from pathlib import Path, PurePosixPath, PureWindowsPath

from tests._conformance_cases import Cases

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
CASES.constant("STRUCTURED_VIEW_SUFFIX")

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
                  message=NO_GET.format(kind), guard="normalizer_name(frontmatter)")

# ----------------------------------------------------------------------------- check_structured_view
GOOD_VIEW = {"path": "sources/normalized/a.structured.json", "content_hash": HASH}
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
CASES.value("check_host_capture", "source-id-non-ascii", args=[None, {"é": {"kind": "pdf"}}, {"source_id": "é"}, ""])
CASES.value("check_host_capture", "source-id-surrogate", args=[None, {"\ud800": {}}, {"source_id": "\ud800"}, ""])
CASES.value("check_host_capture", "other-keys-do-not-matter", args=[None, {}, {"host_capture_note": 1, "extraction": "host_text", "x": None}, ""])
CASES.value("check_host_capture", "similar-key", args=[None, {}, {"Host_Capture": {}, "host-capture": {}}, ""])
CASES.value("check_host_capture", "arguments-that-are-not-read", args=[5, {}, {}, None])
for slug, front, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "source_id", "str")):
    CASES.refusal("check_host_capture", f"frontmatter-has-no-get-{slug}", args=[None, {}, front, ""], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=("_manifest_entry(manifest_by_id, frontmatter)", 1))
for slug, manifest, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "a", "str")):
    CASES.refusal("check_host_capture", f"manifest-has-no-get-{slug}", args=[None, manifest, {"source_id": "a"}, ""],
                  raises="builtins.AttributeError", message=NO_GET.format(kind), guard=("_manifest_entry(manifest_by_id, frontmatter)", 1))
for slug, entry, kind in (("none", None, "NoneType"), ("text", "kind", "str"), ("list", [], "list"), ("int", 5, "int")):
    CASES.refusal("check_host_capture", f"manifest-entry-has-no-get-{slug}", args=[None, {"a": entry}, {"source_id": "a"}, ""],
                  raises="builtins.AttributeError", message=NO_GET.format(kind), guard="_core_records.declares_host_capture(record, frontmatter)",
                  backstop="owner.normalized_issues(project_root, record, frontmatter, body)")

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
# A padded id reaches its entry by the stripped id, as the manifest-entry check finds it; a blank one reaches none.
CASES.value(HC, "subject-through-a-padded-source-id", args=[None, {"a": {"kind": "host_capture"}}, {"source_id": " a\n"}, ""])
# Padding str.strip removes but ASCII whitespace does not include still reaches the entry.
CASES.value(HC, "subject-through-a-unit-separator-padded-source-id", args=[None, {"a": {"kind": "host_capture"}}, {"source_id": "a\x1f"}, ""])
CASES.value(HC, "blank-source-id-reaches-no-entry", args=[None, {" ": {"kind": "host_capture"}, "": {"kind": "host_capture"}}, {"source_id": " "}, ""])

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
        # A padded id now resolves to its entry: kept only where that entry declares no profile without the setting.
        *([("source-id-is-padded", {}, {"a": {"kind": kind}}, {"source_id": " a"})] if settings else []),
        # A blank id names no entry, even one the manifest files under that key or under the empty key. The packet
        # gate leaves this row alone either way without its setting, so its blank case is a vector of its own.
        ("source-id-is-blank", {}, {" ": {"kind": kind}, "": {"kind": kind}}, {"source_id": " "}),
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
CASES.value(QP, "blank-source-id-reaches-no-entry", args=[None, {"integrations": {"codebase_analysis": {"intake_profile": 1}}},
                                                          {" ": {"kind": "codebase_architecture"}, "": {"kind": "codebase_architecture"}},
                                                          {"source_id": " "}])
CASES.value(QP, "subject-through-a-padded-source-id", args=[None, {"integrations": {"codebase_analysis": {"intake_profile": 1}}},
                                                            {"a": {"kind": "codebase_architecture"}}, {"source_id": "a "}])
for slug, config, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "integrations", "str"), ("int", 5, "int"),
                           ("tuple", (), "tuple")):
    CASES.refusal(QP, f"config-has-no-get-{slug}", args=[None, config, {}, {}], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard="_core_records.declares_qualified_packet(config, record, frontmatter)",
                  backstop=("normalized_issues(project_root, config, record, frontmatter)", 1))
for slug, front, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "source_id", "str"), ("int", 5, "int")):
    CASES.refusal(QP, f"frontmatter-has-no-get-{slug}", args=[None, {}, {}, front], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=("_manifest_entry(manifest_by_id, frontmatter)", 2))
for slug, manifest, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "a", "str")):
    CASES.refusal(QP, f"manifest-has-no-get-{slug}", args=[None, {}, manifest, {"source_id": "a"}], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=("_manifest_entry(manifest_by_id, frontmatter)", 2))
for slug, entry, kind in (("none", None, "NoneType"), ("text", "metadata", "str"), ("list", [], "list"), ("int", 5, "int")):
    CASES.refusal(QP, f"manifest-entry-has-no-get-{slug}", args=[None, {}, {"a": entry}, {"source_id": "a"}],
                  raises="builtins.AttributeError", message=NO_GET.format(kind), guard="_core_records.declares_qualified_packet(config, record, frontmatter)",
                  backstop=("normalized_issues(project_root, config, record, frontmatter)", 1))

# ----------------------------------------------------------------------------- check_execution_evidence
EE = "check_execution_evidence"
for slug, config, manifest, front in hook_rows_for("execution_evidence", profile="execution_profile", kind="execution_evidence"):
    CASES.value(EE, slug, args=[None, config, manifest, front])
CASES.value(EE, "config-is-not-read", args=[None, None, {}, {}])
CASES.value(EE, "config-is-anything", args=[None, "x", {"a": {"kind": "pdf"}}, {"source_id": "a"}])
CASES.value(EE, "subject-through-a-padded-source-id", args=[None, {}, {"a": {"kind": "execution_evidence"}}, {"source_id": "\ta"}])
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
                  message=NO_GET.format(kind), guard=("_manifest_entry(manifest_by_id, frontmatter)", 3))
for slug, manifest, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "a", "str")):
    CASES.refusal(EE, f"manifest-has-no-get-{slug}", args=[None, {}, manifest, {"source_id": "a"}], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=("_manifest_entry(manifest_by_id, frontmatter)", 3))
for slug, entry, kind in (("none", None, "NoneType"), ("text", "metadata", "str"), ("list", [], "list"), ("int", 5, "int")):
    CASES.refusal(EE, f"manifest-entry-has-no-get-{slug}", args=[None, {}, {"a": entry}, {"source_id": "a"}],
                  raises="builtins.AttributeError", message=NO_GET.format(kind), guard="_core_records.declares_execution_evidence(record, frontmatter)",
                  backstop="execution.normalized_issues(project_root, config, record, frontmatter)")

# ----------------------------------------------------------------------------- check_market_evidence
ME = "check_market_evidence"
for slug, config, manifest, front in hook_rows_for("market_evidence", profile="market_profile", kind="market_evidence"):
    CASES.value(ME, slug, args=[None, config, manifest, front])
CASES.value(ME, "config-is-not-read", args=[None, None, {}, {}])
CASES.value(ME, "config-is-anything", args=[None, "x", {"a": {"kind": "pdf"}}, {"source_id": "a"}])
CASES.value(ME, "subject-through-a-padded-source-id", args=[None, {}, {"a": {"kind": "market_evidence"}}, {"source_id": " a"}])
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
                  message=NO_GET.format(kind), guard=("_manifest_entry(manifest_by_id, frontmatter)", 4))
for slug, manifest, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "a", "str")):
    CASES.refusal(ME, f"manifest-has-no-get-{slug}", args=[None, {}, manifest, {"source_id": "a"}], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=("_manifest_entry(manifest_by_id, frontmatter)", 4))
for slug, entry, kind in (("none", None, "NoneType"), ("text", "metadata", "str"), ("list", [], "list"), ("int", 5, "int")):
    CASES.refusal(ME, f"manifest-entry-has-no-get-{slug}", args=[None, {}, {"a": entry}, {"source_id": "a"}],
                  raises="builtins.AttributeError", message=NO_GET.format(kind), guard="_core_records.declares_market_evidence(record, frontmatter)",
                  backstop="market.normalized_issues(project_root, config, record, frontmatter)")

# ----------------------------------------------------------------------------- check_usage_evidence
UE = "check_usage_evidence"
for slug, front, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "source_id", "str"), ("int", 5, "int")):
    CASES.refusal(UE, f"frontmatter-has-no-get-{slug}", args=[None, {}, {}, front], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=("_manifest_entry(manifest_by_id, frontmatter)", 5))
for slug, manifest, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "a", "str")):
    CASES.refusal(UE, f"manifest-has-no-get-{slug}", args=[None, {}, manifest, {"source_id": "a"}], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=("_manifest_entry(manifest_by_id, frontmatter)", 5))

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
        ("retrieval-denied-in-the-entry-of-a-padded-source-id", {}, {"a": {"retrieval_eligible": False}}, {"source_id": "a\n"}),
        ("blank-source-id-reaches-no-entry", CONFIGURED, {" ": {"retrieval_eligible": False}, "": {"retrieval_eligible": False}}, {"source_id": " "}),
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
                  raises="builtins.AttributeError", message=NO_GET.format(kind), guard="_core_records.declares_qualified_packet(config, record, frontmatter)",
                  backstop=("normalized_issues(project_root, config, record, frontmatter)", 1))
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
                  raises="builtins.TypeError", message=reason, guard="check_sections(body)")

# ----------------------------------------------------------------------------- names that touch the outside
CASES.exclude("validate_record", "effectful: reads the record file from disk before it checks anything; it, the sidecar branches and the manifest agreement are checked by tests/test_normalized_record_files.py, which writes the files")

CASES.unreached("def _check_sidecar_file(", "effectful: reads the sidecar file from disk; only the structured-view check calls it, "
                                            "once a declared path names the record's own sidecar")
CASES.unreached("def _resolved(", "effectful: resolves a path on the file system; only the manifest check calls it, after its argument checks")
CASES.unreached(("return [", 1), "effectful: reached only when the record's sidecar file exists, which is a question put to the file system")
CASES.unreached("return _check_sidecar_file(expected, block, declared_path, path)",
                "effectful: every declared path that names the record's own sidecar goes on to read it")
CASES.unreached("return None", "effectful: a declared path that names the record's own sidecar is followed at once by reading it")
CASES.unreached("violations.extend(_core_records.check_manifest_entry(frontmatter, manifest_by_id))", "effectful: follows the resolution of the record's path on the file system")
CASES.unreached("if _resolved(path) != _resolved(expected_path):", "effectful: resolves the record's path and the expected path on the file system")
CASES.unreached(("return violations", 2), "effectful: follows the resolution of the record's path on the file system")

# ----------------------------------------------------------------------------- names defined in _core_records
CASES.exclude("Violation", "defined-in: _core_records")
CASES.exclude("split_record", "defined-in: _core_records")
CASES.exclude("effective_format_version", "defined-in: _core_records")
CASES.exclude("normalizer_name", "defined-in: _core_records")
CASES.exclude("is_native_record", "defined-in: _core_records")
CASES.exclude("check_frontmatter", "defined-in: _core_records")
CASES.exclude("check_format_version", "defined-in: _core_records")
CASES.exclude("section_order", "defined-in: _core_records")
CASES.exclude("section_body", "defined-in: _core_records")
CASES.exclude("check_sections", "defined-in: _core_records")
CASES.exclude("check_parse_warnings", "defined-in: _core_records")
CASES.exclude("validate_rendered_coverage_block", "defined-in: _core_records")
CASES.exclude("check_rendered_coverage", "defined-in: _core_records")
CASES.exclude("validate_structured_payload", "defined-in: _core_records")
CASES.exclude("validate_structured_view_block", "defined-in: _core_records")
CASES.exclude("NORMALIZED_FORMAT_VERSION", "defined-in: _core_records")
CASES.exclude("ACCEPTED_NORMALIZED_FORMATS", "defined-in: _core_records")
CASES.exclude("LEGACY_NORMALIZED_FORMAT_VERSION", "defined-in: _core_records")
CASES.exclude("NATIVE_NORMALIZER_NAMES", "defined-in: _core_records")
CASES.exclude("RECORD_TYPE", "defined-in: _core_records")
CASES.exclude("ALLOWED_STATUSES", "defined-in: _core_records")
CASES.exclude("REQUIRED_SECTIONS", "defined-in: _core_records")
CASES.exclude("PARSE_WARNINGS_SECTION", "defined-in: _core_records")
CASES.exclude("FRONTMATTER_MISSING", "defined-in: _core_records")
CASES.exclude("FRONTMATTER_INVALID", "defined-in: _core_records")
CASES.exclude("FORMAT_VERSION_UNSUPPORTED", "defined-in: _core_records")
CASES.exclude("SECTIONS_INVALID", "defined-in: _core_records")
CASES.exclude("MANIFEST_MISMATCH", "defined-in: _core_records")
CASES.exclude("WARNINGS_INCONSISTENT", "defined-in: _core_records")
CASES.exclude("RENDERED_COVERAGE_INVALID", "defined-in: _core_records")
CASES.exclude("STRUCTURED_VIEW_INVALID", "defined-in: _core_records")
CASES.exclude("QUALIFIED_PACKET_INVALID", "defined-in: _core_records")
CASES.exclude("EXECUTION_EVIDENCE_INVALID", "defined-in: _core_records")
CASES.exclude("MARKET_EVIDENCE_INVALID", "defined-in: _core_records")
CASES.exclude("USAGE_EVIDENCE_INVALID", "defined-in: _core_records")
CASES.exclude("HOST_CAPTURE_INVALID", "defined-in: _core_records")
CASES.exclude("VIOLATION_CODES", "defined-in: _core_records")
CASES.exclude("ADAPTER_EXTRACTION_METHOD", "defined-in: _core_records")
CASES.exclude("RENDERED_COVERAGE_KEYS", "defined-in: _core_records")
CASES.exclude("RENDERED_COVERAGE_SECTION_KEYS", "defined-in: _core_records")
CASES.exclude("RENDERED_COVERAGE_RATIO_TOLERANCE", "defined-in: _core_records")
CASES.exclude("STRUCTURED_VIEW_KEYS", "defined-in: _core_records")
CASES.exclude("STRUCTURED_VIEW_MAX_DEPTH", "defined-in: _core_records")
CASES.exclude("CONTENT_HASH_RE", "defined-in: _core_records")
CASES.exclude("CONTRACT_DOCUMENT", "defined-in: _core_records")
CASES.exclude("DEFAULT_REMEDIATION", "defined-in: _core_records")

# ----------------------------------------------------------------------------- ledger
# Splitting, frontmatter, format, section, warning, coverage and structured-view checks moved to
# _core_records. Their vectors went with it, under the same ids.
MOVED = "moved to _core_records with the code it covers"
for vector_id in (
    "NORMALIZED_FORMAT_VERSION:value",
    "ACCEPTED_NORMALIZED_FORMATS:value",
    "LEGACY_NORMALIZED_FORMAT_VERSION:value",
    "NATIVE_NORMALIZER_NAMES:value",
    "RECORD_TYPE:value",
    "ALLOWED_STATUSES:value",
    "REQUIRED_SECTIONS:value",
    "PARSE_WARNINGS_SECTION:value",
    "FRONTMATTER_MISSING:value",
    "FRONTMATTER_INVALID:value",
    "FORMAT_VERSION_UNSUPPORTED:value",
    "SECTIONS_INVALID:value",
    "MANIFEST_MISMATCH:value",
    "WARNINGS_INCONSISTENT:value",
    "RENDERED_COVERAGE_INVALID:value",
    "STRUCTURED_VIEW_INVALID:value",
    "QUALIFIED_PACKET_INVALID:value",
    "EXECUTION_EVIDENCE_INVALID:value",
    "MARKET_EVIDENCE_INVALID:value",
    "USAGE_EVIDENCE_INVALID:value",
    "HOST_CAPTURE_INVALID:value",
    "VIOLATION_CODES:value",
    "ADAPTER_EXTRACTION_METHOD:value",
    "RENDERED_COVERAGE_KEYS:value",
    "RENDERED_COVERAGE_SECTION_KEYS:value",
    "RENDERED_COVERAGE_RATIO_TOLERANCE:value",
    "STRUCTURED_VIEW_KEYS:value",
    "STRUCTURED_VIEW_MAX_DEPTH:value",
    "CONTENT_HASH_RE:value",
    "CONTRACT_DOCUMENT:value",
    "DEFAULT_REMEDIATION:value",
    "Violation:code-and-message",
    "Violation:every-field",
    "Violation:by-keyword",
    "Violation:fields-are-not-checked",
    "Violation:non-ascii-and-surrogate",
    "Violation:default-remediation-is-the-contract-text",
    "Violation.to_dict:defaults",
    "Violation.to_dict:every-field",
    "Violation.to_dict:non-text-fields-are-kept",
    "Violation.to_dict:non-ascii-and-surrogate",
    "split_record:empty-text",
    "split_record:no-frontmatter",
    "split_record:blank-first-line",
    "split_record:bom-before-delimiter",
    "split_record:zero-width-space-before",
    "split_record:four-dashes-open",
    "split_record:two-dashes-open",
    "split_record:dashes-and-text-open",
    "split_record:yaml-document-start-comment",
    "split_record:text-before-delimiter",
    "split_record:space-before-open",
    "split_record:space-after-open",
    "split_record:tab-after-open",
    "split_record:space-around-close",
    "split_record:no-break-space-after-open",
    "split_record:line-separator-after-open",
    "split_record:form-feed-after-close",
    "split_record:vertical-tab-after-open",
    "split_record:lf",
    "split_record:crlf",
    "split_record:cr",
    "split_record:mixed-line-ends",
    "split_record:cr-cr-lf",
    "split_record:crlf-delimiter-with-spaces",
    "split_record:lone-cr-in-value",
    "split_record:crlf-in-quoted-value",
    "split_record:trailing-cr-only",
    "split_record:next-line-character",
    "split_record:unicode-line-separator-in-body",
    "split_record:close-without-final-newline",
    "split_record:close-with-final-newline",
    "split_record:empty-body",
    "split_record:body-starts-at-once",
    "split_record:four-dash-line-is-not-closing",
    "split_record:rule-in-body",
    "split_record:dash-prefixed-value",
    "split_record:rule-in-literal-block",
    "split_record:second-delimiter-is-first-close",
    "split_record:open-only",
    "split_record:open-and-lf",
    "split_record:open-and-crlf",
    "split_record:open-and-yaml",
    "split_record:open-and-yaml-no-final-newline",
    "split_record:only-dash-lines-after-open",
    "split_record:space-only-closing-lookalike",
    "split_record:empty-mapping-text",
    "split_record:whitespace-only",
    "split_record:comment-only",
    "split_record:null",
    "split_record:tilde",
    "split_record:empty-flow-mapping",
    "split_record:document-end-marker",
    "split_record:typical",
    "split_record:duplicate-keys-last-wins",
    "split_record:key-order-is-kept",
    "split_record:date",
    "split_record:timestamp",
    "split_record:numbers",
    "split_record:special-floats",
    "split_record:booleans-and-null",
    "split_record:quoted-numbers",
    "split_record:nested",
    "split_record:multiline-strings",
    "split_record:non-string-keys",
    "split_record:python-tuple-tag",
    "split_record:space-only-lines",
    "split_record:tab-inside-quoted-value",
    "split_record:tab-in-comment",
    "split_record:anchor-and-alias",
    "split_record:merge-key",
    "split_record:binary-and-set",
    "split_record:ordered-pairs",
    "split_record:non-ascii",
    "split_record:escaped-lone-surrogate",
    "split_record:tab-in-value",
    "split_record:tab-after-key-indentation",
    "split_record:yaml-directive-text",
    "split_record:long-value",
    "split_record:many-keys",
    "split_record:long-body",
    "split_record:sequence",
    "split_record:flow-sequence",
    "split_record:scalar",
    "split_record:integer",
    "split_record:true",
    "split_record:empty-string",
    "split_record:float",
    "split_record:quoted-scalar",
    "split_record:date-scalar",
    "split_record:sequence-of-mappings",
    "split_record:document-separator-twice-in-text",
    "split_record:unclosed-flow",
    "split_record:nested-mapping-on-one-line",
    "split_record:unterminated-quote",
    "split_record:missing-key",
    "split_record:bad-indentation",
    "split_record:undefined-alias",
    "split_record:python-object-tag",
    "split_record:unknown-tag",
    "split_record:unhashable-key",
    "split_record:nul-character",
    "split_record:lone-surrogate-in-body",
    "split_record:control-character",
    "split_record:directive-without-document",
    "split_record:tab-indented-mapping",
    "split_record:block-mapping-in-flow",
    "split_record:duplicate-anchor-then-bad",
    "split_record:invalid-after-long-valid-prefix",
    "split_record:invalid-body-is-returned",
    "split_record:non-ascii-in-error-line",
    "split_record:multiple-lines-in-error-mark",
    "split_record:tab-and-lone-colon",
    "split_record:not-text-none",
    "split_record:not-text-int",
    "split_record:not-text-list",
    "split_record:not-text-bytes",
    "effective_format_version:absent",
    "effective_format_version:one",
    "effective_format_version:zero",
    "effective_format_version:two",
    "effective_format_version:negative",
    "effective_format_version:large",
    "effective_format_version:true",
    "effective_format_version:false",
    "effective_format_version:float",
    "effective_format_version:float-fraction",
    "effective_format_version:text",
    "effective_format_version:empty-text",
    "effective_format_version:none",
    "effective_format_version:list",
    "effective_format_version:mapping",
    "effective_format_version:decimal",
    "effective_format_version:bytes",
    "effective_format_version:other-keys-are-ignored",
    "effective_format_version:similar-key",
    "effective_format_version:padded-key",
    "effective_format_version:empty-list-is-not-a-mapping",
    "effective_format_version:empty-text-is-not-a-mapping",
    "effective_format_version:empty-tuple",
    "effective_format_version:not-iterable-none",
    "effective_format_version:not-iterable-int",
    "effective_format_version:not-iterable-float",
    "effective_format_version:not-iterable-bool",
    "effective_format_version:has-no-get-list",
    "effective_format_version:has-no-get-text",
    "effective_format_version:has-no-get-tuple",
    "effective_format_version:has-no-get-set",
    "normalizer_name:plain",
    "normalizer_name:stripped",
    "normalizer_name:no-break-space-is-stripped",
    "normalizer_name:inner-space-is-kept",
    "normalizer_name:native",
    "normalizer_name:non-ascii",
    "normalizer_name:surrogate",
    "normalizer_name:version-is-ignored",
    "normalizer_name:empty-name",
    "normalizer_name:blank-name",
    "normalizer_name:no-break-space-name",
    "normalizer_name:zero-width-space-name",
    "normalizer_name:int-name",
    "normalizer_name:none-name",
    "normalizer_name:bytes-name",
    "normalizer_name:list-name",
    "normalizer_name:no-name",
    "normalizer_name:empty-normalizer",
    "normalizer_name:normalizer-text",
    "normalizer_name:normalizer-list",
    "normalizer_name:normalizer-none",
    "normalizer_name:normalizer-int",
    "normalizer_name:no-normalizer",
    "normalizer_name:empty-key-name",
    "normalizer_name:upper-key",
    "normalizer_name:has-no-get-none",
    "normalizer_name:has-no-get-list",
    "normalizer_name:has-no-get-text",
    "normalizer_name:has-no-get-int",
    "is_native_record:name-package-normalizer",
    "is_native_record:name-manual",
    "is_native_record:name-manual-stripped",
    "is_native_record:name-manual-upper",
    "is_native_record:name-package-normalizer-upper",
    "is_native_record:name-foreign",
    "is_native_record:name-script-path",
    "is_native_record:name-empty",
    "is_native_record:name-blank",
    "is_native_record:name-non-ascii",
    "is_native_record:name-surrogate",
    "is_native_record:name-int",
    "is_native_record:name-none",
    "is_native_record:name-list",
    "is_native_record:name-bytes",
    "is_native_record:no-normalizer",
    "is_native_record:normalizer-text",
    "is_native_record:normalizer-list",
    "is_native_record:normalizer-none",
    "is_native_record:no-name",
    "is_native_record:other-fields",
    "is_native_record:has-no-get-none",
    "is_native_record:has-no-get-list",
    "is_native_record:has-no-get-text",
    "check_frontmatter:valid",
    "check_frontmatter:valid-with-every-optional-key",
    "check_frontmatter:valid-native",
    "check_frontmatter:empty-mapping",
    "check_frontmatter:violations-keep-the-field-order",
    "check_frontmatter:status-stubbed",
    "check_frontmatter:status-content-extracted",
    "check_frontmatter:status-partial",
    "check_frontmatter:status-failed",
    "check_frontmatter:status-invalid-none",
    "check_frontmatter:status-invalid-absent",
    "check_frontmatter:status-invalid-other-word",
    "check_frontmatter:status-invalid-empty",
    "check_frontmatter:status-invalid-upper",
    "check_frontmatter:status-invalid-padded",
    "check_frontmatter:status-invalid-trailing-lf",
    "check_frontmatter:status-invalid-int",
    "check_frontmatter:status-invalid-true",
    "check_frontmatter:status-invalid-float",
    "check_frontmatter:status-invalid-bytes",
    "check_frontmatter:status-invalid-non-ascii",
    "check_frontmatter:status-invalid-surrogate",
    "check_frontmatter:status-invalid-hyphenated",
    "check_frontmatter:status-invalid-set-of-a-valid-status",
    "check_frontmatter:status-invalid-empty-set",
    "check_frontmatter:status-invalid-frozenset",
    "check_frontmatter:status-unhashable-list",
    "check_frontmatter:status-unhashable-dict",
    "check_frontmatter:type-matches",
    "check_frontmatter:type-none",
    "check_frontmatter:type-absent",
    "check_frontmatter:type-other",
    "check_frontmatter:type-upper",
    "check_frontmatter:type-camel",
    "check_frontmatter:type-padded",
    "check_frontmatter:type-trailing-lf",
    "check_frontmatter:type-hyphenated",
    "check_frontmatter:type-empty",
    "check_frontmatter:type-int",
    "check_frontmatter:type-false",
    "check_frontmatter:type-list",
    "check_frontmatter:type-mapping",
    "check_frontmatter:type-non-ascii",
    "check_frontmatter:type-surrogate",
    "check_frontmatter:type-crlf",
    "check_frontmatter:type-long",
    "check_frontmatter:source-id-absent",
    "check_frontmatter:source-id-none",
    "check_frontmatter:source-id-empty",
    "check_frontmatter:source-id-space",
    "check_frontmatter:source-id-whitespace",
    "check_frontmatter:source-id-no-break-space",
    "check_frontmatter:source-id-line-separator",
    "check_frontmatter:source-id-int",
    "check_frontmatter:source-id-zero",
    "check_frontmatter:source-id-true",
    "check_frontmatter:source-id-false",
    "check_frontmatter:source-id-float",
    "check_frontmatter:source-id-list",
    "check_frontmatter:source-id-empty-list",
    "check_frontmatter:source-id-mapping",
    "check_frontmatter:source-id-bytes",
    "check_frontmatter:source-id-decimal",
    "check_frontmatter:source-id-non-ascii-is-valid",
    "check_frontmatter:source-id-zero-width-space-is-valid",
    "check_frontmatter:source-id-surrogate-is-valid",
    "check_frontmatter:source-id-crlf-is-valid",
    "check_frontmatter:source-id-long-is-valid",
    "check_frontmatter:source-kind-absent",
    "check_frontmatter:source-kind-none",
    "check_frontmatter:source-kind-empty",
    "check_frontmatter:source-kind-space",
    "check_frontmatter:source-kind-whitespace",
    "check_frontmatter:source-kind-no-break-space",
    "check_frontmatter:source-kind-line-separator",
    "check_frontmatter:source-kind-int",
    "check_frontmatter:source-kind-zero",
    "check_frontmatter:source-kind-true",
    "check_frontmatter:source-kind-false",
    "check_frontmatter:source-kind-float",
    "check_frontmatter:source-kind-list",
    "check_frontmatter:source-kind-empty-list",
    "check_frontmatter:source-kind-mapping",
    "check_frontmatter:source-kind-bytes",
    "check_frontmatter:source-kind-decimal",
    "check_frontmatter:source-kind-non-ascii-is-valid",
    "check_frontmatter:source-kind-zero-width-space-is-valid",
    "check_frontmatter:source-kind-padded-is-valid",
    "check_frontmatter:source-kind-surrogate-is-valid",
    "check_frontmatter:source-kind-crlf-is-valid",
    "check_frontmatter:source-kind-long-is-valid",
    "check_frontmatter:manifest-path-absent",
    "check_frontmatter:manifest-path-none",
    "check_frontmatter:manifest-path-empty",
    "check_frontmatter:manifest-path-space",
    "check_frontmatter:manifest-path-whitespace",
    "check_frontmatter:manifest-path-no-break-space",
    "check_frontmatter:manifest-path-line-separator",
    "check_frontmatter:manifest-path-int",
    "check_frontmatter:manifest-path-zero",
    "check_frontmatter:manifest-path-true",
    "check_frontmatter:manifest-path-false",
    "check_frontmatter:manifest-path-float",
    "check_frontmatter:manifest-path-list",
    "check_frontmatter:manifest-path-empty-list",
    "check_frontmatter:manifest-path-mapping",
    "check_frontmatter:manifest-path-bytes",
    "check_frontmatter:manifest-path-decimal",
    "check_frontmatter:manifest-path-non-ascii-is-valid",
    "check_frontmatter:manifest-path-zero-width-space-is-valid",
    "check_frontmatter:manifest-path-padded-is-valid",
    "check_frontmatter:manifest-path-surrogate-is-valid",
    "check_frontmatter:manifest-path-crlf-is-valid",
    "check_frontmatter:manifest-path-long-is-valid",
    "check_frontmatter:created-date",
    "check_frontmatter:created-datetime",
    "check_frontmatter:created-aware-datetime",
    "check_frontmatter:created-text",
    "check_frontmatter:created-padded-text",
    "check_frontmatter:created-not-a-date-is-valid",
    "check_frontmatter:created-non-ascii-is-valid",
    "check_frontmatter:created-surrogate-is-valid",
    "check_frontmatter:created-absent",
    "check_frontmatter:created-none",
    "check_frontmatter:created-empty",
    "check_frontmatter:created-space",
    "check_frontmatter:created-whitespace",
    "check_frontmatter:created-no-break-space",
    "check_frontmatter:created-int",
    "check_frontmatter:created-zero",
    "check_frontmatter:created-float",
    "check_frontmatter:created-true",
    "check_frontmatter:created-list",
    "check_frontmatter:created-mapping",
    "check_frontmatter:created-bytes",
    "check_frontmatter:created-decimal",
    "check_frontmatter:created-tuple",
    "check_frontmatter:updated-date",
    "check_frontmatter:updated-datetime",
    "check_frontmatter:updated-aware-datetime",
    "check_frontmatter:updated-text",
    "check_frontmatter:updated-padded-text",
    "check_frontmatter:updated-not-a-date-is-valid",
    "check_frontmatter:updated-non-ascii-is-valid",
    "check_frontmatter:updated-surrogate-is-valid",
    "check_frontmatter:updated-absent",
    "check_frontmatter:updated-none",
    "check_frontmatter:updated-empty",
    "check_frontmatter:updated-space",
    "check_frontmatter:updated-whitespace",
    "check_frontmatter:updated-no-break-space",
    "check_frontmatter:updated-int",
    "check_frontmatter:updated-zero",
    "check_frontmatter:updated-float",
    "check_frontmatter:updated-true",
    "check_frontmatter:updated-list",
    "check_frontmatter:updated-mapping",
    "check_frontmatter:updated-bytes",
    "check_frontmatter:updated-decimal",
    "check_frontmatter:updated-tuple",
    "check_frontmatter:created-and-updated-both-bad",
    "check_frontmatter:evidence-usable-true",
    "check_frontmatter:evidence-usable-false",
    "check_frontmatter:evidence-usable-invalid-absent",
    "check_frontmatter:evidence-usable-invalid-none",
    "check_frontmatter:evidence-usable-invalid-one",
    "check_frontmatter:evidence-usable-invalid-zero",
    "check_frontmatter:evidence-usable-invalid-text-true",
    "check_frontmatter:evidence-usable-invalid-text-false",
    "check_frontmatter:evidence-usable-invalid-text-yes",
    "check_frontmatter:evidence-usable-invalid-empty-text",
    "check_frontmatter:evidence-usable-invalid-empty-list",
    "check_frontmatter:evidence-usable-invalid-list-true",
    "check_frontmatter:evidence-usable-invalid-float",
    "check_frontmatter:evidence-usable-invalid-bytes",
    "check_frontmatter:evidence-usable-invalid-mapping",
    "check_frontmatter:raw-paths-empty",
    "check_frontmatter:raw-paths-one",
    "check_frontmatter:raw-paths-empty-strings-are-strings",
    "check_frontmatter:raw-paths-non-ascii",
    "check_frontmatter:raw-paths-surrogate",
    "check_frontmatter:raw-paths-crlf",
    "check_frontmatter:raw-paths-duplicates",
    "check_frontmatter:raw-paths-many",
    "check_frontmatter:raw-paths-absent",
    "check_frontmatter:raw-paths-none",
    "check_frontmatter:raw-paths-text",
    "check_frontmatter:raw-paths-empty-text",
    "check_frontmatter:raw-paths-tuple",
    "check_frontmatter:raw-paths-empty-tuple",
    "check_frontmatter:raw-paths-set",
    "check_frontmatter:raw-paths-mapping",
    "check_frontmatter:raw-paths-int",
    "check_frontmatter:raw-paths-true",
    "check_frontmatter:raw-paths-bytes",
    "check_frontmatter:raw-paths-int-item",
    "check_frontmatter:raw-paths-none-item",
    "check_frontmatter:raw-paths-nested-list-item",
    "check_frontmatter:raw-paths-bytes-item",
    "check_frontmatter:raw-paths-mapping-item",
    "check_frontmatter:raw-paths-bool-item",
    "check_frontmatter:raw-paths-late-bad-item",
    "check_frontmatter:raw-paths-surrogate-text-repr",
    "check_frontmatter:parse-warnings-empty",
    "check_frontmatter:parse-warnings-one",
    "check_frontmatter:parse-warnings-empty-strings-are-strings",
    "check_frontmatter:parse-warnings-non-ascii",
    "check_frontmatter:parse-warnings-surrogate",
    "check_frontmatter:parse-warnings-crlf",
    "check_frontmatter:parse-warnings-duplicates",
    "check_frontmatter:parse-warnings-many",
    "check_frontmatter:parse-warnings-absent",
    "check_frontmatter:parse-warnings-none",
    "check_frontmatter:parse-warnings-text",
    "check_frontmatter:parse-warnings-empty-text",
    "check_frontmatter:parse-warnings-tuple",
    "check_frontmatter:parse-warnings-empty-tuple",
    "check_frontmatter:parse-warnings-set",
    "check_frontmatter:parse-warnings-mapping",
    "check_frontmatter:parse-warnings-int",
    "check_frontmatter:parse-warnings-true",
    "check_frontmatter:parse-warnings-bytes",
    "check_frontmatter:parse-warnings-int-item",
    "check_frontmatter:parse-warnings-none-item",
    "check_frontmatter:parse-warnings-nested-list-item",
    "check_frontmatter:parse-warnings-bytes-item",
    "check_frontmatter:parse-warnings-mapping-item",
    "check_frontmatter:parse-warnings-bool-item",
    "check_frontmatter:parse-warnings-late-bad-item",
    "check_frontmatter:parse-warnings-surrogate-text-repr",
    "check_frontmatter:raw-paths-and-warnings-both-bad",
    "check_frontmatter:normalizer-not-a-mapping-absent",
    "check_frontmatter:normalizer-not-a-mapping-none",
    "check_frontmatter:normalizer-not-a-mapping-text",
    "check_frontmatter:normalizer-not-a-mapping-list",
    "check_frontmatter:normalizer-not-a-mapping-int",
    "check_frontmatter:normalizer-not-a-mapping-true",
    "check_frontmatter:normalizer-not-a-mapping-empty-text",
    "check_frontmatter:normalizer-not-a-mapping-bytes",
    "check_frontmatter:normalizer-name-and-version-absent",
    "check_frontmatter:normalizer-version-absent",
    "check_frontmatter:normalizer-name-absent",
    "check_frontmatter:normalizer-extra-keys-are-ignored",
    "check_frontmatter:normalizer-name-plain",
    "check_frontmatter:normalizer-name-padded",
    "check_frontmatter:normalizer-name-non-ascii",
    "check_frontmatter:normalizer-name-surrogate",
    "check_frontmatter:normalizer-name-manual",
    "check_frontmatter:normalizer-name-empty",
    "check_frontmatter:normalizer-name-space",
    "check_frontmatter:normalizer-name-whitespace",
    "check_frontmatter:normalizer-name-no-break-space",
    "check_frontmatter:normalizer-name-none",
    "check_frontmatter:normalizer-name-int",
    "check_frontmatter:normalizer-name-true",
    "check_frontmatter:normalizer-name-list",
    "check_frontmatter:normalizer-name-bytes",
    "check_frontmatter:normalizer-name-mapping",
    "check_frontmatter:normalizer-version-int",
    "check_frontmatter:normalizer-version-zero",
    "check_frontmatter:normalizer-version-negative",
    "check_frontmatter:normalizer-version-huge",
    "check_frontmatter:normalizer-version-text",
    "check_frontmatter:normalizer-version-padded-text",
    "check_frontmatter:normalizer-version-non-ascii",
    "check_frontmatter:normalizer-version-surrogate",
    "check_frontmatter:normalizer-version-numeric-text",
    "check_frontmatter:normalizer-version-empty",
    "check_frontmatter:normalizer-version-space",
    "check_frontmatter:normalizer-version-whitespace",
    "check_frontmatter:normalizer-version-no-break-space",
    "check_frontmatter:normalizer-version-none",
    "check_frontmatter:normalizer-version-true",
    "check_frontmatter:normalizer-version-false",
    "check_frontmatter:normalizer-version-float",
    "check_frontmatter:normalizer-version-float-whole",
    "check_frontmatter:normalizer-version-list",
    "check_frontmatter:normalizer-version-bytes",
    "check_frontmatter:normalizer-version-mapping",
    "check_frontmatter:normalizer-version-decimal",
    "check_frontmatter:normalizer-version-tuple",
    "check_frontmatter:html-current-revision",
    "check_frontmatter:html-older-revision",
    "check_frontmatter:html-newer-revision",
    "check_frontmatter:html-huge-revision",
    "check_frontmatter:html-without-revision",
    "check_frontmatter:html-revision-invalid-zero",
    "check_frontmatter:html-revision-invalid-negative",
    "check_frontmatter:html-revision-invalid-true",
    "check_frontmatter:html-revision-invalid-false",
    "check_frontmatter:html-revision-invalid-text",
    "check_frontmatter:html-revision-invalid-float",
    "check_frontmatter:html-revision-invalid-none",
    "check_frontmatter:html-revision-invalid-list",
    "check_frontmatter:html-revision-invalid-empty-text",
    "check_frontmatter:html-revision-invalid-mapping",
    "check_frontmatter:html-revision-invalid-surrogate",
    "check_frontmatter:html-revision-invalid-bytes",
    "check_frontmatter:html-manual-normalizer-bad-revision",
    "check_frontmatter:html-manual-normalizer-without-revision",
    "check_frontmatter:html-foreign-normalizer-bad-revision",
    "check_frontmatter:html-not-html-bad-revision",
    "check_frontmatter:html-other-kind-native-bad-revision",
    "check_frontmatter:html-method-only-bad-revision",
    "check_frontmatter:html-without-normalizer-bad-revision",
    "check_frontmatter:html-wrong-method-bad-revision",
    "check_frontmatter:html-without-method-bad-revision",
    "check_frontmatter:html-with-every-other-violation",
    "check_format_version:accepted",
    "check_format_version:accepted-foreign",
    "check_format_version:accepted-native",
    "check_format_version:absent-native",
    "check_format_version:absent-manual",
    "check_format_version:absent-native-padded-name",
    "check_format_version:absent-foreign",
    "check_format_version:absent-no-normalizer",
    "check_format_version:absent-normalizer-text",
    "check_format_version:absent-normalizer-none",
    "check_format_version:absent-nameless-normalizer",
    "check_format_version:absent-blank-name",
    "check_format_version:absent-name-case",
    "check_format_version:legacy-native",
    "check_format_version:legacy-manual",
    "check_format_version:legacy-foreign",
    "check_format_version:legacy-no-normalizer",
    "check_format_version:future",
    "check_format_version:future-native",
    "check_format_version:negative",
    "check_format_version:huge",
    "check_format_version:true",
    "check_format_version:false",
    "check_format_version:text-one",
    "check_format_version:float-one",
    "check_format_version:float",
    "check_format_version:none",
    "check_format_version:none-foreign",
    "check_format_version:list",
    "check_format_version:mapping",
    "check_format_version:empty-text",
    "check_format_version:surrogate-text",
    "check_format_version:non-ascii-text",
    "check_format_version:bytes",
    "check_format_version:decimal",
    "check_format_version:not-iterable-none",
    "check_format_version:not-iterable-int",
    "check_format_version:has-no-get-list",
    "check_format_version:has-no-get-text",
    "check_format_version:legacy-needs-a-mapping-empty-list",
    "check_format_version:legacy-needs-a-mapping-empty-text",
    "check_format_version:legacy-needs-a-mapping-empty-tuple",
    "section_order:empty",
    "section_order:no-headings",
    "section_order:one",
    "section_order:two",
    "section_order:no-final-newline",
    "section_order:level-one-is-not-a-section",
    "section_order:level-three-is-not-a-section",
    "section_order:level-three-after-two",
    "section_order:no-space-after-hashes",
    "section_order:space-only-title",
    "section_order:two-spaces-title",
    "section_order:tab-after-hashes",
    "section_order:many-spaces-after-hashes",
    "section_order:title-is-stripped",
    "section_order:title-keeps-inner-space",
    "section_order:indented-heading",
    "section_order:heading-inside-line",
    "section_order:trailing-hashes-are-kept",
    "section_order:duplicates-are-kept",
    "section_order:case-is-kept",
    "section_order:crlf",
    "section_order:cr-only",
    "section_order:cr-before-end-of-line",
    "section_order:lf-and-cr",
    "section_order:non-ascii",
    "section_order:no-break-space-title",
    "section_order:no-break-space-only",
    "section_order:zero-width-space",
    "section_order:surrogate",
    "section_order:astral",
    "section_order:line-separator-in-title",
    "section_order:next-line-in-title",
    "section_order:form-feed",
    "section_order:tab-inside",
    "section_order:hash-in-title",
    "section_order:code-fence-is-not-special",
    "section_order:many",
    "section_order:long-title",
    "section_order:record-body",
    "section_order:none",
    "section_order:bytes",
    "section_order:list",
    "section_body:first-section",
    "section_body:middle-section",
    "section_body:last-section-runs-to-the-end",
    "section_body:first-match-wins",
    "section_body:case-is-ignored",
    "section_body:heading-is-normalized",
    "section_body:deeper-heading-stays-inside",
    "section_body:missing",
    "section_body:empty-heading-is-missing",
    "section_body:empty-text",
    "section_body:no-headings",
    "section_body:only-heading",
    "section_body:only-heading-and-newline",
    "section_body:adjacent-sections",
    "section_body:section-keeps-its-line-ends",
    "section_body:cr-only-text",
    "section_body:heading-with-crlf-matches",
    "section_body:casefold-sharp-s",
    "section_body:casefold-sharp-s-reverse",
    "section_body:casefold-final-sigma",
    "section_body:dotted-capital-i",
    "section_body:turkish-i-is-not-special",
    "section_body:no-break-space-is-whitespace",
    "section_body:many-whitespace-kinds",
    "section_body:zero-width-space-is-not",
    "section_body:non-ascii",
    "section_body:surrogate",
    "section_body:target-with-newline",
    "section_body:level-one-is-not-a-section",
    "section_body:level-three-is-not-a-section",
    "section_body:record-parse-warnings",
    "section_body:record-extracted-text",
    "section_body:long-section",
    "section_body:text-is-none",
    "section_body:heading-is-none",
    "section_body:heading-is-bytes",
    "section_body:heading-is-int",
    "check_sections:all-sections",
    "check_sections:no-body",
    "check_sections:no-headings",
    "check_sections:only-level-three-headings",
    "check_sections:level-one-headings-do-not-count",
    "check_sections:case-and-spacing-are-ignored",
    "check_sections:no-break-space-is-whitespace",
    "check_sections:trailing-whitespace",
    "check_sections:unknown-sections-between",
    "check_sections:unknown-section-first",
    "check_sections:unknown-section-last",
    "check_sections:extracted-text-repeats-a-name",
    "check_sections:duplicate-first-section",
    "check_sections:duplicate-last-section",
    "check_sections:every-section-twice",
    "check_sections:earlier-heading-repeats-at-the-end",
    "check_sections:missing-citation-metadata",
    "check_sections:missing-abstract",
    "check_sections:missing-outline",
    "check_sections:missing-extracted-text",
    "check_sections:missing-figures-and-tables",
    "check_sections:missing-links",
    "check_sections:missing-raw-source-paths",
    "check_sections:missing-parse-warnings",
    "check_sections:missing-two",
    "check_sections:missing-all-but-one",
    "check_sections:missing-all-with-unknown-headings",
    "check_sections:missing-and-out-of-order",
    "check_sections:missing-lists-the-written-titles-as-written",
    "check_sections:missing-with-crlf",
    "check_sections:missing-non-ascii-titles",
    "check_sections:heading-names-with-trailing-text-are-other-sections",
    "check_sections:out-of-order-first-two-swapped",
    "check_sections:out-of-order-last-two-swapped",
    "check_sections:out-of-order-last-first",
    "check_sections:out-of-order-first-last",
    "check_sections:out-of-order-reversed",
    "check_sections:out-of-order-middle-swapped",
    "check_sections:out-of-order-links-before-figures",
    "check_sections:out-of-order-raw-paths-before-links",
    "check_sections:out-of-order-with-unknown-sections",
    "check_sections:out-of-order-written-titles",
    "check_sections:out-of-order-with-lf-crlf",
    "check_sections:out-of-order-non-ascii",
    "check_sections:long-body",
    "check_sections:none",
    "check_sections:bytes",
    "check_parse_warnings:all-warnings-restated",
    "check_parse_warnings:one-restated",
    "check_parse_warnings:none-restated",
    "check_parse_warnings:one-of-two-hidden",
    "check_parse_warnings:first-hidden-is-reported",
    "check_parse_warnings:three-hidden",
    "check_parse_warnings:duplicate-hidden-warnings-count-twice",
    "check_parse_warnings:warning-is-a-substring-match",
    "check_parse_warnings:case-matters",
    "check_parse_warnings:warning-is-stripped-before-the-search",
    "check_parse_warnings:hidden-warning-keeps-its-whitespace",
    "check_parse_warnings:blank-warnings-are-ignored",
    "check_parse_warnings:blank-and-hidden",
    "check_parse_warnings:zero-width-space-is-not-blank",
    "check_parse_warnings:inner-whitespace-must-match",
    "check_parse_warnings:warning-spanning-lines",
    "check_parse_warnings:crlf-warning-against-crlf-body",
    "check_parse_warnings:crlf-body-lf-warning",
    "check_parse_warnings:non-ascii-restated",
    "check_parse_warnings:non-ascii-hidden",
    "check_parse_warnings:surrogate-restated",
    "check_parse_warnings:surrogate-hidden",
    "check_parse_warnings:warning-in-another-section-is-hidden",
    "check_parse_warnings:warning-after-the-section-ends-is-hidden",
    "check_parse_warnings:warning-in-a-subsection-is-found",
    "check_parse_warnings:first-duplicate-heading-is-used",
    "check_parse_warnings:first-duplicate-heading-holds-it",
    "check_parse_warnings:heading-case-and-spacing-are-ignored",
    "check_parse_warnings:heading-with-nothing-below",
    "check_parse_warnings:empty-section",
    "check_parse_warnings:warning-in-the-heading-line-is-not-found",
    "check_parse_warnings:section-is-missing",
    "check_parse_warnings:section-is-missing-empty-body",
    "check_parse_warnings:section-is-level-three",
    "check_parse_warnings:long-warning-list",
    "check_parse_warnings:long-warning",
    "check_parse_warnings:unusable-list-empty-list",
    "check_parse_warnings:unusable-list-none",
    "check_parse_warnings:unusable-list-text",
    "check_parse_warnings:unusable-list-empty-text",
    "check_parse_warnings:unusable-list-tuple",
    "check_parse_warnings:unusable-list-mapping",
    "check_parse_warnings:unusable-list-int",
    "check_parse_warnings:unusable-list-true",
    "check_parse_warnings:unusable-list-list-with-int",
    "check_parse_warnings:unusable-list-list-with-none",
    "check_parse_warnings:unusable-list-list-with-list",
    "check_parse_warnings:unusable-list-list-with-bytes",
    "check_parse_warnings:no-parse-warnings-key",
    "check_parse_warnings:empty-list-needs-no-body",
    "check_parse_warnings:unusable-list-needs-no-body",
    "check_parse_warnings:other-keys-are-ignored",
    "check_parse_warnings:has-no-get-none",
    "check_parse_warnings:has-no-get-list",
    "check_parse_warnings:has-no-get-text",
    "check_parse_warnings:body-is-none",
    "check_parse_warnings:body-is-bytes",
    "validate_rendered_coverage_block:valid",
    "validate_rendered_coverage_block:valid-with-sections",
    "validate_rendered_coverage_block:valid-nothing-considered",
    "validate_rendered_coverage_block:valid-everything-rendered",
    "validate_rendered_coverage_block:valid-custom-field",
    "validate_rendered_coverage_block:field-is-used-in-every-message",
    "validate_rendered_coverage_block:field-non-text",
    "validate_rendered_coverage_block:not-a-mapping-none",
    "validate_rendered_coverage_block:not-a-mapping-list",
    "validate_rendered_coverage_block:not-a-mapping-text",
    "validate_rendered_coverage_block:not-a-mapping-int",
    "validate_rendered_coverage_block:not-a-mapping-true",
    "validate_rendered_coverage_block:not-a-mapping-empty-list",
    "validate_rendered_coverage_block:not-a-mapping-empty-text",
    "validate_rendered_coverage_block:not-a-mapping-tuple",
    "validate_rendered_coverage_block:not-a-mapping-bytes",
    "validate_rendered_coverage_block:not-a-mapping-float",
    "validate_rendered_coverage_block:not-a-mapping-custom-field",
    "validate_rendered_coverage_block:unknown-key",
    "validate_rendered_coverage_block:unknown-keys-are-sorted",
    "validate_rendered_coverage_block:experiment-keys-are-ignored",
    "validate_rendered_coverage_block:upper-experiment-prefix-is-unknown",
    "validate_rendered_coverage_block:non-ascii-unknown-keys",
    "validate_rendered_coverage_block:key-names-are-case-sensitive",
    "validate_rendered_coverage_block:every-key-missing",
    "validate_rendered_coverage_block:total-values-zero",
    "validate_rendered_coverage_block:total-values-one",
    "validate_rendered_coverage_block:total-values-large",
    "validate_rendered_coverage_block:total-values-absent",
    "validate_rendered_coverage_block:total-values-none",
    "validate_rendered_coverage_block:total-values-negative",
    "validate_rendered_coverage_block:total-values-minus-zero-float",
    "validate_rendered_coverage_block:total-values-float",
    "validate_rendered_coverage_block:total-values-float-fraction",
    "validate_rendered_coverage_block:total-values-true",
    "validate_rendered_coverage_block:total-values-false",
    "validate_rendered_coverage_block:total-values-text",
    "validate_rendered_coverage_block:total-values-empty-text",
    "validate_rendered_coverage_block:total-values-list",
    "validate_rendered_coverage_block:total-values-mapping",
    "validate_rendered_coverage_block:total-values-decimal",
    "validate_rendered_coverage_block:total-values-bytes",
    "validate_rendered_coverage_block:total-values-nan",
    "validate_rendered_coverage_block:total-values-inf",
    "validate_rendered_coverage_block:rendered-values-zero",
    "validate_rendered_coverage_block:rendered-values-one",
    "validate_rendered_coverage_block:rendered-values-large",
    "validate_rendered_coverage_block:rendered-values-absent",
    "validate_rendered_coverage_block:rendered-values-none",
    "validate_rendered_coverage_block:rendered-values-negative",
    "validate_rendered_coverage_block:rendered-values-minus-zero-float",
    "validate_rendered_coverage_block:rendered-values-float",
    "validate_rendered_coverage_block:rendered-values-float-fraction",
    "validate_rendered_coverage_block:rendered-values-true",
    "validate_rendered_coverage_block:rendered-values-false",
    "validate_rendered_coverage_block:rendered-values-text",
    "validate_rendered_coverage_block:rendered-values-empty-text",
    "validate_rendered_coverage_block:rendered-values-list",
    "validate_rendered_coverage_block:rendered-values-mapping",
    "validate_rendered_coverage_block:rendered-values-decimal",
    "validate_rendered_coverage_block:rendered-values-bytes",
    "validate_rendered_coverage_block:rendered-values-nan",
    "validate_rendered_coverage_block:rendered-values-inf",
    "validate_rendered_coverage_block:both-counts-bad",
    "validate_rendered_coverage_block:total-bad-rendered-fine-skips-the-ratio",
    "validate_rendered_coverage_block:rendered-bad-total-fine-skips-the-ratio",
    "validate_rendered_coverage_block:rendered-below-total",
    "validate_rendered_coverage_block:rendered-equals-total",
    "validate_rendered_coverage_block:rendered-one-over-total",
    "validate_rendered_coverage_block:rendered-far-over-total",
    "validate_rendered_coverage_block:rendered-over-total-skips-the-ratio",
    "validate_rendered_coverage_block:huge-counts-at-equality",
    "validate_rendered_coverage_block:huge-counts-one-below",
    "validate_rendered_coverage_block:huge-total-small-rendered",
    "validate_rendered_coverage_block:ratio-absent",
    "validate_rendered_coverage_block:ratio-none",
    "validate_rendered_coverage_block:ratio-true",
    "validate_rendered_coverage_block:ratio-false",
    "validate_rendered_coverage_block:ratio-text",
    "validate_rendered_coverage_block:ratio-empty-text",
    "validate_rendered_coverage_block:ratio-list",
    "validate_rendered_coverage_block:ratio-mapping",
    "validate_rendered_coverage_block:ratio-decimal",
    "validate_rendered_coverage_block:ratio-bytes",
    "validate_rendered_coverage_block:ratio-value-exact",
    "validate_rendered_coverage_block:ratio-value-integer-zero-when-half-is-wrong",
    "validate_rendered_coverage_block:ratio-value-one",
    "validate_rendered_coverage_block:ratio-value-above-by-point-zero-five",
    "validate_rendered_coverage_block:ratio-value-below-by-point-zero-five",
    "validate_rendered_coverage_block:ratio-value-far-above",
    "validate_rendered_coverage_block:ratio-value-negative",
    "validate_rendered_coverage_block:ratio-value-huge",
    "validate_rendered_coverage_block:ratio-value-tiny-negative",
    "validate_rendered_coverage_block:ratio-value-infinite",
    "validate_rendered_coverage_block:ratio-value-minus-infinite",
    "validate_rendered_coverage_block:ratio-value-not-a-number-passes",
    "validate_rendered_coverage_block:ratio-value-two-decimals",
    "validate_rendered_coverage_block:ratio-value-float-noise",
    "validate_rendered_coverage_block:ratio-at-the-tolerance-above",
    "validate_rendered_coverage_block:ratio-just-over-the-tolerance-above",
    "validate_rendered_coverage_block:ratio-at-the-tolerance-below",
    "validate_rendered_coverage_block:ratio-just-over-the-tolerance-below",
    "validate_rendered_coverage_block:ratio-just-inside-the-tolerance",
    "validate_rendered_coverage_block:ratio-third-rounded-down",
    "validate_rendered_coverage_block:ratio-third-rounded-up",
    "validate_rendered_coverage_block:ratio-third-too-far",
    "validate_rendered_coverage_block:ratio-third-too-low",
    "validate_rendered_coverage_block:ratio-two-thirds",
    "validate_rendered_coverage_block:ratio-half-exact",
    "validate_rendered_coverage_block:ratio-nothing-considered-is-full",
    "validate_rendered_coverage_block:ratio-nothing-considered-float-full",
    "validate_rendered_coverage_block:ratio-nothing-considered-at-tolerance",
    "validate_rendered_coverage_block:ratio-nothing-considered-over-tolerance",
    "validate_rendered_coverage_block:ratio-nothing-considered-zero",
    "validate_rendered_coverage_block:ratio-nothing-considered-half",
    "validate_rendered_coverage_block:ratio-everything-rendered",
    "validate_rendered_coverage_block:ratio-everything-rendered-at-tolerance",
    "validate_rendered_coverage_block:ratio-everything-rendered-over",
    "validate_rendered_coverage_block:ratio-one-of-a-million",
    "validate_rendered_coverage_block:ratio-one-of-a-million-at-tolerance",
    "validate_rendered_coverage_block:ratio-expected-formatted-to-four-places",
    "validate_rendered_coverage_block:ratio-expected-rounds-up",
    "validate_rendered_coverage_block:ratio-expected-rounds-down",
    "validate_rendered_coverage_block:ratio-huge-total",
    "validate_rendered_coverage_block:ratio-huge-total-wrong",
    "validate_rendered_coverage_block:ratio-rendered-nothing",
    "validate_rendered_coverage_block:ratio-rendered-nothing-wrong",
    "validate_rendered_coverage_block:ratio-tiny-ratio-boundary",
    "validate_rendered_coverage_block:ratio-bad-in-custom-field",
    "validate_rendered_coverage_block:sections-none",
    "validate_rendered_coverage_block:sections-absent",
    "validate_rendered_coverage_block:sections-empty-list",
    "validate_rendered_coverage_block:sections-text",
    "validate_rendered_coverage_block:sections-mapping",
    "validate_rendered_coverage_block:sections-tuple",
    "validate_rendered_coverage_block:sections-int",
    "validate_rendered_coverage_block:sections-false",
    "validate_rendered_coverage_block:sections-true",
    "validate_rendered_coverage_block:sections-empty-text",
    "validate_rendered_coverage_block:sections-bytes",
    "validate_rendered_coverage_block:section-not-a-mapping-none",
    "validate_rendered_coverage_block:section-not-a-mapping-text",
    "validate_rendered_coverage_block:section-not-a-mapping-list",
    "validate_rendered_coverage_block:section-not-a-mapping-int",
    "validate_rendered_coverage_block:section-not-a-mapping-true",
    "validate_rendered_coverage_block:section-not-a-mapping-empty-text",
    "validate_rendered_coverage_block:section-not-a-mapping-tuple",
    "validate_rendered_coverage_block:section-not-a-mapping-bytes",
    "validate_rendered_coverage_block:section-not-a-mapping-float",
    "validate_rendered_coverage_block:section-not-a-mapping-then-valid",
    "validate_rendered_coverage_block:section-not-a-mapping-is-not-summed",
    "validate_rendered_coverage_block:sections-are-indexed",
    "validate_rendered_coverage_block:section-unknown-key",
    "validate_rendered_coverage_block:section-unknown-keys-are-sorted",
    "validate_rendered_coverage_block:section-experiment-keys",
    "validate_rendered_coverage_block:section-upper-experiment-key",
    "validate_rendered_coverage_block:section-unknown-key-in-custom-field",
    "validate_rendered_coverage_block:section-empty",
    "validate_rendered_coverage_block:section-heading-present",
    "validate_rendered_coverage_block:section-heading-case-and-spacing-are-ignored",
    "validate_rendered_coverage_block:section-heading-deeper-level-counts",
    "validate_rendered_coverage_block:section-heading-level-two-counts",
    "validate_rendered_coverage_block:section-heading-absent-from-the-body",
    "validate_rendered_coverage_block:section-heading-absent-but-nothing-rendered",
    "validate_rendered_coverage_block:section-heading-absent-heading-case",
    "validate_rendered_coverage_block:section-heading-title-is-absent",
    "validate_rendered_coverage_block:section-heading-no-break-space-is-whitespace",
    "validate_rendered_coverage_block:section-heading-zero-width-space-is-not",
    "validate_rendered_coverage_block:section-heading-non-ascii-absent",
    "validate_rendered_coverage_block:section-heading-non-ascii-absent-nothing-rendered",
    "validate_rendered_coverage_block:section-heading-surrogate-absent",
    "validate_rendered_coverage_block:section-heading-casefold-matches",
    "validate_rendered_coverage_block:section-heading-heading-with-newline",
    "validate_rendered_coverage_block:section-heading-one-rendered-is-enough",
    "validate_rendered_coverage_block:section-heading-huge-rendered",
    "validate_rendered_coverage_block:section-heading-invalid-absent",
    "validate_rendered_coverage_block:section-heading-invalid-none",
    "validate_rendered_coverage_block:section-heading-invalid-empty",
    "validate_rendered_coverage_block:section-heading-invalid-space",
    "validate_rendered_coverage_block:section-heading-invalid-whitespace",
    "validate_rendered_coverage_block:section-heading-invalid-no-break-space",
    "validate_rendered_coverage_block:section-heading-invalid-int",
    "validate_rendered_coverage_block:section-heading-invalid-true",
    "validate_rendered_coverage_block:section-heading-invalid-list",
    "validate_rendered_coverage_block:section-heading-invalid-mapping",
    "validate_rendered_coverage_block:section-heading-invalid-bytes",
    "validate_rendered_coverage_block:section-heading-invalid-and-unrendered",
    "validate_rendered_coverage_block:section-total-absent",
    "validate_rendered_coverage_block:section-total-none",
    "validate_rendered_coverage_block:section-total-negative",
    "validate_rendered_coverage_block:section-total-float",
    "validate_rendered_coverage_block:section-total-true",
    "validate_rendered_coverage_block:section-total-false",
    "validate_rendered_coverage_block:section-total-text",
    "validate_rendered_coverage_block:section-total-list",
    "validate_rendered_coverage_block:section-total-mapping",
    "validate_rendered_coverage_block:section-total-decimal",
    "validate_rendered_coverage_block:section-total-bytes",
    "validate_rendered_coverage_block:section-total-bad-in-custom-field",
    "validate_rendered_coverage_block:section-rendered-absent",
    "validate_rendered_coverage_block:section-rendered-none",
    "validate_rendered_coverage_block:section-rendered-negative",
    "validate_rendered_coverage_block:section-rendered-float",
    "validate_rendered_coverage_block:section-rendered-true",
    "validate_rendered_coverage_block:section-rendered-false",
    "validate_rendered_coverage_block:section-rendered-text",
    "validate_rendered_coverage_block:section-rendered-list",
    "validate_rendered_coverage_block:section-rendered-mapping",
    "validate_rendered_coverage_block:section-rendered-decimal",
    "validate_rendered_coverage_block:section-rendered-bytes",
    "validate_rendered_coverage_block:section-rendered-bad-in-custom-field",
    "validate_rendered_coverage_block:section-rendered-bad-and-heading-absent",
    "validate_rendered_coverage_block:section-rendered-bad-and-total-bad",
    "validate_rendered_coverage_block:section-rendered-below-total",
    "validate_rendered_coverage_block:section-rendered-equals-total",
    "validate_rendered_coverage_block:section-rendered-one-over-total",
    "validate_rendered_coverage_block:section-rendered-over-total-is-still-summed",
    "validate_rendered_coverage_block:section-zero-total-zero-rendered",
    "validate_rendered_coverage_block:section-bad-count-is-not-summed",
    "validate_rendered_coverage_block:section-huge-counts",
    "validate_rendered_coverage_block:section-note-text",
    "validate_rendered_coverage_block:section-note-padded-text",
    "validate_rendered_coverage_block:section-note-non-ascii",
    "validate_rendered_coverage_block:section-note-surrogate",
    "validate_rendered_coverage_block:section-note-absent",
    "validate_rendered_coverage_block:section-note-none-is-fine",
    "validate_rendered_coverage_block:section-note-empty",
    "validate_rendered_coverage_block:section-note-space",
    "validate_rendered_coverage_block:section-note-whitespace",
    "validate_rendered_coverage_block:section-note-no-break-space",
    "validate_rendered_coverage_block:section-note-zero-width-space-is-text",
    "validate_rendered_coverage_block:section-note-int",
    "validate_rendered_coverage_block:section-note-zero",
    "validate_rendered_coverage_block:section-note-false",
    "validate_rendered_coverage_block:section-note-list",
    "validate_rendered_coverage_block:section-note-mapping",
    "validate_rendered_coverage_block:section-note-bytes",
    "validate_rendered_coverage_block:section-note-bad-in-custom-field",
    "validate_rendered_coverage_block:sections-total-below",
    "validate_rendered_coverage_block:sections-total-at-the-total",
    "validate_rendered_coverage_block:sections-total-one-over",
    "validate_rendered_coverage_block:sections-rendered-at-the-rendered",
    "validate_rendered_coverage_block:sections-rendered-one-over",
    "validate_rendered_coverage_block:sections-both-sums-over",
    "validate_rendered_coverage_block:sections-over-when-total-is-bad",
    "validate_rendered_coverage_block:sections-over-when-rendered-is-bad",
    "validate_rendered_coverage_block:sections-over-when-rendered-is-over",
    "validate_rendered_coverage_block:sections-over-in-custom-field",
    "validate_rendered_coverage_block:sections-without-counts-are-unconstrained",
    "validate_rendered_coverage_block:sections-many",
    "validate_rendered_coverage_block:sections-many-one-over",
    "validate_rendered_coverage_block:everything-wrong-keeps-the-order",
    "validate_rendered_coverage_block:body-is-not-read-without-sections",
    "validate_rendered_coverage_block:body-is-not-read-with-empty-sections",
    "validate_rendered_coverage_block:body-with-crlf-headings",
    "validate_rendered_coverage_block:body-with-surrogate-heading",
    "validate_rendered_coverage_block:body-with-non-ascii-heading",
    "validate_rendered_coverage_block:body-level-one-heading-counts",
    "validate_rendered_coverage_block:body-level-one-heading-in-another-case-counts",
    "validate_rendered_coverage_block:body-heading-inside-text-does-not-count",
    "validate_rendered_coverage_block:body-hash-without-space-does-not-count",
    "validate_rendered_coverage_block:body-seven-hashes-do-not-count",
    "validate_rendered_coverage_block:body-six-hashes-count",
    "validate_rendered_coverage_block:body-long",
    "validate_rendered_coverage_block:body-is-none-with-sections",
    "validate_rendered_coverage_block:body-is-bytes-with-sections",
    "validate_rendered_coverage_block:unknown-key-is-an-int",
    "validate_rendered_coverage_block:unknown-keys-of-mixed-types",
    "validate_rendered_coverage_block:section-unknown-key-is-an-int",
    "validate_rendered_coverage_block:ratio-is-a-huge-int",
    "validate_rendered_coverage_block:ratio-is-a-huge-negative-int",
    "check_rendered_coverage:adapter-without-a-block",
    "check_rendered_coverage:adapter-with-a-null-block",
    "check_rendered_coverage:adapter-with-a-valid-block",
    "check_rendered_coverage:other-method-without-a-block",
    "check_rendered_coverage:no-method-without-a-block",
    "check_rendered_coverage:method-upper-without-a-block",
    "check_rendered_coverage:method-padded-without-a-block",
    "check_rendered_coverage:method-trailing-lf-without-a-block",
    "check_rendered_coverage:method-none-without-a-block",
    "check_rendered_coverage:method-int-without-a-block",
    "check_rendered_coverage:method-empty-without-a-block",
    "check_rendered_coverage:method-list-without-a-block",
    "check_rendered_coverage:method-bytes-without-a-block",
    "check_rendered_coverage:method-non-ascii-without-a-block",
    "check_rendered_coverage:method-surrogate-without-a-block",
    "check_rendered_coverage:other-method-with-a-valid-block",
    "check_rendered_coverage:other-method-with-a-bad-ratio",
    "check_rendered_coverage:block-is-checked-against-the-body",
    "check_rendered_coverage:block-is-checked-against-a-present-heading",
    "check_rendered_coverage:block-empty-mapping",
    "check_rendered_coverage:block-text",
    "check_rendered_coverage:block-empty-text",
    "check_rendered_coverage:block-list",
    "check_rendered_coverage:block-zero",
    "check_rendered_coverage:block-false",
    "check_rendered_coverage:block-true",
    "check_rendered_coverage:block-empty-tuple",
    "check_rendered_coverage:block-float",
    "check_rendered_coverage:block-uses-the-default-field-name",
    "check_rendered_coverage:body-is-not-read-when-there-are-no-sections",
    "check_rendered_coverage:body-is-none-with-sections",
    "check_rendered_coverage:has-no-get-none",
    "check_rendered_coverage:has-no-get-list",
    "check_rendered_coverage:has-no-get-text",
    "check_rendered_coverage:has-no-get-int",
    "validate_structured_payload:empty-object",
    "validate_structured_payload:typical",
    "validate_structured_payload:every-scalar-kind",
    "validate_structured_payload:special-keys",
    "validate_structured_payload:special-values",
    "validate_structured_payload:empty-containers",
    "validate_structured_payload:lists-of-lists",
    "validate_structured_payload:many-members",
    "validate_structured_payload:long-text",
    "validate_structured_payload:custom-field",
    "validate_structured_payload:custom-field-valid",
    "validate_structured_payload:custom-field-empty",
    "validate_structured_payload:custom-field-non-text",
    "validate_structured_payload:not-an-object-none",
    "validate_structured_payload:not-an-object-list",
    "validate_structured_payload:not-an-object-empty-list",
    "validate_structured_payload:not-an-object-text",
    "validate_structured_payload:not-an-object-empty-text",
    "validate_structured_payload:not-an-object-int",
    "validate_structured_payload:not-an-object-zero",
    "validate_structured_payload:not-an-object-float",
    "validate_structured_payload:not-an-object-true",
    "validate_structured_payload:not-an-object-false",
    "validate_structured_payload:not-an-object-bytes",
    "validate_structured_payload:not-an-object-tuple",
    "validate_structured_payload:not-an-object-empty-tuple",
    "validate_structured_payload:not-an-object-set",
    "validate_structured_payload:not-an-object-frozenset",
    "validate_structured_payload:not-an-object-decimal",
    "validate_structured_payload:not-an-object-date",
    "validate_structured_payload:not-an-object-path",
    "validate_structured_payload:not-an-object-exception",
    "validate_structured_payload:not-an-object-nan",
    "validate_structured_payload:not-an-object-bytearray",
    "validate_structured_payload:depth-ok-one-level",
    "validate_structured_payload:depth-ok-thirty-two-levels",
    "validate_structured_payload:depth-ok-sixty-three-levels",
    "validate_structured_payload:depth-ok-sixty-four-levels",
    "validate_structured_payload:depth-ok-sixty-four-levels-of-lists",
    "validate_structured_payload:depth-ok-sixty-four-levels-ending-empty",
    "validate_structured_payload:depth-ok-sixty-three-levels-ending-empty",
    "validate_structured_payload:depth-ok-sixty-three-levels-ending-empty-list",
    "validate_structured_payload:depth-ok-sixty-four-levels-wide-at-the-bottom",
    "validate_structured_payload:depth-ok-wide-and-shallow",
    "validate_structured_payload:depth-too-deep-sixty-five-levels",
    "validate_structured_payload:depth-too-deep-sixty-five-levels-of-lists",
    "validate_structured_payload:depth-too-deep-sixty-five-levels-ending-empty",
    "validate_structured_payload:depth-too-deep-sixty-four-levels-ending-empty-list",
    "validate_structured_payload:depth-too-deep-sixty-five-levels-ending-empty-list",
    "validate_structured_payload:depth-too-deep-sixty-six-levels",
    "validate_structured_payload:depth-too-deep-hundred-levels",
    "validate_structured_payload:depth-too-deep-two-hundred-levels",
    "validate_structured_payload:depth-too-deep-one-deep-branch-among-many",
    "validate_structured_payload:depth-too-deep-deep-in-a-list",
    "validate_structured_payload:depth-too-deep-deep-below-wide",
    "validate_structured_payload:depth-custom-field",
    "validate_structured_payload:key-not-a-string-int",
    "validate_structured_payload:key-not-a-string-zero",
    "validate_structured_payload:key-not-a-string-true",
    "validate_structured_payload:key-not-a-string-none",
    "validate_structured_payload:key-not-a-string-float",
    "validate_structured_payload:key-not-a-string-tuple",
    "validate_structured_payload:key-not-a-string-bytes",
    "validate_structured_payload:key-not-a-string-decimal",
    "validate_structured_payload:key-not-a-string-date",
    "validate_structured_payload:key-not-a-string-frozenset",
    "validate_structured_payload:key-not-a-string-negative",
    "validate_structured_payload:key-not-a-string-huge-int",
    "validate_structured_payload:key-not-a-string-nan",
    "validate_structured_payload:key-not-a-string-empty-tuple",
    "validate_structured_payload:key-not-a-string-surrogate-bytes",
    "validate_structured_payload:key-not-a-string-nested",
    "validate_structured_payload:key-not-a-string-in-a-list",
    "validate_structured_payload:key-not-a-string-after-string-keys",
    "validate_structured_payload:key-not-a-string-reports-the-first-one",
    "validate_structured_payload:key-not-a-string-beats-depth-at-the-root",
    "validate_structured_payload:key-not-a-string-in-the-last-branch-is-found-first",
    "validate_structured_payload:depth-in-the-last-branch-is-found-first",
    "validate_structured_payload:key-not-a-string-and-nan",
    "validate_structured_payload:key-repr-non-ascii",
    "validate_structured_payload:key-repr-text-like-bytes",
    "validate_structured_payload:tuple-value-is-not-walked",
    "validate_structured_payload:tuple-hides-a-non-string-key",
    "validate_structured_payload:tuple-holds-a-tuple-key",
    "validate_structured_payload:tuple-holds-a-bytes-key",
    "validate_structured_payload:tuple-holds-a-nan",
    "validate_structured_payload:tuple-holds-a-set",
    "validate_structured_payload:json-nan",
    "validate_structured_payload:json-nan-nested",
    "validate_structured_payload:json-infinity",
    "validate_structured_payload:json-infinity-nested",
    "validate_structured_payload:json-minus-infinity",
    "validate_structured_payload:json-minus-infinity-nested",
    "validate_structured_payload:json-nan-after-a-valid-value",
    "validate_structured_payload:json-not-serializable-set",
    "validate_structured_payload:json-not-serializable-empty-set",
    "validate_structured_payload:json-not-serializable-frozenset",
    "validate_structured_payload:json-not-serializable-bytes",
    "validate_structured_payload:json-not-serializable-bytearray",
    "validate_structured_payload:json-not-serializable-decimal",
    "validate_structured_payload:json-not-serializable-date",
    "validate_structured_payload:json-not-serializable-datetime",
    "validate_structured_payload:json-not-serializable-path",
    "validate_structured_payload:json-not-serializable-exception",
    "validate_structured_payload:json-not-serializable-nested-set",
    "validate_structured_payload:json-unserializable-before-a-nan",
    "validate_structured_payload:json-nan-before-unserializable",
    "validate_structured_payload:json-integer-at-the-text-limit",
    "validate_structured_payload:json-integer-one-digit-over-the-text-limit",
    "validate_structured_payload:json-negative-integer-at-the-text-limit",
    "validate_structured_payload:json-negative-integer-one-digit-over-the-text-limit",
    "validate_structured_payload:json-integer-far-over-the-text-limit",
    "validate_structured_payload:json-integer-over-the-text-limit-in-a-list",
    "validate_structured_payload:json-large-integer-below-the-text-limit",
    "validate_structured_payload:key-integer-at-the-text-limit",
    "validate_structured_payload:key-integer-one-digit-over-the-text-limit",
    "validate_structured_payload:json-lone-surrogate-text-is-fine",
    "validate_structured_payload:json-control-characters-are-fine",
    "validate_structured_view_block:valid",
    "validate_structured_view_block:valid-custom-field",
    "validate_structured_view_block:valid-with-experiment-keys",
    "validate_structured_view_block:empty-mapping",
    "validate_structured_view_block:empty-mapping-custom-field",
    "validate_structured_view_block:not-a-mapping-none",
    "validate_structured_view_block:not-a-mapping-list",
    "validate_structured_view_block:not-a-mapping-text",
    "validate_structured_view_block:not-a-mapping-empty-text",
    "validate_structured_view_block:not-a-mapping-int",
    "validate_structured_view_block:not-a-mapping-true",
    "validate_structured_view_block:not-a-mapping-tuple",
    "validate_structured_view_block:not-a-mapping-bytes",
    "validate_structured_view_block:not-a-mapping-float",
    "validate_structured_view_block:not-a-mapping-set",
    "validate_structured_view_block:not-a-mapping-decimal",
    "validate_structured_view_block:not-a-mapping-custom-field",
    "validate_structured_view_block:unknown-key",
    "validate_structured_view_block:unknown-keys-are-sorted",
    "validate_structured_view_block:experiment-prefix-is-ignored",
    "validate_structured_view_block:upper-experiment-prefix-is-unknown",
    "validate_structured_view_block:non-ascii-unknown-keys",
    "validate_structured_view_block:unknown-key-custom-field",
    "validate_structured_view_block:path-relative",
    "validate_structured_view_block:path-nested",
    "validate_structured_view_block:path-padded",
    "validate_structured_view_block:path-any-text",
    "validate_structured_view_block:path-non-ascii",
    "validate_structured_view_block:path-surrogate",
    "validate_structured_view_block:path-backslashes",
    "validate_structured_view_block:path-zero-width-space",
    "validate_structured_view_block:path-absolute",
    "validate_structured_view_block:path-dot-dot",
    "validate_structured_view_block:path-crlf-inside",
    "validate_structured_view_block:path-long",
    "validate_structured_view_block:path-invalid-absent",
    "validate_structured_view_block:path-invalid-none",
    "validate_structured_view_block:path-invalid-empty",
    "validate_structured_view_block:path-invalid-space",
    "validate_structured_view_block:path-invalid-whitespace",
    "validate_structured_view_block:path-invalid-no-break-space",
    "validate_structured_view_block:path-invalid-line-separator",
    "validate_structured_view_block:path-invalid-int",
    "validate_structured_view_block:path-invalid-zero",
    "validate_structured_view_block:path-invalid-true",
    "validate_structured_view_block:path-invalid-false",
    "validate_structured_view_block:path-invalid-float",
    "validate_structured_view_block:path-invalid-list",
    "validate_structured_view_block:path-invalid-empty-list",
    "validate_structured_view_block:path-invalid-mapping",
    "validate_structured_view_block:path-invalid-bytes",
    "validate_structured_view_block:path-invalid-decimal",
    "validate_structured_view_block:path-invalid-custom-field",
    "validate_structured_view_block:hash-valid-lowercase",
    "validate_structured_view_block:hash-valid-all-zero",
    "validate_structured_view_block:hash-valid-all-f",
    "validate_structured_view_block:hash-valid-padded",
    "validate_structured_view_block:hash-valid-padded-with-newlines",
    "validate_structured_view_block:hash-valid-padded-with-no-break-space",
    "validate_structured_view_block:hash-invalid-absent",
    "validate_structured_view_block:hash-invalid-none",
    "validate_structured_view_block:hash-invalid-empty",
    "validate_structured_view_block:hash-invalid-space",
    "validate_structured_view_block:hash-invalid-whitespace",
    "validate_structured_view_block:hash-invalid-int",
    "validate_structured_view_block:hash-invalid-true",
    "validate_structured_view_block:hash-invalid-list",
    "validate_structured_view_block:hash-invalid-mapping",
    "validate_structured_view_block:hash-invalid-bytes",
    "validate_structured_view_block:hash-invalid-decimal",
    "validate_structured_view_block:hash-invalid-uppercase-hex",
    "validate_structured_view_block:hash-invalid-mixed-case-hex",
    "validate_structured_view_block:hash-invalid-uppercase-prefix",
    "validate_structured_view_block:hash-invalid-sixty-three-digits",
    "validate_structured_view_block:hash-invalid-sixty-five-digits",
    "validate_structured_view_block:hash-invalid-no-digits",
    "validate_structured_view_block:hash-invalid-one-digit",
    "validate_structured_view_block:hash-invalid-no-prefix",
    "validate_structured_view_block:hash-invalid-other-algorithm",
    "validate_structured_view_block:hash-invalid-md5",
    "validate_structured_view_block:hash-invalid-hex-prefix",
    "validate_structured_view_block:hash-invalid-non-hex-letter",
    "validate_structured_view_block:hash-invalid-one-non-hex-letter",
    "validate_structured_view_block:hash-invalid-inner-space",
    "validate_structured_view_block:hash-invalid-inner-newline",
    "validate_structured_view_block:hash-invalid-trailing-text",
    "validate_structured_view_block:hash-invalid-two-digests",
    "validate_structured_view_block:hash-invalid-fullwidth-digits",
    "validate_structured_view_block:hash-invalid-arabic-indic-digits",
    "validate_structured_view_block:hash-invalid-zero-width-space",
    "validate_structured_view_block:hash-invalid-surrogate",
    "validate_structured_view_block:hash-invalid-non-ascii",
    "validate_structured_view_block:hash-invalid-colon-missing",
    "validate_structured_view_block:hash-invalid-double-colon",
    "validate_structured_view_block:hash-invalid-long",
    "validate_structured_view_block:hash-invalid-custom-field",
    "validate_structured_view_block:everything-wrong-keeps-the-order",
    "validate_structured_view_block:everything-wrong-custom-field",
    "validate_structured_view_block:unknown-key-is-an-int",
    "validate_structured_view_block:unknown-keys-of-mixed-types",
):
    CASES.retire(vector_id, MOVED)
# A source_id padded with whitespace is now refused by the frontmatter check, and every check resolves the manifest
# entry by the stripped id. These vectors froze the padded id passing; the new outcomes are the `subject-through-a-padded-source-id`,
# `source-id-is-blank` and `blank-source-id-reaches-no-entry` vectors here and the padded ones in _core_records.
PADDED = "withdrawn: a padded source_id is now refused and its manifest entry resolved stripped, so the frozen outcome no longer holds"
for vector_id in ("check_frontmatter:source-id-padded-is-valid", "check_host_capture:source-id-is-padded-so-it-misses-the-entry",
                  "check_execution_evidence:source-id-is-padded", "check_market_evidence:source-id-is-padded"):
    CASES.retire(vector_id, PADDED)
# Text added to _core_records after the status and usability lookups made those two backstops ambiguous there.
CASES.retire("check_frontmatter:has-no-get-none", MOVED + "; guards were [[\"frontmatter.get(\\\"type\\\")\", null]]; backstops were [[\"frontmatter.get(name)\", 1], [\"frontmatter.get(\\\"status\\\")\", null], [\"frontmatter.get(\\\"evidence_usable\\\")\", null], [\"frontmatter.get(name)\", 2], [\"frontmatter.get(name)\", 3], [\"frontmatter.get(name)\", 4], [\"frontmatter.get(\\\"normalizer\\\")\", 2], [\"evaluate_html_usability(frontmatter)\", null]]")
CASES.retire("check_frontmatter:has-no-get-list", MOVED + "; guards were [[\"frontmatter.get(\\\"type\\\")\", null]]; backstops were [[\"frontmatter.get(name)\", 1], [\"frontmatter.get(\\\"status\\\")\", null], [\"frontmatter.get(\\\"evidence_usable\\\")\", null], [\"frontmatter.get(name)\", 2], [\"frontmatter.get(name)\", 3], [\"frontmatter.get(name)\", 4], [\"frontmatter.get(\\\"normalizer\\\")\", 2], [\"evaluate_html_usability(frontmatter)\", null]]")
CASES.retire("check_frontmatter:has-no-get-text", MOVED + "; guards were [[\"frontmatter.get(\\\"type\\\")\", null]]; backstops were [[\"frontmatter.get(name)\", 1], [\"frontmatter.get(\\\"status\\\")\", null], [\"frontmatter.get(\\\"evidence_usable\\\")\", null], [\"frontmatter.get(name)\", 2], [\"frontmatter.get(name)\", 3], [\"frontmatter.get(name)\", 4], [\"frontmatter.get(\\\"normalizer\\\")\", 2], [\"evaluate_html_usability(frontmatter)\", null]]")
CASES.retire("check_frontmatter:has-no-get-int", MOVED + "; guards were [[\"frontmatter.get(\\\"type\\\")\", null]]; backstops were [[\"frontmatter.get(name)\", 1], [\"frontmatter.get(\\\"status\\\")\", null], [\"frontmatter.get(\\\"evidence_usable\\\")\", null], [\"frontmatter.get(name)\", 2], [\"frontmatter.get(name)\", 3], [\"frontmatter.get(name)\", 4], [\"frontmatter.get(\\\"normalizer\\\")\", 2], [\"evaluate_html_usability(frontmatter)\", null]]")
CASES.retire("check_frontmatter:has-no-get-tuple", MOVED + "; guards were [[\"frontmatter.get(\\\"type\\\")\", null]]; backstops were [[\"frontmatter.get(name)\", 1], [\"frontmatter.get(\\\"status\\\")\", null], [\"frontmatter.get(\\\"evidence_usable\\\")\", null], [\"frontmatter.get(name)\", 2], [\"frontmatter.get(name)\", 3], [\"frontmatter.get(name)\", 4], [\"frontmatter.get(\\\"normalizer\\\")\", 2], [\"evaluate_html_usability(frontmatter)\", null]]")
# The applicability tests, the normalizer name and the section scan moved to _core_records, so a refusal from inside
# them is guarded, or backed up, by this stem's call of the core function.
MOVED_GUARD = ("guards changed when code moved to _core_records: the guard or backstop named a line that moved, and now "
               "names this stem's call of the core function")
CASES.restate("declares_foreign_normalizer:has-no-get-none", MOVED_GUARD + "; guards were [[\"frontmatter.get(\\\"normalizer\\\")\", 1]]")
CASES.restate("declares_foreign_normalizer:has-no-get-list", MOVED_GUARD + "; guards were [[\"frontmatter.get(\\\"normalizer\\\")\", 1]]")
CASES.restate("declares_foreign_normalizer:has-no-get-int", MOVED_GUARD + "; guards were [[\"frontmatter.get(\\\"normalizer\\\")\", 1]]")
CASES.restate("check_host_capture:frontmatter-has-no-get-none", MOVED_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 3]]; backstops were [[\"frontmatter.get(\\\"extraction_method\\\")\", 2]]")
CASES.restate("check_host_capture:frontmatter-has-no-get-list", MOVED_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 3]]; backstops were [[\"frontmatter.get(\\\"extraction_method\\\")\", 2]]")
CASES.restate("check_host_capture:frontmatter-has-no-get-text", MOVED_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 3]]; backstops were [[\"frontmatter.get(\\\"extraction_method\\\")\", 2]]")
CASES.restate("check_host_capture:manifest-entry-has-no-get-none", MOVED_GUARD + "; guards were [[\"record.get(\\\"kind\\\")\", 1]]; backstops were []")
CASES.restate("check_host_capture:manifest-entry-has-no-get-text", MOVED_GUARD + "; guards were [[\"record.get(\\\"kind\\\")\", 1]]; backstops were []")
CASES.restate("check_host_capture:manifest-entry-has-no-get-list", MOVED_GUARD + "; guards were [[\"record.get(\\\"kind\\\")\", 1]]; backstops were []")
CASES.restate("check_host_capture:manifest-entry-has-no-get-int", MOVED_GUARD + "; guards were [[\"record.get(\\\"kind\\\")\", 1]]; backstops were []")
CASES.restate("check_qualified_packet:config-has-no-get-none", MOVED_GUARD + "; guards were [[\"config.get(\\\"integrations\\\")\", null]]; backstops were []")
CASES.restate("check_qualified_packet:config-has-no-get-list", MOVED_GUARD + "; guards were [[\"config.get(\\\"integrations\\\")\", null]]; backstops were []")
CASES.restate("check_qualified_packet:config-has-no-get-text", MOVED_GUARD + "; guards were [[\"config.get(\\\"integrations\\\")\", null]]; backstops were []")
CASES.restate("check_qualified_packet:config-has-no-get-int", MOVED_GUARD + "; guards were [[\"config.get(\\\"integrations\\\")\", null]]; backstops were []")
CASES.restate("check_qualified_packet:config-has-no-get-tuple", MOVED_GUARD + "; guards were [[\"config.get(\\\"integrations\\\")\", null]]; backstops were []")
CASES.restate("check_qualified_packet:frontmatter-has-no-get-none", MOVED_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 4]]; backstops were [[\"frontmatter.get(\\\"qualified_context\\\")\", null]]")
CASES.restate("check_qualified_packet:frontmatter-has-no-get-list", MOVED_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 4]]; backstops were [[\"frontmatter.get(\\\"qualified_context\\\")\", null]]")
CASES.restate("check_qualified_packet:frontmatter-has-no-get-text", MOVED_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 4]]; backstops were [[\"frontmatter.get(\\\"qualified_context\\\")\", null]]")
CASES.restate("check_qualified_packet:frontmatter-has-no-get-int", MOVED_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 4]]; backstops were [[\"frontmatter.get(\\\"qualified_context\\\")\", null]]")
CASES.restate("check_qualified_packet:manifest-entry-has-no-get-none", MOVED_GUARD + "; guards were [[\"record.get(\\\"metadata\\\")\", 1]]; backstops were [[\"record.get(\\\"kind\\\")\", 2]]")
CASES.restate("check_qualified_packet:manifest-entry-has-no-get-text", MOVED_GUARD + "; guards were [[\"record.get(\\\"metadata\\\")\", 1]]; backstops were [[\"record.get(\\\"kind\\\")\", 2]]")
CASES.restate("check_qualified_packet:manifest-entry-has-no-get-list", MOVED_GUARD + "; guards were [[\"record.get(\\\"metadata\\\")\", 1]]; backstops were [[\"record.get(\\\"kind\\\")\", 2]]")
CASES.restate("check_qualified_packet:manifest-entry-has-no-get-int", MOVED_GUARD + "; guards were [[\"record.get(\\\"metadata\\\")\", 1]]; backstops were [[\"record.get(\\\"kind\\\")\", 2]]")
CASES.restate("check_execution_evidence:frontmatter-has-no-get-none", MOVED_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 5]]; backstops were [[\"frontmatter.get(\\\"execution_evidence\\\")\", null]]")
CASES.restate("check_execution_evidence:frontmatter-has-no-get-list", MOVED_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 5]]; backstops were [[\"frontmatter.get(\\\"execution_evidence\\\")\", null], [\"execution.normalized_issues(project_root, config, record, frontmatter)\", null]]")
CASES.restate("check_execution_evidence:frontmatter-has-no-get-text", MOVED_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 5]]; backstops were [[\"frontmatter.get(\\\"execution_evidence\\\")\", null], [\"execution.normalized_issues(project_root, config, record, frontmatter)\", null]]")
CASES.restate("check_execution_evidence:frontmatter-has-no-get-int", MOVED_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 5]]; backstops were [[\"frontmatter.get(\\\"execution_evidence\\\")\", null], [\"execution.normalized_issues(project_root, config, record, frontmatter)\", null]]")
CASES.restate("check_execution_evidence:manifest-entry-has-no-get-none", MOVED_GUARD + "; guards were [[\"record.get(\\\"metadata\\\")\", 2]]; backstops were [[\"record.get(\\\"kind\\\")\", 3]]")
CASES.restate("check_execution_evidence:manifest-entry-has-no-get-text", MOVED_GUARD + "; guards were [[\"record.get(\\\"metadata\\\")\", 2]]; backstops were [[\"record.get(\\\"kind\\\")\", 3]]")
CASES.restate("check_execution_evidence:manifest-entry-has-no-get-list", MOVED_GUARD + "; guards were [[\"record.get(\\\"metadata\\\")\", 2]]; backstops were [[\"record.get(\\\"kind\\\")\", 3]]")
CASES.restate("check_execution_evidence:manifest-entry-has-no-get-int", MOVED_GUARD + "; guards were [[\"record.get(\\\"metadata\\\")\", 2]]; backstops were [[\"record.get(\\\"kind\\\")\", 3]]")
CASES.restate("check_market_evidence:frontmatter-has-no-get-none", MOVED_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 6]]; backstops were [[\"frontmatter.get(\\\"market_evidence\\\")\", null]]")
CASES.restate("check_market_evidence:frontmatter-has-no-get-list", MOVED_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 6]]; backstops were [[\"frontmatter.get(\\\"market_evidence\\\")\", null]]")
CASES.restate("check_market_evidence:frontmatter-has-no-get-text", MOVED_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 6]]; backstops were [[\"frontmatter.get(\\\"market_evidence\\\")\", null], [\"market.normalized_issues(project_root, config, record, frontmatter)\", null]]")
CASES.restate("check_market_evidence:frontmatter-has-no-get-int", MOVED_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 6]]; backstops were [[\"frontmatter.get(\\\"market_evidence\\\")\", null], [\"market.normalized_issues(project_root, config, record, frontmatter)\", null]]")
CASES.restate("check_market_evidence:manifest-entry-has-no-get-none", MOVED_GUARD + "; guards were [[\"record.get(\\\"metadata\\\")\", 3]]; backstops were [[\"record.get(\\\"kind\\\")\", 4]]")
CASES.restate("check_market_evidence:manifest-entry-has-no-get-text", MOVED_GUARD + "; guards were [[\"record.get(\\\"metadata\\\")\", 3]]; backstops were [[\"record.get(\\\"kind\\\")\", 4]]")
CASES.restate("check_market_evidence:manifest-entry-has-no-get-list", MOVED_GUARD + "; guards were [[\"record.get(\\\"metadata\\\")\", 3]]; backstops were [[\"record.get(\\\"kind\\\")\", 4]]")
CASES.restate("check_market_evidence:manifest-entry-has-no-get-int", MOVED_GUARD + "; guards were [[\"record.get(\\\"metadata\\\")\", 3]]; backstops were [[\"record.get(\\\"kind\\\")\", 4]]")
CASES.restate("validate_document:configuration-has-no-get-list", MOVED_GUARD + "; guards were [[\"config.get(\\\"integrations\\\")\", null]]; backstops were []")
CASES.restate("validate_document:configuration-has-no-get-text", MOVED_GUARD + "; guards were [[\"config.get(\\\"integrations\\\")\", null]]; backstops were []")
CASES.restate("validate_document:configuration-has-no-get-int", MOVED_GUARD + "; guards were [[\"config.get(\\\"integrations\\\")\", null]]; backstops were []")
CASES.restate("validate_document:configuration-has-no-get-tuple", MOVED_GUARD + "; guards were [[\"config.get(\\\"integrations\\\")\", null]]; backstops were []")
CASES.restate("validate_document:configuration-has-no-get-true", MOVED_GUARD + "; guards were [[\"config.get(\\\"integrations\\\")\", null]]; backstops were []")
CASES.restate("validate_document:body-is-none", MOVED_GUARD + "; guards were [[\"_SECTION_HEADING_RE.finditer(body)\", 1]]")
CASES.restate("validate_document:body-is-bytes", MOVED_GUARD + "; guards were [[\"_SECTION_HEADING_RE.finditer(body)\", 1]]")
# The manifest-entry lookup each gate made itself moved into _core_records._manifest_entry, which strips the id, so a
# refusal from that lookup is guarded by this stem's call of it.
MANIFEST_ENTRY_GUARD = ("guards changed when code moved to _core_records: the manifest-entry lookup moved into "
                        "_core_records._manifest_entry, and the guard now names this stem's call of it")
CASES.restate("check_host_capture:frontmatter-has-no-get-none", MANIFEST_ENTRY_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 3]]; backstops were [[\"_core_records.declares_host_capture(record, frontmatter)\", null]]")
CASES.restate("check_host_capture:frontmatter-has-no-get-list", MANIFEST_ENTRY_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 3]]; backstops were [[\"_core_records.declares_host_capture(record, frontmatter)\", null]]")
CASES.restate("check_host_capture:frontmatter-has-no-get-text", MANIFEST_ENTRY_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 3]]; backstops were [[\"_core_records.declares_host_capture(record, frontmatter)\", null]]")
CASES.restate("check_host_capture:manifest-has-no-get-none", MANIFEST_ENTRY_GUARD + "; guards were [[\"manifest_by_id.get(source_id, {})\", 1]]")
CASES.restate("check_host_capture:manifest-has-no-get-list", MANIFEST_ENTRY_GUARD + "; guards were [[\"manifest_by_id.get(source_id, {})\", 1]]")
CASES.restate("check_host_capture:manifest-has-no-get-text", MANIFEST_ENTRY_GUARD + "; guards were [[\"manifest_by_id.get(source_id, {})\", 1]]")
CASES.restate("check_qualified_packet:frontmatter-has-no-get-none", MANIFEST_ENTRY_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 4]]; backstops were [[\"_core_records.declares_qualified_packet(config, record, frontmatter)\", null]]")
CASES.restate("check_qualified_packet:frontmatter-has-no-get-list", MANIFEST_ENTRY_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 4]]; backstops were [[\"_core_records.declares_qualified_packet(config, record, frontmatter)\", null]]")
CASES.restate("check_qualified_packet:frontmatter-has-no-get-text", MANIFEST_ENTRY_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 4]]; backstops were [[\"_core_records.declares_qualified_packet(config, record, frontmatter)\", null]]")
CASES.restate("check_qualified_packet:frontmatter-has-no-get-int", MANIFEST_ENTRY_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 4]]; backstops were [[\"_core_records.declares_qualified_packet(config, record, frontmatter)\", null]]")
CASES.restate("check_qualified_packet:manifest-has-no-get-none", MANIFEST_ENTRY_GUARD + "; guards were [[\"manifest_by_id.get(source_id, {})\", 2]]")
CASES.restate("check_qualified_packet:manifest-has-no-get-list", MANIFEST_ENTRY_GUARD + "; guards were [[\"manifest_by_id.get(source_id, {})\", 2]]")
CASES.restate("check_qualified_packet:manifest-has-no-get-text", MANIFEST_ENTRY_GUARD + "; guards were [[\"manifest_by_id.get(source_id, {})\", 2]]")
CASES.restate("check_execution_evidence:frontmatter-has-no-get-none", MANIFEST_ENTRY_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 5]]; backstops were [[\"_core_records.declares_execution_evidence(record, frontmatter)\", null]]")
CASES.restate("check_execution_evidence:frontmatter-has-no-get-list", MANIFEST_ENTRY_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 5]]; backstops were [[\"_core_records.declares_execution_evidence(record, frontmatter)\", null], [\"execution.normalized_issues(project_root, config, record, frontmatter)\", null]]")
CASES.restate("check_execution_evidence:frontmatter-has-no-get-text", MANIFEST_ENTRY_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 5]]; backstops were [[\"_core_records.declares_execution_evidence(record, frontmatter)\", null], [\"execution.normalized_issues(project_root, config, record, frontmatter)\", null]]")
CASES.restate("check_execution_evidence:frontmatter-has-no-get-int", MANIFEST_ENTRY_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 5]]; backstops were [[\"_core_records.declares_execution_evidence(record, frontmatter)\", null], [\"execution.normalized_issues(project_root, config, record, frontmatter)\", null]]")
CASES.restate("check_execution_evidence:manifest-has-no-get-none", MANIFEST_ENTRY_GUARD + "; guards were [[\"manifest_by_id.get(source_id, {})\", 3]]")
CASES.restate("check_execution_evidence:manifest-has-no-get-list", MANIFEST_ENTRY_GUARD + "; guards were [[\"manifest_by_id.get(source_id, {})\", 3]]")
CASES.restate("check_execution_evidence:manifest-has-no-get-text", MANIFEST_ENTRY_GUARD + "; guards were [[\"manifest_by_id.get(source_id, {})\", 3]]")
CASES.restate("check_market_evidence:frontmatter-has-no-get-none", MANIFEST_ENTRY_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 6]]; backstops were [[\"_core_records.declares_market_evidence(record, frontmatter)\", null]]")
CASES.restate("check_market_evidence:frontmatter-has-no-get-list", MANIFEST_ENTRY_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 6]]; backstops were [[\"_core_records.declares_market_evidence(record, frontmatter)\", null]]")
CASES.restate("check_market_evidence:frontmatter-has-no-get-text", MANIFEST_ENTRY_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 6]]; backstops were [[\"_core_records.declares_market_evidence(record, frontmatter)\", null], [\"market.normalized_issues(project_root, config, record, frontmatter)\", null]]")
CASES.restate("check_market_evidence:frontmatter-has-no-get-int", MANIFEST_ENTRY_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 6]]; backstops were [[\"_core_records.declares_market_evidence(record, frontmatter)\", null], [\"market.normalized_issues(project_root, config, record, frontmatter)\", null]]")
CASES.restate("check_market_evidence:manifest-has-no-get-none", MANIFEST_ENTRY_GUARD + "; guards were [[\"manifest_by_id.get(source_id, {})\", 4]]")
CASES.restate("check_market_evidence:manifest-has-no-get-list", MANIFEST_ENTRY_GUARD + "; guards were [[\"manifest_by_id.get(source_id, {})\", 4]]")
CASES.restate("check_market_evidence:manifest-has-no-get-text", MANIFEST_ENTRY_GUARD + "; guards were [[\"manifest_by_id.get(source_id, {})\", 4]]")
CASES.restate("check_usage_evidence:frontmatter-has-no-get-none", MANIFEST_ENTRY_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 7]]")
CASES.restate("check_usage_evidence:frontmatter-has-no-get-list", MANIFEST_ENTRY_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 7]]")
CASES.restate("check_usage_evidence:frontmatter-has-no-get-text", MANIFEST_ENTRY_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 7]]")
CASES.restate("check_usage_evidence:frontmatter-has-no-get-int", MANIFEST_ENTRY_GUARD + "; guards were [[\"frontmatter.get(\\\"source_id\\\")\", 7]]")
CASES.restate("check_usage_evidence:manifest-has-no-get-none", MANIFEST_ENTRY_GUARD + "; guards were [[\"manifest_by_id.get(source_id, {})\", 5]]")
CASES.restate("check_usage_evidence:manifest-has-no-get-list", MANIFEST_ENTRY_GUARD + "; guards were [[\"manifest_by_id.get(source_id, {})\", 5]]")
CASES.restate("check_usage_evidence:manifest-has-no-get-text", MANIFEST_ENTRY_GUARD + "; guards were [[\"manifest_by_id.get(source_id, {})\", 5]]")
