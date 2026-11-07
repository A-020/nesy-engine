"""Phase 4: request and response bodies for the API.

These are separate from the database models (api/models.py), so a database
field such as password_hash can never be sent to the browser by mistake.
"""
import re
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# A simple, practical check. The real proof of an email is a confirmation
# message, which is out of scope for this project.
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# Ollama model names: "qwen3:4b", "llama3.2:3b", "hf.co/org/model:Q4_K_M".
_MODEL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]*$")


def _clean_email(v: str) -> str:
    v = v.strip().lower()
    if len(v) > 254 or not _EMAIL.match(v):
        raise ValueError("Enter a valid email address")
    return v


# ---------------------------------------------------------------- auth (Task 4.3)

def _clean_name(v: str) -> str:
    v = " ".join(v.split())
    if not v:
        raise ValueError("Display name cannot be empty")
    return v


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=1, max_length=80)

    _email = field_validator("email")(_clean_email)

    _name = field_validator("display_name")(_clean_name)

    @field_validator("password")
    @classmethod
    def _password(cls, v: str) -> str:
        if not (re.search(r"[A-Za-z]", v) and re.search(r"\d", v)):
            raise ValueError("Password must contain at least one letter and one number")
        return v


class ProfileUpdate(BaseModel):
    """Task 4.19c: the signed-in user changes their own display name (same rule as sign-up)."""
    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(min_length=1, max_length=80)

    _name = field_validator("display_name")(_clean_name)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return v.strip().lower()      # no format error at login: just "invalid email or password"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    display_name: str
    role: str
    created_at: datetime
    last_login_at: Optional[datetime] = None


# ---------------------------------------------------------------- conversations (Task 4.4)

class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Optional[str] = Field(default=None, max_length=120)

    @field_validator("title")
    @classmethod
    def _title(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        v = " ".join(v.split())
        return v or None                      # blank title -> "New chat"


class ConversationUpdate(BaseModel):
    """Rename and/or pin. At least one field must be sent."""
    model_config = ConfigDict(extra="forbid")

    title: Optional[str] = Field(default=None, max_length=120)
    pinned: Optional[bool] = None

    @field_validator("title")
    @classmethod
    def _title(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        v = " ".join(v.split())
        if not v:
            raise ValueError("Title cannot be empty")
        return v

    @model_validator(mode="after")
    def _not_empty(self):
        if self.title is None and self.pinned is None:
            raise ValueError("Send a title, pinned, or both")
        return self


class ConversationOut(BaseModel):
    """One row in the sidebar."""
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    pinned: bool
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    role: str
    content: str
    mode: Optional[str] = None
    status: Optional[str] = None
    run_id: Optional[str] = None
    created_at: datetime
    # Assistant answers: the compact answer view (api/answer_view.py). None for user
    # messages and failed answers. Filled by the routes, not read from the database.
    view: Optional[Dict[str, Any]] = None
    # Task 4.19a: the user's rating of this answer ("up" | "down"), filled by the routes.
    feedback: Optional[str] = None


class FeedbackIn(BaseModel):
    """Task 4.19a: rate one answer. null removes the rating."""
    model_config = ConfigDict(extra="forbid")

    rating: Optional[Literal["up", "down"]]


class FeedbackOut(BaseModel):
    rating: Optional[Literal["up", "down"]] = None


class ConversationDetail(ConversationOut):
    """One open chat: its messages and the follow-up context (Task 4.6)."""
    context_indicators: List[str] = []
    messages: List[MessageOut] = []


class ConversationPage(BaseModel):
    items: List[ConversationOut]
    total: int
    limit: int
    offset: int


# ---------------------------------------------------------------- messages (Task 4.5)

class SendMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1)
    # None = the router's default (ROUTER_MODE in .env). The system never switches by itself.
    mode: Optional[Literal["slm", "llm"]] = None
    # Task 4.16: which local model answers (a model pulled in Ollama). Only for mode "slm".
    # None = the server's default local model (SLM_MODEL).
    model: Optional[str] = Field(default=None, min_length=1, max_length=100)

    @field_validator("model")
    @classmethod
    def _model(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not _MODEL_NAME.match(v):
            raise ValueError("Use a model name as Ollama shows it, for example qwen3:4b")
        return v

    @field_validator("content")
    @classmethod
    def _content(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Message cannot be empty")
        return v
