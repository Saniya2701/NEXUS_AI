import shutil
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import HTTPException

from app.config import Settings
from app.database import Database, utc_now
from app.models.accounts import Account, LoginRequest, PasswordChange, RecoverRequest, RegisterRequest, User
from app.security import (
    AttemptLimiter,
    hash_secret,
    new_recovery_code,
    new_session_token,
    normalize_recovery_code,
    password_problem,
    token_digest,
    verify_secret,
)
from app.services.document_service import DocumentService
from app.utils.logger import get_logger

logger = get_logger("auth")

SAMPLE_DOCUMENT = "sample_project_brief.md"
BAD_LOGIN = "Incorrect email or password."
BAD_RECOVERY = "Incorrect email or recovery code."


class AuthService:
    def __init__(self, database: Database, settings: Settings) -> None:
        self._database = database
        self._settings = settings
        self._limiter = AttemptLimiter()

    def documents_for(self, user_id: str) -> DocumentService:
        return DocumentService(self._workspace(user_id), self._settings.max_upload_mb)

    def register(self, request: RegisterRequest) -> tuple[User, str]:
        email = request.email.lower()
        _require_new_password(request.password, request.confirm_password, email)
        user_id = uuid.uuid4().hex
        code = new_recovery_code()
        now = utc_now()
        try:
            with self._database.connect() as connection:
                connection.execute(
                    "INSERT INTO users VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (user_id, request.full_name, email, hash_secret(request.password),
                     hash_secret(normalize_recovery_code(code)), now, now),
                )
        except sqlite3.IntegrityError as error:
            raise HTTPException(409, "An account with this email already exists.") from error
        self._prepare_workspace(user_id)
        logger.info("Account created for user %s", user_id)
        return User(id=user_id, full_name=request.full_name, email=email, created_at=now), code

    def login(self, request: LoginRequest, client: str) -> User:
        email = request.email.lower()
        key = f"login:{client}:{email}"
        self._claim_attempt(key)
        row = self._find_by_email(email)
        if not verify_secret(row["password_hash"] if row else None, request.password):
            raise HTTPException(401, BAD_LOGIN)
        self._limiter.reset(key)
        return _to_user(row)

    def recover(self, request: RecoverRequest, client: str) -> str:
        email = request.email.lower()
        key = f"recover:{client}:{email}"
        _require_new_password(request.new_password, request.confirm_password, email)
        self._claim_attempt(key)
        row = self._find_by_email(email)
        if not verify_secret(row["recovery_hash"] if row else None, normalize_recovery_code(request.recovery_code)):
            raise HTTPException(400, BAD_RECOVERY)
        self._limiter.reset(key)
        code = new_recovery_code()
        with self._database.connect() as connection:
            connection.execute(
                "UPDATE users SET password_hash = ?, recovery_hash = ?, updated_at = ? WHERE id = ?",
                (hash_secret(request.new_password), hash_secret(normalize_recovery_code(code)), utc_now(), row["id"]),
            )
            connection.execute("DELETE FROM sessions WHERE user_id = ?", (row["id"],))
        logger.info("Password reset with a recovery code for user %s", row["id"])
        return code

    def create_session(self, user_id: str, remember: bool) -> tuple[str, int | None]:
        lifetime = (
            timedelta(days=self._settings.remember_days) if remember else timedelta(hours=self._settings.session_hours)
        )
        token = new_session_token()
        now = datetime.now(timezone.utc)
        with self._database.connect() as connection:
            connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (_stamp(now),))
            connection.execute(
                "INSERT INTO sessions VALUES (?, ?, ?, ?)",
                (token_digest(token), user_id, _stamp(now), _stamp(now + lifetime)),
            )
        return token, int(lifetime.total_seconds()) if remember else None

    def user_for_token(self, token: str | None) -> User | None:
        if not token:
            return None
        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT users.* FROM sessions JOIN users ON users.id = sessions.user_id "
                "WHERE sessions.token_hash = ? AND sessions.expires_at > ?",
                (token_digest(token), _stamp(datetime.now(timezone.utc))),
            ).fetchone()
        return _to_user(row) if row else None

    def end_session(self, token: str | None) -> None:
        if token:
            with self._database.connect() as connection:
                connection.execute("DELETE FROM sessions WHERE token_hash = ?", (token_digest(token),))

    def account(self, user: User) -> Account:
        with self._database.connect() as connection:
            row = connection.execute("SELECT * FROM users WHERE id = ?", (user.id,)).fetchone()
            conversations = connection.execute(
                "SELECT COUNT(*) FROM conversations WHERE user_id = ?", (user.id,)
            ).fetchone()[0]
            messages = connection.execute(
                "SELECT COUNT(*) FROM messages JOIN conversations ON conversations.id = messages.conversation_id "
                "WHERE conversations.user_id = ?", (user.id,)
            ).fetchone()[0]
            sessions = connection.execute(
                "SELECT COUNT(*) FROM sessions WHERE user_id = ? AND expires_at > ?",
                (user.id, _stamp(datetime.now(timezone.utc))),
            ).fetchone()[0]
        return Account(
            **_to_user(row).model_dump(),
            updated_at=row["updated_at"],
            conversation_count=conversations,
            message_count=messages,
            document_count=len(self.documents_for(user.id).list_documents()),
            active_sessions=sessions,
        )

    def update_name(self, user: User, full_name: str) -> None:
        with self._database.connect() as connection:
            connection.execute(
                "UPDATE users SET full_name = ?, updated_at = ? WHERE id = ?", (full_name, utc_now(), user.id)
            )

    def change_password(self, user: User, request: PasswordChange) -> None:
        self.confirm_password(user, request.current_password)
        _require_new_password(request.new_password, request.confirm_password, user.email)
        if request.new_password == request.current_password:
            raise HTTPException(400, "The new password must be different from the current one.")
        with self._database.connect() as connection:
            connection.execute(
                "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
                (hash_secret(request.new_password), utc_now(), user.id),
            )
            connection.execute("DELETE FROM sessions WHERE user_id = ?", (user.id,))

    def replace_recovery_code(self, user: User, password: str) -> str:
        self.confirm_password(user, password)
        code = new_recovery_code()
        with self._database.connect() as connection:
            connection.execute(
                "UPDATE users SET recovery_hash = ?, updated_at = ? WHERE id = ?",
                (hash_secret(normalize_recovery_code(code)), utc_now(), user.id),
            )
        return code

    def delete_account(self, user: User, password: str) -> None:
        self.confirm_password(user, password)
        with self._database.connect() as connection:
            connection.execute("DELETE FROM users WHERE id = ?", (user.id,))
        try:
            shutil.rmtree(self._workspace(user.id))
        except FileNotFoundError:
            pass
        except OSError:
            logger.exception("Could not remove the documents of deleted user %s", user.id)
        logger.info("Account deleted for user %s", user.id)

    def confirm_password(self, user: User, password: str) -> None:
        key = f"confirm:{user.id}"
        self._claim_attempt(key)
        row = self._find_by_email(user.email)
        if not verify_secret(row["password_hash"] if row else None, password):
            raise HTTPException(400, "The password is incorrect.")
        self._limiter.reset(key)

    def _workspace(self, user_id: str) -> Path:
        return self._settings.data_directory / "users" / user_id

    def _prepare_workspace(self, user_id: str) -> None:
        directory = self.documents_for(user_id).directory
        sample = self._settings.data_directory / SAMPLE_DOCUMENT
        if sample.is_file():
            shutil.copyfile(sample, directory / SAMPLE_DOCUMENT)

    def _find_by_email(self, email: str) -> sqlite3.Row | None:
        with self._database.connect() as connection:
            return connection.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()

    def _claim_attempt(self, key: str) -> None:
        wait = self._limiter.acquire(key)
        if wait:
            raise HTTPException(429, f"Too many failed attempts. Try again in {wait} seconds.", {"Retry-After": str(wait)})


def _require_new_password(password: str, confirmation: str, email: str) -> None:
    problem = password_problem(password, email)
    if problem:
        raise HTTPException(400, problem)
    if password != confirmation:
        raise HTTPException(400, "The passwords do not match.")


def _stamp(moment: datetime) -> str:
    return moment.isoformat(timespec="microseconds")


def _to_user(row: sqlite3.Row) -> User:
    return User(id=row["id"], full_name=row["full_name"], email=row["email"], created_at=row["created_at"])
