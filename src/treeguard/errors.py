"""Typed error hierarchy for treeguard's strict three-state exit contract (0 / 1 / 2)."""

from __future__ import annotations


class TreeguardError(Exception):
    """Base error carrying a machine-readable error code and CLI exit code."""

    exit_code: int = 2

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class UnableError(TreeguardError):
    """Invalid args, missing/unsafe git target, exceeded bounds, or existing --out (exit 2)."""

    exit_code = 2
