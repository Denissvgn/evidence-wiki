"""Quote folding, location anchors and the two verdict functions live in core stems.

``_core_quotes`` holds the text folding, the quote match, the page, section and title anchors that
``verify_quotes`` defined, and ``verify_quote``, the verdict on one quote. ``_core_structured`` holds
``verify_anchor``, the verdict on one structured-view anchor. The old stems keep each moved name, bound
to the core object, and keep what reads files, the environment or the command line. Neither verdict
function is bound under its own name in ``verify_quotes``; the per-entry checks call the core.
"""

from __future__ import annotations

import ast
import itertools
import json
import random
import time
import unicodedata
from pathlib import Path

import pytest

from tests._script_loader import load_isolated_module_uncached

REPO_ROOT = Path(__file__).resolve().parents[1]
TREES = ("workspace-template/scripts", "examples/urban-heat-resilience-workspace/scripts")
MOVED_NAMES = (
    "RESULT_VERIFIED",
    "RESULT_QUOTE_NOT_FOUND",
    "RESULT_QUOTE_AMBIGUOUS",
    "RESULT_ANCHOR_NOT_FOUND",
    "RESULT_QUOTE_NOT_AT_ANCHOR",
    "normalize_quote_text",
    "quote_match",
    "page_anchor",
    "section_anchor",
    "resolve_anchor",
)
FUNCTIONS = ("normalize_quote_text", "quote_match", "page_anchor", "section_anchor", "resolve_anchor")
ENGINE_NAMES = (
    "load_config",
    "load_sibling_module",
    "main",
    "normalized_record_content",
    "parse_args",
    "run_verify",
    "split_page",
    "timestamp_utc",
    "verify_anchor_entry",
    "verify_entry",
)
VERDICT_KEYS = ("anchor", "global_occurrence_count", "match_type", "occurrence_count", "result", "message", "remediation")
ENTRY_KEYS = (
    "claim",
    "source_id",
    "form",
    "quote",
    "location_hint",
    "normalized_record",
    "artifacts",
    "policy",
)
_LOADS = itertools.count()
each_tree = pytest.mark.parametrize("tree", TREES)

RECORD_BODY = """# Overview

Prices fell. The price fell sharply in March.

## Detail

The price fell sharply again.

<!-- page: 1 -->
First page text.
<!-- page: 2 -->
Second page text. The price fell sharply.
"""


def fresh(tree: str, stem: str):
    return load_isolated_module_uncached(f"core_quotes_split_{stem}_{next(_LOADS)}", REPO_ROOT / tree / f"{stem}.py")


def record_text(body: str, **frontmatter: object) -> str:
    lines = ["---", *(f"{key}: {json.dumps(value)}" for key, value in frontmatter.items()), "---", body]
    return "\n".join(lines)


def workspace_with_record(stem, root: Path, text: str, sidecar: bytes | None = None) -> None:
    record, _ = stem.normalized_record_path(root, {}, "src-a")
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(text, encoding="utf-8")
    if sidecar is not None:
        path, _ = stem.structured_view_path(root, {}, "src-a")
        path.write_bytes(sidecar)


# --------------------------------------------------------------------------------- bindings


@each_tree
def test_every_moved_name_is_the_core_object(tree):
    stem = fresh(tree, "verify_quotes")
    core = stem._core_quotes
    for name in MOVED_NAMES:
        assert getattr(stem, name) is getattr(core, name), name
    for name in FUNCTIONS:
        assert getattr(stem, name).__module__ == "_core_quotes", name


@each_tree
def test_the_structured_view_stem_folds_text_through_the_same_core(tree):
    stem = fresh(tree, "verify_quotes")
    structured = stem._structured_view
    # Each loaded script holds its own copy of the core scripts, so the folding is the same code, not the same object.
    folding = structured._core_structured._core_quotes.normalize_quote_text
    assert folding.__module__ == stem.normalize_quote_text.__module__ == "_core_quotes"
    assert folding.__code__.co_code == stem.normalize_quote_text.__code__.co_code
    assert structured.expected_matches.__module__ == "_core_structured"
    assert structured.expected_matches("It\u2019s", "it's")


@each_tree
def test_the_readers_and_the_command_line_stay_in_the_engine_stem(tree):
    stem = fresh(tree, "verify_quotes")
    for name in ENGINE_NAMES:
        assert getattr(stem, name).__module__ == stem.__name__, name
        assert not hasattr(stem._core_quotes, name), name
        assert not hasattr(stem._core_structured, name), name


@each_tree
def test_the_verdict_functions_are_written_in_the_core_and_not_bound_in_the_engine_stem(tree):
    stem = fresh(tree, "verify_quotes")
    assert not hasattr(stem, "verify_quote")
    assert not hasattr(stem, "verify_anchor")
    assert stem._core_quotes.verify_quote.__module__ == "_core_quotes"
    assert stem._core_structured.verify_anchor.__module__ == "_core_structured"


@each_tree
def test_the_core_script_imports_only_the_standard_library_and_refuses_no_platform(tree):
    source = (REPO_ROOT / tree / "_core_quotes.py").read_text(encoding="utf-8")
    imported = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
    assert imported == {"__future__", "re", "unicodedata", "typing"}
    assert "os.name" not in source and "SystemExit" not in source and "sys.path" not in source


# ------------------------------------------------------------------ the per-entry checks call the core


@each_tree
def test_verify_entry_takes_its_verdict_from_the_core(tree, tmp_path, monkeypatch):
    stem = fresh(tree, "verify_quotes")
    workspace_with_record(stem, tmp_path, record_text(RECORD_BODY, title="Price report"))
    calls = []
    real = stem._core_quotes.verify_quote

    def spy(frontmatter, body, quote, location_hint):
        calls.append((frontmatter, body, quote, location_hint))
        return real(frontmatter, body, quote, location_hint)

    monkeypatch.setattr(stem._core_quotes, "verify_quote", spy)
    entry = {"claim": "c", "source_id": "src-a", "form": "quote", "quote": "The price fell sharply again.", "location_hint": "Detail"}
    result = stem.verify_entry(tmp_path, {}, entry)
    assert [(c[0], c[2], c[3]) for c in calls] == [({"title": "Price report"}, "The price fell sharply again.", "Detail")]
    assert calls[0][1] == stem.normalized_record_content(stem.normalized_record_path(tmp_path, {}, "src-a")[0])[1]
    assert tuple(result) == ENTRY_KEYS + VERDICT_KEYS
    assert result["result"] == stem.RESULT_VERIFIED
    assert result["anchor"] == {"type": "section", "label": "Detail", "status": "matched"}


@each_tree
def test_verify_entry_without_a_record_does_not_ask_the_core(tree, tmp_path, monkeypatch):
    stem = fresh(tree, "verify_quotes")
    monkeypatch.setattr(stem._core_quotes, "verify_quote", lambda *args: pytest.fail("no record to judge"))
    entry = {"claim": "c", "source_id": "src-a", "form": "quote", "quote": "x", "location_hint": None}
    assert stem.verify_entry(tmp_path, {}, entry)["result"] == stem.RESULT_SOURCE_NOT_NORMALIZED


@each_tree
def test_a_refusing_quote_verdict_keeps_the_report_key_order(tree, tmp_path):
    stem = fresh(tree, "verify_quotes")
    workspace_with_record(stem, tmp_path, record_text(RECORD_BODY, title="Price report"))
    entry = {"claim": "c", "source_id": "src-a", "form": "quote", "quote": "absent words", "location_hint": "No such heading"}
    result = stem.verify_entry(tmp_path, {}, entry)
    assert tuple(result) == ENTRY_KEYS + (
        "anchor",
        "global_occurrence_count",
        "result",
        "match_type",
        "occurrence_count",
        "message",
        "remediation",
    )
    assert (result["result"], result["match_type"], result["occurrence_count"]) == (stem.RESULT_ANCHOR_NOT_FOUND, None, 0)


def anchor_entry(pointer: str, expected: object) -> dict:
    return {
        "claim": "c",
        "source_id": "src-a",
        "form": "anchor",
        "anchor": {"pointer": pointer, "expected": expected},
    }


def bound_sidecar(stem, document: object) -> tuple[bytes, str]:
    data = json.dumps(document).encode("utf-8")
    return data, stem._structured_view.content_hash(data)


@each_tree
def test_verify_anchor_entry_takes_the_verdict_from_the_core_when_the_view_loaded(tree, tmp_path, monkeypatch):
    stem = fresh(tree, "verify_quotes")
    data, digest = bound_sidecar(stem, {"price": {"value": 23.99}})
    workspace_with_record(stem, tmp_path, record_text("body", title="t", structured_view={"path": "x", "content_hash": digest}), data)
    calls = []
    real = stem._core_structured.verify_anchor

    def spy(document, pointer, expected):
        calls.append((document, pointer, expected))
        return real(document, pointer, expected)

    monkeypatch.setattr(stem._core_structured, "verify_anchor", spy)
    result = stem.verify_anchor_entry(tmp_path, {}, anchor_entry("price/value", "23.990"))
    assert calls == [({"price": {"value": 23.99}}, "price/value", "23.990")]
    assert result["result"] == stem.RESULT_VERIFIED
    assert (result["pointer"], result["resolved"], result["remediation"]) == ("/price/value", "23.99", "No remediation required.")
    refused = stem.verify_anchor_entry(tmp_path, {}, anchor_entry("price/value", "24.00"))
    assert refused["result"] == stem.RESULT_ANCHOR_VALUE_MISMATCH
    assert refused["remediation"] == stem.ANCHOR_REMEDIATION[stem.RESULT_ANCHOR_VALUE_MISMATCH]
    assert len(calls) == 2


@each_tree
def test_verify_anchor_entry_keeps_the_report_key_order(tree, tmp_path):
    stem = fresh(tree, "verify_quotes")
    data, digest = bound_sidecar(stem, {"a": "x"})
    workspace_with_record(stem, tmp_path, record_text("body", title="t", structured_view={"path": "x", "content_hash": digest}), data)
    result = stem.verify_anchor_entry(tmp_path, {}, anchor_entry("a", "x"))
    assert tuple(result) == (
        "claim",
        "source_id",
        "form",
        "pointer",
        "expected",
        "resolved",
        "normalized_record",
        "structured_view",
        "artifacts",
        "policy",
        "message",
        "result",
        "remediation",
    )


@each_tree
def test_a_view_that_did_not_load_is_not_judged_by_the_core(tree, tmp_path, monkeypatch):
    stem = fresh(tree, "verify_quotes")
    monkeypatch.setattr(stem._core_structured, "verify_anchor", lambda *args: pytest.fail("no document to judge"))
    data, digest = bound_sidecar(stem, {"a": "x"})
    workspace_with_record(stem, tmp_path, record_text("body", title="t", structured_view={"path": "x", "content_hash": digest}), data + b" ")
    corrupt = stem.verify_anchor_entry(tmp_path, {}, anchor_entry("a", "x"))
    assert corrupt["result"] == stem.RESULT_STRUCTURED_VIEW_CORRUPT
    assert corrupt["remediation"] == stem.ANCHOR_REMEDIATION[stem.RESULT_STRUCTURED_VIEW_CORRUPT]
    workspace_with_record(stem, tmp_path, record_text("body", title="t"))
    missing = stem.verify_anchor_entry(tmp_path, {}, anchor_entry("a", "x"))
    assert missing["result"] == stem.RESULT_STRUCTURED_VIEW_MISSING
    assert missing["pointer"] == "/a" and missing["resolved"] is None


@each_tree
def test_the_remediation_table_reads_the_core_advice(tree):
    stem = fresh(tree, "verify_quotes")
    core = stem._core_structured.ANCHOR_VERDICT_REMEDIATION
    assert set(core) == {
        stem.RESULT_ANCHOR_POINTER_NOT_FOUND,
        stem.RESULT_ANCHOR_TARGET_NOT_SCALAR,
        stem.RESULT_ANCHOR_VALUE_MISMATCH,
    }
    for result, advice in core.items():
        assert stem.ANCHOR_REMEDIATION[result] is advice
    assert set(stem.ANCHOR_REMEDIATION) == set(stem._structured_view.ANCHOR_RESULTS)


# ------------------------------------------------------------------------------------ verify_quote


@each_tree
def test_a_quote_inside_its_section_verifies(tree):
    core = fresh(tree, "_core_quotes")
    verdict = core.verify_quote({}, RECORD_BODY, "The price fell sharply again.", "Detail")
    assert tuple(verdict) == VERDICT_KEYS
    assert verdict == {
        "anchor": {"type": "section", "label": "Detail", "status": "matched"},
        "global_occurrence_count": 1,
        "match_type": "exact",
        "occurrence_count": 1,
        "result": "verified",
        "message": "Quote maps to one retained occurrence at the requested anchor.",
        "remediation": "No remediation required.",
    }


@each_tree
def test_a_quote_that_occurs_twice_in_its_scope_is_ambiguous(tree):
    core = fresh(tree, "_core_quotes")
    verdict = core.verify_quote({}, "twice and twice\n", "twice", None)
    assert (verdict["result"], verdict["occurrence_count"], verdict["global_occurrence_count"]) == ("quote_ambiguous", 2, 2)
    assert verdict["anchor"] == {"type": None, "label": None, "status": "not_requested"}
    assert verdict["message"] == "Quote occurs more than once within the selected evidence scope."
    assert verdict["remediation"].startswith("Add a more specific page/section anchor")


@each_tree
def test_a_quote_elsewhere_in_the_body_is_not_at_the_anchor(tree):
    core = fresh(tree, "_core_quotes")
    verdict = core.verify_quote({}, RECORD_BODY, "First page text.", "page 2")
    assert verdict["result"] == "quote_not_at_anchor"
    assert (verdict["match_type"], verdict["occurrence_count"], verdict["global_occurrence_count"]) == (None, 0, 1)
    assert verdict["anchor"] == {"type": "page", "label": "page 2", "status": "matched"}
    assert verdict["message"] == "Quote exists in the normalized record but not at the requested anchor."
    assert verdict["remediation"].startswith("Correct the location_hint or quote")


@each_tree
def test_a_quote_the_body_does_not_hold_is_not_found(tree):
    core = fresh(tree, "_core_quotes")
    verdict = core.verify_quote({}, RECORD_BODY, "never written", "Detail")
    assert verdict["result"] == "quote_not_found"
    assert (verdict["match_type"], verdict["occurrence_count"], verdict["global_occurrence_count"]) == (None, 0, 0)
    assert verdict["message"] == "Quote was not found in the normalized record after whitespace/case normalization."
    assert verdict["remediation"].startswith("Use a verbatim retained quote")


@each_tree
@pytest.mark.parametrize("hint", ["No such section", "page 9", "part", "Page 03"])
def test_a_hint_that_selects_nothing_or_several_parts_is_an_anchor_failure(tree, hint):
    core = fresh(tree, "_core_quotes")
    body = "# Counterpart\nx\n# Part\ny\n<!-- page: 3 -->\nz\n"
    verdict = core.verify_quote({}, body, "x", hint)
    assert tuple(verdict) == ("anchor", "global_occurrence_count", "result", "match_type", "occurrence_count", "message", "remediation")
    assert verdict["result"] == "anchor_not_found"
    assert verdict["occurrence_count"] == 0
    assert verdict["match_type"] == "exact" and verdict["global_occurrence_count"] == 1
    assert verdict["anchor"]["status"] in {"not_found", "ambiguous"}
    assert verdict["message"] == "The requested page/section anchor was not uniquely resolved in the normalized record."
    assert verdict["remediation"].startswith("Correct the location_hint to a retained page marker")


@each_tree
def test_the_whole_body_match_type_is_kept_when_the_anchor_fails(tree):
    core = fresh(tree, "_core_quotes")
    verdict = core.verify_quote({}, "Plain TEXT here\n", "plain text", "missing")
    assert (verdict["result"], verdict["match_type"], verdict["global_occurrence_count"]) == ("anchor_not_found", "normalized", 1)


@each_tree
def test_page_and_section_anchors_scope_the_match(tree):
    core = fresh(tree, "_core_quotes")
    page = core.verify_quote({}, RECORD_BODY, "The price fell sharply.", "p. 2")
    assert (page["result"], page["anchor"]) == ("verified", {"type": "page", "label": "page 2", "status": "matched"})
    nested = "# A\nintro\n## B\ninner quote\n# C\nouter\n"
    assert core.verify_quote({}, nested, "inner quote", "a")["result"] == "verified"
    assert core.verify_quote({}, nested, "outer", "A")["result"] == "quote_not_at_anchor"
    assert core.verify_quote({}, nested, "outer", "C")["anchor"] == {"type": "section", "label": "C", "status": "matched"}


@each_tree
def test_a_title_hint_selects_the_frontmatter_title(tree):
    core = fresh(tree, "_core_quotes")
    verdict = core.verify_quote({"title": "Annual Price Report"}, "body text\n", "price report", "Normalized  Title")
    assert (verdict["result"], verdict["match_type"]) == ("verified", "normalized")
    assert verdict["anchor"] == {"type": "title", "label": "normalized title", "status": "matched"}
    assert verdict["global_occurrence_count"] == 0
    for frontmatter in ({}, {"title": "  "}, {"title": 3}):
        missing = core.verify_quote(frontmatter, "body text\n", "body", "title")
        assert (missing["result"], missing["anchor"]["status"]) == ("anchor_not_found", "not_found")


@each_tree
def test_text_is_folded_before_a_normalized_match(tree):
    core = fresh(tree, "_core_quotes")
    body = "The \u201cOf\ufb01ce\u201d\u2014it\u2019s  \u2013 open.\nA long exten-\nded word.\n"
    folded = core.verify_quote({}, body, '"office"-it\'s - open.', None)
    assert (folded["result"], folded["match_type"]) == ("verified", "normalized")
    joined = core.verify_quote({}, body, "extended word", None)
    assert (joined["result"], joined["match_type"]) == ("verified", "normalized_dehyphenated")
    retained = core.verify_quote({}, body, "exten-ded", None)
    assert (retained["result"], retained["match_type"]) == ("verified", "normalized")
    assert core.normalize_quote_text("A\u00adB\u2011C") == "ab-c"
    # By default a line-break hyphen is kept, as a compound word keeps its own; the quote match asks for the joined form.
    assert core.normalize_quote_text("Exten-\n  ded") == "exten-ded"
    assert core.normalize_quote_text("Exten-\n  ded", dehyphenate_line_breaks=True) == "extended"


@each_tree
def test_a_blank_quote_verifies_only_in_an_empty_scope(tree):
    core = fresh(tree, "_core_quotes")
    empty = core.verify_quote({}, "", "", None)
    assert (empty["result"], empty["match_type"], empty["occurrence_count"]) == ("verified", "exact", 1)
    spaced = core.verify_quote({}, "# H\n", "", "H")
    assert (spaced["result"], spaced["occurrence_count"]) == ("quote_ambiguous", 5)


@each_tree
def test_the_quote_is_taken_as_given_and_nothing_is_read(tree):
    core = fresh(tree, "_core_quotes")
    padded = core.verify_quote({}, "a b\n", " a b ", None)
    assert (padded["result"], padded["match_type"]) == ("verified", "normalized")
    frontmatter = {"title": "T"}
    core.verify_quote(frontmatter, "b", "b", "title")
    assert frontmatter == {"title": "T"}


# ----------------------------------------------------------------------------------- verify_anchor


@each_tree
@pytest.mark.parametrize(
    ("document", "pointer", "expected", "resolved"),
    [
        ({"p": {"v": "23.99 EUR"}}, "p/v", "23.99  eur", "23.99 EUR"),
        ({"p": 23.99}, "/p", "23.990", "23.99"),
        ({"items": [{"ok": True}]}, "/items/0/ok", "TRUE", "true"),
        ({"gap": None}, "gap", "null", "null"),
        ({"a/b": {"m~n": 5}}, "/a~1b/m~0n", 5, "5"),
    ],
)
def test_an_anchor_that_reaches_an_equal_scalar_verifies(tree, document, pointer, expected, resolved):
    core = fresh(tree, "_core_structured")
    verdict = core.verify_anchor(document, pointer, expected)
    assert tuple(verdict) == ("result", "pointer", "resolved", "message", "remediation")
    assert verdict["result"] == "verified"
    assert verdict["resolved"] == resolved
    assert verdict["pointer"] == core.normalize_pointer(pointer)
    assert verdict["remediation"] == "No remediation required."
    assert verdict["message"] == (
        f"Pointer {verdict['pointer']} resolves to {resolved!r} in the record's structured view, "
        "equal to the anchor's expected value."
    )


@each_tree
@pytest.mark.parametrize("pointer", ["missing", "/a/9", "/a/x", "/a/~2", "a/b/c", "/a/-"])
def test_a_pointer_that_names_nothing_is_not_found(tree, pointer):
    core = fresh(tree, "_core_structured")
    verdict = core.verify_anchor({"a": [1, 2], "b": "text"}, pointer, "1")
    assert verdict["result"] == "anchor_pointer_not_found"
    assert verdict["resolved"] is None
    assert verdict["pointer"] == core.normalize_pointer(pointer)
    assert verdict["message"] == core.resolve_pointer({"a": [1, 2], "b": "text"}, pointer).detail
    assert verdict["remediation"] == core.ANCHOR_VERDICT_REMEDIATION["anchor_pointer_not_found"]


@each_tree
@pytest.mark.parametrize(("pointer", "kind"), [("a", "object"), ("b", "array"), ("", "object")])
def test_a_pointer_to_a_subtree_is_not_a_scalar(tree, pointer, kind):
    core = fresh(tree, "_core_structured")
    verdict = core.verify_anchor({"a": {"x": 1}, "b": [1]}, pointer, "1")
    assert verdict["result"] == "anchor_target_not_scalar"
    assert verdict["resolved"] is None
    assert verdict["message"] == (
        f"Pointer {pointer if pointer in {'', '/'} else '/' + pointer} resolves to a JSON {kind}; "
        "an anchor must cite one scalar field, not a subtree."
    )
    assert verdict["remediation"] == core.ANCHOR_VERDICT_REMEDIATION["anchor_target_not_scalar"]


@each_tree
def test_a_scalar_that_differs_is_a_mismatch_and_says_what_was_reached(tree):
    core = fresh(tree, "_core_structured")
    verdict = core.verify_anchor({"p": "23.99 EUR"}, "p", "23.99")
    assert verdict["result"] == "anchor_value_mismatch"
    assert verdict["resolved"] == "23.99 EUR"
    assert verdict["message"] == "Pointer /p resolves to '23.99 EUR', which is not equal to the expected '23.99'."
    assert verdict["remediation"] == core.ANCHOR_VERDICT_REMEDIATION["anchor_value_mismatch"]
    assert core.verify_anchor({"p": True}, "p", 1)["result"] == "anchor_value_mismatch"
    assert core.verify_anchor({"p": "1"}, "p", 23.5)["resolved"] == "1"


@each_tree
@pytest.mark.parametrize(("expected", "kind"), [({"x": 1}, "object"), ([1], "array")])
def test_an_expected_value_no_scalar_can_equal_says_so(tree, expected, kind):
    core = fresh(tree, "_core_structured")
    verdict = core.verify_anchor({"p": "x"}, "p", expected)
    assert verdict["result"] == "anchor_value_mismatch"
    assert verdict["message"] == (
        f"Pointer /p resolves to 'x', but the anchor's expected value is a JSON {kind}, which no scalar field can equal."
    )


@each_tree
def test_the_engine_resolution_and_the_core_verdict_agree_on_every_outcome(tree, tmp_path):
    stem = fresh(tree, "_structured_view")
    document = {"a": {"b": "x"}, "n": 2.5, "arr": [1]}
    for pointer, expected in [("a/b", "X"), ("a/b", "y"), ("n", "2.50"), ("arr", "1"), ("a/zz", "x"), ("", "x"), ("n", [])]:
        verdict = stem._core_structured.verify_anchor(document, pointer, expected)
        resolution = stem.resolve_anchor({}, tmp_path / "unused.json", pointer, expected, loaded=stem.SidecarLoad(True, document=document))
        assert (resolution.ok, resolution.result, resolution.detail, resolution.pointer, resolution.resolved) == (
            verdict["result"] == "verified",
            None if verdict["result"] == "verified" else verdict["result"],
            verdict["message"],
            verdict["pointer"],
            verdict["resolved"],
        )


@each_tree
def test_the_two_trees_ship_the_same_core_scripts(tree):
    for stem in ("_core_quotes", "_core_structured"):
        assert (REPO_ROOT / tree / f"{stem}.py").read_bytes() == (REPO_ROOT / TREES[0] / f"{stem}.py").read_bytes()


def test_many_marks_behind_a_letter_leave_the_normal_form_as_it_is():
    """The marks are put in order before the normalizer of the language sees them; its result stays the same."""
    core = fresh(TREES[0], "_core_quotes")
    choose = random.Random(17)  # noqa: S311
    letters = "aeoÅE é각가\u1100\u1161\u11a8ｶ\u0915\u0f40\u00a8—…ﬁ-"
    marks = "\u0301\u0323\u0316\u0344\u0340\u0345\u034f\u0903\u093c\u0f71\u0f73\u0f74\u0f75\u0f80\u0f81\u3099\u309a\uff9e\uff9f\u20d2"
    for _ in range(3000):
        text = "".join(
            choose.choice(letters) + "".join(choose.choice(marks) for _ in range(choose.choice([0, 3, 30, 31, 32, 80])))
            for _ in range(choose.randrange(1, 5))
        )
        assert core._nfkc(text) == unicodedata.normalize("NFKC", text), ascii(text)


@pytest.mark.parametrize("marks", ["\u0301\u0323", "\u0f81", "\uff9e\u0301"])
def test_very_many_marks_behind_a_letter_take_linear_time(marks):
    core = fresh(TREES[0], "_core_quotes")
    text = "a" + marks * 300_000
    started = time.process_time()
    assert core.quote_match(text, "b")["match_type"] is None
    # In quadratic time this takes minutes.
    assert time.process_time() - started < 20
