"""Read-only, bounded git subprocess wrappers for treeguard."""

from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
from typing import Any

from treeguard.errors import UnableError
from treeguard.models import DiffLine, FileDiff
from treeguard.safety import (
    DEFAULT_MAX_FILE_BYTES,
    DEFAULT_MAX_FILES,
    check_not_symlink,
    format_display_path,
    redact_text,
    validate_git_ref,
)

_GIT_TIMEOUT_SECONDS = 30

_HUNK_HEADER_RE = re.compile(
    r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@"
)


def _git_env() -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["LC_ALL"] = "C"
    return env


def run_git(
    repo_root: Path,
    args: list[str],
    *,
    cwd_override: Path | None = None,
    allow_exit_codes: tuple[int, ...] = (0,),
    binary: bool = False,
) -> subprocess.CompletedProcess[bytes]:
    """Execute git in strict read-only, non-interactive, hook/diff-driver-disabled mode."""
    target_cwd = cwd_override if cwd_override is not None else repo_root
    cmd = [
        "git",
        "--no-pager",
        "-c",
        "core.quotepath=false",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "core.hooksPath=",
        "-c",
        "diff.external=",
        "-c",
        "pager.diff=false",
        *args,
    ]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(target_cwd),
            env=_git_env(),
            capture_output=True,
            text=False,
            timeout=_GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except FileNotFoundError as exc:
        raise UnableError("E_GIT_MISSING", "git executable not found on PATH.") from exc
    except subprocess.TimeoutExpired as exc:
        raise UnableError(
            "E_GIT_TIMEOUT",
            f"git command timed out after {_GIT_TIMEOUT_SECONDS}s: {args[0] if args else ''}",
        ) from exc
    except OSError as exc:
        raise UnableError("E_GIT_FAILED", f"Failed to execute git: {redact_text(str(exc))}") from exc

    if proc.returncode not in allow_exit_codes:
        stderr_txt = proc.stderr.decode("utf-8", errors="replace").strip()
        raise UnableError(
            "E_GIT_FAILED",
            f"git {' '.join(args[:3])} failed (rc={proc.returncode}): {redact_text(stderr_txt)[:240]}",
        )
    return proc


def ensure_git_repo(repo_root: Path) -> Path:
    """Verify repo_root is inside a valid git work tree and return its toplevel path."""
    proc = run_git(repo_root, ["rev-parse", "--show-toplevel"], allow_exit_codes=(0, 128))
    if proc.returncode != 0:
        raise UnableError(
            "E_NOT_A_GIT_REPO",
            f"Not a git repository: {format_display_path(repo_root)}",
        )
    top_str = proc.stdout.decode("utf-8", errors="replace").strip()
    if not top_str:
        raise UnableError(
            "E_NOT_A_GIT_REPO",
            f"Could not determine git repository root for: {format_display_path(repo_root)}",
        )
    return Path(top_str).resolve()


def resolve_commit(repo_root: Path, ref: str, label: str = "git ref") -> str:
    """Resolve ref to a full commit SHA, raising UnableError if invalid or missing."""
    safe_ref = validate_git_ref(ref, label=label)
    proc = run_git(
        repo_root,
        ["rev-parse", "--verify", "--end-of-options", f"{safe_ref}^{{commit}}"],
        allow_exit_codes=(0, 128),
    )
    if proc.returncode != 0:
        raise UnableError(
            "E_REF_NOT_FOUND",
            f"Cannot resolve {label} `{redact_text(safe_ref)}` to a commit.",
        )
    sha = proc.stdout.decode("utf-8", errors="replace").strip()
    if not sha:
        raise UnableError("E_REF_NOT_FOUND", f"Empty commit SHA for {label} `{redact_text(safe_ref)}`.")
    return sha


def ref_exists(repo_root: Path, ref: str) -> bool:
    safe_ref = validate_git_ref(ref)
    proc = run_git(
        repo_root,
        ["rev-parse", "--verify", "--quiet", "--end-of-options", f"{safe_ref}^{{commit}}"],
        allow_exit_codes=(0, 1, 128),
    )
    return proc.returncode == 0 and bool(proc.stdout.strip())


def list_worktrees(repo_root: Path) -> list[dict[str, Any]]:
    """Parse `git worktree list --porcelain` into structured dictionaries."""
    proc = run_git(repo_root, ["worktree", "list", "--porcelain"])
    text = proc.stdout.decode("utf-8", errors="replace")
    entries: list[dict[str, Any]] = []
    current: dict[str, Any] = {}

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            if current:
                entries.append(current)
                current = {}
            continue
        if line.startswith("worktree "):
            current["path"] = line[len("worktree ") :]
        elif line.startswith("HEAD "):
            current["head"] = line[len("HEAD ") :]
        elif line.startswith("branch "):
            full_ref = line[len("branch ") :]
            prefix = "refs/heads/"
            current["branch"] = full_ref[len(prefix) :] if full_ref.startswith(prefix) else full_ref
        elif line == "detached":
            current["detached"] = True
        elif line == "bare":
            current["bare"] = True
        elif line.startswith("locked"):
            current["locked"] = True
        elif line.startswith("prunable"):
            current["prunable"] = True

    if current:
        entries.append(current)
    return entries


def list_local_branches(repo_root: Path) -> list[tuple[str, str]]:
    """Return sorted list of `(branch_name, commit_sha)` for `refs/heads`."""
    proc = run_git(
        repo_root,
        ["branch", "--format=%(refname:short)\t%(objectname)"],
    )
    text = proc.stdout.decode("utf-8", errors="replace")
    branches: list[tuple[str, str]] = []
    for raw_line in text.splitlines():
        if not raw_line.strip():
            continue
        parts = raw_line.split("\t", 1)
        if len(parts) == 2 and parts[0] and parts[1]:
            branches.append((parts[0].strip(), parts[1].strip()))
    branches.sort(key=lambda item: item[0])
    return branches


def get_merge_base(repo_root: Path, base_sha: str, head_sha: str) -> str:
    """Return merge-base commit SHA between base_sha and head_sha."""
    proc = run_git(
        repo_root,
        ["merge-base", base_sha, head_sha],
        allow_exit_codes=(0, 1),
    )
    if proc.returncode != 0:
        raise UnableError(
            "E_NO_MERGE_BASE",
            f"No common merge-base found between {base_sha[:12]} and {head_sha[:12]}.",
        )
    return proc.stdout.decode("utf-8", errors="replace").strip()


def is_worktree_dirty(worktree_path: Path) -> bool:
    """Return True if worktree has staged or unstaged tracked changes relative to HEAD."""
    if not worktree_path.exists() or not worktree_path.is_dir():
        return False
    proc = run_git(
        worktree_path,
        ["diff", "--quiet", "--no-ext-diff", "--no-textconv", "HEAD"],
        cwd_override=worktree_path,
        allow_exit_codes=(0, 1, 128),
    )
    return proc.returncode == 1


def _parse_name_status_z(raw: bytes) -> list[tuple[str, str, str | None]]:
    """Parse NUL-delimited `git diff --name-status -z -M` output."""
    tokens = [tok.decode("utf-8", errors="replace") for tok in raw.split(b"\x00")]
    results: list[tuple[str, str, str | None]] = []
    idx = 0
    while idx < len(tokens):
        status_tok = tokens[idx]
        if not status_tok:
            break
        code = status_tok[0].upper()
        if code in ("R", "C"):
            if idx + 2 >= len(tokens):
                break
            old_path = tokens[idx + 1].replace("\\", "/")
            new_path = tokens[idx + 2].replace("\\", "/")
            results.append((code, new_path, old_path))
            idx += 3
        else:
            if idx + 1 >= len(tokens):
                break
            path = tokens[idx + 1].replace("\\", "/")
            results.append((code, path, None))
            idx += 2
    return results


def _parse_unified_zero_diff(raw_text: str) -> dict[str, dict[str, Any]]:
    """Parse `git diff --unified=0 -M` into per-path added/removed lines and spans."""
    files: dict[str, dict[str, Any]] = {}
    current_entry: dict[str, Any] | None = None
    old_line = 0
    new_line = 0
    old_path_hdr: str | None = None
    new_path_hdr: str | None = None
    is_deleted_hdr = False
    is_new_hdr = False

    def _register(path: str, old_p: str | None = None) -> dict[str, Any]:
        entry = files.setdefault(
            path,
            {
                "old_path": old_p,
                "is_binary": False,
                "added": [],
                "removed": [],
                "old_spans": [],
                "new_spans": [],
            },
        )
        if old_p and not entry["old_path"]:
            entry["old_path"] = old_p
        return entry

    for line in raw_text.splitlines():
        if line.startswith("diff --git "):
            current_entry = None
            old_path_hdr = None
            new_path_hdr = None
            is_deleted_hdr = False
            is_new_hdr = False
            parts = line.split(" ")
            if len(parts) >= 4:
                a_tok = parts[2]
                b_tok = parts[3]
                if a_tok.startswith("a/"):
                    old_path_hdr = a_tok[2:]
                if b_tok.startswith("b/"):
                    new_path_hdr = b_tok[2:]
                if new_path_hdr:
                    current_entry = _register(new_path_hdr, old_path_hdr if old_path_hdr != new_path_hdr else None)
            continue

        if line.startswith("rename from "):
            old_path_hdr = line[len("rename from ") :].strip().replace("\\", "/")
            continue
        if line.startswith("rename to "):
            new_path_hdr = line[len("rename to ") :].strip().replace("\\", "/")
            current_entry = _register(new_path_hdr, old_path_hdr)
            continue
        if line.startswith("deleted file mode "):
            is_deleted_hdr = True
            continue
        if line.startswith("new file mode "):
            is_new_hdr = True
            continue
        if line.startswith("Binary files ") and line.endswith(" differ"):
            if current_entry is not None:
                current_entry["is_binary"] = True
            continue
        if line.startswith("GIT binary patch"):
            if current_entry is not None:
                current_entry["is_binary"] = True
            continue

        if line.startswith("--- "):
            tok = line[4:].strip()
            if tok != "/dev/null" and tok.startswith("a/"):
                old_path_hdr = tok[2:].replace("\\", "/")
            continue
        if line.startswith("+++ "):
            tok = line[4:].strip()
            if tok == "/dev/null" and old_path_hdr:
                current_entry = _register(old_path_hdr, None)
            elif tok.startswith("b/"):
                new_path_hdr = tok[2:].replace("\\", "/")
                ref_old = old_path_hdr if (old_path_hdr and old_path_hdr != new_path_hdr and not is_new_hdr) else None
                if is_deleted_hdr and old_path_hdr:
                    ref_old = None
                current_entry = _register(new_path_hdr, ref_old)
            continue

        if line.startswith("@@ "):
            match = _HUNK_HEADER_RE.match(line)
            if match and current_entry is not None:
                old_start = int(match.group(1))
                old_count = int(match.group(2)) if match.group(2) is not None else 1
                new_start = int(match.group(3))
                new_count = int(match.group(4)) if match.group(4) is not None else 1
                old_line = old_start
                new_line = new_start
                if old_count > 0:
                    current_entry["old_spans"].append((old_start, old_start + old_count - 1))
                if new_count > 0:
                    current_entry["new_spans"].append((new_start, new_start + new_count - 1))
            continue

        if current_entry is None:
            continue
        if line.startswith("\\ No newline at end of file"):
            continue
        if line.startswith("+"):
            current_entry["added"].append(DiffLine(kind="+", line_no=new_line, text=line[1:]))
            new_line += 1
        elif line.startswith("-"):
            current_entry["removed"].append(DiffLine(kind="-", line_no=old_line, text=line[1:]))
            old_line += 1

    return files


def get_branch_file_diffs(
    repo_root: Path,
    merge_base_sha: str,
    head_sha: str,
    *,
    max_files: int = DEFAULT_MAX_FILES,
    worktree_path: Path | None = None,
    include_working_tree: bool = False,
) -> list[FileDiff]:
    """Collect structured FileDiff entries relative to merge_base_sha."""
    if max_files <= 0:
        raise UnableError("E_INVALID_ARGS", f"--max-files must be positive, got {max_files}.")

    diff_target = [merge_base_sha] if include_working_tree else [merge_base_sha, head_sha]
    cwd_arg = worktree_path if (include_working_tree and worktree_path is not None) else None

    ns_proc = run_git(
        repo_root,
        ["diff", "--name-status", "-z", "-M", "--no-color", "--no-ext-diff", "--no-textconv", *diff_target],
        cwd_override=cwd_arg,
    )
    entries = _parse_name_status_z(ns_proc.stdout)
    if len(entries) > max_files:
        raise UnableError(
            "E_TOO_MANY_FILES",
            f"Changed file count ({len(entries)}) exceeds --max-files ({max_files}).",
        )
    if not entries:
        return []

    u_proc = run_git(
        repo_root,
        ["diff", "--unified=0", "-M", "--no-color", "--no-ext-diff", "--no-textconv", *diff_target],
        cwd_override=cwd_arg,
    )
    parsed = _parse_unified_zero_diff(u_proc.stdout.decode("utf-8", errors="replace"))

    diffs: list[FileDiff] = []
    for code, path, old_path in entries:
        info = parsed.get(path)
        if info is None and old_path is not None:
            info = parsed.get(old_path)
        if info is None:
            diffs.append(FileDiff(status=code, path=path, old_path=old_path))
        else:
            diffs.append(
                FileDiff(
                    status=code,
                    path=path,
                    old_path=old_path or info.get("old_path"),
                    is_binary=bool(info.get("is_binary", False)),
                    added_lines=tuple(info.get("added", ())),
                    removed_lines=tuple(info.get("removed", ())),
                    old_spans=tuple(info.get("old_spans", ())),
                    new_spans=tuple(info.get("new_spans", ())),
                )
            )
    diffs.sort(key=lambda item: (item.path, item.old_path or "", item.status))
    return diffs


def read_git_blob_text(
    repo_root: Path,
    rev: str,
    rel_path: str,
    *,
    max_bytes: int = DEFAULT_MAX_FILE_BYTES,
) -> tuple[str | None, bool]:
    """Read a UTF-8 blob from git object DB safely, returning `(text, is_binary)`.

    Raises UnableError('E_FILE_TOO_LARGE') if the blob exceeds max_bytes.
    """
    if max_bytes <= 0:
        raise UnableError("E_INVALID_ARGS", f"--max-file-bytes must be positive, got {max_bytes}.")
    if "\x00" in rel_path or rel_path.startswith("-"):
        raise UnableError("E_PATH_TRAVERSAL", f"Invalid git blob path: {redact_text(rel_path)}")

    spec = f"{rev}:{rel_path}"
    size_proc = run_git(
        repo_root,
        ["cat-file", "-s", spec],
        allow_exit_codes=(0, 128),
    )
    if size_proc.returncode != 0:
        return None, False
    size_str = size_proc.stdout.decode("utf-8", errors="replace").strip()
    try:
        blob_size = int(size_str)
    except ValueError:
        blob_size = 0
    if blob_size > max_bytes:
        raise UnableError(
            "E_FILE_TOO_LARGE",
            f"Changed file exceeds --max-file-bytes ({blob_size} > {max_bytes} bytes): {redact_text(rel_path)}",
        )

    show_proc = run_git(repo_root, ["show", spec], allow_exit_codes=(0, 128))
    if show_proc.returncode != 0:
        return None, False
    raw = show_proc.stdout
    if len(raw) > max_bytes:
        raise UnableError(
            "E_FILE_TOO_LARGE",
            f"Changed file exceeds --max-file-bytes ({len(raw)} > {max_bytes} bytes): {redact_text(rel_path)}",
        )
    if b"\x00" in raw[:8192]:
        return None, True
    return raw.decode("utf-8", errors="replace"), False


def read_worktree_file_text(
    worktree_path: Path,
    rel_path: str,
    *,
    max_bytes: int = DEFAULT_MAX_FILE_BYTES,
) -> tuple[str | None, bool]:
    """Read a modified tracked file from a dirty worktree safely, enforcing bounds and symlink rejection."""
    if max_bytes <= 0:
        raise UnableError("E_INVALID_ARGS", f"--max-file-bytes must be positive, got {max_bytes}.")
    if "\x00" in rel_path or ".." in rel_path.replace("\\", "/").split("/"):
        raise UnableError("E_PATH_TRAVERSAL", f"Refusing unsafe relative path: {redact_text(rel_path)}")

    candidate = worktree_path / rel_path
    check_not_symlink(candidate, label="worktree file")
    if not candidate.exists() or not candidate.is_file():
        return None, False
    try:
        size = candidate.stat().st_size
    except OSError:
        return None, False
    if size > max_bytes:
        raise UnableError(
            "E_FILE_TOO_LARGE",
            f"Changed file exceeds --max-file-bytes ({size} > {max_bytes} bytes): {redact_text(rel_path)}",
        )
    try:
        raw = candidate.read_bytes()
    except OSError:
        return None, False
    if len(raw) > max_bytes:
        raise UnableError(
            "E_FILE_TOO_LARGE",
            f"Changed file exceeds --max-file-bytes ({len(raw)} > {max_bytes} bytes): {redact_text(rel_path)}",
        )
    if b"\x00" in raw[:8192]:
        return None, True
    return raw.decode("utf-8", errors="replace"), False
