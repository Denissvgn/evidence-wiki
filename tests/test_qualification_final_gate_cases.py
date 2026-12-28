"""The final verifier requires every installed case of both distributions to have passed."""

import json

import pytest

from tests.test_qualification_management import installation_reports, synthetic_verify
from tools import probe_installed_cli as installed_cli


@pytest.mark.parametrize("label", ["wheel", "sdist"])
@pytest.mark.parametrize("group,case", [(group, case) for group, cases in installed_cli.OUTCOME_CASES.items() for case in cases])
@pytest.mark.parametrize("status", [None, "failed", "not_run", "unknown", True])
def test_final_gate_requires_each_installed_case_to_pass(tmp_path, label, group, case, status):
    """Each required case independently blocks verification in either artifact report."""
    dist, reports = installation_reports(tmp_path)
    outcomes = reports[label]["checks"]["installed_" + label][group]
    if status is None:
        del outcomes[case]
    else:
        outcomes[case] = status
    evidence = tmp_path / "reports"
    for kind, report in reports.items():
        directory = evidence / kind
        directory.mkdir(parents=True)
        (directory / "summary.json").write_text(json.dumps(report))
    with pytest.raises(ValueError, match=group):
        synthetic_verify(dist, evidence, commit="commit", run_id="run")
