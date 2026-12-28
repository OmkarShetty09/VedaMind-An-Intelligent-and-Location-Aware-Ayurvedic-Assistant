"""The service's own HTTP surface."""

import pytest
from fastapi.testclient import TestClient

from app.core import orchestrator
from app.core.errors import GenerationError
from app.main import app

client = TestClient(app)
AUTH = {"X-RAG-Admin-Token": "test-token"}


@pytest.fixture(autouse=True)
def token(monkeypatch):
    from app import deps

    monkeypatch.setattr(deps.settings, "rag_admin_token", "test-token")


@pytest.mark.parametrize("path", ["/chat", "/ingest", "/retrieve"])
def test_every_route_needs_the_token(path):
    assert client.post(f"/api/v1{path}", json={"message": "x", "query": "x"}).status_code == 422
    wrong = {"X-RAG-Admin-Token": "nope"}
    assert client.post(f"/api/v1{path}", json={"message": "x", "query": "x"}, headers=wrong).status_code == 401


@pytest.mark.parametrize("error", [GenerationError("key AIzaSECRET rejected"), ValueError("db password")])
def test_internal_errors_are_not_sent_out(monkeypatch, error):
    def broken(*_a, **_k):
        raise error
        yield

    monkeypatch.setattr(orchestrator, "run", broken)
    body = client.post("/api/v1/chat", json={"message": "x"}, headers=AUTH).text
    assert '"type": "error"' in body and "SECRET" not in body and "password" not in body


def test_overlong_message_is_refused():
    assert client.post("/api/v1/chat", json={"message": "x" * 9000}, headers=AUTH).status_code == 422


def test_ready_only_with_a_filled_knowledge_base(monkeypatch):
    from app.retrieval import deps_store

    class Store:
        count = 0

        def count_chunks(self):
            return self.count

    monkeypatch.setattr(deps_store, "get_store", Store)
    assert client.get("/readyz").status_code == 503
    Store.count = 5
    assert client.get("/readyz").status_code == 200
    assert "vedamind_rag_chunks 5.0" in client.get("/metrics").text
    assert client.get("/healthz").status_code == 200


def test_log_id_from_a_header_must_look_like_one():
    ok = client.get("/healthz", headers={"X-Correlation-ID": "abc-123"})
    odd = client.get("/healthz", headers={"X-Correlation-ID": "x\" evil=1 {}"})
    assert (ok.headers["X-Correlation-ID"], odd.headers["X-Correlation-ID"]) == ("abc-123", "")
