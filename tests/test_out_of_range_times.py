"""A time that UTC moves outside the years 1 to 9999 is read like any other invalid time."""

import contextlib
import io
import json
from datetime import datetime
from pathlib import Path

import pytest
import yaml

from tests._computation_fixture import definition
from tests._script_loader import load_module

SCRIPTS = Path(__file__).resolve().parents[1] / "workspace-template" / "scripts"
OUT_OF_RANGE = ("0001-01-01T00:00:00+01:00", "9999-12-31T23:59:59-01:00")
IN_RANGE = ("0001-01-01T00:00:00Z", "0001-01-01T00:00:00-01:00", "9999-12-31T23:59:59Z", "9999-12-31T23:59:59+01:00")
NOT_A_TIME = "not-a-time"
TEXT_READERS = (
    ("_evidence_policies", "date_from_value"),
    ("_policy_primitives", "datetime_from_value"),
    ("_provider_accounting", "parse_timestamp"),
    ("fetch_sources", "parse_utc_timestamp"),
    ("lint", "parse_claim_timestamp"),
    ("orchestration_controller", "parse_timestamp"),
    ("question_claim", "parse_timestamp"),
    ("question_status", "review_age_hours"),
    ("run_controller", "parse_timestamp"),
    ("run_report", "parse_window_start"),
    ("source_inventory", "provenance_timestamp_text"),
    ("source_requests", "parse_timestamp_utc"),
    ("workspace_gc", "parse_timestamp"),
    ("workspace_status", "parse_claim_timestamp"),
    ("workspace_status", "parse_timestamp"),
)
# These also take the datetime that YAML makes of an unquoted time.
DATETIME_READERS = (
    ("_evidence_policies", "date_from_value"),
    ("_policy_primitives", "datetime_from_value"),
    ("lint", "parse_claim_timestamp"),
    ("question_claim", "parse_timestamp"),
    ("run_controller", "parse_timestamp"),
    ("run_report", "parse_window_start"),
    ("source_inventory", "provenance_timestamp_text"),
    ("workspace_status", "parse_claim_timestamp"),
    ("workspace_status", "parse_timestamp"),
)


def script(stem):
    return load_module("out_of_range_" + stem, SCRIPTS / (stem + ".py"))


@pytest.mark.parametrize("stem,reader", TEXT_READERS)
def test_text_is_read_like_any_other_invalid_time(stem, reader):
    read = getattr(script(stem), reader)
    assert read(NOT_A_TIME) is None
    for value in OUT_OF_RANGE:
        assert read(value) is None, value
    for value in IN_RANGE:
        assert read(value) is not None, value


@pytest.mark.parametrize("stem,reader", DATETIME_READERS)
def test_a_datetime_from_yaml_is_read_like_any_other_invalid_time(stem, reader):
    read = getattr(script(stem), reader)
    for value in OUT_OF_RANGE:
        parsed = yaml.safe_load(value)
        assert isinstance(parsed, datetime) and parsed.tzinfo is not None
        assert read(parsed) is None, value
    for value in IN_RANGE:
        assert read(yaml.safe_load(value)) is not None, value


@pytest.fixture(scope="module")
def workspace(tmp_path_factory):
    target = tmp_path_factory.mktemp("out-of-range") / "workspace"
    with contextlib.redirect_stdout(io.StringIO()):
        code = script("init_research_workspace").main(
            ["--target", str(target), "--project-name", "times", "--project-description", "Times out of range."])
    assert not code
    code, _, error = run("run_controller", target, "start", "--run-id", "run-1", "--agent-id", "agent-a")
    assert code == 0, error
    return target


def run(stem, root, *arguments):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = script(stem).main(["--project-root", str(root), *arguments])
    return int(code or 0), out.getvalue(), err.getvalue()


def question(root, **fields):
    page = {"type": "question", "title": "Q", "status": "in_progress", "priority": "medium", "question": "Q?",
            "claimed_by": "agent-a", "created": "2026-01-01", "updated": "2026-01-01", "source_ids": [], **fields}
    (root / "wiki/questions/q.md").write_text("---\n" + yaml.safe_dump(page, sort_keys=False) + "---\n\n# Q\n", encoding="utf-8")


@pytest.mark.parametrize("value", [*OUT_OF_RANGE, NOT_A_TIME])
def test_a_claim_of_unknown_age_is_stale_but_cannot_be_stolen(workspace, value):
    question(workspace, claimed_at=value)
    before = (workspace / "wiki/questions/q.md").read_bytes()
    code, _, error = run("question_claim", workspace, "claim", "--slug", "q", "--agent-id", "agent-b",
                         "--steal", "--if-older-than", "1")
    assert code == 3 and "CLAIM_NOT_STALE" in error and "Claim age is unknown" in error
    assert (workspace / "wiki/questions/q.md").read_bytes() == before
    code, out, error = run("workspace_status", workspace, "--format", "json")
    assert code == 0, error
    assert json.loads(out)["questions"]["stale_claim_slugs"] == ["q"]
    config = yaml.safe_load((workspace / "research.yml").read_text(encoding="utf-8"))
    report = json.dumps(script("lint").run_checks(workspace, config))
    assert '"question_claim_missing"' in report and '"unparseable"' in report


@pytest.mark.parametrize("value", [*OUT_OF_RANGE, NOT_A_TIME])
def test_a_run_of_unknown_age_is_neither_adopted_nor_archived(workspace, value):
    path = workspace / "runs/run-1/run-state.json"
    original = path.read_text(encoding="utf-8")
    journal = script("run_controller").events_path(workspace, "run-1")
    recorded = journal.read_text(encoding="utf-8")
    try:
        state = json.loads(original)
        rows = [{**json.loads(line), "occurred_at": value} for line in recorded.splitlines()]
        journal.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        assert script("run_controller").run_liveness_at(
            workspace, {**state, "updated_at": value, "last_heartbeat_at": value}) is None
        path.write_text(json.dumps({**state, "updated_at": value, "last_heartbeat_at": value}), encoding="utf-8")
        code, _, error = run("run_controller", workspace, "adopt", "--run-id", "run-1", "--agent-id", "agent-b",
                             "--if-stale-hours", "1")
        assert code == 2 and "RUN_NOT_STALE" in error
        path.write_text(json.dumps({**state, "updated_at": value, "state": {**state["state"], "current": "failed"}}), encoding="utf-8")
        code, out, error = run("workspace_gc", workspace, "--format", "json")
        assert code == 0 and json.loads(out)["counts"]["eligible"] == 0, error
        path.write_text(json.dumps({**state, "started_at": value}), encoding="utf-8")
        fetch = script("fetch_sources")
        with pytest.raises(fetch.FetchSourcesError) as refused:
            fetch.resolve_acquisition_run(workspace, "run-1")
        assert refused.value.error_code == "ACQUISITION_RUN_STATE_INVALID"
    finally:
        path.write_text(original, encoding="utf-8")
        journal.write_text(recorded, encoding="utf-8")


@pytest.mark.parametrize("value", [*OUT_OF_RANGE, NOT_A_TIME])
@pytest.mark.parametrize("quote", ["", '"'])
def test_inventory_warns_and_leaves_out_the_retrieval_time(workspace, value, quote):
    raw = workspace / "raw/papers"
    raw.mkdir(parents=True, exist_ok=True)
    (raw / "a.md").write_text("# A\n\nText.\n", encoding="utf-8")
    (raw / "a.md.provenance.yml").write_text(
        f"origin_url: https://example.com/a\nretrieved_at: {quote}{value}{quote}\ndelivery_failure_code: robots_or_terms_blocked\n", encoding="utf-8")
    code, out, error = run("source_inventory", workspace, "--dry-run")
    assert code == 0 and "retrieved_at must be an ISO 8601 timestamp" in error
    (row,) = [json.loads(line) for line in out.splitlines() if '"raw/papers/a.md"' in line]
    assert "retrieved_at" not in row["provenance"]
    assert row["evidence_usable"] is False


@pytest.mark.parametrize("value", OUT_OF_RANGE)
def test_reports_show_a_stated_time_as_written(workspace, value):
    report = script("run_report")
    assert report.frontmatter_timestamp_text(yaml.safe_load(value)) == value == report.frontmatter_timestamp_text(value)
    requests = workspace / "requests.jsonl"
    requests.write_text(json.dumps({"request_id": "req-1", "created_at": value}) + "\n", encoding="utf-8")
    assert script("source_requests").load_requests(requests)[0]["created_at"] == value


@pytest.mark.parametrize("value", [*OUT_OF_RANGE, NOT_A_TIME])
def test_a_validity_period_keeps_its_unreadable_end_as_a_refusal(value):
    start, end, reason = script("_evidence_policies").parse_validity_period("2026-01-01/" + value)
    assert start is None and end is None
    assert reason == f"validity_period end {value!r} is not an ISO date"


@pytest.mark.parametrize("value", [*OUT_OF_RANGE, NOT_A_TIME])
@pytest.mark.parametrize("trigger", [
    {"type": "fixed_date", "at": None},
    {"type": "elapsed_units", "anchor": None, "amount": 1, "unit": "days", "calendar_policy": "clamp"},
])
def test_packs_and_configurations_refuse_a_schedule_time(value, trigger):
    data = definition()
    data["cadence"]["check"] = {"description": "Scheduled status", "lead_alerts": [], "action": {"kind": "status_flag", "target": "ready"},
                                "trigger": {key: value if item is None else item for key, item in trigger.items()}}
    lifecycle = script("_domain_pack_lifecycle")
    document = {"computation": data}
    for text in (None, yaml.safe_dump(document)):
        with pytest.raises(lifecycle.LifecycleFailure) as refused:
            lifecycle._validate_computation(document, text)
        assert refused.value.error_code == "DOMAIN_PACK_INVALID"
    with pytest.raises(SystemExit, match="Invalid computation declaration: computation_clock_invalid"):
        script("init_research_workspace").validate_config_paths(document)
