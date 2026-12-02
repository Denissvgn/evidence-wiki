"""Conformance cases for ``_handoff_signature``: inputs and the intended outcome of each.

Signing and verifying a handoff block are pure functions of the block, the signature and
the secret. A value case names no value; capture stores what the basis returns. A refusal
case names the class reference and message it expects and, as ``guard``, the expression
or statement of the stem the exception comes from. The function that reads the secret
from the environment or the project directory is excluded, and the one that calls it is
covered only up to the point where it does. Signatures a case needs as input are
built here with ``hmac`` from the bytes the stem documents, never copied from a vector.
Comments say why an input was chosen.
"""

import hashlib
import hmac
import json
from pathlib import Path

from tests._conformance_cases import Cases

CASES = Cases("_handoff_signature")

FIELDS = ("task_id", "requested_by", "chain_run_id")
HANDOFF = {"task_id": "task-1", "requested_by": "alice", "chain_run_id": "run-9"}
SECRET = "s3cret"
INVALID = "HANDOFF_SIGNATURE_INVALID"
FAILED = "Handoff signature verification failed."
HAS_NO_GET = "'{}' object has no attribute 'get'"
GET_CALL = "handoff.get(field)"
SIGN = "expected = sign_handoff(handoff, secret)"
COMPARE = "hmac.compare_digest(signature, expected)"
ENCODE_SECRET = 'secret.encode("utf-8")'


def signed(handoff, secret):
    """The signature the stem documents, built from the standard library alone."""
    values = {field: handoff.get(field, "") if isinstance(handoff.get(field), str) else "" for field in FIELDS}
    payload = json.dumps(values, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    return "hmac-sha256:" + hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


GOOD = signed(HANDOFF, SECRET)

# ----------------------------------------------------------------------------- constants
for name in ("HANDOFF_FIELDS", "ENV_SECRET_NAME", "SIDECAR_SECRET_NAME", "SIGNATURE_PREFIX", "HANDOFF_SIGNATURE_INVALID",
             "STATUS_VERIFIED", "STATUS_INVALID", "STATUS_UNSIGNED", "STATUS_UNCONFIGURED"):
    CASES.constant(name)

# ----------------------------------------------------------------------------- HandoffSignatureVerification
CASES.value("HandoffSignatureVerification", "status-only", args=["verified"])
CASES.value("HandoffSignatureVerification", "every-field", args=["invalid", INVALID, FAILED, {"b": 1, "a": [2]}])
CASES.value("HandoffSignatureVerification", "fields-by-keyword",
            kwargs={"status": "unsigned", "details": {}, "message": "m", "error_code": None})
CASES.value("HandoffSignatureVerification", "empty-details", args=["unconfigured", None, None, {}])
CASES.value("HandoffSignatureVerification", "fields-are-not-checked", args=[None, 7, b"x", [1]])

# ----------------------------------------------------------------------------- canonical_handoff_payload
CASES.value("canonical_handoff_payload", "all-three-fields", args=[HANDOFF])
CASES.value("canonical_handoff_payload", "empty-dict", args=[{}])
CASES.value("canonical_handoff_payload", "fixed-field-order", args=[
    {"chain_run_id": "run-9", "requested_by": "alice", "task_id": "task-1"}])
CASES.value("canonical_handoff_payload", "field-order-in-the-dict-is-not-an-input", args=[
    {"requested_by": "alice", "task_id": "task-1", "chain_run_id": "run-9"}])
CASES.value("canonical_handoff_payload", "extra-keys-are-ignored", args=[{**HANDOFF, "extra": "x", "handoff_signature": "y"}])
CASES.value("canonical_handoff_payload", "one-field-only", args=[{"requested_by": "alice"}])
CASES.value("canonical_handoff_payload", "empty-strings", args=[{"task_id": "", "requested_by": "", "chain_run_id": ""}])
# A field that is not exactly a string counts as an empty one.
for slug, other in (("int", 7), ("float", 1.5), ("bool", True), ("none", None), ("list", ["a"]), ("dict", {"a": 1}),
                    ("bytes", b"abc"), ("tuple", ("a",))):
    CASES.value("canonical_handoff_payload", f"field-of-type-{slug}-becomes-empty",
                args=[{"task_id": other, "requested_by": "alice", "chain_run_id": "run-9"}])
CASES.value("canonical_handoff_payload", "non-string-and-string-fields-mixed", args=[{"task_id": 1, "requested_by": "a", "chain_run_id": None}])
CASES.value("canonical_handoff_payload", "non-ascii-is-escaped", args=[{"task_id": "café", "requested_by": "日本", "chain_run_id": "é"}])
CASES.value("canonical_handoff_payload", "astral-character-is-a-surrogate-pair", args=[{"task_id": "\U0001f600"}])
CASES.value("canonical_handoff_payload", "lone-surrogate-is-escaped-not-refused", args=[{"task_id": "\ud800", "requested_by": "\udfff"}])
CASES.value("canonical_handoff_payload", "lf", args=[{"task_id": "a\nb"}])
CASES.value("canonical_handoff_payload", "cr", args=[{"task_id": "a\rb"}])
CASES.value("canonical_handoff_payload", "crlf", args=[{"task_id": "a\r\nb"}])
CASES.value("canonical_handoff_payload", "tab-and-controls", args=[{"task_id": "a\tb\x00\x1f\x7f", "requested_by": "\b\f"}])
CASES.value("canonical_handoff_payload", "line-and-paragraph-separator", args=[{"task_id": "  "}])
CASES.value("canonical_handoff_payload", "quote-and-backslash", args=[{"task_id": 'a"b\\c/d'}])
CASES.value("canonical_handoff_payload", "escape-looking-text", args=[{"task_id": "\\u00e9"}])
CASES.value("canonical_handoff_payload", "no-spaces-after-separators", args=[{"task_id": "a b", "requested_by": "c, d", "chain_run_id": "e: f"}])
CASES.value("canonical_handoff_payload", "long-values", args=[{"task_id": "x" * 100_000, "requested_by": "y" * 10}])
CASES.value("canonical_handoff_payload", "values-keep-surrounding-whitespace", args=[{"task_id": " a ", "requested_by": "\ta\n"}])
CASES.value("canonical_handoff_payload", "argument-is-left-alone", args=[{"chain_run_id": "c", "extra": [1], "task_id": 3}])
for slug, other, kind in (("none", None, "NoneType"), ("list", ["task_id"], "list"), ("string", "task_id", "str"),
                          ("int", 5, "int"), ("tuple", (), "tuple"), ("bytes", b"x", "bytes")):
    CASES.refusal("canonical_handoff_payload", f"not-a-dict-{slug}", args=[other], raises="builtins.AttributeError",
                  message=HAS_NO_GET.format(kind), guard=GET_CALL)

# ----------------------------------------------------------------------------- sign_handoff
CASES.value("sign_handoff", "documented-example", args=[HANDOFF, SECRET])
CASES.value("sign_handoff", "empty-secret", args=[HANDOFF, ""])
CASES.value("sign_handoff", "empty-handoff", args=[{}, SECRET])
CASES.value("sign_handoff", "empty-handoff-empty-secret", args=[{}, ""])
CASES.value("sign_handoff", "keyword-arguments", kwargs={"handoff": HANDOFF, "secret": SECRET})
CASES.value("sign_handoff", "extra-keys-do-not-change-it", args=[{**HANDOFF, "extra": "x"}, SECRET])
CASES.value("sign_handoff", "non-string-field-signs-as-empty", args=[{**HANDOFF, "task_id": 5}, SECRET])
CASES.value("sign_handoff", "task-id-changed", args=[{**HANDOFF, "task_id": "task-2"}, SECRET])
CASES.value("sign_handoff", "requested-by-changed", args=[{**HANDOFF, "requested_by": "bob"}, SECRET])
CASES.value("sign_handoff", "chain-run-id-changed", args=[{**HANDOFF, "chain_run_id": "run-10"}, SECRET])
CASES.value("sign_handoff", "secret-changed", args=[HANDOFF, "S3cret"])
# HMAC hashes a key longer than its 64-byte block: pin the key lengths on each side of that edge.
CASES.value("sign_handoff", "secret-at-block-size-minus-one", args=[HANDOFF, "k" * 63])
CASES.value("sign_handoff", "secret-at-block-size", args=[HANDOFF, "k" * 64])
CASES.value("sign_handoff", "secret-over-block-size", args=[HANDOFF, "k" * 65])
CASES.value("sign_handoff", "secret-much-longer-than-block", args=[HANDOFF, "k" * 100_000])
CASES.value("sign_handoff", "secret-non-ascii", args=[HANDOFF, "sécrét-日本-\U0001f600"])
CASES.value("sign_handoff", "secret-bytes-are-counted-not-characters", args=[HANDOFF, "é" * 33])
CASES.value("sign_handoff", "secret-with-crlf", args=[HANDOFF, "a\r\nb"])
CASES.value("sign_handoff", "secret-with-lf", args=[HANDOFF, "a\nb"])
CASES.value("sign_handoff", "secret-with-cr-and-tab", args=[HANDOFF, "a\rb\tc"])
CASES.value("sign_handoff", "secret-surrounding-whitespace-is-kept", args=[HANDOFF, " s3cret\n"])
CASES.value("sign_handoff", "secret-nul", args=[HANDOFF, "\x00"])
CASES.value("sign_handoff", "handoff-non-ascii", args=[{"task_id": "café", "requested_by": "日本", "chain_run_id": "\U0001f600"}, SECRET])
CASES.value("sign_handoff", "handoff-lone-surrogate", args=[{"task_id": "\ud800"}, SECRET])
CASES.value("sign_handoff", "handoff-crlf-values", args=[{"task_id": "a\r\nb", "requested_by": "c\rd", "chain_run_id": "e\nf"}, SECRET])
CASES.refusal("sign_handoff", "secret-lone-surrogate", args=[HANDOFF, "\ud800"], raises="builtins.UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\ud800' in position 0: surrogates not allowed",
              guard=ENCODE_SECRET)
CASES.refusal("sign_handoff", "secret-lone-surrogate-after-text", args=[HANDOFF, "ab\udfff"],
              raises="builtins.UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\udfff' in position 2: surrogates not allowed",
              guard=ENCODE_SECRET)
for slug, secret, kind in (("bytes", b"k", "bytes"), ("none", None, "NoneType"), ("int", 5, "int"), ("list", ["k"], "list")):
    CASES.refusal("sign_handoff", f"secret-{slug}", args=[HANDOFF, secret], raises="builtins.AttributeError",
                  message=f"'{kind}' object has no attribute 'encode'", guard=ENCODE_SECRET)
CASES.refusal("sign_handoff", "handoff-none", args=[None, SECRET], raises="builtins.AttributeError",
              message=HAS_NO_GET.format("NoneType"), guard=GET_CALL)
CASES.refusal("sign_handoff", "handoff-list", args=[[HANDOFF], SECRET], raises="builtins.AttributeError",
              message=HAS_NO_GET.format("list"), guard=GET_CALL)

# ----------------------------------------------------------------------------- signature_details
for status in ("verified", "invalid", "unsigned", "unconfigured"):
    for present in (True, False):
        for configured in (True, False):
            CASES.value("signature_details", f"{status}-present-{str(present).lower()}-configured-{str(configured).lower()}",
                        args=[status], kwargs={"signature_present": present, "configured": configured})
CASES.value("signature_details", "empty-status", args=[""], kwargs={"signature_present": False, "configured": False})
CASES.value("signature_details", "status-kept-verbatim", args=["a\r\nb é"], kwargs={"signature_present": True, "configured": True})
CASES.value("signature_details", "status-is-not-checked", args=[None], kwargs={"signature_present": True, "configured": False})
CASES.value("signature_details", "flags-are-not-coerced", args=["s"], kwargs={"signature_present": 1, "configured": None})
CASES.value("signature_details", "flags-of-other-types", args=["s"], kwargs={"signature_present": "yes", "configured": [1]})
CASES.value("signature_details", "all-keywords", kwargs={"status": "s", "signature_present": False, "configured": True})
CASES.value("signature_details", "keyword-order-is-not-an-input", kwargs={"configured": True, "signature_present": False, "status": "s"})

# ----------------------------------------------------------------------------- verify_handoff_signature
# No handoff to verify: unconfigured whatever the signature and secret are, with their presence reported.
for slug, empty in (("none", None), ("empty-dict", {})):
    CASES.value("verify_handoff_signature", f"no-handoff-{slug}-nothing-else", args=[empty, None, None])
CASES.value("verify_handoff_signature", "no-handoff-signature-and-secret", args=[None, GOOD, SECRET])
CASES.value("verify_handoff_signature", "no-handoff-signature-only", args=[None, GOOD, None])
CASES.value("verify_handoff_signature", "no-handoff-secret-only", args=[{}, None, SECRET])
CASES.value("verify_handoff_signature", "no-handoff-empty-signature", args=[None, "", SECRET])
CASES.value("verify_handoff_signature", "no-handoff-empty-secret-is-unconfigured", args=[{}, GOOD, ""])
CASES.value("verify_handoff_signature", "no-handoff-non-string-signature", args=[None, 7, SECRET])
CASES.value("verify_handoff_signature", "no-handoff-falsy-non-string-signature", args=[None, 0, SECRET])
# A handoff of only unrelated keys is still a handoff: it is signed as empty values.
CASES.value("verify_handoff_signature", "handoff-with-unrelated-keys-and-no-secret", args=[{"x": 1}, None, None])
# A secret that was never configured.
CASES.value("verify_handoff_signature", "no-secret-no-signature", args=[HANDOFF, None, None])
CASES.value("verify_handoff_signature", "no-secret-with-signature", args=[HANDOFF, GOOD, None])
CASES.value("verify_handoff_signature", "no-secret-empty-signature", args=[HANDOFF, "", None])
# The empty secret is a configured secret (only None is not), so the signature is checked.
CASES.value("verify_handoff_signature", "empty-secret-no-signature", args=[HANDOFF, None, ""])
CASES.value("verify_handoff_signature", "empty-secret-empty-signature", args=[HANDOFF, "", ""])
CASES.value("verify_handoff_signature", "empty-secret-matching-signature", args=[HANDOFF, signed(HANDOFF, ""), ""])
CASES.value("verify_handoff_signature", "empty-secret-wrong-signature", args=[HANDOFF, GOOD, ""])
# A configured secret and no signature: unsigned.
CASES.value("verify_handoff_signature", "unsigned-none", args=[HANDOFF, None, SECRET])
CASES.value("verify_handoff_signature", "unsigned-empty-string", args=[HANDOFF, "", SECRET])
CASES.value("verify_handoff_signature", "unsigned-zero", args=[HANDOFF, 0, SECRET])
CASES.value("verify_handoff_signature", "unsigned-empty-list", args=[HANDOFF, [], SECRET])
CASES.value("verify_handoff_signature", "unsigned-whitespace-is-a-signature", args=[HANDOFF, " ", SECRET])
# Verified.
CASES.value("verify_handoff_signature", "verified", args=[HANDOFF, GOOD, SECRET])
CASES.value("verify_handoff_signature", "verified-keyword-arguments", kwargs={"handoff": HANDOFF, "signature": GOOD, "secret": SECRET})
CASES.value("verify_handoff_signature", "verified-extra-keys-are-not-signed", args=[{**HANDOFF, "extra": "x"}, GOOD, SECRET])
CASES.value("verify_handoff_signature", "verified-field-order-in-the-dict-is-not-an-input", args=[
    {"chain_run_id": "run-9", "task_id": "task-1", "requested_by": "alice"}, GOOD, SECRET])
CASES.value("verify_handoff_signature", "verified-non-string-field-signed-as-empty",
            args=[{**HANDOFF, "task_id": 5}, signed({**HANDOFF, "task_id": ""}, SECRET), SECRET])
CASES.value("verify_handoff_signature", "verified-missing-field-signed-as-empty",
            args=[{"requested_by": "alice"}, signed({}, SECRET), SECRET])
CASES.value("verify_handoff_signature", "verified-non-ascii", args=[
    {"task_id": "café", "requested_by": "日本", "chain_run_id": "\U0001f600"},
    signed({"task_id": "café", "requested_by": "日本", "chain_run_id": "\U0001f600"}, SECRET), SECRET])
CASES.value("verify_handoff_signature", "verified-crlf-values", args=[
    {"task_id": "a\r\nb", "requested_by": "c\rd", "chain_run_id": "e\nf"},
    signed({"task_id": "a\r\nb", "requested_by": "c\rd", "chain_run_id": "e\nf"}, SECRET), SECRET])
CASES.value("verify_handoff_signature", "verified-lone-surrogate-value", args=[{"task_id": "\ud800"}, signed({"task_id": "\ud800"}, SECRET), SECRET])
CASES.value("verify_handoff_signature", "verified-non-ascii-secret", args=[HANDOFF, signed(HANDOFF, "sécrét"), "sécrét"])
CASES.value("verify_handoff_signature", "verified-secret-over-block-size", args=[HANDOFF, signed(HANDOFF, "k" * 65), "k" * 65])
CASES.value("verify_handoff_signature", "verified-secret-with-whitespace", args=[HANDOFF, signed(HANDOFF, " s\n"), " s\n"])
CASES.value("verify_handoff_signature", "verified-empty-handoff-fields", args=[{"x": 1}, signed({}, SECRET), SECRET])
# Invalid: a signature that is present and does not match.
CASES.value("verify_handoff_signature", "invalid-wrong-secret", args=[HANDOFF, GOOD, "other"])
CASES.value("verify_handoff_signature", "invalid-secret-case", args=[HANDOFF, GOOD, "S3CRET"])
CASES.value("verify_handoff_signature", "invalid-secret-surrounding-whitespace", args=[HANDOFF, GOOD, SECRET + "\n"])
CASES.value("verify_handoff_signature", "invalid-task-id-changed", args=[{**HANDOFF, "task_id": "task-2"}, GOOD, SECRET])
CASES.value("verify_handoff_signature", "invalid-requested-by-changed", args=[{**HANDOFF, "requested_by": "bob"}, GOOD, SECRET])
CASES.value("verify_handoff_signature", "invalid-chain-run-id-changed", args=[{**HANDOFF, "chain_run_id": "run-10"}, GOOD, SECRET])
CASES.value("verify_handoff_signature", "invalid-field-removed", args=[{"task_id": "task-1", "requested_by": "alice"}, GOOD, SECRET])
CASES.value("verify_handoff_signature", "invalid-field-swapped", args=[
    {"task_id": "alice", "requested_by": "task-1", "chain_run_id": "run-9"}, GOOD, SECRET])
CASES.value("verify_handoff_signature", "invalid-field-becomes-non-string", args=[{**HANDOFF, "task_id": 5}, GOOD, SECRET])
CASES.value("verify_handoff_signature", "invalid-whitespace-in-value", args=[{**HANDOFF, "task_id": "task-1 "}, GOOD, SECRET])
CASES.value("verify_handoff_signature", "invalid-crlf-versus-lf", args=[
    {"task_id": "a\r\nb"}, signed({"task_id": "a\nb"}, SECRET), SECRET])
CASES.value("verify_handoff_signature", "invalid-uppercase-digest", args=[HANDOFF,"hmac-sha256:" + GOOD[12:].upper(), SECRET])
CASES.value("verify_handoff_signature", "invalid-prefix-missing", args=[HANDOFF, GOOD[12:], SECRET])
CASES.value("verify_handoff_signature", "invalid-prefix-uppercase", args=[HANDOFF, "HMAC-SHA256:" + GOOD[12:], SECRET])
CASES.value("verify_handoff_signature", "invalid-truncated", args=[HANDOFF, GOOD[:-1], SECRET])
CASES.value("verify_handoff_signature", "invalid-extended", args=[HANDOFF, GOOD + "0", SECRET])
CASES.value("verify_handoff_signature", "invalid-last-character-changed", args=[HANDOFF, GOOD[:-1] + ("0" if GOOD[-1] != "0" else "1"), SECRET])
CASES.value("verify_handoff_signature", "invalid-first-digest-character-changed", args=[
    HANDOFF, GOOD[:12] + ("0" if GOOD[12] != "0" else "1") + GOOD[13:], SECRET])
CASES.value("verify_handoff_signature", "invalid-surrounding-whitespace", args=[HANDOFF, GOOD + "\n", SECRET])
CASES.value("verify_handoff_signature", "invalid-leading-whitespace", args=[HANDOFF, " " + GOOD, SECRET])
CASES.value("verify_handoff_signature", "invalid-prefix-only", args=[HANDOFF, "hmac-sha256:", SECRET])
CASES.value("verify_handoff_signature", "invalid-arbitrary-text", args=[HANDOFF, "not a signature", SECRET])
CASES.value("verify_handoff_signature", "invalid-bare-digest-of-another-secret", args=[HANDOFF, signed(HANDOFF, "other")[12:], SECRET])
CASES.value("verify_handoff_signature", "invalid-signature-of-another-handoff", args=[HANDOFF, signed({"task_id": "x"}, SECRET), SECRET])
CASES.value("verify_handoff_signature", "invalid-signature-with-control-characters", args=[HANDOFF, "hmac-sha256:\x00\x1f\x7f", SECRET])
CASES.value("verify_handoff_signature", "invalid-long-signature", args=[HANDOFF, "a" * 100_000, SECRET])
# compare_digest accepts text only when it is ASCII, and refuses text and anything else it cannot compare.
CASES.refusal("verify_handoff_signature", "signature-non-ascii", args=[HANDOFF, "hmac-sha256:é", SECRET],
              raises="builtins.TypeError", message="comparing strings with non-ASCII characters is not supported",
              guard=COMPARE)
CASES.refusal("verify_handoff_signature", "signature-lone-surrogate", args=[HANDOFF, "\ud800", SECRET],
              raises="builtins.TypeError", message="comparing strings with non-ASCII characters is not supported",
              guard=COMPARE)
CASES.refusal("verify_handoff_signature", "signature-bytes", args=[HANDOFF, b"hmac-sha256:", SECRET],
              raises="builtins.TypeError", message="a bytes-like object is required, not 'str'",
              guard=COMPARE)
CASES.refusal("verify_handoff_signature", "signature-int", args=[HANDOFF, 7, SECRET],
              raises="builtins.TypeError", message="unsupported operand types(s) or combination of types: 'int' and 'str'",
              guard=COMPARE)
CASES.refusal("verify_handoff_signature", "signature-list", args=[HANDOFF, ["a"], SECRET],
              raises="builtins.TypeError", message="unsupported operand types(s) or combination of types: 'list' and 'str'",
              guard=COMPARE)
# The secret and handoff are used only once a signature is present, so a bad one is refused there.
for slug, secret, kind in (("bytes", b"k", "bytes"), ("int", 5, "int"), ("list", ["k"], "list")):
    CASES.refusal("verify_handoff_signature", f"secret-{slug}", args=[HANDOFF, GOOD, secret],
                  raises="builtins.AttributeError", message=f"'{kind}' object has no attribute 'encode'", guard=SIGN)
CASES.refusal("verify_handoff_signature", "secret-lone-surrogate", args=[HANDOFF, GOOD, "\ud800"],
              raises="builtins.UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\ud800' in position 0: surrogates not allowed", guard=SIGN)
CASES.refusal("verify_handoff_signature", "handoff-list", args=[[1], GOOD, SECRET], raises="builtins.AttributeError",
              message=HAS_NO_GET.format("list"), guard=SIGN)
CASES.refusal("verify_handoff_signature", "handoff-string", args=["task", GOOD, SECRET], raises="builtins.AttributeError",
              message=HAS_NO_GET.format("str"), guard=SIGN)
CASES.refusal("verify_handoff_signature", "handoff-int", args=[5, GOOD, SECRET], raises="builtins.AttributeError",
              message=HAS_NO_GET.format("int"), guard=SIGN)
# With no signature, a bad secret or handoff is never looked at.
CASES.value("verify_handoff_signature", "unsigned-bad-secret-type-is-not-used", args=[HANDOFF, None, b"k"])
CASES.value("verify_handoff_signature", "unsigned-handoff-list-is-not-used", args=[[1], None, SECRET])
CASES.value("verify_handoff_signature", "unconfigured-handoff-string-is-not-used", args=["task", GOOD, None])

# ----------------------------------------------------------------------------- everything else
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
