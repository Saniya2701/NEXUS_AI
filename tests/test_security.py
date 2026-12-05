import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.agents.rule_planner import build_rule_plan, find_expression
from app.main import create_app
from tests.helpers import PASSWORD, open_client, register


@pytest.fixture
def host(settings):
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.mark.parametrize("filler", [" ", "(", ")", "1", "1 ", "( ", ") ", "1,", "-", "%"])
def test_rule_planner_stays_fast_on_hostile_input(filler):
    message = ("calculate 1" + filler * 4000)[:4000] + "a"
    started = time.perf_counter()
    find_expression(message)
    build_rule_plan(message, [])
    assert time.perf_counter() - started < 3


@pytest.mark.parametrize(("message", "expression"), [
    ("Calculate 15%   of    25000", "15% of 25000"),
    ("what is (2 + 3) * 4", "(2 + 3) * 4"),
    ("compute 10 percent of 90", "10 percent of 90"),
    ("calculate 12 x (3+1)", "12 x (3+1)"),
])
def test_rule_planner_still_finds_expressions(message, expression):
    assert find_expression(message) == expression


def test_parallel_guesses_cannot_exceed_the_limit(host):
    register(host)
    body = {"email": "asha@example.com", "password": "Wrong-pass-1"}
    with ThreadPoolExecutor(max_workers=20) as pool:
        codes = list(pool.map(lambda _: open_client(host).post("/api/auth/login", json=body).status_code, range(20)))
    assert codes.count(401) == 5 and codes.count(429) == 15


def test_successful_logins_are_not_counted(host):
    register(host)
    body = {"email": "asha@example.com", "password": PASSWORD}
    assert [open_client(host).post("/api/auth/login", json=body).status_code for _ in range(8)] == [200] * 8


def test_upload_is_refused_before_parsing(host):
    anonymous = open_client(host).post("/api/upload", content=b"not multipart", headers={"Content-Type": "multipart/form-data"})
    assert anonymous.status_code == 401
    register(host)
    large = host.post("/api/upload", files={"file": ("big.txt", b"x" * (2 * 1024 * 1024), "text/plain")})
    assert large.status_code == 413
    assert host.post("/api/chat", content=b"x" * 300_000, headers={"Content-Type": "application/json"}).status_code == 413
    assert host.post("/api/chat", content=iter([b"{}"])).status_code == 411


def test_unknown_host_header_is_rejected(host):
    assert host.get("/api/health", headers={"Host": "rebind.example"}).status_code == 400


def test_unencodable_tool_arguments_are_a_validation_error(host):
    register(host)
    raw = b'{"arguments": {"expression": "\\ud800"}}'
    response = host.post("/api/tools/calculator/run", content=raw, headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    good = host.post("/api/tools/calculator/run", json={"arguments": {"expression": "2+2"}})
    assert good.json()["status"] == "success"


def test_message_text_is_not_logged(host, caplog):
    register(host)
    with caplog.at_level("INFO"):
        host.post("/api/chat", json={"message": "search for private-phrase-zzz"})
    ours = [record.getMessage() for record in caplog.records if record.name.startswith("nexus")]
    assert ours and not any("private-phrase-zzz" in line for line in ours)


def test_security_headers_and_docs_default(host):
    page = host.get("/")
    assert "default-src 'self'" in page.headers["content-security-policy"]
    assert host.get("/docs").status_code == 404 and host.get("/openapi.json").status_code == 404
