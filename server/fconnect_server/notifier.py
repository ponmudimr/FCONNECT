"""Safe desktop notification helper using notify-send without shell invocation."""

from __future__ import annotations

import logging
import subprocess
from typing import Callable

logger = logging.getLogger("fconnect.notifier")


def _clean_text(text: str, max_len: int) -> str:
    # Strip NUL bytes and bound length so notify-send cannot be abused with huge payloads.
    cleaned = text.replace("\x00", "")
    if len(cleaned) > max_len:
        return cleaned[: max_len - 1] + "…"
    return cleaned


class DesktopNotifier:
    """Runs `notify-send` with argument lists (shell=False) for each new SMS."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    ) -> None:
        self.enabled = enabled
        self._runner = runner

    def notify(self, *, device: str, sender: str, body: str) -> bool:
        if not self.enabled:
            return False

        title = _clean_text(f"[{device}] {sender}", max_len=160)
        message = _clean_text(body, max_len=1000)
        # `--` terminates option parsing so sender/body starting with `-` cannot inject flags.
        cmd = ["notify-send", "--app-name=FCONNECT", "--", title, message]
        try:
            proc = self._runner(
                cmd,
                shell=False,
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )
            if proc.returncode != 0:
                logger.warning("notify-send exited with code %s", proc.returncode)
                return False
            return True
        except FileNotFoundError:
            logger.warning("notify-send not found; install libnotify to see desktop notifications.")
            return False
        except subprocess.TimeoutExpired:
            logger.warning("notify-send timed out.")
            return False
