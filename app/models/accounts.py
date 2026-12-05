from pydantic import BaseModel, EmailStr, Field, field_validator


def _clean_name(value: str) -> str:
    name = " ".join(value.split())
    if len(name) < 2:
        raise ValueError("Enter your full name.")
    return name


class RegisterRequest(BaseModel):
    full_name: str = Field(max_length=80)
    email: EmailStr
    password: str = Field(max_length=128)
    confirm_password: str = Field(max_length=128)
    remember: bool = False

    _name = field_validator("full_name")(_clean_name)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    remember: bool = False


class RecoverRequest(BaseModel):
    email: EmailStr
    recovery_code: str = Field(min_length=1, max_length=64)
    new_password: str = Field(max_length=128)
    confirm_password: str = Field(max_length=128)


class ProfileUpdate(BaseModel):
    full_name: str = Field(max_length=80)

    _name = field_validator("full_name")(_clean_name)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(max_length=128)
    confirm_password: str = Field(max_length=128)


class PasswordConfirmation(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class User(BaseModel):
    id: str
    full_name: str
    email: str
    created_at: str


class AccountCreated(BaseModel):
    user: User
    recovery_code: str


class RecoveryCode(BaseModel):
    recovery_code: str


class Account(User):
    updated_at: str
    conversation_count: int
    message_count: int
    document_count: int
    active_sessions: int
