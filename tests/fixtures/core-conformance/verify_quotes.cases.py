"""Conformance cases for ``verify_quotes``: inputs and the intended outcome of each.

Quote matching and location anchors are defined in ``_core_quotes`` and only passed on
here; their vectors are in that stem's file, and the ledger below retires them here. A
value case names no value; capture stores what the basis returns. A refusal case names
the class reference and message it expects and, as ``guard``, the expression or statement
of the stem the exception comes from.

What the stem does with the file system, the clock, the environment and the process
(reading the config and the pages, the command line) is excluded as ``effectful``; the
functions that check their arguments before the first such read are covered up to that
read, and the statements from it on are declared unreached. Loading a sibling script is not
such a read, so the functions that name the question page, the normalized-records
directory, a record and its sidecar are covered: a configuration they refuse is refused
with ``SystemExit`` by the sibling that validates it. Every pure function is covered.
Comments say why an input was chosen.
"""

from decimal import Decimal
from pathlib import Path

from tests._conformance_cases import Cases

CASES = Cases("verify_quotes")

# ----------------------------------------------------------------------------- constants
for name in ("SCHEMA_VERSION", "EXIT_OK", "EXIT_NOT_VERIFIED", "EXIT_INVALID", "RESULT_SOURCE_NOT_NORMALIZED",
             "RESULT_STRUCTURED_VIEW_MISSING", "RESULT_STRUCTURED_VIEW_CORRUPT",
             "RESULT_ANCHOR_POINTER_NOT_FOUND", "RESULT_ANCHOR_TARGET_NOT_SCALAR", "RESULT_ANCHOR_VALUE_MISMATCH",
             "GROUNDING_FORM_QUOTE", "GROUNDING_FORM_ANCHOR", "GROUNDING_FORMS", "ANCHOR_ENTRY_FIELDS",
             "ANCHOR_POLICY", "GROUNDING_QUOTE_INVALID", "GROUNDING_ANCHOR_INVALID", "ANCHOR_REMEDIATION",
             "ANCHOR_REMEDIATION_FALLBACK"):
    CASES.constant(name)

# ----------------------------------------------------------------------------- VerifyQuotesError
# The constructor fills in what the shared refusal type needs: exit code 2, no recoverable flag, no remediation,
# a text line that is the bare message, and an empty details mapping for a missing or empty one.
CASES.value("VerifyQuotesError", "code-and-message", args=["SLUG_INVALID", "bad slug"])
CASES.value("VerifyQuotesError", "details", args=["PAGE_INVALID", "m"], kwargs={"details": {"slug": "q", "index": 1}})
CASES.value("VerifyQuotesError", "empty-details-become-a-fresh-mapping", args=["C", "m"], kwargs={"details": {}})
CASES.value("VerifyQuotesError", "none-details-become-a-fresh-mapping", args=["C", "m"], kwargs={"details": None})
CASES.value("VerifyQuotesError", "exit-code", args=["C", "m"], kwargs={"exit_code": 1})
CASES.value("VerifyQuotesError", "exit-code-zero", args=["C", "m"], kwargs={"exit_code": 0})
CASES.value("VerifyQuotesError", "recoverable-true", args=["C", "m"], kwargs={"recoverable": True})
CASES.value("VerifyQuotesError", "recoverable-false", args=["C", "m"], kwargs={"recoverable": False})
CASES.value("VerifyQuotesError", "remediation", args=["C", "m"], kwargs={"remediation": "Fix it."})
CASES.value("VerifyQuotesError", "every-option-in-order", args=["C", "m"], kwargs={
    "details": {"b": 1, "a": 2}, "exit_code": 3, "recoverable": True, "remediation": "r"})
CASES.value("VerifyQuotesError", "every-option-reordered", args=["C", "m"], kwargs={
    "remediation": "r", "recoverable": False, "exit_code": 4, "details": {"a": [1]}})
CASES.value("VerifyQuotesError", "message-with-line-breaks-and-non-ascii", args=["C", "a\r\nb\u00e9\u65e5"])
CASES.value("VerifyQuotesError", "empty-code-and-message", args=["", ""])
CASES.value("VerifyQuotesError", "message-with-lone-surrogate", args=["C", "a\ud800"])
CASES.value("VerifyQuotesError", "exit-code-is-made-an-int", args=["C", "m"], kwargs={"exit_code": 2.9})
CASES.value("VerifyQuotesError", "exit-code-true-is-one", args=["C", "m"], kwargs={"exit_code": True})
CASES.value("VerifyQuotesError", "code-and-message-are-not-checked", args=[None, 5])
CASES.value("VerifyQuotesError", "details-of-another-type-are-kept-when-true", args=["C", "m"], kwargs={"details": [1]})
CASES.value("VerifyQuotesError", "empty-list-details-become-a-mapping", args=["C", "m"], kwargs={"details": []})

# ----------------------------------------------------------------------------- validate_slug
for slug, value in (("plain", "abc"), ("padded", "  abc \n"), ("inner-space", "a b"), ("dash-and-underscore", "a-b_c"),
                    ("dot-inside", "a.b"), ("dot-at-end", "a."), ("two-dots-inside", "a..b"), ("non-ascii", "caf\u00e9"),
                    ("cjk", "\u65e5\u672c"), ("digits", "123"), ("colon", "a:b"), ("tab-inside", "a\tb"), ("line-feed-inside", "a\nb"),
                    ("nbsp-padded", "\u00a0abc\u00a0"), ("ideographic-padded", "\u3000abc\u3000"), ("zero-width-space-is-kept", "\u200b"),
                    ("zero-width-space-then-dot", "\u200b.x"), ("lone-surrogate", "\ud800"), ("hash", "#a"), ("tilde", "~a"),
                    ("single-character", "a"), ("long", "x" * 500), ("question-mark", "a?b"), ("percent-encoded-slash", "a%2Fb"),
                    ("fullwidth-slash-is-not-a-slash", "a\uff0fb"), ("division-slash-is-not-a-slash", "a\u2215b"),
                    ("fullwidth-backslash-is-not-a-backslash", "a\uff3cb"), ("fullwidth-dot-start", "\uff0ea"),
                    ("dot-after-padding-inside", "a .b"), ("dash-start", "-a"), ("underscore-start", "_a")):
    CASES.value("validate_slug", f"valid-{slug}", args=[value])
CASES.value("validate_slug", "valid-by-keyword", kwargs={"slug": " keyword "})
for slug, value, guard in (("empty", "", "not clean_slug"), ("spaces", "   ", "not clean_slug"), ("line-feed", "\n", "not clean_slug"),
                           ("tab-and-crlf", "\t\r\n", "not clean_slug"), ("nbsp-only", "\u00a0", "not clean_slug"),
                           ("ideographic-only", "\u3000", "not clean_slug"), ("form-feed-only", "\x0c", "not clean_slug"),
                           ("next-line-only", "\x85", "not clean_slug"),
                           ("slash-inside", "a/b", '"/" in clean_slug'), ("slash-first", "/a", '"/" in clean_slug'),
                           ("slash-last", "a/", '"/" in clean_slug'), ("slash-only", "/", '"/" in clean_slug'),
                           ("path-with-parent", "a/../x", '"/" in clean_slug'), ("slash-after-padding", " a/b ", '"/" in clean_slug'),
                           ("backslash-inside", "a\\b", r'"\\" in clean_slug'), ("backslash-only", "\\", r'"\\" in clean_slug'),
                           ("backslash-first", "\\a", r'"\\" in clean_slug'), ("backslash-last", "a\\", r'"\\" in clean_slug'),
                           ("hidden", ".hidden", 'clean_slug.startswith(".")'), ("dot", ".", 'clean_slug.startswith(".")'),
                           ("dotdot", "..", 'clean_slug.startswith(".")'), ("hidden-after-padding", "  .x  ", 'clean_slug.startswith(".")'),
                           ("hidden-after-nbsp", "\u00a0.x", 'clean_slug.startswith(".")'), ("dot-config", ".git", 'clean_slug.startswith(".")'),
                           ("dot-with-line-feed", "\n.x", 'clean_slug.startswith(".")')):
    CASES.refusal("validate_slug", f"invalid-{slug}", args=[value], raises="stem.VerifyQuotesError",
                  message=f"invalid question slug: {value}", guard=guard)
CASES.refusal("validate_slug", "invalid-empty-bytes", args=[b""], raises="stem.VerifyQuotesError",
              message="invalid question slug: b''", guard="not clean_slug")
for slug, value, kind in (("none", None, "NoneType"), ("int", 5, "int"), ("list", ["a"], "list"), ("path", Path("a"), "PosixPath")):
    CASES.refusal("validate_slug", f"not-text-{slug}", args=[value], raises="builtins.AttributeError",
                  message=f"'{kind}' object has no attribute 'strip'", guard="slug.strip()")
CASES.refusal("validate_slug", "slash-and-backslash", args=["a/b\\c"], raises="stem.VerifyQuotesError",
              message="invalid question slug: a/b\\c", guard='"/" in clean_slug', backstop=r'"\\" in clean_slug')
# Text tests on bytes raise a TypeError at the first of them; the four tests are one condition.
CASES.refusal("validate_slug", "bytes-have-no-slash-test", args=[b"abc"], raises="builtins.TypeError",
              message="a bytes-like object is required, not 'str'",
              guard=r'not clean_slug or "/" in clean_slug or "\\" in clean_slug or clean_slug.startswith(".")')

# ----------------------------------------------------------------------------- the paths of the workspace
# These only join and validate names; the scripts that know the layout are loaded from the scripts directory. A
# configuration that names a path the workspace must not use is refused with SystemExit by the script that validates it.
WS = Path("ws")
EXIT = "builtins.SystemExit"
QUESTIONS = "question_status.questions_directory(project_root, config)"
SOURCE_PATHS = "normalize.source_paths(config)"
for slug, root, config, value in (
        ("default", WS, {}, "q1"), ("slug-is-stripped", WS, {}, " q1 \n"), ("slug-keeps-its-dots-inside", WS, {}, "a.b"),
        ("slug-ending-in-the-suffix", WS, {}, "q1.md"), ("slug-non-ascii", WS, {}, "caf\u00e9"), ("slug-with-a-colon", WS, {}, "a:b"),
        ("slug-with-spaces-inside", WS, {}, "a b"), ("root-is-absolute", Path("/ws"), {}, "q1"), ("root-is-empty", Path(""), {}, "q1"),
        ("root-has-several-parts", Path("a/b"), {}, "q1"),
        ("wiki-root-set", WS, {"wiki": {"root": "docs/w"}}, "q1"), ("wiki-root-padded", WS, {"wiki": {"root": "  w  "}}, "q1"),
        ("wiki-root-with-a-backslash", WS, {"wiki": {"root": "docs\\w"}}, "q1"), ("wiki-root-with-a-trailing-slash", WS, {"wiki": {"root": "w/"}}, "q1"),
        ("wiki-root-with-a-dot", WS, {"wiki": {"root": "./w"}}, "q1"), ("wiki-root-is-one-dot", WS, {"wiki": {"root": "."}}, "q1"),
        ("wiki-without-a-root", WS, {"wiki": {}}, "q1"), ("wiki-root-is-not-text", WS, {"wiki": {"root": 5}}, "q1"),
        ("wiki-root-is-none", WS, {"wiki": {"root": None}}, "q1"), ("wiki-is-none", WS, {"wiki": None}, "q1"),
        ("wiki-is-text", WS, {"wiki": "docs"}, "q1"), ("wiki-is-a-list", WS, {"wiki": [{"root": "docs"}]}, "q1"),
        ("other-keys-are-not-read", WS, {"sources": {"normalized_dir": "x"}, "other": 1}, "q1")):
    CASES.value("question_path", slug, args=[root, config, value])
CASES.value("question_path", "by-keyword", kwargs={"project_root": WS, "config": {}, "slug": "q1"})
for slug, value, guard in (("empty-slug", "", "not clean_slug"), ("blank-slug", " \t ", "not clean_slug"), ("slug-with-a-slash", "a/b", '"/" in clean_slug'),
                           ("slug-with-a-backslash", "a\\b", r'"\\" in clean_slug'), ("hidden-slug", ".q", 'clean_slug.startswith(".")')):
    CASES.refusal("question_path", f"invalid-{slug}", args=[WS, {}, value], raises="stem.VerifyQuotesError",
                  message=f"invalid question slug: {value}", guard=guard)
CASES.refusal("question_path", "slug-is-none", args=[WS, {}, None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'strip'", guard="slug.strip()")
for slug, wiki_root, message in (
        ("empty", "", "research.yml wiki.root must be a non-empty workspace-relative path"),
        ("blank", "  ", "research.yml wiki.root must be a non-empty workspace-relative path"),
        ("url", "https://example.com/w", "research.yml wiki.root must be a workspace-relative path, not a URL: https://example.com/w"),
        ("scheme", "file:w", "research.yml wiki.root must be a workspace-relative path, not a URL: file:w"),
        ("drive", "c:\\w", "research.yml wiki.root must be a workspace-relative path, not a URL: c:\\w"),
        ("absolute", "/w", "research.yml wiki.root must be a workspace-relative path, not an absolute path: /w"),
        ("backslash-absolute", "\\w", "research.yml wiki.root must be a workspace-relative path, not an absolute path: \\w"),
        ("parent", "../w", "research.yml wiki.root must be a workspace-relative path without '..': ../w"),
        ("parent-inside", "a/../w", "research.yml wiki.root must be a workspace-relative path without '..': a/../w")):
    CASES.refusal("question_path", f"wiki-root-{slug}", args=[WS, {"wiki": {"root": wiki_root}}, "q1"], raises=EXIT, message=message,
                  guard=QUESTIONS)
CASES.refusal("question_path", "config-is-none", args=[WS, None, "q1"], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=QUESTIONS)
CASES.refusal("question_path", "config-is-a-list", args=[WS, [], "q1"], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard=QUESTIONS)
CASES.refusal("question_path", "project-root-is-text", args=["ws", {}, "q1"], raises="builtins.TypeError",
              message="unsupported operand type(s) for /: 'str' and 'str'", guard=QUESTIONS)
CASES.refusal("question_path", "slug-is-checked-before-the-configuration", args=[WS, {"wiki": {"root": ""}}, ""],
              raises="stem.VerifyQuotesError", message="invalid question slug: ", guard="not clean_slug")

for slug, config in (
        ("default", {}), ("sources-without-the-directory", {"sources": {}}), ("sources-is-none", {"sources": None}),
        ("sources-is-empty-text", {"sources": ""}), ("sources-is-zero", {"sources": 0}),
        ("directory-set", {"sources": {"normalized_dir": "sources/n"}}), ("directory-is-sources-itself", {"sources": {"normalized_dir": "sources"}}),
        ("directory-with-a-trailing-slash", {"sources": {"normalized_dir": "sources/n/"}}),
        ("directory-with-several-trailing-slashes", {"sources": {"normalized_dir": "sources/n//"}}),
        ("directory-with-a-backslash", {"sources": {"normalized_dir": "sources\\n"}}),
        ("directory-padded", {"sources": {"normalized_dir": "  sources/n  "}}), ("directory-with-a-dot", {"sources": {"normalized_dir": "sources/./n"}}),
        ("directory-nested", {"sources": {"normalized_dir": "sources/a/b/c"}}),
        ("manifest-set", {"sources": {"manifest_path": "sources/m.jsonl"}}),
        ("manifest-outside-the-sources", {"sources": {"manifest_path": "manifest.jsonl"}}),
        ("other-keys-are-not-read", {"wiki": {"root": "x"}, "other": 1})):
    CASES.value("normalized_root", slug, args=[WS, config])
for root_slug, root in (("absolute", Path("/ws")), ("empty", Path("")), ("several-parts", Path("a/b"))):
    CASES.value("normalized_root", f"project-root-is-{root_slug}", args=[root, {}])
CASES.value("normalized_root", "by-keyword", kwargs={"project_root": WS, "config": {"sources": {"normalized_dir": "sources/k"}}})
for slug, config, message in (
        ("sources-is-text", {"sources": "sources"}, "research.yml sources must be a mapping"),
        ("sources-is-a-list", {"sources": ["sources"]}, "research.yml sources must be a mapping"),
        ("sources-is-a-number", {"sources": 5}, "research.yml sources must be a mapping"),
        ("directory-outside-the-sources", {"sources": {"normalized_dir": "elsewhere"}},
         "research.yml sources.normalized_dir must be under the generated sources/ directory: elsewhere"),
        ("directory-is-a-prefix-of-sources", {"sources": {"normalized_dir": "sourcesx/n"}},
         "research.yml sources.normalized_dir must be under the generated sources/ directory: sourcesx/n"),
        ("directory-is-under-another-folder", {"sources": {"normalized_dir": "docs/sources/n"}},
         "research.yml sources.normalized_dir must be under the generated sources/ directory: docs/sources/n"),
        ("directory-is-empty", {"sources": {"normalized_dir": ""}}, "research.yml sources.normalized_dir must be a non-empty workspace-relative path"),
        ("directory-is-not-text", {"sources": {"normalized_dir": 5}}, "research.yml sources.normalized_dir must be a non-empty workspace-relative path"),
        ("directory-is-none", {"sources": {"normalized_dir": None}}, "research.yml sources.normalized_dir must be a non-empty workspace-relative path"),
        ("directory-is-absolute", {"sources": {"normalized_dir": "/sources/n"}},
         "research.yml sources.normalized_dir must be a workspace-relative path, not an absolute path: /sources/n"),
        ("directory-is-a-url", {"sources": {"normalized_dir": "https://x/sources"}},
         "research.yml sources.normalized_dir must be a workspace-relative path, not a URL: https://x/sources"),
        ("directory-leaves-the-workspace", {"sources": {"normalized_dir": "sources/../x"}},
         "research.yml sources.normalized_dir must be a workspace-relative path without '..': sources/../x"),
        ("manifest-is-empty", {"sources": {"manifest_path": " "}}, "research.yml sources.manifest_path must be a non-empty workspace-relative path"),
        ("manifest-is-absolute", {"sources": {"manifest_path": "/m.jsonl"}},
         "research.yml sources.manifest_path must be a workspace-relative path, not an absolute path: /m.jsonl"),
        ("manifest-leaves-the-workspace", {"sources": {"manifest_path": "../m.jsonl"}},
         "research.yml sources.manifest_path must be a workspace-relative path without '..': ../m.jsonl")):
    CASES.refusal("normalized_root", slug, args=[WS, config], raises=EXIT, message=message, guard=SOURCE_PATHS)
CASES.refusal("normalized_root", "config-is-none", args=[WS, None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=SOURCE_PATHS)
CASES.refusal("normalized_root", "config-is-a-list", args=[WS, []], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard=SOURCE_PATHS)
CASES.refusal("normalized_root", "project-root-is-text", args=["ws", {}], raises="builtins.TypeError",
              message="unsupported operand type(s) for /: 'str' and 'str'", guard="project_root / normalized_rel")

IDS = (("plain", "abc"), ("manifest-id", "data:keepa-b0abc123"), ("upper-is-lowered", "Data:Keepa-B0ABC123"), ("with-a-slash", "a/b"),
       ("with-spaces", "a b  c"), ("non-ascii", "caf\u00e9"), ("empty-is-source", ""))
for target in ("normalized_record_path", "structured_view_path"):
    ROOT_CALL = ("normalized_root(project_root, config)", 2 if target == "structured_view_path" else 1)
    for slug, value in IDS:
        CASES.value(target, f"id-{slug}", args=[WS, {}, value])
    CASES.value(target, "directory-set", args=[WS, {"sources": {"normalized_dir": "sources/n"}}, "a:b"])
    CASES.value(target, "directory-with-a-trailing-slash", args=[WS, {"sources": {"normalized_dir": "sources/n/"}}, "a:b"])
    CASES.value(target, "directory-is-sources-itself", args=[WS, {"sources": {"normalized_dir": "sources"}}, "a"])
    CASES.value(target, "project-root-is-absolute", args=[Path("/ws"), {}, "a"])
    CASES.value(target, "by-keyword", kwargs={"project_root": WS, "config": {}, "source_id": "a"})
    CASES.refusal(target, "directory-outside-the-sources", args=[WS, {"sources": {"normalized_dir": "elsewhere"}}, "a"], raises=EXIT,
                  message="research.yml sources.normalized_dir must be under the generated sources/ directory: elsewhere",
                  guard=ROOT_CALL)
    CASES.refusal(target, "sources-is-text", args=[WS, {"sources": "x"}, "a"], raises=EXIT, message="research.yml sources must be a mapping",
                  guard=ROOT_CALL)
    CASES.refusal(target, "config-is-none", args=[WS, None, "a"], raises="builtins.AttributeError",
                  message="'NoneType' object has no attribute 'get'",
                  guard=ROOT_CALL)
    CASES.refusal(target, "id-is-none", args=[WS, {}, None], raises="builtins.AttributeError",
                  message="'NoneType' object has no attribute 'lower'",
                  guard="_structured_view.sidecar_path(root, source_id)" if target == "structured_view_path" else "normalize.safe_source_id(source_id)")
    CASES.refusal(target, "id-is-a-number", args=[WS, {}, 5], raises="builtins.AttributeError",
                  message="'int' object has no attribute 'lower'",
                  guard="_structured_view.sidecar_path(root, source_id)" if target == "structured_view_path" else "normalize.safe_source_id(source_id)")
    CASES.refusal(target, "project-root-is-text", args=["ws", {}, "a"], raises="builtins.TypeError",
                  message="unsupported operand type(s) for /: 'str' and 'str'", guard="project_root / normalized_rel")

# ----------------------------------------------------------------------------- split_page
FM = "---\ntitle: A Study\nyear: 2020\n---\nBody text.\n"
for slug, text in (
        ("empty", ""), ("body-only", "Just a body.\nSecond line."), ("single-line-body", "one"), ("blank-first-line", "\n---\na: 1\n---\nbody"),
        ("opening-only", "---"), ("opening-only-with-newline", "---\n"), ("opening-and-yaml-but-no-closing", "---\na: 1\nbody"),
        ("opening-with-blanks", "  ---  \na: 1\n---\nbody"), ("opening-with-tab", "\t---\t\na: 1\n---\nbody"),
        ("opening-is-four-dashes", "----\na: 1\n---\nbody"), ("opening-has-text", "--- x\na: 1\n---\nbody"),
        ("opening-is-two-dashes", "--\na: 1\n---\nbody"), ("document-start-with-comment", "--- # c\na: 1\n---\nbody"),
        ("standard", FM), ("no-trailing-newline", "---\na: 1\n---\nbody"), ("empty-body", "---\na: 1\n---"),
        ("empty-body-with-newline", "---\na: 1\n---\n"), ("empty-frontmatter", "---\n---\nbody"), ("blank-frontmatter", "---\n\n\n---\nbody"),
        ("comment-frontmatter", "---\n# only a comment\n---\nbody"), ("body-with-more-rules", "---\na: 1\n---\nbody\n---\nmore\n---\n"),
        ("closing-with-blanks", "---\na: 1\n  ---  \nbody"), ("closing-with-tab", "---\na: 1\n---\t\nbody"),
        ("document-end-marker-is-not-a-closing", "---\na: 1\n...\nbody"),
        ("first-closing-wins", "---\na: 1\n---\nb: 2\n---\nbody"),
        ("body-keeps-blank-lines", "---\na: 1\n---\n\n\nbody\n\n"), ("body-trailing-newlines-are-dropped-once", "---\na: 1\n---\nbody\n\n\n"),
        ("crlf-lines", "---\r\na: 1\r\n---\r\nbody\r\nmore\r\n"), ("cr-only-lines", "---\ra: 1\r---\rbody\rmore"),
        ("mixed-line-ends", "---\r\na: 1\n---\rbody\r\nmore\nend"), ("crlf-without-frontmatter-is-untouched", "no\r\nfront\r\nmatter"),
        ("tab-after-a-comment-marker", "---\na: 1 #\tnote\n---\nbody"),
        ("scalar-frontmatter", "---\njust text\n---\nbody"), ("list-frontmatter", "---\n- a\n- b\n---\nbody"),
        ("number-frontmatter", "---\n42\n---\nbody"), ("null-frontmatter", "---\nnull\n---\nbody"), ("tilde-frontmatter", "---\n~\n---\nbody"),
        ("string-frontmatter-is-not-a-mapping", "---\n'a: 1'\n---\nbody"), ("true-frontmatter", "---\ntrue\n---\nbody"),
        ("nested", "---\nouter:\n  inner:\n    - 1\n    - two\n  flag: true\n---\nbody"),
        ("types", "---\nint: 1\nfloat: 1.5\nbool: false\nnone: null\nstr: text\nquoted: '1'\nlist: [1, 2]\nmap: {a: b}\n---\nbody"),
        ("special-floats", "---\nnan: .nan\ninf: .inf\nneg: -.inf\nzero: -0.0\n---\nbody"),
        ("large-int", "---\nbig: 123456789012345678901234567890\n---\nbody"), ("octal-and-hex", "---\no: 0o17\nh: 0x1F\nb: 0b11\n---\nbody"),
        ("yaml-1-1-booleans", "---\na: yes\nb: no\nc: on\nd: off\n---\nbody"), ("date", "---\nwhen: 2020-01-31\n---\nbody"),
        ("datetime", "---\nwhen: 2020-01-31 12:30:45\n---\nbody"), ("binary", "---\nblob: !!binary aGk=\n---\nbody"),
        ("set", "---\ns: !!set {a, b}\n---\nbody"), ("omap-is-a-list", "---\no: !!omap [a: 1, b: 2]\n---\nbody"),
        ("anchors-and-aliases", "---\nbase: &b {x: 1}\nuse: *b\n---\nbody"), ("merge-key", "---\nbase: &b {x: 1}\nuse:\n  <<: *b\n  y: 2\n---\nbody"),
        ("multiline-string", "---\ntext: |\n  one\n  two\nfolded: >\n  a\n  b\n---\nbody"),
        ("duplicate-keys-last-wins", "---\na: 1\na: 2\n---\nbody"), ("non-string-keys", "---\n1: a\ntrue: b\n2.5: c\n---\nbody"),
        ("non-ascii", "---\ntitle: Caf\u00e9 \u65e5\u672c\nemoji: \U0001f600\n---\nbody \u00e9"),
        ("unicode-escapes", '---\nt: "caf\\u00e9 \\U0001f600"\n---\nbody'),
        ("keys-keep-order", "---\nz: 1\na: 2\nm: 3\n---\nbody"),
        ("line-separator-ends-a-line", "---\na: 1\u2028---\nbody"), ("line-separator-inside-the-body", "---\na: 1\n---\nx\u2028y\u2029z"),
        ("next-line-ends-a-line", "---\na: 1\x85---\nbody"), ("vertical-tab-ends-a-line", "---\na: 1\x0b---\nbody"),
        ("form-feed-ends-a-line", "---\na: 1\n---\x0cbody"), ("file-separator-ends-a-line", "---\na: 1\n---\x1cbody"),
        ("nbsp-first-line-is-stripped", "\u00a0---\na: 1\n---\nbody"), ("zero-width-space-first-line-is-not", "\u200b---\na: 1\n---\nbody"),
        ("bom-first-line-is-not-stripped", "\ufeff---\na: 1\n---\nbody"),
        ("lone-surrogate-in-the-body", "---\na: 1\n---\nbody \ud800"), ("lone-surrogate-without-frontmatter", "\ud800"),
        ("long-body", "---\na: 1\n---\n" + "line\n" * 300), ("long-frontmatter", "---\n" + "".join(f"k{n}: {n}\n" for n in range(100)) + "---\nbody"),
        ("long-line", "---\nt: " + "x" * 600 + "\n---\nbody")):
    CASES.value("split_page", slug, args=[text])
CASES.value("split_page", "keyword-argument", kwargs={"text": FM})
YAML_ERROR = "raise VerifyQuotesError(\"PAGE_INVALID\", f\"Invalid frontmatter YAML: {exc}\") from exc"
SAFE_LOAD = 'safe_load_current("\\n".join(lines[1:closing]))'
CASES.refusal("split_page", "text-none", args=[None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'splitlines'", guard="text.splitlines()")
CASES.refusal("split_page", "text-int", args=[5], raises="builtins.AttributeError",
              message="'int' object has no attribute 'splitlines'", guard="text.splitlines()")
CASES.refusal("split_page", "text-list", args=[["---", "a: 1", "---"]], raises="builtins.AttributeError",
              message="'list' object has no attribute 'splitlines'", guard="text.splitlines()")
CASES.value("split_page", "text-bytes-are-split-as-bytes-and-never-equal-the-rule", args=[b"---\na: 1\n---\nbody"])
CASES.value("split_page", "text-bytes-without-frontmatter", args=[b"body"])
# Invalid YAML is a refusal with the parser's text; the message is worded by the YAML library and frozen as it is.
PREFIX = "Invalid frontmatter YAML: "
for slug, text, message in (
        ("unclosed-flow-sequence", "---\na: [1, 2\n---\nbody",
         PREFIX + 'while parsing a flow sequence\n  in "<unicode string>", line 1, column 4:\n    a: [1, 2\n       ^\n'
                  "expected ',' or ']', but got '<stream end>'\n"
                  '  in "<unicode string>", line 1, column 9:\n    a: [1, 2\n            ^'),
        ("bad-indentation", "---\na: 1\n b: 2\n---\nbody",
         PREFIX + 'mapping values are not allowed here\n  in "<unicode string>", line 2, column 3:\n     b: 2\n      ^'),
        ("nested-mapping-value", "---\na: b: c\n---\nbody",
         PREFIX + 'mapping values are not allowed here\n  in "<unicode string>", line 1, column 5:\n    a: b: c\n        ^'),
        ("tab-as-indentation", "---\na:\n\t- b\n---\nbody",
         PREFIX + "while scanning for the next token\nfound character '\\t' that cannot start any token\n"
                  '  in "<unicode string>", line 2, column 1:\n    \t- b\n    ^'),
        ("python-tag", "---\na: !!python/object:os.system x\n---\nbody",
         PREFIX + "could not determine a constructor for the tag 'tag:yaml.org,2002:python/object:os.system'\n"
                  '  in "<unicode string>", line 1, column 4:\n    a: !!python/object:os.system x\n       ^'),
        ("unknown-tag", "---\na: !foo bar\n---\nbody",
         PREFIX + "could not determine a constructor for the tag '!foo'\n"
                  '  in "<unicode string>", line 1, column 4:\n    a: !foo bar\n       ^'),
        ("undefined-alias", "---\na: *x\n---\nbody",
         PREFIX + "found undefined alias 'x'\n  in \"<unicode string>\", line 1, column 4:\n    a: *x\n       ^"),
        ("unterminated-quote", "---\na: 'x\n---\nbody",
         PREFIX + 'while scanning a quoted scalar\n  in "<unicode string>", line 1, column 4:\n    a: \'x\n       ^\n'
                  'found unexpected end of stream\n  in "<unicode string>", line 1, column 6:\n    a: \'x\n         ^'),
        ("block-mapping-ends-in-a-colon", "---\n: : :\n---\nbody",
         PREFIX + 'while parsing a block mapping\nexpected <block end>, but found \':\'\n'
                  '  in "<unicode string>", line 1, column 1:\n    : : :\n    ^'),
        ("incompatible-version", "---\n%YAML 9.9\na: 1\n---\nbody",
         PREFIX + 'found incompatible YAML document (version 1.* is required)\n'
                  '  in "<unicode string>", line 1, column 1:\n    %YAML 9.9\n    ^'),
        ("control-character", "---\na: \x00\n---\nbody",
         PREFIX + 'unacceptable character #x0000: special characters are not allowed\n  in "<unicode string>", position 3'),
        ("four-dashes-are-not-a-closing", "---\na: 1\n----\nbody\n---\nend",
         PREFIX + 'while scanning a simple key\n  in "<unicode string>", line 2, column 1:\n    ----\n    ^\n'
                  "could not find expected ':'\n"
                  '  in "<unicode string>", line 3, column 1:\n    body\n    ^'),
        ("tab-after-a-colon", "---\na:\tb\n---\nbody",
         PREFIX + "while scanning for the next token\nfound character '\\t' that cannot start any token\n"
                  '  in "<unicode string>", line 1, column 3:\n    a:\tb\n      ^'),
        ("version-directive-without-a-document", "---\n%YAML 1.1\n---\nbody",
         PREFIX + "expected '<document start>', but found '<stream end>'\n"
                  '  in "<unicode string>", line 1, column 10:\n    %YAML 1.1\n             ^'),
        ("unhashable-key", "---\n1: a\ntrue: b\n? [x]\n: c\n---\nbody",
         PREFIX + 'while constructing a mapping\n  in "<unicode string>", line 1, column 1:\n    1: a\n    ^\n'
                  'found unhashable key\n  in "<unicode string>", line 3, column 3:\n    ? [x]\n      ^')):
    CASES.refusal("split_page", f"invalid-yaml-{slug}", args=[text], raises="stem.VerifyQuotesError", message=message,
                  guard=SAFE_LOAD)
# Errors that are not YAML errors escape unchanged: the library's own wording.
CASES.refusal("split_page", "impossible-date-escapes", args=["---\nd: 2020-13-45\n---\nbody"], raises="builtins.ValueError",
              message="month must be in 1..12, not 13", guard=SAFE_LOAD)
CASES.refusal("split_page", "impossible-day-escapes", args=["---\nd: 2020-02-31\n---\nbody"], raises="builtins.ValueError",
              message="day 31 must be in range 1..29 for month 2 in year 2020", guard=SAFE_LOAD)
CASES.refusal("split_page", "bad-int-tag-escapes", args=["---\na: !!int abc\n---\nbody"], raises="builtins.ValueError",
              message="invalid literal for int() with base 10: 'abc'", guard=SAFE_LOAD)
CASES.refusal("split_page", "lone-surrogate-in-the-frontmatter-escapes", args=["---\na: \ud800\n---\nbody"],
              raises="builtins.UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\ud800' in position 3: surrogates not allowed", guard=SAFE_LOAD)

# ----------------------------------------------------------------------------- anchor_entry_fields
ANCHOR = {"pointer": "/supplier_quote/price", "expected": "23.99 EUR"}
GROUNDING_MESSAGE = "Question q1 grounding[0] "
CASES.value("anchor_entry_fields", "plain", args=[{"anchor": ANCHOR}, "q1", 0])
CASES.value("anchor_entry_fields", "other-keys-of-the-item-are-ignored", args=[{"anchor": ANCHOR, "claim": "c", "source_id": "s", "x": 1}, "q1", 0])
CASES.value("anchor_entry_fields", "location-hint-null-is-absent", args=[{"anchor": ANCHOR, "location_hint": None}, "q1", 0])
CASES.value("anchor_entry_fields", "slug-and-index-are-not-used-on-success", args=[{"anchor": ANCHOR}, None, None])
CASES.value("anchor_entry_fields", "pointer-is-stored-as-written", args=[{"anchor": {"pointer": "  /a b  ", "expected": "x"}}, "q1", 0])
CASES.value("anchor_entry_fields", "pointer-with-trailing-space-token", args=[{"anchor": {"pointer": "/a/ ", "expected": "x"}}, "q1", 0])
CASES.value("anchor_entry_fields", "pointer-without-leading-slash", args=[{"anchor": {"pointer": "a/b", "expected": "x"}}, "q1", 0])
CASES.value("anchor_entry_fields", "pointer-escapes", args=[{"anchor": {"pointer": "/a~1b/~0c", "expected": "x"}}, "q1", 0])
CASES.value("anchor_entry_fields", "pointer-non-ascii", args=[{"anchor": {"pointer": "/caf\u00e9/\u65e5\u672c", "expected": "x"}}, "q1", 0])
CASES.value("anchor_entry_fields", "pointer-line-break-inside", args=[{"anchor": {"pointer": "/a\r\nb", "expected": "x"}}, "q1", 0])
CASES.value("anchor_entry_fields", "pointer-nbsp-only-is-blank", args=[{"anchor": {"pointer": "/\u00a0", "expected": "x"}}, "q1", 0])
CASES.value("anchor_entry_fields", "pointer-lone-surrogate", args=[{"anchor": {"pointer": "/\ud800", "expected": "x"}}, "q1", 0])
CASES.value("anchor_entry_fields", "pointer-zero-width-space-is-not-blank", args=[{"anchor": {"pointer": "\u200b", "expected": "x"}}, "q1", 0])
CASES.value("anchor_entry_fields", "pointer-long", args=[{"anchor": {"pointer": "/" + "k/" * 300, "expected": "x"}}, "q1", 0])
CASES.value("anchor_entry_fields", "keys-in-either-order", args=[{"anchor": {"expected": "x", "pointer": "/p"}}, "q1", 0])
for slug, expected in (("string", "23.99 EUR"), ("empty-string", ""), ("blank-string", "  "), ("string-looks-like-a-number", "23.990"),
                       ("string-with-line-break", "a\r\nb"), ("string-non-ascii", "caf\u00e9"), ("string-lone-surrogate", "\ud800"),
                       ("string-long", "x" * 500), ("float", 23.99), ("float-integral", 1.0), ("float-negative-zero", -0.0),
                       ("float-large", 1e22), ("float-small", 1e-7), ("float-tenth", 0.1), ("float-nan", float("nan")),
                       ("float-infinity", float("inf")), ("float-negative-infinity", float("-inf")), ("int", 3), ("int-zero", 0),
                       ("int-negative", -7), ("int-large", 10**30), ("int-at-the-text-digit-limit", 10**4299), ("bool-true", True),
                       ("bool-false", False)):
    CASES.value("anchor_entry_fields", f"expected-{slug}", args=[{"anchor": {"pointer": "/p", "expected": expected}}, "q1", 0])
CASES.refusal("anchor_entry_fields", "expected-int-over-the-text-digit-limit",
              args=[{"anchor": {"pointer": "/p", "expected": 10**4300}}, "q1", 0], raises="builtins.ValueError",
              message="Exceeds the limit (4300 digits) for integer string conversion; use sys.set_int_max_str_digits() "
                      "to increase the limit", guard="_structured_view.canonical_scalar(expected)")
ANCHOR_NOT_MAPPING = GROUNDING_MESSAGE + "anchor must be a mapping of pointer and expected, not a {}."
for slug, anchor, kind in (("missing", None, "NoneType"), ("string", "pointer", "str"), ("empty-string", "", "str"), ("list", [ANCHOR], "list"),
                           ("int", 5, "int"), ("bool", True, "bool"), ("float", 1.5, "float"), ("tuple", ("a",), "tuple")):
    CASES.refusal("anchor_entry_fields", f"anchor-is-{slug}", args=[{"anchor": anchor}, "q1", 0], raises="stem.VerifyQuotesError",
                  message=ANCHOR_NOT_MAPPING.format(kind), guard="not isinstance(anchor, dict)")
CASES.refusal("anchor_entry_fields", "anchor-key-absent", args=[{}, "q1", 0], raises="stem.VerifyQuotesError",
              message=ANCHOR_NOT_MAPPING.format("NoneType"), guard="not isinstance(anchor, dict)")
CASES.refusal("anchor_entry_fields", "anchor-error-names-slug-and-index", args=[{"anchor": None}, "caf\u00e9 q", 12],
              raises="stem.VerifyQuotesError",
              message="Question caf\u00e9 q grounding[12] anchor must be a mapping of pointer and expected, not a NoneType.",
              guard="not isinstance(anchor, dict)")
CASES.refusal("anchor_entry_fields", "anchor-error-with-slug-that-has-a-line-break", args=[{"anchor": 1}, "a\r\nb", 0],
              raises="stem.VerifyQuotesError",
              message="Question a\r\nb grounding[0] anchor must be a mapping of pointer and expected, not a int.",
              guard="not isinstance(anchor, dict)")
LOCATION = GROUNDING_MESSAGE + ("cannot carry location_hint beside anchor; a location_hint locates a quote in the record body.")
for slug, hint in (("text", "page 2"), ("empty", ""), ("blank", "   "), ("int", 5), ("false", False), ("list", [])):
    CASES.refusal("anchor_entry_fields", f"location-hint-{slug}-beside-anchor", args=[{"anchor": ANCHOR, "location_hint": hint}, "q1", 0],
                  raises="stem.VerifyQuotesError", message=LOCATION, guard='item.get("location_hint") is not None')
CASES.refusal("anchor_entry_fields", "location-hint-is-checked-before-the-anchor-keys",
              args=[{"anchor": {"pointer": "/p", "expected": "x", "extra": 1}, "location_hint": "p"}, "q1", 0],
              raises="stem.VerifyQuotesError", message=LOCATION, guard='item.get("location_hint") is not None')
CASES.refusal("anchor_entry_fields", "anchor-is-checked-before-location-hint", args=[{"anchor": "x", "location_hint": "p"}, "q1", 0],
              raises="stem.VerifyQuotesError", message=ANCHOR_NOT_MAPPING.format("str"), guard="not isinstance(anchor, dict)")
for slug, anchor, keys in (("one", {**ANCHOR, "extra": 1}, "extra"), ("two-sorted", {**ANCHOR, "zeta": 1, "alpha": 2}, "alpha, zeta"),
                           ("case-differs", {"Pointer": "/p", "expected": "x"}, "Pointer"),
                           ("only-unknown", {"path": "/p"}, "path"), ("empty-key", {**ANCHOR, "": 1}, ""),
                           ("non-ascii-key", {**ANCHOR, "\u00e9": 1}, "\u00e9"), ("non-text-key", {**ANCHOR, 1: "x"}, "1"),
                           ("mixed-text-and-number-keys-sort-as-text", {**ANCHOR, 10: "x", 9: "y", "a": 1}, "10, 9, a"),
                           ("none-key", {**ANCHOR, None: 1}, "None"), ("true-key", {**ANCHOR, True: 1}, "True"),
                           ("value-null-still-counts", {**ANCHOR, "extra": None}, "extra"),
                           ("lone-surrogate-key", {**ANCHOR, "\ud800": 1}, "\ud800")):
    CASES.refusal("anchor_entry_fields", f"unsupported-keys-{slug}", args=[{"anchor": anchor}, "q1", 3], raises="stem.VerifyQuotesError",
                  message=f"Question q1 grounding[3] anchor has unsupported key(s): {keys}.", guard=("unknown", 2))
CASES.refusal("anchor_entry_fields", "unsupported-keys-are-checked-before-the-pointer", args=[{"anchor": {"x": 1}}, "q1", 0],
              raises="stem.VerifyQuotesError", message=GROUNDING_MESSAGE + "anchor has unsupported key(s): x.", guard=("unknown", 2))
POINTER = GROUNDING_MESSAGE + "anchor is missing a non-empty pointer."
for slug, anchor, guard in (("missing", {"expected": "x"}, "not isinstance(pointer, str)"), ("none", {"pointer": None, "expected": "x"}, "not isinstance(pointer, str)"),
                            ("int", {"pointer": 5, "expected": "x"}, "not isinstance(pointer, str)"),
                            ("list", {"pointer": ["a"], "expected": "x"}, "not isinstance(pointer, str)"),
                            ("bytes", {"pointer": b"/a", "expected": "x"}, "not isinstance(pointer, str)"),
                            ("bool", {"pointer": True, "expected": "x"}, "not isinstance(pointer, str)"),
                            ("empty-anchor", {}, "not isinstance(pointer, str)"),
                            ("empty", {"pointer": "", "expected": "x"}, "not pointer.strip()"),
                            ("spaces", {"pointer": "   ", "expected": "x"}, "not pointer.strip()"),
                            ("line-breaks", {"pointer": "\r\n\t", "expected": "x"}, "not pointer.strip()"),
                            ("nbsp", {"pointer": "\u00a0", "expected": "x"}, "not pointer.strip()"),
                            ("ideographic-space", {"pointer": "\u3000", "expected": "x"}, "not pointer.strip()"),
                            ("next-line", {"pointer": "\x85", "expected": "x"}, "not pointer.strip()"),
                            ("is-checked-before-expected", {"pointer": "", "expected": None}, "not pointer.strip()")):
    CASES.refusal("anchor_entry_fields", f"pointer-{slug}", args=[{"anchor": anchor}, "q1", 0], raises="stem.VerifyQuotesError",
                  message=POINTER, guard=guard)
EXPECTED = GROUNDING_MESSAGE + "anchor.expected must be a string, number, or boolean naming the value the cited field holds."
CASES.refusal("anchor_entry_fields", "expected-missing", args=[{"anchor": {"pointer": "/p"}}, "q1", 0], raises="stem.VerifyQuotesError",
              message=EXPECTED, guard="expected is None", backstop="not isinstance(expected, (str, int, float, bool))")
CASES.refusal("anchor_entry_fields", "expected-null", args=[{"anchor": {"pointer": "/p", "expected": None}}, "q1", 0],
              raises="stem.VerifyQuotesError", message=EXPECTED, guard="expected is None",
              backstop="not isinstance(expected, (str, int, float, bool))")
for slug, expected in (("list", ["x"]), ("empty-list", []), ("dict", {"a": 1}), ("tuple", ("x",)), ("bytes", b"x"),
                       ("decimal", Decimal("1.5")), ("set", {1}), ("bytearray", bytearray(b"x"))):
    CASES.refusal("anchor_entry_fields", f"expected-{slug}", args=[{"anchor": {"pointer": "/p", "expected": expected}}, "q1", 0],
                  raises="stem.VerifyQuotesError", message=EXPECTED, guard="not isinstance(expected, (str, int, float, bool))")
for slug, item, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "anchor", "str"), ("int", 5, "int")):
    CASES.refusal("anchor_entry_fields", f"item-is-{slug}", args=[item, "q1", 0], raises="builtins.AttributeError",
                  message=f"'{kind}' object has no attribute 'get'", guard=('item.get("anchor")', 1))
CASES.unreached(("raise _grounding_invalid(", 6), "unreachable: the scalar check above admits only a string, int, float or bool, "
                "and canonical_scalar answers every one of those with text, so it never returns None here")

# ----------------------------------------------------------------------------- quote_entry_fields
CASES.value("quote_entry_fields", "quote-only", args=[{"quote": "the text"}, "q1", 0])
CASES.value("quote_entry_fields", "quote-is-stripped", args=[{"quote": "  the text \r\n"}, "q1", 0])
CASES.value("quote_entry_fields", "quote-keeps-inner-white-space", args=[{"quote": "a  b\n c"}, "q1", 0])
CASES.value("quote_entry_fields", "quote-nbsp-padding-is-stripped", args=[{"quote": "\u00a0x\u3000"}, "q1", 0])
CASES.value("quote_entry_fields", "quote-zero-width-space-is-kept", args=[{"quote": "\u200bx\u200b"}, "q1", 0])
CASES.value("quote_entry_fields", "quote-non-ascii-and-surrogate", args=[{"quote": "caf\u00e9 \ud800"}, "q1", 0])
CASES.value("quote_entry_fields", "quote-long", args=[{"quote": "x" * 600}, "q1", 0])
CASES.value("quote_entry_fields", "with-location-hint", args=[{"quote": "q", "location_hint": "page 2"}, "q1", 0])
CASES.value("quote_entry_fields", "location-hint-is-stripped", args=[{"quote": "q", "location_hint": "  Methods \n"}, "q1", 0])
CASES.value("quote_entry_fields", "location-hint-null-is-absent", args=[{"quote": "q", "location_hint": None}, "q1", 0])
for slug, hint in (("empty", ""), ("spaces", "   "), ("line-feed", "\n"), ("nbsp", "\u00a0"), ("ideographic-space", "\u3000")):
    CASES.value("quote_entry_fields", f"location-hint-{slug}-is-absent", args=[{"quote": "q", "location_hint": hint}, "q1", 0])
CASES.value("quote_entry_fields", "location-hint-zero-width-space-is-kept", args=[{"quote": "q", "location_hint": "\u200b"}, "q1", 0])
CASES.value("quote_entry_fields", "fields-are-in-order", args=[{"location_hint": "h", "quote": "q", "anchor": None, "claim": "c"}, "q1", 0])
CASES.value("quote_entry_fields", "slug-and-index-are-not-used-on-success", args=[{"quote": "q"}, None, None])
CASES.value("quote_entry_fields", "anchor-is-ignored", args=[{"quote": "q", "anchor": {"pointer": "/p"}}, "q1", 0])
QUOTE_MISSING = "Question q1 grounding[0] is missing non-empty quote."
for slug, item, guard in (("missing", {}, "not isinstance(quote, str)"), ("none", {"quote": None}, "not isinstance(quote, str)"),
                          ("int", {"quote": 5}, "not isinstance(quote, str)"), ("bool", {"quote": True}, "not isinstance(quote, str)"),
                          ("list", {"quote": ["a"]}, "not isinstance(quote, str)"), ("bytes", {"quote": b"a"}, "not isinstance(quote, str)"),
                          ("dict", {"quote": {"a": 1}}, "not isinstance(quote, str)"),
                          ("empty", {"quote": ""}, "not quote.strip()"), ("spaces", {"quote": "   "}, "not quote.strip()"),
                          ("line-breaks", {"quote": "\r\n\t"}, "not quote.strip()"), ("nbsp", {"quote": "\u00a0"}, "not quote.strip()"),
                          ("form-feed", {"quote": "\x0c"}, "not quote.strip()"),
                          ("checked-before-location-hint", {"quote": "", "location_hint": 5}, "not quote.strip()")):
    CASES.refusal("quote_entry_fields", f"quote-{slug}", args=[item, "q1", 0], raises="stem.VerifyQuotesError", message=QUOTE_MISSING,
                  guard=guard)
for slug, hint in (("int", 5), ("zero", 0), ("true", True), ("false", False), ("list", ["page 2"]), ("empty-list", []), ("dict", {"a": 1}),
                   ("bytes", b"page 2"), ("float", 1.5)):
    CASES.refusal("quote_entry_fields", f"location-hint-{slug}", args=[{"quote": "q", "location_hint": hint}, "q1", 4],
                  raises="stem.VerifyQuotesError", message="Question q1 grounding[4] location_hint must be a string when present.",
                  guard="not isinstance(location_hint, str)")
CASES.refusal("quote_entry_fields", "error-names-slug-and-index", args=[{}, "q\u00e9\n2", 99], raises="stem.VerifyQuotesError",
              message="Question q\u00e9\n2 grounding[99] is missing non-empty quote.", guard="not isinstance(quote, str)")
for slug, item, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "quote", "str")):
    CASES.refusal("quote_entry_fields", f"item-is-{slug}", args=[item, "q1", 0], raises="builtins.AttributeError",
                  message=f"'{kind}' object has no attribute 'get'", guard=('item.get("quote")', 1))

# ----------------------------------------------------------------------------- grounding_entries
QUOTE_ITEM = {"claim": "The price is 23.99.", "source_id": "src-1", "quote": "23.99 EUR"}
ANCHOR_ITEM = {"claim": "The price is 23.99.", "source_id": "src-2", "anchor": {"pointer": "/price", "expected": 23.99}}
CASES.value("grounding_entries", "no-field", args=[{}, "q1"])
CASES.value("grounding_entries", "field-null", args=[{"grounding": None}, "q1"])
CASES.value("grounding_entries", "empty-list", args=[{"grounding": []}, "q1"])
CASES.value("grounding_entries", "one-quote-entry", args=[{"grounding": [QUOTE_ITEM]}, "q1"])
CASES.value("grounding_entries", "one-anchor-entry", args=[{"grounding": [ANCHOR_ITEM]}, "q1"])
CASES.value("grounding_entries", "quote-and-anchor-entries-keep-their-order", args=[{"grounding": [ANCHOR_ITEM, QUOTE_ITEM, ANCHOR_ITEM]}, "q1"])
CASES.value("grounding_entries", "quote-entry-with-location-hint", args=[{"grounding": [{**QUOTE_ITEM, "location_hint": " page 2 "}]}, "q1"])
CASES.value("grounding_entries", "claim-and-source-are-stripped", args=[{"grounding": [{"claim": "  c \n", "source_id": "\ts ", "quote": " q "}]}, "q1"])
CASES.value("grounding_entries", "extra-keys-are-dropped", args=[{"grounding": [{**QUOTE_ITEM, "note": "x", "id": 3}]}, "q1"])
CASES.value("grounding_entries", "other-frontmatter-is-ignored", args=[{"title": "T", "grounding": [QUOTE_ITEM], "year": 1}, "q1"])
CASES.value("grounding_entries", "quote-with-null-anchor-is-a-quote", args=[{"grounding": [{**QUOTE_ITEM, "anchor": None}]}, "q1"])
CASES.value("grounding_entries", "anchor-with-null-quote-is-an-anchor", args=[{"grounding": [{**ANCHOR_ITEM, "quote": None}]}, "q1"])
CASES.value("grounding_entries", "anchor-with-null-location-hint-is-an-anchor", args=[{"grounding": [{**ANCHOR_ITEM, "location_hint": None}]}, "q1"])
CASES.value("grounding_entries", "quote-with-blank-location-hint", args=[{"grounding": [{**QUOTE_ITEM, "location_hint": "  "}]}, "q1"])
CASES.value("grounding_entries", "anchor-expected-is-canonical-text", args=[{"grounding": [
    {**ANCHOR_ITEM, "anchor": {"pointer": "/a", "expected": True}}, {**ANCHOR_ITEM, "anchor": {"pointer": "/b", "expected": 3}},
    {**ANCHOR_ITEM, "anchor": {"pointer": "/c", "expected": 1.0}}, {**ANCHOR_ITEM, "anchor": {"pointer": "/d", "expected": "x"}}]}, "q1"])
CASES.value("grounding_entries", "claim-and-source-non-ascii-and-surrogate", args=[{"grounding": [{"claim": "caf\u00e9 \u65e5\u672c", "source_id": "s\ud800", "quote": "q"}]}, "q1"])
CASES.value("grounding_entries", "many-entries", args=[{"grounding": [{**QUOTE_ITEM, "claim": f"claim {number}"} for number in range(15)]}, "q1"])
CASES.value("grounding_entries", "slug-is-not-used-on-success", args=[{"grounding": [QUOTE_ITEM]}, None])
CASES.value("grounding_entries", "keyword-arguments", kwargs={"frontmatter": {"grounding": [QUOTE_ITEM]}, "slug": "q"})
INVALID_LIST = "Question q1 has invalid grounding: expected a list of claim/source/quote or claim/source/anchor entries."
for slug, raw in (("dict", {"claim": "c"}), ("string", "grounding"), ("int", 5), ("true", True), ("empty-string", ""), ("zero", 0),
                  ("false", False), ("empty-dict", {}), ("tuple", (QUOTE_ITEM,)), ("float", 1.5), ("bytes", b"x")):
    CASES.refusal("grounding_entries", f"grounding-is-{slug}", args=[{"grounding": raw}, "q1"], raises="stem.VerifyQuotesError",
                  message=INVALID_LIST, guard="not isinstance(raw, list)")
for slug, item in (("none", None), ("string", "quote"), ("list", [QUOTE_ITEM]), ("int", 3)):
    CASES.refusal("grounding_entries", f"entry-is-{slug}", args=[{"grounding": [item]}, "q1"], raises="stem.VerifyQuotesError",
                  message="Question q1 grounding[0] must be a mapping.", guard="not isinstance(item, dict)")
CASES.refusal("grounding_entries", "second-entry-is-not-a-mapping", args=[{"grounding": [QUOTE_ITEM, None]}, "q1"],
              raises="stem.VerifyQuotesError", message="Question q1 grounding[1] must be a mapping.", guard="not isinstance(item, dict)")
for field in ("claim", "source_id"):
    other = {"claim": "c", "source_id": "s", "quote": "q"}
    for slug, value, guard in (("missing", None, "not isinstance(value, str)"), ("null", None, "not isinstance(value, str)"),
                               ("int", 5, "not isinstance(value, str)"), ("list", ["c"], "not isinstance(value, str)"),
                               ("bool", True, "not isinstance(value, str)"), ("bytes", b"c", "not isinstance(value, str)"),
                               ("empty", "", "not value.strip()"), ("spaces", "   ", "not value.strip()"),
                               ("line-breaks", "\r\n", "not value.strip()"), ("nbsp", "\u00a0", "not value.strip()")):
        item = {key: item_value for key, item_value in other.items() if not (slug == "missing" and key == field)}
        if slug != "missing":
            item[field] = value
        CASES.refusal("grounding_entries", f"{field.replace('_', '-')}-{slug}", args=[{"grounding": [item]}, "q1"], raises="stem.VerifyQuotesError",
                      message=f"Question q1 grounding[0] is missing non-empty {field}.", guard=guard)
CASES.refusal("grounding_entries", "claim-is-checked-before-source", args=[{"grounding": [{"quote": "q"}]}, "q1"],
              raises="stem.VerifyQuotesError", message="Question q1 grounding[0] is missing non-empty claim.",
              guard="not isinstance(value, str)")
CASES.refusal("grounding_entries", "source-is-checked-before-the-form", args=[{"grounding": [{"claim": "c"}]}, "q1"],
              raises="stem.VerifyQuotesError", message="Question q1 grounding[0] is missing non-empty source_id.",
              guard="not isinstance(value, str)")
CASES.refusal("grounding_entries", "claim-error-names-the-second-entry", args=[{"grounding": [QUOTE_ITEM, {"source_id": "s"}]}, "q2"],
              raises="stem.VerifyQuotesError", message="Question q2 grounding[1] is missing non-empty claim.",
              guard="not isinstance(value, str)")
BOTH = "Question q1 grounding[0] carries both quote and anchor; an entry must carry exactly one form."
NEITHER = "Question q1 grounding[0] carries neither quote nor anchor; an entry must carry exactly one form."
CASES.refusal("grounding_entries", "both-quote-and-anchor", args=[{"grounding": [{**QUOTE_ITEM, "anchor": {"pointer": "/p", "expected": 1}}]}, "q1"],
              raises="stem.VerifyQuotesError", message=BOTH, guard="has_quote == has_anchor")
CASES.refusal("grounding_entries", "both-with-an-empty-quote-and-an-empty-anchor", args=[{"grounding": [{"claim": "c", "source_id": "s", "quote": "", "anchor": {}}]}, "q1"],
              raises="stem.VerifyQuotesError", message=BOTH, guard="has_quote == has_anchor")
CASES.refusal("grounding_entries", "both-with-falsy-values", args=[{"grounding": [{"claim": "c", "source_id": "s", "quote": 0, "anchor": ""}]}, "q1"],
              raises="stem.VerifyQuotesError", message=BOTH, guard="has_quote == has_anchor")
CASES.refusal("grounding_entries", "neither-form", args=[{"grounding": [{"claim": "c", "source_id": "s"}]}, "q1"],
              raises="stem.VerifyQuotesError", message=NEITHER, guard="has_quote == has_anchor")
CASES.refusal("grounding_entries", "neither-form-with-nulls", args=[{"grounding": [{"claim": "c", "source_id": "s", "quote": None, "anchor": None}]}, "q1"],
              raises="stem.VerifyQuotesError", message=NEITHER, guard="has_quote == has_anchor")
CASES.refusal("grounding_entries", "neither-form-with-a-location-hint", args=[{"grounding": [{"claim": "c", "source_id": "s", "location_hint": "p"}]}, "q1"],
              raises="stem.VerifyQuotesError", message=NEITHER, guard="has_quote == has_anchor")
CASES.refusal("grounding_entries", "neither-form-names-slug-and-index", args=[{"grounding": [QUOTE_ITEM, {"claim": "c", "source_id": "s"}]}, "q\u00e9"],
              raises="stem.VerifyQuotesError", message="Question q\u00e9 grounding[1] carries neither quote nor anchor; an entry must carry exactly one form.",
              guard="has_quote == has_anchor")
CASES.refusal("grounding_entries", "empty-quote-is-a-quote-that-is-missing", args=[{"grounding": [{"claim": "c", "source_id": "s", "quote": ""}]}, "q1"],
              raises="stem.VerifyQuotesError", message=QUOTE_MISSING, guard="not quote.strip()")
CASES.refusal("grounding_entries", "empty-anchor-is-an-anchor-that-is-missing-its-pointer", args=[{"grounding": [{"claim": "c", "source_id": "s", "anchor": {}}]}, "q1"],
              raises="stem.VerifyQuotesError", message=POINTER, guard="not isinstance(pointer, str)")
CASES.refusal("grounding_entries", "anchor-string-is-not-a-mapping", args=[{"grounding": [{"claim": "c", "source_id": "s", "anchor": ""}]}, "q1"],
              raises="stem.VerifyQuotesError", message=ANCHOR_NOT_MAPPING.format("str"), guard="not isinstance(anchor, dict)")
CASES.refusal("grounding_entries", "anchor-with-location-hint", args=[{"grounding": [{**ANCHOR_ITEM, "location_hint": "p"}]}, "q1"],
              raises="stem.VerifyQuotesError", message=LOCATION, guard='item.get("location_hint") is not None')
CASES.refusal("grounding_entries", "anchor-with-an-extra-key", args=[{"grounding": [{**ANCHOR_ITEM, "anchor": {**ANCHOR, "extra": 1}}]}, "q1"],
              raises="stem.VerifyQuotesError", message=GROUNDING_MESSAGE + "anchor has unsupported key(s): extra.", guard=("unknown", 2))
CASES.refusal("grounding_entries", "anchor-expected-is-a-list", args=[{"grounding": [{**ANCHOR_ITEM, "anchor": {"pointer": "/p", "expected": [1]}}]}, "q1"],
              raises="stem.VerifyQuotesError", message=EXPECTED, guard="not isinstance(expected, (str, int, float, bool))")
CASES.refusal("grounding_entries", "anchor-expected-is-too-large", args=[{"grounding": [{**ANCHOR_ITEM, "anchor": {"pointer": "/p", "expected": 10**4300}}]}, "q1"],
              raises="builtins.ValueError",
              message="Exceeds the limit (4300 digits) for integer string conversion; use sys.set_int_max_str_digits() to increase the limit",
              guard="_structured_view.canonical_scalar(expected)")
CASES.refusal("grounding_entries", "quote-location-hint-is-not-text", args=[{"grounding": [{**QUOTE_ITEM, "location_hint": 5}]}, "q1"],
              raises="stem.VerifyQuotesError", message="Question q1 grounding[0] location_hint must be a string when present.",
              guard="not isinstance(location_hint, str)")
CASES.refusal("grounding_entries", "a-bad-entry-after-good-ones", args=[{"grounding": [QUOTE_ITEM, ANCHOR_ITEM, {**QUOTE_ITEM, "quote": " "}]}, "q1"],
              raises="stem.VerifyQuotesError", message="Question q1 grounding[2] is missing non-empty quote.", guard="not quote.strip()")
for slug, frontmatter, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "grounding", "str")):
    CASES.refusal("grounding_entries", f"frontmatter-is-{slug}", args=[frontmatter, "q1"], raises="builtins.AttributeError",
                  message=f"'{kind}' object has no attribute 'get'", guard='frontmatter.get("grounding")')

# ----------------------------------------------------------------------------- count_by_form
for slug, results in (("empty", []), ("quote", [{"form": "quote"}]), ("anchor", [{"form": "anchor"}]),
                      ("both", [{"form": "quote"}, {"form": "anchor"}, {"form": "anchor"}]),
                      ("unknown-form-is-not-counted", [{"form": "other"}, {"form": "quote"}]), ("form-missing", [{}, {"result": "verified"}]),
                      ("form-none", [{"form": None}]), ("form-case-matters", [{"form": "Quote"}, {"form": "ANCHOR"}]),
                      ("form-with-space", [{"form": " quote"}]), ("form-not-text", [{"form": 1}, {"form": True}, {"form": 2.5}]),
                      ("form-bytes", [{"form": b"quote"}]),
                      ("not-dicts-are-skipped", [None, 5, "quote", ["anchor"], ("quote",), {"form": "quote"}]),
                      ("extra-keys-are-ignored", [{"form": "quote", "result": "verified", "x": 1}]),
                      ("tuple-of-results", ({"form": "quote"}, {"form": "anchor"})),
                      ("set-of-text-is-not-dicts", {"quote", "anchor"}),
                      ("frozenset", frozenset({"quote"})), ("string-is-a-sequence-of-characters", "quote"),
                      ("dict-is-iterated-by-key", {"form": "quote"}), ("many", [{"form": "quote"}] * 30 + [{"form": "anchor"}] * 20),
                      ("non-ascii-form", [{"form": "quot\u00e9"}])):
    CASES.value("count_by_form", slug, args=[results])
CASES.value("count_by_form", "keyword-argument", kwargs={"results": [{"form": "anchor"}]})
for slug, results, kind in (("none", None, "NoneType"), ("int", 5, "int"), ("float", 1.5, "float")):
    CASES.refusal("count_by_form", f"results-is-{slug}", args=[results], raises="builtins.TypeError",
                  message=f"'{kind}' object is not iterable", guard=("results", 2))

# ----------------------------------------------------------------------------- report_results
Q1 = {"slug": "q1", "grounding": [{"form": "quote", "result": "verified"}, {"form": "anchor", "result": "anchor_value_mismatch"}]}
Q2 = {"slug": "q2", "grounding": [{"form": "quote", "result": "quote_not_found"}]}
for slug, questions in (("empty", []), ("one-question", [Q1]), ("two-questions-keep-their-order", [Q1, Q2]), ("same-question-twice", [Q1, Q1]),
                        ("question-without-grounding", [{"slug": "q"}]), ("question-with-empty-grounding", [{"slug": "q", "grounding": []}]),
                        ("not-dict-questions-are-skipped", [None, 5, "q1", [Q1], Q2]), ("not-dict-results-are-skipped", [{"grounding": [None, 5, "x", [1], {"a": 1}]}]),
                        ("grounding-dict-is-iterated-by-key", [{"grounding": {"a": 1}}]),
                        ("grounding-string-is-iterated-by-character", [{"grounding": "abc"}]),
                        ("grounding-tuple", [{"grounding": ({"x": 1},)}]), ("results-are-the-same-objects-in-order", [{"grounding": [{"b": 1}, {"a": 2}]}]),
                        ("tuple-of-questions", (Q1, Q2)), ("question-dict-with-other-keys", [{"slug": "q", "grounding": [{"k": 1}], "other": [{"z": 1}]}]),
                        ("many-questions", [{"grounding": [{"n": number}]} for number in range(40)])):
    CASES.value("report_results", slug, args=[questions])
CASES.value("report_results", "keyword-argument", kwargs={"questions": [Q2]})
for slug, questions, kind in (("none", None, "NoneType"), ("int", 5, "int")):
    CASES.refusal("report_results", f"questions-is-{slug}", args=[questions], raises="builtins.TypeError",
                  message=f"'{kind}' object is not iterable", guard=("questions", 4))
for slug, grounding, kind in (("none", None, "NoneType"), ("int", 5, "int"), ("float", 1.5, "float")):
    CASES.refusal("report_results", f"grounding-is-{slug}", args=[[{"grounding": grounding}]], raises="builtins.TypeError",
                  message=f"'{kind}' object is not iterable", guard=('question.get("grounding", [])', 1))

# ----------------------------------------------------------------------------- failed_results
VERIFIED = {"form": "quote", "result": "verified"}
for slug, results in (("empty", []), ("all-verified", [VERIFIED, {"result": "verified"}]), ("one-failed", [VERIFIED, {"form": "quote", "result": "quote_not_found"}]),
                      ("all-failed-keep-their-order", [{"result": "b"}, {"result": "a"}, {"result": "c"}]),
                      ("result-missing-fails", [{"form": "quote"}]), ("result-none-fails", [{"result": None}]),
                      ("result-case-matters", [{"result": "Verified"}, {"result": "VERIFIED"}]),
                      ("result-with-space-fails", [{"result": "verified "}]), ("result-not-text-fails", [{"result": True}, {"result": 1}, {"result": ["verified"]}]),
                      ("not-dicts-are-skipped", [None, 5, "verified", ["x"], {"result": "x"}]), ("empty-dict-fails", [{}]),
                      ("tuple", ({"result": "x"}, VERIFIED)), ("set-has-no-dicts", {"verified"}), ("string-has-no-dicts", "abc"),
                      ("many", [{"result": "verified"}] * 30 + [{"result": "x"}] * 30)):
    CASES.value("failed_results", slug, args=[results])
CASES.value("failed_results", "keyword-argument", kwargs={"results": [{"result": "x"}]})
for slug, results, kind in (("none", None, "NoneType"), ("int", 5, "int")):
    CASES.refusal("failed_results", f"results-is-{slug}", args=[results], raises="builtins.TypeError",
                  message=f"'{kind}' object is not iterable", guard=("results", 7))

# ----------------------------------------------------------------------------- grounding_failure_error_code
ANCHOR_FAILED = {"form": "anchor", "result": "anchor_value_mismatch"}
QUOTE_FAILED = {"form": "quote", "result": "quote_not_found"}
for slug, results in (("no-results", []), ("one-quote-failure", [QUOTE_FAILED]), ("two-quote-failures", [QUOTE_FAILED, QUOTE_FAILED]),
                      ("one-anchor-failure", [ANCHOR_FAILED]), ("anchor-failure-last", [QUOTE_FAILED, ANCHOR_FAILED]),
                      ("anchor-failure-first", [ANCHOR_FAILED, QUOTE_FAILED]), ("verified-anchor-does-not-choose", [{"form": "anchor", "result": "verified"}, QUOTE_FAILED]),
                      ("only-verified-entries", [VERIFIED, {"form": "anchor", "result": "verified"}]),
                      ("failure-without-form-is-a-quote-failure", [{"result": "x"}]), ("failure-with-unknown-form", [{"form": "other", "result": "x"}]),
                      ("failure-with-form-case-differing", [{"form": "Anchor", "result": "x"}]),
                      ("anchor-failure-without-result-key", [{"form": "anchor"}]), ("not-dicts-are-skipped", [None, 5, "anchor", ANCHOR_FAILED]),
                      ("not-dicts-alone", [None, "anchor"]), ("tuple", (QUOTE_FAILED, ANCHOR_FAILED)),
                      ("whole-result-list-with-all-kinds", [VERIFIED, {"form": "anchor", "result": "verified"}, QUOTE_FAILED]),
                      ("anchor-failure-in-a-long-list", [QUOTE_FAILED] * 30 + [ANCHOR_FAILED])):
    CASES.value("grounding_failure_error_code", slug, args=[results])
CASES.value("grounding_failure_error_code", "keyword-argument", kwargs={"results": [ANCHOR_FAILED]})
CASES.refusal("grounding_failure_error_code", "results-is-none", args=[None], raises="builtins.TypeError",
              message="'NoneType' object is not iterable", guard=("results", 7))

# ----------------------------------------------------------------------------- is_top_level_field
for slug, line in (("key-and-value", "title: A study"), ("key-only", "title:"), ("key-and-no-space", "title:value"), ("underscore-and-digits", "key_1-a: x"),
                   ("upper-case", "Title: x"), ("digit-start", "1key: x"), ("hyphen-start", "-key: x"), ("underscore-start", "_key: x"),
                   ("value-with-colon", "a: b: c"), ("key-then-tab", "a:\tb"), ("key-then-line-feed", "a:\n"), ("key-then-crlf", "a:\r\n"),
                   ("one-character-key", "a:"), ("long-key", "k" * 300 + ": v")):
    CASES.value("is_top_level_field", f"field-{slug}", args=[line])
for slug, line in (("empty", ""), ("indented", "  title: x"), ("tab-indented", "\ttitle: x"), ("list-item", "- title: x"), ("list-item-plain", "- item"),
                   ("comment", "# title: x"), ("no-colon", "title"), ("colon-first", ":x"), ("space-before-colon", "title : x"),
                   ("space-in-key", "a b: c"), ("dot-in-key", "a.b: c"), ("non-ascii-key", "caf\u00e9: x"), ("cjk-key", "\u65e5\u672c: x"),
                   ("quoted-key", '"a": x'), ("flow", "{a: b}"), ("continuation-text", "  more text"), ("document-marker", "---"),
                   ("blank", "   "), ("line-feed", "\n"), ("key-after-line-feed", "\na: b"), ("surrogate-key", "\ud800: x"),
                   ("fullwidth-letter-key", "\uff41: x"), ("nbsp-before-key", "\u00a0a: x"), ("slash-key", "a/b: c"), ("colon-colon", "::"),
                   ("long-no-colon", "k" * 300)):
    CASES.value("is_top_level_field", f"not-field-{slug}", args=[line])
for slug, line, kind in (("none", None, "NoneType"), ("int", 5, "int"), ("list", ["a: b"], "list")):
    CASES.refusal("is_top_level_field", f"line-is-{slug}", args=[line], raises="builtins.TypeError",
                  message=f"expected string or bytes-like object, got '{kind}'", guard='re.match(r"^[A-Za-z0-9_-]+:\\s*", line)')
CASES.refusal("is_top_level_field", "line-is-bytes", args=[b"a: b"], raises="builtins.TypeError",
              message="cannot use a string pattern on a bytes-like object", guard='re.match(r"^[A-Za-z0-9_-]+:\\s*", line)')

# ----------------------------------------------------------------------------- remove_frontmatter_field_block
PAGE = ["title: A study", "grounding:", "  - claim: c", "    source_id: s", "", "# a comment", "year: 2020", "verified_by: me",
        "tags:", "  - a", "  - b"]
for slug, lines, key in (
        ("middle-block", PAGE, "grounding"), ("block-to-the-end", PAGE, "tags"), ("first-line", PAGE, "title"), ("scalar-field", PAGE, "year"),
        ("key-absent", PAGE, "missing"), ("key-is-a-prefix-of-another", PAGE, "ground"), ("key-is-longer-than-another", PAGE, "groundings"),
        ("key-case-matters", PAGE, "Title"), ("key-needs-the-colon-directly", ["a : 1", "b: 2"], "a"), ("empty-list", [], "a"),
        ("empty-key-matches-a-line-starting-with-a-colon", [":x", "a: 1", ": y", "  more"], ""), ("key-with-regex-characters", ["a.b: 1", "axb: 2"], "a.b"),
        ("key-with-regex-star", ["a*: 1", "aaa: 2"], "a*"), ("two-blocks", ["a: 1", "  x", "b: 2", "a: 3", "  y", "c: 4"], "a"),
        ("adjacent-blocks", ["a: 1", "a: 2", "b: 3"], "a"), ("block-removes-blank-and-comment-lines", ["a:", "", "# c", "  x", "b: 1"], "a"),
        ("block-ends-at-a-top-level-line-without-space", ["a:", "  x", "b:y", "c: 1"], "a"),
        ("block-continues-through-list-items", ["a:", "- x", "- y", "b: 1"], "a"),
        ("block-continues-through-a-document-marker", ["a:", "---", "b: 1"], "a"),
        ("indented-key-is-not-a-start", ["  a: 1", "a: 2"], "a"), ("key-in-the-middle-of-a-line-is-not-a-start", ["x a: 1", "b: 2"], "a"),
        ("line-with-only-the-prefix", ["a:"], "a"), ("only-line-is-removed", ["a: 1"], "a"), ("only-continuation-lines-remain-after-an-absent-key", ["  x", "  y"], "a"),
        ("non-ascii-key", ["caf\u00e9: 1", "b: 2"], "caf\u00e9"), ("non-ascii-continuation", ["a:", "  caf\u00e9", "b: 1"], "a"),
        ("lone-surrogate-line", ["a: 1", "\ud800", "b: 2"], "a"), ("lone-surrogate-key", ["\ud800: 1", "b: 2"], "\ud800"),
        ("line-breaks-inside-lines", ["a: 1\r", "  x\n", "b: 2"], "a"), ("tuple-of-lines", ("a: 1", "  x", "b: 2"), "a"),
        ("the-key-is-not-text", ["a: 1", "None: 2"], None), ("key-int", ["5: x", "a: 1"], 5),
        ("long", [f"k{number}: {number}" for number in range(100)], "k50"), ("long-block", ["a:"] + ["  x"] * 150 + ["b: 1"], "a")):
    CASES.value("remove_frontmatter_field_block", slug, args=[lines, key])
CASES.value("remove_frontmatter_field_block", "keyword-arguments", kwargs={"lines": ["a: 1", "b: 2"], "key": "b"})
for slug, lines, kind in (("none", None, "NoneType"), ("int", 5, "int")):
    CASES.refusal("remove_frontmatter_field_block", f"lines-is-{slug}", args=[lines, "a"], raises="builtins.TypeError",
                  message=f"object of type '{kind}' has no len()", guard=("len(lines)", 2))
CASES.refusal("remove_frontmatter_field_block", "line-is-not-text", args=[[5, "a: 1"], "a"], raises="builtins.AttributeError",
              message="'int' object has no attribute 'startswith'", guard="line.startswith(prefix)")
CASES.refusal("remove_frontmatter_field_block", "continuation-line-is-not-text", args=[["a: 1", None], "a"], raises="builtins.TypeError",
              message="expected string or bytes-like object, got 'NoneType'", guard="is_top_level_field(lines[index])")

# ----------------------------------------------------------------------------- set_frontmatter_scalar
for slug, lines, key, value in (
        ("appends-a-new-field", ["title: A"], "verified_by", "agent-1"), ("replaces-an-existing-field-and-moves-it-last", ["verified_by: old", "title: A"], "verified_by", "new"),
        ("replaces-a-block", ["grounding_verified_at: x", "  y", "title: A"], "grounding_verified_at", "2026-01-01T00:00:00Z"),
        ("empty-lines", [], "k", "v"), ("empty-value", ["a: 1"], "k", ""), ("quotes-and-backslash", [], "k", 'a "q" \\ b'),
        ("non-ascii-is-escaped", [], "k", "caf\u00e9 \u65e5\u672c"), ("astral-is-escaped-as-a-pair", [], "k", "\U0001f600"),
        ("line-breaks-are-escaped", [], "k", "a\r\nb\tc"), ("control-characters-are-escaped", [], "k", "\x00\x1f\x7f"),
        ("lone-surrogate-is-escaped", [], "k", "\ud800"), ("slash-is-not-escaped", [], "k", "a/b"), ("line-separator-is-escaped", [], "k", "a\u2028b"),
        ("none-value", [], "k", None), ("int-value", [], "k", 5), ("float-value", [], "k", 1.5), ("integral-float-value", [], "k", 1.0),
        ("nan-value", [], "k", float("nan")), ("infinity-value", [], "k", float("inf")), ("true-value", [], "k", True),
        ("list-value", [], "k", [1, "a", None]), ("dict-value-keeps-order", [], "k", {"b": 1, "a": [2]}), ("tuple-value-is-a-list", [], "k", (1, 2)),
        ("large-int-value", [], "k", 10**30), ("long-value", [], "k", "x" * 500), ("key-is-not-validated", [], "a b: c", "v"),
        ("key-is-empty", ["a: 1"], "", "v"), ("other-fields-are-kept-in-order", ["z: 1", "a: 2", "m: 3"], "k", "v"),
        ("duplicate-field-blocks-are-all-removed", ["k: 1", "  x", "m: 2", "k: 3"], "k", "v"), ("lines-argument-is-not-changed", ["k: 1", "m: 2"], "k", "v"),
        ("tuple-lines", ("k: 1", "m: 2"), "k", "v"), ("int-key", ["a: 1"], 5, "v")):
    CASES.value("set_frontmatter_scalar", slug, args=[lines, key, value])
CASES.value("set_frontmatter_scalar", "keyword-arguments", kwargs={"lines": ["a: 1"], "key": "b", "value": "c"})
CASES.refusal("set_frontmatter_scalar", "value-is-a-set", args=[[], "k", {1}], raises="builtins.TypeError",
              message="Object of type set is not JSON serializable", guard="json.dumps(value)")
CASES.refusal("set_frontmatter_scalar", "value-is-bytes", args=[[], "k", b"x"], raises="builtins.TypeError",
              message="Object of type bytes is not JSON serializable", guard="json.dumps(value)")
CASES.refusal("set_frontmatter_scalar", "value-holds-a-decimal", args=[[], "k", [Decimal("1.5")]], raises="builtins.TypeError",
              message="Object of type Decimal is not JSON serializable", guard="json.dumps(value)")
CASES.refusal("set_frontmatter_scalar", "value-is-a-path", args=[[], "k", Path("a")], raises="builtins.TypeError",
              message="Object of type PosixPath is not JSON serializable", guard="json.dumps(value)")
CASES.refusal("set_frontmatter_scalar", "value-has-a-non-text-key", args=[[], "k", {(1, 2): "x"}], raises="builtins.TypeError",
              message="keys must be str, int, float, bool or None, not tuple", guard="json.dumps(value)")
CASES.refusal("set_frontmatter_scalar", "lines-is-none", args=[None, "k", "v"], raises="builtins.TypeError",
              message="object of type 'NoneType' has no len()", guard=("len(lines)", 2))

# ----------------------------------------------------------------------------- render_text
HEADER = ["Grounding Verification", "======================", ""]
for slug, report in (
        ("empty-report", {}), ("no-questions", {"questions": []}),
        ("question-without-grounding", {"questions": [{"slug": "q1", "all_verified": True}]}),
        ("verified-question", {"questions": [{"slug": "q1", "all_verified": True, "grounding": [
            {"source_id": "s1", "form": "quote", "result": "verified", "claim": "A claim."}]}]}),
        ("not-verified-question", {"questions": [{"slug": "q1", "all_verified": False, "grounding": [
            {"source_id": "s1", "form": "anchor", "result": "anchor_value_mismatch", "claim": "A claim."}]}]}),
        ("all-verified-missing-is-not-verified", {"questions": [{"slug": "q1"}]}),
        ("all-verified-truthy-text-is-verified", {"questions": [{"slug": "q1", "all_verified": "no"}]}),
        ("all-verified-zero-is-not-verified", {"questions": [{"slug": "q1", "all_verified": 0}]}),
        ("form-missing-defaults-to-quote", {"questions": [{"slug": "q", "grounding": [{"source_id": "s", "result": "r", "claim": "c"}]}]}),
        ("form-empty-defaults-to-quote", {"questions": [{"slug": "q", "grounding": [{"form": "", "source_id": "s", "result": "r", "claim": "c"}]}]}),
        ("form-none-defaults-to-quote", {"questions": [{"slug": "q", "grounding": [{"form": None, "source_id": "s", "result": "r", "claim": "c"}]}]}),
        ("form-is-shown-as-written", {"questions": [{"slug": "q", "grounding": [{"form": "Other Form", "source_id": "s", "result": "r", "claim": "c"}]}]}),
        ("form-not-text", {"questions": [{"slug": "q", "grounding": [{"form": 5, "source_id": "s", "result": "r", "claim": "c"}]}]}),
        ("missing-fields-show-none", {"questions": [{"grounding": [{}]}]}), ("question-without-slug", {"questions": [{"all_verified": True}]}),
        ("several-questions-and-entries", {"questions": [
            {"slug": "q1", "all_verified": True, "grounding": [
                {"source_id": "s1", "form": "quote", "result": "verified", "claim": "One."},
                {"source_id": "s2", "form": "anchor", "result": "verified", "claim": "Two."}]},
            {"slug": "q2", "all_verified": False, "grounding": [{"source_id": "s3", "result": "quote_not_found", "claim": "Three."}]}]}),
        ("claim-with-trailing-white-space-is-trimmed-at-the-end", {"questions": [{"slug": "q", "grounding": [
            {"source_id": "s", "result": "r", "claim": "c   \n\n"}]}]}),
        ("claim-with-line-break-inside", {"questions": [{"slug": "q", "grounding": [{"source_id": "s", "result": "r", "claim": "a\r\nb"}]}]}),
        ("claim-empty", {"questions": [{"slug": "q", "grounding": [{"source_id": "s", "result": "r", "claim": ""}]}]}),
        ("claim-only-white-space-is-trimmed", {"questions": [{"slug": "q", "grounding": [{"source_id": "s", "result": "r", "claim": " \t"}]}]}),
        ("claim-with-trailing-nbsp-is-trimmed", {"questions": [{"slug": "q", "grounding": [{"source_id": "s", "result": "r", "claim": "c\u00a0"}]}]}),
        ("non-ascii-and-surrogate", {"questions": [{"slug": "caf\u00e9", "grounding": [{"source_id": "s\u65e5", "result": "r", "claim": "\ud800"}]}]}),
        ("values-that-are-not-text", {"questions": [{"slug": 5, "all_verified": True, "grounding": [{"source_id": None, "form": "quote", "result": 1.5, "claim": ["c"]}]}]}),
        ("other-report-keys-are-ignored", {"schema_version": "1.0", "counts": {"questions": 1}, "questions": []}),
        ("not-dict-results-do-not-appear-when-grounding-is-empty", {"questions": [{"slug": "q", "grounding": []}]}),
        ("many-entries", {"questions": [{"slug": "q", "grounding": [{"source_id": f"s{n}", "result": "r", "claim": f"c{n}"} for n in range(20)]}]})):
    CASES.value("render_text", slug, args=[report])
CASES.value("render_text", "keyword-argument", kwargs={"report": {"questions": []}})
CASES.refusal("render_text", "report-is-none", args=[None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=('report.get("questions", [])', 3))
CASES.refusal("render_text", "report-is-a-list", args=[[]], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard=('report.get("questions", [])', 3))
CASES.refusal("render_text", "questions-is-none", args=[{"questions": None}], raises="builtins.TypeError",
              message="'NoneType' object is not iterable", guard=('report.get("questions", [])', 3))
CASES.refusal("render_text", "questions-is-an-int", args=[{"questions": 5}], raises="builtins.TypeError",
              message="'int' object is not iterable", guard=('report.get("questions", [])', 3))
CASES.refusal("render_text", "grounding-is-none", args=[{"questions": [{"slug": "q", "grounding": None}]}], raises="builtins.TypeError",
              message="'NoneType' object is not iterable", guard=('question.get("grounding", [])', 2))
FORM_LINE = "form = result.get(\"form\") or GROUNDING_FORM_QUOTE"
# The next statement would refuse the same input in the same words, so it stands as the backstop.
RESULT_LINE = """lines.append(f"  - {result.get('source_id')} [{form}]: {result.get('result')} - {result.get('claim')}")"""
CASES.refusal("render_text", "result-is-not-a-mapping", args=[{"questions": [{"slug": "q", "grounding": [None]}]}],
              raises="builtins.AttributeError", message="'NoneType' object has no attribute 'get'", guard=FORM_LINE,
              backstop=RESULT_LINE)
CASES.refusal("render_text", "result-is-text", args=[{"questions": [{"slug": "q", "grounding": ["r"]}]}], raises="builtins.AttributeError",
              message="'str' object has no attribute 'get'", guard=FORM_LINE, backstop=RESULT_LINE)

# ----------------------------------------------------------------------------- render_report
REPORT = {"schema_version": "1.0", "questions": [{"slug": "q1", "all_verified": True, "grounding": [
    {"source_id": "s1", "form": "quote", "result": "verified", "claim": "A claim."}]}], "counts": {"verified": 1}}
CASES.value("render_report", "json", args=[REPORT, "json"])
CASES.value("render_report", "text", args=[REPORT, "text"])
CASES.value("render_report", "json-keeps-key-order", args=[{"z": 1, "a": {"y": 2, "b": 3}, "m": [3, 1, 2]}, "json"])
CASES.value("render_report", "json-escapes-non-ascii", args=[{"t": "caf\u00e9 \u65e5\u672c \U0001f600"}, "json"])
CASES.value("render_report", "json-escapes-control-characters", args=[{"t": "a\r\nb\tc\x00\x1f\x7f \u2028"}, "json"])
CASES.value("render_report", "json-escapes-a-lone-surrogate", args=[{"t": "\ud800"}, "json"])
CASES.value("render_report", "json-empty-report", args=[{}, "json"])
CASES.value("render_report", "json-empty-containers", args=[{"a": [], "b": {}}, "json"])
CASES.value("render_report", "json-indents-by-two", args=[{"a": {"b": {"c": [1, [2, [3]]]}}}, "json"])
CASES.value("render_report", "json-scalar-report", args=["text", "json"])
CASES.value("render_report", "json-none-report", args=[None, "json"])
CASES.value("render_report", "json-list-report", args=[[1, 2], "json"])
CASES.value("render_report", "json-keeps-nan-and-infinity-as-words", args=[{"n": float("nan"), "i": float("inf"), "m": float("-inf")}, "json"])
CASES.value("render_report", "json-floats-and-ints", args=[{"f": 1.0, "e": 1e22, "t": 0.1, "i": 10**30, "z": -0.0, "b": True, "n": None}, "json"])
CASES.value("render_report", "json-tuple-is-an-array", args=[{"t": (1, 2)}, "json"])
CASES.value("render_report", "json-non-text-keys-become-text", args=[{1: "a", 2.5: "b", None: "d"}, "json"])
CASES.value("render_report", "json-true-key-becomes-text", args=[{True: "c", False: "d"}, "json"])
CASES.value("render_report", "json-long", args=[{"items": list(range(50))}, "json"])
CASES.value("render_report", "text-empty-report", args=[{}, "text"])
CASES.value("render_report", "text-format-is-case-sensitive-json", args=[REPORT, "JSON"])
CASES.value("render_report", "text-format-is-case-sensitive-text", args=[{}, "Text"])
for slug, output_format in (("empty", ""), ("xml", "xml"), ("none", None), ("int", 5), ("json-with-space", "json "), ("list", ["json"]),
                            ("bytes", b"json"), ("yaml", "yaml")):
    CASES.value("render_report", f"format-{slug}-is-rendered-as-text", args=[{"questions": []}, output_format])
CASES.value("render_report", "keyword-arguments", kwargs={"report": {"questions": []}, "output_format": "text"})
CASES.refusal("render_report", "json-set", args=[{"a": {1}}, "json"], raises="builtins.TypeError",
              message="Object of type set is not JSON serializable", guard="json.dumps(report, indent=2, sort_keys=False)")
CASES.refusal("render_report", "json-bytes", args=[{"a": b"x"}, "json"], raises="builtins.TypeError",
              message="Object of type bytes is not JSON serializable", guard="json.dumps(report, indent=2, sort_keys=False)")
CASES.refusal("render_report", "json-decimal", args=[[Decimal("1.5")], "json"], raises="builtins.TypeError",
              message="Object of type Decimal is not JSON serializable", guard="json.dumps(report, indent=2, sort_keys=False)")
CASES.refusal("render_report", "json-tuple-key", args=[{(1, 2): "x"}, "json"], raises="builtins.TypeError",
              message="keys must be str, int, float, bool or None, not tuple", guard="json.dumps(report, indent=2, sort_keys=False)")
CASES.refusal("render_report", "json-path", args=[{"p": Path("a")}, "json"], raises="builtins.TypeError",
              message="Object of type PosixPath is not JSON serializable", guard="json.dumps(report, indent=2, sort_keys=False)")
CASES.refusal("render_report", "text-report-is-none", args=[None, "text"], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=('report.get("questions", [])', 3))
CASES.refusal("render_report", "unknown-format-report-is-text", args=["abc", "xml"], raises="builtins.AttributeError",
              message="'str' object has no attribute 'get'", guard=('report.get("questions", [])', 3))

# ----------------------------------------------------------------------------- names that read or change what is outside their arguments
CASES.exclude("load_sibling_module", "effectful: loads the named sibling script from the scripts directory and keeps the module in a cache")
CASES.exclude("parse_args", "unencodable: returns an argparse.Namespace, which has no encoding; it also reads the process arguments when none are given")
CASES.exclude("timestamp_utc", "effectful: reads the clock")
CASES.exclude("workspace_relative", "effectful: resolves the path against the file system and the working directory")
CASES.exclude("normalized_record_content", "effectful: reads the record file from disk")
CASES.exclude("EvidenceCache", "unencodable: instances are plain objects holding two caches, which have no encoding")
CASES.exclude("EvidenceCache.record", "effectful: reads the record file once and keeps it in the cache")
CASES.exclude("EvidenceCache.sidecar", "effectful: reads and hashes the sidecar file once and keeps it in the cache")
CASES.exclude("verify_question", "effectful: its first statement finds the question file and its next one reads it")
CASES.exclude("build_grounding_report", "effectful: its first statement reads research.yml")
CASES.exclude("build_report", "effectful: its only statement builds the report from the files on disk")
CASES.exclude("stamp_question_verification", "effectful: loads a sibling script, locks, reads and rewrites the question page")
CASES.exclude("resolved_project_root", "effectful: expands the home directory and resolves the path against the file system")
CASES.exclude("run_verify", "effectful: its first statement resolves the project root against the file system, then reads and may rewrite the workspace")
CASES.exclude("main", "effectful: reads the process arguments, the workspace and the clock, writes the report and decides the exit status")

# ----------------------------------------------------------------------------- load_config
# The path is joined before the file is looked at, so a root that cannot be joined is refused without any read.
CASES.refusal_only("load_config", "every call that gets past the path join looks for research.yml on disk")
LOAD_CONFIG_BEYOND = "effectful: every root that can be joined goes on to look for research.yml on disk"
for slug, root, kind in (("text", "workspace", "str"), ("none", None, "NoneType"), ("int", 5, "int"), ("bytes", b"workspace", "bytes"),
                         ("list", ["workspace"], "list"), ("float", 1.5, "float")):
    CASES.refusal("load_config", f"project-root-is-{slug}", args=[root], raises="builtins.TypeError",
                  message=f"unsupported operand type(s) for /: '{kind}' and 'str'", guard='project_root / "research.yml"',
                  beyond=LOAD_CONFIG_BEYOND)
CASES.unreached("if not path.is_file():", "effectful: looks for research.yml on disk")
CASES.unreached("document = yaml.safe_load(", "effectful: reads research.yml from disk")
CASES.unreached("if not isinstance(document, dict):", "effectful: checks what research.yml held")
CASES.unreached("return document", "effectful: returns what research.yml held")

# ----------------------------------------------------------------------------- write_verification_metadata
CASES.refusal_only("write_verification_metadata", "a report that passes both checks goes on to read research.yml and rewrite the question pages")
WRITE_BEYOND = "effectful: a verified report and a verifier id go on to read research.yml and rewrite the question pages"
REQUIRED = "--verified-by is required when --write is set."
VERIFIED_REPORT = {"overall_result": "verified", "questions": []}
for slug, verified_by in (("none", None), ("empty", ""), ("spaces", "   "), ("line-breaks", "\r\n\t"), ("nbsp", "\u00a0"), ("int", 5),
                          ("list", ["agent"]), ("bytes", b"agent"), ("true", True), ("zero", 0)):
    CASES.refusal("write_verification_metadata", f"verifier-{slug}", args=[Path("work"), verified_by, VERIFIED_REPORT],
                  raises="stem.VerifyQuotesError", message=REQUIRED, guard="not verified_by", beyond=WRITE_BEYOND)
CASES.refusal("write_verification_metadata", "verifier-is-checked-before-the-report", args=[Path("work"), "", {}],
              raises="stem.VerifyQuotesError", message=REQUIRED, guard="not verified_by", beyond=WRITE_BEYOND)
NOT_VERIFIED = "All grounding entries must verify before verifier metadata is written."
ANCHOR_BAD = {"form": "anchor", "result": "anchor_value_mismatch", "claim": "c"}
QUOTE_BAD = {"form": "quote", "result": "quote_not_found", "claim": "c"}
for slug, report in (("empty-report", {}), ("not-verified-without-questions", {"overall_result": "not_verified", "questions": []}),
                     ("verdict-case-matters", {"overall_result": "Verified", "questions": []}),
                     ("verdict-with-space", {"overall_result": "verified ", "questions": []}),
                     ("verdict-true", {"overall_result": True, "questions": []}),
                     ("question-without-grounding", {"overall_result": "not_verified", "questions": [{"slug": "q1"}]}),
                     ("quote-failure", {"overall_result": "not_verified", "questions": [{"slug": "q1", "grounding": [QUOTE_BAD]}]}),
                     ("verified-entries-are-listed-only-if-failed", {"overall_result": "not_verified", "questions": [
                         {"slug": "q1", "grounding": [{"form": "quote", "result": "verified"}, QUOTE_BAD]}]}),
                     ("not-dict-questions-are-skipped", {"overall_result": "x", "questions": [None, 5, {"grounding": [QUOTE_BAD]}]}),
                     ("questions-missing", {"overall_result": "x"}), ("failure-lists-keep-their-order", {"overall_result": "x", "questions": [
                         {"grounding": [{"result": "b"}]}, {"grounding": [{"result": "a"}]}]})):
    CASES.refusal("write_verification_metadata", f"quote-code-{slug}", args=[Path("work"), "agent-1", report], raises="stem.VerifyQuotesError",
                  message=NOT_VERIFIED, guard='report.get("overall_result") != RESULT_VERIFIED', beyond=WRITE_BEYOND)
for slug, report in (("anchor-failure", {"overall_result": "not_verified", "questions": [{"slug": "q1", "grounding": [ANCHOR_BAD]}]}),
                     ("anchor-and-quote-failures", {"overall_result": "not_verified", "questions": [
                         {"slug": "q1", "grounding": [QUOTE_BAD]}, {"slug": "q2", "grounding": [ANCHOR_BAD]}]}),
                     ("anchor-failure-beside-verified-quote", {"overall_result": "x", "questions": [
                         {"grounding": [{"form": "quote", "result": "verified"}, ANCHOR_BAD]}]})):
    CASES.refusal("write_verification_metadata", f"anchor-code-{slug}", args=[Path("work"), "agent-1", report], raises="stem.VerifyQuotesError",
                  message=NOT_VERIFIED, guard='report.get("overall_result") != RESULT_VERIFIED', beyond=WRITE_BEYOND)
CASES.refusal("write_verification_metadata", "report-is-none", args=[Path("work"), "agent-1", None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=('report.get("overall_result")', 1), beyond=WRITE_BEYOND)
CASES.refusal("write_verification_metadata", "report-is-a-list", args=[Path("work"), "agent-1", []], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard=('report.get("overall_result")', 1), beyond=WRITE_BEYOND)
CASES.refusal("write_verification_metadata", "questions-is-not-iterable", args=[Path("work"), "agent-1", {"overall_result": "x", "questions": 5}],
              raises="builtins.TypeError", message="'int' object is not iterable", guard=("questions", 4), beyond=WRITE_BEYOND)
CASES.unreached(("config = load_config(project_root)", 2), "effectful: reads research.yml from disk")
CASES.unreached(('for question in report.get("questions", []):', 1), "effectful: rewrites the question pages on disk")

# ----------------------------------------------------------------------------- verify_entry and verify_anchor_entry
# Both check the shape of the entry before the first read of the record file; the rest of each reads the workspace.
CASES.refusal_only("verify_entry", "an entry that has the fields it needs goes on to look for its normalized record on disk")
CASES.refusal_only("verify_anchor_entry", "an entry that has the fields it needs goes on to look for its normalized record on disk")
ENTRY_BEYOND = "effectful: an entry that has its fields goes on to look for the normalized record on disk"
for slug, entry, kind in (("none", None, "NoneType"), ("list", [], "list"), ("text", "quote", "str"), ("int", 5, "int")):
    CASES.refusal("verify_entry", f"entry-is-{slug}", args=[Path("work"), {}, entry], raises="builtins.AttributeError",
                  message=f"'{kind}' object has no attribute 'get'", guard='entry.get("form") == GROUNDING_FORM_ANCHOR', beyond=ENTRY_BEYOND)
for slug, entry in (("empty", {}), ("form-quote", {"form": "quote"}), ("form-none", {"form": None}), ("form-case-differs", {"form": "ANCHOR"}),
                    ("form-list", {"form": ["anchor"]}), ("form-with-claim-only", {"claim": "c", "quote": "q"}),
                    ("form-anchor-text-with-space", {"form": "anchor ", "claim": "c"}), ("anchor-field-only", {"anchor": {"pointer": "/p"}})):
    CASES.refusal("verify_entry", f"quote-entry-{slug}", args=[Path("work"), {}, entry], raises="builtins.KeyError",
                  message="'source_id'", guard=('entry["source_id"]', 2), beyond=ENTRY_BEYOND)
CASES.refusal("verify_entry", "anchor-entry-without-source", args=[Path("work"), {}, {"form": "anchor"}], raises="builtins.KeyError",
              message="'source_id'", guard=('entry["source_id"]', 1), beyond=ENTRY_BEYOND)
CASES.refusal("verify_entry", "anchor-entry-without-anchor", args=[Path("work"), {}, {"form": "anchor", "source_id": "s"}],
              raises="builtins.KeyError", message="'anchor'", guard=('entry["anchor"]', 2), beyond=ENTRY_BEYOND)
CASES.refusal("verify_anchor_entry", "entry-is-empty", args=[Path("work"), {}, {}], raises="builtins.KeyError", message="'source_id'",
              guard=('entry["source_id"]', 1), beyond=ENTRY_BEYOND)
CASES.refusal("verify_anchor_entry", "entry-has-source-only", args=[Path("work"), {}, {"source_id": "s"}], raises="builtins.KeyError",
              message="'anchor'", guard=('entry["anchor"]', 2), beyond=ENTRY_BEYOND)
CASES.refusal("verify_anchor_entry", "entry-is-none", args=[Path("work"), {}, None], raises="builtins.TypeError",
              message="'NoneType' object is not subscriptable", guard=('entry["source_id"]', 1), beyond=ENTRY_BEYOND)
CASES.refusal("verify_anchor_entry", "entry-is-a-list", args=[Path("work"), {}, []], raises="builtins.TypeError",
              message="list indices must be integers or slices, not str", guard=('entry["source_id"]', 1), beyond=ENTRY_BEYOND)
CASES.refusal("verify_anchor_entry", "entry-is-text", args=[Path("work"), {}, "anchor"], raises="builtins.TypeError",
              message="string indices must be integers, not 'str'", guard=('entry["source_id"]', 1), beyond=ENTRY_BEYOND)
ENTRY_TAIL = "effectful: reads the normalized record and the structured-view sidecar from disk"
for fragment in ("record_path, record_label = normalized_record_path(project_root, config, source_id)",
                 "result: dict[str, Any] = {", "if not record_path.is_file():"):
    CASES.unreached((fragment, 1), ENTRY_TAIL)
    CASES.unreached((fragment, 2), ENTRY_TAIL)
CASES.unreached("sidecar, sidecar_label = structured_view_path(", ENTRY_TAIL)
CASES.unreached(("cache = cache or EvidenceCache()", 1), ENTRY_TAIL)
CASES.unreached("frontmatter, _ = cache.record(record_path)", ENTRY_TAIL)
CASES.unreached("loaded = cache.sidecar(frontmatter, sidecar)", ENTRY_TAIL)
CASES.unreached("if loaded.ok:", ENTRY_TAIL)
CASES.unreached('result["pointer"] = verdict["pointer"]', ENTRY_TAIL)
CASES.unreached('result["resolved"] = verdict["resolved"]', ENTRY_TAIL)
CASES.unreached('result["message"] = verdict["message"]', ENTRY_TAIL)
CASES.unreached('result["result"] = verdict["result"]', ENTRY_TAIL)
CASES.unreached('result["remediation"] = verdict["remediation"]', ENTRY_TAIL)
CASES.unreached(("return result", 2), ENTRY_TAIL)
CASES.unreached("frontmatter, body = cache.record(record_path)", ENTRY_TAIL)
CASES.unreached("result.update(_core_quotes.verify_quote(", ENTRY_TAIL)
CASES.unreached(("return result", 4), ENTRY_TAIL)

# ----------------------------------------------------------------------------- names defined in _core_quotes
CASES.exclude("RESULT_VERIFIED", "defined-in: _core_quotes")
CASES.exclude("RESULT_QUOTE_NOT_FOUND", "defined-in: _core_quotes")
CASES.exclude("RESULT_QUOTE_AMBIGUOUS", "defined-in: _core_quotes")
CASES.exclude("RESULT_ANCHOR_NOT_FOUND", "defined-in: _core_quotes")
CASES.exclude("RESULT_QUOTE_NOT_AT_ANCHOR", "defined-in: _core_quotes")
CASES.exclude("normalize_quote_text", "defined-in: _core_quotes")
CASES.exclude("quote_match", "defined-in: _core_quotes")
CASES.exclude("page_anchor", "defined-in: _core_quotes")
CASES.exclude("section_anchor", "defined-in: _core_quotes")
CASES.exclude("resolve_anchor", "defined-in: _core_quotes")

# ----------------------------------------------------------------------------- ledger
# Quote matching and location anchors moved to _core_quotes. Their vectors went with it, under the same ids.
MOVED = "moved to _core_quotes with the code it covers"
for vector_id in (
    "RESULT_VERIFIED:value",
    "RESULT_QUOTE_NOT_FOUND:value",
    "RESULT_QUOTE_AMBIGUOUS:value",
    "RESULT_ANCHOR_NOT_FOUND:value",
    "RESULT_QUOTE_NOT_AT_ANCHOR:value",
    "normalize_quote_text:empty",
    "normalize_quote_text:empty-dehyphenated",
    "normalize_quote_text:plain",
    "normalize_quote_text:plain-dehyphenated",
    "normalize_quote_text:single-character",
    "normalize_quote_text:single-character-dehyphenated",
    "normalize_quote_text:digits-and-marks",
    "normalize_quote_text:digits-and-marks-dehyphenated",
    "normalize_quote_text:already-normal",
    "normalize_quote_text:already-normal-dehyphenated",
    "normalize_quote_text:ascii-punctuation",
    "normalize_quote_text:ascii-punctuation-dehyphenated",
    "normalize_quote_text:ascii-apostrophe-and-quote",
    "normalize_quote_text:ascii-apostrophe-and-quote-dehyphenated",
    "normalize_quote_text:ascii-hyphen",
    "normalize_quote_text:ascii-hyphen-dehyphenated",
    "normalize_quote_text:ascii-control",
    "normalize_quote_text:ascii-control-dehyphenated",
    "normalize_quote_text:trailing-newline",
    "normalize_quote_text:trailing-newline-dehyphenated",
    "normalize_quote_text:leading-newline",
    "normalize_quote_text:leading-newline-dehyphenated",
    "normalize_quote_text:case-upper",
    "normalize_quote_text:case-upper-dehyphenated",
    "normalize_quote_text:case-mixed-case",
    "normalize_quote_text:case-mixed-case-dehyphenated",
    "normalize_quote_text:case-sharp-s",
    "normalize_quote_text:case-sharp-s-dehyphenated",
    "normalize_quote_text:case-capital-sharp-s",
    "normalize_quote_text:case-capital-sharp-s-dehyphenated",
    "normalize_quote_text:case-final-sigma",
    "normalize_quote_text:case-final-sigma-dehyphenated",
    "normalize_quote_text:case-lowercase-final-sigma",
    "normalize_quote_text:case-lowercase-final-sigma-dehyphenated",
    "normalize_quote_text:case-dotted-capital-i",
    "normalize_quote_text:case-dotted-capital-i-dehyphenated",
    "normalize_quote_text:case-dotless-i",
    "normalize_quote_text:case-dotless-i-dehyphenated",
    "normalize_quote_text:case-long-s",
    "normalize_quote_text:case-long-s-dehyphenated",
    "normalize_quote_text:case-greek-tonos",
    "normalize_quote_text:case-greek-tonos-dehyphenated",
    "normalize_quote_text:case-iota-with-dialytika-and-tonos",
    "normalize_quote_text:case-iota-with-dialytika-and-tonos-dehyphenated",
    "normalize_quote_text:case-titlecase-digraph",
    "normalize_quote_text:case-titlecase-digraph-dehyphenated",
    "normalize_quote_text:case-cherokee",
    "normalize_quote_text:case-cherokee-dehyphenated",
    "normalize_quote_text:case-deseret",
    "normalize_quote_text:case-deseret-dehyphenated",
    "normalize_quote_text:case-latin-small-n-preceded-by-apostrophe",
    "normalize_quote_text:case-latin-small-n-preceded-by-apostrophe-dehyphenated",
    "normalize_quote_text:case-cyrillic",
    "normalize_quote_text:case-cyrillic-dehyphenated",
    "normalize_quote_text:case-ascii-i-is-not-turkish",
    "normalize_quote_text:case-ascii-i-is-not-turkish-dehyphenated",
    "normalize_quote_text:ws-space-between",
    "normalize_quote_text:ws-space-between-dehyphenated",
    "normalize_quote_text:ws-space-around-doubled",
    "normalize_quote_text:ws-space-around-doubled-dehyphenated",
    "normalize_quote_text:ws-tab-between",
    "normalize_quote_text:ws-tab-between-dehyphenated",
    "normalize_quote_text:ws-tab-around-doubled",
    "normalize_quote_text:ws-tab-around-doubled-dehyphenated",
    "normalize_quote_text:ws-lf-between",
    "normalize_quote_text:ws-lf-between-dehyphenated",
    "normalize_quote_text:ws-lf-around-doubled",
    "normalize_quote_text:ws-lf-around-doubled-dehyphenated",
    "normalize_quote_text:ws-cr-between",
    "normalize_quote_text:ws-cr-between-dehyphenated",
    "normalize_quote_text:ws-cr-around-doubled",
    "normalize_quote_text:ws-cr-around-doubled-dehyphenated",
    "normalize_quote_text:ws-crlf-between",
    "normalize_quote_text:ws-crlf-between-dehyphenated",
    "normalize_quote_text:ws-crlf-around-doubled",
    "normalize_quote_text:ws-crlf-around-doubled-dehyphenated",
    "normalize_quote_text:ws-vertical-tab-between",
    "normalize_quote_text:ws-vertical-tab-between-dehyphenated",
    "normalize_quote_text:ws-vertical-tab-around-doubled",
    "normalize_quote_text:ws-vertical-tab-around-doubled-dehyphenated",
    "normalize_quote_text:ws-form-feed-between",
    "normalize_quote_text:ws-form-feed-between-dehyphenated",
    "normalize_quote_text:ws-form-feed-around-doubled",
    "normalize_quote_text:ws-form-feed-around-doubled-dehyphenated",
    "normalize_quote_text:ws-file-separator-between",
    "normalize_quote_text:ws-file-separator-between-dehyphenated",
    "normalize_quote_text:ws-file-separator-around-doubled",
    "normalize_quote_text:ws-file-separator-around-doubled-dehyphenated",
    "normalize_quote_text:ws-group-separator-between",
    "normalize_quote_text:ws-group-separator-between-dehyphenated",
    "normalize_quote_text:ws-group-separator-around-doubled",
    "normalize_quote_text:ws-group-separator-around-doubled-dehyphenated",
    "normalize_quote_text:ws-record-separator-between",
    "normalize_quote_text:ws-record-separator-between-dehyphenated",
    "normalize_quote_text:ws-record-separator-around-doubled",
    "normalize_quote_text:ws-record-separator-around-doubled-dehyphenated",
    "normalize_quote_text:ws-unit-separator-between",
    "normalize_quote_text:ws-unit-separator-between-dehyphenated",
    "normalize_quote_text:ws-unit-separator-around-doubled",
    "normalize_quote_text:ws-unit-separator-around-doubled-dehyphenated",
    "normalize_quote_text:ws-next-line-between",
    "normalize_quote_text:ws-next-line-between-dehyphenated",
    "normalize_quote_text:ws-next-line-around-doubled",
    "normalize_quote_text:ws-next-line-around-doubled-dehyphenated",
    "normalize_quote_text:ws-no-break-space-between",
    "normalize_quote_text:ws-no-break-space-between-dehyphenated",
    "normalize_quote_text:ws-no-break-space-around-doubled",
    "normalize_quote_text:ws-no-break-space-around-doubled-dehyphenated",
    "normalize_quote_text:ws-ogham-space-between",
    "normalize_quote_text:ws-ogham-space-between-dehyphenated",
    "normalize_quote_text:ws-ogham-space-around-doubled",
    "normalize_quote_text:ws-ogham-space-around-doubled-dehyphenated",
    "normalize_quote_text:ws-en-quad-between",
    "normalize_quote_text:ws-en-quad-between-dehyphenated",
    "normalize_quote_text:ws-en-quad-around-doubled",
    "normalize_quote_text:ws-en-quad-around-doubled-dehyphenated",
    "normalize_quote_text:ws-em-quad-between",
    "normalize_quote_text:ws-em-quad-between-dehyphenated",
    "normalize_quote_text:ws-em-quad-around-doubled",
    "normalize_quote_text:ws-em-quad-around-doubled-dehyphenated",
    "normalize_quote_text:ws-en-space-between",
    "normalize_quote_text:ws-en-space-between-dehyphenated",
    "normalize_quote_text:ws-en-space-around-doubled",
    "normalize_quote_text:ws-en-space-around-doubled-dehyphenated",
    "normalize_quote_text:ws-em-space-between",
    "normalize_quote_text:ws-em-space-between-dehyphenated",
    "normalize_quote_text:ws-em-space-around-doubled",
    "normalize_quote_text:ws-em-space-around-doubled-dehyphenated",
    "normalize_quote_text:ws-three-per-em-between",
    "normalize_quote_text:ws-three-per-em-between-dehyphenated",
    "normalize_quote_text:ws-three-per-em-around-doubled",
    "normalize_quote_text:ws-three-per-em-around-doubled-dehyphenated",
    "normalize_quote_text:ws-four-per-em-between",
    "normalize_quote_text:ws-four-per-em-between-dehyphenated",
    "normalize_quote_text:ws-four-per-em-around-doubled",
    "normalize_quote_text:ws-four-per-em-around-doubled-dehyphenated",
    "normalize_quote_text:ws-six-per-em-between",
    "normalize_quote_text:ws-six-per-em-between-dehyphenated",
    "normalize_quote_text:ws-six-per-em-around-doubled",
    "normalize_quote_text:ws-six-per-em-around-doubled-dehyphenated",
    "normalize_quote_text:ws-figure-space-between",
    "normalize_quote_text:ws-figure-space-between-dehyphenated",
    "normalize_quote_text:ws-figure-space-around-doubled",
    "normalize_quote_text:ws-figure-space-around-doubled-dehyphenated",
    "normalize_quote_text:ws-punctuation-space-between",
    "normalize_quote_text:ws-punctuation-space-between-dehyphenated",
    "normalize_quote_text:ws-punctuation-space-around-doubled",
    "normalize_quote_text:ws-punctuation-space-around-doubled-dehyphenated",
    "normalize_quote_text:ws-thin-space-between",
    "normalize_quote_text:ws-thin-space-between-dehyphenated",
    "normalize_quote_text:ws-thin-space-around-doubled",
    "normalize_quote_text:ws-thin-space-around-doubled-dehyphenated",
    "normalize_quote_text:ws-hair-space-between",
    "normalize_quote_text:ws-hair-space-between-dehyphenated",
    "normalize_quote_text:ws-hair-space-around-doubled",
    "normalize_quote_text:ws-hair-space-around-doubled-dehyphenated",
    "normalize_quote_text:ws-line-separator-between",
    "normalize_quote_text:ws-line-separator-between-dehyphenated",
    "normalize_quote_text:ws-line-separator-around-doubled",
    "normalize_quote_text:ws-line-separator-around-doubled-dehyphenated",
    "normalize_quote_text:ws-paragraph-separator-between",
    "normalize_quote_text:ws-paragraph-separator-between-dehyphenated",
    "normalize_quote_text:ws-paragraph-separator-around-doubled",
    "normalize_quote_text:ws-paragraph-separator-around-doubled-dehyphenated",
    "normalize_quote_text:ws-narrow-no-break-space-between",
    "normalize_quote_text:ws-narrow-no-break-space-between-dehyphenated",
    "normalize_quote_text:ws-narrow-no-break-space-around-doubled",
    "normalize_quote_text:ws-narrow-no-break-space-around-doubled-dehyphenated",
    "normalize_quote_text:ws-medium-math-space-between",
    "normalize_quote_text:ws-medium-math-space-between-dehyphenated",
    "normalize_quote_text:ws-medium-math-space-around-doubled",
    "normalize_quote_text:ws-medium-math-space-around-doubled-dehyphenated",
    "normalize_quote_text:ws-ideographic-space-between",
    "normalize_quote_text:ws-ideographic-space-between-dehyphenated",
    "normalize_quote_text:ws-ideographic-space-around-doubled",
    "normalize_quote_text:ws-ideographic-space-around-doubled-dehyphenated",
    "normalize_quote_text:ws-mixed-run",
    "normalize_quote_text:ws-mixed-run-dehyphenated",
    "normalize_quote_text:ws-only",
    "normalize_quote_text:ws-only-dehyphenated",
    "normalize_quote_text:ws-one-space-only",
    "normalize_quote_text:ws-one-space-only-dehyphenated",
    "normalize_quote_text:ws-between-three-words",
    "normalize_quote_text:ws-between-three-words-dehyphenated",
    "normalize_quote_text:invisible-zero-width-space-inside",
    "normalize_quote_text:invisible-zero-width-space-inside-dehyphenated",
    "normalize_quote_text:invisible-zero-width-space-around",
    "normalize_quote_text:invisible-zero-width-space-around-dehyphenated",
    "normalize_quote_text:invisible-zero-width-non-joiner-inside",
    "normalize_quote_text:invisible-zero-width-non-joiner-inside-dehyphenated",
    "normalize_quote_text:invisible-zero-width-non-joiner-around",
    "normalize_quote_text:invisible-zero-width-non-joiner-around-dehyphenated",
    "normalize_quote_text:invisible-zero-width-joiner-inside",
    "normalize_quote_text:invisible-zero-width-joiner-inside-dehyphenated",
    "normalize_quote_text:invisible-zero-width-joiner-around",
    "normalize_quote_text:invisible-zero-width-joiner-around-dehyphenated",
    "normalize_quote_text:invisible-word-joiner-inside",
    "normalize_quote_text:invisible-word-joiner-inside-dehyphenated",
    "normalize_quote_text:invisible-word-joiner-around",
    "normalize_quote_text:invisible-word-joiner-around-dehyphenated",
    "normalize_quote_text:invisible-byte-order-mark-inside",
    "normalize_quote_text:invisible-byte-order-mark-inside-dehyphenated",
    "normalize_quote_text:invisible-byte-order-mark-around",
    "normalize_quote_text:invisible-byte-order-mark-around-dehyphenated",
    "normalize_quote_text:invisible-mongolian-vowel-separator-inside",
    "normalize_quote_text:invisible-mongolian-vowel-separator-inside-dehyphenated",
    "normalize_quote_text:invisible-mongolian-vowel-separator-around",
    "normalize_quote_text:invisible-mongolian-vowel-separator-around-dehyphenated",
    "normalize_quote_text:invisible-left-to-right-mark-inside",
    "normalize_quote_text:invisible-left-to-right-mark-inside-dehyphenated",
    "normalize_quote_text:invisible-left-to-right-mark-around",
    "normalize_quote_text:invisible-left-to-right-mark-around-dehyphenated",
    "normalize_quote_text:invisible-right-to-left-override-inside",
    "normalize_quote_text:invisible-right-to-left-override-inside-dehyphenated",
    "normalize_quote_text:invisible-right-to-left-override-around",
    "normalize_quote_text:invisible-right-to-left-override-around-dehyphenated",
    "normalize_quote_text:invisible-braille-blank-inside",
    "normalize_quote_text:invisible-braille-blank-inside-dehyphenated",
    "normalize_quote_text:invisible-braille-blank-around",
    "normalize_quote_text:invisible-braille-blank-around-dehyphenated",
    "normalize_quote_text:invisible-hangul-filler-inside",
    "normalize_quote_text:invisible-hangul-filler-inside-dehyphenated",
    "normalize_quote_text:invisible-hangul-filler-around",
    "normalize_quote_text:invisible-hangul-filler-around-dehyphenated",
    "normalize_quote_text:invisible-nul-inside",
    "normalize_quote_text:invisible-nul-inside-dehyphenated",
    "normalize_quote_text:invisible-nul-around",
    "normalize_quote_text:invisible-nul-around-dehyphenated",
    "normalize_quote_text:invisible-delete-inside",
    "normalize_quote_text:invisible-delete-inside-dehyphenated",
    "normalize_quote_text:invisible-delete-around",
    "normalize_quote_text:invisible-delete-around-dehyphenated",
    "normalize_quote_text:invisible-zero-width-no-break-space-pair-inside",
    "normalize_quote_text:invisible-zero-width-no-break-space-pair-inside-dehyphenated",
    "normalize_quote_text:invisible-zero-width-no-break-space-pair-around",
    "normalize_quote_text:invisible-zero-width-no-break-space-pair-around-dehyphenated",
    "normalize_quote_text:invisible-variation-selector-inside",
    "normalize_quote_text:invisible-variation-selector-inside-dehyphenated",
    "normalize_quote_text:invisible-variation-selector-around",
    "normalize_quote_text:invisible-variation-selector-around-dehyphenated",
    "normalize_quote_text:invisible-object-replacement-inside",
    "normalize_quote_text:invisible-object-replacement-inside-dehyphenated",
    "normalize_quote_text:invisible-object-replacement-around",
    "normalize_quote_text:invisible-object-replacement-around-dehyphenated",
    "normalize_quote_text:invisible-replacement-character-inside",
    "normalize_quote_text:invisible-replacement-character-inside-dehyphenated",
    "normalize_quote_text:invisible-replacement-character-around",
    "normalize_quote_text:invisible-replacement-character-around-dehyphenated",
    "normalize_quote_text:invisible-combining-grapheme-joiner-inside",
    "normalize_quote_text:invisible-combining-grapheme-joiner-inside-dehyphenated",
    "normalize_quote_text:invisible-combining-grapheme-joiner-around",
    "normalize_quote_text:invisible-combining-grapheme-joiner-around-dehyphenated",
    "normalize_quote_text:invisible-invisible-separator-inside",
    "normalize_quote_text:invisible-invisible-separator-inside-dehyphenated",
    "normalize_quote_text:invisible-invisible-separator-around",
    "normalize_quote_text:invisible-invisible-separator-around-dehyphenated",
    "normalize_quote_text:dash-hyphen-tight",
    "normalize_quote_text:dash-hyphen-tight-dehyphenated",
    "normalize_quote_text:dash-hyphen-spaced",
    "normalize_quote_text:dash-hyphen-spaced-dehyphenated",
    "normalize_quote_text:dash-hyphen-before-line-break",
    "normalize_quote_text:dash-hyphen-before-line-break-dehyphenated",
    "normalize_quote_text:dash-hyphen-doubled",
    "normalize_quote_text:dash-hyphen-doubled-dehyphenated",
    "normalize_quote_text:dash-non-breaking-hyphen-tight",
    "normalize_quote_text:dash-non-breaking-hyphen-tight-dehyphenated",
    "normalize_quote_text:dash-non-breaking-hyphen-spaced",
    "normalize_quote_text:dash-non-breaking-hyphen-spaced-dehyphenated",
    "normalize_quote_text:dash-non-breaking-hyphen-before-line-break",
    "normalize_quote_text:dash-non-breaking-hyphen-before-line-break-dehyphenated",
    "normalize_quote_text:dash-non-breaking-hyphen-doubled",
    "normalize_quote_text:dash-non-breaking-hyphen-doubled-dehyphenated",
    "normalize_quote_text:dash-figure-dash-tight",
    "normalize_quote_text:dash-figure-dash-tight-dehyphenated",
    "normalize_quote_text:dash-figure-dash-spaced",
    "normalize_quote_text:dash-figure-dash-spaced-dehyphenated",
    "normalize_quote_text:dash-figure-dash-before-line-break",
    "normalize_quote_text:dash-figure-dash-before-line-break-dehyphenated",
    "normalize_quote_text:dash-figure-dash-doubled",
    "normalize_quote_text:dash-figure-dash-doubled-dehyphenated",
    "normalize_quote_text:dash-en-dash-tight",
    "normalize_quote_text:dash-en-dash-tight-dehyphenated",
    "normalize_quote_text:dash-en-dash-spaced",
    "normalize_quote_text:dash-en-dash-spaced-dehyphenated",
    "normalize_quote_text:dash-en-dash-before-line-break",
    "normalize_quote_text:dash-en-dash-before-line-break-dehyphenated",
    "normalize_quote_text:dash-en-dash-doubled",
    "normalize_quote_text:dash-en-dash-doubled-dehyphenated",
    "normalize_quote_text:dash-em-dash-tight",
    "normalize_quote_text:dash-em-dash-tight-dehyphenated",
    "normalize_quote_text:dash-em-dash-spaced",
    "normalize_quote_text:dash-em-dash-spaced-dehyphenated",
    "normalize_quote_text:dash-em-dash-before-line-break",
    "normalize_quote_text:dash-em-dash-before-line-break-dehyphenated",
    "normalize_quote_text:dash-em-dash-doubled",
    "normalize_quote_text:dash-em-dash-doubled-dehyphenated",
    "normalize_quote_text:dash-small-hyphen-minus-tight",
    "normalize_quote_text:dash-small-hyphen-minus-tight-dehyphenated",
    "normalize_quote_text:dash-small-hyphen-minus-before-line-break",
    "normalize_quote_text:dash-small-hyphen-minus-before-line-break-dehyphenated",
    "normalize_quote_text:dash-fullwidth-hyphen-minus-tight",
    "normalize_quote_text:dash-fullwidth-hyphen-minus-tight-dehyphenated",
    "normalize_quote_text:dash-fullwidth-hyphen-minus-before-line-break",
    "normalize_quote_text:dash-fullwidth-hyphen-minus-before-line-break-dehyphenated",
    "normalize_quote_text:dash-kept-horizontal-bar",
    "normalize_quote_text:dash-kept-horizontal-bar-dehyphenated",
    "normalize_quote_text:dash-kept-horizontal-bar-before-line-break",
    "normalize_quote_text:dash-kept-horizontal-bar-before-line-break-dehyphenated",
    "normalize_quote_text:dash-kept-minus-sign",
    "normalize_quote_text:dash-kept-minus-sign-dehyphenated",
    "normalize_quote_text:dash-kept-minus-sign-before-line-break",
    "normalize_quote_text:dash-kept-minus-sign-before-line-break-dehyphenated",
    "normalize_quote_text:dash-kept-hyphen-bullet",
    "normalize_quote_text:dash-kept-hyphen-bullet-dehyphenated",
    "normalize_quote_text:dash-kept-hyphen-bullet-before-line-break",
    "normalize_quote_text:dash-kept-hyphen-bullet-before-line-break-dehyphenated",
    "normalize_quote_text:dash-kept-armenian-hyphen",
    "normalize_quote_text:dash-kept-armenian-hyphen-dehyphenated",
    "normalize_quote_text:dash-kept-armenian-hyphen-before-line-break",
    "normalize_quote_text:dash-kept-armenian-hyphen-before-line-break-dehyphenated",
    "normalize_quote_text:dash-kept-hebrew-maqaf",
    "normalize_quote_text:dash-kept-hebrew-maqaf-dehyphenated",
    "normalize_quote_text:dash-kept-hebrew-maqaf-before-line-break",
    "normalize_quote_text:dash-kept-hebrew-maqaf-before-line-break-dehyphenated",
    "normalize_quote_text:dash-kept-two-em-dash",
    "normalize_quote_text:dash-kept-two-em-dash-dehyphenated",
    "normalize_quote_text:dash-kept-two-em-dash-before-line-break",
    "normalize_quote_text:dash-kept-two-em-dash-before-line-break-dehyphenated",
    "normalize_quote_text:dash-kept-wave-dash",
    "normalize_quote_text:dash-kept-wave-dash-dehyphenated",
    "normalize_quote_text:dash-kept-wave-dash-before-line-break",
    "normalize_quote_text:dash-kept-wave-dash-before-line-break-dehyphenated",
    "normalize_quote_text:dash-kept-tilde",
    "normalize_quote_text:dash-kept-tilde-dehyphenated",
    "normalize_quote_text:dash-kept-tilde-before-line-break",
    "normalize_quote_text:dash-kept-tilde-before-line-break-dehyphenated",
    "normalize_quote_text:dash-kept-underscore",
    "normalize_quote_text:dash-kept-underscore-dehyphenated",
    "normalize_quote_text:dash-kept-underscore-before-line-break",
    "normalize_quote_text:dash-kept-underscore-before-line-break-dehyphenated",
    "normalize_quote_text:dash-kept-double-ascii-hyphen",
    "normalize_quote_text:dash-kept-double-ascii-hyphen-dehyphenated",
    "normalize_quote_text:dash-kept-double-ascii-hyphen-before-line-break",
    "normalize_quote_text:dash-kept-double-ascii-hyphen-before-line-break-dehyphenated",
    "normalize_quote_text:dash-kept-ascii-hyphen-minus",
    "normalize_quote_text:dash-kept-ascii-hyphen-minus-dehyphenated",
    "normalize_quote_text:dash-kept-ascii-hyphen-minus-before-line-break",
    "normalize_quote_text:dash-kept-ascii-hyphen-minus-before-line-break-dehyphenated",
    "normalize_quote_text:soft-hyphen-inside-word",
    "normalize_quote_text:soft-hyphen-inside-word-dehyphenated",
    "normalize_quote_text:soft-hyphen-doubled",
    "normalize_quote_text:soft-hyphen-doubled-dehyphenated",
    "normalize_quote_text:soft-hyphen-alone",
    "normalize_quote_text:soft-hyphen-alone-dehyphenated",
    "normalize_quote_text:soft-hyphen-at-ends",
    "normalize_quote_text:soft-hyphen-at-ends-dehyphenated",
    "normalize_quote_text:soft-hyphen-before-line-break",
    "normalize_quote_text:soft-hyphen-before-line-break-dehyphenated",
    "normalize_quote_text:soft-hyphen-after-hyphen-before-line-break",
    "normalize_quote_text:soft-hyphen-after-hyphen-before-line-break-dehyphenated",
    "normalize_quote_text:soft-hyphen-after-line-break",
    "normalize_quote_text:soft-hyphen-after-line-break-dehyphenated",
    "normalize_quote_text:soft-hyphen-between-spaces",
    "normalize_quote_text:soft-hyphen-between-spaces-dehyphenated",
    "normalize_quote_text:quote-left-single",
    "normalize_quote_text:quote-left-single-dehyphenated",
    "normalize_quote_text:quote-left-single-next-to-ascii",
    "normalize_quote_text:quote-left-single-next-to-ascii-dehyphenated",
    "normalize_quote_text:quote-right-single",
    "normalize_quote_text:quote-right-single-dehyphenated",
    "normalize_quote_text:quote-right-single-next-to-ascii",
    "normalize_quote_text:quote-right-single-next-to-ascii-dehyphenated",
    "normalize_quote_text:quote-single-low-9",
    "normalize_quote_text:quote-single-low-9-dehyphenated",
    "normalize_quote_text:quote-single-low-9-next-to-ascii",
    "normalize_quote_text:quote-single-low-9-next-to-ascii-dehyphenated",
    "normalize_quote_text:quote-single-high-reversed-9",
    "normalize_quote_text:quote-single-high-reversed-9-dehyphenated",
    "normalize_quote_text:quote-single-high-reversed-9-next-to-ascii",
    "normalize_quote_text:quote-single-high-reversed-9-next-to-ascii-dehyphenated",
    "normalize_quote_text:quote-left-double",
    "normalize_quote_text:quote-left-double-dehyphenated",
    "normalize_quote_text:quote-left-double-next-to-ascii",
    "normalize_quote_text:quote-left-double-next-to-ascii-dehyphenated",
    "normalize_quote_text:quote-right-double",
    "normalize_quote_text:quote-right-double-dehyphenated",
    "normalize_quote_text:quote-right-double-next-to-ascii",
    "normalize_quote_text:quote-right-double-next-to-ascii-dehyphenated",
    "normalize_quote_text:quote-double-low-9",
    "normalize_quote_text:quote-double-low-9-dehyphenated",
    "normalize_quote_text:quote-double-low-9-next-to-ascii",
    "normalize_quote_text:quote-double-low-9-next-to-ascii-dehyphenated",
    "normalize_quote_text:quote-double-high-reversed-9",
    "normalize_quote_text:quote-double-high-reversed-9-dehyphenated",
    "normalize_quote_text:quote-double-high-reversed-9-next-to-ascii",
    "normalize_quote_text:quote-double-high-reversed-9-next-to-ascii-dehyphenated",
    "normalize_quote_text:quote-fullwidth-apostrophe",
    "normalize_quote_text:quote-fullwidth-apostrophe-dehyphenated",
    "normalize_quote_text:quote-fullwidth-quotation-mark",
    "normalize_quote_text:quote-fullwidth-quotation-mark-dehyphenated",
    "normalize_quote_text:quote-not-mapped-single-left-angle",
    "normalize_quote_text:quote-not-mapped-single-left-angle-dehyphenated",
    "normalize_quote_text:quote-not-mapped-single-right-angle",
    "normalize_quote_text:quote-not-mapped-single-right-angle-dehyphenated",
    "normalize_quote_text:quote-not-mapped-double-left-angle",
    "normalize_quote_text:quote-not-mapped-double-left-angle-dehyphenated",
    "normalize_quote_text:quote-not-mapped-double-right-angle",
    "normalize_quote_text:quote-not-mapped-double-right-angle-dehyphenated",
    "normalize_quote_text:quote-not-mapped-prime",
    "normalize_quote_text:quote-not-mapped-prime-dehyphenated",
    "normalize_quote_text:quote-not-mapped-double-prime",
    "normalize_quote_text:quote-not-mapped-double-prime-dehyphenated",
    "normalize_quote_text:quote-not-mapped-grave",
    "normalize_quote_text:quote-not-mapped-grave-dehyphenated",
    "normalize_quote_text:quote-not-mapped-acute",
    "normalize_quote_text:quote-not-mapped-acute-dehyphenated",
    "normalize_quote_text:quote-not-mapped-modifier-apostrophe",
    "normalize_quote_text:quote-not-mapped-modifier-apostrophe-dehyphenated",
    "normalize_quote_text:quote-not-mapped-corner-bracket",
    "normalize_quote_text:quote-not-mapped-corner-bracket-dehyphenated",
    "normalize_quote_text:quote-not-mapped-low-9-reversed",
    "normalize_quote_text:quote-not-mapped-low-9-reversed-dehyphenated",
    "normalize_quote_text:quote-not-mapped-heavy-comma-ornament",
    "normalize_quote_text:quote-not-mapped-heavy-comma-ornament-dehyphenated",
    "normalize_quote_text:quote-not-mapped-ascii-backtick-pair",
    "normalize_quote_text:quote-not-mapped-ascii-backtick-pair-dehyphenated",
    "normalize_quote_text:compat-fi",
    "normalize_quote_text:compat-fi-dehyphenated",
    "normalize_quote_text:compat-fl",
    "normalize_quote_text:compat-fl-dehyphenated",
    "normalize_quote_text:compat-ff",
    "normalize_quote_text:compat-ff-dehyphenated",
    "normalize_quote_text:compat-ffi",
    "normalize_quote_text:compat-ffi-dehyphenated",
    "normalize_quote_text:compat-ffl",
    "normalize_quote_text:compat-ffl-dehyphenated",
    "normalize_quote_text:compat-long-s-t",
    "normalize_quote_text:compat-long-s-t-dehyphenated",
    "normalize_quote_text:compat-st",
    "normalize_quote_text:compat-st-dehyphenated",
    "normalize_quote_text:compat-ij",
    "normalize_quote_text:compat-ij-dehyphenated",
    "normalize_quote_text:compat-capital-ij",
    "normalize_quote_text:compat-capital-ij-dehyphenated",
    "normalize_quote_text:compat-dz-digraph",
    "normalize_quote_text:compat-dz-digraph-dehyphenated",
    "normalize_quote_text:compat-lj-titlecase",
    "normalize_quote_text:compat-lj-titlecase-dehyphenated",
    "normalize_quote_text:compat-arabic-ligature",
    "normalize_quote_text:compat-arabic-ligature-dehyphenated",
    "normalize_quote_text:compat-fullwidth-latin",
    "normalize_quote_text:compat-fullwidth-latin-dehyphenated",
    "normalize_quote_text:compat-fullwidth-digits",
    "normalize_quote_text:compat-fullwidth-digits-dehyphenated",
    "normalize_quote_text:compat-fullwidth-punctuation",
    "normalize_quote_text:compat-fullwidth-punctuation-dehyphenated",
    "normalize_quote_text:compat-halfwidth-katakana",
    "normalize_quote_text:compat-halfwidth-katakana-dehyphenated",
    "normalize_quote_text:compat-halfwidth-voiced-kana",
    "normalize_quote_text:compat-halfwidth-voiced-kana-dehyphenated",
    "normalize_quote_text:compat-circled-digit",
    "normalize_quote_text:compat-circled-digit-dehyphenated",
    "normalize_quote_text:compat-superscript-two",
    "normalize_quote_text:compat-superscript-two-dehyphenated",
    "normalize_quote_text:compat-subscript-two",
    "normalize_quote_text:compat-subscript-two-dehyphenated",
    "normalize_quote_text:compat-roman-numeral-four",
    "normalize_quote_text:compat-roman-numeral-four-dehyphenated",
    "normalize_quote_text:compat-trade-mark",
    "normalize_quote_text:compat-trade-mark-dehyphenated",
    "normalize_quote_text:compat-degree-celsius",
    "normalize_quote_text:compat-degree-celsius-dehyphenated",
    "normalize_quote_text:compat-square-kg",
    "normalize_quote_text:compat-square-kg-dehyphenated",
    "normalize_quote_text:compat-one-half",
    "normalize_quote_text:compat-one-half-dehyphenated",
    "normalize_quote_text:compat-fraction-slash",
    "normalize_quote_text:compat-fraction-slash-dehyphenated",
    "normalize_quote_text:compat-ohm-sign",
    "normalize_quote_text:compat-ohm-sign-dehyphenated",
    "normalize_quote_text:compat-angstrom-sign",
    "normalize_quote_text:compat-angstrom-sign-dehyphenated",
    "normalize_quote_text:compat-kelvin-sign",
    "normalize_quote_text:compat-kelvin-sign-dehyphenated",
    "normalize_quote_text:compat-math-bold-a",
    "normalize_quote_text:compat-math-bold-a-dehyphenated",
    "normalize_quote_text:compat-math-bold-zero",
    "normalize_quote_text:compat-math-bold-zero-dehyphenated",
    "normalize_quote_text:compat-two-dot-leader",
    "normalize_quote_text:compat-two-dot-leader-dehyphenated",
    "normalize_quote_text:compat-one-dot-leader",
    "normalize_quote_text:compat-one-dot-leader-dehyphenated",
    "normalize_quote_text:compat-ae-ligature",
    "normalize_quote_text:compat-ae-ligature-dehyphenated",
    "normalize_quote_text:compat-oe-ligature",
    "normalize_quote_text:compat-oe-ligature-dehyphenated",
    "normalize_quote_text:compat-capital-oe-ligature",
    "normalize_quote_text:compat-capital-oe-ligature-dehyphenated",
    "normalize_quote_text:compat-eszett-is-not-compatibility",
    "normalize_quote_text:compat-eszett-is-not-compatibility-dehyphenated",
    "normalize_quote_text:compat-micro-sign",
    "normalize_quote_text:compat-micro-sign-dehyphenated",
    "normalize_quote_text:compat-ordinal-indicator",
    "normalize_quote_text:compat-ordinal-indicator-dehyphenated",
    "normalize_quote_text:compat-numero",
    "normalize_quote_text:compat-numero-dehyphenated",
    "normalize_quote_text:compat-narrow-nbsp-number",
    "normalize_quote_text:compat-narrow-nbsp-number-dehyphenated",
    "normalize_quote_text:ellipsis-character",
    "normalize_quote_text:ellipsis-character-dehyphenated",
    "normalize_quote_text:ellipsis-three-periods",
    "normalize_quote_text:ellipsis-three-periods-dehyphenated",
    "normalize_quote_text:ellipsis-two-dot-leader-and-period",
    "normalize_quote_text:ellipsis-two-dot-leader-and-period-dehyphenated",
    "normalize_quote_text:ellipsis-midline",
    "normalize_quote_text:ellipsis-midline-dehyphenated",
    "normalize_quote_text:ellipsis-bracketed",
    "normalize_quote_text:ellipsis-bracketed-dehyphenated",
    "normalize_quote_text:ellipsis-at-end-before-hyphen-break",
    "normalize_quote_text:ellipsis-at-end-before-hyphen-break-dehyphenated",
    "normalize_quote_text:form-composed-e-acute",
    "normalize_quote_text:form-composed-e-acute-dehyphenated",
    "normalize_quote_text:form-decomposed-e-acute",
    "normalize_quote_text:form-decomposed-e-acute-dehyphenated",
    "normalize_quote_text:form-without-accent",
    "normalize_quote_text:form-without-accent-dehyphenated",
    "normalize_quote_text:form-capital-decomposed",
    "normalize_quote_text:form-capital-decomposed-dehyphenated",
    "normalize_quote_text:form-mark-with-no-composite",
    "normalize_quote_text:form-mark-with-no-composite-dehyphenated",
    "normalize_quote_text:form-lone-combining-mark",
    "normalize_quote_text:form-lone-combining-mark-dehyphenated",
    "normalize_quote_text:form-mark-after-space",
    "normalize_quote_text:form-mark-after-space-dehyphenated",
    "normalize_quote_text:form-two-marks-already-ordered",
    "normalize_quote_text:form-two-marks-already-ordered-dehyphenated",
    "normalize_quote_text:form-two-marks-reordered",
    "normalize_quote_text:form-two-marks-reordered-dehyphenated",
    "normalize_quote_text:form-mark-after-composed",
    "normalize_quote_text:form-mark-after-composed-dehyphenated",
    "normalize_quote_text:form-umlaut",
    "normalize_quote_text:form-umlaut-dehyphenated",
    "normalize_quote_text:form-tilde",
    "normalize_quote_text:form-tilde-dehyphenated",
    "normalize_quote_text:form-ring",
    "normalize_quote_text:form-ring-dehyphenated",
    "normalize_quote_text:form-hangul-jamo",
    "normalize_quote_text:form-hangul-jamo-dehyphenated",
    "normalize_quote_text:form-hangul-syllable",
    "normalize_quote_text:form-hangul-syllable-dehyphenated",
    "normalize_quote_text:form-devanagari-virama",
    "normalize_quote_text:form-devanagari-virama-dehyphenated",
    "normalize_quote_text:form-arabic-harakat",
    "normalize_quote_text:form-arabic-harakat-dehyphenated",
    "normalize_quote_text:form-ligature-then-mark",
    "normalize_quote_text:form-ligature-then-mark-dehyphenated",
    "normalize_quote_text:form-canonical-singleton-kelvin-then-mark",
    "normalize_quote_text:form-canonical-singleton-kelvin-then-mark-dehyphenated",
    "normalize_quote_text:form-cjk-compatibility-ideograph",
    "normalize_quote_text:form-cjk-compatibility-ideograph-dehyphenated",
    "normalize_quote_text:form-greek-ypogegrammeni",
    "normalize_quote_text:form-greek-ypogegrammeni-dehyphenated",
    "normalize_quote_text:form-vietnamese-stacked",
    "normalize_quote_text:form-vietnamese-stacked-dehyphenated",
    "normalize_quote_text:form-vietnamese-decomposed",
    "normalize_quote_text:form-vietnamese-decomposed-dehyphenated",
    "normalize_quote_text:form-case-and-accent",
    "normalize_quote_text:form-case-and-accent-dehyphenated",
    "normalize_quote_text:break-plain",
    "normalize_quote_text:break-plain-dehyphenated",
    "normalize_quote_text:break-space-after-hyphen",
    "normalize_quote_text:break-space-after-hyphen-dehyphenated",
    "normalize_quote_text:break-tab-after-hyphen",
    "normalize_quote_text:break-tab-after-hyphen-dehyphenated",
    "normalize_quote_text:break-blanks-around-the-break",
    "normalize_quote_text:break-blanks-around-the-break-dehyphenated",
    "normalize_quote_text:break-space-before-next-line",
    "normalize_quote_text:break-space-before-next-line-dehyphenated",
    "normalize_quote_text:break-tab-before-next-line",
    "normalize_quote_text:break-tab-before-next-line-dehyphenated",
    "normalize_quote_text:break-two-line-feeds",
    "normalize_quote_text:break-two-line-feeds-dehyphenated",
    "normalize_quote_text:break-two-line-feeds-with-blanks",
    "normalize_quote_text:break-two-line-feeds-with-blanks-dehyphenated",
    "normalize_quote_text:break-crlf",
    "normalize_quote_text:break-crlf-dehyphenated",
    "normalize_quote_text:break-cr",
    "normalize_quote_text:break-cr-dehyphenated",
    "normalize_quote_text:break-cr-before-lf",
    "normalize_quote_text:break-cr-before-lf-dehyphenated",
    "normalize_quote_text:break-line-separator",
    "normalize_quote_text:break-line-separator-dehyphenated",
    "normalize_quote_text:break-paragraph-separator",
    "normalize_quote_text:break-paragraph-separator-dehyphenated",
    "normalize_quote_text:break-next-line",
    "normalize_quote_text:break-next-line-dehyphenated",
    "normalize_quote_text:break-vertical-tab",
    "normalize_quote_text:break-vertical-tab-dehyphenated",
    "normalize_quote_text:break-form-feed",
    "normalize_quote_text:break-form-feed-dehyphenated",
    "normalize_quote_text:break-hyphen-after-the-break",
    "normalize_quote_text:break-hyphen-after-the-break-dehyphenated",
    "normalize_quote_text:break-space-before-hyphen",
    "normalize_quote_text:break-space-before-hyphen-dehyphenated",
    "normalize_quote_text:break-double-hyphen",
    "normalize_quote_text:break-double-hyphen-dehyphenated",
    "normalize_quote_text:break-hyphen-at-end",
    "normalize_quote_text:break-hyphen-at-end-dehyphenated",
    "normalize_quote_text:break-hyphen-at-start",
    "normalize_quote_text:break-hyphen-at-start-dehyphenated",
    "normalize_quote_text:break-hyphen-alone-with-line-feed",
    "normalize_quote_text:break-hyphen-alone-with-line-feed-dehyphenated",
    "normalize_quote_text:break-hyphen-alone",
    "normalize_quote_text:break-hyphen-alone-dehyphenated",
    "normalize_quote_text:break-hyphen-space-alone",
    "normalize_quote_text:break-hyphen-space-alone-dehyphenated",
    "normalize_quote_text:break-hyphen-at-end-no-line-feed",
    "normalize_quote_text:break-hyphen-at-end-no-line-feed-dehyphenated",
    "normalize_quote_text:break-several-breaks",
    "normalize_quote_text:break-several-breaks-dehyphenated",
    "normalize_quote_text:break-several-breaks-with-blanks",
    "normalize_quote_text:break-several-breaks-with-blanks-dehyphenated",
    "normalize_quote_text:break-break-after-digits",
    "normalize_quote_text:break-break-after-digits-dehyphenated",
    "normalize_quote_text:break-break-before-capital",
    "normalize_quote_text:break-break-before-capital-dehyphenated",
    "normalize_quote_text:break-no-break-space-before-line-feed",
    "normalize_quote_text:break-no-break-space-before-line-feed-dehyphenated",
    "normalize_quote_text:break-no-break-space-after-line-feed",
    "normalize_quote_text:break-no-break-space-after-line-feed-dehyphenated",
    "normalize_quote_text:break-ideographic-space-after-hyphen",
    "normalize_quote_text:break-ideographic-space-after-hyphen-dehyphenated",
    "normalize_quote_text:break-zero-width-space-after-hyphen",
    "normalize_quote_text:break-zero-width-space-after-hyphen-dehyphenated",
    "normalize_quote_text:break-zero-width-space-after-break",
    "normalize_quote_text:break-zero-width-space-after-break-dehyphenated",
    "normalize_quote_text:break-hyphen-then-comma",
    "normalize_quote_text:break-hyphen-then-comma-dehyphenated",
    "normalize_quote_text:break-with-quote-and-case",
    "normalize_quote_text:break-with-quote-and-case-dehyphenated",
    "normalize_quote_text:break-en-dash-break",
    "normalize_quote_text:break-en-dash-break-dehyphenated",
    "normalize_quote_text:break-em-dash-break",
    "normalize_quote_text:break-em-dash-break-dehyphenated",
    "normalize_quote_text:break-hyphen-char-break",
    "normalize_quote_text:break-hyphen-char-break-dehyphenated",
    "normalize_quote_text:break-minus-break",
    "normalize_quote_text:break-minus-break-dehyphenated",
    "normalize_quote_text:break-three-lines",
    "normalize_quote_text:break-three-lines-dehyphenated",
    "normalize_quote_text:break-break-with-trailing-space-at-end",
    "normalize_quote_text:break-break-with-trailing-space-at-end-dehyphenated",
    "normalize_quote_text:break-break-in-sentence",
    "normalize_quote_text:break-break-in-sentence-dehyphenated",
    "normalize_quote_text:break-break-next-to-soft-hyphen",
    "normalize_quote_text:break-break-next-to-soft-hyphen-dehyphenated",
    "normalize_quote_text:break-break-then-hyphen",
    "normalize_quote_text:break-break-then-hyphen-dehyphenated",
    "normalize_quote_text:break-break-between-hyphens",
    "normalize_quote_text:break-break-between-hyphens-dehyphenated",
    "normalize_quote_text:break-hyphen-run-before-break",
    "normalize_quote_text:break-hyphen-run-before-break-dehyphenated",
    "normalize_quote_text:break-blanks-only-after-hyphen-then-text",
    "normalize_quote_text:break-blanks-only-after-hyphen-then-text-dehyphenated",
    "normalize_quote_text:text-lone-high-surrogate",
    "normalize_quote_text:text-lone-high-surrogate-dehyphenated",
    "normalize_quote_text:text-lone-low-surrogate",
    "normalize_quote_text:text-lone-low-surrogate-dehyphenated",
    "normalize_quote_text:text-surrogate-inside-word",
    "normalize_quote_text:text-surrogate-inside-word-dehyphenated",
    "normalize_quote_text:text-low-then-high-surrogate",
    "normalize_quote_text:text-low-then-high-surrogate-dehyphenated",
    "normalize_quote_text:text-two-surrogates-that-do-not-join",
    "normalize_quote_text:text-two-surrogates-that-do-not-join-dehyphenated",
    "normalize_quote_text:text-surrogate-before-hyphen-break",
    "normalize_quote_text:text-surrogate-before-hyphen-break-dehyphenated",
    "normalize_quote_text:text-surrogate-and-case",
    "normalize_quote_text:text-surrogate-and-case-dehyphenated",
    "normalize_quote_text:text-astral-emoji",
    "normalize_quote_text:text-astral-emoji-dehyphenated",
    "normalize_quote_text:text-astral-letters-and-case",
    "normalize_quote_text:text-astral-letters-and-case-dehyphenated",
    "normalize_quote_text:text-highest-code-point",
    "normalize_quote_text:text-highest-code-point-dehyphenated",
    "normalize_quote_text:text-noncharacter",
    "normalize_quote_text:text-noncharacter-dehyphenated",
    "normalize_quote_text:text-private-use",
    "normalize_quote_text:text-private-use-dehyphenated",
    "normalize_quote_text:text-emoji-with-joiner",
    "normalize_quote_text:text-emoji-with-joiner-dehyphenated",
    "normalize_quote_text:text-emoji-with-selector",
    "normalize_quote_text:text-emoji-with-selector-dehyphenated",
    "normalize_quote_text:long-letters",
    "normalize_quote_text:long-letters-dehyphenated",
    "normalize_quote_text:long-spaced-words",
    "normalize_quote_text:long-spaced-words-dehyphenated",
    "normalize_quote_text:long-only-white-space",
    "normalize_quote_text:long-only-white-space-dehyphenated",
    "normalize_quote_text:long-line-break-hyphens",
    "normalize_quote_text:long-line-break-hyphens-dehyphenated",
    "normalize_quote_text:long-hyphen-followed-by-a-blank-run",
    "normalize_quote_text:long-hyphen-followed-by-a-blank-run-dehyphenated",
    "normalize_quote_text:long-hyphen-run-then-break",
    "normalize_quote_text:long-hyphen-run-then-break-dehyphenated",
    "normalize_quote_text:long-ligatures-expand",
    "normalize_quote_text:long-ligatures-expand-dehyphenated",
    "normalize_quote_text:long-case-expands",
    "normalize_quote_text:long-case-expands-dehyphenated",
    "normalize_quote_text:long-soft-hyphens",
    "normalize_quote_text:long-soft-hyphens-dehyphenated",
    "normalize_quote_text:long-single-line",
    "normalize_quote_text:flag-true-with-break",
    "normalize_quote_text:flag-true-without-break",
    "normalize_quote_text:flag-false-with-break",
    "normalize_quote_text:flag-false-without-break",
    "normalize_quote_text:flag-one-with-break",
    "normalize_quote_text:flag-one-without-break",
    "normalize_quote_text:flag-zero-with-break",
    "normalize_quote_text:flag-zero-without-break",
    "normalize_quote_text:flag-none-with-break",
    "normalize_quote_text:flag-none-without-break",
    "normalize_quote_text:flag-empty-text-with-break",
    "normalize_quote_text:flag-empty-text-without-break",
    "normalize_quote_text:flag-text-with-break",
    "normalize_quote_text:flag-text-without-break",
    "normalize_quote_text:flag-empty-list-with-break",
    "normalize_quote_text:flag-empty-list-without-break",
    "normalize_quote_text:flag-list-with-break",
    "normalize_quote_text:flag-list-without-break",
    "normalize_quote_text:not-text-none",
    "normalize_quote_text:not-text-none-dehyphenated",
    "normalize_quote_text:not-text-int",
    "normalize_quote_text:not-text-int-dehyphenated",
    "normalize_quote_text:not-text-bytes",
    "normalize_quote_text:not-text-bytes-dehyphenated",
    "normalize_quote_text:not-text-list",
    "normalize_quote_text:not-text-list-dehyphenated",
    "normalize_quote_text:not-text-tuple",
    "normalize_quote_text:not-text-tuple-dehyphenated",
    "normalize_quote_text:not-text-float",
    "normalize_quote_text:not-text-float-dehyphenated",
    "normalize_quote_text:not-text-bool",
    "normalize_quote_text:not-text-bool-dehyphenated",
    "normalize_quote_text:not-text-dict",
    "normalize_quote_text:not-text-dict-dehyphenated",
    "quote_match:exact-once",
    "quote_match:exact-whole-text",
    "quote_match:exact-twice",
    "quote_match:exact-three-times",
    "quote_match:exact-overlapping-counts-once-per-start",
    "quote_match:exact-overlap-odd",
    "quote_match:exact-at-the-start",
    "quote_match:exact-at-the-end",
    "quote_match:exact-inside-a-word",
    "quote_match:exact-single-character",
    "quote_match:exact-with-line-break",
    "quote_match:exact-with-crlf",
    "quote_match:exact-with-tab",
    "quote_match:exact-non-ascii",
    "quote_match:exact-curly-quote-kept",
    "quote_match:exact-ligature-kept",
    "quote_match:exact-with-hyphen-break-kept",
    "quote_match:exact-uppercase-kept",
    "quote_match:exact-with-surrogate",
    "quote_match:exact-astral",
    "quote_match:exact-decomposed-kept",
    "quote_match:exact-nbsp-kept",
    "quote_match:exact-trailing-space",
    "quote_match:exact-only-white-space-quote",
    "quote_match:exact-line-break-quote",
    "quote_match:exact-quote-is-the-text-with-a-break",
    "quote_match:exact-empty-quote",
    "quote_match:exact-empty-quote-in-empty-text",
    "quote_match:exact-empty-quote-one-character",
    "quote_match:exact-empty-quote-in-text-with-ligature",
    "quote_match:none-quote-longer-than-text",
    "quote_match:none-empty-text",
    "quote_match:none-empty-text-white-space-quote",
    "quote_match:none-white-space-quote-and-no-space-in-text",
    "quote_match:none-line-feed-quote-and-none-in-text",
    "quote_match:none-no-break-space-quote-vs-text-without",
    "quote_match:none-zero-width-quote",
    "quote_match:none-quote-normalizes-to-nothing",
    "quote_match:none-quote-normalizes-to-nothing-in-empty-text",
    "quote_match:normalized-case",
    "quote_match:normalized-case-reverse",
    "quote_match:normalized-sharp-s-folds",
    "quote_match:normalized-sharp-s-text-side",
    "quote_match:normalized-final-sigma",
    "quote_match:normalized-spaces-collapse",
    "quote_match:normalized-spaces-in-the-quote",
    "quote_match:normalized-lf-in-text",
    "quote_match:normalized-crlf-in-text",
    "quote_match:normalized-cr-in-text",
    "quote_match:normalized-crlf-in-quote",
    "quote_match:normalized-tab",
    "quote_match:normalized-nbsp",
    "quote_match:normalized-nbsp-in-quote",
    "quote_match:normalized-narrow-nbsp",
    "quote_match:normalized-ideographic-space",
    "quote_match:normalized-line-separator",
    "quote_match:normalized-paragraph-separator",
    "quote_match:normalized-next-line",
    "quote_match:normalized-form-feed",
    "quote_match:normalized-surrounding-space-in-quote",
    "quote_match:normalized-surrounding-space-in-quote-in-text",
    "quote_match:normalized-curly-single-in-text",
    "quote_match:normalized-curly-single-in-quote",
    "quote_match:normalized-left-single",
    "quote_match:normalized-low-single",
    "quote_match:normalized-curly-double",
    "quote_match:normalized-low-double",
    "quote_match:normalized-curly-double-in-quote",
    "quote_match:normalized-en-dash",
    "quote_match:normalized-em-dash",
    "quote_match:normalized-hyphen-char",
    "quote_match:normalized-non-breaking-hyphen",
    "quote_match:normalized-figure-dash",
    "quote_match:normalized-dash-in-quote",
    "quote_match:normalized-fullwidth-hyphen",
    "quote_match:normalized-soft-hyphen",
    "quote_match:normalized-soft-hyphen-in-quote",
    "quote_match:normalized-ligature-fi",
    "quote_match:normalized-ligature-in-quote",
    "quote_match:normalized-ligature-ffl",
    "quote_match:normalized-fullwidth",
    "quote_match:normalized-superscript",
    "quote_match:normalized-roman-numeral",
    "quote_match:normalized-circled-digit",
    "quote_match:normalized-trade-mark",
    "quote_match:normalized-ellipsis-in-text",
    "quote_match:normalized-ellipsis-in-quote",
    "quote_match:normalized-composed-for-decomposed",
    "quote_match:normalized-decomposed-for-composed",
    "quote_match:normalized-hangul-jamo",
    "quote_match:normalized-reordered-marks",
    "quote_match:normalized-kelvin",
    "quote_match:normalized-everything-at-once",
    "quote_match:normalized-twice",
    "quote_match:normalized-three-times",
    "quote_match:normalized-overlapping-counts-once-per-start",
    "quote_match:normalized-inside-a-word",
    "quote_match:normalized-multiple-lines",
    "quote_match:normalized-count-after-collapse",
    "quote_match:normalized-hyphen-break-kept-in-both",
    "quote_match:exact-when-both-carry-the-same-break",
    "quote_match:normalized-hyphen-break-in-quote-only-spaces",
    "quote_match:normalized-hyphen-with-blanks-in-text",
    "quote_match:normalized-hyphen-break-wins-over-dehyphenated",
    "quote_match:normalized-count-is-the-retained-reading-only",
    "quote_match:normalized-astral-case",
    "quote_match:normalized-surrogate-and-case",
    "quote_match:normalized-long-text",
    "quote_match:normalized-long-count",
    "quote_match:dehyphenated-break-in-text",
    "quote_match:dehyphenated-break-in-text-with-blanks",
    "quote_match:dehyphenated-two-breaks",
    "quote_match:dehyphenated-break-in-quote",
    "quote_match:dehyphenated-break-in-quote-with-blanks",
    "quote_match:dehyphenated-twice",
    "quote_match:dehyphenated-case",
    "quote_match:dehyphenated-with-surrounding-words",
    "quote_match:dehyphenated-en-dash-break",
    "quote_match:dehyphenated-em-dash-break",
    "quote_match:dehyphenated-hyphen-char-break",
    "quote_match:dehyphenated-fullwidth-hyphen-break",
    "quote_match:dehyphenated-nbsp-around-break",
    "quote_match:dehyphenated-digits",
    "quote_match:dehyphenated-both-sides",
    "quote_match:dehyphenated-two-breaks-one-quote",
    "quote_match:dehyphenated-quote-spans-break",
    "quote_match:dehyphenated-hyphen-at-end-of-text",
    "quote_match:retained-hyphen-at-end-of-text",
    "quote_match:retained-reading-wins-though-dehyphenated-counts-more",
    "quote_match:dehyphenated-long-text",
    "quote_match:miss-one-letter",
    "quote_match:miss-extra-word",
    "quote_match:miss-reordered",
    "quote_match:miss-paraphrase",
    "quote_match:miss-accent-dropped",
    "quote_match:miss-accent-added",
    "quote_match:miss-wrong-accent",
    "quote_match:miss-hyphen-vs-space",
    "quote_match:miss-space-vs-hyphen",
    "quote_match:miss-hyphen-vs-nothing",
    "quote_match:miss-hyphen-break-vs-space",
    "quote_match:miss-hyphen-break-with-a-blank-line",
    "quote_match:miss-hyphen-break-with-crlf",
    "quote_match:miss-hyphen-break-with-cr",
    "quote_match:miss-hyphen-break-line-separator",
    "quote_match:miss-hyphen-break-zero-width-space",
    "quote_match:miss-hyphen-break-hyphen-after-line-feed",
    "quote_match:miss-hyphen-break-with-a-space-before-hyphen",
    "quote_match:miss-hyphen-break-double-hyphen",
    "quote_match:miss-minus-sign-vs-hyphen",
    "quote_match:miss-horizontal-bar-vs-hyphen",
    "quote_match:miss-em-dash-vs-two-hyphens",
    "quote_match:miss-backtick-vs-apostrophe",
    "quote_match:miss-acute-vs-apostrophe",
    "quote_match:miss-prime-vs-apostrophe",
    "quote_match:miss-angle-quote-vs-quote",
    "quote_match:miss-zero-width-space-inside",
    "quote_match:miss-zero-width-space-in-text",
    "quote_match:miss-word-joiner",
    "quote_match:miss-bom",
    "quote_match:miss-different-digit",
    "quote_match:miss-different-number-format",
    "quote_match:miss-trailing-punctuation",
    "quote_match:miss-case-and-letter",
    "quote_match:miss-sharp-s-lower-vs-ss-prefix",
    "quote_match:miss-turkish-dotless",
    "quote_match:normalized-dotted-capital-i-folds-to-i-and-a-mark",
    "quote_match:miss-lone-surrogate-absent",
    "quote_match:miss-surrogate-differs",
    "quote_match:miss-astral-differs",
    "quote_match:miss-long-text",
    "quote_match:miss-long-quote",
    "quote_match:miss-normalizes-to-nothing",
    "quote_match:miss-quote-only-hyphen-break",
    "quote_match:miss-normalized-quote-empty-white-space",
    "quote_match:miss-normalized-quote-empty-soft-hyphen",
    "quote_match:miss-normalized-quote-empty-nbsp",
    "quote_match:exact-count-large",
    "quote_match:normalized-count-large",
    "quote_match:exact-quote-by-keyword",
    "quote_match:text-list-counts-members",
    "quote_match:text-tuple-counts-members",
    "quote_match:text-bytes-and-quote-bytes",
    "quote_match:text-none",
    "quote_match:text-int",
    "quote_match:text-float",
    "quote_match:quote-none",
    "quote_match:quote-int",
    "quote_match:quote-bytes",
    "quote_match:quote-list",
    "quote_match:text-bytes-and-quote-str",
    "quote_match:text-bytes-and-quote-bytes-without-a-match",
    "quote_match:text-list-without-a-match",
    "page_anchor:first-page",
    "page_anchor:middle-page",
    "page_anchor:last-page-runs-to-the-end",
    "page_anchor:page-absent",
    "page_anchor:page-zero-absent",
    "page_anchor:label-of-a-missing-page-capital",
    "page_anchor:label-of-a-missing-page-upper",
    "page_anchor:label-of-a-missing-page-p-dot",
    "page_anchor:label-of-a-missing-page-p-dot-capital-tight",
    "page_anchor:label-of-a-missing-page-colon",
    "page_anchor:label-of-a-missing-page-hash",
    "page_anchor:label-of-a-missing-page-padded",
    "page_anchor:label-of-a-missing-page-leading-zero",
    "page_anchor:label-of-a-missing-page-tab",
    "page_anchor:label-of-an-ambiguous-page-capital",
    "page_anchor:label-of-an-ambiguous-page-p-dot",
    "page_anchor:label-of-an-ambiguous-page-upper-tight",
    "page_anchor:label-of-an-ambiguous-page-padded",
    "page_anchor:number-is-compared-as-text-not-as-a-prefix",
    "page_anchor:number-is-compared-as-text-not-as-a-prefix-ten",
    "page_anchor:leading-zeros-are-part-of-the-number",
    "page_anchor:leading-zeros-in-the-hint-only",
    "page_anchor:leading-zeros-in-the-marker-only",
    "page_anchor:only-marker-in-body",
    "page_anchor:marker-followed-by-nothing-but-a-line-feed",
    "page_anchor:empty-body",
    "page_anchor:body-without-markers",
    "page_anchor:two-markers-for-the-same-page-are-ambiguous",
    "page_anchor:three-markers-for-the-same-page-are-ambiguous",
    "page_anchor:ambiguous-page-among-others",
    "page_anchor:ambiguous-page-only-by-style",
    "page_anchor:ambiguity-does-not-depend-on-the-other-page",
    "page_anchor:section-ends-at-the-next-marker-whatever-its-number",
    "page_anchor:marker-numbers-out-of-order",
    "page_anchor:text-before-the-first-marker-is-not-a-page",
    "page_anchor:text-after-the-marker-on-blank-lines",
    "page_anchor:hint-lower",
    "page_anchor:hint-capital",
    "page_anchor:hint-upper",
    "page_anchor:hint-mixed",
    "page_anchor:hint-p-dot",
    "page_anchor:hint-p-dot-capital",
    "page_anchor:hint-p-dot-tight",
    "page_anchor:hint-page-tight",
    "page_anchor:hint-page-many-spaces",
    "page_anchor:hint-page-tab",
    "page_anchor:hint-page-colon",
    "page_anchor:hint-page-colon-tight",
    "page_anchor:hint-page-hash",
    "page_anchor:hint-page-hash-tight",
    "page_anchor:hint-page-hyphen",
    "page_anchor:hint-page-hyphen-spaced",
    "page_anchor:hint-page-space-then-hyphen",
    "page_anchor:hint-p-dot-colon",
    "page_anchor:hint-p-dot-hash",
    "page_anchor:hint-p-dot-hyphen",
    "page_anchor:hint-blanks-before-separator",
    "page_anchor:hint-padded",
    "page_anchor:hint-padded-with-line-feed",
    "page_anchor:hint-padded-with-tab",
    "page_anchor:hint-padded-with-nbsp",
    "page_anchor:hint-padded-with-ideographic-space",
    "page_anchor:hint-padded-with-crlf",
    "page_anchor:not-a-page-request-empty",
    "page_anchor:not-a-page-request-white-space",
    "page_anchor:not-a-page-request-word-only",
    "page_anchor:not-a-page-request-p-only",
    "page_anchor:not-a-page-request-p-without-dot",
    "page_anchor:not-a-page-request-pg",
    "page_anchor:not-a-page-request-pages",
    "page_anchor:not-a-page-request-page-and-word",
    "page_anchor:not-a-page-request-page-with-suffix",
    "page_anchor:not-a-page-request-page-with-decimal",
    "page_anchor:not-a-page-request-page-with-range",
    "page_anchor:not-a-page-request-page-with-trailing-text",
    "page_anchor:not-a-page-request-page-with-leading-text",
    "page_anchor:not-a-page-request-page-with-two-separators",
    "page_anchor:not-a-page-request-page-colon-hash",
    "page_anchor:not-a-page-request-page-line-feed",
    "page_anchor:not-a-page-request-page-cr",
    "page_anchor:not-a-page-request-page-nbsp",
    "page_anchor:not-a-page-request-page-plus",
    "page_anchor:not-a-page-request-page-fullwidth-p",
    "page_anchor:not-a-page-request-number-only",
    "page_anchor:not-a-page-request-heading",
    "page_anchor:not-a-page-request-title",
    "page_anchor:not-a-page-request-section-number",
    "page_anchor:not-a-page-request-roman",
    "page_anchor:not-a-page-request-page-underscore",
    "page_anchor:not-a-page-request-page-dot-after-page",
    "page_anchor:not-a-page-request-p-dot-dot",
    "page_anchor:not-a-page-request-page-comment",
    "page_anchor:not-a-page-request-leaves-a-bad-body-alone",
    "page_anchor:not-a-page-request-leaves-a-bad-body-alone-int",
    "page_anchor:arabic-indic-digit-matches-the-same-marker",
    "page_anchor:arabic-indic-digit-is-not-the-ascii-digit",
    "page_anchor:ascii-digit-is-not-the-arabic-indic-digit",
    "page_anchor:fullwidth-digit-marker",
    "page_anchor:mixed-digits-are-one-number",
    "page_anchor:long-number",
    "page_anchor:marker-plain",
    "page_anchor:marker-lower",
    "page_anchor:marker-upper",
    "page_anchor:marker-p-dot",
    "page_anchor:marker-p-dot-capital",
    "page_anchor:marker-p-dot-tight",
    "page_anchor:marker-page-tight",
    "page_anchor:marker-colon",
    "page_anchor:marker-colon-tight",
    "page_anchor:marker-hash",
    "page_anchor:marker-hyphen",
    "page_anchor:marker-tab",
    "page_anchor:marker-many-spaces",
    "page_anchor:marker-indented",
    "page_anchor:marker-indented-with-tab",
    "page_anchor:marker-trailing-blanks",
    "page_anchor:marker-trailing-tab",
    "page_anchor:marker-html-comment",
    "page_anchor:marker-html-comment-tight",
    "page_anchor:marker-html-comment-capital",
    "page_anchor:marker-html-comment-indented",
    "page_anchor:marker-html-comment-open-only",
    "page_anchor:marker-html-comment-close-only",
    "page_anchor:marker-html-comment-blanks",
    "page_anchor:marker-html-comment-tab-after-open",
    "page_anchor:marker-html-comment-space-before-close",
    "page_anchor:not-a-marker-in-a-sentence",
    "page_anchor:not-a-marker-with-trailing-text",
    "page_anchor:not-a-marker-with-leading-text",
    "page_anchor:not-a-marker-with-period",
    "page_anchor:not-a-marker-heading",
    "page_anchor:not-a-marker-list-item",
    "page_anchor:not-a-marker-quoted",
    "page_anchor:not-a-marker-two-numbers",
    "page_anchor:not-a-marker-no-number",
    "page_anchor:not-a-marker-pg",
    "page_anchor:not-a-marker-p-no-dot",
    "page_anchor:not-a-marker-decimal",
    "page_anchor:not-a-marker-range",
    "page_anchor:not-a-marker-letter-suffix",
    "page_anchor:not-a-marker-double-separator",
    "page_anchor:not-a-marker-negative",
    "page_anchor:not-a-marker-comment-with-text",
    "page_anchor:not-a-marker-comment-doubled-open",
    "page_anchor:not-a-marker-two-spaces-in-comment-close",
    "page_anchor:not-a-marker-code-fence",
    "page_anchor:not-a-marker-not-at-line-start",
    "page_anchor:not-a-marker-non-breaking-space-prefix",
    "page_anchor:not-a-marker-non-breaking-space-before-number",
    "page_anchor:not-a-marker-fullwidth-letters",
    "page_anchor:not-a-marker-crlf-terminated",
    "page_anchor:not-a-marker-form-feed-prefix",
    "page_anchor:crlf-body-has-no-markers",
    "page_anchor:crlf-body-with-an-lf-marker-among-them",
    "page_anchor:cr-only-body-has-no-markers",
    "page_anchor:line-separator-body-has-no-markers",
    "page_anchor:crlf-inside-a-page-is-kept",
    "page_anchor:tabs-and-non-ascii-inside-a-page",
    "page_anchor:lone-surrogate-inside-a-page",
    "page_anchor:marker-on-the-last-line-without-a-line-feed",
    "page_anchor:marker-at-the-very-start-and-end",
    "page_anchor:adjacent-markers-leave-a-page-with-only-a-line-feed",
    "page_anchor:html-comment-marker-ends-the-previous-page",
    "page_anchor:p-dot-marker-ends-the-previous-page",
    "page_anchor:heading-between-pages-stays-in-the-page",
    "page_anchor:unrelated-marker-like-line-does-not-end-the-page",
    "page_anchor:many-pages",
    "page_anchor:many-pages-last",
    "page_anchor:many-pages-absent",
    "page_anchor:long-body-before-the-marker",
    "page_anchor:keyword-arguments",
    "page_anchor:marker-in-the-hint-is-not-a-request",
    "page_anchor:hint-bytes",
    "page_anchor:body-none",
    "page_anchor:body-int",
    "page_anchor:body-list",
    "page_anchor:body-bytes",
    "section_anchor:matches-top-level-with-children",
    "section_anchor:matches-child-with-grandchild",
    "section_anchor:matches-leaf",
    "section_anchor:matches-second-child",
    "section_anchor:matches-second-top-level-is-ambiguous-with-a-child",
    "section_anchor:matches-last-child-runs-to-the-end",
    "section_anchor:hint-normalization-upper",
    "section_anchor:hint-normalization-lower",
    "section_anchor:hint-normalization-padded",
    "section_anchor:hint-normalization-padded-with-line-feed",
    "section_anchor:hint-normalization-fullwidth",
    "section_anchor:hint-normalization-inner-spaces-collapse",
    "section_anchor:hint-normalization-inner-line-feed",
    "section_anchor:hint-normalization-nbsp",
    "section_anchor:hint-normalization-ideographic-space",
    "section_anchor:hint-normalization-line-separator",
    "section_anchor:hint-normalization-crlf",
    "section_anchor:label-is-the-heading-text-not-the-hint",
    "section_anchor:hint-inside-the-heading-text",
    "section_anchor:hint-inside-the-heading-text-unique-word",
    "section_anchor:heading-text-inside-the-hint",
    "section_anchor:heading-text-inside-a-longer-hint-with-case",
    "section_anchor:equal-heading-and-hint",
    "section_anchor:hint-is-a-substring-of-two-headings-ambiguous",
    "section_anchor:hint-is-a-substring-of-two-headings-and-one-equal",
    "section_anchor:hint-contains-two-headings-ambiguous",
    "section_anchor:hint-contains-one-heading-and-equals-another",
    "section_anchor:same-heading-twice-ambiguous",
    "section_anchor:same-heading-at-two-levels-ambiguous",
    "section_anchor:headings-that-differ-only-by-case-are-ambiguous",
    "section_anchor:headings-that-differ-only-by-spacing-are-ambiguous",
    "section_anchor:no-heading-matches",
    "section_anchor:no-heading-matches-body-has-none",
    "section_anchor:no-heading-matches-empty-body",
    "section_anchor:empty-hint-matches-nothing",
    "section_anchor:white-space-hint-matches-nothing",
    "section_anchor:hint-that-normalizes-to-nothing-matches-nothing",
    "section_anchor:not-found-label-is-the-raw-hint",
    "section_anchor:ambiguous-label-is-the-raw-hint",
    "section_anchor:hint-is-not-matched-by-the-body-text",
    "section_anchor:hint-is-not-matched-by-a-line-that-is-not-a-heading",
    "section_anchor:heading-one-hash",
    "section_anchor:heading-two-hashes",
    "section_anchor:heading-three-hashes",
    "section_anchor:heading-four-hashes",
    "section_anchor:heading-five-hashes",
    "section_anchor:heading-six-hashes",
    "section_anchor:heading-tab-after-hashes",
    "section_anchor:heading-many-blanks-after-hashes",
    "section_anchor:heading-trailing-blanks",
    "section_anchor:heading-trailing-tab",
    "section_anchor:heading-closing-hashes-are-part-of-the-text",
    "section_anchor:heading-closing-hashes-spaced",
    "section_anchor:heading-inner-spaces",
    "section_anchor:heading-markup-in-the-text",
    "section_anchor:heading-link-in-the-text",
    "section_anchor:heading-non-ascii-text",
    "section_anchor:heading-cjk-text",
    "section_anchor:heading-text-with-hash",
    "section_anchor:heading-text-with-tab",
    "section_anchor:heading-crlf-terminated",
    "section_anchor:heading-crlf-terminated-with-trailing-blank",
    "section_anchor:heading-nbsp-in-the-text",
    "section_anchor:heading-curly-quote-in-the-text",
    "section_anchor:heading-dash-in-the-text",
    "section_anchor:heading-ligature-in-the-text",
    "section_anchor:not-a-heading-seven-hashes",
    "section_anchor:not-a-heading-no-space",
    "section_anchor:not-a-heading-indented",
    "section_anchor:not-a-heading-tab-indented",
    "section_anchor:not-a-heading-indented-by-nbsp",
    "section_anchor:not-a-heading-hash-only",
    "section_anchor:not-a-heading-hash-and-blank-only",
    "section_anchor:not-a-heading-hash-and-one-blank-then-nothing",
    "section_anchor:not-a-heading-setext-underline",
    "section_anchor:not-a-heading-in-a-quote",
    "section_anchor:not-a-heading-in-a-list",
    "section_anchor:not-a-heading-html-heading",
    "section_anchor:not-a-heading-hash-in-the-middle",
    "section_anchor:not-a-heading-escaped",
    "section_anchor:not-a-heading-fullwidth-hash",
    "section_anchor:not-a-heading-hash-then-nbsp",
    "section_anchor:not-a-heading-hash-then-ideographic-space",
    "section_anchor:heading-with-two-blanks-then-nothing-matches-every-hint",
    "section_anchor:heading-inside-a-code-fence-is-still-a-heading",
    "section_anchor:heading-with-only-a-carriage-return-matches-every-hint",
    "section_anchor:heading-with-only-a-no-break-space-matches-every-hint",
    "section_anchor:heading-with-only-a-zero-width-space-does-not-match-every-hint",
    "section_anchor:heading-with-only-a-soft-hyphen-matches-every-hint",
    "section_anchor:blank-heading-and-a-real-one-are-ambiguous",
    "section_anchor:blank-heading-and-no-real-one-gives-the-blank-section",
    "section_anchor:empty-hint-is-not-matched-by-a-blank-heading",
    "section_anchor:extent-keeps-deeper-headings",
    "section_anchor:extent-ends-at-a-same-level-heading",
    "section_anchor:extent-ends-at-a-higher-level-heading",
    "section_anchor:extent-skips-a-deeper-heading-then-ends-at-a-same-level-one",
    "section_anchor:extent-of-a-deeper-heading-ends-at-a-shallower-one",
    "section_anchor:extent-of-the-last-heading-runs-to-the-end",
    "section_anchor:extent-of-a-heading-with-no-body",
    "section_anchor:extent-of-the-only-heading",
    "section_anchor:extent-of-the-only-heading-no-line-feed",
    "section_anchor:extent-excludes-text-before-the-heading",
    "section_anchor:extent-level-six-then-level-six",
    "section_anchor:extent-level-one-keeps-level-six",
    "section_anchor:extent-level-six-ends-at-level-one",
    "section_anchor:extent-ignores-earlier-headings",
    "section_anchor:extent-keeps-crlf-lines",
    "section_anchor:extent-crlf-heading-label-is-stripped",
    "section_anchor:extent-with-lone-surrogate",
    "section_anchor:extent-with-non-ascii",
    "section_anchor:label-is-the-stripped-heading-text",
    "section_anchor:label-keeps-inner-spaces-and-case",
    "section_anchor:hint-with-ligature-and-heading-without",
    "section_anchor:hint-with-curly-quote-and-heading-with-ascii",
    "section_anchor:hint-with-en-dash-and-heading-with-hyphen",
    "section_anchor:hint-decomposed-and-heading-composed",
    "section_anchor:hint-sharp-s-and-heading-ss",
    "section_anchor:hint-with-ellipsis-and-heading-with-periods",
    "section_anchor:hint-with-soft-hyphen",
    "section_anchor:heading-accent-differs-from-hint",
    "section_anchor:heading-with-a-line-break-hyphen-is-not-dehyphenated",
    "section_anchor:hint-with-a-line-break-hyphen-keeps-the-hyphen",
    "section_anchor:hint-is-a-lone-surrogate",
    "section_anchor:hint-is-astral",
    "section_anchor:many-headings",
    "section_anchor:many-headings-last",
    "section_anchor:many-headings-prefix-is-ambiguous",
    "section_anchor:many-headings-hint-is-in-none",
    "section_anchor:long-section",
    "section_anchor:keyword-arguments",
    "section_anchor:hint-none",
    "section_anchor:hint-int",
    "section_anchor:hint-bytes",
    "section_anchor:body-none",
    "section_anchor:body-int",
    "section_anchor:body-list",
    "section_anchor:body-bytes",
    "section_anchor:body-none-with-an-empty-hint",
    "resolve_anchor:no-hint-none",
    "resolve_anchor:no-hint-empty",
    "resolve_anchor:no-hint-zero",
    "resolve_anchor:no-hint-empty-list",
    "resolve_anchor:no-hint-false",
    "resolve_anchor:no-hint-returns-a-body-that-is-not-text",
    "resolve_anchor:no-hint-returns-the-body-unchanged",
    "resolve_anchor:no-hint-keyword-arguments",
    "resolve_anchor:blank-hint-is-a-hint",
    "resolve_anchor:blank-hint-with-line-feed-is-a-hint",
    "resolve_anchor:invisible-hint-is-a-hint",
    "resolve_anchor:title-hint-title",
    "resolve_anchor:title-hint-capital",
    "resolve_anchor:title-hint-upper",
    "resolve_anchor:title-hint-normalized-title",
    "resolve_anchor:title-hint-normalized-title-capital",
    "resolve_anchor:title-hint-document-title",
    "resolve_anchor:title-hint-document-title-upper",
    "resolve_anchor:title-hint-padded",
    "resolve_anchor:title-hint-inner-spaces",
    "resolve_anchor:title-hint-inner-tab",
    "resolve_anchor:title-hint-inner-line-feed",
    "resolve_anchor:title-hint-nbsp-inside",
    "resolve_anchor:title-hint-fullwidth",
    "resolve_anchor:title-hint-padded-with-nbsp",
    "resolve_anchor:not-a-title-hint-plural",
    "resolve_anchor:not-a-title-hint-with-colon",
    "resolve_anchor:not-a-title-hint-page-title",
    "resolve_anchor:not-a-title-hint-the-title",
    "resolve_anchor:not-a-title-hint-document",
    "resolve_anchor:not-a-title-hint-normalized",
    "resolve_anchor:not-a-title-hint-title-document",
    "resolve_anchor:not-a-title-hint-title-hyphen",
    "resolve_anchor:not-a-title-hint-two-words-with-hyphen",
    "resolve_anchor:not-a-title-hint-title-split-by-a-line-break-hyphen",
    "resolve_anchor:not-a-title-hint-document-title-split-by-a-line-break-hyphen",
    "resolve_anchor:not-a-title-hint-title-with-a-hyphen-and-a-blank-line",
    "resolve_anchor:title-found-padded-title-is-returned-as-it-is",
    "resolve_anchor:title-found-title-with-line-break",
    "resolve_anchor:title-found-title-non-ascii",
    "resolve_anchor:title-found-title-with-surrogate",
    "resolve_anchor:title-found-extra-fields-are-ignored",
    "resolve_anchor:title-found-title-single-character",
    "resolve_anchor:title-found-title-only-markup",
    "resolve_anchor:title-found-title-only-a-zero-width-space-is-not-blank",
    "resolve_anchor:title-not-found-missing",
    "resolve_anchor:title-not-found-none",
    "resolve_anchor:title-not-found-empty",
    "resolve_anchor:title-not-found-blank",
    "resolve_anchor:title-not-found-only-line-feed",
    "resolve_anchor:title-not-found-only-no-break-space",
    "resolve_anchor:title-not-found-only-ideographic-space",
    "resolve_anchor:title-not-found-int",
    "resolve_anchor:title-not-found-float",
    "resolve_anchor:title-not-found-bool",
    "resolve_anchor:title-not-found-bytes",
    "resolve_anchor:title-not-found-list",
    "resolve_anchor:title-not-found-dict",
    "resolve_anchor:title-not-found-other-key-case",
    "resolve_anchor:title-not-found-other-key-name",
    "resolve_anchor:title-hint-wins-over-a-heading-of-that-name",
    "resolve_anchor:title-hint-needs-no-body",
    "resolve_anchor:title-hint-not-found-needs-no-body",
    "resolve_anchor:title-hint-keyword-arguments",
    "resolve_anchor:page-hint-found",
    "resolve_anchor:page-hint-found-p-dot",
    "resolve_anchor:page-hint-found-capital",
    "resolve_anchor:page-hint-not-found",
    "resolve_anchor:page-hint-not-found-is-not-retried-as-a-section",
    "resolve_anchor:page-hint-ambiguous",
    "resolve_anchor:page-hint-ambiguous-is-not-retried-as-a-section",
    "resolve_anchor:page-hint-padded",
    "resolve_anchor:page-hint-needs-no-front-matter",
    "resolve_anchor:page-hint-in-a-body-without-markers",
    "resolve_anchor:page-hint-keyword-arguments",
    "resolve_anchor:section-hint-found",
    "resolve_anchor:section-hint-child",
    "resolve_anchor:section-hint-found-by-containment",
    "resolve_anchor:section-hint-not-found",
    "resolve_anchor:section-hint-ambiguous",
    "resolve_anchor:section-hint-needs-no-front-matter",
    "resolve_anchor:section-hint-page-lookalike-is-a-section",
    "resolve_anchor:section-hint-p-without-dot-is-a-section",
    "resolve_anchor:section-hint-page-with-text-is-a-section",
    "resolve_anchor:section-hint-blank-body",
    "resolve_anchor:section-hint-title-word-inside-a-longer-hint",
    "resolve_anchor:section-hint-keyword-arguments",
    "resolve_anchor:section-hint-with-unicode-normalization",
    "resolve_anchor:section-hint-with-curly-quote",
    "resolve_anchor:section-hint-with-lone-surrogate",
    "resolve_anchor:hint-not-text-int",
    "resolve_anchor:hint-not-text-float",
    "resolve_anchor:hint-not-text-bytes",
    "resolve_anchor:hint-not-text-list",
    "resolve_anchor:hint-not-text-true",
    "resolve_anchor:hint-not-text-dict",
    "resolve_anchor:title-hint-front-matter-none",
    "resolve_anchor:title-hint-front-matter-list",
    "resolve_anchor:title-hint-front-matter-text",
    "resolve_anchor:title-hint-front-matter-int",
    "resolve_anchor:page-hint-body-none",
    "resolve_anchor:section-hint-body-none",
    "resolve_anchor:section-hint-body-int",
    "resolve_anchor:blank-hint-body-none",
):
    CASES.retire(vector_id, MOVED)
# location_hint.strip() occurs once in _core_quotes, so these guards lost the occurrence number they needed here.
for vector_id in (
    "page_anchor:hint-none",
    "page_anchor:hint-int",
    "page_anchor:hint-list",
):
    CASES.retire(vector_id, MOVED + '; guards were [["location_hint.strip()", 1]]')
