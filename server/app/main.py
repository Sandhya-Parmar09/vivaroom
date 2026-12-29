import re
import sqlite3
import threading
import uuid
from collections import defaultdict
from contextlib import asynccontextmanager, contextmanager
from datetime import timedelta

from fastapi import BackgroundTasks, Cookie, Depends, FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import auth, llm, viva
from .ask_notes import ask_notes
from .auth import current_user, get_db
from .db import Base, Document, SessionLocal, Topic, User, Viva, engine, now
from .ingest import ingest
from .search import index_for
from .settings import ROOT, settings

REVIEW_DAYS = [1, 3, 7, 14, 30]  # indexed by Topic.box


@contextmanager
def open_checkpointer():
    if settings.postgres:
        with ConnectionPool(
            settings.database_url, min_size=0, max_size=4, check=ConnectionPool.check_connection,
            kwargs={"autocommit": True, "prepare_threshold": None, "row_factory": dict_row},
        ) as pool:
            saver = PostgresSaver(pool)
            saver.setup()
            yield saver
    else:
        connection = sqlite3.connect(settings.data_dir / "checkpoints.db", check_same_thread=False)
        saver = SqliteSaver(connection)
        saver.setup()
        yield saver
        connection.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        # Uploads are processed in this process, so a restart loses them.
        db.execute(
            update(Document).where(Document.status == "reading")
            .values(status="failed", error="The server restarted while reading this. Upload it again.")
        )
        db.commit()
    with open_checkpointer() as saver:
        app.state.graph = viva.build(saver)
        yield


app = FastAPI(title="VivaRoom", lifespan=lifespan)

# One lock per viva, so a double click cannot answer two questions.
# This assumes a single server process, which is how the Dockerfile runs it.
_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)


@app.exception_handler(llm.ModelUnavailable)
def model_unavailable(_: Request, error: llm.ModelUnavailable):
    return JSONResponse({"detail": str(error)}, status_code=503)


@app.get("/api/health")
def health():
    return {"ok": True, "practice_mode": not llm.online()}


# Accounts


class Credentials(BaseModel):
    name: str = Field(min_length=3, max_length=40)
    password: str = Field(min_length=8, max_length=200)
    code: str = ""


@app.post("/api/register")
def register(body: Credentials, response: Response, db: Session = Depends(get_db)):
    if settings.signup_code and body.code != settings.signup_code:
        raise HTTPException(403, "That sign-up code is not right.")
    name = body.name.strip().lower()
    if not re.fullmatch(r"[a-z0-9._-]{3,40}", name):
        raise HTTPException(422, "Use letters, numbers, dots, dashes or underscores for the name.")
    user = User(name=name, password=auth.hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        raise HTTPException(409, "That name is taken.") from None
    auth.start_login(db, user, response)
    return {"name": user.name}


@app.post("/api/login")
def login(body: Credentials, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.name == body.name.strip().lower()))
    if not user or not auth.check_password(body.password, user.password):
        raise HTTPException(401, "Wrong name or password.")
    auth.start_login(db, user, response)
    return {"name": user.name}


@app.post("/api/logout")
def logout(
    response: Response, db: Session = Depends(get_db),
    token: str | None = Cookie(default=None, alias=auth.COOKIE),
):
    auth.end_login(db, token, response)
    return {"ok": True}


@app.get("/api/me")
def me(user: User = Depends(current_user)):
    return {"name": user.name, "practice_mode": not llm.online()}


# Documents


def own_document(document_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Document:
    document = db.get(Document, document_id)
    if not document or document.user_id != user.id:
        raise HTTPException(404, "No such document.")
    return document


def ready_document(document: Document = Depends(own_document)) -> Document:
    if document.status != "ready":
        raise HTTPException(409, "This document is not ready yet.")
    return document


def is_due(topic: Topic) -> bool:
    return topic.due is not None and topic.due <= now()


def summary(document: Document) -> dict:
    return {
        "id": document.id, "title": document.title, "status": document.status,
        "error": document.error, "pages": document.pages, "topic_count": len(document.topics),
        "due_count": sum(is_due(t) for t in document.topics),
    }


def viva_row(record: Viva) -> dict:
    return {
        "id": record.id, "created": record.created.isoformat() + "Z", "examiner": record.examiner,
        "score": record.score, "finished": record.finished is not None,
    }


@app.get("/api/documents")
def list_documents(user: User = Depends(current_user), db: Session = Depends(get_db)):
    found = db.scalars(select(Document).where(Document.user_id == user.id).order_by(Document.id.desc()))
    return [summary(d) for d in found]


@app.post("/api/documents", status_code=201)
def upload(
    file: UploadFile, tasks: BackgroundTasks,
    user: User = Depends(current_user), db: Session = Depends(get_db),
):
    filename = file.filename or ""
    if not filename.lower().endswith((".pdf", ".txt", ".md")):
        raise HTTPException(415, "Upload a PDF, .txt or .md file.")
    limit = settings.max_upload_mb * 1024 * 1024
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"The limit is {settings.max_upload_mb} MB.")
    count = db.scalar(select(func.count()).select_from(Document).where(Document.user_id == user.id))
    if count >= settings.max_documents:
        raise HTTPException(409, "Your shelf is full. Delete something first.")
    document = Document(user_id=user.id, title=filename.rsplit(".", 1)[0][:200] or "Untitled")
    db.add(document)
    db.commit()
    tasks.add_task(ingest, document.id, filename, data)
    return summary(document)


@app.get("/api/documents/{document_id}")
def show_document(document: Document = Depends(own_document), db: Session = Depends(get_db)):
    vivas = db.scalars(select(Viva).where(Viva.document_id == document.id).order_by(Viva.created.desc()))
    return {
        **summary(document),
        "topics": [
            {"id": t.id, "name": t.name, "box": t.box, "last_mark": t.last_mark, "due": is_due(t)}
            for t in document.topics
        ],
        "vivas": [viva_row(v) for v in vivas],
    }


@app.delete("/api/documents/{document_id}")
def delete_document(request: Request, document: Document = Depends(own_document), db: Session = Depends(get_db)):
    for viva_id in db.scalars(select(Viva.id).where(Viva.document_id == document.id)).all():
        request.app.state.graph.checkpointer.delete_thread(viva_id)
    db.delete(document)
    db.commit()
    index_for.cache_clear()
    return {"ok": True}


class NotesQuestion(BaseModel):
    question: str = Field(min_length=3, max_length=500)


@app.post("/api/documents/{document_id}/ask")
def ask(body: NotesQuestion, document: Document = Depends(ready_document)):
    return ask_notes(document.id, body.question)


# Vivas


class NewViva(BaseModel):
    examiner: str = "external"
    questions: int = Field(default=5, ge=1, le=12)
    topic_ids: list[int] = []


class AnswerBody(BaseModel):
    turn: int  # how many answers the student had given when they saw the question
    answer: str = Field(max_length=5000)


def config_for(viva_id: str) -> dict:
    return {"configurable": {"thread_id": viva_id}}


def own_viva(viva_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Viva:
    found = db.get(Viva, viva_id)
    if not found or found.user_id != user.id:
        raise HTTPException(404, "No such viva.")
    return found


def viva_view(graph, record: Viva, db: Session) -> dict:
    view = {"id": record.id, "document_id": record.document_id, "examiner": record.examiner,
            "document": db.get(Document, record.document_id).title}
    if record.report:
        return {**view, "finished": True, "report": record.report}
    snapshot = graph.get_state(config_for(record.id))
    state = snapshot.values
    waiting = snapshot.next == ("wait_for_answer",)
    return {
        **view, "finished": False, "turns": state.get("turns", []), "total": state.get("total"),
        # The last answer is saved but the next step is not done; the client calls /continue.
        "preparing": not waiting,
        "ending": snapshot.next == ("wrap_up",),
        "question": state["question"] if waiting else None,
        "topic": state["topic"]["name"] if waiting else None,
        "probe": waiting and state["probes"] > 0,
    }


def save_result(record: Viva, report: dict, db: Session) -> None:
    record.report, record.score, record.finished = report, report["score"], now()
    for result in report["topics"]:
        topic = db.get(Topic, result["id"])
        if topic is None:
            continue
        if result["mark"] >= 7:
            topic.box = min(topic.box + 1, len(REVIEW_DAYS) - 1)
        elif result["mark"] < 5:
            topic.box = 0
        topic.last_mark = result["mark"]
        topic.due = now() + timedelta(days=REVIEW_DAYS[topic.box])
    db.commit()


@app.post("/api/documents/{document_id}/vivas", status_code=201)
def start_viva(
    body: NewViva, request: Request,
    document: Document = Depends(ready_document), db: Session = Depends(get_db),
):
    if body.examiner not in viva.EXAMINERS:
        raise HTTPException(422, "Unknown examiner.")
    topics = [t for t in document.topics if not body.topic_ids or t.id in body.topic_ids]
    if not topics:
        raise HTTPException(422, "Pick at least one topic.")
    # Due topics first, then ones never asked, then the weakest.
    topics.sort(key=lambda t: (not is_due(t), t.last_mark is not None, t.last_mark or 0))
    record = Viva(id=uuid.uuid4().hex, user_id=document.user_id, document_id=document.id, examiner=body.examiner)
    graph = request.app.state.graph
    try:
        graph.invoke(
            {
                "document_id": document.id, "examiner": body.examiner,
                "total": min(body.questions, len(topics)), "level": 1, "turns": [],
                "topics": [{"id": t.id, "name": t.name, "query": t.query} for t in topics],
            },
            config_for(record.id),
        )
    except llm.ModelUnavailable:
        graph.checkpointer.delete_thread(record.id)
        raise
    db.add(record)
    db.commit()
    return viva_view(graph, record, db)


@app.get("/api/vivas")
def list_vivas(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(
        select(Viva, Document.title).join(Document, Viva.document_id == Document.id)
        .where(Viva.user_id == user.id).order_by(Viva.created.desc())
    )
    return [{**viva_row(v), "document": title} for v, title in rows]


@app.get("/api/vivas/{viva_id}")
def show_viva(request: Request, record: Viva = Depends(own_viva), db: Session = Depends(get_db)):
    return viva_view(request.app.state.graph, record, db)


@app.post("/api/vivas/{viva_id}/answer")
def answer(body: AnswerBody, request: Request, record: Viva = Depends(own_viva), db: Session = Depends(get_db)):
    """Mark an answer and stop there, so the student can read it while /continue runs."""
    graph, config = request.app.state.graph, config_for(record.id)
    with _locks[record.id]:
        snapshot = graph.get_state(config)
        if snapshot.next != ("wait_for_answer",) or body.turn != len(snapshot.values["turns"]):
            raise HTTPException(409, "That question was already answered. Reload the page.")
        graph.invoke(Command(resume=body.answer), config, interrupt_after=["mark"])
    return viva_view(graph, record, db)


@app.post("/api/vivas/{viva_id}/continue")
def carry_on(request: Request, record: Viva = Depends(own_viva), db: Session = Depends(get_db)):
    """Run to the next question or the report. Safe to repeat, also after a failure."""
    graph, config = request.app.state.graph, config_for(record.id)
    with _locks[record.id]:
        db.refresh(record)
        snapshot = graph.get_state(config)
        if not record.report and snapshot.next != ("wait_for_answer",):
            state = graph.invoke(None, config) if snapshot.next else snapshot.values
            if state.get("report"):
                save_result(record, state["report"], db)
    return viva_view(graph, record, db)


# In production the built frontend is served from here; in development Vite does it.
if (ROOT / "web" / "dist").is_dir():
    app.mount("/", StaticFiles(directory=ROOT / "web" / "dist", html=True), name="web")
