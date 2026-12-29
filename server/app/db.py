import sqlite3
from datetime import datetime, timezone

from sqlalchemy import JSON, ForeignKey, LargeBinary, String, Text, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from .settings import settings


def now() -> datetime:
    # Stored as naive UTC so SQLite and Postgres hand back the same thing.
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _engine():
    if settings.postgres:
        url = "postgresql+psycopg://" + settings.database_url.split("://", 1)[1]
        # Neon suspends idle databases, so check a connection before using it.
        return create_engine(url, pool_pre_ping=True, pool_size=5,
                             connect_args={"prepare_threshold": None})
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return create_engine(f"sqlite:///{settings.data_dir / 'vivaroom.db'}")


engine = _engine()
SessionLocal = sessionmaker(engine, expire_on_commit=False)


@event.listens_for(engine, "connect")
def _sqlite_foreign_keys(connection, _):
    if isinstance(connection, sqlite3.Connection):
        connection.execute("PRAGMA foreign_keys=ON")


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(40), unique=True)
    password: Mapped[str] = mapped_column(String(200))


class Login(Base):
    __tablename__ = "logins"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires: Mapped[datetime]


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="reading")  # reading | ready | failed
    error: Mapped[str] = mapped_column(Text, default="")
    pages: Mapped[int] = mapped_column(default=0)
    created: Mapped[datetime] = mapped_column(default=now)
    topics: Mapped[list["Topic"]] = relationship(
        order_by="Topic.id", cascade="all, delete-orphan", passive_deletes=True
    )


class Chunk(Base):
    __tablename__ = "chunks"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    page: Mapped[int]
    text: Mapped[str] = mapped_column(Text)
    vector: Mapped[bytes | None] = mapped_column(LargeBinary)


class Topic(Base):
    """A topic found in a document, plus how well the student knows it.

    box is a Leitner box from 0 to 4: a good answer moves the topic up and it
    comes back later, a poor one sends it down to be asked again tomorrow.
    """

    __tablename__ = "topics"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    query: Mapped[str] = mapped_column(String(300))
    box: Mapped[int] = mapped_column(default=0)
    due: Mapped[datetime | None]
    last_mark: Mapped[float | None]


class Viva(Base):
    __tablename__ = "vivas"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    examiner: Mapped[str] = mapped_column(String(20))
    created: Mapped[datetime] = mapped_column(default=now)
    finished: Mapped[datetime | None]
    score: Mapped[float | None]
    report: Mapped[dict | None] = mapped_column(JSON)
