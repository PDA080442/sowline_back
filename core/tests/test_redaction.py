from core.logging import redact_event_dict, redact_mapping, redact_text


def test_redact_mapping():
    result = redact_mapping({"authorization": "Bearer token", "count": 1})

    assert result["authorization"] == "***REDACTED***"
    assert result["count"] == 1


def test_redact_text_hides_inline_secrets():
    message = redact_text("rejected api_token=super-secret Bearer abc.def")

    assert "super-secret" not in message
    assert "abc.def" not in message
    assert "***REDACTED***" in message


def test_log_processor_redacts_event_fields():
    cleaned = redact_event_dict(None, None, {"event": "failed", "api_token": "super-secret", "note": "ok"})

    assert cleaned["api_token"] == "***REDACTED***"
    assert cleaned["note"] == "ok"
