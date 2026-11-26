#!/usr/bin/env python3
"""Entrypoint for the FCONNECT SMS receiver server."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import uvicorn

from fconnect_server.app import create_app
from fconnect_server.auth import DeviceAuthError, DeviceAuthenticator
from fconnect_server.config import ConfigError, load_config
from fconnect_server.db import SmsDatabase
from fconnect_server.notifier import DesktopNotifier


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )


def main() -> int:
    configure_logging()
    logger = logging.getLogger("fconnect.main")

    base_dir = Path(__file__).resolve().parent
    try:
        config = load_config(base_dir=base_dir, resolve_bind_host=True)
        authenticator = DeviceAuthenticator.from_file(config.devices_path)
    except (ConfigError, DeviceAuthError) as exc:
        logger.error("Startup failed: %s", exc)
        return 1

    database = SmsDatabase(config.db_path)
    notifier = DesktopNotifier(enabled=config.notify_enabled)
    app = create_app(
        authenticator=authenticator,
        database=database,
        notifier=notifier,
        max_body_bytes=config.max_body_bytes,
    )

    logger.info(
        "Starting FCONNECT receiver on http://%s:%d (db=%s, notify=%s)",
        config.bind_host,
        config.port,
        config.db_path,
        config.notify_enabled,
    )
    uvicorn.run(
        app,
        host=config.bind_host,
        port=config.port,
        access_log=False,
        log_level="warning",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
