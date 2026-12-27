import contextlib
import copy
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import yaml

from tests._damaged_yaml import DAMAGED_YAML_LINES
from tests._html_fixture import normalize_html_fixture
from tests._publication_fixture import write_ship_ready_vendor_fixture
from tests._script_loader import load_module as load_script_module

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "workspace-template" / "scripts"
READINESS_SCRIPT_PATH = SCRIPTS / "publication_readiness.py"
INIT_SCRIPT_PATH = SCRIPTS / "init_research_workspace.py"
PROFILE_FIXTURE_PATH = REPO_ROOT / "tests" / "fixtures" / "workspace-init-profile.yml"


READINESS = load_script_module("research_publication_readiness", READINESS_SCRIPT_PATH)
INIT = load_script_module("research_publication_readiness_init", INIT_SCRIPT_PATH)
RESOLVE = load_script_module("research_publication_readiness_resolve", SCRIPTS / "question_resolve.py")


class PublicationReadinessTests(unittest.TestCase):
    def init_workspace(self, root: Path, name: str = "publication-workspace") -> Path:
        target = root / name
        profile = yaml.safe_load(PROFILE_FIXTURE_PATH.read_text(encoding="utf-8"))
        profile["workspace_init"]["target_path"] = str(target)
        profile["workspace_init"]["questions"] = [
            {"id": "vendor-product-spec", "question": "What is the vendor product spec?", "priority": "high"}
        ]
        profile_path = root / f"{name}-profile.yml"
        profile_path.write_text(yaml.safe_dump(profile, sort_keys=False), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            INIT.main(["--profile", str(profile_path)])
        return target

    def run_readiness(self, target: Path, *extra: str) -> tuple[int, dict]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = READINESS.main(["--project-root", str(target), "--format", "json", *extra])
        self.assertEqual("", stderr.getvalue())
        return int(code or 0), json.loads(stdout.getvalue())

    def export_with_policy(self, verdict: str, *, reviews: list[dict] | None = None, policy: str = "pack:p/a") -> dict:
        """One answered question whose single facet carries one policy result."""
        question: dict = {
            "slug": "q1",
            "status": "answered",
            "human_review": {"pending": False},
            "coverage_facets": [{"facet_id": "f1", "policy_results": [{"policy": policy, "verdict": verdict}]}],
        }
        if reviews is not None:
            question["human_reviews"] = reviews
        return {"questions": [question]}

    def test_an_accepted_review_settles_the_policy_it_was_recorded_for(self):
        """The recorded review satisfies the gate it was collected for.

        Export re-evaluates policies live, so an accepted review never changes the
        verdict the policy returns; without consulting the review, a workspace carrying
        any manual-review policy could never leave `attention_required`.
        """
        reasons = READINESS.empty_reasons()
        no_ship, blocked, attention = READINESS.classify_export(
            self.export_with_policy(
                "manual_review",
                reviews=[{"policy": "pack:p/a", "verdict": "accepted", "reviewed_by": "auditor"}],
            ),
            reasons,
        )
        self.assertEqual((False, False, False), (no_ship, blocked, attention))
        self.assertEqual([], reasons.get("coverage", []))

    def test_an_unreviewed_manual_policy_still_needs_attention(self):
        reasons = READINESS.empty_reasons()
        _, _, attention = READINESS.classify_export(self.export_with_policy("manual_review"), reasons)
        self.assertTrue(attention)
        self.assertTrue(any("pack:p/a" in reason for reason in reasons["coverage"]), reasons)

    def test_a_rejected_review_does_not_settle_the_policy(self):
        reasons = READINESS.empty_reasons()
        _, _, attention = READINESS.classify_export(
            self.export_with_policy(
                "manual_review",
                reviews=[{"policy": "pack:p/a", "verdict": "rejected", "reviewed_by": "auditor"}],
            ),
            reasons,
        )
        self.assertTrue(attention)

    def test_accepting_one_policy_says_nothing_about_another(self):
        reasons = READINESS.empty_reasons()
        export = self.export_with_policy("manual_review", policy="pack:p/b")
        export["questions"][0]["human_reviews"] = [{"policy": "pack:p/a", "verdict": "accepted"}]
        _, _, attention = READINESS.classify_export(export, reasons)
        self.assertTrue(attention)
        self.assertTrue(any("pack:p/b" in reason for reason in reasons["coverage"]), reasons)

    def test_an_accepted_review_never_settles_a_failing_policy(self):
        """A person accepting a policy is not licence to ship evidence that failed it."""
        reasons = READINESS.empty_reasons()
        _, blocked, _ = READINESS.classify_export(
            self.export_with_policy(
                "fail", reviews=[{"policy": "pack:p/a", "verdict": "accepted", "reviewed_by": "auditor"}]
            ),
            reasons,
        )
        self.assertTrue(blocked)
        self.assertTrue(any("pack:p/a" in reason for reason in reasons["coverage"]), reasons)

    def test_low_unresolved_license_lint_does_not_block_ship_classification(self):
        reasons: dict[str, list[str]] = {}
        no_ship, attention = READINESS.classify_lint_issues(
            {
                "issues": [
                    {
                        "severity": "LOW",
                        "category": "provenance_license_unresolved",
                        "message": "Automated delivery has explicit unresolved license provenance.",
                    }
                ]
            },
            reasons,
        )

        self.assertFalse(no_ship)
        self.assertFalse(attention)
        self.assertEqual({}, reasons)

    write_ship_ready_vendor_fixture = staticmethod(write_ship_ready_vendor_fixture)

    def clean_embedded_inputs(self) -> dict:
        return {
            "status": {
                "readiness": {"verdict": "complete", "reasons": [], "verdict_reasons": []},
                "candidates": {
                    "invalid_records": 0,
                    "selection": {"selected_without_request": 0},
                    "rejections": {"missing_reason": 0},
                },
                "coverage": {},
            },
            "lint": {"stats": {"issue_counts": {}}, "issues": []},
            "export": {
                "counts": {"questions": 1},
                "warnings": [],
                "questions": [
                    {
                        "slug": "vendor-product-spec",
                        "status": "answered",
                        "coverage_required": True,
                        "coverage_status": "pass",
                        "coverage_facets": [],
                        "grounding_verification": {
                            "all_verified": True,
                            "grounding": [
                                {
                                    "claim": "The product spec is vendor-controlled.",
                                    "source_id": "web:vendor-official-product-spec",
                                    "result": "verified",
                                }
                            ],
                        },
                        "human_review": {"pending": False},
                        "citations": [],
                    }
                ],
            },
            "citation_verification": {
                "mode": "local",
                "overall_result": "verified",
                "results": [
                    {
                        "source_id": "paper:verified",
                        "result": "verified",
                    }
                ],
            },
        }

    def test_publication_readiness_ships_when_artifacts_are_complete(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            self.write_ship_ready_vendor_fixture(target)

            code, document = self.run_readiness(target)

        self.assertEqual(0, code)
        self.assertEqual("ship", document["verdict"])
        self.assertEqual("complete", document["workspace_status"]["readiness"]["verdict"])
        self.assertEqual([], document["reasons"]["coverage"])
        self.assertEqual([], document["reasons"]["curation"])
        self.assertEqual([], document["reasons"]["safety"])

    def test_a_damaged_provenance_file_does_not_lift_the_restriction_it_states(self):
        restricted = "license: MIT\nevidence_usable: false\n"
        path = "raw/web/vendor-product.html.provenance.yml"
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            self.write_ship_ready_vendor_fixture(target)
            for content, expected in ((restricted, "evidence_usable:false"), (restricted + "broken: [unclosed\n", path)):
                with self.subTest(expected):
                    (target / path).write_text(content, encoding="utf-8")
                    code, document = self.run_readiness(target)
                    self.assertEqual(1, code)
                    self.assertEqual("no_ship", document["verdict"])
                    self.assertTrue(any(expected in reason for reason in document["reasons"]["coverage"]),
                                    document["reasons"])

    def test_every_readiness_blocker_is_fail_closed_and_machine_actionable(self):
        cases = {
            "questions": "source_quality",
            "coverage": "coverage",
            "citations": "citation_identity",
            "quotes": "grounding",
            "licenses": "curation",
            "manual_review": "safety",
            "currentness": "currentness",
            "contradiction": "contradiction",
            "failed_live_artifact": "citation_identity",
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            self.write_ship_ready_vendor_fixture(target)

            for case, expected_category in cases.items():
                with self.subTest(case=case):
                    inputs = copy.deepcopy(self.clean_embedded_inputs())
                    question = inputs["export"]["questions"][0]
                    if case == "questions":
                        inputs["status"]["readiness"] = {
                            "verdict": "in_progress",
                            "reasons": ["vendor-product-spec remains actionable."],
                            "verdict_reasons": [],
                        }
                    elif case == "coverage":
                        question["coverage_status"] = "blocked"
                    elif case == "citations":
                        inputs["citation_verification"] = {
                            "mode": "local",
                            "overall_result": "no_ship",
                            "results": [{"source_id": "paper:wrong-work", "result": "mismatch"}],
                        }
                    elif case == "quotes":
                        question["grounding_verification"] = {
                            "all_verified": False,
                            "grounding": [
                                {
                                    "claim": "The product spec is vendor-controlled.",
                                    "source_id": "web:vendor-official-product-spec",
                                    "result": "quote_not_at_anchor",
                                }
                            ],
                        }
                    elif case == "licenses":
                        inputs["lint"]["issues"] = [
                            {
                                "severity": "MEDIUM",
                                "category": "curation_missing_terms_license",
                                "message": (
                                    "web:vendor-official-product-spec provenance lacks reviewed license terms."
                                ),
                            }
                        ]
                    elif case == "manual_review":
                        question["human_review"] = {"pending": True}
                    elif case == "currentness":
                        question["coverage_facets"] = [
                            {
                                "facet_id": "official-spec",
                                "policy_results": [
                                    {
                                        "policy": "current_product_spec",
                                        "verdict": "fail",
                                        "reasons": ["Retained source date is outside the currentness window."],
                                    }
                                ],
                            }
                        ]
                    elif case == "contradiction":
                        question["evidence_strength"] = "contested"
                    elif case == "failed_live_artifact":
                        inputs["citation_verification"] = {
                            "mode": "live",
                            "provider": "openalex",
                            "artifact_status": "failed",
                            "overall_result": "no_ship",
                            "network_io_executed": True,
                            "results": [],
                            "warnings": ["Provider response was unavailable."],
                        }

                    document = READINESS.build_readiness_document(target, embedded_inputs=inputs)

                    self.assertNotEqual("ship", document["verdict"])
                    self.assertTrue(document["reasons"][expected_category])
                    blockers = [
                        item
                        for item in document["verdict_reasons"]
                        if item.get("category") == expected_category
                    ]
                    self.assertTrue(blockers)
                    for blocker in blockers:
                        self.assertTrue(blocker.get("artifacts"), blocker)
                        self.assertTrue(blocker.get("policy"), blocker)
                        self.assertTrue(blocker.get("remediation"), blocker)

            clean = READINESS.build_readiness_document(
                target,
                embedded_inputs=self.clean_embedded_inputs(),
            )

        self.assertEqual("ship", clean["verdict"])
        self.assertTrue(all(item.get("policy") for item in clean["verdict_reasons"]))

    def test_publication_readiness_no_ship_when_human_review_pending(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            self.write_ship_ready_vendor_fixture(target)
            question = target / "wiki" / "questions" / "vendor-product-spec.md"
            text = question.read_text(encoding="utf-8")
            text = text.replace("status: answered", "status: human_review", 1)
            text = text.replace(
                "answered_by: answer-agent",
                "answered_by: answer-agent\n"
                "human_review_required: true\n"
                "human_review_status: pending\n"
                "human_review_policies:\n"
                "  - manual_review_required",
                1,
            )
            question.write_text(text, encoding="utf-8")

            code, document = self.run_readiness(target)

        self.assertEqual(1, code)
        self.assertEqual("no_ship", document["verdict"])
        self.assertTrue(any("pending required human review" in reason for reason in document["reasons"]["safety"]))

    def test_a_manifest_that_cannot_be_loaded_is_no_ship_and_names_the_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            self.write_ship_ready_vendor_fixture(target)
            manifest = target / "sources" / "coverage" / "vendor-product-spec.yml"
            valid = manifest.read_bytes()
            for damage, line in DAMAGED_YAML_LINES.items():
                with self.subTest(damage=damage):
                    manifest.write_bytes(valid + line)

                    code, document = self.run_readiness(target)

                    self.assertEqual(1, code)
                    self.assertEqual("no_ship", document["verdict"])
                    reasons = document["reasons"]["coverage"]
                    self.assertIn("vendor-product-spec required coverage is invalid.", reasons)
                    self.assertTrue(
                        any("sources/coverage/vendor-product-spec.yml" in reason for reason in reasons), reasons
                    )
                    counts = document["coverage_summary"]["required_question_counts"]
                    self.assertEqual((1, 0, 1), (counts["invalid"], counts["missing"], counts["total"]))

    def test_a_manifest_that_cannot_be_loaded_leaves_other_questions_evaluated(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            self.write_ship_ready_vendor_fixture(target)
            other = target / "sources" / "coverage" / "another-question.yml"
            for damage, line in DAMAGED_YAML_LINES.items():
                with self.subTest(damage=damage):
                    other.write_bytes(b"question_slug: another-question\n" + line)

                    _, document = self.run_readiness(target)

                    self.assertEqual(
                        {"another-question": "invalid", "vendor-product-spec": "pass"},
                        document["coverage_summary"]["coverage_verdicts"],
                    )

    def test_publication_readiness_ships_after_human_review_approval(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            self.write_ship_ready_vendor_fixture(target)
            question = target / "wiki" / "questions" / "vendor-product-spec.md"
            text = question.read_text(encoding="utf-8")
            text = text.replace(
                "answered_by: answer-agent",
                "answered_by: answer-agent\n"
                "human_review_required: true\n"
                "human_review_status: approved\n"
                "human_review_approved: true\n"
                "approved_by: reviewer-a\n"
                'approved_at: "2026-07-02T13:00:00Z"',
                1,
            )
            question.write_text(text, encoding="utf-8")

            code, document = self.run_readiness(target)

        self.assertEqual(0, code)
        self.assertEqual("ship", document["verdict"])

    def test_answered_question_with_an_unrecorded_review_still_blocks_publication(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            self.write_ship_ready_vendor_fixture(target)
            question = target / "wiki" / "questions" / "vendor-product-spec.md"
            text = question.read_text(encoding="utf-8")
            # Answered, never reviewed: the record claims a required review that nobody recorded.
            text = text.replace(
                "answered_by: answer-agent",
                "answered_by: answer-agent\n"
                "human_review_required: true\n"
                "human_review_policies:\n"
                "  - manual_review_required",
                1,
            )
            question.write_text(text, encoding="utf-8")

            code, document = self.run_readiness(target)

        self.assertEqual(1, code)
        self.assertEqual("no_ship", document["verdict"])
        self.assertTrue(
            any("pending required human review" in reason for reason in document["reasons"]["safety"])
        )

    def anchor_ground_vendor_question(self, target: Path, *, expected: str) -> None:
        """Re-ground the ship-ready fixture on a structured-view anchor instead of a quote.

        Emits the sidecar, binds it to the normalized record by content hash the way the
        normalizer does, and swaps the question's one grounding entry to anchor form, so
        the readiness gate reads a real anchor verification rather than a hand-written
        report of one.
        """
        safe_id = "web--vendor-official-product-spec"
        normalized_dir = target / "sources" / "normalized"
        sidecar_bytes = (
            json.dumps(
                {"product": {"spec_version": "4.2.0", "release_channel": "stable"}},
                indent=2,
                sort_keys=True,
            ).encode("utf-8")
            + b"\n"
        )
        (normalized_dir / f"{safe_id}.structured.json").write_bytes(sidecar_bytes)
        record = normalized_dir / f"{safe_id}.md"
        _, header, body = record.read_text(encoding="utf-8").split("---", 2)
        metadata = yaml.safe_load(header)
        metadata["structured_view"] = {
            "path": f"sources/normalized/{safe_id}.structured.json",
            "content_hash": "sha256:" + hashlib.sha256(sidecar_bytes).hexdigest(),
        }
        record.write_text(
            "---\n" + yaml.safe_dump(metadata, sort_keys=False) + "---" + body,
            encoding="utf-8",
        )
        question = target / "wiki" / "questions" / "vendor-product-spec.md"
        question.write_text(
            question.read_text(encoding="utf-8").replace(
                "    quote: Vendor-controlled product specification.\n    location_hint: Official product spec",
                "    anchor:\n      pointer: product/spec_version\n      expected: " + json.dumps(expected),
                1,
            ),
            encoding="utf-8",
        )

    def park_vendor_question_for_review(self, target: Path, policies: list[str]) -> None:
        """Park the ship-ready fixture behind the named manual-review policies."""
        question = target / "wiki" / "questions" / "vendor-product-spec.md"
        text = question.read_text(encoding="utf-8")
        text = text.replace("status: answered", "status: human_review", 1)
        policy_lines = "".join(f"\n  - {policy}" for policy in policies)
        text = text.replace(
            "answered_by: answer-agent",
            "answered_by: answer-agent\n"
            "human_review_required: true\n"
            "human_review_status: pending\n"
            'human_review_requested_at: "2026-07-02T13:00:00Z"\n'
            f"human_review_policies:{policy_lines}",
            1,
        )
        question.write_text(text, encoding="utf-8")

    def run_review(self, target: Path, *args: str) -> tuple[int, dict]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = RESOLVE.main(["--project-root", str(target), "review", *args, "--format", "json"])
        return int(code or 0), json.loads(stdout.getvalue() or stderr.getvalue())

    def test_recorded_external_review_satisfies_the_safety_gate_per_policy(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            self.write_ship_ready_vendor_fixture(target)
            self.park_vendor_question_for_review(
                target,
                ["manual_review_required", "pack:market-data/quote-48h"],
            )

            code, parked = self.run_readiness(target)
            self.assertEqual(1, code)
            self.assertEqual("no_ship", parked["verdict"])
            self.assertTrue(
                any("pending required human review" in reason for reason in parked["reasons"]["safety"])
            )

            code, _ = self.run_review(
                target,
                "--slug",
                "vendor-product-spec",
                "--policy",
                "pack:market-data/quote-48h",
                "--verdict",
                "accepted",
                "--reviewed-by",
                "ops-principal",
                "--review-ref",
                "approval-queue-42",
                "--model",
                "model-a",
            )
            self.assertEqual(0, code)
            page = (target / "wiki" / "questions" / "vendor-product-spec.md").read_text(encoding="utf-8")
            self.assertEqual(["model-a"], [entry.get("model") for entry in yaml.safe_load(page.split("---")[1])["human_reviews"]])

            code, partial = self.run_readiness(target)
            self.assertEqual(1, code, "one accepted policy must not clear a second pending policy")
            self.assertEqual("no_ship", partial["verdict"])
            self.assertTrue(
                any("pending required human review" in reason for reason in partial["reasons"]["safety"])
            )

            code, _ = self.run_review(
                target,
                "--slug",
                "vendor-product-spec",
                "--policy",
                "manual_review_required",
                "--verdict",
                "accepted",
                "--reviewed-by",
                "ops-principal",
                "--review-ref",
                "approval-queue-43",
            )
            self.assertEqual(0, code)

            code, reviewed = self.run_readiness(target)

        self.assertEqual(0, code)
        self.assertEqual("ship", reviewed["verdict"])
        self.assertEqual([], reviewed["reasons"]["safety"])

    def test_rejected_question_returns_to_ordinary_open_work(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            self.write_ship_ready_vendor_fixture(target)
            self.park_vendor_question_for_review(target, ["manual_review_required"])

            code, _ = self.run_review(
                target,
                "--slug",
                "vendor-product-spec",
                "--policy",
                "manual_review_required",
                "--verdict",
                "rejected",
                "--reviewed-by",
                "ops-principal",
                "--note",
                "The cited spec page predates the reporting window.",
            )
            self.assertEqual(0, code)

            code, document = self.run_readiness(target)
            question_status = yaml.safe_load(
                (target / "wiki" / "questions" / "vendor-product-spec.md")
                .read_text(encoding="utf-8")
                .split("---\n", 2)[1]
            )["status"]

        self.assertEqual("open", question_status)
        self.assertNotEqual("no_ship", document["verdict"])
        self.assertEqual("attention_required", document["verdict"])
        self.assertEqual([], document["reasons"]["safety"])
        self.assertTrue(
            any("actionable research questions" in reason for reason in document["reasons"]["source_quality"])
        )

    def test_publication_readiness_preserves_html_classification_blockers(self):
        for state, reason in (("legacy", "html_usability_recheck_required"),
                              ("future", "html_usability_profile_unsupported"),
                              ("shell", "html_error_page:official_error_page")):
            with self.subTest(state=state), tempfile.TemporaryDirectory() as tmpdir:
                target = self.init_workspace(Path(tmpdir))
                self.write_ship_ready_vendor_fixture(target)
                normalized = target / "sources/normalized/web--vendor-official-product-spec.md"
                if state == "shell":
                    raw = target / "raw/web/vendor-product.html"
                    raw.write_text("<p>502 Bad Gateway. Please try again later.</p>\n")
                    manifest = target / "sources/manifest.jsonl"
                    record = json.loads(manifest.read_text())
                    record["provenance"]["checksum"] = "sha256:" + hashlib.sha256(raw.read_bytes()).hexdigest()
                    manifest.write_text(json.dumps(record) + "\n")
                    normalize_html_fixture(target, record)
                else:
                    original = normalized.read_text()
                    self.assertIn("html_usability_version: 2\n", original)
                    normalized.write_text(original.replace("html_usability_version: 2\n",
                        "" if state == "legacy" else "html_usability_version: 3\n", 1))
                code, document = self.run_readiness(target)
                self.assertEqual(1, code)
                self.assertEqual("no_ship", document["verdict"])
                self.assertIn(reason, json.dumps(document["reasons"]["coverage"]))

    def test_publication_readiness_blocks_on_failed_coverage(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            self.write_ship_ready_vendor_fixture(target)
            coverage_path = target / "sources" / "coverage" / "vendor-product-spec.yml"
            coverage = yaml.safe_load(coverage_path.read_text(encoding="utf-8"))
            coverage["required_facets"][0]["accepted_source_ids"] = []
            coverage["required_facets"][0]["blocking_request_ids"] = ["req-vendor-product"]
            coverage_path.write_text(yaml.safe_dump(coverage, sort_keys=False), encoding="utf-8")

            code, document = self.run_readiness(target)

        self.assertEqual(1, code)
        self.assertEqual("blocked_on_sources", document["verdict"])
        self.assertTrue(any("vendor-product-spec" in reason for reason in document["reasons"]["coverage"]))

    def test_publication_readiness_requires_blocked_request_links(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            question = target / "wiki" / "questions" / "vendor-product-spec.md"
            question.write_text(
                question.read_text(encoding="utf-8").replace(
                    "status: open",
                    "status: blocked\nblocked_reason: Need an official current product source.",
                    1,
                ),
                encoding="utf-8",
            )

            code, document = self.run_readiness(target)

        self.assertEqual(1, code)
        self.assertEqual("attention_required", document["verdict"])
        self.assertEqual("attention_required", document["workspace_status"]["readiness"]["verdict"])
        self.assertTrue(
            any("vendor-product-spec" in reason for reason in document["reasons"]["source_quality"])
        )

    def test_publication_readiness_no_ships_current_legal_source_without_date_metadata(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            self.write_ship_ready_vendor_fixture(target)
            manifest_path = target / "sources" / "manifest.jsonl"
            record = json.loads(manifest_path.read_text(encoding="utf-8"))
            record["provenance"]["supported_evidence_areas"] = ["current_legal_figure"]
            record["provenance"].pop("date_metadata", None)
            manifest_path.write_text(json.dumps(record, sort_keys=True) + "\n", encoding="utf-8")

            code, document = self.run_readiness(target)

        self.assertEqual(1, code)
        self.assertEqual("no_ship", document["verdict"])
        self.assertTrue(any("current legal figure" in reason for reason in document["reasons"]["currentness"]))

    def test_publication_readiness_no_ships_withdrawn_standard_reference(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            self.write_ship_ready_vendor_fixture(target)
            manifest_path = target / "sources" / "manifest.jsonl"
            record = json.loads(manifest_path.read_text(encoding="utf-8"))
            record["provenance"].update(
                {
                    "origin_url": "https://www.iso.org/standard/77442.html",
                    "source_type": "standards_registry_entry",
                    "supported_evidence_areas": ["standards_registry_reference"],
                    "standards": {
                        "registry_provider": "iso-open-data",
                        "standards_body": "ISO",
                        "designation": "ISO 19131:2022",
                        "title": "Geographic information - Data product specifications",
                        "edition": 2,
                        "status": "withdrawn",
                        "registry_url": "https://www.iso.org/standard/77442.html",
                        "dataset_license": "ODC-BY-1.0",
                    },
                }
            )
            manifest_path.write_text(json.dumps(record, sort_keys=True) + "\n", encoding="utf-8")
            coverage_path = target / "sources" / "coverage" / "vendor-product-spec.yml"
            coverage = yaml.safe_load(coverage_path.read_text(encoding="utf-8"))
            coverage["required_facets"][0].update(
                {
                    "evidence_path": "standards_registry_reference",
                    "source_policy": "official_standards_registry",
                    "freshness_policy": "current_standard_reference",
                    "identity_policy": "standard_designation_matches_registry",
                }
            )
            coverage_path.write_text(yaml.safe_dump(coverage, sort_keys=False), encoding="utf-8")

            code, document = self.run_readiness(target)

        self.assertEqual(1, code)
        self.assertEqual("no_ship", document["verdict"])
        currentness = "\n".join(document["reasons"]["currentness"])
        self.assertIn("current_standard_reference", currentness)
        self.assertIn("standard_status_withdrawn", currentness)

    def test_publication_readiness_no_ships_failed_grounding_quote(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            self.write_ship_ready_vendor_fixture(target)
            question = target / "wiki" / "questions" / "vendor-product-spec.md"
            question.write_text(
                question.read_text(encoding="utf-8").replace(
                    "quote: Vendor-controlled product specification.",
                    "quote: Unavailable quote.",
                    1,
                ),
                encoding="utf-8",
            )

            code, document = self.run_readiness(target)

        self.assertEqual(1, code)
        self.assertEqual("no_ship", document["verdict"])
        self.assertTrue(any("The product spec is vendor-controlled" in reason for reason in document["reasons"]["grounding"]))
        self.assertTrue(any("web:vendor-official-product-spec" in reason for reason in document["reasons"]["grounding"]))

    def edit_vendor_question(self, target: Path, *replacements: tuple[str, str]) -> None:
        question = target / "wiki" / "questions" / "vendor-product-spec.md"
        text = question.read_text(encoding="utf-8")
        for old, new in replacements:
            self.assertIn(old, text)
            text = text.replace(old, new, 1)
        question.write_text(text, encoding="utf-8")

    def test_a_failed_quote_blocks_an_answer_that_never_required_coverage(self):
        failed = ("quote: Vendor-controlled product specification.", "quote: Unavailable quote.")
        for replacement in ("", "grounding_required: true\n"):
            with self.subTest(replacement), tempfile.TemporaryDirectory() as tmpdir:
                target = self.init_workspace(Path(tmpdir))
                self.write_ship_ready_vendor_fixture(target)
                self.edit_vendor_question(target, failed, ("coverage_required: true\n", replacement))

                code, document = self.run_readiness(target)

                self.assertEqual(1, code)
                self.assertEqual("no_ship", document["verdict"])
                self.assertTrue(
                    any("returned quote_not_found" in reason for reason in document["reasons"]["grounding"]),
                    document["reasons"],
                )

    def grounding_question(self, **fields) -> dict:
        question = {
            "slug": "q1",
            "status": "answered",
            "human_review": {"pending": False},
            "grounding_verification": {"all_verified": False, "grounding": []},
        }
        question.update(fields)
        return {"questions": [question]}

    def test_required_grounding_that_is_gone_blocks_the_answer(self):
        reasons = READINESS.empty_reasons()
        no_ship, _, _ = READINESS.classify_export(self.grounding_question(grounding_required=True), reasons)
        self.assertTrue(no_ship)
        self.assertEqual(["q1 has no verified grounding entries."], reasons["grounding"])

    def test_malformed_grounding_blocks_the_answer(self):
        reasons = READINESS.empty_reasons()
        verification = {"all_verified": False, "grounding": [], "error_code": "GROUNDING_INVALID"}
        no_ship, _, _ = READINESS.classify_export(self.grounding_question(grounding_verification=verification), reasons)
        self.assertTrue(no_ship)

    def test_an_answer_that_declares_no_grounding_is_not_held_to_it(self):
        reasons = READINESS.empty_reasons()
        self.assertEqual((False, False, False), READINESS.classify_export(self.grounding_question(), reasons))
        self.assertEqual([], reasons["grounding"])

    def test_an_old_quote_on_a_question_without_an_answer_blocks_nothing(self):
        failed = {"all_verified": False, "grounding": [{"claim": "c", "source_id": "web:a", "result": "quote_not_found"}]}
        for status in ("deferred", "rejected", "blocked", "open"):
            with self.subTest(status):
                reasons = READINESS.empty_reasons()
                no_ship, _, _ = READINESS.classify_export(
                    self.grounding_question(status=status, grounding_verification=failed), reasons
                )
                self.assertFalse(no_ship)

    def coverage_question(self, *, cited: list[str], quoted: list[str], facets: list[dict] | None = None) -> dict:
        return {
            "questions": [
                {
                    "slug": "q1",
                    "status": "answered",
                    "human_review": {"pending": False},
                    "coverage_required": True,
                    "coverage_status": "pass",
                    "coverage_facets": facets
                    if facets is not None
                    else [{"facet_id": "f1", "facet_verdict": "pass", "accepted_source_ids": ["web:official"]}],
                    "source_ids": cited,
                    "grounding": [{"claim": "c", "source_id": source_id, "quote": "q"} for source_id in quoted],
                    "grounding_verification": {"all_verified": True, "grounding": []},
                }
            ]
        }

    def test_an_answer_rests_on_sources_that_coverage_accepted(self):
        cases = {
            "cites only another source": (["web:blog"], [], "web:blog"),
            "quotes another source beside the accepted one": (["web:blog", "web:official"], ["web:blog"], "web:blog"),
        }
        for name, (cited, quoted, named) in cases.items():
            with self.subTest(name):
                reasons = READINESS.empty_reasons()
                no_ship, _, _ = READINESS.classify_export(self.coverage_question(cited=cited, quoted=quoted), reasons)
                self.assertTrue(no_ship)
                self.assertEqual(
                    [f"q1 rests on source(s) no passing coverage facet accepted: {named}."], reasons["coverage"]
                )

    def test_background_sources_beside_an_accepted_one_do_not_block(self):
        reasons = READINESS.empty_reasons()
        export = self.coverage_question(cited=["web:background", "web:official"], quoted=["web:official"])
        self.assertEqual((False, False, False), READINESS.classify_export(export, reasons))
        self.assertEqual([], reasons["coverage"])

    def test_coverage_that_accepted_no_source_approves_nothing_to_compare_with(self):
        facets = [{"facet_id": "f1", "facet_verdict": "pass", "accepted_source_ids": []}]
        export = self.coverage_question(cited=["web:blog"], quoted=[], facets=facets)
        self.assertEqual((False, False, False), READINESS.classify_export(export, READINESS.empty_reasons()))

        # A facet that failed names the source, so here there is something to compare with.
        facets.append({"facet_id": "f2", "facet_verdict": "pass", "accepted_source_ids": ["web:blog"],
                       "policy_results": [{"policy": "official_vendor", "verdict": "fail"}]})
        reasons = READINESS.empty_reasons()
        READINESS.classify_export(export, reasons)
        self.assertIn("q1 rests on source(s) no passing coverage facet accepted: web:blog.", reasons["coverage"])

    def test_blanks_around_a_source_id_do_not_make_it_unaccepted(self):
        facets = [{"facet_id": "f1", "facet_verdict": "pass", "accepted_source_ids": ["web:official "]}]
        export = self.coverage_question(cited=["web:official"], quoted=[" web:official"], facets=facets)
        self.assertEqual((False, False, False), READINESS.classify_export(export, READINESS.empty_reasons()))

    def test_publication_readiness_no_ships_an_answer_resting_on_an_unapproved_source(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            self.write_ship_ready_vendor_fixture(target)
            raw = target / "raw" / "web" / "blog.html"
            raw.write_text(
                "<html><head><title>Some blog</title></head><body>The product costs 19.99 EUR.</body></html>\n",
                encoding="utf-8",
            )
            manifest = target / "sources" / "manifest.jsonl"
            vendor = manifest.read_text(encoding="utf-8")
            blog = json.loads(vendor)
            blog.update(id="web:some-blog", raw_paths=["raw/web/blog.html"])
            blog["provenance"].update(
                origin_url="https://blog.example/post", checksum="sha256:" + hashlib.sha256(raw.read_bytes()).hexdigest()
            )
            blog["provenance"].pop("candidate_id")
            manifest.write_text(vendor + json.dumps(blog, sort_keys=True) + "\n", encoding="utf-8")
            normalize_html_fixture(target, blog)
            note = target / "wiki" / "sources" / "blog.md"
            note.write_text(
                "---\ntype: source\ncreated: 2026-07-02\nupdated: 2026-07-02\nsource_ids:\n  - web:some-blog\n---\n\n# Blog\n\nNote.\n",
                encoding="utf-8",
            )
            self.edit_vendor_question(
                target,
                ("source_ids:\n  - web:vendor-official-product-spec\n", "source_ids:\n  - web:vendor-official-product-spec\n  - web:some-blog\n"),
                ("claim: The product spec is vendor-controlled.", "claim: The product costs 19.99 EUR."),
                ("    source_id: web:vendor-official-product-spec", "    source_id: web:some-blog"),
                ("quote: Vendor-controlled product specification.", "quote: The product costs 19.99 EUR."),
                ("location_hint: Official product spec", "location_hint: Some blog"),
            )

            code, document = self.run_readiness(target)

        self.assertEqual(1, code)
        self.assertEqual("no_ship", document["verdict"])
        self.assertEqual(
            ["vendor-product-spec rests on source(s) no passing coverage facet accepted: web:some-blog."],
            document["reasons"]["coverage"],
        )
        self.assertEqual([], document["reasons"]["grounding"])

    def test_corroborated_needs_two_sources(self):
        def classify(strength: str, source_ids: list[str]):
            reasons = READINESS.empty_reasons()
            export = {"questions": [{"slug": "q1", "status": "answered", "human_review": {"pending": False},
                                     "evidence_strength": strength, "source_ids": source_ids}]}
            return READINESS.classify_export(export, reasons)[0], reasons["source_quality"]

        self.assertEqual(
            (True, ["q1 is marked corroborated but cites 1 source; corroborated needs at least 2."]),
            classify("corroborated", ["web:a", "web:a"]),
        )
        self.assertEqual((False, []), classify("corroborated", ["web:a", "web:b"]))
        self.assertEqual((False, []), classify("single_source", ["web:a"]))

    def test_quote_grounding_failure_reason_wording_is_unchanged(self):
        """The published quote sentence is byte-identical, with or without a form tag.

        Reports predating the form tag — embedded worker artifacts, bundles already on
        disk — carry no `form` at all. They are quote-form reports, and must read as the
        gate has always read them.
        """
        tagged = {
            "claim": "The product spec is vendor-controlled.",
            "source_id": "web:vendor-official-product-spec",
            "form": "quote",
            "result": "quote_not_at_anchor",
        }
        untagged = {key: value for key, value in tagged.items() if key != "form"}
        expected = (
            "vendor-product-spec grounding claim The product spec is vendor-controlled. "
            "from web:vendor-official-product-spec returned quote_not_at_anchor."
        )

        self.assertEqual(expected, READINESS.grounding_failure_reason("vendor-product-spec", tagged))
        self.assertEqual(expected, READINESS.grounding_failure_reason("vendor-product-spec", untagged))
        self.assertEqual(
            "vendor-product-spec grounding claim <unknown> from <unknown> returned <unknown>.",
            READINESS.grounding_failure_reason("vendor-product-spec", {}),
        )

    def test_anchor_grounding_failure_reason_names_the_pointer_not_a_quote(self):
        reason = READINESS.grounding_failure_reason(
            "vendor-product-spec",
            {
                "claim": "The spec version is 4.2.0.",
                "source_id": "web:vendor-official-product-spec",
                "form": "anchor",
                "pointer": "/product/spec_version",
                "expected": "9.9.9",
                "resolved": "4.2.0",
                "result": "anchor_value_mismatch",
            },
        )

        self.assertEqual(
            "vendor-product-spec grounding claim The spec version is 4.2.0. "
            "anchored at /product/spec_version in web:vendor-official-product-spec "
            "returned anchor_value_mismatch.",
            reason,
        )
        self.assertNotIn("quote", reason)

    def test_grounding_reason_contract_covers_both_evidence_policies(self):
        contract = READINESS.structured_reason_contract(
            "grounding",
            "vendor-product-spec grounding claim C anchored at /product/spec_version in S returned anchor_value_mismatch.",
        )

        self.assertIn("retained_quote_evidence", contract["policy"])
        self.assertIn("structured_anchor_evidence", contract["policy"])
        # The sidecars live beside the records, so the tree is named once — the same way
        # every other reason names a directory it points an operator at.
        self.assertIn("sources/normalized/", contract["artifacts"])
        self.assertIn("pointer", contract["remediation"])
        self.assertIn("quote", contract["remediation"])

    def test_readiness_reports_an_embedded_anchor_failure_with_pointer_and_result(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            self.write_ship_ready_vendor_fixture(target)
            inputs = copy.deepcopy(self.clean_embedded_inputs())
            inputs["export"]["questions"][0]["grounding_verification"] = {
                "all_verified": False,
                "by_form": {"quote": 0, "anchor": 1},
                "grounding": [
                    {
                        "claim": "The spec version is 4.2.0.",
                        "source_id": "web:vendor-official-product-spec",
                        "form": "anchor",
                        "pointer": "/product/spec_version",
                        "expected": "9.9.9",
                        "resolved": "4.2.0",
                        "result": "anchor_value_mismatch",
                        "policy": "structured_anchor_evidence",
                    }
                ],
            }

            document = READINESS.build_readiness_document(target, embedded_inputs=inputs)

        self.assertEqual("no_ship", document["verdict"])
        grounding_reasons = document["reasons"]["grounding"]
        self.assertEqual(
            [
                "vendor-product-spec grounding claim The spec version is 4.2.0. "
                "anchored at /product/spec_version in web:vendor-official-product-spec "
                "returned anchor_value_mismatch."
            ],
            grounding_reasons,
        )
        blockers = [item for item in document["verdict_reasons"] if item.get("category") == "grounding"]
        self.assertEqual(1, len(blockers), blockers)
        self.assertIn("structured_anchor_evidence", blockers[0]["policy"])
        self.assertIn("sources/normalized/", blockers[0]["artifacts"])

    def test_publication_readiness_no_ships_failed_grounding_anchor(self):
        """A real anchor verification that mismatched, rendered by the published gate."""
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            self.write_ship_ready_vendor_fixture(target)
            self.anchor_ground_vendor_question(target, expected="9.9.9")

            code, document = self.run_readiness(target)

        self.assertEqual(1, code)
        self.assertEqual("no_ship", document["verdict"])
        anchor_reasons = [
            reason for reason in document["reasons"]["grounding"] if "anchored at" in reason
        ]
        self.assertEqual(
            [
                "vendor-product-spec grounding claim The product spec is vendor-controlled. "
                "anchored at /product/spec_version in web:vendor-official-product-spec "
                "returned anchor_value_mismatch."
            ],
            anchor_reasons,
        )

    def test_publication_readiness_no_ships_when_workspace_leaks_secret(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            self.write_ship_ready_vendor_fixture(target)
            (target / "runs" / "run-leak").mkdir(parents=True, exist_ok=True)
            (target / "runs" / "run-leak" / "events.jsonl").write_text(
                '{"message":"Authorization: Bearer abcdefghijklmnop"}\n',
                encoding="utf-8",
            )

            code, document = self.run_readiness(target)

        self.assertEqual(1, code)
        self.assertEqual("no_ship", document["verdict"])
        self.assertTrue(any("bearer_token" in reason for reason in document["reasons"]["safety"]))

    def test_publication_readiness_generates_evaluation_bundle(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            self.write_ship_ready_vendor_fixture(target)

            code, document = self.run_readiness(target, "bundle", "--run-id", "run-fixture")

            bundle_dir = target / "runs" / "run-fixture" / "evaluation"
            bundle_files = {path.name for path in bundle_dir.glob("*.json")}

        self.assertEqual(0, code)
        self.assertEqual("bundle", document["action"])
        self.assertEqual("runs/run-fixture/evaluation", document["bundle_dir"])
        for name in (
            "status.json",
            "publication-readiness.json",
            "export.json",
            "lint.json",
            "citation-verification.json",
            "candidate-summary.json",
            "source-request-summary.json",
        ):
            self.assertIn(name, bundle_files)
