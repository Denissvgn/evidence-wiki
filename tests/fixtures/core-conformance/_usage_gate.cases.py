"""Conformance cases for ``_usage_gate``: inputs and the intended outcome of each.

The stem decides what a source may be used for from the declarations in its documents.
Its pure part -- reading claims out of documents, the market-authority test, the refusal
object, the name of a normalized file, the scan of captured bytes for declarations -- is
covered completely. The part that reads the workspace, the host state directory or an
active capture scope is covered only up to the point where it does, which is how the
README prescribes handling a function that checks its arguments and then reads.

``claims`` also reads ``CLAIM_KEYS``, which the stem imports from ``_evidence_usage`` and
does not define, so it is not listed here: ``claims`` vectors observe its content, one
key present at a time, all of them, and none. ``bytes_have_claims`` observes the same set
and the two market markers through bytes.

``configured`` (from ``_evidence_usage``) is true without reading anything when the
configuration names ``evidence_usage``; otherwise it reads the host state directory from
the environment. Vectors for the functions that call it therefore use a configuration
that names ``evidence_usage`` (or one that is not a container, which refuses first), and
no vector reaches the environment read. A refusal case names the real guard and the
call that decides. Comments say why an input was chosen.
"""

from pathlib import Path

from tests._conformance_cases import Cases

CASES = Cases("_usage_gate")

D1 = "sha256:" + "a" * 64
D2 = "sha256:" + "b" * 64
ROOT = Path("conformance-root-that-is-never-read")
HOST = {"evidence_usage": {"state_id": "host"}}
REFUSED = "The requested evidence use is not authorized."
NOT_ITERABLE = "'{}' object is not iterable"
NO_GET = "'{}' object has no attribute 'get'"
UNSAFE = "unsafe_artifact_path"

# One whole expression of the stem per refusal: where it is refused.
DOCUMENTS_LOOP = ("documents", 3)  # ``for document in documents`` in documents_with_metadata
DOCUMENTS_CALL = ("documents_with_metadata(documents)", 1)  # the loop header of ``claims``
USES_LOOP = ("uses", 2)  # ``for use in uses`` in claims
USE_KEY = 'use + "_eligible"'
CONFIGURED_GATE = ("configured(config)", 4)  # require_host_intake
CONFIGURED_EXPORT = ("configured(config)", 5)  # require_legacy_export
NOT_CAPTURED = "not captured_config(config)"
CONFIGURED_ORIGINAL = ("configured(config)", 6)  # original_artifacts
CLAIMS_CALL = "claims(documents, uses)"
UNREADABLE_DATA = ("any(key.encode() in data for key in markers)", 2)  # the except block of bytes_have_claims
UNREADABLE_PRE = ("any(key.encode() in data for key in markers)", 1)  # a manifest-less frontmatter block
UNSAFE_MANIFEST = "artifact_path(manifest)"
UNSAFE_NORMALIZED = "artifact_path(normalized)"


# ----------------------------------------------------------------------------- documents_with_metadata
CASES.value("documents_with_metadata", "empty", args=[[]])
CASES.value("documents_with_metadata", "one-plain-document", args=[[{"a": 1}]])
CASES.value("documents_with_metadata", "empty-document", args=[[{}]])
CASES.value("documents_with_metadata", "metadata-follows-its-document", args=[[{"metadata": {"m": 1}, "d": 1}]])
CASES.value("documents_with_metadata", "provenance-follows-its-document", args=[[{"provenance": {"p": 1}}]])
CASES.value("documents_with_metadata", "metadata-before-provenance-whatever-the-key-order",
            args=[[{"provenance": {"p": 1}, "metadata": {"m": 1}}]])
CASES.value("documents_with_metadata", "each-document-then-its-own-blocks",
            args=[[{"id": 1, "metadata": {"m": 1}}, {"id": 2, "provenance": {"p": 2}}, {"id": 3}]])
CASES.value("documents_with_metadata", "empty-blocks-are-dicts-too", args=[[{"metadata": {}, "provenance": {}}]])
# Only a dict is a block: every other value is left out, and so is a block of a block.
for slug, block in (("none", None), ("list", [1]), ("string", "metadata"), ("int", 5), ("true", True), ("tuple", ()),
                    ("bytes", b"x"), ("set", {1})):
    CASES.value("documents_with_metadata", f"metadata-of-type-{slug}-is-left-out", args=[[{"metadata": block, "k": 1}]])
CASES.value("documents_with_metadata", "block-of-a-block-is-not-followed",
            args=[[{"metadata": {"metadata": {"deep": 1}, "provenance": {"deep": 2}}}]])
# Only a dict is a document: the other items are skipped, whatever they hold.
for slug, item in (("none", None), ("list", [{"metadata": {"m": 1}}]), ("string", "metadata"), ("int", 0),
                   ("false", False), ("tuple", ({"a": 1},)), ("bytes", b"{}"), ("float", 1.5)):
    CASES.value("documents_with_metadata", f"item-of-type-{slug}-is-skipped", args=[[item, {"after": 1}]])
CASES.value("documents_with_metadata", "non-ascii-and-surrogate-keys",
            args=[[{"é": 1, "\ud800": 2, "metadata": {"日本": 3, "\U0001f600": 4}}]])
CASES.value("documents_with_metadata", "cr-lf-tab-keys", args=[[{"a\r\nb": 1, "t\t": 2, "metadata": {"l\n": 3}}]])
# The argument is only iterated: other iterables work, and what they yield is filtered the same way.
CASES.value("documents_with_metadata", "tuple-argument", args=[({"a": 1}, {"provenance": {"p": 1}})])
CASES.value("documents_with_metadata", "set-argument-of-frozensets", args=[{frozenset({1}), frozenset({2})}])
CASES.value("documents_with_metadata", "string-argument-yields-no-document", args=["abc"])
CASES.value("documents_with_metadata", "dict-argument-iterates-its-keys", args=[{"metadata": 1, "b": 2}])
CASES.value("documents_with_metadata", "bytes-argument-yields-ints", args=[b"ab"])
for slug, argument, kind in (("none", None, "NoneType"), ("int", 5, "int"), ("float", 1.5, "float")):
    CASES.refusal("documents_with_metadata", f"argument-not-iterable-{slug}", args=[argument], raises="builtins.TypeError",
                  message=NOT_ITERABLE.format(kind), guard=DOCUMENTS_LOOP)

# ----------------------------------------------------------------------------- requires_authority
CASES.value("requires_authority", "no-documents", args=[[]])
CASES.value("requires_authority", "plain-document", args=[[{"id": "a"}]])
CASES.value("requires_authority", "kind-market-evidence", args=[[{"kind": "market_evidence"}]])
CASES.value("requires_authority", "market-profile-key", args=[[{"market_profile": "market_evidence/v1"}]])
CASES.value("requires_authority", "market-evidence-key", args=[[{"market_evidence": {}}]])
CASES.value("requires_authority", "market-profile-key-with-falsy-value", args=[[{"market_profile": None}]])
CASES.value("requires_authority", "market-evidence-key-with-falsy-value", args=[[{"market_evidence": 0}]])
CASES.value("requires_authority", "kind-is-another-kind", args=[[{"kind": "codebase_architecture"}]])
CASES.value("requires_authority", "kind-differs-in-case", args=[[{"kind": "Market_Evidence"}]])
CASES.value("requires_authority", "kind-with-a-trailing-space", args=[[{"kind": "market_evidence "}]])
CASES.value("requires_authority", "kind-is-a-list", args=[[{"kind": ["market_evidence"]}]])
CASES.value("requires_authority", "kind-is-none", args=[[{"kind": None}]])
CASES.value("requires_authority", "market-key-in-metadata", args=[[{"metadata": {"market_profile": "x"}}]])
CASES.value("requires_authority", "market-key-in-provenance", args=[[{"provenance": {"market_evidence": 1}}]])
CASES.value("requires_authority", "kind-in-metadata", args=[[{"metadata": {"kind": "market_evidence"}}]])
CASES.value("requires_authority", "kind-in-provenance", args=[[{"provenance": {"kind": "market_evidence"}}]])
CASES.value("requires_authority", "market-key-in-a-block-of-a-block", args=[[{"metadata": {"metadata": {"market_profile": 1}}}]])
CASES.value("requires_authority", "market-key-in-the-second-document", args=[[{"id": 1}, {"kind": "market_evidence"}]])
CASES.value("requires_authority", "market-key-in-a-skipped-item", args=[[["market_profile"], "market_evidence", None]])
CASES.value("requires_authority", "metadata-is-not-a-dict", args=[[{"metadata": ["market_profile"], "provenance": "market_evidence"}]])
CASES.value("requires_authority", "usage-claims-are-not-market-claims",
            args=[[{"usage_revision_id": D1, "retrieval_eligible": True, "usage_policy": "x"}]])
CASES.value("requires_authority", "tuple-argument", args=[({"kind": "market_evidence"},)])
CASES.value("requires_authority", "empty-string-argument", args=[""])
for slug, argument, kind in (("none", None, "NoneType"), ("int", 5, "int")):
    CASES.refusal("requires_authority", f"argument-not-iterable-{slug}", args=[argument], raises="builtins.TypeError",
                  message=NOT_ITERABLE.format(kind), guard=("documents_with_metadata(documents)", 2))

# ----------------------------------------------------------------------------- claims
# What a call returns: the sorted reasons, the revision claimed (or None), and whether any claim key was present.
CASES.value("claims", "no-documents-no-uses", args=[[], []])
CASES.value("claims", "no-documents", args=[[], ["retrieval"]])
CASES.value("claims", "document-without-claims", args=[[{"id": "a"}], ["retrieval"]])
CASES.value("claims", "no-uses-still-sees-presence", args=[[{"retrieval_eligible": False}], []])
# CLAIM_KEYS, one key at a time: it makes the claim present and nothing else follows from it when the value is fine.
CASES.value("claims", "key-usage-revision-id-valid", args=[[{"usage_revision_id": D1}], ["retrieval"]])
CASES.value("claims", "key-retrieval-eligible-true", args=[[{"retrieval_eligible": True}], ["retrieval"]])
CASES.value("claims", "key-training-eligible-true-use-not-asked", args=[[{"training_eligible": True}], ["retrieval"]])
CASES.value("claims", "key-training-eligible-false-use-not-asked", args=[[{"training_eligible": False}], ["retrieval"]])
CASES.value("claims", "key-training-eligible-non-bool-use-not-asked", args=[[{"training_eligible": "yes"}], ["retrieval"]])
CASES.value("claims", "key-export-eligible-true-use-not-asked", args=[[{"export_eligible": True}], ["retrieval"]])
CASES.value("claims", "key-export-eligible-false-use-not-asked", args=[[{"export_eligible": False}], ["retrieval"]])
CASES.value("claims", "key-usage-policy", args=[[{"usage_policy": "open"}], ["retrieval"]])
CASES.value("claims", "all-five-keys-together",
            args=[[{"usage_revision_id": D1, "retrieval_eligible": True, "training_eligible": True,
                    "export_eligible": True, "usage_policy": "p"}], ["retrieval", "training", "export"]])
CASES.value("claims", "no-claim-key-present-but-look-alikes",
            args=[[{"usage_revision": D1, "retrieval_eligible_": True, "Usage_Policy": "x", "export-eligible": False,
                    "eligible": False, "usage": 1}], ["retrieval"]])
# A use is asked for through ``<use>_eligible``: only True passes; False and everything else is a different reason.
CASES.value("claims", "true-passes", args=[[{"retrieval_eligible": True}], ["retrieval"]])
CASES.value("claims", "false-is-denied", args=[[{"retrieval_eligible": False}], ["retrieval"]])
for slug, value in (("int-one", 1), ("int-zero", 0), ("float-one", 1.0), ("string-true", "true"), ("string-false", "false"),
                    ("empty-string", ""), ("none", None), ("list", [True]), ("dict", {"a": True}), ("bytes", b"x"),
                    ("tuple", (True,))):
    CASES.value("claims", f"{slug}-is-not-an-explicit-boolean", args=[[{"retrieval_eligible": value}], ["retrieval"]])
CASES.value("claims", "each-asked-use-is-looked-at",
            args=[[{"retrieval_eligible": True, "training_eligible": False, "export_eligible": 1}],
                  ["retrieval", "training", "export"]])
CASES.value("claims", "use-asked-twice-gives-one-reason", args=[[{"retrieval_eligible": False}], ["retrieval", "retrieval"]])
CASES.value("claims", "same-reason-from-two-documents", args=[[{"retrieval_eligible": False}, {"retrieval_eligible": False}], ["retrieval"]])
CASES.value("claims", "use-that-is-not-a-claim-key-is-still-checked", args=[[{"research_eligible": False}], ["research"]])
CASES.value("claims", "use-that-is-not-a-claim-key-does-not-make-a-claim-present", args=[[{"research_eligible": True}], ["research"]])
CASES.value("claims", "empty-use-looks-for-a-bare-suffix", args=[[{"_eligible": False}], [""]])
CASES.value("claims", "use-in-another-case-is-another-key", args=[[{"Retrieval_eligible": False, "retrieval_eligible": True}], ["Retrieval"]])
CASES.value("claims", "non-ascii-use", args=[[{"é_eligible": False}], ["é"]])
CASES.value("claims", "surrogate-use", args=[[{"\ud800_eligible": 2}], ["\ud800"]])
CASES.value("claims", "use-with-line-breaks", args=[[{"a\r\nb_eligible": False, "t\t_eligible": None}], ["a\r\nb", "t\t"]])
# The revision claim: one digest names it, an invalid one is its own reason, two different ones conflict.
CASES.value("claims", "revision-claimed", args=[[{"usage_revision_id": D1}], []])
CASES.value("claims", "revision-claimed-in-metadata", args=[[{"metadata": {"usage_revision_id": D2}}], []])
CASES.value("claims", "revision-claimed-in-provenance", args=[[{"provenance": {"usage_revision_id": D1}}], []])
CASES.value("claims", "same-revision-claimed-twice-is-one-claim", args=[[{"usage_revision_id": D1, "metadata": {"usage_revision_id": D1}}], []])
CASES.value("claims", "two-revisions-conflict", args=[[{"usage_revision_id": D1}, {"usage_revision_id": D2}], []])
CASES.value("claims", "two-revisions-conflict-across-blocks", args=[[{"usage_revision_id": D1, "provenance": {"usage_revision_id": D2}}], []])
CASES.value("claims", "three-revisions-conflict", args=[[{"usage_revision_id": D1}, {"usage_revision_id": D2}, {"usage_revision_id": "sha256:" + "c" * 64}], []])
CASES.value("claims", "invalid-revision-and-valid-one-do-not-conflict", args=[[{"usage_revision_id": "nope"}, {"usage_revision_id": D1}], []])
CASES.value("claims", "invalid-revision-with-a-conflict", args=[[{"usage_revision_id": "nope"}, {"usage_revision_id": D1, "metadata": {"usage_revision_id": D2}}], []])
for slug, value in (("empty", ""), ("none", None), ("int", 5), ("true", True), ("list", [D1]), ("bytes", D1.encode()),
                    ("prefix-only", "sha256:"), ("short", "sha256:" + "a" * 63), ("long", "sha256:" + "a" * 65),
                    ("upper-hex", "sha256:" + "A" * 64), ("other-algorithm", "sha512:" + "a" * 64),
                    ("no-prefix", "a" * 64), ("trailing-newline", D1 + "\n"), ("leading-space", " " + D1),
                    ("non-hex", "sha256:" + "g" * 64), ("non-ascii-digit", "sha256:" + "١" * 64),
                    ("surrogate", "sha256:" + "\ud800" * 64), ("dict", {"a": 1}), ("float", 1.5)):
    CASES.value("claims", f"revision-{slug}-is-invalid", args=[[{"usage_revision_id": value}], []])
# A workspace policy label never supplies authority, signed or not.
CASES.value("claims", "usage-policy-is-never-authority", args=[[{"usage_policy": {"signed": True, "sig": "x"}}], ["retrieval"]])
CASES.value("claims", "usage-policy-in-metadata", args=[[{"metadata": {"usage_policy": None}}], []])
CASES.value("claims", "usage-policy-in-provenance", args=[[{"provenance": {"usage_policy": ""}}], []])
CASES.value("claims", "usage-policy-falsy-value-still-counts", args=[[{"usage_policy": 0}], []])
# Reasons come back as a sorted, de-duplicated list: every reason at once, in a different order from the sorted one.
CASES.value("claims", "every-reason-at-once",
            args=[[{"usage_policy": "p", "usage_revision_id": "bad", "training_eligible": 1, "retrieval_eligible": False},
                   {"usage_revision_id": D1}, {"metadata": {"usage_revision_id": D2}}], ["training", "retrieval"]])
CASES.value("claims", "reasons-are-sorted-not-in-discovery-order",
            args=[[{"usage_policy": 1}, {"retrieval_eligible": 0}, {"retrieval_eligible": False}], ["retrieval"]])
CASES.value("claims", "revision-claim-with-a-reason-still-returned",
            args=[[{"usage_revision_id": D1, "retrieval_eligible": False}], ["retrieval"]])
CASES.value("claims", "blocks-of-a-block-are-not-looked-at", args=[[{"metadata": {"metadata": {"usage_policy": 1}}}], ["retrieval"]])
CASES.value("claims", "metadata-that-is-not-a-dict-is-not-looked-at", args=[[{"metadata": [{"usage_policy": 1}], "provenance": "retrieval_eligible"}], ["retrieval"]])
CASES.value("claims", "non-dict-items-are-skipped", args=[[None, "usage_policy", ["retrieval_eligible"], 5, {"retrieval_eligible": True}], ["retrieval"]])
CASES.value("claims", "keys-that-are-not-text", args=[[{1: 2, None: 3, "retrieval_eligible": True}], ["retrieval"]])
CASES.value("claims", "tuple-arguments", args=[({"retrieval_eligible": False},), ("retrieval",)])
CASES.value("claims", "string-uses-are-asked-per-character", args=[[{"r_eligible": False, "e_eligible": True}], "re"])
CASES.value("claims", "uses-as-a-set-of-one", args=[[{"retrieval_eligible": False}], {"retrieval"}])
CASES.value("claims", "market-keys-are-not-usage-claims", args=[[{"market_profile": "x", "market_evidence": 1, "kind": "market_evidence"}], ["retrieval"]])
for slug, argument, kind in (("none", None, "NoneType"), ("int", 5, "int"), ("float", 1.5, "float")):
    CASES.refusal("claims", f"documents-not-iterable-{slug}", args=[argument, ["retrieval"]], raises="builtins.TypeError",
                  message=NOT_ITERABLE.format(kind), guard=DOCUMENTS_CALL)
for slug, argument, kind in (("none", None, "NoneType"), ("int", 5, "int")):
    CASES.refusal("claims", f"uses-not-iterable-{slug}", args=[[{"a": 1}], argument], raises="builtins.TypeError",
                  message=NOT_ITERABLE.format(kind), guard=USES_LOOP)
for slug, use, message in (("int", 5, "unsupported operand type(s) for +: 'int' and 'str'"),
                           ("none", None, "unsupported operand type(s) for +: 'NoneType' and 'str'"),
                           ("bytes", b"r", "can't concat str to bytes"),
                           ("list", ["r"], 'can only concatenate list (not "str") to list')):
    CASES.refusal("claims", f"use-not-text-{slug}", args=[[{"a": 1}], [use]], raises="builtins.TypeError",
                  message=message, guard=USE_KEY)
# uses is only walked when there is a document to ask it of, so a bad one passes with no document.
CASES.value("claims", "bad-uses-with-no-document-is-not-looked-at", args=[[], 5])
CASES.value("claims", "bad-use-with-only-non-dict-items-is-not-looked-at", args=[[None, 3], [5]])

# ----------------------------------------------------------------------------- refusal
# The refusal object is built from one reason; the reason is not checked, only carried into ``details``.
for slug, reason in (("plain", "protected_capture_requires_host_sanitization"), ("empty", ""), ("none", None), ("int", 5),
                     ("list", ["a", "b"]), ("dict", {"b": 1, "a": 2}), ("bytes", b"x"), ("true", True),
                     ("non-ascii", "é日本\U0001f600"), ("surrogate", "\ud800"), ("cr-lf-tab", "a\r\nb\tc\rd\n"),
                     ("long", "r" * 5000), ("nul", "a\x00b")):
    CASES.value("refusal", f"reason-{slug}", args=[reason])
CASES.value("refusal", "reason-by-keyword", kwargs={"reason": "usage_declarations_unreadable"})
CASES.exclude("UsageRefusal", "exception-class: refusal builds one and every refusal vector of this stem raises one, which "
              "records its class, MRO and attributes")

# ----------------------------------------------------------------------------- normalized_relative
DIRECTORY = 'artifact_path(sources.get("normalized_dir", "sources/normalized"))'
SOURCES_LOOKUP = 'config.get("sources") if isinstance(config.get("sources"), dict) else {}'
CASES.value("normalized_relative", "plain-id", args=[{}, "source"])
CASES.value("normalized_relative", "id-is-lowered", args=[{}, "MixedCASE-ID"])
CASES.value("normalized_relative", "colon-becomes-two-dashes", args=[{}, "a:b"])
CASES.value("normalized_relative", "colons-in-a-row", args=[{}, "a::b:::c"])
CASES.value("normalized_relative", "leading-and-trailing-colon", args=[{}, ":a:"])
CASES.value("normalized_relative", "only-a-colon", args=[{}, ":"])
CASES.value("normalized_relative", "the-colon-marker-in-the-id-is-a-colon", args=[{}, "a__colon__b"])
CASES.value("normalized_relative", "the-colon-marker-in-capitals", args=[{}, "a__COLON__b"])
CASES.value("normalized_relative", "slash-becomes-a-dash", args=[{}, "a/b"])
CASES.value("normalized_relative", "slashes-in-a-row", args=[{}, "a///b"])
CASES.value("normalized_relative", "backslash-is-another-character", args=[{}, "a\\b"])
CASES.value("normalized_relative", "space-becomes-a-dash", args=[{}, "a b"])
CASES.value("normalized_relative", "whitespace-run-becomes-one-dash", args=[{}, "a \t\r\n b"])
for slug, character in (("tab", "\t"), ("lf", "\n"), ("cr", "\r"), ("crlf", "\r\n"), ("vertical-tab", "\x0b"),
                        ("form-feed", "\x0c"), ("nbsp", "\xa0"), ("em-space", "\u2003"), ("line-separator", "\u2028"),
                        ("ideographic-space", "\u3000"), ("file-separator", "\x1c")):
    CASES.value("normalized_relative", f"whitespace-{slug}", args=[{}, f"a{character}b"])
CASES.value("normalized_relative", "dots-and-underscores-stay", args=[{}, "a.b_c-d"])
CASES.value("normalized_relative", "dash-then-dot-loses-the-dash", args=[{}, "a-.b"])
CASES.value("normalized_relative", "dashes-then-dot", args=[{}, "a---.b"])
CASES.value("normalized_relative", "dot-then-dash-stays", args=[{}, "a.-b"])
CASES.value("normalized_relative", "colon-then-dot", args=[{}, "a:.b"])
CASES.value("normalized_relative", "slash-then-dot", args=[{}, "a/.b"])
CASES.value("normalized_relative", "dots-only", args=[{}, "..."])
CASES.value("normalized_relative", "dot-leading", args=[{}, ".hidden"])
CASES.value("normalized_relative", "two-dashes-collapse", args=[{}, "a--b"])
CASES.value("normalized_relative", "three-dashes-collapse", args=[{}, "a---b"])
CASES.value("normalized_relative", "dashes-run-collapses", args=[{}, "a----b"])
CASES.value("normalized_relative", "leading-and-trailing-dashes-go", args=[{}, "--a--"])
CASES.value("normalized_relative", "leading-dot-after-a-dash", args=[{}, "-.a"])
CASES.value("normalized_relative", "only-dashes-is-source", args=[{}, "-----"])
CASES.value("normalized_relative", "empty-id-is-source", args=[{}, ""])
CASES.value("normalized_relative", "only-a-slash-is-source", args=[{}, "/"])
CASES.value("normalized_relative", "only-spaces-is-source", args=[{}, "   "])
CASES.value("normalized_relative", "only-symbols-is-source", args=[{}, "@#$%"])
CASES.value("normalized_relative", "symbols-become-a-dash", args=[{}, "a@b#c$d%e"])
CASES.value("normalized_relative", "symbols-run-becomes-one-dash", args=[{}, "a@@@b"])
CASES.value("normalized_relative", "non-ascii-letter-becomes-a-dash", args=[{}, "café"])
CASES.value("normalized_relative", "non-ascii-only", args=[{}, "日本語"])
CASES.value("normalized_relative", "non-ascii-between-ascii", args=[{}, "a日b"])
CASES.value("normalized_relative", "astral-character", args=[{}, "a\U0001f600b"])
CASES.value("normalized_relative", "lone-surrogate", args=[{}, "a\ud800b"])
CASES.value("normalized_relative", "lowering-makes-a-combining-mark", args=[{}, "\u0130stanbul"])
CASES.value("normalized_relative", "sharp-s-and-final-sigma", args=[{}, "STRA\u1e9eE\u03a3"])
CASES.value("normalized_relative", "kelvin-sign-lowers-to-k", args=[{}, "\u212a"])
CASES.value("normalized_relative", "fullwidth-letters", args=[{}, "\uff21\uff22"])
CASES.value("normalized_relative", "digits-stay", args=[{}, "0123456789"])
CASES.value("normalized_relative", "arabic-indic-digits-do-not", args=[{}, "a\u0661b"])
CASES.value("normalized_relative", "nul-and-control", args=[{}, "a\x00b\x1fc\x7fd"])
CASES.value("normalized_relative", "very-long-id", args=[{}, "x" * 2_000])
CASES.value("normalized_relative", "uri-like-id", args=[{}, "https://Example.com/a b?x=1#frag"])
CASES.value("normalized_relative", "source-id-by-keyword", args=[{}], kwargs={"source_id": "k"})
# The directory comes from sources.normalized_dir, and is used as given once it is a safe relative path.
CASES.value("normalized_relative", "default-directory-when-sources-is-empty", args=[{"sources": {}}, "a"])
CASES.value("normalized_relative", "custom-directory", args=[{"sources": {"normalized_dir": "docs/n"}}, "a"])
CASES.value("normalized_relative", "directory-one-part", args=[{"sources": {"normalized_dir": "n"}}, "a"])
CASES.value("normalized_relative", "directory-non-ascii", args=[{"sources": {"normalized_dir": "é/日本"}}, "a"])
CASES.value("normalized_relative", "directory-is-not-lowered", args=[{"sources": {"normalized_dir": "Mixed/CASE"}}, "A"])
CASES.value("normalized_relative", "directory-with-an-inner-dot", args=[{"sources": {"normalized_dir": "a.b/c-d_e"}}, "a"])
CASES.value("normalized_relative", "directory-name-that-only-looks-reserved",
            args=[{"sources": {"normalized_dir": "console/communal"}}, "a"])
CASES.value("normalized_relative", "directory-4096-characters", args=[{"sources": {"normalized_dir": "d" * 4096}}, "a"])
CASES.value("normalized_relative", "directory-surrogate-is-a-character", args=[{"sources": {"normalized_dir": "a\ud800b"}}, "a"])
CASES.value("normalized_relative", "directory-with-inner-spaces", args=[{"sources": {"normalized_dir": "a b/c d"}}, "a"])
CASES.value("normalized_relative", "device-prefix-is-not-reserved",
            args=[{"sources": {"normalized_dir": "conn/com0/com10/lpt0"}}, "a"])
for slug, sources in (("none", None), ("list", [1]), ("string", "normalized_dir"), ("int", 5), ("true", True), ("tuple", ()),
                      ("bytes", b"x")):
    CASES.value("normalized_relative", f"sources-of-type-{slug}-is-ignored", args=[{"sources": sources}, "a"])
CASES.value("normalized_relative", "other-keys-are-ignored",
            args=[{"sources": {"manifest_path": "x", "normalized_dir": "n"}, "a": 1}, "a"])
CASES.value("normalized_relative", "config-without-sources", args=[{"other": 1}, "a"])
UNSAFE_DIRS = (("empty", ""), ("none", None), ("int", 5), ("list", ["a"]), ("bytes", b"a"), ("true", True),
               ("absolute", "/abs"), ("trailing-slash", "n/"), ("double-slash", "a//b"), ("dot-part", "a/./b"),
               ("dotdot", "../a"), ("dotdot-inside", "a/../b"), ("hidden", ".n"), ("hidden-inside", "a/.b"),
               ("trailing-dot", "a."), ("trailing-dot-inside", "a./b"), ("trailing-space", "a "), ("backslash", "a\\b"),
               ("colon", "a:b"), ("less-than", "a<b"), ("greater-than", "a>b"), ("quote", 'a"b'), ("pipe", "a|b"),
               ("question", "a?b"), ("star", "a*b"), ("tab", "a\tb"), ("lf", "a\nb"), ("cr", "a\rb"), ("nul", "a\x00b"),
               ("del", "a\x7fb"), ("unit-separator", "a\x1fb"), ("too-long", "d" * 4097), ("windows-drive", "C:/x"),
               ("con", "con"), ("prn", "prn"), ("aux", "aux"), ("nul-device", "nul"), ("com1", "com1"), ("com9", "com9"),
               ("lpt1", "lpt1"), ("lpt9", "lpt9"), ("con-upper", "CON"), ("nul-mixed-case", "Nul"),
               ("con-with-extension", "con.txt"), ("device-in-the-middle", "a/com3.x/b"), ("aux-with-two-extensions", "aux.tar.gz"),
               ("device-last-part", "a/lpt4"))
for slug, directory in UNSAFE_DIRS:
    CASES.refusal("normalized_relative", f"directory-{slug}", args=[{"sources": {"normalized_dir": directory}}, "a"],
                  raises="stem.EvidenceInvalid", message=UNSAFE, guard=DIRECTORY)
CASES.refusal("normalized_relative", "source-id-int", args=[{}, 5], raises="builtins.AttributeError",
              message="'int' object has no attribute 'lower'", guard="source_id.lower()")
CASES.refusal("normalized_relative", "source-id-none", args=[{}, None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'lower'", guard="source_id.lower()")
CASES.refusal("normalized_relative", "source-id-bytes", args=[{}, b"A"], raises="builtins.TypeError",
              message="a bytes-like object is required, not 'str'", guard='source_id.lower().replace(":", "__colon__")')
CASES.refusal("normalized_relative", "source-id-list", args=[{}, ["a"]], raises="builtins.AttributeError",
              message="'list' object has no attribute 'lower'", guard="source_id.lower()")
for slug, config, kind in (("none", None, "NoneType"), ("list", [], "list"), ("string", "sources", "str"), ("int", 5, "int")):
    CASES.refusal("normalized_relative", f"config-not-a-mapping-{slug}", args=[config, "a"], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=(SOURCES_LOOKUP, 1))
# The directory is checked before the id, so a bad directory hides a bad id.
CASES.refusal("normalized_relative", "bad-directory-before-bad-id", args=[{"sources": {"normalized_dir": ""}}, 5],
              raises="stem.EvidenceInvalid", message=UNSAFE, guard=DIRECTORY)

# ----------------------------------------------------------------------------- bytes_have_claims
# Captured bytes are read for declarations only when they are the manifest (one JSON document per line) or a normalized
# markdown file (YAML frontmatter). Anything else is not looked at. A line or block that cannot be read is refused when
# it mentions a declaration key and left to the structural checks when it does not.
MANIFEST = "sources/manifest.jsonl"
NORMALIZED = "sources/normalized/a.md"
LINE_MARKER = "any(key.encode() in line for key in markers)"
JSON_LINE = "key.encode() in line"
CLAIM_NAMES = ("usage_revision_id", "retrieval_eligible", "training_eligible", "export_eligible", "usage_policy")
MARKET_NAMES = ("market_evidence", "market_profile")
CUSTOM = {"sources": {"manifest_path": "m/records.jsonl", "normalized_dir": "n/docs"}}


def gate(slug, relative, data, config=None):
    CASES.value("bytes_have_claims", slug, args=[relative, data, {} if config is None else config])


def unreadable(slug, relative, data, config=None, guard=None):
    CASES.refusal("bytes_have_claims", slug, args=[relative, data, {} if config is None else config],
                  raises="stem.UsageRefusal", message=REFUSED, guard=guard or [UNREADABLE_DATA])


# Which paths are looked at: the manifest, and markdown files strictly under the normalized directory.
gate("other-path-is-not-looked-at", "notes.txt", b"usage_policy: 1")
gate("other-path-holding-claims-is-not-looked-at", "sources/other/a.md", b"---\nusage_policy: 1\n---\n")
gate("normalized-directory-itself-is-not-a-file", "sources/normalized", b"---\nusage_policy: 1\n---\n")
gate("markdown-outside-the-directory-by-prefix", "sources/normalized-extra/a.md", b"---\nusage_policy: 1\n---\n")
gate("directory-without-the-slash-is-not-a-prefix", "sources/normalizedx.md", b"---\nusage_policy: 1\n---\n")
gate("non-markdown-under-the-directory", "sources/normalized/a.txt", b"---\nusage_policy: 1\n---\n")
gate("markdown-extension-in-capitals-is-not-markdown", "sources/normalized/a.MD", b"---\nusage_policy: 1\n---\n")
gate("manifest-name-in-another-directory", "other/sources/manifest.jsonl", b'{"usage_policy": 1}\n')
gate("manifest-name-with-a-different-case", "sources/Manifest.jsonl", b'{"usage_policy": 1}\n')
gate("markdown-directly-under-the-directory-name", "sources/normalized/.md", b"---\nusage_policy: 1\n---\n")
gate("markdown-in-a-nested-directory", "sources/normalized/deep/er/a.md", b"---\nusage_policy: 1\n---\n")
gate("empty-relative-path", "", b'{"usage_policy": 1}')
gate("relative-path-non-ascii", "sources/normalized/é日本.md", b"---\nusage_policy: 1\n---\n")
gate("relative-path-lone-surrogate", "sources/normalized/\ud800.md", b"---\nusage_policy: 1\n---\n")
gate("relative-path-with-line-breaks", "sources/normalized/a\r\nb.md", b"---\nusage_policy: 1\n---\n")
# Configured paths: both are read from sources, with the defaults when they are not there.
gate("custom-manifest", "m/records.jsonl", b'{"usage_policy": 1}\n', CUSTOM)
gate("default-manifest-is-not-the-custom-one", MANIFEST, b'{"usage_policy": 1}\n', CUSTOM)
gate("custom-directory", "n/docs/a.md", b"---\nusage_policy: 1\n---\n", CUSTOM)
gate("default-directory-is-not-the-custom-one", NORMALIZED, b"---\nusage_policy: 1\n---\n", CUSTOM)
gate("custom-manifest-is-a-markdown-name", "n/x.md", b'{"market_profile": 1}\n',
     {"sources": {"manifest_path": "n/x.md", "normalized_dir": "n"}})
gate("directory-with-trailing-slash", "n/a.md", b"---\nusage_policy: 1\n---\n", {"sources": {"normalized_dir": "n/"}})
gate("directory-with-trailing-slashes", "n/a.md", b"---\nusage_policy: 1\n---\n", {"sources": {"normalized_dir": "n///"}})
gate("directory-empty-is-the-root", "/a.md", b"---\nusage_policy: 1\n---\n", {"sources": {"normalized_dir": ""}})
gate("directory-empty-does-not-match-a-relative-path", "a.md", b"---\nusage_policy: 1\n---\n", {"sources": {"normalized_dir": ""}})
gate("directory-int-is-read-as-text", "5/a.md", b"---\nusage_policy: 1\n---\n", {"sources": {"normalized_dir": 5}})
gate("directory-none-is-read-as-text", "None/a.md", b"---\nusage_policy: 1\n---\n", {"sources": {"normalized_dir": None}})
gate("directory-list-is-read-as-text", "['n']/a.md", b"---\nusage_policy: 1\n---\n", {"sources": {"normalized_dir": ["n"]}})
gate("manifest-int-never-equals-a-path", MANIFEST, b'{"usage_policy": 1}\n', {"sources": {"manifest_path": 5}})
gate("manifest-none-never-equals-a-path", MANIFEST, b'{"usage_policy": 1}\n', {"sources": {"manifest_path": None}})
for slug, sources in (("none", None), ("list", [1]), ("string", "manifest_path"), ("int", 5), ("true", True)):
    gate(f"sources-of-type-{slug}-means-the-defaults", MANIFEST, b'{"usage_policy": 1}\n', {"sources": sources})
gate("config-has-no-sources", NORMALIZED, b"---\nusage_policy: 1\n---\n", {"other": 1})
CASES.value("bytes_have_claims", "all-by-keyword", kwargs={"relative": MANIFEST, "data": b'{"usage_policy": 1}', "config": {}})

# The manifest: one JSON document per line, in either line ending, blank lines skipped.
gate("manifest-empty", MANIFEST, b"")
gate("manifest-blank-lines-only", MANIFEST, b"\n\n  \t \n\r\n\r")
gate("manifest-plain-records", MANIFEST, b'{"id": "a"}\n{"id": "b", "metadata": {"k": 1}}\n')
gate("manifest-no-trailing-newline", MANIFEST, b'{"usage_policy": 1}')
for key in CLAIM_NAMES:
    gate(f"manifest-key-{key.replace('_', '-')}", MANIFEST, b'{"%s": true}\n' % key.encode())
    gate(f"manifest-key-{key.replace('_', '-')}-in-metadata", MANIFEST, b'{"metadata": {"%s": null}}\n' % key.encode())
    gate(f"manifest-key-{key.replace('_', '-')}-in-provenance", MANIFEST, b'{"provenance": {"%s": 0}}\n' % key.encode())
    gate(f"manifest-key-{key.replace('_', '-')}-two-levels-down", MANIFEST, b'{"metadata": {"metadata": {"%s": 1}}}\n' % key.encode())
gate("manifest-market-profile", MANIFEST, b'{"market_profile": "market_evidence/v1"}\n')
gate("manifest-market-evidence-key", MANIFEST, b'{"market_evidence": {}}\n')
gate("manifest-kind-market-evidence", MANIFEST, b'{"kind": "market_evidence"}\n')
gate("manifest-kind-market-evidence-in-metadata", MANIFEST, b'{"metadata": {"kind": "market_evidence"}}\n')
gate("manifest-market-profile-in-provenance", MANIFEST, b'{"provenance": {"market_profile": 1}}\n')
gate("manifest-kind-is-another-kind", MANIFEST, b'{"kind": "codebase_architecture"}\n')
gate("manifest-claim-on-the-last-line", MANIFEST, b'{"id": "a"}\n{"id": "b"}\n{"id": "c", "usage_policy": 1}\n')
gate("manifest-claim-on-the-first-line", MANIFEST, b'{"retrieval_eligible": false}\n{"id": "b"}\n')
gate("manifest-key-only-in-a-string-value", MANIFEST, b'{"note": "usage_policy retrieval_eligible market_profile"}\n')
gate("manifest-key-only-as-a-prefix-of-another-key", MANIFEST, b'{"usage_policy_extra": 1, "market_profile2": 2}\n')
gate("manifest-key-in-an-array-item", MANIFEST, b'{"items": [{"usage_policy": 1}]}\n')
gate("manifest-crlf-line-endings", MANIFEST, b'{"id": "a"}\r\n{"usage_policy": 1}\r\n')
gate("manifest-cr-line-endings", MANIFEST, b'{"id": "a"}\r{"usage_policy": 1}\r')
gate("manifest-crlf-no-claim", MANIFEST, b'{"id": "a"}\r\n{"id": "b"}\r\n')
unreadable("manifest-vertical-tab-is-not-a-line-break-for-bytes", MANIFEST, b'{"id": "a"}\x0b{"usage_policy": 1}\n', guard=[LINE_MARKER, UNREADABLE_DATA])
gate("manifest-indented-line", MANIFEST, b'   {"usage_policy": 1}   \n')
gate("manifest-tab-padded-line", MANIFEST, b'\t{"id": 1}\t\n')
gate("manifest-line-that-is-only-spaces-between-records", MANIFEST, b'{"id": 1}\n   \n{"usage_policy": 1}\n')
for slug, line in (("null", b"null"), ("true", b"true"), ("number", b"5"), ("string", b'"usage_policy"'), ("array", b"[1]"),
                   ("array-of-claim-dicts", b'[{"usage_policy": 1}]'), ("nested-array", b"[[[]]]"), ("empty-object", b"{}"),
                   ("float", b"1.5e3"), ("nan-constant", b"NaN"), ("infinity", b"-Infinity")):
    gate(f"manifest-line-is-json-{slug}", MANIFEST, line + b"\n")
gate("manifest-nan-value-in-a-claim-record", MANIFEST, b'{"usage_policy": NaN}\n')
gate("manifest-duplicate-keys-keep-the-last", MANIFEST, b'{"usage_policy": 1, "usage_policy": 2}\n')
gate("manifest-escaped-key-is-the-key", MANIFEST, b'{"usage\\u005fpolicy": 1}\n')
gate("manifest-escaped-lone-surrogate-value", MANIFEST, b'{"id": "\\ud800", "usage_policy": 1}\n')
gate("manifest-non-ascii-record", MANIFEST, '{"id": "é日本\U0001f600"}\n'.encode())
gate("manifest-utf-8-bom-line", MANIFEST, b'\xef\xbb\xbf{"usage_policy": 1}\n')
gate("manifest-utf-16-line-with-bom", MANIFEST, '{"usage_policy": 1}'.encode("utf-16"))
gate("manifest-utf-16-line-without-claims", MANIFEST, '{"id": 1}'.encode("utf-16"))
gate("manifest-big-int-within-the-text-limit", MANIFEST, b'{"id": ' + b"1" * 4300 + b"}\n")
gate("manifest-line-of-5000-unclosed-brackets-without-a-key", MANIFEST, b"[" * 5_000 + b"\n")
# A line that is not JSON is left to the structural checks unless it names a declaration key.
gate("manifest-not-json-no-key", MANIFEST, b"this is not json\n")
gate("manifest-not-json-then-valid-claim", MANIFEST, b"not json\n" + b'{"usage_policy": 1}\n')
gate("manifest-not-json-then-valid-plain", MANIFEST, b"not json\n" + b'{"id": 1}\n')
gate("manifest-truncated-json-no-key", MANIFEST, b'{"id": "a", "note"\n')
gate("manifest-trailing-comma-no-key", MANIFEST, b'{"id": 1,}\n')
gate("manifest-single-quotes-no-key", MANIFEST, b"{'id': 1}\n")
gate("manifest-two-records-on-one-line-no-key", MANIFEST, b'{"id": 1}{"id": 2}\n')
gate("manifest-invalid-utf-8-line-no-key", MANIFEST, b'{"id": "\xff"}\n')
gate("manifest-invalid-utf-8-then-claim", MANIFEST, b'{"id": "\xff"}\n{"usage_policy": 1}\n')
gate("manifest-big-int-over-the-text-limit-no-key", MANIFEST, b'{"id": ' + b"1" * 4301 + b"}\n")
gate("manifest-key-text-inside-a-valid-non-dict-line", MANIFEST, b'["usage_policy"]\n')
for key in CLAIM_NAMES + MARKET_NAMES:
    unreadable(f"manifest-broken-line-names-{key.replace('_', '-')}", MANIFEST, b'{"%s": ' % key.encode(),
               guard=[LINE_MARKER, UNREADABLE_DATA])
unreadable("manifest-broken-line-after-a-good-one", MANIFEST, b'{"id": 1}\n{"usage_policy": \n', guard=[LINE_MARKER, UNREADABLE_DATA])
unreadable("manifest-broken-line-before-a-good-one", MANIFEST, b'{"usage_policy": \n{"id": 1}\n', guard=[LINE_MARKER, UNREADABLE_DATA])
unreadable("manifest-broken-line-names-the-key-as-a-prefix", MANIFEST, b'{"usage_policy_extra": [', guard=[LINE_MARKER, UNREADABLE_DATA])
unreadable("manifest-broken-line-names-the-key-in-a-value", MANIFEST, b'{"note": "market_profile" ', guard=[LINE_MARKER, UNREADABLE_DATA])
unreadable("manifest-broken-crlf-line", MANIFEST, b'{"id": 1}\r\n{"export_eligible": \r\n', guard=[LINE_MARKER, UNREADABLE_DATA])
unreadable("manifest-broken-line-is-not-utf-8", MANIFEST, b'{"usage_policy": "\xff"}\n', guard=[LINE_MARKER, UNREADABLE_DATA])
unreadable("manifest-big-int-over-the-text-limit-in-a-claim", MANIFEST, b'{"usage_policy": ' + b"1" * 4301 + b"}\n",
           guard=[LINE_MARKER, UNREADABLE_DATA])
unreadable("manifest-line-of-5000-unclosed-brackets-with-a-key", MANIFEST, b'{"usage_policy": ' + b"[" * 5_000 + b"\n",
           guard=[LINE_MARKER, UNREADABLE_DATA])
unreadable("manifest-custom-path-broken-line", "m/records.jsonl", b'{"retrieval_eligible": ', config=CUSTOM,
           guard=[LINE_MARKER, UNREADABLE_DATA])
# The key is looked for as bytes in the line, so a key written with escapes is not seen when the line is broken.
gate("manifest-broken-line-with-an-escaped-key-is-not-refused", MANIFEST, b'{"usage\\u005fpolicy": \n')
gate("manifest-broken-line-with-a-key-in-another-case", MANIFEST, b'{"USAGE_POLICY": \n')
# The data may be any bytes-like or text value the line functions accept.
gate("manifest-bytearray", MANIFEST, bytearray(b'{"usage_policy": 1}\n'))
gate("manifest-text-instead-of-bytes", MANIFEST, '{"usage_policy": 1}\n')
gate("manifest-text-without-claims", MANIFEST, '{"id": 1}\n')
CASES.refusal("bytes_have_claims", "manifest-text-broken-line-with-a-key", args=[MANIFEST, '{"usage_policy": \n', {}],
              raises="builtins.TypeError", message="'in <string>' requires string as left operand, not bytes", guard=JSON_LINE)
CASES.refusal("bytes_have_claims", "manifest-none-data", args=[MANIFEST, None, {}], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'splitlines'", guard="data.splitlines()")
CASES.refusal("bytes_have_claims", "manifest-int-data", args=[MANIFEST, 5, {}], raises="builtins.AttributeError",
              message="'int' object has no attribute 'splitlines'", guard="data.splitlines()")
CASES.refusal("bytes_have_claims", "manifest-list-data", args=[MANIFEST, [b"{}"], {}], raises="builtins.AttributeError",
              message="'list' object has no attribute 'splitlines'", guard="data.splitlines()")

# Normalized markdown: YAML frontmatter at standalone delimiter lines, whatever the line endings.
FRONT = b"---\n%s\n---\nbody\n"
gate("markdown-empty", NORMALIZED, b"")
gate("markdown-body-only", NORMALIZED, b"# Title\n\nSome text.\n")
gate("markdown-plain-frontmatter", NORMALIZED, FRONT % b"title: A\nid: a")
gate("markdown-empty-frontmatter", NORMALIZED, b"---\n---\nbody")
gate("markdown-frontmatter-of-a-comment", NORMALIZED, FRONT % b"# usage_policy: 1")
for key in CLAIM_NAMES:
    name = key.replace("_", "-")
    gate(f"markdown-key-{name}", NORMALIZED, FRONT % (key.encode() + b": true"))
    gate(f"markdown-key-{name}-null", NORMALIZED, FRONT % (key.encode() + b":"))
    gate(f"markdown-key-{name}-in-metadata", NORMALIZED, FRONT % (b"metadata:\n  " + key.encode() + b": 1"))
    gate(f"markdown-key-{name}-in-provenance", NORMALIZED, FRONT % (b"provenance:\n  " + key.encode() + b": 1"))
    gate(f"markdown-key-{name}-two-levels-down", NORMALIZED, FRONT % (b"metadata:\n  metadata:\n    " + key.encode() + b": 1"))
gate("markdown-market-profile", NORMALIZED, FRONT % b"market_profile: market_evidence/v1")
gate("markdown-market-evidence-key", NORMALIZED, FRONT % b"market_evidence: {}")
gate("markdown-kind-market-evidence", NORMALIZED, FRONT % b"kind: market_evidence")
gate("markdown-kind-market-evidence-in-metadata", NORMALIZED, FRONT % b"metadata:\n  kind: market_evidence")
gate("markdown-kind-market-evidence-quoted", NORMALIZED, FRONT % b'kind: "market_evidence"')
gate("markdown-kind-is-another-kind", NORMALIZED, FRONT % b"kind: note")
gate("markdown-key-quoted", NORMALIZED, FRONT % b'"usage_policy": 1')
gate("markdown-key-as-a-flow-mapping", NORMALIZED, b"---\n{usage_policy: 1}\n---\n")
gate("markdown-key-with-a-different-case", NORMALIZED, FRONT % b"Usage_Policy: 1")
gate("markdown-key-only-in-a-value", NORMALIZED, FRONT % b"note: usage_policy retrieval_eligible market_profile")
gate("markdown-key-only-in-the-body", NORMALIZED, b"---\ntitle: A\n---\nusage_policy: 1\nmarket_profile: x\n")
gate("markdown-key-only-in-a-comment-after-the-block", NORMALIZED, b"---\ntitle: A\n---\n<!-- retrieval_eligible: false -->\n")
gate("markdown-duplicate-keys-keep-the-last", NORMALIZED, FRONT % b"usage_policy: 1\nusage_policy: 2")
gate("markdown-duplicate-keys-one-plain", NORMALIZED, FRONT % b"id: 1\nid: 2")
gate("markdown-anchor-and-alias", NORMALIZED, FRONT % b"base: &b {usage_policy: 1}\ncopy: *b")
gate("markdown-merge-key", NORMALIZED, FRONT % b"base: &b {x: 1}\nmetadata:\n  <<: *b\n  usage_policy: 1")
gate("markdown-integer-keys", NORMALIZED, FRONT % b"1: a\n2: b")
gate("markdown-null-key-and-bool-keys", NORMALIZED, FRONT % b"null: a\ntrue: b\nusage_policy: 1")
gate("markdown-timestamp-and-float-values", NORMALIZED, FRONT % b"date: 2020-01-02\nvalue: 1.5\nusage_policy: 0x1f")
gate("markdown-binary-tag-is-safe", NORMALIZED, FRONT % b"data: !!binary aGk=\nusage_policy: 1")
gate("markdown-set-tag-is-safe", NORMALIZED, FRONT % b"s: !!set {a, b}\nusage_policy: 1")
gate("markdown-python-tag-without-a-key-is-left-alone", NORMALIZED, FRONT % b"x: !!python/object:os.system y")
gate("markdown-yaml-not-a-mapping-list", NORMALIZED, FRONT % b"- usage_policy\n- 1")
gate("markdown-yaml-not-a-mapping-list-of-claim-dicts", NORMALIZED, FRONT % b"- usage_policy: 1")
gate("markdown-yaml-not-a-mapping-scalar", NORMALIZED, FRONT % b"usage_policy")
gate("markdown-yaml-not-a-mapping-number", NORMALIZED, FRONT % b"42")
gate("markdown-yaml-not-a-mapping-null", NORMALIZED, FRONT % b"null")
gate("markdown-yaml-not-a-mapping-bool", NORMALIZED, FRONT % b"true")
gate("markdown-yaml-only-a-tilde", NORMALIZED, FRONT % b"~")
gate("markdown-yaml-text-with-a-colon-inside-quotes", NORMALIZED, FRONT % b'"usage_policy: 1"')
gate("markdown-blank-block", NORMALIZED, b"---\n\n\n---\nbody")
gate("markdown-block-is-only-spaces", NORMALIZED, b"---\n   \n---\nbody")
gate("markdown-yaml-error-without-a-key", NORMALIZED, FRONT % b"a: [1")
gate("markdown-yaml-tab-error-without-a-key", NORMALIZED, FRONT % b"a:\n\tb: 1")
gate("markdown-yaml-unbalanced-quote-without-a-key", NORMALIZED, FRONT % b'a: "x')
gate("markdown-yaml-colon-in-a-plain-scalar-without-a-key", NORMALIZED, FRONT % b"a: b: c")
gate("markdown-yaml-unknown-tag-without-a-key", NORMALIZED, FRONT % b"a: !nope x")
gate("markdown-yaml-unhashable-key-without-a-key", NORMALIZED, FRONT % b"? [a]\n: b")
gate("markdown-yaml-two-documents-without-a-key", NORMALIZED, FRONT % b"a: 1\n...\nb: 2")
gate("markdown-invalid-utf-8-without-a-key", NORMALIZED, b"---\ntitle: \xff\n---\n")
gate("markdown-lone-high-surrogate-bytes-without-a-key", NORMALIZED, b"---\ntitle: \xed\xa0\x80\n---\n")
# Frontmatter is found at standalone delimiter lines.
gate("markdown-crlf-frontmatter", NORMALIZED, b"---\r\nusage_policy: 1\r\n---\r\nbody\r\n")
gate("markdown-cr-frontmatter", NORMALIZED, b"---\rusage_policy: 1\r---\rbody\r")
gate("markdown-crlf-frontmatter-without-a-claim", NORMALIZED, b"---\r\ntitle: A\r\n---\r\n")
gate("markdown-mixed-line-endings", NORMALIZED, b"---\r\ntitle: A\nretrieval_eligible: true\r---\nbody")
gate("markdown-delimiter-with-trailing-spaces", NORMALIZED, b"---  \nusage_policy: 1\n---\t \nbody")
gate("markdown-opening-delimiter-with-leading-space", NORMALIZED, b"  ---\nusage_policy: 1\n---\n")
gate("markdown-closing-delimiter-with-leading-space-is-not-a-delimiter", NORMALIZED, b"---\ntitle: A\n ---\nusage_policy: 1\n---\n")
gate("markdown-first-closing-delimiter-wins", NORMALIZED, b"---\ntitle: A\n---\nusage_policy: 1\n---\nmarket_profile: 1\n")
gate("markdown-frontmatter-without-a-body", NORMALIZED, b"---\nusage_policy: 1\n---")
gate("markdown-frontmatter-only-delimiters", NORMALIZED, b"---\n---")
gate("markdown-closing-delimiter-with-dots-is-not-one", NORMALIZED, b"---\ntitle: A\n...\n")
gate("markdown-four-dashes-is-not-a-delimiter", NORMALIZED, b"----\ntitle: A\n----\n")
gate("markdown-non-ascii-frontmatter", NORMALIZED, "---\ntitle: é日本\U0001f600\nusage_policy: 1\n---\n".encode())
gate("markdown-non-ascii-key-without-a-claim", NORMALIZED, "---\nclé: 1\n日本: 2\n---\n".encode())
gate("markdown-bytearray", NORMALIZED, bytearray(b"---\nusage_policy: 1\n---\n"))
# Without frontmatter nothing is parsed, so a declaration there is refused when it is named and absent otherwise.
gate("markdown-no-frontmatter-no-key", NORMALIZED, b"title: A\nid: a\n")
gate("markdown-leading-blank-line-no-key", NORMALIZED, b"\n---\ntitle: A\n---\n")
gate("markdown-unclosed-frontmatter-no-key", NORMALIZED, b"---\ntitle: A\nid: a\n")
gate("markdown-only-an-opening-delimiter", NORMALIZED, b"---")
gate("markdown-bom-no-key", NORMALIZED, b"\xef\xbb\xbf---\ntitle: A\n---\n")
gate("markdown-bom-only", NORMALIZED, b"\xef\xbb\xbf")
unreadable("markdown-bom-before-frontmatter-with-a-key", NORMALIZED, b"\xef\xbb\xbf---\nusage_policy: a\n---\n",
           guard=[UNREADABLE_PRE, UNREADABLE_DATA])
for key in CLAIM_NAMES + MARKET_NAMES:
    unreadable(f"markdown-no-frontmatter-names-{key.replace('_', '-')}", NORMALIZED, b"title: A\n%s: 1\n" % key.encode(),
               guard=[UNREADABLE_PRE, UNREADABLE_DATA])
unreadable("markdown-unclosed-frontmatter-names-a-key", NORMALIZED, b"---\nusage_policy: 1\nbody", guard=[UNREADABLE_PRE, UNREADABLE_DATA])
unreadable("markdown-leading-blank-line-names-a-key", NORMALIZED, b"\n---\nusage_policy: 1\n---\n", guard=[UNREADABLE_PRE, UNREADABLE_DATA])
unreadable("markdown-key-in-a-plain-body", NORMALIZED, b"Notes about market_evidence in prose.\n", guard=[UNREADABLE_PRE, UNREADABLE_DATA])
unreadable("markdown-key-as-a-prefix-of-another-word", NORMALIZED, b"usage_policy_extra\n", guard=[UNREADABLE_PRE, UNREADABLE_DATA])
unreadable("markdown-crlf-no-frontmatter-names-a-key", NORMALIZED, b"a\r\nexport_eligible: true\r\n", guard=[UNREADABLE_PRE, UNREADABLE_DATA])
unreadable("markdown-four-dashes-names-a-key", NORMALIZED, b"----\nusage_policy: 1\n----\n", guard=[UNREADABLE_PRE, UNREADABLE_DATA])
unreadable("markdown-custom-path-no-frontmatter", "n/docs/a.md", b"x: retrieval_eligible\n", config=CUSTOM,
           guard=[UNREADABLE_PRE, UNREADABLE_DATA])
# Broken frontmatter and bytes that are not text are refused when the bytes name a key anywhere.
unreadable("markdown-yaml-error-names-a-key", NORMALIZED, FRONT % b"usage_policy: [1")
unreadable("markdown-yaml-tab-error-names-a-key", NORMALIZED, FRONT % b"a:\n\tusage_policy: 1")
unreadable("markdown-yaml-unbalanced-quote-names-a-key", NORMALIZED, FRONT % b'retrieval_eligible: "x')
unreadable("markdown-yaml-colon-error-names-a-key", NORMALIZED, FRONT % b"market_profile: a: b")
unreadable("markdown-yaml-unknown-tag-names-a-key", NORMALIZED, FRONT % b"usage_policy: !nope x")
unreadable("markdown-yaml-unhashable-key-names-a-key", NORMALIZED, FRONT % b"? [a]\n: b\nusage_policy: 1")
unreadable("markdown-yaml-python-tag-names-a-key", NORMALIZED, FRONT % b"usage_policy: !!python/object:os.system y")
unreadable("markdown-yaml-two-documents-names-a-key", NORMALIZED, FRONT % b"usage_policy: 1\n...\nb: 2")
unreadable("markdown-yaml-error-names-the-key-in-the-body", NORMALIZED, b"---\na: [1\n---\nmarket_evidence in the text\n")
unreadable("markdown-yaml-error-in-crlf-frontmatter", NORMALIZED, b"---\r\nusage_policy: [1\r\n---\r\n")
for key in CLAIM_NAMES + MARKET_NAMES:
    unreadable(f"markdown-yaml-error-names-{key.replace('_', '-')}", NORMALIZED, FRONT % (key.encode() + b": {"))
unreadable("markdown-invalid-utf-8-names-a-key", NORMALIZED, b"\xff usage_policy")
unreadable("markdown-invalid-utf-8-in-the-frontmatter-names-a-key", NORMALIZED, b"---\nusage_policy: \xff\n---\n")
unreadable("markdown-lone-surrogate-bytes-names-a-key", NORMALIZED, b"---\nmarket_profile: \xed\xa0\x80\n---\n")
unreadable("markdown-truncated-multi-byte-names-a-key", NORMALIZED, b"---\nusage_policy: \xe3\x81\n---\n")
CASES.refusal("bytes_have_claims", "markdown-text-instead-of-bytes", args=[NORMALIZED, "---\nusage_policy: 1\n---\n", {}],
              raises="builtins.AttributeError", message="'str' object has no attribute 'decode'", guard='data.decode("utf-8")')
CASES.refusal("bytes_have_claims", "markdown-none-data", args=[NORMALIZED, None, {}], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'decode'", guard='data.decode("utf-8")')
CASES.refusal("bytes_have_claims", "markdown-int-data", args=[NORMALIZED, 5, {}], raises="builtins.AttributeError",
              message="'int' object has no attribute 'decode'", guard='data.decode("utf-8")')
for slug, config, kind in (("none", None, "NoneType"), ("list", [], "list"), ("string", "sources", "str"), ("int", 5, "int")):
    CASES.refusal("bytes_have_claims", f"config-not-a-mapping-{slug}", args=[MANIFEST, b"{}", config],
                  raises="builtins.AttributeError", message=NO_GET.format(kind), guard=(SOURCES_LOOKUP, 2))
STARTSWITH = 'relative.startswith(str(normalized).rstrip("/") + "/")'
for slug, relative in (("none", None), ("int", 5), ("list", ["sources/manifest.jsonl"])):
    CASES.refusal("bytes_have_claims", f"relative-path-{slug}", args=[relative, b"{}", {}], raises="builtins.AttributeError",
                  message=f"'{type(relative).__name__}' object has no attribute 'startswith'", guard=STARTSWITH)
CASES.refusal("bytes_have_claims", "relative-path-bytes", args=[b"sources/manifest.jsonl", b"{}", {}], raises="builtins.TypeError",
              message="startswith first arg must be bytes or a tuple of bytes, not str", guard=STARTSWITH)

# ----------------------------------------------------------------------------- source_decision
# A document that makes a claim the stem refuses is answered before anything is read. Every other call goes on to ask
# whether the host configured usage, which reads the host state directory from the environment unless the configuration
# names evidence_usage, and then to read the host view and the workspace; no vector goes there.
BEYOND_DECISION = ("effectful: every call that gets past the claims goes on to ask configured(), which reads the host state "
                   "directory from the environment, and then to read the host view and the workspace")
ID = "source-1"
for slug, documents, uses in (
        ("retrieval-denied", [{"retrieval_eligible": False}], None),
        ("retrieval-not-boolean", [{"retrieval_eligible": 1}], None),
        ("retrieval-denied-in-metadata", [{"metadata": {"retrieval_eligible": False}}], None),
        ("policy-is-never-authority", [{"usage_policy": "open"}], None),
        ("invalid-revision", [{"usage_revision_id": "x"}], None),
        ("conflicting-revisions", [{"usage_revision_id": D1}, {"usage_revision_id": D2}], None),
        ("training-denied", [{"training_eligible": False}], ["training"]),
        ("export-and-retrieval", [{"export_eligible": None, "retrieval_eligible": False}], ["retrieval", "export"]),
        ("empty-uses-mean-retrieval", [{"retrieval_eligible": False}], []),
        ("every-reason", [{"usage_policy": 1, "usage_revision_id": "bad", "retrieval_eligible": 0},
                          {"usage_revision_id": D1}, {"provenance": {"usage_revision_id": D2}}], ["retrieval"])):
    CASES.value("source_decision", f"claims-refused-{slug}", args=[ROOT, {}, ID, documents], kwargs={} if uses is None else {"uses": uses})
CASES.value("source_decision", "claims-refused-with-a-configured-host", args=[ROOT, HOST, ID, [{"retrieval_eligible": False}]])
CASES.value("source_decision", "claims-refused-with-every-keyword",
            args=[ROOT, {}, ID, [{"retrieval_eligible": False}]],
            kwargs={"uses": ["retrieval"], "purpose": "training", "view": None, "normalized": b"bytes"})
CASES.value("source_decision", "claims-refused-whatever-the-config-is", args=[None, None, None, [{"usage_policy": 1}]])
CASES.value("source_decision", "claims-refused-for-a-use-not-in-the-claims", args=[ROOT, {}, ID, [{"export_eligible": False, "retrieval_eligible": True}]],
            kwargs={"uses": ["export"]})
CASES.refusal("source_decision", "documents-not-iterable", args=[ROOT, {}, ID, None], raises="builtins.TypeError",
              message=NOT_ITERABLE.format("NoneType"), guard=CLAIMS_CALL, beyond=BEYOND_DECISION)
CASES.refusal("source_decision", "documents-int", args=[ROOT, {}, ID, 5], raises="builtins.TypeError",
              message=NOT_ITERABLE.format("int"), guard=CLAIMS_CALL, beyond=BEYOND_DECISION)
CASES.refusal("source_decision", "use-not-text", args=[ROOT, {}, ID, [{"a": 1}]], kwargs={"uses": [5]}, raises="builtins.TypeError",
              message="unsupported operand type(s) for +: 'int' and 'str'", guard=CLAIMS_CALL, beyond=BEYOND_DECISION)
CASES.refusal("source_decision", "uses-not-iterable", args=[ROOT, {}, ID, [{"a": 1}]], kwargs={"uses": 5}, raises="builtins.TypeError",
              message=NOT_ITERABLE.format("int"), guard=CLAIMS_CALL, beyond=BEYOND_DECISION)
CASES.unreached(("if not configured(config):", 1), "effectful: configured() reads the host state directory from the environment unless "
                "the configuration names evidence_usage, and in that case the next statements read the host view and the workspace")
CASES.unreached(("try:", 3), "effectful: reads the host view through current_view and the normalized file from the workspace")

# ----------------------------------------------------------------------------- normalized_issues
RECORD = {"id": "a"}
# With no root only the claims in the two documents are looked at.
for slug, record, normalized in (
        ("record-denies-retrieval", {"retrieval_eligible": False}, {}),
        ("normalized-denies-retrieval", {}, {"retrieval_eligible": False}),
        ("both-deny-retrieval", {"retrieval_eligible": False}, {"retrieval_eligible": False}),
        ("policy-label", {"usage_policy": "x"}, {}),
        ("policy-label-in-metadata", {}, {"metadata": {"usage_policy": "x"}}),
        ("conflicting-revisions", {"usage_revision_id": D1}, {"usage_revision_id": D2}),
        ("same-revision-twice", {"usage_revision_id": D1, "retrieval_eligible": 1}, {"usage_revision_id": D1}),
        ("invalid-revision", {"usage_revision_id": 5}, {}),
        ("two-reasons-sorted", {"usage_revision_id": "x", "retrieval_eligible": False}, {})):
    CASES.value("normalized_issues", f"no-root-{slug}", args=[None, {}, record, normalized])
CASES.value("normalized_issues", "no-root-reasons-come-before-the-configuration", args=[None, HOST, {"retrieval_eligible": False}, {}])
CASES.value("normalized_issues", "no-root-reasons-need-no-valid-config", args=[None, None, {"usage_policy": 1}, {}])
# Without reasons a configured host asks for the original context, whatever the documents say.
CASES.value("normalized_issues", "no-root-configured-plain-documents", args=[None, HOST, RECORD, {}])
CASES.value("normalized_issues", "no-root-configured-claims-allowed", args=[None, HOST, {"retrieval_eligible": True}, {"usage_revision_id": D1}])
CASES.value("normalized_issues", "no-root-configured-by-a-list", args=[None, ["evidence_usage"], RECORD, {}])
CASES.value("normalized_issues", "no-root-configured-by-text", args=[None, "an evidence_usage setting", RECORD, {}])
CASES.value("normalized_issues", "no-root-configured-with-an-empty-value", args=[None, {"evidence_usage": None}, RECORD, {}])
CASES.value("normalized_issues", "no-root-configured-non-dict-documents", args=[None, HOST, None, 5])
CASES.value("normalized_issues", "no-root-non-dict-documents-with-reasons-in-the-other",
            args=[None, {}, "usage_policy", {"retrieval_eligible": False}])
CASES.refusal("normalized_issues", "no-root-config-none", args=[None, None, RECORD, {}], raises="builtins.TypeError",
              message="argument of type 'NoneType' is not a container or iterable", guard=("configured(config)", 2))
CASES.refusal("normalized_issues", "no-root-config-int", args=[None, 5, RECORD, {}], raises="builtins.TypeError",
              message="argument of type 'int' is not a container or iterable", guard=("configured(config)", 2))
# With a root the source is named by the record's id, then by the normalized document's source_id.
CASES.value("normalized_issues", "root-id-not-text-configured", args=[ROOT, HOST, {"id": 5}, {}])
CASES.value("normalized_issues", "root-no-id-configured", args=[ROOT, HOST, {}, {}])
CASES.value("normalized_issues", "root-empty-id-falls-to-source-id-not-text", args=[ROOT, HOST, {"id": ""}, {"source_id": 5}])
CASES.value("normalized_issues", "root-id-none-falls-to-a-missing-source-id", args=[ROOT, HOST, {"id": None}, {"x": 1}])
CASES.value("normalized_issues", "root-id-is-a-list", args=[ROOT, HOST, {"id": ["a"]}, {"source_id": "b"}])
CASES.value("normalized_issues", "root-id-text-with-reasons", args=[ROOT, {}, {"id": "a", "retrieval_eligible": False}, {}])
CASES.value("normalized_issues", "root-source-id-with-reasons", args=[ROOT, {}, {"id": ""}, {"source_id": "b", "usage_policy": 1}])
CASES.value("normalized_issues", "root-source-id-with-reasons-in-the-record", args=[ROOT, HOST, {"usage_policy": 1}, {"source_id": "b"}])
CASES.value("normalized_issues", "root-reasons-from-both-documents", args=[ROOT, {}, {"id": "a", "usage_revision_id": D1},
                                                                          {"source_id": "a", "usage_revision_id": D2, "retrieval_eligible": 0}])
CASES.value("normalized_issues", "root-reasons-in-metadata", args=[ROOT, {}, {"id": "a", "metadata": {"retrieval_eligible": False}}, {}])
CASES.refusal("normalized_issues", "root-record-none", args=[ROOT, HOST, None, {}], raises="builtins.AttributeError",
              message=NO_GET.format("NoneType"), guard='record.get("id") or normalized.get("source_id")')
CASES.refusal("normalized_issues", "root-record-list", args=[ROOT, HOST, [], {}], raises="builtins.AttributeError",
              message=NO_GET.format("list"), guard='record.get("id") or normalized.get("source_id")')
CASES.refusal("normalized_issues", "root-record-without-id-and-normalized-none", args=[ROOT, HOST, {}, None], raises="builtins.AttributeError",
              message=NO_GET.format("NoneType"), guard='record.get("id") or normalized.get("source_id")')
CASES.refusal("normalized_issues", "root-record-without-id-and-normalized-string", args=[ROOT, HOST, {"id": ""}, "x"], raises="builtins.AttributeError",
              message=NO_GET.format("str"), guard='record.get("id") or normalized.get("source_id")')
CASES.value("normalized_issues", "root-record-with-id-does-not-need-a-normalized-dict", args=[ROOT, {}, {"id": "a", "usage_policy": 1}, None])
CASES.refusal("normalized_issues", "root-config-none", args=[ROOT, None, {"id": 5}, {}], raises="builtins.TypeError",
              message="argument of type 'NoneType' is not a container or iterable", guard=("configured(config)", 3))

# ----------------------------------------------------------------------------- require_host_intake
# Every call that returns reads configured(), which reads the host state directory from the environment unless the
# configuration names evidence_usage; with that name it refuses, so the refusals are the calls that can be held still.
for slug, documents in (("no-documents", None), ("empty-documents", []), ("plain-document", [{"id": "a"}]),
                        ("non-dict-items", [None, "usage_policy", 5]), ("look-alike-keys", [{"usage": 1, "eligible": True}])):
    CASES.refusal("require_host_intake", f"configured-{slug}", args=[HOST], kwargs={} if documents is None else {"documents": documents},
                  raises="stem.UsageRefusal", message=REFUSED, guard=CONFIGURED_GATE)
CASES.refusal("require_host_intake", "configured-with-a-null-setting", args=[{"evidence_usage": None}], raises="stem.UsageRefusal",
              message=REFUSED, guard=CONFIGURED_GATE)
CASES.refusal("require_host_intake", "configured-with-other-keys", args=[{"a": 1, "evidence_usage": {}, "b": 2}, []], raises="stem.UsageRefusal",
              message=REFUSED, guard=CONFIGURED_GATE)
CASES.refusal("require_host_intake", "configured-by-a-list-of-keys", args=[["evidence_usage"]], raises="stem.UsageRefusal",
              message=REFUSED, guard=CONFIGURED_GATE)
CASES.refusal("require_host_intake", "configured-by-text-containing-the-key", args=["evidence_usage"],
              raises="stem.UsageRefusal", message=REFUSED, guard=CONFIGURED_GATE)
CASES.refusal("require_host_intake", "config-none", args=[None], raises="builtins.TypeError",
              message="argument of type 'NoneType' is not a container or iterable", guard=CONFIGURED_GATE)
CASES.refusal("require_host_intake", "config-int", args=[5, []], raises="builtins.TypeError",
              message="argument of type 'int' is not a container or iterable", guard=CONFIGURED_GATE)
CASES.refusal("require_host_intake", "documents-int", args=[HOST, 5], raises="builtins.TypeError",
              message=NOT_ITERABLE.format("int"), guard=DOCUMENTS_CALL)
CASES.refusal("require_host_intake", "documents-float", args=[None, 2.5], raises="builtins.TypeError",
              message=NOT_ITERABLE.format("float"), guard=DOCUMENTS_CALL)
CASES.refusal_only("require_host_intake", "every call that returns evaluates configured(config) first, which reads the host state "
                   "directory from the environment unless the configuration names evidence_usage, and then refuses")

# ----------------------------------------------------------------------------- require_legacy_export
CASES.refusal("require_legacy_export", "configured-without-a-capture", args=[HOST], raises="stem.UsageRefusal", message=REFUSED,
              guard=[CONFIGURED_EXPORT, NOT_CAPTURED])
CASES.refusal("require_legacy_export", "configured-with-a-null-setting", args=[{"evidence_usage": None, "other": 1}], raises="stem.UsageRefusal",
              message=REFUSED, guard=[CONFIGURED_EXPORT, NOT_CAPTURED])
CASES.refusal("require_legacy_export", "config-none", args=[None], raises="builtins.TypeError",
              message="argument of type 'NoneType' is not a container or iterable", guard=CONFIGURED_EXPORT)
CASES.refusal("require_legacy_export", "config-int", args=[5], raises="builtins.TypeError",
              message="argument of type 'int' is not a container or iterable", guard=CONFIGURED_EXPORT)
CASES.refusal("require_legacy_export", "config-float", args=[1.5], raises="builtins.TypeError",
              message="argument of type 'float' is not a container or iterable", guard=CONFIGURED_EXPORT)
CASES.refusal_only("require_legacy_export", "every call that returns reads configured(config) with the environment (no evidence_usage "
                   "in the configuration) or needs an active capture scope left by an earlier call; the others refuse")

# ----------------------------------------------------------------------------- require_unrestricted_legacy
BEYOND_LEGACY = ("effectful: a call that gets past require_legacy_export needs configured() to read the host state directory from "
                 "the environment, or a capture scope left by an earlier call, and then scans the workspace")
CASES.refusal("require_unrestricted_legacy", "configured-without-a-capture", args=[ROOT, HOST], raises="stem.UsageRefusal", message=REFUSED,
              guard=[CONFIGURED_EXPORT, NOT_CAPTURED], beyond=BEYOND_LEGACY)
CASES.refusal("require_unrestricted_legacy", "configured-with-a-null-setting", args=[ROOT, {"evidence_usage": None}], raises="stem.UsageRefusal",
              message=REFUSED, guard=[CONFIGURED_EXPORT, NOT_CAPTURED], beyond=BEYOND_LEGACY)
CASES.refusal("require_unrestricted_legacy", "config-none", args=[ROOT, None], raises="builtins.TypeError",
              message="argument of type 'NoneType' is not a container or iterable", guard=CONFIGURED_EXPORT, beyond=BEYOND_LEGACY)
CASES.refusal_only("require_unrestricted_legacy", "every call that returns reads configured(config) with the environment or needs "
                   "an active capture scope left by an earlier call; the others refuse in require_legacy_export")
CASES.unreached(("return", 21), "stateful: needs a capture scope left by an earlier authorized_capture call, which no single call holds")
CASES.unreached("if workspace_has_claims(root, config):", "effectful: reached only when require_legacy_export returns, which needs "
                "configured() to read the host state directory from the environment or a capture scope left by an earlier call, "
                "and then scans the workspace")

# ----------------------------------------------------------------------------- original_artifacts
# With a configured host the claims of the record decide first; a record without claims goes on to read the host view.
BEYOND_ORIGINAL = ("effectful: a record whose claims pass goes on to read the host view and the workspace, and a configuration "
                   "that does not name evidence_usage reads the host state directory from the environment first")
for slug, record, reason in (
        ("denied", {"id": "a", "retrieval_eligible": False}, "usage_permission_denied"),
        ("not-boolean", {"id": "a", "retrieval_eligible": "yes"}, "usage_requires_explicit_booleans"),
        ("policy-label", {"id": "a", "usage_policy": "x"}, "workspace_usage_policy_not_authoritative"),
        ("invalid-revision", {"id": "a", "usage_revision_id": "x"}, "invalid_usage_revision_claim"),
        ("denied-in-metadata", {"id": "a", "metadata": {"retrieval_eligible": 0}}, "usage_requires_explicit_booleans"),
        ("first-of-several-sorted", {"usage_policy": 1, "retrieval_eligible": False, "usage_revision_id": 5}, "invalid_usage_revision_claim"),
        ("without-an-id", {"usage_policy": 1}, "workspace_usage_policy_not_authoritative")):
    CASES.refusal("original_artifacts", f"record-{slug}", args=[ROOT, HOST, record], raises="stem.EvidenceInvalid", message=reason,
                  guard="raise EvidenceInvalid(reasons[0])", beyond=BEYOND_ORIGINAL)
CASES.refusal("original_artifacts", "config-none", args=[ROOT, None, {"id": "a"}], raises="builtins.TypeError",
              message="argument of type 'NoneType' is not a container or iterable", guard=CONFIGURED_ORIGINAL, beyond=BEYOND_ORIGINAL)
CASES.refusal_only("original_artifacts", "every call that returns reads configured(config) with the environment (no evidence_usage "
                   "in the configuration) or reads the host view and the workspace")
CASES.unreached("return None", "effectful: returns only when configured() is false, and that read the host state directory from the environment")
CASES.unreached("with current_view(root, config) as view:", "effectful: reads the host view and the normalized file from the workspace")

# ----------------------------------------------------------------------------- workspace_has_claims
# A manifest or directory name that is not a safe relative path is refused before anything is listed or read.
BEYOND_SCAN = ("effectful: a configuration whose two paths are safe goes on to list the workspace, read its files and compare their "
               "stat records")
for slug, key, bad in (("manifest-empty", "manifest_path", ""), ("manifest-absolute", "manifest_path", "/m.jsonl"),
                       ("manifest-dotdot", "manifest_path", "../m"), ("manifest-hidden", "manifest_path", ".m"),
                       ("manifest-backslash", "manifest_path", "a\\b"), ("manifest-int", "manifest_path", 5),
                       ("manifest-none", "manifest_path", None), ("manifest-device", "manifest_path", "con.jsonl"),
                       ("manifest-trailing-slash", "manifest_path", "a/"), ("manifest-nul", "manifest_path", "a\x00b"),
                       ("manifest-surrogate-colon", "manifest_path", "\ud800:"), ("manifest-too-long", "manifest_path", "m" * 4097)):
    CASES.refusal("workspace_has_claims", slug, args=[ROOT, {"sources": {key: bad}}], raises="stem.UsageRefusal", message=REFUSED,
                  guard=UNSAFE_MANIFEST, beyond=BEYOND_SCAN)
for slug, bad in (("empty", ""), ("absolute", "/n"), ("dotdot", "a/../n"), ("hidden", ".n"), ("backslash", "a\\b"), ("int", 5),
                  ("none", None), ("device", "n/aux"), ("trailing-slash", "n/"), ("colon", "n:x"), ("control", "n\x1f"),
                  ("trailing-dot", "n."), ("trailing-space", "n ")):
    CASES.refusal("workspace_has_claims", f"directory-{slug}", args=[ROOT, {"sources": {"normalized_dir": bad}}], raises="stem.UsageRefusal",
                  message=REFUSED, guard=UNSAFE_NORMALIZED, beyond=BEYOND_SCAN)
CASES.refusal("workspace_has_claims", "manifest-is-checked-first", args=[ROOT, {"sources": {"manifest_path": "", "normalized_dir": ""}}],
              raises="stem.UsageRefusal", message=REFUSED, guard=UNSAFE_MANIFEST, beyond=BEYOND_SCAN)
CASES.refusal("workspace_has_claims", "bad-directory-after-a-good-manifest", args=[ROOT, {"sources": {"manifest_path": "m/r.jsonl", "normalized_dir": "/"}}],
              raises="stem.UsageRefusal", message=REFUSED, guard=UNSAFE_NORMALIZED, beyond=BEYOND_SCAN)
for slug, config, kind in (("none", None, "NoneType"), ("list", [], "list"), ("string", "sources", "str"), ("int", 5, "int")):
    CASES.refusal("workspace_has_claims", f"config-not-a-mapping-{slug}", args=[ROOT, config], raises="builtins.AttributeError",
                  message=NO_GET.format(kind), guard=(SOURCES_LOOKUP, 3), beyond=BEYOND_SCAN)
CASES.refusal_only("workspace_has_claims", "every configuration whose manifest and normalized directory are safe goes on to list and "
                   "read the workspace")
for fragment in ('paths = [manifest] if (root / manifest).exists() else []', "directory = root / normalized",
                 "if directory.is_symlink() or (directory.exists() and", "pending = [directory] if directory.exists() else []",
                 "entries = 0", "while pending:", "total = 0", "for relative in sorted(paths):", ("return False", 3)):
    CASES.unreached(fragment, "effectful: every configuration that passes the two path checks lists the workspace from disk, and the "
                    "statement is on or after the first read")

# ----------------------------------------------------------------------------- read_workspace_file
BEYOND_READ = "effectful: every relative path that is safe goes on to lstat and read the file under the root"
for slug, relative in (("empty", ""), ("absolute", "/etc/x"), ("dotdot", "../x"), ("dotdot-inside", "a/../x"), ("hidden", ".x"),
                       ("backslash", "a\\b"), ("colon", "a:b"), ("trailing-slash", "a/"), ("double-slash", "a//b"), ("none", None),
                       ("int", 5), ("bytes", b"a"), ("list", ["a"]), ("device", "a/nul"), ("control", "a\x01"), ("nul", "a\x00"),
                       ("surrogate-star", "\ud800*"), ("too-long", "r" * 4097)):
    CASES.refusal("read_workspace_file", f"relative-{slug}", args=[ROOT, relative], raises="stem.EvidenceInvalid", message=UNSAFE,
                  guard="artifact_path(relative)", beyond=BEYOND_READ)
CASES.refusal("read_workspace_file", "relative-unsafe-with-legacy-set", args=[ROOT, "../x"], kwargs={"legacy": True},
              raises="stem.EvidenceInvalid", message=UNSAFE, guard="artifact_path(relative)", beyond=BEYOND_READ)
CASES.refusal_only("read_workspace_file", "every relative path that is safe goes on to lstat and read the file under the root")
CASES.unreached("path = root / relative", "effectful: the join of the root and a safe relative path, which is followed at once by the "
                "first read of the file system; no call stops between the two")
CASES.unreached(("try:", 2), "effectful: lstat and reads the file under the root, and compares two stat records")

# ----------------------------------------------------------------------------- names without vectors
CASES.exclude("resolve_revision", "unencodable: takes a UsageView, a plain class of _evidence_usage that is built from the host "
              "selection, trust and state read at construction, so it has no encoding")


# Unclosed brackets are a syntax error for each parser, which no recursion limit decides. The error that names a key
# uses a count well under the nesting depth at which the YAML C scanner starts refusing on its own, so the class of the
# error is the parser's and does not follow the PyYAML or libyaml build.
gate("markdown-yaml-of-5000-unclosed-brackets-without-a-key", NORMALIZED, b"---\na: " + b"[" * 5_000 + b"\n---\n")
unreadable("markdown-yaml-of-500-unclosed-brackets-names-a-key", NORMALIZED, b"---\nusage_policy: " + b"[" * 500 + b"\n---\n")
# Brackets nested deeper than either parser accepts make it give up, as a RecursionError or as a scanner error depending
# on the build. The manifest reader then goes on with the next line, and the markdown reader treats the file as one that
# holds no claim.
DEEPEST = 100_000
gate("manifest-line-too-deep-to-parse-then-a-claim", MANIFEST, b"[" * DEEPEST + b"\n" + b'{"usage_policy": 1}\n')
gate("markdown-yaml-too-deep-to-parse-without-a-key", NORMALIZED, b"---\na: " + b"[" * DEEPEST + b"\n---\n")
