"""Conformance cases for ``_packet_engine``: inputs and the intended outcome of each.

The stem wraps the published ``llm-wiki-engine`` distribution. The three functions that validate
a packet or report the engine's identity begin by asking ``importlib.metadata`` for the installed
distribution, which scans ``sys.path`` and reads the file system, and then hash every file the
distribution's RECORD lists. Their vectors need that distribution (``needs``): they run where it is
installed and are skipped, with the reason, where it is not, and the harness lets them read it and
nothing else. A packet the validator accepts yields an object that has no encoding, so
``validate_context_packet`` has refusals only; the lines after its call are run through the vectors of
``_execution_evidence``. What only a damaged installation reaches is declared unreached. The rest is
covered completely: the constants, the two exception classes through their constructors and the pure
helpers. A value case names no value; capture stores what the basis returns. Comments say why an input was chosen.
"""

import json

from tests import _packet_inputs as packets
from tests._conformance_cases import Cases

CASES = Cases("_packet_engine")
encode = packets.encode
packet = packets.packet

# ----------------------------------------------------------------------------- constants
for name in ("ENGINE_DISTRIBUTION", "ENGINE_PACKAGE", "ENGINE_MODULE", "ENGINE_VERSION", "UNAVAILABLE_REASONS",
             "INSTALL_REMEDIATION", "NOT_RECORDED", "NOT_FILES", "UNRECORDED", "RESTART", "UNBOUND", "RESTART_REMEDY",
             "IMPORT_REMEDY", "READ_REMEDY", "BINDING_ATTRIBUTE", "RECORD_HASHES", "ABSENT_RECORD_ERRORS", "LOCATING_ERRORS"):
    CASES.constant(name)
CASES.exclude("IMPORTABLE_SUFFIXES", "platform-dependent: the extension-module suffixes of the running interpreter's build")

# ----------------------------------------------------------------------------- PacketValidatorUnavailable
# The reason is the message; the other three are attributes that default to None.
CASES.value("PacketValidatorUnavailable", "reason-only", args=["packet_validator_missing"])
CASES.value("PacketValidatorUnavailable", "installed-version", args=["packet_validator_version_mismatch", "6.1.1"])
CASES.value("PacketValidatorUnavailable", "installed-detail-remedy-by-position", args=["r", "1", "d", "m"])
CASES.value("PacketValidatorUnavailable", "all-by-keyword", kwargs={"remedy": "m", "detail": "d", "installed": "1", "reason": "r"})
CASES.value("PacketValidatorUnavailable", "detail-only", args=["r"], kwargs={"detail": "why"})
CASES.value("PacketValidatorUnavailable", "remedy-only", args=["r"], kwargs={"remedy": "fix"})
CASES.value("PacketValidatorUnavailable", "installed-none-explicit", args=["r", None, None, None])
CASES.value("PacketValidatorUnavailable", "empty-strings", args=["", "", "", ""])
CASES.value("PacketValidatorUnavailable", "reason-is-not-checked-for-type", args=[5])
CASES.value("PacketValidatorUnavailable", "non-ascii-and-surrogate", args=["éé", "\ud800", "d\r\n", "\t"])

# ----------------------------------------------------------------------------- PacketInvalid
CASES.value("PacketInvalid", "code", args=["context_packet_schema_invalid"])
CASES.value("PacketInvalid", "keyword", kwargs={"code": "native_packet_invalid"})
CASES.value("PacketInvalid", "empty-code", args=[""])
CASES.value("PacketInvalid", "code-is-not-checked-for-type", args=[None])
CASES.value("PacketInvalid", "non-ascii-and-surrogate", args=["é\ud800\n"])

# ----------------------------------------------------------------------------- the readers of the installed distribution
# These three begin by asking importlib.metadata for the installed ``llm-wiki-engine``, hash every file its RECORD lists and import
# the validator. Their vectors need that distribution and run only where it is installed (``needs``); the harness lets such a
# vector read it, and nothing else. Each vector runs with the engine's modules not yet imported, so the first-import paths
# execute whatever ran before.
ENGINE = "llm-wiki-engine"
CASES.exclude("packet_validator", "unencodable: returns the validator module of the installed engine, which has no encoding")
CASES.value("engine_identity", "installed-engine", needs=ENGINE)
CASES.refusal_only("validate_context_packet", "a packet the validator accepts yields its validation object, which has no encoding")
VALIDATE = "module.validate_context_packet(data)"
INVALID = "stem.PacketInvalid"
ENGINE_ERROR = "malformed-context-packet"
for slug, name, _why in (
        ("v1-packet-id-in-capitals", "v1-uppercase-packet-id", "a digest that is not lowercase"),
        ("v1-packet-from-another-generator", "v1-other-generator", "a producer the default does not accept"),
        ("v2-packet-id-that-is-not-the-body-digest", "v2-packet-id-mismatch", "a well formed packet whose identifier is wrong"),
        ("v2-delivery-that-contradicts-the-response", "v2-delivery-truncation-mismatch", "a well formed packet whose delivery section is wrong")):
    CASES.refusal("validate_context_packet", slug, args=[packet(name)], raises=INVALID, message=ENGINE_ERROR, guard=VALIDATE, needs=ENGINE)
CASES.refusal("validate_context_packet", "v1-path-policy-receipt-mismatch", args=[packet("v1-path-policy-receipt-mismatch")], raises=INVALID,
              message="context-packet-path-policy-rejected", guard=VALIDATE, needs=ENGINE)
CASES.refusal("validate_context_packet", "unsupported-schema", args=[encode({"schema_version": "llm-wiki-qualified-context-packet/v9"})],
              raises=INVALID, message="unsupported-context-packet", guard=VALIDATE, needs=ENGINE)
CASES.refusal("validate_context_packet", "schema-that-is-not-text", args=[encode({"schema_version": 1})], raises=INVALID,
              message=ENGINE_ERROR, guard=VALIDATE, needs=ENGINE)
for slug, data in (("empty", b""), ("not-json", b"not json"), ("not-an-object", b"[]\n"), ("invalid-utf-8", b"\xff\n"),
                   ("no-final-line-feed", encode({"schema_version": 1})[:-1]), ("empty-byte-array", bytearray())):
    CASES.refusal("validate_context_packet", slug, args=[data], raises=INVALID, message=ENGINE_ERROR, guard=VALIDATE, needs=ENGINE)
document = packets.document("v1-json-without-knowledge")
CASES.refusal("validate_context_packet", "v1-packet-written-with-indentation", args=[json.dumps(document, sort_keys=True, indent=2).encode() + b"\n"],
              raises=INVALID, message=ENGINE_ERROR, guard=VALIDATE, needs=ENGINE)
CASES.refusal("validate_context_packet", "v1-packet-with-crlf", args=[packets.packet("v1-json-without-knowledge")[:-1] + b"\r\n"], raises=INVALID,
              message=ENGINE_ERROR, guard=VALIDATE, needs=ENGINE)
CASES.refusal("validate_context_packet", "text-is-not-bytes", args=["{}"], raises="builtins.TypeError", message="packet_bytes must be bytes-like",
              guard=VALIDATE, needs=ENGINE)
CASES.refusal("validate_context_packet", "none-is-not-bytes", args=[None], raises="builtins.TypeError", message="packet_bytes must be bytes-like",
              guard=VALIDATE, needs=ENGINE)
# Some lines are run by these vectors and seen by none: each vector imports the engine afresh, so the ``setattr`` that binds the verified
# files to the package module, the ``_check_loaded`` and ``_check_bound`` calls after the import and the RECORD digest and size comparison
# give the same outcome whether they are there or not while the installation is intact. They count as executed (``coverage.optional``);
# ``tests/test_packet_engine_identity.py`` checks them against damaged copies of the installation.
# What no vector can do: damage the installation. Each statement below is reached only by a distribution that is absent, of another
# version, installed as a zip or with files that differ from its RECORD, and the harness runs vectors against the installation it has.
DAMAGED = ("effectful: reached only by an installation of the engine that differs from the pinned distribution's recorded files "
           "(absent, another version, zipped, linked, edited or unreadable), which a vector cannot arrange without changing the environment")
CASES.unreached('raise _code_mismatch(NOT_RECORDED) from exc', DAMAGED)
CASES.unreached(('raise PacketValidatorUnavailable("packet_validator_missing")', 1), DAMAGED)
CASES.unreached('raise NotADirectoryError(root)', DAMAGED)
CASES.unreached(('raise _code_mismatch(NOT_FILES) from exc', 1), DAMAGED)
CASES.unreached(('raise _code_mismatch(NOT_RECORDED)', 2), DAMAGED)
CASES.unreached('record = next((entry for entry in distribution.files or ()\n                       if entry.name == "RECORD" and entry.parent.name.endswith(".dist-info")), None)', DAMAGED)
CASES.unreached('if record is None:\n            return None', DAMAGED)
CASES.unreached('directory = os.path.dirname(os.fspath(record.locate()))', DAMAGED)
CASES.unreached(('raise _code_mismatch(NOT_FILES) from exc', 2), DAMAGED)
CASES.unreached(('return None', 3), DAMAGED)
CASES.unreached(('raise _code_mismatch(UNRECORDED) from exc', 1), DAMAGED)
CASES.unreached(('raise _unreadable(exc) from exc', 1), DAMAGED)
CASES.unreached(('raise _code_mismatch(UNRECORDED)', 2), DAMAGED)
CASES.unreached(('continue', 1), DAMAGED)
CASES.unreached(('raise _code_mismatch(UNRECORDED)', 3), DAMAGED)
CASES.unreached(('raise _code_mismatch(UNRECORDED)', 4), DAMAGED)
CASES.unreached(('raise _code_mismatch(UNRECORDED)', 5), DAMAGED)
CASES.unreached(('raise _code_mismatch(UNRECORDED)', 6), DAMAGED)
CASES.unreached(('raise _code_mismatch(UNRECORDED)', 7), DAMAGED)
CASES.unreached(('raise _code_mismatch(UNRECORDED)', 8), DAMAGED)
CASES.unreached(('raise _code_mismatch(UNRECORDED) from exc', 2), DAMAGED)
CASES.unreached(('raise _unreadable(exc) from exc', 2), DAMAGED)
CASES.unreached(('raise _code_mismatch(UNRECORDED)', 10), DAMAGED)
CASES.unreached(('raise _code_mismatch(UNRECORDED)', 11), DAMAGED)
CASES.unreached(('raise _code_mismatch(NOT_RECORDED)', 3), DAMAGED)
CASES.unreached(('raise _code_mismatch(NOT_RECORDED)', 4), DAMAGED)
CASES.unreached('raise _code_mismatch(UNBOUND, RESTART_REMEDY)', DAMAGED)
CASES.unreached('raise _code_mismatch(RESTART, RESTART_REMEDY)', DAMAGED)
CASES.unreached(('raise PacketValidatorUnavailable("packet_validator_missing") from exc', 1), DAMAGED)
CASES.unreached('raise PacketValidatorUnavailable("packet_validator_version_mismatch", installed)', DAMAGED)
CASES.unreached(('raise', 27), DAMAGED)
CASES.unreached(('raise _unreadable(exc) from exc', 3), DAMAGED)
CASES.unreached('raise _code_mismatch(_failure(UNRECORDED, exc)) from exc', DAMAGED)
CASES.unreached('if exc.name in (ENGINE_PACKAGE, ENGINE_MODULE):\n            raise PacketValidatorUnavailable("packet_validator_missing") from exc', DAMAGED)
CASES.unreached(('raise _code_mismatch(_failure("the verified package could not be imported", exc), IMPORT_REMEDY) from exc', 1), DAMAGED)
CASES.unreached(('raise _code_mismatch(_failure("the verified package could not be imported", exc), IMPORT_REMEDY) from exc', 2), DAMAGED)
CASES.unreached(('raise', 33), DAMAGED)
CASES.unreached('raise _code_mismatch(_failure(NOT_RECORDED, exc)) from exc', DAMAGED)
CASES.unreached('return {"distribution": ENGINE_DISTRIBUTION, "pinned": ENGINE_VERSION, "unavailable": str(exc),\n                "installed": exc.installed}', DAMAGED)
# ----------------------------------------------------------------------------- pure helpers
# Each of these computes on its arguments alone and is called only from the readers above, so each has vectors of its own.
# ``_within`` resolves a directory on the file system unless the caller already knows it. Every vector of its own hands it
# the resolved directory; the statements that resolve one are run by the vectors of the readers above.
CASES.value("_within", "a-file-in-a-subdirectory", args=["/a/b", "/a/b/c/m.py", {"/a/b/c": "/a/b/c"}])
CASES.value("_within", "a-file-directly-in-the-root", args=["/a/b", "/a/b/__init__.py", {"/a/b": "/a/b"}])
CASES.value("_within", "a-file-two-levels-down", args=["/a/b", "/a/b/c/d/m.py", {"/a/b/c/d": "/a/b/c/d"}])
CASES.value("_within", "the-resolved-directory-replaces-the-given-one", args=["/a/b", "/x/link/m.py", {"/x/link": "/a/b/real"}])
CASES.value("_within", "the-resolved-directory-is-outside-the-root", args=["/a/b", "/a/b/link/m.py", {"/a/b/link": "/elsewhere"}])
CASES.value("_within", "a-sibling-whose-name-starts-with-the-root", args=["/a/b", "/a/bc/m.py", {"/a/bc": "/a/bc"}])
CASES.value("_within", "a-parent-of-the-root", args=["/a/b", "/a/m.py", {"/a": "/a"}])
CASES.value("_within", "a-path-that-is-normalized", args=["/a/b", "/a/b/c/m.py", {"/a/b/c": "/a/b/e/../c"}])
CASES.value("_within", "other-resolved-entries-are-left-alone", args=["/a/b", "/a/b/c/m.py", {"/z": "/z", "/a/b/c": "/a/b/c"}])
CASES.value("_within", "a-name-with-spaces-and-non-ascii", args=["/a/b", "/a/b/é d/ü m.py", {"/a/b/é d": "/a/b/é d"}])
CASES.value("_within", "a-location-with-no-file-name", args=["/a/b", "/a/b/c/", {"/a/b/c": "/a/b/c"}])
CASES.value("_within", "keyword-arguments", kwargs={"resolved": {"/a/b": "/a/b"}, "location": "/a/b/m.py", "root": "/a/b"})
CASES.refusal("_within", "a-location-that-is-not-text", args=["/a/b", 5, {}], raises="builtins.TypeError",
              message="expected str, bytes or os.PathLike object, not int", guard="os.path.dirname(location)")
CASES.refusal("_within", "resolved-that-is-not-a-mapping", args=["/a/b", "/a/b/m.py", []], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard="resolved.get(parent)")
CASES.refusal("_within", "a-root-that-is-not-text", args=[None, "/a/b/m.py", {"/a/b": "/a/b"}],
              raises="builtins.TypeError", message="unsupported operand type(s) for +: 'NoneType' and 'str'", guard="root + os.sep")
CASES.value("_code_mismatch", "detail-only", args=["why"])
CASES.value("_code_mismatch", "detail-and-remedy", args=["why", "do this"])
CASES.value("_code_mismatch", "keyword-arguments", kwargs={"remedy": "fix", "detail": "d"})
CASES.value("_code_mismatch", "empty-texts", args=["", ""])
CASES.value("_code_mismatch", "none-remedy-is-the-default", args=["d", None])
CASES.value("_code_mismatch", "non-ascii-and-surrogate", args=["é\ud800", "\r\n"])
CASES.value("_failure", "a-value-error", args=["what", ValueError("bad")])
CASES.value("_failure", "an-os-error-with-a-code", args=["could not read", OSError(13, "Permission denied")])
CASES.value("_failure", "a-file-not-found-error", args=["x", FileNotFoundError(2, "No such file or directory")])
CASES.value("_failure", "a-key-error-is-quoted", args=["x", KeyError("k")])
CASES.value("_failure", "an-exception-without-a-message", args=["x", ValueError()])
CASES.value("_failure", "an-exception-with-several-arguments", args=["x", ValueError("a", 2)])
CASES.value("_failure", "an-empty-description", args=["", RuntimeError("r")])
CASES.value("_failure", "non-ascii", args=["é", UnicodeError("ü\ud800")])
CASES.value("_failure", "something-that-is-not-an-exception", args=["x", "text"])
CASES.value("_failure", "keyword-arguments", kwargs={"exc": TypeError("t"), "what": "w"})
CASES.value("_unreadable", "permission-denied", args=[OSError(13, "Permission denied")])
CASES.value("_unreadable", "not-found", args=[FileNotFoundError(2, "No such file")])
CASES.value("_unreadable", "a-bare-os-error", args=[OSError()])
CASES.value("_unreadable", "an-is-a-directory-error", args=[IsADirectoryError(21, "Is a directory")])
CASES.value("_unreadable", "keyword-argument", kwargs={"exc": OSError("x")})
CASES.value("_unreadable", "not-an-os-error", args=[ValueError("v")])
CASES.refusal("_unrecorded_walk_error", "an-os-error", args=[OSError(13, "denied")], raises="builtins.PermissionError", message="[Errno 13] denied",
              guard="raise error")
CASES.refusal("_unrecorded_walk_error", "a-plain-os-error", args=[OSError("x")], raises="builtins.OSError", message="x", guard="raise error")
CASES.refusal("_unrecorded_walk_error", "a-value-error", args=[ValueError("v")], raises="builtins.ValueError", message="v", guard="raise error")
CASES.refusal("_unrecorded_walk_error", "keyword-argument", kwargs={"error": KeyError("k")}, raises="builtins.KeyError", message="'k'", guard="raise error")
CASES.refusal("_unrecorded_walk_error", "something-that-is-not-an-exception", args=["text"], raises="builtins.TypeError",
              message="exceptions must derive from BaseException", guard="raise error")
CASES.refusal_only("_unrecorded_walk_error", "the function only raises what it is given")

# ----------------------------------------------------------------------------- ledger
# The three refusals of ``_within`` named a line declared effectful, that of the file system resolving a directory, because no vector ran it.
# The vectors of the installed engine do, so the declaration is gone and these refusals carry no ``beyond``: their guards are removed and checked.
for slug in ("a-location-that-is-not-text", "resolved-that-is-not-a-mapping", "a-root-that-is-not-text"):
    CASES.restate(f"_within:{slug}", "the statements that resolve a directory on the file system are now run by the vectors of the installed engine, so the refusal no longer passes through a line declared effectful and carries no beyond")
