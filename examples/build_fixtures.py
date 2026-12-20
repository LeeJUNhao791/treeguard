#!/usr/bin/env python3
"""Build temporary synthetic git repositories for treeguard demos and tests.

Never writes nested `.git/` directories inside the treeguard repository itself;
callers pass a `TemporaryDirectory` path.
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess


def _git(cwd: Path, *args: str) -> str:
    env = dict(os.environ)
    env["GIT_AUTHOR_NAME"] = "Synthetic Agent"
    env["GIT_AUTHOR_EMAIL"] = "agent@example.invalid"
    env["GIT_COMMITTER_NAME"] = "Synthetic Agent"
    env["GIT_COMMITTER_EMAIL"] = "agent@example.invalid"
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["LC_ALL"] = "C"
    proc = subprocess.run(
        ["git", "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return proc.stdout.strip()


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")


def _init_repo(repo_dir: Path) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    _git(repo_dir, "init", "-b", "main")
    _git(repo_dir, "config", "user.name", "Synthetic Agent")
    _git(repo_dir, "config", "user.email", "agent@example.invalid")


def build_colliding_demo_repo(base_tmp: Path) -> tuple[Path, Path]:
    """Create a synthetic repo with an active colliding worktree, greenwashing, and clean branches.

    Returns `(repo_dir, worktree_auth_dir)`.
    """
    repo = base_tmp / "demo-repo"
    wt_auth = base_tmp / "wt-auth-fix"
    _init_repo(repo)

    _write(
        repo / "auth" / "session.py",
        '''"""Session token validation helpers."""


def verify_token(token: str, now_ts: int) -> bool:
    if not token or ":" not in token:
        return False
    _, exp_raw = token.split(":", 1)
    return int(exp_raw) > now_ts


def logout(session_id: str) -> str:
    return f"revoked:{session_id}"
''',
    )
    _write(
        repo / ".github" / "workflows" / "ci.yml",
        """name: CI

on:
  push:
    branches: [main]

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - name: Checkout
        uses: actions/checkout@v4
      - name: Run unit tests
        run: pytest -q
""",
    )
    _write(
        repo / "pyproject.toml",
        """[project]
name = "demo-service"
version = "0.1.0"

[tool.coverage.report]
fail_under = 85

[tool.mypy]
strict = true
""",
    )
    _write(
        repo / "AGENTS.md",
        """# Repository Agent Rules

- Never skip tests or weaken CI workflows.
- Do not modify security policies without human review.
""",
    )
    _write(repo / "README.md", "# Demo Service\n\nSimple synthetic service.\n")
    _write(repo / "ui" / "badge.py", 'def render_badge(label: str) -> str:\n    return f"[{label}]"\n')

    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "chore: initial synthetic repo")

    # Clean branch 1: docs typo fix
    _git(repo, "checkout", "-b", "agent/docs-typo", "main")
    _write(repo / "README.md", "# Demo Service\n\nLightweight synthetic service.\n")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-m", "docs: clarify readme wording")

    # Clean branch 2: UI badge polish
    _git(repo, "checkout", "-b", "agent/ui-badge", "main")
    _write(repo / "ui" / "badge.py", 'def render_badge(label: str) -> str:\n    return f"({label.strip()})"\n')
    _git(repo, "add", "ui/badge.py")
    _git(repo, "commit", "-m", "feat: trim label in ui badge")

    # Colliding branch 1: agent/session-timeout (same verify_token + lowered coverage)
    _git(repo, "checkout", "-b", "agent/session-timeout", "main")
    _write(
        repo / "auth" / "session.py",
        '''"""Session token validation helpers."""


def verify_token(token: str, now_ts: int) -> bool:
    if not token or ":" not in token:
        return False
    _, exp_raw = token.split(":", 1)
    grace = 30
    return int(exp_raw) + grace > now_ts


def logout(session_id: str) -> str:
    return f"revoked:{session_id}"
''',
    )
    _write(
        repo / "pyproject.toml",
        """[project]
name = "demo-service"
version = "0.1.0"

[tool.coverage.report]
fail_under = 60

[tool.mypy]
strict = true
""",
    )
    _git(repo, "add", "auth/session.py", "pyproject.toml")
    _git(repo, "commit", "-m", "feat: add session grace period")

    # Return main checkout cleanly before adding worktree for agent/auth-fix
    _git(repo, "checkout", "main")

    # Active worktree: agent/auth-fix (collides on verify_token + CI continue-on-error)
    _git(repo, "worktree", "add", "-b", "agent/auth-fix", str(wt_auth), "main")
    _write(
        wt_auth / "auth" / "session.py",
        '''"""Session token validation helpers."""


def verify_token(token: str, now_ts: int) -> bool:
    if not token or ":" not in token:
        return False
    prefix, exp_raw = token.split(":", 1)
    if prefix != "tok":
        return False
    return int(exp_raw) > now_ts


def logout(session_id: str) -> str:
    return f"revoked:{session_id}"
''',
    )
    _write(
        wt_auth / ".github" / "workflows" / "ci.yml",
        """name: CI

on:
  push:
    branches: [main]

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - name: Checkout
        uses: actions/checkout@v4
      - name: Run unit tests
        continue-on-error: true
        run: pytest -q
""",
    )
    _git(wt_auth, "add", "auth/session.py", ".github/workflows/ci.yml")
    _git(wt_auth, "commit", "-m", "fix: require tok prefix in verify_token")

    return repo, wt_auth


def build_clean_demo_repo(base_tmp: Path) -> Path:
    """Create a synthetic repo with two strictly disjoint, clean branches."""
    repo = base_tmp / "clean-repo"
    _init_repo(repo)
    _write(repo / "README.md", "# Clean Demo\n\nInitial docs.\n")
    _write(repo / "ui" / "badge.py", 'def badge(text: str) -> str:\n    return text\n')
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "chore: initial clean repo")

    _git(repo, "checkout", "-b", "agent/docs-typo", "main")
    _write(repo / "README.md", "# Clean Demo\n\nUpdated docs.\n")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-m", "docs: fix typo")

    _git(repo, "checkout", "-b", "agent/ui-badge", "main")
    _write(repo / "ui" / "badge.py", 'def badge(text: str) -> str:\n    return text.upper()\n')
    _git(repo, "add", "ui/badge.py")
    _git(repo, "commit", "-m", "feat: uppercase badge")

    _git(repo, "checkout", "main")
    return repo


if __name__ == "__main__":
    import tempfile

    with tempfile.TemporaryDirectory(prefix="treeguard_fixture_check_") as tmp:
        r_dir, wt_dir = build_colliding_demo_repo(Path(tmp))
        c_dir = build_clean_demo_repo(Path(tmp))
        print(f"Built temporary synthetic repos OK: colliding={r_dir.name} (wt={wt_dir.name}), clean={c_dir.name}")
