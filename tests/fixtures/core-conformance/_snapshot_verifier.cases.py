"""Conformance cases for ``_snapshot_verifier``: inputs and the intended outcome of each.

The stem checks a snapshot bundle offline against a trust policy that is supplied apart
from it. Its small checkers (``canonical``, ``identifier``, ``binding``, ``document``,
``fields``, ``items``, ``name``, ``digest``, ``instant``, ``path_name``, ``unique``,
``selection``) are covered directly, and so are the larger steps that take only data:
``trust_policy``, ``public_policy``, ``authenticate``, ``validate_use``,
``normalized_claims`` (and the YAML loader it uses), ``artifact``, ``validate_files``,
``validity_deadline``, ``superseded_generation``, ``temporal_source``, ``execution`` and
``execution_input_context``. Nothing here reads a file, the environment or the clock: a
caller passes the clock as an argument.

Every input that carries a digest or a signature is built in this file from literals,
with the standard library alone and from the byte layouts the stem documents (canonical
JSON, the domain-separated identifier, the attestation message under HMAC-SHA-256). The
builders below make a small valid world (a trust policy, two principals and an archive, a
source revision of input data, and a source revision holding one passing run with its
receipt) and a snapshot of it for each of the four contract versions. A refusal case then
changes one piece of that world, either before it is signed (a record that is validly
signed and still unacceptable) or after (a signature, digest or binding that no longer
holds), so that exactly one check is the reason.

``validate_snapshot`` takes ``qualify_source``, a function that reads one source's
captured files and returns its packet qualifications. It is passed as data: a stand-in
that returns what a case says (and, where the arguments matter, records the calls it
receives), or the real qualifier of the sibling script by reference. The result of a
whole snapshot (its manifest, registration receipt, selected revisions and the instant its
authority ends) is shown by the accepted cases; the comparison of recorded and recomputed
qualifications, the registration receipt and the validity deadline each have refusal cases
built by changing one piece of an otherwise accepted bundle.

A value case names no value; capture stores what the basis returns. A refusal case names
the class and message it expects and the fragment of the stem it comes from. Where two
checks of one condition refuse the same way the case names the second as a backstop.
Comments say why an input was chosen.
"""

import base64
import copy
import hashlib
import hmac
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tests import _packet_inputs as packets
from tests._conformance_cases import Cases, function, raises, returns
from tests._conformance_cases import stub as stand_in

CASES = Cases("_snapshot_verifier")


UTC = timezone.utc


# ----------------------------------------------------------------------------- the documented encodings
def canon(value):
    """The canonical bytes the stem documents: sorted keys, compact separators, raw Unicode, one final LF."""
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return (text + "\n").encode("utf-8")


def ident(domain, value):
    return "sha256:" + hashlib.sha256(domain.encode("utf-8") + b"\0" + canon(value)).hexdigest()


def bind(data):
    return {"content_hash": "sha256:" + hashlib.sha256(data).hexdigest(), "size_bytes": len(data)}


def ref(path, data):
    return {"path": path, "content_hash": bind(data)["content_hash"]}


def dg(char):
    """A well-formed digest of one repeated hex digit."""
    return "sha256:" + char * 64


def at(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)


# ----------------------------------------------------------------------------- trust
SECRETS = {"owner-key": "11" * 32, "judge-key": "22" * 32, "archive-key": "33" * 32}
OWNER_ROLES = ["usage", "scrubber", "generator"]
POLICY = {
    "schema_version": "evidence-trust-policy/v1", "policy_id": "trust", "policy_revision": "1",
    "not_before": "2026-01-01T00:00:00Z", "expires_at": "2027-01-01T00:00:00Z",
    "principals": {
        "owner": {"controller": "ctl-owner", "roles": OWNER_ROLES, "keys": {"owner-key": SECRETS["owner-key"]}},
        "judge": {"controller": "ctl-judge", "roles": ["evaluator"], "keys": {"judge-key": SECRETS["judge-key"]}},
        "archive": {"controller": "ctl-archive", "roles": ["availability"], "keys": {"archive-key": SECRETS["archive-key"]}},
    },
    "revoked_keys": [], "revoked_envelopes": [],
}
MICRO = {"schema_version": "evidence-trust-policy/v1", "policy_id": "trust", "policy_revision": "1", "not_before": "2026-01-01T00:00:00Z",
         "expires_at": "2027-01-01T00:00:00Z",
         "principals": {"owner": {"controller": "ctl-owner", "roles": ["usage", "scrubber"], "keys": {"owner-key": SECRETS["owner-key"]}}},
         "revoked_keys": [], "revoked_envelopes": []}
NO_ARCHIVE = {**POLICY, "principals": {name: item for name, item in POLICY["principals"].items() if name != "archive"}}
KEY_OF = {"owner": "owner-key", "judge": "judge-key", "archive": "archive-key"}


def public_of(policy):
    """What a manifest records of a trust policy: everything but the key material."""
    return {**{key: value for key, value in policy.items() if key != "principals"},
            "principals": {name: {"controller": item["controller"], "roles": item["roles"], "key_ids": sorted(item["keys"])}
                           for name, item in policy["principals"].items()}}


def authentication(role, principal, issued, expires, **changes):
    auth = {"schema_version": "evidence-authentication/v1", "scheme": "hmac-sha256", "principal": principal,
            "key_id": KEY_OF.get(principal, "owner-key"), "role": role, "policy_id": "trust", "policy_revision": "1",
            "issued_at": issued, "expires_at": expires}
    return {**auth, **changes}


def signature_of(payload, auth, secret):
    message = b"evidence-attestation/v1\0" + canon({"payload": payload, "authentication": auth})
    return hmac.new(bytes.fromhex(secret), message, hashlib.sha256).hexdigest()


def sign(payload, role, principal, issued, expires="2026-12-01T00:00:00Z", **changes):
    """An envelope signed with the principal's key over the documented message; ``changes`` alter the metadata first."""
    auth = authentication(role, principal, issued, expires, **changes)
    secret = SECRETS.get(auth["key_id"], "44" * 32)
    return {"payload": payload, "authentication": {**auth, "signature": signature_of(payload, auth, secret)}}


# ----------------------------------------------------------------------------- the world of one snapshot
CAPTURED = "2026-09-02T00:00:00Z"
CUTOFF = "2026-09-01T12:00:00Z"            # the temporal selection's cutoff
CHECKPOINT_AT = "2026-09-01T13:00:00Z"     # when that checkpoint was observed
INPUT_CUTOFF = "2026-08-31T00:00:00Z"      # the cutoff a historical generation declares for its inputs
PARENT_PUBLISHED = "2026-03-10T00:00:00Z"
PARENT_OBSERVED = "2026-03-20T00:00:00Z"
CHILD_PUBLISHED = "2026-09-01T00:30:00Z"
CHILD_OBSERVED = "2026-09-01T01:00:00Z"
STARTED, FINISHED = "2026-09-01T00:00:00Z", "2026-09-01T00:10:00Z"
RECEIPT_STARTED, RECEIPT_FINISHED = "2026-09-01T00:11:00Z", "2026-09-01T00:15:00Z"
GENERATOR_ISSUED, EVALUATOR_ISSUED = "2026-09-01T00:20:00Z", "2026-09-01T00:30:00Z"
CHILD_ID = "run:child"
PURPOSE, CONSUMER = "purpose", "consumer"
STATE = {"state_id": "state", "workspace_binding": dg("b"), "checkpoint": dg("c"), "observed_at": CAPTURED}
SIM_FILES = ("plan.json", "universe.json", "strategy.json", "prices.json")
SIM_IDS = ("src:plan", "src:universe", "src:strategy", "src:prices")


def claim(value):
    return {"value": value, "basis": "source-declared"}


def source_clock(published, principal="owner"):
    """The temporal descriptor of a source revision: published and available at once, nothing else claimed."""
    return {"schema_version": "evidence-temporal-source/v1", "asserting_principal": principal, "measurement": None,
            "published_at": claim(published), "available_at": claim(published),
            "claimed_retrieved_at": {"value": None, "basis": "unknown"}, "effective": None, "expires_at": None,
            "supersedes": None, "record_path": None, "provenance_path": None}


def descriptor(source_id, parents, clock, root=None):
    return {"schema_version": "evidence-source-revision/v1", "source_id": source_id, "parents": parents,
            "normalized_path": None, "evidence_root": root, "temporal": clock}


def make_source(source_id, files, desc, observed, edits):
    """A manifest source: its files bound by digest, a grant and a scrub receipt signed by the owner."""
    files = {"source-record.json": canon(desc), **files}
    if edits.get("source_files"):
        edits["source_files"](source_id, files)
    members = {path: bind(data) for path, data in sorted(files.items())}
    revision = ident("evidence-artifact-closure/v1", members)
    redaction = {"id": "redaction", "revision": "1"}
    grant = {"schema_version": "evidence-usage-grant/v1", "source_id": source_id, "source_revision": revision,
             "permissions": {"retrieval": True, "training": True, "export": True}, "purposes": [PURPOSE],
             "consumers": [CONSUMER], "not_before": "2026-02-01T00:00:00Z", "expires_at": "2026-11-30T00:00:00Z",
             "redaction_policy": redaction, "retention": "host-managed"}
    scrub = {"schema_version": "evidence-scrub-receipt/v1", "sanitized_revision": revision, "redaction_policy": redaction,
             "tool": {"name": "scrub", "version": "1"}, "outcome": "passed", "completed_at": "2026-02-01T00:00:00Z"}
    if edits.get("grant"):
        edits["grant"](grant)
    if edits.get("scrub"):
        edits["scrub"](scrub)
    source = {"source_revision": revision, "source_id": source_id, "descriptor": desc, "files": members,
              "grant": sign(grant, "usage", "owner", "2026-02-02T00:00:00Z"),
              "scrub": sign(scrub, "scrubber", "owner", "2026-02-02T00:00:00Z"),
              "observed_at": observed, "deposit_event_id": dg("d"), "authorization_event_id": None}
    return source, files


def availability_proof(source, files, proof_path, published, observed, issued, *, asserting="owner", edit=None, role="availability",
                       principal="archive", **changes):
    """An availability receipt for one revision, signed by the archive over the revision's own proof file."""
    receipt = {"schema_version": "evidence-availability-receipt/v1", "source_id": source["source_id"],
               "source_revision": source["source_revision"], "asserting_principal": asserting, "published_at": published,
               "available_at": published, "method": "public-archive",
               "proof_artifacts": [ref(proof_path, files[proof_path])]}
    if edit:
        edit(receipt)
    return {"body": {"source_id": source["source_id"], "source_revision": source["source_revision"],
                     "receipt": sign(receipt, role, principal, issued, **changes)},
            "event_id": dg("e"), "observed_at": observed}


def simulation_documents(inputs, record_parts):
    """Plan, universe, strategy and prices of one fractional buy-and-hold test, as literal text."""
    members = [{"listing_id": "lst:a", "status": "active"}]
    plan = {"schema_version": "market-simulation-plan/v1", "strategy": inputs["strategy.json"], "universe": inputs["universe.json"],
            "evaluation": "held-out", "fold": {"index": 1, "count": 1}, "selected_at": "2026-04-02T00:00:00Z",
            "selection_cutoff": "2026-04-03T00:00:00Z", "training": {"start": "2026-01-01T00:00:00Z", "end": "2026-03-01T00:00:00Z"},
            "validation": {"start": "2026-03-01T00:00:00Z", "end": "2026-04-01T00:00:00Z"},
            "test": {"start": "2026-05-01T00:00:00Z", "end": "2026-05-03T00:00:00Z"}, "selection_history": [],
            "benchmark": "lst:bench", "capital": "1000", "currency": "USD", "precision": {"money": "0.01", "ratio": "0.000001"},
            "costs": {"commission_bps": "0", "spread_bps": "0", "slippage_bps": "0"},
            "fill": {"model": "fractional-close", "max_volume_participation": "1", "cash_shortfall": "refuse"},
            "adjustment": {"basis": "split-dividend-adjusted", "lineage": [], "cash_distributions": "embedded"},
            "metric_definitions": {"net_profit": "liquidation-equity-minus-initial-capital/v1",
                                   "net_return": "net-profit-divided-by-initial-capital/v1",
                                   "benchmark_return": "gross-close-price-return/v1",
                                   "max_drawdown": "maximum-peak-to-liquidation-equity-decline/v1"},
            "excluded_data": [], "unresolved_bias": [], "run_configuration": record_parts}
    strategy = {"schema_version": "market-buy-hold/v1", "allocations": [{"listing_id": "lst:a", "weight": "0.5"}]}
    universe = {"schema_version": "market-simulation-universe/v1", "as_of": "2026-05-01T00:00:00Z", "basis": "historical-membership",
                "complete": True, "members": members, "excluded": []}
    bars = [{"listing_id": listing, "start": start, "end": end, "close": close, "volume": "1000", "complete": True,
             "adjustment_basis": "split-dividend-adjusted"}
            for listing, closes in (("lst:a", ("10", "11")), ("lst:bench", ("100", "102")))
            for (start, end), close in zip((("2026-05-01T00:00:00Z", "2026-05-02T00:00:00Z"),
                                            ("2026-05-02T00:00:00Z", "2026-05-03T00:00:00Z")), closes, strict=True)]
    prices = {"schema_version": "market-simulation-prices/v1", "currency": "USD", "adjustment_lineage": [], "bars": bars}
    return plan, strategy, universe, prices


def result_document(computation_id):
    """The profit and loss of that test, worked out by hand: 50 units bought at 10, worth 11 at the end."""
    return {"schema_version": "market-simulation-result/v1", "computation_id": computation_id, "evaluation": "held-out",
            "fold": {"index": 1, "count": 1}, "currency": "USD", "net_profit": "50.00", "net_return": "0.050000",
            "benchmark_return": "0.020000", "max_drawdown": "0.000000",
            "equity_curve": [{"at": "2026-05-02T00:00:00+00:00", "liquidation_equity": "1000.00"},
                             {"at": "2026-05-03T00:00:00+00:00", "liquidation_equity": "1050.00"}]}


def simulation_profile(inputs, result):
    """What the selected profile reports for the buy-and-hold test above, written out as the stem documents it."""
    revision = {item["artifact"]["path"]: item["revision_id"] for item in inputs}
    return {"schema_version": "market-simulation/v1", "evaluation": "held-out", "fold": {"index": 1, "count": 1},
            "strategy_revision": revision["strategy.json"], "universe_revision": revision["universe.json"],
            "evidence": {"complete": True, "gaps": [], "preselection_authority": "requires_accepted_input_history"},
            "calculation": {"passed": True, "reason": "simulation_calculation_match",
                            "precision": {"money": "0.01", "ratio": "0.000001"}, "expected": result},
            "simulated_performance": result, "eligible": True,
            "uncertainty": {"excluded_data": [], "unresolved_bias": [],
                            "limitations": ["Synthetic fractional fills omit market impact, latency and queue position.",
                                            "Provider adjustment arithmetic is not reproduced.",
                                            "Historical input availability does not establish model-training cutoff."],
                            "live_execution_performance": "not_established", "model_training_cutoff": "not_established"},
            "preselection": {"mode": "historical-audit", "cutoff": "2026-04-03T00:00:00Z",
                             "input_revisions": sorted(revision[path] for path in ("plan.json", "strategy.json", "universe.json"))}}


SCHEMAS = {1: "evidence-snapshot/v1", 2: "evidence-snapshot/v2", 3: "evidence-snapshot/v3", 4: "evidence-snapshot/v4"}
MANIFESTS = {1: "evidence-snapshot-manifest/v1", 2: "evidence-snapshot-manifest/v2", 3: "evidence-snapshot-manifest/v3",
             4: "evidence-snapshot-manifest/v4"}
CONTRACTS = {1: "evidence-snapshot-contract/v1", 2: "evidence-snapshot-contract/v2", 3: "evidence-snapshot-contract/v3",
             4: "evidence-snapshot-contract/v4"}
BOUNDS = {"selected_revisions": 32, "source_revisions": 64, "lineage_nodes": 128, "artifact_blobs": 512,
          "decoded_bytes": 8388608, "bundle_bytes": 16777216}


def apply(edits, key, value):
    if edits.get(key):
        edits[key](value)


def assemble(version=1, *, mode="audit", temporal=None, input_mode="audit", **edits):
    """Every piece of one valid snapshot of contract ``version`` (1 to 4), serialized last by ``emit``.

    ``temporal`` selects the temporal selection (default: only the version-2 contract has one); ``mode`` is its
    mode and ``input_mode`` the mode a historical generation declares for its inputs. ``edits`` are hooks that
    change one piece (``payload``, ``receipt``, ``record``, ``grant``, ``scrub``, ``manifest``, ``bundle``, ...)
    before whatever is computed from it.
    """
    temporal = version == 2 if temporal is None else temporal
    historical, simulated = version >= 3, version == 4
    clock = source_clock(PARENT_PUBLISHED) if (temporal or historical) else {}
    run_mode = ("historical-" + input_mode) if historical else "current"
    # ---- the run's own files and the pieces of its configuration (the plan of a simulation names them)
    child = {"tool.txt": b"t", "log.txt": b"l", "suite.txt": b"s"}
    tool = {"name": "tool", "version": "1", "schema_version": "1", "artifact": ref("tool.txt", b"t")}
    scope = {"suite_revision": "1", "suite": ref("suite.txt", b"s"), "checks": ["c1"], "environment": "not-applicable"}
    model = {"identity": "model", "weights": "weights", "adapter": "adapter", "quantization": "q",
             "prompt": "not-applicable", "context": "not-applicable"}
    configuration = {"seed": "unknown", "tool": tool, "model": model, "environment": "not-applicable",
                     "dependencies": "not-applicable", "container": "not-applicable", "patch": "not-applicable",
                     "verification_scope": scope, "parameters": {}}
    if simulated:
        inputs_data = dict.fromkeys(SIM_FILES)
        placeholder = {name: ref(name, b"?") for name in SIM_FILES}
        strategy = {"schema_version": "market-buy-hold/v1", "allocations": [{"listing_id": "lst:a", "weight": "0.5"}]}
        universe = simulation_documents(placeholder, configuration)[2]
        prices = simulation_documents(placeholder, configuration)[3]
        documents = {"strategy.json": strategy, "universe.json": universe, "prices.json": prices}
        for name, document in documents.items():
            apply(edits, name.split(".")[0], document)
            inputs_data[name] = canon(document)
        references = {name: ref(name, inputs_data[name]) for name in documents}
        plan = simulation_documents(references, configuration)[0]
        apply(edits, "plan", plan)
        inputs_data["plan.json"] = canon(plan)
    else:
        inputs_data = {"input.txt": b"i"}
    # ---- the parents: one source revision per input file
    parents = []
    parent_files = {}
    for path, data in inputs_data.items():
        source_id = "src:" + path.split(".")[0]
        desc = descriptor(source_id, [], clock)
        apply(edits, "parent_descriptor", desc)
        source, files = make_source(source_id, {path: data}, desc, PARENT_OBSERVED, edits)
        parents.append(source)
        parent_files[source["source_revision"]] = files
    parents.sort(key=lambda item: item["source_revision"])
    by_path = {next(p for p in files if p != "source-record.json"): (source, files)
               for source in parents for files in [parent_files[source["source_revision"]]]}
    child_data = dict(inputs_data)
    if edits.get("child_input") is not None:
        child_data["input.txt"] = edits["child_input"]
    inputs = [{"source_id": by_path[path][0]["source_id"], "revision_id": by_path[path][0]["source_revision"],
               "artifact": ref(path, data)} for path, data in child_data.items()]
    child.update(child_data)
    # ---- the run: a generation record, the receipt that verifies it, and their closure
    parameters = {}
    if simulated:
        settings = {"schema_version": "market-simulation/v1", "plan": ref("plan.json", inputs_data["plan.json"]),
                    "prices": ref("prices.json", inputs_data["prices.json"]), "result": None}
        computation = ident("market-simulation/v1", {"settings": {k: v for k, v in settings.items() if k != "result"},
                                                     "inputs": inputs, "seed": "unknown", "parameters": {}})
        result = result_document(computation)
        apply(edits, "result", result)
        child["result.json"] = canon(result)
        settings["result"] = ref("result.json", child["result.json"])
        parameters = {"market_simulation": settings}
    roles = {"tool.txt": "tool", "log.txt": "log", "suite.txt": "suite", "out.txt": "output", "result.json": "output"}
    roles.update(dict.fromkeys(inputs_data, "input"))
    output_path = "result.json" if simulated else "out.txt"
    if not simulated:
        child["out.txt"] = b"o"
    workspace = {"scope": "declared-input-artifacts",
                 "content_hash": ident("evidence-artifact-closure/v1", {path: bind(child_data[path]) for path in child_data})}
    payload = {"record_type": "observation", "episode_id": "episode", "task_id": "task", "run_id": "run", "problem_id": "problem",
               "input_group_id": "group", "held_out_role": "held-out" if simulated else "training", "generating_agent": "owner",
               "predecessor": None, "hypothesis": None, "inputs": inputs, "patch": "not-applicable",
               "workspace": workspace, "environment": "not-applicable", "dependencies": "not-applicable",
               "container": "not-applicable", "tool": tool, "model": model, "parameters": parameters, "seed": "unknown",
               "started_at": STARTED, "finished_at": FINISHED, "outputs": [ref(output_path, child[output_path])],
               "logs": [ref("log.txt", b"l")], "outcome": "passed", "units": {}, "warnings": [], "limits": [],
               "verification_scope": scope, "temporal": {"mode": run_mode, "cutoff": INPUT_CUTOFF if historical else None,
                                                         "limitations": []}}
    apply(edits, "payload", payload)
    record_id = ident("evidence-execution-record/v1", payload)
    receipt = {"record_type": "verification-receipt", "target_record_id": record_id, "episode_id": "episode", "task_id": "task",
               "run_id": "run", "evaluator": "judge", "scope": copy.deepcopy(scope), "started_at": RECEIPT_STARTED,
               "finished_at": RECEIPT_FINISHED, "outcome": "passed",
               "assertions": [{"check_id": "c1", "outcome": "passed", "expected": "x", "actual": "x", "comparison": "equal"}],
               "counts": {"failed": 0, "inconclusive": 0, "passed": 1, "skipped": 0}, "logs": [ref("log.txt", b"l")],
               "warnings": [], "limits": []}
    apply(edits, "receipt", receipt)
    receipt_id = ident("evidence-verification-receipt/v1", receipt)
    record = {"schema_version": "execution-evidence/v1", "profile": "execution_evidence/v1", "source_id": CHILD_ID,
              "selected_record_id": record_id, "selected_receipt_id": receipt_id,
              "artifacts": [{"path": path, **bind(data), "role": roles[path]} for path, data in sorted(child.items())],
              "records": [sign(payload, "generator", "owner", GENERATOR_ISSUED)],
              "receipts": [sign(receipt, "evaluator", "judge", EVALUATOR_ISSUED)]}
    apply(edits, "record", record)
    evidence = {"execution-record.json": canon(record), **child}
    desc = descriptor(CHILD_ID, sorted(source["source_revision"] for source in parents),
                      source_clock(CHILD_PUBLISHED) if (temporal or historical) else {}, "evidence")
    apply(edits, "child_descriptor", desc)
    source, files = make_source(CHILD_ID, {"evidence/" + path: data for path, data in evidence.items()}, desc, CHILD_OBSERVED, edits)
    revision = source["source_revision"]
    sources = sorted([*parents, source], key=lambda item: item["source_revision"])
    all_files = {**parent_files, revision: files}
    # ---- the closure of source revisions as a snapshot
    all_files = {**parent_files, revision: files}
    extras = []
    for index in range(edits.get("extras", 0)):
        extra, extra_files = make_source(f"src:extra{index}", {"extra.txt": b"x"}, descriptor(f"src:extra{index}", [], clock), PARENT_OBSERVED, {})
        extras.append(extra)
        all_files[extra["source_revision"]] = extra_files
    sources = sorted([*parents, source, *extras], key=lambda item: item["source_revision"])
    example = {"source_revision": revision, "record_id": record_id, "receipt_id": receipt_id, "label": "positive", "outcome": "passed",
               "episode_id": "episode", "task_id": "task", "run_id": "run", "problem_id": "problem", "input_group_id": "group",
               "held_out_role": payload["held_out_role"]}
    if simulated:
        example["market_simulation"] = simulation_profile(inputs, result_document(computation))
    examples = [example]
    if edits.get("second_run"):
        second, second_files, payload2, record2 = make_run(
            "run:child2", [(parents[0], "input.txt", b"i")], started=STARTED, finished=FINISHED, generator_issued=GENERATOR_ISSUED,
            evaluator_issued=EVALUATOR_ISSUED, mode=run_mode, cutoff=INPUT_CUTOFF if historical else None, published=CHILD_PUBLISHED, observed=CHILD_OBSERVED)
        all_files[second["source_revision"]] = second_files
        sources = sorted([*sources, second], key=lambda item: item["source_revision"])
        examples.append({**example, "source_revision": second["source_revision"], "record_id": record2["selected_record_id"],
                         "receipt_id": record2["selected_receipt_id"]})
    world = package(version, sources, all_files, examples, temporal=temporal, mode=mode, input_mode=input_mode, edits=edits)
    world.update(child=source, parents=parents, payload=payload, receipt=receipt, record=record, selected=[item["source_revision"] for item in examples])
    return world


def package(version, sources, all_files, examples, *, temporal=False, mode="audit", input_mode="audit", edits=None, requested=None, exclusions=()):
    """The manifest and blobs of a snapshot of the given sources, with one example per selected run."""
    edits = edits or {}
    historical, profiled = version >= 3, version == 4
    sources = sorted(sources, key=lambda item: item["source_revision"])
    selected = [example["source_revision"] for example in examples]
    by_revision = {item["source_revision"]: item for item in sources}

    def proof_of(item, observed, issued):
        files = all_files[item["source_revision"]]
        path = next(name for name in sorted(files) if name != "source-record.json")
        return availability_proof(item, files, path, item["descriptor"]["temporal"]["published_at"]["value"], observed, issued) if item["descriptor"]["temporal"] else None

    def proofs(selected_mode, only=None):
        result = {}
        for item in sources:
            wanted = selected_mode == "available" and (only is None or item["source_revision"] in only)
            published = item["descriptor"]["temporal"] and item["descriptor"]["temporal"]["published_at"]["value"]
            result[item["source_revision"]] = proof_of(item, "2026-09-01T02:00:00Z" if published and published > "2026-09" else "2026-03-25T00:00:00Z",
                                                       "2026-09-01T01:30:00Z" if published and published > "2026-09" else "2026-03-24T00:00:00Z") if wanted else None
        return result
    depth = {}

    def depth_of(revision):
        if revision not in by_revision:
            return -1
        if revision not in depth:
            parents = by_revision[revision]["descriptor"].get("parents")
            parents = parents if isinstance(parents, list) else []
            depth[revision] = 1 + max(depth_of(parent) for parent in parents) if parents else 0
        return depth[revision]
    nodes = sorted(({"node_id": item["source_revision"], "kind": "source", "parents": item["descriptor"].get("parents", []), "source_id": item["source_id"],
                     "depth": depth_of(item["source_revision"])} for item in sources), key=lambda node: node["node_id"])
    include_negative = any(example["label"] == "negative" for example in examples)
    selection = {"schema_version": "evidence-snapshot-selection/v2" if temporal else "evidence-snapshot-selection/v1",
                 "source_revisions": sorted(requested if requested is not None else selected), "include_negative_examples": include_negative,
                 "purpose": PURPOSE, "consumer": CONSUMER}
    if temporal:
        selection["temporal"] = {"mode": "historical-" + mode, "cutoff": CUTOFF, "checkpoint": STATE["checkpoint"]}
    blobs = {item["content_hash"]: data for files in all_files.values() for path, data in files.items() for item in [bind(data)]}
    manifest = {"schema_version": MANIFESTS[version], "contract": CONTRACTS[version],
                "exporter": {"name": "evidence-wiki", "version": CONTRACTS[version], "implementation": dg("f")},
                "selection": selection, "captured_state": dict(STATE),
                "policy": {"trust_content_hash": bind(canon(edits.get("policy", POLICY)))["content_hash"], "public_trust": public_of(edits.get("policy", POLICY)),
                           "required_uses": ["export", "training"], "retention": "host-managed"},
                "sources": sources, "lineage": nodes, "examples": list(examples), "exclusions": list(exclusions), "qualifications": [],
                "coverage": {"selection_complete": True, "artifact_closure_complete": True, "included_count": len(examples),
                             "excluded_count": len(exclusions), "source_count": len(sources), "lineage_count": len(nodes), "blob_count": len(blobs)},
                "bounds": dict(BOUNDS)}
    if temporal:
        manifest["temporal"] = {"checkpoint_observed_at": CHECKPOINT_AT, "availability": proofs(mode)}
    if historical:
        runs = {item["source_revision"] for item in sources if item["descriptor"]["evidence_root"] is not None}
        manifest["execution_inputs"] = {"availability": proofs(input_mode, only={item["source_revision"] for item in sources} - runs)}
    if profiled:
        manifest["execution_profiles"] = ["market-simulation/v1"]
    return {"version": version, "manifest": manifest, "blobs": blobs, "sources": sources, "files": all_files, "selected": selected,
            "edits": edits, "temporal": temporal, "mode": mode, "input_mode": input_mode}


def registration_of(world, snapshot_id):
    state = STATE
    body = {"node_id": snapshot_id, "kind": "snapshot", "parents": world["selected"]}
    command = {"schema_version": "evidence-usage-command/v1", "state_id": state["state_id"],
               "workspace_binding": state["workspace_binding"], "request_id": "request",
               "expected_checkpoint": state["checkpoint"], "action": "register", "body": body}
    return sign(command, "usage", "owner", "2026-09-02T01:00:00Z")


def finish(world, redigest=True):
    """The bundle dict: the manifest digested, the registration signed over it, the blobs encoded."""
    apply(world["edits"], "world", world)
    manifest = world["manifest"]
    apply(world["edits"], "manifest", manifest)
    snapshot_id = ident(manifest["schema_version"], manifest) if redigest else dg("0")
    bundle = {"schema_version": SCHEMAS[world["version"]], "snapshot_id": snapshot_id, "manifest": manifest,
              "registration": registration_of(world, snapshot_id) if world["edits"].get("realistic") else {},
              "blobs": {key: base64.b64encode(data).decode("ascii") for key, data in sorted(world["blobs"].items())}}
    apply(world["edits"], "bundle", bundle)
    return bundle


def snapshot(version=1, *, redigest=True, **knobs):
    """The bytes of one snapshot: canonical JSON of the bundle."""
    return canon(finish(assemble(version, **knobs), redigest))


def trust_bytes():
    return canon(POLICY)


def make_run(source_id, inputs, *, started, finished, generator_issued, evaluator_issued, mode, cutoff, published, observed, clock=None, desc_edit=None, **edits):
    """A source revision that holds one passing run over the given input files.

    ``inputs`` are ``(source, path, data)`` triples naming files of earlier source revisions.
    Returns the source, its files, and the pieces of its record.
    """
    child = {"tool.txt": b"t", "log.txt": b"l", "suite.txt": b"s", "out.txt": b"o"}
    tool = {"name": "tool", "version": "1", "schema_version": "1", "artifact": ref("tool.txt", b"t")}
    scope = {"suite_revision": "1", "suite": ref("suite.txt", b"s"), "checks": ["c1"], "environment": "not-applicable"}
    model = {"identity": "model", "weights": "weights", "adapter": "adapter", "quantization": "q", "prompt": "not-applicable", "context": "not-applicable"}
    listed = []
    for source, path, data in inputs:
        child[path] = data
        listed.append({"source_id": source["source_id"], "revision_id": source["source_revision"], "artifact": ref(path, data)})
    payload = {"record_type": "observation", "episode_id": "episode", "task_id": "task", "run_id": "run", "problem_id": "problem",
               "input_group_id": "group", "held_out_role": "training", "generating_agent": "owner", "predecessor": None, "hypothesis": None,
               "inputs": listed, "patch": "not-applicable",
               "workspace": {"scope": "declared-input-artifacts", "content_hash": ident(
                   "evidence-artifact-closure/v1", {path: bind(data) for _source, path, data in inputs})},
               "environment": "not-applicable", "dependencies": "not-applicable", "container": "not-applicable", "tool": tool, "model": model,
               "parameters": {}, "seed": "unknown", "started_at": started, "finished_at": finished, "outputs": [ref("out.txt", b"o")],
               "logs": [ref("log.txt", b"l")], "outcome": "passed", "units": {}, "warnings": [], "limits": [], "verification_scope": scope,
               "temporal": {"mode": mode, "cutoff": cutoff, "limitations": []}}
    apply(edits, "payload", payload)
    record_id = ident("evidence-execution-record/v1", payload)
    receipt = {"record_type": "verification-receipt", "target_record_id": record_id, "episode_id": "episode", "task_id": "task", "run_id": "run",
               "evaluator": "judge", "scope": copy.deepcopy(scope), "started_at": finished, "finished_at": finished, "outcome": "passed",
               "assertions": [{"check_id": "c1", "outcome": "passed", "expected": "x", "actual": "x", "comparison": "equal"}],
               "counts": {"failed": 0, "inconclusive": 0, "passed": 1, "skipped": 0}, "logs": [ref("log.txt", b"l")], "warnings": [], "limits": []}
    receipt_id = ident("evidence-verification-receipt/v1", receipt)
    roles = {"tool.txt": "tool", "log.txt": "log", "suite.txt": "suite", "out.txt": "output"}
    roles.update({path: "input" for _source, path, _data in inputs})
    record = {"schema_version": "execution-evidence/v1", "profile": "execution_evidence/v1", "source_id": source_id,
              "selected_record_id": record_id, "selected_receipt_id": receipt_id,
              "artifacts": [{"path": path, **bind(data), "role": roles[path]} for path, data in sorted(child.items())],
              "records": [sign(payload, "generator", "owner", generator_issued)],
              "receipts": [sign(receipt, "evaluator", "judge", evaluator_issued)]}
    evidence = {"execution-record.json": canon(record), **child}
    desc = descriptor(source_id, sorted(source["source_revision"] for source, _path, _data in inputs), source_clock(published), "evidence")
    if desc_edit:
        desc_edit(desc)
    source, files = make_source(source_id, {"evidence/" + path: data for path, data in evidence.items()}, desc, observed, edits)
    return source, files, payload, record


def nested(middle=None, middle_desc=None, link_data=False, top_current=False, **edits):
    """Three source revisions: data, a run over the data, and a run over that run's output; as an input context holds them."""
    data_source, data_files = make_source("src:data", {"data.txt": b"d"}, descriptor("src:data", [], source_clock("2026-03-10T00:00:00Z")), "2026-03-20T00:00:00Z", {})
    middle, middle_files, _payload, _record = make_run(
        "run:middle", [(data_source, "data.txt", b"d")],
        desc_edit=middle_desc, **{"started": "2026-08-01T00:00:00Z", "finished": "2026-08-01T00:10:00Z", "generator_issued": "2026-08-01T00:20:00Z", "evaluator_issued": "2026-08-01T00:30:00Z", "mode": "current", "cutoff": None,
           "published": "2026-08-01T01:00:00Z", "observed": "2026-08-02T00:00:00Z", **(middle or {})})
    top, top_files, payload, _record = make_run(
        "run:top", [(middle, "middle-out.txt", b"o")], started="2026-09-01T00:00:00Z", finished="2026-09-01T00:10:00Z",
        generator_issued="2026-09-01T00:20:00Z", evaluator_issued="2026-09-01T00:30:00Z", mode="current" if top_current else "historical-audit", cutoff=None if top_current else INPUT_CUTOFF,
        published="2026-09-01T00:30:00Z", observed="2026-09-01T01:00:00Z",
        desc_edit=(lambda desc: desc.update(parents=sorted([*desc["parents"], data_source["source_revision"]]))) if link_data else None, **edits)
    return [data_source, middle, top], {data_source["source_revision"]: data_files, middle["source_revision"]: middle_files, top["source_revision"]: top_files}


def nested_world(version=3, *, temporal=False, mode="audit", middle=None, middle_desc=None, link_data=False, top_current=False, bundle_edits=None, **edits):
    """The three revisions of ``nested`` as a complete snapshot that selects the top run."""
    sources, files = nested(middle=middle, middle_desc=middle_desc, link_data=link_data, top_current=top_current, **edits)
    top = sources[2]
    record = json.loads(files[top["source_revision"]]["evidence/execution-record.json"])
    payload = record["records"][0]["payload"]
    example = {"source_revision": top["source_revision"], "record_id": record["selected_record_id"], "receipt_id": record["selected_receipt_id"],
               "label": "positive", "outcome": "passed", "episode_id": "episode", "task_id": "task", "run_id": "run", "problem_id": "problem",
               "input_group_id": "group", "held_out_role": payload["held_out_role"]}
    world = package(version, sources, files, [example], temporal=temporal, mode=mode, edits={"policy": NO_ARCHIVE, **(bundle_edits or {})})
    world.update(child=top, selected=[top["source_revision"]])
    return world


# ============================================================================= vectors
INVALID = "stem.SnapshotInvalid"
D1, D2, D3 = dg("1"), dg("2"), dg("3")


def V(target, slug, args=(), kwargs=None):
    CASES.value(target, slug, args=list(args), kwargs=kwargs)


def R(target, slug, reason, guard, args=(), kwargs=None, **options):
    CASES.refusal(target, slug, args=list(args), kwargs=kwargs, raises=INVALID, message=reason, guard=guard, **options)


def U(fragment, reason):
    CASES.unreached(fragment, reason)


for constant in ("SCHEMA", "MANIFEST_SCHEMA", "SELECTION_SCHEMA", "CONTRACT", "TEMPORAL_SCHEMA", "TEMPORAL_MANIFEST_SCHEMA",
                 "TEMPORAL_SELECTION_SCHEMA", "TEMPORAL_CONTRACT", "EXECUTION_SCHEMA", "EXECUTION_MANIFEST_SCHEMA",
                 "EXECUTION_CONTRACT", "PROFILE_SCHEMA", "PROFILE_MANIFEST_SCHEMA", "PROFILE_CONTRACT", "EXECUTION_PROFILES",
                 "BOUNDS", "OUTCOMES", "ROLES"):
    CASES.constant(constant)
CASES.exclude("SnapshotInvalid", "exception-class: every refusal vector of this stem raises it, and each records its attributes")

# ----------------------------------------------------------------------------- require
V("require", "true", [True, "reason"])
for slug, truthy in (("one", 1), ("text", "x"), ("non-empty-list", [0]), ("non-empty-dict", {"a": 0}), ("string-false", "False")):
    V("require", f"truthy-{slug}", [truthy, "reason"])
for slug, falsy in (("zero", 0), ):
    R("require", f"falsy-{slug}", "reason", "not condition", [falsy, "reason"])
R("require", "reason-is-the-message", "snapshot_other", "not condition", [False, "snapshot_other"])
R("require", "reason-is-kept-as-written", "Ünï\r\n\t\ud800", "not condition", [False, "Ünï\r\n\t\ud800"])
R("require", "keyword-arguments", "named", "not condition", kwargs={"condition": False, "reason": "named"})

# ----------------------------------------------------------------------------- canonical
for slug, value in (("empty-object", {}), ("empty-list", []), ("null", None), ("true", True), ("false", False), ("zero", 0),
                    ("text", "x"), ("integer", 12), ("negative-zero-float", -0.0), ("float", 1.5), ("float-integral", 1.0),
                    ("big-integer", 10 ** 30), ("exponent-float", 1e22), ("small-float", 1e-7),
                    ("keys-sorted", {"b": 1, "a": 2, "B": 3, "": 4}), ("nested-keys-sorted", {"z": {"b": 1, "a": [{"d": 1, "c": 2}]}}),
                    ("list-order-kept", [3, 1, 2]), ("tuple-as-list", (1, 2)), ("non-ascii-kept-raw", {"é": "ü€𐍈"}),
                    ("control-characters-escaped", "\r\n\t\x00\x1f\x7f"), ("quotes-and-backslash", 'a"b\\c/d'),
                    ("line-separators-raw", "  \x85"), ("integer-keys-become-text", {1: "a", 2: "b"}),
                    ("float-key", {1.5: 1}), ("bytes-free-nested", [[], {}, [[]]])):
    V("canonical", slug, [value])
V("canonical", "keyword-argument", kwargs={"value": {"a": 1}})
for slug, value, cause, message in (
        ("nan", float("nan"), "builtins.ValueError", "Out of range float values are not JSON compliant: nan"),
        ("infinity", float("inf"), "builtins.ValueError", "Out of range float values are not JSON compliant: inf"),
        ("negative-infinity", float("-inf"), "builtins.ValueError", "Out of range float values are not JSON compliant: -inf"),
        ("bytes", b"x", "builtins.TypeError", "Object of type bytes is not JSON serializable"),
        ("set", {1}, "builtins.TypeError", "Object of type set is not JSON serializable"),
        ("tuple-key", {(1, 2): 1}, "builtins.TypeError", "keys must be str, int, float, bool or None, not tuple"),
        ("mixed-keys-cannot-be-sorted", {"a": 1, 2: 2}, "builtins.TypeError", "'<' not supported between instances of 'int' and 'str'"),
        ("none-and-bool-keys", {True: 1, None: 2}, "builtins.TypeError", "'<' not supported between instances of 'NoneType' and 'bool'")):
    CASES.refusal("canonical", f"unserializable-{slug}", args=[value], raises=cause, message=message,
                  guard='(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\\n").encode()')
for slug, value, message in (
        ("lone-high-surrogate", "\ud800", "'utf-8' codec can't encode character '\\ud800' in position 1: surrogates not allowed"),
        ("lone-low-surrogate", {"k": "\udfff"}, "'utf-8' codec can't encode character '\\udfff' in position 6: surrogates not allowed"),
        ("surrogate-key", {"\ud800": 1}, "'utf-8' codec can't encode character '\\ud800' in position 2: surrogates not allowed")):
    CASES.refusal("canonical", f"unencodable-{slug}", args=[value], raises="builtins.UnicodeEncodeError", message=message,
                  guard='(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\\n").encode()')

# ----------------------------------------------------------------------------- identifier
for slug, domain, value in (("empty-domain", "", {}), ("plain", "evidence-test/v1", {"a": 1}), ("domain-is-separated-by-nul", "a", "b"),
                            ("domain-with-nul", "a\0b", "c"), ("non-ascii-domain", "dömäin/€", [1]), ("emoji-domain", "\U0001f600", None),
                            ("keys-sorted", "d", {"b": 1, "a": 2}), ("list-value", "d", [3, 2, 1]), ("non-ascii-value", "d", {"é": "ü"}),
                            ("crlf-domain", "d\r\n", {}), ("same-text-other-domain", "e", {"a": 1})):
    V("identifier", slug, [domain, value])
V("identifier", "keyword-arguments", kwargs={"domain": "d", "value": 1})
for slug, domain in (("lone-surrogate", "\ud800"), ("lone-low-surrogate", "x\udfff")):
    CASES.refusal("identifier", f"domain-{slug}", args=[domain, {}], raises="builtins.UnicodeEncodeError",
                  message=f"'utf-8' codec can't encode character '\\{'ud800' if domain == chr(0xd800) else 'udfff'}' in position {0 if domain == chr(0xd800) else 1}: surrogates not allowed",
                  guard="domain.encode()")
CASES.refusal("identifier", "domain-not-text", args=[None, {}], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'encode'", guard="domain.encode()")
CASES.refusal("identifier", "domain-bytes", args=[b"d", {}], raises="builtins.AttributeError",
              message="'bytes' object has no attribute 'encode'", guard="domain.encode()")
CASES.refusal("identifier", "value-nan", args=["d", float("nan")], raises="builtins.ValueError",
              message="Out of range float values are not JSON compliant: nan", guard="canonical(value)")
CASES.refusal("identifier", "value-bytes", args=["d", b"x"], raises="builtins.TypeError",
              message="Object of type bytes is not JSON serializable", guard="canonical(value)")
CASES.refusal("identifier", "value-surrogate", args=["d", "\ud800"], raises="builtins.UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\ud800' in position 1: surrogates not allowed", guard="canonical(value)")

# ----------------------------------------------------------------------------- binding
for slug, data in (("empty", b""), ("one-byte", b"a"), ("text", b"abc"), ("newline", b"\n"), ("crlf", b"\r\n"), ("tab", b"\t"),
                   ("nul", b"\0"), ("non-utf8", b"\xff\xfe"), ("utf8-text", "é€".encode()), ("surrogate-escape", b"\xed\xa0\x80"),
                   ("bytearray", bytearray(b"abc")), ("long", b"x" * 1000)):
    V("binding", slug, [data])
V("binding", "keyword-argument", kwargs={"data": b"a"})
for slug, data, message in (("text", "abc", "Strings must be encoded before hashing"), ("list", [1], "object supporting the buffer API required")):
    CASES.refusal("binding", f"not-bytes-{slug}", args=[data], raises="builtins.TypeError", message=message, guard="hashlib.sha256(data)")


# ----------------------------------------------------------------------------- document
def nest(levels, opener='{"a":', closer="}", leaf="{}"):
    """An object holding ``levels`` further containers inside the root object."""
    return (opener * levels + leaf + closer * levels).encode()


BYTE_BOUND = "snapshot_byte_bound_exceeded"
IS_BYTES = "isinstance(data, bytes)"
SIZE = "0 < len(data) <= maximum"
PARSE = 'raise SnapshotInvalid("snapshot_invalid_json") from exc'
for slug, data in (("empty-object", b"{}"), ("object", b'{"a":1,"b":[1,2,{"c":null}],"d":"x"}'), ("whitespace-around", b" \r\n\t{ }\r\n\t "),
                   ("whitespace-inside", b'{\r\n\t"a"\t:\r\n 1 }'), ("trailing-lf", b"{}\n"), ("non-ascii", '{"é":"€𐍈"}'.encode()),
                   ("escaped-surrogate-pair", b'{"a":"\\ud83d\\ude00"}'), ("escaped-slash", b'{"a\\/b":"\\u00e9"}'),
                   ("big-number", b'{"a":' + b"9" * 4300 + b"}"), ("exponent", b'{"a":1e2,"b":-0,"c":0.5}'),
                   ("same-key-in-two-objects", b'{"a":{"a":1},"b":{"a":2}}'), ("keys-keep-parse-order", b'{"b":1,"a":2}'),
                   ("depth-limit", nest(64)), ("list-depth-limit", b'{"a":' + b"[" * 63 + b"[]" + b"]" * 63 + b"}"),
                   ("nested-lists-and-objects", b'{"a":[{"b":[{"c":[]}]}]}'), ("large-integer-in-list", b'{"a":[' + b"1," * 50 + b"1]}")):
    V("document", slug, [data])
V("document", "keyword-argument", kwargs={"data": b"{}"})
V("document", "at-the-size-limit", [b"{}"], {"maximum": 2})
V("document", "below-the-size-limit", [b"{ }"], {"maximum": 10})
V("document", "limit-is-positional", [b"{}", 2])
V("document", "limit-one-byte-more-than-needed", [b"{}\n"], {"maximum": 3})
R("document", "one-byte-over-the-limit", BYTE_BOUND, SIZE, [b"{} "], {"maximum": 2})
R("document", "one-byte-over-the-limit-positional", BYTE_BOUND, SIZE, [b"{}\n", 2])
R("document", "limit-zero", BYTE_BOUND, SIZE, [b"{}"], {"maximum": 0})
R("document", "negative-limit", BYTE_BOUND, SIZE, [b"{}"], {"maximum": -1})
R("document", "empty-input", BYTE_BOUND, SIZE, [b""])
R("document", "empty-input-with-a-large-limit", BYTE_BOUND, SIZE, [b""], {"maximum": 10})
for slug, data in (("none", None), ):
    R("document", f"not-bytes-{slug}", BYTE_BOUND, IS_BYTES, [data])
R("document", "duplicate-key", "snapshot_duplicate_json_key", ("key not in result", 1), [b'{"a":1,"a":2}'])
NONFINITE = 'raise SnapshotInvalid("snapshot_nonfinite_number")'
for slug, text in (("nan", b'{"a":NaN}'), ):
    R("document", f"nonfinite-{slug}", "snapshot_nonfinite_number", NONFINITE, [text])
for slug, data in (("list", b"[]"), ):
    R("document", f"not-an-object-{slug}", "snapshot_object_required", "isinstance(result, dict)", [data])
INVALID_JSON = "snapshot_invalid_json"
R("document", "number-too-large-for-a-float", INVALID_JSON, PARSE, [b'{"a":1e999}'])
R("document", "integer-over-the-conversion-limit", INVALID_JSON, PARSE, [b'{"a":' + b"9" * 4301 + b"}"])
STRUCTURE = "snapshot_document_structure_bound_exceeded"
R("document", "depth-one-past-the-limit", STRUCTURE, "depth <= 64", [nest(65)])
R("document", "list-depth-one-past-the-limit", STRUCTURE, "depth <= 64", [b'{"a":' + b"[" * 64 + b"[]" + b"]" * 64 + b"}"])
R("document", "depth-far-past-the-limit", STRUCTURE, "depth <= 64", [nest(200)])


# The structure bound counts every value of the document, the root and each container included. A flat list of one-digit
# numbers is the smallest input per counted value: the root object and the list are two, each number one more.
NODE_BOUND = 250_000


def flat(nodes, first=b"0"):
    """A document of exactly ``nodes`` counted values whose first list element is ``first``."""
    return b'{"a":[' + first + b",0" * (nodes - 3) + b"]}"


# A lone surrogate cannot be written out by ``canonical``, which runs only after the whole structure has been counted:
# the refusal's reason shows that a document of exactly the bound was counted through to its end.
R("document", "values-at-the-limit-are-counted-to-the-end", INVALID_JSON, "canonical(result)", [flat(NODE_BOUND, b'"\\ud800"')])
R("document", "values-one-past-the-limit", STRUCTURE, "visited <= 250000", [flat(NODE_BOUND + 1)])
# Far past the depth the parser itself runs out of stack; that is reported as invalid JSON, not as a bound.
R("document", "parser-recursion-lists", INVALID_JSON, PARSE, [b'{"a":' + b"[" * 150_000])

# ----------------------------------------------------------------------------- fields
FIELDS = "isinstance(value, dict) and value.keys() == expected"
OBJECT = "snapshot_object_fields_invalid"
V("fields", "exact-keys", [{"a": 1, "b": 2}, {"a", "b"}])
V("fields", "key-order-does-not-matter", [{"b": 2, "a": 1}, {"a", "b"}])
V("fields", "empty", [{}, set()])
V("fields", "frozenset-expected", [{"a": 1}, frozenset({"a"})])
V("fields", "values-are-not-looked-at", [{"a": None}, {"a"}])
V("fields", "keyword-arguments", kwargs={"value": {"a": 1}, "expected": {"a"}})
for slug, value, expected in (("expected-as-list-never-equals-keys", {"a": 1}, ["a"]), ("expected-as-tuple", {"a": 1}, ("a",)), ("integer", 1, set()),
                              ):
    R("fields", slug, OBJECT, FIELDS, [value, expected])

# ----------------------------------------------------------------------------- items
LIST_BOUND = "snapshot_list_bound_exceeded"
ITEMS = "isinstance(value, list) and minimum <= len(value) <= maximum"
V("items", "empty-default-bounds", [[]])
V("items", "default-maximum", [[0] * 256])
V("items", "one-item", [[7]])
V("items", "keeps-the-same-list", [[3, 1, 2]])
V("items", "explicit-maximum-at-the-limit", [[1, 2, 3], 3])
V("items", "explicit-minimum-at-the-limit", [[1, 2], 5, 2])
V("items", "both-bounds-equal", [[1], 1, 1])
V("items", "keyword-arguments", kwargs={"value": [1], "maximum": 1, "minimum": 1})
V("items", "items-are-not-looked-at", [[None, {}, "x", [[]]], 4])
V("items", "zero-maximum-empty", [[], 0])
R("items", "default-maximum-plus-one", LIST_BOUND, ITEMS, [[0] * 257])
R("items", "explicit-maximum-plus-one", LIST_BOUND, ITEMS, [[1, 2, 3, 4], 3])
R("items", "explicit-minimum-minus-one", LIST_BOUND, ITEMS, [[1], 5, 2])
R("items", "empty-below-a-minimum", LIST_BOUND, ITEMS, [[], 5, 1])
R("items", "zero-maximum-one-item", LIST_BOUND, ITEMS, [[1], 0])
R("items", "minimum-above-maximum", LIST_BOUND, ITEMS, [[1, 2], 1, 2])
R("items", "negative-maximum", LIST_BOUND, ITEMS, [[], -1])

# ----------------------------------------------------------------------------- name
IDENTITY = "snapshot_identity_invalid"
NAME_RE = 're.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:@/-]{0,255}", value)'
NAME_TYPE = ("isinstance(value, str)", 1)
for slug, text in (("one-letter", "a"), ("one-digit", "0"), ("upper", "A"), ("mixed", "Ab9"), ("separators", "a.b_c:d@e/f-g"),
                   ("ends-with-separators", "a.-/:@_"), ("longest", "a" * 256), ("longest-with-separators", "a" + "-" * 255),
                   ("digits-first", "9z"), ("slashes", "a//b"), ("looks-like-a-path", "evidence/run:1@2.0")):
    V("name", slug, [text])
V("name", "keyword-argument", kwargs={"value": "a"})
for slug, text in (("one-over-the-longest", "a" * 257), ("far-over-the-longest", "a" * 1000), ("leading-underscore", "_a"), ("equals", "a=b"), ):
    R("name", f"pattern-{slug}", IDENTITY, NAME_RE, [text])
for slug, value in (("true", True),
                    ):
    R("name", f"not-text-{slug}", IDENTITY, NAME_TYPE, [value])

# ----------------------------------------------------------------------------- digest
DIGEST_INVALID = "snapshot_digest_invalid"
DIGEST_RE = 're.fullmatch(r"sha256:[0-9a-f]{64}", value)'
DIGEST_TYPE = ("isinstance(value, str)", 2)
for slug, text in (("zeros", dg("0")), ("nines", dg("9")), ("letters", dg("f")), ("mixed", "sha256:" + "0123456789abcdef" * 4)):
    V("digest", slug, [text])
V("digest", "keyword-argument", kwargs={"value": dg("a")})
for slug, text in (("short", "sha256:" + "a" * 63),
                   ("space-before", " sha256:" + "a" * 64), ):
    R("digest", f"pattern-{slug}", DIGEST_INVALID, DIGEST_RE, [text])
for slug, value in (("path-object", Path(dg("a"))),):
    R("digest", f"not-text-{slug}", DIGEST_INVALID, DIGEST_TYPE, [value])

# ----------------------------------------------------------------------------- instant
TIMESTAMP = "snapshot_timestamp_invalid"
TS_TYPE = ("isinstance(value, str)", 3)
TS_LENGTH = ("len(value) <= 40", 1)
TS_RE = ('re.fullmatch(\n        r"\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}(?:\\.\\d{1,6})?(?:Z|[+-]\\d{2}:\\d{2})", value)')
TS_PARSE = 'raise SnapshotInvalid("snapshot_timestamp_invalid") from exc'
for slug, text in (("zulu", "2026-01-02T03:04:05Z"), ("fraction-one-digit", "2026-01-02T03:04:05.5Z"), ("fraction-six-digits", "2026-01-02T03:04:05.123456Z"),
                   ("offset-zero", "2026-01-02T03:04:05+00:00"), ("offset-negative-zero", "2026-01-02T03:04:05-00:00"),
                   ("offset-positive", "2026-01-02T03:04:05+05:30"), ("offset-negative", "2026-01-02T03:04:05-08:00"),
                   ("offset-moves-the-day", "2026-01-01T00:30:00+01:00"), ("offset-with-fraction", "2026-01-02T03:04:05.000001+05:30"),
                   ("leap-day", "2024-02-29T12:00:00Z"), ("earliest", "0001-01-01T00:00:00Z"), ("latest", "9999-12-31T23:59:59.999999Z"),
                   ("latest-moved-back", "9999-12-31T23:59:59+01:00"), ("earliest-moved-forward", "0001-01-01T00:00:00-01:00"),
                   ("longest-form", "2026-01-02T03:04:05.123456+05:30"), ("midnight", "2026-01-01T00:00:00Z")):
    V("instant", slug, [text])
# The parser of this interpreter takes hour 24 and offset minutes up to 60.
V("instant", "hour-twenty-four-is-next-midnight", ["2026-01-02T24:00:00Z"])
V("instant", "offset-minute-sixty", ["2026-01-02T03:04:05+01:60"])
V("instant", "keyword-argument", kwargs={"value": "2026-01-02T03:04:05Z"})
for slug, text in (("seven-fraction-digits", "2026-01-02T03:04:05.1234567Z"), ):
    R("instant", f"pattern-{slug}", TIMESTAMP, TS_RE, [text])
# The pattern is shorter than 41 characters whatever it matches, so a longer text is refused by both checks.
for slug, text in (("forty-one-characters", "2026-01-02T03:04:05.123456Z" + " " * 14), ):
    R("instant", f"length-{slug}", TIMESTAMP, TS_LENGTH, [text], backstop=TS_RE)
for slug, value in (("none", None), ):
    R("instant", f"not-text-{slug}", TIMESTAMP, TS_TYPE, [value])
# The pattern takes any decimal digit and any day of a month; the parser refuses what is not a time.
for slug, text in (("day-zero", "2026-01-00T03:04:05Z"),
                   ):
    R("instant", f"parser-{slug}", TIMESTAMP, TS_PARSE, [text])
# A time that leaves the years 1 to 9999 when it is converted to UTC is refused like any other invalid time.
for slug, text in (("first", "0001-01-01T00:00:00+00:01"), ("last", "9999-12-31T23:59:59-00:01")):
    R("instant", f"out-of-range-in-utc-{slug}", TIMESTAMP, 'datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)', [text])

# ----------------------------------------------------------------------------- path_name
PATH = "snapshot_path_invalid"
PATH_TYPE = ("isinstance(value, str)", 4)
PATH_LENGTH = "0 < len(value) <= 4096"
PATH_PARTS = "len(parts) <= 33"
PATH_PART = ('part and not part.startswith(".") and not part.endswith((".", " "))\n                and not any(c in part for c in \'\\\\:<>"|?*\')\n'
             '                and not any(ord(c) < 32 or ord(c) == 127 for c in part)\n'
             '                and not re.fullmatch(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\\..*)?", part)')
for slug, text in (("one-letter", "a"), ("two-parts", "a/b"), ("extension", "a.b"), ("dash-and-underscore", "a-b_c"), ("space-inside", "a b"),
                   ("leading-space", " a"), ("non-ascii", "é/€"), ("c1-control", "a\x80b"), ("line-separator", "a b"),
                   ("reserved-prefix-without-separator", "conx"), ("reserved-with-suffix", "con-1"), ("com-zero", "com0"), ("lpt-zero", "lpt0"),
                   ("com-ten", "com10"), ("reserved-inside-a-longer-name", "xcon"), ("reserved-as-a-directory-suffix", "dir/xnul"),
                   ("single-dot-inside", "a.b.c"), ("dot-dot-inside", "a..b"), ("longest", "a" * 4096), ("most-parts", "a/" * 32 + "a"),
                   ("fullwidth-reserved-name", "ＣＯＮ"), ("leading-dash", "-a"), ("tilde", "a~1"), ("exclamation", "a!b"),
                   ("hash-and-percent", "#a%b")):
    V("path_name", slug, [text])
V("path_name", "keyword-argument", kwargs={"value": "a/b"})
for slug, text in (("one-over-the-longest", "a" * 4097), ("far-over-the-longest", "a" * 5000)):
    R("path_name", f"length-{slug}", PATH, PATH_LENGTH, [text])
R("path_name", "empty", PATH, PATH_LENGTH, [""], backstop=PATH_PART)
for slug, value in (("none", None), ):
    R("path_name", f"not-text-{slug}", PATH, PATH_TYPE, [value])
R("path_name", "parts-one-over", PATH, PATH_PARTS, ["a/" * 33 + "a"])
for slug, text in (("only-a-slash", "/"),
                   ("leading-dot", ".a"), ("trailing-dot", "a."), ("trailing-space", "a "),
                   ("pipe", "a|b"), ("unit-separator", "a\x1fb"), ("delete", "a\x7fb"),
                   ("reserved-lpt-nine", "LPT9.log"), ):
    R("path_name", f"part-{slug}", PATH, PATH_PART, [text])

# ----------------------------------------------------------------------------- unique
DUPLICATE = "snapshot_duplicate_identity"
V("unique", "empty", [[]])
V("unique", "names-in-order", [["b", "a", "c"]])
V("unique", "case-distinguishes-names", [["a", "A"]])
V("unique", "explicit-bounds", [["a", "b"]], {"maximum": 2, "minimum": 2})
V("unique", "at-the-default-maximum", [[f"n{i}" for i in range(256)]])
V("unique", "keyword-arguments", kwargs={"value": ["a"], "maximum": 1, "minimum": 1})
R("unique", "duplicate", DUPLICATE, "len(result) == len(set(result))", [["a", "b", "a"]])
R("unique", "duplicate-at-the-default-maximum", DUPLICATE, "len(result) == len(set(result))", [[f"n{i % 255}" for i in range(256)]])
R("unique", "over-the-default-maximum", LIST_BOUND, "items(value, maximum, minimum)", [[f"n{i}" for i in range(257)]])
R("unique", "over-an-explicit-maximum", LIST_BOUND, "items(value, maximum, minimum)", [["a", "b"]], {"maximum": 1})
R("unique", "under-an-explicit-minimum", LIST_BOUND, "items(value, maximum, minimum)", [[]], {"minimum": 1})
R("unique", "not-a-list", LIST_BOUND, "items(value, maximum, minimum)", [("a",)])
R("unique", "bad-name-before-the-duplicate", IDENTITY, "validator(item)", [["a", "a", ""]])
R("unique", "bound-before-the-names", LIST_BOUND, "items(value, maximum, minimum)", [["", ""]], {"maximum": 1})

# ----------------------------------------------------------------------------- selection
SELECTION = {"schema_version": "evidence-snapshot-selection/v1", "source_revisions": [D1], "include_negative_examples": False,
             "purpose": "purpose", "consumer": "consumer"}
TEMPORAL_SELECTION = {**SELECTION, "schema_version": "evidence-snapshot-selection/v2",
                      "temporal": {"mode": "historical-audit", "cutoff": "2026-09-01T12:00:00Z", "checkpoint": D3}}


def revisions(count):
    return ["sha256:" + format(index, "064x") for index in range(count)]


SELECTION_FIELDS = ('fields(value, {"schema_version", "source_revisions", "include_negative_examples", "purpose", "consumer"}\n'
                    '           | ({"temporal"} if temporal else set()))')
V("selection", "version-one", [SELECTION])
V("selection", "version-one-with-negative-examples", [{**SELECTION, "include_negative_examples": True}])
V("selection", "revisions-are-returned-sorted", [{**SELECTION, "source_revisions": [D3, D1, D2]}])
V("selection", "temporal-audit", [TEMPORAL_SELECTION])
V("selection", "temporal-available", [{**TEMPORAL_SELECTION, "temporal": {**TEMPORAL_SELECTION["temporal"], "mode": "historical-available"}}])
V("selection", "temporal-revisions-sorted", [{**TEMPORAL_SELECTION, "source_revisions": [D2, D1]}])
V("selection", "at-the-revision-limit", [{**SELECTION, "source_revisions": revisions(32)[::-1]}])
V("selection", "names-with-separators", [{**SELECTION, "purpose": "a.b:c@d/e-f", "consumer": "9" * 256}])
V("selection", "keyword-argument", kwargs={"value": SELECTION})
R("selection", "one-revision-over-the-limit", LIST_BOUND, 'unique(value["source_revisions"], digest, BOUNDS["selected_revisions"], 1)',
  [{**SELECTION, "source_revisions": revisions(33)}])
R("selection", "no-revisions", LIST_BOUND, 'unique(value["source_revisions"], digest, BOUNDS["selected_revisions"], 1)',
  [{**SELECTION, "source_revisions": []}])
R("selection", "duplicate-revision", DUPLICATE, 'unique(value["source_revisions"], digest, BOUNDS["selected_revisions"], 1)',
  [{**SELECTION, "source_revisions": [D1, D2, D1]}])
R("selection", "revision-not-a-digest", DIGEST_INVALID, 'unique(value["source_revisions"], digest, BOUNDS["selected_revisions"], 1)',
  [{**SELECTION, "source_revisions": [D1, "sha256:abc"]}])
R("selection", "purpose-invalid", IDENTITY, 'name(value["purpose"])', [{**SELECTION, "purpose": "a b"}])
R("selection", "consumer-invalid", IDENTITY, 'name(value["consumer"])', [{**SELECTION, "consumer": ""}])
R("selection", "revisions-before-purpose", LIST_BOUND, 'unique(value["source_revisions"], digest, BOUNDS["selected_revisions"], 1)',
  [{**SELECTION, "source_revisions": [], "purpose": ""}])
UNSUPPORTED = "snapshot_selection_unsupported"
CASES.refusal("selection", "schema-unhashable", args=[{**SELECTION, "schema_version": ["evidence-snapshot-selection/v1"]}],
              raises="builtins.TypeError", message="cannot use 'list' as a set element (unhashable type: 'list')",
              guard='value["schema_version"] in {SELECTION_SCHEMA, TEMPORAL_SELECTION_SCHEMA}')
for slug, flag in (("one", 1), ):
    R("selection", f"negative-flag-{slug}", UNSUPPORTED, 'type(value["include_negative_examples"]) is bool', [{**SELECTION, "include_negative_examples": flag}])
R("selection", "fields-before-schema", OBJECT, SELECTION_FIELDS, [{**SELECTION, "schema_version": "x", "extra": 1}])
R("selection", "schema-before-revisions", UNSUPPORTED, 'value["schema_version"] in {SELECTION_SCHEMA, TEMPORAL_SELECTION_SCHEMA}',
  [{**SELECTION, "schema_version": "x", "source_revisions": []}])
R("selection", "temporal-mode-unsupported", "snapshot_temporal_mode_unsupported", 'settings["mode"] in {"historical-audit", "historical-available"}',
  [{**TEMPORAL_SELECTION, "temporal": {**TEMPORAL_SELECTION["temporal"], "mode": "current"}}])
CASES.refusal("selection", "temporal-mode-unhashable", args=[{**TEMPORAL_SELECTION, "temporal": {**TEMPORAL_SELECTION["temporal"], "mode": ["historical-audit"]}}],
              raises="builtins.TypeError", message="cannot use 'list' as a set element (unhashable type: 'list')",
              guard='settings["mode"] in {"historical-audit", "historical-available"}')
for slug, temporal in (("none", None),):
    R("selection", f"temporal-fields-{slug}", OBJECT, 'fields(value["temporal"], {"mode", "cutoff", "checkpoint"})', [{**TEMPORAL_SELECTION, "temporal": temporal}])
R("selection", "temporal-mode-before-cutoff", "snapshot_temporal_mode_unsupported", 'settings["mode"] in {"historical-audit", "historical-available"}',
  [{**TEMPORAL_SELECTION, "temporal": {"mode": "x", "cutoff": "x", "checkpoint": "x"}}])
R("selection", "temporal-cutoff-before-checkpoint", TIMESTAMP, ('instant(settings["cutoff"])', 1),
  [{**TEMPORAL_SELECTION, "temporal": {**TEMPORAL_SELECTION["temporal"], "cutoff": "x", "checkpoint": "x"}}])
R("selection", "temporal-before-revisions", DIGEST_INVALID, 'digest(settings["checkpoint"])',
  [{**TEMPORAL_SELECTION, "temporal": {**TEMPORAL_SELECTION["temporal"], "checkpoint": "x"}, "source_revisions": []}])

# ----------------------------------------------------------------------------- public_policy
PUBLIC_VALUES = {
    "full": POLICY,
    "one-principal": {**POLICY, "principals": {"owner": POLICY["principals"]["owner"]}},
    "key-ids-are-sorted": {**POLICY, "principals": {"p": {"controller": "c", "roles": ["usage"], "keys": {"z": "aa" * 32, "a": "bb" * 32, "m": "cc" * 32}}}},
    "principals-moved-last": {"principals": {"p": {"controller": "c", "roles": ["usage", "generator"], "keys": {"k": "aa" * 32}}}, "policy_id": "t",
                              "revoked_keys": ["k"]},
    "extra-keys-are-kept": {**POLICY, "strict_workspaces": {"x": 1}, "principals": {}},
    "no-principals": {"principals": {}},
    "empty-policy-with-principals": {"principals": {"p": {"controller": "c", "roles": [], "keys": {}}}},
    "roles-keep-their-order": {"principals": {"p": {"controller": "c", "roles": ["scrubber", "generator", "usage"], "keys": {"k": "dd" * 32}}}},
    "secrets-are-dropped": {"principals": {"p": {"controller": "c", "roles": [], "keys": {"k": "SECRET"}, "extra": "ignored"}}},
    "principal-order-kept": {"principals": {"b": {"controller": "c", "roles": [], "keys": {}}, "a": {"controller": "c", "roles": [], "keys": {}}}},
}
for slug, policy in PUBLIC_VALUES.items():
    V("public_policy", slug, [policy])
V("public_policy", "keyword-argument", kwargs={"policy": {"principals": {}}})
KEY_ERROR = "builtins.KeyError"
CASES.refusal("public_policy", "no-principals-key", args=[{"policy_id": "t"}], raises=KEY_ERROR, message="'principals'", guard=('policy["principals"].items()', 1))
CASES.refusal("public_policy", "principal-without-controller", args=[{"principals": {"p": {"roles": [], "keys": {}}}}], raises=KEY_ERROR,
              message="'controller'", guard=('settings["controller"]', 1))
CASES.refusal("public_policy", "principal-without-roles", args=[{"principals": {"p": {"controller": "c", "keys": {}}}}], raises=KEY_ERROR,
              message="'roles'", guard=('settings["roles"]', 1))
CASES.refusal("public_policy", "principal-without-keys", args=[{"principals": {"p": {"controller": "c", "roles": []}}}], raises=KEY_ERROR,
              message="'keys'", guard=('settings["keys"]', 1))
CASES.refusal("public_policy", "keys-not-iterable", args=[{"principals": {"p": {"controller": "c", "roles": [], "keys": None}}}],
              raises="builtins.TypeError", message="'NoneType' object is not iterable", guard='sorted(settings["keys"])')
CASES.refusal("public_policy", "keys-of-mixed-types", args=[{"principals": {"p": {"controller": "c", "roles": [], "keys": [1, "a"]}}}],
              raises="builtins.TypeError", message="'<' not supported between instances of 'str' and 'int'", guard='sorted(settings["keys"])')
CASES.refusal("public_policy", "principals-not-an-object", args=[{"principals": []}], raises="builtins.AttributeError",
              message="'list' object has no attribute 'items'", guard=('policy["principals"].items()', 1))
CASES.refusal("public_policy", "policy-not-an-object", args=[[]], raises="builtins.AttributeError",
              message="'list' object has no attribute 'items'", guard="policy.items()")
CASES.refusal("public_policy", "policy-none", args=[None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'items'", guard="policy.items()")

# ----------------------------------------------------------------------------- trust_policy
TRUST_DOCUMENT = ('fields(document(raw, 1024 * 1024), {\n        "schema_version", "policy_id", "policy_revision", "not_before", "expires_at",\n'
                  '        "principals", "revoked_keys", "revoked_envelopes",\n    })')


def trust(**changes):
    return canon({**POLICY, **changes})


def principals(count, **settings):
    return {f"p{index:03d}": {"controller": "c", "roles": ["usage"], "keys": {f"k{index:03d}": format(index + 1, "064x")}, **settings}
            for index in range(count)}


def one(**settings):
    return {"principals": {"p": {"controller": "c", "roles": ["usage"], "keys": {"k": "11" * 32}, **settings}}}


def short_names(count):
    alphabet = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    names = list(alphabet) + [a + b for a in alphabet for b in alphabet]
    names += [a + b + c for a in alphabet for b in alphabet for c in alphabet[:2]]
    return names[:count]


V("trust_policy", "valid", [trust_bytes()])
V("trust_policy", "keyword-argument", kwargs={"raw": trust_bytes()})
V("trust_policy", "key-lengths", [trust(principals={"p": {"controller": "c", "roles": ["usage"], "keys": {
    "a": "11" * 32, "b": "22" * 64, "c": "33" * 33}}})])
V("trust_policy", "same-secret-same-controller", [trust(principals={"p": {"controller": "c", "roles": ["usage"], "keys": {"a": "11" * 32}},
                                                                    "q": {"controller": "c", "roles": ["scrubber"], "keys": {"b": "11" * 32}}})])
V("trust_policy", "same-secret-twice-for-one-principal", [trust(principals={"p": {"controller": "c", "roles": ["usage"], "keys": {
    "a": "11" * 32, "b": "11" * 32}}})])
V("trust_policy", "revocations", [trust(revoked_keys=["old", "older"], revoked_envelopes=[D1, D2])])
V("trust_policy", "thirty-two-keys", [trust(principals={"p": {"controller": "c", "roles": ["usage"], "keys": {
    f"k{i:02d}": format(i + 1, "064x") for i in range(32)}}})])
V("trust_policy", "all-seven-roles", [trust(principals={"p": {"controller": "c", "keys": {"k": "11" * 32}, "roles": [
    "generator", "evaluator", "usage", "scrubber", "assessment", "availability", "revocation"]}})])
V("trust_policy", "at-the-principal-limit", [trust(principals=principals(128))])
V("trust_policy", "at-the-revoked-key-limit", [trust(revoked_keys=short_names(4096))])
V("trust_policy", "validity-one-second", [trust(not_before="2026-01-01T00:00:00Z", expires_at="2026-01-01T00:00:01Z")])
V("trust_policy", "validity-offsets", [trust(not_before="2026-01-01T01:00:00+01:00", expires_at="2026-01-01T00:00:01Z")])
INTERVAL = "snapshot_trust_interval_invalid"
for slug, raw, reason in (("not-json", b"{", INVALID_JSON), ("list", b"[]", "snapshot_object_required"),
                          ("duplicate-key", b'{"a":1,"a":2}', "snapshot_duplicate_json_key"), ("nan", b'{"a":NaN}', "snapshot_nonfinite_number")):
    R("trust_policy", f"document-{slug}", reason, "document(raw, 1024 * 1024)", [raw])
R("trust_policy", "not-bytes", BYTE_BOUND, "document(raw, 1024 * 1024)", ["{}"])
for slug, raw in (("empty-object", b"{}"), ):
    R("trust_policy", f"fields-{slug}", OBJECT, TRUST_DOCUMENT, [raw])
for slug, version in (("none", None), ):
    R("trust_policy", f"schema-{slug}", "snapshot_trust_unsupported", 'policy["schema_version"] == "evidence-trust-policy/v1"', [trust(schema_version=version)])
R("trust_policy", "policy-id-not-text", IDENTITY, 'name(policy["policy_id"])', [trust(policy_id=1)])
R("trust_policy", "policy-revision-invalid", IDENTITY, 'name(policy["policy_revision"])', [trust(policy_revision="")])
R("trust_policy", "not-before-invalid", TIMESTAMP, ('instant(policy["not_before"])', 1), [trust(not_before="2026-01-01")])
R("trust_policy", "expires-invalid", TIMESTAMP, ('instant(policy["expires_at"])', 1), [trust(expires_at="soon")])
for slug, before, after in (("equal", "2026-06-01T00:00:00Z", "2026-06-01T00:00:00Z"), ("equal-across-offsets", "2026-06-01T01:00:00+01:00", "2026-06-01T00:00:00Z")):
    R("trust_policy", f"interval-{slug}", INTERVAL, 'instant(policy["not_before"]) < instant(policy["expires_at"])', [trust(not_before=before, expires_at=after)])
PRINCIPALS = "snapshot_principals_invalid"
R("trust_policy", "principals-one-over-the-limit", PRINCIPALS, "1 <= len(policy[\"principals\"]) <= 128", [trust(principals=principals(129))])
R("trust_policy", "principals-empty", PRINCIPALS, "1 <= len(policy[\"principals\"]) <= 128", [trust(principals={})])
for slug, value in (("text", "p"), ):
    R("trust_policy", f"principals-{slug}", PRINCIPALS, 'isinstance(policy["principals"], dict)', [trust(principals=value)])
R("trust_policy", "principal-name-invalid", IDENTITY, "name(principal)", [trust(principals={"a b": one()["principals"]["p"]})])
for slug, settings in (("none", None),):
    R("trust_policy", f"settings-{slug}", OBJECT, 'fields(settings, {"controller", "roles", "keys"})', [trust(principals={"p": settings})])
R("trust_policy", "controller-invalid", IDENTITY, 'name(settings["controller"])', [trust(**one(controller=""))])
ROLE = "snapshot_role_invalid"
R("trust_policy", "role-case", ROLE, 'set(unique(settings["roles"], maximum=len(ROLES), minimum=1)) <= ROLES', [trust(**one(roles=["Usage"]))])
R("trust_policy", "roles-eight", LIST_BOUND, 'unique(settings["roles"], maximum=len(ROLES), minimum=1)',
  [trust(**one(roles=["generator", "evaluator", "usage", "scrubber", "assessment", "availability", "revocation", "usage"]))])
R("trust_policy", "roles-repeated", DUPLICATE, 'unique(settings["roles"], maximum=len(ROLES), minimum=1)', [trust(**one(roles=["usage", "usage"]))])
R("trust_policy", "role-not-a-name", IDENTITY, 'unique(settings["roles"], maximum=len(ROLES), minimum=1)', [trust(**one(roles=["a b"]))])
KEYS = "snapshot_keys_invalid"
R("trust_policy", "keys-empty", KEYS, "1 <= len(settings[\"keys\"]) <= 32", [trust(**one(keys={}))])
R("trust_policy", "keys-one-over-the-limit", KEYS, "1 <= len(settings[\"keys\"]) <= 32",
  [trust(**one(keys={f"k{i:02d}": format(i + 1, "064x") for i in range(33)}))])
for slug, value in (("text", "k"),):
    R("trust_policy", f"keys-{slug}", KEYS, 'isinstance(settings["keys"], dict)', [trust(**one(keys=value))])
R("trust_policy", "key-name-invalid", IDENTITY, "name(key)", [trust(**one(keys={"a b": "11" * 32}))])
KEY = "snapshot_key_invalid"
R("trust_policy", "key-secret-not-text", KEY, "isinstance(secret, str)", [trust(**one(keys={"k": 1}))])
for slug, secret in (("short", "11" * 31), ("one-over-the-longest", "11" * 64 + "11"),
                     ):
    R("trust_policy", f"key-secret-{slug}", KEY, 're.fullmatch(r"[0-9a-f]{64,128}", secret)', [trust(**one(keys={"k": secret}))])
R("trust_policy", "key-secret-sixty-three", KEY, 're.fullmatch(r"[0-9a-f]{64,128}", secret)', [trust(**one(keys={"k": "1" * 63}))], backstop="len(secret) % 2 == 0")
R("trust_policy", "key-secret-odd-length", KEY, "len(secret) % 2 == 0", [trust(**one(keys={"k": "1" * 65}))])
R("trust_policy", "key-secret-shared-by-two-controllers", "snapshot_shared_controller_key", 'secret not in controllers or controllers[secret] == settings["controller"]',
  [trust(principals={"p": {"controller": "c", "roles": ["usage"], "keys": {"a": "11" * 32}},
                     "q": {"controller": "d", "roles": ["scrubber"], "keys": {"b": "11" * 32}}})])
R("trust_policy", "key-shape-before-sharing", KEY, "key not in keys",
  [trust(principals={"p": {"controller": "c", "roles": ["usage"], "keys": {"a": "11" * 32}},
                     "q": {"controller": "d", "roles": ["scrubber"], "keys": {"a": "11" * 32}}})])
R("trust_policy", "revoked-keys-one-over-the-limit", LIST_BOUND, 'unique(policy["revoked_keys"], maximum=4096)', [trust(revoked_keys=short_names(4097))])
R("trust_policy", "revoked-keys-repeated", DUPLICATE, 'unique(policy["revoked_keys"], maximum=4096)', [trust(revoked_keys=["a", "a"])])
R("trust_policy", "revoked-key-invalid", IDENTITY, 'unique(policy["revoked_keys"], maximum=4096)', [trust(revoked_keys=["a b"])])
R("trust_policy", "revoked-envelopes-repeated", DUPLICATE, 'unique(policy["revoked_envelopes"], digest, maximum=4096)', [trust(revoked_envelopes=[D1, D1])])
R("trust_policy", "revoked-envelope-not-a-digest", DIGEST_INVALID, 'unique(policy["revoked_envelopes"], digest, maximum=4096)', [trust(revoked_envelopes=["a"])])
R("trust_policy", "revoked-envelopes-not-a-list", LIST_BOUND, 'unique(policy["revoked_envelopes"], digest, maximum=4096)', [trust(revoked_envelopes={})])
R("trust_policy", "principals-checked-before-revocations", KEYS, "1 <= len(settings[\"keys\"]) <= 32", [trust(**one(keys={}), revoked_keys="a")])

# ----------------------------------------------------------------------------- authenticate
MINI = {"policy_id": "trust", "policy_revision": "1", "not_before": "2026-01-01T00:00:00Z", "expires_at": "2027-01-01T00:00:00Z",
        "principals": {"owner": {"controller": "ctl-owner", "roles": ["usage", "scrubber"], "keys": {"owner-key": SECRETS["owner-key"]}},
                       "judge": {"controller": "ctl-judge", "roles": ["evaluator"], "keys": {"judge-key": SECRETS["judge-key"]}}},
        "revoked_keys": [], "revoked_envelopes": []}
NOW = datetime(2026, 2, 15, tzinfo=UTC)
PAYLOAD = {"a": 1}
ISSUED, EXPIRES = "2026-02-01T00:00:00Z", "2026-03-01T00:00:00Z"


def envelope(payload=None, role="usage", principal="owner", issued=ISSUED, expires=EXPIRES, **changes):
    return sign(PAYLOAD if payload is None else payload, role, principal, issued, expires, **changes)


def tampered(item, **auth):
    return {"payload": item["payload"], "authentication": {**item["authentication"], **auth}}


def authenticate_with(item, role="usage", policy=MINI, clock=NOW):
    return [item, role, policy, clock]


def reissued(item, message_prefix=b"evidence-attestation/v1\0", only=None, secret=None):
    """The envelope's signature recomputed by hand over another message layout."""
    auth = {key: value for key, value in item["authentication"].items() if key != "signature"}
    message = message_prefix + canon(only if only is not None else {"payload": item["payload"], "authentication": auth})
    secret = secret or SECRETS[auth["key_id"]]
    return tampered(item, signature=hmac.new(bytes.fromhex(secret), message, hashlib.sha256).hexdigest())


ENV_FIELDS = 'fields(envelope, {"payload", "authentication"})'
AUTH_FIELDS = ('fields(envelope["authentication"], {"schema_version", "scheme", "principal", "key_id", "role",\n'
               '                                                "policy_id", "policy_revision", "issued_at", "expires_at", "signature"})')
SUPPORTED = "snapshot_authentication_unsupported"
OUTSIDE = "snapshot_authentication_outside_validity"
VALIDITY = 'instant(policy["not_before"]) <= issued <= clock < expiry <= instant(policy["expires_at"])'
good = envelope()
V("authenticate", "valid", authenticate_with(good))
V("authenticate", "keyword-arguments", kwargs={"envelope": good, "role": "usage", "policy": MINI, "clock": NOW})
V("authenticate", "other-role-and-principal", authenticate_with(envelope(role="evaluator", principal="judge"), "evaluator"))
V("authenticate", "second-role-of-the-principal", authenticate_with(envelope(role="scrubber"), "scrubber"))
V("authenticate", "issued-at-the-clock", authenticate_with(envelope(issued="2026-02-15T00:00:00Z"), clock=NOW))
V("authenticate", "issued-at-the-policy-start", authenticate_with(envelope(issued="2026-01-01T00:00:00Z")))
V("authenticate", "expires-one-second-after-the-clock", authenticate_with(envelope(issued="2026-02-15T00:00:00Z", expires="2026-02-15T00:00:01Z")))
V("authenticate", "expires-with-the-policy", authenticate_with(envelope(expires="2027-01-01T00:00:00Z")))
V("authenticate", "offset-timestamps", authenticate_with(envelope(issued="2026-02-01T01:00:00+01:00", expires="2026-03-01T00:00:00.000000Z")))
V("authenticate", "payload-with-non-ascii", authenticate_with(envelope(payload={"é": "€", "a": [1, {"b": None}]})))
V("authenticate", "key-of-a-second-key-id", authenticate_with(
    envelope(), policy={**MINI, "principals": {"owner": {**MINI["principals"]["owner"], "keys": {"other": "55" * 32, "owner-key": SECRETS["owner-key"]}}}}))
V("authenticate", "revocation-lists-without-matches", authenticate_with(good, policy={**MINI, "revoked_keys": ["old"], "revoked_envelopes": [D1]}))
V("authenticate", "clock-with-an-offset", authenticate_with(good, clock=datetime(2026, 2, 15, 1, 0, tzinfo=timezone(timedelta(hours=1)))))
for slug, value in (("list", []), ):
    R("authenticate", f"envelope-{slug}", OBJECT, ENV_FIELDS, authenticate_with(value))
for slug, payload in (("list", []), ):
    R("authenticate", f"payload-{slug}", "snapshot_authenticated_payload_invalid", 'isinstance(envelope["payload"], dict)',
      authenticate_with({"payload": payload, "authentication": good["authentication"]}))
for slug, value in (("list", []), ):
    R("authenticate", f"authentication-{slug}", OBJECT, AUTH_FIELDS, authenticate_with({"payload": PAYLOAD, "authentication": value}))
R("authenticate", "schema-other", SUPPORTED, 'auth["schema_version"] == "evidence-authentication/v1"', authenticate_with(tampered(good, schema_version="evidence-authentication/v2")))
R("authenticate", "scheme-case", SUPPORTED, 'auth["scheme"] == "hmac-sha256"', authenticate_with(tampered(good, scheme="HMAC-SHA256")))
R("authenticate", "role-not-text", SUPPORTED, 'auth["role"] == role', authenticate_with(tampered(good, role=None)))
for field, value in (("principal", "a b"), ("key_id", ""), ("policy_id", None), ("policy_revision", "x y"), ("principal", 1), ("key_id", "k\n")):
    R("authenticate", f"{field.replace('_', '-')}-invalid-{type(value).__name__.lower()}-{len(str(value))}", IDENTITY, "name(auth[field])", authenticate_with(tampered(good, **{field: value})))
R("authenticate", "expires-invalid", TIMESTAMP, ('instant(auth["expires_at"])', 1), authenticate_with(tampered(good, expires_at="soon")))
R("authenticate", "issued-not-text", TIMESTAMP, ('instant(auth["issued_at"])', 2), authenticate_with(tampered(good, issued_at=None)))
for slug, item, policy, clock in (
        ("issued-before-the-policy-starts", envelope(issued="2025-12-31T23:59:59Z"), MINI, NOW),
        ("clock-before-issue", good, MINI, datetime(2026, 1, 31, 23, 59, 59, tzinfo=UTC)),
        ("clock-one-microsecond-before-issue", good, MINI, datetime(2026, 1, 31, 23, 59, 59, 999999, tzinfo=UTC)),
        ("expires-after-the-policy", envelope(expires="2027-01-01T00:00:01Z"), MINI, NOW),
        ("policy-expires-before-the-envelope", good, {**MINI, "expires_at": "2026-02-28T23:59:59Z"}, NOW),
        ("issued-equals-expiry", envelope(issued="2026-02-01T00:00:00Z", expires="2026-02-01T00:00:00Z"), MINI, datetime(2026, 2, 1, tzinfo=UTC))):
    R("authenticate", slug, OUTSIDE, VALIDITY, authenticate_with(item, policy=policy, clock=clock))
R("authenticate", "validity-before-policy-binding", OUTSIDE, VALIDITY, authenticate_with(envelope(issued="2025-01-01T00:00:00Z", policy_id="other")))
R("authenticate", "policy-revision-differs", "snapshot_authentication_policy_mismatch", 'all(auth[key] == policy[key] for key in ("policy_id", "policy_revision"))',
  authenticate_with(envelope(policy_revision="2")))
R("authenticate", "policy-binding-before-principal", "snapshot_authentication_policy_mismatch", 'all(auth[key] == policy[key] for key in ("policy_id", "policy_revision"))',
  authenticate_with(envelope(policy_id="other", principal="ghost")))
AUTHORIZED = "snapshot_principal_not_authorized"
R("authenticate", "principal-lacks-the-role", AUTHORIZED, 'settings and role in settings["roles"] and auth["key_id"] in settings["keys"]',
  authenticate_with(envelope(role="evaluator"), "evaluator"))
R("authenticate", "key-id-unknown", AUTHORIZED, 'settings and role in settings["roles"] and auth["key_id"] in settings["keys"]', authenticate_with(envelope(key_id="other-key")))
R("authenticate", "principal-before-revocation", AUTHORIZED, 'settings and role in settings["roles"] and auth["key_id"] in settings["keys"]',
  authenticate_with(envelope(principal="ghost"), policy={**MINI, "revoked_keys": ["owner-key"]}))
REVOKED = "snapshot_authentication_revoked"
R("authenticate", "envelope-revoked", REVOKED, 'identifier("evidence-authenticated-payload/v1", envelope["payload"]) not in policy["revoked_envelopes"]',
  authenticate_with(good, policy={**MINI, "revoked_envelopes": [ident("evidence-authenticated-payload/v1", PAYLOAD)]}))
V("authenticate", "revoked-envelope-of-another-domain", authenticate_with(good, policy={**MINI, "revoked_envelopes": [ident("evidence-other/v1", PAYLOAD)]}))
R("authenticate", "revocation-before-signature-shape", REVOKED, 'auth["key_id"] not in policy["revoked_keys"]',
  authenticate_with(tampered(good, signature="x"), policy={**MINI, "revoked_keys": ["owner-key"]}))
SIGNATURE = "snapshot_signature_invalid"
SIG_SHAPE = 'isinstance(auth["signature"], str) and re.fullmatch(r"[0-9a-f]{64}", auth["signature"])'
for slug, value in (("short", "a" * 63),
                    ):
    R("authenticate", f"signature-{slug}", SIGNATURE, SIG_SHAPE, authenticate_with(tampered(good, signature=value)))
MISMATCH = "snapshot_signature_mismatch"
COMPARE = 'hmac.compare_digest(signature, auth["signature"])'
R("authenticate", "signature-of-zeros", MISMATCH, COMPARE, authenticate_with(tampered(good, signature="0" * 64)))


def flipped(signature, index):
    """The signature with the hex digit at ``index`` replaced by another one: correct everywhere else."""
    return signature[:index] + ("1" if signature[index] == "0" else "0") + signature[index + 1:]


# The whole signature is compared, not a prefix of it.
for position in (0, 59, 60, 63):
    R("authenticate", f"signature-differs-only-at-digit-{position}", MISMATCH, COMPARE,
      authenticate_with(tampered(good, signature=flipped(good["authentication"]["signature"], position))))
for field, value in (("scheme", "hmac-sha256"),
                     ("policy_revision", "1")):
    if field == "principal":
        R("authenticate", f"{field.replace('_', '-')}-changed-after-signing", AUTHORIZED, 'settings and role in settings["roles"] and auth["key_id"] in settings["keys"]',
          authenticate_with(tampered(good, **{field: value})))
    elif field in ("scheme", "policy_revision"):
        V("authenticate", f"{field.replace('_', '-')}-restated-unchanged", authenticate_with(tampered(good, **{field: value})))
    else:
        R("authenticate", f"{field.replace('_', '-')}-changed-after-signing", MISMATCH, COMPARE, authenticate_with(tampered(good, **{field: value})))
CASES.refusal("authenticate", "policy-key-not-hex", args=authenticate_with(good, policy={**MINI, "principals": {"owner": {
    **MINI["principals"]["owner"], "keys": {"owner-key": "zz" * 32}}}}), raises="builtins.ValueError",
    message="non-hexadecimal number found in fromhex() arg at position 0", guard='bytes.fromhex(settings["keys"][auth["key_id"]])')
CASES.refusal("authenticate", "payload-with-nan", args=authenticate_with({"payload": {"a": float("nan")}, "authentication": good["authentication"]}),
              raises="builtins.ValueError", message="Out of range float values are not JSON compliant: nan",
              guard='identifier("evidence-authenticated-payload/v1", envelope["payload"])')
CASES.refusal("authenticate", "revoked-keys-not-iterable", args=authenticate_with(good, policy={**MINI, "revoked_keys": 5}), raises="builtins.TypeError",
              message="argument of type 'int' is not a container or iterable", guard='auth["key_id"] not in policy["revoked_keys"]')
CASES.refusal("authenticate", "policy-without-principals", args=authenticate_with(good, policy={k: v for k, v in MINI.items() if k != "principals"}),
              raises=KEY_ERROR, message="'principals'", guard='policy["principals"].get(auth["principal"])')
CASES.refusal("authenticate", "policy-without-not-before", args=authenticate_with(good, policy={k: v for k, v in MINI.items() if k != "not_before"}),
              raises=KEY_ERROR, message="'not_before'", guard=('instant(policy["not_before"])', 2))
CASES.refusal("authenticate", "policy-without-id", args=authenticate_with(good, policy={k: v for k, v in MINI.items() if k != "policy_id"}),
              raises=KEY_ERROR, message="'policy_id'", guard='all(auth[key] == policy[key] for key in ("policy_id", "policy_revision"))')

# ----------------------------------------------------------------------------- validate_use
USE_CLOCK = datetime(2026, 9, 2, tzinfo=UTC)
REQUEST = {"purpose": PURPOSE, "consumer": CONSUMER}
USE_POLICY = MINI
GRANT_ISSUED, GRANT_EXPIRES = "2026-02-02T00:00:00Z", "2026-12-01T00:00:00Z"


def grant_payload(**changes):
    return {"schema_version": "evidence-usage-grant/v1", "source_id": "src", "source_revision": D1,
            "permissions": {"retrieval": True, "training": True, "export": True}, "purposes": [PURPOSE], "consumers": [CONSUMER],
            "not_before": "2026-02-01T00:00:00Z", "expires_at": "2026-11-30T00:00:00Z",
            "redaction_policy": {"id": "redaction", "revision": "1"}, "retention": "host-managed", **changes}


def scrub_payload(**changes):
    return {"schema_version": "evidence-scrub-receipt/v1", "sanitized_revision": D1, "redaction_policy": {"id": "redaction", "revision": "1"},
            "tool": {"name": "scrub", "version": "1"}, "outcome": "passed", "completed_at": "2026-02-01T00:00:00Z", **changes}


def use(grant=None, scrub=None, *, grant_envelope=None, scrub_envelope=None, record=None, clock=USE_CLOCK, request=REQUEST, policy=USE_POLICY):
    grant = grant_envelope or sign(grant_payload() if grant is None else grant, "usage", "owner", GRANT_ISSUED, GRANT_EXPIRES)
    scrub = scrub_envelope or sign(scrub_payload() if scrub is None else scrub, "scrubber", "owner", GRANT_ISSUED, GRANT_EXPIRES)
    return [record or {"source_id": "src", "source_revision": D1, "grant": grant, "scrub": scrub}, policy, clock, request]


GRANT_FIELDS = ('fields(record["grant"]["payload"], {"schema_version", "source_id", "source_revision", "permissions",\n'
                '                                                "purposes", "consumers", "not_before", "expires_at", "redaction_policy", "retention"})')
GRANT_AUTH = 'authenticate(record["grant"], "usage", policy, clock)'
SCRUB_AUTH = 'authenticate(record["scrub"], "scrubber", policy, clock)'
SCRUB_FIELDS = 'fields(record["scrub"]["payload"], {"schema_version", "sanitized_revision", "redaction_policy", "tool", "outcome", "completed_at"})'
GRANT_BINDING = "snapshot_grant_revision_mismatch"
DENIED = "snapshot_training_export_denied"
PURPOSE_DENIED = "snapshot_purpose_consumer_denied"
USAGE_VALIDITY = "snapshot_usage_outside_validity"
GRANT_VALIDITY = 'instant(grant["not_before"]) <= clock < instant(grant["expires_at"]) <= instant(auth["expires_at"])'
SCRUB_BINDING = "snapshot_scrub_binding_mismatch"
V("validate_use", "valid", use())
V("validate_use", "keyword-arguments", kwargs=dict(zip(("record", "policy", "clock", "request"), use(), strict=True)))
V("validate_use", "retrieval-denied-is-allowed", use(grant_payload(permissions={"retrieval": False, "training": True, "export": True})))
V("validate_use", "several-purposes-and-consumers", use(grant_payload(purposes=["other", PURPOSE], consumers=[CONSUMER, "other"])))
V("validate_use", "clock-at-the-grant-start", use(grant_payload(not_before="2026-02-02T00:00:00Z"), clock=datetime(2026, 2, 2, tzinfo=UTC)))
V("validate_use", "clock-one-microsecond-before-the-grant-end", use(clock=datetime(2026, 11, 29, 23, 59, 59, 999999, tzinfo=UTC)))
V("validate_use", "grant-ends-with-the-authentication", use(grant_payload(expires_at=GRANT_EXPIRES)))
V("validate_use", "scrub-completed-at-issue", use(scrub=scrub_payload(completed_at=GRANT_ISSUED)))
V("validate_use", "names-with-separators", use(grant_payload(redaction_policy={"id": "a.b:c@d/e-f", "revision": "9"}),
                                                scrub_payload(redaction_policy={"id": "a.b:c@d/e-f", "revision": "9"}, tool={"name": "t", "version": "1.2.3"})))
V("validate_use", "request-extra-keys-are-ignored", use(request={**REQUEST, "x": 1}))
R("validate_use", "grant-signature-wrong", "snapshot_signature_mismatch", GRANT_AUTH,
  use(grant_envelope={"payload": grant_payload(), "authentication": {**sign(grant_payload(), "usage", "owner", GRANT_ISSUED, GRANT_EXPIRES)["authentication"], "signature": "0" * 64}}))
R("validate_use", "grant-outside-validity", OUTSIDE, GRANT_AUTH, use(clock=datetime(2026, 12, 1, tzinfo=UTC)))
R("validate_use", "grant-authentication-before-the-payload", SUPPORTED, GRANT_AUTH,
  use(grant_envelope=sign({"x": 1}, "scrubber", "owner", GRANT_ISSUED, GRANT_EXPIRES)))
for slug, payload in (("empty", {}), ):
    R("validate_use", f"grant-fields-{slug}", OBJECT, GRANT_FIELDS, use(payload))
R("validate_use", "grant-schema-other", GRANT_BINDING, 'grant["schema_version"] == "evidence-usage-grant/v1"', use(grant_payload(schema_version="evidence-usage-grant/v2")))
R("validate_use", "grant-source-revision-not-a-digest", GRANT_BINDING, 'grant["source_revision"] == record["source_revision"]', use(grant_payload(source_revision="x")))
for slug, permissions in (("none", None),):
    R("validate_use", f"permissions-{slug}", OBJECT, 'fields(grant["permissions"], {"retrieval", "training", "export"})', use(grant_payload(permissions=permissions)))
BOOLEANS = 'all(type(value) is bool for value in permissions.values())'
for slug, permissions in (("training-one", {"retrieval": True, "training": 1, "export": True}),
                          ):
    R("validate_use", f"permission-not-a-boolean-{slug}", DENIED, BOOLEANS, use(grant_payload(permissions=permissions)))
R("validate_use", "training-denied", DENIED, 'permissions["training"]', use(grant_payload(permissions={"retrieval": True, "training": False, "export": True})))
R("validate_use", "export-denied", DENIED, 'permissions["export"]', use(grant_payload(permissions={"retrieval": True, "training": True, "export": False})))
R("validate_use", "purpose-case", PURPOSE_DENIED, 'request["purpose"] in unique(grant["purposes"], minimum=1)', use(grant_payload(purposes=["Purpose"])))
R("validate_use", "consumer-not-granted", PURPOSE_DENIED, 'request["consumer"] in unique(grant["consumers"], minimum=1)', use(grant_payload(consumers=["other"])))
R("validate_use", "purposes-empty", LIST_BOUND, 'unique(grant["purposes"], minimum=1)', use(grant_payload(purposes=[])))
R("validate_use", "consumers-empty", LIST_BOUND, 'unique(grant["consumers"], minimum=1)', use(grant_payload(consumers=[])))
R("validate_use", "purposes-repeated", DUPLICATE, 'unique(grant["purposes"], minimum=1)', use(grant_payload(purposes=[PURPOSE, PURPOSE])))
R("validate_use", "consumers-repeated", DUPLICATE, 'unique(grant["consumers"], minimum=1)', use(grant_payload(consumers=[CONSUMER, CONSUMER])))
R("validate_use", "purpose-not-a-name", IDENTITY, 'unique(grant["purposes"], minimum=1)', use(grant_payload(purposes=[PURPOSE, "a b"])))
CASES.refusal("validate_use", "request-without-purpose", args=use(request={"consumer": CONSUMER}), raises=KEY_ERROR, message="'purpose'", guard='request["purpose"]')
R("validate_use", "grant-ended-at-the-clock", USAGE_VALIDITY, GRANT_VALIDITY, use(clock=datetime(2026, 11, 30, tzinfo=UTC)))
R("validate_use", "grant-outlives-its-authentication", USAGE_VALIDITY, GRANT_VALIDITY, use(grant_payload(expires_at="2026-12-01T00:00:01Z")))
R("validate_use", "grant-start-invalid", TIMESTAMP, 'instant(grant["not_before"])', use(grant_payload(not_before="2026-02-01")))
R("validate_use", "grant-end-invalid", TIMESTAMP, 'instant(grant["expires_at"])', use(grant_payload(expires_at=None)))
R("validate_use", "grant-validity-before-retention", USAGE_VALIDITY, GRANT_VALIDITY, use(grant_payload(retention="x", not_before="2027-01-01T00:00:00Z")))
for slug, retention in (("none", None),):
    R("validate_use", f"retention-{slug}", "snapshot_retention_unsupported",
      'grant["retention"] == "host-managed"', use(grant_payload(retention=retention)))
for slug, redaction in (("not-an-object", ["r"]),):
    R("validate_use", f"redaction-{slug}", OBJECT, 'fields(grant["redaction_policy"], {"id", "revision"})', use(grant_payload(redaction_policy=redaction)))
R("validate_use", "redaction-id-invalid", IDENTITY, 'name(redaction["id"])', use(grant_payload(redaction_policy={"id": "a b", "revision": "1"})))
R("validate_use", "redaction-revision-invalid", IDENTITY, 'name(redaction["revision"])', use(grant_payload(redaction_policy={"id": "r", "revision": ""})))
R("validate_use", "scrub-signature-wrong", "snapshot_signature_mismatch", SCRUB_AUTH,
  use(scrub_envelope={"payload": scrub_payload(), "authentication": {**sign(scrub_payload(), "scrubber", "owner", GRANT_ISSUED, GRANT_EXPIRES)["authentication"], "signature": "0" * 64}}))
R("validate_use", "scrub-signed-for-the-grant-role", SUPPORTED, SCRUB_AUTH, use(scrub_envelope=sign(scrub_payload(), "usage", "owner", GRANT_ISSUED, GRANT_EXPIRES)))
R("validate_use", "scrub-outside-validity", OUTSIDE, SCRUB_AUTH,
  use(scrub_envelope=sign(scrub_payload(), "scrubber", "owner", "2026-02-02T00:00:00Z", "2026-09-02T00:00:00Z")))
R("validate_use", "scrub-authentication-after-the-grant-checks", GRANT_BINDING, 'grant["source_id"] == record["source_id"]',
  use(grant_payload(source_id="other"), scrub_envelope=sign({"x": 1}, "usage", "owner", GRANT_ISSUED, GRANT_EXPIRES)))
for slug, payload in (("empty", {}),):
    R("validate_use", f"scrub-fields-{slug}", OBJECT, SCRUB_FIELDS, use(scrub=payload))
R("validate_use", "scrub-schema-other", SCRUB_BINDING, 'scrub["schema_version"] == "evidence-scrub-receipt/v1"', use(scrub=scrub_payload(schema_version="evidence-scrub-receipt/v2")))
R("validate_use", "scrub-revision-other", SCRUB_BINDING, 'scrub["sanitized_revision"] == record["source_revision"]', use(scrub=scrub_payload(sanitized_revision=D2)))
R("validate_use", "scrub-redaction-other-id", SCRUB_BINDING, 'scrub["redaction_policy"] == redaction', use(scrub=scrub_payload(redaction_policy={"id": "other", "revision": "1"})))
for slug, outcome in (("none", None),):
    R("validate_use", f"scrub-outcome-{slug}", SCRUB_BINDING,
      'scrub["outcome"] == "passed"', use(scrub=scrub_payload(outcome=outcome)))
for slug, tool in (("not-an-object", "t"),):
    R("validate_use", f"scrub-tool-{slug}", OBJECT, 'fields(scrub["tool"], {"name", "version"})', use(scrub=scrub_payload(tool=tool)))
R("validate_use", "scrub-tool-name-invalid", IDENTITY, 'name(scrub["tool"]["name"])', use(scrub=scrub_payload(tool={"name": "a b", "version": "1"})))
R("validate_use", "scrub-tool-version-invalid", IDENTITY, 'name(scrub["tool"]["version"])', use(scrub=scrub_payload(tool={"name": "t", "version": ""})))
R("validate_use", "scrub-completed-invalid", TIMESTAMP, 'instant(scrub["completed_at"])', use(scrub=scrub_payload(completed_at="2026-02-01")))
R("validate_use", "scrub-completed-after-issue", "snapshot_scrub_interval_invalid", 'instant(scrub["completed_at"]) <= instant(scrub_auth["issued_at"])',
  use(scrub=scrub_payload(completed_at="2026-02-02T00:00:01Z")))

# ----------------------------------------------------------------------------- normalized_claims
def front(text, tail="", fence="---"):
    return (fence + "\n" + text + "\n" + fence + "\n" + tail).encode()


NORMALIZED = "snapshot_normalized_metadata_missing"
SOURCE_OK = "source_id: src"
MISSING = 'lines and lines[0] == "---" and "---" in lines[1:]'
for slug, data in (("source-only", front(SOURCE_OK)), ("with-body", front(SOURCE_OK, "# Title\n\nbody text\n")), ("crlf", b"---\r\nsource_id: src\r\n---\r\nbody\r\n"),
                   ("cr-only", b"---\rsource_id: src\r---\rbody"), ("unicode-line-separators", "--- source_id: src --- body".encode()),
                   ("next-line-and-form-feed", "---\u0085source_id: src\x0c---\x0bbody".encode()), ("no-final-newline", b"---\nsource_id: src\n---"),
                   ("second-fence-ends-the-block", b"---\nsource_id: src\n---\nusage_policy: x\n---\n"),
                   ("quoted-source", front('source_id: "src"')), ("source-first-among-many", front("a: 1\nsource_id: src\nz: 2")),
                   ("eligible-true", front(SOURCE_OK + "\ntraining_eligible: true\nexport_eligible: true")),
                   ("eligible-yes", front(SOURCE_OK + "\ntraining_eligible: yes")),
                   ("eligible-absent-metadata-is-fine", front(SOURCE_OK + "\nmetadata: {}")),
                   ("nested-metadata-eligible", front(SOURCE_OK + "\nmetadata:\n  training_eligible: true\nprovenance:\n  export_eligible: true")),
                   ("nested-not-a-mapping-is-ignored", front(SOURCE_OK + "\nmetadata: 5\nprovenance: [usage_policy]")),
                   ("deeper-nesting-is-ignored", front(SOURCE_OK + "\nmetadata:\n  other:\n    usage_policy: x\n    training_eligible: false")),
                   ("revision-matches", front(SOURCE_OK + "\nusage_revision_id: " + D1)),
                   ("nested-revision-matches", front(SOURCE_OK + "\nprovenance:\n  usage_revision_id: " + D1)),
                   ("anchor-without-alias", front(SOURCE_OK + "\nother: &anchor 1")),
                   ("merge-key", front(SOURCE_OK + "\n<<: {other: 1}")), ("merge-key-of-a-sequence", front(SOURCE_OK + "\n<<: [{a: 1}, {b: 2}]")),
                   ("unrelated-types", front(SOURCE_OK + "\nwhen: 2026-01-02\nn: 1.5\nlist: [1, 2]\nnothing: ~")),
                   ("non-ascii", front(SOURCE_OK + "\nname: é€")), 
                   ("blank-lines-around", b"---\n\nsource_id: src\n\n---\n"),
                   ("end-of-block-at-the-limit", b"---\nsource_id: src\n" + b"\n" * 4094 + b"---\n"),
                   ("single-quoted-source", front("source_id: 'src'")), ("comment-lines", front("# note\nsource_id: src # trailing\n# more")),
                   ("flow-mapping", b"---\n{source_id: src}\n---\n"), ("explicit-key", front("? source_id\n: src")),
                   ("document-start-inside-block-text", front("source_id: src\ntext: |\n  ---x\n  ----"))):
    V("normalized_claims", slug, [data, "src", D1])
V("normalized_claims", "keyword-arguments", kwargs={"data": front(SOURCE_OK), "source_id": "src", "revision": D1})
for slug, data in (("trailing-space", b"--- \nsource_id: src\n---\n"), ("only-the-opening-fence", b"---"),
                   ):
    R("normalized_claims", f"metadata-{slug}", NORMALIZED, MISSING, [data, "src", D1])
BOUND = "snapshot_normalized_metadata_bound_exceeded"
R("normalized_claims", "block-one-line-over-the-limit", BOUND, "end <= 4096", [b"---\nsource_id: src\n" + b"\n" * 4095 + b"---\n", "src", D1])
R("normalized_claims", "block-far-over-the-limit", BOUND, "end <= 4096", [b"---\nsource_id: src\n" + b"\n" * 5000 + b"---\n", "src", D1])
MISMATCH_SOURCE = "snapshot_normalized_source_mismatch"
SOURCE_CHECK = 'isinstance(metadata, dict) and metadata.get("source_id") == source_id'
R("normalized_claims", "metadata-fence-straight-after-fence", MISMATCH_SOURCE, SOURCE_CHECK, [b"---\n---\n", "src", D1])
for slug, text in (("missing", "name: src"), ):
    R("normalized_claims", f"source-{slug}", MISMATCH_SOURCE, SOURCE_CHECK, [front(text), "src", D1])
V("normalized_claims", "source-asked-is-a-number-and-matches", [front("source_id: 1"), 1, D1])
DENIED_ORIGINAL = "snapshot_original_usage_denied"
ELIGIBLE = 'use + "_eligible" not in claims or claims[use + "_eligible"] is True'
for slug, text in (("export-false", "export_eligible: false"), ("training-one", "training_eligible: 1"), ):
    R("normalized_claims", f"original-{slug}", DENIED_ORIGINAL, ELIGIBLE, [front(SOURCE_OK + "\n" + text), "src", D1])
POLICY_KEY = "snapshot_workspace_policy_not_authoritative"
for slug, text in (("in-metadata", "metadata:\n  usage_policy: allow"), ("in-provenance", "provenance:\n  usage_policy: {}")):
    R("normalized_claims", f"policy-{slug}", POLICY_KEY, '"usage_policy" not in claims', [front(SOURCE_OK + "\n" + text), "src", D1])
R("normalized_claims", "denied-before-policy", DENIED_ORIGINAL, ELIGIBLE, [front(SOURCE_OK + "\ntraining_eligible: false\nusage_policy: x"), "src", D1])
R("normalized_claims", "policy-before-revision", POLICY_KEY, '"usage_policy" not in claims', [front(SOURCE_OK + "\nusage_policy: x\nusage_revision_id: " + D2), "src", D1])
REVISION = "snapshot_original_revision_mismatch"
REVISION_CHECK = '"usage_revision_id" not in claims or digest(claims["usage_revision_id"]) == revision'
for slug, text in (("upper-case", "usage_revision_id: sha256:" + "A" * 64),
                   ):
    R("normalized_claims", f"revision-{slug}", DIGEST_INVALID, 'digest(claims["usage_revision_id"])', [front(SOURCE_OK + "\n" + text), "src", D1])
R("normalized_claims", "top-level-checked-before-nested", REVISION, REVISION_CHECK,
  [front(SOURCE_OK + "\nusage_revision_id: " + D2 + "\nmetadata:\n  training_eligible: false"), "src", D1])
R("normalized_claims", "metadata-checked-before-provenance", DENIED_ORIGINAL, ELIGIBLE,
  [front(SOURCE_OK + "\nmetadata:\n  training_eligible: false\nprovenance:\n  usage_policy: x"), "src", D1])
INVALID_METADATA = "snapshot_normalized_metadata_invalid"
YAML_ERROR = ('raise SnapshotInvalid("snapshot_normalized_metadata_invalid") from exc', 1)
for slug, text in (("mapping-in-sequence-error", "- a\nb: c"),
                   # What the loader raises besides its own errors is refused the same way.
                   ("impossible-date", SOURCE_OK + "\nwhen: 2026-02-31"), ("tag-its-value-does-not-fit", SOURCE_OK + "\nx: !!bool maybe"),
                   ("timestamp-tag-on-other-text", SOURCE_OK + "\nx: !!timestamp zz"), ("tag-on-empty-text", SOURCE_OK + "\nx: !!int ''"),
                   ("timestamp-tag-on-a-mapping", SOURCE_OK + "\nx: !!timestamp {=: 1}"), ("lists-nested-too-deep", SOURCE_OK + "\nx: " + "[" * 5_000),
                   ("base-60-float-too-large", SOURCE_OK + "\nx: " + "1:" * 200 + "1.5"),
                   ):
    R("normalized_claims", f"yaml-{slug}", INVALID_METADATA, YAML_ERROR, [front(text), "src", D1])
ALIAS = "snapshot_normalized_alias_unsupported"
for slug, text in (("scalar", SOURCE_OK + "\na: &x 1\nb: *x"), ):
    R("normalized_claims", f"alias-{slug}", ALIAS, "not self.check_event(yaml.AliasEvent)", [front(text), "src", D1])
KEY_INVALID = "snapshot_normalized_key_invalid"
KEY_CHECK = "isinstance(key, str) and key not in result"
for slug, text in (("null", SOURCE_OK + "\n~: a"), ("merged-duplicate", "source_id: src\n<<: {source_id: other}"), ):
    R("normalized_claims", f"key-{slug}", KEY_INVALID, KEY_CHECK, [front(text), "src", D1])
CASES.refusal("normalized_claims", "not-utf8", args=[b"---\nsource_id: \xff\n---\n", "src", D1], raises="builtins.UnicodeDecodeError",
              message="'utf-8' codec can't decode byte 0xff in position 15: invalid start byte", guard=('data.decode("utf-8")', 2))
CASES.refusal("normalized_claims", "not-bytes", args=["---\nsource_id: src\n---\n", "src", D1], raises="builtins.AttributeError",
              message="'str' object has no attribute 'decode'", guard=('data.decode("utf-8")', 2))
CASES.refusal("normalized_claims", "none", args=[None, "src", D1], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'decode'", guard=('data.decode("utf-8")', 2))
CASES.unreached(('raise SnapshotInvalid("snapshot_normalized_metadata_invalid") from exc', 2),
                "unreachable: the handler inside turns every YAML error into the same refusal before this one sees it")
CASES.exclude("ClaimLoader", "covered-through: normalized_claims reads every block with this loader, and its alias and key refusals come from here")
CASES.exclude("ClaimLoader.compose_node", "covered-through: normalized_claims calls it for every node of the block")
CASES.exclude("ClaimLoader.construct_mapping", "covered-through: normalized_claims calls it for every mapping of the block")

# ----------------------------------------------------------------------------- artifact
REFERENCE_FIELDS = 'fields(reference, {"path", "content_hash"})'
ARTIFACT_INVALID = "snapshot_artifact_reference_invalid"
MEMBERS = {"a.txt": {"role": "input", "content_hash": D1}, "dir/b.txt": {"role": "log", "content_hash": D2}}
ROLE_CHECK = 'members[path]["role"] in allowed'
HASH_CHECK = 'members[path]["content_hash"] == digest(reference["content_hash"])'
V("artifact", "member-with-an-allowed-role", [{"path": "a.txt", "content_hash": D1}, MEMBERS, {"input"}])
V("artifact", "one-of-several-roles", [{"path": "dir/b.txt", "content_hash": D2}, MEMBERS, {"input", "log", "output"}])
V("artifact", "keyword-arguments", kwargs={"reference": {"path": "a.txt", "content_hash": D1}, "members": MEMBERS, "allowed": frozenset({"input"})})
V("artifact", "member-extra-keys-are-ignored", [{"path": "a.txt", "content_hash": D1}, {"a.txt": {"role": "input", "content_hash": D1, "x": 1}}, {"input"}])
for slug, value in (("none", None),
                    ):
    R("artifact", f"reference-{slug}", OBJECT, REFERENCE_FIELDS, [value, MEMBERS, {"input"}])
R("artifact", "no-members", ARTIFACT_INVALID, "path in members", [{"path": "a.txt", "content_hash": D1}, {}, {"input"}])
R("artifact", "hash-differs", ARTIFACT_INVALID, HASH_CHECK, [{"path": "a.txt", "content_hash": D2}, MEMBERS, {"input"}])
R("artifact", "hash-not-text", DIGEST_INVALID, 'digest(reference["content_hash"])', [{"path": "a.txt", "content_hash": None}, MEMBERS, {"input"}])
R("artifact", "hash-malformed-but-role-wrong", ARTIFACT_INVALID, ROLE_CHECK, [{"path": "a.txt", "content_hash": "x"}, MEMBERS, {"log"}])
R("artifact", "path-checked-before-membership", PATH, "path_name(reference[\"path\"])", [{"path": "a.txt/", "content_hash": D1}, {"a.txt/": {"role": "input", "content_hash": D1}}, {"input"}])
CASES.refusal("artifact", "member-without-role", args=[{"path": "a.txt", "content_hash": D1}, {"a.txt": {"content_hash": D1}}, {"input"}], raises=KEY_ERROR,
              message="'role'", guard=ROLE_CHECK)
CASES.refusal("artifact", "member-without-hash", args=[{"path": "a.txt", "content_hash": D1}, {"a.txt": {"role": "input"}}, {"input"}], raises=KEY_ERROR,
              message="'content_hash'", guard=HASH_CHECK)
CASES.refusal("artifact", "allowed-roles-not-a-container", args=[{"path": "a.txt", "content_hash": D1}, MEMBERS, None], raises="builtins.TypeError",
              message="argument of type 'NoneType' is not a container or iterable", guard=ROLE_CHECK)

# ----------------------------------------------------------------------------- validate_files
BLOB = b"x"
BLOB2 = b"yy"
BOUND_FILES = "snapshot_source_file_bound_exceeded"
FILE_MISMATCH = "snapshot_source_file_mismatch"
COLLISION = "snapshot_path_collision"
ENTRIES = "snapshot_source_entry_bound_exceeded"
BLOBS = {bind(BLOB)["content_hash"]: BLOB, bind(BLOB2)["content_hash"]: BLOB2}
M1, M2 = bind(BLOB), bind(BLOB2)
V("validate_files", "one-file", [{"a": M1}, BLOBS])
V("validate_files", "two-files-in-members-order", [{"b/c": M2, "a": M1}, BLOBS])
V("validate_files", "same-blob-under-two-names", [{"a": M1, "b": M1}, BLOBS])
V("validate_files", "siblings-differ-by-case-in-the-last-part-only-once", [{"a/b": M1}, BLOBS])
V("validate_files", "unused-blobs-are-ignored", [{"a": M1}, {**BLOBS, dg("9"): b"zz"}])
V("validate_files", "keyword-arguments", kwargs={"members": {"a": M1}, "blobs": BLOBS})
V("validate_files", "at-the-file-limit", [{f"f{i:03d}": M1 for i in range(256)}, BLOBS])
V("validate_files", "at-the-entry-limit", [{f"d{i:03d}/f": M1 for i in range(256)}, BLOBS])
V("validate_files", "deep-path-counts-every-prefix", [{"a/b/c/d/e": M1}, BLOBS])
FILES_BOUND = "isinstance(members, dict) and 1 <= len(members) <= 256"
for slug, members in (("one-over-the-limit", {f"f{i:03d}": M1 for i in range(257)}), ):
    R("validate_files", f"members-{slug}", BOUND_FILES, FILES_BOUND, [members, BLOBS])
for slug, member in (("none", None),):
    R("validate_files", f"member-{slug}", OBJECT, 'fields(member, {"content_hash", "size_bytes"})', [{"a": member}, BLOBS])
R("validate_files", "member-hash-invalid", DIGEST_INVALID, 'digest(member["content_hash"])', [{"a": {"content_hash": "x", "size_bytes": 1}}, BLOBS])
MISMATCH_FILE = 'hash_value in blobs and type(member["size_bytes"]) is int and binding(blobs[hash_value]) == member'
R("validate_files", "blob-missing", FILE_MISMATCH, "hash_value in blobs", [{"a": M1}, {}])
R("validate_files", "blob-bytes-differ-from-their-hash", FILE_MISMATCH, "binding(blobs[hash_value]) == member", [{"a": M1}, {M1["content_hash"]: BLOB2}])
for slug, size in (("true", True), ):
    R("validate_files", f"size-{slug}", FILE_MISMATCH, ('type(member["size_bytes"]) is int', 2), [{"a": {**M1, "size_bytes": size}}, BLOBS])
for slug, size in (("text", "1"), ):
    R("validate_files", f"size-{slug}", FILE_MISMATCH, ('type(member["size_bytes"]) is int', 2), [{"a": {**M1, "size_bytes": size}}, BLOBS], backstop="binding(blobs[hash_value]) == member")
CASES.refusal("validate_files", "blobs-none", args=[{"a": M1}, None], raises="builtins.TypeError", message="argument of type 'NoneType' is not a container or iterable",
              guard="hash_value in blobs")
R("validate_files", "case-folding-sharp-s", COLLISION, "entry.casefold() not in entries or entries[entry.casefold()] == entry", [{"ß": M1, "ss": M1}, BLOBS])
R("validate_files", "directory-listed-before-its-file", COLLISION, "end == len(parts) or entry not in members", [{"a/b": M1, "a": M2}, BLOBS])
R("validate_files", "entries-one-over-the-limit", ENTRIES, "len(entries) <= 512", [{**{f"d{i:03d}/f": M1 for i in range(255)}, "e/f/g": M1}, BLOBS])
R("validate_files", "mismatch-before-collision", FILE_MISMATCH, "hash_value in blobs", [{"a": M1, "A": M2}, {M1["content_hash"]: BLOB}])
R("validate_files", "path-before-members", PATH, "path_name(path)", [{"a/../b": {"content_hash": "x"}}, BLOBS])

# ----------------------------------------------------------------------------- validity_deadline
def source_expiry(revision=D1, root=None, grant_auth="2026-12-01T00:00:00Z", grant="2026-11-30T00:00:00Z", scrub_auth="2026-12-02T00:00:00Z"):
    return {"source_revision": revision, "descriptor": {"evidence_root": root},
            "grant": {"authentication": {"expires_at": grant_auth}, "payload": {"expires_at": grant}},
            "scrub": {"authentication": {"expires_at": scrub_auth}}}


def deadline_manifest(*sources, policy="2027-01-01T00:00:00Z"):
    return {"policy": {"public_trust": {"expires_at": policy}}, "sources": list(sources)}


def record_with(records=(), receipts=()):
    return canon({"records": [{"authentication": {"expires_at": item}} for item in records],
                  "receipts": [{"authentication": {"expires_at": item}} for item in receipts]})


REG = {"authentication": {"expires_at": "2026-12-03T00:00:00Z"}}
V("validity_deadline", "grant-payload-is-the-earliest", [deadline_manifest(source_expiry()), {D1: {}}])
V("validity_deadline", "policy-is-the-earliest", [deadline_manifest(source_expiry(), policy="2026-01-01T00:00:00Z"), {D1: {}}])
V("validity_deadline", "grant-authentication-is-the-earliest", [deadline_manifest(source_expiry(grant_auth="2026-05-01T00:00:00Z")), {D1: {}}])
V("validity_deadline", "scrub-authentication-is-the-earliest", [deadline_manifest(source_expiry(scrub_auth="2026-05-02T00:00:00Z")), {D1: {}}])
V("validity_deadline", "registration-is-the-earliest", [deadline_manifest(source_expiry()), {D1: {}}, {"authentication": {"expires_at": "2026-05-03T00:00:00Z"}}])
V("validity_deadline", "registration-is-not-the-earliest", [deadline_manifest(source_expiry()), {D1: {}}, REG])
V("validity_deadline", "no-registration", [deadline_manifest(source_expiry(grant="2026-06-01T00:00:00Z")), {D1: {}}, None])
V("validity_deadline", "keyword-arguments", kwargs={"manifest": deadline_manifest(source_expiry()), "files_by_revision": {D1: {}}, "registration": REG})
V("validity_deadline", "earliest-of-several-sources", [deadline_manifest(source_expiry(D1), source_expiry(D2, grant="2026-04-01T00:00:00Z"), source_expiry(D3)), {D1: {}, D2: {}, D3: {}}])
V("validity_deadline", "no-sources", [deadline_manifest(policy="2026-07-01T00:00:00Z"), {}])
V("validity_deadline", "offsets-are-compared-as-instants", [deadline_manifest(source_expiry(grant="2026-05-01T01:00:00+02:00", grant_auth="2026-12-01T00:00:00Z")), {D1: {}}])
V("validity_deadline", "execution-record-authentication-is-the-earliest", [
    deadline_manifest(source_expiry(root="evidence")), {D1: {"evidence/execution-record.json": record_with(["2026-08-01T00:00:00Z", "2026-09-01T00:00:00Z"], ["2026-07-01T00:00:00Z"])}}])
V("validity_deadline", "execution-receipt-authentication-is-the-earliest", [
    deadline_manifest(source_expiry(root="evidence")), {D1: {"evidence/execution-record.json": record_with(["2026-08-01T00:00:00Z"], ["2026-06-15T00:00:00Z"])}}])
V("validity_deadline", "execution-record-is-not-the-earliest", [
    deadline_manifest(source_expiry(root="evidence")), {D1: {"evidence/execution-record.json": record_with(["2026-12-20T00:00:00Z"], ["2026-12-25T00:00:00Z"])}}])
V("validity_deadline", "execution-record-without-envelopes", [deadline_manifest(source_expiry(root="evidence")), {D1: {"evidence/execution-record.json": record_with()}}])
V("validity_deadline", "evidence-root-without-a-record", [deadline_manifest(source_expiry(root="evidence")), {D1: {"evidence/other.json": b"{}"}}])
V("validity_deadline", "record-outside-the-evidence-root-is-ignored", [deadline_manifest(source_expiry(root="evidence")), {D1: {"execution-record.json": b"not json"}}])
V("validity_deadline", "record-without-a-root-is-ignored", [deadline_manifest(source_expiry()), {D1: {"None/execution-record.json": b"not json", "execution-record.json": b"x"}}])
V("validity_deadline", "record-of-another-source-is-not-read", [deadline_manifest(source_expiry(D1), source_expiry(D2, root="evidence")), {
    D1: {"evidence/execution-record.json": b"not json"}, D2: {}}])
CASES.refusal("validity_deadline", "policy-expiry-invalid", args=[deadline_manifest(source_expiry(), policy="soon"), {D1: {}}], raises=INVALID, message=TIMESTAMP,
              guard='instant(manifest["policy"]["public_trust"]["expires_at"])')
CASES.refusal("validity_deadline", "registration-expiry-invalid", args=[deadline_manifest(source_expiry()), {D1: {}}, {"authentication": {"expires_at": "x"}}],
              raises=INVALID, message=TIMESTAMP, guard='instant(registration["authentication"]["expires_at"])')
CASES.refusal("validity_deadline", "grant-authentication-expiry-invalid", args=[deadline_manifest(source_expiry(grant_auth="x")), {D1: {}}], raises=INVALID,
              message=TIMESTAMP, guard='instant(source[key]["authentication"]["expires_at"])')
CASES.refusal("validity_deadline", "grant-expiry-invalid", args=[deadline_manifest(source_expiry(grant="2026-11-30")), {D1: {}}], raises=INVALID,
              message=TIMESTAMP, guard='instant(source["grant"]["payload"]["expires_at"])')
CASES.refusal("validity_deadline", "files-of-the-revision-missing", args=[deadline_manifest(source_expiry()), {D2: {}}], raises=KEY_ERROR,
              message=f"{D1!r}", guard='files_by_revision[source["source_revision"]]')
CASES.refusal("validity_deadline", "record-not-json", args=[deadline_manifest(source_expiry(root="evidence")), {D1: {"evidence/execution-record.json": b"{"}}],
              raises=INVALID, message=INVALID_JSON, guard=("document(files[path])", 2))
CASES.refusal("validity_deadline", "record-not-an-object", args=[deadline_manifest(source_expiry(root="evidence")), {D1: {"evidence/execution-record.json": b"[]"}}],
              raises=INVALID, message="snapshot_object_required", guard=("document(files[path])", 2))
CASES.refusal("validity_deadline", "record-empty", args=[deadline_manifest(source_expiry(root="evidence")), {D1: {"evidence/execution-record.json": b""}}],
              raises=INVALID, message=BYTE_BOUND, guard=("document(files[path])", 2))
CASES.refusal("validity_deadline", "record-without-receipts-key", args=[deadline_manifest(source_expiry(root="evidence")), {D1: {
    "evidence/execution-record.json": canon({"records": []})}}], raises=KEY_ERROR, message="'receipts'", guard="record[key]")
CASES.refusal("validity_deadline", "record-envelope-expiry-invalid", args=[deadline_manifest(source_expiry(root="evidence")), {D1: {
    "evidence/execution-record.json": record_with(["bad"])}}], raises=INVALID, message=TIMESTAMP, guard=('instant(envelope["authentication"]["expires_at"])', 2))

# ----------------------------------------------------------------------------- superseded_generation
OLD = {"validator": "old-validator", "state": "x", "n": 1}
NEW = {"validator": "new-validator", "state": "x", "n": 1}
OLD_SET = frozenset({"old-validator"})
V("superseded_generation", "only-the-validator-differs", [[OLD], [NEW], OLD_SET])
V("superseded_generation", "keyword-arguments", kwargs={"recorded": [OLD], "current": [NEW], "superseded": OLD_SET})
V("superseded_generation", "identical", [[NEW], [NEW], OLD_SET])
V("superseded_generation", "both-empty", [[], [], OLD_SET])
V("superseded_generation", "no-superseded-identities-and-identical", [[NEW], [NEW], frozenset()])
V("superseded_generation", "one-differs-the-rest-are-identical", [[NEW, OLD, NEW], [NEW, NEW, NEW], OLD_SET])
V("superseded_generation", "several-differ-by-validator", [[OLD, {**OLD, "state": "y"}], [NEW, {**NEW, "state": "y"}], OLD_SET])
V("superseded_generation", "different-superseded-identities", [[OLD, {**OLD, "validator": "older"}], [NEW, NEW], frozenset({"old-validator", "older"})])
V("superseded_generation", "key-order-does-not-matter", [[{"n": 1, "state": "x", "validator": "old-validator"}], [NEW], OLD_SET])
V("superseded_generation", "nested-values-equal", [[{"validator": "old-validator", "deep": {"b": [1, {"c": 2}], "a": None}}],
                                                  [{"validator": "new-validator", "deep": {"a": None, "b": [1, {"c": 2}]}}], OLD_SET])
V("superseded_generation", "validator-differs-and-another-field-too", [[OLD], [{**NEW, "n": 2}], OLD_SET])
V("superseded_generation", "validator-not-superseded", [[OLD], [NEW], frozenset({"other"})])
V("superseded_generation", "no-superseded-set-members", [[OLD], [NEW], frozenset()])
V("superseded_generation", "field-differs-without-the-validator", [[{**NEW, "n": 2}], [NEW], OLD_SET])
V("superseded_generation", "validator-the-same-field-differs", [[{**OLD, "n": 2}], [OLD], OLD_SET])
V("superseded_generation", "recorded-lacks-the-validator", [[{"state": "x", "n": 1}], [NEW], OLD_SET])
V("superseded_generation", "recorded-validator-not-text", [[{**OLD, "validator": 1}], [NEW], frozenset({"old-validator"})])
V("superseded_generation", "recorded-validator-none", [[{**OLD, "validator": None}], [NEW], OLD_SET])
V("superseded_generation", "recorded-entry-not-an-object", [["old"], [NEW], OLD_SET])
V("superseded_generation", "recorded-entry-none", [[None], [NEW], OLD_SET])
V("superseded_generation", "current-lacks-the-validator", [[OLD], [{"state": "x", "n": 1}], OLD_SET])
V("superseded_generation", "current-validator-none-and-recorded-has-none-too", [[{**OLD, "validator": "old-validator"}], [{"validator": None, "state": "x", "n": 1}], OLD_SET])
V("superseded_generation", "first-entry-differs-otherwise", [[{**OLD, "n": 9}, OLD], [NEW, NEW], OLD_SET])
V("superseded_generation", "last-entry-differs-otherwise", [[OLD, {**OLD, "n": 9}], [NEW, NEW], OLD_SET])
for slug, recorded in (("none", None), ("object", {"a": 1}), ("text", "ab"), ("tuple", (OLD,)), ("integer", 1)):
    V("superseded_generation", f"recorded-not-a-list-{slug}", [recorded, [NEW], OLD_SET])
V("superseded_generation", "recorded-shorter", [[OLD], [NEW, NEW], OLD_SET])
V("superseded_generation", "recorded-longer", [[OLD, OLD], [NEW], OLD_SET])
V("superseded_generation", "recorded-empty-current-not", [[], [NEW], OLD_SET])
V("superseded_generation", "recorded-not-empty-current-empty", [[OLD], [], OLD_SET])
V("superseded_generation", "length-checked-before-contents", [[OLD, OLD], [NEW], OLD_SET])
CASES.refusal("superseded_generation", "current-entry-not-an-object", args=[[OLD], ["new"], OLD_SET], raises="builtins.AttributeError",
              message="'str' object has no attribute 'get'", guard='new.get("validator")')
CASES.refusal("superseded_generation", "unserializable-current-entry", args=[[OLD], [{**NEW, "v": b"x"}], OLD_SET], raises="builtins.TypeError",
              message="Object of type bytes is not JSON serializable", guard="canonical(old) == canonical(new)")
CASES.refusal("superseded_generation", "unserializable-after-the-validator-is-replaced", args=[[{"validator": "old-validator", "v": float("nan")}], [{"validator": "new-validator"}], OLD_SET],
              raises="builtins.ValueError", message="Out of range float values are not JSON compliant: nan", guard="canonical(old) == canonical(new)")

# ----------------------------------------------------------------------------- temporal_source
CHECK = datetime(2026, 9, 2, tzinfo=UTC)
AUDIT = {"mode": "historical-audit", "cutoff": INPUT_CUTOFF, "checkpoint": D3}
AVAILABLE = {**AUDIT, "mode": "historical-available"}
PROOF_OBSERVED, PROOF_ISSUED = "2026-03-25T00:00:00Z", "2026-03-24T00:00:00Z"


def tsource(clock=None, observed=PARENT_OBSERVED, root=None, revision=D1, source_id="src:t"):
    return {"source_id": source_id, "source_revision": revision, "observed_at": observed,
            "descriptor": {"evidence_root": root, "temporal": source_clock(PARENT_PUBLISHED) if clock is None else clock}}


def audit(source=None, settings=AUDIT, checkpoint=CHECK, files=None, proof=None, policy=None):
    return [tsource() if source is None else source, {} if files is None else files, proof, {} if policy is None else policy, settings, checkpoint]


def clock_with(**changes):
    return {**source_clock(PARENT_PUBLISHED), **changes}


PROOF_FILES = {"proof.txt": b"p"}


def proof_of(source=None, files=None, issued=PROOF_ISSUED, **options):
    source = tsource() if source is None else source
    return availability_proof(source, PROOF_FILES if files is None else files, "proof.txt", PARENT_PUBLISHED, PROOF_OBSERVED, issued, **options)


def available(proof=None, source=None, files=None, settings=AVAILABLE, checkpoint=CHECK, policy=POLICY):
    source = tsource() if source is None else source
    return [source, PROOF_FILES if files is None else files, proof_of(source) if proof is None else proof, policy, settings, checkpoint]


def with_proof(**changes):
    proof = proof_of()
    return available({**proof, **changes})


def with_body(**changes):
    proof = proof_of()
    return available({**proof, "body": {**proof["body"], **changes}})


TS_AFTER = "snapshot_temporal_source_after_checkpoint"
TS_OBSERVED = 'instant(source["observed_at"]) <= checkpoint_time'
QUALIFY = 'qualify_time(record, times, cutoff, settings["mode"])'
SOURCE_TIMES = "source_times(record)"
V("temporal_source", "audit", audit())
V("temporal_source", "keyword-arguments", kwargs=dict(zip(("source", "files", "proof", "policy", "settings", "checkpoint_time"), audit(), strict=True)))
V("temporal_source", "observed-at-the-checkpoint", audit(checkpoint=datetime(2026, 3, 20, tzinfo=UTC)))
V("temporal_source", "observed-at-the-cutoff", audit(tsource(observed=INPUT_CUTOFF)))
V("temporal_source", "published-at-the-cutoff", audit(tsource(source_clock(INPUT_CUTOFF), observed=INPUT_CUTOFF)))
V("temporal_source", "a-mode-that-is-not-available-takes-no-proof", audit(settings={**AUDIT, "mode": "current"}))
V("temporal_source", "evidence-root-without-a-market-record", audit(tsource(root="evidence"), files={"evidence/other.txt": b"x"}))
V("temporal_source", "market-record-outside-the-root-is-not-read", audit(tsource(root="evidence"), files={"market-record.json": b"not json"}))
V("temporal_source", "market-record-without-a-root-is-not-read", audit(files={"None/market-record.json": b"x", "market-record.json": b"x"}))
V("temporal_source", "market-record-after-the-root-name-and-a-letter-is-not-read", audit(tsource(root="evidence"), files={"evidence_market-record.json": b"not json"}))
V("temporal_source", "market-record-lookalikes-are-not-read", audit(tsource(root="evidence"), files={"evidence/market-record.json.bak": b"x", "other/market-record.json": b"x",
                                                                                                    "evidencemarket-record.json": b"x"}))
V("temporal_source", "claims-with-a-measurement-and-expiry", audit(tsource(clock_with(
    measurement={"start": claim("2026-01-01T00:00:00Z"), "end": claim("2026-02-01T00:00:00Z")}, expires_at=claim("2027-01-01T00:00:00Z")))))
V("temporal_source", "available-mode-proof", available())
V("temporal_source", "available-mode-keyword-arguments", kwargs=dict(zip(("source", "files", "proof", "policy", "settings", "checkpoint_time"), available(), strict=True)))
V("temporal_source", "available-mode-observed-at-the-source", available(source=tsource(observed=PROOF_OBSERVED)))
V("temporal_source", "available-mode-receipt-issued-at-publication", available(proof_of(issued=PARENT_PUBLISHED)))
V("temporal_source", "available-mode-observed-at-the-checkpoint", [*available()[:2], {**proof_of(), "observed_at": "2026-09-02T00:00:00Z"}, *available()[3:]])
V("temporal_source", "available-mode-does-not-need-observation-by-the-cutoff", available(source=tsource(observed="2026-08-31T00:00:01Z"), proof=
                                                                                         {**proof_of(tsource(observed="2026-08-31T00:00:01Z")), "observed_at": "2026-08-31T00:00:02Z"}))
R("temporal_source", "observed-one-microsecond-after-the-checkpoint", TS_AFTER, TS_OBSERVED,
  audit(tsource(observed="2026-03-20T00:00:00.000001Z"), checkpoint=datetime(2026, 3, 20, tzinfo=UTC)))
R("temporal_source", "observed-invalid", TIMESTAMP, ('instant(source["observed_at"])', 1), audit(tsource(observed="yesterday")))
R("temporal_source", "cutoff-invalid", TIMESTAMP, ('instant(settings["cutoff"])', 2), audit(settings={**AUDIT, "cutoff": "x"}))
CASES.refusal("temporal_source", "settings-without-cutoff", args=audit(settings={"mode": "historical-audit"}), raises=KEY_ERROR, message="'cutoff'",
              guard=('instant(settings["cutoff"])', 2))
CASES.refusal("temporal_source", "descriptor-without-temporal", args=audit({**tsource(), "descriptor": {"evidence_root": None}}), raises=KEY_ERROR,
              message="'temporal'", guard=SOURCE_TIMES)
CASES.refusal("temporal_source", "descriptor-without-root", args=audit({**tsource(), "descriptor": {"temporal": source_clock(PARENT_PUBLISHED)}}),
              raises=KEY_ERROR, message="'evidence_root'", guard=('source["descriptor"]["evidence_root"]', 1))
CASES.refusal("temporal_source", "source-without-observation", args=audit({k: v for k, v in tsource().items() if k != "observed_at"}), raises=KEY_ERROR,
              message="'observed_at'", guard=('instant(source["observed_at"])', 1))
for slug, clock, reason, guard in (
        ("temporal-metadata-empty", {}, "temporal_metadata_unsupported", SOURCE_TIMES),
        ("temporal-schema-other", clock_with(schema_version="evidence-temporal-source/v2"), "temporal_contract_unsupported", SOURCE_TIMES),
        ("published-after-it-was-available", clock_with(published_at=claim("2026-03-11T00:00:00Z")), "temporal_publication_order_invalid", SOURCE_TIMES),
        ("publication-unknown", clock_with(published_at={"value": None, "basis": "unknown"}), "temporal_availability_unknown", QUALIFY),
        ("published-after-the-cutoff", clock_with(published_at=claim("2026-09-01T00:00:00Z"), available_at=claim("2026-09-01T00:00:00Z")), "temporal_future_publication", QUALIFY),
        ("expired-at-the-cutoff", clock_with(expires_at=claim(INPUT_CUTOFF)), "temporal_expired_at_cutoff", QUALIFY),
        ("measurement-incomplete-at-the-cutoff", clock_with(measurement={"start": claim("2026-01-01T00:00:00Z"), "end": claim("2026-09-01T00:00:00Z")}),
         "temporal_measurement_incomplete_at_cutoff", QUALIFY)):
    CASES.refusal("temporal_source", f"clock-{slug}", args=audit(tsource(clock)), raises=INVALID, message=reason, guard=guard)
R("temporal_source", "not-observed-by-the-cutoff-in-audit-mode", "temporal_not_host_observed_at_cutoff", QUALIFY, audit(tsource(observed="2026-08-31T00:00:01Z")))
R("temporal_source", "current-mode-takes-no-proof", "snapshot_unexpected_availability_proof", "proof is None", audit(settings={**AUDIT, "mode": "current"}, proof=0))
for slug, proof_args in (("empty", None),):
    if proof_args is None:
        base = available()
        proof_args = [*base[:2], {"missing-event": {k: v for k, v in base[2].items() if k != "event_id"}, "list": [base[2]], "empty": {}}[slug], *base[3:]]
    R("temporal_source", f"proof-{slug}", OBJECT, 'fields(proof, {"body", "event_id", "observed_at"})', proof_args)
R("temporal_source", "proof-event-invalid", DIGEST_INVALID, 'digest(proof["event_id"])', with_proof(event_id="e"))
R("temporal_source", "proof-observation-invalid", TIMESTAMP, 'instant(proof["observed_at"])', with_proof(observed_at="noon"))
OBSERVATION = "snapshot_availability_observation_invalid"
OBSERVATION_CHECK = 'instant(source["observed_at"]) <= observed <= checkpoint_time'
R("temporal_source", "proof-observed-before-the-source", OBSERVATION, OBSERVATION_CHECK, with_proof(observed_at="2026-03-19T23:59:59Z"))
R("temporal_source", "proof-observed-after-the-checkpoint", OBSERVATION, OBSERVATION_CHECK, with_proof(observed_at="2026-09-02T00:00:01Z"))
R("temporal_source", "proof-observed-one-microsecond-late", OBSERVATION, OBSERVATION_CHECK, with_proof(observed_at="2026-09-02T00:00:00.000001Z"))
RECEIPT_CALL = 'availability_receipt(proof["body"], record)'
RECEIPT = "payload"


def receipt_problem(slug, args, reason):
    CASES.refusal("temporal_source", f"availability-{slug}", args=args, raises=INVALID, message=reason, guard=RECEIPT_CALL)


base = available()
receipt_problem("body-not-an-object", with_proof(body=[1]), "invalid_object_fields")
receipt_problem("body-source-id-other", with_body(source_id="other"), "availability_source_binding_mismatch")
receipt_problem("body-revision-not-a-digest", with_body(source_revision="x"), "invalid_digest")
receipt_problem("payload-schema-other", available(proof_of(edit=lambda receipt: receipt.update(schema_version="evidence-availability-receipt/v2"))),
                "availability_revision_binding_mismatch")
receipt_problem("asserting-principal-differs-from-the-source", available(proof_of(asserting="judge")), "availability_asserting_principal_mismatch")
receipt_problem("asserting-principal-invalid", available(proof_of(asserting="a b")), "invalid_identity")
receipt_problem("published-time-differs", available(proof_of(edit=lambda receipt: receipt.update(published_at="2026-03-09T00:00:00Z"))), "availability_timestamp_binding_mismatch")
receipt_problem("published-time-invalid", available(proof_of(edit=lambda receipt: receipt.update(published_at="2026-03-10"))), "timestamp_requires_explicit_timezone")
receipt_problem("method-unsupported", available(proof_of(edit=lambda receipt: receipt.update(method="self-attested"))), "availability_method_unsupported")
receipt_problem("no-proof-artifacts", available(proof_of(edit=lambda receipt: receipt.update(proof_artifacts=[]))), "invalid_list_bound")
receipt_problem("proof-artifact-missing", available(proof_of(edit=lambda receipt: receipt["proof_artifacts"][0].update(path="other.txt"))), "availability_proof_artifact_missing_or_duplicate")
receipt_problem("proof-artifact-bytes-differ", available(proof_of(edit=lambda receipt: receipt["proof_artifacts"][0].update(content_hash=D2))), "availability_proof_artifact_mismatch")
receipt_problem("proof-artifact-path-unsafe", available(proof_of(edit=lambda receipt: receipt["proof_artifacts"][0].update(path="../proof.txt"))), "unsafe_artifact_path")
REVISION_BINDING = "snapshot_availability_revision_mismatch"
R("temporal_source", "proof-for-another-revision", REVISION_BINDING, 'proof["body"]["source_revision"] == source["source_revision"]',
  available(proof_of(tsource(revision=D2))))
AUTHENTICATE = 'authenticate(proof["body"]["receipt"], "availability", policy, observed)'
R("temporal_source", "receipt-signature-wrong", "snapshot_signature_mismatch", AUTHENTICATE, with_body(receipt={
    **proof_of()["body"]["receipt"], "authentication": {**proof_of()["body"]["receipt"]["authentication"], "signature": "0" * 64}}))
R("temporal_source", "receipt-signed-for-another-role", SUPPORTED, AUTHENTICATE, available(proof_of(role="usage", principal="owner")))
R("temporal_source", "receipt-expired-at-the-observation", OUTSIDE, AUTHENTICATE, available(proof_of(expires="2026-03-25T00:00:00Z")))
R("temporal_source", "receipt-principal-not-authorized", AUTHORIZED, AUTHENTICATE, available(proof_of(principal="judge")))
NOT_INDEPENDENT = "snapshot_availability_not_independent"
INDEPENDENT = 'supplier is not None and supplier["controller"] != auth["controller"]'
R("temporal_source", "asserting-principal-unknown-to-the-policy", NOT_INDEPENDENT, INDEPENDENT,
  available(proof_of(tsource(source_clock(PARENT_PUBLISHED, "ghost")), asserting="ghost"), source=tsource(source_clock(PARENT_PUBLISHED, "ghost"))))
V("temporal_source", "asserting-principal-of-another-controller", available(proof_of(tsource(source_clock(PARENT_PUBLISHED, "judge")), asserting="judge"),
                                                                              source=tsource(source_clock(PARENT_PUBLISHED, "judge"))))
R("temporal_source", "receipt-issued-before-publication", "snapshot_availability_receipt_precedes_publication",
  'instant(payload["available_at"]) <= instant(auth["issued_at"])', available(proof_of(issued="2026-03-09T23:59:59Z")))
R("temporal_source", "receipt-issued-long-before-publication", "snapshot_availability_receipt_precedes_publication",
  'instant(payload["available_at"]) <= instant(auth["issued_at"])', available(proof_of(issued="2026-01-02T00:00:00Z")))


# A filing slice of the market-evidence profile: one issuer, one quarterly revenue fact, one policy file.
def market_files(**changes):
    terms = b"terms\n"
    page = canon({"cik": 123, "taxonomy": "us-gaap", "tag": "Revenue", "entityName": "Issuer", "units": {"USD": [
        {"val": 100, "start": "2026-01-01", "end": "2026-06-30", "accn": "123-26-001", "form": "10-Q", "filed": "2026-08-01", "fy": 2026,
         "fp": "Q2", "frame": "CY2026Q2"}]}})
    document = {"schema_version": "market-evidence/v1", "profile": "market_evidence/v1", "source_id": "src:t", "route": "sec-company-concept",
                "request": {"issuer_id": "issuer-a", "cik": "0000000123", "taxonomy": "us-gaap", "tag": "Revenue", "units": ["USD"],
                            "periods": [{"start": "2026-01-01", "end": "2026-06-30"}], "accessions": ["123-26-001"]},
                "listings": [{"issuer_id": "issuer-a", "listing_id": "listing-a", "provider_id": "provider-a", "venue": "XNAS", "symbol": "AAA",
                              "issuer_name": "Issuer", "valid_from": "2020-01-01T00:00:00Z", "valid_to": None, "currency": "USD",
                              "status": "active", "status_at": "2026-08-01T00:00:00Z"}],
                "provenance": {"provider": "sec", "retrieved_at": "2026-08-02T00:00:00Z",
                               "policy_reference": {"policy_id": "market-terms", "policy_revision": "1", "artifact": ref("terms.txt", terms)},
                               "durable_slice_id": "host-slice:one", "retrieval_instructions": "Ask the host.", "conflicts": [], "excluded": [],
                               "universe": {"as_of": "2026-08-01T00:00:00Z", "coverage": "not-applicable", "listing_ids": [], "artifact": None},
                               "corporate_action_coverage": "not-applicable", "corporate_actions": []},
                "pages": [{"artifact": ref("page.json", page), "request_token": None}],
                "artifacts": [{"path": "page.json", **bind(page), "role": "input"}, {"path": "terms.txt", **bind(terms), "role": "provenance"}]}
    document.update(changes)
    return {"evidence/market-record.json": canon(document), "evidence/page.json": page, "evidence/terms.txt": terms}


MARKET_CLOCK = clock_with(published_at=claim("2026-08-01T00:00:00Z"), available_at=claim("2026-08-01T00:00:00Z"),
                          claimed_retrieved_at=claim("2026-08-02T00:00:00Z"),
                          measurement={"start": claim("2026-01-01T00:00:00Z"), "end": claim("2026-06-30T00:00:00Z")})
MARKET_OBSERVED = "2026-08-03T00:00:00Z"


def market(files=None, clock=None, observed=MARKET_OBSERVED, **kwargs):
    return audit(tsource(MARKET_CLOCK if clock is None else clock, observed=observed, root="evidence"), files=market_files() if files is None else files, **kwargs)


MARKET_VALIDATE = 'validate_market(source["source_id"], originals)'
MARKET_QUALIFY = ('qualify_market_cutoff(validate_market(source["source_id"], originals), times, cutoff,\n'
                  '                                  instant(source["observed_at"]))')
V("temporal_source", "market-record", market())
V("temporal_source", "market-record-retrieved-at-the-observation", market(observed="2026-08-02T00:00:00Z"))
V("temporal_source", "market-record-claim-of-retrieval-unknown", market(clock=clock_with(
    published_at=claim("2026-08-01T00:00:00Z"), available_at=claim("2026-08-01T00:00:00Z"),
    measurement={"start": claim("2026-01-01T00:00:00Z"), "end": claim("2026-06-30T00:00:00Z")})))
CASES.refusal("temporal_source", "market-record-of-another-source", args=market(files=market_files(source_id="other")), raises=INVALID,
              message="market_source_identity_mismatch", guard=MARKET_VALIDATE)
CASES.refusal("temporal_source", "market-record-unsupported-route", args=market(files=market_files(route="other")), raises=INVALID,
              message="unsupported_market_route", guard=MARKET_VALIDATE)
CASES.refusal("temporal_source", "market-record-artifact-changed", args=market(files={**market_files(), "evidence/terms.txt": b"changed\n"}), raises=INVALID,
              message="artifact_content_mismatch", guard=MARKET_VALIDATE)
CASES.refusal("temporal_source", "market-record-unreferenced-file", args=market(files={**market_files(), "evidence/extra.txt": b"x"}), raises=INVALID,
              message="artifact_closure_incomplete", guard=MARKET_VALIDATE)
CASES.refusal("temporal_source", "market-record-incomplete-scope", args=market(files=market_files(provenance={
    **json.loads(market_files()["evidence/market-record.json"])["provenance"], "conflicts": ["two values"]})), raises=INVALID,
    message="market_scope_incomplete", guard=MARKET_QUALIFY)
CASES.refusal("temporal_source", "market-record-retrieval-differs-from-the-claim", args=market(clock=clock_with(
    published_at=claim("2026-08-01T00:00:00Z"), available_at=claim("2026-08-01T00:00:00Z"), claimed_retrieved_at=claim("2026-08-02T00:00:01Z"),
    measurement={"start": claim("2026-01-01T00:00:00Z"), "end": claim("2026-06-30T00:00:00Z")}), observed="2026-08-03T00:00:00Z"), raises=INVALID,
    message="market_retrieval_time_mismatch", guard=MARKET_QUALIFY)
CASES.refusal("temporal_source", "market-record-without-a-measurement", args=market(clock=clock_with(
    published_at=claim("2026-08-01T00:00:00Z"), available_at=claim("2026-08-01T00:00:00Z"), claimed_retrieved_at=claim("2026-08-02T00:00:00Z"))), raises=INVALID,
    message="market_measurement_interval_required", guard=MARKET_QUALIFY)
CASES.refusal("temporal_source", "market-record-filed-after-publication", args=market(clock=clock_with(
    published_at=claim("2026-07-31T00:00:00Z"), available_at=claim("2026-07-31T00:00:00Z"), claimed_retrieved_at=claim("2026-08-02T00:00:00Z"),
    measurement={"start": claim("2026-01-01T00:00:00Z"), "end": claim("2026-06-30T00:00:00Z")})), raises=INVALID,
    message="market_filing_outside_qualified_interval", guard=MARKET_QUALIFY)
CASES.refusal("temporal_source", "market-record-not-json", args=market(files={"evidence/market-record.json": b"{"}), raises=INVALID, message="invalid_evidence_json",
              guard=MARKET_VALIDATE)

# ----------------------------------------------------------------------------- execution
NOW = datetime(2026, 9, 2, tzinfo=UTC)
EXEC_POLICY = {**MINI, "principals": {"owner": {"controller": "ctl-owner", "roles": ["generator"], "keys": {"owner-key": SECRETS["owner-key"]}},
                                      "judge": {"controller": "ctl-judge", "roles": ["evaluator"], "keys": {"judge-key": SECRETS["judge-key"]}}}}
RECORD_ID = "evidence-execution-record/v1"
RECEIPT_ID = "evidence-verification-receipt/v1"
EXEC_KEYS = ("files", "source_id", "policy", "clock")


def run(version=1, *, files_edit=None, historical=None, clock=NOW, policy=EXEC_POLICY, source_id=CHILD_ID, **edits):
    """The arguments of one call of ``execution``: the run's files as a snapshot holds them under their evidence root."""
    world = assemble(version, **edits)
    files = {path[len("evidence/"):]: data for path, data in world["files"][world["child"]["source_revision"]].items() if path.startswith("evidence/")}
    if files_edit:
        files_edit(files)
    historical = version >= 3 if historical is None else historical
    return [files, source_id, policy, clock], ({"historical": True} if historical else None)


def alone(record):
    """No receipt: enough for every refusal that comes before the receipts are read."""
    record["receipts"] = []


def set_payload(**changes):
    return lambda payload: payload.update(changes)


def set_receipt(**changes):
    return lambda receipt: receipt.update(changes)


def post_payload(**changes):
    """Changes the first generation record after it was signed (a refusal that precedes its authentication)."""
    def hook(record):
        record["records"][0]["payload"].update(changes)
        alone(record)
    return hook


def post_receipt(**changes):
    return lambda record: record["receipts"][0]["payload"].update(changes)


def without_payload_field(key):
    def hook(record):
        del record["records"][0]["payload"][key]
        alone(record)
    return hook


def without_receipt_field(key):
    return lambda record: record["receipts"][0]["payload"].pop(key)


def first_payload(record):
    return record["records"][0]["payload"]


def later(record, **changes):
    """A second generation record: a copy of the first, signed afresh by its generator after the first one finished."""
    payload = {**copy.deepcopy(first_payload(record)), "started_at": "2026-09-01T00:12:00Z", "finished_at": "2026-09-01T00:14:00Z", "run_id": "run-2", **changes}
    return sign(payload, "generator", "owner", "2026-09-01T00:25:00Z")


def with_records(*makers):
    """The first record followed by records made from it; each maker is called with the first record and the ids so far."""
    def hook(record):
        ids = [ident(RECORD_ID, first_payload(record))]
        for maker in makers:
            envelope = maker(record, ids)
            record["records"].append(envelope)
            ids.append(ident(RECORD_ID, envelope["payload"]))
    return hook


EX_RECORD_FIELDS = ('fields(document(files["execution-record.json"]), {"schema_version", "profile", "source_id", "selected_record_id",\n'
                    '                                                               "selected_receipt_id", "artifacts", "records", "receipts"})')
EX_PAYLOAD_FIELDS = ('fields(envelope.get("payload"), {\n            "record_type", "episode_id", "task_id", "run_id", "problem_id", "input_group_id", "held_out_role",\n'
                     '            "generating_agent", "predecessor", "hypothesis", "inputs", "patch", "workspace", "environment", "dependencies",\n'
                     '            "container", "tool", "model", "parameters", "seed", "started_at", "finished_at", "outputs", "logs", "outcome",\n'
                     '            "units", "warnings", "limits", "verification_scope", "temporal",\n        })')
EX_RECEIPT_FIELDS = ('fields(envelope.get("payload"), {"record_type", "target_record_id", "episode_id", "task_id", "run_id", "evaluator",\n'
                     '                                                  "scope", "started_at", "finished_at", "outcome", "assertions", "counts", "logs", "warnings", "limits"})')
EX_MEMBER = ('path != "execution-record.json" and path not in members and path in files\n                and type(member["size_bytes"]) is int\n'
             '                and {key: member[key] for key in ("content_hash", "size_bytes")} == binding(files[path]),\n                "snapshot_execution_member_mismatch")')
EX_HISTORY = ('digest(link) in records and records[link]["record_type"] == kind\n                        and all(records[link][field] == payload[field] for field in ("episode_id", "task_id"))\n'
              '                        and instant(records[link]["finished_at"]) <= instant(payload["started_at"]), "snapshot_execution_history_invalid")')
EX_WORKSPACE = ('payload["workspace"] == {"scope": "declared-input-artifacts", "content_hash": identifier(\n'
                '            "evidence-artifact-closure/v1", {path: binding(files[path]) for path in references})}, "snapshot_workspace_binding_invalid")')
EX_PARAMETERS = ('isinstance(payload["parameters"], dict) and len(payload["parameters"]) <= 128\n'
                 '                and (type(payload["seed"]) is int or payload["seed"] in ("unknown", "not-applicable")), "snapshot_execution_parameters_invalid")')
EX_UNITS = ('isinstance(payload["units"], dict) and len(payload["units"]) <= 128\n'
            '                and all(isinstance(k, str) and isinstance(v, str) for k, v in payload["units"].items()), "snapshot_units_invalid")')
EX_TEMPORAL = ('temporal["mode"] in {"current", "historical-audit", "historical-available"}\n'
               '                and (temporal["mode"] == "current") == (temporal["cutoff"] is None), "snapshot_execution_temporal_invalid")')
EX_CONTEXT_INPUT = ('all(not isinstance(model[field], dict) or model[field]["path"] in input_paths for field in ("prompt", "context")),\n'
                    '                    "execution_historical_context_input_required")')
EX_TARGET = ('payload["record_type"] == "verification-receipt" and target_id in records\n'
             '                and records[target_id]["record_type"] == "observation", "snapshot_receipt_target_invalid")')
EX_SCOPE = ('all(payload[key] == target[key] for key in ("episode_id", "task_id", "run_id"))\n'
            '                and payload["scope"] == target["verification_scope"], "snapshot_receipt_scope_mismatch")')
EX_INTERVAL = ('instant(target["finished_at"]) <= instant(payload["started_at"]) <= instant(payload["finished_at"]),\n'
               '                "snapshot_receipt_interval_invalid")')
EX_EVALUATOR = ('auth["principal"] == payload["evaluator"] and instant(payload["finished_at"]) <= instant(auth["issued_at"])\n'
                '                and auth["controller"] != authentication[target_id]["controller"], "snapshot_evaluator_not_independent")')
EX_COUNTS = ('isinstance(payload["counts"], dict) and all(type(v) is int for v in payload["counts"].values())\n'
             '                and payload["counts"] == counts, "snapshot_assertion_counts_invalid")')
EX_PASSING = 'payload["outcome"] != "passed" or checks == expected and counts["passed"] == len(expected),\n                "snapshot_passing_scope_incomplete")'
EX_SELECTED = ('target is not None and target["record_type"] == "observation" and receipt is not None\n'
               '            and receipt["target_record_id"] == record["selected_record_id"], "snapshot_selected_receipt_missing")')
EX_GENERATOR = ('auth["principal"] == payload["generating_agent"] and instant(payload["finished_at"]) <= instant(auth["issued_at"]),\n'
                '                "snapshot_generator_binding_invalid")')


# The multi-line conditions above end with the reason handed to ``require``; a guard is the condition alone.
for _name in ("EX_MEMBER", "EX_HISTORY", "EX_WORKSPACE", "EX_PARAMETERS", "EX_UNITS", "EX_TEMPORAL", "EX_CONTEXT_INPUT", "EX_TARGET", "EX_SCOPE",
              "EX_INTERVAL", "EX_EVALUATOR", "EX_COUNTS", "EX_PASSING", "EX_SELECTED", "EX_GENERATOR"):
    globals()[_name] = re.sub(r',\s*"[a-z_]+"\)$', "", globals()[_name])
    globals()[_name] = re.sub(r',\n\s*"[a-z_]+"\)$', "", globals()[_name])
EX_PASSING = EX_PASSING.rstrip(",")


EX_BINDING = '{key: member[key] for key in ("content_hash", "size_bytes")} == binding(files[path])'


def exec_value(slug, version=1, **options):
    call, keywords = run(version, **options)
    V("execution", slug, call, keywords)


def exec_refusal(slug, reason, guard, version=1, backstop=(), **options):
    call, keywords = run(version, **options)
    R("execution", slug, reason, guard, call, keywords, backstop=backstop)


def counts_for(**counts):
    return {"failed": 0, "inconclusive": 0, "passed": 0, "skipped": 0, **counts}


def strings(count, text="x"):
    return [text] * count


# ---- accepted runs
exec_value("current-run")
exec_value("historical-run", 3)
call, keywords = run(3)
V("execution", "historical-run-keyword-arguments", kwargs={**dict(zip(EXEC_KEYS, call, strict=True)), **keywords})
exec_value("historical-available-run", 3, input_mode="available")
exec_value("current-run-where-history-is-allowed", 1, historical=True)
exec_value("simulation-run", 4)
exec_value("failed-run-is-a-negative-example", payload=set_payload(outcome="failed"),
           receipt=set_receipt(outcome="failed", counts=counts_for(failed=1), assertions=[{"check_id": "c1", "outcome": "failed", "expected": "x", "actual": "y", "comparison": "equal"}]))
exec_value("clock-at-the-last-issue", clock=datetime(2026, 9, 1, 0, 30, tzinfo=UTC))
exec_value("receipt-issued-at-the-finish", payload=set_payload(finished_at=GENERATOR_ISSUED), receipt=set_receipt(started_at=GENERATOR_ISSUED, finished_at=GENERATOR_ISSUED))
exec_value("receipt-starts-when-the-run-finished", receipt=set_receipt(started_at=FINISHED))
exec_value("receipt-starts-and-finishes-together", receipt=set_receipt(started_at=RECEIPT_STARTED, finished_at=RECEIPT_STARTED))
exec_value("run-starts-and-finishes-together", payload=set_payload(finished_at=STARTED), receipt=set_receipt(started_at=STARTED, finished_at=STARTED))
exec_value("seed-integer", payload=set_payload(seed=7))
exec_value("seed-not-applicable", payload=set_payload(seed="not-applicable"))
exec_value("held-out-roles", payload=set_payload(held_out_role="validation"))
exec_value("unspecified-role", payload=set_payload(held_out_role="unspecified"))
exec_value("parameters-and-units-at-their-limits", payload=set_payload(parameters={f"p{i:03d}": i for i in range(128)}, units={f"u{i:03d}": "v" for i in range(128)}))
exec_value("text-lists-at-their-limits", 3, payload=lambda payload: (payload.update(warnings=strings(128), limits=[*strings(127), "y" * 4096]),
                                                                     payload["temporal"].update(limitations=strings(128, ""))),
           receipt=set_receipt(warnings=[*strings(127), "z" * 4096], limits=strings(128)))
exec_value("several-assertions", payload=lambda payload: payload["verification_scope"].update(checks=["c1", "c2", "c3"]),
           receipt=lambda receipt: (receipt["scope"].update(checks=["c1", "c2", "c3"]), receipt.update(
               assertions=[{"check_id": c, "outcome": "passed", "expected": 1, "actual": 1, "comparison": "equal"} for c in ("c3", "c1", "c2")],
               counts=counts_for(passed=3))))
exec_value("every-assertion-outcome-is-counted", payload=lambda payload: (payload["verification_scope"].update(checks=["c1", "c2", "c3", "c4"]), payload.update(outcome="failed")),
           receipt=lambda receipt: (receipt["scope"].update(checks=["c1", "c2", "c3", "c4"]), receipt.update(
               outcome="failed", assertions=[{"check_id": c, "outcome": o, "expected": 1, "actual": 1, "comparison": "equal"}
                                             for c, o in (("c1", "passed"), ("c2", "failed"), ("c3", "skipped"), ("c4", "inconclusive"))],
               counts=counts_for(passed=1, failed=1, skipped=1, inconclusive=1))))

# ---- the record document and its member list
RECORD_MISSING = '"execution-record.json" in files'
call, keywords = run(1, files_edit=lambda files: files.clear())
R("execution", "no-files", "snapshot_execution_record_missing", RECORD_MISSING, call, keywords)
for slug, data, reason in (("not-json", b"{", INVALID_JSON), ("list", b"[]", "snapshot_object_required"),
                           ("duplicate-key", b'{"a":1,"a":2}', "snapshot_duplicate_json_key"), ("nan", b'{"a":NaN}', "snapshot_nonfinite_number")):
    exec_refusal(f"record-{slug}", reason, 'document(files["execution-record.json"])', files_edit=lambda files, data=data: files.update({"execution-record.json": data}))
exec_refusal("record-not-bytes", BYTE_BOUND, 'document(files["execution-record.json"])', files_edit=lambda files: files.update({"execution-record.json": "{}"}))
for slug, hook in (("empty", lambda record: record.clear()),):
    exec_refusal(f"record-fields-{slug}", OBJECT, EX_RECORD_FIELDS, record=hook)
CONTRACT_INVALID = "snapshot_execution_contract_invalid"
exec_refusal("record-schema-other", CONTRACT_INVALID, 'record["schema_version"] == "execution-evidence/v1"', record=lambda record: record.update(schema_version="execution-evidence/v2"))
exec_refusal("record-profile-other", CONTRACT_INVALID, 'record["profile"] == "execution_evidence/v1"', record=lambda record: record.update(profile="execution_evidence/v2"))
call, keywords = run(1)
R("execution", "record-source-id-not-text", CONTRACT_INVALID, 'record["source_id"] == source_id', [call[0], None, *call[2:]], keywords)
exec_refusal("artifacts-one-over-the-limit", LIST_BOUND, 'items(record["artifacts"], 255)', record=lambda record: record.update(artifacts=[{}] * 256))
exec_refusal("artifacts-at-the-limit-reach-the-members", OBJECT, 'fields(member, {"path", "content_hash", "size_bytes", "role"})', record=lambda record: record.update(artifacts=[{}] * 255))
exec_refusal("member-path-unsafe", PATH, "path_name(member[\"path\"])", record=lambda record: record["artifacts"][0].update(path="../tool.txt"))
MEMBER = "snapshot_execution_member_mismatch"
exec_refusal("member-is-the-record-itself", MEMBER, 'path != "execution-record.json"', record=lambda record: record["artifacts"][0].update(path="execution-record.json"),
            backstop=EX_BINDING)
exec_refusal("member-listed-twice", MEMBER, "path not in members", record=lambda record: record["artifacts"].append(dict(record["artifacts"][0])))
exec_refusal("member-without-a-file", MEMBER, ("path in files", 1), record=lambda record: record["artifacts"][0].update(path="missing.txt"))
for slug, size in (("float", 1.0),):
    exec_refusal(f"member-size-{slug}", MEMBER, ('type(member["size_bytes"]) is int', 1), record=lambda record, size=size: record["artifacts"][0].update(size_bytes=size))
exec_refusal("member-size-text", MEMBER, ('type(member["size_bytes"]) is int', 1), record=lambda record: record["artifacts"][0].update(size_bytes="1"), backstop=EX_BINDING)
exec_refusal("member-hash-not-a-digest", MEMBER, EX_BINDING, record=lambda record: record["artifacts"][0].update(content_hash="x"))
exec_refusal("member-without-the-record-listed-only", "snapshot_execution_closure_incomplete", 'set(files) == {"execution-record.json", *members}',
            files_edit=lambda files: files.update({"extra.txt": b"x"}), record=alone)
exec_refusal("no-records", LIST_BOUND, 'items(record["records"], 128, 1)', record=lambda record: record.update(records=[]))
exec_refusal("records-one-over-the-limit", LIST_BOUND, 'items(record["records"], 128, 1)', record=lambda record: record.update(records=[{}] * 129))
exec_refusal("records-at-the-limit-reach-their-payloads", OBJECT, EX_PAYLOAD_FIELDS, record=lambda record: record.update(records=[{}] * 128))
CASES.refusal("execution", "record-envelope-not-an-object", args=run(1, record=lambda record: record.update(records=[5]))[0], raises="builtins.AttributeError",
              message="'int' object has no attribute 'get'", guard=('envelope.get("payload")', 1))

# ---- the generation records
call, keywords = run(1)
OUTCOME = "snapshot_execution_outcome_invalid"
RECORD_TYPE = 'payload["record_type"] in {"observation", "hypothesis"}'
OUTCOME_CHECK = ('payload["outcome"] in OUTCOMES', 1)
exec_refusal("record-type-unknown", OUTCOME, RECORD_TYPE, record=post_payload(record_type="note"))
exec_refusal("outcome-none", OUTCOME, OUTCOME_CHECK, record=post_payload(outcome=None))
exec_refusal("hypothesis-failed", "snapshot_hypothesis_outcome_invalid", 'payload["record_type"] != "hypothesis" or payload["outcome"] == "inconclusive"',
             record=post_payload(record_type="hypothesis", outcome="failed"))
for key in ("episode_id", "generating_agent"):
    exec_refusal(f"{key.replace('_', '-')}-invalid", IDENTITY, "name(payload[key])", record=post_payload(**{key: "a b"}))
exec_refusal("run-identifiers-are-checked-in-order", IDENTITY, "name(payload[key])", record=post_payload(episode_id=None, generating_agent=None))
HELD_OUT = "snapshot_held_out_role_invalid"
for slug, role in (("none", None), ("list", ["training"])):
    if slug == "list":
        CASES.refusal("execution", f"held-out-role-{slug}", args=run(1, record=post_payload(held_out_role=role))[0], raises="builtins.TypeError",
                      message="cannot use 'list' as a set element (unhashable type: 'list')", guard='payload["held_out_role"] in {"training", "validation", "held-out", "unspecified"}')
    else:
        exec_refusal(f"held-out-role-{slug}", HELD_OUT, 'payload["held_out_role"] in {"training", "validation", "held-out", "unspecified"}', record=post_payload(held_out_role=role))
INTERVAL_EXEC = "snapshot_execution_interval_invalid"
exec_refusal("finished-before-started", INTERVAL_EXEC, ('instant(payload["started_at"]) <= instant(payload["finished_at"])', 1), record=post_payload(finished_at="2026-08-31T23:59:59Z"))
exec_refusal("finished-one-second-before-started", INTERVAL_EXEC, ('instant(payload["started_at"]) <= instant(payload["finished_at"])', 1), record=post_payload(started_at="2026-09-01T00:10:01Z"))
exec_refusal("started-invalid", TIMESTAMP, ('instant(payload["started_at"])', 1), record=post_payload(started_at="start"))
exec_refusal("finished-invalid", TIMESTAMP, ('instant(payload["finished_at"])', 1), record=post_payload(finished_at=None))
GENERATOR = 'authenticate(envelope, "generator", policy, clock)'
exec_refusal("generator-signature-wrong", "snapshot_signature_mismatch", GENERATOR, record=lambda record: (alone(record), record["records"][0]["authentication"].update(signature="0" * 64)))
exec_refusal("generator-signed-for-the-evaluator-role", SUPPORTED, GENERATOR, record=lambda record: (alone(record), record.update(records=[sign(first_payload(record), "evaluator", "judge", GENERATOR_ISSUED)])))
exec_refusal("generator-expired", OUTSIDE, GENERATOR, clock=datetime(2026, 12, 1, tzinfo=UTC), record=alone)
exec_refusal("generator-principal-unknown", AUTHORIZED, GENERATOR, policy={**EXEC_POLICY, "principals": {"judge": EXEC_POLICY["principals"]["judge"]}}, record=alone)
exec_refusal("generator-key-revoked", REVOKED, GENERATOR, policy={**EXEC_POLICY, "revoked_keys": ["owner-key"]}, record=alone)
BINDING = "snapshot_generator_binding_invalid"
exec_refusal("generator-is-another-agent", BINDING, 'auth["principal"] == payload["generating_agent"]', payload=set_payload(generating_agent="someone"), record=alone)
exec_refusal("generator-finished-after-the-issue", BINDING, ('instant(payload["finished_at"]) <= instant(auth["issued_at"])', 1),
             payload=set_payload(finished_at="2026-09-01T00:20:01Z"), record=alone)
exec_refusal("record-twice", "snapshot_execution_record_duplicate", "rid not in records",
             record=lambda record: (alone(record), record["records"].append(dict(record["records"][0]))))

# ---- links between generation records
HISTORY = "snapshot_execution_history_invalid"
LINK = EX_HISTORY
HYPOTHESIS_PREDECESSOR = 'records[payload["hypothesis"]]["predecessor"] == payload["predecessor"]'


def observation_after(record, ids, **changes):
    return later(record, predecessor=ids[0], **changes)


def hypothesis_of(record, ids, **changes):
    return later(record, record_type="hypothesis", outcome="inconclusive", predecessor=ids[0], run_id="run-h", **changes)


CONCLUDED = {"started_at": "2026-09-01T00:15:00Z", "finished_at": "2026-09-01T00:16:00Z"}


def conclusion(record, ids, **changes):
    return later(record, **{"hypothesis": ids[1], "predecessor": ids[0], "run_id": "run-c", **CONCLUDED, **changes})


exec_value("observation-after-an-observation", record=with_records(observation_after))
exec_value("observation-starting-when-its-predecessor-finished", record=with_records(lambda record, ids: observation_after(record, ids, started_at=FINISHED)))
exec_value("hypothesis-then-conclusion", record=with_records(hypothesis_of, conclusion))
exec_refusal("predecessor-of-another-task", HISTORY, LINK, record=with_records(lambda record, ids: observation_after(record, ids, task_id="other")))
exec_refusal("hypothesis-is-an-observation", HISTORY, LINK, record=with_records(lambda record, ids: later(record, hypothesis=ids[0])))
exec_refusal("hypothesis-not-a-digest", DIGEST_INVALID, LINK, record=with_records(lambda record, ids: later(record, hypothesis="x")))
exec_refusal("hypothesis-has-another-predecessor", HISTORY, HYPOTHESIS_PREDECESSOR, record=with_records(
    hypothesis_of, lambda record, ids: later(record, hypothesis=ids[1], run_id="run-c", **CONCLUDED)))
exec_refusal("predecessor-checked-before-the-hypothesis", DIGEST_INVALID, LINK, record=with_records(lambda record, ids: later(record, predecessor="x", hypothesis=D1)))

# ---- inputs
INPUT_FIELDS = 'fields(item, {"source_id", "revision_id", "artifact"})'
exec_refusal("inputs-one-over-the-limit", LIST_BOUND, 'items(payload["inputs"], minimum=1)', payload=set_payload(inputs=[{}] * 257), record=alone)
exec_refusal("inputs-at-the-limit-reach-their-fields", OBJECT, INPUT_FIELDS, payload=set_payload(inputs=[{}] * 256), record=alone)
exec_refusal("input-revision-invalid", DIGEST_INVALID, 'digest(item["revision_id"])', payload=lambda payload: payload["inputs"][0].update(revision_id="x"), record=alone)
exec_refusal("input-source-checked-before-the-revision", IDENTITY, 'name(item["source_id"])',
             payload=lambda payload: payload["inputs"][0].update(source_id="", revision_id=""), record=alone)
exec_refusal("input-twice", "snapshot_execution_input_duplicate", "identity not in inputs",
             payload=lambda payload: payload["inputs"].append(dict(payload["inputs"][0])), record=alone)
exec_value("two-inputs-of-one-artifact", payload=lambda payload: payload["inputs"].append({**payload["inputs"][0], "revision_id": D2}))
exec_refusal("input-artifact-hash-differs", ARTIFACT_INVALID, 'members[path]["content_hash"] == digest(reference["content_hash"])',
             payload=lambda payload: payload["inputs"][0]["artifact"].update(content_hash=D1), record=alone)
exec_refusal("workspace-none", "snapshot_workspace_binding_invalid", EX_WORKSPACE, payload=set_payload(workspace=None), record=alone)


# ---- the other artifacts a record names
def extra_file(path, data, role):
    """Adds a member of the closure: its file and its entry in the record's list."""
    def files_hook(files):
        files[path] = data

    def record_hook(record):
        record["artifacts"].append({"path": path, **bind(data), "role": role})
    return files_hook, record_hook


def both(*pairs):
    """One files hook and one record hook out of several ``extra_file`` results."""
    def files_hook(files):
        for pair in pairs:
            pair[0](files)

    def record_hook(record):
        for pair in pairs:
            pair[1](record)
    return files_hook, record_hook


def keep(*hooks):
    def apply_all(record):
        for hook in hooks:
            hook(record)
    return apply_all


def edit_payload(**changes):
    return lambda payload: payload.update(changes)


PATCH, ENV, DEP, CONT = (extra_file("patch.txt", b"p", "patch"), extra_file("env.txt", b"e", "environment"),
                         extra_file("dep.txt", b"d", "dependency"), extra_file("cont.txt", b"c", "environment"))
files_hook, record_hook = both(PATCH, ENV, DEP, CONT)


def environment_payload(payload):
    payload.update(patch=ref("patch.txt", b"p"), environment=ref("env.txt", b"e"), dependencies=ref("dep.txt", b"d"), container=ref("cont.txt", b"c"))
    payload["verification_scope"]["environment"] = payload["environment"]


def environment_receipt(receipt):
    receipt["scope"]["environment"] = ref("env.txt", b"e")


exec_value("patch-environment-dependencies-and-container-artifacts", files_edit=files_hook, record=record_hook, payload=environment_payload, receipt=environment_receipt)
exec_value("unknown-patch-environment-dependencies-and-container", payload=lambda payload: (payload.update(patch="unknown", environment="unknown", dependencies="unknown", container="unknown"),
                                                                                         payload["verification_scope"].update(environment="unknown")),
           receipt=lambda receipt: receipt["scope"].update(environment="unknown"))
FIELD_ROLES = (("patch", "patch.txt", b"p"), ("environment", "env.txt", b"e"), ("dependencies", "dep.txt", b"d"), ("container", "cont.txt", b"c"))

# ---- tool and model
TOOL_FIELDS = 'fields(payload["tool"], {"name", "version", "schema_version", "artifact"})'
MODEL_FIELDS = 'fields(payload["model"], {"identity", "weights", "adapter", "quantization", "prompt", "context"})'
exec_refusal("tool-none", OBJECT, TOOL_FIELDS, payload=set_payload(tool=None), record=alone)
for key in ("schema_version",):
    exec_refusal(f"tool-{key.replace('_', '-')}-invalid", IDENTITY, "name(tool[key])", payload=lambda payload, key=key: payload["tool"].update({key: "a b"}), record=alone)
exec_refusal("tool-artifact-not-a-member", ARTIFACT_INVALID, "path in members", payload=lambda payload: payload["tool"].update(artifact=ref("other.txt", b"t")), record=alone)
exec_refusal("model-none", OBJECT, MODEL_FIELDS, payload=set_payload(model=None), record=alone)
for key in ("quantization",):
    exec_refusal(f"model-{key}-invalid", IDENTITY, "name(model[key])", payload=lambda payload, key=key: payload["model"].update({key: ""}), record=alone)
PROMPT_FILES, PROMPT_RECORD = both(extra_file("prompt.txt", b"q", "input"), extra_file("context.txt", b"x", "context"))
exec_value("prompt-and-context-artifacts", files_edit=PROMPT_FILES, record=PROMPT_RECORD,
           payload=lambda payload: payload["model"].update(prompt=ref("prompt.txt", b"q"), context=ref("context.txt", b"x")))
exec_value("prompt-and-context-unknown", payload=lambda payload: payload["model"].update(prompt="unknown", context="unknown"))

# ---- parameters, units, outputs and logs
PARAMETERS = "snapshot_execution_parameters_invalid"
exec_refusal("parameters-one-over-the-limit", PARAMETERS, 'len(payload["parameters"]) <= 128', payload=set_payload(parameters={f"p{i:03d}": i for i in range(129)}), record=alone)
for slug, value in (("list", []), ):
    exec_refusal(f"parameters-{slug}", PARAMETERS, 'isinstance(payload["parameters"], dict)', payload=set_payload(parameters=value), record=alone)
for slug, seed in (("true", True), ):
    exec_refusal(f"seed-{slug}", PARAMETERS, 'type(payload["seed"]) is int or payload["seed"] in ("unknown", "not-applicable")', payload=set_payload(seed=seed), record=alone)
UNITS = "snapshot_units_invalid"
exec_refusal("units-one-over-the-limit", UNITS, 'len(payload["units"]) <= 128', payload=set_payload(units={f"u{i:03d}": "v" for i in range(129)}), record=alone)
for slug, value in (("list", []), ):
    exec_refusal(f"units-{slug}", UNITS, 'isinstance(payload["units"], dict)', payload=set_payload(units=value), record=alone)
for slug, value in (("integer", 1), ):
    exec_refusal(f"unit-value-{slug}", UNITS, 'all(isinstance(k, str) and isinstance(v, str) for k, v in payload["units"].items())', payload=set_payload(units={"u": value}), record=alone)
exec_refusal("parameters-checked-before-units", PARAMETERS, 'isinstance(payload["parameters"], dict)', payload=set_payload(parameters=None, units=None), record=alone)
OUTPUT = "(\"outputs\", {\"output\"})"
for key, role_file in (("outputs", ref("log.txt", b"l")), ("logs", ref("out.txt", b"o"))):
    exec_refusal(f"{key}-none", LIST_BOUND, "items(payload[key], minimum=1)", payload=lambda payload, key=key: payload.update({key: []}), record=alone)
    exec_refusal(f"{key}-one-over-the-limit", LIST_BOUND, "items(payload[key], minimum=1)", payload=lambda payload, key=key: payload.update({key: [{}] * 257}), record=alone)
    exec_refusal(f"{key}-at-the-limit-reach-their-fields", OBJECT, 'fields(reference, {"path", "content_hash"})', payload=lambda payload, key=key: payload.update({key: [{}] * 256}), record=alone)
    exec_refusal(f"{key}-of-another-role", ARTIFACT_INVALID, 'members[path]["role"] in allowed', payload=lambda payload, key=key, role_file=role_file: payload.update({key: [role_file]}), record=alone)
    exec_refusal(f"{key}-listed-twice", "snapshot_artifact_reference_duplicate", "len(paths) == len(set(paths))",
                 payload=lambda payload, key=key: payload.update({key: payload[key] * 2}), record=alone)

# ---- verification scope
SCOPE_FIELDS = 'fields(payload["verification_scope"], {"suite_revision", "suite", "checks", "environment"})'
exec_refusal("scope-none", OBJECT, SCOPE_FIELDS, payload=set_payload(verification_scope=None), record=alone)
exec_refusal("scope-suite-revision-invalid", IDENTITY, "name(scope[\"suite_revision\"])", payload=lambda payload: payload["verification_scope"].update(suite_revision="a b"), record=alone)
exec_refusal("scope-checks-none", LIST_BOUND, 'unique(scope["checks"], minimum=1)', payload=lambda payload: payload["verification_scope"].update(checks=[]), record=alone)
exec_refusal("scope-checks-repeated", DUPLICATE, 'unique(scope["checks"], minimum=1)', payload=lambda payload: payload["verification_scope"].update(checks=["c1", "c1"]), record=alone)
exec_refusal("scope-check-invalid", IDENTITY, 'unique(scope["checks"], minimum=1)', payload=lambda payload: payload["verification_scope"].update(checks=["a b"]), record=alone)
exec_refusal("scope-environment-differs-in-type", "snapshot_verification_environment_mismatch", 'scope["environment"] == payload["environment"]',
             payload=lambda payload: payload["verification_scope"].update(environment=None), record=alone)

# ---- temporal declaration
TEMPORAL_FIELDS = 'fields(payload["temporal"], {"mode", "cutoff", "limitations"})'
TEMPORAL = "snapshot_execution_temporal_invalid"
exec_refusal("temporal-none", OBJECT, TEMPORAL_FIELDS, payload=set_payload(temporal=None), record=alone)
exec_refusal("temporal-current-with-a-cutoff", TEMPORAL, EX_TEMPORAL, payload=lambda payload: payload["temporal"].update(cutoff=INPUT_CUTOFF), record=alone)
CASES.refusal("execution", "temporal-mode-unhashable", args=run(1, payload=lambda payload: payload["temporal"].update(mode=["current"]), record=alone)[0], raises="builtins.TypeError",
              message="cannot use 'list' as a set element (unhashable type: 'list')", guard=EX_TEMPORAL)
exec_refusal("historical-available-run-not-allowed", "snapshot_historical_execution_unsupported", 'require(historical, "snapshot_historical_execution_unsupported")',
             version=3, historical=False, input_mode="available", record=alone)
CUTOFF_AFTER = "execution_input_cutoff_after_start"
exec_refusal("cutoff-invalid", TIMESTAMP, ('instant(temporal["cutoff"])'), version=3, payload=lambda payload: payload["temporal"].update(cutoff="noon"), record=alone)
exec_value("cutoff-at-the-start", 3, payload=lambda payload: payload["temporal"].update(cutoff=STARTED))
exec_value("historical-prompt-and-context-are-inputs", 3, payload=lambda payload: payload["model"].update(prompt=ref("input.txt", b"i"), context=ref("input.txt", b"i")))
exec_refusal("historical-prompt-is-not-an-input", "execution_historical_context_input_required", EX_CONTEXT_INPUT, version=3, files_edit=PROMPT_FILES,
             record=lambda record: (alone(record), PROMPT_RECORD(record)), payload=lambda payload: payload["model"].update(prompt=ref("prompt.txt", b"q")))
exec_refusal("historical-context-is-not-an-input", "execution_historical_context_input_required", EX_CONTEXT_INPUT, version=3, files_edit=PROMPT_FILES,
             record=lambda record: (alone(record), PROMPT_RECORD(record)), payload=lambda payload: payload["model"].update(context=ref("context.txt", b"x")))
exec_refusal("historical-cutoff-before-context", CUTOFF_AFTER, 'instant(temporal["cutoff"]) <= instant(payload["started_at"])', version=3, files_edit=PROMPT_FILES,
             record=lambda record: (alone(record), PROMPT_RECORD(record)),
             payload=lambda payload: (payload["model"].update(prompt=ref("prompt.txt", b"q")), payload["temporal"].update(cutoff="2026-09-02T00:00:00Z")))

# ---- warnings and limits
TEXT = "snapshot_execution_text_invalid"
TEXTS = 'all(isinstance(v, str) and len(v) <= 4096 for v in items(values, 128))'
exec_refusal("warnings-one-over-the-limit", LIST_BOUND, "items(values, 128)", payload=set_payload(warnings=strings(129)), record=alone)
exec_refusal("limits-text-one-over-the-limit", TEXT, TEXTS, payload=set_payload(limits=["y" * 4097]), record=alone)
exec_refusal("limitations-not-text", TEXT, TEXTS, version=3, payload=lambda payload: payload["temporal"].update(limitations=[1]), record=alone)
exec_refusal("limits-one-over-the-limit", LIST_BOUND, "items(values, 128)", payload=set_payload(limits=strings(129)), record=alone)
exec_refusal("limitations-one-over-the-limit", LIST_BOUND, "items(values, 128)", version=3, payload=lambda payload: payload["temporal"].update(limitations=strings(129)), record=alone)
exec_refusal("limitations-text-one-over-the-limit", TEXT, TEXTS, version=3, payload=lambda payload: payload["temporal"].update(limitations=["z" * 4097]), record=alone)

# ---- context packets
PACKET = canon({"schema_version": "llm-wiki-qualified-context-packet/v1"})
FILES_PACKET, RECORD_PACKET = both(extra_file("context.json", PACKET, "context"))
exec_value("context-artifact-that-is-a-qualified-packet", files_edit=FILES_PACKET, record=RECORD_PACKET, payload=lambda payload: payload["model"].update(context=ref("context.json", PACKET)))
OTHER = canon({"schema_version": "something-else/v1"})
FILES_OTHER, RECORD_OTHER = both(extra_file("context.json", OTHER, "context"))
exec_value("context-artifact-of-another-schema", files_edit=FILES_OTHER, record=RECORD_OTHER, payload=lambda payload: payload["model"].update(context=ref("context.json", OTHER)))
NUMBER = canon({"schema_version": 1})
FILES_NUMBER, RECORD_NUMBER = both(extra_file("context.json", NUMBER, "context"))
NO_SCHEMA = canon({"other": 1})
FILES_NONE, RECORD_NONE = both(extra_file("context.json", NO_SCHEMA, "context"))
FILES_TEXT, RECORD_TEXT = both(extra_file("context.JSON", PACKET, "context"))
FILES_REQUIRED, RECORD_REQUIRED = both(extra_file("packet.txt", OTHER, "context-packet"))
exec_value("context-packet-role-is-always-a-packet", files_edit=FILES_REQUIRED, record=RECORD_REQUIRED, payload=lambda payload: payload["model"].update(context=ref("packet.txt", OTHER)))
# Packets are kept in the order of their paths, whichever field named them.
exec_value("several-packets-are-kept-in-path-order", files_edit=lambda files: files.update({"a.txt": b"{}", "b.json": PACKET}),
           record=lambda record: record["artifacts"].extend([{"path": "b.json", **bind(PACKET), "role": "context"}, {"path": "a.txt", **bind(b"{}"), "role": "context-packet"}]),
           payload=lambda payload: payload["model"].update(prompt=ref("b.json", PACKET), context=ref("a.txt", b"{}")))
exec_refusal("context-packet-not-an-object", "snapshot_object_required", ("document(files[path])", 1), files_edit=lambda files: files.update({"packet.txt": b"[]"}),
             record=lambda record: (alone(record), record["artifacts"].append({"path": "packet.txt", **bind(b"[]"), "role": "context-packet"})),
             payload=lambda payload: payload["model"].update(context=ref("packet.txt", b"[]")))
exec_refusal("context-json-not-json", INVALID_JSON, ("document(files[path])", 1), files_edit=lambda files: files.update({"context.json": b"{"}),
             record=lambda record: (alone(record), record["artifacts"].append({"path": "context.json", **bind(b"{"), "role": "context"})),
             payload=lambda payload: payload["model"].update(context=ref("context.json", b"{")))
exec_refusal("context-json-empty", BYTE_BOUND, ("document(files[path])", 1), files_edit=lambda files: files.update({"context.json": b""}),
             record=lambda record: (alone(record), record["artifacts"].append({"path": "context.json", **bind(b""), "role": "context"})),
             payload=lambda payload: payload["model"].update(context=ref("context.json", b"")))

# ---- the profile of a simulation
exec_refusal("simulation-schema-unsupported", "simulation_schema_unsupported", "inspect_market_simulation(payload, files)", 4,
             payload=lambda payload: payload["parameters"]["market_simulation"].update(schema_version="market-simulation/v2"), record=alone)
exec_refusal("simulation-result-is-wrong", "simulation_calculation_mismatch", 'simulation["eligible"]', 4, result=lambda result: result.update(net_profit="51.00"))
exec_refusal("simulation-has-an-evidence-gap", "simulation_universe_exclusion", 'simulation["eligible"]', 4,
             universe=lambda universe: universe.update(excluded=[{"listing_id": "lst:x", "reason": "gone"}]))
exec_refusal("simulation-has-two-gaps-the-first-is-named", "simulation_historical_universe_incomplete", 'simulation["eligible"]', 4,
             universe=lambda universe: universe.update(complete=False, excluded=[{"listing_id": "lst:x", "reason": "gone"}]))
exec_value("simulation-that-did-not-pass-is-not-gated", 4, result=lambda result: result.update(net_profit="51.00"), payload=set_payload(outcome="failed"),
           receipt=set_receipt(outcome="failed", counts=counts_for(failed=1), assertions=[{"check_id": "c1", "outcome": "failed", "expected": 1, "actual": 2, "comparison": "equal"}]))

# ---- receipts
RECEIPT_TARGET = "snapshot_receipt_target_invalid"
SCOPE_MISMATCH = "snapshot_receipt_scope_mismatch"
RECEIPT_INTERVAL = "snapshot_receipt_interval_invalid"
EVALUATOR = 'authenticate(envelope, "evaluator", policy, clock)'
NOT_EVALUATOR = "snapshot_evaluator_not_independent"
ASSERTION = {"check_id": "c1", "outcome": "passed", "expected": "x", "actual": "x", "comparison": "equal"}
exec_refusal("receipts-one-over-the-limit", LIST_BOUND, "items(record[\"receipts\"], 128)", record=lambda record: record.update(receipts=[{}] * 129))
exec_refusal("receipts-at-the-limit-reach-their-payloads", OBJECT, EX_RECEIPT_FIELDS, record=lambda record: record.update(receipts=[{}] * 128))
exec_refusal("receipt-target-not-text", DIGEST_INVALID, 'digest(payload["target_record_id"])', receipt=set_receipt(target_record_id=None))
exec_refusal("receipt-type-other", RECEIPT_TARGET, EX_TARGET, receipt=set_receipt(record_type="observation"))
exec_refusal("receipt-target-is-a-hypothesis", RECEIPT_TARGET, EX_TARGET, record=keep(
    with_records(hypothesis_of), lambda record: record["receipts"][0]["payload"].update(target_record_id=ident(RECORD_ID, record["records"][1]["payload"]))))
exec_refusal("receipt-run-differs", SCOPE_MISMATCH, 'all(payload[key] == target[key] for key in ("episode_id", "task_id", "run_id"))', receipt=set_receipt(run_id="other"))
exec_refusal("receipt-scope-differs", SCOPE_MISMATCH, 'payload["scope"] == target["verification_scope"]', receipt=lambda receipt: receipt["scope"].update(suite_revision="2"))
exec_refusal("receipt-started-before-the-run-finished", RECEIPT_INTERVAL, 'instant(target["finished_at"]) <= instant(payload["started_at"]) <= instant(payload["finished_at"])',
             receipt=set_receipt(started_at="2026-09-01T00:09:59Z"))
exec_refusal("receipt-finished-before-it-started", RECEIPT_INTERVAL, 'instant(target["finished_at"]) <= instant(payload["started_at"]) <= instant(payload["finished_at"])',
             receipt=set_receipt(finished_at="2026-09-01T00:10:59Z"))
exec_refusal("receipt-started-invalid", TIMESTAMP, ('instant(payload["started_at"])', 4), receipt=set_receipt(started_at="start"))
exec_refusal("receipt-finished-invalid", TIMESTAMP, ('instant(payload["finished_at"])', 3), receipt=set_receipt(finished_at=None))
exec_refusal("receipt-signature-wrong", "snapshot_signature_mismatch", EVALUATOR, record=lambda record: record["receipts"][0]["authentication"].update(signature="0" * 64))
exec_refusal("receipt-signed-for-the-generator-role", SUPPORTED, EVALUATOR, record=lambda record: record["receipts"].__setitem__(0, sign(record["receipts"][0]["payload"], "generator", "owner", EVALUATOR_ISSUED)))
exec_refusal("receipt-not-yet-issued", OUTSIDE, EVALUATOR, clock=datetime(2026, 9, 1, 0, 29, 59, tzinfo=UTC))
exec_refusal("receipt-evaluator-not-authorized", AUTHORIZED, EVALUATOR, policy={**EXEC_POLICY, "principals": {"owner": EXEC_POLICY["principals"]["owner"]}})
exec_refusal("receipt-evaluator-is-another-principal", NOT_EVALUATOR, 'auth["principal"] == payload["evaluator"]', receipt=set_receipt(evaluator="someone"))
exec_refusal("receipt-finished-after-the-issue", NOT_EVALUATOR, ('instant(payload["finished_at"]) <= instant(auth["issued_at"])', 2), receipt=set_receipt(finished_at="2026-09-01T00:30:01Z"))
exec_refusal("receipt-evaluator-has-the-generators-controller", NOT_EVALUATOR, 'auth["controller"] != authentication[target_id]["controller"]', policy={
    **EXEC_POLICY, "principals": {"owner": EXEC_POLICY["principals"]["owner"], "judge": {**EXEC_POLICY["principals"]["judge"], "controller": "ctl-owner"}}})
exec_refusal("receipt-outcome-case", "snapshot_receipt_outcome_invalid", ('payload["outcome"] in OUTCOMES', 2), receipt=set_receipt(outcome="Passed"))
exec_refusal("assertions-one-over-the-limit", LIST_BOUND, 'items(payload["assertions"])', receipt=set_receipt(assertions=[{}] * 257))
exec_refusal("assertions-at-the-limit-reach-their-fields", OBJECT, 'fields(assertion, {"check_id", "outcome", "expected", "actual", "comparison"})', receipt=set_receipt(assertions=[{}] * 256))
exec_refusal("assertion-check-id-invalid", IDENTITY, 'name(assertion["check_id"])', receipt=lambda receipt: receipt["assertions"][0].update(check_id="a b"))
exec_refusal("assertion-comparison-invalid", IDENTITY, 'name(assertion["comparison"])', receipt=lambda receipt: receipt["assertions"][0].update(comparison=""))
ASSERTION_INVALID = "snapshot_assertion_invalid"
ASSERTION_CHECK = 'check in expected and check not in checks and assertion["outcome"] in OUTCOMES'
exec_refusal("assertion-check-not-in-scope", ASSERTION_INVALID, ASSERTION_CHECK, receipt=lambda receipt: receipt["assertions"][0].update(check_id="c9"))
exec_refusal("assertion-check-twice", ASSERTION_INVALID, ASSERTION_CHECK, receipt=lambda receipt: receipt.update(assertions=[ASSERTION, ASSERTION]))
exec_refusal("assertion-outcome-unknown", ASSERTION_INVALID, ASSERTION_CHECK, receipt=lambda receipt: receipt["assertions"][0].update(outcome="ok"))
CASES.refusal("execution", "assertion-outcome-unhashable", args=run(1, receipt=lambda receipt: receipt["assertions"][0].update(outcome=["passed"]))[0], raises="builtins.TypeError",
              message="cannot use 'list' as a set element (unhashable type: 'list')", guard=ASSERTION_CHECK)
COUNTS = "snapshot_assertion_counts_invalid"
exec_refusal("counts-missing-a-key", COUNTS, 'payload["counts"] == counts', receipt=set_receipt(counts={"failed": 0, "inconclusive": 0, "passed": 1}))
exec_refusal("counts-not-an-object", COUNTS, 'isinstance(payload["counts"], dict)', receipt=set_receipt(counts=[0, 0, 1, 0]))
exec_refusal("counts-floats", COUNTS, 'all(type(v) is int for v in payload["counts"].values())', receipt=set_receipt(counts={"failed": 0, "inconclusive": 0, "passed": 1.0, "skipped": 0}))
SCOPE_TWO = lambda payload: payload["verification_scope"].update(checks=["c1", "c2"])
TWO_CHECKS = lambda receipt: receipt["scope"].update(checks=["c1", "c2"])
exec_refusal("passing-receipt-with-a-failed-assertion", "snapshot_passing_scope_incomplete", EX_PASSING,
             receipt=lambda receipt: receipt.update(assertions=[{**ASSERTION, "outcome": "failed"}], counts=counts_for(failed=1)))
exec_value("failed-receipt-may-miss-a-check", payload=lambda payload: (SCOPE_TWO(payload), payload.update(outcome="failed")),
           receipt=lambda receipt: (TWO_CHECKS(receipt), receipt.update(outcome="failed", assertions=[{**ASSERTION, "outcome": "failed"}], counts=counts_for(failed=1))))
exec_refusal("failed-receipt-without-a-failed-assertion", "snapshot_failed_assertion_missing", 'payload["outcome"] != "failed" or counts["failed"] > 0',
             receipt=set_receipt(outcome="failed"))
exec_refusal("receipt-logs-one-over-the-limit", LIST_BOUND, 'items(payload["logs"], minimum=1)', receipt=set_receipt(logs=[{}] * 257))
exec_refusal("receipt-logs-at-the-limit-reach-their-fields", OBJECT, 'fields(reference, {"path", "content_hash"})', receipt=set_receipt(logs=[{}] * 256))
exec_refusal("receipt-log-of-another-role", ARTIFACT_INVALID, 'artifact(value, members, {"log"})', receipt=set_receipt(logs=[ref("out.txt", b"o")]))
exec_refusal("receipt-log-twice", "snapshot_artifact_reference_duplicate", "len(logs) == len(set(logs))", receipt=lambda receipt: receipt.update(logs=receipt["logs"] * 2))
exec_refusal("receipt-warnings-one-over-the-limit", LIST_BOUND, ("items(payload[key], 128)"), receipt=set_receipt(warnings=strings(129)))
exec_refusal("receipt-limits-not-text", TEXT, 'all(isinstance(v, str) and len(v) <= 4096 for v in items(payload[key], 128))', receipt=set_receipt(limits=[1]))
exec_refusal("receipt-limits-one-over-the-limit", LIST_BOUND, "items(payload[key], 128)", receipt=set_receipt(limits=strings(129)))
exec_refusal("receipt-twice", "snapshot_receipt_duplicate", "rid not in receipts", record=lambda record: record["receipts"].append(dict(record["receipts"][0])))
exec_refusal("file-never-referenced", "snapshot_execution_unreferenced_artifact", "used == set(members)",
             files_edit=lambda files: files.update({"spare.txt": b"x"}), record=lambda record: record["artifacts"].append({"path": "spare.txt", **bind(b"x"), "role": "output"}))
exec_value("log-only-the-receipt-names-is-used", files_edit=lambda files: files.update({"log2.txt": b"l2"}),
           record=lambda record: record["artifacts"].append({"path": "log2.txt", **bind(b"l2"), "role": "log"}),
           receipt=lambda receipt: receipt["logs"].append(ref("log2.txt", b"l2")))
SELECTED = "snapshot_selected_receipt_missing"
exec_refusal("selected-receipt-not-a-digest", DIGEST_INVALID, 'digest(record["selected_receipt_id"])', record=lambda record: record.update(selected_receipt_id="x"))
exec_refusal("selected-record-not-text", DIGEST_INVALID, 'digest(record["selected_record_id"])', record=lambda record: record.update(selected_record_id=None))
exec_refusal("selected-receipt-belongs-to-another-record", SELECTED, EX_SELECTED, record=keep(
    with_records(observation_after), lambda record: record.update(selected_record_id=ident(RECORD_ID, record["records"][1]["payload"]))))
exec_refusal("receipt-and-record-outcomes-differ", "snapshot_example_outcome_unsupported", 'target["outcome"] == receipt["outcome"]',
             receipt=lambda receipt: receipt.update(outcome="failed", assertions=[{**ASSERTION, "outcome": "failed"}], counts=counts_for(failed=1)))
exec_refusal("run-and-receipt-both-skipped", "snapshot_example_outcome_unsupported", 'target["outcome"] in {"passed", "failed"}', payload=set_payload(outcome="skipped"),
             receipt=lambda receipt: receipt.update(outcome="skipped", assertions=[{**ASSERTION, "outcome": "skipped"}], counts=counts_for(skipped=1)))

# ----------------------------------------------------------------------------- execution_input_context
def context(sources, files, *, nodes=None, proofs=None, policy=POLICY, clock=NOW, checkpoint=NOW, edit=None):
    """The arguments of ``execution_input_context`` for revisions that carry the given files (paths as the snapshot holds them)."""
    slim = {item["source_revision"]: {key: item[key] for key in ("source_id", "source_revision", "observed_at", "descriptor")} for item in sources}
    args = [slim, {revision: dict(items) for revision, items in files.items()},
            nodes or {revision: {"parents": list(item["descriptor"]["parents"])} for revision, item in slim.items()},
            {revision: None for revision in slim} if proofs is None else proofs, policy, clock, checkpoint]
    args = copy.deepcopy(args)
    if edit:
        edit(args)
    return args


def of_world(version, edit=None, **edits):
    world = assemble(version, **edits)
    proofs = world["manifest"].get("execution_inputs", {}).get("availability")
    return context(world["sources"], world["files"], proofs=proofs, edit=edit)


CONTEXT_KEYS = ("sources", "files", "nodes", "proofs", "policy", "clock", "checkpoint_time")
INPUT_BOUND = "execution_input_context_bound_exceeded"
V("execution_input_context", "audit-inputs", of_world(3))
V("execution_input_context", "available-inputs", of_world(3, input_mode="available"))
V("execution_input_context", "simulation-with-preselection-checks", of_world(4))
V("execution_input_context", "current-run-needs-no-qualification", of_world(1))
V("execution_input_context", "checkpoint-equal-to-the-clock", of_world(3, edit=lambda args: args.__setitem__(6, args[5])))
V("execution_input_context", "second-run-with-the-same-inputs-is-checked-once", of_world(3, record=with_records(observation_after)))
V("execution_input_context", "run-over-a-run", context(*nested()))


def only_data():
    world = assemble(3)
    parent = world["parents"][0]
    return context([parent], {parent["source_revision"]: world["files"][parent["source_revision"]]})


V("execution_input_context", "revisions-without-runs", only_data())
V("execution_input_context", "no-revisions", [{}, {}, {}, {}, POLICY, NOW, NOW])
V("execution_input_context", "policy-end-bounds-revisions-without-runs", [*only_data()[:4], {**POLICY, "expires_at": "2026-10-01T00:00:00Z"}, NOW, NOW])


# ---- bounds
def bare(sources=1, nodes=None, **options):
    """Revisions with nothing in them: only what the bound checks and the first loop read."""
    names = ["sha256:" + format(index, "064x") for index in range(max(sources, nodes or 0))]
    return [{name: {"descriptor": {"evidence_root": None}, "source_id": "s"} for name in names[:sources]}, {name: {} for name in names[:sources]},
            {name: {"parents": []} for name in names[:nodes if nodes is not None else sources]}, {}, {"expires_at": "2027-01-01T00:00:00Z"}, NOW, NOW]


SOURCES_BOUND = 'len(sources) <= BOUNDS["source_revisions"]'
NODES_BOUND = 'len(nodes) <= BOUNDS["lineage_nodes"]'
V("execution_input_context", "revisions-at-the-limit", bare(64))
V("execution_input_context", "nodes-at-the-limit", bare(1, 128))
R("execution_input_context", "revisions-one-over-the-limit", INPUT_BOUND, SOURCES_BOUND, bare(65))
R("execution_input_context", "nodes-one-over-the-limit", INPUT_BOUND, NODES_BOUND, bare(1, 129))
R("execution_input_context", "files-not-the-revisions", INPUT_BOUND, "set(sources) == set(files)", [*bare(1)[:1], {"sha256:" + format(0, "064x"): {}, D1: {}}, *bare(1)[2:]])
R("execution_input_context", "revision-without-a-node", INPUT_BOUND, "set(sources) <= set(nodes)", [*bare(2)[:2], {"sha256:" + format(0, "064x"): {"parents": []}}, *bare(2)[3:]])
R("execution_input_context", "checkpoint-one-microsecond-after-the-clock", "execution_input_checkpoint_after_clock", "checkpoint_time <= clock",
  [*bare(1)[:5], datetime(2026, 9, 1, 23, 59, 59, 999999, tzinfo=UTC), NOW])
R("execution_input_context", "bounds-before-the-checkpoint", INPUT_BOUND, SOURCES_BOUND, [*bare(65)[:6], datetime(2027, 1, 1, tzinfo=UTC)])
CASES.refusal("execution_input_context", "policy-without-an-expiry", args=[*bare(1)[:4], {}, NOW, NOW], raises=KEY_ERROR, message="'expires_at'",
              guard=('instant(policy["expires_at"])', 3))

# ---- the lineage of the inputs
W3 = assemble(3)
W4 = assemble(4)
PLAN4 = next(p["source_revision"] for p in W4["parents"] if p["source_id"] == "src:plan")
UNIVERSE4 = next(p["source_revision"] for p in W4["parents"] if p["source_id"] == "src:universe")
TOP3, DATA3 = W3["child"]["source_revision"], W3["parents"][0]["source_revision"]
LINEAGE = "execution_input_lineage_incomplete_or_cyclic"
INPUT_LINEAGE = "snapshot_execution_input_lineage_missing"
R("execution_input_context", "node-of-an-input-missing", LINEAGE, "revision in nodes", of_world(3, edit=lambda args: args[2][TOP3].update(parents=[D1])))
R("execution_input_context", "lineage-loops-on-itself", LINEAGE, "revision not in active", of_world(3, edit=lambda args: args[2][TOP3].update(parents=[DATA3, TOP3])))
CHAIN = ["sha256:" + format(0x100 + index, "064x") for index in range(70)]


def chained(length):
    """The data revision descends from a chain of ``length`` further nodes, none of which is a source."""
    def edit(args):
        args[2][DATA3]["parents"] = [CHAIN[0]]
        for position in range(length):
            args[2][CHAIN[position]] = {"parents": [CHAIN[position + 1]] if position + 1 < length else []}
    return edit


R("execution_input_context", "lineage-one-level-too-deep", LINEAGE, ("len(active) <= 64", 1), of_world(3, edit=chained(64)))
R("execution_input_context", "lineage-at-the-depth-limit-reaches-the-sources", "execution_historical_non_source_ancestor_unsupported", ("parent in sources", 2),
  of_world(3, edit=chained(63)))
R("execution_input_context", "input-is-not-an-ancestor", INPUT_LINEAGE, ("parent in ancestors(revision, set()) - {revision}", 1),
  of_world(3, edit=lambda args: args[2][TOP3].update(parents=[])))
R("execution_input_context", "input-is-not-a-source", INPUT_LINEAGE, ("parent in sources", 1), of_world(
    3, edit=lambda args: (args[0].pop(DATA3), args[1].pop(DATA3), args[3].pop(DATA3))))
R("execution_input_context", "input-of-another-source-id", INPUT_LINEAGE, ("sources[parent][\"source_id\"] == item[\"source_id\"]", 1),
  of_world(3, edit=lambda args: args[0][DATA3].update(source_id="src:other")))
R("execution_input_context", "input-file-removed", INPUT_LINEAGE, "{key: item[key] for key in (\"content_hash\", \"size_bytes\")} in (binding(raw) for raw in files[parent].values())",
  of_world(3, edit=lambda args: args[1][DATA3].pop("input.txt")))

# ---- runs and clocks
FIRST_RUN = 'execution(originals[revision], source["source_id"], policy, clock, historical=True)'
CHECKED_RUN = 'execution(originals[parent], sources[parent]["source_id"], policy, cutoff, historical=True)'
TEMPORAL_CALL = "temporal_source(sources[parent], files[parent], proof, policy, input_settings, checkpoint_time)"
AVAILABILITY = 'input_settings["mode"] != "historical-available" or proof is not None'
at_start = datetime(2026, 9, 1, 0, 25, tzinfo=UTC)
R("execution_input_context", "run-key-revoked", REVOKED, FIRST_RUN, of_world(3, edit=lambda args: args[4].update(revoked_keys=["owner-key"])))
R("execution_input_context", "run-not-yet-authenticated", OUTSIDE, FIRST_RUN,
  of_world(3, edit=lambda args: (args.__setitem__(5, at_start), args.__setitem__(6, at_start))))
R("execution_input_context", "run-file-missing", MEMBER, FIRST_RUN, of_world(3, edit=lambda args: args[1][TOP3].pop("evidence/tool.txt")))
R("execution_input_context", "run-record-not-json", INVALID_JSON, FIRST_RUN, of_world(3, edit=lambda args: args[1][TOP3].update({"evidence/execution-record.json": b"{"})),
  backstop='document(originals[revision]["execution-record.json"])')
R("execution_input_context", "parent-published-after-the-input-cutoff", "temporal_future_publication", TEMPORAL_CALL, of_world(
    3, edit=lambda args: args[0][DATA3]["descriptor"].update(temporal=clock_with(published_at=claim("2026-09-01T00:00:00Z"), available_at=claim("2026-09-01T00:00:00Z")))))
R("execution_input_context", "parent-observed-after-the-input-cutoff", "temporal_not_host_observed_at_cutoff", TEMPORAL_CALL, of_world(
    3, edit=lambda args: args[0][DATA3].update(observed_at="2026-08-31T00:00:01Z")))
R("execution_input_context", "parent-observed-after-the-checkpoint", TS_AFTER, TEMPORAL_CALL, of_world(3, edit=lambda args: args.__setitem__(6, datetime(2026, 3, 19, tzinfo=UTC))))
R("execution_input_context", "parent-without-temporal-metadata", "temporal_metadata_unsupported", TEMPORAL_CALL, of_world(
    3, edit=lambda args: args[0][DATA3]["descriptor"].update(temporal={})))
R("execution_input_context", "available-input-proof-missing-for-the-revision", "execution_independent_availability_missing", AVAILABILITY,
  of_world(3, input_mode="available", edit=lambda args: args[3].pop(DATA3)))
R("execution_input_context", "available-input-proof-forged", "snapshot_signature_mismatch", TEMPORAL_CALL, of_world(
    3, input_mode="available", edit=lambda args: args[3][DATA3]["body"]["receipt"]["authentication"].update(signature="0" * 64)))
R("execution_input_context", "available-input-proof-for-another-revision", "snapshot_availability_revision_mismatch", TEMPORAL_CALL, of_world(
    3, input_mode="available", edit=lambda args: args[3][DATA3].update(body={**args[3][DATA3]["body"], "source_revision": D1, "receipt": sign(
        {**args[3][DATA3]["body"]["receipt"]["payload"], "source_revision": D1}, "availability", "archive", "2026-03-24T00:00:00Z")})))
R("execution_input_context", "available-input-proof-observed-after-the-checkpoint", OBSERVATION, TEMPORAL_CALL, of_world(
    3, input_mode="available", edit=lambda args: args[3][DATA3].update(observed_at="2026-09-02T00:00:01Z")))
R("execution_input_context", "available-input-proof-checked-before-the-clocks", "execution_independent_availability_missing", AVAILABILITY, of_world(
    3, input_mode="available", edit=lambda args: (args[3].update({DATA3: None}), args[0][DATA3]["descriptor"].update(
        temporal=clock_with(published_at=claim("2026-09-01T00:00:00Z"), available_at=claim("2026-09-01T00:00:00Z"))))))
R("execution_input_context", "parent-run-issued-after-the-cutoff", OUTSIDE, CHECKED_RUN, context(*nested(middle={
    "generator_issued": "2026-09-01T00:20:00Z", "evaluator_issued": "2026-09-01T00:30:00Z"})))


# ---- the number of distinct temporal checks
# One check is made for each distinct (ancestor revision, mode, cutoff). The data revision here descends through ``links``
# further revisions, so each generation record over it adds ``links + 1`` checks at its own input cutoff; one more
# generation record names the ``index``-th revision of that chain as its input and adds ``index + 1`` checks at a cutoff of
# its own. (The chain revisions hold the same bytes as the input file: a record names its input by those bytes.)
def cutoffs_over(count, index, ancestors):
    def hook(record):
        first = first_payload(record)
        for number in range(1, count + 1):
            cutoff = f"2026-08-30T{number // 60:02d}:{number % 60:02d}:00Z"
            changes = {"temporal": {"mode": "historical-audit", "cutoff": cutoff, "limitations": []}}
            if number == count:
                changes["inputs"] = [{**first["inputs"][0], "source_id": f"src:link{index}", "revision_id": ancestors[index]}]
            record["records"].append(later(record, **changes))
    return hook


def checks_of(links, plain, index):
    """The arguments for ``links + 1`` ancestors, ``plain`` generation records over the data revision and one over a chain revision."""
    chain, files, previous = [], {}, []
    for number in range(links):
        source, source_files = make_source(f"src:link{number}", {"link.txt": b"i"}, descriptor(f"src:link{number}", previous, source_clock(PARENT_PUBLISHED)),
                                           PARENT_OBSERVED, {})
        chain.append(source)
        files[source["source_revision"]] = source_files
        previous = [source["source_revision"]]
    world = assemble(3, parent_descriptor=lambda desc: desc.update(parents=previous) if desc["source_id"] == "src:input" else None,
                     record=cutoffs_over(plain, index, [source["source_revision"] for source in chain]))
    return context([*chain, *world["sources"]], {**files, **world["files"]})


TEMPORAL_BOUND = "execution_temporal_check_bound_exceeded"
# 63 * 65 checks from the plain records (the first record is one of the 65) and one more for each ancestor of the chain revision.
V("execution_input_context", "checks-at-the-limit", checks_of(62, 65, 0))
R("execution_input_context", "checks-one-past-the-limit", TEMPORAL_BOUND, "len(checked) < 4096", checks_of(62, 65, 1))

# ----------------------------------------------------------------------------- validate_snapshot and verify_snapshot
TRUST = trust_bytes()
ONE_BLOB = {bind(b"x")["content_hash"]: base64.b64encode(b"x").decode("ascii")}


def keep_referenced(value):
    wanted = {item["content_hash"] for source in value["manifest"]["sources"] if isinstance(source, dict) and isinstance(source.get("files"), dict)
              for item in source["files"].values() if isinstance(item, dict) and "content_hash" in item}
    value["blobs"] = {key: item for key, item in value["blobs"].items() if key in wanted} or dict(ONE_BLOB)


def stub_bundle(version=1, *, manifest=None, bundle=None, blobs=None, redigest=True, **knobs):
    """A bundle with a complete manifest head and nothing behind it: no source, no lineage, no example, one blob."""
    def reduce(value):
        value.update(sources=[], lineage=[], examples=[])
        if "temporal" in value:
            value["temporal"]["availability"] = {}
        if "execution_inputs" in value:
            value["execution_inputs"]["availability"] = {}
        if manifest:
            manifest(value)

    def shrink(value):
        value["blobs"] = dict(ONE_BLOB if blobs is None else blobs)
        if bundle:
            bundle(value)
    knobs.setdefault("policy", MICRO)
    return finish(assemble(version, manifest=reduce, bundle=shrink, **knobs), redigest)


def stub(version=1, **options):
    return canon(stub_bundle(version, **options))


def full(version=1, redigest=True, **knobs):
    if knobs.get("mode") != "available" and knobs.get("input_mode") != "available":
        knobs.setdefault("policy", NO_ARCHIVE)
    return snapshot(version, redigest=redigest, **knobs)


def parent_only(version=1, *, take=1, lean=False, manifest=None, bundle=None, redigest=True, **knobs):
    """A bundle of source revisions that hold no run (the inputs, and ``extras`` unreferenced ones): the sources loop and the lineage, without any execution."""
    def reduce(value):
        chosen = [item for item in value["sources"] if item["source_id"] != CHILD_ID][:take]
        revisions = [item["source_revision"] for item in chosen]
        value.update(sources=chosen, lineage=[node for node in value["lineage"] if node["node_id"] in revisions], examples=[])
        value["selection"]["source_revisions"] = [revisions[0]]
        value["coverage"].update(source_count=len(chosen), lineage_count=len(chosen),
                                 blob_count=len({entry["content_hash"] for item in chosen for entry in item["files"].values()}))
        for key in ("temporal", "execution_inputs"):
            if key in value:
                value[key]["availability"] = {revision: value[key]["availability"].get(revision) for revision in revisions}
        if lean:
            for item in chosen:
                item.update(grant={}, scrub={})
        if manifest:
            manifest(value)

    def trim(value):
        keep_referenced(value)
        if bundle:
            bundle(value)
    knobs.setdefault("policy", MICRO)
    return canon(finish(assemble(version, manifest=reduce, bundle=trim, **knobs), redigest))


MICRO_BYTES = canon(MICRO)


NO_ARCHIVE_BYTES = canon(NO_ARCHIVE)


def trust_for(data):
    """The policy bytes a bundle was built against: the smallest policy that has every principal the bundle uses."""
    try:
        recorded = json.loads(data)["manifest"]["policy"]["trust_content_hash"]
    except (ValueError, KeyError, TypeError):
        return TRUST
    for candidate in (MICRO_BYTES, NO_ARCHIVE_BYTES):
        if recorded == bind(candidate)["content_hash"]:
            return candidate
    return TRUST


def check(slug, data, reason, guard, *, trust=None, now=None, **options):
    R("validate_snapshot", slug, reason, guard, [data, trust_for(data) if trust is None else trust], {"current_time": now} if now is not None else None, **options)


def reported(slug, data, **kw):
    V("verify_snapshot", slug, [data], {"trust_policy_bytes": trust_for(data), **kw})


FIELDS_BUNDLE = 'fields(document(data), {"schema_version", "snapshot_id", "manifest", "registration", "blobs"})'
ENCODING = "snapshot_encoding_unsupported"
SCHEMA_KNOWN = 'bundle["schema_version"] in {SCHEMA, TEMPORAL_SCHEMA, EXECUTION_SCHEMA, PROFILE_SCHEMA}'
CANONICAL = "canonical(bundle) == data"
MANIFEST_FIELDS = ('fields(bundle["manifest"], {"schema_version", "contract", "exporter", "selection", "captured_state", "policy",\n'
                   '                                          "sources", "lineage", "examples", "exclusions", "qualifications", "coverage", "bounds"}\n'
                   '                      | ({"temporal"} if temporal else set()) | ({"execution_inputs"} if historical_inputs else set())\n'
                   '                      | ({"execution_profiles"} if profiled else set()))')
CONTRACT_UNSUPPORTED = "snapshot_contract_unsupported"
SELECTION_CALL = "selection(manifest[\"selection\"])"
CAPTURED_CALL = "instant(state[\"observed_at\"])"
VALIDATE_CALL = ('validate_snapshot(data, trust_policy_bytes, qualify_source=qualify_source,\n'
                 '                                   superseded_validators=superseded_validators)')

# ---- the bytes as a document
for slug, data, reason, guard in (
        ("empty", b"", BYTE_BOUND, "document(data)"), ("not-json", b"{", INVALID_JSON, "document(data)"), ("not-an-object", b"[]", "snapshot_object_required", "document(data)"),
        ("duplicate-key", b'{"a":1,"a":2}', "snapshot_duplicate_json_key", "document(data)"), ("nan", b'{"a":NaN}', "snapshot_nonfinite_number", "document(data)"),
        ):
    check(f"bundle-{slug}", data, reason, guard)
check("bundle-fields-before-the-schema", canon({"schema_version": "evidence-snapshot/v5", "snapshot_id": D1, "manifest": {}, "registration": {}, "blobs": {}, "x": 1}), OBJECT, FIELDS_BUNDLE)

BASE_KEYS = ("schema_version", "contract", "exporter", "selection", "captured_state", "policy", "sources", "lineage", "examples", "exclusions",
             "qualifications", "coverage", "bounds")


def expected_keys(version, temporal=False):
    keys = list(BASE_KEYS)
    if version == 2 or (version >= 3 and temporal):
        keys.append("temporal")
    if version >= 3:
        keys.append("execution_inputs")
    if version == 4:
        keys.append("execution_profiles")
    return keys


def shell(version=1, *, keys=None, temporal=False, schema=None, snapshot_id=None, bundle_schema=None, **values):
    """A bundle with the right key sets and almost no content: enough for the checks that read nothing deeper."""
    manifest = {key: None for key in (keys if keys is not None else expected_keys(version, temporal))}
    if "schema_version" in manifest:
        manifest["schema_version"] = MANIFESTS[version] if schema is None else schema
    if "contract" in manifest:
        manifest["contract"] = CONTRACTS[version]
    if "bounds" in manifest:
        manifest["bounds"] = dict(BOUNDS)
    if "execution_profiles" in manifest:
        manifest["execution_profiles"] = ["market-simulation/v1"]
    manifest.update(values)
    shape = MANIFESTS[version]
    bundle = {"schema_version": SCHEMAS[version] if bundle_schema is None else bundle_schema, "snapshot_id": ident(shape, manifest) if snapshot_id is None else snapshot_id,
              "manifest": manifest, "registration": {}, "blobs": {}}
    return canon(bundle)


def tiny(version=1, **bundle):
    return canon({"schema_version": SCHEMAS[version], "snapshot_id": D1, "manifest": {}, "registration": {}, "blobs": {}, **bundle})


# ---- encoding
for slug, data in (("number", tiny(schema_version=1)),
                   ):
    check(f"schema-{slug}", data, ENCODING, SCHEMA_KNOWN)
CASES.refusal("validate_snapshot", "schema-unhashable", args=[tiny(schema_version=["evidence-snapshot/v1"]), TRUST], raises="builtins.TypeError",
              message="cannot use 'list' as a set element (unhashable type: 'list')", guard='bundle["schema_version"] in {EXECUTION_SCHEMA, PROFILE_SCHEMA}', backstop=SCHEMA_KNOWN)
plain = {"schema_version": SCHEMAS[1], "snapshot_id": D1, "manifest": {}, "registration": {}, "blobs": {}}
for slug, data in (("crlf-ending", json.dumps(plain, sort_keys=True, separators=(",", ":")).encode() + b"\r\n"),
                   ):
    check(f"encoding-{slug}", data, ENCODING, CANONICAL)
V("verify_snapshot", "keyword-argument-only-trust", [tiny(schema_version="x")], {"trust_policy_bytes": TRUST})
# The canonical text of a bundle whose manifest is not an object is checked before the manifest is read.
check("encoding-ok-manifest-not-an-object", tiny(1, manifest=[]), OBJECT, MANIFEST_FIELDS)
CASES.refusal("validate_snapshot", "historical-manifest-not-a-container", args=[tiny(3, manifest=5), TRUST], raises="builtins.TypeError",
              message="argument of type 'int' is not a container or iterable",
              guard='bundle["schema_version"] == TEMPORAL_SCHEMA or historical_inputs and "temporal" in bundle["manifest"]')
CASES.refusal("validate_snapshot", "profiled-manifest-not-a-container", args=[tiny(4, manifest=None), TRUST], raises="builtins.TypeError",
              message="argument of type 'NoneType' is not a container or iterable",
              guard='bundle["schema_version"] == TEMPORAL_SCHEMA or historical_inputs and "temporal" in bundle["manifest"]')


# ---- the key set of each manifest
DIGEST_MISMATCH = "snapshot_manifest_digest_mismatch"
PROFILES = "snapshot_execution_profiles_unsupported"
# ---- profiles
for slug, value in (("none", []), ):
    check(f"profiles-{slug}", shell(4, execution_profiles=value), PROFILES, 'manifest["execution_profiles"] == EXECUTION_PROFILES')
# ---- the contract of each version
OTHER_VERSION = {1: 2, 2: 3, 3: 4, 4: 1}
check("contract-manifest-schema-none", shell(1, schema=None, schema_version=None), CONTRACT_UNSUPPORTED, 'manifest["schema_version"] == manifest_schema')
check("contract-case", shell(1, contract="Evidence-Snapshot-Contract/v1"), CONTRACT_UNSUPPORTED, 'manifest["contract"] == contract')
check("bounds-none", shell(1, bounds=None), CONTRACT_UNSUPPORTED, 'manifest["bounds"] == BOUNDS')
# ---- the digest of the manifest
for slug, value in (("zeros", dg("0")), ("upper-case", "sha256:" + "A" * 64)):
    check(f"snapshot-id-{slug}", shell(1, snapshot_id=value), DIGEST_MISMATCH if slug != "upper-case" else DIGEST_INVALID,
          'digest(bundle["snapshot_id"]) == identifier(manifest_schema, manifest)' if slug != "upper-case" else 'digest(bundle["snapshot_id"])')

# ---- the head of the manifest
SOURCES_LIST = 'items(manifest["sources"], BOUNDS["source_revisions"], 1)'
EXPORTER_FIELDS = 'fields(manifest["exporter"], {"name", "version", "implementation"})'
EXPORTER_SUPPORTED = "snapshot_exporter_contract_unsupported"
check("exporter-version-text-of-the-manifest-schema", stub(1, manifest=lambda m: m["exporter"].update(version=MANIFESTS[1])), EXPORTER_SUPPORTED, 'manifest["exporter"]["version"] == contract')
check("exporter-implementation-not-text", stub(1, manifest=lambda m: m["exporter"].update(implementation=None)), DIGEST_INVALID, 'digest(manifest["exporter"]["implementation"])')
check("exporter-fields-before-the-name", stub(1, manifest=lambda m: m["exporter"].update(name="other", x=1)), OBJECT, EXPORTER_FIELDS)
check("exporter-name-before-the-implementation", stub(1, manifest=lambda m: m["exporter"].update(name="other", implementation="x")), EXPORTER_SUPPORTED, 'manifest["exporter"]["name"] == "evidence-wiki"')
check("exporter-before-the-selection", stub(1, manifest=lambda m: (m["exporter"].update(name="other"), m["selection"].update(purpose="a b"))), EXPORTER_SUPPORTED,
      'manifest["exporter"]["name"] == "evidence-wiki"')
# ---- the selection
check("selection-schema-unsupported", stub(1, manifest=lambda m: m["selection"].update(schema_version="evidence-snapshot-selection/v3")), "snapshot_selection_unsupported", SELECTION_CALL)
check("selection-revisions-none", stub(1, manifest=lambda m: m["selection"].update(source_revisions=[])), LIST_BOUND, SELECTION_CALL)
check("selection-revisions-repeated", stub(1, manifest=lambda m: m["selection"].update(source_revisions=[D1, D1])), DUPLICATE, SELECTION_CALL)
check("selection-not-an-object", stub(1, manifest=lambda m: m.update(selection=[])), OBJECT, SELECTION_CALL)
check("selection-revisions-unsorted", stub(1, manifest=lambda m: m["selection"].update(source_revisions=[D2, D1])), "snapshot_selection_order_invalid", 'request == manifest["selection"]')
check("selection-version-one-in-a-version-two-manifest", stub(2, manifest=lambda m: m.update(selection=SELECTION)), "snapshot_temporal_contract_mismatch", '("temporal" in request) is temporal')
check("selection-order-before-the-temporal-contract", stub(1, manifest=lambda m: m.update(selection={**TEMPORAL_SELECTION, "source_revisions": [D2, D1]})), "snapshot_selection_order_invalid", 'request == manifest["selection"]')
check("selection-before-the-captured-state", stub(1, manifest=lambda m: (m["selection"].update(purpose="a b"), m["captured_state"].update(state_id="a b"))), IDENTITY, SELECTION_CALL)
# ---- the captured state
STATE_FIELDS = 'fields(manifest["captured_state"], {"state_id", "workspace_binding", "checkpoint", "observed_at"})'
check("state-not-an-object", stub(1, manifest=lambda m: m.update(captured_state=[])), OBJECT, STATE_FIELDS)
check("state-workspace-binding-invalid", stub(1, manifest=lambda m: m["captured_state"].update(workspace_binding="x")), DIGEST_INVALID, 'digest(state["workspace_binding"])')
check("state-observation-not-text", stub(1, manifest=lambda m: m["captured_state"].update(observed_at=None)), TIMESTAMP, CAPTURED_CALL)
check("state-observation-out-of-range-in-utc", stub(1, manifest=lambda m: m["captured_state"].update(observed_at="0001-01-01T00:00:00+01:00")), TIMESTAMP, CAPTURED_CALL)
check("state-id-before-the-binding", stub(1, manifest=lambda m: m["captured_state"].update(state_id="", workspace_binding="", checkpoint="", observed_at="")), IDENTITY, 'name(state["state_id"])')
check("state-checkpoint-before-the-observation", stub(1, manifest=lambda m: m["captured_state"].update(checkpoint="", observed_at="")), DIGEST_INVALID, 'digest(state["checkpoint"])')
# ---- the temporal declaration
TEMPORAL_FIELDS_CALL = 'fields(manifest["temporal"], {"checkpoint_observed_at", "availability"})'
TEMPORAL_CLOCK = "snapshot_temporal_clock_invalid"
check("temporal-checkpoint-time-invalid", stub(2, manifest=lambda m: m["temporal"].update(checkpoint_observed_at="2026-09-01")), TIMESTAMP, 'instant(declared["checkpoint_observed_at"])')
check("temporal-cutoff-after-the-capture", stub(2, manifest=lambda m: m["selection"]["temporal"].update(cutoff="2026-09-02T00:00:01Z")), TEMPORAL_CLOCK,
      'instant(request["temporal"]["cutoff"]) <= captured')
check("temporal-checkpoint-and-cutoff-at-the-capture", stub(2, manifest=lambda m: (m["temporal"].update(checkpoint_observed_at=CAPTURED), m["selection"]["temporal"].update(cutoff=CAPTURED))),
      LIST_BOUND, SOURCES_LIST)
check("temporal-version-three-head-reaches-the-sources", stub(3, temporal=True), LIST_BOUND, SOURCES_LIST)
for slug, value in (("list", []), ):
    check(f"temporal-proofs-{slug}", stub(2, manifest=lambda m, value=value: m["temporal"].update(availability=value)), "snapshot_temporal_proofs_invalid", "isinstance(proofs, dict)")
check("temporal-clock-before-the-proofs", stub(2, manifest=lambda m: m["temporal"].update(checkpoint_observed_at="2027-01-01T00:00:00Z", availability=None)), TEMPORAL_CLOCK, "temporal_time <= captured")
check("temporal-fields-before-the-clock", stub(2, manifest=lambda m: m["temporal"].update(checkpoint_observed_at="2027-01-01T00:00:00Z", x=1)), OBJECT, TEMPORAL_FIELDS_CALL)
check("temporal-state-before-the-temporal-declaration", stub(2, manifest=lambda m: (m["captured_state"].update(state_id="a b"), m["temporal"].update(x=1))), IDENTITY, 'name(state["state_id"])')

# ---- the clock
CLOCK_INVALID = "snapshot_clock_invalid"
CAPTURED_AT = datetime(2026, 9, 2, tzinfo=UTC)
check("clock-naive", stub(1), CLOCK_INVALID, "clock.tzinfo is not None", now=datetime(2026, 9, 3))
check("clock-naive-and-equal-in-wall-time", stub(1), CLOCK_INVALID, "clock.tzinfo is not None", now=datetime(2026, 9, 2))
check("clock-before-the-capture", stub(1), CLOCK_INVALID, "clock >= captured", now=datetime(2026, 9, 1, 23, 59, 59, tzinfo=UTC))
check("clock-one-microsecond-before-the-capture", stub(1), CLOCK_INVALID, "clock >= captured", now=datetime(2026, 9, 1, 23, 59, 59, 999999, tzinfo=UTC))
check("clock-far-before-the-capture", stub(1), CLOCK_INVALID, "clock >= captured", now=datetime(2025, 1, 1, tzinfo=UTC))
check("clock-at-the-capture", stub(1), LIST_BOUND, SOURCES_LIST, now=CAPTURED_AT)
check("clock-with-an-offset-at-the-capture", stub(1), LIST_BOUND, SOURCES_LIST, now=datetime(2026, 9, 2, 1, tzinfo=timezone(timedelta(hours=1))))
check("clock-with-an-offset-before-the-capture", stub(1), CLOCK_INVALID, "clock >= captured", now=datetime(2026, 9, 2, 0, 30, tzinfo=timezone(timedelta(hours=1))))
# ---- the trust policy
POLICY_FIELDS = 'fields(manifest["policy"], {"trust_content_hash", "public_trust", "required_uses", "retention"})'
BASIS = "snapshot_trust_basis_mismatch"
BASIS_CHECK = ('declared_policy == {"trust_content_hash": binding(trust_raw)["content_hash"], "public_trust": public_policy(policy),\n'
               '                                "required_uses": ["export", "training"], "retention": "host-managed"}')
TRUST_CALL = "trust_policy(trust_raw)"
for slug, raw, reason in (("not-json", b"{", INVALID_JSON), ("not-an-object", b"[]", "snapshot_object_required"),
                          ("empty-object", b"{}", OBJECT), ("other-schema", canon({**POLICY, "schema_version": "evidence-trust-policy/v2"}), "snapshot_trust_unsupported"),
                          ("principals-empty", canon({**POLICY, "principals": {}}), PRINCIPALS), ("interval-reversed", canon({**POLICY, "not_before": "2027-01-01T00:00:00Z", "expires_at": "2026-01-01T00:00:00Z"}), INTERVAL)):
    check(f"trust-{slug}", stub(1), reason, TRUST_CALL, trust=raw)
check("trust-not-bytes", stub(1), BYTE_BOUND, TRUST_CALL, trust="{}")
check("trust-with-the-same-content-in-another-key-order", stub(1), BASIS, BASIS_CHECK, trust=json.dumps(MICRO, separators=(",", ":")).encode() + b"\n")
check("trust-another-secret", stub(1), BASIS, BASIS_CHECK, trust=canon({**MICRO, "principals": {"owner": {
    **MICRO["principals"]["owner"], "keys": {"owner-key": "55" * 32}}}}))
check("policy-not-an-object", stub(1, manifest=lambda m: m.update(policy=None)), OBJECT, POLICY_FIELDS)
check("policy-public-trust-none", stub(1, manifest=lambda m: m["policy"].update(public_trust=None)), BASIS, BASIS_CHECK)
check("clock-checked-before-the-trust", stub(1), CLOCK_INVALID, "clock >= captured", trust=b"{}", now=datetime(2026, 9, 1, tzinfo=UTC))
TRUST_VALIDITY = 'instant(policy["not_before"]) <= captured < instant(policy["expires_at"])'
OUTSIDE_TRUST = "snapshot_trust_outside_validity"
check("captured-before-the-trust-starts", stub(1, manifest=lambda m: m["captured_state"].update(observed_at="2025-12-31T23:59:59Z")), OUTSIDE_TRUST, TRUST_VALIDITY)
check("captured-long-before-the-trust-starts", stub(1, manifest=lambda m: m["captured_state"].update(observed_at="2020-01-01T00:00:00Z")), OUTSIDE_TRUST, TRUST_VALIDITY)
check("captured-when-the-trust-expires", stub(1, manifest=lambda m: m["captured_state"].update(observed_at="2027-01-01T00:00:00Z")), OUTSIDE_TRUST, TRUST_VALIDITY)
check("captured-when-the-trust-starts", stub(1, manifest=lambda m: m["captured_state"].update(observed_at="2026-01-01T00:00:00Z")), LIST_BOUND, SOURCES_LIST)
check("captured-just-before-the-trust-expires", stub(1, manifest=lambda m: m["captured_state"].update(observed_at="2026-12-31T23:59:59.999999Z")), LIST_BOUND, SOURCES_LIST)
check("captured-with-an-offset-before-the-trust-starts", stub(1, manifest=lambda m: m["captured_state"].update(observed_at="2026-01-01T00:00:00+01:00")), OUTSIDE_TRUST, TRUST_VALIDITY)
check("trust-basis-before-its-validity", stub(1, manifest=lambda m: (m["policy"].update(retention="x"), m["captured_state"].update(observed_at="2020-01-01T00:00:00Z"))), BASIS, BASIS_CHECK)

# ---- the blobs
BLOB_BOUND = "snapshot_blob_bound_exceeded"
BLOBS_CHECK = '1 <= len(encoded) <= BOUNDS["artifact_blobs"]'
ENCODED = {bind(b"x")["content_hash"]: "eA=="}
BLOB_ENCODING = "snapshot_blob_encoding_invalid"
BASE64_CALL = 'raise SnapshotInvalid("snapshot_blob_encoding_invalid") from exc'
BLOB_DIGEST = "snapshot_blob_digest_mismatch"
BLOB_ROUND_TRIP = 'base64.b64encode(raw).decode("ascii") == value'
BLOB_HASH = 'binding(raw)["content_hash"] == key'
check("blobs-one-over-the-limit", stub(1, blobs={str(index): "" for index in range(513)}), BLOB_BOUND, BLOBS_CHECK)
check("blobs-at-the-limit-reach-their-keys", stub(1, blobs={str(index): "" for index in range(512)}), DIGEST_INVALID, "digest(key)")
for slug, value in (("text", "x"), ):
    check(f"blobs-of-type-{slug}", stub(1, bundle=lambda b, value=value: b.update(blobs=value)), BLOB_BOUND, "isinstance(encoded, dict)")
check("blob-key-not-a-digest", stub(1, blobs={"x": "eA=="}), DIGEST_INVALID, "digest(key)")
check("blob-key-checked-before-the-value", stub(1, blobs={"x": None}), DIGEST_INVALID, "digest(key)")
for slug, value in (("dict", {}),):
    check(f"blob-value-{slug}", stub(1, blobs={bind(b"x")["content_hash"]: value}), BLOB_BOUND, ("isinstance(value, str)", 7))
for slug, value in (("tab", "eA==\t"),
                    ):
    check(f"blob-encoding-{slug}", stub(1, blobs={bind(b"x")["content_hash"]: value}), BLOB_ENCODING, BASE64_CALL)
check("blob-not-in-canonical-form", stub(1, blobs={bind(b"x")["content_hash"]: "eB=="}), BLOB_DIGEST, BLOB_ROUND_TRIP)
check("blob-empty-text-under-another-key", stub(1, blobs={bind(b"x")["content_hash"]: ""}), BLOB_DIGEST, BLOB_HASH)
check("blobs-key-order-is-the-documents", stub(1, blobs={bind(b"yy")["content_hash"]: "eXk=", bind(b"x")["content_hash"]: "eA=="}), LIST_BOUND, SOURCES_LIST)
check("blobs-checked-before-the-sources", stub(1, blobs={}), BLOB_BOUND, BLOBS_CHECK, now=CAPTURED_AT)
# ---- the sources
check("sources-one-over-the-limit", stub(1, manifest=lambda m: m.update(sources=[{}] * 65)), LIST_BOUND, SOURCES_LIST)
check("sources-at-the-limit-reach-their-fields", stub(1, manifest=lambda m: m.update(sources=[{}] * 64)), OBJECT, ('fields(source, {"source_revision", "source_id", "descriptor", "files", "grant", "scrub", "observed_at", "deposit_event_id", "authorization_event_id"})'))

# ---- one source after another
SOURCE_FIELDS = ('fields(source, {"source_revision", "source_id", "descriptor", "files", "grant", "scrub", "observed_at", "deposit_event_id", "authorization_event_id"})')
EXAMPLES_LIST = 'items(manifest["examples"], BOUNDS["selected_revisions"], 1)'


def source_edit(**changes):
    return lambda m: m["sources"][0].update(changes)


def grant_edit(**changes):
    return lambda payload: payload.update(changes)


check("source-observed-with-an-offset", parent_only(1, manifest=source_edit(observed_at="2026-09-02T01:00:00+01:00")), LIST_BOUND, EXAMPLES_LIST)
check("two-sources-in-order", parent_only(1, take=2, extras=1), LIST_BOUND, EXAMPLES_LIST)
check("source-revision-invalid", parent_only(1, lean=True, manifest=source_edit(source_revision="x")), DIGEST_INVALID, 'digest(source["source_revision"])')
check("source-twice", parent_only(1, manifest=lambda m: m["sources"].append(copy.deepcopy(m["sources"][0]))), "snapshot_source_duplicate", "revision not in sources")
check("source-id-invalid", parent_only(1, lean=True, manifest=source_edit(source_id="a b")), IDENTITY, 'name(source["source_id"])')
check("source-observed-after-the-capture", parent_only(1, lean=True, manifest=source_edit(observed_at="2026-09-02T00:00:01Z")), "snapshot_source_observed_after_capture", 'instant(source["observed_at"]) <= captured')
check("source-observation-invalid", parent_only(1, lean=True, manifest=source_edit(observed_at="2026-03-20")), TIMESTAMP, 'instant(source["observed_at"]) <= captured')
check("source-deposit-event-invalid", parent_only(1, lean=True, manifest=source_edit(deposit_event_id="x")), DIGEST_INVALID, 'digest(source["deposit_event_id"])')
check("source-authorization-event-invalid", parent_only(1, lean=True, manifest=source_edit(authorization_event_id="x")), DIGEST_INVALID, 'digest(source["authorization_event_id"])')

# ---- the files and the descriptor of a source
FILE_MISMATCH_SOURCE = "snapshot_source_file_mismatch"
INPUT_ID = "src:input"


def input_files(changes):
    """A hook that gives the input revision more (or other) files before its closure is bound."""
    def hook(source_id, files):
        if source_id == INPUT_ID:
            changes(files)
    return hook


def input_descriptor(**changes):
    return lambda desc: desc.update(changes)


def first_blob(value):
    return next(key for key in value["blobs"] if base64.b64decode(value["blobs"][key]) == b"i")


VALIDATE_FILES = 'validate_files(source["files"], blobs)'
check("source-file-without-its-blob", parent_only(1, lean=True, bundle=lambda b: b["blobs"].pop(first_blob(b))), FILE_MISMATCH_SOURCE, VALIDATE_FILES)
check("source-file-path-unsafe", parent_only(1, lean=True, manifest=lambda m: m["sources"][0]["files"].update({"con": m["sources"][0]["files"]["input.txt"]})), PATH, VALIDATE_FILES)
check("source-files-none", parent_only(1, lean=True, manifest=source_edit(files={})), BOUND_FILES, VALIDATE_FILES)
check("source-file-member-extra-field", parent_only(1, lean=True, manifest=lambda m: m["sources"][0]["files"]["input.txt"].update(x=1)), OBJECT, VALIDATE_FILES)
check("source-revision-differs-from-its-files", parent_only(1, lean=True, manifest=source_edit(source_revision=D1)), "snapshot_revision_digest_mismatch",
      'identifier("evidence-artifact-closure/v1", source["files"]) == revision')
check("source-revision-twice-is-refused-before-the-closure", parent_only(1, take=2, extras=1, manifest=lambda m: m["sources"][1].update(source_revision=m["sources"][0]["source_revision"])),
      "snapshot_source_duplicate", "revision not in sources")
RECORD_FILE = '"source-record.json" in files and document(files["source-record.json"]) == source["descriptor"]'
DESCRIPTOR_MISMATCH = "snapshot_source_descriptor_mismatch"
check("source-record-file-missing", parent_only(1, lean=True, source_files=input_files(lambda files: files.pop("source-record.json"))), DESCRIPTOR_MISMATCH, RECORD_FILE)
check("source-record-file-not-json", parent_only(1, lean=True, source_files=input_files(lambda files: files.update({"source-record.json": b"{"}))), INVALID_JSON, RECORD_FILE)
check("source-record-file-not-an-object", parent_only(1, lean=True, source_files=input_files(lambda files: files.update({"source-record.json": b"[]"}))), "snapshot_object_required", RECORD_FILE)
DESCRIPTOR_FIELDS = 'fields(source["descriptor"], {"schema_version", "source_id", "parents", "normalized_path", "evidence_root", "temporal"})'
SOURCE_CONTRACT = "snapshot_source_contract_invalid"
check("descriptor-missing-parents", parent_only(1, lean=True, parent_descriptor=lambda desc: desc.pop("parents")), OBJECT, DESCRIPTOR_FIELDS)
check("descriptor-source-id-other", parent_only(1, lean=True, parent_descriptor=input_descriptor(source_id="src:other")), SOURCE_CONTRACT, 'descriptor["source_id"] == source["source_id"]')
for slug, value in (("list", []), ):
    check(f"descriptor-temporal-{slug}", parent_only(1, lean=True, parent_descriptor=input_descriptor(temporal=value)), SOURCE_CONTRACT, 'isinstance(descriptor["temporal"], dict)')
check("descriptor-parent-invalid", parent_only(1, lean=True, parent_descriptor=input_descriptor(parents=["x"])), DIGEST_INVALID, 'unique(descriptor["parents"], digest)')
check("descriptor-parents-repeated", parent_only(1, lean=True, parent_descriptor=input_descriptor(parents=[D1, D1])), DUPLICATE, 'unique(descriptor["parents"], digest)')
check("descriptor-parents-not-a-list", parent_only(1, lean=True, parent_descriptor=input_descriptor(parents=D1)), LIST_BOUND, 'unique(descriptor["parents"], digest)')
check("descriptor-contract-before-parents", parent_only(1, lean=True, parent_descriptor=input_descriptor(parents=["x"], schema_version="other")), SOURCE_CONTRACT, 'descriptor["schema_version"] == "evidence-source-revision/v1"')
# ---- normalized text of a source
NORMALIZED_FILE = b"---\nsource_id: " + INPUT_ID.encode() + b"\n---\nbody\n"
NORMALIZED_CHECK = 'normalized is None or path_name(normalized) in files and normalized.endswith(".md")'
NORMALIZED_MISSING = "snapshot_normalized_file_missing"


def normalized(data=NORMALIZED_FILE, path="n.md", name="n.md"):
    return {"source_files": input_files(lambda files: files.update({name: data})), "parent_descriptor": input_descriptor(normalized_path=path)}


check("normalized-path-not-markdown", parent_only(1, lean=True, **normalized(path="n.txt", name="n.txt")), NORMALIZED_MISSING, NORMALIZED_CHECK)
check("normalized-path-not-text", parent_only(1, lean=True, parent_descriptor=input_descriptor(normalized_path=5)), PATH, NORMALIZED_CHECK)
CLAIMS_CALL = 'normalized_claims(files[normalized], source["source_id"], revision)'
check("normalized-file-denies-training", parent_only(1, lean=True, **normalized(b"---\nsource_id: src:input\ntraining_eligible: false\n---\n")), DENIED_ORIGINAL, CLAIMS_CALL)
check("normalized-file-of-another-source", parent_only(1, lean=True, **normalized(b"---\nsource_id: src:other\n---\n")), MISMATCH_SOURCE, CLAIMS_CALL)
check("normalized-file-without-metadata", parent_only(1, lean=True, **normalized(b"just text\n")), NORMALIZED, CLAIMS_CALL)
check("normalized-file-with-a-workspace-policy", parent_only(1, lean=True, **normalized(b"---\nsource_id: src:input\nusage_policy: allow\n---\n")), POLICY_KEY, CLAIMS_CALL)
check("normalized-file-names-another-revision", parent_only(1, lean=True, **normalized(b"---\nsource_id: src:input\nusage_revision_id: " + D2.encode() + b"\n---\n")), REVISION, CLAIMS_CALL)
check("normalized-file-invalid-yaml", parent_only(1, lean=True, **normalized(b"---\nsource_id: [\n---\n")), INVALID_METADATA, CLAIMS_CALL)
CASES.refusal("validate_snapshot", "normalized-file-not-utf8", args=[parent_only(1, lean=True, **normalized(b"---\nsource_id: \xff\n---\n")), MICRO_BYTES], raises="builtins.UnicodeDecodeError",
              message="'utf-8' codec can't decode byte 0xff in position 15: invalid start byte", guard=CLAIMS_CALL)
# ---- the evidence root
ROOT_CHECK = 'any(path.startswith(path_name(evidence_root) + "/") for path in files)'
ROOT_MISSING = "snapshot_evidence_root_missing"
check("evidence-root-is-a-prefix-of-a-name", parent_only(1, lean=True, parent_descriptor=input_descriptor(evidence_root="inp")), ROOT_MISSING, ROOT_CHECK)
check("evidence-root-not-text", parent_only(1, lean=True, parent_descriptor=input_descriptor(evidence_root=5)), PATH, ROOT_CHECK)

# ---- the use a source's grant allows
USE_CALL = 'validate_use(source, policy, clock, request)'
SIGNATURE_MISMATCH = "snapshot_signature_mismatch"


def edit_grant(**changes):
    return {"grant": lambda payload: payload.update(changes)}


def edit_scrub(**changes):
    return {"scrub": lambda payload: payload.update(changes)}


def source_envelope(key, **changes):
    """Changes an envelope of the source after it was signed, in the manifest that is then digested again."""
    def hook(m):
        m["sources"][0][key]["payload"].update(changes)
    return hook


check("grant-denies-export", parent_only(1, **edit_grant(permissions={"retrieval": True, "training": True, "export": False})), DENIED, USE_CALL)
check("grant-of-another-source", parent_only(1, **edit_grant(source_id="src:other")), GRANT_BINDING, USE_CALL)
check("grant-retention-other", parent_only(1, **edit_grant(retention="workspace-managed")), "snapshot_retention_unsupported", USE_CALL)
check("grant-ended-before-the-capture", parent_only(1, **edit_grant(expires_at="2026-09-01T00:00:00Z")), USAGE_VALIDITY, USE_CALL)
check("grant-extra-field", parent_only(1, **edit_grant(x=1)), OBJECT, USE_CALL)
check("scrub-redaction-differs", parent_only(1, **edit_scrub(redaction_policy={"id": "other", "revision": "1"})), SCRUB_BINDING, USE_CALL)
check("scrub-completed-after-it-was-issued", parent_only(1, **edit_scrub(completed_at="2026-02-03T00:00:00Z")), "snapshot_scrub_interval_invalid", USE_CALL)
check("scrub-tool-invalid", parent_only(1, **edit_scrub(tool={"name": "a b", "version": "1"})), IDENTITY, USE_CALL)
check("grant-signature-wrong", parent_only(1, manifest=lambda m: m["sources"][0]["grant"]["authentication"].update(signature="0" * 64)), SIGNATURE_MISMATCH, USE_CALL)
check("grant-envelopes-swapped", parent_only(1, manifest=lambda m: m["sources"][0].update(grant=m["sources"][0]["scrub"], scrub=m["sources"][0]["grant"])), SUPPORTED, USE_CALL)
check("grant-signed-by-an-unlisted-key", parent_only(1, manifest=lambda m: m["sources"][0]["grant"]["authentication"].update(key_id="other-key")), AUTHORIZED, USE_CALL)
check("grant-of-another-policy-revision", parent_only(1, manifest=lambda m: m["sources"][0]["grant"]["authentication"].update(policy_revision="2")), "snapshot_authentication_policy_mismatch", USE_CALL)
check("grant-authentication-after-its-expiry", parent_only(1), OUTSIDE, USE_CALL, now=datetime(2026, 12, 2, tzinfo=UTC))
check("grant-with-a-clock-at-the-grant-end", parent_only(1), USAGE_VALIDITY, USE_CALL, now=datetime(2026, 11, 30, tzinfo=UTC))
check("grant-with-a-clock-just-before-the-grant-end", parent_only(1), LIST_BOUND, EXAMPLES_LIST, now=datetime(2026, 11, 29, 23, 59, 59, tzinfo=UTC))

# ---- temporal sources
TEMPORAL_SOURCE_CALL = 'temporal_source(source, files, proofs[revision], policy, request["temporal"], temporal_time)'


def availability(**changes):
    return lambda m: m["temporal"]["availability"].update(changes)


def only_revision(m):
    return next(iter(m["temporal"]["availability"]))


check("temporal-source-without-an-entry", parent_only(2, manifest=lambda m: m["temporal"].update(availability={})), "snapshot_temporal_source_missing", "revision in proofs")
check("temporal-audit-with-a-proof", parent_only(2, policy=POLICY, mode="available", manifest=lambda m: m["selection"]["temporal"].update(mode="historical-audit")), "snapshot_unexpected_availability_proof", TEMPORAL_SOURCE_CALL)
check("temporal-available-without-a-proof", parent_only(2, policy=POLICY, mode="available", manifest=lambda m: m["temporal"].update(availability={k: None for k in m["temporal"]["availability"]})), OBJECT, TEMPORAL_SOURCE_CALL)
check("temporal-available-proof-forged", parent_only(2, policy=POLICY, mode="available", manifest=lambda m: next(iter(m["temporal"]["availability"].values()))["body"]["receipt"]["authentication"].update(signature="0" * 64)),
      SIGNATURE_MISMATCH, TEMPORAL_SOURCE_CALL)
check("temporal-available-proof-observed-late", parent_only(2, policy=POLICY, mode="available", manifest=lambda m: next(iter(m["temporal"]["availability"].values())).update(observed_at="2026-09-01T13:00:01Z")),
      OBSERVATION, TEMPORAL_SOURCE_CALL)
check("temporal-cutoff-before-publication", parent_only(2, manifest=lambda m: m["selection"]["temporal"].update(cutoff="2026-03-01T00:00:00Z")), "temporal_future_publication", TEMPORAL_SOURCE_CALL)
check("temporal-checkpoint-before-the-observation", parent_only(2, manifest=lambda m: m["temporal"].update(checkpoint_observed_at="2026-03-19T00:00:00Z")), TS_AFTER, TEMPORAL_SOURCE_CALL)
check("temporal-source-without-metadata", parent_only(2, parent_descriptor=input_descriptor(temporal={})), "temporal_metadata_unsupported", TEMPORAL_SOURCE_CALL)
check("temporal-grant-checked-before-the-clocks", parent_only(2, manifest=lambda m: m["temporal"].update(availability={}), **edit_grant(purposes=["other"])), PURPOSE_DENIED, USE_CALL)
# ---- the closure of the sources
check("sources-out-of-order", parent_only(1, take=2, extras=1, manifest=lambda m: m["sources"].reverse()), "snapshot_artifact_closure_incomplete", "list(sources) == sorted(sources)")
check("blob-no-source-refers-to", parent_only(1, bundle=lambda b: b["blobs"].update({bind(b"zz")["content_hash"]: "eno="})), "snapshot_artifact_closure_incomplete", "referenced == set(blobs)")
check("temporal-proofs-for-another-revision-too", parent_only(2, manifest=lambda m: m["temporal"]["availability"].update({D1: None})), "snapshot_temporal_closure_incomplete", "not temporal or set(proofs) == set(sources)")
INPUT_FIELDS_CALL = 'fields(manifest["execution_inputs"], {"availability"})'
INPUT_PROOFS = "snapshot_execution_input_proofs_incomplete"
INPUT_PROOFS_CHECK = 'isinstance(input_proofs, dict) and set(input_proofs) == set(sources)'
check("execution-inputs-not-an-object", parent_only(3, manifest=lambda m: m.update(execution_inputs=[])), OBJECT, INPUT_FIELDS_CALL)
for slug, value in (("none", None), ):
    check(f"execution-input-proofs-{slug}", parent_only(3, manifest=lambda m, value=value: m["execution_inputs"].update(availability=value)), INPUT_PROOFS, INPUT_PROOFS_CHECK)
check("execution-input-proofs-without-the-source", parent_only(3, manifest=lambda m: m["execution_inputs"].update(availability={})), INPUT_PROOFS, INPUT_PROOFS_CHECK)

# ---- the lineage nodes
LINEAGE_LIST = 'items(manifest["lineage"], BOUNDS["lineage_nodes"], 1)'
NODE_FIELDS = 'fields(node, {"node_id", "kind", "parents", "source_id", "depth"})'
NODE_INVALID = "snapshot_lineage_node_invalid"
NODE_CHECK = 'node["kind"] in {"source", "derived", "snapshot", "dataset", "adapter", "model"}'
SOURCE_MISMATCH = "snapshot_lineage_source_mismatch"
LAST = dg("f")


def node_edit(**changes):
    return lambda m: m["lineage"][0].update(changes)


def derived(**changes):
    return {"node_id": LAST, "kind": "derived", "parents": [D1], "source_id": None, "depth": 1, **changes}


def with_nodes(*nodes, replace=False):
    def hook(m):
        m["lineage"] = [*nodes] if replace else [*m["lineage"], *nodes]
    return hook


check("lineage-none", parent_only(1, manifest=lambda m: m.update(lineage=[])), LIST_BOUND, LINEAGE_LIST)
check("lineage-one-over-the-limit", parent_only(1, manifest=lambda m: m.update(lineage=[{}] * 129)), LIST_BOUND, LINEAGE_LIST)
check("lineage-at-the-limit-reach-their-fields", parent_only(1, manifest=lambda m: m.update(lineage=[{}] * 128)), OBJECT, NODE_FIELDS)
check("lineage-node-id-invalid", parent_only(1, manifest=node_edit(node_id="x")), DIGEST_INVALID, 'digest(node["node_id"])')
check("lineage-node-twice", parent_only(1, manifest=lambda m: m["lineage"].append(dict(m["lineage"][0]))), NODE_INVALID, "node_id not in nodes")
for slug, kind in (("case", "Source"), ):
    check(f"lineage-node-kind-{slug}", parent_only(1, manifest=node_edit(kind=kind)), NODE_INVALID, NODE_CHECK, backstop='node["source_id"] is None and node["parents"]')
CASES.refusal("validate_snapshot", "lineage-node-kind-unhashable", args=[parent_only(1, manifest=node_edit(kind=["source"])), MICRO_BYTES], raises="builtins.TypeError",
              message="cannot use 'list' as a set element (unhashable type: 'list')", guard=NODE_CHECK)
for slug, depth in (("text", "0"), ):
    check(f"lineage-node-depth-{slug}", parent_only(1, manifest=node_edit(depth=depth)), NODE_INVALID, 'type(node["depth"]) is int')
check("lineage-node-depth-negative", parent_only(1, manifest=node_edit(depth=-1)), NODE_INVALID, '0 <= node["depth"] <= 64')
check("lineage-node-depth-one-over-the-limit", parent_only(1, manifest=node_edit(depth=65)), NODE_INVALID, '0 <= node["depth"] <= 64')
check("lineage-node-depth-at-the-limit", parent_only(1, manifest=node_edit(depth=64)), LIST_BOUND, EXAMPLES_LIST)
check("lineage-node-parents-invalid", parent_only(1, manifest=node_edit(parents=["x"])), DIGEST_INVALID, 'unique(node["parents"], digest)')
check("lineage-node-parents-repeated", parent_only(1, manifest=node_edit(parents=[D1, D1])), DUPLICATE, 'unique(node["parents"], digest)')
check("lineage-node-parents-not-a-list", parent_only(1, manifest=node_edit(parents=None)), LIST_BOUND, 'unique(node["parents"], digest)')
check("lineage-node-checked-before-the-parents", parent_only(1, manifest=node_edit(parents=["x"], depth=-1)), NODE_INVALID, '0 <= node["depth"] <= 64')
check("lineage-source-node-for-an-unknown-source", parent_only(1, manifest=with_nodes({"node_id": LAST, "kind": "source", "parents": [], "source_id": INPUT_ID, "depth": 0})), SOURCE_MISMATCH, "node_id in sources")
check("lineage-source-node-without-a-source-id", parent_only(1, manifest=node_edit(source_id=None)), SOURCE_MISMATCH, 'node["source_id"] == sources[node_id]["source_id"]')
check("lineage-source-node-with-other-parents", parent_only(1, manifest=node_edit(parents=[D1])), SOURCE_MISMATCH, 'node["parents"] == sources[node_id]["descriptor"]["parents"]')
check("lineage-source-node-with-the-parents-in-another-order", parent_only(1, parent_descriptor=input_descriptor(parents=[D1, D2]), manifest=node_edit(parents=[D2, D1])), SOURCE_MISMATCH,
      'node["parents"] == sources[node_id]["descriptor"]["parents"]')
for kind in ("model",):
    check(f"lineage-{kind}-node-is-allowed", parent_only(1, manifest=with_nodes(derived(kind=kind))), LIST_BOUND, EXAMPLES_LIST)
check("lineage-derived-node-without-parents", parent_only(1, manifest=with_nodes(derived(parents=[]))), NODE_INVALID, 'node["source_id"] is None and node["parents"]')
check("lineage-derived-node-temporal-before-shape", parent_only(2, manifest=with_nodes(derived(parents=[]))), "snapshot_temporal_non_source_lineage_unsupported",
      "require(not temporal, \"snapshot_temporal_non_source_lineage_unsupported\")")

check("lineage-nodes-out-of-order", parent_only(1, manifest=with_nodes(derived(node_id=dg("0")))), SOURCE_MISMATCH, "list(nodes) == sorted(nodes)")
check("lineage-nodes-in-order", parent_only(1, manifest=lambda m: (with_nodes(derived(node_id=dg("0")))(m), m["lineage"].reverse())), LIST_BOUND, EXAMPLES_LIST)
check("lineage-without-the-source-node", parent_only(1, manifest=with_nodes(derived(), replace=True)), SOURCE_MISMATCH, "set(sources) == {key for key, value in nodes.items() if value[\"kind\"] == \"source\"}")

# ---- the examples
EXAMPLE_FIELDS = ('fields(example, {"source_revision", "record_id", "receipt_id", "label", "outcome", "episode_id", "task_id", "run_id",\n'
                  '                         "problem_id", "input_group_id", "held_out_role"}\n'
                  '               | ({"market_simulation"} if profiled and "market_simulation" in example else set()))')
EXAMPLE_REVISION = "snapshot_example_revision_invalid"
EXAMPLE_REVISION_CHECK = 'revision in sources and revision in request["source_revisions"] and revision not in selected'
EXAMPLE_BASE = {"record_id": D1, "receipt_id": D2, "label": "positive", "outcome": "passed", "episode_id": "episode", "task_id": "task", "run_id": "run",
                "problem_id": "problem", "input_group_id": "group", "held_out_role": "training"}
RECORD_MISSING_REASON = "snapshot_execution_record_missing"
RECORD_PREFIX = ("prefix is not None", 2)
ANCESTORS_CALL = ("ancestors(revision, set())", 3)


def example_of_parent(**changes):
    def hook(m):
        m["examples"] = [{**EXAMPLE_BASE, "source_revision": m["sources"][0]["source_revision"], **changes}]
    return hook


check("examples-one-over-the-limit", parent_only(1, manifest=lambda m: m.update(examples=[{}] * 33)), LIST_BOUND, EXAMPLES_LIST)
check("examples-at-the-limit-reach-their-fields", parent_only(1, manifest=lambda m: m.update(examples=[{}] * 32)), OBJECT, EXAMPLE_FIELDS)
check("example-of-an-input-has-no-record", parent_only(1, manifest=example_of_parent()), RECORD_MISSING_REASON, RECORD_PREFIX)
check("example-with-a-simulation-in-a-plain-snapshot", parent_only(1, manifest=example_of_parent(market_simulation={})), OBJECT, EXAMPLE_FIELDS)
check("example-revision-invalid", parent_only(1, manifest=example_of_parent(source_revision="x")), DIGEST_INVALID, 'digest(example["source_revision"])')
check("example-revision-not-requested", parent_only(1, manifest=lambda m: (example_of_parent()(m), m["selection"].update(source_revisions=[D1]))), EXAMPLE_REVISION, EXAMPLE_REVISION_CHECK)
check("example-lineage-depth-wrong", parent_only(1, manifest=lambda m: (example_of_parent()(m), m["lineage"][0].update(depth=1))), "snapshot_lineage_depth_mismatch", 'nodes[node_id]["depth"] == depth + 1')
check("example-lineage-parent-unknown", parent_only(1, parent_descriptor=input_descriptor(parents=[D1]), manifest=example_of_parent()), "snapshot_lineage_incomplete_or_cyclic",
      'node_id in nodes and node_id not in active and len(active) <= 64')

# ---- ancestry of a revision
def chain_ids(count):
    return ["sha256:" + format(0x100 + index, "064x") for index in range(count)]


def with_ancestry(builder):
    """The first input revision named by an example, its ancestry written by ``builder(this, other, ids)``; ``other`` is a second input revision."""
    def hook(m):
        this = next(item for item in m["sources"] if item["source_id"] == INPUT_ID)
        other = next(item for item in m["sources"] if item is not this)
        nodes = builder(this["source_revision"], other["source_revision"])
        m["lineage"] = sorted(nodes, key=lambda node: node["node_id"])
        m["examples"] = [{**EXAMPLE_BASE, "source_revision": this["source_revision"]}]
        m["selection"]["source_revisions"] = [this["source_revision"]]
    return hook


def chain(length, consistent):
    def build(this, other):
        ids = chain_ids(length)
        nodes = [{"node_id": this, "kind": "source", "parents": [ids[0]], "source_id": INPUT_ID, "depth": length + 1 if consistent else 0},
                 {"node_id": other, "kind": "source", "parents": [], "source_id": "src:extra0", "depth": 0}]
        for position, node_id in enumerate(ids):
            nodes.append({"node_id": node_id, "kind": "derived", "parents": [ids[position + 1] if position + 1 < length else other], "source_id": None,
                          "depth": length - position if consistent else 0})
        return nodes
    return build


def chained(length, consistent):
    return parent_only(1, take=2, extras=1, parent_descriptor=lambda desc: desc.update(parents=[chain_ids(length)[0]]) if desc["source_id"] == INPUT_ID else None,
                       manifest=with_ancestry(chain(length, consistent)))


ACTIVE = 'node_id in nodes and node_id not in active and len(active) <= 64'
LINEAGE_INCOMPLETE = "snapshot_lineage_incomplete_or_cyclic"
check("ancestry-at-the-depth-limit", chained(63, True), RECORD_MISSING_REASON, RECORD_PREFIX)
check("ancestry-one-level-too-deep", chained(64, False), LINEAGE_INCOMPLETE, ("len(active) <= 64", 2))


def cycle(this, other):
    first, second = chain_ids(2)
    return [{"node_id": this, "kind": "source", "parents": [first], "source_id": INPUT_ID, "depth": 0},
            {"node_id": other, "kind": "source", "parents": [], "source_id": "src:extra0", "depth": 0},
            {"node_id": first, "kind": "derived", "parents": [second], "source_id": None, "depth": 0},
            {"node_id": second, "kind": "derived", "parents": [first], "source_id": None, "depth": 0}]


def diamond(this, other):
    first = chain_ids(1)[0]
    return [{"node_id": this, "kind": "source", "parents": [first, other], "source_id": INPUT_ID, "depth": 2},
            {"node_id": other, "kind": "source", "parents": [], "source_id": "src:extra0", "depth": 0},
            {"node_id": first, "kind": "derived", "parents": [other], "source_id": None, "depth": 1}]


def lopsided(this, other):
    first = chain_ids(1)[0]
    return [{"node_id": this, "kind": "source", "parents": [first, other], "source_id": INPUT_ID, "depth": 1},
            {"node_id": other, "kind": "source", "parents": [], "source_id": "src:extra0", "depth": 0},
            {"node_id": first, "kind": "derived", "parents": [other], "source_id": None, "depth": 1}]


def own_parents(parents):
    return lambda desc: desc.update(parents=parents) if desc["source_id"] == INPUT_ID else None


check("ancestry-with-a-cycle", parent_only(1, take=2, extras=1, parent_descriptor=own_parents(chain_ids(2)[:1]), manifest=with_ancestry(cycle)), LINEAGE_INCOMPLETE, ACTIVE)
EXTRA = next(item["source_revision"] for item in assemble(1, extras=1)["sources"] if item["source_id"] == "src:extra0")

# ---- whole snapshots: what is accepted, and what each change of a valid one is refused for
QUALIFICATION_REQUIRED = "snapshot_qualification_validator_required"
QUALIFIER = "qualify_source is not None"
EXAMPLE_EXECUTION = ("execution(originals, source[\"source_id\"], policy, clock, historical=historical_inputs)", 1)
OTHER_EXECUTION = ("execution(originals, source[\"source_id\"], policy, clock, historical=historical_inputs)", 2)
CUTOFF_EXECUTION = ('execution(originals, source["source_id"], policy, instant(request["temporal"]["cutoff"]), historical=historical_inputs)', 1)


NO_QUALIFICATIONS = stand_in(returns([]), calls=False)


def accepted(slug, data, *, qualifier=NO_QUALIFICATIONS, now=None, superseded=None):
    """A bundle that passes every check: ``validate_snapshot`` returns its result."""
    kwargs = {"qualify_source": qualifier}
    if now is not None:
        kwargs["current_time"] = now
    if superseded is not None:
        kwargs["superseded_validators"] = superseded
    V("validate_snapshot", slug, [data, trust_for(data)], kwargs)


def accept(slug, version, **knobs):
    accepted(slug, full(version, realistic=True, **knobs))


check("no-qualification-validator-given", full(1, realistic=True), QUALIFICATION_REQUIRED, QUALIFIER)


# the clock may be later than the capture

# ---- an example that is refused after its run is read
def example_edit(**changes):
    return lambda m: m["examples"][0].update(changes)


def child_parent_of(m):
    return next(item["source_revision"] for item in m["sources"] if item["source_id"] == INPUT_ID)


check("run-generator-is-another-agent", full(1, payload=set_payload(generating_agent="someone")), BINDING, EXAMPLE_EXECUTION)
check("run-record-missing", full(1, source_files=lambda sid, files: files.pop("evidence/execution-record.json") if sid == CHILD_ID else None), "snapshot_execution_record_missing", EXAMPLE_EXECUTION)
check("run-record-not-signed-by-a-listed-key", full(1, payload=set_payload(), record=lambda record: record["records"][0]["authentication"].update(key_id="other-key")), AUTHORIZED, EXAMPLE_EXECUTION)
EXAMPLE_BINDING = "snapshot_example_binding_mismatch"
EXAMPLE_EQUAL = 'example == {"source_revision": revision, **result["example"]}'
for slug, changes in (("problem", {"problem_id": "other"}),):
    check(f"example-{slug}-differs-from-the-run", full(1, manifest=example_edit(**changes)), EXAMPLE_BINDING, EXAMPLE_EQUAL)
NEGATIVE = dict(payload=set_payload(outcome="failed"), receipt=set_receipt(outcome="failed", counts=counts_for(failed=1), assertions=[{**ASSERTION, "outcome": "failed"}]))
check("negative-example-not-requested", full(1, manifest=lambda m: m["examples"][0].update(label="negative", outcome="failed"), **NEGATIVE), "snapshot_negative_not_requested",
      'example["label"] != "negative" or request["include_negative_examples"]')
check("negative-example-binding-before-the-request", full(1, manifest=lambda m: m["examples"][0].update(outcome="failed"), **NEGATIVE), EXAMPLE_BINDING, EXAMPLE_EQUAL)
check("example-twice", full(1, manifest=lambda m: m["examples"].append(dict(m["examples"][0]))), EXAMPLE_REVISION, EXAMPLE_REVISION_CHECK)
INPUT_LINEAGE_REASON = "snapshot_execution_input_lineage_missing"
check("run-input-not-in-the-lineage-of-the-run", full(1, child_descriptor=lambda desc: desc.update(parents=[])), INPUT_LINEAGE_REASON, "parent in closure - {revision}")
check("run-input-of-another-source-id", full(1, payload=lambda payload: payload["inputs"][0].update(source_id="src:other")), INPUT_LINEAGE_REASON,
     ('sources[parent]["source_id"] == item["source_id"]', 2))
check("run-input-bytes-differ-from-the-revision", full(1, child_input=b"i2"), INPUT_LINEAGE_REASON,
      ('{key: item[key] for key in ("content_hash", "size_bytes")} in sources[parent]["files"].values()', 1))
DERIVED = chain_ids(1)[0]


def derived_input(m):
    parent = child_parent_of(m)
    for node in m["lineage"]:
        if node["source_id"] == CHILD_ID:
            node.update(parents=[DERIVED], depth=2)
    m["lineage"] = sorted([*m["lineage"], {"node_id": DERIVED, "kind": "derived", "parents": [parent], "source_id": None, "depth": 1}], key=lambda node: node["node_id"])
    for item in m["sources"]:
        if item["source_id"] == CHILD_ID:
            pass


check("run-input-is-an-ancestor-that-is-not-a-source", full(1, payload=lambda payload: payload["inputs"][0].update(revision_id=DERIVED),
                                                            child_descriptor=lambda desc: desc.update(parents=[DERIVED]), manifest=derived_input),
      INPUT_LINEAGE_REASON, ("parent in sources", 3))
# ---- the rest of the closure
CLOSURE = "snapshot_lineage_closure_incomplete"
check("examples-out-of-order", full(1, second_run=True, manifest=lambda m: m["examples"].reverse()), CLOSURE, "selected == sorted(selected)")
check("a-source-no-example-reaches", full(1, extras=1), CLOSURE, "included == set(nodes)")
# ---- the runs that are inputs of others
check("run-over-a-run-whose-input-is-not-in-its-lineage", canon(finish(nested_world(3, middle_desc=lambda desc: desc.update(parents=[]), link_data=True))), INPUT_LINEAGE_REASON,
      ("parent in ancestors(revision, set()) - {revision}", 2), backstop=("parent in ancestors(revision, set()) - {revision}", 1))
# ---- the history of the inputs
CONTEXT_CALL = ('execution_input_context(sources, files_by_revision, nodes, input_proofs, policy, clock,\n'
                '                                         temporal_time if temporal else captured)')
check("input-published-after-the-input-cutoff", full(3, parent_descriptor=lambda desc: desc.update(temporal=clock_with(
    published_at=claim("2026-09-01T00:00:00Z"), available_at=claim("2026-09-01T00:00:00Z")))), "temporal_future_publication", CONTEXT_CALL)
check("current-run-in-a-historical-snapshot", full(3, payload=lambda payload: payload["temporal"].update(mode="current", cutoff=None)), "snapshot_execution_contract_unnecessary", 'result["historical"]')
check("plain-runs-in-a-profile-snapshot", full(3, manifest=lambda m: (m.update(schema_version=MANIFESTS[4], contract=CONTRACTS[4], execution_profiles=["market-simulation/v1"]), m["exporter"].update(version=CONTRACTS[4])),
                                              bundle=lambda b: b.update(schema_version=SCHEMAS[4])), "snapshot_execution_profiles_mismatch",
      'result["execution_profiles"] == manifest.get("execution_profiles", [])')
check("cutoff-after-a-run-was-authenticated", full(2, mode="available", child_descriptor=lambda desc: desc["temporal"].update(published_at=claim("2026-09-01T00:00:00Z"), available_at=claim("2026-09-01T00:00:00Z")),
                                                    manifest=lambda m: m["selection"]["temporal"].update(cutoff="2026-09-01T00:25:00Z")), OUTSIDE, CUTOFF_EXECUTION)
# ---- exclusions
EXCLUSIONS = 'items(manifest["exclusions"], BOUNDS["selected_revisions"])'
EXCLUSION_FIELDS = 'fields(item, {"source_revision", "reason"})'
COVERAGE_CHECK = "snapshot_selection_coverage_incomplete"
SORTED_EXCLUSIONS = "excluded == sorted(set(excluded))"
NOT_SELECTED = "not set(excluded) & set(selected)"
REQUEST_COVERED = 'set(request["source_revisions"]) == set(selected) | set(excluded)'


def excluding(*items, request=()):
    def hook(m):
        m["exclusions"] = [{"source_revision": revision, "reason": "reason"} for revision in items]
        m["selection"]["source_revisions"] = sorted({*m["selection"]["source_revisions"], *request})
        m["coverage"].update(excluded_count=len(items))
    return hook


check("exclusions-one-over-the-limit", full(1, manifest=lambda m: m.update(exclusions=[{}] * 33)), LIST_BOUND, EXCLUSIONS)
check("exclusions-at-the-limit-reach-their-fields", full(1, manifest=lambda m: m.update(exclusions=[{}] * 32)), OBJECT, EXCLUSION_FIELDS)
check("exclusion-revision-invalid", full(1, manifest=lambda m: m.update(exclusions=[{"source_revision": "x", "reason": "r"}])), DIGEST_INVALID, 'digest(item["source_revision"])')
check("exclusion-reason-invalid", full(1, manifest=lambda m: m.update(exclusions=[{"source_revision": D1, "reason": "a b"}])), IDENTITY, 'name(item["reason"])')
check("exclusions-repeated", full(1, manifest=excluding(D1, D1, request=[D1])), COVERAGE_CHECK, SORTED_EXCLUSIONS)
check("exclusion-of-a-selected-revision", full(1, manifest=lambda m: (excluding(m["selection"]["source_revisions"][0])(m))), COVERAGE_CHECK, NOT_SELECTED)
check("revision-requested-but-neither-selected-nor-excluded", full(1, manifest=lambda m: m["selection"].update(source_revisions=sorted([*m["selection"]["source_revisions"], D1]))), COVERAGE_CHECK, REQUEST_COVERED)
# ---- coverage
COVERAGE_FIELDS = ('fields(manifest["coverage"], {"selection_complete", "artifact_closure_complete", "included_count",\n'
                   '                                            "excluded_count", "source_count", "lineage_count", "blob_count"})')
COVERAGE_TYPES = ('all(type(coverage[key]) is bool if key.endswith("_complete") else type(coverage[key]) is int\n'
                  '                for key in coverage)')
COVERAGE_EQUAL = ('coverage == {"selection_complete": True, "artifact_closure_complete": True,\n'
                  '                                     "included_count": len(selected), "excluded_count": len(excluded),\n'
                  '                                     "source_count": len(sources), "lineage_count": len(nodes), "blob_count": len(blobs)}')


def coverage_edit(**changes):
    return lambda m: m["coverage"].update(changes)


check("coverage-not-an-object", full(1, manifest=lambda m: m.update(coverage=[])), OBJECT, COVERAGE_FIELDS)
for slug, changes in (("selection-complete-as-a-number", {"selection_complete": 1}), ("included-count-as-a-boolean", {"included_count": True}), ):
    check(f"coverage-{slug}", full(1, manifest=coverage_edit(**changes)), "snapshot_coverage_types_invalid", COVERAGE_TYPES)
for slug, changes in (("closure-incomplete", {"artifact_closure_complete": False}), ):
    check(f"coverage-{slug}", full(1, manifest=coverage_edit(**changes)), "snapshot_coverage_mismatch", COVERAGE_EQUAL)

# ---- what verify_snapshot reports
reported("version-1-succeeds", full(1, realistic=True), qualify_source=NO_QUALIFICATIONS)
reported("empty-bytes", b"")
reported("not-json", b"{")
reported("encoding", tiny(schema_version="x"))
reported("blob-bound", stub(1, blobs={}))
reported("head-reaches-the-sources", stub(1))
reported("grant-changed-after-signing", parent_only(1, manifest=source_envelope("grant", purposes=["other"])))
reported("captured-time-out-of-range-in-utc", stub(1, manifest=lambda m: m["captured_state"].update(observed_at="0001-01-01T00:00:00+01:00")))
V("verify_snapshot", "policy-time-out-of-range-in-utc", [stub(1)], {"trust_policy_bytes": trust(not_before="0001-01-01T00:00:00+01:00")})
reported("a-type-error-is-not-a-reason", tiny(3, manifest=5))
reported("a-profile-manifest-that-is-not-a-container", tiny(4, manifest=None))
reported("superseded-identities-given", stub(1), superseded_validators=frozenset({"old-validator"}))
reported("explicit-no-validator", stub(1), qualify_source=None)
reported("both-keywords", stub(1), qualify_source=None, superseded_validators=frozenset())

# ---- further runs, inputs and clocks
PACKET_JSON = canon({"schema_version": "llm-wiki-qualified-context-packet/v1"})


def packet_as_input(role, data=PACKET_JSON):
    """A second input of the run: a file of the given role, named in the inputs and in the workspace binding."""
    files_hook, record_hook = both(extra_file("packet.json", data, role))

    def payload_hook(payload):
        payload["inputs"].append({"source_id": "src:packet", "revision_id": D2, "artifact": ref("packet.json", data)})
        payload["workspace"]["content_hash"] = ident("evidence-artifact-closure/v1", {"input.txt": bind(b"i"), "packet.json": bind(data)})
    return {"files_edit": files_hook, "record": record_hook, "payload": payload_hook}


exec_value("input-that-is-a-qualified-packet", **packet_as_input("context-packet"))
exec_value("input-that-is-a-context-file", **packet_as_input("context"))
FILES_LLM, RECORD_LLM = both(extra_file("context.json", canon({"schema_version": "llm-wiki-other/v1"}), "context"))
exec_value("context-artifact-of-another-llm-wiki-schema", files_edit=FILES_LLM, record=RECORD_LLM,
           payload=lambda payload: payload["model"].update(context=ref("context.json", canon({"schema_version": "llm-wiki-other/v1"}))))
# The schema name must be followed by its slash to count as a qualified packet.
for slug, schema in (("without-the-slash", "llm-wiki-qualified-context-packet"), ("with-a-suffix-in-place-of-the-slash", "llm-wiki-qualified-context-packet-v1")):
    unslashed = canon({"schema_version": schema})
    files_hook, record_hook = both(extra_file("context.json", unslashed, "context"))
    exec_value(f"context-artifact-schema-{slug}", files_edit=files_hook, record=record_hook,
               payload=lambda payload, unslashed=unslashed: payload["model"].update(context=ref("context.json", unslashed)))
exec_value("receipt-issued-at-its-finish", receipt=set_receipt(finished_at=EVALUATOR_ISSUED))
# ---- execution_input_context: proofs, deadlines
AVAILABLE_WORLD = assemble(3, input_mode="available")
PROOF = AVAILABLE_WORLD["manifest"]["execution_inputs"]["availability"][DATA3]
EARLY_RECEIPT = lambda record: record["receipts"].__setitem__(0, sign(record["receipts"][0]["payload"], "evaluator", "judge", EVALUATOR_ISSUED, "2026-10-01T00:00:00Z"))
V("execution_input_context", "audit-inputs-ignore-a-proof-for-the-parent", of_world(3, edit=lambda args: args[3].update({DATA3: PROOF})))
V("execution_input_context", "receipt-expiry-bounds-the-validity", of_world(3, record=EARLY_RECEIPT))
# ---- whole snapshots
PARENT1 = next(item["source_revision"] for item in assemble(1)["parents"])


def counted_derived(m):
    for node in m["lineage"]:
        if node["source_id"] == CHILD_ID:
            node.update(parents=sorted([PARENT1, DERIVED]), depth=2)
    m["lineage"] = sorted([*m["lineage"], {"node_id": DERIVED, "kind": "derived", "parents": [PARENT1], "source_id": None, "depth": 1}], key=lambda node: node["node_id"])
    m["coverage"].update(lineage_count=3)


accept("lineage-with-a-node-that-is-not-a-source-is-accepted", 1, child_descriptor=lambda desc: desc.update(parents=sorted([PARENT1, DERIVED])), manifest=counted_derived)
check("example-revision-requested-but-unknown", parent_only(1, manifest=lambda m: (example_of_parent(source_revision=D1)(m), m["selection"].update(source_revisions=sorted([D1, m["sources"][0]["source_revision"]])))),
      EXAMPLE_REVISION, EXAMPLE_REVISION_CHECK)
LATE_CHECKPOINT = lambda m: next(value for value in m["execution_inputs"]["availability"].values() if value).update(observed_at="2026-09-01T14:00:00Z")
check("input-proof-observed-after-the-checkpoint-but-before-the-capture", full(3, temporal=True, input_mode="available", manifest=LATE_CHECKPOINT), OBSERVATION, CONTEXT_CALL)
NESTED_PLAIN = dict(top_current=True, bundle_edits={"realistic": True})
check("first-run-of-a-plain-snapshot-is-refused", canon(finish(nested_world(1, top_current=True, middle={"generator_issued": "2026-08-01T00:05:00Z"}))), BINDING, OTHER_EXECUTION)
check("input-of-the-first-run-of-a-plain-snapshot-is-not-in-its-lineage", canon(finish(nested_world(1, top_current=True, middle_desc=lambda desc: desc.update(parents=[]), link_data=True))),
      INPUT_LINEAGE_REASON, ("parent in ancestors(revision, set()) - {revision}", 2))
check("first-run-authenticated-after-the-cutoff", canon(finish(nested_world(2, temporal=True, top_current=True, middle={"started": "2026-09-01T12:10:00Z", "finished": "2026-09-01T12:20:00Z",
      "generator_issued": "2026-09-01T12:25:00Z", "evaluator_issued": "2026-09-01T12:30:00Z"}))), OUTSIDE,
      ('execution(originals, source["source_id"], policy, instant(request["temporal"]["cutoff"]), historical=historical_inputs)', 2))
accepted("first-run-with-an-unlisted-lookalike-file-is-accepted", canon(finish(nested_world(1, top_current=True, bundle_edits={"realistic": True},
      middle={"source_files": lambda sid, files: files.update({"evidence_x": b"x"}) if sid == "run:middle" else None}))))
check("input-of-the-first-run-names-another-source", canon(finish(nested_world(1, top_current=True, middle={"payload": lambda payload: payload["inputs"][0].update(source_id="src:other")}))),
      INPUT_LINEAGE_REASON, ('sources[parent]["source_id"] == item["source_id"]', 3))


# ---- a simulation run that is an input, not the example
def simulation_input_world():
    """Version-three snapshot whose selected run is a plain run over a simulation run's result."""
    simulated = assemble(4)
    simulation, simulation_files = simulated["child"], simulated["files"][simulated["child"]["source_revision"]]
    top, top_files, _payload, record = make_run(
        "run:top", [(simulation, "s-result.json", simulation_files["evidence/result.json"])], started="2026-09-01T13:00:00Z", finished="2026-09-01T13:10:00Z",
        generator_issued="2026-09-01T13:20:00Z", evaluator_issued="2026-09-01T13:30:00Z", mode="historical-audit", cutoff="2026-09-01T12:00:00Z",
        published="2026-09-01T13:30:00Z", observed="2026-09-01T14:00:00Z")
    example = {"source_revision": top["source_revision"], "record_id": record["selected_record_id"], "receipt_id": record["selected_receipt_id"], "label": "positive",
               "outcome": "passed", "episode_id": "episode", "task_id": "task", "run_id": "run", "problem_id": "problem", "input_group_id": "group", "held_out_role": "training"}
    return package(3, [*simulated["sources"], top], {**simulated["files"], top["source_revision"]: top_files}, [example], edits={"policy": NO_ARCHIVE})


check("simulation-run-that-is-only-an-input-needs-the-profile-contract", canon(finish(simulation_input_world())), "snapshot_execution_profile_contract_required",
      'not result["execution_profiles"] or profiled')


# ----------------------------------------------------------------------------- after the qualifier is known
PACKET = "snapshot_packet_qualifications_mismatch"
SUPERSEDED = "snapshot_packet_validator_superseded"
REGISTRATION_BINDING = "snapshot_registration_binding_mismatch"
QUALIFIER_CALL = "qualify_source(sources[revision], files_by_revision[revision])"
QUALIFICATION_ITEM = '{"source_revision": revision, **qualification}'
QUALIFICATIONS_DIFFER = 'canonical(manifest["qualifications"]) != canonical(qualifications)'
SUPERSEDED_CHECK = 'superseded_generation(manifest["qualifications"], qualifications, superseded_validators)'
REGISTRATION_PAYLOAD = 'fields(registration.get("payload"), {"schema_version", "state_id", "workspace_binding", "request_id", "expected_checkpoint", "action", "body"})'
REGISTRATION_EQUAL = ('payload == {"schema_version": "evidence-usage-command/v1", "state_id": state["state_id"],\n'
                      '                        "workspace_binding": state["workspace_binding"], "request_id": name(payload["request_id"]),\n'
                      '                        "expected_checkpoint": state["checkpoint"], "action": "register",\n'
                      '                        "body": {"node_id": bundle["snapshot_id"], "kind": "snapshot", "parents": selected}}')
REGISTRATION_ISSUED = 'instant(registration["authentication"]["issued_at"])'
REGISTRATION_AUTH = 'authenticate(registration, "usage", policy, registration_clock)'
NEW = {"path": "evidence/packet.json", "validator": "validator-new", "ok": True}
OLD = {**NEW, "validator": "validator-old"}
CALLS = stand_in(returns([NEW]))
NEW_ONLY = stand_in(returns([NEW]), calls=False)
REAL_QUALIFIER = function("qualify_source", script="_snapshot_qualifications")


def hooks(*items):
    def apply_all(value):
        for item in items:
            item(value)
    return apply_all


def qualified(items):
    """The manifest as an exporter records it: each source's qualifications, in the order of the revisions."""
    def hook(m):
        m["qualifications"] = [{"source_revision": item["source_revision"], **q} for item in sorted(m["sources"], key=lambda s: s["source_revision"]) for q in items]
    return hook


def registration(*, issued="2026-09-02T01:00:00Z", expires="2026-12-01T00:00:00Z", role="usage", principal="owner", payload=None, body=None, auth=None):
    """A registration receipt signed afresh over the bundle's own identifier, with the changes named."""
    def hook(b):
        selected = [item["source_revision"] for item in b["manifest"]["examples"]]
        command = {"schema_version": "evidence-usage-command/v1", "state_id": STATE["state_id"], "workspace_binding": STATE["workspace_binding"],
                   "request_id": "request", "expected_checkpoint": STATE["checkpoint"], "action": "register",
                   "body": {"node_id": b["snapshot_id"], "kind": "snapshot", "parents": selected}}
        command.update(payload or {})
        command["body"] = {**command["body"], **(body or {})}
        b["registration"] = sign(command, role, principal, issued, expires, **(auth or {}))
    return hook


def bundle_of(version=1, *, items=(), manifest=None, bundle=None, **knobs):
    return full(version, realistic=True, manifest=hooks(qualified(items), *([manifest] if manifest else [])), **({"bundle": bundle} if bundle else {}), **knobs)


def refused(slug, data, qualifier, reason, guard, **kwargs):
    options = {"qualify_source": qualifier, **kwargs}
    now = options.pop("now", None)
    if now is not None:
        options["current_time"] = now
    R("validate_snapshot", slug, reason, guard, [data, trust_for(data)], options)


# ---- the result of an accepted snapshot
accepted("accepted-with-the-calls-recorded", bundle_of(1, items=[NEW]), qualifier=CALLS)
accepted("accepted-with-the-real-qualifier", bundle_of(1), qualifier=REAL_QUALIFIER)


# ---- the real qualifier on a run that holds a context packet: it calls the installed validator (``needs``)
# These two vectors freeze only that the real qualifier returns something the manifest does not record, so the snapshot is refused as
# a qualification mismatch. They freeze no value derived by the engine (a different qualification would be refused the same way);
# the qualification of a packet is frozen where a vector returns it, in ``_execution_evidence``.
ENGINE = "llm-wiki-engine"


def holding_packet(name):
    """A bundle whose run names a packet as its context: the packet is among the run's evidence and its record's artifacts."""
    data = packets.packet(name)

    def files_hook(source_id, files):
        if source_id == CHILD_ID:
            files["evidence/packet.json"] = data

    return full(1, realistic=True, source_files=files_hook, payload=lambda payload: payload["model"].update(context=ref("packet.json", data)),
                record=lambda record: record["artifacts"].append({"path": "packet.json", **bind(data), "role": "context-packet"}))


for slug, name in (("v1", "v1-json-without-knowledge"), ("v2-markdown", "v2-markdown-without-knowledge")):
    bundle = holding_packet(name)
    R("validate_snapshot", f"real-qualifier-{slug}-packet-not-recorded", PACKET, SUPERSEDED_CHECK,
      [bundle, trust_for(bundle)], {"qualify_source": REAL_QUALIFIER}, needs=ENGINE)
accepted("accepted-when-the-qualifier-names-the-revision-itself", bundle_of(1, manifest=lambda m: m.update(qualifications=[{"source_revision": "own", **NEW}] * len(m["sources"]))),
         qualifier=stand_in(returns([{"source_revision": "own", **NEW}]), calls=False))
# ---- what the qualifier may do
NOT_ITERABLE = "builtins.TypeError"
CASES.refusal("validate_snapshot", "qualifier-returns-nothing", args=[bundle_of(1), trust_for(bundle_of(1))], kwargs={"qualify_source": stand_in(returns(None), calls=False)},
              raises=NOT_ITERABLE, message="'NoneType' object is not iterable", guard=QUALIFIER_CALL)
CASES.refusal("validate_snapshot", "qualifier-returns-a-number", args=[bundle_of(1), trust_for(bundle_of(1))], kwargs={"qualify_source": stand_in(returns(5), calls=False)},
              raises=NOT_ITERABLE, message="'int' object is not iterable", guard=QUALIFIER_CALL)
CASES.refusal("validate_snapshot", "qualifier-returns-a-qualification-that-is-not-a-mapping", args=[bundle_of(1), trust_for(bundle_of(1))],
              kwargs={"qualify_source": stand_in(returns([5]), calls=False)}, raises=NOT_ITERABLE,
              message="'int' object is not a mapping", guard=QUALIFICATION_ITEM)
refused("qualifier-refuses-a-source", bundle_of(1), stand_in(raises("stem.SnapshotInvalid", "snapshot_packet_artifact_missing"), calls=False), "snapshot_packet_artifact_missing", QUALIFIER_CALL)
CASES.refusal("validate_snapshot", "qualifier-raises-an-error-of-its-own", args=[bundle_of(1), trust_for(bundle_of(1))],
              kwargs={"qualify_source": stand_in(raises("builtins.KeyError", "descriptor"), calls=False)}, raises="builtins.KeyError", message="'descriptor'", guard=QUALIFIER_CALL)
# ---- recorded and recomputed qualifications
refused("qualifications-recorded-none-recomputed-some", bundle_of(1), NEW_ONLY, PACKET, SUPERSEDED_CHECK)
refused("qualifications-recorded-some-recomputed-none", bundle_of(1, items=[NEW]), NO_QUALIFICATIONS, PACKET, SUPERSEDED_CHECK)
refused("qualification-recorded-for-another-path", bundle_of(1, items=[{**NEW, "path": "other"}]), NEW_ONLY, PACKET, SUPERSEDED_CHECK)
refused("qualifications-recorded-in-another-order", bundle_of(1, items=[NEW], manifest=lambda m: m["qualifications"].reverse()), NEW_ONLY, PACKET, SUPERSEDED_CHECK)
refused("validator-that-recorded-it-is-not-superseded", bundle_of(1, items=[OLD]), NEW_ONLY, PACKET, SUPERSEDED_CHECK)
refused("qualifications-differ-before-the-registration-is-read", bundle_of(1, bundle=registration(payload={"action": "revoke"})), NEW_ONLY, PACKET, SUPERSEDED_CHECK)
# ---- a validator that has been replaced
for version in (1, 2, 3, 4):
    refused(f"validator-superseded-in-version-{version}", bundle_of(version, items=[OLD]), NEW_ONLY, SUPERSEDED, 'require(not superseded, "snapshot_packet_validator_superseded")', superseded_validators=frozenset({"validator-old"}))

# ---- the registration receipt
def registered(slug, reason, guard, **changes):
    refused(slug, bundle_of(1, bundle=registration(**changes)), NO_QUALIFICATIONS, reason, guard)


accepted("registration-names-another-request", bundle_of(1, bundle=registration(payload={"request_id": "another.request:2"})))
accepted("registration-issued-before-the-clock", bundle_of(1, bundle=registration(issued="2026-09-01T00:00:00Z")), now=datetime(2026, 10, 1, tzinfo=UTC))
CASES.refusal("validate_snapshot", "registration-not-an-object", args=[bundle_of(1, bundle=lambda b: b.update(registration=[])), trust_for(bundle_of(1))],
              kwargs={"qualify_source": NO_QUALIFICATIONS}, raises="builtins.AttributeError", message="'list' object has no attribute 'get'", guard='registration.get("payload")')
for slug, edit in (("without-a-payload", lambda b: b.update(registration={"authentication": b["registration"]["authentication"]})),
                   ("payload-not-an-object", lambda b: b["registration"].update(payload=[])),
                   ("payload-without-the-action", lambda b: b["registration"]["payload"].pop("action"))):
    refused(f"registration-{slug}", bundle_of(1, bundle=edit), NO_QUALIFICATIONS, OBJECT, REGISTRATION_PAYLOAD)
for slug, changes in (("schema", {"payload": {"schema_version": "evidence-usage-command/v2"}}), ("state", {"payload": {"state_id": "other"}}),
                      ("workspace", {"payload": {"workspace_binding": D1}}), ("checkpoint", {"payload": {"expected_checkpoint": D1}}),
                      ("action", {"payload": {"action": "revoke"}}), ("snapshot", {"body": {"node_id": D1}}), ("kind", {"body": {"kind": "dataset"}}),
                      ("parents", {"body": {"parents": [D1]}}), ("body-extra-field", {"body": {"x": 1}})):
    registered(f"binding-{slug}-differs", REGISTRATION_BINDING, REGISTRATION_EQUAL, **changes)
registered("binding-request-invalid", IDENTITY, 'name(payload["request_id"])', payload={"request_id": "a b"})
registered("binding-request-not-text", IDENTITY, 'name(payload["request_id"])', payload={"request_id": None})
CASES.refusal("validate_snapshot", "authentication-missing", args=[bundle_of(1, bundle=lambda b: b["registration"].pop("authentication")), trust_for(bundle_of(1))],
              kwargs={"qualify_source": NO_QUALIFICATIONS}, raises=KEY_ERROR, message="'authentication'", guard=("registration[\"authentication\"]", 2))
refused("authentication-issue-invalid", bundle_of(1, bundle=lambda b: b["registration"]["authentication"].update(issued_at="noon")), NO_QUALIFICATIONS, TIMESTAMP, REGISTRATION_ISSUED)
refused("authentication-signature-wrong", bundle_of(1, bundle=lambda b: b["registration"]["authentication"].update(signature="0" * 64)), NO_QUALIFICATIONS, SIGNATURE_MISMATCH, REGISTRATION_AUTH)
refused("registration-changed-after-signing", bundle_of(1, bundle=lambda b: b["registration"]["payload"].update(request_id="changed")), NO_QUALIFICATIONS, SIGNATURE_MISMATCH, REGISTRATION_AUTH)
registered("authentication-for-another-role", SUPPORTED, REGISTRATION_AUTH, role="scrubber")
registered("authentication-unknown-principal", AUTHORIZED, REGISTRATION_AUTH, principal="ghost")
registered("authentication-expired-before-its-own-issue", OUTSIDE, REGISTRATION_AUTH, expires="2026-09-02T00:30:00Z")
registered("authentication-expires-at-its-own-issue", OUTSIDE, REGISTRATION_AUTH, expires="2026-09-02T01:00:00Z")
registered("authentication-outlives-the-policy", OUTSIDE, REGISTRATION_AUTH, expires="2027-01-01T00:00:01Z")
registered("authentication-issued-before-the-policy-starts", OUTSIDE, REGISTRATION_AUTH, issued="2025-12-31T23:59:59Z")
refused("registration-clock-is-the-later-of-the-clock-and-the-issue", bundle_of(1, bundle=registration(expires="2026-10-01T00:00:00Z")), NO_QUALIFICATIONS, OUTSIDE, REGISTRATION_AUTH,
        now=datetime(2026, 10, 1, tzinfo=UTC))
# ---- the instant the authority ends
BOUNDED = dict(bundle=registration(expires="2026-10-15T00:00:00Z"))
accepted("authority-ends-with-the-registration", bundle_of(1, **BOUNDED), now=datetime(2026, 10, 14, 23, 59, 59, 999999, tzinfo=UTC))
refused("authority-ended-with-the-registration", bundle_of(1, **BOUNDED), NO_QUALIFICATIONS, OUTSIDE, REGISTRATION_AUTH, now=datetime(2026, 10, 15, tzinfo=UTC))
refused("authority-ended-after-the-registration", bundle_of(1, **BOUNDED), NO_QUALIFICATIONS, OUTSIDE, REGISTRATION_AUTH, now=datetime(2026, 10, 15, 0, 0, 0, 1, tzinfo=UTC))
BY_RECEIPT = dict(record=EARLY_RECEIPT)
accepted("authority-ends-with-a-receipt", bundle_of(1, **BY_RECEIPT), now=datetime(2026, 9, 30, 23, 59, 59, 999999, tzinfo=UTC))
refused("authority-ended-with-a-receipt", bundle_of(1, **BY_RECEIPT), NO_QUALIFICATIONS, OUTSIDE, 'authenticate(envelope, "evaluator", policy, clock)', now=datetime(2026, 10, 1, tzinfo=UTC))
refused("authority-ended-with-a-grant", bundle_of(1), NO_QUALIFICATIONS, USAGE_VALIDITY, GRANT_VALIDITY, now=datetime(2026, 11, 30, tzinfo=UTC))

# ---- what verify_snapshot reports of a snapshot that passes
OLD_BUNDLE = bundle_of(1, items=[OLD])
reported("succeeds-with-the-real-qualifier", bundle_of(1), qualify_source=REAL_QUALIFIER)
reported("succeeds-with-qualifications-recorded", bundle_of(1, items=[NEW]), qualify_source=CALLS)
reported("superseded-validator-is-named", OLD_BUNDLE, qualify_source=NEW_ONLY, superseded_validators=frozenset({"validator-old"}))
reported("superseded-validator-is-not-named", OLD_BUNDLE, qualify_source=NEW_ONLY)
reported("qualifier-refuses-a-source", bundle_of(1), qualify_source=stand_in(raises("stem.SnapshotInvalid", "snapshot_packet_artifact_missing"), calls=False))
reported("qualifier-raises-a-value-error", bundle_of(1), qualify_source=stand_in(raises("builtins.ValueError", "bad"), calls=False))
reported("qualifier-raises-a-key-error", bundle_of(1), qualify_source=stand_in(raises("builtins.KeyError", "descriptor"), calls=False))
reported("qualifier-returns-nothing-to-iterate", bundle_of(1), qualify_source=stand_in(returns(None), calls=False))
reported("registration-binding-differs", bundle_of(1, bundle=registration(payload={"action": "revoke"})), qualify_source=NO_QUALIFICATIONS)
reported("registration-signature-wrong", bundle_of(1, bundle=lambda b: b["registration"]["authentication"].update(signature="0" * 64)), qualify_source=NO_QUALIFICATIONS)
reported("registration-is-not-an-object", bundle_of(1, bundle=lambda b: b.update(registration=[])), qualify_source=NO_QUALIFICATIONS)
reported("registration-has-no-authentication", bundle_of(1, bundle=lambda b: b["registration"].pop("authentication")), qualify_source=NO_QUALIFICATIONS)

# ----------------------------------------------------------------------------- ledger
CASES.restate("normalized_claims:yaml-mapping-in-sequence-error",
              "the metadata refusal is now raised in two places, so its guard needs an occurrence number; "
              "guards were [[\"raise SnapshotInvalid(\\\"snapshot_normalized_metadata_invalid\\\") from exc\", null]]")

OUT_OF_RANGE = "withdrawn: a time outside the years 1 to 9999 in UTC is now refused as an invalid time, so the frozen OverflowError no longer holds"
for vector_id in (
    "instant:conversion-earliest-moved-back",
    "validate_snapshot:state-observation-moved-out-of-range",
    "verify_snapshot:an-overflow-is-not-reported",
):
    CASES.retire(vector_id, OUT_OF_RANGE)
