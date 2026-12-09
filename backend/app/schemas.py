from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from .constants import DEPARTMENTS


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat() + "Z" if dt else None  # stored as naive UTC


class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return " ".join(v.split())

    @field_validator("password")
    @classmethod
    def _password(cls, v: str) -> str:
        if not (any(c.isalpha() for c in v) and any(c.isdigit() for c in v)):
            raise ValueError("Password must contain both letters and digits")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    email: str
    role: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: int | None = None

    @field_validator("message")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Message cannot be empty")
        return v


class SourceOut(BaseModel):
    ref: int
    document_id: int
    document: str
    page: int | None = None
    snippet: str
    score: float


class ChatOut(BaseModel):
    conversation_id: int
    message_id: int
    answer: str
    answer_type: str
    department: str | None
    department_confidence: float | None
    confidence: float | None
    sources: list[SourceOut]
    escalation_suggested: bool
    department_contact: dict | None = None


class FeedbackIn(BaseModel):
    message_id: int
    rating: Literal[1, -1]
    comment: str | None = Field(default=None, max_length=1000)


class EscalateIn(BaseModel):
    department: str
    subject: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10, max_length=4000)
    conversation_id: int | None = None

    @field_validator("department")
    @classmethod
    def _dept(cls, v: str) -> str:
        if v not in DEPARTMENTS:
            raise ValueError(f"department must be one of {DEPARTMENTS}")
        return v


class StatusUpdate(BaseModel):
    status: str
    admin_note: str | None = Field(default=None, max_length=2000)
