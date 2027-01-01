"""Tests migrate a real database: a temporary SQLite file, or TEST_DATABASE_URL (PostgreSQL in CI)."""

import os
import tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp())
os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_tmp / 'test.db'}"
os.environ["TASK_MODE"] = "eager"
os.environ["LOGIN_ATTEMPTS_PER_MINUTE"] = "1000"
os.environ["DATA_DIR"] = str(_tmp)
os.environ.setdefault("REDIS_URL", "")

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import ingestion, stream  # noqa: E402
from app.core.cache import memory, redis_client  # noqa: E402
from app.core.db import Base, SessionLocal, engine  # noqa: E402
from app.core.security import create_session_token, hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402

BACKEND = Path(__file__).parent.parent
_PASSWORD_HASH = hash_password("correct-horse-battery")


@pytest.fixture(scope="session", autouse=True)
def _schema():
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    command.upgrade(config, "head")
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def _clean(_schema):
    yield
    with engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())
    memory.clear()
    if client := redis_client():
        client.flushdb()


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def make_user(db):
    def make(email="user@example.com", role=None, **extra) -> tuple[User, dict]:
        user = User(email=email, name=email.split("@")[0], password_hash=_PASSWORD_HASH, **extra)
        if role:
            user.role = role
        db.add(user)
        db.commit()
        return user, {"Authorization": f"Bearer {create_session_token(user)}"}

    return make


@pytest.fixture(autouse=True)
def _drain_the_queue(monkeypatch):
    """With REDIS_URL set, data takes the real route through the stream, and is processed at once."""
    if (client := redis_client()) is None:
        return
    queue = ingestion.submit

    def submit_and_process(*args):
        queue(*args)
        stream.Processor(client, "tests").step(block_ms=1)

    monkeypatch.setattr(ingestion, "submit", submit_and_process)
