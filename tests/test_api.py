import json

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.helpers import build_pdf, register


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as test_client:
        assert register(test_client).status_code == 201
        yield test_client


def workspace_of(client, settings):
    return settings.data_directory / "users" / client.get("/api/auth/me").json()["id"]


def test_health(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["mode"] == "demo"
    assert body["mcp_connected"] and body["tool_count"] == 3


def test_tools_agents_and_frontend(client):
    assert len(client.get("/api/tools").json()) == 3
    assert len(client.get("/api/agents").json()) == 3
    assert "NEXUS" in client.get("/").text
    for asset in ("css/style.css", "js/app.js", "js/robot.js", "assets/vendor/three.module.min.js",
                  "assets/vendor/three.core.min.js", "assets/logo.svg"):
        assert client.get(f"/static/{asset}").status_code == 200
    assert client.get("/static/js/app.js").headers["content-type"].startswith("text/javascript")


def test_chat_and_history(client):
    reply = client.post("/api/chat", json={"message": "Calculate 15% of 25000."}).json()
    assert reply["status"] == "completed" and "3750" in reply["response"]
    assert client.get("/api/history").json()[0]["id"] == reply["id"]
    assert client.delete("/api/history").status_code == 204
    assert client.get("/api/history").json() == []


def test_stream_delivers_events_then_result(client):
    reply = client.post("/api/chat/stream", json={"message": "Calculate 2+2"})
    lines = [json.loads(line) for line in reply.text.splitlines()]
    assert [line["type"] for line in lines[:-1]] == ["event"] * (len(lines) - 1)
    assert lines[-1]["type"] == "result"
    assert [line["event"] for line in lines[:-1]] == lines[-1]["result"]["events"]


@pytest.mark.parametrize("payload", [{}, {"message": ""}, {"message": "   "}, {"message": "x" * 5000}])
def test_chat_validation(client, payload):
    assert client.post("/api/chat", json=payload).status_code == 422


def test_upload_and_summarize_pdf(client, tmp_path):
    build_pdf(tmp_path / "plan.pdf", "Launch is planned for March")
    with open(tmp_path / "plan.pdf", "rb") as handle:
        uploaded = client.post("/api/upload", files={"file": ("plan.pdf", handle, "application/pdf")})
    assert uploaded.status_code == 201
    reply = client.post("/api/chat", json={"message": "Summarize it", "document": "plan.pdf"}).json()
    assert reply["tools"][0]["tool"] == "file_reader" and "March" in reply["response"]


def test_upload_names_are_sanitized_and_not_overwritten(client, settings):
    first = client.post("/api/upload", files={"file": ("../../evil.txt", b"one", "text/plain")}).json()
    second = client.post("/api/upload", files={"file": ("evil.txt", b"two", "text/plain")}).json()
    assert (first["filename"], second["filename"]) == ("evil.txt", "evil_2.txt")
    assert (workspace_of(client, settings) / "evil.txt").read_bytes() == b"one"
    assert client.delete("/api/documents/evil.txt").status_code == 204
    assert client.delete("/api/documents/evil.txt").status_code == 404


@pytest.mark.parametrize(
    ("name", "content", "content_type", "status"),
    [
        ("a.exe", b"x", "application/octet-stream", 415),
        ("a.pdf", b"not a pdf", "application/pdf", 415),
        ("a.txt", b"x", "image/png", 415),
        ("a.txt", b"", "text/plain", 400),
        ("a.txt", b"\xff\x81\x00", "text/plain", 415),
        ("a.txt", b"x" * (1024 * 1024 + 1), "text/plain", 413),
    ],
)
def test_upload_rejections(client, name, content, content_type, status):
    assert client.post("/api/upload", files={"file": (name, content, content_type)}).status_code == status


def test_direct_tool_run(client):
    good = client.post("/api/tools/calculator/run", json={"arguments": {"expression": "6*7"}}).json()
    assert good["status"] == "success" and good["result"]["result"] == "42"
    assert client.post("/api/tools/unknown/run", json={"arguments": {}}).status_code == 404


def test_live_mode_without_key_is_explicit(settings):
    with TestClient(create_app(settings.model_copy(update={"demo_mode": "false"}))) as client:
        register(client)
        assert client.post("/api/chat", json={"message": "hi"}).status_code == 503
        assert client.get("/api/health").json()["status"] == "degraded"


def test_secrets_are_never_returned(settings):
    configured = settings.model_copy(update={"gemini_api_key": "super-secret-value"})
    with TestClient(create_app(configured)) as client:
        register(client)
        for path in ("/api/health", "/api/overview", "/api/account", "/api/agents", "/api/tools", "/"):
            assert "super-secret-value" not in client.get(path).text
