import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.helpers import PASSWORD, open_client, register

PROTECTED = [
    ("get", "/api/auth/me"), ("get", "/api/account"), ("patch", "/api/account"), ("post", "/api/account/password"),
    ("post", "/api/account/recovery-code"), ("post", "/api/account/delete"), ("post", "/api/chat"),
    ("post", "/api/chat/stream"), ("get", "/api/conversations"), ("post", "/api/conversations"),
    ("get", "/api/conversations/abc"), ("patch", "/api/conversations/abc"), ("delete", "/api/conversations/abc"),
    ("delete", "/api/conversations/abc/messages"), ("post", "/api/conversations/abc/retry/stream"),
    ("get", "/api/overview"), ("get", "/api/documents"), ("post", "/api/upload"), ("delete", "/api/documents/a.txt"),
    ("get", "/api/tools"), ("post", "/api/tools/calculator/run"), ("get", "/api/agents"), ("get", "/api/history"),
    ("delete", "/api/history"),
]


@pytest.fixture
def app(settings):
    with TestClient(create_app(settings)) as host:
        yield host


@pytest.fixture
def client(app):
    return open_client(app)


def login(client, email="asha@example.com", password=PASSWORD, remember=False):
    return client.post("/api/auth/login", json={"email": email, "password": password, "remember": remember})


def rows(settings, query):
    connection = sqlite3.connect(settings.database_path)
    try:
        return connection.execute(query).fetchall()
    finally:
        connection.close()


def test_every_private_route_requires_a_session(client):
    for method, path in PROTECTED:
        response = client.request(method.upper(), path, json={})
        assert response.status_code in (401, 422), (method, path, response.status_code)
        if response.status_code == 422:
            assert client.request(method.upper(), path).status_code in (401, 422)


@pytest.mark.parametrize("path", ["/api/auth/me", "/api/account", "/api/conversations", "/api/documents", "/api/history"])
def test_unauthenticated_reads_are_401(client, path):
    assert client.get(path).status_code == 401


def test_register_logs_in_and_stores_only_hashes(client, settings):
    response = register(client, email="Asha@Example.com")
    assert response.status_code == 201
    body = response.json()
    assert body["user"]["email"] == "asha@example.com"
    assert set(body["user"]) == {"id", "full_name", "email", "created_at"}
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "max-age" not in cookie
    password_hash, recovery_hash = rows(settings, "SELECT password_hash, recovery_hash FROM users")[0]
    assert password_hash.startswith("$argon2") and recovery_hash.startswith("$argon2")
    token = client.cookies.get("nexus_session")
    assert token and rows(settings, "SELECT token_hash FROM sessions")[0][0] != token
    stored = settings.database_path.read_bytes()
    assert PASSWORD.encode() not in stored and body["recovery_code"].encode() not in stored


def test_duplicate_email_is_rejected(client):
    assert register(client).status_code == 201
    assert register(client, email="ASHA@example.com").status_code == 409


@pytest.mark.parametrize("changes", [
    {"email": "not-an-email"}, {"password": "short1", "confirm_password": "short1"},
    {"password": "lettersonly", "confirm_password": "lettersonly"}, {"confirm_password": "Different-1"},
    {"full_name": " "},
])
def test_registration_validation_does_not_echo_input(client, changes):
    body = {"full_name": "Asha", "email": "asha@example.com", "password": PASSWORD, "confirm_password": PASSWORD}
    response = client.post("/api/auth/register", json={**body, **changes})
    assert response.status_code in (400, 422)
    assert PASSWORD not in response.text and "Different-1" not in response.text


def test_login_logout_and_generic_failure(client):
    register(client)
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401
    wrong = login(client, password="Wrong-pass-1")
    unknown = login(client, email="nobody@example.com")
    assert wrong.status_code == unknown.status_code == 401 and wrong.json() == unknown.json()
    assert login(client).status_code == 200
    assert client.get("/api/auth/me").json()["email"] == "asha@example.com"


def test_logout_revokes_the_token_on_the_server(app, client):
    register(client)
    token = client.cookies.get("nexus_session")
    client.post("/api/auth/logout")
    replay = open_client(app, cookies={"nexus_session": token})
    assert replay.get("/api/auth/me").status_code == 401


def test_remember_me_sets_persistent_cookie(client):
    register(client)
    assert "max-age=2592000" in login(client, remember=True).headers["set-cookie"].lower()


def test_repeated_failures_are_throttled(client):
    register(client)
    codes = [login(client, password="Wrong-pass-1").status_code for _ in range(6)]
    assert codes[:5] == [401] * 5 and codes[5] == 429
    assert login(client).status_code == 429


def test_expired_and_forged_sessions_are_rejected(app, client, settings):
    register(client)
    connection = sqlite3.connect(settings.database_path)
    with connection:
        connection.execute("UPDATE sessions SET expires_at = '2000-01-01T00:00:00+00:00'")
    connection.close()
    assert client.get("/api/auth/me").status_code == 401
    assert open_client(app, cookies={"nexus_session": "forged"}).get("/api/auth/me").status_code == 401


def test_sessions_survive_a_restart(settings):
    with TestClient(create_app(settings)) as first:
        register(first)
        token = first.cookies.get("nexus_session")
        chat = first.post("/api/chat", json={"message": "Calculate 2+3"}).json()
    with TestClient(create_app(settings), cookies={"nexus_session": token}) as second:
        stored = second.get(f"/api/conversations/{chat['conversation_id']}").json()
        assert [message["role"] for message in stored["messages"]] == ["user", "assistant"]
        assert stored["messages"][1]["result"]["tools"][0]["result"]["result"] == "5"


def test_untrusted_origin_cannot_change_state(client):
    register(client)
    blocked = client.post("/api/conversations", headers={"Origin": "https://evil.example"})
    assert blocked.status_code == 403
    preflight = client.options("/api/conversations", headers={
        "Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in preflight.headers
    assert client.post("/api/conversations", headers={"Origin": "http://testserver"}).status_code == 201


def test_profile_update_and_account_view(client):
    register(client)
    updated = client.patch("/api/account", json={"full_name": "Asha Menon"}).json()
    assert updated["full_name"] == "Asha Menon" and updated["created_at"]
    assert "hash" not in client.get("/api/account").text
    assert client.patch("/api/account", json={"full_name": ""}).status_code == 422


def test_change_password_ends_other_sessions(app, client):
    register(client)
    other = open_client(app)
    login(other)
    body = {"current_password": "Wrong-pass-1", "new_password": "Orbit-pass-43", "confirm_password": "Orbit-pass-43"}
    assert client.post("/api/account/password", json=body).status_code == 400
    assert client.post("/api/account/password", json={**body, "current_password": PASSWORD}).status_code == 204
    assert client.get("/api/auth/me").status_code == 200
    assert other.get("/api/auth/me").status_code == 401
    assert login(other).status_code == 401
    assert login(other, password="Orbit-pass-43").status_code == 200


def test_recovery_code_resets_the_password_once(client):
    code = register(client).json()["recovery_code"]
    body = {"email": "asha@example.com", "recovery_code": code.lower(), "new_password": "Orbit-pass-44",
            "confirm_password": "Orbit-pass-44"}
    reset = client.post("/api/auth/recover", json=body)
    assert reset.status_code == 200 and reset.json()["recovery_code"] != code
    assert client.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/recover", json=body).status_code == 400
    assert login(client, password="Orbit-pass-44").status_code == 200


def test_new_recovery_code_needs_the_password(client):
    register(client)
    assert client.post("/api/account/recovery-code", json={"password": "Wrong-pass-1"}).status_code == 400
    assert client.post("/api/account/recovery-code", json={"password": PASSWORD}).status_code == 200


def test_delete_account_removes_all_data(client, settings):
    user = register(client).json()["user"]
    client.post("/api/chat", json={"message": "Calculate 2+3"})
    folder = settings.data_directory / "users" / user["id"]
    assert folder.is_dir()
    assert client.post("/api/account/delete", json={"password": "Wrong-pass-1"}).status_code == 400
    assert client.post("/api/account/delete", json={"password": PASSWORD}).status_code == 204
    assert client.get("/api/auth/me").status_code == 401 and login(client).status_code == 401
    for table in ("users", "sessions", "conversations", "messages", "workflows"):
        assert rows(settings, f"SELECT COUNT(*) FROM {table}")[0][0] == 0
    assert not folder.exists()


def test_passwords_and_tokens_are_not_logged(client, caplog):
    with caplog.at_level("DEBUG"):
        code = register(client).json()["recovery_code"]
        token = client.cookies.get("nexus_session")
        login(client, password="Wrong-pass-1")
    assert not any(secret in caplog.text for secret in (PASSWORD, "Wrong-pass-1", token, code))
