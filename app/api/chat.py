from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.api.dependencies import Services, current_user, get_services
from app.models.accounts import User
from app.models.schemas import ChatRequest, ChatResponse, Conversation, ConversationRename, ConversationSummary
from app.services.chat_service import stream_workflow

MISSING_KEY_MESSAGE = "GEMINI_API_KEY is missing. Add it to .env or set DEMO_MODE=true, then restart."
STREAM_TYPE = "application/x-ndjson"

router = APIRouter(prefix="/api")


def ready_services(request: Request) -> Services:
    services = get_services(request)
    if not services.llm_ready:
        raise HTTPException(503, MISSING_KEY_MESSAGE)
    return services


@router.post("/chat", response_model=ChatResponse)
async def chat(body: ChatRequest, user: User = Depends(current_user), services: Services = Depends(ready_services)) -> ChatResponse:
    return await services.chat.send(user, body)


@router.post("/chat/stream")
async def chat_stream(body: ChatRequest, user: User = Depends(current_user), services: Services = Depends(ready_services)) -> StreamingResponse:
    lines = await stream_workflow(lambda listener: services.chat.send(user, body, listener))
    return StreamingResponse(lines, media_type=STREAM_TYPE)


@router.post("/conversations/{conversation_id}/retry/stream")
async def retry_stream(conversation_id: str, user: User = Depends(current_user), services: Services = Depends(ready_services)) -> StreamingResponse:
    lines = await stream_workflow(lambda listener: services.chat.retry(user, conversation_id, listener))
    return StreamingResponse(lines, media_type=STREAM_TYPE)


@router.get("/conversations", response_model=list[ConversationSummary])
async def list_conversations(request: Request, user: User = Depends(current_user)) -> list[ConversationSummary]:
    return get_services(request).conversations.recent(user.id)


@router.post("/conversations", response_model=ConversationSummary, status_code=201)
async def create_conversation(request: Request, user: User = Depends(current_user)) -> ConversationSummary:
    return get_services(request).conversations.create(user.id)


@router.get("/conversations/{conversation_id}", response_model=Conversation)
async def get_conversation(conversation_id: str, request: Request, user: User = Depends(current_user)) -> Conversation:
    services = get_services(request)
    conversation = services.conversations.get(user.id, conversation_id)
    conversation.pending = services.chat.is_pending(conversation_id)
    return conversation


@router.patch("/conversations/{conversation_id}", response_model=ConversationSummary)
async def rename_conversation(conversation_id: str, body: ConversationRename, request: Request, user: User = Depends(current_user)) -> ConversationSummary:
    return get_services(request).conversations.rename(user.id, conversation_id, body.title)


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: str, request: Request, user: User = Depends(current_user)) -> None:
    get_services(request).conversations.delete(user.id, conversation_id)


@router.delete("/conversations/{conversation_id}/messages", status_code=204)
async def clear_conversation(conversation_id: str, request: Request, user: User = Depends(current_user)) -> None:
    services = get_services(request)
    services.conversations.summary(user.id, conversation_id)
    services.chat.require_idle(conversation_id)
    services.conversations.clear_messages(user.id, conversation_id)
