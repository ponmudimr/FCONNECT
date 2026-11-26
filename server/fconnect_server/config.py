"""Configuration loading and strict Tailscale bind-address validation."""

from __future__ import annotations

import ipaddress
import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

TAILSCALE_IPV4_NETWORK = ipaddress.ip_network("100.64.0.0/10")
FORBIDDEN_BIND_HOSTS = {"", "0.0.0.0", "::", "*", "localhost"}


class ConfigError(ValueError):
    """Raised when server configuration is unsafe or invalid."""


def load_dotenv_file(env_path: Path) -> None:
    """Load KEY=VALUE pairs from an optional .env file without overriding existing env vars."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


def is_tailscale_ipv4(host: str) -> bool:
    """Return True if host is an IPv4 address inside Tailscale's CGNAT range (100.64.0.0/10)."""
    try:
        addr = ipaddress.ip_address(host.strip())
    except ValueError:
        return False
    return isinstance(addr, ipaddress.IPv4Address) and addr in TAILSCALE_IPV4_NETWORK


def validate_bind_host(host: str, *, allow_loopback: bool = False) -> str:
    """Validate that the bind address is a concrete Tailscale IPv4 (never 0.0.0.0 or public)."""
    cleaned = host.strip()
    if cleaned.lower() in FORBIDDEN_BIND_HOSTS:
        raise ConfigError(
            f"Refusing to bind to unsafe host '{cleaned}'. "
            "Server must bind strictly to the laptop's Tailscale IPv4 address (100.64.0.0/10)."
        )
    try:
        addr = ipaddress.ip_address(cleaned)
    except ValueError as exc:
        raise ConfigError(
            f"Invalid bind IP address '{cleaned}'. Must be a valid Tailscale IPv4 address."
        ) from exc

    if addr.is_unspecified:
        raise ConfigError(f"Refusing to bind to unspecified address '{cleaned}'.")

    if isinstance(addr, ipaddress.IPv4Address) and addr in TAILSCALE_IPV4_NETWORK:
        return str(addr)

    if allow_loopback and addr.is_loopback:
        return str(addr)

    raise ConfigError(
        f"Refusing to bind to non-Tailscale address '{cleaned}'. "
        "Expected an IPv4 address inside 100.64.0.0/10."
    )


def detect_tailscale_ip(
    *,
    timeout_seconds: float = 0.0,
    retry_interval: float = 2.0,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> str:
    """Query `tailscale ip -4`, optionally retrying until Tailscale is up."""
    deadline = time.monotonic() + max(0.0, timeout_seconds)
    last_error = "tailscale ip -4 returned no IPv4 address"

    while True:
        try:
            proc = runner(
                ["tailscale", "ip", "-4"],
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )
            if proc.returncode == 0:
                for line in proc.stdout.splitlines():
                    candidate = line.strip()
                    if is_tailscale_ipv4(candidate):
                        return candidate
                last_error = f"tailscale ip -4 output did not contain a 100.64.0.0/10 IP: {proc.stdout!r}"
            else:
                stderr = (proc.stderr or "").strip()
                last_error = f"tailscale ip -4 exited with {proc.returncode}: {stderr}"
        except FileNotFoundError as exc:
            raise ConfigError(
                "`tailscale` CLI not found in PATH. Install Tailscale or set FCONNECT_BIND_HOST."
            ) from exc
        except subprocess.TimeoutExpired:
            last_error = "tailscale ip -4 timed out"

        if time.monotonic() >= deadline:
            raise ConfigError(
                f"Could not determine Tailscale IPv4 address: {last_error}. "
                "Ensure tailscaled is running and logged in (`tailscale status`)."
            )
        sleep_fn(retry_interval)


@dataclass(frozen=True)
class ServerConfig:
    bind_host: str
    port: int
    db_path: Path
    devices_path: Path
    max_body_bytes: int = 32 * 1024
    notify_enabled: bool = True
    tailscale_wait_seconds: float = 60.0


def load_config(
    *,
    base_dir: Path | None = None,
    resolve_bind_host: bool = True,
) -> ServerConfig:
    """Load FCONNECT server configuration from environment (and optional .env)."""
    root = base_dir or Path(__file__).resolve().parent.parent
    load_dotenv_file(root / ".env")

    port_raw = os.environ.get("FCONNECT_PORT", "8000").strip()
    try:
        port = int(port_raw)
    except ValueError as exc:
        raise ConfigError(f"Invalid FCONNECT_PORT: {port_raw!r}") from exc
    if not (1 <= port <= 65535):
        raise ConfigError(f"FCONNECT_PORT out of range (1-65535): {port}")

    max_body_raw = os.environ.get("FCONNECT_MAX_BODY_BYTES", str(32 * 1024)).strip()
    try:
        max_body_bytes = int(max_body_raw)
    except ValueError as exc:
        raise ConfigError(f"Invalid FCONNECT_MAX_BODY_BYTES: {max_body_raw!r}") from exc
    if max_body_bytes < 512 or max_body_bytes > 1024 * 1024:
        raise ConfigError("FCONNECT_MAX_BODY_BYTES must be between 512 and 1048576")

    wait_raw = os.environ.get("FCONNECT_TAILSCALE_WAIT_SECONDS", "60").strip()
    try:
        tailscale_wait_seconds = float(wait_raw)
    except ValueError as exc:
        raise ConfigError(f"Invalid FCONNECT_TAILSCALE_WAIT_SECONDS: {wait_raw!r}") from exc

    db_path = Path(os.environ.get("FCONNECT_DB_PATH", str(root / "sms.db"))).expanduser()
    devices_path = Path(
        os.environ.get("FCONNECT_DEVICES_FILE", str(root / "devices.json"))
    ).expanduser()
    notify_enabled = os.environ.get("FCONNECT_NOTIFY_ENABLED", "true").strip().lower() not in {
        "0",
        "false",
        "no",
        "off",
    }

    explicit_host = os.environ.get("FCONNECT_BIND_HOST", "").strip()
    if explicit_host:
        bind_host = validate_bind_host(explicit_host)
    elif resolve_bind_host:
        bind_host = detect_tailscale_ip(timeout_seconds=tailscale_wait_seconds)
    else:
        bind_host = "100.64.0.1"

    return ServerConfig(
        bind_host=bind_host,
        port=port,
        db_path=db_path,
        devices_path=devices_path,
        max_body_bytes=max_body_bytes,
        notify_enabled=notify_enabled,
        tailscale_wait_seconds=tailscale_wait_seconds,
    )
