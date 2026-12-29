# VivaRoom

Practise an oral exam on your own material. Upload lecture notes, a thesis chapter or a project
report. VivaRoom works out the topics, asks questions on them, marks your answers against the
source pages, and brings weak topics back for revision.

Try it at <https://vivaroom.onrender.com>. The first visit can take a minute while the server wakes up.

Built with FastAPI, LangGraph, Gemini, Postgres and React.

- Three examiners: a patient supervisor, a formal external, and a sceptic who presses harder
- Questions get harder or easier with your marks, and half-right answers get a follow-up
- Every mark links to the page it was judged against
- Topics come back after 1, 3, 7, 14 or 30 days depending on how well you did
- "Look something up" answers from your notes, or says they don't cover it
- Dictation and read-aloud in Chrome and Edge

## Run it

You need [uv](https://docs.astral.sh/uv/) and Node 24.

    cp .env.example .env          # then add your GEMINI_API_KEY

    cd server
    uv venv --python 3.12
    uv pip install -r requirements-dev.txt
    .venv/bin/python -m app.doctor        # checks the database, key and models
    .venv/bin/uvicorn app.main:app --reload --port 8010

In a second terminal:

    cd web
    npm install
    npm run dev                   # http://localhost:5173

Without a key it runs in practice mode: keyword search and rule-based marking, good enough to click
through the app but not to learn from.

Tests: `cd server && .venv/bin/python -m pytest`

### With Docker

    docker build -t vivaroom .
    docker run --rm -p 8010:8000 --env-file .env -v vivaroom-data:/app/data vivaroom

Then open http://localhost:8010.

## How it works

The exam is a LangGraph graph (`server/app/viva.py`):

    choose_topic -> retrieve -> ask -> wait_for_answer -> mark -> probe / next topic / wrap_up

`wait_for_answer` interrupts the graph. Its state is saved to the database, so a viva can be picked
up again after closing the tab or restarting the server.

Looking something up is a second graph (`server/app/ask_notes.py`). It judges the search results
first, and rewrites the query up to twice if they don't answer the question.

Search (`server/app/search.py`) runs BM25 and embeddings side by side and merges the two rankings.
Vectors sit in the main database and are compared in memory. With a few hundred chunks per document
that is fast enough, and there is no vector database to run.

## Deploy (Render and Neon)

1. Push this folder to a GitHub repository.
2. Create a Postgres project on neon.com in the Singapore region. Copy the connection string with
   connection pooling switched off.
3. On render.com choose New > Blueprint and pick the repository. It reads `render.yaml`.
4. Fill in `GEMINI_API_KEY` and `DATABASE_URL` (the Neon string).

To host elsewhere, change `region` in `render.yaml` before the first deploy and use the same region
in Neon. Render's free plan sleeps after 15 minutes without traffic, so the next visit takes about a
minute. Its disk is wiped on restart, which is why the database lives elsewhere.

## Limits

- Scanned PDFs need OCR first; only real text is read.
- Run one server process. The locks that prevent double answers are in memory.
- Gemini's free tier has a daily request limit per model. A five-question viva takes 10 to 15
  requests. When the main model runs out, `GEMINI_FALLBACK_MODEL` takes over.
- Anyone with the link can create an account, and all accounts share one Gemini quota.
- On Gemini's free tier, Google may use what you send to improve its products.
