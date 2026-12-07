"""``evidence_wiki.verification``: workspace-free building blocks over the packaged scripts."""

from __future__ import annotations

import collections
import datetime
import json
import pickle
import subprocess
import sys
import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

import evidence_wiki  # noqa: E402
from evidence_wiki import errors, verification  # noqa: E402
from evidence_wiki.host_context import HostContext  # noqa: E402

FUNCTIONS = ["anchor_value_matches", "quote_match", "resolve_location_hint", "resolve_pointer", "split_record"]


def test_the_module_is_reachable_from_the_package_and_exports_only_its_functions():
    assert evidence_wiki.verification is verification
    assert "verification" in evidence_wiki.__all__
    assert sorted(verification.__all__) == FUNCTIONS
    public = sorted(name for name in dir(verification) if not name.startswith("_"))
    assert public == sorted(verification.__all__)


def test_the_contract_declares_every_public_function_once():
    block = evidence_wiki.contract()["library_api"]
    declared = {f"verification.{name}" for name in FUNCTIONS}
    assert declared == {name for name in block["surface"] if name.startswith("verification.")}
    assert declared <= {row["operation"] for row in block["operations"]}


def test_quote_match_reports_the_kind_of_match_and_the_count():
    assert verification.quote_match("a b a", quote="a") == {"match_type": "exact", "occurrence_count": 2}
    assert verification.quote_match("Price  of Gold", quote="price of gold") == {
        "match_type": "normalized", "occurrence_count": 1}
    assert verification.quote_match("exten-\nded", quote="extended")["match_type"] == "normalized_dehyphenated"
    assert verification.quote_match("abc", quote="xyz") == {"match_type": None, "occurrence_count": 0}
    assert verification.quote_match("abc", quote="") == {"match_type": "exact", "occurrence_count": 4}


def test_quote_is_keyword_only():
    with pytest.raises(TypeError):
        verification.quote_match("a", "a")


def test_location_hint_is_keyword_only_and_required():
    with pytest.raises(TypeError):
        verification.resolve_location_hint({}, "x", None)
    with pytest.raises(TypeError):
        verification.resolve_location_hint({}, "x")


def test_resolve_location_hint_selects_title_page_and_section():
    text = "# Intro\nwords\n## Part\ninside\n# Next\nafter"
    selected, found = verification.resolve_location_hint({"title": "T"}, text, location_hint="Part")
    assert found == {"type": "section", "label": "Part", "status": "matched"} and "inside" in selected
    assert verification.resolve_location_hint({"title": "T"}, text, location_hint="title") == (
        "T", {"type": "title", "label": "normalized title", "status": "matched"})
    assert verification.resolve_location_hint({}, text, location_hint=None) == (
        text, {"type": None, "label": None, "status": "not_requested"})
    assert verification.resolve_location_hint({}, text, location_hint="Missing")[1]["status"] == "not_found"
    paged = "x\n<!-- page: 1 -->\na\n<!-- page: 2 -->\nb"
    assert verification.resolve_location_hint({}, paged, location_hint="page 2") == (
        "\nb", {"type": "page", "label": "page 2", "status": "matched"})
    assert verification.resolve_location_hint({}, paged, location_hint="p. 1")[0] == "\na\n"
    assert verification.resolve_location_hint({}, paged, location_hint="page 9") == (
        None, {"type": "page", "label": "page 9", "status": "not_found"})
    twice = "<!-- page: 1 -->\na\nPage 1\nb"
    assert verification.resolve_location_hint({}, twice, location_hint="page 1") == (
        None, {"type": "page", "label": "page 1", "status": "ambiguous"})


def test_a_title_hint_names_the_title_and_selects_the_frontmatter_title():
    text = "# Intro\nbody"
    for hint in ("title", "Normalized  Title", "DOCUMENT TITLE"):
        assert verification.resolve_location_hint({"title": "My Title"}, text, location_hint=hint) == (
            "My Title", {"type": "title", "label": "normalized title", "status": "matched"})
    # The hint is not the title's words, and a title that is not text is not found.
    assert verification.resolve_location_hint({"title": "My Title"}, text, location_hint="My Title") == (
        None, {"type": "section", "label": "My Title", "status": "not_found"})
    for title in ({}, {"title": "  "}, {"title": 5}):
        assert verification.resolve_location_hint(title, text, location_hint="title") == (
            None, {"type": "title", "label": "normalized title", "status": "not_found"})


def test_a_section_hint_matches_by_substring_in_both_directions():
    text = "# Counterpart\nzz\n# Other\nyy"
    for hint in ("part", "the Counterpart section"):
        assert verification.resolve_location_hint({}, text, location_hint=hint) == (
            "# Counterpart\nzz\n", {"type": "section", "label": "Counterpart", "status": "matched"})
    assert verification.resolve_location_hint({}, "# Part A\nx\n# Part B\ny", location_hint="part") == (
        None, {"type": "section", "label": "part", "status": "ambiguous"})
    for hint in (None, ""):
        assert verification.resolve_location_hint({}, text, location_hint=hint) == (
            text, {"type": None, "label": None, "status": "not_requested"})


def test_a_heading_after_a_form_feed_is_not_found_in_a_split_body():
    frontmatter, body, error = verification.split_record("---\na: 1\n---\nintro\n\x0c## Part\ninside\n")
    assert error is None
    assert verification.resolve_location_hint(frontmatter, body, location_hint="Part")[1]["status"] == "not_found"


def test_pointers_resolve_to_a_plain_dict_and_the_leading_slash_is_optional():
    document = {"items": [{"price": "23.99"}], "flag": None}
    reached = verification.resolve_pointer(document, "/items/0/price")
    assert type(reached) is dict
    assert (reached["ok"], reached["value"], reached["pointer"]) == (True, "23.99", "/items/0/price")
    assert verification.resolve_pointer(document, "items/0/price")["value"] == "23.99"
    assert verification.resolve_pointer(document, "/flag")["ok"] is True
    missing = verification.resolve_pointer(document, "/items/3")
    assert missing["ok"] is False and missing["result"] and missing["detail"]


def test_the_value_is_the_object_in_the_document_not_a_copy():
    class Mapping(dict):
        def __init__(self, label):
            super().__init__(label=label)
            self.label = label

    document = {"a": [1, {"b": 2}], "counter": collections.Counter("aab"), "sub": Mapping("x")}
    assert verification.resolve_pointer(document, "/a")["value"] is document["a"]
    assert verification.resolve_pointer(document, "/a/1")["value"] is document["a"][1]
    counted = verification.resolve_pointer(document, "/counter")["value"]
    assert counted is document["counter"] and type(counted) is collections.Counter and counted["a"] == 2
    kept = verification.resolve_pointer(document, "/sub")["value"]
    assert kept is document["sub"] and type(kept) is Mapping and kept.label == "x"


def test_a_deeply_nested_or_self_referencing_document_resolves():
    deep = inner = []
    for _ in range(3000):
        child = []
        inner.append(child)
        inner = child
    document = {"a": deep}
    assert verification.resolve_pointer(document, "/a")["value"] is deep
    reached = verification.resolve_pointer(document, "/a" + "/0" * 2999)
    assert reached["ok"] is True and reached["value"] is not deep and reached["value"] == [[]]
    loop = {}
    loop["me"] = loop
    found = verification.resolve_pointer(loop, "/me/me")
    assert found["ok"] is True and found["value"] is loop


def test_scalars_compare_by_equality_and_a_non_scalar_is_just_false():
    assert verification.anchor_value_matches("It’s", expected="it's")
    assert verification.anchor_value_matches(23.99, expected="23.990")
    assert not verification.anchor_value_matches(23.99, expected="23.99 EUR")
    assert not verification.anchor_value_matches({"price": 1}, expected="1")
    assert not verification.anchor_value_matches("1", expected={"price": 1})
    with pytest.raises(TypeError):
        verification.anchor_value_matches("a", "a")


def test_scalar_comparison_follows_the_type_of_the_value():
    # Text folds as a normalised quote does; line-break hyphens are not joined.
    assert not verification.anchor_value_matches("exten-\nded", expected="extended")
    assert verification.quote_match("exten-\nded", quote="extended")["match_type"] == "normalized_dehyphenated"
    assert verification.anchor_value_matches(" A  b ", expected="a B")
    # A number compares as a decimal, a text value as text.
    assert verification.anchor_value_matches(23.99, expected="23.990")
    assert not verification.anchor_value_matches("23.990", expected=23.99)
    assert not verification.anchor_value_matches("1.0", expected=1)
    # Booleans and null by their JSON spelling, never as numbers.
    assert verification.anchor_value_matches(True, expected="TRUE") and verification.anchor_value_matches(None, expected="null")
    assert not verification.anchor_value_matches(True, expected=1) and not verification.anchor_value_matches(1, expected=True)


def test_split_record_returns_frontmatter_body_and_the_reason_for_a_refusal():
    assert verification.split_record("---\na: 1\n---\nbody") == ({"a": 1}, "body", None)
    assert verification.split_record("---\r\na: 1\r\n---\r\nx\r\ny") == ({"a": 1}, "x\ny", None)
    assert verification.split_record("no frontmatter") == (None, "no frontmatter", "missing YAML frontmatter")
    assert verification.split_record("---\na: 1\n")[2] == "unterminated YAML frontmatter"
    assert verification.split_record("---\n- a\n---\n")[2] == "frontmatter must be a mapping"
    assert verification.split_record("---\na: [\n---\n")[2].startswith("invalid YAML frontmatter: ")


def results():
    """One result of each function in each outcome, as a caller would meet them."""
    page = "x\n## Part\ninside\n"
    return [
        verification.quote_match("a b a", quote="a"), verification.quote_match("a", quote="z"),
        verification.resolve_location_hint({"title": "T"}, page, location_hint="Part"),
        verification.resolve_location_hint({"title": "T"}, page, location_hint="nope"),
        verification.resolve_location_hint({}, page, location_hint=None),
        verification.resolve_pointer({"a": [1, {"b": None}]}, "/a/1/b"), verification.resolve_pointer({"a": 1}, "/x"),
        verification.resolve_pointer({"a": 1}, "/a/b"),
        verification.anchor_value_matches("a", expected="a"), verification.anchor_value_matches([], expected="a"),
        verification.split_record("---\na: {b: [1, 2.5, x, true, null]}\n---\nbody"),
        verification.split_record("nothing"), verification.split_record("---\na: [\n---\n"),
    ]


def assert_plain(value):
    assert type(value).__module__ == "builtins", type(value)
    if type(value) in (list, tuple, set, frozenset):
        for item in value:
            assert_plain(item)
    elif type(value) is dict:
        for key, item in value.items():
            assert_plain(key)
            assert_plain(item)
    else:
        assert type(value) in (str, int, float, bool, type(None)), type(value)


def test_every_result_for_plain_inputs_is_built_from_plain_builtins_and_pickles():
    for value in results():
        assert_plain(value)
        assert pickle.loads(pickle.dumps(value)) == value  # noqa: S301 - our own bytes


def test_resolve_pointer_returns_a_value_that_cannot_be_pickled_as_it_is():
    function = lambda: None  # noqa: E731
    result = verification.resolve_pointer({"a": [function]}, "/a/0")
    assert result["ok"] is True and result["value"] is function


def test_split_record_frontmatter_is_what_yaml_safe_loading_produces():
    frontmatter, body, error = verification.split_record(textwrap.dedent("""\
        ---
        day: 2024-01-02
        moment: 2024-01-02 10:00:00
        blob: !!binary aGk=
        tags: !!set {a, b}
        ordered: !!omap [a: 1]
        1: one
        null: nothing
        2024-01-03: dated key
        ---
        text"""))
    assert error is None and body == "text"
    assert type(frontmatter["day"]) is datetime.date and frontmatter["day"] == datetime.date(2024, 1, 2)
    assert type(frontmatter["moment"]) is datetime.datetime
    assert frontmatter["blob"] == b"hi" and frontmatter["tags"] == {"a", "b"} and frontmatter["ordered"] == [("a", 1)]
    assert {1, None, datetime.date(2024, 1, 3)} <= set(frontmatter)
    with pytest.raises(TypeError):
        json.dumps(frontmatter["day"])


def test_split_record_aliases_share_objects_and_can_make_a_structure_that_contains_itself():
    frontmatter, _, error = verification.split_record("---\nfirst: &x [1]\nsecond: *x\nloop: &y [*y]\n---\n")
    assert error is None
    assert frontmatter["first"] is frontmatter["second"]
    assert frontmatter["loop"][0] is frontmatter["loop"]
    with pytest.raises(ValueError, match="Circular reference"):
        json.dumps(frontmatter)


def test_split_record_returns_an_error_for_a_value_the_yaml_loader_cannot_build():
    digits = sys.get_int_max_str_digits()
    texts = [
        "---\nretrieved: 2024-13-45\n---\nbody",
        "---\nretrieved: 2024-02-30\n---\nbody",
        "---\nretrieved: 2024-01-02 25:00:00\n---\nbody",
        "---\nretrieved: !!timestamp abc\n---\nbody",  # AttributeError in the loader
        "---\nflag: !!bool abc\n---\nbody",  # KeyError in the loader
        # The portable parser reads a tab in a comment; it follows nesting with the interpreter's own stack.
        "---\ndeep: " + "[" * 2_000 + "]" * 2_000 + " # \t\n---\nbody",
    ]
    if digits:
        texts += [f"---\nn: {'1' * (digits + 1)}\n---\nbody", f"---\nn: {'1_' * (digits + 1)}1\n---\nbody"]
    for text in texts:
        frontmatter, body, error = verification.split_record(text)
        assert frontmatter is None and body == "body"
        assert error.startswith("invalid YAML frontmatter: ") and len(error) > len("invalid YAML frontmatter: ")
    assert verification.split_record("---\nretrieved: 2024-12-31\n---\nbody")[2] is None


def test_split_record_cuts_the_loaders_wording_in_its_error_to_a_fixed_length():
    error = verification.split_record("---\nflag: !!bool " + "x" * 1_000_000 + "\n---\nbody")[2]
    assert error.startswith("invalid YAML frontmatter: ") and error.endswith("...")
    assert len(error) == len("invalid YAML frontmatter: ") + 500 + len("...")
    short = verification.split_record("---\nflag: !!bool abc\n---\nbody")[2]
    assert short == "invalid YAML frontmatter: 'abc'"


def test_split_record_lets_a_programming_error_in_the_load_path_propagate(monkeypatch):
    def fail(_text):
        raise NameError("not_defined")

    real = verification._load_packaged_script

    def load(root, stem):
        module = real(root, stem)
        monkeypatch.setattr(module, "safe_load", fail)
        return module

    monkeypatch.setattr(verification, "_load_packaged_script", load)
    with pytest.raises(NameError):
        verification.split_record("---\na: 1\n---\nbody")


class Refusal(Exception):
    error_code = "TOOLING_MISSING"

    def to_envelope(self):
        return {"error_code": self.error_code, "message": "gone", "recoverable": False}


@pytest.mark.parametrize("raised", [Refusal(), SystemExit("Missing config: x")])
def test_a_script_refusal_or_exit_becomes_a_typed_error(monkeypatch, raised):
    def fail(*_args):
        raise raised

    monkeypatch.setattr(verification, "_load_packaged_script", lambda root, stem: SimpleNamespace(quote_match=fail))
    with pytest.raises(errors.EvidenceWikiError) as caught:
        verification.quote_match("a", quote="a")
    assert caught.value.error_code


CALLS = {
    "verification.quote_match": lambda: verification.quote_match("a", quote="a"),
    "verification.resolve_location_hint": lambda: verification.resolve_location_hint({}, "x", location_hint=None),
    "verification.resolve_pointer": lambda: verification.resolve_pointer({}, ""),
    "verification.anchor_value_matches": lambda: verification.anchor_value_matches("a", expected="a"),
    "verification.split_record": lambda: verification.split_record("x"),
}


def test_every_function_has_a_call_here():
    assert sorted(name.removeprefix("verification.") for name in CALLS) == FUNCTIONS


@pytest.mark.parametrize("grant", sorted(CALLS))
def test_an_active_host_selection_needs_the_named_grant_and_no_path(tmp_path, grant):
    other = next(name for name in CALLS if name != grant)
    with HostContext([tmp_path], [other], "caller").activate(), pytest.raises(errors.EvidenceWikiError) as refused:
        CALLS[grant]()
    assert refused.value.details["reason"] == "host_operation_not_granted"
    with HostContext([tmp_path], [grant], "caller").activate():
        CALLS[grant]()


def test_no_pure_seam_reads_a_path():
    """The rootless seams take no path argument, so a host selection scopes none."""
    import inspect

    from evidence_wiki import host_context
    from evidence_wiki._script_host import load_packaged_script, shared_assets_root

    for stem, seam in host_context._PURE_SEAMS:
        parameters = inspect.signature(getattr(load_packaged_script(shared_assets_root(), stem), seam)).parameters
        assert not {"path", "root", "project_root", "normalized_root", "sidecar"} & set(parameters), (stem, seam)


def test_the_module_needs_no_workspace_and_loads_no_wiki_engine():
    program = textwrap.dedent(f"""
        import sys
        sys.path.insert(0, {str(REPO_ROOT / "src")!r})
        from evidence_wiki import verification
        assert verification.quote_match("a", quote="a")["occurrence_count"] == 1
        loaded = sorted(name for name in sys.modules if name.split(".")[0] in {{"llm_wiki_engine", "llm_wiki"}})
        assert not loaded, loaded
    """)
    done = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, cwd=REPO_ROOT.parent)
    assert done.returncode == 0, done.stderr
