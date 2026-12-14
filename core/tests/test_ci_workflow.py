"""The GitHub Actions workflow is the CI gate for the backend test suite."""
from pathlib import Path


def test_pytest_workflow_runs_the_suite():
    workflow = Path(".github/workflows/pytest.yml").read_text()

    assert "pytest" in workflow
    assert "python -m pytest -q" in workflow
    assert "config.settings.test" in workflow
    assert "requirements.txt" in workflow
