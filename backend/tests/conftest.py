"""Test configuration: isolated SQLite database and deterministic agents."""
from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ["DATABASE_URL"] = f"sqlite:///{(ROOT / 'data' / 'test_research.db').as_posix()}"
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough-for-tests-only"
os.environ["_ORIGINAL_GROQ_API_KEY"] = os.environ.get("GROQ_API_KEY", "")
os.environ["GROQ_API_KEY"] = ""
os.environ["REQUIRE_HUMAN_APPROVAL"] = "false"
os.environ["MAX_REVISION_CYCLES"] = "3"
os.environ["DISABLE_RATE_LIMIT"] = "true"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, SessionLocal, engine, init_db  # noqa: E402
from app.config import Settings  # noqa: E402
from app.llm import LLMClient  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ResearchProject, UploadedDataset, User  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _database():
    Base.metadata.drop_all(bind=engine)
    init_db()
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def auth_headers(client):
    suffix = uuid.uuid4().hex[:10]
    response = client.post(
        "/api/auth/register",
        json={"username": f"user{suffix}", "email": f"user{suffix}@example.org", "password": "strongpassword1"},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture()
def project(db):
    user = User(
        username=f"agent{uuid.uuid4().hex[:8]}",
        email=f"agent{uuid.uuid4().hex[:8]}@example.org",
        password_hash="not-used-in-agent-tests",
    )
    db.add(user)
    db.commit()
    research = ResearchProject(
        user_id=user.id,
        research_title="Test research",
        research_question="Does study time predict exam scores among secondary students?",
        research_domain="Social Science",
        status="draft",
    )
    db.add(research)
    db.commit()
    db.refresh(research)
    return research


@pytest.fixture()
def llm():
    """Deterministic client: no saved keys and no server key."""
    return LLMClient(Settings(groq_api_key=None), overrides=[])


def csv_path(tmp_path: Path, rows: int = 80, seed: int = 11) -> Path:
    import random

    rng = random.Random(seed)
    path = tmp_path / "dataset.csv"
    with path.open("w", encoding="utf-8") as handle:
        handle.write("record_id,study_hours,sleep_hours,prior_score,exam_score,cohort\n")
        for index in range(rows):
            study = round(rng.uniform(1, 10), 2)
            sleep = round(rng.uniform(4, 9), 2)
            prior = round(rng.uniform(40, 90), 2)
            score = round(20 + 4.1 * study + 1.4 * sleep + 0.3 * prior + rng.gauss(0, 4), 2)
            cohort = "A" if index % 2 else "B"
            handle.write(f"{index + 1},{study},{sleep},{prior},{score},{cohort}\n")
    return path


@pytest.fixture()
def dataset(db, project, tmp_path):
    path = csv_path(tmp_path)
    row = UploadedDataset(
        research_id=project.id,
        original_filename="dataset.csv",
        stored_filename=str(path),
        file_format="csv",
        file_size=path.stat().st_size,
        checksum="test-checksum",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def base_state(project, question: str | None = None) -> dict:
    from app.workflow.state import initial_state

    state = initial_state(
        research_id=project.id,
        research_title=project.research_title,
        research_question=question or project.research_question,
        research_domain=project.research_domain,
        instructions=None,
    )
    return dict(state)
