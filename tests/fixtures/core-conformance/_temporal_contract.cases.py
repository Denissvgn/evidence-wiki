"""Conformance cases for ``_temporal_contract``: inputs and the intended outcome of each.

The stem validates claims about when a source was published, became available,
was retrieved, measured, in effect and expired, binds an availability receipt to a stored
revision and its proof files, checks who may vouch for it, validates a temporal request, and
decides whether a source qualifies at a cutoff. It reads nothing outside its arguments:
the timestamp, name, digest and object checks and the attestation verifier it uses are
siblings, and with no host bridge loaded the verifier decides which controllers may sign
without asking anything.

Every function is covered completely. A receipt's signature is computed here from the
bytes the authority stem documents, with the standard library alone, and a proof file's
digest from the file's bytes. Instants are written at the boundary, one microsecond either
side, and in zones that differ from the one they are compared in, so that the comparison is
of instants and not of wall-clock text. A refusal case names the expression of the stem it
comes from; where two checks could refuse the same input, the input breaks both and the
case pins the first.
"""

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

from tests._conformance_cases import Cases

CASES = Cases("_temporal_contract")
INVALID = "stem.EvidenceInvalid"
UTC = timezone.utc
US = timedelta(microseconds=1)

for _name in ("SOURCE_SCHEMA", "AVAILABILITY_SCHEMA", "REQUEST_SCHEMA", "RESULT_SCHEMA", "MODES", "BOUNDS"):
    CASES.constant(_name)

SOURCE = "evidence-temporal-source/v1"
AVAILABILITY = "evidence-availability-receipt/v1"
REQUEST = "evidence-temporal-request/v1"
D1 = "sha256:" + "a" * 64
D2 = "sha256:" + "b" * 64
BAD_OBJECT = "invalid_object_fields"
BAD_BOUND = "invalid_list_bound"
NO_ZONE = "timestamp_requires_explicit_timezone"


def refuse(target, slug, reason, guard, *, args=(), kwargs=None, **options):
    CASES.refusal(target, slug, args=list(args), kwargs=kwargs, raises=INVALID, message=reason, guard=guard, **options)


def at(year=2026, month=1, day=1, hour=0, minute=0, second=0, micro=0, zone=UTC):
    return datetime(year, month, day, hour, minute, second, micro, tzinfo=zone)


# ----------------------------------------------------------------------------- require
for slug, condition in (("true", True), ("one", 1), ("text", "x"), ("list", [0]), ("dict", {"": 0}), ("tuple", (None,)),
                        ("minus-one", -1), ("float", 0.5), ("bytes", b"0"), ("object-instance", ValueError("x")),
                        ("false-text", "False")):
    CASES.value("require", f"truthy-{slug}", args=[condition, "reason"])
for slug, condition in (("false", False), ("zero", 0), ("none", None), ("empty-text", ""), ("empty-list", []), ("empty-dict", {}),
                        ("empty-tuple", ()), ("zero-float", 0.0), ("negative-zero", -0.0), ("empty-bytes", b""), ("empty-set", set())):
    refuse("require", f"falsy-{slug}", "named_reason", "not condition", args=[condition, "named_reason"])
refuse("require", "reason-with-text-of-every-kind", "café\r\n\t\U0001f600\ud800", "not condition", args=[False, "café\r\n\t\U0001f600\ud800"])
refuse("require", "empty-reason", "", "not condition", args=[False, ""])
CASES.refusal("require", "reason-is-not-text", args=[False, 5], raises=INVALID, message="5", guard="not condition")
CASES.refusal("require", "reason-is-none", args=[False, None], raises=INVALID, message="None", guard="not condition")
CASES.value("require", "keyword-arguments", kwargs={"condition": True, "reason": "x"})
refuse("require", "keyword-arguments-refused", "x", "not condition", kwargs={"condition": False, "reason": "x"})

# ----------------------------------------------------------------------------- claim
CLAIM_OBJECT = 'exact_object(value, {"value", "basis"})'
UNKNOWN_BASIS = 'item["basis"] == "unknown"'
BASIS_SET = 'item["basis"] in {"source-declared", "provider-asserted"}'
CLAIM_TIME = 'timestamp(item["value"])'


def cl(value, basis="source-declared"):
    return {"value": value, "basis": basis}


UNKNOWN = {"value": None, "basis": "unknown"}
for slug, text in (("zulu", "2026-01-02T03:04:05Z"), ("fraction-one-digit", "2026-01-02T03:04:05.5Z"),
                   ("fraction-six-digits", "2026-01-02T03:04:05.123456Z"), ("offset-zero", "2026-01-02T03:04:05+00:00"),
                   ("offset-negative-zero", "2026-01-02T03:04:05-00:00"), ("offset-ahead", "2026-01-02T03:04:05+05:30"),
                   ("offset-behind", "2026-01-02T03:04:05-08:00"), ("offset-ahead-crosses-the-day", "2026-01-01T01:00:00+02:00"),
                   ("offset-behind-crosses-the-day", "2026-01-01T23:00:00-02:00"), ("fraction-with-offset", "2026-01-02T03:04:05.000001+05:30"),
                   ("leap-day", "2028-02-29T00:00:00Z"), ("first-instant", "0001-01-01T00:00:00Z"), ("last-instant", "9999-12-31T23:59:59.999999Z"),
                   ("largest-offset", "2026-01-02T03:04:05+23:59"), ("midnight", "2026-01-02T00:00:00Z")):
    CASES.value("claim", f"source-declared-{slug}", args=[cl(text)])
CASES.value("claim", "hour-twenty-four-is-the-next-midnight", args=[cl("2026-01-02T24:00:00Z")])
CASES.value("claim", "offset-minute-sixty-is-accepted", args=[cl("2026-01-02T03:04:05+01:60")])
CASES.value("claim", "provider-asserted", args=[cl("2026-01-02T03:04:05Z", "provider-asserted")])
CASES.value("claim", "unknown-with-no-value", args=[UNKNOWN])
CASES.value("claim", "same-instant-in-two-zones-is-one-value", args=[cl("2026-01-02T05:04:05+02:00")])
CASES.value("claim", "key-order-does-not-matter", args=[{"basis": "source-declared", "value": "2026-01-02T03:04:05Z"}])
refuse("claim", "not-an-object-none", BAD_OBJECT, CLAIM_OBJECT, args=[None])
refuse("claim", "not-an-object-list", BAD_OBJECT, CLAIM_OBJECT, args=[["value", "basis"]])
refuse("claim", "not-an-object-text", BAD_OBJECT, CLAIM_OBJECT, args=["2026-01-02T03:04:05Z"])
refuse("claim", "empty-object", BAD_OBJECT, CLAIM_OBJECT, args=[{}])
refuse("claim", "basis-missing", BAD_OBJECT, CLAIM_OBJECT, args=[{"value": "2026-01-02T03:04:05Z"}])
refuse("claim", "value-missing", BAD_OBJECT, CLAIM_OBJECT, args=[{"basis": "unknown"}])
refuse("claim", "extra-field", BAD_OBJECT, CLAIM_OBJECT, args=[{"value": None, "basis": "unknown", "note": 1}])
refuse("claim", "unknown-value-needs-the-basis-unknown", "temporal_unknown_basis_required", UNKNOWN_BASIS, args=[cl(None)])
refuse("claim", "unknown-value-with-provider-basis", "temporal_unknown_basis_required", UNKNOWN_BASIS, args=[cl(None, "provider-asserted")])
refuse("claim", "unknown-value-with-another-basis", "temporal_unknown_basis_required", UNKNOWN_BASIS, args=[cl(None, "other")])
refuse("claim", "unknown-value-with-basis-none", "temporal_unknown_basis_required", UNKNOWN_BASIS, args=[cl(None, None)])
refuse("claim", "known-value-with-basis-unknown", "temporal_claim_basis_unsupported", BASIS_SET, args=[cl("2026-01-02T03:04:05Z", "unknown")])
refuse("claim", "basis-is-another-word", "temporal_claim_basis_unsupported", BASIS_SET, args=[cl("2026-01-02T03:04:05Z", "host-observed")])
refuse("claim", "basis-differs-in-case", "temporal_claim_basis_unsupported", BASIS_SET, args=[cl("2026-01-02T03:04:05Z", "Source-Declared")])
refuse("claim", "basis-with-a-trailing-space", "temporal_claim_basis_unsupported", BASIS_SET, args=[cl("2026-01-02T03:04:05Z", "source-declared ")])
refuse("claim", "basis-is-none", "temporal_claim_basis_unsupported", BASIS_SET, args=[cl("2026-01-02T03:04:05Z", None)])
refuse("claim", "basis-is-empty", "temporal_claim_basis_unsupported", BASIS_SET, args=[cl("2026-01-02T03:04:05Z", "")])
# The basis is judged before the value: a bad basis hides a bad time.
refuse("claim", "bad-basis-is-judged-before-a-bad-time", "temporal_claim_basis_unsupported", BASIS_SET, args=[cl("2026-01-02", "other")])
CASES.refusal("claim", "basis-is-unhashable", args=[cl("2026-01-02T03:04:05Z", ["source-declared"])], raises="builtins.TypeError",
              message="cannot use 'list' as a set element (unhashable type: 'list')", guard=BASIS_SET)
for slug, text in (("no-zone", "2026-01-02T03:04:05"), ("date-only", "2026-01-02"), ("lowercase-zulu", "2026-01-02T03:04:05z"),
                   ("space-separator", "2026-01-02 03:04:05Z"), ("lowercase-t", "2026-01-02t03:04:05Z"), ("fraction-seven-digits", "2026-01-02T03:04:05.1234567Z"),
                   ("fraction-without-digits", "2026-01-02T03:04:05.Z"), ("offset-without-colon", "2026-01-02T03:04:05+0530"),
                   ("offset-hours-only", "2026-01-02T03:04:05+05"), ("offset-with-seconds", "2026-01-02T03:04:05+05:30:15"),
                   ("no-seconds", "2026-01-02T03:04Z"), ("leading-space", " 2026-01-02T03:04:05Z"),
                   ("trailing-newline", "2026-01-02T03:04:05Z\n"), ("trailing-space", "2026-01-02T03:04:05Z "), ("empty", ""),
                   
                   ("basic-format", "20260102T030405Z"), ("comma-fraction", "2026-01-02T03:04:05,5Z"),
                   ("two-zones", "2026-01-02T03:04:05Z+00:00")):
    refuse("claim", f"time-{slug}", NO_ZONE, CLAIM_TIME, args=[cl(text)])
refuse("claim", "time-forty-one-characters", NO_ZONE, CLAIM_TIME, args=[cl("2026-01-02T03:04:05Z" + " " * 22)])
for slug, value in (("int", 1), ("bytes", b"2026-01-02T03:04:05Z"), ("list", ["2026-01-02T03:04:05Z"]), ("zero", 0)):
    refuse("claim", f"time-is-{slug}", NO_ZONE, CLAIM_TIME, args=[cl(value)])
for slug, text in (("minute-sixty", "2026-01-02T03:60:00Z"), ("second-sixty", "2026-01-02T03:04:60Z"),
                   ("month-thirteen", "2026-13-02T03:04:05Z"), ("month-zero", "2026-00-02T03:04:05Z"), ("day-zero", "2026-01-00T03:04:05Z"),
                   ("february-thirtieth", "2026-02-30T03:04:05Z"), ("february-twenty-ninth-in-a-common-year", "2026-02-29T03:04:05Z"),
                   ("year-zero", "0000-01-02T03:04:05Z"), ("offset-over-a-day", "2026-01-02T03:04:05+24:00"),
                   ("full-width-digits", "\uff12026-01-02T03:04:05Z"), ("arabic-indic-digits", "\u0662026-01-02T03:04:05Z")):
    refuse("claim", f"time-{slug}", "invalid_timestamp", CLAIM_TIME, args=[cl(text)])
CASES.refusal("claim", "instant-before-the-first-in-utc", args=[cl("0001-01-01T00:00:00+00:01")], raises="builtins.OverflowError",
              message="date value out of range", guard=CLAIM_TIME)
CASES.refusal("claim", "instant-after-the-last-in-utc", args=[cl("9999-12-31T23:59:59-00:01")], raises="builtins.OverflowError",
              message="date value out of range", guard=CLAIM_TIME)

# ----------------------------------------------------------------------------- interval
INTERVAL_OBJECT = 'exact_object(value, {"start", "end"})'
INTERVAL_START = 'claim(item["start"])'
INTERVAL_END = 'claim(item["end"])'
INTERVAL_ORDER = "start is None or end is None or start <= end"
NOON = "2026-01-01T12:00:00Z"


def iv(start, end):
    return {"start": start, "end": end}


CASES.value("interval", "none", args=[None])
CASES.value("interval", "none-with-open-end", args=[None], kwargs={"open_end": True})
CASES.value("interval", "start-before-end", args=[iv(cl("2026-01-01T00:00:00Z"), cl(NOON))])
CASES.value("interval", "start-equals-end", args=[iv(cl(NOON), cl(NOON))])
CASES.value("interval", "end-one-microsecond-after-start", args=[iv(cl(NOON), cl("2026-01-01T12:00:00.000001Z"))])
CASES.value("interval", "same-instant-in-two-zones", args=[iv(cl("2026-01-01T14:00:00+02:00"), cl(NOON))])
CASES.value("interval", "same-instant-in-two-zones-reversed", args=[iv(cl(NOON), cl("2026-01-01T14:00:00+02:00"))])
CASES.value("interval", "end-later-by-the-clock-and-by-the-instant", args=[iv(cl("2026-01-01T12:00:00+05:00"), cl("2026-01-01T08:00:00Z"))])
CASES.value("interval", "end-earlier-by-the-clock-but-later-by-the-instant", args=[iv(cl("2026-01-01T12:00:00+05:00"), cl("2026-01-01T09:00:00Z"))])
CASES.value("interval", "provider-asserted-ends", args=[iv(cl(NOON, "provider-asserted"), cl("2026-01-01T13:00:00Z", "provider-asserted"))])
CASES.value("interval", "unknown-start-known-end", args=[iv(UNKNOWN, cl(NOON))])
CASES.value("interval", "known-start-unknown-end", args=[iv(cl(NOON), UNKNOWN)])
CASES.value("interval", "both-unknown", args=[iv(UNKNOWN, UNKNOWN)])
CASES.value("interval", "open-end-left-out", args=[iv(cl(NOON), None)], kwargs={"open_end": True})
CASES.value("interval", "open-end-with-an-unknown-end-claim", args=[iv(cl(NOON), UNKNOWN)], kwargs={"open_end": True})
CASES.value("interval", "open-end-with-a-known-end", args=[iv(cl(NOON), cl("2026-01-01T13:00:00Z"))], kwargs={"open_end": True})
CASES.value("interval", "open-end-with-an-unknown-start", args=[iv(UNKNOWN, None)], kwargs={"open_end": True})
CASES.value("interval", "open-end-is-truthy-not-true", args=[iv(cl(NOON), None)], kwargs={"open_end": 1})
CASES.value("interval", "open-end-is-false-with-a-claim-end", args=[iv(cl(NOON), cl(NOON))], kwargs={"open_end": False})
CASES.value("interval", "key-order-does-not-matter", args=[{"end": cl(NOON), "start": cl("2026-01-01T00:00:00Z")}])
refuse("interval", "end-one-microsecond-before-start", "temporal_interval_invalid", INTERVAL_ORDER,
       args=[iv(cl(NOON), cl("2026-01-01T11:59:59.999999Z"))])
refuse("interval", "end-before-start-by-a-day", "temporal_interval_invalid", INTERVAL_ORDER, args=[iv(cl("2026-01-02T00:00:00Z"), cl("2026-01-01T00:00:00Z"))])
refuse("interval", "end-earlier-by-the-instant-but-later-by-the-clock", "temporal_interval_invalid", INTERVAL_ORDER,
       args=[iv(cl("2026-01-01T10:00:00Z"), cl("2026-01-01T12:00:00+05:00"))])
refuse("interval", "end-one-microsecond-before-start-across-zones", "temporal_interval_invalid", INTERVAL_ORDER,
       args=[iv(cl("2026-01-01T14:00:00+02:00"), cl("2026-01-01T11:59:59.999999Z"))])
refuse("interval", "open-end-does-not-excuse-a-reversed-pair", "temporal_interval_invalid", INTERVAL_ORDER,
       args=[iv(cl(NOON), cl("2026-01-01T11:00:00Z"))], kwargs={"open_end": True})
for slug, value in (("list", [1]), ("text", "start"), ("int", 5), ("true", True), ("empty", {}), ("start-only", {"start": UNKNOWN}),
                    ("end-only", {"end": UNKNOWN}), ("extra-field", {"start": UNKNOWN, "end": UNKNOWN, "note": 1})):
    refuse("interval", f"not-an-interval-{slug}", BAD_OBJECT, INTERVAL_OBJECT, args=[value])
refuse("interval", "start-is-none-not-a-claim", BAD_OBJECT, INTERVAL_START, args=[iv(None, cl(NOON))])
refuse("interval", "start-is-none-with-open-end", BAD_OBJECT, INTERVAL_START, args=[iv(None, None)], kwargs={"open_end": True})
refuse("interval", "start-claim-has-an-unsupported-basis", "temporal_claim_basis_unsupported", INTERVAL_START,
       args=[iv(cl(NOON, "other"), cl(NOON))])
refuse("interval", "start-time-has-no-zone", NO_ZONE, INTERVAL_START, args=[iv(cl("2026-01-01T12:00:00"), cl(NOON))])
refuse("interval", "end-is-none-without-open-end", BAD_OBJECT, INTERVAL_END, args=[iv(cl(NOON), None)])
refuse("interval", "end-is-none-with-open-end-false", BAD_OBJECT, INTERVAL_END, args=[iv(cl(NOON), None)], kwargs={"open_end": False})
refuse("interval", "end-is-none-with-open-end-zero", BAD_OBJECT, INTERVAL_END, args=[iv(cl(NOON), None)], kwargs={"open_end": 0})
refuse("interval", "end-is-none-with-open-end-none", BAD_OBJECT, INTERVAL_END, args=[iv(cl(NOON), None)], kwargs={"open_end": None})
refuse("interval", "end-claim-has-an-unsupported-basis", "temporal_claim_basis_unsupported", INTERVAL_END,
       args=[iv(cl(NOON), cl(NOON, "other"))])
refuse("interval", "end-time-has-no-zone", NO_ZONE, INTERVAL_END, args=[iv(cl(NOON), cl("2026-01-01T13:00:00"))])
refuse("interval", "end-is-a-claim-with-a-missing-field", BAD_OBJECT, INTERVAL_END, args=[iv(cl(NOON), {"value": NOON})])
refuse("interval", "open-end-with-a-bad-end-claim", "temporal_claim_basis_unsupported", INTERVAL_END,
       args=[iv(cl(NOON), cl(NOON, "other"))], kwargs={"open_end": True})
# The start is read before the end: a bad start hides a bad end.
refuse("interval", "bad-start-is-judged-before-a-bad-end", "temporal_claim_basis_unsupported", INTERVAL_START,
       args=[iv(cl(NOON, "other"), {})])
refuse("interval", "bad-end-is-judged-before-the-order", BAD_OBJECT, INTERVAL_END, args=[iv(cl(NOON), {})])

# ----------------------------------------------------------------------------- source_times
SOURCE_KEYS = ("schema_version", "asserting_principal", "measurement", "published_at", "available_at", "claimed_retrieved_at",
               "effective", "expires_at", "supersedes", "record_path", "provenance_path")
TEMPORAL_LOOKUP = 'record["descriptor"]["temporal"]'
TEMPORAL_BOOL = "bool(value)"
TEMPORAL_OBJECT = ('exact_object(value, {"schema_version", "asserting_principal", "measurement", "published_at", "available_at",\n'
                   '                                    "claimed_retrieved_at", "effective", "expires_at", "supersedes", "record_path", "provenance_path"})')
TEMPORAL_SCHEMA = 'temporal["schema_version"] == SOURCE_SCHEMA'
TEMPORAL_NAME = 'name(temporal["asserting_principal"])'
TEMPORAL_CLAIM = "claim(temporal[key])"
TEMPORAL_MEASUREMENT = 'interval(temporal["measurement"])'
TEMPORAL_EFFECTIVE = 'interval(temporal["effective"], open_end=True)'
TEMPORAL_EXPIRES = 'claim(temporal["expires_at"])'
PUBLICATION_ORDER = "published is None or available is None or published <= available"
RETRIEVAL_ORDER = "retrieved is None or available is None or available <= retrieved"
OBSERVATION_BOUND = 'retrieved is None or retrieved <= timestamp(record["observed_at"])'
OBSERVED_KEY = ('record["observed_at"]', 1)
OBSERVED_TIME = ('timestamp(record["observed_at"])', 1)
EXPIRY_ORDER = "expires is None or available is None or available < expires"
SUPERSEDES = 'digest(temporal["supersedes"])'
ARTIFACT_PATH = 'artifact_path(path) in record["files"] and path.endswith(".json")'
ARTIFACT_SAFE = "artifact_path(path)"
RECORD_FILES = ('record["files"]', 1)
PUBLISHED, AVAILABLE, RETRIEVED, OBSERVED = "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z", "2026-01-03T00:00:00Z", "2026-01-04T00:00:00Z"
JSON_FILES = {"record.json": b"{}", "provenance.json": b"{}"}


def temporal(**changes):
    value = {"schema_version": SOURCE, "asserting_principal": "publisher", "measurement": None, "published_at": cl(PUBLISHED),
             "available_at": cl(AVAILABLE), "claimed_retrieved_at": cl(RETRIEVED), "effective": None, "expires_at": None,
             "supersedes": None, "record_path": None, "provenance_path": None}
    value.update(changes)
    return value


def record(files=None, observed=OBSERVED, **changes):
    return {"descriptor": {"temporal": temporal(**changes)}, "observed_at": observed, "files": {} if files is None else files, "source_id": "src-1"}


def times(slug, **changes):
    CASES.value("source_times", slug, args=[record(**changes)])


def bad_times(slug, reason, guard, **changes):
    refuse("source_times", slug, reason, guard, args=[record(**changes)])


times("minimal-record", )
times("all-claims-unknown", published_at=UNKNOWN, available_at=UNKNOWN, claimed_retrieved_at=UNKNOWN)
times("provider-asserted-claims", published_at=cl(PUBLISHED, "provider-asserted"), available_at=cl(AVAILABLE, "provider-asserted"),
      claimed_retrieved_at=cl(RETRIEVED, "provider-asserted"))
times("claims-in-other-zones", published_at=cl("2026-01-01T02:00:00+02:00"), available_at=cl("2026-01-01T19:00:00-05:00"),
      claimed_retrieved_at=cl("2026-01-03T05:30:00+05:30"))
times("longest-principal-name", asserting_principal="p" * 256)
times("measurement-interval", measurement=iv(cl("2025-12-01T00:00:00Z"), cl("2025-12-31T00:00:00Z")))
times("measurement-with-unknown-ends", measurement=iv(UNKNOWN, UNKNOWN))
times("effective-interval", effective=iv(cl("2026-01-01T00:00:00Z"), cl("2026-06-01T00:00:00Z")))
times("effective-interval-open-ended", effective=iv(cl("2026-01-01T00:00:00Z"), None))
times("effective-interval-with-unknown-end", effective=iv(cl("2026-01-01T00:00:00Z"), UNKNOWN))
times("expiry-unknown", expires_at=UNKNOWN)
times("supersedes-a-digest", supersedes=D1)
times("record-path-in-the-files", files=JSON_FILES, record_path="record.json")
times("provenance-path-in-the-files", files=JSON_FILES, provenance_path="provenance.json")
times("both-paths-in-the-files", files=JSON_FILES, record_path="record.json", provenance_path="provenance.json")
times("every-field-set", files=JSON_FILES, measurement=iv(cl("2025-12-01T00:00:00Z"), cl("2025-12-31T00:00:00Z")),
      effective=iv(cl("2026-01-01T00:00:00Z"), None), expires_at=cl("2026-06-01T00:00:00Z"), supersedes=D2,
      record_path="record.json", provenance_path="provenance.json")
# The instants are ordered, and each boundary is judged on the instant: equal passes, one microsecond over does not.
times("published-equals-available", published_at=cl(AVAILABLE))
times("published-equals-available-in-another-zone", published_at=cl("2026-01-02T02:00:00+02:00"))
times("published-one-microsecond-before-available", published_at=cl("2026-01-01T23:59:59.999999Z"))
times("available-equals-retrieved", claimed_retrieved_at=cl(AVAILABLE))
times("available-equals-retrieved-in-another-zone", claimed_retrieved_at=cl("2026-01-01T19:00:00-05:00"))
times("retrieved-equals-the-host-observation", claimed_retrieved_at=cl(OBSERVED))
times("retrieved-equals-the-host-observation-in-another-zone", claimed_retrieved_at=cl("2026-01-04T05:30:00+05:30"))
times("retrieved-one-microsecond-before-the-host-observation", claimed_retrieved_at=cl("2026-01-03T23:59:59.999999Z"))
times("expiry-one-microsecond-after-availability", expires_at=cl("2026-01-02T00:00:00.000001Z"))
times("expiry-with-an-unknown-availability", available_at=UNKNOWN, claimed_retrieved_at=UNKNOWN, expires_at=cl("2026-01-01T00:00:00Z"))
times("unknown-publication-skips-the-publication-order", published_at=UNKNOWN, available_at=cl(PUBLISHED))
times("unknown-availability-skips-every-order", published_at=cl("2026-12-01T00:00:00Z"), available_at=UNKNOWN, claimed_retrieved_at=cl(RETRIEVED),
      expires_at=cl("2025-01-01T00:00:00Z"))
times("unknown-retrieval-skips-the-retrieval-order", claimed_retrieved_at=UNKNOWN)
CASES.value("source_times", "unknown-retrieval-does-not-read-the-observation-time",
            args=[{"descriptor": {"temporal": temporal(claimed_retrieved_at=UNKNOWN)}, "files": {}}])
CASES.value("source_times", "observation-time-is-not-read-without-a-retrieval", args=[{"descriptor": {"temporal": temporal(claimed_retrieved_at=UNKNOWN)},
                                                                                       "observed_at": "not a time", "files": {}}])
CASES.value("source_times", "files-are-not-read-without-a-path", args=[{"descriptor": {"temporal": temporal()}, "observed_at": OBSERVED}])
# The record is read as a mapping of mappings.
CASES.refusal("source_times", "record-is-empty", args=[{}], raises="builtins.KeyError", message="'descriptor'", guard=TEMPORAL_LOOKUP)
CASES.refusal("source_times", "descriptor-is-missing", args=[{"observed_at": OBSERVED}], raises="builtins.KeyError", message="'descriptor'", guard=TEMPORAL_LOOKUP)
CASES.refusal("source_times", "descriptor-has-no-temporal-block", args=[{"descriptor": {}}], raises="builtins.KeyError", message="'temporal'", guard=TEMPORAL_LOOKUP)
CASES.refusal("source_times", "descriptor-is-none", args=[{"descriptor": None}], raises="builtins.TypeError",
              message="'NoneType' object is not subscriptable", guard=TEMPORAL_LOOKUP)
CASES.refusal("source_times", "descriptor-is-text", args=[{"descriptor": "temporal"}], raises="builtins.TypeError",
              message="string indices must be integers, not 'str'", guard=TEMPORAL_LOOKUP)
CASES.refusal("source_times", "descriptor-is-a-list", args=[{"descriptor": ["temporal"]}], raises="builtins.TypeError",
              message="list indices must be integers or slices, not str", guard=TEMPORAL_LOOKUP)
CASES.refusal("source_times", "record-is-none", args=[None], raises="builtins.TypeError", message="'NoneType' object is not subscriptable", guard=TEMPORAL_LOOKUP)
CASES.refusal("source_times", "record-is-a-list", args=[[1]], raises="builtins.TypeError",
              message="list indices must be integers or slices, not str", guard=TEMPORAL_LOOKUP)
for slug, value in (("none", None), ("empty-object", {}), ("empty-text", ""), ("zero", 0)):
    refuse("source_times", f"temporal-block-is-{slug}", "temporal_metadata_unsupported", TEMPORAL_BOOL,
           args=[{"descriptor": {"temporal": value}, "observed_at": OBSERVED}])
for slug, value in (("text", "temporal"), ("list", [1]), ("int", 5)):
    refuse("source_times", f"temporal-block-is-not-an-object-{slug}", BAD_OBJECT, TEMPORAL_OBJECT,
           args=[{"descriptor": {"temporal": value}, "observed_at": OBSERVED}])
for key in SOURCE_KEYS:
    value = temporal()
    del value[key]
    refuse("source_times", f"temporal-block-lacks-{key.replace('_', '-')}", BAD_OBJECT, TEMPORAL_OBJECT,
           args=[{"descriptor": {"temporal": value}, "observed_at": OBSERVED, "files": {}}])
bad_times("temporal-block-has-an-extra-field", BAD_OBJECT, TEMPORAL_OBJECT, note=1)
bad_times("schema-is-the-next-version", "temporal_contract_unsupported", TEMPORAL_SCHEMA, schema_version="evidence-temporal-source/v2")
bad_times("schema-is-another-contract", "temporal_contract_unsupported", TEMPORAL_SCHEMA, schema_version="evidence-availability-receipt/v1")
bad_times("schema-has-a-trailing-space", "temporal_contract_unsupported", TEMPORAL_SCHEMA, schema_version=SOURCE + " ")
bad_times("schema-is-none", "temporal_contract_unsupported", TEMPORAL_SCHEMA, schema_version=None)
for slug, value in (("empty", ""), ("leading-dot", ".p"), ("with-a-space", "a b"), ("with-a-trailing-newline", "p\n"), ("too-long", "p" * 257), ("none", None)):
    bad_times(f"principal-is-{slug}", "invalid_identity", TEMPORAL_NAME, asserting_principal=value)
bad_times("schema-is-judged-before-the-principal", "temporal_contract_unsupported", TEMPORAL_SCHEMA, schema_version="x", asserting_principal="")
for key in ("published_at", "available_at", "claimed_retrieved_at"):
    bad_times(f"{key.replace('_', '-')}-is-not-a-claim", BAD_OBJECT, TEMPORAL_CLAIM, **{key: None})
    bad_times(f"{key.replace('_', '-')}-has-an-unsupported-basis", "temporal_claim_basis_unsupported", TEMPORAL_CLAIM, **{key: cl(PUBLISHED, "other")})
    bad_times(f"{key.replace('_', '-')}-is-unknown-without-the-basis", "temporal_unknown_basis_required", TEMPORAL_CLAIM, **{key: cl(None)})
    bad_times(f"{key.replace('_', '-')}-has-no-zone", NO_ZONE, TEMPORAL_CLAIM, **{key: cl("2026-01-01T00:00:00")})
# The three claims are read in order: published, then available, then retrieved.
bad_times("published-is-read-before-available", "temporal_claim_basis_unsupported", TEMPORAL_CLAIM, published_at=cl(PUBLISHED, "other"), available_at={})
bad_times("available-is-read-before-retrieved", BAD_OBJECT, TEMPORAL_CLAIM, available_at={}, claimed_retrieved_at=cl(RETRIEVED, "other"))
bad_times("claims-are-read-before-the-measurement", "temporal_claim_basis_unsupported", TEMPORAL_CLAIM, published_at=cl(PUBLISHED, "other"), measurement={})
bad_times("principal-is-read-before-the-claims", "invalid_identity", TEMPORAL_NAME, asserting_principal="", published_at={})
for slug, value, reason, guard in (("not-an-interval", [1], BAD_OBJECT, TEMPORAL_MEASUREMENT),
                                    ("with-a-missing-end", {"start": UNKNOWN}, BAD_OBJECT, TEMPORAL_MEASUREMENT),
                                    ("with-an-open-end", iv(cl(PUBLISHED), None), BAD_OBJECT, TEMPORAL_MEASUREMENT),
                                    ("with-a-start-that-is-not-a-claim", iv(None, cl(PUBLISHED)), BAD_OBJECT, TEMPORAL_MEASUREMENT),
                                    ("reversed", iv(cl(AVAILABLE), cl(PUBLISHED)), "temporal_interval_invalid", TEMPORAL_MEASUREMENT),
                                    ("with-an-end-one-microsecond-before-its-start", iv(cl(AVAILABLE), cl("2026-01-01T23:59:59.999999Z")),
                                     "temporal_interval_invalid", TEMPORAL_MEASUREMENT)):
    bad_times(f"measurement-is-{slug}", reason, guard, measurement=value)
for slug, value, reason in (("not-an-interval", "x", BAD_OBJECT), ("reversed", iv(cl(AVAILABLE), cl(PUBLISHED)), "temporal_interval_invalid"),
                            ("with-a-bad-end-claim", iv(cl(PUBLISHED), cl(AVAILABLE, "other")), "temporal_claim_basis_unsupported")):
    bad_times(f"effective-is-{slug}", reason, TEMPORAL_EFFECTIVE, effective=value)
bad_times("measurement-is-read-before-the-effective-interval", BAD_OBJECT, TEMPORAL_MEASUREMENT, measurement=[], effective=iv(cl(AVAILABLE), cl(PUBLISHED)))
bad_times("effective-interval-is-read-before-the-expiry", BAD_OBJECT, TEMPORAL_EFFECTIVE, effective=[], expires_at=cl(AVAILABLE, "other"))
for slug, value, reason in (("not-a-claim", "2026-06-01T00:00:00Z", BAD_OBJECT), ("with-an-unsupported-basis", cl(AVAILABLE, "other"), "temporal_claim_basis_unsupported"),
                            ("unknown-without-the-basis", cl(None), "temporal_unknown_basis_required"), ("with-no-zone", cl("2026-06-01T00:00:00"), NO_ZONE)):
    bad_times(f"expiry-is-{slug}", reason, TEMPORAL_EXPIRES, expires_at=value)
bad_times("expiry-is-read-before-the-orders", BAD_OBJECT, TEMPORAL_EXPIRES, expires_at=1, published_at=cl(AVAILABLE), available_at=cl(PUBLISHED))
bad_times("published-after-available", "temporal_publication_order_invalid", PUBLICATION_ORDER, published_at=cl("2026-01-02T00:00:00.000001Z"))
bad_times("published-after-available-by-the-instant", "temporal_publication_order_invalid", PUBLICATION_ORDER, published_at=cl("2026-01-02T02:00:00+01:00"))
bad_times("published-after-available-through-a-negative-offset", "temporal_publication_order_invalid", PUBLICATION_ORDER,
          published_at=cl("2026-01-01T23:59:59-00:01"))
bad_times("retrieved-before-available", "temporal_retrieval_order_invalid", RETRIEVAL_ORDER, claimed_retrieved_at=cl("2026-01-01T23:59:59.999999Z"))
bad_times("retrieved-before-available-by-the-instant", "temporal_retrieval_order_invalid", RETRIEVAL_ORDER, claimed_retrieved_at=cl("2026-01-02T02:00:00+05:00"))
bad_times("retrieved-after-the-host-observation", "temporal_claim_exceeds_host_observation", OBSERVATION_BOUND,
          claimed_retrieved_at=cl("2026-01-04T00:00:00.000001Z"))
bad_times("retrieved-after-the-host-observation-by-the-instant", "temporal_claim_exceeds_host_observation", OBSERVATION_BOUND,
          claimed_retrieved_at=cl("2026-01-04T00:00:00-00:01"))
bad_times("retrieved-one-microsecond-after-the-observation-in-another-zone", "temporal_claim_exceeds_host_observation", OBSERVATION_BOUND,
          claimed_retrieved_at=cl("2026-01-04T05:30:00.000001+05:30"))
bad_times("host-observation-is-not-a-time", NO_ZONE, OBSERVED_TIME, observed="2026-01-04")
bad_times("host-observation-has-no-zone", NO_ZONE, OBSERVED_TIME, observed="2026-01-04T00:00:00")
bad_times("host-observation-is-lowercase-zulu", NO_ZONE, OBSERVED_TIME, observed="2026-01-04T00:00:00z")
bad_times("host-observation-is-none", NO_ZONE, OBSERVED_TIME, observed=None)
bad_times("host-observation-is-an-impossible-date", "invalid_timestamp", OBSERVED_TIME, observed="2026-02-30T00:00:00Z")
CASES.refusal("source_times", "host-observation-is-missing", args=[{"descriptor": {"temporal": temporal()}, "files": {}}], raises="builtins.KeyError",
              message="'observed_at'", guard=OBSERVED_KEY)
bad_times("expiry-equals-availability", "temporal_expiry_order_invalid", EXPIRY_ORDER, expires_at=cl(AVAILABLE))
bad_times("expiry-equals-availability-in-another-zone", "temporal_expiry_order_invalid", EXPIRY_ORDER, expires_at=cl("2026-01-02T05:30:00+05:30"))
bad_times("expiry-one-microsecond-before-availability", "temporal_expiry_order_invalid", EXPIRY_ORDER, expires_at=cl("2026-01-01T23:59:59.999999Z"))
bad_times("expiry-before-availability", "temporal_expiry_order_invalid", EXPIRY_ORDER, expires_at=cl("2025-01-01T00:00:00Z"))
# Where two orders are broken, the first one is named.
bad_times("publication-order-is-checked-before-the-retrieval-order", "temporal_publication_order_invalid", PUBLICATION_ORDER,
          published_at=cl("2026-01-05T00:00:00Z"), claimed_retrieved_at=cl("2026-01-01T00:00:00Z"))
bad_times("retrieval-order-is-checked-before-the-host-observation", "temporal_retrieval_order_invalid", RETRIEVAL_ORDER,
          claimed_retrieved_at=cl("2026-01-01T00:00:00Z"), observed="2025-01-01T00:00:00Z")
bad_times("host-observation-is-checked-before-the-expiry-order", "temporal_claim_exceeds_host_observation", OBSERVATION_BOUND,
          observed="2026-01-02T12:00:00Z", expires_at=cl(AVAILABLE))
bad_times("expiry-order-is-checked-before-the-digest", "temporal_expiry_order_invalid", EXPIRY_ORDER, expires_at=cl(AVAILABLE), supersedes="x")
for slug, value in (("short", "sha256:" + "a" * 63), ("uppercase", "sha256:" + "A" * 64), ("other-algorithm", "sha512:" + "a" * 64),
                    ("trailing-newline", D1 + "\n"), ("empty", ""), ("int", 5), ("long", "sha256:" + "a" * 65)):
    bad_times(f"supersedes-is-{slug}", "invalid_digest", SUPERSEDES, supersedes=value)
bad_times("digest-is-checked-before-the-record-path", "invalid_digest", SUPERSEDES, supersedes="x", record_path="missing.json")
bad_times("record-path-is-not-in-the-files", "temporal_structured_artifact_missing", ARTIFACT_PATH, record_path="record.json")
bad_times("record-path-is-not-in-the-files-though-another-is", "temporal_structured_artifact_missing", ARTIFACT_PATH, files={"other.json": b"{}"},
          record_path="record.json")
bad_times("record-path-differs-in-case-from-the-file", "temporal_structured_artifact_missing", ARTIFACT_PATH, files={"Record.json": b"{}"}, record_path="record.json")
bad_times("record-path-is-not-json", "temporal_structured_artifact_missing", ARTIFACT_PATH, files={"record.txt": b"{}"}, record_path="record.txt")
bad_times("record-path-has-an-uppercase-extension", "temporal_structured_artifact_missing", ARTIFACT_PATH, files={"record.JSON": b"{}"}, record_path="record.JSON")
bad_times("record-path-ends-in-json-without-a-dot", "temporal_structured_artifact_missing", ARTIFACT_PATH, files={"recordjson": b"{}"}, record_path="recordjson")
bad_times("record-path-has-another-extension-after-json", "temporal_structured_artifact_missing", ARTIFACT_PATH, files={"record.json.bak": b"{}"},
          record_path="record.json.bak")
bad_times("provenance-path-is-not-in-the-files", "temporal_structured_artifact_missing", ARTIFACT_PATH, files={"record.json": b"{}"},
          record_path="record.json", provenance_path="provenance.json")
bad_times("provenance-path-is-not-json", "temporal_structured_artifact_missing", ARTIFACT_PATH, files={"record.json": b"{}", "p.txt": b""},
          record_path="record.json", provenance_path="p.txt")
for slug, value in (("hidden", ".record.json"), ("parent", "../record.json"), ("empty", ""), ("with-a-backslash", "a\\record.json"),
                    ("reserved-device-name", "con.json"), ("int", 5), ("with-a-trailing-dot", "a.")):
    bad_times(f"record-path-is-unsafe-{slug}", "unsafe_artifact_path", ARTIFACT_SAFE, files=JSON_FILES, record_path=value)
bad_times("provenance-path-is-unsafe", "unsafe_artifact_path", ARTIFACT_SAFE, files=JSON_FILES, provenance_path="../provenance.json")
bad_times("record-path-is-checked-before-the-provenance-path", "unsafe_artifact_path", ARTIFACT_SAFE, files=JSON_FILES, record_path="../record.json",
          provenance_path="missing.json")
CASES.refusal("source_times", "files-are-missing", args=[{"descriptor": {"temporal": temporal(record_path="record.json")}, "observed_at": OBSERVED}],
              raises="builtins.KeyError", message="'files'", guard=RECORD_FILES)
CASES.refusal("source_times", "files-are-none", args=[{"descriptor": {"temporal": temporal(record_path="record.json")}, "observed_at": OBSERVED, "files": None}],
              raises="builtins.TypeError", message="argument of type 'NoneType' is not a container or iterable", guard=ARTIFACT_PATH)

# ----------------------------------------------------------------------------- availability_receipt
EARLY = {"source_id": "src-1"}
RECEIPT_BODY = 'exact_object(body, {"source_id", "source_revision", "receipt"})'
RECEIPT_SOURCE = 'body["source_id"] == record["source_id"]'
RECEIPT_REVISION = 'digest(body["source_revision"])'
RECEIPT_ENVELOPE = 'exact_object(body["receipt"], {"payload", "authentication"})'
RECEIPT_PAYLOAD = ('exact_object(envelope["payload"], {"schema_version", "source_id", "source_revision", "asserting_principal",\n'
                   '                                                "published_at", "available_at", "method", "proof_artifacts"})')
RECEIPT_BINDING = ('payload["schema_version"] == AVAILABILITY_SCHEMA and all(payload[key] == body[key] for key in\n'
                   '            ("source_id", "source_revision"))')
RECEIPT_TIMES = "source_times(record)"
RECEIPT_PRINCIPAL = 'name(payload["asserting_principal"]) == times["claims"]["asserting_principal"]'
RECEIPT_PUBLISHED = 'timestamp(payload["published_at"])'
RECEIPT_AVAILABLE = ('timestamp(payload["available_at"])', 1)
RECEIPT_TIMES_BOUND = 'published == times["published"] and available == times["available"]'
RECEIPT_METHOD = 'payload["method"] in {"public-archive", "publisher-publication-record"}'
RECEIPT_PROOFS = 'bounded_list(payload["proof_artifacts"], maximum=16, minimum=1)'
RECEIPT_PROOF_OBJECT = 'exact_object(proof, {"path", "content_hash"})'
RECEIPT_PROOF_PATH = 'artifact_path(proof["path"])'
RECEIPT_PROOF_MEMBER = 'path not in seen and path in record["files"]'
RECEIPT_PROOF_DIGEST = 'digest(proof["content_hash"]) == "sha256:" + hashlib.sha256(record["files"][path]).hexdigest()'
RECEIPT_PROOF_HASH = 'hashlib.sha256(record["files"][path])'
PROOF = b"proof"
PROOF_DIGEST = "sha256:" + hashlib.sha256(PROOF).hexdigest()
PROOF_FILES = {"proof.json": PROOF}


def sha(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def receipt_payload(**changes):
    value = {"schema_version": AVAILABILITY, "source_id": "src-1", "source_revision": D1, "asserting_principal": "publisher",
             "published_at": PUBLISHED, "available_at": AVAILABLE, "method": "public-archive",
             "proof_artifacts": [{"path": "proof.json", "content_hash": PROOF_DIGEST}]}
    value.update(changes)
    return value


def receipt_body(payload=..., authentication=None, **changes):
    value = {"source_id": "src-1", "source_revision": D1,
             "receipt": {"payload": receipt_payload() if payload is ... else payload, "authentication": authentication}}
    value.update(changes)
    return value


def proofs(count, prefix="p"):
    files = {f"{prefix}{index}.json": f"{index}".encode() for index in range(count)}
    return files, [{"path": path, "content_hash": sha(data)} for path, data in files.items()]


def receipt(slug, body=..., rec=...):
    CASES.value("availability_receipt", slug, args=[receipt_body() if body is ... else body, record(files=PROOF_FILES) if rec is ... else rec])


def bad_receipt(slug, reason, guard, body=..., rec=...):
    refuse("availability_receipt", slug, reason, guard, args=[receipt_body() if body is ... else body, record(files=PROOF_FILES) if rec is ... else rec])


receipt("one-proof-artifact")
receipt("method-publisher-publication-record", receipt_body(receipt_payload(method="publisher-publication-record")))
receipt("authentication-is-not-read-none", receipt_body(authentication=None))
receipt("times-in-other-zones-are-the-same-instants", receipt_body(receipt_payload(published_at="2026-01-01T02:00:00+02:00", available_at="2026-01-01T19:00:00-05:00")))
receipt("source-id-with-every-allowed-character-class", receipt_body(receipt_payload(source_id="s0._:@/-", ), source_id="s0._:@/-"),
        record(files=PROOF_FILES) | {"source_id": "s0._:@/-"})
receipt("source-id-is-not-validated-as-a-name", receipt_body(receipt_payload(source_id=""), source_id=""), record(files=PROOF_FILES) | {"source_id": ""})
receipt("two-proof-artifacts-in-order", receipt_body(receipt_payload(proof_artifacts=[
    {"path": "b.json", "content_hash": sha(b"b")}, {"path": "a.json", "content_hash": sha(b"a")}])), record(files={"a.json": b"a", "b.json": b"b"}))
receipt("empty-proof-file", receipt_body(receipt_payload(proof_artifacts=[{"path": "e.json", "content_hash": sha(b"")}])), record(files={"e.json": b""}))
FILES16, PROOFS16 = proofs(16)
receipt("sixteen-proof-artifacts", receipt_body(receipt_payload(proof_artifacts=PROOFS16)), record(files=FILES16))
FILES17, PROOFS17 = proofs(17)
bad_receipt("seventeen-proof-artifacts", BAD_BOUND, RECEIPT_PROOFS, receipt_body(receipt_payload(proof_artifacts=PROOFS17)), record(files=FILES17))
bad_receipt("no-proof-artifacts", BAD_BOUND, RECEIPT_PROOFS, receipt_body(receipt_payload(proof_artifacts=[])))
for slug, value in (("tuple", ({"path": "proof.json", "content_hash": PROOF_DIGEST},)), ("none", None)):
    bad_receipt(f"proof-artifacts-is-a-{slug}", BAD_BOUND, RECEIPT_PROOFS, receipt_body(receipt_payload(proof_artifacts=value)))
# The body.
for slug, value in (("none", None), ("empty", {})):
    bad_receipt(f"body-is-{slug}", BAD_OBJECT, RECEIPT_BODY, value, EARLY)
for key in ("source_id", "source_revision", "receipt"):
    value = receipt_body()
    del value[key]
    bad_receipt(f"body-lacks-{key.replace('_', '-')}", BAD_OBJECT, RECEIPT_BODY, value, EARLY)
bad_receipt("body-has-an-extra-field", BAD_OBJECT, RECEIPT_BODY, receipt_body(extra=1), EARLY)
bad_receipt("body-source-is-another-source", "availability_source_binding_mismatch", RECEIPT_SOURCE, receipt_body(source_id="src-2"), EARLY)
bad_receipt("body-source-differs-in-case", "availability_source_binding_mismatch", RECEIPT_SOURCE, receipt_body(source_id="SRC-1"), EARLY)
bad_receipt("body-source-has-a-trailing-space", "availability_source_binding_mismatch", RECEIPT_SOURCE, receipt_body(source_id="src-1 "), EARLY)
bad_receipt("body-source-is-none", "availability_source_binding_mismatch", RECEIPT_SOURCE, receipt_body(source_id=None), EARLY)
CASES.refusal("availability_receipt", "record-has-no-source-id", args=[receipt_body(), {"files": PROOF_FILES}], raises="builtins.KeyError",
              message="'source_id'", guard=RECEIPT_SOURCE)
for slug, value in (("short", "sha256:" + "a" * 63), ("uppercase", "sha256:" + "A" * 64), ("trailing-newline", D1 + "\n"), ("none", None)):
    bad_receipt(f"source-revision-is-{slug}", "invalid_digest", RECEIPT_REVISION, receipt_body(source_revision=value), EARLY)
bad_receipt("source-binding-is-checked-before-the-revision", "availability_source_binding_mismatch", RECEIPT_SOURCE,
            receipt_body(source_id="src-2", source_revision="x"), EARLY)
bad_receipt("revision-is-checked-before-the-receipt", "invalid_digest", RECEIPT_REVISION, receipt_body(source_revision="x", payload=5), EARLY)
for slug, value in (("none", None), ("list", [1]), ("empty", {})):
    bad_receipt(f"receipt-is-{slug}", BAD_OBJECT, RECEIPT_ENVELOPE, {"source_id": "src-1", "source_revision": D1, "receipt": value}, EARLY)
bad_receipt("receipt-lacks-authentication", BAD_OBJECT, RECEIPT_ENVELOPE, {"source_id": "src-1", "source_revision": D1, "receipt": {"payload": receipt_payload()}}, EARLY)
bad_receipt("receipt-lacks-payload", BAD_OBJECT, RECEIPT_ENVELOPE, {"source_id": "src-1", "source_revision": D1, "receipt": {"authentication": None}}, EARLY)
bad_receipt("receipt-has-an-extra-field", BAD_OBJECT, RECEIPT_ENVELOPE,
            {"source_id": "src-1", "source_revision": D1, "receipt": {"payload": receipt_payload(), "authentication": None, "x": 1}}, EARLY)
for slug, value in (("none", None), ("empty", {})):
    bad_receipt(f"payload-is-{slug}", BAD_OBJECT, RECEIPT_PAYLOAD, receipt_body(value), EARLY)
for key in ("schema_version", "source_id", "source_revision", "asserting_principal", "published_at", "available_at", "method", "proof_artifacts"):
    value = receipt_payload()
    del value[key]
    bad_receipt(f"payload-lacks-{key.replace('_', '-')}", BAD_OBJECT, RECEIPT_PAYLOAD, receipt_body(value), EARLY)
bad_receipt("payload-has-an-extra-field", BAD_OBJECT, RECEIPT_PAYLOAD, receipt_body(receipt_payload(extra=1)), EARLY)
bad_receipt("payload-schema-is-the-next-version", "availability_revision_binding_mismatch", RECEIPT_BINDING,
            receipt_body(receipt_payload(schema_version="evidence-availability-receipt/v2")), EARLY)
bad_receipt("payload-schema-is-another-contract", "availability_revision_binding_mismatch", RECEIPT_BINDING, receipt_body(receipt_payload(schema_version=SOURCE)), EARLY)
bad_receipt("payload-schema-is-none", "availability_revision_binding_mismatch", RECEIPT_BINDING, receipt_body(receipt_payload(schema_version=None)), EARLY)
bad_receipt("payload-source-is-another-source", "availability_revision_binding_mismatch", RECEIPT_BINDING, receipt_body(receipt_payload(source_id="src-2")), EARLY)
bad_receipt("payload-source-differs-in-case", "availability_revision_binding_mismatch", RECEIPT_BINDING, receipt_body(receipt_payload(source_id="SRC-1")), EARLY)
bad_receipt("payload-revision-is-another-revision", "availability_revision_binding_mismatch", RECEIPT_BINDING, receipt_body(receipt_payload(source_revision=D2)), EARLY)
bad_receipt("payload-revision-is-not-a-digest", "availability_revision_binding_mismatch", RECEIPT_BINDING, receipt_body(receipt_payload(source_revision="x")), EARLY)
bad_receipt("payload-revision-differs-in-the-last-digit", "availability_revision_binding_mismatch", RECEIPT_BINDING,
            receipt_body(receipt_payload(source_revision="sha256:" + "a" * 63 + "b")), EARLY)
bad_receipt("binding-is-checked-before-the-record", "availability_revision_binding_mismatch", RECEIPT_BINDING, receipt_body(receipt_payload(source_id="src-2")),
            record(files=PROOF_FILES, schema_version="x"))
CASES.refusal("availability_receipt", "record-times-are-read-after-the-binding", args=[receipt_body(), record(files=PROOF_FILES, schema_version="x")],
              raises=INVALID, message="temporal_contract_unsupported", guard=RECEIPT_TIMES)
CASES.refusal("availability_receipt", "record-has-no-temporal-block", args=[receipt_body(), {"descriptor": {}, "source_id": "src-1", "files": PROOF_FILES}],
              raises="builtins.KeyError", message="'temporal'", guard=RECEIPT_TIMES)
for slug, value in (("another", "other"), ("differs-in-case", "Publisher"), ("empty", ""), ("with-a-space", "a b")):
    reason = "invalid_identity" if slug in ("empty", "with-a-space") else "availability_asserting_principal_mismatch"
    bad_receipt(f"principal-is-{slug}", reason, RECEIPT_PRINCIPAL, receipt_body(receipt_payload(asserting_principal=value)))
bad_receipt("principal-is-none", "invalid_identity", RECEIPT_PRINCIPAL, receipt_body(receipt_payload(asserting_principal=None)))
bad_receipt("principal-is-too-long", "invalid_identity", RECEIPT_PRINCIPAL, receipt_body(receipt_payload(asserting_principal="p" * 257)))
receipt("principal-is-the-longest-name", receipt_body(receipt_payload(asserting_principal="p" * 256)), record(files=PROOF_FILES, asserting_principal="p" * 256))
bad_receipt("principal-is-judged-before-the-times", "availability_asserting_principal_mismatch", RECEIPT_PRINCIPAL,
            receipt_body(receipt_payload(asserting_principal="other", published_at="x")))
for key, guard in (("published_at", RECEIPT_PUBLISHED), ("available_at", RECEIPT_AVAILABLE)):
    for slug, value in (("no-zone", "2026-01-01T00:00:00"), ("date-only", "2026-01-01"), ("none", None)):
        bad_receipt(f"{key.replace('_', '-')}-is-{slug}", NO_ZONE, guard, receipt_body(receipt_payload(**{key: value})))
    bad_receipt(f"{key.replace('_', '-')}-is-an-impossible-date", "invalid_timestamp", guard, receipt_body(receipt_payload(**{key: "2026-02-30T00:00:00Z"})))
bad_receipt("published-is-read-before-available", NO_ZONE, RECEIPT_PUBLISHED, receipt_body(receipt_payload(published_at="x", available_at="2026-02-30T00:00:00Z")))
bad_receipt("published-one-microsecond-late", "availability_timestamp_binding_mismatch", RECEIPT_TIMES_BOUND, receipt_body(receipt_payload(published_at="2026-01-01T00:00:00.000001Z")))
bad_receipt("published-one-microsecond-early", "availability_timestamp_binding_mismatch", RECEIPT_TIMES_BOUND, receipt_body(receipt_payload(published_at="2025-12-31T23:59:59.999999Z")))
bad_receipt("available-one-microsecond-late", "availability_timestamp_binding_mismatch", RECEIPT_TIMES_BOUND, receipt_body(receipt_payload(available_at="2026-01-02T00:00:00.000001Z")))
bad_receipt("available-one-microsecond-early", "availability_timestamp_binding_mismatch", RECEIPT_TIMES_BOUND, receipt_body(receipt_payload(available_at="2026-01-01T23:59:59.999999Z")))
bad_receipt("published-has-the-same-clock-in-another-zone", "availability_timestamp_binding_mismatch", RECEIPT_TIMES_BOUND, receipt_body(receipt_payload(published_at="2026-01-01T00:00:00+02:00")))
bad_receipt("available-has-the-same-clock-in-another-zone", "availability_timestamp_binding_mismatch", RECEIPT_TIMES_BOUND, receipt_body(receipt_payload(available_at="2026-01-02T00:00:00-00:01")))
bad_receipt("record-publication-is-unknown", "availability_timestamp_binding_mismatch", RECEIPT_TIMES_BOUND, ..., record(files=PROOF_FILES, published_at=UNKNOWN))
bad_receipt("record-availability-is-unknown", "availability_timestamp_binding_mismatch", RECEIPT_TIMES_BOUND, ...,
            record(files=PROOF_FILES, available_at=UNKNOWN, claimed_retrieved_at=UNKNOWN))
bad_receipt("timestamp-binding-is-checked-before-the-method", "availability_timestamp_binding_mismatch", RECEIPT_TIMES_BOUND,
            receipt_body(receipt_payload(published_at="2026-01-01T00:00:01Z", method="other")))
for slug, value in (("other", "web-crawl"), ("differs-in-case", "Public-Archive"), ("none", None), ("the-first-word", "public")):
    bad_receipt(f"method-is-{slug}", "availability_method_unsupported", RECEIPT_METHOD, receipt_body(receipt_payload(method=value)))
CASES.refusal("availability_receipt", "method-is-unhashable", args=[receipt_body(receipt_payload(method=["public-archive"])), record(files=PROOF_FILES)],
              raises="builtins.TypeError", message="cannot use 'list' as a set element (unhashable type: 'list')", guard=RECEIPT_METHOD)
bad_receipt("method-is-judged-before-the-proofs", "availability_method_unsupported", RECEIPT_METHOD, receipt_body(receipt_payload(method="x", proof_artifacts=[])))
for slug, value in (("none", None), ("text", "proof.json"), ("extra-field", {"path": "proof.json", "content_hash": PROOF_DIGEST, "x": 1}),
                    ("no-hash", {"path": "proof.json"}), ("no-path", {"content_hash": PROOF_DIGEST})):
    bad_receipt(f"proof-is-{slug}", BAD_OBJECT, RECEIPT_PROOF_OBJECT, receipt_body(receipt_payload(proof_artifacts=[value])))
for slug, value in (("hidden", ".proof.json"), ("parent", "../proof.json"), ("empty", ""), ("none", None), ("with-a-backslash", "a\\proof.json"),
                    ("reserved-name", "nul.json")):
    bad_receipt(f"proof-path-is-unsafe-{slug}", "unsafe_artifact_path", RECEIPT_PROOF_PATH,
                receipt_body(receipt_payload(proof_artifacts=[{"path": value, "content_hash": PROOF_DIGEST}])))
bad_receipt("proof-path-is-not-in-the-files", "availability_proof_artifact_missing_or_duplicate", RECEIPT_PROOF_MEMBER,
            receipt_body(receipt_payload(proof_artifacts=[{"path": "other.json", "content_hash": PROOF_DIGEST}])))
bad_receipt("proof-path-differs-in-case-from-the-file", "availability_proof_artifact_missing_or_duplicate", RECEIPT_PROOF_MEMBER,
            receipt_body(receipt_payload(proof_artifacts=[{"path": "Proof.json", "content_hash": PROOF_DIGEST}])))
bad_receipt("proof-path-is-listed-twice", "availability_proof_artifact_missing_or_duplicate", RECEIPT_PROOF_MEMBER,
            receipt_body(receipt_payload(proof_artifacts=[{"path": "proof.json", "content_hash": PROOF_DIGEST}] * 2)))
bad_receipt("second-proof-path-is-not-in-the-files", "availability_proof_artifact_missing_or_duplicate", RECEIPT_PROOF_MEMBER,
            receipt_body(receipt_payload(proof_artifacts=[{"path": "proof.json", "content_hash": PROOF_DIGEST}, {"path": "b.json", "content_hash": PROOF_DIGEST}])))
bad_receipt("proof-path-is-checked-before-its-hash", "availability_proof_artifact_missing_or_duplicate", RECEIPT_PROOF_MEMBER,
            receipt_body(receipt_payload(proof_artifacts=[{"path": "other.json", "content_hash": "x"}])))
bad_receipt("proof-path-is-judged-before-its-membership", "unsafe_artifact_path", RECEIPT_PROOF_PATH,
            receipt_body(receipt_payload(proof_artifacts=[{"path": "../x", "content_hash": "x"}])))
for slug, value in (("short", PROOF_DIGEST[:-1]), ("uppercase", PROOF_DIGEST[:7] + PROOF_DIGEST[7:].upper()), ("no-prefix", PROOF_DIGEST[7:]),
                    ("trailing-newline", PROOF_DIGEST + "\n"), ("none", None)):
    bad_receipt(f"proof-hash-is-{slug}", "invalid_digest", 'digest(proof["content_hash"])',
                receipt_body(receipt_payload(proof_artifacts=[{"path": "proof.json", "content_hash": value}])))
last = PROOF_DIGEST[-1]
other_last = "0" if last != "0" else "1"
first = PROOF_DIGEST[7]
other_first = "0" if first != "0" else "1"
bad_receipt("proof-hash-differs-in-the-last-digit", "availability_proof_artifact_mismatch", RECEIPT_PROOF_DIGEST,
            receipt_body(receipt_payload(proof_artifacts=[{"path": "proof.json", "content_hash": PROOF_DIGEST[:-1] + other_last}])))
bad_receipt("proof-hash-differs-in-the-first-digit", "availability_proof_artifact_mismatch", RECEIPT_PROOF_DIGEST,
            receipt_body(receipt_payload(proof_artifacts=[{"path": "proof.json", "content_hash": PROOF_DIGEST[:7] + other_first + PROOF_DIGEST[8:]}])))
bad_receipt("proof-hash-is-of-other-bytes", "availability_proof_artifact_mismatch", RECEIPT_PROOF_DIGEST,
            receipt_body(receipt_payload(proof_artifacts=[{"path": "proof.json", "content_hash": sha(b"proof\n")}])))
bad_receipt("proof-hash-is-of-the-empty-bytes", "availability_proof_artifact_mismatch", RECEIPT_PROOF_DIGEST,
            receipt_body(receipt_payload(proof_artifacts=[{"path": "proof.json", "content_hash": sha(b"")}])))
bad_receipt("second-proof-hash-is-wrong", "availability_proof_artifact_mismatch", RECEIPT_PROOF_DIGEST,
            receipt_body(receipt_payload(proof_artifacts=[{"path": "a.json", "content_hash": sha(b"a")}, {"path": "b.json", "content_hash": sha(b"a")}])),
            record(files={"a.json": b"a", "b.json": b"b"}))
CASES.refusal("availability_receipt", "proof-file-is-text-not-bytes", args=[receipt_body(), record(files={"proof.json": "proof"})], raises="builtins.TypeError",
              message="Strings must be encoded before hashing", guard=RECEIPT_PROOF_HASH)
CASES.refusal("availability_receipt", "proof-file-is-a-number", args=[receipt_body(), record(files={"proof.json": 5})], raises="builtins.TypeError",
              message="object supporting the buffer API required", guard=RECEIPT_PROOF_HASH)
bad_receipt("proof-hash-is-judged-before-the-next-proof", "availability_proof_artifact_mismatch", RECEIPT_PROOF_DIGEST,
            receipt_body(receipt_payload(proof_artifacts=[{"path": "a.json", "content_hash": sha(b"x")}, {"path": "../b", "content_hash": "x"}])),
            record(files={"a.json": b"a"}))

# ----------------------------------------------------------------------------- authenticate_availability
AUTH_PAYLOAD = "availability_receipt(body, record)"
AUTH_VERIFY = 'verify_attestation(body["receipt"], "availability", trust, now)'
AUTH_OK = 'authentication["authenticated"]'
AUTH_INDEPENDENT = 'supplier is not None and supplier["controller"] != authentication["controller"]'
AUTH_ORDER = 'timestamp(payload["available_at"]) <= timestamp(authentication["issued_at"])'
KEY = "ab" * 32
ISSUED, EXPIRES = "2026-01-03T00:00:00Z", "2026-01-10T00:00:00Z"
NOW = at(2026, 1, 5, 12)
DOMAIN = b"evidence-attestation/v1\x00"


def mac(key, message):
    return hmac.new(bytes.fromhex(key), message, hashlib.sha256).hexdigest()


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def signed(payload=None, key=KEY, **changes):
    """An envelope signed as the authority stem documents: domain, then the payload and every field but the signature."""
    payload = receipt_payload() if payload is None else payload
    metadata = {"schema_version": "evidence-authentication/v1", "scheme": "hmac-sha256", "principal": "verifier", "key_id": "key-v",
                "role": "availability", "policy_id": "policy-1", "policy_revision": "rev-1", "issued_at": ISSUED, "expires_at": EXPIRES}
    metadata.update(changes)
    return {"payload": payload, "authentication": {**metadata, "signature": mac(key, DOMAIN + canonical({"payload": payload, "authentication": metadata}))}}


def principals(publisher="ctl-pub", verifier="ctl-ver", roles=("availability",)):
    value = {"verifier": {"controller": verifier, "roles": list(roles), "keys": {"key-v": KEY}}}
    if publisher is not None:
        value["publisher"] = {"controller": publisher, "roles": ["generator"], "keys": {"key-p": "cd" * 32}}
    return value


def trust(**changes):
    policy = {"policy_id": "policy-1", "policy_revision": "rev-1", "not_before": "2025-12-31T00:00:00Z", "expires_at": "2026-02-01T00:00:00Z",
              "principals": principals(), "revoked_keys": [], "revoked_envelopes": []}
    policy.update(changes)
    return {"policy": policy, "content_hash": "sha256:" + "1" * 64}


def vouch(slug, envelope=None, rec=None, host=..., now=NOW, body=None):
    receipt_value = receipt_body() if body is None else body
    receipt_value = {**receipt_value, "receipt": signed() if envelope is None else envelope}
    CASES.value("authenticate_availability", slug, args=[receipt_value, record(files=PROOF_FILES) if rec is None else rec, trust() if host is ... else host, now])


def bad_vouch(slug, reason, guard, envelope=None, rec=None, host=..., now=NOW, body=None, exception=INVALID):
    receipt_value = receipt_body() if body is None else body
    receipt_value = {**receipt_value, "receipt": signed() if envelope is None else envelope}
    CASES.refusal("authenticate_availability", slug, args=[receipt_value, record(files=PROOF_FILES) if rec is None else rec, trust() if host is ... else host, now],
                  raises=exception, message=reason, guard=guard)


vouch("signed-by-an-independent-verifier")
# Instants are compared as instants. The receipt is issued at the moment the source became available, or after it.
vouch("issued-at-the-moment-of-availability", envelope=signed(issued_at=AVAILABLE))
vouch("issued-at-the-moment-of-availability-in-another-zone", envelope=signed(issued_at="2026-01-02T05:30:00+05:30"))
vouch("issued-one-microsecond-after-availability", envelope=signed(issued_at="2026-01-02T00:00:00.000001Z"))
vouch("issued-when-availability-is-written-in-another-zone", envelope=signed(receipt_payload(available_at="2026-01-02T02:00:00+02:00"), issued_at=AVAILABLE),
      body=receipt_body(receipt_payload(available_at="2026-01-02T02:00:00+02:00")))
vouch("one-microsecond-before-the-receipt-expires", envelope=signed(expires_at="2026-01-05T12:00:00.000001Z"))
vouch("now-in-another-zone", now=at(2026, 1, 5, 17, 30, zone=timezone(timedelta(hours=5, minutes=30))))
vouch("issued-when-the-policy-starts", envelope=signed(issued_at=AVAILABLE), host=trust(not_before=AVAILABLE))
bad_vouch("issued-one-microsecond-before-availability", "availability_receipt_precedes_publication", AUTH_ORDER, envelope=signed(issued_at="2026-01-01T23:59:59.999999Z"))
bad_vouch("issued-before-availability-when-availability-is-in-another-zone", "availability_receipt_precedes_publication", AUTH_ORDER,
          envelope=signed(receipt_payload(available_at="2026-01-02T02:00:00+02:00"), issued_at="2026-01-01T23:59:59Z"),
          body=receipt_body(receipt_payload(available_at="2026-01-02T02:00:00+02:00")))
# A body that is not a whole receipt body is refused by the receipt check before its receipt is looked at.
for _slug, _body in (("none", None), ("empty", {}), ("without-a-receipt", {"source_id": "src-1", "source_revision": D1}),
                     ("a-list", [])):
    CASES.refusal("authenticate_availability", f"body-{_slug}-is-refused-before-verification", args=[_body, record(files=PROOF_FILES), trust(), NOW],
                  raises=INVALID, message=BAD_OBJECT, guard=AUTH_PAYLOAD)
# What the receipt check refuses is refused before anything is verified.
bad_vouch("receipt-of-another-source", "availability_source_binding_mismatch", AUTH_PAYLOAD, body=receipt_body(source_id="src-2"))
bad_vouch("receipt-names-another-publisher", "availability_asserting_principal_mismatch", AUTH_PAYLOAD,
          envelope=signed(receipt_payload(asserting_principal="other")))
bad_vouch("proof-file-is-not-the-one-hashed", "availability_proof_artifact_mismatch", AUTH_PAYLOAD, rec=record(files={"proof.json": b"other"}))
# Independence: the one who vouches must not be controlled by the one who asserts.
bad_vouch("same-controller-as-the-publisher", "availability_verifier_not_independent", AUTH_INDEPENDENT, host=trust(principals=principals(publisher="ctl-ver")))
bad_vouch("publisher-is-not-in-the-policy", "availability_verifier_not_independent", AUTH_INDEPENDENT, host=trust(principals=principals(publisher=None)))
# What the attestation verifier refuses is told apart: its reason is the message.
bad_vouch("authentication-absent", "authentication_missing", AUTH_OK, envelope={"payload": receipt_payload(), "authentication": None})
bad_vouch("signature-of-another-payload", "authentication_signature_mismatch", AUTH_OK, envelope=signed(receipt_payload(method="publisher-publication-record")) | {"payload": receipt_payload()})
bad_vouch("signature-by-another-key", "authentication_signature_mismatch", AUTH_OK, envelope=signed(key="cd" * 32))
bad_vouch("receipt-signed-for-another-role", "authentication_contract_unsupported", AUTH_OK, envelope=signed(role="evaluator"))
bad_vouch("receipt-for-another-policy", "authentication_policy_mismatch", AUTH_OK, envelope=signed(policy_id="policy-2"))
bad_vouch("receipt-by-an-unknown-principal", "authentication_principal_not_authorized", AUTH_OK, envelope=signed(principal="stranger"))
bad_vouch("receipt-by-a-principal-without-the-role", "authentication_principal_not_authorized", AUTH_OK, host=trust(principals=principals(roles=("generator",))))
bad_vouch("receipt-with-a-revoked-key", "authentication_revoked", AUTH_OK, host=trust(revoked_keys=["key-v"]))
bad_vouch("receipt-not-yet-valid", "authentication_outside_validity", AUTH_OK, envelope=signed(issued_at="2026-01-05T12:00:00.000001Z"))
bad_vouch("receipt-expires-now", "authentication_outside_validity", AUTH_OK, envelope=signed(expires_at="2026-01-05T12:00:00Z"))
bad_vouch("receipt-expired-one-microsecond-ago", "authentication_outside_validity", AUTH_OK, envelope=signed(expires_at="2026-01-05T11:59:59.999999Z"))
bad_vouch("receipt-outlives-the-policy", "authentication_exceeds_policy_validity", AUTH_OK, envelope=signed(expires_at="2026-02-01T00:00:01Z"))
bad_vouch("receipt-precedes-the-policy", "authentication_exceeds_policy_validity", AUTH_OK, envelope=signed(issued_at=AVAILABLE),
          host=trust(not_before="2026-01-02T00:00:00.000001Z"))
bad_vouch("no-host-trust", "host_trust_unavailable", AUTH_OK, host=None)
bad_vouch("naive-now", "invalid_authentication", AUTH_OK, now=datetime(2026, 1, 5, 12))

# ----------------------------------------------------------------------------- request_document
REQUEST_OBJECT = 'exact_object(value, {"schema_version", "mode", "cutoff", "checkpoint", "source_ids", "purpose", "consumer", "analysis"})'
REQUEST_SUPPORTED = 'request["schema_version"] == REQUEST_SCHEMA and request["mode"] in MODES'
REQUEST_CLOCK = 'request["cutoff"] is None and request["checkpoint"] is None'
REQUEST_CUTOFF = 'timestamp(request["cutoff"])'
REQUEST_CHECKPOINT = 'digest(request["checkpoint"])'
REQUEST_SOURCES = 'bounded_list(request["source_ids"], maximum=BOUNDS["sources"], minimum=1)'
REQUEST_SOURCE_NAME = "name(value)"
REQUEST_DUPLICATE_SOURCE = "len(set(sources)) == len(sources)"
REQUEST_PURPOSE = 'name(request["purpose"])'
REQUEST_CONSUMER = 'name(request["consumer"])'
REQUEST_ANALYSIS = 'exact_object(request["analysis"], {"query", "facets", "grounding", "domain_pack", "question_frontmatter"})'
REQUEST_QUERY = 'isinstance(analysis["query"], str) and len(analysis["query"]) <= BOUNDS["query_characters"]'
REQUEST_PACK = 'isinstance(analysis["domain_pack"], dict) and isinstance(analysis["question_frontmatter"], dict)'
REQUEST_LIST = "bounded_list(analysis[key], maximum=BOUNDS[key])"
REQUEST_ITEM = "exact_object(item, fields)"
REQUEST_ITEM_ID = 'name(item["id"]) not in ids'
REQUEST_FACET_SOURCES = 'bounded_list(item["source_ids"], maximum=BOUNDS["sources"], minimum=1)'
REQUEST_FACET_SOURCE_NAME = "name(source)"
REQUEST_FACET_SCOPE = "len(selected) == len(set(selected)) and set(selected) <= set(sources)"
REQUEST_POLICIES = 'bounded_list(item["policy_ids"], maximum=32, minimum=1)'
REQUEST_POLICY_NAME = "name(policy)"
REQUEST_DUPLICATE_POLICY = "len(policies) == len(set(policies))"
REQUEST_GROUNDING = ('item["source_id"] in sources and isinstance(item["pointer"], str) and item["pointer"].startswith("/")\n'
                     '                        and len(item["pointer"]) <= 1024')
REQUEST_SCALAR = 'item["expected"] is None or type(item["expected"]) in {str, int, float, bool}'


def analysis(**changes):
    value = {"query": "q", "facets": [], "grounding": [], "domain_pack": {}, "question_frontmatter": {}}
    value.update(changes)
    return value


def request(**changes):
    value = {"schema_version": REQUEST, "mode": "current", "cutoff": None, "checkpoint": None, "source_ids": ["src-1"], "purpose": "audit",
             "consumer": "reviewer", "analysis": analysis()}
    value.update(changes)
    return value


def facet(**changes):
    value = {"id": "f", "source_ids": ["src-1"], "policy_ids": ["p"]}
    value.update(changes)
    return value


def ground(**changes):
    value = {"id": "g", "source_id": "src-1", "pointer": "/", "expected": None}
    value.update(changes)
    return value


def asked(slug, **changes):
    CASES.value("request_document", slug, args=[request(**changes)])


def bad_ask(slug, reason, guard, **changes):
    refuse("request_document", slug, reason, guard, args=[request(**changes)])


HISTORICAL = {"cutoff": "2026-01-01T00:00:00Z", "checkpoint": D1}
asked("current-clock")
asked("historical-audit", mode="historical-audit", **HISTORICAL)
asked("historical-available", mode="historical-available", **HISTORICAL)
asked("cutoff-in-another-zone", mode="historical-audit", cutoff="2026-01-01T05:30:00+05:30", checkpoint=D1)
asked("cutoff-with-a-fraction", mode="historical-audit", cutoff="2026-01-01T00:00:00.000001Z", checkpoint=D1)
asked("two-sources-in-order", source_ids=["b", "a"])
asked("purpose-and-consumer-are-names", purpose="a.b:c@d/e-f_g", consumer="0")
asked("longest-names", source_ids=["s" * 256], purpose="p" * 256, consumer="c" * 256)
asked("empty-query", analysis=analysis(query=""))
asked("query-at-the-limit", analysis=analysis(query="q" * 1024))
asked("query-at-the-limit-in-characters-not-bytes", analysis=analysis(query="é" * 1024))
asked("query-with-line-ends-and-a-surrogate", analysis=analysis(query="a\r\nb\rc\nd\t\ud800"))
asked("domain-pack-and-frontmatter-hold-anything", analysis=analysis(domain_pack={"a": [1, {"b": None}]}, question_frontmatter={"k": "v", "n": 1.5}))
asked("one-facet", analysis=analysis(facets=[facet()]))
asked("facet-with-two-sources-and-two-policies", source_ids=["a", "b"], analysis=analysis(facets=[facet(source_ids=["b", "a"], policy_ids=["p2", "p1"])]))
asked("one-grounding-with-no-expectation", analysis=analysis(grounding=[ground()]))
asked("facet-and-grounding-may-share-an-id", analysis=analysis(facets=[facet(id="x")], grounding=[ground(id="x")]))
asked("pointer-at-the-limit", analysis=analysis(grounding=[ground(pointer="/" + "p" * 1023)]))
asked("pointer-is-the-root", analysis=analysis(grounding=[ground(pointer="/")]))
for slug, value in (("text", "x"), ("empty-text", ""), ("zero", 0), ("big-integer", 10 ** 30), ("float", 1.5), ("nan", float("nan")), ("true", True), ("false", False)):
    asked(f"grounding-expects-{slug}", analysis=analysis(grounding=[ground(expected=value)]))
SOURCES32 = [str(index) for index in range(32)]
asked("thirty-two-sources", source_ids=SOURCES32)
asked("facet-over-thirty-two-sources", source_ids=SOURCES32, analysis=analysis(facets=[facet(source_ids=SOURCES32)]))
asked("thirty-two-policies", analysis=analysis(facets=[facet(policy_ids=[f"p{index}" for index in range(32)])]))
asked("thirty-two-facets", analysis=analysis(facets=[facet(id=str(index)) for index in range(32)]))
asked("one-hundred-twenty-eight-groundings", analysis=analysis(grounding=[ground(id=str(index)) for index in range(128)]))
asked("longest-ids", analysis=analysis(facets=[facet(id="f" * 256, policy_ids=["p" * 256])], grounding=[ground(id="g" * 256)]))
# Refusals, in the order the checks run.
for slug, value in (("none", None), ("list", [1]), ("empty", {})):
    refuse("request_document", f"request-is-{slug}", BAD_OBJECT, REQUEST_OBJECT, args=[value])
for key in ("schema_version", "mode", "cutoff", "checkpoint", "source_ids", "purpose", "consumer", "analysis"):
    value = request()
    del value[key]
    refuse("request_document", f"request-lacks-{key.replace('_', '-')}", BAD_OBJECT, REQUEST_OBJECT, args=[value])
bad_ask("request-has-an-extra-field", BAD_OBJECT, REQUEST_OBJECT, extra=1)
bad_ask("schema-is-the-next-version", "temporal_request_unsupported", REQUEST_SUPPORTED, schema_version="evidence-temporal-request/v2")
bad_ask("schema-is-another-contract", "temporal_request_unsupported", REQUEST_SUPPORTED, schema_version=SOURCE)
bad_ask("schema-is-none", "temporal_request_unsupported", REQUEST_SUPPORTED, schema_version=None)
for slug, value in (("another", "live"), ("differs-in-case", "Current"), ("none", None), ("the-first-word", "historical")):
    bad_ask(f"mode-is-{slug}", "temporal_request_unsupported", REQUEST_SUPPORTED, mode=value)
CASES.refusal("request_document", "mode-is-unhashable", args=[request(mode=["current"])], raises="builtins.TypeError",
              message="cannot use 'list' as a set element (unhashable type: 'list')", guard=REQUEST_SUPPORTED)
bad_ask("schema-is-judged-before-an-unhashable-mode", "temporal_request_unsupported", REQUEST_SUPPORTED, schema_version="x", mode=["current"])
bad_ask("current-clock-with-a-cutoff", "temporal_current_clock_is_host_owned", REQUEST_CLOCK, cutoff="2026-01-01T00:00:00Z")
bad_ask("current-clock-with-a-checkpoint", "temporal_current_clock_is_host_owned", REQUEST_CLOCK, checkpoint=D1)
bad_ask("current-clock-with-both", "temporal_current_clock_is_host_owned", REQUEST_CLOCK, **HISTORICAL)
bad_ask("current-clock-with-an-empty-cutoff", "temporal_current_clock_is_host_owned", REQUEST_CLOCK, cutoff="")
bad_ask("current-clock-with-a-false-checkpoint", "temporal_current_clock_is_host_owned", REQUEST_CLOCK, checkpoint=False)
for mode in ("historical-audit", "historical-available"):
    slug = mode.replace("historical-", "")
    for text, value in (("none", None), ("no-zone", "2026-01-01T00:00:00"), ("date-only", "2026-01-01"), ("int", 5), ("lowercase-zulu", "2026-01-01T00:00:00z")):
        bad_ask(f"{slug}-cutoff-is-{text}", NO_ZONE, REQUEST_CUTOFF, mode=mode, cutoff=value, checkpoint=D1)
    bad_ask(f"{slug}-cutoff-is-an-impossible-date", "invalid_timestamp", REQUEST_CUTOFF, mode=mode, cutoff="2026-02-30T00:00:00Z", checkpoint=D1)
    for text, value in (("none", None), ("short", "sha256:" + "a" * 63), ("long", "sha256:" + "a" * 65), ("uppercase", "sha256:" + "A" * 64), ("no-prefix", "a" * 64),
                        ("int", 5), ("trailing-newline", D1 + "\n")):
        bad_ask(f"{slug}-checkpoint-is-{text}", "invalid_digest", REQUEST_CHECKPOINT, mode=mode, cutoff="2026-01-01T00:00:00Z", checkpoint=value)
bad_ask("cutoff-is-judged-before-the-checkpoint", NO_ZONE, REQUEST_CUTOFF, mode="historical-audit", cutoff="x", checkpoint="y")
bad_ask("checkpoint-is-judged-before-the-sources", "invalid_digest", REQUEST_CHECKPOINT, mode="historical-audit", cutoff="2026-01-01T00:00:00Z", checkpoint="y", source_ids=[])
for slug, value in (("empty", []), ("none", None), ("tuple", ("a",)), ("thirty-three", [str(index) for index in range(33)])):
    bad_ask(f"sources-is-{slug}", BAD_BOUND, REQUEST_SOURCES, source_ids=value)
for slug, value in (("empty", ""), ("leading-dot", ".a"), ("with-a-space", "a b"), ("with-a-trailing-newline", "a\n"), ("non-ascii", "é"),
                    ("too-long", "s" * 257), ("none", None)):
    bad_ask(f"source-name-is-{slug}", "invalid_identity", REQUEST_SOURCE_NAME, source_ids=["ok", value])
bad_ask("duplicate-sources", "temporal_duplicate_source", REQUEST_DUPLICATE_SOURCE, source_ids=["a", "a"])
bad_ask("duplicate-sources-apart", "temporal_duplicate_source", REQUEST_DUPLICATE_SOURCE, source_ids=["a", "b", "a"])
asked("sources-differing-in-case-are-distinct", source_ids=["a", "A"])
bad_ask("sources-bound-is-judged-before-duplicates", BAD_BOUND, REQUEST_SOURCES, source_ids=["a"] * 33)
bad_ask("source-names-are-judged-before-duplicates", "invalid_identity", REQUEST_SOURCE_NAME, source_ids=["a", "a", ""])
for key, guard in (("purpose", REQUEST_PURPOSE), ("consumer", REQUEST_CONSUMER)):
    for slug, value in (("empty", ""), ("with-a-space", "a b"), ("none", None), ("too-long", "p" * 257)):
        bad_ask(f"{key}-is-{slug}", "invalid_identity", guard, **{key: value})
bad_ask("duplicates-are-judged-before-the-purpose", "temporal_duplicate_source", REQUEST_DUPLICATE_SOURCE, source_ids=["a", "a"], purpose="")
for slug, value in (("none", None), ("list", [1]), ("empty", {})):
    bad_ask(f"analysis-is-{slug}", BAD_OBJECT, REQUEST_ANALYSIS, analysis=value)
for key in ("query", "facets", "grounding", "domain_pack", "question_frontmatter"):
    value = analysis()
    del value[key]
    bad_ask(f"analysis-lacks-{key.replace('_', '-')}", BAD_OBJECT, REQUEST_ANALYSIS, analysis=value)
bad_ask("analysis-has-an-extra-field", BAD_OBJECT, REQUEST_ANALYSIS, analysis=analysis(extra=1))
bad_ask("consumer-is-judged-before-the-analysis", "invalid_identity", REQUEST_CONSUMER, consumer="", analysis=None)
bad_ask("query-over-the-limit", "temporal_query_bound_exceeded", REQUEST_QUERY, analysis=analysis(query="q" * 1025))
for slug, value in (("none", None), ("bytes", b"q"), ("list", ["q"])):
    bad_ask(f"query-is-{slug}", "temporal_query_bound_exceeded", REQUEST_QUERY, analysis=analysis(query=value))
for slug, pack, frontmatter in (("domain-pack-is-none", None, {}), ("domain-pack-is-a-list", [], {}), ("frontmatter-is-none", {}, None), ("frontmatter-is-a-list", {}, [])):
    bad_ask(slug, "temporal_analysis_invalid", REQUEST_PACK, analysis=analysis(domain_pack=pack, question_frontmatter=frontmatter))
bad_ask("query-is-judged-before-the-pack", "temporal_query_bound_exceeded", REQUEST_QUERY, analysis=analysis(query=None, domain_pack=None))
bad_ask("pack-is-judged-before-the-facets", "temporal_analysis_invalid", REQUEST_PACK, analysis=analysis(domain_pack=None, facets=5))
for key, guard in (("facets", REQUEST_LIST), ("grounding", REQUEST_LIST)):
    for slug, value in (("none", None), ("tuple", ())):
        bad_ask(f"{key}-list-is-{slug}", BAD_BOUND, guard, analysis=analysis(**{key: value}))
bad_ask("thirty-three-facets", BAD_BOUND, REQUEST_LIST, analysis=analysis(facets=[facet(id=str(index)) for index in range(33)]))
bad_ask("one-hundred-twenty-nine-groundings", BAD_BOUND, REQUEST_LIST, analysis=analysis(grounding=[ground(id=str(index)) for index in range(129)]))
bad_ask("facets-bound-is-judged-before-the-groundings-bound", BAD_BOUND, REQUEST_LIST, analysis=analysis(facets=None, grounding=None))
for slug, value in (("none", None), ("list", ["f1"]), ("empty", {}), ("extra-field", facet(extra=1)), ("no-policies", {"id": "f", "source_ids": ["src-1"]}),
                    ("no-sources", {"id": "f", "policy_ids": ["p"]}), ("no-id", {"source_ids": ["src-1"], "policy_ids": ["p"]})):
    bad_ask(f"facet-is-{slug}", BAD_OBJECT, REQUEST_ITEM, analysis=analysis(facets=[value]))
for slug, value in (("none", None), ("empty", {}), ("extra-field", ground(extra=1)), ("no-expected", {"id": "g", "source_id": "src-1", "pointer": "/a"}),
                    ("no-pointer", {"id": "g", "source_id": "src-1", "expected": None}), ("facet-fields", facet())):
    bad_ask(f"grounding-is-{slug}", BAD_OBJECT, REQUEST_ITEM, analysis=analysis(grounding=[value]))
for key, make in (("facets", facet), ("grounding", ground)):
    for slug, value in (("empty", ""), ("with-a-space", "a b"), ("none", None), ("too-long", "i" * 257)):
        bad_ask(f"{key}-id-is-{slug}", "invalid_identity", REQUEST_ITEM_ID, analysis=analysis(**{key: [make(id=value)]}))
    bad_ask(f"{key}-id-is-repeated", "temporal_duplicate_analysis_id", REQUEST_ITEM_ID, analysis=analysis(**{key: [make(id="x"), make(id="x")]}))
    bad_ask(f"{key}-id-is-repeated-after-another", "temporal_duplicate_analysis_id", REQUEST_ITEM_ID, analysis=analysis(**{key: [make(id="x"), make(id="y"), make(id="x")]}))
    asked(f"{key}-ids-differing-in-case-are-distinct", analysis=analysis(**{key: [make(id="x"), make(id="X")]}))
bad_ask("facet-id-is-read-before-its-sources", "invalid_identity", REQUEST_ITEM_ID, analysis=analysis(facets=[facet(id="", source_ids=None)]))
for slug, value in (("empty", []), ("none", None), ("thirty-three", [str(index) for index in range(33)])):
    bad_ask(f"facet-sources-is-{slug}", BAD_BOUND, REQUEST_FACET_SOURCES, source_ids=SOURCES32, analysis=analysis(facets=[facet(source_ids=value)]))
for slug, value in (("empty", ""), ("with-a-space", "a b"), ("too-long", "s" * 257)):
    bad_ask(f"facet-source-name-is-{slug}", "invalid_identity", REQUEST_FACET_SOURCE_NAME, analysis=analysis(facets=[facet(source_ids=["src-1", value])]))
bad_ask("facet-source-is-repeated", "temporal_facet_source_scope_invalid", REQUEST_FACET_SCOPE, analysis=analysis(facets=[facet(source_ids=["src-1", "src-1"])]))
bad_ask("facet-source-is-not-a-requested-source", "temporal_facet_source_scope_invalid", REQUEST_FACET_SCOPE, analysis=analysis(facets=[facet(source_ids=["other"])]))
bad_ask("facet-source-differs-in-case-from-the-requested-source", "temporal_facet_source_scope_invalid", REQUEST_FACET_SCOPE, analysis=analysis(facets=[facet(source_ids=["SRC-1"])]))
bad_ask("facet-has-one-source-outside-the-scope", "temporal_facet_source_scope_invalid", REQUEST_FACET_SCOPE, analysis=analysis(facets=[facet(source_ids=["src-1", "other"])]))
bad_ask("facet-sources-are-judged-before-the-policies", "temporal_facet_source_scope_invalid", REQUEST_FACET_SCOPE, analysis=analysis(facets=[facet(source_ids=["other"], policy_ids=None)]))
for slug, value in (("empty", []), ("none", None), ("thirty-three", [str(index) for index in range(33)])):
    bad_ask(f"facet-policies-is-{slug}", BAD_BOUND, REQUEST_POLICIES, analysis=analysis(facets=[facet(policy_ids=value)]))
for slug, value in (("empty", ""), ("with-a-space", "a b"), ("too-long", "p" * 257)):
    bad_ask(f"facet-policy-name-is-{slug}", "invalid_identity", REQUEST_POLICY_NAME, analysis=analysis(facets=[facet(policy_ids=["pol-1", value])]))
bad_ask("facet-policy-is-repeated", "temporal_duplicate_policy", REQUEST_DUPLICATE_POLICY, analysis=analysis(facets=[facet(policy_ids=["p", "p"])]))
bad_ask("facet-policy-is-repeated-apart", "temporal_duplicate_policy", REQUEST_DUPLICATE_POLICY, analysis=analysis(facets=[facet(policy_ids=["p", "q", "p"])]))
asked("facet-policies-differing-in-case-are-distinct", analysis=analysis(facets=[facet(policy_ids=["p", "P"])]))
bad_ask("second-facet-is-judged-after-the-first", "temporal_facet_source_scope_invalid", REQUEST_FACET_SCOPE, analysis=analysis(facets=[facet(id="a"), facet(id="b", source_ids=["other"])]))
bad_ask("grounding-source-is-not-a-requested-source", "temporal_grounding_scope_invalid", REQUEST_GROUNDING, analysis=analysis(grounding=[ground(source_id="other")]))
bad_ask("grounding-source-differs-in-case", "temporal_grounding_scope_invalid", REQUEST_GROUNDING, analysis=analysis(grounding=[ground(source_id="SRC-1")]))
bad_ask("grounding-source-is-none", "temporal_grounding_scope_invalid", REQUEST_GROUNDING, analysis=analysis(grounding=[ground(source_id=None)]))
bad_ask("grounding-source-is-a-list", "temporal_grounding_scope_invalid", REQUEST_GROUNDING, analysis=analysis(grounding=[ground(source_id=["src-1"])]))
for slug, value in (("empty", ""), ("no-leading-slash", "a/b"), ("hash-fragment", "#/a"), ("none", None), ("bytes", b"/a"), ("over-the-limit", "/" + "p" * 1024)):
    bad_ask(f"grounding-pointer-is-{slug}", "temporal_grounding_scope_invalid", REQUEST_GROUNDING, analysis=analysis(grounding=[ground(pointer=value)]))
for slug, value in (("bytes", b"x"), ("list", [1]), ("dict", {}), ("tuple", ())):
    bad_ask(f"grounding-expects-{slug}", "temporal_grounding_scalar_required", REQUEST_SCALAR, analysis=analysis(grounding=[ground(expected=value)]))
bad_ask("grounding-scope-is-judged-before-the-expectation", "temporal_grounding_scope_invalid", REQUEST_GROUNDING, analysis=analysis(grounding=[ground(pointer="x", expected=b"x")]))
bad_ask("second-grounding-is-judged-after-the-first", "temporal_grounding_scalar_required", REQUEST_SCALAR, analysis=analysis(grounding=[ground(id="a"), ground(id="b", expected=[])]))
bad_ask("facets-are-judged-before-the-groundings", "temporal_facet_source_scope_invalid", REQUEST_FACET_SCOPE,
        analysis=analysis(facets=[facet(source_ids=["other"])], grounding=[ground(source_id="other")]))

# ----------------------------------------------------------------------------- qualify_time
QUALIFY_UNKNOWN = 'times["published"] is not None and times["available"] is not None'
QUALIFY_FUTURE = 'times["published"] <= cutoff and times["available"] <= cutoff'
QUALIFY_OBSERVED = 'timestamp(record["observed_at"]) <= cutoff'
QUALIFY_OBSERVED_KEY = ('record["observed_at"]', 2)
QUALIFY_OBSERVED_TIME = ('timestamp(record["observed_at"])', 2)
QUALIFY_MEASUREMENT_UNKNOWN = "all(value is not None for value in measured)"
QUALIFY_MEASUREMENT_DONE = "measured[1] <= cutoff"
QUALIFY_EFFECTIVE_UNKNOWN = 'effective[0] is not None and (times["claims"]["effective"]["end"] is None or effective[1] is not None)'
QUALIFY_EFFECTIVE_WINDOW = "effective[0] <= cutoff and (effective[1] is None or cutoff < effective[1])"
QUALIFY_EXPIRY_UNKNOWN = 'times["claims"]["expires_at"] is None or times["expires"] is not None'
QUALIFY_EXPIRED = 'times["expires"] is None or cutoff < times["expires"]'
CUTOFF = at(2026, 1, 3)


def stamps(**changes):
    value = {"published": at(2026, 1, 1), "available": at(2026, 1, 2), "measurement": None, "effective": None,
             "claims": {"effective": None, "expires_at": None}, "expires": None}
    value.update(changes)
    if "claims" not in changes and value["effective"] is not None:
        end = value["effective"][1]
        value["claims"] = {"effective": {"end": None if end is None else {"value": "x", "basis": "source-declared"}}, "expires_at": None}
    return value


def observed(text="2026-01-03T00:00:00Z"):
    return {"observed_at": text}


def qualify(slug, stamp=None, cutoff=CUTOFF, mode="current", rec=None):
    CASES.value("qualify_time", slug, args=[observed() if rec is None else rec, stamps() if stamp is None else stamp, cutoff, mode])


def bad_qualify(slug, reason, guard, stamp=None, cutoff=CUTOFF, mode="current", rec=None, exception=INVALID):
    CASES.refusal("qualify_time", slug, args=[observed() if rec is None else rec, stamps() if stamp is None else stamp, cutoff, mode],
                  raises=exception, message=reason, guard=guard)


def bad_qualify_error(slug, exception, message, guard, stamp=None, cutoff=CUTOFF, mode="current", rec=None):
    bad_qualify(slug, message, guard, stamp, cutoff, mode, rec, exception)


qualify("minimal-current")
for mode in ("current", "historical-audit", "historical-available", "other", ""):
    qualify(f"mode-{mode or 'empty'}-with-everything-in-order", mode=mode)
qualify("cutoff-equals-publication-and-availability", stamps(published=CUTOFF, available=CUTOFF))
qualify("cutoff-equals-availability-in-another-zone", stamps(available=at(2026, 1, 3, 5, 30, zone=timezone(timedelta(hours=5, minutes=30)))))
qualify("cutoff-in-another-zone", cutoff=at(2026, 1, 3, 5, 30, zone=timezone(timedelta(hours=5, minutes=30))))
qualify("cutoff-in-a-negative-zone", cutoff=at(2026, 1, 2, 19, zone=timezone(timedelta(hours=-5))))
qualify("observation-equals-the-cutoff", rec=observed("2026-01-03T00:00:00Z"))
qualify("observation-equals-the-cutoff-in-another-zone", rec=observed("2026-01-03T05:30:00+05:30"))
qualify("observation-one-microsecond-before-the-cutoff", rec=observed("2026-01-02T23:59:59.999999Z"))
qualify("observation-time-is-not-read-for-historical-available", mode="historical-available", rec={})
qualify("observation-after-the-cutoff-is-allowed-for-historical-available", mode="historical-available", rec=observed("2027-01-01T00:00:00Z"))
qualify("observation-text-is-not-read-for-historical-available", mode="historical-available", rec=observed("not a time"))
qualify("measurement-ends-at-the-cutoff", stamps(measurement=(at(2025, 12, 1), CUTOFF)))
qualify("measurement-ends-before-the-cutoff", stamps(measurement=(at(2025, 12, 1), at(2025, 12, 31))))
qualify("measurement-ends-one-microsecond-before-the-cutoff", stamps(measurement=(at(2025, 12, 1), CUTOFF - US)))
qualify("measurement-start-is-not-compared", stamps(measurement=(at(2027, 1, 1), at(2025, 12, 31))))
qualify("measurement-ends-at-the-cutoff-in-another-zone", stamps(measurement=(at(2025, 12, 1), at(2026, 1, 3, 1, zone=timezone(timedelta(hours=1))))))
qualify("measurement-as-a-list", stamps(measurement=[at(2025, 12, 1), at(2025, 12, 31)]))
qualify("effective-from-before-the-cutoff-and-open", stamps(effective=(at(2026, 1, 1), None)))
qualify("effective-starts-at-the-cutoff", stamps(effective=(CUTOFF, None)))
qualify("effective-starts-one-microsecond-before-the-cutoff", stamps(effective=(CUTOFF - US, None)))
qualify("effective-ends-one-microsecond-after-the-cutoff", stamps(effective=(at(2026, 1, 1), CUTOFF + US), claims={"effective": {"end": {"value": "x", "basis": "source-declared"}},
                                                                                                                  "expires_at": None}))
qualify("effective-with-a-known-end-claim-and-a-known-end", stamps(effective=(at(2026, 1, 1), at(2026, 6, 1)), claims={"effective": {"end": {}}, "expires_at": None}))
qualify("effective-end-none-is-open-whatever-the-claim-says", stamps(effective=(at(2026, 1, 1), None), claims={"effective": {"end": None}, "expires_at": None}))
qualify("effective-end-unknown-is-fine-when-the-claim-has-no-end", stamps(effective=(at(2026, 1, 1), None), claims={"effective": {"end": None}, "expires_at": None}))
qualify("effective-starts-at-the-cutoff-in-another-zone", stamps(effective=(at(2026, 1, 3, 5, 30, zone=timezone(timedelta(hours=5, minutes=30))), None)))
qualify("expiry-after-the-cutoff", stamps(expires=at(2026, 6, 1), claims={"effective": None, "expires_at": {"value": "x"}}))
qualify("expiry-one-microsecond-after-the-cutoff", stamps(expires=CUTOFF + US, claims={"effective": None, "expires_at": {"value": "x"}}))
qualify("expiry-claim-absent-and-expiry-none", stamps(expires=None, claims={"effective": None, "expires_at": None}))
qualify("expiry-time-without-a-claim-is-not-compared-to-the-claim", stamps(expires=at(2026, 6, 1), claims={"effective": None, "expires_at": None}))
qualify("everything-set-and-in-order", stamps(measurement=(at(2025, 12, 1), at(2025, 12, 31)), effective=(at(2026, 1, 1), at(2026, 6, 1)),
                                              expires=at(2026, 6, 1), claims={"effective": {"end": {"v": 1}}, "expires_at": {"v": 1}}))
qualify("naive-times-and-cutoff-in-historical-available", stamps(published=datetime(2026, 1, 1), available=datetime(2026, 1, 2),
                                                                measurement=(datetime(2025, 12, 1), datetime(2025, 12, 31)),
                                                                effective=(datetime(2026, 1, 1), datetime(2026, 6, 1)),
                                                                expires=datetime(2026, 6, 1), claims={"effective": {"end": {}}, "expires_at": {}}),
        cutoff=datetime(2026, 1, 3), mode="historical-available", rec={})
# The first check: publication and availability must be known.
bad_qualify("publication-unknown", "temporal_availability_unknown", QUALIFY_UNKNOWN, stamps(published=None))
bad_qualify("availability-unknown", "temporal_availability_unknown", QUALIFY_UNKNOWN, stamps(available=None))
bad_qualify("both-unknown", "temporal_availability_unknown", QUALIFY_UNKNOWN, stamps(published=None, available=None))
bad_qualify("unknown-is-judged-before-the-cutoff", "temporal_availability_unknown", QUALIFY_UNKNOWN, stamps(published=None, available=at(2030, 1, 1)))
bad_qualify("availability-unknown-with-a-late-publication", "temporal_availability_unknown", QUALIFY_UNKNOWN, stamps(published=at(2030, 1, 1), available=None))
for slug, stamp in (("publication", stamps(published=CUTOFF + US)), ("availability", stamps(available=CUTOFF + US)),
                    ("publication-a-day", stamps(published=at(2026, 1, 4))), ("both", stamps(published=at(2026, 1, 4), available=at(2026, 1, 5)))):
    bad_qualify(f"{slug}-after-the-cutoff", "temporal_future_publication", QUALIFY_FUTURE, stamp)
bad_qualify("availability-one-microsecond-after-the-cutoff-in-another-zone", "temporal_future_publication", QUALIFY_FUTURE,
            stamps(available=at(2026, 1, 3, 5, 30, 0, 1, zone=timezone(timedelta(hours=5, minutes=30)))))
bad_qualify("cutoff-in-another-zone-one-microsecond-before-availability", "temporal_future_publication", QUALIFY_FUTURE,
            stamps(available=at(2026, 1, 3)), cutoff=at(2026, 1, 3, 5, 29, 59, 999999, zone=timezone(timedelta(hours=5, minutes=30))))
bad_qualify_error("naive-cutoff-against-aware-publication", "builtins.TypeError", "can't compare offset-naive and offset-aware datetimes", QUALIFY_FUTURE,
                  cutoff=datetime(2026, 1, 3), mode="historical-available")
bad_qualify_error("aware-cutoff-against-naive-publication", "builtins.TypeError", "can't compare offset-naive and offset-aware datetimes", QUALIFY_FUTURE,
                  stamps(published=datetime(2026, 1, 1)), mode="historical-available")
bad_qualify_error("aware-cutoff-against-naive-availability", "builtins.TypeError", "can't compare offset-naive and offset-aware datetimes", QUALIFY_FUTURE,
                  stamps(available=datetime(2026, 1, 2)), mode="historical-available")
bad_qualify_error("cutoff-is-text", "builtins.TypeError", "'<=' not supported between instances of 'datetime.datetime' and 'str'", QUALIFY_FUTURE, cutoff="2026-01-03", mode="historical-available")
bad_qualify_error("cutoff-is-none", "builtins.TypeError", "'<=' not supported between instances of 'datetime.datetime' and 'NoneType'", QUALIFY_FUTURE, cutoff=None, mode="historical-available")
# The host must have observed the source by the cutoff, except when only availability is asked.
for mode in ("current", "historical-audit", "other", ""):
    bad_qualify(f"observed-a-microsecond-after-the-cutoff-in-mode-{mode or 'empty'}", "temporal_not_host_observed_at_cutoff", QUALIFY_OBSERVED, mode=mode,
                rec=observed("2026-01-03T00:00:00.000001Z"))
bad_qualify("observed-after-the-cutoff-by-the-instant", "temporal_not_host_observed_at_cutoff", QUALIFY_OBSERVED, rec=observed("2026-01-03T05:30:00.000001+05:30"))
bad_qualify("observed-a-day-after-the-cutoff", "temporal_not_host_observed_at_cutoff", QUALIFY_OBSERVED, rec=observed("2026-01-04T00:00:00Z"))
bad_qualify("observation-has-no-zone", NO_ZONE, QUALIFY_OBSERVED_TIME, rec=observed("2026-01-03T00:00:00"))
bad_qualify("observation-is-not-a-time", NO_ZONE, QUALIFY_OBSERVED_TIME, rec=observed("yesterday"))
bad_qualify("observation-is-none", NO_ZONE, QUALIFY_OBSERVED_TIME, rec=observed(None))
bad_qualify("observation-is-an-impossible-date", "invalid_timestamp", QUALIFY_OBSERVED_TIME, rec=observed("2026-02-30T00:00:00Z"))
bad_qualify("observation-is-read-for-a-mode-with-a-different-case", NO_ZONE, QUALIFY_OBSERVED_TIME, mode="Historical-Available", rec=observed("x"))
CASES.refusal("qualify_time", "observation-is-missing", args=[{}, stamps(), CUTOFF, "current"], raises="builtins.KeyError", message="'observed_at'", guard=QUALIFY_OBSERVED_KEY)
bad_qualify_error("naive-cutoff-against-the-observation", "builtins.TypeError", "can't compare offset-naive and offset-aware datetimes", QUALIFY_OBSERVED,
                  stamps(published=datetime(2026, 1, 1), available=datetime(2026, 1, 2)), cutoff=datetime(2026, 1, 3))
bad_qualify("future-publication-is-judged-before-the-observation", "temporal_future_publication", QUALIFY_FUTURE, stamps(published=at(2030, 1, 1)), rec=observed("2030-01-01T00:00:00Z"))
# Measurement.
for slug, measurement in (("start", (None, at(2025, 12, 31))), ("end", (at(2025, 12, 1), None)), ("both", (None, None))):
    bad_qualify(f"measurement-{slug}-unknown", "temporal_measurement_unknown", QUALIFY_MEASUREMENT_UNKNOWN, stamps(measurement=measurement))
bad_qualify("measurement-ends-one-microsecond-after-the-cutoff", "temporal_measurement_incomplete_at_cutoff", QUALIFY_MEASUREMENT_DONE,
            stamps(measurement=(at(2025, 12, 1), CUTOFF + US)))
bad_qualify("measurement-ends-after-the-cutoff-by-the-instant", "temporal_measurement_incomplete_at_cutoff", QUALIFY_MEASUREMENT_DONE,
            stamps(measurement=(at(2025, 12, 1), at(2026, 1, 3, 1, zone=timezone(timedelta(hours=1))) + US)))
bad_qualify("measurement-ends-after-the-cutoff-by-a-year", "temporal_measurement_incomplete_at_cutoff", QUALIFY_MEASUREMENT_DONE, stamps(measurement=(at(2025, 12, 1), at(2027, 1, 1))))
bad_qualify("measurement-unknown-is-judged-before-completeness", "temporal_measurement_unknown", QUALIFY_MEASUREMENT_UNKNOWN, stamps(measurement=(None, at(2030, 1, 1))))
bad_qualify("observation-is-judged-before-the-measurement", "temporal_not_host_observed_at_cutoff", QUALIFY_OBSERVED, stamps(measurement=(None, None)),
            rec=observed("2027-01-01T00:00:00Z"))
bad_qualify("measurement-is-judged-before-the-effective-interval", "temporal_measurement_unknown", QUALIFY_MEASUREMENT_UNKNOWN,
            stamps(measurement=(None, None), effective=(None, None)))
CASES.refusal("qualify_time", "times-lack-the-measurement", args=[observed(), {"published": at(2026, 1, 1), "available": at(2026, 1, 2)}, CUTOFF, "current"],
              raises="builtins.KeyError", message="'measurement'", guard='times["measurement"]')
# Effective interval.
bad_qualify("effective-start-unknown", "temporal_effective_interval_unknown", QUALIFY_EFFECTIVE_UNKNOWN, stamps(effective=(None, None)))
bad_qualify("effective-start-unknown-with-a-known-end", "temporal_effective_interval_unknown", QUALIFY_EFFECTIVE_UNKNOWN, stamps(effective=(None, at(2026, 6, 1))))
bad_qualify("effective-end-claimed-but-unknown", "temporal_effective_interval_unknown", QUALIFY_EFFECTIVE_UNKNOWN,
            stamps(effective=(at(2026, 1, 1), None), claims={"effective": {"end": {"value": None, "basis": "unknown"}}, "expires_at": None}))
bad_qualify("effective-end-claimed-as-an-empty-object-but-unknown", "temporal_effective_interval_unknown", QUALIFY_EFFECTIVE_UNKNOWN,
            stamps(effective=(at(2026, 1, 1), None), claims={"effective": {"end": {}}, "expires_at": None}))
bad_qualify("effective-end-claimed-as-text-but-unknown", "temporal_effective_interval_unknown", QUALIFY_EFFECTIVE_UNKNOWN,
            stamps(effective=(at(2026, 1, 1), None), claims={"effective": {"end": ""}, "expires_at": None}))
bad_qualify("effective-starts-one-microsecond-after-the-cutoff", "temporal_outside_effective_interval", QUALIFY_EFFECTIVE_WINDOW, stamps(effective=(CUTOFF + US, None)))
bad_qualify("effective-starts-after-the-cutoff-by-the-instant", "temporal_outside_effective_interval", QUALIFY_EFFECTIVE_WINDOW,
            stamps(effective=(at(2026, 1, 3, 5, 30, 0, 1, zone=timezone(timedelta(hours=5, minutes=30))), None)))
bad_qualify("effective-ends-at-the-cutoff", "temporal_outside_effective_interval", QUALIFY_EFFECTIVE_WINDOW,
            stamps(effective=(at(2026, 1, 1), CUTOFF), claims={"effective": {"end": {"v": 1}}, "expires_at": None}))
bad_qualify("effective-ends-at-the-cutoff-in-another-zone", "temporal_outside_effective_interval", QUALIFY_EFFECTIVE_WINDOW,
            stamps(effective=(at(2026, 1, 1), at(2026, 1, 3, 5, 30, zone=timezone(timedelta(hours=5, minutes=30)))), claims={"effective": {"end": {"v": 1}}, "expires_at": None}))
bad_qualify("effective-ended-before-the-cutoff", "temporal_outside_effective_interval", QUALIFY_EFFECTIVE_WINDOW,
            stamps(effective=(at(2026, 1, 1), at(2026, 1, 2)), claims={"effective": {"end": {"v": 1}}, "expires_at": None}))
bad_qualify("effective-ended-one-microsecond-before-the-cutoff", "temporal_outside_effective_interval", QUALIFY_EFFECTIVE_WINDOW,
            stamps(effective=(at(2026, 1, 1), CUTOFF - US), claims={"effective": {"end": {"v": 1}}, "expires_at": None}))
bad_qualify("effective-interval-unknown-is-judged-before-the-window", "temporal_effective_interval_unknown", QUALIFY_EFFECTIVE_UNKNOWN,
            stamps(effective=(None, at(2020, 1, 1))))
bad_qualify("effective-interval-is-judged-before-the-expiry", "temporal_effective_interval_unknown", QUALIFY_EFFECTIVE_UNKNOWN,
            stamps(effective=(None, None), claims={"effective": None, "expires_at": {"v": 1}}, expires=None))
CASES.refusal("qualify_time", "times-lack-the-effective-interval", args=[observed(), {"published": at(2026, 1, 1), "available": at(2026, 1, 2), "measurement": None}, CUTOFF, "current"],
              raises="builtins.KeyError", message="'effective'", guard='times["effective"]')
CASES.refusal("qualify_time", "claims-lack-the-effective-entry", args=[observed(), stamps(effective=(at(2026, 1, 1), None), claims={"expires_at": None}), CUTOFF, "current"],
              raises="builtins.KeyError", message="'effective'", guard=QUALIFY_EFFECTIVE_UNKNOWN)
# Expiry.
bad_qualify("expiry-claimed-but-unknown", "temporal_expiry_unknown", QUALIFY_EXPIRY_UNKNOWN, stamps(claims={"effective": None, "expires_at": {"value": None, "basis": "unknown"}}))
bad_qualify("expiry-claimed-as-an-empty-object-but-unknown", "temporal_expiry_unknown", QUALIFY_EXPIRY_UNKNOWN, stamps(claims={"effective": None, "expires_at": {}}))
bad_qualify("expiry-claimed-as-text-but-unknown", "temporal_expiry_unknown", QUALIFY_EXPIRY_UNKNOWN, stamps(claims={"effective": None, "expires_at": ""}))
bad_qualify("expiry-equals-the-cutoff", "temporal_expired_at_cutoff", QUALIFY_EXPIRED, stamps(expires=CUTOFF, claims={"effective": None, "expires_at": {"v": 1}}))
bad_qualify("expiry-equals-the-cutoff-in-another-zone", "temporal_expired_at_cutoff", QUALIFY_EXPIRED,
            stamps(expires=at(2026, 1, 3, 5, 30, zone=timezone(timedelta(hours=5, minutes=30))), claims={"effective": None, "expires_at": {"v": 1}}))
bad_qualify("expiry-one-microsecond-before-the-cutoff", "temporal_expired_at_cutoff", QUALIFY_EXPIRED,
            stamps(expires=CUTOFF - US, claims={"effective": None, "expires_at": {"v": 1}}))
bad_qualify("expiry-without-a-claim-still-expires", "temporal_expired_at_cutoff", QUALIFY_EXPIRED, stamps(expires=at(2026, 1, 2), claims={"effective": None, "expires_at": None}))
bad_qualify("expiry-unknown-is-judged-before-expiry", "temporal_expiry_unknown", QUALIFY_EXPIRY_UNKNOWN,
            stamps(expires=None, claims={"effective": None, "expires_at": {"v": 1}}))
CASES.refusal("qualify_time", "claims-lack-the-expiry-entry", args=[observed(), stamps(claims={"effective": None}), CUTOFF, "current"],
              raises="builtins.KeyError", message="'expires_at'", guard=QUALIFY_EXPIRY_UNKNOWN)
CASES.refusal("qualify_time", "times-lack-the-claims", args=[observed(), {"published": at(2026, 1, 1), "available": at(2026, 1, 2), "measurement": None, "effective": None}, CUTOFF, "current"],
              raises="builtins.KeyError", message="'claims'", guard=QUALIFY_EXPIRY_UNKNOWN)
CASES.refusal("qualify_time", "times-lack-the-expiry", args=[observed(), {"published": at(2026, 1, 1), "available": at(2026, 1, 2), "measurement": None, "effective": None,
                                                                         "claims": {"expires_at": None}}, CUTOFF, "current"],
              raises="builtins.KeyError", message="'expires'", guard=QUALIFY_EXPIRED)
CASES.refusal("qualify_time", "times-lack-the-publication", args=[observed(), {}, CUTOFF, "current"], raises="builtins.KeyError", message="'published'", guard=QUALIFY_UNKNOWN, backstop=QUALIFY_FUTURE)
CASES.refusal("qualify_time", "times-lack-the-availability", args=[observed(), {"published": at(2026, 1, 1)}, CUTOFF, "current"], raises="builtins.KeyError",
              message="'available'", guard=QUALIFY_UNKNOWN, backstop=QUALIFY_FUTURE)
bad_qualify("cutoff-passes-the-expiry-and-the-window-together", "temporal_outside_effective_interval", QUALIFY_EFFECTIVE_WINDOW,
            stamps(effective=(at(2026, 1, 1), at(2026, 1, 2)), expires=at(2026, 1, 2), claims={"effective": {"end": {"v": 1}}, "expires_at": {"v": 1}}))
