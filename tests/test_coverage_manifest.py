import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests._damaged_yaml import DAMAGED_YAML_LINES  # noqa: E402
from tests._html_fixture import normalize_html_fixture  # noqa: E402
from tests._pack_policy_rule_fixture import (  # noqa: E402
    ALL_RULES,
    ALL_RULES_WITH_ABSENCE_REVIEW,
    CANDIDATE_SKU,
    FRESHNESS_POLICY,
    IDENTITY_POLICY,
    PRIMITIVE_RULES_ONLY,
    SOURCE_POLICY,
    coverage_manifest_document,
    declare_pack,
    deliver_quote,
    intake_question,
    write_coverage_manifest,
)
from tests._script_loader import load_module as load_script_module  # noqa: E402

SCRIPTS = REPO_ROOT / "workspace-template" / "scripts"
PROFILE_FIXTURE_PATH = REPO_ROOT / "tests" / "fixtures" / "workspace-init-profile.yml"
COVERAGE_SCRIPT_PATH = SCRIPTS / "coverage_manifest.py"


INIT = load_script_module("research_coverage_manifest_init", SCRIPTS / "init_research_workspace.py")


class CoverageManifestCliTests(unittest.TestCase):
    def load_coverage(self):
        return load_script_module("research_coverage_manifest_under_test", COVERAGE_SCRIPT_PATH)

    def init_workspace(self, root: Path, *, domain_pack: str | None = None) -> Path:
        target = root / "coverage-workspace"
        profile = yaml.safe_load(PROFILE_FIXTURE_PATH.read_text(encoding="utf-8"))
        profile["workspace_init"]["target_path"] = str(target)
        profile["workspace_init"]["questions"] = [
            {"id": "which-benchmarks", "question": "Which benchmarks matter?", "priority": "high"},
            {"id": "needs-current-fee", "question": "What is the current fee?", "priority": "high"},
            {"id": "vendor-product-spec", "question": "What does the official product page claim?", "priority": "high"},
        ]
        if domain_pack is not None:
            profile["workspace_init"]["domain_guidance"] = {
                "mode": "domain_pack",
                "rationale": f"The {domain_pack} domain pack matches this coverage-template test workspace.",
            }
            profile["workspace_init"]["domain_pack"] = {"enabled": True, "name": domain_pack}
        profile_path = root / "profile.yml"
        profile_path.write_text(yaml.safe_dump(profile, sort_keys=False), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            code = INIT.main(["--profile", str(profile_path)])
        self.assertEqual(0, int(code or 0))
        return target

    def run_coverage(self, module: Any, target: Path, *args: str) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = module.main(["--project-root", str(target), *args])
        return int(code or 0), stdout.getvalue(), stderr.getvalue()

    def run_coverage_json(self, module: Any, target: Path, *args: str) -> tuple[int, dict[str, Any], str]:
        code, stdout, stderr = self.run_coverage(module, target, *args, "--format", "json")
        payload = json.loads(stdout if stdout.strip() else stderr)
        return code, payload, stderr

    def manifest_path(self, target: Path, slug: str = "which-benchmarks") -> Path:
        return target / "sources" / "coverage" / f"{slug}.yml"

    def write_template(self, root: Path) -> Path:
        template = root / "template.yml"
        template.write_text(
            yaml.safe_dump(
                {
                    "coverage_profile": "academic-method-existence",
                    "required_facets": [
                        {
                            "facet_id": "paper-identity",
                            "description": "Confirm the method exists in a real scholarly index.",
                            "required": True,
                            "evidence_path": "academic_method_existence",
                            "source_policy": "academic_indexed",
                            "freshness_policy": "publication_identity",
                            "identity_policy": "citation_id_resolves",
                            "min_sources": 1,
                        }
                    ],
                    "optional_facets": [
                        {
                            "facet_id": "implementation-scope",
                            "description": "Identify implementation scope when available.",
                            "required": False,
                            "evidence_path": "github_implementation",
                            "source_policy": "canonical_repository",
                            "freshness_policy": "release_snapshot",
                            "identity_policy": "repo_ref_resolves",
                            "min_sources": 0,
                        }
                    ],
                },
                sort_keys=False,
            ),
            encoding="utf-8",
        )
        return template

    def write_github_metadata_template(self, root: Path) -> Path:
        template = root / "github-template.yml"
        template.write_text(
            yaml.safe_dump(
                {
                    "coverage_profile": "github-metadata-review",
                    "required_facets": [
                        {
                            "facet_id": "repository-metadata",
                            "description": "Allow metadata-only GitHub evidence for repository identity review.",
                            "required": True,
                            "evidence_path": "github_implementation",
                            "source_policy": "canonical_repository",
                            "freshness_policy": "release_snapshot",
                            "identity_policy": "repo_ref_resolves",
                            "min_sources": 1,
                            "accepted_artifact_kinds": ["repository_metadata", "release_metadata"],
                        }
                    ],
                    "optional_facets": [],
                },
                sort_keys=False,
            ),
            encoding="utf-8",
        )
        return template

    def write_pack_policy_template(self, root: Path) -> Path:
        template = root / "pack-policy-template.yml"
        template.write_text(
            yaml.safe_dump(
                {
                    "coverage_profile": "general-science-recency",
                    "required_facets": [
                        {
                            "facet_id": "study-recency",
                            "description": "Require a domain-review recency decision for the study evidence.",
                            "required": True,
                            "evidence_path": "academic_method_existence",
                            "source_policy": "academic_indexed",
                            "freshness_policy": "pack:general-science/study-recency",
                            "identity_policy": "citation_id_resolves",
                            "min_sources": 1,
                        }
                    ],
                    "optional_facets": [],
                },
                sort_keys=False,
            ),
            encoding="utf-8",
        )
        return template

    def write_negative_probe_template(self, root: Path, *, provider: str = "openalex", claim_type: str = "method_or_artifact_existence") -> Path:
        template = root / "negative-probe-template.yml"
        template.write_text(
            yaml.safe_dump(
                {
                    "coverage_profile": "academic-negative-claim-probe",
                    "required_facets": [
                        {
                            "facet_id": "method-or-artifact-existence",
                            "description": "Confirm the named method or artifact exists in arXiv/OpenAlex.",
                            "evidence_path": "academic_method_existence",
                            "source_policy": "openalex_or_arxiv",
                            "freshness_policy": "publication_identity",
                            "identity_policy": "citation_id_resolves",
                            "min_sources": 1,
                            "claim_probe": {
                                "claim_type": claim_type,
                                "claim_text": "TurboQuant is a published scholarly method.",
                                "claim_verdict": "unconfirmed",
                                "limitation": (
                                    "not found in configured providers for this bounded run; "
                                    "not a global nonexistence claim"
                                ),
                                "bounded_provider_results": [
                                    {
                                        "provider": "arxiv",
                                        "query": "TurboQuant",
                                        "max_results": 5,
                                        "result_count": 0,
                                        "exact_match_count": 0,
                                        "network_io_executed": True,
                                    },
                                    {
                                        "provider": provider,
                                        "query": "TurboQuant",
                                        "max_results": 5,
                                        "result_count": 1,
                                        "exact_match_count": 0,
                                        "network_io_executed": True,
                                    },
                                ],
                            },
                        }
                    ],
                    "optional_facets": [],
                },
                sort_keys=False,
            ),
            encoding="utf-8",
        )
        return template

    def seed_manifest_source(self, target: Path, source_id: str = "paper:bench-survey") -> None:
        record = {
            "id": source_id,
            "kind": "markdown",
            "raw_paths": ["raw/papers/bench-survey.md"],
            "status": "normalized",
            "detected_at": "2026-06-29T00:00:00Z",
        }
        manifest = target / "sources" / "manifest.jsonl"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(json.dumps(record) + "\n", encoding="utf-8")

    def seed_unusable_vendor_source(self, target: Path) -> str:
        source_id = "web:vendor-official-error"
        raw_path = target / "raw" / "web" / "vendor-official-error.html"
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_text(
            "<html><head><title>Official service unavailable</title></head>"
            "<body>Official vendor page is temporarily unavailable.</body></html>",
            encoding="utf-8",
        )
        record = {
            "id": source_id,
            "kind": "html",
            "raw_paths": ["raw/web/vendor-official-error.html"],
            "status": "normalized",
            "detected_at": "2026-07-02T12:00:00Z",
            "provenance": {
                "origin_url": "https://docs.vendor.example/product/spec",
                "retrieved_at": "2026-07-02T12:00:00Z",
                "retrieved_by": "fetch-agent/manual",
                "request_id": "req-vendor-spec",
                "date_not_available": "Official vendor page exposes no publication date.",
                "source_status": "error_page",
                "delivery_failure_code": "official_error_page",
                "delivery_failure_detail": "Official host returned a maintenance page.",
            },
        }
        manifest = target / "sources" / "manifest.jsonl"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(json.dumps(record, sort_keys=True) + "\n", encoding="utf-8")
        candidates = target / "sources" / "discovery" / "candidates.jsonl"
        candidates.parent.mkdir(parents=True, exist_ok=True)
        candidates.write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "candidate_id": "cand-vendor-official",
                    "provider": "search",
                    "url": "https://docs.vendor.example/product/spec",
                    "title": "Official product spec",
                    "source_type": "web_page",
                    "trust_tier": "official_primary",
                    "official_source": True,
                    "recommended_action": "fetch",
                    "status": "selected",
                    "selected_request_id": "req-vendor-spec",
                },
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        coverage = {
            "schema_version": "1.0",
            "question_slug": "vendor-product-spec",
            "created_at": "2026-07-02T12:00:00Z",
            "updated_at": "2026-07-02T12:00:00Z",
            "coverage_profile": "vendor-product-spec",
            "coverage_verdict": "pending",
            "required_facets": [
                {
                    "facet_id": "official-spec",
                    "description": "Confirm the product specification from an official vendor page.",
                    "required": True,
                    "evidence_path": "vendor_product_spec",
                    "source_policy": "official_vendor",
                    "freshness_policy": "current_product_spec",
                    "identity_policy": "origin_url_matches_candidate",
                    "min_sources": 1,
                    "accepted_source_ids": [source_id],
                    "blocking_request_ids": [],
                    "facet_verdict": "pending",
                }
            ],
            "optional_facets": [],
        }
        path = self.manifest_path(target, "vendor-product-spec")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(coverage, sort_keys=False), encoding="utf-8")
        return source_id

    def source_request_record(
        self,
        request_id: str = "req-current-fee",
        *,
        scope: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        record: dict[str, Any] = {
            "schema_version": "1.0",
            "request_id": request_id,
            "kind": "web",
            "query_or_identifier": "official current fee source",
            "rationale": "Blocks the current-fee facet.",
            "priority": "high",
            "question_slugs": ["which-benchmarks"],
            "status": "open",
            "created_at": "2026-06-29T00:00:00Z",
            "updated_at": "2026-06-29T00:00:00Z",
            "source_id": None,
        }
        if scope is not None:
            record["scope"] = scope
        return record

    def requests_path(self, target: Path) -> Path:
        return target / "sources" / "source-requests.jsonl"

    def seed_source_requests(self, target: Path, records: list[dict[str, Any]]) -> None:
        requests = self.requests_path(target)
        requests.parent.mkdir(parents=True, exist_ok=True)
        requests.write_text(
            "".join(json.dumps(record) + "\n" for record in records),
            encoding="utf-8",
        )

    def seed_source_request(self, target: Path, request_id: str = "req-current-fee") -> None:
        self.seed_source_requests(target, [self.source_request_record(request_id)])

    def read_source_requests(self, target: Path) -> dict[str, dict[str, Any]]:
        text = self.requests_path(target).read_text(encoding="utf-8")
        records = [json.loads(line) for line in text.splitlines() if line.strip()]
        return {record["request_id"]: record for record in records}

    def test_init_creates_manifest_for_existing_question(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))

            code, payload, stderr = self.run_coverage_json(
                coverage,
                target,
                "init",
                "--slug",
                "which-benchmarks",
                "--coverage-profile",
                "general-question",
            )

            self.assertEqual(0, code, stderr)
            self.assertEqual("init", payload["action"])
            self.assertEqual("which-benchmarks", payload["manifest"]["question_slug"])
            self.assertEqual("general-question", payload["manifest"]["coverage_profile"])
            self.assertEqual("pending", payload["manifest"]["coverage_verdict"])
            path = self.manifest_path(target)
            self.assertTrue(path.is_file())
            saved = yaml.safe_load(path.read_text(encoding="utf-8"))
            self.assertEqual(payload["manifest"], saved)
            self.assertEqual([], saved["required_facets"])
            self.assertEqual([], saved["optional_facets"])

    def test_init_from_template_and_validate_show_round_trip(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            target = self.init_workspace(root)
            template = self.write_template(root)

            code, payload, stderr = self.run_coverage_json(
                coverage,
                target,
                "init",
                "--slug",
                "which-benchmarks",
                "--template",
                str(template),
            )
            self.assertEqual(0, code, stderr)
            self.assertEqual("academic-method-existence", payload["manifest"]["coverage_profile"])
            self.assertEqual("pending", payload["manifest"]["required_facets"][0]["facet_verdict"])
            self.assertEqual([], payload["manifest"]["required_facets"][0]["accepted_source_ids"])
            self.assertEqual([], payload["manifest"]["required_facets"][0]["blocking_request_ids"])

            code, validate_payload, stderr = self.run_coverage_json(coverage, target, "validate", "--slug", "which-benchmarks")
            self.assertEqual(0, code, stderr)
            self.assertTrue(validate_payload["valid"])
            self.assertEqual("which-benchmarks", validate_payload["manifest"]["question_slug"])

            code, show_payload, stderr = self.run_coverage_json(coverage, target, "show", "--slug", "which-benchmarks")
            self.assertEqual(0, code, stderr)
            self.assertEqual(validate_payload["manifest"], show_payload["manifest"])

    def test_init_from_template_accepts_github_artifact_kind_opt_in(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            target = self.init_workspace(root)
            template = self.write_github_metadata_template(root)

            code, payload, stderr = self.run_coverage_json(
                coverage,
                target,
                "init",
                "--slug",
                "which-benchmarks",
                "--template",
                str(template),
            )

            self.assertEqual(0, code, stderr)
            facet = payload["manifest"]["required_facets"][0]
            self.assertEqual(["repository_metadata", "release_metadata"], facet["accepted_artifact_kinds"])

            code, validate_payload, stderr = self.run_coverage_json(coverage, target, "validate", "--slug", "which-benchmarks")
            self.assertEqual(0, code, stderr)
            self.assertTrue(validate_payload["valid"])

    def test_init_from_domain_pack_relative_coverage_template_paths(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir), domain_pack="llm-research")
            config = yaml.safe_load((target / "research.yml").read_text(encoding="utf-8"))
            templates = config["domain_pack"]["coverage_templates"]

            code, payload, stderr = self.run_coverage_json(
                coverage,
                target,
                "init",
                "--slug",
                "which-benchmarks",
                "--template",
                templates["academic-method-feasibility"],
            )

            self.assertEqual(0, code, stderr)
            self.assertEqual("academic-method-feasibility", payload["manifest"]["coverage_profile"])
            self.assertEqual("method-identity", payload["manifest"]["required_facets"][0]["facet_id"])
            self.assertEqual("academic_method_existence", payload["manifest"]["required_facets"][0]["evidence_path"])

            code, payload, stderr = self.run_coverage_json(
                coverage,
                target,
                "init",
                "--slug",
                "vendor-product-spec",
                "--template",
                templates["vendor-product-spec"],
            )

            self.assertEqual(0, code, stderr)
            self.assertEqual("vendor-product-spec", payload["manifest"]["coverage_profile"])
            self.assertEqual("official-spec", payload["manifest"]["required_facets"][0]["facet_id"])
            self.assertEqual("vendor_product_spec", payload["manifest"]["required_facets"][0]["evidence_path"])

    def test_init_from_legal_regulatory_current_figure_template(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir), domain_pack="legal-regulatory")
            config = yaml.safe_load((target / "research.yml").read_text(encoding="utf-8"))
            template = config["domain_pack"]["coverage_templates"]["official-current-figure"]

            code, payload, stderr = self.run_coverage_json(
                coverage,
                target,
                "init",
                "--slug",
                "needs-current-fee",
                "--template",
                template,
            )

            self.assertEqual(0, code, stderr)
            self.assertEqual("official-current-figure", payload["manifest"]["coverage_profile"])
            self.assertEqual("current-official-figure", payload["manifest"]["required_facets"][0]["facet_id"])
            self.assertEqual("legal_current_figure", payload["manifest"]["required_facets"][0]["evidence_path"])
            self.assertEqual("official_primary", payload["manifest"]["required_facets"][0]["source_policy"])

    def test_init_from_standards_compliance_templates(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir), domain_pack="standards-compliance")
            config = yaml.safe_load((target / "research.yml").read_text(encoding="utf-8"))
            templates = config["domain_pack"]["coverage_templates"]

            expected = {
                "official-standard-reference": ("registry-identity", "standards_body_primary"),
                "standards-current-version": ("current-registry-reference", "official_standards_registry"),
                "eu-product-requirement-profile": ("product-requirement-authority", "official_standards_registry"),
                "uk-geospatial-standard-register-entry": ("register-entry", "official_standards_registry"),
            }
            for template_name, (facet_id, source_policy) in expected.items():
                with self.subTest(template_name=template_name):
                    code, payload, stderr = self.run_coverage_json(
                        coverage,
                        target,
                        "init",
                        "--slug",
                        "which-benchmarks",
                        "--template",
                        templates[template_name],
                    )

                    self.assertEqual(0, code, stderr)
                    facet = payload["manifest"]["required_facets"][0]
                    self.assertEqual(template_name, payload["manifest"]["coverage_profile"])
                    self.assertEqual(facet_id, facet["facet_id"])
                    self.assertEqual(source_policy, facet["source_policy"])
                    (target / "sources" / "coverage" / "which-benchmarks.yml").unlink()

    def test_init_from_template_rejects_unknown_policy_identifier(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            target = self.init_workspace(root)
            template = self.write_template(root)
            document = yaml.safe_load(template.read_text(encoding="utf-8"))
            document["required_facets"][0]["source_policy"] = "whatever_the_web_said"
            template.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")

            code, payload, _ = self.run_coverage_json(
                coverage,
                target,
                "init",
                "--slug",
                "which-benchmarks",
                "--template",
                str(template),
            )

            self.assertEqual(2, code)
            self.assertEqual("COVERAGE_POLICY_UNKNOWN", payload["error_code"])
            self.assertFalse(self.manifest_path(target).exists())

    def test_init_refuses_a_template_that_cannot_be_loaded(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            target = self.init_workspace(root)
            template = self.write_template(root)
            valid = template.read_bytes()
            for damage, line in DAMAGED_YAML_LINES.items():
                with self.subTest(damage=damage):
                    template.write_bytes(valid + line)

                    code, payload, _ = self.run_coverage_json(
                        coverage, target, "init", "--slug", "which-benchmarks", "--template", str(template)
                    )

                    self.assertEqual(2, code)
                    self.assertEqual("COVERAGE_TEMPLATE_INVALID", payload["error_code"])
                    self.assertIn(f"Invalid YAML in coverage template {template}", payload["message"])
                    self.assertFalse(self.manifest_path(target).exists())

    def test_commands_refuse_a_config_that_cannot_be_loaded(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            config = target / "research.yml"
            valid = config.read_bytes()
            for damage, line in DAMAGED_YAML_LINES.items():
                with self.subTest(damage=damage):
                    config.write_bytes(valid + line)

                    code, payload, _ = self.run_coverage_json(coverage, target, "show", "--slug", "which-benchmarks")

                    self.assertEqual(2, code)
                    self.assertEqual("CONFIG_INVALID", payload["error_code"])
                    self.assertIn("research.yml", payload["message"])

    def test_init_from_template_accepts_official_guidance_evidence_path(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            target = self.init_workspace(root)
            template = self.write_template(root)
            document = yaml.safe_load(template.read_text(encoding="utf-8"))
            document["required_facets"][0]["evidence_path"] = "official_guidance"
            document["required_facets"][0]["source_policy"] = "official_primary"
            document["required_facets"][0]["freshness_policy"] = "no_staleness_check"
            document["required_facets"][0]["identity_policy"] = "official_domain_match"
            template.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")

            code, payload, stderr = self.run_coverage_json(
                coverage,
                target,
                "init",
                "--slug",
                "which-benchmarks",
                "--template",
                str(template),
            )

            self.assertEqual(0, code, stderr)
            facet = payload["manifest"]["required_facets"][0]
            self.assertEqual("official_guidance", facet["evidence_path"])
            self.assertEqual("official_primary", facet["source_policy"])
            self.assertEqual("official_domain_match", facet["identity_policy"])

    def test_init_from_template_accepts_standards_registry_policy_values(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            target = self.init_workspace(root)
            template = self.write_template(root)
            document = yaml.safe_load(template.read_text(encoding="utf-8"))
            document["coverage_profile"] = "standards-registry-reference"
            document["required_facets"] = [
                {
                    "facet_id": "registry-identity",
                    "description": "Require an official standards registry entry for the exact designation.",
                    "required": True,
                    "evidence_path": "standards_registry_reference",
                    "source_policy": "official_standards_registry",
                    "freshness_policy": "current_standard_reference",
                    "identity_policy": "standard_designation_matches_registry",
                    "min_sources": 1,
                }
            ]
            document["optional_facets"] = [
                {
                    "facet_id": "product-requirement-linkage",
                    "description": "Carry product requirement linkage when the standard is used for compliance.",
                    "required": False,
                    "evidence_path": "product_requirement_profile",
                    "source_policy": "standards_body_primary",
                    "freshness_policy": "current_product_requirement",
                    "identity_policy": "registry_entry_matches_product_requirement",
                    "min_sources": 0,
                }
            ]
            template.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")

            code, payload, stderr = self.run_coverage_json(
                coverage,
                target,
                "init",
                "--slug",
                "which-benchmarks",
                "--template",
                str(template),
            )

            self.assertEqual(0, code, stderr)
            required = payload["manifest"]["required_facets"][0]
            optional = payload["manifest"]["optional_facets"][0]
            self.assertEqual("standards_registry_reference", required["evidence_path"])
            self.assertEqual("official_standards_registry", required["source_policy"])
            self.assertEqual("current_standard_reference", required["freshness_policy"])
            self.assertEqual("standard_designation_matches_registry", required["identity_policy"])
            self.assertEqual("product_requirement_profile", optional["evidence_path"])
            self.assertEqual("standards_body_primary", optional["source_policy"])
            self.assertEqual("current_product_requirement", optional["freshness_policy"])
            self.assertEqual("registry_entry_matches_product_requirement", optional["identity_policy"])

    def test_init_from_template_accepts_declared_domain_pack_policy_identifier(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            target = self.init_workspace(root, domain_pack="general-science")
            template = self.write_pack_policy_template(root)

            code, payload, stderr = self.run_coverage_json(
                coverage,
                target,
                "init",
                "--slug",
                "which-benchmarks",
                "--template",
                str(template),
            )

            self.assertEqual(0, code, stderr)
            facet = payload["manifest"]["required_facets"][0]
            self.assertEqual("pack:general-science/study-recency", facet["freshness_policy"])

    def test_init_from_template_rejects_undeclared_namespaced_policy_identifier(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            target = self.init_workspace(root, domain_pack="general-science")
            template = self.write_pack_policy_template(root)
            document = yaml.safe_load(template.read_text(encoding="utf-8"))
            document["required_facets"][0]["freshness_policy"] = "pack:general-science/not-declared"
            template.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")

            code, payload, _ = self.run_coverage_json(
                coverage,
                target,
                "init",
                "--slug",
                "which-benchmarks",
                "--template",
                str(template),
            )

            self.assertEqual(2, code)
            self.assertEqual("COVERAGE_POLICY_UNKNOWN", payload["error_code"])

    def test_init_from_template_preserves_unconfirmed_claim_probe_and_evaluates_blocked(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            target = self.init_workspace(root)
            template = self.write_negative_probe_template(root)

            code, payload, stderr = self.run_coverage_json(
                coverage,
                target,
                "init",
                "--slug",
                "which-benchmarks",
                "--template",
                str(template),
            )
            self.assertEqual(0, code, stderr)
            facet = payload["manifest"]["required_facets"][0]
            self.assertEqual("academic-negative-claim-probe", payload["manifest"]["coverage_profile"])
            self.assertEqual("method_or_artifact_existence", facet["claim_probe"]["claim_type"])
            self.assertEqual("unconfirmed", facet["claim_probe"]["claim_verdict"])
            self.assertIn("not a global nonexistence claim", facet["claim_probe"]["limitation"])

            code, payload, stderr = self.run_coverage_json(coverage, target, "evaluate", "--slug", "which-benchmarks")
            self.assertEqual(0, code, stderr)
            self.assertEqual("blocked", payload["coverage_verdict"])
            self.assertEqual("blocked", payload["manifest"]["required_facets"][0]["facet_verdict"])

    def test_init_from_template_rejects_invalid_claim_probe_shape(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            target = self.init_workspace(root)
            template = self.write_negative_probe_template(root, provider="semantic-scholar")

            code, payload, _ = self.run_coverage_json(
                coverage,
                target,
                "init",
                "--slug",
                "which-benchmarks",
                "--template",
                str(template),
            )
            self.assertEqual(2, code)
            self.assertEqual("COVERAGE_CLAIM_PROBE_INVALID", payload["error_code"])
            self.assertIn("semantic-scholar", payload["message"])

            template = self.write_negative_probe_template(root, claim_type="global_nonexistence")
            code, payload, _ = self.run_coverage_json(
                coverage,
                target,
                "init",
                "--slug",
                "which-benchmarks",
                "--template",
                str(template),
            )
            self.assertEqual(2, code)
            self.assertEqual("COVERAGE_CLAIM_PROBE_INVALID", payload["error_code"])
            self.assertIn("global_nonexistence", payload["message"])

    def test_set_facet_updates_only_named_facet_and_deduplicates_ids(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            target = self.init_workspace(root)
            self.seed_manifest_source(target)
            self.seed_source_request(target)
            template = self.write_template(root)
            self.run_coverage_json(coverage, target, "init", "--slug", "which-benchmarks", "--template", str(template))

            code, payload, stderr = self.run_coverage_json(
                coverage,
                target,
                "set-facet",
                "--slug",
                "which-benchmarks",
                "--facet-id",
                "paper-identity",
                "--accepted-source-id",
                "paper:bench-survey",
                "--accepted-source-id",
                "paper:bench-survey",
                "--blocking-request-id",
                "req-current-fee",
            )

            self.assertEqual(0, code, stderr)
            facets = {facet["facet_id"]: facet for facet in payload["manifest"]["required_facets"]}
            self.assertEqual(["paper:bench-survey"], facets["paper-identity"]["accepted_source_ids"])
            self.assertEqual(["req-current-fee"], facets["paper-identity"]["blocking_request_ids"])
            optional = payload["manifest"]["optional_facets"][0]
            self.assertEqual("implementation-scope", optional["facet_id"])
            self.assertEqual([], optional["accepted_source_ids"])
            self.assertEqual([], optional["blocking_request_ids"])

            code, payload, stderr = self.run_coverage_json(
                coverage,
                target,
                "set-facet",
                "--slug",
                "which-benchmarks",
                "--facet-id",
                "paper-identity",
                "--clear-blocking-request-ids",
            )

            self.assertEqual(0, code, stderr)
            facets = {facet["facet_id"]: facet for facet in payload["manifest"]["required_facets"]}
            self.assertEqual(["paper:bench-survey"], facets["paper-identity"]["accepted_source_ids"])
            self.assertEqual([], facets["paper-identity"]["blocking_request_ids"])

    def test_set_facet_rejects_unknown_source_and_unlinked_request(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            target = self.init_workspace(root)
            self.seed_source_request(target)
            template = self.write_template(root)
            self.run_coverage_json(coverage, target, "init", "--slug", "which-benchmarks", "--template", str(template))

            code, payload, _ = self.run_coverage_json(
                coverage,
                target,
                "set-facet",
                "--slug",
                "which-benchmarks",
                "--facet-id",
                "paper-identity",
                "--accepted-source-id",
                "paper:missing",
            )
            self.assertEqual(2, code)
            self.assertEqual("SOURCE_UNKNOWN", payload["error_code"])

            requests = target / "sources" / "source-requests.jsonl"
            record = json.loads(requests.read_text(encoding="utf-8"))
            record["question_slugs"] = ["needs-current-fee"]
            requests.write_text(json.dumps(record) + "\n", encoding="utf-8")
            code, payload, _ = self.run_coverage_json(
                coverage,
                target,
                "set-facet",
                "--slug",
                "which-benchmarks",
                "--facet-id",
                "paper-identity",
                "--blocking-request-id",
                "req-current-fee",
            )
            self.assertEqual(2, code)
            self.assertEqual("REQUEST_NOT_LINKED", payload["error_code"])

    def set_facet_workspace(self, root: Path, records: list[dict[str, Any]]) -> tuple[Any, Path]:
        coverage = self.load_coverage()
        target = self.init_workspace(root)
        self.seed_manifest_source(target)
        self.seed_source_requests(target, records)
        template = self.write_template(root)
        code, _, stderr = self.run_coverage_json(
            coverage,
            target,
            "init",
            "--slug",
            "which-benchmarks",
            "--template",
            str(template),
        )
        self.assertEqual(0, code, stderr)
        return coverage, target

    def test_set_facet_backfills_facet_scope_and_reruns_as_a_no_op(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            coverage, target = self.set_facet_workspace(
                root,
                [
                    self.source_request_record("req-current-fee"),
                    self.source_request_record("req-candidate", scope={"candidate": "acme-widget"}),
                ],
            )

            code, payload, stderr = self.run_coverage_json(
                coverage,
                target,
                "set-facet",
                "--slug",
                "which-benchmarks",
                "--facet-id",
                "paper-identity",
                "--blocking-request-id",
                "req-current-fee",
                "--blocking-request-id",
                "req-candidate",
            )

            self.assertEqual(0, code, stderr)
            self.assertEqual(
                ["req-current-fee", "req-candidate"],
                payload["scope_backfilled_request_ids"],
            )
            records = self.read_source_requests(target)
            self.assertEqual({"facet_id": "paper-identity"}, records["req-current-fee"]["scope"])
            # Other declared scope keys survive the back-fill verbatim.
            self.assertEqual(
                {"candidate": "acme-widget", "facet_id": "paper-identity"},
                records["req-candidate"]["scope"],
            )
            for record in records.values():
                self.assertNotEqual("2026-06-29T00:00:00Z", record["updated_at"])
                self.assertEqual("2026-06-29T00:00:00Z", record["created_at"])
                self.assertEqual("open", record["status"])

            after_backfill = self.requests_path(target).read_bytes()
            code, payload, stderr = self.run_coverage_json(
                coverage,
                target,
                "set-facet",
                "--slug",
                "which-benchmarks",
                "--facet-id",
                "paper-identity",
                "--blocking-request-id",
                "req-current-fee",
                "--blocking-request-id",
                "req-candidate",
            )

            self.assertEqual(0, code, stderr)
            self.assertEqual([], payload["scope_backfilled_request_ids"])
            self.assertEqual(after_backfill, self.requests_path(target).read_bytes())

    def test_set_facet_clear_blocking_request_ids_leaves_request_scope_intact(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            coverage, target = self.set_facet_workspace(root, [self.source_request_record()])

            self.run_coverage_json(
                coverage,
                target,
                "set-facet",
                "--slug",
                "which-benchmarks",
                "--facet-id",
                "paper-identity",
                "--blocking-request-id",
                "req-current-fee",
            )
            after_backfill = self.requests_path(target).read_bytes()

            code, payload, stderr = self.run_coverage_json(
                coverage,
                target,
                "set-facet",
                "--slug",
                "which-benchmarks",
                "--facet-id",
                "paper-identity",
                "--clear-blocking-request-ids",
            )

            self.assertEqual(0, code, stderr)
            self.assertEqual([], payload["manifest"]["required_facets"][0]["blocking_request_ids"])
            self.assertEqual([], payload["scope_backfilled_request_ids"])
            # Unlinking drops the manifest link only; the request still states what satisfies it.
            self.assertEqual(after_backfill, self.requests_path(target).read_bytes())
            self.assertEqual(
                {"facet_id": "paper-identity"},
                self.read_source_requests(target)["req-current-fee"]["scope"],
            )

    def test_set_facet_refuses_request_scoped_to_a_different_facet_before_writing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            coverage, target = self.set_facet_workspace(
                root,
                [self.source_request_record(scope={"facet_id": "implementation-scope"})],
            )
            manifest_before = self.manifest_path(target).read_bytes()
            requests_before = self.requests_path(target).read_bytes()

            code, payload, _ = self.run_coverage_json(
                coverage,
                target,
                "set-facet",
                "--slug",
                "which-benchmarks",
                "--facet-id",
                "paper-identity",
                "--accepted-source-id",
                "paper:bench-survey",
                "--blocking-request-id",
                "req-current-fee",
            )

            self.assertEqual(2, code)
            self.assertEqual("FACET_SCOPE_CONFLICT", payload["error_code"])
            self.assertIn("req-current-fee", payload["message"])
            self.assertIn("implementation-scope", payload["message"])
            self.assertIn("paper-identity", payload["message"])
            self.assertEqual(
                {
                    "request_id": "req-current-fee",
                    "declared_facet_id": "implementation-scope",
                    "facet_id": "paper-identity",
                },
                payload["details"],
            )
            # The refusal precedes the facet write, so neither file moved.
            self.assertEqual(manifest_before, self.manifest_path(target).read_bytes())
            self.assertEqual(requests_before, self.requests_path(target).read_bytes())

    def test_set_facet_refuses_when_a_duplicate_record_declares_another_facet(self):
        """The pre-check must scan every record, not just the first per id.

        The store is append-only and nothing rejects a duplicate id on read. If the
        pre-check stopped at the first copy, a later copy declaring a different facet
        would be caught only by the back-fill — after the manifest write, leaving the
        half-applied state the §2.5 sequencing exists to prevent.
        """
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            coverage, target = self.set_facet_workspace(
                root,
                [
                    self.source_request_record(),
                    self.source_request_record(scope={"facet_id": "implementation-scope"}),
                ],
            )
            manifest_before = self.manifest_path(target).read_bytes()
            requests_before = self.requests_path(target).read_bytes()

            code, payload, _ = self.run_coverage_json(
                coverage,
                target,
                "set-facet",
                "--slug",
                "which-benchmarks",
                "--facet-id",
                "paper-identity",
                "--accepted-source-id",
                "paper:bench-survey",
                "--blocking-request-id",
                "req-current-fee",
            )

            self.assertEqual(2, code)
            self.assertEqual("FACET_SCOPE_CONFLICT", payload["error_code"])
            self.assertIn("implementation-scope", payload["message"])
            # Refused before the facet write, so neither file moved — the conflict is
            # not reported as one discovered after a partial write.
            self.assertNotIn("failed_step", payload.get("details", {}))
            self.assertEqual(manifest_before, self.manifest_path(target).read_bytes())
            self.assertEqual(requests_before, self.requests_path(target).read_bytes())

    def test_set_facet_scopes_the_first_record_when_a_later_duplicate_is_scoped(self):
        """A scoped duplicate must not excuse the record readers actually use.

        `load_requests` preserves file order and the first match wins for readers like
        `source_requests.run_fulfill`. If a later duplicate carrying the facet made the
        id look already-scoped, the back-fill would be skipped and the *effective*
        record left unscoped — with set-facet reporting success.
        """
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            coverage, target = self.set_facet_workspace(
                root,
                [
                    self.source_request_record(),
                    self.source_request_record(scope={"facet_id": "paper-identity"}),
                ],
            )

            code, payload, stderr = self.run_coverage_json(
                coverage,
                target,
                "set-facet",
                "--slug",
                "which-benchmarks",
                "--facet-id",
                "paper-identity",
                "--accepted-source-id",
                "paper:bench-survey",
                "--blocking-request-id",
                "req-current-fee",
            )

            self.assertEqual(0, code, stderr)
            self.assertEqual(["req-current-fee"], payload["scope_backfilled_request_ids"])
            records = [
                json.loads(line)
                for line in self.requests_path(target).read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            # Every copy carries the facet, so no reader can see an unscoped one.
            self.assertEqual(2, len(records))
            for record in records:
                self.assertEqual("paper-identity", record["scope"]["facet_id"])

    def test_set_facet_accepts_request_already_scoped_to_the_same_facet(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            coverage, target = self.set_facet_workspace(
                root,
                [
                    self.source_request_record(
                        scope={"facet_id": "paper-identity", "candidate": "acme-widget"},
                    )
                ],
            )
            requests_before = self.requests_path(target).read_bytes()

            code, payload, stderr = self.run_coverage_json(
                coverage,
                target,
                "set-facet",
                "--slug",
                "which-benchmarks",
                "--facet-id",
                "paper-identity",
                "--blocking-request-id",
                "req-current-fee",
            )

            self.assertEqual(0, code, stderr)
            self.assertEqual(
                ["req-current-fee"],
                payload["manifest"]["required_facets"][0]["blocking_request_ids"],
            )
            self.assertEqual([], payload["scope_backfilled_request_ids"])
            # Agreement needs no write: the request record is untouched, byte for byte.
            self.assertEqual(requests_before, self.requests_path(target).read_bytes())

    def test_set_facet_names_the_backfill_when_only_that_step_fails(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            coverage, target = self.set_facet_workspace(root, [self.source_request_record()])
            requests_before = self.requests_path(target).read_bytes()

            def refuse(*_args, **_kwargs):
                raise OSError("simulated requests store write failure")

            original = coverage.backfill_facet_scope
            coverage.backfill_facet_scope = refuse
            try:
                code, payload, _ = self.run_coverage_json(
                    coverage,
                    target,
                    "set-facet",
                    "--slug",
                    "which-benchmarks",
                    "--facet-id",
                    "paper-identity",
                    "--blocking-request-id",
                    "req-current-fee",
                )
            finally:
                coverage.backfill_facet_scope = original

            self.assertEqual(2, code)
            self.assertEqual("request_scope_backfill", payload["details"]["failed_step"])
            self.assertEqual(["req-current-fee"], payload["details"]["request_ids"])
            self.assertIn("back-filling scope.facet_id", payload["message"])
            self.assertIn("simulated requests store write failure", payload["message"])
            self.assertIn("rerun the same set-facet command", payload["remediation"])
            self.assertEqual(requests_before, self.requests_path(target).read_bytes())

            # Step 2 already landed, which is exactly why the refusal says a rerun converges.
            manifest = yaml.safe_load(self.manifest_path(target).read_text(encoding="utf-8"))
            self.assertEqual(
                ["req-current-fee"],
                manifest["required_facets"][0]["blocking_request_ids"],
            )

            code, payload, stderr = self.run_coverage_json(
                coverage,
                target,
                "set-facet",
                "--slug",
                "which-benchmarks",
                "--facet-id",
                "paper-identity",
                "--blocking-request-id",
                "req-current-fee",
            )
            self.assertEqual(0, code, stderr)
            self.assertEqual(["req-current-fee"], payload["scope_backfilled_request_ids"])
            self.assertEqual(
                {"facet_id": "paper-identity"},
                self.read_source_requests(target)["req-current-fee"]["scope"],
            )

    def test_set_facet_leaves_requests_untouched_when_the_facet_write_is_refused(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            coverage, target = self.set_facet_workspace(root, [self.source_request_record()])
            manifest_before = self.manifest_path(target).read_bytes()
            requests_before = self.requests_path(target).read_bytes()

            code, payload, _ = self.run_coverage_json(
                coverage,
                target,
                "set-facet",
                "--slug",
                "which-benchmarks",
                "--facet-id",
                "no-such-facet",
                "--blocking-request-id",
                "req-current-fee",
            )
            self.assertEqual(2, code)
            self.assertEqual("COVERAGE_FACET_UNKNOWN", payload["error_code"])
            self.assertEqual(manifest_before, self.manifest_path(target).read_bytes())
            self.assertEqual(requests_before, self.requests_path(target).read_bytes())

            code, payload, _ = self.run_coverage_json(
                coverage,
                target,
                "set-facet",
                "--slug",
                "which-benchmarks",
                "--facet-id",
                "paper-identity",
                "--accepted-source-id",
                "paper:missing",
                "--blocking-request-id",
                "req-current-fee",
            )
            self.assertEqual(2, code)
            self.assertEqual("SOURCE_UNKNOWN", payload["error_code"])
            self.assertEqual(manifest_before, self.manifest_path(target).read_bytes())
            self.assertEqual(requests_before, self.requests_path(target).read_bytes())

    def test_evaluate_blocks_failed_required_facet_even_when_optional_passes(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            target = self.init_workspace(root)
            self.seed_manifest_source(target)
            template = self.write_template(root)
            self.run_coverage_json(coverage, target, "init", "--slug", "which-benchmarks", "--template", str(template))
            self.run_coverage_json(
                coverage,
                target,
                "set-facet",
                "--slug",
                "which-benchmarks",
                "--facet-id",
                "implementation-scope",
                "--accepted-source-id",
                "paper:bench-survey",
            )

            code, payload, stderr = self.run_coverage_json(coverage, target, "evaluate", "--slug", "which-benchmarks")

            self.assertEqual(0, code, stderr)
            self.assertEqual("blocked", payload["manifest"]["coverage_verdict"])
            required = payload["manifest"]["required_facets"][0]
            optional = payload["manifest"]["optional_facets"][0]
            self.assertEqual("blocked", required["facet_verdict"])
            self.assertEqual("pass", optional["facet_verdict"])

    def test_evaluate_blocks_required_facet_when_accepted_official_source_is_unusable(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            source_id = self.seed_unusable_vendor_source(target)

            code, payload, stderr = self.run_coverage_json(
                coverage,
                target,
                "evaluate",
                "--slug",
                "vendor-product-spec",
            )

            self.assertEqual(0, code, stderr)
            self.assertEqual("blocked", payload["coverage_verdict"])
            self.assertEqual("blocked", payload["manifest"]["required_facets"][0]["facet_verdict"])
            policy_results = payload["policy_results"]["facets"][0]["policy_results"]
            self.assertEqual(["fail", "fail", "fail"], [result["verdict"] for result in policy_results])
            reason_text = "\n".join(reason for result in policy_results for reason in result["reasons"])
            self.assertIn(source_id, reason_text)
            self.assertIn("delivery_failure_code:official_error_page", reason_text)

    def test_evaluate_blocks_required_current_legal_facet_without_date_metadata(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            source_id = "web:seg-social-current"
            manifest = target / "sources" / "manifest.jsonl"
            manifest.parent.mkdir(parents=True, exist_ok=True)
            manifest.write_text(
                json.dumps(
                    {
                        "id": source_id,
                        "kind": "html",
                        "raw_paths": ["raw/web/seg-social-current.html"],
                        "status": "normalized",
                        "detected_at": "2026-07-04T12:00:00Z",
                        "provenance": {
                            "origin_url": "https://seg-social.example/cuota-reducida",
                            "retrieved_at": "2026-07-04T12:00:00Z",
                            "publisher": "Seguridad Social",
                            "jurisdiction": "ES",
                        },
                    },
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
            )
            (target / "raw/web/seg-social-current.html").write_text("<p>Official current fee observation.</p>\n")
            normalize_html_fixture(target, json.loads(manifest.read_text()))
            candidates = target / "sources" / "discovery" / "candidates.jsonl"
            candidates.parent.mkdir(parents=True, exist_ok=True)
            candidates.write_text(
                json.dumps(
                    {
                        "candidate_id": "cand-seg-social-current",
                        "url": "https://seg-social.example/cuota-reducida",
                        "source_type": "official_legal",
                        "trust_tier": "official_primary",
                        "official_source": True,
                        "status": "selected",
                    },
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
            )
            coverage_doc = {
                "schema_version": "1.0",
                "question_slug": "needs-current-fee",
                "created_at": "2026-07-04T12:00:00Z",
                "updated_at": "2026-07-04T12:00:00Z",
                "coverage_profile": "madrid-high-stakes",
                "coverage_verdict": "pending",
                "required_facets": [
                    {
                        "facet_id": "current-fee",
                        "description": "Current official social security fee.",
                        "required": True,
                        "evidence_path": "legal_current_figure",
                        "source_policy": "official_primary",
                        "freshness_policy": "current_legal_figure",
                        "identity_policy": "origin_url_matches_candidate",
                        "min_sources": 1,
                        "accepted_source_ids": [source_id],
                        "blocking_request_ids": [],
                        "facet_verdict": "pending",
                    }
                ],
                "optional_facets": [],
            }
            path = self.manifest_path(target, "needs-current-fee")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(yaml.safe_dump(coverage_doc, sort_keys=False), encoding="utf-8")

            code, payload, stderr = self.run_coverage_json(coverage, target, "evaluate", "--slug", "needs-current-fee")

            self.assertEqual(0, code, stderr)
            self.assertEqual("blocked", payload["coverage_verdict"])
            self.assertEqual("blocked", payload["manifest"]["required_facets"][0]["facet_verdict"])
            reason_text = "\n".join(
                reason
                for result in payload["policy_results"]["facets"][0]["policy_results"]
                for reason in result["reasons"]
            )
            self.assertIn("date_metadata", reason_text)

    def test_evaluate_official_guidance_uses_official_policies_not_citation_identity(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            source_id = "web:fire-risk-guidance"
            manifest = target / "sources" / "manifest.jsonl"
            manifest.parent.mkdir(parents=True, exist_ok=True)
            manifest.write_text(
                json.dumps(
                    {
                        "id": source_id,
                        "kind": "html",
                        "raw_paths": ["raw/web/fire-risk-guidance.html"],
                        "status": "normalized",
                        "detected_at": "2026-07-04T12:00:00Z",
                        "provenance": {
                            "origin_url": "https://usfa.fema.gov/fire-risk-guidance",
                            "retrieved_at": "2026-07-04T12:00:00Z",
                        },
                    },
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
            )
            (target / "raw/web/fire-risk-guidance.html").write_text("<p>Retained fire risk guidance.</p>\n")
            normalize_html_fixture(target, json.loads(manifest.read_text()))
            jurisdictions = target / "sources" / "jurisdictions.yml"
            jurisdictions.write_text(
                yaml.safe_dump(
                    {
                        "jurisdiction_profiles": [
                            {
                                "jurisdiction_id": "public-safety-authorities",
                                "name": "Public safety authorities",
                                "official_domains": ["usfa.fema.gov"],
                                "blocked_domains": [],
                            }
                        ]
                    },
                    sort_keys=False,
                ),
                encoding="utf-8",
            )
            coverage_doc = {
                "schema_version": "1.0",
                "question_slug": "official-guidance",
                "created_at": "2026-07-04T12:00:00Z",
                "updated_at": "2026-07-04T12:00:00Z",
                "coverage_profile": "generic-official-guidance",
                "coverage_verdict": "pending",
                "required_facets": [
                    {
                        "facet_id": "fire-risk-guidance",
                        "description": "Official response-agency fire-risk guidance.",
                        "required": True,
                        "evidence_path": "official_guidance",
                        "source_policy": "primary_or_official",
                        "freshness_policy": "no_staleness_check",
                        "identity_policy": "official_domain_match",
                        "min_sources": 1,
                        "accepted_source_ids": [source_id],
                        "blocking_request_ids": [],
                        "facet_verdict": "pending",
                    }
                ],
                "optional_facets": [],
            }
            path = self.manifest_path(target, "official-guidance")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(yaml.safe_dump(coverage_doc, sort_keys=False), encoding="utf-8")

            code, payload, stderr = self.run_coverage_json(coverage, target, "evaluate", "--slug", "official-guidance")

        self.assertEqual(0, code, stderr)
        self.assertEqual("pass", payload["coverage_verdict"])
        policies = payload["policy_results"]["facets"][0]["policy_results"]
        self.assertEqual(["pass", "pass", "pass"], [policy["verdict"] for policy in policies])
        self.assertNotIn("citation_id_resolves", [policy["policy"] for policy in policies])

    def test_slug_and_coverage_dir_safety_reject_path_like_values(self):
        coverage = self.load_coverage()
        bad_slugs = ("nested/question", "..", "https://example.test/question", r"C:\tmp\question")
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.init_workspace(Path(tmpdir))
            for slug in bad_slugs:
                with self.subTest(slug=slug):
                    code, payload, _ = self.run_coverage_json(coverage, target, "init", "--slug", slug)
                    self.assertEqual(2, code)
                    self.assertEqual("SLUG_INVALID", payload["error_code"])

            config_path = target / "research.yml"
            config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
            config["sources"]["coverage_dir"] = "../coverage"
            config_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")

            code, payload, _ = self.run_coverage_json(coverage, target, "init", "--slug", "which-benchmarks")
            self.assertEqual(2, code)
            self.assertEqual("CONFIG_INVALID", payload["error_code"])


class PackPolicyRuleCoverageTests(unittest.TestCase):
    """A rule-backed pack policy moves facet and coverage verdicts by itself.

    The rollup already blocks a required facet on a failing policy result, so these cases
    assert plumbing rather than new arithmetic: the slug reaches the evaluator, the rule
    verdict reaches the rollup, and a declaration this workspace cannot parse refuses the
    command instead of quietly leaving the policy at manual review.
    """

    SLUG = "needs-quote-evidence"

    def load_coverage(self):
        return load_script_module("research_coverage_manifest_pack_rules", COVERAGE_SCRIPT_PATH)

    def init_workspace(self, root: Path) -> Path:
        root.mkdir(parents=True, exist_ok=True)
        target = root / "pack-rule-coverage-workspace"
        profile = yaml.safe_load(PROFILE_FIXTURE_PATH.read_text(encoding="utf-8"))
        profile["workspace_init"]["target_path"] = str(target)
        profile["workspace_init"].pop("questions", None)
        profile_path = root / "profile.yml"
        profile_path.write_text(yaml.safe_dump(profile, sort_keys=False), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            code = INIT.main(["--profile", str(profile_path)])
        self.assertEqual(0, int(code or 0))
        return target

    def run_evaluate(self, coverage: Any, target: Path) -> tuple[int, dict[str, Any], str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = coverage.main(
                ["--project-root", str(target), "evaluate", "--slug", self.SLUG, "--format", "json"]
            )
        raw = stdout.getvalue() if stdout.getvalue().strip() else stderr.getvalue()
        return int(code or 0), json.loads(raw), stderr.getvalue()

    def prepare(
        self,
        root: Path,
        *,
        age_hours: float,
        rules: dict[str, Any] | None,
        sku: str | None = CANDIDATE_SKU,
        structured_view: str = "bound",
        question_metadata: dict[str, Any] | None = None,
        conditional_review: bool = False,
    ) -> Path:
        target = self.init_workspace(root)
        declare_pack(target, rules=rules, human_gated=True if conditional_review else None)
        metadata = (
            {"candidate_sku": CANDIDATE_SKU}
            if question_metadata is None and not conditional_review
            else question_metadata
        )
        report = intake_question(
            target,
            self.SLUG,
            question="What does the supplier quote for B0ABC12345?",
            metadata=metadata,
        )
        self.assertEqual(1, report["counts"]["created"])
        self.assertEqual(0, report["created"][0]["item_index"])
        source_id = deliver_quote(
            target,
            "quote:supplier",
            age_hours=age_hours,
            sku=sku,
            structured_view=structured_view,
        )
        write_coverage_manifest(
            target,
            self.SLUG,
            coverage_manifest_document(self.SLUG, source_ids=[source_id], identity_policy=IDENTITY_POLICY),
        )
        return target

    def identity_result(self, payload: dict[str, Any]) -> dict[str, Any]:
        results = payload["policy_results"]["facets"][0]["policy_results"]
        return next(result for result in results if result["policy"] == IDENTITY_POLICY)

    def test_rule_backed_pack_policies_pass_the_facet_and_the_coverage_verdict(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.prepare(Path(tmpdir), age_hours=2, rules=ALL_RULES)

            code, payload, stderr = self.run_evaluate(coverage, target)

            self.assertEqual(0, code, stderr)
            self.assertEqual("pass", payload["coverage_verdict"])
            self.assertEqual("pass", payload["manifest"]["required_facets"][0]["facet_verdict"])
            results = payload["policy_results"]["facets"][0]["policy_results"]
            self.assertEqual([SOURCE_POLICY, FRESHNESS_POLICY, IDENTITY_POLICY], [r["policy"] for r in results])
            self.assertEqual(["pass", "pass", "pass"], [r["verdict"] for r in results])
            reason_text = "\n".join(reason for result in results for reason in result["reasons"])
            self.assertIn("provenance/retrieved_at", reason_text)
            self.assertIn("max_age allows 48h.", reason_text)
            self.assertIn("record/supplier_quote/sku", reason_text)
            self.assertNotIn("manual_review", json.dumps(payload["policy_results"]))
            # The manifest on disk carries the recomputed verdicts, not just the report.
            written = yaml.safe_load((target / "sources" / "coverage" / f"{self.SLUG}.yml").read_text(encoding="utf-8"))
            self.assertEqual("pass", written["coverage_verdict"])
            self.assertEqual("pass", written["required_facets"][0]["facet_verdict"])

    def test_a_stale_quote_blocks_the_facet_and_the_coverage_verdict(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.prepare(Path(tmpdir), age_hours=50, rules=ALL_RULES)

            code, payload, stderr = self.run_evaluate(coverage, target)

            self.assertEqual(0, code, stderr)
            self.assertEqual("blocked", payload["coverage_verdict"])
            self.assertEqual("blocked", payload["manifest"]["required_facets"][0]["facet_verdict"])
            results = payload["policy_results"]["facets"][0]["policy_results"]
            self.assertEqual(["pass", "fail", "pass"], [r["verdict"] for r in results])
            freshness = next(result for result in results if result["policy"] == FRESHNESS_POLICY)
            self.assertTrue(any(reason.startswith("rule_stale: quote:supplier") for reason in freshness["reasons"]))
            self.assertIn(FRESHNESS_POLICY, freshness["remediation"])

    def test_a_definition_only_pack_policy_still_evaluates_to_manual_review(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.prepare(Path(tmpdir), age_hours=2, rules=PRIMITIVE_RULES_ONLY)

            code, payload, stderr = self.run_evaluate(coverage, target)

            self.assertEqual(0, code, stderr)
            # manual_review never blocks a facet; only a fail does. Coverage still passes.
            self.assertEqual("pass", payload["coverage_verdict"])
            results = payload["policy_results"]["facets"][0]["policy_results"]
            self.assertEqual(["pass", "pass", "manual_review"], [r["verdict"] for r in results])

    def test_supported_intake_metadata_drives_match_mismatch_and_absent_review_rollup(self):
        coverage = self.load_coverage()
        cases = (
            ("match", CANDIDATE_SKU, "pass", "pass", None),
            ("mismatch", "B0DIFFERENT", "fail", "blocked", "rule_value_mismatch"),
            ("eligible terminal absence", None, "manual_review", "pass", "rule_field_absent"),
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            for label, sku, policy_verdict, coverage_verdict, reason_prefix in cases:
                with self.subTest(case=label):
                    target = self.prepare(
                        root / label.replace(" ", "-"),
                        age_hours=2,
                        rules=ALL_RULES_WITH_ABSENCE_REVIEW,
                        sku=sku,
                        question_metadata={"candidate_sku": CANDIDATE_SKU},
                        conditional_review=True,
                    )

                    code, payload, stderr = self.run_evaluate(coverage, target)

                    self.assertEqual(0, code, stderr)
                    identity = self.identity_result(payload)
                    self.assertEqual(policy_verdict, identity["verdict"], identity)
                    self.assertEqual(coverage_verdict, payload["coverage_verdict"])
                    self.assertEqual(
                        coverage_verdict,
                        payload["manifest"]["required_facets"][0]["facet_verdict"],
                    )
                    if reason_prefix is not None:
                        self.assertTrue(
                            identity["reasons"][0].startswith(reason_prefix), identity["reasons"]
                        )
                    frontmatter = yaml.safe_load(
                        (
                            target / "wiki" / "questions" / f"{self.SLUG}.md"
                        ).read_text(encoding="utf-8").split("---\n", 2)[1]
                    )
                    self.assertEqual({"candidate_sku": CANDIDATE_SKU}, frontmatter["metadata"])

    def test_optional_facet_retains_conditional_review_without_blocking_coverage(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.prepare(
                Path(tmpdir),
                age_hours=2,
                rules=ALL_RULES_WITH_ABSENCE_REVIEW,
                sku=None,
                question_metadata={"candidate_sku": CANDIDATE_SKU},
                conditional_review=True,
            )
            manifest_path = target / "sources" / "coverage" / f"{self.SLUG}.yml"
            document = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
            optional = document["required_facets"].pop()
            optional["required"] = False
            optional["facet_id"] = "optional-supplier-quote"
            document["optional_facets"].append(optional)
            write_coverage_manifest(target, self.SLUG, document)

            code, payload, stderr = self.run_evaluate(coverage, target)

        self.assertEqual(0, code, stderr)
        self.assertEqual("pending", payload["coverage_verdict"])
        self.assertEqual([], payload["manifest"]["required_facets"])
        self.assertEqual("pass", payload["manifest"]["optional_facets"][0]["facet_verdict"])
        identity = self.identity_result(payload)
        self.assertEqual("manual_review", identity["verdict"])
        self.assertTrue(identity["reasons"][0].startswith("rule_field_absent"))

    def test_supported_intake_metadata_pointer_escapes_resolve_slash_and_tilde_keys(self):
        coverage = self.load_coverage()
        cases = (
            ("slash", "metadata/a~1b", {"a/b": CANDIDATE_SKU}),
            ("tilde", "metadata/a~0b", {"a~b": CANDIDATE_SKU}),
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            for label, question_field, metadata in cases:
                with self.subTest(case=label):
                    rules = json.loads(json.dumps(ALL_RULES_WITH_ABSENCE_REVIEW))
                    rules[IDENTITY_POLICY]["all_of"][0]["equals"][
                        "question_field"
                    ] = question_field
                    target = self.prepare(
                        root / label,
                        age_hours=2,
                        rules=rules,
                        question_metadata=metadata,
                        conditional_review=True,
                    )

                    code, payload, stderr = self.run_evaluate(coverage, target)

                    self.assertEqual(0, code, stderr)
                    identity = self.identity_result(payload)
                    self.assertEqual("pass", identity["verdict"], identity)
                    self.assertIn(f"question/{question_field}", "\n".join(identity["reasons"]))
                    frontmatter = yaml.safe_load(
                        (
                            target / "wiki" / "questions" / f"{self.SLUG}.md"
                        ).read_text(encoding="utf-8").split("---\n", 2)[1]
                    )
                    self.assertEqual(metadata, frontmatter["metadata"])

    def test_absence_review_never_masks_missing_or_corrupt_evidence_or_question_metadata(self):
        coverage = self.load_coverage()
        cases = (
            ("missing structured view", "absent", {"candidate_sku": CANDIDATE_SKU}, "structured_view_missing"),
            ("corrupt structured view", "corrupt", {"candidate_sku": CANDIDATE_SKU}, "structured_view_corrupt"),
            ("missing question metadata", "bound", {}, "rule_field_unresolved"),
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            for label, structured_view, metadata, reason_prefix in cases:
                with self.subTest(case=label):
                    target = self.prepare(
                        root / label.replace(" ", "-"),
                        age_hours=2,
                        rules=ALL_RULES_WITH_ABSENCE_REVIEW,
                        structured_view=structured_view,
                        question_metadata=metadata or None,
                        conditional_review=True,
                    )

                    code, payload, stderr = self.run_evaluate(coverage, target)

                    self.assertEqual(0, code, stderr)
                    identity = self.identity_result(payload)
                    self.assertEqual("fail", identity["verdict"], identity)
                    self.assertEqual("blocked", payload["coverage_verdict"])
                    self.assertTrue(
                        identity["reasons"][0].startswith(reason_prefix), identity["reasons"]
                    )
                    self.assertNotIn("rule_field_absent", "\n".join(identity["reasons"]))

    def test_evaluate_refuses_a_manifest_that_cannot_be_loaded_and_leaves_it_alone(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.prepare(Path(tmpdir), age_hours=2, rules=ALL_RULES)
            manifest = target / "sources" / "coverage" / f"{self.SLUG}.yml"
            valid = manifest.read_bytes()
            for damage, line in DAMAGED_YAML_LINES.items():
                with self.subTest(damage=damage):
                    manifest.write_bytes(valid + line)

                    code, payload, _ = self.run_evaluate(coverage, target)

                    self.assertEqual(2, code)
                    self.assertEqual("COVERAGE_MANIFEST_INVALID", payload["error_code"])
                    self.assertIn(f"Invalid YAML in {manifest.resolve()}: ", payload["message"])
                    self.assertEqual(valid + line, manifest.read_bytes())

                    summary = coverage.coverage_summary_for_question(
                        target, coverage.load_config(target), self.SLUG, {"coverage_required": True}
                    )
                    self.assertEqual("invalid", summary["coverage_status"])
                    self.assertIsNone(summary["coverage_verdict"])
                    self.assertTrue(summary["coverage_required"])
                    self.assertIn(manifest.name, summary["error"])

    def test_evaluate_passes_a_question_beside_a_manifest_that_cannot_be_loaded(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.prepare(Path(tmpdir), age_hours=2, rules=ALL_RULES)
            manifest = target / "sources" / "coverage" / f"{self.SLUG}.yml"
            other = manifest.with_name("another-question.yml")
            valid = manifest.read_bytes().replace(self.SLUG.encode(), b"another-question")
            for damage, line in DAMAGED_YAML_LINES.items():
                with self.subTest(damage=damage):
                    other.write_bytes(valid + line)

                    code, payload, stderr = self.run_evaluate(coverage, target)

                    self.assertEqual(0, code, stderr)
                    self.assertEqual("pass", payload["coverage_verdict"])
                    self.assertEqual(valid + line, other.read_bytes())

    def test_evaluate_refuses_a_malformed_policy_rules_block_and_writes_nothing(self):
        coverage = self.load_coverage()
        with tempfile.TemporaryDirectory() as tmpdir:
            target = self.prepare(
                Path(tmpdir),
                age_hours=2,
                rules={FRESHNESS_POLICY: {"all_of": [{"max_age": {"field": "provenance/retrieved_at"}}]}},
            )
            manifest = target / "sources" / "coverage" / f"{self.SLUG}.yml"
            before = manifest.read_bytes()

            code, payload, _ = self.run_evaluate(coverage, target)

            self.assertEqual(2, code)
            self.assertEqual("CONFIG_INVALID", payload["error_code"])
            self.assertIn("domain_pack.policy_rules", payload["message"])
            self.assertEqual(before, manifest.read_bytes())


if __name__ == "__main__":
    unittest.main()
