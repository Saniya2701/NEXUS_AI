import asyncio
from collections.abc import AsyncIterator
import json

from fastapi import HTTPException

from app.models.accounts import User
from app.models.schemas import ChatRequest, ChatResponse, ChatTurn, WorkflowEvent
from app.orchestrator.orchestrator import Orchestrator, WorkflowInput
from app.services.auth_service import AuthService
from app.services.conversation_service import ConversationService
from app.services.workflow_service import EventListener
from app.utils.logger import get_logger

logger = get_logger("chat")


class ChatService:
    def __init__(self, orchestrator: Orchestrator, conversations: ConversationService, auth: AuthService) -> None:
        self._orchestrator = orchestrator
        self._conversations = conversations
        self._auth = auth
        self._active: dict[str, asyncio.Task] = {}

    def is_pending(self, conversation_id: str) -> bool:
        return conversation_id in self._active

    def require_idle(self, conversation_id: str) -> None:
        if self.is_pending(conversation_id):
            raise HTTPException(409, "The agents are still working in this conversation.")

    def send(self, user: User, request: ChatRequest, listener: EventListener | None = None) -> asyncio.Task:
        conversation_id = request.conversation_id
        if conversation_id:
            self._conversations.summary(user.id, conversation_id)
            self.require_idle(conversation_id)
        else:
            conversation_id = self._conversations.create(user.id).id
        history = self._conversations.context(user.id, conversation_id)
        self._conversations.add_user_message(user.id, conversation_id, request.message, request.document)
        return self._start(user, conversation_id, request.message, request.document, history, listener)

    def retry(self, user: User, conversation_id: str, listener: EventListener | None = None) -> asyncio.Task:
        self._conversations.summary(user.id, conversation_id)
        self.require_idle(conversation_id)
        question = self._conversations.rewind_to_last_question(user.id, conversation_id)
        history = self._conversations.context(user.id, conversation_id, before_message=question.id)
        return self._start(user, conversation_id, question.content, question.document, history, listener)

    async def shutdown(self) -> None:
        if self._active:
            await asyncio.wait(list(self._active.values()), timeout=5)
        for task in list(self._active.values()):
            task.cancel()

    def _start(
        self, user: User, conversation_id: str, message: str, document: str | None,
        history: list[ChatTurn], listener: EventListener | None,
    ) -> asyncio.Task:
        workflow = WorkflowInput(
            conversation_id=conversation_id,
            message=message,
            history=history,
            document=document,
            documents=[item.filename for item in self._auth.documents_for(user.id).list_documents()],
            workspace=user.id,
        )
        task = asyncio.create_task(self._run(user, workflow, listener))
        self._active[conversation_id] = task
        task.add_done_callback(lambda _: self._active.pop(conversation_id, None))
        return task

    async def _run(self, user: User, workflow: WorkflowInput, listener: EventListener | None) -> ChatResponse:
        response = await self._orchestrator.run(workflow, listener)
        if not self._conversations.save_reply(user.id, response):
            logger.info("Reply discarded because conversation %s no longer exists", workflow.conversation_id)
        return response


async def stream_workflow(start) -> AsyncIterator[str]:
    queue: asyncio.Queue[WorkflowEvent | None] = asyncio.Queue()
    task = start(queue.put_nowait)
    task.add_done_callback(lambda _: queue.put_nowait(None))

    async def lines() -> AsyncIterator[str]:
        while (event := await queue.get()) is not None:
            yield json.dumps({"type": "event", "event": event.model_dump()}) + "\n"
        try:
            result = task.result()
        except Exception:
            logger.exception("Streaming workflow failed")
            yield json.dumps({"type": "error", "detail": "The workflow failed unexpectedly."}) + "\n"
            return
        yield json.dumps({"type": "result", "result": result.model_dump()}) + "\n"

    return lines()
