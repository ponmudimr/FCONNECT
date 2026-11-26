"""Device token store and constant-time Bearer authentication."""

from __future__ import annotations

import hmac
import json
from pathlib import Path


class DeviceAuthError(ValueError):
    """Raised when devices.json cannot be parsed or is invalid."""


class DeviceAuthenticator:
    """Authenticates Bearer tokens against a devices.json mapping."""

    def __init__(self, devices: dict[str, str]) -> None:
        cleaned: dict[str, str] = {}
        for name, token in devices.items():
            if not isinstance(name, str) or not name.strip():
                raise DeviceAuthError("Device names must be non-empty strings.")
            if not isinstance(token, str) or not token.strip():
                raise DeviceAuthError(f"Token for device '{name}' must be a non-empty string.")
            cleaned[name.strip()] = token.strip()
        self._devices = cleaned

    @classmethod
    def from_file(cls, path: Path) -> "DeviceAuthenticator":
        if not path.is_file():
            raise DeviceAuthError(
                f"Devices file not found at {path}. Run ./setup.sh to generate devices.json."
            )
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise DeviceAuthError(f"Invalid JSON in {path}: {exc}") from exc

        if not isinstance(raw, dict) or not raw:
            raise DeviceAuthError(f"{path} must be a non-empty JSON object mapping device -> token.")
        return cls(raw)

    def authenticate_token(self, token: str | None) -> str | None:
        """Return matching device name using constant-time comparison across all entries."""
        if not token:
            return None
        candidate = token.encode("utf-8")
        matched_device: str | None = None
        for device_name, expected_token in self._devices.items():
            if hmac.compare_digest(candidate, expected_token.encode("utf-8")):
                matched_device = device_name
        return matched_device

    def authenticate_header(self, authorization: str | None) -> str | None:
        """Parse an `Authorization: Bearer <token>` header and return the device name or None."""
        if not authorization:
            return None
        parts = authorization.strip().split(" ", 1)
        if len(parts) != 2 or parts[0].lower() != "bearer":
            return None
        token = parts[1].strip()
        if not token:
            return None
        return self.authenticate_token(token)
