import asyncio
import hashlib
from datetime import datetime

import asyncpg
import pytest
from fastapi.testclient import TestClient

from app import auth
from app.main import app

client = TestClient(app)

KEY = "sk_test_merchant_a__validkey12345"


def whoami(key: str):
    return client.get("/v1/whoami", headers={"Authorization": f"Bearer {key}"})


@pytest.fixture
def stored_keys(monkeypatch):
    """Keys in the database, by hash. Tests add to it."""
    rows = {hashlib.sha256(KEY.encode()).hexdigest(): {"merchant_id": "merchant_a", "revoked_at": None}}

    async def find(key_hash, merchant_id):
        return rows.get(key_hash)

    monkeypatch.setattr(auth, "_find_api_key", find)
    return rows


def test_stored_key_is_accepted(stored_keys):
    response = whoami(KEY)
    assert response.status_code == 200
    assert response.json() == {"merchant": "merchant_a", "mode": "test"}


def test_made_up_key_is_refused(stored_keys):
    response = whoami("sk_live_merchant_a__totallymadeup1")
    assert response.status_code == 401
    assert response.json()["error"]["message"] == "Invalid API Key"


def test_revoked_key_is_refused(stored_keys):
    for row in stored_keys.values():
        row["revoked_at"] = datetime(2026, 1, 1)
    response = whoami(KEY)
    assert response.status_code == 401
    assert response.json()["error"]["message"] == "API Key has been revoked"


def test_key_naming_another_merchant_is_refused(stored_keys):
    for row in stored_keys.values():
        row["merchant_id"] = "merchant_b"
    assert whoami(KEY).status_code == 401


@pytest.mark.parametrize(
    "error", [ConnectionRefusedError(), asyncio.TimeoutError(), asyncpg.PostgresError("down")]
)
def test_key_is_refused_when_the_database_is_down(monkeypatch, error):
    async def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(auth.asyncpg, "connect", fail)
    assert whoami(KEY).status_code == 503


def test_auth_middleware_bad_key():
    response = whoami("sk__mockmerchanta")
    assert response.status_code == 401
    body = response.json()
    assert body["error"]["code"] == "401"
    assert body["error"]["message"] == "Malformed API Key"


def test_auth_middleware_no_key():
    response = client.get("/v1/whoami")
    assert response.status_code == 401
    body = response.json()
    assert body["error"]["code"] == "401"
    assert body["error"]["message"] == "Not authenticated"
