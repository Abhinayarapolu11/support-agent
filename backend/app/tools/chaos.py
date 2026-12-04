"""Failure injection switches for demos and tests."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ChaosConfig(BaseModel):
    tool_failure_rate: dict[str, float] = Field(default_factory=dict)
    tool_timeout_rate: dict[str, float] = Field(default_factory=dict)
    tool_latency_ms: dict[str, int] = Field(default_factory=dict)
    llm_force_error: dict[str, Literal["timeout", "rate_limit", "server_error"]] = Field(default_factory=dict)
