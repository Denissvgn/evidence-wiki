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
             "IMPORT_REMEDY", "READ_REMEDY", "BINDING_ATTRIBUTE", "RECORD_HASHES"):
    CASES.constant(name)
CASES.exclude("IMPORTABLE_SUFFIXES", "effectful: the extension-module suffixes of the running interpreter's build, which differ by platform")
CASES.exclude("ABSENT_RECORD_ERRORS", "unencodable: a tuple of exception classes")
CASES.exclude("LOCATING_ERRORS", "unencodable: a tuple of exception classes")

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
# Pure helpers: each is called only from the readers above, so no vector reaches them.
CASES.unreached("def _within(", "excluded: _package_root, which reads the installed distribution")
CASES.unreached("def _unrecorded_walk_error(", "excluded: _verified_files, which reads the installed distribution")
CASES.unreached("def _code_mismatch(", "excluded: _package_root, which reads the installed distribution")
CASES.unreached("def _unreadable(", "excluded: _recorded_rows, which reads the installed distribution")
CASES.unreached("def _failure(", "excluded: _unreadable, which _recorded_rows uses")
