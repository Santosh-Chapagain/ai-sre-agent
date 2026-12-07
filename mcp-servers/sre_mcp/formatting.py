"""Helpers that turn raw values into short text an LLM reads easily."""

import re
from datetime import UTC, datetime


def parse_time(value: str) -> datetime:
    """Parse Prometheus timestamps like '2026-12-06T08:45:43.666123456Z'.

    Python accepts at most 6 decimal places, Prometheus sends up to 9, so we trim them.
    """
    value = re.sub(r"(\.\d{6})\d+", r"\1", value).replace("Z", "+00:00")
    return datetime.fromisoformat(value)


def duration(seconds: float) -> str:
    """90 -> '1m 30s', 4000 -> '1h 6m'."""
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}s"
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m {seconds}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes}m"


def percent(ratio: float | None) -> str:
    """0.2667 -> '26.7%'. None -> 'n/a' (no data)."""
    return "n/a" if ratio is None else f"{ratio * 100:.1f}%"


def latency(seconds: float | None) -> str:
    """0.21 -> '210 ms', 2.5 -> '2.50 s'."""
    if seconds is None:
        return "n/a"
    return f"{seconds * 1000:.0f} ms" if seconds < 1 else f"{seconds:.2f} s"


def mebibytes(value: float | None) -> str:
    """158_000_000 -> '151 MiB'."""
    return "n/a" if value is None else f"{value / 1024 / 1024:.0f} MiB"


def per_second(value: float | None) -> str:
    """2.1 -> '2.1 req/s'."""
    return "n/a" if value is None else f"{value:.1f} req/s"


def ago(moment: datetime) -> str:
    """Clock time plus how long ago: '16:39:09 UTC, 26m 3s ago'."""
    elapsed = (datetime.now(UTC) - moment).total_seconds()
    return f"{moment.astimezone(UTC):%H:%M:%S} UTC, {duration(elapsed)} ago"


def since(moment: datetime) -> str:
    """How long ago, plus the clock time: '4m 10s (since 08:41:33 UTC)'."""
    elapsed = (datetime.now(UTC) - moment).total_seconds()
    return f"{duration(elapsed)} (since {moment:%H:%M:%S} UTC)"
