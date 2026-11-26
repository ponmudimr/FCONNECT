"""Unit tests for Tailscale bind validation, retry detection, DB permissions, and CLI."""

from __future__ import annotations

import stat
import subprocess
from pathlib import Path

import pytest

from fconnect_server.config import ConfigError, detect_tailscale_ip, validate_bind_host
from fconnect_server.db import SmsDatabase
import query_sms


def test_validate_bind_host_allows_only_tailscale() -> None:
    assert validate_bind_host("100.64.0.1") == "100.64.0.1"
    assert validate_bind_host("100.127.255.254") == "100.127.255.254"

    for bad in ["0.0.0.0", "::", "", "localhost", "192.168.1.10", "8.8.8.8", "127.0.0.1"]:
        with pytest.raises(ConfigError):
            validate_bind_host(bad)


def test_detect_tailscale_ip_retries_until_ready() -> None:
    attempts = {"count": 0}

    def fake_runner(cmd, **kwargs):
        attempts["count"] += 1
        if attempts["count"] < 3:
            return subprocess.CompletedProcess(cmd, 1, "", "tailscaled not ready")
        return subprocess.CompletedProcess(cmd, 0, "100.101.102.103\n", "")

    ip = detect_tailscale_ip(
        timeout_seconds=10.0,
        retry_interval=0.0,
        runner=fake_runner,
        sleep_fn=lambda _: None,
    )
    assert ip == "100.101.102.103"
    assert attempts["count"] == 3


def test_db_permissions_are_0600_and_cli_filters(tmp_path: Path, capsys) -> None:
    db_path = tmp_path / "sms.db"
    db = SmsDatabase(db_path)

    mode = stat.S_IMODE(db_path.stat().st_mode)
    assert mode == 0o600

    db.insert_sms(device="me", msg_id="1", sender="Bank", ts="2026-11-26T09:00:00Z", body="OTP 1234")
    db.insert_sms(device="dad", msg_id="2", sender="Mom", ts="2026-11-26T10:00:00Z", body="Call me")

    rc = query_sms.main(["--db", str(db_path), "--device", "me", "--limit", "5"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Bank" in out
    assert "Mom" not in out
