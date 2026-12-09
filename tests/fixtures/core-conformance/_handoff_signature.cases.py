"""Conformance cases for ``_handoff_signature``: inputs and the intended outcome of each.

Signing and verifying a handoff block are defined in ``_core_signatures`` and only passed
on here; their vectors are in that stem's file, and the ledger below retires them here.
What remains reads the secret from the environment or the project directory: that
function is excluded, and the one that calls it is covered only up to the point where it
does. A refusal case names the class reference and message it expects and, as ``guard``,
the expression or statement of the stem the exception comes from. Comments say why an
input was chosen.
"""

from pathlib import Path

from tests._conformance_cases import Cases

CASES = Cases("_handoff_signature")

HAS_NO_GET = "'{}' object has no attribute 'get'"

# ----------------------------------------------------------------------------- constants
for name in ("ENV_SECRET_NAME", "SIDECAR_SECRET_NAME"):
    CASES.constant(name)

# ----------------------------------------------------------------------------- project_handoff_verification
# A project that is not a mapping is refused by the first lookups, before the secret is read. Everything else
# goes on to read the secret from the environment and the project directory, which the vectors cannot hold
# still; the directory named here is never opened.
PROJECT_ROOT = Path("/conformance-project-that-is-never-read")
HANDOFF_LOOKUP = 'handoff = project.get("handoff") if isinstance(project.get("handoff"), dict) else None'
SIGNATURE_LOOKUP = 'signature = project.get("handoff_signature") if isinstance(project.get("handoff_signature"), str) else None'
for slug, project, kind in (("none", None, "NoneType"), ("list", [], "list"), ("string", "handoff", "str"),
                            ("int", 5, "int"), ("tuple", (), "tuple"), ("bytes", b"x", "bytes")):
    CASES.refusal("project_handoff_verification", f"project-not-a-mapping-{slug}", args=[PROJECT_ROOT, project],
                  raises="builtins.AttributeError", message=HAS_NO_GET.format(kind), guard=HANDOFF_LOOKUP,
                  beyond="effectful: a project that is a mapping goes on to read the secret from the environment and a file")

# ----------------------------------------------------------------------------- names without vectors
CASES.refusal_only("project_handoff_verification", "every project that is a mapping goes on to read the secret from the environment and a file")
CASES.exclude("handoff_secret", "effectful: reads the secret from an environment variable and from a file in the project directory")
CASES.unreached("return verify_handoff_signature(handoff, signature, handoff_secret(project_root))",
                "effectful: reads the secret through handoff_secret, from the environment and a file in the project directory")
CASES.unreached(SIGNATURE_LOOKUP, "effectful: a project that gets past the handoff lookup is a mapping, and goes on to read the secret")
CASES.exclude("HANDOFF_FIELDS", "defined-in: _core_signatures")
CASES.exclude("SIGNATURE_PREFIX", "defined-in: _core_signatures")
CASES.exclude("HANDOFF_SIGNATURE_INVALID", "defined-in: _core_signatures")
CASES.exclude("STATUS_VERIFIED", "defined-in: _core_signatures")
CASES.exclude("STATUS_INVALID", "defined-in: _core_signatures")
CASES.exclude("STATUS_UNSIGNED", "defined-in: _core_signatures")
CASES.exclude("STATUS_UNCONFIGURED", "defined-in: _core_signatures")
CASES.exclude("HandoffSignatureVerification", "defined-in: _core_signatures")
CASES.exclude("canonical_handoff_payload", "defined-in: _core_signatures")
CASES.exclude("sign_handoff", "defined-in: _core_signatures")
CASES.exclude("signature_details", "defined-in: _core_signatures")
CASES.exclude("verify_handoff_signature", "defined-in: _core_signatures")

# ----------------------------------------------------------------------------- ledger
# The signing and verification code moved to _core_signatures. Its vectors went with it, under the same ids.
MOVED = "moved to _core_signatures with the code it covers"
for vector_id in (
    "HANDOFF_FIELDS:value",
    "SIGNATURE_PREFIX:value",
    "HANDOFF_SIGNATURE_INVALID:value",
    "STATUS_VERIFIED:value",
    "STATUS_INVALID:value",
    "STATUS_UNSIGNED:value",
    "STATUS_UNCONFIGURED:value",
    "HandoffSignatureVerification:status-only",
    "HandoffSignatureVerification:every-field",
    "HandoffSignatureVerification:fields-by-keyword",
    "HandoffSignatureVerification:empty-details",
    "HandoffSignatureVerification:fields-are-not-checked",
    "canonical_handoff_payload:all-three-fields",
    "canonical_handoff_payload:empty-dict",
    "canonical_handoff_payload:fixed-field-order",
    "canonical_handoff_payload:field-order-in-the-dict-is-not-an-input",
    "canonical_handoff_payload:extra-keys-are-ignored",
    "canonical_handoff_payload:one-field-only",
    "canonical_handoff_payload:empty-strings",
    "canonical_handoff_payload:field-of-type-int-becomes-empty",
    "canonical_handoff_payload:field-of-type-float-becomes-empty",
    "canonical_handoff_payload:field-of-type-bool-becomes-empty",
    "canonical_handoff_payload:field-of-type-none-becomes-empty",
    "canonical_handoff_payload:field-of-type-list-becomes-empty",
    "canonical_handoff_payload:field-of-type-dict-becomes-empty",
    "canonical_handoff_payload:field-of-type-bytes-becomes-empty",
    "canonical_handoff_payload:field-of-type-tuple-becomes-empty",
    "canonical_handoff_payload:non-string-and-string-fields-mixed",
    "canonical_handoff_payload:non-ascii-is-escaped",
    "canonical_handoff_payload:astral-character-is-a-surrogate-pair",
    "canonical_handoff_payload:lone-surrogate-is-escaped-not-refused",
    "canonical_handoff_payload:lf",
    "canonical_handoff_payload:cr",
    "canonical_handoff_payload:crlf",
    "canonical_handoff_payload:tab-and-controls",
    "canonical_handoff_payload:line-and-paragraph-separator",
    "canonical_handoff_payload:quote-and-backslash",
    "canonical_handoff_payload:escape-looking-text",
    "canonical_handoff_payload:no-spaces-after-separators",
    "canonical_handoff_payload:repeated-character-values",
    "canonical_handoff_payload:values-keep-surrounding-whitespace",
    "canonical_handoff_payload:argument-is-left-alone",
    "canonical_handoff_payload:not-a-dict-none",
    "canonical_handoff_payload:not-a-dict-list",
    "canonical_handoff_payload:not-a-dict-string",
    "canonical_handoff_payload:not-a-dict-int",
    "canonical_handoff_payload:not-a-dict-tuple",
    "canonical_handoff_payload:not-a-dict-bytes",
    "sign_handoff:documented-example",
    "sign_handoff:empty-secret",
    "sign_handoff:empty-handoff",
    "sign_handoff:empty-handoff-empty-secret",
    "sign_handoff:keyword-arguments",
    "sign_handoff:extra-keys-do-not-change-it",
    "sign_handoff:non-string-field-signs-as-empty",
    "sign_handoff:task-id-changed",
    "sign_handoff:requested-by-changed",
    "sign_handoff:chain-run-id-changed",
    "sign_handoff:secret-changed",
    "sign_handoff:secret-at-block-size-minus-one",
    "sign_handoff:secret-at-block-size",
    "sign_handoff:secret-over-block-size",
    "sign_handoff:secret-much-longer-than-block",
    "sign_handoff:secret-non-ascii",
    "sign_handoff:secret-bytes-are-counted-not-characters",
    "sign_handoff:secret-with-crlf",
    "sign_handoff:secret-with-lf",
    "sign_handoff:secret-with-cr-and-tab",
    "sign_handoff:secret-surrounding-whitespace-is-kept",
    "sign_handoff:secret-nul",
    "sign_handoff:handoff-non-ascii",
    "sign_handoff:handoff-lone-surrogate",
    "sign_handoff:handoff-crlf-values",
    "sign_handoff:secret-lone-surrogate",
    "sign_handoff:secret-lone-surrogate-after-text",
    "sign_handoff:secret-bytes",
    "sign_handoff:secret-none",
    "sign_handoff:secret-int",
    "sign_handoff:secret-list",
    "sign_handoff:handoff-none",
    "sign_handoff:handoff-list",
    "signature_details:verified-present-true-configured-true",
    "signature_details:verified-present-true-configured-false",
    "signature_details:verified-present-false-configured-true",
    "signature_details:verified-present-false-configured-false",
    "signature_details:invalid-present-true-configured-true",
    "signature_details:invalid-present-true-configured-false",
    "signature_details:invalid-present-false-configured-true",
    "signature_details:invalid-present-false-configured-false",
    "signature_details:unsigned-present-true-configured-true",
    "signature_details:unsigned-present-true-configured-false",
    "signature_details:unsigned-present-false-configured-true",
    "signature_details:unsigned-present-false-configured-false",
    "signature_details:unconfigured-present-true-configured-true",
    "signature_details:unconfigured-present-true-configured-false",
    "signature_details:unconfigured-present-false-configured-true",
    "signature_details:unconfigured-present-false-configured-false",
    "signature_details:empty-status",
    "signature_details:status-kept-verbatim",
    "signature_details:status-is-not-checked",
    "signature_details:flags-are-not-coerced",
    "signature_details:flags-of-other-types",
    "signature_details:all-keywords",
    "signature_details:keyword-order-is-not-an-input",
    "verify_handoff_signature:no-handoff-none-nothing-else",
    "verify_handoff_signature:no-handoff-empty-dict-nothing-else",
    "verify_handoff_signature:no-handoff-signature-and-secret",
    "verify_handoff_signature:no-handoff-signature-only",
    "verify_handoff_signature:no-handoff-secret-only",
    "verify_handoff_signature:no-handoff-empty-signature",
    "verify_handoff_signature:no-handoff-empty-secret-is-unconfigured",
    "verify_handoff_signature:no-handoff-non-string-signature",
    "verify_handoff_signature:no-handoff-falsy-non-string-signature",
    "verify_handoff_signature:handoff-with-unrelated-keys-and-no-secret",
    "verify_handoff_signature:no-secret-no-signature",
    "verify_handoff_signature:no-secret-with-signature",
    "verify_handoff_signature:no-secret-empty-signature",
    "verify_handoff_signature:empty-secret-no-signature",
    "verify_handoff_signature:empty-secret-empty-signature",
    "verify_handoff_signature:empty-secret-matching-signature",
    "verify_handoff_signature:empty-secret-wrong-signature",
    "verify_handoff_signature:unsigned-none",
    "verify_handoff_signature:unsigned-empty-string",
    "verify_handoff_signature:unsigned-zero",
    "verify_handoff_signature:unsigned-empty-list",
    "verify_handoff_signature:unsigned-whitespace-is-a-signature",
    "verify_handoff_signature:verified",
    "verify_handoff_signature:verified-keyword-arguments",
    "verify_handoff_signature:verified-extra-keys-are-not-signed",
    "verify_handoff_signature:verified-field-order-in-the-dict-is-not-an-input",
    "verify_handoff_signature:verified-non-string-field-signed-as-empty",
    "verify_handoff_signature:verified-missing-field-signed-as-empty",
    "verify_handoff_signature:verified-non-ascii",
    "verify_handoff_signature:verified-crlf-values",
    "verify_handoff_signature:verified-lone-surrogate-value",
    "verify_handoff_signature:verified-non-ascii-secret",
    "verify_handoff_signature:verified-secret-over-block-size",
    "verify_handoff_signature:verified-secret-with-whitespace",
    "verify_handoff_signature:verified-empty-handoff-fields",
    "verify_handoff_signature:invalid-wrong-secret",
    "verify_handoff_signature:invalid-secret-case",
    "verify_handoff_signature:invalid-secret-surrounding-whitespace",
    "verify_handoff_signature:invalid-task-id-changed",
    "verify_handoff_signature:invalid-requested-by-changed",
    "verify_handoff_signature:invalid-chain-run-id-changed",
    "verify_handoff_signature:invalid-field-removed",
    "verify_handoff_signature:invalid-field-swapped",
    "verify_handoff_signature:invalid-field-becomes-non-string",
    "verify_handoff_signature:invalid-whitespace-in-value",
    "verify_handoff_signature:invalid-crlf-versus-lf",
    "verify_handoff_signature:invalid-uppercase-digest",
    "verify_handoff_signature:invalid-prefix-missing",
    "verify_handoff_signature:invalid-prefix-uppercase",
    "verify_handoff_signature:invalid-truncated",
    "verify_handoff_signature:invalid-extended",
    "verify_handoff_signature:invalid-last-character-changed",
    "verify_handoff_signature:invalid-first-digest-character-changed",
    "verify_handoff_signature:invalid-surrounding-whitespace",
    "verify_handoff_signature:invalid-leading-whitespace",
    "verify_handoff_signature:invalid-prefix-only",
    "verify_handoff_signature:invalid-arbitrary-text",
    "verify_handoff_signature:invalid-bare-digest-of-another-secret",
    "verify_handoff_signature:invalid-signature-of-another-handoff",
    "verify_handoff_signature:invalid-signature-with-control-characters",
    "verify_handoff_signature:invalid-long-signature",
    "verify_handoff_signature:signature-non-ascii",
    "verify_handoff_signature:signature-lone-surrogate",
    "verify_handoff_signature:signature-bytes",
    "verify_handoff_signature:signature-int",
    "verify_handoff_signature:signature-list",
    "verify_handoff_signature:secret-bytes",
    "verify_handoff_signature:secret-int",
    "verify_handoff_signature:secret-list",
    "verify_handoff_signature:secret-lone-surrogate",
    "verify_handoff_signature:handoff-list",
    "verify_handoff_signature:handoff-string",
    "verify_handoff_signature:handoff-int",
    "verify_handoff_signature:unsigned-bad-secret-type-is-not-used",
    "verify_handoff_signature:unsigned-handoff-list-is-not-used",
    "verify_handoff_signature:unconfigured-handoff-string-is-not-used",
):
    CASES.retire(vector_id, MOVED)
