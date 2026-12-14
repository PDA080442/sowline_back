"""The release workflow can be merged without deploying anywhere."""
from pathlib import Path


def test_deploy_jobs_are_manual_placeholders():
    text = Path(".github/workflows/release.yml").read_text()

    assert "workflow_dispatch" in text
    assert "python -m pytest -q" in text
    assert "python manage.py check_migrations" in text
    assert "docker build -t sowline-back:ci ." in text
    assert "github.event.inputs.deploy == 'true'" in text
    assert "This job does not call an external host." in text
    assert "render.com" not in text.lower()
    assert "curl " not in text
