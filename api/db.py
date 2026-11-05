"""Task 4.2: database connection and sessions.

One `Database` object is created at startup (api/main.py) and stored in
app.state.db. Each request gets its own session through `get_db`:

    @router.get("/conversations")
    def list_conversations(db: Session = Depends(get_db)): ...

The session is committed by the route code and always closed afterwards.

SQLite is used for development. The same code works with PostgreSQL by
changing DATABASE_URL in .env, for example:
    DATABASE_URL=postgresql+psycopg://user:pass@localhost/nesy
"""
from pathlib import Path
from typing import Iterator

from fastapi import Request
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from api.models import Base


class Database:
    def __init__(self, url: str):
        self.url = url
        connect_args = {}
        if url.startswith("sqlite"):
            # FastAPI runs normal `def` routes in worker threads, so one SQLite
            # connection may be used by another thread than the one that opened it.
            connect_args["check_same_thread"] = False
            self._ensure_sqlite_folder(url)

        self.engine: Engine = create_engine(url, connect_args=connect_args, future=True)
        if url.startswith("sqlite"):
            event.listen(self.engine, "connect", _sqlite_pragmas)

        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False,
                                         expire_on_commit=False, future=True)

    @staticmethod
    def _ensure_sqlite_folder(url: str) -> None:
        """sqlite:///./data/nesy_app.db needs the data/ folder to exist."""
        path = url.split("///", 1)[-1]
        if path and path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)

    def create_tables(self) -> None:
        """Creates any missing tables. Existing tables and data are kept.
        (A migration tool such as Alembic can replace this later, Task 4.20.)"""
        Base.metadata.create_all(self.engine)

    def session(self) -> Session:
        return self.SessionLocal()

    def dispose(self) -> None:
        self.engine.dispose()


def _sqlite_pragmas(dbapi_conn, _record) -> None:
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA foreign_keys=ON")     # SQLite ignores foreign keys unless asked
    cur.execute("PRAGMA journal_mode=WAL")    # readers do not block the writer
    cur.close()


def get_db(request: Request) -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed."""
    session = request.app.state.db.session()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
