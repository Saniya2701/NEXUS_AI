import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient
from google import genai
from google.genai import types

from app.config import Settings
from app.main import create_app
from app.models.schemas import ResearchPlan
from app.services.llm_service import LLMError, LLMService
from tests.conftest import make_plan
from tests.helpers import register


class StubGemini:
    def __init__(self):
        self.replies = []
        self.requests = []
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                stub.requests.append((self.path, json.loads(body)))
                status, text = stub.replies.pop(0)
                payload = (
                    {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": "STOP"}]}
                    if status == 200
                    else {"error": {"code": status, "message": text, "status": "ERROR"}}
                )
                encoded = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

            def log_message(self, *arguments):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def stub(monkeypatch):
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    server = StubGemini()
    yield server
    server.server.shutdown()


def service(stub, retries=0):
    client = genai.Client(api_key="test-key", http_options=types.HttpOptions(
        base_url=f"http://127.0.0.1:{stub.server.server_port}", timeout=10000))
    llm = LLMService(Settings(_env_file=None, llm_max_retries=retries, llm_timeout_seconds=10), client)
    llm._retry_delay = 0
    return llm


def test_structured_output_through_the_real_sdk(stub):
    stub.replies = [(200, make_plan(("calculator", "1+1")).model_dump_json())]
    plan = asyncio.run(service(stub).generate_structured("system", "user", ResearchPlan))
    path, body = stub.requests[0]
    assert plan.tasks[0].tool == "calculator"
    assert "gemini-3.1-flash-lite:generateContent" in path
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert "systemInstruction" in body


@pytest.mark.parametrize(
    ("status", "message", "kind"),
    [(429, "quota", "rate_limit"), (400, "API key not valid", "auth"), (404, "no model", "model"), (503, "busy", "unavailable")],
)
def test_api_errors_are_classified(stub, status, message, kind):
    stub.replies = [(status, message)]
    with pytest.raises(LLMError) as failure:
        asyncio.run(service(stub).generate_text("system", "user"))
    assert failure.value.kind == kind


def test_rate_limit_is_retried(stub):
    stub.replies = [(429, "quota"), (200, "recovered")]
    assert asyncio.run(service(stub, retries=1).generate_text("s", "u")) == "recovered"


def test_invalid_structured_output(stub):
    stub.replies = [(200, "not json")]
    with pytest.raises(LLMError) as failure:
        asyncio.run(service(stub).generate_structured("s", "u", ResearchPlan))
    assert failure.value.kind == "invalid_response"


def test_timeout():
    class SlowModels:
        async def generate_content(self, **arguments):
            await asyncio.sleep(5)

    class SlowClient:
        class aio:
            models = SlowModels()

    llm = LLMService(Settings(_env_file=None, llm_timeout_seconds=0.05, llm_max_retries=0), SlowClient())
    with pytest.raises(LLMError) as failure:
        asyncio.run(llm.generate_text("s", "u"))
    assert failure.value.kind == "timeout"


@pytest.mark.live
def test_live_gemini():
    settings = Settings()
    if not settings.has_api_key:
        pytest.skip("GEMINI_API_KEY is not set, so the real Gemini API is NOT verified")
    reply = asyncio.run(LLMService(settings).generate_text("Reply briefly.", "Say hello."))
    assert reply


def test_signed_in_chat_runs_all_agents_through_the_real_sdk(stub, settings):
    plan = make_plan(("calculator", "20% of 5000"), ("web_search", "python benefits"))
    plan.tasks.pop()
    stub.replies = [(200, plan.model_dump_json()), (200, "The answer from the stub is 1000.")]
    live = settings.model_copy(update={"demo_mode": "false", "gemini_api_key": "test-key"})
    with TestClient(create_app(live, service(stub))) as client:
        register(client)
        reply = client.post("/api/chat", json={"message": "What is 20% of 5000?"}).json()
        stored = client.get(f"/api/conversations/{reply['conversation_id']}").json()
    assert reply["status"] == "completed" and reply["mode"] == "live"
    assert [agent["name"] for agent in reply["agents"]] == ["Research Agent", "Execution Agent", "Response Agent"]
    assert reply["tools"][0]["result"]["result"] == "1000"
    assert stored["messages"][-1]["content"] == "The answer from the stub is 1000."
    assert len(stub.requests) == 2 and "1000" in json.dumps(stub.requests[1][1])


def test_execution_agent_refines_a_search_through_the_real_sdk(stub, settings):
    selection = {"calls": [{"task_id": 1, "tool_name": "web_search", "arguments_json": json.dumps({"query": "refined query", "max_results": 2})}]}
    stub.replies = [(200, make_plan(("web_search", "agents")).model_dump_json()), (200, json.dumps(selection)), (200, "Done.")]
    live = settings.model_copy(update={"demo_mode": "false", "gemini_api_key": "test-key", "tool_timeout_seconds": 30})
    with TestClient(create_app(live, service(stub))) as client:
        register(client)
        reply = client.post("/api/chat", json={"message": "Find information about agents"}).json()
    assert len(stub.requests) == 3
    assert reply["tools"][0]["arguments"] == {"query": "refined query", "max_results": 2}
    assert reply["tools"][0]["status"] in ("success", "error")
    assert reply["response"] == "Done."
