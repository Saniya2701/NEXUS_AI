import json

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import FakeLLM, make_plan
from tests.helpers import open_client, register


@pytest.fixture
def app(settings):
    with TestClient(create_app(settings)) as host:
        yield host


@pytest.fixture
def asha(app):
    client = open_client(app)
    register(client)
    return client


@pytest.fixture
def ravi(app):
    client = open_client(app)
    register(client, email="ravi@example.com", name="Ravi Kumar")
    return client


def say(client, message, conversation_id=None, **extra):
    return client.post("/api/chat", json={"message": message, "conversation_id": conversation_id, **extra})


def detail(client, conversation_id):
    return client.get(f"/api/conversations/{conversation_id}").json()


def test_new_chat_title_and_messages(asha):
    created = asha.post("/api/conversations").json()
    assert created["title"] == "New chat" and created["message_count"] == 0
    reply = say(asha, "Calculate 15% of 25000.", created["id"]).json()
    assert reply["conversation_id"] == created["id"]
    stored = detail(asha, created["id"])
    assert stored["title"] == "Calculate 15% of 25000"
    assert [message["role"] for message in stored["messages"]] == ["user", "assistant"]
    assert all(message["created_at"] for message in stored["messages"])


def test_conversations_stay_separate_and_ordered(asha):
    first = say(asha, "Calculate 1+1").json()["conversation_id"]
    second = asha.post("/api/conversations").json()["id"]
    assert detail(asha, second)["messages"] == []
    say(asha, "Calculate 2+2", second)
    say(asha, "Calculate 3+3", first)
    assert [item["id"] for item in asha.get("/api/conversations").json()] == [first, second]
    assert [m["content"] for m in detail(asha, second)["messages"] if m["role"] == "user"] == ["Calculate 2+2"]


def test_language_model_never_receives_another_chat(settings):
    llm = FakeLLM(plan=make_plan(), text="Noted.")
    live = settings.model_copy(update={"demo_mode": "false", "gemini_api_key": "test-key"})
    with TestClient(create_app(live, llm)) as client:
        register(client)
        first = say(client, "The secret word is pineapple").json()["conversation_id"]
        llm.prompts.clear()
        say(client, "And what about this?", first)
        assert any("pineapple" in prompt for prompt in llm.prompts)
        llm.prompts.clear()
        say(client, "What did I tell you?")
        assert llm.prompts and not any("pineapple" in prompt for prompt in llm.prompts)


def test_rename_clear_and_delete(asha):
    conversation = say(asha, "Calculate 2+2").json()["conversation_id"]
    path = f"/api/conversations/{conversation}"
    assert asha.patch(path, json={"title": "Maths"}).json()["title"] == "Maths"
    assert asha.patch(path, json={"title": "   "}).status_code == 422
    assert asha.delete(f"{path}/messages").status_code == 204
    assert detail(asha, conversation)["messages"] == [] and asha.get("/api/history").json() == []
    assert asha.delete(path).status_code == 204
    assert asha.get(path).status_code == 404 and asha.get("/api/conversations").json() == []


def test_deleting_a_chat_removes_its_workflows(asha):
    conversation = say(asha, "Calculate 2+2").json()["conversation_id"]
    kept = say(asha, "Calculate 4+4").json()["id"]
    asha.delete(f"/api/conversations/{conversation}")
    assert [record["id"] for record in asha.get("/api/history").json()] == [kept]


def test_retry_replaces_the_last_reply(asha):
    conversation = say(asha, "Calculate 6*7").json()["conversation_id"]
    reply = asha.post(f"/api/conversations/{conversation}/retry/stream", json={})
    assert json.loads(reply.text.splitlines()[-1])["type"] == "result"
    messages = detail(asha, conversation)["messages"]
    assert [message["role"] for message in messages] == ["user", "assistant"]
    empty = asha.post("/api/conversations").json()["id"]
    assert asha.post(f"/api/conversations/{empty}/retry/stream", json={}).status_code >= 400


@pytest.mark.parametrize(("method", "suffix", "body"), [
    ("GET", "", None), ("PATCH", "", {"title": "Hijacked"}), ("DELETE", "", None),
    ("DELETE", "/messages", None), ("POST", "/retry/stream", {}),
])
def test_other_users_cannot_touch_a_conversation(asha, ravi, method, suffix, body):
    conversation = say(asha, "Calculate 2+2").json()["conversation_id"]
    assert ravi.request(method, f"/api/conversations/{conversation}{suffix}", json=body).status_code == 404
    stored = detail(asha, conversation)
    assert stored["title"] == "Calculate 2+2" and len(stored["messages"]) == 2


@pytest.mark.parametrize("path", ["/api/chat", "/api/chat/stream"])
def test_other_users_cannot_post_into_a_conversation(asha, ravi, path):
    conversation = say(asha, "Calculate 2+2").json()["conversation_id"]
    assert ravi.post(path, json={"message": "intrude", "conversation_id": conversation}).status_code == 404
    assert len(detail(asha, conversation)["messages"]) == 2


def test_lists_history_and_overview_are_per_user(asha, ravi):
    say(asha, "Calculate 2+2")
    assert ravi.get("/api/conversations").json() == [] and ravi.get("/api/history").json() == []
    assert ravi.delete("/api/history").status_code == 204
    assert len(asha.get("/api/history").json()) == 1
    mine = asha.get("/api/overview").json()
    theirs = ravi.get("/api/overview").json()
    assert (mine["conversation_count"], mine["message_count"], mine["successful_tool_calls"]) == (1, 2, 1)
    assert (theirs["conversation_count"], theirs["message_count"], theirs["tool_call_count"]) == (0, 0, 0)
    assert mine["agent_count"] == 3 and mine["health"]["mcp_connected"] and len(mine["tools"]) == 3


def test_documents_are_private_through_the_api_and_mcp(asha, ravi):
    asha.post("/api/upload", files={"file": ("secret.txt", b"Lighthouse budget is 9", "text/plain")})
    assert "secret.txt" not in ravi.get("/api/documents").text
    assert ravi.delete("/api/documents/secret.txt").status_code == 404
    owner = asha.post("/api/tools/file_reader/run", json={"arguments": {"filename": "secret.txt"}}).json()
    assert owner["status"] == "success"
    owner_id = asha.get("/api/auth/me").json()["id"]
    for name in ("secret.txt", f"../{owner_id}/secret.txt", f"users/{owner_id}/secret.txt"):
        attempt = ravi.post("/api/tools/file_reader/run", json={"arguments": {"filename": name}}).json()
        assert attempt["status"] == "error" and "Lighthouse" not in json.dumps(attempt)
    chat = say(ravi, "Summarize it", document="secret.txt")
    assert "Lighthouse" not in chat.text
