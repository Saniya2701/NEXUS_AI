from dataclasses import dataclass

from fastapi import HTTPException, Request, Response

from app.config import Settings
from app.mcp_client.client import MCPToolClient
from app.models.accounts import User
from app.services.auth_service import AuthService
from app.services.chat_service import ChatService
from app.services.conversation_service import ConversationService

SESSION_COOKIE = "nexus_session"
SIGN_IN_REQUIRED = "Sign in to continue."


@dataclass
class Services:
    settings: Settings
    auth: AuthService
    conversations: ConversationService
    chat: ChatService
    mcp: MCPToolClient
    llm_ready: bool


def get_services(request: Request) -> Services:
    return request.app.state.services


def current_user(request: Request) -> User:
    user = get_services(request).auth.user_for_token(request.cookies.get(SESSION_COOKIE))
    if user is None:
        raise HTTPException(401, SIGN_IN_REQUIRED)
    return user


def client_address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def start_session(request: Request, response: Response, user_id: str, remember: bool) -> None:
    services = get_services(request)
    services.auth.end_session(request.cookies.get(SESSION_COOKIE))
    token, max_age = services.auth.create_session(user_id, remember)
    response.set_cookie(
        SESSION_COOKIE, token, max_age=max_age, path="/", httponly=True, samesite="strict",
        secure=services.settings.cookie_secure,
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="strict")
