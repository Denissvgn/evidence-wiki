"""Current native gates for bounded claim investigation and repair."""

from datetime import datetime, timezone

from ._ordered_clock import ordered
from ._review_dependency_json import detached, digest
from .agent_execution import ExecutionError, _utc
from .errors import EvidenceWikiError
from .execution_disagreement import driver_action, project_claim
from .execution_evidence import JOB_BYTES, RECORD_BYTES, size_of
from .pack_discovery import owner
from .review_context import create_review_context


def claim_sources(prepared, packets, *, complete_material=None):
    snapshot = prepared["snapshot"]
    claims = [snapshot["claim"], *snapshot["premises"]] if complete_material is None else complete_material["claims"]
    identifiers = {item["source_id"] for claim in claims
        for item in claim["evidence"]}
    if snapshot.get("computation") is not None:
        identifiers.update(row["source_id"] for row in snapshot["computation"]["sources"])
    return [item for item in packets if item["source_id"] in identifiers]


def original_text(view, original_id):
    return next(row["original_text"] for row in view["accounting"]["original_outcomes"] if row["original_id"] == original_id)


def review_fits(session, prepared, sources, question, *, findings=None):
    """Whether the attempt of a reviewer of this claim fits into its journal record, measured on the packet itself.

    ``findings`` are the first passes that an investigation repeats, and with them its second copy of the packet. Every
    other role gets the same packet. Assembled review packets and semantic judging check their own limits.
    """
    profile = session.execution.profile
    if getattr(profile, "review_delivery", None) is not None or getattr(profile, "semantic_judging", None) is not None:
        return True
    from .execution_session import _review_basis
    copies = 1 if findings is None else 2
    if copies * sum(size_of(source["content"]) for source in sources) > RECORD_BYTES:
        return False
    inputs = [prepared["snapshot"], prepared["rubric"], question, *sources]
    if copies * sum(map(size_of, inputs)) + size_of(findings) <= RECORD_BYTES // 2:
        return True
    try:
        context = create_review_context(context_id="context-" + "0" * 32, task_role="adjudicator", basis_id=_review_basis(prepared),
            owner_snapshot=prepared["snapshot"], rubric=prepared["rubric"], sources=sources, order_seed=bytes(32))
    except ExecutionError as error:
        # Any other defect of the packet is for the owner that builds it.
        return str(error) != "review_context_bound_invalid"
    packet = context.document()
    return (not packet["manifest"]["truncated"] and copies * (size_of(packet) + size_of(context.binding()))
        + size_of(question) + size_of(findings) + JOB_BYTES <= RECORD_BYTES)


COVERAGE_REASON = "strict_coverage_required"
GROUNDING_REASON = "strict_grounding_failed"
# A worker that marks a claim so says itself that no link and no quote settles it.
UNRESOLVED = frozenset({"contested", "insufficient_evidence"})
# So many characters of failing quotes are repeated to a worker. Its whole attempt is one journal record.
NAMED_QUOTE_CHARACTERS = 16_384
# So many bytes of its refused claims are shown to a worker again.
REFUSED_CLAIM_BYTES = 49_152


def current_gates(session, view, prepared, sources):
    """Consume owner observations; never treat an agent conclusion as a gate."""
    claim = prepared["snapshot"]["claim"]
    row = next(item for item in prepared["result"]["claims"] if item["claim"]["id"] == claim["id"])
    reason = row.get("review", {}).get("reason")
    authentication = "fail" if reason in {"strict_review_authority_changed", "strict_review_authentication_failed",
        "strict_review_not_independent"} else "unknown" if reason in {
        "strict_authenticated_review_unavailable", "strict_review_expired"} else "pass"
    observation = row.get("observation") or {}
    mechanical = ("unknown" if type(observation.get("reasons")) is not list else
        "fail" if observation["reasons"] else "pass")
    from .execution_session import _complete_context_kwargs, _context_material, _review_basis
    context_material = _complete_context_kwargs(session, prepared)
    if context_material:
        from .execution_session import _sources
        packets, _bindings = _sources(session)
        sources = claim_sources(prepared, packets, complete_material=_context_material(context_material))
    context = create_review_context(context_id="continuation-context", task_role="evaluator",
        basis_id=_review_basis(prepared), owner_snapshot=prepared["snapshot"],
        rubric=prepared["rubric"], sources=sources, order_seed=b"current-native-context-check-seed", **context_material)
    context.check_owner(owner_snapshot=prepared["snapshot"], basis_id=_review_basis(prepared))
    context.check(prepared["snapshot"], prepared["rubric"], sources, **context_material)
    profile, policy = session.execution.profile, session.policy.to_dict()
    scopes = profile.role_scopes
    repair = scopes is not None and any(scope.task_role == "repair" for scope in scopes.scopes)
    from .execution_retractions import flagged_evidence, held_premises, unflagged
    inventory = [claim, *prepared["snapshot"]["premises"]]
    flagged = flagged_evidence(session, inventory)
    if claim["id"] in {row["claim_id"] for row in flagged}:
        # A claim on a retracted source fails the gate, and only another source of its own could repair it.
        held = held_premises(session, inventory, {row["claim_id"] for row in flagged})
        mechanical, repair = "fail", repair and claim["id"] not in held and bool(unflagged(session, sources))
    plan = profile.disagreement
    aux = view["qualification"].get("auxiliary_profiles", [])
    adjudicator = plan.adjudicator_config_ref if plan is not None else None
    adjudicator_ready = adjudicator is not None and any(item["profile_ref"] == adjudicator
        and item["qualified"] is True and item["independent"] is True for item in aux)
    accounting = view["execution"]["accounting"]
    return {"authentication": authentication, "accounting": "unknown" if accounting is None or accounting["usage_unknown"]
        else "overrun" if accounting["overrun"] else "known", "mechanical": mechanical,
        "context_complete": context.document()["manifest"]["context_complete"],
        "source_present": bool(sources), "qualified": view["qualification"]["state"] == "qualified",
        "authority_granted": view["authority"]["terminal_grants_available"],
        "budget_available": view["execution"]["steps_used"] < view["execution"]["steps_limit"],
        "model_available": "model" in policy["allowed_effects"] and policy["host_capability_refs"]["model"] is not None,
        "repair_available": repair, "adjudicator_available": adjudicator_ready,
        "acquisition_available": False, "source_gap_ref": None,
        "run_repair_cycles": view["usage"]["repair_cycles"],
        "run_adjudication_cycles": view["usage"]["adjudication_cycles"],
        "run_acquisition_attempts": view["usage"]["acquisition_attempts"]}


def claim_action(session, view, claim_id, original_id, packets):
    prepared = owner("strict_evidence").prepare_review(session.root, claim_id)
    from .execution_session import _complete_context_kwargs, _context_material
    sources = claim_sources(prepared, packets,
        complete_material=_context_material(_complete_context_kwargs(session, prepared)))
    question = original_text(view, original_id)
    if not review_fits(session, prepared, sources, question):
        raise ExecutionError("disagreement_material_unreviewable")
    projection = project_claim(session, claim_id=claim_id, prepared=prepared, sources=sources)
    gates = current_gates(session, view, prepared, sources)
    gates = authenticated_gates(session, projection, gates, prepared=prepared)
    gates["adjudicator_available"] = gates["adjudicator_available"] and review_fits(session, prepared, sources, question,
        findings=projection["first_pass_findings"])
    action = driver_action(session, projection, gates=gates,
        original_id=original_id)
    if action["operation"] == "adjudicate":
        action["config_ref"] = session.execution.profile.disagreement.adjudicator_config_ref
    return action


def authenticated_gates(session, projection, gates, *, prepared):
    """Reverify each retained first pass against current native trust."""
    from .execution_session import _verify_review_controller
    gates = detached(gates)
    max_age = prepared["snapshot"]["policy"].get("max_review_age_seconds")
    now = ordered(datetime.now(timezone.utc))
    references = {row["review_ref"] for row in projection["reviews"]}
    records = session.execution.records(session)
    attempts = {item["data"]["attempt"]["attempt_id"]: item["data"]["attempt"] for item in records
        if item["kind"] == "execution_attempt"}
    for item in records:
        if item["kind"] == "execution_application" and item["data"].get("operation") == "evaluate":
            data = item["data"]
            if digest(data["envelope"]["payload"]["body"]["review"]) in references:
                try:
                    _verify_review_controller(session, session.execution.attempt(attempts[data["attempt_id"]]), data["envelope"])
                    review = data["envelope"]["payload"]["body"]["review"]
                    reviewed = _utc(review["reviewed_at"])
                    issued = _utc(data["envelope"]["authentication"]["issued_at"])
                    if reviewed > now or reviewed > issued:
                        gates["authentication"] = "fail"
                    elif (type(max_age) is not int or max_age < 1 or (now - reviewed).total_seconds() > max_age
                            ) and gates["authentication"] != "fail":
                        gates["authentication"] = "unknown"
                except (ValueError, EvidenceWikiError, KeyError, TypeError):
                    gates["authentication"] = "fail"
    return gates


def coverage_state(session, question_slug):
    """The current coverage of one question, evaluated as strict evidence evaluates it."""
    return owner("coverage_manifest").coverage_summary_for_question(session.root,
        owner("_strict_evidence").configuration(session.root), question_slug, {"coverage_required": True})


def worker_can_fix(coverage, claim):
    """Whether other links or another quote are likely to make coverage accept this claim.

    A worker can only add links. That helps neither a claim it marked unresolved itself, nor an
    unusable manifest, nor a facet that waits for a request. Most policies that a source fails
    keep failing with it.
    """
    failed = [facet for facet in coverage["coverage_facets"] if facet["required"] and facet["facet_verdict"] != "pass"]
    blocks = owner("coverage_manifest").policy_results_block_required_facet
    return (claim["qualification"] not in UNRESOLVED and bool(coverage["coverage_facets"])
        and not any(facet["blocking_request_ids"] or blocks(facet["policy_results"]) for facet in failed))


def coverage_defect(coverage, claims, source_ids):
    """Which of the sources a worker was given coverage accepts for these claims.

    Sources that the worker was not given are left out: they stay with their owner.
    """
    given = set(source_ids)
    accepted = owner("coverage_manifest").accepted_source_ids(coverage["coverage_facets"])
    return {"code": COVERAGE_REASON, "claim_ids": [claim["id"] for claim in claims],
        "accepted_source_ids": sorted(given & accepted), "unaccepted_source_ids": sorted(given - accepted)}


def grounding_defect(session, claims, source_ids):
    """Which quotes and anchors of these claims the quote check refuses, and how.

    Evidence of a source that the worker was not given is left out: it stays with its owner.
    """
    strict, verifier = owner("_strict_evidence"), owner("verify_quotes")
    config, cache = strict.configuration(session.root), verifier.EvidenceCache()
    given, room, failed = set(source_ids), NAMED_QUOTE_CHARACTERS, []
    for claim in claims:
        for index, evidence in enumerate(claim["evidence"]):
            if evidence["source_id"] not in given:
                continue
            try:
                entries = verifier.grounding_entries(
                    {"grounding": [strict.grounding_entry(claim, evidence)]}, claim["question_slug"])
                check = verifier.verify_entry(session.root, config, entries[0], cache)
            except (ValueError, OSError, verifier.VerifyQuotesError):
                check = {"result": "grounding_invalid"}
            if check["result"] == verifier.RESULT_VERIFIED:
                continue
            row = {"claim_id": claim["id"], "evidence_index": index, "source_id": evidence["source_id"],
                "result": check["result"], **({"cut": check["cut"]} if "cut" in check else {})}
            quote = evidence["quote"]
            if quote is not None and len(quote) <= room:
                row["quote"], room = quote, room - len(quote)
            failed.append(row)
    return {"code": GROUNDING_REASON, "claim_ids": list(dict.fromkeys(row["claim_id"] for row in failed)),
        "failed_evidence": failed}


def refused_draft(session, records, view, attempt_id, packets):
    """The claims of a refused draft that a worker may see again, and which of their quotes were refused.

    These are the claims of the draft's original. One goes back only if every source that it and its premises name is
    among ``packets``, those permitted for the attempt. None goes back, and no quote of the draft, once a source that
    the refused attempt read is not among them: a quote that is not found may be a sentence of any of those.
    """
    application = next(row["data"] for row in records if row["kind"] == "execution_application"
        and row["data"]["attempt_id"] == attempt_id)
    original = next(row for row in view["accounting"]["original_outcomes"] if row["original_id"] == application["original_id"])
    slugs = {question["slug"] for question in original["questions"]}
    given = [packet["source_id"] for packet in packets]
    permitted, claims = set(), []
    # A claims document names each premise before the claim that rests on it.
    for claim in application["proposal"]["inventory"]["claims"]:
        if {item["source_id"] for item in claim["evidence"]} <= set(given) and set(claim["premises"]) <= permitted:
            permitted.add(claim["id"])
            if claim["question_slug"] in slugs:
                claims.append(claim)
    strict = owner("_strict_evidence")
    config = strict.configuration(session.root)
    held = owner("_draft_admission").held_claims(
        owner("_evidence_revision").capture_workspace(session.root), strict.resolve_policy(session.root, config))
    # Admission judged what the claims file did not hold already.
    defect = grounding_defect(session, [claim for claim in claims if claim not in held], given)
    if source_withdrawn(_attempt_input(records, attempt_id), packets):
        return [], without_quotes(defect)
    return claims, defect


def _attempt_data(records, attempt_id):
    return next(row["data"] for row in records
        if row["kind"] == "execution_attempt" and row["data"]["attempt"]["attempt_id"] == attempt_id)


def _attempt_input(records, attempt_id):
    return _attempt_data(records, attempt_id)["attempt"]["input"]


def source_withdrawn(attempt_input, packets):
    """Whether an attempt read a source that is not among these packets, or not as it was then."""
    kept = {(packet["source_id"], packet["record_sha256"]) for packet in packets}
    return any((source["source_id"], source["record_sha256"]) not in kept for source in attempt_input["sources"])


def without_quotes(defect):
    """A defect that only says which pieces of evidence did not verify, and how."""
    if "failed_evidence" not in defect:
        return defect
    return {**defect, "failed_evidence": [{key: row[key] for key in ("claim_id", "evidence_index", "source_id", "result")}
        for row in defect["failed_evidence"]]}


def earlier_defects(records, attempt_id, packets):
    """What a refused attempt was asked to repair. Its redraft is asked for the same again, as far as it may be."""
    attempt_input = _attempt_input(records, attempt_id)
    defects = attempt_input["defects"]
    if "refused_attempt_id" in _attempt_data(records, attempt_id):
        # The last defect of a redraft names the refused quotes of the draft before it.
        defects = defects[:-1]
    if source_withdrawn(attempt_input, packets):
        defects = [without_quotes(defect) for defect in defects]
    given = {packet["source_id"] for packet in packets}
    listed = ("accepted_source_ids", "unaccepted_source_ids")
    return [{**defect, **{key: [name for name in defect[key] if name in given] for key in listed if key in defect}}
        for defect in defects]


def add_refusal(evidence, records, attempt_id, defect):
    """To the evidence of a targeted repair, the refused quotes, and the readability findings it was asked to repair."""
    evidence["refused_draft"] = defect
    asked = _attempt_input(records, attempt_id)["repair_scope"]["defect_evidence"]
    if "presentation_findings" in asked:
        evidence["presentation_findings"] = asked["presentation_findings"]


def claims_shown_again(claims, defect):
    """All the claims where they fit, else those that the defect names, else none."""
    named = [claim for claim in claims if claim["id"] in defect["claim_ids"]]
    return next(chosen for chosen in (claims, named, []) if size_of(chosen) <= REFUSED_CLAIM_BYTES)


def repair_points(action, claims, records):
    """The quotes and the words that a repair is about, for ``proposal_sources`` to find in the sources.

    The words are those of the reviews and investigations that found the defect, of the claim, and of the facets that
    coverage misses. They only decide which exact passages of permitted sources a worker sees. The worker does not see
    them, as they may stem from sources it may no longer read.
    """
    defects = action.get("defects") or []
    targets = {action.get("target_claim_id"), action.get("claim_id"),
        *(value for defect in defects for value in [defect.get("claim_id"), *defect.get("claim_ids", [])])} - {None}
    attempts, reviews = ({defect[key] for defect in defects if key in defect} for key in ("attempt_id", "review_ref"))
    outputs = {item["data"]["attempt_id"]: item["data"]["observation"]["output"] for item in records
        if item["kind"] == "execution_observation"}
    quotes, words = [], []
    for claim in claims:
        if claim["id"] in targets:
            for item in claim["evidence"]:
                quoted = item["quote"] or (item["anchor"] or {}).get("expected", "")
                quotes.append((item["source_id"], quoted, item["location_hint"]))
    for item in records:
        data = item["data"]
        if item["kind"] != "execution_application" or data.get("claim_id") not in targets:
            continue
        if data["operation"] == "adjudicate":
            words.append(data["findings"]["rationale"])
        elif data["operation"] == "evaluate":
            review = data["envelope"]["payload"]["body"]["review"]
            if (data["attempt_id"] in attempts or digest(review) in reviews) and set(review["verdicts"].values()) != {"pass"}:
                output = outputs.get(data["attempt_id"])
                objections = output.get("objections", []) if type(output) is dict else []
                words.extend(objection["rationale"] for objection in objections)
                words.append(review["rationale"])
    words.extend(claim["text"] for claim in claims if claim["id"] in targets)
    words.extend(" ".join(defect["failed_facets"]) for defect in defects if defect.get("failed_facets"))
    return {"quotes": list(dict.fromkeys(quotes)), "words": list(dict.fromkeys(words))}


def repair_evidence(session, claim_id, prepared, sources):
    """Expose retained cited defects as evidence, without granting an effect."""
    projection = project_claim(session, claim_id=claim_id, prepared=prepared, sources=sources)
    records = session.execution.records(session)
    attempts = {item["data"]["attempt"]["attempt_id"]: item["data"] for item in records
        if item["kind"] == "execution_attempt"}
    applied = {item["data"]["attempt_id"] for item in records if item["kind"] == "execution_applied"
        and item["data"].get("operation") == "adjudicate"}
    investigations = [detached(item["data"]["findings"]) for item in records
        if item["kind"] == "execution_application" and item["data"].get("operation") == "adjudicate"
        and item["data"].get("claim_id") == claim_id and item["data"]["attempt_id"] in applied
        and attempts[item["data"]["attempt_id"]].get("disagreement", {}).get("material_basis_id") == projection["basis_id"]]
    # Historical model prose can contain material absent from the current source
    # closure. Supply typed criteria and current owner failures, not prior quotes,
    # rationales, source references or hashes of unverified historical prose.
    native_failures = next(item["observation"]["reasons"] for item in prepared["result"]["claims"]
        if item["claim"]["id"] == claim_id)
    claim = prepared["snapshot"]["claim"]
    source_ids = [source["source_id"] for source in sources]
    coverage = {} if COVERAGE_REASON not in native_failures else {"coverage": coverage_defect(
        coverage_state(session, claim["question_slug"]), [claim], source_ids)}
    grounding = {} if GROUNDING_REASON not in native_failures else {
        "grounding": grounding_defect(session, [claim], source_ids)}
    from .execution_retractions import flagged_evidence, retraction_defect
    flagged = flagged_evidence(session, [claim], inventory=[claim, *prepared["snapshot"]["premises"]])
    retraction = {} if not flagged else {"retraction": retraction_defect(flagged)}
    return {"first_pass_criteria": [{"verdicts": detached(row["verdicts"])} for row in projection["reviews"]],
        "historical_prose": "withheld_current_closure_not_established",
        "investigation_count": len(investigations),
        "native_failures": native_failures, **coverage, **grounding, **retraction,
        "authorized": False, "evidence_accepted": False}
