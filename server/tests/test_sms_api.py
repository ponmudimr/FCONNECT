"""Unit tests for FastAPI endpoints: auth, deduplication, validation, body limits, notifications."""

from __future__ import annotations

import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from fconnect_server.app import create_app
from fconnect_server.auth import DeviceAuthenticator
from fconnect_server.db import SmsDatabase
from fconnect_server.notifier import DesktopNotifier


def _make_client(tmp_path: Path, *, max_body_bytes: int = 32 * 1024):
    calls: list[list[str]] = []

    def fake_runner(cmd, **kwargs):
        assert kwargs.get("shell") is False
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    db = SmsDatabase(tmp_path / "sms.db")
    auth = DeviceAuthenticator({"me": "tok-me-111", "dad": "tok-dad-222"})
    notifier = DesktopNotifier(enabled=True, runner=fake_runner)
    app = create_app(
        authenticator=auth,
        database=db,
        notifier=notifier,
        max_body_bytes=max_body_bytes,
    )
    return TestClient(app), db, calls


def test_health_requires_valid_token(tmp_path: Path) -> None:
    client, _, _ = _make_client(tmp_path)

    assert client.get("/health").status_code == 401
    assert client.get("/health", headers={"Authorization": "Bearer nope"}).status_code == 401

    resp = client.get("/health", headers={"Authorization": "Bearer tok-me-111"})
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}


def test_sms_store_dedupe_and_notify_once(tmp_path: Path) -> None:
    client, db, calls = _make_client(tmp_path)
    payload = {
        "id": "sms-42",
        "sender": "+15550001111",
        "ts": "2026-11-26T10:00:00Z",
        "body": "Hello from phone",
    }

    r1 = client.post("/sms", json=payload, headers={"Authorization": "Bearer tok-me-111"})
    assert r1.status_code == 200
    assert r1.json() == {"ok": True, "duplicate": False}
    assert len(calls) == 1
    assert calls[0] == [
        "notify-send",
        "--app-name=FCONNECT",
        "--",
        "[me] +15550001111",
        "Hello from phone",
    ]

    # Duplicate from the same device must be ignored and NOT re-notify.
    r2 = client.post("/sms", json=payload, headers={"Authorization": "Bearer tok-me-111"})
    assert r2.status_code == 200
    assert r2.json() == {"ok": True, "duplicate": True}
    assert len(calls) == 1

    # Same message ID from a different device IS stored separately.
    r3 = client.post("/sms", json=payload, headers={"Authorization": "Bearer tok-dad-222"})
    assert r3.status_code == 200
    assert r3.json() == {"ok": True, "duplicate": False}
    assert len(calls) == 2
    assert calls[1][3] == "[dad] +15550001111"

    assert len(db.list_messages(limit=10)) == 2


def test_wrong_token_stores_nothing(tmp_path: Path) -> None:
    client, db, calls = _make_client(tmp_path)
    payload = {
        "id": "sms-unauth",
        "sender": "Alice",
        "ts": "2026-11-26T10:00:00Z",
        "body": "Secret",
    }
    resp = client.post("/sms", json=payload, headers={"Authorization": "Bearer bad"})
    assert resp.status_code == 401
    assert db.list_messages(limit=10) == []
    assert calls == []


def test_validation_and_body_size_limit(tmp_path: Path) -> None:
    client, db, _ = _make_client(tmp_path, max_body_bytes=1024)
    headers = {"Authorization": "Bearer tok-me-111"}

    # Missing required field
    r_missing = client.post("/sms", json={"id": "1", "sender": "A", "ts": "2026"}, headers=headers)
    assert r_missing.status_code == 422

    # Blank sender
    r_blank = client.post(
        "/sms",
        json={"id": "1", "sender": "   ", "ts": "2026-11-26T10:00:00Z", "body": "hi"},
        headers=headers,
    )
    assert r_blank.status_code == 422

    # Extra unexpected field rejected
    r_extra = client.post(
        "/sms",
        json={
            "id": "1",
            "sender": "Bob",
            "ts": "2026-11-26T10:00:00Z",
            "body": "hi",
            "extra": "nope",
        },
        headers=headers,
    )
    assert r_extra.status_code == 422

    # Oversized body rejected with 413 before storage
    r_big = client.post(
        "/sms",
        json={
            "id": "2",
            "sender": "Bob",
            "ts": "2026-11-26T10:00:00Z",
            "body": "x" * 2048,
        },
        headers=headers,
    )
    assert r_big.status_code == 413
    assert db.list_messages(limit=10) == []


def test_notify_send_flag_injection_is_safe(tmp_path: Path) -> None:
    client, _, calls = _make_client(tmp_path)
    payload = {
        "id": "sms-flag",
        "sender": "--urgency=critical",
        "ts": "2026-11-26T10:00:00Z",
        "body": "$(rm -rf /); --icon=bad",
    }
    resp = client.post("/sms", json=payload, headers={"Authorization": "Bearer tok-me-111"})
    assert resp.status_code == 200
    assert calls[0][2] == "--"
    assert calls[0][3] == "[me] --urgency=critical"
    assert calls[0][4] == "$(rm -rf /); --icon=bad"
