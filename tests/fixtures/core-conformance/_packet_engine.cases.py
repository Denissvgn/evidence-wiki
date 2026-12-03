"""Conformance cases for ``_packet_engine``: inputs and the intended outcome of each.

The stem wraps the published ``llm-wiki-engine`` distribution. Every function that validates
a packet or reports the engine's identity begins by asking ``importlib.metadata`` for the
installed distribution, which scans ``sys.path`` and reads the file system, so those three
functions are excluded as effectful and every helper that only they use is declared
unreached. What the stem defines apart from that is covered completely: its constants and
the two exception classes through their constructors. A value case names no value; capture
stores what the basis returns. Comments say why an input was chosen.
"""

from tests._conformance_cases import Cases

CASES = Cases("_packet_engine")

# ----------------------------------------------------------------------------- constants
for name in ("ENGINE_DISTRIBUTION", "ENGINE_PACKAGE", "ENGINE_MODULE", "ENGINE_VERSION", "UNAVAILABLE_REASONS",
             "INSTALL_REMEDIATION", "NOT_RECORDED", "NOT_FILES", "UNRECORDED", "RESTART", "UNBOUND", "RESTART_REMEDY",
             "IMPORT_REMEDY", "READ_REMEDY", "BINDING_ATTRIBUTE", "RECORD_HASHES", "ABSENT_RECORD_ERRORS", "LOCATING_ERRORS"):
    CASES.constant(name)
CASES.exclude("IMPORTABLE_SUFFIXES", "effectful: the extension-module suffixes of the running interpreter's build, which differ by platform; nothing is read, and no category names a platform-dependent constant")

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
EFFECT = "effectful: begins by asking importlib.metadata for the installed distribution, which scans sys.path and reads the file system"
CASES.exclude("packet_validator", EFFECT)
CASES.exclude("engine_identity", EFFECT)
CASES.exclude("validate_context_packet", EFFECT)
for name in ("_package_root", "_record_text", "_recorded_rows", "_verified_files", "_verified_engine"):
    CASES.unreached(f"def {name}(", "effectful: reads the installed distribution's metadata, RECORD and package files")
CASES.unreached("def _check_loaded(", "effectful: resolves the location of every engine module the process has imported")
CASES.unreached("def _check_bound(", "stateful: reads which engine modules the process has imported and the bindings kept on them")

# ----------------------------------------------------------------------------- pure helpers
# Each of these computes on its arguments alone and is called only from the readers above, so each has vectors of its own.
# ``_within`` resolves a directory on the file system unless the caller already knows it: every vector hands it the
# resolved directory, and the two statements that resolve one are declared unreached.
CASES.unreached("directory = os.path.realpath(parent)", "effectful: resolves a path on the file system, which a vector avoids by handing in the resolved directory")
CASES.unreached("directory = resolved[parent] = os.path.realpath(parent)", "effectful: resolves a path on the file system, which a vector avoids by handing in the resolved directory")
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
              message="expected str, bytes or os.PathLike object, not int", guard="os.path.dirname(location)",
              beyond="effectful: a call that hands in no resolved directory resolves one on the file system, so no guard is removed")
CASES.refusal("_within", "resolved-that-is-not-a-mapping", args=["/a/b", "/a/b/m.py", []], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard="resolved.get(parent)",
              beyond="effectful: a call that hands in no resolved directory resolves one on the file system, so no guard is removed")
CASES.refusal("_within", "a-root-that-is-not-text", args=[None, "/a/b/m.py", {"/a/b": "/a/b"}],
              raises="builtins.TypeError", message="unsupported operand type(s) for +: 'NoneType' and 'str'", guard="root + os.sep",
              beyond="effectful: a call that hands in no resolved directory resolves one on the file system, so no guard is removed")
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
