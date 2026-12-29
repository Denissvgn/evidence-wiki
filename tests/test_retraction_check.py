"""Retraction notices of cited sources. No test sends anything: Crossref's answers are recorded ones."""

import contextlib
import io
import json
from datetime import datetime, timedelta, timezone
from email.message import Message
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest
import yaml

from tests._publication_fixture import write_ship_ready_vendor_fixture
from tests._script_loader import load_module
from tests.test_review_dependencies import workspace_projection as workspace_projection
from tests.test_strict_evidence import QUESTION, review, save_claims
from tests.test_strict_evidence import host as host

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "workspace-template" / "scripts"
ANSWERS = REPO_ROOT / "tests" / "fixtures" / "retractions" / "crossref-works.jsonl"
CHECK = load_module("retraction_check_command", SCRIPTS / "check_retractions.py")
RETRACTIONS = CHECK.retractions
READINESS = load_module("retraction_check_readiness", SCRIPTS / "publication_readiness.py")
RESOLVE = load_module("retraction_check_resolve", SCRIPTS / "question_resolve.py")
LINT = load_module("retraction_check_lint", SCRIPTS / "lint.py")
INIT = load_module("retraction_check_init", SCRIPTS / "init_research_workspace.py")

SOURCE = "web:vendor-official-product-spec"
SLUG = "vendor-product-spec"
ON = {"enabled": True, "allow_network": True}
RETRACTED = (
    "10.1016/s0140-6736(20)31180-6", "10.1016/s0140-6736(97)11096-0", "10.1038/nature00870",
    "10.1038/nature04533", "10.1038/nature12968", "10.1038/nature12969", "10.1038/nature26142",
    "10.1038/s41586-020-2801-z", "10.1038/s41586-023-05742-0", "10.1056/nejmoa1200303", "10.1056/nejmoa2007621",
    "10.1126/science.1094515", "10.1126/science.1112286", "10.1126/science.1197258", "10.1126/science.1201068",
    "10.1126/science.1256151",
)
SOUND = (
    "10.1016/j.cell.2006.07.024", "10.1016/s0140-6736(20)32661-1", "10.1038/171737a0", "10.1038/nature11247",
    "10.1038/nature14539", "10.1038/nature16961", "10.1038/s41586-020-2649-2", "10.1038/s41586-021-03819-2",
    "10.1056/nejmoa2034577", "10.1056/nejmoa2035389", "10.1103/physrevlett.116.061102",
    "10.1126/science.1225829", "10.1126/science.1231143", "10.1371/journal.pmed.0020124",
)
WITHDRAWN_DOI = "10.1038/nature12968"


def recorded() -> dict[str, bytes]:
    return {
        json.loads(line)["message"]["DOI"]: line.encode()
        for line in ANSWERS.read_text(encoding="utf-8").splitlines()
    }


def answer(doi: str, *notices: tuple[str, str]) -> bytes:
    updated = [
        {"DOI": f"{doi}.notice{index}", "type": kind, "source": "publisher",
         "updated": {"date-parts": [[int(part) for part in day.split("-")]]}}
        for index, (kind, day) in enumerate(notices)
    ]
    return json.dumps({"message": {"DOI": doi, "updated-by": updated}}).encode()


class Response(io.BytesIO):
    def __init__(self, url: str, payload: bytes) -> None:
        super().__init__(payload)
        self.url, self.status = url, 200
        self.headers = Message()
        self.headers["Content-Type"] = "application/json;charset=utf-8"

    def geturl(self) -> str:
        return self.url


@pytest.fixture
def network(monkeypatch):
    """Stand in for Crossref behind the real transport: its URL, host and size checks stay in force."""
    sent: list = []
    answers: dict = recorded()
    download = CHECK.transport.bounded_download

    def open_url(request, timeout):
        sent.append(request)
        doi = request.full_url.split("/works/", 1)[1].replace("%2F", "/").replace("%28", "(").replace("%29", ")")
        found = answers.get(doi)
        if isinstance(found, Exception):
            raise found
        if found is None:
            raise HTTPError(request.full_url, 404, "Not Found", Message(), None)
        return Response(request.full_url, found)

    monkeypatch.setattr(
        CHECK.transport, "bounded_download",
        lambda url, **options: download(url, opener=open_url, resolve_hostnames=False, **options),
    )
    monkeypatch.setattr(CHECK.time, "sleep", lambda seconds: None)
    return sent, answers


class Workspace:
    def __init__(self, root: Path) -> None:
        self.root = root

    def configure(self, section) -> None:
        path = self.root / "research.yml"
        config = yaml.safe_load(path.read_text(encoding="utf-8"))
        if section is None:
            config["integrations"].pop("retractions", None)
        else:
            config["integrations"]["retractions"] = section
        path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")

    def doi(self, value: str | int | None) -> None:
        path = self.root / "sources" / "manifest.jsonl"
        record = json.loads(path.read_text(encoding="utf-8"))
        record.pop("doi", None)
        if value:
            record["doi"] = value
        path.write_text(json.dumps(record, sort_keys=True) + "\n", encoding="utf-8")

    def check(self, *extra: str) -> tuple[int, dict]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = CHECK.main(["--project-root", str(self.root), *extra])
        return code, json.loads(out.getvalue() or err.getvalue())

    def readiness(self) -> tuple[int, dict]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = READINESS.main(["--project-root", str(self.root)])
        return code, json.loads(out.getvalue())

    def findings(self) -> list[dict]:
        config = yaml.safe_load((self.root / "research.yml").read_text(encoding="utf-8"))
        return [
            item for item in LINT.run_checks(self.root, config)["issues"]
            if item["category"].startswith(("source_retract", "retraction_"))
        ]

    def notices(self) -> list[str]:
        """The ids a person reads off the report before accepting."""
        return [row["notices_id"] for row in self.check()[1]["results"] if "notices_id" in row]

    def review(
        self, reviewer: str = "auditor", verdict: str = "accepted", notices: list[str] | None = None
    ) -> tuple[int, dict]:
        out, err = io.StringIO(), io.StringIO()
        ids = [part for value in (self.notices() if notices is None else notices) for part in ("--notices", value)]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = RESOLVE.main([
                    "--project-root", str(self.root), "review", "--slug", SLUG, "--policy", "retracted_source",
                    "--verdict", verdict, "--reviewed-by", reviewer, "--format", "json", *ids,
                ])
            except SystemExit as exc:
                code = exc.code
        return code, json.loads(out.getvalue() or err.getvalue())

    def page(self) -> str:
        return (self.root / "wiki" / "questions" / f"{SLUG}.md").read_text(encoding="utf-8")

    def store(self) -> Path:
        return self.root / "sources" / "retractions.jsonl"


@pytest.fixture
def workspace(tmp_path):
    target = tmp_path / "workspace"
    profile = yaml.safe_load((REPO_ROOT / "tests/fixtures/workspace-init-profile.yml").read_text(encoding="utf-8"))
    profile["workspace_init"]["target_path"] = str(target)
    profile["workspace_init"]["questions"] = [{"id": SLUG, "question": "What is the spec?", "priority": "high"}]
    (tmp_path / "profile.yml").write_text(yaml.safe_dump(profile, sort_keys=False), encoding="utf-8")
    with contextlib.redirect_stdout(io.StringIO()):
        INIT.main(["--profile", str(tmp_path / "profile.yml")])
    write_ship_ready_vendor_fixture(target)
    made = Workspace(target)
    made.configure(ON)
    made.doi(WITHDRAWN_DOI)
    return made


@pytest.mark.parametrize("doi", RETRACTED)
def test_a_known_retraction_is_flagged(doi):
    status, notices, reason = RETRACTIONS.read_answer(recorded()[doi], doi)
    assert (status, reason) == ("retracted", None)
    assert any(notice["type"] == "retraction" and notice["date"] and notice["doi"] for notice in notices)


@pytest.mark.parametrize("doi", SOUND)
def test_a_work_without_such_a_notice_is_not_flagged(doi):
    status, _notices, reason = RETRACTIONS.read_answer(recorded()[doi], doi)
    assert (status, reason) == ("none_recorded", None)


@pytest.mark.parametrize(
    ("notices", "status"),
    [
        ((("correction", "2020-01-01"), ("erratum", "2020-01-02"), ("new_version", "2020-01-03")), "none_recorded"),
        ((("withdrawal", "2020-01-01"),), "retracted"),
        ((("removal", "2020-01-01"),), "retracted"),
        ((("expression_of_concern", "2020-01-01"),), "concern"),
        ((("expression-of-concern", "2020-01-01"),), "concern"),
        ((("partial_retraction", "2020-01-01"),), "concern"),
        ((("retraction", "2020-01-01"), ("reinstatement", "2021-01-01")), "concern"),
        ((("reinstatement", "2019-01-01"), ("retraction", "2020-01-01")), "retracted"),
    ],
)
def test_what_the_notices_make_of_a_work(notices, status):
    assert RETRACTIONS.read_answer(answer("10.1/x", *notices), "10.1/x")[0] == status


@pytest.mark.parametrize(
    "payload",
    [
        b"", b"<html>", b"\xff", b"[]", b"null", b'{"message": []}', b'{"message": {}}',
        pytest.param(b"[" * 100_000, id="nested-too-deep"),
        b'{"message": {"DOI": 7}}', b'{"message": {"DOI": "10.1/other"}}',
        b'{"message": {"DOI": "10.1/x", "updated-by": {}}}',
        b'{"message": {"DOI": "10.1/x", "updated-by": ["retraction"]}}',
        b'{"message": {"DOI": "10.1/x", "updated-by": [{"type": "' + b"r" * 41 + b'"}]}}',
    ],
)
def test_an_answer_that_is_not_as_expected_is_unknown(payload):
    assert RETRACTIONS.read_answer(payload, "10.1/x") == ("unknown", [], "answer_invalid")


def test_an_odd_entry_does_not_hide_a_retraction_beside_it():
    payload = json.loads(answer("10.1/x", ("retraction", "2020-01-01")))
    payload["message"]["updated-by"] = [None, *payload["message"]["updated-by"], {"type": 3}] * 60
    status, notices, reason = RETRACTIONS.read_answer(json.dumps(payload).encode(), "10.1/x")
    assert (status, reason) == ("retracted", None)
    assert len(notices) == 1


def test_nothing_is_sent_while_the_switch_is_off(workspace, network):
    sent, _answers = network
    for section in (None, {}, {"enabled": True}, {"allow_network": True}):
        workspace.configure(section)
        path = workspace.root / "research.yml"
        config = yaml.safe_load(path.read_text(encoding="utf-8"))
        # No other network switch stands in for this one.
        config["integrations"]["discovery"] = {"enabled": True, "providers": ["openalex"], "allow_network": True}
        config["integrations"]["acquisition"].update(enabled=True, providers=["openalex"])
        path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")

        code, document = workspace.check("--live")

        assert (code, document["error_code"]) == (2, "RETRACTION_LOOKUP_DISABLED")
    assert workspace.check()[1]["network_io_executed"] is False
    assert sent == []
    assert not workspace.store().exists()


def test_a_look_up_sends_the_doi_and_nothing_else(workspace, network):
    sent, _answers = network

    code, document = workspace.check("--live")

    assert (code, document["network_io_executed"]) == (1, True)
    assert [request.full_url for request in sent] == ["https://api.crossref.org/works/10.1038%2Fnature12968"]
    assert sent[0].header_items() == [("User-agent", "evidence-wiki")]
    assert sent[0].data is None
    row = document["results"][0]
    assert (row["source_id"], row["status"]) == (SOURCE, "retracted")
    stored = json.loads(workspace.store().read_text(encoding="utf-8"))
    assert set(stored) == {"source_id", "doi", "status", "checked_at", "notices", "reason"}
    code, again = workspace.check()
    assert code == 1
    assert again == {**document, "mode": "stored", "network_io_executed": False, "generated_at": again["generated_at"]}


def test_requests_are_a_second_apart(workspace, network, monkeypatch):
    waits: list[float] = []
    monkeypatch.setattr(CHECK.time, "sleep", waits.append)
    monkeypatch.setattr(CHECK.time, "monotonic", lambda: 100.0)
    path = workspace.root / "sources" / "manifest.jsonl"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"id": "paper:other", "kind": "paper", "doi": "10.1038/nature14539"}) + "\n")

    workspace.check("--live")

    assert waits == [CHECK.SECONDS_BETWEEN_REQUESTS] == [1.0]


@pytest.mark.parametrize(
    ("failure", "reason"),
    [(None, "not_found"), (URLError("unreachable"), "network"), (b"not json", "answer_invalid")],
)
def test_a_failed_look_up_is_unknown_and_changes_no_verdict(workspace, network, failure, reason):
    _sent, answers = network
    answers[WITHDRAWN_DOI] = failure

    code, document = workspace.check("--live")

    assert code == 0
    assert (document["results"][0]["status"], document["results"][0]["reason"]) == ("unknown", reason)
    assert [(item["severity"], item["category"]) for item in workspace.findings()] == [
        ("LOW", "source_retraction_unknown")
    ]
    code, report = workspace.readiness()
    assert (code, report["verdict"]) == (0, "ship")
    assert report["retraction_checks"]["counts"]["unknown"] == 1
    assert report["retraction_checks"]["unknown"] == [{"source_id": SOURCE, "reason": reason}]
    assert "does not show that the source is sound" in report["retraction_checks"]["note"]


def test_a_failed_look_up_does_not_lift_a_retraction(workspace, network):
    _sent, answers = network
    workspace.check("--live")
    stored = workspace.store().read_bytes()
    answers[WITHDRAWN_DOI] = URLError("unreachable")

    code, document = workspace.check("--live")

    assert (code, document["results"][0]["status"], document["results"][0]["lookup_failed"]) == (
        1, "retracted", "network")
    assert workspace.store().read_bytes() == stored


def test_nothing_recorded_ages_and_a_retraction_does_not(workspace, network):
    workspace.doi("10.1038/nature14539")
    workspace.check("--live")
    records = RETRACTIONS.load_store(workspace.root)[0][SOURCE]
    ((doi, record),) = records.items()
    now = datetime.now(timezone.utc)

    def status(days, found=records):
        state = RETRACTIONS.state(found, doi, 30, now + timedelta(days=days))
        return state["status"], state["reason"]

    assert status(29) == ("none_recorded", None)
    assert status(31) == ("unknown", "stale")
    assert status(4000, {doi: {**record, "status": "retracted"}}) == ("retracted", None)


@pytest.mark.parametrize("changed", [None, "10.1038/nature14539", "10.1000/absent", f"{WITHDRAWN_DOI}/full",
                                     f"{WITHDRAWN_DOI}?x=1", "https://www.nature.com/articles/nature12968"])
def test_a_flag_stands_when_the_doi_field_is_edited(workspace, network, changed):
    workspace.check("--live")

    workspace.doi(changed)

    row = workspace.check()[1]["results"][0]
    assert (row["status"], row["reason"], row["doi"]) == ("retracted", "doi_changed", WITHDRAWN_DOI)
    (finding,) = workspace.findings()
    assert finding["severity"] == "HIGH"
    assert "found before the DOI of the source changed" in finding["message"]
    assert workspace.readiness()[1]["verdict"] == "no_ship"


def test_a_flag_ends_with_an_answer_for_the_doi_the_source_has_now(workspace, network):
    _sent, answers = network
    workspace.check("--live")
    workspace.doi("10.1038/nature14539")
    assert workspace.check("--live")[1]["results"][0]["status"] == "none_recorded"
    assert workspace.readiness()[1]["verdict"] == "ship"
    # A failed look-up later does not take that answer back.
    answers["10.1038/nature14539"] = URLError("unreachable")
    assert workspace.check("--live")[1]["results"][0]["status"] == "none_recorded"

    # What was found for the first DOI is still stored for it.
    workspace.doi(WITHDRAWN_DOI)
    answers[WITHDRAWN_DOI] = URLError("unreachable")
    assert workspace.check("--live")[1]["results"][0]["status"] == "retracted"
    answers[WITHDRAWN_DOI] = answer(WITHDRAWN_DOI)
    assert workspace.check("--live")[1]["results"][0]["status"] == "none_recorded"
    assert workspace.readiness()[1]["verdict"] == "ship"


def test_a_person_can_end_a_flag_of_an_edited_doi(workspace, network):
    workspace.check("--live")
    workspace.doi(None)

    assert workspace.review()[0] == 0
    assert workspace.readiness()[1]["verdict"] == "ship"


@pytest.mark.parametrize("field", [
    "https://www.nature.com/articles/nature12968", "DOI 10.1038/nature12968", "10.1038/nature\u20101296",
    "10.1038/nature12968?note=my secret project", "10.1038/nature12968#part", 7,
])
def test_a_doi_field_that_cannot_be_used_is_said_and_nothing_is_sent(workspace, network, field):
    sent, _answers = network
    workspace.doi(field)

    row = workspace.check("--live")[1]["results"][0]

    assert (row["status"], row["reason"], sent) == ("unknown", "unusable_doi", [])
    assert [(item["severity"], item["category"]) for item in workspace.findings()] == [
        ("LOW", "source_retraction_unknown")
    ]


def test_a_doi_counts_for_every_source_that_names_it(workspace, network):
    workspace.check("--live")
    record = json.loads(workspace.store().read_text(encoding="utf-8"))
    workspace.store().write_text(json.dumps({**record, "source_id": "web:other-copy"}) + "\n", encoding="utf-8")

    assert workspace.check()[1]["results"][0]["status"] == "retracted"
    assert workspace.readiness()[1]["verdict"] == "no_ship"


def stored_line(workspace) -> dict:
    return json.loads(workspace.store().read_text(encoding="utf-8"))


@pytest.mark.parametrize("damage", ["oversized", "no_access", "not_json", "odd_notice", "not_utf8"])
def test_a_store_that_cannot_be_read_blocks_and_is_not_overwritten(workspace, network, damage):
    _sent, answers = network
    workspace.check("--live")
    path = workspace.store()
    if damage == "oversized":
        path.write_bytes(path.read_bytes() + b"\n" * RETRACTIONS.MAX_STORE_BYTES)
    elif damage == "no_access":
        path.chmod(0)
    elif damage == "not_json":
        path.write_bytes(b'{"source_id": "web:half' + b"\n")
    elif damage == "odd_notice":
        record = stored_line(workspace)
        record["notices"][0]["extra"] = "x"
        path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    else:
        path.write_bytes(path.read_bytes().replace(b"vendor-official", b"vendor-\xff"))
    before = None if damage == "no_access" else path.read_bytes()
    answers[WITHDRAWN_DOI] = URLError("unreachable")

    code, document = workspace.check("--live")

    assert (code, document["error_code"]) == (2, "RETRACTION_STORE_INVALID")
    assert "sources/retractions.jsonl" in document["message"]
    if damage in {"not_json", "odd_notice"}:
        assert "line 1" in document["message"]
    assert ("HIGH", "retraction_store_invalid") in [
        (item["severity"], item["category"]) for item in workspace.findings()
    ]
    assert workspace.readiness()[1]["verdict"] == "no_ship"
    code, document = workspace.check()
    assert (code, bool(document["store_problems"])) == (1, True)
    if before is None:
        path.chmod(0o644)
    else:
        assert path.read_bytes() == before


def test_no_more_is_written_than_is_read(workspace, network, monkeypatch):
    workspace.check("--live")
    before = workspace.store().read_bytes()
    monkeypatch.setattr(RETRACTIONS, "MAX_STORE_BYTES", len(before) + 10)
    path = workspace.root / "sources" / "manifest.jsonl"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"id": "paper:other", "kind": "paper", "doi": "10.1038/nature14539"}) + "\n")

    code, document = workspace.check("--live", "--source-id", "paper:other")

    assert (code, document["error_code"]) == (2, "RETRACTION_STORE_INVALID")
    assert workspace.store().read_bytes() == before


@pytest.mark.parametrize("order", [1, -1])
def test_of_two_stored_lines_the_later_one_counts(workspace, network, order):
    workspace.check("--live")
    later = stored_line(workspace)
    earlier = {**later, "status": "none_recorded", "notices": [], "checked_at": "2026-12-01T00:00:00Z"}
    for lines, status in (([earlier, later], "retracted"),
                          ([later, {**earlier, "checked_at": later["checked_at"]}], "retracted"),
                          ([later, {**earlier, "checked_at": "2999-01-01T00:00:00Z"}], "retracted")):
        workspace.store().write_text("".join(json.dumps(line) + "\n" for line in lines[::order]), encoding="utf-8")
        assert workspace.check()[1]["results"][0]["status"] == status  # the last is dated ahead: below the flag


def test_an_older_answer_that_arrives_late_does_not_lift_a_retraction(workspace, network, monkeypatch):
    _sent, answers = network
    look_up, asked = CHECK.look_up, []

    def slow(doi):
        asked.append(doi)
        if len(asked) > 1:
            return look_up(doi)
        answers[doi] = answer(doi)
        old = look_up(doi)
        answers[doi] = recorded()[doi]
        CHECK.build_report(workspace.root, CHECK.parse_args(["--live"]))  # another process, started later
        return old

    monkeypatch.setattr(CHECK, "look_up", slow)

    workspace.check("--live")

    assert workspace.check()[1]["results"][0]["status"] == "retracted"


@pytest.mark.parametrize(("title", "status"), [
    ("RETRACTED: A study", "retracted"), ("Retracted article: A study", "retracted"),
    ("WITHDRAWN: A study", "retracted"), ("REMOVED ARTICLE : A study", "retracted"),
    ("RETRACTED CHAPTER: A study", "retracted"), ("Retracted Paper: A study", "retracted"),
    ("WITHDRAWN BOOK: A study", "retracted"), ("WITHDRAWN", "retracted"), (" Removed ", "retracted"),
    ("Retracted", "retracted"), ("Retracted studies", "none_recorded"),
    ("A retracted: study", "none_recorded"), ("Removed tissue and its uses", "none_recorded"),
])
def test_a_mark_at_the_start_of_the_title_counts_as_a_notice(title, status):
    message = {"DOI": "10.1000/x", "title": [title]}
    found, notices, _reason = RETRACTIONS.read_answer(json.dumps({"message": message}).encode(), "10.1000/x")
    assert found == status
    if status == "retracted":
        assert (notices[0]["asserted_by"], notices[0]["doi"], notices[0]["date"]) == ("title", None, None)
    # A notice has such a title too and is told apart by the work that it is about.
    message["update-to"] = [{"DOI": "10.1000/y", "type": "retraction"}]
    assert RETRACTIONS.read_answer(json.dumps({"message": message}).encode(), "10.1000/x")[0] == "none_recorded"


def test_with_the_switch_off_a_stored_retraction_changes_nothing(workspace, network):
    workspace.check("--live")
    workspace.configure({"enabled": False, "allow_network": False})
    stored = workspace.readiness()
    workspace.store().unlink()
    bare = workspace.readiness()

    assert stored[0] == bare[0] == 0
    assert "retraction_checks" not in stored[1]
    for document in (stored[1], bare[1]):
        document.pop("generated_at")
        document["workspace_status"].pop("generated_at", None)
    assert stored[1] == bare[1]


def test_a_retracted_source_stops_publication_and_is_named(workspace, network):
    workspace.check("--live")

    code, report = workspace.readiness()

    assert (code, report["verdict"]) == (1, "no_ship")
    (reason,) = [text for text in report["reasons"]["source_quality"] if "retracted" in text]
    assert f"{SOURCE} is retracted (DOI {WITHDRAWN_DOI}): retraction notice 10.1038/nature13598 of 2014-07-02" in reason
    assert SLUG in reason
    (finding,) = workspace.findings()
    assert (finding["severity"], finding["category"]) == ("HIGH", "source_retracted")
    assert report["retraction_checks"]["counts"]["retracted"] == 1
    # Records that are signed or compared get the same verdict without the counts, which change with the clock.
    embedded = READINESS.build_readiness_document(workspace.root)
    assert embedded["verdict"] == "no_ship"
    assert "retraction_checks" not in embedded
    selected = READINESS.run_selected_publication(workspace.root, [SLUG])
    assert selected["verdict"] == "no_ship"


def test_a_concern_needs_attention(workspace, network):
    _sent, answers = network
    answers[WITHDRAWN_DOI] = answer(WITHDRAWN_DOI, ("expression_of_concern", "2021-03-04"))
    workspace.check("--live")

    code, report = workspace.readiness()

    assert (code, report["verdict"]) == (1, "attention_required")
    assert any("2021-03-04" in text for text in report["reasons"]["source_quality"])
    assert [(item["severity"], item["category"]) for item in workspace.findings()] == [
        ("MEDIUM", "source_retraction_concern")
    ]


def test_a_source_without_a_doi_gives_no_finding(workspace, network):
    workspace.doi(None)

    assert workspace.check("--live")[1]["results"] == []
    assert workspace.findings() == []


def test_an_unreadable_switch_is_reported_and_not_read_as_off(workspace):
    workspace.configure({"enable": True})

    (finding,) = workspace.findings()
    assert (finding["severity"], finding["category"]) == ("HIGH", "retraction_config_invalid")
    assert workspace.check()[1]["error_code"] == "CONFIG_INVALID"


def test_a_person_can_accept_an_answer_about_a_retraction(workspace, network):
    _sent, answers = network
    answers[WITHDRAWN_DOI] = answer(WITHDRAWN_DOI, ("expression_of_concern", "2021-03-04"))
    workspace.check("--live")

    assert workspace.review("answer-agent")[1]["error_code"] == "REVIEWER_INVALID"
    code, result = workspace.review()

    assert (code, result["status"], result["pending_policies"]) == (0, "answered", [])
    assert "human_review_approved" not in workspace.page()
    code, report = workspace.readiness()
    assert (code, report["verdict"]) == (0, "ship")
    assert report["retraction_checks"]["accepted_by_review"] == 1
    assert [(item["severity"], item["category"]) for item in workspace.findings()] == [
        ("LOW", "source_retraction_concern")
    ]
    assert workspace.review()[1]["error_code"] == "REVIEW_ALREADY_RECORDED"



def test_an_acceptance_is_of_the_notices_that_were_seen(workspace, network):
    _sent, answers = network
    concern = ("expression_of_concern", "2021-03-04")
    answers[WITHDRAWN_DOI] = answer(WITHDRAWN_DOI, concern)
    workspace.check("--live")
    workspace.review()
    accepted = f"accepted_notices: {SOURCE} expression_of_concern {WITHDRAWN_DOI}.notice0 2021-03-04"
    assert accepted in workspace.page().replace('"', "").replace("'", "")

    def verdict(*notices):
        answers[WITHDRAWN_DOI] = answer(WITHDRAWN_DOI, *notices)
        workspace.check("--live")
        return workspace.readiness()[1]["verdict"]

    # A routine look-up that finds the same notices leaves the acceptance valid, also with a new correction.
    assert verdict(concern) == "ship"
    assert verdict(concern, ("correction", "2022-01-01")) == "ship"
    # A further notice is not covered, nor is a retraction after the concern.
    assert verdict(concern, ("expression_of_concern", "2022-05-06")) == "attention_required"
    assert workspace.review()[0] == 0
    assert workspace.readiness()[1]["verdict"] == "ship"
    assert verdict(concern, ("retraction", "2023-01-01")) == "no_ship"
    assert workspace.review()[0] == 0
    assert workspace.readiness()[1]["verdict"] == "ship"


def test_a_review_names_what_was_read(workspace, network):
    _sent, answers = network
    answers[WITHDRAWN_DOI] = answer(WITHDRAWN_DOI, ("expression_of_concern", "2021-03-04"))
    workspace.check("--live")
    (read,) = workspace.notices()
    assert f"Notices id {read}." in workspace.findings()[0]["message"]
    assert len(read) == 12

    # The retraction was recorded after the person read the concern.
    answers[WITHDRAWN_DOI] = answer(
        WITHDRAWN_DOI, ("expression_of_concern", "2021-03-04"), ("retraction", "2026-12-28")
    )
    workspace.check("--live")

    for given in ([], [read], ["0" * 12]):
        code, document = workspace.review(notices=given)
        assert (code, document["error_code"]) == (2, "REVIEW_NOTICES_MISMATCH")
        assert "retraction notice" in document["message"]
        assert workspace.notices()[0] in document["message"]
    assert "human_reviews" not in workspace.page()
    with pytest.raises(Exception) as refusal:
        RESOLVE.run_review(workspace.root, slug=SLUG, policy="retracted_source", verdict="accepted",
                           reviewed_by="auditor")
    assert "the library and MCP cannot accept one" in str(refusal.value)
    assert workspace.readiness()[1]["verdict"] == "no_ship"


def test_a_second_notice_at_the_dois_own_address_is_not_covered(workspace, network):
    _sent, answers = network

    def own_doi(*days):
        document = json.loads(answer(WITHDRAWN_DOI, *[("expression_of_concern", day) for day in days]))
        for notice in document["message"]["updated-by"]:
            notice["DOI"] = WITHDRAWN_DOI
        return json.dumps(document).encode()

    answers[WITHDRAWN_DOI] = own_doi("2021-03-04")
    workspace.check("--live")
    workspace.review()
    answers[WITHDRAWN_DOI] = own_doi("2021-03-04", "2026-03-04")
    workspace.check("--live")

    assert workspace.readiness()[1]["verdict"] == "attention_required"


def test_more_than_ten_notices_are_counted_and_listed_by_the_command(workspace, network):
    _sent, answers = network
    answers[WITHDRAWN_DOI] = answer(
        WITHDRAWN_DOI, *[("expression_of_concern", f"2021-03-{day:02d}") for day in range(1, 14)]
    )
    workspace.check("--live")

    (finding,) = workspace.findings()

    assert f"and 3 more (check_retractions.py --source-id {SOURCE} lists them)" in finding["message"]
    assert len(workspace.check("--source-id", SOURCE)[1]["results"][0]["notices"]) == 13


def test_the_export_shows_what_was_accepted(workspace, network):
    workspace.check("--live")
    export = load_module("retraction_check_export", SCRIPTS / "export_answers.py")
    workspace.review()

    (entry,) = export.build_export(workspace.root, None)["questions"][0]["human_reviews"]

    assert f"{SOURCE} retracted" in entry["accepted_notices"]


def test_a_workers_plain_report_with_the_counts_compares_equal(workspace, network):
    workspace.check("--live")
    orchestration = load_module("retraction_check_orchestration", SCRIPTS / "orchestration_controller.py")
    plain = workspace.readiness()[1]
    embedded = READINESS.build_readiness_document(workspace.root)
    assert "retraction_checks" in plain

    def value(document):
        return orchestration.verification_semantic_value("publication-readiness.json", document, {})

    assert value(plain) == value(embedded)


def test_a_rejected_review_returns_the_question_to_work(workspace, network):
    workspace.check("--live")

    code, result = workspace.review(verdict="rejected")

    assert (code, result["status"]) == (0, "open")


def test_without_a_flagged_source_the_review_is_refused_as_before(workspace, network):
    assert workspace.review()[1]["error_code"] == "STATUS_NOT_REVIEWABLE"
    workspace.check("--live")
    workspace.configure({"enabled": False})
    assert workspace.review()[1]["error_code"] == "STATUS_NOT_REVIEWABLE"


def retracted_line(source_id: str) -> str:
    return json.dumps({
        "source_id": source_id, "doi": "10.1000/x", "status": "retracted", "checked_at": "2026-12-28T00:00:00Z",
        "reason": None,
        "notices": [{"type": "retraction", "doi": "10.1000/notice", "date": "2026-12-01", "asserted_by": "publisher"}],
    }) + "\n"


def test_a_strict_publication_names_the_retraction_beside_itself(host):
    root = host.root
    Workspace(root).configure({"enabled": True})
    source_id = host.claims["claims"][0]["evidence"][0]["source_id"]
    manifest = root / "sources" / "manifest.jsonl"
    records = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
    for record in records:
        if record["id"] == source_id:
            record["doi"] = "10.1000/x"
    manifest.write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")
    save_claims(host)
    review(host)
    before = Workspace(root).readiness()[1]
    assert before["verdict"] == "ship"
    store = root / "sources" / "retractions.jsonl"
    clean = json.loads(retracted_line(source_id))
    clean.update(status="none_recorded", notices=[])
    # A routine look-up, and one more an hour later, leave the claim reviews valid.
    for checked_at in ("2026-12-28T00:00:00Z", "2026-12-28T01:00:00Z"):
        store.write_text(json.dumps({**clean, "checked_at": checked_at}) + "\n", encoding="utf-8")
        assert Workspace(root).readiness()[1]["verdict"] == "ship"
    (root / "sources" / "retractions.jsonl").write_text(retracted_line(source_id), encoding="utf-8")

    code, document = Workspace(root).readiness()
    assert (code, document["verdict"]) == (1, "no_ship")
    accepting = Workspace(root)
    stored = (root / "sources" / "retractions.jsonl").read_text(encoding="utf-8")
    (root / "sources" / "retractions.jsonl").write_text(stored + "half a line\n", encoding="utf-8")
    broken = accepting.readiness()[1]
    assert broken["verdict"] == "no_ship"
    assert any("line 2" in reason for reason in broken["reasons"]["source_quality"])
    (root / "sources" / "retractions.jsonl").write_text(stored, encoding="utf-8")
    assert "10.1000/notice of 2026-12-01" in document["reasons"]["source_quality"][0]
    strict = document["strict_evidence"]
    assert strict["verdict"] == "blocked_on_sources"
    assert [question["slug"] for question in strict["questions"] if question["accepted"]] == []
    assert any(question["slug"] == QUESTION for question in strict["questions"])
    selected = READINESS.run_selected_publication(root, [QUESTION])
    assert selected["verdict"] == "blocked_on_sources"

    ((read,),) = [accepting.notices()]
    with contextlib.redirect_stdout(io.StringIO()):
        assert RESOLVE.main([
            "--project-root", str(root), "review", "--slug", QUESTION, "--policy", "retracted_source",
            "--notices", read, "--verdict", "accepted", "--reviewed-by", "auditor",
        ]) == 0
    accepted = accepting.readiness()[1]
    assert (accepted["verdict"], accepted["reasons"].get("source_quality")) == ("ship", None)


def test_a_look_up_leaves_the_basis_of_a_per_claim_review(workspace_projection):
    files, project = workspace_projection
    before, before_basis = project()

    files["sources/retractions.jsonl"] = retracted_line("web:a").encode()

    after, after_basis = project()
    assert (after_basis, after) == (before_basis, before)


def test_a_record_of_a_clock_that_ran_ahead_hides_no_later_answer(workspace, network, monkeypatch):
    _sent, answers = network
    answers[WITHDRAWN_DOI] = answer(WITHDRAWN_DOI)
    real = CHECK.stamp_utc
    monkeypatch.setattr(CHECK, "stamp_utc", lambda: "2999-01-01T00:00:00.000000Z")
    workspace.check("--live")
    monkeypatch.setattr(CHECK, "stamp_utc", real)
    answers[WITHDRAWN_DOI] = recorded()[WITHDRAWN_DOI]

    assert workspace.check("--live")[1]["results"][0]["status"] == "retracted"
    assert workspace.readiness()[1]["verdict"] == "no_ship"


def test_a_flag_dated_ahead_blocks_until_a_newer_answer(workspace, network, monkeypatch):
    _sent, answers = network
    real = CHECK.stamp_utc
    monkeypatch.setattr(CHECK, "stamp_utc", lambda: "2999-01-01T00:00:00.000000Z")
    workspace.check("--live")
    monkeypatch.setattr(CHECK, "stamp_utc", real)
    answers[WITHDRAWN_DOI] = URLError("unreachable")
    assert workspace.check("--live")[1]["results"][0]["status"] == "retracted"
    answers[WITHDRAWN_DOI] = answer(WITHDRAWN_DOI)
    assert workspace.check("--live")[1]["results"][0]["status"] == "none_recorded"


def test_a_write_that_fails_leaves_the_store_and_no_other_file(workspace, network, monkeypatch):
    workspace.check("--live")
    before = workspace.store().read_bytes()
    synced: list[int] = []
    monkeypatch.setattr(CHECK.os, "fsync", synced.append)
    replace = Path.replace

    def fail(path, target):
        if path.name.startswith("retractions.jsonl."):
            raise KeyboardInterrupt
        return replace(path, target)

    monkeypatch.setattr(Path, "replace", fail)

    with pytest.raises(KeyboardInterrupt):
        workspace.check("--live")

    assert len(synced) == 1
    assert workspace.store().read_bytes() == before
    assert list(workspace.root.rglob("*.tmp")) == []


def test_an_empty_store_is_nothing_stored(workspace):
    workspace.store().write_bytes(b"")

    assert workspace.check()[1]["store_problems"] == []
    assert [item["category"] for item in workspace.findings()] == ["source_retraction_unknown"]


@pytest.mark.parametrize(("damage", "advice"), [
    ("store", "Repair sources/retractions.jsonl"), ("setting", "Correct integrations.retractions"),
])
def test_what_cannot_be_read_has_advice_of_its_own(workspace, damage, advice):
    if damage == "store":
        workspace.store().write_bytes(b"half a line\n")
    else:
        workspace.configure({"enable": True})
    config = yaml.safe_load((workspace.root / "research.yml").read_text(encoding="utf-8"))

    recommendations = LINT.run_checks(workspace.root, config)["recommendations"]

    assert any(text.startswith(advice) for text in recommendations), recommendations
    assert not any(text.startswith("Read the retraction notices") for text in recommendations)


def test_only_crossref_may_answer(workspace, network, monkeypatch):
    allowed: list = []
    download = CHECK.transport.bounded_download

    def record(url, **options):
        allowed.append(options["allowed_domains"])
        return download(url, **options)

    monkeypatch.setattr(CHECK.transport, "bounded_download", record)

    workspace.check("--live")

    assert allowed == [["api.crossref.org"]]


def test_a_source_named_only_in_the_grounding_or_on_the_answer_page_is_cited(workspace):
    page = workspace.root / "wiki" / "questions" / f"{SLUG}.md"
    grounded = {"grounding": [{"source_id": "paper:quoted"}]}
    answered = {"answer_page": "../synthesis/vendor-product-answer.md"}

    assert RETRACTIONS.cited_sources(workspace.root, grounded, page) == {"paper:quoted"}
    assert RETRACTIONS.cited_sources(workspace.root, answered, page) == {SOURCE}


def test_the_notices_that_decide_are_kept_first_under_the_cap():
    notices = [("correction", f"2020-{month:02d}-{day:02d}") for month in range(1, 6) for day in range(1, 29)]
    payload = answer("10.1000/x", *notices, ("retraction", "2021-01-01"))

    status, kept, _reason = RETRACTIONS.read_answer(payload, "10.1000/x")

    assert (status, len(kept), kept[0]["type"]) == ("retracted", RETRACTIONS.MAX_NOTICES, "retraction")


def test_a_reinstatement_does_not_soften_a_retraction_without_a_date():
    notices = [
        {"type": "retraction", "doi": None, "date": None, "asserted_by": None},
        {"type": "reinstatement", "doi": None, "date": "2021-01-01", "asserted_by": None},
    ]

    assert RETRACTIONS.status_of(notices) == "retracted"


def test_an_answer_for_the_new_doi_that_is_older_than_the_flag_does_not_end_it(workspace, network):
    workspace.check("--live")
    flag = stored_line(workspace)
    older = {**flag, "source_id": "web:other-copy", "doi": "10.1038/nature14539", "status": "none_recorded",
             "notices": [], "checked_at": "2026-12-01T00:00:00Z"}
    workspace.store().write_text(json.dumps(flag) + "\n" + json.dumps(older) + "\n", encoding="utf-8")
    workspace.doi("10.1038/nature14539")

    row = workspace.check("--source-id", SOURCE)[1]["results"][0]

    assert (row["status"], row["reason"]) == ("retracted", "doi_changed")


def test_the_store_is_checked_again_under_the_lock(workspace, network, monkeypatch):
    workspace.check("--live")
    look_up = CHECK.look_up

    def damaged_meanwhile(doi):
        workspace.store().write_bytes(workspace.store().read_bytes() + b"half a line\n")
        return look_up(doi)

    monkeypatch.setattr(CHECK, "look_up", damaged_meanwhile)

    code, document = workspace.check("--live")

    assert (code, document["error_code"]) == (2, "RETRACTION_STORE_INVALID")
    assert workspace.store().read_bytes().endswith(b"half a line\n")
