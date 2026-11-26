"""Unit tests for device token authentication."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fconnect_server.auth import DeviceAuthError, DeviceAuthenticator


def test_authenticate_valid_and_multi_device(tmp_path: Path) -> None:
    devices_file = tmp_path / "devices.json"
    devices_file.write_text(
        json.dumps({"me": "token-alpha-123", "dad": "token-beta-456"}),
        encoding="utf-8",
    )
    auth = DeviceAuthenticator.from_file(devices_file)

    assert auth.authenticate_header("Bearer token-alpha-123") == "me"
    assert auth.authenticate_header("bearer token-beta-456") == "dad"
    assert auth.authenticate_header("Bearer wrong-token") is None
    assert auth.authenticate_header("Basic token-alpha-123") is None
    assert auth.authenticate_header("Bearer ") is None
    assert auth.authenticate_header(None) is None


def test_from_file_rejects_missing_or_invalid(tmp_path: Path) -> None:
    with pytest.raises(DeviceAuthError):
        DeviceAuthenticator.from_file(tmp_path / "missing.json")

    bad_file = tmp_path / "bad.json"
    bad_file.write_text("[]", encoding="utf-8")
    with pytest.raises(DeviceAuthError):
        DeviceAuthenticator.from_file(bad_file)

    empty_token = tmp_path / "empty.json"
    empty_token.write_text(json.dumps({"me": "   "}), encoding="utf-8")
    with pytest.raises(DeviceAuthError):
        DeviceAuthenticator.from_file(empty_token)
