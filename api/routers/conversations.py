"""Task 4.4: chat history.

    GET    /api/conversations              sidebar list (search, paging)
    POST   /api/conversations              start a new chat              201
    GET    /api/conversations/{id}         open a chat with its messages
    PATCH  /api/conversations/{id}         rename and/or pin
    DELETE /api/conversations/{id}         delete a chat and its messages 204
    DELETE /api/conversations/{id}/context clear the follow-up context   (Task 4.6)

Every route needs a signed-in user, and every query is filtered by that
user's ID. Another user's chat returns 404, not 403, so the API does not
even confirm that the chat exists.

Sending a message to a chat is Task 4.5 (it runs the reasoning pipeline).
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.attributes import flag_modified

from api.answer_view import build_view
from api.db import get_db
from api.deps import get_current_user
from api.models import Conversation, Message, User, utcnow
from api.schemas import (ConversationCreate, ConversationDetail, ConversationOut,
                         ConversationPage, ConversationUpdate)

router = APIRouter(prefix="/conversations", tags=["conversations"])

DEFAULT_TITLE = "New chat"


def _like(text: str) -> str:
    """Search text for LIKE, with % and _ treated as normal characters."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def get_owned_conversation(conversation_id: str, user: User, db: Session,
                           with_messages: bool = False) -> Conversation:
    """The chat if it belongs to this user, else 404. Also used by Task 4.5."""
    stmt = select(Conversation).where(Conversation.id == conversation_id,
                                      Conversation.user_id == user.id)
    if with_messages:
        stmt = stmt.options(selectinload(Conversation.messages).selectinload(Message.run))
    chat = db.scalar(stmt)
    if chat is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chat not found")
    return chat


@router.get("", response_model=ConversationPage)
def list_conversations(
    q: Optional[str] = Query(default=None, max_length=100,
                             description="Search chat titles and message text"),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationPage:
    where = [Conversation.user_id == user.id]
    if q and q.strip():
        pattern = _like(q.strip())
        in_messages = exists().where(Message.conversation_id == Conversation.id,
                                     Message.content.ilike(pattern, escape="\\"))
        where.append(or_(Conversation.title.ilike(pattern, escape="\\"), in_messages))

    total = db.scalar(select(func.count()).select_from(Conversation).where(*where)) or 0
    rows = db.scalars(
        select(Conversation).where(*where)
        # Pinned chats first, then the most recently active.
        .order_by(Conversation.pinned.desc(), Conversation.updated_at.desc(), Conversation.id)
        .limit(limit).offset(offset)
    ).all()
    return ConversationPage(items=[ConversationOut.model_validate(c) for c in rows],
                            total=total, limit=limit, offset=offset)


@router.post("", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
def create_conversation(body: Optional[ConversationCreate] = None,
                        user: User = Depends(get_current_user),
                        db: Session = Depends(get_db)) -> Conversation:
    chat = Conversation(user_id=user.id, title=(body.title if body else None) or DEFAULT_TITLE)
    db.add(chat)
    db.commit()
    return chat


def with_views(chat: Conversation) -> ConversationDetail:
    """The chat with each assistant answer's view, rebuilt from its stored run."""
    detail = ConversationDetail.model_validate(chat)
    runs = {m.id: m.run for m in chat.messages}
    for msg in detail.messages:
        run = runs.get(msg.id)
        if msg.role == "assistant" and run is not None:
            msg.view = build_view(run.response, run.id)
            msg.feedback = run.feedback.rating if run.feedback is not None else None
    return detail


@router.get("/{conversation_id}", response_model=ConversationDetail)
def get_conversation(conversation_id: str, user: User = Depends(get_current_user),
                     db: Session = Depends(get_db)) -> ConversationDetail:
    return with_views(get_owned_conversation(conversation_id, user, db, with_messages=True))


@router.patch("/{conversation_id}", response_model=ConversationOut)
def update_conversation(conversation_id: str, body: ConversationUpdate,
                        user: User = Depends(get_current_user),
                        db: Session = Depends(get_db)) -> Conversation:
    chat = get_owned_conversation(conversation_id, user, db)
    if body.pinned is not None:
        chat.pinned = body.pinned
    if body.title is not None:
        chat.title = body.title
        chat.updated_at = utcnow()            # a rename counts as activity
    else:
        # Pinning alone keeps updated_at, so the chat keeps its place in time.
        # Marking the column as written (with its own value) stops onupdate.
        flag_modified(chat, "updated_at")
    db.commit()
    return chat


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(conversation_id: str, user: User = Depends(get_current_user),
                        db: Session = Depends(get_db)) -> Response:
    chat = get_owned_conversation(conversation_id, user, db)
    db.delete(chat)                           # messages go too; runs are kept (Task 4.2)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/{conversation_id}/context", response_model=ConversationDetail)
def clear_context(conversation_id: str, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)) -> ConversationDetail:
    """Task 4.6: forget the indicators from earlier messages. The messages stay."""
    chat = get_owned_conversation(conversation_id, user, db, with_messages=True)
    chat.context_indicators = []
    flag_modified(chat, "updated_at")             # not counted as activity
    db.commit()
    return with_views(chat)
