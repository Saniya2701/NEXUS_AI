import time
import uuid
from collections.abc import Callable
from datetime import datetime, timezone

from app.models.schemas import AgentRun, StepStatus, ToolExecution, WorkflowEvent
from app.utils.logger import get_logger

logger = get_logger("workflow")

EventListener = Callable[[WorkflowEvent], None]


class WorkflowRun:
    def __init__(self, listener: EventListener | None = None) -> None:
        self.id = uuid.uuid4().hex[:12]
        self.created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.events: list[WorkflowEvent] = []
        self.agents: list[AgentRun] = []
        self.tools: list[ToolExecution] = []
        self.warnings: list[str] = []
        self._listener = listener
        self._started = time.perf_counter()

    def elapsed_ms(self) -> int:
        return int((time.perf_counter() - self._started) * 1000)

    def emit(self, actor: str, title: str, status: StepStatus, message: str) -> None:
        event = WorkflowEvent(
            sequence=len(self.events) + 1,
            actor=actor,
            title=title,
            status=status,
            message=message,
            elapsed_ms=self.elapsed_ms(),
        )
        self.events.append(event)
        logger.info("[%s] %s %s", self.id, actor, status)
        if self._listener:
            self._listener(event)

    def warn(self, message: str) -> None:
        if message not in self.warnings:
            self.warnings.append(message)
