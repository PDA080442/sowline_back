import logging

import pytest
from django.http import HttpResponse
from django.test import RequestFactory

from core.context import TRACE_ID_HEADER
from core.middleware import TraceIdMiddleware


@pytest.fixture
def rf():
    return RequestFactory()


def _get_response(request):
    return HttpResponse("ok")


def test_trace_id_generated_when_missing(rf):
    middleware = TraceIdMiddleware(_get_response)
    request = rf.get("/health/")
    response = middleware(request)

    assert hasattr(request, "trace_id")
    assert request.trace_id
    assert response[TRACE_ID_HEADER] == request.trace_id


def test_trace_id_preserved_from_header(rf):
    middleware = TraceIdMiddleware(_get_response)
    request = rf.get("/health/", headers={TRACE_ID_HEADER: "client-trace"})
    response = middleware(request)

    assert request.trace_id == "client-trace"
    assert response[TRACE_ID_HEADER] == "client-trace"


@pytest.mark.django_db
def test_request_log_records_method_path_and_status(api_client, caplog):
    with caplog.at_level(logging.INFO):
        response = api_client.get("/health/?token=super-secret")

    assert response.status_code == 200
    messages = " ".join(record.getMessage() for record in caplog.records)
    assert "http_request" in messages
    assert "/health/" in messages
    assert "super-secret" not in messages
