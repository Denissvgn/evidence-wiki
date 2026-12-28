"""The final verifier refuses installation reports that are incomplete, foreign or for another version."""

import json
import shutil

import pytest

from tests.test_qualification_management import installation_reports, synthetic_verify
from tests.test_release_workflow import inline_python, run_inline_python
from tools import probe_installed_cli as installed_cli
from tools import verify_installed_artifacts as verification


def test_each_caller_gets_private_distributions_and_reports(tmp_path):
    """A change made for one case must not reach another through the shared build."""
    for name in ("first", "second"):
        (tmp_path / name).mkdir()
    dist, reports = installation_reports(tmp_path / "first")
    original = {path.name: path.read_bytes() for path in dist.iterdir()}
    for path in dist.iterdir():
        path.write_bytes(b"changed")
    reports["wheel"]["candidate_source"].clear()
    del reports["sdist"]
    dist, reports = installation_reports(tmp_path / "second")
    assert {path.name: path.read_bytes() for path in dist.iterdir()} == original
    assert set(reports) == {"wheel", "sdist"} and reports["wheel"]["candidate_source"]


@pytest.mark.parametrize("kind", ["wheel", "sdist"])
@pytest.mark.parametrize("defect", ["missing", "failed", "missing_case", "duplicate_case", "acceptance", "semantic",
                                   "no_refresh", "no_replay", "no_future_refusal", "originals_changed"])
def test_final_gate_requires_complete_html_qualification(tmp_path, kind, defect):
    dist, reports = installation_reports(tmp_path)
    installed = reports[kind]["checks"]["installed_" + kind]
    html = installed["html_usability"]
    if defect == "missing":
        del installed["html_usability"]
    elif defect == "failed":
        html["upgrade"]["html_upgrade"] = "failed"
    elif defect == "missing_case":
        html["fresh"]["cases"].pop()
    elif defect == "duplicate_case":
        html["fresh"]["cases"][-1] = dict(html["fresh"]["cases"][0])
    elif defect == "acceptance":
        html["fresh"]["cases"][0]["evidence_accepted"] = True
    elif defect == "semantic":
        html["fresh"]["cases"][0]["semantic_adequacy"] = "approved"
    elif defect == "no_refresh":
        html["fresh"]["cached_refresh"] = "not_run"
    elif defect == "no_replay":
        html["fresh"]["selected_replay"] = "not_run"
    elif defect == "no_future_refusal":
        html["upgrade"]["future_profile_refusal"] = "not_run"
    else:
        html["upgrade"]["originals_preserved"] = False
    evidence = tmp_path / "reports"
    for label, report in reports.items():
        directory = evidence / label
        directory.mkdir(parents=True)
        (directory / "summary.json").write_text(json.dumps(report))
    with pytest.raises(ValueError, match="HTML"):
        synthetic_verify(dist, evidence, commit="commit", run_id="run")


@pytest.mark.parametrize("defect", [None, "missing", "duplicate", "commit", "run", "inputs", "bytes", "unfinished",
                                    "missing-case", "duplicate-case", "wrong-outcome", "failed-command", "candidate-changed",
                                    "native-missing", "native-incomplete", "planned-missing", "planned-incomplete"])
def test_final_gate_requires_exact_bytes_and_every_scenario(tmp_path, defect):
    dist, reports = installation_reports(tmp_path)
    report = reports["sdist"]
    journeys_report = report["checks"]["installed_sdist"]["journeys"]
    if defect == "missing":
        reports.pop("sdist")
    elif defect == "native-missing":
        del report["checks"]["installed_sdist"]["native_initialization"]
    elif defect == "native-incomplete":
        report["checks"]["installed_sdist"]["native_initialization"]["controller_submission"] = "not_run"
    elif defect == "planned-missing":
        del report["checks"]["installed_sdist"]["planned_delegation"]
    elif defect == "planned-incomplete":
        report["checks"]["installed_sdist"]["planned_delegation"]["strict_bindings"] = "not_run"
    elif defect == "duplicate":
        reports["duplicate"] = report
    elif defect == "commit":
        report["workflow"]["GITHUB_SHA"] = "another"
    elif defect == "run":
        report["workflow"]["GITHUB_RUN_ID"] = "another"
    elif defect == "inputs":
        report["validation_inputs"].clear()
    elif defect == "bytes":
        report["wheel"]["sha256"] = "different"
    elif defect == "unfinished":
        report["selection_status"] = "running"
    elif defect == "missing-case":
        journeys_report["trials"].pop()
    elif defect == "duplicate-case":
        journeys_report["trials"].append(journeys_report["trials"][0])
    elif defect == "wrong-outcome":
        journeys_report["trials"][0]["actual_outcomes"] = {"q1": False}
    elif defect == "failed-command":
        report["commands"][0]["status"] = "timed_out"
    elif defect == "candidate-changed":
        journeys_report["candidate_unchanged"] = False
    evidence = tmp_path / "reports"
    for kind, row in reports.items():
        directory = evidence / kind
        directory.mkdir(parents=True)
        (directory / "summary.json").write_text(json.dumps(row))
    if defect:
        with pytest.raises(ValueError):
            synthetic_verify(dist, evidence, commit="commit", run_id="run")
    else:
        assert synthetic_verify(dist, evidence, commit="commit", run_id="run")["status"] == "passed"


@pytest.mark.parametrize("label", ["wheel", "sdist"])
@pytest.mark.parametrize("group", installed_cli.OUTCOME_CASES)
@pytest.mark.parametrize("defect", ["missing", "null", "list", "text", "extra"])
def test_final_gate_refuses_absent_or_malformed_installed_groups(tmp_path, label, group, defect):
    """Historical or malformed reports cannot imply unobserved installed behavior."""
    dist, reports = installation_reports(tmp_path)
    installed = reports[label]["checks"]["installed_" + label]
    if defect == "missing":
        del installed[group]
    elif defect == "extra":
        installed[group]["unobserved"] = "passed"
    else:
        installed[group] = {"null": None, "list": list(installed[group]), "text": "passed"}[defect]
    evidence = tmp_path / "reports"
    for kind, report in reports.items():
        directory = evidence / kind
        directory.mkdir(parents=True)
        (directory / "summary.json").write_text(json.dumps(report))
    with pytest.raises(ValueError, match=group):
        synthetic_verify(dist, evidence, commit="commit", run_id="run")


@pytest.mark.parametrize("defect", [None, "missing-version", "different-report-version", "different-requested-version"])
def test_release_reports_promote_only_the_explicitly_qualified_version(tmp_path, monkeypatch, defect):
    dist, reports = installation_reports(tmp_path)
    version = verification.__version__
    for report in reports.values():
        report["expected_version"] = version
    if defect == "missing-version":
        reports["sdist"].pop("expected_version")
    elif defect == "different-report-version":
        reports["sdist"]["expected_version"] = "9.9.9"
    evidence = tmp_path / "reports"
    for kind, report in reports.items():
        directory = evidence / kind
        directory.mkdir(parents=True)
        (directory / "summary.json").write_text(json.dumps(report))
    requested = "9.9.9" if defect == "different-requested-version" else version
    if defect:
        with pytest.raises(ValueError, match="version"):
            synthetic_verify(dist, evidence, commit="commit", run_id="run", expected_version=requested)
        return
    result = synthetic_verify(dist, evidence, commit="commit", run_id="run", expected_version=requested)
    candidate = tmp_path / "release-candidate"
    shutil.copytree(dist, candidate / "dist")
    (candidate / "artifact-validation.json").write_text(json.dumps(result))
    (tmp_path / "pyproject.toml").write_text(f'[project]\nversion="{version}"\n')
    monkeypatch.chdir(tmp_path)
    run_inline_python(inline_python("release-gate", "Verify the exact distribution bytes before promotion"))
