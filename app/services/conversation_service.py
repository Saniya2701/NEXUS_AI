import re
import sqlite3
import uuid

from fastapi import HTTPException

from app.database import Database, utc_now
from app.models.schemas import ChatResponse, ChatTurn, Conversation, ConversationSummary, Message

DEFAULT_TITLE = "New chat"
TITLE_LENGTH = 48
CONTEXT_TURNS = 8
HISTORY_LIMIT = 50
NOT_FOUND = "Conversation not found."
FILLER = re.compile(r"^(?:(?:hey|hi|hello)[,!\s]+)?(?:(?:please|can you|could you|would you|i want you to|i need you to)\s+)+", re.IGNORECASE)

SUMMARY_QUERY = (
    "SELECT conversations.*, (SELECT COUNT(*) FROM messages WHERE messages.conversation_id = conversations.id) "
    "AS message_count FROM conversations WHERE conversations.user_id = ?"
)


def make_title(message: str) -> str:
    text = " ".join(message.split())
    text = FILLER.sub("", text).strip(" .!?,:;") or text
    if len(text) > TITLE_LENGTH:
        shortened = text[:TITLE_LENGTH + 1].rsplit(" ", 1)[0][:TITLE_LENGTH]
        text = f"{shortened.rstrip(' .,:;')}..."
    return text[:1].upper() + text[1:] if text else DEFAULT_TITLE


class ConversationService:
    def __init__(self, database: Database) -> None:
        self._database = database

    def recent(self, user_id: str, limit: int = 200) -> list[ConversationSummary]:
        with self._database.connect() as connection:
            rows = connection.execute(
                f"{SUMMARY_QUERY} ORDER BY conversations.updated_at DESC LIMIT ?", (user_id, limit)
            ).fetchall()
        return [_summary(row) for row in rows]

    def create(self, user_id: str) -> ConversationSummary:
        conversation_id = uuid.uuid4().hex
        now = utc_now()
        with self._database.connect() as connection:
            connection.execute(
                "INSERT INTO conversations VALUES (?, ?, ?, ?, ?)", (conversation_id, user_id, DEFAULT_TITLE, now, now)
            )
        return ConversationSummary(id=conversation_id, title=DEFAULT_TITLE, created_at=now, updated_at=now, message_count=0)

    def summary(self, user_id: str, conversation_id: str) -> ConversationSummary:
        with self._database.connect() as connection:
            row = connection.execute(
                f"{SUMMARY_QUERY} AND conversations.id = ?", (user_id, conversation_id)
            ).fetchone()
        if row is None:
            raise HTTPException(404, NOT_FOUND)
        return _summary(row)

    def get(self, user_id: str, conversation_id: str) -> Conversation:
        summary = self.summary(user_id, conversation_id)
        with self._database.connect() as connection:
            rows = connection.execute(
                "SELECT messages.*, workflows.record FROM messages "
                "JOIN conversations ON conversations.id = messages.conversation_id "
                "LEFT JOIN workflows ON workflows.id = messages.workflow_id AND workflows.user_id = conversations.user_id "
                "WHERE messages.conversation_id = ? AND conversations.user_id = ? ORDER BY messages.id",
                (conversation_id, user_id),
            ).fetchall()
        return Conversation(**summary.model_dump(), messages=[_message(row) for row in rows])

    def rename(self, user_id: str, conversation_id: str, title: str) -> ConversationSummary:
        self._change(
            "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ? AND user_id = ?",
            (title, utc_now(), conversation_id, user_id),
        )
        return self.summary(user_id, conversation_id)

    def delete(self, user_id: str, conversation_id: str) -> None:
        self._change("DELETE FROM conversations WHERE id = ? AND user_id = ?", (conversation_id, user_id))

    def clear_messages(self, user_id: str, conversation_id: str) -> None:
        self.summary(user_id, conversation_id)
        with self._database.connect() as connection:
            connection.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
            connection.execute("DELETE FROM workflows WHERE conversation_id = ? AND user_id = ?", (conversation_id, user_id))

    def context(self, user_id: str, conversation_id: str, before_message: int | None = None) -> list[ChatTurn]:
        messages = self.get(user_id, conversation_id).messages
        if before_message is not None:
            messages = [message for message in messages if message.id < before_message]
        return [ChatTurn(role=message.role, content=message.content[:20000]) for message in messages[-CONTEXT_TURNS:]]

    def add_user_message(self, user_id: str, conversation_id: str, content: str, document: str | None) -> None:
        summary = self.summary(user_id, conversation_id)
        now = utc_now()
        title = make_title(content) if summary.message_count == 0 and summary.title == DEFAULT_TITLE else summary.title
        with self._database.connect() as connection:
            connection.execute(
                "INSERT INTO messages (conversation_id, role, content, document, created_at) VALUES (?, 'user', ?, ?, ?)",
                (conversation_id, content, document, now),
            )
            connection.execute(
                "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ? AND user_id = ?",
                (title, now, conversation_id, user_id),
            )

    def rewind_to_last_question(self, user_id: str, conversation_id: str) -> Message:
        questions = [message for message in self.get(user_id, conversation_id).messages if message.role == "user"]
        if not questions:
            raise HTTPException(400, "There is no message to retry.")
        last = questions[-1]
        with self._database.connect() as connection:
            connection.execute(
                "DELETE FROM workflows WHERE id IN (SELECT workflow_id FROM messages WHERE conversation_id = ? AND id > ?)",
                (conversation_id, last.id),
            )
            connection.execute("DELETE FROM messages WHERE conversation_id = ? AND id > ?", (conversation_id, last.id))
        return last

    def save_reply(self, user_id: str, response: ChatResponse) -> bool:
        now = utc_now()
        with self._database.connect() as connection:
            updated = connection.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ? AND user_id = ?",
                (now, response.conversation_id, user_id),
            )
            if updated.rowcount == 0:
                return False
            connection.execute(
                "INSERT INTO workflows VALUES (?, ?, ?, ?, ?, ?)",
                (response.id, user_id, response.conversation_id, response.status, now, response.model_dump_json()),
            )
            connection.execute(
                "INSERT INTO messages (conversation_id, role, content, workflow_id, created_at) VALUES (?, 'assistant', ?, ?, ?)",
                (response.conversation_id, response.response, response.id, now),
            )
        return True

    def workflows(self, user_id: str, limit: int = HISTORY_LIMIT) -> list[ChatResponse]:
        with self._database.connect() as connection:
            rows = connection.execute(
                "SELECT record FROM workflows WHERE user_id = ? ORDER BY created_at DESC LIMIT ?", (user_id, limit)
            ).fetchall()
        return [ChatResponse.model_validate_json(row["record"]) for row in rows]

    def clear_workflows(self, user_id: str) -> None:
        with self._database.connect() as connection:
            connection.execute("DELETE FROM workflows WHERE user_id = ?", (user_id,))

    def statistics(self, user_id: str) -> dict[str, int]:
        with self._database.connect() as connection:
            conversations = connection.execute(
                "SELECT COUNT(*) FROM conversations WHERE user_id = ?", (user_id,)
            ).fetchone()[0]
            messages = connection.execute(
                "SELECT COUNT(*) FROM messages JOIN conversations ON conversations.id = messages.conversation_id "
                "WHERE conversations.user_id = ?", (user_id,)
            ).fetchone()[0]
            rows = connection.execute("SELECT record FROM workflows WHERE user_id = ?", (user_id,)).fetchall()
        tools = [tool for row in rows for tool in ChatResponse.model_validate_json(row["record"]).tools]
        return {
            "conversation_count": conversations,
            "message_count": messages,
            "workflow_count": len(rows),
            "tool_call_count": len(tools),
            "successful_tool_calls": sum(tool.status == "success" for tool in tools),
        }

    def _change(self, statement: str, values: tuple) -> None:
        with self._database.connect() as connection:
            if connection.execute(statement, values).rowcount == 0:
                raise HTTPException(404, NOT_FOUND)


def _summary(row: sqlite3.Row) -> ConversationSummary:
    return ConversationSummary(
        id=row["id"], title=row["title"], created_at=row["created_at"], updated_at=row["updated_at"],
        message_count=row["message_count"],
    )


def _message(row: sqlite3.Row) -> Message:
    return Message(
        id=row["id"], role=row["role"], content=row["content"], document=row["document"], created_at=row["created_at"],
        result=ChatResponse.model_validate_json(row["record"]) if row["record"] else None,
    )
