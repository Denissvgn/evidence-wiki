"""Conformance cases for ``_core_packets``: inputs and the intended outcome of each.

The stem holds the checks of a packet delivery that read only bytes a caller hands in: the
portable path rule, the strict JSON reader and the validation of a delivery's manifest
against its files, plus its constants: the profile and validator identities, the manifest's
name and the member and depth bounds. All of it decides from its arguments alone and is
covered completely. A value case names no value; capture stores what the basis returns. A
refusal case names the class reference and message it expects and, as ``guard``, the
expression or statement of the stem the exception comes from. Digests are built here from
literals with the standard library. Most of these vectors were first captured from
``_qualified_packet``, which defined this code before it moved here; each of those keeps its
id, and that stem's ledger retires it there. ``PROFILE:value`` and
``validate_delivery:files-129-declared-and-present`` were written here. Comments say why an
input was chosen.
"""

import hashlib
import json
from pathlib import Path

from tests import _packet_inputs as packets
from tests._conformance_cases import Cases

CASES = Cases("_core_packets")
INVALID = "stem.IntakeInvalid"
PROFILE = "qualified_context_packet/v1"
MANIFEST = "artifact-manifest.json"
UNSAFE = "unsafe_delivery_path"
MISSING = object()  # a key a manifest builder leaves out

# ----------------------------------------------------------------------------- constants
for name in ("PROFILE", "VALIDATOR", "SUPERSEDED_VALIDATORS", "MANIFEST", "MAX_FILES", "MAX_DEPTH"):
    CASES.constant(name)

# ----------------------------------------------------------------------------- portable_path
PATH_TYPE = "not isinstance(value, str)"
PATH_EMPTY = "not value"
PATH_LONG = "len(value) > 4096"
PATH_EMPTY_PART = "not part"
PATH_DOT = 'part.startswith(".")'
PATH_END = 'part.endswith((".", " "))'
PATH_CHARS = "any(character in part for character in '\\\\:<>\"|?*')"
PATH_CONTROL = "ord(character) < 32"
PATH_DELETE = "ord(character) == 127"
PATH_RESERVED = 're.fullmatch(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\\..*)?", part)'
for slug, text in (
        ("one-letter", "a"), ("nested", "a/b/c.json"), ("spaces-inside", "a b/c d"), ("dash-underscore-digits", "a-b_c/0.1"),
        ("non-ascii", "é/ü.md"), ("emoji", "\U0001f600"), ("lone-surrogate", "a\ud800b"), ("two-dots-inside", "a..b"),
        ("tilde-and-plus-and-equals", "a~+=b"), ("hash-percent-at", "#a%/@b"), ("brackets-braces-parens", "[a]{b}(c)"),
        ("comma-semicolon-quote", "a,b;c'd"), ("exclamation-ampersand-caret", "a!&^b"),
        ("the-first-printable-character", "a b"), ("the-last-ascii-character-before-delete", "a~"),
        ("the-first-non-control-above-delete", "a\x80b"), ("latin-one-no-break-space", "a\xa0b"),
        ("com-zero", "com0"), ("com-ten", "com10"), ("lpt-zero", "lpt0"), ("console", "console"), ("prefixed-reserved-name", "xcon"),
        ("reserved-name-with-a-suffix-letter", "cona"), ("reserved-name-inside-a-longer-first-part", "nulx.txt"),
        ("reserved-name-as-a-directory-prefix-in-a-longer-name", "auxiliary/x"), ("leading-space-before-a-reserved-name", " nul"),
        ("com-one-with-a-letter-after", "com1a"), ("hidden-in-the-middle-of-a-name", "a.b.c"),
        ("manifest-name", MANIFEST), ("4096-characters", "a" * 4096)):
    CASES.value("portable_path", slug, args=[text])
CASES.value("portable_path", "keyword-argument", kwargs={"value": "a/b"})
for slug, item in (("none", None), ("int", 1), ("zero", 0), ("true", True), ("false", False), ("float", 1.5), ("bytes", b"a"),
                   ("bytearray", bytearray(b"a")), ("list", ["a"]), ("tuple", ("a",)), ("dict", {"a": 1}), ("empty-list", []),
                   ("path", Path("a/b")), ("set", {"a"})):
    CASES.refusal("portable_path", f"type-{slug}", args=[item], raises=INVALID, message=UNSAFE, guard=PATH_TYPE,
                  backstop=PATH_EMPTY if slug in ("none", "zero", "false", "empty-list") else [])
CASES.refusal("portable_path", "empty", args=[""], raises=INVALID, message=UNSAFE, guard=PATH_EMPTY, backstop=PATH_EMPTY_PART)
CASES.refusal("portable_path", "4097-characters", args=["a" * 4097], raises=INVALID, message=UNSAFE, guard=PATH_LONG)
CASES.refusal("portable_path", "very-long-in-parts", args=["/".join(["a" * 63] * 66)], raises=INVALID, message=UNSAFE, guard=PATH_LONG)
for slug, text in (("leading-slash", "/a"), ("trailing-slash", "a/"), ("double-slash", "a//b"), ("only-a-slash", "/"), ("two-slashes", "//")):
    CASES.refusal("portable_path", f"empty-part-{slug}", args=[text], raises=INVALID, message=UNSAFE, guard=PATH_EMPTY_PART)
for slug, text in (("hidden-file", ".a"), ("current-directory", "a/./b"), ("parent-directory", "a/../b"), ("single-dot", "."),
                   ("hidden-last-part", "a/.git"), ("hidden-first-part", ".git/a"), ("only-dots", "...")):
    CASES.refusal("portable_path", f"dot-{slug}", args=[text], raises=INVALID, message=UNSAFE, guard=PATH_DOT,
                  backstop=PATH_END if slug in ("current-directory", "parent-directory", "single-dot", "only-dots") else [])
for slug, text in (("trailing-dot", "a."), ("trailing-dot-in-the-middle", "a./b"), ("trailing-space", "a "), ("trailing-space-in-the-middle", "a /b"),
                   ("trailing-dot-after-extension", "a.json."), ("trailing-space-last", "a/b ")):
    CASES.refusal("portable_path", f"end-{slug}", args=[text], raises=INVALID, message=UNSAFE, guard=PATH_END)
for slug, character in (("backslash", "\\"), ("colon", ":"), ("less-than", "<"), ("greater-than", ">"), ("double-quote", '"'),
                        ("pipe", "|"), ("question-mark", "?"), ("asterisk", "*")):
    CASES.refusal("portable_path", f"character-{slug}", args=[f"a/b{character}c"], raises=INVALID, message=UNSAFE, guard=PATH_CHARS)
    CASES.refusal("portable_path", f"character-{slug}-alone", args=[character], raises=INVALID, message=UNSAFE, guard=PATH_CHARS)
for slug, character in (("nul", "\x00"), ("start-of-heading", "\x01"), ("tab", "\t"), ("lf", "\n"), ("vertical-tab", "\x0b"),
                        ("form-feed", "\x0c"), ("cr", "\r"), ("escape", "\x1b"), ("unit-separator", "\x1f")):
    CASES.refusal("portable_path", f"control-{slug}", args=[f"a/b{character}c"], raises=INVALID, message=UNSAFE, guard=PATH_CONTROL)
CASES.refusal("portable_path", "control-crlf", args=["a\r\nb"], raises=INVALID, message=UNSAFE, guard=PATH_CONTROL)
CASES.refusal("portable_path", "control-trailing-lf", args=["a\n"], raises=INVALID, message=UNSAFE, guard=PATH_CONTROL)
CASES.refusal("portable_path", "delete", args=["a\x7fb"], raises=INVALID, message=UNSAFE, guard=PATH_DELETE)
for slug, text in (("con", "con"), ("upper", "CON"), ("mixed-case", "Con"), ("prn", "prn"), ("aux", "aux"), ("nul", "nul"),
                   ("com1", "com1"), ("com9", "com9"), ("com5-upper", "COM5"), ("lpt1", "lpt1"), ("lpt9", "lpt9"), ("lpt3-mixed", "Lpt3"),
                   ("with-an-extension", "con.txt"), ("with-a-long-extension", "nul.tar.gz"), ("with-an-empty-extension-then-text", "aux.x"),
                   ("with-an-extension-of-dots", "prn.a.b"), ("in-a-directory", "a/con"), ("as-a-directory", "con/a"),
                   ("in-the-middle", "a/nul/b"), ("com-with-an-extension", "com2.json"), ("extension-with-a-space", "con.a b"),
                   ("extension-with-non-ascii", "con.é"), ("extension-with-a-dash", "lpt1.-")):
    CASES.refusal("portable_path", f"reserved-{slug}", args=[text], raises=INVALID, message=UNSAFE, guard=PATH_RESERVED)

# ----------------------------------------------------------------------------- strict_json
JSON_PARSE = 'json.loads(data.decode("utf-8"), object_pairs_hook=pairs, parse_constant=nonfinite)'
BAD_JSON = "invalid_delivery_json"
BOUND = "delivery_json_bound_exceeded"
DUPLICATE_KEY = 'raise IntakeInvalid("duplicate_delivery_key")'
NONFINITE = 'raise IntakeInvalid("nonfinite_delivery_number")'
NODE_BOUND = "count > 250_000"
DEPTH_BOUND = "depth > MAX_DEPTH"


def nest_lists(levels, leaf="0"):
    return ("[" * levels + leaf + "]" * levels).encode()


def nest_dicts(levels, leaf="0"):
    return ('{"a":' * levels + leaf + "}" * levels).encode()


for slug, data in (
        ("object", b'{"a": 1}'), ("empty-object", b"{}"), ("empty-array", b"[]"), ("array", b"[1, 2.5, true, null, \"x\"]"),
        ("string", b'"x"'), ("integer", b"7"), ("negative-zero", b"-0"), ("float-negative-zero", b"-0.0"), ("float", b"1.5"),
        ("true", b"true"), ("null", b"null"), ("padded-with-whitespace", b" \t\r\n{\"a\":1} \n"),
        ("overflowing-float-is-infinity", b"1e999"), ("huge-exponent-negative", b"-1e999"), ("tiny-float", b"1e-999"),
        ("big-integer", b"1" + b"0" * 300), ("integer-4300-digits", b"1" + b"0" * 4299),
        ("keys-keep-their-order", b'{"b":1,"a":2,"c":{"z":1,"y":2}}'),
        ("same-key-in-sibling-objects", b'[{"a":1},{"a":2}]'), ("keys-differing-in-case", b'{"a":1,"A":2}'),
        ("non-ascii-text", "{\"é\": \"ü\"}".encode()), ("escaped-text", b'{"a":"\\u00e9\\n\\t"}'), ("escaped-lone-surrogate", b'"\\ud800"'),
        ("escaped-surrogate-pair", b'"\\ud83d\\ude00"'), ("raw-astral-character", "\"\U0001f600\"".encode()),
        ("bytearray-input", bytearray(b'{"a":1}')), ("nan-as-a-string", b'"NaN"'), ("nan-as-a-key", b'{"NaN":1}'),
        ("depth-limit-lists", nest_lists(64)), ("depth-limit-dicts", nest_dicts(64)), ("depth-limit-mixed", b'[{"a":[{"a":' * 8 + b'0' + b'}]}]' * 8),
        ("depth-limit-empty-containers", b"[" * 64 + b"]" * 64),
        ("object-with-nested-containers-at-depth", b'{"a":' + nest_lists(63) + b"}"),
        ("wide-and-shallow", b"[" + b",".join([b"[]"] * 50) + b"]")):
    CASES.value("strict_json", slug, args=[data])
CASES.value("strict_json", "keyword-argument", kwargs={"data": b"[1]"})
# The count of nodes is the root plus every element and value; 250,000 are accepted and one more is not. The accepted
# document is given to ``validate_delivery`` below, where it is refused for not being an object, so no 750 kB result is stored.
CASES.refusal("strict_json", "node-limit-plus-one", args=[b"[" + b",".join([b"0"] * 250_000) + b"]"], raises=INVALID, message=BOUND,
              guard=NODE_BOUND)
for slug, data in (("lists-65-deep-with-a-leaf", nest_lists(65)), ("lists-66-empty", b"[" * 66 + b"]" * 66),
                   ("dicts-65-deep-with-a-leaf", nest_dicts(65)), ("mixed-65-deep", b'[{"a":' * 32 + b"[0]" + b"}]" * 32),
                   ("lists-1000-deep", nest_lists(1000)), ("lists-2000-deep-empty", b"[" * 2000 + b"]" * 2000)):
    CASES.refusal("strict_json", f"depth-{slug}", args=[data], raises=INVALID, message=BOUND, guard=DEPTH_BOUND)
# Far past the depth the parser itself runs out of stack, and the error is reported as invalid JSON.
CASES.refusal("strict_json", "parser-recursion-lists", args=[b"[" * 150_000], raises=INVALID, message=BAD_JSON,
              guard=JSON_PARSE)
for slug, data in (("empty", b""), ("whitespace-only", b" \n"), ("truncated-object", b'{"a":'), ("unterminated-string", b'"a'),
                   ("trailing-comma", b"[1,]"), ("single-quotes", b"{'a':1}"), ("two-values", b"1 2"), ("trailing-text", b"{} x"),
                   ("leading-zero", b"01"), ("bare-word", b"nothing"), ("capital-true", b"True"), ("comment", b"[1] // x"),
                   ("unquoted-key", b"{a:1}"), ("plus-sign", b"+1"), ("hex-number", b"0x1"), ("lone-minus", b"-"),
                   ("raw-control-in-string", b'"a\nb"'), ("raw-tab-in-string", b'"a\tb"'), ("bad-escape", b'"\\x"'),
                   ("short-unicode-escape", b'"\\u12"'), ("byte-order-mark", b'\xef\xbb\xbf{"a":1}'),
                   ("integer-4301-digits", b"1" + b"0" * 4300), ("lone-open-bracket", b"["), ("only-a-comma", b","),
                   ("array-without-commas", b"[1 2]"), ("colon-without-a-key", b'{:1}')):
    CASES.refusal("strict_json", f"invalid-{slug}", args=[data], raises=INVALID, message=BAD_JSON, guard=JSON_PARSE)
for slug, data in (("invalid-start-byte", b"\xff"), ("truncated-sequence", b'"\xc3"'), ("overlong-nul", b"\xc0\x80"),
                   ("encoded-surrogate", b'"\xed\xa0\x80"'), ("latin-one-text", "\"é\"".encode("latin-1")),
                   ("utf-16-text", '{"a":1}'.encode("utf-16")), ("continuation-byte-alone", b"\x80"), ("beyond-unicode", b'"\xf4\x90\x80\x80"')):
    CASES.refusal("strict_json", f"undecodable-{slug}", args=[data], raises=INVALID, message=BAD_JSON, guard=JSON_PARSE)
# A repeated key and a non-finite constant are refused by hooks that raise inside the parser; the
# parser's caller treats that as invalid JSON, so the stable reason is the same.
for slug, data in (("top-level", b'{"a":1,"a":2}'), ("same-value", b'{"a":1,"a":1}'), ("nested", b'{"x":{"a":1,"a":2}}'),
                   ("inside-an-array", b'[{"a":1,"a":2}]'), ("deep", b'{"a":[{"b":{"c":1,"c":2}}]}'),
                   ("escaped-spelling", b'{"a":1,"\\u0061":2}'), ("empty-key", b'{"":1,"":2}'), ("three-times", b'{"a":1,"b":2,"a":3}')):
    CASES.refusal("strict_json", f"duplicate-{slug}", args=[data], raises=INVALID, message=BAD_JSON, guard=DUPLICATE_KEY)
for slug, data in (("nan", b"NaN"), ("infinity", b"Infinity"), ("negative-infinity", b"-Infinity"), ("nan-in-an-array", b"[NaN]"),
                   ("infinity-in-an-object", b'{"a":Infinity}'), ("nested-negative-infinity", b'{"a":[[-Infinity]]}')):
    CASES.refusal("strict_json", f"nonfinite-{slug}", args=[data], raises=INVALID, message=BAD_JSON, guard=NONFINITE)
# Arguments that are not bytes escape from the decode call.
for slug, item, kind in (("string", '{"a":1}', "str"), ("none", None, "NoneType"), ("int", 1, "int"), ("list", [b"{}"], "list"),
                         ("dict", {}, "dict")):
    CASES.refusal("strict_json", f"argument-{slug}", args=[item], raises="builtins.AttributeError",
                  message=f"'{kind}' object has no attribute 'decode'", guard='data.decode("utf-8")')

# ----------------------------------------------------------------------------- validate_delivery
SOURCE = "src-1"
PACKET = b'{"packet":1}'
INVALID_MANIFEST = "delivery_manifest_invalid"
INVALID_PROVENANCE = "delivery_provenance_invalid"
INVALID_MEMBERS = "delivery_members_invalid"
MEMBERS_MISMATCH = "delivery_members_mismatch"
CHECKSUM = "delivery_checksum_mismatch"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def entry(name_, data, **changes):
    value = {"path": name_, "size_bytes": len(data), "sha256": sha(data)}
    for key, new in changes.items():
        if new is MISSING:
            del value[key]
        else:
            value[key] = new
    return value


def invocation(**changes):
    value = {"executed_by": "external_worker", "argv": ["run"], "plugins_enabled": False, "hooks_enabled": False,
             "network_access": False}
    for key, new in changes.items():
        if new is MISSING:
            del value[key]
        else:
            value[key] = new
    return value


def manifest(**changes):
    value = {"schema_version": "1", "artifact_kind": "codebase_evidence", "source_id": SOURCE, "intake_profile": PROFILE,
             "generated_at": "2026-01-01T00:00:00Z", "producer": {"name": "p", "version": "1"}, "invocation": invocation(),
             "files": [entry("packet.json", PACKET)], "packet_path": "packet.json"}
    for key, new in changes.items():
        if new is MISSING:
            del value[key]
        else:
            value[key] = new
    return value


def render(value):
    return json.dumps(value).encode()


def files_of(value=None, **members):
    """A delivery: the manifest bytes and the packet, plus any named members."""
    result = {MANIFEST: render(manifest() if value is None else value), "packet.json": PACKET}
    result.update(members)
    return result


def refuse(slug, reason, guard, value=None, source=SOURCE, backstop=(), **members):
    CASES.refusal("validate_delivery", slug, args=[files_of(value, **members), source], raises=INVALID, message=reason, guard=guard,
                  backstop=backstop)


def accept(slug, value=None, source=SOURCE, **members):
    CASES.value("validate_delivery", slug, args=[files_of(value, **members), source])


accept("minimal-delivery")
CASES.value("validate_delivery", "keyword-arguments", kwargs={"source_id": SOURCE, "files": files_of()})
accept("extra-manifest-fields-are-kept", manifest(extra={"k": [1, 2]}, note="x"))
accept("another-source-id", manifest(source_id="other:id/1"), source="other:id/1")
accept("source-id-absent-from-the-manifest-and-none", {k: v for k, v in manifest().items() if k != "source_id"}, source=None)
accept("padded-provenance-text", manifest(generated_at="  t  ", producer={"name": " n ", "version": " v "}, invocation=invocation(argv=[" a "])))
accept("several-arguments", manifest(invocation=invocation(argv=["a", "b", "--c"])))
accept("producer-with-extra-fields", manifest(producer={"name": "p", "version": "1", "extra": 1}))
accept("invocation-with-extra-fields", manifest(invocation=invocation(extra=True)))
two = {"a/b.json": b"[1]", "c.md": b"# x", "d.txt": b""}
accept("three-nested-members", manifest(files=[entry("a/b.json", two["a/b.json"]), entry("c.md", two["c.md"]), entry("d.txt", two["d.txt"]),
                                               entry("packet.json", PACKET)]), **two)
accept("members-declared-in-any-order", manifest(files=[entry("d.txt", b""), entry("packet.json", PACKET)]), **{"d.txt": b""})
# Deliveries of the packets the validator itself publishes as conformance documents: the delivery's checks go by the bytes,
# and a packet that the validator refuses is delivered as well as one it accepts.
for slug, name in (("a-v1-packet", "v1-json-without-knowledge"), ("a-v2-packet", "v2-json-without-knowledge"),
                   ("a-v2-packet-with-markdown-content", "v2-markdown-without-knowledge"), ("a-packet-the-validator-refuses", "v1-uppercase-packet-id")):
    data = packets.packet(name)
    accept(f"delivery-of-{slug}", manifest(files=[entry("packet.json", data)]), **{"packet.json": data})
data = packets.packet("v1-json-without-knowledge")
refuse("packet-changed-by-one-byte-after-it-was-summed", CHECKSUM, 'item.get("sha256") != hashlib.sha256(files[path]).hexdigest()',
       manifest(files=[entry("packet.json", data)]), **{"packet.json": data[:-2] + b" \n"})
refuse("packet-with-a-lf-added-after-it-was-summed", CHECKSUM, 'item["size_bytes"] != len(files[path])',
       manifest(files=[entry("packet.json", data)]), backstop='item.get("sha256") != hashlib.sha256(files[path]).hexdigest()',
       **{"packet.json": data + b"\n"})
CASES.value("validate_delivery", "packet-is-a-nested-member", args=[
    {MANIFEST: render(manifest(files=[entry("a/p.json", b"{}")], packet_path="a/p.json")), "a/p.json": b"{}"}, SOURCE])
CASES.value("validate_delivery", "member-with-non-ascii-bytes", args=[
    {MANIFEST: render(manifest(files=[entry("packet.json", b"\xff\x00\xfe")])), "packet.json": b"\xff\x00\xfe"}, SOURCE])
CASES.value("validate_delivery", "member-is-a-bytearray", args=[
    {MANIFEST: render(manifest()), "packet.json": bytearray(PACKET)}, SOURCE])
CASES.value("validate_delivery", "files-128-entries", args=[
    {MANIFEST: render(manifest(files=[entry(f"f{i}.json", b"") for i in range(127)] + [entry("packet.json", PACKET)])),
     "packet.json": PACKET, **{f"f{i}.json": b"" for i in range(127)}}, SOURCE])

# The manifest itself.
CASES.refusal("validate_delivery", "no-files-at-all", args=[{}, SOURCE], raises=INVALID, message="delivery_manifest_missing",
              guard="MANIFEST not in files")
CASES.refusal("validate_delivery", "only-the-packet", args=[{"packet.json": PACKET}, SOURCE], raises=INVALID,
              message="delivery_manifest_missing", guard="MANIFEST not in files")
CASES.refusal("validate_delivery", "manifest-named-with-another-case", args=[{"Artifact-Manifest.json": render(manifest()), "packet.json": PACKET}, SOURCE],
              raises=INVALID, message="delivery_manifest_missing", guard="MANIFEST not in files")
for slug, data in (("invalid-json", b"{"), ("empty", b""), ("duplicate-key", b'{"a":1,"a":2}'), ("nan", b'{"a":NaN}'),
                   ("undecodable", b"\xff"), ("deep", nest_lists(65))):
    CASES.refusal("validate_delivery", f"manifest-{slug}", args=[{MANIFEST: data}, SOURCE], raises=INVALID,
                  message={"deep": BOUND}.get(slug, BAD_JSON), guard={"deep": DEPTH_BOUND}.get(slug, {"duplicate-key": DUPLICATE_KEY, "nan": NONFINITE}.get(slug, JSON_PARSE)))
for slug, data in (("array", b"[]"), ("string", b'"x"'), ("number", b"1"), ("null", b"null"), ("true", b"true"), ("empty-array-of-manifests", b"[{}]")):
    CASES.refusal("validate_delivery", f"manifest-is-{slug}", args=[{MANIFEST: data}, SOURCE], raises=INVALID, message=INVALID_MANIFEST,
                  guard="not isinstance(manifest, dict)")
CASES.refusal("validate_delivery", "manifest-is-a-string", args=[{MANIFEST: "{}"}, SOURCE], raises="builtins.AttributeError",
              message="'str' object has no attribute 'decode'", guard='data.decode("utf-8")')
CASES.refusal("validate_delivery", "files-is-none", args=[None, SOURCE], raises="builtins.TypeError",
              message="argument of type 'NoneType' is not a container or iterable", guard="MANIFEST not in files")
for slug, field, value in (("schema-missing", "schema_version", MISSING), ("schema-two", "schema_version", "2"), ("schema-number", "schema_version", 1),
                           ("schema-float", "schema_version", 1.0), ("schema-true", "schema_version", True)):
    refuse(slug, INVALID_MANIFEST, 'manifest.get("schema_version") != "1"', manifest(**{field: value}))
for slug, value in (("missing", MISSING), ("other", "document"), ("case", "Codebase_Evidence")):
    refuse(f"kind-{slug}", INVALID_MANIFEST, 'manifest.get("artifact_kind") != "codebase_evidence"', manifest(artifact_kind=value))
for slug, value, source in (("other", "other", SOURCE), ("case", "SRC-1", SOURCE), ("none-against-a-source", None, SOURCE),
                            ("missing-against-a-source", MISSING, SOURCE)):
    refuse(f"source-{slug}", INVALID_MANIFEST, 'manifest.get("source_id") != source_id', manifest(source_id=value), source=source)
refuse("source-argument-differs", INVALID_MANIFEST, 'manifest.get("source_id") != source_id', source="src-2")
refuse("source-argument-is-none-and-the-manifest-names-one", INVALID_MANIFEST, 'manifest.get("source_id") != source_id', source=None)
for slug, value in (("missing", MISSING), ("other", "other_profile/v1"), ("padded", PROFILE + " "), ("previous-version", "qualified_context_packet/v0")):
    refuse(f"profile-{slug}", INVALID_MANIFEST, 'manifest.get("intake_profile") != PROFILE', manifest(intake_profile=value))
# The checks of the first group run in this order; each case also breaks the next group, which is not reached.
refuse("manifest-checks-come-before-the-provenance-checks", INVALID_MANIFEST, 'manifest.get("schema_version") != "1"',
       manifest(schema_version="2", generated_at=MISSING, producer=None))
refuse("manifest-checks-come-before-the-members-checks", INVALID_MANIFEST, 'manifest.get("intake_profile") != PROFILE',
       manifest(intake_profile="x", files=[]))

# The provenance.
PROV_TIME_TYPE = 'not isinstance(manifest.get("generated_at"), str)'
PROV_TIME_BLANK = 'not manifest["generated_at"].strip()'
PROV_PRODUCER = "not isinstance(producer, dict)"
PROV_PRODUCER_TEXT = 'not all(isinstance(producer.get(key), str) and producer[key].strip() for key in ("name", "version"))'
PROV_INVOCATION = "not isinstance(invocation, dict)"
PROV_EXECUTED = 'invocation.get("executed_by") != "external_worker"'
PROV_ARGV_TYPE = 'not isinstance(invocation.get("argv"), list)'
PROV_ARGV_EMPTY = 'not invocation["argv"]'
PROV_ARGV_TEXT = "not all(isinstance(item, str) and item.strip() for item in invocation[\"argv\"])"
PROV_FLAGS = 'any(invocation.get(key) is not False for key in ("plugins_enabled", "hooks_enabled", "network_access"))'
for slug, value in (("missing", MISSING), ("a-number", 5)):
    refuse(f"generated-at-{slug}", INVALID_PROVENANCE, PROV_TIME_TYPE, manifest(generated_at=value))
for slug, value in (("empty", ""), ("tab-and-newline", "\t\n"), ("no-break-space", "\xa0")):
    refuse(f"generated-at-blank-{slug}", INVALID_PROVENANCE, PROV_TIME_BLANK, manifest(generated_at=value))
for slug, value in (("missing", MISSING), ("a-string", "p")):
    refuse(f"producer-{slug}", INVALID_PROVENANCE, PROV_PRODUCER, manifest(producer=value))
for slug, producer in (("no-name", {"version": "1"}), ("no-version", {"name": "p"}), ("blank-version", {"name": "p", "version": "\t"}),
                       ("name-a-number", {"name": 1, "version": "1"}), ("version-none", {"name": "p", "version": None})):
    refuse(f"producer-fields-{slug}", INVALID_PROVENANCE, PROV_PRODUCER_TEXT, manifest(producer=producer))
for slug, value in (("missing", MISSING), ("a-list", [invocation()])):
    refuse(f"invocation-{slug}", INVALID_PROVENANCE, PROV_INVOCATION, manifest(invocation=value))
for slug, value in (("missing", MISSING), ("other", "internal"), ("case", "External_Worker")):
    refuse(f"executed-by-{slug}", INVALID_PROVENANCE, PROV_EXECUTED, manifest(invocation=invocation(executed_by=value)))
for slug, value in (("missing", MISSING), ("none", None), ("a-string", "run")):
    refuse(f"argv-{slug}", INVALID_PROVENANCE, PROV_ARGV_TYPE, manifest(invocation=invocation(argv=value)),
           backstop=PROV_ARGV_EMPTY if slug == "none" else [])
refuse("argv-empty", INVALID_PROVENANCE, PROV_ARGV_EMPTY, manifest(invocation=invocation(argv=[])))
for slug, argv in (("a-number", [1]), ("blank", [" "]), ("second-blank", ["a", " "]), ("second-a-number", ["a", 2])):
    refuse(f"argv-item-{slug}", INVALID_PROVENANCE, PROV_ARGV_TEXT, manifest(invocation=invocation(argv=argv)))
for flag in ("plugins_enabled", "hooks_enabled", "network_access"):
    for slug, value in (("true", True), ("missing", MISSING), ("zero", 0)):
        refuse(f"{flag.replace('_', '-')}-{slug}", INVALID_PROVENANCE, PROV_FLAGS, manifest(invocation=invocation(**{flag: value})))
# Ordering inside the provenance: the first failing check names nothing different, so only the later ones are pinned by acceptance above;
# a wrong provenance is reported before the members are looked at.
refuse("provenance-comes-before-the-members-checks", INVALID_PROVENANCE, PROV_TIME_TYPE, manifest(generated_at=None, files=[], packet_path=None))
refuse("provenance-type-error-order-producer-before-invocation", INVALID_PROVENANCE, PROV_PRODUCER, manifest(producer=None, invocation=None))

# The declared members.
MEMBER_LIST = "not isinstance(declared, list)"
MEMBER_COUNT = "not 1 <= len(declared) <= MAX_FILES"
MEMBER_ITEM = "not isinstance(item, dict)"
MEMBER_IS_MANIFEST = "path == MANIFEST"
MEMBER_DUPLICATE = "path in paths"
MEMBER_ABSENT = "path not in files"
SIZE_TYPE = 'type(item.get("size_bytes")) is not int'
SIZE_VALUE = 'item["size_bytes"] != len(files[path])'
DIGEST = 'item.get("sha256") != hashlib.sha256(files[path]).hexdigest()'
UNDECLARED = "paths != set(files) - {MANIFEST}"
for slug, value in (("missing", MISSING), ("none", None), ("a-dict", {"packet.json": 1}), ("a-string", "packet.json"), ("a-tuple-like", 1)):
    refuse(f"files-{slug}", INVALID_MEMBERS, MEMBER_LIST, manifest(files=value),
           backstop=MEMBER_ITEM if slug in ("a-dict", "a-string") else [])
refuse("files-empty", INVALID_MEMBERS, MEMBER_COUNT, manifest(files=[]))
CASES.refusal("validate_delivery", "files-129-entries", args=[files_of(manifest(files=[None] * 129)), SOURCE], raises=INVALID,
              message=INVALID_MEMBERS, guard=MEMBER_COUNT, backstop=MEMBER_ITEM)
# One member past the bound, each declared correctly and present: only the count refuses it.
CASES.refusal("validate_delivery", "files-129-declared-and-present", args=[
    {MANIFEST: render(manifest(files=[entry(f"f{i}.json", b"") for i in range(128)] + [entry("packet.json", PACKET)])),
     "packet.json": PACKET, **{f"f{i}.json": b"" for i in range(128)}}, SOURCE], raises=INVALID, message=INVALID_MEMBERS,
    guard=MEMBER_COUNT)
for slug, item in (("none", None), ("a-string", "packet.json")):
    refuse(f"member-{slug}", INVALID_MEMBERS, MEMBER_ITEM, manifest(files=[item]))
refuse("member-after-a-valid-one-is-not-an-object", INVALID_MEMBERS, MEMBER_ITEM, manifest(files=[entry("packet.json", PACKET), 5]))
PATH_OF_MEMBER = 'portable_path(item.get("path"))'
for slug, value in (("missing", MISSING), ("empty", ""), ("absolute", "/packet.json"), ("hidden", ".packet.json"),
                    ("reserved", "con.json"), ("4097-characters", "a" * 4097)):
    refuse(f"member-path-{slug}", UNSAFE, PATH_OF_MEMBER, manifest(files=[entry("packet.json", PACKET, path=value)]))
refuse("member-path-unsafe-before-the-other-fields", UNSAFE, PATH_OF_MEMBER,
       manifest(files=[entry("packet.json", PACKET, path="..", size_bytes=1, sha256="x")]))
refuse("member-is-the-manifest", MEMBERS_MISMATCH, MEMBER_IS_MANIFEST, manifest(files=[entry(MANIFEST, b"x"), entry("packet.json", PACKET)]))
refuse("member-is-the-manifest-first-and-alone", MEMBERS_MISMATCH, MEMBER_IS_MANIFEST, manifest(files=[entry(MANIFEST, files_of()[MANIFEST])]))
refuse("member-listed-twice", MEMBERS_MISMATCH, MEMBER_DUPLICATE, manifest(files=[entry("packet.json", PACKET), entry("packet.json", PACKET)]))
refuse("member-listed-twice-not-adjacent", MEMBERS_MISMATCH, MEMBER_DUPLICATE,
       manifest(files=[entry("packet.json", PACKET), entry("a.txt", b"a"), entry("packet.json", PACKET)]), **{"a.txt": b"a"})
refuse("member-not-among-the-files", MEMBERS_MISMATCH, MEMBER_ABSENT, manifest(files=[entry("packet.json", PACKET), entry("gone.txt", b"")]))
refuse("member-path-differs-in-case", MEMBERS_MISMATCH, MEMBER_ABSENT, manifest(files=[entry("Packet.json", PACKET)]))
refuse("an-absent-member-before-a-bad-checksum", MEMBERS_MISMATCH, MEMBER_ABSENT,
       manifest(files=[entry("gone.txt", b""), entry("packet.json", PACKET, size_bytes=99)]))
refuse("a-bad-checksum-before-an-absent-member", CHECKSUM, SIZE_VALUE,
       manifest(files=[entry("packet.json", PACKET, size_bytes=99), entry("gone.txt", b"")]))
refuse("a-duplicate-before-a-bad-checksum", MEMBERS_MISMATCH, MEMBER_DUPLICATE,
       manifest(files=[entry("packet.json", PACKET), entry("packet.json", PACKET, size_bytes=1)]))
for slug, value in (("missing", MISSING), ("none", None), ("a-string", str(len(PACKET))), ("a-float", float(len(PACKET))), ("true", True),
                    ("false", False)):
    refuse(f"size-{slug}", CHECKSUM, SIZE_TYPE, manifest(files=[entry("packet.json", PACKET, size_bytes=value)]),
           backstop=SIZE_VALUE if slug in ("none", "a-string", "true", "false") else [])
# A boolean equals the integers 0 and 1, so only the exact type check refuses a one-byte and an empty member that declare it.
for slug, data, value in (("true-for-a-one-byte-member", b"x", True), ("false-for-an-empty-member", b"", False)):
    refuse(f"size-{slug}", CHECKSUM, SIZE_TYPE, manifest(files=[entry("packet.json", PACKET), entry("one.txt", data, size_bytes=value)]),
           backstop=[], **{"one.txt": data})
for slug, value in (("one-more", len(PACKET) + 1), ("one-less", len(PACKET) - 1), ("zero", 0)):
    refuse(f"size-{slug}", CHECKSUM, SIZE_VALUE, manifest(files=[entry("packet.json", PACKET, size_bytes=value)]))
for slug, value in (("missing", MISSING), ("upper-case", sha(PACKET).upper()), ("of-other-bytes", sha(PACKET + b" ")),
                    ("with-a-prefix", "sha256:" + sha(PACKET)), ("truncated", sha(PACKET)[:-1]), ("a-number", 5)):
    refuse(f"sha256-{slug}", CHECKSUM, DIGEST, manifest(files=[entry("packet.json", PACKET, sha256=value)]))
refuse("the-second-member-has-the-bad-digest", CHECKSUM, DIGEST,
       manifest(files=[entry("a.txt", b"a"), entry("packet.json", PACKET, sha256="0" * 64)]), **{"a.txt": b"a"})
refuse("size-is-checked-before-the-digest-but-both-give-one-reason", CHECKSUM, SIZE_VALUE,
       manifest(files=[entry("packet.json", PACKET, size_bytes=1, sha256="x")]), backstop=DIGEST)
CASES.refusal("validate_delivery", "a-file-the-manifest-does-not-declare", args=[files_of(**{"extra.txt": b"x"}), SOURCE], raises=INVALID,
              message=MEMBERS_MISMATCH, guard=UNDECLARED)
CASES.refusal("validate_delivery", "an-undeclared-file-after-a-bad-checksum-is-not-reached", args=[
    files_of(manifest(files=[entry("packet.json", PACKET, size_bytes=1)]), **{"extra.txt": b"x"}), SOURCE], raises=INVALID, message=CHECKSUM,
    guard=SIZE_VALUE)
CASES.refusal("validate_delivery", "an-undeclared-file-before-the-packet-path-is-checked", args=[
    files_of(manifest(packet_path=None), **{"extra.txt": b"x"}), SOURCE], raises=INVALID, message=MEMBERS_MISMATCH, guard=UNDECLARED)

# The packet path.
PACKET_PATH = 'portable_path(manifest.get("packet_path"))'
for slug, value in (("missing", MISSING), ("empty", ""), ("hidden", ".packet.json"), ("reserved", "nul")):
    refuse(f"packet-path-{slug}", UNSAFE, PACKET_PATH, manifest(packet_path=value))
refuse("packet-path-is-not-a-declared-member", "delivery_packet_missing", "packet_path not in paths", manifest(packet_path="other.json"))
refuse("packet-path-differs-in-case", "delivery_packet_missing", "packet_path not in paths", manifest(packet_path="PACKET.json"))
refuse("packet-path-is-the-manifest", "delivery_packet_missing", "packet_path not in paths", manifest(packet_path=MANIFEST))
refuse("packet-path-with-a-trailing-slash", UNSAFE, PACKET_PATH, manifest(packet_path="packet.json/"))

# 250,000 nodes pass the strict reader's bound: only the manifest that is not an object is refused.
CASES.refusal("validate_delivery", "manifest-of-250000-nodes-passes-the-bound", args=[{MANIFEST: b"[" + b",".join([b"0"] * 249_999) + b"]"}, SOURCE],
              raises=INVALID, message=INVALID_MANIFEST, guard="not isinstance(manifest, dict)")
