"""
Shared fixtures for the MacroSight backend test suite.

Key design decisions:
- DATABASE_URL is forced to sqlite BEFORE any app import, so importing
  app.database never tries to load the psycopg2 Postgres driver.
- Each test gets a fresh in-memory SQLite DB (StaticPool keeps the same
  connection alive across the session/TestClient thread boundary).
- The Groq HTTP call is faked at the httpx.AsyncClient seam, so tests are
  hermetic: no network, no API key, deterministic responses. The fake also
  records every outbound payload so tests can assert on the prompt contract
  (model, temperature, message count).
"""
import os
import sys

# Must happen before `app.*` imports — database.py reads this at import time.
os.environ.setdefault("DATABASE_URL", "sqlite://")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.models import Article, Theme
from app.routers import chat as chat_module


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(db_session):
    """A minimal FastAPI app mounting ONLY the chat router (unit scope)."""
    app = FastAPI()
    app.include_router(chat_module.router, prefix="/api")

    def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture()
def fake_groq(monkeypatch):
    """
    Replaces httpx.AsyncClient inside the chat module with a recorder/stub.

    Usage in tests:
        fake_groq.set_answer("...")            # 200 with this content
        fake_groq.response = httpx.Response(500, text="boom")
        fake_groq.exc = httpx.TimeoutException("t")   # raise instead
        fake_groq.calls                        # list of captured payloads
    """
    state = SimpleNamespace(calls=[], response=None, exc=None)

    def set_answer(text: str):
        state.response = httpx.Response(
            200, json={"choices": [{"message": {"content": text}}]}
        )

    state.set_answer = set_answer
    state.set_answer(
        "Based on [Reuters, 01 Jul 2026], CPI rose 0.3% month-on-month. "
        "This summary is based solely on the provided articles."
    )

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, url, headers=None, json=None, timeout=None):
            state.calls.append(
                {"url": url, "headers": headers, "json": json, "timeout": timeout}
            )
            if state.exc:
                raise state.exc
            return state.response

    monkeypatch.setattr(chat_module.httpx, "AsyncClient", _FakeAsyncClient)
    monkeypatch.setenv("GROQ_API_KEY", "test-key-not-real")
    return state


@pytest.fixture()
def make_article(db_session):
    """Factory: insert an Article row with sensible defaults."""
    counter = {"i": 0}

    def _make(
        theme="US Inflation",
        tier=8,
        sentiment=0.0,
        title=None,
        source="[NEWS] Reuters",
        minutes_ago=None,
        published_at=None,
        content="US consumer prices rose in June as energy costs climbed.",
        url=None,
    ):
        counter["i"] += 1
        i = counter["i"]
        art = Article(
            title=title or f"Inflation headline number {i} on CPI data",
            content=content,
            source=source,
            url=url or f"https://reuters.com/article/{i}",
            published_at=published_at
            or datetime.now(timezone.utc) - timedelta(minutes=minutes_ago or i),
            theme=theme,
            sentiment=sentiment,
            source_tier=tier,
        )
        db_session.add(art)
        db_session.commit()
        return art

    return _make


@pytest.fixture()
def make_theme(db_session):
    def _make(name="US Inflation", status="hot", trend_score=2.1):
        t = Theme(name=name, status=status, trend_score=trend_score, article_count=0)
        db_session.add(t)
        db_session.commit()
        return t

    return _make
