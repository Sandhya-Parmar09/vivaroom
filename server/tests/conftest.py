import os
import tempfile

os.environ["DATA_DIR"] = tempfile.mkdtemp()
os.environ["GEMINI_API_KEY"] = ""
os.environ["SIGNUP_CODE"] = ""
os.environ["SECURE_COOKIES"] = "false"
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "")

import uuid  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

NOTES = """
A deadlock happens when processes wait on each other forever. Coffman described four conditions for a
deadlock: mutual exclusion, hold and wait, no preemption, and circular wait. Breaking any one of the
conditions prevents deadlock entirely.

Paging divides memory into fixed frames. A translation lookaside buffer caches recent page table
entries, so most memory accesses avoid a second lookup. Thrashing occurs when paging dominates and
useful work stops because the working set no longer fits in memory.

Round robin scheduling gives every process a fixed quantum. A short quantum improves response time but
increases context switching overhead. Priority scheduling can starve processes, and ageing fixes
starvation by raising priority over time.
"""


@pytest.fixture(scope="session")
def server():
    with TestClient(app) as client:
        yield client


@pytest.fixture
def client(server):
    server.cookies.clear()
    name = "user-" + uuid.uuid4().hex[:8]
    assert server.post("/api/register", json={"name": name, "password": "long enough"}).status_code == 200
    return server


@pytest.fixture
def document(client):
    made = client.post("/api/documents", files={"file": ("os-notes.txt", NOTES.encode())}).json()
    return client.get(f"/api/documents/{made['id']}").json()
