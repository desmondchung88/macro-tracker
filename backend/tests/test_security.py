"""
Unit tests for the admin-key guard (app/security.py) that protects the
destructive endpoints (/ingest, /backfill, /rescore, DELETE /theme).

Tested against a dummy route so no real ingestion is triggered.
"""
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.security import require_admin_key


@pytest.fixture()
def guarded_client():
    app = FastAPI()

    @app.get("/protected", dependencies=[Depends(require_admin_key)])
    def protected():
        return {"ok": True}

    return TestClient(app)


class TestAdminKeyGuard:
    def test_open_when_key_not_configured(self, guarded_client, monkeypatch):
        """Local-dev mode: no ADMIN_API_KEY configured → endpoint stays open."""
        monkeypatch.delenv("ADMIN_API_KEY", raising=False)
        assert guarded_client.get("/protected").status_code == 200

    def test_403_when_header_missing(self, guarded_client, monkeypatch):
        monkeypatch.setenv("ADMIN_API_KEY", "s3cret")
        r = guarded_client.get("/protected")
        assert r.status_code == 403
        assert "X-Admin-Key" in r.json()["detail"]

    def test_403_when_header_wrong(self, guarded_client, monkeypatch):
        monkeypatch.setenv("ADMIN_API_KEY", "s3cret")
        r = guarded_client.get("/protected", headers={"X-Admin-Key": "wrong"})
        assert r.status_code == 403

    def test_200_when_header_matches(self, guarded_client, monkeypatch):
        monkeypatch.setenv("ADMIN_API_KEY", "s3cret")
        r = guarded_client.get("/protected", headers={"X-Admin-Key": "s3cret"})
        assert r.status_code == 200
        assert r.json() == {"ok": True}

    def test_empty_header_rejected_when_key_set(self, guarded_client, monkeypatch):
        monkeypatch.setenv("ADMIN_API_KEY", "s3cret")
        r = guarded_client.get("/protected", headers={"X-Admin-Key": ""})
        assert r.status_code == 403
