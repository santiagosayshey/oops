"""Typed mission outcomes for clean pattern matching and failure handling."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Ok:
    detail: str = ""


@dataclass(frozen=True)
class BurnedOut:
    remaining_dv: float = 0.0
    detail: str = ""


@dataclass(frozen=True)
class Tipped:
    pitch_deg: float = 0.0
    detail: str = ""


@dataclass(frozen=True)
class NoSignal:
    detail: str = ""


@dataclass(frozen=True)
class Failed:
    reason: str = ""


Outcome = Ok | BurnedOut | Tipped | NoSignal | Failed


@dataclass(frozen=True)
class ScienceResult:
    experiment: str
    title: str
    subject: str
    value: float
    status: str  # "recorded" | "transmitted" | "skipped" | "no_signal" | "low_ec"
