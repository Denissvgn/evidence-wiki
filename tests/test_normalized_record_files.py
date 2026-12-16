"""The parts of the normalized-record contract that read files: the record itself, its structured-view sidecar, and where it lives.

``_normalized_contract.validate_document`` checks an already parsed record; ``validate_record`` reads one from disk and
hands it on, and two of the checks ``validate_document`` makes look at the file system: the structured-view check asks
whether the record's sidecar is beside it and reads it, and the manifest check resolves the record's path. The conformance
vectors cannot reach any of that: they hold their inputs as values, and a vector that touches a path outside its
arguments is refused when it is captured. So these are ordinary tests, which write records and sidecars under ``tmp_path``
and run on both script trees, the workspace template and the example workspace's copy.

Each outcome here is stated in the test (a violation code and what its message says), never read back from the code under
test, except the one equality that is the point of ``validate_record``: it gives what ``validate_document`` gives for the
same parsed record, and the parsing here is done with PyYAML and not with the module's own splitter.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys

import pytest
import yaml

from tests import _conformance as conformance

SOURCE_ID = "data:keepa-b0abc123"
SAFE_ID = "data--keepa-b0abc123"
RAW = "raw/data/keepa-b0abc123.json"
FINGERPRINT = "sha256:" + "a" * 64
OTHER_FINGERPRINT = "sha256:" + "b" * 64
SECTIONS = ("Citation Metadata", "Abstract", "Outline", "Extracted Text", "Figures and Tables", "Links", "Raw Source Paths", "Parse Warnings")
BODY = "\n# Title\n\n" + "".join(f"## {title}\n\nx\n\n" for title in SECTIONS)
MANIFEST = {SOURCE_ID: {"raw_paths": [RAW], "raw_fingerprint": FINGERPRINT}}
PAYLOAD = json.dumps({"rows": [{"asin": "B0ABC123", "price": "9.50"}]}).encode()
STRUCTURED = "NORMALIZED_CONTRACT_STRUCTURED_VIEW_INVALID"
MISMATCH = "NORMALIZED_CONTRACT_MANIFEST_MISMATCH"
MISSING = "NORMALIZED_CONTRACT_FRONTMATTER_MISSING"
CANNOT_CHMOD = pytest.mark.skipif(sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                                  reason="needs a file the user cannot read")


def digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def frontmatter(**changes):
    value = {"type": "normalized_source", "normalized_format": 1, "source_id": SOURCE_ID, "source_kind": "structured_data",
             "status": "content_extracted", "evidence_usable": True, "created": "2026-08-07", "updated": "2026-08-07",
             "raw_paths": [RAW], "raw_fingerprint": FINGERPRINT, "manifest_path": "sources/manifest.jsonl",
             "normalizer": {"name": "autoseller-normalize", "version": "1.4.0"}, "parse_warnings": []}
    for key, new in changes.items():
        if new is None:
            value.pop(key, None)
        else:
            value[key] = new
    return value


def record_text(front, body=BODY):
    return "---\n" + yaml.safe_dump(front, sort_keys=False) + "---\n" + body


def split(text):
    """The frontmatter and body of a record, parsed here: PyYAML and the first closing line, as the contract documents."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    closing = next(index for index in range(1, len(lines)) if lines[index].strip() == "---")
    return (yaml.safe_load("\n".join(lines[1:closing])) or {}), "\n".join(lines[closing + 1:])


@pytest.fixture(params=conformance.TARGETS, ids=lambda target: target.name)
def contract(request, monkeypatch):
    # With no usage configuration the usage validator asks the environment, which this test does not control.
    monkeypatch.delenv("EVIDENCE_WIKI_STATE_DIR", raising=False)
    return request.param.fresh("_normalized_contract")


class Workspace:
    """A normalized directory under ``tmp_path`` with the record for ``SOURCE_ID`` and, optionally, its sidecar."""

    def __init__(self, contract, tmp_path):
        self.contract = contract
        self.root = tmp_path / "sources" / "normalized"
        self.root.mkdir(parents=True)
        self.record = self.root / f"{SAFE_ID}.md"
        self.sidecar = self.root / f"{SAFE_ID}.structured.json"

    def write(self, front=None, body=BODY, *, text=None):
        self.record.write_text(record_text(frontmatter() if front is None else front, body) if text is None else text,
                               encoding="utf-8")
        return self.record

    def declare(self, data=PAYLOAD, *, content_hash=None, path=None):
        return {"structured_view": {"path": path or f"sources/normalized/{SAFE_ID}.structured.json",
                                    "content_hash": content_hash or digest(data)}}

    def options(self, **overrides):
        return {"manifest_by_id": MANIFEST, "normalized_root": self.root, "config": {}, **overrides}

    def check(self, path=None, **overrides):
        return self.contract.validate_record(path or self.record, **self.options(**overrides))

    def only(self, code, **overrides):
        return [violation for violation in self.check(**overrides) if violation.code == code]

    def codes(self):
        return [violation.code for violation in self.check()]


@pytest.fixture
def workspace(contract, tmp_path):
    return Workspace(contract, tmp_path)


# --------------------------------------------------------------------------- validate_record reads a file and hands it on

DOCUMENTS = {
    "a record that passes": (frontmatter(), BODY),
    "a section missing": (frontmatter(), BODY.replace("## Links\n\nx\n\n", "")),
    "a format version the contract does not accept": (frontmatter(normalized_format=99), BODY),
    "a parse warning the body does not list": (frontmatter(parse_warnings=["lost a table"]), BODY),
    "a source id that is not in the manifest": (frontmatter(source_id="data:other"), BODY),
    "a raw fingerprint the manifest does not have": (frontmatter(raw_fingerprint=OTHER_FINGERPRINT), BODY),
    "a usage claim": (frontmatter(retrieval_eligible=False), BODY),
}


@pytest.mark.parametrize("name", DOCUMENTS)
def test_a_record_read_from_disk_is_checked_as_the_parsed_record_is(workspace, name):
    front, body = DOCUMENTS[name]
    path = workspace.write(front, body)
    parsed_front, parsed_body = split(path.read_text(encoding="utf-8"))
    expected = workspace.contract.validate_document(path, parsed_front, parsed_body, **workspace.options())
    assert workspace.check() == expected
    assert (name == "a record that passes") == (not expected)


@pytest.mark.parametrize("newline", ["\r\n", "\r"])
def test_a_record_written_with_other_line_ends_is_read_as_the_same_record(workspace, newline):
    """End to end: the bytes on disk have the line ends, and what the script reads from them is what it reads from line feeds."""
    text = record_text(frontmatter(parse_warnings=["lost a table"]), BODY.replace("## Parse Warnings\n\nx\n", "## Parse Warnings\n\n- lost a table\n"))
    workspace.record.write_bytes(text.replace("\n", newline).encode("utf-8"))
    assert newline.encode() in workspace.record.read_bytes() and (newline == "\r" or b"\r\n" in workspace.record.read_bytes())
    found = workspace.check()
    workspace.record.write_bytes(text.encode("utf-8"))
    assert found == workspace.check() == []


def test_the_script_itself_reads_line_ends_of_every_kind_as_line_feeds(workspace):
    split = workspace.contract.split_record
    front, body, error = split("---\r\ntype: normalized_source\r\nsource_id: a\r\n---\r\nline one\rline two\r\n")
    assert (front, body, error) == ({"type": "normalized_source", "source_id": "a"}, "line one\nline two\n", None)
    assert split("---\rtype: x\r---\rbody\r")[:2] == ({"type": "x"}, "body\n")


def test_the_project_root_and_the_configuration_given_to_validate_record_reach_the_validators(workspace, tmp_path):
    workspace.write(frontmatter(qualified_context={"profile": "qualified_context_packet/v1"}))
    codes = lambda **kwargs: [(item.code, item.message) for item in workspace.check(**kwargs)]  # noqa: E731
    without_root = codes()
    assert without_root == [("NORMALIZED_CONTRACT_QUALIFIED_PACKET_INVALID", "packet_original_context_required")]
    # A configuration that selects usage adds the usage validator's refusal: it reached it.
    configured = codes(config={"evidence_usage": {}})
    assert configured == [*without_root, ("NORMALIZED_CONTRACT_USAGE_EVIDENCE_INVALID", "usage_original_context_required")]
    # A project root makes the packet validator look for the delivery instead of asking for the root.
    rooted = codes(project_root=tmp_path)
    assert rooted != without_root and rooted[0][1] != "packet_original_context_required"
    assert codes(project_root=None, config=None) == without_root


def test_a_record_that_is_not_there_cannot_be_read(workspace):
    found = workspace.check()
    assert [(item.code, item.field) for item in found] == [(MISSING, "file")]
    assert found[0].message.startswith("Normalized record cannot be read: ")
    assert found[0].actual == workspace.record.as_posix()


def test_a_record_that_is_a_directory_cannot_be_read(workspace):
    workspace.record.mkdir()
    assert [(item.code, item.field) for item in workspace.check()] == [(MISSING, "file")]


def test_a_record_that_is_not_utf8_cannot_be_read(workspace):
    workspace.record.write_bytes(b"---\ntype: \xff\n---\n")
    found = workspace.check()
    assert [(item.code, item.field) for item in found] == [(MISSING, "file")]
    assert "utf-8" in found[0].message


@CANNOT_CHMOD
def test_a_record_that_may_not_be_read_cannot_be_read(workspace):
    workspace.write()
    workspace.record.chmod(0)
    try:
        assert [(item.code, item.field) for item in workspace.check()] == [(MISSING, "file")]
    finally:
        workspace.record.chmod(0o600)


@pytest.mark.parametrize(("text", "reason"), [
    ("no frontmatter at all\n", "missing YAML frontmatter"),
    ("", "missing YAML frontmatter"),
    ("---\ntype: normalized_source\nno closing line\n", "unterminated YAML frontmatter"),
    ("---\ntype: [unclosed\n---\nbody\n", "invalid YAML frontmatter: "),
    ("---\n- a\n- b\n---\nbody\n", "frontmatter must be a mapping"),
    ("---\n5\n---\nbody\n", "frontmatter must be a mapping"),
])
def test_a_record_without_usable_frontmatter_is_refused_with_the_reason(workspace, text, reason):
    workspace.write(text=text)
    found = workspace.check()
    assert [(item.code, item.field) for item in found] == [(MISSING, "frontmatter")]
    assert found[0].message.startswith("Normalized record has no usable YAML frontmatter: " + reason)
    assert found[0].actual.startswith(reason)


def _over_long_integer():
    digits = sys.get_int_max_str_digits()
    return pytest.param("n: " + "1" * (digits + 1), id="integer-past-the-digit-limit",
                        marks=pytest.mark.skipif(not digits, reason="the interpreter does not limit integer text"))


@pytest.mark.parametrize("line", [
    pytest.param("retrieved: 2024-13-45", id="impossible-month"),
    pytest.param("retrieved: 2024-02-30", id="impossible-day"),
    pytest.param("retrieved: 2024-01-02 25:00:00", id="impossible-hour"),
    pytest.param("retrieved: 2024-01-02T10:00:00+99:00", id="impossible-offset"),
    pytest.param("retrieved: !!timestamp abc", id="timestamp-tag-on-text"),
    pytest.param("flag: !!bool abc", id="bool-tag-on-text"),
    _over_long_integer(),
    pytest.param("deep: " + "[" * 2_000 + "]" * 2_000 + " # \t", id="nesting-past-the-recursion-limit"),
])
def test_a_frontmatter_value_the_yaml_loader_cannot_build_is_a_violation_not_an_exception(workspace, line):
    """PyYAML raises a ValueError, RecursionError, AttributeError or KeyError for these, and one such record must not stop a verify run."""
    workspace.write(text=f"---\ntype: normalized_source\n{line}\n---\n" + BODY)
    found = workspace.check()
    assert [(item.code, item.field) for item in found] == [(MISSING, "frontmatter")]
    assert found[0].message.startswith("Normalized record has no usable YAML frontmatter: invalid YAML frontmatter: ")
    assert found[0].actual.startswith("invalid YAML frontmatter: ")
    front, body, error = workspace.contract.split_record(workspace.record.read_text(encoding="utf-8"))
    assert front is None and error.startswith("invalid YAML frontmatter: ") and body == BODY


@pytest.mark.parametrize("signal", [MemoryError, KeyboardInterrupt, NameError])
def test_an_error_that_is_not_the_loaders_to_make_is_not_reported_as_a_record_fault(workspace, monkeypatch, signal):
    """A process signal, or a mistake in the code on the load path, must stay visible and not become an invalid record."""
    def fail(_text):
        raise signal()

    # The splitter runs in the core stem; patch the globals it reads, wherever it is defined.
    monkeypatch.setitem(workspace.contract.split_record.__globals__, "safe_load", fail)
    with pytest.raises(signal):
        workspace.contract.split_record("---\na: 1\n---\nbody")


def test_the_loaders_wording_in_the_error_is_cut_to_a_fixed_length(workspace):
    """``!!bool`` followed by a megabyte makes the loader's KeyError quote all of it; the record's violation does not."""
    workspace.write(text="---\ntype: normalized_source\nflag: !!bool " + "x" * 1_000_000 + "\n---\n" + BODY)
    _front, _body, error = workspace.contract.split_record(workspace.record.read_text(encoding="utf-8"))
    assert error.startswith("invalid YAML frontmatter: ") and error.endswith("...")
    assert len(error) == len("invalid YAML frontmatter: ") + 500 + len("...")
    found = workspace.check()
    assert [(item.code, item.field) for item in found] == [(MISSING, "frontmatter")]
    assert len(found[0].message) < 600 and len(found[0].actual) < 600


def test_empty_frontmatter_is_an_empty_mapping_that_fails_the_field_checks(workspace):
    workspace.write(text="---\n---\n" + BODY)
    front, body = split(workspace.record.read_text(encoding="utf-8"))
    assert front == {}
    assert workspace.check() == workspace.contract.validate_document(workspace.record, front, body, **workspace.options())
    assert "NORMALIZED_CONTRACT_FRONTMATTER_INVALID" in workspace.codes()


# --------------------------------------------------------------------------- the structured-view sidecar, in both directions

def test_a_record_with_no_sidecar_and_no_declaration_passes_untouched(workspace):
    workspace.write()
    assert workspace.check() == []


def test_a_sidecar_that_the_record_does_not_declare_is_a_breach(workspace):
    workspace.write()
    workspace.sidecar.write_bytes(PAYLOAD)
    found = workspace.only(STRUCTURED)
    assert [(item.field, item.actual) for item in found] == [("structured_view", workspace.sidecar.name)]
    assert found[0].message == "A structured-view sidecar sits beside this record but the record does not declare it."


def test_a_neighbours_sidecar_is_not_this_records(workspace):
    workspace.write()
    (workspace.root / "data--other.structured.json").write_bytes(PAYLOAD)
    assert workspace.check() == []


def test_a_declared_sidecar_that_is_not_there_is_a_breach(workspace):
    workspace.write(frontmatter(**workspace.declare()))
    found = workspace.only(STRUCTURED)
    assert [(item.field, item.actual) for item in found] == [("structured_view.path", "no file at that location")]
    assert found[0].message == "Record declares a structured-view sidecar that is not there."


def test_a_declared_sidecar_that_is_a_directory_is_not_there(workspace):
    workspace.write(frontmatter(**workspace.declare()))
    workspace.sidecar.mkdir()
    assert [item.actual for item in workspace.only(STRUCTURED)] == ["no file at that location"]


def test_a_sidecar_that_does_not_hash_to_its_declared_digest_is_a_breach_reported_alone(workspace):
    workspace.write(frontmatter(**workspace.declare()))
    workspace.sidecar.write_bytes(PAYLOAD + b" ")
    found = workspace.only(STRUCTURED)
    assert [(item.field, item.expected, item.actual) for item in found] == [
        ("structured_view.content_hash", digest(PAYLOAD), digest(PAYLOAD + b" "))]
    assert found[0].message == "Structured-view sidecar does not hash to the digest the record binds it by."


def test_a_declared_digest_is_compared_without_its_padding(workspace):
    workspace.write(frontmatter(**workspace.declare(content_hash=f"  {digest(PAYLOAD)}  ")))
    workspace.sidecar.write_bytes(PAYLOAD)
    assert workspace.check() == []


def test_a_sidecar_that_matches_its_digest_is_accepted(workspace):
    workspace.write(frontmatter(**workspace.declare()))
    workspace.sidecar.write_bytes(PAYLOAD)
    assert workspace.check() == []


@pytest.mark.parametrize("data", [b"{", b"\xff\xfe{}", b""])
def test_a_sidecar_that_is_not_json_is_a_breach_once_its_digest_holds(workspace, data):
    workspace.write(frontmatter(**workspace.declare(data)))
    workspace.sidecar.write_bytes(data)
    found = workspace.only(STRUCTURED)
    assert [(item.field, item.expected) for item in found] == [("structured_view.path", "one UTF-8 JSON object")]
    assert found[0].message.startswith("Structured-view sidecar is not readable JSON: ")


@pytest.mark.parametrize(("data", "what"), [
    (b"[]", "A structured view must be a single JSON object."),
    (b"5", "A structured view must be a single JSON object."),
    (b"null", "A structured view must be a single JSON object."),
    (b'"text"', "A structured view must be a single JSON object."),
    (b'{"a": NaN}', "The structured view is not JSON-serializable: "),
    (b'{"a": Infinity}', "The structured view is not JSON-serializable: "),
    (b'{"a":' * 64 + b"1" + b"}" * 64, None),
    (b'{"a":' * 65 + b"1" + b"}" * 65, "The structured view nests deeper than 64 levels."),
])
def test_a_sidecar_that_holds_no_valid_payload_is_refused_by_the_payload_check(workspace, data, what):
    workspace.write(frontmatter(**workspace.declare(data)))
    workspace.sidecar.write_bytes(data)
    found = workspace.only(STRUCTURED)
    if what is None:
        assert found == []
    else:
        assert [item.field for item in found] == ["structured_view"]
        assert found[0].message.startswith(what)


def test_a_declaration_that_names_another_records_sidecar_is_refused_before_any_file_is_read(workspace):
    workspace.write(frontmatter(**workspace.declare(path="sources/normalized/data--other.structured.json")))
    (workspace.root / "data--other.structured.json").write_bytes(PAYLOAD)
    found = workspace.only(STRUCTURED)
    assert [item.field for item in found] == ["structured_view.path"]
    assert "names a different record's sidecar" in found[0].message


@pytest.mark.parametrize("path", ["../normalized/{id}.structured.json", "/sources/normalized/{id}.structured.json",
                                  "elsewhere/{id}.structured.json"])
def test_a_declaration_that_does_not_point_into_this_records_directory_is_refused(workspace, path):
    workspace.write(frontmatter(**workspace.declare(path=path.format(id=SAFE_ID))))
    workspace.sidecar.write_bytes(PAYLOAD)
    assert [item.field for item in workspace.only(STRUCTURED)] == ["structured_view.path"]


@pytest.mark.parametrize("path", [f"sources\\normalized\\{SAFE_ID}.structured.json", f"{SAFE_ID}.structured.json",
                                  f"./sources/normalized/{SAFE_ID}.structured.json"])
def test_a_declaration_is_this_records_sidecar_with_backslashes_a_leading_dot_or_as_a_bare_name(workspace, path):
    # ``PurePosixPath`` drops a leading "./" before the dot-segment check sees it, so it names the same file.
    workspace.write(frontmatter(**workspace.declare(path=path)))
    workspace.sidecar.write_bytes(PAYLOAD)
    assert workspace.only(STRUCTURED) == []


def test_a_declaration_with_an_unusable_block_is_refused_without_reading_the_file(workspace):
    workspace.write(frontmatter(structured_view={"path": f"sources/normalized/{SAFE_ID}.structured.json", "content_hash": "sha256:short"}))
    workspace.sidecar.write_bytes(PAYLOAD)
    assert [item.field for item in workspace.only(STRUCTURED)] == ["structured_view.content_hash"]


@CANNOT_CHMOD
def test_a_sidecar_that_may_not_be_read_is_a_breach_naming_the_read(workspace):
    workspace.write(frontmatter(**workspace.declare()))
    workspace.sidecar.write_bytes(PAYLOAD)
    workspace.sidecar.chmod(0)
    try:
        found = workspace.only(STRUCTURED)
    finally:
        workspace.sidecar.chmod(0o600)
    assert [item.field for item in found] == ["structured_view.path"]
    assert found[0].message.startswith("Structured-view sidecar cannot be read: ")


def test_a_record_without_a_usable_source_id_has_no_sidecar_to_look_for(workspace):
    workspace.write(frontmatter(source_id="  "))
    (workspace.root / ".structured.json").write_bytes(PAYLOAD)
    assert workspace.only(STRUCTURED) == []


def test_the_sidecar_check_gives_the_same_whether_the_record_is_read_or_handed_in(workspace):
    workspace.write(frontmatter(**workspace.declare()))
    workspace.sidecar.write_bytes(PAYLOAD + b" ")
    front, body = split(workspace.record.read_text(encoding="utf-8"))
    assert workspace.check() == workspace.contract.validate_document(workspace.record, front, body, **workspace.options())
    assert workspace.only(STRUCTURED)


# --------------------------------------------------------------------------- the record agrees with the manifest

def test_a_record_that_agrees_with_the_manifest_has_no_mismatch(workspace):
    workspace.write()
    assert workspace.only(MISMATCH) == []


def test_a_record_that_does_not_live_where_its_source_id_resolves_is_a_mismatch(workspace):
    workspace.write()
    moved = workspace.root / "elsewhere.md"
    moved.write_bytes(workspace.record.read_bytes())
    found = [item for item in workspace.check(moved) if item.code == MISMATCH]
    assert [(item.field, item.expected, item.actual) for item in found] == [("source_id", workspace.record.as_posix(), moved.as_posix())]


def test_a_record_reached_through_a_link_is_where_it_should_be(workspace, tmp_path):
    workspace.write()
    link = tmp_path / "link"
    try:
        link.symlink_to(workspace.root, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this file system has no symbolic links")
    assert [item for item in workspace.check(link / workspace.record.name) if item.code == MISMATCH] == []


def test_a_source_id_the_manifest_does_not_have_is_a_mismatch_unless_it_is_manual(workspace):
    workspace.write(frontmatter(source_id="data:unknown"))
    found = workspace.only(MISMATCH)
    # The record is not where this id resolves either, which is reported first.
    assert [item.field for item in found] == ["source_id", "source_id"]
    assert found[1].message == "Record cites a source id that is not in the manifest: data:unknown."
    manual = workspace.root / "manual--note.md"
    manual.write_text(record_text(frontmatter(source_id="manual:note")), encoding="utf-8")
    assert [item for item in workspace.check(manual) if item.code == MISMATCH] == []


def test_a_record_may_list_more_raw_paths_than_the_manifest_but_not_fewer(workspace):
    workspace.write(frontmatter(raw_paths=[RAW, "raw/data/extra.json"]))
    assert workspace.only(MISMATCH) == []
    workspace.write(frontmatter(raw_paths=["raw/data/other.json"]))
    found = workspace.only(MISMATCH)
    assert [(item.field, item.expected, item.actual) for item in found] == [("raw_paths", RAW, "raw/data/other.json")]
    assert found[0].message == f"Record omits raw path(s) the manifest records for this source: {RAW}."


def test_a_manifest_entry_without_raw_paths_asks_nothing_of_the_record(workspace):
    workspace.write(frontmatter(raw_paths=["anything.json"]))
    assert workspace.only(MISMATCH, manifest_by_id={SOURCE_ID: {"raw_fingerprint": FINGERPRINT}}) == []


def test_a_raw_fingerprint_that_differs_from_the_manifests_is_a_mismatch(workspace):
    workspace.write(frontmatter(raw_fingerprint=OTHER_FINGERPRINT))
    found = workspace.only(MISMATCH)
    assert [(item.field, item.expected, item.actual) for item in found] == [("raw_fingerprint", FINGERPRINT, OTHER_FINGERPRINT)]
    assert found[0].message == "Record was normalized from different raw bytes than the manifest now records."


@pytest.mark.parametrize(("front", "entry"), [
    ({"raw_fingerprint": None}, {"raw_fingerprint": FINGERPRINT}),
    ({}, {"raw_paths": [RAW]}),
    ({"raw_fingerprint": 5}, {"raw_fingerprint": FINGERPRINT}),
])
def test_a_fingerprint_that_only_one_side_has_is_no_disagreement(workspace, front, entry):
    workspace.write(frontmatter(**front))
    assert workspace.only(MISMATCH, manifest_by_id={SOURCE_ID: {"raw_paths": [RAW], **entry}}) == []


def test_every_check_runs_on_a_record_that_breaks_several_rules(workspace):
    workspace.write(frontmatter(**workspace.declare(), raw_fingerprint=OTHER_FINGERPRINT, normalized_format=99),
                    BODY.replace("## Links\n\nx\n\n", ""))
    workspace.sidecar.write_bytes(PAYLOAD + b" ")
    codes = workspace.codes()
    assert [code for code in codes if code in {STRUCTURED, MISMATCH}] == [STRUCTURED, MISMATCH]
    assert "NORMALIZED_CONTRACT_FORMAT_VERSION_UNSUPPORTED" in codes
    assert "NORMALIZED_CONTRACT_SECTIONS_INVALID" in codes
    assert codes.index(STRUCTURED) < codes.index(MISMATCH)


def test_the_two_script_trees_agree_on_every_file_outcome(tmp_path, monkeypatch):
    monkeypatch.delenv("EVIDENCE_WIKI_STATE_DIR", raising=False)
    results = []
    for target in conformance.TARGETS:
        workspace = Workspace(target.fresh("_normalized_contract"), tmp_path / target.name)
        workspace.write(frontmatter(**workspace.declare(), raw_fingerprint=OTHER_FINGERPRINT))
        workspace.sidecar.write_bytes(PAYLOAD + b" ")
        prefix = str(tmp_path / target.name)
        results.append([{key: value.replace(prefix, "") if isinstance(value, str) else value
                         for key, value in item.to_dict().items()} for item in workspace.check()])
    assert results[0] == results[1]
    assert len(results[0]) == 2
