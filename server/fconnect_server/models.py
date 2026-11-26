"""Pydantic request and response models with strict length validation."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator


class SmsPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1, max_length=128)
    sender: str = Field(..., min_length=1, max_length=128)
    ts: str = Field(..., min_length=1, max_length=64)
    body: str = Field(..., min_length=0, max_length=10_000)

    @field_validator("id", "sender", "ts")
    @classmethod
    def must_not_be_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be blank")
        return stripped


class SmsResponse(BaseModel):
    ok: bool = True
    duplicate: bool = False


class HealthResponse(BaseModel):
    ok: bool = True
