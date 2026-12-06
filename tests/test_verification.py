"""``evidence_wiki.verification``: workspace-free building blocks over the packaged scripts."""

from __future__ import annotations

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


def test_resolve_location_hint_selects_title_page_and_section():
    text = "# Intro\nwords\n## Part\ninside\n# Next\nafter"
    selected, found = verification.resolve_location_hint({"title": "T"}, text, location_hint="Part")
    assert found == {"type": "section", "label": "Part", "status": "matched"} and "inside" in selected
    assert verification.resolve_location_hint({"title": "T"}, text, location_hint="title") == (
        "T", {"type": "title", "label": "normalized title", "status": "matched"})
    assert verification.resolve_location_hint({}, text, location_hint=None) == (
        text, {"type": None, "label": None, "status": "not_requested"})
    assert verification.resolve_location_hint({}, text, location_hint="Missing")[1]["status"] == "not_found"
    paged = "x <!-- page: 1 -->a<!-- page: 2 -->b"
    assert verification.resolve_location_hint({}, paged, location_hint="page 9")[1]["type"] in {"page", "section"}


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


def test_scalars_compare_by_equality_and_a_non_scalar_is_just_false():
    assert verification.anchor_value_matches("It’s", expected="it's")
    assert verification.anchor_value_matches(23.99, expected="23.990")
    assert not verification.anchor_value_matches(23.99, expected="23.99 EUR")
    assert not verification.anchor_value_matches({"price": 1}, expected="1")
    assert not verification.anchor_value_matches("1", expected={"price": 1})
    with pytest.raises(TypeError):
        verification.anchor_value_matches("a", "a")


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


def test_every_result_is_built_from_plain_builtins_and_pickles():
    for value in results():
        assert_plain(value)
        assert pickle.loads(pickle.dumps(value)) == value  # noqa: S301 - our own bytes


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
