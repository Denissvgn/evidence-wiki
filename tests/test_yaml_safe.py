"""Accelerated and portable YAML readers preserve frontmatter and usage refusals."""

import builtins

import pytest
import yaml

from tests._script_loader import load_script, load_script_uncached


@pytest.fixture(params=["accelerated", "portable"])
def reader(request, monkeypatch):
    if request.param == "accelerated":
        if not hasattr(yaml, "CSafeLoader"):
            pytest.skip("PyYAML was built without LibYAML")
        return load_script("accelerated_yaml_reader", "_yaml_safe.py")

    original_import = builtins.__import__

    def without_libyaml(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "yaml" and "CSafeLoader" in (fromlist or ()):
            raise ImportError("LibYAML is unavailable")
        return original_import(name, globals, locals, fromlist, level)

    with monkeypatch.context() as patch:
        patch.setattr(builtins, "__import__", without_libyaml)
        return load_script_uncached("portable_yaml_reader", "_yaml_safe.py")


@pytest.fixture
def consumers(reader, monkeypatch):
    modules = [load_script(f"yaml_consumer_{name}", f"{name}.py") for name in (
        "lint", "query_index", "workspace_status", "_usage_gate",
    )]
    for module in modules:
        monkeypatch.setattr(module, "safe_load", reader.safe_load)
    return modules


@pytest.mark.parametrize("block", [
    'source_id: "007"\ntitle: "café \\u263a"\nsource_ids: ["on", "null", "2026-08-09"]\n',
    "source_id: sample\ncreated: 2026-08-09\ncount: 007\nreviewed: yes\nmissing: null\n",
    "source_id: sample\ndefaults: &policy {export_eligible: false}\nmetadata: {<<: *policy}\n",
    "source_id: sample\nprovenance: {retrieval_eligible: false}\n",
    "source_id: sample\nmarket_profile: demo\nsummary: |\n  First line.\n  Second line.\n",
    "source_id: sample\ntitle: Ordinary --- title\nexport_eligible: false\n",
    'source_id: sample\ntitle: "--- quoted title"\nretrieval_eligible: false\n',
])
def test_frontmatter_values_and_usage_claims_match_portable_yaml(reader, consumers, tmp_path, block):
    lint, query, status, gate = consumers
    assert reader.safe_load(block) == yaml.safe_load(block)
    expected = yaml.safe_load(block.rstrip("\n"))
    text = f"---\n{block}---\nBody.\n"
    path = tmp_path / "sample.md"
    path.write_text(text, encoding="utf-8")
    assert lint.load_frontmatter(path) == (expected, None)
    assert query.split_frontmatter(text) == (expected, "Body.\n")
    assert status.load_frontmatter(path) == expected
    present = gate.claims([expected], ["retrieval", "export"])[2] or gate.requires_authority([expected])
    assert gate.bytes_have_claims("sources/normalized/sample.md", text.encode(), {}) is present


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_indented_yaml_delimiters_cannot_hide_usage_restrictions(consumers, newline):
    _lint, query, _status, gate = consumers
    text = "---\nsource_id: sample\nsummary: |\n  ---\n  Source summary.\nexport_eligible: false\n---\nBody.\n"
    text = text.replace("\n", newline)
    assert query.split_frontmatter(text)[0]["export_eligible"] is False
    assert gate.bytes_have_claims("sources/normalized/sample.md", text.encode(), {})


@pytest.mark.parametrize("block", [
    "export_eligible: !!python/object/apply:builtins.eval ['1 + 1']\n",
    "export_eligible: !!python/name:builtins.eval ''\n",
    "export_eligible: !unknown false\n",
    "export_eligible: [false\n",
    "export_eligible: *undefined\n",
])
def test_invalid_or_object_tagged_claims_cannot_enable_legacy_access(reader, consumers, tmp_path, block):
    lint, query, status, gate = consumers
    with pytest.raises(yaml.YAMLError):
        reader.safe_load(block)
    text = f"---\n{block}---\nBody.\n"
    path = tmp_path / "sample.md"
    path.write_text(text, encoding="utf-8")
    frontmatter, error = lint.load_frontmatter(path)
    assert frontmatter is None
    assert error.startswith("invalid YAML frontmatter:")
    assert query.split_frontmatter(text) == ({}, "Body.\n")
    assert status.load_frontmatter(path) == {}
    with pytest.raises(gate.UsageRefusal) as caught:
        gate.bytes_have_claims("sources/normalized/sample.md", text.encode(), {})
    assert caught.value.details["reason"] == "usage_declarations_unreadable"


def test_each_parse_observes_current_bytes_and_returns_independent_values(reader, consumers, tmp_path):
    lint, query, status, gate = consumers
    original = "---\nsource_ids: [sample]\n---\nBody.\n"
    path = tmp_path / "sample.md"
    path.write_text(original, encoding="utf-8")
    frontmatter, error = lint.load_frontmatter(path)
    assert error is None
    frontmatter["source_ids"].append("mutated")
    assert lint.load_frontmatter(path) == ({"source_ids": ["sample"]}, None)
    assert not gate.bytes_have_claims("sources/normalized/sample.md", path.read_bytes(), {})

    updated = "---\nsource_ids: [replacement]\nexport_eligible: false\n---\nBody.\n"
    path.write_text(updated, encoding="utf-8")
    expected = {"source_ids": ["replacement"], "export_eligible": False}
    assert lint.load_frontmatter(path) == (expected, None)
    assert query.split_frontmatter(updated)[0] == expected
    assert status.load_frontmatter(path) == expected
    assert gate.bytes_have_claims("sources/normalized/sample.md", path.read_bytes(), {})
    assert reader.safe_load(b"value: [original]") == {"value": ["original"]}


def nested_aliases(levels, merge=False):
    """``levels`` lines, each naming the line before it ten times: 10 ** levels values written out."""
    first = "a0: &a0 {x: 1}\n" if merge else "a0: &a0 [x, x, x, x, x, x, x, x, x, x]\n"
    opening = "\n  <<: [" if merge else " ["
    return first + "".join(
        f"a{level}: &a{level}{opening}{', '.join([f'*a{level - 1}'] * 10)}]\n" for level in range(1, levels)
    )


def mutually_nested(levels):
    nodes = "&n0 [x]"
    for level in range(1, levels):
        nodes = f"&n{level} [*n{level}, {nodes}, {', '.join([f'*n{level - 1}'] * 10)}]"
    return f"a: {nodes}\n"


GROWING = {
    "aliases": nested_aliases(8),
    "merges": nested_aliases(8, merge=True),
    "portable-parser": nested_aliases(8) + "tab: 1 # \t\n",
    "nodes-that-contain-themselves": mutually_nested(8),
    # Seen from the top these are small; a value printed from inside writes the rest out again.
    "values-inside-a-cycle": "&r\n" + "".join(f"k{i}: [{', '.join(['*r'] * 60)}]\n" for i in range(6)),
    # Merging a mapping that is still open copies what it has so far, again and again.
    "merge-into-itself": "a: &a {" + "<<: [*a, *a], " * 12 + "x: 1}\n",
    "children-merge-their-parent": "a: &a {" + ", ".join(f"c{i}: {{<<: *a}}" for i in range(8)) + "}\n",
    "merge-of-a-cycle": "d: &d {k: [*d]}\nc: {<<: *d}\n",
}


# Each of these is built in seconds at most without the limit, so that a missing limit fails and does not hang.
@pytest.mark.parametrize("text", GROWING.values(), ids=GROWING)
def test_aliases_that_multiply_are_refused_before_the_value_is_built(reader, text):
    with pytest.raises(reader._AliasGrowthError):
        reader._safe_load_bounded(text)


@pytest.mark.parametrize("load", ["safe_load", "safe_load_current"])
def test_readers_that_take_unreadable_text_for_empty_keep_what_a_growing_document_says(reader, load):
    # A refusal there would drop the restriction with the rest of the file.
    text = "evidence_usable: false\n" + GROWING["merge-of-a-cycle"]
    assert getattr(reader, load)(text)["evidence_usable"] is False


@pytest.mark.parametrize("value, added", [("x" * 99, 100), ("[" + ", ".join(["yyy"] * 20) + "]", 81), ("{" + "k" * 30 + ": " + "v" * 30 + "}", 63)])
def test_alias_growth_is_counted_to_the_limit_and_no_further(reader, monkeypatch, value, added):
    # Each use after the first adds one per value and one per character of text.
    monkeypatch.setattr(reader, "_ALIAS_GROWTH_LIMIT", 0)
    for uses in range(1, 200):
        text = f"a: &a {value}\nb: [{', '.join(['*a'] * uses)}]\n" + " " * 100
        if uses * added <= 10 * len(text):
            assert reader._safe_load_bounded(text) == yaml.safe_load(text)
        else:
            with pytest.raises(yaml.YAMLError, match=f"aliases add more than {10 * len(text)} values and characters"):
                reader._safe_load_bounded(text)


def test_the_limit_grows_with_the_document(reader):
    # Forty thousand small entries that each use one shared value are ordinary, if large.
    text = "a: &a {name: shared, terms: [one, two, three]}\n" + "".join(f"k{i}: {{n: {i}, use: *a}}\n" for i in range(5_000))
    assert len(reader._safe_load_bounded(text)) == 5_001


@pytest.mark.parametrize("text", [
    "a: &x [1]\nb: *x\nc: &y [*y, *x]\n",
    "&r\na: *r\nb: [*r, 1]\n",
    "a: &m {<<: {p: 1}, q: 2}\nb: {<<: [*m, *m], q: 3}\n",
    "glob: '*.md'\nrule: a * b\n",
    "* \n",
    "# only a comment *\n",
    "a: 1 # *\n---\nb: 2\n",
    "",
    "# *\n",
    "a: '*' # \t\n",
    "%YAML 1.1\n---\na: &x [1]\nb: *x\n",
    "a: [*x\n",
])
def test_loading_text_with_an_asterisk_gives_what_yaml_gives(reader, text):
    def outcome(load):
        try:
            return repr(load(text))
        except yaml.YAMLError as error:
            return type(error), str(error)
    assert outcome(reader._safe_load_bounded) == outcome(reader.safe_load_current)
    copies = reader._safe_load_bounded("a: &x [1]\nb: *x\n")
    assert copies["a"] is copies["b"]


def test_size_without_aliases_is_not_limited(reader):
    text = "values: [" + ", ".join(["'*'"] * 60_000) + "]\ntext: " + "x" * 200_000 + "\n"
    value = reader._safe_load_bounded(text)
    assert len(value["values"]) == 60_000 and len(value["text"]) == 200_000


@pytest.mark.parametrize("text", [
    "computation: {mode: declared, graphs: {}}\n",
    '"\\u0063omputation": {}\ncomputation: null\n',
    "computation: {mode: declared, mode: null}\n",
    "outside: &same [value]\ncopy: *same\ncomputation: {}\n",
    "computation: {first: &same [value], second: *same}\n",
    "computation: &cycle {nested: *cycle}\n",
    "computation: {<<: {mode: declared}}\n",
    "computation: {[key]: value}\n",
    "%YAML 1.3\n---\ncomputation: {}\n",
    'computation: {label: "literal\ttab"}\n',
    "computation: [\n",
    "computation: *undefined\n",
])
def test_computation_node_inspection_preserves_portable_refusals(reader, monkeypatch, text):
    contract = load_script("yaml_computation_contract", "_computation_contract.py")
    def outcome():
        try:
            contract.validate_yaml(text)
        except contract.ComputationInvalid as error:
            return str(error)
        return "accepted"
    monkeypatch.setattr(contract, "compose_current", lambda value: yaml.compose(value, Loader=yaml.SafeLoader))
    expected = outcome()
    monkeypatch.setattr(contract, "compose_current", reader.compose_current)
    assert outcome() == expected


@pytest.mark.parametrize("text", [
    "base: &b {v: 1}\ncomputation: *b\n",
    "base: &b {v: 1}\ncomputation: {x: *b}\n",
    "base: &b text\ncomputation: {x: [1, *b]}\n",
    "base: [{deep: &b {v: 1}}]\nother: *b\ncomputation: {x: *b}\n",
    "&b base: 1\ncomputation: {x: *b}\n",
    "&b base: 1\ncomputation: {*b : 1}\n",
    "? [&b key]\n: 1\ncomputation: {x: *b}\n",
    "computation: {x: &b 1, y: *b}\n",
    "computation: {&b x: 1, y: *b}\n",
    "outer: {base: &b {v: 1}, computation: {x: *b}}\n",
    "# \t\nbase: &b {v: 1}\ncomputation: {x: *b}\n",
])
def test_an_alias_inside_computation_data_refuses_wherever_its_anchor_stands(text):
    contract = load_script("yaml_computation_contract", "_computation_contract.py")
    with pytest.raises(contract.ComputationInvalid, match="^computation_yaml_alias_forbidden$"):
        contract.validate_yaml(text)


@pytest.mark.parametrize("text", [
    "base: &b {v: 1}\nother: *b\nmore: {<<: *b}\ncomputation: {x: 1, y: 1}\n",
    "computation: &c {x: &b 1}\ncopy: *c\nother: [*b, *b]\n",
    "computation: {x: &b 1}\n*b : 2\n",
    "loop: &l {self: *l}\ncomputation: {x: 1}\n",
])
def test_aliases_outside_computation_data_are_accepted(text):
    contract = load_script("yaml_computation_contract", "_computation_contract.py")
    contract.validate_yaml(text)


@pytest.mark.parametrize("text", [
    "<<: {computation: {a: 1}}\ncomputation: {a: 2}\n",
    "computation: {a: 2}\n<<: {computation: {a: 1}}\n",
    "<<: {computation: 1}\n<<: {computation: 2}\n",
    "<<: [{computation: 1}, {computation: 2}]\n",
    "<<: {<<: [{b: 1}, {computation: 1}]}\ncomputation: 2\n",
    "!!merge m: {computation: 1}\ncomputation: 2\n",
    "base: &b {computation: 1}\n<<: *b\ncomputation: 2\n",
    "a: [{<<: {computation: 1}, computation: 2}]\n",
])
def test_a_second_computation_block_from_a_merge_key_is_a_duplicate(text):
    contract = load_script("yaml_computation_contract", "_computation_contract.py")
    with pytest.raises(contract.ComputationInvalid, match="^computation_yaml_duplicate_key$"):
        contract.validate_yaml(text)


@pytest.mark.parametrize("text", [
    "computation: {a: 1}\n? !!str {=: computation}\n: {a: 2}\n",
    "? !!str {=: computation}\n: {a: &x [1], b: *x}\n",
    "computation: 1\n? !!value {=: computation}\n: 2\n",
    "a: [{? !!str {=: computation} : 1}]\n",
])
def test_a_mapping_that_the_loader_reads_as_a_text_key_is_refused(text):
    contract = load_script("yaml_computation_contract", "_computation_contract.py")
    with pytest.raises(contract.ComputationInvalid, match="^computation_yaml_key_invalid$"):
        contract.validate_yaml(text)


@pytest.mark.parametrize("text", [
    "<<: {computation: {a: 1}}\n",
    "<<: [{a: 1}, {computation: 1}, {b: 2}]\n",
    "'<<': {computation: 1}\ncomputation: 2\n",
    "<<: {a: {computation: 1}}\ncomputation: 2\n",
    "- {computation: 1}\n- {computation: 2}\n",
    "<<: {a: [{computation: 1}, {computation: 2}]}\n",
])
def test_merge_keys_that_hide_no_computation_block_are_accepted(text):
    contract = load_script("yaml_computation_contract", "_computation_contract.py")
    contract.validate_yaml(text)


@pytest.mark.parametrize("text", ['a: "\\UFFFFFFFF"\n', "%YAML " + "9" * 5_000 + ".1\n---\na: 1\n"],
                         ids=["character-over-the-unicode-range", "version-number-too-long"])
def test_text_the_parser_stops_on_with_a_value_error_is_invalid_yaml(text):
    contract = load_script("yaml_computation_contract", "_computation_contract.py")
    with pytest.raises(contract.ComputationInvalid, match="^computation_yaml_invalid$"):
        contract.validate_yaml(text)


def test_keys_do_not_count_towards_the_computation_document_bound():
    contract = load_script("yaml_computation_contract", "_computation_contract.py")
    # The document, its value and the entries: 65,536 values in all, then one more.
    entries = [f"k{index}: 1" for index in range(65_534)]
    contract.validate_yaml("a: {" + ", ".join(entries) + "}\n")
    with pytest.raises(contract.ComputationInvalid, match="^computation_yaml_bound$"):
        contract.validate_yaml("a: {" + ", ".join([*entries, "last: 1"]) + "}\n")


def test_composed_nodes_are_fresh_and_keep_alias_identity(reader):
    first = reader.compose_current("first: &same [original]\nsecond: *same\n")
    assert first.value[0][1] is first.value[1][1]
    first.value[0][1].value[0].value = "changed"
    current = reader.compose_current(b"first: &same [original]\nsecond: *same\n")
    assert current.value[0][1] is current.value[1][1]
    assert current.value[0][1].value[0].value == "original"


@pytest.mark.parametrize("raw", [
    b"origin: https://example.org/source\nrights: {status: allowed, license: null}\n",
    'title: "caf\u00e9"\ncount: 007\nobserved: 2026-08-09\n'.encode(),
    b"value: &once [first, second]\n",
    b"first: &same [value]\nsecond: *same\n",
    b"first: &same {nested: *same}\n",
    b"rights: {status: allowed, status: restricted}\n",
    b'"\\u0061": first\na: second\n',
    b"? [one, two]\n: invalid key\n",
    b"value: !!python/object/apply:builtins.eval ['1 + 1']\n",
    b"value: !unknown false\n",
    b"value: [\n",
    b"value: *undefined\n",
    b'quote: "literal\ttab"\n',
    b"%YAML 1.2\n---\nvalue: current\n",
    b"%YAML 1.3\n---\nvalue: current\n",
    b"[not, a, mapping]\n",
    b"value: " + b"[" * 12 + b"0" + b"]" * 12 + b"\n",
    b"value:\n" + b"- item\n" * 4096,
], ids=[
    "native", "unicode", "unused-anchor", "alias", "cycle", "duplicate", "escaped-duplicate", "list-key",
    "python-tag", "unknown-tag", "malformed", "undefined-alias", "literal-tab", "yaml-1-2", "yaml-1-3",
    "non-mapping", "depth-bound", "event-bound",
])
def test_capture_sidecars_preserve_portable_values_and_refusals(reader, monkeypatch, raw):
    capture = load_script("yaml_capture_sidecar", "_host_capture.py")

    def outcome():
        try:
            return "value", repr(capture.sidecar(raw))
        except (ValueError, TypeError, RecursionError, UnicodeError) as error:
            return type(error).__name__, str(error)

    monkeypatch.setattr(capture, "SafeLoader", yaml.SafeLoader)
    expected = outcome()
    monkeypatch.setattr(capture, "SafeLoader", reader.SafeLoader)
    assert outcome() == expected


def test_capture_sidecar_reads_are_fresh_and_detached(reader, monkeypatch):
    capture = load_script("yaml_capture_fresh_sidecar", "_host_capture.py")
    monkeypatch.setattr(capture, "SafeLoader", reader.SafeLoader)
    first = capture.sidecar(b"items: [original]\n")
    first["items"][0] = "changed"
    assert capture.sidecar(b"items: [original]\n") == {"items": ["original"]}
    assert capture.sidecar(b"items: [current]\n") == {"items": ["current"]}
