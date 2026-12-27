"""Use every module of an installed ``evidence-wiki-core``; ``qualify_core.py`` runs a copy of this file.

It runs with ``-I`` outside the checkout, so it imports only the standard library and
the installed package. Its one argument is a JSON file that says what the installation
must be and holds the sample inputs.
"""

from __future__ import annotations

import base64
import hashlib
import importlib
import importlib.metadata
import importlib.util
import json
import sys
from pathlib import Path

PACKAGE = "evidence_wiki_core"
DISTRIBUTION = "evidence-wiki-core"


def check(condition: object, problem: str) -> None:
    if not condition:
        raise SystemExit(f"core probe: {problem}")


def refused(function, error: type[Exception]) -> Exception:
    try:
        function()
    except error as raised:
        return raised
    raise SystemExit(f"core probe: {function} did not raise {error.__name__}")


def decoded(files: dict[str, str]) -> dict[str, bytes]:
    return {path: base64.b64decode(data) for path, data in files.items()}


def packet_source(inputs: dict) -> tuple[dict, dict[str, bytes]]:
    """A source revision whose execution record names one context packet."""
    packet = base64.b64decode(inputs["packet"])
    member = {"path": "packet.json", "content_hash": "sha256:" + hashlib.sha256(packet).hexdigest(),
              "size_bytes": len(packet), "role": "context-packet"}
    record = (json.dumps({"artifacts": [member]}, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    source = {"source_id": "probe", "descriptor": {"evidence_root": "evidence", "normalized_path": "normalized.md"}}
    return source, {"evidence/execution-record.json": record, "evidence/packet.json": packet}


def use_answers(module, inputs: dict) -> None:
    facts = [{"id": "a", "text": "Sales rose by 12%."}]
    numbered = module.number_facts({"schema_version": "evidence-number-facts-request/v1", "facts": facts})
    check(numbered["prompt_text"] == "[1] Sales rose by 12%.", f"a fact was numbered wrongly: {numbered}")
    answer = module.check_answer({"schema_version": "evidence-check-answer-request/v1", "facts": facts,
                                  "answer": "Sales rose by 21% [1].", "calculations": []})
    check(answer["outcome"] == "problem", f"a wrong number passed: {answer}")


def use_artifacts(module, inputs: dict) -> None:
    errors = importlib.import_module(PACKAGE + ".errors")
    check(module.json_document(b'{"a":1}') == {"a": 1}, "artifacts did not read a JSON object")
    refused(lambda: module.validate_file_bounds({"../outside": b""}), errors.EvidenceInvalid)


def use_canonical(module, inputs: dict) -> None:
    check(module.canonical_bytes({"b": 1, "a": 2}) == b'{"a":2,"b":1}\n', "canonical bytes differ")
    expected = "sha256:" + hashlib.sha256(b"probe/v1\x00{}\n").hexdigest()
    check(module.content_id("probe/v1", {}) == expected, "content identifier differs")


def use_claims(module, inputs: dict) -> None:
    result = module.check_numbers({
        "schema_version": "evidence-check-numbers-request/v1",
        "sources": [{"id": "s", "complete": True, "texts": ["Sales rose by 12%."]}],
        "statements": [{"id": "a", "text": "A rise of 12%.", "source_ids": ["s"]}]})
    check(result["outcome"] == "no_findings", f"a number of the source was not found: {result}")


def use_computation(module, inputs: dict) -> None:
    module.validate_yaml("a: 1\n")
    refused(lambda: module.validate_yaml("computation: {}\ncomputation: {}\n"), module.ComputationInvalid)
    check(module.configuration_id({"a": 1, "b": 2}) == module.configuration_id({"b": 2, "a": 1}),
          "the configuration identifier depends on key order")


def use_errors(module, inputs: dict) -> None:
    check(issubclass(module.EvidenceInvalid, ValueError), "EvidenceInvalid is not a ValueError")


def use_expressions(module, inputs: dict) -> None:
    policy = {"mode": "exact", "precision": 16, "scale": None, "rounding": "ROUND_HALF_EVEN"}
    check(module.Evaluator(policy).evaluate("2 * 21", {}).value == 42, "an expression gave a wrong value")


def use_market(module, inputs: dict) -> None:
    # A price request names a time zone, so this needs zone data.
    report = module.validate_closure(inputs["market"]["source_id"], decoded(inputs["market"]["files"]))
    check(report["valid"] and report["completeness"]["complete"], f"a complete market delivery was refused: {report}")


def use_packets(module, inputs: dict) -> None:
    packet = b"{}\n"
    manifest = {"schema_version": "1", "artifact_kind": "codebase_evidence", "source_id": "codebase:probe",
                "intake_profile": "qualified_context_packet/v1", "generated_at": "2026-01-01T00:00:00Z",
                "producer": {"name": "probe", "version": "1"},
                "invocation": {"executed_by": "external_worker", "argv": ["probe"], "plugins_enabled": False,
                               "hooks_enabled": False, "network_access": False},
                "files": [{"path": "packet.json", "size_bytes": len(packet),
                           "sha256": hashlib.sha256(packet).hexdigest()}],
                "packet_path": "packet.json"}
    files = {"artifact-manifest.json": json.dumps(manifest).encode("utf-8"), "packet.json": packet}
    delivered = module.validate_delivery(files, "codebase:probe")
    check(delivered == (manifest, "packet.json"), "a packet delivery was changed")
    refused(lambda: module.validate_delivery({"packet.json": packet}, "codebase:probe"), module.IntakeInvalid)


def use_passages(module, inputs: dict) -> None:
    result = module.find_passages({"schema_version": "evidence-find-passages-request/v1",
                                   "texts": ["Sales rose."], "query": "sales", "width": 128, "count": 1})
    check([passage["text"] for passage in result["passages"]] == ["Sales rose."], f"passages: {result}")


def use_quotes(module, inputs: dict) -> None:
    for quote, expected in (("value was 23.99", module.RESULT_VERIFIED), ("absent", module.RESULT_QUOTE_NOT_FOUND)):
        verdict = module.verify_quote({}, "The value was 23.99.", quote, None)
        check(verdict["result"] == expected, f"quote {quote!r}: {verdict}")


def use_records(module, inputs: dict) -> None:
    record = module.split_record("---\ntitle: A\n---\nbody\n")
    check(record == ({"title": "A"}, "body\n", None), f"a record was read wrongly: {record}")


def use_signatures(module, inputs: dict) -> None:
    handoff = {"task_id": "task", "requested_by": "probe", "chain_run_id": "run"}
    signature = module.sign_handoff(handoff, "secret")
    altered = handoff | {"task_id": "other"}
    for claimed, expected in ((handoff, module.STATUS_VERIFIED), (altered, module.STATUS_INVALID)):
        status = module.verify_handoff_signature(claimed, signature, "secret").status
        check(status == expected, f"signature status {status}, expected {expected}")


def use_snapshots(module, inputs: dict) -> None:
    report = module.verify_snapshot(
        base64.b64decode(inputs["snapshot"]), trust_policy_bytes=base64.b64decode(inputs["trust"]),
        qualify_source=module.qualify_source, superseded_validators=module.SUPERSEDED_VALIDATORS)
    check(report["valid"], f"a valid snapshot was refused: {report}")
    # The packet is validated by the installed engine, which first checks how it was installed.
    qualified = module.qualify_source(*packet_source(inputs))
    check(len(qualified) == 1 and qualified[0]["packet_id"], f"the context packet was not qualified: {qualified}")


def use_structured(module, inputs: dict) -> None:
    verdict = module.verify_anchor({"a": {"b": 2}}, "/a/b", 2)
    check(verdict["result"] == module.RESULT_VERIFIED, f"anchor: {verdict}")


def use_temporal(module, inputs: dict) -> None:
    analysis = {"query": "", "facets": [], "grounding": [], "domain_pack": {}, "question_frontmatter": {}}
    request = {"schema_version": "evidence-temporal-request/v1", "mode": "current", "cutoff": None, "checkpoint": None,
               "source_ids": ["probe"], "purpose": "probe", "consumer": "probe", "analysis": analysis}
    check(module.request_document(request) is request, "a current request was not accepted")


# One piece of real work for each public module.
WORK = {name.removeprefix("use_"): function for name, function in globals().items() if name.startswith("use_")}


def main(argv: list[str]) -> None:
    inputs = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    environment, checkout = Path(sys.prefix).resolve(), Path(inputs["checkout"]).resolve()
    check(sys.prefix != sys.base_prefix, "not running in a virtual environment")
    check(not any(Path(entry).resolve().is_relative_to(checkout) for entry in sys.path if entry),
          f"the checkout is importable: {sys.path}")
    for name in ("llm_wiki_engine", "tzdata", "yaml"):
        present = importlib.util.find_spec(name) is not None
        check(present == (name in inputs["present"]), f"{name} is {'installed' if present else 'not installed'}")

    package = importlib.import_module(PACKAGE)
    directory = Path(package.__file__).resolve().parent
    check(directory.is_relative_to(environment), f"{PACKAGE} was imported from {directory}, not from {environment}")
    distribution = importlib.metadata.distribution(DISTRIBUTION)
    installer = directory.parent / f"{PACKAGE}-{distribution.version}.dist-info" / "INSTALLER"
    check(installer.is_file() and installer.read_text(encoding="utf-8").strip() == "pip",
          f"{DISTRIBUTION} was not installed by pip")
    identity = package.identity()
    versions = {identity["version"], package.__version__, distribution.version}
    check(versions == {inputs["version"]}, f"versions {sorted(versions)}, expected {inputs['version']}")
    check(identity["source_digest"] == inputs["source_digest"],
          f"source digest {identity['source_digest']}, the checkout has {inputs['source_digest']}")

    modules, covered = inputs["modules"], inputs["covered"]
    for public in covered:
        module = importlib.import_module(f"{PACKAGE}.{public}")
        check(Path(module.__file__).resolve().parent == directory, f"{public} was imported from {module.__file__}")
        check(all(hasattr(module, name) for name in module.__all__), f"{public} lacks a name it declares")
        WORK[public](module, inputs)

    for public in sorted(set(modules) - set(covered)):
        # Only a missing import refuses. Time zone data and the packet engine are used later, so a
        # module that needs only those imports without them.
        if "yaml" in inputs["present"]:
            importlib.import_module(f"{PACKAGE}.{public}")
            continue
        error = refused(lambda public=public: importlib.import_module(f"{PACKAGE}.{public}"), ModuleNotFoundError)
        expected = (f"No module named 'yaml', which {PACKAGE}.{public} needs; "
                    f"install {DISTRIBUTION}[{modules[public]}]")
        check(str(error) == expected, f"{public} refused with {str(error)!r}, expected {expected!r}")

    if "snapshots" in set(modules) - set(covered) and "yaml" in inputs["present"]:
        module = importlib.import_module(f"{PACKAGE}.snapshots")
        error = refused(lambda: module.qualify_source(*packet_source(inputs)), module.SnapshotInvalid)
        # An engine that is installed where the extra is not can only be another version than the pinned one.
        reason = "version_mismatch" if "llm_wiki_engine" in inputs["present"] else "missing"
        check(str(error) == f"snapshot_packet_validator_{reason}", f"without the engine, the packet gave {error}")

    print(f"{DISTRIBUTION} {inputs['version']}: {len(covered)} of {len(modules)} modules used from {directory}")


if __name__ == "__main__":
    main(sys.argv[1:])
