"""Installable EvidenceWiki package.

The embeddable API is re-exported here (``from evidence_wiki import
Workspace``) but resolved *lazily*, via the PEP 562 module ``__getattr__``.
Importing the package therefore stays as cheap as it was before the API
existed, which matters because ``evidence_wiki.cli`` imports this package on
every command: an eager ``from .workspace import Workspace`` would pull the
facade tree into every CLI startup to serve callers that never touch it.
"""

from __future__ import annotations

import os as _os
import sys as _sys
from typing import TYPE_CHECKING, Any

from ._platform import require_supported as _require_supported

_require_supported(_os.name)

from . import _review_producer as _review_producer_owner

_review_producer_owner.initialize_package(_sys.modules[__name__])

__version__ = "1.1.2"

if TYPE_CHECKING:  # pragma: no cover - for type checkers only; never executed
    # Spelled as redundant aliases: ``__all__`` is derived from the table below
    # rather than written out, so this is what tells a static checker (and ruff)
    # that these names are deliberate re-exports and not dead imports.
    from . import errors as errors
    from . import verification as verification
    from ._contract import contract as contract
    from ._facades.diagnostics import fleet_status as fleet_status
    from ._facades.snapshots import verify_snapshot as verify_snapshot
    from .onboarding import Onboarding as Onboarding
    from .runtime_configuration import HostRuntime as HostRuntime
    from .workspace import Workspace as Workspace

# Attribute name -> (submodule to import, attribute on it, or ``None`` for the
# module itself). Keeping this a table rather than a chain of ``if`` branches
# means ``__all__`` and ``__dir__`` stay derivable from one source.
#
# Register a name here only once its module exists, so ``__all__`` stays true
# and ``from evidence_wiki import *`` cannot raise.
#
# ``contract`` resolves to ``._contract``, never a submodule spelled
# ``contract``: the import system binds a submodule onto its package the first
# time anything imports it, and ``cli`` does -- which would shadow the callable
# below with a module and make ``evidence_wiki.contract()`` fail by import
# order. The leading underscore keeps one meaning for the public name.
_LAZY_ATTRS: dict[str, tuple[str, str | None]] = {
    "host_qualification": ("._host_qualification", "host_qualification"),
    "HostBackupRecovery": (".operations_recovery", "HostBackupRecovery"),
    "ProtectedBackupService": (".operations_recovery", "ProtectedBackupService"),
    "recover_upgrade": (".operations_recovery", "recover_upgrade"),
    "protected_head": (".operations_recovery", "protected_head"),
    "OutcomeIngestion": (".outcome_observations", "OutcomeIngestion"),
    "ObservationSource": (".outcome_observations", "ObservationSource"),
    "ObservationVerifier": (".outcome_observations", "ObservationVerifier"),
    "SemanticJudgingPlan": (".semantic_contracts", "SemanticJudgingPlan"),
    "IntegrationDocumentation": (".integration_documentation", "IntegrationDocumentation"),
    "research_request": (".research_command_contracts", "research_request"),
    "AgentHostContext": (".agent_host_context", "AgentHostContext"),
    "Workspace": (".workspace", "Workspace"),
    "Onboarding": (".onboarding", "Onboarding"),
    "HostRuntime": (".runtime_configuration", "HostRuntime"),
    "RunPolicy": (".run_policy", "RunPolicy"),
    "ResearchExecution": (".research_execution", "ResearchExecution"),
    "OperationControl": (".operation_control", "OperationControl"),
    "ExecutionProfile": (".agent_execution", "ExecutionProfile"),
    "ArtifactDeliveryPlan": (".artifact_delivery_contracts", "ArtifactDeliveryPlan"),
    "ArtifactDestination": (".artifact_delivery_contracts", "ArtifactDestination"),
    "ExecutionRole": (".agent_execution", "ExecutionRole"),
    "CalibrationAuthority": (".qualification_calibration", "CalibrationAuthority"),
    "CalibrationSelection": (".calibration_registry", "CalibrationSelection"),
    "CalibrationPlan": (".calibration_registry", "CalibrationPlan"),
    "DisagreementPlan": (".disagreement_configuration", "DisagreementPlan"),
    "CalibratedEvaluators": (".calibration_registry", "CalibratedEvaluators"),
    "calibration_suite": (".qualification_calibration", "calibration_suite"),
    "ExecutionRoleScope": (".execution_roles", "ExecutionRoleScope"),
    "ExecutionRoleRegistry": (".execution_roles", "ExecutionRoleRegistry"),
    "ReviewContext": (".review_context", "ReviewContext"),
    "ServiceRepairBinding": (".service_repair_binding", "ServiceRepairBinding"),
    "NativeInputHandoff": (".protected_handoff", "NativeInputHandoff"),
    "ReadabilityPlan": (".readability_plan", "ReadabilityPlan"),
    "ReadabilityInputHandoff": (".readability_plan", "ReadabilityInputHandoff"),
    "ReadabilityCalibrationSelection": (".readability_plan", "ReadabilityCalibrationSelection"),
    "ReviewServicePlan": (".review_service_policy", "ReviewServicePlan"),
    "ReviewServiceRoute": (".review_service_policy", "ReviewServiceRoute"),
    "ReviewApplicationLease": (".review_application_lease", "ReviewApplicationLease"),
    "review_application_window": (".review_application_lease", "review_application_window"),
    "ReviewDelivery": (".review_delivery", "ReviewDelivery"),
    "ProtectedPages": (".review_page_operations", "ProtectedPages"),
    "create_review_context": (".review_context", "create_review_context"),
    "isolation_report": (".execution_roles", "isolation_report"),
    "ExecutionRoleLimit": (".agent_execution", "ExecutionRoleLimit"),
    "ExecutionSchedule": (".agent_execution", "ExecutionSchedule"),
    "ExecutionAttempt": (".agent_execution", "ExecutionAttempt"),
    "BoundedSubprocessExecutor": (".agent_execution", "BoundedSubprocessExecutor"),
    "DeterministicOfflineExecutor": (".agent_execution", "DeterministicOfflineExecutor"),
    "QualificationAuthority": (".agent_qualification", "QualificationAuthority"),
    "QualifiedEvaluators": (".agent_qualification", "QualifiedEvaluators"),
    "HostReviewSigner": (".agent_qualification", "HostReviewSigner"),
    "SigningIdentity": (".agent_qualification", "SigningIdentity"),
    "contract": ("._contract", "contract"),
    "errors": (".errors", None),
    "verification": (".verification", None),
    # Module-level rather than a handle method: it aggregates across many
    # workspaces, so no single handle owns it.
    "fleet_status": ("._facades.diagnostics", "fleet_status"),
    "verify_snapshot": ("._facades.snapshots", "verify_snapshot"),
}

__all__ = ["__version__", *sorted(_LAZY_ATTRS)]


def __getattr__(name: str) -> Any:
    """Resolve a lazily re-exported API name on first access (PEP 562)."""
    target = _LAZY_ATTRS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    from importlib import import_module

    module = import_module(target[0], __name__)
    value = module if target[1] is None else getattr(module, target[1])
    # Cache on the module so later lookups skip ``__getattr__`` entirely.
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_LAZY_ATTRS))
