"""Task 4.2: database tables.

    users ──< conversations ──< messages >── runs
      └──────────────────────────────────────┘

users          one row per account (Task 4.3 adds login)
conversations  one chat in the sidebar; owned by one user
messages       one bubble in a chat: the user's text or the assistant's answer
gemini_access  Task 4.20: users an admin approved for Gemini (admins always may use it)
revoked_tokens Task 4.20: session token IDs ended by logout, until they expire
feedback       Task 4.19a: the user's thumbs up or down on one answer, keyed by its run,
               so it is kept for evaluation when the chat is deleted
runs           the full NeSyService response for one assistant answer:
               parsed input, engine result (audit trail), explanation,
               route, timings and versions. This is the evaluation record.

Why runs are separate from messages:
    The message keeps only what the chat needs to show. The run keeps the
    complete, unchanged system output, so evaluation (Gantt row 14) can be
    done from the database alone. A user deleting a chat removes its
    messages, but the run is kept without its text link (user_id becomes
    NULL only if the account itself is deleted).

All IDs are random UUID strings, so a URL such as /c/<id> cannot be guessed.
All times are stored in UTC.
"""
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import (JSON, Boolean, DateTime, ForeignKey, Index, Integer, String, Text,
                        TypeDecorator)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def new_id() -> str:
    return uuid.uuid4().hex


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """Always returns timezone-aware UTC datetimes.
    SQLite drops the time zone when it stores a datetime, so it is added back on read."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is None:
            raise ValueError("Store timezone-aware datetimes only (use utcnow()).")
        return value.astimezone(timezone.utc) if value is not None else None

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value


class Base(DeclarativeBase):
    pass


# ---------------------------------------------------------------- users

class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)   # stored lower-case
    display_name: Mapped[str] = mapped_column(String(80))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(10), default="user")              # "user" | "admin"
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)

    conversations: Mapped[List["Conversation"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True)


# ---------------------------------------------------------------- conversations

class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(120), default="New chat")
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    # Task 4.6: canonical KB indicators gathered from earlier messages in this
    # chat. A follow-up such as "also there is no MFA" is reasoned over these
    # plus the new ones. Shown to the user, so the combined facts are visible.
    context_indicators: Mapped[List[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    user: Mapped[User] = relationship(back_populates="conversations")
    messages: Mapped[List["Message"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", passive_deletes=True,
        order_by="Message.created_at")

    __table_args__ = (
        Index("ix_conversations_user_updated", "user_id", "updated_at"),   # sidebar order
    )


# ---------------------------------------------------------------- messages

class Message(Base):
    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(10))                    # "user" | "assistant"
    content: Mapped[str] = mapped_column(Text)                       # text shown in the bubble
    mode: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)      # "slm" | "llm"
    status: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)   # AskResponse.status
    run_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("runs.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    conversation: Mapped[Conversation] = relationship(back_populates="messages")
    run: Mapped[Optional["Run"]] = relationship()

    __table_args__ = (
        Index("ix_messages_conversation_created", "conversation_id", "created_at"),
    )


# ---------------------------------------------------------------- runs

class Run(Base):
    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    request_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)  # X-Request-ID

    # Copied out of the response so runs can be filtered without reading the JSON.
    query: Mapped[str] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(20))
    intent: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    result_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    total_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    response: Mapped[dict] = mapped_column(JSON)        # the full AskResponse, unchanged
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)

    # Task 4.19a: the user's rating of this answer, if any (a separate table, so the run
    # row and its stored response stay unchanged).
    feedback: Mapped[Optional["Feedback"]] = relationship(
        lazy="selectin", passive_deletes=True, uselist=False)


# ---------------------------------------------------------------- feedback (Task 4.19a)

class Feedback(Base):
    """One rating per answer. A new table, so create_all() adds it to an existing database
    without a migration. Deleting the chat keeps it, like the run."""
    __tablename__ = "feedback"

    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    rating: Mapped[str] = mapped_column(String(4))                   # "up" | "down"
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


# ---------------------------------------------------------------- revoked tokens (Task 4.20)

class RevokedToken(Base):
    """A session token ended by logout. Kept until the token would have expired anyway, then
    removed (at the next logout). A new table, so create_all() adds it without a migration."""
    __tablename__ = "revoked_tokens"

    jti: Mapped[str] = mapped_column(String(32), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    revoked_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


# ---------------------------------------------------------------- Gemini access (Task 4.20)

class GeminiAccess(Base):
    """A user an administrator approved for Gemini. Admins always have access; everyone can use
    the local model. The Gemini quota (20 requests a day) is shared, so one user could use it up
    for everyone (security review, Task 4.20). A new table, so create_all() adds it."""
    __tablename__ = "gemini_access"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    granted_by: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    granted_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


def may_use_gemini(db, user: "User") -> bool:
    """Admins, and users an admin approved (Task 4.20)."""
    return user.role == "admin" or db.get(GeminiAccess, user.id) is not None
