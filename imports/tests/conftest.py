"""Keep import tests off the network: permissions and rate limit are local."""
import pytest


@pytest.fixture(autouse=True)
def _allow_jira_permissions(monkeypatch):
    monkeypatch.setattr(
        "imports.services.publish.fetch_my_permissions",
        lambda **kwargs: {"CREATE_ISSUES": True, "EDIT_ISSUES": True},
    )
    monkeypatch.setattr("imports.services.publish.acquire_rate_limit", lambda **kwargs: None)
    monkeypatch.setattr("imports.services.publish.search_by_fingerprint", lambda **kwargs: None)
    monkeypatch.setattr("imports.services.duplicates.search_possible_duplicates", lambda **kwargs: [])
