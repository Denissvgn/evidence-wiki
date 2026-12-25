"""Conformance cases for ``_computation_contract``: inputs and the intended outcome of each.

A value case names no value; capture stores what the basis returns. A refusal case
names the class reference and message it expects and, as ``guard``, the condition or
statement of the stem that refuses the input. Where a helper of the stem or of a sibling
refuses on behalf of a caller, both the condition and the caller's call are named, so the
vector also pins which call refused. Comments say why an input was chosen.

``schemas`` is one vector: it holds both JSON schemas in full. The schema walk itself,
the expression language and the canonical byte profile are frozen by the vectors of the
stems that own them; here each is met through the calls this stem makes.

Some bounds of this stem are a mebibyte, so a few vectors are that large. Where a value
at such a bound has to be shown to pass ``bounded``, it is handed to ``validate_result``,
which refuses it for its shape and so records the input once, not twice.
"""

import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from tests._conformance_cases import Cases

CASES = Cases("_computation_contract")
INVALID = "stem.ComputationInvalid"
SCHEMA = "evidence-computation-definition/v1"
RESULT_SCHEMA = "evidence-computation-result/v1"
MIB = 1_048_576
SURROGATE_ERROR = "'utf-8' codec can't encode character '\\ud800' in position %d: surrogates not allowed"


def digest(domain, value):
    data = (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")
    return "sha256:" + hashlib.sha256(domain.encode("utf-8") + b"\x00" + data).hexdigest()


def nested(levels, inner):
    for _ in range(levels):
        inner = [inner]
    return inner


def refused(target, slug, args, message, guard, *, raises=INVALID, backstop=()):
    CASES.refusal(target, slug, args=args, raises=raises, message=message, guard=guard, backstop=backstop)


# ----------------------------------------------------------------------------- constants
for name in ("SCHEMA", "RESULT_SCHEMA", "MAX_BYTES", "MAX_RECORDS", "MAX_SOURCES", "MAX_GROUPS"):
    CASES.constant(name)

# ----------------------------------------------------------------------------- identifier
IDENTIFIER = "computation_identifier_invalid"
NAMED = "NAME.fullmatch(value) is not None"
TEXT_ONLY = ("type(value) is str", 1)
CASES.value("identifier", "letters-digits-underscore", args=["Total_2024"])
CASES.value("identifier", "at-the-length-limit", args=["a" * 64])
for slug, text in (("over-the-length-limit", "a" * 65), ("empty", ""), ("leading-digit", "1a"),
                   ("leading-underscore", "_a"), ("hyphen", "a-b"), ("dot", "a.b"), ("non-ascii", "café"),
                   ("trailing-lf", "a\n"), ("trailing-crlf", "a\r\n"), ("lone-surrogate", "a\ud800")):
    refused("identifier", slug, [text], IDENTIFIER, NAMED)
refused("identifier", "bytes", [b"a"], IDENTIFIER, TEXT_ONLY)
refused("identifier", "none", [None], IDENTIFIER, TEXT_ONLY)

# ----------------------------------------------------------------------------- bounded
DOCUMENT = "computation_document_bound"
WIRE = "computation_wire_type_invalid"
MAPPING = "computation_mapping_invalid"
STRING = "computation_string_invalid"
INTEGER = "computation_wire_integer_requires_decimal_string"
WIRE_TYPES = "type(item) in {dict, list, str, int, bool, type(None)}"
NO_SURROGATE = "not any(0xD800 <= ord(char) <= 0xDFFF for char in item)"
DOCUMENT_BYTES = "len(canonical_bytes(value)) <= MAX_BYTES"

CASES.value("bounded", "every-wire-type-is-returned-as-it-was",
            args=[{"z": [1, True, None, "é\t\r\n", {}, []], "a": {"k": False}}])
CASES.value("bounded", "scalar-root", args=[None])
CASES.value("bounded", "surrogate-range-neighbours", args=["\ud7ff\ue000\U0001f600"])
CASES.value("bounded", "integers-at-the-bit-limit", args=[[2**53 - 1, -(2**53 - 1)]])
refused("bounded", "integer-over-the-bit-limit", [2**53], INTEGER, "item.bit_length() <= 53")
refused("bounded", "negative-integer-over-the-bit-limit", [{"n": -(2**53)}], INTEGER, "item.bit_length() <= 53")
for slug, raw in (("float", 1.5), ("integral-float", [1.0]), ("tuple", (1,)), ("set", {1}), ("bytes", b"a"),
                  ("decimal", {"d": Decimal("1")}), ("date", date(2026, 1, 2))):
    refused("bounded", slug, [raw], WIRE, WIRE_TYPES)
refused("bounded", "integer-key", [{1: "a"}], MAPPING, "all(type(key) is str for key in item)")
refused("bounded", "one-key-of-several-is-not-text", [{"a": 1, None: 2}], MAPPING,
        "all(type(key) is str for key in item)")
CASES.value("bounded", "mapping-at-the-entry-limit", args=[{f"k{n}": 0 for n in range(4096)}])
refused("bounded", "mapping-over-the-entry-limit", [{f"k{n}": 0 for n in range(4097)}], MAPPING,
        ("len(item) <= 4096", 1))
CASES.value("bounded", "array-at-the-item-limit", args=[[0] * 4096])
refused("bounded", "array-over-the-item-limit", [[0] * 4097], "computation_array_bound", ("len(item) <= 4096", 2))
# The innermost value is at depth 24; keys and values count one level below their mapping.
CASES.value("bounded", "depth-at-the-limit", args=[nested(24, 0)])
CASES.value("bounded", "mapping-depth-at-the-limit", args=[nested(23, {"k": 0})])
refused("bounded", "depth-over-the-limit", [nested(25, 0)], DOCUMENT, "depth <= 24")
refused("bounded", "mapping-depth-over-the-limit", [nested(24, {"k": 0})], DOCUMENT, "depth <= 24")
# 1 outer list, 16 inner lists and 65,519 items are 65,536 values.
CASES.value("bounded", "values-at-the-limit", args=[[[0] * 4096] * 15 + [[0] * 4079]])
refused("bounded", "values-over-the-limit", [[[0] * 4096] * 15 + [[0] * 4080]], DOCUMENT, "seen <= 65_536")
refused("bounded", "lone-high-surrogate", ["a\ud800"], STRING, NO_SURROGATE)
refused("bounded", "lone-low-surrogate", [["\udfff"]], STRING, NO_SURROGATE)
refused("bounded", "surrogate-in-a-key", [{"\ud800": 1}], STRING, NO_SURROGATE)
refused("bounded", "surrogate-pair-as-two-code-points", ["\ud83d" + "\ude00"], STRING, NO_SURROGATE)
# Two quotes and a line feed make the canonical form three bytes longer than an ASCII text, and "é" is two
# bytes and one character: these are MIB and MIB + 1 canonical bytes.
refused("validate_result", "document-at-the-byte-limit-reaches-the-shape-check", ["é" + "x" * (MIB - 5)],
        "computation_result_schema_invalid", "validate_shape(value, schemas()[RESULT_SCHEMA])")
refused("bounded", "document-over-the-byte-limit", ["é" + "x" * (MIB - 4)], DOCUMENT, DOCUMENT_BYTES)
# A text of the length limit passes the text check and is still too large as a document.
refused("bounded", "text-at-the-length-limit-is-over-the-document-limit", ["x" * MIB], DOCUMENT, DOCUMENT_BYTES)
refused("bounded", "text-over-the-length-limit", ["x" * (MIB + 1)], STRING, "len(item) <= MAX_BYTES")

# ----------------------------------------------------------------------------- path
PATH = "computation_path_invalid"
LENGTH = "0 < len(value) <= 512"
PRINTABLE = "all(ord(c) >= 32 for c in value)"
AS_WRITTEN = "parsed.as_posix() == value"
VISIBLE = 'not part.startswith(".")'
CASES.value("path", "relative-file", args=["sources/normalized/a.md"])
CASES.value("path", "single-part", args=["wiki"])
CASES.value("path", "glob-space-non-ascii-and-delete-character", args=["a b/é*?/x\x7f"])
CASES.value("path", "lone-surrogate-is-accepted", args=["a/\ud800"])
CASES.value("path", "at-the-length-limit", args=["a" * 512])
refused("path", "over-the-length-limit", ["a" * 513], PATH, LENGTH)
refused("path", "empty", [""], PATH, LENGTH, backstop=[("bool(parsed.parts)", 1), AS_WRITTEN])
refused("path", "none", [None], PATH, ("type(value) is str", 2))
refused("path", "backslash", ["a\\b"], PATH, r'"\\" not in value')
refused("path", "colon", ["C:/a"], PATH, '":" not in value')
refused("path", "absolute", ["/a/b"], PATH, 'not value.startswith("/")')
for slug, text in (("control-character", "a/b\x1f"), ("nul", "a\x00b"), ("tab", "a\tb"), ("lf", "a\n"), ("cr", "a\rb")):
    refused("path", slug, [text], PATH, PRINTABLE)
refused("path", "current-directory", ["."], PATH, ("bool(parsed.parts)", 1))
for slug, text in (("double-slash", "a//b"), ("trailing-slash", "a/"), ("leading-dot-slash", "./a"),
                   ("inner-dot-part", "a/./b")):
    refused("path", slug, [text], PATH, AS_WRITTEN)
refused("path", "parent-part", ["a/../b"], PATH, 'part not in {".", ".."}', backstop=VISIBLE)
refused("path", "hidden-file", ["a/.env"], PATH, VISIBLE)
refused("path", "hidden-directory", [".git/config"], PATH, VISIBLE)

# ----------------------------------------------------------------------------- pointer
POINTER = "computation_pointer_invalid"
POINTER_LENGTH = ("len(value) <= 512", 2)
ROOTED = 'not value or value.startswith("/")'
ESCAPES = 're.search(r"~(?![01])", value) is None'
CASES.value("pointer", "empty-is-the-whole-document", args=[""])
CASES.value("pointer", "escapes-and-empty-parts", args=["/a~0b//~1/"])
CASES.value("pointer", "non-ascii-crlf-and-lone-surrogate", args=["/é\r\n\t\ud800"])
CASES.value("pointer", "at-the-length-limit", args=["/" + "a" * 511])
refused("pointer", "over-the-length-limit", ["/" + "a" * 512], POINTER, POINTER_LENGTH)
refused("pointer", "no-leading-slash", ["a/b"], POINTER, ROOTED)
refused("pointer", "uri-fragment", ["#/a"], POINTER, ROOTED)
refused("pointer", "unknown-escape", ["/a~2"], POINTER, ESCAPES)
refused("pointer", "trailing-tilde", ["/a~0~"], POINTER, ESCAPES)
refused("pointer", "none", [None], POINTER, ("type(value) is str", 4))

# ----------------------------------------------------------------------------- schemas
CASES.value("schemas", "both-schemas")

# ----------------------------------------------------------------------------- expression
REFERENCE_UNKNOWN = "computation_expression_reference_unknown"
KNOWN_ROOTS = 'all(ref.split(".")[0] in roots for ref in references(value))'
CASES.value("expression", "any-name-without-roots", args=["a + b.c"])
CASES.value("expression", "every-root-known", args=["record.a.b + max(total, 1)", {"record", "total"}])
CASES.value("expression", "constant-with-no-roots", args=["1 + 2", set()])
refused("expression", "unknown-root", ["record.a + other.b", {"record"}], REFERENCE_UNKNOWN, KNOWN_ROOTS)
refused("expression", "empty-roots-refuse-any-name", ["a", set()], REFERENCE_UNKNOWN, KNOWN_ROOTS)
refused("expression", "not-an-expression", ["a +"], "computation_expression_invalid", "parse(value)")

# ----------------------------------------------------------------------------- topological
CYCLE = "computation_reference_cycle"
CYCLE_REASON = '"computation_reference_cycle"'
KNOWN_EDGES = "all(set(edges) <= dependencies.keys() for edges in dependencies.values())"
CASES.value("topological", "empty", args=[{}])
# Each round takes every node that is ready, in name order: c, d before a, b, although b is ready once c is.
CASES.value("topological", "rounds-in-name-order", args=[{"b": {"c"}, "a": {"d"}, "d": set(), "c": set()}])
CASES.value("topological", "dependency-before-its-name", args=[{"a": {"z"}, "z": set()}])
CASES.value("topological", "diamond-with-edges-as-lists", args=[{"d": ["b", "c"], "c": ["a"], "b": ["a", "a"], "a": []}])
refused("topological", "unknown-dependency", [{"a": {"b"}}], "computation_reference_unknown", KNOWN_EDGES)
# With the check of the ready list gone a cycle is never left, so the reason it gives is named as the guard.
refused("topological", "self-dependency", [{"a": {"a"}}], CYCLE, CYCLE_REASON)
refused("topological", "cycle-beside-a-ready-node", [{"a": set(), "b": {"a", "c"}, "c": {"b"}}], CYCLE, CYCLE_REASON)


# ----------------------------------------------------------------------------- validate_selector
SELECTOR = "computation_selector_invalid"
LAST_PART = r're.fullmatch(r"[A-Za-z0-9_*.-]+\.md", parts[-1]) is not None'
GLOB_PATH = 'path(value["source_glob"])'


def selector(source_glob="sources/normalized/*.md", records_pointer="/records", row_key=None):
    return {"source_glob": source_glob, "records_pointer": records_pointer, "row_key": row_key, "allow_empty": False}


CASES.value("validate_selector", "without-a-row-key", args=[selector()])
CASES.value("validate_selector", "with-a-row-key", args=[selector(row_key="/id")])
CASES.value("validate_selector", "empty-pointers", args=[selector(records_pointer="", row_key="")])
CASES.value("validate_selector", "two-parts-and-every-name-character", args=[selector("d é/Az09_-.*.md")])
refused("validate_selector", "path-invalid", [selector("/a/*.md")], PATH,
        ['not value.startswith("/")', GLOB_PATH])
refused("validate_selector", "one-part", [selector("a.md")], SELECTOR, "len(parts) >= 2")
for slug, glob in (("glob-in-a-directory", "sources/*/a.md"), ("glob-in-the-first-directory", "*/a.md")):
    refused("validate_selector", slug, [selector(glob)], SELECTOR, 'not any("*" in part for part in parts[:-1])')
for slug, glob in (("not-markdown", "a/b.json"), ("upper-case-suffix", "a/b.MD"), ("space-in-the-name", "a/b c.md"),
                   ("non-ascii-name", "a/é.md"), ("question-mark", "a/?.md"), ("suffix-is-not-last", "a/b.md.bak")):
    refused("validate_selector", slug, [selector(glob)], SELECTOR, LAST_PART)
refused("validate_selector", "double-star", [selector("a/x**.md")], SELECTOR, '"**" not in candidate')
refused("validate_selector", "records-pointer-invalid", [selector(records_pointer="records")], POINTER,
        [ROOTED, 'pointer(value["records_pointer"])'])
refused("validate_selector", "row-key-invalid", [selector(row_key="id")], POINTER,
        [ROOTED, 'pointer(value["row_key"])'])
refused("validate_selector", "no-source-glob", [{}], "'source_glob'", 'value["source_glob"]',
        raises="builtins.KeyError")

# ----------------------------------------------------------------------------- validate_reference
UNKNOWN = "computation_reference_unknown"
SELECTION = "computation_group_selection_required"
KNOWN_AGGREGATION = 'ref["id"] in definition["aggregations"]'
KNOWN_METRIC = 'ref["metric"] in aggregation["metrics"]'
ONE_SELECTION = '(ref["group"] is None) != (ref["reduce"] is None)'
ARITY = 'len(ref["group"]) == len(aggregation["group_by"])'
KNOWN_GRAPH = 'ref["id"] in definition["graphs"]'
KNOWN_OUTPUT = 'ref["output"] in definition["graphs"][ref["id"]]["output_mapping"]'
TARGETS = {"aggregations": {"o": {"metrics": {"total": {}}, "group_by": ["record.a", "record.b"]}},
           "graphs": {"g": {"output_mapping": {"out": "x"}}}}


def from_aggregation(identifier="o", metric="total", group=None, reduce="sum"):
    return {"kind": "aggregation", "id": identifier, "metric": metric, "group": group, "reduce": reduce}


def from_graph(identifier="g", output="out", kind="graph"):
    return {"kind": kind, "id": identifier, "output": output}


def referring(slug, ref, message, guard, raises=INVALID, backstop=()):
    refused("validate_reference", slug, [ref, TARGETS], message, guard, raises=raises, backstop=backstop)


CASES.value("validate_reference", "reduced-aggregation", args=[from_aggregation(), TARGETS])
CASES.value("validate_reference", "group-of-every-kind", args=[
    from_aggregation(group=[{"decimal": "-1.50"}, "é"], reduce=None), TARGETS])
CASES.value("validate_reference", "group-values-that-are-not-decimals-are-not-read", args=[
    from_aggregation(group=[True, None], reduce=None), TARGETS])
CASES.value("validate_reference", "graph-output", args=[from_graph(), TARGETS])
CASES.value("validate_reference", "any-other-kind-is-read-as-a-graph", args=[from_graph(kind="other"), TARGETS])
referring("unknown-aggregation", from_aggregation("p"), UNKNOWN, KNOWN_AGGREGATION)
referring("unknown-metric", from_aggregation(metric="mean"), UNKNOWN, KNOWN_METRIC)
referring("neither-group-nor-reduce", from_aggregation(reduce=None), SELECTION, ONE_SELECTION)
referring("group-and-reduce", from_aggregation(group=["a", "b"]), SELECTION, ONE_SELECTION)
referring("group-too-short", from_aggregation(group=["a"], reduce=None), "computation_group_arity", ARITY)
referring("group-too-long", from_aggregation(group=["a", "b", "c"], reduce=None), "computation_group_arity", ARITY)
referring("group-decimal-invalid", from_aggregation(group=["a", {"decimal": "one"}], reduce=None),
          "computation_decimal_required", 'number(part["decimal"])')
referring("group-mapping-without-a-decimal", from_aggregation(group=[{}, "a"], reduce=None), "'decimal'",
          'part["decimal"]', raises="builtins.KeyError")
referring("unknown-graph", from_graph("h"), UNKNOWN, KNOWN_GRAPH)
referring("unknown-graph-output", from_graph(output="x"), UNKNOWN, KNOWN_OUTPUT)


# ----------------------------------------------------------------------------- declaration
def definition(**sections):
    return {"version": "1.0",
            "arithmetic": {"mode": "exact", "precision": 64, "scale": None, "rounding": "ROUND_HALF_EVEN"},
            "clock": {"as_of": None, "timezone": "UTC", "ambiguous": "refuse", "nonexistent": "refuse",
                      "search_days": 1},
            "tables": {}, "aggregations": {}, "graphs": {}, "invariants": {}, "cadence": {}, **sections}


def metric(op="sum", expr="record.a", denominator=None):
    return {"op": op, "expr": expr, "denominator": denominator, "unit": "u"}


def aggregation(metrics=None, **changes):
    return {"description": "d", "selector": selector(), "filter": None, "group_by": [],
            "metrics": {"total": metric()} if metrics is None else metrics, "output_target": None, **changes}


def graph(**changes):
    return {"description": "d", "constants": {}, "inputs": {}, "nodes": {"n": {"expr": "1", "unit": "u"}},
            "output_mapping": {"out": "n"}, "output_page": None, **changes}


def node(expr):
    return {"expr": expr, "unit": "u"}


def constant(value="2"):
    return {"value": value, "unit": "u"}


def invariant(target="records", **changes):
    return {"description": "d", "target": target, "selector": selector() if target == "records" else None,
            "inputs": {}, "filter": None, "assertion": "record.a > 0" if target == "records" else "1 > 0",
            "severity": "error", "failure_message": "bad", **changes}


def cadence(trigger=None, kind="status_flag", target="anything"):
    return {"description": "d", "trigger": trigger or {"type": "fixed_date", "at": "not a date"},
            "lead_alerts": [], "action": {"kind": kind, "target": target}}


def condition(expr="total > 0", inputs=None):
    return {"type": "condition", "expression": expr,
            "inputs": {"total": from_aggregation()} if inputs is None else inputs}


def row(lower, upper, value="1"):
    return {"lower": lower, "upper": upper, "value": value}


def declares(slug, value, config=None):
    CASES.value("declaration", slug, args=[value] if config is None else [value, config])


def rejects(slug, value, message, guard, config=None, raises=INVALID, backstop=()):
    refused("declaration", slug, [value] if config is None else [value, config], message, guard, raises=raises,
            backstop=backstop)


WITH_TOTAL = {"o": aggregation()}

declares("empty-sections", definition())
# Every section at once; the mappings are written out of order and the copy that comes back is sorted.
declares("every-section", definition(
    tables={"rates": [row("0", "10", "0.1"), row("10.0", None, "0.2")]},
    aggregations={"o": aggregation({"total": metric(), "rows": metric("count", None),
                                    "share": metric("ratio", "record.a", "record.b")},
                                   filter="record.a > 0", group_by=["record.kind"],
                                   output_target="wiki/outputs/o.md")},
    graphs={"later": graph(inputs={"prior": from_graph("first", "out")}, nodes={"n": node("prior + 1")}),
            "first": graph(constants={"rate": constant()}, inputs={"total": from_aggregation()},
                           nodes={"b": node("nodes.a * constants.rate"), "a": node("inputs.total + total + rate"),
                                  "c": node("b + bracket_lookup('rates', a)")},
                           output_mapping={"out": "c", "given": "total", "fixed": "rate"},
                           output_page="wiki/outputs/g.json")},
    invariants={"positive": invariant(filter="record.a != 0", failure_message="{record.id}: {record.a} é {{}}"),
                "bounded": invariant("computed", inputs={"total": from_aggregation()}, assertion="total < 10",
                                     filter="total > 0", failure_message="{total}")},
    cadence={"once": cadence(), "check": cadence(condition(), "check_invariants", "positive"),
             "run": cadence({"type": "cron", "expression": "not a cron line", "day_match": "and"},
                            "evaluate_graph", "first")}))
# Times, time zones, cron lines and lookup table names are not read.
declares("unknown-timezone-and-table-are-accepted", definition(
    clock={"as_of": "never", "timezone": "No/Such", "ambiguous": "earlier", "nonexistent": "skip",
           "search_days": 366},
    graphs={"g": graph(nodes={"n": node("bracket_lookup('missing', 1)")})}))

rejects("wire-type", definition(tables={"t": [row(0.5, None)]}), WIRE, [WIRE_TYPES, ("bounded(value)", 2)])
# The shape allows any description; only the wire check refuses this one.
rejects("surrogate-in-a-description", definition(aggregations={"o": aggregation(description="\ud800")}), STRING,
        [NO_SURROGATE, ("bounded(value)", 2)])
SHAPE = "validate_shape(value, schemas()[SCHEMA])"
SHAPE_REFUSED = "computation_schema_invalid"
rejects("not-a-mapping", [], SHAPE_REFUSED, SHAPE)
rejects("unknown-field", definition(extra=1), SHAPE_REFUSED, SHAPE)
rejects("other-version", {**definition(), "version": "1.1"}, SHAPE_REFUSED, SHAPE)
rejects("missing-section", {key: part for key, part in definition().items() if key != "cadence"},
        SHAPE_REFUSED, SHAPE)
rejects("precision-is-refused-by-the-shape", definition(arithmetic={
    "mode": "exact", "precision": 7, "scale": None, "rounding": "ROUND_HALF_EVEN"}), SHAPE_REFUSED, SHAPE)
declares("tables-at-the-mapping-limit", definition(tables={f"t{n}": [row("0", None)] for n in range(32)}))
rejects("tables-over-the-mapping-limit", definition(tables={f"t{n}": [row("0", None)] for n in range(33)}),
        SHAPE_REFUSED, SHAPE)

# A key of each section, and of each mapping inside a section, is an identifier.
for section, item, label in (("tables", [row("0", None)], "table"), ("aggregations", aggregation(), "aggregation"),
                                      ("graphs", graph(), "graph"), ("invariants", invariant(), "invariant"),
                                      ("cadence", cadence(), "cadence")):
    rejects(f"{label}-name-invalid", definition(**{section: {"1a": item}}), IDENTIFIER,
            [NAMED, ("identifier(key)", 1)])
rejects("metric-name-invalid", definition(aggregations={"o": aggregation({"_m": metric()})}), IDENTIFIER,
        [NAMED, ("identifier(key)", 2)])
rejects("constant-name-invalid", definition(graphs={"g": graph(constants={"a-b": constant()})}), IDENTIFIER,
        [NAMED, ("identifier(key)", 3)])
rejects("output-name-invalid", definition(graphs={"g": graph(output_mapping={"a b": "n"})}), IDENTIFIER,
        [NAMED, ("identifier(key)", 4)])
rejects("invariant-input-name-invalid", definition(aggregations=WITH_TOTAL, invariants={
    "i": invariant("computed", inputs={"_t": from_aggregation()})}), IDENTIFIER, [NAMED, ("identifier(key)", 5)])
rejects("condition-input-name-invalid", definition(aggregations=WITH_TOTAL, cadence={
    "c": cadence(condition("1 > 0", {"_t": from_aggregation()}))}), IDENTIFIER, [NAMED, ("identifier(key)", 6)])

# Lookup tables.
declares("table-of-one-closed-interval", definition(tables={"t": [row("-1e2", "1e2", "-0.5")]}))
rejects("table-empty", definition(tables={"t": []}), "computation_table_empty", "bool(table)")
GAP = "computation_table_gap_or_overlap"
INTERVAL = "computation_table_interval_invalid"
rejects("table-gap", definition(tables={"t": [row("0", "10"), row("11", None)]}), GAP, "lower == previous")
rejects("table-overlap", definition(tables={"t": [row("0", "10"), row("9", None)]}), GAP, "lower == previous")
rejects("table-empty-interval", definition(tables={"t": [row("5", "5")]}), INTERVAL, "lower < upper")
rejects("table-reversed-interval", definition(tables={"t": [row("5", "4")]}), INTERVAL, "lower < upper")
rejects("table-open-interval-before-the-last", definition(tables={"t": [row("0", None), row("1", None)]}),
        INTERVAL, "index == len(table) - 1")
rejects("table-lower-not-a-decimal", definition(tables={"t": [row("a", None)]}), "computation_decimal_required",
        'number(row["lower"])')
rejects("table-upper-not-a-decimal", definition(tables={"t": [row("0", "a")]}), "computation_decimal_required",
        'number(row["upper"])')
rejects("table-value-not-a-decimal", definition(tables={"t": [row("0", None, "NaN")]}),
        "computation_decimal_required", 'number(row["value"])')
rejects("table-value-over-the-number-bound", definition(tables={"t": [row("0", None, "1e257")]}),
        "computation_number_bound", 'number(row["value"])')


# Aggregations.
def aggregated(slug, item, message, guard):
    rejects(slug, definition(aggregations={"o": item}), message, guard)


METRIC_EXPRESSION = '(metric["expr"] is None) == (metric["op"] == "count")'
RATIO = '(metric["denominator"] is not None) == (metric["op"] == "ratio")'
RECORD_FORMULA = ('expression(formula, {"record"})', 1)
RECORD_METRIC = ('expression(formula, {"record"})', 2)
aggregated("aggregation-selector-invalid", aggregation(selector=selector("a.md")), SELECTOR,
           ["len(parts) >= 2", ('validate_selector(item["selector"])', 1)])
aggregated("metrics-empty", aggregation({}), "computation_metrics_empty", 'bool(item["metrics"])')
aggregated("filter-reads-something-other-than-the-record", aggregation(filter="total > 0"), REFERENCE_UNKNOWN,
           [KNOWN_ROOTS, RECORD_FORMULA])
aggregated("group-reads-something-other-than-the-record", aggregation(group_by=["record.a", "kind"]),
           REFERENCE_UNKNOWN, [KNOWN_ROOTS, RECORD_FORMULA])
aggregated("count-with-an-expression", aggregation({"m": metric("count")}), "computation_metric_expression_invalid",
           METRIC_EXPRESSION)
aggregated("sum-without-an-expression", aggregation({"m": metric("sum", None)}),
           "computation_metric_expression_invalid", METRIC_EXPRESSION)
aggregated("ratio-without-a-denominator", aggregation({"m": metric("ratio")}), "computation_ratio_invalid", RATIO)
aggregated("sum-with-a-denominator", aggregation({"m": metric(denominator="record.b")}), "computation_ratio_invalid",
           RATIO)
aggregated("metric-reads-something-other-than-the-record", aggregation({"m": metric(expr="a")}), REFERENCE_UNKNOWN,
           [KNOWN_ROOTS, RECORD_METRIC])
aggregated("denominator-reads-something-other-than-the-record",
           aggregation({"m": metric("ratio", "record.a", "b")}), REFERENCE_UNKNOWN, [KNOWN_ROOTS, RECORD_METRIC])
aggregated("output-target-invalid", aggregation(output_target="a/.b.md"), PATH,
           [VISIBLE, 'path(item["output_target"])'])


# Graphs.
def graphed(slug, item, message, guard, aggregations=None):
    rejects(slug, definition(aggregations=aggregations or {}, graphs={"g": item}), message, guard)


COLLISION = "computation_name_collision"
DISTINCT = "sum(map(len, sets)) == len(names)"
UNRESERVED = 'not names & {"record", "constants", "inputs", "nodes"}'
NODE_FORMULA = 'expression(node["expr"], names | {"constants", "inputs", "nodes"})'
TWO_PARTS = "len(parts) == 2"
DECLARED_NAME = "parts[1] in item[parts[0]]"
graphed("constant-and-node-share-a-name", graph(constants={"n": constant()}), COLLISION, DISTINCT)
graphed("input-and-constant-share-a-name", graph(constants={"a": constant()}, inputs={"a": from_aggregation()}),
        COLLISION, DISTINCT, WITH_TOTAL)
graphed("input-and-node-share-a-name", graph(inputs={"n": from_aggregation()}), COLLISION, DISTINCT, WITH_TOTAL)
for reserved in ("record", "constants", "inputs", "nodes"):
    graphed(f"reserved-name-{reserved}", graph(constants={reserved: constant()}), COLLISION, UNRESERVED)
graphed("constant-not-a-decimal", graph(constants={"c": constant("x")}), "computation_decimal_required",
        'number(constant["value"])')
graphed("graph-input-unknown", graph(inputs={"a": from_aggregation()}), UNKNOWN,
        [KNOWN_AGGREGATION, ("validate_reference(ref, value)", 1)])
graphed("node-reads-an-unknown-name", graph(nodes={"n": node("record.a")}), REFERENCE_UNKNOWN,
        [KNOWN_ROOTS, NODE_FORMULA])
graphed("node-reads-a-namespace-alone", graph(nodes={"n": node("nodes['n']")}), UNKNOWN, TWO_PARTS)
graphed("node-reads-a-field-of-a-constant", graph(constants={"c": constant()}, nodes={"n": node("constants.c.x")}),
        UNKNOWN, TWO_PARTS)
graphed("node-reads-an-unknown-constant", graph(nodes={"n": node("constants.c")}), UNKNOWN, DECLARED_NAME)
graphed("node-reads-an-unknown-input", graph(nodes={"n": node("inputs.n")}), UNKNOWN, DECLARED_NAME)
# The ordering of the nodes refuses the same name once more.
rejects("node-reads-an-unknown-node", definition(graphs={"g": graph(nodes={"n": node("nodes.m")})}), UNKNOWN,
        DECLARED_NAME, backstop=KNOWN_EDGES)
graphed("nodes-in-a-cycle-by-bare-name", graph(nodes={"n": node("m"), "m": node("n")}), CYCLE,
        "topological(node_edges)")
graphed("node-reads-itself-through-the-namespace", graph(nodes={"n": node("nodes.n")}), CYCLE,
        "topological(node_edges)")
graphed("node-reads-a-field-of-itself", graph(nodes={"n": node("n.x")}), CYCLE,
        "topological(node_edges)")
OUTPUTS = "set(item[\"output_mapping\"].values()) <= names"
graphed("no-outputs", graph(output_mapping={}), "computation_output_reference_unknown", 'bool(item["output_mapping"])')
graphed("output-of-an-unknown-name", graph(output_mapping={"out": "m"}), "computation_output_reference_unknown",
        OUTPUTS)
graphed("output-page-invalid", graph(output_page="/a.md"), PATH,
        ['not value.startswith("/")', 'path(item["output_page"])'])


def chain(total):
    """Graphs of 128 nodes, the last one short, holding ``total`` nodes in all."""
    return {f"g{start}": graph(nodes={f"n{n}": node("1") for n in range(min(128, total - start))},
                               output_mapping={"out": "n0"}) for start in range(0, total, 128)}


declares("nodes-at-the-limit", definition(graphs=chain(1024)))
rejects("nodes-over-the-limit", definition(graphs=chain(1025)), "computation_graph_bound", "total_nodes <= 1024")
rejects("graphs-in-a-cycle", definition(graphs={
    "a": graph(inputs={"x": from_graph("b")}), "b": graph(inputs={"x": from_graph("a")})}), CYCLE,
    "topological(graph_edges)")
rejects("graph-reads-itself", definition(graphs={"a": graph(inputs={"x": from_graph("a")})}), CYCLE,
        "topological(graph_edges)")


# Invariants.
def asserted(slug, item, message, guard, raises=INVALID):
    rejects(slug, definition(aggregations=WITH_TOTAL, invariants={"i": item}), message, guard, raises=raises)


TARGET = '(item["target"] == "records") == (item["selector"] is not None)'
ASSERTION = 'expression(item["assertion"], roots)'
FILTER = 'expression(item["filter"], roots)'
TARGET_INVALID = "computation_invariant_target_invalid"
asserted("records-without-a-selector", invariant(selector=None), TARGET_INVALID, TARGET)
asserted("computed-with-a-selector", invariant("computed", selector=selector()), TARGET_INVALID, TARGET)
asserted("invariant-selector-invalid", invariant(selector=selector("a.md")), SELECTOR,
         ["len(parts) >= 2", ('validate_selector(item["selector"])', 2)])
asserted("records-with-inputs", invariant(inputs={"total": from_aggregation()}), "computation_record_inputs_invalid",
         'not item["inputs"]')
asserted("invariant-input-unknown", invariant("computed", inputs={"total": from_aggregation("p")}), UNKNOWN,
         [KNOWN_AGGREGATION, ("validate_reference(ref, value)", 2)])
asserted("assertion-reads-an-unknown-name", invariant("computed", assertion="total > 0"), REFERENCE_UNKNOWN,
         [KNOWN_ROOTS, ASSERTION])
asserted("record-assertion-reads-a-bare-name", invariant(assertion="total > 0"), REFERENCE_UNKNOWN,
         [KNOWN_ROOTS, ASSERTION])
asserted("invariant-filter-reads-an-unknown-name", invariant(filter="total > 0"), REFERENCE_UNKNOWN,
         [KNOWN_ROOTS, FILTER])

# Failure messages: only plain field names may stand between braces.
FORMATTER = 'string.Formatter().parse(item["failure_message"])'
FIELD = 're.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?:\\.[A-Za-z][A-Za-z0-9_]*)*", field) is not None'
FORBIDDEN = "computation_message_format_forbidden"


def worded(slug, message, **changes):
    declares(slug, definition(invariants={"i": invariant(failure_message=message, **changes)}))


# "{a:}" has an empty format part, and "True" is a word the expression language reads as a constant.
worded("message-with-an-empty-format-part-and-a-word-constant", "{record.a:} {True}")
worded("message-of-64-parts", "{record.a}" * 64)
for slug, message in (("message-unclosed-brace", "{record.a"), ("message-single-closing-brace", "a}")):
    asserted(slug, invariant(failure_message=message), "computation_message_invalid", FORMATTER)
# A literal tail is a part of its own, and so is each doubled brace.
for slug, message in (("message-of-65-parts", "{record.a}" * 64 + "."), ("message-of-65-escaped-braces", "{{" * 65)):
    asserted(slug, invariant(failure_message=message), "computation_message_bound", "len(parts) <= 64")
asserted("message-format-part", invariant(failure_message="{record.a:>9}"), FORBIDDEN, "not spec")
asserted("message-conversion", invariant(failure_message="{record.a!r}"), FORBIDDEN, "conversion is None")
for slug, message in (("message-positional-field", "{}"), ("message-numbered-field", "{0}"),
                      ("message-indexed-field", "{record[0]}"), ("message-field-with-a-space", "{record.a }"),
                      ("message-hidden-field", "{record._a}"), ("message-non-ascii-field", "{record.é}")):
    asserted(slug, invariant(failure_message=message), FORBIDDEN, FIELD)
asserted("message-field-reads-an-unknown-name", invariant(failure_message="{total}"), REFERENCE_UNKNOWN,
         [KNOWN_ROOTS, "expression(field, roots)"])
# With roots given, references() reads the field a second time, so it takes over where parse(value) is gone.
rejects("message-field-is-a-keyword", definition(aggregations=WITH_TOTAL, invariants={
    "i": invariant(failure_message="{if}")}), "computation_expression_invalid", "parse(value)",
    backstop="references(value)")


# Cadence.
def scheduled(slug, item, message, guard):
    rejects(slug, definition(aggregations=WITH_TOTAL, cadence={"c": item}), message, guard)


ACTION = 'action["target"] in value[section]'
CONDITION = 'expression(trigger["expression"], set(trigger["inputs"]))'
scheduled("condition-input-unknown", cadence(condition(inputs={"total": from_aggregation("p")})), UNKNOWN,
          [KNOWN_AGGREGATION, ("validate_reference(ref, value)", 3)])
scheduled("condition-reads-an-unknown-name", cadence(condition("other > 0")), REFERENCE_UNKNOWN,
          [KNOWN_ROOTS, CONDITION])
scheduled("action-graph-unknown", cadence(kind="evaluate_graph", target="o"), "computation_action_target_unknown",
          ACTION)
scheduled("action-invariant-unknown", cadence(kind="check_invariants", target="o"),
          "computation_action_target_unknown", ACTION)

# Two outputs may not name one file, whether two aggregations or an aggregation and a graph.
DISTINCT_OUTPUTS = "len(destinations) == len(set(destinations))"
rejects("two-aggregations-write-one-file", definition(aggregations={
    "a": aggregation(output_target="x/y.md"), "b": aggregation(output_target="x/y.md")}),
    "computation_output_collision", DISTINCT_OUTPUTS)
rejects("aggregation-and-graph-write-one-file", definition(
    aggregations={"a": aggregation(output_target="x/y.md")}, graphs={"g": graph(output_page="x/y.md")}),
    "computation_output_collision", DISTINCT_OUTPUTS)

# With a configuration, selectors and outputs are held to its directories. Without one they are not.
OUTSIDE_NORMALIZED = "computation_selector_outside_normalized"
OUTSIDE_SCOPE = "computation_output_outside_derived_scope"
PARENT = 'PurePosixPath(item["selector"]["source_glob"]).parent.as_posix() == normalized'
UNDER_ROOT = 'output.startswith(output_root + "/")'
ROOT_IN_WIKI = 'output_root.startswith(wiki + "/")'
NOT_FORBIDDEN = "not any(_overlaps(output, root) for root in forbidden)"
SUFFIX = 'PurePosixPath(output).suffix in {".md", ".json"}'


def writes(target):
    return definition(aggregations={"o": aggregation(output_target=target)})


declares("any-output-without-a-configuration", writes("raw/a.txt"))
declares("default-directories", definition(
    aggregations={"o": aggregation(output_target="wiki/outputs/o.md")},
    graphs={"g": graph(output_page="wiki/outputs/sub/g.json")}, invariants={"i": invariant()}), {})
declares("configured-directories", definition(
    aggregations={"o": aggregation(selector=selector("n/*.md"), output_target="kb/derived/o.md")}),
    {"sources": {"normalized_dir": "n", "cards_dir": "c"}, "wiki": {"root": "kb"},
     "outputs": {"default_dir": "kb/derived"}, "raw": {"source_roots": ["r"]}, "other": 1})
declares("default-output-directory-follows-the-wiki-root", writes("kb/outputs/o.md"), {"wiki": {"root": "kb"}})
rejects("aggregation-selector-outside-normalized", definition(aggregations={
    "o": aggregation(selector=selector("other/*.md"))}), OUTSIDE_NORMALIZED, PARENT, {})
rejects("selector-below-normalized", definition(aggregations={
    "o": aggregation(selector=selector("sources/normalized/sub/*.md"))}), OUTSIDE_NORMALIZED, PARENT, {})
rejects("invariant-selector-outside-normalized", definition(invariants={
    "i": invariant(selector=selector("other/*.md"))}), OUTSIDE_NORMALIZED, PARENT, {})
rejects("output-outside-the-output-directory", writes("wiki/o.md"), OUTSIDE_SCOPE, UNDER_ROOT, {})
rejects("graph-output-outside-the-output-directory", definition(graphs={"g": graph(output_page="wiki/g.md")}),
        OUTSIDE_SCOPE, UNDER_ROOT, {})
rejects("output-directory-name-is-only-a-prefix", writes("wiki/outputs-old/o.md"), OUTSIDE_SCOPE, UNDER_ROOT, {})
rejects("output-directory-outside-the-wiki", writes("reports/o.md"), OUTSIDE_SCOPE, ROOT_IN_WIKI,
        {"outputs": {"default_dir": "reports"}})
rejects("output-directory-is-the-wiki-root", writes("wiki/o.md"), OUTSIDE_SCOPE, ROOT_IN_WIKI,
        {"outputs": {"default_dir": "wiki"}})
rejects("output-among-the-questions", writes("wiki/questions/o.md"), OUTSIDE_SCOPE, NOT_FORBIDDEN,
        {"outputs": {"default_dir": "wiki/questions"}})
rejects("output-among-the-normalized-sources", definition(aggregations={
    "o": aggregation(selector=selector("wiki/outputs/n/*.md"), output_target="wiki/outputs/n/o.md")}),
    OUTSIDE_SCOPE, NOT_FORBIDDEN, {"sources": {"normalized_dir": "wiki/outputs/n"}})
rejects("output-is-the-cards-directory", writes("wiki/outputs/cards.md"), OUTSIDE_SCOPE, NOT_FORBIDDEN,
        {"sources": {"cards_dir": "wiki/outputs/cards.md"}})
rejects("output-under-a-raw-root-written-with-a-slash", writes("wiki/outputs/raw/o.md"), OUTSIDE_SCOPE,
        NOT_FORBIDDEN, {"raw": {"source_roots": ["x", "wiki/outputs/raw/"]}})
# The default cards directory and raw root, met by putting the wiki where they are.
rejects("output-among-the-default-cards", definition(aggregations={
    "o": aggregation(output_target="sources/cards/o.md")}), OUTSIDE_SCOPE, NOT_FORBIDDEN,
    {"wiki": {"root": "sources"}, "outputs": {"default_dir": "sources/cards"}})
rejects("output-under-the-default-raw-root", writes("raw/outputs/o.md"), OUTSIDE_SCOPE, NOT_FORBIDDEN,
        {"wiki": {"root": "raw"}})
rejects("output-suffix", writes("wiki/outputs/o.txt"), OUTSIDE_SCOPE, SUFFIX, {})
rejects("output-upper-case-suffix", writes("wiki/outputs/o.MD"), OUTSIDE_SCOPE, SUFFIX, {})
rejects("configured-normalized-directory-invalid", definition(), PATH,
        [AS_WRITTEN, 'path(config.get("sources", {}).get("normalized_dir", "sources/normalized"))'],
        {"sources": {"normalized_dir": "sources/normalized/"}})
rejects("configured-wiki-root-invalid", definition(), PATH,
        ['not value.startswith("/")', 'path(config.get("wiki", {}).get("root", "wiki"))'], {"wiki": {"root": "/wiki"}})
rejects("configured-output-directory-invalid", definition(), PATH,
        [VISIBLE, 'path(config.get("outputs", {}).get("default_dir", wiki + "/outputs"))'],
        {"outputs": {"default_dir": "wiki/.out"}})

# The four sections that hold directories are mappings, whether or not the declaration names an output.
SECTION_INVALID = "computation_configuration_section_invalid"
IS_MAPPING = "isinstance(config.get(section, {}), dict)"
for section in ("sources", "wiki", "outputs", "raw"):
    rejects(f"empty-section-{section}", definition(), SECTION_INVALID, IS_MAPPING, {section: None})
rejects("section-is-a-list", definition(), SECTION_INVALID, IS_MAPPING, {"wiki": []})
rejects("section-is-text", definition(), SECTION_INVALID, IS_MAPPING, {"raw": "raw"})
declares("empty-section-that-holds-no-directory", definition(), {"integrations": None, "raw": {}})

# Text is not read letter by letter, nor a mapping key by key.
ROOTS_INVALID = "computation_source_roots_invalid"
IS_LIST = "isinstance(raw_roots, list)"
for slug, roots in (("text", "wiki/outputs"), ("none", None), ("a-mapping", {"wiki/outputs": True})):
    rejects(f"raw-roots-are-{slug}", writes("wiki/outputs/o.md"), ROOTS_INVALID, IS_LIST,
            {"raw": {"source_roots": roots}})
rejects("raw-roots-are-text-without-an-output", definition(), ROOTS_INVALID, IS_LIST,
        {"raw": {"source_roots": "raw"}})
declares("no-raw-roots", writes("wiki/outputs/o.md"), {"raw": {"source_roots": []}})

# A raw root or the cards directory is read as inventory reads it, once the declaration names an output.
ROOT_INVALID = "computation_evidence_root_invalid"
READ_ROOT = "_evidence_root(root)"


def raw_root(value):
    return {"raw": {"source_roots": ["raw", value]}}


def cards(value):
    return {"sources": {"cards_dir": value}}


for slug, config, guard in (
        ("raw-root-is-a-number", raw_root(5), ("type(value) is str", 3)),
        ("raw-root-is-empty-text", raw_root(""), ("bool(parsed.parts)", 2)),
        ("raw-root-is-a-space", raw_root(" "), ("bool(parsed.parts)", 2)),
        ("raw-root-is-the-workspace", raw_root("."), ("bool(parsed.parts)", 2)),
        ("raw-root-is-absolute", raw_root("/wiki/outputs"), "not parsed.is_absolute()"),
        ("raw-root-is-absolute-with-a-backslash", raw_root("\\wiki\\outputs"), "not parsed.is_absolute()"),
        ("raw-root-goes-up", raw_root("wiki/../wiki/outputs"), '".." not in parsed.parts'),
        ("raw-root-goes-up-with-backslashes", raw_root("wiki\\..\\wiki\\outputs"), '".." not in parsed.parts'),
        ("cards-directory-is-none", cards(None), ("type(value) is str", 3)),
        ("cards-directory-is-the-workspace", cards("./"), ("bool(parsed.parts)", 2)),
        ("cards-directory-goes-up", cards("../cards"), '".." not in parsed.parts')):
    rejects(slug, writes("wiki/outputs/o.md"), ROOT_INVALID, [guard, READ_ROOT], config)
rejects("graph-output-with-a-raw-root-that-is-the-workspace", definition(
    graphs={"g": graph(output_page="wiki/outputs/g.md")}), ROOT_INVALID, [("bool(parsed.parts)", 2), READ_ROOT],
    raw_root("."))
declares("roots-are-not-read-without-an-output", definition(aggregations=WITH_TOTAL),
         {"raw": {"source_roots": [".", "/a", "../b", 5, None]}, "sources": {"cards_dir": None}})
for slug, root in (("dot", "./wiki/outputs"), ("double-slash", "wiki//outputs/"), ("inner-dot", "wiki/./outputs"),
                   ("backslash", "wiki\\outputs"), ("white-space", "\u00a0 wiki/outputs\n"),
                   ("parent-directory", "wiki")):
    rejects(f"raw-root-spelled-with-{slug}", writes("wiki/outputs/o.md"), OUTSIDE_SCOPE, NOT_FORBIDDEN,
            raw_root(root))
rejects("cards-directory-spelled-with-dot", writes("wiki/outputs/o.md"), OUTSIDE_SCOPE, NOT_FORBIDDEN,
        cards("./wiki/outputs"))
for slug, root in (("dot", "./raw/data"), ("trailing-slash", "raw/data/"), ("hidden", "raw/.private"),
                   ("name-that-only-starts-alike", "wiki/output"), ("deeper-directory", "wiki/outputs/o.md/x"),
                   ("over-the-length-of-a-path", "raw/" + "d" * 510)):
    declares(f"raw-root-elsewhere-{slug}", writes("wiki/outputs/o.md"), raw_root(root))

# Names that differ only in letter case or Unicode form count as one directory, as on macOS.
ONE_SPELLING = ('target, root = (unicodedata.normalize("NFD", unicodedata.normalize("NFD", value).casefold()) '
                'for value in (target, root))', "without it the two names are compared as they are written")


def one_directory(slug, output, config, **changes):
    value = definition(aggregations={"o": aggregation(output_target=output, **changes)})
    CASES.refusal("declaration", slug, args=[value, config], raises=INVALID, message=OUTSIDE_SCOPE,
                  guard=NOT_FORBIDDEN, setup=ONE_SPELLING)


one_directory("raw-root-in-another-letter-case", "wiki/outputs/o.md", raw_root("wiki/Outputs"))
one_directory("parent-raw-root-in-another-letter-case", "wiki/outputs/o.md", raw_root("WIKI"))
one_directory("output-is-the-cards-directory-in-another-letter-case", "wiki/outputs/cards.md",
              cards("wiki/outputs/CARDS.md"))
one_directory("questions-in-another-letter-case", "wiki/Questions/o.md", {"outputs": {"default_dir": "wiki/Questions"}})
one_directory("normalized-sources-in-another-letter-case", "wiki/outputs/n/o.md",
              {"sources": {"normalized_dir": "wiki/outputs/N"}}, selector=selector("wiki/outputs/N/*.md"))
for slug, folder, root in (
        ("composed-and-upper-case", "\u00e9tude", "\u00c9tude"),
        ("composed-and-decomposed", "\u00e9tude", "e\u0301tude"),
        ("sharp-s-and-double-s", "stra\u00dfe", "STRASSE"),
        # Composed before they are folded, these two would keep different forms.
        ("letter-with-two-marks", "\u0390", "\u0399\u0308\u0301"),
        # Folding turns the mark below into a letter, so the marks have to be put in order before it.
        ("mark-that-folds-to-a-letter", "\u03b1\u0308\u0345", "\u1fb3\u0308")):
    one_directory(f"one-name-{slug}", f"wiki/{folder}/o.md",
                  {"outputs": {"default_dir": f"wiki/{folder}"}, **raw_root(f"wiki/{root}")})
declares("raw-root-with-another-accent", writes("wiki/\u00e9tude/o.md"),
         {"outputs": {"default_dir": "wiki/\u00e9tude"}, **raw_root("wiki/etude")})
declares("raw-roots-that-only-look-alike", writes("wiki/\u0131\uff41/o.md"),
         {"outputs": {"default_dir": "wiki/\u0131\uff41"}, "raw": {"source_roots": ["wiki/i\uff41", "wiki/\u0131a"]}})
# White space at the edge of a directory name: some readers drop it, as inventory and normalization do, and
# some keep it, as the selector does. Outputs may go to neither name.
BOTH_NAMES = ("forbidden = [name for root in forbidden for name in (_evidence_root(root), PurePosixPath(root).as_posix())]",
              "without it only the text of the configuration is protected")
AS_NORMALIZED = {"sources": {"normalized_dir": "wiki/data "}}


def edge(slug, output, config, *, setup=(), **changes):
    """An output refused for one of the two names; the output directory is the one the output lies in."""
    value = definition(aggregations={"o": aggregation(output_target=output, **changes)})
    folder = output.rpartition("/")[0]
    CASES.refusal("declaration", slug, args=[value, {"outputs": {"default_dir": folder}, **config}], raises=INVALID,
                  message=OUTSIDE_SCOPE, guard=NOT_FORBIDDEN, setup=setup)


for kind, config, changes in (("normalized-sources", AS_NORMALIZED, {"selector": selector("wiki/data /*.md")}),
                              ("cards-directory", cards("wiki/data "), {}), ("raw-root", raw_root("wiki/data "), {})):
    edge(f"{kind}-with-a-space-at-the-end", "wiki/data /o.md", config, **changes)
    edge(f"{kind}-without-its-space-at-the-end", "wiki/data/o.md", config, setup=BOTH_NAMES, **changes)
edge("questions-of-a-wiki-with-a-space-in-front", " wiki/questions/o.md", {"wiki": {"root": " wiki"}})
edge("first-raw-root-with-a-no-break-space", "wiki/data\u00a0/o.md",
     {"raw": {"source_roots": ["wiki/data\u00a0", "raw"]}})
edge("first-raw-root-without-its-no-break-space", "wiki/data/o.md",
     {"raw": {"source_roots": ["wiki/data\u00a0", "raw"]}}, setup=BOTH_NAMES)
# The name that keeps its white space is compared like any other: slashes and letter case do not count.
edge("raw-root-with-a-space-in-front-and-slashes", " wiki/outputs/o.md",
     {"wiki": {"root": " wiki"}, **raw_root(" wiki//outputs/")}, setup=BOTH_NAMES)
edge("raw-root-with-a-space-in-another-letter-case", "wiki/data /o.md", raw_root("wiki/DATA "), setup=ONE_SPELLING)
# What a root refers to is decided without the white space at its edges.
rejects("raw-root-is-absolute-after-a-space", writes("wiki/outputs/o.md"), ROOT_INVALID,
        ["not parsed.is_absolute()", READ_ROOT], raw_root(" /wiki/outputs"))
rejects("raw-root-goes-up-before-a-space", writes("wiki/outputs/o.md"), ROOT_INVALID,
        ['".." not in parsed.parts', READ_ROOT], raw_root("raw/.. "))
# White space elsewhere, or more of it, makes another name.
declares("output-directory-with-a-space-the-raw-root-lacks", writes("wiki/data /o.md"),
         {"outputs": {"default_dir": "wiki/data "}, **raw_root("wiki/data")})
declares("output-directory-with-a-space-in-front-the-raw-root-lacks", writes("wiki/ data/o.md"),
         {"outputs": {"default_dir": "wiki/ data"}, **raw_root("wiki/data")})
declares("output-directory-with-another-number-of-spaces", writes("wiki/data  /o.md"),
         {"outputs": {"default_dir": "wiki/data  "}, **raw_root("wiki/data ")})
declares("raw-roots-with-a-space-inside", writes("wiki/outputs/o.md"),
         {"raw": {"source_roots": ["wiki /outputs", "wiki/out puts"]}})
# The wiki, the output directory and the normalized sources are compared as they are written.
declares("wiki-with-a-space-in-front", writes(" wiki/outputs/o.md"), {"wiki": {"root": " wiki"}})
rejects("output-directory-in-another-letter-case", writes("wiki/Outputs/o.md"), OUTSIDE_SCOPE, UNDER_ROOT, {})
rejects("wiki-root-in-another-letter-case", writes("Wiki/outputs/o.md"), OUTSIDE_SCOPE, ROOT_IN_WIKI,
        {"outputs": {"default_dir": "Wiki/outputs"}})
rejects("selector-in-another-letter-case", definition(aggregations={
    "o": aggregation(selector=selector("sources/Normalized/*.md"))}), OUTSIDE_NORMALIZED, PARENT, {})
# Every output is held against every root, not only the last of each.
rejects("first-output-in-the-first-raw-root", definition(
    aggregations={"o": aggregation(output_target="wiki/outputs/a/o.md")},
    graphs={"g": graph(output_page="wiki/outputs/g.md")}), OUTSIDE_SCOPE, NOT_FORBIDDEN,
    {"raw": {"source_roots": ["wiki/outputs/a", "raw"]}})
# Where several checks would refuse, the first in this order names the reason.
rejects("section-before-raw-roots-and-paths", definition(), SECTION_INVALID, IS_MAPPING,
        {"raw": {"source_roots": "raw"}, "sources": {"normalized_dir": "/n"}, "outputs": None})
rejects("raw-roots-before-paths", definition(), ROOTS_INVALID, IS_LIST,
        {"raw": {"source_roots": "raw"}, "sources": {"normalized_dir": "/n"}})
rejects("raw-root-before-selectors-and-outputs", definition(aggregations={
    "o": aggregation(selector=selector("other/*.md"), output_target="wiki/o.md")}), ROOT_INVALID,
    [("bool(parsed.parts)", 2), READ_ROOT], raw_root("."))

# ----------------------------------------------------------------------------- definition_id
CASES.value("definition_id", "empty-mapping", args=[{}])
CASES.value("definition_id", "keys-in-one-order", args=[{"b": [1, 2], "a": "é"}])
CASES.value("definition_id", "keys-in-the-other-order", args=[{"a": "é", "b": [1, 2]}])
for slug, raw in (("integer", 1), ("float", 1.0), ("text", "1"), ("boolean", True), ("list-order", [2, 1])):
    CASES.value("definition_id", slug, args=[{"a": raw}])
refused("definition_id", "not-a-finite-number", [{"a": float("nan")}],
        "Out of range float values are not JSON compliant: nan", "content_id(SCHEMA, value)",
        raises="builtins.ValueError")

# ----------------------------------------------------------------------------- configuration_id
CONFIG_BOUND = "computation_configuration_bound"
TYPE_INVALID = "computation_configuration_type_invalid"
NONFINITE = "computation_configuration_nonfinite"
ENCODABLE = "kind in {str, bool, int, type(None)}"


def identified(slug, value):
    CASES.value("configuration_id", slug, args=[value])


identified("empty-mapping", {})
identified("empty-sequence", [])
identified("keys-in-one-order", {"b": [1, 2], "a": {"d": None, "c": "é"}})
identified("keys-in-the-other-order", {"a": {"c": "é", "d": None}, "b": [1, 2]})
identified("sequence-order-counts", {"b": [2, 1], "a": {"d": None, "c": "é"}})
for slug, raw in (("integer", 1), ("text", "1"), ("boolean", True), ("float", 1.0), ("zero", 0.0),
                  ("negative-zero", -0.0), ("float-fraction", 0.1), ("none", None), ("date", date(2026, 1, 2)),
                  ("datetime", datetime(2026, 1, 2)),
                  ("datetime-with-offset", datetime(2026, 1, 2, 3, 4, 5, 6, timezone(timedelta(hours=2)))),
                  ("bytes", b"2026-01-02"), ("big-integer", -(10**100))):
    identified(f"{slug}-value", {"a": raw})
identified("depth-at-the-limit", nested(32, 0))
refused("configuration_id", "depth-over-the-limit", [nested(33, 0)], CONFIG_BOUND, ("depth <= 32", 1))
refused("configuration_id", "mapping-depth-over-the-limit", [nested(32, {"k": 0})], CONFIG_BOUND, ("depth <= 32", 1))
# The mapping, the list and its 65,534 items are 65,536 values; the key is not one.
identified("values-at-the-limit", {"k": [0] * 65_534})
refused("configuration_id", "values-over-the-limit", [{"k": [0] * 65_535}], CONFIG_BOUND, "visited <= 65_536")
refused("configuration_id", "integer-key", [{1: 2}], "computation_configuration_key_invalid",
        "all(type(key) is str for key in value)")
for slug, raw in (("infinity", float("inf")), ("not-a-number", [float("nan")])):
    refused("configuration_id", slug, [raw], NONFINITE, "math.isfinite(value)")
for slug, raw in (("tuple", (1,)), ("set", {1}), ("decimal", {"a": Decimal("1")}), ("bytearray", bytearray(b"a"))):
    refused("configuration_id", slug, [raw], TYPE_INVALID, ENCODABLE)
refused("configuration_id", "lone-surrogate", ["\ud800"], SURROGATE_ERROR % 8,
        'content_id("computation-configuration/v1", encode(config))', raises="builtins.UnicodeEncodeError")
refused("configuration_id", "integer-over-the-text-limit", [10**4300],
        "Exceeds the limit (4300 digits) for integer string conversion; use sys.set_int_max_str_digits() to "
        "increase the limit", "str(value)", raises="builtins.ValueError")

# ----------------------------------------------------------------------------- validate_result
ZERO = "sha256:" + "0" * 64
IDENTITY = "computation_result_identity_invalid"
RESULT_SHAPE = "validate_shape(value, schemas()[RESULT_SCHEMA])"
SAME_IDENTITY = ('value["result_id"] == content_id(RESULT_SCHEMA, {key: part for key, part in value.items() '
                 'if key != "result_id"})')


def scalar(text, *lineage):
    return {"type": "decimal", "value": text, "formatted": text, "rounded": False, "lineage": list(lineage),
            "unit": "u"}


def body(**changes):
    return {"schema_version": RESULT_SCHEMA, "definition_id": ZERO, "definition": definition(),
            "configuration_id": ZERO, "input_id": ZERO, "engine_id": ZERO,
            "clock": {"as_of": None, "timezone": {"name": "UTC", "provider": "p", "sha256": "0"}, "schedules": []},
            "status": "passed", "sources": [], "records": [], "aggregations": {}, "graphs": {}, "invariants": [],
            "findings": [], "limits": [], "operations": 0, "lineage": {}, **changes}


def result(**changes):
    value = body(**changes)
    return {**value, "result_id": digest(RESULT_SCHEMA, value)}


# The result states 81.4 - 79 = 99. Arithmetic is not repeated, so only the form and the identifier count.
WRONG_SUM = result(
    definition=definition(graphs={"g": graph(constants={"revenue": constant("81.4"), "cost": constant("79")},
                                             nodes={"margin": node("revenue - cost")},
                                             output_mapping={"margin": "margin"})}),
    graphs={"g": {"nodes": {"margin": scalar("99")}, "inputs": {}, "outputs": {"margin": scalar("99")},
                  "order": ["margin"]}})
CASES.value("validate_result", "empty-result", args=[result()])
CASES.value("validate_result", "keys-in-any-order", args=[dict(reversed(result(status="failed").items()))])
CASES.value("validate_result", "wrong-sum-under-a-matching-identifier", args=[WRONG_SUM])
# declaration() would refuse this definition, and definition_id is not compared with it.
CASES.value("validate_result", "definition-is-checked-for-shape-only", args=[
    result(definition=definition(tables={"1a": []}))])
refused("validate_result", "identifier-of-other-content", [{**result(), "operations": 1}], IDENTITY, SAME_IDENTITY)
refused("validate_result", "arbitrary-identifier", [{**result(), "result_id": ZERO}], IDENTITY, SAME_IDENTITY)
refused("validate_result", "wire-type", [{**result(), "operations": 0.0}], WIRE, [WIRE_TYPES, ("bounded(value)", 3)])
for slug, value in (("missing-field", {key: part for key, part in result().items() if key != "limits"}),
                    ("unknown-field", result(extra=1)), ("unknown-status", result(status="ok")),
                    ("other-schema-version", result(schema_version="evidence-computation-result/v2")),
                    ("identifier-in-upper-case", {**result(), "result_id": "sha256:" + "A" * 64}),
                    ("definition-of-another-shape", result(definition={}))):
    refused("validate_result", slug, [value], "computation_result_schema_invalid", RESULT_SHAPE)

# ----------------------------------------------------------------------------- validate_yaml
YAML_INVALID = "computation_yaml_invalid"
YAML_BOUND = "computation_yaml_bound"
ALIAS = "computation_yaml_alias_forbidden"
KEY = "computation_yaml_key_invalid"
DUPLICATE = "computation_yaml_duplicate_key"
NOT_REPEATED = "not inside or id(node) not in met"
TEXT_KEY = 'key.tag == "tag:yaml.org,2002:str"'
UNIQUE = "label not in seen"
NODE_BOUND = "inspected <= 65_536"
NODE_DEPTH = ("depth <= 32", 2)
SIZE = 'len(text.encode("utf-8")) <= MAX_BYTES'


def accepts(slug, text):
    CASES.value("validate_yaml", slug, args=[text])


def denies(slug, text, message, guard, raises=INVALID, backstop=()):
    refused("validate_yaml", slug, [text], message, guard, raises=raises, backstop=backstop)


accepts("empty-text", "")
accepts("comment-only-with-crlf", "# é\r\n")
accepts("scalar-document", "text")
accepts("computation-block", "computation:\r\n  version: '1.0'\r\n  tables: {}\r\n  list: [1, a, ~]\r\n")
accepts("computation-is-not-a-mapping", "computation: 1\n")
accepts("tab-inside-a-quoted-text", "computation: {a: 'b\tc'}\n")
accepts("tags-and-values-are-not-constructed", "computation: {a: !custom b, c: 2026-99-99}\n")
accepts("quoted-numeric-and-tagged-text-keys", "computation: {'1': a, !!str 2: b, '*': c}\n")
accepts("at-the-byte-limit", "#" + "x" * (MIB - 1))
# MIB characters and one byte more.
denies("over-the-byte-limit", "#é" + "x" * (MIB - 2), CONFIG_BOUND, SIZE)
denies("lone-surrogate", "a: \ud800", "'utf-8' codec can't encode character '\\ud800' in position 3: surrogates "
       "not allowed", 'text.encode("utf-8")', raises="builtins.UnicodeEncodeError")
denies("bytes-are-not-text", b"a: 1", "'bytes' object has no attribute 'encode'", "text.encode",
       raises="builtins.AttributeError")
for slug, text in (("unclosed-sequence", "computation: [\n"), ("undefined-alias", "a: *x\n"),
                   ("two-documents", "a: 1\n---\nb: 2\n"), ("control-character", "a: \x00"),
                   ("character-over-the-unicode-range", 'a: "\\UFFFFFFFF"\n')):
    denies(slug, text, YAML_INVALID, "compose_current(text)")
# A tab after a colon is read by LibYAML and refused by the portable parser, which decides for text with a tab.
denies("tab-after-a-colon", "computation:\t{a: 1}\n", YAML_INVALID, "compose_current(text)")

# Values count towards the bound and keys do not: the mapping, the list and its 65,534 items.
accepts("values-at-the-limit", "{a: [" + "1," * 65_534 + "]}")
denies("values-over-the-limit", "{a: [" + "1," * 65_535 + "]}", YAML_BOUND, NODE_BOUND)
# Outside a computation block an alias counts again every time it repeats something.
denies("repeated-aliases-grow-past-the-value-limit",
       "a: &a [" + "1," * 41 + "]\nb: &b [" + "*a," * 41 + "]\nc: [" + "*b," * 41 + "]\n", YAML_BOUND, NODE_BOUND)
accepts("depth-at-the-limit", "[" * 32 + "1" + "]" * 32)
denies("depth-over-the-limit", "[" * 33 + "1" + "]" * 33, YAML_BOUND, NODE_DEPTH)
# A mapping at the limit holds keys and values one level further down.
denies("mapping-depth-over-the-limit", "[" * 32 + "{a: 1}" + "]" * 32, YAML_BOUND, NODE_DEPTH)

accepts("aliases-outside-computation", "a: &x [1]\nb: *x\nc: &y {p: 1}\nd: {<<: *y}\ncomputation: {e: 1}\n")
accepts("alias-outside-of-an-anchor-inside", "computation: &c {x: &b 1}\ncopy: *c\nother: [*b, *b]\n")
accepts("alias-as-a-key-after-the-block", "computation: {x: &b 1}\n*b : 2\n")
accepts("node-that-contains-itself-outside", "loop: &l {self: *l}\ncomputation: {x: 1}\n")
accepts("document-that-contains-itself-outside", "&r {a: *r, computation: {}}\n")
for slug, text in (("alias-within-the-block", "computation: {a: &x [1], b: *x}\n"),
                   ("alias-to-a-value-defined-outside", "base: &b {v: 1}\ncomputation: {x: *b}\n"),
                   ("block-that-is-an-alias", "base: &b {v: 1}\ncomputation: *b\n"),
                   ("alias-deep-inside-the-block", "base: &b t\ncomputation: {a: [1, {c: [*b]}]}\n"),
                   ("alias-to-a-key-defined-outside", "&b base: 1\ncomputation: {x: *b}\n"),
                   ("alias-as-a-key-inside", "&b base: 1\ncomputation: {*b : 1}\n"),
                   ("alias-in-a-block-further-down", "a: [{computation: {x: &b 1, y: *b}}]\n"),
                   ("alias-that-repeats-a-mapping-holding-a-block", "a: &x {computation: {}}\nb: *x\n")):
    denies(slug, text, ALIAS, NOT_REPEATED)
denies("node-that-contains-itself-inside", "computation: &c {nested: *c}\n", YAML_BOUND, "id(node) not in ancestors")
denies("block-that-is-the-whole-document", "&r {computation: *r}\n", YAML_BOUND, "id(node) not in ancestors")

# Keys inside a computation block are text, and never the merge key.
for slug, text in (("integer-key", "computation: {1: a}\n"), ("boolean-key", "computation: {a: {true: b}}\n"),
                   ("null-key", "computation: [{~: b}]\n")):
    denies(slug, text, KEY, TEXT_KEY)
denies("sequence-as-a-key", "computation: {[k]: v}\n", KEY, ("isinstance(key, yaml.ScalarNode)", 1),
       backstop=TEXT_KEY)
denies("merge-key", "computation: {<<: {a: 1}}\n", KEY, TEXT_KEY, backstop='key.value != "<<"')
denies("quoted-merge-key", "computation: {'<<': 1}\n", KEY, 'key.value != "<<"')

accepts("duplicate-keys-outside-computation", "a: 1\na: 2\ncomputation: {a: 1}\nb: {a: 1, a: 2}\n")
accepts("keys-that-are-not-text-outside-computation", "1: a\n? [b]\n: c\n<<: {d: 1}\n")
accepts("one-computation-key-in-each-of-two-mappings", "a: {computation: 1}\nb: {computation: 2}\n")
for slug, text in (("two-computation-blocks", "computation: {a: 1}\ncomputation: {a: 2}\n"),
                   ("escaped-spelling-of-computation", '"\\u0063omputation": {}\ncomputation: null\n'),
                   ("two-blocks-further-down", "a:\n- {computation: 1, computation: 2}\n"),
                   ("duplicate-inside-the-block", "computation: {a: 1, a: 2}\n"),
                   ("duplicate-deep-inside-the-block", "computation: {t: [{a: 1, 'a': 2}]}\n")):
    denies(slug, text, DUPLICATE, UNIQUE)

# A mapping that a merge key brings in shares its keys with the mapping it is merged into, however deep it stands.
for slug, text in (("merged-block-before-a-block", "<<: {computation: {a: 1}}\ncomputation: {a: 2}\n"),
                   ("merged-block-after-a-block", "computation: {a: 2}\n<<: {computation: {a: 1}}\n"),
                   ("blocks-from-two-merge-keys", "<<: {computation: 1}\n<<: {computation: 2}\n"),
                   ("blocks-from-one-merge-list", "<<: [{computation: 1}, {computation: 2}]\n"),
                   ("merged-block-below-a-second-merge-key",
                    "<<: {<<: [{b: 1}, {computation: 1}]}\ncomputation: 2\n"),
                   ("merge-key-written-as-a-tag", "!!merge m: {computation: 1}\ncomputation: 2\n"),
                   ("merged-alias-of-a-mapping-with-a-block", "base: &b {computation: 1}\n<<: *b\ncomputation: 2\n"),
                   ("merged-block-further-down", "a: [{<<: {computation: 1}, computation: 2}]\n")):
    denies(slug, text, DUPLICATE, UNIQUE)
denies("second-block-under-a-key-tagged-as-a-value", "!!value computation: 1\ncomputation: 2\n", DUPLICATE, UNIQUE)
denies("merged-alias-that-repeats-the-only-block", "base: &b {computation: 1}\n<<: *b\n", ALIAS, NOT_REPEATED)
accepts("one-merged-block", "<<: {computation: {a: 1}}\n")
accepts("one-block-in-a-merge-list", "<<: [{a: 1}, {computation: 1}, {b: 2}]\n")
accepts("block-under-a-quoted-merge-key", "'<<': {computation: 1}\ncomputation: 2\n")
accepts("block-below-a-merged-key", "<<: {a: {computation: 1}}\ncomputation: 2\n")
accepts("blocks-in-a-list-below-a-merged-key", "<<: {a: [{computation: 1}, {computation: 2}]}\n")

# The loader makes text of a mapping key with either tag: {=: computation} is read as "computation". The check goes by
# the tag, whatever the key holds.
NOT_READ_AS_TEXT = 'key.tag not in {"tag:yaml.org,2002:str", "tag:yaml.org,2002:value"}'
for slug, text in (("mapping-key-tagged-as-text", "computation: {a: 1}\n? !!str {=: computation}\n: {a: 2}\n"),
                   ("mapping-key-tagged-as-a-value", "computation: 1\n? !!value {=: computation}\n: 2\n"),
                   ("only-block-under-a-mapping-key", "? !!str {=: computation}\n: {a: &x [1], b: *x}\n"),
                   ("mapping-key-tagged-as-text-further-down", "a: [{? !!str {=: computation} : 1}]\n"),
                   ("mapping-key-with-any-other-content", "? !!str {b: 1}\n: c\n"),
                   ("sequence-key-tagged-as-text", "? !!str [computation]\n: c\n")):
    denies(slug, text, KEY, NOT_READ_AS_TEXT)
denies("mapping-key-tagged-as-text-inside", "computation: {? !!str {b: c} : 1}\n", KEY,
       ("isinstance(key, yaml.ScalarNode)", 1), backstop=NOT_READ_AS_TEXT)
accepts("mapping-key-with-no-tag", "? {=: computation}\n: 1\ncomputation: 2\n")
accepts("value-key-that-is-not-a-mapping", "=: 1\ncomputation: {a: 1}\n")

# ----------------------------------------------------------------------------- ledger
CASES.restate("pointer:none", "a check of the same text now stands above this one, so its guard has another "
              'occurrence number; guards were [["type(value) is str", 3]]')
SECOND_PARTS = "a check of the same text now stands below this one, which so needs an occurrence number; "
CASES.restate("path:current-directory", SECOND_PARTS + 'guards were [["bool(parsed.parts)", null]]')
CASES.restate("path:empty", SECOND_PARTS + "backstops were " + json.dumps(
    [["bool(parsed.parts)", None], ["parsed.as_posix() == value", None]]))
for slug in ("output-among-the-questions", "output-among-the-normalized-sources", "output-is-the-cards-directory",
             "output-under-a-raw-root-written-with-a-slash", "output-among-the-default-cards",
             "output-under-the-default-raw-root"):
    CASES.restate(f"declaration:{slug}", "evidence directories are now compared without regard to letter case and "
                  "Unicode form, so the guard that refuses has another text; guards were " + json.dumps(
                      [['not any(output == root or output.startswith(root.rstrip("/") + "/") for root in forbidden)',
                        None]]))
