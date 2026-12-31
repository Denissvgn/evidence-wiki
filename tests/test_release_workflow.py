import fnmatch
import hashlib
import io
import itertools
import json
import os
import re
import shlex
import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest
import yaml

from tests._script_loader import load_module

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "publish.yml"
QUALIFICATION_PATH = WORKFLOW_PATH.with_name("qualify-release.yml")
CI_WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "ci.yml"
CORE_GATE_PATH = WORKFLOW_PATH.with_name("qualify-core.yml")
CORE_QUALIFICATION_PATH = WORKFLOW_PATH.with_name("qualify-core-release.yml")
CORE_PUBLISH_PATH = WORKFLOW_PATH.with_name("publish-core.yml")
VALIDATOR_PATH = REPO_ROOT / "tools" / "validate_installed_artifacts.py"
VALIDATOR = load_module("installed_artifact_validator_under_test", VALIDATOR_PATH)
PYPROJECT_PATH = REPO_ROOT / "pyproject.toml"
NOTICES_PATH = REPO_ROOT / "THIRD_PARTY_NOTICES.md"


def load_workflow(path=WORKFLOW_PATH) -> dict:
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    # PyYAML 1.1 treats the GitHub Actions key `on` as boolean true.
    workflow["on"] = workflow.pop(True)
    return workflow


def step_uses(job: dict) -> list[str]:
    return [step["uses"] for step in job.get("steps", []) if "uses" in step]


def conditional_matrix(value, *, local=False):
    if isinstance(value, list):
        return value
    choices = re.findall(r"'(\[[^']+\])'", value)
    assert len(choices) == 2 and "fromJSON" in value
    return json.loads(choices[0 if local else 1])


def expanded_matrix(matrix: dict) -> list[dict]:
    """Expand a matrix as GitHub does: cross the axes, drop exclusions, then extend matching cells."""
    axes = {name: values for name, values in matrix.items() if name not in {"include", "exclude"}}
    cells = [dict(zip(axes, values, strict=True)) for values in itertools.product(*axes.values())]
    cells = [cell for cell in cells
             if not any(all(cell[key] == value for key, value in row.items()) for row in matrix.get("exclude", []))]
    for row in matrix.get("include", []):
        matching = [cell for cell in cells if all(cell[key] == row[key] for key in axes if key in row)]
        assert matching, "an unmatched include row would add a cell of its own"
        for cell in matching:
            cell.update(row)
    return cells


FALLBACK_CONDITION = ("github.event_name != 'pull_request' || !github.event.pull_request.draft"
                      " && vars.LOCAL_CI_ENABLED != 'true'")
CONDITION_TOKEN = re.compile(r"\s+|&&|\|\||!=|==|startsWith\([A-Za-z_.]+, '[^']*'\)|!|\(|\)|'[^']*'|always\(\)"
                             r"|cancelled\(\)|[A-Za-z_][A-Za-z_.-]*")


def job_runs(condition: str, context: dict) -> bool:
    """Evaluate a job condition with GitHub's precedence: `!`, then comparison, `&&`, `||`."""
    text = condition.strip()
    if text.startswith("${{") and text.endswith("}}"):
        text = text[3:-2]
    words, negate, position = [], False, 0
    while position < len(text):
        match = CONDITION_TOKEN.match(text, position)
        assert match, f"unsupported condition syntax: {text[position:]!r}"
        token, position = match.group(), match.end()
        if token.isspace():
            continue
        if token == "!":
            negate = True
            continue
        if token in {"&&", "||", "==", "!=", "(", ")"}:
            assert not negate, "negation must apply to one operand"
            words.append({"&&": "and", "||": "or"}.get(token, token))
            continue
        operand = {"always()": "True", "cancelled()": "False"}.get(token)
        if token.startswith("startsWith("):
            # GitHub's string functions ignore case.
            name, prefix = token[len("startsWith("):-2].split(", '")
            operand = str(context[name].lower().startswith(prefix.lower()))
        if operand is None:
            operand = token if token.startswith("'") else repr(context[token])
        words.append(f"(not {operand})" if negate else operand)
        negate = False
    return eval(" ".join(words), {"__builtins__": {}})  # noqa: S307 - restricted to the tokens above.


def test_pypi_workflow_can_only_start_from_a_published_release() -> None:
    workflow = load_workflow()

    assert workflow["on"] == {"release": {"types": ["published"]}}
    assert "workflow_dispatch" not in workflow["on"]
    assert "push" not in workflow["on"]


def test_publish_job_is_downstream_of_the_release_gate() -> None:
    workflow = load_workflow()
    release_gate = workflow["jobs"]["release-gate"]
    publish = workflow["jobs"]["publish-to-pypi"]

    assert publish["needs"] == "release-gate"
    assert publish["environment"] == {
        "name": "pypi",
        "url": "https://pypi.org/p/evidence-wiki",
    }
    assert release_gate.get("permissions", {}).get("id-token") is None
    assert release_gate["uses"] == "./.github/workflows/qualify-release.yml"
    assert release_gate["with"] == {"release-tag": "${{ github.event.release.tag_name }}"}
    assert "secrets" not in release_gate
    assert publish["permissions"] == {"id-token": "write"}
    assert any(use.startswith("pypa/gh-action-pypi-publish@") for use in step_uses(publish))
    assert not any(use.startswith("pypa/gh-action-pypi-publish@") for use in step_uses(release_gate))


def test_release_checks_fan_out_from_identity_and_all_gate_promotion() -> None:
    jobs = load_workflow(QUALIFICATION_PATH)["jobs"]
    producers = {"release-tests", "release-build", "release-scale"}
    for producer in producers - {"release-tests"}:
        assert jobs[producer]["needs"] == "release-identity"
    assert set(jobs["release-tests"]["needs"]) == {"release-identity", "compatibility"}
    assert set(jobs["release-artifacts"]["needs"]) == {"release-artifacts-wheel", "release-artifacts-sdist"}
    for kind in ("wheel", "sdist"):
        assert set(jobs["release-artifacts-"+kind]["needs"]) == {"release-identity", "release-build"}
    assert set(jobs["release-gate"]["needs"]) == producers | {"compatibility", "release-identity", "release-artifacts"}
    publication = load_workflow()["jobs"]
    assert publication["publish-to-pypi"]["needs"] == "release-gate"
    for job in jobs.values():
        assert "if" not in job and not job.get("continue-on-error", False)
        assert job.get("permissions", {}).get("id-token") is None
        assert "environment" not in job
        for step in job.get("steps", []):
            assert not step.get("continue-on-error", False)
            if "actions/checkout@" in step.get("uses", ""):
                assert step["with"]["ref"] == "${{ github.sha }}"
                assert step["with"]["persist-credentials"] is False
    publisher = publication["publish-to-pypi"]
    assert not any("run" in step or "actions/checkout@" in step.get("uses", "") for step in publisher["steps"])


def test_release_shards_are_complete_and_retries_keep_diagnostics() -> None:
    jobs = load_workflow(QUALIFICATION_PATH)["jobs"]
    test, gate = jobs["release-tests"], jobs["release-gate"]
    assert test["strategy"] == {"fail-fast": False, "matrix": {"shard": [1, 2, 3, 4, 5, 6, 7, 8]}}
    # The release runs CI's Linux plan, whose shard times are known to fit the job limit.
    ci_cells = expanded_matrix(load_workflow(CI_WORKFLOW_PATH)["jobs"]["test"]["strategy"]["matrix"])
    assert [(cell["shard"], cell["shards"], cell["workers"]) for cell in ci_cells if cell["os"] == "ubuntu-latest"] == [
        (shard, 8, 2) for shard in test["strategy"]["matrix"]["shard"]]
    run = next(step for step in test["steps"] if "tools/run_test_groups.py" in step.get("run", ""))
    assert shlex.split(run["run"].replace("\\\n", " ").replace("${{ matrix.shard }}", "SHARD")) == [
        ".venv/bin/python", "tools/run_test_groups.py", "--group-size", "48", "--assignment", "balanced", "--workers", "2",
        "--shard-count", "8", "--shard-index", "SHARD"]
    uploads = [step for step in test["steps"] if "actions/upload-artifact@" in step.get("uses", "")]
    manifest = next(step for step in uploads if step["with"]["path"] == "suite-evidence/manifest.json")
    diagnostics = next(step for step in uploads if step["with"]["path"] == "suite-evidence/")
    assert "if" not in manifest
    assert manifest["with"]["if-no-files-found"] == "error" and manifest["with"]["overwrite"] is True
    assert "github.run_id" in manifest["with"]["name"] and "github.run_attempt" not in manifest["with"]["name"]
    assert diagnostics["if"] == "always()" and "overwrite" not in diagnostics["with"]
    assert "github.run_attempt" in diagnostics["with"]["name"] and "matrix.shard" in diagnostics["with"]["name"]
    assert diagnostics["with"]["retention-days"] == 90
    steps = gate["steps"]
    download = next(step for step in steps if "pattern" in step.get("with", {}))
    verify = next(step for step in steps if "tools.verify_test_shards" in step.get("run", ""))
    promote = next(step for step in steps if step["name"] == "Store verified distributions")
    assert download["with"]["pattern"] == manifest["with"]["name"].replace("${{ matrix.shard }}", "*")
    assert steps.index(download) < steps.index(verify) < steps.index(promote)
    assert verify["env"] == {"SUITE_COMMIT": "${{ github.sha }}", "SUITE_RUN_ID": "${{ github.run_id }}"}
    command = shlex.split(verify["run"].replace("\\\n", " "))
    assert command[command.index("--shard-count") + 1] == "8"
    assert command[command.index("--group-size") + 1] == "48"
    assert command[command.index("--assignment") + 1] == "balanced"
    assert command[command.index("--platform") + 1] == "Linux/X64/3.14"


def inline_python(job_name: str, step_name: str) -> str:
    steps = load_workflow(QUALIFICATION_PATH)["jobs"][job_name]["steps"]
    command = next(step["run"] for step in steps if step["name"] == step_name)
    return command.split("<<'PY'\n", 1)[1].rsplit("\nPY", 1)[0]


def run_inline_python(code: str) -> None:
    exec(compile(code, str(QUALIFICATION_PATH), "exec"), {})  # noqa: S102 - exercise the checked-in workflow guard.


@pytest.mark.parametrize("defect", [None, "commit", "tag", "name", "version", "changelog", "undated", "missing-tag", "rehearsal"])
def test_release_identity_checks_run_against_the_event_commit(tmp_path, monkeypatch, defect):
    project = "other-project" if defect == "name" else "evidence-wiki"
    (tmp_path / "pyproject.toml").write_text(f'[project]\nname = "{project}"\nversion = "0.7.1"\n')
    package = tmp_path / "src/evidence_wiki"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text('__version__ = "0.7.2"\n' if defect == "version" else '__version__ = "0.7.1"\n')
    heading = "# Changelog\n" if defect == "changelog" else "## 0.7.1 - Unreleased\n" if defect == "undated" else "## 0.7.1 - 2026-09-13\n"
    (tmp_path / "CHANGELOG.md").write_text(heading)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("RELEASE_TAG", "v0.7.2" if defect == "tag" else "v0.7.1")
    monkeypatch.setenv("RELEASE_COMMIT", "a" * 40)
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    if defect in {"missing-tag", "rehearsal"}:
        monkeypatch.setenv("RELEASE_TAG", "")
        monkeypatch.setenv("GITHUB_EVENT_NAME", "release" if defect == "missing-tag" else "pull_request")

    def checkout_commit(command, **kwargs):
        assert command == ["git", "rev-parse", "HEAD"] and kwargs == {"text": True}
        return ("b" if defect == "commit" else "a") * 40 + "\n"

    monkeypatch.setattr(subprocess, "check_output", checkout_commit)
    code = inline_python("release-identity", "Validate release identity")
    if defect not in {None, "rehearsal"}:
        with pytest.raises(SystemExit):
            run_inline_python(code)
    else:
        run_inline_python(code)
        assert (tmp_path / "output").read_text() == "version=0.7.1\n"


def test_release_rehearsal_has_no_publishing_authority():
    workflow = load_workflow(QUALIFICATION_PATH)
    assert set(workflow["on"]) == {"workflow_call", "workflow_dispatch"}
    assert workflow["on"]["workflow_call"]["inputs"]["release-tag"] == {
        "description": "Exact tag supplied by the publication workflow", "required": True, "type": "string"}
    assert "pull_request" not in workflow["on"]
    assert workflow["permissions"] == {"contents": "read"}
    for job in workflow["jobs"].values():
        assert "environment" not in job and "secrets" not in job
        assert job.get("permissions", {}).get("id-token") is None
        assert not any("pypi-publish" in action for action in step_uses(job))


def test_release_artifact_matrix_runs_the_same_bounded_gate_as_ci():
    shared=load_workflow(REPO_ROOT/'.github/workflows/qualify-installation.yml')
    job=shared['jobs']['installation']
    step=next(step for step in job['steps'] if 'tools/validate_installed_artifacts.py' in step.get('run',''))
    assert step['timeout-minutes'] < job['timeout-minutes']
    assert '--custody-output "$GITHUB_OUTPUT"' in step['run']
    assert '--journey-workers 3' in step['run'] and '--case-timeout 1200' in step['run'] and '--journey-timeout 5400' in step['run']
    for path,group in ((QUALIFICATION_PATH,'release-artifacts'),(CI_WORKFLOW_PATH,'installed')):
        jobs=load_workflow(path)['jobs']
        assert jobs[group]['needs']==[group+'-wheel',group+'-sdist']
        for kind in ('wheel','sdist'):
            producer=jobs[group+'-'+kind]
            assert producer['uses']=='./.github/workflows/qualify-installation.yml'
            assert producer['with']['artifact']==kind
            if group=='release-artifacts':
                assert producer['with']['expected-version']=='${{ needs.release-identity.outputs.version }}'
            assert jobs[group]['outputs'][kind+'-report-sha256']=='${{ needs.'+group+'-'+kind+'.outputs.report-sha256 }}'
    success=next(step for step in job['steps'] if 'upload-artifact@' in step.get('uses','') and 'if' not in step)
    diagnostic=next(step for step in job['steps'] if step.get('if')=='always()' and 'upload-artifact@' in step.get('uses',''))
    assert success['with']['path']=='reports/installed-artifacts/'
    assert 'inputs.artifact' in success['with']['name'] and success['with']['overwrite'] is True
    assert 'github.run_attempt' not in success['with']['name']
    assert 'github.run_attempt' in diagnostic['with']['name']


@pytest.mark.parametrize("defect", [None, "bytes", "name", "version", "missing", "extra", "duplicate", "partial", "selection", "artifact"])
def test_promoted_distributions_are_exactly_the_validated_bytes(tmp_path, monkeypatch, defect):
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "0.7.1"\n')
    candidate = tmp_path / "release-candidate"
    dist = candidate / "dist"
    dist.mkdir(parents=True)
    payloads = {"wheel": ("evidence_wiki-0.7.1-py3-none-any.whl", b"validated wheel"),
                "sdist": ("evidence_wiki-0.7.1.tar.gz", b"validated source archive")}
    report = {"expected_version": "0.7.1", "status": "passed", "artifact": "both", "selection_status": "passed"}
    for kind, (name, content) in payloads.items():
        (dist / name).write_bytes(content)
        report[kind] = {"name": name, "sha256": hashlib.sha256(content).hexdigest()}
    if defect == "bytes":
        (dist / payloads["wheel"][0]).write_bytes(b"replaced wheel")
    elif defect == "name":
        report["wheel"]["name"] = "different.whl"
    elif defect == "version":
        report["expected_version"] = "0.7.2"
    elif defect == "missing":
        (dist / payloads["sdist"][0]).unlink()
    elif defect == "extra":
        (dist / "internal-report.json").write_text("{}")
    elif defect == "duplicate":
        (dist / "another.whl").write_bytes(b"extra wheel")
    elif defect == "partial":
        report["status"] = "partial"
    elif defect == "selection":
        report["selection_status"] = "incomplete"
    elif defect == "artifact":
        report["artifact"] = "wheel"
    (candidate / "artifact-validation.json").write_text(json.dumps(report))
    monkeypatch.chdir(tmp_path)
    code = inline_python("release-gate", "Verify the exact distribution bytes before promotion")
    if defect:
        with pytest.raises(SystemExit):
            run_inline_python(code)
    else:
        run_inline_python(code)


def test_release_gate_checks_identity_quality_and_runs_the_shared_artifact_gate() -> None:
    text = WORKFLOW_PATH.read_text(encoding="utf-8") + QUALIFICATION_PATH.read_text(encoding="utf-8") + (REPO_ROOT/".github/workflows/qualify-installation.yml").read_text(encoding="utf-8")

    for required in (
        "github.event.release.tag_name",
        'project["version"]',
        "src/evidence_wiki/__init__.py",
        "CHANGELOG.md",
        "tools/run_test_groups.py",
        "-m ruff check .",
        "tools/sync_vendored_scripts.py --check",
        "tools/build_core.py --check",
        "git diff --check",
        "-m twine check",
        "tools/validate_installed_artifacts.py",
        "--dist-dir dist",
        '--expected-version "$EXPECTED_VERSION"',
        "-m tools.verify_installed_artifacts",
        "artifact-validation.json",
    ):
        assert required in text
    # The inline copies are gone: the workflow must not carry its own smoke again.
    assert "pip install dist/*.whl" not in text
    assert "import pypdf" not in text
    assert "--skip-sdist" not in text and "--membership-only" not in text


def test_ci_runs_the_same_shared_artifact_gate_as_the_release() -> None:
    text = CI_WORKFLOW_PATH.read_text(encoding="utf-8") + (REPO_ROOT/".github/workflows/qualify-installation.yml").read_text(encoding="utf-8")

    assert "tools/validate_installed_artifacts.py --dist-dir dist" in text
    assert "pip install dist/*.whl" not in text
    assert "import pypdf" not in text


def test_ci_shards_cover_every_platform_and_gate_packaging_on_complete_results() -> None:
    workflow = yaml.safe_load(CI_WORKFLOW_PATH.read_text(encoding="utf-8"))
    test, package = workflow["jobs"]["test"], workflow["jobs"]["package"]
    build, installed = workflow["jobs"]["build"], workflow["jobs"]["installed"]
    cells = expanded_matrix(test["strategy"]["matrix"])
    assert {(cell["os"], cell["python-version"]) for cell in cells} == {("ubuntu-latest", "3.14.7"), ("macos-latest", "3.14.7")}
    plans = {}
    for cell in cells:
        assert set(cell) == {"os", "shard", "name", "python-version", "shards", "workers"}
        plans.setdefault(cell["os"], []).append((cell["shard"], cell["shards"], cell["workers"]))
    # Every platform runs each shard of its own plan exactly once.
    for rows in plans.values():
        assert sorted(shard for shard, _, _ in rows) == list(range(1, rows[0][1] + 1))
        assert len({(shards, workers) for _, shards, workers in rows}) == 1 and rows[0][2] >= 1
    # The account runs at most five macOS jobs at once; a sixth shard would only wait.
    assert len(plans["macos-latest"]) <= 5
    for job in (test, workflow["jobs"]["compatibility"]):
        assert job["if"] == FALLBACK_CONDITION
    assert test["strategy"]["fail-fast"] is False
    assert test["needs"] == "compatibility"
    assert set(package["needs"]) == {"compatibility", "test", "build", "installed"}
    assert "!cancelled()" in package["if"] and "LOCAL_CI_ENABLED != 'true'" in package["if"]
    assert "github.event_name != 'pull_request'" in package["if"]
    assert "needs" not in build and installed["needs"] == ["installed-wheel", "installed-sdist"]
    for kind in ("wheel", "sdist"):
        assert workflow["jobs"]["installed-"+kind]["needs"] == "build" or workflow["jobs"]["installed-"+kind]["needs"] == ["build"]
    require = package["steps"][0]["run"]
    assert all("test '${{ needs." + name + ".result }}' = success" in require
               for name in ("compatibility", "test", "build", "installed"))
    commands = [step["run"] for step in test["steps"] if "tools/run_test_groups.py" in step.get("run", "")]
    assert len(commands) == 1
    command = commands[0]
    assert "--shard-count ${{ matrix.shards }} --shard-index ${{ matrix.shard }}" in command and "--group-size 48" in command
    assert "--assignment balanced" in command and "--workers ${{ matrix.workers }}" in command
    assert ".venv/bin/python" in command and "--timeout" not in command
    assert "-m ruff check ." in command and "sync_vendored_scripts.py --check" in command
    assert "build_core.py --check" in command
    assert all("runner.os" not in step.get("if", "") for step in test["steps"])
    upload = next(step for step in test["steps"] if step.get("with", {}).get("path") == "suite-evidence/")
    assert upload["if"] == "always()"
    assert upload["with"]["name"].endswith("-shard-${{ matrix.shard }}")
    assert upload["with"]["retention-days"] == 90
    assert "github.run_attempt" in upload["with"]["name"] and "overwrite" not in upload["with"]
    # A retried shard replaces only its own successful manifest; diagnostics stay per attempt.
    manifest = next(step for step in test["steps"] if step.get("with", {}).get("path") == "suite-evidence/manifest.json")
    assert "if" not in manifest and manifest["with"]["overwrite"] is True
    assert manifest["with"]["if-no-files-found"] == "error" and "github.run_attempt" not in manifest["with"]["name"]
    assert test["steps"].index(manifest) < test["steps"].index(upload)
    steps = package["steps"]
    downloads = [step for step in steps if step.get("with", {}).get("pattern", "").startswith("suite-")]
    gate = next(step for step in steps if "-m tools.verify_test_shards" in step.get("run", ""))
    artifact_gate = next(step for step in steps if "tools.verify_installed_artifacts" in step.get("run", ""))
    assert all(steps.index(download) < steps.index(gate) < steps.index(artifact_gate) for download in downloads)
    assert [download["with"] for download in downloads] == [
        {"pattern": "suite-${{ github.sha }}-" + system + "-*-shard-*", "path": "suite-shards/" + system.lower() + "/"}
        for system in ("Linux", "macOS")]
    for system, download in zip(("Linux", "macOS"), downloads, strict=True):
        stored, kept = (step["with"]["name"].replace("${{ runner.os }}", system) for step in (manifest, upload))
        assert [fnmatch.fnmatchcase(stored, row["with"]["pattern"]) for row in downloads] == [row is download for row in downloads]
        assert not any(fnmatch.fnmatchcase(kept, row["with"]["pattern"]) for row in downloads)
    assert gate["env"] == {"SUITE_COMMIT": "${{ github.sha }}", "SUITE_RUN_ID": "${{ github.run_id }}"}
    commands = [shlex.split(line) for line in gate["run"].replace("\\\n", " ").splitlines()]
    assert [(command[command.index("--platform") + 1], command[command.index("--evidence") + 1],
             int(command[command.index("--shard-count") + 1])) for command in commands] == [
        ("Linux/X64/3.14", "suite-shards/linux", len(plans["ubuntu-latest"])),
        ("macOS/ARM64/3.14", "suite-shards/macos", len(plans["macos-latest"]))]
    for command in commands:
        assert command[command.index("--group-size") + 1] == "48" and command.count("--platform") == 1
        assert command[command.index("--assignment") + 1] == "balanced"


def test_local_mode_keeps_required_native_peer_and_authenticated_evidence():
    jobs = load_workflow(CI_WORKFLOW_PATH)["jobs"]
    for name in ("linux-native", "local-evidence"):
        assert "LOCAL_CI_ENABLED == 'true'" in jobs[name]["if"]
        assert "github.event_name == 'pull_request'" in jobs[name]["if"]
        assert not jobs[name].get("continue-on-error", False)
    native = jobs["linux-native"]
    run = next(step["run"] for step in native["steps"] if "linux_architecture_probe.py" in step.get("run", ""))
    assert '--architecture "$PEER_ARCH"' in run
    assert "LOCAL_CI_LINUX_ARCH" in native["runs-on"] and "ubuntu-24.04-arm" in native["runs-on"]
    evidence = jobs["local-evidence"]
    checkout = next(step for step in evidence["steps"] if "actions/checkout@" in step.get("uses", ""))
    assert "pull_request.base.sha" in checkout["with"]["ref"]
    verify = next(step["run"] for step in evidence["steps"] if "check_local_ci_status.py" in step.get("run", ""))
    assert '--native-peer native-peer/summary.json' in verify
    required = jobs["required"]
    assert required["if"] == "${{ always() && !github.event.pull_request.draft }}"
    assert set(required["needs"]) == {"compatibility", "test", "package", "local-evidence", "linux-native", "core"}
    command = required["steps"][0]["run"]
    local, fallback = command.split('if [ "$LOCAL_MODE" = true ]; then', 1)[1].split("else", 1)
    for status in ("LOCAL_EVIDENCE", "NATIVE_PEER"):
        assert f'test "${status}" = success' in local and status not in fallback
    for status in ("FALLBACK_COMPATIBILITY", "FALLBACK_TESTS", "FALLBACK_PACKAGE"):
        assert f'test "${status}" = success' in fallback and status not in local
    # Only the core gate is required before the mode is chosen, so both arms require it.
    assert command.split("if [", 1)[0].strip() == 'test "$CORE_DISTRIBUTION" = success'


def test_only_a_run_of_the_required_policy_bears_the_name_that_main_requires():
    """A skipped required check counts as passed, also after a draft is marked ready, so a draft must not report that name."""
    jobs = load_workflow(CI_WORKFLOW_PATH)["jobs"]
    draft, other = re.fullmatch(
        r"\$\{\{ github\.event\.pull_request\.draft && '([^']+)' \|\| '([^']+)' \}\}", jobs["required"]["name"]).groups()
    assert other == "Required CI" != draft
    assert all("Required CI" not in job.get("name", name) for name, job in jobs.items() if name != "required")


@pytest.mark.parametrize("local", [None, "true"])
@pytest.mark.parametrize("event,draft", [("push", None), ("workflow_dispatch", None), ("pull_request", False),
                                         ("pull_request", True)])
def test_draft_pull_requests_run_no_hosted_job_and_every_mergeable_head_runs_one_policy(event, draft, local):
    workflow = load_workflow(CI_WORKFLOW_PATH)
    assert workflow["on"]["pull_request"]["types"] == [
        "opened", "synchronize", "reopened", "ready_for_review", "converted_to_draft"]
    # Converting back to a draft starts a run in the same group, which cancels the running one.
    assert workflow["concurrency"] == {"group": "ci-${{ github.workflow }}-${{ github.ref }}", "cancel-in-progress": True}
    jobs = workflow["jobs"]
    fallback = {"compatibility", "test", "build", "installed-wheel", "installed-sdist", "installed", "package"}
    local_mode = {"linux-native", "local-evidence"}
    both_modes = {"core", "required"}
    assert set(jobs) == fallback | local_mode | both_modes | {"frozen-reference"}
    context = {"github.event_name": event, "github.event.pull_request.draft": draft, "vars.LOCAL_CI_ENABLED": local}
    running = {name for name, job in jobs.items() if job_runs(job["if"], context)}
    if draft:
        expected = set()
    elif event == "pull_request" and local == "true":
        expected = local_mode | both_modes
    else:
        expected = fallback | both_modes
    # The frozen-copy comparison runs in either mode; on a push the reference is the pushed commit.
    if not draft and event != "push":
        expected |= {"frozen-reference"}
    assert running == expected


def frozen_reference_job() -> dict:
    return load_workflow(CI_WORKFLOW_PATH)["jobs"]["frozen-reference"]


def test_frozen_reference_job_runs_both_comparisons_with_history_outside_the_required_policy():
    workflow = load_workflow(CI_WORKFLOW_PATH)
    job = workflow["jobs"]["frozen-reference"]
    assert "frozen-reference" not in workflow["jobs"]["required"]["needs"]
    assert "needs" not in job and "permissions" not in job and workflow["permissions"] == {"contents": "read"}
    assert job["runs-on"] == "ubuntu-latest" and job["timeout-minutes"] == 15
    assert not job.get("continue-on-error", False) and "strategy" not in job
    steps = job["steps"]
    checkout = steps[0]
    assert checkout["uses"].startswith("actions/checkout@")
    assert checkout["with"] == {"fetch-depth": 0, "persist-credentials": False}
    assert "base_ref" in steps[1]["env"]["BASE_REF"] and "origin/main" in steps[1]["run"]
    assert all(step["if"] for step in steps[2:])
    runs = [step.get("run", "") for step in steps]
    assert ("git show origin/main:tests/test_core_layering.py | .venv/bin/python -I - --verify-against origin/main"
            in runs)
    conformance = next(step for step in steps if "tests._conformance_capture" in step.get("run", ""))
    assert conformance["run"] == ".venv/bin/python -m tests._conformance_capture --all --verify-against origin/main"
    assert "steps.install.outcome == 'success'" in conformance["if"]
    text = "\n".join(runs)
    assert "--allow-missing-optional" not in text
    assert "-m pytest" not in text and "tools/run_test_groups.py" not in text


def install_scripts() -> list[str]:
    """The inline Python of the install step: the pin writer, then the installed-version check."""
    install = next(step for step in frozen_reference_job()["steps"] if step.get("id") == "install")
    scripts = [part.split("\nPY\n", 1)[0] for part in install["run"].split("<<'PY'\n")[1:]]
    assert len(scripts) == 2
    assert install["run"].index("pip install --constraint") < install["run"].index(scripts[1])
    return scripts


def run_install_script(index: int) -> None:
    exec(compile(install_scripts()[index], str(CI_WORKFLOW_PATH), "exec"), {})  # noqa: S102 - the checked-in step.


def write_vector_capture(directory: Path, name: str, dependencies: list, optional: list | None = None) -> None:
    capture = {"dependencies": dependencies} | ({"optional": optional} if optional is not None else {})
    (directory / name).write_text(json.dumps({"capture": capture}), encoding="utf-8")


@pytest.mark.parametrize("conflict", [None, "version", "spelling"])
def test_frozen_reference_job_pins_the_versions_the_vector_files_record(tmp_path, monkeypatch, conflict):
    vectors = tmp_path / "tests/fixtures/core-conformance"
    vectors.mkdir(parents=True)
    write_vector_capture(vectors, "_a.json", [["PyYAML", "6.0.3", {"with_libyaml": True}]])
    # Another spelling of the same distribution is the same distribution (PEP 503).
    other = {"version": ("PyYAML", "6.0.4"), "spelling": ("pyyaml", "6.0.4")}.get(conflict, ("PYYAML", "6.0.3"))
    write_vector_capture(vectors, "_b.json", [[*other, {"with_libyaml": True}], ["tzdata", "2026.3"]],
                         [["LLM_Wiki.Engine", "6.2.0"]])
    write_vector_capture(vectors, "_c.json", [["llm-wiki-engine", "6.2.0"]])
    (tmp_path / "pyproject.toml").write_text(
        '[project]\noptional-dependencies = {dev = ["ruff==0.15.17", "pytest==9.0.3"]}\n', encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setenv("EVIDENCE_WIKI_EXPECTED_PYTHON", __import__("platform").python_version())
    if conflict:
        with pytest.raises(SystemExit, match="more than one version"):
            run_install_script(0)
        assert not (tmp_path / "recorded-versions.txt").exists()
    else:
        run_install_script(0)
        assert (tmp_path / "recorded-versions.txt").read_text(encoding="utf-8").splitlines() == [
            "llm-wiki-engine==6.2.0", "pyyaml==6.0.3", "tzdata==2026.3", "pytest==9.0.3"]


@pytest.mark.parametrize("damage", [None, "newer", "missing"])
def test_frozen_reference_job_refuses_an_install_other_than_the_recorded_versions(tmp_path, monkeypatch, damage):
    import importlib.metadata

    (tmp_path / "recorded-versions.txt").write_text("pyyaml==6.0.3\ntzdata==2026.3\npytest==9.0.3\n", encoding="utf-8")
    installed = {"pyyaml": "6.0.4" if damage == "newer" else "6.0.3", "tzdata": "2026.3", "pytest": "9.0.3"}
    if damage == "missing":
        del installed["tzdata"]

    def version(name):
        if name not in installed:
            raise importlib.metadata.PackageNotFoundError(name)
        return installed[name]

    monkeypatch.setattr(importlib.metadata, "version", version)
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    if damage:
        expected = "pyyaml 6.0.4 \\(recorded 6.0.3\\)" if damage == "newer" else "tzdata not installed \\(recorded 2026.3\\)"
        with pytest.raises(SystemExit, match="recorded dependency versions are not installed: " + expected):
            run_install_script(1)
    else:
        run_install_script(1)


def test_local_receipt_verifier_executes_only_default_branch_code_without_candidate_checkout():
    workflow = load_workflow(CI_WORKFLOW_PATH.with_name("local-pre-pr.yml"))
    assert set(workflow["on"]) == {"workflow_dispatch"}
    assert workflow["permissions"] == {"contents": "read", "statuses": "write"}
    job = workflow["jobs"]["verify"]
    assert job["timeout-minutes"] == 5
    checkout = next(step for step in job["steps"] if "actions/checkout@" in step.get("uses", ""))
    assert checkout["with"]["ref"] == "${{ github.event.repository.default_branch }}"
    assert checkout["with"]["persist-credentials"] is False
    verify = next(step for step in job["steps"] if "tools/verify_local_ci.py" in step.get("run", ""))
    assert verify["env"]["LOCAL_CI_PUBLIC_KEY"] == "${{ vars.LOCAL_CI_PUBLIC_KEY }}"
    assert '--event "$GITHUB_EVENT_PATH"' in verify["run"]
    assert all('pull_request.head' not in step.get('run', '') for step in job['steps'])


def test_shared_artifact_gate_carries_every_check_the_workflows_used_to_inline() -> None:
    text = VALIDATOR_PATH.read_text(encoding="utf-8")

    for required in (
        "pip",
        "install",
        "import pypdf",
        "pypdf.__version__",
        "import ruamel.yaml",
        "ruamel.yaml.__version__",
        'ruamel.yaml.YAML(typ="rt", pure=True)',
        "round_trip_yaml.preserve_quotes = True",
        "did not preserve YAML comments and quotes",
        '"general-science"',
        '"refresh"',
        'pack_refresh.get("status") != "no_changes"',
        "workspace-template/scripts/_domain_pack_lifecycle.py",
        "ORCHESTRATION_RESULT_SCHEMA",
        'properties["schema_version"]',
        "workspace-template/docs/orchestration.md",
        "orchestrator/skills/research-orchestrate.md",
        "resources.missing_required_assets",
        "smoke_installed_orchestration.py",
        "site-packages",
        "build_wheel_from_sdist",
        "sha256",
    ):
        assert required in text, required


def make_wheel(path: Path, members: list[str]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for member in sorted(set(members)):
            archive.writestr(member, "x")
    return path


def make_sdist(path: Path, members: list[str], root: str = "evidence_wiki-9.9.9") -> Path:
    with tarfile.open(path, "w:gz") as archive:
        for member in sorted(set(members)):
            info = tarfile.TarInfo(name=f"{root}/{member}")
            info.size = 1
            archive.addfile(info, io.BytesIO(b"x"))
    return path


def test_archive_membership_accepts_a_policy_conformant_pair(tmp_path: Path) -> None:
    wheel = make_wheel(tmp_path / "evidence_wiki-9.9.9-py3-none-any.whl", list(VALIDATOR.REQUIRED_WHEEL_MEMBERS))
    sdist = make_sdist(tmp_path / "evidence_wiki-9.9.9.tar.gz", list(VALIDATOR.REQUIRED_SDIST_MEMBERS))

    summary = VALIDATOR.check_archive_membership(wheel, sdist)

    assert summary == {
        "wheel_members": len(set(VALIDATOR.REQUIRED_WHEEL_MEMBERS)),
        "sdist_members": len(set(VALIDATOR.REQUIRED_SDIST_MEMBERS)),
    }


def test_installed_ci_diagnostics_and_retries_preserve_each_artifact():
    shared=load_workflow(REPO_ROOT/'.github/workflows/qualify-installation.yml')
    job=shared['jobs']['installation']
    command=next(step for step in job['steps'] if 'tools/validate_installed_artifacts.py' in step.get('run',''))
    assert command['timeout-minutes'] < job['timeout-minutes']
    assert '--artifact "$SELECTED_ARTIFACT"' in command['run'] and '--journey-workers 3' in command['run']
    uploads=[step for step in job['steps'] if 'actions/upload-artifact@' in step.get('uses','')]
    successful=next(step for step in uploads if 'if' not in step)
    diagnostics=next(step for step in uploads if step.get('if')=='always()')
    assert successful['with']['path']=='reports/installed-artifacts/' and successful['with']['overwrite'] is True
    assert successful['with']['if-no-files-found']=='error'
    assert 'github.run_attempt' not in successful['with']['name']
    assert 'github.run_attempt' in diagnostics['with']['name'] and 'inputs.artifact' in diagnostics['with']['name']
    assert diagnostics['with']['retention-days']==90


def test_every_workflow_uses_pinned_node24_checkout_and_python_actions():
    supported = {"actions/checkout": "3d3c42e5aac5ba805825da76410c181273ba90b1",
                 "actions/setup-python": "5fda3b95a4ea91299a34e894583c3862153e4b97"}
    found = set()
    for path in CI_WORKFLOW_PATH.parent.glob("*.yml"):
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        for job in workflow["jobs"].values():
            for step in job.get("steps", []):
                action, _, revision = step.get("uses", "").partition("@")
                if action in supported:
                    assert revision == supported[action], (path, action)
                    found.add(action)
    assert found == set(supported)


def test_latest_compatibility_is_shared_blocking_and_retains_separate_evidence():
    workflow = load_workflow(CI_WORKFLOW_PATH.with_name("check-compatibility.yml"))
    assert set(workflow["on"]) == {"workflow_call"}
    assert workflow["permissions"] == {"contents": "read"}
    job = workflow["jobs"]["check"]
    assert job["timeout-minutes"] == 15 and job["strategy"]["fail-fast"] is False
    assert {(cell["os"], cell["python"]) for cell in conditional_matrix(job["strategy"]["matrix"]["include"])} == {
        ("ubuntu-latest", "3.14"), ("macos-latest", "3.14")}
    assert "inputs" not in (workflow["on"]["workflow_call"] or {})
    setup = next(step for step in job["steps"] if "actions/setup-python@" in step.get("uses", ""))
    assert setup["with"]["check-latest"] is True and setup["with"]["allow-prereleases"] is False
    assert not job.get("continue-on-error", False)
    assert all(not step.get("continue-on-error", False) for step in job["steps"])
    for caller in (CI_WORKFLOW_PATH, QUALIFICATION_PATH):
        jobs = load_workflow(caller)["jobs"]
        assert jobs["compatibility"]["uses"] == "./.github/workflows/check-compatibility.yml"
        assert "with" not in jobs["compatibility"]
        if caller == CI_WORKFLOW_PATH:
            assert "LOCAL_CI_ENABLED != 'true'" in jobs["compatibility"]["if"]
        else:
            assert "if" not in jobs["compatibility"]
        test = jobs["test" if caller == CI_WORKFLOW_PATH else "release-tests"]
        checks = [step for step in test["steps"] if "tools/check_ci_compatibility.py" in step.get("run", "")]
        full = next(step for step in test["steps"] if "tools/run_test_groups.py" in step.get("run", ""))
        assert checks and all(test["steps"].index(check) < test["steps"].index(full) for check in checks)
        assert "EVIDENCE_WIKI_EXPECTED_PYTHON" in test["env"]
        upload = next(step for step in test["steps"] if step.get("with", {}).get("path") == "compatibility-evidence/")
        assert upload["if"] == "always()" and not upload["with"]["name"].startswith(("suite-", "release-suite-"))
        assert "-shard-" not in upload["with"]["name"]
        for name, other in jobs.items():
            if name == "test" or "uses" in other:
                continue
            setups = [step for step in other["steps"] if "actions/setup-python@" in step.get("uses", "")]
            assert all(step["with"]["python-version"] == "3.14.7" for step in setups)
    gate = load_workflow(CI_WORKFLOW_PATH)["jobs"]["package"]
    verification = next(step["run"] for step in gate["steps"] if "tools.verify_test_shards" in step.get("run", ""))
    assert all(f"--python-patch {platform}={version}" in verification for platform, version in (
        ("Linux/X64/3.14", "3.14.7"), ("macOS/ARM64/3.14", "3.14.7")))
    assert "Windows" not in verification
    assert "pull_request" not in load_workflow(QUALIFICATION_PATH)["on"]


@pytest.mark.parametrize(
    "leak",
    [
        "docs/CR/internal-backlog.md",
        "docs/llm_wiki/index.md",
        "reports/codebase-review.txt",
        "RELEASING.md",
        "AGENTS.md",
        ".venv/bin/python",
        "src/evidence_wiki/__pycache__/cli.cpython-312.pyc",
        "workspace-template/.research-cache/query-index.sqlite3",
        ".llm-wiki/skills/README.md",
        "dist/evidence_wiki-0.0.0.tar.gz",
    ],
)
def test_archive_membership_refuses_internal_material_in_the_sdist(tmp_path: Path, leak: str) -> None:
    wheel = make_wheel(tmp_path / "evidence_wiki-9.9.9-py3-none-any.whl", list(VALIDATOR.REQUIRED_WHEEL_MEMBERS))
    sdist = make_sdist(tmp_path / "evidence_wiki-9.9.9.tar.gz", [*VALIDATOR.REQUIRED_SDIST_MEMBERS, leak])

    with pytest.raises(SystemExit) as refusal:
        VALIDATOR.check_archive_membership(wheel, sdist)

    assert "ships internal material" in str(refusal.value)
    assert leak in str(refusal.value)


def test_archive_membership_allows_the_packaged_workspace_agent_files() -> None:
    # Root-level AGENTS.md is maintainer-local; the starter's copy is a shipped asset.
    assert VALIDATOR.forbidden_members(["AGENTS.md"]) == ["AGENTS.md"]
    assert VALIDATOR.forbidden_members(["workspace-template/AGENTS.md"]) == []
    assert VALIDATOR.forbidden_members(["evidence_wiki/assets/workspace-template/AGENTS.md"]) == []
    assert VALIDATOR.forbidden_members(["tests/fixtures/madrid-autonomo-workspace/reports/expected-summary.json"]) == []


def test_archive_membership_refuses_a_wheel_missing_a_required_asset(tmp_path: Path) -> None:
    members = [member for member in VALIDATOR.REQUIRED_WHEEL_MEMBERS if not member.endswith("research-orchestrate.md")]
    wheel = make_wheel(tmp_path / "evidence_wiki-9.9.9-py3-none-any.whl", members)
    sdist = make_sdist(tmp_path / "evidence_wiki-9.9.9.tar.gz", list(VALIDATOR.REQUIRED_SDIST_MEMBERS))

    with pytest.raises(SystemExit) as refusal:
        VALIDATOR.check_archive_membership(wheel, sdist)

    assert "missing required members" in str(refusal.value)
    assert "research-orchestrate.md" in str(refusal.value)


@pytest.mark.parametrize("artifact", ["wheel", "sdist"])
def test_archive_membership_requires_the_package_entrypoint(tmp_path, artifact):
    """Each distribution must contain the module required by generated commands."""
    missing = "evidence_wiki/__main__.py" if artifact == "wheel" else "src/evidence_wiki/__main__.py"
    wheel = make_wheel(tmp_path / "evidence_wiki-9.9.9-py3-none-any.whl",
                       sorted(set(VALIDATOR.REQUIRED_WHEEL_MEMBERS) - {missing}))
    sdist = make_sdist(tmp_path / "evidence_wiki-9.9.9.tar.gz",
                       sorted(set(VALIDATOR.REQUIRED_SDIST_MEMBERS) - {missing}))
    with pytest.raises(SystemExit) as refusal:
        VALIDATOR.check_archive_membership(wheel, sdist)
    assert "missing required members" in str(refusal.value)
    assert missing in str(refusal.value)


def test_find_artifacts_refuses_an_ambiguous_dist_directory(tmp_path: Path) -> None:
    make_wheel(tmp_path / "a-1-py3-none-any.whl", ["a"])
    make_wheel(tmp_path / "a-2-py3-none-any.whl", ["a"])
    make_sdist(tmp_path / "a-1.tar.gz", ["a"])

    with pytest.raises(SystemExit) as refusal:
        VALIDATOR.find_artifacts(tmp_path)
    assert "exactly one wheel and one sdist" in str(refusal.value)


@pytest.mark.parametrize("artifact", ["wheel", "sdist"])
@pytest.mark.parametrize("relative", ["scripts/_html_usability_profile.py", "scripts/_normalized_contract.py",
    "scripts/_evidence_policies.py", "scripts/_script_errors.py", "scripts/normalize_sources.py",
    "docs/normalized-source-format.md", "docs/source-usability.md", "docs/source-delivery.md", "docs/upgrade-adoption.md"])
def test_html_runtime_and_contract_assets_are_required_in_both_archives(tmp_path, artifact, relative):
    missing = ("evidence_wiki/assets/" if artifact == "wheel" else "") + "workspace-template/" + relative
    wheel = make_wheel(tmp_path / "evidence_wiki-9.9.9-py3-none-any.whl",
                       sorted(set(VALIDATOR.REQUIRED_WHEEL_MEMBERS) - {missing}))
    sdist = make_sdist(tmp_path / "evidence_wiki-9.9.9.tar.gz", sorted(set(VALIDATOR.REQUIRED_SDIST_MEMBERS) - {missing}))
    with pytest.raises(SystemExit, match="missing required members") as refusal:
        VALIDATOR.check_archive_membership(wheel, sdist)
    assert missing in str(refusal.value)

def test_round_trip_yaml_runtime_dependency_is_pinned_and_noticed() -> None:
    pyproject = PYPROJECT_PATH.read_text(encoding="utf-8")
    notices = NOTICES_PATH.read_text(encoding="utf-8")

    assert '"ruamel.yaml>=0.19.1,<0.20"' in pyproject
    assert "ruamel.yaml (MIT)" in notices


def test_workflow_uses_oidc_without_a_stored_pypi_credential() -> None:
    text = WORKFLOW_PATH.read_text(encoding="utf-8")

    assert "id-token: write" in text
    assert "secrets." not in text
    assert "password:" not in text
    assert "api-token" not in text


def test_sdist_force_includes_every_tracked_agents_file() -> None:
    """``.gitignore`` ignores AGENTS.md everywhere and re-admits three tracked copies.

    The sdist builder honours the ignore and not the re-admission, which silently
    dropped a required starter asset from every sdist: a wheel built from one could
    not locate its assets root. The force-include list is what keeps them shipping.
    """
    pyproject = PYPROJECT_PATH.read_text(encoding="utf-8")
    assert "[tool.hatch.build.targets.sdist.force-include]" in pyproject
    for tracked in (
        "workspace-template/AGENTS.md",
        "examples/urban-heat-resilience-workspace/AGENTS.md",
        "tests/fixtures/madrid-autonomo-workspace/AGENTS.md",
    ):
        assert (REPO_ROOT / tracked).is_file(), tracked
        assert f'"{tracked}" = "{tracked}"' in pyproject, tracked
    assert "workspace-template/AGENTS.md" in VALIDATOR.REQUIRED_SDIST_MEMBERS
    assert "evidence_wiki/assets/workspace-template/AGENTS.md" in VALIDATOR.REQUIRED_WHEEL_MEMBERS


SCALE_WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "scale.yml"


def load_scale_workflow() -> dict:
    workflow = yaml.safe_load(SCALE_WORKFLOW_PATH.read_text(encoding="utf-8"))
    workflow["on"] = workflow.pop(True)
    return workflow


def test_scale_workflow_runs_on_a_schedule_on_demand_and_for_labelled_pull_requests() -> None:
    workflow = load_scale_workflow()

    assert set(workflow["on"]) == {"schedule", "workflow_dispatch", "pull_request"}
    assert workflow["on"]["workflow_dispatch"]["inputs"]["profile"]["options"] == ["standard", "near-partition", "both"]
    assert workflow["permissions"] == {"contents": "read"}
    for job in workflow["jobs"].values():
        assert "performance" in job["if"]
        assert not any(use.startswith("pypa/gh-action-pypi-publish@") for use in step_uses(job))


def test_scale_workflow_enforces_budgets_and_keeps_evidence_keyed_to_the_commit() -> None:
    text = SCALE_WORKFLOW_PATH.read_text(encoding="utf-8")

    for required in (
        "tools/scale_benchmark.py",
        "--require-budget",
        "--output",
        "${GITHUB_SHA}",
        "near-partition",
        "tools/run_test_groups.py --coverage",
        "tools/coverage_report.py snapshot",
        "tools/coverage_report.py combine",
        "if: always()",
        "retention-days: 90",
    ):
        assert required in text, required
    assert "retry" not in text.lower().replace("retries until", "")


def test_scale_workflow_measures_coverage_in_shards_that_one_job_combines() -> None:
    jobs = load_scale_workflow()["jobs"]
    shard, combine = jobs["coverage-shard"], jobs["coverage"]
    count = len(shard["strategy"]["matrix"]["shard"])
    assert shard["strategy"] == {"fail-fast": False, "matrix": {"shard": list(range(1, count + 1))}}
    run = next(step for step in shard["steps"] if "tools/run_test_groups.py" in step.get("run", ""))
    snapshot, suite = [shlex.split(line) for line in
                       run["run"].replace("\\\n", " ").replace("${{ matrix.shard }}", "SHARD").splitlines()]
    assert snapshot == [".venv/bin/python", "tools/coverage_report.py", "snapshot",
                        "--source-manifest", "coverage-source.json"]
    # One worker: a neighbour would push the longest groups, slower under coverage, past their limit.
    assert suite == [".venv/bin/python", "tools/run_test_groups.py", "--coverage", "--group-size", "48",
                     "--assignment", "balanced", "--shard-count", str(count), "--shard-index", "SHARD"]
    upload = next(step for step in shard["steps"] if "actions/upload-artifact@" in step.get("uses", ""))
    assert upload["if"] == "always()" and upload["with"]["include-hidden-files"] is True
    assert upload["with"]["path"].split() == ["coverage-source.json", "suite-evidence/", ".coverage*"]
    assert upload["with"]["if-no-files-found"] == "error" and upload["with"]["overwrite"] is True

    # The report job runs when a shard failed, so that the report names what it lacks.
    assert combine["needs"] == "coverage-shard" and "!cancelled()" in combine["if"]
    download = next(step for step in combine["steps"] if "actions/download-artifact@" in step.get("uses", ""))
    assert download["with"] == {"pattern": upload["with"]["name"].replace("${{ matrix.shard }}", "*"),
                                "path": "coverage-parts/"}
    report = next(step for step in combine["steps"] if "tools/coverage_report.py combine" in step.get("run", ""))
    command = shlex.split(report["run"].replace("\\\n", " ").replace("$GITHUB_RUN_ID", "RUN"))
    options = load_module("scale_coverage_report", REPO_ROOT / "tools/coverage_report.py").build_parser().parse_args(
        command[2:])
    version = shard["env"]["EVIDENCE_WIKI_EXPECTED_PYTHON"]
    assert report["if"] == "always()"
    assert (str(options.parts), options.run_id, options.shard_count, options.group_size, options.assignment) == (
        "coverage-parts", "RUN", count, 48, "balanced")
    assert options.platforms == ["Linux/X64/3.14"] and options.python_patch == [f"Linux/X64/3.14={version}"]
    for job in (shard, combine):
        setup = next(step for step in job["steps"] if "actions/setup-python@" in step.get("uses", ""))
        assert setup["with"]["python-version"] == version
    kept = next(step for step in combine["steps"] if "actions/upload-artifact@" in step.get("uses", ""))
    assert kept["if"] == "always()" and kept["with"]["path"].split()[0] == "coverage-evidence/"
    assert not fnmatch.fnmatchcase(kept["with"]["name"], download["with"]["pattern"])


def test_release_gate_measures_the_standard_profile_and_stores_it() -> None:
    text = QUALIFICATION_PATH.read_text(encoding="utf-8")

    assert "tools/scale_benchmark.py" in text
    assert "--profile standard" in text
    assert "--require-budget" in text
    assert "scale-benchmark-standard.json" in text


def test_release_failure_diagnostics_do_not_admit_failed_distributions() -> None:
    workflow = load_workflow(QUALIFICATION_PATH)
    jobs = workflow["jobs"]
    for job, report in (("release-artifacts", "artifact-validation.json"),
                        ("release-scale", "scale-benchmark-standard.json")):
        steps = load_workflow(REPO_ROOT/".github/workflows/qualify-installation.yml")["jobs"]["installation"]["steps"] if job == "release-artifacts" else jobs[job]["steps"]
        collector = next(step for step in steps if "tools/collect_release_diagnostics.py" in step.get("run", ""))
        upload = next(step for step in steps if step.get("with", {}).get("path", "").startswith("release-diagnostics/"))
        assert collector["if"] == upload["if"] == "always()"
        assert collector["run"].endswith("--report " + report)
        assert collector["env"] == {"RELEASE_GATE_STATUS": "${{ job.status }}"}
        assert all(token in upload["with"]["name"] for token in ("github.sha", "runner.arch", "github.run_attempt"))
        assert "dist/" not in upload["with"]["path"] and "overwrite" not in upload["with"]
    steps = jobs["release-gate"]["steps"]
    candidate = next(step for step in jobs["release-build"]["steps"]
                     if step["name"] == "Store candidate distributions")
    candidate_download = next(step for step in steps if step["name"] == "Download the validated candidate distributions")
    assert "if" not in candidate
    assert candidate["with"]["overwrite"] is True
    assert candidate["with"]["if-no-files-found"] == "error"
    assert candidate_download["with"] == {"name": candidate["with"]["name"], "path": "release-candidate/dist/"}
    distributions = next(step for step in steps if step["name"] == "Store verified distributions")
    verify = next(step for step in steps if step["name"] == "Verify the exact distribution bytes before promotion")
    assert steps.index(verify) < steps.index(distributions)
    assert "if" not in distributions
    assert distributions["with"]["path"].splitlines() == ["release-candidate/dist/*.whl", "release-candidate/dist/*.tar.gz"]
    assert distributions["with"]["overwrite"] is True
    assert distributions["with"]["if-no-files-found"] == "error"
    publisher = load_workflow()["jobs"]["publish-to-pypi"]
    publisher_download = publisher["steps"][0]
    assert publisher_download["with"] == {"name": distributions["with"]["name"], "path": "dist"}
    assert "if" not in publisher


def test_publisher_receives_only_flat_distribution_files(tmp_path):
    jobs = load_workflow(QUALIFICATION_PATH)["jobs"]
    upload = next(step for step in jobs["release-gate"]["steps"] if step["name"] == "Store verified distributions")
    download = load_workflow()["jobs"]["publish-to-pypi"]["steps"][0]
    dist = tmp_path / "release-candidate/dist"
    dist.mkdir(parents=True)
    names = {"evidence_wiki-9.9.9-py3-none-any.whl", "evidence_wiki-9.9.9.tar.gz"}
    for name in names:
        (dist / name).write_bytes(b"validated distribution payload")
    (dist.parent / "artifact-validation.json").write_text("{}")
    (tmp_path / "scale-benchmark-standard.json").write_text("{}")
    selected = [path for pattern in upload["with"]["path"].splitlines() for path in tmp_path.glob(pattern)]
    assert len(selected) == 2
    # upload-artifact preserves paths relative to the selected paths' common root.
    artifact_root = Path(os.path.commonpath([path.parent for path in selected]))
    delivered = {Path(download["with"]["path"]) / path.relative_to(artifact_root) for path in selected}
    assert delivered == {Path("dist") / name for name in names}


def test_coverage_measures_subprocesses_and_folds_copied_scripts_onto_the_template() -> None:
    pyproject = PYPROJECT_PATH.read_text(encoding="utf-8")

    assert "[tool.coverage.run]" in pyproject
    assert "branch = true" in pyproject
    assert "parallel = true" in pyproject
    assert 'patch = ["subprocess"]' in pyproject
    assert '"*/scripts/*.py"' in pyproject
    assert "[tool.coverage.paths]" in pyproject


# ----------------------------------------------------------------------------- evidence-wiki-core
def workflow_files() -> list[Path]:
    return sorted(CI_WORKFLOW_PATH.parent.glob("*.yml"))


def called_workflows(path: Path) -> set[str]:
    """The names of the local workflows ``path`` calls, directly or through one another."""
    found = set()
    for job in load_workflow(path)["jobs"].values():
        if job.get("uses", "").startswith("./"):
            called = REPO_ROOT / job["uses"]
            found |= {called.name} | called_workflows(called)
    return found


def test_core_gate_is_one_bounded_read_only_job() -> None:
    workflow = load_workflow(CORE_GATE_PATH)
    assert set(workflow["on"]) == {"workflow_call"}
    assert workflow["on"]["workflow_call"]["inputs"]["keep-distributions"]["default"] is False
    assert workflow["permissions"] == {"contents": "read"}
    assert "concurrency" not in workflow, "a called workflow must not cancel or queue its caller"
    (job,) = workflow["jobs"].values()
    assert job["runs-on"] == "${{ matrix.os }}" and job["timeout-minutes"] == 15
    # Both platforms the package supports, under the label CI's tests use, each to its end.
    assert job["strategy"] == {"fail-fast": False, "matrix": {"os": ["ubuntu-latest", "macos-latest"]}}
    assert job["strategy"]["matrix"]["os"] == load_workflow(CI_WORKFLOW_PATH)["jobs"]["test"]["strategy"]["matrix"]["os"]
    assert not {"if", "needs", "permissions", "environment", "secrets", "continue-on-error"} & set(job)
    steps = job["steps"]
    assert steps[0]["uses"].startswith("actions/checkout@")
    assert steps[0]["with"] == {"ref": "${{ github.sha }}", "persist-credentials": False}
    assert steps[1]["with"]["python-version"] == "3.14.7"
    commands = [step.get("run", "").strip() for step in steps]
    check = commands.index(".venv/bin/python tools/build_core.py --check")
    gate = commands.index(".venv/bin/python tools/qualify_core.py gate --outdir core-dist")
    upload = next(step for step in steps if "upload-artifact@" in step.get("uses", ""))
    assert check < gate < steps.index(upload) == len(steps) - 1
    # Only the upload is conditional, and it keeps the default `success()`: a failed gate stores nothing.
    assert [step.get("if") for step in steps if "if" in step] == ["inputs.keep-distributions && runner.os == 'Linux'"]
    # One cell of the matrix stores the archives, so the two never upload under one name.
    condition = upload["if"]
    assert [job_runs(condition, {"inputs.keep-distributions": keep, "runner.os": system})
            for keep in (True, False) for system in ("Linux", "macOS")] == [True, False, False, False]
    assert not any(step.get("continue-on-error", False) for step in steps)
    # pip reads its settings from the environment, another package index among them.
    assert workflow["env"] == {"PYTHONUTF8": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1"}
    assert "env" not in job and not any("env" in step for step in steps)
    assert upload["with"]["path"].splitlines() == ["core-dist/*.whl", "core-dist/*.tar.gz"]
    assert upload["with"]["name"] == "core-package-distributions"
    assert upload["with"]["if-no-files-found"] == "error" and upload["with"]["overwrite"] is True


def required_passes(local: str, results: dict[str, str]) -> bool:
    """Run the step of ``required`` as GitHub's default shell does, with the given job results."""
    job = load_workflow(CI_WORKFLOW_PATH)["jobs"]["required"]
    step = job["steps"][0]
    environment = {"LOCAL_MODE": local}
    for name, expression in step["env"].items():
        if match := re.fullmatch(r"\$\{\{ needs\.([a-z-]+)\.result \}\}", expression):
            # The result of a job that `needs` does not name expands to nothing.
            environment[name] = results[match[1]] if match[1] in job["needs"] else ""
    return subprocess.run(["bash", "-e", "-c", step["run"]], env=environment, check=False).returncode == 0


@pytest.mark.parametrize("result", ["success", "failure", "cancelled", "skipped"])
@pytest.mark.parametrize("local", ["true", "false"])
def test_required_passes_only_when_the_core_gate_succeeded_in_either_mode(local, result) -> None:
    jobs = load_workflow(CI_WORKFLOW_PATH)["jobs"]
    ran = ({"linux-native", "local-evidence"} if local == "true" else {"compatibility", "test", "package"})
    results = {name: "success" if name in ran else "skipped" for name in jobs["required"]["needs"]}
    results["core"] = result
    assert required_passes(local, results) == (result == "success")
    assert not required_passes(local, {name: "skipped" for name in results})
    # A failed core gate must not stop `required` from running and failing: a skipped check can be merged.
    for draft, expected in ((False, True), (True, False)):
        assert job_runs(jobs["required"]["if"], {"github.event.pull_request.draft": draft}) == expected


def test_ci_calls_the_core_gate_without_conditions_of_the_mode_and_keeps_nothing() -> None:
    job = load_workflow(CI_WORKFLOW_PATH)["jobs"]["core"]
    assert job == {"name": "Core distribution",
                   "if": "github.event_name != 'pull_request' || !github.event.pull_request.draft",
                   "uses": "./.github/workflows/qualify-core.yml"}


def jobs_started(path: Path, tag: str) -> set[str]:
    """The jobs a published release with ``tag`` starts; a job whose need did not run is skipped."""
    jobs, started = load_workflow(path)["jobs"], set()
    context = {"github.event.release.tag_name": tag}
    for name, job in jobs.items():
        needs = job.get("needs", [])
        needs = [needs] if isinstance(needs, str) else needs
        if set(needs) <= started and ("if" not in job or job_runs(job["if"], context)):
            started.add(name)
    return started


ROOT_JOBS, CORE_JOBS = {"release-gate", "publish-to-pypi"}, {"release-gate", "publish-to-pypi"}


@pytest.mark.parametrize("tag,root,core", [
    ("v1.1.2", True, False), ("V1.1.2", True, False), ("vcore-v0.1.0", True, False), ("v", True, False),
    ("core-v0.1.0", False, True), ("core-V0.1.0", False, True), ("CORE-V0.1.0", False, True),
    ("Core-v0.1.0", False, True), ("", False, False), ("core", False, False), ("core_v0.1.0", False, False),
    ("release-v0.1.0", False, False), ("1.1.2", False, False), (" v1.1.2", False, False),
])
def test_each_tag_starts_at_most_one_publication(tag, root, core) -> None:
    for path in (WORKFLOW_PATH, CORE_PUBLISH_PATH):
        assert load_workflow(path)["on"] == {"release": {"types": ["published"]}}
    assert jobs_started(WORKFLOW_PATH, tag) == (ROOT_JOBS if root else set())
    assert jobs_started(CORE_PUBLISH_PATH, tag) == (CORE_JOBS if core else set())


# The conditions ignore case and only look at the start of a tag, so the identity checks must refuse the rest.
@pytest.mark.parametrize("tag", ["V0.7.1", "vcore-v0.7.1", "v", "core-v0.7.1", ""])
def test_the_root_identity_check_refuses_what_its_tag_condition_lets_through(tmp_path, monkeypatch, tag):
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "evidence-wiki"\nversion = "0.7.1"\n')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("RELEASE_TAG", tag)
    monkeypatch.setenv("RELEASE_COMMIT", "a" * 40)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "release")
    monkeypatch.setattr(subprocess, "check_output", lambda command, **kwargs: "a" * 40 + "\n")
    with pytest.raises(SystemExit, match="Release tag .* must equal|must supply its release tag"):
        run_inline_python(inline_python("release-identity", "Validate release identity"))


def test_the_two_publications_never_share_a_concurrency_group() -> None:
    groups = [load_workflow(path)["concurrency"] for path in (WORKFLOW_PATH, CORE_PUBLISH_PATH)]
    assert all(group["cancel-in-progress"] is False for group in groups)
    tags = ["v1.1.2", "core-v1.1.2", "pypi-v1.1.2", ""]
    root, core = ({group["group"].replace("${{ github.event.release.tag_name }}", tag) for tag in tags}
                  for group in groups)
    assert len(root) == len(core) == len(tags) and not root & core


def expand(template: str, context: dict) -> str:
    return re.sub(r"\$\{\{ ([a-z_.]+) \}\}", lambda match: context[match[1]], template)


def test_a_core_release_qualification_neither_waits_for_its_caller_nor_cancels_another() -> None:
    publisher, qualification = load_workflow(CORE_PUBLISH_PATH), load_workflow(CORE_QUALIFICATION_PATH)

    def context(workflow, event, ref, tag=""):
        # A called workflow reads the `github` context of its caller.
        return {"github.workflow": workflow["name"], "github.event_name": event, "github.ref": ref,
                "github.event.release.tag_name": tag}

    releases = [context(publisher, "release", f"refs/tags/{tag}", tag) for tag in ("core-v0.1.0", "core-v0.2.0")]
    rehearsals = [context(qualification, "workflow_dispatch", f"refs/heads/{ref}") for ref in ("main", "topic")]
    group, cancels = (qualification["concurrency"][key] for key in ("group", "cancel-in-progress"))
    assert len({expand(group, run) for run in releases + rehearsals}) == len(releases + rehearsals)
    # A called workflow that shares its caller's group waits for the caller, which waits for it.
    for release in releases:
        assert expand(group, release) != expand(publisher["concurrency"]["group"], release)
    assert isinstance(cancels, str)
    assert [job_runs(cancels, run) for run in releases + rehearsals] == [False, False, True, True]


def test_core_publisher_only_uploads_what_the_core_release_gate_stored() -> None:
    jobs = load_workflow(CORE_PUBLISH_PATH)["jobs"]
    gate, publish = jobs["release-gate"], jobs["publish-to-pypi"]
    assert set(jobs) == CORE_JOBS
    assert gate["uses"] == "./.github/workflows/qualify-core-release.yml"
    assert gate["with"] == {"release-tag": "${{ github.event.release.tag_name }}"}
    assert not {"needs", "permissions", "secrets"} & set(gate)
    assert set(publish) == {"name", "needs", "runs-on", "environment", "permissions", "steps"}
    assert publish["needs"] == "release-gate"
    assert publish["permissions"] == {"id-token": "write"}
    assert publish["environment"] == {"name": "pypi", "url": "https://pypi.org/p/evidence-wiki-core"}
    root = load_workflow()["jobs"]["publish-to-pypi"]
    # The same two pinned actions as the root's publisher: nothing is run or checked out.
    assert [step["uses"] for step in publish["steps"]] == [step["uses"] for step in root["steps"]]
    assert all(set(step) == {"name", "uses", "with"} for step in publish["steps"])
    stored = next(step for step in load_workflow(CORE_GATE_PATH)["jobs"]["qualify"]["steps"]
                  if "upload-artifact@" in step.get("uses", ""))
    assert publish["steps"][0]["with"] == {"name": stored["with"]["name"], "path": "dist"}
    assert publish["steps"][1]["with"] == {"packages-dir": "dist/"}
    text = CORE_PUBLISH_PATH.read_text(encoding="utf-8")
    assert "secrets." not in text and "password:" not in text and "api-token" not in text


def test_core_release_checks_run_in_order_without_publishing_authority() -> None:
    workflow = load_workflow(CORE_QUALIFICATION_PATH)
    assert set(workflow["on"]) == {"workflow_call", "workflow_dispatch"}
    assert workflow["on"]["workflow_call"]["inputs"]["release-tag"]["required"] is True
    assert workflow["on"]["workflow_dispatch"]["inputs"]["release-tag"]["required"] is False
    assert workflow["permissions"] == {"contents": "read"}
    jobs = workflow["jobs"]
    identity, tests, gate = jobs["release-identity"], jobs["release-tests"], jobs["release-gate"]
    assert set(jobs) == {"release-identity", "release-tests", "release-gate"}
    assert "needs" not in identity and tests["needs"] == "release-identity" and gate["needs"] == "release-tests"
    assert gate["uses"] == "./.github/workflows/qualify-core.yml" and gate["with"] == {"keep-distributions": True}
    for job in jobs.values():
        assert not {"if", "permissions", "environment", "secrets", "continue-on-error"} & set(job)
        for step in job.get("steps", []):
            assert not {"if", "continue-on-error"} & set(step)
            if "actions/checkout@" in step.get("uses", ""):
                assert step["with"]["ref"] == "${{ github.sha }}" and step["with"]["persist-credentials"] is False
    # Only the first job needs the history, to ask whether the commit is on main and whether an outcome
    # that main recorded is lost. With origin/main present the tests would also compare the tagged commit
    # with main's tip.
    assert identity["steps"][0]["with"]["fetch-depth"] == 0
    assert "fetch-depth" not in tests["steps"][0]["with"]
    assert workflow["env"] == {"PYTHONUTF8": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1"}
    assert tests["env"] == {"EVIDENCE_WIKI_EXPECTED_PYTHON": "3.14.7"} and "env" not in identity
    assert [step["name"] for job in (identity, tests) for step in job["steps"] if "env" in step] == [
        "Validate release identity"]
    command, history = identity["steps"][-2:]
    assert command["run"] == "python tools/qualify_core.py identity"
    assert command["env"] == {"RELEASE_TAG": "${{ inputs.release-tag }}", "RELEASE_COMMIT": "${{ github.sha }}"}
    assert history["run"] == "python tools/qualify_core.py history"


def test_core_release_runs_every_test_file_of_the_core_code() -> None:
    steps = load_workflow(CORE_QUALIFICATION_PATH)["jobs"]["release-tests"]["steps"]
    words = shlex.split(steps[-1]["run"].replace("\\\n", " "))
    assert words[:4] == [".venv/bin/python", "-m", "pytest", "-q"]
    selected = set()
    for pattern in words[4:]:
        matched = {path.relative_to(REPO_ROOT).as_posix() for path in REPO_ROOT.glob(pattern)}
        assert matched, pattern
        selected |= matched
    expected = {path.relative_to(REPO_ROOT).as_posix() for pattern in ("test_core_*.py", "test_conformance_*.py")
                for path in (REPO_ROOT / "tests").glob(pattern)}
    assert selected == expected | {"tests/test_build_core.py", "tests/test_qualify_core.py"}


def test_no_workflow_run_step_expands_an_event_value() -> None:
    for path in (CORE_GATE_PATH, CORE_QUALIFICATION_PATH, CORE_PUBLISH_PATH):
        for job in load_workflow(path)["jobs"].values():
            assert not any("${{" in step.get("run", "") for step in job.get("steps", [])), path.name


def test_only_the_two_publishers_can_mint_a_publishing_token() -> None:
    granted = set()
    for path in workflow_files():
        workflow = load_workflow(path)
        assert "id-token" not in workflow.get("permissions", {}), path.name
        for name, job in workflow["jobs"].items():
            if job.get("permissions", {}) == "write-all" or "id-token" in job.get("permissions", {}):
                granted.add((path.name, name))
            if any(use.startswith("pypa/gh-action-pypi-publish@") for use in step_uses(job)):
                assert path.name in {WORKFLOW_PATH.name, CORE_PUBLISH_PATH.name} and name == "publish-to-pypi"
    assert granted == {(WORKFLOW_PATH.name, "publish-to-pypi"), (CORE_PUBLISH_PATH.name, "publish-to-pypi")}


def artifact_names(files: set[str], action: str) -> set[str]:
    """The names or patterns the ``action`` steps of the workflow ``files`` use."""
    names = set()
    for name in files:
        for job in load_workflow(CI_WORKFLOW_PATH.with_name(name))["jobs"].values():
            for step in job.get("steps", []):
                if step.get("uses", "").startswith(f"actions/{action}-artifact@"):
                    names.add(step["with"].get("name") or step["with"]["pattern"])
    return names


def test_neither_publication_can_reach_the_other_distributions_files() -> None:
    root = {WORKFLOW_PATH.name} | called_workflows(WORKFLOW_PATH)
    core = {CORE_PUBLISH_PATH.name} | called_workflows(CORE_PUBLISH_PATH)
    assert core == {"publish-core.yml", "qualify-core-release.yml", "qualify-core.yml"}
    assert not root & core
    for stored, fetched in ((root, core), (core, root)):
        for name in artifact_names(stored, "upload"):
            assert not any(fnmatch.fnmatchcase(name, pattern) for pattern in artifact_names(fetched, "download")), name
    # CI runs the core gate beside the root's jobs, in one run: it must not add to what they download.
    # The installation workflow downloads the name its caller passes.
    assert artifact_names({"qualify-installation.yml"}, "download") == {"${{ inputs.candidate-name }}"}
    passed = {job["with"]["candidate-name"] for job in load_workflow(CI_WORKFLOW_PATH)["jobs"].values()
              if "candidate-name" in job.get("with", {})}
    for pattern in artifact_names({"ci.yml"}, "download") | passed:
        assert not fnmatch.fnmatchcase("core-package-distributions", re.sub(r"\$\{\{[^}]*\}\}", "*", pattern))


def test_core_workflows_use_only_actions_pinned_as_elsewhere() -> None:
    def lines(paths):
        return {line.strip().removeprefix("- ") for path in paths
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip().removeprefix("- ").startswith("uses: ") and "uses: ./" not in line}

    core = [CORE_GATE_PATH, CORE_QUALIFICATION_PATH, CORE_PUBLISH_PATH]
    assert lines(core) <= lines([path for path in workflow_files() if path not in core])
