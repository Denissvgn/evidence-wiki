"""Conformance cases for ``_record_artifacts``: inputs and the intended outcome of each.

The stem bounds, names and binds the original bytes of an evidence record. Its pure
part is covered completely: the safe-path check, the digest and size binding of a file,
the identity of a closure of files, the strict reading of a JSON document, the limits on a
set of files (count, depth, entries, name collisions, byte types) and the check of a record's
declared members against its files. The two functions that read a directory tree through
descriptors (``observe_artifacts`` and ``capture_artifacts``) check their directory name
before the first read and are covered up to that point; every statement from the read on is
declared unreached as effectful. Digests and sizes that an input needs are computed here
from literal bytes with the standard library. A file larger than 16 MiB, or a set of files
over 64 MiB, is not covered: a vector holds bytes as hex text and could not hold one.
"""

import hashlib

from tests._conformance_cases import Cases

CASES = Cases("_record_artifacts")
INVALID = "stem.EvidenceInvalid"
BOUND = "artifact_bound_exceeded"
COLLISION = "artifact_path_collision"
UNSAFE = "unsafe_artifact_path"

for _name in ("MAX_FILES", "MAX_ENTRIES", "MAX_BYTES", "MAX_FILE_BYTES", "MAX_DEPTH"):
    CASES.constant(_name)


def refuse(target, slug, reason, guard, *, args=(), **options):
    CASES.refusal(target, slug, args=list(args), raises=INVALID, message=reason, guard=guard, **options)


def sha(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()

# ----------------------------------------------------------------------------- artifact_path
PORTABLE = "portable_path(value)"
for slug, text in (("one-part", "a"), ("two-parts", "a/b"), ("dots-inside-a-part", "a.b/c..d/e.tar.gz"), ("hyphen-underscore-and-digits", "-a_b-0/_1"),
                   ("spaces-inside-a-part", "a b/c d"), ("non-ascii", "é/日本"), ("astral-character", "\U0001f600/a"),
                   ("lone-surrogate-is-not-looked-at", "a\ud800"), ("line-separator-is-not-a-control-character", "a b"),
                   ("no-break-space-inside-and-at-the-end", "a b/c "), ("next-line-character", "a\x85b"), ("trailing-parenthesis-and-brackets", "a(1)/[b]/{c}"),
                   ("at-and-plus-and-equals", "a@b+c=d"), ("hash-and-percent", "a#b%c"), ("comma-and-semicolon", "a,b;c"), ("single-quote-and-backtick", "a'b`c"),
                   ("tilde-caret-and-ampersand", "~a^b&c"), ("part-called-conx", "conx/com0/com10/lpt0/prn1/aux1/nul0/con_"), ("part-containing-a-device-name", "xcon/nulx/aux-1"),
                   ("full-width-device-name", "ｃｏｎ"), ("single-character", "x"),
                   ("longest-path-in-one-part", "a" * 4096), ("longest-path-in-parts", "/".join(["ab"] * 1365) + "/a"), ("leading-space-is-fine", " a")):
    CASES.value("artifact_path", slug, args=[text])
for slug, value in (("none", None), ("int", 1), ("bytes", b"a"), ("list", ["a"]), ("tuple", ("a",)), ("true", True), ("float", 1.5), ("dict", {"a": 1})):
    refuse("artifact_path", f"not-text-{slug}", UNSAFE, PORTABLE, args=[value])
for slug, text in (("empty", ""), ("over-the-length-limit", "a" * 4097), ("over-the-length-limit-in-parts", "/".join(["ab"] * 1365) + "/ab"),
                   ("leading-slash", "/a"), ("trailing-slash", "a/"), ("double-slash", "a//b"), ("only-a-slash", "/"), ("hidden-part", ".a"), ("hidden-second-part", "a/.b"),
                   ("single-dot", "."), ("parent", ".."), ("parent-inside", "a/../b"), ("dot-inside-a-path", "a/./b"), ("trailing-dot", "a."), ("trailing-dot-inside", "a./b"),
                   ("trailing-space", "a "), ("trailing-space-inside", "a /b"), ("only-a-space", " "), ("leading-and-trailing-space", " a "),
                   ("backslash", "a\\b"), ("colon", "a:b"), ("less-than", "a<b"), ("greater-than", "a>b"), ("double-quote", 'a"b'), ("pipe", "a|b"), ("question-mark", "a?b"),
                   ("asterisk", "a*b"), ("nul-character", "a\x00b"), ("unit-separator", "a\x1fb"), ("tab", "a\tb"), ("line-feed", "a\nb"), ("carriage-return", "a\rb"),
                   ("delete-character", "a\x7fb"), ("trailing-newline", "a\n"), ("trailing-tab", "a\t"), ("escape-character", "\x1b"),
                   ("con", "con"), ("con-uppercase", "CON"), ("con-mixed-case", "Con"), ("con-with-an-extension", "con.txt"), ("con-with-two-extensions", "con.tar.gz"),
                   ("prn", "prn"), ("aux", "aux"), ("nul", "nul"), ("com1", "com1"), ("com9", "COM9"), ("lpt1", "lpt1"), ("lpt9", "LPT9"),
                   ("device-name-in-a-later-part", "a/nul/b"), ("device-name-in-the-last-part", "a/b/lpt5.log"), ("device-name-with-an-empty-extension", "con."),
                   ("device-name-with-a-dotted-extension", "aux..x")):
    guard = PORTABLE
    refuse("artifact_path", f"unsafe-{slug}", UNSAFE, guard, args=[text])

# ----------------------------------------------------------------------------- file_binding
for slug, data in (("empty", b""), ("one-byte", b"a"), ("text", b"abc"), ("zero-byte", b"\x00"), ("every-byte-value", bytes(range(256))), ("utf-8-text", "é\U0001f600".encode()),
                   ("one-block-less-a-byte", b"a" * 63), ("one-block", b"a" * 64), ("one-block-and-a-byte", b"a" * 65), ("line-ends", b"a\r\nb\rc\n"),
                   ("bytearray", bytearray(b"abc")), ("empty-bytearray", bytearray())):
    CASES.value("file_binding", slug, args=[data])
for slug, value, message in (("text", "abc", "Strings must be encoded before hashing"), ("empty-text", "", "Strings must be encoded before hashing"),
                             ("none", None, "object supporting the buffer API required"), ("int", 5, "object supporting the buffer API required"),
                             ("list-of-ints", [97], "object supporting the buffer API required"), ("tuple", (1,), "object supporting the buffer API required")):
    CASES.refusal("file_binding", f"not-bytes-{slug}", args=[value], raises="builtins.TypeError", message=message, guard="hashlib.sha256(data)")

# ----------------------------------------------------------------------------- closure_identity
CASES.value("closure_identity", "no-files", args=[{}])
CASES.value("closure_identity", "one-empty-file", args=[{"a": b""}])
CASES.value("closure_identity", "one-file", args=[{"a": b"x"}])
CASES.value("closure_identity", "same-bytes-another-path", args=[{"b": b"x"}])
CASES.value("closure_identity", "same-path-other-bytes", args=[{"a": b"y"}])
CASES.value("closure_identity", "two-files", args=[{"a": b"1", "b": b"2"}])
CASES.value("closure_identity", "two-files-in-the-other-order", args=[{"b": b"2", "a": b"1"}])
CASES.value("closure_identity", "files-swapped-between-paths", args=[{"a": b"2", "b": b"1"}])
CASES.value("closure_identity", "paths-sort-by-code-point", args=[{"b": b"1", "a": b"2", "B": b"3", "_": b"4", "é": b"5", "\U0001f600": b"6"}])
CASES.value("closure_identity", "nested-paths", args=[{"a/b": b"1", "a": b"2", "a.b": b"3", "a-b": b"4"}])
CASES.value("closure_identity", "non-ascii-paths", args=[{"é": b"1", "日本": b"2"}])
CASES.value("closure_identity", "lone-surrogate-high-in-bytes-is-not-text", args=[{"a": b"\xed\xa0\x80"}])
CASES.value("closure_identity", "every-byte-value", args=[{"a": bytes(range(256))}])
CASES.value("closure_identity", "bytearray-data", args=[{"a": bytearray(b"x")}])
CASES.value("closure_identity", "single-integer-path", args=[{1: b"x"}])
CASES.value("closure_identity", "single-none-path", args=[{None: b"x"}])
CASES.refusal("closure_identity", "single-bytes-path", args=[{b"a": b"x"}], raises="builtins.TypeError",
              message="keys must be str, int, float, bool or None, not bytes",
              guard='content_id("evidence-artifact-closure/v1", {path: file_binding(data) for path, data in sorted(files.items())})')
CASES.refusal("closure_identity", "mixed-path-types", args=[{1: b"x", "a": b"y"}], raises="builtins.TypeError",
              message="'<' not supported between instances of 'str' and 'int'", guard="sorted(files.items())")
CASES.refusal("closure_identity", "two-integer-and-text-paths", args=[{"a": b"x", 1: b"y"}], raises="builtins.TypeError",
              message="'<' not supported between instances of 'int' and 'str'", guard="sorted(files.items())")
CASES.refusal("closure_identity", "files-is-a-list", args=[[("a", b"x")]], raises="builtins.AttributeError",
              message="'list' object has no attribute 'items'", guard="sorted(files.items())")
CASES.refusal("closure_identity", "files-is-none", args=[None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'items'", guard="sorted(files.items())")
CASES.refusal("closure_identity", "data-is-text", args=[{"a": "x"}], raises="builtins.TypeError",
              message="Strings must be encoded before hashing", guard="file_binding(data)")
CASES.refusal("closure_identity", "data-is-none", args=[{"a": None}], raises="builtins.TypeError",
              message="object supporting the buffer API required", guard="file_binding(data)")
CASES.refusal("closure_identity", "second-file-is-not-bytes", args=[{"a": b"x", "b": 1}], raises="builtins.TypeError",
              message="object supporting the buffer API required", guard="file_binding(data)")
CASES.refusal("closure_identity", "path-is-a-lone-surrogate", args=[{"a\ud800": b"x"}], raises="builtins.UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\ud800' in position 3: surrogates not allowed",
              guard='content_id("evidence-artifact-closure/v1", {path: file_binding(data) for path, data in sorted(files.items())})')

# ----------------------------------------------------------------------------- json_document
JSON_PARSE = "strict_json(data)"
NOT_AN_OBJECT = "not isinstance(result, dict)"
BAD_JSON = "invalid_evidence_json"
for slug, data in (("empty-object", b"{}"), ("object", b'{"a": 1}'), ("whitespace-around", b' \n\t{"a": 1}\r\n '), ("nested", b'{"a": {"b": [1, 2, {"c": null}]}}'),
                   ("non-ascii", '{"é": "\U0001f600"}'.encode()), ("escaped-lone-surrogate", b'{"a": "\\ud800"}'), ("key-order-is-kept", b'{"b": 1, "a": 2}'),
                   ("same-key-in-two-objects", b'{"a": {"a": 1}, "b": {"a": 2}}'), ("float-overflow-is-infinity", b'{"a": 1e999}'), ("negative-zero", b'{"a": -0.0}'),
                   ("literals", b'{"a": true, "b": false, "c": null}'), ("empty-key", b'{"": 1}'), ("escaped-slash-and-quote", b'{"a\\/b": "\\""}'),
                   ("big-exponent-integer", b'{"a": 1E2}'), ("digits-at-the-limit", b'{"a": 1' + b"0" * 4299 + b"}"),
                   ("nesting-at-the-limit", b'{"a":' * 64 + b"{}" + b"}" * 64), ("bytearray", bytearray(b'{"a": 1}'))):
    CASES.value("json_document", slug, args=[data])
for slug, data in (("empty", b""), ("only-whitespace", b" \n"), ("open-object", b"{"), ("open-array", b"[1,"), ("bare-word", b"nul"), ("single-quotes", b"{'a': 1}"),
                   ("trailing-comma", b'{"a": 1,}'), ("trailing-text", b'{"a": 1}x'), ("two-documents", b"{} {}"), ("trailing-nul", b"{}\x00"), ("leading-comma", b'{,"a": 1}'),
                   ("duplicate-key", b'{"a": 1, "a": 2}'), ("duplicate-key-nested", b'{"a": {"b": 1, "b": 2}}'), ("duplicate-key-with-the-same-value", b'{"a": 1, "a": 1}'),
                   ("nan", b'{"a": NaN}'), ("infinity", b'{"a": Infinity}'), ("negative-infinity", b'{"a": -Infinity}'),
                   ("invalid-utf-8", b'{"a": "\xff"}'), ("truncated-utf-8", b'{"a": "\xe2\x82"}'), ("utf-8-byte-order-mark", b"\xef\xbb\xbf{}"),
                   ("utf-16", b"\xff\xfe{\x00}\x00"), ("unescaped-newline-in-a-string", b'{"a": "x\ny"}'), ("bad-escape", b'{"a": "\\q"}'),
                   ("leading-zero", b'{"a": 01}'), ("digits-over-the-limit", b'{"a": 1' + b"0" * 4300 + b"}"), ("nesting-over-the-limit", b'{"a":' * 65 + b"{}" + b"}" * 65),
                   ("comment", b'{"a": 1} // x'), ("hex-number", b'{"a": 0x1}'), ("unquoted-key", b"{a: 1}")):
    refuse("json_document", f"not-json-{slug}", BAD_JSON, JSON_PARSE, args=[data])
for slug, data in (("empty-array", b"[]"), ("array-of-objects", b"[{}]"), ("string", b'"x"'), ("integer", b"1"), ("float", b"0.5"), ("null", b"null"), ("true", b"true"),
                   ("false", b"false"), ("padded-array", b" [1] \n"), ("nested-array-of-the-limit-depth", b"[" * 64 + b"]" * 64)):
    refuse("json_document", f"not-an-object-{slug}", "invalid_evidence_document", NOT_AN_OBJECT, args=[data])
for slug, value, message in (("text", '{"a": 1}', "'str' object has no attribute 'decode'"), ("empty-text", "", "'str' object has no attribute 'decode'"),
                             ("none", None, "'NoneType' object has no attribute 'decode'"), ("int", 5, "'int' object has no attribute 'decode'"),
                             ("list", [123], "'list' object has no attribute 'decode'")):
    CASES.refusal("json_document", f"not-bytes-{slug}", args=[value], raises="builtins.AttributeError", message=message, guard=JSON_PARSE)

# ----------------------------------------------------------------------------- validate_file_bounds
FILES_SHAPE = "not isinstance(files, dict) or not 1 <= len(files) <= MAX_FILES"
FILE_PATH = 'artifact_path(path).split("/")'
FILE_LIMITS = "len(parts) > MAX_DEPTH + 1 or not isinstance(data, bytes) or len(data) > MAX_FILE_BYTES"
FOLDED = "entry.casefold() in folded and folded[entry.casefold()] != entry"
FILE_AND_DIRECTORY = "end < len(parts) and entry in files"
ENTRY_LIMIT = "len(entries) > MAX_ENTRIES"


def flat(count, prefix="f"):
    return {f"{prefix}{index}": b"" for index in range(count)}


def own_directories(count):
    return {f"d{index}/f": b"" for index in range(count)}


def bounds(slug, files):
    CASES.value("validate_file_bounds", slug, args=[files])


def bad_bounds(slug, reason, guard, files):
    refuse("validate_file_bounds", slug, reason, guard, args=[files])


bounds("one-file", {"a": b""})
bounds("one-file-with-bytes", {"a": b"x"})
bounds("two-files", {"a": b"1", "b": b"2"})
bounds("two-hundred-fifty-six-files", flat(256))
bounds("depth-at-the-limit-thirty-three-parts", {"/".join(["a"] * 33): b""})
bounds("files-sharing-directories", {"a/b/c": b"", "a/b/d": b"", "a/e": b"", "f": b""})
bounds("empty-and-non-empty-bytes", {"a": b"", "b": b"\x00" * 10})
bounds("same-directory-name-under-two-parents", {"a/x/f": b"", "b/x/f": b""})
bounds("same-file-name-in-two-directories", {"a/f": b"", "b/f": b""})
bounds("names-that-differ-beyond-case-folding", {"a": b"", "b": b"", "ab": b""})
bounds("name-with-a-dot-and-a-longer-one", {"a": b"", "a.b": b"", "a-b": b""})
bounds("directory-after-a-file-of-another-name", {"b": b"", "a/c": b""})
bounds("five-hundred-twelve-entries-from-256-files-in-own-directories", own_directories(256))
bounds("five-hundred-twelve-entries-with-a-two-part-path-added", {**own_directories(255), "x/y": b""})
bounds("two-hundred-fifty-seven-entries-in-one-directory", {f"d/{index}": b"" for index in range(256)})
bad_bounds("no-files", BOUND, FILES_SHAPE, {})
bad_bounds("two-hundred-fifty-seven-files", BOUND, FILES_SHAPE, flat(257))
for slug, value in (("list", [("a", b"")]), ("none", None), ("text", "a"), ("tuple", ()), ("bytes", b"a"), ("int", 1)):
    bad_bounds(f"files-is-a-{slug}", BOUND, FILES_SHAPE, value)
bad_bounds("depth-over-the-limit-thirty-four-parts", BOUND, FILE_LIMITS, {"/".join(["a"] * 34): b""})
bad_bounds("depth-over-the-limit-after-a-fine-file", BOUND, FILE_LIMITS, {"a": b"", "/".join(["a"] * 34): b""})
for slug, value in (("text", "x"), ("empty-text", ""), ("none", None), ("int", 0), ("bytearray", bytearray(b"x")), ("list", [1]), ("tuple", (b"x",))):
    bad_bounds(f"data-is-not-bytes-{slug}", BOUND, FILE_LIMITS, {"a": value})
bad_bounds("second-file-is-not-bytes", BOUND, FILE_LIMITS, {"a": b"", "b": "x"})
for slug, path in (("hidden", ".a"), ("parent", "a/../b"), ("empty", ""), ("backslash", "a\\b"), ("reserved-name", "nul"), ("leading-slash", "/a"), ("trailing-dot", "a."),
                   ("over-the-length-limit", "a" * 4097)):
    refuse("validate_file_bounds", f"path-is-unsafe-{slug}", UNSAFE, FILE_PATH, args=[{path: b""}])
for slug, path in (("int", 1), ("none", None), ("bytes", b"a"), ("tuple", ("a",))):
    refuse("validate_file_bounds", f"path-is-not-text-{slug}", UNSAFE, FILE_PATH, args=[{path: b""}])
refuse("validate_file_bounds", "path-is-checked-before-the-data", UNSAFE, FILE_PATH, args=[{".a": "x"}])
refuse("validate_file_bounds", "safe-path-with-bad-data-is-a-bound", BOUND, FILE_LIMITS, args=[{"a": None}])
bad_bounds("depth-is-judged-after-the-path-safety", BOUND, FILE_LIMITS, {"/".join(["a"] * 34): None})
bad_bounds("case-only-difference-between-files", COLLISION, FOLDED, {"a": b"", "A": b""})
bad_bounds("case-only-difference-between-files-in-a-directory", COLLISION, FOLDED, {"d/a": b"", "d/A": b""})
bad_bounds("case-only-difference-between-directories", COLLISION, FOLDED, {"a/x": b"", "A/y": b""})
bad_bounds("case-only-difference-between-a-directory-and-a-file", COLLISION, FOLDED, {"a/x": b"", "A": b""})
bad_bounds("case-folding-expands-one-character-to-two", COLLISION, FOLDED, {"ß": b"", "SS": b""})
bad_bounds("case-folding-of-a-non-ascii-letter", COLLISION, FOLDED, {"É": b"", "é": b""})
bad_bounds("case-folding-of-a-greek-final-sigma", COLLISION, FOLDED, {"σ": b"", "ς": b""})
bad_bounds("case-difference-deep-in-a-path", COLLISION, FOLDED, {"a/b/c/D": b"", "a/b/c/d": b""})
bad_bounds("file-listed-before-a-directory-of-the-same-name", COLLISION, FILE_AND_DIRECTORY, {"a": b"", "a/b": b""})
bad_bounds("directory-listed-before-a-file-of-its-name", COLLISION, FILE_AND_DIRECTORY, {"a/b": b"", "a": b""})
bad_bounds("file-listed-before-a-deeper-directory-of-the-same-name", COLLISION, FILE_AND_DIRECTORY, {"a/b": b"", "a/b/c": b""})
bad_bounds("file-listed-before-a-directory-after-other-files", COLLISION, FILE_AND_DIRECTORY, {"x": b"", "a": b"", "a/b": b""})
bad_bounds("five-hundred-thirteen-entries", BOUND, ENTRY_LIMIT, {**own_directories(255), "x/y/z": b""})
bad_bounds("five-hundred-thirteen-entries-with-three-part-paths", BOUND, ENTRY_LIMIT, {f"d{index}/e/f": b"" for index in range(171)})
bad_bounds("collision-is-found-before-the-entry-limit", COLLISION, FOLDED, {**own_directories(255), "D0/g": b""})
bad_bounds("depth-is-judged-before-the-same-files-collision", BOUND, FILE_LIMITS, {"x": b"", "/".join(["X"] + ["a"] * 33): b""})
bad_bounds("collision-is-found-before-a-later-unsafe-path", COLLISION, FOLDED, {"a": b"", "A": b"", ".b": b""})

# ----------------------------------------------------------------------------- validate_members
MEMBER_FILES = "validate_file_bounds(files)"
MEMBER_LIST = "bounded_list(declared, maximum=MAX_FILES - 1)"
MEMBER_OBJECT = 'exact_object(member, {"path", "content_hash", "size_bytes", "role"})'
MEMBER_PATH = 'artifact_path(member["path"])'
MEMBER_DIGEST = 'digest(member["content_hash"])'
MEMBER_SIZE = 'type(member["size_bytes"]) is not int or not 0 <= member["size_bytes"] <= MAX_FILE_BYTES'
MEMBER_ROLE = ('member["role"] not in {"input", "patch", "environment", "dependency", "tool", "suite", "log", "output", "context", "context-packet", '
               '"provenance"}')
MEMBER_MEMBERSHIP = "path == record_name or path in members or path not in files"
MEMBER_CONTENT = 'file_binding(files[path]) != {key: member[key] for key in ("content_hash", "size_bytes")}'
MEMBER_CLOSURE = "set(files) != {record_name, *members}"
RECORD = "record.json"
ROLES = ("input", "patch", "environment", "dependency", "tool", "suite", "log", "output", "context", "context-packet", "provenance")


def member(where, data=b"", role="input", **changes):
    value = {"path": where, "content_hash": sha(data), "size_bytes": len(data), "role": role}
    value.update(changes)
    return value


def members(slug, declared, files, record_name=RECORD):
    CASES.value("validate_members", slug, args=[declared, files, record_name])


def bad_members(slug, reason, guard, declared, files, record_name=RECORD, **options):
    refuse("validate_members", slug, reason, guard, args=[declared, files, record_name], **options)


members("no-members-and-only-the-record", [], {RECORD: b"{}"})
members("one-member", [member("a", b"x")], {RECORD: b"{}", "a": b"x"})
members("empty-member", [member("a")], {RECORD: b"{}", "a": b""})
members("two-members-in-declared-order", [member("b", b"2"), member("a", b"1")], {RECORD: b"{}", "a": b"1", "b": b"2"})
members("nested-member-path", [member("a/b/c.txt", b"x")], {RECORD: b"{}", "a/b/c.txt": b"x"})
members("record-name-is-a-nested-path", [member("a", b"x")], {"d/r.json": b"{}", "a": b"x"}, "d/r.json")
members("member-in-the-record-directory-with-the-record-name-as-prefix", [member("record.json.sig", b"s")], {RECORD: b"{}", "record.json.sig": b"s"})
members("two-members-with-the-same-bytes", [member("a", b"x"), member("b", b"x")], {RECORD: b"{}", "a": b"x", "b": b"x"})
members("binary-member", [member("a", bytes(range(256)))], {RECORD: b"{}", "a": bytes(range(256))})
members("record-bytes-are-not-looked-at", [member("a", b"x")], {RECORD: b"not json at all", "a": b"x"})
for role in ROLES:
    members(f"role-{role}", [member("a", b"x", role)], {RECORD: b"{}", "a": b"x"})
MANY = {f"f{index}": b"" for index in range(255)}
members("two-hundred-fifty-five-members", [member(path) for path in MANY], {RECORD: b"{}", **MANY})
bad_members("two-hundred-fifty-six-members", "invalid_list_bound", MEMBER_LIST, [member(f"f{index}") for index in range(256)], {RECORD: b"{}", **flat(255)})
# Whatever the files are, they are bounded first.
bad_members("no-files", BOUND, MEMBER_FILES, [], {})
bad_members("files-is-a-list", BOUND, MEMBER_FILES, [], [RECORD])
bad_members("too-many-files", BOUND, MEMBER_FILES, [], flat(257))
bad_members("file-is-not-bytes", BOUND, MEMBER_FILES, [], {RECORD: "x"})
bad_members("file-path-is-unsafe", UNSAFE, MEMBER_FILES, [], {RECORD: b"{}", ".a": b""})
bad_members("file-paths-collide", COLLISION, MEMBER_FILES, [], {RECORD: b"{}", "a": b"", "A": b""})
bad_members("files-are-judged-before-the-declared-list", BOUND, MEMBER_FILES, "x", {})
for slug, value in (("none", None), ("dict", {"a": 1}), ("tuple", ()), ("text", "a"), ("int", 1)):
    bad_members(f"declared-is-{slug}", "invalid_list_bound", MEMBER_LIST, value, {RECORD: b"{}"})
for slug, value in (("none", None), ("list", ["a"]), ("text", "a"), ("empty", {}), ("only-path", {"path": "a"}), ("extra-field", {**member("a", b"x"), "note": 1}),
                    ("no-role", {"path": "a", "content_hash": sha(b"x"), "size_bytes": 1}), ("no-size", {"path": "a", "content_hash": sha(b"x"), "role": "input"}),
                    ("no-hash", {"path": "a", "size_bytes": 1, "role": "input"}), ("no-path", {"content_hash": sha(b"x"), "size_bytes": 1, "role": "input"})):
    bad_members(f"member-is-{slug}", "invalid_object_fields", MEMBER_OBJECT, [value], {RECORD: b"{}", "a": b"x"})
for slug, path in (("hidden", ".a"), ("parent", "../a"), ("empty", ""), ("none", None), ("int", 1), ("backslash", "a\\b"), ("reserved-name", "con")):
    bad_members(f"member-path-is-unsafe-{slug}", UNSAFE, MEMBER_PATH, [member("a", b"x", path=path)], {RECORD: b"{}", "a": b"x"})
for slug, value in (("short", sha(b"x")[:-1]), ("long", sha(b"x") + "0"), ("uppercase", sha(b"x")[:7] + sha(b"x")[7:].upper()), ("no-prefix", sha(b"x")[7:]),
                    ("trailing-newline", sha(b"x") + "\n"), ("none", None), ("int", 5), ("empty", "")):
    bad_members(f"member-hash-is-{slug}", "invalid_digest", MEMBER_DIGEST, [member("a", b"x", content_hash=value)], {RECORD: b"{}", "a": b"x"})
for slug, value in (("negative", -1), ("true", True), ("false", False), ("float", 1.0), ("text", "1"), ("none", None), ("list", [1]),
                    ("one-over-the-file-limit", 16 * 1024 * 1024 + 1), ("far-over-the-file-limit", 10 ** 12)):
    bad_members(f"member-size-is-{slug}", "invalid_artifact_size", MEMBER_SIZE, [member("a", b"x", size_bytes=value)], {RECORD: b"{}", "a": b"x"})
bad_members("member-size-at-the-file-limit-passes-the-size-check", "artifact_content_mismatch", MEMBER_CONTENT, [member("a", b"x", size_bytes=16 * 1024 * 1024)],
            {RECORD: b"{}", "a": b"x"})
bad_members("member-size-one-below-the-file-limit-passes-the-size-check", "artifact_content_mismatch", MEMBER_CONTENT, [member("a", b"x", size_bytes=16 * 1024 * 1024 - 1)],
            {RECORD: b"{}", "a": b"x"})
bad_members("member-size-zero-passes-the-size-check", "artifact_content_mismatch", MEMBER_CONTENT, [member("a", b"x", size_bytes=0)], {RECORD: b"{}", "a": b"x"})
for slug, value in (("other-word", "source"), ("differs-in-case", "Input"), ("with-a-trailing-space", "input "), ("none", None), ("empty", ""), ("partial", "context-"),
                    ("plural", "inputs"), ("other", "other")):
    bad_members(f"member-role-is-{slug}", "invalid_artifact_role", MEMBER_ROLE, [member("a", b"x", role=value)], {RECORD: b"{}", "a": b"x"})
CASES.refusal("validate_members", "member-role-is-unhashable", args=[[member("a", b"x", role=["input"])], {RECORD: b"{}", "a": b"x"}, RECORD],
              raises="builtins.TypeError", message="cannot use 'list' as a set element (unhashable type: 'list')", guard=MEMBER_ROLE)
bad_members("member-is-the-record", "artifact_membership_mismatch", MEMBER_MEMBERSHIP, [member(RECORD, b"{}")], {RECORD: b"{}"})
bad_members("member-is-listed-twice", "artifact_membership_mismatch", MEMBER_MEMBERSHIP, [member("a", b"x"), member("a", b"x")], {RECORD: b"{}", "a": b"x"})
bad_members("member-is-not-among-the-files", "artifact_membership_mismatch", MEMBER_MEMBERSHIP, [member("b", b"x")], {RECORD: b"{}", "a": b"x"})
bad_members("member-differs-in-case-from-the-file", "artifact_membership_mismatch", MEMBER_MEMBERSHIP, [member("A", b"x")], {RECORD: b"{}", "a": b"x"})
bad_members("second-member-is-not-among-the-files", "artifact_membership_mismatch", MEMBER_MEMBERSHIP, [member("a", b"x"), member("b", b"y")], {RECORD: b"{}", "a": b"x"})
bad_members("member-is-the-record-under-another-record-name", "artifact_membership_mismatch", MEMBER_MEMBERSHIP, [member("other.json", b"{}")],
            {"other.json": b"{}", "a": b""}, "other.json")
bad_members("record-name-is-none-and-member-is-not-a-file", "artifact_membership_mismatch", MEMBER_MEMBERSHIP, [member("b", b"x")], {RECORD: b"{}"}, None)
bad_members("member-hash-is-of-other-bytes", "artifact_content_mismatch", MEMBER_CONTENT, [member("a", b"x", content_hash=sha(b"y"))], {RECORD: b"{}", "a": b"x"})
bad_members("member-hash-differs-in-the-last-digit", "artifact_content_mismatch", MEMBER_CONTENT,
            [member("a", b"x", content_hash=sha(b"x")[:-1] + ("0" if sha(b"x")[-1] != "0" else "1"))], {RECORD: b"{}", "a": b"x"})
bad_members("member-hash-differs-in-the-first-digit", "artifact_content_mismatch", MEMBER_CONTENT,
            [member("a", b"x", content_hash=sha(b"x")[:7] + ("0" if sha(b"x")[7] != "0" else "1") + sha(b"x")[8:])], {RECORD: b"{}", "a": b"x"})
bad_members("member-size-is-one-more", "artifact_content_mismatch", MEMBER_CONTENT, [member("a", b"xy", size_bytes=3)], {RECORD: b"{}", "a": b"xy"})
bad_members("member-size-is-one-less", "artifact_content_mismatch", MEMBER_CONTENT, [member("a", b"xy", size_bytes=1)], {RECORD: b"{}", "a": b"xy"})
bad_members("member-hash-is-of-the-empty-bytes", "artifact_content_mismatch", MEMBER_CONTENT, [member("a", b"x", content_hash=sha(b""), size_bytes=1)], {RECORD: b"{}", "a": b"x"})
bad_members("second-member-hash-is-wrong", "artifact_content_mismatch", MEMBER_CONTENT, [member("a", b"x"), member("b", b"y", content_hash=sha(b"x"))],
            {RECORD: b"{}", "a": b"x", "b": b"y"})
bad_members("file-is-not-declared", "artifact_closure_incomplete", MEMBER_CLOSURE, [], {RECORD: b"{}", "a": b"x"})
bad_members("one-of-two-files-is-not-declared", "artifact_closure_incomplete", MEMBER_CLOSURE, [member("a", b"x")], {RECORD: b"{}", "a": b"x", "b": b"y"})
bad_members("record-is-missing-from-the-files", "artifact_closure_incomplete", MEMBER_CLOSURE, [member("a", b"x")], {"a": b"x"})
bad_members("record-name-differs-in-case-from-the-file", "artifact_closure_incomplete", MEMBER_CLOSURE, [], {"Record.json": b"{}"})
CASES.refusal("validate_members", "record-name-is-unhashable", args=[[], {RECORD: b"{}"}, ["record.json"]], raises="builtins.TypeError",
              message="cannot use 'list' as a set element (unhashable type: 'list')", guard=MEMBER_CLOSURE)
bad_members("hash-is-judged-before-the-size", "invalid_digest", MEMBER_DIGEST, [member("a", b"x", content_hash="x", size_bytes=-1)], {RECORD: b"{}", "a": b"x"})
bad_members("size-is-judged-before-the-role", "invalid_artifact_size", MEMBER_SIZE, [member("a", b"x", size_bytes=-1, role="x")], {RECORD: b"{}", "a": b"x"})
bad_members("role-is-judged-before-the-membership", "invalid_artifact_role", MEMBER_ROLE, [member("b", b"x", role="x")], {RECORD: b"{}", "a": b"x"})
bad_members("membership-is-judged-before-the-content", "artifact_membership_mismatch", MEMBER_MEMBERSHIP, [member("b", b"x", content_hash=sha(b"y"))], {RECORD: b"{}", "a": b"x"})
bad_members("path-is-judged-before-the-hash", UNSAFE, MEMBER_PATH, [member("a", b"x", path=".a", content_hash="x")], {RECORD: b"{}", "a": b"x"})
bad_members("object-is-judged-before-the-path", "invalid_object_fields", MEMBER_OBJECT, [{"path": ".a"}], {RECORD: b"{}"})
bad_members("first-member-is-judged-before-the-second", "invalid_digest", MEMBER_DIGEST, [member("a", b"x", content_hash="x"), member("b", b"y", role="x")],
            {RECORD: b"{}", "a": b"x", "b": b"y"})
bad_members("content-is-judged-before-the-closure", "artifact_content_mismatch", MEMBER_CONTENT, [member("a", b"x", content_hash=sha(b"y"))], {RECORD: b"{}", "a": b"x", "z": b""})
bad_members("bounds-are-judged-before-the-members", BOUND, MEMBER_FILES, [{"path": ".a"}], {})
bad_members("declared-list-is-judged-before-the-members", "invalid_list_bound", MEMBER_LIST, None, {RECORD: b"{}"})

# ----------------------------------------------------------------------------- observe_artifacts and capture_artifacts
CASES.refusal_only("observe_artifacts", "every call whose directory name is safe goes on to open the directory under the given root")
CASES.refusal_only("capture_artifacts", "every call whose directory name is safe goes on to read the directory tree three times at most")
ROOT = "never-read-root"
for slug, relative in (("empty", ""), ("hidden", ".a"), ("parent", "../a"), ("double-slash", "a//b"), ("leading-slash", "/a"), ("trailing-slash", "a/"), ("backslash", "a\\b"),
                       ("reserved-name", "a/con"), ("trailing-dot", "a."), ("over-the-length-limit", "a" * 4097), ("none", None), ("int", 1), ("bytes", b"a"), ("path-object", ["a"])):
    for target, guard in (("observe_artifacts", "artifact_path(relative)"), ("capture_artifacts", ("observe_artifacts(root, relative)", 1))):
        refuse(target, f"relative-is-unsafe-{slug}", UNSAFE, guard, args=[ROOT, relative], beyond="effectful: every directory name that passes goes on to open and read the directory")
CASES.unreached("visit(fd, relative, 0)", "effectful: runs only inside the opened directory")
CASES.unreached('raise EvidenceInvalid("artifact_capture_unsupported") from exc',
                "effectful: raised when the host lacks descriptor-relative opens, which opening the directory reads from the platform after the name check")
CASES.unreached("return observed", "effectful: returned after the directory tree was read")
CASES.unreached("files = {path[len(relative) + 1:]: read_observed_file(root, path, identity)\n"
                "                     for path, identity in before.items() if stat.S_ISREG(identity[2])}", "effectful: reads each observed file through descriptors")
CASES.unreached("if before == observe_artifacts(root, relative):", "effectful: observes the directory tree a second time")
CASES.unreached('if exc.error_code != "EVIDENCE_REVISION_CHANGED":', "effectful: judges a refusal raised while reading the files")
CASES.unreached('raise EvidenceInvalid("artifact_unreadable") from exc', "effectful: raised when the operating system fails a read")

for _fragment in ("if depth > MAX_DEPTH:", "observed[prefix] = observation(os.fstat(fd))", "names: list[str] = []", "with os.scandir(fd) as entries:",
                  "folded: set[str] = set()", "for filename in sorted(names):"):
    CASES.unreached(_fragment, "effectful: reads and walks the directory opened under the root")
CASES.unreached(('raise EvidenceInvalid("artifact_revision_changed")', 2), "effectful: raised after three attempts each saw the directory tree change")
CASES.unreached(('raise EvidenceInvalid("artifact_bound_exceeded")', 6),
                "unencodable: reached only by file contents totalling over 64 MiB, which a vector, holding bytes as hex text, cannot carry")
