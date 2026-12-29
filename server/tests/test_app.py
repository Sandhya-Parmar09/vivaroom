import io
import uuid
from datetime import timedelta

import httpx
import numpy as np
import pytest
from fpdf import FPDF
from google import genai

from app import ask_notes, llm, main, viva
from app.db import Chunk, SessionLocal, Topic, now
from app.ingest import OVERLAP_WORDS, read_pages, split_page
from app.search import Index
from tests.conftest import NOTES


def start(client, document, **options):
    reply = client.post(f"/api/documents/{document['id']}/vivas", json=options)
    assert reply.status_code == 201, reply.text
    return reply.json()


def reply_to(client, view, text):
    marked = client.post(f"/api/vivas/{view['id']}/answer", json={"turn": len(view["turns"]), "answer": text})
    if marked.status_code != 200:
        return marked
    assert marked.json()["preparing"] and len(marked.json()["turns"]) == len(view["turns"]) + 1
    return client.post(f"/api/vivas/{view['id']}/continue")


def test_splitting_keeps_every_word_and_overlaps():
    text = " ".join(f"w{i}." if i % 11 == 0 else f"w{i}" for i in range(1000))
    pieces = split_page(text)
    seen = {w for p in pieces for w in p.split()}
    assert seen == set(text.split())
    assert pieces[1].split()[:OVERLAP_WORDS] == pieces[0].split()[-OVERLAP_WORDS:]


def test_pdf_pages_are_kept_apart():
    pdf = FPDF()
    pdf.set_font("Helvetica", size=12)
    for word in ("alpha", "beta"):
        pdf.add_page()
        pdf.multi_cell(0, 8, " ".join([word] * 40))
    pages = read_pages("x.pdf", bytes(pdf.output()))
    assert "alpha" in pages[0] and "beta" in pages[1] and "beta" not in pages[0]


def test_search_uses_keywords_and_meaning(monkeypatch):
    def chunk(page, text, vector):
        return Chunk(page=page, text=text, vector=np.array(vector, dtype=np.float32).tobytes())

    index = Index([
        chunk(1, "the scheduler picks a process", [1, 0]),
        chunk(2, "semaphores guard the critical section", [0, 1]),
        chunk(3, "unrelated text on networks", [-1, 0]),
    ])
    assert index.search("semaphore")[0]["page"] == 2
    monkeypatch.setattr(llm, "online", lambda: True)
    monkeypatch.setattr(llm, "embed", lambda texts, query=False: np.array([[1, 0]], dtype=np.float32))
    assert index.search("choosing what runs next")[0]["page"] == 1


def test_bad_uploads_are_explained(client):
    def send(name, data):
        return client.post("/api/documents", files={"file": (name, io.BytesIO(data))})

    assert send("x.exe", b"hi").status_code == 415
    assert send("big.txt", b"a" * (11 * 1024 * 1024)).status_code == 413
    for name, data in (("short.txt", b"too short"), ("broken.pdf", b"not a pdf")):
        made = send(name, data).json()
        shown = client.get(f"/api/documents/{made['id']}").json()
        assert shown["status"] == "failed" and shown["error"]


def test_full_viva_updates_topics(client, document):
    view = start(client, document, questions=2, examiner="supervisor")
    assert view["question"] and view["total"] == 2
    while not view["finished"]:
        view = reply_to(client, view, NOTES).json()
    assert view["report"]["score"] >= 7
    topics = client.get(f"/api/documents/{document['id']}").json()["topics"]
    assert sum(t["box"] == 1 for t in topics) == 2
    again = client.post(f"/api/vivas/{view['id']}/continue").json()
    assert again["report"] == view["report"]
    assert client.get("/api/vivas").json()[0]["score"] == view["report"]["score"]


def test_skipping_scores_zero_and_ends(client, document):
    view = start(client, document, questions=1)
    view = reply_to(client, view, "").json()
    assert view["finished"] and view["report"]["score"] == 0
    assert view["report"]["turns"][0]["sources"]


def test_same_question_cannot_be_answered_twice(client, document):
    view = start(client, document, questions=3)
    assert reply_to(client, view, "").status_code == 200
    assert reply_to(client, view, "").status_code == 409


def test_due_topics_come_first(client, document):
    last = document["topics"][-1]
    with SessionLocal() as db:
        topic = db.get(Topic, last["id"])
        topic.due, topic.last_mark = now() - timedelta(days=1), 9
        db.commit()
    assert start(client, document, questions=1)["topic"] == last["name"]


def test_half_right_answers_get_a_follow_up():
    def state(mark, probes, examiner="external", missed=("x",)):
        turn = {"mark": mark, "missed": list(missed), "probe": probes > 0}
        return {"turns": [turn], "probes": probes, "examiner": examiner, "topics": [{}], "total": 3}

    assert viva.after_mark(state(5, 0)) == "probe"
    assert viva.after_mark(state(5, 1)) == "choose_topic"
    assert viva.after_mark(state(5, 1, "sceptic")) == "probe"
    assert viva.after_mark(state(1, 0)) == "choose_topic"
    assert viva.after_mark(state(9, 0)) == "choose_topic"


def test_viva_survives_a_gemini_failure(client, document, monkeypatch):
    view = start(client, document, questions=1)
    replies = [llm.ModelUnavailable("down"), viva.Marking(mark=99, comment="Good.", missed=[]),
               viva.Advice(summary="Fine.", revise=[])]

    def fake(*args, **kwargs):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(llm, "online", lambda: True)
    monkeypatch.setattr(llm, "ask_model", fake)
    assert reply_to(client, view, "my answer").status_code == 503
    assert client.get(f"/api/vivas/{view['id']}").json()["preparing"]
    done = client.post(f"/api/vivas/{view['id']}/continue").json()
    assert done["finished"]
    assert done["report"]["turns"][0]["answer"] == "my answer"
    assert done["report"]["score"] == 10  # clamped


def test_notes_question_is_rewritten_then_given_up(monkeypatch):
    queries = []
    monkeypatch.setattr(ask_notes, "search",
                        lambda d, q, limit: queries.append(q) or [{"page": 1, "text": "x"}])
    monkeypatch.setattr(llm, "online", lambda: True)
    monkeypatch.setattr(llm, "ask_model",
                        lambda *a, **k: ask_notes.Verdict(useful=[], better_query=f"try {len(queries)}"))
    result = ask_notes.ask_notes(1, "first")
    assert queries == ["first", "try 1", "try 2"]
    assert result["sources"] == []


def test_other_people_cannot_see_your_work(client, document):
    view = start(client, document, questions=1)
    client.cookies.clear()
    assert client.get("/api/documents").status_code == 401
    client.post("/api/register", json={"name": "x" + uuid.uuid4().hex[:8], "password": "long enough"})
    assert client.get(f"/api/documents/{document['id']}").status_code == 404
    assert client.get(f"/api/vivas/{view['id']}").status_code == 404
    assert reply_to(client, view, "hi").status_code == 404


def test_login_and_signup_code(client, monkeypatch):
    name = client.get("/api/me").json()["name"]
    client.post("/api/logout")
    assert client.get("/api/me").status_code == 401
    assert client.post("/api/login", json={"name": name, "password": "wrong password"}).status_code == 401
    assert client.post("/api/login", json={"name": name, "password": "long enough"}).status_code == 200
    monkeypatch.setattr(main.settings, "signup_code", "secret")
    assert client.post("/api/register", json={"name": "newname", "password": "long enough"}).status_code == 403


def test_deleting_a_document_removes_its_vivas(client, document):
    view = start(client, document, questions=1)
    assert client.delete(f"/api/documents/{document['id']}").status_code == 200
    assert client.get(f"/api/vivas/{view['id']}").status_code == 404


def test_busy_model_falls_back_but_bad_key_does_not(monkeypatch):
    tried = []

    def server(request):
        model = request.url.path.split("/")[-1].split(":")[0]
        tried.append(model)
        if model == "main":
            return httpx.Response(code, json={"error": {"code": code, "message": "no", "status": "X"}})
        text = '{"summary": "ok", "revise": []}'
        return httpx.Response(200, json={"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}}]})

    fake = genai.Client(api_key="x", http_options={
        "httpx_client": httpx.Client(transport=httpx.MockTransport(server)),
        "retry_options": {"attempts": 4, "initial_delay": 0.01},
    })
    monkeypatch.setattr(llm, "_client", fake)
    monkeypatch.setattr(llm, "_busy_until", 0.0)
    monkeypatch.setattr(llm.settings, "gemini_model", "main")
    monkeypatch.setattr(llm.settings, "gemini_fallback_model", "spare")

    code = 503
    assert llm.ask_model("s", "p", viva.Advice).summary == "ok"
    assert tried == ["main", "spare"]
    llm.ask_model("s", "p", viva.Advice)
    assert tried == ["main", "spare", "spare"]  # remembers that main is busy

    tried.clear()
    monkeypatch.setattr(llm, "_busy_until", 0.0)
    code = 403
    with pytest.raises(llm.ModelUnavailable):
        llm.ask_model("s", "p", viva.Advice)
    assert tried == ["main"]
