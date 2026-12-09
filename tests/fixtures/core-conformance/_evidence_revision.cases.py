"""Conformance cases for ``_evidence_revision``: inputs and the intended outcome of each.

The revision dataclass, the refusal builder and the argument checks of the capture
functions are pure functions of their arguments. The canonical byte form and the content
identity are defined in ``_core_canonical`` and only passed on here; their vectors are in
that stem's file, and the ledger below retires them here. A value case names no value;
capture stores what the basis returns. A refusal case names the class reference and
message it expects and, as ``guard``, the expression the exception comes from. The rest
of the stem reads the file system, and is excluded for that reason. Comments say why an
input was chosen.
"""

from decimal import Decimal
from pathlib import Path

from tests._conformance_cases import Cases, new

CASES = Cases("_evidence_revision")

EMPTY_REVISION = new({}, ())
FILES = {"b/two.txt": b"two\r\n", "a.txt": b"one", "é.bin": bytes(range(256))}

# ----------------------------------------------------------------------------- constants
for name in ("SCHEMA_VERSION", "MAX_FILES", "MAX_ENTRIES", "MAX_BYTES", "MAX_FILE_BYTES", "MAX_ATTEMPTS", "MAX_DEPTH",
             "MAX_PINNED_DIRECTORIES", "EXCLUDED_ROOTS"):
    CASES.constant(name)

# ----------------------------------------------------------------------------- WorkspaceRevision
# The dataclass stores both fields exactly as given and checks nothing.
CASES.value("WorkspaceRevision", "plain-fields", args=[{"a": b"x"}, (".",)])
CASES.value("WorkspaceRevision", "empty-fields", args=[{}, ()])
CASES.value("WorkspaceRevision", "fields-by-keyword", kwargs={"files": {"b": b"", "a": b"\r\n"}, "directories": ("z", "a")})
CASES.value("WorkspaceRevision", "unchecked-field-types", args=["not a mapping", None])
# The manifest, identity and description of a revision are pure functions of its two fields.
CASES.value("WorkspaceRevision.manifest", "empty", receiver=EMPTY_REVISION)
CASES.value("WorkspaceRevision.manifest", "files-sorted-by-name", receiver=new(FILES, (".", "a", "b")))
CASES.value("WorkspaceRevision.manifest", "directories-keep-their-order", receiver=new({}, ("z", ".", "a")))
CASES.value("WorkspaceRevision.manifest", "empty-file-and-line-endings",
            receiver=new({"empty": b"", "cr": b"\r", "lf": b"\n", "crlf": b"\r\n"}, (".",)))
CASES.value("WorkspaceRevision.manifest", "non-ascii-names", receiver=new({"日本.txt": b"x", "é/ü.txt": b"y"}, (".", "é")))
CASES.value("WorkspaceRevision.manifest", "binary-content-hash", receiver=new({"all": bytes(range(256))}, (".",)))
CASES.value("WorkspaceRevision.manifest", "directories-given-as-a-list", receiver=new({}, ["b", "a"]))
CASES.refusal("WorkspaceRevision.manifest", "non-bytes-content", receiver=new({"a": "text"}, (".",)),
              raises="builtins.TypeError", message="Strings must be encoded before hashing",
              guard="hashlib.sha256(data).hexdigest()")
CASES.refusal("WorkspaceRevision.manifest", "non-text-names-do-not-sort", receiver=new({"a": b"x", 1: b"y"}, (".",)),
              raises="builtins.TypeError", message="'<' not supported between instances of 'int' and 'str'",
              guard="sorted(self.files.items())")
CASES.value("WorkspaceRevision.revision_id", "empty", receiver=EMPTY_REVISION)
CASES.value("WorkspaceRevision.revision_id", "with-files", receiver=new(FILES, (".", "a", "b")))
CASES.value("WorkspaceRevision.revision_id", "insertion-order-is-not-an-input",
            receiver=new({"a.txt": b"one", "b/two.txt": b"two\r\n", "é.bin": bytes(range(256))}, (".", "a", "b")))
CASES.value("WorkspaceRevision.revision_id", "file-content-changes-it", receiver=new({"a": b"1"}, (".",)))
CASES.value("WorkspaceRevision.revision_id", "file-content-changes-it-other", receiver=new({"a": b"2"}, (".",)))
CASES.value("WorkspaceRevision.describe", "empty", receiver=EMPTY_REVISION)
CASES.value("WorkspaceRevision.describe", "with-files", receiver=new(FILES, (".", "a", "b")))
CASES.value("WorkspaceRevision.describe", "one-file", receiver=new({"only": b"x"}, (".",)))
CASES.refusal("WorkspaceRevision.describe", "non-bytes-content", receiver=new({"a": None}, (".",)),
              raises="builtins.TypeError", message="object supporting the buffer API required",
              guard="hashlib.sha256(data).hexdigest()")


# ----------------------------------------------------------------------------- refuse
# The error each capture failure is raised as: the code decides whether it can be retried and what to do next.
REFUSAL = "stem.ScriptRefusal"
for slug, code in (("changed", "EVIDENCE_REVISION_CHANGED"), ("limit", "EVIDENCE_REVISION_LIMIT"),
                   ("unsafe", "EVIDENCE_REVISION_UNSAFE"), ("unsupported", "EVIDENCE_REVISION_UNSUPPORTED"),
                   ("invalid", "EVIDENCE_REVISION_INVALID"), ("unknown", "SOMETHING_ELSE"), ("empty", ""),
                   ("lowercase-changed", "evidence_revision_changed"), ("changed-with-trailing-space", "EVIDENCE_REVISION_CHANGED "),
                   ("changed-with-trailing-lf", "EVIDENCE_REVISION_CHANGED\n"), ("non-ascii", "é"), ("lone-surrogate", "\ud800")):
    CASES.value("refuse", f"code-{slug}", args=[code, "Workspace changed during capture."])
CASES.value("refuse", "message-empty", args=["EVIDENCE_REVISION_LIMIT", ""])
CASES.value("refuse", "message-crlf", args=["EVIDENCE_REVISION_LIMIT", "a\r\nb"])
CASES.value("refuse", "message-lf-cr-and-tab", args=["EVIDENCE_REVISION_LIMIT", "a\nb\rc\td"])
CASES.value("refuse", "message-non-ascii", args=["EVIDENCE_REVISION_LIMIT", "café 日本 \U0001f600"])
CASES.value("refuse", "message-lone-surrogate", args=["EVIDENCE_REVISION_LIMIT", "\ud800"])
CASES.value("refuse", "message-long", args=["EVIDENCE_REVISION_LIMIT", "x" * 1_000])
CASES.value("refuse", "no-details", args=["EVIDENCE_REVISION_UNSAFE", "m"])
CASES.value("refuse", "one-detail", args=["EVIDENCE_REVISION_UNSAFE", "m"], kwargs={"path": "a/b"})
# The order of the keyword arguments is part of the vector: the details keep it.
CASES.value("refuse", "details-keep-their-order", args=["EVIDENCE_REVISION_UNSAFE", "m"], kwargs={"z": 1, "a": 2, "m": 3})
CASES.value("refuse", "details-keep-the-reverse-order", args=["EVIDENCE_REVISION_UNSAFE", "m"], kwargs={"m": 3, "a": 2, "z": 1})
CASES.value("refuse", "details-with-a-non-ascii-name", args=["EVIDENCE_REVISION_UNSAFE", "m"], kwargs={"é": 1})
CASES.value("refuse", "details-with-a-non-ascii-name-after-ascii", args=["EVIDENCE_REVISION_UNSAFE", "m"], kwargs={"b": 1, "日本": 2, "a": 3})
CASES.value("refuse", "details-of-every-kind", args=["EVIDENCE_REVISION_LIMIT", "m"], kwargs={
    "none": None, "flag": True, "number": 3, "ratio": 0.5, "text": "é\r\n", "raw": b"\x00\xff",
    "items": [1, (2,), {"k": "v"}], "decimal": Decimal("1.50"), "location": Path("a/b"), "members": {2, 1}})
CASES.value("refuse", "details-with-the-capture-bounds", args=["EVIDENCE_REVISION_LIMIT", "Workspace exceeds the capture bound."],
            kwargs={"max_files": 10_000, "max_bytes": 256 * 1024 * 1024, "max_file_bytes": 16 * 1024 * 1024})
CASES.value("refuse", "keyword-code-and-message", kwargs={"code": "EVIDENCE_REVISION_CHANGED", "message": "m"})
CASES.value("refuse", "code-is-not-checked-to-be-text", args=[7, "m"])
CASES.value("refuse", "message-is-not-checked-to-be-text", args=["EVIDENCE_REVISION_LIMIT", None])

# ----------------------------------------------------------------------------- windows_refusal
# A native read failure is translated into a capture error by the text of the failure alone.
for slug, error in (("changed", ValueError("usage_workspace_changed")),
                    ("bound-exceeded", ValueError("usage_workspace_bound_exceeded")),
                    ("other-reason", ValueError("usage_something_else")), ("no-arguments", ValueError()),
                    ("empty-message", ValueError("")), ("two-arguments", ValueError("usage_workspace_changed", 1)),
                    ("number-argument", ValueError(7)), ("trailing-space", ValueError("usage_workspace_changed ")),
                    ("uppercase", ValueError("USAGE_WORKSPACE_CHANGED")), ("prefix-only", ValueError("usage_workspace_")),
                    ("trailing-crlf", ValueError("usage_workspace_changed\r\n")), ("non-ascii", ValueError("usage_workspace_é")),
                    ("lone-surrogate", ValueError("\ud800")), ("long", ValueError("x" * 1_000)),
                    ("key-error-quotes-its-text", KeyError("usage_workspace_changed")),
                    ("os-error", OSError("usage_workspace_bound_exceeded")),
                    ("plain-exception", Exception("usage_workspace_changed")),
                    ("runtime-error", RuntimeError("usage_workspace_bound_exceeded"))):
    CASES.value("windows_refusal", slug, args=[error])
CASES.value("windows_refusal", "keyword-argument", kwargs={"error": ValueError("usage_workspace_changed")})

# ----------------------------------------------------------------------------- capture_workspace
# Only the argument check runs before the directory tree is read: it refuses a bad attempt count, and a good one
# goes on to read the tree. The root named here is never opened.
ROOT = Path("/conformance-root-that-is-never-read")
ATTEMPTS = "Capture attempts must be between one and three."
NOT_AN_INT = "type(max_attempts) is not int"
OUT_OF_RANGE = "not 1 <= max_attempts <= MAX_ATTEMPTS"
BEYOND = "effectful: every count that passes the check goes on to read the directory tree"
for slug, attempts in (("zero", 0), ("four", 4), ("negative", -1), ("huge", 10**30), ("true", True), ("false", False),
                       ("float-integral", 1.0), ("float", 2.5), ("text", "2"), ("none", None), ("decimal", Decimal("2")),
                       ("list", [2]), ("bytes", b"2")):
    CASES.refusal("capture_workspace", f"attempts-{slug}", args=[ROOT], kwargs={"max_attempts": attempts},
                  raises=REFUSAL, message=ATTEMPTS, beyond=BEYOND,
                  # False is a bool and below one, but the second operand is not evaluated once the first refuses it.
                  guard=OUT_OF_RANGE if type(attempts) is int else NOT_AN_INT)
CASES.refusal("capture_workspace", "root-is-not-looked-at-first", args=[None], kwargs={"max_attempts": "1"}, raises=REFUSAL,
              message=ATTEMPTS, guard=NOT_AN_INT,
              beyond=BEYOND)

# ----------------------------------------------------------------------------- observe_tree
# Only the conversion of the root to text runs before the tree is read: a root that is not a path is refused there,
# and every path goes on to read the directory tree. No root named here is ever opened.
FSPATH = "os.fspath(root)"
FSPATH_BEYOND = "effectful: every root that is a path goes on to read the directory tree"
for slug, root, kind in (("none", None, "NoneType"), ("int", 5, "int"), ("list", ["a"], "list"), ("dict", {}, "dict"),
                         ("bool", True, "bool"), ("float", 1.5, "float")):
    CASES.refusal("observe_tree", f"root-{slug}-is-not-a-path", args=[root], raises="builtins.TypeError",
                  message=f"expected str, bytes or os.PathLike object, not {kind}", guard=FSPATH, beyond=FSPATH_BEYOND)
# ----------------------------------------------------------------------------- names without vectors
CASES.refusal_only("observe_tree", "every root that is a path goes on to read the directory tree from disk")
CASES.refusal_only("capture_workspace", "every call that passes the argument check goes on to read a directory tree from disk")
CASES.exclude("canonical_bytes", "defined-in: _core_canonical")
CASES.exclude("content_id", "defined-in: _core_canonical")
CASES.exclude("observation", "unencodable: takes an os.stat_result, which has no encoding")
CASES.exclude("read_observed_file", "effectful: reads one file from disk through directory descriptors and compares it with a stat observation")
CASES.exclude("capture_windows_files", "effectful: reads and pins every file of a directory tree on disk and loads a platform module")
CASES.exclude("WorkspaceRevision.materialize", "unencodable: returns a context manager, which has no encoding, and writes a temporary directory tree")
# What the argument check lets through to the file system.
CASES.unreached("root = Path(root).expanduser().resolve()", "effectful: resolves the root against the file system")
CASES.unreached("for attempt in range(max_attempts):", "effectful: every attempt captures the directory tree from disk")
CASES.unreached('raise AssertionError("bounded capture loop must return or refuse")',
                "effectful: reached only after attempts that capture the directory tree from disk")
CASES.unreached("file_count = 0", "effectful: reached only by roots that are paths, which go on to read the directory tree")
CASES.unreached("byte_count = 0", "effectful: reached only by roots that are paths, which go on to read the directory tree")
CASES.unreached("entry_count = 0", "effectful: reached only by roots that are paths, which go on to read the directory tree")
CASES.unreached("while pending:", "effectful: every pass lists and stats a directory on disk")
CASES.unreached(("return result", 2), "effectful: reached only after the directory tree was read")
# Private helpers that only the excluded names use.
CASES.unreached("class _DirectoryPins", "excluded: read_observed_file, an effectful name, uses it; capture_workspace builds it only in attempts declared effectful")
CASES.unreached("def _write_read_only(", "excluded: WorkspaceRevision.materialize, an unencodable name, is its only caller")

# ----------------------------------------------------------------------------- ledger
# canonical_bytes and content_id moved to _core_canonical. Their vectors went with them, under the same ids.
MOVED = "moved to _core_canonical with the code it covers"
for vector_id in (
    'canonical_bytes:none',
    'canonical_bytes:true',
    'canonical_bytes:false',
    'canonical_bytes:empty-dict',
    'canonical_bytes:empty-list',
    'canonical_bytes:empty-string',
    'canonical_bytes:empty-tuple',
    'canonical_bytes:tuple-is-an-array',
    'canonical_bytes:list-keeps-its-order',
    'canonical_bytes:no-spaces-after-separators',
    'canonical_bytes:int-zero',
    'canonical_bytes:int-negative',
    'canonical_bytes:int-int64-max',
    'canonical_bytes:int-int64-min',
    'canonical_bytes:int-uint64-limit',
    'canonical_bytes:int-thirty-digits',
    'canonical_bytes:int-negative-large',
    'canonical_bytes:bool-is-not-an-int',
    'canonical_bytes:int-at-the-text-digit-limit',
    'canonical_bytes:negative-int-at-the-text-digit-limit',
    'canonical_bytes:int-over-the-text-digit-limit',
    'canonical_bytes:float-integral',
    'canonical_bytes:float-tenth',
    'canonical_bytes:float-third',
    'canonical_bytes:float-negative-zero',
    'canonical_bytes:float-zero',
    'canonical_bytes:float-below-exponent-switch',
    'canonical_bytes:float-at-exponent-switch',
    'canonical_bytes:float-small-plain',
    'canonical_bytes:float-small-exponent',
    'canonical_bytes:float-smallest-subnormal',
    'canonical_bytes:float-largest',
    'canonical_bytes:float-smallest-normal',
    'canonical_bytes:float-integral-beyond-int-range',
    'canonical_bytes:float-negative-exponent',
    'canonical_bytes:float-sum-noise',
    'canonical_bytes:int-float-and-bool-side-by-side',
    'canonical_bytes:float-nan',
    'canonical_bytes:float-infinity',
    'canonical_bytes:float-negative-infinity',
    'canonical_bytes:nan-deep-inside',
    'canonical_bytes:str-ascii',
    'canonical_bytes:str-quote-and-backslash',
    'canonical_bytes:str-lf',
    'canonical_bytes:str-cr',
    'canonical_bytes:str-crlf',
    'canonical_bytes:str-tab',
    'canonical_bytes:str-backspace-and-form-feed',
    'canonical_bytes:str-nul',
    'canonical_bytes:str-every-c0-control',
    'canonical_bytes:str-del-stays-raw',
    'canonical_bytes:str-c1-control-stays-raw',
    'canonical_bytes:str-line-and-paragraph-separator',
    'canonical_bytes:str-latin-non-ascii',
    'canonical_bytes:str-nfd-is-not-folded-to-nfc',
    'canonical_bytes:str-cjk',
    'canonical_bytes:str-astral-emoji',
    'canonical_bytes:str-byte-order-mark',
    'canonical_bytes:str-noncharacters',
    'canonical_bytes:str-zero-width-and-bidi',
    'canonical_bytes:str-escaped-looking-text',
    'canonical_bytes:str-long-ascii',
    'canonical_bytes:str-lone-surrogate',
    'canonical_bytes:str-lone-low-surrogate-after-text',
    'canonical_bytes:key-lone-surrogate',
    'canonical_bytes:str-lowest-astral-character',
    'canonical_bytes:keys-sorted',
    'canonical_bytes:keys-reverse-insertion-order',
    'canonical_bytes:keys-upper-before-lower',
    'canonical_bytes:keys-digit-text-sorts-as-text',
    'canonical_bytes:keys-prefix-sorts-first',
    'canonical_bytes:keys-non-ascii-after-ascii',
    'canonical_bytes:keys-astral-after-bmp-by-code-point',
    'canonical_bytes:keys-with-escapes',
    'canonical_bytes:keys-empty-string',
    'canonical_bytes:keys-nested-sorted-independently',
    'canonical_bytes:keys-inside-list-sorted',
    'canonical_bytes:same-dict-two-insertion-orders-agree',
    'canonical_bytes:same-dict-two-insertion-orders-agree-reversed',
    'canonical_bytes:keys-int-become-text',
    'canonical_bytes:keys-bool-become-text',
    'canonical_bytes:keys-none-becomes-null',
    'canonical_bytes:keys-float-become-text',
    'canonical_bytes:keys-negative-zero-float',
    'canonical_bytes:keys-int-and-str-do-not-compare',
    'canonical_bytes:keys-bool-and-str-do-not-compare',
    'canonical_bytes:keys-none-and-str-do-not-compare',
    'canonical_bytes:key-decimal',
    'canonical_bytes:key-bytes',
    'canonical_bytes:key-tuple',
    'canonical_bytes:keys-one-and-true-collapse',
    'canonical_bytes:nested-mixed',
    'canonical_bytes:nested-list-written-out',
    'canonical_bytes:nested-list-depth-100',
    'canonical_bytes:nested-dict-depth-100',
    'canonical_bytes:nested-empty-containers',
    'canonical_bytes:wide-dict',
    'canonical_bytes:decimal-value',
    'canonical_bytes:bytes-value',
    'canonical_bytes:bytearray-value',
    'canonical_bytes:set-value',
    'canonical_bytes:frozenset-value',
    'canonical_bytes:decimal-inside-a-list',
    'canonical_bytes:argument-is-left-alone',
    'content_id:empty-domain-and-none',
    'content_id:ascii-domain',
    'content_id:schema-domain-and-empty-dict',
    'content_id:domain-names-are-separate-identities-a',
    'content_id:domain-names-are-separate-identities-b',
    'content_id:value-key-order-does-not-change-it',
    'content_id:value-key-order-does-not-change-it-reversed',
    'content_id:int-and-float-and-bool-differ-int',
    'content_id:int-and-float-and-bool-differ-float',
    'content_id:int-and-float-and-bool-differ-bool',
    'content_id:keyword-arguments',
    'content_id:non-ascii-domain',
    'content_id:domain-with-crlf-and-tab',
    'content_id:domain-with-lf',
    'content_id:domain-with-cr',
    'content_id:domain-with-trailing-nul',
    'content_id:domain-with-embedded-nul',
    'content_id:domain-without-nul-same-value',
    'content_id:long-domain',
    'content_id:string-value-with-lone-nul-and-controls',
    'content_id:string-value-non-ascii',
    'content_id:string-value-nfd',
    'content_id:string-value-crlf',
    'content_id:nested-value',
    'content_id:newline-is-part-of-the-hashed-bytes',
    'content_id:large-value',
    'content_id:domain-lone-surrogate',
    'content_id:domain-lone-surrogate-after-text',
    'content_id:domain-bytes',
    'content_id:domain-none',
    'content_id:domain-int',
    'content_id:value-nan',
    'content_id:value-infinity',
    'content_id:value-decimal',
    'content_id:value-set',
    'content_id:value-mixed-key-kinds',
    'content_id:value-lone-surrogate',
    'content_id:value-int-over-the-text-digit-limit',
    'content_id:value-int-at-the-text-digit-limit',
):
    CASES.retire(vector_id, MOVED)
# Its input is an instance of this stem's WorkspaceRevision. _core_canonical, the new home of canonical_bytes,
# has no dataclass to build in its place, so the vector cannot go with the others.
CASES.retire("canonical_bytes:dataclass-value",
             "withdrawn: its input is a dataclass of this stem, and _core_canonical, which now defines canonical_bytes, "
             "has none; a value json cannot write is refused there by decimal-value, set-value and the others")
