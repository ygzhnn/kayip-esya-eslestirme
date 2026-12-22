import pytest
from fastapi.testclient import TestClient

from lostfound.web import main
from lostfound.web.main import app


@pytest.fixture(autouse=True)
def restore_state():
    before = app.state.models
    yield
    app.state.models = before


def test_health_tells_model_state(monkeypatch):
    client = TestClient(app)
    assert client.get("/health").json() == {"status": "ok", "models": "loading"}
    app.state.models = "error"
    assert client.get("/health").json()["models"] == "error"
    monkeypatch.setattr(main, "is_ready", lambda: True)
    assert client.get("/health").json()["models"] == "ready"


def test_loading_is_retried_without_internet(monkeypatch):
    calls = []

    def load():
        calls.append("load")
        if len(calls) == 1:
            raise OSError("internet yok")

    monkeypatch.setattr(main, "RETRY_SECONDS", 0)
    monkeypatch.setattr(main, "get_extractor", load)
    monkeypatch.setattr(main, "process_pending", lambda: calls.append("pending"))
    main._warm_up()
    assert calls == ["load", "load", "pending"]
