"""Fault-injection hooks: the switches the chaos tool flips to create incidents.

Day 1 has two generic faults (extra latency, random errors). Day 2 adds realistic,
scenario-specific faults (connection leaks, memory leaks, slow queries, bad releases).

The "no cheating" rule: the /admin/faults endpoint is excluded from logs and metrics,
and the AI agent's tools never get access to it. The agent must find the problem from
symptoms, the way a human on-call engineer would.
"""

import asyncio
import random

from pydantic import BaseModel, Field

from shoplite.common.errors import InternalProcessingError


class FaultConfig(BaseModel):
    latency_ms: int = Field(0, ge=0, le=30_000, description="Extra delay added to every request")
    error_rate: float = Field(0.0, ge=0.0, le=1.0, description="Fraction of requests that fail")


class FaultState:
    def __init__(self) -> None:
        self.config = FaultConfig()

    def set(self, config: FaultConfig) -> None:
        self.config = config

    def reset(self) -> None:
        self.config = FaultConfig()

    async def apply(self) -> None:
        """Called by the HTTP middleware before every business request."""
        if self.config.latency_ms:
            await asyncio.sleep(self.config.latency_ms / 1000)
        if self.config.error_rate and random.random() < self.config.error_rate:
            raise InternalProcessingError("request processing failed: worker returned invalid state")


faults = FaultState()
