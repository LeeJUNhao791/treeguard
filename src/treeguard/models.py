"""Dataclasses and constants for treeguard analysis."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

SEVERITY_RANK: dict[str, int] = {
    "low": 1,
    "medium": 2,
    "high": 3,
}


@dataclass(frozen=True)
class DiffLine:
    """Single added or removed line inside a unified=0 diff hunk."""

    kind: str  # "+" or "-"
    line_no: int  # 1-based line number in new file (for "+") or old file (for "-")
    text: str


@dataclass(frozen=True)
class FileDiff:
    """Diff metadata and lines for one file changed by a branch/worktree."""

    status: str  # "A", "M", "D", "R", "C"
    path: str  # repository-relative POSIX path (new path for renames)
    old_path: str | None = None
    is_binary: bool = False
    added_lines: tuple[DiffLine, ...] = ()
    removed_lines: tuple[DiffLine, ...] = ()
    old_spans: tuple[tuple[int, int], ...] = ()
    new_spans: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True)
class TouchedSymbol:
    """Symbol or config key modified by a branch/worktree within a file."""

    path: str
    symbol: str
    kind: str  # "function", "class", "method", "variable", "config_key", "workflow_key"
    confidence: str = "high"  # "high" | "medium"
    lines: tuple[int, ...] = ()


@dataclass
class BranchTarget:
    """Discovered worktree or branch inspected relative to --base."""

    name: str
    ref: str
    source: str  # "worktree" | "branch"
    head_sha: str
    merge_base_sha: str
    is_dirty: bool = False
    worktree_path: str | None = None  # internal path; redacted before serialization
    files: list[FileDiff] = field(default_factory=list)
    symbols: list[TouchedSymbol] = field(default_factory=list)
    binary_files_skipped: int = 0

    def to_summary_dict(self, display_worktree: str | None = None) -> dict[str, Any]:
        return {
            "name": self.name,
            "ref": self.ref,
            "source": self.source,
            "head_sha": self.head_sha[:12],
            "merge_base_sha": self.merge_base_sha[:12],
            "is_dirty": self.is_dirty,
            "worktree_path": display_worktree,
            "changed_files": len(self.files),
            "touched_symbols": len(self.symbols),
            "binary_files_skipped": self.binary_files_skipped,
        }


@dataclass(frozen=True)
class Finding:
    """Single deterministic finding emitted by TG1xx or TG2xx rules."""

    rule_id: str
    rule_name: str
    family: str  # "TG1xx" | "TG2xx"
    severity: str  # "high" | "medium" | "low"
    confidence: str  # "high" | "medium" | "heuristic"
    location: str
    branches: tuple[str, ...]
    message: str
    snippet: str
    detail: str
    remediation: str

    def to_dict(self, fail_on: str) -> dict[str, Any]:
        blocking = SEVERITY_RANK[self.severity] >= SEVERITY_RANK[fail_on]
        return {
            "rule_id": self.rule_id,
            "rule_name": self.rule_name,
            "family": self.family,
            "severity": self.severity,
            "confidence": self.confidence,
            "blocking": blocking,
            "location": self.location,
            "branches": list(self.branches),
            "message": self.message,
            "snippet": self.snippet,
            "detail": self.detail,
            "remediation": self.remediation,
        }
