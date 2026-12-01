#!/usr/bin/env python3
"""Create a configured research workspace from the reusable starter."""

from __future__ import annotations

import os

# Refuse before importing any sibling module, which would write its bytecode into the workspace.
if os.name == "nt":
    raise SystemExit(
        "refused (PLATFORM_UNSUPPORTED): EvidenceWiki runs on Linux and macOS; native Windows is not supported."
    )

import argparse
import ast
import copy
import hashlib
import json
import math
import re
import shutil
import stat
import sys
import unicodedata
from collections.abc import Callable
from contextlib import ExitStack, nullcontext
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

try:
    import yaml
except ImportError as exc:  # pragma: no cover - environment guard
    raise SystemExit("PyYAML is required to initialize a research workspace") from exc

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))
# Shared containment definition: refuses a symlink, then requires the
# resolved path to stay inside an already-resolved root. Reused here for the
# init/upgrade *writer* paths so the readers and writers cannot drift.
from _handoff_signature import handoff_secret, sign_handoff
from _orchestration_config import OrchestrationConfigError, orchestration_config, validate_acquisition_exclusivity
from _pack_selection import selection_metadata
from _provider_plugins import ProviderPluginError, registered_ids, require_registration


def safe_registered_ids(phase: str) -> tuple[str, ...]:
    """Return the ids installed registrations supply, ``()`` if enumeration fails.

    Deploying a workspace must not fail because some unrelated installed distribution's
    metadata is unreadable. The fallback only narrows the accepted set, so it can refuse
    a registered id but never admit one.
    """
    try:
        return registered_ids(phase)
    except Exception:  # noqa: BLE001 - a broken environment must not break deployment
        return ()
from _evidence_authority import digest
from _evidence_revision import observe_tree, read_observed_file
from _provider_registry import (
    ACQUISITION_PROVIDER_IDS,
    DISCOVERY_ACCEPTED_IDS,
    DISCOVERY_PROVIDER_IDS,
    ProviderListError,
    ProviderNotRegisteredError,
    validate_provider_ids,
)
from _record_artifacts import exact_object
from _script_errors import error_envelope, remediation_for
from _usage_materialization import EvidenceInvalid, file_digest, publish_file, remove_file
from _workspace_locks import LockUnavailableError, workspace_lock, workspace_lock_contended
from _workspace_module_loader import load_workspace_module
from source_inventory import is_contained_nonsymlink

REQUIRED_STARTER_FILES = (
    "research.yml",
    "workspace-system.yml",
    "AGENTS.md",
    "index.md",
    "log.md",
)
EXCLUDED_NAMES = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".DS_Store",
}
EXCLUDED_SUFFIXES = {".pyc", ".pyo"}
PROFILE_ROOT_KEY = "workspace_init"
PROFILE_SCHEMA_VERSION = "0.1"
SUPPORTED_WORKSPACE_SCHEMA_VERSIONS = ("0.1",)
SUPPORTED_RESEARCH_YML_CONTRACTS = ("0.1",)
PROFILE_CONFIG_SECTIONS = (
    "raw",
    "sources",
    "wiki",
    "taxonomy",
    "ingest",
    "run",
    "lint",
    "outputs",
    "integrations",
    "computation",
    "strict_evidence",
    "evidence_trust",
    "orchestration",
)
ALLOWED_PACK_FILE_SUFFIXES = {".csv", ".json", ".md", ".txt", ".yaml", ".yml"}
FORBIDDEN_PACK_PATH_CHARACTERS = '<>:"|?*\\'
WINDOWS_RESERVED_PACK_NAMES = {
    "aux",
    "con",
    "nul",
    "prn",
    *(f"com{index}" for index in range(1, 10)),
    *(f"lpt{index}" for index in range(1, 10)),
}
PROFILE_ALLOWED_KEYS = frozenset(
    (
        "schema_version",
        "target_path",
        "project",
        "domain_guidance",
        "domain_pack",
        "initial_sources",
        "existing_wiki_path",
        "claim_strictness",
        "questions",
        "questions_asked",
        "inferred_answers",
        "validation",
        "assumptions",
        "skipped_decisions",
        "next_actions",
        *PROFILE_CONFIG_SECTIONS,
        "research_yml",
        "init_report",
        "handoff",
        "frozen_requirements",
    )
)
PROFILE_REQUIRED_PROJECT_FIELDS = ("name", "description", "owner_goal", "language")
PROFILE_PROJECT_FIELDS = frozenset(PROFILE_REQUIRED_PROJECT_FIELDS)
PROFILE_RAW_FIELDS = frozenset(("immutable", "source_roots"))
PROFILE_INGEST_FIELDS = frozenset(
    ("source_note_required", "claim_extraction", "ask_before_large_wiki_update", "large_update_page_threshold", "update_log")
)
PROFILE_OUTPUT_FIELDS = frozenset(("default_dir", "supported_formats"))
PROFILE_CLAIM_STRICTNESS_VALUES = ("none", "source_notes", "structured_claims")
PROFILE_DOMAIN_GUIDANCE_MODES = ("none", "domain_pack", "project_local", "deferred")
QUESTION_WIKI_DIR = "questions"
QUESTION_DEFAULT_PRIORITY = "medium"
QUESTION_DEFAULT_ORIGIN = "parent_agent"
QUESTION_PRIORITIES = ("high", "medium", "low")
SEED_QUESTION_ITEM_KEYS = frozenset(("id", "question", "text", "priority", "origin"))
QUESTION_PAGE_DEFAULT_INTRO = "Seeded during workspace initialization."
# Frontmatter keys emitted by render_question_page. Kept explicit so intake
# tooling can verify config-required fields are covered before writing pages.
QUESTION_PAGE_FRONTMATTER_KEYS = (
    "type",
    "created",
    "updated",
    "status",
    "priority",
    "origin",
    "source_ids",
    "summary",
    "question",
)
# Optional keys the renderer understands but does not emit for every question.
# Intake config validation uses this separately from the always-emitted tuple so
# a type-specific required field can require metadata without pretending the
# global, every-page frontmatter contract is satisfied conditionally.
QUESTION_PAGE_CONDITIONAL_FRONTMATTER_KEYS = ("metadata",)
PROJECT_LOCAL_GUIDANCE_DEFAULT_PATH = "docs/project-domain-guidance.md"
PROJECT_LOCAL_GUIDANCE_LIST_FIELDS = (
    "extraction_targets",
    "source_priorities",
    "claim_types",
    "output_scaffolds",
    "filing_rules",
)
PROJECT_LOCAL_GUIDANCE_OPTIONAL_LIST_FIELDS = ("promotion_notes",)
PROJECT_LOCAL_GUIDANCE_FIELDS = frozenset(
    ("mode", "rationale", "path", "scope")
    + PROJECT_LOCAL_GUIDANCE_LIST_FIELDS
    + PROJECT_LOCAL_GUIDANCE_OPTIONAL_LIST_FIELDS
)
INIT_REPORT_DEFAULT_PATH = "docs/workspace-init-report.md"
INIT_REPORT_FIELDS = frozenset(("path",))
HANDOFF_FIELDS = ("task_id", "requested_by", "chain_run_id")
RUN_BUDGET_FIELDS = (
    "max_questions_per_run",
    "max_source_requests_per_run",
    "max_releases_per_run",
    "max_open_questions_total",
    "max_intake_per_hour",
    "max_mcp_intake_batch_questions",
    "max_discovery_results_per_run",
    "max_academic_provider_requests_per_run",
    "max_manual_url_deliveries_per_run",
    "claim_staleness_hours",
)
DEFAULT_RELEASES_PER_QUESTION = 3
VALIDATION_FIELDS = frozenset(("commands", "results"))
VALIDATION_RESULT_FIELDS = frozenset(("command", "status", "summary"))
VALIDATION_STATUSES = ("pending", "passed", "failed", "blocked", "not_run")
DEFAULT_VALIDATION_COMMANDS = (
    "python3 scripts/smoke_validate_workspace.py --format text",
    "python3 scripts/source_inventory.py --dry-run --report",
    "python3 scripts/normalize_sources.py --all --dry-run",
    "python3 scripts/lint.py --format text",
)
CODEBASE_ANALYSIS_DEFAULT_OUTPUT_DIR = "sources/code_wikis"
ACQUISITION_ALLOWED_PROVIDERS = ACQUISITION_PROVIDER_IDS
DISCOVERY_ALLOWED_PROVIDERS = DISCOVERY_ACCEPTED_IDS
ACQUISITION_DEFAULT_TARGET_ROOT = "raw/papers"
OUTPUT_SUPPORTED_FORMATS = ("markdown", "marp", "csv", "json", "presentation_outline")
SOURCE_LIFECYCLE_STATUSES = (
    "discovered",
    "normalized",
    "noted",
    "integrated",
    "deferred",
    "superseded",
    "rejected",
)
WINDOWS_RESERVED_PATH_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{number}" for number in range(1, 10)),
    *(f"LPT{number}" for number in range(1, 10)),
}
RESTRICTIVE_FILE_MODE = 0o600
RESTRICTIVE_DIR_MODE = 0o700
DOMAIN_PACK_STATE_RELATIVE = Path("domain-packs/.evidence-wiki-state.yml")
DOMAIN_PACK_TRANSACTION_RELATIVE = Path("domain-packs/.evidence-wiki-transaction.yml")
DOMAIN_PACK_LIFECYCLE_ERROR_CODES = frozenset(
    {
        "DOMAIN_PACK_INVALID",
        "DOMAIN_PACK_UNTRACKED",
        "DOMAIN_PACK_REFRESH_CONFLICT",
        "DOMAIN_PACK_STATE_INVALID",
        "DOMAIN_PACK_TRANSACTION_INCOMPLETE",
        "DOMAIN_PACK_WRITE_FAILED",
    }
)
FORBIDDEN_CODEBASE_AUTOMATION_KEYS = (
    "hooks",
    "install_hooks",
    "auto_commit",
    "auto_add",
    "background_agent",
    "background_agents",
    "background_automation",
    "background_sync",
    "auto_sync",
)
FORBIDDEN_ACQUISITION_AUTOMATION_KEYS = (
    "hooks",
    "install_hooks",
    "auto_commit",
    "auto_add",
    "auto_fetch",
    "auto_download",
    "background_agent",
    "background_agents",
    "background_automation",
    "background_sync",
    "auto_sync",
)
FORBIDDEN_GIT_AUTOMATION_KEYS = (
    "hooks",
    "install_hooks",
    "auto_commit",
    "auto_add",
    "background_agent",
    "background_agents",
    "background_automation",
    "auto_sync",
)
DEFAULT_SECTION_DESCRIPTIONS = {
    "sources": "Source notes that summarize and cite normalized source records.",
    "entities": "Organizations, people, projects, tools, labs, or other named things.",
    "concepts": "Reusable ideas, definitions, taxonomies, and conceptual distinctions.",
    "methods": "Techniques, workflows, algorithms, or research methods.",
    "systems": "Concrete systems, implementations, products, or architectures.",
    "benchmarks": "Evaluation suites, tasks, leaderboards, and scoring protocols.",
    "datasets": "Datasets, corpora, test sets, and generated data resources.",
    "claims": "Structured evidence statements extracted from sources.",
    "synthesis": "Cross-source maps, comparisons, literature reviews, and summaries.",
    "questions": "Open questions, research gaps, and planned investigations.",
    "decisions": "Decision records about project direction or implementation choices.",
    "outputs": "Reusable generated artifacts such as reports, decks, tables, and exports.",
}


@dataclass(frozen=True)
class InitOptions:
    starter_root: Path
    target: Path
    project_name: str
    project_description: str
    owner_goal: str
    language: str
    domain_pack: str | None
    profile_path: Path | None
    profile: dict[str, Any]
    dry_run: bool
    force: bool
    scope_root: Path | None = None
    discovery_providers: tuple[str, ...] | None = None
    acquisition_providers: tuple[str, ...] | None = None


@dataclass(frozen=True)
class DomainPackSelection:
    name: str
    source_path: Path
    target_relative: str
    source_kind: str = "path"


class DomainPackInitFailure(RuntimeError):
    """A bounded lifecycle refusal raised while initialization owns the write."""

    def __init__(
        self,
        error_code: str,
        message: str,
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.remediation = remediation_for(error_code)
        self.details = details or {}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create a research workspace from the reusable starter.")
    parser.add_argument("--target", help="Target workspace path to create.")
    parser.add_argument("--project-name", help="Short stable project name.")
    parser.add_argument("--project-description", help="One-sentence project description.")
    parser.add_argument("--owner-goal", help="Practical goal the workspace should support.")
    parser.add_argument("--language", help="Default language for generated project text.")
    parser.add_argument(
        "--domain-pack",
        help="Optional domain pack name or path. Example: llm-research or /path/to/domain-pack.",
    )
    parser.add_argument(
        "--discovery-provider",
        action="append",
        dest="discovery_providers",
        metavar="ID",
        help=(
            "Explicitly enable a discovery provider. Repeatable; replaces any profile provider list. "
            f"Supported providers: {', '.join(DISCOVERY_PROVIDER_IDS)}."
        ),
    )
    parser.add_argument(
        "--acquisition-provider",
        action="append",
        dest="acquisition_providers",
        metavar="ID",
        help=(
            "Explicitly enable an acquisition provider. Repeatable; replaces any profile provider list. "
            f"Supported providers: {', '.join(ACQUISITION_PROVIDER_IDS)}."
        ),
    )
    parser.add_argument(
        "--profile",
        help="Optional YAML or JSON setup profile produced by research-init.",
    )
    parser.add_argument(
        "--scope-root",
        help="Optional trusted root; when set, --profile and the effective target must resolve under it.",
    )
    parser.add_argument(
        "--starter-root",
        help="Reusable starter root. Defaults to the parent directory of this script.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned actions without creating or modifying files.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow creation inside an existing non-empty target and overwrite starter-managed files.",
    )
    return parser.parse_args(argv)


def default_starter_root() -> Path:
    return Path(__file__).resolve().parents[1]


def load_yaml(path: Path, label: str) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing {label}: {path}")
    try:
        text = path.read_text(encoding="utf-8")
        document = yaml.safe_load(text) or {}
        profile = document.get("workspace_init", {}) if isinstance(document, dict) else {}
        research = profile.get("research_yml", {}) if isinstance(profile, dict) else {}
        if any(isinstance(candidate, dict) and "computation" in candidate for candidate in (document, profile, research)):
            try:
                load_workspace_module(_SCRIPT_DIR, "_computation_contract").validate_yaml(text)
            except ValueError as exc:
                raise SystemExit("Invalid computation declaration: " + str(exc)) from None
    except yaml.YAMLError as exc:
        raise SystemExit(f"Invalid YAML in {path}: {exc}") from exc
    if not isinstance(document, dict):
        raise SystemExit(f"Invalid {label}: {path} must contain a mapping")
    return document


def load_profile(profile_path: Path | None) -> dict[str, Any]:
    if profile_path is None:
        return {}
    document = load_yaml(profile_path, "setup profile")
    if set(document) != {PROFILE_ROOT_KEY}:
        raise SystemExit("setup profile must contain only a workspace_init mapping at the document root")
    profile = document[PROFILE_ROOT_KEY]
    if not isinstance(profile, dict):
        raise SystemExit("setup profile workspace_init must be a mapping")
    validate_profile(profile)
    return profile


def profile_mapping(profile: dict[str, Any], key: str) -> dict[str, Any]:
    value = profile.get(key) or {}
    if not isinstance(value, dict):
        raise SystemExit(f"setup profile {key} must be a mapping")
    return value


def string_value(value: Any, label: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise SystemExit(f"{label} must be a string")
    value = value.strip()
    return value or None


def require_profile_string(mapping: dict[str, Any], key: str, label: str) -> str:
    if key not in mapping:
        raise SystemExit(f"Missing required setup profile field: {label}")
    value = string_value(mapping.get(key), f"setup profile {label}")
    if value is None:
        raise SystemExit(f"Missing required setup profile field: {label}")
    return value


def require_profile_mapping(mapping: dict[str, Any], key: str, label: str) -> dict[str, Any]:
    if key not in mapping:
        raise SystemExit(f"Missing required setup profile field: {label}")
    value = mapping[key]
    if not isinstance(value, dict):
        raise SystemExit(f"setup profile {label} must be a mapping")
    return value


def require_string_list(value: Any, label: str) -> list[str]:
    if not isinstance(value, list) or not value:
        raise SystemExit(f"setup profile {label} must be a non-empty list of strings")
    normalized: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise SystemExit(f"setup profile {label} must be a non-empty list of strings")
        normalized.append(item.strip())
    return normalized


def reject_unknown_keys(mapping: dict[str, Any], allowed: frozenset[str], label: str) -> None:
    unknown = sorted(key for key in mapping if key not in allowed and not key.startswith("x-"))
    if unknown:
        raise SystemExit(f"{label} has unknown keys: {', '.join(unknown)}")


def canonical_workspace_relative_path(value: str, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SystemExit(f"{label} must be a non-empty workspace-relative path")
    value = value.strip()
    if "://" in value:
        raise SystemExit(f"{label} must be a workspace-relative path, not a URL: {value}")
    if "\x00" in value or value.startswith("~"):
        raise SystemExit(f"{label} contains an unsafe path value: {value}")
    windows = PureWindowsPath(value)
    posix = PurePosixPath(value.replace("\\", "/"))
    if windows.drive or windows.root or windows.anchor or posix.is_absolute():
        raise SystemExit(f"{label} must be a workspace-relative path without drive, UNC, or absolute roots: {value}")
    if "\\" in value:
        raise SystemExit(f"{label} must use portable '/' separators: {value}")
    parts = value.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise SystemExit(f"{label} must be a canonical workspace-relative path without empty, '.', or '..' parts: {value}")
    for part in parts:
        if part.endswith((" ", ".")) or ":" in part or part.split(".", 1)[0].upper() in WINDOWS_RESERVED_PATH_NAMES:
            raise SystemExit(f"{label} contains a non-portable path component {part!r}: {value}")
    return "/".join(parts)


def validate_workspace_relative_path(value: str, label: str) -> None:
    canonical_workspace_relative_path(value, label)


def validate_string_path_list(values: list[str], label: str) -> None:
    for value in values:
        validate_workspace_relative_path(value, label)


def validate_source_roots(values: list[str], label: str) -> None:
    canonical: list[tuple[str, tuple[str, ...]]] = []
    portable_identities: dict[str, str] = {}
    for value in values:
        normalized = canonical_workspace_relative_path(value, label)
        portable_identity = normalized.casefold()
        prior = portable_identities.get(portable_identity)
        if prior is not None:
            raise SystemExit(f"{label} has duplicate or case-colliding roots: {prior!r} and {value!r}")
        portable_identities[portable_identity] = value
        canonical.append((value, tuple(normalized.split("/"))))
    for index, (left_value, left_parts) in enumerate(canonical):
        for right_value, right_parts in canonical[index + 1 :]:
            shorter, longer = sorted((left_parts, right_parts), key=len)
            if len(shorter) < len(longer) and longer[: len(shorter)] == shorter:
                raise SystemExit(f"{label} has overlapping roots that would scan evidence twice: {left_value!r} and {right_value!r}")


def profile_research_overrides(profile: dict[str, Any]) -> dict[str, Any]:
    """Read only supported nested configuration sections without discarding supplied input."""
    research_yml = profile.get("research_yml", {})
    if not isinstance(research_yml, dict):
        raise SystemExit("setup profile research_yml must be a mapping")
    if any(not isinstance(key, str) for key in research_yml):
        raise SystemExit("setup profile research_yml keys must be strings")
    unknown = sorted(set(research_yml) - set(PROFILE_CONFIG_SECTIONS))
    if unknown:
        names = ", ".join(ascii(key)[:80] for key in unknown[:5])
        suffix = ", ..." if len(unknown) > 5 else ""
        hint = "; use the top-level project mapping for project identity" if "project" in unknown else ""
        raise SystemExit(f"setup profile research_yml has unsupported sections: {names}{suffix}{hint}")
    return research_yml


def validate_profile_config_sections(profile: dict[str, Any]) -> None:
    research_yml = profile_research_overrides(profile)

    for section in PROFILE_CONFIG_SECTIONS:
        if section in profile and not isinstance(profile[section], dict):
            raise SystemExit(f"setup profile {section} must be a mapping")
        if section in research_yml and not isinstance(research_yml[section], dict):
            raise SystemExit(f"setup profile research_yml.{section} must be a mapping")


def validate_profile_core_keys(profile: dict[str, Any]) -> None:
    project = profile_mapping(profile, "project")
    raw = profile_mapping(profile, "raw")
    ingest = profile_mapping(profile, "ingest")
    outputs = profile_mapping(profile, "outputs")
    reject_unknown_keys(project, PROFILE_PROJECT_FIELDS, "setup profile project")
    reject_unknown_keys(raw, PROFILE_RAW_FIELDS, "setup profile raw")
    reject_unknown_keys(ingest, PROFILE_INGEST_FIELDS, "setup profile ingest")
    reject_unknown_keys(outputs, PROFILE_OUTPUT_FIELDS, "setup profile outputs")
    if "immutable" in raw and raw["immutable"] is not True:
        raise SystemExit("setup profile raw.immutable must be true")
    formats = require_string_list(outputs.get("supported_formats"), "outputs.supported_formats")
    unknown_formats = sorted(set(formats) - set(OUTPUT_SUPPORTED_FORMATS))
    if unknown_formats:
        allowed = ", ".join(OUTPUT_SUPPORTED_FORMATS)
        raise SystemExit(
            f"setup profile outputs.supported_formats has unknown format(s): {', '.join(unknown_formats)}. "
            f"Allowed formats: {allowed}"
        )


def domain_pack_from_mapping(value: dict[str, Any]) -> str | None:
    enabled = value.get("enabled")
    if enabled is not None and not isinstance(enabled, bool):
        raise SystemExit("setup profile domain_pack.enabled must be a boolean")
    name = string_value(value.get("name"), "setup profile domain_pack.name")
    path = string_value(value.get("path"), "setup profile domain_pack.path")
    if enabled is False:
        if name or path:
            raise SystemExit("setup profile domain_pack cannot disable domain packs and select a name or path")
        return None
    if name and path:
        raise SystemExit("setup profile domain_pack must choose either name or path, not both")
    if name:
        return name
    if path:
        return path
    if enabled is True:
        raise SystemExit("setup profile domain_pack enabled true requires name or path")
    return None


def validate_domain_decision(profile: dict[str, Any]) -> None:
    has_domain_guidance = "domain_guidance" in profile
    has_domain_pack = "domain_pack" in profile
    if not has_domain_guidance and not has_domain_pack:
        raise SystemExit("setup profile must include domain_guidance or domain_pack")

    selected_pack = domain_pack_from_profile(profile)
    if has_domain_guidance:
        guidance = require_profile_mapping(profile, "domain_guidance", "domain_guidance")
        mode = require_profile_string(guidance, "mode", "domain_guidance.mode")
        if mode not in PROFILE_DOMAIN_GUIDANCE_MODES:
            allowed = ", ".join(PROFILE_DOMAIN_GUIDANCE_MODES)
            raise SystemExit(f"setup profile domain_guidance.mode must be one of: {allowed}")
        require_profile_string(guidance, "rationale", "domain_guidance.rationale")
        if mode == "domain_pack" and selected_pack is None:
            raise SystemExit("setup profile domain_guidance.mode domain_pack requires domain_pack name or path")
        if mode != "domain_pack" and selected_pack is not None:
            raise SystemExit("setup profile domain_guidance and domain_pack selection disagree")
        validate_project_local_guidance(guidance, mode)
    elif selected_pack is None:
        raise SystemExit("setup profile domain_pack must select a pack or explicitly set enabled: false")


def validate_project_local_guidance(guidance: dict[str, Any], mode: str) -> None:
    unknown = sorted(set(guidance) - PROJECT_LOCAL_GUIDANCE_FIELDS)
    if unknown:
        raise SystemExit(f"setup profile domain_guidance has unknown keys: {', '.join(unknown)}")

    local_fields = (
        set(PROJECT_LOCAL_GUIDANCE_LIST_FIELDS)
        | set(PROJECT_LOCAL_GUIDANCE_OPTIONAL_LIST_FIELDS)
        | {"path", "scope"}
    )
    if mode != "project_local" and any(field in guidance for field in local_fields):
        raise SystemExit("setup profile domain_guidance local fields require mode: project_local")

    if "path" in guidance:
        path = string_value(guidance.get("path"), "setup profile domain_guidance.path")
        if path is None:
            raise SystemExit("setup profile domain_guidance.path must be a non-empty string")
        validate_workspace_relative_path(path, "setup profile domain_guidance.path")
    if "scope" in guidance:
        require_profile_string(guidance, "scope", "domain_guidance.scope")

    if mode != "project_local":
        return

    for field in PROJECT_LOCAL_GUIDANCE_LIST_FIELDS:
        require_string_list(guidance.get(field), f"domain_guidance.{field}")
    for field in PROJECT_LOCAL_GUIDANCE_OPTIONAL_LIST_FIELDS:
        if field in guidance:
            require_string_list(guidance.get(field), f"domain_guidance.{field}")


def validate_git_integration(profile: dict[str, Any]) -> None:
    integrations = require_profile_mapping(profile, "integrations", "integrations")
    git = require_profile_mapping(integrations, "git", "integrations.git")
    snapshot_policy = require_profile_string(git, "snapshot_user_edits", "integrations.git.snapshot_user_edits")
    if snapshot_policy != "explicit":
        raise SystemExit("setup profile integrations.git.snapshot_user_edits must be explicit")
    for key in FORBIDDEN_GIT_AUTOMATION_KEYS:
        if git.get(key):
            raise SystemExit(f"setup profile integrations.git.{key} is not allowed during initialization")
    validate_codebase_analysis_integration(integrations, "setup profile integrations.codebase_analysis")
    validate_acquisition_integration(integrations, "setup profile integrations.acquisition")
    validate_discovery_integration(integrations, "setup profile integrations.discovery")


def validate_generated_sources_path(value: str, label: str) -> None:
    validate_workspace_relative_path(value, label)
    parts = Path(value).parts
    if len(parts) < 2 or parts[0] != "sources":
        raise SystemExit(f"{label} must be under the generated sources/ directory: {value}")


def validate_raw_target_path(value: str, label: str) -> None:
    validate_workspace_relative_path(value, label)
    parts = Path(value).parts
    if len(parts) < 2 or parts[0] != "raw":
        raise SystemExit(f"{label} must be under the raw/ evidence directory: {value}")


class ProviderRegistrationExit(SystemExit):
    """A ``SystemExit`` that also carries a registration refusal's code and remediation.

    Initialization reports every validation failure as a ``SystemExit`` message string,
    and :func:`initializer_error_contract` infers an error code from the sentence.  A
    provider id no registration supplies has a stable code of its own and a remediation
    that names the entry-point group to install into — or the installed distribution to
    repair — neither of which can be recovered from the sentence afterwards.  Carrying
    them here keeps the refusal machine-readable without teaching the generic contract
    to pattern-match provider vocabulary.

    Subclassing ``SystemExit`` rather than replacing it is deliberate: ``main`` still
    raises one exception type, every ``except SystemExit`` keeps catching this, and the
    message stays byte-for-byte the sentence the validator produced.
    """

    def __init__(
        self,
        message: str,
        *,
        error_code: str,
        remediation: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.remediation = remediation
        self.details = details or {}


def provider_registration_refusal(phase: str, provider_ids: tuple[str, ...]) -> ProviderPluginError | None:
    """Diagnose ids the accepted set could not supply, or ``None`` when none can be named.

    ``require_registration`` draws the one distinction that matters to an operator:
    nothing supplies the id (install something) versus something does and its
    declaration is broken (repair the named distribution).  Telling someone to install
    what is already installed is the failure that split exists to prevent, so a broken
    registration wins whenever both appear in one list.
    """

    refusals: list[ProviderPluginError] = []
    for provider_id in provider_ids:
        try:
            require_registration(phase, provider_id)
        except ProviderPluginError as exc:
            refusals.append(exc)
        # A valid registration cannot reach here: it would have been in ``registered``
        # and the id would never have been reported unresolved.
    for refusal in refusals:
        if refusal.error_code == "PROVIDER_REGISTRATION_INVALID":
            return refusal
    return refusals[0] if refusals else None


def provider_registration_exit(
    message: str,
    *,
    phase: str,
    provider_ids: tuple[str, ...],
) -> SystemExit:
    """Build the refusal for a provider list naming ids this environment cannot supply."""

    refusal = provider_registration_refusal(phase, provider_ids)
    if refusal is None:  # pragma: no cover - defensive; every unresolved id names a refusal
        return SystemExit(message)
    details = dict(refusal.details)
    details["phase"] = phase
    details["unresolved_provider_ids"] = list(provider_ids)
    return ProviderRegistrationExit(
        message,
        error_code=refusal.error_code,
        remediation=refusal.remediation,
        details=details,
    )


def validate_provider_list(
    value: Any,
    label: str,
    *,
    phase: str = "acquisition",
    require_non_empty: bool = False,
) -> list[str]:
    try:
        validated = validate_provider_ids(
            value,
            phase=phase,
            require_non_empty=require_non_empty,
            # Deployment must not authorize what this environment cannot supply, so the
            # accepted set is the built-ins plus whatever is actually installed here.
            # With nothing installed this is ``()`` and the old universe is unchanged.
            registered=selected_registration_ids(value, phase),
        )
    except ProviderNotRegisteredError as exc:
        raise provider_registration_exit(
            f"{label} {exc}",
            phase=phase,
            provider_ids=exc.provider_ids,
        ) from exc
    except ProviderListError as exc:
        raise SystemExit(f"{label} {exc}") from exc
    return list(validated.providers)


def selected_registration_ids(value: Any, phase: str) -> tuple[str, ...]:
    """Avoid importing unrelated plugins for a built-in-only configuration."""
    builtins = DISCOVERY_ACCEPTED_IDS if phase == "discovery" else ACQUISITION_PROVIDER_IDS
    if value is None or isinstance(value, list) and all(
        isinstance(item, str) and item.strip() in builtins for item in value
    ):
        return ()
    return safe_registered_ids(phase)


def validate_command_value(value: Any, label: str) -> None:
    if value is None:
        return
    if isinstance(value, str):
        if value.strip():
            return
        raise SystemExit(f"{label} must be null, a non-empty string, or a non-empty list of strings")
    if isinstance(value, list) and value and all(isinstance(item, str) and item.strip() for item in value):
        return
    raise SystemExit(f"{label} must be null, a non-empty string, or a non-empty list of strings")


def validate_codebase_analysis_integration(integrations: dict[str, Any], label: str) -> None:
    codebase = integrations.get("codebase_analysis")
    if codebase is None:
        return
    if not isinstance(codebase, dict):
        raise SystemExit(f"{label} must be a mapping")
    enabled = codebase.get("enabled", False)
    if not isinstance(enabled, bool):
        raise SystemExit(f"{label}.enabled must be a boolean")
    provider = string_value(codebase.get("provider"), f"{label}.provider")
    if enabled and (provider is None or provider == "none"):
        raise SystemExit(f"{label}.provider must name an adapter when enabled")
    output_dir = string_value(codebase.get("output_dir"), f"{label}.output_dir") or CODEBASE_ANALYSIS_DEFAULT_OUTPUT_DIR
    validate_generated_sources_path(output_dir, f"{label}.output_dir")
    validate_command_value(codebase.get("command"), f"{label}.command")
    if "read_only" in codebase and codebase.get("read_only") is not True:
        raise SystemExit(f"{label}.read_only must be true during initialization")
    for key in FORBIDDEN_CODEBASE_AUTOMATION_KEYS:
        if codebase.get(key):
            raise SystemExit(f"{label}.{key} is not allowed during initialization")


def validate_acquisition_integration(integrations: dict[str, Any], label: str) -> None:
    acquisition = integrations.get("acquisition")
    if acquisition is None:
        return
    if not isinstance(acquisition, dict):
        raise SystemExit(f"{label} must be a mapping")
    enabled = acquisition.get("enabled", False)
    if not isinstance(enabled, bool):
        raise SystemExit(f"{label}.enabled must be a boolean")
    providers = validate_provider_list(
        acquisition.get("providers", []),
        f"{label}.providers",
        require_non_empty=enabled,
    )
    target_root = string_value(acquisition.get("target_root"), f"{label}.target_root") or ACQUISITION_DEFAULT_TARGET_ROOT
    validate_raw_target_path(target_root, f"{label}.target_root")
    max_downloads = acquisition.get("max_downloads_per_run", 10)
    if not isinstance(max_downloads, int) or isinstance(max_downloads, bool) or max_downloads < 1:
        raise SystemExit(f"{label}.max_downloads_per_run must be a positive integer")
    require_license_check = acquisition.get("require_license_check", True)
    if not isinstance(require_license_check, bool):
        raise SystemExit(f"{label}.require_license_check must be a boolean")
    if "web" in providers:
        validate_web_provider_configuration(acquisition, label)
    for key in FORBIDDEN_ACQUISITION_AUTOMATION_KEYS:
        if acquisition.get(key):
            raise SystemExit(f"{label}.{key} is not allowed during initialization")


def validate_discovery_integration(integrations: dict[str, Any], label: str) -> None:
    discovery = integrations.get("discovery")
    if discovery is None:
        return
    if not isinstance(discovery, dict):
        raise SystemExit(f"{label} must be a mapping")
    enabled = discovery.get("enabled", False)
    if not isinstance(enabled, bool):
        raise SystemExit(f"{label}.enabled must be a boolean")
    providers = validate_provider_list(
        discovery.get("providers", []),
        f"{label}.providers",
        phase="discovery",
        require_non_empty=enabled,
    )
    candidate_store = string_value(
        discovery.get("candidate_store_path"),
        f"{label}.candidate_store_path",
    ) or "sources/discovery/candidates.jsonl"
    validate_generated_sources_path(candidate_store, f"{label}.candidate_store_path")
    if not candidate_store.lower().endswith(".jsonl"):
        raise SystemExit(f"{label}.candidate_store_path must use the .jsonl extension: {candidate_store}")

    # ``search`` is an authorization entry, not a backend choice.  Selecting it
    # therefore requires the profile to declare the concrete fixture, command,
    # or HTTP adapter; initialization never invents one.
    if "search" in providers:
        search = discovery.get("search")
        if not isinstance(search, dict):
            raise SystemExit(f"{label}.search must be a mapping when the search provider is enabled")
        search_provider = string_value(search.get("provider"), f"{label}.search.provider")
        if search_provider not in {"fixture", "command", "http"}:
            raise SystemExit(
                f"{label}.search.provider must be one of fixture, command, or http when search is enabled"
            )


def validate_web_provider_configuration(acquisition: dict[str, Any], label: str) -> None:
    web = acquisition.get("web")
    if not isinstance(web, dict):
        raise SystemExit(f"{label}.web must be a mapping when the web provider is enabled")
    allowed_domains = web.get("allowed_domains")
    if not isinstance(allowed_domains, list) or not allowed_domains:
        raise SystemExit(f"{label}.web.allowed_domains must contain at least one reviewed domain")
    if any(not isinstance(domain, str) or not domain.strip() for domain in allowed_domains):
        raise SystemExit(f"{label}.web.allowed_domains must be a list of non-empty domains")


def validate_handoff(profile: dict[str, Any]) -> None:
    if "handoff" not in profile:
        return
    handoff = profile["handoff"]
    if not isinstance(handoff, dict):
        raise SystemExit("setup profile handoff must be a mapping")
    unknown = sorted(set(handoff) - set(HANDOFF_FIELDS))
    if unknown:
        allowed = ", ".join(HANDOFF_FIELDS)
        raise SystemExit(
            f"setup profile handoff has unknown keys: {', '.join(unknown)}. Allowed keys: {allowed}"
        )
    if not handoff:
        allowed = ", ".join(HANDOFF_FIELDS)
        raise SystemExit(f"setup profile handoff must include at least one of: {allowed}")
    for field in HANDOFF_FIELDS:
        if field in handoff:
            value = string_value(handoff.get(field), f"setup profile handoff.{field}")
            if value is None:
                raise SystemExit(f"setup profile handoff.{field} must be a non-empty string")


def profile_handoff(profile: dict[str, Any]) -> dict[str, str]:
    handoff = profile.get("handoff")
    if not isinstance(handoff, dict):
        return {}
    normalized: dict[str, str] = {}
    for field in HANDOFF_FIELDS:
        value = handoff.get(field)
        if isinstance(value, str) and value.strip():
            normalized[field] = value.strip()
    return normalized


def validate_optional_string_list(profile: dict[str, Any], key: str) -> None:
    if key in profile:
        require_string_list(profile.get(key), key)


def validate_inferred_answers(profile: dict[str, Any]) -> None:
    if "inferred_answers" not in profile:
        return
    value = profile["inferred_answers"]
    if not isinstance(value, dict):
        raise SystemExit("setup profile inferred_answers must be a mapping")
    for key, answer in value.items():
        if not isinstance(key, str) or not key.strip():
            raise SystemExit("setup profile inferred_answers keys must be non-empty strings")
        if isinstance(answer, str):
            if not answer.strip():
                raise SystemExit(f"setup profile inferred_answers.{key} must not be empty")
            continue
        if isinstance(answer, list) and answer and all(isinstance(item, str) and item.strip() for item in answer):
            continue
        raise SystemExit(f"setup profile inferred_answers.{key} must be a string or non-empty list of strings")


def validate_init_report(profile: dict[str, Any]) -> None:
    init_report = profile.get("init_report") or {}
    if "init_report" in profile and not isinstance(profile["init_report"], dict):
        raise SystemExit("setup profile init_report must be a mapping")
    unknown = sorted(set(init_report) - INIT_REPORT_FIELDS)
    if unknown:
        raise SystemExit(f"setup profile init_report has unknown keys: {', '.join(unknown)}")
    if "path" in init_report:
        path = string_value(init_report.get("path"), "setup profile init_report.path")
        if path is None:
            raise SystemExit("setup profile init_report.path must be a non-empty string")
        validate_workspace_relative_path(path, "setup profile init_report.path")


def validate_validation_metadata(profile: dict[str, Any]) -> None:
    validation = profile.get("validation") or {}
    if "validation" in profile and not isinstance(profile["validation"], dict):
        raise SystemExit("setup profile validation must be a mapping")
    unknown = sorted(set(validation) - VALIDATION_FIELDS)
    if unknown:
        raise SystemExit(f"setup profile validation has unknown keys: {', '.join(unknown)}")
    if "commands" in validation:
        require_string_list(validation.get("commands"), "validation.commands")
    if "results" not in validation:
        return
    results = validation["results"]
    if not isinstance(results, list):
        raise SystemExit("setup profile validation.results must be a list of mappings")
    for index, result in enumerate(results, start=1):
        if not isinstance(result, dict):
            raise SystemExit("setup profile validation.results must be a list of mappings")
        unknown_result_keys = sorted(set(result) - VALIDATION_RESULT_FIELDS)
        if unknown_result_keys:
            raise SystemExit(
                f"setup profile validation.results[{index}] has unknown keys: {', '.join(unknown_result_keys)}"
            )
        for field in ("command", "status", "summary"):
            require_profile_string(result, field, f"validation.results[{index}].{field}")
        status = result["status"].strip()
        if status not in VALIDATION_STATUSES:
            allowed = ", ".join(VALIDATION_STATUSES)
            raise SystemExit(f"setup profile validation.results[{index}].status must be one of: {allowed}")


def validate_profile(profile: dict[str, Any]) -> None:
    if any(not isinstance(key, str) for key in profile):
        raise SystemExit("setup profile top-level keys must be strings")
    unknown = sorted(set(profile) - PROFILE_ALLOWED_KEYS)
    if unknown:
        raise SystemExit(f"setup profile has unknown top-level keys: {', '.join(unknown)}")

    schema_version = require_profile_string(profile, "schema_version", "schema_version")
    if schema_version != PROFILE_SCHEMA_VERSION:
        raise SystemExit(f"setup profile schema_version must be {PROFILE_SCHEMA_VERSION}")
    require_profile_string(profile, "target_path", "target_path")

    project = require_profile_mapping(profile, "project", "project")
    for field in PROFILE_REQUIRED_PROJECT_FIELDS:
        require_profile_string(project, field, f"project.{field}")

    validate_domain_decision(profile)

    raw = require_profile_mapping(profile, "raw", "raw")
    source_roots = require_string_list(raw.get("source_roots"), "raw.source_roots")
    validate_source_roots(source_roots, "setup profile raw.source_roots")

    claim_strictness = require_profile_string(profile, "claim_strictness", "claim_strictness")
    if claim_strictness not in PROFILE_CLAIM_STRICTNESS_VALUES:
        allowed = ", ".join(PROFILE_CLAIM_STRICTNESS_VALUES)
        raise SystemExit(f"setup profile claim_strictness must be one of: {allowed}")
    ingest = require_profile_mapping(profile, "ingest", "ingest")
    if not isinstance(ingest.get("claim_extraction"), bool):
        raise SystemExit("setup profile ingest.claim_extraction must be a boolean")

    require_profile_mapping(profile, "outputs", "outputs")
    validate_git_integration(profile)
    validate_init_report(profile)
    validate_handoff(profile)
    validate_optional_string_list(profile, "initial_sources")
    if "existing_wiki_path" in profile:
        require_profile_string(profile, "existing_wiki_path", "existing_wiki_path")
    validate_optional_string_list(profile, "questions_asked")
    validate_inferred_answers(profile)
    validate_validation_metadata(profile)
    validate_optional_string_list(profile, "next_actions")
    require_string_list(profile.get("assumptions"), "assumptions")
    require_string_list(profile.get("skipped_decisions"), "skipped_decisions")
    validate_profile_config_sections(profile)
    validate_profile_core_keys(profile)
    normalize_seed_questions(profile)
    frozen_requirements_bytes(profile)


def frozen_requirements_bytes(profile: dict[str, Any]) -> bytes | None:
    """Serialize bounded inert caller requirements, without approval semantics."""
    if "frozen_requirements" not in profile:
        return None
    value = profile["frozen_requirements"]
    if (not isinstance(value, dict) or set(value) != {"schema_version", "request", "decisions"}
            or value["schema_version"] != "evidence-research-requirements/v1"
            or not isinstance(value["request"], dict) or not isinstance(value["decisions"], dict)):
        raise SystemExit("setup profile frozen_requirements has an invalid data envelope")
    try:
        raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8") + b"\n"
        if len(raw) > 1_048_576:
            raise ValueError("bound")
        load_workspace_module(_SCRIPT_DIR, "_record_artifacts").json_document(raw)
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise SystemExit("setup profile frozen_requirements exceeds the bounded JSON contract") from None
    return raw


def slug_from_path(path: Path) -> str:
    slug = path.name.lower().replace("_", "-")
    slug = "-".join(part for part in slug.split("-") if part)
    return slug or "research-workspace"


def slugify_text(value: str) -> str:
    lowered = value.strip().lower()
    cleaned = []
    for char in lowered:
        if char.isalnum():
            cleaned.append(char)
        elif char in {" ", "-", "_", "/"}:
            cleaned.append("-")
    slug = "".join(cleaned)
    slug = "-".join(part for part in slug.split("-") if part)
    if len(slug) > 60:
        slug = slug[:60].rstrip("-")
    return slug or "question"


def normalize_question_items(
    raw: Any,
    *,
    allowed_keys: frozenset[str] = SEED_QUESTION_ITEM_KEYS,
    error_prefix: str = "setup profile",
    used_slugs: set[str] | None = None,
    metadata_normalizer: Callable[..., dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Validate and normalize question items into page-creation dicts.

    Shared by profile-driven seeding and the batch question intake API
    (``intake_questions.py``). ``used_slugs`` lets callers reserve slugs that
    already exist in the workspace so new slugs never collide.
    """
    if not isinstance(raw, list):
        raise SystemExit(f"{error_prefix} questions must be a list")
    normalized: list[dict[str, Any]] = []
    used = set(used_slugs) if used_slugs is not None else set()
    for index, item in enumerate(raw):
        label = f"questions[{index}]"
        if not isinstance(item, dict):
            raise SystemExit(f"{error_prefix} {label} must be a mapping")
        unknown = set(item) - allowed_keys
        if unknown:
            allowed = ", ".join(sorted(allowed_keys))
            raise SystemExit(
                f"{error_prefix} {label} has unsupported keys: {', '.join(sorted(unknown))}. "
                f"Allowed keys: {allowed}"
            )
        text = string_value(item.get("question"), f"{label}.question") or string_value(
            item.get("text"), f"{label}.text"
        )
        if text is None:
            raise SystemExit(f"{error_prefix} {label} must include a non-empty question")
        priority = string_value(item.get("priority"), f"{label}.priority") or QUESTION_DEFAULT_PRIORITY
        if priority not in QUESTION_PRIORITIES:
            allowed = ", ".join(QUESTION_PRIORITIES)
            raise SystemExit(f"{error_prefix} {label}.priority must be one of: {allowed}")
        origin = string_value(item.get("origin"), f"{label}.origin") or QUESTION_DEFAULT_ORIGIN
        base_slug = string_value(item.get("id"), f"{label}.id")
        slug = slugify_text(base_slug) if base_slug else slugify_text(text)
        candidate = slug
        suffix = 2
        while candidate in used:
            candidate = f"{slug}-{suffix}"
            suffix += 1
        used.add(candidate)
        normalized_item = {
            "slug": candidate,
            "question": text,
            "priority": priority,
            "origin": origin,
        }
        if "summary" in allowed_keys:
            summary = string_value(item.get("summary"), f"{label}.summary")
            if summary is not None:
                normalized_item["summary"] = summary
        if "context" in allowed_keys:
            context = item.get("context")
            if context is not None and not isinstance(context, str):
                raise SystemExit(f"{error_prefix} {label}.context must be a string")
            if isinstance(context, str) and context.strip():
                normalized_item["context"] = context.strip()
        if "metadata" in allowed_keys and "metadata" in item:
            if metadata_normalizer is None:
                raise SystemExit(f"{error_prefix} {label}.metadata is not supported by this caller")
            normalized_item["metadata"] = metadata_normalizer(
                item["metadata"],
                label=f"{label}.metadata",
                item_index=index,
            )
        normalized.append(normalized_item)
    return normalized


def normalize_seed_questions(profile: dict[str, Any]) -> list[dict[str, str]]:
    raw = profile.get("questions")
    if raw is None:
        return []
    return normalize_question_items(raw)


def domain_pack_from_profile(profile: dict[str, Any]) -> str | None:
    value = profile.get("domain_pack")
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip() or None
    if not isinstance(value, dict):
        raise SystemExit("setup profile domain_pack must be a string or mapping")
    return domain_pack_from_mapping(value)


def resolve_scope_root(value: str | None) -> Path | None:
    if value is None:
        return None
    scope_root = Path(value).expanduser().resolve()
    if not scope_root.is_dir():
        raise SystemExit(f"--scope-root must be an existing directory: {scope_root}")
    return scope_root


def validate_path_under_scope(path: Path, scope_root: Path | None, label: str) -> None:
    if scope_root is None:
        return
    if not is_relative_to(path.resolve(), scope_root):
        raise SystemExit(f"{label} must be under --scope-root: {path} (scope root: {scope_root})")


def normalize_cli_provider_flags(values: Any, *, phase: str, label: str) -> tuple[str, ...] | None:
    if values is None:
        return None
    try:
        validated = validate_provider_ids(
            values,
            phase=phase,
            require_non_empty=True,
            registered=selected_registration_ids(values, phase),
        )
    except ProviderNotRegisteredError as exc:
        raise provider_registration_exit(
            f"{label} {exc}",
            phase=phase,
            provider_ids=exc.provider_ids,
        ) from exc
    except ProviderListError as exc:
        raise SystemExit(f"{label} {exc}") from exc
    if validated.legacy_strategies:
        raise SystemExit(
            f"{label} accepts concrete providers only; strategy id(s) are not provider authority: "
            f"{', '.join(validated.legacy_strategies)}"
        )
    return validated.providers


def resolve_options(args: argparse.Namespace) -> InitOptions:
    starter_root = Path(args.starter_root).expanduser().resolve() if args.starter_root else default_starter_root()
    scope_root = resolve_scope_root(args.scope_root)
    profile_path = Path(args.profile).expanduser().resolve() if args.profile else None
    if profile_path is not None:
        validate_path_under_scope(profile_path, scope_root, "--profile")
    profile = load_profile(profile_path)
    project_profile = profile_mapping(profile, "project")

    target_value = string_value(args.target, "--target") or string_value(profile.get("target_path"), "target_path")
    if target_value is None:
        raise SystemExit("Missing target path. Provide --target or workspace_init.target_path in the profile.")
    target = Path(target_value).expanduser().resolve()
    validate_path_under_scope(target, scope_root, "target path")

    project_name = (
        string_value(args.project_name, "--project-name")
        or string_value(project_profile.get("name"), "project.name")
        or slug_from_path(target)
    )
    project_description = string_value(args.project_description, "--project-description") or string_value(
        project_profile.get("description"), "project.description"
    )
    if project_description is None:
        raise SystemExit("Missing project description. Provide --project-description or project.description in the profile.")
    owner_goal = (
        string_value(args.owner_goal, "--owner-goal")
        or string_value(project_profile.get("owner_goal"), "project.owner_goal")
        or project_description
    )
    language = string_value(args.language, "--language") or string_value(project_profile.get("language"), "project.language") or "en"
    domain_pack = string_value(args.domain_pack, "--domain-pack") or domain_pack_from_profile(profile)
    discovery_providers = normalize_cli_provider_flags(
        args.discovery_providers,
        phase="discovery",
        label="--discovery-provider",
    )
    acquisition_providers = normalize_cli_provider_flags(
        args.acquisition_providers,
        phase="acquisition",
        label="--acquisition-provider",
    )

    return InitOptions(
        starter_root=starter_root,
        target=target,
        scope_root=scope_root,
        project_name=project_name,
        project_description=project_description,
        owner_goal=owner_goal,
        language=language,
        domain_pack=domain_pack,
        profile_path=profile_path,
        profile=profile,
        dry_run=bool(args.dry_run),
        force=bool(args.force),
        discovery_providers=discovery_providers,
        acquisition_providers=acquisition_providers,
    )


def is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def validate_starter_root(starter_root: Path) -> None:
    if not starter_root.is_dir():
        raise SystemExit(f"Starter root is not a directory: {starter_root}")
    missing = [name for name in REQUIRED_STARTER_FILES if not (starter_root / name).exists()]
    if missing:
        raise SystemExit(f"Starter root is missing required files: {', '.join(missing)}")


def validate_target(options: InitOptions) -> None:
    if options.target == options.starter_root or is_relative_to(options.target, options.starter_root):
        raise SystemExit("Refusing to initialize a workspace inside the reusable starter root.")
    if options.target.exists() and not options.target.is_dir():
        raise SystemExit(f"Target exists and is not a directory: {options.target}")
    transaction_path = options.target / DOMAIN_PACK_TRANSACTION_RELATIVE
    if transaction_path.exists() or transaction_path.is_symlink():
        raise DomainPackInitFailure(
            "DOMAIN_PACK_TRANSACTION_INCOMPLETE",
            (
                "Refusing to initialize over the incomplete domain-pack transaction at "
                f"{DOMAIN_PACK_TRANSACTION_RELATIVE.as_posix()}"
            ),
            details={
                "transaction": DOMAIN_PACK_TRANSACTION_RELATIVE.as_posix(),
                "preserved": "Initialization stopped before writing workspace files.",
            },
        )
    if options.target.exists() and any(options.target.iterdir()) and not options.force:
        raise SystemExit(f"Refusing to overwrite non-empty target without --force: {options.target}")


def should_skip(relative_path: Path) -> bool:
    if any(part in EXCLUDED_NAMES for part in relative_path.parts):
        return True
    return relative_path.suffix in EXCLUDED_SUFFIXES


def path_entries_under_root(path: Path, root: Path) -> list[Path]:
    try:
        relative = path.relative_to(root)
    except ValueError as exc:
        raise SystemExit(f"Refusing to write outside workspace: {path}") from exc
    entries = [root]
    current = root
    for part in relative.parts:
        current = current / part
        entries.append(current)
    return entries


def validate_private_path(path: Path, root: Path) -> None:
    root_resolved = root.resolve()
    for entry in path_entries_under_root(path, root):
        if (entry.exists() or entry.is_symlink()) and not is_contained_nonsymlink(entry, root_resolved):
            raise SystemExit(f"Refusing to write through symlink in workspace: {entry}")
    if not path.resolve().is_relative_to(root_resolved):
        raise SystemExit(f"Refusing to write outside workspace: {path}")


def apply_restrictive_mode(path: Path, mode: int) -> None:
    try:
        path.chmod(mode)
    except OSError:
        if os.name == "posix":
            raise


def ensure_private_dir(path: Path, root: Path | None = None) -> None:
    if root is not None:
        validate_private_path(path, root)
    path.mkdir(parents=True, exist_ok=True, mode=RESTRICTIVE_DIR_MODE)
    entries = path_entries_under_root(path, root) if root is not None else [path]
    for entry in entries:
        if entry.is_dir():
            apply_restrictive_mode(entry, RESTRICTIVE_DIR_MODE)


def write_private_text(path: Path, text: str, root: Path) -> None:
    ensure_private_dir(path.parent, root)
    validate_private_path(path, root)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        fd = os.open(path, flags, RESTRICTIVE_FILE_MODE)
    except OSError as exc:
        raise SystemExit(f"Cannot write private workspace file: {path}: {exc}") from exc
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    apply_restrictive_mode(path, RESTRICTIVE_FILE_MODE)


def copy_starter_tree(
    starter_root: Path,
    target: Path,
    *,
    containment_root: Path | None = None,
    restrictive: bool = False,
) -> None:
    """Copy a trusted tree without following a planted destination symlink.

    ``containment_root`` matters when ``target`` is a nested managed subtree.
    Resolving that nested target as its own root would bless a pre-existing
    symlink such as ``workspace/domain-packs -> ../outside``. Domain-pack copies
    pass the workspace itself here, while legacy callers retain the original
    target-root boundary.
    """
    write_root = containment_root or target
    validate_private_path(target, write_root)
    if restrictive:
        ensure_private_dir(target, write_root)
    else:
        target.mkdir(parents=True, exist_ok=True)
    root_resolved = write_root.resolve()
    for source in sorted(starter_root.rglob("*"), key=lambda path: path.as_posix()):
        relative = source.relative_to(starter_root)
        if should_skip(relative):
            continue
        destination = target / relative
        # Fail closed before touching the destination: refuse a planted symlink at
        # the destination itself, or any symlinked parent that redirects the
        # resolved path outside the workspace. This matters under `--force` into an
        # existing target, where writing through such a link would let init escape
        # the workspace. Directories are visited before their children (sorted by
        # posix path), so a symlinked ancestor is caught at its own entry before any
        # child write. is_contained_nonsymlink is the shared containment definition.
        if not is_contained_nonsymlink(destination, root_resolved):
            raise SystemExit(f"Refusing to write through symlink in workspace: {destination}")
        if source.is_dir():
            if destination.exists() and not destination.is_dir():
                raise SystemExit(f"Cannot create directory over existing file: {destination}")
            if restrictive:
                ensure_private_dir(destination, write_root)
            else:
                destination.mkdir(parents=True, exist_ok=True)
            continue
        if source.is_file():
            if destination.exists() and destination.is_dir():
                raise SystemExit(f"Cannot copy file over existing directory: {destination}")
            if restrictive:
                ensure_private_dir(destination.parent, write_root)
            else:
                destination.parent.mkdir(parents=True, exist_ok=True)
            # follow_symlinks=False keeps a (trusted) starter symlink from being
            # traversed into a copied file; the destination symlink guard above is
            # what prevents writing *through* a planted link.
            shutil.copy2(source, destination, follow_symlinks=False)
            if restrictive:
                apply_restrictive_mode(destination, RESTRICTIVE_FILE_MODE)


def deep_merge(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def derive_run_release_budget_override(overrides: dict[str, Any]) -> None:
    run_config = overrides.get("run")
    if not isinstance(run_config, dict):
        return
    if "max_questions_per_run" not in run_config or "max_releases_per_run" in run_config:
        return
    max_questions = run_config.get("max_questions_per_run")
    if isinstance(max_questions, bool) or not isinstance(max_questions, int) or max_questions < 1:
        return
    run_config["max_releases_per_run"] = max_questions * DEFAULT_RELEASES_PER_QUESTION


def profile_config_overrides(profile: dict[str, Any]) -> dict[str, Any]:
    overrides: dict[str, Any] = {}
    research_yml = profile_research_overrides(profile)

    for section in PROFILE_CONFIG_SECTIONS:
        if section in profile:
            value = profile[section]
            if not isinstance(value, dict):
                raise SystemExit(f"setup profile {section} must be a mapping")
            overrides[section] = copy.deepcopy(value)
        if section in research_yml:
            value = research_yml[section]
            if not isinstance(value, dict):
                raise SystemExit(f"setup profile research_yml.{section} must be a mapping")
            existing = overrides.get(section, {})
            overrides[section] = deep_merge(existing, value)
    derive_run_release_budget_override(overrides)
    return overrides


def domain_pack_data_model_issue(value: Any, path: str = "$") -> str | None:
    """Return the first YAML value that cannot enter the lifecycle state.

    Pack revision identities use canonical JSON bytes. PyYAML's safe loader can
    also construct dates, byte strings, sets, non-string mapping keys, and
    non-finite floats; accepting one would make validation succeed only for
    initialization to fail while serializing provenance. Requiring the ordinary
    JSON data model keeps validation, init, contract reporting, and refresh on
    one deterministic representation.
    """
    def inspect(current: Any, current_path: str, ancestors: frozenset[int]) -> str | None:
        if current is None or isinstance(current, (str, bool, int)):
            return None
        if isinstance(current, float):
            return None if math.isfinite(current) else f"{current_path}: non-finite floats are not supported"
        if isinstance(current, (list, dict)):
            identity = id(current)
            if identity in ancestors:
                return f"{current_path}: recursive YAML aliases are not supported"
            descendants = ancestors | {identity}
            if isinstance(current, list):
                for index, item in enumerate(current):
                    issue = inspect(item, f"{current_path}[{index}]", descendants)
                    if issue is not None:
                        return issue
                return None
            for key, item in current.items():
                if not isinstance(key, str):
                    return f"{current_path}: mapping keys must be strings (found {type(key).__name__})"
                child = f"{current_path}.{key}" if key.isidentifier() else f"{current_path}[{key!r}]"
                issue = inspect(item, child, descendants)
                if issue is not None:
                    return issue
            return None
        return f"{current_path}: {type(current).__name__} values are not supported"

    return inspect(value, path, frozenset())


def validate_domain_pack_data_model(document: dict[str, Any]) -> None:
    issue = domain_pack_data_model_issue(document)
    if issue is not None:
        raise SystemExit(
            "research.overlay.yml must use JSON-compatible YAML values for lifecycle tracking: "
            + issue
        )
    try:
        selection_metadata(document.get("domain_pack"))
    except ValueError as error:
        raise SystemExit(str(error)) from None


def validate_domain_pack_tree(source_path: Path) -> None:
    """Reject active, binary, special, or linked content before a pack is copied."""
    findings: list[str] = []
    root_name = source_path.name
    if (
        any(ord(character) < 32 or character in FORBIDDEN_PACK_PATH_CHARACTERS for character in root_name)
        or root_name.endswith((" ", "."))
        or root_name.split(".", 1)[0].casefold() in WINDOWS_RESERVED_PACK_NAMES
    ):
        findings.append(f".: non-portable domain-pack root name {root_name!r}")
    portable_paths: dict[str, str] = {}
    for path in sorted(source_path.rglob("*"), key=lambda item: item.as_posix()):
        relative = path.relative_to(source_path).as_posix()
        relative_parts = PurePosixPath(relative).parts
        portable_identity = "/".join(unicodedata.normalize("NFC", part).casefold() for part in relative_parts)
        previous = portable_paths.get(portable_identity)
        if previous is not None:
            findings.append(f"{relative}: portably collides with {previous}")
        else:
            portable_paths[portable_identity] = relative
        for part in relative_parts:
            if (
                any(ord(character) < 32 or character in FORBIDDEN_PACK_PATH_CHARACTERS for character in part)
                or part.endswith((" ", "."))
                or part.split(".", 1)[0].casefold() in WINDOWS_RESERVED_PACK_NAMES
            ):
                findings.append(f"{relative}: non-portable path component {part!r}")
                break
        if path.is_symlink():
            findings.append(f"{relative}: symbolic links are not allowed")
            continue
        if path.is_dir():
            continue
        if not path.is_file():
            findings.append(f"{relative}: special filesystem entries are not allowed")
            continue
        suffix = path.suffix.casefold()
        if suffix not in ALLOWED_PACK_FILE_SUFFIXES:
            findings.append(f"{relative}: executable or unsupported file type {suffix or '<none>'}")
            continue
        try:
            mode = path.stat().st_mode
            content = path.read_bytes()
        except OSError as exc:
            findings.append(f"{relative}: could not be read safely ({exc})")
            continue
        if mode & 0o111:
            findings.append(f"{relative}: executable permission bits are not allowed")
        if b"\x00" in content:
            findings.append(f"{relative}: binary content is not allowed")
        else:
            try:
                content.decode("utf-8")
            except UnicodeDecodeError:
                findings.append(f"{relative}: content must be UTF-8 text")
    if findings:
        raise SystemExit("Unsafe domain pack content: " + "; ".join(findings))


def validate_domain_pack_references(source_path: Path) -> None:
    """Require every declared, deployable pack path to exist inside the pack."""
    overlay = load_yaml(source_path / "research.overlay.yml", "domain pack overlay")
    domain_pack = overlay.get("domain_pack")
    if not isinstance(domain_pack, dict):
        raise SystemExit("domain pack overlay must declare a domain_pack mapping")

    references: list[tuple[str, Any]] = []
    for field in ("taxonomy_doc", "claims_doc"):
        if field in domain_pack:
            references.append((f"domain_pack.{field}", domain_pack[field]))
    for field in ("scaffolds", "coverage_templates"):
        values = domain_pack.get(field)
        if values is None:
            continue
        if not isinstance(values, dict):
            raise SystemExit(f"domain_pack.{field} must be a mapping")
        references.extend((f"domain_pack.{field}.{key}", value) for key, value in values.items())
    implemented = domain_pack.get("implemented_files")
    if implemented is not None:
        if not isinstance(implemented, list):
            raise SystemExit("domain_pack.implemented_files must be a list")
        references.extend((f"domain_pack.implemented_files[{index}]", value) for index, value in enumerate(implemented))

    missing: list[str] = []
    for label, value in references:
        if not isinstance(value, str) or not value.strip():
            raise SystemExit(f"{label} must be a non-empty pack-relative path")
        relative = canonical_workspace_relative_path(value.strip(), label)
        referenced = source_path.joinpath(*PurePosixPath(relative).parts)
        if not referenced.is_file() or referenced.is_symlink():
            missing.append(relative)
    if missing:
        raise SystemExit(f"Domain pack is missing declared file(s): {', '.join(sorted(set(missing)))}")


def resolve_domain_pack(selection: str | None, starter_root: Path) -> DomainPackSelection | None:
    if selection is None:
        return None
    candidate = Path(selection).expanduser()
    if candidate.exists():
        if candidate.is_symlink():
            raise SystemExit(f"Unsafe domain pack content: .: symbolic-link domain-pack roots are not allowed: {candidate}")
        source_path = candidate.resolve()
        source_kind = "path"
    else:
        source_path = (starter_root.parent / "domain-packs" / selection).resolve()
        source_kind = "bundled"
    if not source_path.is_dir():
        raise SystemExit(f"Domain pack not found: {selection}")
    validate_domain_pack_tree(source_path)
    overlay_path = source_path / "research.overlay.yml"
    if not overlay_path.exists():
        raise SystemExit(f"Domain pack is missing research.overlay.yml: {source_path}")
    validate_domain_pack_references(source_path)
    overlay = load_yaml(overlay_path, "domain pack overlay")
    validate_domain_pack_data_model(overlay)
    metadata = overlay.get("domain_pack")
    if not isinstance(metadata, dict):
        raise SystemExit("domain pack overlay must declare a domain_pack mapping")
    identity: dict[str, str] = {}
    for field in ("name", "version", "compatible_research_yml_contract"):
        value = metadata.get(field)
        if not isinstance(value, str) or not value.strip():
            raise SystemExit(f"domain_pack.{field} must be a non-empty string")
        if value != value.strip():
            raise SystemExit(
                f"domain_pack.{field} must not contain leading or trailing whitespace"
            )
        identity[field] = value
    declared_name = identity["name"]
    if declared_name != source_path.name:
        raise SystemExit(
            f"domain_pack.name {declared_name!r} must match its directory name {source_path.name!r}"
        )
    contract = identity["compatible_research_yml_contract"]
    if contract not in SUPPORTED_RESEARCH_YML_CONTRACTS:
        raise SystemExit(f"Unsupported domain pack research.yml contract: {contract!r}")
    return DomainPackSelection(
        name=source_path.name,
        source_path=source_path,
        target_relative=f"domain-packs/{source_path.name}",
        source_kind=source_kind,
    )


def prefix_domain_pack_path(value: Any, pack_relative: str) -> Any:
    if not isinstance(value, str) or not value.strip():
        return value
    if "://" in value or value.startswith("/") or value.startswith(f"{pack_relative}/"):
        return value
    return f"{pack_relative}/{value}"


def normalize_domain_pack_paths(config: dict[str, Any], pack_relative: str) -> dict[str, Any]:
    domain_pack = config.get("domain_pack")
    if not isinstance(domain_pack, dict):
        return config
    for field in ("taxonomy_doc", "claims_doc"):
        if field in domain_pack:
            domain_pack[field] = prefix_domain_pack_path(domain_pack[field], pack_relative)
    scaffolds = domain_pack.get("scaffolds")
    if isinstance(scaffolds, dict):
        for key, value in list(scaffolds.items()):
            scaffolds[key] = prefix_domain_pack_path(value, pack_relative)
    coverage_templates = domain_pack.get("coverage_templates")
    if isinstance(coverage_templates, dict):
        for key, value in list(coverage_templates.items()):
            coverage_templates[key] = prefix_domain_pack_path(value, pack_relative)
    for field in ("implemented_files", "planned_files"):
        values = domain_pack.get(field)
        if isinstance(values, list):
            domain_pack[field] = [prefix_domain_pack_path(value, pack_relative) for value in values]
    return config


def apply_cli_provider_overrides(config: dict[str, Any], options: InitOptions) -> dict[str, Any]:
    """Apply explicit CLI allow-lists after pack/profile merging.

    A supplied phase flag is authoritative for that phase: it enables the
    integration and replaces, rather than extends, the profile allow-list.
    Nested provider configuration is preserved so profiles can supply the
    reviewed search backend or web domain allow-list.
    """

    integrations = config.get("integrations")
    if integrations is None:
        integrations = {}
    if not isinstance(integrations, dict):
        raise SystemExit("research.yml integrations must be a mapping")
    integrations = copy.deepcopy(integrations)

    for phase, selected in (
        ("discovery", options.discovery_providers),
        ("acquisition", options.acquisition_providers),
    ):
        if selected is None:
            continue
        phase_config = integrations.get(phase)
        if phase_config is None:
            phase_config = {}
        if not isinstance(phase_config, dict):
            raise SystemExit(f"research.yml integrations.{phase} must be a mapping")
        phase_config = copy.deepcopy(phase_config)
        phase_config["enabled"] = True
        phase_config["providers"] = list(selected)
        integrations[phase] = phase_config

    config["integrations"] = integrations
    return config


def build_config(options: InitOptions, domain_pack: DomainPackSelection | None) -> dict[str, Any]:
    config = load_yaml(options.starter_root / "research.yml", "starter research.yml")
    if domain_pack is not None:
        overlay = load_yaml(domain_pack.source_path / "research.overlay.yml", "domain pack overlay")
        config = deep_merge(config, overlay)
    config = deep_merge(config, profile_config_overrides(options.profile))
    config = apply_cli_provider_overrides(config, options)

    project_config = config.get("project") or {}
    if not isinstance(project_config, dict):
        raise SystemExit("research.yml project must be a mapping")
    project_config = deep_merge(
        project_config,
        {
            "name": options.project_name,
            "description": options.project_description,
            "owner_goal": options.owner_goal,
            "language": options.language,
        },
    )
    handoff = profile_handoff(options.profile)
    if handoff:
        project_config["handoff"] = handoff
        secret = handoff_secret(options.target)
        if secret is not None:
            project_config["handoff_signature"] = sign_handoff(handoff, secret)
    config["project"] = project_config
    if domain_pack is not None:
        config = normalize_domain_pack_paths(config, domain_pack.target_relative)
    frozen = frozen_requirements_bytes(options.profile)
    if frozen is not None and isinstance(config.get("strict_evidence"), dict):
        policy = config["strict_evidence"]
        instructions = policy.get("instructions")
        if not isinstance(instructions, dict):
            raise SystemExit("Invalid strict_evidence instructions")
        expected = "sha256:" + hashlib.sha256(frozen).hexdigest()
        path = "docs/research-requirements.json"
        if path in instructions and instructions[path] != expected:
            raise SystemExit("Frozen requirements instruction identity mismatch")
        instructions[path] = expected
    validate_config_paths(config)
    return config


def initial_domain_pack_state(
    options: InitOptions,
    domain_pack: DomainPackSelection,
    final_config: dict[str, Any],
) -> dict[str, Any]:
    """Build lifecycle provenance from the actual init layer writers.

    Profile and explicit CLI writes stay operator-owned even when they happen to
    equal the pack value. Project personalization is excluded by the lifecycle
    helper itself, since it is always written after the reusable pack layer.
    """
    lifecycle = load_workspace_module(_SCRIPT_DIR, "_domain_pack_lifecycle")
    base = load_yaml(options.starter_root / "research.yml", "starter research.yml")
    raw_overlay = load_yaml(domain_pack.source_path / "research.overlay.yml", "domain pack overlay")
    normalized_overlay = lifecycle.normalize_overlay_paths(raw_overlay, domain_pack.target_relative)
    after_pack = deep_merge(base, raw_overlay)
    profile_overrides = profile_config_overrides(options.profile)
    unowned = set(lifecycle.overlay_write_pointers(after_pack, profile_overrides))
    for phase, selected in (
        ("discovery", options.discovery_providers),
        ("acquisition", options.acquisition_providers),
    ):
        if selected is not None:
            unowned.add(f"/integrations/{phase}/enabled")
            unowned.add(f"/integrations/{phase}/providers")
    installed_pack_root = options.target / domain_pack.target_relative
    return lifecycle.create_initial_state(
        base_config=base,
        normalized_overlay=normalized_overlay,
        final_config=final_config,
        installed_pack_root=installed_pack_root,
        source_pack_root=domain_pack.source_path,
        target_relative=domain_pack.target_relative,
        source_kind=domain_pack.source_kind,
        unowned_pointers=unowned,
    )


def config_mapping(config: dict[str, Any], key: str) -> dict[str, Any]:
    value = config.get(key) or {}
    if not isinstance(value, dict):
        raise SystemExit(f"research.yml {key} must be a mapping")
    return value


def config_list(value: Any, label: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise SystemExit(f"research.yml {label} must be a list of strings")
    return value


def validate_config_paths(config: dict[str, Any]) -> None:
    if "strict_evidence" in config:
        try:
            load_workspace_module(_SCRIPT_DIR, "_strict_contract").policy_document(config["strict_evidence"])
        except (ValueError, TypeError, KeyError):
            raise SystemExit("Invalid strict_evidence policy") from None
    if "evidence_trust" in config:
        authority = load_workspace_module(_SCRIPT_DIR, "_evidence_authority")
        try:
            selection = authority.exact_object(config["evidence_trust"], {"policy_id", "policy_revision"})
            for value in selection.values():
                authority.name(value)
        except (ValueError, TypeError, KeyError):
            raise SystemExit("Invalid evidence_trust selection") from None
    if config.get("computation") is not None:
        try:
            load_workspace_module(_SCRIPT_DIR, "_computation_runtime").load_definition(config)
        except (ValueError, TypeError, KeyError) as exc:
            raise SystemExit("Invalid computation declaration: " + str(exc)) from None
    raw_config = config_mapping(config, "raw")
    sources_config = config_mapping(config, "sources")
    wiki_config = config_mapping(config, "wiki")
    outputs_config = config_mapping(config, "outputs")
    integrations_config = config_mapping(config, "integrations")
    run_config = config_mapping(config, "run")
    for field in RUN_BUDGET_FIELDS:
        value = run_config.get(field)
        if value is None:
            continue
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise SystemExit(f"research.yml run.{field} must be a positive integer")

    validate_source_roots(
        config_list(raw_config.get("source_roots"), "raw.source_roots"),
        "research.yml raw.source_roots",
    )
    lifecycle_statuses = config_list(sources_config.get("lifecycle_statuses"), "sources.lifecycle_statuses")
    unknown_statuses = sorted(set(lifecycle_statuses) - set(SOURCE_LIFECYCLE_STATUSES))
    if unknown_statuses:
        allowed = ", ".join(SOURCE_LIFECYCLE_STATUSES)
        raise SystemExit(
            f"research.yml sources.lifecycle_statuses has unknown status(es): {', '.join(unknown_statuses)}. "
            f"Allowed statuses: {allowed}"
        )
    default_status = sources_config.get("default_status")
    if default_status is not None and default_status not in lifecycle_statuses:
        raise SystemExit("research.yml sources.default_status must be listed in sources.lifecycle_statuses")
    for key in ("manifest_path", "normalized_dir", "cards_dir"):
        value = sources_config.get(key)
        if isinstance(value, str) and value.strip():
            validate_workspace_relative_path(value, f"research.yml sources.{key}")
    for key in ("manifest_path", "source_requests_path"):
        value = sources_config.get(key)
        if isinstance(value, str) and value.strip() and not value.lower().endswith(".jsonl"):
            raise SystemExit(f"research.yml sources.{key} must use the .jsonl extension: {value}")
    wiki_root_value = wiki_config.get("root") or "wiki"
    if not isinstance(wiki_root_value, str):
        raise SystemExit("research.yml wiki.root must be a string")
    validate_workspace_relative_path(wiki_root_value, "research.yml wiki.root")
    validate_string_path_list(
        config_list(wiki_config.get("required_dirs"), "wiki.required_dirs"),
        "research.yml wiki.required_dirs",
    )
    default_output_dir = outputs_config.get("default_dir")
    if isinstance(default_output_dir, str) and default_output_dir.strip():
        validate_workspace_relative_path(default_output_dir, "research.yml outputs.default_dir")
    supported_formats = config_list(outputs_config.get("supported_formats"), "outputs.supported_formats")
    unknown_formats = sorted(set(supported_formats) - set(OUTPUT_SUPPORTED_FORMATS))
    if unknown_formats:
        allowed = ", ".join(OUTPUT_SUPPORTED_FORMATS)
        raise SystemExit(
            f"research.yml outputs.supported_formats has unknown format(s): {', '.join(unknown_formats)}. "
            f"Allowed formats: {allowed}"
        )
    validate_codebase_analysis_integration(integrations_config, "research.yml integrations.codebase_analysis")
    validate_acquisition_integration(integrations_config, "research.yml integrations.acquisition")
    validate_discovery_integration(integrations_config, "research.yml integrations.discovery")
    try:
        settings = orchestration_config(config)
        acquisition = integrations_config.get("acquisition") or {}
        validate_acquisition_exclusivity(
            settings, providers_enabled=acquisition.get("enabled") is True and bool(acquisition.get("providers")),
        )
    except OrchestrationConfigError as exc:
        raise SystemExit(exc.message) from None


def domain_guidance_config(profile: dict[str, Any]) -> dict[str, Any]:
    guidance = profile.get("domain_guidance") or {}
    if not isinstance(guidance, dict):
        return {}
    return guidance


def domain_guidance_mode(profile: dict[str, Any]) -> str | None:
    guidance = domain_guidance_config(profile)
    value = guidance.get("mode")
    return value if isinstance(value, str) else None


def project_domain_guidance_path(profile: dict[str, Any]) -> str | None:
    if domain_guidance_mode(profile) != "project_local":
        return None
    guidance = domain_guidance_config(profile)
    return string_value(guidance.get("path"), "setup profile domain_guidance.path") or PROJECT_LOCAL_GUIDANCE_DEFAULT_PATH


def guidance_list_items(values: Any) -> list[str]:
    if not isinstance(values, list):
        return []
    return [item.strip() for item in values if isinstance(item, str) and item.strip()]


def append_guidance_section(lines: list[str], heading: str, items: list[str]) -> None:
    lines.extend([f"## {heading}", ""])
    if items:
        lines.extend(f"- {item}" for item in items)
    else:
        lines.append("- None recorded.")
    lines.append("")


def render_project_domain_guidance(config: dict[str, Any], options: InitOptions) -> str:
    guidance = domain_guidance_config(options.profile)
    project = config_mapping(config, "project")
    scope = string_value(guidance.get("scope"), "setup profile domain_guidance.scope") or str(
        project.get("description") or "Project-specific research scope."
    )
    rationale = string_value(guidance.get("rationale"), "setup profile domain_guidance.rationale") or "No reusable domain pack matched."
    path = project_domain_guidance_path(options.profile) or PROJECT_LOCAL_GUIDANCE_DEFAULT_PATH

    lines = [
        f"# {project.get('name', 'Project')} Domain Guidance",
        "",
        "Project-local guidance for agents working in this research workspace.",
        "Keep this document local unless the user explicitly asks to promote it",
        "to a reusable domain pack.",
        "",
        "## Scope",
        "",
        scope,
        "",
        "## Domain Decision",
        "",
        "- Mode: `project_local`.",
        f"- Rationale: {rationale}",
        f"- Generated path: `{path}`.",
        "",
    ]
    append_guidance_section(lines, "Source Priorities", guidance_list_items(guidance.get("source_priorities")))
    append_guidance_section(lines, "Extraction Targets", guidance_list_items(guidance.get("extraction_targets")))
    append_guidance_section(lines, "Claim Types", guidance_list_items(guidance.get("claim_types")))
    append_guidance_section(lines, "Filing Rules", guidance_list_items(guidance.get("filing_rules")))
    append_guidance_section(lines, "Output Scaffolds", guidance_list_items(guidance.get("output_scaffolds")))
    append_guidance_section(lines, "Promotion Notes", guidance_list_items(guidance.get("promotion_notes")))
    append_guidance_section(lines, "Assumptions", guidance_list_items(options.profile.get("assumptions")))
    append_guidance_section(lines, "Skipped Decisions", guidance_list_items(options.profile.get("skipped_decisions")))
    lines.extend(
        [
            "## Guardrails",
            "",
            "- Do not copy pilot data or prototype assumptions into reusable starter files.",
            "- Do not mutate raw source evidence while applying this guidance.",
            "- Do not create a reusable domain pack unless the user requests one.",
            "- Revisit this guidance after the first source cycle and promote only repeated, reusable patterns.",
            "",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def write_project_domain_guidance(target: Path, config: dict[str, Any], options: InitOptions) -> None:
    relative = project_domain_guidance_path(options.profile)
    if relative is None:
        return
    path = target / relative
    write_private_text(path, render_project_domain_guidance(config, options), target)


def init_report_path(profile: dict[str, Any]) -> str | None:
    if not profile:
        return None
    init_report = profile.get("init_report") or {}
    if not isinstance(init_report, dict):
        return INIT_REPORT_DEFAULT_PATH
    return string_value(init_report.get("path"), "setup profile init_report.path") or INIT_REPORT_DEFAULT_PATH


def scalar_text(value: Any) -> str:
    if value is None:
        return "none"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def flatten_mapping(mapping: dict[str, Any], prefix: str = "") -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    for key, value in sorted(mapping.items(), key=lambda item: str(item[0])):
        label = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, dict):
            items.extend(flatten_mapping(value, label))
        elif isinstance(value, list):
            items.append((label, ", ".join(scalar_text(item) for item in value) or "none"))
        else:
            items.append((label, scalar_text(value)))
    return items


def append_report_list_section(lines: list[str], heading: str, items: list[str]) -> None:
    lines.extend([f"## {heading}", ""])
    if items:
        lines.extend(f"- {item}" for item in items)
    else:
        lines.append("- None recorded.")
    lines.append("")


def append_report_mapping_section(lines: list[str], heading: str, mapping: dict[str, Any]) -> None:
    lines.extend([f"## {heading}", ""])
    if not mapping:
        lines.extend(["- None recorded.", ""])
        return
    for key, value in flatten_mapping(mapping):
        lines.append(f"- {key}: {value}")
    lines.append("")


def validation_config(profile: dict[str, Any]) -> dict[str, Any]:
    validation = profile.get("validation") or {}
    return validation if isinstance(validation, dict) else {}


def render_validation_section(lines: list[str], profile: dict[str, Any]) -> None:
    validation = validation_config(profile)
    commands = guidance_list_items(validation.get("commands")) or list(DEFAULT_VALIDATION_COMMANDS)
    append_report_list_section(lines, "Validation Commands", commands)

    lines.extend(["## Validation Results", ""])
    results = validation.get("results") if isinstance(validation.get("results"), list) else []
    if not results:
        lines.extend(["- Pending. Run the validation commands and update this report with results.", ""])
        return
    for result in results:
        if not isinstance(result, dict):
            continue
        command = string_value(result.get("command"), "validation command") or "unknown command"
        status = string_value(result.get("status"), "validation status") or "pending"
        summary = string_value(result.get("summary"), "validation summary") or "No summary recorded."
        lines.append(f"- `{command}`: `{status}` - {summary}")
    lines.append("")


def recommended_acquisition_from_config(config: dict[str, Any]) -> list[str]:
    domain_pack = config.get("domain_pack")
    if not isinstance(domain_pack, dict):
        return []
    values = domain_pack.get("recommended_acquisition")
    if not isinstance(values, list):
        return []
    return [value.strip() for value in values if isinstance(value, str) and value.strip()]


def recommended_discovery_from_config(config: dict[str, Any]) -> list[str]:
    domain_pack = config.get("domain_pack")
    if not isinstance(domain_pack, dict):
        return []
    values = domain_pack.get("recommended_discovery")
    if not isinstance(values, list):
        return []
    return [value.strip() for value in values if isinstance(value, str) and value.strip()]


def render_domain_report_lines(
    profile: dict[str, Any],
    config: dict[str, Any],
    domain_pack: DomainPackSelection | None,
) -> list[str]:
    guidance = domain_guidance_config(profile)
    mode = string_value(guidance.get("mode"), "domain_guidance.mode") or "none"
    rationale = string_value(guidance.get("rationale"), "domain_guidance.rationale") or "None recorded."
    lines = [f"- Mode: `{mode}`.", f"- Rationale: {rationale}"]
    if domain_pack is not None:
        lines.append(f"- Reusable domain pack: `{domain_pack.name}`.")
    recommended_acquisition = recommended_acquisition_from_config(config)
    recommended_discovery = recommended_discovery_from_config(config)
    if recommended_discovery:
        lines.append(f"- Recommended discovery providers: {', '.join(recommended_discovery)}.")
        lines.append("- Discovery remains disabled unless integrations.discovery.enabled is explicitly true.")
    if recommended_acquisition:
        lines.append(f"- Recommended acquisition providers: {', '.join(recommended_acquisition)}.")
        lines.append("- Package acquisition providers remain disabled unless integrations.acquisition.enabled is explicitly true.")
    local_guidance = project_domain_guidance_path(profile)
    if local_guidance is not None:
        lines.append(f"- Project-local guidance: `{local_guidance}`.")
    return lines


def render_init_report(config: dict[str, Any], options: InitOptions, domain_pack: DomainPackSelection | None) -> str:
    project = config_mapping(config, "project")
    raw_config = config_mapping(config, "raw")
    outputs_config = config_mapping(config, "outputs")
    ingest_config = config_mapping(config, "ingest")
    integrations_config = config_mapping(config, "integrations")
    report_path = init_report_path(options.profile) or INIT_REPORT_DEFAULT_PATH
    profile_label = options.profile_path.as_posix() if options.profile_path is not None else "none"
    initial_sources = guidance_list_items(options.profile.get("initial_sources"))
    existing_wiki = string_value(options.profile.get("existing_wiki_path"), "existing_wiki_path")

    lines = [
        f"# {project.get('name', 'Research Workspace')} Init Report",
        "",
        "Generated setup report for agent-assisted research workspace initialization.",
        "",
        "## Report Metadata",
        "",
        f"- Report path: `{report_path}`.",
        f"- Setup profile: `{profile_label}`.",
        f"- Generated: {datetime.now(timezone.utc).date().isoformat()}.",
        "",
        "## Project Identity",
        "",
        f"- Name: `{project.get('name')}`.",
        f"- Description: {project.get('description')}.",
        f"- Owner goal: {project.get('owner_goal')}.",
        f"- Language: `{project.get('language')}`.",
        "",
    ]
    append_report_list_section(lines, "Questions Asked", guidance_list_items(options.profile.get("questions_asked")))
    append_report_mapping_section(lines, "Inferred Answers", options.profile.get("inferred_answers") or {})
    lines.extend(["## Domain Guidance Decision", ""])
    lines.extend(render_domain_report_lines(options.profile, config, domain_pack))
    lines.append("")
    append_report_list_section(lines, "Source Roots", config_list(raw_config.get("source_roots"), "raw.source_roots"))
    append_report_list_section(lines, "Supplied Sources", initial_sources)
    lines.extend(["## Existing Wiki", "", f"- {existing_wiki or 'None recorded.'}", ""])
    lines.extend(
        [
            "## Output Types And Claim Strictness",
            "",
            f"- Supported formats: {', '.join(config_list(outputs_config.get('supported_formats'), 'outputs.supported_formats'))}.",
            f"- Claim strictness: `{options.profile.get('claim_strictness')}`.",
            f"- Claim extraction: `{scalar_text(ingest_config.get('claim_extraction'))}`.",
            "",
        ]
    )
    append_report_mapping_section(lines, "Integrations", integrations_config)
    settings = orchestration_config(config)
    responsibility = {"mode": settings["acquisition_mode"]}
    if settings["acquisition_mode"] == "delegated":
        responsibility.update(acquirer_agent_id=settings["acquirer_agent_id"],
                              max_attempts_per_request=settings["max_attempts_per_request"])
    append_report_mapping_section(lines, "Acquisition Responsibility", responsibility)
    render_validation_section(lines, options.profile)
    append_report_list_section(lines, "Assumptions", guidance_list_items(options.profile.get("assumptions")))
    append_report_list_section(lines, "Skipped Decisions", guidance_list_items(options.profile.get("skipped_decisions")))
    append_report_list_section(lines, "Next Actions", guidance_list_items(options.profile.get("next_actions")))
    return "\n".join(lines).rstrip() + "\n"


def write_init_report(target: Path, config: dict[str, Any], options: InitOptions, domain_pack: DomainPackSelection | None) -> None:
    relative = init_report_path(options.profile)
    if relative is None:
        return
    path = target / relative
    write_private_text(path, render_init_report(config, options, domain_pack), target)


# A commented-out top-level key in the starter config, such as `# review:`. Nested
# commented keys are indented past the single space this allows, so they do not match.
COMMENTED_SECTION_RE = re.compile(r"^#\s?[A-Za-z_][A-Za-z0-9_]*:\s*$")

OPTIONAL_SECTION_FOOTER_HEADING = (
    "# ---------------------------------------------------------------------------\n"
    "# Optional sections, shown commented out. None of them are active in this\n"
    "# workspace. Uncomment a block to enable it, then re-run\n"
    "# `python3 scripts/smoke_validate_workspace.py --format json`.\n"
    "# Every section and key is documented in docs/research-yml.md.\n"
    "# ---------------------------------------------------------------------------\n"
)


def optional_section_examples(starter_root: Path) -> list[str]:
    """Commented-out optional sections declared in the starter config.

    Generated configs are dumped from parsed YAML, so the starter's comments never
    survive into a workspace. Optional sections would then be invisible to the operator
    who has to enable them, which is the one class of comment that has to be delivered
    rather than merely documented.

    A comment block qualifies when it declares a commented-out top-level key, so prose
    annotating an active section stays behind and a newly added optional section is
    delivered without touching this function.
    """
    try:
        text = (starter_root / "research.yml").read_text(encoding="utf-8")
    except OSError:
        # The footer is a convenience; a starter we cannot re-read is not worth
        # failing an otherwise valid initialization over.
        return []

    blocks: list[list[str]] = []
    current: list[str] = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.startswith("#"):
            current.append(line)
            continue
        if current:
            blocks.append(current)
            current = []
    if current:
        blocks.append(current)

    return [
        "\n".join(block)
        for block in blocks
        if any(COMMENTED_SECTION_RE.match(line) for line in block)
    ]


def render_optional_section_footer(starter_root: Path) -> str:
    examples = optional_section_examples(starter_root)
    if not examples:
        return ""
    return "\n" + OPTIONAL_SECTION_FOOTER_HEADING + "\n" + "\n\n".join(examples) + "\n"


def write_yaml(path: Path, value: dict[str, Any], root: Path, *, footer: str = "") -> None:
    write_private_text(path, yaml.safe_dump(value, sort_keys=False, allow_unicode=False) + footer, root)


def ensure_configured_directories(target: Path, config: dict[str, Any]) -> None:
    raw_config = config_mapping(config, "raw")
    sources_config = config_mapping(config, "sources")
    wiki_config = config_mapping(config, "wiki")
    outputs_config = config_mapping(config, "outputs")
    integrations_config = config_mapping(config, "integrations")

    for relative in config_list(raw_config.get("source_roots"), "raw.source_roots"):
        ensure_private_dir(target / relative, target)
    for key in ("normalized_dir", "cards_dir"):
        value = sources_config.get(key)
        if isinstance(value, str) and value.strip():
            ensure_private_dir(target / value, target)
    wiki_root_value = wiki_config.get("root") or "wiki"
    if not isinstance(wiki_root_value, str):
        raise SystemExit("research.yml wiki.root must be a string")
    wiki_root = target / wiki_root_value
    ensure_private_dir(wiki_root, target)
    for subdir in config_list(wiki_config.get("required_dirs"), "wiki.required_dirs"):
        ensure_private_dir(wiki_root / subdir, target)
    default_output_dir = outputs_config.get("default_dir")
    if isinstance(default_output_dir, str) and default_output_dir.strip():
        ensure_private_dir(target / default_output_dir, target)
    codebase = integrations_config.get("codebase_analysis")
    if isinstance(codebase, dict) and codebase.get("enabled") is True:
        output_dir = string_value(codebase.get("output_dir"), "research.yml integrations.codebase_analysis.output_dir")
        ensure_private_dir(target / (output_dir or CODEBASE_ANALYSIS_DEFAULT_OUTPUT_DIR), target)
    acquisition = integrations_config.get("acquisition")
    if isinstance(acquisition, dict) and acquisition.get("enabled") is True:
        target_root = string_value(acquisition.get("target_root"), "research.yml integrations.acquisition.target_root")
        ensure_private_dir(target / (target_root or ACQUISITION_DEFAULT_TARGET_ROOT), target)
    discovery = integrations_config.get("discovery")
    if isinstance(discovery, dict) and discovery.get("enabled") is True:
        candidate_store = string_value(
            discovery.get("candidate_store_path"),
            "research.yml integrations.discovery.candidate_store_path",
        ) or "sources/discovery/candidates.jsonl"
        ensure_private_dir((target / candidate_store).parent, target)


def titleize_directory(value: str) -> str:
    return " ".join(part.capitalize() for part in value.replace("_", "-").split("-") if part)


def render_index(config: dict[str, Any], seed_questions: list[dict[str, str]] | None = None) -> str:
    project = config_mapping(config, "project")
    wiki_config = config_mapping(config, "wiki")
    domain_pack = config.get("domain_pack") if isinstance(config.get("domain_pack"), dict) else {}
    page_taxonomy = domain_pack.get("page_taxonomy") if isinstance(domain_pack, dict) else {}
    if not isinstance(page_taxonomy, dict):
        page_taxonomy = {}
    seed_questions = seed_questions or []
    wiki_root_value = wiki_config.get("root") if isinstance(wiki_config.get("root"), str) else "wiki"
    updated = datetime.now(timezone.utc).date().isoformat()

    lines = [
        f"# {project.get('name', 'Research Workspace')} Index",
        "",
        "Static catalog for maintained wiki pages.",
        "",
        "Update this file when adding or changing wiki pages. Scripts and agents",
        "should derive index sections from research.yml instead of hardcoding wiki",
        "directory names.",
        "",
    ]
    for subdir in config_list(wiki_config.get("required_dirs"), "wiki.required_dirs"):
        rows: list[str] = []
        if subdir == QUESTION_WIKI_DIR and seed_questions:
            for question in seed_questions:
                page_rel = f"{wiki_root_value}/{QUESTION_WIKI_DIR}/{question['slug']}.md"
                summary = escape_table_cell(question["question"])
                rows.append(f"| [{page_rel}]({page_rel}) | {summary} | {updated} | |")
        if not rows:
            rows.append("| (none yet) | | | |")
        lines.extend(
            [
                f"## {titleize_directory(subdir)}",
                "",
                str(page_taxonomy.get(subdir) or DEFAULT_SECTION_DESCRIPTIONS.get(subdir) or "Maintained wiki pages."),
                "",
                "| Page | Summary | Updated | Source IDs |",
                "|------|---------|---------|------------|",
                *rows,
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def escape_table_cell(value: str) -> str:
    return escape_markdown_inline(value)


def escape_markdown_inline(value: str) -> str:
    collapsed = " ".join(value.split())
    return escape_leading_heading_marker(escape_markdown_delimiters(collapsed))


def escape_markdown_body(value: str) -> str:
    escaped = escape_markdown_delimiters(value)
    return "\n".join(escape_leading_heading_marker(line) for line in escaped.splitlines())


def escape_markdown_delimiters(value: str) -> str:
    escaped = value.replace("<", "&lt;").replace(">", "&gt;")
    return "".join(f"\\{char}" if char in "[]()|" else char for char in escaped)


def escape_leading_heading_marker(value: str) -> str:
    stripped = value.lstrip(" \t")
    if not stripped.startswith("#"):
        return value
    offset = len(value) - len(stripped)
    return f"{value[:offset]}\\{value[offset:]}"


def markdown_fence_for(value: str) -> str:
    runs = re.findall(r"`+", value)
    longest = max((len(run) for run in runs), default=0)
    return "`" * max(3, longest + 1)


def render_untrusted_evidence_block(label: str, value: str) -> str:
    escaped = escape_markdown_body(value)
    fence = markdown_fence_for(escaped)
    return "\n".join(
        [
            f"=== BEGIN UNTRUSTED EVIDENCE: {label} ===",
            "",
            f"{fence}text",
            escaped,
            fence,
            "",
            f"=== END UNTRUSTED EVIDENCE: {label} ===",
        ]
    )


def render_question_page(question: dict[str, Any], *, observed_at: datetime | None = None) -> str:
    timestamp = (observed_at or datetime.now(timezone.utc)).astimezone(timezone.utc).date().isoformat()
    text = question["question"]
    summary = question.get("summary") or text
    visible_title = escape_markdown_inline(text)
    frontmatter = {
        "type": "question",
        "created": timestamp,
        "updated": timestamp,
        "status": "open",
        "priority": question["priority"],
        "origin": question["origin"],
        "source_ids": [],
        "summary": escape_table_cell(summary),
        "question": text,
    }
    if "metadata" in question:
        # Metadata has already passed the intake validator. Keeping it under one
        # namespaced key prevents caller-controlled values from replacing any
        # lifecycle/frontmatter field above.
        frontmatter["metadata"] = copy.deepcopy(question["metadata"])
    rendered = yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True).strip()
    intro = question.get("intro") or QUESTION_PAGE_DEFAULT_INTRO
    context = question.get("context")
    summary_block = (
        "## Submitted Summary\n\n"
        + render_untrusted_evidence_block("Submitted Summary", summary)
        + "\n\n"
    )
    context_block = (
        "## Context\n\n" + render_untrusted_evidence_block("Context", context) + "\n\n" if context else ""
    )
    body = (
        f"# {visible_title}\n\n"
        "## Task\n\n"
        "- Status: open\n"
        f"- Priority: {question['priority']}\n"
        f"- Origin: {question['origin']}\n\n"
        f"{intro} Resolve with the `research-answer`\n"
        "skill using maintained workspace knowledge. When answered, set `status:\n"
        "answered` and link the answer via `answer_page`. If it cannot be answered\n"
        "from current evidence, set `status: blocked` and record `blocked_reason`\n"
        "plus the sources needed.\n\n"
        f"{summary_block}"
        f"{context_block}"
        "## Answer\n\n"
        "_Not yet answered._\n"
    )
    return f"---\n{rendered}\n---\n\n{body}"


def write_question_pages(target: Path, config: dict[str, Any], seed_questions: list[dict[str, str]]) -> None:
    if not seed_questions:
        return
    wiki_config = config_mapping(config, "wiki")
    required_dirs = config_list(wiki_config.get("required_dirs"), "wiki.required_dirs")
    if QUESTION_WIKI_DIR not in required_dirs:
        raise SystemExit(
            f"Cannot seed questions: wiki.required_dirs must include '{QUESTION_WIKI_DIR}'."
        )
    wiki_root_value = wiki_config.get("root") if isinstance(wiki_config.get("root"), str) else "wiki"
    questions_dir = target / wiki_root_value / QUESTION_WIKI_DIR
    ensure_private_dir(questions_dir, target)
    for question in seed_questions:
        page_path = questions_dir / f"{question['slug']}.md"
        write_private_text(page_path, render_question_page(question), target)


def starter_version(target: Path) -> str:
    metadata = load_yaml(target / "workspace-system.yml", "workspace-system.yml")
    workspace_system = metadata.get("workspace_system") or {}
    if isinstance(workspace_system, dict) and isinstance(workspace_system.get("starter_version"), str):
        return workspace_system["starter_version"]
    return "unknown"


def render_log(config: dict[str, Any], options: InitOptions, domain_pack: DomainPackSelection | None, target: Path) -> str:
    project = config_mapping(config, "project")
    date = datetime.now(timezone.utc).date().isoformat()
    domain_pack_label = domain_pack.name if domain_pack is not None else "none"
    profile_label = options.profile_path.as_posix() if options.profile_path is not None else "none"
    guidance_path = project_domain_guidance_path(options.profile)
    guidance_line = f"- Project-local domain guidance: {guidance_path}.\n" if guidance_path is not None else ""
    report_path = init_report_path(options.profile)
    report_line = f"- Init report: {report_path}.\n" if report_path is not None else ""
    seed_questions = normalize_seed_questions(options.profile)
    question_line = (
        f"- Seeded {len(seed_questions)} open question task(s) in wiki/{QUESTION_WIKI_DIR}.\n"
        if seed_questions
        else ""
    )
    return (
        "# Research Wiki Activity Log\n\n"
        "Append-only record of project operations.\n\n"
        "Canonical entry heading: `## [YYYY-MM-DD] operation | Description`\n\n"
        f"## [{date}] setup | Workspace initialized\n\n"
        f"- Created workspace from starter version `{starter_version(target)}`.\n"
        f"- Project: `{project.get('name')}` - {project.get('description')}.\n"
        f"- Owner goal: {project.get('owner_goal')}.\n"
        f"- Domain pack: {domain_pack_label}.\n"
        f"{guidance_line}"
        f"{report_line}"
        f"{question_line}"
        f"- Setup profile: {profile_label}.\n"
        "- Raw source roots are configured as immutable evidence boundaries.\n"
    )


def write_workspace_files(target: Path, config: dict[str, Any], options: InitOptions, domain_pack: DomainPackSelection | None) -> None:
    seed_questions = normalize_seed_questions(options.profile)
    frozen = frozen_requirements_bytes(options.profile)
    if frozen is not None:
        write_private_text(target / "docs/research-requirements.json", frozen.decode("utf-8"), target)
    write_yaml(
        target / "research.yml",
        config,
        target,
        footer=render_optional_section_footer(options.starter_root),
    )
    ensure_configured_directories(target, config)
    write_question_pages(target, config, seed_questions)
    write_private_text(target / "index.md", render_index(config, seed_questions), target)
    write_private_text(target / "log.md", render_log(config, options, domain_pack, target), target)
    write_project_domain_guidance(target, config, options)
    write_init_report(target, config, options, domain_pack)


def print_plan(
    options: InitOptions,
    domain_pack: DomainPackSelection | None,
    config: dict[str, Any],
) -> None:
    domain_pack_label = domain_pack.name if domain_pack is not None else "none"
    guidance_path = project_domain_guidance_path(options.profile)
    report_path = init_report_path(options.profile)
    mode = "dry run" if options.dry_run else "write"
    print("Workspace initialization plan:")
    print(f"- mode: {mode}")
    print(f"- starter root: {options.starter_root}")
    if options.scope_root is not None:
        print(f"- scope root: {options.scope_root}")
    print(f"- target: {options.target}")
    print(f"- project name: {options.project_name}")
    print(f"- project description: {options.project_description}")
    print(f"- language: {options.language}")
    print(f"- domain pack: {domain_pack_label}")
    integrations = config_mapping(config, "integrations")
    for phase in ("discovery", "acquisition"):
        phase_config = integrations.get(phase)
        phase_config = phase_config if isinstance(phase_config, dict) else {}
        enabled = bool(phase_config.get("enabled", False))
        providers = phase_config.get("providers")
        provider_text = ", ".join(providers) if isinstance(providers, list) and providers else "none"
        print(f"- {phase}: {'enabled' if enabled else 'disabled'} ({provider_text})")
    settings = orchestration_config(config)
    print(f"- acquisition mode: {settings['acquisition_mode']}")
    if settings["acquisition_mode"] == "delegated":
        print(f"- acquirer agent: {settings['acquirer_agent_id']}")
        print(f"- attempts per request: {settings['max_attempts_per_request']}")
    if guidance_path is not None:
        print(f"- project-local domain guidance: {guidance_path}")
    if report_path is not None:
        print(f"- init report: {report_path}")
    if options.profile_path is not None:
        print(f"- setup profile: {options.profile_path}")
    seed_questions = normalize_seed_questions(options.profile)
    if seed_questions:
        print(f"- seeded questions: {len(seed_questions)}")
    if options.dry_run:
        print("- writes: none")


def initialize_workspace(options: InitOptions) -> None:
    validate_starter_root(options.starter_root)
    validate_target(options)
    domain_pack = resolve_domain_pack(options.domain_pack, options.starter_root)
    config = build_config(options, domain_pack)
    if domain_pack is not None:
        # Preflight the nested boundary before the starter copy makes any change.
        # Rechecking during the pack copy protects the write itself; doing it here
        # also keeps a planted ``domain-packs`` symlink a zero-write refusal.
        validate_private_path(options.target / domain_pack.target_relative, options.target)
        validate_private_path(options.target / DOMAIN_PACK_STATE_RELATIVE, options.target)
    print_plan(options, domain_pack, config)
    if options.dry_run:
        return

    options.target.parent.mkdir(parents=True, exist_ok=True)
    ensure_private_dir(options.target, options.target)
    copy_starter_tree(options.starter_root, options.target)
    if domain_pack is not None:
        try:
            copy_starter_tree(
                domain_pack.source_path,
                options.target / domain_pack.target_relative,
                containment_root=options.target,
                restrictive=True,
            )
        except OSError as exc:
            raise DomainPackInitFailure(
                "DOMAIN_PACK_WRITE_FAILED",
                f"Could not install domain pack {domain_pack.name!r}: {exc}",
                details={"path": domain_pack.target_relative},
            ) from exc
    write_workspace_files(options.target, config, options, domain_pack)
    if domain_pack is not None:
        lifecycle = load_workspace_module(_SCRIPT_DIR, "_domain_pack_lifecycle")
        try:
            lifecycle.write_initial_state(
                options.target,
                initial_domain_pack_state(options, domain_pack, config),
            )
        except OSError as exc:
            raise DomainPackInitFailure(
                "DOMAIN_PACK_WRITE_FAILED",
                (
                    f"Could not write initial domain-pack lifecycle state at "
                    f"{DOMAIN_PACK_STATE_RELATIVE.as_posix()}: {exc}"
                ),
                details={"path": DOMAIN_PACK_STATE_RELATIVE.as_posix()},
            ) from exc
    print(f"Created research workspace: {options.target}")


UPGRADE_DEFAULT_PATHS = ("scripts",)
UPGRADE_RECOVERY_MAX_FILES = 512
UPGRADE_OPTIONAL_PATHS = ("skills", "docs")


class UpgradeWriteError(OSError):
    """Bounded, retryable failure while atomically refreshing managed content."""

    error_code = "UPGRADE_WRITE_FAILED"
    remediation = (
        "Restore write access and free space for the target workspace, preview "
        "the same command with --dry-run, then retry the upgrade."
    )

    def __init__(self, relative_path: Path, exc: OSError):
        reason = " ".join(str(exc.strerror or type(exc).__name__).split())
        if not reason:
            reason = "operating system write failure"
        reason = reason[:160]
        path_text = relative_path.as_posix()
        self.details = {
            "path": path_text,
            "reason": reason,
            "preserved": (
                "The managed path is either the prior complete file or the complete replacement; "
                "the workspace version marker and upgrade log were not advanced. Inspect the "
                "target and retry the upgrade."
            ),
        }
        super().__init__(f"Could not write starter-managed path {path_text}: {reason}.")


class UpgradeRefusedError(Exception):
    """A refused upgrade that changed nothing, with a stable machine error code."""

    def __init__(self, error_code: str, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.remediation = remediation_for(error_code)
        self.details = dict(details or {})
        self.details.setdefault(
            "preserved",
            "The upgrade refused before replacing any managed content; scripts, metadata, "
            "the upgrade log, and every orchestration session are unchanged.",
        )


# Mirrored by ``orchestration_controller.UPGRADE_LOCK_RELATIVE``: the controller probes this
# exact path so a driver cannot start under an upgrade that has already begun.
UPGRADE_LOCK_RELATIVE = PurePosixPath(".locks/upgrade.lock")
ORCHESTRATION_SESSIONS_RELATIVE = PurePosixPath("runs/orchestrations")
ORCHESTRATION_SESSION_FILENAME = "session.json"
ORCHESTRATION_WORK_ORDERS_DIR = "work-orders"
ORCHESTRATION_SESSION_LOCK_RELATIVE = PurePosixPath(".locks/session.lock")
MAX_REPORTED_UPGRADE_BLOCKERS = 20


def upgrade_lock_path(target: Path) -> Path:
    return target / Path(*UPGRADE_LOCK_RELATIVE.parts)


def orchestration_session_dirs(target: Path) -> list[Path]:
    root = target / Path(*ORCHESTRATION_SESSIONS_RELATIVE.parts)
    if not root.is_dir():
        return []
    return sorted(
        child
        for child in root.iterdir()
        if child.is_dir() and ((child / ORCHESTRATION_SESSION_FILENAME).is_file() or (child / ".locks").is_dir())
    )


def pending_order_request_ids(session_dir: Path, action_id: str) -> list[str]:
    """Best-effort: the request ids a pending order scopes, when its work order is readable."""
    order_path = session_dir / ORCHESTRATION_WORK_ORDERS_DIR / f"{action_id}.json"
    try:
        order = json.loads(order_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    scope = order.get("scope") if isinstance(order, dict) else None
    request_ids = scope.get("request_ids") if isinstance(scope, dict) else None
    if not isinstance(request_ids, list):
        return []
    return [item for item in request_ids if isinstance(item, str)][:MAX_REPORTED_UPGRADE_BLOCKERS]


def session_upgrade_blocker(session_dir: Path) -> dict[str, Any] | None:
    """Describe why one orchestration session forbids an upgrade, or ``None`` if it does not.

    A session with a pending work order would be stranded by replacing the scripts and
    metadata it was issued under, so it blocks. A session whose ``session.json`` cannot be
    read blocks too: the upgrade cannot prove that no order is pending, and refusing is the
    only answer that leaves an auditable session untouched.
    """
    orchestration_id = session_dir.name
    path = session_dir / ORCHESTRATION_SESSION_FILENAME
    if not path.is_file():
        return None
    try:
        session = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"orchestration_id": orchestration_id, "reason": "session_unreadable"}
    if not isinstance(session, dict):
        return {"orchestration_id": orchestration_id, "reason": "session_unreadable"}
    action_id = session.get("pending_action_id")
    if action_id is None:
        return None
    blocker: dict[str, Any] = {
        "orchestration_id": orchestration_id,
        "reason": "pending_order",
        "pending_action_id": str(action_id),
        "phase": session.get("phase") if isinstance(session.get("phase"), str) else None,
        "status": session.get("status") if isinstance(session.get("status"), str) else None,
    }
    if isinstance(action_id, str) and action_id and "/" not in action_id and "\\" not in action_id:
        blocker["request_ids"] = pending_order_request_ids(session_dir, action_id)
    return blocker


def describe_upgrade_blocker(blocker: dict[str, Any]) -> str:
    orchestration_id = blocker["orchestration_id"]
    reason = blocker["reason"]
    if reason == "pending_order":
        text = f"session {orchestration_id} holds pending work order {blocker['pending_action_id']}"
        if blocker.get("phase"):
            text += f" (phase {blocker['phase']})"
        if blocker.get("request_ids"):
            text += f" scoping request(s) {', '.join(blocker['request_ids'])}"
        return text
    if reason == "driver_active":
        return f"session {orchestration_id} has an active driver holding its session lock"
    return f"session {orchestration_id} has an unreadable session.json"


def raise_upgrade_pending_order(blockers: list[dict[str, Any]], *, dry_run: bool) -> None:
    shown = blockers[:MAX_REPORTED_UPGRADE_BLOCKERS]
    summary = "; ".join(describe_upgrade_blocker(blocker) for blocker in shown)
    if len(blockers) > len(shown):
        summary += f"; and {len(blockers) - len(shown)} more"
    prefix = "Upgrade would be refused" if dry_run else "Upgrade refused"
    raise UpgradeRefusedError(
        "UPGRADE_PENDING_ORDER",
        f"{prefix}: {summary}. Replacing managed scripts and metadata under a pending order would "
        "strand it, so drain orchestration first.",
        details={"sessions": shown, "session_count": len(blockers), "dry_run": dry_run},
    )


def preflight_orchestration_dry_run(target: Path) -> None:
    """Disclose pending orders and held driver locks without filesystem writes."""
    blockers = []
    for session_dir in orchestration_session_dirs(target):
        blocker = session_upgrade_blocker(session_dir)
        if blocker is not None:
            blockers.append(blocker)
        elif workspace_lock_contended(session_dir / Path(*ORCHESTRATION_SESSION_LOCK_RELATIVE.parts)):
            blockers.append({"orchestration_id": session_dir.name, "reason": "driver_active"})
    if blockers:
        raise_upgrade_pending_order(blockers, dry_run=True)


def hold_orchestration_sessions(target: Path, stack: ExitStack) -> None:
    """Take every session lock for the rest of the upgrade, refusing what cannot be taken.

    Called with the upgrade lock already held. The controller takes its session lock
    *before* probing the upgrade lock, and this preflight takes the upgrade lock *before*
    enumerating sessions, so every driver either finished before this enumeration (its
    lock is free here) or will see the upgrade lock held and refuse. A session lock that
    is contended right now belongs to a live driver that may be issuing an order, which
    is the same hazard a pending order is, and is reported the same way.
    """
    blockers: list[dict[str, Any]] = []
    holder = {
        "command": "upgrade",
        "agent_id": None,
        "pid": os.getpid(),
        "acquired_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    for session_dir in orchestration_session_dirs(target):
        lock_path = session_dir / Path(*ORCHESTRATION_SESSION_LOCK_RELATIVE.parts)
        try:
            stack.enter_context(
                workspace_lock(
                    lock_path,
                    timeout_seconds=0.0,
                    purpose=f"workspace upgrade holding orchestration {session_dir.name}",
                    holder=holder,
                )
            )
        except LockUnavailableError as error:
            if not getattr(error, "contended", False):
                raise
            blockers.append({"orchestration_id": session_dir.name, "reason": "driver_active"})
            continue
        blocker = session_upgrade_blocker(session_dir)
        if blocker is not None:
            blockers.append(blocker)
    if blockers:
        raise_upgrade_pending_order(blockers, dry_run=False)


WORKSPACE_MARKER_FILES = ("research.yml", "workspace-system.yml")


def parse_upgrade_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="evidence-wiki upgrade",
        description=(
            "Refresh starter-managed tooling in an existing research workspace from the "
            "current starter. Write mode may update workspace-system.yml, uses .locks/, and "
            "conditionally appends log.md after managed content or the starter version changes. "
            "It removes scripts the starter no longer ships only when identical to a shipped version. "
            "It preserves research.yml, raw/, sources/, wiki/, index.md, prior log history, and "
            "user data; --dry-run writes nothing."
        ),
    )
    parser.add_argument("--target", help="Existing workspace path. Defaults to the current directory.")
    parser.add_argument(
        "--starter-root",
        help="Reusable starter root to upgrade from. Defaults to the parent directory of this script.",
    )
    parser.add_argument(
        "--include",
        action="append",
        default=[],
        choices=UPGRADE_OPTIONAL_PATHS,
        help="Additionally refresh an optional managed path. Repeatable.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned changes without writing files.",
    )
    parser.add_argument(
        "--force-optional",
        action="store_true",
        help=(
            "Allow --include skills/docs to overwrite user-edited optional files. "
            "The displaced file is preserved under .replaced/<path>."
        ),
    )
    return parser.parse_args(argv)


def is_research_workspace(path: Path) -> bool:
    return path.is_dir() and all((path / name).is_file() for name in WORKSPACE_MARKER_FILES)


def managed_upgrade_paths(include: list[str]) -> list[str]:
    paths = list(UPGRADE_DEFAULT_PATHS)
    for name in include:
        if name not in paths:
            paths.append(name)
    return paths


def iter_managed_files(starter_root: Path, relative_dir: str) -> list[Path]:
    base = starter_root / relative_dir
    if not base.is_dir():
        return []
    files: list[Path] = []
    for source in base.rglob("*"):
        if not source.is_file():
            continue
        if should_skip(source.relative_to(starter_root)):
            continue
        files.append(source)
    return sorted(files, key=lambda path: path.as_posix())


def optional_backup_path(target: Path, relative: Path) -> Path:
    return target / ".replaced" / relative


def optional_upgrade_replacements(
    starter_root: Path,
    target: Path,
    paths: list[str],
    force_optional: bool,
) -> list[str]:
    target_resolved = target.resolve()
    replacements: list[str] = []
    for relative_dir in paths:
        if relative_dir not in UPGRADE_OPTIONAL_PATHS or not (starter_root / relative_dir).is_dir():
            continue
        for source in iter_managed_files(starter_root, relative_dir):
            relative = source.relative_to(starter_root)
            destination = target / relative
            if not is_contained_nonsymlink(destination, target_resolved):
                raise SystemExit(f"Refusing to write through symlink in workspace: {destination}")
            if destination.exists() and destination.is_dir():
                raise SystemExit(f"Cannot upgrade file over existing directory: {destination}")
            if not destination.is_file() or destination.read_bytes() == source.read_bytes():
                continue
            relative_posix = relative.as_posix()
            if not force_optional:
                raise SystemExit(
                    "Refusing to overwrite user-edited optional file without "
                    f"--force-optional: {relative_posix}"
                )
            backup = optional_backup_path(target, relative)
            if not is_contained_nonsymlink(backup, target_resolved):
                raise SystemExit(f"Refusing to write through symlink in workspace: {backup}")
            if backup.exists():
                raise SystemExit(
                    f"Refusing to overwrite existing optional backup: .replaced/{relative_posix}"
                )
            if backup.parent.exists() and not backup.parent.is_dir():
                raise SystemExit(f"Cannot create optional backup directory over existing file: {backup.parent}")
            replacements.append(relative_posix)
    return replacements


RETIRED_SCRIPTS_FILE = "_retired_scripts.py"
RETIRED_SCRIPT_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\.py")
RETIRED_SCRIPT_DIGEST_RE = re.compile(r"sha256:[0-9a-f]{64}")
RETIRED_SCRIPT_MAX_BYTES = 16 * 1024 * 1024


def retired_scripts(starter_root: Path) -> dict[str, frozenset[str]]:
    """Read the starter's retired-script table as data: name -> digests of every shipped version.

    The table lives in ``scripts/`` so it ships, deploys and is identified with the scripts
    themselves. It is parsed, never imported, and a starter without one retires nothing.
    """
    path = starter_root / "scripts" / RETIRED_SCRIPTS_FILE
    if not path.is_file() or path.is_symlink():
        return {}
    try:
        module = ast.parse(path.read_bytes(), filename=RETIRED_SCRIPTS_FILE)
        assignments = [node for node in module.body if isinstance(node, ast.Assign)]
        if (len(assignments) != 1 or len(assignments[0].targets) != 1
                or not isinstance(assignments[0].targets[0], ast.Name)
                or assignments[0].targets[0].id != "RETIRED_SCRIPTS"):
            raise ValueError("one RETIRED_SCRIPTS assignment is required")
        table = ast.literal_eval(assignments[0].value)
    except (OSError, SyntaxError, ValueError) as exc:
        raise SystemExit(f"Starter retired-script list is unreadable: {exc}") from None
    if not isinstance(table, dict):
        raise SystemExit("Starter retired-script list must map script names to digests.")
    # Case-insensitive file systems (macOS by default) resolve a retired name that differs from a
    # shipped one only in case to the shipped script, so names are compared casefolded.
    current = {source.name.casefold() for source in (starter_root / "scripts").glob("*.py")}
    result: dict[str, frozenset[str]] = {}
    folded: set[str] = set()
    for name, digests in table.items():
        if (not isinstance(name, str) or RETIRED_SCRIPT_NAME_RE.fullmatch(name) is None
                or not isinstance(digests, tuple) or not digests
                or not all(isinstance(value, str) and RETIRED_SCRIPT_DIGEST_RE.fullmatch(value) for value in digests)
                or len(set(digests)) != len(digests)):
            raise SystemExit(f"Starter retired-script list has an invalid entry: {name!r}")
        if name.casefold() in current:
            raise SystemExit(f"Starter retired-script list names a script the starter still ships: {name}")
        if name.casefold() in folded:
            raise SystemExit(f"Starter retired-script list names one script twice, differing only in case: {name}")
        folded.add(name.casefold())
        result[name] = frozenset(digests)
    return result


def read_retired_script(path: Path, info: os.stat_result) -> bytes:
    """Read one regular file without following a link, refusing a file that changes meanwhile."""
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        opened = os.fstat(descriptor)
        if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
            raise OSError("retired script changed while it was read")
        data = bytearray()
        while chunk := os.read(descriptor, 65536):
            data.extend(chunk)
            if len(data) > RETIRED_SCRIPT_MAX_BYTES:
                break
        return bytes(data)
    finally:
        os.close(descriptor)


def plan_retired_scripts(starter_root: Path, target: Path, paths: list[str], *, dry_run: bool) -> list[tuple[str, str]]:
    """Return ``(path, digest)`` for every retired script the upgrade will remove.

    Only names in the starter's retired-script table are considered, so any other extra
    file in ``scripts/`` is left exactly as before. A listed file is removed only when its
    bytes match a version that shipped. A listed path that differs from every shipped
    version, or that is a link, a directory or another non-regular file, refuses the whole
    upgrade before anything is written: unlike a managed script, which the upgrade replaces,
    a retired script has no successor, so its local edits would otherwise be lost.
    """
    if "scripts" not in paths:
        return []
    retired = retired_scripts(starter_root)
    scripts_dir = target / "scripts"
    if not retired or not (scripts_dir.exists() or scripts_dir.is_symlink()):
        return []
    if not is_contained_nonsymlink(scripts_dir, target.resolve()) or not scripts_dir.is_dir():
        raise SystemExit(f"Refusing to write through symlink in workspace: {scripts_dir}")
    removals: list[tuple[str, str]] = []
    conflicts: list[dict[str, str]] = []
    for name in sorted(retired):
        relative = f"scripts/{name}"
        destination = scripts_dir / name
        try:
            info = os.lstat(destination)
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode):
            conflicts.append({"path": relative, "reason": "symlink"})
        elif stat.S_ISDIR(info.st_mode):
            conflicts.append({"path": relative, "reason": "directory"})
        elif not stat.S_ISREG(info.st_mode):
            conflicts.append({"path": relative, "reason": "not_regular_file"})
        elif info.st_nlink != 1:
            # A hard-linked file has another name the upgrade does not own; leave both.
            conflicts.append({"path": relative, "reason": "hard_link"})
        else:
            try:
                observed = file_digest(read_retired_script(destination, info))
            except OSError as exc:
                raise UpgradeWriteError(Path(relative), exc) from None
            if observed in retired[name]:
                removals.append((relative, observed))
            else:
                conflicts.append({"path": relative, "reason": "modified"})
    if conflicts:
        shown = conflicts[:MAX_REPORTED_UPGRADE_BLOCKERS]
        summary = "; ".join(f"{item['path']} ({item['reason']})" for item in shown)
        if len(conflicts) > len(shown):
            summary += f"; and {len(conflicts) - len(shown)} more"
        prefix = "Upgrade would be refused" if dry_run else "Upgrade refused"
        raise UpgradeRefusedError(
            "UPGRADE_RETIRED_SCRIPT_CONFLICT",
            f"{prefix}: {summary}. The starter no longer ships these scripts, and the upgrade removes one "
            "only when it is a regular file identical to a version that shipped.",
            details={"paths": shown, "path_count": len(conflicts), "dry_run": dry_run},
        )
    return removals


def remove_retired_scripts(target: Path, removals: list[tuple[str, str]], dry_run: bool) -> list[str]:
    """Remove each planned retired script while it still holds the exact shipped bytes.

    Returns the paths this run removed (planned ones in a dry run); a path already gone is not one.
    """
    removed: list[str] = []
    for relative, expected in removals:
        if not dry_run:
            try:
                if not remove_file(target, relative, expected):
                    continue
            except EvidenceInvalid as exc:
                if str(exc) == "usage_materialization_failed" and isinstance(exc.__cause__, OSError):
                    raise UpgradeWriteError(Path(relative), exc.__cause__) from None
                raise UpgradeRefusedError(
                    "UPGRADE_RETIRED_SCRIPT_CONFLICT",
                    f"Upgrade refused: {relative} changed during the upgrade ({exc}).",
                    details={
                        "paths": [{"path": relative, "reason": "changed"}],
                        "path_count": 1,
                        "dry_run": False,
                        "preserved": (
                            "Managed scripts may already be refreshed; the changed retired script and every "
                            "retired script not yet removed were left in place, and the workspace version "
                            "marker and upgrade log were not advanced. Inspect the file and retry the upgrade."
                        ),
                    },
                ) from None
        removed.append(relative)
    return removed


def atomic_upgrade_write(destination: Path, contents: bytes, relative_path: Path) -> None:
    """Write one managed file without exposing partial destination contents."""
    temporary_path = destination.with_name(f".{destination.name}.tmp")
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary_path.write_bytes(contents)
        temporary_path.replace(destination)
    except OSError as exc:
        try:
            temporary_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise UpgradeWriteError(relative_path, exc) from None


def refresh_managed_path(
    starter_root: Path,
    target: Path,
    relative_dir: str,
    dry_run: bool,
    force_optional: bool = False,
    replaced: list[str] | None = None,
) -> tuple[list[str], list[str]]:
    target_resolved = target.resolve()
    created: list[str] = []
    updated: list[str] = []
    is_optional = relative_dir in UPGRADE_OPTIONAL_PATHS
    for source in iter_managed_files(starter_root, relative_dir):
        relative = source.relative_to(starter_root)
        destination = target / relative
        backup_created: Path | None = None
        # Fail closed before reading or writing the destination: refuse a planted
        # symlink at the destination, or a symlinked parent directory. A symlinked
        # parent would otherwise redirect both the `.tmp` write and the atomic
        # `replace` below outside the workspace; a symlinked leaf would be read
        # through by `is_file()`/`read_bytes()`. is_contained_nonsymlink is the
        # shared containment definition.
        if not is_contained_nonsymlink(destination, target_resolved):
            raise SystemExit(f"Refusing to write through symlink in workspace: {destination}")
        if destination.exists() and destination.is_dir():
            raise SystemExit(f"Cannot upgrade file over existing directory: {destination}")
        new_bytes = source.read_bytes()
        if destination.is_file():
            old_bytes = destination.read_bytes()
            if old_bytes == new_bytes:
                continue
            if is_optional and force_optional:
                backup = optional_backup_path(target, relative)
                if not is_contained_nonsymlink(backup, target_resolved):
                    raise SystemExit(f"Refusing to write through symlink in workspace: {backup}")
                if backup.exists():
                    raise SystemExit(
                        f"Refusing to overwrite existing optional backup: .replaced/{relative.as_posix()}"
                    )
                if not dry_run:
                    atomic_upgrade_write(backup, old_bytes, Path(".replaced") / relative)
                    backup_created = backup
                if replaced is not None:
                    replaced.append(relative.as_posix())
            updated.append(relative.as_posix())
        else:
            created.append(relative.as_posix())
        if not dry_run:
            try:
                atomic_upgrade_write(destination, new_bytes, relative)
            except UpgradeWriteError:
                if backup_created is not None:
                    try:
                        backup_created.unlink(missing_ok=True)
                    except OSError:
                        pass
                raise
    return created, updated


def starter_version_value(meta_path: Path) -> str | None:
    metadata = load_yaml(meta_path, "workspace-system.yml")
    workspace_system = metadata.get("workspace_system")
    if isinstance(workspace_system, dict) and isinstance(workspace_system.get("starter_version"), str):
        return workspace_system["starter_version"]
    return None


def workspace_contract_values(meta_path: Path, label: str) -> dict[str, str]:
    metadata = load_yaml(meta_path, label)
    workspace_system = metadata.get("workspace_system")
    if not isinstance(workspace_system, dict):
        raise SystemExit(f"{label} workspace_system must be a mapping; restore compatible metadata before upgrade")
    values: dict[str, str] = {}
    for field in ("starter_version", "schema_version", "compatible_research_yml_contract"):
        value = workspace_system.get(field)
        if not isinstance(value, str) or not value.strip():
            raise SystemExit(
                f"{label} workspace_system.{field} rejected value {value!r}; "
                "restore a non-empty version string before upgrade"
            )
        values[field] = value.strip()
    return values


def validate_upgrade_compatibility(starter_root: Path, target: Path) -> dict[str, dict[str, str]]:
    starter = workspace_contract_values(starter_root / "workspace-system.yml", "starter workspace-system.yml")
    workspace = workspace_contract_values(target / "workspace-system.yml", "target workspace-system.yml")
    checks = (
        (
            "schema_version",
            SUPPORTED_WORKSPACE_SCHEMA_VERSIONS,
            "workspace schema",
        ),
        (
            "compatible_research_yml_contract",
            SUPPORTED_RESEARCH_YML_CONTRACTS,
            "research.yml contract",
        ),
    )
    for field, supported, description in checks:
        for label, values in (("starter", starter), ("target", workspace)):
            if values[field] not in supported:
                allowed = ", ".join(supported)
                raise SystemExit(
                    f"{label} workspace-system.yml workspace_system.{field} rejected value "
                    f"{values[field]!r}; supported {description} version(s): {allowed}. "
                    "Use a compatible package release or an explicit reviewed migration."
                )
    if workspace["compatible_research_yml_contract"] != starter["compatible_research_yml_contract"]:
        raise SystemExit(
            "target workspace-system.yml workspace_system.compatible_research_yml_contract "
            f"rejected value {workspace['compatible_research_yml_contract']!r}; starter requires "
            f"{starter['compatible_research_yml_contract']!r}. Use a compatible intermediate upgrade."
        )
    return {"starter": starter, "target": workspace}


def sync_starter_version(target: Path, starter_root: Path, dry_run: bool) -> str | None:
    starter_meta = starter_root / "workspace-system.yml"
    target_meta = target / "workspace-system.yml"
    if not starter_meta.is_file() or not target_meta.is_file():
        return None
    new_version = starter_version_value(starter_meta)
    if new_version is None or new_version == starter_version_value(target_meta):
        return None
    if not dry_run:
        text = target_meta.read_text(encoding="utf-8")
        # Line-targeted replacement preserves the file's comments and formatting.
        updated = re.sub(
            r'(?m)^(\s*starter_version:\s*)"[^"]*"\s*$',
            lambda match: f'{match.group(1)}"{new_version}"',
            text,
            count=1,
        )
        if updated != text:
            target_meta.write_text(updated, encoding="utf-8", newline="\n")
    return new_version


def append_upgrade_log(
    target: Path,
    paths: list[str],
    created: list[str],
    updated: list[str],
    replaced: list[str],
    version: str | None,
    dry_run: bool,
    *,
    removed: list[str] | None = None,
) -> None:
    if dry_run:
        return
    log_path = target / "log.md"
    if not log_path.is_file():
        return
    date = datetime.now(timezone.utc).date().isoformat()
    version_line = f"- Starter version: `{version}`.\n" if version else ""
    entry = (
        f"## [{date}] upgrade | Refreshed starter-managed tooling\n\n"
        f"- Paths: {', '.join(paths)}.\n"
        f"- Created: {len(created)} file(s); updated: {len(updated)} file(s).\n"
        f"- Replaced optional files: {len(replaced)} file(s).\n"
        f"{retired_log_line(len(removed or ()))}"
        f"{version_line}"
    )
    append_log_entry(log_path, entry)


def retired_log_line(count: int) -> str:
    return f"- Removed retired scripts: {count} file(s).\n" if count else ""


def append_log_entry(log_path: Path, entry: str) -> None:
    """Append a rendered log entry atomically under the workspace log lock."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with workspace_lock(log_path.parent / ".locks" / "log.lock", purpose="activity log append"):
        handle = log_path.open("a+", encoding="utf-8")
        try:
            handle.seek(0)
            content = handle.read()
            if not content:
                prefix = "# Research Wiki Activity Log\n\n"
            elif content.endswith("\n\n"):
                prefix = ""
            elif content.endswith("\n"):
                prefix = "\n"
            else:
                prefix = "\n\n"
            handle.seek(0, 2)
            handle.write(prefix + entry + "\n")
        finally:
            handle.close()


def upgrade_workspace(
    starter_root: Path,
    target: Path,
    paths: list[str],
    dry_run: bool,
    force_optional: bool = False,
    transaction: Any = None,
) -> dict[str, Any]:
    if transaction is not None:
        if dry_run or force_optional:
            raise SystemExit("Recovery upgrade requires an explicit write plan without optional force.")
        return recover_upgrade_workspace(starter_root, target, paths, transaction)
    validate_starter_root(starter_root)
    if not is_research_workspace(target):
        raise SystemExit(
            f"Not a research workspace (missing {' / '.join(WORKSPACE_MARKER_FILES)}): {target}"
        )
    if target == starter_root or is_relative_to(target, starter_root):
        raise SystemExit("Refusing to upgrade the reusable starter root itself.")
    validate_upgrade_compatibility(starter_root, target)
    if dry_run:
        preflight_orchestration_dry_run(target)
    lock_path = upgrade_lock_path(target)
    lock_existed = lock_path.exists()
    lock_dir_existed = lock_path.parent.exists()
    lock_context = (
        nullcontext()
        if dry_run
        else workspace_lock(lock_path, purpose="workspace upgrade")
    )
    try:
        with lock_context, ExitStack() as held_sessions:
            if not dry_run:
                hold_orchestration_sessions(target, held_sessions)
            validate_upgrade_compatibility(starter_root, target)
            optional_upgrade_replacements(starter_root, target, paths, force_optional)
            retired = plan_retired_scripts(starter_root, target, paths, dry_run=dry_run)
            created_all: list[str] = []
            updated_all: list[str] = []
            replaced_all: list[str] = []
            for relative_dir in paths:
                if not (starter_root / relative_dir).is_dir():
                    continue
                created, updated = refresh_managed_path(
                    starter_root,
                    target,
                    relative_dir,
                    dry_run,
                    force_optional=force_optional,
                    replaced=replaced_all,
                )
                created_all.extend(created)
                updated_all.extend(updated)
            # Retired scripts go after every write, so a failed write leaves them in place, and a
            # rerun finds the same shipped bytes and finishes the removal.
            removed_all = remove_retired_scripts(target, retired, dry_run)
            version = sync_starter_version(target, starter_root, dry_run)
            if created_all or updated_all or removed_all or version:
                append_upgrade_log(target, paths, created_all, updated_all, replaced_all, version, dry_run,
                                   removed=removed_all)
    except BaseException:
        if not dry_run and not lock_existed:
            try:
                lock_path.unlink(missing_ok=True)
                if not lock_dir_existed:
                    lock_path.parent.rmdir()
            except OSError:
                pass
        raise
    return {"created": created_all, "updated": updated_all, "replaced": replaced_all, "removed": removed_all,
            "starter_version": version}


def _validate_upgrade_recovery(plan, journal, *, starter_root, target, paths):
    """Validate complete retained upgrade history before any fallback mutation."""
    import base64
    if plan is not None:
        exact_object(plan, {"schema_version", "generation", "paths", "config_sha256", "rows", "created", "updated",
                            "starter_version", "max_attempts", "predecessors", "deadline_utc"})
        if (plan["schema_version"] != "workspace-upgrade-recovery/v1" or plan["paths"] != paths
                or type(plan["max_attempts"]) is not int or not 1 <= plan["max_attempts"] <= 3
                or type(plan["rows"]) is not list or not 1 <= len(plan["rows"]) <= UPGRADE_RECOVERY_MAX_FILES):
            raise ValueError("Invalid recovery plan")
        digest(plan["config_sha256"])
        names = []
        removed = set()
        retired = retired_scripts(starter_root) if "scripts" in paths else {}
        for row in plan["rows"]:
            exact_object(row, {"path", "before", "after", "inline"})
            path = canonical_workspace_relative_path(row["path"], "recovery managed path")
            if path not in {"log.md", "workspace-system.yml"} and not any(path.startswith(prefix + "/") for prefix in paths):
                raise ValueError("Invalid recovery path")
            names.append(path)
            if row["after"] is None:
                # A removal is authorized by the starter's shipped digests, not by host predecessors.
                if (path.partition("/")[0] != "scripts" or row["before"] not in retired.get(path.partition("/")[2], ())
                        or row["inline"] is not None):
                    raise ValueError("Invalid retired script removal")
                removed.add(path)
                continue
            digest(row["after"])
            if row["before"] is not None:
                digest(row["before"])
            if path in {"log.md", "workspace-system.yml"}:
                raw = base64.b64decode(row["inline"], validate=True)
                if len(raw) > 262_144 or file_digest(raw) != row["after"]:
                    raise ValueError("Invalid inline recovery payload")
            elif row["inline"] is not None:
                raise ValueError("Unexpected inline recovery payload")
        if len(names) != len(set(names)):
            raise ValueError("Duplicate recovery paths")
        expected = {path.relative_to(starter_root).as_posix() for directory in paths for path in iter_managed_files(starter_root, directory)}
        expected.update(name for name in ("workspace-system.yml", "log.md") if (target / name).exists())
        if set(names) - removed != expected:
            raise ValueError("Incomplete recovery write closure")
        for row in plan["rows"]:
            if row["after"] is not None and row["before"] != row["after"] and (row["path"] not in plan["predecessors"] or plan["predecessors"][row["path"]] != row["before"]):
                raise ValueError("Invalid predecessor provenance")
    if journal is not None:
        exact_object(journal, {"attempts_used", "completed", "pending", "status", "reason", "terminal"})
        names = {row["path"] for row in plan["rows"]} if plan else set()
        if (type(journal["attempts_used"]) is not int or not 0 <= journal["attempts_used"] <= 3
                or type(journal["completed"]) is not list or len(journal["completed"]) != len(set(journal["completed"]))
                or not set(journal["completed"]).issubset(names) or journal["pending"] is not None and journal["pending"] not in names
                or journal["status"] not in {"prepared", "executing", "partial", "applied", "blocked_external"}
                or type(journal["terminal"]) is not bool or journal["terminal"] != (journal["status"] in {"applied", "blocked_external"})
                or journal["reason"] is not None and journal["reason"] not in {"publication_unknown", "attempt_limit", "package_or_plan_changed",
                    "configuration_changed", "installed_inputs_changed", "unexplained_workspace_edit", "closing_package_changed",
                    "closing_workspace_changed", "upgrade_preflight_refused"}):
            raise ValueError("Invalid recovery journal")


def _upgrade_recovery_result(status, terminal, recoverable, reason, attempts_used, plan_sha256):
    """Validate detached result metadata before publishing terminal success."""
    digest(plan_sha256)
    if (status not in {"applied", "partial", "blocked_external"} or type(terminal) is not bool
            or terminal != (status != "partial") or type(recoverable) is not bool or recoverable != (status != "applied")
            or type(attempts_used) is not int or not 0 <= attempts_used <= 3 or reason is not None and type(reason) is not str):
        raise ValueError("Invalid recovery result")
    return {"status": status, "terminal": terminal, "recoverable": recoverable, "reason": reason,
            "attempts_used": attempts_used, "plan_sha256": plan_sha256, "authorized": False, "evidence_accepted": False}


def recover_upgrade_workspace(starter_root: Path, target: Path, paths: list[str], transaction: Any) -> dict[str, Any]:
    """Apply a host-selected finite journal through the canonical upgrade owner.

    The transaction is trusted host code, never a JSON callback or a workspace
    discovery mechanism. Known predecessor hashes authorize replacements; an
    interrupted publication can be observed as the exact planned successor.
    """
    import base64

    if (target == starter_root or is_relative_to(target, starter_root)
            or not is_research_workspace(target) or not paths
            or len(paths) != len(set(paths)) or any(path not in {"scripts", *UPGRADE_OPTIONAL_PATHS} for path in paths)):
        raise SystemExit("Recovery upgrade target or paths refused.")
    validate_starter_root(starter_root)
    validate_upgrade_compatibility(starter_root, target)

    def read(root, relative, observed):
        info = observed.get(relative)
        return None if info is None else read_observed_file(root, relative, info)

    def current_digest(relative, observed):
        raw = read(target, relative, observed)
        return None if raw is None else file_digest(raw)

    def refusal(reason, journal):
        result = _upgrade_recovery_result("blocked_external", True, True, reason, journal["attempts_used"], plan_sha256)
        journal.update(status="blocked_external", reason=reason, terminal=True)
        transaction.save_journal(journal)
        return result

    with workspace_lock(upgrade_lock_path(target), purpose="journaled workspace upgrade"), ExitStack() as held:
        hold_orchestration_sessions(target, held)
        plan, journal = transaction.load_plan(), transaction.load_journal()
        _validate_upgrade_recovery(plan, journal, starter_root=starter_root, target=target, paths=paths)
        if plan is not None and journal is None:
            raise SystemExit("Recovery attempt history is missing; preserve the frozen intent.")
        if plan is None and journal is not None and journal["terminal"]:
            return {"status": journal["status"], "terminal": True, "recoverable": True,
                    "reason": journal["reason"], "attempts_used": journal["attempts_used"],
                    "authorized": False, "evidence_accepted": False}
        if plan is None:
            journal = {"attempts_used": 0, "completed": [], "pending": None,
                       "status": "prepared", "reason": None, "terminal": False}
            transaction.save_journal(journal)
            before, source = observe_tree(target), observe_tree(starter_root)
            files = {}
            for directory in paths:
                for path in iter_managed_files(starter_root, directory):
                    relative = path.relative_to(starter_root).as_posix()
                    files[relative] = read(starter_root, relative, source)
            removals = plan_retired_scripts(starter_root, target, paths, dry_run=False)
            if len(files) + len(removals) > UPGRADE_RECOVERY_MAX_FILES - 2:
                raise SystemExit("Recovery upgrade file bound exceeded.")
            meta = read(target, "workspace-system.yml", before)
            version = sync_starter_version(target, starter_root, True)
            if meta is not None:
                files["workspace-system.yml"] = re.sub(
                    r'''(?m)^(\s*starter_version:\s*)(?:"[^"]*"|'[^']*'|[^#\r\n]+)(\s*(?:#.*)?)$''',
                    lambda match: f'{match.group(1)}"{version}"{match.group(2)}', meta.decode(), count=1).encode() if version else meta
                if version and yaml.safe_load(files["workspace-system.yml"])["workspace_system"]["starter_version"] != version:
                    raise SystemExit("Recovery upgrade version marker cannot be migrated safely.")
            created = [name for name in files if name not in before and name != "workspace-system.yml"]
            updated = [name for name, raw in files.items() if name != "workspace-system.yml"
                       and name in before and read(target, name, before) != raw]
            log = read(target, "log.md", before)
            if log is not None:
                files["log.md"] = log
            if log is not None and (created or updated or removals or version):
                prefix = "# Research Wiki Activity Log\n\n" if not log else "" if log.endswith(b"\n\n") else "\n" if log.endswith(b"\n") else "\n\n"
                entry = (f"## [{datetime.now(timezone.utc).date().isoformat()}] upgrade | Refreshed starter-managed tooling\n\n"
                         f"- Paths: {', '.join(paths)}.\n- Created: {len(created)} file(s); updated: {len(updated)} file(s).\n"
                         "- Replaced optional files: 0 file(s).\n" + retired_log_line(len(removals))
                         + (f"- Starter version: `{version}`.\n" if version else ""))
                files["log.md"] = log + (prefix + entry + "\n").encode()
            rows = []
            predecessors = transaction.predecessors
            for relative, raw in sorted(files.items()):
                previous = read(target, relative, before)
                old_hash = None if previous is None else file_digest(previous)
                new_hash = file_digest(raw)
                if old_hash != new_hash and (relative not in predecessors or old_hash != predecessors[relative]):
                    raise SystemExit("Recovery upgrade has an unexplained predecessor: " + relative)
                if (old_hash != new_hash and relative.split("/")[0] in UPGRADE_OPTIONAL_PATHS
                        and (optional_backup_path(target, Path(relative)).exists() or optional_backup_path(target, Path(relative)).is_symlink())):
                    raise SystemExit("Recovery upgrade preserves existing replacement history: " + relative)
                rows.append({"path": relative, "before": old_hash, "after": new_hash,
                             "inline": base64.b64encode(raw).decode() if relative in {"log.md", "workspace-system.yml"} else None})
            # Removal rows keep schema v1: a version that predates them refuses such a plan in the same
            # validation step, with the same reason, that it would give an unknown schema name.
            rows.extend({"path": relative, "before": old_hash, "after": None, "inline": None}
                        for relative, old_hash in removals)
            rows.sort(key=lambda row: row["path"])
            plan = {"schema_version": "workspace-upgrade-recovery/v1", "generation": transaction.generation(),
                    "paths": paths, "config_sha256": file_digest(read(target, "research.yml", before)),
                    "rows": rows, "created": created, "updated": updated, "starter_version": version,
                    "max_attempts": transaction.max_attempts, "predecessors": predecessors,
                    "deadline_utc": transaction.operation_control.deadline_utc}
            if observe_tree(target) != before or observe_tree(starter_root) != source:
                raise SystemExit("Recovery upgrade inputs changed during planning.")
            # A fresh plan meets the same rules as a retained one, removals included.
            _validate_upgrade_recovery(plan, None, starter_root=starter_root, target=target, paths=paths)
            transaction.save_plan(plan)
        plan_sha256 = transaction.plan_sha256()
        if journal is None:
            journal = {"attempts_used": 0, "completed": [], "pending": None,
                       "status": "prepared", "reason": None, "terminal": False}
        if journal["terminal"]:
            if journal["status"] == "applied":
                current = observe_tree(target)
                if (plan["generation"] != transaction.generation()
                        or any(current_digest(row["path"], current) != row["after"] for row in plan["rows"])):
                    return {"status": "blocked_external", "terminal": True, "recoverable": True,
                            "reason": "historical_upgrade_not_current", "attempts_used": journal["attempts_used"],
                            "plan_sha256": plan_sha256, "authorized": False, "evidence_accepted": False}
            return {"status": journal["status"], "terminal": True, "recoverable": journal["status"] != "applied",
                    "reason": journal["reason"], "attempts_used": journal["attempts_used"],
                    "plan_sha256": plan_sha256, "authorized": False, "evidence_accepted": False}
        if (plan["generation"] != transaction.generation() or plan["paths"] != paths
                or plan["deadline_utc"] != transaction.operation_control.deadline_utc):
            return refusal("package_or_plan_changed", journal)
        if journal["attempts_used"] >= plan["max_attempts"]:
            return refusal("attempt_limit", journal)
        journal["attempts_used"] += 1
        transaction.save_journal(journal)
        try:
            observed, source = observe_tree(target), observe_tree(starter_root)
            if file_digest(read(target, "research.yml", observed)) != plan["config_sha256"]:
                return refusal("configuration_changed", journal)
            payloads = {}
            # All conflicts are checked before the first publication in this attempt.
            for row in sorted(plan["rows"], key=lambda row: (row["path"] in {"workspace-system.yml", "log.md"}, row["path"] == "log.md", row["path"])):
                if row["after"] is None:
                    info = observed.get(row["path"])
                    actual = None if info is None or not stat.S_ISREG(info[2]) else current_digest(row["path"], observed)
                    if (info is not None and not stat.S_ISREG(info[2]) or actual not in {row["before"], None}
                            or row["path"] in journal["completed"] and actual is not None):
                        return refusal("unexplained_workspace_edit", journal)
                    continue
                raw = base64.b64decode(row["inline"], validate=True) if row["inline"] is not None else read(starter_root, row["path"], source)
                if raw is None or file_digest(raw) != row["after"]:
                    return refusal("installed_inputs_changed", journal)
                current = read(target, row["path"], observed)
                actual = None if current is None else file_digest(current)
                if actual not in {row["before"], row["after"]} or row["path"] in journal["completed"] and actual != row["after"]:
                    return refusal("unexplained_workspace_edit", journal)
                payloads[row["path"]] = raw
            for row in sorted(plan["rows"], key=lambda row: (row["path"] in {"workspace-system.yml", "log.md"}, row["path"] == "log.md", row["path"])):
                if row["before"] == row["after"]:
                    continue
                transaction.checkpoint()
                journal.update(pending=row["path"], status="executing")
                transaction.save_journal(journal)
                guard = workspace_lock(target / ".locks/log.lock", purpose="journaled upgrade log publication") if row["path"] == "log.md" else nullcontext()
                with guard:
                    if row["after"] is None:
                        remove_file(target, row["path"], row["before"])
                    else:
                        publish_file(target, row["path"], payloads[row["path"]], row["before"],
                                     managed_placeholder=row["path"] == "skills/.gitkeep")
                if row["path"] not in journal["completed"]:
                    journal["completed"].append(row["path"])
                journal["pending"] = None
                transaction.save_journal(journal)
            if plan["generation"] != transaction.generation():
                return refusal("closing_package_changed", journal)
            closing = observe_tree(target)
            if any(current_digest(row["path"], closing) is not None if row["after"] is None
                   else file_digest(read(target, row["path"], closing)) != row["after"] for row in plan["rows"]):
                return refusal("closing_workspace_changed", journal)
            result = _upgrade_recovery_result("applied", True, False, None, journal["attempts_used"], plan_sha256)
            transaction.checkpoint()
            journal.update(status="applied", terminal=True, reason=None)
            transaction.save_journal(journal)
            return result
        except (Exception, SystemExit):
            retained = transaction.load_journal()
            _validate_upgrade_recovery(plan, retained, starter_root=starter_root, target=target, paths=paths)
            if retained is None:
                return _upgrade_recovery_result("blocked_external", True, True, "attempt_history_unavailable",
                                                journal["attempts_used"], plan_sha256)
            if retained is not None and retained["terminal"]:
                return _upgrade_recovery_result("blocked_external", True, True, "publication_unknown",
                                                retained["attempts_used"], plan_sha256)
            if retained is not None:
                journal = retained
            result = _upgrade_recovery_result("partial", False, True, "publication_unknown", journal["attempts_used"], plan_sha256)
            journal.update(status="partial", reason="publication_unknown", terminal=False)
            transaction.save_journal(journal)
            if journal["attempts_used"] >= plan["max_attempts"]:
                return refusal("attempt_limit", journal)
            return result


def print_upgrade_summary(
    target: Path,
    starter_root: Path,
    paths: list[str],
    result: dict[str, Any],
    dry_run: bool,
) -> None:
    print("Workspace upgrade:")
    print(f"- mode: {'dry run' if dry_run else 'write'}")
    print(f"- starter root: {starter_root}")
    print(f"- target: {target}")
    print(f"- managed paths: {', '.join(paths)}")
    for path in result["created"]:
        print(f"- {'would create' if dry_run else 'create'}: {path}")
    for path in result["updated"]:
        print(f"- {'would update' if dry_run else 'update'}: {path}")
    for path in result["replaced"]:
        print(f"- {'would replace optional file' if dry_run else 'replaced optional file'}: {path}")
    for path in result.get("removed", ()):
        print(f"- {'would remove retired script' if dry_run else 'removed retired script'}: {path}")
    if not result["created"] and not result["updated"] and not result.get("removed"):
        print("- no changes: workspace tooling already current")
    if result["starter_version"]:
        print(f"- {'would set' if dry_run else 'set'} starter version: {result['starter_version']}")
    try:
        lifecycle = load_workspace_module(_SCRIPT_DIR, "_domain_pack_lifecycle").inspect_workspace(target)
        lifecycle_state = lifecycle.get("state") if isinstance(lifecycle, dict) else "state_invalid"
    except (Exception, SystemExit):
        lifecycle_state = "state_invalid"
    if lifecycle_state == "legacy_untracked":
        print(
            "- warning: installed domain pack is legacy-untracked; "
            f"run evidence-wiki pack adopt --target {target} before refreshing it"
        )
    elif lifecycle_state not in {"none", "current"}:
        print(
            f"- warning: domain-pack lifecycle state is {lifecycle_state or 'state_invalid'}; "
            f"run evidence-wiki doctor --target {target} before refreshing it"
        )


def initializer_error_contract(
    message: str,
    *,
    operation: str,
    error_code: str | None = None,
    remediation: str | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return bounded remediation for init/upgrade failures without cleanup."""
    lower = message.lower()
    if "missing target path" in lower:
        selected_code = "VALUE_INVALID"
        selected_remediation = "Provide --target or workspace_init.target_path, preview with --dry-run, then retry."
        preserved = "Validation stopped before a target path was selected; no workspace files were written."
    elif "invalid yaml" in lower or "setup profile" in lower:
        selected_code = "CONFIG_INVALID"
        selected_remediation = (
            "Repair the YAML/profile field named in the message, then rerun the same command with --dry-run."
        )
        preserved = "Profile validation stopped before workspace initialization; no target files were written."
    elif "workspace-system.yml" in lower and ("supported" in lower or "compatible" in lower):
        selected_code = "CONFIG_INVALID"
        selected_remediation = (
            "Use a compatible package release or an explicit reviewed migration; do not force the upgrade."
        )
        preserved = "The compatibility check stopped before managed workspace files were replaced."
    else:
        selected_code = "WORKSPACE_UNREADABLE"
        selected_remediation = (
            f"Fix the rejected {operation} input or workspace state, inspect the target, and retry with --dry-run."
        )
        preserved = "No automatic cleanup was performed; inspect any existing target content before retrying."
    selected_details = {"operation": operation, "preserved": preserved}
    if details:
        selected_details.update(details)
    return error_envelope(
        error_code or selected_code,
        message,
        recoverable=True,
        remediation=remediation or selected_remediation,
        details=selected_details,
    )


def emit_initializer_error(
    message: str,
    *,
    operation: str,
    error_code: str | None = None,
    remediation: str | None = None,
    details: dict[str, Any] | None = None,
) -> int:
    """Render the shared envelope fields as readable, structured CLI text."""
    envelope = initializer_error_contract(
        message,
        operation=operation,
        error_code=error_code,
        remediation=remediation,
        details=details,
    )
    print(f"{envelope['error_code']}: {envelope['message']}", file=sys.stderr)
    print(f"Remediation: {envelope['remediation']}", file=sys.stderr)
    print(f"Preserved: {envelope['details']['preserved']}", file=sys.stderr)
    return 2


def emit_initializer_exit(exc: SystemExit, *, operation: str) -> int:
    """Render one validation ``SystemExit`` the same way for every front end.

    The direct script and the packaged ``evidence-wiki`` command both route their
    ``except SystemExit`` through here, so a refusal that carries its own code and
    remediation keeps them whichever one caught it. An exit without a message
    (``--help``, an ``argparse`` usage status) is not a refusal and propagates.
    """
    if isinstance(exc, ProviderRegistrationExit):
        # Checked before the generic branch: this refusal already knows its own stable
        # code and the install-or-repair route, which the sentence alone cannot express.
        return emit_initializer_error(
            str(exc),
            operation=operation,
            error_code=exc.error_code,
            remediation=exc.remediation,
            details=exc.details,
        )
    if not isinstance(exc.code, str):
        raise exc
    return emit_initializer_error(exc.code, operation=operation)


def upgrade_main(argv: list[str] | None = None) -> int:
    args = parse_upgrade_args(argv)
    starter_root = Path(args.starter_root).expanduser().resolve() if args.starter_root else default_starter_root()
    target = Path(args.target).expanduser().resolve() if args.target else Path.cwd()
    paths = managed_upgrade_paths(args.include)
    dry_run = bool(args.dry_run)
    result = upgrade_workspace(starter_root, target, paths, dry_run, force_optional=bool(args.force_optional))
    print_upgrade_summary(target, starter_root, paths, result, dry_run)
    if not dry_run:
        print(f"Upgraded research workspace: {target}")
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        options = resolve_options(parse_args(argv))
        initialize_workspace(options)
        return 0
    except LockUnavailableError as exc:
        print(f"{exc.error_code}: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        error_code = getattr(exc, "error_code", None)
        if error_code not in DOMAIN_PACK_LIFECYCLE_ERROR_CODES:
            raise
        details = getattr(exc, "details", None)
        return emit_initializer_error(
            str(getattr(exc, "message", str(exc))),
            operation="initialization",
            error_code=error_code,
            remediation=getattr(exc, "remediation", None) or remediation_for(error_code),
            details=details if isinstance(details, dict) else None,
        )


def entrypoint(argv: list[str] | None = None) -> int:
    """Normalize direct-script validation failures without changing ``main`` tests."""
    try:
        return main(argv)
    except SystemExit as exc:
        return emit_initializer_exit(exc, operation="initialization")


if __name__ == "__main__":
    raise SystemExit(entrypoint())
