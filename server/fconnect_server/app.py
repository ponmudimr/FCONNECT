"""FastAPI application for FCONNECT SMS receiver."""

from __future__ import annotations

import logging
from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .auth import DeviceAuthenticator
from .db import SmsDatabase
from .models import HealthResponse, SmsPayload, SmsResponse
from .notifier import DesktopNotifier

logger = logging.getLogger("fconnect.app")


class BodySizeLimitMiddleware:
    """Enforce a hard request body byte limit before FastAPI parses JSON."""

    def __init__(self, app: ASGIApp, max_body_bytes: int) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Fast-path check on Content-Length header when present.
        headers = dict(scope.get("headers") or [])
        content_length_raw = headers.get(b"content-length")
        if content_length_raw is not None:
            try:
                content_length = int(content_length_raw.decode("ascii"))
            except ValueError:
                response = JSONResponse(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    content={"detail": "Invalid Content-Length header"},
                )
                await response(scope, receive, send)
                return
            if content_length > self.max_body_bytes:
                response = JSONResponse(
                    status_code=413,
                    content={"detail": "Request body too large"},
                )
                await response(scope, receive, send)
                return

        total_bytes = 0
        too_large = False

        async def limited_receive() -> Message:
            nonlocal total_bytes, too_large
            message = await receive()
            if message["type"] == "http.request":
                chunk = message.get("body", b"")
                total_bytes += len(chunk)
                if total_bytes > self.max_body_bytes:
                    too_large = True
                    raise _PayloadTooLarge()
            return message

        try:
            await self.app(scope, limited_receive, send)
        except _PayloadTooLarge:
            response = JSONResponse(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                content={"detail": "Request body too large"},
            )
            await response(scope, receive, send)


class _PayloadTooLarge(Exception):
    pass


def create_app(
    *,
    authenticator: DeviceAuthenticator,
    database: SmsDatabase,
    notifier: DesktopNotifier,
    max_body_bytes: int = 32 * 1024,
) -> FastAPI:
    """Create and configure the FCONNECT FastAPI application."""
    app = FastAPI(title="FCONNECT SMS Receiver", version="1.0.0", docs_url=None, redoc_url=None)
    app.add_middleware(BodySizeLimitMiddleware, max_body_bytes=max_body_bytes)

    def require_device(authorization: str | None = Header(default=None)) -> str:
        device = authenticator.authenticate_header(authorization)
        if device is None:
            logger.warning("Rejected request with invalid or missing Bearer token")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Unauthorized",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return device

    @app.get("/health", response_model=HealthResponse)
    def health(_device: str = Depends(require_device)) -> HealthResponse:
        return HealthResponse(ok=True)

    @app.post("/sms", response_model=SmsResponse)
    def receive_sms(
        payload: SmsPayload,
        device: str = Depends(require_device),
    ) -> SmsResponse:
        is_new = database.insert_sms(
            device=device,
            msg_id=payload.id,
            sender=payload.sender,
            ts=payload.ts,
            body=payload.body,
        )
        if is_new:
            logger.info("Stored new SMS id=%s from device=%s", payload.id, device)
            notifier.notify(device=device, sender=payload.sender, body=payload.body)
        else:
            logger.info("Ignored duplicate SMS id=%s from device=%s", payload.id, device)
        return SmsResponse(ok=True, duplicate=not is_new)

    return app
