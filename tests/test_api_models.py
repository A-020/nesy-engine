"""Task 4.2 tests: tables, relationships, cascades, JSON fields and UTC times.

Each test gets a fresh SQLite file in a temporary folder.
"""
from datetime import datetime, timezone

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError

from api.db import Database
from api.models import Conversation, Message, Run, User


@pytest.fixture
def db(tmp_path):
    database = Database(f"sqlite:///{tmp_path / 'sub' / 'test.db'}")   # sub/ must be created
    database.create_tables()
    yield database
    database.dispose()


def make_user(session, email="qayyum@example.com"):
    user = User(email=email, display_name="Qayyum", password_hash="x")
    session.add(user)
    session.commit()
    return user


def make_chat(session, user):
    chat = Conversation(user_id=user.id, title="Login page check")
    session.add(chat)
    session.commit()
    return chat


def test_all_tables_are_created(db):
    tables = set(inspect(db.engine).get_table_names())
    assert {"users", "conversations", "messages", "runs"} <= tables


def test_create_tables_twice_keeps_data(db):
    with db.session() as s:
        make_user(s)
    db.create_tables()
    with db.session() as s:
        assert s.scalar(select(User.email)) == "qayyum@example.com"


def test_defaults(db):
    with db.session() as s:
        user = make_user(s)
        chat = make_chat(s, user)
        assert len(user.id) == 32 and user.role == "user" and user.is_active
        assert chat.pinned is False and chat.context_indicators == []


def test_email_is_unique(db):
    with db.session() as s:
        make_user(s)
        with pytest.raises(IntegrityError):
            make_user(s)


def test_times_are_utc_after_reload(db):
    with db.session() as s:
        user_id = make_user(s).id
    with db.session() as s:
        created = s.get(User, user_id).created_at
    assert created.tzinfo is not None and created.utcoffset().total_seconds() == 0


def test_naive_datetime_is_rejected(db):
    with db.session() as s:
        user = User(email="a@b.c", display_name="A", password_hash="x",
                    created_at=datetime(2026, 11, 5))
        s.add(user)
        with pytest.raises(Exception, match="timezone-aware"):
            s.commit()


def test_messages_come_back_in_order(db):
    with db.session() as s:
        chat = make_chat(s, make_user(s))
        for i, role in enumerate(["user", "assistant", "user"]):
            s.add(Message(conversation_id=chat.id, role=role, content=f"m{i}",
                          created_at=datetime(2026, 11, 5, 10, i, tzinfo=timezone.utc)))
        s.commit()
        chat_id = chat.id
    with db.session() as s:
        assert [m.content for m in s.get(Conversation, chat_id).messages] == ["m0", "m1", "m2"]


def test_context_indicators_round_trip(db):
    with db.session() as s:
        chat = make_chat(s, make_user(s))
        chat.context_indicators = ["no rate limiting", "verbose error"]
        s.commit()
        chat_id = chat.id
    with db.session() as s:
        assert s.get(Conversation, chat_id).context_indicators == ["no rate limiting", "verbose error"]


def test_run_keeps_full_response_json(db):
    response = {"status": "ok", "engine": {"kind": "forward", "result": {"rule_path": ["A03-R4"]}}}
    with db.session() as s:
        user = make_user(s)
        run = Run(user_id=user.id, query="q", mode="slm", status="ok", intent="assess",
                  result_hash="abc", total_ms=1200, response=response)
        s.add(run)
        s.commit()
        run_id = run.id
    with db.session() as s:
        assert s.get(Run, run_id).response == response


def test_deleting_a_chat_deletes_messages_but_keeps_runs(db):
    with db.session() as s:
        user = make_user(s)
        chat = make_chat(s, user)
        run = Run(user_id=user.id, query="q", mode="slm", status="ok", response={})
        s.add(run)
        s.flush()
        s.add_all([Message(conversation_id=chat.id, role="user", content="q"),
                   Message(conversation_id=chat.id, role="assistant", content="a", run_id=run.id)])
        s.commit()
        s.delete(chat)
        s.commit()
        assert s.scalars(select(Message)).all() == []
        assert len(s.scalars(select(Run)).all()) == 1       # evaluation record is kept


def test_deleting_a_user_deletes_chats_and_unlinks_runs(db):
    with db.session() as s:
        user = make_user(s)
        make_chat(s, user)
        s.add(Run(user_id=user.id, query="q", mode="slm", status="ok", response={}))
        s.commit()
        s.delete(user)
        s.commit()
        assert s.scalars(select(Conversation)).all() == []
        assert s.scalar(select(Run.user_id)) is None


def test_foreign_keys_are_enforced(db):
    """SQLite ignores foreign keys unless PRAGMA foreign_keys=ON is set."""
    with db.session() as s:
        s.add(Conversation(user_id="no-such-user"))
        with pytest.raises(IntegrityError):
            s.commit()
