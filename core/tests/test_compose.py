"""Local Compose includes the worker and the database scheduler."""
from pathlib import Path


def test_compose_runs_celery_beat():
    text = Path("docker-compose.yml").read_text()

    assert "celery-beat:" in text
    assert "django_celery_beat.schedulers:DatabaseScheduler" in text
    assert "postgres_data:" in text
    assert "redis:" in text
    assert "mailhog:" in text
